#!/usr/bin/env node
// The VMs page: a node with VM host installed, enrolled here by hand
// with its census; New VM queues the node's vm job and the row says so; the
// agent's result and its census make the row running with its address; Stop,
// a snapshot and Remove each a vm job; a session's aerie vm is held to its
// project's Make VMs dial (deny refuses, ask goes to the bell, auto does it),
// and a session never makes Windows.
import { URL, launch, newPage, ok, done, ready, DIR, until, OWNER as H, asSession, REPO, section } from './lib.mjs';
import { execFileSync } from 'node:child_process';
import { join } from 'node:path';

const KEY = 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGJ0ZXN0a2V5Zm9ydGhldm1tYW5hZ2VydGVzdHMx test';

const browser = await launch();
// Pictures of the page for a look by eye, where a folder is named for them.
const shot = async (p, name) => { if (process.env.AERIE_SHOT_DIR) await p.screenshot({ path: `${process.env.AERIE_SHOT_DIR}/${name}-${process.env.DASHBOARD_TEST_ENGINE || 'chromium'}.png` }); };
const page = await newPage(browser, { viewport: { width: 1280, height: 900 } });
await page.goto(URL);
await ready(page);

const base = URL.replace(/\/$/, '');
const call = async (path, body, headers = H) => {
  const r = await fetch(base + path, body === undefined ? { headers } : { method: 'POST', headers, body: JSON.stringify(body) });
  // An agent poll with no work for it may answer nothing at all.
  const t = await r.text();
  return { status: r.status, ...(t ? JSON.parse(t) : {}) };
};

// The page is a tool of the Containers group, beside Containers.
ok(await page.evaluate(() => railGroups().some(g => g.key === 'containers' && g.tools.map(([k]) => k).join() === 'docker,vms,clusters')),
   'the rail offers VMs in the Containers group, beside Containers and Kubernetes');
await page.evaluate(() => openVmsTab());
await page.waitForSelector('.vmtab .vmnone', { timeout: 15000 });
ok(/No node has VM host yet/.test(await page.$eval('.vmtab .vmnone', e => e.textContent)) && await page.$eval('#bVmNew', b => b.disabled),
   'with no VM host anywhere the page says where it is installed, and New VM sleeps');

// A node with VM host installed: enrolled with its census, as an agent would.
const minted = await call('/api/v1/nodes', { action: 'enroll', name: 'kvmbox' });
const shipped = (await call('/api/v1/nodes')).agent || {};
const CENSUS = { cpu: 8, mem_mb: 32768, os: 'linux x86_64 Ubuntu', system: 'linux', arch: 'x86_64', sandbox: true, administers: true,
                 features: { vmhost: { installed: true, kvm: true, libvirt: '12.0.0' }, firewall: { installed: false } },
                 vm_pool: { free_mb: 400000, total_mb: 500000 }, vms: [] };
const en = await call('/api/v1/agent/enroll', { census: CENSUS, version: shipped.version, digest: shipped.digest, user: 'bb' },
                      { Authorization: 'Bearer ' + minted.token, 'Content-Type': 'application/json' });
const AH = { Authorization: 'Bearer ' + en.token, 'Content-Type': 'application/json' };
const agent = (verb, body) => call('/api/v1/agent/' + verb, body, AH);
const hello = vms => agent('hello', { census: { ...CENSUS, vms }, version: shipped.version, digest: shipped.digest });
await hello([]);
ok(en.ok, 'a node with VM host installed is enrolled');
await call('/api/prefs', { project: 'alpha', nodes: [minted.id], node: minted.id });

// The page is a node's, as the Containers page is: the group's picker and
// its state pill stand over it, it carries no picker of its own, a node
// without VM host says so with the way to it, and one pick drives both pages.
await section('The header picks the node, as on Containers', async () => {
  await page.evaluate(async () => { await loadVms(); drawPanes(); });
  await page.waitForFunction(id => [...document.querySelectorAll('.pane .bar #ndPick option')].some(o => o.value === id), minted.id, { timeout: 20000 });
  const picks = await page.$$eval('.pane .bar #ndPick option', os => os.map(o => [o.value, o.textContent]));
  ok(picks.some(([v]) => v === minted.id) && !await page.$('#vmPickNode') && !await page.$('.pane .bar .pname'),
     `the VMs page wears the group's node picker, not the group's name, and has no picker of its own (${picks.map(p => p[1]).join(', ')})`);
  const other = picks.find(([v]) => v && v !== minted.id);
  if (other){
    await page.selectOption('.pane .bar #ndPick', other[0]);
    await page.waitForSelector('.vmtab .vmnohost', { timeout: 15000 });
    const said = await page.evaluate(() => ({ page: document.querySelector('.vmtab .vmnohost').textContent.replace(/\s+/g, ' ').trim(),
      tab: document.querySelector('.pane .bar [data-subnav="vms"]')?.className || '', why: saidOf(document.querySelector('.pane .bar [data-subnav="vms"]')),
      link: document.querySelector('.vmtab .vmnohost a')?.getAttribute('href') || '' }));
    await shot(page, 'vms-no-host');
    ok(/VM host is not installed on this node/.test(said.page) && /kvmbox has it/.test(said.page) && /\boff\b/.test(said.tab)
       && /VM host is not installed/.test(said.why) && said.link.includes(encodeURIComponent(other[0])),
       `a node without VM host says so on the page and on its sub-tab, with the way to install it and who has it (${JSON.stringify(said)})`);
  }
  await page.selectOption('.pane .bar #ndPick', minted.id);
  await page.waitForFunction(() => document.querySelector('#bVmNew') && !document.querySelector('#bVmNew').disabled && !document.querySelector('.vmtab .vmnohost'), null, { timeout: 15000 });
  const head = await page.evaluate(() => ({ pill: document.querySelector('.pane .bar .ndstate')?.textContent.trim() || '',
    vms: vmsNode, docker: dockerNode, off: /\boff\b/.test(document.querySelector('.pane .bar [data-subnav="vms"]')?.className || '') }));
  ok(head.pill && head.vms === minted.id && head.docker === minted.id && !head.off,
     `picked, the header says the node's state beside it and the Containers page follows the same node (${JSON.stringify(head)})`);
});

