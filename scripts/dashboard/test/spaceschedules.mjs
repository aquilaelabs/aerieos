// A space's own schedules: asked for by a session with aerie schedule's
// calls, held to the table of named actions (never a script) and to the
// space's limits, under its Set schedules dial and the action's own; the ask
// on the bell says the timetable in words, what a run does and where, and
// Allow makes it; then it is on the space's Docker view and on the Schedules
// page, paused, turned on and removed there, and never edited into a script.
import { launch, newPage, ok, done, ready, sleep, URL, DIR, REPO, section, call, asSession } from './lib.mjs';
import { execFileSync } from 'node:child_process';
import { writeFileSync } from 'node:fs';

const SPACE = 'ep.silon';
const until = async (fn, ms = 20000) => {
  const end = Date.now() + ms;
  while (Date.now() < end){ const v = await fn(); if (v) return v; await sleep(250); }   // the loop's own period
  return null;
};
const token = name => execFileSync('bash', [`${REPO}/scripts/aerie`, 'users', 'token', name, 'test'],
  { encoding: 'utf8', env: { ...process.env, DASHBOARD_STATE: `${DIR}/state`, WORKSPACE: `${DIR}/ws` } }).trim();
// The space has a container to rebuild: a compose file in its tree.
writeFileSync(`${DIR}/ws/${SPACE}/docker-compose.yml`, 'services:\n  app:\n    image: alpine\n');
const S = asSession(token(SPACE));
const sched = (body, h = S) => call('/api/space-schedules', { project: SPACE, ...body }, h);
const add = (extra = {}, h = S) => sched({ action: 'add', name: 'nightly', cron: '0 4 * * *', does: 'rebuild', args: [],
                                           why: 'the site reads a number that moves daily', ...extra }, h);
const dial = body => call('/api/prefs', { project: SPACE, ...body });

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 1000 } });
await page.goto(URL);
await ready(page);
let asked = null;

await section('a session asks under the dials, for a named action alone', async () => {
  await dial({ devbuild: 'deny', schedules: 'ask' });
  const first = await sched({ action: 'ls' });
  ok(first.status === 200 && first.body.schedules.length === 0 && first.body.dial === 'ask' && first.body.actions.length === 2,
     `a session lists its space's schedules, none yet, and is told the dial and the actions (${JSON.stringify(first.body).slice(0, 160)})`);
  const denied = await add();
  ok(denied.status === 403 && /Run its container is deny/.test(denied.body.error || ''),
     `where the action's own dial is deny the schedule is refused, naming the setting (${denied.body.error})`);
  await dial({ devbuild: 'ask', schedules: 'deny' });
  const off = await add();
  ok(off.status === 403 && /Set schedules/.test(off.body.error || ''), `and at Set schedules deny, naming that one (${off.body.error})`);
  await dial({ schedules: 'ask' });
  for (const [does, args] of [['bash', ['-c', 'true']], ['build', []], ['test', []]]){
    const r = await add({ does, args });
    ok(r.status === 400 && /never a script/.test(r.body.error || ''), `"${does}" is not one of the actions, and nothing is a script (${(r.body.error || '').slice(0, 90)})`);
  }
  const often = await add({ cron: '*/5 * * * *' });
  ok(often.status === 400 && /hourly at the most/.test(often.body.error || ''), `a timetable more often than hourly is refused (${often.body.error})`);
  const noWhy = await add({ why: '' });
  ok(noWhy.status === 400 && /what the schedule is for/.test(noWhy.body.error || ''), `an ask with no reason is refused (${noWhy.body.error})`);
  const other = await sched({ action: 'ls' }, asSession(token('alpha')));
  ok(other.status === 403, "another space's session reaches none of it");
  const person = await call('/api/space-schedules', { project: SPACE, action: 'add', name: 'x', cron: '0 4 * * *', does: 'rebuild' });
  ok(person.status === 400 && /asked for by its agents/.test(person.body.error || ''), `a person adds none here: a schedule is asked for in a session (${person.body.error})`);
  asked = await add();
  ok(asked.status === 200 && asked.body.asked === true && /administrators/.test(asked.body.to || '') && asked.body.id,
     `at ask it is put to the administrators, whose a rebuild is to allow (${JSON.stringify(asked.body).slice(0, 140)})`);
  ok((await sched({ action: 'ls' })).body.schedules.length === 0, 'nothing is made until a person allows it');
});

