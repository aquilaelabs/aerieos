// The walk that proves a Docker app of the catalog on a running install: a
// drive for `aerie capture shot URL OUT.png --drive tools/proof/app-walk.mjs`
// (tools/proof/app-walk.sh runs it and reads its verdict).
//
// Every observation is the outcome read back: a container that was made
// says nothing of whether the app in it answers.
//
//   listed   the Library lists the app for the space's node
//   kept     the Library's Install keeps it, at the commit its entry pins
//   created  New container, opened on it as the Library opens it, makes a
//            container from the panel as it stands (a folder or a word the
//            panel leaves empty and asks for is given one of the walk's own)
//   built    its Build brings it up: the row says running
//   answers  it is working as its own manifest says to tell (its `check`,
//            framework 7.10), asked on the node by the Containers page's
//            probe: the path asked on the port named answers one of the
//            statuses named, or the port takes a connection, within the
//            seconds it gives itself; an app that says nothing can be
//            asked is recorded with its sentence. An app whose manifest
//            carries no check is asked for / on its ports, and any status
//            but a server's own error is taken
//   removed  Remove takes the container off the node again
//
// What it is told, all by environment: WALK_NAME, WALK_SPACE, WALK_USER,
// WALK_PASS, WALK_OUT (the result file), WALK_BUILD_S (seconds a build may
// take, 1800), WALK_ANSWER_S (seconds an app that carries no check may
// take to answer, 600),
// WALK_KEEP (1 to leave the container there).
import fs from 'node:fs';

