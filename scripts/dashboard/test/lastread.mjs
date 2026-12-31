#!/usr/bin/env node
// A page paints what it last read at once after a reload: a read asked
// through getLast leaves its answer in the tab's own store, the next page's
// life draws from that while the real read is still on its way, and the
// real answer then lands through the page's own load with no second read.
// Kept for the account that read it and no other, never a refusal, and
// gone at Sign out.
import { URL, launch, newPage, ok, done, ready, section, until, sleep } from './lib.mjs';

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 900 } });
await page.goto(URL);
await ready(page);
const KEY = 'bb.last./api/vms';

await section('a read leaves its answer in the tab', async () => {
  await page.evaluate(() => openVmsTab());
  await page.waitForFunction(() => typeof vmsData !== 'undefined' && vmsData && Array.isArray(vmsData.vms), null, { timeout: 15000 });
  const kept = await until(() => page.evaluate(k => { const v = JSON.parse(sessionStorage.getItem(k) || 'null'); return v && { who: v.who, me: state.me, vms: Array.isArray(v.j?.vms), at: v.at }; }, KEY), 5000);
  ok(kept && kept.who === kept.me && kept.vms && kept.at > 0,
     `the VMs page's answer is kept for the account that read it (${JSON.stringify(kept)})`);
  ok(await page.evaluate(() => vmsData.last_at === undefined), 'an answer just read says nothing of having been kept');
});

await section('the next page life paints it before the read answers', async () => {
  // The controller's answer held back three seconds, as a slow node's would
  // be, and until this part has looked at the page: a wall-clock bound on
  // the look (under 2.9 s of the reload) failed on a loaded machine, where
  // the reload alone takes longer, with the page right.
  let asked = 0, answered = 0, t0 = Date.now(), looked;
  const seen = Promise.race([new Promise(r => { looked = r; }), sleep(40000)]);
  const when = [];
  await page.route('**/api/vms', async route => {
    if (route.request().method() !== 'GET') return route.continue();
    asked++;
    when.push(Date.now() - t0);
    await Promise.all([sleep(3000), seen]);
    answered++;
    await route.continue().catch(() => {});
  });
  // The page comes back on the VMs page it was on and asks at once, before
  // the status read has said who is signed in.
  t0 = Date.now();
  // Counted in the new page itself: a read the page being left was still
  // making is not its, and under load one was counted for it.
  await page.addInitScript(() => {
    window.__vmsAsked = [];
    const f = window.fetch;
    window.fetch = function(u, o){
      try{ if (/\/api\/vms$/.test(String(u?.url || u)) && (!o || !o.method || o.method === 'GET')) window.__vmsAsked.push(Math.round(performance.now())); }catch(e){ /* counted or not */ }
      return f.apply(this, arguments);
    };
  });
  await page.reload();
  await page.waitForFunction(() => typeof vmsData !== 'undefined' && vmsData && Array.isArray(vmsData.vms), null, { timeout: 30000 }).catch(() => {});
  const early = await page.evaluate(() => ({ drawn: !!(typeof vmsData !== 'undefined' && vmsData && Array.isArray(vmsData.vms)), kept: Number(vmsData?.last_at) > 0,
    waiting: [...document.querySelectorAll('.pane .doc.on .skel, .pane .doc.on .sk-rows')].filter(e => e.offsetParent && !e.closest('details:not([open])')).length }));
  const took = Date.now() - t0;
  await until(async () => asked > 0, 5000, 50);
  const heldStill = answered === 0 && asked > 0;
  looked();
  ok(early.drawn && early.kept && heldStill,
     `the page has its list ${took} ms after the reload, from what it last read, while the read it made is still held (${JSON.stringify(early)}, asked ${asked}, answered ${answered})`);
  ok(early.waiting === 0, `...and shows no placeholder for it (${early.waiting})`);
  // The real answer lands through the page's own load, and takes no second read to do it.
  await page.waitForFunction(() => vmsData && vmsData.last_at === undefined, null, { timeout: 12000 }).catch(() => {});
  const late = await page.evaluate(() => ({ fresh: !!vmsData && vmsData.last_at === undefined, vms: Array.isArray(vmsData?.vms) }));
  const mine = await page.evaluate(() => window.__vmsAsked || []);
  ok(late.fresh && late.vms, `the real answer replaces it when it comes (${JSON.stringify(late)})`);
  ok(mine.length === 1, `...with the one read the page made (${mine.length} asked by it, at ${mine.join(' and ')} ms of its life; the route saw ${asked}, at ${when.join(' and ')} ms)`);
  await page.unroute('**/api/vms');
  await ready(page);
});

