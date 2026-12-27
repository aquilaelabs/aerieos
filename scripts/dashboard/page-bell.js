// What the page has said: a toast for the moment, and the bell, which
// keeps the last fifty and what waits on this account (a session's ask, a
// held change).
//
// One classic script beside index.html (docs/design-language.md, Files):
// pure declarations, nothing runs at load. What runs at load is
// page-boot.js's, under the section's header.

"use strict";

// ---- toasts -------------------------------------------------------------
// One stack at a corner (the design's the-dashboard/notifications
// rule): the bottom left above the dock's line, and there while a dialog is
// open too, the newest at the foot, at most TOAST_MAX on screen, each with its
// kind's icon and its own ×, gone after a while but held while the pointer
// is over the stack, so a sentence being read does not leave mid-read. And
// every one is on the record: the bell's latest for this page, and the
// account's notices (notices.py), read on the Notifications page.

// How bad is it: "info", "warn" or "bad". The second argument was a boolean
// and sixty-odd callers pass `true` for a failure, so `true` still means what
// it always did and "warn" is the new middle: a caller that never learns
// about it keeps working and keeps meaning the same thing.
function level(v){
  return v === true || v === "bad" ? "bad" : v === "warn" ? "warn" : "info";
}

const TOAST_MAX = 4;
// The kind's mark: a dot of information, a warning's bang, a failure's cross.
const TOAST_ICONS = {
  info: `<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6.2"/><path d="M8 7.2v4"/><path d="M8 4.9h.01"/></svg>`,
  warn: `<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 2.4 14.2 13H1.8z"/><path d="M8 6.6v3.2"/><path d="M8 11.5h.01"/></svg>`,
  bad: `<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6.2"/><path d="m5.8 5.8 4.4 4.4M10.2 5.8l-4.4 4.4"/></svg>`,
};
let toastHeld = false;

// A failed request in words: the browser's TypeError for a fetch that never
// landed is the controller not answering (a restart, the network), said so
// rather than as a JavaScript error; anything else as it came.
// ...a read past its limit (readFetch) among them.
const unreached = e => (e instanceof TypeError && /fetch|network|load failed/i.test(e.message || ""))
  || e?.name === "TimeoutError";
const failWords = e => unreached(e) ? "the controller did not answer" : String(e?.message || e);
// What nothing caught is said rather than lost: a promise a
// press or a draw dropped with its failure in it, as a toast in words, once
// a minute for the same words so a loop that keeps failing is one line. A
// read the page itself called off (AbortError) is no failure.
const unheardSaid = new Map();
function sayUnheard(e){
  const why = e?.reason;
  if (why?.name === "AbortError") return;
  const words = failWords(why ?? "something failed with nothing said");
  const now = Date.now();
  if (now - (unheardSaid.get(words) || 0) < 60000) return;
  unheardSaid.set(words, now);
  toastAdd(words, "bad");
  logNote(words, true);
}

// `opts.kind` is what the record files it under ("said", the default, or
// "ask" or "job"); `opts.job` names the job it is about.
// `opts.undo`, a press's own way back: the toast carries an Undo that runs
// it, for the few seconds it stands (History keeps the change undoable after).
function notify(msg, bad, opts = {}){
  const lv = level(bad);
  toastAdd(String(msg), lv, opts.undo);
  logNote(msg, bad);
  keepNotice({text: String(msg), level: lv, kind: opts.kind || "said", job: opts.job || ""});
}

// Where the stack sits while a dialog is open on a phone: there every
// dialog is the whole screen and covers the dock's line the stack sits
// above, which left a toast floating over the dialog's words half way up.
// Just above the dialog's foot instead, its buttons, which is where the
// press it answers was; back above the dock's line when the dialog goes.
// At a desk a dialog is a box over the page and the stack stays put.
function toastPlace(){
  const stack = $("toast");
  if (!stack) return;
  const m = innerWidth <= 900 ? topModal() : null;
  const sheet = m && !m.classList.contains("inline") ? m : null;
  // ...and above a question whole, which is a short sheet at the foot:
  // by its laid-out height, not where it is drawn at this moment,
  // since it is placed while the sheet is still coming in and a few pixels
  // short of where it rests.
  const ask = sheet?.classList.contains("askdlg") && !sheet.classList.contains("typed") ? sheet.querySelector(":scope > .box") : null;
  const r = ask ? null : sheet?.querySelector(":scope > .box > .foot, :scope > .box > .dlgbody > .foot")?.getBoundingClientRect();
  stack.style.bottom = ask?.offsetHeight ? `${ask.offsetHeight + 8}px`
    : r?.height ? `${Math.round(innerHeight - r.top + 8)}px`
    : sheet ? "calc(8px + env(safe-area-inset-bottom))" : "";
  // A dialog still coming in is drawn short of where it rests (its box
  // scales up into place), so its foot is read again once it has: WebKit
  // placed the stack mid-entry, 8px above where the buttons came to rest.
  const coming = r ? sheet.getAnimations({subtree: true}).filter(a => a.playState === "running"
    && Number.isFinite(a.effect?.getComputedTiming().endTime)) : [];
  if (coming.length && !toastPlace.again){
    toastPlace.again = true;
    Promise.allSettled(coming.map(a => a.finished)).then(() => { toastPlace.again = false; toastPlace(); });
  }
}

function toastAdd(text, lv, undo){
  const stack = $("toast");
  if (!stack) return null;
  toastPlace();
  const el = document.createElement("div");
  el.className = "tst " + lv;
  drawHTML(el, `<span class="tic">${TOAST_ICONS[lv] || TOAST_ICONS.info}</span><span class="tmsg"></span>${
    undo ? `<button type="button" class="tundo">Undo</button>` : ""}
    <button type="button" class="ic tx" aria-label="dismiss">×</button>`);
  el.querySelector(".tmsg").textContent = text;
  el.querySelector(".tx").onclick = () => toastGone(el);
  const ub = el.querySelector(".tundo");
  if (ub) ub.onclick = async () => {
    if (ub.disabled) return;
    busy(ub, "Undoing");
    try{ await undo(); }finally{ toastGone(el); }
  };
  stack.append(el);
  // The oldest goes first, but not a running job's, which is followed.
  while (stack.children.length > TOAST_MAX)
    ([...stack.children].find(c => !c.classList.contains("job")) || stack.firstElementChild).remove();
  if (!noMotion()) el.animate([{opacity: 0, transform: "translateY(8px)"}, {opacity: 1, transform: "none"}],
                              {duration: 160, easing: "ease"});
  el.left = lv === "info" ? 4000 : 7000;
  toastTick(el);
  return el;
}

// Each toast's own clock, which stops while the stack is held and goes on
// with what it had left when the pointer leaves.
function toastTick(el){
  clearTimeout(el.timer);
  if (toastHeld || el.left === Infinity) return;
  el.started = Date.now();
  el.timer = setTimeout(() => toastGone(el), el.left);
}
function toastHold(on){
  toastHeld = on;
  for (const el of $("toast")?.children || []){
    if (on){ clearTimeout(el.timer); if (el.started) el.left = Math.max(1500, el.left - (Date.now() - el.started)); }
    else toastTick(el);
  }
}
function toastGone(el){
  clearTimeout(el.timer);
  if (!el.isConnected) return;
  if (noMotion()){ el.remove(); return; }
  const out = el.animate([{opacity: 1}, {opacity: 0}], {duration: 140, easing: "ease"});
  out.onfinish = out.oncancel = () => el.remove();
}

// Text put on the clipboard and said in a toast: the browser's way where it
// allows it, and a hidden field's copy where it does not (a page not served
// over TLS). Where neither copies, the toast says so in one sentence and
// never prints the text: a key or a fingerprint is not toast words.
// Every Copy on the page is this.
async function copyText(text, said){
  let ok = true;
  try{ await navigator.clipboard.writeText(text); }
  catch(e){
    const ta = document.createElement("textarea");
    ta.value = text; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
    document.body.append(ta); ta.select();
    try{ ok = document.execCommand("copy"); }catch(e2){ ok = false; }
    ta.remove();
  }
  if (ok) notify(said || "Copied");
  else notify("could not copy: this browser keeps the page from its clipboard", true);
  return ok;
}