export default async function drive(page, { url }) {
  const base = new URL(url).origin;
  const name = process.env.WALK_NAME, space = process.env.WALK_SPACE;
  const buildS = Number(process.env.WALK_BUILD_S || 1800) * 1000, answerS = Number(process.env.WALK_ANSWER_S || 600);
  const out = { walk: 'app-walk', rev: 1, agent: name, space, at: new Date().toISOString(), steps: [], ok: false };
  const step = (n, ok, saw) => { out.steps.push({ name: n, ok: !!ok, saw }); return !!ok; };
  const write = () => fs.writeFileSync(process.env.WALK_OUT, JSON.stringify(out, null, 1) + '\n');
  const post = (path, body) => page.evaluate(async (a) => { const r = await fetch(a.path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(a.body) });
    return { status: r.status, ...(await r.json().catch(() => ({}))) }; }, { path, body });

  await page.goto(base + '/login');
  await page.fill('#u', process.env.WALK_USER); await page.fill('#p', process.env.WALK_PASS);
  await Promise.all([page.waitForNavigation(), page.click('button[type=submit]')]);
  await page.waitForFunction(() => typeof state !== 'undefined' && state && !document.body.classList.contains('booting'), null, { timeout: 30000 });
  for (let i = 0; i < 3; i++) { const c = await page.$('.modal:not([hidden]) button:has-text("Close")'); if (!c) break; await c.click(); await page.waitForTimeout(300); }
  await page.goto(base + '/#/spaces');
  await page.waitForTimeout(1500);
  out.aerieos = await page.evaluate(() => { const v = state?.image?.version || '', r = (state?.image?.rev || '').slice(0, 12); return v.includes('+') || !r ? v || r : `${v}+${r}`; });
  const node = await page.evaluate((s) => { const n = (state.projects.find(p => p.name === s)?.session_nodes || []).find(k => k.where === 'node'); return n ? { id: n.id, name: n.name } : null; }, space);
  const nid = node?.id || '';
  const libRow = () => page.evaluate(async (a) => { const j = await (await fetch(`/api/library?node=${encodeURIComponent(a.nid)}&view=browse&kind=app&limit=200`)).json();
    return (j.rows || []).find(x => x.name === a.name && x.kind === 'app') || null; }, { nid, name });
  const kept = () => page.evaluate(async (a) => ((await (await fetch('/api/nasapps?node=' + encodeURIComponent(a.nid))).json()).apps || []).find(x => x.id === a.name) || null, { nid, name });
  const inst = (cname) => page.evaluate(async (a) => { const j = await (await fetch('/api/docker?node=' + encodeURIComponent(a.nid))).json();
    return (j.instances || []).find(i => i.name === a.cname) || null; }, { nid, cname });
  const rows = () => page.evaluate(() => { const all = [...document.querySelectorAll('.xterm-rows')]; const r = all[all.length - 1];
    return r ? [...r.children].map(d => d.textContent.replace(/\s+$/, '')).filter(Boolean) : []; });
  let made = null;

  try {
    const r = node && await libRow();
    if (!step('listed', !!r, r ? { tier: r.tier, pin: (r.catalog?.commit || '').slice(0, 12) } : { node })) return;
    // Where its entry is, as the catalog in use says it: a row kept already no longer carries it.
    const pin = r.catalog || await page.evaluate(async (n) => ((await (await fetch('/api/catalog')).json()).index?.packs || []).find(p => p.name === n && p.kind === 'app') || {}, name);
    out.pack = { kind: 'app', installed: false, url: pin.url || '', commit: '', path: pin.path || '' };
    // Kept from its pin in the signed index, as the Library's Install keeps it.
    const took = r.catalog ? await post('/api/nasapps', { action: 'add-catalog', app: name }) : {};
    const app = await kept();
    out.pack.commit = app?.commit || '';
    if (!step('kept', !!app && !took.error && !!app.commit, { said: took.error || '', commit: (app?.commit || '').slice(0, 12), held: app?.held?.word || '' })) return;

    // New container on it, as the Library opens it; the panel as it stands.
    await page.goto(base + '/#/containers');
    await page.waitForTimeout(1500);
    await page.evaluate((a) => openNewContainerApp(a.name, a.nid), { name, nid });
    await page.waitForFunction(() => !document.getElementById('cmodal').hidden && !document.getElementById('cAppPanel').hidden && !!document.getElementById('cName').value, null, { timeout: 30000 });
    const gave = await page.evaluate((a) => { const gave = [], root = (typeof cAppRoots !== 'undefined' && cAppRoots[0]?.path) || '';
      const cname = document.getElementById('cName').value;
      (cAppCur.fields || []).forEach((f, i) => { const e = document.getElementById(`cAppF${i}`);
        if (!e || e.value || e.type === 'checkbox' || e.tagName === 'SELECT') return;
        if (f.kind === 'folder' && root) { e.value = `${root}/walk/${cname}/${String(f.var).toLowerCase()}`; gave.push(f.var); }
        else if (f.kind !== 'secret' && f.kind !== 'folder' && f.required) { e.value = f.example || 'walk'; gave.push(f.var); } });
      return { gave, cname, sent: Object.keys(cAppSent().values || {}), port: cAppSent().port || cAppCur.port || 0, network: cAppCur.network || '', appPort: cAppCur.port || 0 }; }, { name });
    await page.click('#cGo');
    await page.waitForFunction(() => document.getElementById('cmodal').hidden || !document.getElementById('cErrWrap').hidden, null, { timeout: 60000 });
    const err = await page.evaluate(() => document.getElementById('cmodal').hidden ? '' : document.getElementById('cErr').textContent);
    let it = err ? null : await inst(gave.cname);
    for (let i = 0; !err && !it && i < 10; i++) { await page.waitForTimeout(2000); it = await inst(gave.cname); }
    if (!step('created', !!it, { said: err, name: gave.cname, gave: gave.gave })) return;
    made = { project: it.project, instance: it.instance };

    // Its Build, with the yes the press asks where its file reaches past its own folder.
    const st = (await post('/api/devapp', { ...made, action: 'state' })).state || {};
    const asked = st.risks_ack ? [] : st.risks || [];
    let went = await post('/api/devapp', { ...made, action: 'rebuild', ack: asked.length ? st.risks_digest || '' : '', beside: (st.beside_new || []).length ? st.beside_digest || '' : '' });
    // The build is its job: followed by its id until it ends, then the row
    // is given three minutes to say running.
    const jobOf = async (id) => page.evaluate(async (id) => { const j = await (await fetch('/api/v1/jobs?id=' + encodeURIComponent(id))).json().catch(() => ({}));
      const one = j.job || (j.jobs || [])[0] || j; return { state: one.state || '', error: String(one.error || one.why || '').slice(0, 300), step: one.step || '' }; }, id);
    const t0 = Date.now(); it = await inst(gave.cname);
    let job = { state: '' }, ended = 0;
    while (!went.error && Date.now() - t0 < buildS) {
      if (went.job && !ended) { job = await jobOf(went.job); if (['succeeded', 'failed', 'canceled'].includes(job.state)) ended = Date.now(); }
      it = await inst(gave.cname);
      if (it?.running && (ended || !went.job)) break;
      // A build refused for what its file reaches, which the state had not
      // listed before the press: read again, said yes to as the page's
      // question is, and built once more.
      if (job.state === 'failed' && /asks for more than its own directory/.test(job.error) && !out.acked) {
        const again = (await post('/api/devapp', { ...made, action: 'state' })).state || {};
        out.acked = { listed_before: asked.length, listed_after: (again.risks || []).length, said: job.error.slice(0, 200) };
        went = await post('/api/devapp', { ...made, action: 'rebuild', ack: again.risks_digest || '', beside: (again.beside_new || []).length ? again.beside_digest || '' : '' });
        job = { state: '' }; ended = 0; await page.waitForTimeout(3000); continue;
      }
      if (job.state === 'failed' || job.state === 'canceled' || (ended && Date.now() - ended > 180000) || (!went.job && Date.now() - t0 > 180000)) {
        out.failed = { job: job.state, error: job.error, step: job.step, row: { exists: it?.exists, containers: it?.containers, services: JSON.stringify(it?.services || '').slice(0, 400) } }; break; }
      await page.waitForTimeout(5000);
    }
    const ports = [...new Set([gave.network === 'host' ? gave.appPort : gave.port, ...((it?.open_ports || it?.ports || []).map(p => Number(p.host || p.port || p) || 0))].filter(Boolean))];
    if (!step('built', !!it?.running, { said: went.error || '', asked, acked: out.acked || null, ports, failed: out.failed || null, seconds: Math.round((Date.now() - t0) / 1000) })) return;

    // It is working, as its own manifest says to tell (the kept app's
    // check), asked on the node by the Containers page's own probe. The
    // app's own port in a check stands for the port New container gave it.
    const check = app.check && app.check.how ? app.check : null;
    out.check_from = check ? 'manifest' : 'guess';
    if (check && check.how === 'none') {
      step('answers', true, { said: `nothing of it is asked: ${check.says}`, check });
    } else {
      const port = check ? (check.port === gave.appPort && gave.network !== 'host' ? gave.port : check.port) : 0;
      const good = check ? (check.how === 'tcp' ? p => p.port === port && p.open : p => p.port === port && p.open && check.status.includes(p.http))
        : p => p.open && p.http && p.http < 500;
      const t1 = Date.now(), within = (check ? check.within || 120 : answerS) * 1000; let got = [], said = '';
      do {
        const r = await post('/api/devapp', { ...made, action: 'probe', path: check && check.how === 'http' ? check.path : '/', ...(check ? { port } : {}) });
        said = r.error || ''; got = r.ports || r.probe || r.rows || [];
        if (!got.some(good)) await page.waitForTimeout(5000);
      } while (Date.now() - t1 < within && !got.some(good));
      const hit = got.find(good);
      step('answers', !!hit, { said: hit ? (check && check.how === 'tcp' ? `port ${hit.port} took a connection` : `port ${hit.port} answered ${hit.http}`) : said || (check ? `port ${port} did not answer as its check says within ${within / 1000} seconds` : 'no port of it answered'),
        check, asked: check ? { port, path: check.path || '', status: check.status || [] } : { path: '/' },
        ports: got.map(p => ({ port: p.port, open: !!p.open, http: p.http || 0, error: String(p.error || '').slice(0, 120) })), seconds: Math.round((Date.now() - t1) / 1000) });
    }
    out.pack.installed = out.steps.every(s => s.ok);
  } catch (e) {
    step('walk', false, { error: String(e).slice(0, 400) });
  } finally {
    // The container goes again, whatever the walk found, unless it is asked to stay.
    if (made && process.env.WALK_KEEP !== '1') {
      const gone = await post('/api/devapp', { ...made, action: 'remove' }).catch(e => ({ error: String(e) }));
      let left = true;
      for (let i = 0; i < 60 && left; i++) { await page.waitForTimeout(3000);
        left = await page.evaluate(async (a) => ((await (await fetch('/api/docker?node=' + encodeURIComponent(a.nid))).json()).instances || []).some(i => i.project === a.made.project && i.instance === a.made.instance), { nid, made }).catch(() => true); }
      step('removed', !left, { said: gone.error || '' });
    }
    // The shell's tab goes with it: a tab kept opens its session again on the next load.
    await page.evaluate(async () => { const tabs = (state.layout?.tabs || []), keep = tabs.filter(t => t.kind !== 'term');
      await fetch('/api/layout', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ tabs: keep, panes: [keep[0]?.id || null, null], active: 0 }) }); }).catch(() => {});
    out.ok = out.steps.length > 0 && out.steps.every(s => s.ok);
    write();
  }
}
