// A page waiting on its data waits as itself: its template is
// laid out the way the page lands. Nothing held that, so a page whose layout
// moved kept the template of the one before it (Users
// waited as a table after it became a list beside a detail). Each page and
// notebook view here is drawn loaded, then put back to its template with its
// reads held, and the two outlines compared: the bar, the tiles, the status
// line, a list beside a detail and where its detail starts, a table, and the
// edges of the first floating card. At a desk and on a phone.
import { launch, newPage, ok, done, ready, sleep, URL } from './lib.mjs';

const PAGES = [
  ['home', '#/home', 'homeData = null; renderHomeInto(0)'],
  ['jobs', '#/jobs', 'jobsList = null; renderJobsInto(0)'],
  ['schedules', '#/jobs/schedules', 'schedData = null; renderSchedulesInto(0)'],
  ['nodes', '#/machines/nodes', 'nodesList = null; renderNodesInto(0)'],
  ['storage', '#/machines/storage', 'storageList = null; renderStorageInto(0)'],
  // Installed: its sections are the kinds with anything there, which
  // the fixture's node has one or two of; the template draws the four.
  ['installed', '#/machines/installed', 'inst = null; renderInstalledInto(0)', ['title:Coding agents', 'title:Toolchains', 'title:Tool packs', 'title:Skills', 'title:Services']],
  // Deploy is an undeployed node's alone, which is not known while it waits.
  // ...and its four sections are a deployed node's: the fixture's is not, so
  // the page draws one line and Deploy where the template, waiting for the
  // node a person mostly has, draws them.
  ['nginx', '#/machines/nginx', 'nginxList = null; renderNginxInto(0)',
   ['barSig', 'card', 'jump', 'title:Image', 'title:Hostnames', 'title:Routes', 'title:Certificates']],
  // This machine is a node's with a GPU or Claude Code row to show, which
  // is not known while it waits; on a phone, where it is drawn it is the one
  // open section, so the list's table is folded under it.
  // The Library: its five sections are always drawn, so the template
  // is the page. Its address is where #/build/toolchains and #/build/apps
  // land now, so those pages are not measured by address.
  ['library', '#/build/library', 'lib = null; renderLibraryInto(0)'],
  // The fixture's node never reported its images (known false), so the page
  // lands with no tiles; a node that has carries them, as the template does.
  ['emulator', '#/build/emulator', 'emu = null; renderEmulatorInto(0)', ['tiles']],
  ['phone', '#/build/phone', 'ph = null; renderPhoneInto(0)'],
  ['runner', '#/machines/runner', 'nodesList = null; renderRunnerInto(0)'],
  ['clusters', '#/containers/clusters', 'clustersData = null; renderClustersInto(0)'],
  ['users', '#/people/users', 'usersList = null; renderUsersInto(0)'],
  ['roles', '#/people/roles', 'rolesData = null; renderRolesInto(0)'],
  ['profile', '#/settings', 'profile = null; renderProfileInto(0)'],
  ['notices', '#/notifications', 'noticesData = null; renderNoticesInto(0)'],
  // Landed means the daemon answered: one that did not (a slow one, under
  // load) leaves the page honestly drawing its rows grayed with no tiles,
  // which is another page than the one its template stands in for.
  ['containers', '#/containers', 'dockerList = null; for (const k in dockerSeen) delete dockerSeen[k]; renderDockerInto(0)', [],
   '!!dockerList && !dmBlind()'],
  ['analysis', '#/projects/findings', 'findings = {loading: true}; renderFindingsInto(0)'],
];
// A notebook view's template is what a project not yet read shows: the view
// is drawn loaded on one project and waiting on another.
// Every view of the notebook (the Docker view waited
// as four tiles and a lone Containers, and lands as two and a bar).
const VIEWS = ['briefing', 'roadmap', 'bugs', 'git', 'tests', 'analysis', 'design', 'artifacts', 'docker', 'vms', 'signing',
               'wiki', 'sessions', 'permissions', 'settings'];
