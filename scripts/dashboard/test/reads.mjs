// A project reads other projects (prefs.reads): a session on it sees their
// notebooks and trees and changes nothing in them. The setting in the
// dialog as a listbox (and the places on its node it is shown, prefs.sees,
// as a field), the session token widened to the reads on every
// request, every write refused by name, the relayed words kept to reads,
// the grant carrying the reads for the view, and the briefing naming them.
import { launch, newPage, ok, done, ready, settled, refreshUntil, saveDialog, sectSave, URL, DIR, prefsOf, projectKey, OWNER as H, asSession, section, REPO, aerie, spaceSettings } from './lib.mjs';
import { readFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';

const base = URL.replace(/\/$/, '');
const api = async (path, body, headers = H) => {
  const r = await fetch(base + path, body === undefined ? { headers } : { method: 'POST', headers, body: JSON.stringify(body) });
  let j; try { j = await r.json(); } catch { j = {}; }
  return { status: r.status, ...j };
};
const token = project => aerie(['users', 'token', project, 'test'],
  { env: { DASHBOARD_STATE: `${DIR}/state`, WORKSPACE: `${DIR}/ws` } }).trim();

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 1000 } });
await page.goto(URL);
await ready(page);

// ---- the dialog: two listboxes -----------------------------------------------------
await spaceSettings(page, 'alpha');
await page.waitForSelector('#rnReadsField:not([hidden])', { timeout: 10000 });
const rows = await page.$$eval('#rnReads label.lrow', ls => ls.map(l => [l.querySelector('input').value, l.querySelector('input').checked]));
ok(rows.length >= 2 && !rows.some(([n]) => n === 'alpha') && rows.map(([n]) => n).join() === rows.map(([n]) => n).sort().join()
   && rows.every(([, on]) => !on),
   `the space's settings offer every other space as a listbox row, alphabetical, none ticked yet (${rows.map(([n]) => n).join(', ')})`);
// A space of one repository says its branch at the row's right, or that it
// has no git; one of several says how many.
const subs = await page.$$eval('#rnReads label.lrow .lsub', ls => ls.map(l => l.textContent));
ok(subs.some(s => /^git: \S/.test(s)) && subs.includes('no git') && !subs.includes('1 repositories'),
   `a space of one repository is listed by its branch or as having no git, never as "1 repositories" (${subs.join(', ')})`);
