// engines: chromium: it opens no browser, so one run of it is every engine's
// A person's devices: an app signs in with the person's name and password
// once and holds a device token of its own (bbd_), which acts as that person
// on the device door (/api/v1/device/*) and nowhere else; a phone's is that
// person on the dashboard too. The Profile page lists the devices and
// Disconnect signs one out; an administrator sees and cuts off an account's
// on the Users page. Then the apps this controller offers from its release,
// and the door's window. No browser.
import { ok, done, until, DIR, URL, OWNER as ADMIN, asUser, section, REPO, aerie, call, asSession } from './lib.mjs';
import { execFileSync } from 'node:child_process';
import { writeFileSync, mkdirSync, rmSync } from 'node:fs';

const base = URL.replace(/\/$/, '');
const admin = async (path, body) => {
  const r = await fetch(base + path, { method: 'POST', headers: ADMIN, body: JSON.stringify(body) });
  return { status: r.status, ...(await r.json().catch(() => ({}))) };
};
const env = { ...process.env, DASHBOARD_STATE: `${DIR}/state`, WORKSPACE: `${DIR}/ws` };
const addUser = (name, pw) => aerie(['users', 'add', name, '--role', 'user'],
  { input: `${pw}\n${pw}\n`, env });
// One call on the device door: its status and body, never a throw.
const dev = async (tok, verb, body, { method = 'POST', query = '', headers = {} } = {}) => {
  const h = { ...(tok ? { Authorization: `Bearer ${tok}` } : {}), ...headers };
  if (body !== undefined) h['Content-Type'] = 'application/json';
  const r = await fetch(`${base}/api/v1/device/${verb}${query}`, { method, headers: h,
    body: body !== undefined ? JSON.stringify(body) : undefined });
  const text = await r.text();
  let json = {};
  try { json = JSON.parse(text); } catch { json = { text }; }
  return { status: r.status, ...json };
};
const signin = (username, password, name = 'TEST-PC', kind = 'pc') => dev('', 'signin', { username, password, name, kind });

// ---- an account ----------------------------------------------------------------------
const people = { 'dv.rw': 'dvrwpass1' };
for (const [n, pw] of Object.entries(people)) addUser(n, pw);
await admin('/api/users', { action: 'edit', name: 'dv.rw', projects: ['alpha'] });
const PERSON = asUser('dv.rw', people['dv.rw']);

// ---- signing in --------------------------------------------------------------------
const wrong = await signin('dv.rw', 'not-it');
ok(wrong.status === 401 && /wrong username or password/.test(wrong.error || ''), `a wrong password mints nothing (${wrong.status})`);
const odd = await signin('dv.rw', people['dv.rw'], 'ODD', 'editor');
ok(odd.status === 400 && !odd.token, `a kind of device this controller does not sign in mints nothing (${odd.status}: ${odd.error})`);
const a = await signin('dv.rw', people['dv.rw']);
ok(a.status === 200 && /^bbd_/.test(a.token || '') && a.device?.name === 'TEST-PC' && a.account === 'dv.rw',
   `a sign-in mints a device token named for the machine (${JSON.stringify({ status: a.status, device: a.device, account: a.account })})`);
const who = await dev(a.token, 'whoami', {});
ok(who.status === 200 && who.account === 'dv.rw' && who.name === 'TEST-PC' && who.door >= 1 && who.door_min <= who.door,
   `...and the token says whose it is, and the door this controller speaks (${JSON.stringify(who)})`);
const b = await signin('dv.rw', people['dv.rw'], 'LAPTOP');

// ---- each door stays shut to the other's credential ---------------------------------
const onPage = await fetch(`${base}/api/status`, { headers: { Authorization: `Bearer ${a.token}` } });
const sess = execFileSync('bash', [`${REPO}/scripts/aerie`, 'users', 'token', 'alpha', 'test'], { encoding: 'utf8', env }).trim();
const sessOnDoor = await dev(sess, 'whoami', {});
ok(onPage.status === 401 && sessOnDoor.status === 401,
   `a PC's token opens nothing on the dashboard, and a session's token nothing on the device door (${onPage.status} ${sessOnDoor.status})`);
const gone = await dev(a.token, 'sync', { action: 'state', project: 'alpha' });
ok(gone.status === 404 && /no such verb/.test(gone.error || ''), `the door has no sync of its own (${gone.status}: ${gone.error})`);

