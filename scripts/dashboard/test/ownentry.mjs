// A developer's own entries, added by sideload from a repository, each doing
// what a shipped one does and by the same presses and calls: a toolchain (a
// bbtool.json that says kind toolchain), a coding agent (one with an agent block) and a
// Docker app. Each is filed by what it is (its shelf in the Library and on
// Installed), installed, updated through what the Update dialog reads, and
// removed. The installs are real ones on the controller's own store, by the
// calls the page's presses send; the cards are read on the page.
import { launch, newPage, ok, done, ready, URL, DIR, REPO, section, call, until, libraryShow } from './lib.mjs';
import { readFileSync, writeFileSync, mkdirSync, existsSync } from 'node:fs';
import { execFileSync } from 'node:child_process';

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 900 } });
await page.goto(URL);
await ready(page);

const api = async (path, body) => (await call(path, body)).body;
const local = () => api('/api/toolchains');
const item = (t, n) => (t.items || []).find(i => i.name === n);
const idle = () => until(async () => { const t = await local(); return t.job && t.job.running ? null : t; }, 120000, 500);
const rows = async () => (await api('/api/library')).rows || [];
const row = async key => (await rows()).find(r => `${r.kind}:${r.name}` === key);
// A pack comes from a repository: each manifest is committed to one of its
// own under the scratch world, and looked at and kept at that commit.
const git = (d, ...a) => execFileSync('git', ['-C', d, '-c', 'user.name=own', '-c', 'user.email=own@example.invalid', ...a], { encoding: 'utf8' }).trim();
const commit = (manifest, as = manifest.name) => {
  const d = `${DIR}/ownpacks/${as}`;
  if (!existsSync(`${d}/.git`)){ mkdirSync(d, { recursive: true }); git(d, 'init', '-q'); }
  writeFileSync(`${d}/bbtool.json`, JSON.stringify(manifest, null, 1));
  git(d, 'add', '-A');
  git(d, 'commit', '-q', '--allow-empty', '-m', `${as} as it stands`);
  return { url: `file://${d}`, commit: git(d, 'rev-parse', 'HEAD') };
};
const look = (manifest, as) => api('/api/toolpacks', { action: 'preview', ...commit(manifest, as) });
const keep = async manifest => {
  const at = commit(manifest);
  const seen = await api('/api/toolpacks', { action: 'preview', ...at });
  if (seen.error) return seen;
  return { seen, kept: await api('/api/toolpacks', { action: 'add', ...at }) };
};
// A program an install step writes: the tool itself, saying its version.
const tool = (name, version) => ['sh', '-c', `mkdir -p "$1/bin" && printf '#!/bin/sh\\necho ${name} ${version}\\n' > "$1/bin/${name}" && chmod 755 "$1/bin/${name}"`, 'x', '{dir}'];
const sb = (await api('/api/v1/nodes')).nodes.find(n => n.name === 'sandbox');
const card = key => `.doc.on .librarytab .lcard[data-lrow="${key}"]`;
const shelfOf = async (kind, key) => {
  await page.evaluate(id => openLibraryOn(id), sb.id);
  await page.waitForFunction(id => libNode === id && lib && Array.isArray(lib.rows), sb.id, { timeout: 20000 });
  await page.evaluate(() => loadLibrary());
  await libraryShow(page, { kind });
  await page.waitForSelector(card(key), { timeout: 20000 });
  return page.$eval(card(key), c => ({ pills: [...c.querySelectorAll('.lcmeta .pill')].map(p => p.textContent.trim()),
    acts: [...c.querySelectorAll('[data-libact]')].map(b => `${b.dataset.libact}:${b.textContent.trim()}`), kind: libKind }));
};

const ZAG = { name: 'zagc', label: 'Zag', about: 'A compiler of somebody\'s own.', kind: 'toolchain', format: 5, framework: '5.5', maker: 'Zag Project',
  platforms: ['linux/amd64', 'linux/arm64'], install: { steps: [tool('zagc', '1.0')], verify: ['{dir}/bin/zagc'], fetch: [] },
  layout: { bin: ['bin'], tool: 'bin/zagc' },
  verbs: { version: { about: 'The compiler\'s version.', usage: '', run: ['{dir}/bin/zagc'] } },
  notes: { url: 'https://zag.example.org/notes/{version}' } };

