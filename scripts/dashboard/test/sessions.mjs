// The Sessions page and its relationship to the dock: name goes to the tab,
// the button minimizes/opens, End ends one, the on-screen pill, tooltips,
// macros only on shell tabs, middle-click ends a session, findings tab
// behavior, and the phone's bottom bar: flyout slides and swaps, the strip
// arrows and reveal, and the remembered view.
import { launch, newPage, ok, skip, done, ready, until, tmuxNew, tmuxKill, tmuxFmt, layoutSettled, refreshUntil, URL, DIR, closePage, unfold, member, OWNER, section, holdsAgents, holdPoll, freePoll } from './lib.mjs';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import { mkdirSync, writeFileSync, readFileSync } from 'node:fs';

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 800 } });
await page.goto(URL);
// Sessions is a page of its own under the rail: a table, one
// row per session, at #/sessions.
await page.evaluate(() => railGo('sessions'));
await page.waitForFunction(() => document.querySelectorAll('.sesstbl .sessrow').length >= 2, { timeout: 40000 });
const sp = await page.evaluate(() => ({ hash: location.hash, on: document.querySelector('[data-rail="sessions"]')?.classList.contains('on'),
  head: [...document.querySelectorAll('.sesstbl .thead .th')].map(h => h.textContent.trim()).filter(Boolean),
  bar: document.querySelector('#mSessions'), panel: document.getElementById('sespanel') }));
ok(sp.hash === '#/sessions' && sp.on && sp.head.join(',') === 'Session,Space,Node,Started' && !sp.bar && !sp.panel,
   `the rail's Sessions opens its page at #/sessions, a table of Session, Space, Node, Started, the old panel gone (${JSON.stringify(sp)})`);
const row = n => page.locator('.sesstbl .sessrow', { has: page.locator(`[data-go="${n}"]`) });
// ...and a session on the controller itself says when it started, as a
// node's does: its Started was blank for every one here.
await section("and a session on the controller itself says when it started, as a", async () => {
  const started = await page.evaluate(() => {
    const r = document.querySelector('.sesstbl .sessrow [data-go="shell-9"]')?.closest('.sessrow');
    return r ? [...r.querySelectorAll('.td')].map(c => c.textContent.trim())[3] || '' : null;
  });
  ok(/ago|now/.test(started || ''), `a session here says when it started (${JSON.stringify(started)})`);
});
// A session that starts or ends elsewhere leaves every other row's buttons
// the ones they were: a press on End under way as another row arrived did
// nothing, the button under it a new one.
await section("a session that starts or ends elsewhere leaves the other rows' buttons in place", async () => {
  await page.evaluate(() => { document.querySelectorAll('.sesstbl .sessrow button').forEach(b => { b.__kept = 1; }); });
  const had = await page.evaluate(() => document.querySelectorAll('.sesstbl .sessrow button').length);
  tmuxNew('arrives-first');
  await refreshUntil(page, () => !!document.querySelector('.sesstbl .sessrow[data-sess="arrives-first"]'), { timeout: 20000 });
  const withIt = await page.evaluate(() => [...document.querySelectorAll('.sesstbl .sessrow:not([data-sess="arrives-first"]) button')].filter(b => b.__kept !== 1).map(b => b.dataset.k || b.dataset.a || b.dataset.min));
  tmuxKill('arrives-first');
  await refreshUntil(page, () => !document.querySelector('.sesstbl .sessrow[data-sess="arrives-first"]'), { timeout: 20000 });
  const without = await page.evaluate(() => [...document.querySelectorAll('.sesstbl .sessrow button')].filter(b => b.__kept !== 1).map(b => b.dataset.k || b.dataset.a || b.dataset.min));
  ok(had >= 4 && withIt.length === 0 && without.length === 0,
     `a session arriving and one leaving replace no other row's button (${had} marked; new beside the arrival: ${JSON.stringify(withIt)}; new after it left: ${JSON.stringify(without)})`);
});
const btn = n => row(n).locator('button').first();

ok((await btn('shell-9').textContent()).trim() === 'Open', 'minimized session shows Open');
await row('shell-9').locator('[data-go]').click();
await page.waitForFunction(() => tabs.some(t => sessionOf(t.arg) === 'shell-9'));
ok((await btn('shell-9').textContent()).trim() === 'Minimize',
   'clicking the name opens the tab; its button becomes Minimize');
ok(await page.evaluate(() => sessionOf(tabOf(panes[1]).arg) === 'shell-9' && dockUp), '...and goes to it, the dock up');
// PgUp from the keys row is how a finger scrolls: at a prompt it enters copy
// mode a page up; PgDn pages back and copy mode ends itself at the bottom.
// Pressed once the terminal shows the session, as a person would: before
// its client attaches, keys reach bb-tty still starting, not tmux.
await until(() => tmuxFmt('shell-9', '#{session_attached}') !== '0', 15000, 200);
// ...and once the page's own terminal has its line to the session open: a
// key sent before that goes nowhere, and under load the client was attached
// a moment before the page's socket was (the gate of 15 Nov).
await page.waitForFunction(() => [...TERMS.values()].some(r => r.el?.isConnected && r.ws?.readyState === 1), null, { timeout: 20000 }).catch(() => {});
await page.evaluate(() => sendKey('pgup'));
await page.waitForFunction(() => true); await until(() => tmuxFmt('shell-9', '#{pane_in_mode}') === '1', 10000);
ok(tmuxFmt('shell-9', '#{pane_in_mode}') === '1', 'PgUp at a prompt enters copy mode (scrolls back)');
// Any other key is the program's: it leaves copy mode first, where an arrow
// moved tmux's cursor over the history and the program heard nothing.
await page.evaluate(() => sendKey('down')); await until(() => tmuxFmt('shell-9', '#{pane_in_mode}') === '0', 10000);
ok(tmuxFmt('shell-9', '#{pane_in_mode}') === '0', "...and the keys row's arrow leaves it, for the program");
await page.evaluate(() => sendKey('pgup')); await until(() => tmuxFmt('shell-9', '#{pane_in_mode}') === '1', 10000);
await page.evaluate(() => sendKey('pgdn')); await until(() => tmuxFmt('shell-9', '#{pane_in_mode}') === '0', 10000);
ok(tmuxFmt('shell-9', '#{pane_in_mode}') === '0', 'PgDn back at the bottom leaves copy mode by itself');
// The hot bar: at a desk, over the terminal's bottom
// right corner and slightly translucent, the keys a terminal is most
// reached for, a shell's on a shell's tab.
await section("The hot bar (the operator, 12 Nov)", async () => {
  const HOT = '#pane1 .slot.ownterm .xhot';
  const hot = await page.evaluate(sel => { const b = document.querySelector(sel); if (!b) return null;
    const r = b.getBoundingClientRect(), h = b.parentElement.querySelector('.xhost').getBoundingClientRect();
    return { keys: [...b.querySelectorAll('.xhotkeys button')].map(x => x.textContent.trim()), folded: b.classList.contains('folded'),
             bottom: Math.round(h.bottom - r.bottom), right: Math.round(h.right - r.right), inside: r.left >= h.left - 1 && r.top >= h.top,
             seen: +getComputedStyle(b).opacity,
             tall: [...b.querySelectorAll('button')].filter(x => !x.hidden).every(x => x.getBoundingClientRect().height >= 30) }; }, HOT);
  ok(hot && hot.keys.join(' ') === 'Esc Tab ↑ ↓ ^C ^D PgUp PgDn' && !hot.folded && hot.bottom >= 0 && hot.bottom < 24 && hot.right >= 0 && hot.right < 40 && hot.inside && hot.tall
     && hot.seen > 0.6 && hot.seen < 1,
     `a shell's terminal wears its hot bar at its bottom right, slightly translucent: a shell's keys and a page back and on (${JSON.stringify(hot)})`);
  await page.click(`${HOT} [data-hk="pgup"]`); await until(() => tmuxFmt('shell-9', '#{pane_in_mode}') === '1', 10000);
  const up = tmuxFmt('shell-9', '#{pane_in_mode}');
  await page.click(`${HOT} [data-hk="down"]`); await until(() => tmuxFmt('shell-9', '#{pane_in_mode}') === '0', 10000);
  ok(up === '1' && tmuxFmt('shell-9', '#{pane_in_mode}') === '0', `its PgUp scrolls a page back and its arrow is the program's, as the keys row's are (${up})`);
  // Links: what the terminal shows, read whole where a link runs past the
  // pane's width, wrapped by the terminal or broken there by the program.
  await page.evaluate(() => { const rec = [...TERMS.values()].find(r => sessionOf(r.t.arg) === 'shell-9');
    const type = t => termType(rec, new TextEncoder().encode(t));
    type("clear; printf 'soft https://example.test/soft/%s end\\n' \"$(printf 'a%.0s' $(seq 1 400))\"; echo \"https://example.test/hard/$(printf 'b%.0s' $(seq 1 400))\" | fold -w \"$(tput cols)\"; printf '    Open\\n    https://example.test/r/\\n    33ea687d-ac89-428b-v2\\n    on another device.\\n  https://example.test/plain/\\n  next words follow\\n'; echo done-links\r"); });
  await page.waitForFunction(() => { const rec = [...TERMS.values()].find(r => sessionOf(r.t.arg) === 'shell-9'); const b = rec?.term?.buffer?.active;
    for (let i = 0; b && i < b.length; i++) if (/^done-links/.test(b.getLine(i)?.translateToString(true) || '')) return true; return false; }, null, { timeout: 15000 }).catch(() => {});
  // Links is there whether or not the terminal shows one (the operator, 12
  // Nov), a press with the chain's picture.
  ok(await page.$eval(`${HOT} [data-hlinks]`, b => !b.hidden && !!b.querySelector('svg') && b.offsetParent !== null && /links/.test(b.getAttribute('aria-label') || '')),
     'Links is on the bar always, a press with the chain\'s picture');
  await page.click(`${HOT} [data-hlinks]`);
  const links = await page.evaluate(sel => { const l = document.querySelector(sel + ' .xlinks');
    return { shown: !l.hidden, hrefs: [...l.querySelectorAll('a')].map(a => a.getAttribute('href')), rel: [...l.querySelectorAll('a')].every(a => a.target === '_blank' && /noopener/.test(a.rel)),
             copies: l.querySelectorAll('[data-hcopy]').length, wide: l.getBoundingClientRect().right <= innerWidth + 1,
             over: l.getBoundingClientRect().bottom <= document.querySelector(sel).getBoundingClientRect().top + 1 }; }, HOT);
  ok(links.hrefs.includes('https://example.test/r/33ea687d-ac89-428b-v2') && links.hrefs.includes('https://example.test/plain/')
     && !links.hrefs.some(h => /next|another/.test(h)),
     `a link the program broke after a slash, the rest on the next row under its start, is read whole, and the sentence after a link is not read into it (${links.hrefs.filter(h => h.length < 60).join(', ')})`);
  ok(links.shown && links.hrefs.includes('https://example.test/soft/' + 'a'.repeat(400)) && links.hrefs.includes('https://example.test/hard/' + 'b'.repeat(400))
     && links.rel && links.copies === links.hrefs.length && links.wide && links.over,
     `Links lists the terminal's links over the bar, to open or copy, each whole though it ran over several rows (${links.hrefs.map(h => h.slice(0, 34) + '… ' + h.length).join(', ')})`);
  await page.click(`${HOT} [data-hlinks]`);
  ok(await page.$eval(`${HOT} .xlinks`, l => l.hidden), '...and a second press puts the list away');
  // Folded to its handle, a browser's own choice.
  await page.click(`${HOT} .xhottog`);
  const folded = await page.evaluate(sel => { const b = document.querySelector(sel); return { folded: b.classList.contains('folded'), keys: getComputedStyle(b.querySelector('.xhotkeys')).display,
    kept: localStorage.getItem('bb-term-hot'), says: b.querySelector('.xhottog').getAttribute('aria-label') }; }, HOT);
  ok(folded.folded && folded.keys === 'none' && folded.kept === '0' && /show/.test(folded.says), `its handle folds it away, and this browser keeps that (${JSON.stringify(folded)})`);
  await page.click(`${HOT} .xhottog`);
  ok(await page.$eval(HOT, b => !b.classList.contains('folded')), '...and brings it back');
  await page.evaluate(() => { const rec = [...TERMS.values()].find(r => sessionOf(r.t.arg) === 'shell-9'); termType(rec, new TextEncoder().encode('clear\r')); });
});
ok((await row('shell-9').locator('.pill.ok').textContent()).trim() === 'on screen', 'its row says it is on screen');
ok((await row('shell-9').locator('[data-go]').evaluate(e => saidOf(e))) === await page.$eval('#pane1 .dtab.on .dlbl', el => saidOf(el)),
   "the session row and its tab on the dock's line are described by the same words");