await section('the bell says when it would run, what a run does and where; Allow makes it', async () => {
  await page.waitForFunction(() => document.getElementById('bBell').classList.contains('waiting') && !document.querySelector('#bBell .num').hidden,
                             null, { timeout: 15000 });
  await page.click('#bBell');
  await page.waitForSelector('#bellPanel .bnote.ask', { timeout: 10000 });
  const row = await page.$$eval('#bellPanel .bnote.ask', els => els.map(e => ({
    tag: e.querySelector('.btag')?.textContent || '', why: e.querySelector('.bwhy')?.textContent || '',
    cmd: e.querySelector('.bcmd')?.textContent || '' })).find(r => /schedule add/.test(r.cmd)) || {});
  ok(/^daily at 4:00, rebuild \S+ in \S+.*: needs your answer$/.test(row.tag || '')
     && (!asked.body.node || row.tag.includes(` on ${asked.body.node}:`)),
     `the row's first line is the timetable in words, the action, the space and the node (${row.tag}; node ${asked.body.node || 'none'})`);
  ok(/number that moves daily/.test(row.why) && /^aerie schedule add nightly "0 4 \* \* \*" -- rebuild$/.test((row.cmd || '').trim()),
     `under it the reason, and the command as it was typed (${row.cmd})`);
  await page.keyboard.press('Escape');
  const allowed = await call('/api/phone', { action: 'allow', id: asked.body.id });
  const out = (await call('/api/phone', { action: 'outcome', id: asked.body.id })).body;
  ok(allowed.body.ok && out.state === 'done' && out.code === 0 && /nightly: daily at 4:00, rebuild/.test(out.out || ''),
     `Allow makes the schedule, and the session's outcome says it (${out.state}: ${out.out})`);
  const got = (await sched({ action: 'ls' })).body.schedules;
  ok(got.length === 1 && got[0].on && got[0].allowed_by && got[0].next_at > Date.now() / 1000 && /a session/.test(got[0].by),
     `it is on, due next at its minute, and says who asked and who allowed (${JSON.stringify(got[0] || {}).slice(0, 200)})`);
});

