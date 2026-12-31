// engines: chromium: it opens no browser, so one run of it is every engine's
// The controller's diagnostics (diag.py, POST /api/diag, aerie diag). No
// browser: it is the gate and the report, asked for with real credentials.
// An administrator reads it anywhere. No session reads it, whoever's it is:
// the diagnostics, the trace, the reports and a machine's log each answer a
// session with the one sentence that says where they are read. Whatever it
// returns carries no credential. Nothing it makes is left behind, and what
// it touches is put back: the accounts and the project's node.
import { ok, done, URL, DIR, asUser as basic, OWNER as ADMIN, asSession as bearer, section } from './lib.mjs';
import { execFileSync } from 'node:child_process';
import { join } from 'node:path';

const base = URL.replace(/\/$/, '');
const HERE = new globalThis.URL('..', import.meta.url).pathname;
const call = async (path, body, headers = ADMIN) => {
  const r = await fetch(base + path, body === undefined ? { headers }
    : { method: 'POST', headers, body: JSON.stringify(body) });
  return { status: r.status, body: await r.json().catch(() => ({})) };
};
const usersPy = code => execFileSync('python3', ['-c', `
import importlib.util, json
spec = importlib.util.spec_from_file_location("users", ${JSON.stringify(join(HERE, 'users.py'))})
u = importlib.util.module_from_spec(spec); spec.loader.exec_module(u)
u.configure(state=${JSON.stringify(join(DIR, 'state'))}, write_json=lambda p, d: (open(str(p) + ".new", "w").write(json.dumps(d)), __import__("os").replace(str(p) + ".new", str(p))))
${code}`], { encoding: 'utf8' }).trim();
const ownerUid = usersPy('print(next(r["uid"] for r in u.load()["users"].values() if r.get("role") == "owner"))');
const tok = uid => usersPy(`print(u.mint_session("alpha", uid=${JSON.stringify(uid)}))`);
const CRED = /bb[a-z]_[A-Za-z0-9_-]{8,}|gh[pousr]_[A-Za-z0-9]{16,}|password\s*[:=]\s*\S{6,}/;

// ---- an administrator ------------------------------------------------------
await section("an administrator", async () => {
  const r = await call('/api/diag', {});
  const secs = Object.keys(r.body).filter(k => k !== 'at');
  ok(r.status === 200 && ['controller', 'images', 'settings', 'doctor', 'nodes', 'jobs', 'errors', 'audit']
       .every(s => secs.includes(s)),
     `an administrator reads the whole report (${r.status}: ${secs.join(',')})`);
  ok(typeof r.body.tunnel?.running === 'boolean' && typeof r.body.tunnel?.registered === 'boolean'
     && Array.isArray(r.body.tunnel?.tail) && !('ids' in r.body.tunnel),
     `...the home tunnel's state among it, with nothing of its token (${JSON.stringify(r.body.tunnel)})`);
  ok(typeof r.body.controller?.agent_shipped === 'string' && 'setup_done' in (r.body.settings || {}) && !('debug_mode' in r.body.settings) && !('offer_unvetted' in r.body.settings)
     && Array.isArray(r.body.doctor?.checks) && typeof r.body.jobs?.last_24h === 'object',
     '...with the build it ships, the switches, the doctor and the jobs in it');
  const one = await call('/api/diag', { sections: ['nodes'] });
  ok(one.status === 200 && Array.isArray(one.body.nodes) && !('audit' in one.body),
     '...or only the sections asked for');
  // An unknown one is said, not quietly answered with everything.
  const bad = await call('/api/diag', { sections: ['nodes', 'nosuch'] });
  ok(bad.status === 400 && /no section nosuch: the sections are/.test(bad.body.error || ''),
     `...and an unknown one is refused, naming the sections there are (${bad.status}: ${(bad.body.error || '').slice(0, 60)})`);
  ok(!CRED.test(JSON.stringify(r.body)), 'and nothing in it is shaped like a credential');
});

// aerie diag, the way a person reads it: the verb against this server.
await section("aerie diag, the way a person reads it", async () => {
  const out = (() => { try {
    return execFileSync('bash', [join(HERE, '..', 'aerie'), 'diag', 'controller', 'nodes', 'jobs'],
      { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'],
        env: { ...process.env, AERIE_ROLE: 'controller', AERIE_TOKEN: '', AERIE_CONTROLLER: base,
               DASHBOARD_AUTH: 'test:test' } });
  } catch (e) { return `EXIT ${e.status}: ${e.stdout || ''}${e.stderr || ''}`; } })();
  ok(/== controller ==/.test(out) && /ships agent/.test(out) && /== jobs ==/.test(out)
     && /last 24h:/.test(out) && !/== audit ==/.test(out),
     `aerie diag prints the sections asked for, readably (${out.trim().split('\n').slice(0, 3).join(' | ').slice(0, 90)})`);
});

// The redactor on its own, over the shapes it exists for.
await section("The redactor on its own, over the shapes it exists for", async () => {
  const out = execFileSync('python3', ['-c', `
import importlib.util
spec = importlib.util.spec_from_file_location("diag", ${JSON.stringify(join(HERE, 'diag.py'))})
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
print(m.redact("GET /x?t=bbs_abcdefgh1234 Authorization: Bearer abc.def.ghi password=hunter22 ghp_0123456789abcdefABCD kept words"))
`], { encoding: 'utf8' }).trim();
  ok(!CRED.test(out) && !/hunter22|abc\.def\.ghi/.test(out) && /kept words/.test(out),
     `the redactor takes tokens, headers and passwords out and leaves the words (${out})`);
});

