// Home (the design's the-dashboard/home rule): the landing page.
// Tiles across the install, each a link into its page; Attention, the bell's
// own rows; the last ten jobs, each opening its row on the Jobs page; the
// pinned projects at a glance; read whole on open and light when the queue
// moves, never on a timer of its own.
import { URL, launch, newPage, ok, done, ready, sleep, quiet, settled, api, section } from './lib.mjs';

const until = async (fn, ms = 20000, step = 200) => {
  const end = Date.now() + ms;
  while (Date.now() < end){ const v = await fn(); if (v) return v; await sleep(step); }
  return null;
};

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 900 } });
await page.goto(URL);
await ready(page);

// ---- the page, from the rail, at its own address ----------------------------
await page.click('#rail [data-rail="home"]');
await page.waitForSelector('.doc.on .hometiles .tile', { timeout: 20000 });
ok(await page.evaluate(() => tabOf(panes[0])?.kind === 'home' && location.hash === '#/home'),
   'Home is a page of its own on the rail, at #/home');

// ---- the tiles: across the install, and what /api/home says --------------------
await section("the tiles: across the install, and what /api/home says", async () => {
  const h = await api('/api/home');
  const tiles = await page.$$eval('.doc.on .hometiles .tile', ts => ts.map(t => ({
    key: t.dataset.htile, value: t.querySelector('.tv')?.textContent, label: t.querySelector('.tl')?.textContent })));
  const by = Object.fromEntries(tiles.map(t => [t.key, t]));
  ok(['nodes', 'containers', 'jobs', 'sessions', 'updates', 'ci'].every(k => by[k]) && tiles.length === 6,
     `six tiles: nodes, containers, jobs, sessions, updates and CI (${tiles.map(t => t.key).join(', ')})`);
  ok(h.nodes && by.nodes.value === String(h.nodes.online) && by.jobs.value === String(h.jobs.running),
     `...the machines' and the queue's numbers are /api/home's (${by.nodes.value} of ${h.nodes?.enrolled} nodes, ${by.jobs.value} jobs running)`);
  ok(Array.isArray(h.jobs.last) && h.jobs.last.length <= 10 && typeof h.jobs.failed_today === 'number',
     `...which carries the last ten jobs and the ones failed today (${h.jobs.last.length} rows, ${h.jobs.failed_today} failed)`);
  // The sessions tile is the number the Sessions page it opens counts.
  const listed = await page.evaluate(() => (state?.sessions || []).length);
  ok(by.sessions.value === String(listed) && listed > 0,
     `...and sessions open is what the Sessions page lists, terminals included (${by.sessions.value} of ${listed})`);
});

// ---- updates due counts each thing behind once ------------------------
await section("updates due counts each thing behind once", async () => {
  const n = await page.evaluate(() => {
    const was = state.attention;
    state.attention = [
      {kind: 'toolchain', tools: [{name: 'a'}, {name: 'b'}]},
      {kind: 'image', containers: [{name: 'c1'}, {name: 'c2'}, {name: 'c3'}]},
      {kind: 'nginx'}, {kind: 'agent'}, {kind: 'relocate'}, {kind: 'disk'},
      {kind: 'host', what: 'reboot'}, {kind: 'some-kind-added-later'}];
    const got = homeUpdates();
    state.attention = was;
    return got;
  });
  ok(n === 7, `updates due is two toolchains, three containers, nginx and an agent, and no move, failing disk or restart owed (${n})`);
});

// ---- a job that fails shows on Home by itself, through the jobs token ----------
await section("a job that fails shows on Home by itself, through the jobs token", async () => {
  const q = await api('/api/v1/nodes', { action: 'exec', id: 'local', argv: ['sh', '-c', 'echo from home; exit 3'] });
  ok(/^j_/.test(q.job || ''), `a job is queued on the controller (${q.job})`);
  const seen = await until(() => page.evaluate(id => !!document.querySelector(`.doc.on [data-hjob="${id}"] .pill.bad`), q.job), 30000);
  ok(seen, '...and once it has failed, its row is on Last jobs with the failed pill, with nothing pressed');
  ok(await page.$eval('.doc.on .hometiles [data-htile="jobs"]', t => !t.classList.contains('bad')
       && /failed today/.test(t.querySelector('.ts.bad')?.textContent || '')),
     '...and the jobs tile says how many failed today, the line in the bad tone rather than the count running');
  ok(await page.$eval('.doc.on .hometiles [data-htile="jobs"]', t => t.getAttribute('href')) === '#/jobs/failed-today',
     '...and opens the Jobs page narrowed to the ones failed today (B74, B113)');
  await page.click(`.doc.on [data-hjob="${q.job}"]`);
  await page.waitForFunction(id => tabOf(panes[0])?.kind === 'jobs'
    && document.querySelector(`.jbrow[data-job="${id}"].focus .jblog`), q.job, { timeout: 15000 });
  ok(true, 'a row on Last jobs opens its job on the Jobs page, brought into view with its log open');
});

