// Phase 4 of the controller design (docs/nodes.md): jobs and the queue. The
// rows ARE the queue; placement is a node or a selector, frozen when the job
// is taken; the controller's own runner executes on local and the agent on
// its node (it used to reach an ssh node from here, but that kind is gone);
// cancel is a flag on the row that the runner reads; and the Jobs tab is the
// operator's window on all of it. Every assertion here goes through the queue
// end to end (a job queued, placed, run, logged, ended), because the queue is
// what this phase exists to prove.
import { URL, launch, newPage, ok, done, ready, sleep, DIR, quiet, OWNER, api, section, REPO, jobEnd, COMMAND } from './lib.mjs';
import { execFileSync } from 'node:child_process';

const auth = OWNER;
const base = URL.replace(/\/$/, '');
const until = async (fn, ms = 20000, step = 200) => {
  const end = Date.now() + ms;
  while (Date.now() < end){ const v = await fn(); if (v) return v; await sleep(step); }   // the loop's own period
  return null;
};
const job =id => api(`/api/v1/jobs?id=${id}`);
// The store outlives a suite within one run, so the tab can carry another
// suite's rows: an agent's, on a node with another name. The row checks
// below are about the jobs THIS file queued.
const mine = new Set();
const exec = async body => { const q = await api('/api/v1/nodes', { action: 'exec', ...body }); if (q.job) mine.add(q.job); return q; };
const settled = id => jobEnd(id, { ms: 20000, step: 200 });

// ---- a job on the local node, run by the controller itself ----------------
await section("a job on the local node, run by the controller itself", async () => {
  const q = await exec({ id: 'local',
    argv: ['sh', '-c', 'echo hi from $AERIE_NODE_ID; echo err >&2; exit 0'] });
  ok(q.ok && /^j_/.test(q.job), `exec on local queues a job (${q.job})`);
  const j = await settled(q.job);
  ok(j && j.state === 'succeeded' && j.exit_code === 0 && j.node === 'local',
     `the controller runs it here and records the result (${j?.state}, exit ${j?.exit_code})`);
  ok(j && /hi from local/.test(j.log) && /err/.test(j.log),
     'stdout and stderr both reach the log, with the node id in the env');
  ok(j && j.started && j.ended && j.ended >= j.started && j.error === '',
     'a job that succeeded carries its timings and no error');
});

// ---- a failing one says why, in one line -----------------------------------
await section("a failing one says why, in one line", async () => {
  const q = await exec({ id: 'local',
    argv: ['sh', '-c', 'echo about to fail; exit 7'] });
  const j = await settled(q.job);
  ok(j && j.state === 'failed' && j.exit_code === 7 && j.error === 'exit 7',
     `a non-zero exit is failed, with the code as the reason (${j?.error})`);
});

// ---- placement by selector: refused up front when nothing fits --------------
await section("placement by selector", async () => {
  const q = await exec({ argv: ['true'],
    select: { arch: 'riscv64' } });
  ok(q.error && /no node fits/.test(q.error) && /arch=riscv64/.test(q.error),
     `a selector nothing fits is refused at the queue, naming the selector (${q.error})`);
  const arch = execFileSync('uname', ['-m'], { encoding: 'utf8' }).trim();
  // The label as well as the arch, because the selector has to be one only
  // LOCAL answers. The harness's docker host is an enrolled agent node now
  // (roadmap #24) and it fits arch just as well, and its agent is
  // long-polling, so it takes an unplaced job before the controller's
  // watcher looks. That is placement working: a selector job is frozen to
  // whichever node takes it. `labels.arch` is on the controller's own seeded
  // row and on nothing else. No capability: local declares none since 10c.
  const q2 = await exec({ argv: ['sh', '-c', 'echo placed on $AERIE_NODE_ID'],
    select: { arch, labels: { arch } } });
  ok(q2.ok, `a selector only local fits (arch=${arch}, label arch) is taken`);
  const j = await settled(q2.job);
  ok(j && j.state === 'succeeded' && j.node === 'local' && /placed on local/.test(j.log),
     `and the job is placed on local when it is taken, with the node written on the row (${
        j && j.node}, ${j && j.state})`);
  ok(j && j.placement && j.placement.select && j.placement.select.arch === arch,
     'the row keeps the selector it was placed by, not only the answer');
});

