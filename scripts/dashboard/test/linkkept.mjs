#!/usr/bin/env node
// A token a person already keeps is offered where one would be typed: the
// Link dialog and New space's clone list the asker's kept tokens for the
// address's host with what the host says of each, the first that reaches
// the repository picked, typing another always there; the submit sends the
// pick as its entry and never as a token. And a space cloned without push
// rights offers Allow pushes in its Repository section, which says a
// refusal on its own row. The host's answers are stood in at the page's
// own request: what the server makes of them is the unit tier's
// (unit/test_kept_tokens.py, unit/test_link_adopts.py).
import { execFileSync } from 'node:child_process';
import { URL, DIR, launch, newPage, ok, done, ready, OWNER as H, section } from './lib.mjs';

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 900 } });
await page.goto(URL);
await ready(page);

const base = URL.replace(/\/$/, '');
const call = async (path, body) => {
  const r = await fetch(base + path, { method: 'POST', headers: H, body: JSON.stringify(body) });
  const t = await r.text();
  return { status: r.status, ...(t ? JSON.parse(t) : {}) };
};

// A space with a remote and no push rights, as a clone made without them is:
// a repository of its own, a remote it reads, and nothing on record for a push.
const ro = await call('/api/create', { name: 'keptro', mode: 'init' });
execFileSync('git', ['-C', `${DIR}/ws/keptro`, 'remote', 'add', 'origin', 'https://gitlab.example/owner/keptro.git']);
ok(ro.status === 200, `a space that reads its remote and cannot push (${ro.status} ${ro.error || ''})`);

await section('the server, asked directly', async () => {
  const none = await call('/api/link', { action: 'kept', url: 'https://github.com/owner/repo' });
  ok(none.status === 200 && Array.isArray(none.tokens) && none.tokens.length === 0 && none.host === 'github.com',
     `a person who keeps no token for a host is offered none (${none.status} ${JSON.stringify(none).slice(0, 80)})`);
  const odd = await call('/api/link', { action: 'kept', url: 'not an address' });
  ok(odd.status === 200 && odd.tokens.length === 0, 'an address that is not one offers nothing and is no error');
  const bare = await call('/api/link', { action: 'allow', name: 'keptro' });
  ok(bare.status === 400 && /needs an access token or a deploy key/.test(bare.error || ''),
     `Allow pushes with no credential is refused with what it needs (${bare.error})`);
  const notmine = await call('/api/link', { action: 'allow', name: 'keptro', account: 'f_nobody' });
  ok(notmine.status === 400 && /not a token you keep for gitlab\.example/.test(notmine.error || ''),
     `...and a pick that is not the asker's own entry gives nothing (${notmine.error})`);
  const gone = await call('/api/link', { action: 'allow', name: 'no-such-space' });
  ok(gone.status === 400 || gone.status === 403 || gone.status === 404, `...nor does a space that is not there (${gone.status})`);
});

// The host's answers for this person's three kept tokens, and what each
// submit sent: the page's own requests, answered here.
const KEPT = { host: 'github.com', tokens: [
  { id: 'f_org', login: 'org-bot', at: 20, reaches: true, said: 'reaches this repository' },
  { id: 'f_own', login: 'me', at: 30, reaches: null, said: 'GitHub shows it no repository at owner/repo: it does not reach it, or the repository is not made yet' },
  { id: 'f_old', login: 'old', at: 10, reaches: false, said: 'GitHub no longer accepts it' }] };
const sent = [];
let allowAnswer = { error: 'GitLab refused a push to gitlab.example/owner/keptro with that token, so nothing was changed' };
const answer = (route, body) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
await page.route('**/api/link', route => {
  const b = route.request().postDataJSON() || {};
  if (b.action === 'kept') return answer(route, b.url.includes('gitlab.example') ? { ...KEPT, host: 'gitlab.example' } : b.url.includes('nokept') ? { host: 'nokept.example', tokens: [] } : KEPT);
  sent.push({ to: 'link', ...b });
  return answer(route, b.action === 'allow' ? allowAnswer : { error: 'held by the suite' });
});
await page.route('**/api/create', route => {
  const b = route.request().postDataJSON() || {};
  if (b.mode !== 'clone') return route.continue();
  sent.push({ to: 'create', ...b });
  return answer(route, { error: 'held by the suite' });
});

const made = await call('/api/create', { name: 'keptlink', mode: 'init' });
ok(made.status === 200, `a space with no remote, to link (${made.status} ${made.error || ''})`);
await page.evaluate(() => refresh());
await page.waitForFunction(() => (state?.projects || []).some(p => p.name === 'keptlink') && (state?.projects || []).some(p => p.name === 'keptro' && p.linked), null, { timeout: 20000 });

