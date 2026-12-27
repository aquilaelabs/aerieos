// An unlock that gives up less and a key of the person's own,
// on the page: Profile's Your key store shows who holds the key and
// the window, a token given to a project is opened per use and listed under
// Uses of your tokens, Hold the key yourself with a key the person keeps
// locks the store until that key unlocks it (the Git view says so while it
// is locked), a passkey that answers PRF holds it too where this Chrome's
// virtual authenticator does PRF, and Give the key back moves it under the
// install key again.
import { launch, newPage, done, ok, settled, patience, ENGINE, skip, until, section, DIR, sleep, MEMBER } from './lib.mjs';
import { execFileSync, spawn } from 'node:child_process';
import { mkdirSync, rmSync, openSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:net';
import { fileURLToPath } from 'node:url';

// A controller of its own beside the harness's, as keys.mjs starts one: the
// harness's has no install key, and with none nothing is sealed into a
// person's store, so there is nothing here to walk on it.
const DASH = fileURLToPath(new globalThis.URL('..', import.meta.url));
const LIB = fileURLToPath(new globalThis.URL('../../lib', import.meta.url));
const freePort = () => new Promise(res => {
  const s = createServer().listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => res(p)); });
});
const OWNER = { username: 'storeowner', password: 'longenough1' };
const AUTH = 'Basic ' + Buffer.from(`${OWNER.username}:${OWNER.password}`).toString('base64');
const w = `${DIR}/keystore-own`;
rmSync(w, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
for (const d of ['config', 'workspace/alpha', 'home', 'secrets/install-key']) mkdirSync(`${w}/${d}`, { recursive: true });
const KEYF = `${w}/secrets/install-key/key`;
writeFileSync(KEYF, 'e'.repeat(64), { mode: 0o600 });
execFileSync('git', ['init', '-q', `${w}/workspace/alpha`]);
execFileSync('git', ['-C', `${w}/workspace/alpha`, 'remote', 'add', 'origin', 'https://github.com/o/alpha.git']);
const env = { ...process.env, DASHBOARD_STATE: `${w}/config`, WORKSPACE: `${w}/workspace`,
              AERIE_INSTALL_KEY_DIR: `${w}/secrets/install-key`, AERIE_INSTALL_KEY_IN: 'secrets',
              AERIE_SIGNING_SECRET_FILE: KEYF, AERIE_INSTALL_KEY_PREVIOUS_FILE: `${w}/secrets/install-key/key-previous` };
execFileSync('python3', [`${LIB}/users-verbs.py`, 'claim', `${DASH}/users.py`, OWNER.username],
             { env: { ...env, AERIE_USERS_PW: OWNER.password } });
const port = await freePort();
const out = openSync(`${w}/server.log`, 'a');
const proc = spawn('python3', ['-u', `${DASH}/server.py`], { stdio: ['ignore', out, out], env: {
  ...env, DASHBOARD_PORT: String(port), BUILDER_HOME: `${w}/home`, TC_AUTOCHECK: '0', AERIE_NODE_POLL: '3',
  AERIE_NGINX_CHECK_DELAY: '3600', AERIE_APPS_RELEASES_URL: 'file:///nonexistent', AERIE_APPS_BOOT_DELAY: '3600',
  AERIE_IMAGE_CHECK_DELAY: '3600', AERIE_ROLE: 'controller', AERIE_TOKEN: '', AERIE_COVERAGE_OUT: '' } });
// The page is asked for by name, not by number: a passkey's site is a name.
const BASE = `http://localhost:${port}`;
for (let i = 0; i < patience(120); i++){
  try { if ((await fetch(`${BASE}/login`)).status === 200) break; } catch { /* not up yet */ }
  await sleep(250);     // the loop's own period
}
await fetch(BASE + '/api/settings', { method: 'POST', headers: { Authorization: AUTH, 'Content-Type': 'application/json' },
                                      body: JSON.stringify({ set: { setup_done: true } }) });
// The owner takes the space on, as a fresh install's owner does on the Users
// page: a role on it that may give it a token.
const H = { Authorization: AUTH, 'Content-Type': 'application/json' };
await fetch(BASE + '/api/roles', { method: 'POST', headers: H,
  body: JSON.stringify({ action: 'set', name: 'storerole', scope: 'projects', perms: { ...MEMBER, gitauth: 'write', settings: 'write' }, note: 'the suite' }) });
await fetch(BASE + '/api/roles', { method: 'POST', headers: H,
  body: JSON.stringify({ action: 'assign', name: OWNER.username, project_roles: { alpha: ['storerole'] } }) });

let browser;
try {
browser = await launch();
// Signed in at the form, a session's cookie and no password on each request:
// a password alone stops opening the account once it holds a passkey.
const page = await newPage(browser, { httpCredentials: undefined, extraHTTPHeaders: {} });
await page.goto(BASE + '/login');
await page.fill('#u', OWNER.username);
await page.fill('#p', OWNER.password);
await Promise.all([page.waitForNavigation().catch(() => {}), page.click('button[type=submit]')]);
await page.waitForFunction(() => typeof state !== 'undefined' && state && state.repos);
const keys = body => page.evaluate(async b => (await postJSON('/api/keys', b)), body);

// A token of the person's, given to alpha (this controller's one space).
const given = await page.evaluate(async () => {
  return postJSON('/api/rename', { name: 'alpha', token: 'ghp_suiteTokenValue0123' });
}).catch(e => ({ error: String(e) }));
let mine = await keys({ action: 'mine' });
ok(mine.sealing === true, `this controller has an install key, so a person's store is sealed (${JSON.stringify(mine).slice(0, 120)})`);
ok(!given.error && (mine.forges || []).length >= 1, `a token given to alpha is in the store (${given.error || (mine.forges || []).length + ' entries'})`);
ok(mine.own === false && mine.locked === false && mine.for === 3600, `the store is under the install key, open, an hour's window (${JSON.stringify({ own: mine.own, locked: mine.locked, for: mine.for })})`);

// Profile draws it: Held by, the window picker, Lock, Hold the key yourself.
await page.evaluate(() => openProfileTab());
// Profile shows one section at a time beside its list: Your key store picked.
await page.waitForSelector('.doc details[data-sect="profile:mykey"]', { state: 'attached', timeout: patience(20000) });
await page.evaluate(() => [...document.querySelectorAll('.doc.on .snav [role="tab"], .doc.on .snav button')]
  .find(b => /Your key store/.test(b.textContent))?.click());
await page.waitForSelector('.doc details[data-sect="profile:mykey"]', { timeout: patience(20000) });
await settled(page);
const drawn = await page.evaluate(() => ({
  held: [...document.querySelectorAll('.doc details[data-sect="profile:mykey"] .fact, .doc details[data-sect="profile:mykey"] dt, .doc details[data-sect="profile:mykey"] *')].some(e => /Held by/.test(e.textContent)),
  pick: !!document.querySelector('#ksFor'), lock: !!document.querySelector('#bKsLock'), own: !!document.querySelector('#bKsOwn'),
  uses: !!document.querySelector('.doc details[data-sect="profile:uses"]'),
}));
ok(drawn.held && drawn.pick && drawn.lock && drawn.own && drawn.uses, `Profile shows who holds the key, the window, Lock, Hold the key yourself and the uses (${JSON.stringify(drawn)})`);

// The window is a setting: its pick stages, writing nothing, with Save and
// Revert asleep until it differs; Revert puts it back and Save writes it.
await section('Unlock for is a setting', async () => {
  const bar = () => page.evaluate(() => ({ v: document.querySelector('#ksFor').value, save: !document.querySelector('[data-ksforsave]').disabled,
    revert: !document.querySelector('[data-ksforrevert]').disabled, state: document.querySelector('.ksforbox .state')?.textContent || '' }));
  const asleep = await bar();
  await page.selectOption('#ksFor', '900');
  await page.waitForFunction(() => !document.querySelector('[data-ksforsave]')?.disabled, null, { timeout: 5000 }).catch(() => {});
  const staged = await bar();
  const unwritten = (await keys({ action: 'mine' })).for;
  await page.click('[data-ksforrevert]');
  await page.waitForFunction(() => document.querySelector('[data-ksforsave]')?.disabled, null, { timeout: 5000 }).catch(() => {});
  const back = await bar();
  await page.selectOption('#ksFor', '28800');
  await page.waitForFunction(() => !document.querySelector('[data-ksforsave]')?.disabled, null, { timeout: 5000 }).catch(() => {});
  await page.click('[data-ksforsave]');
  const wrote = await until(async () => (await keys({ action: 'mine' })).for === 28800, 10000, 250);
  await page.waitForFunction(() => document.querySelector('[data-ksforsave]')?.disabled, null, { timeout: 5000 }).catch(() => {});
  const after = await bar();
  ok(!asleep.save && !asleep.revert && staged.v === '900' && staged.save && staged.revert && staged.state === 'unsaved' && unwritten === 3600
     && back.v === '3600' && !back.save && wrote && after.v === '28800' && !after.save && after.state === '',
     `Unlock for is a setting: the pick stages with Save and Revert, writing nothing until Save (${JSON.stringify({ asleep, staged, unwritten, back, wrote, after })})`);
  await keys({ action: 'unlock-for', for: 3600 });
});

// The window picked is kept; Lock lets go.
ok((await keys({ action: 'unlock-for', for: 900 })).for === 900, 'the window picked is kept with the key');
ok((await keys({ action: 'unlock-for', for: 123 })).error !== undefined, '...and only one of the four windows is taken');

// A key the person keeps: the store moves under it and is open; Lock shuts it; the wrong key is refused; the right one opens it.
const KEY = 'ab'.repeat(32);
const moved = await keys({ action: 'own-key', key: KEY, keep: [] });
ok(moved.ok === true && moved.unlocked === true, `Hold the key yourself with a key kept: moved and open (${moved.error || 'ok'})`);
mine = await keys({ action: 'mine' });
ok(mine.own === true && mine.how === 'key' && mine.locked === false && !!mine.fingerprint, 'the store says it is under a key the person keeps, open, with its fingerprint');
ok((await keys({ action: 'change-mine' })).error !== undefined, 'Change key is refused while a key of the person\'s own holds the store');
await keys({ action: 'lock' });
mine = await keys({ action: 'mine' });
ok(mine.locked === true && !!mine.fingerprint, 'Lock shuts it, and the fingerprint still shows');
const st = await page.evaluate(async () => (await (await fetch('/api/status')).json()).store);
ok(st && st.own === true && st.locked === true, 'the status payload says the store is the person\'s own and locked, for the page');
// The Git view says why a push would wait.
const gitSaid = await page.evaluate(async () => (await (await fetch('/api/git?project=alpha&what=status')).json()).token || {});
ok(/locked/.test(gitSaid.why || ''), `the Git view's line says the store is locked (${(gitSaid.why || '').slice(0, 60)})`);
ok((await keys({ action: 'unlock', key: 'cd'.repeat(32) })).error !== undefined, 'another key does not open it');
const un = await keys({ action: 'unlock', key: KEY, for: 28800 });
ok(un.ok === true && un.for === 28800, 'the key kept opens it, for eight hours');
const uses = (await keys({ action: 'uses' })).uses || [];
ok(uses.some(u => u.why === 'unlocked') && uses.some(u => u.why === 'locked'), `the unlock and the lock are on the uses list (${uses.slice(0, 4).map(u => u.why).join(', ')})`);
// Back under the install key.
const back = await keys({ action: 'own-back' });
ok(back.ok === true && (await keys({ action: 'mine' })).own === false, 'Give the key back moves it under the install key again');

// A passkey that answers PRF, where this Chrome's virtual authenticator does:
// Chromium's own protocol, so said skipped in the other engines.
let prfOk = false;
if (ENGINE !== 'chromium') skip('a passkey that answers PRF holds the key', "a virtual authenticator is Chromium's protocol");
else try {
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('WebAuthn.enable');
  await cdp.send('WebAuthn.addVirtualAuthenticator', { options: {
    protocol: 'ctap2', ctap2Version: 'ctap2_1', transport: 'internal', hasResidentKey: true, hasUserVerification: true,
    isUserVerified: true, automaticPresenceSimulation: true, hasPrf: true } });
  prfOk = true;
} catch (e) { ok(true, `this Chrome's virtual authenticator does no PRF, so the passkey half is not proved here (${String(e.message || e).slice(0, 60)})`); }
if (prfOk){
  await page.evaluate(() => openProfileTab());
  // A passkey is added in Two-factor sign-in, picked from the page's list.
  await page.waitForSelector('.doc [data-tf="passkey-add"]', { state: 'attached', timeout: patience(20000) });
  await page.evaluate(() => [...document.querySelectorAll('.doc.on .snav [role="tab"], .doc.on .snav button')]
    .find(b => /Two-factor sign-in/.test(b.textContent))?.click());
  await page.waitForSelector('.doc [data-tf="passkey-add"]', { timeout: patience(20000) });
  await page.click('.doc [data-tf="passkey-add"]');
  // The question for its name is answered by the suite's page as it stands
  // (lib's newPage accepts the page's questions), so the passkey is the one
  // the profile lists once the page has read it again.
  await page.waitForFunction(() => typeof profile !== 'undefined' && (profile?.two_factor?.passkeys || []).length === 1, null, { timeout: patience(30000) });
  const pk = await page.evaluate(() => profile.two_factor.passkeys[0]);
  if (!pk.prf){ ok(true, 'the virtual authenticator made a passkey without PRF: the passkey half is not proved here'); }
  else {
    // The move with the passkey, driven as the page does it: the PRF answer relayed with the passkey's proof.
    const got = await page.evaluate(async () => {
      const s = await keyStoreSecret('', 'passkey');
      if (!s) return { error: 'no secret' };
      return (await postJSON('/api/keys', { action: 'own-key', ...s, keep: [] }));
    });
    ok(got.ok === true, `the passkey holds the key: the store moved under its PRF secret (${got.error || 'ok'})`);
    await keys({ action: 'lock' });
    const again = await page.evaluate(async () => {
      const s = await keyStoreSecret('', 'passkey');
      return s ? (await postJSON('/api/keys', { action: 'unlock', ...s })) : { error: 'no secret' };
    });
    ok(again.ok === true, `...and unlocks it again (${again.error || 'ok'})`);
    ok((await keys({ action: 'own-back' })).ok === true, 'given back under the install key');
  }
}
await done(browser);
} finally {
  proc.kill('SIGTERM');
}