// ---- the tiles' rows are even at every width ---------------------------------
await section("the tiles' rows are even at every width", async () => {
  await page.click('#rail [data-rail="home"]');
  await page.waitForSelector('.doc.on .hometiles .tile', { timeout: 15000 });
  // Each row of tiles: how many stand on it, and how far it stops short of
  // the row's own edges.
  const rows = () => page.$$eval('.doc.on .hometiles > .tile', ts => {
    const box = ts[0].parentElement.getBoundingClientRect(), by = {};
    ts.forEach(t => { const r = t.getBoundingClientRect(); (by[Math.round(r.top)] ||= []).push(r); });
    return Object.keys(by).map(Number).sort((a, b) => a - b).map(k => ({ n: by[k].length,
      left: Math.round(by[k][0].left - box.left), right: Math.round(box.right - by[k].at(-1).right) }));
  });
  const even = rs => rs.every(r => r.left <= 1 && r.right <= 1) && Math.max(...rs.map(r => r.n)) - Math.min(...rs.map(r => r.n)) <= 1;
  const seen = [];
  const own = await page.$$eval('.doc.on .hometiles > .tile', ts => ts.length);
  for (const extra of [0, 1]){
    for (const width of [1440, 1180, 1040, 940]){
      await page.setViewportSize({ width, height: 900 });
      // ...with one more tile than the fixture has, as an install with a
      // cluster or a backup kept has (put back where a redraw took it).
      await page.evaluate(want => { const ts = document.querySelector('.doc.on .hometiles');
        while (ts.children.length < want) ts.append(ts.lastElementChild.cloneNode(true)); }, own + extra);
      await sleep(150);
      const rs = await rows();
      seen.push({ tiles: rs.reduce((a, r) => a + r.n, 0), width, rows: rs.map(r => r.n).join('+'), even: even(rs) });
    }
  }
  ok(seen.every(s => s.even) && seen.some(s => /\+/.test(s.rows)),
     `every row is across the whole width and no row is more than one tile short of another, at each width and count (${seen.map(s => `${s.tiles}@${s.width}: ${s.rows}${s.even ? '' : ' UNEVEN'}`).join(', ')})`);
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.evaluate(() => loadHome());
});

// ---- a tile is a link into its page ----------------------------------------
await section("a tile is a link into its page", async () => {
  await page.click('#rail [data-rail="home"]');
  await page.waitForSelector('.doc.on .hometiles [data-htile="nodes"]', { timeout: 15000 });
  await page.click('.doc.on .hometiles [data-htile="nodes"]');
  await page.waitForFunction(() => tabOf(panes[0])?.kind === 'nodes', null, { timeout: 15000 });
  ok(true, 'the nodes tile opens the Nodes page');
  await page.click('#rail [data-rail="home"]');
  await page.waitForSelector('.doc.on .hometiles [data-htile="containers"]', { timeout: 15000 });
  await page.click('.doc.on .hometiles [data-htile="containers"]');
  await page.waitForFunction(() => tabOf(panes[0])?.kind === 'docker', null, { timeout: 15000 });
  ok(true, '...and the containers tile the Containers page');
  await page.click('#rail [data-rail="home"]');
  await page.waitForSelector('.doc.on .homegrid', { timeout: 15000 });
  // Updates due are every node's toolchains, images, nginx and agents, which
  // one node's Library never holds: the tile brings Home's own
  // Attention card into view, where they are listed.
  ok(await page.$eval('.doc.on .hometiles [data-htile="updates"]', t => t.getAttribute('href')) === '#/home',
     'the updates tile is a link to Home itself, not one node\'s Library');
  await page.click('.doc.on .hometiles [data-htile="updates"]');
  const marked = await page.waitForFunction(() => tabOf(panes[0])?.kind === 'home'
    && document.querySelector('.doc.on .hattn.focus'), null, { timeout: 5000 }).then(() => true, () => false);
  ok(marked, '...and a press marks the Attention card where the updates are listed');
  ok(await page.evaluate(() => homeTiles().find(t => t.key === 'updates').label === (homeUpdates() === 1 ? 'update due' : 'updates due')),
     '...its label in the singular for one');
});

