// Shared plumbing for the dashboard browser tests. run.sh starts the server
// and hands over the URL, the Chromium binary and the fixture directory in
// the environment; each test file opens its own pages and reports PASS/FAIL
// lines, exiting non-zero on any failure.
import os from 'node:os';
import { mkdirSync } from 'node:fs';
import { basename } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'module';
import { writeFileSync, readFileSync, existsSync } from 'fs';
import { execFileSync } from 'child_process';
// require, not import: ESM resolution ignores NODE_PATH, and the image's
// Playwright is a global install (/usr/lib/node_modules), not a dependency
// of this directory. CJS resolution honors NODE_PATH, which run.sh sets.
const playwright = createRequire(import.meta.url)('playwright');
const { chromium } = playwright;
// Which engine this run of the suite is in
// (every suite in all three): run.sh runs each suite once per engine the
// store carries and says which here. Chromium unless told.
export const ENGINE = process.env.DASHBOARD_TEST_ENGINE || 'chromium';
if (!playwright[ENGINE]) throw new Error(`no Playwright engine called ${ENGINE}`);

// run.sh hands the URL over; the port in it is picked per run, so there is no
// default worth having: a hardcoded one would run the suite against whatever
// happens to answer there, which is the failure the runner refuses to allow.
export const URL = process.env.DASHBOARD_TEST_URL
  || (() => { throw new Error('DASHBOARD_TEST_URL is not set. Run this through '
                              + '`aerie dashboard test`, which starts the server'); })();
export const DIR = process.env.DASHBOARD_TEST_DIR;
const CHROME = process.env.DASHBOARD_TEST_CHROME;
const CREDS = { username: 'test', password: 'test' };

