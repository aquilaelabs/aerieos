// The Notifications page (the design's the-dashboard/notifications
// rule), at #/notifications, opened from the bell's See all. Three parts:
//
//   Needs you: every ask, invitation and held change, each a row with what
//   it is and what it would run, its Approve and Deny ON the row, and the
//   long part (a compose file, the lines a push flagged, a release's notes)
//   whole in a scrolling box behind a fold; a coding agent on its own
//   question; then what is broken or has to be looked at, the bell's own
//   rows (needsRows "needs").
//
//   To do: what can wait, the bell's own rows (needsRows "todo"), each put
//   away with Dismiss.
//
//   History: what happened, written by the controller (notices.py,
//   troubles.py) and so whole with no page open: what broke and when it was
//   over, asks and their answers, jobs, what was put away. By day, the
//   newest news first; searched by words, narrowed by chips; each row leads
//   to what it is about and has its own ×; Clear clears what the chip shows.
//
// One classic script beside index.html (docs/design-language.md, Files):
// pure declarations, nothing runs at load.

"use strict";

let noticesData = null;          // the account's history, or null before the first read
let noticesErr = "";
let noticesChip = "";            // the chip in force: "", or a key of NOTICE_CHIPS
let noticesFind = "";            // the words it is searched for

function openNotices(){
  // Every long part shut each time the page is come back to:
  // one opened stays open while the page is read, through the
  // redraws the poll makes, and not past it.
  for (const k of Object.keys(sectOpen)) if (/^notices:(ask|okayed):/.test(k)) delete sectOpen[k];
  document.querySelectorAll('details:is([data-sect^="notices:ask:"], [data-sect^="notices:okayed:"])').forEach(d => { d.open = false; });
  openTab({kind: "notices", arg: "__notices", label: "Notifications"});
}

function loadNotices(){
  return reading("notices", async () => {
    const j = await getJSON("/api/notices");
    noticesErr = j.error ? "could not read the history: " + j.error : "";
    noticesData = j.notices || noticesData || [];
  });
}

// An entry deleted or cleared goes from the page on the press (`gone` picks
// which), and comes back saying why if the server refuses; the list is read
// again once it has answered, and the bell's Recent with it.
function noticesAct(body, gone){
  const was = noticesData;
  return drawNow(() => {
    if (!gone || !noticesData) return null;
    const going = new Set(noticesData.filter(gone).map(n => String(n.id)));
    noticesData = noticesData.filter(n => !gone(n));
    // Its rows leave (leaveBox) and the page draws without them once gone.
    const rows = [...document.querySelectorAll(".ntrow[data-nt]")].filter(r => going.has(r.dataset.nt));
    let left = rows.length;
    if (!left) drawPanes();
    rows.forEach(r => leaveBox(r, () => { if (--left === 0) drawPanes(); }));
    return () => {
      noticesData = was;
      rows.forEach(r => r.getAnimations().forEach(x => { if (x.id === "leave") x.cancel(); }));
      drawPanes();
    };
  }, () => postJSON("/api/notices", body)).then(async j => { await loadNotices(); refresh(); return j; });
}

// The chips: what each holds, as the server's Clear reads the same words
// (notices.problem), and what its Clear says.
const NOTICE_CHIPS = {
  problems: {label: "Problems", clear: "Clear problems", is: n => n.kind === "trouble" || n.level === "bad"},
  ask: {label: "Requests", clear: "Clear requests", is: n => n.kind === "ask"},
  job: {label: "Jobs", clear: "Clear jobs", is: n => n.kind === "job"},
  away: {label: "Put away", clear: "Clear these", is: n => n.kind === "away"},
};

// When an entry last had news: a trouble that ended moves to when it did.
const noticeAt = n => Math.max(n.over || 0, n.at || 0);

