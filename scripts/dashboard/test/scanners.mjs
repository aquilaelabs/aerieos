// The Scanners page: every node with its scanners' state, Deploy on
// the one that holds the fixture's projects (a compose job the stub agent
// takes), the schedule turned on and a run now (a scan job the stub takes,
// sending a SARIF per scanner up), the report on the Analysis page and the
// node's section saying its last run and the reports it sent; the projects
// nothing covers listed with why; Remove taking it off again.
import { URL, launch, newPage, ok, done, ready, patience, settled, api, section } from './lib.mjs';

const BASE = URL.replace(/\/$/, '');
const until = async (fn, ms = 30000) => { const end = Date.now() + patience(ms); for (;;) { const v = await fn(); if (v) return v; if (Date.now() > end) return null; await new Promise(r => setTimeout(r, 400)); } };   // the loop's own period

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 900 } });
await page.goto(URL);
await ready(page);

// The page: a service's, beside Installed, the schedule first, a
// section per node.
await page.evaluate(() => openScannersTab());
await page.waitForSelector('.scannerstab details[data-sect="scanners:schedule"]', { timeout: patience(20000) });
await settled(page);
ok(await page.evaluate(() => location.hash) === '#/machines/scanners' && await page.evaluate(() => groupOf('scanners')?.key) === 'machines',
   'it is a page of the Machines group, beside Installed, at its own address');
ok(await page.evaluate(() => { const was = shellFrom; shellFrom = null; const h = backHead({ kind: 'scanners' }) + backHead({ kind: 'nginx' }); shellFrom = was;
                               return (h.match(/back to Installed/g) || []).length === 2; }),
   '...and Back on it or on nginx, opened by its address alone, is to Installed');
// A node that holds a project: the fixture's stub node, given one here,
// since the page lists only the nodes projects are bound to.
const stub = ((await api('/api/v1/nodes')).nodes || []).find(n => n.kind === 'agent' && n.state === 'online' && !n.host_only);
const bound = stub ? await api('/api/prefs', { project: 'beta', nodes: [stub.id], node: stub.id }) : { error: 'no agent node online' };
const first = await api('/api/scanners');
const node = (first.nodes || []).find(n => !n.host_only && (n.projects || []).length);
ok(!!node && !node.deployed, `a node holds spaces and has no scanners yet (${node ? node.name + ': ' + node.projects.join(', ') + (node.deployed ? ', deployed already' : '') : 'none: ' + (bound.error || JSON.stringify((first.nodes || []).map(n => [n.name, n.projects])))})`);
ok((first.uncovered || []).some(u => u.project === (node?.projects || [])[0] && /no scanners on/.test(u.why)),
   'its spaces are listed as not covered, with why');

// Deploy on it: a compose job the stub takes; the section says deployed with its versions.
await page.click(`.scannerstab [data-scandeploy="${node.node}"]`);
const dep = await until(async () => { const v = await api('/api/scanners'); const n = v.nodes.find(x => x.node === node.node); return n.deployed ? n : null; });
ok(!!dep && dep.versions.semgrep && dep.deploy_job, `Deploy pins the versions and queues the pull (${dep?.deploy_job}: ${dep ? Object.values(dep.versions).join(', ') : ''})`);
const pulled = await until(async () => { const j = await api(`/api/v1/jobs?id=${dep.deploy_job}`); return j.state === 'succeeded' ? j : null; }, 60000);
ok(!!pulled && /compose\.yml/.test(pulled.log || ''), `the stub agent took the compose job and wrote the file (${pulled?.state})`);

// The schedule: turned on with a timetable, said in words with its next run.
const sched = await api('/api/scanners', { action: 'schedule', on: true, cron: '0 4 * * 0' });
ok(sched.on === true && sched.words === 'Sundays at 4:00', `the schedule is on, Sundays at 4:00 (${sched.words})`);
await page.evaluate(() => loadScanners());
await page.waitForFunction(() => /Sundays at 4:00/.test(document.querySelector('.scannerstab details[data-sect="scanners:schedule"] > summary')?.textContent || ''), null, { timeout: patience(15000) });
ok(true, 'the schedule section says so in its head');