await section('a tab that another account now holds shows nothing of the last', async () => {
  // As if the status read named somebody else than the tab last read as: what is kept goes, and the page loads once more.
  const before = await page.evaluate(() => Object.keys(sessionStorage).filter(k => k.startsWith('bb.last.')).length);
  await page.evaluate(() => { sessionStorage.setItem('bb.lastwho', 'somebody-else');
    for (const k of Object.keys(sessionStorage)) if (k.startsWith('bb.last.')){ const v = JSON.parse(sessionStorage.getItem(k)); v.who = 'somebody-else'; sessionStorage.setItem(k, JSON.stringify(v)); } });
  await page.reload();
  // The page loads once more by itself when it learns who is signed in: asked across that.
  await until(async () => { try{ return await page.evaluate(() => typeof state !== 'undefined' && !!state?.me && sessionStorage.getItem('bb.lastwho') === state.me); }catch(e){ return false; } }, 20000, 200);
  await ready(page);
  await page.waitForFunction(() => typeof vmsData !== 'undefined' && vmsData && Array.isArray(vmsData.vms) && vmsData.last_at === undefined, null, { timeout: 15000 }).catch(() => {});
  const after = await page.evaluate(() => ({ mark: sessionStorage.getItem('bb.lastwho'), me: state.me,
    theirs: Object.keys(sessionStorage).filter(k => k.startsWith('bb.last.')).map(k => JSON.parse(sessionStorage.getItem(k)).who).filter(w => w !== state.me).length,
    list: Array.isArray(vmsData?.vms), kept: vmsData?.last_at }));
  ok(before > 0 && after.mark === after.me && after.theirs === 0, `the tab is the signed-in account's again and holds nothing of the other's (${JSON.stringify(after)})`);
  ok(after.list && after.kept === undefined, '...and the page shows what was read for this account');
  const login = await (await fetch(URL.replace(/\/$/, '') + '/login')).text();
  ok(/sessionStorage\.removeItem/.test(login) && /bb\.last/.test(login), 'the sign-in page clears what the tab kept');
});

await section('whose it is, and what is never kept', async () => {
  const got = await page.evaluate(k => {
    const out = {};
    // What the tab holds as this part begins, said with the check on the account's own.
    out.held = { me: state?.me || '', key: k, who: (() => { try{ return JSON.parse(sessionStorage.getItem(k) || 'null')?.who ?? null; }catch(e){ return 'unreadable'; } })(),
      keys: Object.keys(sessionStorage).filter(x => x.startsWith('bb.last.')).length };
    lastKeep('/api/refused', { error: 'no' });
    out.refusal = sessionStorage.getItem('bb.last./api/refused');
    lastKeep('/api/large', { rows: 'x'.repeat(700000) });
    out.large = sessionStorage.getItem('bb.last./api/large');
    sessionStorage.setItem('bb.last./api/theirs', JSON.stringify({ who: 'somebody-else', at: Date.now(), j: { vms: [] } }));
    out.theirs = lastTake('/api/theirs');
    out.theirsLeft = sessionStorage.getItem('bb.last./api/theirs');
    out.mine = !!lastTake(k.slice('bb.last.'.length));
    sessionStorage.setItem('bb.last./api/broken', '{not json');
    out.broken = lastTake('/api/broken');
    return out;
  }, KEY);
  ok(got.refusal === null, 'a refusal is not kept');
  ok(got.large === null, 'an answer past the size one may take is not kept');
  ok(got.theirs === null && got.theirsLeft === null, `an answer another account read is not handed over, and is removed (${JSON.stringify([got.theirs, got.theirsLeft])})`);
  ok(got.mine === true && got.broken === null, `the account its own is, and one that cannot be read is nothing (${JSON.stringify([got.mine, got.broken, got.held])})`);
  const out = await page.evaluate(() => {
    const before = Object.keys(sessionStorage).filter(k => k.startsWith('bb.last.')).length;
    lastForget();
    return { before, after: Object.keys(sessionStorage).filter(k => k.startsWith('bb.last.')).length, signOut: /lastForget\(\)/.test(String(signOutGo)) };
  });
  ok(out.before > 0 && out.after === 0 && out.signOut, `Sign out forgets every one of them (${JSON.stringify(out)})`);
});

