// AerieOS's own terminal: a dock tab drawn by xterm.js in the page
// itself, joined to /termws. One classic script beside index.html
// (docs/nodes.md §13); terminal.html is the same terminal on a page of its
// own, for a tab popped out and for the Android app.
//
// The server decides everything a terminal is (whose, whether, where); this
// is the screen and the keyboard. The wire is binary frames: to the server
// a type byte (0 keys, 1 a resize as JSON cols/rows) and its body, from it
// the terminal's bytes. A close says why the terminal ended, shown in its
// tab with Reconnect. A socket that drops (a phone asleep, the network) is
// opened again when the page is back in view: tmux redraws the screen as it
// attaches, so nothing is lost.

"use strict";

// Each terminal on the page, by its slot's key: {t, el, term, fit, ws, ended}.
const TERMS = new Map();
let xtermLoading = null;

// Whether this tab is a terminal drawn here: not a VM's screen (noVNC's, in
// a frame) and not popped out into its own window.
function termOwn(t){
  if (t?.kind === "term" && termLog(t)) return true;
  return t?.kind === "term" && !t.popped && !/^screen:/.test(t.arg || "");
}

// A log tab's argument (log:job:ID, log:controller): read-only, followed.
function termLog(t){ return /^log:/.test(t?.arg || ""); }

// A log opened in the dock, followed as it is written.
function openLogTab(arg, label){
  openTab({kind: "term", arg, label});
}

// xterm.js and its fit addon, fetched once, when the first such tab opens:
// a page that never opens one never loads them.
function xtermReady(){
  if (window.Terminal && window.FitAddon) return Promise.resolve();
  if (xtermLoading) return xtermLoading;
  const css = document.createElement("link");
  css.rel = "stylesheet"; css.href = "/vendor/xterm.css";
  document.head.append(css);
  const script = src => new Promise((ok, no) => {
    const s = document.createElement("script");
    s.src = src; s.onload = ok; s.onerror = () => no(new Error(`${src} did not load`));
    document.head.append(s);
  });
  xtermLoading = script("/vendor/xterm.js").then(() => script("/vendor/addon-fit.js"))
    .catch(e => { xtermLoading = null; throw e; });
  return xtermLoading;
}

// The slot a tab of ours is drawn in: the terminal's box, the line that
// says why it ended, and the console bar a read-only tab carries.
function termSlot(t){
  return `<div class="slot ownterm"><div class="xhost" aria-label="${esc(tabLabel(t))}"></div>${termHotBar(t)}
    <div class="xend" hidden><span class="xwhy"></span><button type="button" class="xagain">Reconnect</button></div>${consoleBar(t)}</div>`;
}

// The hot bar: the keys a terminal is most often
// reached for, a press each, so they are there without a keyboard that has
// them. At a desk it floats over the terminal's bottom right corner,
// slightly translucent; on a phone it is the band at the terminal's foot,
// where Keys and Commands alone used to be (page-keys.js drawKeys draws it
// there from the same list). Which keys is by what the tab is: a coding
// agent's (Esc to interrupt, Tab to go round a page of choices, Shift+Tab for
// its mode, the arrows and Enter for its menus), a shell's (Tab to complete,
// ^C, ^D), and for every
// terminal the page up and down and Links, which lists the links on its
// screen to open or copy (a link a terminal prints could be neither on a
// phone), a press with the chain's picture that is always there and says
// so when the terminal shows none. A log takes no keys and has the page
// keys and Links alone, as an account with no shell
// has on a session it only reads. Static per tab: what is folded is the
// browser's and is put on after the draw (termHotWire), so the slot is
// never drawn again for it.
const TERM_HOT = {
  agent: [["escape", "Esc", "interrupt, or back out of a menu"], ["tab", "Tab", "Tab: the next choice, or complete"], ["backtab", "⇧Tab", "Shift+Tab: its next mode"], ["up", "↑", "up"], ["down", "↓", "down"],
          ["enter", "⏎", "Enter"], ["ctrl-c", "^C", "Ctrl+C"]],
  shell: [["escape", "Esc", "Escape"], ["tab", "Tab", "complete"], ["up", "↑", "the line before"], ["down", "↓", "the line after"],
          ["ctrl-c", "^C", "Ctrl+C: stop what is running"], ["ctrl-d", "^D", "Ctrl+D: end of input"]],
  every: [["pgup", "PgUp", "a page back"], ["pgdn", "PgDn", "a page on"]],
};
// A tab's keys, each [key, what it shows, what it says].
function termHotKeys(t){
  const types = !termLog(t) && mayShell();
  return [...(types ? TERM_HOT[agentOfArg(t.arg) ? "agent" : "shell"] : []), ...TERM_HOT.every];
}
// ...as buttons; `more` adds the keys a phone's line carries past them.
function termHotButtons(t, more = []){
  return [...termHotKeys(t), ...more].map(([k, l, says]) => `<button type="button" data-hk="${esc(k)}" title="${esc(says || l)}" aria-label="${esc(says || l)}">${esc(l)}</button>`).join("");
}
// Links: one press with the chain's picture, always there (the operator, 12
// Nov), which lists what the terminal shows or says it shows none.
const TERM_LINKS_SAYS = "the links this terminal shows, to open or copy";
function termHotBar(t){
  return `<div class="xhot" role="toolbar" aria-label="terminal keys">
    <span class="xhotkeys">${termHotButtons(t)}</span><button
      type="button" class="ic xhlinks" data-hlinks aria-expanded="false" aria-label="${TERM_LINKS_SAYS}" title="${TERM_LINKS_SAYS}">${LINK}</button><button
      type="button" class="xhottog" aria-expanded="true" aria-label="hide these keys" title="hide these keys">›</button>
    <div class="xlinks" hidden></div></div>`;
}