// Sections a view draws only from what the project holds: a red CI, a
// README, a Brief to keep.
// A phone opens one section of a view at a time, so the Git view's
// Branches table is folded under Changes on the page and not in its wait.
// A view the fixture fills past what a space mostly has, so its markup
// declares fewer: the waiting shape is the common one, not the fullest.
const MORE_TILES = { analysis: "the fixture's scan has a finding at every level, where a scan mostly has two or three" };
// The fixture's tracker holds under two bugs, so the Bugs view lands
// without its search; a tracker mostly holds more and waits with it.
// The fixture's node has no signing tool, so the Signing view heads itself
// with why above its sections; a node that signs has no such head, and the
// view waits without it. The fixture's repository has no remote, so the
// Git view lands without Fetch, Pull and Push; a repository mostly has one,
// and its row waits with them.
const VIEW_SKIP = { git: ['title:CI', 'title:README.md', 'phone:table', 'barSig'], briefing: ['title:Brief'], bugs: ['barSig'], signing: ['top'] };
const HELD = /\/api\/(?!status|layout|revs|presence)/;
// Reads held while a template is measured, then let go: a request held and
// never answered keeps one of the browser's six connections to the server,
// and once the six were spent every later page's reads queued behind them,
// the containers page waiting out each of its waits (91s of it, twice).
const hold = async (page, re = HELD) => {
  const held = [];
  await page.route(re, r => { held.push(r); });
  return async () => { await page.unroute(re); for (const r of held) await r.continue().catch(() => {}); };
};

// The outline of what is on show in `sel`: a template's wrapper (.skt) is
// looked through, its "loading…" word for a screen reader is not counted.
const outline = sel => {
  // on screen: a page left at a desk stays in the pane, hidden by its
  // visibility with its box kept, so a box alone is not on show
  const shown = e => !!e && e.checkVisibility({ visibilityProperty: true, opacityProperty: true });
  // the one on screen: a page or notebook drawn before stays in the DOM
  const root = [...document.querySelectorAll(sel)].find(shown);
  if (!root) return null;
  const first = q => [...root.querySelectorAll(q)].find(shown) || null;
  const box = e => { const r = e.getBoundingClientRect(); return { l: Math.round(r.left), r: Math.round(r.right) }; };
  // the page's own bar band, wherever its markup keeps it
  const bar = root.querySelector('.docbarrow, .histbar.docbarrow');
  // The first floating card: a bordered block at least half the list wide.
  const wide = root.getBoundingClientRect().width / 2;
  const card = [...root.querySelectorAll('*')].find(e => {
    if (!shown(e) || e.getBoundingClientRect().width < wide || e.closest('.tiles, .tile')) return false;
    const c = getComputedStyle(e);
    return parseFloat(c.borderLeftWidth) > 0 && parseFloat(c.borderRightWidth) > 0 && c.borderLeftStyle !== 'none'
      && !/^(BUTTON|INPUT|SELECT|TEXTAREA|SPAN|A|CODE|I|PRE)$/.test(e.tagName);   // a diff or a command is content, not a card
  });
  const split = first('.rsplit, .ssplit');
  const detail = split && [...split.children].find(e => shown(e) && !e.matches('.rlist, .snav'));
  return {
    // a template drawn at all: its shimmering shapes on show, or a
    // template's frame holding only what is known before the read (Profile's
    // list of sections on a phone); waiting with none is a view that draws
    // at once from what the page already holds
    skel: !!first('.skel .skv, .skel .sk-b, .skel .sk-row, .skt > :not(.sk-said)'),
    waiting: !!first('.loading'),
    // the page empty here: a line saying so and nothing laid out under it
    // (a notebook view's empty hint, a page's one line of hint alone)
    empty: !!first('.empty, .nbempty, .doclist > .hint:only-child') && !first('.tbl') && !first('.rrow, .row, .tc, .card'),
    // where the first card starts under the bar, the tiles and the status line
    top: card ? Math.round(card.getBoundingClientRect().top - root.getBoundingClientRect().top) : null,
    bar: !!bar && shown(bar),
    tiles: !!first('.pgline'),
    status: !!first('.headline'),
    split: !!split,
    detailX: detail ? box(detail).l : null,
    table: !!first('.tbl'),
    card: card ? box(card) : null,
    // a part still on its way, saying so (its dots): not landed yet
    busy: !!first('.dots'),
    // What the page is made of, not only whether it has a bar
    // (Containers and Nodes waited as pages they had
    // stopped being): the bar's parts in order (its picker with its word or
    // without, a search, Cards and List, its buttons), the jump bar, and
    // the titles of the sections on show. A notebook view's status line on
    // its control row counts as the row's words: a row waiting without them
    // and landing with them moved its buttons from beside the tiles to under
    // them.
    barSig: bar ? [...bar.children].filter(shown).map(e => e.matches('label.pick') ? (e.querySelector('.pickw') ? 'picker' : 'picker without its word')
      : e.matches('input') ? 'search' : e.matches('.pseg') ? 'a switch' : e.matches('.actbar') ? 'buttons'
      : e.matches('.nbsaidslot') ? 'words' : null).filter(Boolean).join(', ') : '',
    jump: !!first('.sectjump'),
    titles: [...root.querySelectorAll('details.sect > summary .t')].filter(shown).map(e => e.textContent.trim()).filter(Boolean),
    // ...and which of the page's own sections stand open: at a desk every
    // one, on a phone one (a phone's template stood
    // them all open, and all but one folded away as the page came).
    opened: [...root.querySelectorAll('details.sect[open]')].filter(d => shown(d) && !d.parentElement.closest('details.sect'))
      .map(d => d.querySelector(':scope > summary .t')?.textContent.trim()).filter(Boolean),
  };
};

