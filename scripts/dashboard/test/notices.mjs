// Notifications as a system (the design's the-dashboard/
// notifications rule): toasts in one stack at a corner, each with its kind's
// icon and its own ×, held while the pointer is over them and each kept on
// the account's record; the bell a short list with See all; and the
// Notifications page, its asks answered on the row with the long part in a
// scrolling box, its history narrowed by chips, deleted and cleared.
import { URL, DIR, launch, newPage, ok, done, ready, sleep, quiet, api, section } from './lib.mjs';
import { writeFileSync, rmSync } from 'node:fs';

const until = async (fn, ms = 15000, step = 200) => {
  const end = Date.now() + ms;
  while (Date.now() < end){ const v = await fn(); if (v) return v; await sleep(step); }
  return null;
};

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 900 } });
await page.goto(URL);
await ready(page);
await api('/api/notices', { action: 'clear' });

// ---- the stack -------------------------------------------------------------
await section("the stack", async () => {
  await page.evaluate(() => { for (let i = 1; i <= 6; i++) notify(`stack ${i}`, i === 6 ? true : i === 5 ? 'warn' : false); });
  const st = await page.evaluate(() => [...document.querySelectorAll('#toast .tst')].map(t => ({
    text: t.querySelector('.tmsg').textContent, cls: t.className, icon: !!t.querySelector('.tic svg'), x: !!t.querySelector('.tx') })));
  ok(st.length === 4 && st.at(-1).text === 'stack 6' && st[0].text === 'stack 3',
     `the toasts stack, the newest at the foot and at most four (${st.map(t => t.text).join(', ')})`);
  ok(/\bbad\b/.test(st.at(-1).cls) && /\bwarn\b/.test(st.at(-2).cls) && st.every(t => t.icon && t.x),
     '...each with its kind\'s icon and its own ×, a failure and a warning in their tones');
  const box = await page.$eval('#toast', el => { const r = el.getBoundingClientRect();
    return { left: r.left, rail: document.getElementById('rail').getBoundingClientRect().right,
             bottom: r.bottom, dock: document.querySelector('#pane1 .bar')?.getBoundingClientRect().top ?? innerHeight,
             newestFoot: [...el.children].at(-1).getBoundingClientRect().top >= el.firstElementChild.getBoundingClientRect().top }; });
  ok(box.left >= box.rail && box.left < box.rail + 30 && box.bottom <= box.dock && box.newestFoot,
     `...at the bottom left, beside the rail and above the dock's line, the newest at the foot (${JSON.stringify(box)})`);
  await page.click('#toast .tst:last-child .tx');
  await until(() => page.evaluate(() => ![...document.querySelectorAll('#toast .tmsg')].some(t => t.textContent === 'stack 6')), 3000);
  ok(true, '...and × takes one away');
  // Held under the pointer: an info toast's four seconds stop while it is read.
  await page.evaluate(() => { document.querySelectorAll('#toast .tst').forEach(t => t.remove()); notify('read me slowly'); });
  await page.hover('#toast .tst');
  await quiet(5000);
  ok(await page.evaluate(() => [...document.querySelectorAll('#toast .tmsg')].some(t => t.textContent === 'read me slowly')),
     'a toast under the pointer stays past its time');
  await page.mouse.move(10, 10);
  await until(() => page.evaluate(() => !document.querySelector('#toast .tst')), 8000);
  ok(await page.evaluate(() => !document.querySelector('#toast .tst')), '...and goes once the pointer leaves');
});

// ---- a toast stays put when a dialog opens ---------------------------------
// One place for the stack (it moving beside a dialog
// read as a jump): the same spot with a dialog open, above its backdrop, and
// one in the way of a press is put away by its own ×.
const toastAt = () => page.evaluate(() => { const t = document.querySelector('#toast .tst').getBoundingClientRect();
  return [t.left, t.bottom].map(Math.round); });
const xWorks = () => page.evaluate(() => {
  const x = document.querySelector('#toast .tst .tx'), r = x.getBoundingClientRect();
  const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
  return hit === x || x.contains(hit);
});
// A toast in and at rest, and the About dialog's opening over when it is
// open: where the toast is, and what is over its ×, are read then. A toast
// slides up 8px as it comes in.
const toastRests = () => page.waitForFunction(() => {
  const moving = e => e.getAnimations({ subtree: true }).some(a => a.playState === 'running' && Number.isFinite(a.effect?.getComputedTiming().endTime));
  const t = document.querySelector('#toast .tst');
  return !!t && t.getBoundingClientRect().height > 0 && !moving(t) && !moving(document.getElementById('aboutModal'));
}, null, { timeout: 10000 }).catch(() => {});
await section("with a dialog open a toast stays where it was, and its × puts it away", async () => {
  await page.evaluate(() => notify('said before a dialog'));
  await toastRests();
  const before = await toastAt();
  await page.evaluate(() => { document.querySelectorAll('#toast .tst').forEach(t => t.remove()); openAbout(); notify('said over a dialog', 'warn'); });
  await toastRests();
  const during = await toastAt(), pressable = await xWorks();
  await page.click('#toast .tst .tx');
  const gone = await page.waitForFunction(() => !document.querySelector('#toast .tst'), null, { timeout: 3000 }).then(() => true, () => false);
  ok(JSON.stringify(before) === JSON.stringify(during) && pressable && gone,
     `with a dialog open a toast stays where it was, and its × puts it away (${JSON.stringify({ before, during, pressable, gone })})`);
  await page.evaluate(() => { document.querySelectorAll('#toast .tst').forEach(t => t.remove()); closeAbout(); });
});

// ---- every toast is on the record ------------------------------------------
await section("every toast is on the record", async () => {
  const kept = await until(async () => {
    const j = await api('/api/notices');
    return (j.notices || []).some(n => n.text === 'read me slowly') && (j.notices || []).some(n => n.text === 'stack 6' && n.level === 'bad') ? j : null;
  });
  ok(kept, 'every toast is kept on the account\'s record, with its level');
});

// ---- the bell: a short list, and See all ------------------------------------
await section("the bell: a short list, and See all", async () => {
  await page.click('#bBell');
  await page.waitForSelector('#bellPanel:not([hidden]) #bellAll', { timeout: 5000 });
  const recent = await page.$$eval('#bellPanel .bnote:not(.ask):not(.att):not(.asked)', ns => ns.length);
  ok(recent <= 5, `the bell shows the latest five of what was said (${recent})`);
  await page.click('#bellAll');
  await page.waitForFunction(() => tabOf(panes[0])?.kind === 'notices' && location.hash === '#/notifications', null, { timeout: 10000 });
  // Hidden when its closing tween lands.
  ok(await page.waitForFunction(() => document.getElementById('bellPanel').hidden, null, { timeout: 3000 }).then(() => true, () => false),
     'See all shuts the bell and opens the Notifications page, at #/notifications');
});

