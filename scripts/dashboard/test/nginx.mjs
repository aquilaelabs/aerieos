#!/usr/bin/env node
// The nginx tab: one reverse proxy per node, AerieOS's own. A
// section per node with its routes and certificate; Save keeps them, Deploy
// writes the container from them on the node and builds it, Remove takes it
// off; and the Enroll dialog's tick puts nginx on a node the moment it
// enrolls. The harness's sandbox node is the node, and its stub docker reads
// the generated compose file the way a daemon would.
import { URL, launch, newPage, ok, done, ready, DIR, api, section, jobEnd, patience, holdPoll, freePoll } from './lib.mjs';
import { readFileSync, writeFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
// Poll fn until it answers something other than null, or give up.
const until = async (fn, ms = 15000, step = 200) => {
  const end = Date.now() + ms;
  while (Date.now() < end){ const v = await fn(); if (v !== null && v !== undefined) return v; await new Promise(r => setTimeout(r, step)); }   // the loop's own period
  return null;
};

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 900 } });
await page.goto(URL);
await ready(page);

const base = URL.replace(/\/$/, '');

// A service's page, beside Installed in the Machines group
// (it was the Containers group's), for an account that
// reads the Nodes tab.
ok(await page.evaluate(() => railGroups().some(g => g.key === 'containers' && g.tools.map(([k]) => k).join() === 'docker,vms,clusters')
                              && groupOf('nginx')?.key === 'machines' && groupOf('scanners')?.key === 'machines' && railAllows('nginx')),
   'nginx and the Scanners are pages of the Machines group, beside Installed, and Containers holds Containers, VMs and Kubernetes');
await page.evaluate(() => openNginxTab());
await page.waitForSelector('.nginxtab [data-ngnode]', { timeout: 15000 });
const sandbox = await page.evaluate(() => (nginxList || []).find(n => n.name === 'sandbox'));
ok(sandbox && !sandbox.deployed && sandbox.routes.length === 0 && !Object.keys(sandbox.certs || {}).length,
   `the tab lists the sandbox node with no nginx on it yet (${JSON.stringify(sandbox && [sandbox.deployed, sandbox.routes])})`);
// One node at a time, picked in the bar like Toolchains.
ok(await page.$eval('.pane .bar label.pick select#ndPick', s => [...s.options].some(o => o.textContent === 'sandbox')),
   'the bar picks the node, as Toolchains does');
await page.selectOption('.pane .bar #ndPick', sandbox.node);
const sect = `.nginxtab [data-ngnode="${sandbox.node}"]`;
await page.waitForSelector(sect, { timeout: 10000 });
ok(await page.$eval(sect, s => /not deployed/.test(s.querySelector('.toolstate .pill').textContent)
     && s.querySelector('.pghead [data-ngdeploy]') && !document.querySelector('.nginxtab .docbarrow:not([hidden])') && !s.querySelector('[data-ngremove]')
     && !s.querySelector('[data-ngsave]') && !s.querySelector('[data-ngadd]') && !s.querySelector('#ngCert')),
   '...its state row says so, with Deploy alone in its head and no bar (R178): no routes or certificates before nginx is there (R181)');

// Routes kept before Deploy, as the Enroll dialog's tick has them for a node
// that has not said hello yet: the server keeps them, and Deploy brings
// them up.
const kept = await api('/api/nginx', { action: 'save', node: sandbox.node, routes: [{ host: 'www.example.com', path: '/', port: 8080, tls: true }] });
const saved = await api('/api/nginx');
const row = saved.nodes.find(n => n.node === sandbox.node);
ok(kept.ok && row.routes.length === 1 && row.routes[0].host === 'www.example.com' && row.routes[0].port === 8080 && row.routes[0].tls === true
   && !row.deployed,
   `a route saved before Deploy is kept on the controller, with nothing deployed yet (${JSON.stringify(row.routes)})`);
await page.evaluate(() => loadNginx());
await page.waitForFunction(id => /1 route and 0 certificates/.test(document.querySelector(`.nginxtab [data-ngnode="${id}"] .toolstate`)?.textContent || ''), sandbox.node, { timeout: 10000 });
ok(true, '...and the undeployed node says Deploy will bring that route up');
// A read that fails says so in one line with Try again, which reads
// again; the page was one red line until its token moved, which is rare.
await section("a failed read says so with Try again, which reads again", async () => {
  await page.route('**/api/nginx', r => r.request().method() === 'GET' ? r.fulfill({ status: 502, body: '' }) : r.continue());
  await page.evaluate(() => loadNginx());
  await page.waitForSelector('.nginxtab .readfail [data-readagain]', { timeout: 10000 });
  const said = await page.$eval('.nginxtab .readfail', e => e.textContent.replace(/\s+/g, ' ').trim());
  await page.unroute('**/api/nginx');
  // Pressed where it is: a read of the page's own landing first under a
  // gate's load drew the section in its place, and a click waiting for the
  // button gave up a minute later. Either way the page comes back.
  await holdPoll(page);
  await page.evaluate(() => document.querySelector('.nginxtab .readfail [data-readagain]')?.click());
  await page.waitForSelector(sect, { timeout: 10000 });
  await freePoll(page);
  ok(/^the controller answered 502.*Try again$/.test(said) && !await page.$('.nginxtab .readfail'),
     `the failure is one line with Try again, and the press brings the page back (${said})`);
});
// Written from elsewhere (a Docker row's Add route, bb, another browser),
// the open tab re-reads by the revisions token, not by its Refresh.
await section("Written from elsewhere", async () => {
  const two = [...row.routes, { host: 'two.example.com', path: '/', port: 8081, tls: false }];
  await api('/api/nginx', { action: 'save', node: sandbox.node, routes: two });
  const came = await page.waitForFunction(id => document.querySelectorAll(`.nginxtab [data-ngnode="${id}"] .ngrec`).length === 2
      || /2 routes/.test(document.querySelector(`.nginxtab [data-ngnode="${id}"] .toolstate`)?.textContent || ''),
    sandbox.node, { timeout: 15000 }).then(() => true, () => false);
  ok(came, 'a route saved from elsewhere shows on the open tab within a poll, with no Refresh pressed');
  await api('/api/nginx', { action: 'save', node: sandbox.node, routes: row.routes });
  await page.waitForFunction(id => /1 route/.test(document.querySelector(`.nginxtab [data-ngnode="${id}"] .toolstate`)?.textContent || ''),
    sandbox.node, { timeout: 15000 });
});
// A hostname typed in the route row: the last choice
// of the pick turns it into a box, and the name saved joins Hostnames.
await section("A hostname typed in the route row", async () => {
  const typed = await api('/api/nginx', { action: 'save', node: sandbox.node, routes: [...row.routes, { host: 'typed.example.com', path: '/', port: 8082, tls: false }] });
  const lists = (await api('/api/nginx')).nodes.map(n => [n.node, (n.hostnames || []).map(h => h.name)]);
  ok(typed.ok && lists.find(([id]) => id === sandbox.node)[1].includes('typed.example.com'),
     'a route saved with a name not on the list puts it on its node\'s list');
  ok(lists.every(([id, names]) => id === sandbox.node || !names.includes('typed.example.com')),
     `...and on no other node's: a hostname is a node's own (${JSON.stringify(lists)})`);
  // Before Deploy the section draws no route rows, so the pick is read as
  // its function draws it.
  ok(await page.evaluate(() => /value="__type"[^>]*>type a hostname/.test(nginxHostPick({ host: '' }))),
     '...and the hostname pick offers to type one');
  // ...and a row typed into is drawn as the box again, with what was typed
  // (a redraw from the poll handed the pulldown back mid-word).
  ok(await page.evaluate(() => /^<input data-ng="host" value="turing"/.test(nginxHostPick({ host: 'turing', typed: true }).trim())),
     '...and draws a row typed into as the box again, carrying the letters so far');
  await api('/api/nginx', { action: 'save', node: sandbox.node, routes: row.routes });
  await api('/api/nginx', { action: 'host-remove', name: 'typed.example.com' });
});
ok(/a port on the node/.test((await api('/api/nginx', { action: 'save', node: sandbox.node, routes: [{ host: 'x.example.com', port: 'eighty' }] })).error || ''),
   'a route with no port is refused by name');
