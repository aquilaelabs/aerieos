#!/usr/bin/env node
// A phone's on-screen keyboard: the page is sized to it, on purpose. The
// viewport line asks the engine to size the page to the keyboard, the page
// keeps one measure of whether a keyboard is up (kbup on the root), the
// phone's bottom bar is put away while one is, the dock is the room between
// the header and the keyboard with its key row on the keyboard's edge, a
// terminal fits its rows once when the keyboard has settled, a field typed
// in is in view and a dialog's foot stays in reach. The keyboard here is the
// viewport made shorter while a field has the focus, which is what an engine
// that sizes the page to its keyboard does; a keyboard laid over the page
// (Safari's) is measured from a visual viewport stood in for the real one.
import { URL, launch, newPage, ok, done, ready, section, until, sleep, skip, ENGINE } from './lib.mjs';
import { readFileSync } from 'node:fs';

const browser = await launch();
const W = 393, TALL = 800, SHORT = 470;
const page = await newPage(browser, { viewport: { width: W, height: TALL }, hasTouch: true, isMobile: true });
await page.goto(URL);
await ready(page);
const coarse = await page.evaluate(() => matchMedia('(pointer: coarse)').matches);

await section('the page asks the engine to size it to the keyboard', async () => {
  const vp = await page.evaluate(() => document.querySelector('meta[name=viewport]').content);
  const reads = ENGINE !== 'webkit';
  ok(/interactive-widget=resizes-content/.test(vp) === reads,
     `the page's viewport line says so where the engine reads the key, and nowhere else (${vp})`);
  const term = readFileSync(new globalThis.URL('../terminal.html', import.meta.url), 'utf8');
  const line = (term.match(/<meta name="viewport"[^>]*>/) || [''])[0];
  ok(line && !/interactive-widget/.test(line) && /interactive-widget=resizes-content/.test(term),
     "a terminal in its own window asks the same way");
  ok(!page.errors.some(e => /interactive-widget/.test(e)), "no engine says it does not know the key");
  ok(await page.evaluate(() => !document.documentElement.classList.contains('kbup') && !document.documentElement.style.getPropertyValue('--kb')),
     'with no keyboard the page says nothing of one');
});