await btn('shell-9').click();
await page.waitForFunction(() => !tabs.some(t => sessionOf(t.arg) === 'shell-9'));
ok((await btn('shell-9').textContent()).trim() === 'Open', 'Minimize takes the tab away');

await row('shell-9').locator('[data-go]').click();
await page.waitForFunction(() => tabs.some(t => sessionOf(t.arg) === 'shell-9'));

// Two shells in repositories, for the sections below: alpha's, and one whose
// dotted name tmux rewrites.
tmuxNew('shell-alpha', `${DIR}/ws/alpha`);
tmuxNew('shell-ep_silon', `${DIR}/ws/ep.silon`);
await page.evaluate(() => refresh());
await page.waitForFunction(() => state.sessions.some(s => s.name === 'shell-ep_silon'));

await row('claude-alpha').locator('[data-go]').click();
await page.waitForFunction(() => tabs.some(t => sessionOf(t.arg) === 'claude-alpha'));
ok((await btn('claude-alpha').textContent()).trim() === 'End', 'a Claude session with its tab open has End, and no Minimize');
const nd = page.dialogs.length;
await btn('claude-alpha').click();
await page.waitForFunction(() => !document.querySelector('[data-go="claude-alpha"]'), { timeout: 15000 });
// The row goes once the question is answered, before the server has;
// the session is gone from the read after the answer.
await page.waitForFunction(() => !(state.sessions || []).some(s => s.name === 'claude-alpha'), null, { timeout: 15000 });
ok(page.dialogs.length === nd + 1 && page.dialogs[nd].includes('Claude'), 'End asked first, took its row away, then ended the session');
// By the project's name, as its row is, never the tmux name.
const alphaLabel = await page.evaluate(() => projLabel('alpha'));
ok(page.dialogs[nd].includes(`Claude session on ${alphaLabel}?`) && !page.dialogs[nd].includes('claude-alpha'),
   `...the question names the space, not the tmux session (${page.dialogs[nd].split('\n')[0]})`);
// Focus is not left on another row's End, where a keyboard Enter would
// end a second session. Read once the page has taken focus off the list,
// which it does after the read that follows the End.
await page.waitForFunction(() => !document.activeElement?.matches?.('[data-k]'), null, { timeout: 10000 }).catch(() => {});
const fo = await page.evaluate(() => { const a = document.activeElement;
  return a?.matches?.('[data-k]') ? a.dataset.k : ''; });
ok(!fo, `after End, focus is on no other row's End (${fo || 'none'})`);

// The session is gone; a tab still pointing at it takes a Resume's argument
// so the transcript id reaches the terminal, and the frame is rebuilt for it.
// Opened and read in ONE task, which is the whole trick here. This tab points
// at a session that was just ended, and a tab whose session was seen alive and
// is now gone is REAPED by the next poll, correctly and by design. On a quiet
// box the read won that race; under load the poll won it, and the failure read
// as "the page lost the tab" rather than "the page did exactly what it says it
// does". Nothing between the two openTab calls and the measurement means
// nothing can run between them.
const resumed = await page.evaluate(() => {
  openTab({kind: 'term', arg: 'claude:alpha', label: 'Claude: alpha'});
  openTab({kind: 'term', arg: 'claude:alpha:r:abc123', label: 'Claude: alpha'});
  return {
    tabs: tabs.filter(t => sessionOf(t.arg) === 'claude-alpha').length,
    arg: tabs.find(t => sessionOf(t.arg) === 'claude-alpha')?.arg,
    slots: [...document.querySelectorAll('#pane1 .slot')].map(c => c.dataset.key),
  };
});
ok(resumed.tabs === 1 && resumed.arg === 'claude:alpha:r:abc123'
     // The dock's terminal is the tab's words, the transcript id in them...
     && resumed.slots.some(k => k.includes('|claude:alpha:r:abc123|'))
     // ...and the terminal the old tab had is gone with it. A pane keeps
     // terminals alive behind the visible one; one whose tab has closed is
     // still an attached client, on a session nothing is showing.
     && !resumed.slots.some(k => k.includes('|claude:alpha') && !k.includes(':r:')),
   `Resume on a dead session's tab carries the transcript id into its terminal (${JSON.stringify(resumed)})`);
await page.evaluate(() => { const t = tabs.find(x => sessionOf(x.arg) === 'claude-alpha');
                            if (t) hideTab(t.id); });

// The findings card is gone (the Analysis tab in Tools is the cross-project
// browser now), so the notebook's view opens by name, which is what the tab's
// rows and bb's messages point at.
await page.evaluate(() => openNotebook('alpha', 'analysis'));
await page.waitForSelector('.pane .nb [data-view="analysis"]:not([hidden]) .rule',
                           { timeout: 20000 });
ok(true, 'a notebook opens on its Analysis view when asked by name');
ok(await page.$$eval('.pane .nb .rule .rid .pill', ps => ps.length > 0),
   '...with the findings for that space alone, worst level first');

// The same filters the Analysis tab carries, project-fixed: one slice of
// narrowing shared by both surfaces, so learning one is learning the other.
const anaRules = await page.$$eval('.pane .nb #anaList .rule', rs => rs.length);
await page.selectOption('.pane .nb #anaList .fxLevel', 'error');
await page.waitForFunction(n =>
  document.querySelectorAll('.pane .nb #anaList .rule').length <= n,
  anaRules, { timeout: 10000 });
ok(await page.$$eval('.pane .nb #anaList .rule .pill',
     ps => ps.length && ps.every(p => p.textContent.trim().startsWith('error'))),
   'the notebook view narrows by level with the same control the tab has');
await page.fill('.pane .nb #anaList .fxFind', 'no-such-rule-anywhere');
await page.waitForFunction(() => /nothing matches the filters/.test(
  document.querySelector('.pane .nb #anaList')?.textContent || ''),
  null, { timeout: 10000 });
ok(true, '...and by search, saying plainly when the filters leave nothing');
await page.selectOption('.pane .nb #anaList .fxLevel', '');
await page.fill('.pane .nb #anaList .fxFind', '');
await page.waitForFunction(n =>
  document.querySelectorAll('.pane .nb #anaList .rule').length === n,
  anaRules, { timeout: 10000 });
