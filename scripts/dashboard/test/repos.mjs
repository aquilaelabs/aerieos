// Projects first: a project made with a name alone through
// /api/repos, repositories moved into it and back out, a repository made
// into it with the create dialog, renamed, refused where it should be, and
// deleted only once it is empty. What goes by the project: a project that
// read one of its repositories reads the project, and so every repository
// in it; a dial set through one repository is the project's. The card's
// front and back, the trash naming the project, and Put back asking where
// when the project is gone.
import { ok, done, DIR, URL, launch, newPage, ready, quiet, sleep, OWNER as ADMIN, section } from './lib.mjs';
import { readFileSync, writeFileSync } from 'node:fs';

const base = URL.replace(/\/$/, '');
const post = async (path, body) => {
  const r = await fetch(base + path, { method: 'POST', headers: ADMIN, body: JSON.stringify(body) });
  return { status: r.status, ...(await r.json().catch(() => ({}))) };
};
const status = async () => (await fetch(base + '/api/status', { headers: ADMIN })).json();
const prefsFile = () => { try { return JSON.parse(readFileSync(`${DIR}/state/claude-prefs.json`, 'utf8')).projects || {}; } catch { return {}; } };
const reposFile = () => { try { return JSON.parse(readFileSync(`${DIR}/state/project-repos.json`, 'utf8')).projects || {}; } catch { return {}; } };

// Every repository is in a project of its own to begin with.
const st0 = await status();
const home = name => Object.entries(st0.repos || {}).find(([, r]) => r.members.includes(name))?.[0];
ok(['alpha', 'beta', 'gamma', 'ep.silon'].every(home),
   `every repository is in a space from the start (${JSON.stringify(Object.fromEntries(Object.entries(st0.repos || {}).map(([k, r]) => [k, r.members])))})`);
const gammaWas = home('gamma'), epWas = home('ep.silon');

// beta reads ep.silon to begin with.
const was = await post('/api/prefs', { project: 'beta', reads: ['ep.silon'] });
ok(was.status === 200, `beta reads ep.silon to begin with (${was.status} ${was.error || ''})`);

// Refused: no name, an action that is none of them.
const blank = await post('/api/repos', { action: 'create', name: ' ?! ' });
ok(blank.status === 400 && /letter or digit/.test(blank.error || ''), `a space's name needs a letter or digit (${blank.error})`);
const bad = await post('/api/repos', { action: 'shuffle' });
ok(bad.status === 400 && /create, rename, move, move-check, delete or owned/.test(bad.error || ''), `an action that is none of them is refused (${bad.error})`);

// Made with a name alone, spaces and punctuation kept, and nothing in it.
const m = await post('/api/repos', { action: 'create', name: 'Shop & Co' });
ok(m.status === 200 && m.ok && m.name === 'Shop & Co' && /^P\d+$/.test(m.id || '') && JSON.stringify(reposFile()[m.key]?.members) === '[]',
   `a space is made with its name as typed and no repository in it (${JSON.stringify(m)})`);
