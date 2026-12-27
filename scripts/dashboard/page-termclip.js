// A terminal's hands: what is selected in it reaches the clipboard, and what
// is typed into it reaches the program. One file for both of the terminals
// AerieOS draws, the dock's (page-term.js) and the one on a page of its own
// (terminal.html), so a copy or a key means the same in each.
//
// Pure declarations: nothing runs at load.

"use strict";

// Text put on the clipboard: the browser's way where it allows it, and a
// hidden field's copy where it does not (a page not served over TLS). What
// held the focus has it back: the field takes it to copy, and a terminal
// left without it heard nothing typed after. True when it is there.
async function clipPut(text){
  try{ await navigator.clipboard.writeText(text); return true; }
  catch(e){ /* not allowed here: the field below */ }
  const had = document.activeElement;
  const ta = document.createElement("textarea");
  ta.value = text; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
  document.body.append(ta); ta.select();
  let ok = false;
  try{ ok = document.execCommand("copy"); }catch(e){ ok = false; }
  ta.remove();
  if (had && had !== document.body && had.isConnected) had.focus?.({preventScroll: true});
  return ok;
}

// ...said for a terminal: Copied, or, where the browser lets a page copy only
// while a key is down (Safari), the key that then does (termHands).
async function termClipSaid(text){
  return await clipPut(text) ? "Copied" : `Press ${/Mac|iPhone|iPad/.test(navigator.platform) ? "\u2318C" : "Ctrl+C"} to copy it: this browser copies only as a key is pressed`;
}

// What a program asks to have on the clipboard (OSC 52: a coding agent as
// its own selection is let go, tmux for one that takes no mouse), read from
// the sequence's body, "c;BASE64". "" for one that asks to READ the
// clipboard ("?"), which is never answered, and for one that is not text.
const TERM_COPY_MOST = 4 << 20;
function termOsc52(data){
  const at = data.indexOf(";"), body = at < 0 ? "" : data.slice(at + 1);
  if (!body || body === "?" || body.length > TERM_COPY_MOST) return "";
  try{ return new TextDecoder("utf-8", {fatal: true}).decode(Uint8Array.from(atob(body), c => c.charCodeAt(0))); }
  catch(e){ return ""; }
}

// What xterm.js hands on that nobody typed: the reports of a mouse, of the
// focus, and the terminal's own answers to what tmux asks it.
const TERM_REPORT = /^\x1b(?:\[<[\d;]+[Mm]$|\[M[\s\S]{3}$|\[[IO]$|\[[?>=]?[\d;]*\$?[cnRy]$|\][\s\S]+|P[\s\S]+)/;
// ...of a wheel turned up or a drag, either of which can put a pane into
// tmux's copy mode, where the next key would be tmux's and not the program's.
const TERM_REPORT_SCROLLS = /^\x1b\[<(?:64|32);/;
// The key that leaves copy mode where the pane is in it and is nothing
// anywhere else (lib/tmux-keys.conf), sent ahead of what is typed.
const TERM_LEAVE = "\x1b[9001~";
// A selection as text: tmux draws a line out to the pane's edge, so each
// one's trailing spaces are the pane's and not the text's.
function termSelected(term){ return term.getSelection().replace(/[ \t]+$/gm, ""); }
// How long after a person's own press in a terminal the program in it may
// put text on the clipboard: its answer to that press, and nothing later.
const TERM_COPY_MS = 5000;

// Wire a terminal to them. `copy(text)` puts text on the clipboard and says
// so; `type(d)` sends what was typed, `report(d)` what was not; `busy()` is
// true while a selection of the page's own is up (a finger's).
function termHands(term, host, {copy, type, report, busy = () => false}){
  // When the person last pressed something here, and the text the last drag
  // copied while nothing has been typed or pressed since.
  const hand = {pressed: -Infinity, copied: ""};
  const pressed = e => { if (e.isTrusted) hand.pressed = performance.now(); };
  host.addEventListener("keydown", pressed, {capture: true});
  host.addEventListener("touchend", pressed, {capture: true, passive: true});
  // A selection of the terminal's own (a shell's, or one made with Shift
  // held over a program that takes the mouse) is copied as the button comes
  // up, wherever it comes up.
  host.addEventListener("mousedown", e => {
    hand.copied = "";
    if (e.button !== 0) return;
    window.addEventListener("mouseup", up => {
      pressed(up);
      if (busy()) return;
      setTimeout(() => { const text = termSelected(term); if (text.trim() && !busy()) copy(text); }, 0);
    }, {capture: true, once: true});
  }, {capture: true});
  term.parser.registerOscHandler(52, data => {
    const text = termOsc52(data);
    if (text && performance.now() - hand.pressed < TERM_COPY_MS){ hand.copied = text; copy(text); }
    return true;
  });
  // Ctrl+C with something selected copies it, as it does in any other
  // window, and puts the selection down; with nothing selected it is the
  // program's, as ever. A drag's text is still what is selected until
  // something is typed or pressed, whoever drew it.
  term.attachCustomKeyEventHandler(e => {
    if (e.type !== "keydown" || !e.ctrlKey || e.shiftKey || e.altKey || e.metaKey || e.key.toLowerCase() !== "c") return true;
    const text = termSelected(term) || hand.copied;
    if (!text) return true;
    e.preventDefault();
    term.clearSelection();
    hand.copied = "";
    copy(text);
    return false;
  });
  // ...and the browser's own Copy (a Mac's Command+C, a menu's).
  host.addEventListener("copy", e => {
    if (term.hasSelection() || !hand.copied) return;
    e.clipboardData.setData("text/plain", hand.copied);
    e.preventDefault(); e.stopPropagation();
  }, {capture: true});
  term.onData(d => {
    if (TERM_REPORT.test(d)) return report(d, TERM_REPORT_SCROLLS.test(d));
    hand.copied = "";
    type(d);
  });
  return hand;
}
