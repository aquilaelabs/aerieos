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
  // The controller's answer held back three seconds, as a slow node's would be.
  let asked = 0, answered = 0, t0 = Date.now();
  const when = [];
  await page.route('**/api/vms', async route => {
    if (route.request().method() !== 'GET') return route.continue();
    asked++;
    when.push(Date.now() - t0);
    await sleep(3000);
    answered++;
    await route.continue().catch(() => {});
  });
  // The page comes back on the VMs page it was on and asks at once, before
  // the status read has said who is signed in.
  t0 = Date.now();
  // Counted from the new page: one the page being left was still making is not its.
  page.once('framenavigated', () => { asked = 0; when.length = 0; });
  await page.reload();
  await page.waitForFunction(() => typeof vmsData !== 'undefined' && vmsData && Array.isArray(vmsData.vms), null, { timeout: 2600 }).catch(() => {});
  const early = await page.evaluate(() => ({ drawn: !!(typeof vmsData !== 'undefined' && vmsData && Array.isArray(vmsData.vms)), kept: Number(vmsData?.last_at) > 0,
    waiting: [...document.querySelectorAll('.pane .doc.on .skel, .pane .doc.on .sk-rows')].filter(e => e.offsetParent && !e.closest('details:not([open])')).length }));
  const took = Date.now() - t0;
  ok(early.drawn && early.kept && answered === 0 && took < 2900,
     `the page has its list ${took} ms after the reload, from what it last read, while the read is still held (${JSON.stringify(early)}, answered ${answered})`);
  ok(early.waiting === 0, `...and shows no placeholder for it (${early.waiting})`);
  // The real answer lands through the page's own load, and takes no second read to do it.
  await page.waitForFunction(() => vmsData && vmsData.last_at === undefined, null, { timeout: 12000 }).catch(() => {});
  const late = await page.evaluate(() => ({ fresh: !!vmsData && vmsData.last_at === undefined, vms: Array.isArray(vmsData?.vms) }));
  const reads = asked;
  ok(late.fresh && late.vms, `the real answer replaces it when it comes (${JSON.stringify(late)})`);
  ok(reads === 1, `...with the one read the page made (${reads} asked, at ${when.join(' and ')} ms; fresh by ${Date.now() - t0} ms)`);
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
  ok(got.mine === true && got.broken === null, 'the account its own is, and one that cannot be read is nothing');
  const out = await page.evaluate(() => {
    const before = Object.keys(sessionStorage).filter(k => k.startsWith('bb.last.')).length;
    lastForget();
    return { before, after: Object.keys(sessionStorage).filter(k => k.startsWith('bb.last.')).length, signOut: /lastForget\(\)/.test(String(signOutGo)) };
  });
  ok(out.before > 0 && out.after === 0 && out.signOut, `Sign out forgets every one of them (${JSON.stringify(out)})`);
});

await done(browser);
