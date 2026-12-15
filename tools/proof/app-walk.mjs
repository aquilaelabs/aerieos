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
//   answers  it answers HTTP on its port, asked from a shell of the space
//            on that node (any status but a server's own error)
//   removed  Remove takes the container off the node again
//
// What it is told, all by environment: WALK_NAME, WALK_SPACE, WALK_USER,
// WALK_PASS, WALK_OUT (the result file), WALK_BUILD_S (seconds a build may
// take, 1800), WALK_ANSWER_S (seconds it may take to answer, 600),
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
    const pin = r.catalog || {};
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
    const st = await post('/api/devapp', { ...made, action: 'state' });
    const asked = st.risks_ack ? [] : st.risks || [];
    const went = await post('/api/devapp', { ...made, action: 'rebuild', ack: asked.length ? st.risks_digest || '' : '', beside: (st.beside_new || []).length ? st.beside_digest || '' : '' });
    const t0 = Date.now(); it = await inst(gave.cname);
    while (!went.error && Date.now() - t0 < buildS) {
      const s = await post('/api/devapp', { ...made, action: 'state' });
      it = await inst(gave.cname);
      const job = s.job && s.job.running;
      if (it?.running && !job) break;
      // A job that ended and left nothing running has said why on its row.
      if (!job && Date.now() - t0 > 20000 && !it?.running) { out.failed = { state: s.job?.state || '', error: String(s.job?.error || (s.problems || []).join('; ')).slice(0, 300) }; break; }
      await page.waitForTimeout(5000);
    }
    const ports = [...new Set([gave.network === 'host' ? gave.appPort : gave.port, ...((it?.open_ports || it?.ports || []).map(p => Number(p.host || p.port || p) || 0))].filter(Boolean))];
    if (!step('built', !!it?.running, { said: went.error || '', asked, ports, failed: out.failed || null, seconds: Math.round((Date.now() - t0) / 1000) })) return;

    // It answers, asked on the node itself.
    const port = ports[0];
    await page.evaluate((s) => newShell(s), space);
    await page.waitForSelector('.xterm', { state: 'attached', timeout: 20000 });
    await page.waitForTimeout(8000);
    await page.evaluate(() => { const all = [...document.querySelectorAll('.xterm-helper-textarea')]; all[all.length - 1]?.focus(); });
    const ask = `i=0; while [ $i -lt ${Math.ceil(answerS / 5)} ]; do c=$(curl -s -o /dev/null -m 5 -w '%{http_code}' http://127.0.0.1:${port}/); case "$c" in 000|5??) sleep 5; i=$((i+1));; *) echo "WALKUSE=0=$c"; exit 0;; esac; done; echo "WALKUSE=1=$c"`;
    await page.keyboard.type(`clear; echo ${Buffer.from(ask + '\n').toString('base64')} | base64 -d | bash`, { delay: 3 });
    await page.keyboard.press('Enter');
    const t1 = Date.now(); let seen = await rows();
    while (!seen.some(l => /WALKUSE=\d+=/.test(l)) && Date.now() - t1 < (answerS + 60) * 1000) { await page.waitForTimeout(2000); seen = await rows(); }
    const hit = seen.find(l => /WALKUSE=\d+=/.test(l)) || '';
    step('answers', !!port && /WALKUSE=0=/.test(hit), { said: hit, port });
    await page.keyboard.type('exit', { delay: 3 }); await page.keyboard.press('Enter');
    await page.waitForTimeout(1500);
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
