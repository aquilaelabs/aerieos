// The Profile's conversation logs: an account's own transcripts, listed
// newest first with the first thing typed, and each downloadable as a text
// that carries the words, every command Claude ran and what came back, and
// never Claude's private reasoning nor another account's file.
import { URL, launch, newPage, ok, done, ready, DIR, splitPick, section, REPO, aerie, until, member, asUser } from './lib.mjs';
import { mkdirSync, writeFileSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

const uid = JSON.parse(readFileSync(`${DIR}/state/users.json`, 'utf8')).users.test.uid;
const slug = p => p.replace(/\//g, '-');
const line = o => JSON.stringify(o) + '\n';
const msg = (type, content, extra = {}) => ({ type, timestamp: '2026-09-28T10:15:00.000Z',
  message: { role: type, content }, ...extra });
const tree = join(DIR, 'home', '.claude', 'projects', slug(join(DIR, 'ws', 'alpha')));
mkdirSync(tree, { recursive: true });
writeFileSync(join(tree, 'conv-one-2026.jsonl'), [
  line({ type: 'summary', summary: 'not a turn' }),
  line(msg('user', 'Please tick the roadmap item off for me')),
  line(msg('assistant', [{ type: 'thinking', thinking: 'SECRET REASONING' },
    { type: 'text', text: 'Reading the roadmap first.' },
    { type: 'tool_use', id: 't1', name: 'Bash', input: { command: 'aerie roadmap show R4', description: 'Read item four' } }])),
  line(msg('user', [{ type: 'tool_result', tool_use_id: 't1', content: 'R4  The thing to do\n  1. a step' }])),
  line(msg('assistant', [{ type: 'tool_use', id: 't2', name: 'Read', input: { file_path: '/workspace/alpha/README.md' } }])),
  line(msg('user', [{ type: 'tool_result', tool_use_id: 't2', content: [{ type: 'text', text: 'hello readme' }], is_error: true }])),
  line(msg('user', 'SIDECHAIN WORDS', { isSidechain: true })),
  line(msg('user', 'Stop hook feedback: a check failed', { isMeta: true })),
  line(msg('assistant', [{ type: 'text', text: 'Done: R4 is ticked.' }])),
].join(''));
// An older one from a worktree session, listed after the newer.
const wt = join(DIR, 'home', '.claude', 'projects', slug(join(DIR, 'ws', '.worktrees', 'alpha', uid)));
mkdirSync(wt, { recursive: true });
writeFileSync(join(wt, 'conv-two-2025.jsonl'), line(msg('user', 'An earlier chat from the worktree')));
const old = new Date('2025-01-01T00:00:00Z');
const { utimesSync } = await import('node:fs');
utimesSync(join(wt, 'conv-two-2025.jsonl'), old, old);

// The stamps are the controller's local time; the server runs on this box.
const local = t => { const d = new Date(t), p = n => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`; };
const AT = local('2026-09-28T10:15:00.000Z');
const ZONE = Intl.DateTimeFormat().resolvedOptions().timeZone;
const browser = await launch();
const page = await newPage(browser);
await page.goto(URL); await ready(page);
// Your conversations are the project's notebook's, in its Sessions view
// beside Overview, no longer a section of Profile.
await page.evaluate(() => openProfileTab());
await page.waitForSelector('.profiletab .snav [data-spick]', { timeout: 15000 });
ok(!(await page.$('.profiletab .snav [data-spick="logs"]')) && !(await page.$('.profiletab .cvlogs')),
   'Profile no longer lists conversations');
await page.evaluate(() => openNotebook('alpha', 'sessions'));
await page.waitForSelector('.nb .nbview[data-view="sessions"] .cvlogs .artrow', { timeout: 15000 });
const SESS = '.nb .nbview[data-view="sessions"]';
const rows = await page.$$eval(`${SESS} .cvlogs .artrow`, els => els.map(e => ({
  text: e.textContent.replace(/\s+/g, ' ').trim(), href: e.querySelector('a.btn')?.getAttribute('href') || '' })));
ok(rows.length >= 2, `the Sessions view lists the account's conversations on the space (${rows.length})`);
ok(/Please tick the roadmap item off/.test(rows[0].text), `the newest first, with the first thing typed: ${rows[0].text.slice(0, 70)}`);
ok(rows[0].href === `/api/transcript?project=alpha&id=conv-one-2026&tz=${encodeURIComponent(ZONE)}`, `its Download is the transcript by space and id, in this browser's zone: ${rows[0].href}`);
ok(rows.some(r => /An earlier chat from the worktree/.test(r.text)), 'a worktree session of the same space is listed with it');
const i1 = rows.findIndex(r => /conv-one-2026/.test(r.href)), i2 = rows.findIndex(r => /conv-two-2025/.test(r.href));
ok(i1 >= 0 && i2 > i1, 'newest first');
ok(await page.$eval(`${SESS} .cvlogs .artrow a.btn`, a => a.hasAttribute('download') && a.getBoundingClientRect().height >= 30),
  'the download is a link dressed as a button, a tap tall');
ok(await page.$$eval(`${SESS} .cvlogs .artrow`, els => els.length > 1 && els.slice(0, -1).every(e => getComputedStyle(e).borderBottomWidth === '1px')),
  "the rows are the Artifacts view's: a hairline between each");

const got = await page.evaluate(async href => {
  const r = await fetch(href);
  return { status: r.status, type: r.headers.get('content-type'), disp: r.headers.get('content-disposition'), text: await r.text() };
}, rows[0].href);
ok(got.status === 200 && /^text\/plain/.test(got.type), `the download is plain text (${got.status} ${got.type})`);
ok(/attachment; filename="claude-alpha-\d{8}-\d{4}-conv-one.txt"/.test(got.disp), `named for the space, the time and the session: ${got.disp}`);
ok(/^Conversation on alpha, session conv-one-2026/.test(got.text), 'headed with the space and the session');
ok(got.text.includes(`You (${AT}):\nPlease tick the roadmap item off for me`), `what you said, stamped in local time (${AT})`);
ok(got.text.includes(`Claude (${AT}):\nReading the roadmap first.`), 'what Claude said');
ok(/\$ aerie roadmap show R4\n  \(Read item four\)/.test(got.text), 'a shell command as typed, with what it was for');
ok(/Result:\nR4  The thing to do\n  1\. a step/.test(got.text), 'and what bb answered, whole');
ok(/Read: \/workspace\/alpha\/README\.md\nResult \(error\):\nhello readme/.test(got.text), 'a file read by its path, and a failed result marked');
ok(got.text.includes(`Claude (${AT}):\nDone: R4 is ticked.`), 'the closing words');
ok(got.text.includes(`System (${AT}):\nStop hook feedback: a check failed`), 'what a hook put in front of Claude is headed System, not You');
ok(!/SECRET REASONING/.test(got.text), "Claude's private reasoning is not in it");
ok(!/SIDECHAIN WORDS/.test(got.text), 'a subagent side chain is not in it');
ok(!/not a turn/.test(got.text), 'a summary line is not in it');

// Read here: the same conversation as turns in a dialog, Claude's
// commands folded under its turn with what each answered.
await page.click(`${SESS} .cvlogs .artrow [data-cvread="conv-one-2026"]`);
await page.waitForSelector('#cvModal:not([hidden]) .cvturn', { timeout: 15000 });
const read = await page.evaluate(() => ({
  turns: [...document.querySelectorAll('#cvBody .cvturn')].map(t => ({
    who: t.querySelector('.cvwho')?.textContent || '', text: t.querySelector('.cvtext')?.textContent || '',
    tools: [...t.querySelectorAll('details.cvtool')].map(d => ({ call: d.querySelector('summary').textContent,
      result: d.querySelector('pre').textContent, err: d.classList.contains('err'), open: d.open })) })),
  title: document.getElementById('cvTitle').textContent }));
const toolsAll = read.turns.flatMap(t => t.tools);
ok(read.title === 'Conversation on alpha' && read.turns.some(t => /^You/.test(t.who) && /Please tick the roadmap item off/.test(t.text))
   && read.turns.some(t => /^System/.test(t.who) && /Stop hook feedback/.test(t.text)),
   `Read opens the conversation as turns, yours, Claude's and the system's (${read.turns.map(t => t.who.split(' ')[0]).join(',')})`);
ok(toolsAll.some(c => c.call === '$ aerie roadmap show R4' && /R4  The thing to do/.test(c.result) && !c.open)
   && toolsAll.some(c => /^Read: \/workspace\/alpha\/README\.md/.test(c.call) && c.err),
   `...Claude's commands folded under its turn, each with what it answered, a failed one marked (${toolsAll.map(c => c.call).join(' | ').slice(0, 120)})`);
ok(!read.turns.some(t => /SECRET REASONING|SIDECHAIN WORDS/.test(t.text)), "...and neither Claude's reasoning nor a side chain is in it");
const tall = await page.$eval('#cvModal .box', b => Math.round(b.getBoundingClientRect().height));
// ...and one with nothing said in it is a box its own size, not a screen
// of nothing over a Close (the dialog pass's walk, 17 Nov).
const empty = await page.evaluate(() => { const was = $('cvBody').innerHTML;
  $('cvBody').innerHTML = '<div class="empty">Nothing said in it yet.</div>';
  const h = Math.round(document.querySelector('#cvModal .box').getBoundingClientRect().height);
  $('cvBody').innerHTML = was; return h; });
ok(empty < 260 && tall > empty * 2, `...and a conversation with nothing said in it is a dialog its own size (${empty}px, a read one ${tall}px)`);
await page.click('#cvClose');
// Any one of them resumed (the Claude button resumes
// only the last): Resume opens the chooser with that conversation picked
// under its Resume, whose press starts it, and nothing starts
// until then.
await page.click(`${SESS} .cvlogs .artrow [data-cvresume="conv-two-2025"]`);
await page.waitForSelector('.resumemenu', { state: 'attached', timeout: 10000 }).catch(() => {});
const rm = await page.evaluate(() => ({ open: resumeFor, pick: rmConv?.project === 'alpha' ? rmConv.id : null, step: !!resumePick,
  anchor: !!document.querySelector('[data-c="alpha"]'),
  said: (typeof notes !== 'undefined' ? notes : []).map(n => n.msg).join(' '),
  started: tabs.some(t => /:r:conv-two-2025/.test(String(t.arg))) }));
// With Start Claude on show it opens the chooser there; without (Claude Code
// not installed on this fixture's node) it says why rather than doing nothing.
ok(!rm.started && !rm.step && (rm.anchor ? rm.open === 'alpha' && rm.pick === 'conv-two-2025'
                                         : /not installed|cannot start/.test(rm.said)),
   `Resume opens the chooser with the conversation picked under Resume, or says why it cannot, starting nothing yet (${JSON.stringify(rm)})`);
await page.evaluate(() => { resumePick = null; resumeFor = null; drawProjects(state.projects); });

// A label, a note and Kept: Edit swaps a row's
// fields in, Save says each to the controller, and the row is then read by
// its label, its first words still under it.
await section("A label, a note and Kept", async () => {
  const ROW = `${SESS} [data-cvrow="conv-two-2025"]`;
  await page.click(`${ROW} [data-cvedit]`);
  await page.waitForSelector(`${ROW} .cvform`, { timeout: 10000 });
  const form = await page.$eval(`${ROW}`, e => ({ fields: [...e.querySelectorAll('.cvform input, .cvform textarea')].map(x => x.className),
    labels: [...e.querySelectorAll('.cvform label')].map(x => x.textContent.replace(/\?$/, '').trim()), acts: [...e.querySelectorAll('button')].map(b => b.textContent.trim()) }));
  ok(form.acts.join() === 'Cancel,Save' && /cvLabel/.test(form.fields.join()) && /cvNote/.test(form.fields.join()) && /cvKeep/.test(form.fields.join()),
     `Edit swaps the row's label, note and Keep in, with Cancel and Save and none of the row's other presses (${form.labels.join(' | ')}; ${form.acts.join(' | ')})`);
  await page.fill(`${ROW} .cvLabel`, 'The worktree chat');
  await page.fill(`${ROW} .cvNote`, 'left off at the token test\nnext: the upgrade suite');
  await page.check(`${ROW} .cvKeep`);
  await page.click(`${ROW} [data-cvsave]`);
  await page.waitForFunction(sel => /The worktree chat/.test(document.querySelector(sel + ' .cvlabel')?.textContent || ''), ROW, { timeout: 10000 }).catch(() => {});
  const row = await page.$eval(ROW, e => ({ label: e.querySelector('.cvlabel')?.textContent || '', first: e.querySelector('.first')?.textContent || '',
    note: e.querySelector('.cvnote')?.textContent || '', pills: [...e.querySelectorAll('.pill')].map(x => x.textContent.trim()), form: !!e.querySelector('.cvform') }));
  const api = await page.evaluate(async () => ((await (await fetch('/api/transcripts?project=alpha')).json()).rows || []).find(r => r.id === 'conv-two-2025'));
  ok(row.label === 'The worktree chat' && /An earlier chat from the worktree/.test(row.first) && /left off at the token test/.test(row.note) && row.pills.includes('kept') && !row.form,
     `the row is read by its label, its first words and its note under it, and says it is kept (${JSON.stringify(row)})`);
  ok(api.label === 'The worktree chat' && api.note === 'left off at the token test\nnext: the upgrade suite' && api.kept === true,
     `...and the controller keeps the three (${JSON.stringify({ label: api.label, note: api.note, kept: api.kept })})`);
  // The space card's picker is one pulldown of them, each by its label or
  // its first words, its agent and when; the picked one's note under it.
  // Where this fixture's chooser has a Resume band at all (a node Claude
  // Code runs on); sessions.mjs holds the band's shape on a phone.
  await page.evaluate(() => { resumeFor = null; openClaude('alpha'); });
  if (await page.waitForSelector('.resumemenu #rmConvSel', { state: 'attached', timeout: 8000 }).then(() => true, () => false)){
    const pick = await page.evaluate(() => { const m = document.querySelector('.resumemenu'); const s = m?.querySelector('#rmConvSel');
      return { options: [...(s?.options || [])].map(o => o.textContent), presses: [...(m?.querySelectorAll('.rmconv button') || [])].map(b => b.textContent.trim()),
               all: m?.querySelector('[data-rmall]')?.textContent.trim() || '', rows: m?.querySelectorAll('.rmconv').length }; });
    ok(pick.rows === 1 && pick.presses.join() === 'Resume' && pick.options.length >= 2 && pick.options.some(o => /^The worktree chat · Claude · .* · kept$/.test(o))
       && pick.options.some(o => /^Please tick the roadmap item off.* · Claude · /.test(o)) && /^All \d+ conversations$/.test(pick.all),
       `the card's picker is one pulldown and one Resume: a labeled one by its label, another by its first words, each with its agent and when (${pick.options.join(' || ')}; ${pick.all})`);
    await page.selectOption('.resumemenu #rmConvSel', 'conv-two-2025');
    await page.waitForFunction(() => /left off at the token test/.test(document.querySelector('.resumemenu .rmnote')?.textContent || ''), null, { timeout: 10000 }).catch(() => {});
    const picked = await page.evaluate(() => ({ note: document.querySelector('.resumemenu .rmnote')?.textContent || '', cv: document.querySelector('.resumemenu [data-cv]')?.dataset.cv || '' }));
    ok(/left off at the token test/.test(picked.note) && picked.cv === 'conv-two-2025', `picking one shows its note under it and points Resume at it (${JSON.stringify(picked)})`);
    // Resume lists the conversations of the agent Start has picked, so
    // picking another agent never offers Claude's: that agent's own, or
    // words saying it has none here yet with the way to all of them.
    const other = await page.evaluate(async () => {
      const m = () => document.querySelector('.resumemenu');
      const opts = () => [...(m()?.querySelectorAll('#rmConvSel option') || [])].map(o => o.textContent);
      const same = opts(), to = [...(m()?.querySelector('#rmAgentSel')?.options || [])].find(o => o.value !== rmAgent.agent);
      if (!to) return { same, other: '' };
      const was = rmAgent;
      rmAgent = { project: 'alpha', agent: to.value };
      placeResumeMenu();
      await new Promise(r => setTimeout(r, 200));
      const said = { other: to.textContent, opts: opts(), state: m()?.querySelector('.rmgroup .rmstate')?.textContent || '', all: !!m()?.querySelector('[data-rmall]') };
      rmAgent = was;
      placeResumeMenu();
      await new Promise(r => setTimeout(r, 200));
      return { same, ...said, back: opts().length };
    });
    ok(other.same.every(o => / · Claude · /.test(o)) && (!other.other || (other.opts.every(o => o.includes(` · ${other.other} · `))
         && (other.opts.length || (other.state === `No ${other.other} conversation here yet: one started here is kept to go on with.` && other.all)) && other.back === other.same.length)),
       `...and it lists only the agent Start has picked: another agent's pick shows its own or says it has none yet, never Claude's (${JSON.stringify(other)})`);
    await page.evaluate(() => document.querySelector('.resumemenu [data-rmall]')?.click());
    await page.waitForSelector(`${SESS} .cvlogs .artrow`, { timeout: 10000 });
    ok(await page.evaluate(() => !document.querySelector('.resumemenu') && !!document.querySelector('.nb .nbview[data-view="sessions"]:not([hidden]) .cvlogs')),
       'All conversations opens the notebook\'s Sessions view and shuts the chooser');
  }
  // The chooser is a dialog over the page: put away before the page under
  // it is pressed, as a person would.
  await page.evaluate(() => closeResumeMenu());
  await page.evaluate(() => openNotebook('alpha', 'sessions'));
  await page.waitForSelector(`${SESS} .cvlogs .artrow`, { timeout: 10000 });
});

const tokyo = await page.evaluate(async () => (await fetch('/api/transcript?project=alpha&id=conv-one-2026&tz=Asia/Tokyo')).text());
ok(/You \(2026-09-28 19:15\):/.test(tokyo), 'the stamps follow the zone the link names');
const nozone = await page.evaluate(async () => (await fetch('/api/transcript?project=alpha&id=conv-one-2026&tz=Mars%2FOlympus')).status);
ok(nozone === 200, `a zone that is not one falls back to the controller's own (${nozone})`);
const miss = await page.evaluate(async () => (await fetch('/api/transcript?project=alpha&id=nope')).status);
ok(miss === 404, `an id the account has no transcript for is not found (${miss})`);
const bad = await page.evaluate(async () => (await fetch('/api/transcript?project=alpha&id=..%2F..%2Fconv-one-2026')).status);
ok(bad === 404, `a path in the id is not found either (${bad})`);
const none = await page.evaluate(async () => (await fetch('/api/transcript?project=nosuch&id=conv-one-2026')).status);
ok(none === 400, `a space that is not one is refused as not a space (${none})`);

// ---- a session reads its account's own conversations, on its project and on a read ----
// The operator's ask: a session on alpha, with beta among alpha's
// reads, reads the account's conversations on beta, through aerie transcripts;
// a project alpha does not read is not a project to it, and nothing of
// another account's is ever found.
const { execFileSync } = await import('node:child_process');
const betaTree = join(DIR, 'home', '.claude', 'projects', slug(join(DIR, 'ws', 'beta')));
mkdirSync(betaTree, { recursive: true });
writeFileSync(join(betaTree, 'beta-chat-1.jsonl'), line(msg('user', 'Make the beta page blue')) + line(msg('assistant', [{ type: 'text', text: 'Blue it is.' }])));
const token = execFileSync('bash', [`${REPO}/scripts/aerie`, 'users', 'token', 'alpha', 'test'], { encoding: 'utf8',
  env: { ...process.env, AERIE_ROLE: 'controller', AERIE_TOKEN: '', DASHBOARD_STATE: `${DIR}/state`, WORKSPACE: `${DIR}/ws` } }).trim();
const asSession = { headers: { Authorization: 'Bearer ' + token } };
const sfetch = (path, opts = {}) => fetch(URL.replace(/\/$/, '') + path, { ...opts, headers: { ...(opts.headers || {}), ...asSession.headers } });
await page.evaluate(async () => { await fetch('/api/prefs', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ project: 'alpha', reads: ['beta'] }) }); });
const own = await (await sfetch('/api/transcripts?project=alpha')).json();
ok(own.rows?.some(r => r.id === 'conv-one-2026'), `a session lists the account's conversations on its own space (${(own.rows || []).length})`);
// Make visible and Delete are the person's, from the Sessions view's ⋯:
// a session reads conversations, it does not share
// or delete them.
const bySession = await (await sfetch('/api/transcripts', { method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ project: 'alpha', id: 'conv-two-2025', action: 'share' }) })).json();
ok(/not by a session/.test(bySession.error || ''), `a session cannot make a conversation visible (${bySession.error})`);
await page.evaluate(() => openNotebook('alpha', 'sessions'));
await page.waitForSelector(`${SESS} [data-cvresume="conv-two-2025"]`, { timeout: 15000 });
const rowOf = id => `${SESS} .artrow:has([data-cvresume="${id}"])`;
await section("A person's own session says the same of their conversations", async () => {
  // A person's own session says the same of their conversations (aerie transcripts label).
  const cliS = (...a) => aerie(a, {
    env: { AERIE_ROLE: 'node', AERIE_CONTROLLER: URL.replace(/\/$/, ''), AERIE_TOKEN: token, AERIE_PROJECT: 'alpha', XDG_CACHE_HOME: `${DIR}/cache-transcripts` } });
  const said = cliS('transcripts', 'label', 'conv-one-2026', 'Ticking', 'the', 'roadmap');
  const list2 = cliS('transcripts', 'list');
  ok(/conv-one-2026 is labeled: Ticking the roadmap/.test(said) && /conv-one-2026 .*Ticking the roadmap/.test(list2) && /conv-two-2025 .*kept {2}The worktree chat\n {6}note: left off at the token test next: the upgrade suite/.test(list2),
     `aerie transcripts label names one from a session, and the list prints each under its label, a kept one marked and its note under it (${said.trim()})`);
  const del = await sfetch('/api/transcripts', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ project: 'alpha', id: 'conv-one-2026', action: 'delete' }) }).then(r => r.status, () => 0);
  ok(del === 403, `...while deleting one stays its person's, never a session's (${del})`);
});
// A row's ⋯ opened until its item shows: a redraw landing between
// the press and the menu replaced the row, and the menu opened on the one
// taken away.
// The press itself is inside the loop too: the menu shut by a
// redraw between its item showing and the press left the press waiting
// a minute on an item no longer visible.
const pressInMenu = async (id, item) => {
  for (let i = 0; i < 4; i++){
    await page.click(`${rowOf(id)} .more > button`);
    if (!await page.waitForSelector(`${rowOf(id)} ${item}`, { state: 'visible', timeout: 3000 }).then(() => true, () => false)) continue;
    if (await page.click(`${rowOf(id)} ${item}`, { timeout: 3000 }).then(() => true, () => false)) return;
  }
  await page.click(`${rowOf(id)} ${item}`);
};
await pressInMenu('conv-two-2025', '[data-cvshare]');
// The row's text, not a pill: its agent already wears one.
await page.waitForFunction(sel => /visible to every session/.test(document.querySelector(sel)?.textContent || ''),
                           rowOf('conv-two-2025'), { timeout: 10000 }).catch(() => {});