// What differs between the page and its template, in words; "" for nothing.
const differ = (got, tpl, skip = []) => {
  if (!got || !tpl) return `${got ? 'no template' : 'no page'} to measure`;
  if (!tpl.skel) return tpl.waiting ? 'it waits with words, not a template' : '';   // draws at once: nothing to hold
  const out = [];
  if (!skip.includes('barSig') && got.barSig !== tpl.barSig) out.push(`its bar is ${got.barSig || 'empty'} on the page, ${tpl.barSig || 'empty'} in the template`);
  if (!skip.includes('jump') && got.jump !== tpl.jump) out.push(`jump bar: page ${got.jump ? 'has' : 'has none'}, template ${tpl.jump ? 'has' : 'has none'}`);
  // A title the template promises is one the page draws; a section the page
  // only sometimes has (a node's GPU, a managed node's Storage) is named in
  // the page's skip list as `title:NAME`.
  const spare = skip.filter(k => k.startsWith('title:')).map(k => k.slice(6));
  const lost = tpl.titles.filter(t => !got.titles.includes(t) && !spare.includes(t));
  const extra = got.titles.filter(t => !tpl.titles.includes(t) && !spare.includes(t));
  if (lost.length) out.push(`the template has sections the page does not: ${lost.join(', ')}`);
  if (extra.length) out.push(`the page has sections the template does not: ${extra.join(', ')}`);
  // A section both draw stands open in both or shut in both.
  const both = got.titles.filter(t => tpl.titles.includes(t));
  const flip = both.filter(t => got.opened.includes(t) !== tpl.opened.includes(t));
  if (!skip.includes('open') && flip.length)
    out.push(`open on the page and not in the template, or the other way: ${flip.map(t => `${t} (${got.opened.includes(t) ? 'open' : 'shut'} on the page)`).join(', ')}`);
  // An empty page has only its frame to compare: what fills it differs.
  for (const k of got.empty ? ['bar', 'tiles', 'status'] : ['bar', 'tiles', 'status', 'split', 'table'])
    if (!skip.includes(k) && got[k] !== tpl[k]) out.push(`${k}: page ${got[k] ? 'has' : 'has none'}, template ${tpl[k] ? 'has' : 'has none'}`);
  if (got.split && tpl.split && got.detailX !== null && tpl.detailX !== null && Math.abs(got.detailX - tpl.detailX) > 2)
    out.push(`the detail starts at ${got.detailX} on the page, ${tpl.detailX} in the template`);
  if (got.empty) return out.join('; ');
  if (!skip.includes('card') && !!got.card !== !!tpl.card) out.push(`card: page ${got.card ? 'floats one' : 'floats none'}, template ${tpl.card ? 'floats one' : 'floats none'}`);
  else if (got.card && (Math.abs(got.card.l - tpl.card.l) > 2 || Math.abs(got.card.r - tpl.card.r) > 2))
    out.push(`card edges ${got.card.l} to ${got.card.r} on the page, ${tpl.card.l} to ${tpl.card.r} in the template`);
  else if (got.card && !skip.includes('tiles') && !skip.includes('top') && Math.abs(got.top - tpl.top) > 24)
    out.push(`the first card starts ${got.top}px down on the page, ${tpl.top}px in the template`);
  return out.join('; ');
};