// A pasted manifest has no repository behind it, and is not kept.
const shut = await api('/api/toolpacks', { action: 'preview', text: JSON.stringify(ZAG) });
ok(/a pack is added from a repository here/.test(shut.error || ''), `a pasted manifest is refused, naming the repository it wants (${(shut.error || 'taken').slice(0, 90)})`);

await section('a toolchain of your own is a toolchain', async () => {
  const bad = await look({ ...ZAG, kind: 'agent' }, 'looked');
  ok(/kind agent is said by what a manifest carries/.test(bad.error || ''), `a kind that is not what the manifest carries is refused in a sentence (${(bad.error || '').slice(0, 110)})`);
  // A compiler need add no command under aerie tool: one that says kind
  // toolchain may name no verb, from the pack format that brought that.
  const { verbs: _none, ...bare } = ZAG;
  const six = await look({ ...bare, format: 6, framework: '6.5' }, 'looked');
  const five = await look(bare, 'looked');
  ok(!six.error && six.manifest?.kind === 'toolchain' && /names no verb is pack format 6/.test(five.error || ''),
     `...and one with no verb of its own is taken at pack format 6, and told that number at 5 (${six.error || six.manifest?.kind}; ${(five.error || '').slice(0, 90)})`);
  // A key this AerieOS does not read is passed over and named by Look, a
  // maker's own is nobody's, and one marked as going is said with what
  // replaces it.
  const slip = await look({ ...ZAG, verbz: {}, 'x-notes': 'the maker\'s own' }, 'looked');
  const drawn = m => page.evaluate(m => {
    const d = document.createElement('div');
    d.innerHTML = tpSeen({ manifest: m, here: true, nfiles: 1, commit: '' });
    return [...d.querySelectorAll('[data-tpunread], [data-tpgoing]')].map(e => e.textContent.replace(/\s+/g, ' ').trim());
  }, m);
  const said = slip.error ? [] : await drawn(slip.manifest);
  ok(!slip.error && JSON.stringify(slip.manifest.unread) === '["verbz"]' && said.length === 1 && /^Not read by this AerieOS: verbz\. /.test(said[0]),
     `a key at its top that this AerieOS does not read is passed over and named by Look, and a maker's own (x-) is not (${slip.error || said.join(' | ')})`);
  const lines = await drawn({ ...slip.manifest, unread: ['verbz', 'agent.hooks.promt_fires'] });
  ok(lines.length === 2 && /^Not read by this AerieOS: agent\.hooks\.promt_fires\. /.test(lines[1]),
     `each key it does not read is a line of its own, one inside an object by its dotted path (${lines.join(' | ')})`);
  const going = await drawn({ ...slip.manifest, unread: [], going: [{ key: 'agent.model_flag', instead: 'Say how a model is picked in agent.launch.model_args' }] });
  ok(going.length === 1 && going[0] === 'Marked as going: agent.model_flag. Say how a model is picked in agent.launch.model_args. This AerieOS still reads it.',
     `a key marked as going is said with what replaces it (${going.join(' | ')})`);
  ok((await drawn(ZAG)).length === 0, 'and a manifest with neither draws neither line');
  const { seen, kept } = await keep(ZAG);
  ok(seen.manifest?.kind === 'toolchain' && kept.pack?.name === 'zagc', `a manifest that says kind toolchain is looked at and kept (${kept.error || kept.pack?.name})`);
  const r = await row('toolchain:zagc');
  ok(r && r.tier === 'sideloaded' && !r.installed && r.verb === 'install' && !!r.pack,
     `its row is a toolchain's, sideloaded, offering Install (${JSON.stringify(r && { kind: r.kind, tier: r.tier, verb: r.verb })})`);
  ok(!(await rows()).some(x => x.kind === 'pack' && x.name === 'zagc'), 'and it is no tool pack beside that');
  const c = await shelfOf('toolchain', 'toolchain:zagc');
  ok(c.pills.includes('sideloaded') && c.acts.includes('install:Install') && c.acts.includes('edit:Edit'),
     `its card is among the Toolchains, with Install and Edit as any pack a person added (${c.acts.join(', ')})`);

  const started = await api('/api/toolchains', { action: 'install', names: ['zagc'] });
  ok(!started.error, `Install is the store's job, as a shipped toolchain's is (${started.error || 'started'})`);
  const t = await until(async () => { const x = await local(); return x.job && !x.job.running && item(x, 'zagc')?.installed ? x : null; }, 120000, 500);
  ok(!!t && item(t, 'zagc').installed, `it installs on the store (${JSON.stringify(t && { v: item(t, 'zagc').version })})`);

  // A newer version of the manifest: kept, and the store's copy is behind it.
  const two = await keep({ ...ZAG, install: { ...ZAG.install, steps: [tool('zagc', '1.1')] } });
  ok(two.kept?.replaced || two.kept?.pack, `a changed manifest is kept as its next version (${two.kept?.error || 'kept'})`);
  await api('/api/toolchains', { action: 'check', names: [] });
  await idle();
  const behind = await until(async () => { const x = await row('toolchain:zagc'); return x?.update ? x : null; }, 60000, 1000);
  ok(!!behind && behind.verb === 'update', `its row then offers the update, as any row behind what is kept does (${JSON.stringify(behind && { update: behind.update, version: behind.version, latest: behind.latest })})`);
  const plan = (await api(`/api/library?key=${encodeURIComponent('toolchain:zagc')}&update=1`)).update || {};
  ok(plan.key === 'toolchain:zagc' && /Nothing is interrupted/.test(plan.interrupts?.says || '') && Array.isArray(plan.changes) && 'accept' in plan,
     `the Update dialog is told what its update is, as for a shipped one (${JSON.stringify({ from: plan.from, to: plan.to, says: (plan.interrupts?.says || '').slice(0, 40) })})`);
  await api('/api/toolchains', { action: 'install', names: ['zagc'] });
  const now = await until(async () => { const x = await local(); const r2 = await row('toolchain:zagc'); return x.job && !x.job.running && r2 && !r2.update ? r2 : null; }, 120000, 1000);
  ok(!!now && now.installed && !now.update, 'Update is the same job, and the row is current after it');

  await api('/api/toolchains', { action: 'remove', names: ['zagc'] });
  const off = await until(async () => { const x = await local(); return x.job && !x.job.running && !item(x, 'zagc')?.installed ? x : null; }, 120000, 500);
  ok(!!off, 'Remove takes it off the store');
  const gone = await api('/api/toolpacks', { action: 'remove', name: 'zagc' });
  ok(!gone.error && !(await row('toolchain:zagc')), `and the pack itself is removed from the Library (${gone.error || 'removed'})`);
});