// VM host's settings are behind the page's gear, in its control row: a card
// under the gear with the tick and Apply, asleep until the tick differs from
// what is saved; a repaint keeps the card and the tick, a press elsewhere
// shuts it and drops the tick, and only Apply writes it.
await section("VM host's settings are behind the VMs page's gear, written by Apply", async () => {
  const G = '.vmtab .docbarrow [data-pgear="vmhost"]';
  const S = `${G} [data-vmhost="${minted.id}"]`;
  await page.waitForSelector(`${G} > button`, { timeout: 15000 });
  const lanOf = async () => ((await call('/api/v1/nodes')).nodes || []).find(x => x.id === minted.id)?.config?.vm_lan === true;
  const said = () => page.$eval(G, e => ({ open: !e.querySelector('.pgearpop').hidden, on: e.querySelector('[data-vmhostlan]').checked,
    apply: !e.querySelector('[data-pgapply]').disabled }));
  const shut0 = await said();
  ok(!await page.$('.vmtab section.vmhost'), 'no section of settings under the list of VMs');
  await page.click(`${G} > button`);
  const head = await page.$eval(`${G} .pgtitle`, e => e.textContent.trim());
  const lan0 = await said();
  const box = await page.$eval(`${G} .pgearpop`, e => { const r = e.getBoundingClientRect(); return { w: r.width, h: r.height, in: r.left >= 0 && r.right <= innerWidth && r.bottom <= innerHeight }; });
  await page.click(`${S} [data-vmhostlan]`);
  const staged = await said();
  const unsaved = await lanOf();
  await page.evaluate(async () => { await loadVms(); drawPanes(); });
  const kept = await said();
  await shot(page, 'vms-host-settings');
  // On a phone the card is under its gear still, inside the screen.
  await page.setViewportSize({ width: 393, height: 852 });
  await page.waitForTimeout(400);
  const phone = await page.$eval(`${G} .pgearpop`, e => { const r = e.getBoundingClientRect(); return { shown: !e.hidden, in: r.left >= 0 && r.right <= innerWidth && r.bottom <= innerHeight, w: Math.round(r.width) }; });
  await shot(page, 'vms-host-settings-393');
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.waitForTimeout(400);
  ok(phone.shown && phone.in && phone.w >= 200, `at a phone's width the card is inside the screen (${JSON.stringify(phone)})`);
  await page.click('.vmtab #vmSearch');
  const dropped = await said();
  await page.click(`${G} > button`);
  await page.click(`${S} [data-vmhostlan]`);
  await page.click(`${G} [data-pgapply]`);
  const wrote = await until(lanOf, 10000, 250);
  await page.waitForFunction(sel => document.querySelector(sel + ' .pgearpop')?.hidden === true, G, { timeout: 10000 }).catch(() => {});
  const after = await said();
  ok(/VM host on kvmbox/.test(head) && !shut0.open && lan0.open && !lan0.on && !lan0.apply && box.in && box.w > 150 && staged.on && staged.apply
     && !unsaved && kept.open && kept.on && kept.apply && !dropped.open && !dropped.on && !dropped.apply && wrote && !after.open && after.on && !after.apply,
     `its VMs' reach of the LAN is a tick in the gear's card: nothing is written on the tick, a repaint keeps the card, a press elsewhere drops it, and Apply writes it and shuts the card (${JSON.stringify({ head, shut0, lan0, box, staged, unsaved, kept, dropped, wrote, after })})`);
  // A person who may not change that node has no gear: the setting behind it is the node's.
  const gone = await page.evaluate(async sel => {
    const real = vmsData, was = real.hosts.map(h => h.may), shown = async want => {
      for (let i = 0; i < 40 && !!document.querySelector(sel) !== want; i++) await new Promise(r => setTimeout(r, 50));
      return !!document.querySelector(sel); };
    vmsData = { ...real, can: {}, hosts: real.hosts.map(h => ({ ...h, may: false })) }; render();
    const none = !await shown(false);
    // ...and one who may, with VMs Write nowhere, has the gear alone.
    vmsData = { ...real, can: {} }; render();
    const alone = await shown(true) && !document.querySelector('#bVmNew');
    vmsData = real; render();
    return { was, none, alone, back: await shown(true) && !!document.querySelector('#bVmNew') }; }, G);
  ok(gone.was.every(x => x === true) && gone.none && gone.alone && gone.back, `...and it is there for whoever may change that node and nobody else (${JSON.stringify(gone)})`);
  // A node without VM host has no such section.
  const other = await page.$$eval('.pane .bar #ndPick option', (os, id) => os.map(o => o.value).find(v => v && v !== id) || '', minted.id);
  if (other){
    await page.selectOption('.pane .bar #ndPick', other);
    await page.waitForSelector('.vmtab .vmnohost', { timeout: 15000 });
    ok(!await page.$('.vmtab [data-pgear]'), 'a node without VM host shows no gear');
    await page.selectOption('.pane .bar #ndPick', minted.id);
    await page.waitForSelector(`${G} > button`, { timeout: 15000 });
  }
  await call('/api/v1/nodes', { action: 'vm-lan', id: minted.id, on: false });
  await page.evaluate(async () => { await loadVms(); drawPanes(); });
});

