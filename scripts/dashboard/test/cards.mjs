// The page's frame and what hangs off it: the doctor's dot and panel, the
// Projects page's cards, the Analysis tab and its gate, which build this is,
// the welcome panel, polls that do not stack, themes, the gear's logs, a
// project on several nodes, and dialogs that scroll.
import { launch, newPage, ok, done, ready, patience, openArchived, doctorFixture, animatedDuring, refreshUntil,
         holdPoll, freePoll, tmuxNew, tmuxKill, tmuxFmt, nbShown, URL, DIR, unfold, registerProject,
         saveDialog, sectSave, splitPick, until, quiet, settled, sleep, OWNER, section, REPO, SLUG, spaceSettings } from './lib.mjs';
import { writeFileSync, readFileSync, existsSync, rmSync, utimesSync,
         mkdirSync } from 'node:fs';
import { execFileSync } from 'node:child_process';

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 800 } });

// The page at a width just set, and a frame drawn at it: what listens for
// the phone's breakpoint runs before a frame's callbacks, so whatever it
// draws again is drawn by then.
const atWidth = async w => {
  await page.waitForFunction(w => innerWidth === w, w, { timeout: 10000 });
  await page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))));
};
// A card on its back (or on its front) with the turn over: neither face is
// still on the stylesheet's tween.
const turned = (sel, on = true) => page.waitForFunction(([s, on]) => {
  const c = document.querySelector(s);
  return !!c && c.classList.contains('flipped') === on
    && ![...c.querySelectorAll(':scope > .pcface')].some(f => f.getAnimations().length);
}, [sel, on], { timeout: 10000 }).catch(() => {});