// When is a setting: a pick stages, Revert puts it back, and Save writes it.
await section('a pick of When stages, and Save writes it', async () => {
  const posts = [];
  const seen = r => { if (r.method() === 'POST' && /\/api\/scanners/.test(r.url())) posts.push(r.postData() || ''); };
  page.on('request', seen);
  const foot = () => page.evaluate(() => { const s = document.querySelector('.scannerstab details[data-sect="scanners:schedule"]');
    return { save: s?.querySelector('[data-scansave]')?.disabled, revert: s?.querySelector('[data-scanrevert]')?.disabled,
             when: s?.querySelector('#scanWhen')?.value, said: s?.querySelector('.ffoot .state, .state')?.textContent || '' }; });
  await page.selectOption('.scannerstab #scanWhen', '0 4 * * *');
  const picked = await until(async () => { const f = await foot(); return f.save === false ? f : null; }, 5000);
  ok(!!picked && picked.revert === false && posts.length === 0 && /unsaved/.test(picked.said),
     `picking Daily writes nothing and wakes Save and Revert (${JSON.stringify({ ...picked, posts })})`);
  await page.click('.scannerstab [data-scanrevert]');
  const back = await until(async () => { const f = await foot(); return f.save === true && f.when === '0 4 * * 0' ? f : null; }, 5000);
  ok(!!back && posts.length === 0, `Revert puts Weekly back and sends nothing (${JSON.stringify({ ...(back || await foot()), posts })})`);
  await page.selectOption('.scannerstab #scanWhen', '0 4 * * *');
  await page.click('.scannerstab [data-scansave]');
  const saved = await until(async () => (await api('/api/scanners')).schedule?.cron === '0 4 * * *');
  ok(!!saved && posts.length === 1 && /"cron":"0 4 \* \* \*"/.test(posts[0]), `Save writes the timetable once (${posts.join(' | ')})`);
  const rested = await until(async () => { const f = await foot(); return f.save === true && f.when === '0 4 * * *' && !/unsaved/.test(f.said) ? f : null; }, 10000);
  ok(!!rested, `...and its Save and Revert sleep again on Daily, saved (${JSON.stringify(rested || await foot())})`);
  await page.selectOption('.scannerstab #scanWhen', '0 4 * * 0');
  await page.click('.scannerstab [data-scansave]');
  await until(async () => (await api('/api/scanners')).schedule?.cron === '0 4 * * 0');
  page.off('request', seen);
});