// Where an entry leads (bellwords.go names it): the press's word and what it
// opens. One whose page is not drawn for this account has no press.
const NOTICE_GO = {
  storage: ["Storage page", id => openStorageTab(id)],
  machine: ["Its page", id => id === "updates" ? openMachineTab(id) : openNodesTab(ownMachine()?.id, id)],
  node: ["Nodes page", id => openNodesTab(id, "agent")],
  library: ["Library", id => openLibraryOn(id)],
  containers: ["Containers page", id => openDockerOn(id)],
  nginx: ["nginx page", id => openNginxTab(id)],
  space: ["Open the space", id => openNotebook(id)],
  git: ["Git view", id => { sectOpen["git:ci"] = true; openNotebook(id, "git"); }],
  signing: ["Signing view", id => openNotebook(id, "signing")],
  deploys: ["Its deploys", id => openDeploys(id)],
  "space-settings": ["Its settings", id => openProjectSettings(id)],
  schedules: ["Schedules page", () => openSchedulesTab()],
  scanners: ["Scanners page", () => openScannersTab()],
  installed: ["Installed page", () => openInstalledTab()],
  settings: ["Controller settings", () => openSettingsTab()],
  "two-factor": ["Set up", () => openProfileTwoFactor()],
  job: ["Its log", id => openJob(id)],
};
// The entry's one press: its job where it is about one, else its page. A
// space's own view leads nowhere once the space is gone or out of reach.
function noticeGo(n){
  if (n.job) return {to: "job", id: n.job};
  const g = n.go;
  if (!g || !NOTICE_GO[g.to]) return null;
  const spaces = ["space", "git", "signing", "deploys", "space-settings"].includes(g.to);
  return spaces && !(state?.projects || []).some(p => p.name === g.id) ? null : g;
}
function noticeGoHtml(n, tag){
  const g = noticeGo(n);
  if (!g) return "";
  const at = `data-ntgo="${esc(g.to)}" data-id="${esc(g.id || "")}"`, says = esc(NOTICE_GO[g.to][0]);
  return tag === "a" ? `<a href="#" ${at}>${says}</a>` : `<button type="button" ${at}>${says}</button>`;
}
function wireNoticeGo(root, after = () => {}){
  root.querySelectorAll("[data-ntgo]").forEach(b => b.onclick = e => { e.preventDefault(); after(); NOTICE_GO[b.dataset.ntgo]?.[1](b.dataset.id); });
}

// How long a trouble lasted, in a person's words.
function noticeLasted(n){
  const m = Math.max(1, Math.round((n.over - n.at) / 60));
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60);
  return h < 48 ? `${h} h${m % 60 ? ` ${m % 60} min` : ""}` : `${Math.round(h / 24)} days`;
}
const noticeClock = t => fmtTime(t * 1000, {hour: "2-digit", minute: "2-digit"});
const noticeDate = t => fmtTime(t * 1000, {weekday: "long", day: "numeric", month: "long"});
function noticeDay(t){
  const day = noticeDate(t), now = Date.now() / 1000;
  return day === noticeDate(now) ? "Today" : day === noticeDate(now - 86400) ? "Yesterday" : day;
}
// What an entry says of its time: a trouble since when, or how long it was;
// anything else when it was.
function noticeWhen(n){
  const back = n.times ? ` · came back ${n.times === 1 ? "once" : `${n.times} times`}` : "";
  const day = noticeDay(n.at);
  if (n.open) return `since ${day === "Today" ? "" : `${day === "Yesterday" ? "yesterday" : day}, `}${noticeClock(n.at)}, still so${back}`;
  if (n.over) return `over at ${noticeClock(n.over)}, after ${noticeLasted(n)}${back}`;
  return noticeClock(n.at);
}

// One of the bell's Recent: the words, when, and its one press.
function noticeBellRow(n){
  const over = n.over ? " over" : "";
  return `<div class="bnote past ${esc(n.level)}${over}">
      <div class="bwhy">${esc(n.text)}</div>
      <div class="bfoot"><span>${n.over ? `over after ${esc(noticeLasted(n))} · ` : ""}${esc(ago(noticeAt(n)))}</span>${
        noticeGo(n) ? `<span class="acts">${noticeGoHtml(n, "a")}</span>` : ""}</div></div>`;
}

