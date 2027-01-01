#!/usr/bin/env node
// One node picker for the rail: every enrolled node is offered on every
// page of Machines, Build and Containers, the node picked on one page is
// the node on the next, no page swaps it for one of its own, no sub-tab
// goes away with the node, and a page whose feature the node lacks says so.
import { URL, launch, newPage, ok, done, ready, OWNER as H, section } from './lib.mjs';

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 900 } });
await page.goto(URL);
await ready(page);

const base = URL.replace(/\/$/, '');
const call = async (path, body, headers = H) => {
  const r = await fetch(base + path, body === undefined ? { headers } : { method: 'POST', headers, body: JSON.stringify(body) });
  const t = await r.text();
  return { status: r.status, ...(t ? JSON.parse(t) : {}) };
};

// A node that has enrolled, with nothing a page of the rail needs (no
// Docker, no VM host, no adb, no Android tools), and one that has not
// enrolled yet: the two a page is most tempted to leave out.
const bare = await call('/api/v1/nodes', { action: 'enroll', name: 'barebox' });
const shipped = (await call('/api/v1/nodes')).agent || {};
const en = await call('/api/v1/agent/enroll', { census: { cpu: 2, mem_mb: 2048, os: 'linux x86_64 Debian', system: 'linux', arch: 'x86_64', sandbox: true, administers: true, features: {} },
                                                version: shipped.version, digest: shipped.digest, user: 'bb' },
                      { Authorization: 'Bearer ' + bare.token, 'Content-Type': 'application/json' });
const waiting = await call('/api/v1/nodes', { action: 'enroll', name: 'waitbox' });
ok(en.ok && waiting.id, 'a node with nothing installed is enrolled, and another is waiting to enroll');

// Every page of the three groups that is a node's, as the rail offers them.
const pages = await page.evaluate(async () => {
  await nodesKnown();
  return railGroups().filter(g => GROUP_HEADS[g.key]).flatMap(g => g.tools.filter(([k]) => NODE_PICKED[k] && !PRESSED.has(k) && railAllows(k)).map(([k]) => [g.key, k]));
});
ok(pages.length >= 7 && ['machines', 'build', 'containers'].every(g => pages.some(p => p[0] === g)),
   `the rail's three groups hold pages that are a node's (${pages.map(p => p.join('/')).join(', ')})`);

const at = async ([group, tool]) => {
  await page.evaluate(([g, t]) => railGo(g, t), [group, tool]);
  await page.waitForFunction(k => tabOf(panes[0])?.kind === k && document.querySelector('.pane .bar #ndPick'), tool, { timeout: 20000 });
  // The two nodes made a moment ago are among its options once the page has
  // read the list again: the first page looked at was read with the list from
  // before them (two of the three) in a whole run. One a page leaves out is
  // still missing when this gives up, and the check below says so.
  await page.waitForFunction(ids => { const o = [...document.querySelectorAll('.pane .bar #ndPick option')].map(x => x.value); return ids.every(i => o.includes(i)); },
    [bare.id, waiting.id], { timeout: 20000 }).catch(() => {});
  // The page's own read lands, and anything it would do to the node with it.
  await page.waitForTimeout(1200);
  return page.evaluate(() => ({ picks: [...document.querySelectorAll('.pane .bar #ndPick option')].map(o => o.value), disabled: [...document.querySelectorAll('.pane .bar #ndPick option')].filter(o => o.disabled).length,
    value: document.querySelector('.pane .bar #ndPick').value, tabs: [...document.querySelectorAll('.pane .bar [data-subnav]')].map(b => b.dataset.subnav).join(),
    said: (document.querySelector('.pane .doc.on')?.textContent || '').replace(/\s+/g, ' ').trim().length }));
};