// A placeholder bar keeps the inset of what it stands for (Home's
// Last jobs had its bars on its card's edge): none within 6px of the edged
// box it waits in.
const onTheWall = sel => {
  const shown = e => !!e && e.checkVisibility({ visibilityProperty: true, opacityProperty: true });
  const root = [...document.querySelectorAll(sel)].find(shown);
  if (!root) return '';
  const out = new Set();
  for (const bar of root.querySelectorAll('.skel .sk-b, .skel .skv')){
    const r = bar.getBoundingClientRect();
    if (!r.width || !shown(bar)) continue;
    let box = bar.parentElement;
    for (; box && box !== root; box = box.parentElement){
      const c = getComputedStyle(box);
      if (parseFloat(c.borderLeftWidth) > 0 && c.borderLeftStyle !== 'none') break;
    }
    if (!box || box === root) continue;
    const gap = r.left - box.getBoundingClientRect().left;
    if (gap < 6) out.add(`${box.className.split(' ').slice(0, 2).join('.')} ${Math.round(gap)}px`);
  }
  return [...out].join(', ');
};

// A part still reading, on show: a fold read only when it is opened (the
// containers page's images) keeps its placeholder shut away, and waiting for
// that one cost the page its whole timeout.
const WAITING = '.loading:not(details:not([open]) .loading)';

// The page as it lands: a page reads more than once (the Emulator's list of
// images to add comes after its node's, its dots running meanwhile), so its
// outline is taken when nothing says it is on its way and two reads 400ms
// apart agree, for up to ten seconds.
const settled = async (page, sel) => {
  let was = await page.evaluate(outline, sel);
  for (let i = 0; i < 25; i++){
    await sleep(400);
    const now = await page.evaluate(outline, sel);
    // Nothing on show twice is not a page that has landed: a view still
    // arriving (its fade not begun, on a machine slow to draw) read as none
    // both times and was measured as no page.
    if (now && !now.busy && JSON.stringify(now) === JSON.stringify(was)) return now;
    was = now;
  }
  return was;
};

// A value of the program's own, drawn as a word (the Files page's places
// read [object Object] while its first read was out).
const rawWords = sel => [...document.querySelectorAll(sel)].filter(e => e.checkVisibility())
  .flatMap(e => e.textContent.match(/\[object \w+\]|\bundefined\b|\bNaN\b/g) || []).slice(0, 4).join(', ');

// A space's own notebook with a view on show: every notebook opened stays in
// the page, so a view on show a moment after a press may be the one being
// left (its own fading out, the new one's not begun), and a machine slow to
// draw was read in between, as no view at all.
const nbOnShow = (page, space) => page.waitForFunction(p => {
  const r = getNotebook(p)?.root;
  return !!r && [...r.querySelectorAll('.nbview:not([hidden])')].some(e => e.checkVisibility({ visibilityProperty: true, opacityProperty: true }));
}, space, { timeout: 15000 }).catch(() => {});