const key = m.key;
const twin = await post('/api/repos', { action: 'create', name: 'shop & co' });
ok(twin.status === 400 && /already a space's name/.test(twin.error || ''), `a second space of that name is refused (${twin.error})`);

// gamma and then ep.silon moved into it. A repository's git host link is its
// own (its remote, token, deploy key and forge): a move leaves it as it was.
const gitOf = async n => { const p = ((await status()).projects || []).find(x => x.name === n) || {};
  return JSON.stringify(['git', 'linked', 'forge', 'forge_host', 'has_token', 'push', 'push_how'].map(k => p[k] ?? null)); };
const gitBefore = await gitOf('gamma');
const g = await post('/api/repos', { action: 'move', name: 'gamma', to: key });
ok(await gitOf('gamma') === gitBefore, `a moved repository keeps its git host link as it was (${gitBefore})`);
ok(g.status === 200 && g.was === gammaWas && g.project === 'Shop & Co', `gamma moves into Shop & Co (${JSON.stringify(g)})`);
const epGit = await gitOf('ep.silon');
const e = await post('/api/repos', { action: 'move', name: 'ep.silon', to: key });
ok(await gitOf('ep.silon') === epGit, `...ep.silon's too, a repository with a branch (${epGit})`);
ok(e.status === 200 && JSON.stringify(reposFile()[key]?.members) === '["gamma","ep.silon"]',
   `...and ep.silon, after it (${JSON.stringify(reposFile()[key])})`);
// A read goes by the project: beta read the project
// ep.silon was in, and still reads that one, not the repository it moved.
const betaReads = () => prefsFile()[home('beta')]?.reads;     // a project's setting, on its key
ok(JSON.stringify(betaReads()) === JSON.stringify([epWas]), `beta still reads the space it was granted (${JSON.stringify(betaReads())})`);
const again = await post('/api/repos', { action: 'move', name: 'gamma', to: key });
ok(again.status === 400 && /already in Shop & Co/.test(again.error || ''), `a repository is not moved where it is (${again.error})`);
// delta is locked in the fixture: it does not move, saying why.
const held = await post('/api/repos', { action: 'move', name: 'delta', to: key });
ok(held.status === 403 && /lock/i.test(held.error || ''), `a locked space's repository does not move (${held.status} ${held.error})`);

// A project with a repository in it is not deleted.
const full = await post('/api/repos', { action: 'delete', key });
ok(full.status === 409 && /move or delete its repositories first/.test(full.error || ''), `a space with repositories in it is not deleted (${full.error})`);

// A repository made into it, with the dialog's own request.
const made = await post('/api/create', { name: 'shopweb', mode: 'init', project: key });
ok(made.status === 200 && JSON.stringify(reposFile()[key]?.members) === '["gamma","ep.silon","shopweb"]',
   `Add repository makes one inside the space (${made.status} ${made.error || ''} ${JSON.stringify(reposFile()[key])})`);

const browser = await launch();
await section("The old address still opens the page, which says its own address", async () => {
  const page = await newPage(browser, { viewport: { width: 1280, height: 900 } });
  await page.goto(URL + '#/projects');
  await ready(page);
  await page.evaluate(() => refresh());
  const card = `.pcard[data-pkey="${key}"]`;
  await page.waitForSelector(card, { timeout: 15000 });
  // The old address still opens the page, which says its own address.
  await page.waitForFunction(() => location.hash === '#/spaces', null, { timeout: 10000 }).catch(() => {});
  ok(await page.evaluate(() => location.hash) === '#/spaces', `#/projects opens the Spaces page, whose address is #/spaces (${await page.evaluate(() => location.hash)})`);
  const front = await page.$eval(card, c => ({
    name: c.querySelector('.pcfront .pcname .name')?.textContent.trim(),
    repos: [...c.querySelectorAll('.pcfront .pcrepo > .namelink')].map(b => b.textContent.trim()),
    start: c.querySelector('.pcfront [data-c]')?.dataset.c,
    acts: [...c.querySelectorAll('.pcfront .pcacts > button')].map(b => b.textContent.trim()),
    menu: c.querySelectorAll('[data-pmore]').length, backInert: c.querySelector('.pcback').inert }));
  ok(front.name === 'Shop & Co' && JSON.stringify(front.repos) === '["gamma","ep.silon","shopweb"]'
     && (front.start ?? 'gamma') === 'gamma' && front.acts.includes('Add repository') && front.acts.includes('Edit')
     && front.menu === 0 && front.backInert,
     `the card's front: its name, its repositories, Start on its first, Add repository and Edit, no menu (${JSON.stringify(front)})`);
  // The projects they left stay, empty, until somebody deletes them.
  const left = await page.$eval(`.pcard[data-pkey="${gammaWas}"]`, c => ({ repos: c.querySelectorAll('.pcfront .pcrepo').length,
    empty: /no repository: a session here builds containers and VMs/.test(c.querySelector('.pcfront').textContent) }));
  ok(left.repos === 0 && left.empty, `the space gamma left is empty, and says so (${JSON.stringify(left)})`);
  // A press on the card itself opens nothing.
  const tabs = await page.evaluate(() => tabs.length);
  await page.click(`${card} .pcfront .pcfacts`);
  ok(await page.evaluate(() => tabs.length) === tabs, 'a press on the card opens nothing');
  // Edit turns it over at the size it was.
  const h0 = await page.$eval(card, c => c.getBoundingClientRect().height);
  const pressed = Date.now();
  await page.click(`${card} .pcfront [data-pedit]`);
  await page.waitForSelector(`${card}.flipped`, { timeout: 3000 });
  // Measured with the turn over: neither face still on its tween.
  await page.waitForFunction(c => { const el = document.querySelector(c);
    return !!el && el.classList.contains('flipped') && ![...el.querySelectorAll(':scope > .pcface')].some(f => f.getAnimations().length); }, card, { timeout: 10000 }).catch(() => {});
  // ...and the grid's own redraw behind it: flipCard may draw the cards
  // again 450 ms after a turn, on a timer nothing on the page shows. A
  // clock: what is left of that half second since the press.
  await sleep(Math.max(0, 500 - (Date.now() - pressed)));
  const back = await page.$eval(card, c => ({
    h: c.getBoundingClientRect().height, frontInert: c.querySelector('.pcfront').inert,
    rows: [...c.querySelectorAll('.pcback .pcrepo')].map(r => [r.querySelector('.name')?.textContent.trim(),
      ...[...r.querySelectorAll('button')].map(b => Object.keys(b.dataset).find(k => k !== 'danger'))]),
    foot: [...c.querySelectorAll('.pcback .pcacts > button')].map(b => b.getAttribute('aria-label')),
    lines: new Set([...c.querySelectorAll('.pcback .pcacts > button')].map(b => Math.round(b.getBoundingClientRect().top))).size,
    frontLines: new Set([...c.querySelectorAll('.pcfront .pcacts > button')].map(b => Math.round(b.getBoundingClientRect().top))).size,
    rename: !!c.querySelector('.pcback .pcname [data-prn]'),
    // Settings at the back's top right, out of its foot.
    gear: c.querySelector('.pcback [data-rn]:not(.pcacts *)')?.getAttribute('aria-label') || '' }));
  ok(Math.abs(back.h - h0) < 1 && back.frontInert, `Edit turns the card over at its size (${h0} then ${back.h})`);
  ok(back.rows.length === 3 && back.rows.every(r => ['rrn', 'rmove', 'del'].every(k => r.includes(k))) && back.rename,
     `each repository on the back has rename, move and delete, and the space's name its pencil (${JSON.stringify(back.rows)})`);
  ok(['Color', 'Group', 'Report bug'].every(w => back.foot.includes(w)) && back.foot.at(-1) === 'Back to the front' && back.lines === 1 && back.frontLines === 1
     && !back.foot.includes('Delete space') && !back.foot.includes('Settings') && back.gear === 'Settings',
     `each face's buttons are one line, the back's the space's controls as icons with Back last and Settings at its top, Delete space only for an empty one (${JSON.stringify(back)})`);
  // Report bug asks which repository, the first picked.
  await page.click(`${card} .pcback [data-bug]`);
  await page.waitForSelector('#reportModal:not([hidden])', { timeout: 3000 });
  const rep = await page.evaluate(() => ({ shown: !$('reportRepoField').hidden, picked: $('reportRepo').value,
    all: [...$('reportRepo').options].map(o => o.value) }));
  ok(rep.shown && rep.picked === 'gamma' && rep.all.length === 3, `Report bug picks a repository, the first by default (${JSON.stringify(rep)})`);
  await page.evaluate(() => { $('reportModal').hidden = true; });
  // A poll that changes the page leaves a rename box alone, with what was typed
  // in it (each rename on a card's back was thrown out).
  await page.click(`${card} .pcback [data-prn]`);
  await page.waitForSelector(`${card} .askline input`, { timeout: 3000 });
  await page.fill(`${card} .askline input`, 'half typed');
  await page.evaluate(() => {
    const was = state.projects[0].branch;
    state.projects[0].branch = 'a-branch-the-poll-found';
    drawProjects(state.projects);
    state.projects[0].branch = was;
  });
  // The redraw is made: this is the time in which it could have taken the box.
  await quiet(300);
  const stayed = await page.$eval(`${card} .askline input`, i => i.value).catch(() => null);
  ok(stayed === 'half typed', `a redraw leaves a rename box open with what was typed in it (${stayed})`);
  await page.press(`${card} .askline input`, 'Escape');
  await page.waitForFunction(c => !document.querySelector(`${c} .askline`), card, { timeout: 3000 });
  // Renamed, the card takes its new name and its new place at once, from
  // the answer and not the next read (held back here), sliding there with
  // the page scrolled to keep it in sight on a phone.
  await page.setViewportSize({ width: 393, height: 700 });
  // Laid out at the phone's width: the breakpoint's listeners run before a frame's callbacks, and what they move has landed.
  await page.waitForFunction(() => innerWidth === 393, null, { timeout: 10000 });
  await page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))));
  await page.waitForFunction(() => !document.getAnimations().some(a => a.playState === 'running'
    && Number.isFinite(a.effect?.getComputedTiming().endTime)), null, { timeout: 10000 }).catch(() => {});
  let held = 0;
  // The delay is the case: the next read of the status is held back past the rename's own answer.
  await page.route('**/api/status*', async r => { held++; await new Promise(z => setTimeout(z, 6000)); r.continue().catch(() => {}); });
  const renameTo = async to => {
    // What the pencil's press went down on is kept, for the wait's own
    // question should the box never come.
    await page.evaluate(c => { window.__prn = { card: c, down: 'no press seen' };
      addEventListener('pointerdown', e => { window.__prn.down = `${e.target.closest?.('[data-prn]') ? 'the pencil' : (e.target.className?.toString() || e.target.tagName).slice(0, 50)} at ${Math.round(e.clientX)},${Math.round(e.clientY)}`; },
                       { capture: true, once: true }); }, card);
    await page.click(`${card} .pcback [data-prn]`);
    await page.waitForSelector(`${card} .askline input`, { timeout: 3000,
      tell: () => { const c = document.querySelector(window.__prn.card), b = c?.querySelector('.pcback [data-prn]')?.getBoundingClientRect();
        return { down: window.__prn.down, pencil: b ? `${Math.round(b.left + b.width / 2)},${Math.round(b.top + b.height / 2)}` : 'gone',
                 boxes: [...document.querySelectorAll('.askline')].map(x => `${x.isConnected ? 'in' : 'out of'} the page under ${x.previousElementSibling?.className || 'nothing'}`),
                 flipped: c?.classList.contains('flipped'), moving: c?.getAnimations({ subtree: true }).length, turned: [...pjEditing], held: projHeld.size, poll: !!refreshBusy }; } });
    await page.fill(`${card} .askline input`, to);
    await page.press(`${card} .askline input`, 'Enter');
  };
  // Each slide a card starts is counted as it starts: sampled once, a slide
  // WebKit had not begun or had ended read as none.
  await page.evaluate(() => { window.__slid = 0;
    if (!window.__slideCounted){ const was = Element.prototype.animate;
      Element.prototype.animate = function(k, o){ try { if (this.classList?.contains('pcard') && /translate/.test(JSON.stringify(k))) window.__slid++; } catch {} return was.call(this, k, o); };
      window.__slideCounted = true; } });
  await renameTo('zz Shop & Co');
  await page.waitForFunction(c => document.querySelector(`${c} .pcfront .pcname .name`)?.textContent === 'zz Shop & Co', card, { timeout: 3000 }).catch(() => {});
  await page.waitForFunction(() => window.__slid > 0, null, { timeout: 5000 }).catch(() => {});
  const moved = await page.$eval(card, c => ({ name: c.querySelector('.pcfront .pcname .name')?.textContent, flipped: c.classList.contains('flipped'),
    last: [...c.parentElement.children].pop() === c,
    sliding: window.__slid > 0 }));
  // Its slide over, since while it slides it is drawn where it left, and the page come to it where it landed.
  await page.waitForFunction(c => { const el = document.querySelector(c);
    if (!el || el.getAnimations().length) return false;
    const r = el.getBoundingClientRect(), d = el.closest('.doc').getBoundingClientRect(); return r.top < d.bottom && r.bottom > d.top; }, card, { timeout: 10000 }).catch(() => {});
  const seen = await page.$eval(card, c => { const r = c.getBoundingClientRect(), d = c.closest('.doc').getBoundingClientRect();
    return r.top < d.bottom && r.bottom > d.top; });
  ok(moved.name === 'zz Shop & Co' && moved.flipped && moved.last && moved.sliding && seen,
     `a renamed space takes its name and its place at once, still turned over, the cards sliding there and the page scrolled with it (${JSON.stringify({ ...moved, seen, held })})`);
  await renameTo('Shop & Co');
  await page.waitForFunction(c => document.querySelector(`${c} .pcfront .pcname .name`)?.textContent === 'Shop & Co', card, { timeout: 3000 });
  await page.unroute('**/api/status*');
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.click(`${card} .pcback [data-pedit]`);
  await page.waitForFunction(c => !document.querySelector(c).classList.contains('flipped'), card, { timeout: 3000 });
  // A repository's own page names the project, its repositories a switch
  // with this one picked; its Start opens the project's one session.
  const head = await page.evaluate(() => { const d = document.createElement('div'); d.innerHTML = projectHeader({ arg: 'ep.silon' });
    return { name: d.querySelector('.pname')?.textContent.trim(), at: d.querySelector('[data-c]')?.dataset.c ?? 'gamma',
             sw: [...d.querySelectorAll('select[data-reposw] option')].map(o => o.textContent.trim() + (o.selected ? '*' : '')) }; });
  ok(head.name === 'Shop & Co' && head.at === 'gamma' && JSON.stringify(head.sw) === '["gamma","ep.silon*","shopweb"]',
     `a repository's page names its space, its repositories a pulldown with it picked, Start on the first (${JSON.stringify(head)})`);
  // Picking another opens that one's notebook (a
  // pulldown, a list that may be long).
  await page.evaluate(() => openNotebook('ep.silon'));
  await page.waitForSelector('.pane .bar.proj select[data-reposw]', { timeout: 15000 });
  const heights = await page.evaluate(() => { const h = e => e ? Math.round(e.getBoundingClientRect().height) : 0;
    return { sel: h(document.querySelector('.pane .bar.proj .phead>select[data-reposw]')), btn: h(document.querySelector('.pane .bar.proj .phead>button')) }; });
  ok(heights.sel && Math.abs(heights.sel - heights.btn) <= 1, `the pulldown is the height of the buttons beside it (${JSON.stringify(heights)})`);
  // On a phone the name, the pulldown and the actions keep one row
  // (with a longer name and Manage agent the menu's button
  // went to a line of its own, since a wrapping row breaks before anything
  // in it gives up width): the name and the pulldown give up theirs.
  const rows = [];
  for (const w of [344, 360, 393, 412, 440]){
    await page.setViewportSize({ width: w, height: 852 });
    rows.push(await page.evaluate(w => {
      const h = document.querySelector('.pane .bar.proj .phead');
      const a = h.querySelector(':scope > button:not([data-s])');
      const was = a?.textContent;
      if (a) a.textContent = 'Manage agent';
      const row = [...h.querySelectorAll(':scope > .pname, :scope > select.prepos, :scope > button, :scope > .more')].filter(e => e.offsetWidth);
      const mid = row.map(e => { const r = e.getBoundingClientRect(); return Math.round(r.top + r.height / 2); });
      const said = { w, n: row.length, oneRow: Math.max(...mid) - Math.min(...mid) <= 2,
        inside: row.every(e => e.getBoundingClientRect().right <= innerWidth + 0.5) && document.documentElement.scrollWidth <= innerWidth,
        apart: row.every((e, i) => !i || e.getBoundingClientRect().left >= row[i - 1].getBoundingClientRect().right + 4),
        whole: row.every(e => e.tagName !== 'BUTTON' || e.scrollWidth <= e.clientWidth + 1),
        pick: Math.round(h.querySelector(':scope > select.prepos').getBoundingClientRect().width) };
      if (a) a.textContent = was;
      return said;
    }, w));
  }
  await page.setViewportSize({ width: 1280, height: 900 });
  ok(rows.every(r => r.n >= 4 && r.oneRow && r.inside && r.apart && r.whole && r.pick >= 32),
     `on a phone the name, the pulldown, Manage agent, Shell and the menu keep one row at every width, no button cut and the pulldown never under a thumb's width (${JSON.stringify(rows.filter(r => !(r.oneRow && r.inside && r.apart && r.whole && r.pick >= 32)).length ? rows : rows.map(r => r.w + ':' + r.pick))})`);
  await page.selectOption('.pane .bar.proj select[data-reposw]', 'shopweb');
  await page.waitForFunction(() => tabOf(panes[0])?.kind === 'notebook' && tabOf(panes[0])?.arg === 'shopweb', null, { timeout: 10000 }).catch(() => {});
  ok(await page.evaluate(() => tabOf(panes[0])?.arg === 'shopweb'), "picking another repository in the pulldown opens its notebook");
  await page.evaluate(() => openProjectsTab());
  await page.waitForSelector(`${card} .pcfront`, { state: 'visible', timeout: 15000 });
  // Its other repositories' open items under one repository's own list.
  await page.evaluate(() => postJSON('/api/roadmap', { project: 'ep.silon', action: 'add', text: 'also-row from ep.silon' }));
  const also = await page.evaluate(async () => { const d = document.createElement('div'); document.body.append(d);
    await reposAlso(d, 'gamma', 'roadmap'); const out = { hidden: d.hidden, head: d.querySelector('.t')?.textContent.trim(),
      rows: [...d.querySelectorAll('.alsorow')].map(r => r.textContent.replace(/\s+/g, ' ').trim()) }; d.remove(); return out; });
  ok(!also.hidden && also.head === 'Also in Shop & Co' && also.rows.some(r => /^ep\.silon ?R\d+ ?also-row from ep\.silon$/.test(r)),
     `a repository's roadmap carries its space's other repositories' items (${JSON.stringify(also)})`);
  // Pinned, Home shows it once, by its name; the pin by the name says so.
  await page.evaluate(k => setProjectPinned(k, true), key);
  await page.waitForSelector(`${card} .pcfront .pcmark.on[data-pmark]`, { timeout: 5000 });
  const glance = await page.evaluate(() => { const d = document.createElement('div'); d.innerHTML = homeGlanceHtml();
    return [...d.querySelectorAll('.hproj .name')].map(b => b.textContent.trim()); });
  ok(glance.filter(n => n === 'Shop & Co').length === 1, `Home shows the space once, by its name (${JSON.stringify(glance)})`);
  await page.evaluate(k => setProjectPinned(k, false), key);
  await page.screenshot({ path: `${DIR}/repos-card.png` }).catch(() => {});
  await page.close();
});