// Drawn on the press (under a menu that shuts on it);
// the controller follows.
const convRows = () => page.evaluate(async () => (await (await fetch('/api/transcripts?project=alpha')).json()).rows || []);
const shared = await until(async () => (await convRows()).find(r => r.id === 'conv-two-2025')?.shared, 10000);
ok(shared === true && /visible to every session/.test(await page.$eval(rowOf('conv-two-2025'), e => e.textContent)),
   `Make visible marks it visible to every session on the space, on the press (${shared})`);
// Visible is read and downloaded by another account on the space, never
// carried on as theirs: the raw file a node fetches before a resume is
// the asker's own alone, so a crafted resume of another's conversation
// finds nothing to resume.
await section("another account reads a visible conversation and cannot resume it", async () => {
  aerie(['users', 'add', 'peer', '--role', 'user'], { input: 'peerpass11\npeerpass11\n', env: { DASHBOARD_STATE: `${DIR}/state` } });
  await member('peer');
  const peer = asUser('peer', 'peerpass11');
  await fetch(URL.replace(/\/$/, '') + '/api/users', { method: 'POST', headers: peer.Authorization ? { ...peer } : peer,
    body: JSON.stringify({ action: 'edit', name: 'peer', projects: ['alpha'] }) }).catch(() => {});
  await fetch(URL.replace(/\/$/, '') + '/api/users', { method: 'POST', headers: { Authorization: 'Basic ' + Buffer.from('test:test').toString('base64'), 'Content-Type': 'application/json' },
    body: JSON.stringify({ action: 'edit', name: 'peer', projects: ['alpha'] }) });
  const as = async q => { const r = await fetch(URL.replace(/\/$/, '') + `/api/transcript?project=alpha&id=conv-two-2025&${q}`, { headers: peer }); return r.status; };
  const turns = await as('as=turns'), raw = await as('as=raw'), mineRaw = await page.evaluate(async () => (await fetch('/api/transcript?project=alpha&id=conv-two-2025&as=raw')).status);
  ok(turns === 200 && raw === 404 && mineRaw === 200,
     `another account reads a visible conversation (${turns}) and its raw file for a resume is not found for them (${raw}), while its owner's is (${mineRaw})`);
});
await pressInMenu('conv-two-2025', '[data-cvdel]');
await page.waitForFunction(id => !document.querySelector(`[data-cvresume="${id}"]`), 'conv-two-2025', { timeout: 10000 }).catch(() => {});
await until(async () => !(await convRows()).some(r => r.id === 'conv-two-2025'), 10000);
const gone = (await convRows()).map(r => r.id);
ok(!gone.includes('conv-two-2025') && gone.includes('conv-one-2026'), `Delete removes that conversation on the press and no other (${gone.join(', ')})`);
const onRead = await (await sfetch('/api/transcripts?project=beta')).json();
ok(onRead.rows?.length === 1 && onRead.rows[0].id === 'beta-chat-1' && /Make the beta page blue/.test(onRead.rows[0].first),
   `...and on a space its own reads (${JSON.stringify(onRead.rows?.[0] || onRead)})`);