let pass = 0, fail = 0;
// Where a suite spends its time, on request. A file that runs real jobs
// against a real agent is minutes long, and until this existed the only way
// to find the slow part was to guess: AERIE_TEST_TIMING=1 prefixes each result
// with the seconds since the last one, so the gaps name themselves.
const TIMING = process.env.AERIE_TEST_TIMING === '1';
const startedAt = Date.now();
let lastAt = startedAt;
export const ok = (cond, name) => {
  const gap = TIMING ? `[+${((Date.now() - lastAt) / 1000).toFixed(1)}s] ` : '';
  lastAt = Date.now();
  // Named by its engine outside Chromium, so a result, a flake and a
  // failure in one engine are told apart from the same check in another.
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + gap + (ENGINE === 'chromium' ? '' : `[${ENGINE}] `) + name);
  cond ? pass++ : fail++;
};
// What a lab suite walked, for the lab's own record: one line
// for a subject (a system, a git host) and what it said it was, printed only
// when nothing has failed since `since` (failed, read before the
// subject's first check). `aerie tests lab` reads these lines off the run and
// keeps each, dated, in scripts/dashboard/lab-record.json, which the vetted
// lines are read from.
// A check this engine cannot make: said as skipped, with why,
// never passed. The register reads SKIP lines as their own status.
export const skip = (name, why) => console.log(`SKIP  ${ENGINE === 'chromium' ? '' : `[${ENGINE}] `}${name}: ${why}`);
export const failed = () => fail;
export const record = (suite, subject, said, since = 0) => {
  if (fail > since) return false;
  console.log(`RECORD  suite=${suite} subject=${subject} said=${String(said || '').replace(/\s+/g, ' ').trim().slice(0, 200)}`);
  return true;
};
// A part of a suite, run so that what throws inside it is one FAIL under
// its name and the file goes on to its next part. A suite is a
// run of blocks, each about one thing; a wait that ran out or a press on
// something that was not there threw, the file ended there with no total,
// and everything after it in the file went unrun and unsaid: the next
// reader fixed the first failure to find the second. What was thrown is
// said with where in the suite it was, and counts as one failure.
const asking = new Set();     // the pages whose questions a suite answers
export const section = async (name, fn) => {
  try { await fn(); }
  catch (e) {
    // Where in the suite, not where in this library: the first place on
    // the way out that is the suite's own, and what was being waited for
    // where the browser says (a timeout's first line names neither).
    const frames = [...String(e?.stack || '').matchAll(/([\w.-]+\.mjs):(\d+):\d+/g)];
    const where = frames.find(f => f[1] !== 'lib.mjs') || frames[0];
    const lines = String(e?.message || e).split('\n').map(l => l.replace(/\x1b\[\d+m/g, '').trim()).filter(Boolean);
    const waited = lines.find(l => /^- waiting for /.test(l));
    console.log(`FAIL  ${name}: this part stopped${where ? ` at ${where[1]}:${where[2]}` : ''} (${
      (lines[0] || 'it threw').slice(0, 220)}${waited ? `; ${waited.slice(2, 200)}` : ''})`);
    fail++;
    // A command the part ran that failed: how it ended and its last words.
    // Its message's first line is the command alone, the script after it,
    // and what it said last of all, past what is quoted above.
    if (e && (e.status != null || e.signal || e.stderr != null)){
      const said = String(e.stderr || '').split('\n').map(l => l.trim()).filter(Boolean).slice(-4).join(' | ');
      console.log(`[part] the command ended ${e.signal ? `on ${e.signal}` : `with status ${e.status}`}${e.code ? ` (${e.code})` : ''}; it said last: ${said.slice(0, 600) || 'nothing'}`);
    }
    // The answers the part queued for questions it never came to are its
    // own: left in the queue, each answered a later part's question in that
    // part's place (a Delete it meant to decline went through), and one
    // stopped part read as three unrelated failures.
    let left = 0;
    for (const p of asking){ left += p.answers.length; p.answers.length = 0; }
    if (left) console.log(`[part] ${left} answer(s) the stopped part had queued are dropped, so no later question is answered by them`);
  }
};
// The browser is optional: not every file here drives a page. version.mjs
// exercises a module through the CLI that shares it, and still wants the
// same pass/fail tally and exit code as the browser files.
export const done = async browser => {
  for (const ctx of browser?.contexts() || [])
    for (const p of ctx.pages()){ await leaveNotebooks(p); await flushCoverage(p); }
  // A request a suite's route still held as the browser closed (a poll the
  // page sent after its last check, fetched for the route's own answer)
  // threw from the route with nobody to catch it, and ended a suite that
  // had passed every check as a failure. Each page's routes are taken off
  // first, with what they still hold let go.
  for (const ctx of browser?.contexts() || [])
    for (const p of ctx.pages()) await p.unrouteAll({ behavior: 'ignoreErrors' }).catch(() => {});
  await browser?.close();
  console.log(`\n${pass} passed, ${fail} failed`
              + (TIMING ? ` in ${((Date.now() - startedAt) / 1000).toFixed(1)}s` : ''));
  process.exit(fail ? 1 : 0);
};
export const sleep = ms => new Promise(r => setTimeout(r, ms));
// What in an answer breaks a released app's pin: a field the
// pin names gone or of another type, on the answer or on a row. The
// language is test/device-api.json's: types are string, number, boolean,
// object, array, null, any or a union like string|null; KEY? is checked
// only when present, LIST[].FIELD on every row, LIST[] a row's columns by
// position, and A.B a field of an object. Held by appapi.mjs.
const pinKind = v => v === null ? 'null' : Array.isArray(v) ? 'array' : typeof v;
const pinFits = (v, want) => want === 'any' || want.split('|').includes(pinKind(v));
export function pinBreaks(body, reads, where){
  const out = [];
  for (const [key, want] of Object.entries(reads || {})){
    const optional = key.endsWith('?');
    const k = optional ? key.slice(0, -1) : key;
    const tuple = k.endsWith('[]');
    const [head, ...rest] = tuple ? [k.slice(0, -2)] : k.split('[].');
    const top = head.split('.').reduce((o, p) => (o && typeof o === 'object' && p in o ? o[p] : undefined), body);
    if (top === undefined){ if (!optional && !rest.length) out.push(`${where}: no "${head}"`); continue; }
    if (tuple){
      for (const row of top){
        if (!Array.isArray(row) || row.length < want.length){ out.push(`${where}: a row of ${head} is not ${want.length} long`); break; }
        const bad = want.findIndex((t, i) => !pinFits(row[i], t));
        if (bad >= 0){ out.push(`${where}: ${head}[][${bad}] is ${pinKind(row[bad])}, pinned ${want[bad]}`); break; }
      }
    } else if (rest.length){
      for (const row of Array.isArray(top) ? top : []){
        if (!(rest[0] in row)){ if (!optional) out.push(`${where}: a row of ${head} has no "${rest[0]}"`); break; }
        if (!pinFits(row[rest[0]], want)){ out.push(`${where}: ${head}[].${rest[0]} is ${pinKind(row[rest[0]])}, pinned ${want}`); break; }
      }
    } else if (!pinFits(top, want)) out.push(`${where}: "${head}" is ${pinKind(top)}, pinned ${want}`);
  }
  return out;
}
// The page's requests have landed and nothing new has been asked for
// `quiet` ms: what a fixed sleep after opening a tab or a view was standing
// in for. A sleep of 400ms paid 400ms whether the fetch took 30ms or 300,
// and uniform.mjs paid it on every one of its 27 kinds in every section.
// Capped, because a page that keeps asking (a poll in flight) is
// still a page to measure.
export async function settled(page, { quiet = 150, cap = 3000 } = {}){
  const t0 = Date.now();
  for (;;){
    const { n, lastDone } = page.inFlight ? page.inFlight() : { n: 0, lastDone: 0 };
    const since = Date.now() - Math.max(lastDone, t0);
    if (n === 0 && since >= quiet) return;
    if (Date.now() - t0 > cap) return;
    await sleep(n ? 40 : Math.max(10, quiet - since));
  }
}

// A window says it has left its notebooks before it goes. A person's
// browser does this itself, on pagehide, with its session cookie; a harness
// page authenticates with an injected header, which a request sent during
// unload does not carry, and Playwright's close runs no pagehide at all. So
// the same call is made here, while the page can still authenticate it:
// without it the next file met this one's windows as "your other window"
// for the seat's fifty seconds.
export async function leaveNotebooks(p){
  await p.evaluate(() => typeof notebooks === 'undefined' ? null
    : Promise.all([...notebooks.values()].map(n => n.leave?.())))
    .catch(() => {});
}

// Function coverage: under `aerie tests coverage` the copy the
// run is made from is instrumented and every page keeps its counts in
// window.__bbcovc; they are written out when a page closes and when a
// suite is done, one file per page, for the run to merge into the tree's
// .bb-map/coverage.json. Nothing here does anything without the directory
// the harness names.
export async function flushCoverage(p){
  const dir = process.env.AERIE_COVERAGE_DIR;
  if (!dir) return;
  try {
    const counts = await p.evaluate(() => (typeof __bbcovc === 'undefined' ? null : __bbcovc));
    if (!counts) return;
    const suite = basename(process.argv[1] || 'suite').replace(/\.mjs$/, '');
    mkdirSync(dir, { recursive: true });
    writeFileSync(`${dir}/${suite}-${process.pid}-${Date.now()}.json`, JSON.stringify({ suite, counts }));
  } catch (e) { /* a page already gone has nothing to say */ }
}

export async function closePage(p){
  await leaveNotebooks(p);
  await flushCoverage(p);
  await p.close();
}

// The engine's browser; Chromium's is the store's binary run.sh found, the
// others Playwright's own from the store (PLAYWRIGHT_BROWSERS_PATH). Firefox
// takes no isMobile, so a context asked for one there is made without it
// (a phone's size, touch and density still hold).
export const launch = async () => {
  const b = ENGINE === 'chromium' ? await chromium.launch({ executablePath: CHROME }) : await playwright[ENGINE].launch();
  if (ENGINE === 'firefox'){
    const made = b.newContext.bind(b);
    b.newContext = (o = {}) => { const { isMobile, ...rest } = o; return made(rest); };
  }
  return b;
};

// A page with the test credentials, console errors collected on page.errors,
// and dialogs auto-accepted (recorded on page.dialogs): the confirmations
// are part of what the tests check.
export async function newPage(browser, { tour = false, ...opts } = {}){
  // The Authorization header is sent preemptively: the server answers 401
  // without a WWW-Authenticate challenge now (the challenge is what popped
  // the browser dialog), and httpCredentials alone only reacts to one.
  const ctx = await browser.newContext({
    httpCredentials: CREDS,
    extraHTTPHeaders: { Authorization: 'Basic '
      + Buffer.from(`${CREDS.username}:${CREDS.password}`).toString('base64') },
    ...opts });
  // The first-use tour would stand over every page a suite looks at:
  // off unless the suite asks for it.
  if (!tour) await ctx.addInitScript(() => { window.AERIE_NO_TOUR = true; });
  // The last presses the page was given, for a wait that times out after one
  // (page.timedOut): where the mouse went down, where it came up, whether
  // what was pressed was still on the page and alive by then, and whether a
  // click came of it. A press that did nothing under load read the same as a
  // page that was slow to answer it. Kept on the document, so the page's own
  // names (surface.mjs) are as they were.
  await ctx.addInitScript(() => {
    const said = e => !e?.tagName ? "?" : e.tagName.toLowerCase() + (e.id ? "#" + e.id : "")
      + Object.keys(e.dataset || {}).slice(0, 2).map(k => `[${k}=${String(e.dataset[k]).slice(0, 24)}]`).join("")
      + (e.matches?.(":disabled") ? " (disabled)" : "");
    const log = [];
    let cur = null;
    Object.defineProperty(document, "__bbPresses", { value: () => log.map(p => ({ ago: Date.now() - p.at, down: p.down, up: p.up, click: p.click,
      // With no up to say it at, as they are when asked: a control that went dead under the mouse is sent no up at all.
      left: p.left ?? (p.el ? !p.el.isConnected : false), dead: p.dead ?? !!p.el?.closest?.(":disabled") })) });
    const on = (t, f) => document.addEventListener(t, f, true);
    on("mousedown", e => { cur = { at: Date.now(), down: said(e.target), el: e.target }; log.push(cur); if (log.length > 6) log.shift(); });
    on("mouseup", e => { if (!cur) return;
      cur.up = e.target === cur.el ? "the same" : said(e.target);
      cur.left = !cur.el.isConnected; cur.dead = !!cur.el.closest?.(":disabled"); });
    on("click", e => {
      if (cur && cur.up && !cur.click) cur.click = e.target === cur.el ? "the same" : said(e.target);
      else { log.push({ at: Date.now(), down: null, click: said(e.target) }); if (log.length > 6) log.shift(); }
      cur = null; });
  });
  const page = await ctx.newPage();
  // Every wait in this suite is a guess about how long a poll, a subprocess and
  // a repaint take on THIS box, and this box also runs CI, the live dashboard
  // and whatever the operator is doing. Rather than re-guess at two hundred
  // call sites, the default is set here and the explicit ones are stretched by
  // the same multiple below: AERIE_TEST_SLOW=2 doubles them, which is what the CI
  // job sets. A wait that is too long costs seconds on a failure; one that is
  // too short costs a red run that was never about the code (bug #13).
  page.setDefaultTimeout(patience(30000));
  // What the page has in flight, for the wrapper below: a wait that runs
  // out while the page is still asking the server is a slow page, not an
  // absent element.
  // Each request by when it began, not a count that goes up and down: a
  // request cut off by a reload or a navigation never says it finished or
  // failed (twelve in flight at a reload stayed counted
  // for good, and cards.mjs, which reloads often, read 34 in flight on a
  // page at rest), so a suite that reloads read as asking the server
  // forever: every wait that ran out was given three budgets, and
  // settled never saw the page at rest. What
  // is still open when the page asks for a new document of its own is the
  // old document's and is dropped; and a request that began longer ago
  // than BUSY_MS is not a page about to answer.
  const BUSY_MS = 20000;
  const open = new Map();
  let lastDone = Date.now();
  const inFlight = () => {
    const cut = Date.now() - BUSY_MS;
    let n = 0;
    for (const at of open.values()) if (at >= cut) n++;
    return n;
  };
  page.on("request", r => {
    let own = false;
    try { own = r.isNavigationRequest() && r.frame() === page.mainFrame(); } catch (e) { /* a frame already gone */ }
    if (own) open.clear();
    open.set(r, Date.now());
  });
  for (const ev of ["requestfinished", "requestfailed"]) page.on(ev, r => { open.delete(r); lastDone = Date.now(); });
  // For settled() below: what is in flight, and when the last answer came.
  page.inFlight = () => ({ n: inFlight(), lastDone });
  // What the page held when a wait, or a press that never landed, ran out
  // of time: printed before the error is thrown on, since a suite that ends
  // on an uncaught timeout says only what it waited for. `sel` is the
  // press's own target: how many of it the page has now, and where the page
  // is, tell a control a redraw took from one that was never drawn.
  page.timedOut = async (what, sel) => {
    try {
      const seen = await page.evaluate(sel => ({
        tabs: (typeof tabs !== "undefined" ? tabs : []).map(t => t.kind),
        active: typeof active !== "undefined" ? active : null,
        // Which tab each pane shows and which view a shown notebook is
        // on: a wait for something drawn in a panel that is not on
        // screen times out looking exactly like one that never drew.
        panes: (typeof panes !== "undefined" ? panes : []).map(id =>
          id ? ((typeof tabs !== "undefined" ? tabs : []).find(t => t.id === id)?.kind || "?") + ":" + id : null),
        nbView: [...document.querySelectorAll(".nbview:not([hidden])")]
          .filter(v => v.offsetParent !== null).map(v => v.dataset.view),
        projects: (state?.projects || []).map(p => p.name),
        sessions: (state?.sessions || []).map(s => s.name),
        nodes: (state?.node_runners || []).length,
        // What ready() waits on, which is the most common wait there is:
        // the doctor dot going ok. A failing check anywhere keeps it red.
        docDot: (() => { const d = document.getElementById("docDot");
                         return d ? `${d.hidden ? "hidden " : ""}${d.className}` : "absent"; })(),
        doctor: (state?.doctor?.checks || [])
          .filter(c => c.level !== "ok").map(c => `${c.level} ${c.text}`).slice(0, 4),
        ...(sel ? { at: location.hash, body: document.body.className,
                    has: (() => { try { return document.querySelectorAll(sel).length; } catch (e) { return "?"; } })(),
                    open: [...document.querySelectorAll("dialog[open], .modal:not([hidden])")].map(d => d.id).slice(0, 4) } : {}),
      }), typeof sel === "string" ? sel : null);
      console.log(`[${what}] timed out; the page at that moment: ` + JSON.stringify(seen));
      // ...and the presses before it, the newest last: one whose click never
      // came says whether what was pressed left the page or went dead under it.
      const presses = await page.evaluate(() => (document.__bbPresses?.() || []).slice(-3).map(p => `${p.ago} ms before: `
        + (p.down === null ? `a click with no press of the mouse before it, on ${p.click}`
          : `down on ${p.down}, ${p.up === undefined ? "no up reached the page" : "up on " + p.up}`
            + `${p.left ? ", and what was pressed had left the page" : ""}${p.dead ? ", and what was pressed was disabled" : ""}, ${p.click ? "click on " + p.click : "NO click"}`)));
      if (presses.length) console.log(`[${what}] the last presses: ` + presses.join(" | "));
    } catch { /* the page may be gone, which is its own answer */ }
    if (page.errors?.length)
      console.log(`[${what}] console errors so far: ` + page.errors.slice(-3).join(" | "));
  };
  for (const m of ["waitForFunction", "waitForSelector"]){
    const real = page[m].bind(page);
    page[m] = async (...args) => {
      // waitForFunction(fn, arg, options): options passed second, where the
      // function's argument goes (208 waits did), were the 30s default with
      // the object handed to the page. Moved to where they belong
      // when there is nothing third, never below that default, which every
      // one of them has run on: a 40s wait now waits 40s, and a 10s one
      // keeps the 30s it was proven against.
      if (m === "waitForFunction" && args.length === 2 && args[1] && typeof args[1] === "object"
          && !Array.isArray(args[1]) && Object.keys(args[1]).every(k => k === "timeout" || k === "polling"))
        args = [args[0], null, { ...args[1], ...(typeof args[1].timeout === "number"
          ? { timeout: Math.max(args[1].timeout, 30000) } : {}) }];
      // `tell` among a wait's options is its owner's own question for the
      // page, asked only when the wait times out and printed beside the
      // page's state: what a part that has flaked wants known the next time
      // (which rows, which chip, what was still out), so one sighting
      // explains it. It is handed the wait's own argument.
      let tell = null;
      const opts = args[args.length - 1];
      if (args.length > 1 && opts && typeof opts === "object" && !Array.isArray(opts) && typeof opts.tell === "function"){
        tell = opts.tell;
        args = [...args.slice(0, -1), Object.fromEntries(Object.entries(opts).filter(([k]) => k !== "tell"))];
      }
      const last = args[args.length - 1];
      if (last && typeof last === "object" && typeof last.timeout === "number")
        args[args.length - 1] = { ...last, timeout: patience(last.timeout) };
      // A wait has one budget. It had three: one that ran out
      // while the page had requests in flight, or while the machine's load
      // was at its cores, was given the same time twice more, since four
      // workers on four cores timed out a dozen checks a day. The
      // suites wait on what they check now and run at half the cores, and a
      // whole run with one budget and no doubling flaked no more than one
      // with three; what the spare budgets did by then was make a
      // wait that could never come true cost three times as long.
      const budget = () => (typeof args[args.length - 1]?.timeout === "number" ? args[args.length - 1].timeout : patience(30000));
      // A predicate that answers with a Promise (an async function, or one
      // that returns new Promise) is not asked again by Playwright: the
      // Promise is its answer at the first look, whatever it resolves to
      // (measured 14 Nov: one call and 23 ms for a predicate that resolves
      // false). Twelve waits on the server's answer and two suites' own
      // "at rest" helpers were written that way and waited for nothing. So
      // such a predicate is asked from here, its answer awaited each time,
      // until it is true or the budget is spent; a page that navigates
      // under it is asked again, as Playwright's own wait would be.
      const promised = m === "waitForFunction" && typeof args[0] === "function"
        && (args[0].constructor?.name === "AsyncFunction" || /new Promise|\bawait\b|\.then\(/.test(String(args[0])));
      const asked = async () => {
        const o = args.length >= 3 && args[2] && typeof args[2] === "object" ? args[2] : {};
        const every = typeof o.polling === "number" ? o.polling : 100;
        const end = Date.now() + budget();
        for (;;){
          let h = null;
          try {
            h = await page.evaluateHandle(args[0], args[1]);
            if (await h.evaluate(v => !!v)) return h;
          } catch (e) {
            if (!/context was destroyed|navigation|Target .*closed|frame was detached/i.test(String(e))) throw e;
            if (/Target .*closed/i.test(String(e))) throw e;
          }
          if (h) await h.dispose().catch(() => {});
          if (Date.now() >= end){
            const e = new Error(`page.waitForFunction: Timeout ${budget()}ms exceeded.`);
            e.name = "TimeoutError";
            throw e;
          }
          await sleep(every);
        }
      };
      try {
        return await (promised ? asked() : real(...args));
      } catch (e) {
        // A timeout here says what was waited for and nothing about WHY it
        // never came, which is how the same few files have been rewaited
        // rather than fixed. Measured 18 Sep, and there are two causes, which
        // this dump tells apart. In a full run the server answers /api/status
        // in 10ms first file or last, the box peaks at a load of 2 and a file
        // takes the same seconds as it does alone: those are waits on
        // something another file made untrue, and the dump shows a loaded,
        // healthy page. Right after the machine is disturbed (a session
        // restarting beside the suite) files that pass alone timed out at
        // ready() and passed four times running minutes later: that one is
        // the box, and the dump shows a page that never finished arriving.
        if (e && e.name === "TimeoutError") await page.timedOut("wait");
        if (tell && e && e.name === "TimeoutError"){
          try { console.log("[wait] what this wait asks of the page: " + JSON.stringify(await page.evaluate(tell, m === "waitForFunction" ? args[1] : null))); }
          catch (e2) { console.log("[wait] its own question could not be asked: " + String(e2).split("\n")[0]); }
        }
        throw e;
      }
    };
  }
  page.errors = []; page.dialogs = [];
  // A terminal's socket a scenario refuses (a node that is not there, an
  // account without the right) fails its handshake, which the browser says
  // in the console. Filtered here, not per test: it is the refusal under
  // test, said on the tab, not an error of the page's.
  // With the URL, because "Failed to load resource: 400" names neither what
  // asked nor what was asked for, and a console error nobody can locate is
  // one nobody fixes.
  // The box's own networks changing under the browser: a suite that
  // brings a compose project up or down beside this one makes or takes a
  // Docker network, and Chromium cuts what it has in flight with
  // ERR_NETWORK_CHANGED. That is this machine, not the page: what it cut
  // is not an error of the page's, and a page whose script or document it
  // cut never ran that script, so it is loaded again, a few times at most.
  let netReloads = 0;
  page.on('requestfailed', r => {
    if (!/ERR_NETWORK_CHANGED/.test(r.failure()?.errorText || '')) return;
    if (['document', 'script', 'stylesheet'].includes(r.resourceType()) && netReloads < 3){
      netReloads++;
      console.log(`[net] a network change on this box cut ${r.url().replace(/^https?:\/\/[^/]+/, '')}: loading the page again (${netReloads} of 3)`);
      page.reload().catch(() => {});
    }
  });
  // Only what names the cut itself: the three seconds after one in which a
  // failed fetch or a name not defined was let through as its doing came
  // off with the other layers.
  const cutByNet = text => /ERR_NETWORK_CHANGED/.test(text);
  // WebKit's line for a load of the page's own origin it canceled itself,
  // under a gate's load ("Fetch API cannot load URL due to access control
  // checks"). Nothing the server does is worded so (proven 24 Nov in
  // WebKit: a dropped or reset connection is "Connection terminated
  // unexpectedly", a refusal "the server responded with a status of N", a
  // real cross-origin refusal "Origin ... is not allowed by
  // Access-Control-Allow-Origin"), and each of those is still an error.
  const cutByWebKit = text => {
    // Read whole: a line WebKit ends with a break, or prefixes, matched no
    // anchored pattern and was counted (cards.mjs, 26 Nov).
    const m = /Fetch API cannot load (\w+:\s*\/+\S+?)\.?\s+due to access control checks\.?\s*$/.exec(String(text).trim());
    if (!m) return false;
    // The page's origin, or the harness's own server's: mid-reload WebKit
    // can say the page is elsewhere (sessions.mjs's phone).
    // Any loopback name for the same port is the same server: the page and
    // the harness name it 127.0.0.1 or localhost by turns.
    const loop = h => ['127.0.0.1', 'localhost', '[::1]', '::1'].includes(h) ? 'loopback' : h;
    const key = u => { try { const x = new globalThis.URL(u); return `${x.protocol}//${loop(x.hostname)}:${x.port}`; } catch { return ''; } };
    const own = [page.url(), URL].map(key).filter(Boolean);
    return own.includes(key(m[1].replace(/^(\w+):\s*\/+/, '$1://')));
  };
  page.on('console', m => {
    if (m.type() !== 'error') return;
    const url = m.location()?.url || '';
    if (url.includes('/term') || cutByNet(m.text()) || cutByWebKit(m.text())) return;
    const at = url ? ` [${url.replace(/^https?:\/\/[^/]+/, '')}]` : '';
    // Firefox and WebKit write an Error logged whole as JSHandle@object:
    // its name and message are read off it, so the failure says what it was.
    // Its place in the list is taken at once, filled when read.
    if (!/JSHandle@/.test(m.text())){ page.errors.push(m.text() + at); return; }
    const i = page.errors.push(m.text() + at) - 1;
    Promise.all(m.args().map(a => a.evaluate(v => v instanceof Error ? `${v.name}: ${v.message}` : typeof v === 'object' ? JSON.stringify(v) : String(v)).catch(() => '?')))
      .then(parts => { const said = parts.join(' '); if (!cutByNet(said)) page.errors[i] = said + at; }).catch(() => {});
  });
  // ...and a name the cut script would have defined, missed right after it.
  // WebKit's cancel line comes here, not to the console: its source is the
  // script's, which Playwright raises as a page error, the line cut at its
  // first colon into a name and a message ("...cannot load http: /127...",
  // one slash gone), which is the form cutByWebKit reads. Forgiven on the
  // console alone, it failed cards, sessions, roadmap and mouse under a
  // gate's load.
  page.on('pageerror', e => {
    const t = String(e);
    if (cutByNet(t) || cutByWebKit(t)) return;
    page.errors.push(t);
  });
  page.on('dialog', d => { page.dialogs.push(d.message()); d.accept(); });
  // The page's own questions (page-ask.js) are answered the way the
  // browser's were: their words recorded on page.dialogs, and the first
  // answer pressed on the modal, unless a test queued another on
  // page.answers: an index into the choices, -1 for Cancel, {index, text}
  // for a question with a field, or a function of the question giving one.
  page.answers = [];
  asking.add(page);
  await page.exposeFunction('__bbAsk', q => {
    page.dialogs.push(q.text || q.title);
    const a = page.answers.length ? page.answers.shift() : 0;
    return typeof a === 'function' ? a(q) : a;
  });
  // The project settings are sections, one open at a time.
  // A person opens the section a field is in before using it, and so
  // does a suite: before an action on, or a wait for, a field inside a shut
  // section, its heading is pressed. Only those sections; a check of which
  // one a door opens reads the folds with $eval, which this leaves alone.
  const openRnFor = async (sel, timeout) => {
    if (typeof sel !== 'string' || !/#rn|rnmodal|rngroup/.test(sel)) return;
    // Until the field shows: a section another press is sliding shut still
    // reads open for a third of a second, and pressing it then does nothing
    // before it finishes closing; so it is looked at again until it is shut
    // (and pressed) or the field is on screen.
    const press = () => page.evaluate(s => {
      let el = null;
      try { el = document.querySelector(s); } catch { return 'done'; }
      if (!el) return 'wait';
      const d = el.closest('details.rngroup');
      if (!d) return 'done';
      // Mid-slide either way: wait for it to land (page-motion.js's fold).
      if (d.getAnimations().some(a => a.id === 'fold' && a.playState === 'running')) return 'wait';
      // On a page of settings (a space's page, a notebook's Settings view) a
      // section is picked from the list beside it, not unfolded.
      const split = d.parentElement?.classList.contains('ssplit') ? d.parentElement : null;
      if (split && !d.classList.contains('scur')){
        split.querySelector(`:scope > .snav [data-spick="${d.dataset.sect.split(':')[1]}"]`)?.click();
        return 'wait';
      }
      if (!d.open){ d.querySelector(':scope > summary').click(); return 'wait'; }
      if (getComputedStyle(d).display === 'none' || el.closest('[hidden]')) return 'done';
      return el.checkVisibility?.() ?? el.offsetParent !== null ? 'done' : 'wait';
    }, sel).catch(() => 'done');
    const until = Date.now() + Math.min(timeout ?? patience(30000), patience(30000));
    for (;;){
      if (await press() === 'done' || Date.now() > until) return;
      await new Promise(r => setTimeout(r, 100));
    }
  };
  // A dialog put away gives its history entry back a task later
  // (backRelease), and the going back lands later still: an address gone to
  // in between is undone by it, and the page is left where the dialog was
  // opened (cards in WebKit, 28 Nov: a reload at #/people/users found the
  // page at #/spaces). Nobody types an address that fast; a suite does, so a
  // navigation waits out a give-back that is on its way.
  for (const m of ['goto', 'reload']){
    const real = page[m].bind(page);
    page[m] = async (...args) => {
      await page.evaluate(() => new Promise(r => setTimeout(r, 0)))
        .then(() => page.waitForFunction(() => typeof backGiving === 'undefined' || !backGiving, null, { timeout: 5000 }))
        .catch(() => {});
      return real(...args);
    };
  }
  // A press waits for what it presses to arrive. A row a chip's change
  // brings in waits its turn drawn small (the move's delay, filled
  // backwards) and then grows into its place, its × a button's half-width
  // from where it will be. Standing still as it waits, it reads to
  // Playwright as ready: the press went down on the ×, the row grew under
  // it, the lift landed beside the ×, and the two made no click, with nothing
  // said (notices in Firefox, twice in two gates; measured in Chromium and
  // Firefox with a press held across the move). Nobody presses a row not yet
  // drawn; a suite does, so it waits out a move of the control or of
  // anything around it, where the move is one that ends.
  const arrived = async sel => {
    if (typeof sel !== 'string') return;
    const h = await page.$(sel).catch(() => null);
    if (!h) return;
    await h.evaluate(async el => {
      const moving = [];
      for (let e = el; e && e.getAnimations; e = e.parentElement)
        for (const a of e.getAnimations()){
          const t = a.effect?.getComputedTiming?.();
          if (a.playState !== 'running' || !t || !Number.isFinite(t.endTime)) continue;
          if (a.effect.getKeyframes().some(k => k.transform && k.transform !== 'none')) moving.push(a.finished.catch(() => {}));
        }
      if (moving.length) await Promise.race([Promise.all(moving), new Promise(r => setTimeout(r, 2000))]);
      // ...and a scroll the page itself has under way (it follows a card it
      // moved, smoothly): a press that went down on a button then and
      // lifted thirty pixels of scroll later made no click. Where the
      // target is one frame on is where it was, or it is waited on until
      // it has stood still for three.
      const at = () => { const r = el.getBoundingClientRect(); return `${r.left},${r.top}`; };
      const frame = () => new Promise(r => { requestAnimationFrame(() => r()); setTimeout(r, 120); });
      let was = at();
      await frame();
      if (at() !== was){
        const until = performance.now() + 2000;
        for (let still = 0; still < 3 && performance.now() < until;){ was = at(); await frame(); still = at() === was ? still + 1 : 0; }
      }
    }).catch(() => {});
    await h.dispose().catch(() => {});
  };
  for (const m of ['fill', 'selectOption', 'click', 'check', 'uncheck', 'type', 'press', 'setChecked', 'waitForSelector']){
    const real = page[m].bind(page);
    page[m] = async (sel, ...rest) => {
      const opts = rest[rest.length - 1];
      const hidden = m === 'waitForSelector' && ['hidden', 'detached', 'attached'].includes(opts?.state);
      if (!hidden) await openRnFor(sel, typeof opts?.timeout === 'number' ? opts.timeout : undefined);
      if (m === 'waitForSelector') return real(sel, ...rest);
      if (['click', 'check', 'uncheck', 'setChecked'].includes(m)) await arrived(sel);
      try { return await real(sel, ...rest); }
      catch (e) {
        if (e && e.name === 'TimeoutError') await page.timedOut(m, sel);
        throw e;
      }
    };
  }
  return page;
}

// Flip the stub `aerie doctor` between the ok and failing fixtures.
export const doctorFixture = name =>
  writeFileSync(`${DIR}/doctor.txt`, readFileSync(`${DIR}/doctor-${name}.txt`));

// A throwaway tmux session for a test that has ended the fixture ones. Only
// on the harness's private server: run.sh unsets TMUX and points TMUX_TMPDIR
// at its scratch dir, and this refuses to run unless both are so: a client
// inside a tmux session ignores TMUX_TMPDIR and would create (and later, the
// cleanup would kill) on the real server.
export function tmuxNew(name, dir = '/tmp', cmd = []){
  if (process.env.TMUX || !process.env.TMUX_TMPDIR)
    throw new Error('tmuxNew: not on the private tmux server, refusing');
  execFileSync('tmux', ['new-session', '-d', '-s', name, '-c', dir, ...cmd]);
}
// What a pane on that private server currently shows. For checking that
// something was typed into a session without being submitted: the screen is
// the only place text that has not been sent to a program exists.
export function tmuxCapture(name){
  if (process.env.TMUX || !process.env.TMUX_TMPDIR)
    throw new Error('tmuxCapture: not on the private tmux server, refusing');
  // -J joins what the pane merely wrapped, so a long line typed into an
  // 80-column pane still reads as the one line it is.
  return execFileSync('tmux', ['capture-pane', '-p', '-J', '-t', name]).toString();
}
// End one on that same private server. `fresh` puts the fixture sessions back
// before the next file, so a test may end one it needs gone.
export function tmuxKill(name){
  if (process.env.TMUX || !process.env.TMUX_TMPDIR)
    throw new Error('tmuxKill: not on the private tmux server, refusing');
  try { execFileSync('tmux', ['kill-session', '-t', name]); } catch { /* already gone */ }
}
// A tmux format string evaluated against a session on that same private server.
export function tmuxFmt(name, fmt){
  if (process.env.TMUX || !process.env.TMUX_TMPDIR)
    throw new Error('tmuxFmt: not on the private tmux server, refusing');
  return execFileSync('tmux', ['display-message', '-p', '-t', name, fmt]).toString().trim();
}

// Poll the server from node until the stored layout satisfies pred, for
// tests that must not proceed (usually into a reload) before a debounced
// save has actually landed. NOT page.waitForFunction with an async
// predicate: an async function returns a Promise, a Promise is truthy, and
// that wait resolves instantly. Two tests guarded reloads with exactly that
// no-op, and passed only while their other waits happened to outlast the
// 400ms save debounce, until the findings preload made a page fast enough to
// reload inside the window, and the pending save died with it.
export async function layoutSettled(pred, ms = 15000){
  const auth = { Authorization: 'Basic '
    + Buffer.from(`${CREDS.username}:${CREDS.password}`).toString('base64') };
  const t0 = Date.now();
  for (;;){
    const l = (await (await fetch(URL + 'api/status', { headers: auth })).json()).layout;
    if (pred(l)) return l;
    if (Date.now() - t0 > ms)
      throw new Error('layout never settled: ' + JSON.stringify(l));
    await sleep(200);
  }
}

// What animated while `act` ran: recorded, not sampled.
//
// Asking `getAnimations().length > 0` in a round trip after the action only
// works if that round trip lands inside the tween, which is 140-220ms here.
// On an idle box it does; on a loaded one it does not, and the test fails
// with nothing wrong with the page. Wrapping Element.animate answers the
// question that was actually being asked (did this animate) rather than
// the one about whether it still is.
//
// Returns a key per animated element: its id, its data-card, and its classes,
// so a caller can look for whichever of those it knows the element by.
export async function animatedDuring(page, act){
  await page.evaluate(() => {
    window.__anim = [];
    window.__realAnimate = Element.prototype.animate;
    Element.prototype.animate = function(...a){
      // classList rather than className: on an SVG element the latter is an
      // SVGAnimatedString, which joins as "[object SVGAnimatedString]".
      window.__anim.push([this.id, this.dataset?.card,
                          ...(this.classList || [])].filter(Boolean).join(" "));
      return window.__realAnimate.apply(this, a);
    };
  });
  let seen = [];
  try {
    await act();
  } finally {
    // Restored even if the action threw: a patched prototype left behind
    // would follow every later assertion in the file.
    seen = await page.evaluate(() => {
      Element.prototype.animate = window.__realAnimate;
      return window.__anim;
    });
  }
  return seen;
}

// Open a fold and wait for it to stop moving.
//
// The memories and the bug reports slide open now, which means everything
// inside one is in motion for the length of the tween, and Playwright will
// not click a moving target, so a test that reached straight into a freshly
// opened report failed on "element is not stable" under load. Waiting on the
// element's own animations is exact: no sleep to tune, and nothing to
// re-tune when the duration changes.
// Change a fixture out of band, then wait for the page to notice, asking
// again each time instead of asking once and waiting.
//
// The server caches several verdicts behind short TTLs. The Claude auth
// answer is 20 seconds, deliberately: reading it costs a whole node runtime
// (357MB, 0.68s), and bypassing the cache once put the container out of
// memory. The page re-asks on its own fifteen-second poll. So a single
// refresh() straight after rewriting a fixture can be answered from the
// cache, and the next honest answer is up to TTL-plus-a-poll away: a test
// that refreshes once and then waits 25s is waiting on a question it has
// already had answered, and 20 + 15 is more than 25.
//
// Nothing here holds a handle across a repaint either: the condition is
// evaluated in the page on every pass.
// How long a wait gets, stretched when the box is busy. Every timeout in the
// suite is really a guess about how long a poll, a subprocess and a repaint
// take on THIS machine, and this machine also runs CI, an emulator and the
// operator's sessions. A full suite has gone red three times in a day on three
// different waits, each of which passed alone seconds later (bug #13), so the
// honest fix is not another guess but a multiplier: AERIE_TEST_SLOW=2 doubles
// every wait that goes through here, and a run under load can afford it.
//
// Slow by default is deliberate. A wait that is too long only costs seconds
// on the rare failure; one that is too short costs a red run that is not
// about the code, and then an hour proving that.
export const SLOW = Number(process.env.AERIE_TEST_SLOW || 1) || 1;
export const patience = ms => Math.round(ms * SLOW);
// Until `fn` answers something true, looked at every `every` ms, for `ms`
// at most (stretched as every wait here is): what a fixed sleep was a guess
// at. It answers what `fn` last did, so the check after it
// reads the thing that was waited for and fails in its own words when it
// never came. For the page itself, page.waitForFunction; this is for what
// a suite reads from outside it: a file, a tmux session, a job's row.
export const until = async (fn, ms = 5000, every = 50) => {
  const end = Date.now() + patience(ms);
  for (;;){
    let got;
    try { got = await fn(); } catch (e) { got = false; }
    if (got || Date.now() >= end) return got;
    await sleep(every);
  }
};
// A controller a suite started for itself (keys.mjs, keystore.mjs) answers
// its sign-in page, waited for. One that exited, or that never answers, ends
// the suite here as a failure that says so with the end of the controller's
// own log, where the reason is: carried on past, the suite's next request
// died of a refused connection and the run said only "fetch failed".
export async function ownServerUp(proc, base, log){
  let code;
  proc.on('exit', c => { code = c ?? -1; });
  const tries = patience(240);
  for (let i = 0; i < tries && code === undefined; i++){
    try { if ((await fetch(`${base}/login`)).status === 200) return; } catch { /* not up yet */ }
    await sleep(250);     // the loop's own period
  }
  let tail = '';
  try { tail = readFileSync(log, 'utf8').trim().split('\n').slice(-12).join('\n'); } catch { /* no log to read */ }
  ok(false, `the suite's own controller at ${base} ${code === undefined ? `did not answer its sign-in page in ${Math.round(tries / 4)}s`
    : `exited ${code} before it answered`}; its log ${tail ? `ends:\n${tail}` : 'is empty'}`);
  proc.kill('SIGKILL');
  await done();
}
// A pause on purpose, for a check that something did NOT happen: there is
// no event to wait for, only time in which it could have. Named apart from
// sleep so that what is left of the fixed pauses says it is one of these.
export const quiet = ms => sleep(ms);

// A project's settings save a section at a time:
// each section's bar has Save, or with a session of this account running and
// a change it takes only at its start (the author, reads, the model) both
// Save, keep it running and Save and end it at once. sectSave presses one
// section's and waits for it to finish: "" when it saved, else what its bar
// says went wrong. `end` picks Save and end it where the bar offers it.
// A page of settings (a project's Settings view, Controller settings,
// Profile) shows one section at a time, picked from the list beside it;
// the project's dialog shows them all. A suite picks the
// section before it touches a field there; where there is no list this does
// nothing.
export async function splitPick(page, id){
  await page.evaluate(s => document.querySelector(`.doc.on .ssplit > .snav [data-spick="${s}"], .ssplit > .snav [data-spick="${s}"]`)?.click(), id);
  await faded(page);
}
// A press's fade through over (fadeThrough): the still copy of what went out
// gone and what came in at rest, which is when a person reads it; read
// sooner, a list counts the copy beside its replacement.
export const faded = page => page.waitForFunction(() => !document.querySelector('.fghost')
  && !document.getAnimations().some(a => a.id === 'fadein' && a.playState === 'running'),
  null, { timeout: 5000 });
export const rnSect = splitPick;

// A space's settings, on its own page (tab-space.js), as its card's Settings
// opens them: filled afresh from what is stored unless `fresh` is false, and
// at a section when `sect` names one.
export async function spaceSettings(page, name, { sect = '', fresh = true, timeout = 10000 } = {}){
  await page.evaluate(([n, s, f]) => {
    if (f && rnHost && rnMode === 'project'){ settingsOut(); rnFor = null; }
    openSpaceSettings(n, s);
    drawPanes();
  }, [name, sect, fresh]);
  await page.waitForSelector('.doc.on .spsettings > .box', { timeout: patience(timeout) });
}

// A section bar's own verbs: a form's foot holds others beside them (the
// Repository section's Unlink), as the page's RN_VERBS says.
const RN_VERBS = '[data-rnsave],[data-rnkeep],[data-rnrevert],[data-rnend]';
export async function sectSave(page, sect, { end = false, timeout = 15000 } = {}){
  timeout = patience(timeout);
  await rnSect(page, sect);
  const bar = `.rnbar[data-rnbar="${sect}"]`;
  const which = await page.$eval(bar, (b, end) => b.querySelector('[data-rnkeep]').hidden ? 'data-rnsave'
                                                   : end ? 'data-rnend' : 'data-rnkeep', end);
  await page.click(`${bar} [${which}]`);
  await page.waitForFunction(([sel, verbs]) => { const b = document.querySelector(sel);
    return !b || (!b.dataset.busy && (b.querySelector('.state.bad') || [...b.querySelectorAll(verbs)].every(x => x.disabled))); },
  [bar, RN_VERBS], { timeout });
  return page.$eval(bar, b => b.querySelector('.state.bad')?.textContent || '').catch(() => '');
}

// Every section holding a change saved in turn, then the dialog closed (a
// notebook's Settings view has nothing to close). Stops at a section that
// says no, leaving its bar's sentence on screen for the suite to read, and
// returns it.
export async function saveDialog(page, { end = false, timeout = 15000 } = {}){
  // The dialog wakes its bars on a 0 ms timer after a change (index.html's
  // rnmodal wiring), and a check that has just resolved is in the same tick:
  // read the bars after the page's own timers have run, or a change made
  // this instant reads as nothing to save.
  await page.evaluate(() => new Promise(r => setTimeout(r, 0)));
  for (let i = 0; i < 12; i++){
    const sect = await page.evaluate(() => [...document.querySelectorAll('.rnbar')]
      .find(b => !b.dataset.busy && [...b.querySelectorAll('[data-rnsave],[data-rnkeep],[data-rnend]')].some(x => !x.hidden && !x.disabled))
      ?.dataset.rnbar || '');
    if (!sect) break;
    const err = await sectSave(page, sect, { end, timeout });
    if (err) return err;
    // A rename closes the form and draws it again under the new name.
    if (await page.$eval('#rnmodal', e => e.hidden) && !(await page.$('.nbsettings .rnbar, .spsettings .rnbar'))) break;
  }
  if (await page.$eval('#rnmodal', e => !e.hidden) && await page.$eval('#rnCancel', e => !e.hidden)){
    await page.click('#rnCancel');
    await page.waitForFunction(() => document.getElementById('rnmodal').hidden, null, { timeout: patience(timeout) });
  }
  return '';
}

export async function refreshUntil(page, fn, { timeout = 60000, every = 1000 } = {}){
  timeout = patience(timeout);
  const until = Date.now() + timeout;
  for (;;){
    if (await page.evaluate(fn)) return;
    if (Date.now() > until)
      throw new Error(`refreshUntil: the condition never held in ${timeout}ms`);
    await page.evaluate(() => refresh()).catch(() => {});
    await sleep(every);
  }
}

// Hold the poll off while a test drives state it planted itself.
//
// The page refreshes every fifteen seconds and a refresh REPLACES `state`
// from the server. A test that plants something the server does not say
// (state.docker = {on:false}, an attention row, a session that is not there)
// and then makes several assertions about it is racing that timer: usually
// it wins, and about one run in three a tick lands mid-block and the page
// redraws from the truth instead, which
// cost a bisect that blamed a commit.
//
// So: plant, assert, release. `refresh` is a top-level function declaration,
// so the binding can be swapped and put back; nothing in the page has to
// know about this. A poll already out when the hold goes on still lands, so
// the hold waits for it: landing after the caller planted its rows, it put
// the server's back over them.
//
// Every read already out is waited for too: one asked just before
// the hold landed after it, under a gate's load where a read takes long
// enough to straddle, and put the server's back where the caller had planted
// its own. The revisions poll is left running: a walk that waits on a job
// reads its end through it (devapp's dead daemon). A walk that plants a node
// holds the nodes' read as well (holdNodes).
export const holdPoll = async page => {
  await page.evaluate(() => {
    if (!window.__heldRefresh){ window.__heldRefresh = refresh; refresh = async () => {}; }
  });
  await page.waitForFunction(() => !refreshBusy && ![...readings.values()].some(r => r.busy), null, { timeout: 30000 });
};
export const freePoll = page => page.evaluate(() => {
  if (window.__heldRefresh){ refresh = window.__heldRefresh; window.__heldRefresh = null; }
  if (window.__heldLoadNodes){ loadNodes = window.__heldLoadNodes; window.__heldLoadNodes = null; }
  // The status poll is a chain each read schedules the next of:
  // a timer that fired into the held no-op scheduled nothing.
  if (typeof statusLater === 'function') statusLater();
});
// The hold for a walk that plants a node of its own (its report, its
// disks): the status poll, and the nodes' read, which the revisions poll
// asks for whenever a node's heartbeat moves the registry. Held first and
// the reads out waited for after, so the node the walk then finds in the
// list is the one its draws read to the end (firstrun's place step put its
// pool on a node a read then replaced: 17 sightings). freePoll
// gives both back.
export const holdNodes = async page => {
  await page.evaluate(() => { if (!window.__heldLoadNodes){ window.__heldLoadNodes = loadNodes; loadNodes = async () => {}; } });
  await holdPoll(page);
};

// One section is open at a time on a tab and in a notebook view (5 and
// 6 Oct): a check opens the one it works in first, by its key
// (`nodes:advanced`), the way a person does, through its summary.
// `scope` names where: the same key is on every node's row of the Nodes tab.
export async function openSection(page, key, scope = ''){
  const sel = `${scope ? scope + ' ' : ''}details.sect[data-sect="${key}"]`;
  // There first: a node picked a moment ago is still being drawn.
  await page.waitForSelector(sel, { state: 'attached', timeout: 10000 }).catch(() => {});
  await page.evaluate(s => {
    const d = document.querySelector(s);
    if (d && !d.open) d.querySelector(':scope > summary').click();
  }, sel);
  await page.waitForFunction(s => document.querySelector(s)?.open, sel, { timeout: 5000 }).catch(() => {});
}

// The Projects page's Archived fold opened (a locked
// project is archived, its card folded away at the page's foot), so an
// archived card can be read and pressed; the fixture's delta is one.
export async function openArchived(page){
  await page.waitForSelector('.projtab details[data-sect="projects:archived"]', { state: 'attached', timeout: 15000 });
  await page.evaluate(() => { document.querySelector('.projtab details[data-sect="projects:archived"]').open = true; });
}

export async function openFold(page, sel){
  // Resolved to a handle first, and the wait done through that rather than
  // through the selector: these are often Playwright's own selector flavor
  // (`:has(.mname:text-is("tabs"))`), which page.$ understands and the page's
  // own querySelector does not.
  //
  // Retried, because the handle can go stale between resolving it and
  // clicking it: these lists repaint whenever their revision token moves, and
  // a test that files or notes a bug moves it legitimately. The row is then
  // replaced by an equal one and the click lands on a detached node. Nothing
  // is wrong with the page when that happens, so re-resolve and go again rather
  // than making the suite's honesty depend on that gap staying narrow.
  // A section on a page of settings is picked from its list rather than
  // unfolded (splitPick).
  const rn = /data-sect="[a-z]+:(\w+)"/.exec(sel);
  if (rn) await splitPick(page, rn[1]);
  let last;
  for (let attempt = 0; attempt < 4; attempt++){
    const el = await page.$(sel);
    if (!el) throw new Error(`openFold: nothing matches ${sel}`);
    try{
      // Open already is done: a click would shut it, which with one section
      // open at a time a suite meets often (5 Oct).
      if (await el.evaluate(d => d.open && !d.getAnimations().length)) return;
      await (await el.$("summary")).click();
      await page.waitForFunction(d => d.open && !d.getAnimations().length,
                                 el, { timeout: 10000 });
      return;
    }catch(e){
      last = e;
      // Only a stale handle is worth another go; a real failure should fail.
      if (!/not attached|not stable|detached/i.test(String(e))) throw e;
      await sleep(120);
    }
  }
  throw last;
}

// Wait until the page has its first doctor verdict, the last thing to land
// on a fresh instance, so a good "page is ready" marker.
// The closing half of openFold, and racy for the same reason: the click can
// land on a row that a repaint is about to replace, and the replacement comes
// back open. Only clicks while it is actually open, so a retry cannot toggle
// a fold that already did close.
export async function closeFold(page, sel){
  let last;
  for (let attempt = 0; attempt < 4; attempt++){
    const isOpen = await page.$eval(sel, d => d.open).catch(() => false);
    if (isOpen) await page.click(`${sel} summary`).catch(e => { last = e; });
    try{
      await page.waitForFunction(s => {
        const d = document.querySelector(s);
        return d && !d.open && !d.getAnimations().length;
      }, sel, { timeout: 3000 });
      return;
    }catch(e){ last = e; await sleep(120); }
  }
  throw last;
}

// The Doctor's first verdict, which under a whole gate's load comes late:
// its budget is an option, the third argument. Passed as the second it was
// the function's argument, and every suite's first wait gave up at
// Playwright's own thirty seconds, "before its first check".
// A warning counts as a verdict: the world's catalog is the real one, and
// what it answers on the day (nothing, or an index its signature does not
// cover) is a line on the Doctor, not a page that never came up.
export const ready = page => page.waitForFunction(() => {
  const d = document.getElementById('docDot');
  return d && !d.hidden && /\b(ok|warn)\b/.test(d.className);
}, null, { timeout: patience(60000) });

// A real touch gesture through Chromium's gesture recognizer (not synthetic
// pointer events): down at (x,y), optional hold, glide to (x2,y2), lift.
// Chromium's own protocol: a suite using it says `// engines: chromium` at
// its head, and the runner skips it elsewhere, saying so.
export async function finger(page, x, y, x2, y2, holdMs){
  if (ENGINE !== 'chromium') throw new Error(`finger() is Chromium's real touch, and this is ${ENGINE}: say "// engines: chromium" at the suite's head`);
  const cdp = await page.context().newCDPSession(page);
  const touch = (type, tx, ty) =>
    cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x: tx, y: ty }] });
  await touch('touchStart', x, y);
  if (holdMs) await sleep(holdMs);
  const n = 10;
  for (let i = 1; i <= n; i++){
    await touch('touchMove', x + (x2 - x) * i / n, y + (y2 - y) * i / n);
    await sleep(16);                                   // a finger's pace: a frame a step
  }
  await touch('touchEnd', 0, 0);
  // The gesture's own tail: the recognizer decides what the lift was (a
  // tap, a fling) a moment after it, and nothing on the page says when.
  await sleep(250);
  await cdp.detach();
}