await section('a tab that has read nothing is handed what the controller last answered', async () => {
  // A slow read leaves its answer with the controller, for the account that asked.
  const path = '/api/git?project=alpha&what=all&n=100';
  const left = await page.evaluate(async p => {
    const j = await getJSON(p);
    const l = await getJSON('/api/last?path=' + encodeURIComponent(p));
    const none = await getJSON('/api/last?path=' + encodeURIComponent('/api/git?project=nobody-read-this&what=all'));
    return { read: (j.commits || []).length, error: j.error, last: (l?.j?.commits || []).length, at: l?.at, commits: Array.isArray(l?.j?.commits), none: JSON.stringify(none) };
  }, path);
  ok(!left.error && left.last === left.read && left.at > 0 && left.commits, `a space's Git read is left as the account's last answer (${JSON.stringify(left)})`);
  ok(left.none === '{}', `an address nobody read answers nothing (${left.none})`);
  // A changed file's diff is one more git over the tree: left too, and a commit's own (it never changes) is not.
  const diff = await page.evaluate(async () => {
    const p = '/api/git?project=alpha&what=diff&path=README.md';
    const j = await getJSON(p);
    const l = await getJSON('/api/last?path=' + encodeURIComponent(p));
    return { error: j.error || '', kept: 'diff' in (l?.j || {}), same: l?.j?.diff === j.diff };
  });
  ok(diff.error ? !diff.kept : diff.kept && diff.same, `a file's diff is left as the account's last answer, an error never (${JSON.stringify(diff)})`);
  // A new page's life with nothing in the tab, and the read held three seconds.
  await page.evaluate(() => lastForget());
  await page.reload();
  await ready(page);
  await page.evaluate(() => lastForget());
  let asked = 0, lasts = 0;
  await page.route('**/api/git?*', async route => { asked++; await sleep(3000); await route.continue().catch(() => {}); });
  page.on('request', r => { if (r.url().includes('/api/last?')) lasts++; });
  const got = await page.evaluate(async p => {
    const t0 = performance.now();
    let agains = 0;
    window.__again = new Promise(res => { window.__landed = res; });
    const first = await getLast(p, () => { agains++; window.__landed(performance.now() - t0); }, { slow: true });
    const took = performance.now() - t0;
    const landed = await Promise.race([window.__again, new Promise(res => setTimeout(() => res(-1), 9000))]);
    const fresh = await getLast(p, () => {}, { slow: true });
    return { took: Math.round(took), kept: Number(first.last_at) > 0, target: (first.commits || []).length, landed: Math.round(landed), agains,
      fresh: fresh.last_at === undefined && Array.isArray(fresh.commits), mine: !!sessionStorage.getItem('bb.last.' + p) };
  }, path);
  ok(got.kept && got.target === left.read && got.took < 1500, `the read answers in ${got.took} ms with what the controller last gave, marked with its age (${JSON.stringify(got)})`);
  ok(got.landed >= 2500 && got.agains === 1 && got.fresh, `the read's own answer follows ${got.landed} ms on, through the page's own load`);
  ok(asked === 1 && lasts === 1, `...one read of the slow thing and one ask for the last (${asked} and ${lasts})`);
  ok(got.mine, '...and the tab keeps it from there');
  // A read that is not marked slow asks the controller nothing.
  const plain = await page.evaluate(async () => { lastForget(); await getLast('/api/vms?x=1', () => {}); return true; });
  ok(plain && lasts === 1, `a read not marked slow asks for no last (${lasts})`);
  await page.unroute('**/api/git?*');
});

