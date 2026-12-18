// The Projects tab and the bin behind it: every project as a row with its
// controls, and what Unlink and Delete left to purge.
// One classic script beside index.html (docs/design-language.md, Files): pure
// declarations, nothing runs at load.

"use strict";

async function openTrash(){
  $("tmodal").hidden = false;
  await drawTrash();
}

// What the bin holds, as last read: a purge takes its row out of it on the
// press and draws the list again from it (trashList).
let trashItems = [];
async function drawTrash(){
  const el = $("tList");
  drawHTML(el, `${skel("rows", 3)}`);
  const j = await getJSON("/api/trash");
  // A refusal is said, never read as an empty bin.
  if (j?.error){ drawHTML(el, `<div class="hint bad">${esc(j.error)}</div>`); return; }
  trashItems = j?.items || [];
  trashList();
}
function trashList(){
  const el = $("tList"), items = trashItems;
  if (!items.length){
    drawHTML(el, `<div class="empty">nothing deleted</div>`);
    return;
  }
  drawHTML(el, items.map(t => `<div class="row trow" data-t="${esc(t.name)}">
      <div class="grow"><div class="name">${esc(t.was || t.name)}</div>
        <div class="sub">deleted ${esc(ago(t.at))}${t.project ? ` from ${esc(t.project)}` : ""}${t.was && t.was !== t.name
          ? ` · directory ${esc(t.name)}` : ""}${t.taken
          ? ` · <span class="warn">its directory is in use again</span>` : ""}</div></div>
      <span class="acts">
        <button type="button" data-trestore="${esc(t.name)}"${t.taken ? " disabled" : ""}
          title="${t.taken
            ? "a directory of that name is back under /workspace: move it first"
            : "move it back to /workspace, as " + esc(t.was || t.name)}">Put back</button>
        <button type="button" class="ic danger" data-tpurge="${esc(t.name)}" aria-label="delete for good"
          title="delete it and every file in it, for good">${BIN}</button>
      </span></div>`).join(""));
  el.querySelectorAll("[data-trestore]").forEach(b => b.onclick = async () => {
    b.disabled = true;
    let r = await postJSON("/api/trash-restore", {name: b.dataset.trestore});
    // Its project is gone: which one it goes back into is asked.
    if (r?.pick){
      const to = projectList().filter(c => c.may);
      const got = to.length ? await askInline(b.closest(".trow"), {label: `Put ${b.dataset.trestore} back into`, ok: "Put back",
                                                                   options: to.map(c => c.name)}) : null;
      const c = got && to.find(x => x.name.toLowerCase() === got.toLowerCase());
      if (!c){ if (!to.length) notify(r.error, true); b.disabled = false; return; }
      r = await postJSON("/api/trash-restore", {name: b.dataset.trestore, project: c.key});
    }
    if (r?.error) notify(r.error, true);
    else notify(`${r.label || r.name} is back`);
    await drawTrash(); refresh();
  });
  el.querySelectorAll("[data-tpurge]").forEach(b => b.onclick = () => askPurge(b.dataset.tpurge));
}

// Typed, not clicked. There is nothing after this one: no .trash to fish it
// out of a second time, and the ceremony is the difference between a control
// somebody meant to press and one their thumb found.
function askPurge(name){
  const row = $("tList").querySelector(`.trow[data-t="${CSS.escape(name)}"]`);
  if (!row || row.querySelector(".dropbox")) return;
  const box = document.createElement("div");
  box.className = "dropbox ctlown";
  // The type-to-confirm shape Reset AerieOS has: what goes, then the
  // word to type labeled over its field, then the drop box's Keep it and
  // the red verb.
  drawHTML(box, `<div class="hint bad">This deletes every file in
      <b>${esc(name)}</b>. It is not moved anywhere and there is nothing to
      undo it with.</div>
    <label class="lbl" for="purgeWord">Type ${esc(name)} to confirm</label>
    <input id="purgeWord" autocomplete="off" placeholder="${esc(name)}">
    <div class="foot"><span class="sp"></span>
      <button type="button" class="stop">Keep it</button>
      <button type="button" class="danger" disabled>Delete for good</button></div>`);
  row.appendChild(box);
  const input = box.querySelector("input"), go = box.querySelector(".danger");
  input.oninput = () => { go.disabled = input.value.trim() !== name; };
  input.focus();
  box.querySelector(".stop").onclick = () => box.remove();
  // The row goes on the press and comes back saying why on a refusal; the
  // bin is read again once the server has it.
  go.onclick = async () => {
    const confirm = input.value.trim(), was = trashItems;
    const r = await drawNow(() => {
      trashItems = trashItems.filter(t => t.name !== name);
      trashList();
      return () => { trashItems = was; trashList(); };
    }, () => postJSON("/api/trash-purge", {name, confirm}));
    if (r?.error) return;
    notify(`${name} is gone`);
    await drawTrash();
  };
}

const BIN = `<svg viewBox="0 0 16 16" aria-hidden="true">
  <path d="M2.8 4.3h10.4"/><path d="M6.4 4.3V2.9h3.2v1.4"/>
  <path d="M4.2 4.3l.7 8.3a1 1 0 0 0 1 .9h4.2a1 1 0 0 0 1-.9l.7-8.3"/>
  <path d="M6.8 6.8v4"/><path d="M9.2 6.8v4"/></svg>`;

// Every space, and the whole of each one. Home is a view of this filtered
// to this person's favorites, so a space that is not on Home has lost
// nothing but its place there, which is the only promise a favorite makes.
function openProjectsTab(){
  openTab({kind: "projects", arg: "__projects", label: "Spaces"});
}

// What the search box narrows the grid to: a view, this browser's, never
// saved. Matched against a project's name and each of its repositories'
// names, branches and nodes.
let pjQuery = "";
// The group chip in force, "" for All and "none" for the projects in no
// group: a view for the page's life, as the Containers page's chips are.
let pjChip = "";
let pjChipMove = false;          // a chip's redraw, whose cards chipMove moves
function projectMatches(p, q){
  if (!q) return true;
  const hay = [p, ...(p.rows || [])].flatMap(x => [x.name, x.label, x.git, x.node_name, x.session_at])
    .filter(Boolean).join(" ").toLowerCase();
  return q.toLowerCase().split(/\s+/).filter(Boolean).every(w => hay.includes(w));
}

// A project's id as it is written (P3), as a roadmap item is R12 and a bug
// The registry's number, never reused, so it names one project for good.
const projId = p => p?.pid ? `P${p.pid}` : "";
// A space's id as every facts line carries it (P3, as written), with what it
// is for under a pointer.
const pidMark = pid => pid ? `<span class="pid" title="this space's id, which never changes: aerie -p ${esc(pid)} names it">${esc(pid)}</span>` : "";
// A repository's branch and that it may push, or that it has no git: the
// same words on a space's card, its notebook's header and Home's glance.
const repoFacts = p => p.git ? `<span class="pbr">${esc(p.git)}</span>${p.push ? ` · <span class="ok">push</span>` : ""}` : "no git";
// A space or a repository deleted by a press goes on the press
// (a press must never look as if nothing happened): left out
// of the list every card is drawn from ("space:" and its key, "repo:" and its
// name) while it is going (goNow), and put back on a refusal.
// A project is made first, with a name alone,
// and its repositories are added to it; every repository is in one. The
// page reads the projects off the status read's `repos` and each one's
// repositories off its rows, so a project with nothing in it yet has a card.
function projectList(){
  const rows = (state?.projects || []).filter(p => !going("repo:" + p.name));
  return Object.entries(state?.repos || {}).filter(([key]) => !going("space:" + key)).map(([key, r]) => {
    const reps = r.members.map(m => rows.find(p => p.name === m)).filter(Boolean);
    // A project with no repository has a row of its own in the
    // list (work: true), which its card's Start agent, notes and Settings
    // read; it is never listed as a repository.
    const work = reps.length ? null : rows.find(p => p.work && p.name === key) || null;
    return {...r, key, label: r.name, rows: reps, first: reps[0] || work};
  });
}
// The project a repository is in, or the key itself when it is one: what a
// mark, a lock and the project's own actions are kept by.
function reposOf(name){
  if (state?.repos?.[name]) return name;
  return (state?.projects || []).find(p => p.name === name)?.project || "";
}
// What a project is shown as, from its key or any of its repositories.
const projectName = n => state?.repos?.[reposOf(n)]?.name || projLabel(n);

// The cards the Projects page shows, by key: which are turned over to their
// controls (Edit). The page's while it is on show, never saved.
const pjEditing = new Set();
// The page's view, this browser's: every card whole (cards), or a list,
// each space one line across the page until it is opened, one at a time.
let pjView = (() => { try{ return localStorage.getItem("bb.pjview") === "list" ? "list" : "cards"; }catch(e){ return "cards"; } })();
// The one card open in the compact view, by key; none on a fresh open.
let pjOpen = "";
// Whether a card is folded to its name line: in the compact view, all but
// the one open and one turned over to its controls.
const pjFolded = c => pjView === "list" && c.key !== pjOpen && !pjEditing.has(c.key);