// The links a terminal shows, drawn into `box` as a list, each a link to
// open and a press to copy; `shut` puts the list away once one is opened.
function termLinksFill(rec, box, shut){
  const found = termLinks(rec);
  rec.links = {box, shut, was: JSON.stringify(found)};
  box.rec = rec;
  drawHTML(box, `<div class="xlhead">Links on this terminal</div>` + (found.length
    ? found.map((u, i) => `<div class="xlrow"><a href="${esc(u)}" target="_blank" rel="noopener noreferrer" title="${esc(u)}">${esc(u.length > 64 ? u.slice(0, 44) + "…" + u.slice(-16) : u)}</a><button
        type="button" data-hcopy="${i}">Copy</button></div>`).join("")
    : `<div class="xlnone">None on its screen or in the lines before it.</div>`));
  box.querySelectorAll("[data-hcopy]").forEach(b => b.onclick = () => copyText(found[+b.dataset.hcopy]));
  box.querySelectorAll("a").forEach(a => a.onclick = () => shut());
}

// The list open over a terminal follows it: read again as the terminal
// draws (scrolled back, a new line printed), a moment after, and drawn again
// only where what it lists changed. One list is open at a time where a
// phone's terminals share the band's.
const TERM_LINKS_MS = 200;
function termLinksLive(rec){
  if (!rec.links || rec.linksT) return;
  rec.linksT = setTimeout(() => {
    rec.linksT = null;
    const l = rec.links;
    if (!l || rec.gone) return;
    if (l.box.hidden || !l.box.isConnected || l.box.rec !== rec){ rec.links = null; return; }
    if (JSON.stringify(termLinks(rec)) !== l.was) termLinksFill(rec, l.box, l.shut);
  }, TERM_LINKS_MS);
}

// Whether the bar is folded to its handle: this browser's choice, kept on
// the device, and a desk's alone: on a phone the keys are the band at the
// terminal's foot, with nothing to fold.
const TERM_HOT_KEY = "bb-term-hot";
function termHotFolded(){
  let v = null;
  try{ v = localStorage.getItem(TERM_HOT_KEY); }catch(e){ /* no storage: the default */ }
  return v === "0";
}

function termHotWire(rec){
  const bar = rec.el.querySelector(".xhot");
  if (!bar) return;
  const tog = bar.querySelector(".xhottog"), links = bar.querySelector(".xlinks"), lb = bar.querySelector("[data-hlinks]");
  const fold = folded => {
    bar.classList.toggle("folded", folded);
    tog.textContent = folded ? "‹" : "›";
    tog.setAttribute("aria-expanded", String(!folded));
    const says = folded ? "show the terminal's keys" : "hide these keys";
    tog.setAttribute("aria-label", says);
    if (folded) shut();
  };
  const shut = () => { links.hidden = true; lb.setAttribute("aria-expanded", "false"); };
  fold(termHotFolded());
  // A press on the bar leaves the keyboard where it is: the terminal keeps
  // the focus it had, and a phone's keyboard does not fold away under a key.
  bar.onpointerdown = e => { if (e.target.closest("button")) e.preventDefault(); };
  tog.onclick = () => {
    const folded = !bar.classList.contains("folded");
    try{ localStorage.setItem(TERM_HOT_KEY, folded ? "0" : "1"); }catch(e){ /* this browser only, this time */ }
    // Every terminal on the page wears the same choice.
    for (const r of TERMS.values()) if (r !== rec) termHotWire(r);
    fold(folded);
  };
  bar.querySelectorAll("[data-hk]").forEach(b => b.onclick = () => { shut(); termKey(rec.t, b.dataset.hk); });
  lb.onclick = () => {
    if (!links.hidden) return shut();
    termLinksFill(rec, links, shut);
    links.hidden = false;
    lb.setAttribute("aria-expanded", "true");
  };
  bar.onkeydown = e => { if (e.key === "Escape" && !links.hidden){ e.stopPropagation(); shut(); } };
}

