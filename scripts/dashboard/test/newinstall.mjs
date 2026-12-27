// A new install, as a person meets it: this tree's controller started on an
// empty /config and an empty workspace, with nothing the harness hands the
// other suites (no coding agent packs, no node, no space, no settings, the
// catalog not reachable). The first account is made through the setup form,
// and then every page is opened in the order a person comes to them: the
// first-run page with nothing on the install, then, once the first node is
// enrolled (first run ends on nothing less), every page of the rail, the
// first space, its card, every view of its notebook with a first roadmap
// item, a first bug and a first changed file in it, its settings, and the
// Library where the first agent would be added. Each must draw: no failed
// renderer, no console error, no error said in a toast, no "undefined" in
// what is said.
//
// What it holds: every suite beside this one runs in a world that already
// has agents, nodes and spaces, so a page that reads the first of a list
// that is empty on a new install passed them all (the Spaces page did, with
// no agent known). Its own controller, on its own port and scratch
// directories, beside the harness's world and never in it.
import { launch, newPage, ok, done, DIR, sleep, patience, section } from './lib.mjs';
import { mkdirSync, readFileSync, rmSync, openSync, writeFileSync } from 'node:fs';
import { spawn } from 'node:child_process';
import { createServer } from 'node:net';
import { fileURLToPath } from 'node:url';

const DASH = fileURLToPath(new URL('..', import.meta.url));
const BUILD = `${readFileSync(`${DASH}/../../VERSION`, 'utf8').trim()}-dev.1+newinstall`;
const W = `${DIR}/newinstall`;
const WHO = { username: 'first', password: 'a-new-install-walk-1' };

const freePort = () => new Promise(res => {
  const s = createServer().listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => res(p)); });
});
// This tree's controller on an empty world, as upgrade.mjs starts one on a
// snapshot: nothing of the harness's own world is named to it, and the
// agent packs a test is handed are not.
async function startOnce(){
  const port = await freePort();
  const out = openSync(`${W}/server.log`, 'a');
  const env = { ...process.env, WORKSPACE: `${W}/workspace`, DASHBOARD_STATE: `${W}/config`,
    DASHBOARD_PORT: String(port), BUILDER_HOME: `${W}/home`, AERIE_VERSION: BUILD, AERIE_BIN: `${DIR}/bin/aerie`,
    AERIE_DOCKER_BIN: `${DIR}/bin/docker`, AERIE_ADB_BIN: `${DIR}/bin/adb`, AERIE_WEBEXT_BIN: `${DIR}/bin/web-ext`,
    AERIE_DOCTOR_FIXTURE: `${DIR}/doctor.txt`, AERIE_DEV_DATA_DIR: `${W}/devdata`, AERIE_ARCHIVE_SPOOL: `${W}/spool`,
    TC_AUTOCHECK: '0', AERIE_NODE_POLL: '3', AERIE_NGINX_CHECK_DELAY: '3600',
    AERIE_APPS_RELEASES_URL: 'file:///nonexistent', AERIE_APPS_BOOT_DELAY: '3600',
    AERIE_IMAGE_DIGESTS_FILE: `${W}/image-digests.json`, AERIE_IMAGE_CHECK_DELAY: '3600',
    AERIE_CATALOG_OFFLINE: '1',
    // A tmux server of its own: the harness's sessions are not this install's.
    TMUX_TMPDIR: `${W}/tmux`,
    AERIE_ROLE: 'controller', AERIE_TOKEN: '', AERIE_COVERAGE_OUT: '' };
  for (const k of ['TMUX', 'AERIE_TEST_AGENT_PACKS', 'CLAUDE_AUTH_FIXTURE', 'CLAUDE_AUTH_IN', 'FINDINGS_DIR', 'AERIE_AGENT_DIR',
                   'AERIE_SERVICE_IMAGES_FILE', 'AERIE_RELEASE_SIGNERS', 'AERIE_TOOLPACKS_FILE_URLS', 'DOCKER_STUB_STATE']) delete env[k];
  const proc = spawn('python3', ['-u', `${DASH}/server.py`], { stdio: ['ignore', out, out], env });
  const exited = new Promise(res => proc.on('exit', code => res(code)));
  const base = `http://127.0.0.1:${port}`;
  const log = () => readFileSync(`${W}/server.log`, 'utf8');
  for (let i = 0; i < patience(120); i++){
    const gone = await Promise.race([exited, sleep(250).then(() => undefined)]);
    if (gone !== undefined) return { proc, base, code: gone, log };
    // A new install answers its setup page: there is nobody to sign in yet.
    try { if ((await fetch(`${base}/setup`, { redirect: 'manual' })).status < 500) break; } catch { /* not up yet */ }
  }
  return { proc, base, code: null, exited, log };
}
async function start(){
  for (let tries = 1; ; tries++){
    const from = (() => { try { return readFileSync(`${W}/server.log`, 'utf8').length; } catch { return 0; } })();
    const c = await startOnce();
    if (c.code === null || tries >= 3 || !/Address already in use/.test(c.log().slice(from))){
      // The log is this start's own: a start that lost its port to another
      // suite left its traceback above, and that is not this controller's.
      const whole = c.log;
      c.log = () => whole().slice(from);
      return c;
    }
  }
}
const stop = async c => { if (c.code === null){ c.proc.kill('SIGTERM'); await Promise.race([c.exited, sleep(10000)]); c.proc.kill('SIGKILL'); } };