// Every ask, as a row: what it is and what it would run, its answer on the
// row, and the long part in a scrolling box behind a fold.
function noticesAskRows(){
  const asks = ph?.asks || [];
  return asks.map(a => {
    const [what, body] = askLong(a);
    return `<div class="row stack2 ntask${a.kind === "root" || a.kind === "release-remove" || a.kind === "release-withdraw" ? " bad" : ""}" data-ask="${a.id}">
      <div class="grow">
        <div class="name">${askTag(a)}</div>
        <div class="sub">${esc(a.why || "")}</div>
        <div class="bcmd">${askCmd(a)}</div>
        ${body ? `<details class="ntlong chev"${sectAttr("notices:ask:" + a.id)}><summary>${esc(what)}</summary><pre class="ntbox">${esc(body)}</pre></details>` : ""}
        <div class="sub dim">${a.asker ? esc(a.asker) + "'s session · " : ""}${askLeft(a)}</div>
      </div>
      <div class="actbar">${askActs(a, {deny: "data-ntdeny", allow: "data-ntallow"})}</div>
    </div>`;
  });
}

// ...and the rest of what waits on an answer, the same the bell counts
// (bellAnswers).
function noticesWaitingRows(){
  const {invites, waiting, asking} = bellAnswers();
  return [...noticesAskRows(),
    ...invites.map(i => `<div class="row stack2" data-invite="${i.id}">
      <div class="grow"><div class="name">${i.kind === "owner" ? `${esc(projLabel(i.project))} offered to you` : `Invited to ${esc(projLabel(i.project))}`}</div>
        <div class="sub">${esc(i.by || "Somebody")} ${i.kind === "owner" ? "offers you ownership" : `invited you${i.role ? ` as ${esc(i.role)}` : ""}`} · ${esc(ago(i.at))}</div></div>
      <div class="actbar"><button type="button" data-ntinvite="${i.id}" data-yes="0">Decline</button>
        <button type="button" class="primary" data-ntinvite="${i.id}" data-yes="1">Accept</button></div></div>`),
    ...asking.map(s => `<div class="row stack2" data-asking="${esc(s.name)}">
      <div class="grow"><div class="name">${esc(agentSessionWords(s.name))} asks you in its terminal</div>
        <div class="sub">${esc(s.claude.task || "waiting for you to answer it")}</div></div>
      <div class="actbar"><button type="button" data-ntasking="${esc(s.name)}">Open it</button></div></div>`),
    ...waiting.map(p => `<div class="row stack2">
      <div class="grow"><div class="name">${p.pending} change${p.pending === 1 ? "" : "s"} from a session in ${esc(projLabel(p.name))}</div>
        <div class="sub">waiting for your approval on its notebook</div></div>
      <div class="actbar"><button type="button" data-ntpend="${esc(p.name)}">Review</button></div></div>`)];
}

function noticesShown(){
  const words = noticesFind.toLowerCase().split(/\s+/).filter(Boolean);
  return (noticesData || []).filter(n => (!noticesChip || NOTICE_CHIPS[noticesChip].is(n))
    && (!words.length || words.every(w => `${n.text} ${n.sub || ""}`.toLowerCase().includes(w))));
}

function noticeRow(n){
  return `<div class="row ntrow ${esc(n.level)}${n.over ? " over" : ""}" data-nt="${esc(n.id)}">
      <span class="tic">${TOAST_ICONS[n.level] || TOAST_ICONS.info}</span>
      <div class="grow"><span class="nttext">${esc(n.text)}</span>
        ${n.sub ? `<span class="sub">${esc(n.sub)}</span>` : ""}
        <span class="sub dim">${esc(noticeWhen(n))}</span>
        ${n.detail ? `<details class="ntlong chev"${sectAttr("notices:okayed:" + n.id)}><summary>${esc(n.what || "what was approved")}</summary><pre class="ntbox">${esc(n.detail)}</pre></details>` : ""}</div>
      ${n.keys ? `<button type="button" data-ntback="${esc(n.id)}">Show again</button>` : noticeGoHtml(n)}
      <button type="button" class="ic" data-ntdel="${esc(n.id)}" aria-label="delete this entry">×</button>
    </div>`;
}