// One pick carries across the rail's groups: the node picked on Containers
// is the one Build and Machines open on, a pick there comes back here, and
// a reload keeps it.
await section('The node picked carries from one group of the rail to the next', async () => {
  const at = async (group, tool) => {
    await page.evaluate(([g, t]) => railGo(g, t), [group, tool]);
    await page.waitForFunction(k => tabOf(panes[0])?.kind === k && document.querySelector('.pane .bar #ndPick'), tool, { timeout: 20000 });
    await page.waitForTimeout(400);
    return page.$eval('.pane .bar #ndPick', s => s.value);
  };
  const build = await at('build', 'library'), machines = await at('machines', 'nodes');
  ok(build === minted.id && machines === minted.id,
     `the node picked on Containers is the one Build and Machines open on (${JSON.stringify({ build, machines, picked: minted.id })})`);
  const other = await page.$$eval('.pane .bar #ndPick option', (os, id) => os.map(o => o.value).find(v => v && v !== id) || '', minted.id);
  if (other){
    await page.selectOption('.pane .bar #ndPick', other);
    const back = await at('containers', 'vms'), lib = await at('build', 'library');
    ok(back === other && lib === other, `a pick on Machines comes back to Containers and to Build (${JSON.stringify({ back, lib, other })})`);
  }
  await at('containers', 'vms');
  await page.selectOption('.pane .bar #ndPick', minted.id);
  await page.reload();
  await ready(page);
  const kept = await at('build', 'library');
  ok(kept === minted.id && await page.evaluate(() => localStorage.getItem('bb.node')) === minted.id,
     `the pick is kept in the browser for every group, across a reload (${kept})`);
  await at('containers', 'vms');
  await page.evaluate(async () => { await loadVms(); drawPanes(); });
  await page.waitForFunction(() => document.querySelector('#bVmNew') && !document.querySelector('#bVmNew').disabled, null, { timeout: 15000 });
});

// New VM, from the page's dialog.
await page.evaluate(async () => { await loadVms(); });
await page.waitForFunction(() => document.querySelector('#bVmNew') && !document.querySelector('#bVmNew').disabled, null, { timeout: 15000 });
await page.click('#bVmNew');
await page.waitForSelector('#vmnewmodal:not([hidden]) #vmName', { timeout: 10000 });
const offered = await page.$$eval('#vmOs option', os => os.map(o => o.value));
ok(offered.includes('debian-13') && offered.includes('ubuntu-24.04') && !offered.includes('windows-11'),
   `New VM offers the catalog's operating systems and not a person's one (${offered.join(', ')})`);
await page.fill('#vmName', 'db');
await page.selectOption('#vmProject', 'alpha');
await page.selectOption('#vmOs', 'debian-13');
// Make it with no key is refused, and the reason is where it can be read,
// above the dialog's footer, not behind it.
await page.click('#vmGo');
await page.waitForFunction(() => !document.getElementById('vmWhyF').hidden, null, { timeout: 10000 });
const seen = await page.evaluate(() => { const w = document.getElementById('vmWhy').getBoundingClientRect();
  const f = document.querySelector('#vmnewmodal .foot, #vmnewmodal .dlgfoot, #vmnewmodal footer')?.getBoundingClientRect();
  return { text: document.getElementById('vmWhy').textContent, bottom: Math.round(w.bottom), foot: f ? Math.round(f.top) : innerHeight }; });
ok(/ssh public key/.test(seen.text) && seen.bottom <= seen.foot,
   `a refused Make it says why where it can be read, above the dialog's foot (${JSON.stringify(seen)})`);
// ...and the press is given back whole: live, its word showing, no ring and
// no word of the press left as its name.
const goBack = await page.$eval('#vmGo', b => ({ dead: b.disabled, busy: b.getAttribute('aria-busy'), ring: b.classList.contains('working'), word: b.textContent.trim(), said: b.getAttribute('aria-label') }));
ok(goBack.dead === false && !goBack.busy && !goBack.ring && goBack.word === 'Make it' && goBack.said !== 'Making',
   `...and Make it is given back as it was, with no ring left on it (${JSON.stringify(goBack)})`);
await page.fill('#vmKey', KEY);
await page.click('#vmGo');
const job = await until(async () => ((await call('/api/v1/jobs?active=1')).jobs || []).find(x => x.type === 'vm'), 10000, 250);
ok(job?.spec?.action === 'create' && job.spec.domain === 'bbvm-alpha-db' && job.spec.image.url.startsWith('https://cloud.debian.org/')
   && job.spec.subnet === '10.232.0.0/24' && job.node === minted.id,
   `Make it queues the node's vm job: create, its domain, the image and the space's network (${JSON.stringify({ a: job?.spec?.action, d: job?.spec?.domain, s: job?.spec?.subnet })})`);
await page.waitForFunction(() => /being made/.test(document.querySelector('.vmtab [data-vm-key="alpha/db"]')?.textContent || ''), null, { timeout: 15000 });
ok(await page.$eval('.vmtab', e => !!e.querySelector('.dmcard .dmgroup') && /alpha/.test(e.querySelector('.dmgroup').textContent)),
   '...and the row stands in its space\'s card, being made');
// ...the space's, never the repository's: alpha's
// space renamed (a session there holds it from a move) heads alpha's VMs
// by the space's new name, and its own again when renamed back.
await section("A VM stands under its repository's space, named as the space", async () => {
  const key = (((await call('/api/status')).projects || []).find(p => p.name === 'alpha') || {}).project;
  const was = ((await call('/api/status')).repos || {})[key]?.name;
  const rn = await call('/api/repos', { action: 'rename', key, to: 'Fleet' });
  await page.evaluate(() => refresh());
  let last = null;
  const fleet = await until(async () => {
    const r = last = await page.evaluate(async k => { await refresh(); drawPanes(); return { heads: [...document.querySelectorAll('.vmtab .dmgroup b')].map(b => b.textContent.trim()),
      space: state?.repos?.[k]?.name, repo: projLabel('alpha') }; }, key);
    return r.heads.includes('Fleet') ? r : null;
  }, 15000, 300);
  ok(rn.status === 200 && fleet && fleet.space === 'Fleet',
     `a VM stands under its repository's space, named as the space (${JSON.stringify(fleet || last)} ${rn.error || ''})`);
  await call('/api/repos', { action: 'rename', key, to: was });
  await page.evaluate(() => refresh());
});
// What it cannot take while it is made is drawn dead, never left out, and
// the row says why.
const making = await page.$eval('.vmtab [data-vm-key="alpha/db"]', e => ({
  start: e.querySelector('[data-vm="start"]')?.disabled, why: e.querySelector('.vmwait')?.textContent || '' }));
ok(making.start === true && /wait until it is made/.test(making.why),
   `...its Start drawn dead while it is made, the row saying why (${JSON.stringify(making)})`);