// One project's card: the front is what is in it and who is working
// there, the back the controls that change it. Edit turns it over in place,
// the two faces sharing one grid cell so the card keeps its size; Back
// turns it back, saving nothing: each control on the back saves its own. A press on the card itself does nothing: its names open
// the repositories' notebooks.
function projectCard(c){
  const pc = colorAttrs(c.color), on = pjEditing.has(c.key);
  return `<div class="pcard pflip${pc.cls}${on ? " flipped" : ""}${pjFolded(c) ? " compact" : ""}" data-pkey="${esc(c.key)}" data-key="${esc(c.key)}"${c.first ? ` data-row="${esc(c.first.name)}"` : ""}${pc.style}>
    <div class="pcface pcfront"${on ? " inert" : ""}>${cardFront(c)}</div>
    <div class="pcface pcback"${on ? "" : " inert"}>${cardBack(c)}</div>
  </div>`;
}
// A space's marks by its name: pressed in where it is set, a press setting
// or clearing it. Favorite and archive are a person's sight of it, so they
// sit where the name is read. A favorite is kept as the account's pin.
// The Favorites chip's key on the Spaces page: no group a person names
// can be called it.
const PJ_FAV = "\u2605favorites";
function cardMarks(c){
  const pin = `<button type="button" class="eye bare pcmark pcfav${c.pinned ? " on" : ""}" data-pmark="${esc(c.key)}" data-on="${c.pinned ? "0" : "1"}"
      aria-pressed="${c.pinned}" aria-label="${c.pinned ? `Remove ${esc(c.name)} from your favorites` : `Make ${esc(c.name)} a favorite`}" title="${c.pinned
        ? "a favorite of yours: on Home and under Favorites; press to remove it" : "make it a favorite: on Home and under Favorites"}">${STAR}</button>`;
  const arch = c.may_archive ? `<button type="button" class="eye bare pcmark${c.archived ? " on" : ""}" data-kmark="${esc(c.key)}" data-on="${c.archived ? "0" : "1"}"
      aria-pressed="${c.archived}" aria-label="${c.archived ? "Unarchive" : "Archive"} ${esc(c.name)}" title="${c.archived
        ? "archived for you: folded at the foot of this page; press to bring it back" : "archive it for you: in Archived at the foot of this page, and working as before"}">${ARCHIVE}</button>` : "";
  return pin + arch;
}
// The lock as the card says it: by whom, or read-only where it is not this
// account's to change.
function cardLock(c){
  const said = c.locked ? (c.locked_admin ? "locked by an administrator" : "locked")
    : c.first && writeWhy(c.first) ? "read-only" : "";
  return said ? ` <span class="lockmark" title="${esc(c.locked && c.first ? lockedWhy(c.first) : said)}">${LOCK}${said}</span>` : "";
}
function cardFront(c){
  const first = c.first, cls = {error: "bad", warning: "warn", locked: "locked"};
  const node = first ? first.node_name || first.session_at || "" : "";
  const many = c.rows.length > 1;
  // In the compact view its name is the press that opens and folds it.
  const name = pjView !== "list" ? `<span class="name">${esc(c.name)}</span>`
    : `<button type="button" class="name namelink" data-pjopen="${esc(c.key)}" aria-expanded="${!pjFolded(c)}"
        title="${pjFolded(c) ? "open it" : "fold it"}">${esc(c.name)}</button>`;
  return `<div class="pcname">${name}${cardLock(c)}<span class="sp"></span>${cardMarks(c)}</div>
    <div class="pcmeta"><span class="pcfacts">${[pidMark(c.pid), esc(node)].filter(Boolean).join(" · ")}</span>${first ? projectState(first) : ""}</div>
    <div class="pcrepos">${c.rows.length ? c.rows.map(p => `<div class="pcrepo">
      <button type="button" class="namelink" data-open="${esc(p.name)}" title="open ${esc(p.label || p.name)}'s notebook">${esc(p.label || p.name)}</button>
      <span class="pcfacts">${repoFacts(p)}</span>
    </div>${p.issues.map(i => `<div class="pnote ${cls[i.level] || ""}">${many ? esc(p.label || p.name) + ": " : ""}${esc(i.text)}</div>`).join("")}`).join("")
      : first?.work ? `<div class="pnote dim">no repository: a session here builds containers and VMs${c.may ? "; Add repository makes it a coding space" : ""}</div>`
      : `<div class="pnote dim">no repository yet${c.may ? ": Add repository makes or clones one" : ""}</div>`}</div>
    ${first ? projNotes(first) : ""}
    <div class="pcacts actbar">${first ? agentButton(first)
      : `<button type="button" disabled title="Add a repository first">Start agent</button>`}${
      c.may && !state?.session && state?.can?.create !== false ? `<button type="button" data-repadd="${esc(c.key)}">Add repository</button>` : ""}
      <button type="button" data-pedit="${esc(c.key)}" aria-expanded="false">Edit</button></div>`;
}
// What a space says besides its facts, from the repository a session runs
// in: mapping, a phone lent, tests running, the one notice. Its card and its
// notebook's header draw the same lines; the header's notice is a band.
function projNotes(p, band = false){
  const m = state?.mapping?.[p.name];
  return `${m ? (m.running ? `<div class="pnote dim">mapping the code<span class="dots"></span>${m.for > 4 ? ` · ${m.for}s` : ""}</div>`
        : m.error ? `<div class="pnote warn">the code map did not build: ${esc(m.error)}</div>`
        : `<div class="pnote dim">mapped ${m.files} file${m.files === 1 ? "" : "s"} in ${m.took}s</div>`) : ""}
    ${p.phone?.lease?.project === p.name ? `<div class="pnote dim">${esc(p.phone.model || "a phone")} lent here by ${
        esc(p.phone.lease.by_name || p.phone.owner)}${p.phone.lease.left != null ? `, ${Math.max(1, Math.round(p.phone.lease.left / 60))} min left` : ""}: each command asks ${
        p.phone.mine ? "you" : esc(p.phone.owner)}</div>` : ""}
    ${p.testing ? `<div class="pnote dim ptesting">tests running, started ${esc(ago(p.testing.since))}</div>` : ""}
    ${projectNote(p, band)}`;
}
// The back: the project's name with its pencil, each repository with the
// icons that change it (a shell in it, its git host, rename, move to another
// project, delete), and the project's own controls along the foot. No menu:
// everything is a press away.
function cardBack(c){
  const first = c.first, may = c.may && !state?.session;
  const ic = (attr, val, label, icon, extra = "") => `<button type="button" class="eye bare" ${attr}="${esc(val)}" aria-label="${esc(label)}" title="${esc(label)}"${extra}>${icon}</button>`;
  const rows = c.rows.map(p => {
    const n = p.label || p.name, mine = !notMine(p) && !writeWhy(p);
    return `<div class="pcrepo"><span class="name">${esc(n)}</span><span class="sp"></span>
      ${mayShell() && !notMine(p) ? ic("data-s", p.name, `A shell in ${n}`, TERM, gitReadyFor(p) ? "" : " disabled") : ""}
      ${p.git_ok && !isBroken(p) && state?.can?.["git-auth"] !== false ? ic("data-l", p.name, p.linked ? `${p.forge_name || "Remote"} settings for ${n}` : `Link ${n} to a git host`, LINK) : ""}
      ${p.phone?.mine ? ic("data-ph", p.name, p.phone.lease?.project === p.name ? `Take your phone back from ${n}` : `Lend your phone to ${n}`,
                           TOOL_ICONS.phone, phoneWhy(p) ? " disabled" : "") : ""}
      ${mine ? ic("data-rrn", p.name, `Rename ${n}`, PENCIL) : ""}
      ${may ? ic("data-rmove", p.name, `Move ${n} to another space`, MOVE) : ""}
      ${mine && !p.trash_why ? ic("data-del", p.name, `Delete ${n}: to the trash`, BIN, ' data-danger="1"') : ""}</div>`;
  }).join("");
  // The foot is one line of icons at every width (one
  // line on either side), each named for a screen reader and a pointer's
  // hover; Favorite and Archive are by the name on the front, a press away.
  const fb = (attr, val, label, icon, extra = "") => `<button type="button" class="ic" ${attr}="${esc(val)}" aria-label="${esc(label)}" title="${esc(label)}"${extra}>${icon}</button>`;
  const tone = colorTone(c.color);
  const foot = [
    fb("data-pcolor", c.key, c.color ? `Color: ${c.color}` : "Color", SWATCH, tone ? ` data-sw data-style="--sw:${tone}"` : ""),
    fb("data-pgroup", c.key, c.group ? `Group: ${c.group}` : "Group", TAG),
    c.may_lock ? fb("data-lock", c.key, lockLabel(c), c.locked ? LOCK : LOCK_OPEN, ` data-on="${c.locked ? "0" : "1"}" aria-pressed="${!!c.locked}"`) : "",
    // No bug tracker on a project with no repository.
    first && first.mine !== false && !first.work ? fb("data-bug", first.name, "Report bug", BUG) : "",
    may && !c.rows.length ? fb("data-pdel", c.key, "Delete space", BIN, ' data-danger="1"') : "",
    // Back to the front, the last of the row's icons; Settings is the gear
    // at the top right, where the front's Edit stands
    // (the gear and Back trade places).
    fb("data-pedit", c.key, "Back to the front", ICON_BACK, ' aria-expanded="true"'),
  ].filter(Boolean).join("");
  return `<div class="pcname"><span class="name">${esc(c.name)}</span>${may ? ic("data-prn", c.key, `Rename ${c.name}`, PENCIL) : ""}
      <span class="sp"></span><span class="actbar">${first ? fb("data-rn", first.name, "Settings", GEAR) : ""}</span></div>
    <div class="pcrepos">${rows || `<div class="pnote dim">no repository yet</div>`}</div>
    <div class="pcacts actbar pcfoot">${foot}</div>`;
}
// The cards of a list of projects.
const projectCards = list => list.map(projectCard).join("");

// The page come on show again (its kind's open): a card turned over before
// it was left is back on its front. The page is kept while another is on
// show, so its cards are drawn again here rather than built afresh.
function projectsShown(){
  if (!pjEditing.size) return;
  pjEditing.clear();
  drawProjects(state?.projects || []);
}

// A press on a card that changes what it holds (its color, its group, a
// name) arms its fade: the next draw that changes that card fades its face
// through (faceFade) rather than cutting to the new one. A press that opens
// somewhere else does not, nor the star, which fills where it is, nor the
// compact view's name, which opens the card in place.
const PJ_ELSEWHERE = "[data-pedit],[data-open],[data-c],[data-s],[data-rn],[data-bug],[data-l],[data-ph],[data-tcinst],[data-repadd],[data-pmark],[data-pjopen]";
let pjFade = null;               // {key, was: the card's markup at the press}
// ...and the card a person last pressed on is the one the page follows when
// it moves, for a few seconds after the press: what
// moves it is that press's answer, never somebody else's change on a poll.
let pjFollow = null;            // {key, until}
function pjFadeArm(e){
  const card = e.target.closest?.(".pcard[data-pkey]");
  if (card) pjFollow = {key: card.dataset.pkey, until: Date.now() + 8000};
  const b = e.target.closest?.(".pcard button");
  if (!b || b.matches(PJ_ELSEWHERE) || b.closest(".askline, .pcpop")) return;
  const key = b.closest(".pcard").dataset.pkey, c = projectList().find(x => x.key === key);
  if (c) pjFade = {key, was: projectCard(c)};
}

// Turn a card over, or back, in place: the class moves and the faces trade
// which one a press and a screen reader reach; the next paint draws it so.
function flipCard(key){
  const on = !pjEditing.has(key);
  // One card on its back at a time: another turned
  // over goes back to its front, a box open on it canceled, as Back does.
  if (on) [...pjEditing].filter(k => k !== key).forEach(k => {
    document.querySelectorAll(`.pcard[data-pkey="${CSS.escape(k)}"] :is(.askline, .pcpop)`).forEach(x => x.__done?.(null));
    flipCard(k);
  });
  on ? pjEditing.add(key) : pjEditing.delete(key);
  if (pjFade?.key === key) pjFade = null;    // the turn is its own motion
  const card = document.querySelector(`.pcard[data-pkey="${CSS.escape(key)}"]`);
  if (!card) return;
  card.classList.toggle("flipped", on);
  card.querySelector(".pcfront").inert = on;
  card.querySelector(".pcback").inert = !on;
  card.querySelectorAll("[data-pedit]").forEach(b => b.setAttribute("aria-expanded", String(on)));
  // The grid is drawn again once the turn is over, which patches the card
  // to what was done to it here and finds nothing else to change: the card,
  // and a box open on its back (Group, a rename, a move), stay as they are.
  // Replacing the card as the turn ended flashed it in Firefox.
  clearTimeout(flipCard.t);
  flipCard.t = setTimeout(() => drawProjects(state?.projects || []), 450);
}