// The view's bands line up with every other view's. The filter bar was a
// .field inside a .field and inset twice; the rules carried the sidebar's
// tighter 11px, so this one view had three left edges where the roadmap
// beside it had one.
await section("The view's bands line up with every other view's", async () => {
  // (at a desk the list is a floating card: a band in one is placed
  // by the card's edge, as uniform.mjs measures it)
  const xs = await page.evaluate(() => {
    const card = e => { for (let n = e.parentElement; n && innerWidth > 900 && !n.classList.contains('nbview');
                             n = n.parentElement){
      const c = getComputedStyle(n);
      if (parseFloat(c.borderLeftWidth) > 0 && parseFloat(c.borderRightWidth) > 0 && c.borderLeftStyle !== 'none') return n;
    } return null; };
    const x = sel => { const e = document.querySelector(sel); if (!e) return null; const c = card(e);
      return Math.round(c ? c.getBoundingClientRect().x
                          : e.getBoundingClientRect().x + parseFloat(getComputedStyle(e).paddingLeft)); };
    // The view's control row holds only History, so it sits at the right
    // beside the tiles: its left edge is no band's.
    // The tiles' card and the list's bands are what line up.
    return { bar: x('.pane .nb #anaList .fxbar'),
             rule: x('.pane .nb #anaList .rule') };
  });
  ok(new Set(Object.values(xs)).size === 1 && !Object.values(xs).includes(null),
     'the notebook\'s Analysis bands share one left edge: ' + JSON.stringify(xs));
});
ok(await page.$$eval('.pane .nb .field .field', es => es.length === 0),
   '...and nothing in the notebook is inset twice by a field inside a field');
// The fourth log. Nothing writes it (it is the difference between one scan
// and the last), but it opens and filters like the other three, which is the
// point of it being here at all.
await page.click('.pane .nb #anaLog');
await page.waitForFunction(() => !document.getElementById('anaHist').hidden,
                           null, { timeout: 15000 });
ok(!await page.$eval('.pane .nb #anaList', el => el.hidden)
   && await page.$eval('.pane .nb #anaHistBar', el => !el.hidden)
   && await page.$eval('.pane .nb #anaHist', el => el.closest('.sheetslot') !== null),
   'Analysis has a History, opening over the findings the way the other three do');
ok((await page.$eval('.pane .nb #anaHistBar input', i => i.placeholder)).includes('search')
   && await page.$$eval('.pane .nb #anaHistBar select', ss => ss.length === 1),
   '...with the same search box and the same window (paged, with no count to pick: R254 step 5)');
// At "all time" with nothing to show, this log says why it is empty rather
// than reusing the shared line about a notebook nobody has written in; no
// one writes this one at all.
await page.selectOption('.pane .nb #anaHistBar .hwhen', '0');
await page.waitForFunction(() => /second scan/.test(
  document.getElementById('anaHist').textContent), null, { timeout: 15000 });
ok(true, '...and says why it is empty rather than looking broken');
// Closed by the sheet's own Close, not by the button that opened it: the
// sheet covers the whole page now, so that button is behind the overlay,
// which is the point of an overlay, and was the bug. It used to stop at the
// notebook's text column and leave the header reachable through the gap.
await page.evaluate(() => document.querySelector('.nbsheet:not([hidden]) .foot button')
                            ?.click());
await page.waitForFunction(() => !document.querySelector('.nbsheet:not([hidden])'),
                           { timeout: 8000 });
await page.waitForFunction(() => document.getElementById('anaHist').hidden,
                           null, { timeout: 15000 });
// A notebook tab survives the reload and loads itself: the restore story
// the findings tab used to carry, now the notebook's.
await layoutSettled(l => l.tabs.some(t => t.kind === 'notebook'));
await page.reload();
// The tab itself, not only its body: the page can draw a notebook before
// the restored tab list is in place, and the line below reads the list.
await page.waitForFunction(() => document.querySelector('.pane .nb') !== null
                                 && tabs.some(t => t.kind === 'notebook'), null, { timeout: 30000 });
ok(true, 'a notebook tab restored from the layout loads itself');
// The notebook was the page on show: Sessions in front again for the rest.
await page.evaluate(() => hideTab(tabs.find(t => t.kind === 'notebook').id));
await page.evaluate(() => railGo('sessions'));

// The rest needs shell-9 on the strip; reopen it if the restore above failed.
await page.evaluate(() => { if (!tabs.some(t => sessionOf(t.arg) === 'shell-9'))
  openTab({kind:"term", arg: argForSession('shell-9'), label:'shell-9'}); });
await page.evaluate(() => focusTab(tabs.find(t => sessionOf(t.arg) === 'shell-9').id));
// Every tab put away, then shell-9 alone, for what follows.
await page.evaluate(() => { const keep = tabs.slice(); keep.forEach(t => dropTab(t.id)); });
ok(await page.evaluate(() => !tabs.some(t => t.kind === 'term')), 'every terminal can be put away');
await page.evaluate(() => openTab({kind:"term", arg: argForSession('shell-9'), label:'shell-9'}));
await page.waitForFunction(() => tabs.some(t => sessionOf(t.arg) === 'shell-9'));

// A project with a dot in its name: tmux stores its session as claude-ep_silon,
// and the page must still label it, reopen it and let the server end it.
tmuxNew('claude-ep_silon');
await page.evaluate(() => { railGo('sessions'); refresh(); });
await page.waitForFunction(() => document.querySelector('.sesstbl [data-go="claude-ep_silon"]'), { timeout: 15000 });
ok((await page.$eval('.sesstbl [data-go="claude-ep_silon"]', el => el.textContent.trim())) === 'Claude: ep.silon', 'dotted space: session labeled by its space name');
ok((await page.$eval('.sesstbl .sessrow[data-sess="claude-ep_silon"] .td:nth-child(2)', el => el.textContent.trim())) === 'ep.silon',
   '...and its Space column names the space, dot and all');
// `on`, not `primary`: the row's controls are icons now, and a live one is
// lit by color rather than by being a filled button.
await page.evaluate(() => openProjectsTab());
await page.waitForSelector('.pgrid .pcard[data-row="ep.silon"] [data-c]', { timeout: 15000 });
ok(await page.$eval('.pgrid .pcard[data-row="ep.silon"] [data-c]', b => b.textContent.trim() === 'Manage agent' && b.classList.contains('primary')),
   'dotted space: the agent button knows the session is running (Manage agent, green)');
await section("and one with no session of yours says Start agent, not green", async () => {
  const idle = await page.evaluate(() => [...document.querySelectorAll('.pgrid .pcard [data-c]')]
    .filter(b => !liveSessions().has(myAgentSession('', b.dataset.c))).map(b => [b.textContent.trim(), b.classList.contains('primary')]));
  ok(idle.length > 0 && idle.every(([t, green]) => t === 'Start agent' && !green),
     `...and one with no session of yours says Start agent, not green (${JSON.stringify(idle.slice(0, 3))})`);
});
await page.evaluate(() => railGo('sessions'));
await page.click('.sesstbl [data-go="claude-ep_silon"]');
await page.waitForFunction(() => tabs.some(t => t.arg === 'claude:ep.silon'));
ok(true, 'dotted space: reopening from Sessions maps back to claude:ep.silon');
ok(await page.evaluate(() => sessionOf('claude:ep.silon') === 'claude-ep_silon' && sessionOf('sh:2:ep.silon') === 'shell-ep_silon-2'), 'sessionOf applies the tmux rewrite');
// ...and another account's session on the same project, which its owner's
// lock ends: every session but the owner's goes, wherever it runs,
// and the question says so.
await page.evaluate(async () => (await fetch('/api/users', { method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ action: 'add', name: 'w.lock', password: 'w.lock-pass-1', role: 'user' }) })).json());
await member('w.lock');
const lockUid = JSON.parse(readFileSync(`${DIR}/state/users.json`, 'utf8')).users['w.lock'].uid;
// (The Sessions card lists this account's own sessions, so the other
// account's is checked in tmux itself.)
tmuxNew(`${lockUid}~claude-ep_silon`);
await page.evaluate(() => refresh());
const ndx = page.dialogs.length;
// The question reads claude_with, which the polls fill on their own
// schedules: wait on it, reading only (a refresh in the wait redraws the
// rows and the click never lands). The compat sweep once ended both
// sessions here, a second apart, once the stub node said it has no Claude
// Code; a running session is never reaped on that any more.
await page.waitForFunction(() => withMe('ep.silon').includes(state.me), { timeout: 30000 });
await unfold(page, 'ep.silon');
await page.waitForSelector('.pgrid .pcard[data-row="ep.silon"] [data-lock]', { state: 'visible', timeout: 10000 });
// A named icon on the card's back: its name is its label.
const lockSaid = await page.$eval('.pgrid .pcard[data-row="ep.silon"] [data-lock]', b => b.getAttribute('aria-label') || b.textContent.trim());
const lockAnswer = page.waitForResponse(r => r.url().includes('/api/lock'), { timeout: 15000 })
  .then(r => r.text()).catch(e => `no answer: ${e.message.split('\n')[0]}`);
await page.click('.pgrid .pcard[data-row="ep.silon"] [data-lock]');         // lock: asks, then the server ends the others' sessions
const lockSaidBack = await lockAnswer;
// The question is the page's modal, answered a moment after the press.
await until(() => page.dialogs.length > ndx, 4000, 100);
const gone = n => { for (let i = 0; i < 20; i++){ try { execFileSync('tmux', ['has-session', '-t', '=' + n], { stdio: 'ignore' }); } catch { return true; } execFileSync('sleep', ['0.25']); } return false; };
const lockGone = [gone(`${lockUid}~claude-ep_silon`), gone('claude-ep_silon')];
ok(lockSaid === 'Lock' && page.dialogs.length === ndx + 1 && /Every session here but yours ends now/.test(page.dialogs[ndx]) && /Lock ep\.silon\?/.test(page.dialogs[ndx])
   && lockGone[0] && !lockGone[1],
   `dotted space: its owner locking it asks, ends the other account's session and keeps the owner's (${lockSaid}; ${page.dialogs.length - ndx} asked; gone ${lockGone}; ${lockSaidBack.slice(0, 200)}; ${(page.dialogs[ndx] || '').split('\n')[2]})`);
await page.evaluate(() => setLocked('ep.silon', false));      // and unlock it again
tmuxKill('claude-ep_silon');                                  // what follows starts with none
// Its Claude button back: Start Claude, or Install Claude where the stub
// node says it carries no Claude Code.
await page.waitForFunction(() => document.querySelector('.pgrid .pcard[data-row="ep.silon"] :is([data-c], [data-tcinst])'), { timeout: 15000 });