// The links a terminal shows, newest first: on its screen and in the lines
// before it. A link that runs to a row's last column goes on in the next
// row, whether the terminal wrapped it or the program broke it there itself
// (a sign-in link drawn at the pane's width), so it is read whole; a row is
// more of it while it starts with a link's own characters and fills the row.
// One a program broke short of the row's end is read whole too, where the
// rest stands alone on the next row under the link's own start.
const TERM_URL_CHARS = "[A-Za-z0-9%._~:/?#\\[\\]@!$&'()*+,;=-]";
function termLinks(rec, back = 400){
  const term = rec.term, buf = term?.buffer?.active;
  if (!buf) return [];
  const cols = term.cols, end = buf.length, from = Math.max(0, end - back), rows = [];
  for (let i = from; i < end; i++) rows.push(buf.getLine(i)?.translateToString(false) || "");
  const more = new RegExp("^" + TERM_URL_CHARS + "+"), seen = new Set(), out = [];
  for (let i = 0; i < rows.length; i++){
    const re = new RegExp("https?://" + TERM_URL_CHARS + "+", "g");
    let m;
    while ((m = re.exec(rows[i]))){
      let url = m[0], j = i, full = m.index + m[0].length >= cols;
      while (full && j + 1 < rows.length){
        const part = (more.exec(rows[j + 1]) || [""])[0];
        if (!part) break;
        url += part; j++;
        full = part.length >= cols;
      }
      // ...and one a program broke itself where a link may break (after a
      // slash or a dash), with the rest on the next row under where the link
      // began: an address in an indented block, its id on a row of its own.
      // Only a row that holds nothing else, starts in that same column and
      // is no plain word (it has a digit or a link's own marks), so the
      // sentence after a link is never read into it.
      if (j === i){
        let tail = rows[i].slice(m.index + m[0].length), at = m.index;
        while (!tail.trim() && /[/\-_=&?%.]$/.test(url) && j + 1 < rows.length){
          const next = rows[j + 1], lead = next.length - next.trimStart().length, part = next.trim();
          if (lead !== at || !part || !new RegExp("^" + TERM_URL_CHARS + "+$").test(part)
              || /^https?:/.test(part) || !/[0-9/\-_=&?%]/.test(part)) break;
          url += part; j++;
          tail = "";
        }
      }
      // What ends a sentence is not the link's: its last full stop or bracket.
      url = url.replace(/[.,;:!?)\]'"]+$/, "");
      if (url.length > 10 && !seen.has(url)){ seen.add(url); out.push(url); }
    }
  }
  return out.slice(-12).reverse();
}

// The URL the socket opens: the tab's words, boot stamp and all, and the
// size it starts at.
function termUrl(t, cols, rows){
  const q = new URLSearchParams();
  q.append("arg", termArg(t.arg));
  q.set("cols", cols); q.set("rows", rows);
  return `${location.protocol === "https:" ? "wss:" : "ws:"}//${location.host}/termws?${q}`;
}

// A terminal's colors by name, the choices prefs.py's
// TERM_SCHEMES names: Default the plain dark ground, Dashboard the page's
// own scheme, and the tints a person gives a project to know it by. Literal
// here as a terminal's palette is: these are what the program's own
// colors are drawn on, not the page's surfaces.
const TERM_SCHEMES = {
  default: {background: "#2b2b2b"},
  amber: {background: "#2a2110", foreground: "#f3e6c8", cursor: "#f0b44c"},
  blue: {background: "#121c2c", foreground: "#dbe6f5", cursor: "#6ea8fe"},
  green: {background: "#122417", foreground: "#d8f0dc", cursor: "#5fd27a"},
  light: {background: "#fafafa", foreground: "#24292f", cursor: "#24292f", selectionBackground: "#c8d7f0",
          black: "#24292f", white: "#6e7781", brightWhite: "#8c959f"},
  red: {background: "#2c1416", foreground: "#f5dcdc", cursor: "#ff6b6b"},
};

// What every scheme is laid over: xterm's own ground and the Tango ANSI
// colors it ships, so a scheme names only what it changes and every color
// has a value to show and to change.
const TERM_BASE = {background: "#2b2b2b", foreground: "#e6e6e6", cursor: "#e6e6e6", selectionBackground: "#5a5a5a",
  black: "#2e3436", red: "#cc0000", green: "#4e9a06", yellow: "#c4a000", blue: "#3465a4", magenta: "#75507b",
  cyan: "#06989a", white: "#d3d7cf", brightBlack: "#555753", brightRed: "#ef2929", brightGreen: "#8ae234",
  brightYellow: "#fce94f", brightBlue: "#729fcf", brightMagenta: "#ad7fa8", brightCyan: "#34e2e2", brightWhite: "#eeeeec"};
// Each color as a person reads it, in the order the Profile lays them out:
// the four of the terminal itself, then the eight ANSI colors and their
// bright halves (users.py TERM_COLORS).
const TERM_COLOR_NAMES = [["background", "Ground"], ["foreground", "Text"], ["cursor", "Cursor"], ["selectionBackground", "Selection"],
  ["black", "Black"], ["red", "Red"], ["green", "Green"], ["yellow", "Yellow"], ["blue", "Blue"], ["magenta", "Magenta"], ["cyan", "Cyan"], ["white", "White"],
  ["brightBlack", "Bright black"], ["brightRed", "Bright red"], ["brightGreen", "Bright green"], ["brightYellow", "Bright yellow"],
  ["brightBlue", "Bright blue"], ["brightMagenta", "Bright magenta"], ["brightCyan", "Bright cyan"], ["brightWhite", "Bright white"]];

// A scheme's whole palette: the base, the preset over it, and this
// person's own changes to that preset over both. The dashboard's is read off
// the page as it is now (schemeMoved draws again when that changes), and on
// its light half has the colors Light has for a light ground.
function termPalette(scheme, mine){
  const root = document.documentElement, css = getComputedStyle(root);
  const preset = scheme === "dashboard"
    ? {...(root.dataset.mode === "light" ? TERM_SCHEMES.light : {}), background: css.getPropertyValue("--bg").trim(), foreground: css.getPropertyValue("--ink").trim(),
       cursor: css.getPropertyValue("--accent").trim()}
    : TERM_SCHEMES[scheme] || TERM_SCHEMES.default;
  return {...TERM_BASE, ...preset, ...(mine || {})};
}