// ---- Attention is the bell's rows, and the pinned projects are at a glance ----
await section("Attention is the bell's rows, and the pinned projects are at a glance", async () => {
  const same = await page.evaluate(() => {
    const card = document.querySelector('.doc.on .homegrid .hcard');
    return { home: card.querySelectorAll('.bnote').length, bell: needsRows().length,
             empty: !!card.querySelector('.empty') };
  });
  ok(same.home === same.bell && (same.bell > 0 || same.empty),
     `Attention carries the bell's own rows (${same.home} of ${same.bell})`);
  await page.evaluate(() => setProjectPinned('alpha', true));
  await until(() => page.evaluate(() => !!document.querySelector('.doc.on .hglance [data-hproj="alpha"]')), 15000);
  ok(await page.$eval('.doc.on .hglance [data-hproj="alpha"]', b => b.closest('.hproj').querySelector('.pstate') !== null),
     'a pinned space is on Spaces at a glance, with its session state');
  // In groups, as the Projects page is: the ones in no group first,
  // then each group's name over its cards.
  await page.evaluate(async () => {
    setProjectPinned('beta', true);
    await postJSON('/api/project-group', { name: 'alpha', group: 'Zed' });
    await refresh();
  });
  await until(() => page.evaluate(() => !!document.querySelector('.doc.on .hgroup + .hglance [data-hproj="alpha"]')
    && !!document.querySelector('.doc.on .hglance [data-hproj="beta"]')), 15000);
  const order = await page.$$eval('.doc.on .hsect :is(.hgroup, [data-hproj])',
    els => els.map(e => e.matches('.hgroup') ? '#' + e.firstChild.textContent.trim() : e.dataset.hproj));
  ok(order.slice(-2).join() === '#Zed,alpha' && order.indexOf('beta') < order.indexOf('#Zed'),
     `Spaces at a glance is in groups, the Spaces page's order (${order.join()})`);
  await page.evaluate(async () => {
    setProjectPinned('beta', false);
    await postJSON('/api/project-group', { name: 'alpha', group: '' });
    await refresh();
  });
  await until(() => page.evaluate(() => !document.querySelector('.doc.on .hgroup')), 15000);
  await page.click('.doc.on .hglance [data-hproj="alpha"]');
  await page.waitForFunction(() => tabOf(panes[0])?.kind === 'notebook' && tabOf(panes[0])?.arg === 'alpha', null, { timeout: 15000 });
  ok(true, '...and its name opens the space\'s page');
  await page.click('#rail [data-rail="home"]');
  await page.waitForSelector('.doc.on .homegrid', { timeout: 15000 });
});

// ---- the top bar's search ------------------------------------------------
await section("the top bar's search", async () => {
  ok(await page.$eval('#jump', i => i.placeholder) === 'jump to a page, space, container or node',
     'at 1280 the search\'s whole hint is shown, not cut mid-word');
  await page.fill('#jump', 'zzzz');
  await page.waitForSelector('#jumpList:not([hidden]) .jnone', { timeout: 5000 });
  ok(/nothing matches/.test(await page.$eval('#jumpList .jnone', e => e.textContent)),
     'a search that matches nothing says so');
  await page.fill('#jump', 'a');
  await page.waitForSelector('#jumpList:not([hidden]) .jrow', { timeout: 5000 });
  const n = await page.$$eval('#jumpList .jrow', rs => rs.length);
  await page.keyboard.press('ArrowDown');
  const marked = await page.$$eval('#jumpList .jrow', rs => rs.findIndex(r => r.classList.contains('on')));
  await page.keyboard.press('ArrowUp');
  const back = await page.$$eval('#jumpList .jrow', rs => rs.findIndex(r => r.classList.contains('on')));
  ok(n > 1 && marked === 1 && back === 0, `ArrowDown marks the second row and ArrowUp the first again (${n} rows; ${marked}, ${back})`);
  await page.keyboard.press('ArrowDown');
  const want = await page.$eval('#jumpList .jrow.on .jl', e => e.textContent);
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => document.getElementById('jumpList').hidden && document.getElementById('jump').value === '',
    null, { timeout: 10000 }).catch(() => {});
  ok(await page.$eval('#jumpList', l => l.hidden) && await page.$eval('#jump', i => i.value) === '',
     `...and Enter opens the marked row (${want})`);
  // Every page row it offers is one a press opens by itself: a space's own
  // page, a Library entry's or an installed thing's needs its subject, and
  // a row for one left the person where they were.
  const dead = await page.evaluate(() => [...'abcdefghijklmnopqrstuvwxyz'].flatMap(c => jumpItems(c))
    .filter(r => / page$|^page$/.test(r[1]) && !Object.entries(PAGE_KINDS).some(([k, v]) => v.label === r[0] && OPENERS[k]))
    .map(r => r[0]));
  ok(!dead.length, `the search offers no page it cannot open by itself (${[...new Set(dead)].join(', ') || 'none'})`);
  // On a phone the field is a sliver: its rows take the screen's width
  // inside the gutters, each row's where whole (one read "nod").
  const was = page.viewportSize();
  await page.setViewportSize({ width: 393, height: 852 });
  await page.fill('#jump', 'e');
  await page.waitForSelector('#jumpList:not([hidden]) .jrow', { timeout: 5000 });
  const m = await page.evaluate(() => {
    const l = document.getElementById('jumpList').getBoundingClientRect(), f = document.getElementById('jump').getBoundingClientRect();
    const cut = [...document.querySelectorAll('#jumpList .jrow .jw')].filter(w => w.scrollWidth > w.clientWidth + 1 || w.getBoundingClientRect().right > l.right).length;
    return { left: Math.round(l.left), right: Math.round(innerWidth - l.right), under: l.top >= f.bottom - 1, cut };
  });
  ok(m.left === 16 && m.right === 16 && m.under && !m.cut, `at 393 the search's rows span the screen inside its gutters, under the field, none cut (${JSON.stringify(m)})`);
  await page.keyboard.press('Escape');
  await page.setViewportSize(was);
  await page.click('#rail [data-rail="home"]');
  await page.waitForSelector('.doc.on .homegrid', { timeout: 15000 });
});