// ---- the page's history: chips, delete, clear --------------------------------
await section("the page's history", async () => {
  await page.waitForSelector('.noticestab .ntrow', { timeout: 15000 });
  const n0 = await page.$$eval('.noticestab .ntrow', rs => rs.length);
  ok(n0 >= 7, `the history lists what was said (${n0} rows)`);
  // Each row says how long ago, from the seconds the record keeps
  // (handed milliseconds, every row landed in the future and read "just now").
  await page.route('**/api/notices', async r => {
    const res = await r.fetch(); const j = await res.json();
    (j.notices || []).forEach(x => { x.at -= 7200; });
    await r.fulfill({ response: res, json: j });
  });
  await page.evaluate(() => loadNotices());
  const whens = await until(() => page.$$eval('.noticestab .ntrow .sub', rs => rs.map(r => r.textContent))
    .then(t => t.length && t.every(x => /2 h ago/.test(x)) ? t : null), 5000);
  await page.unroute('**/api/notices');
  await page.evaluate(() => loadNotices());
  ok(whens, `a notice said two hours ago reads "2 h ago" (${(whens || []).slice(0, 1).join('')})`);
  // All counts what is kept, once each: a failure is a kind as well.
  {
    // What is kept is the rows the list holds under All (the bar's count
    // went with the page heads: the All chip is that number).
    const kept = await page.evaluate(() => String((noticesData || []).length));
    const allChip = await page.$eval('.noticestab [data-ntchip=""]', b => (/\d+/.exec(b.textContent) || [])[0]);
    ok(kept && kept === allChip, `the All chip counts what is kept (${allChip} of ${kept} kept)`);
  }
  await page.click('.noticestab [data-ntchip="bad"]');
  await page.waitForFunction(() => [...document.querySelectorAll('.noticestab .ntrow')].every(r => r.classList.contains('bad')), null, { timeout: 5000 });
  ok(await page.$$eval('.noticestab .ntrow', rs => rs.length === 1 && /stack 6/.test(rs[0].textContent)),
     'the Failures chip narrows it to the failures');
  // The chip on, pressed again, is no change: no fade.
  await page.waitForFunction(() => !document.querySelector('.fghost'), null, { timeout: 5000 });
  await page.click('.noticestab [data-ntchip="bad"]');
  ok(await page.evaluate(() => !document.querySelector('.fghost')), 'the chip already on, pressed again, fades nothing');
  await page.click('.noticestab [data-ntchip=""]');
  const first = await page.$eval('.noticestab .ntrow', r => r.dataset.nt);
  await page.click(`.noticestab [data-ntdel="${first}"]`);
  await page.waitForFunction(id => !document.querySelector(`.noticestab [data-nt="${id}"]`), first, { timeout: 10000,
    tell: id => ({ kept: (noticesData || []).some(n => String(n.id) === id), chip: noticesChip, reading: !!readBusy("notices"),
                   rows: [...document.querySelectorAll(`[data-nt="${id}"]`)].map(r => ({ cls: r.className, h: r.offsetHeight,
                     anims: r.getAnimations().map(a => `${a.id}:${a.playState}`) })),
                   bound: !!document.querySelector(`[data-ntdel="${id}"]`)?.onclick, now: Math.round(performance.now()),
                   asked: performance.getEntriesByType("resource").filter(e => e.name.endsWith("/api/notices")).slice(-4)
                     .map(e => `${Math.round(e.startTime)}+${Math.round(e.duration)}:${e.responseStatus ?? "?"}`),
                   toasts: [...document.querySelectorAll(".toast")].map(t => t.textContent.trim().slice(0, 70)) }) });
  ok(!(await api('/api/notices')).notices.some(n => n.id === first), 'a row\'s × deletes it, on the record too');
  const says = await page.$eval('#ntClear', b => b.textContent.trim());
  await page.click('#ntClear');
  await page.waitForFunction(() => !document.querySelector('.noticestab .ntrow'), null, { timeout: 10000 });
  ok(says === 'Clear history' && (await api('/api/notices')).notices.length === 0,
     `Clear history empties the record, asked first, and says what it clears: Active is never cleared (${says})`);
});

// ---- an ask: answered on the row, its long part in a scrolling box -----------
await section("a chip's change never draws one row over another", async () => {
  // Rows of different heights slid across the ones
  // fading in and out, their words over each other. Sampled every frame
  // through each change, on a phone's width where rows are tallest.
  await page.setViewportSize({ width: 393, height: 852 });
  await page.evaluate(async () => {
    const long = 'Approved: root on a node (sh -c journalctl --list-boots --no-pager | tail -3; journalctl -b -1 -o short-iso | grep -i -E oom|out of memory|killed process|memory pressure|hung)';
    const items = [];
    for (let i = 0; i < 9; i++) items.push(i % 3 === 0 ? { text: `${long} ${i}`, kind: 'ask' } : { text: `A short thing said ${i}`, kind: 'said' });
    await postJSON('/api/notices', { action: 'add', items });
    loadNotices();
  });
  await page.waitForFunction(() => document.querySelectorAll('.noticestab .ntrow').length >= 9, null, { timeout: 15000 });
  const hits = [];
  for (const chip of ['ask', 'said', '', 'ask', '']){
    const seen = await page.evaluate(async chip => {
      document.querySelector(`.noticestab [data-ntchip="${chip}"]`).click();
      const out = [];
      for (const end = performance.now() + 900; performance.now() < end;){
        await new Promise(r => requestAnimationFrame(r));
        const boxes = [...document.querySelectorAll('.noticestab .ntrow, .noticestab .fghost')]
          .filter(e => e.checkVisibility() && parseFloat(getComputedStyle(e).opacity) > 0.05)
          .map(e => e.getBoundingClientRect()).filter(r => r.bottom > 0 && r.top < innerHeight).sort((a, b) => a.top - b.top);
        for (let i = 1; i < boxes.length; i++)
          if (boxes[i - 1].bottom - boxes[i].top > 3){ out.push(`${Math.round(boxes[i - 1].bottom - boxes[i].top)}px`); break; }
      }
      return out;
    }, chip);
    if (seen.length) hits.push(`${chip || 'all'}: ${seen.length} frames, up to ${seen.sort((a, b) => parseFloat(b) - parseFloat(a))[0]}`);
  }
  ok(!hits.length, `a chip's change draws no row over another in any frame: what leaves goes first, then what stays slides, then what arrives fades in (${hits.join('; ') || 'none'})`);
  // Cleared whole: the next part finds its answer as the newest ask kept.
  await page.evaluate(async () => { await postJSON('/api/notices', { action: 'clear' }); noticesChip = ''; loadNotices(); });
  await page.setViewportSize({ width: 1280, height: 900 });
});

