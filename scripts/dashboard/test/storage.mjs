#!/usr/bin/env node
// The Storage tab: what every node's disks hold, by project. The
// harness's fixture node is enrolled by hand with a walk in its census; the
// tab lists it with its filesystems as meters, its stores, and its projects
// largest first; Measure now queues the agent's storage job.
import { URL, launch, newPage, ok, done, ready, until, api, section, holdPoll, freePoll } from './lib.mjs';

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 900 } });
await page.goto(URL);
await ready(page);

const base = URL.replace(/\/$/, '');

// A node with a walk in its census.
const minted = await api('/api/v1/nodes', { action: 'enroll', name: 'diskbox' });
const shipped = (await api('/api/v1/nodes')).agent || {};
const WALK = { at: Math.floor(Date.now() / 1000) - 600, took_s: 4,
  filesystems: [{ path: '/', source: '/dev/vda2', type: 'ext4', ro: false, total_mb: 128000, used_mb: 96000, free_mb: 32000, also: [] },
                { path: '/mnt/share', source: 'nas:/export', type: 'nfs', ro: false, total_mb: 50000000, used_mb: 38000000, free_mb: 12000000, also: [] }],
  stores: { cache: { path: '/var/lib/aerieos/cache', fs: '/', used_mb: 4200 }, artifacts: { path: '/var/lib/aerieos/artifacts', fs: '/', used_mb: 900 } },
  projects: { alpha: { workspace: 300, cache: 4000, builds: 2100 }, beta: { cache: 200, artifacts: 900 } },
  workspace: { path: '/workspace', fs: '/' }, homes: { path: '/home/bb', mb: 2500, fs: '/' },
  docker: { kinds: [{ kind: 'Images', count: 3, mb: 1500, reclaimable_mb: 400 }, { kind: 'Build Cache', count: 9, mb: 700, reclaimable_mb: 650 }],
            root: '/var/lib/docker', fs: '/' }, slow: [],
  // Each project's phones: one idle, one running.
  phones: [{ project: 'alpha', uid: '', name: 'aerieos-36', mb: 4096, running: false },
           { project: 'alpha', uid: '', name: 'aerieos-35', mb: 2048, running: true }] };
const en = await (await fetch(base + '/api/v1/agent/enroll', { method: 'POST',
  headers: { Authorization: 'Bearer ' + minted.token, 'Content-Type': 'application/json' },
  body: JSON.stringify({ census: { cpu: 4, mem_mb: 8192, system: 'linux', arch: 'x86_64', storage: WALK },
                         version: shipped.version, digest: shipped.digest, user: 'bb' }) })).json();
ok(en.ok, `a node enrolled with a walk of its disks in its census (${en.error || 'ok'})`);

ok(await page.evaluate(() => railGroups().some(g => g.key === 'machines' && g.tools.some(([k]) => k === 'storage')) && railAllows('storage')), 'the rail offers Storage under Machines');
await page.evaluate(() => openStorageTab());
await page.waitForSelector('.storagetab [data-stnode]', { timeout: 15000 });
const row = await page.evaluate(() => (storageList || []).find(n => n.name === 'diskbox'));
ok(row && row.measured && row.projects.map(p => p.name).join() === 'alpha,beta' && row.projects[0].total === 6400 && !row.other,
   `the tab lists the node with its spaces largest first, every one named for an administrator (${JSON.stringify(row?.projects)})`);
// One node at a time, picked in the bar like Toolchains.
await page.waitForFunction(() => [...document.querySelectorAll('.pane .bar select#ndPick option')].some(o => o.textContent === 'diskbox'), null, { timeout: 15000,
  // What the header had instead, what each list held, and which reads were
  // still out, when the picker never named the node.
  tell: () => ({ bar: document.querySelector('.pane .bar')?.textContent.replace(/\s+/g, ' ').trim().slice(0, 200),
    picks: [...document.querySelectorAll('.pane .bar select#ndPick option')].map(o => o.textContent),
    nodes: nodesList === null ? null : nodesList.map(n => `${n.name} ${n.state} ${n.live}`), said: nodesErr, stale: nodesStale,
    storage: (storageList || []).map(n => `${n.name} ${n.live}`),
    out: [...readings].filter(([, r]) => r.busy).map(([k, r]) => `${k} for ${Date.now() - r.at} ms`) }) });
ok(await page.$eval('.pane .bar label.pick select#ndPick', s => [...s.options].some(o => o.textContent === 'diskbox')),
   'the bar picks the node, as Toolchains does');
await page.selectOption('.pane .bar #ndPick', minted.id);
const sect = `.storagetab [data-stnode="${minted.id}"]`;
await page.waitForSelector(sect, { timeout: 10000 });
const drawn = await page.$eval(sect, s => ({ status: s.querySelector('.toolstate .pgline')?.textContent.trim() || '',
  // Each filesystem a card titled by its mount, its meter "used".
  meters: [...s.querySelectorAll('details[data-sect^="storage:fs:"] > summary .t')].map(l => l.textContent),
  used: [...s.querySelectorAll('.ndmeter .lbl')].every(l => l.textContent === 'used'),
  vals: [...s.querySelectorAll('.ndmeter .val')].map(v => v.textContent),
  stores: /cache store/.test(s.textContent) && /Docker/.test(s.textContent) && /reclaimable/.test(s.textContent),
  proj: [...s.querySelectorAll('.stproj:not(.sthead) .name')].map(n => n.textContent.trim()),
  // Measure now on the head's action row under its facts, as a node's
  // buttons are on the Nodes page, and no Refresh:
  // the walk lands with the census the page follows.
  measure: !!document.querySelector('.storagetab .pghead .actbar [data-stmeasure]') && !document.querySelector('.storagetab .docbarrow [data-stmeasure]') && !document.querySelector('#stReload'),
  // Each meter's block: what AerieOS holds on that disk, largest first.
  disks: [...s.querySelectorAll('.stdisk')].map(d => { const rows = []; let e = d.nextElementSibling;
    while (e && e.classList.contains('row')){ rows.push(e.querySelector('.name, .sub').textContent.trim().split(' ·')[0]); e = e.nextElementSibling; }
    return `${d.closest('details').querySelector('summary .t').textContent}: ${rows.join(', ')}`; }) }));