ok(/PEM/.test((await api('/api/nginx', { action: 'save', node: sandbox.node, routes: row.routes, cert: 'not a cert', key: 'nor a key' })).error || ''),
   '...and a certificate that is not one');

// Deploy: the container is written from the routes and built on the node.
await page.click('.nginxtab .pghead [data-ngdeploy]');
await page.waitForFunction(id => (nginxList || []).find(n => n.node === id)?.deployed, sandbox.node, { timeout: 20000 });
const rec = JSON.parse(readFileSync(`${DIR}/state/devapps.json`, 'utf8'))['nginx-sandbox'];
const written = await api('/api/container', { action: 'read', name: 'nginx-sandbox' });
ok(rec?.main?.source === 'file' && rec.main.node === sandbox.node && rec.main.for === 'System'
   && /network_mode: host/.test(written.compose || '') && /container_name: nginx-sandbox/.test(written.compose || '') && /www\.example\.com/.test(written.compose || '')
   && /proxy_pass http:\/\/127\.0\.0\.1:8080/.test(written.compose || ''),
   `Deploy writes nginx-sandbox on the node as System's, AerieOS's own (R180), its compose carrying the config inline (${JSON.stringify(rec?.main).slice(0, 80)})`);
// System is the deployment's to set and nobody's to pick: the owner verb
// refuses the word however it is asked.
const sysPick = await api('/api/dockerctl', { action: 'owner', container: 'nginx-sandbox', owner: 'System', node: sandbox.node });
ok(/no space called System|AerieOS's own/.test(sysPick.error || ''),
   `...and no picker puts a container under System (${(sysPick.error || 'allowed').slice(0, 60)})`);
// The section is drawn after the answer lands, so its Remove is waited
// for rather than read the moment the list moved.
await page.waitForSelector(`${sect} [data-ngremove]`, { timeout: 15000 });
ok(await page.$eval(sect, s => /deployed/.test(s.querySelector('.toolstate .pill').textContent) && /1 route/.test(s.querySelector('.toolstate').textContent)
     && s.querySelector('[data-ngremove]') && !document.querySelector('.nginxtab [data-ngdeploy]')),
   '...and the state row now says so, with Remove in place of Deploy');