// A job's toast: it stays while the job runs, its line the
// job's state and step as the queue reports them, read again each time the
// jobs token moves; when the job ends it takes the outcome's tone, starts
// its clock like any other, and the outcome is kept on the record as a
// job's (kind "job", with the job's id, which the Notifications page opens).
// Dismissed before then, it is still followed, so the end is still kept.
const jobToasts = new Map();     // job id -> {el, label}
// onEnd(job), when given, is called once the job is over: what pressed it
// frees itself then, rather than waiting out a window of its own.
// Why a job failed, as a toast and the record's line say it: the reason's
// first sentence, without a leading "refused: " or "ERROR: ", and no longer
// than a line or two (a node's refusal of an update
// came up as a paragraph, with which keys it takes and what its console
// can do). The whole of it is the job's own, on its row and in its log.
function toastWhy(error){
  let s = String(error || "").replace(/\s+/g, " ").trim().replace(/^(refused|error):\s*/i, "");
  const end = s.search(/[.;](\s|$)/);
  if (end > 0) s = s.slice(0, end);
  return s.length > 140 ? s.slice(0, 139).trimEnd() + "…" : s;
}
function notifyJob(id, label, onEnd){
  if (!id) return notify(label);
  const el = toastAdd(`${label}: queued`, "info");
  if (el){ el.classList.add("job"); el.left = Infinity; clearTimeout(el.timer); }
  jobToasts.set(id, {el, label, onEnd});
  logNote(`${label}: queued`, false);
  jobToastsCheck();
}
// The jobs being followed, each asked about: one check at a time (reading),
// so a token that moves twice while one is out says a job's end once and
// calls its onEnd once. A read that was not answered leaves its job
// followed, and is made again in a moment as well as when the token moves.
const JOB_TOAST_RETRY_MS = 5000;
let jobToastsTimer = null;
function jobToastsCheck(){
  clearTimeout(jobToastsTimer); jobToastsTimer = null;
  return reading("jobtoasts", async () => {
    let unanswered = false;
    for (const [id, t] of [...jobToasts]){
      const j = await getJSON(`/api/v1/jobs?id=${encodeURIComponent(id)}`);
      if (jobToasts.get(id) === t && !jobToastSaid(id, t, j)) unanswered = true;
    }
    if (unanswered && !jobToastsTimer) jobToastsTimer = setTimeout(jobToastsCheck, JOB_TOAST_RETRY_MS);
  });
}
// One followed job's toast brought up to what was read of it; false when
// the read said nothing of the job either way. A job carries an error field
// of its own (a failed one's reason), so the read is good when it names the
// job. The controller away, a proxy's answer or a read past its limit names
// none and is no end: the job is still followed. Only a job the controller
// says it has not got is let go, its toast shut and whoever waits on its end
// told.
function jobToastSaid(id, t, j){
  if (!j || j.id !== id){
    if (!/^no such job/.test(j?.error || "")) return false;
    jobToasts.delete(id);
    if (t.el?.isConnected) toastGone(t.el);
    try{ t.onEnd?.({id, state: "gone"}); }catch(e){ console.error(e); }
    return true;
  }
  const over = ["succeeded", "failed", "canceled"].includes(j.state);
  const line = over ? `${t.label}: ${j.state}${j.state === "failed" && toastWhy(j.error) ? " (" + toastWhy(j.error) + ")" : ""}`
    : `${t.label}: ${j.state === "running" && j.step ? j.step : j.state}`;
  if (t.el?.isConnected) t.el.querySelector(".tmsg").textContent = line;
  if (!over) return true;
  jobToasts.delete(id);
  try{ t.onEnd?.(j); }catch(e){ console.error(e); }
  const lv = j.state === "failed" ? "bad" : j.state === "canceled" ? "warn" : "info";
  if (t.el?.isConnected){
    t.el.className = "tst " + lv;
    drawHTML(t.el.querySelector(".tic"), TOAST_ICONS[lv]);
    t.el.left = lv === "info" ? 4000 : 7000;
    toastTick(t.el);
  }
  logNote(line, lv === "info" ? false : lv);
  keepNotice({text: line, level: lv, kind: "job", job: id});
  return true;
}

// Onto the account's record, a few at a time: a burst of toasts is one
// write. Never a toast of its own when it fails, which would be a loop.
let noticeQueue = [], noticeTimer = null;
function keepNotice(n){
  if (!state?.uid) return;
  noticeQueue.push(n);
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(async () => {
    const items = noticeQueue.splice(0);
    // A refusal is not said: the toast was, and a toast for it would be kept in turn.
    await postJSON("/api/notices", {action: "add", items});
    if (shown("notices")) loadNotices();
  }, 400);
}

// ---- what the page has said, and what is waiting on you ----------------

// A toast says a thing once, for four seconds, to whoever happened to be
// looking. That is the right deal for "saved" and the wrong one for every
// message that matters: a failure you were not at the screen for did not
// happen, as far as you can tell afterwards. So every notify() lands here as
// well and stays until it is cleared.
//
// It is a page-lifetime log, deliberately: these are things this tab said,
// and a reload is a fair line to draw under them. What is NOT from here is
// the asks: a session blocked on the phone is the server's fact, read live,
// so it leaves the list the moment it is answered or times out rather than
// sitting there as a record of a decision already made.
const NOTE_CAP = 50;
let notes = [], notesSeen = 0, bellOpen = false;
// The red things the bell has already flashed for, by identity, so a new
// one flashes it twice and a redraw of the same one does not.
// null until the first draw, which flashes nothing: a reload is
// not news.
let bellRedSeen = null;

function logNote(msg, bad){
  // `bad` is kept beside `lv` because the row's own styling and every test
  // that reads it predate the third level; lv is what the dot is chosen from.
  notes.unshift({msg: String(msg), bad: level(bad) === "bad",
                 lv: level(bad), at: Date.now()});
  if (notes.length > NOTE_CAP) notes.length = NOTE_CAP;
  drawBell();
}