ok(/measured 10 min ago/.test(drawn.status) && drawn.meters.join() === '/,/mnt/share' && drawn.used && /93\.8 GB \/ 125 GB/.test(drawn.vals[0])
   && drawn.stores && drawn.proj.join('|') === 'alpha|beta' && drawn.measure,
   `...the node: each filesystem a meter, the stores and Docker's share, the spaces in rows, Measure now on the head's action row, when it was measured on its line (${JSON.stringify(drawn)})`);
ok(drawn.disks.join(' | ') === '/: cache store, the accounts\' homes, Docker, artifacts store, synced copies | /mnt/share: ',
   `...and under each meter what AerieOS holds on that disk, largest first, the share with nothing on it bare (${JSON.stringify(drawn.disks)})`);
// The meters are one stack: every track the same width, the values one column.
const stack = await page.$$eval(`${sect} .ndmeter .track`, ts => new Set(ts.map(t => Math.round(t.getBoundingClientRect().width))).size);
ok(stack === 1, 'every meter in the stack has the same track width');
await page.click(`.storagetab .pghead [data-stmeasure="${minted.id}"]`);
const job = await until(async () => ((await api('/api/v1/jobs?active=1')).jobs || [])
  .find(x => x.type === 'storage' && x.node === minted.id), 10000, 250);
ok(job && job.type === 'storage', `Measure now queues the agent's storage job on that node (${job?.id})`);
// ...and the button comes back once the press is answered: the bar's markup
// is the same after it, and a repaint that skipped it left Asking for good.
const back = await page.waitForFunction(id => {
  const b = document.querySelector(`.storagetab .pghead [data-stmeasure="${id}"]`);
  return b && !b.disabled && b.textContent.trim() === 'Measure now';
}, minted.id, { timeout: 15000 }).then(() => true, () => false);
ok(back, 'Measure now reads Measure now again once its press is answered, not Asking');
if (job) await api('/api/v1/jobs', { action: 'cancel', id: job.id });