// ---- cancel: a running job is stopped, a queued one never starts ------------
await section("cancel: a running job is stopped, a queued one never starts", async () => {
  // local runs one at a time (concurrency 1): the second waits behind the first.
  const a = await exec({ id: 'local',
    argv: ['sh', '-c', 'echo started; sleep 60'] });
  const running = await until(async () => { const j = await job(a.job); return j.state === 'running' ? j : null; });
  ok(running !== null, 'a long job reaches running');
  const b = await exec({ id: 'local', argv: ['true'] });
  await quiet(600);     // a start that must not come: time in which it could have
  const waiting = await job(b.job);
  ok(waiting.state === 'queued', 'a second job on the same node waits: concurrency is counted from the rows');
  const hz = await (await fetch(base + '/api/v1/healthz')).json();
  ok(hz.ok === true && hz.running >= 1 && hz.queued >= 1,
     `/api/v1/healthz answers without a credential and counts the queue (${JSON.stringify(hz)})`);

  const cb = await api('/api/v1/jobs', { action: 'cancel', id: b.job });
  const bj = await job(b.job);
  ok(cb.ok && bj.state === 'canceled' && /before it started/.test(bj.error),
     `canceling a queued job ends it at once (${bj.error})`);

  const ca = await api('/api/v1/jobs', { action: 'cancel', id: a.job });
  ok(ca.ok, 'canceling a running job is accepted');
  const aj = await settled(a.job);
  ok(aj && aj.state === 'canceled' && aj.ended && /started/.test(aj.log),
     `...and the row moves to canceled when the runner reports it stopped (${aj?.state})`);
  ok(aj && aj.ended - aj.started < 30,
     'the sleep was killed rather than waited out');
});

// ---- /metrics: authenticated, prometheus text --------------------------------
await section("/metrics: authenticated, prometheus text", async () => {
  const anon = await fetch(base + '/metrics');
  ok(anon.status === 401, '/metrics wants the dashboard credential');
  const r = await fetch(base + '/metrics', { headers: auth });
  const text = await r.text();
  ok(r.status === 200 && /^text\/plain/.test(r.headers.get('content-type'))
     && new RegExp(`^${COMMAND}_jobs\\{state="succeeded"\\} [1-9]`, 'm').test(text)
     && new RegExp(`^${COMMAND}_jobs\\{state="canceled"\\} [1-9]`, 'm').test(text)
     && new RegExp(`^${COMMAND}_nodes\\{state="online"\\}`, 'm').test(text),
     'it counts jobs by state and nodes by state, in the exposition format');
});

// ---- the list, and its filters ----------------------------------------------
await section("the list, and its filters", async () => {
  const all = await api('/api/v1/jobs?n=50');
  ok(all.jobs.length >= 5 && all.nodes.local === 'controller'
     && all.jobs.every((j, i) => i === 0 || j.queued <= all.jobs[i - 1].queued),
     'the list is newest first and names the nodes');
  const act = await api('/api/v1/jobs?active=1');
  ok(act.jobs.length === 0, '...and active=1 is empty once everything has ended');
});