// The notebook is a tab now, not a modal: it is *moved* into whichever pane is
// showing it, so "is it open" is a question about where its node lives.
export const nbShown = (page) =>
  page.waitForFunction(() => !!document.querySelector('.pane .nb'),
                       { timeout: 20000 });
// The notebook opens on its first tab (Memory). A file whose subject is one of
// the others says so once, here, rather than every test in it knowing which
// tab the panel happens to start on.
// A notebook view by its button, its group first when the button is in a
// group that is shut (the strip is five groups, a group's views in a
// row under it). `scope` narrows to one notebook.
export async function nbGo(page, v, scope = '.pane .nb'){
  // Found as Playwright finds it, so a scope in its own selector language
  // (version.mjs's :text-is) works here as it does in a click.
  const sel = `${scope} .nbtabs [data-v="${v}"]`;
  // The view's button is in its group's row, drawn only while that group
  // is open, and which group is open can still be changing when this is
  // asked: rules.mjs pressed Roadmap and came straight here, the Overview
  // row read as still open, and the press then waited a minute for a
  // button the redraw had hidden (14 Nov, under load, twice running). So
  // the button is looked at until it shows, its group pressed whenever it
  // does not.
  const until = Date.now() + patience(30000);
  for (;;){
    const el = await page.$(sel);
    const st = el ? await el.evaluate(b => ({ shown: b.checkVisibility(), g: b.dataset.in || '' })).catch(() => null) : null;
    if (st?.shown){
      try { await page.click(`${sel} >> visible=true`, { timeout: 3000 }); return; }
      catch (e) { if (Date.now() > until) throw e; }
    } else if (st?.g){
      await page.click(`${scope} .nbtabs .nbgroups [data-g="${st.g}"] >> visible=true`, { timeout: 3000 }).catch(() => {});
    }
    // Out of time: the plain press, whose own error says what was not there.
    if (Date.now() > until) return page.click(`${sel} >> visible=true`);
    await sleep(100);
  }
}
export const nbTab = async (page, v) => {
  await nbGo(page, v);
  await page.waitForFunction(
    (w) => document.querySelector(`.pane .nb .nbview[data-view="${w}"]`)?.checkVisibility(),
    v, { timeout: 20000 });
};
export const nbGone = (page) =>
  page.waitForFunction(() => !document.querySelector('.pane .nb'),
                       { timeout: 20000 });

