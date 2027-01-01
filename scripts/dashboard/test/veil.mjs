// The cover that hides the white flash when a VM's screen appears in a pane.
//
// The flash is the frame's document existing with no background of its own,
// which a browser paints as a white canvas, over whatever the iframe element
// underneath is set to. Firefox on Android does it unconditionally.
//
// The cover used to come off on a fixed 350ms timer, a guess with a wide
// margin around it. It now closes the gap instead: the frame is same-origin
// (noVNC is served from this server), so its <html> is given the pane's own
// color and the cover comes off on the next frame. The clock is only for a
// frame that cannot be reached at all.
//
// Driven against synthetic frames rather than a real screen: the harness
// runs no VM, and what is under test is the release rule.
import { launch, newPage, ok, done, ready, quiet, URL } from './lib.mjs';

const browser = await launch();
const page = await newPage(browser, { viewport: { width: 1280, height: 800 } });
await page.goto(URL);
await ready(page);

// A slot shaped like a pane's. `src` mimics what a screen's frame is: a
// document with no background of its own.
const build = src => page.evaluate(src => {
  document.querySelectorAll('#veiltest').forEach(n => n.remove());
  const slot = document.createElement('div');
  slot.id = 'veiltest'; slot.className = 'slot';
  const f = document.createElement('iframe');
  const v = document.createElement('i'); v.className = 'veil';
  slot.append(f, v); document.body.appendChild(slot);
  const done = new Promise(r => { f.onload = () => r(true); });
  if (src) f.src = src; else f.srcdoc = '<html><body><div>x</div></body></html>';
  return done;
}, src);

const veilState = () => page.evaluate(() => {
  const v = document.querySelector('#veiltest .veil');
  return !v ? 'removed' : v.classList.contains('gone') ? 'fading' : 'covering';
});

// ---- the frame it can reach --------------------------------------------
await build();
ok(await page.$eval('#veiltest iframe',
     f => getComputedStyle(f.contentDocument.documentElement).backgroundColor
          === 'rgba(0, 0, 0, 0)'),
   'a terminal frame starts with no background of its own: this is the flash');

// Counted in the page's own frames, not on this side's clock: the cover goes
// in the frame after the color is on, whatever a frame takes on the machine.
// Timed from here it was two round trips and a poll as well, 300 to 500 ms
// in WebKit on a machine short of CPU time, which no bound in milliseconds
// tells from the old timer.
const lift = await page.evaluate(() => new Promise(res => {
  const f = document.querySelector('#veiltest iframe'), v = document.querySelector('#veiltest .veil');
  const t = performance.now(); let frames = 0;
  const look = () => {
    if (!v.isConnected || v.classList.contains('gone')) return res({ frames, ms: Math.round(performance.now() - t) });
    frames++; requestAnimationFrame(look);
  };
  unveil(f); requestAnimationFrame(look);
}));
ok(await page.$eval('#veiltest iframe',
     f => getComputedStyle(f.contentDocument.documentElement).backgroundColor
          === 'rgb(43, 43, 43)'),
   'unveil gives it the pane color, so there is no white left to paint');
ok(lift.frames <= 1, `...and the cover comes off in the next frame (${lift.frames} frame(s) on, ${lift.ms}ms; not the old 350ms floor)`);
await page.waitForFunction(() => !document.querySelector('#veiltest .veil'), { timeout: 3000 });
ok(await veilState() === 'removed', '...then takes itself out of the pane');

// ---- the frame it cannot ------------------------------------------------
// An opaque origin: contentDocument throws, nothing can be dressed, and the
// clock is all there is. This is the proxy-error and disagreeing-engine case.
await build('data:text/html,<p>opaque');
// Read in the page for the same reason: its own clock from the call to the
// cover going, and whether it still covered 150 ms in.
const held = await page.evaluate(() => new Promise(res => {
  const f = document.querySelector('#veiltest iframe'), v = document.querySelector('#veiltest .veil');
  const t = performance.now(); let early = null;
  new MutationObserver((_, o) => {
    if (!v.classList.contains('gone')) return;
    o.disconnect(); res({ early, ms: Math.round(performance.now() - t) });
  }).observe(v, { attributes: true, attributeFilter: ['class'] });
  unveil(f);
  setTimeout(() => { early = v.isConnected && !v.classList.contains('gone'); }, 150);
}));
ok(held.early === true, 'a frame that cannot be reached stays covered');
ok(held.ms > 300 && held.ms < 900, `...until the clock backstop (${held.ms}ms)`);

// ---- a pane torn down mid-cover ----------------------------------------
await build('data:text/html,<p>opaque');
await page.evaluate(() => {
  unveil(document.querySelector('#veiltest iframe'));
  document.querySelector('#veiltest').remove();
});
// Past the clock backstop, which is when a timer left behind would fire.
await quiet(600);
ok(page.errors.length === 0, 'a pane replaced while covered raises nothing');