const offer = () => page.evaluate(() => ({
  shown: !!document.querySelector('#pKept')?.checkVisibility(),
  rows: [...document.querySelectorAll('#pKept label')].map(l => ({ text: l.textContent.replace(/\s+/g, ' ').trim(), value: l.querySelector('input').value,
    checked: l.querySelector('input').checked, disabled: l.querySelector('input').disabled })),
  field: !!document.querySelector('#pToken')?.checkVisibility(), perms: !!document.querySelector('#pTokenField .whichperms')?.checkVisibility(),
  token: document.querySelector('#pLinkToken')?.classList.contains('on'), key: document.querySelector('#pLinkKey')?.classList.contains('on') }));

await section('the Link dialog offers a kept token in place of typing one', async () => {
  await page.evaluate(() => openLinkProject('keptlink'));
  await page.waitForSelector('#pmodal:not([hidden])');
  let o = await offer();
  ok(!o.shown, 'nothing is offered before an address names a host');
  await page.fill('#pUrl', 'https://github.com/owner/repo');
  await page.waitForFunction(() => document.querySelector('#pKept')?.checkVisibility(), null, { timeout: 15000 });
  o = await offer();
  ok(o.token && !o.key, 'a link authenticates by token once a kept one reaches the repository, with nothing pressed');
  ok(o.rows.length === 4 && o.rows[0].value === 'f_org' && o.rows[0].checked,
     `the kept tokens are listed, the one that reaches the repository first and picked (${o.rows.map(r => r.value || 'typed').join(', ')})`);
  ok(/^Your github\.com token, as org-bot: reaches this repository$/.test(o.rows[0].text), `a row says whose it is and what the host said (${o.rows[0].text})`);
  ok(o.rows[2].disabled && /no longer accepts it/.test(o.rows[2].text), 'one the host refuses cannot be picked, and says why on its row');
  ok(o.rows[3].value === '' && /^Use another token$/.test(o.rows[3].text) && !o.rows[3].disabled, 'typing another is the last row, always there');
  ok(!o.field && !o.perms, 'the token field is put away while a kept one is the pick');
  ok(!/ghp_|github_pat_/.test(JSON.stringify(o.rows)), 'no token is on the page');
  await page.click('#pCreate');
  await page.waitForFunction(() => !document.querySelector('#pErrWrap').hidden, null, { timeout: 15000 });
  let s = sent.pop();
  ok(s?.to === 'link' && s.name === 'keptlink' && s.account === 'f_org' && s.token === '' && s.key === '',
     `Link sends the pick as its entry, and no token (${JSON.stringify(s)})`);
  // Another in its place: the field opens, and what is typed is what is sent.
  await page.check('#pKept input[value=""]');
  o = await offer();
  ok(o.field && o.perms && o.rows[3].checked, 'Use another token opens the field');
  await page.fill('#pToken', 'ghp_typedtypedtypedtyped');
  await page.click('#pCreate');
  await page.waitForTimeout(600);
  s = sent.pop();
  ok(s?.account === '' && s.token === 'ghp_typedtypedtypedtyped', `...and a typed token is sent in the pick's place (${JSON.stringify(s)})`);
  // The person's own choice of a deploy key is not switched back by an offer.
  await page.click('#pLinkKey');
  await page.fill('#pUrl', 'https://github.com/owner/other');
  await page.waitForTimeout(1500);
  o = await offer();
  ok(o.key && !o.shown, 'a deploy key the person chose stays chosen when the address changes');
  await page.click('#pLinkToken');
  await page.waitForFunction(() => document.querySelector('#pKept')?.checkVisibility(), null, { timeout: 15000 });
  await page.fill('#pUrl', 'https://nokept.example/owner/repo');
  await page.waitForFunction(() => !document.querySelector('#pKept')?.checkVisibility() && document.querySelector('#pToken')?.checkVisibility(), null, { timeout: 15000 });
  ok(true, 'a host the person keeps nothing for shows the field alone, the offer put away with the address it was for');
  await page.click('#pCancel');
});