await section("an ask: answered on the row, its long part in a scrolling box", async () => {
  const answered = await page.evaluate(async () => {
    const calls = [];
    const real = phFetch;
    phFetch = body => { calls.push(body); return Promise.resolve(); };
    ph = { ...(ph || {}), asks: [{ id: 41, kind: 'container', name: 'web', node_name: 'sandbox', why: 'a container to try the site',
      cmd: ['container', 'new', 'web'], left: 300, asker: 'test', detail: 'services:\n' + '  web:\n    image: nginx\n'.repeat(80) }] };
    drawPanes();
    // The row drawn, its section open and at rest: its box is measured there.
    for (const end = Date.now() + 10000; Date.now() < end;){
      const r = document.querySelector('.noticestab .ntask[data-ask="41"]'), s = r?.closest('details.sect');
      if (r && (!s || (s.open && !s.getAnimations({ subtree: true }).some(a => a.playState === 'running' && Number.isFinite(a.effect?.getComputedTiming().endTime))))) break;
      await new Promise(q => setTimeout(q, 50));
    }
    const row = document.querySelector('.noticestab .ntask[data-ask="41"]');
    const onRow = !!row && !!row.querySelector('.actbar [data-ntallow="41"]') && !!row.querySelector('.actbar [data-ntdeny="41"]')
      && !row.querySelector(':scope details [data-ntallow]');
    const box = row?.querySelector('details.ntlong .ntbox');
    row.querySelector('details.ntlong').open = true;
    const scrolls = box && box.scrollHeight > box.clientHeight;
    row.querySelector('[data-ntallow="41"]').click();
    phFetch = real;
    return { onRow, scrolls, calls };
  });
  ok(answered.onRow, 'an ask is a row with Approve and Deny on it, never only inside its fold');
  ok(answered.scrolls, '...its compose file whole in a box that scrolls inside itself');
  ok(answered.calls.length === 1 && answered.calls[0].action === 'allow' && answered.calls[0].id === 41,
     `...and Approve answers it (${JSON.stringify(answered.calls)})`);
  const rec = await until(async () => ((await api('/api/notices')).notices || []).find(n => n.kind === 'ask'));
  ok(rec && /^Approved: container web on sandbox/.test(rec.text), `...an answer kept on the record as an answer (${rec?.text})`);
  // ...with what it okayed, read again in History behind the same fold
  // (an approved push's lines were nowhere to be read).
  ok(rec?.what === 'the compose file' && /^services:\n  web:\n    image: nginx/.test(rec?.detail || ''),
     `...the record keeping what it okayed, whole (${rec?.what}, ${(rec?.detail || '').length} characters)`);
  await page.evaluate(() => { ph = { ...(ph || {}), asks: [] }; loadNotices(); });
  const hist = await until(() => page.evaluate(id => {
    const row = document.querySelector(`.noticestab .ntrow[data-nt="${id}"]`), d = row?.querySelector('details.ntlong');
    if (!d) return null;
    d.open = true;
    const box = d.querySelector('.ntbox');
    return { what: d.querySelector('summary').textContent, scrolls: box.scrollHeight > box.clientHeight, text: box.textContent.slice(0, 20),
             acts: d.querySelectorAll('button').length };
  }, rec.id));
  ok(hist && hist.what === 'the compose file' && hist.scrolls && /^services:/.test(hist.text) && !hist.acts,
     `...and its History row opens it in a box that scrolls inside itself, nothing to press in it (${JSON.stringify(hist)})`);
  // Shut again each time the page is come back to, never remembered past it,
  // while one opened stays open through a redraw.
  const histSel = `.noticestab .ntrow[data-nt="${rec.id}"] details.ntlong`;
  await page.evaluate(s => { const d = document.querySelector(s); d.open = false; }, histSel);
  // The fold as the page has it when it is pressed, by what it is and not
  // by the element found now: the list redrawn in between (a poll's read
  // landing under a gate's load) made the row anew, and the slide of the
  // new one was not counted (slid false).
  await page.evaluate(s => { window.__ntSlid = false;
    const real = Element.prototype.animate;
    Element.prototype.animate = function(k, o){ if (this.matches?.(s) && Array.isArray(k) && k[0] && 'height' in k[0]) window.__ntSlid = true; return real.call(this, k, o); };
    window.__ntUnslide = () => { Element.prototype.animate = real; }; }, histSel);
  await page.click(`${histSel} > summary`);
  const slid = await page.evaluate(() => { window.__ntUnslide(); return window.__ntSlid; });
  await page.waitForFunction(s => document.querySelector(s)?.open, histSel, { timeout: 5000 }).catch(() => {});
  await page.evaluate(() => loadNotices());
  await sleep(600);
  const keptOpen = await page.evaluate(s => !!document.querySelector(s)?.open, histSel);
  await page.evaluate(() => openJobsTab());
  await page.waitForFunction(() => tabOf(panes[0])?.kind === 'jobs', null, { timeout: 10000 }).catch(() => {});
  await page.evaluate(() => openNotices());
  const back = await until(() => page.evaluate(s => { const d = document.querySelector(s); return d && tabOf(panes[0])?.kind === 'notices' ? { open: d.open } : null; }, histSel));
  ok(slid && keptOpen && back && back.open === false,
     `...sliding open over its height as every fold does, open while the page is read, through its redraw, and shut again when it is come back to (${JSON.stringify({ slid, keptOpen, back })})`);
  // A denial keeps none: what it refused went nowhere.
  const denied = await page.evaluate(async () => {
    const real = phFetch;
    phFetch = () => Promise.resolve();
    ph = { ...(ph || {}), asks: [{ id: 42, kind: 'push', project: 'alpha', why: 'lines that look like a secret',
      cmd: ['git', 'push'], left: 300, asker: 'test', detail: '+ token=abc' }] };
    askAnswer(42, false);
    phFetch = real;
    ph = { ...(ph || {}), asks: [] };
  });
  const no = await until(async () => ((await api('/api/notices')).notices || []).find(n => /^Denied: /.test(n.text)));
  ok(no && !no.detail && !no.what, `...while a denied ask's lines are not kept (${JSON.stringify(no).slice(0, 160)})`);
  await page.evaluate(() => drawPanes());
});

// ---- a job's toast follows the job, and its end is kept ---------------------
await section("a job's toast follows the job, and its end is kept", async () => {
  const q = await api('/api/v1/nodes', { action: 'exec', id: 'local', argv: ['sh', '-c', 'sleep 2; exit 4'] });
  await page.evaluate(id => notifyJob(id, 'a job from the suite'), q.job);
  const live = await page.evaluate(() => [...document.querySelectorAll('#toast .tst.job .tmsg')].map(t => t.textContent));
  ok(live.some(t => /^a job from the suite: /.test(t)), `a job's toast says the job's state as it runs (${live.join(' | ')})`);
  const end = await until(() => page.evaluate(() => [...document.querySelectorAll('#toast .tst.bad .tmsg')]
    .map(t => t.textContent).find(t => /^a job from the suite: failed/.test(t))), 30000);
  ok(end, `...and when it ends, it says how, in the outcome's tone (${end})`);
  const rec = await until(async () => ((await api('/api/notices')).notices || []).find(n => n.kind === 'job' && n.job === q.job));
  ok(rec && rec.level === 'bad', '...and the end is kept on the record as a job\'s, with the job to open');
  await page.evaluate(() => document.querySelectorAll('#toast .tst').forEach(t => t.remove()));
  // What it says of a failure is the reason's first sentence, never the
  // paragraph a node sends with it (which keys it takes, what its console
  // can do): that is the job's own, on its row and in its log.
  const why = await page.evaluate(() => [
    toastWhy("refused: its signature is not the pinned release key's. This node takes only updates signed by the release key it pinned (2eb9add8c0659634…) or its spare (5999f8948f031093…); a controller built from a branch ships an unsigned agent. To allow those on this machine, at its own console: sudo aerieos-agent unsigned on"),
    toastWhy('exit 4'), toastWhy(''), toastWhy('ERROR: could not download https://example.com/a.tgz; the store is as it was'),
    toastWhy('x'.repeat(300)).length, toastWhy('jdk 21.0.13 would not start: see its log')]);
  ok(why[0] === "its signature is not the pinned release key's" && why[1] === 'exit 4' && why[2] === ''
     && why[3] === 'could not download https://example.com/a.tgz' && why[4] === 140 && why[5] === 'jdk 21.0.13 would not start: see its log',
     `...in one sentence: a node's refusal without its keys and its console's verbs, a short reason as it is (${JSON.stringify(why)})`);
  // A read that is not answered is no end: the job is still followed, its
  // toast stays and nothing waiting on its end is told. The reads of the one
  // job are stood in, and what would be kept of its end is held here.
  const followed = await page.evaluate(async () => {
    const id = 'j_suite_followed', realGet = getJSON, realKeep = keepNotice;
    const out = { blips: [], kept: [] };
    let answer = null, asked = 0, ended = [];
    getJSON = (path, o) => path.includes('/api/v1/jobs?id=' + id) ? (asked++, Promise.resolve(answer)) : realGet(path, o);
    keepNotice = n => { out.kept.push(n.text); };
    try{
      answer = { error: 'the controller did not answer', unreached: true };
      notifyJob(id, 'a followed job', j => { ended.push(j.state); });
      const el = jobToasts.get(id).el;
      await jobToastsCheck();
      out.blips.push([jobToasts.has(id), el.isConnected, ended.length]);
      answer = { error: 'the controller answered 502 Bad Gateway' };
      await jobToastsCheck();
      out.blips.push([jobToasts.has(id), el.isConnected, ended.length]);
      // Two checks asked at once over the job's end: it is said once.
      answer = { id, state: 'succeeded' };
      asked = 0;
      await Promise.all([jobToastsCheck(), jobToastsCheck()]);
      out.end = { followed: jobToasts.has(id), ended: ended.join(), asked, said: el.querySelector('.tmsg').textContent };
      // A job the controller has not got is let go: its toast shut, its end told.
      ended = [];
      answer = { error: 'no such job' };
      notifyJob(id, 'a job that is gone', j => { ended.push(j.state); });
      jobToasts.get(id).el.id = 'suiteGoneToast';
      await jobToastsCheck();
      out.gone = { followed: jobToasts.has(id), ended: ended.join() };
    }finally{
      getJSON = realGet; keepNotice = realKeep; jobToasts.delete(id);
      clearTimeout(jobToastsTimer); jobToastsTimer = null;
    }
    return out;
  });
  ok(JSON.stringify(followed.blips) === '[[true,true,0],[true,true,0]]',
     `a read of a followed job that is not answered, or answered by something in between, leaves it followed and its toast up (${JSON.stringify(followed.blips)})`);
  ok(followed.end && !followed.end.followed && followed.end.ended === 'succeeded' && followed.end.asked === 1
     && followed.end.said === 'a followed job: succeeded' && followed.kept.join() === 'a followed job: succeeded',
     `...its end is said, kept and told once when two checks are asked at once (${JSON.stringify(followed.end)} ${followed.kept.join(' | ')})`);
  ok(followed.gone && !followed.gone.followed && followed.gone.ended === 'gone'
     && await page.waitForSelector('#suiteGoneToast', { state: 'detached', timeout: 10000 }).then(() => true, () => false),
     `...and a job the controller has not got is let go, its toast shut and whoever waited on its end told (${JSON.stringify(followed.gone)})`);
  await page.evaluate(() => document.querySelectorAll('#toast .tst').forEach(t => t.remove()));
});