// A terminal drawn small in a palette, for a person to see before one opens:
// a prompt, a listing in the ANSI colors, every
// color as a block, a selection and the cursor in its shape.
function termPreview(theme, look = {}){
  const c = k => esc(theme[k] || "");
  const sp = (k, t) => `<span data-style="color:${c(k)}">${esc(t)}</span>`;
  const blocks = keys => keys.map(k => `<span class="tpblock" data-style="background:${c(k)}" title="${esc(k)}"></span>`).join("");
  const cur = look.cursor || "block";
  const cursor = cur === "bar" ? `<span class="tpcur bar" data-style="border-color:${c("cursor")}"></span>`
    : cur === "underline" ? `<span class="tpcur under" data-style="border-color:${c("cursor")}">&nbsp;</span>`
    : `<span class="tpcur" data-style="background:${c("cursor")}">&nbsp;</span>`;
  return `<div class="termprev" role="img" aria-label="how a terminal looks in these colors"
      data-style="background:${c("background")};color:${c("foreground")};font-size:${Number(look.size) || 13}px">
    <div>${sp("green", "you@node")}:${sp("blue", "~/alpha")}$ ls</div>
    <div>${sp("blue", "src")}  ${sp("green", "build.sh")}  ${sp("cyan", "docs")}  ${sp("red", "core")}  ${sp("yellow", "notes.md")}  ${sp("magenta", "logo.png")}</div>
    <div>${blocks(["black", "red", "green", "yellow", "blue", "magenta", "cyan", "white"])}</div>
    <div>${blocks(["brightBlack", "brightRed", "brightGreen", "brightYellow", "brightBlue", "brightMagenta", "brightCyan", "brightWhite"])}</div>
    <div><span data-style="background:${c("selectionBackground")}">a selection</span> and the cursor ${cursor}</div>
  </div>`;
}


// This person's look for this tab: their Profile's, for every space alike
// (a space's own colors went, its card's color telling spaces apart).
function termLook(t){
  const look = state?.term_look || {};
  const scheme = look.scheme || "default";
  const theme = termPalette(scheme, (look.colors || {})[scheme]);
  return {fontSize: look.size || 13, cursorStyle: look.cursor || "block", cursorBlink: look.blink !== false, theme};
}

// The look applied to a terminal when it changed: a Profile saved, a
// project's colors picked, the page's scheme switched.
function termRestyle(rec){
  if (!rec?.term) return;
  const look = termLook(rec.t), was = JSON.stringify(look);
  if (rec.look === was) return;
  rec.look = was;
  Object.assign(rec.term.options, look);
  rec.el.style.background = look.theme.background || "";
  termFit(rec);
}

// The page's scheme or its half switched (page-gear.js): what a script draws
// in the page's colors, drawn again in the new ones there and then. Every
// open terminal, and Profile, whose Your terminal shows them.
function schemeMoved(){
  for (const rec of TERMS.values()) termRestyle(rec);
  readMoved("profile");
  if (shown("profile")) drawPanes();
}

// A slot just drawn (or drawn again): its terminal made once, and kept
// while the slot is kept, as the frames were.
function termMount(el, t, key){
  let rec = TERMS.get(key);
  if (rec && rec.el === el){ rec.t = t; termRestyle(rec); return termFit(rec); }
  if (rec) termDrop(key);
  rec = {t, el, key, term: null, fit: null, ws: null, ended: ""};
  TERMS.set(key, rec);
  el.querySelector(".xagain").onclick = () => termConnect(rec);
  termHotWire(rec);
  xtermReady().then(() => {
    if (TERMS.get(key) !== rec) return;
    const term = new window.Terminal({
      scrollback: 5000, fontFamily: getComputedStyle(document.body).getPropertyValue("--mono") || "monospace",
      allowProposedApi: false, ...termLook(t)});
    const fit = new window.FitAddon.FitAddon();
    term.loadAddon(fit);
    term.open(el.querySelector(".xhost"));
    rec.term = term; rec.fit = fit; rec.look = "";
    termRestyle(rec);
    // A log takes no keys: there is no program behind it to read them.
    const log = termLog(t), enc = new TextEncoder();
    if (log) term.options.disableStdin = true;
    rec.hands = termHands(term, el.querySelector(".xhost"), {
      copy: async text => notify(await termClipSaid(text)),
      type: d => { if (!log) termType(rec, enc.encode(d)); },
      report: (d, scrolls) => { if (log) return; termSend(rec, 0, enc.encode(d)); if (scrolls) termScrolled.add(rec.t.id); },
      busy: () => !!rec.sel || performance.now() < (rec.quietUntil || 0)});
    // A mouse's reports in the older encoding: never typing.
    if (!log) term.onBinary(d => termSend(rec, 0, Uint8Array.from(d, c => c.charCodeAt(0))));
    if (!log) termWheel(rec);
    term.onRender(() => termLinksLive(rec));
    term.onResize(({cols, rows}) => termSend(rec, 1, new TextEncoder().encode(JSON.stringify({cols, rows}))));
    // Its box changes size with the pane, the dock and the keyboard.
    rec.ro = new ResizeObserver(() => termFitSoon(rec));
    rec.ro.observe(el.querySelector(".xhost"));
    termFit(rec);
    termTouch(rec);
    termConnect(rec);
  }, e => termEnded(rec, String(e.message || e)));
}