const readText = await sfetch('/api/transcript?project=beta&id=beta-chat-1&as=json');
const rj = await readText.json();
ok(readText.status === 200 && /You \(.*\):\nMake the beta page blue/.test(rj.text) && /Claude \(.*\):\nBlue it is\./.test(rj.text),
   'and reads one there as text, the same text the Profile downloads');
const notRead = await sfetch('/api/transcripts?project=delta');
ok(notRead.status === 400, `a space alpha does not read is not a space to the session (${notRead.status})`);
const cli = (...a) => aerie(a, {
  env: { AERIE_ROLE: 'node', AERIE_CONTROLLER: URL.replace(/\/$/, ''), AERIE_TOKEN: token, AERIE_PROJECT: 'alpha', XDG_CACHE_HOME: `${DIR}/cache-transcripts` } });
const listed = cli('-p', 'beta', 'transcripts');
ok(/^your conversations on beta, every agent's, newest first:\n  beta-chat-1  Claude /.test(listed) && /Make the beta page blue/.test(listed),
   `bb -p NAME transcripts lists the account's conversations on a read space, each marked with its agent (${listed.split('\n')[1]?.trim()})`);
const shown = cli('-p', 'beta', 'transcripts', 'show', 'beta-chat-1', '--tz', 'Asia/Tokyo');
ok(/^Conversation on beta, session beta-chat-1/.test(shown) && /You \(2026-09-28 19:15\):\nMake the beta page blue/.test(shown),
   'aerie transcripts show ID prints one, stamped in the zone asked for');