// An install with no coding agent in its Library at all (none ships with
// AerieOS): the Spaces page still draws, and a card's button is the door
// to the Library, not a Start for an agent that is not there.
const noAgent = await page.evaluate(() => {
  const kept = AGENTS.splice(0, AGENTS.length);
  try {
    const p = state.projects.find(x => x.name === 'alpha');
    const html = agentButton(p), note = projectNote(p);
    return { html, note: typeof note, add: /data-tcinst/.test(html) && />Add an agent</.test(html) && !/data-c=/.test(html) };
  } catch (e) { return { error: String(e) }; }
  finally { AGENTS.push(...kept); }
});
ok(!noAgent.error && noAgent.add, `with no coding agent known, a space's button opens the Library and nothing throws (${JSON.stringify(noAgent).slice(0, 240)})`);

// A back/forward-cache restore (persisted pageshow) opens a dropped
// terminal's socket again, rather than leaving it on "the connection
// dropped". A shell of its own, so what it reconnects to is there.
await page.evaluate(() => { openTab({kind: 'term', arg: 'sh:5:alpha', label: 'bfcache'}); dockUp = true; render(); });
await page.waitForFunction(() => [...TERMS.values()].some(r => r.t.arg === 'sh:5:alpha' && r.ws?.readyState === 1),
                           null, { timeout: 20000 });
await page.evaluate(() => { const r = [...TERMS.values()].find(x => x.t.arg === 'sh:5:alpha');
  const ws = r.ws; ws.onclose({ code: 1006, reason: '' }); ws.close(); });
const dropped = await page.evaluate(() => [...TERMS.values()].find(x => x.t.arg === 'sh:5:alpha').ended);
await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true })));
const back = await page.waitForFunction(() => { const r = [...TERMS.values()].find(x => x.t.arg === 'sh:5:alpha');
  return r && !r.ended && r.ws?.readyState === 1; }, null, { timeout: 10000 }).then(() => true, () => false);
ok(dropped === 'the connection dropped' && back, 'a bfcache restore opens a dropped terminal\'s socket again');
await page.evaluate(() => dropTab(tabs.find(t => t.arg === 'sh:5:alpha').id));
// A terminal in front again, for what follows.
await page.evaluate(() => { const t = tabs.find(x => x.kind === 'term'); if (t) focusTab(t.id); });
const nd2 = page.dialogs.length;
// The dock's line is drawn a moment after the focus: waited for, not read
// at once.
await page.waitForSelector('#pane1 .dtab.on', { timeout: 10000 });
const tb = await (await page.$('#pane1 .dtab.on')).boundingBox();
await page.mouse.click(tb.x + 20, tb.y + 12, { button: 'middle' });
await page.waitForFunction(() => !state.sessions.some(s => s.name === 'shell-9'), { timeout: 15000 });
ok(page.dialogs.length === nd2 + 1, 'middle-click asks, then ends the session and its tab');

const phone = await newPage(browser, { viewport: { width: 400, height: 800 } });
await phone.goto(URL);
await phone.waitForFunction(() => typeof state !== 'undefined' && state && Array.isArray(state.sessions), { timeout: 30000 });
// Over a shell tab, opened here: Keys is on the bar over a shell tab and
// nowhere else, and this page opens on the layout the desktop saved, which
// has no tab left after the middle-click above (it passed while that save
// landed late, and stopped once the poll got quicker).
// ...and opened again until it stays: the page adopts the layout the desktop
// saved, which can land after the tab is opened and take it away again
// (the tab list read empty when the wait gave up).
// Read in the same instant the wait holds: read after it, a
// layout landing between the two took the tab away again and the bar with it.
const mob = await phone.waitForFunction(() => {
  if (!tabs.some(t => t.kind === 'term')) openTab({kind: 'term', arg: argForSession('shell-alpha'), label: 'shell-alpha'});
  const k = document.getElementById('mLinks');
  const bw = [...document.querySelectorAll('#mobar > button')].filter(b => b.offsetParent !== null).map(b => Math.round(b.getBoundingClientRect().width));
  window.__seen = { tabs: tabs.map(t => t.kind), keys: !!k && !k.hidden && k.offsetParent !== null, widths: bw,
                    whole: [...document.querySelectorAll('#mobar > button')].every(b => b.scrollWidth <= b.clientWidth),
                    display: getComputedStyle(document.getElementById('mobar')).display,
                    bKeys: !!document.getElementById('bKeys'), w: innerWidth };
  return window.__seen.keys && window.__seen;
}, null, { timeout: 30000, polling: 500 }).then(h => h.jsonValue())
  .catch(async () => (await phone.evaluate(() => window.__seen)) || {});
ok(mob.display === 'flex' && !mob.bKeys,
   `the phone bar carries the keys, and the strip has no ⌨ anywhere to hide (${JSON.stringify(mob)})`);
// On a phone the band at the terminal's foot is the hot bar:
// the keys of the terminal in front in a line that scrolls, Links
// standing still at its end, and nothing floating over the terminal.
await section("On a phone the band at the terminal's foot is the hot bar", async () => {
  // Its ends are marked in the frame after it draws (drawKeys), so a line
  // that runs past its end is read once that frame has been: read the
  // instant Links showed, a slow frame had the arrow not yet there.
  await phone.waitForFunction(() => { const h = document.getElementById('mHot');
    return h.scrollWidth <= h.clientWidth || h.classList.contains('chr'); }, null, { timeout: 5000 }).catch(() => {});
  const band = await phone.evaluate(() => { const h = document.getElementById('mHot'), bar = document.getElementById('mobar');
    const ends = [...bar.querySelectorAll(':scope > button')].filter(b => b.offsetParent !== null);
    return { keys: [...h.querySelectorAll('button')].filter(b => !b.hidden).map(b => b.textContent.trim()).join(' '), shown: !h.hidden && h.offsetParent !== null,
             ends: ends.map(b => b.id), words: ends.map(b => b.querySelector('.mw') ? getComputedStyle(b.querySelector('.mw')).display : 'none'), labels: ends.map(b => b.getAttribute('aria-label') || ''),
             chain: !!document.querySelector('#mLinks svg'),
             tall: [...bar.querySelectorAll('button')].filter(b => b.offsetParent !== null).every(b => b.getBoundingClientRect().height >= 30 && b.getBoundingClientRect().width >= 30),
             inBar: ends.every(b => b.getBoundingClientRect().right <= innerWidth + 1), scrolls: h.scrollWidth > h.clientWidth,
             // ...as the dock's line reads: its end faded with the arrow where more keys lie past it, the two presses still, to the arrow's right.
             arrow: h.classList.contains('hscroll') && h.classList.contains('chr') && !h.classList.contains('chl') && getComputedStyle(h, '::after').content.includes('\u203a'),
             faded: getComputedStyle(h).maskImage !== 'none' || getComputedStyle(h).webkitMaskImage !== 'none',
             after: ends.every(b => b.getBoundingClientRect().left >= h.getBoundingClientRect().right - 1),
             overlay: [...document.querySelectorAll('.slot.ownterm .xhot')].filter(x => getComputedStyle(x).display !== 'none').length }; });
  ok(band.shown && band.keys.startsWith('Esc Tab ↑ ↓ ^C ^D PgUp PgDn ') && / \^Z /.test(band.keys) && / \| /.test(band.keys) && band.ends.join() === 'mLinks' && band.chain
     && band.words.every(d => d === 'none') && band.labels.every(Boolean)
     && band.tall && band.inBar && band.overlay === 0 && (!band.scrolls || (band.arrow && band.faded)) && band.after,
     `phone: the band at a shell's foot is its hot bar, a line of its keys (the hot ones, then the rest of the key table) that reads as the dock's line does, a faded end and its arrow where more lie past it, Links with the chain's picture still at the arrow's right, with no Commands press beside it, and nothing floats over the terminal (${JSON.stringify(band)})`);
});
ok((mob.widths || []).length === 1 && mob.whole && !(await phone.$('#mMacros')) && !(await phone.$('#macpanel')),
   `...Links is the one press at its end, not cut, and there is no Commands panel (${JSON.stringify(mob.widths)})`);
// A truncated version string answers nothing, so where it will not fit the
// About control carries the word instead, and exactly one of the two, never
// both: showing the label on a desktop as well stacked it under the version
// and doubled the button's height.
ok(await phone.$eval('#bAbout .alab', el => getComputedStyle(el).display !== 'none')
   && await phone.$eval('#bAbout #build', el => getComputedStyle(el).display === 'none'),
   'a narrow header shows About as the word, not as a version it would have to cut');
ok(await page.$eval('#bAbout .alab', el => getComputedStyle(el).display === 'none')
   && await page.$eval('#bAbout #build', el => getComputedStyle(el).display !== 'none'),
   '...and a wide one shows the version, with no second label under it');
// Links wants a terminal under it, and the tab that was open got ended
// above, so put a shell there.
await phone.evaluate(() => {
  const shell = t => t.kind === 'term' && !t.arg.startsWith('claude:');
  if (!tabs.some(shell)) newShell();
  dockPlace(tabs.find(shell));      // a shell in the dock, in front; dockShow
  render();                         // would put it down if it already was
});
// Links, always there: its list opens over the band,
// saying so where the terminal shows none, and the next press puts it away.
await phone.click('#mLinks');
const lk = await phone.evaluate(() => { const b = document.getElementById('mLinksBox'), bar = document.getElementById('mobar');
  return { shown: !b.hidden, text: b.textContent.replace(/\s+/g, ' ').trim().slice(0, 80), over: b.getBoundingClientRect().bottom <= bar.getBoundingClientRect().top + 1,
           inside: b.getBoundingClientRect().left >= 0 && b.getBoundingClientRect().right <= innerWidth + 1, said: document.getElementById('mLinks').getAttribute('aria-expanded') }; });