// A finger on the terminal: a drag up and down scrolls it
// and a press held selects the word under it, with handles and Copy; a tap
// is left to xterm.js, which focuses it for the keyboard.
function termTouch(rec){
  const host = rec.el.querySelector(".xhost");
  let g = null;
  // A touch's moves and lift go to the element it began on, and xterm.js
  // redraws its rows under the finger (a selection drawn, a line printed):
  // off the page, that element passes nothing up, to the host or to the
  // window. So a gesture, once begun here, is followed on that element
  // itself as well as on the window. Followed on the window alone, the lift
  // of a held press was never heard, and the next tap anywhere (Copy, Done,
  // a key of the bar) was taken for it and swallowed; and a drag begun on a
  // word stopped as soon as the terminal had scrolled a line.
  const follow = on => { for (const at of [window, g.at]){
    at[on]("touchmove", move, {capture: true, passive: false});
    at[on]("touchend", end, {capture: true, passive: false});
    at[on]("touchcancel", end, {capture: true, passive: false});
  } window[on]("touchstart", drop, {capture: true, passive: true}); };
  // The gesture let go: a lift not heard at all is over at the next touch.
  const drop = () => { if (!g) return; clearTimeout(g.hold); follow("removeEventListener"); g = null; };
  const move = e => {
    if (!g) return;
    const p = e.touches[0];
    if (g.held){ e.preventDefault(); e.stopPropagation(); return; }
    if (!g.moved && Math.hypot(p.clientX - g.x, p.clientY - g.y) < 8) return;
    g.moved = true;
    clearTimeout(g.hold);
    e.preventDefault(); e.stopPropagation();
    // A finger going up brings the newer lines, as a page under it would.
    g.acc += g.last - p.clientY; g.last = p.clientY;
    const h = termCell(rec).h, n = Math.trunc(g.acc / h);
    if (n){ g.acc -= n * h; termScroll(rec, n, p); }
  };
  const end = e => {
    if (!g) return;
    // Neither a drag nor a hold ends as a tap on what was under it, and the
    // mouse events the browser makes of a held press as it lifts would
    // start xterm.js's own selection over ours: held off for a moment.
    if (g.moved || g.held){ e.preventDefault(); e.stopPropagation(); }
    if (g.held) rec.quietUntil = performance.now() + 700;
    drop();
  };
  // The browser asks as a touch begins whether anything may refuse its pan:
  // here something may, and the listeners a gesture adds come after that.
  host.addEventListener("touchmove", () => {}, {passive: false});
  host.addEventListener("touchstart", e => {
    if (e.touches.length !== 1 || e.target.closest(".xsel")) return;
    const p = e.touches[0];
    if (rec.sel) termSelectEnd(rec);
    g = {at: e.target, x: p.clientX, y: p.clientY, last: p.clientY, acc: 0, moved: false, held: false};
    g.hold = setTimeout(() => { if (!g || g.moved) return; g.held = true; termSelectAt(rec, g.x, g.y); }, 500);
    follow("addEventListener");
  }, {capture: true, passive: true});
  // ...and, where the browser says so, any mouse event made of a touch while
  // our selection is up: the lift can come late, or not reach us at all.
  host.addEventListener("mousedown", e => {
    if (performance.now() < (rec.quietUntil || 0) || (rec.sel && e.sourceCapabilities?.firesTouchEvents)){
      e.preventDefault(); e.stopPropagation();
    }
  }, {capture: true});
  // The phone's own menu on a held press is ours to replace.
  host.addEventListener("contextmenu", e => { if (matchMedia("(pointer: coarse)").matches) e.preventDefault(); });
}

// One cell's size and the screen's box, from what xterm.js drew.
function termCell(rec){
  const scr = rec.el.querySelector(".xterm-screen"), b = scr.getBoundingClientRect();
  return {w: b.width / rec.term.cols, h: b.height / rec.term.rows, b};
}

// Lines scrolled (more than nought: toward the newest). Where the pane takes
// the mouse (a coding agent's, tmux's mouse on) a drag is the wheel it would
// be at a desk; otherwise (a shell) tmux's history moves by the line, as
// PgUp moves it by the page.
function termScroll(rec, n, at){
  if (rec.term.modes.mouseTrackingMode !== "none"){
    const scr = rec.el.querySelector(".xterm-screen");
    for (let i = 0; i < Math.abs(n); i++)
      scr.dispatchEvent(new WheelEvent("wheel", {deltaY: Math.sign(n), deltaMode: 1, clientX: at.clientX,
        clientY: at.clientY, bubbles: true, cancelable: true}));
    return;
  }
  // A key a line (TERM_LINE_UP and TERM_LINE_DOWN, tmux's own keys from
  // lib/tmux-keys.conf), down the socket: copy mode entered going up and
  // ended by itself at the bottom.
  if (!n) return;
  termSend(rec, 0, new TextEncoder().encode((n < 0 ? TERM_LINE_UP : TERM_LINE_DOWN).repeat(Math.min(Math.abs(n), 200))));
  if (n < 0) termScrolled.add(rec.t.id);
}

