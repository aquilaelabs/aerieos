// A shipped coding agent's adapter follows the vetted catalog between
// releases. The catalog here is an index kept in the state (its address a
// dead one, so every read falls back to it) that pins official agent packs
// in a repository on disk: the packs this tree ships, with a higher rev and
// a model more. What is read through is what a person meets: the agents'
// table the page is handed, the models Start offers, the agent's page on
// Installed, and the audit; and that an adapter which would hold the agent
// to less is refused, in the audit too, and the one in use stays.
import { launch, newPage, ok, done, ready, URL, DIR, REPO, section, until, api } from './lib.mjs';
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 900 } });
await page.goto(URL);
await ready(page);

// The catalog's repository: the official agent packs as this tree writes them.
const repo = `${DIR}/agentcatalog`;
mkdirSync(repo, { recursive: true });
const g = (...args) => execFileSync('git', ['-C', repo, '-c', 'user.name=catalog', '-c', 'user.email=catalog@example.org', ...args], { encoding: 'utf8' }).trim();
g('init', '-q', '-b', 'main');
const shipped = id => JSON.parse(readFileSync(`${REPO}/packs/agents/${id}/bbtool.json`, 'utf8'));
// One pack written with what `change` does to its manifest, committed: the commit.
const write = (id, change, said) => {
  const m = shipped(id);
  change(m);
  mkdirSync(`${repo}/packs/agents/${id}`, { recursive: true });
  writeFileSync(`${repo}/packs/agents/${id}/bbtool.json`, JSON.stringify(m, null, 1) + '\n');
  g('add', '-A');
  g('commit', '-qm', said);
  return g('rev-parse', 'HEAD');
};
const sha = (commit, path) => createHash('sha256').update(execFileSync('git', ['-C', repo, 'archive', '--format=tar', commit, path], { maxBuffer: 64 << 20 })).digest('hex');
const entry = (id, commit, rev) => {
  const m = shipped(id);
  return { name: id, url: `file://${repo}`, commit, path: `packs/agents/${id}`, sha256: sha(commit, `packs/agents/${id}`), tier: 'official', withdrawn: false,
    about: m.about, label: m.label, maker: m.maker, platforms: m.platforms, format: m.format, framework: m.framework, held: 'installer', adapter_rev: rev, topics: ['ai'] };
};
const pin = (...packs) => writeFileSync(`${DIR}/state/catalog-index.json`, JSON.stringify({ fetched_at: 0, packs }));
const row = async id => ((await api('/api/status')).agents_table?.agents || []).find(a => a.id === id);
const audit = async action => ((await api('/api/audit?n=200')).rows || []).filter(r => r.action === action);
// The Library's read is what takes a newer adapter, behind the page.
const read = () => api('/api/library');

const before = { codex: await row('codex'), claude: await row('claude') };
const revOf = id => shipped(id).agent.rev;

await section('the catalog\'s newer adapter takes its row\'s place', async () => {
  ok(before.codex && before.codex.adapter === '' && before.codex.rev === revOf('codex') && !before.codex.models.includes('model-next'),
     `a release starts on its own rows: Codex at its shipped revision, with its shipped models (${JSON.stringify(before.codex && { adapter: before.codex.adapter, rev: before.codex.rev })})`);
  await api('/api/settings', { set: { catalog_url: 'http://127.0.0.1:9/' } });
  // No newer than the release's: nothing is fetched and nothing changes.
  const same = write('codex', () => {}, 'as shipped');
  pin(entry('codex', same, revOf('codex')));
  await read();
  ok((await audit('agent-adapter-taken')).length === 0 && (await row('codex')).adapter === '',
     'an entry whose adapter is no newer than the release\'s is passed over');

  const next = write('codex', m => { m.agent.rev = revOf('codex') + 1; m.agent.models = [...m.agent.models, 'model-next']; }, 'a model more');
  const claude = write('claude', m => { m.agent.rev = revOf('claude') + 1; m.agent.efforts = [...m.agent.efforts.filter(e => e !== 'max')]; }, 'an effort fewer');
  pin(entry('codex', next, revOf('codex') + 1), entry('claude', claude, revOf('claude') + 1));
  await read();
  const took = await until(async () => { const r = await row('codex'), c = await row('claude'); return r?.adapter === 'catalog' && c?.adapter === 'catalog' ? { r, c } : null; }, 30000, 300);
  ok(!!took && took.r.rev === revOf('codex') + 1 && took.r.models.includes('model-next') && took.r.models.length === before.codex.models.length + 1,
     `a higher rev is fetched at its pin and its adapter is the row's from then on: its models, its revision (${JSON.stringify(took && { rev: took.r.rev, last: took.r.models.at(-1) })})`);
  ok(!!took && took.r.name === before.codex.name && took.r.product === before.codex.product && took.r.command === before.codex.command && took.r.reported === before.codex.reported,
     'who the agent is stays the release\'s: its name, its program, the key a node reports it under');
  ok(!!took && took.c.rev === revOf('claude') + 1 && !took.c.efforts.includes('max') && took.c.efforts.length === before.claude.efforts.length - 1,
     `and every agent the index is ahead for is taken in the one read (Claude Code at ${took?.c.rev}, ${took?.c.efforts.length} efforts)`);
  const said = await audit('agent-adapter-taken');
  ok(said.length === 2 && said.every(r => r.who === 'catalog') && said.some(r => r.target === `codex rev ${revOf('codex')} to ${revOf('codex') + 1}`),
     `each one taken is a line in the audit, by the catalog, with the revs it moved between (${said.map(r => r.target).join('; ')})`);
  const kept = JSON.parse(readFileSync(`${DIR}/state/catalog-agents.json`, 'utf8')).agents;
  ok(kept.codex?.commit === next && kept.codex.adapter.models.includes('model-next') && kept.claude?.commit === claude,
     'what was taken is kept under the state with the commit it came from, so a restart starts on it');
});