// ---- the tab ----------------------------------------------------------------
const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 900 } });
await page.goto(URL);
await ready(page);
await section("The tab at a glance", async () => {
  await page.evaluate(() => { const c = document.getElementById('cardTools');
    if (c?.classList.contains('closed')) c.querySelector('h2').click(); });
  await page.evaluate(() => openJobsTab());
  await page.waitForSelector('.jobstab .jbrow', { timeout: 15000 });
  // The tab at a glance: its status line in its head says what
  // its chips do not, how many run and wait and the failures of today, each
  // only where there are any, and only the failures in a tone.
  const glance = await page.evaluate(() => {
    const ls = [...document.querySelectorAll('.jobstab .pgline .pgl')];
    const want = { running: jobsList.filter(j => j.state === 'running').length,
                   waiting: jobsList.filter(j => ['queued', 'assigned'].includes(j.state)).length,
                   'failed today': jobsList.filter(JOB_TODAY.is).length };
    return { said: ls.map(l => l.textContent.trim()), inHead: ls.every(l => !!l.closest('.pghead')),
             toned: ls.filter(l => /\b(warn|bad|ok)\b/.test(l.className)).map(l => l.textContent.trim()), want };
  });
  const expect = Object.entries(glance.want).filter(([, n]) => n).map(([w, n]) => `${n} ${w}`);
  ok(glance.said.join('|') === expect.join('|') && glance.inHead && glance.toned.every(x => /failed today/.test(x)),
     `the Jobs page's head says what runs, waits and failed today, never a chip's count again (${JSON.stringify(glance)})`);
  // By names an account without its prefix, and a job AerieOS asked for in words.
  const by = await page.evaluate(() => [jobBy({ requested_by: 'user:alice' }),
    jobBy({ requested_by: 'system:auto-update' })]);
  ok(by[0] === 'alice' && by[1] === 'automatic',
     `By says who asked in words, never system:auto-update (${by.join(' | ')})`);
  const rows = (await page.$$eval('.jobstab .jbrow', rs => rs.map(r => ({
    id: r.dataset.job, state: r.dataset.state, text: r.textContent.replace(/\s+/g, ' '),
    node: r.querySelector('.td[data-th="Node"]')?.textContent.trim() }))))
    .filter(r => mine.has(r.id));
  ok(rows.length >= 5 && rows.some(r => r.state === 'canceled' && /before it started/.test(r.text))
     && rows.some(r => r.state === 'failed' && /exit 7/.test(r.text))
     && rows.every(r => r.node === 'controller'),
     `the Jobs page lists them with their state, node and reason (${rows.length} rows)`);
  ok(rows.every(r => !/Cancel/.test(r.text)), 'an ended job offers no Cancel');

  // unfold a log: ONE THIS FILE QUEUED, by id, not the newest succeeded row.
  // `mine` is the set of job ids these tests submitted; the box runs other
  // jobs, and the newest succeeded row was once an `adb devices` probe whose
  // log says "List of devices attached". The probe is a forgotten job
  // now and lists nowhere, but a phone push or a build still can be newest.
  const ids = [...mine];
  let logRow = null;
  for (const id of ids){
    const b = await page.$(`.jobstab .jbrow[data-job="${id}"][data-state="succeeded"] > .jbopen > .td:nth-child(3)`);
    if (b){ logRow = { id, b }; break; }
  }
  ok(logRow, `a job this file queued is on the tab with a log to unfold (${ids.length} queued)`);
  await logRow.b.click();
  await page.waitForSelector(`.jobstab .jbrow[data-job="${logRow.id}"] .jblog`, { timeout: 10000 });
  // The log is read after the row opens: wait for its words, not only its box.
  await page.waitForFunction(id => (document.querySelector(`.jobstab .jbrow[data-job="${id}"] .jblog`)?.textContent || '').trim().length > 0,
    logRow.id, { timeout: 15000 }).catch(() => {});
  const log = await page.$eval(`.jobstab .jbrow[data-job="${logRow.id}"] .jblog`, e => e.textContent);
  ok(/placed on local|hi from local/.test(log), `a press on the row unfolds what the job wrote (${log.trim().slice(0, 40)})`);
  // The row is what opens (rows-you-open): no Log button, the
  // line says it is open, and Enter on it folds the log away again.
  const opened = await page.$eval(`.jobstab .jbrow[data-job="${logRow.id}"]`, r => ({
    btn: !!r.querySelector('[data-jb="log"]'), exp: r.querySelector('.jbopen').getAttribute('aria-expanded') }));
  await page.focus(`.jobstab .jbrow[data-job="${logRow.id}"] > .jbopen`);
  await page.keyboard.press('Enter');
  await page.waitForFunction(id => !document.querySelector(`.jobstab .jbrow[data-job="${id}"] .jblog`), logRow.id, { timeout: 10000 })
    .catch(() => {});
  const shut = await page.$(`.jobstab .jbrow[data-job="${logRow.id}"] .jblog`) === null;
  ok(!opened.btn && opened.exp === 'true' && shut,
     `...the row itself opens it, with no Log button, says it is open, and Enter folds it away (${JSON.stringify({ ...opened, shut })})`);
  // ...and on a FAILED row too: the job's own error sentence was read as a
  // failed request and its log kept out, so every failed job read "(this
  // job wrote nothing)".
  let failRow = null;
  for (const id of ids){
    const b = await page.$(`.jobstab .jbrow[data-job="${id}"][data-state="failed"] > .jbopen > .td:nth-child(3)`);
    if (b){ failRow = { id, b }; break; }
  }
  ok(failRow, `a failed job this file queued is on the tab with a log to unfold`);
  if (failRow){
    await failRow.b.click();
    await page.waitForFunction(id => /about to fail/.test(document.querySelector(`.jobstab .jbrow[data-job="${id}"] .jblog`)?.textContent || ''),
                               failRow.id, { timeout: 10000 }).catch(() => {});
    const flog = await page.$eval(`.jobstab .jbrow[data-job="${failRow.id}"] .jblog`, e => e.textContent);
    ok(/about to fail/.test(flog), `a press on a failed row unfolds what it wrote, not "(this job wrote nothing)" (${flog.trim().slice(0, 40)})`);
  }

  // a running job from the tab: Cancel on the row
  const q = await exec({ id: 'local',
    argv: ['sh', '-c', 'echo tick; sleep 60'] });
  await page.waitForSelector(`.jobstab .jbrow[data-job="${q.job}"][data-state="running"] [data-jb="cancel"]`,
                             { timeout: 15000 });
  // Counted by the tiles (the page heads: no words on the bar), running
  // and waiting each their own.
  await page.waitForFunction(() => [...document.querySelectorAll('.jobstab .pgl')].some(t => /running/.test(t.textContent) && /[1-9]/.test(t.textContent)),
                             null, { timeout: 10000 }).catch(() => {});
  const bar = await page.$eval('.jobstab', e => [...e.querySelectorAll('.pgl')].map(t => t.textContent.replace(/\s+/g, ' ').trim()).join(' | '));
  ok(/\b[1-9]\d* running/.test(bar), `the status line counts what is not over (${bar})`);
  await page.click(`.jobstab .jbrow[data-job="${q.job}"] [data-jb="cancel"]`);
  await page.waitForSelector(`.jobstab .jbrow[data-job="${q.job}"][data-state="canceled"]`,
                             { timeout: 15000 });
  ok(true, 'Cancel on the row stops it, and the row follows the revision to canceled');

  // The chips: one per way a job stands, Failed among them, each
  // narrowing the list to its own; the address says which.
  await page.waitForSelector('.jobstab [data-jbshow="failed"]', { timeout: 10000 });
  await page.click('.jobstab [data-jbshow="failed"]');
  await page.waitForFunction(() => location.hash === '#/jobs/failed'
    && document.querySelector('.jobstab [data-jbshow="failed"].on'), null, { timeout: 10000 });
  const states = await page.$$eval('.jobstab .jbrow:not(.fghost)', rs => [...new Set(rs.map(r => r.dataset.state))]);
  ok(states.length === 1 && states[0] === 'failed',
     `the Failed chip lists the failed jobs alone, at #/jobs/failed (${states.join(', ')})`);
  await page.click('.jobstab [data-jbshow=""]');
  await page.waitForFunction(() => location.hash === '#/jobs'
    && new Set([...document.querySelectorAll('.jobstab .jbrow:not(.fghost)')].map(r => r.dataset.state)).size > 1, null, { timeout: 10000 });
  ok(true, '...and All puts every job back');
  // An address naming the chip opens the page on it: Home's "failed today".
  await page.evaluate(() => { location.hash = '#/jobs/failed'; });
  await page.waitForFunction(() => document.querySelector('.jobstab [data-jbshow="failed"].on'), null, { timeout: 10000 });
  ok(true, '#/jobs/failed opens the page narrowed to the failed jobs');
  // Home's "N failed today" opens on what it counted, not on every
  // failure: a failure from yesterday is under Failed and not here.
  await page.evaluate(() => { location.hash = '#/jobs/failed-today'; });
  await page.waitForFunction(() => document.querySelector('.jobstab [data-jbshow="failed-today"].on'), null, { timeout: 10000 });
  // Put in once a read of the list already out has landed, then drawn and
  // read in the same task: a read landing after it took it out again, and
  // Failed counted one fewer.
  const today = await page.evaluate(async () => {
    await readingOf('jobs').busy;
    const y = { id: 'j_yesterday', type: 'exec', state: 'failed', queued: jobsToday() - 7200, ended: jobsToday() - 3600, spec: {} };
    if (!jobsList.some(j => j.id === y.id)) jobsList.push(y);
    readMoved('jobs');
    drawPanes();
    return {
      rows: [...document.querySelectorAll('.jobstab .jbrow:not(.fghost)')].map(r => [r.dataset.job, r.dataset.state]),
      chip: document.querySelector('.jobstab [data-jbshow="failed-today"] .pill')?.textContent,
      failed: document.querySelector('.jobstab [data-jbshow="failed"] .pill')?.textContent };
  });
  ok(today.rows.length && today.rows.every(([id, s]) => s === 'failed' && id !== 'j_yesterday')
     && Number(today.chip) === today.rows.length && Number(today.failed) === today.rows.length + 1,
     `#/jobs/failed-today lists today's failures alone, under a chip whose count is the rows shown (${JSON.stringify(today)})`);
  await page.evaluate(() => { jobsList = jobsList.filter(j => j.id !== 'j_yesterday'); readMoved('jobs'); jobsShowSet(''); drawPanes(); shellSync(); });

  // A kind with no command of its own says what it did, where a storage
  // walk read as a bare "exec".
  const titles = await page.evaluate(() => ['storage', 'agent-login', 'agent-logout']
    .map(type => jobTitle({ type, spec: { timeout: 900, agent: 'claude' } })));
  ok(titles.every(t => !/exec/.test(t)) && titles[0] === 'measure the disks',
     `a storage job's row is titled what it did, not "exec" (${titles.join(' | ')})`);
  // ...and every agent's sign-in and sign-out in that agent's name: one
  // pair of jobs for all of them, the spec naming which. A job kept from
  // before the pair, named for one agent, reads by the same words.
  const agj = await page.evaluate(() => [['agent-login', { agent: 'codex' }], ['agent-logout', { agent: 'copilot' }], ['agent-login', { agent: 'claude' }],
    ['codex-login', {}], ['copilot-update', { action: 'remove' }], ['claude-update', {}]].map(([type, spec]) => jobTitle({ type, spec })));
  ok(agj.join(' | ') === 'sign ChatGPT in | sign Copilot out | sign Claude in | sign ChatGPT in | remove Copilot CLI | update Claude Code',
     `each agent's jobs are named for it, a kept one from before included (${agj.join(' | ')})`);
  // A tell names the session by its project, not by its tmux name.
  const tell = await page.evaluate(() => [
    jobTitle({ type: 'tell', spec: { session: 'u_525cbd90~claude-hello', text: 'Polish the header' } }),
    jobTitle({ type: 'tell', spec: { session: 'claude-hello', text: 'go' } })]);
  ok(tell.every(t => /^tell Claude on hello: "/.test(t) && !/u_525cbd90|claude-hello/.test(t)),
     `a tell job names the session as Claude on its space (${tell.join(' | ')})`);
  // ...and another agent's by that agent, as the bell's asking row is
  // (it read "Claude on codex-hello" for a ChatGPT session).
  const other = await page.evaluate(() => [agentSessionWords('u_525cbd90~codex-hello'), jobSessionWords('codex-hello')]);
  ok(other.every(t => t === 'ChatGPT on hello'), `a ChatGPT session is ChatGPT on its space (${other.join(' | ')})`);
  // ...and at 1280 the table gives its room to the Job column: no word is
  // cut, Node and By are whole, and no blank band is left at the right.
  const cols = await page.evaluate(() => {
    const line = document.querySelector('.jobstab .jbtbl .jbrow .tline');
    const cell = th => line.querySelector(th ? `.td[data-th="${th}"]` : '.td.lead');
    const cut = ['Node', 'By'].filter(th => { const c = cell(th); return c.scrollWidth > c.clientWidth + 1; });
    const act = line.querySelector('.td.act').getBoundingClientRect().width;
    return { job: Math.round(cell('').getBoundingClientRect().width), cut, act: Math.round(act),
             wrap: getComputedStyle(cell('')).overflowWrap };
  });
  ok(cols.job >= 220 && !cols.cut.length && cols.act <= 100 && cols.wrap === 'break-word',
     `the Job column has the room, Node and By are whole and the buttons' column is one button wide (${JSON.stringify(cols)})`);
  // A job not over says the clock time it has been waiting or running
  // since, which fits the When column whole ("started just now" was cut).
  const when = await page.evaluate(() => {
    const now = Math.floor(Date.now() / 1000);
    return [jobWhen({ state: 'running', started: now - 5 }), jobWhen({ state: 'queued', queued: now - 5 }),
            jobWhen({ state: 'succeeded', started: now - 50, ended: now - 5 })];
  });
  ok(/^since \d{1,2}:\d\d/.test(when[0]) && /^queued \d{1,2}:\d\d/.test(when[1]) && when[2] === 'just now',
     `a running or waiting job says the time it began, an ended one how long ago (${when.join(' | ')})`);
});

// An opened job that has left the list (it holds the newest hundred) is
// let go: it was read again by its id on every read of the list, for the
// page's life.
await section("An opened job that has left the list is asked for no more", async () => {
  const got = await page.evaluate(async () => {
    const id = 'j_left_the_list', fresh = 'j_never_listed', real = window.fetch;
    const asked = { [id]: 0, [fresh]: 0 };
    // A read of either by its id is counted and answered here as the server
    // answers a job it does not hold, in words.
    window.fetch = function(u, ...a){
      const k = [id, fresh].find(x => String(u).includes('id=' + x));
      if (!k) return real.call(this, u, ...a);
      asked[k]++;
      return Promise.resolve(new Response(JSON.stringify({ error: 'no such job of yours' }), { headers: { 'Content-Type': 'application/json' } }));
    };
    // One whose log was read while it was listed, and one opened by its id
    // that no list has held.
    jobsOpen.add(id); jobsLogs[id] = 'its last words'; jobsLogsEnded.add(id);
    jobsOpen.add(fresh);
    try{ await loadJobs(); await loadJobs(); await loadJobs(); }
    finally{ window.fetch = real; }
    const kept = { open: jobsOpen.has(id), log: id in jobsLogs, ended: jobsLogsEnded.has(id), fresh: jobsOpen.has(fresh), missed: jobsMissed.has(fresh) };
    for (const k of [id, fresh]){ jobsOpen.delete(k); delete jobsLogs[k]; jobsLogsEnded.delete(k); jobsMissed.delete(k); }
    return { asked: [asked[id], asked[fresh]], kept, listed: (jobsList || []).length };
  });
  ok(got.asked[0] === 0 && !got.kept.open && !got.kept.log && !got.kept.ended && got.listed > 0,
     `a job opened and since gone from the list is not read again, and nothing is kept of it (${JSON.stringify(got)})`);
  ok(got.asked[1] === 1 && !got.kept.fresh && !got.kept.missed,
     `...and one opened by its id that the list never held is asked for once, then let go (${JSON.stringify(got)})`);
});

// aerie jobs reads the same listing the tab does, through the API as the
// caller: an administrator sees every job, and a session its own project's
// and no other, by name or by id (it read the store directly, which
// on the machine holding the controller's state showed a session every
// project's jobs).
await section("aerie jobs reads the same listing the tab does, through the API as the", async () => {
  const admin = { ...process.env, AERIE_ROLE: 'controller', AERIE_TOKEN: '', DASHBOARD_AUTH: 'test:test',
                  AERIE_CONTROLLER: base, DASHBOARD_STATE: `${DIR}/state`, WORKSPACE: `${DIR}/ws` };
  const bbj = (...a) => execFileSync('bash', ['scripts/aerie', 'jobs', ...a], { encoding: 'utf8', cwd: REPO, env: admin });
  const out = bbj();
  ok(/canceled/.test(out) && /exit 7/.test(out) && /controller/.test(out) && /exec sh -c/.test(out),
     'aerie jobs lists the recent jobs with state, node and reason');
  // ...and one job's LOG, which is the half that was missing: a failed job
  // with an exit code and nothing to read is not something anybody can act
  // on. The listing has never been per project (it reads the store, not the
  // API), and this is the same answer one level down.
  const id = (out.match(/\bj_[0-9a-f]{8}\b/) || [])[0];
  ok(!!id, `the listing names ids that can be asked about (${id || "none"})`);
  const one = bbj(id);
  ok(one.split('\n').filter(l => /\bj_[0-9a-f]{8}\b/.test(l)).length === 1,
     'aerie jobs ID answers about that job alone, not the whole list');
  ok(/---- log|wrote nothing/.test(one),
     '...and prints what it wrote, or says plainly that it wrote nothing');
  let missing = '';
  try { bbj('j_deadbeef'); } catch (e) { missing = (e.stdout + '' + e.stderr).toString(); }
  ok(/no such job/.test(missing), '...and an id that is not there says so rather than listing everything');
  // As a session of alpha: its project's jobs only, and another project's
  // job by id is "no such job", the same answer a typo gets.
  const H = OWNER;
  // One of beta's, so there is something to keep out of alpha's view.
  await exec({ id: 'local', project: 'beta', argv: ['true'] });
  const all = (await (await fetch(base + '/api/v1/jobs?n=100', { headers: H })).json()).jobs || [];
  const theirs = all.filter(j => j.project && j.project !== 'alpha').map(j => j.id);
  const tok = execFileSync('bash', [`${REPO}/scripts/aerie`, 'users', 'token', 'alpha', 'test'],
    { encoding: 'utf8', env: { ...process.env, DASHBOARD_STATE: `${DIR}/state`, WORKSPACE: `${DIR}/ws` } }).trim();
  const sess = { ...process.env, AERIE_ROLE: 'node', AERIE_CONTROLLER: base, AERIE_TOKEN: tok, AERIE_PROJECT: 'alpha',
                 XDG_CACHE_HOME: `${DIR}/cache-jobs` };
  const bbs = (...a) => { try { return execFileSync('bash', [`${REPO}/scripts/aerie`, 'jobs', ...a],
    { encoding: 'utf8', cwd: `${DIR}/ws/alpha`, env: sess, stdio: ['ignore', 'pipe', 'pipe'] }); }
    catch (e) { return (e.stdout || '') + (e.stderr || ''); } };
  const mineOut = bbs();
  ok(!theirs.some(id => mineOut.includes(id)) && (theirs.length ? /no such job/.test(bbs(theirs[0])) : true),
     `a session's aerie jobs lists its own space's jobs and answers "no such job" for another space's (${
        theirs.length} of others' kept out; ${mineOut.trim().split('\n')[0].slice(0, 70)})`);
  // A container written for alpha (aerie container add --for alpha) carries
  // its own name as its jobs' project, and those are alpha's to see:
  // its record says whose it is. And -n counts what the session sees, not
  // the node's last n before the filter: three of beta's queued after
  // alpha's used to leave aerie jobs -n 2 with nothing of alpha's.
  const { readFileSync: rf, writeFileSync: wf } = await import('node:fs');
  const store = `${DIR}/state/devapps.json`;
  let dev = {}; try { dev = JSON.parse(rf(store, 'utf8')); } catch {}
  dev['alpha-box'] = { main: { source: 'file', for: 'alpha', node: 'local' } };
  wf(store, JSON.stringify(dev));
  const box = await exec({ id: 'local', project: 'alpha-box', argv: ['true'] });
  const own = await exec({ id: 'local', project: 'alpha', argv: ['true'] });
  for (let i = 0; i < 3; i++) await exec({ id: 'local', project: 'beta', argv: ['true'] });
  await settled(box.job); await settled(own.job);
  const withBox = bbs();
  ok(withBox.includes(box.job) && /exec true/.test(withBox),
     `a session sees the jobs of a container written for its space (${box.job})`);
  ok(!/no such job/.test(bbs(box.job)), '...and reads one of those by id');
  const two = bbs('-n', '2').trim().split('\n').filter(l => /^\s*j_/.test(l));
  ok(two.length === 2 && two.some(l => l.includes(box.job)) && two.some(l => l.includes(own.job)),
     `aerie jobs -n 2 is the session's own last two, whatever else the node ran since (${two.map(l => l.trim().slice(0, 12)).join(', ')})`);
});

await section("An address set by hand while a draw runs before its hashchange", async () => {
  // An address set by hand while a draw runs before its hashchange (a poll
  // landing between them) still opens its page, not the one being left
  // (#/jobs opened Build > Phone on a test install).
  for (const to of ['#/home', '#/jobs']) {
    await page.evaluate(t => { location.hash = t; render(); }, to);
    await page.waitForFunction(t => routeOf(tabOf(panes[0])) === t, to, { timeout: 10000 }).catch(() => {});
    const at = await page.evaluate(() => [location.hash, routeOf(tabOf(panes[0]))]);
    ok(at[0] === to && at[1] === to, `${to} set by hand with a draw before its hashchange opens ${to} (${at.join(' | ')})`);
  }
});

ok(page.errors.length === 0,
   `zero console errors${page.errors.length ? ': ' + page.errors[0] : ''}`);
await done(browser);