if (!coarse) skip('the keyboard up and down', `this engine's page does not report a finger for a pointer, and a window made shorter on a desk is not a keyboard (${ENGINE})`);
else {
  const state = () => page.evaluate(() => {
    const vis = e => !!e && e.getClientRects().length > 0 && getComputedStyle(e).display !== 'none';
    const rec = [...TERMS.values()].find(r => r.t.arg === 'sh:11:alpha' && r.term);
    const b = sel => { const e = document.querySelector(sel); return vis(e) ? e.getBoundingClientRect() : null; };
    const head = b('header'), keys = b('#mobar'), dock = b('#pane1'), tabs = b('#pane1 .dockline');
    return { up: document.documentElement.classList.contains('kbup'), kb: kbUp(), bar: vis(document.querySelector('.railbar')),
      head: head && [Math.round(head.top), Math.round(head.bottom)], tabsTop: tabs && Math.round(tabs.top), dockBottom: dock && Math.round(dock.bottom),
      keysBottom: keys && Math.round(keys.bottom), rows: rec?.term.rows, h: innerHeight, scrolled: scrollY, body: Math.round(document.body.getBoundingClientRect().height) };
  });

  await section("the dock's terminal with the keyboard up", async () => {
    await page.evaluate(() => { openTab({kind: 'term', arg: 'sh:11:alpha', label: 'typed'});
      panes[1] = tabs.find(t => t.arg === 'sh:11:alpha').id; dockUp = true; render(); });
    await page.waitForFunction(() => document.querySelector('#pane1 .slot.on.ownterm .xterm-screen'), null, { timeout: 20000 });
    await page.evaluate(() => [...TERMS.values()].find(r => r.t.arg === 'sh:11:alpha').term.focus());
    await sleep(400);
    const before = await state();
    ok(!before.up && before.bar && before.rows > 10, `before it, the bottom bar is there and the terminal has its rows (${JSON.stringify(before)})`);
    // When the terminal fits while the keyboard slides (each fit is a resize
    // sent to the program in it), and when each step of the slide reached the
    // page: a fit belongs to a keyboard at rest, so none follows a step
    // sooner than the page waits for the next one (page-shell.js, 140 ms),
    // and one follows the last. Counted against the gaps between steps, a
    // machine that stalled over the wait's end read as a rest the page never
    // saw (one fit, a gap of 195 ms), and two steps with a rest between read
    // as a fit on each step. A fit that changes nothing resizes nothing: a
    // step that reached the page late (300 ms after the one before it, under
    // a whole gate's load) found the terminal already fitted to the room the
    // fit before it had measured, and the rest after it read as no fit at
    // all. So the page's own fit at rest is counted too (termFitAll, which
    // kbSettled calls), resized or not.
    await page.evaluate(() => { const rec = [...TERMS.values()].find(r => r.t.arg === 'sh:11:alpha'); window.__fitAt = []; window.__steps = []; window.__fitAsked = [];
      const fitAll = window.termFitAll;
      window.termFitAll = function(...a){ window.__fitAsked.push(performance.now()); return fitAll.apply(this, a); };
      rec.term.onResize(() => { window.__fitAt.push(performance.now()); });
      (window.visualViewport || window).addEventListener('resize', () => window.__steps.push(performance.now())); });
    const rests = () => page.evaluate(() => { const s = window.__steps, f = window.__fitAt, asked = window.__fitAsked;
      const since = f.map(x => { const last = s.filter(y => y <= x).pop(); return last === undefined ? null : Math.round(x - last); });
      return { fits: f.length, steps: s.length, moving: since.filter(x => x !== null && x < 120).length,
               rested: f.concat(asked).some(x => x >= s[s.length - 1]), asked: asked.length,
               since, gaps: s.slice(1).map((x, i) => Math.round(x - s[i])) }; });
    // The keyboard rises: the page shorter by steps, as an engine slides it.
    for (const h of [720, 640, 560, SHORT]){ await page.setViewportSize({ width: W, height: h }); await sleep(30); }
    await until(async () => (await state()).up, 3000, 50);
    await sleep(500);
    const up = await state();
    ok(up.up && up.kb, `the page knows a keyboard is up (${JSON.stringify(up)})`);
    ok(!up.bar, "the phone's bottom bar is put away while typing");
    ok(up.head && up.head[0] === 0 && up.scrolled === 0, `the header stays at the top of the screen (${JSON.stringify(up.head)}, scrolled ${up.scrolled})`);
    ok(up.tabsTop !== null && up.tabsTop >= up.head[1] - 1 && up.tabsTop < 140, `the dock's tabs are under it, on the screen (${up.tabsTop})`);
    ok(up.keysBottom !== null && Math.abs(up.keysBottom - up.h) <= 2, `the key row sits on the keyboard's edge (${up.keysBottom} of ${up.h})`);
    ok(up.rows < before.rows && up.rows >= 5, `the terminal has the rows that fit the room (${before.rows} to ${up.rows})`);
    const rose = await rests();
    ok(rose.fits >= 1 && rose.fits <= rose.steps && rose.moving === 0 && rose.rested,
       `...fitted once each time the keyboard came to rest, not on each step of its slide (${JSON.stringify(rose)})`);
    // The keyboard goes: everything comes back.
    await page.evaluate(() => { window.__fitAt = []; window.__steps = []; window.__fitAsked = []; });
    for (const h of [560, 640, 720, TALL]){ await page.setViewportSize({ width: W, height: h }); await sleep(30); }
    await until(async () => !(await state()).up, 3000, 50);
    await sleep(500);
    const down = await state();
    ok(!down.up && down.bar && down.rows === before.rows, `with the keyboard gone the bar is back and the terminal has its rows again (${JSON.stringify(down)})`);
    const fell = await rests();
    ok(fell.fits >= 1 && fell.fits <= fell.steps && fell.moving === 0 && fell.rested, `fitted once at rest on the way back too (${JSON.stringify(fell)})`);
  });

  await section('a field in a dialog, and its foot', async () => {
    await page.evaluate(() => { dockUp = false; render(); openNotebook('alpha', 'roadmap'); });
    await page.waitForSelector('.nb #rmAdd, .nb [data-rmadd], .nb .nbview[data-view="roadmap"] button', { timeout: 15000 });
    // The header's search: a field at the top of the page.
    await page.focus('#jump');
    for (const h of [640, SHORT]){ await page.setViewportSize({ width: W, height: h }); await sleep(30); }
    await until(() => page.evaluate(() => kbUp()), 3000, 50);
    const top = await page.evaluate(() => { const r = document.activeElement.getBoundingClientRect(); return { in: r.top >= 0 && r.bottom <= innerHeight, bar: getComputedStyle(document.querySelector('.railbar')).display }; });
    ok(top.in && top.bar === 'none', `the header's search is on the screen with the keyboard up, the bottom bar away (${JSON.stringify(top)})`);
    await page.evaluate(() => document.activeElement.blur());
    await page.setViewportSize({ width: W, height: TALL });
    await until(() => page.evaluate(() => !kbUp()), 3000, 50);
    // A dialog with a foot: its field typed in, its buttons still in reach.
    // (the harness answers a question by itself: held off for this one, which is left open)
    await page.evaluate(() => { window.__heldAsk = window.__bbAsk; window.__bbAsk = null; window.__asked = askText('A name for it', { label: 'Name', verb: 'Save' }); });
    const dlg = await page.waitForSelector('.modal.askdlg input, .modal.askdlg textarea', { timeout: 5000 }).catch(() => null);
    if (!dlg){ skip('a dialog typed in with the keyboard up', 'the page has no dialog this suite could open by name'); }
    else {
      await dlg.focus();
      for (const h of [640, SHORT]){ await page.setViewportSize({ width: W, height: h }); await sleep(30); }
      await until(() => page.evaluate(() => kbUp()), 3000, 50);
      await sleep(400);
      const d = await page.evaluate(() => { const m = document.querySelector('.modal.askdlg'), f = document.activeElement.getBoundingClientRect();
        const foot = [...m.querySelectorAll('button')].filter(b => b.offsetParent).pop().getBoundingClientRect(), mr = m.getBoundingClientRect();
        return { modal: Math.round(mr.bottom), h: innerHeight, field: f.top >= 0 && f.bottom <= innerHeight, footReach: m.scrollHeight - m.clientHeight >= 0 && foot.bottom <= m.scrollHeight + mr.top + 1 }; });
      ok(d.modal <= d.h + 1, `the dialog ends at the keyboard's edge (${d.modal} of ${d.h})`);
      ok(d.field, 'the field typed in is on the screen');
      ok(d.footReach, "its foot is in the dialog's own reach");
      await page.keyboard.press('Escape');
      await page.setViewportSize({ width: W, height: TALL });
    }
    await page.evaluate(() => { window.__bbAsk = window.__heldAsk; });
  });
}