// A wheel over a shell scrolls its history, as a finger does: tmux keeps
// that history and takes no mouse in a shell (the drag is the browser's), so
// the wheel walked the shell's earlier commands instead. A program that
// takes the mouse has the wheel itself.
function termWheel(rec){
  let acc = 0;
  rec.term.attachCustomWheelEventHandler(e => {
    if (rec.term.modes.mouseTrackingMode !== "none" || e.ctrlKey || e.shiftKey) return true;
    e.preventDefault();
    acc += e.deltaMode === 1 ? e.deltaY : e.deltaMode === 2 ? e.deltaY * rec.term.rows : e.deltaY / termCell(rec).h;
    const n = Math.trunc(acc);
    if (n){ acc -= n; termScroll(rec, n, e); }
    return false;
  });
}

// The cell under a point, as a place in the buffer counted in cells.
function termPos(rec, x, y){
  const c = termCell(rec), buf = rec.term.buffer.active;
  const col = Math.max(0, Math.min(rec.term.cols - 1, Math.floor((x - c.b.left) / c.w)));
  const row = Math.max(0, Math.min(rec.term.rows - 1, Math.floor((y - c.b.top) / c.h)));
  return (buf.viewportY + row) * rec.term.cols + col;
}

// A held press: the word under it selected, its ends' handles drawn, with
// Copy, and Paste where the terminal takes typing.
function termSelectAt(rec, x, y){
  const cols = rec.term.cols, at = termPos(rec, x, y), row = Math.floor(at / cols);
  const text = rec.term.buffer.active.getLine(row)?.translateToString(false) || "";
  let a = at % cols, b = a;
  if (/\S/.test(text[a] || "")){
    while (a > 0 && /\S/.test(text[a - 1])) a--;
    while (b < cols - 1 && /\S/.test(text[b + 1] || "")) b++;
  }
  rec.sel = {a: row * cols + a, b: row * cols + b};
  if (navigator.vibrate) navigator.vibrate(10);
  termSelectDraw(rec);
}

function termSelectDraw(rec){
  const s = rec.sel, cols = rec.term.cols;
  const lo = Math.min(s.a, s.b), hi = Math.max(s.a, s.b);
  rec.term.select(lo % cols, Math.floor(lo / cols), hi - lo + 1);
  const host = rec.el.querySelector(".xhost");
  let layer = host.querySelector(".xsel");
  if (!layer){
    layer = document.createElement("div");
    layer.className = "xsel";
    drawHTML(layer, `<span class="xgrip" data-end="a"></span><span class="xgrip" data-end="b"></span>
      <span class="xselbar"><button type="button" class="xcopy">Copy</button>${
        !termLog(rec.t) && mayShell() ? `<button type="button" class="xpaste">Paste</button>` : ""}<button type="button" class="xdone">Done</button></span>`);
    host.append(layer);
    layer.querySelector(".xcopy").onclick = () => termCopy(rec);
    const paste = layer.querySelector(".xpaste");
    if (paste) paste.onclick = () => termPaste(rec);
    layer.querySelector(".xdone").onclick = () => termSelectEnd(rec);
    for (const grip of layer.querySelectorAll(".xgrip")){
      grip.addEventListener("touchmove", e => {
        e.preventDefault(); e.stopPropagation();
        const p = e.touches[0];
        rec.sel[grip.dataset.end] = termPos(rec, p.clientX, p.clientY - termCell(rec).h);
        termSelectDraw(rec);
      }, {passive: false});
    }
  }
  // Each grip under its end's cell: a at the start's left, b at the end's right.
  const c = termCell(rec), hb = host.getBoundingClientRect(), top = rec.term.buffer.active.viewportY;
  const place = (pos, right) => {
    const row = Math.floor(pos / cols) - top, col = pos % cols + (right ? 1 : 0);
    return {x: c.b.left - hb.left + col * c.w, y: c.b.top - hb.top + (row + 1) * c.h};
  };
  const pa = place(s.a <= s.b ? s.a : s.b, false), pb = place(s.a <= s.b ? s.b : s.a, true);
  const [ga, gb] = layer.querySelectorAll(".xgrip");
  const [first, last] = s.a <= s.b ? [ga, gb] : [gb, ga];
  first.style.left = `${pa.x}px`; first.style.top = `${pa.y}px`;
  last.style.left = `${pb.x}px`; last.style.top = `${pb.y}px`;
  // Copy above the selection, or under it where the top has no room.
  const bar = layer.querySelector(".xselbar"), above = pa.y - c.h - bar.offsetHeight - 4;
  bar.style.top = `${above >= 0 ? above : pb.y + 18}px`;
  bar.style.left = `${Math.max(0, Math.min(hb.width - bar.offsetWidth, pa.x))}px`;
}

// The selected text, read off the buffer between the record's ends: a
// wrapped line runs on, any other ends with a newline.
function termSelText(rec){
  const cols = rec.term.cols, buf = rec.term.buffer.active;
  const lo = Math.min(rec.sel.a, rec.sel.b), hi = Math.max(rec.sel.a, rec.sel.b);
  let out = "";
  for (let row = Math.floor(lo / cols); row <= Math.floor(hi / cols); row++){
    const line = buf.getLine(row);
    if (!line) continue;
    const from = row === Math.floor(lo / cols) ? lo % cols : 0;
    const to = row === Math.floor(hi / cols) ? hi % cols + 1 : cols;
    if (out && !line.isWrapped) out += "\n";
    out += line.translateToString(row !== Math.floor(hi / cols), from, to);
  }
  return out.replace(/[ \t]+$/gm, "");
}