// A card's link, lock, pin and the rest are on its back on the Projects
// page: Edit turns it over first, the way a thumb does.
const pjMenu = async name => {
  // An archived card is in the Archived fold at the page's foot: opened
  // first, and the card brought on screen, as a person scrolls to it.
  // Its heading pressed, as a person opens it, so it slides open to the
  // card's height rather than being set open under a height it had shut.
  await page.evaluate(n => { const c = document.querySelector(`.doc .projtab .pcard[data-row="${CSS.escape(n)}"]`);
    const fold = c?.closest('details.sect');
    if (fold && !fold.open) fold.querySelector(':scope > summary')?.click(); }, name);
  // The fold open and its slide over, where the card is in one.
  await page.waitForFunction(n => { const fold = document.querySelector(`.doc .projtab .pcard[data-row="${CSS.escape(n)}"]`)?.closest('details.sect');
    return !fold || (fold.open && !fold.getAnimations().length); }, name, { timeout: 10000 }).catch(() => {});
  await page.evaluate(n => document.querySelector(`.doc .projtab .pcard[data-row="${CSS.escape(n)}"]`)?.scrollIntoView({ block: 'center' }), name);
  await page.waitForFunction(n => { const r = document.querySelector(`.doc .projtab .pcard[data-row="${CSS.escape(n)}"]`)?.getBoundingClientRect();
    return !r || !(r.width || r.height) || (r.bottom > 0 && r.top < innerHeight); }, name, { timeout: 10000 }).catch(() => {});
  const pressed = Date.now();
  const turning = await page.evaluate(n => { const c = document.querySelector(`.doc .projtab .pcard[data-row="${CSS.escape(n)}"]`);
    if (c && !c.classList.contains('flipped')){ c.querySelector('.pcfront [data-pedit]')?.click(); return true; }
    return false; }, name);
  // On its back, the turn over: a press on the back lands on a face at rest.
  await page.waitForFunction(n => { const c = document.querySelector(`.doc .projtab .pcard[data-row="${CSS.escape(n)}"]`);
    return !c || (c.classList.contains('flipped') && ![...c.querySelectorAll(':scope > .pcface')].some(f => f.getAnimations().length)); }, name, { timeout: 10000 }).catch(() => {});
  // ...and the grid's own redraw behind it: flipCard draws the cards again
  // 450 ms after a turn, on a timer nothing on the page shows, and a box
  // opened on the back before it would be drawn over. The one pause here
  // that is a clock: what is left of that half second since the press.
  if (turning) await sleep(Math.max(0, 500 - (Date.now() - pressed)));
};await page.goto(URL);
await ready(page);
// Nostromo has one color that means chosen: what is lit is filled with the
// accent itself in both halves, never the scheme's second color, and no
// picture is loaded for it.
await section("Nostromo fills what is chosen with its accent", async () => {
  const got = [];
  for (const mode of ['', 'light']) got.push(await page.evaluate(m => {
    const h = document.documentElement;
    h.dataset.theme = 'nostromo'; if (m) h.dataset.mode = m; else delete h.dataset.mode;
    const px = v => { const e = document.createElement('i'); e.style.color = v; document.body.appendChild(e);
                      const c = getComputedStyle(e).color; e.remove(); return c; };
    const b = document.createElement('button'); b.className = 'primary'; b.style.transition = 'none';
    document.body.appendChild(b);
    const out = { fill: getComputedStyle(b).backgroundColor, accent: px('var(--accent)'), note: px('var(--note)'),
                  drawn: /url\(/.test(getComputedStyle(document.body, '::before').backgroundImage
                                     + getComputedStyle(document.querySelector('header')).backgroundImage) };
    b.remove();
    return out;
  }, mode));
  ok(got.every(g => g.fill === g.accent && g.fill !== g.note && !g.drawn),
     `a primary button is the accent in the dark half and the light one, and nothing is loaded behind the page (${JSON.stringify(got)})`);
  await page.evaluate(() => { delete document.documentElement.dataset.theme; delete document.documentElement.dataset.mode; });
});

// The header fits, at every width a phone comes in. It did not: measured at
// 320px it wanted 369px and overflowed by 57, and the uptime (the only item
// there that shrinks, because .meta clips) was squeezed away on the way,
// rendering "up 09:52:…", which is not a truncated number but a different one.
//
// Both halves are asserted, because they fail separately: a header that does
// not overflow can still contain something ellipsised, and that is what the
// operator saw.
await section("The header fits, at every width a phone comes in", async () => {
  const sizes = [320, 344, 360, 390, 412, 430, 768];
  const measured = [];
  for (const w of sizes){
    await page.setViewportSize({ width: w, height: 800 });
    await atWidth(w);
    measured.push(await page.evaluate(async () => {
      const h = document.querySelector('header');
      // A realistic value rather than whatever the fixture is up: the point is
      // the width the longest ordinary uptime needs.
      document.getElementById('uptime').textContent = 'up 9h 52m';
      await new Promise(r => requestAnimationFrame(r));
      return {
        w: window.innerWidth,
        over: h.scrollWidth - h.clientWidth,
        jump: Math.round(document.getElementById('jump').getBoundingClientRect().width),
        clipped: [...h.querySelectorAll('*')]
          .filter(e => e.offsetWidth && e.scrollWidth > e.offsetWidth + 1)
          .map(e => e.id || e.className || e.tagName),
      };
    }));
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  await atWidth(1280);
  const over = measured.filter(m => m.over > 0);
  const cut = measured.filter(m => m.clipped.length);
  // ...and the search keeps room to be typed into: six buttons a thumb wide
  // once left it a sliver at 344px, with nothing overflowing.
  const narrow = measured.filter(m => m.jump < 80);
  // The room comes from the gear: on a phone its menu carries Report a bug
  // and Sign out, and the header does not.
  await page.setViewportSize({ width: 344, height: 800 });
  await page.evaluate(() => toggleUiMenu(true));
  await page.waitForSelector('#uiReport', { timeout: 5000 });
  const gearPhone = await page.evaluate(() => ({ menu: ['uiReport', 'uiOut'].every(id => document.getElementById(id).offsetWidth > 0),
    header: ['bReport', 'bOut'].some(id => document.getElementById(id).offsetWidth > 0) }));
  // ...on one row: Profile across it, the two beside it square icons, as the
  // header draws them. (Within a pixel: each top is rounded, and tops a
  // fraction apart either side of a half read as 556 and 557 once in WebKit.)
  const acct = await page.evaluate(() => ['uiProfile', 'uiReport', 'uiOut'].map(id => {
    const r = document.getElementById(id).getBoundingClientRect(); return [Math.round(r.top), Math.round(r.width), Math.round(r.height)]; }));
  ok(acct.every(a => Math.abs(a[0] - acct[0][0]) <= 1) && acct.slice(1).every(a => Math.abs(a[1] - a[2]) <= 1) && acct[0][1] > 2 * acct[1][1]
     && await page.evaluate(() => !!document.querySelector('#uiReport svg') && !!document.querySelector('#uiOut svg')),
     `...on one row, Profile across it and the two beside it square icons (${JSON.stringify(acct)})`);
  await page.evaluate(() => toggleUiMenu(false));
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.evaluate(() => toggleUiMenu(true));
  await page.waitForSelector('#uiReport', { state: 'attached', timeout: 5000 });
  const gearDesk = await page.evaluate(() => ({ menu: ['uiReport', 'uiOut'].some(id => document.getElementById(id).offsetWidth > 0),
    header: ['bReport', 'bOut'].every(id => document.getElementById(id).offsetWidth > 0) }));
  await page.evaluate(() => toggleUiMenu(false));
  ok(gearPhone.menu && !gearPhone.header && !gearDesk.menu && gearDesk.header,
     `on a phone the gear carries Report a bug and Sign out, at a desk the header does (${JSON.stringify({ gearPhone, gearDesk })})`);
  ok(narrow.length === 0,
     `the search in the header keeps room to type at every phone width${
       narrow.length ? `: ${narrow.map(m => `${m.jump}px at ${m.w}`).join(', ')}` : ` (${measured.map(m => m.jump).join(', ')}px)`}`);
  ok(over.length === 0,
     `the header fits at every phone width${
       over.length ? `: over by ${over.map(m => `${m.over}px at ${m.w}`).join(', ')}` : ''}`);
  ok(cut.length === 0,
     `...with nothing inside it ellipsised${
       cut.length ? `: ${cut.map(m => `${m.clipped.join('/')} at ${m.w}`).join(', ')}` : ''}`);
});

// ---- the doctor: a dot in the top bar, its checks in a panel ----
// The column of cards went: the dot wears the worst check's color, and its
// panel lists problems as lines in their level's color, each with the rest
// of what the check said under it, and passing checks as chips.
await section("the doctor: a dot in the top bar, its checks in a panel", async () => {
  await page.waitForFunction(() => document.getElementById('docDot').className.includes('ok'), null, { timeout: 15000 });
  const dd = await page.$eval('#bDocDot', b => ({ said: b.getAttribute('aria-label'), w: b.offsetWidth, top: !!b.closest('header') }));
  ok(/all 3 ok/.test(dd.said) && dd.w > 0 && dd.top,
     `the doctor is a dot in the top bar, its verdict all 3 ok (${JSON.stringify(dd)})`);
  ok(await page.$eval('#docPanel', p => p.hidden), '...its panel shut until pressed');
  // A pass is the same green whatever the scheme:
  // on Ember, whose accent is orange, the dot is --pass, not the accent.
  const pass = await page.evaluate(() => {
    const h = document.documentElement, was = h.dataset.theme;
    h.dataset.theme = 'ember';
    const paint = v => { const i = document.createElement('i'); i.style.color = v; document.body.append(i);
                         const c = getComputedStyle(i).color; i.remove(); return c; };
    const cs = getComputedStyle(h), dot = getComputedStyle(document.getElementById('docDot')).backgroundColor;
    const out = { dot, pass: paint(cs.getPropertyValue('--pass').trim()), accent: paint(cs.getPropertyValue('--accent').trim()) };
    if (was) h.dataset.theme = was; else delete h.dataset.theme;
    return out;
  });
  ok(pass.dot === pass.pass && pass.dot !== pass.accent,
     `...its pass the fixed green on every scheme, not the accent (${JSON.stringify(pass)})`);
  await page.click('#bDocDot');
  await page.waitForSelector('#docPanel:not([hidden]) #doctor .docsum', { timeout: 5000 });
  const compact = await page.evaluate(() => ({ sum: document.querySelector('#doctor .docsum')?.textContent || '',
    chips: document.querySelectorAll('#doctor .chips .pill').length }));
  ok(await page.$eval('#bDocDot', b => b.getAttribute('aria-expanded') === 'true') && /^all \d+ pass/.test(compact.sum) && compact.chips === 0,
     `...and a press opens it compact: its passing checks counted, not listed, the full ones being on Controller settings (${JSON.stringify(compact)})`);
  // One header panel at a time: the gear pressed
  // with the doctor open shuts the doctor, and the bell shuts the gear.
  await page.click('#bCards');
  const one = await page.evaluate(() => ({ doc: document.getElementById('docPanel').hidden, gear: !document.getElementById('uiMenu').hidden }));
  await page.click('#bBell');
  // The menu hides at the end of its own closing, so it is waited for.
  await page.waitForFunction(() => document.getElementById('uiMenu').hidden, null, { timeout: 3000 }).catch(() => {});
  const two = await page.evaluate(() => ({ gear: document.getElementById('uiMenu').hidden, bell: bellOpen }));
  await page.click('#bBell');
  await page.click('#bDocDot');
  await page.waitForSelector('#docPanel:not([hidden])', { timeout: 5000 });
  ok(one.doc && one.gear && two.gear && two.bell,
     `...the gear pressed shuts it, and the bell shuts the gear: one header panel at a time (${JSON.stringify({ one, two })})`);
  // A long check wraps inside the panel rather than ending in an ellipsis:
  // no tooltip says the rest.
  const long = await page.evaluate(() => {
    const keep = state.doctor.checks;
    state.doctor.checks = [...keep, { level: 'warn', text: 'a node cannot run a session: devbox, devbox-rh, a third node with a long name and a fourth whose name is longer still' }];
    drawDoctor();
    const lines = [...document.querySelectorAll('#doctor .probs .sub')];
    const panel = document.getElementById('docPanel').getBoundingClientRect();
    const out = { cut: lines.filter(p => p.scrollWidth > p.clientWidth + 1).length,
                  out: lines.filter(p => p.getBoundingClientRect().right > panel.right + 1).length,
                  tall: lines.some(p => p.getBoundingClientRect().height > 30) };
    state.doctor.checks = keep; drawDoctor();
    return out;
  });
  ok(long.cut === 0 && long.out === 0 && long.tall,
     `...a long check wrapping inside the panel rather than cut short (${JSON.stringify(long)})`);
  doctorFixture('fail');
  await page.click('#bDoctor');
  await page.waitForFunction(() => document.getElementById('docDot').className.includes('bad'), null, { timeout: 15000 });
  const probLines = await page.$$eval('#doctor .probs .sub', els => els.map(el => {
    const root = getComputedStyle(document.documentElement);
    const tok = el.classList.contains('bad') ? '--bad' : '--warn';
    const want = document.createElement('i');
    want.style.color = root.getPropertyValue(tok).trim();
    document.body.append(want);
    const same = getComputedStyle(want).color === getComputedStyle(el).color;
    want.remove();
    return { text: el.textContent, same, why: el.querySelector('.why')?.textContent || '' };
  }));
  ok(probLines.length === 2 && probLines.every(l => l.same),
     `↻ runs it again, and a FAIL turns the dot red with each problem in its level's color (${JSON.stringify(probLines.map(l => l.same))})`);
  ok(probLines.some(l => /runner offline/.test(l.text)) && probLines.every(l => !l.why),
     '...each a line alone in the compact panel, what the check said under it being on Controller settings');
  ok(await page.$eval('#docPanel', p => !p.hidden), '...with the panel still open after ↻ redrew it');
  await page.keyboard.press('Escape');
  ok(await page.$eval('#docPanel', p => p.hidden), 'Escape shuts the panel');
  // Controller settings from the panel, as the gear has Profile, on its
  // first section, Controller (Perch), where the same checks are, with the
  // facts that would stop the controller if they ran out.
  await page.click('#bDocDot');
  await page.waitForSelector('#docPanel:not([hidden]) #docSettings:not([hidden])', { timeout: 5000 });
  await page.click('#docSettings');
  await page.waitForSelector('.settingstab .ctlcard .ctlchecks .probs .sub', { timeout: 15000 });
  const card = await page.evaluate(() => {
    const c = document.querySelector('.settingstab .ctlcard');
    return { shut: document.getElementById('docPanel').hidden,
             facts: [...c.querySelectorAll('dl.facts dt')].map(t => t.textContent),
             probs: [...c.querySelectorAll('.ctlchecks .probs .sub')].map(s => !!s.querySelector('.why')),
             first: (() => { const s = c.closest('details.sect');
               return s?.dataset.sect === 'settings:controller' && s.classList.contains('scur') && s === document.querySelector('.settingstab details.sect')
                 && /2 to look at/.test(s.querySelector('summary').textContent); })() };
  });
  ok(card.shut && ['Under /config', "The spaces' share", 'Nodes', 'Sessions open'].every(f => card.facts.includes(f))
     && card.probs.length === 2 && card.probs.some(Boolean) && card.first,
     `the panel's Controller settings opens the page on its first section, Controller, saying the verdict on its heading, with the facts and the problems with what each said (${JSON.stringify(card)})`);
  doctorFixture('ok');
  // Pressed once no run is out: the press rests while one runs (runDoctor),
  // and a slow one under a whole run's load took the press with it.
  await page.waitForFunction(() => { const b = document.querySelector('.settingstab .ctlcard #setDocRun');
    return b && !b.disabled && !document.getElementById('bDoctor')?.disabled; }, null, { timeout: 30000 }).catch(() => {});
  await page.click('.settingstab .ctlcard #setDocRun');
  const again = await page.waitForFunction(() => !document.querySelector('.settingstab .ctlcard .ctlchecks .probs .sub')
    && document.querySelector('.settingstab .ctlcard .ctlchecks .chips .pill'), null, { timeout: 30000 }).then(() => true, () => false);
  ok(again, '...and its Run again runs the doctor, the card drawing what it found');
  await page.evaluate(() => document.getElementById('bDoctor').click());
  await page.waitForFunction(() => document.getElementById('docDot').className.includes('ok'), null, { timeout: 15000 });
});

// The Analysis tab: the findings, browsable. The sidebar card is gone, since
// its rows were only doors into each notebook, a summary nothing could be
// read through, and the server logic it exercised (valid-project attribution,
// stale-report exclusion, the named aside) is asserted here against the tab
// that replaced it.
await page.evaluate(() => railGo('projects', 'findings'));
await page.waitForSelector('.fxtab #fxProject', { timeout: 15000 });
await page.waitForFunction(() => document.querySelectorAll('.fxtab .rule').length > 0,
                           { timeout: 15000 });
const opts = await page.$$eval('.fxtab #fxProject option',
                               os => os.map(o => o.value).filter(Boolean));
// alpha and beta are the valid projects; delta is locked, not excluded, and a
// locked project's findings are still worth reading. gamma (broken), the
// toolstore and vendored-junk are nobody's: attribution only knows valid
// projects, so everything else is set aside rather than swelling a junk row.
ok(opts.join(',') === 'alpha,beta,delta,unattributed paths',
   `the space picker lists valid spaces, locked ones included (${opts.join(',')})`);
ok(/somewhere\/else/.test(await page.$eval('.fxtab', e => e.textContent)),
   'the aside names the paths it could not place, rather than only counting them');

// Narrowing. One project, one level, a search: each redraws the list, and
// the counts on the options are the whole report's, so choosing is informed.
await page.selectOption('.fxtab #fxProject', 'alpha');
await page.waitForFunction(() => !document.querySelector('.fxtab .fxproj'),
                           { timeout: 10000 });
ok(true, 'picking a space drops the per-space headings: the picker already says it');
await page.selectOption('.fxtab .fxLevel', 'error');
// On the condition the assertion is about, not on the row count changing:
// the count is a proxy that need not move at all, and swallowing its timeout
// meant waiting the full ten seconds to find that out.
await page.waitForFunction(() => {
  const ps = [...document.querySelectorAll('.fxtab .rule .pill')];
  return ps.length && ps.every(p => p.textContent.trim().startsWith('error'));
}, null, { timeout: 10000 }).catch(() => {});
ok(await page.$$eval('.fxtab .rule .pill', ps =>
     ps.every(p => p.textContent.trim().startsWith('error'))),
   'the level filter leaves only that level on the page');
await page.selectOption('.fxtab .fxLevel', '');
await page.selectOption('.fxtab #fxProject', '');
await page.waitForFunction(() => document.querySelector('.fxtab .fxproj'),
                           { timeout: 10000 });

// A report a whole cycle behind its siblings is not counted, and the tab says
// so. A scanner that dies leaves its previous report in place (the host
// script does not overwrite a good report with nothing), so without this a
// dead scanner goes on supplying findings about a tree that has since moved.
const before = await page.$$eval('.fxtab .rule', rs => rs.length);
writeFileSync(`${DIR}/reports/old.sarif`, readFileSync(`${DIR}/reports/test.sarif`));
const longAgo = Date.now() / 1000 - 3 * 86400;
execFileSync('touch', ['-d', `@${Math.round(longAgo)}`, `${DIR}/reports/old.sarif`]);
await refreshUntil(page, () => (state?.reports_ages || []).some(r => r.stale),
                   { timeout: 20000 });
await page.waitForFunction(() => /left out/.test(
  document.querySelector('.fxtab')?.textContent || ''), { timeout: 20000 });
ok(await page.$$eval('.fxtab .rule', rs => rs.length) === before,
   'a stale copy of the same report adds nothing: it is not read at all');
const foot = await page.$eval('.fxtab', e => e.textContent);
ok(/old\.sarif left out/.test(foot) && /3d behind/.test(foot),
   '...and the tab names it, so a number that did not move is not a mystery');
ok(/scanned/.test(foot), '...beside when the reports that ARE counted were written');
rmSync(`${DIR}/reports/old.sarif`, { force: true });
await refreshUntil(page, () => !(state?.reports_ages || []).some(r => r.stale),
                   { timeout: 20000 });
// The tab's controls carry the house field skin. They did not at first: the
// skin was an allowlist of container classes the Analysis tab was not on, so
// the same filter bar was styled in a notebook and browser-default here. The
// skin is element-global now; this pins the agreement to a known-styled modal
// field so the next new tab cannot ship native controls unnoticed.
await section("The tab's controls carry the house field skin", async () => {
  const skin = el => { const c = getComputedStyle(el);
    return [c.backgroundColor, c.borderTopLeftRadius, c.borderTopColor, c.fontFamily].join('|'); };
  const pair = await page.evaluate(`(() => { const skin = ${skin};
    return [skin(document.querySelector('.fxtab .fxFind')),
            skin(document.getElementById('pName'))]; })()`);
  ok(pair[0] === pair[1],
     'the Analysis tab\'s filter field wears the same skin as every other field');
});
// Every band of the tab starts at the same x. It shipped with four different
// left edges: the filter bar flush against the edge (its padding rule named
// an id the markup never had), the rules at 11px, the headings and the footer
// at 14, which is what a retyped inset looks like from a phone.
await section("Every band of the tab starts at the same x", async () => {
  const xs = await page.evaluate(() => {
    // The content edge, not the box: every band is full width and it is the
    // inset that has to agree.
    const x = sel => { const e = document.querySelector(sel);
      return e ? Math.round(e.getBoundingClientRect().x
                            + parseFloat(getComputedStyle(e).paddingLeft)) : null; };
    // ...and at a desk the rules float in a card: where the card
    // stands is what lines up with the bands around it.
    const card = document.querySelector('.fxtab .fx:has(> .rule)');
    const inCard = card && innerWidth > 900 && parseFloat(getComputedStyle(card).borderLeftWidth) > 0;
    return { bar: x('.fxtab .fxbar'), heading: x('.fxtab .fxproj'),
             rule: inCard ? Math.round(card.getBoundingClientRect().x) : x('.fxtab .rule'), foot: x('.fxtab .fnote') };
  });
  ok(new Set(Object.values(xs)).size === 1 && !Object.values(xs).includes(null),
     'the tab\'s filter bar, headings, rules and footer all start at one x: '
     + JSON.stringify(xs));
});
// `aerie findings sample`: the report a box with no scanner can still work on.
// Every surface above ghosts or empties without one, and a development stack
// has no scanner by design, so this is how they are exercised at all.
await section("`aerie findings sample`", async () => {
  const bb = (...a) => {
    try {
      return { code: 0, out: execFileSync('bash', [`${REPO}/scripts/aerie`, 'findings', ...a],
        { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'],
          env: { ...process.env, FINDINGS_DIR: `${DIR}/sample-reports`, WORKSPACE: `${DIR}/ws` } }) };
    } catch (e) { return { code: e.status ?? 1, out: String(e.stdout || '') + String(e.stderr || '') }; }
  };
  const made = bb('sample');
  const f = `${DIR}/sample-reports/${SLUG}-sample.sarif`;
  ok(made.code === 0 && existsSync(f), `a sample report is written where no scanner runs (${
    made.out.trim().split('\n')[0].slice(0, 70)})`);
  const doc = JSON.parse(readFileSync(f, 'utf8'));
  const rows = doc.runs[0].results;
  ok(doc.runs[0].tool.driver.name === `${SLUG}-sample`
     && rows.every(r => /sample/i.test(r.message.text)),
     '...named and worded so nobody reads it as a scan');
  // One per project, so the per-project rows have something, plus one the
  // attribution cannot place, so the unattributed label does too.
  const uris = rows.map(r => r.locations[0].physicalLocation.artifactLocation.uri);
  ok(uris.some(u => u.startsWith('alpha/')) && uris.some(u => !u.includes('/ws/'))
     && new Set(rows.map(r => r.level)).size >= 2,
     `...with a finding in a space, one that places nowhere, and more than one level (${uris.join(', ')})`);
  // Never mixed into a true report: two fake rows in a real one would make
  // every number on the card wrong and nothing would say why.
  const beside = (() => {
    try {
      execFileSync('bash', [`${REPO}/scripts/aerie`, 'findings', 'sample'],
        { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'],
          env: { ...process.env, FINDINGS_DIR: `${DIR}/reports`, WORKSPACE: `${DIR}/ws` } });
      return '';
    } catch (e) { return String(e.stdout || '') + String(e.stderr || ''); }
  })();
  ok(/already holds a real report/.test(beside) && !existsSync(`${DIR}/reports/${SLUG}-sample.sarif`),
     `...and refused beside a real one, which is left alone (${beside.trim().slice(-60)})`);
  ok(bb('sample', '--remove').code === 0 && !existsSync(f),
     '...and taken away again by the same verb');

  // `aerie findings` from a session, which is what AERIE_RELAYED marks: the report
  // covers the whole share, so the two lines that used to help are the two
  // that leak. With no findings of its own it listed every project the report
  // covered, by name, and with some it advertised --all, which the relay
  // refuses. The operator still gets both.
  const asSession = (cwd) => {
    try {
      return execFileSync('bash', [`${REPO}/scripts/aerie`, 'findings', `${DIR}/reports`],
        { encoding: 'utf8', cwd, stdio: ['ignore', 'pipe', 'pipe'],
          env: { ...process.env, AERIE_RELAYED: '1', WORKSPACE: `${DIR}/ws` } });
    } catch (e) { return String(e.stdout || '') + String(e.stderr || ''); }
  };
  const quiet = asSession(`${DIR}/ws/ep.silon`);
  const named = ['alpha', 'gamma', 'delta', 'toolstore', 'vendored-junk'].filter(w => quiet.includes(w));
  ok(/No findings for ep\.silon/.test(quiet) && named.length === 0,
     `a session with no findings of its own is not handed the list of spaces that do have them (${
       named.join(', ') || 'nothing named'})`);
  const loud = asSession(`${DIR}/ws/alpha`);
  ok(/in alpha/.test(loud) && !/--all/.test(loud),
     `...and one with findings is not told to run --all, which the relay refuses (${
       (loud.split('\n').find(l => l.startsWith('# ')) || '').slice(0, 50)})`);
});
// Nothing readable in /reports and the way in says so: three ways to have
// nothing (no mount, nothing in it, nothing that parses) and one sentence for
// which, said when Analysis is pressed. A tab already open on it is closed once, when the page
// first learns: a layout restored from last session can carry an Analysis tab
// for a scanner that has since been unmounted, and one that stays only to say
// "nothing here" is a tab somebody has to close by hand.
await section("Nothing readable in /reports and the way in says so", async () => {
  const keep = readFileSync(`${DIR}/reports/test.sarif`);
  rmSync(`${DIR}/reports`, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
  await refreshUntil(page, () => state?.reports_ok === false, { timeout: 20000 });
  ok(/\/reports is not mapped in/.test(await page.evaluate(() => findingsOff())),
     'with no readable report Analysis is off, saying which of the three reasons it is');
  // The page is open from the tests above: reloaded, it stays and says why,
  // muted, with no red toast standing over the pages after it.
  await page.reload();
  await ready(page);
  await page.waitForFunction(() => state?.reports_ok === false, null, { timeout: 20000 });
  await page.evaluate(() => openFindingsTab());
  const said = await page.waitForFunction(() => {
    const e = document.querySelector('.fxbar')?.closest('.pane, .stack > *')?.querySelector('.empty');
    return e && /not mapped in/.test(e.textContent) && e.textContent;
  }, null, { timeout: 10000 }).then(h => h.jsonValue()).catch(() => '');
  ok(!!said && (await page.evaluate(() => tabs.map(t => t.kind))).includes('findings') && !await page.$('#toast .tst.bad'),
     `...and the Analysis page opens and says why on itself, with no red toast (${String(said).slice(0, 80)})`);
  // A directory with nothing readable in it is the second reason, and reads
  // differently from an absent mount.
  mkdirSync(`${DIR}/reports`, { recursive: true });
  writeFileSync(`${DIR}/reports/broken.sarif`, 'not json at all');
  // The mount is back, so waiting on reports_ok alone would pass on the answer
  // from before the directory existed.
  await refreshUntil(page, () => state?.reports === true && state?.reports_ok === false,
                     { timeout: 20000 });
  ok(/nothing readable/.test(await page.evaluate(() => findingsOff())),
     'a report that does not parse is not a report, and Analysis says so');
  rmSync(`${DIR}/reports/broken.sarif`, { force: true });
  writeFileSync(`${DIR}/reports/test.sarif`, keep);
  await refreshUntil(page, () => state?.reports_ok === true, { timeout: 20000 });
  ok(await page.evaluate(() => findingsOff() === ''),
     '...and a readable one turns it on again');
  // A fourth way to have nothing: a mount gone stale under the container.
  // The directory is fine on the host and every read of it here raises
  // (NFS errno 116), and counts runs on every /api/status, so the whole
  // poll answered with the error and the page never left loading.
  // No NFS in the harness to go stale, so the module is handed a reports
  // path that raises what a stale one does, on the look and on the listing.
  {
    const { execFileSync } = await import('node:child_process');
    const dash = new globalThis.URL('..', import.meta.url).pathname;
    const said = JSON.parse(execFileSync('python3', ['-c', `
import errno, json, os, sys
sys.path.insert(0, ${JSON.stringify(dash)})
import findings
class Stale(type(findings.REPORTS)):
    def is_dir(self, *a, **k): raise OSError(errno.ESTALE, os.strerror(errno.ESTALE), str(self))
    def glob(self, *a, **k): raise OSError(errno.ESTALE, os.strerror(errno.ESTALE), str(self))
class Listless(type(findings.REPORTS)):
    def is_dir(self, *a, **k): return True
    def glob(self, *a, **k): raise OSError(errno.ESTALE, os.strerror(errno.ESTALE), str(self))
out = {}
for name, cls in (("stale", Stale), ("listless", Listless)):
    findings.REPORTS = cls("/reports")
    try:
        out[name] = {"counts": findings.counts([]), "ok": findings.reports_ok(), "mounted": findings.mounted(),
                     "available": findings.payload([]).get("available")}
    except OSError as e:
        out[name] = {"raised": str(e)}
print(json.dumps(out))
`], { encoding: 'utf8' }));
    ok(JSON.stringify(said.stale) === JSON.stringify({ counts: {}, ok: false, mounted: false, available: false })
       && JSON.stringify(said.listless) === JSON.stringify({ counts: {}, ok: false, mounted: true, available: false }),
       `a reports mount gone stale reads as nothing to read rather than raising into every status poll (${JSON.stringify(said)})`);
  }
  await page.evaluate(() => openFindingsTab());
  await page.waitForSelector('.fxtab #fxProject', { timeout: 15000 });
});
// Two projects whose names shorten to one slug are one dev instance: the same
// compose project, env file and data directory, driven by two rows that know
// nothing about each other. Nothing owns the moment a directory appears under
// /workspace, so it cannot be refused; this list is the only place that sees
// every name at once, which makes it the only place that can say so.
await section("Two projects whose names shorten to one slug are one dev instance", async () => {
  // Not empty: an empty directory is a mount point waiting for content and is
  // never listed at all.
  mkdirSync(`${DIR}/ws/My.App`, { recursive: true });
  mkdirSync(`${DIR}/ws/my-app`, { recursive: true });
  writeFileSync(`${DIR}/ws/My.App/README.md`, '#\n');
  writeFileSync(`${DIR}/ws/my-app/README.md`, '#\n');
  registerProject('My.App', 'my-app');   // dropped in, recorded as an import would
  await refreshUntil(page, () => (state?.projects || []).some(p => p.name === 'my-app'),
                     { timeout: 20000 });
  const said = await page.evaluate(() => (state.projects || [])
    .filter(p => (p.issues || []).some(i => /shorten to/.test(i.text)))
    .map(p => p.name).sort());
  ok(JSON.stringify(said) === JSON.stringify(['My.App', 'my-app']),
     'two spaces that shorten to one name are both told so');
  ok(await page.evaluate(() => (state.projects || []).find(p => p.name === 'My.App')
       .issues.find(i => /shorten to/.test(i.text)).level === 'warning'),
     '...as a warning: an error would take them out of findings attribution and '
     + 'off the Claude button, which is a bigger fault than the one being reported');
  rmSync(`${DIR}/ws/My.App`, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
  rmSync(`${DIR}/ws/my-app`, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
  await refreshUntil(page, () => !(state?.projects || []).some(p => p.name === 'my-app'),
                     { timeout: 20000 });
});
// ---- a project's card on the Projects page, at a phone and at a desk ------
// A project is a card on the Projects page: its front the agent, Add
// repository and Edit, no menu; Edit turns it over to the rest, at every
// width.
await section("a project's card on the Projects page, at a phone and at a desk", async () => {
  await page.setViewportSize({ width: 390, height: 844 });
  await atWidth(390);
  await page.evaluate(() => openProjectsTab());
  await page.waitForSelector('.doc.on .projtab .pcard[data-row="alpha"]', { timeout: 10000 });
  const card = '.doc.on .projtab .pcard[data-row="alpha"]';
  const front = () => page.$$eval(`${card} .pcfront .pcacts > button`, bs => bs.filter(b => b.offsetParent !== null).map(b => b.textContent.trim()));
  const f = await front();
  ok(f.at(-1) === 'Edit' && f.includes('Add repository') && !await page.$(`${card} [data-pmore]`),
     `a phone's card shows its agent, Add repository and Edit, and no menu (${JSON.stringify(f)})`);
  // Its repositories sit close: a line is its name and branch, no control's
  // height on the name's link.
  const lines = await page.$$eval(`${card} .pcfront .pcrepo`, rs => rs.map(r => Math.round(r.getBoundingClientRect().height)));
  ok(lines.length && lines.every(h => h <= 30), `...and its repositories' lines are set close (${lines.join(', ')}px)`);
  await page.click(`${card} .pcfront [data-pedit]`);
  await page.waitForSelector(`${card}.flipped .pcback:not([inert])`, { timeout: 3000 });
  ok(await page.$eval(`${card} .pcback [data-pedit]`, b => b.getAttribute('aria-expanded') === 'true'),
     '...Edit turns it over, saying so, for anything that is not looking at the pixels');
  // The turn is on the stylesheet's tween, and off under reduced motion.
  // Read until it answers: a poll's redraw replacing the card in the same
  // moment read an empty style now and then.
  const turn = await page.waitForFunction(sel => {
    const e = document.querySelector(sel), t = e && getComputedStyle(e).transitionProperty;
    return /transform/.test(t || '') && t;
  }, `${card} .pcback`, { timeout: 3000 }).then(h => h.jsonValue(), async () => page.$$eval(`${card} .pcback`, es => JSON.stringify(es.map(e =>
    ({ t: getComputedStyle(e).transitionProperty, conn: e.isConnected, par: e.parentElement?.className, ghost: !!e.closest('.fghost') })))));
  ok(/transform/.test(turn) && !/^\[/.test(turn), `...on a tween of its transform (${turn})`);
  // The face away is not painted at all once the turn ends: an engine with
  // no 3D compositing culls no back face, and drew the one away mirrored
  // through the one on show.
  const faces = await page.waitForFunction(sel => {
    const c = document.querySelector(sel), v = e => getComputedStyle(e).visibility;
    return !!c && v(c.querySelector(':scope > .pcfront')) === 'hidden' && v(c.querySelector(':scope > .pcback')) === 'visible'
      && [...document.querySelectorAll('.pcard.pflip:not(.flipped):not(.compact)')].every(o => v(o.querySelector(':scope > .pcfront')) === 'visible' && v(o.querySelector(':scope > .pcback')) === 'hidden');
  }, card, { timeout: 3000 }).then(() => true, () => false);
  ok(faces, '...and a face turned away is not painted: the turned card\'s front, and every other card\'s back');
  await page.setViewportSize({ width: 1280, height: 1000 });
  await atWidth(1280);
  // The turn over: measured mid-turn, the icons of a face still swinging
  // round sit at five heights.
  await turned(card);
  // The back's foot is one line of icons, each named.
  const foot = await page.$$eval(`${card} .pcback .pcacts > button`, bs => ({
    names: bs.map(b => b.getAttribute('aria-label')), tops: new Set(bs.map(b => Math.round(b.getBoundingClientRect().top))).size }));
  ok(foot.tops === 1 && ['Color', 'Group', 'Report bug', 'Back to the front'].every(n => foot.names.includes(n)) && !foot.names.includes('Settings'),
     `the back's controls are one line of named icons (${JSON.stringify(foot)})`);
  // A box opening on the back fades in by itself, with no copy of the face
  // fading out over it: the card's ground showed between the two, a flicker
  // in Firefox.
  const opened = await page.evaluate(sel => {
    document.querySelector(sel + ' .pcback [data-pcolor]').click();
    const pop = document.querySelector(sel + ' .pcback .pcpop');
    return { ghosts: document.querySelectorAll(sel + ' .fghost').length,
             fades: pop ? pop.getAnimations().filter(a => a.id === 'fadein').length : -1,
             face: document.querySelector(sel + ' .pcback').getAnimations().filter(a => a.id === 'fadein').length };
  }, card);
  await page.keyboard.press('Escape');
  ok(opened.ghosts === 0 && opened.fades === 1 && opened.face === 0,
     `...and a box opening there fades in alone, the face never copied over it (${JSON.stringify(opened)})`);
  // Back turns the same card, never a copy drawn over it as the turn ends:
  // the grid replaced then flashed the card in Firefox.
  const kept = await page.evaluate(async sel => {
    const c = document.querySelector(sel);
    c.querySelector('.pcback [data-pedit]').click();
    await new Promise(r => setTimeout(r, 700));
    const now = document.querySelector(sel);
    return { same: now === c, front: !now.classList.contains('flipped') };
  }, card);
  ok(kept.same && kept.front, `...and Back turns that card back in place, the card never drawn again over its turn (${JSON.stringify(kept)})`);
  // The pin by the name, pressed in while it is pinned; a press lets it out,
  // and Home's glance (step 5) is what it decides.
  ok(await page.$eval(`${card} .pcfront [data-pmark]`, b => b.getAttribute('aria-pressed') === 'true'),
     "the pin by the card's name is pressed in while it is pinned");
  await page.click(`${card} .pcfront [data-pmark]`);
  await page.waitForFunction(() => document.querySelector('.doc.on .projtab .pcard[data-row="alpha"] .pcfront [data-pmark]')?.getAttribute('aria-pressed') === 'false', null, { timeout: 15000 });
  ok(true, '...and pressing it unpins the space');
  await page.evaluate(() => setProjectPinned('alpha', true));
  await page.waitForFunction(() => document.querySelector('.doc.on .projtab .pcard[data-row="alpha"] .pcfront [data-pmark]')?.getAttribute('aria-pressed') === 'true', null, { timeout: 15000 });
});

// ---- the card's notice: why nobody can be here, and who is ------------
// The card on the Projects page says WHO is here as its state (the dot and a
// word) and WHY nobody can be as its one notice, in red, since a ghosted
// button with no reason is the thing somebody stares at. Never WHICH
// MACHINE as a sentence: the node is a fact beside the branch.
//
// Planted rather than arranged: the fixture has no node, and the four refusals
// worth drawing (offline, no session half, no copy yet, taken off its copy) are
// nodes.mjs's to produce. This is about what the CARD does with one.
await section("the card's notice", async () => {
  await holdPoll(page);
  await page.evaluate(() => openProjectsTab());
  await page.waitForSelector('.pgrid .pcard[data-row="alpha"]', { timeout: 10000 });
  const C = '.pgrid .pcard[data-row="alpha"]';
  const line = () => page.$eval(C, r => ([...r.querySelectorAll('.pnote')].pop()?.textContent || '').trim());
  const stateWord = () => page.$eval(`${C} .pstate`, e => e.textContent.trim());
  const were = await page.evaluate(() => {
    const had = state.claude_with; state.claude_with = {}; return had; });
  const plant = (patch) => page.evaluate(p2 => {
    Object.assign(state.projects.find(x => x.name === 'alpha'), p2);
    drawProjects(state.projects);
  }, patch);
  await plant({ session_at: 'shed', session_why: '', locked: false });
  ok(await line() === '', 'a space whose node takes sessions carries no notice');
  await plant({ session_at: 'shed', locked: false,
                session_why: "alpha's sessions run on shed, which is offline. Sessions run on a "
                           + 'node and nowhere else, so '
                           + 'the way on is that machine coming back, or another node in the '
                           + "space's settings." });
  ok(/offline/.test(await line()),
     `a node that cannot take one puts the reason on the card (${await line()})`);
  ok(/Sessions run on a node and nowhere else/.test(await line()),
     '...the whole of it, fix included: there is no tooltip to carry the rest (the operator, 11 Oct)');
  ok(await page.$eval(C, r => [...r.querySelectorAll('.pnote')].pop().classList.contains('dim')),
     '...muted, not red: a reason a button is off is not an error (the operator, 21 Oct)');
  ok(await page.$eval(`${C} [data-c]`, b => /nowhere else/.test(saidOf(b))),
     '...and a screen reader hears the same words on the ghosted button');
  await plant({ session_at: '', locked: false, node_name: '',
                session_why: "no node to run a Claude session on: pick one in the space's settings, or enroll one on the Nodes page" });
  ok(await line() === "no node to run a Claude session on: pick one in the space's settings, or enroll one on the Nodes page",
     `a space with no node says so on the card, with what to do (${await line()})`);
  ok(await page.$eval(`${C} [data-c]`, b => /^Claude: no node to run a Claude session on: pick one/.test(saidOf(b))),
     '...while the button carries the fix');
  await plant({ session_at: 'shed', node_name: 'shed', session_why: '',
                held: 'shed runs agent 0.5.0, too old for this controller to work with: update it from the Nodes page' });
  ok(/^shed runs agent 0\.5\.0, too old for this controller to work with: update it from the Nodes page$/.test(await line()),
     `a node out of window says so on the card too (${await line()})`);
  await plant({ held: '' });
  await plant({ node_name: 'shed' });
  ok(/shed/.test(await page.$eval(`${C} .pcfacts`, e => e.textContent)),
     '...and the node is a fact beside the branch, not a sentence');
  const facts = await page.$eval(`${C} .pcfacts`, e => e.textContent);
  ok(/^P\d+ · /.test(facts), `...and the space's id comes first on the line (${facts})`);
  await plant({ locked: true });
  ok(await line() === '', 'a locked space says nothing: no session there is the decision, not a fault');
  await plant({ locked: false, session_at: '', session_why: '' });
  // Who is here is the card's state: this account's session as the dot
  // and a word, in the session dot's own colors.
  // Who is here, one row per person per agent where each session is
  // (claude_where).
  await page.evaluate(() => { state.claude_with = { alpha: ['test', 'alice'] };
                              state.claude_where = { alpha: [{ who: 'test', agent: 'claude', node: 'n1', working: false },
                                                             { who: 'alice', agent: 'claude', node: 'n1', working: true }] };
                              drawProjects(state.projects); });
  ok(/waiting for you/.test(await stateWord()) && await page.$eval(`${C} .pstate .st`, e => e.classList.contains('waiting')),
     `this account's session here is the card's state, its dot the session dot's waiting (${await stateWord()})`);
  await page.evaluate(() => { state.claude_where.alpha[0].working = true; drawProjects(state.projects); });
  ok(/working/.test(await stateWord()) && await page.evaluate(() => {
    const dot = document.querySelector('.pgrid .pcard[data-row="alpha"] .pstate .st.working');
    const tab = document.createElement('span'); tab.className = 'st working'; document.body.appendChild(tab);
    const same = getComputedStyle(dot).backgroundColor === getComputedStyle(tab).backgroundColor
      && getComputedStyle(dot).animationName === getComputedStyle(tab).animationName;
    tab.remove(); return same && !document.querySelector('.sdot');
  }), "the card's dot is drawn by the one rule the session dots share, and no dot of its own is left");
  // On Claude Code's permission prompt it is asking, amber, as the dock
  // and Sessions say, not waiting for you.
  {
    const asked = await page.evaluate(() => {
      state.claude_where.alpha[0] = { ...state.claude_where.alpha[0], working: false, asking: true };
      drawProjects(state.projects);
      const st = document.querySelector('.pgrid .pcard[data-row="alpha"] .pstate');
      const out = { word: st?.textContent || '', asking: !!st?.querySelector('.st.asking') };
      state.claude_where.alpha[0].asking = false; drawProjects(state.projects);
      return out;
    });
    ok(/asking you/.test(asked.word) && asked.asking,
       `a session on its permission prompt reads asking, with the amber dot (${asked.word})`);
    // Another account's session on the prompt reads asking too, by
    // that person's name and not "asking you", on the card's state and its
    // session rows.
    const theirs = await page.evaluate(() => {
      state.claude_asking = { alpha: ['alice'] }; state.claude_busy = {};
      state.claude_where.alpha[1] = { ...state.claude_where.alpha[1], working: false, asking: true };
      drawProjects(state.projects);
      const st = document.querySelector('.pgrid .pcard[data-row="alpha"] .pstate.other');
      const out = { word: st?.textContent || '', asking: !!st?.querySelector('.st.asking'),
                    row: /class="st asking"[^>]*>[^<]*<\/span>alice/.test(sessionRows('alpha')) };
      state.claude_asking = {}; state.claude_where.alpha[1].asking = false; drawProjects(state.projects);
      return out;
    });
    ok(/^alice asking/.test(theirs.word) && theirs.asking && theirs.row,
       `another account's session on its permission prompt reads asking, not waiting (${JSON.stringify(theirs)})`);
    // One person running two agents is two entries, each its own state and
    // agent, where they folded into one.
    const two = await page.evaluate(() => {
      state.claude_where = { alpha: [{ who: 'test', agent: 'claude', node: 'n1', working: false },
                                     { who: 'test', agent: 'codex', node: 'n1', working: true }] };
      drawProjects(state.projects);
      return [...document.querySelectorAll('.pgrid .pcard[data-row="alpha"] .pcfront .pstate')].map(e => e.textContent.trim());
    });
    ok(JSON.stringify(two) === JSON.stringify(['waiting for you · Claude', 'working · ChatGPT']),
       `one person's two agents are two entries, each with its own state and agent (${JSON.stringify(two)})`);
  }
  await page.evaluate(() => { state.claude_with = {}; state.claude_busy = {}; state.claude_where = {}; drawProjects(state.projects); });
  await page.evaluate(() => liveRefresh());
  ok(/waiting for you|working/.test(await stateWord()),
     'liveRefresh reads who is here from /api/live and draws the cards again');
  // Your own session starting is read off the status read at once:
  // the card's Manage agent reads its session list, which /api/live does not
  // carry. Someone else's coming or going, or nothing moving, reads nothing.
  const reads = await page.evaluate(async () => {
    const real = refresh; let n = 0;
    window.refresh = () => { n++; };
    try {
      state.claude_with = {}; await liveRefresh(); const started = n;
      await liveRefresh(); const still = n - started;
      return { started, still };
    } finally { window.refresh = real; }
  });
  ok(reads.started === 1 && reads.still === 0,
     `...and your own session starting reads the status read at once, while nothing moving reads nothing (${JSON.stringify(reads)})`);
  await page.evaluate(w => { state.claude_with = w; state.claude_busy = {}; drawProjects(state.projects); }, were);
  await freePoll(page);
});

await page.evaluate(() => { const t = tabs.find(x => x.kind === 'findings');
                            if (t) hideTab(t.id); });

// Which shares count as "not a project" no longer comes only from what sits
// inside /workspace. That worked while /workspace was the whole development
// share; pointing it at the projects folder took the toolchain store outside it and
// sent 267 findings about downloaded toolchains to the label meant for a path
// that is genuinely wrong. The rule asks the mount table instead.
//
// Driven at findings.py, which is importable, with a mount table written
// here: the case that must not regress cannot be produced by mounting
// something on this box.
const sibOut = execFileSync('python3', ['-c', `
import importlib.util, json
spec = importlib.util.spec_from_file_location('findings', ${JSON.stringify(new globalThis.URL('../findings.py', import.meta.url).pathname)})
ns = importlib.util.module_from_spec(spec); spec.loader.exec_module(ns)
mi = """
26 25 0:24 /development/projects /workspace rw - fuse.shfs x rw
27 25 0:24 /development/SDK /sdk rw - fuse.shfs x rw
28 25 0:25 /appdata/AerieOS /config rw - xfs x rw
29 25 0:26 / /reports ro - xfs x ro
"""
print(json.dumps(sorted(ns.siblings_of(mi, '/workspace'))))
`], { encoding: 'utf8' });
const sib = JSON.parse(sibOut.trim().split('\n').pop());
ok(sib.includes('SDK'),
   'a share mounted beside the spaces folder is known to be one');
ok(!sib.includes('AerieOS'),
   '...while a mount from somewhere else is not, even named after a space');
ok(!sib.includes('reports') && sib.length === 1,
   '...and a whole-filesystem mount names no directory, so it says nothing');

// .bbignore hides a directory from the card entirely: not listed, not
// counted, not folded away under the Excluded/Error toggle either.
await page.evaluate(() => openProjectsTab());
await page.waitForSelector('.pgrid .pcard', { timeout: 10000 });
const all = await page.$$eval('.pgrid .pcard .name', ns => ns.map(n => n.textContent.trim()));
ok(!all.includes('toolstore'), 'a directory carrying .bbignore is not a project');
ok(!all.includes('toolstore'), '...not even among the cards with errors, which the page shows');
// An unmarked directory IS still listed, as a project with an error, and that is
// the card doing its job, and how you find out something in the share is not a
// repository. What changed is that its findings no longer count as anybody's.
ok(all.includes('vendored-junk'),
   '...while one with no marker is listed, as the error it is');

// The gear's menu: the color schemes, each swatch rendered in the scheme it
// selects.
await page.click('#bCards');
await page.waitForSelector('#uiMenu:not([hidden])');
ok(await page.$$eval('#uiMenu .sw', s => s.length) === 12,
   'the gear opens a menu of twelve schemes');
ok(await page.$eval('#uiMenu .sw[data-theme="default"]', b => b.classList.contains('on')),
   '...with the one in use marked, which is Default until something says otherwise');
// A swatch is the palette itself at 1cm (the stylesheet defines each scheme
// for .sw[data-theme] as well as for the page), so this reads the computed
// color rather than trusting that two lists match.
const swAccent = t => page.$eval(`#uiMenu .sw[data-theme="${t}"] .swa`,
                                 e => getComputedStyle(e).backgroundColor);
ok(await swAccent('default') !== await swAccent('nostromo'),
   '...and two schemes really do preview differently, not just by label');

await page.click('#uiMenu .sw[data-theme="nostromo"]');
ok(await page.evaluate(() => document.documentElement.dataset.theme) === 'nostromo',
   'picking one applies it to the page');
ok(await page.evaluate(() => { try { return localStorage.getItem('bb.theme'); }
                               catch (e) { return null; } }) === 'nostromo',
   '...and remembers it here rather than on the server: it is about the room, not the work');
// ...for the account that picked it: a browser whose choice was
// another account's takes this account's own scheme on the next poll,
// rather than carrying the first account's colors over.
// Asked of the poll until it has answered: a refresh joins one already out,
// whose answer may predate the switch, and the page then read abyss still,
// taking the two hallway checks below down with it.
// The pick above is on the account first: its save is sent and not waited
// for, and a status answer made before it landed says no scheme, which
// this browser would take up as the account's own (Default) and keep.
await refreshUntil(page, () => state.theme === 'nostromo', { timeout: 20000 }).catch(() => {});
const themeSaves = [];
const onSave = r => { if (r.method() === 'POST' && /\/api\/users$/.test(r.url()) && /"theme"/.test(r.postData() || '')) themeSaves.push(r.postData()); };
page.on('request', onSave);
await page.evaluate(() => {
  localStorage.setItem('bb.theme', 'abyss'); localStorage.setItem('bb.theme.who', 'somebody-else');
  document.documentElement.dataset.theme = 'abyss';
});
await refreshUntil(page, () => document.documentElement.dataset.theme === 'nostromo', { timeout: 20000 }).catch(() => {});
const switched = await page.evaluate(() =>
  ({ theme: document.documentElement.dataset.theme || 'default', who: localStorage.getItem('bb.theme.who'), account: state.theme }));
page.off('request', onSave);
ok(switched.theme === 'nostromo' && switched.who === 'test',
   `another account's choice in this browser gives way to this account's own scheme (${JSON.stringify(switched)})`);
// ...taken up and not written back: what the account holds is the
// account's already, and an older answer adopted here would otherwise be
// saved over its newest pick.
ok(themeSaves.length === 0, `...and a scheme taken up from the account is not saved to it again (${JSON.stringify(themeSaves)})`);
// Nostromo's dark half is the ship's corridors: square plates, and the one
// hazard stripe on the page along the dock's edge.
const hall = await page.evaluate(() => ({ square: getComputedStyle(document.documentElement).getPropertyValue('--r-control').trim(),
  plate: getComputedStyle(document.documentElement).getPropertyValue('--plate').trim() !== '',
  hatch: /repeating-linear-gradient/.test(getComputedStyle(document.querySelector('.pane .bar.dockbar') || document.body).backgroundImage) }));
ok(hall.square === '0' && hall.plate && hall.hatch, `...and Nostromo brings its corridor: square plates and the dock's hazard stripe (${JSON.stringify(hall)})`);
// No pattern is on the tall content of a notebook (bug #57): one rasterized
// across a long roadmap's whole scroll height is what Firefox for Android
// painted as striped tiles.
await page.evaluate(() => openNotebook(state.projects[0].name));
await page.waitForSelector('.pane .doc > .nb');
const scan = await page.evaluate(() => {
  const nb = document.querySelector('.pane .doc > .nb');
  const g = e => /url\(|repeating-linear-gradient/.test(getComputedStyle(e).backgroundImage);
  return { content: g(nb) || g(nb.parentElement) };
});
ok(!scan.content, `...and no pattern runs down a notebook's scroll height (${JSON.stringify(scan)})`);
// A surface that stops following the scheme does it silently: the text
// fields, the memory folds and the pane's title bar all sat in the default
// scheme's blue-gray through the first twelve because their color was typed
// in rather than named. A field is the cheapest one to keep honest.
// The notebook's add field, open just above: the sidebar has no text field now that the phone is a tab.
const fieldBg = () => page.$eval('.pane .nb #roadmapText', e => getComputedStyle(e).backgroundColor);
const nosField = await fieldBg();

await page.click('#uiMenu .sw[data-theme="default"]');
ok(await fieldBg() !== nosField,
   '...and a text field is painted from the scheme, not from a hardcoded hex');
ok(await page.evaluate(() => document.documentElement.dataset.theme) === undefined,
   'Default carries no attribute at all, so :root is simply left to stand');
// The scheme's other half: Dark, Light or System beside the swatches,
// applied on the press like a scheme, kept in the browser and on the
// account, and the swatches show the half that is on.
await section("The scheme's other half", async () => {
  const pageBg = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  // The page at rest after a pick: html.theming off, and no fade of the
  // body's own still running. The class goes 320ms after the press, and the
  // 300ms fade begins at the first frame after it, which a loaded machine
  // draws late: read in that tail, the color to come back to was one shade
  // short of the scheme's, a color no theme paints.
  const atRest = (also = '') => page.waitForFunction(mode => !document.documentElement.classList.contains('theming')
    && !document.body.getAnimations().length
    && (mode === '' || (document.documentElement.dataset.mode || 'dark') === mode), also, { timeout: 10000 });
  await atRest();
  const darkBg = await pageBg();
  ok(await page.$eval('#uiMenu [data-mode="dark"]', b => b.classList.contains('on')),
     'the gear offers Dark, Light and System, on Dark to begin with');
  await page.click('#uiMenu [data-mode="light"]');
  // Light on, and past its crossfade, as Default's above.
  await atRest('light').catch(() => {});
  ok(await page.evaluate(() => document.documentElement.dataset.mode) === 'light'
     && await pageBg() !== darkBg,
     'Light repaints the page on the press, the light half of the same scheme');
  ok(await page.evaluate(() => { try { return localStorage.getItem('bb.mode'); } catch (e) { return 'no storage'; } }) === 'light',
     '...and the browser keeps it, as it keeps the scheme');
  // Reduce motion sits beside Dark, Light and System, the account's own and
  // kept as the scheme is: on <html> at once, in this browser, and on
  // the account; every animation then ends where it would have, at once.
  const look = await page.evaluate(() => { const seg = document.querySelector('#uiMenu .modeseg').getBoundingClientRect(),
    mo = document.querySelector('#uiMenu .uimotion').getBoundingClientRect();
    return { same: Math.abs((seg.top + seg.bottom) / 2 - (mo.top + mo.bottom) / 2) <= 2, right: mo.left >= seg.right, menu: Math.round(document.querySelector('#uiMenu').getBoundingClientRect().width) }; });
  ok(look.same && look.right, `Reduce motion is on the line of Dark, Light and System, at its right (${JSON.stringify(look)})`);
  await page.check('#uiMenu #uiMotion');
  await page.waitForFunction(() => document.documentElement.dataset.motion === 'reduce', null, { timeout: 5000 });
  const still = await page.evaluate(async () => {
    const e = document.createElement('div'); e.style.animation = 'docIn .5s'; document.body.append(e);
    const d = getComputedStyle(e).animationDuration; e.remove();
    let kept = ''; try { kept = localStorage.getItem('bb.motion'); } catch (x) { kept = 'no storage'; }
    const st = await (await fetch('/api/status')).json();
    return { d, kept, gate: noMotion(), acct: st.motion };
  });
  await page.uncheck('#uiMenu #uiMotion');
  await page.waitForFunction(() => !document.documentElement.dataset.motion, null, { timeout: 5000 });
  ok(still.d === '0s' && still.kept === 'reduce' && still.gate && still.acct === 'reduce' && !(await page.evaluate(() => noMotion())),
     `Reduce motion beside the scheme's half stills the page, kept in this browser and on the account, and off again it moves (${JSON.stringify(still)})`);
  const swLight = await page.$eval('#uiMenu .sw[data-theme="moss"]', b => getComputedStyle(b).backgroundColor);
  // A switch's pick (the gear's Dark and Light) is the lit control on show:
  // the page's sub-nav is tabs with no fill since 17 Oct.
  // Waited for, not slept on: the Light crossfade and the button's
  // own color transition were still running 300ms in under a whole run.
  // A lit control in the light half is a soft tint of the second color with
  // the ink on it (the darkened fill was too dark).
  const white = await page.waitForFunction(() => { const e = document.querySelector('#uiMenu .modeseg button.on');
    if (!e) return false;
    const c = getComputedStyle(e), x = document.createElement('canvas').getContext('2d');
    x.fillStyle = c.backgroundColor; x.fillRect(0, 0, 1, 1);
    const [r, g, b] = x.getImageData(0, 0, 1, 1).data;
    return c.color === getComputedStyle(document.body).color && (r + g + b) / 3 > 190; }, null, { timeout: 5000 }).then(() => true, () => false);
  ok(white, `a lit control in the light half is a light tint with the ink on it (${
    await page.$eval('#uiMenu .modeseg button.on', e => getComputedStyle(e).color).catch(() => 'no button')})`);
  // Nostromo's light half is the ship's brighter rooms: wide round corners,
  // its panels pressed from one sheet, no hazard stripe on the dock; the
  // dark half keeps its corridor.
  await page.click('#uiMenu .sw[data-theme="nostromo"]');
  await page.waitForFunction(() => document.documentElement.dataset.theme === 'nostromo' && document.documentElement.dataset.mode === 'light', null, { timeout: 5000 });
  const lightShip = await page.evaluate(() => ({ r: getComputedStyle(document.documentElement).getPropertyValue('--r-control').trim(),
    plate: getComputedStyle(document.documentElement).getPropertyValue('--plate').trim() !== '',
    hatch: /repeating-linear-gradient/.test(getComputedStyle(document.querySelector('.pane .bar.dockbar') || document.body).backgroundImage) }));
  ok(lightShip.r === '12px' && lightShip.plate && !lightShip.hatch,
     `Nostromo under Light is the brighter rooms: round, pressed panels, no hazard stripe (${JSON.stringify(lightShip)})`);
  await page.click('#uiMenu [data-mode="dark"]');
  await page.waitForFunction(() => !document.documentElement.dataset.mode, null, { timeout: 5000 });
  const darkShip = await page.evaluate(() => ({ r: getComputedStyle(document.documentElement).getPropertyValue('--r-control').trim(),
    hatch: /repeating-linear-gradient/.test(getComputedStyle(document.querySelector('.pane .bar.dockbar') || document.body).backgroundImage) }));
  ok((darkShip.r === '0' || darkShip.r === '0px') && darkShip.hatch,
     `...and its dark half keeps the corridor, square with the dock's hazard stripe (${JSON.stringify(darkShip)})`);
  await page.click('#uiMenu [data-mode="light"]');
  await page.waitForFunction(() => document.documentElement.dataset.mode === 'light', null, { timeout: 5000 });
  await page.click('#uiMenu .sw[data-theme="default"]');
  await page.waitForFunction(() => !document.documentElement.dataset.theme, null, { timeout: 5000 });
  await page.click('#uiMenu [data-mode="dark"]');
  // Dark on, and past its crossfade.
  await atRest('dark').catch(() => {});
  const backDark = await page.evaluate(() => ({ mode: document.documentElement.dataset.mode, theme: document.documentElement.dataset.theme,
    kept: localStorage.getItem('bb.mode'), bg: getComputedStyle(document.body).backgroundColor,
    fading: document.documentElement.classList.contains('theming'), on: document.querySelector('#uiMenu [data-mode].on')?.dataset.mode,
    menu: !!document.querySelector('#uiMenu [data-mode="dark"]')?.offsetWidth }));
  ok(backDark.mode === undefined && backDark.bg === darkBg,
     `...and Dark puts it back, carrying no attribute at all${backDark.mode === undefined && backDark.bg === darkBg ? '' : ` (${JSON.stringify(backDark)}, wanted ${darkBg})`}`);
  ok(swLight !== await page.$eval('#uiMenu .sw[data-theme="moss"]', b => getComputedStyle(b).backgroundColor),
     '...the swatches having shown the light half while it was on');
});

// Escape shuts it, like the bell panel it sits beside.
await page.keyboard.press('Escape');
await page.waitForFunction(() => document.getElementById('uiMenu').hidden,
                           null, { timeout: 5000 });
ok(true, 'Escape closes the menu');

// The favicon set: served by the allow-list, linked from the head. Sizes and
// content types matter: a wrong type is a globe in the tab, silently.
const fav = await page.evaluate(async () => {
  const get = async u => { const r = await fetch(u);
    return [r.status, r.headers.get('content-type'), (await r.arrayBuffer()).byteLength]; };
  return { ico: await get('/favicon.ico'), svg: await get('/favicon.svg'),
           touch: await get('/apple-touch-icon.png'),
           links: [...document.querySelectorAll('link[rel*="icon"]')].map(l => l.getAttribute('href')) };
});
ok(fav.ico[0] === 200 && fav.ico[1] === 'image/x-icon' && fav.ico[2] > 1000, 'favicon.ico is served');
ok(fav.svg[0] === 200 && fav.svg[1] === 'image/svg+xml', 'favicon.svg is served');
ok(fav.touch[0] === 200 && fav.touch[1] === 'image/png', 'apple-touch-icon is served');
ok(fav.links.includes('/favicon.svg') && fav.links.includes('/favicon.ico')
   && fav.links.includes('/apple-touch-icon.png'), 'the head links all three');

// ---- which build this is ------------------------------------------------
// Beside the uptime, because an Unraid container keeps serving whatever it
// last pulled: "up two hours" and "has the fix" are different questions, and
// answering the second by inferring from the first is how a published fix and
// a stale container looked identical for a whole afternoon.
const build = await page.$eval('#build', e => ({ text: e.textContent.trim() }));
// The version rather than the commit, because it is the half that can be
// ordered: two shas do not say which came first, which is the question
// anybody reading this is actually asking.
ok(build.text === '0.4.0-dev.390+abc1234',
   'the header carries the ordered version the image was stamped with');
// The detail lives in the About popup now, since a phone cannot hover a tooltip,
// and the truncated string it showed instead answered nothing.
await page.click('#bAbout');
await page.waitForSelector('#aboutModal:not([hidden])');
const about = await page.$eval('#aboutModal', e => e.textContent);
ok(about.includes('abc1234def5678901234567890abcdef12345678')
   && about.includes('2026-08-21T19:30Z') && /An update moves it/.test(about),
   '...and About carries the whole commit, the build time and where to look');
await page.click('#aboutClose');
await page.waitForSelector('#aboutModal', { state: 'hidden' });
// Escape and the backdrop let a person out too: after an update the
// popup opens itself over whatever they came to do.
await page.click('#bAbout');
await page.waitForSelector('#aboutModal:not([hidden])');
await page.keyboard.press('Escape');
await page.waitForSelector('#aboutModal', { state: 'hidden' });
ok(true, 'Escape closes About');
await page.click('#bAbout');
await page.waitForSelector('#aboutModal:not([hidden])');
await page.click('#aboutModal', { position: { x: 4, y: 4 } });
await page.waitForSelector('#aboutModal', { state: 'hidden' });
ok(true, '...and so does a click on the page under it');
// One place for a dialog and the keyboard: focus goes in as it opens,
// Tab and Shift+Tab go round inside it, Escape closes the one on top, and
// the focus comes back to what opened it.
await section("One place for a dialog and the keyboard", async () => {
  await page.focus('#bAbout');
  await page.keyboard.press('Enter');
  await page.waitForSelector('#aboutModal:not([hidden])');
  await page.waitForFunction(() => document.getElementById('aboutModal').contains(document.activeElement), null, { timeout: 3000 })
    .catch(() => {});
  ok(await page.evaluate(() => document.getElementById('aboutModal').contains(document.activeElement)),
     'a dialog takes the focus as it opens, so a screen reader and Tab start in it');
  let out = 0;
  for (let i = 0; i < 25; i++){
    await page.keyboard.press(i % 5 === 4 ? 'Shift+Tab' : 'Tab');
    if (!(await page.evaluate(() => document.getElementById('aboutModal').contains(document.activeElement)))) out++;
  }
  ok(out === 0, `Tab and Shift+Tab go round inside it, never out to the page behind (${out} of 25 presses left it)`);
  // A second dialog over the first: Escape is the top one's alone.
  await page.evaluate(() => openReport(''));
  await page.waitForSelector('#reportModal:not([hidden])');
  await page.keyboard.press('Escape');
  await page.waitForSelector('#reportModal', { state: 'hidden' });
  ok(await page.evaluate(() => !document.getElementById('aboutModal').hidden),
     'Escape closes the dialog on top, and the one under it stays open');
  await page.keyboard.press('Escape');
  await page.waitForSelector('#aboutModal', { state: 'hidden' });
  ok(await page.evaluate(() => document.activeElement?.id === 'bAbout'),
     `...then that one, and the focus is back on the button that opened it (${await page.evaluate(() => document.activeElement?.id || document.activeElement?.tagName)})`);
  // Every dialog is named by its title: the attribute was spelled
  // aria-labeledby on all of them, which no screen reader reads.
  const names = await page.evaluate(() => ({
    wrong: document.querySelectorAll('[aria-labeledby]').length,
    dangling: [...document.querySelectorAll('[aria-labelledby]')]
      .filter(e => !e.getAttribute('aria-labelledby').split(/\s+/).every(id => document.getElementById(id)))
      .map(e => e.id || e.className) }));
  ok(names.wrong === 0 && names.dangling.length === 0,
     `every dialog names its title by aria-labelledby, and each title is there (${JSON.stringify(names)})`);
  await page.evaluate(() => { const t = tabs.find(x => x.kind === 'term'); if (t) dockShow(t.id); });
  const tabs = await page.evaluate(() => ({
    list: document.querySelector('#pane1 .dockline')?.getAttribute('role'),
    on: [...document.querySelectorAll('#pane1 .dockline [role=tab][aria-selected=true]')].map(b => b.dataset.dock),
    cur: panes[1] }));
  ok(tabs.list === 'tablist' && tabs.on.length === 1 && tabs.on[0] === tabs.cur,
     `the dock's line is a tablist, with the terminal showing marked selected (${JSON.stringify(tabs)})`);
});
// ---- the welcome panel: a guide and the changelog behind one switch -------------
// The same popup opens itself twice in an account's life: on the guide the
// first time the account signs in, and on the changelog once after every
// image update. Closing it is the acknowledgement. The fixture owner is
// seeded as having read both, or every file here would open under it.
await section("the welcome panel", async () => {
  const prefs = async p => (await fetch(URL + 'api/users', { method: 'POST',
    headers: OWNER,
    body: JSON.stringify({ action: 'prefs', prefs: p }) })).json();
  await prefs({ welcome_seen: false });
  await page.reload(); await ready(page);
  // An administrator has Home's Getting started for this:
  // the guide over it would be two at once, so it does
  // not open by itself for one; it is About's, on its guide.
  await quiet(2500);
  ok(await page.$eval('#aboutModal', e => e.hidden),
     'an administrator who has not read the guide is not shown it on sign-in: Home\'s Getting started is theirs');
  // ...and is still told of an update, never having closed About: the
  // one who runs the updates is the one who reads what changed.
  await prefs({ welcome_seen: false, image_seen: 'ffffffffffffffffffffffffffffffffffffffff' });
  await page.reload(); await ready(page);
  const told = await page.waitForSelector('#updatedBand:not([hidden])', { timeout: 15000 }).then(() => true, () => false);
  ok(told && /^Updated to \S/.test(await page.$eval('#updatedSay', e => e.textContent)) && await page.$eval('#aboutModal', e => e.hidden),
     '...and one who never closed About is told Updated to its version on a build they have not seen, with no guide over Home');
  // A first sign-in has met no build before this one: nothing was
  // updated, so nothing is said, and this build is noted as the one the
  // account started on.
  await prefs({ welcome_seen: false, image_seen: '' });
  await page.reload(); await ready(page);
  const noted = await page.waitForFunction(async () => (await (await fetch('/api/status')).json()).welcome.image_seen === 'abc1234def5678901234567890abcdef12345678', null, { timeout: 10000 })
    .then(() => true, () => false);
  await quiet(800);
  ok(noted && await page.$eval('#updatedBand', e => e.hidden) && await page.$eval('#aboutModal', e => e.hidden),
     '...and a first sign-in is not told Updated to: the build it starts on is noted with nothing said');
  await page.click('#bAbout');
  await page.waitForSelector('#aboutModal:not([hidden])', { timeout: 15000 });
  await page.click('.abswitch [data-ab="guide"]');
  await page.waitForFunction(() => /As an administrator/.test($('abGuide').textContent), null, { timeout: 15000 });
  ok(await page.$eval('#abGuide', e => !e.hidden && /Your profile/.test(e.textContent) && /As an administrator/.test(e.textContent)),
     '...and About opens on the guide: the administrator\'s, for an owner');
  // The guide is docs/start-here.md, so About and Help cannot drift apart;
  // a plain account's leaves out the administrator's section alone.
  const guide = await page.evaluate(async () => {
    const doc = await (await fetch('/api/help?doc=start-here')).json();
    const plain = abGuideText(doc.text, false);
    return { heads: [...document.querySelectorAll('#abGuide h3')].map(h => h.textContent),
             docHeads: (doc.text.match(/^## .+$/gm) || []).map(h => h.slice(3)),
             plainAdmin: /As an administrator/.test(plain), plainLast: /Two habits worth having/.test(plain) };
  });
  ok(guide.heads.join('|') === guide.docHeads.join('|') && !guide.plainAdmin && guide.plainLast,
     `About's guide is docs/start-here.md, section for section, and a plain account's leaves out As an administrator only (${guide.heads.join(', ')})`);
  // A link to a doc reads as its title, not its file name; a heading
  // starts where the text under it starts; and the guide has the box, with
  // the build lines on the changelog's page rather than under it.
  const look = await page.evaluate(() => {
    const g = $('abGuide'), h = g.querySelector('h3'), p = h.nextElementSibling;
    const box = document.querySelector('#aboutModal > .box').getBoundingClientRect();
    return { links: [...g.querySelectorAll('a.wklink')].map(a => a.textContent),
             indent: Math.round(h.getBoundingClientRect().left - p.getBoundingClientRect().left),
             caps: getComputedStyle(h).textTransform,
             share: Math.round(100 * g.getBoundingClientRect().height / box.height),
             build: !$('abBuild').hidden };
  });
  ok(look.links.length && look.links.every(t => !/\.md$/.test(t)) && look.links.includes('How AerieOS works')
     && look.indent === 0 && look.caps === 'none' && look.share >= 65 && !look.build,
     `the guide's links read as the docs' titles, its headings sit flush with their text, and it fills the box (${JSON.stringify(look)})`);
  // Credits: what AerieOS is built on, each with its license.
  await page.click('.abswitch [data-ab="credits"]');
  const cred = await page.$eval('#abCredits', e => ({ hidden: e.hidden, rows: e.querySelectorAll('.tline').length,
    novnc: /noVNC/.test(e.textContent), lic: /MPL-2\.0/.test(e.textContent), build: !document.querySelector('#abBuild').hidden }));
  ok(!cred.hidden && cred.rows >= 20 && cred.novnc && cred.lic && !cred.build,
     `About's Credits lists what AerieOS is built on, with licenses (${JSON.stringify(cred)})`);
  await page.click('.abswitch [data-ab="log"]');
  ok(await page.$eval('#abBuild', e => !e.hidden), '...and the build lines are under the changelog');
  // Whatever the top section is: Unreleased while entries are accumulating,
  // a dated number the moment somebody bumps. Asserted on the SHAPE (a
  // heading and at least one line under it) rather than on the wording of
  // one of the two, which a bump changes and which reddened this file the
  // day 0.5.0 was cut.
  // Waited on the rendered shape, not on "any text": the panel is filled by
  // a fetch, and a wait that any non-empty content satisfies returns while
  // the list is still being written.
  await page.waitForFunction(() => {
    const e = document.querySelector('#abLog');
    return e && !e.hidden && e.querySelector('h4') && e.querySelector('li');
  }, null, { timeout: 15000 });
  const logShown = await page.$eval('#abLog', e => ({
    hidden: e.hidden, h4: !!e.querySelector('h4'), li: !!e.querySelector('li'),
    text: (e.textContent || '').slice(0, 90) }));
  ok(!logShown.hidden && logShown.h4 && logShown.li,
     `...and the switch shows the changelog, from the file beside the server (${
       JSON.stringify(logShown)})`);
  // What the panel is FOR is "what changed in the build in front of me", and
  // the file behind it grows for the life of the project, and the first bump
  // here put a year of work into one section nobody could read. So it shows
  // what is unreleased plus the newest minor's own releases, and counts what
  // it left out rather than quietly ending. Checked against the real file,
  // which is the one this panel serves.
  const wl = await page.evaluate(async () => await (await fetch('/api/welcome')).json());
  const titles = wl.sections.map(s => s.title);
  ok(wl.series
       ? titles.every(x => x === 'Unreleased' || x.startsWith(wl.series + '.'))
       : (wl.held === 0 && titles.every(x => x === 'Unreleased')),
     `...trimmed to what is unreleased and the ${wl.series || 'no'} releases (${titles.join(', ')})`);
  // The trim itself, on a ladder this repo does not have yet: the newest
  // minor's patches stay, everything under it goes, and Unreleased is never
  // a release to count.
  const trim = JSON.parse(execFileSync('python3', ['-c', `
import importlib.util, json
spec = importlib.util.spec_from_file_location("changelog", ${
  JSON.stringify(new globalThis.URL('../changelog.py', import.meta.url).pathname)})
cl = importlib.util.module_from_spec(spec); spec.loader.exec_module(cl)
secs = [{"title": t, "entries": [{"text": t, "shas": []}]} for t in
        ["Unreleased", "0.7.1 \u2014 2026-10-02", "0.7.0 \u2014 2026-10-01",
         "0.6.3 \u2014 2026-09-20", "0.6.0 \u2014 2026-09-01", "0.5.0 \u2014 2026-08-01"]]
kept, held, series = cl.since_minor(secs)
print(json.dumps({"kept": [s["title"] for s in kept], "held": held, "series": series}))
`], { encoding: 'utf8' }).trim().split('\n').pop());
  ok(trim.series === '0.7' && trim.held === 3
     && trim.kept.join('|') === 'Unreleased|0.7.1 \u2014 2026-10-02|0.7.0 \u2014 2026-10-01',
     `a newer minor takes the older ones off the panel, and they are counted (${
       JSON.stringify(trim)})`);
  // The categories a release was arranged into are shown here too: the panel
  // used to flatten them into one list, which is the arrangement thrown away
  // at the one place most people read it.
  await page.evaluate(() => abDrawLog({ present: true, seen: '', held: 0, series: '0.7',
    sections: [{ title: '0.7.0 \u2014 2026-10-01', entries: [
      { text: 'a loose note', shas: [], cat: '' },
      { text: 'a new tab', shas: [], cat: 'Added' },
      { text: 'a second new tab', shas: [], cat: 'Added' },
      { text: 'pairing works again', shas: [], cat: 'Fixed' }]}]}));
  const grouped = await page.$eval('#abLog', e => ({
    cats: [...e.querySelectorAll('.abcat')].map(c => c.textContent),
    lists: [...e.querySelectorAll('ul')].map(u =>
      [...u.children].map(li => li.textContent)),
    stray: [...e.querySelectorAll('ul > :not(li)')].length }));
  ok(grouped.cats.join('|') === 'Added|Fixed'
     && grouped.lists.length === 3
     && grouped.lists[0].join() === 'a loose note'
     && grouped.lists[1].join() === 'a new tab,a second new tab'
     && grouped.lists[2].join() === 'pairing works again'
     && grouped.stray === 0,
     `a release's categories are shown, each over its own lines (${
       JSON.stringify(grouped.cats)}, ${grouped.lists.length} lists)`);

  // A release the size of the first bump (everything ever logged, dated in
  // one move) is capped with a press to see the rest. Not the section
  // holding the "new since you last looked" line, which is the one thing
  // somebody opening this panel came for.
  await page.evaluate(() => abDrawLog({ present: true, seen: '', held: 0, series: '0.7',
    sections: [{ title: '0.7.0 \u2014 2026-10-01', entries:
      Array.from({ length: 60 }, (_, n) => ({ text: `line ${n}`, shas: [], cat: '' })) }] }));
  const capped = await page.$eval('#abLog', e => ({
    shown: e.querySelectorAll('li').length,
    more: e.querySelector('[data-abmore]')?.textContent.trim() || '' }));
  ok(capped.shown === 25 && /show all 60/.test(capped.more),
     `a release of sixty lines draws twenty-five and offers the rest (${
       capped.shown}, "${capped.more}")`);
  await page.click('#abLog [data-abmore]');
  ok(await page.$$eval('#abLog li', ls => ls.length) === 60
     && await page.$('#abLog [data-abmore]') === null,
     '...and the press draws the whole of it, with nothing left to press');
  // ...while a section carrying the boundary is never cut, whatever its size:
  // the line marking what is new is the panel's whole job on an update.
  await page.evaluate(() => abDrawLog({ present: true, seen: 'deadbee', held: 0, series: '0.7',
    sections: [{ title: '0.7.1 \u2014 2026-10-02', entries:
      Array.from({ length: 60 }, (_, n) => ({ text: `line ${n}`, shas: n === 50 ? ['deadbee'] : [], cat: '' })) }] }));
  ok(await page.$$eval('#abLog li', ls => ls.length) === 60
     && await page.$('#abLog .abnew') !== null,
     '...and a section holding the "new since you last looked" line is drawn whole');

  // ...and the panel says where they went, in a line rather than by stopping.
  await page.evaluate(() => abDrawLog({ present: true, seen: '', held: 4, series: '0.7',
    sections: [{ title: '0.7.0 \u2014 2026-10-01', entries: [{ text: 'zz-stand-in-line-zz', shas: [] }] }] }));
  const held = await page.$eval('#abLog', e => ({
    line: e.querySelector('#abHeld')?.textContent || '',
    words: (e.querySelector('#abHeld')?.textContent || '').trim().split(/\s+/).length }));
  ok(/4 earlier releases are in CHANGELOG\.md\./.test(held.line) && held.words <= 25,
     `...and the panel says so in one line, naming where the rest is (${held.line})`);
  // Put the real answer back under it: the panel opens again below.
  await page.evaluate(() => abLoadLog());
  await page.waitForFunction(
    () => !/zz-stand-in-line-zz/.test(document.querySelector('#abLog')?.textContent || ''),
    null, { timeout: 15000 });
  // A read that fails is said and never kept as the answer: the changelog
  // and the guide are each read again at the next look.
  const reread = await page.evaluate(async () => {
    const real = getJSON, away = { error: 'the controller did not answer', unreached: true };
    const out = {};
    abLogLoaded = false; abGuideDoc = null;
    getJSON = (path, o) => path === '/api/welcome' || path === '/api/help?doc=' + AB_GUIDE_DOC ? Promise.resolve(away) : real(path, o);
    try{
      await abLoadLog();
      out.log = { said: document.querySelector('#abLog').textContent.trim(), kept: abLogLoaded };
      await abLoadGuide();
      out.guide = { kept: abGuideDoc !== null };
    }finally{ getJSON = real; }
    await abLoadLog();
    await abLoadGuide();
    out.back = { log: abLogLoaded && !!document.querySelector('#abLog h4'), guide: !!abGuideDoc?.text };
    return out;
  });
  ok(reread.log.said === 'The changelog could not be read: the controller did not answer.' && !reread.log.kept && !reread.guide.kept,
     `a changelog or a guide whose read failed says so in a sentence and is not kept as the answer (${JSON.stringify(reread)})`);
  ok(reread.back.log && reread.back.guide, `...and each is read again at the next look (${JSON.stringify(reread.back)})`);

  await page.click('#aboutClose');
  await page.waitForSelector('#aboutModal', { state: 'hidden' });
  const seen = await page.waitForFunction(async () => (await (await fetch('/api/status')).json()).welcome.seen === true, null, { timeout: 10000 })
    .then(() => true, () => false);
  ok(seen, 'closing it marks the guide read, so it does not open again');
  await page.reload(); await ready(page);
  await quiet(800);
  ok(await page.$eval('#aboutModal', e => e.hidden), '...and a reload leaves it shut');
  // An image this account has not seen: one line under the header, Updated
  // to its version, never a dialog nobody asked for (Perch); its What
  // changed opens the changelog.
  await prefs({ image_seen: 'ffffffffffffffffffffffffffffffffffffffff' });
  await page.reload(); await ready(page);
  await page.waitForSelector('#updatedBand:not([hidden])', { timeout: 15000 });
  await quiet(800);
  const line = await page.evaluate(() => ({ said: $('updatedSay').textContent, about: !$('aboutModal').hidden }));
  ok(/^Updated to \S/.test(line.said) && !line.about, `an image update is one line under the header, Updated to its version, and no dialog (${line.said})`);
  await page.click('#updatedLog');
  await page.waitForSelector('#aboutModal:not([hidden])', { timeout: 15000 });
  ok(await page.$eval('#abLog', e => !e.hidden) && await page.$eval('#abGuide', e => e.hidden) && await page.$eval('#updatedBand', e => e.hidden),
     '...its What changed opens the panel on the changelog, the line gone');
  await page.click('#aboutClose');
  await page.waitForSelector('#aboutModal', { state: 'hidden' });
  await page.waitForFunction(async () => (await (await fetch('/api/status')).json()).welcome.image_seen === 'abc1234def5678901234567890abcdef12345678', null, { timeout: 10000 });
  ok(true, '...and reading it acknowledges this image, so the next update is the next time');
  // A press anywhere else puts the line away, and acknowledges it too.
  await prefs({ image_seen: 'ffffffffffffffffffffffffffffffffffffffff' });
  await page.reload(); await ready(page);
  await page.waitForSelector('#updatedBand:not([hidden])', { timeout: 15000 });
  await page.evaluate(() => document.body.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true })));
  const gone = await page.waitForFunction(async () => $('updatedBand').hidden
    && (await (await fetch('/api/status')).json()).welcome.image_seen === 'abc1234def5678901234567890abcdef12345678', null, { timeout: 10000 })
    .then(() => true, () => false);
  ok(gone && await page.$eval('#aboutModal', e => e.hidden), '...and the next press elsewhere puts it away and acknowledges it, with no dialog');
});
// An image built before versions existed still has a commit, and the header
// falls back to it rather than going blank.
ok(await page.evaluate(() => { drawBuild({ rev: 'deadbee1234', built: '' });
                               return document.getElementById('build')
                                      .textContent === 'deadbee'; }),
   '...falling back to the commit for an image with no version');
// An image built outside CI carries no stamp, and says so rather than leaving
// a gap that reads as "this dashboard is too old to tell you", in the label
// and in the popup both.
ok(await page.evaluate(() => { drawBuild({ rev: '', built: '' });
                               return document.getElementById('build')
                                        .textContent === 'unstamped'
                                 && /built outside CI/.test(
                                      document.getElementById('aRev').textContent); }),
   'an unstamped image says so, rather than showing nothing');
await page.evaluate(() => refresh());

// The fixture's Claude session ends here: what follows starts from no
// conversation running on alpha, and opens its own where it needs one.
tmuxKill('claude-alpha');
await page.evaluate(() => refresh());

// ---- every node's runner, on the CI runner page ----------------------------
// A view of the NODES' runners: one row each above the chosen node's section.
// Drawn directly, because
// each state needs a node to be in a particular one.
const runnerCard = rows => page.evaluate(x => {
  const keep = state.node_runners; state.node_runners = x;
  const box = document.createElement('div');
  box.innerHTML = runnerRows();
  state.node_runners = keep;
  return { body: box.textContent, pills: [...box.querySelectorAll('.sub')].map(e => e.className) };
}, rows);

let rc = await runnerCard([]);
ok(rc.body === '', 'with no runner anywhere there is no list: the node\'s own section says how to add one');
// At a phone's width a row wraps, its state on a line of its own, rather
// than running off the edge.
const narrowRows = await page.evaluate(() => {
  const keep = state.node_runners;
  state.node_runners = [{ id: 'n_x', node: 'devbox-rh', url: 'http://192.168.1.77:3000/lab/hello', live: true,
                          installed: true, listening: true, busy: false, labels: [] }];
  const box = document.createElement('div'); box.style.width = '300px'; box.style.position = 'absolute';
  box.innerHTML = runnerRows(); document.body.append(box);
  const row = box.querySelector('.row');
  const out = { over: row.scrollWidth - row.clientWidth, lines: row.getBoundingClientRect().height > 50 };
  box.remove(); state.node_runners = keep;
  return out;
});
ok(narrowRows.over <= 1 && narrowRows.lines,
   `at a phone's width a runner row wraps rather than running off the edge (${JSON.stringify(narrowRows)})`);
rc = await runnerCard([{ node: 'node-1', live: true, installed: true,
  listening: true, busy: false, labels: ['node-1'] }]);
ok(/node-1/.test(rc.body) && /listening, idle/.test(rc.body),
   'a listening node runner leads with the node\'s name, which is the label a workflow uses');
rc = await runnerCard([{ node: 'node-1', live: false, installed: true,
  listening: true, busy: false, labels: [] }]);
ok(/quiet/.test(rc.body) && rc.pills.some(c => /warn/.test(c)),
   '...and a runner on a node nobody has heard from lately is amber, not green');
rc = await runnerCard([{ node: 'node-2', live: true, installed: false, listening: false,
  busy: false, labels: [], failed: { id: 'j_1', ended: 1789350000, why: "Libicu's dependencies is missing for Dotnet Core 6.0" } }]);
ok(/install failed (?!: )\S/.test(rc.body) && /Libicu's dependencies is missing/.test(rc.body)
   && rc.pills.some(c => /\bbad\b/.test(c)) && !/not reported yet/.test(rc.body),
   `a runner install that failed says so with its reason and WHEN, in red, not as still waiting (${rc.body.slice(0, 60)})`);
rc = await runnerCard([{ node: 'node-2', live: true, installed: true, listening: true,
  busy: false, labels: [], removing: true }]);
ok(/removing now/.test(rc.body) && !/listening/.test(rc.body),
   '...and a runner being removed says that, ahead of the listening it was doing');
rc = await runnerCard([{ node: 'node-2', live: true, installed: false, listening: false,
  busy: false, labels: [], installing: true }]);
ok(/installing/.test(rc.body) && !/not reported yet/.test(rc.body),
   '...and one being installed right now says that instead');
await page.evaluate(() => refresh());

// Lock and Archive, two presses since the operator split them.
// The lock: its owner's leaves the card in the grid with its mark and its
// owner working; an administrator's shuts the owner out as well.
await page.evaluate(() => { refresh(); openProjectsTab(); });
await page.waitForSelector('.pgrid .pcard[data-row="alpha"] [data-lock]', { timeout: 10000, state: 'attached' });
ok(await page.$eval('.pgrid .pcard[data-row="alpha"]', c => !!c.querySelector('.pcback [data-lock]')
     && c.querySelector('.pcback [data-lock]').getAttribute('aria-label') === 'Lock' && !!c.querySelector('.pcfront [data-kmark]')),
   "its owner's card carries Lock on its back and Archive by its name, as two presses");
await page.evaluate(() => setLocked('alpha', true));
await page.waitForFunction(() => !!document.querySelector('.pgrid .pcard[data-row="alpha"] .lockmark'), { timeout: 15000 });
const ownLock = await page.$eval('.pgrid .pcard[data-row="alpha"]', r => ({
  folded: !!r.closest('details.sect'), mark: r.querySelector('.lockmark')?.textContent.trim(),
  claudeDead: !!r.querySelector('[data-c="alpha"]')?.disabled && /locked/.test(saidOf(r.querySelector('[data-c="alpha"]'))),
  menu: [...r.querySelectorAll('.pcback .pcacts button')].map(b => b.getAttribute('aria-label')) }));
ok(!ownLock.folded && ownLock.mark === 'locked' && !ownLock.claudeDead && ownLock.menu.includes('Unlock'),
   `its owner's lock keeps the card in the grid, marked locked, with the owner's own Start not shut by it and Unlock on its back (${JSON.stringify(ownLock)})`);
await page.evaluate(() => setLocked('alpha', false));
// An administrator's lock (this account owns alpha, so it is written as one).
writeFileSync(`${DIR}/state/locked-projects.json`, JSON.stringify({ alpha: { by: 'u_0000aaaa', admin: true }, delta: { by: 'u_0000aaaa', admin: true } }));
await page.evaluate(() => refresh());
await page.waitForFunction(
  () => document.querySelector('.pgrid .pcard[data-row="alpha"] [data-c]')?.disabled === true,
  { timeout: 15000 });
const locked = await page.$eval('.pgrid .pcard[data-row="alpha"]', r => ({
  claude: r.querySelector('[data-c="alpha"]')?.disabled,
  shell:  !!r.querySelector('[data-s="alpha"]'),
  note:   r.textContent.replace(/\s+/g, ' '),
  menu:   [...r.querySelectorAll('.pcback .pcacts button')].map(b => b.getAttribute('aria-label')),
}));
ok(locked.claude === true, "an administrator's lock takes its Start away, its owner's included");
ok(locked.shell, '...and leaves the shell, which is the operator\'s own way in');
ok(locked.menu.includes('Admin: Unlock'), `...and an administrator is offered Admin: Unlock, saying whose lock it lifts (${locked.menu.join(', ')})`);
  // The MARK, not a sentence. The row used to carry a whole line under the
  // name restating what the padlock already says, on every locked row forever.
  const note = await page.$eval('.pgrid .pcard[data-row="alpha"]',
    r => r.textContent.replace(/\s+/g, ' '));
  ok(!/read-only/.test(note) && !/no Claude session/.test(note),
     '...marked with the padlock alone, not a sentence under the name as well');
  // ...drawn as a line, as everywhere else, and saying its word: on the card
  // it took the default fill and was a black blob with no word (16 Oct).
  const mark = await page.$eval('.pgrid .pcard[data-row="alpha"] .lockmark', m => {
    const g = getComputedStyle(m.querySelector('svg'));
    return { fill: g.fill, stroke: g.stroke, said: m.textContent.trim() };
  });
  ok(mark.fill === 'none' && mark.stroke !== 'none' && mark.said === 'locked by an administrator',
     `...the padlock drawn as a line in the dim color, with its words beside it (${JSON.stringify(mark)})`);
writeFileSync(`${DIR}/state/locked-projects.json`, JSON.stringify({ delta: { by: 'u_0000aaaa', admin: true } }));   // the fixture's own lock, kept
await page.evaluate(() => refresh());
// Archive: a person's own, and the space works as any other. Its card
// leaves the grid for the Archived fold at the page's foot, shut, with
// Unarchive by its name and the same star, Group and controls as before;
// a favorite stays on Home.
await page.evaluate(() => setArchived('alpha', true));
await page.waitForFunction(() => !!document.querySelector('.doc .projtab details.sect[data-sect="projects:archived"] .pcard[data-row="alpha"]'), { timeout: 15000 });
  const arch = await page.evaluate(() => {
    const c = document.querySelector('.doc .projtab .pcard[data-row="alpha"]');
    const fold = c?.closest('details.sect');
    return { fold: fold?.dataset.sect || '', foldShut: fold ? !fold.open : null,
             said: fold?.querySelector(':scope > summary .sst')?.textContent || '',
             back: [...(c?.querySelectorAll('.pcback .pcacts button') || [])].map(b => b.getAttribute('aria-label')),
             add: !!c?.querySelector('.pcfront [data-repadd]'),
             star: !!c?.querySelector('.pcfront [data-pmark]'),
             unarchive: c?.querySelector('.pcfront [data-kmark]')?.getAttribute('aria-label') || '',
             mark: !!c?.querySelector('.lockmark'),
             home: (state?.projects || []).find(p => p.name === 'alpha')?.pinned
               ? projectList().filter(x => x.pinned).some(x => x.key === reposOf('alpha')) : null };
  });
  ok(arch.fold === 'projects:archived' && arch.foldShut === true && /^\d+ spaces?$/.test(arch.said)
     && /^Unarchive/.test(arch.unarchive) && arch.star && arch.back.some(t => /^Group/.test(t)) && arch.add && arch.home !== false && !arch.mark,
     `an archived space's card is folded away under Archived, Unarchive by its name, its star, its Group and Add repository as any card's, a favorite still a favorite, and not locked (${JSON.stringify(arch)})`);
// Turned over inside the fold, its back is whole on the screen: every
// control of it above the dock's line and nothing over it, the dock shut
// as a person pulls it down to work on the page.
await section("Turned over inside the fold, its back is whole on the screen", async () => {
  await page.evaluate(() => dockToggle(false));
  await pjMenu('alpha');
  // The page scrolls smoothly: brought into view, then measured once it is there.
  await page.evaluate(() => [...(document.querySelector('.doc .projtab .pcard[data-row="alpha"]')?.querySelectorAll('.pcback .pcacts button') || [])]
    .pop()?.scrollIntoView({ block: 'center' }));
  // What the check below reads, a toast looked through as it does.
  await page.waitForFunction(() => {
    const c = document.querySelector('.doc .projtab .pcard[data-row="alpha"]'), last = c && [...c.querySelectorAll('.pcback .pcacts button')].pop();
    if (!last || !c.classList.contains('flipped')) return false;
    const r = last.getBoundingClientRect(), foot = Math.min(innerHeight, document.querySelector('.pane.dock')?.getBoundingClientRect().top || innerHeight);
    const toast = document.getElementById('toast');
    if (toast) toast.style.visibility = 'hidden';
    const at = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    if (toast) toast.style.visibility = '';
    return r.bottom <= foot && (at === last || last.contains(at));
  }, null, { timeout: 10000 }).catch(() => {});
  const seen = await page.evaluate(() => {
    const c = document.querySelector('.doc .projtab .pcard[data-row="alpha"]'), last = c && [...c.querySelectorAll('.pcback .pcacts button')].pop();
    if (!last) return { open: false };
    const r = last.getBoundingClientRect(), foot = Math.min(innerHeight, document.querySelector('.pane.dock')?.getBoundingClientRect().top || innerHeight);
    // A toast passing over it is the page's, and gone in seconds: looked through.
    const toast = document.getElementById('toast');
    if (toast) toast.style.visibility = 'hidden';
    const at = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    if (toast) toast.style.visibility = '';
    const sc = c.closest('.doc'), fold = c.closest('details.sect');
    return { open: c.classList.contains('flipped'), bottom: Math.round(r.bottom), foot: Math.round(foot), top: at === last || last.contains(at),
             over: at?.className || at?.tagName, doc: sc && [sc.scrollTop, sc.scrollHeight, sc.clientHeight], fold: fold && Math.round(fold.getBoundingClientRect().bottom) };
  });
  ok(seen.open && seen.bottom <= seen.foot && seen.top,
     `...and Edit turns it over in the fold, its last control on screen and nothing over it (${JSON.stringify(seen)})`);
  await page.evaluate(() => flipCard(reposOf('alpha')));
});
await page.evaluate(() => setArchived('alpha', false));
// Unlocking is what is under test, so it is the LOCK that has to stop being
// the reason. The button stays dead here for a different one (alpha has no
// node in this fixture and a Claude session runs on one), and that is the
// row saying one thing at a time rather than two.
await page.waitForFunction(
  () => {
    const b = document.querySelector('.pgrid .pcard[data-row="alpha"] [data-c]');
    return !document.querySelector('.pgrid .pcard[data-row="alpha"] .lockmark')
      && !/locked/.test(saidOf(b));
  },
  { timeout: 15000 });
// Not the disabled state: this fixture has a live claude-alpha session, and
// a button that would take you to a running conversation stays usable
// whatever the node arrangement says.
const backTitle = await page.$eval('.pgrid .pcard[data-row="alpha"] [data-c]',
                                   b => saidOf(b));
ok(!/locked/.test(backTitle) && /no node/.test(backTitle),
   `unlocking gives the row back, and what is left to say is the node it has not got (${
      backTitle.slice(0, 60)})`);

// The Projects tab: every project, pinned or not, and the same controls on
// each. The thumbtack decides only where a project is met, not what it can do.
await page.evaluate(() => openProjectsTab());
await page.waitForSelector('.doc .projtab .pcard', { timeout: 15000 });
const inTab = await page.$$eval('.doc .projtab .pcard .name', ns => ns.map(n => n.textContent.trim()));
ok(inTab.length >= 2 && inTab.includes('alpha'),
   'the Spaces page lists every space');
ok(await page.$eval('.doc .projtab .pcard', r =>
     !!r.querySelector('[data-open]') && !!r.querySelector('[data-s]')
     && !!r.querySelector('[data-kmark]') && !!r.querySelector('[data-lock]') && !!r.querySelector('[data-pmark]')),
   '...with the same controls on a card: its page, shell, Archive, Lock and the pin');

// Groups: a label of this account's that keeps
// projects together on the page, set from a card's menu in a box under its
// name, the groups made already offered; an empty answer takes it out.
await section("Groups (the operator, 18 Oct)", async () => {
  const group = async (name, to) => {
    await pjMenu(name);
    await page.click(`.doc .projtab .pcard[data-row="${name}"] [data-pgroup]`);
    await page.waitForSelector('.doc .projtab .askline input', { timeout: 5000 });
    await page.fill('.doc .projtab .askline input', to);
    await page.click('.doc .projtab .askline [data-askok]');
  };
  await group('beta', 'Clients');
  await page.waitForSelector('.doc .projtab .pjgroup[data-group="Clients"] .pcard[data-row="beta"]', { timeout: 15000 });
  const g = await page.$eval('.doc .projtab .pjgroup[data-group="Clients"]', s => ({
    head: s.querySelector('.pjgname').textContent.replace(/\s+/g, ' ').trim(),
    cards: [...s.querySelectorAll('.pcard')].map(c => c.dataset.row) }));
  // The groups as chips over the grid, as the Containers page's are:
  // All, No group and Clients, each counted; a chip
  // narrows the grid to its group, and All brings the rest back.
  const chips = await page.$$eval('.doc .projtab #pjChips [data-pjchip]', cs => cs.map(c =>
    `${c.firstChild.textContent.trim()} ${c.querySelector('.pill')?.textContent.trim()}`));
  // Pressed once the cards the grouping moved have come to rest: the page
  // follows a card that slides, and a chip pressed while it did was let go
  // of over whatever had come under the pointer (down on the chip, up on a div).
  await page.waitForFunction(() => { const t = document.querySelector('.doc .projtab'), c = t.querySelector('#pjChips [data-pjchip="Clients"]');
    const at = Math.round(c.getBoundingClientRect().top), was = window.__chipAt; window.__chipAt = at;
    return !t.getAnimations({ subtree: true }).length && was === at; }, null, { timeout: 5000, polling: 100 }).catch(() => {});
  await page.click('.doc .projtab #pjChips [data-pjchip="Clients"]');
  await page.waitForFunction(() => !document.querySelector('.doc .projtab .pcard[data-row="gamma"]')
    && document.querySelector('.doc .projtab .pcard[data-row="beta"]'), null, { timeout: 5000,
    tell: () => ({ chip: pjChip, chips: [...document.querySelectorAll(".doc .projtab #pjChips [data-pjchip]")].map(c => c.dataset.pjchip + (c.classList.contains("on") ? "*" : "")),
                   beta: (state?.repos?.beta || (state?.projects || []).find(p => p.name === "beta") || {}).group || "",
                   held: projHeld.size, ghosts: document.querySelectorAll(".fghost").length, polling: !!refreshBusy,
                   toasts: [...document.querySelectorAll(".toast")].map(t => t.textContent.trim().slice(0, 70)) }) });
  await page.click('.doc .projtab #pjChips [data-pjchip=""]');
  await page.waitForSelector('.doc .projtab .pcard[data-row="gamma"]', { timeout: 5000 });
  ok(chips[0]?.startsWith('All') && chips.some(c => c.startsWith('No group')) && chips.includes('Clients 1'),
     `the groups are chips over the grid, each counted, and one narrows it to its group (${chips.join(' | ')})`);
  // A mark set on a space is held over every read of the spaces until its
  // save is answered. A read that draws the panes before the cards (another
  // browser's strip taken on, a dead terminal's tab closed) drew them from
  // what the server still had: the group gone for that one draw, and a chip
  // pressed on it back on All for good.
  {
    // A write as another browser of this account's would make it, past the
    // page's own code.
    const write = (path, body) => page.evaluate(([p, b]) => fetch(p, { method: 'POST',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b) }).then(r => r.status), [path, body]);
    let letGo;
    const out = new Promise(r => { letGo = r; });
    await page.route('**/api/project-group', async r => { await out; await r.continue().catch(() => {}); });
    await group('gamma', 'Held');
    await page.waitForSelector('.doc .projtab .pjgroup[data-group="Held"] .pcard[data-row="gamma"]', { timeout: 15000 });
    await page.click('.doc .projtab #pjChips [data-pjchip="Held"]');
    await page.waitForFunction(() => pjChip === 'Held' && !savePending && !pushing, null, { timeout: 10000 });
    // Another browser's strip, its tabs the other way round, while the save
    // is still out: the read that brings it draws the panes as it is taken.
    const mine = await page.evaluate(() => layoutNow());
    await write('/api/layout', { ...mine, tabs: [...mine.tabs].reverse() });
    const kept = await page.evaluate(async was => { await refresh();
      return { chip: pjChip, taken: JSON.stringify(tabs.map(t => t.id)) !== was, held: projHeld.size,
               card: !!document.querySelector('.doc .projtab .pjgroup[data-group="Held"] .pcard[data-row="gamma"]') }; },
      JSON.stringify(mine.tabs.map(t => t.id)));
    ok(kept.taken && kept.held === 1 && kept.chip === 'Held' && kept.card,
       `a group whose save is still out stands through a read that takes on another browser's strip, and so does the chip pressed on it (${JSON.stringify(kept)})`);
    letGo();
    await page.waitForFunction(() => !projHeld.size, null, { timeout: 15000 });
    await page.unroute('**/api/project-group');
    // As it was: the strip, the chip on All, gamma in no group.
    await write('/api/layout', mine);
    await page.evaluate(() => refresh());
    await page.click('.doc .projtab #pjChips [data-pjchip=""]');
    await write('/api/project-group', { name: 'gamma', group: '' });
    await page.evaluate(() => refresh());
    await page.waitForFunction(() => !document.querySelector('.doc .projtab .pjgroup[data-group="Held"]'), null, { timeout: 15000 });
  }
  await pjMenu('gamma');
  // The card keeps its size as the box opens on it, the box in the
  // repositories' place.
  const cardH = () => page.$eval('.doc .projtab .pcard[data-row="gamma"]', c => Math.round(c.getBoundingClientRect().height));
  const shut = await cardH();
  await page.click('.doc .projtab .pcard[data-row="gamma"] [data-pgroup]');
  await page.waitForSelector('.doc .projtab .askline input', { timeout: 5000 });
  // The box in the repositories' place, its fade in over.
  await page.waitForFunction(() => { const c = document.querySelector('.doc .projtab .pcard[data-row="gamma"]'), box = c?.querySelector('.askline');
    return !!box && !box.getAnimations().length && !c.querySelector('.pcback .pcrepos')?.checkVisibility(); }, null, { timeout: 10000 }).catch(() => {});
  const opened = await cardH();
  const listGone = await page.$eval('.doc .projtab .pcard[data-row="gamma"] .pcback .pcrepos', l => !l.checkVisibility());
  ok(Math.abs(opened - shut) <= 1 && listGone,
     `a card is the same size with its Group box open, the box in its repositories' place (${shut} then ${opened}, list hidden ${listGone})`);
  // The field is also a pulldown of every group made:
  // its chevron opens them all, Escape shuts the list before the box.
  await page.click('.doc .projtab .askline .combobtn');
  const offered = await page.$$eval('.doc .projtab .askline .combolist [data-combo]', bs => bs.map(b => b.textContent));
  // A press held on an option to scroll the list takes nothing; the
  // click, a press and release on it, does.
  {
    const opt = await page.$('.doc .projtab .askline .combolist [data-combo]');
    const bx = opt && await opt.boundingBox();
    const val = () => page.$eval('.doc .projtab .askline input', i => i.value);
    const before = await val();
    let held = null, took = null;
    if (bx){
      await page.mouse.move(bx.x + 10, bx.y + bx.height / 2); await page.mouse.down();
      await page.mouse.move(bx.x + 10, bx.y + bx.height / 2 + 30, { steps: 4 });
      held = { value: await val(), open: await page.$eval('.doc .projtab .askline .combolist', l => !l.hidden) };
      await page.mouse.move(bx.x + bx.width + 200, bx.y - 200); await page.mouse.up();
      if (!await page.$eval('.doc .projtab .askline .combolist', l => !l.hidden)) await page.click('.doc .projtab .askline .combobtn');
      await page.click('.doc .projtab .askline .combolist [data-combo]');
      took = await val();
    }
    ok(bx && held.value === before && held.open && took === offered[0],
       `an option held down to scroll the list is not taken, and a click on it is (${JSON.stringify({ before, held, took, first: offered[0] })})`);
    await page.click('.doc .projtab .askline .combobtn');
  }
  await page.keyboard.press('Escape');
  ok(await page.$('.doc .projtab .askline') && await page.$eval('.doc .projtab .askline .combolist', l => l.hidden),
     "the Group field's chevron opens every group made, and Escape shuts the list before the box");
  // The field and its Cancel and Save on one line inside the card, at a
  // desk and on a phone: Save had dropped under Cancel.
  for (const w of [1280, 960, 393]){
    await page.setViewportSize({ width: w, height: 800 });
    const line = await page.$eval('.doc .projtab .askline .askrow', r => {
      const card = r.closest('.pcard').getBoundingClientRect();
      const boxes = [...r.children].filter(e => e.offsetParent).map(e => e.getBoundingClientRect());
      const row = r.getBoundingClientRect(), field = r.firstElementChild.getBoundingClientRect();
      const btns = boxes.slice(1).reduce((n, x) => n + x.width, 0);
      return { tops: new Set(boxes.map(b => Math.round(b.top))).size, inside: boxes.every(b => b.right <= card.right + 1),
               fills: field.width >= row.width - btns - 8 * (boxes.length - 1) - 2 };
    });
    ok(line.tops === 1 && line.inside && line.fills,
       `a card's Group ask is one line at ${w}: its field, taking all the room its Cancel and Save leave, inside the card (${JSON.stringify(line)})`);
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  // Group again closes its box as Cancel does, the group as it was.
  await page.click('.doc .projtab .pcard[data-row="gamma"] [data-pgroup]');
  await page.waitForFunction(() => !document.querySelector('.doc .projtab .askline'), null, { timeout: 5000 }).catch(() => {});
  ok(!await page.$('.doc .projtab .askline') && await page.evaluate(() => state.repos?.[reposOf('gamma') || 'gamma']?.group || '') === '',
     'a second press of a card\'s Group closes its box without saving');
  await page.click('.doc .projtab .pcard[data-row="gamma"] [data-pgroup]');
  await page.waitForSelector('.doc .projtab .askline input', { timeout: 5000 });
  await page.click('.doc .projtab .askline [data-askno]');
  // A box opening or closing on a card fades in what it brings
  // (they cut in): the box as it opens, the repositories
  // as it shuts, never the whole face, whose fade let the card's ground
  // flash through in Firefox. A move is a slide.
  await page.evaluate(() => { window.__fades = []; const was = fadeThrough, wasIn = fadeIn;
    const said = es => [...(es instanceof Element ? [es] : es || [])].map(e => (e.closest('.pcard')?.dataset.row || '?') + ':' + [...e.classList].join('.')).join(',');
    fadeThrough = (pick, swap) => { window.__fades.push('through ' + said(typeof pick === 'function' ? pick() : document.querySelectorAll(pick))); return was(pick, swap); };
    fadeIn = els => { const w = said(els); if (w) window.__fades.push(w); return wasIn(els); };
    window.__unfade = () => { fadeThrough = was; fadeIn = wasIn; }; });
  await page.click('.doc .projtab .pcard[data-row="gamma"] [data-pgroup]');
  await page.waitForSelector('.doc .projtab .askline input', { timeout: 5000 });
  await page.click('.doc .projtab .askline [data-askno]');
  // The box's fade and the repositories' said, then time for one more that
  // must not come.
  await page.waitForFunction(() => window.__fades.length >= 2, null, { timeout: 10000 }).catch(() => {});
  await quiet(300);
  const boxFades = await page.evaluate(() => window.__fades.splice(0));
  await page.click('.doc .projtab .pcard[data-row="gamma"] .pcback [data-pedit]');
  await turned('.doc .projtab .pcard[data-row="gamma"]', false);
  await page.click('.doc .projtab .pcard[data-row="gamma"] .pcfront [data-pmark]');
  await page.waitForFunction(() => (state.repos?.[reposOf('gamma') || 'gamma'] || {}).pinned, null, { timeout: 10000 }).catch(() => {});
  // Time for a fade of the face that must not come, the pin's own redraw and the read after it.
  await quiet(800);
  const markFades = await page.evaluate(() => { const f = window.__fades.splice(0); window.__unfade(); return f; });
  // A star marks the card where it is, so nothing of it fades.
  ok(boxFades.length === 2 && /^gamma:.*\baskline\b/.test(boxFades[0]) && /^gamma:pcrepos/.test(boxFades[1])
     && !boxFades.some(f => /through|pcface/.test(f)) && !markFades.some(f => /through|pcface/.test(f)),
     `a box on a card's back fades in alone and the repositories fade back as it shuts, the face never faded, and a star, which marks the card where it is, fades nothing (${JSON.stringify({ boxFades, markFades })})`);
  await page.evaluate(() => setProjectPinned(reposOf('gamma') || 'gamma', false));
  await pjMenu('gamma');
  // The pencil beside the group's name renames it in a box under the
  // heading, for every project in it.
  await page.click('.doc .projtab .pjgroup[data-group="Clients"] [data-pjgrename]');
  await page.waitForSelector('.doc .projtab .pjgroup .askline input', { timeout: 5000 });
  await page.fill('.doc .projtab .pjgroup .askline input', 'Customers');
  await page.press('.doc .projtab .pjgroup .askline input', 'Enter');
  await page.waitForSelector('.doc .projtab .pjgroup[data-group="Customers"] .pcard[data-row="beta"]', { timeout: 15000 });
  ok(!(await page.$('.doc .projtab .pjgroup[data-group="Clients"]')),
     'the pencil beside a group\'s name renames the group, its spaces with it');
  // Delete group, last on the pencil's box, takes the group away and its
  // projects back to no group.
  await page.click('.doc .projtab .pjgroup[data-group="Customers"] [data-pjgrename]');
  await page.waitForSelector('.doc .projtab .pjgroup .askline [data-askalso]', { timeout: 5000 });
  const last = await page.$eval('.doc .projtab .pjgroup .askline .askrow', r => r.lastElementChild.matches('[data-askalso].danger'));
  await page.click('.doc .projtab .pjgroup .askline [data-askalso]');
  await page.waitForFunction(() => !document.querySelector('.doc .projtab .pjgroup') &&
    !!document.querySelector('.doc .projtab #pjGrid > .pgrid .pcard[data-row="beta"]'), null, { timeout: 15000 });
  ok(last, "the pencil's box ends with Delete group, which takes the group away and its spaces back to no group");
  await group('beta', 'Clients');
  await page.waitForSelector('.doc .projtab .pjgroup[data-group="Clients"] .pcard[data-row="beta"]', { timeout: 15000 });
  await group('beta', '');
  await page.waitForFunction(() => !document.querySelector('.doc .projtab .pjgroup') &&
    !!document.querySelector('.doc .projtab #pjGrid > .pgrid .pcard[data-row="beta"]'), null, { timeout: 15000 });
  ok(g.head === 'Clients 1' && g.cards.join() === 'beta' && offered.includes('Clients'),
     `Group puts a space under its group's name on the page, the next ask offering the groups made, and an empty answer takes it back out (${JSON.stringify({ ...g, offered })})`);
});

// Unpinning takes a project off the sidebar and leaves it on the tab, whole.
await page.evaluate(() => setProjectPinned('alpha', false));
await page.waitForFunction(
  () => document.querySelector('.doc .projtab .pcard[data-row="alpha"] .pcfront [data-pmark]')?.getAttribute('aria-pressed') === 'false', { timeout: 15000 });
ok(await page.$$eval('.doc .projtab .pcard .name',
     ns => ns.some(n => n.textContent.trim() === 'alpha')),
   'an unpinned space leaves the sidebar and stays on the page');
ok(await page.$eval('.doc .projtab .pcard[data-row="alpha"]',
     r => !!r.querySelector('[data-c]') && !!r.querySelector('[data-open]')),
   '...still carrying every control, which is the whole promise of the pin');
// The page is by name, a favorite where its name puts it; the star by a
// space's name says which are this person's favorites, and the Favorites
// chip narrows the grid to them, All putting the rest back.
await section("The page is by name, and Favorites narrows it", async () => {
  const order = await page.evaluate(() => [...document.querySelectorAll('.doc .projtab #pjGrid > .pgrid .pcard')]
    .map(c => { const p = state.repos[c.dataset.pkey]; return { n: p.name, fav: !!p.pinned }; }));
  const sorted = order.every((o, i) => !i || order[i - 1].n.localeCompare(o.n) <= 0);
  ok(order.length > 1 && sorted && order.some(o => o.fav) && order.some(o => !o.fav),
     `the spaces are by name, favorite or not (${order.map(o => `${o.n}${o.fav ? '*' : ''}`).join(', ')})`);
  const star = await page.$eval('.doc .projtab .pcard[data-row="beta"] .pcfront [data-pmark]', b => ({ on: b.getAttribute('aria-pressed'),
    label: b.getAttribute('aria-label'), filled: getComputedStyle(b.querySelector('svg')).fill }));
  ok(star.on === 'true' && /^Remove beta from your favorites$/.test(star.label) && star.filled !== 'none',
     `a favorite's star by its name is pressed in and filled (${JSON.stringify(star)})`);
  const fav = await page.evaluate(() => PJ_FAV);
  await page.click(`.doc .projtab [data-pjchip="${fav}"]`);
  const shown = () => page.evaluate(() => { const cs = [...document.querySelectorAll('.doc .projtab #pjGrid .pcard')];
    return { n: cs.length, favs: cs.every(c => !!state.repos[c.dataset.pkey]?.pinned),
             want: projectList().filter(c => c.pinned).length }; });
  await page.waitForFunction(() => [...document.querySelectorAll('.doc .projtab #pjGrid .pcard')].every(c => !!state.repos[c.dataset.pkey]?.pinned),
    null, { timeout: 8000 }).catch(() => {});
  const narrowed = await shown();
  ok(narrowed.n > 0 && narrowed.favs && narrowed.n === narrowed.want,
     `the Favorites chip narrows the page to this person's favorites (${JSON.stringify(narrowed)})`);
  await page.click('.doc .projtab [data-pjchip=""]');
  await page.waitForFunction(n => document.querySelectorAll('.doc .projtab #pjGrid .pcard').length > n, narrowed.n, { timeout: 8000 }).catch(() => {});
  const back = await shown();
  ok(back.n > narrowed.n && !back.favs, `...and All puts the rest back (${JSON.stringify(back)})`);
});
// Cards or List beside the search, as the Containers page's are: List
// makes every space one line across the page, a press opens one,
// a press on another opens that one and folds the first, and Cards puts
// every card back whole.
await section("Cards and List on the Spaces page", async () => {
  const look = () => page.evaluate(() => { const cs = [...document.querySelectorAll('.doc .projtab #pjGrid .pcard[data-pkey]')];
    const top = c => Math.round(c.getBoundingClientRect().top), wide = document.querySelector('.doc .projtab #pjGrid .pgrid')?.clientWidth || 0;
    // What is wrong with the first line that is not one, in words: its
    // width against the grid's, where it starts against the one above, and
    // how far each thing on it sits from its middle.
    const off = (c, e) => Math.round(Math.abs(e.getBoundingClientRect().top + e.offsetHeight / 2 - c.getBoundingClientRect().top - c.offsetHeight / 2));
    const bad = cs.filter(c => c.checkVisibility()).map((c, i, vs) => !c.classList.contains('compact') ? '' : c.offsetWidth < (c.closest('.pgrid')?.clientWidth || wide) - 2 ? `${c.dataset.pkey} is ${c.offsetWidth} of its grid's ${c.closest('.pgrid')?.clientWidth}`
      : i && top(c) <= top(vs[i - 1]) ? `${c.dataset.pkey} starts at ${top(c)}, the one above at ${top(vs[i - 1])}`
      : innerWidth >= 700 ? [...c.querySelectorAll('.pcname > *, .pcmeta')].filter(e => e.checkVisibility() && off(c, e) >= 8).map(e => `${c.dataset.pkey} ${e.className} ${off(c, e)}px off its middle`)[0] || '' : '').find(Boolean) || '';
    return { n: cs.length, lines: !bad, bad, folded: cs.filter(c => c.classList.contains('compact') && !c.querySelector('.pcacts')?.checkVisibility()).length,
             open: cs.filter(c => !c.classList.contains('compact')).map(c => c.dataset.pkey) }; });
  const seg = await page.$$eval('.doc .projtab [data-pjview]', bs => bs.map(b => b.getAttribute('aria-label')));
  // Every card on its face first: one turned over to its controls stays
  // open in the compact view, as it should, and is not what is measured.
  await page.evaluate(() => { pjEditing.clear(); drawProjects(state.projects); });
  // What moves as it changes, recorded as the page asks for it: each
  // card's height tween, and the switch's fade through (the operator, 18
  // Nov: animated, as the Containers page's are).
  await page.evaluate(() => {
    window.__pjMoves = []; window.__pjFades = 0;
    const animate = Element.prototype.animate;
    Element.prototype.__pjWas = animate;
    Element.prototype.animate = function(k, o){
      if (this.dataset?.pkey && Array.isArray(k) && k[0] && 'height' in k[0]) window.__pjMoves.push(`${this.dataset.pkey}:${k[0].height}>${k[k.length - 1].height}`);
      return animate.call(this, k, o);
    };
    const fade = morphThrough;
    window.__pjFadeWas = fade;
    morphThrough = (pick, swap, key) => { if (/projtab/.test(String(pick))) window.__pjFades++; return fade(pick, swap, key); };
  });
  await page.click('.doc .projtab [data-pjview="list"]');
  await page.waitForFunction(() => [...document.querySelectorAll('.doc .projtab #pjGrid .pcard[data-pkey]')].every(c => c.classList.contains('compact')),
    null, { timeout: 8000 }).catch(() => {});
  // ...measured at rest, once the switch's tween and fade are over.
  await page.waitForFunction(() => !document.getAnimations().some(a => a.playState === 'running' && a.effect?.target?.closest?.('#pjGrid')), null, { timeout: 8000 }).catch(() => {});
  const folded = await look();
  const [k1, k2] = await page.$$eval('.doc .projtab #pjGrid .pcard[data-pkey]', cs => cs.slice(0, 2).map(c => c.dataset.pkey));
  const openIs = k => page.waitForFunction(k => [...document.querySelectorAll('.doc .projtab #pjGrid .pcard[data-pkey]')]
    .filter(c => !c.classList.contains('compact')).map(c => c.dataset.pkey).join() === k, k, { timeout: 8000 }).catch(() => {});
  await page.click(`.doc .projtab .pcard[data-pkey="${k1}"] [data-pjopen]`);
  await openIs(k1);
  const one = await look();
  // A press on the folded card's face, not its name.
  await page.click(`.doc .projtab .pcard[data-pkey="${k2}"]`, { position: { x: 4, y: 4 } });
  await openIs(k2);
  const two = await look();
  await page.click('.doc .projtab [data-pjview="cards"]');
  await openIs(await page.$$eval('.doc .projtab #pjGrid .pcard[data-pkey]', cs => cs.map(c => c.dataset.pkey).join()));
  const full = await look();
  const moved = await page.evaluate(() => {
    const out = { moves: window.__pjMoves, fades: window.__pjFades };
    Element.prototype.animate = Element.prototype.__pjWas; delete Element.prototype.__pjWas;
    morphThrough = window.__pjFadeWas;
    return out;
  });
  const grew = (k, up) => moved.moves.some(m => { const [key, h] = m.split(':'); const [a, b] = h.split('>').map(parseFloat);
    return key === k && (up ? b > a : b < a); });
  // The switch tweens every card from its size to its new one as its
  // drawing fades through (the boxes popped to their
  // size half way through the fade): List shrinks each card, Cards grows
  // each back.
  const all = await page.$$eval('.doc.on .projtab #pjGrid .pcard[data-pkey]', cs => cs.map(c => c.dataset.pkey));
  const shrankAll = all.every(k => grew(k, false)), grewAll = all.every(k => grew(k, true));
  ok(moved.fades === 2 && grew(k1, true) && grew(k2, true) && grew(k1, false) && shrankAll && grewAll,
     `...each animated as the Containers page's are: the switch tweens every card to its new size as its drawing fades through, a card opened grows from its name and the one it folds shrinks (${JSON.stringify({ ...moved, shrankAll, grewAll })})`);
  ok(seg.join() === 'Cards,List' && folded.n > 1 && folded.folded === folded.n && folded.lines,
     `List beside Cards makes every space one line across the page, its marks on that line (${JSON.stringify({ seg, folded })})`);
  ok(one.open.join() === k1 && two.open.join() === k2 && full.open.length === full.n,
     `...a press opens one, a press on another opens it and folds the first, and Full puts every card back (${JSON.stringify({ one, two, full })})`);
});
// The tab is a document, not a card adrift in one. It used to draw itself
// inside .card, rounded, bordered and floating on a darker gutter, while the
// notebook in the pane beside it filled the pane. One language.
ok(await page.$eval('.doc .projtab', e => !e.classList.contains('card'))
   && await page.$eval('.doc:has(.projtab)', e => e.classList.contains('flush')),
   'the Spaces page fills its pane the way the notebook does');
await page.evaluate(() => setProjectPinned('alpha', true));
await page.waitForFunction(
  () => document.querySelector('.doc .projtab .pcard[data-row="alpha"] .pcfront [data-pmark]')?.getAttribute('aria-pressed') === 'true', { timeout: 15000 });
ok(true, 'pinning it back reads Unpin again');

// ---- polls do not stack (bug #44) --------------------------------------
// /api/status runs git for every project, and refreshSoon fires three
// refreshes inside four seconds on top of the fifteen-second loop. Stacked,
// each one makes the next slower, which is the shape the stuck-on-"loading…"
// report had. Held open with a route so the overlap is deterministic.
await section("polls do not stack", async () => {
  // No read out to begin with: the pin pressed just before this asks for
  // one it does not wait for, and five asks joining that one, as they
  // rightly do, leave none to remember.
  await page.waitForFunction(() => !refreshBusy, null, { timeout: 15000 });
  let release, held = 0;
  await page.route('**/api/status*', async route => {
    held++;
    if (held === 1) await new Promise(r => { release = r; });
    await route.continue().catch(() => {});
  });
  const before = held;
  // No read out that the route did not see. One the poll had out before the
  // route was set is joined by the five asks, rightly, and the one it then
  // asks for is the remembered one: held, released, and nothing after it
  // but the fifteen-second poll, so the wait below for one more ran out at
  // 15s on a loaded box. Waited out here, so the read the five
  // join is always one the route holds: the poll's own, if it went first.
  for (const t1 = Date.now(); held === before && await page.evaluate(() => refreshBusy) && Date.now() - t1 < 20000;)
    await new Promise(r => setTimeout(r, 50));
  // Five asks while the first is still out. They must coalesce into one more.
  // The first is waited for rather than given a fixed 400ms: it goes only
  // when the route lets it, which on a loaded box is later than that.
  await page.evaluate(() => { refresh(); refresh(); refresh(); refresh(); refresh(); });
  for (const t1 = Date.now(); held < before + 1 && Date.now() - t1 < 20000;)
    await new Promise(r => setTimeout(r, 50));
  await quiet(400);
  ok(held === before + 1,
     `polls asked while one is out do not stack (${held - before} request in flight)`);
  release();
  // Wait for the deferred poll, do not guess at it: /api/status runs git for
  // every project, so on a loaded box the released request alone can outlast
  // any fixed sleep. A 900ms one failed a full run and passed in isolation.
  const t0 = Date.now();
  while (held < before + 2 && Date.now() - t0 < 15000)
    await new Promise(r => setTimeout(r, 50));
  ok(held >= before + 2,
     `...and the asking is remembered, not dropped: one more goes when it lands (${
        held - before} in ${Date.now() - t0}ms)`);
  await page.unroute('**/api/status*');
});
// ...and the revisions poll the same: the timer, a tab coming back and
// a menu let go each start one, and stacked an older reply landing second
// set the page's revisions back and fired every watch again.
await section("and the revisions poll the same", async () => {
  let release, held = 0;
  await page.route('**/api/revs*', async route => {
    held++;
    if (held === 1) await new Promise(r => { release = r; });
    await route.continue().catch(() => {});
  });
  // Started, not awaited: the request it sends is the one held open.
  // Waited on as the held request, not on revsBusy: a poll the page sent
  // before the route went in sets that too, and the test's own then goes
  // later as the remembered one, inside the window below.
  await page.evaluate(() => { pollRevs(); });
  for (const t0 = Date.now(); held < 1 && Date.now() - t0 < 10000;) await new Promise(r => setTimeout(r, 50));
  const before = held;
  await page.evaluate(() => { pollRevs(); pollRevs(); pollRevs(); pollRevs(); });
  await quiet(2000);      // past the 1.5 s timer too
  ok(held === before,
     `revision polls asked while one is out do not stack (${held - before + 1} in flight)`);
  release();
  const t0 = Date.now();
  while (held < before + 1 && Date.now() - t0 < 15000) await new Promise(r => setTimeout(r, 50));
  ok(held >= before + 1, `...and one more goes when it lands (${held - before} after ${Date.now() - t0}ms)`);
  await page.unroute('**/api/revs*');
});


ok(page.errors.length === 0, `zero console errors${page.errors.length ? ': ' + page.errors.join(' | ') : ''}`);

// Unpinning from the sidebar has to move the Projects TAB too: they render
// the same rows from the same state, and a tab that drew once showed a lit
// thumbtack for a project that was no longer pinned, and then clicking it sent
// the state it was already in, which is what "pinning only works sometimes"
// was. No poll is waited for: the answer to the pin request is the new set.
await page.evaluate(() => openProjectsTab());
await page.waitForSelector('.doc .projtab .pcard', { timeout: 15000 });
// The card's menu says Unpin while it is pinned, Pin once it is not.
const tackLit = () => page.$eval('.doc .projtab .pcard[data-row="beta"] .pcfront [data-pmark]', b => b.getAttribute('aria-pressed') === 'true');
ok(await tackLit(), 'the Spaces page shows beta pinned');
await page.evaluate(() => setProjectPinned('beta', false));
await page.waitForFunction(() =>
  document.querySelector('.doc .projtab .pcard[data-row="beta"] .pcfront [data-pmark]')?.getAttribute('aria-pressed') === 'false',
  { timeout: 5000 });
ok(true, '...and unpinning it there turns the page\'s menu item to Pin too');
ok(await page.evaluate(() => !(state.projects.find(p => p.name === 'beta') || {}).pinned),
   '...with the space unpinned in the same breath');
await page.evaluate(() => setProjectPinned('beta', true));
await page.waitForFunction(() =>
  document.querySelector('.doc .projtab .pcard[data-row="beta"] .pcfront [data-pmark]')?.getAttribute('aria-pressed') === 'true',
  { timeout: 5000 });
ok(true, '...and pinning it back lights it again, first click');
// A project whose name has a dot in it: the row's own selector has to survive
// one, or the change lands without its animation and nothing says why.
await page.evaluate(() => setProjectPinned('ep.silon', false));
await page.waitForFunction(() =>
  document.querySelector('.doc .projtab .pcard[data-row="ep.silon"] .pcfront [data-pmark]')?.getAttribute('aria-pressed') === 'false', { timeout: 8000 });
ok(true, 'a dotted space name unpins too, animation and all');
// ...and back, which is the direction that used to be a plain redraw: pinning
// is watched from the Projects tab, which on a desktop sits in the column
// beside the sidebar, so the row has to unroll rather than shove the projects
// under it down between two frames. The tween is caught while it runs, since
// the row exists before it and waiting for the row alone would prove nothing.
// Watched at the call rather than caught mid-flight: the tween is 170ms,
// and a poll that evaluates in the page over CDP can take longer than that
// on a loaded box; this passed on the controller and failed three times
// out of four on a node with the row rendered, motion allowed and no
// stub in the way. What is asserted is the same: the row was tweened rather
// than snapped in.
await page.evaluate(() => setProjectPinned('ep.silon', true));
await page.waitForFunction(() =>
  document.querySelector('.doc .projtab .pcard[data-row="ep.silon"] .pcfront [data-pmark]')?.getAttribute('aria-pressed') === 'true', { timeout: 8000 });

// The docker manager is the Containers page. What it LISTS is asserted in
// devapp.mjs, where a project actually has a compose file and an instance.
// Here there are none, so the only honest assertion is that the tab opens and
// shows the daemon's own containers.
await page.click('#rail [data-rail="containers"]');
await page.waitForSelector('.dmtab', { timeout: 15000 });
// Waited for, not read off the first draw: on an agent node the listing is
// a probe job, so the rows can land a draw after the tab does.
await page.waitForFunction(() => [...document.querySelectorAll('.dmtab .row')]
  .some(r => /someone-elses/.test(r.textContent) && r.classList.contains('off')),
  null, { timeout: 15000 }).catch(() => {});
ok(await page.$$eval('.dmtab .row', rs =>
     rs.some(r => /someone-elses/.test(r.textContent) && r.classList.contains('off'))),
   'the manager shows a container this dashboard did not start, marked not ours');
// Every group on the rail carries an icon, and the Containers item wears the
// Docker tab's own: a page and its tool are one thing in two places.
ok(await page.evaluate(() => [...document.querySelectorAll('#rail [data-rail]')].every(b => b.querySelector('svg'))
     && (() => { const d = document.createElement('div'); d.innerHTML = TOOL_ICONS.docker;
                 return document.querySelector('#rail [data-rail="containers"] svg')?.outerHTML === d.firstElementChild.outerHTML; })()),
   'every group on the rail carries an icon, Containers the Containers page\'s');
await page.evaluate(() => openProjectsTab());
await page.waitForSelector('.doc .projtab .pcard', { timeout: 15000 });

const api = (path, body) => page.evaluate(async ([p, b]) => {
  const r = await fetch(p, { method: 'POST',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b) });
  return { status: r.status, body: await r.json().catch(() => ({})) };
}, [path, body]);

// Renaming is a dialog now, not a prompt. One dialog, two doors: the gear is
// the project's own settings and the chain is GitHub's half of them, so where
// a credential is changed does not depend on whether a remote exists yet.
await page.evaluate(n => renameProject(n), 'alpha');   // the settings form (the row's gear went)
await page.waitForSelector('#rnmodal:not([hidden])');
ok(await page.$eval('#rnName', el => el.value) === 'alpha',
   'the rename dialog opens on the current name');
ok(/Folder: \/workspace\/alpha · space #\d+/.test(await page.$eval('#rnHint', e => e.textContent)),
   'the settings say the folder the space lives in, and its id, under the name');
await section("Sections, every one open by default at every width, with a jump bar", async () => {
  // Sections, every one open by default at every width, with a jump bar
  // over them (too much was hidden in folds). One shut
  // stays shut for the page's life. Read with $eval, which the harness's
  // own fold-opening leaves be.
  const folds = (p = page) => p.$$eval('details.rngroup', ds => ds.map(d => ({
    k: d.dataset.sect, open: d.open, shown: getComputedStyle(d).display !== 'none' })));
  const shut = fs => fs.filter(f => f.shown && !f.open).map(f => f.k).join();
  const gear = await folds();
  ok(!shut(gear) && gear.filter(f => f.shown).length > 3,
     `the settings are sections, every one open (${shut(gear) || 'none shut'})`);
  const jumps = await page.$$eval('#rnmodal .sectjump a', as => as.map(a => a.textContent));
  ok(jumps.includes('General') && jumps.includes('Agents may'),
     `...with a jump bar naming them (${jumps.join(', ')})`);
  await page.$eval('details[data-sect="rn:agents"] > summary', s => s.click());
  await page.waitForFunction(() => !document.querySelector('details[data-sect="rn:agents"]').open, null, { timeout: 5000 }).catch(() => {});
  await quiet(300);   // alone: time for another section to have shut with it
  ok(shut(await folds()) === 'rn:agents', `...a heading pressed shuts its own section alone (${shut(await folds())})`);
  await page.evaluate(() => { closeRename(); renameProject('alpha'); });
  ok(shut(await folds()) === 'rn:agents', `...and the gear opens again with the one this person shut, shut (${shut(await folds())})`);
  await page.$eval('#rnmodal .sectjump a:last-child', a => a.click()).catch(() => {});
  await page.$$eval('#rnmodal .sectjump a', as => as.find(a => a.textContent === 'Agents may')?.click());
  await page.waitForFunction(() => document.querySelector('details[data-sect="rn:agents"]').open, null, { timeout: 5000 }).catch(() => {});
  ok(!shut(await folds()), '...and its name in the jump bar opens it again');
  // A phone: every section open there too.
  const phone = await newPage(browser, { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await phone.goto(URL);
  await ready(phone);
  await phone.evaluate(() => renameProject('alpha'));
  await phone.waitForSelector('#rnmodal:not([hidden])');
  ok(!shut(await folds(phone)), `on a phone every section is open too (${shut(await folds(phone)) || 'none shut'})`);
  // A chip on the bar opens its section as its heading does, the rest
  // sliding shut on a phone (a jump left the last one
  // open).
  const openNow = async () => (await folds(phone)).filter(f => f.shown && f.open).map(f => f.k).join();
  await phone.$$eval('#rnmodal .sectjump a', as => as.find(a => a.textContent === 'Agents may')?.click());
  await phone.waitForFunction(() => [...document.querySelectorAll('#rnmodal details.rngroup')]
    .filter(d => getComputedStyle(d).display !== 'none' && d.open).map(d => d.dataset.sect).join() === 'rn:agents', null, { timeout: 5000 }).catch(() => {});
  ok(await openNow() === 'rn:agents', `...and a chip on its bar opens that one alone (${await openNow()})`);
  // A space's own settings are its own page, with no General: its name is
  // the card's back's, and its id is in the page's head, the space's and
  // not its first repository's folder's. On a phone the page opens on its
  // list of sections, which names those whose reads land late too (People,
  // Nodes).
  await phone.evaluate(() => { closeRename(); openSpaceSettings('alpha'); });
  await phone.waitForSelector('.doc.on .spsettings > .box');
  const listed = () => phone.$$eval('.doc.on .spsettings .snav [data-spick]', bs => bs.map(b => b.dataset.spick));
  await phone.waitForFunction(() => { const k = [...document.querySelectorAll('.doc.on .spsettings .snav [data-spick]')].map(b => b.dataset.spick);
    return k.includes('people') && k.includes('runs'); }, null, { timeout: 10000 }).catch(() => {});
  const door = await phone.evaluate(() => ({ head: document.querySelector('.doc.on .sphead')?.textContent.replace(/\s+/g, ' ').trim() || '',
    back: document.querySelector('.backhead [data-shellback]')?.textContent.trim() || '', at: location.hash,
    want: String(state.repos?.[reposOf('alpha')]?.pid || '') }));
  const keys = await listed();
  ok(!keys.includes('project') && keys.includes('people') && keys.includes('runs') && keys.includes('agents')
     && door.head.includes(`Space P${door.want.replace(/^P?/, '')}`) && !!door.back && /^#\/spaces\/space\//.test(door.at),
     `a space's own settings are its page under Spaces, Back to where it was opened from, its id in its head, its list with no General and every section that shows (${JSON.stringify({ ...door, keys })})`);
  await phone.close();
});
ok(await page.evaluate(() => document.activeElement?.tagName) !== 'INPUT',
   '...with the keyboard down, like every other dialog here');
ok(await page.$eval('#rnTokenField', el => !el.hidden && el.closest('details')?.dataset.sect === 'rn:repo'),
   '...and its credential is in its Repository section, where the chain opens too (the operator, 23 Nov)');
// Its people (membership.py): the owner, who may hand it on and make it
// invite only, staged until Save, and an Invite that acts on the press;
// the space's, so on its own page.
await spaceSettings(page, 'alpha');
await page.waitForSelector('#rnPeopleField:not([hidden]) #rnOwner', { timeout: 10000 });
// What Invite only allows is the ? help on Space owner, the field it sits
// under, and who may add people the one on People, not prose drawn
// on every visit; the section is its form of two settings and a facts line.
ok(await page.$eval('#rnOwner', s => s.value) === 'test'
   && await page.$('#rnInviteOnly:not([disabled])') !== null
   && /Any administrator can add people/.test(await page.$eval('#rnPeopleLabel .help', e => e.dataset.help))
   && /Invite only means people join by accepting an invitation/.test(await page.$eval('label[for=rnOwner] .help', e => e.dataset.help))
   && /On it:/.test(await page.$eval('#rnPeople', e => e.textContent)),
   'the gear shows the space\'s owner, to hand on, and Invite only, off, what that allows behind the ? on People');
await page.click('#rnInviteOnly');
ok(await page.$eval('#rnInviteOnly', c => c.checked)
   && (await api('/api/members', { action: 'view', project: 'alpha' })).body.invite_only === false,
   '...ticking Invite only stages it and changes nothing until Save');
// People is a section of its own: its change wakes its own
// Save, not The project's.
await page.waitForFunction(() => !document.querySelector('.rnbar[data-rnbar="people"] [data-rnsave]')?.disabled, null, { timeout: 5000 });
ok(await page.$eval('#rnPeopleField', f => f.closest('details')?.dataset.sect === 'rn:people')
   && await page.$eval('.rnbar[data-rnbar="project"] [data-rnsave]', b => b.disabled),
   '...in a People section of its own, whose Save it wakes and The project\'s not');
await page.click('#rnInviteOnly');
// ...and Agents may says what each part is for, its guards folded, and no
// push line of its own: Permissions' Pushing shows and sets that.
const gp = await page.evaluate(() => ({ push: !!document.getElementById('rnGitPolField'),
  guards: document.getElementById('rnAgentGuards')?.closest('details')?.open, label: document.getElementById('rnAgents')?.closest('.fgroup')?.querySelector('.fgrouphead')?.textContent }));
ok(!gp.push && gp.guards === false && /One always stays on/.test(gp.label || ''),
   `Agents may: no push line, the guards folded, and the one rule of the list said beside it (${JSON.stringify(gp)})`);
// Every agent has a tick, the table's first as any other, and the last one
// ticked is held with the reason on its row; Start opens one left on.
await section("a space's coding agents, one of which stays on", async () => {
  const boxes = () => page.$$eval('#rnAgents input', xs => xs.map(i => ({ id: i.value, on: i.checked, dead: i.disabled, says: i.closest('.lrow').querySelector('.lsub')?.textContent || '' })));
  const was = await boxes(), opened = await page.$eval('#rnAgentDefault', e => e.value);
  const all = await page.evaluate(() => agentsLive().map(a => a.id));
  ok(was.map(b => b.id).join() === all.join() && was.every(b => b.on && !b.dead),
     `the list holds every agent, each ticked and free (${was.map(b => b.id).join()})`);
  for (const b of was.slice(0, -1)) await page.click(`#rnAgents input[value="${b.id}"]`);
  const one = await boxes(), last = one.at(-1);
  ok(one.slice(0, -1).every(b => !b.on && !b.dead) && last.on && last.dead && /one agent stays on/.test(last.says)
     && await page.$eval('#rnAgentDefault', e => [...e.options].map(o => o.value).join()) === last.id,
     `...and with the rest unticked the last is held, saying one agent stays on, and is what Start opens (${JSON.stringify(last)})`);
  await page.click(`#rnAgents input[value="${was[1].id}"]`);
  const two = await boxes();
  ok(!two.at(-1).dead && !/stays on/.test(two.at(-1).says), '...and is free again once another is ticked');
  // As it was, so the dialog closes with nothing staged.
  for (const b of two.filter(x => !x.on)) await page.click(`#rnAgents input[value="${b.id}"]`);
  await page.selectOption('#rnAgentDefault', opened);
});
await page.evaluate(() => closeRename());

// Its Android signing keys are a view of the notebook's own, Signing,
// in Ship after VMs, and no longer a section of
// the settings: a section per key with a row per route, a picked keystore
// staged until its section's Save, its password asked for before anything
// is sent, and a key the server will not keep refused with nothing kept.
await section("Its Android signing keys", async () => {
  const V = '.pane .nb .nbview[data-view="signing"]';
  const lastBad = () => page.evaluate(() => [...document.querySelectorAll('#toast .tst.bad .tmsg')].pop()?.textContent || '');
  const keySave = async () => {
    await page.click(`${V} [data-ssave="signing:key:default"]`);
    await page.waitForFunction(v => !document.querySelector(`${v} [data-ssave="signing:key:default"][aria-busy]`), V, { timeout: 15000 });
    return lastBad();
  };
  await page.evaluate(() => openNotebook('alpha', 'signing'));
  await page.waitForSelector(`${V} .rnsign[data-route="sideload"]`, { timeout: 15000 });
  const where = await page.evaluate(v => ({ ship: [...document.querySelectorAll('.pane .nb .nbsub [data-in="ship"]')].map(b => b.dataset.v).join(),
    sect: !!document.querySelector('details.rngroup[data-sect="rn:signing"]'), hash: location.hash,
    head: (document.querySelector(`${v} #sgHint`)?.textContent || '').replace(/\s+/g, ' ').trim(),
    empty: document.querySelector(`${v} > .nbhead > .nbsaidslot`)?.textContent.replace(/\s+/g, ' ') || '' }), V);
  ok(where.ship === 'artifacts,docker,vms,kubernetes,signing' && !where.sect && /\/spaces\/alpha\/signing$/.test(where.hash)
     && where.head === '' && /no key yet/.test(where.empty),
     `the keys are the notebook's Signing view, last in Ship, at its own address, no tiles over its head, and the settings have no signing section (${JSON.stringify(where)})`);
  const signRows = await page.$$eval(`${V} .rnsign[data-key]`, rs => rs.map(r => r.firstElementChild.textContent.trim()));
  // On a phone the group's six views scroll under a finger, and the one
  // opened is brought into view: Signing, the last, opened by its address,
  // stood on with two letters of its tab showing at the strip's edge.
  await page.setViewportSize({ width: 393, height: 852 });
  await page.evaluate(() => openNotebook('alpha', 'artifacts'));
  await page.waitForTimeout(500);
  await page.evaluate(() => openNotebook('alpha', 'signing'));
  await page.waitForTimeout(900);
  const tab = await page.evaluate(() => { const b = document.querySelector('.pane .nb .nbsub [data-v="signing"]'), box = b?.parentElement;
    const r = b?.getBoundingClientRect(), o = box?.getBoundingClientRect();
    return b ? { on: b.classList.contains('on'), scrolls: box.scrollWidth > box.clientWidth + 1, inside: r.left >= o.left - 1 && r.right <= o.right + 1 } : null; });
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.waitForTimeout(500);
  ok(tab && tab.on && (!tab.scrolls || tab.inside), `at a phone's width the view opened has its tab whole in the strip (${JSON.stringify(tab)})`);
  // ...under the backup password's line, the project's owner's to set (the
  // fixture's owner owns alpha).
  const lockSays = () => page.$eval(`${V} details.sect:has(.rnsignlock) > summary`, e => e.textContent.replace(/\s+/g, ' ').trim());
  ok(/Backup password\s*none\s*$/.test(await lockSays()) && !/Backup password:/.test(await page.$eval(`${V} .rnsignlock`, e => e.textContent))
     && /No key can be added or made until it has one: set it first/.test(await page.$eval(`${V} .rnsignlock .notice.warn`, e => e.textContent))
     && await page.$(`${V} #sgLockOpen`) !== null && await page.$(`${V} [data-signopen]`) === null,
     'the signing keys open on whether their backups have a password, and with none no key can be added, the owner told to set it first');
  await page.click(`${V} #sgLockOpen`);
  await page.fill(`${V} #sgLockNew`, 'a-backup-password');
  await page.fill(`${V} #sgLockAgain`, 'a-backup-password');
  await page.click(`${V} #sgLockGo`);
  await page.waitForFunction(v => /Backup password\s*set\s*$/.test([...document.querySelectorAll(`${v} details.sect > summary`)].find(x => x.parentElement.querySelector('.rnsignlock'))?.textContent || ''), V, { timeout: 10000 });
  await page.waitForSelector(`${V} .rnsign[data-route="sideload"] [data-signopen]`, { timeout: 10000 });
  ok(true, '...and once the owner sets one, Upload one is offered');
  ok(signRows.length === 2 && /^Play upload key: none$/.test(signRows[0]) && /^Sideload signing key: none$/.test(signRows[1]),
     `the view shows the default key's two slots, none yet (${signRows.join(' / ')})`);
  ok(await page.$eval(`${V} [data-ssave="signing:key:default"]`, b => b.disabled),
     "...its section's Save dead while nothing is staged");
  await page.click(`${V} .rnsign[data-route="sideload"] [data-signopen]`);
  writeFileSync(`${DIR}/not-a-keystore.p12`, 'not a keystore');
  await page.setInputFiles(`${V} .rnsign[data-route="sideload"] [data-signfile]`, `${DIR}/not-a-keystore.p12`);
  await page.waitForFunction(v => !document.querySelector(`${v} [data-ssave="signing:key:default"]`)?.disabled, V, { timeout: 5000 });
  ok(/type the keystore's password/.test(await keySave()),
     '...a picked keystore with no password is stopped at its section\'s Save before anything is sent');
  await page.fill(`${V} .rnsign[data-route="sideload"] [data-signpass]`, 'p');
  const signErr = await keySave();
  ok(signErr && !/type the keystore's password/.test(signErr)
     && !(await api('/api/signing', { project: 'alpha', action: 'list' })).body.keys.default?.sideload
     && await page.$eval(`${V} [data-ssave="signing:key:default"]`, b => !b.disabled),
     `...and one the server will not keep is refused, its draft kept and nothing kept (${signErr.slice(0, 90)})`);
  await page.click(`${V} [data-srevert="signing:key:default"]`);
  // Import a backup: the band under the head,
  // a zip that is not Download backup's two files refused by name.
  await page.click(`${V} #sgImp`);
  execFileSync('python3', ['-I', '-c', 'import sys, zipfile\nwith zipfile.ZipFile(sys.argv[1], "w") as z:\n  z.writestr("alpha-default-sideload.p12", "x")\n  z.writestr("password.txt", "keystore and key password: p\\n")\n  z.writestr("extra.sh", "x")',
    `${DIR}/backup.zip`]);
  await page.setInputFiles(`${V} #sgImpFile`, `${DIR}/backup.zip`);
  await page.click(`${V} #sgImpGo`);
  await page.waitForFunction(() => /nothing else/.test([...document.querySelectorAll('#toast .tst.bad .tmsg')].pop()?.textContent || ''), null, { timeout: 10000 });
  ok(!(await api('/api/signing', { project: 'alpha', action: 'list' })).body.keys.default?.sideload
     && await page.$(`${V} #sgImpGo`) !== null,
     'Import a backup unrolls under the head, and a zip holding more than the keystore and password.txt is refused by name, the form left open');
  await page.click(`${V} #sgAddCancel`);
  await api('/api/signing', { action: 'backup-password', project: 'alpha', current: 'a-backup-password', new: '' });
  // A rotated key: the retired one says why it is kept and
  // offers no Remove; the one it went to says who still sees the old.
  const sd = `${DIR}/state/signing/alpha`;
  for (const [k, rec] of [['default', { retired_for: 'watch' }], ['watch', { rotated_from: 'default' }]]){
    mkdirSync(`${sd}/${k}`, { recursive: true });
    writeFileSync(`${sd}/${k}/sideload.ks`, 'k');
    writeFileSync(`${sd}/${k}/sideload.json`, JSON.stringify({ route: 'sideload', key: k, alias: k, backed_up: 1,
      sha256: 'AB:'.repeat(31) + 'AB', store_pass: 'x', ...rec }));
  }
  await page.evaluate(() => getNotebook('alpha').view('signing'));
  await page.waitForSelector(`${V} .rnsign[data-key="watch"][data-route="sideload"]`, { timeout: 10000 });
  const rows = await page.$$eval(`${V} .rnsign[data-route="sideload"]`, rs => rs.map(r => ({ key: r.dataset.key,
    text: r.textContent.replace(/\s+/g, ' '), remove: !!r.querySelector('[data-signremove]'), rotate: !!r.querySelector('[data-rotate]') })));
  const old = rows.find(r => r.key === 'default'), now = rows.find(r => r.key === 'watch');
  ok(old && /Retired: rotated to watch\. Kept, since the proof and every device before Android 9 still need it/.test(old.text) && !old.remove && !old.rotate
     && now && /Rotated from default: Android 9 and newer see this key, older devices still see default/.test(now.text) && !now.rotate
     && /^2 keys\b/.test(await page.$eval(`${V} #sgHint`, e => e.textContent.replace(/\s+/g, ' ').trim())),
     'a retired sideload key says why it is kept and offers no Remove, the key it went to says who still sees the old one, and a tile counts them');
  // Releases: a workflow that hands over its unsigned APK has it
  // signed here, and the view names the key each app's releases sign with,
  // a retired key's successor; the bell says what would stop it before the
  // release, and its row opens this view.
  const wsA = `${DIR}/ws/alpha`;
  mkdirSync(`${wsA}/.github/workflows`, { recursive: true });
  mkdirSync(`${wsA}/app`, { recursive: true });
  writeFileSync(`${wsA}/.github/workflows/r106-apk.yml`, 'name: apk\non: {release: {types: [published]}}\n'
    + 'jobs: {b: {runs-on: ubuntu-24.04, steps: [{uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9, '
    + 'with: {name: "bb-release-apk-${{ github.event.release.tag_name }}"}}]}}\n');
  writeFileSync(`${wsA}/app/build.gradle.kts`, 'android { defaultConfig { applicationId = "dev.example.alpha" } }\n');
  await page.evaluate(() => getNotebook('alpha').view('signing'));
  await page.waitForSelector(`${V} #sgRel [data-relkey]`, { timeout: 10000 });
  const relLine = await page.$eval(`${V} #sgRel [data-relkey]`, e => e.textContent.replace(/\s+/g, ' ').trim());
  const relApi = (await api('/api/signing', { project: 'alpha', action: 'list' })).body.release || {};
  ok(/^dev\.example\.alpha releases sign with watch AB:AB:AB/.test(relLine) && relApi.wanted
     && relApi.keys?.[0]?.key === 'watch' && /no node to sign on|is offline|has no jdk|has no Android SDK|no GitHub token|not on GitHub|^$/.test(relApi.why || ''),
     `the Signing view's Releases names the key an app's releases sign with, a retired key's successor (${relLine}; ${relApi.why || 'ready'})`);
  ok(await page.$(`${V} #sgRelGo`) !== null && /signed on the space's node.*never in CI/s.test(await page.$eval(`${V} #sgRel`, e => e.textContent)),
     '...says the APK is signed on the space\'s node and not in CI, and offers a look now');
  // What keeps the project's node from a key's work is said in its words,
  // naming the node and what it lacks, never the controller's keytool.
  const signList = (await api('/api/signing', { project: 'alpha', action: 'list' })).body;
  const nodeLine = await page.$eval(`${V} .sgnode`, e => e.textContent.trim()).catch(() => '');
  ok(!/keytool/i.test(await page.$eval(V, e => e.textContent)) && typeof signList.node_why === 'string'
     && (signList.node_why ? nodeLine === signList.node_why : nodeLine === ''),
     `the Signing view says what keeps the space's node from checking or making a key, in the node's words (${signList.node_why || 'ready'})`);
  // The bell's row before a release, drawn from the poll's own shape.
  await holdPoll(page);
  await page.evaluate(() => { state.attention = [...(state.attention || []), {kind: 'release-sign', id: 'alpha', project: 'alpha',
    why: 'alpha has no sideload signing key, which signs its releases', bad: false, key: 'rsign:alpha@x'}];
    toggleBell(true); drawBell(); });
  const bellRow = await page.$eval('#bellPanel', e => e.textContent.replace(/\s+/g, ' '));
  ok(/alpha's next release cannot be signed/.test(bellRow) && /has no sideload signing key/.test(bellRow)
     && await page.$('#bellPanel [data-bsign="alpha"]') !== null && await page.$('#bellPanel [data-bdismiss="rsign:alpha@x"]') !== null,
     'a release that could not be signed is said on the bell before it, with Dismiss and the way to the Signing view');
  await page.click('#bellPanel [data-bsign="alpha"]');
  await page.waitForFunction(() => /\/spaces\/alpha\/signing$/.test(location.hash), null, { timeout: 10000 });
  ok(true, '...whose Signing view link opens it');
  await freePoll(page);
  rmSync(`${wsA}/.github/workflows/r106-apk.yml`, { force: true });
  rmSync(`${wsA}/app/build.gradle.kts`, { force: true });
  rmSync(sd, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
  // Back to the Projects page, where the rest of this file presses.
  await page.evaluate(() => openProjectsTab());
  await page.waitForSelector('.doc .projtab .pcard[data-row="alpha"]', { timeout: 15000 });
});

// An invitation waiting on this account sits in the bell with its answer,
// above the page's own notes, like every other thing waiting on you.
// The poll held for it: one landing between the write and the read
// put the server's empty list back.
await holdPoll(page);
await page.evaluate(() => { state.invites = [{ id: 7, project: 'beta', by: 'ada', at: Math.floor(Date.now() / 1000) }];
  toggleBell(true); drawBell(); });
ok(await page.$eval('#bellPanel', e => /invited to beta/.test(e.textContent) && /ada invited you to work on beta/.test(e.textContent))
   && await page.$('#bellPanel [data-binvite="7"][data-yes="1"]') !== null
   && await page.$('#bellPanel [data-binvite="7"][data-yes="0"]') !== null,
   'an invitation to a space is in the bell with Accept and Decline');
await freePoll(page);
await page.evaluate(() => { state.invites = []; drawBell(); toggleBell(false); });

// The chain, on a project that already has one. alpha can push (the
// retroactive seeding granted it, on the deploy key its remote uses), so it
// is offered a token, and told what setting one does and does not do.
await pjMenu('alpha');
await page.click('.doc .projtab [data-l="alpha"]');
// Its notebook's Settings at Repository, where the credentials are drawn
// (the section was one line and a button to a dialog).
await page.waitForFunction(() => /\/settings/.test(location.hash)
  && document.querySelector('.nbsettings #rnAuthField:not([hidden])'), null, { timeout: 15000 }).catch(() => {});
const chainAt = await page.evaluate(() => ({ at: location.hash, dialog: !document.getElementById('rnmodal').hidden,
  shown: [...document.querySelectorAll('.nbsettings details.rngroup')].filter(d => d.checkVisibility()).map(d => d.dataset.sect).join(),
  fields: ['rnTokenField', 'rnAuthField', 'rnTestField', 'rnAddrField', 'rnUnlink'].filter(id => document.querySelector(`.nbsettings #${id}:not([hidden])`)).length }));
ok(/alpha\/settings/.test(chainAt.at) && !chainAt.dialog && chainAt.shown === 'rn:repo' && chainAt.fields === 5,
   `the chain opens its notebook's Settings at Repository, with the token, the switch, Test, the address and Unlink there, not a dialog of its own (${JSON.stringify(chainAt)})`);
// The rest is read in the same form, as a dialog over the Spaces page.
await page.evaluate(() => { openProjectsTab(); renameProject('alpha'); });
await page.waitForSelector('#rnmodal:not([hidden])');
ok(!await page.$eval('#rnTokenField', el => el.hidden),
   'a space pushing with a deploy key is offered a token');
const kh = await page.$eval('#rnTokenHint', e => e.textContent);
ok(/deploy key/.test(kh) && /does nothing until the switch below/.test(kh),
   '...told in a line that setting one does not switch anything by itself');
// The switch that makes it take effect. alpha's remote is ssh and it has no
// token, so the choice is real but one-sided until a token exists, and the
// side you cannot take is disabled rather than absent, because a control that
// silently does nothing is worse than one that says why.
await page.waitForSelector('#rnAuthField:not([hidden])', { timeout: 8000 });
ok(await page.$eval('#rnAuthKey', b => b.classList.contains('on') && !b.disabled),
   'the authentication segment opens on the credential the remote actually uses');
ok(await page.$eval('#rnAuthToken', b => b.disabled),
   '...with the token side disabled while no token is stored');
ok(/Nobody has given it a token yet/.test(await page.$eval('#rnAuthHint', e => e.textContent)),
   '...saying so, rather than leaving a dead button to be poked at');
await page.fill('#rnToken', 'ghp_ExampleTokenValue123');
await page.waitForFunction(() => !document.getElementById('rnAuthToken').disabled,
                           { timeout: 5000 });
ok(true, 'typing a token turns the switch on: setting one and using it is one intention');
await page.click('#rnAuthToken');
ok(await page.$eval('#rnAuthToken', b => b.classList.contains('on'))
   && !await page.$eval('#rnAuthKey', b => b.classList.contains('on')),
   '...and picking it moves the segment without touching either credential');
ok(/the key stays|stays stored/.test(await page.$eval('#rnAuthHint', e => e.textContent)),
   '...promising in words that switching removes neither');
await page.fill('#rnToken', '');
// Clearing, which is the other half of a stored token: it cannot be shown and
// must not be typed over blind, so the field is closed and this is the way in.
await page.click('#rnCancel');
// Closing over a typed token asks first, in the page's modal, so the dialog
// shuts once that is answered: reopened before then, the late close shut it.
await page.waitForFunction(() => document.getElementById('rnmodal').hidden, null, { timeout: 8000 });
await page.evaluate(() => renameProject('alpha'));
ok(await page.$eval('#rnUnlink', e => !e.hidden && e.closest('details')?.dataset.sect === 'rn:repo'
     && !!e.closest('.fbox > .ffoot.rnbar') && e.matches('.lead') && !!e.closest('.rnbar').querySelector('[data-rnsave]')),
   'Unlink is at the left of the Repository form\'s foot, apart from its Save at the right');
await page.waitForSelector('#rnAuthField:not([hidden])', { timeout: 8000 });
ok(await page.$eval('#rnTokenClear', b => b.hidden),
   'a space with no token stored is offered nothing to clear');
// The address, for the same repository after its owner is renamed on the
// host: filled from the remote as written, sent only when changed, and a
// refusal said in the dialog with the remote left where it was.
const addrWas = await page.$eval('#rnAddr', e => e.value);
ok(!await page.$eval('#rnAddrField', e => e.hidden) && /alpha/.test(addrWas),
   `the Repository section shows where the remote points, to change after a rename on the host (${addrWas})`);
await page.fill('#rnAddr', 'https://elsewhere.example/someone/alpha.git');
const addrErr = await sectSave(page, 'repo');
ok(/another host/.test(addrErr) && !await page.$eval('#rnmodal', e => e.hidden),
   `...an address on another host is refused in the dialog, which stays open (${addrErr.slice(0, 80)})`);
const addrAfter = await api('/api/project-auth', { name: 'alpha' });
ok(addrAfter.body.url === addrWas, '...and the remote still points where it did');
await page.fill('#rnAddr', addrWas);
await page.evaluate(() => { rnBarSay('repo', ''); rnBars(); });

// Test: a press asks the server for a read and a
// dry-run push and draws what is missing in red under the button, a list
// when it is more than one thing; the server's half is unit/test_auth_test.py,
// so its answer is set here and the draw is what is read.
await section("Test (the operator, 7 Oct)", async () => {
  ok(!await page.$eval('#rnTestField', e => e.hidden), 'the Repository section offers Test for a space with a remote');
  let asked = null;
  const answer = { using: 'its deploy key', mode: 'ssh', read: true, push: false,
                   missing: ['write access for the deploy key: ERROR: The key you are authenticating with has been marked as read only.',
                             'the workflow scope'],
                   notes: ['This space was set up without push rights.'] };
  await page.route('**/api/project-auth', async route => {
    const b = JSON.parse(route.request().postData() || '{}');
    if (b.action === 'key-make')
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ error: 'the host is not one a key can be made for' }) });
    if (b.action !== 'test') return route.continue();
    asked = b;
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(answer) });
  });
  await page.$eval('#rnTest', b => b.click());
  await page.waitForSelector('#rnTestOut:not([hidden])', { timeout: 10000 });
  const out = await page.$eval('#rnTestOut', e => ({ text: e.textContent, bad: e.classList.contains('bad'),
    items: e.querySelectorAll('li').length, label: document.getElementById('rnTest').textContent }));
  ok(asked?.name === 'alpha' && asked.token === '' && out.bad && out.items === 2
     && /With its deploy key it is missing/.test(out.text) && /marked as read only/.test(out.text)
     && /without push rights/.test(out.text) && out.label === 'Test',
     `...and what it is missing is said under it in red, one line each (${out.text.slice(0, 90)})`);
  // The press given back whole: busy() put a ring and the name Testing on
  // it, and the dialog's markup is never drawn again to take them off.
  const whole = s => !s.disabled && s.busy === null && s.label === null && !s.working && s.ring === null && s.named === null;
  const given = id => page.$eval('#' + id, b => ({ disabled: b.disabled, busy: b.getAttribute('aria-busy'), label: b.getAttribute('aria-label'),
    working: b.classList.contains('working'), ring: b.dataset.busyRing ?? null, named: b.dataset.busyNamed ?? null }));
  const tested = await given('rnTest');
  ok(whole(tested), `...and Test is given back as it was, with no ring and not named Testing (${JSON.stringify(tested)})`);
  // ...and the same for a deploy key's presses, on a refusal that leaves the
  // button where it was.
  const made = { said: await page.evaluate(async () => {
    await rnKeyAct('key-make');
    const out = document.getElementById('rnKeyOut'), said = out.textContent;
    out.textContent = ''; out.hidden = true; out.classList.remove('bad');
    return said;
  }), btn: await given('rnKeyMake') };
  ok(/a key can be made/.test(made.said) && whole(made.btn),
     `...and Make a key, refused, says why and is given back the same way (${JSON.stringify(made)})`);
  answer.missing = []; answer.push = true; answer.notes = [];
  await page.$eval('#rnTest', b => b.click());
  await page.waitForFunction(() => /can read and push/.test(document.getElementById('rnTestOut').textContent), null, { timeout: 10000 });
  ok(await page.$eval('#rnTestOut', e => !e.classList.contains('bad')),
     '...and a credential with everything says it can read and push');
  await page.unroute('**/api/project-auth');
});

// The remaining states need a project holding both credentials, which no
// fixture here does, so the answer the dialog was given is set directly and
// the real draw runs against the real DOM. What is being tested is the state
// machine, and it takes exactly this one input.
const authState = (opts, now) => page.evaluate(([o, n]) => {
  rnAuthOpts = o; rnAuthNow = n; rnAuthPick = n; rnClearToken = false;
  document.getElementById('rnToken').value = '';
  rnDrawAuth();
}, [opts, now]);
const seen = () => page.evaluate(() => ({
  closed: document.getElementById('rnToken').disabled,
  clear: !document.getElementById('rnTokenClear').hidden,
  key: document.getElementById('rnAuthKey').disabled,
  token: document.getElementById('rnAuthToken').disabled,
  onKey: document.getElementById('rnAuthKey').classList.contains('on'),
  onToken: document.getElementById('rnAuthToken').classList.contains('on'),
  onNone: document.getElementById('rnAuthNone').classList.contains('on'),
  bad: document.getElementById('rnAuthHint').classList.contains('bad'),
  hint: document.getElementById('rnAuthHint').textContent,
}));

await authState({ now: 'ssh', token: true, ssh: true, own: true }, 'ssh');
let v = await seen();
ok(!v.closed && v.clear && !v.key && !v.token && v.onKey,
   'a token kept as the space\'s own offers its owner a way to clear it, the field open for their own, both sides live');
await page.click('#rnTokenClear');
v = await seen();
ok(!v.closed && v.token && v.onKey && !v.onToken,
   '...and clearing ghosts the token side and puts the pick back on the key');
ok(await page.$eval('#rnTokenClear', b => /Keep the space's own token/.test(b.textContent)),
   '...with the way back offered, since nothing has happened to the space yet');

// Only a token, no key: the side that does not exist is the ghosted one, and
// the pick cannot leave the side that does.
await authState({ now: 'https', token: true, ssh: false, own: true }, 'https');
v = await seen();
ok(!v.closed && v.key && !v.token && v.onToken,
   'with no deploy key the key side is ghosted and the pick stays on the token');
// Clearing does NOT slide the pick somewhere else. It stays where it was put,
// goes invalid, and Save refuses: being corrected without being asked is how
// you end up on a credential you did not choose.
await page.click('#rnTokenClear');
v = await seen();
ok(v.onToken && v.token,
   'clearing the token leaves the pick where it was, and ghosts it');
ok(v.bad && /nobody's will be given/.test(v.hint),
   '...saying in red that there will be nothing to authenticate with');
ok(/no access token after this save/.test(await sectSave(page, 'repo')),
   '...and Save refuses rather than writing a remote with no credential');
// Disabled is the third answer, and always takeable: it is the absence of a
// credential rather than the presence of one.
ok(!await page.$eval('#rnAuthNone', b => b.disabled),
   'Disabled is always offered: turning pushing off is a real answer');
await page.click('#rnAuthNone');
v = await seen();
ok(v.onNone && !v.bad,
   '...and picking it settles the dialog, because nothing is missing any more');
// Somebody who is not its owner: the switch and the
// deploy key's verbs are dead or not drawn, the switch's line naming whose
// it is, and the tokens' rows say each person pushes with their own.
await authState({ now: 'none', token: true, ssh: true, deploy: null, owner: { me: false, name: 'ada' },
  givers: [{ id: 'f1', name: 'ada', host: 'github.com', login: 'ada', mine: false, live: true },
           { id: 'f2', name: 'quinn', host: 'github.com', login: 'me', mine: true, live: true }], store: [] }, 'none');
const other = await page.evaluate(() => { rnDrawKey(); rnDrawStore('alpha'); return {
  sw: ['rnAuthNone', 'rnAuthKey', 'rnAuthToken'].map(id => document.getElementById(id).disabled),
  hint: document.getElementById('rnAuthHint').textContent,
  key: document.getElementById('rnKeyField').hidden,
  rows: [...document.querySelectorAll('#rnStore .setrow')].map(r => r.textContent.replace(/\s+/g, ' ').trim()),
  off: document.querySelector('#rnStore .rnauthoff')?.textContent || '',
  clear: !document.getElementById('rnTokenClear').hidden }; });
ok(other.sw.every(Boolean) && /ada, its owner, sets this/.test(other.hint) && other.key && !other.clear
   && other.rows.some(r => /^ada's github\.com token, as ada: their pushes and pulls here use it/.test(r))
   && other.rows.some(r => /^Your github\.com token, as me: your pushes and pulls here use it.*Take it back$/.test(r))
   && /ada, its owner, has Authentication set to Off/.test(other.off),
   `for anybody but its owner the switch is dead and says whose it is, no deploy key is offered, and each person's row says their own pushes use it (${JSON.stringify(other).slice(0, 300)})`);

// File access over FTP: the owner's section, staged until Save. alpha
// has no node here, so turning it on is refused in the dialog by name; an
// account's access saves on its own, and reads back on the next open.
await page.click('#rnCancel');
await section("The editor's and the apps' door is on unless a project closed it", async () => {
  await page.evaluate(n => renameProject(n), 'alpha');
  await page.waitForSelector('#rnmodal:not([hidden])');
  await page.waitForSelector('#rnFtpField:not([hidden])', { timeout: 10000 });
  await page.evaluate(() => { const d = document.querySelector('details[data-sect="rn:files"]'); d.open = true; });
  // The editor's and the apps' door is on unless a project closed it:
  // switched off here, the section is shut.
  const editorOn = await page.$eval('#rnFtpEditor', c => c.checked);
  ok(editorOn, '...a space is open to its people\'s editors and apps until its owner closes it (R104)');
  await page.click('#rnFtpEditor');
  const shut = await page.$eval('#rnFtpField', e => ({ port: e.querySelector('#rnFtpPortF').hidden,
    people: e.querySelector('.rnftppeople').hidden }));
  await page.click('#rnFtpOn');
  const open = await page.$eval('#rnFtpField', e => ({ port: e.querySelector('#rnFtpPortF').hidden,
    people: e.querySelectorAll('.rnftprow').length, noNode: /no node to run on/.test(e.textContent),
    value: e.querySelector('#rnFtpPort').value }));
  ok(shut.port && shut.people && !open.port && open.people >= 1 && open.noNode && open.value === '2121',
     `the owner's File access section offers the port and each account once it is ticked, and says alpha has no node (${JSON.stringify(open)})`);
  const err = await sectSave(page, 'files');
  ok(/no node to run its file access on/.test(err) && !await page.$eval('#rnmodal', e => e.hidden),
     `...and Save refuses turning it on with no node, in the dialog (${err.slice(0, 70)})`);
  const uid = await page.$eval('#rnFtpField [data-ftpuid]', s => s.dataset.ftpuid);
  await page.selectOption(`#rnFtpField [data-ftpuid="${uid}"]`, 'rw');
  const draft = await page.evaluate(() => rnFtpChange());
  ok(draft?.on === true && draft.port === 2121 && draft.access?.[uid] === 'rw',
     `...and what Save sends is the switch, the port and the access picked (${JSON.stringify(draft)})`);
  // ...and how long it stays on: a day picked is sent as its seconds.
  await page.selectOption('#rnFtpFor', '86400');
  const timed = await page.evaluate(() => rnFtpChange());
  ok(timed?.for === 86400 && timed.on === true, `...and Keep it on for a day sends how long (${JSON.stringify(timed)})`);
  // The editor's door: its own switch over the same people, with no
  // port, and FTPS left off.
  await page.click('#rnFtpOn');
  await page.click('#rnFtpEditor');
  const ed = await page.$eval('#rnFtpField', e => ({ port: e.querySelector('#rnFtpPortF').hidden,
    people: e.querySelector('.rnftppeople').hidden, noNode: /no node to run on/.test(e.textContent) }));
  const edDraft = await page.evaluate(() => rnFtpChange());
  ok(ed.port && !ed.people && !ed.noNode && edDraft?.editor !== false && !edDraft?.on,
     `...and opening it in an editor is a switch of its own: the same people, no port, no node needed (${JSON.stringify({ ...ed, ...edDraft })})`);
  // Where FTPS answers is the first thing under its tick, a value to copy
  // that says it is the node's and not this controller's; the editor's hint
  // is under the editor's tick; and an account with two-factor sign-in is
  // told its code goes right after its password. The node's answer is
  // stood in: alpha has no node here.
  const at = await page.evaluate(() => {
    const was = rnFtp, draft = rnFtpDraft;
    const read = two => {
      rnFtp = { ...was, on: true, editor: true, node: 'n_far', two_factor: two, status: { up: true, addr: '192.0.2.16', port: 2122 } };
      rnFtpDraft = {};
      rnDrawFtp();
      const box = document.getElementById('rnFtp'), kids = [...box.children];
      const i = k => kids.findIndex(e => e.matches(k));
      return { order: [i('label:has(#rnFtpOn)'), i('[data-ftpat]'), i('label:has(#rnFtpEditor)'), kids.findIndex(e => /Through this controller/.test(e.textContent))],
               at: box.querySelector('[data-ftpat]')?.textContent.replace(/\s+/g, ' ').trim() || '', copy: !!box.querySelector('[data-ftpat] [data-ftpcopy]'),
               said: document.getElementById('rnFtpSaid').textContent.replace(/\s+/g, ' ').trim() };
    };
    const plain = read(false), two = read(true);
    // Before the node has said it runs: its own address and the saved port,
    // with its name, so the machine to connect to is said from the start.
    rnFtp = { ...was, on: true, editor: false, node: 'n_far', node_name: 'farbox', addr: '192.0.2.17', port: 2141, status: {} };
    rnFtpDraft = {};
    rnDrawFtp();
    const early = document.querySelector('#rnFtp [data-ftpat]')?.textContent.replace(/\s+/g, ' ').trim() || '';
    rnFtp = was; rnFtpDraft = draft; rnDrawFtp();
    return { plain, two, early };
  });
  ok(/^At 192\.0\.2\.17:2141, farbox, the space's node and not this controller's address\. Copy$/.test(at.early),
     `...and before the node says it is running, the node's own address, the port and the node's name are said already (${at.early})`);
  ok(at.plain.order.join() === '0,1,2,3' && at.plain.copy && /^At 192\.0\.2\.16:2122, the space's node and not this controller's address\. Copy$/.test(at.plain.at),
     `the FTPS address is under the FTPS tick, to copy, saying it is the node's; the editor's hint is under the editor's tick (${JSON.stringify(at.plain)})`);
  ok(/^Running\. Use FTPS/.test(at.plain.said) && !/six digits/.test(at.plain.said) && /your authenticator's six digits typed right after the password/.test(at.two.said),
     `...and an account with two-factor sign-in is told its code goes right after its password, no other account (${at.two.said})`);
  await page.click('#rnCancel');
  const set = await api('/api/project-ftp', { action: 'set', project: 'alpha', access: { [uid]: 'r' } });
  const back = await api('/api/project-ftp', { project: 'alpha' });
  ok(set.status === 200 && back.body.on === false && back.body.people.find(p => p.uid === uid)?.access === 'r',
     `...and an account's access is kept while it is off (${JSON.stringify(back.body.people)})`);
  await api('/api/project-ftp', { action: 'set', project: 'alpha', access: { [uid]: '' } });
});

// What Claude runs on here, back through the gear. Per project, and applied
// when a session starts rather than typed into a running one, so the dialog's
// job is to say which of those two you are doing.
await page.evaluate(() => { if (!document.getElementById('rnmodal').hidden) closeRename(); });
await page.evaluate(n => renameProject(n), 'alpha');   // the settings form (the row's gear went)
await page.waitForSelector('#rnmodal:not([hidden])');
ok(await page.$eval('#rnTitle', e => e.textContent.trim()) === 'alpha',
   'the dialog is the space\'s settings, not a rename form wearing its name');
ok(await page.$$eval('.rnbar', bs => bs.length >= 5 && bs.every(b => b.querySelector('[data-rnsave]') && b.querySelector('[data-rnrevert]')
     && [...b.querySelectorAll('[data-rnsave],[data-rnkeep],[data-rnrevert],[data-rnend]')].every(x => x.disabled))),
   '...each section with its own Save and Revert, dead while nothing in it has changed');
// The bin is here too, at the foot of the gear's door: on the All projects
// tab it sits behind the row's fold on a phone, which is where it was not
// being found. It asks first, and a declined ask moves nothing.
ok(!await page.$eval('#rnDelete', e => e.hidden) && /Delete space/.test(await page.$eval('#rnDelete', e => e.textContent)),
   'the settings dialog offers Delete space at its foot');
await section("which asks, names the bin, and moves nothing when declined", async () => {
  let asked = '';
  page.answers.push(q => { asked = q.text; return -1; });
  await page.click('#rnDelete');
  await page.waitForFunction(() => document.getElementById('rnmodal').hidden, null, { timeout: 15000 });
  // The settings close before the question is put: read once it has been
  // asked and answered, not in the moment between ('asked: nothing').
  await until(() => asked, 15000, 100);
  await page.waitForFunction(() => !document.querySelector('.askdlg'), null, { timeout: 5000 });
  ok(/moves to \/workspace\/\.trash\/alpha/.test(asked) && existsSync(`${DIR}/ws/alpha/.git`),
     `...which asks, names the bin, and moves nothing when declined (asked: ${asked.replace(/\s+/g, ' ').slice(0, 90) || 'nothing'})`);
  await page.evaluate(n => renameProject(n), 'alpha');   // the settings form (the row's gear went)
  await page.waitForSelector('#rnmodal:not([hidden])');
});
await page.selectOption('#rnAsks', 'fewer');
ok(!await page.$eval('#rnAsks', e => e.disabled) && !(await page.$('#rnModel')) && !(await page.$('#rnEffort'))
   && /next time a session starts/.test(await page.$eval('#rnPrefHint', e => e.textContent))
   && /picked each time a session starts, in Start agent's menu/.test(await page.$eval('#rnPrefHint', e => e.textContent)),
   'with no session running it simply applies at the next start; the model and effort are no longer the dialog\'s');
// A change in a section wakes its own Save and no other, and Revert puts
// it back without saving.
await page.selectOption('#rnAsks', '');
await page.fill('#rnName', 'alpha draft name');
// The bars wake on a 0 ms timer after the input: read them after it.
await page.waitForFunction(() => !document.querySelector('.rnbar[data-rnbar="project"] [data-rnsave]')?.disabled, null, { timeout: 5000 });
ok(await page.$eval('.rnbar[data-rnbar="project"] [data-rnsave]', b => !b.disabled)
   && await page.$eval('.rnbar[data-rnbar="runs"] [data-rnsave]', b => b.disabled),
   'a change wakes its own section\'s Save and no other');
await page.click('.rnbar[data-rnbar="project"] [data-rnrevert]');
await page.waitForFunction(() => document.getElementById('rnName').value === projLabel('alpha'), null, { timeout: 5000 });
ok(!await page.$('#rnColor'), '...and the dialog has no color: a space\'s color is each person\'s own');
await page.click('#rnCancel');
await page.waitForFunction(() => document.getElementById('rnmodal').hidden, null, { timeout: 10000 });
// A color is this account's own: picked from a card's
// menu, Color, nine swatches and none unrolling under its name, worn by the
// card and the project's page at once, and stored for this account rather
// than on the project. No dot beside the name: it read as a checkbox.
await page.evaluate(() => openProjectsTab());
await page.waitForSelector('.doc .projtab [data-row="alpha"]', { timeout: 15000 });
ok(!await page.$('.doc .projtab [data-row="alpha"] .pcname .pcswatch'), 'a card carries no color dot beside its name');
await pjMenu('alpha');
await page.click('.doc .projtab [data-row="alpha"] [data-pcolor]');
await page.waitForSelector('.doc .projtab [data-row="alpha"] .pcpop', { timeout: 5000 });
ok(await page.$$eval('.doc .projtab [data-row="alpha"] .pcpop [data-color]', bs =>
     bs.length === 9 && bs[0].dataset.color === '' && bs[0].getAttribute('aria-checked') === 'true'),
   'the card menu\'s Color offers the colors, none picked for a space this account never colored');
// Color again rolls the swatches up, nothing picked.
await page.click('.doc .projtab [data-row="alpha"] [data-pcolor]');
await page.waitForFunction(() => !document.querySelector('.doc .projtab [data-row="alpha"] .pcpop'), null, { timeout: 5000 }).catch(() => {});
ok(!await page.$('.doc .projtab [data-row="alpha"] .pcpop') && !await page.evaluate(() => state.projects.find(x => x.name === 'alpha')?.color),
   'a second press of a card\'s Color rolls the swatches up without picking one');
await page.click('.doc .projtab [data-row="alpha"] [data-pcolor]');
await page.waitForSelector('.doc .projtab [data-row="alpha"] .pcpop', { timeout: 5000 });
await page.click('.doc .projtab [data-row="alpha"] .pcpop [data-color="teal"]');
await page.waitForFunction(() => document.querySelector('.doc .projtab [data-row="alpha"]')?.classList.contains('pc'), null, { timeout: 10000 });
const kept = await page.evaluate(() => { const p = state.projects.find(x => x.name === 'alpha'); return { mine: p.color, project: p.prefs?.color || '' }; });
ok(kept.mine === 'teal' && kept.project === '' && !await page.$('.doc .projtab [data-row="alpha"] .pcpop'),
   `a pick wears it on the card at once and rolls the swatches up, kept as this account's and not the space's (${JSON.stringify(kept)})`);
// Settings is the gear at the back's top right, where the front's Edit
// stands, and Back, which turns the card over saving nothing, is the last of
// the foot's icons and no primary (the two traded).
const back = await page.$eval('.doc .projtab [data-row="alpha"] .pcback', b => ({
  top: b.querySelector('.pcname .actbar [data-rn]')?.getAttribute('aria-label') || '',
  foot: [...b.querySelectorAll('.pcfoot > button')].map(x => x.dataset.pedit !== undefined ? 'Back' : x.getAttribute('aria-label')),
  primary: !!b.querySelector('.pcfoot [data-pedit].primary') }));
ok(back.top === 'Settings' && back.foot.at(-1) === 'Back' && !back.foot.includes('Settings') && !back.primary,
   `a card's back has Settings at its top right and Back last in its foot (${JSON.stringify(back)})`);
// A long name wraps on the back with its Settings held at the card's top
// right (it pushed the button onto a line of its own).
for (const w of [1280, 393]){
  await page.setViewportSize({ width: w, height: 900 });
  const line = await page.evaluate(() => {
    const p = state.projects.find(x => x.name === 'alpha'), key = reposOf('alpha') || 'alpha', was = state.repos[key].name;
    state.repos[key].name = 'Orchard-3-Fruit-Tree-Planner-with-a-longer-name-still'; drawProjects(state.projects);
    const c = document.querySelector('.doc .projtab .pcard[data-row="alpha"]'), back = c.querySelector('.pcback .pcname [data-rn]');
    const name = c.querySelector('.pcback .pcname .name'), cr = c.getBoundingClientRect(), br = back.getBoundingClientRect(), nr = name.getBoundingClientRect();
    const out = { top: Math.round(br.top - cr.top), right: Math.round(cr.right - br.right), wraps: nr.height > 30, beside: nr.right <= br.left,
                  rowTop: Math.abs(nr.top - br.top) < 12 };
    // ...and on the front pin and archive stay on the name's first line.
    // Laid out positions, which a card turned over (its front mirrored by
    // the flip) does not change.
    const nm = c.querySelector('.pcfront .pcname .name');
    out.marks = [...c.querySelectorAll('.pcfront .pcname .pcmark')].every(m =>
      Math.abs(m.offsetTop - nm.offsetTop) < 12 && m.offsetLeft >= nm.offsetLeft + nm.offsetWidth - 1);
    state.repos[key].name = was; drawProjects(state.projects); void p;
    return out;
  });
  ok(line.top < 40 && line.right < 40 && line.wraps && line.beside && line.rowTop && line.marks,
     `a long name wraps beside Settings, which stays at the card's top right, and beside the marks on the front, at ${w} (${JSON.stringify(line)})`);
}
await page.setViewportSize({ width: 1280, height: 800 });
// One card on its back at a time: Edit on another
// turns this one back, a box open on it canceled.
await section("One card on its back at a time", async () => {
  const A = '.doc .projtab .pcard[data-row="alpha"]', G = '.doc .projtab .pcard[data-row="gamma"]';
  if (!await page.$eval(A, c => c.classList.contains('flipped'))) await page.click(`${A} .pcfront [data-pedit]`);
  await turned(A);
  await page.click(`${A} .pcback [data-pgroup]`);
  await page.waitForSelector(`${A} .askline input`, { timeout: 5000 });
  await page.evaluate(g => document.querySelector(g)?.scrollIntoView({ block: 'center' }), G);
  await page.click(`${G} .pcfront [data-pedit]`);
  await page.waitForFunction(([a, g]) => !document.querySelector(a).classList.contains('flipped') && document.querySelector(g).classList.contains('flipped')
    && !document.querySelector(`${a} .askline`) && pjEditing.size === 1, [A, G], { timeout: 10000 }).catch(() => {});
  await turned(G);
  const one = await page.evaluate(([a, g]) => ({ alpha: document.querySelector(a).classList.contains('flipped'),
    gamma: document.querySelector(g).classList.contains('flipped'), box: !!document.querySelector(`${a} .askline`),
    open: [...pjEditing] }), [A, G]);
  ok(!one.alpha && one.gamma && !one.box && one.open.length === 1,
     `Edit on another card turns the one in Edit back, its open box canceled, so one card is on its back at a time (${JSON.stringify(one)})`);
  await page.click(`${G} .pcback [data-pedit]`);
  await turned(G, false);
  await page.evaluate(a => document.querySelector(a)?.scrollIntoView({ block: 'center' }), A);
  await page.click(`${A} .pcfront [data-pedit]`);
  await turned(A);
});
// A card that moves slides there, the rest closing up, and the page follows
// the one pressed on. A star moves nothing, the page
// being by name; a space whose name comes to sort first (a rename's answer)
// moves up, slid there and in sight.
await section("A card that moves slides there, the rest closing up, and the page follows", async () => {
  await page.setViewportSize({ width: 1280, height: 600 });
  const last = await page.evaluate(() => { const g = document.querySelector('.doc .projtab #pjGrid > .pgrid');
    const cs = [...g.querySelectorAll('.pcard[data-pkey]')].filter(c => c.querySelector('.pcfront [data-pmark]:not(.on)'));
    const c = cs[cs.length - 1]; c.scrollIntoView({ block: 'end' }); return c.dataset.pkey; });
  const sel = `.doc .projtab .pcard[data-pkey="${last}"]`;
  const place = () => page.evaluate(s => [...document.querySelectorAll('.doc .projtab #pjGrid > .pgrid .pcard[data-pkey]')].indexOf(document.querySelector(s)), sel);
  const sliding = () => page.evaluate(() => [...document.querySelectorAll('.doc .projtab .pcard')]
    .some(x => x.getAnimations().some(a => /translate/.test(JSON.stringify(a.effect?.getKeyframes?.() || [])))));
  await page.waitForFunction(s => { const r = document.querySelector(s)?.querySelector('.pcfront [data-pmark]')?.getBoundingClientRect();
    return innerHeight === 600 && !!r && r.top >= 0 && r.bottom <= innerHeight; }, sel, { timeout: 10000 }).catch(() => {});
  const at0 = await place();
  await page.click(`${sel} .pcfront [data-pmark]`);
  await page.waitForFunction(s => !!document.querySelector(s)?.querySelector('.pcfront [data-pmark].on'), sel, { timeout: 10000 }).catch(() => {});
  const starred = { at: await place(), slid: await sliding() };
  ok(starred.at === at0 && !starred.slid, `a star leaves its card where its name puts it, nothing sliding (${JSON.stringify({ at0, ...starred })})`);
  await page.click(`${sel} .pcfront [data-pmark]`);
  await page.waitForFunction(s => !document.querySelector(s)?.querySelector('.pcfront [data-pmark].on'), sel, { timeout: 10000 }).catch(() => {});
  // Each slide a card starts is counted as it starts: sampled, one that had
  // not begun or had ended read as none.
  await page.evaluate(() => { window.__slid = 0;
    if (!window.__slideCounted){ const was = Element.prototype.animate;
      Element.prototype.animate = function(k, o){ try { if (this.classList?.contains('pcard') && /translate/.test(JSON.stringify(k))) window.__slid++; } catch {} return was.call(this, k, o); };
      window.__slideCounted = true; } });
  // Its name made to sort first, as the answer to a rename pressed on it,
  // the status poll held meanwhile: a read landing under a gate's load put
  // the server's name back and the card where it was (seen false).
  await holdPoll(page);
  await page.evaluate(k => { pjFollow = { key: k, until: Date.now() + 8000 }; const r = state.repos[k]; r.__was = r.name; r.name = '0 first'; drawProjects(state.projects); }, last);
  const r = await page.waitForFunction(s => {
    const c = document.querySelector(s); if (!c) return null;
    const first = [...document.querySelectorAll('.doc .projtab #pjGrid > .pgrid .pcard[data-pkey]')].indexOf(c) === 0;
    return first && window.__slid > 0 ? { first, slid: window.__slid } : null;
  }, sel, { timeout: 10000 }).then(h => h.jsonValue()).catch(() => page.evaluate(() => ({ first: null, slid: window.__slid })));
  // Its slide over, since while it slides it is drawn where it left, and
  // the page come to it where it landed.
  await page.waitForFunction(s => { const c = document.querySelector(s);
    if (!c || c.getAnimations().length) return false;
    const r = c.getBoundingClientRect(), d = c.closest('.doc').getBoundingClientRect(); return r.top >= d.top - 2 && r.bottom <= d.bottom + 2; }, sel, { timeout: 10000 }).catch(() => {});
  const seen = await page.$eval(sel, c => { const r = c.getBoundingClientRect(), d = c.closest('.doc').getBoundingClientRect(); return r.top >= d.top - 2 && r.bottom <= d.bottom + 2; });
  ok(r?.first && r?.slid && seen, `a card whose name comes to sort first slides up, the others with it, and the page follows it there (${JSON.stringify({ ...r, seen })})`);
  await page.evaluate(k => { const x = state.repos[k]; x.name = x.__was; delete x.__was; drawProjects(state.projects); }, last);
  await freePoll(page);
  // Back in its place, and no card still sliding back.
  await page.waitForFunction(() => ![...document.querySelectorAll('.doc .projtab .pcard')]
      .some(x => x.getAnimations().some(a => /translate/.test(JSON.stringify(a.effect?.getKeyframes?.() || [])))), null, { timeout: 10000 }).catch(() => {});
  await page.setViewportSize({ width: 1280, height: 800 });
});
// Leaving the page turns a card back: Projects comes back on the fronts.
ok(await page.$eval('.doc .projtab [data-row="alpha"]', c => c.classList.contains('flipped')), 'the card is on its back before the page is left');
await page.evaluate(() => { location.hash = '#/jobs'; });
await page.waitForFunction(() => tabOf(panes[active])?.kind !== 'projects', null, { timeout: 10000 });
await page.evaluate(() => openProjectsTab());
await page.waitForSelector('.doc .projtab [data-row="alpha"]', { timeout: 15000 });
ok(!await page.$eval('.doc .projtab [data-row="alpha"]', c => c.classList.contains('flipped')),
   'a card turned over is on its front again once the page is left and come back to');
await pjMenu('alpha');
await page.evaluate(() => openNotebook('alpha'));
await nbShown(page);
ok(await page.evaluate(() => {
     const b = document.querySelector('#pane0 .bar.proj');
     return !!b && b.classList.contains('pc') && /--pc:/.test(b.getAttribute('style') || '');
   }), "...and on its page's header");
await page.evaluate(() => postJSON('/api/project-color', { name: 'alpha', color: '' }));
await refreshUntil(page, () => !(state?.projects || []).find(p => p.name === 'alpha')?.color, { timeout: 20000 });
await page.waitForFunction(() => !document.querySelector('#pane0 .bar.proj')?.classList.contains('pc'), null, { timeout: 20000 });
ok(true, '...and none takes it off again');
// Back to the projects tab, which the notebook pushed out of the pane.
await page.evaluate(() => openProjectsTab());
await page.waitForSelector('.doc .projtab .pcard', { timeout: 15000 });
// A card's Settings opens the space's own page, nested under Spaces with
// Back to it, whether or not its notebook was open a moment ago (the
// Settings view once turned the notebook behind the page): the form comes
// back from the notebook's view to the page for it.
await pjMenu('alpha');
await page.click('.doc .projtab .pcard[data-row="alpha"] [data-rn]');
await page.waitForSelector('.doc.on .spsettings > .box.rnproject', { timeout: 10000 });
const spPage = await page.evaluate(() => ({ at: location.hash, back: document.querySelector('.backhead [data-shellback]')?.textContent.trim(),
  of: document.querySelector('.backhead .backof')?.textContent.trim(), head: document.querySelector('.doc.on .sphead .name')?.textContent.trim(),
  dialog: !$('rnmodal').hidden, work: !!document.querySelector('.spsettings .rnwork'), note: !$('rnProjectNote').hidden }));
ok(/^#\/spaces\/space\//.test(spPage.at) && spPage.back === 'Spaces' && spPage.of === 'alpha' && spPage.head === 'alpha'
     && !spPage.dialog && !spPage.work && spPage.note,
   `a card's Settings opens the space's own page under Spaces, its notebook opened before or not (${JSON.stringify(spPage)})`);
// Back is to Spaces, and the page's address alone opens it again.
await page.click('.backhead [data-shellback]');
await page.waitForSelector('.doc.on .projtab .pcard', { timeout: 10000 });
ok(await page.evaluate(() => location.hash) === '#/spaces', '...and its Back goes to Spaces');
await page.evaluate(at => { location.hash = at; }, spPage.at);
await page.waitForSelector('.doc.on .spsettings > .box', { timeout: 10000 });
ok(true, '...and its address alone opens it');
await page.evaluate(() => openProjectsTab());
await page.waitForSelector('.doc .projtab .pcard', { timeout: 15000 });
await page.evaluate(n => renameProject(n), 'alpha');  // the settings form (the row's gear went)
await page.waitForSelector('#rnmodal:not([hidden])');
await page.click('#rnCancel');

// Saving and interrupting are two decisions, and only one of them is asked
// about. Declining the restart used to return before anything was written, so
// somebody who wanted the setting kept and their conversation left alone got
// neither, and restarting the session by hand afterwards changed nothing,
// because there was nothing stored to read.
await section("Saving and interrupting are two decisions, and only one of them is asked", async () => {
  tmuxNew('claude-alpha', `${DIR}/ws/alpha`);
  await refreshUntil(page, () => liveSessions().has(myAgentSession('', 'alpha')),
                     { timeout: 20000 });
  await page.evaluate(n => renameProject(n), 'alpha');   // the settings form (the row's gear went)
  await page.waitForSelector('#rnmodal:not([hidden])');
  await page.selectOption('#rnAsks', 'fewer');
  // Both answers are on the section's bar from the start:
  // a first press that only asked saved nothing for whoever pressed
  // it once and moved on.
  const before = page.dialogs.length;
  await page.waitForSelector('.rnbar[data-rnbar="yours"] [data-rnkeep]:not([hidden])', { timeout: 10000 });
  const asked = await page.$eval('.rnbar[data-rnbar="yours"]', b => ({
    state: b.querySelector('.state').textContent, save: b.querySelector('[data-rnsave]').hidden,
    keep: b.querySelector('[data-rnkeep]').textContent, end: b.querySelector('[data-rnend]').textContent,
    others: [...document.querySelectorAll('.rnbar:not([data-rnbar="yours"]) [data-rnsave]')].every(x => x.disabled),
    stored: (state?.projects || []).find(p => p.name === 'alpha')?.yours?.asks || '' }));
  ok(asked.save && asked.keep === 'Save, keep it running' && asked.end === 'Save and end it'
     && /^Questions changed; its running session takes Questions only when it starts$/.test(asked.state)
     && asked.others && asked.stored === '' && page.dialogs.length === before,
     `with a session running, the section's bar names what it takes only at its start and offers both answers at once (${JSON.stringify(asked)})`);
  ok(!(await sectSave(page, 'yours')), '...Save, keep it running saves');
  await refreshUntil(page, () => (state?.projects || [])
    .find(p => p.name === 'alpha')?.yours?.asks === 'fewer', { timeout: 20000 });
  ok(true, '...and keeping it running still saves the setting');
  ok(await page.evaluate(() => liveSessions().has(myAgentSession('', 'alpha'))),
     '...while the session it declined to restart is still running');
  const quiet = await page.$eval('.rnbar[data-rnbar="yours"]', b => ({ save: !b.querySelector('[data-rnsave]').hidden && b.querySelector('[data-rnsave]').disabled,
    open: !document.getElementById('rnmodal').hidden, said: b.querySelector('.state').textContent }));
  ok(quiet.save && quiet.open && quiet.said === 'Saved',
     `...and the bar goes quiet with the form still open, saying it saved (${JSON.stringify(quiet)})`);
  // The other answer: saved, and the session ended for the next press of
  // Claude to start on the new setting.
  await page.selectOption('#rnAsks', '');
  await page.waitForFunction(() => /^Questions changed/.test(document.querySelector('.rnbar[data-rnbar="yours"] .state').textContent),
                             null, { timeout: 5000 });
  ok(true, '...and names only what changed this time');
  ok(!(await sectSave(page, 'yours', { end: true })), 'Save and end it saves');
  await page.click('#rnCancel');
  await refreshUntil(page, () => !liveSessions().has(myAgentSession('', 'alpha')), { timeout: 20000 });
  ok(await page.evaluate(() => ((state?.projects || []).find(p => p.name === 'alpha')?.yours?.asks || '') === ''),
     'Save and end it saves the setting and ends the session');
  tmuxNew('claude-alpha', `${DIR}/ws/alpha`);
  await refreshUntil(page, () => liveSessions().has(myAgentSession('', 'alpha')), { timeout: 20000 });
  // A change a running session reads when it is used (the build command)
  // asks nothing.
  await page.evaluate(n => renameProject(n), 'alpha');   // the settings form (the row's gear went)
  await page.waitForSelector('#rnmodal:not([hidden])');
  const wasBuild = await page.$eval('#rnBuildCmd', e => e.value);
  await page.fill('#rnBuildCmd', wasBuild + ' && make all');
  const plain = await page.$eval('.rnbar[data-rnbar="build"]', b => !b.querySelector('[data-rnsave]').hidden && b.querySelector('[data-rnend]').hidden);
  await saveDialog(page);
  ok(plain && await page.evaluate(() => liveSessions().has(myAgentSession('', 'alpha'))) && page.dialogs.length === before,
     'a change the session reads when it is used (the build command) asks nothing and ends nothing');
  await page.evaluate(n => renameProject(n), 'alpha');   // the settings form (the row's gear went)
  await page.waitForSelector('#rnmodal:not([hidden])');
  await page.fill('#rnBuildCmd', wasBuild);
  await saveDialog(page);
  // The press answers at once: the read of the space a save makes first
  // held the bar still for seconds on a busy controller, Save lit and nothing
  // said, which read as a press that did nothing.
  await section("a section's Save says Saving on the press, before the read it waits on", async () => {
    await page.evaluate(n => renameProject(n), 'alpha');
    await page.waitForSelector('#rnmodal:not([hidden])');
    await page.fill('#rnBuildCmd', wasBuild + ' && make slow');
    await page.waitForFunction(() => !document.querySelector('.rnbar[data-rnbar="build"] [data-rnsave]').disabled, null, { timeout: 5000 });
    // Every read asked meanwhile is held, the poll's too, and all of them let
    // go; the stand-in passes straight through after, for whatever kept it.
    await page.evaluate(() => { window.__realRefresh = refresh; window.__heldRefresh = [];
      refresh = (...a) => window.__heldRefresh ? new Promise(r => { window.__heldRefresh.push(() => r(window.__realRefresh(...a))); })
                                               : window.__realRefresh(...a); });
    await page.click('.rnbar[data-rnbar="build"] [data-rnsave]');
    const held = await page.$eval('.rnbar[data-rnbar="build"]', b => ({ word: b.querySelector('[data-rnsave]').getAttribute('aria-busy') === 'true' && b.querySelector('[data-rnsave]').getAttribute('aria-label'),
      dead: [...b.querySelectorAll('[data-rnsave],[data-rnrevert]')].every(x => x.disabled), waiting: window.__heldRefresh.length > 0 }));
    await page.evaluate(() => { refresh = window.__realRefresh; const held = window.__heldRefresh; window.__heldRefresh = null; held.forEach(go => go()); });
    await page.waitForFunction(() => document.querySelector('.rnbar[data-rnbar="build"] .state').textContent === 'Saved', null, { timeout: 15000,
      // What the bar says instead, whether the form is still up, and what is still being read.
      tell: () => { const b = document.querySelector('.rnbar[data-rnbar="build"]');
        return { bar: !!b, state: b?.querySelector('.state')?.textContent, save: b?.querySelector('[data-rnsave]')?.outerHTML.slice(0, 160), field: document.getElementById('rnBuildCmd')?.value,
                 form: !document.getElementById('rnmodal')?.hidden, stillHeld: window.__heldRefresh?.length ?? 'let go', swapped: refresh !== window.__realRefresh,
                 out: [...readings].filter(([, r]) => r.busy).map(([k, r]) => `${k} for ${Date.now() - r.at} ms`) }; } });
    ok(/Saving/.test(held.word) && held.dead && held.waiting,
       `...its verbs dead and the button busy, saying Saving, while the read is held (${JSON.stringify(held)}), then Saved`);
    await page.fill('#rnBuildCmd', wasBuild);
    await saveDialog(page);
  });
  // Saved is said once the page holds what was saved. It was said on the
  // save's answer, the read of the space still out: settings shut and opened
  // again in that time showed the value from before the save, took it for
  // what they opened on, and the next Save was refused as somebody else's
  // change (on a busy controller that read is seconds).
  await section("a section says Saved once the page holds it, and settings opened again show it", async () => {
    const build = () => (state?.projects || []).find(p => p.name === 'alpha')?.prefs?.build || '';
    // The command as it is kept: trimmed, so nothing here begins with a space.
    const cmd = w => (wasBuild ? wasBuild + ' && ' : '') + 'make ' + w;
    await page.evaluate(n => renameProject(n), 'alpha');
    await page.waitForSelector('#rnmodal:not([hidden])');
    await page.fill('#rnBuildCmd', cmd('once'));
    await page.waitForFunction(() => !document.querySelector('.rnbar[data-rnbar="build"] [data-rnsave]').disabled, null, { timeout: 5000 });
    // Every read asked once the save is sent is held, the poll's too, and
    // the save is sent with none out: one that straddled it landed with
    // what was saved, or without, as the server happened to take them.
    const hold = () => page.evaluate(() => { window.__realRefresh = refresh; window.__realPost = postJSON; window.__heldRefresh = null; window.__prefsAnswered = false;
      refresh = (...a) => window.__heldRefresh ? new Promise(r => { window.__heldRefresh.push(() => r(window.__realRefresh(...a))); })
                                               : window.__realRefresh(...a);
      postJSON = async (u, b) => {
        if (u !== '/api/prefs') return window.__realPost(u, b);
        window.__heldRefresh = [];
        while (refreshBusy) await new Promise(r => setTimeout(r, 20));
        const j = await window.__realPost(u, b);
        window.__prefsAnswered = true;
        return j; }; });
    // The save answered, and the page a turn past it.
    const answered = async () => { await page.waitForFunction(() => window.__prefsAnswered, null, { timeout: 15000 });
      await page.evaluate(() => new Promise(r => setTimeout(r, 50))); };
    const letGo = () => page.evaluate(() => { refresh = window.__realRefresh; postJSON = window.__realPost;
      const held = window.__heldRefresh || []; window.__heldRefresh = null; held.forEach(go => go()); });
    const bar = () => page.$eval('.rnbar[data-rnbar="build"]', b => ({ said: b.querySelector('.state').textContent,
      busy: b.querySelector('[data-rnsave]').getAttribute('aria-busy') === 'true', field: document.getElementById('rnBuildCmd').value }));
    await hold();
    await page.click('.rnbar[data-rnbar="build"] [data-rnsave]');
    await answered();
    const during = { ...(await bar()), page: await page.evaluate(build) };
    await letGo();
    await page.waitForFunction(() => document.querySelector('.rnbar[data-rnbar="build"] .state').textContent === 'Saved', null, { timeout: 15000 });
    const landed = await page.evaluate(build);
    ok(during.busy && during.said !== 'Saved' && during.page === wasBuild && landed === cmd('once'),
       `...Saving while the read after the save is out, Saved once the page holds it (${JSON.stringify({ during, landed })})`);
    await page.click('#rnCancel');
    await page.evaluate(n => renameProject(n), 'alpha');
    await page.waitForSelector('#rnmodal:not([hidden])');
    const again = await page.$eval('#rnBuildCmd', e => e.value);
    ok(again === cmd('once'), `...and settings opened again the moment it said Saved show what was saved (${JSON.stringify(again)})`);
    // Shut while it still says Saving and opened again: drawn from the space
    // as it was before, and a Save there is this window's own change, never
    // somebody else's.
    await page.fill('#rnBuildCmd', cmd('twice'));
    await page.waitForFunction(() => !document.querySelector('.rnbar[data-rnbar="build"] [data-rnsave]').disabled, null, { timeout: 5000 });
    await hold();
    await page.click('.rnbar[data-rnbar="build"] [data-rnsave]');
    await answered();
    await page.click('#rnCancel');
    await page.evaluate(n => renameProject(n), 'alpha');
    await page.waitForSelector('#rnmodal:not([hidden])');
    const stale = await page.$eval('#rnBuildCmd', e => e.value);
    await page.fill('#rnBuildCmd', cmd('thrice'));
    await letGo();
    await page.waitForFunction(() => !document.querySelector('.rnbar[data-rnbar="build"]').dataset.busy, null, { timeout: 15000 });
    const refused = await sectSave(page, 'build');
    await page.waitForFunction(v => ((state?.projects || []).find(p => p.name === 'alpha')?.prefs?.build || '') === v, cmd('thrice'), { timeout: 15000,
      tell: () => ({ build: (state?.projects || []).find(p => p.name === 'alpha')?.prefs?.build, said: document.querySelector('.rnbar[data-rnbar="build"] .state')?.textContent }) });
    ok(!refused, `...and a Save on settings shut while it said Saving and opened again is not refused as somebody else's (${JSON.stringify({ stale, refused })})`);
    // ...and with nothing typed since, they are drawn again from what is saved.
    await page.fill('#rnBuildCmd', cmd('last'));
    await page.waitForFunction(() => !document.querySelector('.rnbar[data-rnbar="build"] [data-rnsave]').disabled, null, { timeout: 5000 });
    await hold();
    await page.click('.rnbar[data-rnbar="build"] [data-rnsave]');
    await answered();
    await page.click('#rnCancel');
    await page.evaluate(n => renameProject(n), 'alpha');
    await page.waitForSelector('#rnmodal:not([hidden])');
    const before = await page.$eval('#rnBuildCmd', e => e.value);
    await letGo();
    await page.waitForFunction(() => !document.querySelector('.rnbar[data-rnbar="build"]').dataset.busy, null, { timeout: 15000 });
    const after = await bar();
    ok(before === cmd('thrice') && after.field === cmd('last') && !after.busy,
       `...and left untouched, they show what was saved once the read lands (${JSON.stringify({ before, after })})`);
    await page.fill('#rnBuildCmd', wasBuild);
    await saveDialog(page);
  });
  // A saved value spelled another way is no change: a list without the
  // space after its commas, a line with spaces around it. The saved side is
  // stood in on the form's own record of what it opened on, as a value kept
  // through the API would come.
  await page.evaluate(n => renameProject(n), 'alpha');
  await page.waitForSelector('#rnmodal:not([hidden])');
  const same = await page.evaluate(() => {
    const p = { prefs: { outputs: ['a/*.apk ', ' b/*.xpi'], build: ' make ', test: 'make check ', capture_days: 7, snapshot_days: 14, dev_keep: 3 },
                yours: { git_name: ' Ann ', git_email: 'ann@example.org ' } };
    const was = rnPrefWas;
    rnPrefWas = { ...was, ...Object.fromEntries(RN_SIMPLE.filter(f => f.norm).map(f => [f.k, rnFieldOf(f, p)])) };
    const set = (id, v) => { document.getElementById(id).value = v; };
    const keep = Object.fromEntries(RN_SIMPLE.filter(f => f.norm).map(f => [f.id, document.getElementById(f.id).value]));
    set('rnOutputs', 'a/*.apk,b/*.xpi'); set('rnBuildCmd', 'make  '); set('rnTestCmd', '  make check');
    set('rnGitName', 'Ann'); set('rnGitEmail', ' ann@example.org'); set('rnCaptureDays', '7');
    const quiet = { build: rnSectChanges('build').said, yours: rnSectChanges('yours').said, opened: rnPrefWas.outputs };
    set('rnOutputs', 'a/*.apk');
    const moved = rnSectChanges('build').said;
    for (const [id, v] of Object.entries(keep)) set(id, v);
    rnPrefWas = was;
    return { ...quiet, moved };
  });
  ok(same.build.length === 0 && same.yours.length === 0 && same.opened === 'a/*.apk, b/*.xpi' && same.moved.join() === 'Outputs',
     `a list typed without its spaces and a line typed with spaces around it read as the saved value, and a real change still counts (${JSON.stringify(same)})`);
  await page.click('#rnCancel');
  // Back to the default, so nothing after this runs against a project whose
  // sessions were left on another mode. The session goes FIRST: with nothing
  // running there is nothing to interrupt, so this save asks nothing and the
  // standing accept-everything dialog handler is not put in the way of it.
  tmuxKill('claude-alpha');
  await refreshUntil(page, () => !liveSessions().has(myAgentSession('', 'alpha')),
                     { timeout: 20000 });
  await page.evaluate(n => renameProject(n), 'alpha');   // the settings form (the row's gear went)
  await page.waitForSelector('#rnmodal:not([hidden])');
  await page.click('#rnCancel');
});

// Ghosted where no session can start: a project locked against this account,
// which for its owner is an administrator's lock. Unlike the credential
// fields above there is no typing that brings this back, so the reason is the
// whole message.
writeFileSync(`${DIR}/state/locked-projects.json`, JSON.stringify({ gamma: { by: 'u_0000aaaa', admin: true }, delta: { by: 'u_0000aaaa', admin: true } }));
await refreshUntil(page, () => (state?.projects || []).some(p => p.name === 'gamma' && p.locked_me), { timeout: 15000 });
await page.evaluate(() => renameProject('gamma'));
await page.waitForSelector('#rnmodal:not([hidden])');
ok(await page.$eval('#rnReply', e => e.disabled)
   && await page.$eval('#rnAsks', e => e.disabled),
   'a locked space cannot be given session settings: no session starts there to have them');
ok(/locked by an administrator/.test(await page.$eval('#rnPrefHint', e => e.textContent)),
   '...and says which of the two reasons it is');
await page.click('#rnCancel');
writeFileSync(`${DIR}/state/locked-projects.json`, JSON.stringify({ delta: { by: 'u_0000aaaa', admin: true } }));   // the fixture's own lock, kept
await refreshUntil(page, () => !(state?.projects || []).some(p => p.name === 'gamma' && p.locked), { timeout: 15000 });
// The one form is every space's in turn. A Save waits on a read of the
// spaces before it sends, and one whose settings were opened on another
// space during that wait sends nothing: read after the wait, the name it
// sent was the other space's.
await section("a Save whose settings moved to another space sends nothing", async () => {
  const sent = [];
  const hold = async route => {
    sent.push(route.request().url().replace(/^.*\/api\//, '') + ' ' + (route.request().postData() || ''));
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ error: 'held by the suite' }) });
  };
  await page.route('**/api/rename', hold);
  await page.route('**/api/prefs', hold);
  const r = await page.evaluate(async () => {
    renameProject('alpha');
    document.getElementById('rnName').value = 'alpha renamed';
    const real = window.refresh;
    // The wait, stood in: the settings are opened on another space in it.
    window.refresh = async () => { window.refresh = real; renameProject('gamma'); };
    let saved;
    try{ saved = await rnSubmit('project'); }finally{ window.refresh = real; }
    const out = { saved, now: rnFor, name: document.getElementById('rnName').value };
    closeRename();
    return out;
  });
  await page.unroute('**/api/rename', hold);
  await page.unroute('**/api/prefs', hold);
  ok(r.saved === false && r.now === 'gamma' && !sent.length,
     `nothing is sent for the space whose settings were left, and the other's form is as it opened (${JSON.stringify(r)} ${sent.join(' | ').slice(0, 120)})`);
});
// ep.silon is linked and cannot push, which is the third state the chain has
// to have an answer for: not a form to fill in, and not an empty box either.
await pjMenu('ep.silon');
await page.click('.doc .projtab [data-l="ep.silon"]');
await page.waitForFunction(() => /ep\.silon\/settings/.test(location.hash)
  && document.querySelector('.nbsettings details[data-sect="rn:repo"]')?.checkVisibility(), null, { timeout: 15000 }).catch(() => {});
ok(await page.$eval('#rnTokenField', el => el.hidden)
   && await page.$eval('#rnGitNone', el => el.checkVisibility()),
   '...and a read-only project is told there is nothing to set, not shown a blank field');
ok(await page.$$eval('.rnbar[data-rnbar="repo"]', bs => bs.every(b => !b.checkVisibility())),
   '...with no Save to press, since nothing there can be saved');
// Back to alpha's dialog: everything below is about the name field, and a
// collision check run against the wrong project's name proves nothing.
await page.evaluate(() => { openProjectsTab(); renameProject('alpha'); });
await page.waitForSelector('#rnmodal:not([hidden])');
await page.fill('#rnName', 'gamma');
ok(await page.$eval('#rnName', el => el.classList.contains('bad')),
   '...and a name already taken is marked red before you press anything');
await page.fill('#rnName', 'alpha');
ok(await page.$eval('#rnName', el => !el.classList.contains('bad')),
   '...its own name is not a collision with itself');
await page.click('#rnCancel');
ok(await page.$eval('#rnmodal', el => el.hidden), 'Cancel closes it');

// Deleting: on the full list only, and it moves rather than destroys.
ok(!await page.$('.pgrid .pcacts > [data-del]'),
   'the sidebar card has no delete: that one is brushed past on a phone');
ok(await page.$('.doc .projtab [data-del]'),
   '...and the Spaces page does');
// The thumbtack is on both since 30 Sep (the operator's ask): unpinning
// from the card it is shown in, pinning back from the tab. It went the
// delete's way once, on the crowded side of a phone's row; the phone folds
// it behind the row's more button now.
ok(await page.$('.doc .projtab [data-pmark]'),
   'the pin is on the card\'s rows as on the Spaces page\'s');

// Locking, which is now the only gate there is. The eye that excluded a
// project is gone: two buttons that looked alike, sat side by side and both
// ended a session was a finer distinction than it was worth.
ok(!await page.$('.doc .projtab [data-x]'),
   'there is no exclude control anywhere any more');
// delta is the fixture's archived project, locked by an administrator.
await page.evaluate(() => openProjectsTab());
await openArchived(page);
await page.waitForSelector('.pgrid .pcard[data-row="delta"]', { timeout: 10000 });
const dRow = '.pgrid .pcard[data-row="delta"]';
ok(await page.$$eval(`${dRow} .pcname .lockmark`, e => e.length) === 1,
   'a locked space wears a closed padlock after its name');
ok(await page.$eval(`${dRow} [data-c]`, e => e.disabled),
   '...with its Claude button ghosted rather than taken away');
ok(await page.$(`${dRow} [data-open]`) !== null && await page.$(`${dRow} [data-s]`) !== null,
   '...and its page and shell still there, because locking is about who runs it');
// The refusal is the server's. A read-only state enforced by a dimmed button
// is a suggestion, and the endpoint behind it is reachable without the page.
const refused = await page.evaluate(async () => {
  const r = await fetch('/api/roadmap', { method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: 'delta', action: 'add', text: 'should not land' }) });
  return { status: r.status, error: (await r.json()).error || '' };
});
ok([403, 409].includes(refused.status) && /locked by an administrator/.test(refused.error),
   '...and the server refuses a write into its notebook, not just the button');

