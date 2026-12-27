// Desktop mouse: tab drag reorders in place with a slide, the click ending a
// drag does not switch tabs, a plain click does, tab enter/exit animations.
import { launch, newPage, ok, done, ready, layoutSettled, URL, animatedDuring, settled, section } from './lib.mjs';

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 800 } });
await page.goto(URL);
await page.waitForFunction(() => typeof state !== 'undefined' && !!state && Array.isArray(state.projects), { timeout: 40000 });
// The dock: three shells on its line, the workspace's and two
// more; a press on one brings it forward, its − puts it away.
await page.evaluate(() => { newShell(''); newShell(''); });
await page.waitForFunction(() => document.querySelectorAll('#pane1 .dtab[data-id]').length === 3);
const ids0 = await page.$$eval('#pane1 .dtab[data-id]', ts => ts.map(t => t.dataset.id));
ok(await page.evaluate(() => tabOf(panes[0])?.kind !== 'term' && tabOf(panes[1])?.kind === 'term'),
   'a page is on show and the terminals are the dock\'s');
await page.click(`#pane1 .dtab[data-id="${ids0[1]}"] .dlbl`);
await page.waitForFunction(id => panes[1] === id, ids0[1], { timeout: 5000 });
ok(true, 'a press on a terminal in the dock brings it forward');
await page.click(`#pane1 .dtab[data-id="${ids0[1]}"] [data-min]`);
await page.waitForFunction(id => !tabs.some(t => t.id === id), ids0[1], { timeout: 5000 });
ok(await page.evaluate(() => tabOf(panes[1])?.kind === 'term'), '...and its − puts it away, the next terminal taking the dock');
// More terminals than the line holds: the one in front is brought into view
// on it, at either end.
await section("More terminals than the line holds", async () => {
  const before = await page.evaluate(() => tabs.map(t => t.id));
  await page.evaluate(() => { for (let i = 0; i < 9; i++) newShell(''); });
  await page.waitForFunction(n => document.querySelectorAll('#pane1 .dtab[data-id]').length >= n, before.length + 7, { timeout: 15000 });
  // The line drawn with them all and scrolled to the one in front, which is what is read next.
  await page.waitForFunction(() => { const line = document.querySelector('#pane1 .dockline'), on = line?.querySelector('.dtab.on');
    if (!on || on.dataset.id !== panes[1]) return false;
    const a = line.getBoundingClientRect(), b = on.getBoundingClientRect();
    return b.left >= a.left - 1 && b.right <= a.right + 1 && line.scrollWidth > line.clientWidth; }, null, { timeout: 10000 }).catch(() => {});
  const seen = () => page.evaluate(() => { const line = document.querySelector('#pane1 .dockline'), on = line.querySelector('.dtab.on');
    const a = line.getBoundingClientRect(), b = on.getBoundingClientRect();
    return { fits: b.left >= a.left - 1 && b.right <= a.right + 1, scrolls: line.scrollWidth > line.clientWidth }; });
  const last = await seen();
  await page.evaluate(() => dockShow(tabs.filter(t => t.kind === 'term')[0].id));
  // The first one in front on the line, and the line come to it.
  await page.waitForFunction(() => { const line = document.querySelector('#pane1 .dockline'), on = line?.querySelector('.dtab.on');
    if (!on || on.dataset.id !== panes[1] || panes[1] !== tabs.filter(t => t.kind === 'term')[0].id) return false;
    const a = line.getBoundingClientRect(), b = on.getBoundingClientRect();
    return b.left >= a.left - 1 && b.right <= a.right + 1; }, null, { timeout: 10000 }).catch(() => {});
  const first = await seen();
  ok(last.scrolls && last.fits && first.fits,
     `with more terminals than the line holds, the one in front is on it, the newest and then the first (${JSON.stringify({ last, first })})`);
  await page.evaluate(was => { tabs.filter(t => !was.includes(t.id)).forEach(t => hideTab(t.id)); }, before);
  await page.waitForFunction(n => tabs.length === n, before.length, { timeout: 10000 });
});
await page.evaluate(() => dockToggle(true));
await page.waitForSelector('#pane1 .slot.on.ownterm', { timeout: 10000 });
// The dock keeps its height between a shell, whose Commands bar sits under
// the panes, and Chat, which has none.
await section("The dock keeps its height between a shell, whose Commands bar sits under", async () => {
  const look = () => page.evaluate(() => ({ h: Math.round($('pane1').getBoundingClientRect().height), kind: tabOf(panes[1])?.kind }));
  const press = re => page.evaluate(src => [...document.querySelectorAll('#pane1 .dtab > button')].find(b => new RegExp(src).test(b.textContent.trim()))?.click(), re);
  // The dock on that kind and at rest: nothing in it still moving, what it asked for answered.
  const shows = async kind => {
    await page.waitForFunction(k => tabOf(panes[1])?.kind === k && !$('pane1').getAnimations({ subtree: true })
      .some(a => a.playState === 'running' && Number.isFinite(a.effect?.getComputedTiming().endTime)), kind, { timeout: 10000 }).catch(() => {});
    await settled(page);
  };
  const shell = await look();
  await press('^Chat'); await shows('chat');
  const chat = await look();
  await press('^sh'); await shows('term');
  const back = await look();
  ok(shell.kind === 'term' && chat.kind === 'chat' && back.kind === 'term' && shell.h === chat.h && back.h === shell.h,
     `the dock is one height on a shell and on Chat (${JSON.stringify({ shell, chat, back })})`);
});
// The slot carries the terminal's own color, so there is no white between
// a tab switch and xterm's first paint.
ok(await page.$eval('#pane1 .slot.on.ownterm', el => {
     const c = getComputedStyle(el).backgroundColor;
     return c !== 'rgba(0, 0, 0, 0)' && c !== 'transparent';
   }), 'a terminal is not transparent while it loads');