async function termCopy(rec){
  if (!rec.sel) return;
  const text = termSelText(rec);
  await copyText(text);
  termSelectEnd(rec);
}

// Paste: what is on the clipboard goes to the program as a paste (bracketed
// where it asked for that). A browser gives a page its clipboard only over
// TLS and where the person allows it; anywhere else a field is put up for
// the phone's own Paste, and what is pasted into it goes on at once.
async function termPaste(rec){
  let text = null;
  try{ text = await navigator.clipboard.readText(); }catch(e){ /* not given: the field */ }
  termSelectEnd(rec);
  if (text === null)
    text = (await ask({title: "Paste into the terminal", choices: [{label: "Paste", value: true}],
                       field: {label: "Hold here and choose Paste", area: true, now: true}}))?.text || "";
  else if (!text) notify("The clipboard is empty");
  if (!text || rec.gone) return;
  rec.term.paste(text);
  rec.term.focus();
}

function termSelectEnd(rec){
  rec.sel = null;
  rec.term?.clearSelection();
  rec.el.querySelector(".xsel")?.remove();
}

// What is typed, from the keyboard or the keys bar, for the program: a
// pane this page scrolled back into tmux's copy mode leaves it first, where
// an arrow moved tmux's cursor over the history and a letter did nothing,
// and the program heard neither. The leaving is tmux's own key for
// it (TERM_LEAVE, page-termclip.js), sent down the same socket ahead of what
// is typed, so it lands first. A wheel and a drag put a pane there as the
// page's own keys do, so both are marked (termHands' report). Marked by the
// tab's id, since the layout's tab and the terminal's may be two objects for
// one tab.
const termScrolled = new Set();
const TERM_LINE_UP = "\x1b[9002~", TERM_LINE_DOWN = "\x1b[9003~";
function termType(rec, bytes){
  if (termScrolled.delete(rec.t.id)){
    termSend(rec, 0, new TextEncoder().encode(TERM_LEAVE));
  }
  termSend(rec, 0, bytes);
}

function termSend(rec, kind, body){
  if (rec.ws?.readyState !== WebSocket.OPEN) return;
  const b = new Uint8Array(body.length + 1);
  b[0] = kind; b.set(body, 1);
  rec.ws.send(b);
}

function termFit(rec){
  if (!rec?.fit || rec.gone || !rec.el.isConnected || !rec.el.offsetParent) return;
  try{ rec.fit.fit(); }catch(e){ /* a box with no size yet */ }
}
// Its box changed size. While a phone's keyboard is on its way up or down
// the box changes on every frame, and each fit is a resize sent to the
// program in the terminal, which draws its screen again: those wait for
// the keyboard to settle (kbSettled fits every terminal on show then).
function termFitSoon(rec){
  if (typeof kbMoving === "function" && kbMoving()) return;
  termFit(rec);
}
function termFitAll(){
  for (const rec of TERMS.values()) termFit(rec);
}

// Open (or open again) the tab's socket. A reconnect re-attaches the tmux
// session, which redraws its screen.
function termConnect(rec){
  if (!rec.term) return;
  // A terminal on a node carries what opens the person's sealed sign-ins
  // there, which a store under a key of their own gives only while it is
  // unlocked: asked for first, once, and the terminal then
  // opens with it; declined, it opens as a terminal with no sign-in.
  if (state?.store?.own && state.store.locked && !rec.unlockAsked){
    rec.unlockAsked = true;
    // ...unless its tab was closed while the question was up: the answer
    // then opens nothing, since a socket would start the session it names
    // for a terminal that is not there.
    keyStoreUnlock("Unlock your key store so this terminal opens your sign-ins?")
      .then(() => { if (!rec.gone && TERMS.get(rec.key) === rec) termConnect(rec); });
    return;
  }
  wsShut(rec.ws);
  rec.ended = "";
  rec.el.querySelector(".xend").hidden = true;
  rec.term.reset();
  const ws = new WebSocket(termUrl(rec.t, rec.term.cols, rec.term.rows));
  ws.binaryType = "arraybuffer";
  rec.ws = ws;
  ws.onmessage = e => { if (rec.ws === ws && !rec.gone) termOut(rec, new Uint8Array(e.data)); };
  ws.onclose = e => {
    if (rec.ws !== ws) return;
    termEnded(rec, e.reason || (e.code === 1006 ? "the connection dropped" : "the terminal ended"));
  };
}

// A terminal's socket shut: one still connecting is shut as it opens, since
// Firefox and WebKit log one closed before then as an error in the console.
function wsShut(ws){
  if (!ws) return;
  if (ws.readyState === WebSocket.CONNECTING){ ws.onopen = () => ws.close(); return; }
  try{ ws.close(); }catch(e){ /* already gone */ }
}

// Why it ended, under the screen, with Reconnect. A drop rather than an
// end is opened again by termRevive when the page is back in view.
function termEnded(rec, why){
  rec.ended = why;
  const end = rec.el.querySelector(".xend");
  end.querySelector(".xwhy").textContent = why;
  end.hidden = false;
}