// One row of what needs doing on a node, in the drawer's quiet shape: a
// title in ink, one line of what, the one thing to know before acting said
// on the row, the long part (every version, every project) folded, and the
// way there and Dismiss on the row. Out of window is red and cannot be put
// away: work there is stopped until it is updated.
function attRow(a){
  // What blocks work now stands in Active with no Dismiss:
  // drawn without its key, it leaves when it stops being
  // true.
  if (a.active && a.key) a = {...a, key: ""};
  // An environment whose workloads are stuck or short,
  // Active until it recovers or is rolled back.
  // Its way there is the repository it was last deployed from, or the
  // space's first where that one has since left it. A notebook opens by a
  // repository's name and a space's key is its own word (a space named
  // hello is kept as hello-2): either that is no repository opened a view
  // that said the name was no space and went away. With no repository
  // left to open, the row says its news and offers no way there.
  if (a.kind === "deploy"){
    const is = n => !!n && (state.projects || []).some(p => p.name === n);
    a = {...a, repo: [a.repo, ...(state.repos?.[a.space]?.members || []), a.space].find(is) || ""};
  }
  if (a.kind === "deploy") return `<div class="bnote att bad">
      <div class="bt">${esc(a.env)} in ${esc(projLabel(a.space))} is not healthy</div>
      <div class="bsum">${esc(a.why)}</div>
      <div class="bfoot"><span>until it recovers or is rolled back · ${esc(ago(a.at))}</span>
        ${a.repo ? `<span class="acts"><a href="#" data-bkube="${esc(a.repo)}">Kubernetes view</a></span>` : ""}</div></div>`;
  if (a.kind === "toolchain" || a.kind === "agents"){
    const keys = a.tools.map(t => t.key).filter(Boolean).join(" ");
    // The sessions running there now that an update ends, said for each
    // coding agent whose own they are, not the projects bound to the node.
    const ends = a.tools.filter(t => t.sessions > 0);
    const cc = ends.length > 0;
    const n = a.tools.length;
    // A coding agent's update and a toolchain's are each a row of their own,
    // both opening the Library on the node, where Update is.
    const ag = a.kind === "agents";
    const where = "Library";
    return `<div class="bnote att">
      <div class="bt">${n} ${ag ? "coding agent" : "toolchain"} update${n === 1 ? "" : "s"} on ${esc(a.node)}</div>
      <div class="bsum">${a.tools.map(t => esc(t.label)).join(", ")}</div>
      ${cc ? `<div class="bwarn">Updating ends the sessions running there: ${ends.map(t => `${esc(t.label)} ${t.sessions}`).join(", ")}</div>` : ""}
      <details class="bdetail chev"${sectAttr((ag ? "bell:ag:" : "bell:tc:") + a.id)}><summary>versions${cc ? " and sessions" : ""}</summary><pre>${
        a.tools.map(t => `${esc(t.label)}: ${esc(t.from || "?")} → ${t.to === "newer" ? "a newer version" : esc(t.to)}`).join("\n")}${
        cc ? `\n\nsessions there: ${[...new Set(ends.flatMap(t => t.projects || []))].map(esc).join(", ")}` : ""}</pre></details>
      <div class="bfoot"><span>in the ${where}</span>
        <span class="acts">${keys ? `<a href="#" data-bdismiss="${esc(keys)}">Dismiss</a>` : ""}
          <a href="#" ${ag ? "data-bag" : "data-btc"}="${esc(a.id)}">${where}</a></span></div></div>`;
  }
  // A session the controller's outage held: it was told to write
  // where it was and stop; Resume tells it to pick up from that note.
  if (a.kind === "held"){
    return `<div class="bnote att warn">
      <div class="bt">A session in ${esc(projLabel(a.project))} stopped for the update</div>
      <div class="bsum">${esc(a.who ? `${a.who}'s` : "A")} ${esc(a.said || "coding agent")} session on ${esc(a.node)}, held ${a.since ? esc(ago(a.since)) : "while AerieOS was away"}</div>
      <div class="bfoot"><span>it left a note of where it was</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          <a href="#" data-bheld="${esc(a.node_id)}" data-session="${esc(a.session)}" data-project="${esc(a.project)}" data-agent="${esc(a.agent || "")}" data-slot="${esc(String(a.slot || 1))}" data-target="${esc(a.target || a.session)}">Resume</a></span></div></div>`;
  }
  // A session working with no word from its hooks: its gate and
  // what AerieOS refuses are not running there. Starting it again brings
  // them back, which is the space's Manage agent.
  if (a.kind === "unguarded"){
    return `<div class="bnote att bad">
      <div class="bt">A session in ${esc(projLabel(a.project))} is working without its guards</div>
      <div class="bsum">${esc(a.who ? `${a.who}'s` : "A")} ${esc(a.agent || "coding agent")} session on ${esc(a.node)} worked a turn${a.since ? `, ${esc(ago(a.since))},` : ""} with nothing heard from its hooks: nothing AerieOS refuses is refused there</div>
      <div class="bfoot"><span>Restart it under Manage agent</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          <a href="#" data-bspace="${esc(a.project)}">Open the space</a></span></div></div>`;
  }
  // A copy or move that did not happen: the reason, which used to sit on
  // the container's row for ever, here where it can be put away.
  if (a.kind === "relocate"){
    return `<div class="bnote att bad">
      <div class="bt">Copying or moving ${esc(a.name)} did not happen</div>
      <div class="bsum">${esc(a.why)}</div>
      <div class="bfoot"><span>${a.at ? esc(ago(a.at)) : "on the Containers page"}</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          <a href="#" data-bdocker="${esc(a.node_id)}">Containers page</a></span></div></div>`;
  }
  // A release's APK signed on its project's node: what would stop it, said
  // before the release in amber, and a signing that failed after one in red.
  // `sealing`: the APK is signed, and the workflow that signs the release's
  // list of files could not be started; the row says what to do.
  if (a.kind === "release-sign"){
    return `<div class="bnote att${a.bad ? " bad" : ""}">
      <div class="bt">${a.sealing ? `${esc(a.tag)}'s list of files in ${esc(projLabel(a.project))} is not signed`
        : a.bad ? `${esc(a.tag)}'s APK in ${esc(projLabel(a.project))} is not signed`
        : `${esc(projLabel(a.project))}'s next release cannot be signed`}</div>
      <div class="bsum">${esc(a.why)}</div>
      <div class="bfoot"><span>${a.bad ? (a.at ? esc(ago(a.at)) : "after the release") : "before its release"}</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          <a href="#" data-bsign="${esc(a.project)}">Signing view</a></span></div></div>`;
  }
  // A release short of a file its project lists in .release-files:
  // each file and why, and the release's page.
  if (a.kind === "release-files"){
    const n = (a.files || []).length;
    return `<div class="bnote att bad">
      <div class="bt">${esc(a.tag)} of ${esc(projLabel(a.project))} is missing ${n ? `${n} file${n === 1 ? "" : "s"}` : "its files"}</div>
      <div class="bsum">${esc(a.why)}</div>
      <div class="bfoot"><span>${a.at ? esc(ago(a.at)) : "after the release"}</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          ${/^https?:\/\//i.test(a.url || "")   // the forge's own answer, a web address or no link
            ? `<a href="${esc(a.url)}" target="_blank" rel="noopener">The release</a>` : ""}</span></div></div>`;
  }
  // A project whose git access was linked to an account's token, gone with
  // that account's key store: its settings, to give it another.
  if (a.kind === "git-unlinked"){
    return `<div class="bnote att bad">
      <div class="bt">${esc(projLabel(a.project))} has no git access</div>
      <div class="bsum">${esc(a.why)}</div>
      <div class="bfoot"><span>${a.at ? esc(ago(a.at)) : ""}</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          <a href="#" data-bprojset="${esc(a.project)}">Its settings</a></span></div></div>`;
  }
  // An empty project an older release left beside the one its repository went
  // into: Delete it from here, asked first as the card's Delete asks.
  if (a.kind === "project-leftover"){
    return `<div class="bnote att">
      <div class="bt">${esc(projLabel(a.project))} can be deleted</div>
      <div class="bsum">${esc(a.why)}</div>
      <div class="bfoot"><span>on the Spaces page</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          <a href="#" data-bleftover="${esc(a.project)}">Delete it</a></span></div></div>`;
  }
  // A scheduled script: a run that failed, could not be queued, or
  // was skipped because the one before it was still going; its log where
  // there is one, else the Schedules page.
  if (a.kind === "schedule"){
    return `<div class="bnote att${a.bad ? " bad" : ""}">
      <div class="bt">${esc(a.name || "A schedule")}: ${a.bad ? "its run did not work" : "a run was skipped"}</div>
      <div class="bsum">${esc(a.why)}</div>
      <div class="bfoot"><span>${a.at ? esc(ago(a.at)) : "on the Schedules page"}</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          ${a.job ? `<a href="#" data-bschedjob="${esc(a.job)}">Its log</a>`
            // A space's own is on its space's Docker view, which whoever works there reads.
            : a.project ? `<a href="#" data-bschedspace="${esc(a.project)}">Its space</a>` : `<a href="#" data-bsched>Schedules page</a>`}</span></div></div>`;
  }
  // A container whose registry image moved: one note per node, to
  // the Docker tab on that node, where Update is on each row.
  if (a.kind === "image"){
    const n = a.containers.length;
    return `<div class="bnote att">
      <div class="bt">${n} container update${n === 1 ? "" : "s"} on ${esc(a.node)}</div>
      <div class="bsum">${a.containers.map(c => `${esc(c.name)} (${c.images.map(esc).join(", ")})`).join(", ")}</div>
      <div class="bfoot"><span>on its Containers page</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          <a href="#" data-bdocker="${esc(a.id)}">Containers page</a></span></div></div>`;
  }
  // A node short of disk or memory: what is short and how much is
  // left, to that node's Storage page, which says what is taking the room.
  if (a.kind === "room"){
    const parts = [...(a.short || []).map(x => x.used_pct != null ? `${x.what} has been ${x.used_pct}% used for ten minutes`
                                                                  : `${x.what} has ${x.free_gb} GB free of ${x.total_gb} GB`),
                   ...(a.mem != null ? [`its memory has been ${a.mem}% used for ten minutes`] : [])];
    return `<div class="bnote att warn">
      <div class="bt">${esc(a.node)} is running short of room</div>
      <div class="bsum">${parts.map(esc).join("; ")}</div>
      <div class="bfoot"><span>${(a.short || []).length ? `a disk keeps ${esc(String(a.floor_gb))} GB free, or a tenth of a small one` : "before it starts killing processes"}</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          <a href="#" data-bstorage="${esc(a.id)}">Storage page</a></span></div></div>`;
  }
  // No second factor on this account yet: a standing notice, put
  // away for the day at most, its Set up opening Profile's section.
  if (a.kind === "two-factor"){
    return `<div class="bnote att${a.required ? " warn" : ""}">
      <div class="bt">${a.required ? "A role of yours requires two-factor sign-in" : "Turn on two-factor sign-in"}</div>
      <div class="bsum">an authenticator app or a passkey, so a password alone cannot sign in as you</div>
      <div class="bfoot"><span>until you add one</span>
        <span class="acts">${a.key && !a.required ? `<a href="#" data-bdismiss="${esc(a.key)}">Not today</a>` : ""}
          <a href="#" data-b2fa="1">Set up</a></span></div></div>`;
  }
  // An account's coding-agent sign-in opened on a node by something that was
  // neither that account nor the agent: root, most likely. A
  // sign-out here deletes this copy, not one already taken, so the row says
  // to treat it as copied and end it at the provider.
  if (a.kind === "token-read"){
    const file = (a.path || "").split("/").slice(-2).join("/");
    return `<div class="bnote att bad">
      <div class="bt">A sign-in on ${esc(a.node)} was read</div>
      <div class="bsum">${esc(a.comm || "a process")} (pid ${esc(String(a.pid))}, uid ${esc(String(a.uid))}) opened ${
        esc(a.who ? `${a.who}'s` : a.account ? `${a.account}'s` : "an account's")} ${esc(file)}${
        a.count > 1 ? `; ${esc(String(a.count - 1))} more this week` : ""}</div>
      <div class="bfoot"><span>${esc(ago(a.at))}; treat it as copied and end it at the provider</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          <a href="#" data-bag="${esc(a.id)}">Library</a></span></div></div>`;
  }
  // A node whose agent is turned away: it is running and asking, and
  // the controller will not take its credential, so it is quiet for good.
  if (a.kind === "node-refused"){
    return `<div class="bnote att bad">
      <div class="bt">${esc(a.node)}'s agent is turned away</div>
      <div class="bsum">it is running and asking, and the controller refuses it (${esc(a.why || "its credential")}) since ${esc(ago(a.since))}: enroll it again from the Nodes page (Enroll script, run on that machine)</div>
      <div class="bfoot"><span>${esc(ago(a.at))}</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          <a href="#" data-bnode="${esc(a.id)}" data-bwhat="node">Nodes page</a></span></div></div>`;
  }
  // A node's retired token presented again after its grace: a
  // copy of its credential is in use somewhere, and its tokens are revoked.
  if (a.kind === "token-reuse"){
    return `<div class="bnote att bad">
      <div class="bt">${esc(a.node)} looks like a restored or copied machine</div>
      <div class="bsum">it presented a token it had already replaced, so every token of it is revoked: Enroll script on its row if you restored it, and treat its disk as copied if you did not</div>
      <div class="bfoot"><span>${esc(ago(a.at))}</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          <a href="#" data-bnode="${esc(a.id)}" data-bwhat="node">Nodes page</a></span></div></div>`;
  }
  // A certificate from Let's Encrypt: came, or could not; the nginx
  // page on that node says the rest.
  if (a.kind === "acme"){
    return `<div class="bnote att${a.bad ? " bad" : ""}">
      <div class="bt">${a.bad ? `no certificate for ${esc(a.host)} on ${esc(a.node)}` : `a certificate for ${esc(a.host)} on ${esc(a.node)}`}</div>
      <div class="bsum">${esc(a.why)}</div>
      <div class="bfoot"><span>${a.at ? esc(ago(a.at)) : ""}</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          <a href="#" data-bnginx="${esc(a.nid)}">nginx page</a></span></div></div>`;
  }
  // A scanner run that failed on a node, or a node behind the newest
  // scanner versions: to the Scanners page.
  if (a.kind === "scan"){
    return `<div class="bnote att${a.what === "failed" ? " bad" : ""}">
      <div class="bt">${a.what === "failed" ? `Scan failed on ${esc(a.node)}` : `Scanner update on ${esc(a.node)}`}</div>
      <div class="bsum">${a.what === "failed" ? esc(a.said) : `${esc(a.said)} ${/,/.test(a.said) ? "are" : "is"} out`}</div>
      <div class="bfoot"><span>on the Scanners page</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          ${a.job ? `<a href="#" data-bschedjob="${esc(a.job)}">Its log</a>` : ""}
          <a href="#" data-bscanners="1">Scanners page</a></span></div></div>`;
  }
  // The controller's own machine's storage (R164 step 3): a disk SMART
  // calls failing, a hot disk, a pool not online, an array slot gone;
  // each to the Storage page, where Replace and the rest are.
  if (a.kind === "disk"){
    // Two of these act on This machine (the operator, 8 Nov): an adopted
    // array not yet taken over (Take the array over, under Adopted disks)
    // and a stick's own partition filling (a system pool, under Pool and
    // spaces); the rest on the Storage page.
    const machine = {untaken: "adopted", stick: "stick"}[a.what];
    const until = a.what === "untaken" ? "until the array is taken over, or released" : a.what === "stick" ? "until the stick has room again"
      : a.what === "root" ? "until the slot is written again and booted" : a.bad ? "until it is replaced or back" : "until it cools";
    return `<div class="bnote att${a.bad ? " bad" : a.what === "untaken" || a.what === "stick" ? " warn" : ""}">
      <div class="bt">${esc({failing: "A disk is failing", hot: "A disk runs hot", pool: "A pool is not online", array: "An array disk is gone",
                             untaken: "The array has no parity yet", stick: "The stick is running out of room",
                             root: "The system's own root is damaged"}[a.what] || "Storage")} on ${esc(a.node)}</div>
      <div class="bsum">${esc(a.said)}</div>
      <div class="bfoot"><span>${until}</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          ${machine ? `<a href="#" data-bmachine="${machine}">Nodes page</a>` : a.what === "root" ? `<a href="#" data-bmachine="updates">This controller</a>`
            : `<a href="#" data-bstorage="${esc(a.id)}">Storage page</a>`}</span></div></div>`;
  }
  // The controller's own machine's power (R164 step 3): on its UPS
  // battery, the battery low or to be replaced, the UPS silent; and its
  // own packages: security updates waiting, a restart they need. To This
  // machine, where the Power section and Updates are.
  // A pack the vetted catalog withdrew, which this install holds (R169
  // step 2): to the Installed page, where Remove is.
  if (a.kind === "pack"){
    return `<div class="bnote att bad">
      <div class="bt">${a.unfit ? `${esc(a.name)} is switched off` : `The catalog withdrew ${esc(a.name)}`}</div>
      <div class="bsum">${esc(a.said)}</div>
      <div class="bfoot"><span>until it is removed</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          <a href="#" data-btoolchains="1">Installed page</a></span></div></div>`;
  }
  // A backup of the own machine that failed, or went stale (R162 step 5): to the Storage page.
  if (a.kind === "backup"){
    return `<div class="bnote att${a.bad ? " bad" : ""}">
      <div class="bt">${a.what === "failed" ? "A backup failed" : "A backup is overdue"} on ${esc(a.node)}</div>
      <div class="bsum">${esc(a.said)}</div>
      <div class="bfoot"><span>${a.what === "failed" ? "until the next run succeeds" : "until it runs"}</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          <a href="#" data-bstorage="${esc(a.id)}">Storage page</a></span></div></div>`;
  }
  if (a.kind === "power" || a.kind === "host"){
    const title = {battery: "On the UPS battery", low: "The UPS battery is low", replace: "The UPS battery needs replacing", silent: "The UPS does not answer",
                   security: "Security updates waiting", reboot: "A restart is needed"}[a.what] || "This controller";
    // To the machine the row is about. A node's packages are said on its
    // own page, under Health, and its restart is under Restart and shut
    // down there; the controller's own machine's updates are This
    // controller's, with its release. Every such row said This controller
    // and led there, whichever machine it named: on an install in a
    // container, to a page that says it is no page of this install's.
    // The section alone is said: the press beside it is named for the
    // machine, and the two fit one line on a phone.
    const own = a.kind === "power" || a.own === true;
    const where = a.kind === "power" ? "until the power is back"
      : a.what === "reboot" ? "under Restart and shut down"
      : own ? "under This controller's Updates" : "under Health";
    const go = a.kind === "power" ? `<a href="#" data-bmachine="power">Nodes page</a>`
      : a.what === "reboot" ? `<a href="#" data-bnode="${esc(a.id)}" data-bwhat="onoff">${esc(a.node)}</a>`
      : own ? `<a href="#" data-bmachine="updates">This controller</a>`
      : `<a href="#" data-bnode="${esc(a.id)}" data-bwhat="health">${esc(a.node)}</a>`;
    return `<div class="bnote att${a.bad ? " bad" : ""}">
      <div class="bt">${esc(title)} on ${esc(a.node)}</div>
      <div class="bsum">${esc(a.said)}</div>
      <div class="bfoot"><span>${where}</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          ${go}</span></div></div>`;
  }
  // A move's landing cut midway (B622): what is where, and the press that
  // finishes it, under Controller settings.
  if (a.kind === "move"){
    return `<div class="bnote att bad">
      <div class="bt">A move's landing was cut midway</div>
      <div class="bsum">${esc(a.why)}</div>
      <div class="bfoot"><span>until the same bundle lands again</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          <a href="#" data-bsettings="move">Controller settings</a></span></div></div>`;
  }
  // An update this install took and went back from: which release did not
  // come up and what runs now, in the server's one sentence, to the Updates
  // section where trying it again is a person's press.
  if (a.kind === "update-back"){
    return `<div class="bnote att">
      <div class="bt">${a.version ? `AerieOS ${esc(a.version)} did not come up` : "An update did not come up"}</div>
      <div class="bsum">${esc(a.said)}</div>
      <div class="bfoot"><span>not tried again by itself</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          <a href="#" data-bmachine="updates">This controller</a></span></div></div>`;
  }
  // A newer AerieOS release, on a controller installed bare metal: what
  // Update does there, the image into the other slot on an AerieOS machine
  // and the installer's release anywhere else, and the page whose Updates
  // section holds the same press (controllerUpdate).
  // Written to an AerieOS machine's other slot already, the same release is
  // a restart to press, on the page whose Updates section holds it.
  if (a.kind === "release" && a.waits){
    return `<div class="bnote att">
      <div class="bt">A restart finishes the update to AerieOS ${esc(a.to)}</div>
      <div class="bsum">it is written to the slot not in use and boots next; this machine runs ${esc(a.from || "an unstamped build")} until it restarts</div>
      <div class="bfoot"><span>under This controller's Updates</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          <a href="#" data-bmachine="updates">This controller</a></span></div></div>`;
  }
  if (a.kind === "release"){
    return `<div class="bnote att">
      <div class="bt">AerieOS ${esc(a.to)} is out</div>
      <div class="bsum">${onOsImage()
        ? `this machine runs ${esc(a.from || "an unstamped build")}; Update writes the image to the slot not in use, and a restart finishes it`
        : `this install runs ${esc(a.from || "an unstamped build")}; Update fetches the release, checks it and restarts the controller on it, and goes back by itself if it does not answer`}</div>
      <div class="bfoot"><span>under ${updatesOnMachine() ? "This controller's Updates" : "Controller settings"}</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          <a href="#" data-brelease="${esc(a.id)}">Update</a></span></div></div>`;
  }
  // The registry serving another image under this build's version than its
  // signed release names (R290 step 3), on the container edition: a person
  // pulls by the digest the release names, as the install guide says.
  if (a.kind === "image-signed"){
    return `<div class="bnote att">
      <div class="bt">The registry's AerieOS ${esc(a.version)} is not its signed image</div>
      <div class="bsum">the image served under that version is not the one its release signed: pull the release's own by its digest</div>
      <div class="bfoot"><span>in the install guide</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          <a href="#/help/install" data-bhelp="install">How to check</a></span></div></div>`;
  }
  // A node's nginx behind the newest line (R192): its own note, to the
  // nginx tab on that node, where Update is.
  if (a.kind === "nginx"){
    return `<div class="bnote att">
      <div class="bt">nginx update on ${esc(a.node)}</div>
      <div class="bsum">${a.rebuild ? `runs ${esc(a.from)}; a newer build of that tag is out`
        : `runs ${esc(a.from)} and ${esc(a.to)} is out`}</div>
      <div class="bfoot"><span>on its nginx page</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          <a href="#" data-bnginx="${esc(a.id)}">nginx page</a></span></div></div>`;
  }
  // A node that refused this controller's bundle (R267 step 6): it pinned
  // a release key and the files it was sent are not ones a key it trusts
  // signed. In the note's own voice, as a node held for a signed build is:
  // nobody chose it, and its terminals and jobs go on with the aerie it
  // had. One phrase for what was wrong, and nothing of the keys that node
  // takes: its log says the rest (the operator, 20 Nov).
  if (a.kind === "bundle-refused"){
    return `<div class="bnote att">
      <div class="bt">${esc(a.node)} refused this controller's bundle</div>
      <div class="bsum">${esc(a.why || "it is not signed by a key that node trusts")}</div>
      <div class="bfoot"><span>its terminals and jobs run the aerie it had</span>
        <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
          <a href="#" data-bnode="${esc(a.id)}" data-bwhat="sessions">Nodes page</a></span></div></div>`;
  }
  // A node from a newer window than this controller's (one gone back to an
  // older image) is held as one from an older is, and said as newer: an
  // update would send it back, which a node that pinned a key refuses.
  // One that trusts another key than this build is signed under (a.way)
  // says so with the way out, whatever its last update said, and is not
  // said to wait for a signed build: the build is signed.
  return `<div class="bnote att${a.window ? " bad" : ""}">
    <div class="bt">${a.window ? `${esc(a.node)}'s agent is out of window` : `Agent update on ${esc(a.node)}`}</div>
    <div class="bsum">runs agent ${esc(a.from)}${a.newer ? ", newer than" : " and"} this controller ships ${esc(a.to)}${a.window
      ? `: ${a.projects.length ? `${a.projects.length} space${a.projects.length === 1 ? "" : "s"} cannot build, test or use the emulator there`
                               : "nothing works there"} until ${a.newer ? "the two agree" : "it is updated"}` : ""}</div>
    ${a.window && a.projects.length ? `<details class="bdetail chev"${sectAttr("bell:agent:" + a.id)}><summary>spaces</summary><pre>${
      a.projects.map(p => esc(projLabel(p))).join(", ")}</pre></details>` : ""}
    ${a.back ? `<div class="bsum bad">it took the update and went back to the agent it had: it ${esc(a.back)}</div>` : ""}
    ${a.failed && !a.back ? `<div class="bsum bad">its last update failed: ${esc(a.failed)}</div>` : ""}
    ${a.way ? `<div class="bsum">${esc(a.held)}; ${esc(a.way)}</div>`
      : a.held && !a.failed && !a.back ? `<div class="bsum">${esc(a.held)}</div>` : ""}
    <div class="bfoot"><span>${a.window ? "work on it is stopped"
      : a.way ? "not sent by itself: that node would refuse it"
      : a.paused ? `no update is sent while it is ${esc(a.paused)}`
      : a.back ? "not sent again by itself: Update agent there tries it again"
      : a.held ? (a.older ? "not sent by itself: that node keeps the newer agent it runs" : "not sent by itself: it waits for a signed build")
      : a.auto ? (a.failed ? "tried again once the node is idle, or press Update agent there" : "updates itself once the node is idle")
      : "on the Nodes page"}</span>
      <span class="acts">${a.key ? `<a href="#" data-bdismiss="${esc(a.key)}">Dismiss</a>` : ""}
        <a href="#" data-bnode="${esc(a.id)}" data-bwhat="agent">Nodes page</a></span></div></div>`;
}

// What needs doing that is not a question, as rows: the bell's "Needs
// attention" group and Home's Attention card (R218 step 5) draw the same
// ones. From the poll, never stored here, so a row leaves the moment it
// stops being true.
// A row put away and not yet answered is left out of each drawing of them,
// the poll's included (goNow: Dismiss takes its row away on the press, the
// operator 22 Nov). Its keys are held as its markup has them, escaped.
// ...and what they held is counted at once with what the server says was
// put away (bellHidden), so the line that says so moves with the press and
// not a moment after the row it counts had gone (the operator, 23 Nov:
// Dismiss skipped). Counted only while the server still lists the row: its
// next read leaves the row out and counts it itself.
let bellGoingKeys = 0;
function bellLeft(rows){
  let n = 0;
  const kept = rows.filter(h => {
    const m = /data-bdismiss="([^"]*)"/.exec(h);
    const keys = m ? m[1].split(" ") : [];
    if (!m || !keys.every(k => going("bell:" + k))) return true;
    n += keys.length;
    return false;
  });
  bellGoingKeys = n;
  return kept;
}
// How many updates are put away: the server's count and the ones on their
// way to it. needsRows() is read first, which counts the second.
function bellHidden(){
  return (state?.bell_hidden || 0) + bellGoingKeys;
}
// `which`: "active" for what blocks work now (bellseen.active: the bell's
// Active section, no Dismiss), "earlier" for the rest (each with its
// Dismiss), every row otherwise (Home's Attention).
function needsRows(which = ""){
  const pick = on => which === "" || (which === "active") === !!on;
  const att = (state?.attention || []).filter(a => pick(a.active)),
        ciRed = (state?.ci_red || []).filter(c => pick(c.active)),
        syncC = pick(true) ? state?.sync_conflicts || [] : [];
  const tf = state?.two_factor_due && pick(state.two_factor_due.required) ? [state.two_factor_due] : [];
  // What needs doing but is not a question: a node behind, a red CI run, a
  // file changed in two places. One quiet shape (attRow): a title, one line
  // of what, the action on the row, the long part folded (the operator,
  // 10 Oct: the amber wall of versions and project names).
  return bellLeft([
    // ...and the nodes. Out of window is red and names the projects it
    // stops; behind is amber and waits for a press on the Nodes tab.
    // A window move holds every project at once, so several of these is the
    // normal case after a minor bump and one row per project was six rows
    // saying one thing. Collapsed into one, with one press behind it (B93).
    ...att.map(attRow),
    // This account's own notice to add a second factor (R127), after what
    // stopped or what a node needs, which a person is waiting on.
    ...tf.map(attRow),
    ...ciRed.map(c => `<div class="bnote att bad">
        <div class="bt">CI failing in ${esc(projLabel(c.project))}</div>
        <div class="bsum">${esc(c.text)}</div>
        <div class="bfoot"><span>until the check passes again</span>
          <span class="acts">${c.key && !c.active ? `<a href="#" data-bdismiss="${esc(c.key)}">Dismiss</a>` : ""}
            ${c.url ? `<a href="${esc(c.url)}" target="_blank" rel="noopener">On GitHub</a>` : ""}
            <a href="#" data-bci="${esc(c.project)}">Git view</a></span></div></div>`),
    ...syncC.map(c => `<div class="bnote att">
        <div class="bt">Changed in two places: ${esc(projLabel(c.project))}</div>
        <div class="bsum">${esc(c.path)} was changed on ${esc(c.node)} after another copy had changed it; that version is kept as ${esc(c.kept_as)}</div>
        <div class="bfoot"><span>until that copy is deleted · ${esc(ago(c.at))}</span></div></div>`),
  ]);
}

// What an ask is, in one line: the machine and that it is root there, the
// project and the verb, a container and its node. The bell's row and the
// Notifications page's both lead with it.
// An ask that ended: under Earlier, plain where a waiting one is
// gold, saying how it went and when, with nothing left to press.
function askEnded(a){
  const how = a.state === "denied" ? "denied"
    : a.state === "expired" ? "expired: nobody answered in time"
    : a.state === "running" ? "approved, running"
    : a.code ? `approved; it failed (exit ${a.code})` : "approved";
  return `<div class="bnote asked">
      <div class="btag">${askTag(a).replace(/: needs your answer$/, "")}</div>
      <div class="bwhy">${esc(a.why)}</div>
      <div class="bfoot"><span>${esc(how)}${a.ended ? ` · ${esc(ago(a.ended))}` : ""}</span></div></div>`;
}
function askTag(a){
  return (
          a.kind === "root" ? `root on ${esc(a.node_name)}: needs your answer`
          : a.kind === "rebuild" ? `${esc(askVerb(a))} in ${esc(a.project ? projLabel(a.project) : "a project")}: needs your answer`
          : a.kind === "container" ? `container ${esc(a.name || "")} on ${esc(a.node_name || "the default node")}: needs your answer`
          : a.kind === "sign" ? `sign a build of ${esc(a.project ? projLabel(a.project) : "a project")}: needs your answer`
          : a.kind === "sign-key" ? `a signing key change in ${esc(a.project ? projLabel(a.project) : "a project")}: needs your answer`
          : a.kind === "release" ? `release ${esc(a.project ? projLabel(a.project) : "a project")} ${esc(a.tag || "")}: needs your answer`
          : a.kind === "release-edit" ? `edit the ${esc(a.tag || "")} release of ${esc(a.project ? projLabel(a.project) : "a project")}: needs your answer`
          : a.kind === "release-sign" ? `sign the release APKs of ${esc(a.project ? projLabel(a.project) : "a project")} again: needs your answer`
          : a.kind === "release-remove" ? `remove files from the ${esc(a.tag || "")} release of ${esc(a.project ? projLabel(a.project) : "a project")}: needs your answer`
          : a.kind === "release-withdraw" ? `withdraw the ${esc(a.tag || "")} release of ${esc(a.project ? projLabel(a.project) : "a project")} and its tag: needs your answer`
          // A session's suites on its space's test node, a job outside its view.
          : a.kind === "tests" ? `run the tests of ${esc(a.project ? projLabel(a.project) : "a space")} on ${esc(a.node_name || "its test node")}: needs your answer`
          : a.kind === "push" ? `a push from ${esc(a.project ? projLabel(a.project) : "a project")} looks sensitive: needs your answer`
          // A tool a session asked for (aerie tool install): which one, and
          // the node Approve installs it on.
          : a.kind === "pack" ? `install ${esc(a.name || "a tool")} on ${esc(a.node_name || "its node")}: needs your answer`
          // A schedule a session asked for (aerie schedule add): when it
          // would run, what each run does, and where.
          : a.kind === "schedule" ? `${esc(a.words || "a schedule")}, ${esc(a.said || "an action")} in ${esc(a.project ? projLabel(a.project) : "a space")}${
              a.node_name ? ` on ${esc(a.node_name)}` : ""}: needs your answer`
          // A VM a session asked for, or one thing done to one: which is the
          // command under this line.
          : a.kind === "vm" ? `a VM in ${esc(a.project ? projLabel(a.project) : "a space")}: needs your answer`
          // A deploy to one of the space's Kubernetes environments, or its
          // roll back. Both had no words here: the row read "needs your
          // answer" and nothing else, over a command said to be adb's.
          : a.kind === "deploy" ? `${(a.cmd || [])[1] === "rollback" ? "roll back" : "deploy to"} ${esc(a.env || "an environment")} in ${
              esc(a.project ? projLabel(a.project) : "a space")}${a.production ? ", production" : ""}: needs your answer`
          : a.kind === "phone" || !a.kind ? `the phone on ${esc(a.node_name || "a node")}: needs your answer`
          : "needs your answer");
}

// The command an ask would run, with the prompt it runs at: root's #,
// aerie's verbs, adb's for a phone. The companion app's askCommand says the
// same of the same kinds.
function askCmd(a){
  const pre = a.kind === "root" ? "# " : a.kind === "tests" ? "$ "
    : ["rebuild", "container", "sign", "sign-key", "release", "release-edit", "release-remove", "release-withdraw", "release-sign", "push", "pack", "vm", "schedule", "deploy"].includes(a.kind) ? "aerie " : "adb ";
  return pre + esc((a.cmd || []).join(" "));
}

// How long an ask has left to be answered, said the same everywhere it is
// shown (consistency batch J: five copies of the sum).
function askLeft(a){
  return a.left > 60 ? `${Math.floor(a.left / 60)} min left to answer` : `${a.left}s left to answer`;
}
// Whose session asks, the project by its label.
function askWho(a){
  return a.asker ? `${a.asker}'s session in ${a.project ? projLabel(a.project) : "a project"}` : a.project ? projLabel(a.project) : "a session";
}
// The answers to an ask, in one order and one word on every page: Deny,
// then, for a phone's commands that come one after another, Approve for
// this session, then Approve as the primary, last, as an inline ask's verb
// is. Pages said Allow or Approve, put Approve first or last, and one drew
// Deny as destructive. `deny`, `allow` and `session` are the page's own
// data keys, which its wiring reads.
function askActs(a, {deny, allow, session = "data-session"}){
  const many = a.kind === "phone";
  return `<button type="button" ${deny}="${a.id}">Deny</button>${many ? `
    <button type="button" ${allow}="${a.id}" ${session}="1"
      title="this one, and the rest this session sends to the phone, without asking">Approve for this session</button>` : ""}
    <button type="button" class="primary" ${allow}="${a.id}">Approve</button>`;
}