// The adapter of a pack's coding agent, as the format's kept manifests have one.
const KITE = { name: 'kite', label: 'Kite', about: 'A coding agent of somebody\'s own.', platforms: ['linux/amd64', 'linux/arm64'],
  install: { steps: [tool('kite', '1.0')] }, layout: { bin: ['bin'], tool: 'bin/kite' },
  agent: JSON.parse(readFileSync(`${REPO}/scripts/dashboard/unit/packformat/1/kite.json`, 'utf8')).agent };

await section('a coding agent of your own is a coding agent', async () => {
  const { seen, kept } = await keep(KITE);
  ok(!seen.error && !kept.error && seen.manifest?.kind === 'agent', `a manifest with an agent block is a coding agent, whatever it says or does not (${seen.error || kept.error || seen.manifest?.kind})`);
  let r = await row('agent:kite');
  ok(r && r.tier === 'sideloaded' && !!r.pack && /Not offered to sessions/.test(r.unoffered || ''),
     `its row is a coding agent's, and says why no session is offered it yet (${r?.unoffered || JSON.stringify(r && r.kind)})`);
  const c = await shelfOf('agent', 'agent:kite');
  ok(c.pills.includes('sideloaded') && c.acts.includes('install:Install'), `its card is among the Coding agents (${c.acts.join(', ')})`);
  ok(!((await api('/api/status')).agents_table?.agents || []).some(a => a.id === 'kite'), 'until the install offers agents from packs added here, no session may start it');
  await api('/api/settings', { set: { sideload_agents: true } });
  const offered = await until(async () => ((await api('/api/status')).agents_table?.agents || []).find(a => a.id === 'kite'), 20000, 500);
  r = await row('agent:kite');
  ok(!!offered && offered.name === 'Kite' && !r.unoffered, `with that setting on it is one of the agents a session may start, and the card stops saying otherwise (${JSON.stringify(offered && { id: offered.id, models: offered.models })})`);

  await api('/api/toolchains', { action: 'install', names: ['kite'] });
  const t = await until(async () => { const x = await local(); return x.job && !x.job.running && item(x, 'kite')?.installed ? x : null; }, 120000, 500);
  ok(!!t, 'it installs by the store\'s job, as any pack does');
  await keep({ ...KITE, install: { steps: [tool('kite', '1.1')] } });
  await api('/api/toolchains', { action: 'check', names: [] });
  await idle();
  const behind = await until(async () => { const x = await row('agent:kite'); return x?.update ? x : null; }, 60000, 1000);
  const plan = (await api(`/api/library?key=${encodeURIComponent('agent:kite')}&update=1`)).update || {};
  ok(!!behind && plan.kind === 'agent' && /No Kite session is running/.test(plan.interrupts?.says || ''),
     `its update is said as a coding agent's: what happens to its sessions (${plan.interrupts?.says || JSON.stringify(behind)})`);
  await api('/api/toolchains', { action: 'remove', names: ['kite'] });
  await until(async () => { const x = await local(); return x.job && !x.job.running && !item(x, 'kite')?.installed ? x : null; }, 120000, 500);
  const gone = await api('/api/toolpacks', { action: 'remove', name: 'kite' });
  await api('/api/settings', { set: { sideload_agents: false } });
  ok(!gone.error && !(await row('agent:kite')) && !((await api('/api/status')).agents_table?.agents || []).some(a => a.id === 'kite'),
     `removed, it is off the Library and off the agents a session may start (${gone.error || 'removed'})`);
});

