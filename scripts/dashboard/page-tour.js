"use strict";
// ---- the tour --------------------------------------------------------
// The first time an account opens each page, a few steps about it, each a
// card beside the part of the page it is about, with Back, Next and Done;
// Skip tour ends it, and its box skips the tour on every page. Which pages
// an account has toured is the account's, kept on the server with its theme
// (users.own_prefs), so a phone does not start over; Show the tours again in
// About clears it.

// Each page's steps: `at` the part of the page it is about (the first of
// the selectors on screen, under the page's own pane), none for a step about
// the page as a whole. A step whose part is not on screen is left out.
const TOUR_PANE = "#pane0";
const TOUR_BAR = `${TOUR_PANE} .docbarrow:not([hidden]), ${TOUR_PANE} .vbar`;
// The Machines group's header: the node picker where the page's bar was.
const TOUR_MHEAD = ".pane .bar.grouped .phead";
const TOUR_SUB = `${TOUR_PANE} .bar .pseg`;
const TOUR_FIRST = `${TOUR_PANE} .dmcard, ${TOUR_PANE} details.sect, ${TOUR_PANE} .doclist > .row, ${TOUR_PANE} .doclist .row`;
const TOUR_STEPS = {
  home: [
    {say: "Welcome to AerieOS. Home is what the whole install is doing at a glance: what is running, what failed, and what wants your attention."},
    {at: "#rail, .railbar", say: "Every page is here, grouped. A group with several tools opens on the first and carries the rest along its top."},
    {at: "#jump", say: "Search jumps to a page, a space, a container or a node by name. Enter opens the first match."},
    {at: "#bBell", say: "The bell's number is how many things need you: what a session asks you to allow, and what is broken. To do under them can wait, such as an update due, and Recent is what happened lately."},
    {at: `${TOUR_PANE} .tiles, ${TOUR_PANE} .hometiles`, say: "Each number opens the page that holds it."},
    {at: "#pane1 .bar, .dockline", say: "The dock at the foot keeps the chat and your terminals and agents' sessions, whichever page you are on. Pull it up to work in one."},
  ],
  projects: [
    {say: "Every space you work on. A space holds one or more git repositories, each with its own notebook: a roadmap, bugs, tests, its containers and VMs."},
    {at: TOUR_BAR, say: "Search narrows the cards by name, branch or node. New space is at the right, and the trash beside it keeps the spaces you deleted."},
    // A page with no project yet shows an example card, as Containers and
    // VMs do; the three steps after it turn the card over, the example or
    // the first card on the page, and back again after.
    {at: `${TOUR_PANE} .pcard:not(.flipped) .pcfront`, sample: () => tourSampleProject(false), sampleKey: "project", part: true,
     say: "A space's card: its repositories with their branches, who has a session there, and Start agent. A repository's name opens its notebook; the star makes it one of your favorites, on Home, and the box beside it archives it. Edit turns the card over."},
    {at: `${TOUR_PANE} .pcard.flipped .pcback .pcrepo`, sample: () => tourSampleProject(true), sampleKey: "project", part: true, flip: true,
     say: "The back of the card. Each repository has a shell in it, its git host, a rename, a move to another space, and delete, which puts it in the trash."},
    {at: `${TOUR_PANE} .pcard.flipped .pcback .pcfoot`, sample: () => tourSampleProject(true), sampleKey: "project", part: true, flip: true,
     say: "Along the foot: your own color for the space, its group, the lock, Report bug and its settings. A space with nothing in it has Delete space here too."},
    {at: `${TOUR_PANE} .pcard.flipped .pcback .pcname`, sample: () => tourSampleProject(true), sampleKey: "project", part: true, flip: true,
     say: "The pencil renames the space. Each control saves its own change as you make it, so Back only turns the card over again."},
  ],
  notebook: [
    {say: "A space's notebook: everything about it in one place, shared by the people and the sessions working on it."},
    {at: `${TOUR_PANE} .nbtabs .nbgroups`, say: "Five groups: Overview (with your sessions here, what a session may do, and the settings), Plan (the roadmap and bugs), Code, Ship (artifacts, containers, VMs and Kubernetes) and Docs. Each opens its views in the row under it."},
    {at: `${TOUR_PANE} .phead, ${TOUR_PANE} .bar.proj`, say: "Start agent opens a session on this space; Shell a terminal in it. The menu holds its settings, its link and more."},
  ],
  findings: [
    {say: "Analysis is what the linters and the code map found across your spaces, worst first."},
    {at: TOUR_BAR, say: "Narrow it by space or by kind here."},
  ],
  files: [
    {say: "Files is what is on a node's pools, arrays and shares: open a folder, preview or download a file, upload, and rename, move or delete what you tick. A delete goes to the root's trash folder first."},
    {at: TOUR_MHEAD, say: "The node picked above is the one you are browsing. Only an administrator sees this page, and the system's own folders are never on it."},
  ],
  installed: [
    {say: "Installed is what a node has from the Library: its coding agents, toolchains, tool packs, skills packs and services, and what each is set to there."},
    {at: TOUR_MHEAD, say: "The node picked above holds here too. Open on a row, or Configure where it asks for anything, opens that thing's own page: your sign-in to an agent, a toolchain's system packages, a pack's or a service's settings."},
  ],
  // An installed thing's own page, reached from its row.
  thing: [
    {say: "One installed thing on one node: what it is there, and what you set for it. Back, at the top, returns to the page you opened it from."},
    {say: "Its sections are its kind's: an agent's facts, your sign-in and what you added to it; a toolchain's path and system packages; a pack's or a service's Configure, saved with Save."},
  ],
  // A space's own page, reached from its card's Settings.
  space: [
    {say: "One space's settings: its repositories, how it builds and tests, its releases, its files and snapshots, and what its agents may do. Back, at the top, returns to the page you opened it from."},
    {say: "Pick a section from the list beside them. Save at each section's foot keeps what you changed there, and Revert puts it back."},
  ],
  library: [
    {say: "The Library is everything an AerieOS installs or runs on a node: the coding agents, the toolchains for builds and tests, the tool packs, the services a node runs for the others, the apps a NAS runs, and the apps for your own machines."},
    {at: TOUR_MHEAD, say: "Pick the node here; it holds across the Library, the Emulator and the Phone. Check for updates reads what is newer; Add your own brings in a tool pack or an app of yours, looked at before it is kept."},
    {at: `${TOUR_PANE} .libsearchrow`, say: "It opens on shelves: what is on this node, then some of each kind, with All for the rest. The search, a kind or a topic makes it one list instead."},
    {at: `${TOUR_PANE} .lcard`, say: "Each card says its tier, what is installed and whether a newer one is out, with Install or Software update on it; Details opens its own page with the whole description."},
  ],
  // A Library entry's own page, reached from its card's Details.
  entry: [
    {say: "One entry of the Library: what it is in full, where it comes from, what it asks for and what installing it does. Back, at the top, returns to the page you opened it from."},
    {say: "Its one verb is at the right of its head, as on its card: Install, Software update, Manifest update, New container or Download. What is set for it on a node is on the Installed page."},
  ],
  emulator: [
    {say: "The Android emulator on a node: the system images it holds and the virtual devices made from them."},
    {at: TOUR_MHEAD, say: "The node picked above is the one the images install on. A device starts from its row, and a session drives it with aerie emu."},
  ],
  phone: [
    {say: "A real Android phone, connected to a node over wireless debugging: every command a session sends it waits for the phone's owner to allow it, unless they trust that session."},
  ],
  runner: [
    {say: "CI runners: a node registered with GitHub or Gitea so your space's workflows run on it."},
    {at: TOUR_MHEAD, say: "The node picked above is where the runner goes; add one with a token from the forge."},
  ],
  docker: [
    {say: "Containers: every space's containers on a node, grouped by space, with Up, Down, Rebuild and a Shell in the dock."},
    {at: TOUR_SUB, say: "Containers and VMs are the two tools of this group."},
    {at: TOUR_MHEAD, say: "Pick the node here; a sub-tab says when the node lacks what it needs."},
    {at: TOUR_BAR, say: "Search, and switch between cards and a list. New container and Check for updates sit at the right."},
    // Its rows by name: TOUR_FIRST matched an empty page's own notice, so
    // the example never came (on a phone).
    {at: `${TOUR_PANE} .dmtab .dmcard, ${TOUR_PANE} .dmtab > .tbl`, sample: () => tourSampleCard(), say: "A space's card: each container with its state, where it answers, and its buttons. The ⋯ menu holds the rest: Log opens what it prints in a tab of the dock, and Remove is last."},
  ],
  vms: [
    {say: "VMs: every space's virtual machines on a node with VM host installed, made from the cloud images of a dozen Linux systems."},
    {at: TOUR_MHEAD, say: "Pick the node here, as on Containers; the VMs sub-tab says when the node has no VM host."},
    {at: TOUR_BAR, say: "Search, and switch between cards and a list; the line over it counts the node's VMs, and the chips narrow them to one space's. New VM is at the right; a session can make one too, with aerie vm add, where the space's Make VMs setting allows it."},
    {at: `${TOUR_PANE} .vmtab [data-vm-key]`, sample: () => vmGroupsHtml([{key: "example/db", project: "example", name: "db", state: "running",
      os_name: "Debian 13", node_name: "your-node", vcpus: 2, mem_mb: 2048, disk_gb: 20, ip: "10.232.0.12", user: "builder",
      snapshots: ["clean"], screen: true}]),
     say: "Each VM says its state and how to ssh in. Snapshot keeps its state under a name, and Revert goes back to it."},
  ],
  nginx: [
    {say: "nginx: AerieOS's own reverse proxy on a node, putting your containers behind hostnames and certificates."},
    {at: TOUR_MHEAD, say: "The node picked above is the one nginx runs on. Deploy puts nginx on a node that has none yet, as Install on its card in the Library does."},
    {at: TOUR_FIRST, say: "The image comes first, with an update when one is out; then hostnames, routes and certificates, each a section. A route sends a hostname to a port a container publishes."},
  ],
  settings: [
    {say: "The controller's settings: how this AerieOS itself behaves, the room it keeps on the nodes among them. Each section says what it changes."},
    {at: `${TOUR_PANE} .snav, ${TOUR_FIRST}`, say: "Pick a section here. Its changes are saved with its own Save, never another's."},
  ],
  keys: [
    {say: "Keys: the install key, which seals what this AerieOS keeps, and everything kept under it. Save a copy of the key apart from /config; Change makes another and seals everything again."},
    {at: TOUR_FIRST, say: "Each person keeps a key store of their own on their Profile, for their agents' sign-ins and the forge tokens they link."},
  ],
  network: [
    {say: "Network: how this AerieOS is reached. Its address and port, what it is served over, where each node dials in from, and the hostname that reaches it from outside."},
    {at: `${TOUR_PANE} .snav, ${TOUR_FIRST}`, say: "Pick a section here: Connection sets http or https and its certificate; Reach from outside runs the home tunnel."},
  ],
  machine: [
    {say: "This controller: the release this AerieOS runs on its own computer, its updates and the older versions kept to boot. The computer as a node, its disks, its name and how it restarts, is on the Nodes page like every machine."},
    {at: `${TOUR_FIRST}, ${TOUR_PANE} .empty`, say: "Its sections are a node's: health, the spaces on it, its sessions, its features, storage and network, and the verbs at the end, reboot and power off among them."},
  ],
  audit: [
    {say: "Audit: who did what to this AerieOS, every change since the first day, newest first. Pick a person or a machine in the bar to read theirs alone."},
  ],
  scanners: [
    {say: "Scanners: AerieOS's own static analysis (Semgrep, Trivy, mobsfscan) on each node that holds spaces, run on one schedule; what they find is on the Analysis page."},
    {at: TOUR_FIRST, say: "The schedule first, then a section per node with Deploy, Run now, Update and Remove, and last the spaces nothing covers, each with why."},
  ],
  nodes: [
    {say: "Nodes are the machines your builds, tests, containers, VMs and sessions run on. The controller itself runs none of them."},
    {at: TOUR_MHEAD, say: "Pick a node here; it holds across every page of this group. Enroll node makes the script that adds a machine."},
    {at: TOUR_FIRST, say: "A node's sections: its health, the spaces on it, its sessions, its features, and the advanced verbs at the end."},
  ],
  clusters: [
    {say: "Kubernetes: the clusters your spaces may deploy to, and what runs on each, each added once from a kubeconfig. Its credential is kept sealed on the controller and never shown again."},
    {at: TOUR_FIRST, say: "Each cluster is a section: its version and nodes ready on the heading, a table of its namespaces inside, with the space that owns each and what runs there, and Test, Rename and Forget at its foot."},
  ],
  storage: [
    {say: "Storage: what every node's disks hold, by space and by kind, and where the room is going."},
  ],
  sessions: [
    {say: "Every agent's session and terminal open, on every node: who is working where, and whether each is busy, waiting or asking."},
  ],
  jobs: [
    {say: "Jobs: every build, test, install and system job sent to a node, with its log."},
    {at: `${TOUR_PANE} .chips[data-chips="data-jbshow"]`, say: "Narrow the list to what is running, failed or waiting here."},
    {at: TOUR_SUB, say: "Schedules, beside Jobs, runs a command on a node at the times you set, each run a job here."},
  ],
  schedules: [
    {say: "Schedules: commands run on a node at the times you set, as cron runs them. Each run is a job, with its log on the Jobs page."},
    {at: `${TOUR_PANE} #bSchedNew`, say: "New schedule is here. The static analysis scan is the Scanners page's, opened from the Scanners' row on Installed."},
    {at: `${TOUR_PANE} .schedrow, ${TOUR_PANE} .empty`, say: "Each schedule says when it runs, where and as whom, and how its last run went. Run now runs it once."},
  ],
  users: [
    {say: "Users: the accounts that sign in here, and the roles each holds."},
    {at: `${TOUR_PANE} #uAddOpen`, say: "Add user is here. A new account holds no role until you give it one."},
  ],
  roles: [
    {say: "Roles: what an account may read and change, area by area, on its spaces or everywhere."},
  ],
  profile: [
    {say: "Your profile: your name and email for commits, your password, your theme, and the devices signed in as you."},
  ],
  help: [
    {say: "AerieOS's own documentation, with a search across it."},
  ],
};