// The sidebar fits its column. It stopped doing so because a tooltip is laid
// out even while hidden: a 280px box centered on an icon near the right edge of
// 340px hangs past it, and the column grew a horizontal scrollbar with nothing
// visibly in the way. Invisible until it is enough to move something, which is
// why it went unnoticed until a tooltip got a longer sentence.
ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
   'the page fits its width, with no sideways scroll');
const gone = await api('/api/trash', { name: 'beta' });
ok(gone.status === 200 && gone.body.to === '.trash/beta',
   'deleting names where the files went');
ok(existsSync(`${DIR}/ws/.trash/beta`) && !existsSync(`${DIR}/ws/beta`),
   '...and they are there, moved rather than removed');
// Put it back, then delete again: the second copy is numbered, because the
// first is exactly the one somebody would be trying to recover.
execFileSync('mv', [`${DIR}/ws/.trash/beta`, `${DIR}/ws/beta`]);
execFileSync('mkdir', ['-p', `${DIR}/ws/.trash/beta`]);
const again = await api('/api/trash', { name: 'beta' });
ok(again.status === 200 && again.body.to === '.trash/beta-2',
   `a second delete of the same name is numbered, not an overwrite (${again.status} ${JSON.stringify(again.body).slice(0, 160)})`);
execFileSync('mv', [`${DIR}/ws/.trash/beta-2`, `${DIR}/ws/beta`]);
execFileSync('rm', ['-rf', `${DIR}/ws/.trash`]);