// A read asked while the one behind a kept answer is on its way shares it,
// and not once a press has been answered since that read was sent: shared,
// the page drew what the press changed as it was before (a pack added while
// the Library's first read was still out got no card).
await section('a read asked after a press does not share the one sent before it', async () => {
  const p = '/api/vms?x=9';
  let n = 0, letFirst;
  const first = new Promise(r => { letFirst = r; });
  await page.route('**/api/vms?x=9', async route => { const mine = ++n; if (mine === 1) await Promise.race([first, sleep(40000)]);
    await route.fulfill({ json: { vms: [], n: mine } }).catch(() => {}); });
  const got = await page.evaluate(async p => {
    lastKeep(p, { vms: [], n: 0 });
    lastAsked.delete(p); lastFresh.delete(p);      // a page that has not asked yet
    window.__agains = 0;
    const kept = await getLast(p, () => { window.__agains++; });
    window.__shared = getLast(p, () => {});
    await postJSON('/api/repos', { action: 'owned', name: 'alpha' });
    const own = await Promise.race([getLast(p, () => {}), new Promise(r => setTimeout(() => r(null), 8000))]);
    return { kept: kept.n === 0 && kept.last_at > 0, own: own && own.n };
  }, p);
  ok(got.kept && got.own === 2, `with the first read still out, one asked after a press reads for itself (${JSON.stringify(got)}, ${n} asked)`);
  letFirst();
  await page.waitForFunction(() => window.__agains === 1, null, { timeout: 15000 });
  const after = await page.evaluate(async p => ({ shared: (await window.__shared).n, fresh: lastFresh.has(p), next: (await getLast(p, () => {})).n }), p);
  ok(after.shared === 1 && !after.fresh && after.next === 3 && n === 3,
     `...one asked before the press shared it, and landed, it is not the fresh answer: the page's load reads again (${JSON.stringify(after)}, ${n} asked)`);
  await page.unroute('**/api/vms?x=9');
  // The same for a read shared by its age (the Library's, half a second):
  // one asked after a press is the next read made, not the one already out.
  const joined = await page.evaluate(async () => {
    let runs = 0, go = null;
    const fn = async () => { runs++; await new Promise(r => { go = r; }); };
    const ask = () => reading('probe-join', fn, { join: 60000, about: 'x' });
    const a = ask(), b = ask();
    await new Promise(r => setTimeout(r, 50));
    const before = runs;
    await postJSON('/api/repos', { action: 'owned', name: 'alpha' });
    const c = ask();
    go(); await a; await b;
    for (let i = 0; i < 100 && runs < 2; i++) await new Promise(r => setTimeout(r, 50));
    const after = runs;
    go(); await Promise.race([c, new Promise(r => setTimeout(r, 5000))]);
    return { before, after };
  });
  ok(joined.before === 1 && joined.after === 2, `...and a read shared by its age is shared until a press is answered, then read again (${JSON.stringify(joined)})`);
});

await section('a view reads its slow answer once as it opens', async () => {
  // The space's own tokens first appear on the page a moment after its view
  // opens, and a token appearing is news: each view read everything again.
  await page.reload();
  await ready(page);
  const asked = { git: 0, version: 0 };
  const count = r => { const u = r.url(); if (r.method() !== 'GET') return;
    if (/\/api\/git\?/.test(u) && /what=all/.test(u)) asked.git++; else if (/\/api\/version\?/.test(u)) asked.version++; };
  page.on('request', count);
  await page.evaluate(() => { openNotebook('alpha', 'git'); });
  await page.waitForFunction(() => typeof revs !== 'undefined' && revs['git:alpha'] !== undefined, null, { timeout: 15000 });
  await sleep(4000);
  ok(asked.git === 1, `the Git view asks for its whole answer once (${asked.git})`);
  await page.evaluate(() => { openNotebook('alpha', 'artifacts'); });
  await sleep(5000);
  ok(asked.version === 1, `the version block asks once (${asked.version})`);
  const carried = await page.evaluate(async () => { const g = await getJSON('/api/git?project=alpha&what=all&n=100'), v = await getJSON('/api/version?project=alpha');
    return { git: g.rev === revs['git:alpha'], ver: v.rev_ver === revs['ver:alpha'] && v.rev_git === revs['git:alpha'] }; });
  ok(carried.git && carried.ver, `each answer carries the tokens it was read at (${JSON.stringify(carried)})`);
  page.off('request', count);
});

await section('a read still out after four seconds says what it is asking', async () => {
  await page.evaluate(() => lastForget());
  await page.reload();
  await ready(page);
  await page.evaluate(() => lastForget());
  let held = true;
  await page.route('**/api/git?*', async route => {
    if (!/what=all/.test(route.request().url())) return route.continue();
    const t0 = Date.now();
    while (held && Date.now() - t0 < 12000) await sleep(100);
    await route.continue().catch(() => {});
  });
  await page.evaluate(() => { openNotebook('alpha', 'git'); });
  const line = () => page.evaluate(() => [...document.querySelectorAll('[data-stillask]')].filter(e => e.offsetParent).map(e => e.textContent.trim()));
  await sleep(2500);
  // The controller's last answer is on show by now (the section before left one), and nothing is said yet.
  const early = await line();
  ok(early.length === 0, `nothing is said of a read two and a half seconds out (${JSON.stringify(early)})`);
  const said = await until(async () => { const l = await line(); return l.length ? l : null; }, 5000, 150);
  ok(said && said.length === 1 && /^Still reading this space's tree with git[:.]/.test(said[0]),
     `after four it says what it is still reading, once (${JSON.stringify(said)})`);
  ok(said && /: what is shown was read \d+[smhd] ago\.$/.test(said[0]), '...and how old what is shown is');
  const voice = await page.evaluate(() => { const n = document.querySelector('[data-stillask] .notice'); const cs = n && getComputedStyle(n);
    return n && { note: n.classList.contains('note'), bar: cs.borderLeftWidth, role: n.getAttribute('role') }; });
  ok(voice && voice.note && voice.bar === '3px' && voice.role === 'status', `in the note voice (${JSON.stringify(voice)})`);
  held = false;
  const gone = await until(async () => (await line()).length === 0, 8000, 150);
  ok(gone, 'the line goes when the read answers');
  await page.unroute('**/api/git?*');
});