ok(lk.shown && /^Links on this terminal/.test(lk.text) && lk.over && lk.inside && lk.said === 'true', `phone: Links lists what the terminal shows over the band, or that it shows none (${JSON.stringify(lk)})`);
await phone.click('#mLinks');
ok(await phone.$eval('#mLinksBox', b => b.hidden), '...and the next press puts the list away');
// Claude on a project with a transcript opens the Resume/New chooser, which
// must be visible on a phone (it once shared the hidden pin menu's class).
// A Claude session runs on a NODE, so the chooser is what the press
// opens when one COULD start; a project with no node gets the reason under
// the row instead, which is agent.mjs's. So alpha gets a node reporting a
// session half good enough to take one, for as long as this block needs it.
const bapi = async (path, body, hdrs) => (await fetch(URL.replace(/\/$/, '') + path, {
  method: body ? 'POST' : 'GET',
  headers: { ...OWNER, ...(hdrs || {}) },
  ...(body ? { body: JSON.stringify(body) } : {}) })).json();
const deskbox = await bapi('/api/v1/nodes', { action: 'enroll', name: 'deskbox' });
const deskAgent = await bapi('/api/v1/agent/enroll', { user: 'bb', version: 'harness', census: {
    cpu: 2, mem_mb: 4096, arch: 'x86_64', system: 'linux',
    session: { up: true, term: true, user: 'bb',
               workspace: true, writable: true, boot: '9.9', up_s: 5000 }, ...holdsAgents({ claude: '1.0.0' }) } },
  { Authorization: 'Bearer ' + deskbox.token });
// ...with alpha's synced copy there, as its agent's heartbeat says;
// its answer is a 204 when there is no job, so the body is not read.
await fetch(URL.replace(/\/$/, '') + '/api/v1/agent/work', { method: 'POST',
  headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + deskAgent.token },
  body: JSON.stringify({ sample: { cpu_pct: 1, mem_mb: 4096, mem_used_mb: 512,
    sync: { alpha: { ready: true, rev: 1 } } }, running: [], wait: 0 }) });
await bapi('/api/prefs', { project: 'alpha', node: deskbox.id });
// ...with the tester signed in to Claude there, as that node would have
// reported it: a Claude press on a node with no sign-in offers the sign-in
// instead of Resume and New conversation, which is signin.mjs's to show.
await section("with the tester signed in to Claude there, as that node would have", async () => {
  const rec = `${DIR}/home/.claude/.bb-grant.json`;
  const d = JSON.parse(readFileSync(rec, 'utf8'));
  d.nodes[deskbox.id] = { email: 'tester@example.com', plan: 'max', at: 1 };
  writeFileSync(rec, JSON.stringify(d));
});
// Under a full run this wait has crashed the file more than once: a
// node is live for LIVE_S after its hello, and a slow box can spend that
// before the poll reads deskbox back. So the hello is repeated between
// shorter waits rather than one long wait on a liveness that lapses.
const deskboxCensus = { cpu: 2, mem_mb: 4096, arch: 'x86_64', system: 'linux',
  session: { up: true, term: true, user: 'bb',
             workspace: true, writable: true, boot: '9.9', up_s: 5000 }, ...holdsAgents({ claude: '1.0.0' }) };
for (let tries = 0; ; tries++){
  try {
    await refreshUntil(phone, () => (state?.projects || [])
      .find(p => p.name === 'alpha')?.session_at === 'deskbox', { timeout: 30000 });
    break;
  } catch (e) {
    if (tries >= 3) throw e;
    await bapi('/api/v1/agent/hello', { census: deskboxCensus, version: 'harness', running: [] },
               { Authorization: 'Bearer ' + deskbox.token });
  }
}
// Pressed IN THE PAGE rather than through Playwright's click. The click waits
// for the button to be "visible, enabled and stable", and this row is redrawn
// by every poll, so under a full run the wait ran out and took the whole file
// with it: five times before this, always green when run alone, which is the
// worst shape a test has. Nothing here is about hit-testing the button,
// only about what pressing it opens.
await phone.evaluate(() => openProjectsTab());
await phone.waitForSelector('.pgrid .pcard[data-row="alpha"] [data-c]', { timeout: 15000 });
const pressAlpha = () => phone.$eval('.pgrid .pcard[data-row="alpha"] [data-c]', b => b.click());
// Waited for by the condition openClaude() ACTUALLY branches on, which the
// wait above is not: session_at says only that there is a node a session
// could run on. The press opens the Resume/New chooser when the project has
// a transcript AND this account's claude session is not in state.sessions;
// with a live one listed it starts a session straight away and no chooser is
// ever drawn, which is the timeout that has taken this whole file down under
// a full run on both the node and the container. Waiting on last_claude
// alone was tried and was half the fact.
// The transcript this needs is written HERE rather than relied on from the
// harness's setup. The chooser is offered only for a project that already had
// a conversation, and ~/.claude/projects becomes a link onto the share once a
// node's account is synced, which orphans the fixture written before the
// server started. Depending on it made this file's result depend on which
// other files ran first: green alone, and a crash that took the whole file
// down under a full run, on the node and in the container alike. What is
// being tested is what the press opens, so the precondition is this file's to
// establish.
mkdirSync(`${DIR}/home/.claude/projects/${`${DIR}/ws/alpha`.replace(/\//g, '-')}`,
          { recursive: true });
writeFileSync(`${DIR}/home/.claude/projects/${`${DIR}/ws/alpha`.replace(/\//g, '-')}`
              + '/bbbbbbbb-0000-4000-8000-00000000c0de.jsonl',
              '{"type":"user","message":{"role":"user","content":"hello"}}\n');
// Another agent's last conversation is offered back as Claude's is:
// the row carries each one's newest, from the <agent>/
// folder its Stop hook copies a session's log into.
mkdirSync(`${DIR}/home/.claude/projects/${`${DIR}/ws/alpha`.replace(/\//g, '-')}/codex`, { recursive: true });
writeFileSync(`${DIR}/home/.claude/projects/${`${DIR}/ws/alpha`.replace(/\//g, '-')}/codex/01a168f4-0000-7000-8000-00000000c0de.jsonl`,
              '{"type":"session_meta"}\n');
const lastCodex = await phone.waitForFunction(() => (state?.projects || []).find(x => x.name === 'alpha')?.last_agents?.codex?.id || null,
                                              null, { timeout: 20000 }).then(h => h.jsonValue()).catch(() => null);
ok(lastCodex === '01a168f4-0000-7000-8000-00000000c0de',
   `a space's row carries ChatGPT's last conversation for its Resume (${lastCodex})`);
const chooserReady = () => phone.evaluate(() => {
  const p = (state?.projects || []).find(x => x.name === 'alpha');
  return { last_claude: !!p?.last_claude, why: p?.session_why || '',
           mine: myAgentSession('', 'alpha'), live: [...liveSessions()] };
});
await phone.waitForFunction(() => {
  const p = (state?.projects || []).find(x => x.name === 'alpha');
  return !!p?.last_claude && !liveSessions().has(myAgentSession('', 'alpha'));
}, null, { timeout: 20000 }).catch(async () => {
  console.log('[diag] chooser precondition never held:', JSON.stringify(await chooserReady()));
});
// One of them given a label and a note first, for the pulldown to
// name it by and say under it.
const named = await phone.evaluate(async () => {
  const r = ((await (await fetch('/api/transcripts?project=alpha')).json()).rows || []).find(x => x.first && (x.agent || 'claude') === 'claude');
  if (!r) return '';
  for (const [action, text] of [['label', 'The phone walk'], ['note', 'left off at the dock']])
    await postJSON('/api/transcripts', { project: 'alpha', id: r.id, action, text });
  return r.id;
});
await pressAlpha();
// The press can land on a row the poll is replacing under load, and then
// opens nothing; a press that opened nothing is pressed again, and one
// that did is left alone, since a second press would close the chooser.
await phone.waitForSelector('.resumemenu', { timeout: 5000 }).catch(async () => {
  await pressAlpha();
  await phone.waitForSelector('.resumemenu', { timeout: 10000 });
});
// Its Resume band reads your conversations as it opens.
await phone.waitForFunction(() => document.querySelector('.resumemenu #rmConvSel'), null, { timeout: 10000 }).catch(() => {});
// One pulldown of them and one press, not a row and a button each.
const chooser = await phone.$eval('.resumemenu', el => ({ shown: getComputedStyle(el).display !== 'none',
  start: [...el.querySelectorAll('.rmline:not(.rmconv) button')].map(b => b.textContent.trim()),
  picks: el.querySelectorAll('#rmConvSel option').length,
  resume: [...el.querySelectorAll('.rmconv button')].map(b => b.textContent.trim()), text: el.textContent.trim().slice(0, 120) }));
ok(chooser.shown && chooser.start.join() === 'New' && chooser.picks >= 1 && chooser.resume.join() === 'Resume',
   `phone: Claude on a space with history shows New, and its conversations to resume in one pulldown with one press (${chooser.start.join(' | ')}; ${chooser.picks} to pick from; ${chooser.resume.join(' | ')}; ${chooser.text})`);