// ---- the theme crossfades ----------------------------------------------
// A color transition that exists only while a swap is happening. A standing
// one on every element would be the easy version and the wrong one: it would
// slow every hover and every state light on the page to make one rare action
// look nicer.
await section("the theme crossfades", async () => {
  // What "crossfades" means, asserted without racing the 320ms window: the
  // swap turns a color transition ON for its duration. Sampling the color
  // partway through needed the evaluate to land inside that window, which a
  // loaded box does not promise; it read as a cut on the node running the
  // suite, and reading it synchronously instead caught the value before the
  // transition had started. So: the class and the transition it brings are
  // the claim, and the color is checked once the swap has finished.
  const bg = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  const was = await bg();
  // To a scheme the page is not already on: one an earlier check left on
  // Nostromo swapped to Nostromo again, changed nothing and read as no
  // swap at all.
  const swap = await page.evaluate(() => {
    applyTheme(document.documentElement.dataset.theme === 'nostromo' ? 'ember' : 'nostromo');
    return { during: document.documentElement.classList.contains('theming'),
             eased: getComputedStyle(document.body).transitionDuration };
  });
  ok(swap.during && /[1-9]/.test(swap.eased),
     `changing the scheme crossfades rather than cutting to it (${swap.eased} while swapping)`);
  await page.waitForFunction(() =>
    !document.documentElement.classList.contains('theming'), null, { timeout: 5000 });
  // The new scheme's color in, looked for rather than read the moment the
  // class goes: what was read then was once the old color still (the gate
  // of 14 Nov, under load), and the check now says what it read.
  await page.waitForFunction(w => getComputedStyle(document.body).backgroundColor !== w, was, { timeout: 5000 }).catch(() => {});
  const done = await bg();
  const eased = await page.$eval('body', b => getComputedStyle(b).transitionDuration);
  ok(done !== was && /^0s?/.test(eased),
     `...and the transition is taken back off, so nothing else on the page drags (${was} to ${done}, ${eased})`);
  // Reduced motion gets the swap and none of the fade.
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.evaluate(() => applyTheme('default'));
  await quiet(60);   // well inside the 320ms a crossfade that did start would still be on
  ok(await bg() === was && !(await page.evaluate(() =>
       document.documentElement.classList.contains('theming'))),
     '...and reduced motion lands on the new scheme at once');
  await page.emulateMedia({ reducedMotion: null });
});