// The page measures, and each thing is freed on the page that manages it:
// its phones are listed here with a link to the
// Emulator page, where each has its Remove, refused while one runs; no
// prune and no clear is pressed here.
await section("The page measures, and each thing is freed on the page that manages it", async () => {
  const seen = await page.evaluate(() => {
    const s = document.querySelector('.storagetab details[data-sect="storage:phones"]');
    return { rows: [...(s?.querySelectorAll('.stphone') || [])].map(r => r.textContent.replace(/\s+/g, ' ').trim()),
             buttons: document.querySelectorAll('.storagetab [data-stavd], .storagetab [data-stclear], .storagetab [data-stdprune]').length,
             link: /Emulator page/.test(s?.textContent || '') };
  });
  ok(seen.rows.length === 2 && /aerieos-36/.test(seen.rows[0]) && /running/.test(seen.rows[1]) && seen.buttons === 0 && seen.link,
     `Storage lists each phone, largest first, with no button of its own and the way to the Emulator page (${JSON.stringify(seen)})`);
  await page.evaluate(id => { emuNode = id; openEmulator(); }, minted.id);
  await page.waitForSelector('.emutab details[data-sect="emulator:phones"] .emphone', { timeout: 15000 });
  const em = await page.evaluate(() => {
    const s = document.querySelector('.emutab details[data-sect="emulator:phones"]');
    return { rows: s.querySelectorAll('.emphone').length, removes: s.querySelectorAll('[data-emuphone]').length };
  });
  ok(em.rows === 2 && em.removes === 1, `the Emulator page lists the node's phones, and only the one not running has a Remove (${JSON.stringify(em)})`);
  page.answers.push(0);
  await page.click('.emutab [data-emuphone="alpha"]');
  const avd = await until(async () => ((await api('/api/v1/jobs?active=1')).jobs || [])
    .find(x => x.type === 'avd-remove' && x.node === minted.id), 10000, 250);
  ok(avd && avd.spec?.name === 'aerieos-36' && avd.spec?.project === 'alpha',
     `Remove asks, then queues the phone's removal on that node (${JSON.stringify(avd?.spec || null)})`);
  if (avd) await api('/api/v1/jobs', { action: 'cancel', id: avd.id });
  const refused = await api('/api/emulator', { action: 'phone-remove', node: minted.id, project: 'alpha', uid: '', name: 'aerieos-35' });
  ok(/running/.test(refused.error || ''), `a running phone is refused by the server too (${refused.error})`);
});
// The Machines header is drawn from the node list on every page of the
// group. Storage reads a list of its own, so nothing on it asked for the
// nodes again: a node that changed while it was on show kept its old pill
// and its old line in the picker until the Nodes page was visited.
await section("The group's header follows the nodes on a page that only wears it", async () => {
  await page.evaluate(() => openStorageTab());
  await page.waitForSelector('.pane .bar #ndPick', { timeout: 15000 });
  await page.selectOption('.pane .bar #ndPick', minted.id);
  await page.waitForSelector('.pane .bar .ndstate', { timeout: 15000 });
  const pill = () => page.$eval('.pane .bar .ndstate', b => b.textContent.trim()).catch(() => 'no pill');
  const says = (re, want) => page.waitForFunction(([src, w]) => new RegExp(src).test(document.querySelector('.pane .bar .ndstate')?.textContent.trim() || '') === w,
    [re.source, want], { timeout: 15000 }).then(() => true, () => false);
  await api('/api/v1/nodes', { action: 'drain', id: minted.id });
  ok(await says(/^paused/, true), `a node paused while Storage is on show reads paused on the header's pill there (${await pill()})`);
  // ...and one that changed while no page that draws the list was on show
  // is read again by the header the next time one wears it.
  await page.evaluate(() => openUsersTab());
  await page.waitForFunction(() => tabOf(panes[0])?.kind === 'users', null, { timeout: 15000 });
  await api('/api/v1/nodes', { action: 'online', id: minted.id });
  const marked = await page.waitForFunction(() => nodesStale, null, { timeout: 15000 }).then(() => true, () => false);
  await page.evaluate(() => openStorageTab());
  ok(marked && await says(/^paused/, false), `...and one put back online behind another page reads so when Storage is opened again (${await pill()}, the list marked stale: ${marked})`);
});
// The Files page, a folder deleted under it: the listing's refusal came with
// the node's places and the page dropped them, leaving one red line and no
// way off it.
await section("A folder gone under the Files page leaves its places and the way back", async () => {
  const roots = [{ path: '/mnt/tank', label: 'tank', kind: 'pool' }];
  const head = { node: minted.id, name: 'diskbox', roots, serves: true, live: true };
  await page.route('**/api/node-files?*', r => {
    const q = new globalThis.URL(r.request().url()).searchParams, path = q.get('path') || '';
    const body = !q.get('root') ? head
      : path === 'old' ? { ...head, error: 'no such folder', gone: true }
      : path === 'shut' ? { ...head, error: 'diskbox did not answer' }
      : path === '.aerieos-trash' ? { ...head, entries: [], truncated: false }
      : { ...head, entries: [{ name: 'old', kind: 'dir', size: 0, mtime: 1700000000, mode: 'drwxr-xr-x', owner: 'root' }], truncated: false };
    return r.fulfill({ json: body });
  });
  try {
    await page.evaluate(() => openFilesTab());
    await page.waitForSelector('.filestab [data-fxopen="old"]', { timeout: 15000, tell: 'the Files page lists the stubbed place, its one folder a row' });
    const look = () => page.evaluate(() => ({
      places: [...document.querySelectorAll('.filestab .fxplaces [data-fxroot]')].map(b => b.dataset.fxroot),
      up: !!document.querySelector('.filestab .fxcrumbs [data-fxgo=""]'),
      said: document.querySelector('.filestab .fxmain .fxempty, .filestab .fxmain .notice')?.textContent.trim() || '',
      red: !!document.querySelector('.filestab .fxmain .notice.bad'),
      acts: document.querySelectorAll('.filestab .flbarend button, .filestab .flbarend input').length,
      lone: !!document.querySelector('.filestab .doclist > .field > .notice.bad'),
    }));
    await page.evaluate(() => flGo(flRoot, 'old'));
    await page.waitForFunction(() => fl?.error && !readBusy('files'), null, { timeout: 15000 });
    await page.waitForSelector('.filestab .fxmain .fxempty', { timeout: 15000 });
    const gone = await look();
    ok(gone.places.length === 1 && gone.up && /no longer there/.test(gone.said) && !gone.red && !gone.lone && gone.acts === 0,
       `a folder that is gone is said in its place, the places and the way up still there and nothing offered to do in it (${JSON.stringify(gone)})`);
    await page.click('.filestab .fxcrumbs [data-fxgo=""]');
    const back = await page.waitForSelector('.filestab [data-fxopen="old"]', { timeout: 15000 }).then(() => true, () => false);
    ok(back, '...and the crumb over it leads back to the place');
    // Trash where nothing was deleted yet: the controller answers an empty
    // one (fileexplorer.act), and the page says so.
    await page.click('.filestab .fxplaces .fxtrash');
    await page.waitForFunction(() => flInTrash() && !fl?.error && !readBusy('files'), null, { timeout: 15000 });
    const bin = await look();
    ok(/Nothing has been deleted from this place/.test(bin.said) && !bin.red && bin.places.length === 1,
       `Trash in a place nothing was deleted from says so (${JSON.stringify(bin)})`);
    await page.evaluate(() => flGo(flRoot, 'shut'));
    await page.waitForSelector('.filestab .fxmain .notice.bad', { timeout: 15000 });
    const shut = await look();
    ok(shut.places.length === 1 && shut.up && /did not answer/.test(shut.said) && shut.red,
       `a listing refused for another reason says it in red beside the same places (${JSON.stringify(shut)})`);
  } finally {
    await page.unroute('**/api/node-files?*');
  }
});
// A Delete on the Files page goes to the place it was asked in: the page
// may read again behind the question and stand at another place by the
// time it is answered, and the names ticked were ticked where they were.
await section("A Files delete goes to the place it was asked in", async () => {
  // The answer is given after the page has moved behind the question.
  page.answers.push(async () => { await page.evaluate(() => { flRoot = '/mnt/elsewhere'; flPath = ''; }); return 0; });
  const got = await page.evaluate(async () => {
    const keep = { post: postJSON, load: loadFiles, fl, node: flNode, root: flRoot, path: flPath, sel: [...flSel] };
    const posted = [];
    postJSON = async (url, body) => { if (url === '/api/node-files'){ posted.push(body); return { ok: true }; } return keep.post(url, body); };
    loadFiles = () => Promise.resolve();
    try{
      fl = { roots: [{ path: '/mnt/asked', label: 'asked' }, { path: '/mnt/elsewhere', label: 'elsewhere' }], entries: [] };
      flNode = 'n_asked'; flRoot = '/mnt/asked'; flPath = 'docs';
      flSel.clear(); flSel.add('a.txt'); flSel.add('b.txt');
      await flAct('delete', document.body);
      return { posted, now: [flRoot, flPath] };
    }finally{
      postJSON = keep.post; loadFiles = keep.load; fl = keep.fl; flNode = keep.node; flRoot = keep.root; flPath = keep.path;
      flSel.clear(); keep.sel.forEach(n => flSel.add(n));
    }
  });
  ok(got.now[0] === '/mnt/elsewhere' && got.posted.length === 2
     && got.posted.every(b => b.action === 'delete' && b.node === 'n_asked' && b.root === '/mnt/asked')
     && JSON.stringify(got.posted.map(b => b.path)) === '["docs/a.txt","docs/b.txt"]',
     `a Delete answered after the page moved to another place deletes what was ticked where it was ticked (${JSON.stringify(got)})`);
});
// The array's parity check: offered where the machine's
// agent has it, its progress on the running pill, its result a fact.
await section("The array's parity check", async () => {
  const got = await page.evaluate(async () => {
    // Laid over the record each time: the page's poll reads the list again.
    const ARR = { mount: '/mnt/array', mounted: true, policy: 'mfs', data: [{ slot: 1, id: 'ata-A', mounted: true, size_mb: 10, used_mb: 1 }], parity: [{ slot: 1, id: 'ata-P', mounted: true }],
                  running: 'verify', progress: '45%, 120 MB/s', verify: { at: Math.floor(Date.now() / 1000) - 3600, ok: true, found: 3, fixed: 2, unfixed: 1, corrected: true } };
    const lay = arr => { const n = (storageList || []).find(x => x.name === 'diskbox');
      Object.assign(n, { own: true, mergerfs: true, snapraid: true, live: true, may_measure: true, array: arr }); readMoved('storage'); drawPanes(); };
    const sectOf = async () => { for (let i = 0; i < 20; i++){ await new Promise(r => setTimeout(r, 100));
      const x = document.querySelector('.storagetab details[data-sect="storage:array"]'); if (x) return x; } return null; };
    openStorageTab();
    lay(ARR);
    let sect = await sectOf();
    if (!sect){ lay(ARR); sect = await sectOf(); }
    const out = { sects: [...document.querySelectorAll('.storagetab details[data-sect]')].map(x => x.dataset.sect),
                  text: sect?.textContent.replace(/\s+/g, ' ') || '', btn: !!sect?.querySelector('[data-starray="verify"]'),
                  bar: sect?.querySelector('progress.pbar')?.value,
                  sched: [...(sect?.querySelectorAll('#stArraySched option') || [])].map(o => o.value) };
    // Pressing it asks first: Check, or Check and correct. The one asked
    // now is the last on the page: the Delete of the part before this one is
    // still leaving it on a loaded machine, and was read in its place.
    const asked = () => [...document.querySelectorAll('.modal.askdlg:not([hidden])')];
    for (let i = 0; i < 100 && asked().length; i++) await new Promise(r => setTimeout(r, 50));
    // ...and the page's poll may have read the list again in that wait, the
    // section drawn without the array: laid over once more until the button
    // is there to press (pressed on the one found before, it was null under
    // a whole run's load and the part stopped).
    let verify = null;
    for (let i = 0; i < 30 && !(verify = document.querySelector('.storagetab details[data-sect="storage:array"] [data-starray="verify"]')); i++){
      lay(ARR); await new Promise(r => setTimeout(r, 100)); }
    verify?.click();
    // The question is on the page as the press returns: read there, before
    // the harness's own answer to it (lib.mjs, the first choice) is pressed.
    let dlg = asked().pop();
    for (let i = 0; i < 20 && !dlg; i++){ await new Promise(r => setTimeout(r, 100)); dlg = asked().pop(); }
    out.asks = [...(dlg?.querySelectorAll('button') || [])].map(b => b.textContent.trim());
    dlg?.querySelector('button:last-child')?.click();
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    // The question put away, its leaving over.
    for (let i = 0; i < 100 && document.querySelector('.modal.askdlg:not([hidden])'); i++) await new Promise(r => setTimeout(r, 50));
    // A pool another machine made, found on the disks.
    // Laid over again until it draws: the page's poll reads the list again.
    for (let i = 0; i < 20 && !(out.found || []).length; i++){
      const m = (storageList || []).find(x => x.name === 'diskbox');
      Object.assign(m, { own: true, mergerfs: true, snapraid: true, live: true, may_measure: true, array: ARR, zfs: true });
      m.pools_importable = [{ name: 'tank', id: '1234', state: 'online', said: 'The pool can be imported using its name or numeric identifier.' }];
      readMoved('storage'); drawPanes(); await new Promise(r => setTimeout(r, 150));
      out.found = [...document.querySelectorAll('.storagetab [data-poolfound]')].map(r => r.dataset.poolfound + ':' + !!r.querySelector('[data-stpool="import"]'));
    }
    // What the tab held where none drew: the node it shows, the list it has,
    // what its read said, and what it says itself.
    if (!out.found.length) out.tell = { node: storageNode, list: (storageList || []).map(x => `${x.name}:${x.node}:${(x.pools_importable || []).length}`), err: storageErr,
      read: (({ rev, seq, busy }) => ({ rev, seq, busy: !!busy }))(readingOf('storage')), says: (document.querySelector('.storagetab')?.innerText || 'no tab').replace(/\s+/g, ' ').slice(0, 240) };
    return out;
  });
  ok(got.bar === 45, `a run that says how far it is wears a bar at that mark (${got.bar})`);
  ok(got.btn && /parity check running, 45%, 120 MB\/s/.test(got.text) && /Last parity check.*3 differed, 2 corrected, 1 could not be/.test(got.text) && got.sched.includes('verify'),
     `the array offers Check parity, says its progress and its last result, and schedules it (${got.text.slice(0, 220) || JSON.stringify(got)})`);
  ok(got.asks.includes('Check') && got.asks.includes('Check and correct'), `Check parity asks: Check, or Check and correct (${JSON.stringify(got.asks)})`);
  ok(JSON.stringify(got.found) === '["tank:true"]', `a pool another machine made is listed with Import (${JSON.stringify(got.found)}${got.tell ? '; the tab then: ' + JSON.stringify(got.tell) : ''})`);
});
// Destroy on a pool's row asks for the pool's name typed, as a rollback
// does: a yes with nothing typed destroys nothing, and the name typed sends
// it with that name as the server's guard.
await section("A pool's meter says what can be stored, not its raw size", async () => {
  // A raidz1 of three 15 GB disks: zpool list counts 44.5 GB, of which 28.7 GB can hold files.
  const got = await page.evaluate(async () => {
    const lay = () => { const n = (storageList || []).find(x => x.name === 'diskbox'); if (!n) return; Object.assign(n, { own: true, zfs: true, live: true,
      pools: [{ name: 'roomy', health: 'online', size_mb: 45568, alloc_mb: 1, free_mb: 45567, used_mb: 1, avail_mb: 29388, vdevs: [] }] }); readMoved('storage'); drawPanes(); };
    openStorageTab();
    let m = null;
    for (let i = 0; i < 30 && !m; i++){ lay(); await new Promise(r => setTimeout(r, 100)); m = document.querySelector('.storagetab .stpool[data-pool="roomy"] .ndmeters'); }
    return { text: m?.textContent.replace(/\s+/g, ' ') || '', room: sgb(29389), raw: sgb(45568) };
  });
  ok(got.text.includes(got.room) && !got.text.includes(got.raw),
     `a pool's meter counts what its datasets can hold, not zpool's raw size (${got.text}; ${got.room} not ${got.raw})`);
});