// A repository's settings as the server reads them: its own record
// with its project's laid over it, where the node, the dials and what it
// reads, sees and reaches are kept. Read straight from the state file, so a
// suite sees what was written, not what the page last polled.
const stateFile = f => { try { return JSON.parse(readFileSync(`${DIR}/state/${f}`, 'utf8')); } catch { return {}; } };
// The key of the project a repository is in, or the name itself.
export function projectKey(name){
  return Object.entries(stateFile('project-repos.json').projects || {})
    .find(([, r]) => (r.members || []).includes(name))?.[0] || name;
}
// prefs.GROUP_FIELDS: what the project's record lays over a repository's.
const GROUP_FIELDS = ['node', 'nodes', 'hosts', 'reads', 'sees', 'reaches', 'tc_off', 'packs_on', 'agents_off',
  'agent_default', 'agent_slots', 'gitpol', 'color', 'devbuild', 'makevms', 'vm_caps', 'test_change', 'gpu', 'report', 'sign',
  'keys', 'release'];
export function prefsOf(name){
  const all = stateFile('claude-prefs.json').projects || {}, key = projectKey(name);
  const proj = key !== name ? all[key] || {} : {};
  return { ...(all[name] || {}), ...Object.fromEntries(GROUP_FIELDS.filter(f => f in proj).map(f => [f, proj[f]])) };
}