// ---- one field skin, everywhere ----------------------------------------
// Every text control on the page shares its ground, edge and radius from one
// rule, and a site declares only what is its own: font aside, that is the
// whole contract. A field in a context the rule does not list silently wears
// the BROWSER's default instead, which is how the log-retention box ended up
// a 2px gray square in Arial beside a page of sunk monospace fields.
await section("one field skin, everywhere", async () => {
  await page.click('#bCards');
  // The gear's menu come to rest, open or shut as the press left it.
  await page.waitForFunction(() => { const m = document.getElementById('uiMenu');
    return !m.getAnimations().length && m.hidden === (document.getElementById('bCards').getAttribute('aria-expanded') !== 'true'); },
    null, { timeout: 10000 }).catch(() => {});
  const odd = await page.evaluate(() => {
    // Every dialog at once, so this sees the fields that live inside them.
    // What was hidden is put back hidden afterwards, ALL of it: only the
    // dialogs and the menu were, and the bell's panel stayed open over
    // the header from here on, empty and harmless until the run had two
    // more notes in it, when it covered the Settings tab's Apply button
    // and every click on it was intercepted (29 Sep).
    const shown = [...document.querySelectorAll('[hidden]')];
    shown.forEach(e => { e.hidden = false; });
    const bad = [];
    for (const el of document.querySelectorAll('input,select,textarea')){
      const t = (el.type || el.tagName).toLowerCase();
      if (t === 'checkbox' || t === 'radio' || t === 'hidden' || t === 'file') continue;
      // xterm's own input, an invisible part of a terminal, not a field.
      if (el.classList.contains('xterm-helper-textarea')) continue;
      if (!el.getBoundingClientRect().width) continue;
      const c = getComputedStyle(el);
      if (c.borderTopLeftRadius !== '6px' || c.borderTopWidth !== '1px'
          || !/mono/i.test(c.fontFamily))
        bad.push(`${el.id || el.className || t}: r=${c.borderTopLeftRadius} `
                 + `b=${c.borderTopWidth} f=${c.fontFamily.split(',')[0]}`);
    }
    shown.forEach(e => { e.hidden = true; });
    return bad;
  });
  ok(odd.length === 0, `every text field wears the one skin (${odd.join(' | ') || 'all'})`);
});

