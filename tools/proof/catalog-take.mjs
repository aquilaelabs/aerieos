// Keeps each named pack at the pin the catalog in use serves and installs
// it on a space's node, as the Library's Update does: a drive for `aerie
// capture shot URL OUT.png --drive tools/proof/catalog-take.mjs`. What a
// walk of a catalog pin needs first: the pin on the node.
//
// By environment: WALK_USER, WALK_PASS, WALK_OUT (the result file),
// WALK_SPACE (the space whose node takes them), TC_NAMES (the packs, by
// name, commas between).
import fs from 'node:fs';

export default async function drive(page, { url }) {
  const base = new URL(url).origin, out = { took: [] }, space = process.env.WALK_SPACE;
  await page.goto(base + '/login');
  await page.fill('#u', process.env.WALK_USER); await page.fill('#p', process.env.WALK_PASS);
  await Promise.all([page.waitForNavigation(), page.click('button[type=submit]')]);
  await page.waitForFunction(() => typeof state !== 'undefined' && state && !document.body.classList.contains('booting'), null, { timeout: 30000 });
  const names = (process.env.TC_NAMES || '').split(',').filter(Boolean);
  const post = (path, body) => page.evaluate(async (a) => { const r = await fetch(a.path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(a.body) });
    return { status: r.status, ...(await r.json().catch(() => ({}))) }; }, { path, body });
  const node = await page.evaluate((s) => (state.projects.find(p => p.name === s)?.session_nodes || []).find(k => k.where === 'node')?.id || '', space);
  const row = (name) => page.evaluate(async (a) => {
    for (const kind of ['agent', 'toolchain', 'pack', 'skills']) {
      const j = await (await fetch(`/api/library?node=${encodeURIComponent(a.node)}&view=browse&kind=${kind}&limit=200`)).json();
      const r = (j.rows || []).find(x => x.name === a.name && x.kind === kind);
      if (r) return { version: r.version, update: !!r.update, installed: !!r.installed, running: !!r.running, queued: !!r.queued, kept: r.pack?.commit || '', from: r.pack?.url || '' };
    }
    return null; }, { node, name });
  const index = await page.evaluate(async () => (await (await fetch('/api/catalog?fresh=1')).json()).index?.packs || []);
  for (const name of names) {
    const e = index.find(p => p.name === name), one = { name, pin: e?.commit || '' };
    out.took.push(one);
    if (!e) { one.error = 'the catalog in use lists no such entry'; continue; }
    const add = await post('/api/toolpacks', { action: 'add', url: e.url, commit: e.commit, sha256: e.sha256, path: e.path || '' });
    if (add.error) { one.error = add.error; continue; }
    await page.waitForTimeout(3000);
    let j = await post('/api/toolchains', { action: 'install', names: [name], node });
    // An agreement it installs under is accepted by name, and said.
    if (Array.isArray(j.accept) && j.accept.length) { one.accepted = j.accept.map(t => t.label); j = await post('/api/toolchains', { action: 'install', names: [name], node, accept: one.accepted }); }
    if (j.error) { one.error = j.error; continue; }
    const t0 = Date.now(); let r = await row(name);
    while (Date.now() - t0 < 1800000 && !(r && r.kept === e.commit && r.installed && !r.running && !r.queued && !r.update)) { await page.waitForTimeout(5000); r = await row(name); }
    one.row = r;
    one.ok = !!(r && r.kept === e.commit && r.installed && !r.update);
  }
  out.ok = out.took.length > 0 && out.took.every(t => t.ok);
  fs.writeFileSync(process.env.WALK_OUT, JSON.stringify(out, null, 1) + '\n');
}