// The agent takes it, it succeeds, and its census says it runs with an address.
const took = await agent('work', { running: [], wait: 0 });
await agent('result', { job: took.id, state: 'succeeded', exit: 0 });
await hello([{ name: 'bbvm-alpha-db', state: 'running', ip: '10.232.0.12', vcpus: 2, mem_mb: 2048, snapshots: ['clean'] }]);
await page.evaluate(async () => { await loadVms(); });
await page.waitForFunction(() => /10\.232\.0\.12/.test(document.querySelector('.vmtab [data-vm-key="alpha/db"]')?.textContent || ''), null, { timeout: 15000 });
const row = await page.$eval('.vmtab [data-vm-key="alpha/db"]', e => ({ text: e.textContent.replace(/\s+/g, ' '),
  pill: e.querySelector('.dmpill')?.className, stop: !!e.querySelector('[data-vm="stop"]'), con: !!e.querySelector('[data-vmcon]'),
  snap: !!e.querySelector('.vmsnap [data-vm="revert"]') }));
ok(/running/.test(row.text) && /ok/.test(row.pill) && /ssh builder@10\.232\.0\.12/.test(row.text) && /Debian 13/.test(row.text)
   && /kvmbox/.test(row.text) && row.stop && row.con && row.snap,
   `once made it runs: its pill, how to reach it, its OS and node, Stop, Console and its snapshot with Revert (${row.text.slice(0, 120)})`);
// Domains the node's libvirt has that AerieOS did not make:
// an administrator reads them under Not AerieOS's, by name, state
// and size, with Clone into a space alone to press, and the tiles count
// AerieOS's own.
await agent('hello', { census: { ...CENSUS, vms: [{ name: 'bbvm-alpha-db', state: 'running', ip: '10.232.0.12', vcpus: 2, mem_mb: 2048, snapshots: ['clean'] }],
                                 vms_other: [{ name: 'win11', state: 'running', vcpus: 4, mem_mb: 8192 }, { name: 'old-box', state: 'stopped', vcpus: 1, mem_mb: 512 }] },
                       version: shipped.version, digest: shipped.digest });
await page.evaluate(async () => { await loadVms(); });
await page.waitForSelector('.vmtab .vmothers', { timeout: 15000 });
const foreign = await page.evaluate(() => ({
  rows: [...document.querySelectorAll('.vmtab .vmother')].map(r => r.textContent.replace(/\s+/g, ' ').trim()),
  buttons: document.querySelectorAll('.vmtab .vmothers button').length,
  // Clone into a space: live on the stopped one, dead with
  // why on the running one, and nothing else to press.
  clone: [...document.querySelectorAll('.vmtab .vmothers [data-vmclone]')].map(b => `${b.dataset.vmfrom}:${b.disabled ? 'dead' : 'live'}`),
  running: document.querySelector('.vmtab .pgline')?.textContent.replace(/\s+/g, ' ') || '',
}));
ok(foreign.rows.length === 2 && /win11 ?running/.test(foreign.rows[0]) && /4 vCPU · 8 GB/.test(foreign.rows[0]) && foreign.buttons === 2
   && JSON.stringify(foreign.clone) === '["win11:dead","old-box:live"]' && /shut it down to clone it/.test(foreign.rows[0]) && /1 running/.test(foreign.running),
   `the domains AerieOS did not make are listed under Not AerieOS's with Clone alone, live once stopped, and not counted (${JSON.stringify(foreign).slice(0, 200)})`);
await hello([{ name: 'bbvm-alpha-db', state: 'running', ip: '10.232.0.12', vcpus: 2, mem_mb: 2048, snapshots: ['clean'] }]);
await page.evaluate(async () => { await loadVms(); });
await page.waitForFunction(() => !document.querySelector('.vmtab .vmothers'), null, { timeout: 15000 });
ok(true, '...and the list goes with the next census that has none');

// A Stop its system did not take (an installer with no ACPI daemon) is said
// on the row after a while, pointing at Force stop.
await page.evaluate(() => { vmStopAsked['alpha/db'] = Date.now() - 60000; readMoved('vms'); drawPanes(); });
await page.waitForFunction(() => /asked to shut down/.test(document.querySelector('.vmtab [data-vm-key="alpha/db"]')?.textContent || ''), null, { timeout: 10000 }).catch(() => {});
const ignored = await page.evaluate(() => {
  const t = document.querySelector('.vmtab [data-vm-key="alpha/db"]')?.textContent || '';
  delete vmStopAsked['alpha/db']; readMoved('vms'); drawPanes();
  return t;
});
ok(/asked to shut down .* still running/.test(ignored) && /Force stop/.test(ignored),
   `a Stop the VM's system ignored is said on its row, with Force stop named (${(ignored.match(/asked to shut down[^.]*/) || [''])[0]})`);

await shot(page, 'vms-page');
if (process.env.AERIE_SHOT_DIR){
  await page.setViewportSize({ width: 393, height: 852 });
  await page.waitForTimeout(600);
  await shot(page, 'vms-page-393');
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.evaluate(() => openDocker());
  await page.waitForTimeout(1500);
  await shot(page, 'containers-page');
  await page.evaluate(() => openVmsTab());
  await page.waitForTimeout(800);
}
// The notebook's VMs view: the project's own VMs, beside Docker in
// its Ship group, drawn from the page's rows, with New VM in its head.
await page.evaluate(() => openNotebook('alpha', 'vms'));
await page.waitForFunction(() => /1 running of 1/.test((document.querySelector('.nbview[data-view="vms"] #nvHint')?.textContent || '').replace(/\s+/g, ' ')), null, { timeout: 15000 });
const nv = await page.evaluate(() => {
  const v = document.querySelector('.nbview[data-view="vms"]');
  return { ship: [...document.querySelectorAll('.nbsub [data-in="ship"]')].map(b => b.dataset.v).join(),
           row: !!v.querySelector('[data-vm-key="alpha/db"]'), newVm: !v.querySelector('#nvNew').hidden };
});
ok(nv.ship === 'artifacts,docker,vms,kubernetes,signing' && nv.row && nv.newVm,
   `a space's notebook has VMs beside Docker in Ship, its own VM's row and New VM in its head (${JSON.stringify(nv)})`);
