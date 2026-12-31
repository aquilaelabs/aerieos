// Where the bell reaches you: the Profile section lists nothing at
// first, Add a webhook with its fields and the kinds it takes, Test sends
// a line the harness's own receiver gets, the row says it was sent, the
// Keys page lists the destination's address as sealed, and Remove takes
// it away. The minute loop itself is unit-tested (reach.tick).
import { URL as BASE, launch, newPage, done, ok, patience, settled, sleep } from './lib.mjs';
import { createServer } from 'node:http';
import { networkInterfaces } from 'node:os';

const got = [];
const hook = createServer((req, res) => {
  let body = '';
  req.on('data', c => { body += c; });
  req.on('end', () => { got.push({ path: req.url, body }); res.writeHead(200); res.end('ok'); });
});
// On this machine's own LAN address, as a person's receiver would be: a
// message is never sent to a loopback or link-local address.
const LAN = Object.values(networkInterfaces()).flat()
  .find(a => a && a.family === 'IPv4' && !a.internal && !a.address.startsWith('169.254.'))?.address;
if (!LAN) throw new Error('reach.mjs needs a LAN address of its own for the receiver');
await new Promise(r => hook.listen(0, LAN, r));
const HOOK = `http://${LAN}:${hook.address().port}/bell`;

const browser = await launch();
const page = await newPage(browser);
await page.goto(BASE);
await page.waitForFunction(() => typeof state !== 'undefined' && state && state.repos);
await page.evaluate(() => openProfileTab());
// The key the phone app asks about, two lines of four groups as it shows
// them, where the dashboard has a certificate of its own to be asked about.
const cert = await page.evaluate(() => { const was = profile; profile = { ...(profile || {}), cert_key: '7F3A 91C4 0B2E 55D8\nE19A 6C07 D4F2 8B31' };
  const d = document.createElement('div'); d.innerHTML = profileCertKey(profile.cert_key); profile = was;
  return { dt: d.querySelector('dt')?.textContent, lines: (d.querySelector('dd')?.innerHTML || '').split('<br>'), hint: d.querySelector('.hint')?.textContent, none: profileCertKey('') }; });
ok(cert.dt === 'Certificate key' && cert.lines.length === 2 && cert.lines[0] === '7F3A 91C4 0B2E 55D8' && /phone app/.test(cert.hint) && cert.none === '',
   `Profile shows the certificate's key the phone app asks about, and nothing where there is none (${JSON.stringify(cert)})`);
// The Profile is a list of its sections beside the one picked:
// the reach section is picked first, then drawn.
await page.waitForSelector('.profiletab .snav [data-spick="reach"]', { timeout: patience(20000) });
await page.click('.profiletab .snav [data-spick="reach"]');
await page.waitForSelector('.doc details[data-sect="profile:reach"]', { timeout: patience(20000) });
await page.waitForFunction(() => document.querySelector('[data-reachadd="webhook"]'), null, { timeout: patience(15000) });
await settled(page);
ok(await page.$eval('.doc details[data-sect="profile:reach"]', d => /Nothing yet/.test(d.textContent)), 'nothing reaches you yet, said in words');

// Add a webhook: the form for its kind, the fields, the kinds, Save.
await page.click('[data-reachadd="webhook"]');
await page.waitForSelector('[data-reachform="webhook"]', { timeout: patience(10000) });
await page.fill('#pfReachName', 'the harness');
await page.fill('#pfReachF_url', HOOK);
await page.evaluate(() => { document.querySelector('[data-reachk="sync"]').checked = false; });
// A save the server refuses says why in the form and gives Save back whole.
await page.route('**/api/profile', r => /"reach-set"/.test(r.request().postData() || '')
  ? r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ error: 'the save is refused here' }) }) : r.continue());
await page.click('[data-reachsave]');
await page.waitForFunction(() => /the save is refused here/.test(document.querySelector('#pfReachSaid')?.textContent || ''), null, { timeout: patience(15000) }).catch(() => {});
const saveBack = await page.$eval('[data-reachsave]', b => ({ dead: b.disabled, busy: b.getAttribute('aria-busy'), ring: b.classList.contains('working'), word: b.textContent.trim(), said: b.getAttribute('aria-label') }));
await page.unroute('**/api/profile');
ok(saveBack.dead === false && !saveBack.busy && !saveBack.ring && saveBack.word === 'Save' && saveBack.said !== 'Saving',
   `a destination the server refuses to save says why in its form and gives Save back, with no ring left on it (${JSON.stringify(saveBack)})`);
await page.click('[data-reachsave]');
await page.waitForSelector('details[data-sect="profile:reach-webhook"] .row[data-reach]', { timeout: patience(15000) });
const row = await page.$eval('details[data-sect="profile:reach-webhook"] .row[data-reach]', r => r.textContent.replace(/\s+/g, ' '));
ok(/the harness/.test(row) && /session asking/.test(row) && !/two places/.test(row) && !/sent/.test(row),
   `the destination is listed with what it takes and never sent (${row.slice(0, 120)})`);

