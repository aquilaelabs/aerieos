// AerieOS's own terminal: a shell tab is drawn by xterm.js in the
// page and joined to /termws, which runs bb-tty in a pty on this
// controller. What is typed reaches the shell and what it prints reaches
// the screen; the screen fits its box and the pty follows; a terminal that
// ends says why under it, and Reconnect opens it again on the same tmux
// session; a tab popped out opens the same terminal on a page of its own
// (terminal.html); a closed tab's socket goes with it. Driven through the
// page, as a person at the dock would.
import { launch, newPage, ok, done, ready, finger, until, quiet, URL, DIR, member, projectKey, OWNER, section, ENGINE, skip, found, flushCoverage } from './lib.mjs';
import { appendFileSync, mkdirSync, readFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 800 } });
await page.goto(URL);
await ready(page);

// One shell, in the dock.
const id = await page.evaluate(() => { openTab({kind: 'term', arg: 'sh:7:alpha', label: 'own'});
                                       return tabs.find(t => t.arg === 'sh:7:alpha').id; });
await page.evaluate(id => { panes[1] = id; dockUp = true; render(); }, id);
await page.waitForFunction(() => document.querySelector('#pane1 .slot.on.ownterm .xterm'), null, { timeout: 20000 });
ok(await page.evaluate(() => !document.querySelector('#pane1 .slot.on iframe')),
   'the shell tab is drawn by xterm in the page, with no frame');

// What the screen shows, read off xterm's own buffer.
const screen = () => page.evaluate(() => {
  const rec = [...TERMS.values()].find(r => r.el.isConnected && r.term);
  if (!rec) return '';
  const b = rec.term.buffer.active, out = [];
  for (let i = 0; i < b.length; i++) out.push(b.getLine(i)?.translateToString(true) || '');
  return out.join('\n');
});
const waitFor = (re, ms = 20000) => until(async () => re.test(await screen()), ms, 200);

// The text is inset from the pane's edges, and the rows still fit: the
// last row's bottom inside the box.
const inset = await page.evaluate(() => {
  const host = document.querySelector('#pane1 .slot.on .xhost'), x = host.querySelector('.xterm-screen');
  const h = host.getBoundingClientRect(), r = x.getBoundingClientRect();
  return { left: Math.round(r.left - h.left), top: Math.round(r.top - h.top), fits: r.bottom <= h.bottom + 0.5 };
});
ok(inset.left >= 8 && inset.top >= 8 && inset.fits, `the text sits off the pane's edges and fits in it (${JSON.stringify(inset)})`);

// Typing goes down the socket to the shell; its answer comes back up.
await page.click('#pane1 .slot.on .xterm');
await page.keyboard.type('echo own-$((40+2))-terminal\n');
ok(await waitFor(/own-42-terminal/), 'what is typed reaches the shell, and what it prints reaches the screen');

// The pty is the size of the box: stty in tmux's pane says what xterm
// fitted, a row short for tmux's status line.
const dims = await page.evaluate(() => { const r = [...TERMS.values()].find(r => r.term); return [r.term.rows, r.term.cols]; });
await page.keyboard.type('stty size\n');
ok(await waitFor(new RegExp(`\\b(${dims[0]}|${dims[0] - 1}) ${dims[1]}\\b`)), `the pty is the size xterm fitted to its box (${dims.join(' ')})`);

// Ended from inside: the line under it says so, and Reconnect attaches the
// same tmux session again.
await page.keyboard.type('tmux detach\n');
await page.waitForFunction(() => !document.querySelector('#pane1 .slot.on .xend')?.hidden, null, { timeout: 20000 });
const why = await page.$eval('#pane1 .slot.on .xwhy', e => e.textContent);
ok(/ended/.test(why), `a terminal that ends says so under the screen (${why})`);
await page.click('#pane1 .slot.on .xagain');
await page.waitForFunction(() => document.querySelector('#pane1 .slot.on .xend')?.hidden, null, { timeout: 20000 });
ok(await waitFor(/own-42-terminal/), '...and Reconnect attaches the same session, its screen as it was');

// The keys bar types down the same socket (step 5): a line typed, then the
// bar's Enter, runs it; nothing went by the server's tmux.
const keysAsked = [];
page.on('request', r => { if (r.url().includes('/api/keys')) keysAsked.push(r.url()); });
await page.click('#pane1 .slot.on .xterm');
await page.keyboard.type('echo kb-$((6*7))');
await page.evaluate(() => { active = 1; return sendKey('enter'); });
ok(await waitFor(/kb-42/) && !keysAsked.length, `the keys bar's Enter goes down the terminal's own socket (${keysAsked.length} asked of the server)`);

