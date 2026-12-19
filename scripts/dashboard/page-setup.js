"use strict";
// ---- first run: the setup page ---------------------------------
//
// After the owner is made, the page is this until Finish: what a new owner
// has to do, each a card with its state and its own action, at the page's
// reading width with nothing beside it (the panel over half a Nodes page,
// six storage paths and an idle timeout ahead of the one step that blocks,
// read as anything but a start). A node first, which cannot wait: nothing
// runs without one, and Finish is refused by the server too until one is
// enrolled and answering. On the controller's own machine, its disks next,
// which can wait: Home keeps them in its Getting started card until done.
// The rest (a space, a coding agent, apps) is offered after them as links,
// none of it asked: the name and email a commit carries are asked when a
// first space is made. Where what grows is kept and when an idle session
// ends have working defaults, under Controller settings.

let setupSig = "", setupNodesAt = 0;

function setupNeeded(){
  return state?.settings?.settings?.setup_done?.value === false;
}

// A node enrolled, answering and running sessions, from the Nodes tab's
// list. Not a hosting-only one: it holds no code and runs no sessions, so a
// project has nowhere to work or to build its container.
// That is also why the first node reaches the controller over the
// LAN or WireGuard, never only through a public hostname.
function setupNode(){
  const own = setupOwn();
  return (nodesList || []).find(n => n.kind === "agent" && n.state === "online" && n.live !== false
                                     && !n.config?.host_only && (!own || n === own)) || null;
}

// On a controller installed bare metal, its own machine, which the
// installer enrolled: the first node is that one, and Finish waits for it
// rather than for one the person enrolls. Told by the install's own marker
// (the status read's bare_metal), never guessed; where the installer made
// no node of it (--no-node), the step is the container's.
function setupOwn(){
  return ownMachineHere();
}

// Where each step stands, read from what the page already holds: the
// nodes list, the status read's git_ready and projects. Only a node is a
// step: a space, its commit identity and a coding agent are for software
// work, which nothing assumes is wanted (an install may be a NAS alone);
// first run names them as what may be added. Home's Getting started card
// reads the same, so the two never disagree.
function setupSteps(){
  const node = setupNode(), own = setupOwn();
  const waiting = !node && (own || (nodesList || []).find(n => n.kind === "agent" && n.state !== "retired" && !n.config?.host_only));
  return {
    node, waiting, own,
    git: state?.git_ready !== false,
    project: (state?.projects || []).length > 0,
  };
}

function drawSetup(){
  const on = setupNeeded();
  document.body.classList.toggle("firstrun", on);
  if (on) setupWalkArrive();
  const el = $("setupPanel");
  if (!on){
    if (!el.hidden){ el.hidden = true; el.innerHTML = ""; setupSig = ""; }
    return;
  }
  el.hidden = false;
  // The nodes list is the node step's whole state, and no page that reads it
  // is open while this is: asked again every few seconds, so a machine that
  // dials in turns its card to done without a reload.
  if (Date.now() - setupNodesAt > 5000){
    setupNodesAt = Date.now();
    loadNodes().then(() => drawSetup());
    if (setupWalking()) setupLandLoad();
  }
  const s = setupSteps();
  // On a machine that is its own controller, its disks are a step,
  // read again every few seconds until they are made.
  if (s.own && !setupDisksDone(setupDisks.own) && Date.now() - setupDisks.at > 5000) setupDisksLoad();
  const dk = setupDisks.own;
  // Drawn again only when what it shows has moved: a poll landing mid-type
  // would otherwise take what was typed with it.
  setupPlaceAuto(s);
  const sig = JSON.stringify([setupWalkSig(s), setupPlaceSig(s), setupDisks.making || "", s.node?.name || "", s.waiting?.name || "", s.waiting?.state || "", s.waiting?.live,
                              s.git, s.project, s.own?.reported?.console || null, ((s.node || s.own)?.jobs || []).map(j => [j.apply || "", j.step || "", Math.floor((Date.now() / 1000 - (j.started || 0)) / 60)]), !!s.own && [setupDisksSig(dk), (dk?.pools || []).length, dk?.array?.mount || "", (dk?.shares || []).length]]);
  if (sig === setupSig) return;
  setupSig = sig;
  // Patched into what is there: what was typed, a file picked and
  // the field being typed in stay where they were through the redraw.
  if (setupWalking()){
    patch(el, setupWalkHtml(s));
    setupFree(el);
    wireSetup(el, s);
    setupInOrder(el, s);
    return;
  }
  const card = setupCard;
  const nodeName = s.node ? esc(s.node.name) : "";
  const stick = setupStickOf(s);
  const placed = !stick || !!stick.ready || !!stick.projects_bound;
  let next = 2;
  // The steps after the first that are drawn, and of them the ones still
  // open: the line over Finish names only those, never a step already done.
  const disksDone = s.own && setupDisksDone(setupDisks.own);
  const steps = [s.own && !disksDone, stick && !placed, disksDone && !(setupDisks.own?.shares || []).length]
    .filter((open, i) => [s.own, stick, disksDone][i]);
  const open = steps.map((o, i) => o ? i + 2 : 0).filter(Boolean);
  const waits = !open.length ? "That is all AerieOS needs."
    : open.length === 1 ? `Step ${open[0]} can wait: Home keeps it until it is done.`
    : `Steps ${open.slice(0, -1).join(", ")} and ${open[open.length - 1]} can wait: Home keeps them until they are done.`;
  patch(el, `<div class="setuppage">
    <div class="setuphead">
      <div class="setuptitle"><h2>Set up AerieOS</h2>${setupTopActs(s)}</div>
      <p>AerieOS works on nodes: machines you enroll, where spaces are kept, built and worked on. One is all it needs to start.</p>
      <div class="setwalkask"><span class="grow">Moving a controller or an old system here?</span><button type="button" data-setwalk="move">Walk me through it</button></div>
    </div>
    ${s.own ? card(1, "This machine", !!s.node, !s.node, s.node
      ? `<p><b>${nodeName}</b>, the machine this controller runs on, is enrolled and answering: it is your first node${
          s.node.agent?.addr ? `, at ${esc(s.node.agent.addr)}` : ""}${s.node.reported?.timezone ? `, its clock on ${esc(s.node.reported.timezone)}` : ""}. Its name and time zone are set on the Nodes page, after Finish.</p>`
      : `<p>The machine this controller runs on is its first node, set up by the installer: ${
          s.own.state === "pending" ? "its agent is being installed and enrolled"
          : s.own.live === false ? "enrolled, and waiting for it to answer"
          : "enrolled, and setting up its sessions"}. This turns to done by itself.${
          s.own.live === false ? " If it stays here for more than a few minutes, restart the machine." : ""}</p>`,
      `<button type="button" data-setenroll${featureOff("enroll") ? " disabled" : ""}>Enroll another machine</button>`)
    : card(1, "Your first node", !!s.node, !!s.waiting, s.node
      ? `<p><b>${nodeName}</b> is enrolled and answering.</p>`
      : s.waiting
      ? `<p>Waiting for <b>${esc(s.waiting.name)}</b> to dial in: run its enroll script on the machine. This turns to done by itself.</p>`
      : `<p>A sandbox VM made for it, or a machine you already have, on this network or reached over the internet.</p>${deadWhy(featureOff("enroll"))}`,
      s.node ? "" : `<button type="button" data-setvm${featureOff("enroll") ? " disabled" : ""}>New VM</button><button type="button" class="primary" data-setenroll${featureOff("enroll") ? " disabled" : ""}>Enroll node</button>`)}
    ${s.own ? setupDisksCard(next++) : ""}
    ${stick ? setupPlaceCard(next++, s, false) : ""}
    ${s.own && setupDisksDone(setupDisks.own) ? setupSharesCard(next++) : ""}
    <div class="setfinish">
      <p class="dim">${s.node ? waits : "Finish opens once your node answers."}
        Storage and the idle timeout have working defaults, under Controller settings.</p>
      <p class="dim">The rest is yours to add when you want it, here or later: a <button type="button" class="link" data-setproject${placed ? "" : " disabled"}>space</button>
        for software work, whose sessions a coding agent from <button type="button" class="link" data-setagents>the Library</button> can run;
        apps, toolchains and services from the same Library.${placed ? "" : ` <span class="bad setwhy">A space waits until the spaces have a place, in step 3.</span>`}</p>
      ${state?.count?.on === false ? "" : `<p class="dim setcount">This install is counted: once a week it tells aerieos.org which release it runs, and nothing that names it or you, the first time a day from now. Controller settings, Update checks, turns that off.</p>`}
      <div class="actbar"><button type="button" class="primary" id="setupFinish"${s.node ? "" : " disabled"}>Finish</button></div>
      <div class="hint bad" id="setupWhy" hidden></div>
    </div>
  </div>`);
  setupFree(el);
  wireSetup(el, s);
  setupInOrder(el, s);
}

