// engines: chromium: it opens no browser, so one run of it is every engine's
// The session command's contract. The aerie a session runs is the copy its
// node holds, which may be a build older than the controller, so what it
// asks and what it reads from each answer is written down in
// test/session-api.json, call by call, and held here to the running
// controller: a route a session's command calls only ever gains fields. A
// field the command reads that the contract does not pin fails too, so the
// file is the whole of what it reads and not a sample. What a call needs
// that this fixture does not have (a node, a cluster, a write) is said in
// its `needs`, with the suite that has it.
import { ok, done, URL, DIR, REPO, pinBreaks, asSession, section, aerie } from './lib.mjs';
import { readFileSync, readdirSync, existsSync } from 'node:fs';
import { join } from 'node:path';

const base = URL.replace(/\/$/, '');
const pins = JSON.parse(readFileSync(join(REPO, 'scripts', 'dashboard', 'test', 'session-api.json'), 'utf8'));
const serverPy = readFileSync(join(REPO, 'scripts', 'dashboard', 'server.py'), 'utf8');
const token = aerie(['users', 'token', 'alpha', 'test'], { env: { DASHBOARD_STATE: `${DIR}/state`, WORKSPACE: `${DIR}/ws` } }).trim();
const as = { ...asSession(token), 'X-Session-Api': String(pins.api) };
const nameOf = e => [e.method, e.path, e.sends?.action || e.sends?.kind || e.ask && typeof e.ask === 'string' && e.ask || ''].filter(Boolean).join(' ');

// ---- the files the command is written in ---------------------------------------------------
// The same set docs/api.md reads its "a session's command" from (tools/api-doc.py).
const under = (dir, keep) => existsSync(join(REPO, dir)) ? readdirSync(join(REPO, dir)).filter(keep).map(f => `${dir}/${f}`) : [];
const COMMAND = ['scripts/aerie', ...under('scripts/lib', f => /\.(py|sh)$/.test(f)), ...under('scripts/dashboard', f => /^bb-/.test(f)),
  ...under('nodes', f => /^bb-/.test(f)), ...under('scripts/agent/aerieos_agent', f => /\.py$/.test(f))];