// One session for the project, on its first repository.
const t = await fetch(base + '/termws?arg=' + encodeURIComponent('claude:ep.silon'), { headers: ADMIN });
const said = await t.text();
ok(t.status === 403 && /whose sessions start on gamma/.test(said),
   `a session on the space's second repository is refused, naming where it starts (${t.status} ${said.slice(0, 160)})`);

// A dial set through one repository is that repository's own override;
// from the project's door it is the project's, the default
// for every repository in it.
const dial = await post('/api/prefs', { project: 'ep.silon', devbuild: 'auto' });
ok(dial.status === 200 && prefsFile()['ep.silon']?.devbuild === 'auto' && (prefsFile()['ep.silon']?.overrides || []).includes('devbuild')
   && prefsFile()[key]?.devbuild !== 'auto',
   `a dial set from one repository's settings is that repository's override (${JSON.stringify({ repo: prefsFile()['ep.silon'], project: prefsFile()[key] })})`);
const lifted = await post('/api/prefs', { project: 'ep.silon', devbuild: 'inherit' });
ok(lifted.status === 200 && !(prefsFile()['ep.silon']?.overrides || []).includes('devbuild'),
   `...and inherit lifts it (${JSON.stringify(prefsFile()['ep.silon']?.overrides || {})})`);