await section("A row's ⋯ opens its menu and keeps it open", async () => {
  // A snapshot's Roll back is under its row's ⋯: the page's click listener
  // shut a row's menu on the same press that opened it. The machine's
  // answer carries a snapshot, so every redraw draws its row.
  await page.route('**/api/storage', async r => {
    try {
      const res = await r.fetch(); const j = await res.json();
      (j.nodes || []).forEach(n => { if (n.name === 'diskbox') Object.assign(n, { own: true, zfs: true, live: true, may_measure: true,
        pools: [{ name: 'vault', health: 'online', size_mb: 100, alloc_mb: 10, free_mb: 90, vdevs: [] }],
        snapshots: { vault: { count: 1, used_mb: 0, kinds: {}, newest: [{ name: 'manual-1', at: 1797640000 }] } } }); });
      return await r.fulfill({ json: j });
    } catch { /* a read still on its way when the route is taken off is let go */ }
  });
  await page.evaluate(() => { openStorageTab(); loadStorage?.(); });
  const sel = '.storagetab .stsnap[data-snap="manual-1"] .more > button';
  await page.waitForSelector(sel, { state: 'attached', timeout: 15000 });
  await page.evaluate(s => { const d = document.querySelector(s)?.closest('details'); if (d && !d.open) d.querySelector(':scope > summary').click(); }, sel);
  await page.click(sel);
  await page.waitForTimeout(300);
  const got = await page.evaluate(s => { const m = document.querySelector(s)?.nextElementSibling;
    const rb = m?.querySelector('[data-stsnap="rollback"]');
    return { open: m ? !m.hidden : false, rollback: !!rb && rb.getClientRects().length > 0 }; }, sel);
  await page.unroute('**/api/storage');
  ok(got.open && got.rollback, `a row's ⋯ opens its menu, Roll back in it, and the press does not shut it again (${JSON.stringify(got)})`);
  await page.keyboard.press('Escape');
});