// An ask's long part, whole (the-dashboard/notifications): what it is, said
// as what approving okays, the thing itself, and what it is called once
// okayed, for the record. ["", "", ""] where an ask has none.
function askLong(a){
  return a.kind === "push" ? ["the flagged lines, which approving okays until they change", a.detail, "the flagged lines"]
    : a.kind === "container" ? ["the compose file" + (a.env_keys?.length ? `, and an env file setting ${a.env_keys.join(", ")}` : ""), a.detail, "the compose file"]
    : a.kind === "release-edit" ? ["the new notes", a.detail, "the new notes"] : ["", "", ""];
}

// An answer to an ask, from the bell or the Notifications page, and onto
// the account's record (kind "ask"): which ask, and what was said to it;
// approved, with what it okayed, to read again in History.
// A denied ask's lines are not kept: they went nowhere.
function askAnswer(id, allow, session = false){
  const a = (ph?.asks || []).find(x => x.id === id);
  if (allow){ phBusy = "running it"; readMoved("phone"); drawPanes(); }
  phFetch(allow ? {action: "allow", id, session} : {action: "deny", id});
  if (a){
    const plain = document.createElement("i");
    drawHTML(plain, askTag(a).replace(/: needs your answer$/, ""));
    const [, body, okayed] = askLong(a);
    keepNotice({text: `${allow ? (session ? "Approved for the session" : "Approved") : "Denied"}: ${plain.textContent}${
      (a.cmd || []).length ? ` (${a.cmd.join(" ")})` : ""}`, level: allow ? "info" : "warn", kind: "ask",
      ...(allow && body ? {what: okayed, detail: body} : {})});
  }
}