// A project's controls are on its card's back: a check that presses
// one of them turns the card over with Edit first, the way a person would.
export async function unfold(page, project){
  await page.evaluate(() => { if (tabOf(panes[active])?.kind !== 'projects') openProjectsTab(); });
  const card = `.pgrid .pcard[data-row="${project}"]`;
  await page.waitForSelector(card, { timeout: 15000 });
  const pressed = Date.now();
  const turning = !await page.$eval(card, c => c.classList.contains('flipped'));
  if (turning) await page.click(`${card} .pcfront [data-pedit]`);
  await page.waitForSelector(`${card}.flipped .pcback:not([inert])`, { timeout: 5000 });
  // The turn over, so a press lands where it is drawn: neither face still
  // on the stylesheet's tween.
  await page.waitForFunction(sel => { const c = document.querySelector(sel);
    return !!c && ![...c.querySelectorAll(':scope > .pcface')].some(f => f.getAnimations().length); }, card, { timeout: 10000 }).catch(() => {});
  // ...and the grid's own redraw behind it: flipCard draws the cards again
  // 450 ms after a turn, on a timer nothing on the page shows, and a box
  // opened on the back before it would be drawn over. The one clock here:
  // what is left of that half second since the press.
  if (turning) await sleep(Math.max(0, 500 - (Date.now() - pressed)));
}