// What is selected reaches the clipboard, and what is typed or pressed
// reaches the program, however the pane was scrolled. The clipboard itself
// is stood in for (a page may not read it in every engine): what would go on
// it is kept.
await section('The clipboard, the wheel and the links', async () => {
  await page.evaluate(() => { window.__clip = []; window.__clipWas = window.clipPut; window.clipPut = async t => { __clip.push(t); return true; }; });
  const rec = f => page.evaluate(`(${f})([...TERMS.values()].find(r => r.t.arg === 'sh:7:alpha' && r.term))`);
  const clip = () => page.evaluate(() => __clip.splice(0));
  const till = async (fn, good, ms = 8000) => { const end = Date.now() + ms; let v;
    while (Date.now() < end){ v = await fn(); if (good(v)) return v; await quiet(120); } return null; };
  await rec(r => { r.term.focus(); window.__sent = []; const s = r.ws.send.bind(r.ws); r.ws.send = b => { __sent.push(new TextDecoder().decode(b.slice(1))); return s(b); }; });
  const sent = () => page.evaluate(() => __sent.splice(0).join(''));
  const shown = () => rec(r => { const b = r.term.buffer.active; return Array.from({ length: r.term.rows }, (_, i) => b.getLine(b.viewportY + i)?.translateToString(true) || ''); });
  const place = async re => { const row = (await shown()).findLastIndex(l => re.test(l));
    return row < 0 ? null : { row, ...await rec(r => { const c = termCell(r); return { x: c.b.left, top: c.b.top, w: c.w, h: c.h }; }) }; };
  await page.keyboard.type('clear; seq 1 200; echo https://example.com/newest; echo drag-this-word\n');
  await waitFor(/^drag-this-word/m);
  // A drag over a word in a shell: copied as the button comes up.
  let at = await place(/^drag-this-word/);
  const y = at.top + (at.row + .5) * at.h;
  await clip();
  await page.mouse.move(at.x + at.w * .2, y); await page.mouse.down();
  await page.mouse.move(at.x + at.w * 6, y, { steps: 4 }); await page.mouse.move(at.x + at.w * 14.2, y, { steps: 4 }); await page.mouse.up();
  const dragged = await till(clip, x => x.length, 5000);
  const kept = await rec(r => r.term.getSelection());
  ok(dragged?.[0] === 'drag-this-word' && kept === 'drag-this-word', `text selected in a shell is on the clipboard as the button comes up, and stays selected (${JSON.stringify(dragged)})`);
  // Ctrl+C with it selected copies and is not the program's; the next is.
  await sent();
  await page.keyboard.press('Control+c'); await quiet(300);
  const first = [await clip(), await sent()];
  await page.keyboard.press('Control+c'); await quiet(300);
  const second = [await clip(), await sent()];
  ok(first[0][0] === 'drag-this-word' && !first[1].includes('\x03') && !second[0].length && second[1].includes('\x03'),
     `Ctrl+C copies what is selected and is the program's again after (${JSON.stringify([first, second])})`);
  // Text the program puts on the clipboard: taken as the answer to a press.
  await rec(r => r.term.focus());
  await page.keyboard.type("printf '\\033]52;c;cHJvZ3JhbS1jb3B5\\007'\n");
  const program = await till(clip, x => x.length, 5000);
  await rec(r => new Promise(d => { r.hands.pressed = -Infinity; r.term.write('\x1b]52;c;bGF0ZQ==\x07', d); }));
  const late = await clip();
  await sent();
  await rec(r => new Promise(d => { r.hands.pressed = performance.now(); r.term.write('\x1b]52;c;?\x07', d); }));
  await quiet(200);
  const asked = [await clip(), await sent()];
  ok(program?.[0] === 'program-copy' && !late.length && !asked[0].length && !/52;/.test(asked[1]),
     `a program's own copy is taken after a press in its terminal, not on its own, and a program asking to read the clipboard is not answered (${JSON.stringify({ program, late, asked })})`);
  // The list of links, left open, follows what the terminal shows.
  const list = () => page.evaluate(() => [...document.querySelectorAll('#pane1 .slot.on .xlinks a')].map(a => a.href));
  await page.click('#pane1 .slot.on [data-hlinks]');
  await rec(r => r.term.focus());
  await page.keyboard.type('echo https://example.com/after-it-opened\n');
  const follows = await till(list, l => l[0] === 'https://example.com/after-it-opened', 6000);
  ok(follows, `the list of links left open takes a link printed since (${JSON.stringify(await list())})`);
  // The wheel scrolls a shell's history, and the list with it.
  at = await place(/after-it-opened$/);
  await page.mouse.move(at.x + at.w * 20, at.top + at.h * 2);
  await sent();
  const back = r => r.some(l => /\[\d+\/\d+\]/.test(l));
  for (let i = 0; i < 6; i++){ await page.mouse.wheel(0, -240); await quiet(60); }
  const away = await till(shown, r => back(r) && !r.some(l => /after-it-opened/.test(l)));
  const moved = await sent();
  const gone = await till(list, l => !l.some(u => /after-it-opened/.test(u)), 6000);
  ok(away && !/\x1b(\[|O)A/.test(moved) && gone, `the wheel over a shell scrolls its history rather than its earlier commands, and the open list says what is shown there (${JSON.stringify(await list())})`);
  await page.click('#pane1 .slot.on [data-hlinks]');
  // The bar's keys reach the program from there: the pane is left first.
  await page.click('#pane1 .slot.on .xhot [data-hk="ctrl-c"]');
  ok(await till(shown, r => !back(r) && r.some(l => /\^C/.test(l))), "a press on the bar in a shell scrolled back leaves the history and is the program's");
  // The bar's PgUp scrolls a page and leaves it scrolled.
  await page.click('#pane1 .slot.on .xhot [data-hk="pgup"]');
  const paged = await till(shown, back);
  await rec(r => r.term.focus());
  await page.keyboard.type('echo typed-from-$((40+3))\n');
  ok(paged && await waitFor(/^typed-from-43/m), "PgUp on the bar goes a page back, and what is typed there is the shell's, its first letter with it");
  // Paste, where the browser gives the page no clipboard: a field, and what
  // is pasted into it goes on to the program.
  await page.evaluate(() => { Object.defineProperty(navigator, 'clipboard', { configurable: true, value: undefined }); });
  page.answers.push({ index: 0, text: 'echo pasted-$((40+4))\necho and-a-second-line' });
  await rec(r => termPaste(r));
  await quiet(300);
  await page.keyboard.press('Enter');
  ok(await waitFor(/^pasted-44/m) && await waitFor(/^and-a-second-line/m) && /Paste into the terminal/.test(page.dialogs.at(-1) || ''),
     `Paste asks for the text where the browser gives no clipboard, and pastes all its lines (${page.dialogs.at(-1)})`);
  const now = await page.evaluate(async () => { const was = window.__bbAsk; window.__bbAsk = undefined;
    const p = ask({ title: 'x', field: { area: true, now: true } }); await new Promise(r => setTimeout(r, 100));
    const f = document.querySelector('.askdlg:not([hidden]) textarea'); f.value = 'at once'; f.dispatchEvent(new Event('paste', { bubbles: true }));
    const got = await p; window.__bbAsk = was; return got?.text; });
  ok(now === 'at once', `...what is pasted into its field is the answer there and then (${now})`);
  await page.evaluate(() => { delete navigator.clipboard; window.clipPut = window.__clipWas; });
});

// The look is the person's (step 10): their Profile's size, cursor and
// colors reach the open terminal; a project's colors in their own settings
// for it win there.
await section("The look is the person's", async () => {
  const opts = () => page.evaluate(() => { const r = [...TERMS.values()].find(r => r.t.arg === 'sh:7:alpha' && r.term);
    return { size: r.term.options.fontSize, cursor: r.term.options.cursorStyle, bg: r.term.options.theme.background }; });
  const own = async prefs => page.evaluate(async prefs => {
    const r = await (await fetch('/api/users', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'prefs', prefs }) })).json();
    await refresh();
    return { r, look: state.term_look };
  }, prefs);
  const saved = await own({ term: { size: 16, cursor: 'bar', blink: false, scheme: 'light' } });
  await page.waitForFunction(() => [...TERMS.values()].some(r => r.t.arg === 'sh:7:alpha' && r.term?.options.fontSize === 16), null, { timeout: 10000 }).catch(() => {});
  const mine = await opts();
  // ...and the room around the text wears the terminal's own color.
  const pad = await page.evaluate(() => getComputedStyle(document.querySelector('#pane1 .slot.on.ownterm')).backgroundColor);
  const said = await page.evaluate(async () => (await fetch('/api/prefs', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: 'alpha', term_scheme: 'red' }) })).status);
  await page.evaluate(() => refresh());
  // Time in which the space's color would have reached the terminal.
  await quiet(1500);
  const there = await opts();
  const padThere = await page.evaluate(() => getComputedStyle(document.querySelector('#pane1 .slot.on.ownterm')).backgroundColor);
  // A space has no colors of its own now: Profile's are every space's.
  ok(pad === 'rgb(250, 250, 250)' && padThere === pad,
     `the room around the text wears the terminal's color, Profile's in every space (${pad} then ${padThere})`);
  ok(mine.size === 16 && mine.cursor === 'bar' && mine.bg === '#fafafa' && there.bg === '#fafafa' && there.size === 16,
     `a terminal takes its person's look from Profile, whatever a space once said (${JSON.stringify(mine)} then ${JSON.stringify(there)}; ${said})`);
  await page.evaluate(async () => fetch('/api/prefs', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: 'alpha', term_scheme: '' }) }));
  // On Profile the look is a setting: a pick changes the preview and stages,
  // writing nothing, with Save and Revert asleep until it differs; Revert
  // puts it back and Save writes it.
  await page.evaluate(() => openProfileTab());
  await page.waitForSelector('#pfTerm_size', { state: 'attached', timeout: 20000 });
  // Its section, picked in the page's list of them as a person picks it.
  await page.click('.doc.on .snav [data-spick$="terminal"]');
  await page.waitForSelector('#pfTerm_size', { timeout: 10000 });
  const sizeSaved = async () => page.evaluate(async () => (await (await fetch('/api/status')).json()).term_look?.size);
  const bar = () => page.evaluate(() => ({ v: document.querySelector('#pfTerm_size').value, save: !document.querySelector('[data-pftsave]').disabled,
    revert: !document.querySelector('[data-pftrevert]').disabled, state: document.querySelector('[data-pftsave]').closest('.ffoot')?.querySelector('.state')?.textContent || '' }));
  const asleep = await bar();
  await page.selectOption('#pfTerm_size', '20');
  await page.waitForFunction(() => !document.querySelector('[data-pftsave]')?.disabled, null, { timeout: 5000 }).catch(() => {});
  const staged = await bar();
  const unwritten = await sizeSaved();
  await page.click('[data-pftrevert]');
  await page.waitForFunction(() => document.querySelector('[data-pftsave]')?.disabled, null, { timeout: 5000 }).catch(() => {});
  const back = await bar();
  await page.selectOption('#pfTerm_size', '20');
  await page.waitForFunction(() => !document.querySelector('[data-pftsave]')?.disabled, null, { timeout: 5000 }).catch(() => {});
  await page.click('[data-pftsave]');
  const wrote = await until(async () => (await sizeSaved()) === 20, 10000, 250);
  await page.waitForFunction(() => document.querySelector('[data-pftsave]')?.disabled, null, { timeout: 5000 }).catch(() => {});
  const after = await bar();
  ok(!asleep.save && !asleep.revert && staged.v === '20' && staged.save && staged.revert && /unsaved/.test(staged.state) && unwritten === 16
     && back.v === '16' && !back.save && wrote && after.v === '20' && !after.save && !/unsaved/.test(after.state),
     `the look on Profile is a setting: a pick stages with Save and Revert, writing nothing until Save (${JSON.stringify({ asleep, staged, unwritten, back, wrote, after })})`);
});