await section("A saved snapshot schedule is read back at once", async () => {
  // The pill reads the machine's record, which the storage read carries:
  // after Save the page refreshed the status alone and went on saying
  // "daily: none" until it was opened again. The save is answered here, so
  // nothing is kept; what is measured is that the press reads storage again.
  let reads = 0;
  await page.route('**/api/storage', async r => {
    try {
      reads++;
      const res = await r.fetch(); const j = await res.json();
      (j.nodes || []).forEach(n => { if (n.name === 'diskbox') Object.assign(n, { own: true, zfs: true, live: true, may_measure: true,
        pools: [{ name: 'vault', health: 'online', size_mb: 100, alloc_mb: 10, free_mb: 90, vdevs: [] }] }); });
      return await r.fulfill({ json: j });
    } catch { /* a read still on its way when the route is taken off is let go */ }
  });
  await page.route('**/api/schedules', r => r.request().method() === 'POST'
    ? r.fulfill({ json: { ok: true, schedule: { id: 's_x', words: 'daily at 4:00' } } }) : r.fallback());
  await page.evaluate(() => { openStorageTab(); loadStorage(); });
  const D = '.storagetab ';
  await page.waitForSelector(D + '#stSnapPool', { state: 'attached', timeout: 15000 });
  await page.evaluate(() => { const d = document.querySelector('.storagetab #stSnapPool').closest('details'); if (d && !d.open) d.querySelector(':scope > summary').click(); });
  await page.selectOption(D + '#stSnapPool', 'vault');
  await page.fill(D + '#stSnapKeep', '7');
  await page.waitForTimeout(500);
  const before = reads;
  await page.click(D + '[data-stsnap="schedule"]');
  const again = await until(() => reads > before, 4000);
  await page.unroute('**/api/schedules');
  await page.unroute('**/api/storage');
  ok(!!again, `saving a snapshot schedule reads the machine's record again, so its pill shows it at once (${reads - before} read after the press)`);
});