let tourKind = "", tourI = 0, tourSteps = [];
const tourAsked = new Set();
let tourWait = null, tourTries = 0;   // a tour held by a page still loading, asked again shortly

function tourSeen(){ return new Set(state?.tour?.seen || []); }

// Called after the panes are drawn: the page in front, toured once.
function tourSoon(kind){
  // A step's example, put back after a draw of the page wiped it.
  if (tourKind && tourSteps[tourI]?.sample && !$("tourSample") && tourKind === kind) return tourDraw();
  // Another page come on show: the tour of the one left is put away, not
  // counted as seen, so that page tours on the next visit and this one now.
  if (tourKind && kind && tourKind !== kind) tourLeft();
  // AERIE_NO_TOUR: a page the test harness or the README's pictures opened.
  if (!kind || !TOUR_STEPS[kind] || !state?.me || state?.tour?.off || tourKind || window.AERIE_NO_TOUR) return;
  if (tourSeen().has(kind) || tourAsked.has(kind)) return;
  // The welcome panel first, and no tour over another dialog: the next draw
  // asks again once it is closed.
  if (document.querySelector(".modal:not([hidden])")) return;
  // ...nor over a placeholder: the page's own draw, once its data has
  // landed, asks again (the tour pointed at shimmer).
  if (tourLoading()) return tourRetry(kind);
  // ...nor over the setup page, which is the whole page until Finish: a new
  // owner's first look was Home's tour over its four steps.
  if (setupNeeded()) return;
  tourAsked.add(kind);
  // ...and only if the page is still the one in front by then.
  setTimeout(() => { if (tabOf(panes[0])?.kind === kind) tourStart(kind); else tourAsked.delete(kind); }, 700);
}