// What a disk's row shows, for the redraw test: a disk's temperature and the
// like move on every read and are not the page's business.
// The two presses at the top of the page on a machine that is its own
// controller: off, and a login for its screen. Neither
// is a step, so neither waits for one. One job runs on a machine at a time,
// and either pressed while one runs is queued behind it by the server, not
// refused: so both stay live, a muted line under them saying so while one
// runs, and the press says it is queued and behind what (setupAhead).
function setupTopActs(s){
  if (!s.own) return "";
  const c = s.own.reported?.console;
  const dead = !s.node ? " disabled" : "", job = (s.own.jobs || []).find(j => j.apply);
  return `<div class="actbar">${c?.os ? `<button type="button" data-setconsole${dead}>${c.set ? "New console login" : "Generate console login"}</button>${
      helpIcon(`For this machine's screen or a KVM: the name admin, sudo gives root. ${c.open ? "Until setup ends that screen takes admin with no password; generating one ends that, and keeps a way in afterwards." : "Not your dashboard password."}`)}` : ""}<button type="button" class="danger" data-setoff${dead}>Shut down</button></div>${
      !s.node ? `<div class="sub dim setupwait">These wait for this machine's agent to answer.</div>`
      : job ? `<div class="sub dim setupwait">Pressed now, either is queued: this machine is ${esc(SETUP_JOB_WORDS[job.apply] || String(job.apply).replace(/-/g, " "))} first.</div>` : ""}`;
}
// Sixteen characters a person can read off a page and type at a KVM: no
// look-alikes, in fours.
function consoleLogin(){
  const abc = "abcdefghjkmnpqrstuvwxyz23456789", out = [];
  while (out.length < 16){
    for (const b of crypto.getRandomValues(new Uint8Array(32))) if (b < 248 && out.length < 16) out.push(abc[b % abc.length]);
  }
  return out.join("").replace(/(.{4})(?=.)/g, "$1-");
}
// What a press on the machine waits behind, said in one sentence, or "": the
// system job it is running (the band's words), which the server finishes first.
function setupAhead(n, what){
  const job = (n?.jobs || []).find(j => j.apply);
  return job ? `${what} is queued: ${n.name || "this machine"} is ${SETUP_JOB_WORDS[job.apply] || String(job.apply).replace(/-/g, " ")} first, and it follows once that has finished` : "";
}
async function setupGenerateConsole(b){
  const n = ownMachine();
  if (n?.reported?.console?.set && !await askYes("Make a new console login?\n\nThe password this machine has now stops working.", {title: "New console login?", verb: "Make a new one"})) return;
  const was = b.textContent;
  busy(b, "Generating");
  const password = consoleLogin();
  const ahead = setupAhead(n, "The console login");
  const j = await postJSON("/api/v1/nodes", {action: "console", id: n?.id || "", password});
  if (j.error){ notify(j.error, true); unbusy(b, was); return; }
  if (ahead) notify(ahead);
  await ask({title: "Console login", text: "At this machine's screen or a KVM, log in as admin with this password; sudo gives root. It takes a few seconds to reach the machine.\n\nIt is shown this once and never kept here, so note it now.",
             choices: [{label: "Done", value: true}], cancel: null, field: {value: password, label: "Password"}});
  await loadNodes();
}
async function setupShutDown(b){
  const n = ownMachine();
  if (!await askYes(`Shut ${n?.name || "this machine"} down?\n\nIt stays off until somebody switches it on. Setup picks up where it was when it starts again.`, {title: "Shut down?", verb: "Shut down"})) return;
  busy(b, "Shutting down");
  const ahead = setupAhead(n, "Shutting down");
  const j = await postJSON("/api/v1/nodes", {action: "poweroff", id: n?.id || ""});
  if (j.error){ notify(j.error, true); unbusy(b, "Shut down"); return; }
  notify(j.waits || ahead || "shutting down");
  await loadNodes();
}

function setupDisksSig(dk){
  return JSON.stringify([!!dk, !!setupDisks.made], null) + JSON.stringify((dk?.disks || []).map(d => [d.name, d.size_mb, d.model, d.serial, d.ssd, d.removable, d.system, d.holds, d.parts, d.by_id, d.smart?.health]));
}


function wireSetup(el, s){
  el.querySelectorAll("[data-setwalk]").forEach(b => b.onclick = () => setupWalkPick(b.dataset.setwalk));
  // The walk's steps are This machine's and Controller settings' own, so
  // their own wiring serves them; nothing here sends anything else.
  if (setupWalking()){ wireHeld(el); wireMove(el); }
  el.querySelectorAll("[data-setconsole]").forEach(b => b.onclick = () => pressing(b, () => setupGenerateConsole(b)));
  el.querySelectorAll("[data-setoff]").forEach(b => b.onclick = () => pressing(b, () => setupShutDown(b)));
  const vm = el.querySelector("[data-setvm]"), en = el.querySelector("[data-setenroll]");
  if (vm) vm.onclick = () => ndDialogs().openVm();
  if (en) en.onclick = () => ndDialogs().openEnroll();
  const ag = el.querySelector("[data-setagents]");
  if (ag) ag.onclick = () => openLibraryAgents();
  wireSetupDisks(el);
  const np = el.querySelector("[data-setproject]");
  if (np) np.onclick = () => openNewProject();
  $("setupFinish").onclick = setupFinish;
}

async function setupFinish(){
  const btn = $("setupFinish"), why = $("setupWhy");
  busy(btn, "Finishing");
  let j;
  try{
    j = await postJSON("/api/settings", {set: {setup_done: true}});
  }catch{ j = {error: "no answer from the dashboard"}; }
  if (j.error){
    unbusy(btn, "Finish");
    why.textContent = j.error;
    why.hidden = false;
    return;
  }
  setupSig = "";
  // Home, where what is left of the four waits in its Getting started card.
  location.hash = "#/home";
  refresh();
}

// A step of the setup page: its number, its title and its state as a pill, what
// it is, and its own action at the card's foot. `said` is a pill's word where
// a step has no state to read.
function setupCard(n, title, done, wait, body, acts = "", said = ""){
  const pill = said ? `<span class="pill note">${esc(said)}</span>`
    : done ? `<span class="pill ok">done</span>` : wait ? `<span class="pill note">waiting</span>` : `<span class="pill">to do</span>`;
  return `<section class="setstep${done ? " done" : ""}">
      <div class="setstephead"><span class="setnum">${n}</span><h3>${esc(title)}</h3>${pill}</div>
      <div class="setstepbody">${body}</div>${acts ? `<div class="actbar">${acts}</div>` : ""}</section>`;
}

// ---- where the projects and containers go ---------------------------------
//
// A stick keeps them off itself, so until a pool or a folder on the disks is
// named Docker and the VMs wait and no project can be made: a step of
// the first run of any stick, on a new start and on a move. On a new start the
// first pool made is named by itself, the fast one where there is one, since
// there is nothing to decide; the step says so, and offers the rest.
const setupStickOf = s => { const r = (s.node || s.own)?.reported?.os_stick; return r?.stick ? r : null; };
function setupPlaceSig(s){
  const n = s.node || s.own, st = setupStickOf(s);
  return st ? JSON.stringify([st.pool, st.ready, st.projects, st.projects_bound, (n?.reported?.pools || []).map(p => p.mount), n?.reported?.array?.mount,
                              (n?.reported?.adopted?.mounts || []).map(m => [m.where, m.mounted, m.ro]), (n?.jobs || []).map(j => j.apply)]) : "";
}
function setupPlaceCard(num, s, moving){
  const n = s.node || s.own, stick = setupStickOf(s), had = n?.reported?.adopted, old = !!(state?.firstboot?.adopt || had?.mounts?.length);
  const adopted = (had?.mounts || []).length > 0 && had.mounts.every(m => m.mounted);
  const placed = !!stick.ready || !!stick.projects_bound;
  const pick = stickPoolPick(n, stick, old && adopted ? "None of these disks can hold them: a data disk carries the old parity. Name a folder below, or add a disk."
    : "Nothing to pick yet: the step before gives this one its disks.");
  const roOnly = adopted && !had.writable && !(had.mounts || []).some(m => !m.ro);
  const moved = (n?.jobs || []).some(j => j.apply === "system-pool");
  if (!moving && !old) return setupCard(num, "Where the spaces and containers go", placed, moved || (!!stick.pool && !placed),
    placed ? `<p>Docker, the VMs, the toolchains and your spaces live on <b>${esc(stick.pool || stick.projects)}</b>, not on the stick.</p>`
    : moved ? `<p>Moving them to the pool. Docker and the VMs are stopped until it ends.</p>`
    : `<p>They write all day, so they live on a pool and never on the stick. This is done by itself when your first pool is made.</p>${
       (n?.reported?.pools || []).length ? pick : ""}`);
  const pool = stickPoolPick(n, stick, old && adopted ? "None of these disks can hold them: a data disk carries the old parity. Name a folder below, or add a disk."
    : "Nothing to pick yet: the step before gives this one its disks.", true);
  const folder = projectsFolderField(n, stick, !!state?.can?.admin, true);
  return setupCard(num, "Where the spaces and containers go", placed, false,
    `<p>They write all day, so they live on the disks and never on the stick.</p>
     <p><b>System pool</b>: where Docker, the VMs and the toolchains write; ${old ? "the old system's cache pool, usually" : "the pool you made in the step before"}.</p>
     <p><b>Spaces folder</b>: only if your spaces already sit on these disks, the folder they are in. Nothing is copied: its files are handed to AerieOS's account, and ${old ? "the old system" : "the system that had them"} cannot read them until they are given back.</p>
     ${moving ? "<p>The Spaces page stays empty until the controller lands: its list comes with the move.</p>" : ""}
     ${factGrid([["Docker and the VMs", stick.ready ? `on ${stick.pool}` : stick.pool ? `waiting for ${stick.pool} to mount` : "waiting for a system pool", {cls: stick.ready ? "ok" : "warn"}],
                 ["The spaces", stick.projects ? (stick.projects_bound ? `in ${stick.projects}` : `${stick.projects}, waiting for its disks`) : stick.ready ? `on ${stick.pool}` : "waiting for a pool or a folder",
                  {cls: stick.projects_bound || stick.ready ? "ok" : "warn"}]], "stickfacts")}
     ${roOnly ? `<div class="sub warn">These disks were adopted read only, with no writable pool, so nothing can go on them. Release them in the step before and adopt Writable, or add a disk.</div>` : ""}
     ${pool || folder ? `<div class="fgrid setpicks">${pool}${folder}</div>` : ""}`);
}
// The first pool of a new start named, once a press, so nobody has to know what
// a system pool is. Not on a move or with another system's disks: there it is
// the person's to pick.
let setupPlaceTried = "";
function setupPlaceAuto(s){
  const n = s.node, stick = setupStickOf(s);
  if (!n || !stick || stick.pool || stick.projects || setupWalking() || setupDisks.making || state?.firstboot?.adopt || !state?.can?.admin) return;
  if ((n.jobs || []).some(j => j.apply)) return;
  // Never a pool holding another install's folder: setting it aside is the person's press.
  const pools = (n.reported?.pools || []).filter(p => p.mount && !(stick.others || []).includes(p.mount));
  const arr = n.reported?.array?.mount, mount = (pools.find(p => p.name === "fast") || pools[0])?.mount || (arr && !(stick.others || []).includes(arr) ? arr : "");
  if (!mount || setupPlaceTried === mount) return;
  setupPlaceTried = mount;
  postJSON("/api/v1/nodes", {action: "system-pool", id: n.id, path: mount})
    .then(j => { if (j.error) notify(j.error, true); loadNodes().then(() => drawSetup()); });
}
// One machine's system jobs run one at a time, a second queued behind the
// first: each is sent when the last has ended, so one that fails stops the ones
// after it, the button saying how far along. The error to say, or "".
async function setupInTurn(calls, btn, word){
  for (const [i, c] of calls.entries()){
    if (calls.length > 1) busy(btn, `${word} ${i + 1} of ${calls.length}`);
    const j = await postJSON("/api/v1/nodes", c);
    if (j.error) return j.error;
    if (!j.job) continue;
    // Followed on the jobs revision, which moves with each of its steps, for
    // up to thirty minutes as before.
    const d = await revUntil("jobs", async () => {
      const d = await getJSON(`/api/v1/jobs?id=${encodeURIComponent(j.job)}`);
      return !d.state || ["succeeded", "failed", "canceled"].includes(d.state) ? d : null;
    }, {max: 30 * 60 * 1000});
    if (d && (d.state === "failed" || d.state === "canceled")) return `${d.error || "that job failed"}: its log is on the Jobs page, after Finish`;
  }
  return "";
}

// ---- moving here: the walk -----------------------
//
// A person switching a machine over met a page that spoke only of a new start,
// a door that named three pages it hid, and the order of things nowhere. So
// the first-run page has a second shape: what moving here takes, step by step,
// in the order it has to happen, each done in place with the same controls and
// the same wiring This machine and Controller settings have, each one's state
// read from the machine. On by itself where the stick's plan names disks;
// otherwise a press away. Which one is showing is this browser's.
let setupWalk = (() => { try{ return localStorage.getItem("bb.setupWalk") || ""; }catch(e){ return ""; } })();
let setupLand = null;
function setupWalking(){
  return setupWalk ? setupWalk === "move" : !!state?.firstboot?.adopt;
}
// The first page's answer, which its form's redirect carries: kept as a press
// on this page would be, and taken off the address.
function setupWalkArrive(){
  const to = new URLSearchParams(location.search).get("walk");
  if (to !== "move" && to !== "fresh") return;
  history.replaceState(null, "", location.pathname + location.hash);
  setupWalkPick(to);
}
function setupWalkPick(to){
  setupWalk = to;
  try{ localStorage.setItem("bb.setupWalk", to); }catch(e){ /* a private window: this page's memory is enough */ }
  if (to === "move") setupLandLoad();
  setupSig = ""; drawSetup();
}
function setupLandLoad(){
  return reading("setup.land", async () => {
    // A read that failed leaves what was read before: the step says it is waiting.
    const j = await getJSON("/api/move");
    if (!j.error) setupLand = j.land || null;
    drawSetup();
  });
}
// What the walk's steps show, for the page's own redraw test: a poll that moved
// none of it leaves what was typed alone.
function setupWalkSig(s){
  if (!setupWalking()) return "";
  const r = (s.node || s.own)?.reported || {}, st = r.os_stick || {};
  return JSON.stringify([setupWalk, setupLand, r.adopted?.writable, (r.adopted?.mounts || []).map(m => [m.where, m.mounted, m.ro]), r.pools?.length, r.array?.mount,
                         st.pool, st.ready, st.projects, st.projects_bound, state?.held?.held, (r.disks || []).length, ((s.node || s.own)?.jobs || []).map(j => j.apply),
                         state?.firstboot?.adopt ? 1 : 0, (s.node || s.own)?.live]);
}
function setupBootBack(had){
  return `Shut this machine down and boot the old system's stick. ${had?.writable
    ? "These disks were adopted writable, so the old system then takes a parity sync, which leaves its array unprotected until it ends."
    : "Its disks are as they were."}`;
}
function setupWalkHtml(s){
  const n = s.node || s.own, rep = n?.reported || {}, stick = rep.os_stick?.stick ? rep.os_stick : null;
  const had = rep.adopted, plan = state?.firstboot?.adopt;
  // Disks another system made: what the walk says of them, and only then. A
  // stick of any kind, a disk install and a container take the same walk,
  // with the steps they have.
  const old = !!(plan || had?.mounts?.length);
  const adopted = (had?.mounts || []).length > 0 && had.mounts.every(m => m.mounted);
  const placed = !stick || stick.ready || !!stick.projects_bound;
  const ld = setupLand;
  let i = 0;
  const cards = [];
  cards.push(setupCard(++i, "Have these with you", false, false,
    `<p>A controller moves with two things from the old one, both under Controller settings, Move this controller.</p>
     ${factGrid([["Move token", "shown once, when you press Prepare to move"],
                 ["The bundle", "Download the bundle, kept on the computer you are using now"],
                 ["This build", `${state?.image?.version || "unstamped"}. A move never lands on a build older than the one that packed it, so update here first if the old controller is newer`]], "stickfacts")}
     ${old ? `<p>If the old controller ran on this machine it is off now: its address does not answer, so the bundle is the only way. Prepare to move left one in the move folder of its config folder, on these disks, with what it held at that moment.</p>`
           : `<p>While the old controller still runs, its address is enough: the bundle is pulled from it, packed at that moment. If it is off, the bundle is the only way.</p>`}
     <p>If your spaces are already on disks this machine holds, leave the repositories unticked when you prepare: they are found where they are. Otherwise tick them, and they come with the bundle.</p>
     <p>Missing either one? ${old ? esc(setupBootBack(had)) : "Open the old controller."} Make them there, then come back.</p>
     ${old ? `<p>Not moving a controller, only the disks? Leave the controller step and press Finish at the foot of this page.</p>` : ""}`,
    "", "read first"));
  if (s.own) cards.push(setupCard(++i, "This machine", !!s.node, !s.node, s.node
    ? `<p><b>${esc(s.node.name)}</b> is answering${s.node.agent?.addr ? `, at ${esc(s.node.agent.addr)}` : ""}.</p>`
    : `<p>Its agent is coming up. The steps below need it, and this turns to done by itself.</p>`));
  const parts = n && (plan || had?.mounts?.length) ? adoptParts(n, {take: false}) : null;
  if (parts) cards.push(setupCard(++i, "The old system's disks", adopted, !s.node,
    `${adopted ? "" : `<p>Read only suits a trial: nothing is written to the data disks, and a pool stays writable either way. If your spaces are on the data disks and are to stay there, adopt Writable: a read-only disk cannot hold the spaces folder.</p>`}${parts.body}`));
  else if (s.own && !plan) cards.push(setupDisksCard(++i));
  if (n && stick) cards.push(setupPlaceCard(++i, s, true));
  const landing = !ld ? skRows(1)
    : !ld.fresh ? `<div class="sub warn">A move lands only on a fresh controller, and this one has other accounts or nodes already. Take those away first, or install again.</div>`
    : !ld.owner ? `<div class="sub warn">A move here is the owner's to land.</div>`
    : `<p>The moved controller's accounts, nodes, spaces and settings take this one's place, and this setup account goes with what was here, set aside and not deleted. Add no people or nodes here first: a move lands only on a fresh controller.${placed ? "" : " It waits for the step before."}</p>${moveLandBox(ld, true, !placed, old)}`;
  cards.push(setupCard(++i, "Land the controller", false, !placed, landing));
  // Said as sentences, a word in bold to find each by
  // (long values in a grid of two columns read as wonky).
  cards.push(setupCard(++i, "After it lands", false, false,
    `<p><b>Sign in</b> with an account the old controller had.</p>
     <p><b>Your nodes</b> follow by themselves once they can reach this address. Any that does not is listed on the Nodes page, with the one line to run on it${old ? "; a node that was a VM on the old system is off until its VM runs here" : ""}.</p>
     ${old ? `<p><b>Containers and VMs</b>: this machine's Containers page reads what the old system ran. Its containers come as a zip of compose files, each imported with New container; its VMs are defined there, a VM that was one of your nodes with them. Home keeps this until it is read.</p>` : ""}
     ${state?.held?.held ? `<p><b>Start</b>: no session starts until it is pressed, and nothing of the old system's disks is mounted until you adopt them. Press it once the disks are as they should be.</p>` : ""}`,
    state?.held?.held ? `<button type="button" data-heldstart>Start</button>` : "", "then"));
  cards.push(setupCard(++i, "If you go back", false, false, `${stick?.projects ? `<p><b>Do this first:</b> ${esc(stick.projects)} is the spaces folder, so the system that had it cannot read it. Press Let it go in the step above before you shut down. Already back on that system? Run this there as root:</p>
       <pre class="setcmd">bash ${esc(stick.projects)}/.aerieos-give-back.sh</pre>` : ""}
     <p>${old ? esc(setupBootBack(had)) : "Nothing here has touched the old controller."}</p><p>If you pressed Prepare to move on the old controller, press Forget it there, so its nodes stop expecting a new home. Once a move has landed the old controller stays read-only for good, and going back is another move.</p>`, "", "any time"));
  return `<div class="setuppage">
    <div class="setuphead">
      <div class="setuptitle"><h2>Moving here</h2>${setupTopActs(s)}</div>
      <p>The steps in the order they have to happen, each done on this page. ${old ? "Nothing on the old system's disks changes until a step says so." : "The old controller runs on, untouched, until the move lands."}</p>
      <div class="setwalkask"><span class="grow">Starting new, with nothing to bring?</span><button type="button" data-setwalk="fresh">Set up a new one instead</button></div>
    </div>
    ${cards.join("")}
    <div class="setfinish">
      <p class="dim">${s.node ? `Not landing a controller: Finish keeps this setup account as the owner and opens Home.${state?.me === "setup" ? " Its name is setup and its password the move token until you change them, under Users and in your Profile." : ""}${s.own ? " The Nodes page holds all of the above." : ""}` : s.own ? "Finish opens once this machine answers." : "Not moving after all? Set up a new one instead, above."}</p>
      <div class="actbar"><button type="button" id="setupFinish"${s.node ? "" : " disabled"}>Finish</button></div>
      <div class="hint bad" id="setupWhy" hidden></div>
    </div>
  </div>`;
}

// ---- the disks step -------------------------------------------
//
// What the disks are for and how many may fail, never RAID levels up front
// (what is best across NAS software, not the
// traditional Linux way of partitioning by hand). The layout is picked from
// the disks there and said with why; Advanced overrides it. Made with the
// Storage page's own calls (storage-pool, storage-array, storage-share), so
// there is one way to make storage, and offered again there for later.

// A disk this step may use: not the one the system runs from, not a stick.
const setupDiskFree = d => !d.system && !d.removable;
// The disks a stick's plan adopts: the old system's array,
// its parity and its pools, taken as they are on This machine under Disks
// from the stick and never offered here to erase (a person moving
// off their NAS saw every disk of it listed under Make it). A plan's id is
// the old system's name for the disk (MODEL_SERIAL), met by the serial or
// the by-id name.
// A pool is met by its disk where the plan names one (pools carry no
// id, and their disks were offered to erase), and a disk the plan sets
// apart (encrypted, degraded) is the old system's all the same.
function setupPlanned(){
  const a = state?.firstboot?.adopt || {}, w = a.want || {};
  return [...(w.data || []).map(x => ({...x, what: "data"})), ...(w.parity || []).map(x => ({...x, what: "parity"})),
          ...(w.pools || []).map(x => ({...x, id: x.id || x.disk_id || "", what: "pool"})),
          ...(a.skipped || []).map(x => ({...x, what: "apart"})),
          ...(a.degraded || []).map(x => ({...x, what: "apart", why: x.status}))].filter(x => x.id);
}
const setupDiskPlanned = (d, rows) => rows.find(x => x.id === d.serial || (d.serial && x.id.endsWith("_" + d.serial)) || (d.by_id && d.by_id.includes(x.id))) || null;
// The machine's free disks split: theirs (the plan's, each with its row of
// the plan) and mine (this step's to make something of).
function setupDiskSplit(n){
  const free = (n.disks || []).filter(setupDiskFree), planned = setupPlanned();
  const theirs = free.map(d => [d, setupDiskPlanned(d, planned)]).filter(([, p]) => p);
  return {theirs, mine: free.filter(d => !theirs.some(([x]) => x === d))};
}
// One that holds something now (a filesystem, a partition with one).
// What a disk or partition holds, in the agent's words: "nothing" is its word
// for nothing, as the Storage page and the pool and array jobs read it.
const setupHolds = x => !!x && x !== "nothing";
// ...and a disk with any partition at all counts, whatever the partition
// holds: an old array's parity is a partition with no filesystem, and was
// ticked to erase with no way to untick it.
const setupDiskHeld = d => setupHolds(d.holds) || (d.parts || []).length > 0;

// The plan for these disks: {main, fast, notes}. `main` is where the shares
// live, {kind: "zfs"|"array", layout, disks, parity, usable_mb, may_fail,
// grows}; `fast` the SSDs' pool by purpose beside hard disks,
// or null. `lose` is how many disks may fail (0, 1 or 2); `layout` an
// Advanced override ("", "mirror", "raidz1", "raidz2", "single", "array").
function setupDiskPlan(disks, {lose = 1, layout = ""} = {}){
  const free = (disks || []).filter(setupDiskFree);
  const hdd = free.filter(d => !d.ssd), ssd = free.filter(d => d.ssd);
  // Hard disks hold the shares where there are any; SSDs alone otherwise.
  const main = hdd.length ? hdd : ssd, fastSrc = hdd.length ? ssd : [];
  const sizes = main.map(d => d.size_mb || 0), min = Math.min(...sizes), max = Math.max(...sizes);
  const same = main.length > 0 && max <= min * 1.05;
  const n = main.length, notes = [];
  let kind = "zfs", lay = layout && layout !== "array" ? layout : "", parity = [];
  if (layout === "array" || (!layout && !same && n >= 2)) kind = "array";
  if (kind === "zfs" && !lay){
    lay = n === 1 ? "single" : n === 2 || lose === 0 ? (lose === 0 ? "single" : "mirror")
      : lose >= 2 && n >= 4 ? "raidz2" : "raidz1";
    if (lose >= 2 && n < 4 && n > 1) notes.push(`Two disks failing needs four or more of the same size; with ${n}, any one may fail.`);
  }
  if (kind === "array"){
    // The largest disks are parity, as parity must be at least as large as
    // any data disk; the rest hold data.
    const by = [...main].sort((a, b) => (b.size_mb || 0) - (a.size_mb || 0));
    const p = Math.max(1, Math.min(lose || 1, n - 1));
    parity = by.slice(0, p).map(d => d.name);
  }
  const data = main.filter(d => !parity.includes(d.name));
  const usable = kind === "array" ? data.reduce((a, d) => a + (d.size_mb || 0), 0)
    : lay === "mirror" ? min : lay === "raidz1" ? (n - 1) * min : lay === "raidz2" ? (n - 2) * min : sizes.reduce((a, b) => a + b, 0);
  const mayFail = kind === "array" ? parity.length : lay === "mirror" ? n - 1 : lay === "raidz1" ? 1 : lay === "raidz2" ? 2 : 0;
  if (n === 1) notes.push("One disk keeps no copy: if it fails, what is on it is lost. Backups to another machine are on the Storage page.");
  const out = {main: n ? {kind, layout: kind === "zfs" ? lay : "", disks: main.map(d => d.name), parity, usable_mb: usable, may_fail: mayFail,
                          why: kind === "array" ? "Your disks are different sizes: an array uses every one, its largest as parity, and grows a disk at a time."
                            : lay === "single" ? "One disk, used as it is." : "Your disks are the same size: ZFS checks every block and repairs one that rots from its copy.",
                          grows: kind === "array" ? "Add a disk of any size up to the parity disk's, one at a time."
                            : lay === "mirror" ? "Replace both disks with larger ones, or add another pair." : "Add another set of disks like these as a second group."} : null,
               fast: null, notes};
  if (fastSrc.length){
    const fsame = Math.max(...fastSrc.map(d => d.size_mb || 0)) <= Math.min(...fastSrc.map(d => d.size_mb || 0)) * 1.05;
    const flay = fastSrc.length >= 2 && fsame ? "mirror" : "single";
    out.fast = {kind: "zfs", layout: flay, disks: fastSrc.map(d => d.name), usable_mb: flay === "mirror" ? Math.min(...fastSrc.map(d => d.size_mb || 0)) : fastSrc.reduce((a, d) => a + (d.size_mb || 0), 0),
                may_fail: flay === "mirror" ? fastSrc.length - 1 : 0,
                why: "Your SSDs are a fast pool of their own for apps, VMs and spaces, never a cache"
                  + (flay === "single" ? ": with one SSD it is backed up to the main pool nightly." : ".")};
  }
  return out;
}

// What the step has been told, for this page's life: how many disks may
// fail, an Advanced layout, the disks holding something a person said to
// use, and the storage read it draws from (the own machine's row).
const setupDisks = {lose: 1, layout: "", use: new Set(), adv: false, own: null, at: 0, made: false, why: "", shareWhy: ""};
function setupDisksLoad(){
  return reading("setup.disks", async () => {
    setupDisks.at = Date.now();
    // A read that failed leaves the machine as it was last read, the card
    // and what was picked on it with it; with none read yet the card says
    // it is waiting.
    const j = await getJSON("/api/storage");
    if (!j.error) setupDisks.own = (j.nodes || []).find(n => n.own) || null;
    drawSetup();
  });
}
// Done once the machine holds a pool or an array, whoever made it.
const setupDisksDone = n => !!(n && ((n.pools || []).length || (n.array?.data || []).length || n.array?.mount));
const setupGB = mb => mb >= 1048576 ? `${(mb / 1048576).toFixed(1)} TB` : `${Math.round(mb / 1024)} GB`;

function setupDisksCard(num){
  const n = setupDisks.own;
  if (!n) return `<section class="setstep"><div class="setstephead"><span class="setnum">${num}</span><h3>Your disks</h3><span class="pill note">waiting</span></div>
    <div class="setstepbody"><p>Reading this machine's disks<span class="dots"></span></p></div></section>`;
  const head = (done, pill) => `<div class="setstephead"><span class="setnum">${num}</span><h3>Your disks</h3>${pill}</div>`;
  if (setupDisksDone(n)){
    const where = [...(n.pools || []).map(p => `the pool ${esc(p.name)}`), ...(n.array?.mount ? ["the array"] : [])].join(" and ");
    return `<section class="setstep done">${head(true, `<span class="pill ok">done</span>`)}<div class="setstepbody"><p>This machine stores on ${where}.</p></div></section>`;
  }
  const {theirs, mine: free} = setupDiskSplit(n);
  const facts = d => `<b>${esc(d.model || d.name)}</b> <span class="dim">${esc(setupGB(d.size_mb || 0))} · ${d.ssd ? "SSD" : "hard disk"} · serial ${esc(d.serial || "none")}</span>`;
  // The old system's disks: said whose they are, no box, nothing to press.
  const theirRow = ([d, p]) => `<div class="row setdisk theirs"><span class="grow">${facts(d)}
      <span class="sub note">${p.what === "apart" ? `the old system's ${esc(p.slot || "disk")}: not adopted (${esc(p.why || "set apart")}); nothing here touches it`
        : `the old system's ${esc(p.what === "pool" ? `pool ${p.name || ""}`.trim() : p.slot || p.what)}: adopted as it is, in the walk; nothing here touches it`}</span></span></div>`;
  if (theirs.length && !free.length){
    const nd = theirs.filter(([, p]) => p.what === "data").length, np = theirs.filter(([, p]) => p.what === "parity").length, npool = theirs.length - nd - np;
    const what = [nd ? `${nd} data disk${nd === 1 ? "" : "s"}` : "", np ? `${np === 1 ? "the parity disk" : `${np} parity disks`}` : "", npool ? `${npool} pool disk${npool === 1 ? "" : "s"}` : ""].filter(Boolean).join(", ");
    return `<section class="setstep">${head(false, `<span class="pill note">in the walk</span>`)}<div class="setstepbody">
    <p>Every disk here belongs to the system the stick's plan came from: ${esc(what)}. They are adopted as they are, nothing erased, and the walk does it. Nothing is made here.</p>
    <div class="rows">${theirs.map(theirRow).join("")}</div></div>
    <div class="actbar"><button type="button" class="primary" data-setwalk="move">Walk me through it</button></div></section>`;
  }
  if (!free.length) return `<section class="setstep">${head(false, `<span class="pill">later</span>`)}<div class="setstepbody">
    <p>No disk here but the one AerieOS runs from. Add disks and set them up on the Storage page, after Finish.</p></div></section>`;
  const use = d => !setupDiskHeld(d) || setupDisks.use.has(d.name);
  const plan = setupDiskPlan(free.filter(use), setupDisks);
  const row = d => `<div class="row setdisk"><label class="grow"><input type="checkbox" data-setdiskuse="${esc(d.name)}"${use(d) ? " checked" : ""}${setupDiskHeld(d) ? "" : " disabled"}>
      ${facts(d)}
      ${d.smart?.health === "failing" ? `<span class="pill bad">failing</span>` : ""}
      ${setupDiskHeld(d) ? `<span class="sub warn">holds ${esc(setupHolds(d.holds) ? d.holds : (d.parts || []).map(p => p.holds).find(setupHolds) || "a partition")}: kept unless you tick it, which erases it</span>` : ""}</label></div>`;
  const says = p => !p ? "" : `<div class="setplan"><p><b>${p.kind === "array" ? "An array" : p.layout === "single" ? "One pool" : `A ZFS ${esc(p.layout)}`}</b> of ${p.disks.length} disk${p.disks.length === 1 ? "" : "s"}${
      p.parity?.length ? `, ${p.parity.length} for parity` : ""}: <b>${esc(setupGB(p.usable_mb))}</b> to use, ${p.may_fail ? `any ${p.may_fail === 1 ? "one disk" : `${p.may_fail} disks`} may fail` : "no disk may fail"}.</p>
      <p class="dim">${esc(p.why)}${p.grows ? ` ${esc(p.grows)}` : ""}</p></div>`;
  const lose = [[0, "No copy: all the space"], [1, "One disk may fail"], [2, "Two disks may fail"]];
  const lays = [["", "As recommended"], ["mirror", "ZFS mirror"], ["raidz1", "ZFS raidz1"], ["raidz2", "ZFS raidz2"], ["single", "ZFS, one group"], ["array", "Array with parity"]];
  return `<section class="setstep">${head(false, `<span class="pill">to do</span>`)}<div class="setstepbody">
    <p>Where your files and AerieOS's own data will live. Nothing is written until you press Make it, which names every disk it erases first.${
      theirs.length ? " The old system's disks are adopted in the walk, not made into anything here." : ""}</p>
    <div class="rows">${theirs.map(theirRow).join("")}${free.map(row).join("")}</div>
    <div class="fgrid setfields">${formField("setLose", "How safe", `<select id="setLose">${optionList(lose.map(([v, w]) => [String(v), w]), String(setupDisks.lose))}</select>`)}${
      setupDisks.adv ? formField("setLayout", "Layout", `<select id="setLayout">${optionList(lays, setupDisks.layout)}</select>`) : ""}</div>
    ${says(plan.main)}${plan.fast ? says(plan.fast).replace("<b>A ZFS mirror</b>", "<b>A fast ZFS mirror</b>").replace("<b>One pool</b>", "<b>A fast pool</b>") : ""}
    ${plan.notes.map(t => `<div class="sub warn">${esc(t)}</div>`).join("")}
    <p class="dim">Encryption, snapshots and moving writes between pools are on the Storage page, after Finish.</p></div>
    ${setupDisks.why ? `<div class="sub bad setwhy">${esc(setupDisks.why)}</div>` : ""}
    <div class="actbar">${setupDisks.adv ? "" : `<button type="button" data-setdiskadv>Advanced</button>`}<button type="button" class="primary" data-setdisksmake${plan.main ? "" : " disabled"}>Make it</button></div></section>`;
}

// Shares, as a NAS has them: a folder on a pool, internal
// until it is exported, and an export lists people; it has no password of its
// own. Each person signs in as they do here. All optional.
function setupSharesCard(num){
  const n = setupDisks.own;
  if (!n || !setupDisksDone(n)) return "";
  const rows = n.shares || [], host = location.hostname, me = state?.me || "";
  if (rows.length){
    const out = rows.filter(x => x.smb?.on);
    return setupCard(num, "Shares", true, false,
      `${factGrid(rows.slice(0, 6).map(x => [x.name, x.smb?.on ? `\\\\${host}\\${x.name}  or  smb://${host}/${x.name}` : "internal: only on this machine"]), "stickfacts")}
       <p>${out.length ? `Open an exported one from another computer as <b>${esc(me)}</b>, with your password here. ` : ""}Exports and who may reach each are on the Storage page, after Finish.</p>`);
  }
  return setupCard(num, "Shares", false, false,
    `<p>A share is a folder on your pool. It stays on this machine until you export it, and then other computers open it over the network, like a NAS's. Skip this if you do not want any: the Storage page makes them any time.</p>
     <div class="setshares"><label class="ndcap"><input type="checkbox" data-setsharename="Media" checked> Media</label>
       <label class="ndcap"><input type="checkbox" data-setsharename="Backups" checked> Backups</label></div>
     <label class="ndcap"><input type="checkbox" id="setShareExport"> Export them, so <b>${esc(me)}</b> can open them, with the same name and password as here${
       n.smb ? "" : " (this installs Samba, the sharing service, on this machine first)"}</label>
     ${setupDisks.shareWhy ? `<div class="sub bad setwhy">${esc(setupDisks.shareWhy)}</div>` : ""}`,
    `<button type="button" data-setshares>Make these shares</button>`, "optional");
}

function wireSetupDisks(el){
  const n = setupDisks.own;
  if (!n) return;
  el.querySelectorAll("[data-setdiskuse]").forEach(i => i.onchange = () => {
    if (i.checked) setupDisks.use.add(i.dataset.setdiskuse); else setupDisks.use.delete(i.dataset.setdiskuse);
    setupSig = ""; drawSetup();
  });
  const lose = el.querySelector("#setLose"), lay = el.querySelector("#setLayout"), adv = el.querySelector("[data-setdiskadv]");
  if (lose) lose.onchange = () => { setupDisks.lose = Number(lose.value); setupSig = ""; drawSetup(); };
  if (lay) lay.onchange = () => { setupDisks.layout = lay.value; setupSig = ""; drawSetup(); };
  if (adv) adv.onclick = () => { setupDisks.adv = true; setupSig = ""; drawSetup(); };
  const make = el.querySelector("[data-setdisksmake]");
  if (make) make.onclick = () => pressing(make, async () => {
    const free = setupDiskSplit(n).mine.filter(d => !setupDiskHeld(d) || setupDisks.use.has(d.name));
    const plan = setupDiskPlan(free, setupDisks);
    const said = names => names.map(x => { const d = (n.disks || []).find(y => y.name === x); return d ? `${x} (${d.model || "unnamed"}, ${setupGB(d.size_mb || 0)}, serial ${d.serial || "none"})` : x; });
    const all = [...plan.main.disks, ...(plan.fast?.disks || [])];
    const m = plan.main;
    // A machine that has not its storage tools yet (an install on a system
    // of its own, where the AerieOS image carries them) is given them
    // first, in the same press: Make it was refused after the erase was
    // confirmed, naming a Features section on another page.
    const lacks = m.kind === "array" ? !(n.mergerfs && n.snapraid) : !n.zfs;
    if (!await askYes(`Make your storage on these disks?\n\n${said(all).join("\n")}\n\nEverything on them is erased.`
      + (lacks ? "\n\nAerieOS's storage tools (ZFS, mergerfs and SnapRAID) are installed on this machine first." : ""),
      {title: "Make it?", verb: "Erase and make it", danger: true})) return;
    setupDisks.why = "";
    busy(make, "Making");
    const held = all.some(x => setupDiskHeld((n.disks || []).find(d => d.name === x) || {}));
    const body = m.kind === "array"
      ? {action: "storage-array", id: n.node, array: "create", data: m.disks.filter(x => !m.parity.includes(x)), parity: m.parity, fs: "xfs", policy: "mfs", wipe: held}
      : {action: "storage-pool", id: n.node, pool: "create", name: "tank", layout: m.layout, disks: m.disks, wipe: held};
    const calls = [body];
    if (plan.fast) calls.push({action: "storage-pool", id: n.node, pool: "create", name: "fast", layout: plan.fast.layout, disks: plan.fast.disks, wipe: held});
    setupDisks.making = "disks";
    let why = "";
    if (lacks){
      busy(make, "Installing the storage tools");
      why = await setupInTurn([{action: "feature", id: n.node, feature: "storage", op: "install"}], make, "Installing the storage tools");
      // The machine says what it has once the job is done; the pool waits
      // for that, since the server reads it before making one.
      for (let t = 0; !why && t < 60; t++){
        const j = await getJSON("/api/storage");
        const me = (j.nodes || []).find(x => x.own);
        if (me && (m.kind === "array" ? me.mergerfs && me.snapraid : me.zfs)) break;
        if (t === 59) why = "the storage tools were installed and the machine has not said so yet: press Make it again in a minute";
        await new Promise(r => setTimeout(r, 3000));
      }
      busy(make, "Making");
    }
    if (!why) why = await setupInTurn(calls, make, "Making");
    setupDisks.making = "";
    // Kept on the card as well as said: a toast was gone by the time
    // anyone looked back at a press that took minutes.
    if (why){ notify(why, true); setupDisks.why = why; unbusy(make, "Make it"); setupSig = ""; drawSetup(); return; }
    setupDisks.made = true;
    await setupDisksLoad();
    await loadNodes();
    drawSetup();
  });
  const sh = el.querySelector("[data-setshares]");
  if (sh) sh.onclick = () => pressing(sh, async () => {
    busy(sh, "Sharing");
    const base = n.array?.mount || ((n.pools || []).find(p => p.name !== "fast") || (n.pools || [])[0])?.mount || "";
    const names = [...el.querySelectorAll("[data-setsharename]:checked")].map(c => c.dataset.setsharename);
    const exported = !!el.querySelector("#setShareExport")?.checked;
    if (!names.length){ unbusy(sh, "Make these shares"); return notify("tick a share to make, or leave this step", true); }
    setupDisks.shareWhy = "";
    let why = "";
    // An export needs Samba, which a system of its own does not carry until
    // the Shares feature is installed: it is installed first, in the same
    // press, as Make it does the storage tools, and the shares wait for the
    // machine to say so, since the server reads that before making one.
    if (exported && !n.smb){
      why = await setupInTurn([{action: "feature", id: n.node, feature: "shares", op: "install"}], sh, "Installing Samba");
      for (let t = 0; !why && t < 60; t++){
        const me = ((await getJSON("/api/storage")).nodes || []).find(x => x.own);
        if (me?.smb) break;
        if (t === 59) why = "Samba was installed and the machine has not said so yet: press Make these shares again in a minute";
        await new Promise(r => setTimeout(r, 3000));
      }
    }
    if (!why) why = await setupInTurn(names.map(name => ({action: "storage-share", id: n.node, share: "set", name, path: `${base}/${name.toLowerCase()}`,
      smb: exported ? {on: true, guest: false, ro: false, tm: false, users: [state?.me || ""]} : {on: false},
      nfs: {on: false, ro: false, clients: []}})), sh, "Making");
    // Kept on the card as well as said, as Make it's is.
    if (why){ notify(why, true); setupDisks.shareWhy = why; unbusy(sh, "Make these shares"); setupSig = ""; drawSetup(); return; }
    await setupDisksLoad();
    setupSig = ""; drawSetup();
  });
}

// ---- one step at a time ----------------------------------------------------
// The steps a setup cannot go on without are taken in order
// (a later step pressed early failed, or queued behind the one before
// and was refused): each waits, its controls dead, until every one before it
// is done, and says which. The rest (shares, your name, Claude, a first space,
// what to have with you) stay open in any order. And one system job runs on a
// machine at a time, so while one runs every step that would start another
// waits for it, the page saying what runs.
const SETUP_NEEDED = new Set(["This machine", "Your first node", "The old system's disks", "Where the spaces and containers go", "Land the controller"]);
const SETUP_FREE = "[data-setwalk], [data-setvm], [data-setenroll], [data-setagents], [data-setproject], [data-heldstart]";
const SETUP_JOB_WORDS = {"storage-adopt": "adopting the old system's disks", "storage-pool": "making the pool", "storage-array": "setting up the array",
  "system-pool": "moving to the system pool", "projects-folder": "taking the spaces folder", "storage-share": "setting up the shares",
  "console": "setting the console password", "machine": "setting its name and clock"};
function setupHoldCard(card, why){
  card.classList.add("held");
  card.querySelectorAll("button, select, input, textarea, a.btn").forEach(x => {
    if (x.matches(SETUP_FREE)) return;
    if (x.tagName !== "A") return takeAway(x);
    // A link its markup draws dead is the markup's still when the hold lifts.
    if (x.classList.contains("dead")) return;
    x.setAttribute("data-taken", ""); x.setAttribute("aria-disabled", "true"); x.tabIndex = -1; x.classList.add("dead");
  });
  const body = card.querySelector(":scope > .setstepbody") || card;
  if (why && !body.querySelector(":scope > .setwhy.held")){
    const d = document.createElement("div");
    d.className = "sub note setwhy held";
    d.textContent = why;
    body.append(d);
  }
}
// What the last draw's holds took, given back before this draw is wired and
// holds again whatever still waits: a patch keeps a class and a mark the
// page's code added, so a card whose step before it is done, or whose job
// has ended, stayed dimmed with its links dead.
function setupFree(el){
  el.querySelectorAll("section.setstep.held").forEach(c => c.classList.remove("held"));
  el.querySelectorAll(".setwhy.held").forEach(d => d.remove());
  el.querySelectorAll("a.btn[data-taken]").forEach(a => {
    a.removeAttribute("aria-disabled"); a.removeAttribute("tabindex"); a.classList.remove("dead");
  });
  giveBack(el);
}
function setupInOrder(el, s){
  const n = s.node || s.own;
  const stick = setupStickOf(s);
  const cards = [...el.querySelectorAll("section.setstep")];
  let first = null;     // the earliest needed step not yet done
  for (const c of cards){
    const title = c.querySelector(".setstephead h3")?.textContent || "";
    const need = SETUP_NEEDED.has(title) || (title === "Your disks" && !!stick);
    if (!need) continue;
    const done = c.classList.contains("done");
    if (first && !done) setupHoldCard(c, `After step ${first.num}, ${first.title}.`);
    if (!done && !first) first = {num: c.querySelector(".setnum")?.textContent || "", title};
  }
  const job = (n?.jobs || []).find(j => j.apply);
  if (!job) return;
  const words = SETUP_JOB_WORDS[job.apply] || String(job.apply).replace(/-/g, " ");
  for (const c of cards) if (!c.classList.contains("done")) setupHoldCard(c, "");
  const head = el.querySelector(".setuphead, .setuppage > :first-child");
  const band = document.createElement("div");
  band.className = "field setjobband";
  // What it is on and how long it has run, so a long one reads as going
  // rather than stuck; no bar, since a job measures
  // nothing but its time (the progress rule).
  const since = job.started ? Math.max(0, Math.floor(Date.now() / 1000 - job.started)) : 0;
  const took = since >= 3600 ? `${Math.floor(since / 3600)} h ${Math.floor(since % 3600 / 60)} min` : since >= 60 ? `${Math.floor(since / 60)} min` : since ? `${since} s` : "";
  drawHTML(band, `<div class="notice">${esc(n?.name || "This machine")} is ${esc(words)}<span class="dots"></span>${
      job.step || took ? ` <span class="dim">${[job.step && esc(job.step), took && `${esc(took)} so far`].filter(Boolean).join(", ")}</span>` : ""
    } One job runs on a machine at a time: the steps go on when it ends, by themselves.</div>`);
  if (head) head.after(band); else el.prepend(band);
  if (!tcDotsTimer) tcDotsTimer = setInterval(tcTickDots, 400);
}