function drawBell(){
  const bell = $("bBell"), panel = $("bellPanel");
  if (!bell) return;
  const asks = ph?.asks || [];
  // Invitations to a project waiting on this account (membership.py): its
  // own answer, Accept or Decline, from the poll like the rest.
  const invites = state?.invites || [];
  // What sessions have waiting for approval, per project (roadmap #27):
  // the server's fact like an ask, so it leaves the moment it is answered.
  const waiting = (state?.projects || []).filter(p => p.pending > 0);
  // Claude sessions sitting on Claude Code's own permission prompt,
  // which only their terminal can answer: the row opens it.
  // This account's own: the owner's bare-named session on a shared project
  // is in a member's list too, and is not asking that member.
  const asking = (state?.sessions || []).filter(s => s.claude?.state === "asking"
    && (!state?.tmux_prefix || s.name.startsWith(state.tmux_prefix)));
  // What the nodes need: an agent behind, or from another window. From the
  // poll, never stored here, so a row leaves the moment it stops being true.
  const att = state?.attention || [];
  // A project whose main branch's newest CI run failed: from the
  // poll, so it leaves when a run passes.
  const ciRed = state?.ci_red || [];
  // A file changed on two synced copies at once: listed until the
  // copy kept beside it is deleted.
  const syncC = state?.sync_conflicts || [];
  const unread = Math.max(0, notes.length - notesSeen);
  // The WORST of what is unread, not the newest. notes are unshifted, so the
  // first `unread` of them are the new ones. A failure followed by three
  // "saved"s is still a failure nobody has looked at.
  const fresh = notes.slice(0, unread);
  const worst = fresh.some(n => n.lv === "bad") ? "bad"
              : fresh.some(n => n.lv === "warn") ? "warn"
              : fresh.length ? "info" : "";
  const dot = bell.querySelector(".dot");
  const pendingOn = asks.length + waiting.length + invites.length + asking.length;
  const attOn = att.some(a => a.window || a.kind === "relocate" || a.bad) || ciRed.length ? "bad" : att.length + syncC.length ? "warn" : "";
  // Something new gone wrong: the bell flashes red twice and settles to the
  // red dot, unlike an ask's amber, which keeps on until it is answered.
  const red = new Set([
    ...fresh.filter(n => n.lv === "bad").map(n => "note:" + n.at + ":" + n.msg),
    ...att.filter(a => a.window || a.kind === "relocate" || a.bad).map(a => "att:" + (a.key || a.id + "@" + (a.at || a.to || ""))),
    ...ciRed.map(c => "ci:" + JSON.stringify(c))]);
  if (bellRedSeen !== null && [...red].some(k => !bellRedSeen.has(k)) && !noMotion()){
    bell.classList.remove("flash");
    void bell.offsetWidth;            // restart it when it is already running
    bell.classList.add("flash");
    // Off again when done, or it would sit over an ask's amber later.
    bell.addEventListener("animationend", e => { if (e.animationName === "bellbad") bell.classList.remove("flash"); }, {once: true});
  }
  bellRedSeen = red;
  setHidden(dot, !(pendingOn || att.length || ciRed.length || syncC.length || unread));
  // ...and its name says as much as the dot shows, for a screen reader:
  // a dot is a picture of a number.
  const waitingN = pendingOn + att.length + ciRed.length + syncC.length + unread;
  const bellName = waitingN ? `notifications, ${waitingN} waiting` : "notifications";
  if (bell.getAttribute("aria-label") !== bellName) bell.setAttribute("aria-label", bellName);
  // An ask outranks every level of record: one is a thing that happened, the
  // other is a thing that has not happened yet because it is waiting on you.
  // A node alert sits between: red when work is stopped, amber when an
  // update merely waits.
  setClass(dot, "dot" + (pendingOn ? " ask" : attOn ? " " + attOn : worst ? " " + worst : ""));
  bell.classList.toggle("has", !!(pendingOn || att.length || ciRed.length || syncC.length || unread));
  bell.classList.toggle("waiting", pendingOn > 0);
  // Its description directly, and only when it changed: a title written on
  // every draw was taken off again by untitle each time.
  setAttr(bell, "aria-description", pendingOn
    ? `${pendingOn} waiting on an answer`
    : att.length + ciRed.length + syncC.length
      ? `${att.length + ciRed.length + syncC.length} need${att.length + ciRed.length + syncC.length === 1 ? "s" : ""} attention`
    : unread ? `${unread} new` : "notifications");
  // Drawn whenever it is ON SCREEN, which is the question that matters, and
  // not when a flag says it is open; those two disagreed and the panel a
  // reader was looking at stopped updating.
  if (panel.hidden) return;
  const when = t => fmtTime(t, {hour: "2-digit", minute: "2-digit"});
  const answer = [
    // Above everything the page merely said: somebody is blocked on these.
    // A root ask is the same row with the stakes said: which
    // machine, and that it is root there. `#` is the prompt root gets.
    // A removal from a release takes something away from the people
    // downloading, so it wears the destructive color, as root does.
    ...asks.map(a => `<div class="bnote ask${a.kind === "root" || a.kind === "release-remove" || a.kind === "release-withdraw" ? " bad" : ""}">
        <div class="btag">${askTag(a)}</div>
        <div class="bwhy">${esc(a.why)}</div>
        <div class="bcmd">${askCmd(a)}</div>${
        // A push is approved by reading the lines that look like a
        // secret or something private, whole, open, each with its file and
        // line: Approve sends them and okays these exact lines.
        a.kind === "push" ? `<details class="bdetail chev" open><summary>the ${a.count || ""} flagged line${a.count === 1 ? "" : "s"}: approving okays these exact lines until they change</summary><pre class="bflag">${
            esc(a.detail || "")}</pre></details>` : ""}${
        // A container is approved by reading its compose file, the way root
        // is approved by reading its argv: the file is the request, so
        // it is here whole, folded, with the env file's keys and never its
        // values, which is where a token would be.
        a.kind === "container" ? `<details class="bdetail chev"${sectAttr("bell:detail:" + a.id)}><summary>the compose file${
            a.env_keys?.length ? `, and an env file setting ${a.env_keys.map(esc).join(", ")}` : ""}${
            a.for ? `, for ${esc(a.for)}` : ""}</summary><pre>${esc(a.detail || "")}</pre></details>` : ""}${
        // An edit of a release is approved by reading the notes it
        // would put on the page, whole.
        a.kind === "release-edit" && a.detail ? `<details class="bdetail chev"${sectAttr("bell:detail:" + a.id)}><summary>the new notes</summary><pre>${
            esc(a.detail)}</pre></details>` : ""}
        <div class="bfoot"><span>${a.asker || a.project ? esc(askWho(a)) + " · " : ""}${askLeft(a)}</span>
          <span class="acts"><a href="#" data-bdeny="${a.id}">Deny</a>${
            // A phone's commands come one after another: the second answer
            // lets the rest from this session run without asking,
            // taken back on the Phone tab.
            a.kind === "phone"
              ? `<a href="#" data-ballow="${a.id}" data-bsession="1">Approve for this session</a>` : ""}
            <a href="#" data-ballow="${a.id}">Approve</a></span></div></div>`),
    ...invites.map(i => { const nm = i.label || projLabel(i.project); return `<div class="bnote ask">
        <div class="btag">${i.kind === "owner" ? `${esc(nm)} offered to you` : `invited to ${esc(nm)}`}</div>
        <div class="bwhy">${i.kind === "owner"
          ? `${esc(i.by || "Somebody")} offers you ownership of ${esc(nm)}`
          : `${esc(i.by || "Somebody")} invited you to work on ${esc(nm)}${
              i.role ? ` as ${esc(i.role)}` : ""}`}</div>
        <div class="bfoot"><span>${esc(ago(i.at))}</span>
          <span class="acts"><a href="#" data-binvite="${i.id}" data-yes="0">Decline</a>
            <a href="#" data-binvite="${i.id}" data-yes="1">Accept</a></span></div></div>`; }),
    // ...and beside them, what a session has waiting in each project's
    // notebook. One row per project, not per change: the notebook is where
    // the changes are read, so the row's only job is to take you there.
    // Named for its own agent (ChatGPT's read "Claude on codex-web").
    ...asking.map(s => `<div class="bnote ask">
        <div class="btag">asking you in its terminal</div>
        <div class="bwhy">${esc(agentSessionWords(s.name))}: ${esc(s.claude.task || "waiting for you to answer it")}</div>
        <div class="bfoot"><span>on ${esc(s.node || "this machine")}</span>
          <span class="acts"><a href="#" data-bask="${esc(s.name)}">Open it</a></span></div></div>`),
    ...waiting.map(p => `<div class="bnote ask">
        <div class="btag">waiting for your approval</div>
        <div class="bwhy">${p.pending} change${p.pending === 1 ? "" : "s"} from a session in ${esc(projLabel(p.name))}</div>
        <div class="bfoot"><span>on the notebook</span>
          <span class="acts"><a href="#" data-bpend="${esc(p.name)}">Review</a></span></div></div>`),
  ];
  // Two sections: Active, what waits on an
  // answer pinned at its top in gold and then what blocks work now, none of
  // it put away; Earlier, the asks that ended (plain, saying how), what can
  // be dismissed, and the latest of what the page said.
  const needsNow = needsRows("active"), needsLater = needsRows("earlier");
  const ended = (ph?.ended || []).map(askEnded);
  const said = notes.map(n => `<div class="bnote${n.lv === "info" ? "" : " " + n.lv}">
        <div class="bwhy">${esc(n.msg)}</div>
        <div class="bfoot"><span>${when(n.at)}</span></div></div>`);
  // Three groups, each headed with its count, so what waits on an answer is
  // never under what the page merely said; Clear heads the one it clears.
  const hidden = bellHidden();
  // Earlier's head wears .later, which takes the gold off the rows under
  // it: gold says something waits on you, and nothing there does.
  const group = (title, list, extra = "", total = list.length, cls = "") => list.length
    ? `<div class="bgroup${cls}"><span>${title} · ${total}</span>${extra}</div>` + list.join("") : "";
  const putAway = hidden ? `<div class="bfootbar"><span>${hidden} update${hidden === 1 ? "" : "s"} dismissed</span>
      <button type="button" id="bellRestore">Show again</button></div>` : "";
  // A short list: what waits on an answer, what needs doing,
  // then the latest five of what the page said, and See all for the rest
  // and the account's whole record on the Notifications page.
  // ...headed as the doctor's and the gear's are,
  // See all at the head's right where the eye starts.
  const head = `<div class="popbar"><b>Notifications</b><button type="button" id="bellAll">See all</button></div>`;
  // Patched, and left alone when nothing in it moved: it was
  // written whole on every poll, open or not, and every press bound again.
  // What is bound below is set as a property, so a row kept keeps its own.
  const active = [...answer, ...needsNow], earlier = [...ended, ...needsLater, ...said.slice(0, 5)];
  if (!patch(panel, head + (active.length + earlier.length
    ? group("Active", active)
      + group("Earlier", earlier, said.length ? `<button type="button" id="bellClear" title="what this page said">Clear</button>` : "",
              ended.length + needsLater.length + said.length, " later")
    // Before the first status read nothing is known yet, which is not
    // nothing to report.
    : !state ? `<div class="bempty">${skRows(2)}</div>` : `<div class="bempty">nothing to report</div>`) + putAway, true)) return;
  // Any press in the drawer closes it, after the press's own handler has
  // run: Approve, Deny, an invitation's answer, Clear,
  // a link to where a row is about. One listener on the drawer, so a row
  // added later is covered without remembering to.
  panel.onclick = e => {
    // ...except Dismiss and Show again, which change the drawer itself and
    // are pressed several in a row.
    if (e.target.closest?.("button, a") && !e.target.closest("[data-bdismiss], #bellRestore"))
      queueMicrotask(() => toggleBell(false));
  };
  const all = $("bellAll");
  if (all) all.onclick = () => { toggleBell(false); openNotices(); };
  const clear = $("bellClear");
  // Only the page's own log clears: an ask is not this button's to dismiss.
  if (clear) clear.onclick = () => { notes = []; notesSeen = 0; drawBell(); };
  panel.querySelectorAll("[data-ballow]").forEach(a => a.onclick = e => {
    e.preventDefault();
    askAnswer(Number(a.dataset.ballow), true, !!a.dataset.bsession);
  });
  panel.querySelectorAll("[data-bdeny]").forEach(a => a.onclick = e => {
    e.preventDefault();
    askAnswer(Number(a.dataset.bdeny), false);
  });
  panel.querySelectorAll("[data-binvite]").forEach(a => a.onclick = async e => {
    e.preventDefault();
    const yes = a.dataset.yes === "1";
    const j = await postJSON("/api/members", {action: yes ? "accept" : "decline",
                                                     id: Number(a.dataset.binvite)});
    const nm = j.label || projLabel(j.project);
    notify(j.error || (yes ? (j.owner ? `you own ${nm} now` : `you are on ${nm} now`)
                           : `declined ${nm}`), !!j.error);
    refresh();
  });
  panel.querySelectorAll("[data-bask]").forEach(a => a.onclick = e => {
    e.preventDefault();
    toggleBell(false);
    openTab({kind: "term", arg: argForSession(a.dataset.bask), label: a.dataset.bask});
  });
  panel.querySelectorAll("[data-bpend]").forEach(a => a.onclick = e => {
    e.preventDefault();
    toggleBell(false);
    openNotebook(a.dataset.bpend);
    openPending(a.dataset.bpend);
  });
  wireNeeds(panel, () => toggleBell(false));
}