// ...each said by its label, or its first words, its agent and when; the
// picked one's note under it, and the way to all of them.
if (named){
  await phone.selectOption('.resumemenu #rmConvSel', named);
  await phone.waitForFunction(() => /left off at the dock/.test(document.querySelector('.resumemenu .rmnote')?.textContent || ''), null, { timeout: 10000 }).catch(() => {});
  const pick = await phone.evaluate(() => { const m = document.querySelector('.resumemenu'), s = m?.querySelector('#rmConvSel');
    return { picked: s?.selectedOptions[0]?.textContent || '', note: m?.querySelector('.rmnote')?.textContent || '', cv: m?.querySelector('[data-cv]')?.dataset.cv || '',
             all: m?.querySelector('[data-rmall]')?.textContent.trim() || '', wide: m ? m.scrollWidth > m.clientWidth + 1 : null }; });
  ok(/^The phone walk · Claude · /.test(pick.picked) && /left off at the dock/.test(pick.note) && pick.cv === named && /^(All \d+ conversations|Your conversation here)$/.test(pick.all) && pick.wide === false,
     `phone: a labeled conversation is picked by its label with its agent and when, its note under it, Resume pointed at it, and a link to all of them (${JSON.stringify(pick)})`);
  // An agent whose program goes on with a conversation only in the tree
  // it was recorded in (its row says so): Resume opens it in the slot it
  // was recorded in, never the lowest free, and while that slot's
  // session runs the band says which to end in the press's place.
  // The poll is held for this and the part after it: each plants a word on
  // the agent's row in the page's own table, and a status read landing in
  // a wait below made the table anew, so the band was drawn from a row
  // without it (the slot said 1 where 2 was planted, in WebKit under load).
  await holdPoll(phone);
  const bound = await phone.evaluate(async (id) => {
    const a = agentById(rmAgent.agent), was = a.resumeSameTree, row = rmConvs.rows.find(r => r.id === id), slotWas = row.slot;
    const settle = () => new Promise(r => setTimeout(r, 200));
    a.resumeSameTree = true; row.slot = 2;
    placeResumeMenu(); await settle();
    const free = { said: slotWas, slot: document.querySelector('.resumemenu [data-cv]')?.dataset.slot || '', to: resumeSlot(rmConvs.project, a.id, row) };
    const real = mySlots;
    mySlots = p => [...real(p), { agent: a, slot: 2, row: { name: 'held', claude: {} } }];
    placeResumeMenu(); await settle();
    const held = { press: !!document.querySelector('.resumemenu [data-cv]'), says: document.querySelector('.resumemenu .rmconv .rmin')?.textContent || '', to: resumeSlot(rmConvs.project, a.id, row) };
    mySlots = real; a.resumeSameTree = was; row.slot = slotWas;
    const loose = resumeSlot(rmConvs.project, a.id, { ...row, slot: 2 });
    placeResumeMenu(); await settle();
    return { free, held, loose, lowest: freeSlot(rmConvs.project, a.id), back: document.querySelector('.resumemenu [data-cv]')?.dataset.slot || '' };
  }, named);
  ok(bound.free.said >= 1 && bound.free.slot === '2' && bound.free.to.slot === 2 && !bound.held.press && /^goes on only in \S+ 2, where it was recorded: end that session to resume this$/.test(bound.held.says)
     && bound.held.to.slot === 0 && bound.held.to.held === 2 && bound.loose.slot === bound.lowest && bound.back === String(bound.lowest),
     `a conversation of an agent bound to its tree resumes in the slot it was recorded in, and says which session to end while that one runs; any other agent's takes the lowest free (${JSON.stringify(bound)})`);
  // A slot handed to a start of this account is taken before any row
  // says so: the next New is drawn as the one after it, and End gives it
  // back.
  const just = await phone.evaluate(() => {
    const a = agentById(rmAgent.agent), proj = rmConvs.project, first = freeSlot(proj, a.id);
    slotHold(proj, a.id, first);
    const next = freeSlot(proj, a.id), bound = (() => { const was = a.resumeSameTree; a.resumeSameTree = true; const r = resumeSlot(proj, a.id, { slot: first }); a.resumeSameTree = was; return r; })();
    slotLetGo(proj, a.id, first);
    const later = freeSlot(proj, a.id);
    return { first, next, bound, later, kept: (state.slot_holds || []).length };
  }).finally(() => freePoll(phone));
  ok(just.first >= 1 && just.next !== just.first && just.bound.slot === 0 && just.bound.held === just.first && just.later === just.first && just.kept === 0,
     `a slot held for a start is taken until the poll has its row: the next start is drawn as another, and it is free again once the hold is let go (${JSON.stringify(just)})`);
}
// Which slot a start takes is the server's answer, so two pages of one
// account asking in the same moment get two: each page alone would have
// named the first, from a poll that shows nothing running. The tab each
// would open is recorded in its place, so no session starts here.
await section("two starts a moment apart get two slots", async () => {
  const asks = pg => pg.evaluate(async () => {
    const real = launchAgent, got = [];
    launchAgent = (id, name, node, model, effort, conv, slot) => { got.push(slot); slotHold(name, id, slot); };
    try { await launchFree(agentFirst().id, 'gamma', ''); }
    finally { launchAgent = real; }
    return { got, agent: agentFirst().id };
  });
  const [one, two] = await Promise.all([asks(page), asks(phone)]);
  ok([...one.got, ...two.got].sort().join() === '1,2',
     `a New from each of two pages of one account at once starts in two slots (${JSON.stringify({ one: one.got, two: two.got })})`);
  // ...and each page draws both as taken once it has read, its own and the
  // other page's.
  const drawn = async pg => {
    await refreshUntil(pg, () => (state.slot_holds || []).filter(h => h.project === 'gamma').length === 2, { timeout: 10000 }).catch(() => {});
    return pg.evaluate(id => ({ holds: (state.slot_holds || []).filter(h => h.project === 'gamma').map(h => h.slot).sort().join(), free: freeSlot('gamma', id) }), one.agent);
  };
  const [d1, d2] = [await drawn(page), await drawn(phone)];
  ok(d1.holds === '1,2' && d2.holds === '1,2' && d1.free === 3 && d2.free === 3,
     `...and both pages count the two as taken, the other page's too, so the next New is drawn as the third (${JSON.stringify({ d1, d2 })})`);
  // A third and a fourth ask: the cap is three a person, and the fourth
  // is told so in the server's words, with nothing opened.
  // (Asked by the suite itself: a refusal's status is an error in a
  // page's console, and this one is the answer under test.)
  const post = async () => (await fetch(URL.replace(/\/$/, '') + '/api/agent/slot', { method: 'POST', headers: OWNER,
    body: JSON.stringify({ project: 'gamma', agent: one.agent }) })).json();
  const more = [await post(), await post()];
  ok(more[0].slot === 3 && !more[1].slot && /lets each person run 3 .* sessions at once .* 0 of yours are running and 3 are starting/.test(more[1].error || ''),
     `...a third takes the third, and a fourth is refused by the space's cap in a sentence (${JSON.stringify(more)})`);
  // Ending a session by its name gives its slot back at once: the second
  // one's here, and the next ask takes it though the third is still held.
  const back = await page.evaluate(async id => {
    const name = myAgentSession(id, 'gamma', 2);
    await postJSON('/api/session', { action: 'kill', session: name });
    return (await postJSON('/api/agent/slot', { project: 'gamma', agent: id })).slot;
  }, one.agent);
  ok(back === 2, `...and a session ended by its name frees its slot for the next start at once (${back})`);
  // The three held here are let go, so nothing after this meets them.
  await page.evaluate(async id => {
    for (const n of [1, 2, 3]) await postJSON('/api/session', { action: 'kill', session: myAgentSession(id, 'gamma', n) });
  }, one.agent);
  await Promise.all([page, phone].map(pg => refreshUntil(pg, () => !(state.slot_holds || []).length, { timeout: 10000 }).catch(() => {})));
});
// Resume lists the agent Start has picked: another agent picked never
// offers Claude's conversations, only its own, or says it has none yet
// with the way to all of them.
await section("Resume lists the agent Start has picked", async () => {
  // The poll is held, as in the section after this one: a second agent is
  // planted on the node in the page's own state, and a status read landing
  // in a wait below put the node's real agents back, so Start drew no
  // pulldown and the pick of it ended this part (25 sightings under load).
  await holdPoll(phone);
  const other = await phone.evaluate(async () => {
    const m = () => document.querySelector('.resumemenu');
    const opts = () => [...(m()?.querySelectorAll('#rmConvSel option') || [])].map(o => o.textContent);
    // The fixture's node carries Claude alone: a second agent on it, as
    // a node with two installed has, picked in Start's pulldown.
    const p = state.projects.find(x => x.name === 'alpha'), n = (p?.session_nodes || []).find(x => x.where === 'node');
    const had = n?.agents, add = agentsLive().find(a => a.id !== 'claude');
    if (!n || !add) return { same: opts(), other: '', node: !!n };
    n.agents = ['claude', add.id];
    placeResumeMenu();
    await new Promise(r => setTimeout(r, 200));
    const same = opts(), sel = m()?.querySelector('#rmAgentSel');
    sel.value = add.id; sel.dispatchEvent(new Event('change'));
    await new Promise(r => setTimeout(r, 200));
    const said = { other: add.name, opts: opts(), state: [...(m()?.querySelectorAll('.rmgroup .rmstate') || [])].map(e => e.textContent).join(' | '), all: !!m()?.querySelector('[data-rmall]') };
    const back = m()?.querySelector('#rmAgentSel'); if (back){ back.value = 'claude'; back.dispatchEvent(new Event('change')); }
    await new Promise(r => setTimeout(r, 200));
    const backOpts = opts().length;
    n.agents = had; placeResumeMenu();
    await new Promise(r => setTimeout(r, 200));
    return { same, ...said, back: backOpts };
  }).finally(() => freePoll(phone));
  ok(other.other && other.same.length && other.same.every(o => / · Claude · /.test(o)) && other.opts.every(o => o.includes(` · ${other.other} · `))
     && (other.opts.length || (other.state.includes(`No ${other.other} conversation here yet: one started here is kept to go on with.`) && other.all)) && other.back === other.same.length,
     `phone: Resume lists only the agent Start has picked: another agent shows its own or says it has none yet, never Claude's (${JSON.stringify(other)})`);
});
// A Resume press from the Sessions view on another agent's row turns
// Start to that agent, so the band is its own and never another agent's
// newest picked in its place; an agent not on the node is said and the
// chooser is not left open on another.
await section("A Resume press from the Sessions view turns Start to the row's agent", async () => {
  // The poll is held: this plants a second agent on the node in the page's
  // own state, and a status read landing in the wait below put the node's
  // real agents back, so Start turned to Claude and showed its conversation.
  await holdPoll(phone);
  const r = await phone.evaluate(async () => {
    const m = () => document.querySelector('.resumemenu');
    const p = state.projects.find(x => x.name === 'alpha'), n = (p?.session_nodes || []).find(x => x.where === 'node');
    const add = agentsLive().find(a => a.id !== 'claude');
    if (!n || !add) return { skip: true };
    const had = n.agents;
    closeResumeMenu();
    n.agents = ['claude', add.id];
    resumeConversation('alpha', 'conv-not-here-0001', 0, null, add.id);
    // Until the dialog has read the conversations here, not a fixed wait:
    // a loaded machine took longer than 400 ms over the read, and the band
    // still said it was reading.
    for (let i = 0; i < 150 && !(m() && rmConvs.project === 'alpha' && (rmConvs.rows !== null || rmConvs.error)); i++) await new Promise(r => setTimeout(r, 100));
    await new Promise(r => setTimeout(r, 200));
    const on = { agent: rmAgent.agent, open: !!m(), opts: [...(m()?.querySelectorAll('#rmConvSel option') || [])].map(o => o.textContent), state: m()?.querySelector('.rmgroup .rmstate')?.textContent || '' };
    closeResumeMenu();
    n.agents = ['claude'];
    const said = [];
    const was = window.notify; window.notify = (t, bad) => { said.push([t, !!bad]); return was(t, bad); };
    resumeConversation('alpha', 'conv-not-here-0001', 0, null, add.id);
    await new Promise(r => setTimeout(r, 400));
    window.notify = was;
    const off = { open: !!m(), said };
    closeResumeMenu();
    n.agents = had; rmAgent = { project: '', agent: '' };
    return { other: add.name, on, off };
  }).finally(() => freePoll(phone));
  const resumeSaid = "phone: Resume from the Sessions view on another agent's row turns Start to that agent and shows its own band, and one not on the node is said, not another agent's conversation";
  if (r.skip) skip(resumeSaid, 'no second coding agent is live on the node here');
  else ok(r.on.agent !== 'claude' && r.on.open && r.on.opts.length === 0 && r.on.state.startsWith(`No ${r.other} conversation here yet`)
     && !r.off.open && r.off.said.some(([t, bad]) => bad && /is not installed on|is not on/.test(t)),
     `${resumeSaid} (${JSON.stringify(r)})`);
});
// ...where it can be seen. Pressing Claude on a project whose session has
// ended opens this and NOTHING ELSE, so one drawn out of sight is a press
// with no visible result, which is what bug #65 was reported as. It is a
// dialog over the page, so wherever the page under it is scrolled it is on
// the screen.
//
// Set up properly or this asserts nothing: the row has to be at the bottom
// edge before the press, and the press has to be dispatched rather than
// clicked, because Playwright scrolls a target into view for you and would
// undo the very thing being reproduced.
// Put it away again, where the check above has not already closed it.
if (await phone.$('.resumemenu [data-rmclose]')) await phone.click('.resumemenu [data-rmclose]');
await phone.waitForFunction(() => !document.querySelector('.resumemenu'));
// A window short enough that the row is at the bottom edge, which is the
// only shape in which the chooser has nowhere to be drawn; on a tall one it
// lands on screen whatever this does, and the assertion would be vacuous.
// The press is DISPATCHED rather than clicked, because Playwright scrolls a
// target into view for you and would undo the thing being reproduced.
await phone.setViewportSize({ width: 400, height: 300 });
// The card is on the Projects page now, in the pane: shown,
// then scrolled so its Claude button sits at the scroller's bottom edge.
await phone.evaluate(() => { openProjectsTab(); });
await phone.waitForSelector('.pgrid .pcard[data-row="alpha"] [data-c]', { timeout: 15000 });
await phone.evaluate(() => {
  const btn = document.querySelector('.pgrid .pcard[data-row="alpha"] [data-c]');
  let side = btn.parentElement;
  while (side && !(side.scrollHeight > side.clientHeight + 4 && /auto|scroll/.test(getComputedStyle(side).overflowY))) side = side.parentElement;
  if (side) side.scrollTop += btn.getBoundingClientRect().bottom - side.getBoundingClientRect().bottom + 6;
});
await phone.evaluate(() => document.querySelector('.pgrid .pcard[data-row="alpha"] [data-c]').click());
await phone.waitForSelector('.resumemenu', { timeout: 10000 });
// Where it rests, not where it is mid-entrance: a dialog's box grows into
// place, and where it stops is what the operator sees.
// Waited for and measured in one look: in two, a redraw between them
// swapped the box (rmPut) and the measure read the old one, detached, 0 by
// 0 and outside #rmModal.
const rest = await (await phone.waitForFunction(() => { const el = document.querySelector('#rmModal:not([hidden]) .resumemenu');
  if (!el || !el.isConnected || el.getAnimations().some(a => a.playState === 'running')) return null;
  const m = el.getBoundingClientRect();
  return { top: Math.round(m.top), bottom: Math.round(m.bottom), inner: innerHeight, dialog: !!el.closest('#rmModal'),
           in: m.top >= 0 && m.bottom <= innerHeight + 1 }; }, null, { timeout: 10000 })).jsonValue();