// ---- a machine's updates lead to that machine -------------------------------
// A node's waiting security updates and the restart they need are raised for
// every node, and each row said This controller and led to its page: for a
// node that is not the controller's own machine, to a page of another
// machine, or on an install in a container to one that says it is not its.
await section("a row about a machine's own packages leads to that machine", async () => {
  const r = await page.evaluate(() => {
    const el = document.createElement('div');
    document.body.append(el);
    const rows = own => { el.innerHTML = attRow({ kind: 'host', what: 'security', node: 'box', id: 'n_suite', said: '1 security update waits', key: 'host:security:n_suite:1', ...own })
      + attRow({ kind: 'host', what: 'reboot', node: 'box', id: 'n_suite', said: 'a restart runs the new kernel', key: 'host:reboot:n_suite', ...own }); };
    const real = [openNodesTab, openMachineTab], out = { opened: [] };
    openNodesTab = (id, what) => { out.opened.push(`node ${id} ${what}`); };
    openMachineTab = what => { out.opened.push(`this controller ${what}`); };
    const press = () => { wireNeeds(el, () => {}); return [...el.querySelectorAll('.bnote')].map(n => {
      const a = [...n.querySelectorAll('.acts a')].find(x => !x.dataset.bdismiss);
      a.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
      return `${n.querySelector('.bfoot span').textContent.trim()} [${a.textContent.trim()}]`; }); };
    try{
      // Which machine a row is about is the row's own word (the server's), read before the nodes are.
      rows({}); out.other = press();
      rows({ own: true }); out.own = press();
    }finally{ [openNodesTab, openMachineTab] = real; el.remove(); }
    return out;
  });
  ok(r.other.join(' | ') === 'under Health [box] | under Restart and shut down [box]'
     && r.opened.slice(0, 2).join(' | ') === 'node n_suite health | node n_suite onoff',
     `a node's rows say which section of its own page and open it there (${r.other.join(' | ')}; ${r.opened.slice(0, 2).join(' | ')})`);
  ok(r.own.join(' | ') === "under This controller's Updates [This controller] | under Restart and shut down [box]"
     && r.opened.slice(2).join(' | ') === 'this controller updates | node n_suite onoff',
     `...and the controller's own machine's updates are This controller's, its restart on its own page (${r.own.join(' | ')}; ${r.opened.slice(2).join(' | ')})`);
});

// ---- a row's link to a job opens the job -----------------------------------
await section("a bell row's link to its job opens the job", async () => {
  const r = await page.evaluate(() => {
    const el = document.createElement('div');
    document.body.append(el);
    el.innerHTML = attRow({ kind: 'scan', what: 'failed', node: 'box', said: 'the scanner left with 2', job: 'j_suite_scan', key: 'scan:box' })
      + attRow({ kind: 'disk', what: 'failing', bad: true, node: 'box', id: 'n_suite', said: 'sdb reports that it is failing', key: 'disk:n_suite:sdb' });
    const realJob = openJob, realStorage = openStorageTab, out = { opened: [], after: 0 };
    openJob = id => { out.opened.push('job ' + id); };
    openStorageTab = id => { out.opened.push('storage ' + id); };
    try{
      wireNeeds(el, () => { out.after++; });
      const press = a => { const e = new MouseEvent('click', { bubbles: true, cancelable: true }); a.dispatchEvent(e); return e.defaultPrevented; };
      const log = [...el.querySelectorAll('.acts a')].find(a => /^its log$/i.test(a.textContent.trim()));
      out.log = log ? press(log) : null;
      const st = el.querySelector('[data-bstorage]');
      out.storage = st ? press(st) : null;
    }finally{ openJob = realJob; openStorageTab = realStorage; el.remove(); }
    return out;
  });
  ok(r.log === true && r.opened[0] === 'job j_suite_scan',
     `a failed scan's Its log opens the scan's job and goes nowhere else (${JSON.stringify(r)})`);
  ok(r.storage === true && r.opened[1] === 'storage n_suite' && r.after === 2,
     `...and every such link puts the drawer away as it leaves, a storage row's among them (${JSON.stringify(r)})`);
});

// ---- a session working with no word from its hooks is said -----------------
// A coding agent passes over a hook it cannot run, so a session whose
// hooks are gone works on with no gate and says nothing. The heartbeat still
// shows it working; a turn begun and ended with no hook heard is a bell row
// for its account, and it goes when the session does.
await section("a session working with no word from its hooks is said", async () => {
  const users = await api('/api/users');
  const uid = (users.users || []).find(u => u.name === 'test')?.uid;
  const plant = title => writeFileSync(`${DIR}/sandboxdata/sessions.json`,
    JSON.stringify([{ name: `${uid}~claude-alpha`, attached: false, cwd: '/workspace/alpha', created: 1, title }]));
  const beats = () => new Promise(r => setTimeout(r, 12000));     // the stub's poll is five seconds: two of them
  plant('✳ Claude Code'); await beats();                         // seen idle
  plant('◐ Reading the tree'); await beats();                    // then at work, with no prompt's hook before it
  plant('✳ Claude Code');                                        // and done, with no stop's after
  await page.evaluate(() => toggleBell(true));
  const row = await until(() => page.evaluate(() => {
    refresh();
    const r = [...document.querySelectorAll('#bellPanel .bnote.att')].find(n => /working without its guards/.test(n.textContent));
    return r ? r.textContent.replace(/\s+/g, ' ').trim() : null;
  }), 70000, 2000);
  ok(row && /test's Claude session on sandbox/.test(row) && /Restart it under Manage agent/.test(row) && /Open the space/.test(row),
     `a turn worked with nothing heard from the session's hooks is a bell row naming whose it is, where, and what to do (${row})`);
  writeFileSync(`${DIR}/sandboxdata/sessions.json`, '[]');
  const gone = await until(() => page.evaluate(async () => {
    toggleBell(true); await refresh();
    return ![...document.querySelectorAll('#bellPanel .bnote')].some(n => /working without its guards/.test(n.textContent));
  }), 30000, 1500);
  ok(gone, '...and it goes when the session does');
  rmSync(`${DIR}/sandboxdata/sessions.json`, { force: true });
  await page.evaluate(() => toggleBell(false));
});