// A desktop has a keyboard, so it has no on-screen one: the bar hides the
// one it keeps for phones.
ok(!await page.$('#bKeys')
   && !await page.$('#mKeys') && await page.$eval('#mLinks', el => getComputedStyle(el).display === 'none'),
   'no on-screen keys control on a desktop, from either place it used to be');

// A poll that changes nothing rebuilds nothing: the same elements stay put
// (so :hover survives), and a mid-action edit to one is not wiped.
await page.evaluate(async () => { await refresh(); await refresh(); });   // let the just-opened shells register
await page.evaluate(() => { document.querySelector('#pane1 .dtab[data-id]').dataset.mark = 'kept'; });
await page.evaluate(() => refresh());
ok(await page.$eval('#pane1 .dtab[data-id]', el => el.dataset.mark === 'kept'),
   'an unchanged poll leaves the dock\'s line alone');
// ...and a real change lands in the line while the tabs already on it stay
// the elements they were (the line is patched, each tab kept by its id).
const tabsBefore = await page.$$eval('#pane1 .dtab[data-id]', ts => ts.length);
await page.evaluate(() => { window.__dtab = document.querySelector('#pane1 .dtab[data-id]'); newShell(''); });
const landed = await page.waitForFunction(n => document.querySelectorAll('#pane1 .dtab[data-id]').length > n, tabsBefore, { timeout: 5000 }).then(() => true, () => false);
const dockKept = await page.evaluate(() => ({ same: window.__dtab.isConnected && window.__dtab.dataset.mark === 'kept', tabs: document.querySelectorAll('#pane1 .dtab[data-id]').length }));
ok(landed && dockKept.same, `...while a real change lands, the new terminal's tab drawn and the ones already there kept (${JSON.stringify({ before: tabsBefore, ...dockKept })})`);

// Focus landing in the dock's terminal gives the dock the keyboard; a press
// on the page gives it back; shut, the dock keeps its terminal.
await page.waitForSelector('#pane1 .slot.on.ownterm .xterm-helper-textarea', { timeout: 20000 });
await page.evaluate(() => { active = 0; render(); document.querySelector('#pane1 .slot.on.ownterm .xterm-helper-textarea').focus(); });
ok(await page.evaluate(() => active === 1), "focus into the dock's terminal gives the dock the keyboard");
await page.click('#pane0 .bar');
ok(await page.evaluate(() => active === 0), '...and a press on the page gives it back');
const keptTerm = await page.evaluate(() => panes[1]);
await page.click('#pane1 [data-dtoggle]');
ok(await page.evaluate(t => !dockUp && panes[1] === t && !document.getElementById('panes').classList.contains('dockup'), keptTerm),
   'the chevron puts the dock down to its line, keeping its terminal');
// Once its slide back into the line has ended.
await page.waitForFunction(() => !document.getElementById('panes').classList.contains('dockdown'), null, { timeout: 5000 });
ok(await page.$eval('#pane1', p => p.getBoundingClientRect().height < 60), '...a line tall');
await page.click('#pane1 [data-dtoggle]');
ok(await page.evaluate(() => dockUp && document.getElementById('panes').classList.contains('dockup')), '...and up again');

// A stale poll, one revision behind what this page already wrote, must
// not be adopted, or the tab just removed would come back.
const stale = await page.evaluate(() => {
  const before = tabs.map(t => t.id).join();
  adoptLayout({ rev: myRev - 1, tabs: [{id:'zz', kind:'term', arg:'shell', label:'x'}], panes:['zz', null], active: 0 });
  return tabs.map(t => t.id).join() === before && myRev >= 0;
});
ok(stale, 'a layout one revision behind is ignored');