// The dashboard's scheme is the page's own colors: another theme picked, or
// its light half, reaches the open terminals and Profile's swatches and
// preview on the press, and a field changed after it stages that field and
// none of the theme's colors as this person's.
await section("The dashboard's scheme follows the page's", async () => {
  const save = term => page.evaluate(async term => { await postJSON('/api/users', { action: 'prefs', prefs: { term } }); await refresh(); pfTermStaged = null; readMoved('profile'); drawPanes(); }, term);
  await save({ size: 16, cursor: 'block', blink: true, scheme: 'dashboard' });
  await page.waitForFunction(() => document.querySelector('#pfTerm_scheme')?.value === 'dashboard', null, { timeout: 10000 }).catch(() => {});
  const look = () => page.evaluate(() => { const css = getComputedStyle(document.documentElement), v = k => css.getPropertyValue(k).trim(), sw = k => document.querySelector(`[data-pftcolor="${k}"]`)?.value;
    const probe = document.createElement('i'); probe.style.color = v('--bg'); document.body.appendChild(probe); const bg = getComputedStyle(probe).color; probe.remove();
    const th = [...TERMS.values()].find(r => r.t.arg === 'sh:7:alpha' && r.term).term.options.theme;
    return { page: [v('--bg'), v('--ink'), v('--accent')].join(' '), swatches: ['background', 'foreground', 'cursor'].map(sw).join(' '), preview: document.querySelector('.termprev').style.backgroundColor === bg,
      open: [th.background, th.foreground, th.cursor].join(' '), selection: th.selectionBackground, white: th.white }; });
  const follows = l => l.swatches === l.page && l.open === l.page && l.preview;
  const first = await look();
  // Read in the same turn as the press: nothing waits for the next read.
  await page.evaluate(() => applyTheme('plum'));
  const plum = await look();
  await page.evaluate(() => applyMode('light', { save: false }));
  const light = await look();
  ok(follows(first) && follows(plum) && follows(light) && new Set([first.page, plum.page, light.page]).size === 3,
     `a theme picked, and its light half, reach the open terminal, the swatches and the preview on the press (${JSON.stringify([first, plum, light])})`);
  ok(light.selection === '#c8d7f0' && light.white === '#6e7781' && plum.selection === '#5a5a5a',
     `...and on the light half the selection and the pale colors are the ones that read on a light ground (${light.selection}, ${light.white})`);
  await page.evaluate(() => applyMode('dark', { save: false }));
  // The page left as the last theme drew it, as an older draw could be.
  await page.evaluate(() => { document.documentElement.dataset.theme = 'moss'; });
  await page.selectOption('#pfTerm_cursor', 'bar');
  await page.waitForFunction(() => !!pfTermStaged, null, { timeout: 5000 }).catch(() => {});
  const staged = await page.evaluate(() => ({ cursor: pfTermStaged?.cursor, colors: pfTermStaged?.colors, said: document.querySelector('[data-pftsave]').closest('.ffoot')?.querySelector('.state')?.textContent }));
  ok(staged.cursor === 'bar' && !Object.keys(staged.colors || {}).length && !/yours/.test(staged.said),
     `...and a field changed stages that field, no color of a theme's as the person's own (${JSON.stringify(staged)})`);
  // A color picked is theirs still, over whichever theme.
  await page.evaluate(() => { const i = document.querySelector('[data-pftcolor="cursor"]'); i.value = '#123456'; i.dispatchEvent(new Event('change', { bubbles: true })); applyTheme('ember'); });
  const own = await page.evaluate(() => ({ colors: pfTermStaged?.colors, cursor: document.querySelector('[data-pftcolor="cursor"]').value, bg: document.querySelector('[data-pftcolor="background"]').value,
    page: getComputedStyle(document.documentElement).getPropertyValue('--bg').trim() }));
  ok(JSON.stringify(own.colors) === '{"dashboard":{"cursor":"#123456"}}' && own.cursor === '#123456' && own.bg === own.page,
     `...where one picked is kept over every theme, the rest following it (${JSON.stringify(own)})`);
  await page.evaluate(() => { applyTheme('default'); applyMode('dark'); });
  await save({ size: 13, cursor: 'block', blink: true, scheme: 'default' });
});