// A kept answer stands on the page while its read is on its way, and may
// be a day old (the first page after a restart is handed the controller's
// last): a Containers row read UPDATING, queued, with Abort, for an update
// that had ended the day before.
await section('a kept Containers answer says nothing only a read just made can', async () => {
  const cut = await page.evaluate(() => {
    const day = Date.now() - 86400000, job = { id: 'j_1', running: true, state: 'queued' };
    const old = dmKept({ node: 'n', last_at: day, job, instances: [{ name: 'a', updating: true }, { name: 'b' }] });
    const young = dmKept({ node: 'n', last_at: Date.now() - 2000, job, instances: [{ name: 'a', updating: true }] });
    const live = { node: 'n', job, instances: [{ name: 'a', updating: true }] };
    return { old: [old.job, old.stale, old.instances.some(i => i.updating)], young: [young.job, young.stale, young.instances.some(i => i.updating)],
             live: dmKept(live) === live };
  });
  ok(JSON.stringify(cut.old) === '[null,true,false]' && JSON.stringify(cut.young) === '[null,false,false]' && cut.live,
     `a kept answer loses its job and its updating rows, an old one is said as last seen, and an answer just read is left as it is (${JSON.stringify(cut)})`);
  await page.evaluate(() => openDocker());
  await page.waitForFunction(() => typeof dockerList !== 'undefined' && dockerList && !dockerList.error && dockerList.last_at === undefined, null, { timeout: 20000 });
  await sleep(400);
  const key = await page.evaluate(() => {
    // With its node named and without: whichever the next page life asks by.
    const ks = Object.keys(sessionStorage).filter(k => /^bb\.last\.\/api\/docker(\?|$)/.test(k));
    for (const k of ks){
      const v = JSON.parse(sessionStorage.getItem(k));
      v.at = Date.now() - 86400000;
      v.j.job = { id: 'j_longgone', running: true, state: 'queued', project: 'x', instance: 'main' };
      sessionStorage.setItem(k, JSON.stringify(v));
    }
    return ks.join(' ');
  });
  ok(!!key, `the Containers page's answer is kept in the tab (${key})`);
  const mine = route => /\/api\/docker(\?|$)/.test(new globalThis.URL(route.request().url()).pathname + new globalThis.URL(route.request().url()).search);
  // The read is held until the page has been looked at, not for a time: a
  // page slow to load would have its answer before the look.
  let release;
  const held = new Promise(r => { release = r; });
  await page.route('**/api/docker*', async route => {
    if (route.request().method() !== 'GET' || !mine(route)) return route.continue();
    await held;
    await route.continue().catch(() => {});
  });
  await page.reload();
  // Kept and drawn: the list is set a moment before the pane is.
  await page.waitForFunction(() => typeof dockerList !== 'undefined' && dockerList && dockerList.last_at !== undefined
    && !!document.querySelector('.pane .doc.on .dmtab'), null, { timeout: 20000 }).catch(() => {});
  await page.waitForFunction(() => !!document.querySelector('.pane .doc.on .dmtab.dmstale'), null, { timeout: 3000 }).catch(() => {});
  const early = await page.evaluate(() => ({ kept: Number(dockerList?.last_at) > 0, job: dockerList?.job ?? null, stale: !!dockerList?.stale,
    marked: !!document.querySelector('.pane .doc.on .dmtab.dmstale'), abort: !!dockerJob() }));
  ok(early.kept && early.job === null && !early.abort, `drawn from the day-old answer, the page shows no job at work (${JSON.stringify(early)})`);
  ok(early.stale && early.marked, `...and says the list is as last seen (${JSON.stringify({ stale: early.stale, marked: early.marked })})`);
  release();
  await page.waitForFunction(() => dockerList && dockerList.last_at === undefined, null, { timeout: 12000 }).catch(() => {});
  const late = await page.evaluate(() => ({ fresh: !!dockerList && dockerList.last_at === undefined, stale: !!dockerList?.stale }));
  ok(late.fresh && !late.stale, `the read's own answer replaces it, as read (${JSON.stringify(late)})`);
  await page.unroute('**/api/docker*');
  await ready(page);
});

await done(browser);