function renderNoticesInto(i){
  const d = docSurface(i, "notices");
  if (!d) return;
  // Before the first read the page is itself but for the history's rows: what
  // needs you and what is to do are the status read's, and so on show at once.
  const wait = noticesData === null;
  if (wait && !readBusy("notices")) loadNotices();
  const all = noticesData || [], rows = noticesShown(), waiting = noticesWaitingRows(), blocking = needsRows("needs"), todo = needsRows("todo");
  const hidden = bellHidden(), found = noticesFind.trim();
  // Only the rows on show are built, a page at a time (pageLimit).
  const lim = pageLimit(d.list, "ntList", rows.length);
  const groups = Object.entries(NOTICE_CHIPS).map(([k, c]) => ({key: k, label: c.label, count: all.filter(c.is).length}));
  // The search at the band's left, and Clear in its action bar at the right.
  // Clear clears what the chip shows and says so; not drawn while a search
  // narrows the list, since what it would clear is not what is on show.
  const chip = NOTICE_CHIPS[noticesChip];
  d.setBar(`<input id="ntFind" type="search" maxlength="80" placeholder="search the history" aria-label="search the history" autocomplete="off" spellcheck="false">
    <span class="sp"></span>
    ${(chip ? all.some(chip.is) : all.length) && !found
      ? `<span class="actbar"><button type="button" class="danger" id="ntClear">${chip ? chip.clear : "Clear history"}</button></span>` : ""}`);
  const box = d.el.querySelector("#ntFind");
  if (box && document.activeElement !== box) box.value = noticesFind;
  const needs = waiting.length + blocking.length;
  const html = (noticesErr ? `<div class="hint bad">${esc(noticesErr)}</div>` : "")
    // Needs you, above all: what waits on an answer, then what is broken.
    // Not drawn with nothing in it (the house rule: what has nothing to act
    // on is not shown); while something waits it opens by itself, and on a
    // phone, one section at a time, it is the one.
    + (needs ? docSection("notices", "needs", "Needs you", String(needs),
                          waiting.join("") + (blocking.length ? `<div class="ntneeds">${blocking.join("")}</div>` : ""),
                          {loud: waiting.length > 0, prime: true}) : "")
    + (todo.length || hidden ? docSection("notices", "todo", "To do", todo.length ? String(todo.length) : "",
        (todo.length ? `<div class="ntneeds later">${todo.join("")}</div>` : `<div class="hint">nothing to do</div>`)
        + (hidden ? `<div class="bfootbar"><span>${hidden} put away</span><button type="button" data-brestore>Show again</button></div>` : "")) : "")
    + docSection("notices", "history", "History", wait ? "" : String(rows.length),
                 wait ? skTpl(skRows(5)) :
                 // The chips overlap (a job that failed is a problem too), so All is what is kept.
                 chipBar(groups, noticesChip, "data-ntchip", all.length)
                 + (rows.length ? `<div class="ntlist">${rows.slice(0, lim).map((n, k) => {
                     const day = noticeDay(noticeAt(n));
                     return (k && noticeDay(noticeAt(rows[k - 1])) === day ? "" : `<div class="ntday">${esc(day)}</div>`) + noticeRow(n); }).join("")}</div>`
                   : `<div class="hint">${found ? `nothing in the history says ${esc(found)}` : all.length ? "none of this kind"
                       : "nothing yet: what breaks, what you are asked and how your jobs end are kept here"}</div>`),
                 {prime: !needs});
  // The history landing beside rows already on show fades in by itself: they
  // do not fade again with it.
  const landing = !wait && !!(needs || todo.length) && !!d.list.querySelector(".skt");
  wireNoticesBar(d.el, i);
  // Rows the redraw puts elsewhere (one arriving on top, one whose state
  // sorts it anew) slide there, and a new one fades in (reflow). Nothing
  // moved, nothing is wired again: a status read that brings nothing new
  // writes nothing.
  if (!reflow(d.list, ".ntrow[data-nt], .ntask[data-ask]", e => e.dataset.nt ? `nt:${e.dataset.nt}` : `ask:${e.dataset.ask}`, () => patch(d.list, html, landing))) return;
  const list = d.list.querySelector(".ntlist");
  if (list) paginate(list, ":scope > .ntrow", {key: "ntList", noun: "entries", total: rows.length, more: () => renderNoticesInto(i)});
  if (landing && list) fadeIn(list);
  wireNotices(d.el);
}