// ---- one frame ---------------------------------------------------------
// At a desk the terminal's frame ends at its panes: the band that stood
// under them held Commands alone, which is gone, and
// the terminal's keys float over it. A band drawn there again, or a gap
// left where it was, is what this measures.
await section("one frame", async () => {
  await page.evaluate(() => { const b = [...document.querySelectorAll('button')]
    .find(x => /^Terminal$/.test(x.textContent.trim())); b && b.click(); });
  // A terminal in the dock, in front.
  await page.evaluate(() => { const t = tabs.find(x => x.kind === 'term'); if (t) dockShow(t.id); });
  // The terminal the dock's, and drawn.
  await page.waitForFunction(() => { const t = tabs.find(x => x.kind === 'term');
    return !!t && panes[1] === t.id && [...TERMS.values()].some(r => r.el.isConnected && r.term); }, null, { timeout: 10000 }).catch(() => {});
  const foot = await page.evaluate(() => {
    const bar = document.querySelector('.mobar'), panes = document.querySelector('.panes'), col = panes?.closest('.col');
    return { band: !!bar && bar.getBoundingClientRect().height > 0,
             gap: panes && col ? Math.round(col.getBoundingClientRect().bottom - panes.getBoundingClientRect().bottom) : null }; });
  ok(!foot.band && foot.gap !== null && Math.abs(foot.gap) <= 1,
     `a desk's terminal has no band under it: its frame ends at its panes (${JSON.stringify(foot)})`);
});