// The part a step is about: its selectors tried in the order written (the
// page's own order would pick a node's whole row over its first section),
// the first that is on screen.
function tourTarget(sel){
  if (!sel) return null;
  const shown = e => { const r = e.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== "hidden"; };
  for (const one of sel.split(",")){
    const hit = [...document.querySelectorAll(one.trim())].find(shown);
    if (hit) return hit;
  }
  return null;
}

// Whether the page in front is still its placeholder, or the page is still
// booting: a boot draws the saved front tab before it lands on Home, and a
// tour asked for in between toured Projects instead.
// Only a placeholder that shows counts: the Containers page keeps one in
// each section it reads when opened, and a tour that waited for those never
// came.
function tourLoading(){
  return document.body.classList.contains("booting")
    || [...document.querySelectorAll(".doc.on .skel, .doc.on .loading, .doc.on .sk-b")].some(e => e.checkVisibility());
}
// A page that draws once and then sits (paint writes only on change) never
// asks again after its data lands, so a tour held by its placeholder asks
// again itself for a while: Show the tours again waited for a reload.
function tourRetry(kind){
  clearTimeout(tourWait);
  if (++tourTries > 20) return;
  tourWait = setTimeout(() => tourSoon(tabOf(panes[0])?.kind), 500);
}
function tourStart(kind){
  // Still the page in front, and nothing over it: a tour asked for a page
  // left meanwhile waits for that page's next visit.
  if (tourKind || document.querySelector(".modal:not([hidden])") || setupNeeded() || tourLoading() || tabOf(panes[0])?.kind !== kind){
    tourAsked.delete(kind);
    if (tourLoading() && tabOf(panes[0])?.kind === kind) tourRetry(kind);
    return;
  }
  tourTries = 0;
  // A step about a row the page has none of yet keeps its place with an
  // example of one: an empty Containers or VMs page.
  tourSteps = TOUR_STEPS[kind].filter(s => !s.at || s.sample || tourTarget(s.at));
  if (!tourSteps.length) return;
  tourKind = kind;
  tourI = 0;
  let ring = $("tourRing"), card = $("tourCard");
  if (!ring){
    ring = document.createElement("div");
    ring.id = "tourRing"; ring.className = "tourring";
    document.body.appendChild(ring);
    card = document.createElement("div");
    card.id = "tourCard"; card.className = "tourcard";
    card.setAttribute("role", "dialog"); card.setAttribute("aria-live", "polite");
    document.body.appendChild(card);
    window.addEventListener("resize", () => { if (tourKind) tourDraw(); });
    document.addEventListener("keydown", e => {
      if (!tourKind) return;
      if (e.key === "Escape") tourEnd(false);
      else if (e.key === "ArrowRight") tourGo(1);
      else if (e.key === "ArrowLeft") tourGo(-1);
    });
  }
  tourDraw();
}