// A save of the strip that fails is sent again by the next draw: the first
// send is stood in as one the controller never answered.
await page.waitForFunction(() => !savePending && !pushing, null, { timeout: 10000 });
const resent = await page.evaluate(async () => {
  const real = postJSON, sent = [], out = {};
  postJSON = (path, body, o) => {
    if (path !== '/api/layout') return real(path, body, o);
    sent.push((body?.tabs || []).length);
    return sent.length === 1 ? Promise.resolve({ error: 'the controller did not answer', unreached: true }) : real(path, body, o);
  };
  const had = new Set(tabs.map(t => t.id));
  try{
    (tabs.some(t => t.kind === 'help') ? openNotices : openHelp)();      // a tab more: a strip to save
    out.opened = tabs.find(t => !had.has(t.id))?.id || '';
    saveLayout(); clearTimeout(saveTimer);
    await pushLayout();
    out.failed = { pending: savePending, sent: sent.length };
    saveLayout();                                                        // the next draw
    out.again = savePending;
    clearTimeout(saveTimer);
    if (savePending) await pushLayout();
  }finally{ postJSON = real; }
  out.sent = sent;
  out.saved = !savePending && !pushing;
  if (out.opened) dropTab(out.opened);
  return out;
});
ok(resent.opened && resent.failed?.sent === 1 && !resent.failed.pending && resent.again && resent.sent.length === 2
   && resent.sent[1] === resent.sent[0] && resent.saved,
   `a save of the strip that fails is sent again by the next draw (${JSON.stringify(resent)})`);
await page.waitForFunction(() => !savePending && !pushing, null, { timeout: 10000 });

// Which tab is in front is this browser's own. A layout another
// browser wrote with a different tab in front still brings its tabs, and
// leaves this browser's front tab where it was; a reload keeps it; and a
// switch here writes nothing to the server.
// A page of this browser's in front, its tab saved, before the other
// browser's layout arrives.
await page.evaluate(() => openJobsTab());
await page.waitForFunction(() => !savePending && !pushing, null, { timeout: 10000 });   // the last push landed
const front = await page.evaluate(() => {
  const was = panes[0];
  const theirs = tabs.map(t => ({id:t.id, kind:t.kind, arg:t.arg, label:t.label}));
  theirs.push({id:'r131', kind:'jobs', arg:'', label:'theirs'});
  adoptLayout({ rev: myRev + 1, tabs: theirs, panes:[tabs[0].id, null], active: 0 });
  return { kept: panes[0] === was, added: tabs.some(t => t.id === 'r131'), was };
});
ok(front.kept && front.added, `a strip another browser wrote brings its new tab and leaves this browser's front tab alone (${JSON.stringify(front)})`);
await page.reload({ waitUntil: 'domcontentloaded' });
await ready(page);
const kept = await page.evaluate(() => panes[0]);
ok(kept === front.was, `...and a reload keeps this browser's front tab (${kept})`);
// The bare address come to afresh (typed, a bookmark, the app's icon) is
// Home's, whatever this browser had in front; an address that names a page
// still opens that page, and the reload above kept the front tab.
await section("the bare address is Home's", async () => {
  const base = page.url().replace(/#.*$/, '');
  await page.goto('about:blank');
  await page.goto(base, { waitUntil: 'domcontentloaded' });
  await ready(page);
  await page.waitForFunction(() => routeOf(tabOf(panes[0])) === '#/home', null, { timeout: 10000 }).catch(() => {});
  const came = await page.evaluate(() => ({ route: routeOf(tabOf(panes[0])), hash: location.hash }));
  ok(came.route === '#/home' && came.hash === '#/home', `the bare address, come to afresh, opens Home (${JSON.stringify(came)})`);
  await page.goto('about:blank');
  await page.goto(base + '#/jobs', { waitUntil: 'domcontentloaded' });
  await ready(page);
  await page.waitForFunction(() => routeOf(tabOf(panes[0])) === '#/jobs', null, { timeout: 10000 }).catch(() => {});
  const named = await page.evaluate(() => routeOf(tabOf(panes[0])));
  ok(named === '#/jobs', `...and an address that names a page opens that page (${named})`);
});
const quiet = await page.evaluate(async () => {
  const rev = myRev, other = tabs.find(t => t.id !== panes[0]).id;
  focusTab(other);
  await new Promise(r => setTimeout(r, 900));          // past the 400 ms save debounce
  return { rev, now: myRev, front: panes[active], other };
});
ok(quiet.now === quiet.rev && quiet.front === quiet.other, `...and switching tabs writes nothing to the server (rev ${quiet.rev} still ${quiet.now}, ${quiet.front} in front)`);

ok(page.errors.length === 0, `zero console errors${page.errors.length ? ': ' + page.errors.join(' | ') : ''}`);
await done(browser);