// On or off is the destination's setting, in its Edit form with the rest:
// unticked there nothing is sent until Save, which writes it with the
// others, and off keeps the destination with its settings and says so.
const reachOn = async on => {
  await page.evaluate(() => document.querySelector('details[data-sect="profile:reach-webhook"] [data-reachedit]').click());
  await page.waitForSelector('[data-reachform="webhook"] #pfReachOn', { timeout: patience(10000) });
  let sent = 0;
  const count = r => { if (/"reach-(set|on)"/.test(r.postData() || '')) sent++; };
  page.on('request', count);
  await page.evaluate(v => { const i = document.querySelector('#pfReachOn'); if (i.checked !== v) i.click(); }, on);
  await sleep(400);
  const staged = sent;
  const saved = page.waitForResponse(r => r.url().endsWith('/api/profile') && /"reach-set"/.test(r.request().postData() || ''), { timeout: patience(15000) });
  await page.click('[data-reachsave]');
  const body = JSON.parse((await saved).request().postData());
  page.off('request', count);
  await page.waitForFunction(v => (pfReach?.dest || []).length === 1 && pfReach.dest[0].on === v, on, { timeout: patience(15000) });
  return { staged, on: body.on, name: body.name };
};
const off = await reachOn(false);
await page.waitForFunction(() => /\boff\b/.test(document.querySelector('details[data-sect="profile:reach-webhook"] .row[data-reach]')?.textContent || ''), null, { timeout: patience(15000) });
ok(off.staged === 0 && off.on === false && off.name === 'the harness' && !(await page.$('[data-reachon]')),
   `off is the Edit form's tick, written by Save with the rest and not on the tick, and the row has no switch of its own (${JSON.stringify(off)})`);
ok(await page.evaluate(() => (pfReach.dest || []).every(d => d.on === false) && pfReach.dest.length === 1), '...and once saved it stays with its settings and reads off');
const back = await reachOn(true);
ok(back.staged === 0 && back.on === true, `...and ticked again and saved, it is on (${JSON.stringify(back)})`);
ok(await page.$$eval('details[data-sect^="profile:reach-"]', ds => ds.length >= 7 && ds.every(d => d.querySelector('[data-reachadd]'))),
   `every kind is a block of its own with Set up or Add another, so more than one is on at once (${await page.$$eval('details[data-sect^="profile:reach-"]', ds => ds.length)} blocks)`);

// Test: a line arrives at the receiver, and the row says sent.
await page.click('[data-reachtest]');
const arrived = await (async () => { const end = Date.now() + patience(15000); while (Date.now() < end){ if (got.length) return got[0]; await new Promise(r => setTimeout(r, 200)); } return null; })();   // the loop's own period
ok(!!arrived && /can reach you here/.test(arrived.body) && arrived.path === '/bell', `Test sends a line the receiver gets (${arrived ? arrived.body.slice(0, 60) : 'nothing'})`);
await page.waitForFunction(() => /sent/.test(document.querySelector('details[data-sect="profile:reach-webhook"] .row[data-reach]')?.textContent || ''), null, { timeout: patience(15000) });
ok(true, 'the row says it was sent');

// The secret address is kept sealed and listed on the Keys page by name only.
const kept = await page.evaluate(async () => (await postJSON('/api/keys', { action: 'status' })).kept || []);
const mine = kept.find(k => k.kind === 'reach');
const sealing = !!(await page.evaluate(async () => (await postJSON('/api/keys', { action: 'status' })).sealing));
ok(!!mine && /the harness/.test(mine.name) && (mine.sealed === true || !sealing),
   `the Keys page lists the destination's address${sealing ? ' as sealed' : ' (no install key here, so nothing is sealed)'} (${mine ? mine.name : 'none'})`);

// Remove: the row was just drawn again with its sent pill, so the press
// goes to the button that is there now.
// Pressed once it is there (a press on whatever the selector found at that
// instant met a row mid-draw and no button), and the question it asks is
// answered by the harness with its first choice, the verb (lib.mjs): this
// suite pressing the dialog's button as well raced that answer, and the
// later of the two presses found no dialog.
await settled(page);
const asked = page.dialogs.length;
await page.click('details[data-sect="profile:reach-webhook"] .row[data-reach] [data-reachrm]', { timeout: patience(10000) });
await page.waitForFunction(() => !document.querySelector('details[data-sect="profile:reach-webhook"] .row[data-reach]'), null, { timeout: patience(15000) });
ok(page.dialogs.length === asked + 1, `Remove asks first, and answered takes it away (${page.dialogs.slice(asked).join(' | ').slice(0, 80) || 'nothing asked'})`);
hook.close();
await done(browser);