// An example of what a step is about, put on the page while the step shows
// and taken away after: drawn by the page's own renderer where it has one,
// inert, and marked as an example.
function tourSample(s){
  // The same example from step to step (the project card's) stays, and
  // turns over for a step about its back rather than being drawn again.
  const was = $("tourSample");
  if (was && s?.sampleKey && was.dataset.key === s.sampleKey){
    const c = was.querySelector(".pcard"), turn = !!s.flip !== c?.classList.contains("flipped");
    c?.classList.toggle("flipped", !!s.flip);
    was.dataset.turning = turn ? "1" : "";
    return was;
  }
  was?.remove();
  if (!s?.sample || (s.at && tourTarget(s.at))) return null;
  // The page on show's, not the first the pane keeps: after Home, the
  // example went into Home's hidden page and the ring wrapped an empty box
  // over the VMs page.
  const doc = document.querySelector(`${TOUR_PANE} .doc.on .doctab`) || document.querySelector(`${TOUR_PANE} .doctab`);
  if (!doc) return null;
  const box = document.createElement("div");
  box.id = "tourSample"; box.className = "toursample"; box.inert = true;
  if (s.sampleKey) box.dataset.key = s.sampleKey;
  drawHTML(box, `<div class="field"><span class="pill note">example</span> <span class="sub">what one looks like once there is one</span></div>${s.sample()}`);
  const bar = doc.querySelector(":scope > .docbarrow, :scope > .vbar");
  if (bar) bar.after(box); else doc.prepend(box);
  return box;
}
// An example project's card in the Projects page's own markup, on its front
// or turned over to its back.
function tourSampleProject(back){
  const ic = (icon, label, extra = "") => `<button type="button" class="eye bare" aria-label="${label}"${extra}>${icon}</button>`;
  const fb = (icon, label) => `<button type="button" class="ic" aria-label="${label}">${icon}</button>`;
  return `<div class="field pgridband"><div class="pgrid"><div class="pcard pflip${back ? " flipped" : ""}">
    <div class="pcface pcfront"><div class="pcname"><span class="name">example</span><span class="sp"></span>
        <button type="button" class="eye bare pcmark pcfav">${STAR}</button><button type="button" class="eye bare pcmark">${ARCHIVE}</button></div>
      <div class="pcmeta"><span class="pcfacts"><span class="pid">P1</span> · your-node</span></div>
      <div class="pcrepos"><div class="pcrepo"><button type="button" class="namelink">example-web</button><span class="pcfacts"><span class="pbr">main</span></span></div></div>
      <div class="pcacts actbar"><button type="button">Start agent</button><button type="button">Add repository</button><button type="button">Edit</button></div></div>
    <div class="pcface pcback"><div class="pcname"><span class="name">example</span>${ic(PENCIL, "Rename")}
        <span class="sp"></span><span class="actbar"><button type="button">Back</button></span></div>
      <div class="pcrepos"><div class="pcrepo"><span class="name">example-web</span><span class="sp"></span>
        ${ic(TERM, "A shell")}${ic(LINK, "Its git host")}${ic(PENCIL, "Rename")}${ic(MOVE, "Move")}${ic(BIN, "Delete", ' data-danger="1"')}</div></div>
      <div class="pcacts actbar pcfoot">${fb(SWATCH, "Color")}${fb(TAG, "Group")}${fb(LOCK_OPEN, "Lock")}${fb(BUG, "Report bug")}${fb(GEAR, "Settings")}</div></div>
  </div></div></div>`;
}