// The band's own presses, wired at every draw: Clear comes and goes with what
// the chip shows and the search, with no row moved.
function wireNoticesBar(root, i){
  const box = root.querySelector("#ntFind");
  if (box) onTyping(box, () => { noticesFind = box.value; readMoved("notices"); renderNoticesInto(i); });
  const clear = root.querySelector("#ntClear");
  if (clear) clear.onclick = async () => {
    const chip = NOTICE_CHIPS[noticesChip], kind = noticesChip;
    const n = (noticesData || []).filter(chip ? chip.is : () => true).length;
    if (!await askYes(chip ? `Clear ${n === 1 ? "the entry" : `the ${n} entries`} under ${chip.label}?` : "Clear your whole history? What needs you stays.")) return;
    return noticesAct({action: "clear", kind}, chip ? chip.is : () => true);
  };
}

function wireNotices(root){
  wireSections(root);
  // ...and the presses on what is broken and what can wait, as the bell and
  // Home wire them.
  wireNeeds(root);
  wireNoticeGo(root);
  root.querySelectorAll("[data-ntchip]").forEach(b => b.onclick = () =>
    chipMove(() => document.querySelector(".pane .doc.on"), ".ntrow", () => { noticesChip = b.dataset.ntchip; readMoved("notices"); drawPanes(); }));
  root.querySelectorAll("[data-ntdel]").forEach(b => b.onclick = () =>
    noticesAct({action: "delete", id: b.dataset.ntdel}, n => String(n.id) === b.dataset.ntdel));
  // What was put away comes back to the bell, and its entry has said its piece.
  root.querySelectorAll("[data-ntback]").forEach(b => b.onclick = async () => {
    const n = (noticesData || []).find(x => String(x.id) === b.dataset.ntback);
    const j = await postJSON("/api/bell", {action: "restore", keys: n?.keys || []});
    if (j.error) return notify(j.error, true);
    return noticesAct({action: "delete", id: b.dataset.ntback}, x => String(x.id) === b.dataset.ntback);
  });
  root.querySelectorAll("[data-ntallow]").forEach(b => b.onclick = () => askAnswer(Number(b.dataset.ntallow), true, !!b.dataset.session));
  root.querySelectorAll("[data-ntdeny]").forEach(b => b.onclick = () => askAnswer(Number(b.dataset.ntdeny), false));
  root.querySelectorAll("[data-ntinvite]").forEach(b => b.onclick = async () => {
    const yes = b.dataset.yes === "1";
    const j = await postJSON("/api/members", {action: yes ? "accept" : "decline", id: Number(b.dataset.ntinvite)});
    notify(j.error || (yes ? `you are on ${projLabel(j.project)} now` : `declined ${projLabel(j.project)}`), !!j.error);
    historyMoved();
  });
  root.querySelectorAll("[data-ntasking]").forEach(b => b.onclick = () =>
    openTab({kind: "term", arg: argForSession(b.dataset.ntasking), label: b.dataset.ntasking}));
  root.querySelectorAll("[data-ntpend]").forEach(b => b.onclick = () => { openNotebook(b.dataset.ntpend); openPending(b.dataset.ntpend); });
}