// A Save rebuilds it, and a read between its down and its up said "deployed,
// down" over a container on its way back: while its job runs the
// line says rebuilding, and down only when nothing is bringing it back.
await section("A Save rebuilds it, and a read between its down and its up said \"deployed", async () => {
  const pills = await page.evaluate(id => {
    const n = (nginxList || []).find(x => x.node === id);
    const pill = st => (nginxBody({ ...n, state: st }).match(/<span class="pill[^"]*">([^<]*)<\/span>/) || [])[1];
    return [pill({ running: false, job: { running: true } }), pill({ running: false, job: null }), pill({ running: true })];
  }, sandbox.node);
  ok(pills.join(' | ') === 'deployed, rebuilding | deployed, down | deployed',
     `the state line says rebuilding while its job runs, and down only when nothing is bringing it back (${pills.join(' | ')})`);
});
ok(/already on the Containers page/.test((await api('/api/nginx', { action: 'deploy', node: sandbox.node })).error || ''),
   'a second Deploy is refused');
// The deployed page in sections: Hostnames, Routes,
// Certificates and Image, each its state in its head; the routes a table
// of records, each read-only with its Edit, no Save until one is open
// (the record-lists rule); Remove apart at the foot; the certificate form
// rolled up until Add a certificate, its Add asleep until a pair is pasted,
// Cancel rolling it back.
await section("The deployed page in sections", async () => {
  const shape = await page.$eval(sect, s => ({
    sects: [...s.querySelectorAll(':scope > details.sect')].map(d => `${d.querySelector('.t').textContent}:${d.querySelector('.sst')?.textContent || ''}`),
    save: s.querySelectorAll('details[data-sect="nginx:routes"] .ngrecords .ngrec [data-ngedit]').length === 1
      && !s.querySelector('details[data-sect="nginx:routes"] [data-ngsave]') && !s.querySelector('.ngform'),
    foot: !!s.querySelector(':scope > .field .ngfoot [data-ngremove]') && !s.querySelector('details.sect [data-ngremove]'),
    form: s.querySelector('.ngcertform').hidden }));
  ok(shape.sects.map(x => x.split(':')[0]).join() === 'Image,Hostnames,Routes,Certificates' && /1 route/.test(shape.sects[2])
     && shape.save && shape.foot && shape.form,
     `the deployed page is four sections with their states, the route a record with its Edit and no Save, Remove apart, and the certificate form rolled up (${shape.sects.join(' | ')})`);
  await page.click(`${sect} [data-ngcertopen]`);
  await page.waitForFunction(s => !document.querySelector(s + ' .ngcertform').hidden, sect, { timeout: 5000 });
  // Unrolled, its slide over: the form puts the caret in its first box as
  // the slide ends, and on a slow machine that landed after the second box
  // had been typed in and took the caret back from it (the gate of 14 Nov).
  await page.waitForFunction(() => document.activeElement?.id === 'ngCert', null, { timeout: 10000 }).catch(() => {});
  const asleep = await page.$eval(`${sect} [data-ngcertsave]`, b => b.disabled);
  await page.fill(`${sect} #ngCert`, '-----BEGIN CERTIFICATE-----');
  await page.fill(`${sect} #ngKey`, '-----BEGIN PRIVATE KEY-----');
  const awake = await page.$eval(`${sect} [data-ngcertsave]`, b => !b.disabled);
  const routesQuiet = !(await page.$(`${sect} .ngform`));
  // ...and the box being pasted in keeps its caret when a read draws the
  // page again under it: the focus went with the old box, and a
  // paste landing in that moment went nowhere, leaving Add asleep.
  await page.focus(`${sect} #ngKey`);
  await page.evaluate(() => { readMoved('nginx'); drawPanes(); });
  await page.keyboard.press('End');
  await page.keyboard.type('x');
  const caret = await page.evaluate(id => ({ at: document.activeElement?.id, key: nginxDraft[id]?.key }), sandbox.node);
  ok(caret.at === 'ngKey' && caret.key === '-----BEGIN PRIVATE KEY-----x',
     `...and the box being pasted in keeps its caret across a redraw (${JSON.stringify(caret)})`);
  await page.click(`${sect} [data-ngcertcancel]`);
  await page.waitForFunction(s => document.querySelector(s + ' .ngcertform').hidden && !document.querySelector(s + ' #ngCert').value, sect, { timeout: 5000 });
  ok(asleep && awake && routesQuiet,
     `Add a certificate unrolls the form, its Add waking once a pair is pasted and no route's form opening, and Cancel rolls it back empty (${JSON.stringify({ asleep, awake, routesQuiet })})`);
});

// On the deployed form, a route typed: Save wakes, and Save keeps it and
// rebuilds nginx; then the route list is put back as it was.
// The hostname is made once on the node's list, then picked on the route.
// A hostname half typed survives the page being read and drawn again under
// it, the caret with it: its box was drawn empty by every re-read,
// and under load one landed between the typing and the press, so Add added
// nothing and this waited out its time.
await page.click(`${sect} [data-nghostnew]`);
await page.keyboard.type('api.exam');
await page.evaluate(() => loadNginx());
await page.evaluate(() => { readMoved('nginx'); drawPanes(); });
await section("a hostname being typed is still in its box after the page is read and drawn again, and typ", async () => {
  const half = await page.$eval(`${sect} [data-nghostnew]`, b => b.value);
  await page.evaluate(() => loadNginx());
  const at = await page.evaluate(() => document.activeElement?.matches('[data-nghostnew]'));
  await page.keyboard.type('ple.com');
  const whole = await page.$eval(`${sect} [data-nghostnew]`, b => b.value);
  ok(half === 'api.exam' && whole === 'api.example.com',
     `a hostname being typed is still in its box after the page is read and drawn again, and typing goes on in it (${JSON.stringify({ half, at, whole })})`);
});
// The tab's reads held back, as real machines' daemons hold them: the name is
// on the list and the button free as the answer lands, not when the read does.
await section("a hostname added is on the list before the tab is read again", async () => {
  let held = 0;
  const slow = async r => { held++; if (r.request().method() === 'GET') await new Promise(f => setTimeout(f, 4000)); await r.continue().catch(() => {}); held--; };
  await page.route('**/api/nginx', slow);
  await page.fill(`${sect} [data-nghostnew]`, 'api.example.com');
  await page.click(`${sect} [data-nghostadd]`);
  const quick = await page.waitForFunction(s => !!document.querySelector(s + ' .nghost [data-nghostrm="api.example.com"]')
      && document.querySelector(s + ' [data-nghostnew]')?.value === '' && document.querySelector(s + ' [data-nghostadd]')?.disabled === false,
      sect, { timeout: 3000, polling: 'raf' }).then(() => true, () => false);
  ok(quick, 'a hostname added is on the list, its box empty and Add free, before the tab is read again');
  await until(() => held === 0 ? true : null, 30000);
  await page.unroute('**/api/nginx', slow);
  const tone = await page.evaluate(node => {
    nginxLanded({ action: 'host-add', node }, { ok: true, node, hostnames: nginxHosts(), note: 'www.example.com is routed on another too' });
    return [...document.querySelectorAll('#toast .tst')].find(t => /routed on another too/.test(t.textContent))?.className || 'none';
  }, sandbox.node);
  ok(/\binfo\b/.test(tone), `...and a name another node routes is said as a word, not as a failure (${tone})`);
});
await page.waitForFunction(() => nginxHosts().some(h => h.name === 'api.example.com'), null, { timeout: 15000 });
await page.waitForSelector(`${sect} .nghost [data-nghostrm="api.example.com"]`, { timeout: 15000 });
// The row is drawn as the answer lands and the box emptied by the press's
// own redraw a moment after: waited for, then read.
await page.waitForFunction(s => document.querySelector(s + ' [data-nghostnew]')?.value === '', sect, { timeout: 5000 }).catch(() => {});
ok(await page.$eval(`${sect} [data-nghostnew]`, b => b.value === ''),
   'a hostname added to the list is on it, with Delete while nothing routes it, and the box is empty for the next');
// Its Delete asks first, as a route's does: a no leaves it on the list.
await section('deleting a hostname asks first', async () => {
  const asked = page.dialogs.length;
  page.answers.push(-1);
  await page.click(`${sect} .nghost [data-nghostrm="api.example.com"]`);
  for (let i = 0; i < 100 && page.dialogs.length <= asked; i++) await new Promise(r => setTimeout(r, 100));
  ok(/Delete the hostname api\.example\.com\?/.test(page.dialogs[asked] || '')
     && await page.evaluate(() => nginxHosts().some(h => h.name === 'api.example.com')),
     `a hostname's Delete asks first, and a no leaves it on the list (${page.dialogs[asked] || 'nothing asked'})`);
});
await page.click(`${sect} [data-ngadd]`);
const fresh = `${sect} .ngform[data-i="-1"]`;
await page.waitForSelector(fresh, { timeout: 5000 });
ok(await page.$eval(`${fresh} [data-ng="host"]`, el => el.tagName === 'SELECT'
     && [...el.options].some(o => o.value === 'api.example.com') && [...el.options].some(o => o.value === '*'))
   && await page.$eval(sect, s => s.querySelector('.ngrecords > .row:not(.thead)')?.matches('.ngrec.open[data-i="-1"]') && s.querySelector('[data-ngadd]').disabled),
   '...and Add route opens a form at the table\'s top, its hostname picked from that list, every name (*) beside it');
await page.selectOption(`${fresh} [data-ng="host"]`, 'api.example.com');
const asleepNew = await page.$eval(`${fresh} [data-ngsave]`, b => b.disabled);
await page.fill(`${fresh} [data-ng="port"]`, '8081');
ok(asleepNew && await page.$eval(`${fresh} [data-ngsave]`, b => !b.disabled) && !(await page.$(`${fresh} [data-ngdel]`)),
   'the form\'s Save wakes once it has a hostname and a port, and a new route has no Delete');
await page.click(`${fresh} [data-ngsave]`);
await page.waitForFunction(id => (nginxList || []).find(n => n.node === id)?.routes?.length === 2, sandbox.node, { timeout: 15000 });
const savedRoutes = (await api('/api/nginx')).nodes.find(n => n.node === sandbox.node).routes;
ok(savedRoutes.some(r => r.host === 'api.example.com' && r.port === 8081),
   `...and Save keeps it on the controller (${JSON.stringify(savedRoutes.map(r => [r.host, r.port, r.path]))})`);
await page.waitForFunction(s => !document.querySelector(s + ' .ngform') && document.querySelectorAll(s + ' .ngrec').length === 2, sect, { timeout: 15000 });
ok(await page.$eval(`${sect} .ngrec[data-i="1"]`, r => /api\.example\.com/.test(r.textContent) && /8081/.test(r.textContent)),
   '...and folds back to a row reading the route');
ok(await page.$eval(`${sect} .ngrec[data-i="1"] a.namelink`, a => /^https?:\/\/api\.example\.com\//.test(a.href)
     && a.target === '_blank' && /noopener/.test(a.rel) && a.textContent === 'api.example.com'),
   "the route's hostname is a link opening its site in a new tab");
// Edit opens that row in place, Cancel folds it back unchanged, Save
// writes the one route and Delete takes it out.
await page.click(`${sect} [data-ngedit="1"]`);
await page.waitForSelector(`${sect} .ngrec.open[data-i="1"] .ngform [data-ngdel]`, { timeout: 5000 });
ok(await page.$eval(`${sect} .ngform`, f => f.querySelector('[data-ng="port"]').value === '8081'
     && f.closest('.ngrec').dataset.i === '1') && await page.$$eval(`${sect} .ngform`, l => l.length === 1),
   'Edit opens that route in place, one form at a time, with what it holds');
await page.fill(`${sect} .ngform [data-ng="port"]`, '9999');
await page.click(`${sect} .ngform [data-ngcancel]`);
await page.waitForFunction(s => !document.querySelector(s + ' .ngform'), sect, { timeout: 5000 });
ok(await page.$eval(`${sect} .ngrec[data-i="1"]`, r => /8081/.test(r.textContent)), '...and Cancel folds it back as it was');
await page.click(`${sect} [data-ngedit="1"]`);
await page.waitForSelector(`${sect} .ngform`, { timeout: 5000 });
await page.fill(`${sect} .ngform [data-ng="port"]`, '8083');
// The tab's reads held back, as a node's slow daemon holds them: the row
// says the saved port, and the pill the rebuild the Save started, the
// moment the Save answers, not when the read lands.
await section("The tab's reads held back, as a node's slow daemon holds them", async () => {
  let held = 0;
  const slow = async r => { held++; if (r.request().method() === 'GET') await new Promise(f => setTimeout(f, 4000)); await r.continue().catch(() => {}); held--; };
  await page.route('**/api/nginx', slow);
  await page.click(`${sect} .ngform [data-ngsave]`);
  // The row and the pill read in the same moment: the stub's rebuild ends
  // quickly, and a pill read a step later on a loaded box said deployed.
  const at = await page.waitForFunction(s => !document.querySelector(s + ' .ngform')
      && /8083/.test(document.querySelector(s + ' .ngrec[data-i="1"]')?.textContent || '')
      && (document.querySelector(s + ' .toolstate .pill')?.textContent || '-'), sect, { timeout: 3000, polling: 'raf' })
    .then(h => h.jsonValue(), () => null);
  const quick = at !== null, said = at || '';
  ok(quick && /rebuilding/.test(said),
     `a route's Save shows the saved port and "deployed, rebuilding" at once, before the tab is read again (${quick}, ${said})`);
  // Unrouted only once the held reads have gone on, or unroute answers
  // them itself and the handler's continue finds them handled.
  await until(() => held === 0 ? true : null, 30000);
  await page.unroute('**/api/nginx', slow);
});
await page.waitForFunction(id => (nginxList || []).find(n => n.node === id)?.routes?.some(r => r.port === 8083), sandbox.node, { timeout: 15000 });
ok((await api('/api/nginx')).nodes.find(n => n.node === sandbox.node).routes.map(r => r.port).join() === '8080,8083',
   '...and its Save writes that one route, the other kept');
await page.waitForFunction(s => !document.querySelector(s + ' .ngform'), sect, { timeout: 15000 });
await page.click(`${sect} [data-ngedit="1"]`);
await page.waitForSelector(`${sect} .ngform [data-ngdel]`, { timeout: 5000 });
await page.click(`${sect} .ngform [data-ngdel]`);
// Off the list on the press, before the server has
// answered, so the server's own list is asked until it says the same; each
// wait given the suite's patience, which a whole gate's load needs.
const offAtOnce = await page.waitForFunction(id => (nginxList || []).find(n => n.node === id)?.routes?.length === 1, sandbox.node, { timeout: patience(15000) })
  .then(() => true, () => false);
let served = [];
for (const end = Date.now() + patience(15000); Date.now() < end; await new Promise(f => setTimeout(f, 250))){
  served = (await api('/api/nginx')).nodes.find(n => n.node === sandbox.node).routes;
  if (served.length === 1) break;
}
ok(/Delete the route api\.example\.com to port 8083/.test(page.dialogs.at(-1) || '')
   && offAtOnce && served.length === 1 && served.every(r => r.host === 'www.example.com'),
   `...and Delete asks, naming the route, takes it off the list on the press, then out on the server (${page.dialogs.at(-1)})`);
await api('/api/nginx', { action: 'save', node: sandbox.node, routes: [...row.routes, { host: 'api.example.com', path: '/', port: 8081, tls: true }] });
await section("a hostname a route uses is not deleted, and the refusal names where", async () => {
  const busyName = await api('/api/nginx', { action: 'host-remove', node: sandbox.node, name: 'api.example.com' });
  ok(/routed here \(\/ to 8081\): take those routes off first/.test(busyName.error || ''),
     `a hostname a route uses is not deleted, and the refusal names where (${(busyName.error || 'deleted').slice(0, 70)})`);
  await api('/api/nginx', { action: 'host-add', node: sandbox.node, name: 'spare.example.com' });
  const gone = await api('/api/nginx', { action: 'host-remove', node: sandbox.node, name: 'spare.example.com' });
  ok(gone.ok && !gone.hostnames.some(h => h.name === 'spare.example.com'), '...and one no route here uses is');
  const nowhere = await api('/api/nginx', { action: 'host-add', name: 'spare.example.com' });
  ok(/which node/.test(nowhere.error || ''), `...and a hostname added to no node is refused (${nowhere.error || 'added'})`);
});
const quietRoutes = async () => { for (let i = 0; i < 180; i++){ if (!(((await api('/api/v1/jobs?active=1')).jobs) || []).some(j => j.project === 'nginx-sandbox')) return; await new Promise(r => setTimeout(r, 500)); } };   // the loop's own period
await quietRoutes();
await api('/api/nginx', { action: 'save', node: sandbox.node, routes: row.routes });
await quietRoutes();
await page.evaluate(() => loadNginx());

// A certificate per domain: one made here with openssl is
// kept under the domain its names say, listed with its names, used by the
// routes its names cover, and taken off again by its key. No default.
await section("A certificate per domain", async () => {
  execFileSync('openssl', ['req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2', '-subj', '/CN=www.example.com',
    '-addext', 'subjectAltName=DNS:www.example.com', '-keyout', `${DIR}/ngx-k.pem`, '-out', `${DIR}/ngx-c.pem`], { stdio: 'ignore' });
  const cert = readFileSync(`${DIR}/ngx-c.pem`, 'utf8'), key = readFileSync(`${DIR}/ngx-k.pem`, 'utf8');
  const own = await api('/api/nginx', { action: 'save', node: sandbox.node, routes: row.routes, cert, key });
  const v = (await api('/api/nginx')).nodes.find(n => n.node === sandbox.node);
  ok(own.ok && own.host === 'www.example.com' && v.certs?.['www.example.com']?.set && v.certs['www.example.com'].subject === 'www.example.com'
     && v.resolved?.['www.example.com'] === 'www.example.com',
     `a pasted pair is kept under the domain its names say, and the route for that hostname resolves to it (${JSON.stringify(v.certs)})`);
  await page.evaluate(() => loadNginx());
  await page.waitForFunction(id => document.querySelector(`.nginxtab [data-ngnode="${id}"] .ngcert .name`)?.textContent === 'www.example.com', sandbox.node, { timeout: 10000 });
  await page.click(`${sect} [data-ngedit="0"]`);
  await page.waitForSelector(`${sect} .ngform`, { timeout: 5000 });
  ok(await page.$eval(sect, s => /1 route/.test(s.querySelector('.ngcert').textContent)
       && [...s.querySelectorAll('.ngroute [data-ng="cert"] option')].some(o => o.value === 'www.example.com')
       && /443, whichever pair covers it \(now www\.example\.com's\)/.test(s.querySelector('.ngroute [data-ng="cert"] option[value=""]').textContent)
       && new Set([...s.querySelectorAll('.ngroute [data-ng="cert"] option')].map(o => o.textContent)).size
          === s.querySelectorAll('.ngroute [data-ng="cert"] option').length),
     "...and the section lists it with the route that uses it, and the route's picker names it as the automatic pick, no two choices worded alike");
  await page.click(`${sect} .ngform [data-ngcancel]`);
  await api('/api/nginx', { action: 'save', node: sandbox.node, routes: row.routes, drop_cert: 'www.example.com' });
  ok(!((await api('/api/nginx')).nodes.find(n => n.node === sandbox.node).certs?.['www.example.com']), '...and it can be taken off again by its key');
});


// The image: the one nginx's entry names by its digest (a file of the
// world's own here, AERIE_SERVICE_IMAGES_FILE), which the deployed nginx was
// pinned to as it was written. Nothing asks a registry: the entry naming
// another image is what puts a node behind, said on the tab, on its
// Containers row and in the bell; Update pins the digest into its compose
// file and rebuilds.
const entryMoves = (tag, d) => {
  const doc = JSON.parse(readFileSync(`${DIR}/service-images.json`, 'utf8'));
  doc.services.find(s => s.name === 'nginx').images.nginx = `nginx:${tag}@sha256:${d.repeat(64)}`;
  writeFileSync(`${DIR}/service-images.json`, JSON.stringify(doc, null, 2) + '\n');
};
ok(!(await page.$(`${sect} .ngimgbar`))
   && !(await page.$(`${sect} [data-ngupdate]`)) && !(await page.$(`${sect} [data-ngcheck]`))
   && await page.$eval(`${sect} .ngimage`, e => /^nginx:[\w.-]+$/.test(e.textContent.trim())),
   'a deployed nginx is pinned to the digest its entry names, said by its tag, with no Update and no check to press');
entryMoves('1.29-alpine', 'b');
await page.evaluate(() => loadNginx());
await page.waitForFunction(() => nginxLatest?.tag === '1.29-alpine', { timeout: 10000 });
await page.waitForSelector(`${sect} [data-ngupdate]`, { timeout: 10000 });
ok(await page.$eval(sect, s => /Update to 1\.29-alpine/.test(s.querySelector('[data-ngupdate]').textContent)
     && /nginx:1\.29-alpine is out/.test(s.querySelector('.ngimgbar').previousElementSibling.textContent)),
   'the entry names another image: the nginx pinned to the old one is behind it, with Update and the image it would move to');
// The bell's own note for it, to the nginx tab on that node.
await page.click('#bBell');
await page.waitForSelector('#bellPanel [data-bnginx]', { timeout: 15000 });
ok(await page.$eval('#bellPanel', e => /nginx update on sandbox/.test(e.textContent) && /1\.29-alpine/.test(e.textContent)
     && e.querySelector('[data-bdismiss^="nginx:"]')),
   'the bell carries an nginx note of its own kind, with Dismiss keyed to the digest');
await page.click('#bBell');
// ...and the Docker row says so with Update, the word every row's update uses.
await page.evaluate(() => openDocker());
await page.waitForSelector('.dmtab .row[data-inst="nginx-sandbox|main"] [data-dm="nginx-update"]', { timeout: 20000 });
// System's row keeps what a person needs and loses what the nginx page owns:
// Down, Remove and the update (Up while it is
// stopped: a running row wears none), no Edit, Rebuild or Copy or move, and
// Configure, which opens that page (its env is
// the curated page's, never the row's).
const sysBtns = await page.$eval('.dmtab .row[data-inst="nginx-sandbox|main"]', r => ({
  has: [...r.querySelectorAll('.dmacts [data-dm]')].map(b => b.dataset.dm), rel: !!r.querySelector('[data-dmrel]'),
  conf: r.querySelector('.dmacts [data-dmconf="nginx"]')?.textContent.trim() || '' }));
ok(['down', 'remove', 'nginx-update'].every(b => sysBtns.has.includes(b)) && !sysBtns.has.includes('edit') && !sysBtns.has.includes('rebuild') && !sysBtns.rel
   && sysBtns.conf === 'Configure',
   `AerieOS's nginx row keeps Down, Remove and the update, loses Edit, Rebuild and Copy or move, and carries Configure (${sysBtns.has.join(', ')}; ${sysBtns.rel ? 'copy or move' : 'no copy or move'})`);
// System's section is pinned above every project's.
ok(await page.$eval('.dmtab', t => t.querySelector('.dmcard .dmgroup b')?.textContent === 'System'),
   'System\'s containers are the first section of the Containers page');
// Configure opens the nginx page, off the group's sub-nav, with a small top
// header whose Back names the page it came from and returns there.
await page.click('.dmtab .row[data-inst="nginx-sandbox|main"] [data-dmconf="nginx"]');
await page.waitForFunction(() => tabOf(panes[0])?.kind === 'nginx' && location.hash.startsWith('#/machines/nginx'), null, { timeout: 10000 });
ok(await page.evaluate(() => {
  const bar = document.querySelector('.pane .bar.page');
  return /Containers/.test(bar.querySelector('.backhead [data-shellback]')?.textContent || '')
    && /nginx/.test(bar.querySelector('.backhead .backof')?.textContent || '')
    && ![...bar.querySelectorAll('[data-subnav]')].some(b => b.dataset.subnav === 'nginx' || b.dataset.subnav === 'scanners');
}), 'the nginx page, at its address beside Installed, wears a top header with Back to Containers, and nginx and Scanners are off the sub-nav');
await page.click('.pane .bar.page [data-shellback]');
await page.waitForFunction(() => tabOf(panes[0])?.kind === 'docker', null, { timeout: 10000 });
ok(await page.evaluate(() => /^#\/containers(\/|$)/.test(location.hash) && !location.hash.includes('nginx')), '...and Back returns to the Containers page');
// ...and from a space's page, whose address is #/spaces/NAME: Back names the
// space and returns to it, and a reload there waits as that space's page.
await section("The nginx page opens from a space's page, and Back names the space", async () => {
  await page.evaluate(() => openNotebook('alpha'));
  await page.waitForFunction(() => tabOf(panes[0])?.kind === 'notebook' && /^#\/spaces\/alpha(\/|$)/.test(location.hash), null, { timeout: 10000 });
  const errs = page.errors.length;
  // By its address from when it was the Containers group's page, which
  // still opens it.
  await page.evaluate(() => { location.hash = '#/containers/nginx'; });
  await page.waitForFunction(() => tabOf(panes[0])?.kind === 'nginx'
    && /alpha/.test(document.querySelector('.pane .bar.page .backhead [data-shellback]')?.textContent || ''), null, { timeout: 10000 });
  ok(page.errors.length === errs, `the nginx page opens from a space's page with Back naming the space, and nothing throws (${page.errors.slice(errs).join(' | ') || 'no errors'})`);
  await page.click('.pane .bar.page [data-shellback]');
  await page.waitForFunction(() => tabOf(panes[0])?.kind === 'notebook' && /^#\/spaces\/alpha(\/|$)/.test(location.hash), null, { timeout: 10000 });
  ok(true, '...and Back returns to the space');
  const boot = await page.evaluate(() => { const pg = bootPage('#/spaces/alpha/roadmap'); return { rail: pg.rail, proj: /bar proj/.test(pg.bar) }; });
  ok(boot.rail === 'projects' && boot.proj, `a reload on a space's address waits as that space's page, not as Home (${JSON.stringify(boot)})`);
});
ok(await page.$eval('.dmtab .row[data-inst="nginx-sandbox|main"]', r => /^nginx:1\.29-alpine is out/.test(r.querySelector('.dmnginx').textContent)
     && r.querySelector('[data-dm="nginx-update"]').textContent.trim() === 'Update'),
   'the Containers page\'s row of a node\'s nginx says the image is out, by its tag, with Update as on every row');
await page.evaluate(() => openNginxTab());
await page.waitForSelector(`${sect} [data-ngupdate]`, { timeout: 10000 });
const ngAsked = page.dialogs.length;
await page.click(`${sect} [data-ngupdate]`);   // the Update dialog, answered by lib.mjs's dialog handler
await page.waitForFunction(id => !(nginxList || []).find(n => n.node === id)?.behind, sandbox.node, { timeout: 20000 });
const pinned = await api('/api/container', { action: 'read', name: 'nginx-sandbox' });
ok(/image: nginx:1\.29-alpine@sha256:b{64}/.test(pinned.compose || '')
   && await page.$eval(`${sect} .ngimage`, e => e.textContent.trim() === 'nginx:1.29-alpine')
   && !(await page.$(`${sect} [data-ngupdate]`)),
   'Update pins the digest into the compose file and rebuilds, and the node is not behind any more');
ok(/nginx:1\.29-alpine/.test(page.dialogs.slice(ngAsked).join(' | ')) && /Every site this machine's nginx answers for is down/.test(page.dialogs.slice(ngAsked).join(' | ')),
   `...asked through the dialog every update opens, which says its sites are down meanwhile (${page.dialogs.slice(ngAsked).join(' | ').slice(0, 160)})`);
ok((await api('/api/nginx', { action: 'update', node: sandbox.node })).same === true, 'a second Update has nothing to move to and says so');
// The same tag under another digest is a newer build, not the tag named twice.
await section("The same tag under another digest is a newer build, not the tag named twice", async () => {
  entryMoves('1.29-alpine', 'f');
  await page.evaluate(() => loadNginx());
  await page.waitForSelector(`${sect} [data-ngupdate]`, { timeout: 10000 });
  const said = await page.$eval(sect, s => ({ btn: s.querySelector('[data-ngupdate]').textContent.trim(),
    hint: s.querySelector('.ngimgbar').previousElementSibling.textContent }));
  ok(said.btn === 'Update to the newer build' && /a newer build of nginx:1\.29-alpine is out/.test(said.hint),
     `the tag it runs under another digest is said as a newer build of it (${said.btn} | ${said.hint.trim().slice(0, 60)})`);
  entryMoves('1.29-alpine', 'b');
  await page.evaluate(() => loadNginx());
  await page.waitForFunction(s => !document.querySelector(s + ' [data-ngupdate]'), sect, { timeout: 10000 });
});
// Its rebuild is a job of the instance, and a compose verb is refused while
// one runs (_submit): the Save and the Remove below wait for quiet.
const quiet = async () => until(async () => ((await api('/api/v1/jobs?active=1')).jobs || []).some(j => j.project === 'nginx-sandbox') ? null : true, 90000, 500);
await quiet();

// Save on a deployed one rewrites the file and rebuilds.
const two = await api('/api/nginx', { action: 'save', node: sandbox.node,
  routes: [...row.routes, { host: 'www.example.com', path: '/relay', port: 8788, tls: false }] });
const again = await api('/api/container', { action: 'read', name: 'nginx-sandbox' });
ok(two.ok && two.deployed && /location \/relay\/ \{ proxy_pass http:\/\/127\.0\.0\.1:8788; \}/.test(again.compose || ''),
   `Save on a deployed nginx rewrites its compose file and rebuilds (${JSON.stringify(two).slice(0, 80)})`);
// The private key goes to the node inside that file and never into a text
// box: the Docker tab's copy carries a line in its place, and saving
// that copy back is refused, since the file is the nginx tab's to write.
await section("The private key goes to the node inside that file and never into a text", async () => {
  const cert = readFileSync(`${DIR}/ngx-c.pem`, 'utf8'), key = readFileSync(`${DIR}/ngx-k.pem`, 'utf8');
  // The routes as saved above, two of them: a save carries the whole list.
  const kept = (await api('/api/nginx')).nodes.find(n => n.node === sandbox.node).routes;
  await api('/api/nginx', { action: 'save', node: sandbox.node, routes: kept, cert, key });
  const shown = await api('/api/container', { action: 'read', name: 'nginx-sandbox' });
  ok(!/PRIVATE KEY/.test(shown.compose || '') && /tls_key_www_example_com:\n    content: \|\n      \(the private key: kept on the controller, never shown\)/.test(shown.compose || '')
     && /BEGIN CERTIFICATE/.test(shown.compose || ''),
     `the Containers page's copy of nginx's compose carries the certificate and a line in place of the key`);
  const back = await api('/api/container', { action: 'save', name: 'nginx-sandbox', compose: shown.compose, env: '' });
  ok(/written from the nginx page/.test(back.error || ''), `...and saving that copy back is refused (${(back.error || 'saved').slice(0, 60)})`);
  // It is managed: its env and its name are refused
  // as its compose is, and the Edit dialog is for reading whatever its state.
  const envSet = await api('/api/devapp', { project: 'nginx-sandbox', instance: 'main', action: 'env-set', text: 'X=1\n' });
  const renamed = await api('/api/devapp', { project: 'nginx-sandbox', instance: 'main', action: 'rename', name: 'proxy' });
  ok(/managed/.test(envSet.error || '') && /managed/.test(renamed.error || ''),
     `...and so are its env and its name (${(envSet.error || 'saved').slice(0, 50)})`);
  await page.evaluate(() => openDocker());
  await page.waitForSelector('.dmtab .row[data-inst="nginx-sandbox|main"]', { timeout: 20000 });
  // ...and the list the row was drawn from in hand, as it is for a person
  // who sees the row: the dialog reads who manages the container from it
  // once, as it opens, and opened while a re-read had the list put away it
  // found no row and never locked.
  await page.waitForFunction(() => (dockerList?.instances || []).some(d => d.project === 'nginx-sandbox' && d.instance === 'main'), null, { timeout: 20000 }).catch(() => {});
  await page.evaluate(() => openEditContainer('nginx-sandbox'));
  await page.waitForSelector('#cmodal:not([hidden])');
  // Locked once its own read has landed, which the dialog opens before: read
  // in the instant it opened, under a whole run's load it was not yet.
  const locked = () => document.getElementById('cName').disabled && document.getElementById('cGo').disabled
    && document.getElementById('cEnv').readOnly && document.getElementById('cYml').readOnly
    && /AerieOS manages this one/.test(document.getElementById('cNameHint').textContent);
  ok(await page.waitForFunction(locked, null, { timeout: 15000 }).then(() => true, () => false),
     '...and its Edit dialog is for reading: name, compose file and env locked, Save ghosted');
  // ...and so it is opened while the list is put away for a re-read, with no
  // row to say who manages it: its own read says so.
  await page.evaluate(() => { document.getElementById('cmodal').hidden = true; window.__keptList = dockerList; dockerList = null; openEditContainer('nginx-sandbox'); });
  ok(await page.waitForFunction(locked, null, { timeout: 15000 }).then(() => true, () => false),
     '...and so it is when opened while the list is being read again');
  await page.evaluate(() => { if (!dockerList) dockerList = window.__keptList; });
  await page.evaluate(() => { document.getElementById('cmodal').hidden = true; openNginxTab(); });
  await api('/api/nginx', { action: 'save', node: sandbox.node, routes: kept, drop_cert: 'www.example.com' });
});

// Remove: the container goes, the routes stay for a redeploy.
await quiet();
await page.click(`${sect} [data-ngremove]`);
// A node read as quiet queues the down and keeps the row until it has
// run, which under a whole gate is a while: the record's going is
// waited for, not read at once.
let after = null, gone = false, queued = false;
for (let i = 0; i < 60; i++){
  after = (await api('/api/nginx')).nodes.find(n => n.node === sandbox.node);
  gone = !('nginx-sandbox' in JSON.parse(readFileSync(`${DIR}/state/devapps.json`, 'utf8')));
  // On a node read as quiet the down is queued and the row kept until it has
  // run: that job in the queue is the remove having happened here.
  queued = ((await api('/api/v1/jobs?active=1')).jobs || []).some(j => j.type === 'compose' && j.project === 'nginx-sandbox' && j.spec?.action === 'remove');
  if (!after.deployed && (gone || queued)) break;
  await new Promise(r => setTimeout(r, 1000));     // the loop's own period
}
ok(!after.deployed && after.routes.length === 2 && (gone || queued),
   `Remove takes the container off the Containers page, or queues its down on a quiet node, and keeps the routes here (${JSON.stringify([after.deployed, after.routes.length, gone, queued])})`);
// The Save's rebuild (two.job) may land after the Remove forgot the row:
// its result must not stamp a record back into being.
await jobEnd(two.job, { ms: 60000, step: 500 });
const ghost = JSON.parse(readFileSync(`${DIR}/state/devapps.json`, 'utf8'))['nginx-sandbox'];
ok(!ghost || !!(await api('/api/v1/jobs?active=1')).jobs?.some(j => j.project === 'nginx-sandbox'),
   `...and the rebuild landing afterwards does not bring the row back as a ghost (${JSON.stringify(ghost || null)})`);

// The Enroll dialog's tick: a node enrolled with it gets nginx on its first
// hello, with the routes saved for it beforehand.
await page.evaluate(() => openNodesTab());
await page.waitForSelector('.pane .bar #ndEnroll', { timeout: 15000 });
await page.click('.pane .bar #ndEnroll');
await page.waitForSelector('#ndBody #ndEnNginx', { timeout: 10000 });
await page.fill('#ndBody #ndEnName', 'vpsbox');
await page.check('#ndBody #ndEnNginx');
await page.check('#ndBody #ndEnHost');
ok(!(await page.$eval('#ndBody #ndEnNginxHint', e => e.hidden)), 'the Enroll dialog offers nginx on the new node, saying what it means');
await page.click('#ndBody #ndEnTok');
await page.waitForSelector('#ndBody .ndcmd', { timeout: 10000 });
const pending = await page.evaluate(async () => { await loadNodes(); return nodesList.find(n => n.name === 'vpsbox'); });
ok(pending?.config?.nginx === true, `...and the pending row carries the ask (${JSON.stringify(pending?.config)})`);
const tokenLine = await page.$eval('#ndBody .ndcmd', e => e.textContent);
const token = (tokenLine.match(/bbe_[A-Za-z0-9_-]+/) || [])[0];
await api('/api/nginx', { action: 'save', node: pending.id, routes: [{ host: '*', path: '/', port: 3000 }] });
const shipped = (await api('/api/v1/nodes')).agent || {};
const en = await (await fetch(base + '/api/v1/agent/enroll', { method: 'POST',
  headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
  body: JSON.stringify({ census: { cpu: 2, mem_mb: 4096, arch: 'x86_64', system: 'linux', docker: '27.0' },
                         version: shipped.version, digest: shipped.digest, user: 'bb' }) })).json();
const vps = JSON.parse(readFileSync(`${DIR}/state/devapps.json`, 'utf8'))['nginx-vpsbox'];
ok(en.ok && vps?.main?.node === pending.id && vps.main.source === 'file',
   `...and the node enrolling puts nginx on it from the routes saved for it (${JSON.stringify(vps?.main).slice(0, 80)})`);
// A wildcard pair on a public box: its key sits there, so the pair
// says which names beyond the box's own routes a box taken over could
// pass as, in the warning's color, not red.
await section("A wildcard pair on a public box", async () => {
  execFileSync('openssl', ['req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2', '-subj', '/CN=*.example.com',
    '-addext', 'subjectAltName=DNS:*.example.com', '-keyout', `${DIR}/ngw-k.pem`, '-out', `${DIR}/ngw-c.pem`], { stdio: 'ignore' });
  await api('/api/nginx', { action: 'save', node: pending.id, routes: [{ host: 'shop.example.com', path: '/', port: 3000 }],
    cert: readFileSync(`${DIR}/ngw-c.pem`, 'utf8'), key: readFileSync(`${DIR}/ngw-k.pem`, 'utf8') });
  const w = (await api('/api/nginx')).nodes.find(n => n.node === pending.id);
  const lan = (await api('/api/nginx')).nodes.find(n => n.node === sandbox.node);
  ok(w?.host_only && JSON.stringify(w.wide) === JSON.stringify({ 'example.com': ['*.example.com'] }) && JSON.stringify(lan?.wide) === '{}',
     `a wildcard pair on a hosting-only node is named wide, and none on a node at home (${JSON.stringify([w?.wide, lan?.wide])})`);
  if (await page.$('#ndBody #ndTokDone')) await page.click('#ndBody #ndTokDone');
  // Asked for by a list read before it enrolled: the page waits for it
  // rather than standing the first node in for it.
  await page.evaluate(id => openNginxTab(id), pending.id);
  const line = await page.waitForFunction(id => {
    const e = document.querySelector(`.nginxtab [data-ngnode="${id}"] .ngcert .ngwide`);
    if (!e) return null;
    const p = document.createElement('i'); p.style.color = 'var(--warn)'; document.body.append(p);
    const warn = getComputedStyle(p).color; p.remove();
    return { text: e.textContent, color: getComputedStyle(e).color, warn };
  }, pending.id, { timeout: 10000 }).then(h => h.jsonValue(), () => null);
  ok(line && /answers for \*\.example\.com/.test(line.text) && line.color === line.warn,
     `...and its pair on the nginx page says so in the warning color (${JSON.stringify(line || await page.evaluate(() => ({ node: nginxNode, pick: nginxPick()?.name })))})`);
});
await api('/api/nginx', { action: 'remove', node: pending.id });
await api('/api/v1/nodes', { action: 'retire', id: pending.id });

await done(browser);