// ---- a session an outage held is offered back -------------------------------
// A session's gate marks it held while the controller is away, its
// node's agent reports the mark, and once the controller answers the bell
// lists it with a Resume that tells it to pick up from its note.
await section("a session an outage held is offered back", async () => {
  const users = await api('/api/users');
  const uid = (users.users || []).find(u => u.name === 'test')?.uid;
  // As the gate writes it: bb-tty's hook is `bb-gate PROJECT ACCOUNT`, so the
  // mark names the account, and Resume finds its Claude session.
  writeFileSync(`${DIR}/sandboxdata/held.json`, JSON.stringify([{ project: 'alpha', uid, session: uid,
    since: Math.floor(Date.now() / 1000) - 120 }]));
  await page.evaluate(() => toggleBell(true));
  const row = await until(() => page.evaluate(() => {
    refresh();
    const att = [...document.querySelectorAll('#bellPanel .bnote.att')];
    const r = att.find(n => /stopped for the update/.test(n.textContent));
    return r ? `${att.indexOf(r)}: ${r.textContent.replace(/\s+/g, ' ').trim()}` : null;
  }), 30000, 1000);
  ok(row && row.startsWith('0: '), `...first of what needs attention, above the updates (${row})`);
  ok(row && /test's Claude session on sandbox/.test(row) && /Resume/.test(row),
     `a session an outage held is a bell row naming whose it is and where it runs, with Resume (${row})`);
  // It blocks work, so it is Active: over Earlier in the bell with
  // no Dismiss, and on the Notifications page over History with no ×.
  const bellPlace = await page.evaluate(() => {
    const kids = [...document.querySelectorAll('#bellPanel .bgroup, #bellPanel .bnote')];
    const r = kids.find(k => /stopped for the update/.test(k.textContent));
    const head = kids.slice(0, kids.indexOf(r)).reverse().find(k => k.matches('.bgroup'));
    return { under: head?.textContent.trim() || '', dismiss: !!r?.querySelector('[data-bdismiss]') };
  });
  ok(/^Active/.test(bellPlace.under) && !bellPlace.dismiss, `...under Active in the bell, with no Dismiss (${JSON.stringify(bellPlace)})`);
  await page.evaluate(() => { toggleBell(false); openNotices(); });
  const onPage = await until(() => page.evaluate(() => {
    const act = document.querySelector('.noticestab details[data-sect="notices:active"]');
    const r = act && [...act.querySelectorAll('.bnote')].find(n => /stopped for the update/.test(n.textContent));
    const hist = document.querySelector('.noticestab details[data-sect="notices:history"]');
    return r ? { x: !!act.querySelector('[data-ntdel]'), dismiss: !!r.querySelector('[data-bdismiss]'),
                 above: !!(hist && (act.compareDocumentPosition(hist) & Node.DOCUMENT_POSITION_FOLLOWING)) } : null;
  }), 15000, 500);
  ok(onPage && !onPage.x && !onPage.dismiss && onPage.above,
     `...and on the Notifications page it is under Active, above History, with no × and no Dismiss (${JSON.stringify(onPage)})`);
  await page.evaluate(() => toggleBell(true));
  rmSync(`${DIR}/sandboxdata/held.json`, { force: true });
  // Pressed twice before the first send is back: one line, not two.
  await page.evaluate(sel => { const a = document.querySelector(sel); a.click(); a.click(); },
                      `#bellPanel [data-bheld][data-session="${uid}"]`);
  const said = await until(() => page.evaluate(() => [...document.querySelectorAll('#toast .tmsg')]
    .map(t => t.textContent).find(t => /Claude on alpha/i.test(t))), 15000);
  ok(said && !/no session|not yours/.test(said), `...and Resume types the line into that session (${said})`);
  await quiet(1500);
  const sends = await page.evaluate(() => [...document.querySelectorAll('#toast .tmsg')].filter(t => /Claude on alpha/i.test(t.textContent)).length);
  ok(sends === 1, `...once, however fast it is pressed again while the first is out (${sends} sends)`);
  // Read off the bell open again: it draws only while it is on screen, and a
  // row read off a shut one is the one it held when it shut.
  const gone = await until(() => page.evaluate(async () => {
    toggleBell(true); await refresh();
    const p = document.getElementById('bellPanel');
    return !p.hidden && ![...p.querySelectorAll('.bnote')].some(n => /stopped for the update/.test(n.textContent));
  }), 20000, 1000);
  ok(gone, `...and the row goes (${await page.evaluate(() => [...document.querySelectorAll('#bellPanel .bnote')]
    .map(n => n.textContent.replace(/\s+/g, ' ').trim().slice(0, 60)).join(' | '))})`);
  await page.evaluate(() => { toggleBell(false); document.querySelectorAll('#toast .tst').forEach(t => t.remove()); });
});

// ---- on a phone the stack spans the width above the dock's line -------------
// ...or, while a dialog is open there, above its buttons.
await section("on a phone the stack spans the width above the dock's line", async () => {
  await page.setViewportSize({ width: 393, height: 851 });
  await page.evaluate(() => notify('on a phone'));
  // The page at the phone's width and drawn for it: the breakpoint's
  // listeners run before a frame's callbacks.
  await page.waitForFunction(() => innerWidth === 393, null, { timeout: 10000 });
  await page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))));
  await toastRests();
  const r = await page.$eval('#toast .tst', t => { const b = t.getBoundingClientRect(); return { l: b.left, r: innerWidth - b.right, bottom: b.bottom,
    dock: document.querySelector('#pane1 .bar')?.getBoundingClientRect().top ?? document.getElementById('railbar').getBoundingClientRect().top }; });
  ok(r.l <= 12 && r.r <= 12 && r.bottom <= r.dock, `on a phone a toast spans the width, above the dock's line (${JSON.stringify(r)})`);
  await page.evaluate(() => { document.querySelectorAll('#toast .tst').forEach(t => t.remove()); openAbout(); notify('over a phone dialog', true); });
  await toastRests();
  // A dialog on a phone is the whole screen and covers the dock's line, so
  // the stack there floated over the dialog's words half way up: it sits
  // just above the dialog's foot instead, its buttons.
  const pd = await page.$eval('#toast .tst', t => { const b = t.getBoundingClientRect();
    const f = document.querySelector('#aboutModal > .box .foot')?.getBoundingClientRect();
    return { l: b.left, r: innerWidth - b.right, bottom: Math.round(b.bottom), foot: f ? Math.round(f.top) : null }; });
  const px = await xWorks();
  ok(pd.l <= 12 && pd.r <= 12 && pd.foot !== null && pd.bottom <= pd.foot && pd.foot - pd.bottom <= 12 && px,
     `...and with a dialog open, which is the whole screen, it sits just above the dialog's buttons, its × to put it away (${JSON.stringify({ ...pd, px })})`);
  await page.evaluate(() => { document.querySelectorAll('#toast .tst').forEach(t => t.remove()); closeAbout(); notify('after the phone dialog'); });
  await toastRests();
  const back = await page.$eval('#toast .tst', t => Math.round(t.getBoundingClientRect().bottom));
  ok(Math.abs(back - r.bottom) < 2, `...and back above the dock's line once it is put away (${back} against ${Math.round(r.bottom)})`);
  await page.evaluate(() => document.querySelectorAll('#toast .tst').forEach(t => t.remove()));
  // A question is the one dialog on a phone that is not the whole screen
  // (two lines and two buttons were an empty
  // page): a sheet at the foot, as tall as its words, the page showing
  // above it (the theme's veil, see-through); what one press needs a yes for is listed in it, each kind
  // under its heading; and a toast sits above the sheet.
  page.answers.push(() => new Promise(r => setTimeout(() => r(-1), 2500)));
  const asked = page.evaluate(() => askYes('', { title: 'Rebuild alpha?', verb: 'Rebuild', parts: [
    { head: 'Its compose file asks for more than its own directory', lines: ['proxy mounts the docker socket: every container on the node, and root through it'] },
    { head: 'New beside the app, which its last build did not ship', lines: ['proxy'] }, { head: 'Nothing to say', lines: [] }] }));
  await page.waitForSelector('.modal.askdlg:not([hidden]) .askpart', { timeout: 5000 });
  await page.evaluate(() => notify('over a question', true));
  await toastRests();
  const sheet = await page.evaluate(() => {
    const m = document.querySelector('.modal.askdlg:not([hidden])'), b = m.querySelector('.box').getBoundingClientRect();
    const foot = m.querySelector('.foot').getBoundingClientRect(), t = document.querySelector('#toast .tst').getBoundingClientRect();
    return { top: Math.round(b.top), bottom: Math.round(innerHeight - b.bottom), h: Math.round(b.height), w: Math.round(innerWidth - b.width),
             words: Math.round(m.querySelector('.box').scrollHeight), foot: Math.round(innerHeight - foot.bottom),
             parts: [...m.querySelectorAll('.askpart')].map(p => `${p.querySelector('label').textContent}: ${p.querySelectorAll('li').length}`),
             dim: getComputedStyle(m).backgroundColor, toast: Math.round(b.top - t.bottom) };
  });
  ok(sheet.bottom === 0 && sheet.w === 0 && sheet.h < 420 && sheet.top > 300 && Math.abs(sheet.h - sheet.words) <= 2 && sheet.foot < 60
     && /(?:,|\/)\s*0?\.\d+\)$/.test(sheet.dim) && sheet.parts.length === 2 && sheet.toast >= 0 && sheet.toast <= 14,
     `on a phone a question is a sheet at the foot, as tall as its words, over the dimmed page, with what it covers under two headings and a toast above it (${JSON.stringify(sheet)})`);
  ok(await asked === false && page.dialogs.at(-1).includes('asks for more than its own directory:\n\u2022 proxy mounts the docker socket'),
     '...and Cancel is its no, the parts said to whoever answers as words');
  await page.evaluate(() => document.querySelectorAll('#toast .tst').forEach(t => t.remove()));
  // ...and the page there shows one section, History while nothing waits.
  await page.evaluate(() => { openNotices(); notify('one for the phone'); });
  await until(() => page.evaluate(() => !!document.querySelector('.noticestab .ntrow')), 10000);
  const open = await page.$$eval('.noticestab details.sect[open]', ds => ds.map(d => d.dataset.sect));
  ok(open.length === 1 && open[0] === 'notices:history' && !(await page.$('.noticestab details[data-sect="notices:active"]')),
     `on a phone, with nothing waiting, the page is its History, open (${open.join(', ')})`);
  await page.setViewportSize({ width: 1280, height: 900 });
});