// ---- on a phone the cards stack and nothing scrolls sideways -----------------
await section("on a phone the cards stack and nothing scrolls sideways", async () => {
  await page.setViewportSize({ width: 393, height: 851 });
  // The page at the new width and drawn for it: the breakpoint's listeners run
  // before a frame's callbacks.
  await page.waitForFunction(() => innerWidth === 393, null, { timeout: 10000 });
  await page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))));
  const lay = await page.evaluate(() => {
    const [a, b] = [...document.querySelectorAll('.doc.on .homegrid .hcard')].map(c => c.getBoundingClientRect());
    return { stacked: b.top >= a.bottom - 1, over: document.documentElement.scrollWidth - innerWidth,
             tiles: [...document.querySelectorAll('.doc.on .hometiles .tile')].every(t => t.getBoundingClientRect().right <= innerWidth + 1) };
  });
  ok(lay.stacked && lay.over <= 0 && lay.tiles,
     `on a phone Attention and Last jobs stack, and the tiles fit the width (${JSON.stringify(lay)})`);
  await page.setViewportSize({ width: 1280, height: 900 });
});

// ---- no ring where it has no room -------------------------------------------
// A press still waiting after a moment wears a ring (pressHold), and on the
// rail that was a third line under the group pressed, pushing every group
// below it; on a sub-nav it widened the page pressed
// (where the wheel would disrupt a small space, like the rail's icons, none
// pops up). A button with room still wears it.
await section("no ring where it has no room", async () => {
  // The delay is the subject: a read slow enough that a press would wear a ring.
  const slow = async r => { await sleep(1200); await r.continue().catch(() => {}); };
  const boxes = () => page.evaluate(() => [...document.querySelectorAll('#rail .ritem, .pane .bar.page .pseg button')]
    .filter(b => b.checkVisibility()).map(b => { const r = b.getBoundingClientRect(); return [r.top, r.left, r.width, r.height].map(Math.round).join(','); }).join(' '));
  const rings = () => page.evaluate(() => [...document.querySelectorAll('button.working, a.btn.working')].map(b => (b.getAttribute('aria-label') || b.textContent).trim().slice(0, 20)));
  await page.click('#rail [data-rail="home"]');
  await page.waitForSelector('.doc.on .hometiles .tile', { timeout: 20000 });
  // The page at rest before its boxes are the measure: its reads landed, and
  // every tween that ends over.
  await settled(page);
  await page.waitForFunction(() => !document.getAnimations().some(a => a.playState === 'running'
    && Number.isFinite(a.effect?.getComputedTiming().endTime)), null, { timeout: 10000 }).catch(() => {});
  const before = await boxes();
  await page.route('**/api/**', slow);
  const seen = [], moved = [];
  for (const sel of ['#rail [data-rail="home"]', '.pane .bar.page .pseg button']){
    await page.click(sel);
    for (let i = 0; i < 12; i++){ await quiet(100); seen.push(...await rings()); if (await boxes() !== before) moved.push(sel); }
  }
  ok(seen.length === 0, `a group on the rail and a page of the sub-nav wear no ring while their page reads (${JSON.stringify([...new Set(seen)])})`);
  ok(moved.length === 0, `...and nothing on the rail or the sub-nav moves (${JSON.stringify([...new Set(moved)])})`);
  // A button with room: one in a row of its own, its press starting a slow read.
  const ring = await page.evaluate(async () => {
    const host = document.createElement('div');
    host.style.cssText = 'position:fixed;left:300px;top:300px;width:400px;display:flex;gap:6px;z-index:99';
    host.innerHTML = '<button type="button" id="ringProbe">Read it again</button>';
    document.body.append(host);
    const b = host.firstChild;
    b.onclick = () => { getJSON('/api/home'); };
    return true;
  });
  const size = () => page.evaluate(() => { const b = document.getElementById('ringProbe'); return `${b.offsetWidth}x${b.offsetHeight}`; });
  const rest = await size();
  await page.click('#ringProbe');
  const wore = await until(async () => (await rings()).includes('Read it again'), 1500, 50);
  // The ring is in place of the word, so the button is its own size wearing
  // it (a wheel only where it fits without making the
  // button bigger)...
  const worn = await size();
  // ...and so the same button wears it in a row it just fits: its row is as wide as it is.
  await page.waitForFunction(() => { const b = document.getElementById('ringProbe'); return !b.__pending && !b.dataset.pressWorking; },
    null, { timeout: 10000 }).catch(() => {});
  await page.evaluate(() => { const b = document.getElementById('ringProbe'); b.parentElement.style.cssText += ';width:auto;flex-wrap:wrap;max-width:' + b.offsetWidth + 'px'; });
  await page.click('#ringProbe');
  let tight = false;
  for (let i = 0; i < 12; i++){ await quiet(100); if ((await rings()).includes('Read it again')) tight = true; }
  const tightSize = await size();
  ok(ring && wore && rest === worn, `...while a button with room wears it in place of its word, its size kept (${wore}, ${rest} then ${worn})`);
  ok(tight && tightSize === rest, `...and in a row it just fits, where a ring after the word would have grown it (${tight}, ${tightSize})`);
  await page.unroute('**/api/**');
  await page.evaluate(() => document.getElementById('ringProbe').parentElement.remove());
  // The reads the route still holds let go and answered.
  await settled(page, { cap: 5000 });
});