// ...in the Docker view's shape: Cards and List at the head of its control
// row, the one choice the VMs page keeps, and the node its VMs are on said
// there before what a session may do.
const nvShape = await page.evaluate(() => {
  const v = document.querySelector('.nbview[data-view="vms"]');
  const said = v.querySelector('.nbhead .nbsaidslot')?.textContent.replace(/\s+/g, ' ').trim() || '';
  const seg = [...v.querySelectorAll('.nbhead #nvSeg [data-vmview]')].map(b => b.dataset.vmview + (b.classList.contains('on') ? '*' : ''));
  v.querySelector('#nvSeg [data-vmview="list"]').click();
  const list = { tbl: !!v.querySelector('#nvList .tbl [data-vm-key="alpha/db"]'), on: v.querySelector('#nvSeg [data-vmview="list"]').classList.contains('on'), kept: vmView };
  v.querySelector('#nvSeg [data-vmview="cards"]').click();
  return { said, seg, list, cards: !v.querySelector('#nvList .tbl') && !!v.querySelector('#nvList [data-vm-key="alpha/db"]'), kept: vmView };
});
await shot(page, 'notebook-vms');
if (process.env.AERIE_SHOT_DIR){
  await page.evaluate(() => openNotebook('alpha', 'docker'));
  await page.waitForTimeout(1500);
  await shot(page, 'notebook-docker');
  await page.evaluate(() => openNotebook('alpha', 'vms'));
  await page.waitForTimeout(600);
}
// ...and its VMs page button opens the page on that node, the group's picker with it.
const nvGo = await page.evaluate(async id => {
  groupPick(railGroups().find(g => g.key === 'containers'), (nodesList || []).map(n => n.id).find(v => v !== id && v !== 'local') || id);
  document.querySelector('.nbview[data-view="vms"] #nvOpen').click();
  await new Promise(r => setTimeout(r, 1500));
  const got = { kind: tabOf(panes[0])?.kind, node: vmsNode, pick: document.querySelector('.pane .bar #ndPick')?.value, row: !!document.querySelector('.vmtab [data-vm-key="alpha/db"]') };
  openNotebook('alpha', 'vms');
  return got;
}, minted.id);
ok(nvGo.kind === 'vms' && nvGo.node === minted.id && nvGo.pick === minted.id && nvGo.row,
   `the view's VMs page button opens the page on the node its VMs are on, whatever the group had picked (${JSON.stringify(nvGo)})`);
await page.waitForFunction(() => document.querySelector('.nbview[data-view="vms"] #nvSeg [data-vmview]'), null, { timeout: 15000 });
ok(/^on kvmbox · a session here/.test(nvShape.said) && nvShape.seg.join() === 'cards*,list' && nvShape.list.tbl && nvShape.list.on && nvShape.list.kept === 'list'
   && nvShape.cards && nvShape.kept === 'cards',
   `the notebook's VMs view says its node and switches between cards and a list, as its Docker view does (${JSON.stringify(nvShape)})`);
// Its VMs may be on more than one node: one band of chips narrows the view
// to a node, as the Docker view's does, and on one
// node there is no band.
const nvChips = await page.evaluate(() => {
  const nb = getNotebook('alpha').nb, v = document.querySelector('.nbview[data-view="vms"]');
  const read = () => ({ chips: [...v.querySelectorAll('#nvChips .chip')].map(c => c.textContent.replace(/\s+/g, ' ').trim() + (c.classList.contains('on') ? '*' : '')),
                        band: !v.querySelector('#nvChips').parentElement.hidden, rows: v.querySelectorAll('#nvList [data-vm-key]').length,
                        hint: v.querySelector('#nvHint').textContent.replace(/\s+/g, ' ') });
  const one = read(), was = vmsData.vms;
  const mine = was.find(x => x.project === 'alpha');
  vmsData.vms = [...was, { ...mine, key: 'alpha/far', name: 'far', node: 'n_far', node_name: 'farbox', state: 'shut off' }];
  nbCoreDrawVms(nb);
  const two = read();
  v.querySelector('#nvChips [data-nvnode="n_far"]').click();
  const far = read();
  vmsData.vms = was; nb.nvNode = '';
  nbCoreDrawVms(nb);
  return { one, two, far, back: read() };
});
ok(!nvChips.one.band && nvChips.two.band && nvChips.two.chips.length === 3 && /^All\s*2\*$/.test(nvChips.two.chips[0]) && nvChips.two.chips.some(c => /^farbox\s*1$/.test(c))
   && nvChips.two.rows === 2 && nvChips.far.rows === 1 && /0 running of 1 VM/.test(nvChips.far.hint) && nvChips.far.chips.some(c => /^farbox\s*1\*$/.test(c)) && !nvChips.back.band,
   `the notebook's VMs view draws no chips on one node, and on two a band of All and a chip a node that narrows the rows and the count (${JSON.stringify(nvChips.two.chips)}; ${nvChips.far.rows} row, ${nvChips.far.hint.slice(0, 40)})`);
await page.evaluate(() => openVmsTab());
await page.waitForSelector('.vmtab [data-vm-key="alpha/db"]', { timeout: 10000 });

// The head is Containers': the search, Cards and List
// as their pictures at a desk, and New VM; List draws each VM as a line
// that opens into its card, and Cards brings the card back.
const head = await page.$eval('.vmtab .docbarrow', b => ({ search: !!b.querySelector('#vmSearch'), newVm: !!b.querySelector('#bVmNew'),
  icons: [...b.querySelectorAll('.dmviewseg [data-vmview]')].map(x => !!x.querySelector('svg') && x.textContent.trim() === '' && x.getAttribute('aria-label')).join() }));