// The card a step turned over on the page (a step with `flip`), turned back
// once the tour leaves those steps.
let tourFlipped = "";
function tourFlip(want){
  if (!want){
    const k = tourFlipped;
    tourFlipped = "";
    if (k && pjEditing.has(k)) flipCard(k);
    return false;
  }
  const card = document.querySelector(`${TOUR_PANE} .doc.on .pgrid .pcard[data-pkey]`);
  if (!card || card.classList.contains("flipped")) return false;
  tourFlipped = card.dataset.pkey;
  flipCard(tourFlipped);
  return true;
}

function tourSampleCard(){
  return `<section class="dmcard"><div class="field dmgroup" data-style="--gc:var(--accent)"><b>example</b></div>
    <div class="row stack2"><div class="grow"><div class="dmhead"><div class="dmid">
      <div class="name">web<span class="pill stat dmpill ok live">running</span></div>
      <div class="sub data dmorigin">nginx:1.31-alpine<span class="sep"></span>your-node</div>
      <div class="sub dmstate ok">answers at http://your-node:8080/</div></div>
      <div class="actbar dmacts"><button type="button">Shell</button><button type="button">Rebuild</button>
        <span class="more"><button type="button" class="moreb" aria-label="More">${DOTS}</button></span></div></div></div></div></section>`;
}