// Run now, pressed: a scan job the stub takes, a SARIF per scanner sent up.
await page.click(`.scannerstab [data-scanrun="${node.node}"]`);
const job = await until(async () => (await api('/api/scanners')).nodes.find(x => x.node === node.node)?.last?.job || null);
ok(!!job, `Run now queues a scan job on the node (${job})`);
const fin = await until(async () => { const j = await api(`/api/v1/jobs?id=${job}`); return ['succeeded', 'failed'].includes(j.state) ? j : null; }, 60000);
ok(fin?.state === 'succeeded' && /semgrep sent up/.test(fin.log || ''), `the stub scanned and sent its reports up (${fin?.state}: ${(fin?.log || '').trim().split('\n').pop()})`);
const after = await until(async () => { const v = await api('/api/scanners'); const n = v.nodes.find(x => x.node === node.node); return Object.keys(n.reports || {}).length >= 3 ? n : null; });
ok(!!after && after.last.state === 'succeeded', `the node's section has its three reports and the run as done (${after ? Object.keys(after.reports).join(', ') : ''})`);
const found = await until(async () => { const f = await api('/api/findings'); return f.available && (f.reports || []).some(r => r.findings.some(x => x.project === node.projects[0])) ? f : null; });
ok(!!found, `the Analysis page reads what was sent up, by space (${found ? found.reports.map(r => r.tool).join(', ') : 'nothing'})`);
// A report's values are drawn as words, and a rule's link only where it is
// http or https: a line that carries markup draws no element, and a link of
// another scheme is the rule's name alone.
await section('a finding is drawn as text, link and line', async () => {
  const drawnAs = await page.evaluate(() => {
    const box = document.createElement('div');
    const row = (rule, uri, line) => ({ rule, uri, line, level: 'error', path: 'x.py', desc: 'd', message: 'm', cves: [] });
    box.innerHTML = findingsRulesHtml([row('r-script', 'javascript:alert(1)', '<img data-fxx="1">'), row('r-script', '', '<img data-fxx="2">'),
                                       row('r-data', 'data:text/html,x', 3), row('r-web', 'https://example.com/r', 4)]);
    return { made: box.querySelectorAll('[data-fxx]').length, links: [...box.querySelectorAll('.rname a')].map(a => a.getAttribute('href')),
             rules: box.querySelectorAll('.rule').length, said: /x\.py:<img data-fxx="1">/.test(box.textContent) };
  });
  ok(drawnAs.made === 0 && drawnAs.said && drawnAs.rules === 3 && JSON.stringify(drawnAs.links) === '["https://example.com/r"]',
     `a finding's line is drawn as its words and its link only where it is http or https (${JSON.stringify(drawnAs)})`);
  const msg = await page.evaluate(() => {
    const box = document.createElement('div');
    box.innerHTML = findingsRulesHtml([{ rule: 'r', uri: '', line: 1, level: 'error', path: 'x.yaml', desc: 'd', cves: [],
      message: 'Artifact: <b>x.yaml</b>\nLink: [KSV-0118](https://avd.example.com/ksv-0118) and [no](javascript:alert(1)) [plain]' }]);
    const m = box.querySelector('.msg');
    return { text: m.textContent, links: [...m.querySelectorAll('a')].map(a => [a.textContent, a.getAttribute('href')]), bold: !!m.querySelector('b') };
  });
  ok(msg.text === 'Artifact: <b>x.yaml</b>\nLink: KSV-0118 and [no](javascript:alert(1)) [plain]' && !msg.bold
     && JSON.stringify(msg.links) === '[["KSV-0118","https://avd.example.com/ksv-0118"]]',
     `...and a link written in Markdown in its message is one, to http or https alone, the rest its words (${JSON.stringify(msg)})`);
});
await section("a node's findings go with its scanners", async () => {
  const gone = await page.evaluate(async () => {
    const real = postJSON, had = findings; let sent = null;
    postJSON = async (url, body) => { sent = [url, body.action]; return { ok: true }; };
    try{ findings = { reports: [{ findings: [1] }] }; await scannersAct({ action: 'remove', node: 'n_gone' }); return { sent, left: findings }; }
    finally{ postJSON = real; findings = had; }
  });
  ok(gone.sent[1] === 'remove' && gone.left === null, `what the page held of them is dropped, and read again where it is next shown (${JSON.stringify(gone)})`);
});
// Nothing read by hand: the page re-reads itself on the jobs revision while
// the run it started is going, so its section says done once the job ends.
const doneSaid = await page.waitForFunction(id => { const s = document.querySelector(`.scannerstab details[data-sect="scanners:node-${id}"]`);
  return /done (just now|\d)/.test(s?.textContent || '') && !s.querySelector(`[data-scanrun="${id}"]`)?.disabled; }, node.node, { timeout: patience(30000) }).then(() => true, () => false);
ok(doneSaid, `the node's section says its last run is done and Run now is live again, with the page left open and nothing pressed (${await page.evaluate(id => document.querySelector(`.scannerstab details[data-sect="scanners:node-${id}"]`)?.textContent.replace(/\s+/g, ' ').slice(0, 200), node.node)})`);

// Not covered: nothing of that node's now; a project with no node still is.
const un = (await api('/api/scanners')).uncovered || [];
ok(!un.some(u => u.project === node.projects[0]), 'its spaces are covered now');

// Remove takes it off, with its reports.
const rm = await api('/api/scanners', { action: 'remove', node: node.node });
ok(rm.ok === true && !(await api('/api/scanners')).nodes.find(x => x.node === node.node).deployed, 'Remove takes the scanners off the node');

// A session is refused, reading or writing.
const tok = (await page.evaluate(async () => (await (await fetch('/api/status')).json()).repos?.[0]?.token)) || '';
if (tok){
  const r = await fetch(BASE + '/api/scanners', { headers: { Authorization: `Bearer ${tok}` } });
  ok(r.status === 403, `a session's token is refused at the page (${r.status})`);
}
await done(browser);