// ---- a read that never answers --------------------------------------
// One /api/status that never answered (git on a stalled share) held the poll
// for good: refreshBusy stayed set, no poll was scheduled again, and every
// press that awaited a refresh spun. Every read has a limit now; the suite
// shortens it to under a second rather than waiting out the page's 90.
await section("a read that never answers is given up on, and the page goes on", async () => {
  await page.evaluate(() => { window.__timeout = AbortSignal.timeout;
    AbortSignal.timeout = ms => window.__timeout.call(AbortSignal, Math.min(ms, 800)); });
  let held = 0;
  await page.route('**/api/status*', () => { held++; });
  const poll = await page.evaluate(() => Promise.race([refresh().then(() => 'returned'),
    new Promise(r => setTimeout(() => r('hung'), 6000))]));
  const busy = await page.evaluate(() => refreshBusy);
  const read = await page.evaluate(() => Promise.race([getJSON('/api/status').then(j => j.error || 'answered'),
    new Promise(r => setTimeout(() => r('hung'), 6000))]));
  await page.unroute('**/api/status*');
  await page.evaluate(() => { AbortSignal.timeout = window.__timeout; });
  ok(held >= 2 && poll === 'returned' && !busy,
     `a status read that never answers ends at its limit and the poll is free to go again (${held}, ${poll}, ${busy})`);
  ok(read === 'the controller did not answer', `...and a page's read says it was not answered, in words (${read})`);
  ok(await page.evaluate(() => refresh().then(() => !!state?.me)), '...and the next read lands as ever');
  await settled(page, { cap: 5000 });
});