function toggleBell(open){
  const panel = $("bellPanel"), bell = $("bBell");
  bellOpen = open === undefined ? !bellOpen : open;
  bell.setAttribute("aria-expanded", bellOpen ? "true" : "false");
  popoutFocus(bell, panel, bellOpen);
  if (bellOpen){
    notesSeen = notes.length;          // opening it is reading it
    panel.hidden = false;
    drawBell();
    if (!noMotion())
      panel.animate([{opacity: 0, transform: "translateY(-10px)"},
                     {opacity: 1, transform: "none"}], {duration: 160, easing: "ease"});
  } else if (!panel.hidden){
    // ...and it hides only a panel still meant to be shut: pressed open again
    // inside the 120ms, the old close's end hid it (as the gear's did).
    const hide = () => { if (!bellOpen) panel.hidden = true; };
    if (noMotion()) hide();
    else {
      // oncancel as well as onfinish. Whether the panel is actually gone was
      // decided by an animation finishing, so an animation interrupted, by a
      // second toggle, by anything that animates this element: left bellOpen
      // false with the panel still on screen. drawBell then returned early on
      // the flag while the thing was in front of somebody, and it sat there
      // showing whatever it last drew.
      const out = panel.animate([{opacity: 1, transform: "none"},
                                 {opacity: 0, transform: "translateY(-10px)"}],
                                {duration: 120, easing: "ease"});
      out.onfinish = hide;
      out.oncancel = hide;
    }
  }
  drawBell();
}