function termDrop(key){
  const rec = TERMS.get(key);
  if (!rec) return;
  TERMS.delete(key);
  // Gone before anything is torn down: a message already on its way, or a
  // fit a resize asked for, reached the disposed terminal and xterm read a
  // renderer it no longer had ("reading 'dimensions'").
  rec.gone = true;
  wsShut(rec.ws);
  rec.ro?.disconnect();
  // Disposed two frames on, not now: xterm runs a frame it had already
  // asked for (a first draw still pending when a slow start's terminal is
  // closed) after dispose and reads a renderer that is gone (the
  // same "reading 'dimensions'"). Frames run in the order they were asked
  // for, so the ones it has pending, and the one those ask for, come
  // first; nothing new reaches it meanwhile, since it is marked gone, its
  // socket closed and its observer off. A page that draws no frames (a
  // hidden tab) disposes it by the clock.
  const term = rec.term;
  if (!term) return;
  let done = false;
  const drop = () => { if (done) return; done = true; try{ term.dispose(); }catch(e){ /* gone */ } };
  requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(drop, 0)));
  setTimeout(drop, 1000);
}

// The keys bar's keys as a keyboard sends them: a table, as
// everything the page can make happen is, never text from elsewhere.
const TERM_KEYS = {escape: "\x1b", tab: "\t", backtab: "\x1b[Z", left: "\x1b[D", down: "\x1b[B", up: "\x1b[A", right: "\x1b[C",
  home: "\x1b[H", end: "\x1b[F", enter: "\r", bspace: "\x7f", pipe: "|", tilde: "~", slash: "/", backslash: "\\",
  dash: "-", under: "_", dollar: "$", star: "*", lt: "<", gt: ">", amp: "&", caret: "^", "brace-l": "{", "brace-r": "}"};

// A key pressed on the bar, for this tab's terminal: true when it went,
// false for one it does not take (no socket). PgUp and PgDn go a page and
// leave a pane that is scrolled back where it is: in a coding agent's
// terminal they are the keyboard's two (the agent's own where it has the
// whole screen, a page of tmux's history where it has not, lib/tmux.conf),
// in a shell a page of lines. The rest are typed.
function termKey(t, key){
  const rec = [...TERMS.values()].find(r => r.t.id === t.id && r.el.isConnected);
  if (!rec || rec.ws?.readyState !== WebSocket.OPEN) return false;
  if (key === "pgup" || key === "pgdn"){
    if (rec.term.modes.mouseTrackingMode === "none") termScroll(rec, (key === "pgup" ? -1 : 1) * Math.max(1, rec.term.rows - 1));
    else {
      termSend(rec, 0, new TextEncoder().encode(key === "pgup" ? "\x1b[5~" : "\x1b[6~"));
      if (key === "pgup") termScrolled.add(rec.t.id);
    }
    return true;
  }
  const m = /^ctrl-([a-z])$/.exec(key);
  const s = m ? String.fromCharCode(m[1].charCodeAt(0) - 96) : TERM_KEYS[key];
  if (s === undefined) return false;
  termType(rec, new TextEncoder().encode(s));
  rec.term?.focus();
  return true;
}

// After each draw: a terminal whose slot left the page is closed, as a
// frame removed from it was, and the rest take a look that changed (a
// Profile saved, a project's colors picked), which a pane the draw left as
// it was would not otherwise be given.
function termSweep(){
  for (const [key, rec] of TERMS){
    if (!rec.el.isConnected) termDrop(key);
    else { termRestyle(rec); termShow(rec, rec.el.classList.contains("on") && !!rec.el.offsetParent); }
  }
}

// A terminal not on show draws nothing: what its session
// writes meanwhile is kept, in order, and written when it is shown again;
// hidden but still laid out, xterm drew every byte a busy session sent. Its
// box is never hidden, so its size and its session's stay as they were.
// Past TERM_HOLD_MAX it keeps nothing more and opens again when shown,
// which has tmux draw its screen whole.
const TERM_HOLD_MAX = 4 << 20;
// ...but a question the terminal answers (who it is, where its cursor is,
// its colors), which tmux asks as it attaches, is answered as it comes, with
// what came before it: held until shown, the answer reached tmux after it
// had stopped waiting and was typed into the shell as "1;2c0;276;0c".
const TERM_ASKS = /\x1b\[[>=?]?\d*c|\x1b\[[56]n|\x1b\][0-9]+;\?/;
const termLatin = new TextDecoder("latin1");
function termOut(rec, bytes){
  if (!rec.away){ rec.term.write(bytes); return; }
  if (!rec.held) return;
  if (bytes.includes(27) && TERM_ASKS.test(termLatin.decode(bytes))){
    rec.held.forEach(b => rec.term.write(b));
    rec.term.write(bytes);
    rec.held = []; rec.heldN = 0;
    return;
  }
  rec.held.push(bytes);
  rec.heldN += bytes.length;
  if (rec.heldN > TERM_HOLD_MAX) rec.held = null;
}
function termShow(rec, on){
  if (!on){
    if (!rec.away){ rec.away = true; rec.held = []; rec.heldN = 0; }
    return;
  }
  if (!rec.away) return;
  rec.away = false;
  const held = rec.held;
  rec.held = null;
  if (held) held.forEach(b => rec.term.write(b));
  else if (rec.term && !rec.ended) termConnect(rec);
}

// The page back in view, or its panes resized: every terminal sized to its
// box, and one whose socket dropped meanwhile opened again.
function termRevive(){
  for (const rec of TERMS.values()){
    termFit(rec);
    if (rec.term && rec.ended === "the connection dropped") termConnect(rec);
  }
}