// The owner takes a project on: a suite that drops a project
// directory into the workspace, or makes one outside the create dialog,
// gives it to the owner's own list the way the Users tab does, since "*"
// lists every project and takes none on.
// A folder made by hand is no project: only
// create, clone and import record one. A suite that drops a project directory
// into the workspace records it the way an import would, in projects.json,
// which the server reads again when the file changes.
export function registerProject(...names) {
  const f = `${DIR}/state/projects.json`;
  // Not there yet: the server's first scan records every folder present,
  // this one with them, and a file written first would stop that.
  let d;
  try { d = JSON.parse(readFileSync(f, 'utf8')); } catch { return; }
  d.projects = d.projects || {};
  for (const n of names) {
    const r = d.projects[n];
    if (r) r.state = 'live';
    else d.projects[n] = { id: d.next++, name: n, state: 'live', at: Math.floor(Date.now() / 1000) };
  }
  writeFileSync(f, JSON.stringify(d));
}

export async function takeOn(...names) {
  registerProject(...names);
  const h = { Authorization: 'Basic ' + Buffer.from('test:test').toString('base64'), 'Content-Type': 'application/json' };
  const base = URL.replace(/\/$/, '');
  // Once the listing carries the project: the scan of the workspace is
  // cached briefly, and the verb keeps only names it lists.
  for (let i = 0; i < 40; i++) {
    const listed = ((await (await fetch(`${base}/api/status`, { headers: h })).json()).projects || []).map(p => p.name);
    if (names.every(n => listed.includes(n))) break;
    await new Promise(r => setTimeout(r, 250));
  }
  const me = (await (await fetch(`${base}/api/users`, { headers: h })).json()).users.find(u => u.name === 'test');
  const have = me?.projects || [];
  const want = [...have, ...names.filter(n => !have.includes(n))];
  const r = await fetch(`${base}/api/users`, { method: 'POST', headers: h,
    body: JSON.stringify({ action: 'edit', name: 'test', projects: want }) });
  return (await r.json()).projects || [];
}

// What a plain account does (there is
// no user role now, and an account holds nothing until given a role), as a
// role a suite gives the accounts it makes, the way an administrator would
// on the Roles tab: work on the projects the account is on, and read their
// settings, releases, credential and containers, with the shielded console.
// ---- asking the server from outside the page --------------------
// Who asks and how were written out in suite after suite: the owner's Basic
// header by hand in fifty-six files, an api of one of two shapes in
// thirty-three, asUser in four, a session's token minted by a python
// snippet in four. One of each, here.
//
// asUser(name, password): the headers an account asks with. OWNER is the
// fixture's own owner. asSession(token): a session's.
export const asUser = (u, pw) => ({ Authorization: 'Basic ' + Buffer.from(`${u}:${pw}`).toString('base64'),
                                    'Content-Type': 'application/json' });
