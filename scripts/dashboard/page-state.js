// The page's state, and the helpers every other script reaches for: the
// tab strip and the panes, the status poll's answer (`state`, the one
// source), `$` and `esc`, a field's label and its help, one POST for
// everything the page sends, what a session is called and whose it is, and
// how a time or a size is written.
//
// One classic script beside index.html (docs/design-language.md, Files):
// pure declarations, nothing runs at load. What runs at load is
// page-boot.js's, under the section's header.

"use strict";

// ---- state -----------------------------------------------------------

// The workspace tab is only the default the page starts with, not a fixture:
// every tab can be minimized, and killing a session from the Sessions card
// takes its tab with it: the workspace one included, which used to be
// unclosable and so sat pointing at a dead session. An empty strip is legal;
// the pane renders a placeholder and "+" starts over. Tabs are separate from
// panes on purpose: a pane is a viewport, and closing one should not destroy
// what it was showing.
// A new layout opens on the projects, with the controller's shell beside
// them: the shell first was a raw prompt for a newcomer, and on a setup
// whose work runs on nodes, one that could not even start.
let tabs = [{id:"pj", kind:"projects", arg:"__projects", label:"Spaces"},
            {id:"ws", kind:"term", arg:"shell", label:"sh: workspace"}];
// The windows terminals were popped out into, by tab id: this browser's
// own handles, which is the only way a page can know a popped window still
// lives. A reload loses them, and a tab popped from a page since reloaded
// comes back into the strip: an edge decided this way.
const popWins = new Map();
let panes = ["pj", null];
// What a session's container ask is asking for, from its own command line:
// "new" makes a container, "remove" removes one, "env set" writes its env,
// start, stop and restart are themselves, and only the rest is a rebuild.
// The card said rebuild for all of them.
function askVerb(a){
  return a.ctl || ({new: "create", remove: "remove", env: "env set"}[a.cmd?.[1]] || "rebuild");
}
let active = 0;
let state = null;   // the status poll's answer, and the one source: a `let` that
                    // mirrors part of it drifts, so read it here
let findings = null;
// Shut, on every device. A touch device is where the on-screen keys are most
// useful and also where they cost the most room: opening one over the
// terminal before anybody asked meant arriving at a phone with half the
// screen already spent. The ⌨ button is right there.
let seq = 0;