const text = Object.fromEntries(COMMAND.map(f => [f, readFileSync(join(REPO, f), 'utf8')]));
const names = (body, path) => new RegExp(path.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '(?![A-Za-z0-9_-])').test(body);
const callers = path => COMMAND.filter(f => names(text[f], path));
// The keys a file takes out of an answer: got.get("key") and got["key"].
const keysRead = files => {
  const out = new Set();
  for (const f of files) for (const m of text[f].matchAll(/(?:\.get\(\s*|\[\s*)["']([A-Za-z_][A-Za-z0-9_-]*)["']/g)) out.add(m[1]);
  return out;
};

// ---- the routes a session's token reaches, from the route record ---------------------------
const routes = [];
for (const chunk of serverPy.slice(serverPy.indexOf('\nROUTES = ('), serverPy.indexOf('\nSESSION_ROUTES = ')).split('\n    Route(').slice(1)) {
  const m = /^"(GET|POST)", "(exact|prefix)", "([^"]+)", "(\w+)"/.exec(chunk);
  const sess = /\bsession=(True|\()/.exec(chunk);
  if (!m || !sess) continue;
  const actions = sess[1] === '(' ? [...chunk.slice(chunk.indexOf('session=(')).split(')')[0].matchAll(/"([^"]+)"/g)].map(a => a[1]) : null;
  routes.push({ method: m[1], path: m[3], handler: m[4], actions });
}

await section('the contract is every route a session reaches, and every caller of each', async () => {
  ok(routes.length >= 40, `the route record names the routes a session's token reaches (${routes.length})`);
  // A route kept only to refuse an earlier release's command is in the
  // contract's refuses list, not its endpoints: for as long as the route
  // stands, where the dropped list holds a name for one release only.
  const dropped = r => (pins.refuses || []).includes(`${r.method} ${r.path}`)
    || (pins.dropped || []).some(d => d.startsWith(`endpoints: ${r.method} ${r.path} `));
  const unpinned = routes.filter(r => !dropped(r) && !pins.endpoints.some(e => e.method === r.method && e.path === r.path)).map(r => `${r.method} ${r.path}`);
  const strange = pins.endpoints.filter(e => !routes.some(r => e.method === r.method && e.path === r.path)).map(nameOf);
  ok(unpinned.length === 0 && strange.length === 0,
     `every one of them is in the contract, and the contract names no other${unpinned.length ? ': not pinned ' + unpinned.join(', ') : ''}${strange.length ? ': no such route ' + strange.join(', ') : ''}`);
  const twice = pins.endpoints.map(nameOf).filter((n, i, all) => all.indexOf(n) !== i);
  ok(twice.length === 0, `each call is named once${twice.length ? ': twice ' + twice.join(', ') : ''}`);
  // A route kept answering for the command of a release before this one,
  // which no file of this command names, says so by naming no caller.
  const kept = r => pins.endpoints.filter(e => e.method === r.method && e.path === r.path).every(e => !(e.by || []).length);
  const nobody = routes.filter(r => !callers(r.path).length && !kept(r)).map(r => `${r.method} ${r.path}`);
  ok(nobody.length === 0, `each is a path some file of the command names${nobody.length ? ': nobody names ' + nobody.join(', ') : ''}`);
  const by = pins.endpoints.filter(e => JSON.stringify(e.by || []) !== JSON.stringify(callers(e.path))).map(e => `${nameOf(e)} (${callers(e.path).join(', ')})`);
  ok(by.length === 0, `...and its entry says which, by file${by.length ? ': not ' + by.slice(0, 6).join('; ') : ''}`);
  // An action the command sends is one the server still takes from a session.
  const refused = [], unknown = [];
  for (const e of pins.endpoints) {
    const act = e.sends?.action;
    if (!act) continue;
    const r = routes.find(x => x.method === e.method && x.path === e.path);
    if (r?.actions && !r.actions.includes(act)) refused.push(nameOf(e));
    if (!new RegExp(`["']${act}["']`).test(serverPy) && !readdirSync(join(REPO, 'scripts', 'dashboard')).filter(f => f.endsWith('.py'))
      .some(f => new RegExp(`["']${act}["']`).test(readFileSync(join(REPO, 'scripts', 'dashboard', f), 'utf8')))) unknown.push(nameOf(e));
  }
  ok(refused.length === 0 && unknown.length === 0,
     `every action the command sends is one the server names, and one a session may send${refused.length ? ': refused ' + refused.join(', ') : ''}${unknown.length ? ': unknown ' + unknown.join(', ') : ''}`);
  const loose = pins.endpoints.filter(e => !('ask' in e) && !(e.needs && e.suite && existsSync(join(REPO, 'scripts', 'dashboard', 'test', e.suite))
    && readFileSync(join(REPO, 'scripts', 'dashboard', 'test', e.suite), 'utf8').includes(e.path))).map(nameOf);
  ok(loose.length === 0, `a call not asked here says what it needs and the suite that has it, which names the route${loose.length ? ': not ' + loose.slice(0, 8).join(', ') : ''}`);
});

// ---- every call asked here answers with the fields the command reads -----------------------
const kind = v => v === null ? 'null' : Array.isArray(v) ? 'array' : typeof v;
// What of an answer the files read: its own fields, the fields of a list's
// rows, and the fields of an object one level in, each with its type.
const derive = (body, read) => {
  const out = {};
  for (const [k, v] of Object.entries(body || {})) {
    if (!read.has(k)) continue;
    out[k] = kind(v);
    if (Array.isArray(v) && v.length && v.every(r => r && typeof r === 'object' && !Array.isArray(r))) {
      for (const f of new Set(v.flatMap(r => Object.keys(r)))) {
        if (!read.has(f)) continue;
        const kinds = [...new Set(v.filter(r => f in r).map(r => kind(r[f])))].sort().join('|');
        out[`${k}[].${f}${v.every(r => f in r) ? '' : '?'}`] = kinds;
      }
    } else if (v && typeof v === 'object' && !Array.isArray(v)) {
      for (const [f, w] of Object.entries(v)) if (read.has(f)) out[`${k}.${f}`] = kind(w);
    }
  }
  return out;
};
const PRINT = !!process.env.AERIE_SESSION_PINS_PRINT;
const printed = {};
await section('every call asked here answers with the fields the command reads', async () => {
  const problems = [], unread = [];
  let n = 0;
  for (const e of pins.endpoints) {
    if (!('ask' in e)) continue;
    const key = nameOf(e);
    const r = e.method === 'GET' ? await fetch(base + e.path + e.ask, { headers: as })
      : await fetch(base + e.path, { method: 'POST', headers: as, body: JSON.stringify(e.ask) });
    let body = null;
    try { body = await r.json(); } catch { body = null; }
    n += 1;
    if (r.status !== (e.status || 200) || !body || typeof body !== 'object') { problems.push(`${key}: HTTP ${r.status} ${body?.error || ''}`); if (PRINT) printed[key] = { status: r.status, error: body?.error }; continue; }
    const read = derive(body, keysRead(e.by || []));
    if (PRINT) printed[key] = { reads: read, has: Object.keys(body) };
    problems.push(...pinBreaks(body, e.reads, key));
    // A field the command's files read and the contract does not pin.
    const pinned = new Set(Object.keys(e.reads || {}).map(k => k.replace(/\?$/, '')));
    for (const k of Object.keys(read)) if (!pinned.has(k.replace(/\?$/, ''))) unread.push(`${key}: "${k}": "${read[k]}"`);
  }
  if (PRINT) console.log('PINS ' + JSON.stringify(printed));
  ok(problems.length === 0, `each answers with what the contract pins, as typed (${n} asked)${problems.length ? ': ' + problems.join('; ') : ''}`);
  ok(unread.length === 0, `...and the contract pins every field of them the command's files read${unread.length ? ': add ' + unread.slice(0, 12).join('; ') : ''}`);
});

// ---- the checker refuses what it should ------------------------------------------------------
await section('the derivation reads what a file reads', async () => {
  const d = derive({ a: 1, b: 'x', rows: [{ id: 'j1', n: 1 }, { id: 'j2' }], box: { on: true, off: 1 }, skip: 2 }, new Set(['a', 'rows', 'id', 'n', 'box', 'on']));
  ok(JSON.stringify(d) === JSON.stringify({ a: 'number', rows: 'array', 'rows[].id': 'string', 'rows[].n?': 'number', box: 'object', 'box.on': 'boolean' }),
     `a field, a row's field (one only some rows carry marked so) and an object's field, never one no file names (${JSON.stringify(d)})`);
  ok(pinBreaks({ a: 'one', rows: [{ id: 3 }] }, { a: 'number', 'rows[].id': 'string' }, 't').length === 2, 'and a pin fails on a type changed, on the answer and on a row');
});

await done();