// What a node's census says of the coding agents its toolchain store holds,
// for a suite's own node: each agent is its pack's folder at the store's
// top, said with the version there ({id: version}), which is the one place
// the controller reads which agents a node has. Spread into a census.
export const holdsAgents = (held, also = []) => ({
  stores: { toolchains: { path: '/var/lib/aerieos/toolchains', free_mb: 40000, total_mb: 90000 } },
  toolchain_versions: { ...held },
  store_dirs: { top: [...Object.keys(held), ...also], android: [] },
});
export const OWNER = asUser(CREDS.username, CREDS.password);
export const asSession = token => ({ Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' });
// call(path, body, headers): a GET when there is no body, else a POST of it
// as JSON, as the owner unless headers say who. Answers { status, body },
// the body {} where the server sent none and null where it was not JSON.
// api() is the same and answers the body alone, for a suite that reads only
// what was said.
export const call = async (path, body, headers = OWNER) => {
  const r = await fetch(URL.replace(/\/$/, '') + path, body === undefined ? { headers }
    : { method: 'POST', headers, body: JSON.stringify(body) });
  let j = {};
  if (r.status !== 204){ try { j = await r.json(); } catch (e) { j = null; } }
  return { status: r.status, body: j };
};
export const api = async (path, body, headers = OWNER) => (await call(path, body, headers)).body;
// ownNode(name, census): a node of a suite's own, enrolled and dialed in as
// its agent would be: { id, asNode (what its agent speaks with), beat(sample)
// (its heartbeat, which is also how it takes its next job) }. A session
// account and nothing else unless the census says more (holdsAgents).
export async function ownNode(name, census = {}){
  const box = await api('/api/v1/nodes', { action: 'enroll', name });
  const said = { cpu: 2, mem_mb: 4096, arch: 'x86_64', system: 'linux',
                 session: { up: true, term: true, user: 'bb', workspace: true, writable: true, boot: '1.1', up_s: 5000 }, ...census };
  const agent = await api('/api/v1/agent/enroll', { user: 'bb', version: 'harness', census: said },
                          { Authorization: 'Bearer ' + box.token, 'Content-Type': 'application/json' });
  const asNode = { Authorization: 'Bearer ' + agent.token, 'Content-Type': 'application/json' };
  const beat = (sample = {}) => api('/api/v1/agent/work', { sample: { cpu_pct: 1, mem_mb: 4096, mem_used_mb: 512, ...sample }, running: [], wait: 0 }, asNode);
  await beat({ sessions: [] });
  return { id: box.id, asNode, beat };
}
// jobEnd(id, { ms, step, headers, base }): a job waited for from outside the
// page, asked for by its id every `step` ms until it has succeeded, failed
// or been canceled. Answers its row, or null when `ms` ran out first.
// Stretched as every other wait is (patience): a gate that counts coverage
// runs the server and the agent counted too, and a job that ends in seconds
// alone passed its unstretched thirty there (agent.mjs's failed build).
// Asked as the owner of this run's server unless `headers` and
// `base` say who and where.
export async function jobEnd(id, { ms = 60000, step = 250, headers = OWNER, base = URL } = {}){
  const at = `${base.replace(/\/$/, '')}/api/v1/jobs?id=${id}`, end = Date.now() + patience(ms);
  while (Date.now() < end){
    const j = await (await fetch(at, { headers })).json().catch(() => null);
    if (j && ['succeeded', 'failed', 'canceled'].includes(j.state)) return j;
    await sleep(step);
  }
  return null;
}
// pageCall(page, path, body): the server asked from inside a page, as the
// page itself asks it: a GET when there is no body, else a POST of it as
// JSON. Answers { status, body }, and throws when the answer is not JSON.
export async function pageCall(page, path, body){
  return page.evaluate(async ([p, b, post]) => {
    const r = await fetch(p, post ? { method: 'POST',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b) } : {});
    return { status: r.status, body: await r.json() };
  }, [path, body, body !== undefined]);
}
// REPO: the checkout the suite runs from, with no trailing slash, for a
// suite that reads a file of the tree or runs one of its scripts.
export const REPO = fileURLToPath(new globalThis.URL('../../..', import.meta.url)).replace(/\/$/, '');
// The word in brackets the command's own lines start with, from the one table
// of the product's names (scripts/lib/names): a suite that writes or reads such
// a line says SAY, never the word.
const NAMES = readFileSync(new globalThis.URL('../../lib/names', import.meta.url), 'utf8');
const named = key => (new RegExp(`^PRODUCT_${key}="([^"]*)"`, 'm').exec(NAMES) || [, ''])[1];
export const SAY = '[' + named('SAY') + ']';
// The word in paths, packages and file names (the table's slug).
export const SLUG = named('SLUG');
// The command's name, which a metric's or a verb's name is made from.
export const COMMAND = named('COMMAND');
// The short name, which the page says where it says who packaged a tool.
export const SHORT = named('SHORT');
// The product's own web address, which its default addresses are made on.
export const DOMAIN = named('DOMAIN');
// The slugs before it, newest first, and the word formats made under the
// first name are labeled with (a catalog's signature words), which a rename
// never moves.
export const EARLIER_SLUGS = named('EARLIER_SLUGS').split(' ').filter(Boolean);
export const ORIGIN = named('ORIGIN');
// An environment for a program from a release before the variables' prefix
// moved (an older agent): every AERIE_ name set under each name it had
// before as well, as the table says them.
export const earlierToo = env => {
  const prefix = named('PREFIX'), was = named('EARLIER_PREFIXES').split(' ').filter(Boolean);
  const renamed = Object.fromEntries(named('RENAMED_VARIABLES').split(' ').filter(Boolean).map(p => p.split('=')).map(([o, n]) => [n, o]));
  const out = { ...env };
  for (const [k, v] of Object.entries(env)) {
    if (!k.startsWith(prefix + '_')) continue;
    const rest = k.slice(prefix.length + 1);
    if (renamed[rest]) out[renamed[rest]] ??= v;
    for (const p of was) out[`${p}_${rest}`] ??= v;
  }
  return out;
};
// The path of a file of that kind in a folder ("{slug}.db"), as product.found
// has it: today's name where it is there or where none is, an earlier one
// where only that is.
export const found = (dir, pattern) => {
  const names = [named('SLUG'), ...named('EARLIER_SLUGS').split(' ').filter(Boolean)].map(s => `${dir}/${pattern.replace('{slug}', s)}`);
  return names.find(p => existsSync(p)) || names[0];
};
// aerie(args, { env, cwd, input, timeout }): the checkout's own aerie run with
// those arguments, and what it printed. `env` is laid over this process's,
// `input` is what it reads, and a run that fails throws as execFileSync does,
// with the status, stdout and stderr on the error.
export function aerie(args, { env = {}, cwd, input, timeout } = {}){
  return execFileSync('bash', [`${REPO}/scripts/aerie`, ...args],
    { encoding: 'utf8', env: { ...process.env, ...env }, cwd, input, timeout });
}
// held(run): what a verb printed when its ask is held for a person, which it
// says with exit code 10 (scripts/lib/say.py EXIT_HELD). `run` runs the
// verb, as aerie() or execFileSync does; one that ends any other way throws,
// so a call here is also the check that held is told apart from done.
export function held(run){
  try { run(); }
  catch (e) { if (e.status === 10) return String(e.stdout || ''); throw e; }
  throw new Error('the verb ended 0 where its ask was to be held (exit code 10)');
}
// usersPy(expr): users.py asked for `expr` over the fixture's own state, and
// what it printed. mint(project, who, ttl): a session's token for a space,
// made as the server makes one, for the account `who` (by name) when said.
const TREE = REPO;
export const usersPy = expr => execFileSync('python3', ['-c', `
import importlib.util, json, os
spec = importlib.util.spec_from_file_location("users", "${TREE}/scripts/dashboard/users.py")
u = importlib.util.module_from_spec(spec); spec.loader.exec_module(u)
def wj(p, d):
    tmp = str(p) + ".tmp"; open(tmp, "w").write(json.dumps(d, indent=2)); os.replace(tmp, p)
u.configure(state="${DIR}/state", write_json=wj)
print(${expr})`], { encoding: 'utf8' }).trim();
export const mint = (project, who = '', ttl = null) => usersPy(
  `u.mint_session(${JSON.stringify(project)}${ttl === null ? '' : `, ttl=${Number(ttl)}`}, uid=(u.load()["users"][${JSON.stringify(who)}]["uid"] if ${JSON.stringify(who)} else ""))`);

export const MEMBER = { projects: 'write', settings: 'read', releases: 'read', gitauth: 'read',
                        files: 'write', containers: 'read', terminal: 'read' };
export async function member(...names) {
  const h = { Authorization: 'Basic ' + Buffer.from('test:test').toString('base64'), 'Content-Type': 'application/json' };
  const base = URL.replace(/\/$/, '');
  await fetch(`${base}/api/roles`, { method: 'POST', headers: h,
    body: JSON.stringify({ action: 'set', name: 'member', scope: 'projects', perms: MEMBER, note: 'a suite\'s plain account' }) });
  // A role on a project is given on the project. A suite's plain
  // account holds it on every project, and the projects it is on (set
  // before this or after) decide which it reaches, as its list did before.
  const d = await (await fetch(`${base}/api/roles`, { headers: h })).json();
  for (const name of names) {
    const users = (await (await fetch(`${base}/api/users`, { headers: h })).json()).users || [];
    const was = users.find(u => u.name === name)?.projects || [];
    const project_roles = Object.fromEntries((d.projects || []).map(p => [p, ['member']]));
    await fetch(`${base}/api/roles`, { method: 'POST', headers: h,
      body: JSON.stringify({ action: 'assign', name, project_roles }) });
    await fetch(`${base}/api/users`, { method: 'POST', headers: h,
      body: JSON.stringify({ action: 'edit', name, projects: was }) });
  }
}

// The Library narrowed as a person would: it opens on shelves of
// eight, so a suite after a card past them, or every card of a kind, asks
// for it: `q` its search, `kind` a chip (its every page brought in), `all`
// the cards for other systems too (left out, as the page leaves them). Resolves once the list is drawn whole.
export async function libraryShow(page, { q = '', kind = '', all = false } = {}){
  await page.evaluate(([q, kind, all]) => { libQ = q; libKind = kind; libTopic = ''; libTier = ''; libAll = all;
    if (lib) lib.moreAsked = false; libPagesFrom(); shellSync(); loadLibrary(); }, [q, kind, all]);
  await page.waitForFunction(([q, kind]) => libQ === q && libKind === kind && lib && !readBusy('library') && Array.isArray(lib.rows)
    && (!(q || kind) || !!document.querySelector('.doc .librarytab .libone')), [q, kind], { timeout: 20000 });
  for (let i = 0; i < 20 && await page.evaluate(() => (lib.rows || []).length < (lib.total || 0)); i++){
    await page.evaluate(() => libMore());
    await page.waitForFunction(() => !lib.moreAsked, null, { timeout: 20000 });
  }
  await page.waitForFunction(() => document.querySelectorAll('.doc .librarytab .libone .lcard').length >= (lib.rows || []).length, null, { timeout: 20000 }).catch(() => {});
}
// ...and back to the front page's shelves.
export async function libraryFront(page){ await libraryShow(page, { all: false }); }
// What is wrong with the Library's Rows as drawn, card by card: the
// verbs on the card's own lines (its name, who made it and its pills) at
// the card's right edge, the name never squeezed under a few words' width,
// anything else the card carries (the driver's version, a failed job's
// words) on a line of its own under those, the card's width, and on a
// phone a card two lines tall. An empty list is all well.
export async function libraryRowsWrong(page, sel = '.doc .librarytab .lgrid.lrows > .lcard'){
  return page.$$eval(sel, cs => cs.flatMap(c => {
    const r = e => e.getBoundingClientRect(), card = r(c);
    const icon = c.querySelector('.lcicon'), name = c.querySelector('.lchead .name'), meta = c.querySelector('.lchead .lcmeta');
    const acts = c.querySelector(':scope > .pcacts');
    if (!icon || !name || !acts) return [`${c.dataset.lrow}: no name or verbs`];
    // A card with no box, or none for its own lines, is said as that, with
    // what would say why, where it was measured as a row of zeros.
    const said = () => `hidden ${c.hidden}, visible ${c.checkVisibility?.()}, class ${c.className}, ${c.getAnimations({ subtree: true }).length} animations, its page ${
      c.closest('.doc')?.className || 'none'}, ${c.parentElement.querySelectorAll(':scope > .lcard').length} cards, the foot ${
      c.closest('.libone')?.querySelector('.pagemore')?.textContent.replace(/\s+/g, ' ').trim() || 'none'}`;
    if (!card.width && !card.height) return [`${c.dataset.lrow}: the card is not laid out (${said()})`];
    const own = [icon, name, meta].filter(e => e && r(e).height).map(r);
    if (!own.length) return [`${c.dataset.lrow}: its icon, name and pills have no box in a card ${Math.round(card.width)} by ${Math.round(card.height)} (${said()})`];
    const top = Math.min(...own.map(b => b.top)), bottom = Math.max(...own.map(b => b.bottom));
    const a = r(acts), n = r(name), wrong = [];
    const mid = a.top + a.height / 2;
    if (acts.childElementCount && (mid < top - 2 || mid > bottom + 2)) wrong.push(`${c.dataset.lrow}: the verbs are not on the card's own lines (${Math.round(mid)} vs ${Math.round(top)}..${Math.round(bottom)})`);
    if (acts.childElementCount && card.right - a.right > 40) wrong.push(`${c.dataset.lrow}: the verbs stop ${Math.round(card.right - a.right)}px short of the card's right edge`);
    if (n.width < 96) wrong.push(`${c.dataset.lrow}: the name is ${Math.round(n.width)}px wide`);
    let extra = 0;
    for (const x of c.querySelectorAll(':scope > :not(.lchead,.lcabout,.pcacts)')){
      const b = r(x);
      if (!b.height) continue;
      extra += b.height;
      if (b.top < bottom - 1) wrong.push(`${c.dataset.lrow}: its ${x.className || x.tagName} is on the card's own lines, not under them`);
      if (b.width < (card.width - 2 * 24) * 0.9) wrong.push(`${c.dataset.lrow}: its ${x.className || x.tagName} is ${Math.round(b.width)}px of the card's ${Math.round(card.width)}`);
    }
    // A long name wraps on a phone rather than being cut (the operator, 22
    // Nov): its own lines past the first are the name's, not the row's.
    const nameLines = Math.max(0, n.height - parseFloat(getComputedStyle(name).fontSize) * 1.5);
    if (innerWidth < 600 && card.height - extra - nameLines > 96) wrong.push(`${c.dataset.lrow}: ${Math.round(card.height)}px tall on a phone`);
    if (c.scrollWidth > c.clientWidth + 1) wrong.push(`${c.dataset.lrow}: runs past its card`);
    return wrong;
  }));
}

// A Kubernetes API server the suites stand up the way agent-stub stands in
// for a node: it answers /version, nodes and namespaces, and keeps
// what it is sent (POST makes, PUT replaces) by path, so a space's
// environment saved through the page makes its namespace, its deployer and
// their Role here. `token` is what it takes as a bearer token; `forbid` the
// paths a POST to is refused (403); `calls` what it was asked, in order.
// A deployer's token it mints (TokenRequest) reaches that namespace alone;
// a collection's GET lists what is kept under it, PATCH merges into what is
// kept (a /scale into its workload), and `logs` holds a pod's log by name.
export async function kubeApi({ token = 'good', namespaces = [] } = {}){
  const { createServer } = await import('node:http');
  const api = { token, forbid: new Set(), calls: [], objs: new Map(), deployers: new Map(), logs: new Map() };
  for (const ns of namespaces) api.objs.set(`/api/v1/namespaces/${ns.metadata.name}`, ns);
  const srv = createServer((req, res) => {
    let raw = '';
    req.on('data', c => { raw += c; });
    req.on('end', () => {
      const send = (code, body) => { res.writeHead(code, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(body)); };
      api.calls.push(`${req.method} ${req.url}`);
      // A deployer's token reaches its own namespace and
      // nothing else, as its Role does on a real cluster.
      const bearer = String(req.headers.authorization || '').replace(/^Bearer /, '');
      const nsOf = api.deployers.get(bearer);
      if (bearer !== api.token && !nsOf) return send(401, { message: 'Unauthorized' });
      if (nsOf && !req.url.includes(`/namespaces/${nsOf}/`)) return send(403, { message: `deployer may not reach ${req.url}` });
      const path = req.url.split('?')[0];
      if (req.method === 'POST' && /\/serviceaccounts\/aerie-deployer\/token$/.test(path)){
        const ns = path.split('/')[4], t = `deployer-${ns}-${api.deployers.size}`;
        api.deployers.set(t, ns);
        return send(201, { status: { token: t, expirationTimestamp: '2099-01-01T00:00:00Z' } });
      }
      if (req.method === 'GET' && /\/pods\/[^/]+\/log$/.test(path))
        { res.writeHead(200, { 'Content-Type': 'text/plain' }); return res.end(api.logs.get(path.split('/')[6]) || ''); }
      if (req.method === 'GET' && /\/namespaces\/[^/]+\/[a-z]+$/.test(path) && !/^\/api\/v1\/namespaces\/[^/]+$/.test(path))
        return send(200, { items: [...api.objs].filter(([p]) => p.startsWith(path + '/') && !p.slice(path.length + 1).includes('/')).map(([, o]) => o) });
      if (req.method === 'PATCH'){
        const scale = path.endsWith('/scale'), key = scale ? path.slice(0, -6) : path, o = api.objs.get(key);
        if (!o) return send(404, { message: 'not found' });
        const merge = (a, b) => { for (const [k, v] of Object.entries(b)) a[k] = v && typeof v === 'object' && !Array.isArray(v) ? merge(a[k] || {}, v) : v; return a; };
        merge(o, JSON.parse(raw || '{}'));
        return send(200, o);
      }
      if (req.method === 'GET'){
        if (req.url === '/version') return send(200, { gitVersion: 'v1.37.3+k3s1' });
        if (req.url === '/api/v1/nodes') return send(200, { items: [{ status: { conditions: [{ type: 'Ready', status: 'True' }], allocatable: { cpu: '4', memory: '8Gi' } } },
                                                                    { status: { conditions: [{ type: 'Ready', status: 'False' }], allocatable: { cpu: '4', memory: '8Gi' } } }] });
        // metrics-server's answer, as k3s carries it: what each node uses now.
        if (req.url === '/apis/metrics.k8s.io/v1beta1/nodes') return send(200, { items: [{ usage: { cpu: '500m', memory: '1Gi' } }, { usage: { cpu: '250m', memory: '512Mi' } }] });
        if (req.url === '/api/v1/namespaces')
          return send(200, { items: [{ metadata: { name: 'default' } }, ...[...api.objs].filter(([p]) => /^\/api\/v1\/namespaces\/[^/]+$/.test(p)).map(([, o]) => o)] });
        // A kind's workloads across every namespace, as the Kubernetes page
        // reads what runs on a cluster: each with its namespace from its path.
        const every = /^\/apis\/apps\/v1\/(deployments|statefulsets|daemonsets)$/.exec(req.url);
        if (every)
          return send(200, { items: [...api.objs].map(([p, o]) => [new RegExp(`^/apis/apps/v1/namespaces/([^/]+)/${every[1]}/[^/]+$`).exec(p), o])
            .filter(([m]) => m).map(([m, o]) => ({ ...o, metadata: { ...(o.metadata || {}), namespace: m[1] } })) });
        const o = api.objs.get(req.url);
        return o ? send(200, o) : send(404, { message: 'not found' });
      }
      const body = raw ? JSON.parse(raw) : {};
      if (req.method === 'POST'){
        if (api.forbid.has(req.url)) return send(403, { message: `${req.url.split('/').pop()} is forbidden` });
        const p = `${req.url}/${body.metadata?.name}`;
        if (api.objs.has(p)) return send(409, { message: 'already exists' });
        api.objs.set(p, body);
        return send(201, body);
      }
      if (req.method === 'PUT'){
        if (!api.objs.has(req.url)) return send(404, { message: 'not found' });
        api.objs.set(req.url, body);
        return send(200, body);
      }
      return send(405, { message: 'not here' });
    });
  });
  // A pod's exec: the channel protocol over a websocket, its token
  // held to its namespace as above; what comes in on stdin goes back on
  // stdout as "echo: ...", and each resize is kept on `resizes`.
  api.resizes = [];
  srv.on('upgrade', async (req, sock) => {
    const { createHash } = await import('node:crypto');
    const bearer = String(req.headers.authorization || '').replace(/^Bearer /, '');
    const nsOf = api.deployers.get(bearer);
    api.calls.push(`EXEC ${req.url}`);
    if (!nsOf || !req.url.includes(`/namespaces/${nsOf}/`) || !/\/exec\?/.test(req.url))
      return sock.end('HTTP/1.1 403 Forbidden\r\nContent-Type: application/json\r\n\r\n{"message":"pods/exec is forbidden"}');
    const accept = createHash('sha1').update(req.headers['sec-websocket-key'] + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest('base64');
    sock.write(`HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ${accept}\r\nSec-WebSocket-Protocol: v4.channel.k8s.io\r\n\r\n`);
    const send = buf => { const h = buf.length < 126 ? Buffer.from([0x82, buf.length]) : Buffer.concat([Buffer.from([0x82, 126]), Buffer.from([buf.length >> 8, buf.length & 255])]); sock.write(Buffer.concat([h, buf])); };
    send(Buffer.from([1, ...Buffer.from('$ ')]));
    let buf = Buffer.alloc(0);
    sock.on('data', d => {
      buf = Buffer.concat([buf, d]);
      while (buf.length >= 2){
        let n = buf[1] & 127, i = 2;
        if (n === 126){ if (buf.length < 4) return; n = buf.readUInt16BE(2); i = 4; }
        if (buf.length < i + 4 + n) return;
        const mask = buf.subarray(i, i + 4), body = Buffer.from(buf.subarray(i + 4, i + 4 + n)).map((b, j) => b ^ mask[j % 4]);
        const op = buf[0] & 15;
        buf = buf.subarray(i + 4 + n);
        if (op === 8){ sock.end(); return; }
        if (body[0] === 0) send(Buffer.concat([Buffer.from([1]), Buffer.from('echo: '), body.subarray(1)]));
        if (body[0] === 4) api.resizes.push(JSON.parse(body.subarray(1).toString()));
      }
    });
    sock.on('error', () => {});
  });
  await new Promise(r => srv.listen(0, '127.0.0.1', r));
  api.url = `http://127.0.0.1:${srv.address().port}`;
  api.close = () => srv.close();
  api.kubeconfig = (user = `    token: ${api.token}\n`) => `apiVersion: v1\nkind: Config\nclusters:\n- cluster:\n    server: ${api.url}\n  name: lab\ncontexts:\n- context:\n    cluster: lab\n    user: me\n  name: lab\ncurrent-context: lab\nusers:\n- name: me\n  user:\n${user}`;
  return api;
}