await section('New space, cloning, offers them too', async () => {
  await page.evaluate(() => openNewProject());
  await page.waitForSelector('#pmodal:not([hidden])');
  await page.click('#pClone');
  await page.fill('#pUrl', 'https://github.com/owner/repo');
  await page.waitForFunction(() => document.querySelector('#pKept')?.checkVisibility(), null, { timeout: 15000 });
  let o = await offer();
  ok(o.rows.length === 4 && o.rows[0].checked && /^Another token, or none$/.test(o.rows[3].text),
     `a clone lists them the same way, and its last row is a token typed or none at all (${o.rows[3].text})`);
  await page.click('#pCreate');
  await page.waitForFunction(() => !document.querySelector('#pErrWrap').hidden, null, { timeout: 15000 });
  const s = sent.pop();
  ok(s?.to === 'create' && s.mode === 'clone' && s.account === 'f_org' && s.token === '', `the clone sends the pick as its entry (${JSON.stringify({ account: s?.account, token: s?.token })})`);
  await page.click('#pCancel');
});

await section('a space cloned without push rights offers Allow pushes', async () => {
  await page.evaluate(() => { openProjectsTab(); renameProject('keptro'); });
  await page.waitForFunction(() => document.querySelector('#rnAllow')?.checkVisibility()
    && document.querySelectorAll('#rnAllowPicks input[name="rnAllowPick"]').length >= 4, null, { timeout: 20000 });
  const a = await page.evaluate(() => ({ said: document.querySelector('#rnGitNone .hint').textContent.trim(),
    rows: [...document.querySelectorAll('#rnAllowPicks label')].map(l => ({ text: l.textContent.replace(/\s+/g, ' ').trim(), value: l.querySelector('input').value,
      checked: l.querySelector('input').checked, disabled: l.querySelector('input').disabled })),
    field: !!document.querySelector('#rnAllowToken').checkVisibility(), keyField: !!document.querySelector('#rnAllowKey').checkVisibility(), go: document.querySelector('#rnAllowGo').textContent.trim(),
    line: document.querySelector('#rnAllowSay').textContent.trim(), save: [...document.querySelectorAll('.rnbar[data-rnbar="repo"]')].some(b => b.checkVisibility()) }));
  ok(/was set up without push rights: it reads its remote and cannot push to it/.test(a.said), `the section says what the space is (${a.said})`);
  ok(a.rows[0].value === 'f_org' && a.rows[0].checked && /^Your gitlab\.example token, as org-bot: reaches this repository$/.test(a.rows[0].text),
     `the kept token that reaches the repository is picked (${a.rows[0].text})`);
  ok(a.rows.some(r => r.value === 'typed' && r.text === 'Use another token') && a.rows.find(r => r.value === 'f_old')?.disabled, 'another can be typed, and a refused one is dead with its reason');
  ok(!a.field && !a.keyField && a.go === 'Allow pushes' && /Tried first, with a push that sends nothing/.test(a.line) && !a.save, 'one press, said to be tried first, and no Save beside it');
  await page.click('#rnAllowGo');
  await page.waitForFunction(() => document.querySelector('#rnAllowSay').classList.contains('bad'), null, { timeout: 15000 });
  let s = sent.pop();
  ok(s?.action === 'allow' && s.name === 'keptro' && s.account === 'f_org' && !s.token, `the press sends the pick (${JSON.stringify(s)})`);
  ok(/refused a push to gitlab\.example\/owner\/keptro with that token/.test(await page.$eval('#rnAllowSay', e => e.textContent)), 'a credential that cannot push is said on the row, and nothing changed');
  await page.check('#rnAllowPicks input[value="typed"]');
  ok(await page.$eval('#rnAllowToken', e => e.checkVisibility()) && !(await page.$eval('#rnAllowSay', e => e.classList.contains('bad'))), 'picking another way clears the refusal and opens the field');
  const before = sent.length;
  await page.click('#rnAllowGo');
  ok(/Type an access token/.test(await page.$eval('#rnAllowSay', e => e.textContent)) && sent.length === before, 'an empty field is asked for, and nothing is sent');
  await page.fill('#rnAllowToken', 'glpat-typedtypedtyped');
  allowAnswer = { ok: true, name: 'keptro', how: 'token', said: 'keptro may push to gitlab.example/owner/keptro now, with your access token' };
  await page.click('#rnAllowGo');
  await page.waitForFunction(() => [...document.querySelectorAll('.toast, .toasts > *')].some(t => /may push to gitlab\.example\/owner\/keptro now/.test(t.textContent)), null, { timeout: 15000 }).catch(() => {});
  s = sent.pop();
  ok(s?.token === 'glpat-typedtypedtyped' && !s.account, `a typed token is sent as itself (${JSON.stringify({ account: s?.account, token: !!s?.token })})`);
});

await done(browser);