// New project: its name, and nothing else; then its first
// repository is asked at once, named for the space, since a space is a
// coding one far more often than not and asking on its card took a second
// trip and the name typed twice. Cancel there leaves a space
// with no repository, which builds containers and VMs.
async function newProjectByName(){
  const said = await ask({title: "New space", field: {label: "Name"}, choices: [{label: "Create", value: true}],
                         text: "Spaces and punctuation are fine in its name. Its first repository is asked next."});
  const got = said?.text?.trim();
  if (!got) return;
  const j = await postJSON("/api/repos", {action: "create", name: got});
  if (j.error){ notify(j.error, true); return; }
  pjEditing.delete(j.key);
  await refresh();
  showNewCard(j.key);
  openAddRepository(j.key, j.name);
}

// A project just made: the page scrolls to its card wherever the order put
// it, and the card wears a ring in the accent that fades (the operator, 26
// Oct), so the eye lands on it.
function showNewCard(key){
  const card = document.querySelector(`.pane .doc.on .projtab .pcard[data-pkey="${CSS.escape(key)}"]`);
  if (!card) return;
  card.scrollIntoView({block: "center", behavior: noMotion() ? "auto" : "smooth"});
  card.classList.remove("pjnew");
  void card.offsetWidth;
  card.classList.add("pjnew");
  setTimeout(() => card.classList.remove("pjnew"), 2600);
}

// The cards after a change that moves them (a project renamed sorts
// elsewhere): each slides from where it was to where it lands, and the page
// scrolls with the one that changed so it stays in sight, a phone's single
// column above all.
function slideCards(key, change){
  change();                     // the grid's draw slides every card that moved
  document.querySelector(`.pane .doc.on .projtab .pcard[data-pkey="${CSS.escape(key)}"]`)
    ?.scrollIntoView({block: "nearest", behavior: noMotion() ? "auto" : "smooth"});
}

// The project's name, asked in a box under it: taken at once from the
// answer, where the card sorts by it, without waiting for the next read.
// The card wears the new name, and sorts by it, on the press (projMarkNow).
async function renameProjectCard(btn){
  const key = btn.dataset.prn, was = projectName(key);
  const got = await askInline(btn.closest(".pcname"), {label: `Rename ${was} to`, value: was, ok: "Rename"});
  if (got === null || got === was) return;
  const named = to => (x, k) => { if (k === key && "members" in x) x.name = to; };
  const j = await projMarkNow({lay: named(got), back: named(was), draw: f => slideCards(key, f),
    send: () => postJSON("/api/repos", {action: "rename", key, to: got}),
    landed: j => applyNow(named(j.name || got))});
  if (j.error) return;
  notify(`${was} is now ${j.name || got}`);
}

// A repository's shown name, asked in a box under its row (the folder stays).
async function renameRepository(btn){
  const name = btn.dataset.rrn, was = projLabel(name);
  // Under the card's name, in the repositories' place, as every box on a
  // card's back opens: the label names the repository.
  const got = await askInline(btn.closest(".pcback")?.querySelector(".pcname") || btn.closest(".pcrepo"), {label: `Rename ${was} to`, value: was, ok: "Rename"});
  if (got === null || got === was) return;
  // Its row wears the new name on the press (projMarkNow).
  const label = (state?.projects || []).find(x => x.name === name)?.label;
  const named = to => x => { if (!("members" in x) && x.name === name) x.label = to; };
  const j = await projMarkNow({lay: named(got), back: named(label),
    send: () => postJSON("/api/rename", {name, to: got}),
    landed: j => applyNow(named(j.label || got))});
  if (j.error) return;
  notify(`${was} is now ${j.label || got}`);
}

// A repository into another project, picked from the ones this account may
// change; refused while a session runs on either.
async function moveRepository(btn){
  const name = btn.dataset.rmove, from = reposOf(name);
  const to = projectList().filter(c => c.key !== from && c.may);
  if (!to.length){ notify("there is no other space of yours to move it to: New space makes one", true); return; }
  const got = await askInline(btn.closest(".pcback")?.querySelector(".pcname") || btn.closest(".pcrepo"), {label: `Move ${projLabel(name)} to`, ok: "Move",
                                                       options: to.map(c => c.name)});
  if (!got) return;
  const c = to.find(x => x.name.toLowerCase() === got.toLowerCase());
  if (!c){ notify(`${got} is not a space it can move to`, true); return; }
  const plan = await postJSON("/api/repos", {action: "move-check", name, to: c.key});
  if (plan.error){ notify(plan.error, true); return; }
  const picked = await moveConfirm(plan);
  if (picked === null) return;
  // On the Move, the repository's row leaves its card for the other one
  // (projMarkNow); what else the move did is the answer's to say.
  const had = [...(state?.repos?.[from]?.members || [])];
  const into = (to, left) => (x, k) => {
    if (!("members" in x)){ if (x.name === name) x.project = to; return; }
    if (k === left && x.members.includes(name)) x.members = x.members.filter(m => m !== name);
    if (k === to && !x.members.includes(name)) x.members = to === from ? [...had] : [...x.members, name];
  };
  const j = await projMarkNow({lay: into(c.key, from), back: into(from, c.key),
    send: () => postJSON("/api/repos", {action: "move", name, to: c.key, add_nodes: picked.nodes, give: picked.give})});
  if (j.error) return;
  const nn = id => plan.nodes.find(n => n.id === id)?.name || id;
  notify(`${projLabel(name)} is in ${j.project}${
    j.added?.length ? `, which now has ${j.added.map(nn).join(" and ")} too` : ""}${
    j.readers?.length ? `; ${j.readers.join(", ")} now read${j.readers.length === 1 ? "s" : ""} it too` : ""}${
    j.kept?.length ? `; ${plan.from} keeps ${j.kept.join(", ")}` : ""}`);
  if (j.owner_errors?.length) notify(j.owner_errors.join("; "), true);
}

// Are you sure, with what the move changes: the
// repository takes its new project's node, people and settings, so every node
// the project it leaves has is said, dev and hosting, those the new one has
// not got offered to bring along, ticked; then its containers and VMs, each
// with a box to make it the new project's (ticked for the repository's own,
// which go with it), ghosted while it is on a node the new project will not
// have; who reaches it through the old project alone is named; a session
// running on either is said, and Move waits for it. Resolves with {nodes,
// give}, or null for Cancel.
function moveConfirm(plan){
  return new Promise(resolve => {
    let m = document.getElementById("mvmodal");
    if (!m){
      m = document.createElement("div");
      m.id = "mvmodal"; m.className = "modal"; m.hidden = true;
      m.setAttribute("role", "dialog"); m.setAttribute("aria-modal", "true"); m.setAttribute("aria-labelledby", "mvTitle");
      document.body.appendChild(m);
      armModal(m);
    }
    const what = n => n.as === "hosts" ? "nodes it hosts containers on" : "nodes it works on";
    const dead = plan.node_why || "";
    const busy = (plan.busy || []).length > 0;
    const offer = plan.nodes.filter(n => !n.have), had = plan.nodes.filter(n => n.have);
    const things = plan.things || [];
    const ctrs = things.filter(t => t.kind === "container"), vms_ = things.filter(t => t.kind === "vm");
    drawHTML(m, `<div class="box"><h3 id="mvTitle">Move ${esc(plan.label)} to ${esc(plan.to)}?</h3>
      <div class="field"><p class="asksaid">It leaves ${esc(plan.from || "no space")}: from now on ${esc(plan.to)}'s node, people and settings apply to it. Its notebook goes with it.</p></div>
      ${plan.nodes.length ? `<div class="field"><div class="lbl">${esc(plan.from)}'s nodes</div>
        ${had.map(n => `<div class="ndcap dim">${esc(n.name)}: ${esc(plan.to)} has it already</div>`).join("")}
        ${offer.map(n => `<label class="ndcap"><input type="checkbox" data-mvnode="${esc(n.id)}"${dead ? " disabled" : " checked"}> Add ${esc(n.name)} to ${esc(plan.to)}'s ${what(n)}${
          n.instances.length ? `<span class="dim"> (${esc(n.instances.join(", "))} ${n.instances.length === 1 ? "runs" : "run"} there)</span>` : ""}</label>`).join("")}
        ${!offer.length ? "" : dead ? `<div class="sub dim">${esc(dead)}</div>` : `<div class="sub dim">Left unticked, nothing builds or runs on that node for ${esc(plan.label)} until ${esc(plan.to)} has it.</div>`}</div>` : ""}
      ${ctrs.length ? `<div class="field"><div class="lbl">Containers</div>
        ${ctrs.map(t => `<label class="ndcap" data-mvon="${esc(t.node)}"><input type="checkbox" data-mvgive="${esc(t.key)}" data-reach="${t.reach ? 1 : 0}"${t.goes ? " checked" : ""}> Make ${esc(t.name)} ${esc(plan.to)}'s<span class="dim"> (on ${esc(t.node_name)}${t.goes ? `, ${esc(plan.label)}'s` : `, ${esc(plan.from)}'s`})</span></label>`).join("")}
        <div class="sub dim">Left unticked, ${esc(plan.from)} keeps it and its sessions rebuild it. One on a node ${esc(plan.to)} will not have stays with ${esc(plan.from)}.</div></div>` : ""}
      ${vms_.length ? `<div class="field"><div class="lbl">VMs, which go with ${esc(plan.label)}</div>
        ${vms_.map(t => `<div class="ndcap" data-mvvm="${esc(t.node)}" data-reach="${t.reach ? 1 : 0}">${esc(t.name)}<span class="dim"> (on ${esc(t.node_name)})</span><span class="sub warn" data-mvvmwhy hidden> ${esc(plan.to)} will not have ${esc(t.node_name)}: its sessions cannot reach it</span></div>`).join("")}</div>` : ""}
      ${plan.lose.length ? `<div class="field"><div class="sub warn">${esc(plan.lose.join(", "))} ${plan.lose.length === 1 ? "reaches" : "reach"} it through ${esc(plan.from)} alone and ${plan.lose.length === 1 ? "loses" : "lose"} it: a role on ${esc(plan.to)} keeps it.</div></div>` : ""}
      ${busy ? `<div class="field"><div class="sub dim">${esc(plan.busy.join(", "))} running on ${esc(plan.from)} or ${esc(plan.to)}: end ${plan.busy.length === 1 ? "it" : "them"} first, then move it.</div></div>` : ""}
      ${dlgFoot(`<button type="button" id="mvCancel">Cancel</button>`, `<button type="button" class="primary" id="mvGo"${busy ? " disabled" : ""}>Move</button>`)}</div>`);
    // A container or VM is in reach when the new project has its node, or
    // that node is ticked to bring along; out of reach, a container's box is
    // ghosted and unticked, and a VM says so.
    const reachable = () => new Set([...m.querySelectorAll("[data-mvnode]:checked")].map(i => i.dataset.mvnode));
    const ghost = () => {
      const on = reachable();
      m.querySelectorAll("[data-mvgive]").forEach(i => {
        const ok = i.dataset.reach === "1" || on.has(i.closest("[data-mvon]").dataset.mvon);
        if (!ok) i.checked = false;
        i.disabled = !ok;
        i.closest("label").classList.toggle("dim", !ok);
      });
      m.querySelectorAll("[data-mvvm]").forEach(v => {
        v.querySelector("[data-mvvmwhy]").hidden = v.dataset.reach === "1" || on.has(v.dataset.mvvm);
      });
    };
    m.querySelectorAll("[data-mvnode]").forEach(i => i.onchange = ghost);
    ghost();
    let over = false;
    const done = v => { if (over) return; over = true; m.hidden = true; resolve(v); };
    m.querySelector("#mvCancel").onclick = () => done(null);
    m.querySelector("#mvGo").onclick = () => done({nodes: [...m.querySelectorAll("[data-mvnode]:checked")].map(i => i.dataset.mvnode),
                                                   give: [...m.querySelectorAll("[data-mvgive]:checked")].map(i => i.dataset.mvgive)});
    m.onclick = e => { if (e.target === m) done(null); };
    m.hidden = false;
    // Escape and the backdrop close it as Cancel does.
    const watch = new MutationObserver(() => { if (m.hidden){ watch.disconnect(); done(null); } });
    watch.observe(m, {attributes: true, attributeFilter: ["hidden", "class"]});
  });
}