await section("a phone's token is its person on the dashboard, until it is signed out", async () => {
  const phone = await dev('', 'signin', { username: 'dv.rw', password: people['dv.rw'], name: 'PIXEL', kind: 'phone' });
  const st = tok => fetch(`${base}/api/status`, { headers: { Authorization: `Bearer ${tok}` } });
  const asPhone = await st(phone.token);
  const seen = asPhone.status === 200 ? await asPhone.json() : {};
  ok(phone.status === 200 && asPhone.status === 200 && (seen.projects || []).some(p => p.name === 'alpha'),
     `the phone's token reads the status as dv.rw, alpha among its spaces (${phone.status} ${asPhone.status})`);
  ok((await st(a.token)).status === 401, "a PC's token is no sign-in on the dashboard's own routes");
  // Its terminal's WebView signs in with a cookie, made from the token and
  // bound to the WebView's own User-Agent the app names.
  const WV = 'Mozilla/5.0 (Linux; Android 15; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/141.0 Mobile Safari/537.36';
  const web = await dev(phone.token, 'web', { ua: WV });
  const page = c => fetch(`${base}/api/status`, { headers: { Cookie: `bb_session=${c}`, 'User-Agent': WV } }).then(r => r.status);
  ok(web.status === 200 && web.cookie && await page(web.cookie) === 200
     && await fetch(`${base}/api/status`, { headers: { Cookie: `bb_session=${web.cookie}`, 'User-Agent': 'curl/8' } }).then(r => r.status) !== 200,
     `the phone's token makes its WebView's cookie, held to that browser (${web.status})`);
  ok((await dev(a.token, 'web', { ua: WV })).status === 403, "...and a PC's token makes none");
  const out = await call('/api/profile', { action: 'device-signout', device: phone.device.id }, PERSON);
  ok(out.status === 200 && (await st(phone.token)).status === 401, `signed out from Profile, the phone's token is nobody's (${JSON.stringify(out.body)})`);
});

// ---- a PC is not lent to a space ---------------------------------------
// The command of a release that lent one still asks, and is told none is,
// and a verb is refused in words; its long poll is held and given no work.
await section("an older release's PC lending is told none is lent", async () => {
  const pcApi = async body => {
    const r = await fetch(`${base}/api/pc`, { method: 'POST', headers: asSession(sess), body: JSON.stringify(body) });
    return { status: r.status, ...(await r.json()) };
  };
  const lent = await pcApi({ action: 'lent' }), run = await pcApi({ action: 'run', verb: 'build', why: 'checking' });
  const work = await dev(b.token, 'pc-work', { wait: 0 }), result = await dev(b.token, 'pc-result', { id: 'x' });
  ok(Array.isArray(lent.pcs) && !lent.pcs.length && run.status === 400 && /not part of this release/.test(run.error || '')
     && work.status === 200 && Array.isArray(work.work) && !work.work.length && result.status === 400,
     `an older command is told no PC is lent, a verb is refused in words, and the old poll gets no work (${JSON.stringify({ pcs: lent.pcs, run: run.status, work: work.status, result: result.status })})`);
});

await section("Profile lists a person's devices, and Disconnect signs one out", async () => {
  const prof = await (await fetch(`${base}/api/profile`, { headers: PERSON })).json();
  const listed = (prof.devices || []).map(d => d.name);
  ok(['TEST-PC', 'LAPTOP'].every(n => listed.includes(n)) && (prof.devices || []).every(d => !('secret_hash' in d)),
     `Profile lists the person's devices, never their secrets (${JSON.stringify(listed)})`);
  // The key of the dashboard's own certificate, which the phone app asks about.
  ok(typeof prof.cert_key === 'string' && (prof.cert_key === '' || /^([0-9A-F]{4} ){3}[0-9A-F]{4}\n([0-9A-F]{4} ){3}[0-9A-F]{4}$/.test(prof.cert_key)), `...and the key of the dashboard's certificate, as the phone app shows it (${JSON.stringify(prof.cert_key)})`);
  const out = await (await fetch(`${base}/api/profile`, { method: 'POST', headers: PERSON,
    body: JSON.stringify({ action: 'device-signout', device: a.device.id }) })).json();
  const after = await dev(a.token, 'whoami', {}), still = await dev(b.token, 'whoami', {});
  ok(out.ok && after.status === 401 && /signed out/.test(after.error || '') && still.status === 200,
     `Disconnect signs that device out at once and leaves the other (${after.status} ${still.status})`);
  const otherOut = await (await fetch(`${base}/api/profile`, { method: 'POST', headers: { ...ADMIN },
    body: JSON.stringify({ action: 'device-signout', device: b.device.id }) })).json();
  ok(otherOut.error && (await dev(b.token, 'whoami', {})).status === 200,
     `another account cannot sign a person's device out (${otherOut.error})`);
});

// ...but an administrator sees each account's devices on the Users page
// and cuts one off for them: seeing and revoking, never driving.
await section("but an administrator sees each account's devices on the Users page", async () => {
  const ul = await (await fetch(`${base}/api/users`, { headers: ADMIN })).json();
  const theirs = (ul.users || []).find(u => u.name === 'dv.rw')?.devices || [];
  const cut = await admin('/api/users', { action: 'device-signout', name: 'dv.rw', device: b.device.id });
  const asPerson = await (await fetch(`${base}/api/users`, { headers: PERSON })).json();
  ok(theirs.some(d => d.id === b.device.id) && theirs.every(d => !('secret_hash' in d)) && cut.ok
     && (await dev(b.token, 'whoami', {})).status === 401 && !(asPerson.users || []).some(u => u.devices),
     `an administrator sees an account's devices and disconnects one for them; nobody else sees them (${JSON.stringify(cut)})`);
});

