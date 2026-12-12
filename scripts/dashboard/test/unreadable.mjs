// A store that cannot be read is never written over. A state file cut short
// (a hand edit, a restore that stopped) reads as empty to its loader; a save
// of that empty view used to replace what a person could still have mended.
// Here a save is refused with the file's name, the file is left as it was
// with a copy beside it, and mending it is all it takes. And where the empty
// view would do harm by itself: while the second factors cannot be read,
// nobody is signed in on a password alone.
import { launch, newPage, ok, done, ready, URL, DIR, section, call, OWNER } from './lib.mjs';
import { readFileSync, writeFileSync, readdirSync, existsSync, rmSync } from 'node:fs';

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 900 } });
await page.goto(URL);
await ready(page);

const STATE = `${DIR}/state`;
const copies = name => readdirSync(STATE).filter(f => f.startsWith(`${name}.unreadable-`));
// A save as the page sends one, with the cookie the page signed in with.
const save = set => page.evaluate(async b => { const r = await fetch('/api/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ set: b }) });
  return { status: r.status, body: await r.json().catch(() => ({})) }; }, set);

await section('a save over a store that cannot be read is refused, by name', async () => {
  const first = await save({ tls_email: 'first@example.com' });
  ok(first.status === 200 && first.body.ok, `a save lands while the store reads (${first.status})`);
  const whole = readFileSync(`${STATE}/settings.json`, 'utf8');
  const cut = whole.slice(0, Math.max(2, Math.floor(whole.length / 2)));
  writeFileSync(`${STATE}/settings.json`, cut);
  const held = await save({ tls_email: 'second@example.com' });
  ok(held.status === 409 && held.body.error === 'settings.json cannot be read, so nothing is saved over it: mend the file, or put back a copy of it from a backup',
     `cut short, the next save is refused in one sentence that names the file (${held.status}: ${held.body.error})`);
  ok(readFileSync(`${STATE}/settings.json`, 'utf8') === cut, 'the file is left exactly as it was');
  ok(copies('settings.json').length === 1 && readFileSync(`${STATE}/${copies('settings.json')[0]}`, 'utf8') === cut,
     `and a copy of it is kept beside it (${copies('settings.json').join(', ')})`);
  await save({ tls_email: 'third@example.com' });
  ok(copies('settings.json').length === 1, 'one copy for the same bad file, however many saves are refused');
  ok(!readdirSync(STATE).some(f => f.startsWith('settings.json.') && f.endsWith('.tmp')), 'no half-written temporary is left behind');
  // Mended by hand, it is a store again.
  writeFileSync(`${STATE}/settings.json`, whole);
  const again = await save({ tls_email: 'fourth@example.com' });
  ok(again.status === 200 && JSON.parse(readFileSync(`${STATE}/settings.json`, 'utf8')).tls_email === 'fourth@example.com',
     `mended, the same save lands (${again.status})`);
  await save({ tls_email: '' });
});

await section('nobody is signed in on a password alone while the second factors cannot be read', async () => {
  const signIn = async () => {
    const r = await fetch(`${URL}/login`, { method: 'POST', redirect: 'manual', headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: 'username=test&password=test&next=/' });
    return { status: r.status, text: r.status === 200 ? (await r.text()).replace(/\s+/g, ' ') : '', cookie: r.headers.get('set-cookie') || '' };
  };
  const before = await signIn();
  ok(before.status === 303 && /bb_session=/.test(before.cookie), `a password signs an account with no second factor in (${before.status})`);
  const had = existsSync(`${STATE}/two-factor.json`) ? readFileSync(`${STATE}/two-factor.json`, 'utf8') : null;
  writeFileSync(`${STATE}/two-factor.json`, '{"u_0000aaaa": {"totp": {"on": tr');
  const held = await signIn();
  ok(held.status === 200 && !held.cookie && /The second factors' file in \/config \(two-factor\.json\) is there and cannot be read, so nobody is signed in on a password alone\./.test(held.text),
     `with the record cut short the same password opens nothing, and the page says why (${held.status}: ${(held.text.match(/The second factors[^<]*/) || ['not said'])[0].slice(0, 120)})`);
  const basic = await call('/api/status', undefined, OWNER);
  ok(basic.status === 401 || basic.status === 403, `a name and password sent with a request are refused too (${basic.status})`);
  // The suite's own page asks with a name and password; a person's browser holds the cookie a sign-in gave it.
  const kept = (before.cookie.match(/bb_session=[^;]+/) || [''])[0];
  ok((await fetch(`${URL}/api/status`, { headers: { Cookie: kept } })).status === 200, 'a browser already signed in stays signed in');
  if (had === null) rmSync(`${STATE}/two-factor.json`); else writeFileSync(`${STATE}/two-factor.json`, had);
  const after = await signIn();
  ok(after.status === 303 && /bb_session=/.test(after.cookie), `mended, the password signs in again (${after.status})`);
});

const errs = page.errors.filter(e => !/status of (401|403|409)/.test(e));
ok(errs.length === 0, `zero console errors${errs.length ? ': ' + errs.join(' | ') : ''}`);

await done(browser);
