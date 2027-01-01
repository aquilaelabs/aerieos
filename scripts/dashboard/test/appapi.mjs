// engines: chromium: it opens no browser, so one run of it is every engine's
// The companion app's contract. apps/android/api-surface.json names every path
// the app calls and the fields it reads from each answer, and carries the
// number server.py's APP_API and the app's TARGET_API both carry. This file
// holds the running dashboard to that: a path that stops answering, a field
// that is renamed, or a number moved on one side and not the others fails
// here, before the app finds out by drawing blanks. Moving the surface is
// fine; moving it without the app is what this catches.
import { ok, done, URL, DIR, pinBreaks, OWNER as H, section, REPO, held as heldRun, until } from './lib.mjs';
import { readFileSync, writeFileSync, mkdirSync, rmSync, readdirSync, utimesSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { join } from 'node:path';
import { createRequire } from 'node:module';

const base = URL.replace(/\/$/, '');
const get = async p => { const r = await fetch(base + p, { headers: H }); return { status: r.status, body: await r.json() }; };

const surface = JSON.parse(readFileSync(join(REPO, 'apps', 'android', 'api-surface.json'), 'utf8'));
const gradle = readFileSync(join(REPO, 'apps', 'android', 'app', 'build.gradle.kts'), 'utf8');
const serverPy = readFileSync(join(REPO, 'scripts', 'dashboard', 'server.py'), 'utf8');

// ---- one number, three places -------------------------------------------------
const meta = await get('/api/meta');
const appApi = Number((gradle.match(/buildConfigField\("int", "TARGET_API", "(\d+)"\)/) || [])[1]);
const srcApi = Number((serverPy.match(/^APP_API = (\d+)/m) || [])[1]);
ok(meta.status === 200 && meta.body.api === surface.api && appApi === surface.api && srcApi === surface.api,
   `the surface number agrees everywhere: server ${meta.body.api}, source ${srcApi}, app ${appApi}, contract ${surface.api}`);
ok(typeof meta.body.version === 'string' && typeof meta.body.apk === 'string',
   '...and /api/meta names the image and where a newer app would be');
// `built` rides the same endpoint for aerie status on a node: a session
// there reads the controller's build off /api/meta, since its own env carries
// no image stamp. Not an app field (not in api-surface.json), so it does not
// move APP_API; asserted here because this is where /api/meta's shape is kept.
ok(typeof meta.body.built === 'string',
   '...and carries the build time, which aerie status on a node shows for the controller');
// Where a newer app would be is a SIGNED build when there is one, however
// new an unsigned one is: the phone's app was installed signed and Android
// will not update it with a debug build.
// AerieOS's own project is the one whose origin is its repository, whatever
// its folder is called: a folder named AerieOS with no such remote,
// holding a newer signed build, is not where the app is sent.
await section("Where a newer app would be is a SIGNED build when there is one, however", async () => {
  const self = `${DIR}/ws/bb-public`, d = `${self}/dist`;
  mkdirSync(d, { recursive: true });
  mkdirSync(`${self}/.git`, { recursive: true });
  writeFileSync(`${self}/.git/config`,
    '[core]\n\tbare = false\n[remote "origin"]\n\turl = https://github.com/aquilaelabs/aerieos.git\n'
    + '\tfetch = +refs/heads/*:refs/remotes/origin/*\n');
  const signed = 'aerieos-app-0.7.0-dev.2284-d51d651-signed.apk';
  writeFileSync(`${d}/${signed}`, 'signed');
  writeFileSync(`${d}/aerieos-app-0.7.0-dev.2290-abc1234-dirty.apk`, 'dirty');
  writeFileSync(`${d}/aerieos-app-dev.apk`, 'a debug build');
  const old = new Date(Date.now() - 3600_000);
  utimesSync(`${d}/${signed}`, old, old);
  mkdirSync(`${DIR}/ws/AerieOS/dist`, { recursive: true });
  writeFileSync(`${DIR}/ws/AerieOS/dist/aerieos-app-0.7.0-dev.9999-fffffff-signed.apk`, 'not ours');
  const meta = (await get('/api/meta')).body;
  rmSync(self, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
  rmSync(`${DIR}/ws/AerieOS`, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
  ok(meta.apk === signed, `the app is offered the signed build, not a newer unsigned one (${meta.apk})`);
  ok(meta.apk_sha256 === createHash('sha256').update('signed').digest('hex'),
     `...read from the space whose origin is AerieOS's repository, not a folder named AerieOS (${meta.apk_sha256})`);
});

// ---- an app from before the window is told so --------------------------------------------
// The app says the API it speaks in its User-Agent. One older than the
// controller still answers is refused in a sentence on every route but
// /api/meta, which is how it learns where the newer app is.
await section('an app from before the window is told so', async () => {
  const minApi = Number((serverPy.match(/^APP_API_MIN = (\d+)/m) || [])[1]);
  const as = n => ({ ...H, 'User-Agent': `AerieOS-app/0.0.1 api/${n}` });
  const ask = async (p, n, body) => { const r = await fetch(base + p, body ? { method: 'POST', headers: { ...as(n), 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : { headers: as(n) });
    return { status: r.status, body: await r.json().catch(() => ({})) }; };
  ok(minApi >= 1 && minApi <= surface.api && meta.body.api_min === minApi, `/api/meta says the oldest app API it answers, never above its own (${meta.body.api_min} of ${meta.body.api})`);
  const floor = await ask('/api/status', minApi);
  ok(floor.status === 200, `an app at the oldest it answers is answered (${floor.status})`);
  const old = await ask('/api/status', minApi - 1);
  ok(old.status === 426 && old.body.error === `this AerieOS app speaks API ${minApi - 1} and the controller needs ${minApi} or newer: update the app from its card on the controller's Library`
     && old.body.api === surface.api && old.body.api_min === minApi,
     `one from before it is refused in a sentence that says what to do (${old.status}: ${old.body.error})`);
  const write = await ask('/api/prefs', minApi - 1, { project: 'alpha', prefs: {} });
  ok(write.status === 426, `...a write as much as a read (${write.status})`);
  const where = await ask('/api/meta', minApi - 1);
  ok(where.status === 200 && typeof where.body.apk === 'string' && where.body.api_min === minApi,
     `...while /api/meta still answers it, so it can say where the newer app is (${where.status})`);
  const browser = await fetch(base + '/api/status', { headers: { ...H, 'User-Agent': 'Mozilla/5.0 (Android 14; Mobile; rv:130.0) Gecko/130.0 Firefox/130.0' } });
  ok(browser.status === 200, `a browser on the same phone is asked no such number (${browser.status})`);
});

// ---- a row in each list the app reads ----------------------------------------------
// A row's types are held only where there is a row, and the fixture leaves
// most of these lists empty, so a type changed on one went unseen.
// Each list the notebook or the tree fills gets a row here, through the verbs
// a session or a person uses; the world is put back before the next file.
await section("a row in each list the app reads", async () => {
  const ENV = { ...process.env, AERIE_ROLE: 'controller', AERIE_TOKEN: '', DASHBOARD_STATE: `${DIR}/state`,
                WORKSPACE: `${DIR}/ws`, AERIE_PROJECT: 'alpha', AERIE_ROADMAP_PROJECT: 'alpha', AERIE_BUG_PROJECT: 'alpha',
                AERIE_TESTS_PROJECT: 'alpha' };
  const bb = (...a) => execFileSync(join(REPO, 'scripts', 'aerie'), a, { env: ENV, encoding: 'utf8' });
  const post = async (p, b) => (await fetch(base + p, { method: 'POST', headers: H, body: JSON.stringify(b) })).json();
  bb('roadmap', 'add', 'a row the contract types', '--step', 'and a step');
  bb('bug', 'add', 'a row the contract types', '--area', 'contract');
  bb('rules', 'add', 'contract-row', 'A rule the contract types.', '--words', 'contract');
  // Held for the operator: the gate set to ask, and a session's add.
  await post('/api/prefs', { project: 'alpha', gate: { roadmap: 'ask' } });
  heldRun(() => bb('roadmap', 'add', 'a held row the contract types'));
  await post('/api/wiki', { project: 'alpha', action: 'save', name: 'Contract row', text: 'A page the contract types.' });
  mkdirSync(`${DIR}/ws/alpha/dist/shot`, { recursive: true });
  writeFileSync(`${DIR}/ws/alpha/dist/contract-row.apk`, 'an artifact');
  writeFileSync(`${DIR}/ws/alpha/dist/shot/contract-row.png`, 'a shot');
  const was = (await get('/api/design?project=alpha')).body;
  await post('/api/design', { project: 'alpha', action: 'save', language: was.language,
    pages: [...(was.pages || []), { name: 'a page the contract types', platform: 'web', frame: 'desktop', template: 'blank', blocks: [] }] });
  writeFileSync(`${DIR}/contract-run.log`, '[dashboard-test] == contract.mjs ==\nPASS  [+0.2s] a test the contract types\n1 passed, 0 failed in 1.0s\n');
  bb('tests', 'ingest', `${DIR}/contract-run.log`);
});

// ---- every GET the app makes answers with the fields it reads ------------------------
// Against the fixture project alpha, which has a roadmap, bugs, rules and a
// dist/ from the other files' fixtures, or empty lists, which still carry
// the keys.
let missing = [], typed = [], rowless = [];
for (const e of surface.endpoints) {
  if (e.method !== 'GET') continue;
  // A download is bytes and has no fields to check: what it owes is that the
  // path still serves the file, which is what the app's own self-update rides
  // on. Asked with a file put there for the purpose rather than whatever the
  // other suites happen to have left in alpha's dist/.
  if (e.binary) {
    mkdirSync(`${DIR}/ws/alpha/dist`, { recursive: true });
    writeFileSync(`${DIR}/ws/alpha/dist/surface-probe.bin`, 'not json\n');
    const r = await fetch(`${URL.replace(/\/$/, '')}/api/artifact?project=alpha&path=`
                          + encodeURIComponent('dist/surface-probe.bin'), { headers: H });
    const body = await r.text();
    if (r.status !== 200 || body !== 'not json\n')
      missing.push(`${e.path}: HTTP ${r.status}, ${body.slice(0, 40)}`);
    rmSync(`${DIR}/ws/alpha/dist/surface-probe.bin`, { force: true });
    continue;
  }
  // One the contract names and another suite asks: it takes an id only a
  // fixture of that suite's has, and the entry says which suite that is.
  if (e.needs) continue;
  const path = e.path.replace('project=&', 'project=alpha&').replace(/project=$/, 'project=alpha');
  const r = await get(path);
  if (r.status !== 200) { missing.push(`${e.path}: HTTP ${r.status} ${r.body?.error || ''}`); continue; }
  for (const f of e.fields || []) if (!(f in r.body)) missing.push(`${e.path}: no "${f}" in the answer`);
  // ...and each as the type the app reads it as.
  typed.push(...pinBreaks(r.body, (surface.types || {})[e.path], e.path));
  // The rows' fields, on the first row where there is one; a field pinned
  // with ? is one only some rows carry (a kind's own), so it may be absent.
  const pins = (surface.types || {})[e.path] || {};
  for (const [key, want] of Object.entries(e)) {
    if (['method', 'path', 'fields', 'actions', 'binary', 'needs'].includes(key)) continue;
    const rows = r.body[key];
    if (!Array.isArray(rows) || !rows.length) { if (Array.isArray(rows)) rowless.push(`${e.path} ${key}`); continue; }
    for (const f of want)
      if (!(f in rows[0]) && !(`${key}[].${f}?` in pins)) missing.push(`${e.path}: rows of "${key}" carry no "${f}"`);
  }
}
ok(missing.length === 0, `every path the app reads answers with the fields it draws${missing.length ? ': ' + missing.join('; ') : ''}`);
// Every row field the app reads is pinned a type, so a list the fixture
// leaves empty still says what its rows hold, and is held to it wherever a
// row turns up.
const untyped = [];
for (const e of surface.endpoints) {
  if (e.method !== 'GET' || e.needs) continue;
  const pins = (surface.types || {})[e.path] || {};
  for (const [key, want] of Object.entries(e)) {
    if (['method', 'path', 'fields', 'actions', 'binary', 'needs'].includes(key)) continue;
    for (const f of want)
      if (![`${key}[].${f}`, `${key}[].${f}?`, `${key}.${f}`].some(k => k in pins)) untyped.push(`${e.path} ${key}[].${f}`);
  }
}
ok(untyped.length === 0, `...and every row field it reads is pinned a type${untyped.length ? ': not ' + untyped.join(', ') : ''}`);
// The lists seeded above, and those another suite fills (the bell's rows,
// the phone's asks, a node's jobs and instances), held to it here when the
// world has one: which had no row this time is said, not failed.
ok(true, `the row lists with no row to type this run: ${rowless.join(', ') || 'none'}`);
// A field pinned a type is one the app reads: removed or retyped, it fails
// here until the release after the app stopped reading it (api-surface.json).
const unpinned = Object.keys(surface.types || {}).filter(p => !surface.endpoints.some(e => e.path === p && e.method === 'GET'));
ok(typed.length === 0 && unpinned.length === 0,
   `...each as the type the app reads it as${typed.length ? ': ' + typed.join('; ') : ''}${unpinned.length ? '; types for no GET: ' + unpinned.join(', ') : ''}`);

// ---- every POST action the app sends is one the server knows --------------------------
// Read from the source rather than sent: a real send would change the
// fixture. The handler for each path, or the module it calls into (a
// handler is a gate plus one call), names its actions as `act == "x"`
// or a tuple, and each one the contract lists must appear in one of them.
const DASH = join(REPO, 'scripts', 'dashboard');
const serverSrc = readdirSync(DASH).filter(f => f.endsWith('.py'))
  .map(f => readFileSync(join(DASH, f), 'utf8')).join('\n');
let unknown = [];
for (const e of surface.endpoints) {
  if (e.method !== 'POST') continue;
  for (const a of e.actions || []) {
    if (a.startsWith('(')) continue;
    if (!new RegExp(`"${a}"`).test(serverSrc)) unknown.push(`${e.path}: ${a}`);
  }
}
ok(unknown.length === 0, `every action the app posts is one the server names${unknown.length ? ': ' + unknown.join('; ') : ''}`);

// ---- the slot a start takes --------------------------------------------------------------
// The app asks before it opens a session's terminal, as the page does, and
// reads `slot` as a number. Asked for real, on a space with nothing of this
// account's running: the first slot, then the second while the first is
// held; what is not a space answers a refusal that is not a 404, which the
// app reads as a controller with no such ask.
await section("the slot a start takes", async () => {
  const ask = async body => { const r = await fetch(`${base}/api/agent/slot`, { method: 'POST', headers: { ...H, 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    return { status: r.status, body: await r.json().catch(() => ({})) }; };
  const agent = (await get('/api/status')).body.agents_table?.agents?.[0]?.id || '';
  const one = await ask({ project: 'gamma', agent, conv: '' }), two = await ask({ project: 'gamma', agent, conv: '' });
  const none = await ask({ project: 'no-such-space', agent, conv: '' });
  ok(one.status === 200 && one.body.slot === 1 && two.body.slot === 2 && none.status === 400 && !!none.body.error,
     `POST /api/agent/slot answers the slot as a number, the next while the first is held, and a refusal that is not a 404 for what is no space (${JSON.stringify([one, two, none])})`);
});

// ---- the terminal the app's WebView loads ----------------------------------------------
// The contract's /terminal is the page a session's terminal is, on /termws
// behind the same sign-in: the page answers a person signed in and nobody
// else, and a shell opened on its socket with a browser's sign-in runs what
// is typed into it.
await section("the terminal the app's WebView loads", async () => {
  const page = await fetch(`${base}/terminal?arg=sh%3A1%3Aalpha`, { headers: H });
  const body = await page.text();
  const anon = await fetch(`${base}/terminal?arg=sh%3A1%3Aalpha`, { redirect: 'manual' });
  ok(page.status === 200 && /\/termws\?/.test(body) && /vendor\/xterm\.js/.test(body) && anon.status !== 200,
     `/terminal is the terminal on a page of its own, for the app and a popped-out tab, behind the sign-in (${page.status}, signed out ${anon.status})`);
  const { connect } = createRequire(import.meta.url)('./wsclient.cjs');
  const sock = await connect(base.replace(/^http/, 'ws') + '/termws?arg=' + encodeURIComponent('sh:1:alpha') + '&cols=90&rows=20', { headers: H });
  let out = '', why = null;
  sock.on('message', b => { out += b.toString('utf8'); });
  sock.on('close', (code, w) => { why = w; });
  const plain = () => out.replace(/\x1b\[[0-9;?]*[a-zA-Z]/g, '').replace(/\s+/g, ' ');
  await until(() => why !== null || /[$#]/.test(plain()), 15000, 50);
  sock.send(Buffer.concat([Buffer.from([0]), Buffer.from('echo walk-$((6*7))\r', 'utf8')]));
  await until(() => why !== null || /walk-42/.test(plain()), 15000, 50);
  sock.close();
  ok(/walk-42/.test(plain()), `...and a shell on its socket runs what is typed (${plain().slice(-80)})`);
});

await done();