// ---- a screen's tab, as the page itself opens one -------------------------
// The checks above call unveil themselves, so they could not see the page
// failing to: its frame said onload="unveil(this)", which the page's own
// Content-Security-Policy refuses, and nothing else lifted the veil. The
// harness runs no VM, so the frame's page is this server's answer for a
// screen that is not there; the frame still loads, which is all a veil waits for.
const refused = [];
page.on('console', m => { if (/Content Security Policy|Refused to execute inline/i.test(m.text())) refused.push(m.text()); });
// A console tab onto a VM the list does not have is dropped once the list
// lands (vmReapConsoles), which on an idle machine is before the
// checks below look: so the list read here has the VM the tab is onto.
await page.route(u => u.pathname === '/api/vms', async r => {
  const real = await r.fetch();
  const j = await real.json().catch(() => null);
  if (!j || !Array.isArray(j.vms)) return r.fulfill({ response: real });
  await r.fulfill({ response: real, json: { ...j, vms: [...j.vms, { project: 'alpha', name: 'nobody', state: 'running' }] } });
});
// ...and it is the list the page holds before the tab opens: a read asked
// before the route stood would land without the VM and take the tab with it.
await page.evaluate(async () => { await loadVms(); });
await page.evaluate(() => openTab({ kind: 'term', arg: 'screen:alpha:nobody', label: 'screen nobody' }));
// Found and read in one look: the pane draws its slot again as reads land,
// and a frame found by one call was gone by the next.
const bare = await page.waitForFunction(() => { const f = document.querySelector('.pane .slot.on iframe');
  return f ? { inline: f.hasAttribute('onload') } : null; }, null, { timeout: 10000 }).then(h => h.jsonValue());
ok(!bare.inline,
   'a screen\'s frame carries no inline handler, which the page\'s own policy would refuse');
const gone = await page.waitForFunction(() => {
  const s = document.querySelector('.pane .slot.on');
  const v = s && s.querySelector('.veil');
  return s && (!v || v.classList.contains('gone'));
}, { timeout: 5000 }).then(() => true, () => false);
ok(gone, 'the veil over a screen the page opened comes off by itself when its frame has loaded');
ok(refused.length === 0, `...and the policy refused nothing (${refused[0] || 'nothing'})`);
// Closing it closes a picture: the VM goes on, so nothing is asked, nothing
// is sent, and there is no session left of it to minimize.
const ended = [];
page.on('request', r => { if (r.method() === 'POST' && new globalThis.URL(r.url()).pathname === '/api/session') ended.push(r.postData()); });
const own = await page.evaluate(() => { const t = tabs.find(x => x.arg === 'screen:alpha:nobody'), d = document.querySelector(`.dtab[data-id="${t.id}"]`);
  return { min: !!d.querySelector('[data-min]'), title: d.querySelector('[data-close]').getAttribute('aria-description') || '', id: t.id }; });
ok(!own.min && /the VM goes on running/.test(own.title), `a VM's screen has a close that says the VM goes on, and no minimize (${JSON.stringify(own)})`);
await page.click(`.dtab[data-id="${own.id}"] [data-close]`);
const shut = await page.waitForFunction(() => !tabs.some(x => x.arg === 'screen:alpha:nobody'), null, { timeout: 5000 }).then(() => true, () => false);
ok(shut && !ended.length && !(await page.locator('.modal.askdlg').count()), `...and closes on the press, with nothing asked and no session ended (${shut}, ${ended.length})`);
// A console is a session that holds nothing; a shell in a container and in a
// pod hold what was started in them, and the question says that alone ends.
const said = await page.evaluate(async () => {
  const was = askYes, sent = endSession, out = {}, asked = [];
  askYes = async q => { asked.push(q); return false; };
  endSession = async name => { asked.push(`sent ${name}`); return {ok: true}; };
  for (const [k, go] of [['console', () => killSession('vm-bbvm-alpha-nobody')], ['ctr', () => killSession('ctr-web')],
                         ['pod', () => closeTerm({kind: 'term', arg: 'pod:alpha:dev:web-1'})], ['sh', () => killSession('shell-alpha')]]){
    asked.length = 0; await go(); out[k] = asked.join(' | ');
  }
  askYes = was; endSession = sent;
  return out;
});
ok(said.console === 'sent vm-bbvm-alpha-nobody', `a VM's console closes without a question (${said.console})`);
ok(/^End the shell in web\?/.test(said.ctr) && /The container goes on running/.test(said.ctr), `a container's shell says the container goes on (${said.ctr})`);
ok(/^End the shell in web-1\?/.test(said.pod) && /The pod goes on running/.test(said.pod), `...a pod's that the pod does (${said.pod})`);
ok(/Anything running in it is terminated/.test(said.sh), `...and a shell of its own that what runs in it ends (${said.sh})`);
ok(!(await page.evaluate(() => [...document.querySelectorAll('script')].length
     && /onload="unveil/.test(String(window.drawPanes)))), 'no template of the panes writes that handler');

// The harness carries no noVNC, so the screen's own page is a 404 here: that
// one line is the fixture's, and anything else is the page's.
const errs = page.errors.filter(e => !/404 \(Not Found\) \[\/novnc\/vnc_lite\.html/.test(e));
ok(errs.length === 0, 'zero console errors');
if (errs.length) console.log(errs);
await done(browser);