// A page that redraws itself on its own poll, not through the panes' draw
// (VMs), wiped a step's example and left the ring around where it had been:
// while a step with one shows, a redraw that takes it away puts it
// back and the ring with it.
let tourWatch = null;
function tourKeepSample(on){
  tourWatch?.disconnect();
  tourWatch = null;
  const pane = document.querySelector(TOUR_PANE);
  if (!on || !pane) return;
  let queued = false;
  tourWatch = new MutationObserver(() => {
    if (queued || !tourKind || $("tourSample") || tourTarget(tourSteps[tourI]?.at)) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; if (tourKind && !$("tourSample")) tourDraw(); });
  });
  tourWatch.observe(pane, {childList: true, subtree: true});
}

// The step drawn once a card has turned over: when its turn has ended, and
// no sooner than the turn takes. A count of milliseconds alone drew the ring
// around the part where it stood mid-turn, on a machine whose turn began
// late or ran long: narrower than the part and beside it.
function tourAfterTurn(){
  const go = () => { if (tourKind) tourDraw(); };
  setTimeout(() => {
    const turning = [...document.querySelectorAll(`${TOUR_PANE} .pcard > .pcface`)]
      .flatMap(f => f.getAnimations()).filter(a => a instanceof CSSTransition);
    if (turning.length) Promise.allSettled(turning.map(a => a.finished)).then(go);
    else go();
  }, 480);
}