ok(/^your conversations on alpha, every agent's/.test(cli('transcripts', 'list')), 'and with no -p it is the session\'s own space');
// A memory saved by a session is the account's on that repository, the one
// the Memory view reads and every agent's briefing carries.
const added = cli('memory', 'add', 'alpha-deploys', '--type', 'project', '--about', 'alpha deploys from its main branch', 'Deploys come from main; a tag starts one.');
const mem = await page.evaluate(async () => ((await (await fetch('/api/memory?project=alpha')).json()).memories || [])
  .map(m => ({ name: m.name, hook: m.hook, type: m.type })));
ok(/^saved alpha-deploys\.md on alpha/.test(added) && mem.some(m => m.name === 'alpha-deploys' && m.hook === 'alpha deploys from its main branch' && m.type === 'project'),
   `aerie memory add saves one on the repository with its index line, and the Memory view has it (${added.trim()} ${JSON.stringify(mem)})`);
ok(/alpha-deploys  \[project\]  alpha deploys from its main branch/.test(cli('memory')) && /Deploys come from main/.test(cli('memory', 'show', 'alpha-deploys')),
   'aerie memory lists the index and aerie memory show prints one whole');
ok(/^your memories on beta|^no memories of yours on beta/.test(cli('-p', 'beta', 'memory')), 'bb -p NAME memory answers for another repository');
ok(/^forgot alpha-deploys\.md on alpha/.test(cli('memory', 'forget', 'alpha-deploys'))
   && !(await page.evaluate(async () => ((await (await fetch('/api/memory?project=alpha')).json()).memories || []).some(m => m.name === 'alpha-deploys'))),
   'aerie memory remove takes it out, the Memory view with it');
await page.evaluate(async () => { await fetch('/api/prefs', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ project: 'alpha', reads: [] }) }); });
await page.close();
await done(browser);