ok(rest.in && rest.dialog, `...a dialog over the page, wholly on the screen however the page under it is scrolled (${JSON.stringify(rest)})`);
await phone.setViewportSize({ width: 400, height: 800 });
// The node's heartbeat moves the figures on its line, at every one on a
// real node. The dialog is brought up to date where it is: put in again
// whole, its New and its pulldowns were new elements each time, so a
// pulldown open at the time shut and a press the heartbeat landed inside
// did nothing.
const deskBeat = cpu => fetch(URL.replace(/\/$/, '') + '/api/v1/agent/work', { method: 'POST',
  headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + deskAgent.token },
  body: JSON.stringify({ sample: { cpu_pct: cpu, mem_mb: 4096, mem_used_mb: 512,
    sync: { alpha: { ready: true, rev: 1 } } }, running: [], wait: 0 }) });
const rmLine = () => phone.evaluate(() => document.querySelector('.resumemenu .rmfacts')?.textContent || '');
await phone.waitForFunction(() => rmConvs.rows !== null && !!document.querySelector('.resumemenu select'), null, { timeout: 10000 });
await phone.evaluate(() => { const m = document.querySelector('.resumemenu'), s = m.querySelector('select');
  m.__kept = 1; m.querySelector('[data-anew]').__kept = 1; s.__kept = 1; s.focus(); });
await deskBeat(37);
await refreshUntil(phone, () => /cpu 37%/.test(document.querySelector('.resumemenu .rmfacts')?.textContent || ''), { timeout: 15000 });
const beaten = await phone.evaluate(() => { const m = document.querySelector('#rmModal:not([hidden]) .resumemenu');
  return { box: m?.__kept === 1, anew: m?.querySelector('[data-anew]')?.__kept === 1, sel: m?.querySelector('select')?.__kept === 1,
           focus: document.activeElement?.__kept === 1 && document.activeElement.tagName === 'SELECT' }; });
ok(beaten.box && beaten.anew && beaten.sel && beaten.focus,
   `the Start dialog is brought up to date where it is when its node's figures move: the same box, the same New, the same pulldown with the focus still in it (${JSON.stringify({ ...beaten, line: await rmLine() })})`);
// New opens it at once, on the model and effort under Start: pressed with
// a heartbeat landing between the press and its release.
const anewAt = await phone.$eval('.resumemenu [data-anew]', b => { const r = b.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; });
await phone.mouse.move(anewAt.x, anewAt.y);
await phone.mouse.down();
await deskBeat(52);
await refreshUntil(phone, () => /cpu 52%/.test(document.querySelector('.resumemenu .rmfacts')?.textContent || ''), { timeout: 15000 });
await phone.mouse.up();
await phone.waitForFunction(() => tabs.some(t => t.arg === 'claude:alpha') && tabOf(panes[1])?.arg === 'claude:alpha' && dockUp, null, { timeout: 60000 })
  .catch(async e => { throw new Error(`${String(e.message).split('\n')[0]}: New was pressed and no session opened (${JSON.stringify(await phone.evaluate(() => ({
    menu: !!document.querySelector('#rmModal:not([hidden]) .resumemenu'), resumeFor, open: [...document.querySelectorAll('.modal:not([hidden])')].map(x => x.id),
    tabs: tabs.map(t => t.arg), dockUp })))})`); });
ok(true, 'phone: New conversation opens the Claude tab in the dock, pulled up, a heartbeat landing inside the press');
// ...and alpha goes back to having no node, which is how every other file
// here finds it.
await bapi('/api/prefs', { project: 'alpha', node: '' });
await bapi('/api/v1/nodes', { action: 'retire', id: deskbox.id });
// No strip: the terminals are the dock's line.
ok(await phone.evaluate(() => !document.getElementById('tabbar'))
   && await phone.$eval('#pane1 .dockline', el => getComputedStyle(el).display !== 'none'),
   "on a phone the terminals are the dock's line, as at a desk (R218 step 4)");

// Picking a session on the phone's Sessions page opens its terminal in the
// dock, up over the page. (The desktop half ended both
// fixture sessions above, so make one to pick.)
tmuxNew('shell-7');
await phone.evaluate(() => { railGo('sessions'); refresh(); });
await phone.waitForFunction(() => document.querySelector('.sesstbl [data-go="shell-7"]'), { timeout: 15000 });
await phone.click('.sesstbl [data-go="shell-7"]');
await phone.waitForFunction(() => sessionOf(tabOf(panes[1])?.arg || '') === 'shell-7' && dockUp, { timeout: 10000 }).catch(() => {});
ok(await phone.evaluate(() => sessionOf(tabOf(panes[1])?.arg || '') === 'shell-7' && dockUp),
   'picking a session on the phone opens its terminal in the dock');