// A request that never landed is the controller not answering, said so, and
// the Phone page's own read leaves it to the poll rather than keeping a
// failure.
await section("A request that never landed is the controller not answering, said so, and", async () => {
  const r = await page.evaluate(async () => {
    const words = [failWords(new TypeError('Failed to fetch')), failWords(new Error('quota spent'))];
    const kept = [], realFetch = window.fetch, realNotify = window.notify;
    window.fetch = () => Promise.reject(new TypeError('Failed to fetch'));
    window.notify = m => kept.push(String(m));
    try { await phFetch(); } finally { window.fetch = realFetch; window.notify = realNotify; }
    return { words, kept };
  });
  ok(r.words[0] === 'the controller did not answer' && r.words[1] === 'quota spent' && !r.kept.some(t => /phone/.test(t)),
     `a fetch that never landed is said as the controller not answering, and the Phone page's own read keeps no failure for it (${JSON.stringify(r)})`);
});

// The header's pop-outs from the keyboard: each opened by Enter
// on its button takes the caret into itself, and Escape gives it back to the
// button, as a dialog does.
await section("the bell, the Doctor and the gear from the keyboard", async () => {
  const got = [];
  for (const [btn, panel] of [['#bBell', '#bellPanel'], ['#bDocDot', '#docPanel'], ['#bCards', '#uiMenu']]){
    await page.evaluate(() => headerOnly(''));
    // Arrived at by the keyboard, as a person does: Firefox counts a focus
    // a script gave as no keyboard's.
    await page.focus(btn);
    await page.keyboard.press('Shift+Tab');
    await page.keyboard.press('Tab');
    await page.keyboard.press('Enter');
    const inside = await page.waitForFunction(p => document.querySelector(p)?.contains(document.activeElement), panel, { timeout: 5000 })
      .then(() => true, () => false);
    await page.keyboard.press('Escape');
    const back = await page.waitForFunction(b => document.activeElement === document.querySelector(b), btn, { timeout: 5000 })
      .then(() => true, () => false);
    got.push(`${btn} ${inside ? 'in' : 'not in'}, ${back ? 'back' : 'not back'}`);
  }
  ok(got.every(g => /^\S+ in, back$/.test(g)), `each pop-out takes the caret in on Enter and gives it back on Escape (${got.join(' | ')})`);
});

// ---- the controller's own update -------------------------------------------
// One press for Update under Updates and for the release's row on the bell
// and on Home: it asks first, then sends the image's update on an AerieOS
// machine and the installer's anywhere else, each naming the version the
// page offered. This world is a container install, so what a bare-metal
// one's status says is stood in, in the same turn as the press, ahead of
// the next read.
// The job a stood-in update press answers with: followed by its toast as a
// real one is, so it is answered as a job still at work.
await page.route(/\/api\/v1\/jobs\?id=j_stood_in/, r => r.fulfill({ json: { id: 'j_stood_in', kind: 'update', running: true, error: '' } }));
await section("the controller's update: one press, asked first, on both editions", async () => {
  const sent = [], asked = [];
  await page.route('**/api/v1/nodes', async r => {
    const body = r.request().method() === 'POST' ? r.request().postDataJSON() : null;
    if (body && ['controller-update', 'os-update'].includes(body.action)){ sent.push(body); return r.fulfill({ json: { ok: true, job: 'j_stood_in' } }); }
    return r.continue();
  });
  const press = (os, answer, twice = false) => {
    page.answers.push(q => { asked.push(q); return answer; });
    return page.evaluate(async ([os, twice]) => {
      state.bare_metal = true; state.own_node = 'n_own';
      state.release = { running: '0.9.0', newer: '0.9.1', latest: '0.9.1', node: 'n_own', channel: 'normal', host: {},
                        os: os ? { version: '0.9.0', slot: 'a', next: 'a' } : {} };
      const el = document.createElement('div');
      el.innerHTML = attRow({ kind: 'release', id: 'n_own', from: '0.9.0', to: '0.9.1', key: 'release:0.9.1' });
      const link = el.querySelector('[data-brelease]');
      const went = twice ? await Promise.all([controllerUpdate(link), controllerUpdate(link)]) : [await controllerUpdate(link)];
      return { sum: el.querySelector('.bsum').textContent.replace(/\s+/g, ' ').trim(), foot: el.querySelector('.bfoot span').textContent.trim(), went };
    }, [os, twice]);
  };
  // Bare metal on another system: the installer's release, by its tag.
  const bare = await press(false, 0);
  ok(sent.length === 1 && sent[0].action === 'controller-update' && sent[0].release === 'v0.9.1' && sent[0].id === 'n_own' && bare.went[0] === true,
     `on a bare-metal install Update sends the installer's update with the version it named (${JSON.stringify(sent)})`);
  ok(asked.length === 1 && asked[0].title === 'Update the controller?' && asked[0].choices[0] === 'Update' && /open terminals drop/.test(asked[0].text) && /0\.9\.1/.test(asked[0].text),
     `...asked first, saying the version and that open terminals drop while it restarts (${JSON.stringify(asked[0])})`);
  ok(/^this install runs 0\.9\.0; Update fetches the release/.test(bare.sum) && bare.foot === "under This controller's Updates",
     `...and the bell's row says the installer's story and names the page that holds Updates (${bare.sum} | ${bare.foot})`);
  // An AerieOS machine: the image into the other slot, never the installer.
  sent.length = 0; asked.length = 0;
  const img = await press(true, 0);
  ok(sent.length === 1 && sent[0].action === 'os-update' && sent[0].release === 'v0.9.1' && img.went[0] === true,
     `on an AerieOS machine the same press sends the image's update with the version it named (${JSON.stringify(sent)})`);
  ok(asked.length === 1 && asked[0].title === 'Update the image?' && asked[0].choices[0] === 'Write the slot' && /slot not in use/.test(asked[0].text),
     `...asked in the image's words (${JSON.stringify(asked[0])})`);
  ok(/^this machine runs 0\.9\.0; Update writes the image to the slot not in use, and a restart finishes it$/.test(img.sum),
     `...and the bell's row says the image's story there (${img.sum})`);
  // Cancel sends nothing, and a second press while the first is asked is one question and one send.
  sent.length = 0; asked.length = 0;
  const no = await press(false, -1);
  ok(sent.length === 0 && no.went[0] === false, `Cancel sends nothing (${JSON.stringify(sent)})`);
  asked.length = 0;
  const two = await press(false, 0, true);
  ok(sent.length === 1 && asked.length === 1 && two.went.filter(Boolean).length === 1,
     `a double press asks once and sends once (${sent.length} sent, ${asked.length} asked, ${JSON.stringify(two.went)})`);
  await page.unroute('**/api/v1/nodes');
  await page.evaluate(() => { document.querySelectorAll('#toast .tst').forEach(t => t.remove()); return refresh(); });
});