function tourDraw(){
  const ring = $("tourRing"), card = $("tourCard");
  const s = tourSteps[tourI], last = tourI === tourSteps.length - 1;
  // A real card turned over for a step about its back, drawn once it has
  // turned; and turned back for any other step.
  if (!s.flip) tourFlip(false);
  else if (tourFlip(true)){ ring.hidden = true; return tourAfterTurn(); }
  // ...and a step's example ringed at the part the step is about.
  const box = tourSample(s);
  if (box?.dataset.turning){ box.dataset.turning = ""; ring.hidden = true; return tourAfterTurn(); }
  const el = (box && s.part && box.querySelector(s.at.replace(TOUR_PANE, "").trim())) || box || tourTarget(s.at);
  tourKeepSample(!!s.sample);
  drawHTML(card, `<div class="tourstep">${tourI + 1} of ${tourSteps.length}</div>
    <div class="toursay">${esc(s.say)}</div>
    <label class="ndcap tourall"><input type="checkbox" id="tourAll"> Skip the tour on every page</label>
    <div class="actbar"><button type="button" id="tourSkip">Skip tour</button><span class="sp"></span>
      ${tourI ? `<button type="button" id="tourBack">Back</button>` : ""}
      <button type="button" class="primary" id="tourNext">${last ? "Done" : "Next"}</button></div>`);
  card.hidden = ring.hidden = false;
  $("tourNext").onclick = () => tourGo(1);
  if ($("tourBack")) $("tourBack").onclick = () => tourGo(-1);
  $("tourSkip").onclick = () => tourEnd($("tourAll").checked);
  ring.hidden = !el;
  if (el){
    el.scrollIntoView({block: "nearest", inline: "nearest"});
    const r = el.getBoundingClientRect(), pad = 4;
    Object.assign(ring.style, {left: `${r.left - pad}px`, top: `${r.top - pad}px`,
                               width: `${r.width + pad * 2}px`, height: `${r.height + pad * 2}px`});
  }
  // A phone's is a sheet from the bottom; a desk's sits beside its part,
  // under it where there is room, over it where there is not, centered
  // when the step is about the whole page.
  card.classList.toggle("sheet", isPhone());
  if (isPhone()) { card.style.left = card.style.top = ""; card.removeAttribute("data-at"); }
  else if (!el) {
    card.style.left = `${Math.max(16, (innerWidth - card.offsetWidth) / 2)}px`;
    card.style.top = `${Math.max(16, (innerHeight - card.offsetHeight) / 3)}px`;
  } else {
    const r = el.getBoundingClientRect(), h = card.offsetHeight, w = card.offsetWidth;
    if (r.bottom + 12 + h < innerHeight){             // under it
      card.style.top = `${r.bottom + 12}px`;
      card.style.left = `${Math.min(Math.max(16, r.left), innerWidth - w - 16)}px`;
    } else if (r.top - h - 12 > 0){                     // over it
      card.style.top = `${r.top - h - 12}px`;
      card.style.left = `${Math.min(Math.max(16, r.left), innerWidth - w - 16)}px`;
    } else {                                            // a tall part (the rail): beside it
      const right = r.right + 12 + w < innerWidth;
      card.style.left = `${right ? r.right + 12 : Math.max(16, r.left - w - 12)}px`;
      card.style.top = `${Math.min(Math.max(16, r.top + 40), innerHeight - h - 16)}px`;
    }
  }
  $("tourNext").focus({preventScroll: true});
}

function tourGo(d){
  const next = tourI + d;
  if (next >= tourSteps.length) return tourEnd(false);
  if (next < 0) return;
  tourI = next;
  tourDraw();
}

// Ended: this page toured, and with the box ticked every page.
function tourEnd(all){
  const kind = tourKind;
  tourKind = "";
  tourFlip(false);
  tourKeepSample(false);
  $("tourCard").hidden = $("tourRing").hidden = true;
  $("tourSample")?.remove();
  if (!state?.me) return;
  const seen = [...new Set([...tourSeen(), kind])].slice(-64);
  state.tour = {seen, off: !!state?.tour?.off || all};
  // A poll already out answers with the list from before this: dropped, as
  // an action's own answer drops it.
  adoptSeq++;
  postJSON("/api/users", {action: "prefs", prefs: {tour_seen: seen, tour_off: state.tour.off}}).catch(() => {});
}

// A tour put away because its page was left: nothing is saved.
function tourLeft(){
  tourAsked.delete(tourKind);
  tourKind = "";
  tourFlip(false);
  tourKeepSample(false);
  $("tourCard").hidden = $("tourRing").hidden = true;
  $("tourSample")?.remove();
}

// Show the tours again: every page's, from the next one opened.
async function tourReset(){
  tourAsked.clear();
  state.tour = {seen: [], off: false};
  // ...and a reset the same way: a poll in flight put the old list back,
  // and the tours waited for a reload.
  adoptSeq++;
  const j = await postJSON("/api/users", {action: "prefs", prefs: {tour_seen: [], tour_off: false}});
  // ...and a poll sent while this was on its way read the list from before it.
  adoptSeq++;
  if (j.error) notify(j.error, true);
  else {
    state.tour = {seen: [], off: false};
    tourTries = 0;
    notify("The tours show again, on each page the next time you open it");
    // ...starting with the page in front, without waiting for a draw.
    tourSoon(tabOf(panes[0])?.kind);
  }
}