// A project with nothing left in it, gone (one with a repository in it
// is refused, and says so).
async function deleteProjectCard(key){
  const n = projectName(key);
  // What was given to it keeps running with no project.
  const own = await postJSON("/api/repos", {action: "owned", name: key});
  const left = own.containers?.length ? `\n\nThe container${own.containers.length === 1 ? "" : "s"} given to it, ${own.containers.join(", ")}, keep${
    own.containers.length === 1 ? "s" : ""} running, given to no space.` : "";
  if (!await askYes(`Delete the space ${n}?\n\nIt has no repository in it, so nothing on disk goes.${left}`)) return;
  // Its card leaves on the press (goNow), and comes back saying why on a refusal.
  await goNow("space:" + key, {rows: [document.querySelector(`.pcard[data-pkey="${CSS.escape(key)}"]`)], redraw: pjRedraw,
    send: () => postJSON("/api/repos", {action: "delete", key}),
    after: async () => { pjEditing.delete(key); notify(`${n} is gone`); await refresh(); }});
}
// The cards drawn again from what the page holds, as a press that takes one
// away needs (goNow).
function pjRedraw(){ drawProjects(state?.projects || []); drawPanes(); }

// The card's own presses, beside wireProjectRows' shared ones.
function wireProjectCards(grid){
  grid.querySelectorAll("[data-pedit]").forEach(b => b.onclick = () => flipCard(b.dataset.pedit));
  grid.querySelectorAll("[data-repadd]").forEach(b => b.onclick = () => openAddRepository(b.dataset.repadd));
  grid.querySelectorAll("[data-prn]").forEach(b => b.onclick = () => renameProjectCard(b));
  grid.querySelectorAll("[data-rrn]").forEach(b => b.onclick = () => renameRepository(b));
  grid.querySelectorAll("[data-rmove]").forEach(b => b.onclick = () => moveRepository(b));
  grid.querySelectorAll("[data-pdel]").forEach(b => b.onclick = () => deleteProjectCard(b.dataset.pdel));
  grid.querySelectorAll("[data-pmark]").forEach(b => b.onclick = () => setProjectPinned(b.dataset.pmark, b.dataset.on === "1"));
  // In the compact view a card's name opens it and folds the one open, or
  // folds it again; a press anywhere on a folded card opens it too. The one
  // opened grows from its name to its whole height and the one folded
  // shrinks back, as a row on the Containers page slides open:
  // each measured before the draw and after it.
  const openCard = key => {
    const moving = [...new Set([pjOpen, key])].filter(Boolean);
    const cardOf = k => document.querySelector(`.pane .doc.on .projtab .pcard[data-pkey="${CSS.escape(k)}"]`);
    const was = new Map(moving.map(k => [k, cardOf(k)?.getBoundingClientRect().height || 0]));
    pjOpen = pjOpen === key ? "" : key;
    drawProjects(state.projects);
    if (noMotion()) return;
    for (const k of moving){
      // A tween still running from the press before (a second press while
      // the first card grew) holds the height where it is: measured under
      // it, where it was and where it goes read the same and nothing moved.
      // It is canceled and this one starts from where the card was seen.
      const c = cardOf(k), from = was.get(k);
      c?.getAnimations().filter(an => JSON.stringify(an.effect?.getKeyframes?.() || []).includes('"height"')).forEach(an => an.cancel());
      const to = c?.getBoundingClientRect().height || 0;
      if (!c || !from || Math.abs(from - to) < 2) continue;
      c.animate([{height: `${from}px`, overflow: "hidden"}, {height: `${to}px`, overflow: "hidden"}],
                {duration: 220, easing: "cubic-bezier(.2,.7,.2,1)"});
    }
  };
  grid.querySelectorAll("[data-pjopen]").forEach(b => b.onclick = () => openCard(b.dataset.pjopen));
  const openFolded = e => { if (!e.target.closest("button, a, input, select, textarea")) openCard(e.currentTarget.dataset.pkey); };
  grid.querySelectorAll(".pcard[data-pkey]").forEach(c => { c.onclick = c.classList.contains("compact") ? openFolded : null; });
  grid.querySelectorAll("[data-kmark]").forEach(b => b.onclick = () => setArchived(b.dataset.kmark, b.dataset.on === "1"));
  grid.querySelectorAll("[data-open]").forEach(b => b.onclick = () => openNotebook(b.dataset.open));
}