// ---- the apps this controller offers, from its release --------------------------
// A release with the Android app and its sha256 file, as the release
// workflow attaches it; the controller is 0.4.0-dev, so v0.4.0 matches.
await section("the apps this controller offers, from its release", async () => {
  const { createHash } = await import('node:crypto');
  const rel = `${DIR}/release`;
  mkdirSync(rel, { recursive: true });
  const asset = (name, body, sum = createHash('sha256').update(body).digest('hex')) => {
    writeFileSync(`${rel}/${name}`, body);
    writeFileSync(`${rel}/${name}.sha256`, `${sum}  ${name}\n`);
    return [{ name, browser_download_url: `file://${rel}/${name}` },
            { name: `${name}.sha256`, browser_download_url: `file://${rel}/${name}.sha256` }];
  };
  const assets = [...asset('aerieos-app-0.4.0.apk', 'an apk')];
  // ...and its list of files, by their own bytes, signed by the key this
  // world names (run.sh): an install that names no signer takes nothing.
  const files = { 'aerieos-app-0.4.0.apk': 'an apk' };
  writeFileSync(`${rel}/SHA256SUMS`, Object.entries(files).map(([n, body]) => `${createHash('sha256').update(body).digest('hex')}  ${n}\n`).join(''));
  rmSync(`${rel}/SHA256SUMS.sig`, { force: true });
  execFileSync('ssh-keygen', ['-Y', 'sign', '-q', '-f', `${DIR}/release-key`, '-n', 'aerieos-release', `${rel}/SHA256SUMS`], { stdio: 'ignore' });
  assets.push({ name: 'SHA256SUMS', browser_download_url: `file://${rel}/SHA256SUMS` },
              { name: 'SHA256SUMS.sig', browser_download_url: `file://${rel}/SHA256SUMS.sig` });
  writeFileSync(`${DIR}/releases.json`, JSON.stringify([{ tag_name: 'v0.5.0', assets: [] }, { tag_name: 'v0.4.0', assets }]));
  const started = await admin('/api/apps', { action: 'check' });
  let v = null;
  await until(async () => { v = await (await fetch(`${base}/api/apps`, { headers: ADMIN })).json(); return !v.checking && v.checked; }, 10000, 250);
  const by = Object.fromEntries((v.apps || []).map(x => [x.name, x]));
  ok(started.ok && v.release === 'v0.4.0' && v.matched && by.android?.files.length === 1,
     `Check for updates fetches each offered app from the release matching this controller (${v.release}, ${JSON.stringify((v.apps || []).map(x => [x.name, x.files.length]))})`);
  const dl = await fetch(`${base}/apps/android/aerieos-app-0.4.0.apk`, { headers: PERSON });
  const nope = await fetch(`${base}/apps/android/..%2Fsettings.json`, { headers: PERSON });
  const anon = await fetch(`${base}/apps/android/aerieos-app-0.4.0.apk`, { redirect: 'manual' });
  ok(dl.status === 200 && await dl.text() === 'an apk' && nope.status === 404 && anon.status !== 200,
     `anybody signed in downloads it from /apps, nothing else is named there, and nobody else does (${dl.status} ${nope.status} ${anon.status})`);
  // An app from before the door's window is told to update, not half served.
  const c3 = await signin('dv.rw', people['dv.rw'], 'UPDATER');
  const old = await dev(c3.token, 'whoami', {}, { headers: { 'X-BB-Door': '0' } });
  ok(old.status === 426 && old.update && /update the app/.test(old.error || ''),
     `an app from before the door's window is told to update, not half served (${old.status}: ${old.error})`);
  // A switch moved is looked at at once: what is off goes.
  const off = await admin('/api/settings', { set: { apps_android: false } });
  // Waited for by what is checked: the look the switch starts is another
  // thread's, and "not checking" was also true in the moment before it began,
  // with the app still held.
  await until(async () => {
    v = await (await fetch(`${base}/api/apps`, { headers: ADMIN })).json();
    const x = (v.apps || []).find(y => y.name === 'android');
    return !v.checking && !x?.offered && !x?.files.length;
  }, 15000, 250);
  const an = (v.apps || []).find(x => x.name === 'android');
  const after = await fetch(`${base}/apps/android/aerieos-app-0.4.0.apk`, { headers: PERSON });
  ok(!an?.offered && !an?.files.length && after.status === 404,
     `an app switched off is no longer held or served (${JSON.stringify(off).slice(0, 60)}; ${after.status})`);
  await admin('/api/settings', { set: { apps_android: true } });
});

done();