const $ = id => document.getElementById(id);
// A field's label sits above it, and what the label cannot say rides a ?
// beside it (docs/design-language.md, Controls). `id` may be "" for a
// label that names a group rather than one control.
// The words a title carried, now that untitle() keeps them for a screen
// reader rather than a tooltip: what a control is described or named by.
const saidOf = el => el ? (el.getAttribute("aria-description") || el.getAttribute("aria-label") || el.getAttribute("title") || "") : "";
const helpIcon = t => t ? `<span class="help" data-help="${esc(t)}" aria-label="${esc(t)}" role="button" aria-expanded="false" tabindex="0">?</span>` : "";
const lbl = (id, text, help) => `<label class="lbl"${id ? ` for="${esc(id)}"` : ""}>${esc(text)}${helpIcon(help)}</label>`;
// One POST for everything the page sends: JSON in, the answer's JSON back.
// A request that never landed (a restart, the network) answers
// {error: "the controller did not answer"}, and one the controller refused
// without saying why answers its status in words, so a caller's
// `if (j.error)` says either, and nothing is thrown for a press to drop
// unheard. One that never landed says so in `unreached` as well, for a
// read whose failure is the poll's to say. A press's request asks for its
// button's ring (pressTie). With {blob: true} the answer is a file:
// {blob, name} where it landed.
function postJSON(path, body, opts = {}){
  return pressTie(writeOut(answerOf(limitedFetch(path, {method: "POST", headers: {"Content-Type": "application/json"},
                                                 body: JSON.stringify(body), ...(opts.keepalive ? {keepalive: true} : {})},
                                                 opts.read ? READ_WAIT_MS : WRITE_WAIT_MS), opts), opts));
}
// How long a read may take before it is given up on and said as not
// answered: one /api/status that never answered (git on a stalled
// share) held the poll for good, and every press that awaited a refresh
// spun with it. A write may take as long as the longest the server allows
// one (a release, 17 minutes), and is held to that: one that never
// answers was counted unsaid for as long as the page stayed, and every
// leave asked about it. The head's early reads carry the read's limit too
// (index.html).
const READ_WAIT_MS = 90000, REVS_WAIT_MS = 30000, WRITE_WAIT_MS = 1200000;
const timeLimit = ms => typeof AbortSignal?.timeout === "function" ? {signal: AbortSignal.timeout(ms)} : {};
// A request held to its limit, which throws the limit's own reason when the
// limit is what ended it: a TimeoutError in every engine, where WebKit threw
// an AbortError for it ("Fetch is aborted") and Firefox throws one for a read
// the page cut short on its way out. So a read that was not answered
// is said as one, and a page leaving is told apart from it.
function limitedFetch(url, init, ms){
  const o = timeLimit(ms);
  return fetch(url, {...init, ...o}).catch(e => { throw o.signal?.aborted && o.signal.reason ? o.signal.reason : e; });
}
const readFetch = (url, ms = READ_WAIT_MS) => limitedFetch(url, {}, ms);
// ...a file's bytes as the body, for an upload the server spools (an archive,
// an ISO), answered the same way...
function postFile(path, file, type = ""){
  return pressTie(writeOut(answerOf(fetch(path, {method: "POST", body: file,
                                                 ...(type ? {headers: {"Content-Type": type}} : {})}), {}), {}));
}
// Every write is counted while it is unanswered, and leaving the page then
// asks first (a press's change is drawn at once and
// the server follows, so a page left early could lose one unsaid). The
// page's own writes on a timer (presence, the layout) say {background: true}
// and hold nothing, and one sent as the page goes (keepalive) is meant to
// outlive it.
let writesOut = 0;
// How many of them have been answered: a read sent before the last of them
// may be about the moment before it (getLast).
let writesAnswered = 0;
function writeOut(p, opts){
  // ...and a read sent as a POST ({read: true}: the chat's messages, a
  // container's definition) is no write a leave should ask about.
  if (opts.background || opts.keepalive || opts.read) return p;
  writesOut += 1;
  const done = () => { writesOut -= 1; writesAnswered += 1; };
  p.then(done, done);
  return p;
}
// A press whose result the page knows before the server answers: `now`
// draws it on the click and gives back how to take it away, `send` makes the
// request (postJSON's promise, or a function returning it). A refusal puts
// the page as it was and says why in one sentence; the answer comes back
// either way, for a caller with a step of its own.
// ...and the one such result most presses are: something taken away (a row
// deleted, dismissed, forgotten, a card sent to the trash). Its key ("bell:"
// and the bell's key, "storage:mount:" and its id, "space:" and the space's
// key) is held here, and every drawing of those rows leaves out one that is
// `going`, so a read landing before the server has it does not bring it
// back; the `rows` on show for it leave with the fold (leaveBox) and the page
// draws without it once they have gone; a refusal puts it back whole and
// says why. `send` makes the request, `redraw` draws the page from its own
// data, and `after` (the read again, a word said) runs once the server has
// it, the key let go after. One mechanism for every page
// (each change an opportunity to make it consistent and fold what
// was written out several times).
const goingNow = new Set();
const going = key => goingNow.has(key);
async function goNow(key, {rows = [], redraw = () => drawPanes(), send, after} = {}){
  // One thing may stand under several keys (a bell row grouping updates).
  const keys = Array.isArray(key) ? key : [key];
  const els = (rows || []).filter(Boolean);
  const j = await drawNow(() => {
    keys.forEach(k => goingNow.add(k));
    let left = els.length;
    if (!left) redraw();
    els.forEach(r => leaveBox(r, () => { if (--left === 0) redraw(); }));
    return () => {
      keys.forEach(k => goingNow.delete(k));
      els.forEach(r => r.getAnimations().forEach(x => { if (x.id === "leave") x.cancel(); }));
      redraw();
    };
  }, send);
  if (!j?.error){
    try{ await after?.(j); }catch(e){ console.error(e); }
    keys.forEach(k => goingNow.delete(k));
    redraw();
  }
  return j;
}
async function drawNow(now, send){
  let undo = null;
  try{ undo = now(); }catch(e){ console.error(e); }
  const j = await (typeof send === "function" ? send() : send);
  if (j?.error){
    try{ if (typeof undo === "function") undo(); }catch(e){ console.error(e); }
    notify(j.error, true);
  }
  return j;
}
// ...and the same for a read: a GET's JSON, or {error} in words, taken from
// the head's early read of it where there is one (bootFetch).
function getJSON(path, opts = {}){
  return pressTie(answerOf(opts.signal ? fetch(path, {signal: opts.signal}) : bootFetch(path), opts));
}
// ---- what a page last read, kept through a reload ----
// A page's first read in a page's life waited on its slowest answer, a
// node's or git's on a share, with placeholders in its place: seconds on
// every page after every reload, and an update is a reload. So a read
// asked through getLast leaves its answer in this tab's own store, and the
// next page's life paints that at once while the real read is made behind
// it; `again` is the page's own load, asked once more when the real answer
// has come, which then takes it from here without a second read. Kept for
// the account that read it and no other, in the tab alone (it goes with the
// tab, and at Sign out), never an answer that was a refusal, and no more
// than a budget of them: the oldest go first.
//
// The page on show at a reload asks before the status read has said who is
// signed in, and it is the one page a reload is watched on: until then the
// account is the one this tab last read as (LAST_WHO), which the sign-in
// page clears with everything kept, so a tab that passed through it holds
// nothing of whoever was there before. Should the status read then name
// another account (signed in from another tab meanwhile), what is kept is
// forgotten and the page is loaded again once, with nothing of theirs.
const LAST_PRE = "bb.last.", LAST_WHO = "bb.lastwho", LAST_ONE = 600000, LAST_ALL = 2500000;
const lastFresh = new Map(), lastAsked = new Set(), lastFlying = new Map();
let lastEarly = "";
function lastMark(){ try{ return sessionStorage.getItem(LAST_WHO) || ""; }catch(e){ return ""; } }
// The status read has said who is signed in: the tab is theirs from here.
function lastCheck(){
  if (!state?.me) return;
  const early = lastEarly;
  lastEarly = "";
  if (early && early !== state.me){
    lastForget();
    location.reload();
    return;
  }
  if (lastMark() !== state.me){
    if (lastMark()) lastForget();
    try{ sessionStorage.setItem(LAST_WHO, state.me); }catch(e){ /* private mode */ }
  }
}
function lastTake(path){
  try{
    const k = JSON.parse(sessionStorage.getItem(LAST_PRE + path) || "null");
    const who = state?.me || lastMark();
    if (k && who && k.who === who && k.j && typeof k.j === "object"){
      if (!state?.me) lastEarly = who;
      return k;
    }
    if (k && state?.me && k.who !== state.me) sessionStorage.removeItem(LAST_PRE + path);
  }catch(e){ /* private mode, or not JSON: nothing kept */ }
  return null;
}
function lastKeep(path, j){
  if (!state?.me || !j || typeof j !== "object" || j.error || j.unreached) return;
  try{
    const text = JSON.stringify({who: state.me, at: Date.now(), j});
    if (text.length > LAST_ONE) return;
    const mine = () => Object.keys(sessionStorage).filter(k => k.startsWith(LAST_PRE));
    const size = () => mine().reduce((n, k) => n + (sessionStorage.getItem(k) || "").length, 0);
    const age = k => { try{ return JSON.parse(sessionStorage.getItem(k)).at || 0; }catch(e){ return 0; } };
    for (let n = 0; n < 40 && size() + text.length > LAST_ALL; n++){
      const old = mine().filter(k => k !== LAST_PRE + path).sort((a, b) => age(a) - age(b))[0];
      if (!old) break;
      sessionStorage.removeItem(old);
    }
    try{ sessionStorage.setItem(LAST_PRE + path, text); }
    catch(e){
      // The browser's own limit, met before the budget: everything else kept goes, and this one is tried once more.
      mine().forEach(k => sessionStorage.removeItem(k));
      sessionStorage.setItem(LAST_PRE + path, text);
    }
  }catch(e){ /* private mode, or the store is full: the next read waits as it did */ }
}
function lastForget(){
  try{
    Object.keys(sessionStorage).filter(k => k.startsWith(LAST_PRE)).forEach(k => sessionStorage.removeItem(k));
    sessionStorage.removeItem(LAST_WHO);
  }catch(e){ /* private mode */ }
}
//
// A tab that has read nothing yet has nothing of its own to paint. For a
// read that takes seconds whoever asks (`slow`: a node's daemon, git over a
// space's tree) the controller holds what this account was last answered
// (GET /api/last), asked beside the read itself: whichever lands first is
// drawn, and the read's own answer follows the other as it does above.
//
// A read still out after LAST_LONG_MS says so on the page, where a silent
// placeholder or a list from before read as a hang: `asking()` answers
// {el, said}, the surface the line goes at the top of and what is still
// being asked and of whom ("Still asking NODE for its containers"), and the
// line says besides how old what is shown is, where that is a kept answer.
// It goes when the read ends, answered or not.
const LAST_LONG_MS = 4000;
function lastSay(path, a, at){
  lastUnsay(path);
  if (!a?.el?.isConnected || !a.said) return;
  const d = document.createElement("div");
  d.className = "field stillask";
  d.dataset.own = "";
  d.dataset.stillask = path;
  drawHTML(d, `<div class="notice note" role="status">${esc(a.said)}${
    at ? `: what is shown was read ${esc(coarse(Math.max(1, (Date.now() - at) / 1000)))} ago` : ""}.</div>`);
  a.el.prepend(d);
}
function lastUnsay(path){
  for (const e of document.querySelectorAll("[data-stillask]")) if (e.dataset.stillask === path) e.remove();
}
function getLast(path, again, {slow = false, asking = null} = {}){
  if (lastFresh.has(path)){
    const j = lastFresh.get(path);
    lastFresh.delete(path);
    return Promise.resolve(j);
  }
  // A page that asks again while the read behind a kept answer is still on
  // its way (a page asks twice as it opens) shares that read: the answer is
  // the same one, and a second read of a slow thing is what this spares.
  // Not once a write of this page's has been answered since that read was
  // sent: it may be about the moment before the write, and shared, the page
  // drew what a press had just changed as it was before (a pack added while
  // the Library's first read was still on its way got no card until
  // something else read the Library). This ask reads for itself.
  const flying = lastFlying.get(path);
  if (flying && flying.writes === writesAnswered) return flying.real;
  const first = !lastAsked.has(path), k = first && lastTake(path), sent = writesAnswered;
  lastAsked.add(path);
  // The controller's last is asked first where it will be: a view that
  // opens on several slow reads at once fills the browser's connections,
  // and a last asked after them waited its turn behind the reads it was to
  // stand in for.
  const theirs = !k && slow && first ? getJSON("/api/last?path=" + encodeURIComponent(path)) : null;
  // ...and the read itself a turn later, so every last a view asks for as it
  // opens (a Git view's, one a changed file) is on its way before the first
  // of the reads.
  const real = (theirs ? new Promise(go => setTimeout(go, 0)).then(() => getJSON(path)) : getJSON(path))
    .then(j => { lastKeep(path, j); return j; });
  let shownAt = 0;
  if (asking){
    const tick = setTimeout(() => { try{ lastSay(path, asking(), shownAt); }catch(e){ console.error(e); } }, LAST_LONG_MS);
    const over = () => { clearTimeout(tick); lastUnsay(path); };
    real.then(over, over);
  }
  // The kept answer now, marked with when it was read; the real one lands
  // through the page's own load, so everything that load does is done for it.
  const behind = (j, at) => {
    shownAt = at;
    lastFlying.set(path, {real, writes: sent});
    // Landed with a write answered since it was sent, it is not the fresh
    // answer the page's load takes next: that load reads again.
    real.then(r => { lastFlying.delete(path); if (sent === writesAnswered) lastFresh.set(path, r); try{ again(); }catch(e){ console.error(e); } },
              () => lastFlying.delete(path));
    return {...j, last_at: at};
  };
  if (k) return Promise.resolve(behind(k.j, k.at));
  if (!theirs) return real;
  // Nothing kept by this tab: the controller's, if it lands before the read does.
  const never = new Promise(() => {});
  const last = theirs.then(l => (l && l.j && typeof l.j === "object" && !Array.isArray(l.j)) ? l : never, () => never);
  return Promise.race([real.then(j => ({j})), last.then(l => ({l}))]).then(w => w.l ? behind(w.l.j, w.l.at) : w.j);
}
async function answerOf(req, opts){
  let r;
  try{ r = await req; }catch(e){ return {error: failWords(e), unreached: unreached(e)}; }
  const said = `the controller answered ${r.status}${r.statusText ? " " + r.statusText : ""}`;
  if (opts.blob && r.ok){
    const name = (r.headers.get("Content-Disposition") || "").match(/filename="([^"]+)"/)?.[1] || "";
    try{ return {blob: await r.blob(), name}; }catch(e){ return {error: failWords(e)}; }
  }
  let j;
  try{ const t = await r.text(); j = t ? JSON.parse(t) : {}; }
  catch(e){ return {error: r.ok ? `${said}, in words the page could not read` : said}; }
  if (!r.ok && j && typeof j === "object" && !Array.isArray(j) && !j.error) j.error = said;
  return j;
}
// A press that posts, says how it went and reads again, in one call. The
// button wears `word` while the request is out (busy, when both are given);
// the answer's error is said, or `said` for a good one: its words, or a
// function of the answer where the words come from it, and nothing when it
// is empty. `after`, the page's read, is awaited with the answer whether it
// was refused or not, and the answer comes back for a caller with a step of
// its own. The request is sent before anything is awaited, so it asks for
// the ring of the press that called this (pressTie).
async function sayPost(btn, word, path, body, said, after){
  if (btn && word) busy(btn, word);
  const j = await postJSON(path, body);
  const words = j.error || (typeof said === "function" ? said(j) : said);
  if (words) notify(words, !!j.error);
  await after?.(j);
  return j;
}
// One endpoint's post as a function of its body, for a page whose every
// action goes to one path: a refusal is said, `said` after a good one where
// the page has words for it, and `reload` is awaited either way. `base`
// returns what every body carries (the node and place a Files page is on),
// asked at each call. A page script makes one inside the function that uses
// it: it is read before this file, and nothing runs at load.
function poster(path, {reload, base, said} = {}){
  return body => sayPost(null, "", path, base ? {...base(), ...body} : body, said, reload);
}