const pdial = await post('/api/prefs', { project: 'ep.silon', scope: 'project', devbuild: 'auto' });
ok(pdial.status === 200 && prefsFile()[key]?.devbuild === 'auto' && !prefsFile()['ep.silon']?.devbuild,
   `a dial set from the space's door is the space's (${JSON.stringify(prefsFile()[key])})`);
await post('/api/prefs', { project: 'ep.silon', scope: 'project', devbuild: 'deny' });

// Renamed; not to another project's name.
const rn = await post('/api/repos', { action: 'rename', key, to: 'Shop' });
ok(rn.status === 200 && (await status()).repos[key]?.name === 'Shop', `the space is renamed (${JSON.stringify(rn)})`);
const clash = await post('/api/repos', { action: 'rename', key, to: (await status()).repos[gammaWas]?.name || 'gamma' });
ok(clash.status === 400 && /already a space's name/.test(clash.error || ''), `not to another space's name (${clash.error})`);

// The trash names the project; with the project gone, Put back asks where.
// A container built from it keeps running when it goes to the trash, given
// to no project, and its delete says so first.
const appsFile = `${DIR}/state/devapps.json`;
const apps = () => { try { return JSON.parse(readFileSync(appsFile, 'utf8')); } catch { return {}; } };
writeFileSync(appsFile, JSON.stringify({ ...apps(), shopweb: { main: { node: '' } } }));
const owned = await post('/api/repos', { action: 'owned', name: 'shopweb' });
ok(owned.status === 200 && JSON.stringify(owned.containers) === '["shopweb"]' && Array.isArray(owned.vms),
   `owned names what a delete would leave with no space (${JSON.stringify(owned)})`);
const tr = await post('/api/trash', { name: 'shopweb' });
ok(apps().shopweb?.main?.for === '' && apps().shopweb?.main?.was_for === 'shopweb' && JSON.stringify(tr.unassigned) === '["shopweb"]',
   `...and the trash gives its container to no space, remembering whose it was (${JSON.stringify(apps().shopweb)})`);
ok(tr.status === 200 && tr.project === 'Shop', `a repository to the trash says which space it was in (${JSON.stringify(tr)})`);
const bin = await (await fetch(base + '/api/trash', { headers: ADMIN })).json();
ok((bin.items || []).some(i => i.name === 'shopweb' && i.project === 'Shop'), 'the trash lists it with its space');
const b1 = await post('/api/repos', { action: 'move', name: 'gamma', to: gammaWas });
const b2 = await post('/api/repos', { action: 'move', name: 'ep.silon', to: epWas });
ok(b1.status === 200 && b2.status === 200, `both move back where they were (${b1.status} ${b1.error || ''} ${b2.status} ${b2.error || ''})`);
const gone = await post('/api/repos', { action: 'delete', key });
ok(gone.status === 200 && !(await status()).repos[key], `an empty space is deleted (${JSON.stringify(gone)})`);
// Before a move, what it changes: the nodes the
// project it leaves has and the one it goes to has not, the dev instances on
// them, offered to bring along, ticked; a move with them ticked adds them.
await section("Before a move, what it changes", async () => {
  const nid = (((await (await fetch(base + '/api/v1/nodes', { headers: ADMIN })).json()).nodes || []).find(n => n.kind === 'agent') || {}).id;
  const gammaNodes = prefsFile()[gammaWas]?.nodes || [];
  await post('/api/prefs', { project: 'gamma', nodes: [nid] });
  const p2 = await post('/api/repos', { action: 'create', name: 'Node check' });
  // Made on the install's one node; taken off it, as a space a person set so.
  await post('/api/prefs', { project: p2.key, scope: 'project', node: '', nodes: [] });
  const plan = await post('/api/repos', { action: 'move-check', name: 'gamma', to: p2.key });
  ok(plan.status === 200 && plan.nodes.some(n => n.id === nid && n.as === 'nodes' && n.have === false) && plan.to === 'Node check'
     && Array.isArray(plan.lose) && Array.isArray(plan.things),
     `move-check names the nodes the space it leaves has and the other has not (${JSON.stringify(plan.nodes)})`);
  const mv = await post('/api/repos', { action: 'move', name: 'gamma', to: p2.key, add_nodes: [nid, 'n_nosuch'] });
  ok(mv.status === 200 && JSON.stringify(mv.added) === JSON.stringify([nid]) && (prefsFile()[p2.key]?.nodes || []).includes(nid),
     `...a move with it ticked adds it to the space it goes to, and nothing the check did not offer (${JSON.stringify(mv.added)}, ${JSON.stringify(prefsFile()[p2.key]?.nodes)})`);
  // The dialog: a ticked box per node, the instances there, who loses it.
  const pg = await newPage(browser, { viewport: { width: 1280, height: 900 } });
  await pg.goto(URL); await ready(pg);
  const dlg = await pg.evaluate(async pl => {
    const got = moveConfirm(pl);
    // The dialog shown and its opening scale over.
    for (const end = Date.now() + 10000; Date.now() < end;){
      await new Promise(r => setTimeout(r, 50));
      const d = $('mvmodal');
      if (d && !d.hidden && !d.getAnimations({ subtree: true }).some(a => a.playState === 'running' && Number.isFinite(a.effect?.getComputedTiming().endTime))) break;
    }
    const m = $('mvmodal');
    const out = { title: $('mvTitle').textContent, boxes: [...m.querySelectorAll('[data-mvnode]')].map(i => [i.dataset.mvnode, i.checked]),
                  text: m.querySelector('.box').textContent.replace(/\s+/g, ' ') };
    // A container on a node it does not get, with that node unticked, is
    // ghosted and stays; ticked again, it may go. A VM there says so.
    const give = k => m.querySelector(`[data-mvgive="${k}"]`);
    out.before = [give('g|public').checked, give('g|public').disabled, give('o|own').checked, give('o|own').disabled];
    const node = m.querySelector('[data-mvnode="n_a"]');
    node.checked = false; node.dispatchEvent(new Event('change'));
    out.off = [give('g|public').checked, give('g|public').disabled, !m.querySelector('[data-mvvmwhy]').hidden];
    node.checked = true; node.dispatchEvent(new Event('change'));
    give('g|public').checked = true;
    $('mvGo').click();
    out.picked = await got;
    return out;
  }, { label: 'gamma', from: 'Old', to: 'New', nodes: [{ id: 'n_a', name: 'edge1', as: 'hosts', have: false, instances: ['gamma-public'] },
                                                      { id: 'n_b', name: 'vega', as: 'nodes', have: true, instances: [] }],
       things: [{ kind: 'container', key: 'g|public', name: 'gamma-public', node: 'n_a', node_name: 'edge1', reach: false, goes: true },
                { kind: 'container', key: 'o|own', name: 'old-db', node: 'n_b', node_name: 'vega', reach: true, goes: false },
                { kind: 'vm', key: 'gamma/box', name: 'box', node: 'n_a', node_name: 'edge1', reach: false, goes: true }],
       lose: ['w.peer'], busy: [], node_why: '' });
  ok(dlg.title === 'Move gamma to New?' && JSON.stringify(dlg.boxes) === '[["n_a",true]]' && /Add edge1 to New's nodes it hosts containers on/.test(dlg.text)
     && /gamma-public runs there/.test(dlg.text) && /w\.peer reaches it through Old alone/.test(dlg.text) && /vega: New has it already/.test(dlg.text)
     && /Make old-db New's/.test(dlg.text) && /VMs, which go with gamma/.test(dlg.text)
     && JSON.stringify(dlg.picked) === '{"nodes":["n_a"],"give":["g|public"]}',
     `the move asks first: every node of the old space, each to bring ticked, its containers to give over and its VMs, who loses it, and Move hands back the ticked ones (${dlg.text.slice(0, 200)})`);
  ok(JSON.stringify(dlg.before) === '[true,false,false,false]' && JSON.stringify(dlg.off) === '[false,true,true]',
     `a container on a node left behind is ghosted and stays, and a VM there says it cannot be reached (${JSON.stringify(dlg)})`);
  await pg.close();
  await post('/api/repos', { action: 'move', name: 'gamma', to: gammaWas });
  await post('/api/prefs', { project: 'gamma', nodes: gammaNodes });
  await post('/api/repos', { action: 'delete', key: p2.key });
});
const ask = await post('/api/trash-restore', { name: 'shopweb' });
ok(ask.status === 409 && ask.pick && /Shop, which is deleted/.test(ask.error || ''), `Put back asks where when its space is gone (${ask.error})`);
const back = await post('/api/trash-restore', { name: 'shopweb', project: gammaWas });
ok(back.status === 200 && reposFile()[gammaWas]?.members.includes('shopweb'), `...and puts it back into the space picked (${JSON.stringify(back)})`);
ok(!('for' in (apps().shopweb?.main || {})) && !('was_for' in (apps().shopweb?.main || {})) && JSON.stringify(back.reassigned) === '["shopweb"]',
   `Put back gives its container back to it (${JSON.stringify(apps().shopweb)})`);
await post('/api/trash', { name: 'shopweb' });

// Put back.
await post('/api/prefs', { project: 'beta', reads: [] });
await done(browser);
