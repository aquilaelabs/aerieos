// The walk that proves a service an AerieOS release carries (nginx, the
// scanners, the model router, k3s) on a running install: a drive for
// `aerie capture shot URL OUT.png --drive tools/proof/service-walk.mjs`
// (tools/proof/service-walk.sh runs it and reads its verdict).
//
// Every observation is the outcome read back: a service the Library calls
// installed says nothing of whether it does its work.
//
//   listed     the Library lists the service for the space's node
//   installed  the Library's own Install deploys it where it is not there
//              (with WALK_FRESH it is removed first), and the row says so
//   running    its container on the node is running (a service that runs
//              only when asked, the scanners, has none to look at)
//   use        one real use of it: WALK_USE, a shell line run in a shell of
//              the space on that node, or for the scanners a run asked for
//              now that ends with no error
//
// What it is told, all by environment: WALK_NAME, WALK_SPACE, WALK_USER,
// WALK_PASS, WALK_OUT (the result file), WALK_USE, WALK_FRESH (1 to remove
// it first), WALK_INSTALL_S (seconds a deploy may take, 1800), WALK_USE_S
// (seconds the use may take, 900).
import fs from 'node:fs';

export default async function drive(page, { url }) {
  const base = new URL(url).origin;
  const name = process.env.WALK_NAME, space = process.env.WALK_SPACE, use = process.env.WALK_USE || '';
  const fresh = process.env.WALK_FRESH === '1';
  const installS = Number(process.env.WALK_INSTALL_S || 1800) * 1000, useS = Number(process.env.WALK_USE_S || 900) * 1000;
  const out = { walk: 'service-walk', rev: 1, agent: name, space, at: new Date().toISOString(), fresh, steps: [], ok: false };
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
  const row = () => page.evaluate(async (a) => { const j = await (await fetch(`/api/library?node=${encodeURIComponent(a.nid)}&view=browse&kind=service&limit=200`)).json();
    return (j.rows || []).find(x => x.name === a.name && x.kind === 'service') || null; }, { nid, name });
  const settled = async (test, ms) => { const t0 = Date.now(); let r = await row();
    while (!(r && test(r)) && Date.now() - t0 < ms) { await page.waitForTimeout(5000); r = await row(); } return r; };
  // The service's own containers on the node: the rows the manager marks as a service's.
  const mine = (kind) => page.evaluate(async (a) => { const j = await (await fetch('/api/docker?node=' + encodeURIComponent(a.nid))).json();
    return (j.instances || []).filter(i => i.system === a.kind || (i.system && String(i.name || '').startsWith(a.name))).map(i => ({ name: i.name, project: i.project, instance: i.instance, running: !!i.running, system: i.system })); }, { nid, name, kind });
  const rows = () => page.evaluate(() => { const all = [...document.querySelectorAll('.xterm-rows')]; const r = all[all.length - 1];
    return r ? [...r.children].map(d => d.textContent.replace(/\s+$/, '')).filter(Boolean) : []; });

  try {
    let r = node && await row();
    if (!step('listed', !!r, r ? { service: r.service, installed: !!r.installed } : { node })) return;
    const kind = r.service;
    if (fresh && r.installed) {
      const gone = await post('/api/library', { action: 'remove', node: nid, pack: name });
      r = await settled(x => !x.installed && !x.running, 600000);
      // ...and its containers are off the node's page, where a new one would meet them.
      for (let i = 0; i < 60 && (await mine(kind)).length; i++) await page.waitForTimeout(3000);
      if (!step('removed', r && !r.installed && !(await mine(kind)).length, { said: gone.error || '' })) return;
    }
    let sent = null, gave = null;
    // The model router installs once it has something behind it: the walk
    // gives it the one that needs no key of anybody's, its own Ollama.
    if (!r.installed && kind === 'router' && r.ready) {
      gave = await post('/api/library', { action: 'configure', node: nid, pack: name, values: { ollama: true } });
      r = await row();
    }
    if (!r.installed) { sent = await post('/api/library', { action: 'install', node: nid, pack: name }); r = await settled(x => x.installed && !x.running, installS); }
    out.pack = { kind: 'service', program: kind, installed: !!r?.installed, url: '', commit: '', path: '', bundled: r?.pack?.digest || '' };
    if (!step('installed', r && r.installed, { said: sent?.error || '', walked: sent ? 'the install' : 'the copy already there', ready: r?.ready || '', gave: gave ? (gave.error || 'its own Ollama') : '' })) return;

    if (kind !== 'scanners') {
      let c = await mine(kind);
      for (let i = 0; i < 36 && !(c.length && c.every(x => x.running)); i++) { await page.waitForTimeout(5000); c = await mine(kind); }
      if (!step('running', c.length && c.every(x => x.running), { containers: c.map(x => ({ running: x.running })) })) return;
    }

    if (kind === 'scanners') {
      // A run asked for now, as its page's Scan now asks it: it ends with no error.
      const last = async () => page.evaluate(async (a) => { const j = await (await fetch('/api/scanners')).json();
        const n = (j.nodes || []).find(x => x.node === a.nid) || {}, l = n.last || {};
        return { at: l.at || 0, job: l.job || '', state: l.state || '', error: l.error || '', projects: (l.projects || []).length }; }, { nid });
      const before = await last(), ran = await post('/api/scanners', { action: 'run', node: nid });
      const t0 = Date.now(), going = s => ['', 'queued', 'waiting', 'running', 'claimed'].includes(s.state);
      let now = await last();
      while (!ran.error && (now.job === before.job || going(now)) && Date.now() - t0 < useS) { await page.waitForTimeout(10000); now = await last(); }
      step('use', !ran.error && now.job !== before.job && now.state === 'succeeded' && !now.error,
        { said: ran.error || now.error || (now.state !== 'succeeded' ? `the run is ${now.state || 'not known'}` : ''), scanned: now.projects, seconds: Math.round((Date.now() - t0) / 1000) });
    } else {
      // What its port answers, asked on the node by the Containers page's own probe.
      let want = null; try { want = JSON.parse(use); } catch { want = null; }
      if (!want || !want.path) { step('use', false, { said: 'no use is named for it (config/proofs/uses.json)' }); return; }
      const mineNow = await mine(kind), t0 = Date.now(); let got = [], said = '';
      const good = p => p.open && (want.open || (p.http && (want.http ? want.http.includes(p.http) : p.http < 500)));
      while (Date.now() - t0 < useS && !got.some(good)) {
        got = [];
        for (const c of mineNow) { const r = await post('/api/devapp', { project: c.project, instance: c.instance, action: 'probe', path: want.path });
          said = r.error || said; got.push(...(r.ports || r.probe || r.rows || [])); }
        if (!got.some(good)) await page.waitForTimeout(5000);
      }
      const hit = got.find(good);
      step('use', !!hit, { said: hit ? (hit.http ? `port ${hit.port} answered ${hit.http} on ${want.path}` : `port ${hit.port} takes connections`) : said || 'no port of it answered as asked', ports: got.map(p => ({ port: p.port, open: !!p.open, http: p.http || 0 })) });
    }
    out.ok = out.steps.every(s => s.ok);
  } catch (e) {
    step('walk', false, { error: String(e).slice(0, 400) });
  } finally {
    // The shell's tab goes with it: a tab kept opens its session again on the next load.
    await page.evaluate(async () => { const tabs = (state.layout?.tabs || []), keep = tabs.filter(t => t.kind !== 'term');
      await fetch('/api/layout', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ tabs: keep, panes: [keep[0]?.id || null, null], active: 0 }) }); }).catch(() => {});
    out.ok = out.ok && out.steps.every(s => s.ok);
    write();
  }
}