await section('Every node is offered on every page', async () => {
  const seen = {};
  for (const p of pages) seen[p.join('/')] = await at(p);
  const first = seen[pages[0].join('/')].picks.join();
  const odd = Object.entries(seen).filter(([, v]) => v.picks.join() !== first || v.disabled).map(([k, v]) => `${k}: ${v.picks.length} (${v.disabled} dead)`);
  ok(seen[pages[0].join('/')].picks.includes(bare.id) && seen[pages[0].join('/')].picks.includes(waiting.id) && !odd.length,
     `each page's picker offers the same nodes, the one with nothing installed and the one not yet enrolled among them, none of them dead (${first.split(',').length} nodes; ${odd.join('; ') || 'all the same'})`);
});

for (const [name, id] of [['a node with nothing a page needs', bare.id], ['a node that has not enrolled', waiting.id]]){
  await section(`The pick stays on ${name}`, async () => {
    await at(pages[0]);
    await page.selectOption('.pane .bar #ndPick', id);
    await page.waitForTimeout(800);
    const tabsWith = {}, moved = [], silent = [];
    // There and back again: across the groups in order, then in reverse.
    let n = 0;
    for (const p of [...pages, ...[...pages].reverse()]){
      const got = await at(p);
      // Pictures of each page for a look by eye, where a folder is named for them.
      if (process.env.AERIE_SHOT_DIR && n++ < pages.length) await page.screenshot({ path: `${process.env.AERIE_SHOT_DIR}/${id === bare.id ? 'bare' : 'waiting'}-${p.join('-')}-${process.env.DASHBOARD_TEST_ENGINE || 'chromium'}.png` });
      if (got.value !== id) moved.push(`${p.join('/')}: ${got.value}`);
      if (!got.said) silent.push(p.join('/'));
      tabsWith[p[0]] = got.tabs;
    }
    ok(!moved.length, `going from page to page and group to group leaves the node picked (${moved.join('; ') || 'never moved'})`);
    ok(!silent.length, `every page says something for it (${silent.join(', ') || 'none blank'})`);
    return tabsWith;
  });
}

// No sub-tab goes away with the node: each group's row is the same on the
// node that has everything the fixture has and on the one with nothing.
await section('No sub-tab goes away with the node', async () => {
  const rows = async id => {
    await at(pages[0]);
    await page.selectOption('.pane .bar #ndPick', id);
    const out = {};
    for (const g of ['machines', 'build', 'containers']) out[g] = (await at(pages.find(p => p[0] === g))).tabs;
    return out;
  };
  const other = (await at(pages[0])).picks.find(v => v !== bare.id && v !== waiting.id) || bare.id;
  const full = await rows(other), none = await rows(bare.id), wait = await rows(waiting.id);
  ok(JSON.stringify(full) === JSON.stringify(none) && JSON.stringify(full) === JSON.stringify(wait),
     `each group's sub-tabs are the same whichever node is picked (${JSON.stringify(full)})`);
});

// What a page lacks for the node is said on the page and on its sub-tab.
await section('A page says what the node lacks', async () => {
  await at(['containers', 'vms']);
  await page.selectOption('.pane .bar #ndPick', bare.id);
  await page.evaluate(async () => { await loadVms(); drawPanes(); });
  await page.waitForTimeout(600);
  const vm = await page.evaluate(() => (document.querySelector('.vmtab .vmnone')?.textContent || '').replace(/\s+/g, ' ').trim());
  ok(/VM host/.test(vm), `the VMs page says a node has no VM host (${vm.slice(0, 80)})`);
  await at(['machines', 'storage']);
  await page.selectOption('.pane .bar #ndPick', waiting.id);
  await page.waitForFunction(() => document.querySelector('.pane .doc.on .nodelacks'), null, { timeout: 15000 });
  const st = await page.evaluate(() => ({ said: document.querySelector('.pane .doc.on .nodelacks').textContent.trim(), value: document.querySelector('.pane .bar #ndPick').value }));
  ok(/waitbox has not enrolled yet/.test(st.said) && st.value === waiting.id,
     `Storage says a node that has not enrolled has nothing to read yet, and keeps it picked (${st.said})`);
});

await done(browser);