ok(head.search && head.newVm && head.icons === 'Cards,List', `the VMs page's head has the search, Cards and List as pictures, and New VM (${JSON.stringify(head)})`);
// Typed again if the page's own reload redrew the box under the typing.
for (let i = 0; i < 3 && await page.evaluate(() => vmsSearch) !== 'zzz-no-such-vm'; i++){
  await page.fill('.pane .doc.on .vmtab #vmSearch', 'zzz-no-such-vm');
  await page.waitForFunction(() => vmsSearch === 'zzz-no-such-vm', null, { timeout: 5000 }).catch(() => {});
}
const narrowed = await page.waitForFunction(() => !document.querySelector('.pane .doc.on .vmtab [data-vm-key="alpha/db"]') && /No VM matches/.test(document.querySelector('.pane .doc.on .vmtab')?.textContent || ''), null, { timeout: 5000 }).then(() => true, () => false);
const said = await page.evaluate(() => ({ q: vmsSearch, live: TABKINDS.vms.live(), focus: document.activeElement?.id, text: document.querySelector('.vmtab')?.textContent.replace(/\s+/g, ' ').slice(0, 160) }));
ok(narrowed && said.focus === 'vmSearch', `the search narrows the VMs as it is typed, keeping its focus (B368; ${JSON.stringify(said)})`);
await page.fill('.pane .doc.on .vmtab #vmSearch', '');
await page.waitForSelector('.vmtab [data-vm-key="alpha/db"]', { timeout: 5000 });
const top = await page.$eval('.vmtab', t => ({ tiles: [...t.querySelectorAll('.pgline .pgl')].map(x => x.textContent.replace(/^\s*\d+\s*/, '').split(' ')[0]).join(),
  chips: [...t.querySelectorAll('[data-vmchip]')].map(c => c.textContent.replace(/\d+$/, '').trim()) }));
ok(/^running,spaces?,snapshots?/.test(top.tiles), `the VMs page's status line counts what runs, its spaces and snapshots, as Containers' does (${JSON.stringify(top)})`);
if (top.chips.length > 2){
  const other = await page.$eval('.vmtab [data-vmchip]:not([data-vmchip=""]):not([data-vmchip="alpha"])', c => c.dataset.vmchip);
  await page.click(`.vmtab [data-vmchip="${other}"]`);
  await page.waitForFunction(() => !document.querySelector('.vmtab [data-vm-key="alpha/db"]'), null, { timeout: 5000 });
  ok(true, `...and a space's chip narrows the VMs to its own (${top.chips.join(', ')})`);
  await page.click('.vmtab [data-vmchip=""]');
  await page.waitForSelector('.vmtab [data-vm-key="alpha/db"]', { timeout: 5000 });
} else ok(top.chips.length === 0, `...with no chips while only one space has VMs (${top.chips.join(', ')})`);
await page.click('.vmtab [data-vmview="list"]');
await page.waitForSelector('.vmtab .dmtbl details.dmline[data-vm-key="alpha/db"] > summary', { timeout: 5000 });
const line = await page.$eval('.vmtab details.dmline[data-vm-key="alpha/db"]', d => ({ open: d.open, sum: d.querySelector('summary').textContent.replace(/\s+/g, ' ').trim() }));
ok(!line.open && /^db/.test(line.sum), `List draws a VM as one line, shut (${JSON.stringify(line)})`);
await page.click('.vmtab details.dmline[data-vm-key="alpha/db"] > summary');
ok(await page.$eval('.vmtab details.dmline[data-vm-key="alpha/db"]', d => d.open && !!d.querySelector('.dmbody .dmacts')), '...which opens into its card');
await page.click('.vmtab [data-vmview="cards"]');
await page.waitForSelector('.vmtab div.row[data-vm-key="alpha/db"] .dmacts', { timeout: 5000 });

// Stop and Revert are vm jobs too; Remove asks first.
page.dialogs.length = 0;
await page.click('.vmtab [data-vm-key="alpha/db"] .dmacts [data-vm="stop"]:not([data-force])');
const stop = await until(async () => ((await call('/api/v1/jobs?active=1')).jobs || []).find(x => x.type === 'vm' && x.spec?.action === 'stop'), 10000, 250);
ok(stop && !stop.spec.force, 'Stop queues a shutdown, not a pulled plug');
// From the press the row says stopping, its Stop dead and Force stop not:
// the job ends as soon as the guest is asked, long before it is off.
await page.evaluate(async () => { await loadVms(); });
await page.waitForFunction(() => /stopping/.test(document.querySelector('.vmtab [data-vm-key="alpha/db"] .dmpill')?.textContent || ''), null, { timeout: 10000 }).catch(() => {});
const going = await page.$eval('.vmtab [data-vm-key="alpha/db"]', e => ({ pill: e.querySelector('.dmpill')?.textContent,
  stop: e.querySelector('[data-vm="stop"]:not([data-force])')?.disabled, force: e.querySelector('[data-vm="stop"][data-force]')?.disabled }));
ok(going.pill === 'stopping' && going.stop === true && going.force === false,
   `...and its row says stopping from the press, Stop dead and Force stop live (${JSON.stringify(going)})`);
// The node says it is off the moment it is, with that part of its census
// alone, and the row follows with no hello.
const part = await agent('part', { part: { vms: [{ name: 'bbvm-alpha-db', state: 'shut off', vcpus: 2, mem_mb: 2048, snapshots: ['clean'] }] } });
await page.evaluate(async () => { await loadVms(); });
await page.waitForFunction(() => /shut off/.test(document.querySelector('.vmtab [data-vm-key="alpha/db"] .dmpill')?.textContent || ''), null, { timeout: 10000 }).catch(() => {});
const off = await page.$eval('.vmtab [data-vm-key="alpha/db"]', e => ({ pill: e.querySelector('.dmpill')?.textContent, start: e.querySelector('[data-vm="start"]')?.disabled }));
ok(JSON.stringify(part.took) === '["vms"]' && off.pill === 'shut off' && off.start === false,
   `a node's part of its census (its VMs alone) lands on the row at once: off, with Start to press (${JSON.stringify({ part, off })})`);