function renderProjectsInto(i){
  const el = $("doc" + i);
  if (!el) return;
  const ps = projectList();
  // The surface once (docSurface: the bar band, the band list, the quiet
  // footer): its bar is the search, New project and the trash, and the grid
  // under it is what paints on every pass, so typing in the box is not
  // drawn over.
  if (!el.querySelector(".projtab")){
    const d = docSurface(i, "proj");
    d.setBar(`<input id="pjSearch" type="search" placeholder="name, branch or node" aria-label="narrow the spaces" autocomplete="off" spellcheck="false">
        <span class="sp"></span>
        ${viewSeg("pjview", pjView, "each space as a card", "one line per space, opening into its card")}
        <span class="actbar"><button type="button" id="bTrashTab" aria-label="the trash" title="spaces you deleted: still on disk under .trash, and still recoverable">${BIN}</button>
        <button type="button" class="primary" id="bNewProjTab" title="a space, by its name: its repositories are added on its card">${barSaid("New space", "New")}</button></span>`);
    el.querySelector(".projtab .docbarrow")?.classList.add("pjbar");
    drawHTML(d.list, `<div class="field pjjob" id="pjJob" hidden></div><div id="pjChips"></div><div class="field pgridband"><div id="pjGrid"></div></div>`);
    el.querySelector("#pjGrid").addEventListener("click", pjFadeArm, true);
    el.querySelector("#bNewProjTab").onclick = newProjectByName;
    el.querySelector("#bTrashTab").onclick = openTrash;
    const box = el.querySelector("#pjSearch");
    box.value = pjQuery;
    onTyping(box, () => { pjQuery = box.value; renderProjectsInto(i); });
    // Cards or List, kept for the next open; List opens with every
    // card folded.
    el.querySelectorAll("[data-pjview]").forEach(b => b.onclick = () => {
      pjView = b.dataset.pjview === "list" ? "list" : "cards";
      pjOpen = "";
      try{ localStorage.setItem("bb.pjview", pjView); }catch(e){ /* private mode */ }
      el.querySelectorAll("[data-pjview]").forEach(x => {
        x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", String(x === b)); });
      // ...each card tweening to its new size as its drawing fades through,
      // as the Containers page's Cards and List do
      // (the boxes popped to their size half way through the fade).
      morphThrough(".pane .doc.on .projtab #pjGrid .pcard[data-pkey]", () => renderProjectsInto(i), e => e.dataset.pkey);
    });
  }
  const grid = el.querySelector("#pjGrid");
  // New project and the trash are not drawn for an account whose roles do
  // not give them (what a role does not give is not
  // advertised); the server refuses them the same.
  setHidden(el.querySelector("#bNewProjTab"), state?.can?.create === false);
  setHidden(el.querySelector("#bTrashTab"), state?.can?.trash === false);
  // The project job (a clone, a first push) running or failed, its own
  // band above the grid, where its result will appear.
  const jb = el.querySelector("#pjJob"), jh = projectJobHtml();
  if (patch(jb, jh)) pJobWire();
  setHidden(jb, !jh);
  // The empty case says what to do: an empty workspace is exactly where
  // somebody is about to make their first project.
  if (!ps.length){
    // No coding agent comes with AerieOS: where none is installed, the one
    // who can install one is told where they are, once, here.
    const none = state.admin && !AGENTS.length;
    patch(grid, `<div class="empty">${state.admin ? "no space yet: New space makes one"
                                       : "no spaces are yours yet: an administrator grants them on the Users page"}${none
      ? `<br>A coding agent for a space's sessions, if you want one, is in <button type="button" class="link" data-pjagents>the Library's coding agents</button>.` : ""}</div>`);
    const ag = grid.querySelector("[data-pjagents]");
    if (ag) ag.onclick = () => openLibraryAgents();
    return;
  }
  // By name, a favorite where its name puts it: the Favorites chip is
  // what finds them. Sorted here rather than by the server, which reports
  // the directory order every other reader wants; each group, and the
  // ungrouped, keeps the order.
  const shown = ps.filter(p => projectMatches(p, pjQuery)).sort(byProjectName);
  // The ones in no group first, then each of this account's groups under
  // its name, by name; and the archived ones apart,
  // folded at the foot, their own fold whatever group they were in.
  // The chips count every space, whatever the search says, so what the
  // search hides is still counted (the chips rule): your favorites first,
  // then each group; one in force narrows the grid and the Archived fold
  // alike, an archived space being one like any other. A chip with nothing
  // under it is not drawn, and with none to draw neither is the band.
  const all = ps;
  const favs = all.filter(p => p.pinned).length;
  const groups = byProjectGroup(all).map(({group: g, list}) => ({key: g || "none", label: g || "No group", count: list.length}));
  const chips = [...(favs ? [{key: PJ_FAV, label: "Favorites", count: favs}] : []), ...(groups.some(c => c.key !== "none") ? groups : [])];
  if (pjChip && !chips.some(c => c.key === pjChip)) pjChip = "";
  const cb = el.querySelector("#pjChips");
  if (patch(cb, chips.length ? chipBar(chips, pjChip, "data-pjchip", all.length) : ""))
    cb.querySelectorAll("[data-pjchip]").forEach(c => c.onclick = () =>
      // The cards and the groups' headings, never a group's box itself: a
      // card in a group that moved slid twice as far, and a group left out
      // was copied whole over the grid.
      chipMove(() => document.querySelector(".pane .doc.on .projtab"), "#pjGrid .pcard, #pjGrid .pjgname",
               () => { pjChip = c.dataset.pjchip; pjChipMove = true; renderProjectsInto(i); pjChipMove = false; }));
  const inChip = p => !pjChip || (pjChip === PJ_FAV ? !!p.pinned : pjChip === "none" ? !p.group : p.group === pjChip);
  const live = shown.filter(p => !p.archived && inChip(p)), gone = shown.filter(p => p.archived && inChip(p));
  const grid_ = list => `<div class="pgrid${pjView === "list" ? " plist" : ""}">${projectCards(list)}</div>`;
  const html = byProjectGroup(live).map(({group: g, list}) => {
        if (!g) return grid_(list);
        // The pencil renames the group for this account alone: a group is a
        // person's own label, so it is never anybody else's to move.
        return `<section class="pjgroup" data-group="${esc(g)}" data-key="group:${esc(g)}"><h3 class="pjgname">${esc(g)} <span class="dim">${list.length}</span>${
          state.session ? "" : `<button type="button" class="eye bare" data-pjgrename="${esc(g)}" aria-label="Rename the group ${esc(g)}" title="Rename">${PENCIL}</button>`
        }</h3>${grid_(list)}</section>`;
      }).join("")
    + (gone.length ? docSection("projects", "archived", "Archived", `${gone.length} space${gone.length === 1 ? "" : "s"}`,
                                grid_(gone), {open: false, cls: "dim", fold: true}) : "");
  // Any rearrangement slides: a rename, a favorite, an
  // archive, a group, a project made or gone, another person's change on
  // the poll. Each card's place is read before the grid is drawn again, and
  // each that lands elsewhere slides there from it while the rest close up.
  const was = [...grid.querySelectorAll(".pcard[data-pkey]")].map(c => c.dataset.pkey);
  const now = [...String(html).matchAll(/<div class="pcard [^"]*" data-pkey="([^"]*)"/g)].map(m => m[1]);
  const moved = was.length > 0 && was.join("\n") !== now.join("\n");
  // A chip's press moves the cards itself (chipMove): the grid's own slide
  // on top of it played every card twice.
  const play = moved && !pjChipMove ? flip(() => grid.querySelectorAll(".pcard[data-pkey]"), el => el.dataset.pkey, 360) : null;
  // The card a press armed, faded through once its markup has moved, and
  // only where it stays: a card that moves slides rather than fading.
  const fc = pjFade && ps.find(c => c.key === pjFade.key);
  const fade = fc && projectCard(fc) !== pjFade.was && was.indexOf(fc.key) === now.indexOf(esc(fc.key));
  if (fc && projectCard(fc) !== pjFade.was) pjFade = null;
  let drawn = false;
  const draw = () => { drawn = patch(grid, html || `<div class="empty">nothing matches ${esc(pjQuery)}</div>`); };
  if (fade) fadeThrough(() => grid.querySelectorAll(`.pcard[data-pkey="${CSS.escape(fc.key)}"] > .pcface:not([inert])`), draw);
  else draw();
  if (drawn && play) play();
  // The card pressed on, moved, is followed on screen to where it lands:
  // measured once its slide is over, since while it slides it is drawn at
  // the place it left and a scroll then went nowhere.
  // A redraw during the slide (the poll's) starts a slide of its own and
  // cancels this one, whose end then came while the card was still drawn
  // where it left: each slide is waited out in turn, a few at most.
  if (drawn && moved && pjFollow && Date.now() < pjFollow.until && was.indexOf(pjFollow.key) !== now.indexOf(pjFollow.key)){
    const card = grid.querySelector(`.pcard[data-pkey="${CSS.escape(pjFollow.key)}"]`);
    const go = (left = 4) => {
      if (!card?.isConnected) return;
      const slide = card.getAnimations().find(a => /translate/.test(JSON.stringify(a.effect?.getKeyframes?.() || [])));
      if (slide && left > 0) slide.finished.then(() => go(left - 1), () => go(left - 1));
      else card.scrollIntoView({block: "nearest", behavior: noMotion() ? "auto" : "smooth"});
    };
    go();
    pjFollow = null;
  }
  if (drawn){
    wireSections(grid);
    wireProjectRows(grid);
    wireProjectCards(grid);
    grid.querySelectorAll("[data-pjgrename]").forEach(b => b.onclick = () => renameProjectGroup(b));
  }
  syncResumeMenu();
}

// A group renamed in a box under its heading, for every project in it;
// Enter saves, Escape leaves it as it was. Delete group, last on
// the box, takes the group away and its projects back to no group.
async function renameProjectGroup(btn){
  const was = btn.dataset.pjgrename, head = btn.closest(".pjgname");
  const got = await askInline(head, {label: `Rename ${was} to`, value: was, ok: "Rename",
                                     also: {key: "delete", label: "Delete group"}});
  if (got === null || got === was) return;
  const gone = got?.also === "delete";
  // Its spaces wear the new name, or none, on the press (projMarkNow).
  const had = new Set(Object.entries(state?.repos || {}).filter(([, r]) => r.group === was).map(([k]) => k));
  const named = to => (x, k) => { if (had.has(k)) x.group = to; };
  const j = await projMarkNow({lay: named(gone ? "" : got), back: named(was),
    send: () => postJSON("/api/project-group", gone ? {delete: was} : {rename: was, to: got}),
    landed: j => applyNow((x, k) => { x.group = (j.groups || {})[k] || ""; })});
  if (j.error) return;
  notify(gone ? `${was} is gone: its spaces are in no group` : `${was} is now ${got}`);
}

// Whether a session in this project may rebuild its dev instance: the
// project's own setting, off unless somebody turned it on, read from the
// poll rather than fetched so the checkbox is right on the first draw.
// The same three words the notebook's gates use (GATE_MODES), because it is
// the same question: how much of what a session wants to do happens without
// you. `deny` leads, as the default and as the safe end of the dial.
const DEVBUILD_MODES = [["deny", "deny"], ["ask", "ask me"], ["auto", "auto"]];

// What a project's dial says: one of the three words, deny unless a
// record says otherwise.
const devClaudeMode = name => {
  const v = (state?.projects || []).find(p => p.name === name)?.prefs?.devbuild;
  return DEVBUILD_MODES.some(([m]) => m === v) ? v : "deny";
};

// ---- the new-project dialog ------------------------------------------------
// One dialog, three modes: a new local repo, a clone, and linking a project
// to a git host. The host catalog and the agent's keys arrive per open from
// /api/pubkeys. Moved here from index.html with aerie map sections in hand: the
// dialog is the Projects feature's. Its fields, its submit and the name
// that follows the address are wired from index.html.

// No cursor is put in a field here, on open or on a tab switch. A dialog that
// focuses something raises the on-screen keyboard with it, which covers half
// of what it just opened, so the field is chosen by the person who wants to
// type in it. `focus` stays in PMODES because it is also the name of the
// field that mode leads with, which pDraw uses.
const PMODES = {
  init:  { title: () => pInto ? `Add a repository to ${projectName(pInto)}` : "New space", btn: "Create", focus: "pName",
           fields: ["pSrcField", "pNameField", "pVersionField", "pNodeField", "pGateField", "pArchiveField", "pAboutField"] },
  clone: { title: () => pInto ? `Add a repository to ${projectName(pInto)}` : "New space", btn: "Create", focus: "pUrl",
           fields: ["pSrcField", "pNameField", "pNodeField", "pGateField", "pUrlField", "pForgeField",
                    "pPushField", "pTokenField", "pKeyField"] },
  link:  { title: () => `Link ${projLabel(pLink)} to a git host`, btn: "Link", focus: "pUrl",
           fields: ["pUrlField", "pForgeField", "pLinkAuthField", "pKeyField",
                    "pTokenField"] },
};

let pMode = "init";

let pLinkAuth = "key";                   // how a link authenticates: key or token

let pLink = null;                        // the project being linked, if any

// The asker's own kept tokens for the address typed, as the server last
// answered (which of them the host says reach that repository, never a
// token): the address asked about, the rows, the entry picked ("" for a
// token typed here), and whether the person chose how a link authenticates,
// after which an offer no longer switches it for them.
let pKept = {url: "", host: "", rows: [], pick: "", seq: 0, timer: 0, auth: false};

// An address whole enough to ask about: a host and a repository under an owner.
const pKeptWhole = url => !!pUrlHost(url) && /[/:][^/:\s]+\/[^/:\s]+?\/?$/.test(url.trim());

// The address changed: what was offered for the last one is put away at
// once, and the new one is asked about when the typing rests.
function pKeptLater(){
  const url = $("pUrl").value.trim();
  if (url === pKept.url) return;
  clearTimeout(pKept.timer);
  pKept = {...pKept, url: "", host: "", rows: [], pick: "", seq: pKept.seq + 1};
  if (pMode !== "init" && pKeptWhole(url)) pKept.timer = setTimeout(pKeptAsk, 500);
}

// Which of my kept tokens reach this repository (POST /api/link, action
// kept). The first that does is picked; for a link, where the repository
// may not be made yet, the first the host still accepts is. A link then
// authenticates by token unless the person already chose a deploy key.
async function pKeptAsk(){
  const url = $("pUrl").value.trim(), seq = ++pKept.seq, gen = pGen;
  if (pMode === "init" || !pKeptWhole(url)) return;
  let j = null;
  try{ j = await postJSON("/api/link", {action: "kept", url, forge: pForgeOf(pUrlHost(url)) ? "" : pForgeId}); }catch(e){ return; }
  if (seq !== pKept.seq || gen !== pGen || !j || j.error) return;
  const rows = j.tokens || [];
  const first = rows.find(r => r.reaches === true)
    || (pMode === "link" ? rows.find(r => r.reaches === null && !r.locked) : null);
  pKept = {...pKept, url, host: j.host || "", rows, pick: first ? first.id : ""};
  if (pMode === "link" && first && !pKept.auth) pLinkAuth = "token";
  pDraw();
}

// The offer, above the token field: a row a kept token, with what the host
// said of it for this repository, and typing another as the last row. The
// field itself shows only while that last row is the pick.
function pKeptDraw(){
  const box = $("pKept"), rows = $("pTokenField").hidden ? [] : pKept.rows;
  box.hidden = !rows.length;
  const typing = !rows.length || !pKept.pick;
  $("pToken").hidden = !typing;
  $("pTokenField").querySelector(".whichperms").hidden = !typing;
  if (!rows.length){ if (box.innerHTML) box.innerHTML = ""; return; }
  const dead = r => r.reaches === false || r.locked;
  drawHTML(box, rows.map(r =>
    `<label class="ndcap"><input type="radio" name="pKeptPick" value="${esc(r.id)}"${r.id === pKept.pick ? " checked" : ""}${dead(r) ? " disabled" : ""}> `
    + `<span>Your ${esc(pKept.host)} token${r.login ? `, as ${esc(r.login)}` : ""}: <span class="dim">${esc(r.said)}</span></span></label>`).join("")
    + `<label class="ndcap"><input type="radio" name="pKeptPick" value=""${pKept.pick ? "" : " checked"}> <span>${
        pMode === "clone" ? "Another token, or none" : "Use another token"}</span></label>`);
}

let pInto = "";                          // the project a repository is added to

let pKeys = [];                          // the agent's public keys, per open

let pPat = false;                        // can https push authenticate (gh)?

// The host catalog, from the same fetch as the keys. Empty until it lands,
// which is why every reader goes through pForge() rather than indexing it.
let pForges = [];

let pForgeId = "git";

// What the operator has already said their own servers run, by host. Both
// forms ask which host only for an address on a server nobody has answered
// for yet: the second project from the same Gitea is not asked.
let pForgeHosts = {};

// The host the current pick was made for, so a fresh address gets a fresh
// question rather than the last one's answer.
let pAskedHost = "";

// An archive picked, or picked again: its name beside the button, and the
// brief put away, since the archive is where the project starts.
function pArchivePicked(){
  const f = $("pArchive").files[0];
  $("pArchiveName").textContent = f?.name || "none picked";
  if (f) $("pAbout").value = "";
  pDraw();
}

function pDraw(){
  const m = PMODES[pMode];
  $("pTitle").textContent = m.title();
  if (!$("pCreate").disabled) $("pCreate").textContent = m.btn;
  segPick(["pLocal", "pClone"], pMode === "init" ? "pLocal" : pMode === "clone" ? "pClone" : "");
  for (const f of ["pSrcField", "pNameField", "pVersionField", "pArchiveField", "pForgeField",
                   "pUrlField", "pLinkAuthField", "pPushField",
                   "pTokenField", "pKeyField", "pAboutField", "pGateField"])
    $(f).hidden = !m.fields.includes(f);
  // Into a project, its node and dials are the project's already.
  if (pInto){ $("pNodeField").hidden = true; $("pGateField").hidden = true; }
  // A brief says what to build from nothing; an archive is the start, so the
  // field goes once one is picked (the server refuses the pair as well).
  if (pMode === "init" && $("pArchive").files[0]) $("pAboutField").hidden = true;
  pDrawForge();
  // The deploy-key picker only appears when the agent actually holds keys:
  // an empty dropdown would be a question with no answers.
  if (!pKeys.length) $("pKeyField").hidden = true;
  // Linking: the switch decides which of the two fields is asked.
  if (pMode === "link"){
    segPick(["pLinkKey", "pLinkToken"], pLinkAuth === "key" ? "pLinkKey" : pLinkAuth === "token" ? "pLinkToken" : "");
    $("pKeyField").hidden = pLinkAuth !== "key" || !pKeys.length;
    $("pTokenField").hidden = pLinkAuth !== "token";
  }
  pKeptDraw();
  // What the token field is about: the address's own host, in both modes.
  const fg = pFg();
  $("pUrlHint").textContent = pMode === "link"
    ? `The repository to push ${projLabel(pLink)} to: an empty one, or one that already holds this space's history, which is added to and never replaced.`
      + ((fg.creates && pLinkAuth === "token") || (pPat && fg.id === "github" && pLinkAuth === "key")
         ? " One that does not exist yet is created, private." : "")
    : "A private repository needs a deploy key or token that already reaches it.";
  $("pNameHint").textContent = pMode === "clone"
    ? "The directory to clone into; change it to keep two checkouts of one repository."
    : "Anything a git host cannot use in a name becomes a dash.";
  $("pPushHint").textContent =
    "Off is read-only. It cannot be turned on later, and only one space may push to a repository.";
  $("pTokenHint").textContent = pMode === "link"
    ? `Used for ${projLabel(pLink)} only.` + (fg.creates ? ` Checked with ${fg.name} first.` : "")
    : "Leave empty for a public repository. Kept for this repository alone.";
  $("pToken").placeholder = fg.hint;
  $("pKeyHint").textContent =
    "The key used to push. Add the public key below to the repository's deploy keys."
    + (pPat && (pMode !== "link" || fg.id === "github") ? " With an access token configured, none works too."
       : pMode === "link" ? " No access token is configured for this host, so a key is required." : "");
}

// The source picker moves like the Dashboard | Terminal switch: the incoming
// fields slide in from the chosen tab's side (local is the left tab, clone
// the right), same 220ms ease, same reduced-motion gate: one vocabulary for
// every two-tab switch on the page. Scaled to the dialog: a few pixels, not
// a viewport, because the fields swap inside a box that is not moving.
// The host in an address, as typed: enough to tell a server the catalog
// names from one nobody has answered for. Not a validator: the server parses
// it properly, and this only decides whether to ask a question.
function pUrlHost(url){
  const u = (url || "").trim();
  let m = /^[a-z]+:\/\/(?:[^@/]+@)?([A-Za-z0-9][A-Za-z0-9.:-]*)/i.exec(u);
  if (!m) m = /^(?:[^@:/]+@)?([A-Za-z0-9][A-Za-z0-9.-]*):/.exec(u);
  return m ? m[1].toLowerCase() : "";
}

// Which catalog entry a host names itself as, or null when nobody has said.
const pForgeOf = host => {
  if (!host) return null;
  const bare = host.split(":")[0];
  return pForges.find(f => f.host && f.host.toLowerCase() === bare)
      || pForges.find(f => f.id === pForgeHosts[host]) || null;
};

function pDrawForge(){
  if ($("pForgeField").hidden) return;
  const sel = $("pForge");
  if (sel.dataset.built !== String(pForges.length)){
    drawHTML(sel, `<option value="" hidden>from the address</option>` + pForges.map(f =>
      `<option value="${esc(f.id)}">${f.dev ? devOpt(esc(f.name)) : esc(f.name)}</option>`).join(""));
    sel.dataset.built = String(pForges.length);
  }
  // One row under the address in both modes, always there, so nothing pops
  // up as the address is typed. The address is the
  // subject and the host is in it, so this is not a second place to type
  // one: the row reads the address back (GitHub names itself, a server
  // answered for once is remembered) and becomes a question only for a
  // server that does not name itself and nobody has answered for. The
  // hint says which it is, so a locked row says why it is locked.
  const host = pUrlHost($("pUrl").value), bare = host.split(":")[0];
  const named = pForgeOf(host);
  sel.disabled = !host || !!named;
  if (!host){
    sel.value = "";
    $("pForgeHint").textContent = "Read from the address above.";
  } else if (named){
    sel.value = named.id;
    $("pForgeHint").textContent = pForges.some(f => f.host && f.host.toLowerCase() === bare)
      ? `${host} names itself.`
      : `Answered before: ${host} runs ${named.name}.`;
  } else {
    // A server nobody has answered for starts on the entry that promises
    // nothing, not on GitHub: the question is what this one runs, and a
    // default that names a different server is an answer nobody gave.
    if (pAskedHost !== host){ pAskedHost = host; pForgeId = "git"; }
    sel.value = pForgeId;
    $("pForgeHint").textContent = `Which software ${host} runs. Asked once per server.`;
  }
  // The address box asks for the shape the push will use: linking by key
  // is ssh, by token https; a clone takes either and shows the ssh form.
  $("pUrl").placeholder = pMode === "link" && pLinkAuth === "token"
    ? "https://github.com/owner/repo.git" : "git@github.com:owner/repo.git";
}

function pSlide(){
  if (noMotion()) return;
  const dx = pMode === "clone" ? "18px" : "-18px";
  for (const f of PMODES[pMode].fields){
    const el = $(f);
    if (f !== "pSrcField" && !el.hidden)
      el.animate([{transform: `translateX(${dx})`, opacity: 0},
                  {transform: "none", opacity: 1}],
                 {duration: 220, easing: "ease"});
  }
}

// The picked entry, or a safe stand-in while the catalog is still in flight:
// the dialog draws before the fetch answers, and a placeholder that promises
// nothing is better than a draw that throws.
const PFORGE_NONE = {id: "", name: "the host", host: "", fixed: false,
                     hint: "an access token", about: "", creates: false};

const pForge = () => pForges.find(f => f.id === pForgeId) || pForges[0]
                     || PFORGE_NONE;

// The host the dialog is about: the address's own wherever it names itself
// or has been answered for, the picked entry for a server nobody has, and
// the entry that promises nothing while there is no address yet.
const pFg = () => {
  const host = pUrlHost($("pUrl").value);
  return pForgeOf(host) || (host ? pForge() : null)
      || pForges.find(f => f.id === "git") || PFORGE_NONE;
};

function pShowKey(){
  const k = pKeys.find(k => k.name === $("pKey").value);
  $("pPubWrap").hidden = !k;
  if (k) $("pPub").textContent = k.pub;
}

// Each open is a generation; closing bumps it too. Everything asynchronous:
// the pubkeys response, a slow clone's outcome: checks the generation before
// touching the dialog, so a request from a closed dialog can neither shut the
// one the operator just reopened nor write its error where the wrong flow
// will wear it. The outcome itself still surfaces, as a toast.
let pGen = 0;

let pFetch = null;                       // this open's /api/pubkeys, parsed

// ---- its form ----
// New space is one form over the dialog's own foot: where it comes
// from; its name beside the version a fresh tree starts at (the first commit,
// then VERSION at this number, as the Artifacts tab gives a first version;
// blank means neither); its node beside an archive to start
// from (unpacked before git init, uploaded on Create so a change of mind costs
// nothing, picked with a button of ours since the browser's own wears its
// skin); what Agents may starts on, said in a line; a clone's address, its
// host (a hostname does not say what runs on it, so the row reads the address
// back and asks only for a server nobody has answered for), whether to push
// (granted once and never revoked: one space per repository, since two copies
// pushing to one remote is how a branch races itself), how a link
// authenticates, a token for this repository alone (written in git's
// credential-store format under /config, named for the space and referenced
// from its .git/config alone) or a deploy key the agent holds (its public
// half shown to add on the host, the private half unreadable); and the brief
// a space started from nothing hands its first session (brief.py), hidden once
// an archive is picked, an archive being the start. Each cell keeps the id a
// mode shows or hides it by (pDraw).
function pDrawForm(){
  const at = document.querySelector('#pmodal [data-dlgform="space"]');
  if (!at) return;
  at.innerHTML = formBox({fields: [
    `<div class="fcell fwide" id="pSrcField"><span class="lbl" id="pSrcLabel">Source</span>
      <div class="pseg" role="group" aria-labelledby="pSrcLabel">
        <button id="pLocal" class="on" type="button">New repository</button>
        <button id="pClone" type="button">Clone a repository</button></div></div>`,
    `<div class="fcell fwide"><div class="fgrid pair">${
      formField("pName", "Name", `<input id="pName" maxlength="100" autocomplete="off" spellcheck="false" placeholder="e.g. my-app">
        <div class="hint" id="pNameHint"></div><div class="hint" id="pNamePreview" hidden></div>`, {attrs: `id="pNameField"`})}${
      formField("pVersion", "Starting version", `<input id="pVersion" value="0.1.0" maxlength="40" autocomplete="off" spellcheck="false" placeholder="0.1.0" inputmode="decimal">`,
        {attrs: `id="pVersionField"`, hint: "Committed as the space's first version. Leave it blank to commit nothing yet."})}</div></div>`,
    // Asked here, once: a space's commits carry an author, and an account
    // that has none yet gives it with its first space rather than on first
    // run, which asks nothing of a person who keeps no code here.
    `<div class="fcell fwide" id="pIdentField" hidden><div class="fgrid pair">${
      formField("pIdName", "Your name", `<input id="pIdName" type="text" autocomplete="name" placeholder="Ada Lovelace">`)}${
      formField("pIdEmail", "Your email", `<input id="pIdEmail" type="email" autocomplete="email" placeholder="ada@example.com">`,
        {hint: "Every commit carries them. Your Profile changes them later."})}</div></div>`,
    `<div class="fcell fwide"><div class="fgrid pair">${
      formField("pNode", "Node", `<select id="pNode"></select>`, {hidden: true, attrs: `id="pNodeField"`, hint: "Builds, tests, CI and agent sessions run there."})}${
      formField("pArchive", "Start from an archive", `<input id="pArchive" type="file" hidden accept=".zip,.tar,.tgz,.tar.gz,.tbz2,.tar.bz2,.txz,.tar.xz,application/zip,application/gzip,application/x-tar">
        <div class="filepick ctlline"><button type="button" id="pArchivePick">Choose an archive</button><span class="dim" id="pArchiveName">none picked</span></div>`,
        {help: "optional: zip or tar, unpacked into the new repository; a single top-level folder is dropped", attrs: `id="pArchiveField"`,
         hint: "zip or tar; a single top-level folder is dropped."})}</div></div>`,
    `<div class="fcell fwide" id="pGateField" hidden><span class="lbl">Agents may</span>
      <div class="sub dim">The defaults: auto for its notebook, its build and test fields and reports to AerieOS; ask for its container, a signed build, a release and its keys. Each is changed on the space's Settings.</div></div>`,
    formField("pUrl", "Repository", `<input id="pUrl" autocomplete="off" spellcheck="false" placeholder="git@github.com:owner/repo.git" data-ph-short="repository URL"><div class="hint" id="pUrlHint"></div>`,
      {wide: true, hidden: true, attrs: `id="pUrlField"`}),
    formField("pForge", "Host", `<select id="pForge"></select><div class="hint" id="pForgeHint"></div>`, {help: "what the server runs", hidden: true, attrs: `id="pForgeField"`}),
    `<div class="fcell fwide" id="pPushField" hidden><label class="ndcap"><input type="checkbox" id="pPush"> I want to push to this repository</label>
      <div class="hint" id="pPushHint"></div></div>`,
    `<div class="fcell fwide" id="pLinkAuthField" hidden><span class="lbl" id="pLinkAuthLabel">Authentication</span>
      <div class="pseg" role="group" aria-labelledby="pLinkAuthLabel">
        <button id="pLinkKey" type="button" class="on">Deploy key</button>
        <button id="pLinkToken" type="button">Access token</button></div></div>`,
    formField("pToken", "Access token", `<div id="pKept" class="keptrows" role="radiogroup" aria-label="which token" hidden></div><input id="pToken" type="password" autocomplete="off" spellcheck="false" placeholder="ghp_… or github_pat_…">
      <a class="link whichperms" href="/#/help/git-hosts" target="_blank" rel="noopener">Which permissions?</a><div class="hint" id="pTokenHint"></div>`,
      {help: "optional: a token for this repository alone, kept on the controller; a session can push with it but not read it", wide: true, hidden: true, attrs: `id="pTokenField"`}),
    formField("pKey", "Deploy key", `<select id="pKey"></select><div class="hint" id="pKeyHint"></div>
      <div id="pPubWrap" hidden><div id="pPub" tabindex="0" aria-label="the deploy key's public half"></div><button id="pCopy" type="button">Copy public key</button></div>`,
      {wide: true, hidden: true, attrs: `id="pKeyField"`}),
    formField("pAbout", "Brief", `<textarea id="pAbout" spellcheck="false" placeholder="What you want built, and anything the first session should know."></textarea>`,
      {wide: true, attrs: `id="pAboutField"`, hint: "The first session starts on this, and you can change it then."})]});
}

// What a new space starts on. Auto where what a
// session does lands in the notebook or the settings with its history and
// is undone in a press: the roadmap, bugs, rules, build and test, the
// design, the wiki (each page's history is kept), and a report to
// AerieOS's own tracker. Ask where it reaches
// past that: its container, which runs the project's code on a shared
// machine and publishes ports (ask rather than the deny a project has
// without a choice, so a session can propose a rebuild at all, having no
// docker of its own), a signed build, which leaves, and a signing key,
// which is an app's identity for good. Not asked in the dialog: sent
// with the space, said in its one line, and changed on its Settings.
const P_GATE_START = {gate: {roadmap: "auto", bugs: "auto", rules: "auto", settings: "auto", design: "auto", wiki: "auto"},
                      devbuild: "ask", sign: "ask", keys: "ask", release: "ask", report: "auto"};

function pOpen(mode){
  const gen = ++pGen;
  pMode = mode; pKeys = []; pPat = false; pDraw();
  $("pName").value = $("pUrl").value = $("pAbout").value = "";
  $("pToken").value = "";
  clearTimeout(pKept.timer);
  pKept = {url: "", host: "", rows: [], pick: "", seq: pKept.seq + 1, timer: 0, auth: false};
  pAskedHost = "";
  // Every open starts on the entry that promises nothing rather than on
  // whatever the last one picked: the pick is only ever an answer about a
  // server nobody has answered for, and a remembered one would be silent.
  pForgeId = "git";
  $("pPush").checked = false;
  pNameTyped = false;
  $("pNamePreview").hidden = true;
  $("pName").classList.remove("bad");
  $("pNamePreview").classList.remove("bad");
  // The select is emptied, not left as-is: a key picked during a previous
  // open must not ride along invisibly into this one's submit.
  $("pKey").innerHTML = "";
  $("pErrWrap").hidden = $("pPubWrap").hidden = true;
  unbusy($("pCreate"), PMODES[mode].btn);
  $("pmodal").hidden = false;
  // One size for a new repository and a clone (holdPanes).
  if (mode !== "link") holdPanes($("pmodal").querySelector(".box"), ["init", "clone"], k => { pMode = k; pDraw(); }, mode);
  else $("pmodal").querySelector(".box").style.height = "";
  pFillNode();
  $("pIdentField").hidden = mode === "link" || state?.git_ready !== false;
  $("pIdName").value = $("pIdEmail").value = "";
  // Fetched per open, not cached: keys change when the container restarts
  // with a new /secrets/ssh, and a stale list here would offer a key the
  // agent no longer holds. The submit handler awaits pFetch directly, so an
  // early Create still judges auth on the real answer, not the defaults.
  pFetch = getJSON("/api/pubkeys");
  pFetch.then(j => {
    if (gen !== pGen || !j) return;
    pKeys = j.keys || []; pPat = !!j.pat;
    pForges = j.forges || [];
    pForgeHosts = j.hosts || {};
    pTakenDirs = new Set(j.dirs || []);
    if (!pForges.some(f => f.id === pForgeId)) pForgeId = (pForges[0] || {}).id || "";
    drawHTML($("pKey"), optionList([["", `none: ${pPat ? "use the configured access token" : "public repository"}`],
                                      ...pKeys.map(k => k.name)]));
    pShowKey(); pDraw(); pNameShow();
  });
}

// The node picker on New project: the same list the settings dialog
// offers, fetched the first time it is needed. One node is picked for
// the person; several leave the choice open, with none as the last
// option rather than the first.
function pFillNode(){
  const sel = $("pNode"), wrap = $("pNodeField");
  if (!sel || !wrap) return;
  if (nodesList === null){
    const gen = pGen;
    loadNodes().then(() => { if (gen === pGen && !$("pmodal").hidden) pFillNode(); });
  }
  const pick = primaryNodes();
  const shown = !pInto && PMODES[pMode]?.fields.includes("pNodeField") && pick.length > 0;
  wrap.hidden = !shown;
  if (!shown){ sel.innerHTML = ""; return; }
  const was = sel.value;
  drawHTML(sel, pick.map(n => `<option value="${esc(n.id)}">${esc(n.name)}${
      n.config?.own ? " (this machine)" : ""}${n.live === false ? " (quiet)" : ""}</option>`).join("")
    + `<option value="">none: no builds, tests or sessions until one is picked</option>`);
  // Several: the node most projects are bound to, not none. A project born
  // with no node had nowhere to send its container and used to land on the
  // newest enrolled node instead.
  sel.value = pick.some(n => n.id === was) ? was
    : pick.length === 1 ? pick[0].id
    : pick.some(n => n.id === nodesDefault) ? nodesDefault : "";
}

// From first run and Getting started: the server makes a project of the
// same name around it. On a project's card it is Add repository, into that
// project, which keeps the project's node and dials and asks neither.
function openNewProject(){ pLink = null; pInto = ""; pOpen("init"); }

function openAddRepository(key, name = ""){
  pLink = null; pInto = key; pOpen("init");
  // Named for the space it was made for, as a person would have typed it;
  // the preview under the field says what a git host makes of it.
  if (name){ $("pName").value = name; pNameShow(); }
}

function openLinkProject(name){ pLink = name; pOpen("link"); }

function closeNewProject(){ pGen++; $("pmodal").hidden = true; $("pArchive").value = "";
  $("pArchiveName").textContent = "none picked"; $("pVersion").value = "0.1.0"; }

// A stale error must not survive a mode switch: "a name is required" makes
// no sense over a form that no longer asks for one.
const pSwitch = m => { if (pMode === m) return;
  pMode = m; $("pErrWrap").hidden = true; pDraw(); pSlide(); };

// What a typed name becomes. The server sanitizes for real; this is the same
// rule in the other language, so the operator can see the answer before
// pressing anything, and the two agreeing is checked by a test rather than
// hoped for. If they ever disagree the server wins, and the row that appears
// carries the name it actually made.
function pNameShow(){
  const raw = $("pName").value.trim();
  // Cloning with the field left empty takes the repository's name, so a
  // second copy is checked against THAT, not against an empty string. The
  // name shown follows GitHub's rule (ghName, registry.clean_name).
  const typed = raw || (pMode === "clone" ? repoOfUrl($("pUrl").value) : "");
  const eff = ghName(typed);
  // A name in use is no refusal: the new project gets a
  // directory of its own and is shown as Name-2 beside the first.
  // Repositories' names: a project with no repository has a row
  // too, and the server numbers a repository against repositories.
  const shown = new Set((state?.projects || []).filter(p => !p.work).map(p => String(p.label || p.name).toLowerCase()));
  let as = eff, n = 2;
  while (as && shown.has(as.toLowerCase())) as = `${eff}-${n++}`;
  // ...and the folder it gets, numbered when any project ever had it,
  // deleted for good included, so a new one never inherits an old one's
  // notebook or containers. Said here, before Create, rather than
  // found afterwards. The list rides on this open's /api/pubkeys.
  const base = pDirOf(typed);
  let dir = base, k = 2;
  const alike = new Set([...pTakenDirs].map(pAlike));
  while (dir && alike.has(pAlike(dir))) dir = `${base}-${k++}`;
  const numbered = !!dir && dir !== base && as === eff;
  const heldBy = numbered ? (state?.projects || []).find(p => pAlike(p.name) === pAlike(base))?.name || "" : "";
  const empty = !!raw && !eff;
  $("pName").classList.toggle("bad", empty);
  $("pNamePreview").classList.toggle("bad", empty);
  $("pNamePreview").hidden = !empty && as === typed && !numbered;
  $("pNamePreview").textContent = empty ? "A name needs at least one letter or digit in it"
    : as !== eff ? `${eff} is already a space's name, so this one is shown as ${as}`
    : numbered ? `Shown as ${as}, in the folder ${dir}: ${heldBy
        // A live project holding the folder is named, not called deleted
        // (rcclone-2 typed said a deleted project had it while it was
        // a live project's folder).
        ? `${projLabel(heldBy)} is in the folder ${base}`
        : `a deleted space had ${base}, and its notebook and containers stay its own`}`
    : `Shown as ${as}: names follow GitHub's rule, letters, digits, - _ and . only`;
}

// The folder a typed name becomes, before any number: projects.sanitize_name
// in this language (a leading dot, dash or underscore dropped, runs of
// dashes one).
function pDirOf(raw){
  return String(raw || "").trim().replace(/[^A-Za-z0-9._-]/g, "-").replace(/-{2,}/g, "-")
    .replace(/^[._-]+/, "").replace(/-+$/, "").slice(0, 100);
}

// The folders a new project may not have (registry.taken_dirs), lowercased,
// from this open's /api/pubkeys.
let pTakenDirs = new Set();
// What two folders share when their memories and conversations would
// (registry.alike): every character but a letter or a digit read as a dash.
const pAlike = s => String(s).toLowerCase().replace(/[^a-z0-9]/g, "-");

// The repository's own name out of a clone URL: the same rule the server
// falls back to when the name field is empty.
function repoOfUrl(url){
  const last = (url || "").trim().replace(/\/+$/, "").split(/[/:]/).pop() || "";
  return last.endsWith(".git") ? last.slice(0, -4) : last;
}

// The name follows the address until somebody types one. Tracked rather than
// guessed from emptiness: clearing the field is itself a choice, and refilling
// it on the next keystroke of the URL would fight whoever did it.
let pNameTyped = false;

// Create, clone or link: the dialog's one submit, wired to #pCreate by page-boot.js.
async function createProject() {
  // Captured at the click: the dialog can be closed, reopened and switched
  // to another mode while this request runs, and everything below must keep
  // talking about the flow the operator actually submitted.
  const mode = pMode, linkName = pLink, into = pInto, gen = pGen;
  const name = $("pName").value.trim();
  let url = $("pUrl").value.trim();
  const key = $("pKey").value;          // "" until this open's fetch offered any
  const file = mode === "init" ? $("pArchive").files[0] : null;
  const fail = m => gen === pGen
    ? ($("pErr").textContent = m, $("pErrWrap").hidden = false)
    : notify(`${mode === "link" ? projLabel(linkName) : name || mode}: ${m}`, true);
  if (mode === "init"){ if (!name) return fail("a name is required"); }
  else if (!url) return fail("a repository address is required");
  const ident = !$("pIdentField").hidden;
  const idName = $("pIdName").value.trim(), idEmail = $("pIdEmail").value.trim();
  if (ident && !(idName && idEmail && $("pIdEmail").checkValidity()))
    return fail("your name and email: every commit carries them");
  $("pErrWrap").hidden = true;
  const b = $("pCreate");
  busyFor(b, mode);
  try{
    // A push has to authenticate somehow; catching this before the round-trip
    // spares typing a URL into a flow that cannot finish. Judged on the
    // pubkeys answer itself: awaited, so an early Create is not judged on
    // the pre-fetch defaults. (The server refuses it too; this is just the
    // earlier of the two answers.)
    // A kept token picked is sent as its entry, never as a token; one typed
    // (the last row of the offer) is sent as itself.
    const account = !$("pTokenField").hidden && pKept.url === url ? pKept.pick : "";
    const linkToken = mode === "link" && pLinkAuth === "token" && !account ? $("pToken").value.trim() : "";
    const fg = pFg();
    // The pick is sent only when it was asked: for a server the address
    // names or one answered for before, the server reads the address.
    const forge = pForgeOf(pUrlHost(url)) ? "" : pForgeId;
    if (mode === "link" && pLinkAuth === "token" && !linkToken && !account)
      return fail("an access token for this space: a push has to authenticate somehow");
    if (mode === "link" && pLinkAuth === "key" && !key){
      const auth = await pFetch;
      // The container's PAT is GitHub's and covers nothing else, so it is not
      // an answer for a host it was never minted for.
      if (!(auth && auth.pat && fg.id === "github"))
        return fail((auth && auth.keys || []).length
          ? `no credential is configured for ${fg.name}: pick a deploy key, or switch to an access token`
          : `no deploy key is available for ${fg.name}: switch to an access token, or add a deploy key and try again`);
    }
    // The archive goes first, on its own: the create request is a small
    // JSON body and the upload is not, so the server spools the bytes and
    // hands back an id the create quotes.
    if (ident){
      const pj = await postJSON("/api/profile", {action: "save", profile: {full_name: idName, email: idEmail}});
      if (pj.error) return fail(pj.error);
    }
    let archive = "";
    if (file){
      busy(b, "Uploading");
      const uj = await postFile("/api/upload-archive?name=" + encodeURIComponent(file.name), file);
      if (uj.error) return fail(`upload failed: ${uj.error}`);
      archive = uj.id;
      busy(b, "Creating");
    }
    const j = mode === "link"
      ? await postJSON("/api/link", {name: linkName, url, forge,
                                key: pLinkAuth === "key" ? key : "",
                                token: linkToken, account})
      : await postJSON("/api/create", {name, mode, url, project: into, about: $("pAboutField").hidden ? "" : $("pAbout").value, archive,
                                node: $("pNodeField").hidden ? "" : $("pNode").value,
                                // A starting version, for a fresh tree only: a
                                // clone keeps the history it came with.
                                version: mode === "init" ? $("pVersion").value.trim() : "",
                                // A repository added to a space takes the space's.
                                ...($("pGateField").hidden ? {gate: null, devbuild: null, sign: null, keys: null, release: null, report: null} : P_GATE_START),
                                key: mode === "clone" ? key : "",
                                forge: mode === "clone" ? forge : "",
                                token: mode === "clone" && !account ? $("pToken").value.trim() : "",
                                account: mode === "clone" ? account : "",
                                push: mode === "clone" && $("pPush").checked});
    if (j.error) return fail(j.error);
    if (gen === pGen) closeNewProject();
    // Everything that touches the network is a background job now, and it is
    // accepted, not finished. The dialog gets out of the way and the Projects
    // card carries it from here, which is also what happens if this page is
    // closed a second later.
    // One pressed while another runs is queued behind it, never refused
    // (projects._start): said on the answer, and the running job's row
    // names it after that one.
    if (j.started){
      const named = j.name || linkName, ahead = state?.project_job?.running ? state.project_job.name || "" : "";
      if (ahead) notify(queuedSaid(named, ahead));
      else pJobSeen({running: true, kind: mode === "link" ? "link" : "clone", name: named, step: "starting", for: 0});
      pJobPoll();
    } else {
      notify(`${mode === "link" ? projLabel(linkName) : j.label || name || j.name} ${mode === "link" ? "linked" : "created"}: ${j.note || "ready"}`);
      refresh();                        // the new state, without waiting a poll
    }
  }catch(e){
    // The request may still be running server-side (a big clone or push
    // outlives a dropped connection), so say to look rather than blindly retry.
    fail("lost the connection; check the Spaces card before trying again");
  }finally{
    if (gen === pGen) unbusy(b, PMODES[pMode].btn);
  }
}