// ---- the controller restarts under the page -------------------------
// With nothing unsaved the page starts again at once, as it always did. With
// work on it that is not saved it waits: a band under
// the header says the controller was updated and what would be lost, with
// Reload, and the page stays as it was left. It reloaded at once before, and
// a staged edit or a half-typed message went with it.
await section("the controller restarts under the page", async () => {
  await page.evaluate(() => { window.__sameLoad = true; chatDraft.suite = 'half a message'; bootSeen = 'the run before this one'; });
  await page.evaluate(() => refresh());
  await page.waitForFunction(() => !document.getElementById('newBuild').hidden, null, { timeout: 10000 }).catch(() => {});
  const held = await page.evaluate(() => ({ same: window.__sameLoad === true, shown: !document.getElementById('newBuild').hidden,
    said: document.getElementById('newBuildSay').textContent, draft: chatDraft.suite }));
  ok(held.same && held.shown && /The controller was updated\. Reload to use it: a message being typed is not saved yet\./.test(held.said)
     && held.draft === 'half a message',
     `a restart under unsaved work is held: the band says so and the page is as it was left (${held.said})`);
  const box = await page.evaluate(() => { const b = document.getElementById('newBuild').getBoundingClientRect(), g = document.getElementById('newBuildGo').getBoundingClientRect();
    return { w: Math.round(b.width), over: document.documentElement.scrollWidth > innerWidth, go: Math.round(g.height) }; });
  ok(box.w > 300 && !box.over && box.go === 32, `...across the page under the header, its Reload a control's height (${JSON.stringify(box)})`);
  await Promise.all([page.waitForNavigation({ timeout: 15000 }), page.click('#newBuildGo')]);
  await ready(page);
  ok(await page.evaluate(() => window.__sameLoad !== true && document.getElementById('newBuild').hidden),
     '...and Reload starts the page again, the band gone');
  // Another build under the same run: a bare-metal update starts the
  // controller's service again, the machine as it was, so the run reads the
  // same and the build does not. The same build started again is no news;
  // another one is a restart to the page, from the status read and from the
  // revisions poll, whichever answers first.
  await page.waitForFunction(() => !!buildSeen, null, { timeout: 10000 }).catch(() => {});
  await page.evaluate(() => { window.__sameLoad = true; chatDraft.suite = 'half a message'; });
  await page.evaluate(() => refresh());
  const sameBuild = await page.evaluate(() => ({ seen: buildSeen, now: buildOf(state), same: window.__sameLoad === true, shown: !document.getElementById('newBuild').hidden }));
  ok(sameBuild.seen && sameBuild.seen === sameBuild.now && sameBuild.same && !sameBuild.shown,
     `a read from the build the page was served by is no news to it (${JSON.stringify(sameBuild)})`);
  await page.evaluate(() => { buildSeen = 'the build before this one'; return refresh(); });
  await page.waitForFunction(() => !document.getElementById('newBuild').hidden, null, { timeout: 10000 }).catch(() => {});
  const newBuild = await page.evaluate(() => ({ same: window.__sameLoad === true, shown: !document.getElementById('newBuild').hidden,
    said: document.getElementById('newBuildSay').textContent }));
  ok(newBuild.same && newBuild.shown && /The controller was updated\. Reload to use it: a message being typed is not saved yet\./.test(newBuild.said),
     `another build under the same run is a restart to the page, held here for the unsaved work (${newBuild.said})`);
  await page.evaluate(() => { document.getElementById('newBuild').hidden = true; restartHeld = false; buildSeen = null; return refresh(); });
  const revsKnow = await page.waitForFunction(() => !!revs.build, null, { timeout: 10000 }).then(() => true, () => false);
  await page.evaluate(() => { revs = { ...revs, build: 'the build before this one' }; });
  const byRevs = await page.waitForFunction(() => !document.getElementById('newBuild').hidden, null, { timeout: 10000 }).then(() => true, () => false);
  ok(revsKnow && byRevs && await page.evaluate(() => window.__sameLoad === true),
     `...and the revisions poll says so too, by the build it names (${JSON.stringify({ revsKnow, byRevs })})`);
  await page.evaluate(() => { revs = {}; delete chatDraft.suite; document.getElementById('newBuild').hidden = true; restartHeld = false; });
  // A form half filled in on any page or dialog holds it too: New
  // space's name typed and not made, where only the notebooks, the space
  // settings dialog and the messages were counted. A field the page fills
  // itself, or one typed into and put back, is no work; and the browser asks
  // before the page goes while it is there.
  await page.evaluate(() => { window.__sameLoad = true; openNewProject(); });
  await page.waitForSelector('#pName', { state: 'visible', timeout: 10000 });
  await page.click('#pName');
  await page.keyboard.type('half a name');
  await page.evaluate(() => { bootSeen = 'the run before this one'; refresh(); });
  await page.waitForFunction(() => !document.getElementById('newBuild').hidden, null, { timeout: 10000 }).catch(() => {});
  const form = await page.evaluate(() => ({ same: window.__sameLoad === true, said: document.getElementById('newBuildSay').textContent,
    name: document.getElementById('pName').value }));
  ok(form.same && /Reload to use it: a form being filled in is not saved yet\./.test(form.said) && form.name === 'half a name',
     `a restart under a form half filled in is held too, and the band says so (${form.said})`);
  const asks = await page.evaluate(() => { const e = new Event('beforeunload', { cancelable: true }); dispatchEvent(e); return e.defaultPrevented; });
  ok(asks, '...and the browser asks before the page goes while it is there');
  const quiet = await page.evaluate(() => {
    const f = document.getElementById('pName'), was = f.value;
    f.value = 'filled in by the page';
    const filled = !formTyped();
    f.value = was;
    closeNewProject();
    return { filled, closed: !formTyped() };
  });
  ok(quiet.filled && quiet.closed, `...where one the page filled itself, or a dialog closed, is no work (${JSON.stringify(quiet)})`);
  await page.evaluate(() => { document.getElementById('newBuild').hidden = true; restartHeld = false; });
  // Nothing unsaved: the page starts again by itself, and stays drawn as it
  // was until the new run's first read lands (Perch): the reload paints the
  // page's kept copy, inert, where the placeholder's shapes went, and the
  // first read draws the page in its place. The read that says the run is
  // new goes through; every one after it, the new page's own, is held until
  // the copy has been looked at, however long the page took to load (held
  // for three seconds, a load slower than that had drawn the page already).
  await page.evaluate(() => { window.__sameLoad = true; bootSeen = 'the run before this one'; });
  let letGo, asked = 0;
  const looked = new Promise(res => { letGo = res; });
  await page.route('**/api/status*', async r => {
    if (asked++) await looked;
    r.continue().catch(() => {});
  });
  // A new document's load, not any navigation: the dialog closed just above
  // gives its history entry back, which is a navigation too, and taken for
  // the restart it had the copy looked for on the page that was leaving and
  // the real reload land in the part after this one.
  const nav = page.waitForEvent('load', { timeout: 15000 }).then(() => true, () => false);
  await page.evaluate(() => { refresh(); });
  ok(await nav, 'with nothing unsaved a restart reloads the page at once, as before');
  const kept = await page.evaluate(() => {
    const k = document.querySelector('#pane0 > .snapback');
    return { kept: !!k, inert: !!k?.inert, words: (k?.textContent || '').trim().length, ids: k ? k.querySelectorAll('[id]').length : -1,
             shapes: !!document.querySelector('#pane0 .skboot'), stored: sessionStorage.getItem('aerie.restartKeep') };
  });
  ok(kept.kept && kept.inert && kept.words > 40 && kept.ids === 0 && !kept.shapes && kept.stored === null,
     `...and stays drawn as it was across it: the kept copy, inert and without ids, where the shapes went, read once (${JSON.stringify(kept)})`);
  letGo();
  await page.waitForFunction(() => !document.querySelector('#pane0 > .snapback') && document.querySelector('#pane0 > .stack .doc.on'),
                             null, { timeout: 15000 });
  await page.unroute('**/api/status*');
  ok(true, '...until the first read draws the page in its place');
  await ready(page);
});