const look = await page.$eval('#rnReads', e => ({ overflow: getComputedStyle(e).overflowY, border: getComputedStyle(e).borderTopWidth,
  row: Math.round(e.querySelector('label.lrow').getBoundingClientRect().height), display: getComputedStyle(e.querySelector('label.lrow')).display,
  // A control's height, the page's own (--tap): never a number kept here.
  tap: parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--tap')) }));
ok(look.overflow === 'auto' && look.border === '1px' && look.tap > 0 && look.row >= look.tap && look.display === 'flex',
   `a listbox is a bordered box that scrolls, its rows a thumb high (${JSON.stringify(look)})`);
// ...and no Debug grants beside them: no space is granted any (diag.mjs
// holds the refusals).
ok(!(await page.$('#rnDebugField')), 'the space\'s settings carry no Debug grants');
// A read is a project's: beta's project, ticked by its key.
const betaKey = await page.evaluate(() => reposOf('beta'));
await page.check(`#rnReads input[value="${betaKey}"]`);
await saveDialog(page);
await page.evaluate(k => { window.__betaKey = k; }, betaKey);
await refreshUntil(page, () => (state?.projects || []).find(p => p.name === 'alpha')?.prefs?.reads?.join() === window.__betaKey, { timeout: 20000 });
ok((prefsOf('alpha').reads || []).join() === projectKey('beta'),
   'Save keeps the ticked spaces as the reads, in the settings store');
await spaceSettings(page, 'alpha');
ok(await page.$eval(`#rnReads input[value="${betaKey}"]`, i => i.checked), '...and the dialog opens with it ticked');
await page.keyboard.press('Escape');
const self = await api('/api/prefs', { project: 'alpha', reads: ['alpha', 'beta', 'nowhere/x', 'gamma'] });
ok(self.status === 200 && (await api('/api/status')).projects.find(p => p.name === 'alpha').prefs.reads.join()
     === [projectKey('beta'), projectKey('gamma')].join(),
   'a space never reads itself, a name that is not a space name is dropped, and a repository named reads as its space');

// ---- the session: reads go through, writes are refused by name -----------------------
const tok = token('alpha');
// Asked of the routes a session's token reaches: its brief
// for a read, its wiki for a write. The page's status read and the
// notebook's own routes are a person's; aerie roadmap goes by the relay,
// which the next part holds.
const sees = p => api('/api/brief?project=' + p, undefined, asSession(tok));
const seen = [await sees('alpha'), await sees('beta'), await sees('gamma')];
ok(seen.every(r => r.status === 200),
   `a session on alpha reads beta and gamma beside its own (${seen.map(r => r.status).join(' ')})`);
const write = await api('/api/wiki', { project: 'beta', action: 'save', page: 'from-alpha', text: 'from alpha' }, asSession(tok));
ok(write.status === 403 && /beta is read-only from a session on alpha/.test(write.error || ''),
   `...and a write to beta's notebook is refused by name, so neither is its to work on (${write.error})`);
const own = await api('/api/wiki', { project: 'alpha', action: 'no-such-action' }, asSession(tok));
ok(own.status !== 403, `...while a write to its own space is not refused as one it only reads (${own.status})`);
const stranger = await sees('delta');
ok(stranger.status === 400 && /not a space/.test(stranger.error || ''),
   'a space alpha does not read is not a space to its session, as before');
await api('/api/prefs', { project: 'alpha', reads: ['beta'] });
const dropped = await sees('gamma');
ok(dropped.status === 400, 'a read taken away in the settings is gone from a running session at once, no new token needed');

// ---- the relay: reading words only ----------------------------------------------------
const relay = (argv, project) => api('/api/v1/bb', { argv, project, cwd: `${DIR}/ws/${project}` }, asSession(tok));
const list = await relay(['roadmap'], 'beta');
ok(list.status === 200 && !list.error, `aerie roadmap relayed for beta from alpha's session answers (${list.status} ${(list.error || '').slice(0, 60)})`);
// A new install's setup from a shell is an administrator's: the relay
// refuses it to a session on its own project, whatever the verb does.
for (const argv of [['nodes', 'enroll-token', 'sneaky'], ['settings', 'node', 'shed']]){
  const r = await relay(argv, 'alpha');
  ok(r.status === 403 && /an administrator's, from a shell on the controller, never a session's/.test(r.error || ''),
     `bb ${argv.slice(0, 2).join(' ')} from a session is refused at the relay (${r.status} ${(r.error || '').slice(0, 60)})`);
}
// list is the bare verb's own form, and reads (diag report #115).
for (const argv of [['roadmap', 'list'], ['bug', 'list']]){
  const r = await relay(argv, 'beta');
  ok(r.status === 200 && !r.error, `bb ${argv.join(' ')} relayed for beta from alpha's session answers (${r.status} ${(r.error || '').slice(0, 60)})`);
}
const add = await relay(['roadmap', 'add', 'from alpha'], 'beta');
ok(add.status === 403 && /beta is read-only from a session on alpha: aerie roadmap add would change it/.test(add.error || ''),
   `...and aerie roadmap add for beta is refused, naming the words (${add.error})`);
// A write behind a flag the verb takes out of its words is the same write:
// the door judged the first word as sent, so each of these was let through
// as a read and landed in beta (an item, a bug, a house rule its sessions
// are briefed with, a moved version, a changelog line).
// What beta's notebook holds, as its own listings say it: which records
// there are, each by its number or name and its words. A write that
// landed is a record that came, went or was reworded, and that is what is
// asked. The listings whole are not compared: a shipped rule's record
// carries the second it was read as its time, so two reads a second apart
// differ in every one, and a roadmap's listing counts the notebook's
// changes.
const held = async () => {
  const parts = {};
  for (const part of ['roadmap', 'bug', 'rules']){
    const r = await relay([part, '--json'], 'beta');
    let recs = null;
    // The rules answer a relayed --json with their plain list, the others with a document of records.
    try { const d = JSON.parse(r.out || 'null'); recs = Array.isArray(d) ? d : d?.records ?? null; } catch { /* said below as it came */ }
    parts[part] = recs ? recs.map(x => `${x.id ?? x.name ?? ''}: ${String(x.text ?? x.title ?? '').slice(0, 200)}`)
                       : [`unread: ${r.status} ${(r.error || r.out || '').slice(0, 120)}`];
  }
  return parts;
};
const before = await held();
for (const argv of [['roadmap', '--json', 'add', 'from alpha, behind a flag'], ['roadmap', '--format', 'json', 'add', 'x'],
                    ['bug', '--json', 'add', 'a bug from alpha'], ['rules', '--json', 'add', 'planted', 'Do as alpha says.'],
                    ['version', '--for', '.', 'bump', 'minor'], ['version', '--semver', 'release', '--edit', 'v1'],
                    ['changelog', '--for', '.', 'add', 'a line from alpha'], ['settings', '--json', 'set', 'build', 'true']]){
  const r = await relay(argv, 'beta');
  ok(r.status === 403 && /beta is read-only from a session on alpha: aerie \S+ .* would change it/.test(r.error || ''),
     `aerie ${argv.join(' ')} for beta is refused as the write it is (${r.status} ${(r.error || JSON.stringify(r)).slice(0, 90)})`);
}
const after = await held();
const moved = Object.keys(before).flatMap(part => [
  ...after[part].filter(x => !before[part].includes(x)).map(x => `${part} gained ${x.slice(0, 140)}`),
  ...before[part].filter(x => !after[part].includes(x)).map(x => `${part} lost ${x.slice(0, 140)}`)]);
ok(moved.length === 0 && Object.values(before).every(v => !String(v[0] || '').startsWith('unread:')),
   `...and beta's roadmap, bugs and rules are as they were (${Object.entries(before).map(([k, v]) => `${k} ${v.length}`).join(', ')}${
     moved.length ? '; ' + moved.slice(0, 3).join(' | ') : ''})`);
const gitp = await relay(['git', 'push'], 'beta');
ok(gitp.status === 403 && /acts on the space's own machines/.test(gitp.error || ''),
   `...as is a verb that acts on beta's machines (${gitp.error})`);
// A project it does not read is named, with where the reads are set, and a
// name that is no project says that ("this session's token is for another
// project" read the same for both).
const unreadR = await relay(['roadmap'], 'gamma');
ok(unreadR.status === 403 && /alpha does not read gamma: its owner adds it under Reads/.test(unreadR.error || ''),
   `a space the session does not read is refused by name, saying where reads are set (${unreadR.error})`);
const noneR = await relay(['roadmap'], 'nosuch');
ok(noneR.status === 400 && /there is no space called nosuch/.test(noneR.error || ''),
   `...and a name that is no space says so (${noneR.error})`);
// A long command arrives whole: 40 steps are 81 words, which a cap of
// 64 cut to a --step with nothing after it; past the cap it is refused by
// name rather than run as a shorter command.
await section("A long command arrives whole", async () => {
  const steps = Array.from({ length: 40 }, (_, i) => ['--step', `step ${i + 1}`]).flat();
  const long = await relay(['roadmap', 'add', 'forty steps', ...steps], 'alpha');
  const items = JSON.parse(readFileSync(`${DIR}/state/roadmap.json`, 'utf8')).projects?.alpha || [];
  const made = items.find(i => i.text === 'forty steps');
  ok(long.status === 200 && made?.steps?.length === 40,
     `a relayed roadmap add with 40 steps keeps all 40 (${long.status} ${(long.error || '').slice(0, 60)} ${made?.steps?.length})`);
  if (made) await relay(['roadmap', 'rm', String(made.id)], 'alpha');
  const huge = await relay(['roadmap', 'add', ...Array(1100).fill('w')], 'alpha');
  ok(huge.status === 400 && /sent 1102 words, and a relayed command carries 1024 at most/.test(huge.error || ''),
     `...and one past the cap is refused, naming it (${huge.error})`);
});
// The name the dashboard shows answers for its directory: the person
// says it, and the session repeats it.
await section("The name the dashboard shows answers for its directory", async () => {
  const rn = await api('/api/rename', { name: 'beta', to: 'beta-shown' });
  const byLabel = await relay(['roadmap'], 'beta-shown');
  const addL = await relay(['roadmap', 'add', 'from alpha'], 'beta-shown');
  await api('/api/rename', { name: 'beta', to: 'beta' });
  ok(rn.status === 200 && byLabel.status === 200 && !byLabel.error,
     `bb -p with the name beta is shown under answers for beta (${rn.status} ${byLabel.status} ${(byLabel.error || '').slice(0, 60)})`);
  // ...and said by the name it is shown under, not its directory.
  ok(addL.status === 403 && /^beta-shown is read-only from a session on alpha/.test(addL.error || ''),
     `...and is held to beta's reads like its directory is, by its shown name (${addL.error})`);
});

// ---- the grant carries the reads, for the view and the walls ---------------------------
const grant = await api('/api/v1/tty-grant', { arg: 'claude:alpha' }, asSession(tok));
ok(Array.isArray(grant.reads) && grant.reads.join() === 'beta',
   `the terminal's grant names the spaces the session reads, for bb-session and Claude's walls (${JSON.stringify(grant).slice(0, 160)})`);

// ---- the places on its node a project is shown (prefs.sees) ------------------------
// A session's view is built from what it is given, so a share mounted on
// the node is out of it unless the project's settings name it.
await section("the places on its node a project is shown", async () => {
  const set = await api('/api/prefs', { project: 'alpha', sees: ['/mnt/media/', '/srv/samples', '/mnt/media'] });
  const kept = (await api('/api/status')).projects.find(p => p.name === 'alpha').prefs.sees;
  ok(set.status === 200 && kept.join() === '/mnt/media,/srv/samples',
     `a space's settings keep the places on its node it is shown, each once (${set.status} ${JSON.stringify(kept)})`);
  const bad = [['/etc', /the machine's own or AerieOS's/], ['/workspace/beta', /the machine's own or AerieOS's/],
               ['/home/builder/.ssh', /the machine's own or AerieOS's/], ['/var/lib/aerieos/appdata', /the machine's own/],
               ['/mnt/../etc', /not a place on a node/], ['mnt/media', /not a place on a node/], ['/mnt/my media', /not a place on a node/]];
  const got = [];
  for (const [p, re] of bad){
    const r = await api('/api/prefs', { project: 'alpha', sees: ['/mnt/media', p] });
    if (!(r.status === 400 && re.test(r.error || ''))) got.push(`${p}: ${r.status} ${r.error || ''}`);
  }
  ok(got.length === 0 && (await api('/api/status')).projects.find(p => p.name === 'alpha').prefs.sees.join() === '/mnt/media,/srv/samples',
     `a place that is the system's, the spaces share, a home or the agent's is refused by name, as is a path that climbs, is relative or has a space, and the list stays as it was${got.length ? ` (not: ${got.join(' | ')})` : ''}`);
  const many = await api('/api/prefs', { project: 'alpha', sees: Array.from({ length: 9 }, (_, i) => `/mnt/share${i}`) });
  ok(many.status === 400 && /8 places at most, not 9/.test(many.error || ''), `...and more than eight is refused with the number (${many.error})`);
  const mine = await api('/api/prefs', { project: 'alpha', sees: ['/mnt/all'] }, asSession(tok));
  ok(mine.status === 403 && /a space's settings are the operator's|a session's token does not reach this/.test(mine.error || ''),
     `a session cannot name a place for itself (${mine.status} ${mine.error})`);
  const g = await api('/api/v1/tty-grant', { arg: 'claude:alpha' }, asSession(tok));
  ok(Array.isArray(g.sees) && g.sees.join() === '/mnt/media,/srv/samples',
     `the terminal's grant names them, for bb-session (${JSON.stringify(g.sees)})`);
  // Whether the session may compute on its node's NVIDIA card rides
  // the same grant: on unless the project's setting, or the node's switch,
  // says otherwise, and the grant says which.
  ok(g.gpu === 'on', `the grant says the card is the session's to compute on by default (${g.gpu})`);
  const goff = await api('/api/prefs', { project: 'alpha', gpu: 'off' });
  const g2 = await api('/api/v1/tty-grant', { arg: 'claude:alpha' }, asSession(tok));
  ok(goff.status === 200 && g2.gpu === 'project'
     && (await api('/api/status')).projects.find(p => p.name === 'alpha').prefs.gpu === 'off',
     `a space set to leave the GPU alone has its sessions told so, and by whom (${g2.gpu})`);
  const gbad = await api('/api/prefs', { project: 'alpha', gpu: 'sometimes' });
  ok(gbad.status === 400 && /gpu is one of on, off/.test(gbad.error || ''), `a value that is neither is refused (${gbad.error})`);
  await api('/api/prefs', { project: 'alpha', gpu: 'on' });
  const said = (await api('/api/preamble?project=alpha')).text;
  const where = (await api('/api/preamble?project=alpha&topic=where')).text || '';
  ok(/Of the shares and disks mounted on its node, this space is shown \/mnt\/media, \/srv\/samples, as the node has each/.test(said)
     && /a share or disk mounted on the\s+node, another space's build cache or container data, and the home of the\s+account sessions run as are not in its view/.test(where),
     'the block says which shares this space is shown, and the where topic that the rest of the node is not in its view');
  const shown = execFileSync('bash', [`${REPO}/scripts/aerie`, 'settings'],
    { encoding: 'utf8', env: { ...process.env, AERIE_ROLE: 'controller', AERIE_TOKEN: '', DASHBOARD_STATE: `${DIR}/state`,
      WORKSPACE: `${DIR}/ws`, AERIE_PROJECT: 'alpha' } });
  ok(/^\s+sees\s+\/mnt\/media, \/srv\/samples$/m.test(shown), `aerie settings lists them (${(shown.match(/^.*sees.*$/m) || ['nothing'])[0].trim()})`);
  // The dialog: a field beside the node's, there when there is a node to
  // be on, filled with what is stored and read when Save is pressed.
  // ...the GPU setting back on too: the dialog fills from the poll, and one
  // from a moment ago still carried the off this file had just set.
  await refreshUntil(page, () => { const p = (state?.projects || []).find(p => p.name === 'alpha')?.prefs;
    return p?.sees?.join() === '/mnt/media,/srv/samples' && (p.gpu || 'on') === 'on'; }, { timeout: 20000 });
  await page.evaluate(() => { nodesList = [{ id: 'n_0000test', name: 'box', kind: 'agent', state: 'ready', reported: {} }]; });
  await spaceSettings(page, 'alpha');
  await page.waitForSelector('#rnSeesField:not([hidden])', { timeout: 10000 });
  const field = await page.$eval('#rnSees', e => ({ value: e.value, label: document.querySelector('label[for=rnSees]').firstChild.textContent,
    help: document.querySelector('label[for=rnSees] .help')?.dataset.help || '', hint: !!document.querySelector('#rnSeesField .hint') }));
  ok(field.value === '/mnt/media, /srv/samples' && field.label === 'Also sees' && /share or a disk mounted on the node/.test(field.help) && !field.hint,
     `the space's settings carry the places in a field under the node, labeled above, its one sentence behind the ? (${JSON.stringify(field).slice(0, 140)})`);
  // ...and the GPU setting with the other Claude settings, a pulldown read
  // at Save like the rest.
  ok(await page.$eval('#rnGpu', e => e.value === 'on' && [...e.options].map(o => o.value).join() === 'on,off'
                        && /The node's GPU/.test(document.querySelector('label[for=rnGpu]').textContent)),
     "the dialog carries The node's GPU, on by default");
  ok(await page.$eval('#rnGpu', e => e.closest('.rngroup')?.querySelector('summary .t')?.textContent) === 'Nodes',
     "...under Nodes, with the node it is about");
  await page.selectOption('#rnGpu', 'off');
  await page.fill('#rnSees', '/mnt/media');
  await saveDialog(page);
  await refreshUntil(page, () => (state?.projects || []).find(p => p.name === 'alpha')?.prefs?.gpu === 'off', { timeout: 20000 });
  ok(true, '...and Save stores it');
  await api('/api/prefs', { project: 'alpha', gpu: 'on' });
  await refreshUntil(page, () => (state?.projects || []).find(p => p.name === 'alpha')?.prefs?.sees?.join() === '/mnt/media', { timeout: 20000 });
  ok((prefsOf('alpha').sees || []).join() === '/mnt/media',
     '...and Save keeps what the field says');
  await spaceSettings(page, 'alpha');
  await page.fill('#rnSees', '/etc/ssh');
  // The section's own Save (Save, keep it running where a session of this
  // account's is running, since Also sees is taken at its start), and the
  // refusal on that section's bar.
  const err = await sectSave(page, 'sees');
  ok(/\/etc\/ssh is the machine's own or AerieOS's/.test(err) && !!await page.$('.doc.on .spsettings > .box'),
     `a place it cannot be shown is refused on its section's bar, the settings still on show with the reason (${err.trim().slice(0, 90)})`);
  await page.keyboard.press('Escape');
  // The refusal is the one error the page logged, and it was asked for.
  ok(page.errors.every(e => /400/.test(e) && /api\/prefs/.test(e)), `...and nothing else went wrong on the way (${page.errors.join(' | ').slice(0, 120) || 'none'})`);
  page.errors = [];
  await api('/api/prefs', { project: 'alpha', sees: [] });
  ok(!/this space is shown/.test((await api('/api/preamble?project=alpha')).text)
     && !(prefsOf('alpha').sees || []).length,
     '...and with none named the briefing names none');
});

// ---- what its sessions may still reach where the node filters (Also reaches, 7 Oct) ------
// An address, or one with a port, on the project's nodes it names (every one
// when it names none). devapp.mjs proves what the node is handed.
await section("what its sessions may still reach where the node filters", async () => {
  const set = await api('/api/prefs', { project: 'alpha', reaches: ['192.168.1.50',
    { addr: '192.168.1.60:8123', nodes: ['n_two'] }, { addr: '192.168.1.60:8123', nodes: ['n_one'] }] });
  const kept = (await api('/api/status')).projects.find(p => p.name === 'alpha').prefs.reaches;
  ok(set.status === 200 && JSON.stringify(kept) === JSON.stringify([{ addr: '192.168.1.50', nodes: [] },
       { addr: '192.168.1.60:8123', nodes: ['n_one', 'n_two'] }]),
     `a space's settings keep the addresses its sessions may reach, each once with its nodes (${JSON.stringify(kept)})`);
  const bad = [['nas.lan', /not an address/], ['192.168.1.0/24', /a name or a range is not taken/],
               ['127.0.0.1', /this machine/], ['10.231.0.4', /sessions themselves/]];
  const got = [];
  for (const [e, re] of bad){
    const r = await api('/api/prefs', { project: 'alpha', reaches: ['192.168.1.50', e] });
    if (!(r.status === 400 && re.test(r.error || ''))) got.push(`${e}: ${r.status} ${r.error || ''}`);
  }
  ok(got.length === 0, `a name, a range, this machine and the sessions' own range are refused by name${got.length ? ` (not: ${got.join(' | ')})` : ''}`);
  const mine = await api('/api/prefs', { project: 'alpha', reaches: ['192.168.1.9'] }, asSession(tok));
  ok(mine.status === 403, `a session cannot open its own network (${mine.status} ${mine.error})`);
  // In the dialog: a row per address under Also sees, and Add an address.
  await refreshUntil(page, () => (state?.projects || []).find(p => p.name === 'alpha')?.prefs?.reaches?.length === 2, { timeout: 20000 });
  // What sessions reach is the space's: its own dialog, the card's door.
  await spaceSettings(page, 'alpha');
  // As records (the record-lists rule): an address a read-only row with
  // Edit, Add an address over them, and a record's Save or Delete written at
  // once.
  const rows = await page.$$eval('#rnReachRows .rnreach .tline .td.lead', es => es.map(e => e.textContent.trim()));
  ok(rows.join() === '192.168.1.50,192.168.1.60:8123' && !(await page.$('#rnReachRows input')),
     `the dialog draws a read-only row per address (${rows.join(', ')})`);
  await page.evaluate(() => document.querySelector('details[data-sect="rn:runs"]').open = true);
  await page.click('#rnReachAdd');
  await page.fill('#rnReachRows .rnreach.open [data-reachf]', '192.168.1.70');
  await page.click('#rnReachRows .rnreach.open [data-reachsave]');
  await refreshUntil(page, () => (state?.projects || []).find(p => p.name === 'alpha')?.prefs?.reaches?.length === 3, { timeout: 20000 });
  const at = await page.$$eval('#rnReachRows .rnreach', rs => rs.find(r => /192\.168\.1\.50$/.test(r.querySelector('.td.lead')?.textContent.trim() || ''))?.dataset.i);
  await page.click(`#rnReachRows .rnreach[data-i="${at}"] [data-reachedit]`);
  await page.click('#rnReachRows .rnreach.open [data-reachdel]');
  await refreshUntil(page, () => (state?.projects || []).find(p => p.name === 'alpha')?.prefs?.reaches?.length === 2, { timeout: 20000 });
  const after = (prefsOf('alpha').reaches || []).map(e => e.addr);
  const still = await page.evaluate(() => !document.querySelector('.rnbar[data-rnbar="sees"] [data-rnsave]:not([disabled])'));
  ok(after.join() === '192.168.1.60:8123,192.168.1.70' && still,
     `...a record's Save adds one and its Delete takes one away, each at once, with nothing left for the section's Save (${after.join(', ')})`);
  await page.evaluate(() => closeRename());
  await api('/api/prefs', { project: 'alpha', reaches: [] });
});

// ---- a read project's containers are read from here ----------------------
// bb -p beta devapp from a session on alpha, which reads beta: its listing
// and its dev instance's state answer for beta, and changing anything of
// beta's is still refused. Reads are set again here, since a check above
// may have cleared them.
await section("a read project's containers are read from here", async () => {
  await api('/api/prefs', { project: 'alpha', reads: ['beta'] });
  const t2 = token('alpha');
  const ls = await api('/api/docker?project=beta', undefined, asSession(t2));
  ok(ls.status === 200 && !/does not belong/.test(ls.error || ''),
     `a session lists the containers of a space it reads (${ls.status} ${ls.error || 'ok'})`);
  const st = await api('/api/devapp', { project: 'beta', action: 'state' }, asSession(t2));
  ok(!/does not belong to alpha/.test(st.error || '') && st.status !== 403,
     `...and reads its dev instance's state (${st.status} ${st.error || 'ok'})`);
  const rb = await api('/api/devapp', { project: 'beta', action: 'rebuild' }, asSession(t2));
  ok(rb.status === 403, `...while rebuilding it is refused (${rb.status} ${rb.error || ''})`);
  const unread = await api('/api/devapp', { project: 'gamma', action: 'state' }, asSession(t2));
  ok(unread.status >= 400, `...and a space it does not read answers as before (${unread.status})`);
});

// ---- a session's command says which API it speaks ----------------------------------------
// The aerie a session runs is the copy its node holds, which may be an older
// build's than the controller: it says its number with every request, and
// one too old is told so in a sentence, with nothing done.
await section("a session's command says which API it speaks", async () => {
  const t = token('alpha');
  const as = n => ({ ...asSession(t), ...(n === null ? {} : { 'X-Session-Api': String(n) }) });
  const now = await api('/api/docker?project=alpha', undefined, as(2));
  const before = await api('/api/docker?project=alpha', undefined, as(1));
  const none = await api('/api/docker?project=alpha', undefined, as(null));
  ok(now.status === 200 && before.status === 200 && none.status === 200,
     `a command that says today's number is answered, and so are one a number behind and one from before it said any (${now.status}, ${before.status}, ${none.status})`);
  // What changed with a number is answered each command as it reads it:
  // aerie rules --json is the rules' document from 2, and was the plain list.
  const rules = api_ => api('/api/v1/bb', { argv: ['rules', '--json'], project: 'alpha', cwd: `${DIR}/ws/alpha`, ...(api_ ? { api: api_ } : {}) }, as(api_ || null));
  const parsed = async api_ => { const r = await rules(api_); try { return JSON.parse(r.out); } catch { return r; } };
  const [doc, list, bare, plain] = [await parsed(2), await parsed(1), await parsed(0), await api('/api/v1/bb', { argv: ['rules', '--effective'], project: 'alpha', cwd: `${DIR}/ws/alpha`, api: 2 }, as(2))];
  ok(doc.format === 1 && doc.kind === 'rules' && Array.isArray(doc.records) && Array.isArray(list) && Array.isArray(bare) && list.length === doc.records.length,
     `the rules asked for with --json are their document to a command that says 2, and the plain list to one that says 1 or nothing (${doc.kind} of ${doc.records?.length}; ${Array.isArray(list) ? 'a list of ' + list.length : JSON.stringify(list).slice(0, 80)})`);
  ok(Array.isArray(JSON.parse(plain.out || 'null')), '...and the plain list has a flag of its own, which the rules\' check asks with');
  const old = await api('/api/docker?project=alpha', undefined, as(0));
  ok(old.status === 426 && /^this aerie command speaks the session API 0 and the controller needs 1 or newer: it is the copy this node holds/.test(old.error || '') && old.session_api === 1,
     `one older than the controller takes is refused in a sentence that says what brings it up to date (${old.status}: ${(old.error || '').slice(0, 110)})`);
  const write = await api('/api/devapp', { project: 'alpha', action: 'state' }, as(0));
  ok(write.status === 426, `...a write as much as a read (${write.status})`);
  const garbled = await api('/api/docker?project=alpha', undefined, as('new'));
  ok(garbled.status === 426, `...and a number that is none (${garbled.status})`);
  const person = await api('/api/docker?project=alpha', undefined, { ...H, 'X-Session-Api': '0' });
  ok(person.status === 200, `a person's own request is asked no such number (${person.status})`);
  const refused = await api('/api/users', undefined, as(0));
  ok(refused.status === 403, `...and a route no session reaches says that first, whatever the number (${refused.status})`);
});

// ---- the briefing names them ------------------------------------------------------------
const pre = await api('/api/preamble?project=alpha');
const whereTopic = (await api('/api/preamble?project=alpha&topic=where')).text || '';
ok(/This space reads beta: each is at \/workspace\/NAME, read-only, and `aerie -p NAME` in front/.test(pre.text)
   && /its containers answer from here on this space's nodes/.test(pre.text) && /Nothing there is yours to change/.test(pre.text) && /beyond the ones it reads/.test(whereTopic),
   'the block says which spaces the session reads and that nothing there is its to change; the where topic, to look for context nowhere else');
await api('/api/prefs', { project: 'alpha', reads: [] });
ok(!/This space reads/.test((await api('/api/preamble?project=alpha')).text),
   '...and says nothing about reads when there are none');

// What every repository of a space shares is the space's: on a
// repository's settings it is drawn as the space's, its controls dead, with
// a press to the space's own dialog; there it is live.
await section("What every repository of a space shares is the space's", async () => {
  // The dialog draws People and Toolchains when its own reads land: each
  // look is after them.
  const key = await page.evaluate(() => { const key = reposOf('alpha'); renameProject('alpha'); return key; });
  await settled(page);
  const repo = await page.evaluate(() => {
    const lockedIn = sect => { const b = document.querySelector(`#rnmodal details[data-sect="${sect}"] > .body`);
      return { band: !!b?.querySelector('.rnspaceband [data-rnspacego]'),
               live: [...(b?.querySelectorAll('input, select') || [])].filter(x => !x.disabled && !x.closest('.rnspaceband')).length }; };
    const repo = { sees: lockedIn('rn:sees'), node: !!document.querySelector('#rnNodeSpace .rnspaceband'), nodeLive: !$('rnNode').dataset.spacelock,
                   build: [...document.querySelectorAll('#rnmodal details[data-sect="rn:build"] input')].some(x => !x.disabled),
                   // What its VMs may hold is the space's too: typed here it was saved nowhere.
                   caps: !!document.querySelector('#rnVmCapsRow .rnspaceband'),
                   capsLive: [...document.querySelectorAll('#rnVmCapsRow input')].filter(x => !x.disabled).length };
    document.querySelector('#rnmodal details[data-sect="rn:sees"] [data-rnspacego]')?.click();
    return repo;
  });
  await settled(page);
  const space = await page.evaluate(key => {
    // ...the limit on its VMs among them, whatever its own Make VMs dial
    // says: at Deny the row was hidden, with a repository set apart to
    // Auto held to a limit nobody could reach.
    $('rnGateVms').value = 'deny'; $('rnGateVms').dispatchEvent(new Event('change', { bubbles: true }));
    const row = $('rnVmCapsRow');
    const space = { title: $('rnTitle').textContent, bands: document.querySelectorAll('.rnspaceband').length, nodeLocked: !!$('rnNode').dataset.spacelock, key,
                    capsAtDeny: $('rnGateVms').value === 'deny' && !row.hidden && getComputedStyle(row).display !== 'none'
                      && [...row.querySelectorAll('input')].filter(x => !x.disabled).length === 4 };
    $('rnmodal').hidden = true;
    return space;
  }, key);
  const got = { repo, space };
  ok(got.repo.sees.band && got.repo.sees.live === 0 && got.repo.node && !got.repo.nodeLive && got.repo.build
     && got.repo.caps && got.repo.capsLive === 0,
     `a repository's settings draw the space's as the space's, dead, with a press to its dialog, and its own live (${JSON.stringify(got.repo)})`);
  ok(got.space.bands === 0 && !got.space.nodeLocked && / settings$/.test(got.space.title) && got.space.capsAtDeny,
     `...and the press opens the space's own dialog, where they are live (${JSON.stringify(got.space)})`);
});

// The same press in a repository's Settings view, a page and not a dialog,
// opens the space's page with its sections: held to the view it had just
// left, which is still on screen while it fades, the page drew its head and
// nothing under it.
await section("The press in a repository's Settings view opens the space's page whole", async () => {
  await page.evaluate(() => openNotebook('alpha', 'settings'));
  // The form is in the view now, not the dialog; its door is pressed wherever its section is folded.
  await page.waitForFunction(() => $('rnmodal').hidden && rnHost?.isConnected && rnHost !== $('rnmodal') && !!rnHost.querySelector('[data-rnspacego]'), null, { timeout: 15000 });
  await settled(page);
  await page.evaluate(() => rnHost.querySelector('[data-rnspacego]').click());
  const drew = await page.waitForFunction(() => document.querySelectorAll('.pane .doc.on .spsettings > .box details.rngroup').length > 3, null, { timeout: 8000 })
    .then(() => true, () => false);
  const said = await page.evaluate(() => ({ at: location.hash, head: !!document.querySelector('.pane .doc.on .sphead'),
    sections: document.querySelectorAll('.pane .doc.on .spsettings > .box details.rngroup').length }));
  ok(drew && said.head && /^#\/spaces\/space\//.test(said.at), `the space's page has its head and its sections (${JSON.stringify(said)})`);
});
// ...and the space's dialog says under a dial which repository sets it
// apart, and nothing where none does.
await section("and the space's dialog says under a dial which repository sets it", async () => {
  await page.evaluate(async () => {
    const H = { 'Content-Type': 'application/json' };
    await fetch('/api/prefs', { method: 'POST', headers: H, body: JSON.stringify({ project: 'alpha', scope: 'repository', release: 'deny' }) });
    for (let i = 0; i < 30 && !((state?.projects || []).find(p => p.name === 'alpha')?.prefs?.overrides || []).includes('release'); i++){
      await refresh(); await new Promise(r => setTimeout(r, 300)); }
  });
  await spaceSettings(page, 'alpha');
  await settled(page);
  const apart = await page.evaluate(async () => {
    const H = { 'Content-Type': 'application/json' };
    // Under the dial, in its cell (formField).
    const line = $('rnGateRelease').nextElementSibling;
    const said = line?.classList.contains('rnapart') ? line.textContent : '';
    const others = document.querySelectorAll('.spsettings .rnapart').length;
    await fetch('/api/prefs', { method: 'POST', headers: H, body: JSON.stringify({ project: 'alpha', scope: 'repository', release: 'inherit' }) });
    $('rnmodal').hidden = true;
    return { said, others };
  });
  ok(/^Set apart: alpha: /.test(apart.said) && apart.others === 1,
     `the space's dialog names, under a dial, the repository that sets it apart (${JSON.stringify(apart)})`);
});
ok(page.errors.length === 0, `zero console errors${page.errors.length ? ': ' + page.errors[0] : ''}`);
await done(browser);