await section("Destroy on a pool asks for its name typed", async () => {
  const asked = page.dialogs.length;
  page.answers.push(0, { index: 0, text: 'vault' });
  const got = await page.evaluate(async () => {
    const keepPost = postJSON, posted = [];
    postJSON = async (url, body) => { if (body?.action === 'storage-pool'){ posted.push(body); return { ok: true }; } return keepPost(url, body); };
    // Laid over the record each time, found each time: the page's poll reads
    // the list again, and its rows are new ones.
    const lay = () => { const n = (storageList || []).find(x => x.name === 'diskbox'); if (!n) return; Object.assign(n, { own: true, zfs: true, live: true, may_measure: true,
      pools: [{ name: 'vault', health: 'online', size_mb: 100, alloc_mb: 10, free_mb: 90, vdevs: [] }] }); readMoved('storage'); drawPanes(); };
    const press = async () => {
      let b = null;
      for (let i = 0; i < 30 && !b; i++){ lay(); await new Promise(r => setTimeout(r, 100)); b = document.querySelector('.storagetab .stpool[data-pool="vault"] [data-stpool="destroy"]'); }
      if (!b) return false;
      await b.onclick();
      return true;
    };
    const out = {};
    try{
      openStorageTab();
      out.found = await press();
      out.untyped = posted.length;
      await press();
      out.typed = posted.map(b => `${b.pool} ${b.name} ${b.confirm}`);
    }finally{ postJSON = keepPost; }
    return out;
  });
  const said = page.dialogs.slice(asked).filter(d => /Type the pool's name to destroy it/.test(d));
  ok(got.found && got.untyped === 0 && said.length === 2,
     `Destroy on a pool asks for the pool's name typed, and a yes with nothing typed destroys nothing (${JSON.stringify(got)}; ${said.length} asked)`);
  ok(JSON.stringify(got.typed) === '["destroy vault vault"]',
     `...and its name typed sends the destroy with that name (${JSON.stringify(got.typed)})`);
});
// Each share's places on an array taken over: where its new files
// land and the mover's from and to, said on its row, filled by its Edit,
// and sent beside the share on Save.
await section("Each share's places on an array taken over", async () => {
  const got = await page.evaluate(async () => {
    const keepOwn = ownMachine, keepPost = postJSON, posted = [];
    ownMachine = () => ({ id: 'x', reported: { adopted: { mounts: [{ where: '/mnt/disk1' }, { where: '/mnt/cache' }, { where: '/mnt/fast' }] } } });
    // Only the presses under test: the page posts its own things too (its layout).
    postJSON = async (url, body) => { if (/^storage-/.test(body?.action || "")) posted.push(body); else return keepPost(url, body); return { ok: true }; };
    // Found each time it is laid: a storage read that lands meanwhile makes the list anew.
    const lay = () => { const n = (storageList || []).find(x => x.name === 'diskbox'); if (!n) return; Object.assign(n, { own: true, smb: true, nfs: false, live: true, may_measure: true, mergerfs: true, snapraid: true,
      array: { mount: '/mnt/user', mounted: true, adopted: true, policy: 'adopted', data: [{ slot: 1, id: 'ata-A', mounted: true }], parity: [{ slot: 1, id: 'ata-P', mounted: true }],
               moves: [{ share: 'TV Shows', land: 'cache', from: 'cache', to: 'array' }, { share: 'isos', land: 'array', from: '', to: '' }] },
      shares: [{ name: 'TV Shows', path: '/mnt/user/TV Shows', smb: { on: true, guest: true }, nfs: { on: false } }] }); readMoved('storage'); drawPanes(); };
    const out = {};
    try {
      let row = null;
      for (let i = 0; i < 30 && !row; i++){ lay(); await new Promise(r => setTimeout(r, 100)); row = document.querySelector('.storagetab [data-share="TV Shows"]'); }
      out.line = row?.textContent.replace(/\s+/g, ' ') || '';
      out.hint = document.querySelector('.storagetab details[data-sect="storage:array"]')?.textContent.replace(/\s+/g, ' ') || '';
      out.lands = [...document.querySelectorAll('#stShareLand option')].map(o => o.value);
      out.movers = [...document.querySelectorAll('#stShareMover option')].map(o => o.value);
      row.querySelector('[data-stshareedit="TV Shows"]').click();
      out.filled = [$('stShareLand').value, $('stShareMover').value];
      $('stShareLand').value = 'fast'; $('stShareMover').value = 'fast>array';
      document.querySelector('.storagetab [data-stshare="set"]').click();
      for (let i = 0; i < 30 && posted.length < 2; i++) await new Promise(r => setTimeout(r, 100));
      out.posted = posted.map(b => b.action === 'storage-array' ? b : { action: b.action, share: b.share, path: b.path });
    } finally { ownMachine = keepOwn; postJSON = keepPost; }
    return out;
  });
  ok(/New files land on cache; the mover takes them from cache to the array/.test(got.line) && /the mover takes 1 share's files where each share's Edit says/.test(got.hint),
     `a share's row says where its new files land and what the mover does, and the array counts the shares it moves (${got.line.slice(0, 200)})`);
  ok(JSON.stringify(got.lands) === '["cache","fast","array"]' && got.movers.includes('') && got.movers.includes('cache>array') && got.movers.includes('array>fast') && !got.movers.includes('cache>cache'),
     `its Edit offers the pools in front of the disks and the array, and the mover from any of them to another (${JSON.stringify([got.lands, got.movers])})`);
  if (process.env.AERIE_SHOTS){
    // The share's row and its Edit's places, at a desk and on a phone.
    const vp = page.viewportSize();
    for (const [w, name] of [[1440, 'desk'], [393, 'phone']]){
      await page.setViewportSize({ width: w, height: 2400 });
      await page.waitForFunction(w => innerWidth === w, w, { timeout: 10000 });
      await page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))));
      await page.evaluate(async () => {
        window.__own = window.__own || ownMachine;
        ownMachine = () => ({ id: 'x', reported: { adopted: { mounts: [{ where: '/mnt/disk1' }, { where: '/mnt/cache' }, { where: '/mnt/fast' }] } } });
        const n = (storageList || []).find(x => x.name === 'diskbox');
        Object.assign(n, { own: true, smb: true, nfs: false, live: true, may_measure: true, mergerfs: true, snapraid: true,
          array: { mount: '/mnt/user', mounted: true, adopted: true, policy: 'adopted', data: [{ slot: 1, id: 'ata-A', mounted: true }], parity: [{ slot: 1, id: 'ata-P', mounted: true }],
                   moves: [{ share: 'TV Shows', land: 'cache', from: 'cache', to: 'array' }] },
          shares: [{ name: 'TV Shows', path: '/mnt/user/TV Shows', smb: { on: true, guest: true }, nfs: { on: false } }] });
        readMoved('storage'); drawPanes();
        for (let i = 0; i < 100 && !document.querySelector('.storagetab [data-stshareedit="TV Shows"]'); i++) await new Promise(r => setTimeout(r, 50));
        const d = document.querySelector('.storagetab details[data-sect="storage:shares"]'); if (d) d.open = true;
        document.querySelector('.storagetab [data-stshareedit="TV Shows"]')?.click();
      });
      // The section open and at rest, its Edit's form filled.
      await page.waitForFunction(() => { const d = document.querySelector('.storagetab details[data-sect="storage:shares"]');
        return d && d.open && d.getBoundingClientRect().height > 0 && !d.getAnimations({ subtree: true })
          .some(a => a.playState === 'running' && Number.isFinite(a.effect?.getComputedTiming().endTime)); }, null, { timeout: 10000 }).catch(() => {});
      await page.locator('.storagetab details[data-sect="storage:shares"]').screenshot({ path: `${process.env.AERIE_SHOTS}/share-moves-${name}.png` });
    }
    await page.evaluate(() => { ownMachine = window.__own; });
    await page.setViewportSize(vp);
  }
  ok(JSON.stringify(got.filled) === '["cache","cache>array"]', `Edit fills them with the share's own (${JSON.stringify(got.filled)})`);
  ok(got.posted?.length === 2 && got.posted[0].action === 'storage-share' && got.posted[0].path === '/mnt/user/TV Shows'
     && JSON.stringify(got.posted[1]) === JSON.stringify({ action: 'storage-array', id: got.posted[1].id, array: 'moves', moves: [{ share: 'TV Shows', land: 'fast', from: 'fast', to: 'array' }] }),
     `Save sends the share, then its places (${JSON.stringify(got.posted)})`);
});
// The old system's disks: Check is a job on the machine, and what it says
// lands in the section above the presses, where it was asked, rather than
// only on the Jobs page.
await section("Check on the old system's disks answers in its section", async () => {
  const got = await page.evaluate(async () => {
    const keepOwn = ownMachine, keepPost = postJSON, keepGet = getJSON, keepFb = state.firstboot, posted = [];
    const box = (storageList || []).find(x => x.name === 'diskbox');
    ownMachine = () => ({ id: box.node, reported: {} });
    const fb = { adopt: { want: { data: [{ slot: 'disk1', fs: 'xfs', id: 'ata-OLD1' }], parity: [], pools: [] } } };
    state.firstboot = fb;
    const log = 'disk1 (xfs, ata-OLD1): not on this machine\nrefused: disk1 is not here\na dry run: what is refused above stops the adoption\n';
    postJSON = async (url, body) => { if (body?.action === 'storage-adopt'){ posted.push(body); return { ok: true, job: 'jcheck' }; } return keepPost(url, body); };
    getJSON = async url => /jobs\?id=jcheck/.test(url) ? { id: 'jcheck', state: 'failed', error: 'refused: disk1 is not here', log } : keepGet(url);
    const sect = () => document.querySelector('.storagetab details[data-sect="storage:adopt"]');
    const out = {};
    try {
      readMoved('storage'); drawPanes();
      for (let i = 0; i < 50 && !sect()?.querySelector('[data-adopt="dry"]'); i++) await new Promise(r => setTimeout(r, 100));
      out.drawn = !!sect();
      if (sect()) sect().open = true;
      sect()?.querySelector('[data-adopt="dry"]')?.click();
      // The job's end is read when the jobs revision moves or, as here where
      // the job is the page's own fake, on the follow's retry a few seconds on.
      // The page's own polls read the fixture's real first boot back (none)
      // while it waits, which takes the section away: the plan is put back
      // each pass. The toast is read as it changes, since an ended one fades.
      const toasts = new Set();
      for (let i = 0; i < 200 && !sect()?.querySelector('.adcheck pre'); i++){
        document.querySelectorAll('.tst .tmsg').forEach(t => toasts.add(t.textContent));
        if (!state.firstboot?.adopt){ state.firstboot = fb; ownMachine = () => ({ id: box.node, reported: {} }); readMoved('storage'); drawPanes(); }
        await new Promise(r => setTimeout(r, 100));
      }
      document.querySelectorAll('.tst .tmsg').forEach(t => toasts.add(t.textContent));
      out.said = sect()?.querySelector('.adcheck')?.textContent.replace(/\s+/g, ' ').trim() || '';
      out.toast = [...toasts].filter(t => /old system's disks/.test(t));
      out.posted = posted.map(b => b.adopt);
    } finally { ownMachine = keepOwn; postJSON = keepPost; getJSON = keepGet; state.firstboot = keepFb; adoptChecked = null; }
    return out;
  });
  ok(got.drawn && JSON.stringify(got.posted) === '["dry"]', `Check under The old system's disks on Storage sends a dry run (${JSON.stringify(got)})`);
  ok(/what is refused below stops the adoption/.test(got.said) && /refused: disk1 is not here/.test(got.said),
     `...and when its job ends, the section says what it found, the job's lines with it (${got.said.slice(0, 200)})`);
  ok(got.toast.some(t => /^Checking the old system's disks: failed/.test(t)), `...and its toast follows the job to its end (${JSON.stringify(got.toast)})`);
});
// An adopted pool is a pool here: listed under Pools as it is mounted,
// never "No pool yet" beside it, and none of Pools' own presses on it.
await section("An adopted pool is listed under Pools", async () => {
  const got = await page.evaluate(async () => {
    const keepOwn = ownMachine, box = (storageList || []).find(x => x.name === 'diskbox'), was = { own: box.own, pools: box.pools };
    ownMachine = () => ({ id: box.node, reported: { adopted: { mounts: [
      { where: '/mnt/disk1', fs: 'xfs', mounted: true }, { where: '/mnt/cache', fs: 'btrfs', mounted: true }] } } });
    const sect = () => document.querySelector('.storagetab details[data-sect="storage:pools"]');
    const out = {};
    try {
      for (let i = 0; i < 30 && !sect()?.querySelector('[data-pooladopted]'); i++){
        Object.assign(box, { own: true, pools: [] }); readMoved('storage'); drawPanes(); await new Promise(r => setTimeout(r, 100)); }
      out.rows = [...(sect()?.querySelectorAll('[data-pooladopted]') || [])].map(r => r.textContent.replace(/\s+/g, ' ').trim());
      out.empty = !!sect()?.querySelector('.empty');
      out.status = sect()?.querySelector('summary')?.textContent.replace(/\s+/g, ' ').trim() || '';
      out.presses = sect()?.querySelectorAll('[data-pooladopted] button').length ?? -1;
    } finally { ownMachine = keepOwn; Object.assign(box, was); readMoved('storage'); drawPanes(); }
    return out;
  });
  ok(got.rows.length === 1 && /^cache btrfs Adopted from the old system at \/mnt\/cache/.test(got.rows[0]) && !got.empty && got.presses === 0,
     `an adopted btrfs pool is a row under Pools, a data disk is not, and no "No pool yet" beside it (${JSON.stringify(got)})`);
  ok(/Pools\s*1/.test(got.status), `...and the section's count includes it (${got.status})`);
});
await section("The old system's parity disk is offered only behind the wipe tick", async () => {
  // What the old system wanted is planted in the page's state, which a status
  // poll landing in a draw's wait put the server's back over: both disks
  // were then offered free. The poll is held for the section, and the plan
  // is planted again before each draw.
  await holdPoll(page);
  const got = await page.evaluate(async () => {
    const keepOwn = ownMachine, keepFb = state.firstboot, box = (storageList || []).find(x => x.name === 'diskbox');
    const plan = { adopt: { want: { data: [], parity: [{ slot: 'parity', id: 'PARX1234' }], pools: [] } } };
    const was = { own: box.own, pools: box.pools, disks: box.disks, zfs: box.zfs, live: box.live, may_measure: box.may_measure };
    const read = () => [...(document.querySelectorAll('.storagetab #stPoolDisks label') || [])].map(l => ({
      t: l.textContent.replace(/\s+/g, ' ').trim(), held: !!l.querySelector('input[data-held]') }));
    const draw = async taken => {
      ownMachine = () => ({ id: box.node, reported: { adopted: { mounts: [], taken } } });
      for (let i = 0; i < 30; i++){
        Object.assign(box, { own: true, pools: [], zfs: true, live: true, may_measure: true, disks: [
          { name: 'vdx', model: 'old', size_mb: 1000, serial: 'PARX1234' }, { name: 'vdy', model: 'new', size_mb: 1000, serial: 'FREEY5678' }] });
        state.firstboot = plan;
        readMoved('storage'); drawPanes(); await new Promise(r => setTimeout(r, 100));
        if (read().length === 2) break;
      }
      return read();
    };
    const out = {};
    try {
      out.kept = await draw(false);
      out.taken = await draw(true);
    } finally { ownMachine = keepOwn; state.firstboot = keepFb; Object.assign(box, was); readMoved('storage'); drawPanes(); }
    return out;
  }).finally(() => freePoll(page));
  const par = l => (l || []).find(x => /vdx/.test(x.t)), fresh = l => (l || []).find(x => /vdy/.test(x.t));
  ok(par(got.kept)?.held && /the old system's parity/.test(par(got.kept).t) && fresh(got.kept) && !fresh(got.kept).held,
     `while the old system's parity is its own, its disk is offered held, named as its parity, and a blank disk stays free (${JSON.stringify(got.kept)})`);
  ok(par(got.taken) && !par(got.taken).held, `...and once the array is taken over it is a disk like any other (${JSON.stringify(got.taken)})`);
});
await api('/api/v1/nodes', { action: 'retire', id: minted.id });

await done(browser);