// ---- the controller away for a restart (Perch) ------------------------------
// Reads that stop landing after the page had been reading are a restart, said
// calmly until they have been away longer than one takes: one band in the
// note voice with how long, the brand and the doctor's dot quiet, the page's
// presses dead, and the status asked for every two seconds. Past the grace it
// is the red line with its reason, as before; back, it is all gone.
await section("the controller away for a restart", async () => {
  const before = page.errors.length;
  await page.evaluate(() => refresh());
  await page.route('**/api/status*', r => r.abort('connectionrefused'));
  await page.evaluate(() => refresh());
  const calm = await page.evaluate(() => {
    const b = document.querySelector('#panes .pane button:not(.help)');
    // A picker in a pane and a dialog's two presses, stood in: the picker
    // and the confirming press are dead with the buttons, Cancel is not.
    const box = document.createElement('div');
    box.innerHTML = '<select><option>one</option></select>';
    document.querySelector('#panes .pane').appendChild(box);
    const dlg = document.createElement('div');
    dlg.className = 'modal';
    dlg.innerHTML = '<div class="foot"><button type="button" class="primary">Yes</button><button type="button">Cancel</button></div>';
    document.body.appendChild(dlg);
    const pe = el => getComputedStyle(el).pointerEvents;
    const others = { pick: pe(box.querySelector('select')), yes: pe(dlg.querySelector('.primary')), cancel: pe(dlg.querySelector('button:not(.primary)')) };
    box.remove(); dlg.remove();
    return { away: document.body.classList.contains('away'), band: !$('awayBand').hidden ? $('awayBand').textContent : '',
             why: !$('pollWhy').hidden, red: $('dot').classList.contains('off'), quiet: $('dot').classList.contains('away'),
             dead: b ? getComputedStyle(b).pointerEvents === 'none' : null, next: awaySince > 0, others };
  });
  ok(calm.away && /^AerieOS is restarting, \d+ seconds? so far/.test(calm.band) && !calm.why && !calm.red && calm.quiet && calm.dead === true && calm.next,
     `a read that does not land after the page had been reading says AerieOS is restarting, calmly, and the page's presses are dead (${JSON.stringify(calm)})`);
  ok(calm.others.pick === 'none' && calm.others.yes === 'none' && calm.others.cancel !== 'none',
     `...a pane's picker and a dialog's confirming press are dead with them, and the dialog's Cancel is not (${JSON.stringify(calm.others)})`);
  const asked = await page.evaluate(async () => { const n0 = pollFails; await new Promise(r => setTimeout(r, 4500)); return pollFails - n0; });
  ok(asked >= 1, `...and it asks again every two seconds meanwhile (${asked} more in 4.5 seconds)`);
  await page.evaluate(() => { awaySince = Date.now() - 91000; return refresh(); });
  const red = await page.evaluate(() => ({ away: document.body.classList.contains('away'), band: !$('awayBand').hidden,
                                           red: $('dot').classList.contains('off'), why: !$('pollWhy').hidden ? $('pollWhy').textContent : '' }));
  ok(!red.away && !red.band && red.red && /^AerieOS is not answering: \d+ polls? failed in a row\.$/.test(red.why),
     `...past the time a restart takes it is the red line, naming AerieOS and no browser's word for a fetch that did not land (${red.why})`);
  await page.unroute('**/api/status*');
  await page.evaluate(() => refresh());
  const back = await page.evaluate(() => ({ away: document.body.classList.contains('away'), band: !$('awayBand').hidden,
                                            red: $('dot').classList.contains('off') || $('dot').classList.contains('away'),
                                            why: !$('pollWhy').hidden, since: awaySince }));
  ok(!back.away && !back.band && !back.why && back.since === 0, `...and back, the page is as it was (${JSON.stringify(back)})`);
  // A phone's browser brought back from the background: its first reads
  // fail while it has no network yet, and that is not AerieOS's doing.
  await page.route('**/api/status*', r => r.abort());
  const resumed = await page.evaluate(async () => {
    // As a frozen page is found: the band up for a minute, the count risen.
    awaySince = Date.now() - 66000; awayQuiet(true); awaySay(); pollFails = 3;
    document.dispatchEvent(new Event('visibilitychange'));
    await new Promise(r => setTimeout(r, 600));
    await refresh();
    const got = { fails: pollFails, away: document.body.classList.contains('away') || !$('awayBand').hidden, why: !$('pollWhy').hidden,
                  red: $('dot').classList.contains('off'), again: backAgain || statusTimer !== null };
    backAt = 0;
    return got;
  });
  await page.unroute('**/api/status*');
  await page.evaluate(() => refresh());
  ok(resumed.fails === 0 && !resumed.away && !resumed.why && !resumed.red && resumed.again,
     `a page that comes back from hidden takes down what it said of reads that failed while it was away, and a read that fails just after is not counted or said and is asked again (${JSON.stringify(resumed)})`);
  // The reads refused on purpose here are what the browser and the red
  // line said about them, and nothing else.
  const said = page.errors.splice(before);
  ok(said.every(t => /api\/status|^refresh:/.test(t)), `...with nothing in the console but the refused reads (${said.length}: ${said.filter(t => !/api\/status|^refresh:/.test(t)).join(' | ')})`);
});

// A group's bare address reads what its first page draws beside the status
// read, as #/group/tool does (#/machines named Settings, which is the
// Controller group's, and read nothing until the status had landed).
await section("a group's bare address starts its first page's read with the status read", async () => {
  const p2 = await newPage(browser, { viewport: { width: 1280, height: 900 } });
  let statusHeld = true;
  const asked = [];
  p2.on('request', r => { if (statusHeld) asked.push(new globalThis.URL(r.url()).pathname); });
  await p2.route('**/api/status*', async r => { await new Promise(res => setTimeout(res, 2500)); statusHeld = false; r.continue().catch(() => {}); });
  await p2.goto(URL.replace(/#.*$/, '') + '#/machines');
  await new Promise(res => setTimeout(res, 1500));
  ok(asked.includes('/api/v1/nodes'), `#/machines asks for the nodes while the status read is out (${[...new Set(asked.filter(a => a.startsWith('/api/')))].join(', ')})`);
  await p2.unroute('**/api/status*');
  await p2.close();
});

ok(page.errors.length === 0, `zero console errors${page.errors.length ? ': ' + page.errors.join(' | ') : ''}`);
await done(browser);