rmSync(W, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
for (const d of ['config', 'workspace', 'home', 'tmux']) mkdirSync(`${W}/${d}`, { recursive: true });
const c = await start();
ok(c.code === null, `this build starts on an empty /config (${c.code === null ? 'up' : `ended ${c.code}: ${c.log().slice(-400)}`})`);
if (c.code !== null){ await done(); process.exit(0); }

const browser = await launch();
const basic = 'Basic ' + Buffer.from(`${WHO.username}:${WHO.password}`).toString('base64');
let page, beat = null;
try {
  // ---- the first account ----------------------------------------------------
  // Through the form a person fills, in a browser that knows nobody.
  await section('the first account', async () => {
    const ctx = await browser.newContext();
    const bare = await ctx.newPage();
    const errs = []; bare.on('pageerror', e => errs.push(String(e)));
    await bare.goto(c.base + '/');
    const onSetup = await bare.$('input[name=password2]');
    ok(!!onSetup, `a new install opens on making the first account (at ${bare.url().replace(c.base, '')})`);
    await bare.fill('input[name=username]', WHO.username);
    await bare.fill('input[name=password]', WHO.password);
    await bare.fill('input[name=password2]', WHO.password);
    await Promise.all([bare.waitForNavigation({ timeout: patience(30000) }).catch(() => {}), bare.click('button[type=submit]')]);
    const who = await (await fetch(c.base + '/api/status', { headers: { Authorization: basic } })).json().catch(() => ({}));
    ok(who.me === WHO.username && !errs.length, `the account is made and is the one signed in as (${who.me || who.error}; ${errs.join(' | ').slice(0, 200)})`);
    await ctx.close();
  });

  page = await newPage(browser, { viewport: { width: 1280, height: 900 }, httpCredentials: WHO, extraHTTPHeaders: { Authorization: basic } });
  const api = (path, body) => page.evaluate(async ([p, b]) => {
    const r = await fetch(p, b ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b) } : {});
    return { status: r.status, body: await r.json().catch(() => null) };
  }, [path, body]);
  // What a person would see as broken, anywhere on the page: a renderer
  // that failed, or a value that was not there said as a word.
  const broken = () => page.evaluate(() => {
    const seen = e => e.offsetWidth > 0 && getComputedStyle(e).visibility !== 'hidden';
    const leaves = [...document.querySelectorAll('body *')].filter(e => !e.children.length && seen(e) && !e.closest('.xterm, pre, code, textarea'));
    const where = e => { const p = []; for (let x = e; x && x !== document.body && p.length < 5; x = x.parentElement) p.unshift(`${x.tagName.toLowerCase()}${x.id ? '#' + x.id : ''}${typeof x.className === 'string' && x.className ? '.' + x.className.trim().split(/\s+/).slice(0, 3).join('.') : ''}`); return p.join(' > '); };
    const out = [];
    for (const e of leaves){
      const t = e.textContent || '';
      if (/renderer failed/.test(t)) out.push('failed: ' + e.parentElement.textContent.trim().slice(0, 160));
      // ...with where it stands: the words alone never led to what drew them.
      else if (/\bundefined\b|\[object Object\]|\bNaN\b/.test(t)) out.push(`said: ${t.trim().slice(0, 120)} (${where(e)})`);
    }
    for (const e of document.querySelectorAll('[title], [aria-label], [placeholder]'))
      for (const a of ['title', 'aria-label', 'placeholder'])
        if (/\bundefined\b|\[object Object\]/.test(e.getAttribute(a) || '')) out.push(`${a}: ${e.getAttribute(a).slice(0, 120)}`);
    return [...new Set(out)];
  });
  // What the page said had gone wrong in its own code: a throw inside a
  // read that draws a view lands in a toast, not in a failed renderer.
  const CODE = /TypeError|ReferenceError|RangeError|is undefined|is not defined|is not a function|is not iterable|Cannot read|can't access|is null/;
  const hookSaid = () => page.evaluate(() => { if (window.__said) return; window.__said = [];
    const was = notify; notify = (m, bad, o) => { window.__said.push(String(m)); return was(m, bad, o); };
    addEventListener('unhandledrejection', e => window.__said.push('unhandled: ' + String(e.reason)));
    addEventListener('error', e => window.__said.push('error: ' + String(e.message))); });
  const saidSince = async n => (await page.evaluate(() => window.__said || [])).slice(n).filter(m => CODE.test(m)).map(m => 'said in a toast: ' + m.slice(0, 200));
  const saidCount = () => page.evaluate(() => (window.__said || []).length);
  const errorsSince = n => page.errors.slice(n).map(e => e.slice(0, 200));
  // One thing opened by the page's own function, given a moment to read
  // and draw, and what was wrong with it: [] when nothing was.
  const visit = async (what, fn, arg, wait = 700) => {
    await hookSaid();
    const n = page.errors.length, t = await saidCount();
    const threw = await page.evaluate(([f, a]) => { try { (0, eval)(`(${f})`)(a); return ''; } catch (e) { return String(e); } }, [fn.toString(), arg]);
    await sleep(patience(wait));
    const bad = [...(threw ? [`threw ${threw}`] : []), ...(await broken()), ...(await saidSince(t)), ...errorsSince(n).map(e => 'console: ' + e)];
    return bad.map(b => `${what}: ${b}`);
  };

  // ---- the first-run page ----------------------------------------------------
  await section('the first-run page', async () => {
    await page.goto(c.base + '/');
    await page.waitForFunction(() => typeof state !== 'undefined' && state?.settings && !document.body.classList.contains('booting'), null, { timeout: patience(30000) });
    await sleep(patience(1500));
    const first = await page.evaluate(() => ({ firstrun: document.body.classList.contains('firstrun'),
      steps: [...document.querySelectorAll('#setupPanel .setstep h3')].map(h => h.textContent.trim()),
      agents: AGENTS.length, projects: (state.projects || []).length, nodes: (nodesList || []).filter(n => n.id !== 'local').length }));
    ok(first.firstrun && first.steps.length >= 1, `the page a new install shows is first run, with its steps (${JSON.stringify(first)})`);
    ok(first.agents === 0 && first.projects === 0 && first.nodes === 0,
       `and the install is as new: no coding agent, no space, no node (${first.agents}, ${first.projects}, ${first.nodes})`);
    const bad = [...(await broken()), ...errorsSince(0).map(e => 'console: ' + e)];
    ok(!bad.length, `the first-run page draws whole (${bad.join('; ').slice(0, 400)})`);
    // Every step's own button pressed, and what it opens put away: each
    // opens a dialog or a page of the product with nothing on the install.
    const pressed = [];
    const count = await page.evaluate(() => document.querySelectorAll('#setupPanel .setstep button:not([disabled])').length);
    for (let i = 0; i < count; i++){
      const n = page.errors.length;
      const label = await page.evaluate(i => { const b = document.querySelectorAll('#setupPanel .setstep button:not([disabled])')[i];
        if (!b || /finish/i.test(b.textContent)) return ''; b.click(); return b.textContent.trim(); }, i);
      if (!label) continue;
      await sleep(patience(600));
      const bad2 = [...(await broken()), ...errorsSince(n).map(e => 'console: ' + e)];
      if (bad2.length) pressed.push(`${label}: ${bad2.join(' | ')}`);
      await page.evaluate(() => { document.querySelectorAll('.modal:not([hidden])').forEach(m => { m.hidden = true; }); if (typeof drawSetup === 'function') drawSetup(); });
      await page.keyboard.press('Escape');
    }
    ok(!pressed.length, `each step's button opens what it says, with nothing failing (${count} buttons; ${pressed.join('; ').slice(0, 400)})`);
  });

  // ---- past first run: one node, and nothing else ------------------------------
  // First run ends on a node that is enrolled and answering, and on nothing
  // less: one is enrolled as the page's own dialog does it and answers as
  // its agent would, with no coding agent and no toolchain on it. That is
  // the install every person has when they first see the rail.
  await section('every page with one node and nothing else', async () => {
    const refused = await api('/api/settings', { set: { setup_done: true } });
    ok(refused.status === 409, `first run does not end before a node answers (${refused.status} ${refused.body?.error || ''})`);
    page.errors.length = 0;      // the refusal just asked for is the browser's line, not a fault
    const box = await api('/api/v1/nodes', { action: 'enroll', name: 'firstnode' });
    const post = async (path, body, token) => (await fetch(c.base + path, { method: 'POST',
      headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' }, body: JSON.stringify(body) })).json().catch(() => ({}));
    const agent = await post('/api/v1/agent/enroll', { user: 'bb', version: 'harness', census: { cpu: 2, mem_mb: 4096, arch: 'x86_64', system: 'linux',
      session: { up: true, term: true, user: 'bb', workspace: true, writable: true, boot: '1.1', up_s: 5000 } } }, box.body?.token);
    const tick = () => post('/api/v1/agent/work', { sample: { cpu_pct: 1, mem_mb: 4096, mem_used_mb: 512, sessions: [] }, running: [], wait: 0 }, agent.token).catch(() => {});
    await tick();
    beat = setInterval(tick, 3000);
    ok(!!box.body?.id && !!agent.token, `the first node is enrolled and answers (${box.body?.id || box.body?.error}; ${agent.error || 'its agent dialed in'})`);
    const done1 = await api('/api/settings', { set: { setup_done: true } });
    ok(done1.status === 200 && !done1.body?.error, `first run put behind (${done1.status} ${done1.body?.error || ''})`);
    await page.goto(c.base + '/');
    await page.waitForFunction(() => typeof state !== 'undefined' && state?.settings && !document.body.classList.contains('booting') && !document.body.classList.contains('firstrun'), null, { timeout: patience(30000) });
    await sleep(patience(1500));
    for (let i = 0; i < 4; i++){ const x = await page.$('.modal:not([hidden]) button:has-text("Close"), .modal:not([hidden]) button:has-text("Skip")'); if (!x) break; await x.click().catch(() => {}); await sleep(300); }
    await hookSaid();
    const home = [...(await broken()), ...errorsSince(0).map(e => 'console: ' + e)];
    ok(!home.length, `Home draws on a new install (${home.join('; ').slice(0, 400)})`);
    const kinds = await page.evaluate(() => Object.keys(PAGE_KINDS).filter(k => typeof PAGE_KINDS[k].open === 'function'));
    const bad = [];
    for (const k of kinds) bad.push(...await visit(k, k => PAGE_KINDS[k].open(), k));
    ok(kinds.length > 10 && !bad.length, `every page of the rail draws with one node, no agent and no space (${kinds.length} pages; ${bad.join('; ').slice(0, 600)})`);
    const still = await page.evaluate(() => ({ agents: AGENTS.length, projects: (state.projects || []).length, sessions: (state.sessions || []).length }));
    ok(still.agents === 0 && still.projects === 0 && still.sessions === 0, `still as new while they were walked (${JSON.stringify(still)})`);
    // The dialogs a new install's first presses open: a space, a node.
    const dialogs = [];
    for (const [what, fn] of [['New space', () => { openProjectsTab(); openNewProject(); }],
                              ['the bell', () => document.getElementById('bBell')?.click()],
                              ['the profile', () => PAGE_KINDS.profile?.open()]]){
      dialogs.push(...await visit(what, fn));
      await page.evaluate(() => document.querySelectorAll('.modal:not([hidden])').forEach(m => { m.hidden = true; }));
      await page.keyboard.press('Escape');
    }
    ok(!dialogs.length, `the first dialogs open whole (${dialogs.join('; ').slice(0, 400)})`);
  });

  // ---- the first space --------------------------------------------------------
  await section('the first space', async () => {
    const made = await api('/api/create', { name: 'first', mode: 'init' });
    ok(made.status === 200 && !made.body?.error, `the first space is made (${made.status} ${made.body?.error || made.body?.name || ''})`);
    const name = made.body?.name || 'first';
    await page.evaluate(() => refresh());
    await page.waitForFunction(n => (state.projects || []).some(p => p.name === n), name, { timeout: patience(30000) });
    const bad = await visit('Spaces', () => openProjectsTab());
    const card = await page.evaluate(n => { const c = document.querySelector(`.pcard[data-row="${CSS.escape(n)}"]`);
      return c ? { text: c.textContent.replace(/\s+/g, ' ').trim().slice(0, 200), buttons: [...c.querySelectorAll('button')].map(b => b.textContent.trim()).filter(Boolean) } : null; }, name);
    ok(!bad.length && !!card, `the Spaces page draws the first space's card with no agent on the install (${bad.join('; ').slice(0, 400)}; ${JSON.stringify(card).slice(0, 300)})`);
    ok(!!card && !card.buttons.some(b => /^Start agent$|^Manage agent$/.test(b)),
       `and the card offers no Start for an agent that is not there (${card?.buttons.join(', ')})`);
    // New space on the Spaces page asks a name alone: the only node there is
    // is the space's as it is made, or its card says to go and pick one.
    const byName = await api('/api/repos', { action: 'create', name: 'By its name' });
    await page.evaluate(() => refresh());
    await page.waitForFunction(k => (state.projects || []).some(p => p.name === k), byName.body?.key, { timeout: patience(30000) }).catch(() => {});
    const on = await page.evaluate(async k => ({ space: (state.projects || []).find(p => p.name === k)?.prefs?.node,
      nodes: (await (await fetch('/api/v1/nodes')).json()).nodes.filter(n => n.kind !== 'local').map(n => n.id),
      card: document.querySelector(`.pcard[data-pkey="${CSS.escape(k)}"]`)?.textContent.replace(/\s+/g, ' ') || '' }), byName.body?.key);
    ok(on.nodes.length === 1 && on.space === on.nodes[0] && !/no node to run/.test(on.card),
       `a space made by its name alone is on the install's one node (${JSON.stringify(on).slice(0, 300)})`);
    await api('/api/repos', { action: 'delete', key: byName.body?.key });
    await page.evaluate(() => refresh());
    // What a person does first in it: a roadmap item, a bug, a file. Each
    // puts the first row in a view, and a row is where a view names the
    // space's agent.
    const item = await api('/api/roadmap', { project: name, action: 'add', text: 'the first thing to do' });
    const bug = await api('/api/bugs', { project: name, action: 'add', title: 'the first bug', severity: 'low' });
    writeFileSync(`${W}/workspace/${name}/notes.txt`, 'a first file\n');
    ok(item.status === 200 && bug.status === 200, `a first roadmap item and a first bug are added (${item.status} ${item.body?.error || ''}; ${bug.status} ${bug.body?.error || ''})`);
    // Its notebook, every view of it, and its settings.
    const views = await page.evaluate(n => { openNotebook(n); const nb = getNotebook(n);
      return [...(nb.root?.querySelectorAll('.nbview[data-view]') || [])].map(v => v.dataset.view); }, name);
    const nbBad = [];
    for (const v of views) nbBad.push(...await visit(`notebook ${v}`, ([n, v]) => { openNotebook(n, v); }, [name, v], 2500));
    ok(views.length >= 8 && !nbBad.length, `every view of its notebook draws (${views.length} views; ${nbBad.join('; ').slice(0, 600)})`);
    const setBad = await visit('its settings', n => openSpaceSettings(n), name);
    ok(!setBad.length, `its settings draw (${setBad.join('; ').slice(0, 400)})`);
    await page.evaluate(() => document.querySelectorAll('.modal:not([hidden])').forEach(m => { m.hidden = true; }));
    // Start, as a stale press or a link could still ask for it.
    const startBad = await visit('Start agent', n => openClaude(n), name);
    ok(!startBad.length, `asking to start an agent there throws nothing (${startBad.join('; ').slice(0, 400)})`);
    await page.keyboard.press('Escape');
    // Every page again, now that a space is on the install.
    const kinds = await page.evaluate(() => Object.keys(PAGE_KINDS).filter(k => typeof PAGE_KINDS[k].open === 'function'));
    const again = [];
    for (const k of kinds) again.push(...await visit(k, k => PAGE_KINDS[k].open(), k));
    ok(!again.length, `and every page of the rail draws with one space and no agent (${again.join('; ').slice(0, 600)})`);
  });

  // ---- where the first agent is added -----------------------------------------
  await section('the Library with the catalog out of reach', async () => {
    const bad = await visit('Library', () => PAGE_KINDS.library.open());
    await sleep(patience(1500));
    const said = await page.evaluate(() => (document.querySelector('.pane:not([hidden]) .tabbody, #panes')?.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 300));
    const after = [...bad, ...(await broken())];
    ok(!after.length && said.length > 20, `the Library draws and says where it stands (${after.join('; ').slice(0, 300)}; "${said.slice(0, 160)}")`);
    for (const p of ['/api/library?view=browse&kind=agent&limit=60', '/api/catalog', '/api/toolchains', '/api/v1/nodes']){
      const r = await api(p);
      ok(r.status < 500 && r.body !== null, `${p} answers on a new install (${r.status})`);
    }
  });

  ok(!/Traceback \(most recent call last\)/.test(c.log()), `the controller's own log holds no traceback (${(c.log().match(/Traceback[\s\S]{0,600}/) || [''])[0].split('\n').slice(-3).join(' / ').slice(0, 300)})`);
} finally {
  if (beat) clearInterval(beat);
  await stop(c);
}
await done(browser);