const browser = await launch();
for (const [W, H] of [[1280, 1000], [393, 852]]){
  const page = await newPage(browser, W < 900 ? { viewport: { width: W, height: H }, isMobile: true, hasTouch: true }
                                              : { viewport: { width: W, height: H } });
  await page.goto(URL);
  await ready(page);
  const where = W < 900 ? 'on a phone' : 'at a desk';
  for (const [name, hash, reset, skip, landed] of PAGES){
    await page.evaluate(h => { location.hash = h; }, hash);
    await page.waitForFunction(w => { const l = [...document.querySelectorAll('.pane .doc.on')].find(e => e.checkVisibility({ visibilityProperty: true, opacityProperty: true }));
      return l && l.children.length && !l.querySelector(w); }, WAITING, { timeout: 15000 }).catch(() => {});
    // ...and, where a page says what landed is, that: read again by its
    // own polls until it is so.
    if (landed){
      const came = await page.waitForFunction(js => { try { return !!(0, eval)(js); } catch (e) { return false; } }, landed, { timeout: 30000 }).then(() => true, () => false);
      // Said when it never did, with what the page knew: the comparison
      // below then fails on a page that is not the one its template is for,
      // and this is the line that says which page it was.
      if (!came) console.log(`NOTE  ${name} had not landed ${where}: ${await page.evaluate(() => { try {
        return JSON.stringify({ list: !!dockerList, blind: dockerList?.blind, error: String(dockerList?.error || '').slice(0, 160), poll: dmPollSays() }); } catch (e) { return String(e); } })}`);
    }
    const got = await settled(page, '.pane .doc.on');
    // What the page said as it landed, for the check's line: a page that
    // lands as another (its read refused, no node to show) differs from its
    // template in every part, and its own words say which page it was.
    const saidThen = await page.evaluate(() => { const l = [...document.querySelectorAll('.pane .doc.on')].find(e => e.checkVisibility({ visibilityProperty: true, opacityProperty: true }));
      return l ? [...l.querySelectorAll('.notice, .hint, .empty, .loading')].filter(e => e.checkVisibility({ visibilityProperty: true, opacityProperty: true }))
        .map(e => `${e.className.split(' ').slice(0, 3).join('.')}: ${e.textContent.replace(/\s+/g, ' ').trim().slice(0, 120)}`).slice(0, 3).join(' | ') || 'no notice, hint or wait on show' : 'no page on show'; });
    const release = await hold(page);
    // ...and what renderGuarded does after every draw, which the reset's
    // direct call skips: the sections' jump bar (sectJump).
    const err = await page.evaluate(js => { try { (0, eval)(js);
      document.querySelectorAll('.pane .doc.on .doctab').forEach(v => sectJump(v)); return ''; } catch (e){ return String(e); } }, reset);
    await sleep(300);
    const tpl = await page.evaluate(outline, '.pane .doc.on');
    const wall = await page.evaluate(onTheWall, '.pane .doc.on');
    const raw = await page.evaluate(rawWords, '.pane .doc.on');
    await release();
    ok(!raw, `${name}'s placeholder says no value of the program's own ${where}${raw ? `: ${raw}` : ''}`);
    ok(!wall, `${name}'s placeholder bars keep their card's inset ${where}${wall ? `: ${wall}` : ''}`);
    // A `phone:KEY` skips KEY at phone width alone.
    const skips = (skip || []).flatMap(k => k.startsWith('phone:') ? (W < 900 ? [k.slice(6)] : []) : [k]);
    const why = err || differ(got, tpl, skips);
    ok(!why, `${name} waits as itself ${where}${why ? `: ${why}; the page as it landed: ${saidThen}` : ''}`);
  }
  // The Files page lands on what the fixture's node has to browse, nothing,
  // so its places are not compared: only that they wait as bars.
  {
    await page.evaluate(() => { location.hash = '#/machines/files'; });
    await page.waitForSelector('.pane .doc.on .filestab', { timeout: 15000 });
    await settled(page, '.pane .doc.on');
    const release = await hold(page);
    await page.evaluate(() => { fl = null; renderFilesInto(0); });
    const wait = await page.evaluate(() => { const d = document.querySelector('.pane .doc.on .filestab'); return { places: d.querySelectorAll('.fxplace .skv').length, here: !!d.querySelector('.fxhere .skv') }; });
    const raw = await page.evaluate(rawWords, '.pane .doc.on');
    await release();
    ok(!raw && wait.places === 3 && wait.here, `the Files page waits as bars in its places and its path ${where} (${raw || JSON.stringify(wait)})`);
  }
  const [shown, waiting] = W < 900 ? ['beta', 'delta'] : ['beta', 'gamma'];
  for (const v of VIEWS){
    await page.evaluate(([p, v]) => openNotebook(p, v), [shown, v]);
    await nbOnShow(page, shown);
    // ...and drawn for real: a view opened and not yet drawn at all (its
    // reads out, on a machine slow to answer) has nothing waiting on show
    // either, and read the same twice, it was measured as landed with its
    // control row's words still to come. Its glance is marked once drawn.
    await page.waitForFunction(w => { const n = [...document.querySelectorAll('.nb .nbview:not([hidden])')].find(e => e.checkVisibility({ visibilityProperty: true, opacityProperty: true }));
      const g = n?.querySelector('.nbglance');
      return n && !n.querySelector(w) && (!g || !!g.dataset.drawn); }, WAITING, { timeout: 15000 }).catch(() => {});
    const got = await settled(page, '.nb .nbview:not([hidden])');
    // The waiting shape is the markup's (data-tiles on the view's glance):
    // the loaded view never draws more tiles than its markup declares.
    const decl = await page.evaluate(() => {
      const g = [...document.querySelectorAll('.nb .nbview:not([hidden]) .nbglance')].find(e => e.checkVisibility());
      return g ? { declared: +g.dataset.tiles || 0, drawn: g.querySelectorAll('.pgl').length } : null;
    });
    ok(!decl || decl.drawn <= decl.declared || MORE_TILES[v],
       `the notebook's ${v} view draws no more tiles than its markup declares for its waiting shape ${where} (${JSON.stringify(decl)})`);
    const release = await hold(page);
    await page.evaluate(([p, v]) => openNotebook(p, v), [waiting, v]);
    // The waiting space's view on show before its template is read: 600 ms
    // after the press a slow machine had not drawn it yet, and there was no
    // template to measure.
    await nbOnShow(page, waiting);
    await sleep(600);
    const tpl = await page.evaluate(outline, '.nb .nbview:not([hidden])');
    const wall = await page.evaluate(onTheWall, '.nb .nbview:not([hidden])');
    // What the notebook held where either was missing, for the check's line.
    const none = got && tpl ? '' : await page.evaluate(() => JSON.stringify({ nb: !!document.querySelector('.pane .nb'),
      views: [...document.querySelectorAll('.nb .nbview')].filter(e => !e.hidden).map(e => [e.dataset.view || e.id, e.checkVisibility(), getComputedStyle(e).opacity, getComputedStyle(e).visibility]) }));
    await release();
    ok(!wall, `the notebook's ${v} view's placeholder bars keep their card's inset ${where}${wall ? `: ${wall}` : ''}`);
    const why = differ(got, tpl, (VIEW_SKIP[v] || []).flatMap(k => k.startsWith('phone:') ? (W < 900 ? [k.slice(6)] : []) : [k]));
    ok(!why, `the notebook's ${v} view waits as itself ${where}${why ? `: ${why}` : ''}${none ? `; the notebook then: ${none}` : ''}`);
  }
  // A reload on a view draws that view's own template before anything is
  // read, as a press does (five plain rows, then the view's head).
  for (const v of ['roadmap', 'bugs', 'tests', 'wiki']){
    const release = await hold(page), releaseStatus = await hold(page, /\/api\/status/);
    // Read as the page's own script finishes, before the first read could
    // replace it; a hash alone is the same document, so it is reloaded.
    await page.addInitScript(() => document.addEventListener('DOMContentLoaded', () => {
      const b = document.querySelector('.skboot .nbview');
      window.__boot = b ? { view: b.dataset.view || '', head: !!b.querySelector('.nbhead'), ids: b.querySelectorAll('[id]').length } : null;
    }));
    await page.goto('about:blank');
    await page.goto(`${URL}#/projects/beta/${v}`);
    await sleep(300);
    const boot = await page.evaluate(() => window.__boot);
    await release(); await releaseStatus();
    ok(boot?.view === v && boot.head && boot.ids === 0,
       `a reload on the ${v} view draws its own template first, without the notebook's ids ${where} (${JSON.stringify(boot)})`);
    await page.goto(URL);
    await ready(page);
  }
  // The Projects page waits only at a reload, for the first status read:
  // its template is the space cards, in the grid's columns, each with
  // the card's parts and its actions at the foot.
  {
    const cards = () => [...document.querySelectorAll('.pgrid .pcard')].filter(e => e.checkVisibility())
      .slice(0, 2).map(e => { const r = e.getBoundingClientRect();
        return { l: Math.round(r.left), r: Math.round(r.right), parts: ['.pcname', '.pcmeta', '.pcrepos', '.pcacts'].filter(q => e.querySelector(q)).length,
                 acts: e.querySelector('.pcacts')?.querySelectorAll(':scope > button').length || 0 }; });
    const release = await hold(page, /\/api\//);
    await page.goto('about:blank');
    await page.goto(`${URL}#/projects`);
    await sleep(600);
    const tpl = await page.evaluate(cards);
    await release();
    await page.goto(URL + '#/projects');
    await ready(page);
    await page.waitForSelector('.pgrid .pcard', { timeout: 15000 }).catch(() => {});
    const got = await page.evaluate(cards);
    ok(tpl.length && got.length && JSON.stringify(tpl) === JSON.stringify(got),
       `a reload on the Spaces page waits as its cards ${where} (template ${JSON.stringify(tpl)}, page ${JSON.stringify(got)})`);
  }
  // An address with a malformed escape names nothing and breaks nothing:
  // the page loads, its light good, with no error thrown on the way.
  {
    await page.goto('about:blank');
    page.errors = [];
    await page.goto(`${URL}#/spaces/%zz`);
    const up = await ready(page).then(() => true, () => false);
    const read = await page.evaluate(() => [routeDecode('%zz'), routeDecode('a%20b'), !!document.documentElement.dataset.booted]);
    ok(up && page.errors.length === 0 && read[0] === '%zz' && read[1] === 'a b' && read[2],
       `an address with a malformed % loads the page with nothing thrown ${where} (${JSON.stringify(read)} ${page.errors.join(' | ').slice(0, 160)})`);
    await page.goto(URL);
    await ready(page);
  }
  await page.close();
}
await done(browser);