await agent('part', { part: { vms: [{ name: 'bbvm-alpha-db', state: 'running', ip: '10.232.0.12', vcpus: 2, mem_mb: 2048, snapshots: ['clean'] }] } });
await call('/api/v1/jobs', { action: 'cancel', id: stop?.id });
await page.evaluate(async () => { await loadVms(); });
await page.waitForSelector('.vmtab [data-vm-key="alpha/db"] .vmsnap [data-vm="revert"]', { timeout: 10000 });
await page.click('.vmtab [data-vm-key="alpha/db"] .vmsnap [data-vm="revert"]');
const rv = await until(async () => ((await call('/api/v1/jobs?active=1')).jobs || []).find(x => x.type === 'vm' && x.spec?.action === 'revert'), 10000, 250);
ok(page.dialogs.some(d => /Revert db to clean/.test(d)) && rv?.spec?.snapshot === 'clean',
   `Revert asks, then queues the revert to that snapshot (${rv?.spec?.snapshot})`);
await call('/api/v1/jobs', { action: 'cancel', id: rv?.id });

// A session's aerie vm, held to its project's dial.
const tok = execFileSync('bash', [`${REPO}/scripts/aerie`, 'users', 'token', 'alpha', 'test'],
  { encoding: 'utf8', env: { ...process.env, DASHBOARD_STATE: `${DIR}/state`, WORKSPACE: `${DIR}/ws` } }).trim();
const S = asSession(tok);
const denied = await call('/api/vms', { action: 'new', name: 'w1', os: 'debian', keys: [KEY], why: 'a test box' }, S);
ok(denied.status === 403 && /Make VMs is deny/.test(denied.error || ''), `at deny a session's aerie vm is refused, naming the setting (${denied.error})`);
await call('/api/prefs', { project: 'alpha', makevms: 'ask' });
const asked = await call('/api/vms', { action: 'new', name: 'w1', os: 'debian', keys: [KEY], why: 'a test box' }, S);
const bell = ((await call('/api/phone')).asks || []).find(a => a.id === asked.id);
ok(asked.id && bell?.kind === 'vm' && /vm add w1 --os debian/.test((bell.cmd || []).join(' ')),
   `at ask it waits on the bell with the verb shown (${(bell?.cmd || []).join(' ')})`);
