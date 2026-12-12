// Claude Code plugins (plugins.py): what each person installed with /plugin,
// seen from the dashboard. `aerie login --list` reads each account's plugins off
// the node's disk, the agent carries its rows up on the heartbeat, and the
// controller shows a person theirs on the Profile tab and every account's in
// aerie diag. Then the two recipes that give the language-server plugins what
// they run, since a session cannot npm install -g into the store.
import { URL, launch, newPage, ok, done, ready, sleep, DIR, OWNER as ADMIN, asSession as bearer, section, holdsAgents } from './lib.mjs';
import { execFileSync } from 'node:child_process';
import { mkdirSync, writeFileSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

const base = URL.replace(/\/$/, '');
const HERE = new globalThis.URL('..', import.meta.url).pathname;
const BB = join(HERE, '..', 'aerie');
const call = async (path, body, headers = ADMIN) => {
  const r = await fetch(base + path, body === undefined ? { headers }
    : { method: 'POST', headers, body: JSON.stringify(body) });
  const t = await r.text();
  let j = {}; try { j = JSON.parse(t); } catch { /* 204 */ }
  return { status: r.status, ...j };
};
const owner = JSON.parse(readFileSync(`${DIR}/state/users.json`, 'utf8')).users.test.uid;

// ---- aerie login --list reads them off the disk --------------------------------
// Staged the way Claude Code leaves them (captured from a real install on 19
// Sep): installed_plugins.json and the account's enabledPlugins.
const homes = join(DIR, 'pluginhomes');
const stage = (uid, installed, enabled) => {
  const c = join(homes, uid, '.claude');
  mkdirSync(join(c, 'plugins'), { recursive: true });
  if (installed) writeFileSync(join(c, 'plugins', 'installed_plugins.json'), JSON.stringify({ version: 2, plugins: installed }));
  if (enabled) writeFileSync(join(c, 'settings.json'), JSON.stringify({ enabledPlugins: enabled }));
};
const inst = (scope, extra = {}) => [{ scope, installPath: '/x', version: '1.0.0',
  installedAt: '2026-09-19T00:17:53.368Z', gitCommitSha: 'c447c32', ...extra }];
stage(owner, {
  'code-simplifier@claude-plugins-official': inst('user'),
  'pyright-lsp@claude-plugins-official': inst('user'),
  'feature-dev@claude-plugins-official': inst('project', { projectPath: '/workspace/alpha' }),
}, { 'code-simplifier@claude-plugins-official': true, 'pyright-lsp@claude-plugins-official': false });
// ...and the MCP servers each agent is set up with, by name.
writeFileSync(join(homes, owner, '.claude.json'), JSON.stringify({ mcpServers: { github: { command: 'gh-mcp', env: { TOKEN: 'never-read' } } } }));
mkdirSync(join(homes, owner, '.codex'), { recursive: true });
writeFileSync(join(homes, owner, '.codex', 'config.toml'), '[mcp_servers.docs]\ncommand = "docs-mcp"\n');
stage('u_0000beef', null, null);
const listed = JSON.parse(execFileSync('bash', [BB, 'login', '--list'],
  { encoding: 'utf8', env: { ...process.env, BUILDER_USERS: homes } }));
const mine = listed.find(r => r.uid === owner), none = listed.find(r => r.uid === 'u_0000beef');
// Each agent's own, by its id: here the one whose manifest says where it keeps them.
const byId = Object.fromEntries((mine?.plugins?.claude || []).map(p => [p.id.split('@')[0], p]));
ok(mine && byId['code-simplifier']?.enabled === true && byId['pyright-lsp']?.enabled === false
   && byId['feature-dev']?.scope === 'project' && byId['feature-dev']?.project === 'alpha'
   && byId['feature-dev']?.enabled === null,
   `aerie login --list names each account's plugins, on or off, and a space's by name (${Object.keys(byId).join(', ')})`);
ok(!JSON.stringify(mine).includes('/x') && !JSON.stringify(mine).includes('c447c32'),
   '...and not where they live on the disk or what commit they came from');
ok(none && Object.keys(none.plugins || {}).length === 0, 'an account that never installed one says none, for every agent');
ok(JSON.stringify(mine?.mcp) === JSON.stringify({ claude: ['github'], codex: ['docs'] }) && !JSON.stringify(mine).includes('never-read'),
   `...and each agent's MCP servers by name, never their settings (${JSON.stringify(mine?.mcp)})`);

// ---- up the heartbeat, onto the Profile tab ---------------------------------
const shipped = (await call('/api/v1/nodes')).agent || {};
const minted = await call('/api/v1/nodes', { action: 'enroll', name: 'plugbox' });
const en = await call('/api/v1/agent/enroll', { census: { cpu: 2, mem_mb: 4096, arch: 'x86_64', system: 'linux',
    session: { up: true, term: true, user: 'bb' }, ...holdsAgents({ claude: '1.0.0', codex: '0.163.0' }) },
  version: shipped.version, digest: shipped.digest, user: 'bb' }, bearer(minted.token));
const beat = logins => call('/api/v1/agent/work', { sample: { cpu_pct: 1, logins }, running: 0, wait: 0 }, bearer(en.token));
await beat([{ ...mine, email: '' }]);
const prof = await call('/api/profile');
const here = (prof.plugins || []).find(n => n.name === 'plugbox');
ok(here && here.plugins.claude?.length === 3 && here.plugins.claude.some(p => p.id.startsWith('pyright-lsp') && p.enabled === false),
   `the heartbeat puts them on the account's profile, under the node's name and the agent's id (${here?.plugins.claude?.length} on ${here?.name})`);
const store = () => JSON.parse(readFileSync(`${DIR}/state/claude-plugins.json`, 'utf8'));
const at = store()[owner][minted.id].at;
// A write is stamped in whole seconds: the clock has to be past this one
// for a second write to show.
await sleep(1100);
await beat([{ ...mine, email: '' }]);
ok(store()[owner][minted.id].at === at, 'the same list again is not a write: a heartbeat must not cost one');

// The Installed page says them, per agent on that node (on
// each agent's row there), and says where they are changed.
await section("The Installed page says them, per agent on that node", async () => {
  const browser = await launch();
  const page = await newPage(browser, { viewport: { width: 1280, height: 900 } });
  await page.goto(URL); await ready(page);
  // Each agent's own page on the node: its Yours section.
  const PAGE = name => `.thingtab [data-instnode="${minted.id}"][data-thing="agent:${name}"]`;
  const read = name => page.evaluate(s => (document.querySelector(`${s} .agextras`)?.closest('.agpart')?.textContent || '').replace(/\s+/g, ' ').trim(), PAGE(name));
  await page.evaluate(id => openInstalledOn(id, 'claude'), minted.id);
  await page.waitForSelector(`${PAGE('claude')} .agextras`, { timeout: 15000 });
  const text = await read('claude');
  ok(/your plugins\s*code-simplifier 1\.0\.0, feature-dev 1\.0\.0 \(alpha\), pyright-lsp 1\.0\.0 off/.test(text)
     && /your MCP servers\s*github/.test(text) && /\/plugin and \/mcp in a Claude session/.test(text),
     `Claude Code's page on the node lists your plugins and MCP servers on that node, a space's plugin with its name and one switched off marked so (${text.slice(0, 140)})`);
  await page.evaluate(id => openThing(id, 'agent:codex'), minted.id);
  await page.waitForSelector(`${PAGE('codex')} .agextras`, { timeout: 15000 });
  const cx = await read('codex');
  ok(/your MCP servers\s*docs/.test(cx), `...and Codex CLI's page its MCP servers (${cx.slice(0, 80)})`);
  await page.evaluate(() => { profile = null; openProfileTab(); loadProfile(); });
  await page.waitForSelector('.doc.on #pfSave', { timeout: 15000 });
  ok(!await page.$('.doc.on [data-sect="profile:plugins"]'), 'Profile no longer has a plugins section of its own');
  ok(page.errors.length === 0, `no console errors${page.errors.length ? ': ' + page.errors[0] : ''}`);

  // Taken off the node: gone from the page.
  await beat([{ uid: owner, email: '', plugins: null, mcp: {} }]);
  await page.evaluate(id => openInstalledOn(id, 'claude'), minted.id);
  await page.evaluate(() => loadInstalled());
  // The page drawn from that read: the section from before the node said
  // none is still on the page until it is.
  await page.waitForFunction(s => { const t = (document.querySelector(`${s} .agextras`)?.closest('.agpart')?.textContent || '').replace(/\s+/g, ' ');
    return /your plugins\s*none/.test(t) && /your MCP servers\s*none/.test(t); }, PAGE('claude'), { timeout: 15000 }).catch(() => {});
  await page.waitForSelector(`${PAGE('claude')} .agextras`, { timeout: 15000 });
  const empty = await read('claude');
  ok(/your plugins\s*none/.test(empty) && /your MCP servers\s*none/.test(empty),
     `a node that says the account has none takes them off (${empty.slice(0, 60)})`);
  await browser.close();
});

// ---- aerie diag, for an administrator ----------------------------------------
await beat([{ ...mine, email: '' }]);
await section("aerie diag names every account", async () => {
  const r = await call('/api/diag', { sections: ['plugins'] });
  const row = (r.plugins || []).find(x => x.node === 'plugbox');
  ok(row && row.account === 'test' && row.plugins.includes('pyright-lsp@claude-plugins-official 1.0.0 (off)')
     && row.plugins.includes('feature-dev@claude-plugins-official 1.0.0 (space alpha)'),
     `aerie diag names every account's plugins on every node (${row ? row.plugins.length : 'none'})`);
  const out = execFileSync('bash', [BB, 'diag', 'plugins'], { encoding: 'utf8',
    env: { ...process.env, AERIE_ROLE: 'controller', AERIE_TOKEN: '', AERIE_CONTROLLER: base, DASHBOARD_AUTH: 'test:test' } });
  ok(/== plugins ==/.test(out) && /test on plugbox: .*code-simplifier/.test(out),
     `...and prints them readably (${out.trim().split('\n')[1]?.slice(0, 70)})`);
});

// ---- what the language-server plugins run -----------------------------------
await section("what the language-server plugins run", async () => {
  const cat = JSON.parse(readFileSync(join(HERE, '..', '..', 'config', 'toolchains.json'), 'utf8')).toolchains;
  const ls = cat.find(p => p.name === 'language-servers'), kt = cat.find(p => p.name === 'kotlin-lsp');
  // What it installs is a lock the row carries (pack format 5): the names
  // it asks for, each package's tarball a declared download held to its
  // sha256, and npm run with no network over what landed.
  const run = ls?.source?.run?.join(' ') || '';
  const asks = (ls?.source?.lock || []).flatMap(l => l.kind === 'npm' ? l.requirements : []);
  const got = (ls?.source?.fetch || []).filter(f => /^[0-9a-f]{64}$/.test(f.sha256 || '')).map(f => f.url);
  ok(ls && ls.layout.bin.includes('node_modules/.bin') && ls.requires.includes('node')
     && ['pyright', 'typescript-language-server', 'typescript@5'].every(n => asks.includes(n))
     && [/\/pyright\/-\/pyright-[0-9.]+\.tgz$/, /\/typescript-language-server-[0-9.]+\.tgz$/, /\/typescript-5\.[0-9.]+\.tgz$/].every(re => got.some(u => re.test(u)))
     && /npm ci --offline/.test(run) && /--ignore-scripts/.test(run) && !/npm install/.test(run),
     `the language-servers recipe puts pyright and typescript-language-server on PATH from the store, beside node, each package pinned (${got.length} tarballs)`);
  ok(kt && kt.layout.tool === 'bin/kotlin-lsp' && /ln -sfn \.\.\/server\/bin\/intellij-server/.test(kt.source.run.join(' ')),
     'kotlin-lsp is JetBrains\' server under the name the plugin runs');
  // The server's archive is pinned in the row: the version and the sha256
  // of each platform's file. An install asks nobody what is newest, so the
  // harness, which has no network, can read what one would fetch.
  const pin = kt.source.checksum;
  ok(pin.from === 'pin' && /^[0-9.]+$/.test(pin.version) && Object.keys(kt.source.url).every(p => /^[0-9a-f]{64}$/.test(pin.sha256[p])),
     `...whose archive is pinned for each platform it names (${pin.version})`);
  const ktPlan = execFileSync('bash', [BB, 'toolchains', 'plan', 'kotlin-lsp'], { encoding: 'utf8' });
  ok(ktPlan.split('\n').some(l => /^version\s/.test(l) && l.trim().endsWith(pin.version))
     && ktPlan.includes(`/kotlin-server/${pin.version}/kotlin-server-${pin.version}`),
     '...and its plan names that version and the address made from it, with nobody asked');
  const plan = execFileSync('bash', [BB, 'toolchains', 'plan', 'language-servers'], { encoding: 'utf8' });
  ok(/kind\s+command/.test(plan) && /npm ci --offline/.test(plan), 'aerie toolchains plan shows what an install would run');
});

await done();