// A slot an AerieOS machine has written and not yet booted: the Updates
// section says so as its state with the machine's Restart beside it, the
// update it covers is offered no longer, and the bell's row for it is the
// restart. Stood in as above, drawn into a box of its own.
await section("an update written to the other slot is a restart to press", async () => {
  const sent = [], asked = [];
  await page.route('**/api/v1/nodes', async r => {
    const body = r.request().method() === 'POST' ? r.request().postDataJSON() : null;
    if (body && ['reboot', 'controller-update', 'os-update'].includes(body.action)){ sent.push(body); return r.fulfill({ json: { ok: true, job: 'j_stood_in' } }); }
    return r.continue();
  });
  const draw = (nextVersion, newer = '0.9.1') => page.evaluate(([nextVersion, newer]) => {
    state.bare_metal = true; state.own_node = 'n_own';
    state.release = { running: '0.9.0', newer, latest: '0.9.1', node: 'n_own', channel: 'normal', host: {},
                      os: { version: '0.9.0', slot: 'a', next: nextVersion === null ? 'a' : 'b', next_version: nextVersion || '' } };
    document.getElementById('slotWaitsBox')?.remove();
    const el = Object.assign(document.createElement('div'), { id: 'slotWaitsBox' });
    el.innerHTML = updatesSection();
    document.body.appendChild(el);
    wireUpdates(el);
    const row = document.createElement('div');
    row.innerHTML = attRow({ kind: 'release', id: 'n_own', from: '0.9.0', to: '0.9.1', waits: true, key: 'release-restart:0.9.1' });
    return { word: updatesWord(), state: el.querySelector('[data-relwaits]')?.textContent.trim() || '',
             runs: el.querySelector('.sub').textContent.replace(/\s+/g, ' ').trim(),
             foot: [...el.querySelectorAll('.fbox:not(.relchannelbox) .ffoot button')].map(b => `${b.textContent.trim()}${b.classList.contains('primary') ? '*' : ''}${b.disabled ? ' (dead)' : ''}`),
             bell: { title: row.querySelector('.bt').textContent.trim(), sum: row.querySelector('.bsum').textContent.trim(),
                     update: !!row.querySelector('[data-brelease]'), link: row.querySelector('[data-bmachine]')?.dataset.bmachine || '' } };
  }, [nextVersion, newer]);
  const plain = await draw(null);
  ok(plain.word === '0.9.1 is out' && !plain.state && plain.foot.join() === 'Check for updates,Update from the folder,Update to 0.9.1*',
     `with nothing written the section offers the update and no restart (${plain.word}; ${plain.foot.join(', ')})`);
  const waits = await draw('0.9.1');
  ok(waits.word === 'restart to finish' && waits.state === 'AerieOS 0.9.1 is written: a restart finishes it' && /slot b holds AerieOS 0\.9\.1 for the next boot/.test(waits.runs),
     `once the slot holds the version offered, the section's head and state say a restart finishes it (${waits.word}; ${waits.state}; ${waits.runs.slice(0, 90)})`);
  ok(waits.foot.join() === 'Check for updates,Update from the folder,Restart*',
     `...with Restart in the update's place, which is offered no longer (${waits.foot.join(', ')})`);
  ok(waits.bell.title === 'A restart finishes the update to AerieOS 0.9.1' && !waits.bell.update && waits.bell.link === 'updates' && /boots next; this machine runs 0\.9\.0 until it restarts/.test(waits.bell.sum),
     `...and the bell's row for it is the restart, with the way to Updates and no Update to press (${JSON.stringify(waits.bell)})`);
  // The press is the machine's restart, asked first.
  page.answers.push(q => { asked.push(q); return 0; });
  await page.evaluate(() => document.querySelector('#slotWaitsBox [data-hostreboot]').click());
  await until(() => sent.length, 8000);
  ok(sent.length === 1 && sent[0].action === 'reboot' && sent[0].id === 'n_own' && asked.length === 1 && asked[0].title === 'Restart?',
     `Restart there asks, then restarts this machine's node (${JSON.stringify(sent)}; ${asked[0]?.title})`);
  // A newer release than the one written, or a slot whose version the node
  // does not say: the update stays on offer beside the restart.
  const later = await draw('0.9.1', '0.9.2');
  ok(later.word === '0.9.2 is out' && later.foot.join() === 'Check for updates,Update from the folder,Update to 0.9.2*,Restart',
     `a release newer than the one written is still offered, beside the restart (${later.word}; ${later.foot.join(', ')})`);
  const unsaid = await draw('');
  ok(unsaid.state === 'The update is written: a restart finishes it' && unsaid.foot.join() === 'Check for updates,Update from the folder,Update to 0.9.1*,Restart',
     `a slot whose version the node does not say keeps the update on offer and says a restart finishes what is written (${unsaid.state}; ${unsaid.foot.join(', ')})`);
  await page.unroute('**/api/v1/nodes');
  await page.evaluate(() => { document.getElementById('slotWaitsBox')?.remove(); document.querySelectorAll('#toast .tst').forEach(t => t.remove()); return refresh(); });
});