// ---- a session reads none --------------------------------------------------
// Whoever's the session is, the owner's included, and whatever is asked: the
// diagnostics, a node's own job, the trace, the reports, a machine's log.
await section("a session reads none", async () => {
  const prefsPy = code => execFileSync('python3', ['-c', `
import importlib.util, json
spec = importlib.util.spec_from_file_location("prefs", ${JSON.stringify(join(HERE, 'prefs.py'))})
p = importlib.util.module_from_spec(spec); spec.loader.exec_module(p)
p.configure(state=${JSON.stringify(join(DIR, 'state'))}, write_json=lambda f, d: (open(str(f) + ".new", "w").write(json.dumps(d)), __import__("os").replace(str(f) + ".new", str(f))))
${code}`], { encoding: 'utf8' }).trim();
  const node = ((await call('/api/v1/nodes')).body.nodes || []).find(x => x.kind === 'agent' && x.state !== 'retired');
  ok(!!node, `the harness has an agent node to ask from (${node?.name})`);
  const wasNode = prefsPy('print(p.get("alpha").get("node") or "")');
  await call('/api/prefs', { project: 'alpha', node: node.id });
  const mk = (name, role) => usersPy(`
d = u.load()
uid = u.mint_uid()
d["users"]["${name}"] = {"uid": uid, "role": "${role}", "projects": ["alpha"],
                        "prefs": {"full_name": "${name}", "email": "${name}@example.invalid"},
                        "password": u.hash_password("${name}-pw"), "created": 0, "seen": 0}
u._save(d)
print(uid)`);
  const plainUid = mk('diag.plain', 'user'), adminUid = mk('diag.admin', 'admin');
  const asOwner = bearer(tok(ownerUid)), asPlain = bearer(tok(plainUid)), asAdmin = bearer(tok(adminUid));
  const ELSEWHERE = /a session reads no controller's diagnostics and no machine's log: a person downloads them .*aerie diag read FILE/;

  for (const [whose, as] of [['the owner', asOwner], ['an administrator', asAdmin], ['a plain account', asPlain]]){
    const r = await call('/api/diag', {}, as);
    ok(r.status === 403 && ELSEWHERE.test(r.body.error || ''), `${whose}'s session is refused the diagnostics, told where they are read (${r.status}: ${(r.body.error || '').slice(0, 70)})`);
  }
  let r = await call('/api/nodelog', { node: node.id, stream: 'agent' }, asOwner);
  ok(r.status === 403 && ELSEWHERE.test(r.body.error || ''), `...and a machine's log the same (${r.status})`);
  r = await call('/api/trace?since=0', undefined, asOwner);
  ok(r.status === 403 && ELSEWHERE.test(r.body.error || ''), `...and the trace of what the controller was asked (${r.status})`);
  r = await call('/api/reports', { action: 'list' }, asOwner);
  ok(r.status === 403 && ELSEWHERE.test(r.body.error || ''), `...and the reports other sessions made (${r.status})`);
  // No grant a space could be given for them is taken: the fields are no
  // setting of a space's any more.
  r = await call('/api/prefs', { project: 'alpha', diag: true, log_from: [node.id] });
  const kept = prefsPy('g = p.get("alpha"); print("diag" in g or "log_from" in g)');
  ok(kept === 'False', `a space keeps no grant of them, whatever a save names (${r.status}, kept ${kept})`);
  // A node's own job is no session's to open, by its id or in a listing.
  const sysJob = execFileSync('python3', ['-c', `
import importlib.util, json
spec = importlib.util.spec_from_file_location('nodes', ${JSON.stringify(join(HERE, 'nodes.py'))})
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
m.configure(state=${JSON.stringify(join(DIR, 'state'))})
print(json.dumps(m.job_add('system', {'node': '${node.id}'}, 'exec', {'argv': ['echo', 'password=hunter22']})))`],
    { encoding: 'utf8' }).trim().split('\n').pop();
  const jid = JSON.parse(sysJob).job;
  r = await call(`/api/v1/jobs?id=${jid}`, undefined, asOwner);
  ok(r.status === 404, `a node's own job is not a session's to open, the owner's included, as for a typo (${r.status})`);
  r = await call(`/api/v1/jobs?node=${node.id}&n=50`, undefined, asOwner);
  ok(!(r.body.jobs || []).some(j => j.id === jid), '...nor in the listing');
  await call('/api/v1/jobs', { action: 'cancel', id: jid });
  // A person still reads the report: an administrator with a password, in
  // the dashboard, and a plain account does not.
  r = await call('/api/diag', {}, basic('diag.admin', 'diag.admin-pw'));
  ok(r.status === 200, `an administrator with a password reads it, in the dashboard (${r.status})`);
  r = await call('/api/diag', {}, basic('diag.plain', 'diag.plain-pw'));
  ok(r.status === 403, `...and a plain account does not (${r.status})`);
  const can = acc => call('/api/status', undefined, basic(acc, `${acc}-pw`)).then(x => x.body?.can?.debug);
  ok(await can('diag.admin') === true && await can('diag.plain') === false,
     'the status gives an administrator the reading of a machine\'s logs and a plain account none');

  // Everything back as it was found.
  await call('/api/prefs', { project: 'alpha', node: wasNode });
  usersPy('d = u.load(); d["users"].pop("diag.plain", None); d["users"].pop("diag.admin", None); u._save(d)');
  ok(prefsPy('print(p.get("alpha").get("node") or "")') === wasNode,
     `...and what it touched is as it was: alpha's node (${wasNode || 'none'})`);
});

await done();