await section("on the space's Docker view, under its containers", async () => {
  await page.evaluate(n => openNotebook(n, 'docker'), SPACE);
  const V = '.pane .nb .nbview[data-view="docker"]';
  await page.waitForSelector(`${V} #dkSched .schedrow`, { timeout: 15000 });
  const row = await page.$eval(`${V} #dkSched .schedrow`, e => ({
    text: e.textContent.replace(/\s+/g, ' '), pills: [...e.querySelectorAll('.pill')].map(p => p.textContent),
    acts: [...e.querySelectorAll('.actbar button')].map(b => b.textContent.trim()).filter(Boolean) }));
  ok(/nightly/.test(row.text) && /daily at 4:00/.test(row.text) && /rebuild/.test(row.text) && /Allowed by/.test(row.text)
     && row.pills.includes('on') && row.pills.includes('set by an agent'),
     `its row says when, what, where and who allowed it (${row.text.slice(0, 200)})`);
  ok(row.acts.includes('Run now') && row.acts.includes('Turn off') && !row.acts.includes('Edit'),
     `with Run now and Turn off, and no Edit: what it does is asked for in a session (${row.acts.join(', ')})`);
  await page.click(`${V} #dkSched [data-schedon]`);
  await page.waitForFunction(v => [...document.querySelectorAll(`${v} #dkSched .schedrow .pill`)].some(p => p.textContent === 'off'), V, { timeout: 10000 });
  ok((await sched({ action: 'ls' })).body.schedules[0].on === false, 'Turn off pauses it');
  await dial({ devbuild: 'ask' });
  const resume = await sched({ action: 'resume', name: 'nightly' });
  ok(resume.status === 400 && /asks a person here/.test(resume.body.error || ''), `a session does not turn it back on where the action asks a person (${resume.body.error})`);
  const run = await sched({ action: 'run', name: 'nightly' });
  ok(run.status === 400 && /waits for a person here/.test(run.body.error || ''), `nor run it now: that is the action itself (${run.body.error})`);
  await page.click(`${V} #dkSched [data-schedon]`);
  await page.waitForFunction(v => [...document.querySelectorAll(`${v} #dkSched .schedrow .pill`)].some(p => p.textContent === 'on'), V, { timeout: 10000 });
  ok((await sched({ action: 'ls' })).body.schedules[0].on === true, 'a person turns it on again there');
  // A change made elsewhere reaches the view by itself, on the schedules' own token.
  const paused = await sched({ action: 'pause', name: 'nightly' });
  await page.waitForFunction(v => [...document.querySelectorAll(`${v} #dkSched .schedrow .pill`)].some(p => p.textContent === 'off'), V, { timeout: 15000 });
  ok(paused.status === 200, "a session's pause shows on the view without it being opened again");
  await page.click(`${V} #dkSched [data-schedon]`);
  await page.waitForFunction(v => [...document.querySelectorAll(`${v} #dkSched .schedrow .pill`)].some(p => p.textContent === 'on'), V, { timeout: 10000 });
});

await section("on the Schedules page as a space's own, never edited into a script", async () => {
  await page.evaluate(() => openSchedulesTab());
  await page.waitForSelector('.schedulestab details[data-sect="schedules:spaces"] .schedrow', { timeout: 15000 });
  const row = await page.$eval('.schedulestab details[data-sect="schedules:spaces"] .schedrow', e => ({
    id: e.dataset.sched, text: e.textContent.replace(/\s+/g, ' '),
    acts: [...e.querySelectorAll('.actbar button')].map(b => b.textContent.trim()).filter(Boolean) }));
  ok(/nightly/.test(row.text) && /set by an agent/.test(row.text) && /in \S+/.test(row.text) && !row.acts.includes('Edit'),
     `the page lists it under Spaces' own, marked and with its space, and offers no Edit (${row.text.slice(0, 160)})`);
  for (const body of [{ script: 'true' }, { as: 'root' }, { cron: '* * * * *' }]){
    const r = await call('/api/schedules', { action: 'save', id: row.id, ...body });
    ok(r.status === 400 && /named action/.test(r.body.error || ''), `the page's own save changes nothing of it (${Object.keys(body)[0]}: ${(r.body.error || '').slice(0, 70)})`);
  }
  await dial({ schedules: 'deny' });
  const refused = await sched({ action: 'rm', name: 'nightly' });
  ok(refused.status === 403, 'at Set schedules deny a session changes none of them');
  await dial({ schedules: 'ask' });
  await page.evaluate(id => document.querySelector(`.schedulestab [data-schedrm="${id}"]`)?.click(), row.id);
  const gone = await until(async () => (await sched({ action: 'ls' })).body.schedules.length === 0);
  ok(gone, 'Remove takes it away');
  await page.waitForFunction(() => !document.querySelector('.schedulestab details[data-sect="schedules:spaces"]'), null, { timeout: 10000 });
  ok(true, "...and the section goes with the last of them");
  await dial({ devbuild: 'deny' });
});

ok(page.errors.length === 0, `zero console errors (${page.errors.slice(0, 2).join(' | ')})`);
await browser.close();
done();