// What the Updates section says of a release this build cannot check and
// of an update the install went back from, each one sentence, with the
// release that went back still there to press. Stood in as above.
await section("Updates says a release it cannot check and an update it went back from", async () => {
  const draw = extra => page.evaluate(extra => {
    state.bare_metal = true; state.own_node = 'n_own';
    state.release = { running: '0.9.0', newer: '0.9.1', latest: '0.9.1', node: 'n_own', channel: 'normal', host: {}, os: {}, ...extra };
    const el = document.createElement('div');
    el.innerHTML = updatesSection();
    const text = q => el.querySelector(q)?.textContent.replace(/\s+/g, ' ').trim() || '';
    const b = el.querySelector('[data-relupdate]');
    return { beyond: text('[data-relbeyond]'), dim: !!el.querySelector('[data-relbeyond].dim'), back: text('[data-relback]'),
             update: b ? `${b.textContent.trim()}${b.disabled ? ' (dead)' : ''}` : '' };
  }, extra);
  const plain = await draw({});
  ok(!plain.beyond && !plain.back && plain.update === 'Update to 0.9.1', `with neither, the section says neither (${JSON.stringify(plain)})`);
  const beyond = await draw({ newer: '0.9.1-dev.7000', uncheckable: '1.0.0' });
  ok(beyond.beyond === 'A newer release, 1.0.0, is out that this build cannot check: 0.9.1-dev.7000 is the one to take first.' && beyond.dim && beyond.update === 'Update to 0.9.1-dev.7000',
     `a newer release this build holds no signer for is said in one muted sentence, with the one to take first on offer (${JSON.stringify(beyond)})`);
  const alone = await draw({ newer: '', uncheckable: '1.0.0' });
  ok(alone.beyond === 'A newer release, 1.0.0, is out that this build cannot check, and nothing it can check is out yet.' && alone.update === 'Update (dead)',
     `...and with nothing it can check, that is said and Update is dead (${JSON.stringify(alone)})`);
  const said = '0.9.1 did not come up, so this install is back on 0.9.0';
  const back = await draw({ went_back: { version: '0.9.1', on: '0.9.0', said }, newer_went_back: true });
  ok(back.back === `${said}. Update tries it again.` && back.update === 'Update to 0.9.1',
     `an update the install went back from is said in one sentence, and Update to that version stays live (${JSON.stringify(back)})`);
  const other = await draw({ newer: '0.9.2', went_back: { version: '0.9.1', on: '0.9.0', said }, newer_went_back: false });
  ok(other.back === `${said}.` && other.update === 'Update to 0.9.2',
     `...and where a later release is the one on offer, the sentence stands without the second (${JSON.stringify(other)})`);
  await page.evaluate(() => refresh());
});

// Around the controller's own update: the section links the page that says
// what the release on offer contains, says an update queued or at work as
// its state with Update dead beside it (on any page that draws it, since it
// rides the status), and Check for updates says what it found. Stood in.
await section("Updates says what a release contains, an update at work, and what a check found", async () => {
  const draw = extra => page.evaluate(extra => {
    state.bare_metal = true; state.own_node = 'n_own';
    state.release = { running: '0.9.0', newer: '0.9.1', latest: '0.9.1', at: Math.floor(Date.now() / 1000), node: 'n_own', channel: 'normal', host: {}, os: {}, ...extra };
    const el = document.createElement('div');
    el.innerHTML = updatesSection();
    const b = el.querySelector('[data-relupdate]'), a = el.querySelector('[data-relnotes]');
    return { word: updatesWord(), line: el.querySelector('.sub').textContent.replace(/\s+/g, ' ').trim(),
             notes: a ? `${a.textContent.trim()} -> ${a.getAttribute('href')}` : '',
             state: el.querySelector('[data-relupdating]')?.textContent.trim() || '', update: b ? `${b.textContent.trim()}${b.disabled ? ' (dead)' : ''}` : '' };
  }, extra);
  const linked = await draw({ newer_url: 'https://example.org/releases/v0.9.1' });
  ok(linked.notes === 'What 0.9.1 contains -> https://example.org/releases/v0.9.1' && !linked.state && linked.update === 'Update to 0.9.1',
     `the release on offer links the page that says what it contains (${JSON.stringify(linked)})`);
  const unlinked = await draw({ newer_url: 'javascript:alert(1)' });
  ok(!unlinked.notes, `...and only an https address is a link (${JSON.stringify(unlinked.notes)})`);
  const fresh = await draw({ newer: '', latest: '', at: 0 });
  ok(/the newest release is asked for a little after a start \(not checked yet\)/.test(fresh.line),
     `before the first check the line says when the newest is asked for (${fresh.line})`);
  const work = await draw({ updating: { job: 'j_1', release: '0.9.1', state: 'running' } });
  ok(work.word === 'updating' && work.state === 'The update to 0.9.1 is at work: its log is on the Jobs page' && work.update === 'Update to 0.9.1 (dead)',
     `an update at work is the head's word and the section's state, with Update dead beside it (${JSON.stringify(work)})`);
  const queued = await draw({ updating: { job: 'j_1', release: '', state: 'queued' } });
  ok(queued.state === 'An update is queued: its log is on the Jobs page', `...and one queued from a folder is said without a version (${queued.state})`);
  // The press from the bell's row sends nothing while one is at work.
  const sent = [];
  await page.route('**/api/v1/nodes', async r => {
    const body = r.request().method() === 'POST' ? r.request().postDataJSON() : null;
    if (body && ['controller-update', 'os-update'].includes(body.action)){ sent.push(body); return r.fulfill({ json: { ok: true, job: 'j_stood_in' } }); }
    if (body && body.action === 'release-check') return r.fulfill({ json: { ok: true } });
    return r.continue();
  });
  const again = await page.evaluate(async () => {
    state.release = { running: '0.9.0', newer: '0.9.1', latest: '0.9.1', node: 'n_own', channel: 'normal', host: {}, os: {}, updating: { job: 'j_1', release: '0.9.1', state: 'running' } };
    document.querySelectorAll('#toast .tst').forEach(t => t.remove());
    const went = await controllerUpdate(null);
    return { went, said: [...document.querySelectorAll('#toast .tst .tmsg')].map(t => t.textContent.trim()) };
  });
  ok(again.went === false && sent.length === 0 && again.said.some(t => /an update is at work on this machine already/.test(t)),
     `a second Update while one is at work sends nothing and says so (${JSON.stringify(again)})`);
  // Check for updates says what it found. The status is stood in for the
  // read the press makes after it.
  const checked = async rel => {
    await page.route('**/api/status*', async r => {
      const res = await r.fetch();
      const j = await res.json();
      return r.fulfill({ response: res, json: { ...j, release: rel } });
    });
    const said = await page.evaluate(async () => {
      document.querySelectorAll('#toast .tst').forEach(t => t.remove());
      document.getElementById('relCheckBox')?.remove();
      const el = Object.assign(document.createElement('div'), { id: 'relCheckBox' });
      el.innerHTML = updatesSection();
      document.body.appendChild(el);
      wireUpdates(el);
      el.querySelector('[data-relcheck]').click();
      for (let i = 0; i < 50 && !document.querySelector('#toast .tst .tmsg'); i++) await new Promise(r => setTimeout(r, 100));
      const got = [...document.querySelectorAll('#toast .tst')].map(t => `${t.classList.contains('bad') ? 'bad: ' : ''}${t.querySelector('.tmsg')?.textContent.trim()}`);
      el.remove();
      return got;
    });
    await page.unroute('**/api/status*');
    return said;
  };
  const base = { running: '0.9.0', latest: '0.9.1', node: 'n_own', channel: 'normal', host: {}, os: {}, at: Math.floor(Date.now() / 1000) };
  const out = await checked({ ...base, newer: '0.9.1' });
  ok(out.join() === '0.9.1 is out', `a check that finds a newer release says it is out (${JSON.stringify(out)})`);
  const none = await checked({ ...base, latest: '0.9.0', newer: '' });
  ok(none.join() === 'up to date: nothing newer than 0.9.0 is out', `...one that finds none says so (${JSON.stringify(none)})`);
  const failed = await checked({ ...base, latest: '', newer: '', error: 'the releases did not answer' });
  ok(failed.join() === 'bad: not checked: the releases did not answer', `...and one that did not get through says that in a sentence (${JSON.stringify(failed)})`);
  await page.unroute('**/api/v1/nodes');
  await page.evaluate(() => { document.querySelectorAll('#toast .tst').forEach(t => t.remove()); return refresh(); });
});

ok(page.errors.length === 0, `zero console errors${page.errors.length ? ': ' + page.errors.join(' | ') : ''}`);
await done(browser);