const esc = s => String(s ?? "").replace(/[&<>"']/g,
  c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const tabOf = id => tabs.find(t => t.id === id) || null;
const isSplit = () => panes[1] !== null;

// ---- what a session is called, and whose it is --------------------------

// Mirrors bb-tty. The key bar, the kill button and the macro sender all address
// tmux by name, and the terminal is an iframe we cannot reach into, so they
// must agree. A resumed conversation is the same session as a fresh one: the
// suffix chooses what claude starts with, not which tmux session it lands in.
//
// tmux rewrites `.` and `:` in a session name to `_` without saying so, and
// bb-tty makes the same substitution on purpose (see start() there), so a
// project called `example.com` runs as `claude-example_com`. Every name
// derived from a project name here goes through tmuxName(), or the kill,
// keys and macro requests would name a session that never existed.
const tmuxName = s => s.replace(/[.:]/g, "_");
// Whose shell this is (roadmap #26). A SHELL is named for its account, because
// two people opening a terminal on one project must otherwise land in the same
// one: tmux attaches to an existing session rather than making a second. A
// CLAUDE session is not: one conversation per project is the rule, and who
// holds it is a record rather than a name.
//
// The prefix comes from the server rather than being built here, because the
// OWNER has none; they keep the bare names, the way they keep /home/builder
//, and a page that derived the rule for itself would be a fourth copy of it
// to keep in step. bb-tty's sess() is the other half; `~` is the separator
// because tmux rewrites `.` and `:` and leaves this alone.
const myTmux = s => (state?.tmux_prefix || "") + s;
// The account holding this project's Claude session, when it is not us. The
// button grays and wears their name; the refusal itself is at the /term proxy,
// because a rule only the page honors is a suggestion (roadmap #26).
// A project this account can see and has not taken on (roadmap #27). An
// administrator is shown every project: hiding one from somebody who
// administers the box only sends them looking for it, and works on the ones
// on their own list. Read-only here means the controls that change something
// are off and the server refuses them; it is a seatbelt against editing the
// wrong project, not a wall, because an administrator has a shell.
const notMine = p => p.mine === false;
const NOT_MINE_WHY = "read-only: you hold no role on this space; its owner or an "
  + "administrator gives you one to work on it";
// Why this account may not change a project, or "": not taken on, or
// a role that gives Projects Read and not Write, as the server words it on
// the row (write_why). Every writing control on the project's page is dead
// on it, with this under it in red; the server refuses the same.
const writeWhy = p => !p ? "" : notMine(p) ? NOT_MINE_WHY : (p.write_why || "");
const projWriteWhy = name => writeWhy((state?.projects || []).find(p => p.name === name));
// ...and why its version is not this account's to move or release, or "":
// Releases and versions Write, which Projects Write does not carry.
const projReleaseWhy = name => {
  const p = (state?.projects || []).find(x => x.name === name);
  return !p ? "" : notMine(p) ? NOT_MINE_WHY : (p.release_why || "");
};
// The reason under a dead control, a feature this install switched off: one
// line in the warning's yellow, since a control that is off is not an error.
// A role an account lacks is never one: what it does
// not give is not drawn at all.
const deadWhy = why => why ? `<div class="notice warn deadwhy">${esc(why)}</div>` : "";
// A feature this install switched off: its sentence, or "" when it is
// on. Every control the feature draws is dead with this under it.
const featureOff = feature => state?.off?.[feature] || "";
// May this account have a shell at all (roadmap #27)? An account without one
// gets its Claude session as a read-only console: the server opens it
// read-only (keys dropped) and refuses any argument that is not a
// Claude session on a project they were given. This only decides what is
// DRAWN; every one of these is refused again on the server.
const mayShell = () => state?.can?.terminal !== false;
// ...and one on no space, at /workspace, which reaches every space's trees:
// Terminal Write Everywhere.
const mayShellAny = () => state?.can?.["terminal-any"] !== false;
// A node's service read without Configure Write on that node: its
// page says so in its head, and its controls are not drawn (.svcro).
const SVC_RO = "read only: changing it is Configure Write's on this node";
const mayDocker = () => state?.can?.["docker-write"] !== false;
// ...on that node where one is named (Toolchains held node by node),
// read off the node's row; a node not drawn yet is the server's to refuse.
const mayToolchains = nid => state?.can?.["toolchains-write"] !== false
  && (!nid || ((typeof nodesList === "undefined" ? null : nodesList)?.find(x => x.id === nid)?.areas_may?.install ?? "write") === "write");
// THIS account's Claude session on a project. Prefixed like a shell since
// roadmap #24: more than one person may work a project at once, each in a
// worktree of their own, so the name has to say whose conversation it is,
// and the name is then the only record of that, with no file to go stale.
// Every "is it running" question below is about the asker's own.
// Which agent's session it is, the agent table says: Claude's here.
// ...in its slot: the first is the name it always had, a second one
// `claude-alpha~2`.
const myAgentSession = (id, proj, slot = 1) => myTmux(tmuxName((agentById(id) || AGENTS[0])?.id + "-" + proj) + (slot > 1 ? `~${slot}` : ""));
// Every agent session of THIS account on a project: [{agent, slot,
// name, row}], each agent's slots in order, on whichever node.
function mySlots(proj){
  const stem = tmuxName(proj);
  return (state?.sessions || []).map(s => ({s, at: agentOfSession(tmuxBase(s.name))}))
    .filter(({s, at}) => at && at.stem === stem && myTmux(tmuxBase(s.name)) === s.name)
    .map(({s, at}) => ({agent: at.agent, slot: at.slot, name: s.name, row: s}))
    .sort((x, y) => AGENTS.indexOf(x.agent) - AGENTS.indexOf(y.agent) || x.slot - y.slot);
}
// A slot the server handed one of this account's starts a moment ago: its
// session is in no row yet (the node says a new session within a couple of
// seconds, the page reads that at its next poll), and until it is the slot
// would read as free. The server keeps them and ends them (slot_take), and
// the status answer carries this account's, so a start from another
// browser or the phone is counted too; the one this page was just answered
// is put among them until the next read brings it.
function slotHeld(proj, id, slot){
  return (state?.slot_holds || []).some(h => h.project === proj && h.agent === id && h.slot === slot);
}
function slotHold(proj, id, slot){
  if (state && !slotHeld(proj, id, slot)) state.slot_holds = [...(state.slot_holds || []), {project: proj, agent: id, slot}];
}
function slotLetGo(proj, id, slot){
  if (state) state.slot_holds = (state.slot_holds || []).filter(h => !(h.project === proj && h.agent === id && h.slot === slot));
}
// The slot a new session of an agent on a project would take, as this
// page knows it: the lowest of the project's cap neither running nor held,
// or 0 when every one is. What a press starts in is the server's answer
// (launchFree); this is what the page draws before it asks.
function freeSlot(proj, id){
  const p = (state?.projects || []).find(x => x.name === proj);
  const cap = Math.min(AGENT_MAX_SLOTS, p?.prefs?.agent_slots || 3);
  const used = new Set(mySlots(proj).filter(x => x.agent.id === id).map(x => x.slot));
  for (let n = 1; n <= cap; n++) if (slotHeld(proj, id, n)) used.add(n);
  for (let n = 1; n <= cap; n++) if (!used.has(n)) return n;
  return 0;
}
// The slot a conversation is resumed in, {slot, held}: the lowest free, or,
// for an agent whose program goes on with a conversation only in the tree
// it was recorded in (its row's resumeSameTree), the slot it was recorded
// in. That one running, slot is 0 and held names it.
function resumeSlot(proj, id, conv){
  const was = agentById(id)?.resumeSameTree ? (conv?.slot || 0) : 0;
  if (!was) return {slot: freeSlot(proj, id), held: 0};
  const taken = slotHeld(proj, id, was) || mySlots(proj).some(x => x.agent.id === id && x.slot === was);
  return {slot: taken ? 0 : was, held: taken ? was : 0};
}
// THIS account's running session on a project, whichever agent's (the
// header's dot, Manage agent, a Send to session and a restart notice ask it
// of every agent alike), the project's default agent's first; or null.
// ...any of its slots, the first slot of each before the rest.
function myLiveSession(proj){
  const live = liveSessions(), first = (state?.projects || []).find(x => x.name === proj)?.prefs?.agent_default;
  const ids = AGENTS.map(a => a.id).sort((x, y) => (y === first) - (x === first));
  return ids.map(id => myAgentSession(id, proj)).find(n => live.has(n))
    || mySlots(proj).sort((x, y) => (y.agent.id === first) - (x.agent.id === first))[0]?.name || null;
}
// A name with somebody's prefix taken off, for the questions that are about
// the session rather than about whose it is.
const tmuxBase = s => String(s).replace(/^u_[0-9a-f]{8}~/, "");
function sessionOf(arg){
  if (arg.startsWith("sh:")){
    const [, n, proj] = arg.split(":");
    return myTmux(tmuxName(proj ? `shell-${proj}-${n}` : `shell-${n}`));
  }
  const ag = agentOfArg(arg);
  if (ag) return myAgentSession(ag.agent.id, ag.project, ag.slot);
  if (arg.startsWith("shell:"))  return myTmux(tmuxName("shell-"  + arg.slice(6)));
  // ctr:NAME:INSTANCE:CONTAINER, named by its container (bb-tty's ctr-).
  if (arg.startsWith("ctr:"))    return myTmux(tmuxName("ctr-" + arg.split(":")[3]));
  // vm:PROJECT:NAME, a VM's console, named by its domain (bb-tty's vm-).
  if (arg.startsWith("vm:"))     return myTmux(tmuxName("vm-bbvm-" + arg.split(":")[1].toLowerCase().replace(/[^a-z0-9-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 24) + "-" + arg.split(":")[2]));
  return arg;
}
// The project a session name was made from, when it is one we know: the
// tmux name is not always the project name (see tmuxName), so labels and
// reopen-by-name look it up rather than slicing the prefix off.
const projFor = n =>
  (state?.projects || []).find(p => tmuxName(p.name) === n)?.name ?? null;

const isClaude = t => t.kind === "term" && !!agentOfSession(tmuxBase(sessionOf(t.arg)));
const liveSessions = () => new Set((state?.sessions || []).map(s => s.name));
// Named from the session rather than the tab: a Claude session with no tab
// is still a conversation.
const claudeSessions = () => [...liveSessions()].filter(n => agentOfSession(n));

// What a Claude session is doing ({state: "working"|"waiting", task}) read
// from the pane title the server collected, or null for anything else. The
// distinction the badge carries is the phone-glance question: is it still
// going, or is it sitting there needing me?
const claudeOf = name =>
  (state?.sessions || []).find(s => s.name === name)?.claude || null;

const stateDot = c => c
  ? `<span class="st ${c.state}" title="${c.state === "working" ? "working"
      : c.state === "asking" ? "asking you to approve something in its terminal" : "waiting for you"}"></span>` : "";

// ---- who did something ---------------------------------------------------

// Who a record says did it, from the principal it stores: an account by its
// name, without its "user:" prefix; AerieOS's own work as "automatic" or in
// words ("system:auto-update" is automatic too). One word or two, so a By
// column holds it whole.
const PRINCIPAL_SYSTEM = {"auto-update": "automatic"};
function principalWords(by){
  by = String(by || "");
  return by.startsWith("user:") ? by.slice(5)
    : by.startsWith("space-schedule:") ? `the schedule ${by.slice(15)}`
    : by.startsWith("system:") ? PRINCIPAL_SYSTEM[by.slice(7)] || by.slice(7).replace(/-/g, " ")
    : by === "system" ? "automatic" : by;
}

// ---- times and sizes ----------------------------------------------------

// The time zone times are shown in. A person's own, set on their Profile,
// is every browser's, the same zone their quiet windows on the
// bell keep; a browser may pick its own in the gear's menu, kept in a cookie
// because it is where this device is, not who the account is (a phone
// abroad): a zone, or "device", this device's own. With neither, the
// device's own, which is what the browser does unasked. A zone the browser
// does not know is ignored rather than trusted.
const TZ_COOKIE = "bb_tz";
const tzKnown = z => { try{ new Intl.DateTimeFormat([], {timeZone: z}); return true; }catch(e){ return false; } };
// What this browser picked: "" for nothing (the person's own), "device", or a zone.
function browserTZ(){
  const m = document.cookie.match(/(?:^|;\s*)bb_tz=([^;]*)/);
  const z = m ? decodeURIComponent(m[1]) : "";
  return z === "device" || (z && tzKnown(z)) ? z : "";
}
// ...and the zone that comes to: "" for the device's own.
function userTZ(){
  const b = browserTZ();
  if (b) return b === "device" ? "" : b;
  const mine = state?.tz || "";
  return mine && tzKnown(mine) ? mine : "";
}
function setUserTZ(z){
  document.cookie = `${TZ_COOKIE}=${encodeURIComponent(z || "")}; path=/; SameSite=Lax; `
    + (z ? "max-age=315360000" : "max-age=0");
}
// Every time the page shows goes through here: `t` in milliseconds.
function fmtTime(t, opts = {}){
  const z = userTZ();
  return new Date(t).toLocaleString([], z ? {...opts, timeZone: z} : opts);
}

// ...and GB past a gigabyte: a 19 GB limit read 19476.5MB; TB past
// a terabyte, where a big store read 11274.0 GB. A space before the unit,
// as every other size on the page has it (the Emulator's 11.0 TB beside the
// Library's 11.0TB).
const humanBytes = n =>
  n >= 1099511627776 ? (n / 1099511627776).toFixed(1) + " TB"
  : n >= 1073741824 ? (n / 1073741824).toFixed(1) + " GB"
  : n >= 1048576 ? (n / 1048576).toFixed(1) + " MB"
  : n >= 1024 ? Math.round(n / 1024) + " kB" : (n || 0) + " B";

// ---- fields a password manager leaves alone ------------------------------
// Bitwarden offered itself on every text box on the page: a search,
// a note, a role's purpose. It ignores autocomplete="off" and honors only
// its own attribute, as 1Password and LastPass honor theirs, so every field
// that is not a password or a sign-in carries all three. A password field,
// and one whose autocomplete names an account or a password, is left as it
// is: those are where a manager belongs. Applied by the draw that writes a
// field (drawn, page-paint.js), as proselines are; idempotent.
const MANAGER_FIELDS = new Set(["username", "current-password", "new-password", "one-time-code", "email"]);
function quietFields(root){
  const all = root.matches?.("input, textarea") ? [root] : [];
  for (const el of [...all, ...(root.querySelectorAll?.("input, textarea") || [])]){
    if (el.dataset.bwignore !== undefined) continue;
    const t = (el.getAttribute("type") || "text").toLowerCase();
    if (t === "password" || t === "hidden" || t === "checkbox" || t === "radio" || t === "file") continue;
    if (MANAGER_FIELDS.has((el.getAttribute("autocomplete") || "").toLowerCase())) continue;
    el.setAttribute("data-bwignore", "");
    el.setAttribute("data-1p-ignore", "");
    el.setAttribute("data-lpignore", "true");
  }
}