await section('a Docker app of your own is an app', async () => {
  const compose = 'services:\n  ownnotes:\n    image: ghcr.io/example/ownnotes:1.2.3\n    ports:\n      - "${PORT}:8080"\n    volumes:\n      - ${DATA}:/data\n';
  const kept = await api('/api/nasapps', { action: 'add', app: 'ownnotes', name: 'Own notes', what: 'A notebook of somebody\'s own.', port: 8099, compose });
  ok(!kept.error, `an app of your own is kept from its compose file (${kept.error || 'kept'})`);
  const r = await row('app:ownnotes');
  ok(r && r.tier === 'sideloaded' && r.verb === 'install' && (r.blanks || []).includes('PORT'),
     `its row is an app's, sideloaded, with the blanks New container fills (${JSON.stringify(r && { kind: r.kind, tier: r.tier, blanks: r.blanks })})`);
  const c = await shelfOf('app', 'app:ownnotes');
  ok(c.acts.includes('install:New container') && c.acts.includes('edit:Edit'), `its card is among the Apps, with New container and Edit (${c.acts.join(', ')})`);
  const again = await api('/api/nasapps', { action: 'add', app: 'ownnotes', name: 'Own notes', what: 'A notebook, now with a newer image.', port: 8099,
                                            compose: compose.replace('1.2.3', '1.2.4'), replace: true });
  ok(!again.error && /1\.2\.4/.test((await row('app:ownnotes')).compose || ''), `Edit keeps a newer version of it (${again.error || 'kept'})`);
  const gone = await api('/api/nasapps', { action: 'remove', app: 'ownnotes' });
  ok(!gone.error && !(await row('app:ownnotes')), `and Remove takes it off the Library (${gone.error || 'removed'})`);
});

ok(page.errors.length === 0, `zero console errors (${page.errors.slice(0, 2).join(' | ')})`);
await browser.close();
done();