// The presses on those rows, for whichever surface drew them: Dismiss and
// Show again change the rows where they are; a row's link leaves for the
// page it is about, and `after` runs as it does (the bell shuts itself).
function wireNeeds(root, after = () => {}){
  // A row come back (Show again) or newly due, and the line counting what was
  // put away, unroll into a list already on screen rather than popping in.
  arriveNew(root, ".bnote.att, .bfootbar", el => el.classList.contains("bfootbar") ? "put away"
    : el.querySelector("[data-bdismiss]")?.dataset.bdismiss || el.querySelector(".bt")?.textContent || "");
  // Dismiss (bellseen.py): the update to that version, for this account, on
  // every browser it opens; a newer version notes again.
  // The row goes on the press, from the bell and from Home at once, and comes
  // back saying why if the server refuses; it stays gone through the reads
  // before the server has it, and the next read after leaves it out itself.
  root.querySelectorAll("[data-bdismiss]").forEach(a => a.onclick = e => {
    e.preventDefault();
    const keys = a.dataset.bdismiss.split(" ");
    // Every copy of the row (the bell's, Home's) leaves on the press, and the
    // page draws without it once it has gone (goNow); a row of several keys
    // is held under each.
    const rows = [...document.querySelectorAll("[data-bdismiss]")]
      .filter(x => x.dataset.bdismiss === a.dataset.bdismiss).map(x => x.closest(".bnote"));
    return goNow(keys.map(k => "bell:" + esc(k)), {rows, redraw: () => { drawBell(); render(); },
      send: () => postJSON("/api/bell", {action: "dismiss", keys}), after: () => refresh()});
  });
  // Resume: the session an outage held is told to pick up from its
  // note; the row goes once the line was sent. One send at a time: a second
  // press while the first is out typed the line twice.
  root.querySelectorAll("[data-bheld]").forEach(a => a.onclick = async e => {
    e.preventDefault();
    if (a.getAttribute("aria-busy") === "true") return;
    a.setAttribute("aria-busy", "true");
    const j = await postJSON("/api/bell", {action: "resume", node: a.dataset.bheld, session: a.dataset.session,
                                           project: a.dataset.project, agent: a.dataset.agent, slot: a.dataset.slot});
    a.removeAttribute("aria-busy");
    // The session as a person reads it ("Codex 2 on web"), never its tmux name.
    const said = agentSessionWords(a.dataset.target);
    notify(j.error || (j.sent ? `told ${said} to pick up where it stopped`
                                : `the line is in ${said}'s input, not sent: it was busy (a turn or its check running) or a question was on its screen; Enter in it sends it`), !!j.error);
    refresh();
  });
  root.querySelectorAll("#bellRestore, [data-brestore]").forEach(restore => restore.onclick = async () => {
    const j = await postJSON("/api/bell", {action: "restore"});
    if (j.error) notify(j.error, true);
    refresh();
  });
  root.querySelectorAll("[data-bkube]").forEach(a => a.onclick = e => {
    e.preventDefault();
    after();
    openNotebook(a.dataset.bkube, "kubernetes");
  });
  root.querySelectorAll("[data-bci]").forEach(a => a.onclick = e => {
    e.preventDefault();
    after();
    sectOpen["git:ci"] = true;
    openNotebook(a.dataset.bci, "git");
  });
  // ...and a run's job (a schedule's, a failed scan's) to its row on the
  // Jobs page, its log open.
  root.querySelectorAll("[data-bschedjob]").forEach(a => a.onclick = e => {
    e.preventDefault(); after(); openJob(a.dataset.bschedjob);
  });
  root.querySelectorAll("[data-bsettings]").forEach(a => a.onclick = e => {
    e.preventDefault(); after(); openSettingsTab();
  });
  root.querySelectorAll("[data-bhelp]").forEach(a => a.onclick = e => {
    e.preventDefault(); after(); location.hash = `#/help/${a.dataset.bhelp}`;
  });
  root.querySelectorAll("[data-bsched]").forEach(a => a.onclick = e => {
    e.preventDefault(); after(); openSchedulesTab();
  });
  root.querySelectorAll("[data-bschedspace]").forEach(a => a.onclick = e => {
    e.preventDefault(); after(); openNotebook(a.dataset.bschedspace, "docker");
  });
  root.querySelectorAll("[data-bprojset]").forEach(a => a.onclick = e => {
    e.preventDefault(); after(); openProjectSettings(a.dataset.bprojset);
  });
  root.querySelectorAll("[data-bleftover]").forEach(a => a.onclick = e => {
    e.preventDefault(); after(); deleteProjectCard(a.dataset.bleftover);
  });
  root.querySelectorAll("[data-bspace]").forEach(a => a.onclick = e => {
    e.preventDefault();
    after();
    openNotebook(a.dataset.bspace);
  });
  root.querySelectorAll("[data-bsign]").forEach(a => a.onclick = e => {
    e.preventDefault();
    after();
    openNotebook(a.dataset.bsign, "signing");
  });
  // To the node the row is about, at the control it is about (Update agent
  // in its head bar): the press itself
  // stays there, beside the state line that says what it does.
  root.querySelectorAll("[data-bnode]").forEach(a => a.onclick = e => {
    e.preventDefault();
    after();
    openNodesTab(a.dataset.bnode, a.dataset.bwhat);
  });
  // ...and a toolchain update to the Library on that node.
  root.querySelectorAll("[data-btc]").forEach(a => a.onclick = e => {
    e.preventDefault();
    after();
    openLibraryOn(a.dataset.btc);
  });
  // ...and a coding agent's update to the Library on that node.
  root.querySelectorAll("[data-b2fa]").forEach(a => a.onclick = e => {
    e.preventDefault();
    after();
    openProfileTwoFactor();
  });
  root.querySelectorAll("[data-bag]").forEach(a => a.onclick = e => {
    e.preventDefault();
    after();
    openLibraryOn(a.dataset.bag);
  });
  // ...and a node short of room to its Storage page.
  root.querySelectorAll("[data-btoolchains]").forEach(a => a.onclick = e => {
    e.preventDefault();
    openInstalledTab();
  });
  root.querySelectorAll("[data-bmachine]").forEach(a => a.onclick = e => {
    e.preventDefault();
    const what = a.dataset.bmachine;
    if (what === "updates") openMachineTab(what); else openNodesTab(ownMachine()?.id, what);
  });
  root.querySelectorAll("[data-bstorage]").forEach(a => a.onclick = e => {
    e.preventDefault();
    after();
    openStorageTab(a.dataset.bstorage || "");
  });
  // ...and a container update to the Docker tab on that node.
  root.querySelectorAll("[data-bdocker]").forEach(a => a.onclick = e => {
    e.preventDefault();
    after();
    openDockerOn(a.dataset.bdocker || "");
  });
  // ...and a release's Update: the press Updates has, question and all,
  // and the row's surface put away once it is sent.
  root.querySelectorAll("[data-brelease]").forEach(a => a.onclick = async e => {
    e.preventDefault();
    if (await controllerUpdate(a)) after();
  });
  // ...and an nginx update to the nginx tab on that node.
  root.querySelectorAll("[data-bnginx]").forEach(a => a.onclick = e => {
    e.preventDefault();
    after();
    openNginxTab(a.dataset.bnginx);
  });
  // ...and a scan's note to the Scanners page.
  root.querySelectorAll("[data-bscanners]").forEach(a => a.onclick = e => {
    e.preventDefault();
    after();
    openScannersTab();
  });
}