await section('what a person meets is the adapter in use', async () => {
  // The page adopts the table from its own status read.
  await page.evaluate(() => refresh());
  await page.waitForFunction(() => agentById('codex')?.adapter === 'catalog', null, { timeout: 20000 });
  const offered = await page.evaluate(() => agentOffers(agentById('codex'), state.projects[0]).models.map(m => Array.isArray(m) ? m[0] : m));
  ok(offered.includes('model-next'), `Start offers the model the catalog added (${offered.slice(-2).join(', ')})`);
  await page.evaluate(() => openInstalledTab());
  await page.waitForFunction(() => inst && !inst.nonode && Array.isArray(inst.rows), null, { timeout: 20000 });
  const CL = '.doc .installedtab .irow[data-irow="agent:claude-code"]';
  await page.waitForSelector(`${CL} [data-instopen]`, { timeout: 20000 });
  await page.click(`${CL} [data-instopen]`);
  await page.waitForSelector('.doc .thingtab', { timeout: 10000 });
  const text = await until(async () => { const t = await page.$eval('.doc .thingtab', e => e.textContent.replace(/\s+/g, ' ')); return /vetted catalog's/.test(t) ? t : null; }, 10000, 200);
  ok(!!text && text.includes(`How it is started, guarded and signed in is the vetted catalog's, newer than this release's (revision ${revOf('claude') + 1}).`),
     `the agent's page on Installed says whose its adapter is, and its revision (${(text || '').match(/How it is started[^.]*\./)?.[0] || 'not said'})`);
});

await section('one that would hold the agent to less is refused', async () => {
  const weaker = write('codex', m => { m.agent.rev = revOf('codex') + 2; delete m.agent.hooks.events.stop; m.agent.models = ['only-this']; }, 'no stop hook');
  const claude = g('rev-parse', 'HEAD~1');
  pin(entry('codex', weaker, revOf('codex') + 2), entry('claude', claude, revOf('claude') + 1));
  await read();
  const refused = await until(async () => { const r = await audit('agent-adapter-refused'); return r.length ? r : null; }, 30000, 300);
  ok(!!refused && refused.length === 1 && refused[0].who === 'catalog' && refused[0].target === `codex rev ${revOf('codex') + 1} to ${revOf('codex') + 2}`,
     `an adapter that names no hook for an event the release's row holds is refused, a line in the audit (${(refused || []).map(r => r.target).join('; ')})`);
  const r = await row('codex');
  ok(r.adapter === 'catalog' && r.rev === revOf('codex') + 1 && r.models.includes('model-next') && !r.models.includes('only-this'),
     `...and the adapter in use stays (revision ${r.rev})`);
  await read();
  await read();
  ok((await audit('agent-adapter-refused')).length === 1, 'the same refusal is said once, however often the index is read');
  // A manifest the format refuses is refused the same way: a word no build reads in its launch.
  const odd = write('codex', m => { m.agent.rev = revOf('codex') + 3; m.agent.launch.warp = true; }, 'a word nobody reads');
  pin(entry('codex', odd, revOf('codex') + 3), entry('claude', claude, revOf('claude') + 1));
  await read();
  const two = await until(async () => { const r = await audit('agent-adapter-refused'); return r.length === 2 ? r : null; }, 30000, 300);
  ok(!!two && (await row('codex')).rev === revOf('codex') + 1, 'and one whose launch says a word this build does not read is refused whole, the row unchanged');
});

await api('/api/settings', { set: { catalog_url: 'https://raw.githubusercontent.com/aquilaelabs/aerieos-catalog/main/' } });
const errs = page.errors;
ok(errs.length === 0, `zero console errors${errs.length ? ': ' + errs.join(' | ') : ''}`);

await done(browser);