await call('/api/phone', { action: 'deny', id: asked.id });
await call('/api/prefs', { project: 'alpha', makevms: 'auto' });
const win = await call('/api/vms', { action: 'new', name: 'w2', os: 'windows', keys: [KEY], why: 'x' }, S);
ok(/a person's to do/.test(win.error || ''), `even at auto a session does not make Windows (${win.error})`);
const other = await call('/api/vms', { action: 'new', project: 'beta', name: 'x', os: 'debian', keys: [KEY], why: 'x' }, S);
ok(other.status === 403 && /alpha's VMs alone/.test(other.error || ''), "a session works on its own space's VMs alone");
const madeNow = await call('/api/vms', { action: 'new', name: 'w3', os: 'ubuntu 24.04', keys: [KEY], why: 'x' }, S);
ok(madeNow.ok && madeNow.domain === 'bbvm-alpha-w3', `at auto its own space's VM is made now (${madeNow.domain || madeNow.error})`);
await call('/api/prefs', { project: 'alpha', makevms: 'deny' });

// Remove asks, says what goes, and its job's success takes the record.
page.dialogs.length = 0;
await page.evaluate(async () => { await loadVms(); });
await page.click('.vmtab [data-vm-key="alpha/db"] .actbar .more > button');
const vmMenu = await page.evaluate(() => { const m = document.querySelector('.vmtab [data-vm-key="alpha/db"] .actbar .more > .actmenu');
  return { open: !!m && !m.hidden, items: m ? [...m.querySelectorAll('button')].map(b => b.textContent.trim()) : [] }; });
// Its page wired none of its menus, so the ⋯ opened nothing and Restart,
// Force stop and Remove were out of reach.
ok(vmMenu.open && vmMenu.items.length > 0, `a VM's ⋯ opens its menu (${JSON.stringify(vmMenu)})`);
await page.keyboard.press('Escape');
const removed = await page.evaluate(async () => (await postJSON('/api/vms', { action: 'remove', project: 'alpha', name: 'db' })));
ok(removed.ok, 'Remove queues its vm job');
for (let i = 0; i < 4; i++){
  const w = await agent('work', { running: [], wait: 0 });
  if (!w?.id) break;
  await agent('result', { job: w.id, state: 'succeeded', exit: 0 });
}
const left = (await call('/api/vms')).vms.map(v => v.key);
ok(!left.includes('alpha/db'), `...and once it has run the record is gone (${left.join(', ')})`);
// A console tab whose VM went while no page watched it is dropped once the
// records are read; a page opening with one reads them itself.
const reaped = await page.evaluate(async () => {
  tabs.push({id: 'vmc-gone', kind: 'term', arg: 'vm:alpha:db', label: 'console db'});
  vmsData = null; vmsAskedForConsoles = false;
  vmConsolesChecked();
  for (let i = 0; i < 40 && tabs.some(t => t.id === 'vmc-gone'); i++) await new Promise(r => setTimeout(r, 100));
  return !tabs.some(t => t.id === 'vmc-gone');
});
ok(reaped, 'a console tab whose VM is gone leaves the dock once the records are read');
// A Console taken over: the owner's or an administrator's,
// said in the page's data as which projects it may happen on.
const take = await call('/api/vms', { action: 'console-take', project: 'alpha', name: 'db' });
ok(take.ok && (await call('/api/vms')).take?.alpha === true, `the owner may take a VM's Console over (${JSON.stringify(take)})`);

// From an installer: an ISO on the node is offered under From, and
// picking it trades the key and the node box for the firmware.
await agent('hello', { census: { ...CENSUS, vms: [], vm_isos: [{ name: 'ubuntu-26.04-live-server-amd64.iso', mb: 3100 }] },
                       version: shipped.version, digest: shipped.digest });
await page.evaluate(async () => { await loadVms(); });
await page.click('#bVmNew');
await page.waitForSelector('#vmnewmodal:not([hidden]) #vmName', { timeout: 10000 });
const froms = await page.$$eval('#vmOs option', os => os.map(o => o.value));
ok(froms.includes('iso:ubuntu-26.04-live-server-amd64.iso') && froms.includes('iso-add'),
   `New VM's From offers the node's ISO and Add an ISO (${froms.filter(f => f.startsWith('iso')).join(', ')})`);
await page.selectOption('#vmOs', 'iso-add');
ok(await page.$eval('#vmIsoAdd', e => !e.hidden) && await page.$eval('#vmGo', b => b.disabled),
   '...Add an ISO unrolls its address and SHA-256, and Make it waits');
await page.selectOption('#vmOs', 'iso:ubuntu-26.04-live-server-amd64.iso');
ok(await page.$eval('#vmCloud', e => e.hidden) && await page.$eval('#vmFwRow', e => !e.hidden),
   '...an ISO picked hides the key and Make it a node, and asks for the firmware');
await page.fill('#vmName', 'inst');
await page.selectOption('#vmProject', 'alpha');
await page.click('#vmGo');
const inst = await until(async () => ((await call('/api/v1/jobs?active=1')).jobs || []).find(x => x.type === 'vm' && x.spec?.domain === 'bbvm-alpha-inst'), 10000, 250);
ok(inst?.spec?.installer?.iso === 'ubuntu-26.04-live-server-amd64.iso' && inst.spec.boot === 'uefi' && !inst.spec.image,
   `...and Make it queues a create from the ISO, UEFI, with no image (${JSON.stringify(inst?.spec?.installer)})`);

// A VM's settings: the row says what it was given and that it starts with
// its host; Settings… on a stopped VM draws the starts-with-its-host tick
// and the host's thread pairs and devices, and one Save writes them all; a
// running VM's hardware is drawn asleep while its tick stays live.
const took2 = await agent('work', { running: [], wait: 0 });
await agent('result', { job: took2.id, state: 'succeeded', exit: 0 });
await agent('hello', { census: { ...CENSUS, vm_host: { cpus: [[0, 4], [1, 5]], iommu: true,
    usb: [{ vendor: '0x046d', product: '0xc52b', name: 'Logitech Receiver' }],
    pci: [{ addr: '0000:01:00.0', class: '0x030000', vendor: '0x10de', device: '0x2484', group: '14', driver: 'nvidia' }] },
  vms: [{ name: 'bbvm-alpha-inst', state: 'stopped', vcpus: 2, mem_mb: 2048, snapshots: [], autostart: true,
          hw: { cpuset: [0, 4], net: 'project', devices: [] } }] }, version: shipped.version, digest: shipped.digest });
await page.evaluate(async () => { await loadVms(); });
await page.waitForFunction(() => /pinned to threads 0, 4/.test(document.querySelector('.vmtab [data-vm-key="alpha/inst"]')?.textContent || ''), null, { timeout: 15000 });
ok(await page.$eval('.vmtab [data-vm-key="alpha/inst"]', r => /starts with its host/.test(r.querySelector('.vmauto')?.textContent || '') && !r.querySelector('input[type=checkbox]')),
   'a VM pinned to host threads says so on its row, and that it starts with its host, with no tick on the row to write it');
await page.evaluate(() => openVmHardware(vmsData.vms.find(v => v.name === 'inst')));
await page.waitForSelector('#vmhwmodal:not([hidden]) #vmHwCpus', { timeout: 10000 });
const hwd = await page.$eval('#vmhwmodal', m => ({ pairs: [...m.querySelectorAll('[data-cpus]')].map(c => c.dataset.cpus + (c.checked ? '*' : '')),
  usb: !!m.querySelector('[data-usb="0x046d:0xc52b"]'), dump: !!m.querySelector('[data-vbios="0000:01:00.0"]') }));
ok(hwd.pairs.join() === '0,4*,1,5' && hwd.usb && hwd.dump && await page.$eval('#vmSetAuto', c => c.checked),
   `Settings… draws its starts-with-its-host tick, the host's thread pairs with its own ticked, its USB device, and Dump vBIOS beside the GPU (${JSON.stringify(hwd)})`);
await page.click('#vmSetAuto');
const noAuto = ((await call('/api/v1/jobs?active=1')).jobs || []).some(x => x.type === 'vm' && x.spec?.action === 'autostart');
await page.click('#vmhwmodal [data-cpus="0,4"]');
await page.fill('#vmHwMemMax', '4');
await page.click('#vmHwGo');
const hwj = await until(async () => ((await call('/api/v1/jobs?active=1')).jobs || []).find(x => x.type === 'vm' && x.spec?.action === 'hardware'), 10000, 250);
const autoj = ((await call('/api/v1/jobs?active=1')).jobs || []).find(x => x.type === 'vm' && x.spec?.action === 'autostart');
ok(!noAuto && hwj && hwj.spec.hw.cpuset.length === 0 && hwj.spec.hw.mem_max_mb === 4096 && hwj.spec.hw.net === 'project' && autoj?.spec?.on === false,
   `the tick writes nothing, and Save queues both: it no longer starts with its host, and the hardware job unpinned, a 4 GB ceiling, its space's network (${JSON.stringify({ hw: hwj?.spec?.hw, auto: autoj?.spec })})`);
await agent('hello', { census: { ...CENSUS, vms: [{ name: 'bbvm-alpha-inst', state: 'running', vcpus: 2, mem_mb: 2048, snapshots: [], autostart: false,
  hw: { cpuset: [], net: 'project', devices: [] } }] }, version: shipped.version, digest: shipped.digest });
await page.evaluate(async () => { await loadVms(); });
await page.waitForFunction(() => vmsData.vms.find(v => v.name === 'inst')?.state === 'running', null, { timeout: 15000 });
await page.evaluate(() => openVmHardware(vmsData.vms.find(v => v.name === 'inst')));
await page.waitForSelector('#vmhwmodal:not([hidden]) #vmSetAuto', { timeout: 10000 });
const run = await page.$eval('#vmhwmodal', m => ({ asleep: !!m.querySelector('.vmhwset')?.disabled, tick: !m.querySelector('#vmSetAuto').disabled,
  said: /changes once it is shut down/.test(m.textContent) }));
await shot(page, 'vms-settings-running');
ok(run.asleep && run.tick && run.said, `a running VM's Settings… keeps its tick live and its hardware asleep, saying why (${JSON.stringify(run)})`);
await page.click('#vmHwCancel');
await call('/api/v1/nodes', { action: 'retire', id: minted.id });
await done(browser);
