// Help on the rail: AerieOS's own docs read in
// the dashboard. The page lists them in docs/README.md's groups beside the
// article, opens a long one on its contents box, follows a link between docs
// in place with an address per doc, and searches them all as the bar's field
// is typed, a result opening its doc at its section.
import { URL, launch, newPage, ok, done, ready, api as get, section } from './lib.mjs';

// ---- the server's half ------------------------------------------------------
await section("the server's half", async () => {
  const idx = await get('/api/help');
  const names = (idx.groups || []).flatMap(g => g.docs.map(d => d.name));
  ok(idx.home === 'README' && idx.groups?.length >= 3 && names.includes('install') && names.includes('how-it-works'),
     `the docs are listed in README's groups (${(idx.groups || []).map(g => g.group).join(' / ')})`);
  const one = await get('/api/help?doc=install');
  ok(one.title && /# /.test(one.text || ''), `...one is read by its name (${one.title})`);
  const bad = await get('/api/help?doc=' + encodeURIComponent('../README'));
  ok(!!bad.error, `...and nothing else reaches the disk (${bad.error})`);
  const hits = await get('/api/help?q=' + encodeURIComponent('session token'));
  // The line as shown is cut at 240 characters, so it may have lost one of
  // the words the whole line held; each still shows one.
  ok(hits.results?.length > 0 && hits.results.every(r => r.doc && r.title && /session|token/i.test(r.text)),
     `a search finds the lines that say every word, each with its doc (${hits.results?.length})`);
});

const browser = await launch();
for (const [W, H] of [[1280, 900], [393, 852]]){
  const page = await newPage(browser, W < 900 ? { viewport: { width: W, height: H }, isMobile: true, hasTouch: true } : { viewport: { width: W, height: H } });
  await page.goto(URL);
  await ready(page);
  const at = W < 900 ? 'on a phone' : 'at a desk';
  // On the rail at a desk, under More on a phone.
  const where = await page.evaluate(() => [...document.querySelectorAll('#rail [data-rail="help"], #railmore [data-rail="help"]')].length);
  ok(where > 0, `${at}: Help is on the rail${W < 900 ? ", under More" : ""}`);
  await page.evaluate(() => railGo('help'));
  await page.waitForSelector('.helptab .wkarticle .wkpage', { timeout: 15000 });
  const land = await page.evaluate(() => ({ hash: location.hash, title: document.querySelector('.helptab .wktitle')?.textContent,
    nav: document.querySelectorAll('.helptab .wknav a[data-page]').length, pick: document.querySelectorAll('#helpPick option').length,
    bar: [...document.querySelectorAll('#pane0 > .bar .subnav button')].map(b => b.textContent) }));
  ok(land.hash === '#/help' && land.title && land.pick > 5 && (W < 900 || land.nav > 5) && land.bar.join() === 'Help',
     `${at}: it opens on the docs' index, every doc listed beside it or in its picker (${JSON.stringify(land)})`);
  // The page by its tool's name, #/help/help, is its front page, never a doc called help.
  if (W >= 900){
    await page.evaluate(() => { location.hash = '#/help/help'; });
    await page.waitForFunction(() => location.hash === '#/help' && document.querySelector('.helptab .wkarticle .wkpage'), null, { timeout: 10000 }).catch(() => {});
    const self = await page.evaluate(() => ({ hash: location.hash, bad: /no doc called/.test(document.querySelector('.helptab')?.textContent || '') }));
    ok(self.hash === '#/help' && !self.bad, `${at}: #/help/help opens Help's front page (${JSON.stringify(self)})`);
  }
  // A link between docs opens the other one here, with its own address.
  await page.click('.helptab .wkpage a.wklink[data-page="install"]');
  await page.waitForFunction(() => location.hash === '#/help/install' && document.querySelector('.helptab .wkarticle[data-name="install"] .wktoc'), null, { timeout: 10000 });
  ok(true, `${at}: a link to another doc opens it in place, at #/help/install, on its contents box`);
  // The contents box scrolls to its section.
  const before = await page.evaluate(() => document.querySelector('.doc.on').scrollTop);
  await page.click('.helptab .wktoc li:nth-child(4) a');
  // Scrolled, and the smooth scroll at rest: the same place two frames apart.
  await page.waitForFunction(b => { const d = document.querySelector('.doc.on'), a = d.scrollTop;
    return a > b && new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(d.scrollTop === a)))); },
    before, { timeout: 10000 }).catch(() => {});
  ok(await page.evaluate(b => document.querySelector('.doc.on').scrollTop > b, before), `${at}: a line of the contents scrolls to its section`);
  // The search, as it is typed: results in the article's place, a result
  // opening its doc at its section.
  await page.fill('#helpQ', 'session token');
  await page.waitForSelector('.helptab .helphit', { timeout: 10000 });
  const res = await page.evaluate(() => ({ n: document.querySelectorAll('.helphit').length, mark: document.querySelectorAll('.helphit mark').length }));
  ok(res.n > 0 && res.mark > 0, `${at}: searching shows the lines found, the words marked (${JSON.stringify(res)})`);
  const target = await page.$eval('.helphit[data-anchor]:not([data-anchor=""])', b => b.dataset.hit);
  await page.click('.helphit[data-anchor]:not([data-anchor=""])');
  await page.waitForFunction(t => location.hash.startsWith('#/help') && document.querySelector(`.helptab .wkarticle[data-name="${t}"]`), target, { timeout: 10000 });
  ok(await page.$eval('#helpQ', q => q.value === '') && !(await page.$('.helphit')), `${at}: a result opens its doc and the search clears`);
  // Back walks the docs read.
  await page.goBack();
  await page.waitForFunction(() => location.hash === '#/help/install' || location.hash === '#/help', null, { timeout: 10000 });
  ok(true, `${at}: Back returns to the doc before (${await page.evaluate(() => location.hash)})`);
  // An address naming a section opens its doc there (#/help/DOC/SECTION):
  // the doctor's install key warning links to its fix.
  await page.evaluate(() => { location.hash = '#/help/reference/the-install-key'; });
  const sect = await page.waitForFunction(() => {
    const h = [...document.querySelectorAll('.helptab .wkarticle[data-name="reference"] .wkpage :is(h2, h3, h4)')].find(x => /The install key/.test(x.textContent));
    if (!h) return null;
    let sc = h.parentElement; while (sc && !(sc.scrollHeight > sc.clientHeight && /(auto|scroll)/.test(getComputedStyle(sc).overflowY))) sc = sc.parentElement;
    const top = h.getBoundingClientRect().top - (sc ? sc.getBoundingClientRect().top : 0);
    return top >= -2 && top < 120 ? Math.round(top) : null;
  }, null, { timeout: 10000 }).then(h => h.jsonValue()).catch(() => null);
  ok(sect !== null, `${at}: an address naming a section opens its doc at it (#/help/reference/the-install-key, ${sect}px from the top)`);
  // A table with an empty head (| | |) draws no blank first row, and its
  // first column's words are never broken inside ('Playwrig ht').
  await page.evaluate(() => { location.hash = '#/help/how-it-works'; });
  await page.waitForFunction(() => [...document.querySelectorAll('.helptab .wkarticle[data-name="how-it-works"] .wkpage table')]
    .some(t => /Playwright/.test(t.textContent)), null, { timeout: 10000 });
  const tbl = await page.evaluate(() => {
    const t = [...document.querySelectorAll('.helptab .wkpage table')].find(x => /Playwright/.test(x.textContent));
    // A one-word label on one line: its text box is one rect wide.
    const split = [...t.querySelectorAll('tbody tr > td:first-child strong')]
      .filter(s => !/\s/.test(s.textContent.trim()) && s.getClientRects().length > 1).map(s => s.textContent);
    return { head: !!t.querySelector('thead'), split };
  });
  ok(!tbl.head && !tbl.split.length, `${at}: a table with an empty head has none, and no word of its first column breaks (${JSON.stringify(tbl)})`);
  // A doc's read that fails is said in its place and never kept as the doc:
  // opened again it is read again. A search that is not answered leaves what
  // was found on show.
  const again = await page.evaluate(async () => {
    const real = getJSON, away = { error: 'the controller did not answer', unreached: true };
    const out = {};
    delete helpDocs.install;
    getJSON = (path, o) => path === '/api/help?doc=install' || path.startsWith('/api/help?q=') ? Promise.resolve(away) : real(path, o);
    try{
      await helpRead('install');
      out.said = helpDocs.install?.error || '';
      const was = helpHits = [{ doc: 'install', title: 'Install', heading: '', anchor: '', text: 'a line found before' }];
      helpQ = 'session token';
      await helpSearch();
      out.hitsKept = helpHits === was;
    }finally{ getJSON = real; helpQ = ''; helpHits = null; }
    await helpRead('install');
    out.read = !!helpDocs.install?.text;
    readMoved('help'); drawPanes();
    return out;
  });
  ok(again.said === 'the controller did not answer' && again.read,
     `${at}: a doc whose read failed says so and is read again when it is opened again (${JSON.stringify(again)})`);
  ok(again.hitsKept, `${at}: a search that is not answered leaves what was found on show`);
  // A More menu left open on a page that is left holds nothing: only a
  // menu on show counts, and a change of address shuts whichever is open.
  const menu = await page.evaluate(() => {
    const make = into => { const d = document.createElement('div');
      d.innerHTML = '<span class="more"><button type="button" aria-expanded="true">More</button><div class="actmenu"><button type="button">One</button></div></span>';
      into.append(d); return d; };
    const leftPage = document.createElement('div');
    leftPage.className = 'doc';
    document.querySelector('#pane0 .stack').append(leftPage);
    make(leftPage);
    const out = { left: !!openPopup(), holds: menuHolds(null) };
    leftPage.remove();
    window.__suiteMenu = make(document.body);
    out.open = openPopup() === window.__suiteMenu.querySelector('.actmenu');
    return out;
  });
  await page.evaluate(() => { location.hash = location.hash === '#/help/install' ? '#/help' : '#/help/install'; });
  const shut = await page.waitForFunction(() => window.__suiteMenu.querySelector('.actmenu').hidden, null, { timeout: 10000 }).then(() => true, () => false);
  await page.evaluate(() => { window.__suiteMenu.remove(); delete window.__suiteMenu; });
  ok(!menu.left && !menu.holds && menu.open, `${at}: a More menu open on a page that was left holds no poll and no draw, while one on show does (${JSON.stringify(menu)})`);
  ok(shut, `${at}: ...and a change of address shuts a More menu left open`);
  ok(page.errors.length === 0, `${at}: zero console errors (${page.errors.join(' | ').slice(0, 200)})`);
  await page.close();
}
await done(browser);