// ---- the logs, in the gear menu ---------------------------------------
// The retention policy is days, not boots: a count is the wrong unit for "was
// that this week?", and a crash loop can burn five generations in a minute.
await section("the logs, in the gear menu", async () => {
  const LD = `${DIR}/state/logs`;
  execFileSync('mkdir', ['-p', LD]);
  const old = Date.now() / 1000 - 90 * 86400;
  for (const [n, age] of [[`${SLUG}.log`, 0], [`${SLUG}.log.1`, 0],
                          [`${SLUG}.log.9`, 90], ['docker.log', 0],
                          ['not-ours.log.4', 90]]){
    writeFileSync(`${LD}/${n}`, 'x'.repeat(64));
    if (age) utimesSync(`${LD}/${n}`, old, old);
  }
  const st = await page.evaluate(() => fetch('/api/status').then(r => r.json()));
  ok(st.logs && st.logs.days === 30,
     'the log policy defaults to thirty days, and rides on the status poll');

  const set = await api('/api/logs', { action: 'days', days: 30 });
  ok(set.body.removed >= 1 && !existsSync(`${LD}/${SLUG}.log.9`),
     'a generation past the policy is pruned when the policy is applied');
  ok(existsSync(`${LD}/not-ours.log.4`),
     '...and a file this container did not write is left alone, however old');
  ok(existsSync(`${LD}/${SLUG}.log`),
     '...as is the live one, which this session is still writing to');

  // Through the button, because that is the whole point of it: lowering the
  // number CROPS, and a number field fires `change` on its way through every
  // value the keyboard passes, so typing 30 over 300 would have pruned at 3.
  writeFileSync(`${LD}/docker.log.2`, 'x'.repeat(64));
  const week = Date.now() / 1000 - 7 * 86400;
  utimesSync(`${LD}/docker.log.2`, week, week);
  // The control graduated from the gear to the Settings tab with everything
  // controller-scoped (docs/nodes.md §13); the gear keeps this browser's
  // items and the door.
  await page.evaluate(() => toggleUiMenu(true));
  await page.waitForSelector('#uiProfile');
  ok(await page.evaluate(() => !document.querySelector('#uiMenu #logApply')),
     'the gear holds appearance and a door, not the log policy');
  // The door to the controller's settings is the Settings group on the
  // rail; the gear's door is the account's own Profile tab.
  await page.click('#uiProfile');
  await page.waitForSelector('.profiletab .setrow', { timeout: 15000 });
  ok(true, "the gear's door opens the account's Profile page");
  // Its first section is Controller (Perch); Logs is picked from its list.
  await page.evaluate(() => railGo('controller'));
  await page.waitForSelector('.settingstab .snav [data-spick="logs"]', { timeout: 15000 });
  await splitPick(page, 'logs');
  await page.waitForSelector('.settingstab #logApply');
  ok(await page.$eval('.settingstab #logApply', b => b.disabled), 'Apply sleeps while the days are as saved');
  await page.fill('.settingstab #logDays', '3');
  ok(!await page.$eval('.settingstab #logApply', b => b.disabled), '...and wakes once they are changed');
  await page.click('.settingstab #logApply');
  await page.waitForFunction(() => document.querySelector('#logApply')?.textContent.trim() === 'Apply' && !('logDays' in (settingsDraft || {})),
                             { timeout: 10000 });
  // The crop is the server's, in the request Apply sent: looked for until
  // it is done, since the button reads Apply again a moment before.
  await until(() => !existsSync(`${LD}/docker.log.2`), 10000);
  ok(!existsSync(`${LD}/docker.log.2`),
     'Apply crops what the new number already excludes, then and there');
  // ...the 3 saved and read back first: 30 typed over a page still holding
  // 30 as saved changes nothing, and Apply rightly sleeps.
  await page.waitForFunction(() => String(state?.logs?.days) === '3', null, { timeout: 10000 }).catch(() => {});
  await page.fill('.settingstab #logDays', '30');
  await page.click('.settingstab #logApply');
  await page.waitForFunction(() => document.querySelector('#logApply')?.textContent.trim() === 'Apply' && !('logDays' in (settingsDraft || {})),
                             { timeout: 10000 });
  // The status answer follows the setting within a poll, not the instant
  // Apply re-enables: asked until it says so.
  await page.waitForFunction(async () => (await (await fetch('/api/status')).json()).logs?.days === 30,
                             null, { timeout: 10000, polling: 500 });
  ok(true, '...and raising it again is just a setting, with nothing to crop');
  await page.evaluate(() => { const t = tabs.find(x => x.kind === 'settings');
                              if (t) hideTab(t.id); });

  const bad = await api('/api/logs', { action: 'days', days: 'soon' });
  ok(bad.status === 400 && /number/.test(bad.body.error || ''),
     'a policy that is not a number is refused rather than defaulted');

  const cleared = await api('/api/logs', { action: 'clear' });
  ok(cleared.body.removed === 1 && !existsSync(`${LD}/${SLUG}.log.1`)
     && existsSync(`${LD}/${SLUG}.log`) && existsSync(`${LD}/not-ours.log.4`),
     'Clear takes the kept generations and nothing else');

  // Downloads are links, because a browser saves a link and this is megabytes
  // of plain text rather than something to paginate into a view.
  const dl = await page.evaluate(async () => {
    const r = await fetch('/logs/download?what=session');
    return { status: r.status, cd: r.headers.get('content-disposition'),
             body: await r.text() };
  });
  ok(dl.status === 200 && new RegExp(`===== ${SLUG}\\.log =====`).test(dl.body)
     && /===== docker\.log =====/.test(dl.body),
     'the session download is every stream of this boot in one file');
  ok((dl.cd || '').includes(`attachment; filename="${SLUG}-session.log"`),
     '...offered as a download rather than rendered into the tab');
  const arc = await page.evaluate(async () => {
    const r = await fetch('/logs/download?what=archive');
    return { status: r.status, ct: r.headers.get('content-type'),
             len: (await r.arrayBuffer()).byteLength };
  });
  ok(arc.status === 200 && arc.ct === 'application/gzip' && arc.len > 0,
     'and the whole archive comes back as a tarball');
  // ...and the diagnostics, with what sessions reported about AerieOS in
  // them: a zip from a link beside the logs, the
  // report as diagnostics.json and each conversation a report carries as a
  // file of its own beside it.
  const dg = await page.evaluate(async () => {
    const r = await fetch('/logs/download?what=diag');
    const b = new Uint8Array(await r.arrayBuffer());
    let s = ''; for (let i = 0; i < b.length; i += 8192) s += String.fromCharCode(...b.subarray(i, i + 8192));
    return { status: r.status, ct: r.headers.get('content-type'),
             cd: r.headers.get('content-disposition'), zip: btoa(s),
             // The bug reports section's markup (the
             // download is where the reports it carries are), not the logs'.
             link: /<a class="btnish" href="\/logs\/download\?what=diag" download/.test(reportsSection())
               && !/what=diag/.test(logSection()) };
  });
  const inZip = JSON.parse(execFileSync('python3', ['-c', `
import base64, io, json, sys, zipfile
z = zipfile.ZipFile(io.BytesIO(base64.b64decode(sys.stdin.read())))
print(json.dumps({"names": z.namelist(), "diag": json.loads(z.read("diagnostics.json"))}))`], { input: dg.zip, encoding: 'utf8' }));
  ok(dg.status === 200 && dg.ct === 'application/zip' && new RegExp(`${SLUG}-diagnostics-\\d{8}-\\d{4}\\.zip`).test(dg.cd || '')
     && 'controller' in inZip.diag && Array.isArray(inZip.diag.reports) && dg.link && inZip.diag.format === 1 && Object.keys(inZip.diag)[0] === 'format',
     `the diagnostics download beside them as a zip, diagnostics.json with its format first and the reports in it (${dg.cd}; ${inZip.names.join(', ')})`);
});

// The command pin and the project pin are different features that spent an
// afternoon sharing four names (/api/pin, _pin, PINS_FILE and setPinned), and
// nothing went red, because pinning a command had no test at all (bug #20).
// This is that test: the two write to their own files and neither can be
// reached through the other's endpoint.
const cmdPin = await api('/api/pin', { name: 'lx-free', pinned: true });
ok(cmdPin.status === 200 && (cmdPin.body.pinned || []).includes('lx-free'),
   'a command can be pinned');
ok(JSON.parse(readFileSync(`${DIR}/state/pinned-commands.json`, 'utf8')).includes('lx-free'),
   '...into pinned-commands.json, which is its own file');
ok(!Object.values(JSON.parse(readFileSync(`${DIR}/state/pinned-projects.json`, 'utf8'))).flat().includes('lx-free'),
   '...and not into the spaces one');
ok((await api('/api/pin', { name: 'alpha', pinned: true })).status === 400,
   'a space name is not a command, and the command pin says so');
ok((await api('/api/project-pin', { name: 'lx-free', pinned: true })).status === 400,
   '...and a command name is not a project');
// The bb commands left the panel: every one has its
// page, so a pin names a Linux or git command and a bb one is not a command.
ok((await api('/api/pin', { name: 'status', pinned: true })).status === 400,
   '...and a bb command is no longer one to pin');
await api('/api/pin', { name: 'lx-free', pinned: false });

