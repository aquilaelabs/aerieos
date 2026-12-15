// The walk that proves a toolchain or a tool pack on a running install: a
// drive for `aerie capture shot URL OUT.png --drive tools/proof/pack-walk.mjs`
// (tools/proof/pack-walk.sh runs it and reads its verdict).
//
// Every observation is the outcome read back, never the absence of a
// symptom: an install whose own verify passes says nothing of whether the
// tool can be used.
//
//   listed     the Library lists the entry for the space's node
//   installed  after the Library's own Install (the job the page starts),
//              the node's row says it is there; with WALK_FRESH it is
//              removed first, so the install itself is what is walked
//   checked    the row says how its download was checked when installed
//   use        one real use of it (WALK_USE, a shell line) run in an empty
//              folder of a shell of the space on that node exits 0
//
// What it is told, all by environment: WALK_NAME, WALK_SPACE, WALK_USER,
// WALK_PASS, WALK_OUT (the result file), WALK_USE, WALK_FRESH (1 to remove
// it first), WALK_UPDATE (1 to take the Library's Update of a copy that is
// behind), WALK_INSTALL_S (seconds an install may take, 1800), WALK_USE_S
// (seconds the use may take, 300).
import fs from 'node:fs';

export default async function drive(page, { url }) {
  const base = new URL(url).origin;
  const name = process.env.WALK_NAME, space = process.env.WALK_SPACE, use = process.env.WALK_USE || '';
  const fresh = process.env.WALK_FRESH === '1', update = process.env.WALK_UPDATE === '1';
  const installS = Number(process.env.WALK_INSTALL_S || 1800) * 1000, useS = Number(process.env.WALK_USE_S || 300) * 1000;
  const out = { walk: 'pack-walk', rev: 1, agent: name, space, at: new Date().toISOString(), fresh, steps: [], ok: false };
  const step = (n, ok, saw) => { out.steps.push({ name: n, ok: !!ok, saw }); return !!ok; };
  const write = () => fs.writeFileSync(process.env.WALK_OUT, JSON.stringify(out, null, 1) + '\n');

  await page.goto(base + '/login');
  await page.fill('#u', process.env.WALK_USER); await page.fill('#p', process.env.WALK_PASS);
  await Promise.all([page.waitForNavigation(), page.click('button[type=submit]')]);
  await page.waitForFunction(() => typeof state !== 'undefined' && state && !document.body.classList.contains('booting'), null, { timeout: 30000 });
  for (let i = 0; i < 3; i++) { const c = await page.$('.modal:not([hidden]) button:has-text("Close")'); if (!c) break; await c.click(); await page.waitForTimeout(300); }
  await page.goto(base + '/#/spaces');
  await page.waitForTimeout(1500);
  out.aerieos = await page.evaluate(() => { const v = state?.image?.version || '', r = (state?.image?.rev || '').slice(0, 12); return v.includes('+') || !r ? v || r : `${v}+${r}`; });
  const node = await page.evaluate((s) => { const n = (state.projects.find(p => p.name === s)?.session_nodes || []).find(k => k.where === 'node'); return n ? { id: n.id, name: n.name } : null; }, space);

  // The entry's row for that node, as the Library reads it.
  const row = () => page.evaluate(async (a) => {
    for (const kind of ['toolchain', 'pack']) {
      const j = await (await fetch(`/api/library?node=${encodeURIComponent(a.node)}&view=browse&kind=${kind}&limit=200`)).json();
      const r = (j.rows || []).find(x => x.name === a.name && x.kind === kind);
      if (r) return r;
    }
    return null;
  }, { node: node?.id || '', name });
  const settled = async (test, ms) => { const t0 = Date.now(); let r = await row();
    while (!(r && test(r)) && Date.now() - t0 < ms) { await page.waitForTimeout(5000); r = await row(); } return r; };
  const job = (action, more = {}) => page.evaluate(async (a) => {
    let j = await (await fetch('/api/toolchains', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(a) })).json();
    // An agreement it installs under is accepted by name, as the page's own question is answered: said in the result.
    if (Array.isArray(j.accept) && j.accept.length) {
      const labels = j.accept.map(t => t.label);
      j = await (await fetch('/api/toolchains', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...a, accept: labels }) })).json();
      j.accepted = labels;
    }
    return j;
  }, { action, names: [name], node: node?.id || '', ...more });
  const rows = () => page.evaluate(() => { const all = [...document.querySelectorAll('.xterm-rows')]; const r = all[all.length - 1];
    return r ? [...r.children].map(d => d.textContent.replace(/\s+$/, '')).filter(Boolean) : []; });
  const pin = r => ({ kind: r.kind, program: r.version || '', installed: !!r.installed, url: r.pack?.url || r.catalog?.url || '', commit: r.pack?.commit || r.receipt?.commit || r.catalog?.commit || '',
    path: r.pack?.path || r.catalog?.path || '', bundled: r.pack?.digest || '', tree: r.receipt?.tree || '' });

  try {
    let r = node && await row();
    if (!step('listed', !!r, r ? { kind: r.kind, version: r.version, installed: !!r.installed } : { node })) return;
    if (fresh && r.installed) {
      const gone = await job('remove');
      r = await settled(x => !x.installed && !x.running && !x.queued, 600000);
      if (!step('removed', r && !r.installed, { said: gone.error || '', installed: !!r?.installed })) return;
    }
    if (update && r.installed && !r.update) {
      // What the Library offers is known once it has checked: its own Check
      // for updates, asked of every row as the page asks it.
      await page.evaluate(async (n) => { await fetch('/api/toolchains', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'check', names: [], node: n }) }); }, node.id);
      await page.waitForTimeout(10000);
      r = await settled(x => !x.running && !x.queued && (x.update || !!x.latest), 180000) || r;
    }
    let sent = null;
    if (!r.installed) {
      sent = await job('install');
      r = await settled(x => x.installed && !x.running && !x.queued, installS);
    } else if (update && r.update) {
      // The copy there is behind what the Library offers: its Update is
      // taken first, so what is walked is the pin being served.
      sent = await job('install');
      await page.waitForTimeout(8000);
      r = await settled(x => x.installed && !x.running && !x.queued && !x.update, installS);
      if (!step('updated', r && !r.update, { said: sent.error || '', version: r?.version || '', still: !!r?.update })) return;
    }
    out.pack = r ? pin(r) : null;
    if (!step('installed', r && r.installed && !r.running, { said: sent?.error || '', accepted: sent?.accepted || [], walked: sent ? (update && !fresh ? 'the update or the install' : 'the install') : 'the copy already there', version: r?.version || '' })) return;
    // How its download was checked when it was installed, in the row's own words.
    // ...or, for one its maker's own installer fetches (held installer, the
    // entry's sentence), that the entry says so.
    const v = r.verified, held = r.held || {};
    step('checked', (!!v && !!v.algo && v.algo !== 'none') || held.word === 'installer',
      { algo: v?.algo || '', where: String(v?.where || v?.why || '').slice(0, 160), held: held.word || '', said: held.word === 'installer' ? String(held.why || '').slice(0, 200) : '' });
    if (!use) { step('use', false, { said: 'no use is named for it (config/proofs/uses.json)' }); return; }
    // One real use, in an empty folder of a shell of the space on the node.
    await page.evaluate((s) => newShell(s), space);
    await page.waitForSelector('.xterm', { state: 'attached', timeout: 20000 });
    await page.waitForTimeout(8000);
    await page.evaluate(() => { const all = [...document.querySelectorAll('.xterm-helper-textarea')]; all[all.length - 1]?.focus(); });
    const b64 = Buffer.from(use + '\n').toString('base64');
    await page.keyboard.type(`clear; d=$(mktemp -d) && cd "$d" && echo ${b64} | base64 -d > use.sh && { bash -e use.sh > out 2>&1; echo WALKUSE=$?=; tail -n 4 out; }`, { delay: 3 });
    await page.keyboard.press('Enter');
    const t0 = Date.now(); let seen = await rows();
    while (!seen.some(l => /WALKUSE=\d+=/.test(l)) && Date.now() - t0 < useS) { await page.waitForTimeout(2000); seen = await rows(); }
    const hit = seen.find(l => /WALKUSE=\d+=/.test(l)) || '';
    step('use', /WALKUSE=0=/.test(hit), { said: hit, tail: seen.slice(-6).map(l => l.slice(0, 200)) });
    await page.keyboard.type('exit', { delay: 3 }); await page.keyboard.press('Enter');
    await page.waitForTimeout(1500);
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