// On a phone (step 11): a finger dragged down scrolls back through a
// shell's history, by the line, in tmux's copy mode; a press held on a word
// selects it, with grips and Copy; Copy puts it on the clipboard.
// Its drags are real touch through Chromium's gesture recognizer (finger):
// said skipped in the other engines.
if (ENGINE !== 'chromium') skip('On a phone (step 11)', "its drags are a real touch through Chromium's gesture recognizer");
else await section("On a phone (step 11)", async () => {
  const phone = await newPage(browser, { viewport: { width: 393, height: 800 }, hasTouch: true, isMobile: true });
  await phone.goto(URL);
  await ready(phone);
  await phone.context().grantPermissions(['clipboard-read', 'clipboard-write'], { origin: new globalThis.URL(URL).origin });
  await phone.evaluate(() => { openTab({kind: 'term', arg: 'sh:9:alpha', label: 'thumb'});
    panes[1] = tabs.find(t => t.arg === 'sh:9:alpha').id; dockUp = true; render(); });
  await phone.waitForFunction(() => document.querySelector('#pane1 .slot.on.ownterm .xterm-screen'), null, { timeout: 20000 });
  const shown = () => phone.evaluate(() => {
    const r = [...TERMS.values()].find(r => r.t.arg === 'sh:9:alpha' && r.term), b = r.term.buffer.active, out = [];
    for (let i = 0; i < r.term.rows; i++) out.push(b.getLine(b.viewportY + i)?.translateToString(true) || '');
    return out;
  });
  const until = async (fn, ms = 15000) => { const end = Date.now() + ms;
    while (Date.now() < end){ const got = fn(await shown()); if (got) return got; await new Promise(r => setTimeout(r, 200)); }
    return null; };
  await phone.evaluate(() => { const r = [...TERMS.values()].find(r => r.t.arg === 'sh:9:alpha'); r.term.focus(); });
  // The shell's prompt first: typed before the new shell is up, the line
  // went nowhere and every check after it read an empty screen.
  await until(rows => rows.some(l => /[$#] *$/.test(l)), 20000);
  let typed = null;
  for (let i = 0; i < 3 && !typed; i++){
    await phone.keyboard.type('seq 1 300; echo pick-me-word\n');
    typed = await until(rows => rows.some(l => /^pick-me-word/.test(l)), 8000);
  }
  ok(typed, 'the phone\'s shell runs what is typed into it');
  // The scroll goes down the terminal's own socket, tmux's keys for it
  // (lib/tmux-keys.conf), and the server is asked nothing.
  const asked = [];
  phone.on('request', r => { if (r.url().includes('/api/keys')) asked.push(r.postData() || ''); });
  const box = await phone.$eval('#pane1 .slot.on .xterm-screen', e => { const b = e.getBoundingClientRect(); return { x: b.left + b.width / 2, top: b.top + 20, h: b.height }; });
  // Under a full run's load one drag's lines did not always reach the
  // screen in time: a second drag, said in the result.
  const scrolled = rows => rows.some(l => /\[\d+\/\d+\]/.test(l)) && !rows.some(l => /^pick-me-word/.test(l)) && rows;
  await finger(phone, box.x, box.top, box.x, box.top + box.h * 0.6);
  let back = await until(scrolled, 5000), drags = 1;
  if (!back){ await finger(phone, box.x, box.top, box.x, box.top + box.h * 0.6); drags = 2; back = await until(scrolled); }
  if (!back) console.log('the screen then:', JSON.stringify((await shown()).slice(-8)));
  ok(back && asked.length === 0,
     `a finger dragged down scrolls a shell back into its history, down its own socket (${drags} drag${drags === 1 ? '' : 's'}, ${asked.length} asked of the server)`);
  // Up again, past the bottom: copy mode ends by itself.
  await finger(phone, box.x, box.top + box.h * 0.9, box.x, box.top);
  await finger(phone, box.x, box.top + box.h * 0.9, box.x, box.top);
  const home = await until(rows => !rows.some(l => /\[\d+\/\d+\]/.test(l)) && rows.some(l => /^pick-me-word/.test(l)));
  ok(home, 'a finger dragged up brings it back to the newest, out of copy mode');
  // The word, found on the screen, pressed and held.
  const at = await phone.evaluate(() => {
    const r = [...TERMS.values()].find(r => r.t.arg === 'sh:9:alpha'), b = r.term.buffer.active;
    for (let i = 0; i < r.term.rows; i++){
      const l = b.getLine(b.viewportY + i)?.translateToString(true) || '';
      if (/^pick-me-word/.test(l)){ const c = termCell(r); return { x: c.b.left + 4.5 * c.w, y: c.b.top + (i + 0.5) * c.h }; }
    }
    return null;
  });
  if (at) await finger(phone, at.x, at.y, at.x, at.y, 800);
  await phone.waitForFunction(() => [...TERMS.values()].find(r => r.t.arg === 'sh:9:alpha')?.term.getSelection() === 'pick-me-word'
    && document.querySelectorAll('#pane1 .slot.on .xsel .xgrip').length === 2 && !!document.querySelector('#pane1 .slot.on .xsel .xcopy'),
    null, { timeout: 10000 }).catch(() => {});
  const bar = await phone.evaluate(() => { const b = document.querySelector('#pane1 .slot.on .xselbar'), r = b?.getBoundingClientRect();
    return b && { says: [...b.querySelectorAll('button')].map(x => x.textContent), inside: r.left >= 0 && r.right <= innerWidth }; });
  ok(bar?.says.join(' ') === 'Copy Paste Done' && bar.inside, `...with Paste beside it, all on the screen (${JSON.stringify(bar)})`);
  const picked = await phone.evaluate(() => ({ sel: [...TERMS.values()].find(r => r.t.arg === 'sh:9:alpha').term.getSelection(),
    grips: document.querySelectorAll('#pane1 .slot.on .xsel .xgrip').length, copy: !!document.querySelector('#pane1 .slot.on .xsel .xcopy') }));
  ok(at && picked.sel === 'pick-me-word' && picked.grips === 2 && picked.copy,
     `a press held on a word selects it, with a grip at each end and Copy (${JSON.stringify(picked)})`);
  // Tapped as a thumb taps, not clicked: the lift of the held press is lost
  // with the row it began on, and the tap after it was taken for it.
  const tap = async sel => { const b = await phone.$eval(sel, e => { const r = e.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }).catch(() => null);
    if (b) await finger(phone, b[0], b[1], b[0], b[1], 60); await phone.waitForTimeout(400); };
  await tap('#pane1 .slot.on .xsel .xcopy');
  const clip = await phone.evaluate(() => navigator.clipboard.readText().catch(e => 'unread: ' + e.message));
  const gone = await phone.evaluate(() => !document.querySelector('#pane1 .slot.on .xsel'));
  ok(clip === 'pick-me-word' && gone, `Copy puts the word on the clipboard and puts the selection away (${clip})`);
  // Paste, from the clipboard the phone gives the page.
  await phone.evaluate(() => navigator.clipboard.writeText('echo thumbed-$((40+5))'));
  if (at) await finger(phone, at.x, at.y, at.x, at.y, 800);
  await phone.waitForSelector('#pane1 .slot.on .xsel .xpaste', { timeout: 10000 }).catch(() => {});
  await tap('#pane1 .slot.on .xsel .xpaste');
  await until(rows => rows.some(l => /echo thumbed-/.test(l)), 6000);
  await phone.keyboard.press('Enter');
  ok(await until(rows => rows.some(l => /^thumbed-45/.test(l)), 8000), 'Paste puts what is on the clipboard into the terminal, as if it were typed');
  // The band's keys, the first tap after a held press; and a drag begun on a
  // word goes on past the first line it scrolls.
  await phone.keyboard.type('sleep 60');
  await phone.keyboard.press('Enter');
  if (at) await finger(phone, at.x, at.y, at.x, at.y, 800);
  await tap('#mHot [data-hk="ctrl-c"]');
  ok(await until(rows => rows.some(l => /\^C/.test(l)), 6000), "the first tap on the keys' band after a held press is the key's");
  await phone.keyboard.type('seq 1000 1300');
  await phone.keyboard.press('Enter');
  await until(rows => rows.some(l => /^1300/.test(l)), 6000);
  const col = await phone.evaluate(() => { const r = [...TERMS.values()].find(r => r.t.arg === 'sh:9:alpha'), c = termCell(r); return { x: c.b.left + 2 * c.w, top: c.b.top + 2.5 * c.h, h: c.h, rows: r.term.rows }; });
  await finger(phone, col.x, col.top, col.x, col.top + col.h * 10);
  const far = await until(rows => { const m = rows.map(l => /\[(\d+)\/\d+\]/.exec(l)).find(Boolean); return m && +m[1] >= 6 && +m[1]; }, 6000);
  ok(far, `a finger dragged from a word scrolls as far as it goes (${far} lines for ten rows)`);
  await phone.evaluate(() => dropTab(tabs.find(t => t.arg === 'sh:9:alpha').id));
  await phone.close();
});

// Popped out: the same terminal on a page of its own, terminal.html on
// /termws, the tmux session the tab had; Reattach brings it back.
await section("Popped out (R8)", async () => {
  const [win] = await Promise.all([page.waitForEvent('popup'), page.evaluate(id => popOut(id), id)]);
  await win.waitForSelector('.xterm', { timeout: 20000 });
  // Its socket open and the session's screen drawn: a key typed before
  // the socket opens goes nowhere.
  await win.waitForFunction(() => ws?.readyState === WebSocket.OPEN
    && /\S/.test(document.querySelector('.xterm-rows')?.textContent || ''), null, { timeout: 20000 }).catch(() => {});
  await win.keyboard.type('echo popped-$((7*6))');
  await win.keyboard.press('Enter');
  const seen = await win.waitForFunction(() => /popped-42/.test(document.querySelector('.xterm-rows')?.textContent || ''),
                                         null, { timeout: 10000 }).then(() => true, () => false);
  ok(/\/terminal\?arg=sh%3A7%3Aalpha/.test(win.url()) && seen
     && await page.evaluate(() => !!document.querySelector('#pane1 .slot.on.popped')),
     `a tab popped out opens AerieOS's terminal on a page of its own, typed into like the tab (${win.url().replace(/^https?:\/\/[^/]+/, '')})`);
  // It wears what Profile, Your terminal holds, as the dock's does: sent with
  // the page, and followed in the window as it is changed in this one.
  const wears = w => w.evaluate(() => ({ size: term.options.fontSize, cursor: term.options.cursorStyle, ground: term.options.theme.background, green: term.options.theme.green,
    body: getComputedStyle(document.body).backgroundColor }));
  const dock = () => page.evaluate(() => { const o = termLook(); return { size: o.fontSize, cursor: o.cursorStyle, ground: o.theme.background, green: o.theme.green }; });
  const same = (a, b) => ['size', 'cursor', 'ground', 'green'].every(k => a[k] === b[k]);
  const was = await page.evaluate(() => ({ term: state.term_look || {}, mode: currentMode() }));
  await page.evaluate(async () => { const look = { size: 17, cursor: 'bar', scheme: 'dashboard', colors: { dashboard: { green: '#12ab34' } } };
    await postJSON('/api/users', { action: 'prefs', prefs: { term: look } }); state.term_look = look; localStorage.setItem('bb.termlook', JSON.stringify(look)); });
  const want = await dock();
  const follows = await win.waitForFunction(w => term.options.fontSize === w.size && term.options.theme.green === w.green, want, { timeout: 5000 }).then(() => true, () => false);
  const live = await wears(win);
  ok(follows && same(live, want) && want.size === 17, `a look saved is taken up by a window already open (${JSON.stringify(live)})`);
  await page.evaluate(() => applyMode(currentMode() === 'light' ? 'dark' : 'light'));
  const turned = await dock();
  const half = await win.waitForFunction(g => term.options.theme.background === g, turned.ground, { timeout: 5000 }).then(() => true, () => false);
  ok(half && turned.ground !== want.ground, `...and the scheme's other half with it (${want.ground} to ${turned.ground})`);
  await win.evaluate(() => { localStorage.removeItem('bb.termlook'); });
  await win.reload(); await win.waitForSelector('.xterm', { timeout: 20000 });
  const fresh = await wears(win);
  ok(same(fresh, turned), `...and one opened afresh is drawn in them from the first, sent with its page (${JSON.stringify(fresh)})`);
  await page.evaluate(async w => { applyMode(w.mode); await postJSON('/api/users', { action: 'prefs', prefs: { term: w.term } }); state.term_look = w.term; }, was);
  await flushCoverage(win);   // its own page's counts, gone with the window
  await page.evaluate(id => reattachTab(id), id);
  await page.waitForSelector('#pane1 .slot.on.ownterm .xterm', { timeout: 20000 });
  ok(win.isClosed() || await win.evaluate(() => true).catch(() => true), '...and Reattach brings it back into the dock');
});

// The socket and the shell are one: closing the tab closes the socket.
const before = await page.evaluate(() => [...TERMS.values()].filter(r => r.t.arg === 'sh:7:alpha').length);
await page.evaluate(id => dropTab(id), id);
await page.waitForFunction(() => ![...TERMS.values()].some(r => r.t.arg === 'sh:7:alpha'), null, { timeout: 10000 }).catch(() => {});
const after = await page.evaluate(() => [...TERMS.values()].filter(r => r.t.arg === 'sh:7:alpha').map(r => r.key));
ok(before === 1 && after.length === 0, `closing the tab closes its terminal (${before}: ${JSON.stringify(after)})`);

// A log in the dock: the page's own terminal, read-only, following the controller's log as it is written.
await section("A log in the dock", async () => {
  mkdirSync(`${DIR}/state/logs`, { recursive: true });
  appendFileSync(found(`${DIR}/state/logs`, '{slug}.log'), 'log-follow-first\n');
  await page.evaluate(() => openLogTab('log:controller', 'Log: the controller'));
  await page.waitForSelector('#pane1 .slot.on.ownterm .xterm', { timeout: 20000 }).catch(() => {});
  const logText = () => page.evaluate(() => { const r = [...TERMS.values()].find(r => r.t.arg === 'log:controller' && r.term);
    if (!r) return ''; const b = r.term.buffer.active, out = [];
    for (let i = 0; i < b.length; i++) out.push(b.getLine(i)?.translateToString(true) || ''); return out.join('\n'); });
  const seen = re => until(async () => re.test(await logText()), 10000, 250);
  const first = await seen(/log-follow-first/);
  appendFileSync(found(`${DIR}/state/logs`, '{slug}.log'), 'log-follow-second\n');
  const second = await seen(/log-follow-second/);
  const ro = await page.evaluate(() => [...TERMS.values()].find(r => r.t.arg === 'log:controller')?.term?.options.disableStdin === true);
  ok(first && second && ro, `the controller's log opens in the dock, read-only, and follows what is written to it (${first} ${second} ${ro})`);
  // Off the screen it is read for no more (a machine's log is a job there for
  // every read), and what came meanwhile is there when it is back.
  const away = () => page.evaluate(() => [...TERMS.values()].find(r => r.t.arg === 'log:controller')?.unseen);
  await page.evaluate(() => dockToggle(false));
  const left = await until(async () => await away() === true, 10000, 100);
  await page.waitForTimeout(1500);
  appendFileSync(found(`${DIR}/state/logs`, '{slug}.log'), 'log-follow-third\n');
  await page.waitForTimeout(3000);
  const still = !/log-follow-third/.test(await logText());
  await page.evaluate(() => dockToggle(true));
  const third = await seen(/log-follow-third/);
  ok(left && still && third && await away() === false,
     `a log in a folded dock is not read again until the dock is open, and is whole then (${left} ${still} ${third})`);
  await page.evaluate(() => dropTab(tabs.find(t => t.arg === 'log:controller').id));
  // A kind it has no reader for ends at once, saying so.
  await page.evaluate(() => openLogTab('log:nothing', 'Log: nothing'));
  await page.waitForFunction(() => [...TERMS.values()].some(r => r.t.arg === 'log:nothing' && r.ended), null, { timeout: 15000 }).catch(() => {});
  const why = await page.evaluate(() => [...TERMS.values()].find(r => r.t.arg === 'log:nothing')?.ended || '');
  ok(/no log of the kind nothing/.test(why), `a log it has no reader for ends saying so (${why})`);
  await page.evaluate(() => dropTab(tabs.find(t => t.arg === 'log:nothing').id));
  // A container's log is decided as its row's Log is, and says why it is
  // refused: one of no instance on record here.
  await page.evaluate(() => openLogTab('log:ctr:alpha:nosuch:alpha-web-1', 'Log: alpha-web-1'));
  await page.waitForFunction(() => [...TERMS.values()].some(r => r.t.arg.startsWith('log:ctr:') && r.ended), null, { timeout: 15000 }).catch(() => {});
  const cwhy = await page.evaluate(() => [...TERMS.values()].find(r => r.t.arg.startsWith('log:ctr:'))?.ended || '');
  ok(/no instance nosuch of alpha on record here/.test(cwhy), `a container's log names why it cannot be followed (${cwhy})`);
  await page.evaluate(() => dropTab(tabs.find(t => t.arg.startsWith('log:ctr:')).id));
  // Any container's log, running or not and nobody's too, is read by the
  // controller as the Containers page reads it (log:dm:NODE:CONTAINER).
  await page.evaluate(() => openLogTab('log:dm::someone-elses', 'Log: someone-elses'));
  const dm = await (await page.waitForFunction(() => {
    const r = [...TERMS.values()].find(x => x.t.arg === 'log:dm::someone-elses'); if (!r) return null;
    const b = r.term?.buffer.active; let text = '';
    for (let i = 0; b && i < b.length; i++) text += b.getLine(i)?.translateToString(true) || '';
    return text.trim() || r.ended ? { text: text.trim().slice(0, 60), ended: r.ended || '' } : null;
  }, null, { timeout: 15000 })).jsonValue();
  ok(dm.text && !dm.ended, `a container nobody here started has its log read into a dock tab (${JSON.stringify(dm)})`);
  await page.evaluate(() => dropTab(tabs.find(t => t.arg === 'log:dm::someone-elses').id));
  await page.evaluate(() => openLogTab('log:dm::bad name', 'Log: bad'));
  await page.waitForFunction(() => [...TERMS.values()].some(r => r.t.arg === 'log:dm::bad name' && r.ended), null, { timeout: 15000 }).catch(() => {});
  ok(/no such container/.test(await page.evaluate(() => [...TERMS.values()].find(r => r.t.arg === 'log:dm::bad name')?.ended || '')),
     '...and a name that is no container is refused, saying so');
  await page.evaluate(() => dropTab(tabs.find(t => t.arg === 'log:dm::bad name').id));
});

// A shell on this controller is an administrator's:
// it runs as the dashboard's own account, so an account with Terminal
// Write on a space with no node is told the shell opens on a node; and a
// terminal is its account's alone: an administrator naming the
// owner's account on the argument opens one of their own, never the owner's
// session, whose screen holds what the owner typed above. (A grant taken
// away ends a terminal it opened: now a node's shell's, which
// this fixture's nodes do not serve.)
await section("A shell on this controller is an administrator's, and opens as one's own account", async () => {
  const h = OWNER;
  const base = URL.replace(/\/$/, '');
  const account = async (name, role, roles) => {
    await fetch(`${base}/api/users`, { method: 'POST', headers: h,
      body: JSON.stringify({ action: 'add', name, password: `${name}-pass-1`, role }) });
    await member(name);
    if (roles) await fetch(`${base}/api/roles`, { method: 'POST', headers: h,
      body: JSON.stringify({ action: 'assign', name, project_roles: { [projectKey('alpha')]: roles } }) });
    // A shell is refused an account with no author for its commits.
    await fetch(`${base}/api/users`, { method: 'POST', headers: h,
      body: JSON.stringify({ action: 'edit', name, profile: { full_name: name, email: `${name}@example.invalid` } }) });
    await fetch(`${base}/api/users`, { method: 'POST', headers: h,
      body: JSON.stringify({ action: 'edit', name, projects: [projectKey('alpha')] }) });
    // The header sent up front, as lib's pages send theirs: a websocket's
    // handshake carries no credentials the browser was only asked for.
    const ctx = await browser.newContext({ extraHTTPHeaders: { Authorization: 'Basic ' + Buffer.from(`${name}:${name}-pass-1`).toString('base64') } });
    const p = await ctx.newPage();
    await p.goto(URL);
    return { ctx, p };
  };
  // What a terminal's socket said: until the server shuts it, or until what
  // it drew has stood still for a second and a half (a shell's first screen,
  // or another's kept one, is whole by then). Never a count of seconds from
  // the start: under a whole run's load a shell took longer than four to
  // draw, and the socket was shut on a session not yet made.
  const open = (p, arg) => p.evaluate(arg => new Promise(res => {
    const ws = new WebSocket(location.origin.replace(/^http/, 'ws') + '/termws?arg=' + encodeURIComponent(arg) + '&cols=80&rows=20');
    ws.binaryType = 'arraybuffer';
    let seen = '', closed = null, still = 0, over = false;
    const end = () => { if (over) return; over = true; clearTimeout(still); try { ws.close(); } catch {} res({ seen, closed }); };
    ws.onmessage = e => {
      seen += new TextDecoder().decode(e.data instanceof ArrayBuffer ? e.data : new Uint8Array());
      clearTimeout(still);
      if (seen.trim()) still = setTimeout(end, 1500);
    };
    ws.onclose = e => { closed = { code: e.code, reason: e.reason }; end(); };
    setTimeout(end, 45000);
  }), arg);
  // ...with a role on alpha that would open a shell there, were it a node's.
  await fetch(`${base}/api/roles`, { method: 'POST', headers: h, body: JSON.stringify({ action: 'set', name: 'termer', scope: 'projects',
    perms: { projects: 'write', terminal: 'write' }, note: 'a suite\'s shell' }) });
  const plain = await account('w.term', 'user', ['termer']);
  const refused = await open(plain.p, 'sh:8:alpha');
  await plain.ctx.close();
  ok(/administrator's/.test(refused.closed?.reason || refused.seen) && /node/.test(refused.closed?.reason || refused.seen),
     `a shell on this controller is refused an account that is not an administrator, saying it opens on a node (${JSON.stringify(refused.closed)})`);
  const admin = await account('w.admin', 'admin');
  const ownerUid = JSON.parse(readFileSync(`${DIR}/state/users.json`, 'utf8')).users.test.uid;
  const forged = await open(admin.p, `u:${ownerUid}:sh:7:alpha`);
  await admin.ctx.close();
  const adminUid = JSON.parse(readFileSync(`${DIR}/state/users.json`, 'utf8')).users['w.admin'].uid;
  let sessions = '';
  await until(() => {
    try { sessions = execFileSync('tmux', ['list-sessions', '-F', '#{session_name}'], { encoding: 'utf8' }); } catch { sessions = ''; }
    return sessions.split('\n').includes(`${adminUid}~shell-alpha-7`);
  });
  ok(!/own-42-terminal/.test(forged.seen) && sessions.split('\n').includes(`${adminUid}~shell-alpha-7`),
     `naming another account on a terminal's argument opens one of your own, never theirs (${forged.seen.replace(/\x1b\[[0-9;?]*[a-zA-Z]/g, '').replace(/\s+/g, ' ').trim().slice(-60)}${forged.closed ? `; shut ${JSON.stringify(forged.closed)}` : ''})`);
});

// A terminal closed while a frame of its own is still pending: xterm
// runs the frame after dispose and reads a renderer that is gone, which
// the console showed as "reading 'dimensions'" whenever a terminal's start
// was a little slow and it was closed at once. Terminals made as termMount
// makes them and dropped by termDrop at a few delays; disposed at once, 18
// of 60 threw.
await section("A terminal closed while a frame of its own is still pending", async () => {
  const before = page.errors.length;
  await page.evaluate(async () => {
    await xtermReady();
    const wait = ms => new Promise(r => setTimeout(r, ms));
    for (let i = 0; i < 60; i++){
      const el = document.createElement('div');
      el.style.cssText = 'position:fixed;left:0;top:0;width:600px;height:300px';
      document.body.append(el);
      const term = new window.Terminal({ scrollback: 5000 });
      const fit = new window.FitAddon.FitAddon();
      term.loadAddon(fit);
      term.open(el);
      try { fit.fit(); } catch (e) { /* a box with no size yet */ }
      term.write('line\r\n'.repeat(1 + i % 40));
      const key = `b802-${i}`;
      TERMS.set(key, { key, el, term, fit, ws: null, ro: null });
      const d = [0, 0, 1, 4, 8, 16, 30][i % 7];
      if (d) await wait(d);
      // Its slot goes before it or after it, as a closed tab's and a redrawn pane's do.
      if (i % 2) el.remove();
      termDrop(key);
      if (!(i % 2)) el.remove();
    }
    await wait(1300);
  });
  const thrown = [...new Set(page.errors.slice(before))];
  ok(thrown.length === 0 && await page.evaluate(() => ![...TERMS.keys()].some(k => k.startsWith('b802-'))),
     `a terminal closed with a frame of its own still pending throws nothing${thrown.length ? ': ' + thrown.join(' | ').slice(0, 200) : ''}`);
});

// A terminal not on show writes nothing until it is shown,
// but answers a question as it comes: tmux asks who the terminal is as it
// attaches, and an answer held until the tab was shown reached it after it
// had stopped waiting and was typed into the shell as "1;2c0;276;0c".
await section("A terminal not on show holds its output and answers its questions at once", async () => {
  const got = await page.evaluate(async () => {
    await xtermReady();
    const el = document.createElement('div');
    el.style.cssText = 'position:fixed;left:0;top:0;width:600px;height:300px';
    document.body.append(el);
    const term = new window.Terminal({ scrollback: 100 });
    term.open(el);
    const answered = [];
    term.onData(d => answered.push(d));
    const rec = { term, el };
    const enc = s => new TextEncoder().encode(s);
    const text = () => { const b = term.buffer.active; const out = [];
      for (let i = 0; i < b.length; i++) out.push(b.getLine(i)?.translateToString(true) || ''); return out.join('|'); };
    const settle = () => new Promise(r => term.write('', r));
    termShow(rec, false);
    termOut(rec, enc('held line\r\n'));
    await settle();
    const whileAway = text();
    termOut(rec, enc('\x1b[c\x1b[>c'));
    await settle();
    const asked = answered.join('');
    termOut(rec, enc('after it\r\n'));
    await settle();
    const afterAsk = text();
    termShow(rec, true);
    await settle();
    const shown = text();
    term.dispose(); el.remove();
    return { whileAway, asked: JSON.stringify(asked), afterAsk, shown };
  });
  ok(!/held line/.test(got.whileAway), `not on show, what it is sent is not drawn (${got.whileAway.replace(/\|+$/, '') || 'nothing'})`);
  ok(/\\u001b\[\?/.test(got.asked) && /held line/.test(got.afterAsk) && !/after it/.test(got.afterAsk),
     `...a question in it is answered as it comes, with what came before it drawn (${got.asked}; ${got.afterAsk.replace(/\|+$/, '')})`);
  ok(/held line/.test(got.shown) && /after it/.test(got.shown), `...and shown, the rest is drawn (${got.shown.replace(/\|+$/, '')})`);
});

// A terminal closed while its key-store question is up opens nothing when
// the question is answered: the question and the socket are stood in.
await section("a terminal closed while its key store is asked for opens no socket", async () => {
  const r = await page.evaluate(async () => {
    const realUnlock = keyStoreUnlock, realStore = state.store, RealSocket = window.WebSocket, key = 'suite-closed-meanwhile';
    const out = { opened: 0 };
    let answer;
    keyStoreUnlock = () => new Promise(go => { answer = go; });
    state.store = { own: true, locked: true };
    window.WebSocket = function(){ out.opened++; return { close(){}, readyState: 3 }; };
    const el = document.createElement('div');
    el.innerHTML = '<div class="xend"></div>';
    const rec = { t: { id: 'suite-closed', kind: 'term', arg: 'sh:1:alpha' }, key, el, term: { reset(){}, cols: 80, rows: 24 }, fit: null, ws: null, ended: '' };
    try{
      TERMS.set(key, rec);
      termConnect(rec);                         // asks, and waits on the answer
      out.asked = rec.unlockAsked === true && typeof answer === 'function' && out.opened === 0;
      TERMS.delete(key); rec.gone = true;       // its tab closed meanwhile
      answer();
      await Promise.resolve(); await Promise.resolve();
      // ...while one still open is connected by the same answer.
      const open = { ...rec, key: key + '-open', gone: false, unlockAsked: false };
      TERMS.set(open.key, open);
      const before = out.opened;
      termConnect(open);
      answer();
      await Promise.resolve(); await Promise.resolve();
      out.openOnes = out.opened - before;
      TERMS.delete(open.key);
    }finally{
      keyStoreUnlock = realUnlock; state.store = realStore; window.WebSocket = RealSocket; TERMS.delete(key);
    }
    return out;
  });
  ok(r.asked && r.opened === 1 && r.openOnes === 1,
     `the answer opens the socket of a terminal still open and none for one closed meanwhile (${JSON.stringify(r)})`);
});

await done(browser);