// ---- a project on several nodes: one chooser, a part per node --------
// The press opens a chooser with each node under its name, what it has and
// how busy it is: Resume and New conversation where this account is signed
// in, that node's sign-in where it is not, and only the reason where a
// session cannot start. A pick opens the terminal on that node, named on
// the tab and stamped with that node's boot. Planted on the row, since the
// fixture has one node.
await section("a project on several nodes", async () => {
  // The poll held: the rows are planted, and a poll landing between the
  // plant and the read put the server's rows back, which have one node.
  await holdPoll(page);
  const plant = (patch) => page.evaluate(p2 => {
    state.agent_auth = { ...(state.agent_auth || {}), claude: { nodes: { n_ubu: { email: 'tester@example.com', plan: 'max' } } } };
    Object.assign(state.projects.find(x => x.name === 'alpha'), p2); drawProjects(state.projects); }, patch);
  await plant({ locked: false, session_at: 'ubu', session_node: 'n_ubu', session_why: '', held: '',
    last_claude: { id: 'abc123', when: Math.floor(Date.now() / 1000) - 7200 },
    session_nodes: [{ id: 'n_ubu', name: 'ubu', where: 'node', why: '', boot: 'b-ubu',
                      sample: { cpu_pct: 7, mem_mb: 8192, mem_used_mb: 2048 }, gpu: 'NVIDIA RTX A2000', tools: ['python'], agents: ['claude'] },
                    { id: 'n_new', name: 'fresh', where: 'node', why: '', boot: 'b-new', sample: {}, gpu: '', tools: [], agents: ['claude'] },
                    { id: 'n_rh', name: 'rh', where: 'refused', boot: '',
                      why: 'rh is offline. Sessions run on a node and nowhere else' }] });
  // Through the function the button calls: by this point in the file the
  // button's own state (the pins) is whatever the blocks above left, and
  // that is not what this block is about.
  // ...with no chooser already open on the row from a block above: a press
  // on a row whose chooser is open closes it, which is right, and not what
  // is under test.
  await page.evaluate(() => { resumeFor = null; openClaude('alpha'); });
  // Read in the one evaluation that waits for it: the card repaints, and a
  // read after a separate wait found the menu mid-rebuild.
  // One node at a time: a switch of the nodes' names,
  // the one the project works on picked, its facts on a quiet line, and a
  // line per agent there with its presses.
  const readMenu = () => page.waitForFunction(() => {
    const m = document.getElementById('resumemenu');
    if (!m || !m.querySelector('#rmNodeSel')) return null;
    return JSON.stringify({ nodes: [...m.querySelectorAll('#rmNodeSel option')].map(o => `${o.selected ? '*' : ''}${o.textContent.trim()}`),
      facts: m.querySelector('.rmfacts')?.textContent.trim() || '', state: m.querySelector('.rmstate')?.textContent.trim() || '',
      // The Start band's lines: a conversation to resume is a row of
      // the Resume band under it, read apart.
      lines: [...m.querySelectorAll('.rmline:not(.rmconv)')].map(l => `${[...l.querySelector('.rmwho').children].map(e => e.textContent.trim()).join(' ')}: ${
        [...l.querySelectorAll('button')].map(b => b.textContent.trim()).join('/')}`),
      titles: [...m.querySelectorAll('.rmtitle')].map(t => t.textContent.trim()),
      buttons: [...m.querySelectorAll('.rmline:not(.rmconv) button')].map(b => ({ text: b.textContent.trim(), node: b.dataset.node || b.dataset.nid,
        kind: b.dataset.r ? 'resume' : b.dataset.anew ? 'new' : b.dataset.asignin ? 'signin' : '?', dead: b.disabled })) });
  }, null, { timeout: 10000 }).then(h => h.jsonValue()).then(JSON.parse);
  const menu = await readMenu();
  ok(menu.nodes.join() === '*ubu,fresh,rh' && /^cpu 7%/.test(menu.facts) && /RTX A2000/.test(menu.facts),
     `pressing Start on a space with several nodes shows them in the node picker, its own node picked, with what that node has (${menu.nodes.join()}; ${menu.facts})`);
  ok(menu.buttons.map(b => `${b.kind}:${b.node}`).join() === 'new:n_ubu' && menu.buttons.every(b => !b.dead)
     && menu.lines[0] === 'Claude: New' && menu.titles.join() === 'Start,Resume',
     `...and a Start band with a line for Claude there, New where this account is signed in, and a Resume band under it (${menu.lines.join(' | ')}; ${menu.titles.join()})`);
  // Start is one line, the agents installed on the node picked a pulldown
  // and the picked one's press beside it; an agent
  // not installed there is not in it.
  const pull = await page.evaluate(async () => {
    const p = state.projects.find(x => x.name === 'alpha'), n = p.session_nodes.find(x => x.id === 'n_ubu');
    const was = n.agents; n.agents = ['claude', ...agentsLive().filter(a => a.id !== 'claude').slice(0, 1).map(a => a.id)];
    placeResumeMenu(); await new Promise(r => setTimeout(r, 200));
    const sel = document.querySelector('#resumemenu #rmAgentSel');
    const out = { opts: [...(sel?.options || [])].map(o => o.value), lines: document.querySelectorAll('#resumemenu .rmgroup:has(#rmAgentSel) .rmline').length };
    if (sel){ sel.value = out.opts[1]; sel.dispatchEvent(new Event('change')); await new Promise(r => setTimeout(r, 200)); }
    const b = document.querySelector('#resumemenu .rmgroup:has(#rmAgentSel) .rmline button');
    out.picked = document.querySelector('#resumemenu #rmAgentSel')?.value; out.press = b ? (b.dataset.anew || b.dataset.asignin || '') : '';
    out.all = agentsLive().map(a => a.id);
    n.agents = was; rmAgent = { project: '', agent: '' }; placeResumeMenu();
    return out;
  });
  ok(pull.opts.length === 2 && pull.opts[0] === 'claude' && pull.lines === 1 && pull.picked === pull.opts[1] && pull.press === pull.opts[1]
     && pull.all.length > 2,
     `Start is one line with the agents installed there as a pulldown, a pick turning its press to that agent's, and none that is not installed (${JSON.stringify(pull)})`);
  await page.selectOption('#rmNodeSel', 'n_new');
  const other = await readMenu();
  ok(other.nodes[1] === '*fresh' && other.lines[0] === 'Claude not signed in here: Sign in' && other.buttons[0].node === 'n_new',
     `...another node picked shows its own line: its sign-in where this account has none (${other.lines.join(' | ')})`);
  await page.selectOption('#rmNodeSel', 'n_rh');
  const gone = await readMenu();
  ok(/^rh is offline/.test(gone.state) && !gone.lines.length,
     `...and one where no session can start, only its reason (${gone.state})`);
  await page.selectOption('#rmNodeSel', 'n_ubu');
  // The last session here answered on Fable: Model under Start names it
  // on "Claude's default", read from the newest transcript.
  const slug = `${DIR}/ws/alpha`.replace(/\//g, '-');
  const tdir = `${DIR}/home/.claude/projects/${slug}`;
  mkdirSync(tdir, { recursive: true });
  writeFileSync(`${tdir}/aaaaaaaa-0000-4000-8000-000000000001.jsonl`,
    '{"type":"user","message":{"role":"user","content":"hi"}}\n'
    + '{"type":"assistant","message":{"model":"claude-fable-5-1","role":"assistant","content":[]}}\n');
  // What New starts on is under the agent's line
  // (the step of its own was a fourth press for two picks already
  // kept): Model and Effort, this account's for the space, with the last
  // session's model named on the default; New starts at once.
  await page.evaluate(() => { resumeModelNow = { project: '', model: '' }; placeResumeMenu(); });
  await page.waitForFunction(() => /last session: Fable/.test(document.querySelector('#resumemenu #rmStartModel option[value=""]')?.textContent || ''),
                             null, { timeout: 8000 });
  const step = await page.$eval('#resumemenu', m => ({
    models: [...m.querySelectorAll('#rmStartModel option')].map(o => o.value), efforts: [...m.querySelectorAll('#rmStartEffort option')].map(o => o.value),
    labels: [...m.querySelectorAll('.rmstarton label')].map(l => l.textContent.trim()), steps: !!m.querySelector('#rmModel, [data-start]') }));
  ok(step.models.includes('opus') && step.models.includes('fable') && step.efforts.includes('high')
     && step.labels.join() === 'Model,Effort' && !step.steps,
     `New's Model and Effort are under Start, naming the last session's model on the default, with no step of their own (${JSON.stringify(step)})`);
  // The chooser is the house dialog: over the dimmed page, centered as every
  // dialog is, its box titled, its lines field bands, Close its foot, held
  // where it opened while its picks change.
  const top1 = await page.evaluate(() => { const d = document.getElementById('rmModal');
    return d && !d.hidden ? Math.round(d.querySelector('.box').getBoundingClientRect().top) : null; });
  await page.selectOption('#rmStartModel', 'sonnet');
  await page.selectOption('#rmStartEffort', 'high');
  const dlg = await page.evaluate(() => { const d = document.getElementById('rmModal'), b = d?.querySelector(':scope > .box');
    const r = b?.getBoundingClientRect();
    return { up: !!d && !d.hidden, inIt: b?.id === 'resumemenu', dim: d ? getComputedStyle(d).backgroundColor : '',
             top: r ? Math.round(r.top) : null, h3: !!b?.querySelector(':scope > h3'), fields: b ? b.querySelectorAll(':scope > .field').length : 0,
             foot: !!b?.querySelector(':scope > .foot [data-rmclose]'), mid: r ? Math.round(r.top + r.height / 2) : null, vmid: Math.round(innerHeight / 2) }; });
  ok(dlg.up && dlg.inIt && !/^rgba\(0, 0, 0, 0\)$|^transparent$/.test(dlg.dim) && dlg.h3 && dlg.fields >= 2 && dlg.foot
     && Math.abs(dlg.mid - dlg.vmid) <= 2 && top1 !== null && Math.abs(dlg.top - top1) <= 2,
     `the chooser is the house dialog over the dimmed page, centered, titled, its lines fields and Close its foot, held where it opened as its picks change (${JSON.stringify({ ...dlg, top1 })})`);
  // A pick is this account's for the space as it is made, which the
  // launcher reads; a poll redrawing the card keeps it.
  await refreshUntil(page, () => { const y = (state?.projects || []).find(p => p.name === 'alpha')?.yours || {};
    return y.model === 'sonnet' && y.effort === 'high'; }, { timeout: 20000 });
  await page.evaluate(() => refresh());
  await page.waitForFunction(() => !refreshBusy && !!document.querySelector('#rmStartModel'), null, { timeout: 10000 }).catch(() => {});
  ok(await page.$eval('#rmStartModel', e => e.value) === 'sonnet' && await page.$eval('#rmStartEffort', e => e.value) === 'high',
     '...a pick is kept as this account\'s for the space as it is made, and a poll redrawing the card keeps it');
  await page.click('#resumemenu [data-anew][data-node="n_ubu"]');
  await page.waitForFunction(() => tabs.some(t => t.kind === 'term' && String(t.arg) === 'claude:alpha:n:n_ubu'), null, { timeout: 10000 });
  ok(true, '...and New opens the session at once, on them');
  await (await fetch(URL.replace(/\/$/, '') + '/api/prefs', { method: 'POST',
    headers: OWNER,
    body: JSON.stringify({ project: 'alpha', model: '', effort: '' }) })).json();
  rmSync(tdir, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
  // The row planted again in the same evaluation as the read: a poll that
  // was already on its way when the hold went on lands whenever it lands.
  const tab = await page.evaluate(() => {
    const t = tabs.find(t => t.kind === 'term' && String(t.arg) === 'claude:alpha:n:n_ubu');
    const p = state.projects.find(x => x.name === 'alpha');
    p.session_nodes = [{ id: 'n_ubu', name: 'ubu', where: 'node', why: '', boot: 'b-ubu', agents: ['claude'] }, { id: 'n_rh', name: 'rh', where: 'refused', boot: '' }];
    return { label: t.label, url: termArg(t.arg) }; });
  ok(tab.label === 'Claude: alpha (ubu)' && /:b:b-ubu$/.test(tab.url),
     `...and a pick opens the terminal on that node, named on the tab and stamped with that node's boot (${tab.label}; ${tab.url})`);
  // With this account's session running on one node, the press opens the
  // same chooser rather than jumping to the tab: Open tab and End session
  // for that node, and the other nodes still offered beside it.
  const live = JSON.parse(await (await page.waitForFunction(() => {
    state.projects.find(x => x.name === 'alpha').session_nodes = [
      { id: 'n_ubu', name: 'ubu', where: 'node', why: '', boot: 'b-ubu', agents: ['claude'] },
      { id: 'n_new', name: 'fresh', where: 'node', why: '', boot: 'b-new', agents: ['claude'] }];
    state.sessions = [...(state.sessions || []).filter(s => s.name !== myAgentSession('', 'alpha')),
                      { name: myAgentSession('', 'alpha'), node_id: 'n_ubu', attached: false }];
    resumeFor = null; openClaude('alpha');
    const m = document.getElementById('resumemenu');
    if (!m || !m.querySelector('[data-aend]')) return null;
    return JSON.stringify({ nodes: [...m.querySelectorAll('#rmNodeSel option')].map(o => `${o.selected ? '*' : ''}${o.textContent.trim()}`),
      line: [...(m.querySelector('.rmline.live .rmwho')?.children || [])].map(e => e.textContent.trim()).join(' '),
      fresh: [...m.querySelectorAll('.rmline:not(.live):not(.rmconv)')].map(l => `${l.querySelector('.rmwho b')?.textContent.trim()} ${l.querySelector('.rmsays')?.textContent.trim() || ''}:${
        [...l.querySelectorAll('button')].map(b => `${b.textContent.trim()}${b.dataset.slot ? '@' + b.dataset.slot : ''}`).join('/')}`),
      buttons: [...m.querySelectorAll('.rmline.live button')].map(b => `${b.textContent.trim()}:${b.dataset.node || b.dataset.nid || ''}`) });
  }, null, { timeout: 10000 })).jsonValue());
  ok(live.nodes.join() === '*ubu · yours running,fresh' && live.line === 'Claude running · on ubu' && live.buttons.join() === 'Open:n_ubu,Restart:n_ubu,End:n_ubu',
     `with a session running on one node the press opens the chooser on that node, marked in the picker: yours on top with Open, Restart and End, the other node still in it (${live.nodes.join()}; ${live.line}; ${live.buttons.join(' | ')})`);
  ok(live.fresh[0] === 'Claude as Claude 2:New@2',
     `...and Start's New beside it opens a second Claude session, in a slot of its own (R143: ${live.fresh.join(' | ')})`);
  // ...up to the project's cap: a slot past it is refused at the
  // terminal, whatever asks for it, saying how many it lets each person run.
  {
    const cap = async n => (await fetch(URL.replace(/\/$/, '') + '/api/prefs', { method: 'POST',
      headers: OWNER,
      body: JSON.stringify({ project: 'alpha', agent_slots: n }) })).json();
    const set = await cap(1);
    const over = await page.evaluate(async () => {
      const r = await fetch('/termws?arg=' + encodeURIComponent('claude:alpha:s:2'), { headers: { Accept: 'application/json' } });
      return { status: r.status, error: (await r.json().catch(() => ({}))).error || '' };
    });
    const bad = await cap(12);
    await cap(3);
    ok(set.agent_slots === 1 && over.status >= 400 && /lets each person run 1 Claude session at once/.test(over.error)
       && /agent_slots is 1 to 9/.test(bad.error || ''),
       `a slot past the space's cap is refused at its terminal, and the cap is 1 to 9 (${over.status} ${over.error.slice(0, 80)})`);
  }
  // Waited for, not slept through: the press asks (a dialog the harness
  // answers), then ends and drops the tab, and a fixed 300 ms was passed
  // by a loaded machine before the ask had been answered.
  const ended = await page.evaluate(async (ms) => {
    const real = endSession; let asked = null;
    window.endSession = async (name, node) => { asked = { name, node }; return { ok: true }; };
    const before = tabs.length;
    document.querySelector('#resumemenu [data-aend]').click();
    for (const t0 = Date.now(); Date.now() - t0 < ms && !(asked && tabs.length < before && !document.getElementById('resumemenu'));)
      await new Promise(r => setTimeout(r, 50));
    window.endSession = real;
    return { asked, dropped: before - tabs.length, open: !!document.getElementById('resumemenu'),
             tab: tabs.some(t => String(t.arg) === 'claude:alpha:n:n_ubu') };
  }, patience(5000));
  ok(/End your Claude session on alpha on ubu\?/.test(page.dialogs.at(-1) || '') && ended.asked?.node === 'n_ubu'
     && ended.asked?.name === await page.evaluate(() => myAgentSession('', 'alpha')) && ended.dropped === 1 && !ended.tab && !ended.open,
     `End session asks first, ends that node's session and drops its tab (${JSON.stringify(ended)})`);
  // Restart: the model and effort first, then the
  // question, and only then the session ended and started again. Asked
  // first and ended at once, it left a person picking a model with no
  // session running, and a start racing the end needed a second press.
  {
    await page.waitForFunction(() => {
      state.projects.find(x => x.name === 'alpha').session_nodes = [
        { id: 'n_ubu', name: 'ubu', where: 'node', why: '', boot: 'b-ubu', agents: ['claude'] }];
      state.sessions = [...(state.sessions || []).filter(s => s.name !== myAgentSession('', 'alpha')),
                        { name: myAgentSession('', 'alpha'), node_id: 'n_ubu', attached: false }];
      resumeFor = null; resumePick = null; openClaude('alpha');
      return !!document.querySelector('#resumemenu [data-arestart]');
    }, null, { timeout: 10000 });
    const d0 = page.dialogs.length;
    const first = await page.evaluate(async () => {
      window.bbRestartLog = [];
      window.realEnd = endSession; window.realStart = startAgent;
      window.endSession = async (name, node) => {
        bbRestartLog.push(['end', node]);
        state.sessions = (state.sessions || []).filter(s => s.name !== name);
        return { ok: true };
      };
      window.startAgent = (id, name, sid, node) => { bbRestartLog.push(['start', node]); resumePick = null; resumeFor = null; };
      document.querySelector('#resumemenu [data-arestart]').click();
      await new Promise(r => setTimeout(r, 300));
      const go = document.querySelector('#resumemenu [data-start]');
      return { label: go?.textContent.trim(), amber: !!go?.classList.contains('caution') && !go.classList.contains('danger'),
               model: !!document.querySelector('#rmModel'), log: [...bbRestartLog] };
    });
    ok(page.dialogs.length === d0 && first.label === 'Restart' && first.amber && first.model && first.log.length === 0,
       `Restart turns the menu to the model and effort first, its Restart in amber since it loses nothing, asking nothing and ending nothing yet (${JSON.stringify(first)})`);
    const done = await page.evaluate(async () => {
      document.querySelector('#resumemenu [data-start]').click();
      for (let i = 0; i < 50 && !bbRestartLog.some(x => x[0] === 'start'); i++) await new Promise(r => setTimeout(r, 100));
      window.endSession = realEnd; window.startAgent = realStart;
      return bbRestartLog;
    });
    ok(page.dialogs.length === d0 && JSON.stringify(done) === JSON.stringify([['end', 'n_ubu'], ['start', '']]),
       `...then its Restart ends the session and only then starts it again, with no second question: the step is the question (${JSON.stringify(done)}, ${page.dialogs.length - d0} asked)`);
    // A node that has not said the session ended within the server's half
    // minute is waited on, said on the step, and the restart then goes on
    // by itself: its agent takes the end at its next poll, a minute away
    // after its own update, and the page said to press Restart again.
    const waited = await page.evaluate(async () => {
      const realEnd = endSession, realStart = startAgent, realPost = postJSON;
      const log = [], said = [];
      let asks = 0;
      window.endSession = async () => ({ ok: true, gone: false, node: 'n_ubu', name: 'u_x~claude-alpha' });
      window.postJSON = async (path, body) => path === '/api/session' && body.action === 'gone'
        ? (log.push(['gone?', body.node, body.name]), { gone: ++asks >= 2 }) : realPost(path, body);
      window.startAgent = () => log.push(['start']);
      const why = await restartNow('alpha', { restart: { id: 'n_ubu', name: 'ubu', several: false } }, t => said.push(t));
      if (!why) startAgent();
      window.endSession = realEnd; window.startAgent = realStart; window.postJSON = realPost;
      return { why, log, said: said.filter(Boolean) };
    });
    ok(waited.why === '' && JSON.stringify(waited.log) === JSON.stringify([['gone?', 'n_ubu', 'u_x~claude-alpha'], ['gone?', 'n_ubu', 'u_x~claude-alpha'], ['start']])
       && /^Waiting for ubu to end it: its agent is busy or starting, \d+ seconds so far$/.test(waited.said[0] || ''),
       `...and a node slow to say the session ended is waited on, said on the step, the restart going on by itself (${JSON.stringify(waited).slice(0, 300)})`);
  }
  // On a phone the Restart step stays on the screen, its Restart included,
  // with the model's longest choice in the box and nothing in it reaching
  // past its edge. Drawn by resumePicker itself, from alpha's card.
  {
    const desk = page.viewportSize();
    // An XL phone, 449 wide: under 600 the two fields are one column.
    await page.setViewportSize({ width: 449, height: 900 });
    await page.evaluate(() => openProjectsTab());
    await atWidth(449);
    // alpha's card on show with its Claude button, which the menu is hosted by.
    await page.waitForFunction(() => [...document.querySelectorAll('.doc.on .projtab .pcard[data-row="alpha"] [data-c="alpha"]')]
      .some(x => x.offsetParent !== null), null, { timeout: 15000 }).catch(() => {});
    const fit = await page.evaluate(() => {
      // Drawn as the dialog's box, shown, as placeResumeMenu does.
      resumeFor = 'alpha';
      const slot = resumeHostNow();
      if (!slot) return { slot: false };
      resumeModelNow = { project: 'alpha', model: 'claude-opus-4-1-20250805' };
      resumePick = { project: 'alpha', node: 'n_ubu', restart: true };
      const m = document.createElement('div');
      m.className = 'box resumemenu'; m.id = 'resumemenu';
      slot.hidden = false;
      resumePicker(state.projects.find(x => x.name === 'alpha'), m, slot,
                   [{ id: 'n_ubu', name: 'ubu', where: 'node', why: '', agents: ['claude'] }], false);
      const go = m.querySelector('[data-start]');
      const far = Math.max(...[...m.querySelectorAll('*')].map(e => e.getBoundingClientRect().right));
      const out = { slot: true, menu: Math.round(m.getBoundingClientRect().right), go: Math.round(go?.getBoundingClientRect().right || 0),
                    far: Math.round(far), w: innerWidth, model: !!m.querySelector('#rmModel'),
                    longest: Math.max(...[...m.querySelectorAll('option')].map(o => o.textContent.length)) };
      closeResumeMenu();
      return out;
    });
    await page.setViewportSize(desk);
    await atWidth(desk.width);
    ok(fit.model && fit.menu > 0 && fit.far <= fit.menu && fit.menu <= fit.w && fit.go > 0 && fit.go <= fit.w,
       `on a phone the Restart step stays on the screen, its Restart too (${JSON.stringify(fit)})`);
    // ...and its Close, its backdrop and Escape each put it away.
    const away = {};
    for (const how of ['close', 'backdrop', 'escape']){
      await page.evaluate(() => { resumeFor = null; openClaude('alpha'); });
      await page.waitForFunction(() => !document.getElementById('rmModal')?.hidden && !!document.querySelector('#resumemenu [data-rmclose]'), null, { timeout: 10000 }).catch(() => {});
      if (how === 'close') await page.click('#resumemenu [data-rmclose]');
      // Inside the page: a press below its 800px is no press in Firefox.
      else if (how === 'backdrop') await page.mouse.click(4, desk.height - 40);
      else await page.keyboard.press('Escape');
      await page.waitForFunction(() => document.getElementById('rmModal')?.hidden && !document.getElementById('resumemenu'), null, { timeout: 5000 }).catch(() => {});
      away[how] = await page.evaluate(() => !!document.getElementById('rmModal')?.hidden && !document.getElementById('resumemenu') && resumeFor === null);
    }
    ok(Object.values(away).every(Boolean), `...and its Close, its backdrop and Escape each put it away (${JSON.stringify(away)})`);
  }
  // A project on one node: its chooser names that node with what it has,
  // as each of several gets.
  const one = await page.evaluate(() => {
    const p = state.projects.find(x => x.name === 'alpha');
    Object.assign(p, { session_nodes: [{ id: 'n_ubu', name: 'ubu', where: 'node', why: '', boot: 'b-ubu',
      sample: { cpu_pct: 7, mem_mb: 8192, mem_used_mb: 2048 }, gpu: 'NVIDIA RTX A2000', tools: [], agents: ['claude'] }] });
    resumeFor = 'alpha'; drawProjects(state.projects);
    return [...(document.getElementById('resumemenu')?.querySelectorAll('.rmhead') || [])].map(e =>
      `${e.querySelector('b')?.textContent.trim()} ${e.querySelector('.rmfacts')?.textContent.trim() || ''}`);
  });
  ok(/^ubu cpu 7%/.test(one[0] || '') && /RTX A2000/.test(one[0] || ''),
     `a space on one node gets that node's name and what it has in its chooser too (${one.join(' | ')})`);
  // Who is in a session on a project: one line per account per node, the
  // node in brackets, each with its own working or waiting dot.
  const who = await page.evaluate(() => {
    resumeFor = null;
    state.claude_with = { alpha: ['test', 'w.peer'] };
    state.claude_where = { alpha: [{ who: 'test', node: 'ubu', working: true }, { who: 'test', node: 'fresh', working: false },
                                   { who: 'w.peer', node: 'ubu', working: false }] };
    return [...new DOMParser().parseFromString(`<div>${sessionRows('alpha')}</div>`, 'text/html').querySelectorAll('.sessone')]
      .map(e => `${e.querySelector('.st').classList.contains('working') ? '*' : '-'}${e.textContent.trim()}`);
  });
  ok(who.join(' | ') === '-w.peer (ubu) | -test (you) (fresh) | *test (you) (ubu)',
     `a person with a session on two nodes is two lines, each naming its node and whether it is working there (${who.join(' | ')})`);
  // Your session behind what changed since it started says so on the
  // card, once for every node it is on; another person's is theirs.
  const behind = await page.evaluate(() => {
    state.claude_where = { alpha: [{ who: 'test', node: 'ubu', behind: ['beta added to its space since it started'] },
                                   { who: 'test', node: 'fresh', behind: ['beta added to its space since it started'] },
                                   { who: 'w.peer', node: 'ubu', behind: ['go installed on ubu since it started'] }] };
    const p = state.projects.find(x => x.name === 'alpha');
    const mine = projectNote(p);
    state.claude_where = { alpha: [{ who: 'w.peer', node: 'ubu', behind: ['go installed on ubu since it started'] }] };
    return { mine, theirs: projectNote(p) };
  });
  ok(behind.mine === '<div class="pnote warn">Restart your session to use what changed: beta added to its space since it started.</div>'
     && !/Restart/.test(behind.theirs),
     `a card says your session is behind what changed, once, and not another person's (${JSON.stringify(behind)})`);
  // Every note in a project's header is a band with its x (the operator, 29
  // Oct): a node removed from under it as the restart band is, put away for
  // this visit to the notebook and back once it is left and come back to;
  // the card keeps its plain line.
  const bands = await page.evaluate(() => {
    state.claude_where = {};
    // A project with no session of this account's, so its note is said.
    const p = { ...state.projects.find(x => x.name === 'alpha'), name: 'bandtest', held: '', locked_me: false, no_agent: '',
                session_why: 'node-2 was removed from the Nodes page. Pick another node in bandtest\'s settings, or enroll it again' };
    const has = h => /pband/.test(h) && /data-pnote-x/.test(h) && /was removed from the Nodes page/.test(h);
    pnoteOnShow('bandtest');
    const shown = projectNote(p, true), card = projectNote(p);
    pnotePutAway('bandtest', p.session_why);
    const away = projectNote(p, true);
    pnoteOnShow('bandtest');
    const sameVisit = projectNote(p, true);
    pnoteOnShow('');
    pnoteOnShow('bandtest');
    // An error is red, a wait yellow.
    const waiting = projectNote({ ...p, session_why: 'node-1 is reconnecting after the controller restarted', session_waiting: true }, true);
    return { band: has(shown), card: /pband/.test(card) ? 'band' : /pnote dim/.test(card) ? 'line' : card, away, sameVisit, back: has(projectNote(p, true)),
             red: /class="pnote bad pband"/.test(shown), yellow: /class="pnote warn pband"/.test(waiting) };
  });
  ok(bands.band && bands.card === 'line' && bands.away === '' && bands.sameVisit === '' && bands.back,
     `a note in the header is a band with its x, the card's a line; put away it stays away through the notebook's views and is back once the notebook is left (${JSON.stringify(bands)})`);
  ok(bands.red && bands.yellow, `...a node removed from under it is an error's band in red, a node reconnecting a warning's in yellow (${JSON.stringify(bands)})`);
  // A space's notes and facts are drawn once: its card and its notebook's
  // header carry the same lines (the header's notice a band), and every
  // facts line says a repository's branch and its id the same way.
  const once = await page.evaluate(() => {
    const p = { ...state.projects.find(x => x.name === 'alpha'), testing: { since: Date.now() / 1000 } };
    const lines = h => [...new DOMParser().parseFromString(`<div>${h}</div>`, 'text/html').querySelectorAll('.pnote:not(.pband)')].map(e => e.textContent.trim());
    const text = h => new DOMParser().parseFromString(`<div>${h}</div>`, 'text/html').body.textContent;
    const pid = h => new DOMParser().parseFromString(`<div>${h}</div>`, 'text/html').querySelector('.pid')?.title || '';
    return { card: lines(projNotes(p)), head: lines(projNotes(p, true)), facts: text(projFacts(p)), repo: text(repoFacts(p)),
             none: text(repoFacts({ ...p, git: null })), pidHead: pid(projFacts(p)), pidCard: pid(pidMark(projId(p))) };
  });
  ok(once.card.length >= 1 && once.card.join('|') === once.head.join('|') && once.card.some(l => /^tests running/.test(l)),
     `a space's card and its notebook's header draw the same notes (${JSON.stringify(once)})`);
  ok(once.repo && once.facts.includes(once.repo) && !/git:/.test(once.facts) && once.none === 'no git' && once.pidHead && once.pidHead === once.pidCard,
     `...and every facts line says the branch and the id the same way (${JSON.stringify(once)})`);
  await page.evaluate(() => { tabs = tabs.filter(t => !(t.kind === 'term' && String(t.arg).includes(':n:')));
    state.claude_where = {};
    state.sessions = (state.sessions || []).filter(s => s.name !== myAgentSession('', 'alpha')); drawPanes(); });
  await freePoll(page);
  page.errors = [];
});
// ---- a dialog that scrolls says so, and opens at its top -------------------
// On a short screen the project's settings dialog is taller than the room:
// its title and its buttons stay put with their hairlines while what is
// between them scrolls (no black fades), it still
// knows which edge has more (the classes a list's hairline follows); and
// closed and opened again it is back at its top, however far down it was.
await section("a dialog that scrolls says so, and opens at its top", async () => {
  await page.setViewportSize({ width: 420, height: 560 });
  const box = '#rnmodal > .box';
  const cls = () => page.$eval(box, b => ({ up: b.classList.contains('scrollup'), down: b.classList.contains('scrolldown'),
    top: b.scrollTop, room: b.scrollHeight - b.clientHeight, shadow: getComputedStyle(b).boxShadow,
    pinned: ['h3', '.foot'].map(q => getComputedStyle(b.querySelector(':scope > ' + q)).position).join() }));
  await page.evaluate(() => renameProject('alpha'));
  await page.waitForFunction(s => document.querySelector(s)?.classList.contains('scrolldown'), box, { timeout: 10000 });
  const a = await cls();
  ok(a.room > 50 && a.down && !a.up && a.top === 0 && a.pinned === 'sticky,sticky' && !/inset/.test(a.shadow),
     `a dialog taller than the screen opens at its top, its title and buttons pinned and nothing shaded (${JSON.stringify({ ...a, shadow: a.shadow.slice(0, 40) })})`);
  // ...and a list inside it that scrolls, the project's Reads, says so the
  // same way, on its own edges.
  await page.waitForFunction(() => document.getElementById('rnReads')?.classList.contains('scrolldown'), null, { timeout: 10000 });
  const reads = await page.$eval('#rnReads', l => ({ down: l.classList.contains('scrolldown'), up: l.classList.contains('scrollup'),
    room: l.scrollHeight - l.clientHeight, shadow: getComputedStyle(l).boxShadow }));
  await page.$eval('#rnReads', l => { l.scrollTop = l.scrollHeight; l.dispatchEvent(new Event('scroll')); });
  const readsEnd = await page.$eval('#rnReads', l => [l.classList.contains('scrollup'), l.classList.contains('scrolldown')]);
  ok(reads.room > 0 && reads.down && !reads.up && /inset/.test(reads.shadow) && readsEnd[0] && !readsEnd[1],
     `a list that scrolls, the space's Reads, draws a hairline on the edge with more past it, and the other at its end (${JSON.stringify({ ...reads, shadow: reads.shadow.slice(0, 30), end: readsEnd })})`);
  // To the end once the dialog has stopped growing: its
  // sections fill in after it opens (the Claude section's content is a
  // thousand pixels that land late), so a wait that succeeded at the first
  // height was read after the rest had arrived, with more below. Its height
  // held still across three polls first; then to the end and kept there,
  // the classes following on the next frame.
  await page.waitForFunction(sel => { const l = document.querySelector(sel);
    if (!l) return false;
    const h = l.scrollHeight, w = (window.__rnH = window.__rnH || []);
    w.push(h); if (w.length > 3) w.shift();
    return w.length === 3 && w.every(x => x === h); }, box, { timeout: 15000, polling: 250 }).catch(() => {});
  await page.waitForFunction(sel => { const l = document.querySelector(sel);
    if (!l) return false;
    l.scrollTop = l.scrollHeight; l.dispatchEvent(new Event('scroll'));
    return l.classList.contains('scrollup') && !l.classList.contains('scrolldown'); }, box, { timeout: 5000, polling: 200 }).catch(() => {});
  const b = await cls();
  ok(b.up && !b.down, `...scrolled to its end, it knows the top edge has more and the bottom none (${JSON.stringify({ up: b.up, down: b.down, top: b.top, room: b.room })})`);
  await page.evaluate(() => closeRename());
  await page.waitForFunction(() => document.getElementById('rnmodal').hasAttribute('hidden'), null, { timeout: 5000 });
  await page.evaluate(() => renameProject('alpha'));
  await page.waitForFunction(s => document.querySelector(s)?.classList.contains('scrolldown'), box, { timeout: 10000 });
  await quiet(200);   // time for it to have gone back to where it was left
  const c = await cls();
  ok(c.top === 0 && !c.up, `...and opened again it is back at its top, not where it was left (${c.top})`);
  await page.evaluate(() => closeRename());
  await page.setViewportSize({ width: 1280, height: 900 });
});
// A reload reads the page the address names beside the status read
// (it showed the boot's placeholder, then the page's own
// while only then asking for its data): its reads start before the status
// read has answered, and each is asked once.
// Where each of these reads was asked from, said when one is asked twice.
await page.addInitScript(() => {
  const real = window.fetch; window.__asks = [];
  window.fetch = function(u){ window.__asks.push(`${String(u)} <- ${(new Error().stack || '').split('\n').slice(2, 5).map(l => l.trim()).join(' < ')}`);
    return real.apply(this, arguments); };
});
for (const [addr, reads] of [['#/people/users', ['/api/users', '/api/roles']],
                             ['#/projects/alpha', ['/api/roadmap?project=alpha', '/api/memory?project=alpha', '/api/brief?project=alpha']]]){
  await page.goto(URL.replace(/\/$/, '') + '/' + addr); await ready(page);
  const at = await page.waitForFunction(a => location.hash.startsWith(a) && location.hash, addr, { timeout: 10000 })
    .then(h => h.jsonValue()).catch(() => page.evaluate(() => location.hash));
  const seen = []; let statusAt = Infinity;
  // Only the reloaded page's own: the page before it may still be reading
  // what its own open asked for when the reload starts.
  let docAt = Infinity;
  // ...and the status read the one that page asked for, by its request.
  let statusReq = null;
  const onReq = r => { if (r.resourceType() === 'document'){ docAt = Date.now(); return; }
    if (Date.now() < docAt) return;
    const u = new globalThis.URL(r.url());
    if (u.pathname === '/api/status' && !statusReq) statusReq = r;
    seen.push({ path: u.pathname + u.search, at: Date.now() }); };
  const onRes = r => { if (r.request() === statusReq && statusAt === Infinity) statusAt = Date.now(); };
  // The page before it quiet first: what its own open asked for is its own.
  await settled(page, { quiet: 400, cap: 8000 });
  page.on('request', onReq); page.on('response', onRes);
  await page.reload(); await ready(page);
  // Each read asked for, then the page's requests at rest and nothing new
  // asked: a second ask of one would be among them.
  await until(() => reads.every(u => seen.some(x => x.path === u)), 15000);
  await settled(page, { quiet: 500, cap: 8000 });
  page.off('request', onReq); page.off('response', onRes);
  const got = reads.map(u => ({ u, n: seen.filter(x => x.path === u).length, early: seen.some(x => x.path === u && x.at <= statusAt) }));
  const twice = got.filter(g => g.n > 1).map(g => g.u);
  if (twice.length) console.log((await page.evaluate(us => window.__asks.filter(a => us.some(u => a.startsWith(u + ' '))), twice)).join('\n'));
  ok(got.every(g => g.n === 1 && g.early),
     `a reload at ${addr} asks for the page's own data beside the status read, once each (at ${at}; ${got.map(g => `${g.u.replace(/\?.*/, '')} ${g.n}x${g.early ? ' early' : ' late'}`).join(', ')}${
       // The address not taken: what the page asked on the way, and where it is, for a failure under load.
       String(at).startsWith(addr) ? '' : `; asked: ${JSON.stringify(page.dialogs.slice(-2))}; now ${await page.evaluate(() => `${location.hash} ${tabOf(panes[0])?.kind}`)}`})`);
}
await done(browser);