await section('a keyboard laid over the page is measured from the visual viewport', async () => {
  // An engine that does not size the page to its keyboard: the window keeps
  // its height and the visual viewport alone is shorter. Stood in for here.
  await page.evaluate(() => document.activeElement?.blur());
  await page.setViewportSize({ width: W, height: TALL });
  await sleep(500);
  const got = await page.evaluate(async () => {
    const real = window.visualViewport, root = document.documentElement;
    const fake = { height: innerHeight, scale: 1, offsetTop: 0, addEventListener(){} };
    Object.defineProperty(window, 'visualViewport', { configurable: true, get: () => fake });
    const mm = window.matchMedia;
    window.matchMedia = q => /pointer: coarse/.test(q) ? { matches: true } : mm.call(window, q);
    const inp = document.createElement('input'); inp.type = 'text'; inp.style.cssText = 'position:fixed;left:0;top:0;opacity:0';
    document.body.appendChild(inp);
    kbRead();
    inp.focus();
    fake.height = innerHeight - 320;
    kbRead();
    const up = { on: kbUp(), cls: root.classList.contains('kbup'), kb: root.style.getPropertyValue('--kb'), body: Math.round(document.body.getBoundingClientRect().height), h: innerHeight };
    fake.height = innerHeight;
    kbRead();
    const down = { on: kbUp(), kb: root.style.getPropertyValue('--kb'), body: Math.round(document.body.getBoundingClientRect().height) };
    inp.remove();
    window.matchMedia = mm;
    Object.defineProperty(window, 'visualViewport', { configurable: true, get: () => real });
    kbRead();
    return { up, down };
  });
  ok(got.up.on && got.up.cls && got.up.kb === '320px', `what it covers is the page's one measure (${JSON.stringify(got.up)})`);
  ok(got.up.body === got.up.h - 320, `the body gives up that much, so nothing is drawn under the keyboard (${got.up.body} of ${got.up.h})`);
  ok(!got.down.on && got.down.kb === '' && got.down.body === got.up.h, `and takes it back when the keyboard goes (${JSON.stringify(got.down)})`);
});

await done(browser);