// Keys over a document tab: not in the bar at all, so what is left has
// the room.
await phone.evaluate(() => openNotebook('alpha'));
await phone.waitForFunction(() => tabOf(panes[active])?.kind === 'notebook');
ok(await phone.$eval('#mLinks', b => b.hidden && getComputedStyle(b).display === 'none') && await phone.$eval('#mHot', b => b.hidden), 'the keys and Links leave the bar over a document tab');
ok(await phone.$$eval('#mobar > button', bs => bs.filter(b => b.offsetWidth).every(b => b.scrollWidth <= b.clientWidth + 1)),
   '...and what is left is not cut short');
// A Claude tab is a terminal, but not one to type keys or macros into: they
// go to a conversation with its own idea of what a keystroke means.
await phone.evaluate(() => {
  const t = tabs.find(x => x.kind === 'term' && x.arg.startsWith('claude:'));
  if (t) { dockPlace(t); render(); }
});
ok(await phone.evaluate(() => !tabs.some(t => t.arg.startsWith('claude:')))
   || (await phone.$eval('#mLinks', b => !b.hidden)
       && /^Esc Tab ⇧Tab ↑ ↓ ⏎ \^C PgUp PgDn$/.test(await phone.$eval('#mHot', h => [...h.querySelectorAll('button')].map(b => b.textContent.trim()).join(' ')))),
   '...and over a Claude tab the line has a coding agent\'s keys, and Links stays');

// With many open, the dock's line holds them all, scrolling along, and the
// one in front is marked; a − on one takes it off the line.
await phone.evaluate(() => { for (let i = 0; i < 6; i++) newShell(''); });
await phone.evaluate(() => dockShow(tabs.filter(t => t.kind === 'term').at(-1).id));
await phone.waitForFunction(() => document.querySelectorAll('#pane1 .dtab[data-id]').length === tabs.filter(t => t.kind === 'term').length
  && document.querySelector('#pane1 .dtab.on')?.dataset.id === panes[1], { timeout: 5000 });
ok(true, "the dock's line lists every terminal and marks the one in front");
const last = await phone.evaluate(() => panes[1]);
await phone.click(`#pane1 .dtab[data-id="${last}"] [data-min]`);
await phone.waitForFunction(id => !document.querySelector(`#pane1 .dtab[data-id="${id}"]`), last, { timeout: 5000 });
ok(true, '...and a terminal minimized from it leaves the line');

// A reload keeps the terminals on the dock's line, under the page.
await phone.reload();
await phone.waitForFunction(() => typeof state !== 'undefined' && state
  && document.querySelectorAll('#pane1 .dtab[data-id]').length > 0 && !!tabOf(panes[0]), { timeout: 20000 });
ok(true, 'a phone reload comes back with a page and the dock\'s terminals');
ok(phone.errors.length === 0, `phone: zero console errors${phone.errors.length ? ': ' + phone.errors.join(' | ') : ''}`);
await closePage(phone);

// ---- a tab that outlived its container ---------------------------------
// A browser left open across a restart still holds its Claude tabs, and a
// phone waking up reconnects its terminal, which spawns whatever the words
// name. Pruning the saved layout at boot cannot stop that, because the page
// never re-read it. So the URL carries the boot it was opened in, and bb-tty
// refuses to *start* a session for one from a previous run. Attaching to a
// session that is already there is untouched: that is how a tab comes back.
const BBTTY = join(dirname(fileURLToPath(import.meta.url)), '..', 'bb-tty');
const tty = (arg) => {
  try {
    return execFileSync(BBTTY, [arg], { env: { ...process.env,
      WORKSPACE: `${DIR}/ws`, DASHBOARD_STATE: `${DIR}/state` },
      stdio: ['ignore', 'pipe', 'pipe'] }).toString();
  } catch (e) { return String(e.stdout || '') + String(e.stderr || ''); }
};
ok(/before the container restarted/.test(tty('claude:alpha:b:not-this-boot')),
   'a Claude tab stamped with an older boot is refused rather than obeyed');
ok(/before the container restarted/.test(tty('claude:alpha')),
   '...and so is one with no stamp at all, since only the dashboard mints these');
// A name that is not a project, so this asks the question without starting
// anything: the point is only that the boot gate is a Claude rule.
ok(!/before the container restarted/.test(tty('shell:nosuchproject:1')),
   'a shell carries no stamp and never did: it is safe to recreate in place');

// The task line is what a session is doing, and only while it is doing it.
// It comes off the tmux pane title, which Claude sets as it goes and never
// clears, so an idle session kept showing the last thing it had been doing,
// with no age on it and nothing to expire it. "done: <whatever>" reads as a
// status and is a fossil.
// Drawn and read in one task, the poll's own rows put back after, so no
// read lands between.
await page.evaluate(() => railGo('sessions'));
await page.waitForFunction(() => tabOf(panes[0])?.kind === 'sessions');
const taskLines = await page.evaluate(() => {
  const seen = {}, keep = state.sessions;
  const rows = () => Array.from(document.querySelectorAll('.sesstbl .sessrow .sub'))
                          .map(d => d.textContent.trim());
  const s = (st, task) => ({name: 'claude-alpha', attached: false, cwd: '',
                            claude: {state: st, task}});
  state.sessions = [s('working', 'reading the emulator log')];
  renderSessionsInto(0);
  seen.working = rows();
  state.sessions = [s('waiting', 'reading the emulator log')];
  renderSessionsInto(0);
  seen.idle = rows();
  // An agent's two sessions on one space, by their slots' own names; two
  // accounts' first sessions there are the duplicates that carry a number.
  const two = (...names) => { state.sessions = names.map(name => ({name, attached: false, cwd: '', claude: {state: 'waiting', task: ''}}));
    return [...sessionLabels().values()]; };
  seen.slots = two('claude-alpha', 'claude-alpha~2');
  seen.accounts = two('u_0000000a~claude-alpha', 'u_0000000b~claude-alpha');
  state.sessions = keep;
  renderSessionsInto(0);
  return seen;
});
ok(taskLines.slots.join(' | ') === 'Claude: alpha | Claude 2: alpha',
   `an agent's second session on a space is named by its slot, as its card names it (${taskLines.slots.join(' | ')})`);
ok(taskLines.accounts.join(' | ') === 'Claude: alpha 1 | Claude: alpha 2',
   `...and two of one name are still told apart by a number (${taskLines.accounts.join(' | ')})`);
ok(taskLines.working.some(t => /working on: reading the emulator log/.test(t)),
   'a working session says what it is working on');
ok(!taskLines.idle.some(t => /emulator log/.test(t)),
   '...and an idle one says nothing, rather than the last thing it happened to do');

ok(page.errors.length === 0, `zero console errors${page.errors.length ? ': ' + page.errors.join(' | ') : ''}`);
// ---- a terminal tab closes when its session ends ------------------------
// bb-tty execs claude, so the pane's process IS the conversation: exiting it
// (Ctrl+C twice, /exit, a crash) ends the tmux session, and the tab used to be
// left holding a dead terminal until somebody pressed ✕. Nothing is lost by
// closing it: the transcript is on disk and the project's Claude button offers
// to resume it.
tmuxNew('shell-reaped');
await page.evaluate(() => openTab({kind: 'term', arg: 'shell:reaped'}));
await page.waitForFunction(() => tabs.some(t => t.arg === 'shell:reaped'),
                           null, { timeout: 15000 });
// Seen alive first: the rule is seen-then-gone, because "no session" is also
// true of a tab restored from a layout before anything has started.
await refreshUntil(page, () => seenLive.has('shell-reaped'), { timeout: 20000 });
ok(true, 'a terminal tab is noted once its session is actually running');
tmuxKill('shell-reaped');
await refreshUntil(page, () => !tabs.some(t => t.arg === 'shell:reaped'),
                   { timeout: 20000 });
ok(true, '...and the tab closes when that session ends');

// The case the transition rule exists for: a tab whose session has NEVER been
// seen is left alone, because that is what every tab looks like for a moment
// after a restore, and reaping those would wipe the strip at every boot.
await page.evaluate(() => openTab({kind: 'term', arg: 'shell:neverran'}));
await page.waitForFunction(() => tabs.some(t => t.arg === 'shell:neverran'),
                           null, { timeout: 15000 });
await page.evaluate(() => refresh());
await page.evaluate(() => refresh());
ok(await page.evaluate(() => tabs.some(t => t.arg === 'shell:neverran')),
   '...while one whose session was never seen is left where it is');
await page.evaluate(() => {
  const t = tabs.find(x => x.arg === 'shell:neverran');
  if (t) dropTab(t.id);
});

// ---- a new run of the container reloads the page ------------------------
// Whichever poll notices first. The status poll used to drop the Claude tabs
// that died with the container and open the changelog, and carry on with the
// code it had: the operator met the old Global rules dialog under the new
// version's notes. It reloads now, before the changelog, so the page is the
// new run's code and the changelog is opened by that page.
await section("a new run of the container reloads the page", async () => {
  await page.evaluate(() => { window.__before = 1; });
  const nav = page.waitForNavigation({ timeout: 20000 }).then(() => true).catch(() => false);
  await page.evaluate(async () => {
    while (refreshBusy) await new Promise(r => setTimeout(r, 50));   // a poll in flight would swallow the call
    bootSeen = 'the-run-before';
    refresh();
  });
  const reloaded = await nav;
  await ready(page);
  ok(reloaded && await page.evaluate(() => window.__before === undefined),
     `a restart the status poll notices reloads the page (${reloaded ? 'reloaded' : 'did not'})`);
});

await done(browser);
