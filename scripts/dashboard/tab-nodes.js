// The Nodes tab: the node registry, editable. Phases 2 and 3 of
// docs/nodes.md: CRUD over ssh docker hosts, capability toggles, labels,
// pool, concurrency, test, drain, retire; and now enrollment: minting the
// one-time token an agent dials in with, the live/quiet state of each agent
// node, the numbers its heartbeat carries, and revoking its credential. Its
// own classic script beside index.html, per the new-surface rule (§13): same
// page, same global scope, one file per surface.
//
// Chrome comes from docSurface() and the hard rules are held by uniform.mjs;
// this file only fills slots. Data comes from /api/v1/nodes, fetched when the
// "nodes" revision token moves, never from the status poll.

"use strict";

// Why a node's verbs are dead while its agent is not dialing in: one
// sentence for every section of its page and of Storage.
const ND_UNREACHED = "It is not answering, so nothing from here reaches the machine.";

let nodesList = null;            // last answer, or null before the first
let ndHistory = {};              // the own machine's reporting per node: {span, data}
// ...and stale when the nodes token moved while no page that draws the list
// was on show (index.html's watch): the next page to read it loads a fresh
// one, and meanwhile draws the last, so a picker drawn in the same tick as
// its dialog opened still has its nodes. A read takes the mark as it starts,
// so one that was out when the token moved does not take it on landing: its
// answer may be from before the move.
let nodesStale = false;
// The pages that draw the list: a node picker each, or the rows themselves.
// A page that wears a group's header draws it there too (nodeHeadShown).
const NODE_READERS = ["nodes", "toolchains", "agents", "library", "entry", "installed", "thing", "emulator", "docker", "projects", "settings"];
let nodesErr = "";
let nodesAgent = null;           // the agent this controller ships: {digest, version}
let nodesMove = null;            // after a move landed here: {arrived, not_here: [{id, name, line}]}
let nodesDefault = "";           // the node work nobody bound to one lands on
let nodesSystems = [];           // what Enroll node's System pulldown offers
let nodesPick = "";              // which node the tab is showing, "" until the first draw
// A node the tab was opened on (openNodesTab), until the read made after the
// ask lands: a list read before the node enrolled does not hold it yet, and
// the pick is not given to the first node for that.
let nodesAsked = "";
// The configuration plane's editor state, per node (docs/nodes.md §12): the
// fold's open flag and the DRAFT the operator is typing. Kept here and not in
// the DOM because the tab repaints on every heartbeat: a field that lived
// only in the row would lose its text every 25 seconds.
const nodesConf = {};
// When Update agent was pressed per node, so the button stays busy until the
// agent comes back with the new digest (see renderNodesInto).
const nodesUpdating = {};

// `nid`, when given, is the node to show, and `what` the part of it the
// caller is about: "agent" for the head bar where Update agent is, or a
// section's id, opened. A bell row about a node goes straight
// to that node's control, not to whichever node the tab was on.
let nodesReveal = null;
function openNodesTab(nid, what){
  if (nid){
    nodesPick = nid; nodesAsked = nid;
    if (what && what !== "agent") sectOpen["nodes:" + what] = true;
    nodesReveal = what === "agent" ? '[data-nd="update-agent"], .ndagent'
                : what ? `[data-sect="nodes:${what}"]` : null;
    readMoved("nodes");
  }
  openTab({kind: "nodes", arg: "__nodes", label: "Nodes"});
  const read = loadNodes();
  if (nid){ drawPanes(); Promise.resolve(read).then(() => { if (nodesAsked === nid){ nodesAsked = ""; drawPanes(); } }, () => {}); }
}

// One read at a time (reading), so an answer asked for before a later one (a
// poll's, in flight when a save asked again) cannot land after it and stay
// drawn until the nodes next move. Every answer lands, in order: the
// list is polled, and on a controller whose reads take seconds an answer
// left unlanded for each newer ask kept every page that waits on the list on
// its shapes. A caller asking while a read is out waits for the read made
// after its ask, so what it reads after is the list as of then, which is why
// a save drops its node's draft only once nodeAct's own read is in.
function loadNodes(opts){
  return reading("nodes", async () => {
    nodesStale = false;
    const j = await getJSON("/api/v1/nodes");
    nodesErr = j.error || "";
    if (!j.error){
      nodesList = j.nodes || [];
      nodesAgent = j.agent || null;
      nodesMove = j.move || null;
      nodesDefault = j.default || "";
      nodesSystems = Array.isArray(j.systems) ? j.systems : [];
    } else nodesList = nodesList || [];
  }, opts);
}

// The list for a page that needs it before it can ask its own read (the
// Library, Installed, Files, the emulator, a node's toolchains, Containers),
// and for a draw that asks for it while it is missing (the group header,
// drawn on every paint until it lands): a read already out is shared rather
// than asked again behind it, one slow read rather than a run of them on a
// controller whose reads take seconds. A list marked stale since is asked
// for anew.
function nodesKnown(){
  return loadNodes(nodesStale ? undefined : {join: 120000});
}
// One node of the list by its id, or undefined: a node the list does not
// hold, or a list not read yet.
function nodeOf(id){ return (nodesList || []).find(n => n.id === id); }
// ...and its name, for a sentence about it. `or` is what the sentence calls a
// node the list does not hold.
function nodeNameOf(id, or = "this node"){ return nodeOf(id)?.name || or; }

// A node's action: a refusal said, the nodes read again, the answer back.
function nodeAct(body){ return poster("/api/v1/nodes", {reload: () => loadNodes()})(body); }

// What a node can do, offered as toggles. The list is the server's
// (nodes.CAPABILITIES); repeated here only as labels, and an unknown one
// coming back in a record still renders: data wins over this table.
// What a node can do for a project is what is INSTALLED on it, not a set of
// toggles: a project names one node and that node does all of its work.
// So the row shows the toolchains the census
// found, and the Library is where they are added. The capability field
// still exists underneath; it is the vocabulary of the node-side refusal,
// §15 door 7, and every node now carries the full set.
const TOOL_LABELS = {java: "java", "android-sdk": "android sdk", emulator: "emulator",
                     flutter: "flutter", dotnet: ".NET", node: "node", go: "go"};

// The git this machine carries, and whether it clears the floor the Git view
// needs (merge-tree --write-tree, 2.38). Shown because NOTHING keeps the
// nodes and the controller in step: git is installed once at enrollment from
// whatever the distribution packages, and on a guest node the machine is its
// owner's, so upgrading it is not the controller's to do. Being able to see
// it, and to be told when one is too old, is what is owed instead.
const GIT_FLOOR = [2, 38];
// The GPU: the NVIDIA card the census names by its PCI id, what the
// display's unit last said, and the press that sets the display up on a
// sandbox node. The reason is on the line, in the state's own words.
function nodeGpu(n){
  const card = n.reported?.gpu_card;
  if (!card) return "";
  const st = n.reported?.gpu_display || "";
  const up = /^up/.test(st), reboot = /^reboot/.test(st);
  // The display runs on NVIDIA's driver and does not install it: the
  // driver is a card in the Library, and until it is on the
  // machine this line says so and opens the Library on this node. What the card is used
  // for is the GPU section's two switches, below.
  const gd = n.reported?.gpu_driver;
  const nodriver = !!gd && !gd.installed;
  const word = up ? "display up: an emulator here renders on the card"
    : nodriver ? "no NVIDIA driver on it yet: an emulator here renders in software"
    : reboot ? "driver installed; Reboot under Restart and shut down lets it take the card"
    : /^down/.test(st) ? st
    : "no display for it: an emulator here renders in software";
  const cls = up ? "ok" : reboot && !nodriver ? "note" : "warn";
  return `<div class="actbar ndgpu">
    <span class="state ${cls}">gpu: ${esc(card)} · ${esc(word)}</span>
    ${nodriver ? `<button type="button" data-ndtc="${esc(n.id)}"
      title="the driver is installed from the Library">Install the driver</button>` : ""}
  </div>`;
}
// The sound this node has, in a line: the card ALSA sees, or a
// virtual one, and the sound server an emulator's audio would go through.
// Today an emulator here runs with -no-audio whatever this says; the line is
// what the steps after it need, said before anybody reaches for them.
function nodeSound(n){
  const s = n.reported?.sound;
  if (!s || n.kind !== "agent") return "";
  const card = s.cards?.[0] || (s.virtual?.[0] ? `${s.virtual[0]} (virtual)` : "");
  const word = card && s.server ? `${card} through ${s.server}`
    : card ? `${card}, with no sound server installed`
    : s.server ? `no sound card; ${s.server} is installed`
    : "none: no sound card and no sound server";
  return `<div class="actbar ndsound"><span class="state ${card && s.server ? "ok" : ""}">sound: ${esc(word)}</span></div>`;
}
// Whether this node reaches the internet, said only when it does not:
// a toolchain, an image or a system image is a download, and each install
// here refuses with this before it starts.
function nodeInternet(n){
  if (n.kind !== "agent") return "";
  // A store mounted noexec: nothing in it runs, the bb bundle and every
  // terminal from it included, which closed at once with nothing saying why.
  const noexec = n.reported?.store_noexec === true
    ? `<div class="actbar ndnoexec"><span class="state bad">the toolchain store is mounted noexec: aerie and every terminal here cannot run until it is remounted with exec</span></div>` : "";
  // ...and file work in an account's folder refused until a try holds (the
  // agent's fs_holds): a sync, a delivery or a key job here fails meanwhile.
  const filework = n.reported?.file_work === "refused"
    ? `<div class="actbar ndfilework"><span class="state bad">file work in an account's folder is refused here: this machine could not do it as the account</span></div>` : "";
  if (n.reported?.internet !== false) return noexec + filework;
  return noexec + filework + `<div class="actbar ndnet"><span class="state warn">no internet: toolchains, images and updates cannot download here</span></div>`;
}
// What this node's NVIDIA card is for: two switches and one Apply.
// The emulator renders on it or does not, which is the headless X server
// the display needs; and sessions and jobs may compute on it or not, which
// decides whether a session started here finds CUDA a device. Neither is a
// way of moving work onto the card: a program uses it only if it was
// written to. Both wait for the driver, which is a card in the Library.
function nodeGpuSection(n){
  const card = n.reported?.gpu_card;
  if (!card || n.kind !== "agent") return "";
  const gd = n.reported?.gpu_driver;
  const st = n.reported?.gpu_display || "";
  const emuOn = /^(up|starting|reboot)/.test(st);
  const compOn = !n.config?.no_gpu_compute;
  const c = nodeDraft(n);
  if (c.draft.gpuEmu === undefined || c.draft.gpuEmuFrom !== emuOn){ c.draft.gpuEmu = emuOn; c.draft.gpuEmuFrom = emuOn; }
  if (c.draft.gpuComp === undefined || c.draft.gpuCompFrom !== compOn){ c.draft.gpuComp = compOn; c.draft.gpuCompFrom = compOn; }
  const nodriver = !!gd && !gd.installed;
  const pending = (n.jobs || []).find(j => j.apply === "gpu" || j.apply === "gpu-off");
  const busy = !!pending;
  // While the emulator's job runs the box shows where it is going, not
  // where the machine still is: it read as unticked under "Applying" until
  // the node's next report.
  if (pending){ c.draft.gpuEmu = pending.apply === "gpu"; }
  const managed = !!n.reported?.sandbox;
  const name = n.reported?.gpu || (String(card).match(/\[([^\]]*(?:GeForce|RTX|Quadro|Tesla|TITAN)[^\]]*)\]/)?.[1]) || card;
  const [status, cls] = nodriver ? ["no driver", "warn"]
    : [[emuOn ? "emulator" : "", compOn ? "compute" : ""].filter(Boolean).join(" and ") || "not used", emuOn || compOn ? "ok" : ""];
  const emuLine = /^up/.test(st) ? `<div class="sub">An emulator started here renders on the card.</div>`
    : /^reboot/.test(st) ? `<div class="sub warn">It starts when the machine restarts: Reboot under Restart and shut down.</div>`
    : /^down/.test(st) ? `<div class="sub bad">${esc(st.replace(/^down:\s*/, ""))}.</div>`
    : `<div class="sub dim">An emulator here renders in software.</div>`;
  const body = `
    <div class="sub">${esc(name)}${gd?.loaded ? ` on NVIDIA's driver ${esc(gd.loaded)}` : ""}.</div>
    ${nodriver ? `<div class="sub warn">No NVIDIA driver on this machine yet, so nothing can use the card.
        <button type="button" class="link" data-ndtc="${esc(n.id)}">Install the driver</button></div>` : ""}
    <label class="ndcap"><input type="checkbox" data-k="gpuemu" ${c.draft.gpuEmu ? "checked" : ""}${
      nodriver || !managed || busy ? " disabled" : ""}>
      render the Android emulator on the card</label>
    ${nodriver ? "" : emuLine}
    <label class="ndcap"><input type="checkbox" data-k="gpucomp" ${c.draft.gpuComp ? "checked" : ""}>
      let sessions and jobs compute on it (CUDA, the hardware video encoder)</label>
    ${compOn ? `<div class="sub dim">A space can turn this off for itself in its settings.</div>`
             : `<div class="sub dim">A session started here from now on finds no card to compute on.</div>`}
    <div class="actbar">
      <span class="state"></span>
      <button type="button" data-nd="gpu-apply"${runAttr(busy, "Applying")}
        title="apply both: the emulator's switch is a job on the node, the other takes effect for sessions started from now on">Apply</button>
    </div>`;
  return docSection("nodes", "gpu", ndTitle("gpu"), status, body, {cls});
}
function nodeGit(n){
  const v = String(n.reported?.git || "").trim();
  if (n.kind !== "agent" || !v) return "";
  const m = v.match(/(\d+)\.(\d+)/);
  const old = m && (+m[1] < GIT_FLOOR[0]
                    || (+m[1] === GIT_FLOOR[0] && +m[2] < GIT_FLOOR[1]));
  return old
    ? `<div class="sub ndgit warn">${esc(v)}: older than ${GIT_FLOOR.join(".")}, which merging needs; update it on the machine</div>`
    : `<div class="sub data ndgit dim">${esc(v)}</div>`;
}

function nodeTools(n){
  const tc = n.reported?.toolchains || {};
  let names = Object.keys(tc);
  if (n.kind !== "agent") return "";
  // The summary names the handful a build is placed by. A store that holds
  // only others (the Kubernetes tools, say) read as holding none, so those
  // are named from the store's own listing; its coding agents have their
  // own section.
  const held = n.reported?.toolchain_versions || {};
  if (!names.length) names = Object.keys(held).filter(k => !AGENTS.some(a => a.id === k));
  if (!names.length)
    return `<div class="sub ndtools dim">no toolchains yet: install them from the ${pageLink("library", "Library")}</div>`;
  // Held recipes whose system libraries this machine lacks,
  // said here rather than left for a build to fail on: the store is shared,
  // the libraries are each machine's own, and the Installed page installs them.
  const unmet = Object.entries(n.reported?.sysdeps?.unmet || {});
  const sys = unmet.length
    ? `<div class="sub ndsys warn">System packages missing for ${unmet.map(([r, ps]) =>
        `${esc(r)} (${esc(ps.join(" "))})`).join(", ")}: install them from the ${pageLink("library", "Library")}</div>` : "";
  return `<div class="sub ndtools">${names.slice(0, 8).map(k =>
    `<span class="pill" title="${esc(String(tc[k] || held[k] || "present"))}">${
      esc(TOOL_LABELS[k] || k)}</span>`).join(" ")}</div>${sys}`;
}

// A node's state as one pill's word, tone and meaning: what it is set to
// (whether it takes new work) and whether its agent is answering, said
// together, since two pills read online and live as one word twice. Set to
// take work and answering is online; set to take work and gone quiet is not
// answering, in --bad; paused (stored as draining) as set, not answering after it
// only when that is true too.
function nodeState(n){
  if (n.state === "pending") return {word: "waiting for enrollment", cls: "note", means: ""};
  const quiet = n.kind === "agent" && !n.live;
  if (n.state === "online") return quiet
    ? {word: "not answering", cls: "bad", means: "its agent has stopped checking in, so nothing from here reaches the machine"}
    : {word: "online", cls: "ok", means: `takes new work${n.kind === "agent" ? ", and its agent is checking in" : ""}`};
  return {word: `${n.state === "draining" ? "paused" : n.state}${quiet ? " · not answering" : ""}`, cls: {draining: "warn"}[n.state] || "", means: ""};
}
function nodeStatePill(n){
  const s = nodeState(n);
  return `<span class="pill stat ${s.cls} ndstate"${s.means ? ` title="${esc(s.means)}"` : ""}>${esc(s.word)}</span>`;
}
// The draft for a node: what is on the record, until the operator types.
function nodeDraft(n){
  const c = nodesConf[n.id] || (nodesConf[n.id] = {open: false, dirty: false, draft: null});
  if (!c.draft){
    const d = n.config?.desired || {};
    // A node set up at its own console has mounts and no desired config, and
    // drawing only the desired one showed an empty list for a machine with
    // three shares on it. So the editor opens on what the node REPORTS when
    // nothing has been recorded: the rows are the real ones, editable, and
    // Save is what puts this page in charge of them.
    const seed = (n.reported?.mounts || []).map(m => ({
      path: m.path, source: m.source, type: m.type || "nfs", ro: !!m.ro}));
    c.draft = {
      mounts: (d.mounts?.length ? d.mounts : seed).map(m => ({...m})),
      fromNode: !d.mounts?.length && seed.length > 0,
      stores: {...(d.stores || {})},
      network: {mode: "dhcp", address: "", gateway: "", dns: [], interface: "", routes: [], ...(d.network || {})},
    };
  }
  return c;
}

// What the row says beside a desired mount, from the agent's census: the
// reported half of desired-vs-reported, in words rather than a gray nothing.
function mountState(m, reported){
  const r = (reported || []).find(x => x.path === m.path);
  if (!r) return ["not applied yet", "warn"];
  const diff = r.source !== m.source || !!r.ro !== !!m.ro;
  if (!r.mounted) return [r.error
    ? `not mounted: ${r.error}${/access denied/i.test(r.error) ? ": the host's export rule names another address" : ""}`
    : `not mounted${r.source ? `: fstab has ${r.source}` : ""}`, "bad"];
  // Mounted and answering Stale file handle: the worst of the states, since
  // every list of mounts calls it fine and every read fails.
  if (r.stale) return [r.error || "mounted, but the handle is stale: re-export it on the host", "bad"];
  const from = r.real && r.real !== r.source ? `mounted from ${r.real} (fstab says ${r.source})`
                                             : `mounted${r.ro ? ", read-only" : ""}`;
  return [diff ? `${from}: applying will change it` : from, diff ? "warn" : ""];
}

// A mount's State column, as the tables rule has a state: a pill of a word
// or two in its level's color, and the sentence that says more under the
// line: [word, tone, sentence or ""]. The sentence is what the state's words
// do not say already (what happened, what to do), never the mount's path,
// which the line over it shows.
function mountPill(m, reported){
  const r = (reported || []).find(x => x.path === m.path);
  const [st, cls] = mountState(m, reported);
  const rest = st.includes(": ") ? st.slice(st.indexOf(": ") + 2) : "";
  if (!r) return ["not applied yet", "warn", ""];
  if (!r.mounted) return ["not mounted", "bad", rest];
  if (r.stale) return ["stale", "bad", rest || st];
  if (cls) return ["will change", "warn", st];
  return [r.ro ? "read-only" : "mounted", "ok", r.real && r.real !== r.source ? st : ""];
}

// The Actions runner on this node (phase 7), as a section: what the census
// says is there, and the labels an install would register with: the node's
// own name among them, which is the label a workflow's runs-on uses to land
// here. Install and Remove are system jobs like the rest of the plane.
const RUN_COLS = [{label: "Repository or organization"}, {label: "State", w: "9rem"}, {label: "Registered as", w: "minmax(0,1fr)"}, {act: true, w: "5rem"}];
function nodeRunnerSection(n, c, between = "", acts = ""){
  // One runner per git host on a node: the record's asks and the
  // census's reports, joined by slot, each a row with its own state and
  // buttons; the addbar at the top takes a new one, host, address and
  // token, the way every view adds.
  const recs = n.services?.runners || {};
  const reps = n.reported?.services?.runners || [];
  // Runner by runner: one this account may not read is left out, one
  // it may only read keeps its row with its buttons dead and why.
  const mayOn = slot => n.runner_may ? (n.runner_may[slot] ?? "write") : "write";
  const slots = [...new Set([...Object.keys(recs), ...reps.map(r => r.slot).filter(Boolean)])].filter(sl => mayOn(sl));
  const tokens = n.runner_tokens || [];
  const d = c.draft;
  if (d.runner === undefined) d.runner = {url: "", token: "", forge: "", labels: ""};
  const busyNow = n.applying || nodeStale(n);
  const why = nodeStale(n) ? esc(staleWhy(n)) : "";
  const when = t => fmtTime((t || 0) * 1000, {day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit"});
  const hostOf = (want, rep) => (rep.forge || want.forge) === "gitea" ? "Gitea" : (rep.forge || want.forge) === "github" ? "GitHub" : "";
  const rows = slots.map(slot => {
    const want = recs[slot] || {}, rep = reps.find(r => r.slot === slot) || {};
    const stored = tokens.includes(slot);
    const ap = n.applying?.what === "runner" && (n.applying.slot || slot) === slot ? n.applying : null;
    const job = ap ? (want.want ? "installing" : "removing") : "";
    const failed = n.runner_failed && (n.runner_failed.slot || slot) === slot ? n.runner_failed : null;
    // Its state a pill on its name line, its facts one mono line, and what
    // is wrong or worth knowing a notice under it (the voices
    // rule). "Installed" and "will actually pick up a job" are different
    // states: a runner registered with no listener reads as healthy right
    // up until a workflow sits in "Waiting for a runner".
    const [word, pcls, say, scls] = job
      ? [`${job} now`, "warn", "its job is on the Jobs page, and the buttons come back when it ends", "note"]
      : !rep.installed
      ? (failed ? ["install failed", "off", `install failed ${when(failed.ended)}: ${failed.why || "its job on the Jobs page says why"}`, "bad"]
        : want.want ? ["asked for", "warn", "install asked for; the node has not reported it yet", "note"] : ["not installed", "", "", ""])
      : rep.busy ? ["running a job", "ok", "", ""]
      : rep.active ? ["listening", "ok", "", ""]
      : ["not listening", "off", "installed but not listening, so no workflow will reach it: Reinstall runner", "bad"];
    const rowCls = failed && rep.installed && pcls === "ok" ? "warn" : scls === "bad" ? "bad" : scls;
    const facts = rep.installed
      ? [rep.name || "no name yet", rep.labels?.length ? "labels " + rep.labels.join(", ") : ""].filter(Boolean).join(" · ") : "";
    // A token is what a reinstall and a removal mint from, so a runner
    // without one (registered before tokens were per runner) says so once,
    // with the way to add one, rather than as a warning on one that works.
    const notes = [
      say ? [say, scls] : null,
      rep.installed && !rep.name && !rep.active ? ["its registered name did not come back, so the registration may not have finished", "warn"] : null,
      // A reinstall that failed left the runner standing: its state stays,
      // and what went wrong follows it.
      failed && rep.installed ? [`reinstall failed ${when(failed.ended)}: ${failed.why || "its job on the Jobs page says why"}`, "bad"] : null,
      !stored ? [`no token stored: Add runner with this address stores one, to ${rep.installed ? "reinstall or remove it" : "install it"}`, "warn"] : null,
      // On a public repository a stranger's pull request runs here.
      exposedOf(n.id, slot) ? [exposedOf(n.id, slot), "warn"] : null,
    ].filter(Boolean);
    const ro = mayOn(slot) !== "write";
    // A record (the record-lists rule): its address,
    // state and registration read-only in the table's columns, what is wrong
    // under its line, and Edit opening it in place: a new token and its
    // labels, Install or Reinstall, Forget token, and Remove at the left.
    const open = c.runEdit?.slot === slot;
    const f = open ? c.runEdit.form : {};
    const rid = `ndRun-${n.id}-${slot}`.replace(/[^\w-]/g, "_");
    const left = [
      rep.installed || want.want ? `<button type="button" class="danger" data-nrunner="remove" data-slot="${esc(slot)}" ${busyNow || !stored ? "disabled" : ""}
        title="${why || (stored ? "deregister it and remove it from this node" : "add a token first")}">${barSaid("Remove runner", "Remove")}</button>` : "",
      stored ? `<button type="button" class="danger" data-nrunnerforget data-slot="${esc(slot)}" ${busyNow ? "disabled" : ""}
        title="drop the stored token and this row; a registered runner keeps running">${barSaid("Forget token", "Forget")}</button>` : ""].filter(Boolean);
    // The last of the buttons at the left holds the rest to the right.
    if (left.length) left[left.length - 1] = left[left.length - 1].replace('class="danger"', 'class="danger lead"');
    const form = !open ? "" : formBox({cls: "ndrunform", fields: [
        formField(`${rid}-token`, "Token", `<input id="${esc(rid)}-token" data-rf="token" type="password" value="${esc(f.token || "")}" spellcheck="false" autocomplete="off"
          placeholder="${stored ? "stored: paste one only to replace it" : "paste a token that may register runners there"}" aria-label="runner token">`),
        formField(`${rid}-labels`, "Extra labels", `<input id="${esc(rid)}-labels" data-rf="labels" value="${esc(f.labels || "")}" spellcheck="false" autocomplete="off"
          placeholder="gpu, android" aria-label="extra labels, comma-separated">`)],
      foot: [...left, `<button type="button" data-nruncancel>Cancel</button>`,
        `<button type="button" class="primary" data-nrunner="install" data-slot="${esc(slot)}" ${busyNow || (!stored && !f.token) ? "disabled" : ""}
          title="${why || (stored || f.token ? "install the runner here and register it with the token" : "add a token first")}">${
          rep.installed ? barSaid("Reinstall runner", "Reinstall") : barSaid("Install runner", "Install")}</button>`]});
    return `<div class="row ndrun${ro ? " ndrunro" : ""}${open ? " open" : ""}" data-slot="${esc(slot)}">${tblLine(RUN_COLS, [
        `<code>${esc(rep.url || want.url || slot)}</code>${hostOf(want, rep) ? ` <span class="pill">${hostOf(want, rep)}</span>` : ""}`,
        `<span class="pill stat ndrunstate${pcls ? " " + pcls : ""}${rep.busy && !job ? " ndrunbusy" : ""}">${esc(word)}</span>`,
        facts ? `<span class="sub ndrunfacts">${esc(facts)}</span>` : `<span class="dim">not registered</span>`,
        open ? "" : `<button type="button" data-nredit="${esc(slot)}">Edit</button>`])}${
        notes.map(([t, cl]) => `<div class="sub ${cl} ndrunnote">${esc(t)}</div>`).join("")}${form}</div>`;
  }).join("");
  // Adding is a button that unrolls the form in its own band, the shape
  // every view adds with: four fields, two a line at a desk and one a line
  // on a phone, and its foot under them.
  const aid = `ndRunAdd-${n.id}`;
  const addbar = c.addRunner ? `<div class="addbar ndrunadd" data-add="runner">${formBox({fields: [
      formField(`${aid}-url`, "Repository or organization", `<input id="${esc(aid)}-url" data-k="runner:url" value="${esc(d.runner.url)}" spellcheck="false" autocomplete="off"
        placeholder="https://github.com/your-org" data-ph-short="organization URL" aria-label="repository or organization URL">`,
        {help: "a repository, or an organization for all of its repositories"}),
      formField(`${aid}-forge`, "Host", `<select id="${esc(aid)}-forge" data-k="runner:forge" aria-label="host kind">${
        optionList([["", "from the address"], ["github", "GitHub"], ["gitea", "Gitea or Forgejo"]], d.runner.forge || "")}</select>`,
        {help: "GitHub, or act_runner for Gitea, Forgejo and Codeberg"}),
      formField(`${aid}-token`, "Token", `<input id="${esc(aid)}-token" data-k="runner:token" type="password" value="${esc(d.runner.token || "")}" spellcheck="false" autocomplete="off"
        placeholder="paste a token" aria-label="runner token">`, {help: "a token that may register runners there. Stored on the controller only"}),
      formField(`${aid}-labels`, "Extra labels", `<input id="${esc(aid)}-labels" data-k="runner:labels" value="${esc(d.runner.labels)}" spellcheck="false" autocomplete="off"
        placeholder="gpu, android" aria-label="labels">`, {help: `comma-separated. aerieos, self-hosted, linux, the arch and ${n.name} are always on`})],
    state: `<span class="state">Install on the runner's row registers it</span>`,
    foot: [`<button type="button" class="stop" data-nrunnercancel>Cancel</button>`,
      `<button type="button" class="primary" data-nrunneradd ${busyNow ? "disabled" : ""} title="save the token and add the runner to this node">Add runner</button>`]})}</div>`
    : "";
  // No head (a head of a state pill and a count over
  // a lone button said again what the header and each runner's row say):
  // `between`, every node's runner at a glance (runnerRows) where there
  // are several, then this node's runners as a list of their own, a card,
  // the add band, Add runner under the list it adds
  // to, and at the foot what a workflow does to reach this node.
  return `${between}
      ${addbar ? `<div class="field">${addbar}</div>` : ""}
      <div class="ndruns">${acts ? `<div class="field ndrunhead"><b>Runners</b><span class="dim">${slots.length}</span><span class="sp"></span><span class="actbar ndrunadd">${acts}</span></div>` : ""}${
        rows ? tblWrap(RUN_COLS, rows, "ndrunrecs") : `<div class="empty ndrunnone">No runner on this node yet.</div>`}</div>
      ${slots.length ? `<div class="field toolfoot ndrunpin"><div class="hint">This node's name pins a job here:
        <pre class="ndcmd">runs-on: [self-hosted, ${esc(n.name.replace(/[^A-Za-z0-9._-]/g, "-").slice(0, 40))}]</pre></div></div>` : ""}`;
}

// The node's sessions (roadmap #24): whether this machine runs them, what a
// session there gets, and which are open right now. The reasons a project
// cannot be sent here are the proxy's (server.session_target), repeated in
// the same words so the row and the refusal agree.
// A node holds its projects as a copy kept in step through the controller,
// the one way it holds them: each project's state, and the
// presses that take it off its copy and back.
function nodeSyncRow(n){
  if (n.kind !== "agent") return "";
  const rows = Object.entries(n.reported?.sync || {});
  const one = ([p, v]) => `<code>${esc(p)}</code> ${v.error ? `<span class="bad">${esc(v.error)}</span>`
    : !v.ready ? `copying${v.copying ? ` (${v.copying} to go)` : ""}`
    : v.pending ? `${v.pending} change${v.pending === 1 ? "" : "s"} going up` : "in step"}`;
  const conf = n.config || {}, live = n.live ? "" : "disabled";
  // Off its synced copy: no projects and no sessions here, the
  // copies removed or on their way out, and one press back.
  if ((conf.workspace || "sync") !== "sync"){
    const c = n.reported?.sync_clean || {};
    const done = conf.clean && c.token === conf.clean;
    return `<div class="sub">This node holds no spaces, so no session starts here${
      !conf.clean ? "." : !done ? "; its copies are being removed." : c.error
        ? `; its copies could not all be removed: <span class="bad">${esc(c.error)}</span>`
        : `; its copies were removed, ${esc(gb(Math.round((c.freed || 0) / 1048576)))} freed.`}</div>
    <div><button type="button" data-nd="to-sync" ${live} ${conf.clean && !done ? "disabled" : ""}>Move to a synced copy</button></div>`;
  }
  // Leaving it: sessions held while what is left goes up, then Clean up.
  if (conf.leaving){
    const d = n.reported?.sync_drain;
    const left = d ? [d.files ? `${d.files} file change${d.files === 1 ? "" : "s"}` : "",
                      d.claude ? `${d.claude} conversation file${d.claude === 1 ? "" : "s"}` : ""].filter(Boolean) : [];
    const drained = d && d.walked && !left.length;
    return `<div class="sub">Leaving its synced copy: no session starts here, and ${
      !d ? "the node has not said yet what is left to send up"
      : left.length ? `${left.join(" and ")} still to go up to the controller`
      : !d.walked ? "the node is looking at every file once more" : "everything here has reached the controller"}.</div>
    <div><button type="button" data-nd="sync-clean" ${live} ${drained ? "" : "disabled"}>Clean up /workspace</button>
      <button type="button" data-nd="sync-resume" ${live}>Keep syncing</button></div>`;
  }
  // In step, each repository's state is on its row in Repositories, with
  // Stop syncing under them (said twice otherwise).
  void rows; void one;
  return "";
}
// A repository's copy here, as its row in Repositories says it.
function nodeSyncSaid(n, name){
  const v = (n.reported?.sync || {})[name];
  if (!v || n.kind !== "agent") return "";
  return v.error ? `<span class="bad">${esc(v.error)}</span>`
    : !v.ready ? `copying${v.copying ? ` (${v.copying} to go)` : ""}`
    : v.pending ? `${v.pending} change${v.pending === 1 ? "" : "s"} going up` : "in step";
}

// Hosting only: a node that runs containers sent to
// it and nothing else, so nothing of it comes back to the controller. Said in
// the Sessions section, since what it takes away is sessions and code.
// The door in for SSH: what the machine reports, or what the enroll
// script set up while it has not reported yet; the switch is a system job,
// and the line says the ssh command to use.
// What a PC needs to come in through a cloudflared door (the
// operator's own way in to a hosting node): an ~/.ssh/config block named
// for the node, so every server keeps its own name and its own saved
// password rather than all of them being localhost:22, and `ssh NAME`.
// MobaXterm's own SSH sessions read no ssh config, so it is said how it
// gets there: a session that runs `ssh NAME` in its local terminal.
function nodeDoorConfig(n, d){
  const host = d.host || "HOST", user = n.config?.user || "bb";
  const alias = String(n.name || "node").toLowerCase().replace(/[^a-z0-9._-]+/g, "-");
  return `<pre class="ndcmd"># in ~/.ssh/config on your PC, with cloudflared installed there
Host ${esc(alias)}
  HostName ${esc(host)}
  User ${esc(user)}
  ProxyCommand cloudflared access ssh --hostname %h</pre>
      <div class="sub">Then <code>ssh ${esc(alias)}</code>. In MobaXterm, whose own SSH sessions read no ssh config, make a Shell session that runs <code>ssh ${esc(alias)}</code>, or type it in its local terminal.</div>`;
}

// What the node has beyond the base: each feature bb-sandbox installs
// and removes, with Install or Uninstall on its row, the same install the
// enroll script's tick ran. A row that cannot be pressed says why under it,
// muted; the firewall is a hosting-only node's alone.
// ---- the model router (router.py) ----
// LiteLLM on this node with the provider keys, Ollama beside it where it is
// on, and the projects allowed to use it, each with a key of its own. Read
// per node from /api/router when the section first draws and after each
// press; a key field says only that it is set, and a value typed replaces
// it at Save. Deploy, Save and Remove are the nginx page's shape: a
// written System container, built by a compose job on the node.
// ---- USB ----
// The machine's USB devices, each with what holds it (the host, a VM,
// nothing), Give to a VM and Take back, and its USB controllers with what
// hangs off each, given whole through the VM's Hardware dialog. Drawn only
// on a node with VM host installed: without one there is nothing to give a
// device to. The VMs on this node come from the VMs page's own read.
let nodeUsbAsked = false;       // the VMs read asked for once by the USB section
function usbHolder(u, vmsHere){
  // The VM holding it, by the device's name as the node keeps it on the VM.
  const same = (a, b) => a.vendor === b.vendor && a.product === b.product
    && (a.serial && b.serial ? a.serial === b.serial : a.port && b.port ? a.port === b.port : true);
  return vmsHere.find(v => (v.usb || []).some(k => same(k, u))) || null;
}
function usbWords(u){
  const id = `${(u.vendor || "").slice(2)}:${(u.product || "").slice(2)}`;
  const speed = u.speed ? `${+u.speed >= 1000 ? `${+u.speed / 1000} Gb/s` : `${u.speed} Mb/s`}` : "";
  return [id, u.serial ? `serial ${u.serial}` : "", u.port ? `bus ${u.bus || u.port.split("-")[0]} port ${u.port}` : "", speed,
          u.driver ? `held by ${u.driver}` : ""].filter(Boolean).join(" · ");
}
function nodeUsbSection(n){
  const hw = n.reported?.vm_host;
  if (!n.reported?.features?.vmhost?.installed || !hw) return "";
  const title = ndTitle("usb");
  // The VMs page's own read, and this page drawn again once it lands.
  if (vmsData === null && !nodeUsbAsked){ nodeUsbAsked = true; loadVms().then(() => { readMoved("nodes"); drawPanes(); }); }
  const vmsHere = (vmsData?.vms || []).filter(v => v.node === n.id && !["making", "removing", "failed", "missing"].includes(v.state));
  const admin = !!state?.can?.admin && nodeMay(n) === "write";
  const why = !n.live ? ND_UNREACHED : "";
  const pick = (u, key) => vmsHere.length ? `<select data-usbvm="${key}" aria-label="the VM to give ${esc(u.name || "this device")} to">${vmsHere.map(v => `<option value="${esc(v.project)}/${esc(v.name)}">${esc(v.project)}/${esc(v.name)} (${esc(v.state)})</option>`).join("")}</select>
      <button type="button" data-usbgive="${key}">Give to a VM</button>` : `<span class="sub dim">no VM on this node to give it to</span>`;
  const rows = (hw.usb || []).map((u, i) => {
    const key = String(i);
    const held = usbHolder(u, vmsHere);
    const pill = held ? `<span class="pill ok">${esc(held.project)}/${esc(held.name)}</span>`
      : u.use?.length ? `<span class="pill">the host</span>` : `<span class="pill">free</span>`;
    const uses = u.use?.length ? `<div class="sub dim">The host uses it: ${esc(u.use.join("; "))}.</div>` : "";
    const heldLine = held ? `<div class="sub">${esc(held.project)}/${esc(held.name)} has it${held.state === "running" ? " now, and at its next start" : " from its next start"}.</div>` : "";
    const acts = !admin || why ? "" : held
      ? `<button type="button" data-usbtake="${key}" data-vm="${esc(held.project)}/${esc(held.name)}">Take back</button>`
      : u.use?.length ? "" : pick(u, key);
    return `<div class="row ndusb" data-usb="${esc(u.vendor)}:${esc(u.product)}"><div class="grow">
        <div class="name">${esc(u.name || "USB device")} ${pill}</div>
        <div class="sub data">${esc(usbWords(u))}</div>${uses}${heldLine}</div>
        <span class="acts">${acts}</span></div>`;
  });
  // Its USB controllers (step 4): the advanced way, a whole controller to a
  // VM through VFIO, from the VM's Hardware dialog; what hangs off each,
  // its IOMMU group, and what the host needs that shares the group.
  // One line each, as a table: what is true of all of them (the IOMMU off,
  // or how one is given) said once over it, and a reason one stays the
  // host's under its own line.
  const ctls = (hw.pci || []).filter(p => (p.class || "").startsWith("0x0c03"));
  const ctlCols = [{label: "Controller"}, {label: "Driver", w: "minmax(0,.7fr)"},
    ...(ctls.some(p => p.group) ? [{label: "IOMMU group", w: "minmax(0,.6fr)"}] : []), {label: "Carries", w: "minmax(0,1.6fr)"}];
  const ctlRows = ctls.map(p => {
    const on = (hw.usb || []).filter(u => u.ctl === p.addr).map(u => u.name || `${String(u.vendor || "").slice(2)}:${String(u.product || "").slice(2)}`);
    const mates = (hw.pci || []).filter(q => q.addr !== p.addr && p.group && q.group === p.group && q.host);
    const holder = vmsHere.find(v => (v.hw?.devices || []).some(d => d.type === "pci" && d.addr === p.addr));
    const cant = !hw.iommu ? ""
      : mates.length ? `Shares IOMMU group ${esc(p.group)} with ${esc(mates.map(m => `${m.addr} (${m.host})`).join(", "))}, which the host needs, so it stays.`
      : p.host ? `The host needs it: ${esc(p.host)}.` : "";
    return `<div class="row ndusbctl" data-usbctl="${esc(p.addr)}">${tblLine(ctlCols, [
        `${esc(p.addr)}${holder ? ` <span class="pill ok">${esc(holder.project)}/${esc(holder.name)}</span>` : ""}`,
        esc(p.driver || "no driver"), ...(ctlCols.length === 4 ? [esc(p.group || "")] : []),
        esc(on.length ? on.join(", ") : "nothing")])}${cant ? `<div class="sub dim">${cant}</div>` : ""}</div>`;
  });
  const ctlSaid = !hw.iommu ? "The IOMMU is off here, so none can go to a VM: the Features section turns it on."
    : "Each is given whole to a stopped VM under Settings… on the VMs page, with everything on it.";
  const body = `<div class="field"><div class="sub">A device given to a VM is attached now if it runs, and from its next start if not${
      helpIcon("It is kept in the VM's definition and found again by its serial after a replug or a reboot, by its port when two are alike. A device the host boots from, serves storage on or has in a pool stays the host's.")}</div></div>
    ${why ? `<div class="sub dim">${why}</div>` : ""}
    ${rows.length ? `<div class="rows">${rows.join("")}</div>` : `<div class="empty">No USB device on this machine${n.reported?.at ? "" : " that it has reported yet"}.</div>`}
    ${ctlRows.length ? `<div class="field"><div class="hint">Controllers</div><div class="sub">${esc(ctlSaid)}</div></div>${
      tblWrap(ctlCols, ctlRows.join(""), "ndusbctls")}` : ""}`;
  const held = (hw.usb || []).filter(u => usbHolder(u, vmsHere)).length;
  return docSection("nodes", "usb", title, hw.usb?.length ? `${hw.usb.length} device${hw.usb.length === 1 ? "" : "s"}${held ? `, ${held} in a VM` : ""}` : "", body);
}
// The controller's own machine's name and time zone:
// set through the node's root agent, a system job each; the zones the
// browser knows, offered as a list to type into. Nowhere else: another
// node's name is its own administrator's.
const SPINDOWN_WORDS = [["0", "never"], ["5", "after 5 minutes"], ["10", "after 10 minutes"], ["15", "after 15 minutes"], ["20", "after 20 minutes"],
                        ["30", "after 30 minutes"], ["60", "after an hour"], ["120", "after two hours"]];
function nodeMachineSection(n){
  if (!n.config?.own) return "";
  const r = n.reported || {};
  const admin = !!state?.can?.admin && nodeMay(n) === "write";
  const why = !n.live ? ND_UNREACHED : "";
  let zones = [];
  try{ zones = Intl.supportedValuesOf("timeZone"); }catch(e){ zones = []; }
  // One form: its three fields on the grid, Apply at its foot.
  const off = admin && !why ? "" : " disabled";
  const body = `<div class="field"><div class="sub">What the machine is called on the network, and the time zone its clock, logs and schedules read.</div></div>
    ${why ? `<div class="sub dim">${esc(why)}</div>` : ""}
    ${formBox({fields: [
        formField("ndMachName", "Name", `<input id="ndMachName" type="text" data-k="machinename" value="${esc(r.hostname || n.name || "")}" maxlength="63" autocomplete="off" spellcheck="false"${off}>`),
        formField("ndMachTz", "Time zone", `<select id="ndMachTz" data-k="machinetz"${off}>${
          optionList([...new Set([r.timezone || "UTC", "UTC", ...zones])].map(z => [z, z]), r.timezone || "UTC")}</select>`),
        formField("ndMachSpin", "Spin down disks", `<select id="ndMachSpin" data-k="machinespin"${off}>${optionList(SPINDOWN_WORDS, String(r.spindown ?? 0))}</select>`,
          {hint: "Hard disks stop after this long idle, and take a few seconds to answer the next read."})],
      foot: [admin && !why ? `<button type="button" class="primary" data-nd="machine-apply" disabled>Apply</button>` : ""]})}`;
  return docSection("nodes", "machine", ndTitle("machine"), [r.hostname || "", r.timezone || "", r.spindown ? `disks spin down after ${r.spindown} min` : ""].filter(Boolean).join(" · "), body);
}
// Reporting: the controller's own machine's CPU, memory,
// network, disk I/O and temperatures over six hours, a day, a week or a
// month, kept on the controller at falling resolution (history.py) and
// drawn as the hour's charts are, one measure each, side by side; the
// span is a row of buttons, the day first.
const ND_SPANS = [["6h", "6 hours"], ["day", "a day"], ["week", "a week"], ["month", "a month"]];
const ND_REPORT = [["cpu", "CPU", v => `${Math.round(v)}%`, 100], ["mem", "Memory", v => `${Math.round(v)}%`, 100],
                   ["rx", "Network in", v => `${humanBytes(v)}/s`, 1], ["tx", "Network out", v => `${humanBytes(v)}/s`, 1],
                   ["read", "Disk read", v => `${humanBytes(v)}/s`, 1], ["write", "Disk write", v => `${humanBytes(v)}/s`, 1],
                   ["temp", "CPU temperature", v => `${Math.round(v)} °C`, 100], ["disk_temp", "Disk temperature", v => `${Math.round(v)} °C`, 100]];
function nodeReportSection(n){
  if (!n.config?.own) return "";
  const h = ndHistory[n.id] || {span: "day", data: null};
  const picker = `<div class="pseg" role="group" aria-label="span">${ND_SPANS.map(([k, w]) => `<button type="button" data-ndspan="${k}"${h.span === k ? ' class="on" aria-pressed="true"' : ' aria-pressed="false"'}>${esc(w)}</button>`).join("")}</div>`;
  let body;
  if (!h.data) body = `${picker}${skRows(2)}`;
  else if (h.data.error) body = `${picker}<div class="hint bad">${esc(h.data.error)}</div>`;
  else {
    const f = h.data.fields || [], pts = h.data.points || [];
    const series = key => { const i = f.indexOf(key); return i < 0 ? [] : pts.map(p => [p[0], p[1 + i]]).filter(x => typeof x[1] === "number"); };
    const drawn = ND_REPORT.map(([key, title, fmt, max]) => { const s = series(key); return s.length ? hourChart(`rep:${key}:${n.id}`, title, s, fmt, max, h.span) : ""; }).filter(Boolean);
    body = `${picker}${drawn.length ? `<div class="charts ndcharts">${drawn.join("")}</div>` : `<div class="empty">Nothing yet: the first point lands five minutes after the agent's first sample.</div>`}
      <div class="hint">Kept as five-minute means for two days, then hourly for two months.</div>`;
  }
  return docSection("nodes", "report", ndTitle("report"), ND_SPANS.find(x => x[0] === h.span)?.[1] || "", body);
}
function loadHistory(nid, span){
  ndHistory[nid] = {span, data: null};
  return reading("nodes.history", async () => {
    const data = await getJSON(`/api/history?node=${encodeURIComponent(nid)}&span=${encodeURIComponent(span)}`);
    ndHistory[nid] = {span, data: data.error ? {error: "history: " + data.error} : data};
    readMoved("nodes");
  });
}
function wireReportSection(root, n){
  const sect = root.querySelector('details[data-sect="nodes:report"]');
  if (!sect || !n.id) return;
  sect.querySelectorAll("[data-ndspan]").forEach(b => b.onclick = () => loadHistory(n.id, b.dataset.ndspan));
  // Read when the section is opened, and again when its span is picked;
  // nothing polls: the next open reads again.
  if (!ndHistory[n.id] && sect.open) loadHistory(n.id, "day");
  sect.ontoggle = () => { if (sect.open && !ndHistory[n.id]) loadHistory(n.id, "day"); };
  const fmtOf = id => (ND_REPORT.find(([k]) => id.startsWith(`rep:${k}:`)) || [, , v => `${Math.round(v)}%`])[2];
  wireCharts(sect, fmtOf);
}
// The controller's own machine's power: its UPS as NUT
// reads it, drawn only where the UPS feature is installed: the status in
// words, the charge as a meter, the minutes left and the load; and what
// happens on a low battery, which is the feature's own.
function nodePowerSection(n){
  if (!n.config?.own) return "";
  const fe = n.reported?.features?.ups || {}, up = n.reported?.ups || {};
  if (!fe.installed && !up.answers) return "";
  const onBattery = /\bOB\b/.test(up.status || ""), low = /\b(LB|FSD)\b/.test(up.status || "");
  const body = !up.answers ? `<div class="sub dim">The UPS does not answer: its USB cable, or NUT's driver (ups.conf names usbhid-ups, which nearly every USB UPS speaks).</div>`
    : `<div class="row stack2"><div class="grow">
        <div class="name">${esc(up.model || "UPS")} <span class="pill${low ? " bad" : onBattery ? " warn" : " ok"}">${esc(up.words || up.status || "")}</span></div>
        ${typeof up.charge === "number" ? `<div class="ndmeters">${meter("charge", up.charge, `${up.charge}%`, typeof up.runtime_s === "number" ? `${Math.round(up.runtime_s / 60)} min left` : "")}</div>` : ""}
        ${factGrid([["Load", typeof up.load === "number" ? `${up.load}%` : ""], ["On a low battery", "the machine shuts down cleanly (NUT's monitor), and starts again when the power is back if its firmware says so"]])}
      </div></div>`;
  return docSection("nodes", "power", ndTitle("power"), up.answers ? esc(up.words || "") : "silent", body, {cls: low ? "bad" : onBattery ? "warn" : ""});
}
function wireMachineSection(root, n){
  const sect = root.querySelector('details[data-sect="nodes:machine"]');
  if (!sect) return;
  const name = sect.querySelector('[data-k="machinename"]'), tz = sect.querySelector('[data-k="machinetz"]'), spin = sect.querySelector('[data-k="machinespin"]'), b = sect.querySelector('[data-nd="machine-apply"]');
  if (!b) return;
  const r = n.reported || {};
  const wake = () => { b.disabled = (name.value.trim().toLowerCase() === (r.hostname || n.name || "").toLowerCase()) && tz.value.trim() === (r.timezone || "") && spin.value === String(r.spindown ?? 0); };
  name.oninput = wake; tz.oninput = wake; spin.onchange = wake;
  b.onclick = () => pressing(b, async () => {
    const body = {action: "machine", id: n.id};
    if (name.value.trim().toLowerCase() !== (r.hostname || n.name || "").toLowerCase()) body.hostname = name.value.trim();
    if (tz.value.trim() !== (r.timezone || "")) body.timezone = tz.value.trim();
    if (spin.value !== String(r.spindown ?? 0)) body.spindown = parseInt(spin.value, 10);
    // Behind a system job at work there, queued and said so.
    const ahead = ndAhead(nodeOf(n.id) || n);
    busy(b, "Applying");
    const j = await postJSON("/api/v1/nodes", body);
    if (!j.error && ahead) ndQueuedSay(nodeOf(n.id) || n, ahead, "The name and time change");
    else notify(j.error || "set on the machine: its next check-in says the new name and zone", !!j.error);
    await refresh();
  });
}
function wireUsbSection(root, n){
  const sect = root.querySelector('details[data-sect="nodes:usb"]');
  if (!sect) return;
  const usb = n.reported?.vm_host?.usb || [];
  const named = u => ({vendor: u.vendor, product: u.product, serial: u.serial || "", port: u.port || ""});
  sect.querySelectorAll("[data-usbgive]").forEach(b => b.onclick = () => pressing(b, async () => {
    const u = usb[+b.dataset.usbgive];
    const [project, name] = (sect.querySelector(`[data-usbvm="${b.dataset.usbgive}"]`)?.value || "/").split("/");
    if (!u || !project) return;
    busy(b, "Giving");
    const j = await postJSON("/api/vms", {action: "usb-give", project, name, usb: named(u)});
    if (j.error) notify(j.error, true);
    else notify(`giving ${u.name || "the device"} to ${projLabel(project)}'s ${name}; the row says once the node reports back`);
    setTimeout(loadVms, 4000);
  }));
  sect.querySelectorAll("[data-usbtake]").forEach(b => b.onclick = () => pressing(b, async () => {
    const u = usb[+b.dataset.usbtake];
    const [project, name] = (b.dataset.vm || "/").split("/");
    if (!u || !project) return;
    busy(b, "Taking");
    const j = await postJSON("/api/vms", {action: "usb-take", project, name, usb: named(u)});
    if (j.error) notify(j.error, true);
    else notify(`${u.name || "the device"} is the host's again once the node reports back`);
    setTimeout(loadVms, 4000);
  }));
}

function nodeFeaturesSection(n){
  if (n.kind !== "agent") return "";
  const fe = n.reported?.features;
  const job = n.applying?.what === "feature" ? n.applying : null;
  const failed = n.last_apply?.what === "feature" && n.last_apply.state === "failed" ? n.last_apply : null;
  // A job that succeeded and a census that does not show it yet: the
  // machine has changed and has not said so, so its row waits for the report
  // the agent sends after every feature job rather than offering the press
  // that was just made. Read off what the census says, not off the clock:
  // the two land in the same second often enough that time cannot tell.
  const la = n.last_apply;
  const ahead = la?.what === "feature" && la.state === "succeeded" && fe?.[la.feature]
    && !!fe[la.feature].installed !== (la.op !== "remove")
    // ...for a few minutes at most: past that the machine has been changed
    // since by something else, and the row says what it reports.
    && Date.now() / 1000 - (la.ended || 0) < 300 ? la.feature : "";
  // Before its first report nothing is known of it: no feature is offered
  // as not installed with a live Install on the strength of no answer.
  const why = !n.reported ? "This node has not said what it has yet: its features are offered once it reports."
    : !n.reported.administers ? "This node's agent is not root on a managed machine, so its features are set on the machine itself."
    : !n.live ? ND_UNREACHED : "";
  const row = (fid, title, has, about, cant, more = "") => {
    // One pressed while another feature's job runs is queued behind it, so
    // it stays live and the press says so (ndQueuedSay).
    const mine = job?.feature === fid;
    // Its own job running, or done and the node not yet reporting it: its
    // word kept and the ring in its place (runAttr), saying which; done, it
    // is no press at all until the node has said so.
    const word = has ? "Uninstall" : "Install";
    const btn = ahead === fid ? `<button type="button"${runAttr(true, "Done, the node is reporting back")}>${word}</button>`
      : why || cant ? ""
      : `<button type="button" data-nd="feature" data-feature="${fid}" data-op="${has ? "remove" : "install"}"${
          runAttr(mine, job?.op === "remove" ? "Uninstalling" : "Installing")}>${word}</button>`;
    const fail = failed?.feature === fid ? `<div class="sub bad">The last try failed${failed.error ? `: ${esc(failed.error)}` : ""}; its job's log says more.</div>` : "";
    return `<div class="row ndfeat" data-feat="${fid}"><div class="grow">
        <div class="name">${esc(title)} <span class="pill${has ? " ok" : ""}">${has ? "installed" : "not installed"}</span></div>
        <div class="sub">${about}</div>${cant ? `<div class="sub dim">${cant}</div>` : ""}${fail}${more}</div>${btn}</div>`;
  };
  const vm = fe?.vmhost || {};
  // The installed edition's parts, on the controller's own
  // machine alone: storage for the Storage page's pools and array, shares
  // for the ones it makes; each says which of its tools answer.
  const sto = fe?.storage || {}, sh = fe?.shares || {};
  // The image carries these, so there is no marker and nothing to install or
  // take away: a machine with working pools does not read "not installed".
  const imaged = !!n.reported?.os_image?.version;
  const stoBuilt = imaged && sto.zfs && sto.mergerfs && sto.snapraid && sto.smart, shBuilt = imaged && sh.smb && sh.nfs;
  const ownRows = !n.config?.own ? [] : [
    row("storage", "Storage", !!sto.installed || !!stoBuilt,
      `ZFS, mergerfs, SnapRAID and SMART, for the pools, the array and the disks' health on the ${pageLink("storage", "Storage page")}.`,
      stoBuilt ? "Part of AerieOS: nothing to install." : "", fe ? `<div class="sub dim">${["zfs", "mergerfs", "snapraid", "smart"].map(k => `${k}: ${sto[k] ? "here" : "not here"}`).join(" · ")}</div>` : ""),
    row("shares", "Shares", !!sh.installed || !!shBuilt,
      `Samba and NFS, serving the shares the ${pageLink("storage", "Storage page")} makes, given to accounts there.`,
      shBuilt ? "Part of AerieOS: nothing to install." : "", fe ? `<div class="sub dim">${["smb", "nfs"].map(k => `${k}: ${sh[k] ? "here" : "not here"}`).join(" · ")}</div>` : ""),
    row("ups", "UPS", !!(fe?.ups || {}).installed,
      "NUT on a USB UPS: its charge and the minutes left in the Power section, the bell when the machine runs on battery, and a clean shutdown when the battery is low.",
      "", fe ? `<div class="sub dim">nut: ${(fe.ups || {}).nut ? "here" : "not here"}</div>` : "")];
  const rows = [...ownRows, row("vmhost", "VM host", !!vm.installed,
      `Runs virtual machines here with KVM through libvirt${vm.libvirt ? ` (libvirt ${esc(vm.libvirt)})` : ""}, as the jobs account and never a session.`,
      fe && vm.waits === "pool" && !vm.installed ? `VM host waits for this machine's system pool, where its VMs are kept: finish first setup (a pool made or adopted on the ${pageLink("storage", "Storage page")}), then install it.`
      : fe && !vm.kvm && !vm.installed ? "No /dev/kvm here, so a VM would run in software. On a VM, its host passes virtualization through: CPU mode host-passthrough and nested KVM on." : "",
      // Its settings (what its VMs may reach) are VM host's own, on the
      // VMs page for this node: this row installs and removes it.
      (vm.installed ? `<div class="sub">Its settings are on the ${pageLink("vms", "VMs page", `#/containers/vms/${encodeURIComponent(n.id)}`)}.</div>` : "")
      // A shared folder needs virtiofsd, which an install from before it did
      // not bring; installing again adds what is missing and keeps the rest.
      + (vm.installed && vm.virtiofs === false ? `<div class="sub">A VM's shared folder needs virtiofsd and VM host's wrapper for it, which are not all here yet.
        ${why || (job?.feature === "vmhost") ? "" : `<button type="button" data-nd="feature" data-feature="vmhost" data-op="install">Bring in shared folders</button>`}</div>` : ""))];
  if (n.config?.host_only)
    rows.push(row("firewall", "Hosting firewall", !!fe?.firewall?.installed,
      "Takes in only 80 and 443, a port a container publishes included; port 22 as the SSH door leaves it.", ""));
  // The IOMMU on the kernel's command line: what passing a
  // PCI device or a whole USB controller to a VM needs. Installed is the
  // line written; on is what the running kernel says, after a restart.
  const io = fe?.iommu || {};
  if (vm.installed || io.installed)
    rows.push(row("iommu", "IOMMU", !!io.installed,
      `Lets a PCI device or a whole USB controller go to a VM (intel_iommu=on or amd_iommu=on with iommu=pt on the kernel's command line).${
        io.installed ? (io.on ? " On now." : " Not on yet: restart the machine; if it stays off after that, turn VT-d or AMD-Vi on in its firmware.")
          : io.on || n.reported?.vm_host?.iommu ? " On already, set outside AerieOS." : ""}`,
      ""));
  // The NVIDIA card to a VM: bound to vfio-pci from boot, so
  // the host's driver never takes it and a VM's start finds it free; this
  // machine and its containers do without it while it is marked so.
  const gv = fe?.gpuvm || {};
  if (n.reported?.gpu_card || gv.installed)
    rows.push(row("gpuvm", "NVIDIA card to a VM", !!gv.installed,
      `Gives the card${n.reported?.gpu_card ? ` (${esc(n.reported.gpu_card)})` : ""} to vfio-pci from boot, so one VM takes it under Settings… on the VMs page; this machine and its containers do without it meanwhile.${
        gv.installed ? (gv.bound ? " Held by vfio-pci now." : " Not yet: restart the machine.") : " This machine's now."}`,
      ""));
  // The features installed elsewhere on the page: each said as
  // the machine reports it, with the press that installs or removes it where
  // it already lives, since those take a license to accept (Google's, NVIDIA's)
  // or a secret (a door's token, a forge's) that is the person's to give.
  const r = n.reported || {};
  // Its presses only for an account that may change the node: one that may
  // read it sees what is installed and no way onto a page it is not given.
  const writes = nodeMay(n) === "write";
  const elsewhere = (fid, title, has, about, btn) => `<div class="row ndfeat" data-feat="${fid}"><div class="grow">
      <div class="name">${esc(title)} <span class="pill${has ? " ok" : ""}">${has ? "installed" : "not installed"}</span></div>
      <div class="sub">${about}</div></div>${writes ? btn : ""}</div>`;
  const others = [];
  if (!n.config?.host_only)
    others.push(elsewhere("sessions", "Sessions", !!r.session?.user,
      r.session?.user ? `Sessions run here as ${esc(r.session.user)}, kept off Docker and root.` : "No session account on this machine: enrolling it again with Sessions run on it ticked makes one.",
      `<button type="button" data-nd="reenroll" title="a new script for this machine, with the ticks changed">Enroll again…</button>`));
  others.push(elsewhere("door", "SSH door", !!r.door?.installed,
    r.door?.installed ? `${esc(r.door.kind)}, opened and shut under Sessions.` : "A way in for ssh through a tunnel; its token is given in the enroll script.",
    `<button type="button" data-nd="reenroll" title="a new script for this machine, with the door's token in it">Enroll again…</button>`));
  if (r.gpu_card)
    others.push(elsewhere("gpu", "GPU driver", !!r.gpu_driver?.installed, "NVIDIA's driver, installed from its card in the Library, where its license is accepted, and removed on the Installed page.",
      `<button type="button" data-ndtc="${esc(n.id)}">Library</button>`));
  const emu = (r.store_dirs?.android || []).includes("emulator");
  others.push(elsewhere("emulator", "Android emulator", emu, "The emulator and its system images, from the Library, where Google's SDK license is accepted.",
    `<button type="button" data-ndtc="${esc(n.id)}">Library</button>`));
  // The model router: a card of the Library's on this node, configured there.
  others.push(elsewhere("router", "Model router", false, "LiteLLM with your provider keys, Ollama beside it, deployed and configured from its card on the Library with this node picked.",
    `<button type="button" data-ndtc="${esc(n.id)}">Library</button>`));
  const runs = ((r.services || {}).runners || []).length;
  others.push(elsewhere("runner", "CI runner", runs > 0, runs ? `${runs} runner${runs === 1 ? "" : "s"} registered here.` : "A forge's runner, registered with a token from the forge on the CI runner page.", ""));
  rows.push(...others);
  // Every row's own pill, so the count cannot say other than the rows do.
  const have = fe ? [...new Set([...rows, ...others])].filter(h => / ok">installed/.test(h)).length : 0;
  return docSection("nodes", "features", ndTitle("features"), fe ? (have ? `${have} installed` : "none installed") : "",
    `${why ? `<div class="sub dim ndfeatwhy">${why}</div>` : ""}${rows.join("")}`);
}

// How the node reaches the controller, chosen in Enroll node and kept on
// its record (what is the node's reads on its row;
// the controller's own tunnel stays in Settings). Read-only: changing it
// is enrolling again.
function nodeDoorRow(n){
  if (n.kind !== "agent") return "";
  const d = n.reported?.door || n.config?.door;
  if (!d?.kind) return "";
  const known = !!n.reported?.door;
  const cmd = d.kind === "cloudflared"
    ? `ssh -o ProxyCommand="cloudflared access ssh --hostname ${esc(d.host || "HOST")}" ${esc(n.config?.user || "bb")}@${esc(d.host || "HOST")}`
    : `ssh ${esc(n.config?.user || "bb")}@${esc(d.host || n.name)}`;
  // The machine's own way in, for a person with a shell on it, whatever
  // projects it hosts: one hostname, picked when it was enrolled, not a
  // project's (asked whether each project needed one).
  return `<div class="field nddoor">
      <div class="sub">The SSH door lets you into this machine itself, as <code>${esc(n.config?.user || "bb")}</code>; ${
        d.kind === "cloudflared" ? "Cloudflare Access decides who reaches it" : "the tailnet's ACLs decide who reaches it"}. The spaces it hosts need none of their own.</div>
      ${known && d.installed ? `<div class="actbar"><span class="sp"></span><button type="button" data-nd="door" data-on="${d.active ? "0" : "1"}" ${n.live ? "" : "disabled"}>${d.active ? "Shut the door" : "Open the door"}</button></div>` : ""}
      ${known && d.installed && d.active ? (d.kind === "cloudflared" ? nodeDoorConfig(n, d) : `<pre class="ndcmd">${cmd}</pre>`) : ""}
    </div>`;
}

function nodeHostRow(n){
  if (n.kind !== "agent") return "";
  return n.config?.host_only
    ? `<div class="sub">It hosts containers only: no space lists it, nothing of a session runs here, and its agent may
        ask for its own jobs, its images and a container's data alone.</div>
       ${n.config?.tunnel?.kind === "public"
         ? `<div class="sub dim ndhostfixed">It reaches the controller through a public hostname, so it stays hosting only.</div>`
         : `<div class="addbar ctlrow"><button type="button" data-nd="host-off">Let spaces use it again</button></div>`}`
    : `<div class="addline"><div class="sub dim">A node that only runs containers sent to it (a web-facing one) can be made
        hosting only: no code, no sessions, and nothing of it comes back but its own jobs.</div>
       <div class="addbar ctlrow"><button type="button" data-nd="host-only" ${n.live ? "" : "disabled"}>Make it hosting only</button></div></div>`;
}

// Why a node cannot be disabled or un-enrolled now, as nodes.node_in_use
// says it: its accounts' sessions and the containers running there.
function ndInUse(n){
  const rep = n.reported || {};
  const sessions = (rep.sessions || []).filter(s => /^u_[0-9a-f]{8}~/.test(String(s?.name || "")));
  const ctrs = Object.keys(rep.published || {});
  const bits = [];
  if (sessions.length) bits.push(`end its ${sessions.length} session${sessions.length === 1 ? "" : "s"} on the Sessions card`);
  if (ctrs.length) bits.push(`bring down its ${ctrs.length} container${ctrs.length === 1 ? "" : "s"} on the Containers page`);
  return bits.join(" and ");
}

// Un-enroll: the one way off. Where the machine can
// be cleaned (its agent dialing in, provisioned by AerieOS) the dialog
// says what always goes (the agent, the session isolation, the accounts)
// and offers three rings to tick: the stores on its disk, what was
// configured from the dashboard after enrolling, and a hosting node's
// doors and proxy, ticked for one. Anywhere else the node is removed here
// only, and the dialog says AerieOS's pieces stay on the machine.
// What un-enrolling takes off a machine and what it leaves, said the same
// way in a node's Un-enroll and in Reset AerieOS.
// `all`: everything goes (Reset un-enrolls with every part); otherwise the
// parts the dialog's boxes choose are said as such.
function unenrollWhat(all){
  return `<div class="resetwhat">
      <b>What un-enrolling takes off a machine AerieOS set up</b>
      <ul>
        <li>The agent and its service, and the tunnel to this controller.</li>
        <li>The sessions' firewall rules and networks, and the job and session accounts with their homes.</li>
        <li>${all ? "" : "If ticked below: "}what was set up from the dashboard after enrolling: the mounts and their fstab lines, the CI runners, the GPU display.</li>
        <li>${all ? "" : "If ticked below: "}what it was given as a host: the SSH door with its token, the port 22 rule, and the nginx container.</li>
      </ul>
      <b>What stays</b>
      <ul>
        <li>Docker, the system packages, and what is on the shares.</li>
        <li>Its stores on its own disk (toolchains, caches, artifacts), unless that box is ticked.</li>
        <li>Anything the provisioner installed for the machine itself.</li>
      </ul>
      The node leaves the Nodes page and its tokens stop working; to use the machine again, enroll it again.
      A machine that is only removed here keeps AerieOS's pieces until it is uninstalled at its own console.
    </div>`;
}

function openUnenroll(n){
  const modal = document.getElementById("ndmodal"), body = document.getElementById("ndBody");
  if (!modal || !body) return;
  const clean = !!(n.live && n.reported?.sandbox);
  const host = !!n.config?.host_only;
  document.getElementById("ndTitle").textContent = `Un-enroll ${n.name}?`;
  drawHTML(body, clean ? `<div class="field">
      <div class="hint">Are you sure? AerieOS is uninstalled from ${esc(n.name)}, then the node is removed here. Its job account is <code>${esc(n.config?.user || "bb")}</code>.</div>
      ${unenrollWhat(false)}
      <label class="ndcap"><input type="checkbox" id="ndUnStores"> Also delete the stores on its disk: the toolchains, the caches, the artifacts, dev instance data, and the synced space copies</label>
      <label class="ndcap"><input type="checkbox" id="ndUnConf"> Also undo what was set up from the dashboard after enrolling: the mounts and their fstab lines, the runners, the GPU display</label>
      <label class="ndcap"><input type="checkbox" id="ndUnDoors"${host ? " checked" : ""}> Also shut what it was given as a host: the SSH door with its token, the port 22 rule, and the nginx container</label>
    </div>
    ${dlgFoot(`<button type="button" id="ndUnCancel">Cancel</button>`, `<button type="button" class="danger" id="ndUnGo">Un-enroll</button>`)}`
  : `<div class="field">
      <div class="hint bad">Are you sure? The machine cannot be cleaned from here: ${n.live ? "it was not provisioned by AerieOS" : "it is not answering"}. The node is removed here and its tokens revoked; AerieOS's pieces stay on the machine until it is uninstalled at its own console.</div>
    </div>
    ${dlgFoot(`<button type="button" id="ndUnCancel">Cancel</button>`, `<button type="button" class="danger" id="ndUnGo">Remove it here</button>`)}`);
  modal.hidden = false;
  const shut = () => { modal.hidden = true; };
  body.querySelector("#ndUnCancel").onclick = shut;
  const go = body.querySelector("#ndUnGo");
  go.onclick = async () => {
    busy(go, "Un-enrolling");
    const j = await nodeAct(clean
      ? {action: "uninstall", id: n.id, stores: !!body.querySelector("#ndUnStores")?.checked,
         configured: !!body.querySelector("#ndUnConf")?.checked, doors: !!body.querySelector("#ndUnDoors")?.checked}
      : {action: "retire", id: n.id});
    if (j.error){ notify(j.error, true); unbusy(go, clean ? "Un-enroll" : "Remove it here"); return; }
    shut();
    notify(clean ? `${n.name}: uninstalling; the row goes when the machine reports it done` : `${n.name} removed here`);
    await loadNodes();
  };
}

// The projects that have this node among theirs: read
// off the projects this account is shown, primary first in each. Which node
// a project uses is its settings' to say (not removed
// from here), so each one the account is on carries Settings, opening its
// settings at where it runs; one the account is not on says so.
function nodeProjects(id){
  return (state?.projects || []).filter(p => (p.prefs?.nodes || []).includes(id) || p.prefs?.node === id)
    .sort((a, b) => projLabel(a.name).localeCompare(projLabel(b.name), undefined, {sensitivity: "base"}));
}
// One line a space, as a table (the tables rule): the space, whether this
// node is its primary or one it also works on, each repository's copy here,
// and Settings. A node is the space's setting, not a repository's,
// so the list is of spaces and Settings opens the space's own dialog at
// its Nodes in one hop, where a node is taken off.
const NODE_PROJ_COLS = [{label: "Space"}, {label: "This node is", w: "minmax(0,.8fr)"},
  {label: "Copies here", w: "minmax(0,1fr)"}, {act: true, w: "7rem"}];
function nodeSpaces(id){
  const by = new Map();
  for (const p of nodeProjects(id)){
    const key = p.project || p.name;
    if (!by.has(key)) by.set(key, {key, label: state?.repos?.[key]?.name || projLabel(p.name), repos: [], mine: false, primary: false});
    const s = by.get(key);
    s.repos.push(p);
    s.mine ||= !!p.mine;
    s.primary ||= p.prefs?.node === id;
  }
  return [...by.values()].sort((a, b) => a.label.localeCompare(b.label, undefined, {sensitivity: "base"}));
}
function nodeProjectsSection(n){
  const list = nodeSpaces(n.id);
  const rows = list.map(s => {
    const first = s.repos[0].name, many = s.repos.length > 1;
    const copy = p => nodeSyncSaid(n, p.name) || (n.kind === "agent" ? `<span class="dim">not reported</span>` : "");
    const copies = many ? s.repos.map(p => `<div>${esc(projLabel(p.name))}: ${copy(p)}</div>`).join("") : copy(s.repos[0]);
    return `<div class="row ndproj" data-ndspace="${esc(s.key)}">${tblLine(NODE_PROJ_COLS, [
      `<button type="button" class="namelink" data-ndopen="${esc(first)}" title="open its notebook">${esc(s.label)}</button>`,
      s.primary ? "its primary" : "one it also works on",
      copies,
      s.mine ? `<button type="button" data-ndproj="${esc(first)}" title="a space's nodes are set in its settings, under Nodes">Settings</button>`
        : `<span class="dim">not yours</span>${helpIcon("Add yourself to the space to change which nodes it uses.")}`])}</div>`;
  }).join("");
  // Stop syncing, where the copies it stops are listed.
  const conf = n.config || {};
  const stop = n.kind === "agent" && !conf.host_only && (conf.workspace || "sync") === "sync" && !conf.leaving
    ? `<button type="button" data-nd="sync-stop" ${n.live ? "" : "disabled"}>Stop syncing</button>` : "";
  // The sentence and the button on one line: copies you cannot see may still
  // be here, so the button stands whether or not any row does.
  const body = rows ? `${tblWrap(NODE_PROJ_COLS, rows, "ndprojs")}${stop ? `<div class="field"><div class="actbar"><span class="sp"></span>${stop}</div></div>` : ""}`
    : `<div class="field"><div class="actbar"><span class="grow sub">No space you can see works on this node. A space's settings add one, under Nodes.</span>${stop}</div></div>`;
  return docSection("nodes", "projects", ndTitle("projects"), list.length ? `${list.length}` : "none", body);
}

function nodeSessionsSection(n){
  const se = n.reported?.session;
  const list = n.reported?.sessions || [];
  const host = !!n.config?.host_only;
  const iso = n.reported?.isolation;
  // What this node is, said as facts (the section was
  // a heap of lines from one install, a Save under every switch): who runs
  // the sessions, with what, how far each sees, how the node reaches the
  // controller, and its SSH door, the machine's own way in.
  const t = n.config?.tunnel;
  const reach = n.kind !== "agent" ? "" : !t ? "over the LAN" : t.kind === "public" ? `through ${t.host || "the public hostname"}, the controller's tunnel`
    : `through its tunnel, as ${t.addr || "its tunnel address"}`;
  const d = n.kind === "agent" ? (n.reported?.door || n.config?.door) : null;
  const door = !d?.kind ? "none" : `${d.kind}${d.host ? ` at ${d.host}` : ""}, ${!n.reported?.door ? "not reported yet" : !d.installed ? "not installed" : d.active ? "open" : "shut"}`;
  const ready = !host && se && typeof se === "object" && se.up;
  // The coding agents here, each with its version
  // (their own section said less than this line, and said it apart), and
  // which of them this account is signed in to here, each installed and
  // updated from the Library and signed in to on the Installed page.
  const agents = ready ? nodeAgentsHere(n) : [];
  const signed = agents.filter(a => agentOn(a.id, n.id));
  // The sessions open, counted by the space each is on rather than listed
  // by their tmux names; one this page cannot place is counted elsewhere.
  const bySpace = {};
  for (const x of list){ const p = sessionProject(x.name); bySpace[p] = (bySpace[p] || 0) + 1; }
  const open = Object.entries(bySpace).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .map(([p, k]) => p ? `${k} on ${projLabel(p)}` : `${k} elsewhere`).join(", ");
  const facts = factGrid([
    ["Sessions", host ? "none: it hosts containers only" : ready ? `run as ${se.user || "?"}` : ""],
    // None installed is a node used without one (a NAS), not a fault: the
    // row is left out rather than red.
    ["Coding agents", ready ? agents.map(a => `${a.product} ${a.version}`).join(", ") : ""],
    ["You are signed in to", agents.length ? (signed.map(a => a.name).join(", ") || "none of them") : "",
     {cls: `ndagents${signed.length ? "" : " warn"}`}],
    ["Each session", ready && iso ? (iso.sessions ? "sees only its own space" : "can read other spaces") : ""],
    ["Open now", ready ? open : ""],
    ["Reaches the controller", reach],
    ["SSH door", door],
  ], "ndsessfacts");
  let status, cls;
  const notes = [];
  if (host){
    [status, cls] = ["hosting only", "ok"];
  } else if (!se || typeof se !== "object"){
    [status, cls] = ["not reported", "warn"];
    notes.push(["The node has not said yet whether it runs sessions.", "warn"]);
  } else if (!se.up){
    [status, cls] = ["none", "warn"];
    notes.push([`${se.why || "no session account: provision it with --session-user"}. No session can start here until it is up.`, "warn"]);
  } else {
    const shared = !!iso && !iso.sessions;
    if (!se.boot) notes.push(["the agent could not read this machine's boot id, which a terminal here is checked against", "bad"]);
    if (shared) notes.push([`Sessions here can read each other's spaces: ${iso.why || "this machine cannot build a session's view"}.`, "warn"]);
    // It dials in and cannot be called back: every job runs, and a
    // terminal, a session and its files do not open.
    const un = n.unreached;
    if (un) notes.push([`This controller cannot open a terminal here (${un.at}: ${un.why}), so no session starts and its files cannot be read. Builds, tests and containers run.` +
      (un.met ? "" : " It needs an address this controller can reach, which a VM on its host's own network does not have."), "warn"]);
    [status, cls] = !se.boot ? ["blocked", "bad"]
      : un ? ["cannot be reached", "warn"]
      : [`${list.length ? `${list.length} open` : "ready"}${shared ? ", not isolated" : ""}`, shared ? "warn" : "ok"];
  }
  // It refused this controller's bundle, said in its own
  // words: its terminals and jobs run the aerie it had before.
  if (!host && n.bundle_held) notes.push([n.bundle_bare
    ? `Refused this controller's bundle: ${n.bundle_held}. It has none from before, so no toolchain or coding agent installs here and no session starts: its console can allow a build nobody signed (sudo aerieos-agent unsigned on).`
    : `Refused this controller's bundle: ${n.bundle_held}. Its terminals and jobs run the one it had.`, "warn"]);
  const body = `<div class="field">${facts}${notes.map(([x, c]) => `<div class="sub ${c}">${esc(x)}</div>`).join("")}</div>
    ${nodeSessSettings(n)}
    <div class="ndactions">
      ${nodeDoorRow(n)}
      ${nodeHostRow(n)}
      ${host ? "" : nodeSyncRow(n)}
    </div>`;
  return docSection("nodes", "sessions", ndTitle("sessions"), status, body, {cls});
}

// The section's settings, one group with one Save and Revert at its foot:
// every switch and number here is a draft until
// Save, which sends what changed and nothing else.
function nodeSessSettings(n){
  const host = !!n.config?.host_only;
  const set = host ? {fields: [nodeHostRootRow(n), nodePortsLocalRow(n)]}
    : {head: "Set here", says: "Each a draft until Save below.", fields: [nodeRootAsksRow(n), nodePortsLocalRow(n), nodeTurnsRow(n)]};
  const t = n.turns || {};
  // Sessions, said so: under the test workers' field it read as them.
  const now = host ? "" : `${t.working || 0} session${(t.working || 0) === 1 ? "" : "s"} working now${t.limit ? ` of ${t.limit}` : ""}${t.waiting ? `, ${t.waiting} waiting for a turn` : ""}`;
  // Its Save at work is drawn at work, as the storage Save is.
  const dirty = nodeSessDirty(n), saving = !!nodesConf[n.id]?.sessSaving;
  // One form: its switches and numbers on the form's grid, its Save
  // and Revert at the foot, ending where the fields end.
  return `<div class="ndsettings">${host ? "" : nodeSessFacts(n)}${formBox({groups: [set, nodeRoomGroup(n), ...(n.kind === "agent" ? [nodeAgentGroup(n)] : [])],
    state: `<span class="state${t.waiting ? " warn" : ""}">${esc(now)}</span>`,
    foot: [`<button type="button" data-nd="sess-save"${dirty && !saving ? "" : " disabled"}${saving ? ' aria-busy="true"' : ""}>Save</button>`,
      `<button type="button" class="caution" data-nd="sess-revert"${dirty ? "" : " disabled"}>Revert</button>`]})}
  </div>`;
}
// Whether a draft in the section differs from what the node has.
function nodeSessDirty(n){
  const c = nodeDraft(n).draft || {};
  const conf = n.config || {};
  const portsOn = "ports_local" in conf ? !!conf.ports_local : !!conf.host_only;
  return (c.rootAsks !== undefined && c.rootAsks !== !conf.no_root)
    || (c.portsLocal !== undefined && c.portsLocal !== portsOn)
    || (c.turnsText !== undefined && String(Number(c.turnsText) || 0) !== String((n.turns || {}).limit || 0))
    || (c.workersText !== undefined && String(Number(c.workersText) || 0) !== String(conf.test_workers || 0))
    || ND_ROOM.some(([k]) => c[`room.${k}`] !== undefined && c[`room.${k}`].trim() !== nodeRoomHas(n, k))
    || (c.agentWay !== undefined && c.agentWay !== nodeAgentWayHas(n));
}

// Room on this node: the disk it keeps free, when its memory
// warns and a container's default memory, each this node's own where set
// and blank for the install's (Controller settings, Room), so a small board
// and a big server are not held to one number. Saved with the section.
const ND_ROOM = [["room_floor_gb", "Disk kept free (GB)", "a build or a test does not start here with less free than this, the bell says so, and under twice it the hourly prune clears old build caches and images", 1, 1000],
  ["room_mem_pct", "Memory warning (% in use)", "the bell says so when this node's memory has stayed at this share or more for ten minutes", 50, 99],
  ["container_mem_gb", "Container memory (GB, 0 for none)", "the memory a container started here gets when its compose file sets none", 0, 1024]];
const nodeRoomHas = (n, k) => n.config?.[k] == null ? "" : String(n.config[k]);
function nodeRoomGroup(n){
  const c = nodeDraft(n).draft;
  const inst = k => state?.settings?.settings?.[k]?.value ?? {room_floor_gb: 10, room_mem_pct: 92, container_mem_gb: 0}[k];
  return {head: "Room", says: "Blank is this install's, set in Controller settings.", fields: ND_ROOM.map(([k, label, help, lo, hi]) => {
    const id = `ndRoom-${n.id}-${k}`, v = c[`room.${k}`] ?? nodeRoomHas(n, k);
    return formField(id, `${label}: blank for ${inst(k)}`, `<input id="${esc(id)}" data-room="${esc(k)}" type="number" min="${lo}" max="${hi}" step="1" inputmode="numeric" placeholder="${esc(String(inst(k)))}" value="${esc(v)}">`, {help});
  })};
}

// How this node's agent takes a controller's update: the install's way
// (Controller settings, Node agents) unless this node says its own, so one
// machine can wait for a press while the rest update themselves, or the
// other way about. Saved with the section.
const ND_AGENT_WAYS = [["auto", "By itself when idle"], ["press", "When I press Update agent"]];
const nodeAgentWayHas = n => ND_AGENT_WAYS.some(([k]) => k === n.config?.agent_updates) ? n.config.agent_updates : "";
function nodeAgentGroup(n){
  const c = nodeDraft(n).draft;
  const inst = state?.settings?.settings?.agent_updates?.value === "press" ? "press" : "auto";
  const id = `ndAgentWay-${n.id}`, v = c.agentWay ?? nodeAgentWayHas(n);
  // (the install's way in the middle of a sentence: its first letter alone is lowered, I and Update agent keep theirs)
  const says = ND_AGENT_WAYS.find(([k]) => k === inst)[1];
  const opts = [["", `As this install says: ${says[0].toLowerCase()}${says.slice(1)}`], ...ND_AGENT_WAYS];
  return {head: "Agent updates", fields: [formField(id, "After a controller update", `<select id="${esc(id)}" data-k="agentway">${
    opts.map(([k, label]) => `<option value="${esc(k)}"${k === v ? " selected" : ""}>${esc(label)}</option>`).join("")}</select>`,
    {help: "a node takes no work until its agent matches the controller; by itself, it is sent the update once nothing runs here, and at a press it waits for Update agent on its row"})]};
}

// Its system's own packages, as its agent counts them once an
// hour where it can (a Debian-family system, the agent as root): what waits,
// the security updates among them, and a restart the last update asked for.
// Updated by the machine's own package manager; said on every node's page,
// where it was the controller's own machine's alone, on the bell.
function nodeHostUpdates(n){
  const hu = n.reported?.host_updates || {};
  if (!hu.checked) return "";
  const p = hu.pending || 0, s = hu.security || 0;
  const said = p ? `${p} update${p === 1 ? "" : "s"} to its system's packages wait${p === 1 ? "s" : ""}${s ? `, ${s} for security` : ""}` : "its system's packages are up to date";
  return `<div class="sub ndhost${s || hu.reboot ? " warn" : ""}">${esc(said)}${hu.reboot ? "; a restart runs the new kernel or libraries" : ""} <span class="dim">(checked ${esc(ago(hu.checked))})</span></div>`;
}

// The coding agents installed on this node, each with the version its
// store holds, in the agents' own order: every agent is a pack, and the
// node says what its store holds of each with its toolchains.
function nodeAgentsHere(n){
  const held = n.reported?.toolchain_versions || {};
  return AGENTS.filter(a => !!held[a.id])
    .map(a => {
      // The number alone, where what it reports carries more.
      const raw = String(held[a.id] || "");
      return {...a, version: raw.match(/\d+(?:\.\d+)+/)?.[0] || raw};
    });
}

// Whether each session here reaches only its own project's containers, the
// controller and the internet: the node's setting, and what its agent
// says about it underneath, a reason in red when it is on and not in force.
// Root asks on a hosting-only node: no session runs
// here, but a session of a project that hosts its containers here may ask
// for a root command by name (aerie root run --node NAME), and this switch
// decides, as the Sessions section's does on a node that runs them. A
// draft until its Save, like that one.
// What a machine's own console said of root commands: off
// there, every one is refused whatever this row's box says, so the row says
// so under the box, in the color of a thing switched off, with where it is
// switched back on and what the switch does not reach.
function nodeRootOffLine(n){
  if (!n.reported?.root_off) return "";
  // Docker here: the version the census reports, or the capability it was
  // enrolled with; a hosting-only node runs containers by what it is.
  const docker = n.config?.host_only || !!n.reported?.docker || (n.capabilities || []).includes("docker-host");
  return `<div class="sub warn" data-rootoff>Switched off at this machine's own console, which alone switches it back on: it refuses every root command sent to it${docker ? ", and Docker there is still root's" : ""}.</div>`;
}
function nodeHostRootRow(n){
  const c = nodeDraft(n);
  const rootOn = !n.config?.no_root;
  if (c.draft.rootAsks === undefined || c.draft.rootFrom !== rootOn){
    c.draft.rootAsks = rootOn; c.draft.rootFrom = rootOn;
  }
  return `<div class="fcell fwide">
    <label class="ndcap"><input type="checkbox" data-k="rootasks" ${c.draft.rootAsks ? "checked" : ""}>
      let a session of a space that hosts containers here ask for a root command (aerie root run --node ${esc(n.name)}), which a person then allows or denies</label>
    ${rootOn ? "" : `<div class="sub dim">A session that asks is refused and told this is off.</div>`}
    ${nodeRootOffLine(n)}
  </div>`;
}


// Published ports bound to 127.0.0.1 by default: on for a hosting-only
// node unless switched off, since there a port on every address is open to
// the world and not only to its nginx. The census says what docker binds to.
function nodePortsLocalRow(n){
  const c = nodeDraft(n);
  const on = "ports_local" in (n.config || {}) ? !!n.config.ports_local : !!n.config?.host_only;
  if (c.draft.portsLocal === undefined || c.draft.portsFrom !== on){
    c.draft.portsLocal = on; c.draft.portsFrom = on;
  }
  const ip = n.reported?.docker_ip;
  const line = ip === undefined ? `<div class="sub dim">The node has not reported what docker binds published ports to yet.</div>`
    : on && ip === "127.0.0.1" ? `<div class="sub">In force: a published port binds to 127.0.0.1 unless its compose names an address, so only this node's nginx and its tunnel reach it.</div>`
    : on ? `<div class="sub dim">Setting it up: the agent writes docker's daemon.json and restarts docker once.</div>`
    : ip === "127.0.0.1" ? `<div class="sub dim">Off, and Docker's own settings on this node bind a published port to 127.0.0.1 all the same.</div>`
    : `<div class="sub">Off: a published port binds to every address of this node, the internet's included where the node is on it.</div>`;
  return `<div class="fcell fwide">
    <label class="ndcap"><input type="checkbox" data-k="portslocal" ${c.draft.portsLocal ? "checked" : ""}>
      published ports stay on this node (bound to 127.0.0.1; a compose naming 0.0.0.0:PORT publishes it anyway)</label>
    ${line}
  </div>`;
}

// What keeps sessions here apart, in force or not: a fact a line, its state
// as a pill, its numbers on its line and its reason only where it is not in
// force; what each one means is behind its help mark. The settings are
// their own group under it (nodeSessSettings).
function nodeSessFacts(n){
  const pill = (tone, words) => `<span class="pill ${tone}">${esc(words)}</span>`;
  const help = text => ` <span class="help" data-help="${esc(text)}" tabindex="0">?</span>`;
  const why = text => ` <span class="dim">${esc(text)}</span>`;
  const sn = n.reported?.session_net || {};
  const own = !!n.config?.own;
  const net = !Object.keys(sn).length ? ""
    : !sn.can ? pill("bad", "not in force") + why(sn.why || "this node cannot do it")
    : sn.error ? pill("bad", "not in force") + why(`${sn.error}; no session starts here until it is`)
    : sn.active ? pill("ok", "in force")
    : pill("warn", "setting up");
  const ac = n.reported?.session?.accounts || {};
  const acct = ac.error ? pill("bad", "not in force") + why(ac.error)
    : ac.users === undefined ? ""
    : ac.waiting ? pill("warn", "waiting") + why(`${ac.moved} of ${ac.users} homes moved; ${ac.waiting} wait${ac.waiting === 1 ? "s" : ""} for sessions started before to end`)
    : pill("ok", "in force");
  const sealed = Object.values(n.reported?.tokseal?.sealed || {}).reduce((t, a) => t + Object.keys(a).length, 0);
  const seal = !n.reported?.tokseal ? ""
    : n.reported.tokseal.nolib ? pill("bad", "not in force") + why("this node has no Python cryptography library to seal with")
    : !sealed ? pill("note", "nothing signed in yet")
    : pill("ok", "in force") + why(`${sealed} sealed${n.tokseal_stale ? `, ${n.tokseal_stale} under an older key until its person opens a terminal here` : ""}`);
  const rl = n.reported?.relay;
  const relay = !rl ? ""
    : rl.tls ? pill("ok", "in force")
    : pill("bad", "not in force") + why("its terminals, files and screens stay shut until it has Python's cryptography library or openssl");
  return `<div class="field">${factGrid([
    ["Its own network", net && net + help(`Each session here reaches the internet, the controller and its own space's containers, and nothing else${own ? "; it is also what keeps a session off the controller's own ports" : ""}.`), {html: true}],
    ["Its own user", acct && acct + help("Each account here is a Unix user of its own: its home, its sign-ins and its terminals are its alone, and only root reaches them."), {html: true}],
    ["Sign-ins sealed", seal && seal + help("The coding agents' sign-ins are kept sealed here, opened only while their person has a terminal open, so a copy of the disk signs in to nothing."), {html: true}],
    ["Encrypted", relay && relay + help("Terminals, files and VMs' screens reach this node from the controller alone, over TLS to the certificate the node made for itself; a request to it is good once."), {html: true}],
  ], "ndprot")}</div>`;
}
// Whether a session here may ask for a root command at all: a draft, saved
// with the section's one Save.
function nodeRootAsksRow(n){
  const c = nodeDraft(n);
  const rootOn = !n.config?.no_root;
  if (c.draft.rootAsks === undefined || c.draft.rootFrom !== rootOn){
    c.draft.rootAsks = rootOn; c.draft.rootFrom = rootOn;
  }
  return `<div class="fcell fwide"><label class="ndcap"><input type="checkbox" data-k="rootasks" ${c.draft.rootAsks ? "checked" : ""}>
      let a session ask for a root command (aerie root run), which a person then allows or denies</label>
    ${rootOn ? "" : `<div class="sub dim">A session that asks is refused and told this is off.</div>`}
    ${nodeRootOffLine(n)}</div>`;
}

// How many Claude sessions here may work on a prompt at once (turns.py on
// the controller). What is working and waiting now is on the status line,
// so the number is set against what the machine is actually doing. The
// typed value is a draft, kept across the repaints a poll brings. Its Save
// is the Sessions section's one, and saves the switch above it too.
function nodeTurnsRow(n){
  const t = n.turns || {};
  const have = String(t.limit || 0);
  const c = nodeDraft(n);
  if (c.draft.turnsText === undefined || c.draft.turnsFrom !== have){
    c.draft.turnsText = have; c.draft.turnsFrom = have;
  }
  const inp = `ndTurns-${n.id}`;
  // ...and how many workers a test run here may use: the node's
  // cores when 0, handed to every test job as AERIE_TEST_WORKERS.
  const tw = String(n.config?.test_workers || 0);
  if (c.draft.workersText === undefined || c.draft.workersFrom !== tw){
    c.draft.workersText = tw; c.draft.workersFrom = tw;
  }
  const winp = `ndWorkers-${n.id}`;
  // What 0 means is in each label, where a phone reads it.
  return formField(inp, "Sessions working at once (0: no limit)", `<input id="${esc(inp)}" data-k="turns" type="number" min="0" max="64" step="1" inputmode="numeric" value="${esc(c.draft.turnsText)}">`,
      {help: "a prompt past it waits for a turn instead of starting"})
    + formField(winp, `Test workers at most (0: every core${n.reported?.cpu ? `, ${n.reported.cpu} here` : ""})`, `<input id="${esc(winp)}" data-k="workers" type="number" min="0" max="256" step="1" inputmode="numeric" value="${esc(c.draft.workersText)}">`,
      {help: "the most suites a test run here runs at once; each takes its next suite only while the machine has room, so a busy node runs fewer"});
}

// The node's path mapping (docs/nodes.md §11): what this container's paths
// are called on that machine, because its daemon resolves a compose file's
// bind sources over there. Nearly always the identity, since a node holds
// its projects at /workspace as the controller does: path parity is a rule,
// not a setting, so it lives under Advanced with the actions that are rarely
// pressed, and says why it is there. Still read by devapp.host_map for
// every node addressed, so it is not gone.
// ---- restart and shut down ------------------------------------------
// A machine's restart and its shut down are a section of their own, not
// among Advanced's rarely pressed actions: an orderly stop each (no new
// work from the press, what runs waited for with Go now beside the wait,
// the sessions ended, the VMs shut down, then the machine), and Force shut
// down, the one press here in the danger color, for a machine that is
// stuck. The page's own Power section is the UPS's.
function nodeOnOffSection(n, inflight){
  // Its power job, or what that job left: done a few seconds before the
  // machine goes, and the machine is on its way until it is down or back
  // (n.going, nodes.power_gone).
  const power = (n.jobs || []).find(j => j.type === "system" && ["reboot", "poweroff"].includes(j.apply))
    || (n.going ? {apply: n.going.what, state: "gone"} : null);
  const others = (n.jobs || []).filter(j => j !== power);
  const running = others.filter(j => j.state !== "queued").length;
  const verb = power?.apply === "reboot" ? "restart" : "shut down";
  const act = (title, say, btn) => `<div class="ndact"><div class="grow"><div class="name">${esc(title)}</div>
      <div class="sub">${say}</div></div><div class="acts actbar">${btn}</div></div>`;
  const dead = !n.live ? " disabled" : "";
  // An install or a change being applied on the machine holds both: a
  // restart in the middle of apt, or of a storage or network apply, leaves
  // it half done, so one pressed now waits for it, and says so.
  const applying = (n.jobs || []).find(j => j.type === "system" && !["reboot", "poweroff"].includes(j.apply) && j.apply);
  const installing = inflight("toolchain") ? "a toolchain install or removal"
    : inflight("image") ? "a system image install"
    : applying ? `a change to this node (${applying.apply})` : "";
  const held = installing && !power ? `<span class="warn">${esc(installing[0].toUpperCase() + installing.slice(1))} is running here: one pressed now waits for it to end.</span> ` : "";
  // On its way: what it waits for, and the press that stops waiting.
  const going = !power ? "" : power.state === "queued"
    ? `<div class="field"><div class="notice ndgoing"><span class="grow">${esc(n.name)} takes no new work and will ${verb} once what it is running has ended${
        running ? `: ${running} job${running === 1 ? "" : "s"}` : ""}.</span>
        <span class="actbar"><button type="button" data-nd="power-now">Go now</button></span></div></div>`
    : power.state === "gone"
    ? `<div class="field"><div class="notice">${esc(n.name)} is ${power.apply === "reboot" ? "restarting: it takes work again when it is back" : "shutting down"}.</div></div>`
    : `<div class="field"><div class="notice">${esc(n.name)} is ending its sessions and shutting its VMs down, then it will ${verb}.</div></div>`;
  const body = `${going}<div class="ndacts">
    ${!n.live ? `<div class="field"><div class="notice bad">These need the machine answering, and it is not: power it from its console or its hypervisor.</div></div>` : ""}
    ${act("Reboot", held + "Takes no new work, waits for the jobs running here, ends every session, shuts its VMs down, then restarts. Its containers stop with the machine, and the ones set to restart come back with it. It takes work again by itself.",
        `<button type="button" class="caution" data-nd="reboot"${dead || power ? " disabled" : ""}${runAttr(inflight("reboot"), "Rebooting")}>Reboot</button>`)}
    ${act("Shut down", "The same orderly stop, and the machine stays off until somebody switches it on.",
        `<button type="button" class="caution" data-nd="poweroff"${dead || power ? " disabled" : ""}${runAttr(inflight("poweroff"), "Shutting down")}>Shut down</button>`)}
    ${act("Force shut down", "For a machine that is stuck: powers it off at once. Running jobs are cut, sessions are not ended, and VMs and containers are not shut down cleanly.",
        `<button type="button" class="danger" data-nd="poweroff-force"${dead}>Force shut down</button>`)}
    </div>`;
  return docSection("nodes", "onoff", ndTitle("onoff"), power ? (power.apply === "reboot" ? "restarting" : "shutting down") : "", body, {cls: power ? "warn" : ""});
}

function nodeAdvancedSection(n, stale, inflight){
  // An install or a change being applied on the machine holds Reboot and
  // Shut down: a restart in the middle of apt, or of a storage or network
  // apply, leaves it half done. A reboot or shut
  // down of its own is the one system job that does not.
  const applying = (n.jobs || []).find(j => j.type === "system" && !["reboot", "poweroff"].includes(j.apply));
  const installing = inflight("toolchain") ? "a toolchain install or removal"
    : inflight("image") ? "a system image install"
    : applying ? `a change to this node (${applying.apply || "a system job"})` : "";
  // What keeps it from being disabled or un-enrolled (nodes.node_in_use):
  // the sessions and the containers running there, ended first.
  const inUse = ndInUse(n);
  const c = nodeDraft(n);
  if (c.draft.nameText === undefined || c.draft.nameFrom !== n.name){
    c.draft.nameText = n.name; c.draft.nameFrom = n.name;
  }
  // Each action a row of its own (the section was big
  // gaps, a sentence across the width and its buttons on the next line): its
  // name and what it does at the left, its button at the right.
  const act = (title, say, btn, cls = "") => `<div class="ndact${cls ? " " + cls : ""}"><div class="grow"><div class="name">${esc(title)}</div>
      <div class="sub">${say}</div></div><div class="acts actbar">${btn}</div></div>`;
  // The actions stand in the design's order (node-actions): availability,
  // then protection (the lock that is undone beside itself before the one
  // that is not), then upkeep, and removal last.
  const body = `
    ${formBox({cls: "ndnameform", fields: [formField(`ndName-${esc(n.id)}`, "Name in AerieOS", `<input id="ndName-${esc(n.id)}" data-k="name" value="${esc(c.draft.nameText)}" spellcheck="false" autocomplete="off"
        maxlength="60">`, {help: "its name in the pickers, on the space cards and as a runner label; its name on the network is under Name and time"})],
      foot: [`<button type="button" data-nd="rename"${!String(c.draft.nameText || "").trim() || String(c.draft.nameText).trim() === n.name ? " disabled" : ""}
        title="a runner already installed keeps its old label until reinstalled">Rename</button>`]})}
    ${nodePathsTable(n, c)}
    <div class="ndacts">
    ${act(n.state === "draining" ? "Take work again" : "Pause new work",
        n.state === "draining" ? "Paused: no new job and no new session starts here. What is running goes on: its jobs, its sessions, its containers and its VMs."
        : "No new job and no new session starts here until it takes work again. What is running goes on: its jobs, its sessions, its containers and its VMs.",
        `<button type="button" data-nd="${n.state === "draining" ? "online" : "drain"}">${n.state === "draining" ? "Take work again" : "Pause new work"}</button>`)}
    ${!n.reported?.sandbox ? "" : act(n.config?.lock ? "Unlock system changes" : "Lock system changes",
        n.config?.lock ? "Locked: storage, network and root changes are refused from here." : "Refuses storage, network and root changes from here, keeping them to the machine's own console.",
        `<button type="button" data-nd="${n.config?.lock ? "unlock" : "lock"}">${n.config?.lock ? "Unlock" : "Lock"}</button>`)}
    ${n.kind !== "agent" || !n.config?.host_only ? "" : act("Lock down",
        n.config?.lockdown ? "Locking down: it may take nothing but the job that stops its containers and shuts its door, and its credential is revoked when that ends, or within five minutes if it never answers."
        : "For a box that may have been taken over: stops every container here and its nginx, keeps them from starting at a boot, shuts its SSH door, and revokes its credential. The box's own console stops it without the agent.",
        `<button type="button" class="danger" data-nd="lockdown" ${n.config?.lockdown ? "disabled" : ""}>${n.config?.lockdown ? "Locking down…" : "Lock down"}</button>`)}
    ${act("Clear cache", stale ? esc(staleWhy(n)) : "Drops every space's build cache here; the next build fetches again.",
        `<button type="button" data-nd="cache-clear"${stale && !inflight("cache-clear") ? " disabled" : ""}${runAttr(inflight("cache-clear"), "Clearing")}>Clear cache</button>`)}
    ${n.id === state?.own_node && state?.bare_metal ? act("Hold the next start", holdNextSaid(), holdNextButton()) : ""}
    ${act("Un-enroll", n.live && n.reported?.sandbox && inUse
        ? `<span class="warn">It is in use: ${esc(inUse)} first.</span>`
        : n.live && n.reported?.sandbox
        ? "Takes AerieOS off the machine (its agent, accounts, mounts, runners and files; Docker and the shares stay) and removes the node here."
        : `Removes the node here; AerieOS's pieces stay on the machine, since ${n.live ? "AerieOS did not provision it" : "it is not answering"}.`,
        `<button type="button" class="danger" data-nd="unenroll"${!inflight("uninstall") && n.live && n.reported?.sandbox && inUse ? " disabled" : ""}${runAttr(inflight("uninstall"), "Un-enrolling")}>Un-enroll</button>`)}
    </div>`;
  return docSection("nodes", "advanced", ndTitle("advanced"),
                    n.state === "draining" ? "paused" : n.config?.lock ? "locked" : "",
                    body, {cls: n.state === "draining" ? "warn" : ""});
}
// A node whose agent is not the one this controller ships, and not a newer
// build of the same window: a controller gone back to an older image has
// its nodes on the agents the newer one sent, and inside a window nothing is
// removed, so those work with it as current ones do (nodes.agent_stale).
function nodeStale(n){
  if (!(n?.kind === "agent" && n.agent?.digest && nodesAgent?.digest && n.agent.digest !== nodesAgent.digest)) return false;
  const order = v => (/^(\d+)\.(\d+)\.(\d+)$/.exec(String(v || "")) || []).slice(1).map(Number);
  const a = order(n.agent.version), b = order(nodesAgent.version);
  return !(a.length && b.length && a[0] === b[0] && a[1] === b[1] && a[2] > b[2]);
}

// The window a version promises: "0.4" of "0.4.27", empty for anything that
// is not WINDOW.BUILD (a node that has not said hello yet). Empty means
// "cannot say" and is never read as a mismatch.
const agentWindow = v => (/^(\d+\.\d+)\./.exec(String(v || "")) || [])[1] || "";

// A node whose agent is from ANOTHER window. Inside one, any agent works with
// any controller and being behind is routine; across one, that promise was
// never made, which is the difference this exists to draw.
function windowGap(n){
  const a = agentWindow(n.agent?.version), b = agentWindow(nodesAgent?.version);
  return !!(a && b && a !== b);
}

function staleWhy(n){
  const mine = n.agent?.version || "?", ship = nodesAgent?.version;
  // It took this controller's agent and went back to the one it had:
  // not sent again by itself, so the row says what happened and what asks.
  // One phrase, as every row is: why it went back is the bell's to say.
  const back = n.agent?.back;
  if (back && back.digest === nodesAgent?.digest)
    return `${n.name} took ${mine === ship ? "a newer build of its agent" : `agent ${ship}`} and went back to the one it had`;
  // From a newer window than this controller's (one gone back to an older
  // image): an update would send it back, which a node that pinned a key
  // refuses, so the row says which is newer and no press.
  const win = v => (/^(\d+)\.(\d+)\./.exec(String(v || "")) || []).slice(1).map(Number);
  const [a, b] = [win(mine), win(ship)];
  if (windowGap(n) && a.length && b.length && (a[0] > b[0] || (a[0] === b[0] && a[1] > b[1])))
    return `${n.name} runs agent ${mine}, newer than this controller works with`;
  // It would refuse this build: what keeps it, where Update agent
  // could only fail there, and the way out where the controller knows one
  // (the Enroll script beside the dead button).
  if (n.update_held)
    return `${n.name} runs agent ${mine} and refuses this controller's ${mine === ship ? "build of " : ""}${ship}: ${n.update_held}${
      n.update_way ? `; ${n.update_way}` : ""}`;
  // Draining or disabled, it is handed nothing, its own update included:
  // the row says so where it would have said to press Update agent.
  if (n.state === "draining")
    return `${n.name} runs ${mine === ship ? `an older build of agent ${mine}` : `agent ${mine} and this controller ${windowGap(n) ? "needs" : "ships"} ${ship}`
      }: no update is sent while it is paused`;
  // Sent by the controller itself once nothing runs here, or kept for a
  // press (Controller settings, Node agents, or this node's own choice):
  // the line says which, so nobody presses what is on its way or waits for
  // what only a press sends.
  // One node first: what it waits for, in the controller's own words.
  const todo = n.update_auto ? "it updates itself once nothing runs here, or press Update agent now"
    : n.update_waits ? n.update_waits : "press Update agent first";
  return windowGap(n)
    ? `${n.name} runs agent ${mine} and this controller needs ${ship}: press Update agent before using this node`
    : mine === ship
    // The same number and a different file: the agent moved without its
    // version constant, and "runs 0.6.92 and ships 0.6.92" read as nonsense.
    ? `${n.name} has an older build of agent ${mine}: ${todo}`
    : `${n.name} runs agent ${mine} and this controller ships ${ship}: ${todo}`;
}

// Which stores a storage apply would move: saved somewhere other than where
// the node reports them. `cache` is left out: the agent does not copy it
// (rebuildable, and a cold cache costs time and never correctness), so
// promising a move here would be a lie.
function storeMoves(n){
  const want = n?.config?.desired?.stores || {}, rep = n?.reported?.stores || {};
  const keep = new Set(n?.config?.desired?.keep || []);
  return Object.entries(want).filter(([role, p]) => role !== "cache" && p
      && rep[role]?.path && rep[role].path.replace(/\/+$/, "") !== String(p).replace(/\/+$/, ""))
    .map(([role, p]) => ({role, from: rep[role].path, to: p, empty: keep.has(role)}));
}

// The questions a changed data location asks before it is saved,
// asked of what is really at each path on the node: Are
// you sure; a folder that already holds files gets one named for the node
// inside it, and the setting changes to that; and whether the data in the
// old place comes along. False when a question was answered no, or the
// node could not say, and nothing is saved.
async function ndStoreAsk(n, c){
  const d = c.draft, desired = n?.config?.desired || {}, rep = n?.reported?.stores || {};
  const norm = p => String(p || "").trim().replace(/\/+$/, "");
  const now = role => norm(desired.stores?.[role] || rep[role]?.path);
  const roles = Object.keys(d.stores || {}).filter(r => norm(d.stores[r]) && norm(d.stores[r]) !== now(r));
  const was = new Set((desired.mounts || []).map(m => norm(m.path)));
  const mounts = (d.mounts || []).map(m => norm(m.path)).filter(p => p && !was.has(p));
  // Mounts saved here that the node does not have as they are written: new,
  // or pointed at another export. A store inside one
  // is placed only once Apply has mounted it, and what is on the share
  // cannot be seen from here before then.
  const repM = n?.reported?.mounts || [];
  const pending = (d.mounts || []).filter(m => norm(m.path) && !repM.some(r => norm(r.path) === norm(m.path)
    && String(r.source || "") === String(m.source || "") && r.mounted && !r.stale));
  const coverOf = p => pending.filter(m => p === norm(m.path) || p.startsWith(norm(m.path) + "/"))
    .sort((a, b) => norm(b.path).length - norm(a.path).length)[0];
  // ...and a store that stays where it is but would sit under one of them,
  // whose data on the node's own disk the share then covers.
  const covered = Object.entries(d.stores || {}).filter(([r, p]) => norm(p) && norm(p) === now(r) && coverOf(norm(p)))
    .map(([r, p]) => ({role: r, path: norm(p), mount: norm(coverOf(norm(p)).path)}));
  // What the save found is asked once (each of
  // these was a question of its own, one after another): alone, as its own
  // question; several, as one with each under its heading. What a yes
  // changes in the draft is set only after it.
  const asks = [], moved = {}, keep = [], bring = [];
  const note = (q, body) => asks.push({head: q, lines: [body]});
  for (const c of covered)
    note(`Mount a share at ${c.mount}`, `The ${c.role} store is in ${c.path}, inside it. `
        + `Once the share is mounted the store reads what is on the share, and what is in ${c.path} on the `
        + `node's own disk is covered until it is unmounted; it is not deleted.`);
  if (roles.length || mounts.length){
    const probe = [...new Set([...roles.map(r => norm(d.stores[r])), ...roles.map(now).filter(Boolean), ...mounts])];
    const j = await postJSON("/api/v1/nodes", {action: "path-state", id: n.id, paths: probe});
    if (j.error){ notify(`could not see what is at those paths on ${n.name}: ${j.error}`, true); return false; }
    const at = p => j.paths?.[p] || {};
    for (const p of mounts){
      if (at(p).why){ notify(`the mount at ${p}: ${at(p).why}`, true); return false; }
      if (at(p).files) note(`Mount the share at ${p}`, `${p} already has files in it. `
          + `The share covers them until it is unmounted; they are not deleted.`);
    }
    for (const role of roles){
      const want = norm(d.stores[role]), st = at(want), old = now(role);
      if (st.why){ notify(`the ${role} store: ${st.why}`, true); return false; }
      let to = want, already = false;
      const cv = coverOf(want);
      if (cv){
        note(`Put the ${role} store in ${want}`, `${want} is inside ${norm(cv.path)}, a mount `
            + `saved here that the node does not have yet${(repM.find(r => norm(r.path) === norm(cv.path)) || {}).source
              ? ` (it mounts another export there now)` : ""}, so what is on the share cannot be seen until it is `
            + `mounted. Apply mounts it first and only then puts the store there; if the mount does not come up, `
            + `the apply fails and ${role} stays in ${old || "its place"}.`);
      } else if (role === "toolchains" && st.store && want.endsWith(`/${n.id}`)){
        // This node's own folder inside a toolchain store, typed itself:
        // the setting is the store around it, since the agent keeps
        // each node's toolchains in a folder named for it inside the store.
        already = true;
        to = want.slice(0, -(n.id.length + 1));
        note(`Use ${to} as the toolchains store`, `${want} is this node's own folder inside `
            + `the toolchain store ${to}, so the setting is ${to}: the store uses what is there, and nothing is brought `
            + `across from ${old || "the old place"}.`);
        moved[role] = to;
      } else if (st.store || st.mine || st.own){
        // Already a store: AerieOS's marker in it, this node's own
        // toolchain folder inside it, or the folder nested for this node
        // before. Used as it is, nothing nested, nothing brought across.
        already = true;
        note(`Use ${want} as the ${role} store`, `${
            st.mine ? `${want} holds this node's own ${role} folder, ${want}/${n.id}, made by AerieOS`
            : st.store ? `${want} is a store AerieOS made`
            : `${want} is the folder AerieOS put this node's ${role} store in before`
            }: the store uses what is there, and nothing is brought across from ${old || "the old place"}.`);
      } else if (st.files){
        to = st.sub; already = !!st.sub_state?.files;
        note(`Put the ${role} store in ${want}`, `${want} already has files in it, so the `
            + `store goes in a folder for this node inside it, ${to}, and the setting changes to that.`
            + (already ? ` ${to} already holds files of its own: the store uses what is there, and `
                         + `nothing is brought across from ${old || "the old place"}.` : ""));
        moved[role] = to;
      } else note(`Put the ${role} store in ${want}`, st.exists ? `${want} is empty.` : `${want} does not exist yet, and is made.`);
      // A cache is never brought across (it is rebuilt); nor is an old place
      // with nothing in it, or a store going where files already are.
      if (already) keep.push(role);
      else if (role !== "cache" && old && at(old).files) bring.push({role, old, to});
    }
  }
  if (asks.length === 1 && !await askYes(`${asks[0].head} on ${n.name}?\n\n${asks[0].lines[0]}`)) return false;
  if (asks.length > 1 && !await askYes("", {title: `Save this storage on ${n.name}?`, verb: "Save", parts: asks})) return false;
  Object.assign(d.stores, moved);
  // Whether its data comes along is its own question with its own answers
  // (OK for yes and Cancel for no was messy): Yes,
  // No, and Cancel to stop.
  for (const {role, old, to} of bring){
    const said = await ask({text: `Bring the ${role} data across from ${old} to ${to}?\n\n`
        + `Yes copies it there, and the copy in ${old} stays for you to remove. No leaves it where it `
        + `is, and ${to} starts empty.`,
      choices: [{label: "Yes", value: "yes"}, {label: "No", value: "no"}]});
    if (said === null) return false;
    if (said === "no") keep.push(role);
  }
  d.keep = keep;
  return true;
}

// Saved is not applied: the record says what the node SHOULD be, the census
// says what it is, and the gap between them is the only thing Apply is for.
// Without this the buttons were live whenever anything had been saved, so
// there was no way to tell a node that matches its record from one that has
// never been applied. Returns null when nothing is saved at all.
//
// dhcp is the one case that cannot be answered: the census reports addresses,
// not how they were obtained, so a dhcp lease and a static address of the
// same value look identical. That returns "unknown" rather than a guess.
function nodeDrift(n){
  const d = n.config?.desired;
  if (!d) return null;
  const rep = n.reported || {};
  const storage = [];
  for (const m of d.mounts || []){
    const [st, cls] = mountState(m, rep.mounts);
    if (cls) storage.push(`${m.path || m.source || "a mount"}: ${mountHead(st, cls)}`);
  }
  // A stale mount is drift whether or not the desired list names it: it
  // reads as mounted to every list and fails every read.
  for (const r of rep.mounts || []){
    if (r.stale && !(d.mounts || []).some(m => m.path === r.path))
      storage.push(`${r.path}: ${r.error || "mounted, but the handle is stale: re-export it on the host"}`);
  }
  for (const [role, path] of Object.entries(d.stores || {})){
    if (!path) continue;
    const r = rep.stores?.[role];
    if (!r) storage.push(`${role} store not reported yet`);
    else if (r.path !== path)
      storage.push(`${role} store ${role === "cache" ? "→" : "moves to"} ${path}`);
    else if (r.free_mb === null) storage.push(`${role} store is missing on the node`);
  }
  const net = d.network || {}, rn = rep.network || {};
  let network = [];
  if (net.mode === "static"){
    const addr = (net.address || "").trim();
    if (addr && !(rn.addresses || []).includes(addr)) network.push(`address → ${addr}`);
    if (net.gateway && rn.gateway !== net.gateway) network.push(`gateway → ${net.gateway}`);
    const dns = (net.dns || []).filter(Boolean);
    if (dns.length && dns.join(",") !== (rn.dns || []).join(",")) network.push(`dns → ${dns.join(", ")}`);
    if (net.interface && rn.interface && net.interface !== rn.interface)
      network.push(`interface → ${net.interface}`);
  }else if (rn.addresses?.length){
    network = "unknown";      // dhcp: the census cannot say how it was addressed
  }
  // Static routes, in either mode, against the ones the node reports.
  const have = new Set((rn.routes || []).map(r => `${r.to} ${r.via}`));
  const routes = (net.routes || []).filter(r => !have.has(`${r.to} ${r.via}`)).map(r => `route → ${r.to} via ${r.via}`);
  if (routes.length) network = [...(Array.isArray(network) ? network : []), ...routes];
  return {storage, network};
}


// A node's path mapping as records (the record-lists rule; the operator, 17
// Nov: a record's Save writes it at once): a pair a row, what a path a
// compose file names is called here and on the node, Edit opening that row
// in place, Add a mapping over the table. Only needed where a path is
// somewhere else on the node.
const PATH_COLS = [{label: "Here"}, {label: "On the node"}, {act: true, w: "5rem"}];
function nodePathsTable(n, c){
  const pairs = Object.entries(n.config?.paths || {}), ed = c.pathEdit;
  const pid = `ndP-${n.id}`;
  const form = (f, i) => formBox({cls: "recform", attrs: `data-i="${i}"`, fields: [
    formField(`${pid}-here`, "Here", `<input id="${esc(pid)}-here" data-pf="here" value="${esc(f.here || "")}" spellcheck="false" autocomplete="off"
      placeholder="/devdata" aria-label="the path as a compose file names it">`),
    formField(`${pid}-there`, "On the node", `<input id="${esc(pid)}-there" data-pf="there" value="${esc(f.there || "")}" spellcheck="false" autocomplete="off"
      placeholder="/mnt/user/appdata/bb-dev" data-ph-short="folder" aria-label="where it is on the node">`)],
    foot: [i >= 0 ? `<button type="button" class="danger lead" data-pdel>Delete</button>` : "",
      `<button type="button" data-pcancel>Cancel</button>`, `<button type="button" class="primary" data-psave>Save</button>`]});
  const rows = pairs.map(([here, there], i) => `<div class="row ndpath${ed?.i === i ? " open" : ""}" data-i="${i}">${tblLine(PATH_COLS, [
      `<code>${esc(here)}</code>`, `<code>${esc(there)}</code>`,
      ed?.i === i ? "" : `<button type="button" data-pedit="${i}">Edit</button>`])}${ed?.i === i ? form(ed.form, i) : ""}</div>`).join("");
  const fresh = ed?.i === -1 ? `<div class="row ndpath open" data-i="-1">${form(ed.form, -1)}</div>` : "";
  return `<div class="ndpathmap"><div class="addline"><div class="fsub">Path mapping${helpIcon("What a path a compose file names is called on this node, where it is somewhere else there. Nothing is needed where a path is the same on both.")}</div>
    <div class="addbar ctlrow"><button type="button" data-padd${ed?.i === -1 ? " disabled" : ""}>Add a mapping</button></div></div>
    ${rows || fresh ? tblWrap(PATH_COLS, fresh + rows, "ndpaths") : `<div class="hint">none: every path a compose file names is the same on this node</div>`}</div>`;
}

// A node's mounts as records (the record-lists rule: a
// record's Save writes it at once): a table of what is saved, each row
// read-only with Edit at its right, Edit opening that row in place into its
// form (Delete, Cancel, Save), Add a mount over the table opening the form
// at its top. Apply still puts what is saved on the node. A node set up at
// its own console lists what it reports until one is saved here.
// A mount's state as its cell and the state line say it: a reason with a
// fix in it is cut to its first words, the whole of it under the mount's row.
function mountHead(st, cls){
  const cut = cls && st.length > 40 ? st.indexOf(": ") : -1;
  return cut > 0 ? st.slice(0, cut) : st;
}
const MOUNT_COLS = [{label: "Source"}, {label: "Mountpoint"}, {label: "Kind", w: "minmax(0,.6fr)"},
  {label: "State", w: "minmax(0,1fr)"}, {act: true, w: "5rem"}];
function nodeMountsTable(n, c){
  const d = c.draft, ed = c.mountEdit, rep = n.reported || {};
  const locked = !!n.config?.lock;
  const rec = (m, i) => {
    // The state as a pill, the sentence that says more under the row where
    // it can wrap (the tables rule). The cell once wore the notice's class,
    // so a red bar stood jammed against the column's name on a phone, and
    // the line under it said the path and the state again.
    const [word, tone, why] = mountPill(m, rep.mounts);
    const open = ed?.i === i;
    return `<div class="row ndmount${open ? " open" : ""}" data-i="${i}">${tblLine(MOUNT_COLS, [
      `<code>${esc(m.source || "")}</code>`, `<code>${esc(m.path || "")}</code>`,
      `${esc(m.type || "nfs")}${m.ro ? ", read-only" : ""}`,
      `<span class="pill ${tone} ndmstate">${esc(word)}</span>`,
      open ? "" : `<button type="button" data-medit="${i}"${locked ? ` disabled title="${esc(LOCKED_WHY)}"` : ""}>Edit</button>`])}${
      why ? `<div class="sub ndmwhy ${tone === "ok" ? "note" : tone}">${esc(why)}</div>` : ""}${
      open ? nodeMountForm(ed.form, i, n.id) : ""}</div>`;
  };
  const fresh = ed?.i === -1 ? `<div class="row ndmount open" data-i="-1">${nodeMountForm(ed.form, -1, n.id)}</div>` : "";
  if (!d.mounts.length && !fresh) return `<div class="hint">none yet</div>`;
  return tblWrap(MOUNT_COLS, fresh + d.mounts.map(rec).join(""), "ndmounts");
}
function nodeMountForm(f, i, nid){
  const mid = `ndM-${nid}`, nfs = f.type !== "virtiofs";
  return formBox({cls: "recform", attrs: `data-i="${i}"`, fields: [
    formField(`${mid}-source`, "Source", `<input id="${esc(mid)}-source" data-mf="source" value="${esc(f.source || "")}" spellcheck="false" autocomplete="off"
      placeholder="${nfs ? "nas:/mnt/user/appdata" : "appdata"}" aria-label="${nfs ? "host:/export" : "the share tag"}">`),
    formField(`${mid}-path`, "Mountpoint", `<input id="${esc(mid)}-path" data-mf="path" value="${esc(f.path || "")}" spellcheck="false" autocomplete="off"
      placeholder="/mnt/appdata" aria-label="mountpoint: blank means /mnt/ and the export's name">`),
    formField(`${mid}-type`, "Kind", `<select id="${esc(mid)}-type" data-mf="type" aria-label="kind">
      <option value="nfs"${nfs ? " selected" : ""}>nfs</option>
      <option value="virtiofs"${nfs ? "" : " selected"}>virtiofs</option></select>`, {short: true}),
    `<div class="fcell fwide"><label class="ndcap ndmro"><input type="checkbox" data-mf="ro"${f.ro ? " checked" : ""}> read-only</label></div>`],
    foot: [i >= 0 ? `<button type="button" class="danger lead" data-mdel>Delete</button>` : "",
      `<button type="button" data-mcancel>Cancel</button>`, `<button type="button" class="primary" data-msave>Save</button>`]});
}
// Save the mounts as `mounts`, with the rest of the node's configuration as
// it is saved (a store being typed stays a draft of its own); the draft's
// mounts follow.
// One write of a node's stored config at a time. A mount's Save and the
// stores' Save each send the whole record (mounts, stores, network) as the
// page held it at the press: two on their way at once each carried the
// other's part as it was before, the stores' question did not know of the
// mount, and whichever landed last undid the other (a mount just saved gone
// again, or a store back where it was). The second waits for the first and
// reads the record that one left.
function ndWrite(c, fn){
  const p = (c.writing || Promise.resolve()).then(fn);
  c.writing = p.catch(() => {});
  return p;
}
function nodeMountsSave(id, c, mounts, btn){
  busy(btn, "Saving");
  return ndWrite(c, async () => {
    const n = nodeOf(id);
    const d = n?.config?.desired || {};
    const config = {stores: {...(d.stores || {})}, keep: [...(d.keep || [])],
      network: {mode: "dhcp", address: "", gateway: "", dns: [], interface: "", routes: [], ...(d.network || {})}, mounts};
    const r = await nodeAct({action: "config", id, config});
    if (r.error) return;
    c.mountEdit = null;
    const now = nodeOf(id), dr = c.draft || (now && nodeDraft(now).draft);
    if (dr){ dr.mounts = mounts.map(m => ({...m})); dr.fromNode = false; }
    readMoved("nodes"); drawPanes();
  });
}

// The configuration plane (docs/nodes.md §12) as three sections: the
// runner, storage (mounts and stores), network. One record underneath:
// Save keeps the whole draft, so the status line reads the same in both
// editors: is there anything to press Apply for, and what.
// System changes locked to the node's own console (the Lock under
// Advanced): the sections still show desired beside reported, and Apply
// says why it will not go. The rule is the server's; this is the courtesy.
const LOCKED_WHY = "system changes on this node are locked to its own console: Unlock under Advanced";
function nodeConfSections(n){
  const c = nodeDraft(n);
  const d = c.draft;
  const rep = n.reported || {};
  const busyNow = n.applying;
  const locked = !!n.config?.lock;
  const mounts = nodeMountsTable(n, c);
  const STORE_ABOUT = {
    data: "job workspaces and AVDs", toolchains: "toolchains installed here",
    cache: "build caches, per space", artifacts: "what spaces built, per space",
  };
  const stores = ["data", "toolchains", "cache", "artifacts"].map(role => {
    const r = rep.stores?.[role];
    const now = r ? (r.free_mb === null ? `${r.path}: missing` : `${r.path}, ${
      sgb(r.free_mb)} free`) : "";
    const id = `ndStore-${n.id}-${role}`;
    return formField(id, role, `<input id="${esc(id)}" data-k="store:${esc(role)}" list="ndStorePlaces" value="${esc(d.stores[role] || "")}" spellcheck="false" autocomplete="off" placeholder="${esc(r?.path || "/var/lib/aerieos/" + role)}">`,
      {help: STORE_ABOUT[role] || "", hint: `<span class="data">${now ? "now " + esc(now) : "not reported"}</span>`});
  });
  // What a store may sit on, offered: the mounts this node has (the forms rule).
  const storePlaces = `<datalist id="ndStorePlaces">${[...new Set((rep.mounts || []).map(m => m.path).filter(Boolean))].map(p => `<option value="${esc(p)}">`).join("")}</datalist>`;
  const net = rep.network || {};
  const isStatic = d.network.mode === "static";
  const stale = nodeStale(n);
  const drift = nodeDrift(n);
  const netPend = drift && (drift.network === "unknown" || drift.network.length);
  // An apply that ran and did not work, said where the button is. A failed
  // apply leaves the drift exactly as it was, so the section went back to
  // "4 changes to apply" and mentioned the attempt nowhere, which is
  // indistinguishable from a button that does nothing, and is what the
  // operator saw.
  //
  // ONLY WHILE IT IS STILL THE ANSWER. A failure that has been overtaken:
  // the node matches now, the operator is typing, the agent is behind, one
  // is running: is history, and the current state is the more useful
  // sentence. So it is reported only when this kind still has something to
  // apply and nothing more immediate is true.
  const stillPending = {storage: !!drift?.storage.length,
                        network: !!netPend && drift?.network !== "unknown"};
  // ...and only while it is about the record as it stands. `current` is the
  // server comparing the config the job carried with the one saved now: a
  // failure the operator has since saved past is about a record that no
  // longer exists, and the changes waiting are the thing to say.
  const la = n.last_apply?.current ? n.last_apply : null;
  const failedFor = kind =>
    la && la.state !== "succeeded" && la.what === kind && stillPending[kind]
    && !busyNow && !stale && !c.dirty
      ? [`The last ${kind} apply ${la.state === "canceled" ? "was canceled" : "failed"}${
          la.error ? ": " + la.error : ""}. Its log is on the Jobs page; fix it and Apply again.`, "bad"]
      : null;
  // Each section's state line answers one question: is there anything in
  // it to press its Apply for, and names those changes when there is, so
  // the button is not a leap. Storage's changes are never said under
  // Network, nor Network's under Storage.
  const lineFor = kind => {
    const pending = !drift ? [] : kind === "storage" ? drift.storage
      : drift.network === "unknown" ? [] : drift.network;
    return busyNow?.quiet && busyNow.state === "queued"
      ? ["waiting for the node to go quiet: its jobs to finish and its sessions to end their turns, which then wait on the move", "note"]
      : busyNow?.quiet
      ? ["moving storage: the node's sessions are held, and told how far it has got", "note"]
      : busyNow
      ? [`applying ${busyNow.what}${busyNow.what === "network" ? ": waiting for it to dial back in" : "…"}`, "note"]
      : stale ? [staleWhy(n), windowGap(n) ? "bad" : "warn"]
      : c.dirty ? ["Unsaved: press Save, then Apply.", "warn"]
      : !drift ? ["Nothing saved here yet: it runs as it was set up.", ""]
      : pending.length ? [`${pending.length} change${pending.length === 1 ? "" : "s"} to apply: ${
          pending.slice(0, 3).join("; ")}${pending.length > 3 ? "; …" : ""}`, "warn"]
      // The dhcp caveat is Network's; under Storage it read as a storage fault.
      : kind === "network" && drift.network === "unknown"
        ? ["the node matches what is saved here, except dhcp, which cannot be told from here", ""]
        : ["the node matches what is saved here", "ok"];
  };
  const [storStatus, storStatusCls] = lineFor("storage");
  const [status, statusCls] = lineFor("network");
  // Save and Revert in the save bar's order (saveBar), Revert putting the
  // fields back to what is saved; Apply after them.
  // A Save at work is drawn at work: a redraw while it saves hands a
  // pressed button back as its markup has it, and with something typed
  // meanwhile that was a live Save to press into a second one.
  const saveBtn = [`<button type="button" data-nsave ${c.dirty && !c.saving ? "" : "disabled"}${c.saving ? ' aria-busy="true"' : ""}
      title="save these settings; Apply puts them on the node">Save</button>`,
    `<button type="button" class="caution" data-nrevert ${c.dirty ? "" : "disabled"}
      title="put the fields back to what is saved">Revert</button>`];
  const storage = `
      <div class="addline"><div class="sub">Shares mounted at boot.${
        d.fromNode ? ` <span class="dim">As the node reports them: a Save on one manages them all from here.</span>` : ""}</div>
      <div class="addbar ctlrow"><button type="button" data-madd${c.mountEdit?.i === -1 || locked ? " disabled" : ""}>Add a mount</button></div></div>
      ${mounts}
      ${formBox({groups: [{head: "Stores", says: "Where job data, toolchains, caches and artifacts live.", fields: stores}],
        state: `<span class="state ndconfstate${(failedFor("storage") || [0, storStatusCls])[1] ? " " + (failedFor("storage") || [0, storStatusCls])[1] : ""}">${
          esc((failedFor("storage") || [storStatus])[0])}</span>`,
        foot: [...saveBtn, `<button type="button" data-napply="storage" ${
          busyNow || c.dirty || stale || locked || !drift?.storage.length ? "disabled" : ""}
          title="${locked ? LOCKED_WHY : stale ? esc(staleWhy(n))
            : !drift ? "nothing is saved to apply"
            : !drift.storage.length ? "the node already has the mounts and stores saved here"
            : "apply the mounts and stores to the node"}">Apply storage</button>`]})}${storePlaces}`;
  // The four static fields only when static: five boxes of placeholders
  // under a dhcp node were the wall this section used to be on a phone.
  // Which service on the machine the agent would write this into. The
  // spec it is sent is the same everywhere; the agent detects the backend
  // (netplan, NetworkManager, systemd-networkd, wicked, ifupdown, dhcpcd)
  // and reports it in the census, so the row can say so before the job goes
  //, or say that a change would be refused, on a machine with none.
  const dist = rep.distro;
  const NET_BACKENDS = {netplan: "netplan", networkmanager: "NetworkManager",
    "systemd-networkd": "systemd-networkd", wicked: "wicked", ifupdown: "/etc/network/interfaces",
    dhcpcd: "dhcpcd"};
  const TRIED = "A change is tried for three minutes, and undone unless the machine dials back in.";
  // What the node is on now and how a change reaches it, as facts: its
  // address, gateway and DNS as it reports them, and the service the agent
  // writes a change into, the three minutes behind its help mark.
  const netFacts = factGrid([
    ["Now", net.addresses?.length ? `${net.addresses.join(", ")} on ${net.interface || "?"}` : "not reported"],
    ["Gateway", net.gateway || ""],
    ["DNS", (net.dns || []).join(", ")],
    ["Set through", !dist ? "" : NET_BACKENDS[dist.network]
      ? `${esc(NET_BACKENDS[dist.network])}${helpIcon(TRIED)}`
      : `none the agent drives${dist.pretty ? ` (${esc(dist.pretty)})` : ""}: a change would be refused`,
     NET_BACKENDS[dist?.network] ? {html: true} : {cls: "warn"}],
  ], "ndnetfacts");
  const network = `
      <div class="field">${netFacts}</div>
      ${formBox({fields: [
        formField(`ndNet-${n.id}-mode`, "Address by", `<select id="ndNet-${esc(n.id)}-mode" data-k="net:mode"><option value="dhcp" ${isStatic ? "" : "selected"}>dhcp</option><option value="static" ${isStatic ? "selected" : ""}>static</option></select>`),
        ...(isStatic ? [
          formField(`ndNet-${n.id}-address`, "Address", `<input id="ndNet-${esc(n.id)}-address" data-k="net:address" value="${esc(d.network.address || "")}" spellcheck="false" autocomplete="off" placeholder="10.0.0.12/24">`, {help: "with its prefix length"}),
          formField(`ndNet-${n.id}-gateway`, "Gateway", `<input id="ndNet-${esc(n.id)}-gateway" data-k="net:gateway" value="${esc(d.network.gateway || "")}" spellcheck="false" autocomplete="off" placeholder="10.0.0.1">`),
          formField(`ndNet-${n.id}-dns`, "DNS", `<input id="ndNet-${esc(n.id)}-dns" data-k="net:dns" value="${esc((d.network.dns || []).join(", "))}" spellcheck="false" autocomplete="off" placeholder="10.0.0.1, 1.1.1.1">`, {help: "comma-separated"}),
          formField(`ndNet-${n.id}-interface`, "Interface", `<input id="ndNet-${esc(n.id)}-interface" data-k="net:interface" value="${esc(d.network.interface || "")}" spellcheck="false" autocomplete="off" placeholder="${esc(net.interface || "eth0")}">`, {help: "blank means the default route's"})] : []),
        formField(`ndNet-${n.id}-routes`, "Static routes", `<textarea id="ndNet-${esc(n.id)}-routes" data-k="net:routes" rows="${Math.max(2, (d.network.routes || []).length + 1)}" spellcheck="false" autocomplete="off" placeholder="10.20.0.0/24 via 192.168.1.1">${esc((d.network.routes || []).map(r => `${r.to} via ${r.via}`).join("\n"))}</textarea>`,
          {help: "one a line: a network with its prefix, via the router that reaches it", wide: true})],
        state: `<span class="state ndconfstate${(failedFor("network") || [0, statusCls])[1] ? " " + (failedFor("network") || [0, statusCls])[1] : ""}">${
          esc((failedFor("network") || [status])[0])}</span>`,
        foot: [...saveBtn, `<button type="button" data-napply="network" ${busyNow || c.dirty || stale || locked || !netPend ? "disabled" : ""}
          title="${locked ? LOCKED_WHY : stale ? esc(staleWhy(n))
            : !drift ? "nothing is saved to apply"
            : !netPend ? "the node is already on the address saved here"
            : "re-address the node; it must dial back in within three minutes or it reverts"}">Apply network</button>`]})}`;
  const stStatus = locked ? "locked" : busyNow?.what === "storage" ? "applying"
    : failedFor("storage") ? "apply failed"
    : c.dirty ? "unsaved" : drift?.storage.length ? `${drift.storage.length} to apply`
    : `${(rep.mounts || []).length} mount${(rep.mounts || []).length === 1 ? "" : "s"}`;
  const stCls = busyNow?.what === "storage" ? "note"
    : failedFor("storage") ? "bad" : c.dirty || drift?.storage.length ? "warn" : "";
  const netStatus = locked ? "locked" : busyNow?.what === "network" ? "applying"
    : failedFor("network") ? "apply failed"
    : c.dirty ? "unsaved" : netPend && drift.network !== "unknown" ? "to apply"
    : net.addresses?.length ? net.addresses[0] : "";
  const netCls = busyNow?.what === "network" ? "note"
    : failedFor("network") ? "bad" : c.dirty || (netPend && drift.network !== "unknown") ? "warn" : "";
  // .ndconf and .ndconfbody: the names the suite finds the plane by; the
  // sections are its children, so a test can read them in order.
  // Storage and Network edit the machine's own configuration: fstab, and
  // whatever owns its network, which only a node provisioned as a sandbox (a MANAGED node,
  // roadmap #23) hands over. A container node or a guest machine keeps its
  // mounts and its address its own, and the tab says so rather than
  // offering buttons the agent refuses.
  const managed = !!rep.sandbox;
  return `<div class="ndconf"><div class="ndconfbody">
    ${managed
      ? docSection("nodes", "storage", ndTitle("storage"), stStatus, storage, {cls: stCls})
        + docSection("nodes", "network", ndTitle("network"), netStatus, network, {cls: netCls})
      : `<div class="hint ndguest">Storage and network are managed on the machine itself, not here.</div>`}
  </div></div>`;
}

// Storage's reading of a size (sgb): TB past ten of them (11425GB).
const gb = mb => sgb(mb);

// Everything the census measured, as meters: what the machine is doing now,
// and how much room each store has left.
function nodeMeters(n){
  const rep = n.reported || {}, s = rep.sample || {};
  const out = [];
  // What the charts below draw is not drawn again as a bar:
  // CPU and memory where the node has its hour charted, the card's
  // two where its hour holds the card.
  const {cpu: charted, gpu: gpuCharted} = nodeCharted(n);
  if (n.live && typeof s.cpu_pct === "number" && !charted)
    out.push(meter("cpu", s.cpu_pct, s.cpu_pct + "%",
                   `${rep.cpu || "?"} cores${s.load1 ? `, load ${s.load1}` : ""}`));
  const mem = s.mem_mb || rep.mem_mb;
  if (n.live && mem && s.mem_used_mb && !charted)
    out.push(meter("memory", s.mem_used_mb / mem * 100,
                   `${gb(s.mem_used_mb)} / ${gb(mem)}`));
  // The card, where the node has one whose driver answers: how busy it is
  // and how much of its own memory is taken, the two things a model or an
  // encode is waiting on.
  if (n.live && typeof s.gpu_pct === "number" && !gpuCharted)
    out.push(meter("gpu", s.gpu_pct, s.gpu_pct + "%", rep.gpu || "the node's card"));
  if (n.live && s.gpu_mem_mb && !gpuCharted)
    out.push(meter("vram", (s.gpu_mem_used_mb || 0) / s.gpu_mem_mb * 100,
                   `${gb(s.gpu_mem_used_mb || 0)} / ${gb(s.gpu_mem_mb)}`, "the card's own memory"));
  // Two shapes for the same fact, and mixing them said "missing" about
  // four healthy stores. The CENSUS carries the whole story per store
  // ({path, free_mb, total_mb}) and moves every ten minutes; the heartbeat
  // flattens each one to a bare free-space number and arrives every poll
  // (nodes.heartbeat). So the census gives the shape and the sample gives
  // the freshness: never the sample alone, which has no total to take a
  // percentage of and no path to name.
  for (const [role, st] of Object.entries(rep.stores || {})){
    const live = s.stores?.[role];
    const free = typeof live === "number" ? live : st?.free_mb;
    if (free === null || free === undefined){
      out.push(meter(role, 0, "missing", `${st?.path || role}: the node cannot see it`));
      continue;
    }
    const total = st?.total_mb || 0;
    const used = total ? Math.max(0, total - free) : 0;
    out.push(meter(role, total ? used / total * 100 : 0, `${gb(free)} free`,
                   `${st?.path || ""}${total ? `: ${gb(used)} of ${gb(total)} used` : ""}`));
  }
  return out.length ? `<div class="ndmeters">${out.join("")}</div>` : "";
}


// Which of its hour the node's charts draw: CPU and memory for an agent
// with samples, and its card's where any sample has one.
function nodeCharted(n){
  const sp = n.kind === "agent" ? (n.spark || []) : [];
  return {cpu: sp.length > 0, gpu: sp.some(x => typeof x[3] === "number"), vram: sp.some(x => typeof x[4] === "number")};
}

// Its last hour, CPU and memory, side by side at a desk: the
// controller's ring of its samples, one each poll. Small multiples rather
// than two lines on one chart, so neither needs a legend or a second hue.
// The card's busyness and its own memory beside them where it has one.
function nodeCharts(n){
  const c = nodeCharted(n);
  if (!c.cpu) return "";
  return `<div class="charts ndcharts">${hourChart(`cpu:${n.id}`, "CPU", n.spark.map(x => [x[0], x[1]]))}${
    hourChart(`mem:${n.id}`, "Memory", n.spark.map(x => [x[0], x[2]]))}${
    c.gpu ? hourChart(`gpu:${n.id}`, "GPU", n.spark.map(x => [x[0], x[3]])) : ""}${
    c.vram ? hourChart(`vram:${n.id}`, "GPU RAM", n.spark.map(x => [x[0], x[4]])) : ""}</div>`;
}

// The page's parts its placeholder draws too (a
// template written beside the page fell behind it), so a change to either
// is a change to both; given null, each draws the placeholder's.
// A node's sections, in their order, by the titles they are drawn under.
const ND_SECTS = [["health", "Health"], ["report", "Reporting"], ["machine", "Name and time"], ["power", "Power"], ["projects", "Spaces"], ["sessions", "Sessions"], ["gpu", "GPU"], ["usb", "USB"],
                  ["features", "Features"], ["storage", "Storage"], ["network", "Network"], ["onoff", "Restart and shut down"], ["advanced", "Advanced"]];
function ndTitle(k){ return (ND_SECTS.find(s => s[0] === k) || [k, k])[1]; }
// Why New VM and Enroll node are dead, when this install switched
// enrolling off: under the bar, since a reason in a tooltip is nothing
// on a phone.
function ndOffLine(){
  const why = featureOff("enroll");
  return why ? `<div class="field">${deadWhy(why)}</div>` : "";
}
// After a move landed here: the nodes the bundle named that
// have not said hello since, each with the one line to run on it. A node
// that heard the move knocks and follows by itself; one that was off the
// whole time, and finds the old address silent, is told by hand, and keeps
// its id, its containers and its synced copies.
function ndNotHereHtml(){
  const rows = nodesMove?.not_here || [];
  if (!rows.length) return "";
  const ar = nodesMove.arrived || {};
  return `<div class="row stack2 ndnothere" data-group="Not yet here"><div class="grow">
      <div class="name">Not yet here since the move <span class="pill warn">${rows.length}</span></div>
      <div class="sub">These nodes have not checked in since this controller's state arrived by a move${ar.from ? ` from ${esc(ar.from)}` : ""}${ar.restored_at ? ` ${esc(ago(ar.restored_at))}` : ""}${
        helpIcon("One that heard the move follows by itself when the old address goes quiet; one that was off the whole time is told on its own console, as root, with its line, and nothing is enrolled again.")}</div>
      ${rows.map(r => `<div class="sub" data-nothere="${esc(r.id)}"><b>${esc(r.name)}</b> <code>${esc(ndFollowLine(r.line))}</code> <button type="button" class="link" data-ndcopyline="${esc(r.id)}">Copy</button></div>`).join("")}
    </div></div>`;
}
// A follow line with no address in it (a backup names no new home, and an
// install with no public name has none to give): the address this page is
// read at, which is where the node is to knock.
const ndFollowLine = line => String(line || "").replace(/^(aerieos-agent follow)\s+([0-9a-f]{64})$/, (_m, verb, ch) => `${verb} ${location.origin} ${ch}`);
// The bar: nothing of its own the node switcher, Create sandbox
// VM and Enroll node being the Machines group's header (page-shell.js
// groupHeader); kept as the page's bar builder so its callers stand.
function ndBar(live){
  return "";
}
// Its facts in the facts voice, its id among them: the id is
// the one in its enroll script's name.
const ND_FACTS = ["Reached", "Has", "Seen", "Agent", "Updates", "Jobs run as", "Runs on", "Id"];
// Whose agent updates a node takes (the agent's release.py):
// only those AerieOS's release signed, once it has pinned the release key,
// and those signed by a key a person added at its console (a controller
// somebody built themselves, signed with their own key), said by how many;
// an unsigned build too where its own console said so; else this
// controller's word, until the first update a release signed pins the key
// this build names (the agent's release.first_pin), or for good where a
// person at its console chose to pin no key (release-key none). Where it
// checks signatures and its console allows an older agent back (older on,
// the agent's release.older_ok), that is said too: it is what takes a node
// back to an older controller's agent.
function ndUpdatesFact(n){
  if (n.kind !== "agent" || !n.reported) return "";
  const older = n.reported.older_ok ? "; older agents allowed at its console" : "";
  const key = n.reported.release_key || "";
  const also = (n.reported.release_also || []).length;
  const added = `${also} ${also === 1 ? "key" : "keys"} added at its console`;
  if (!key){
    // Keys added there and no release key: signed builds only, all the same.
    // A refusal of this build is the agent bar's to say, once.
    if (also) return (n.reported.unsigned_ok ? `signed builds (${added}), and unsigned builds, allowed at its console` : `signed builds only (${added})`)
        + (n.reported.release_unpinned ? "; no release key, by its console's choice"
          : nodesAgent?.release_key ? "; no release key pinned (Enroll script pins it)" : "") + older;
    // A person there dropped the release key: said whatever this build names.
    if (n.reported.release_unpinned) return "no release key, by its console's choice: it takes this controller's word";
    // Before AerieOS names a release key, no node can pin one: nothing to say.
    return nodesAgent?.release_key ? "taken on this controller's word: no release key pinned (its first signed update pins it, or the Enroll script)" : "";
  }
  // The spare: pinned with the key, or named by this build and not
  // pinned there yet. The node pins it by itself where this build carries
  // the release key's word for it (spare_said); else the Enroll script does.
  const spare = n.reported.release_spare || "";
  const keys = (spare ? "the release key and its spare" : "the release key")
    + (also ? `; ${also} more ${also === 1 ? "key" : "keys"} added at its console` : "");
  const owed = !spare && nodesAgent?.release_spare ? (nodesAgent.spare_said ? "; no spare key pinned yet" : "; no spare key pinned (Enroll script pins it)") : "";
  return (n.reported.unsigned_ok
    ? `signed releases (${keys}), and unsigned builds, allowed at its console`
    : `signed releases only (${keys})`) + owed + older;
}
// A node's status line: the sessions open on it and the jobs running there,
// or that nothing runs on one that answers; one that does not answers is
// the header's state to say, and its facts say when it was seen.
function ndStatusLine(n){
  if (n.kind !== "agent" || n.state === "pending") return "";
  const sessions = n.config?.host_only ? 0 : (n.reported?.sessions || []).length;
  const jobs = (n.jobs || []).filter(j => j.state === "running").length;
  const line = [{value: sessions, label: sessions === 1 ? "session open" : "sessions open", omit: !sessions},
                {value: jobs, label: jobs === 1 ? "job running" : "jobs running", omit: !jobs}];
  if (!sessions && !jobs && n.live) line.push({text: "nothing running"});
  return statusLine(line, true);
}
function ndFacts(vals){
  return factGrid(ND_FACTS.map((k, i) => [k, vals ? vals[i] : GHOST, k === "Id" ? {cls: "ndid"} : undefined]), "ndfacts");
}
// Test and Enroll script, the head's two buttons about the machine itself.
// Enroll script is one press: the node's script again, built from
// what the row was enrolled with, downloaded the moment it arrives; the
// Features section's Enroll again opens the dialog to change an answer.
function ndAgentButtons(dead){
  const off = dead ? " disabled" : "";
  return `<button type="button"${dead ? "" : ` data-nd="test"`} title="check that this node answers"${off}>Test</button>
          <button type="button"${dead ? "" : ` data-nd="reenroll-now"`} title="this node's enroll script again, with the answers it was enrolled with, to run again on the same machine"${off}>Enroll script</button>`;
}

// One node's row: its name, facts and agent bar, then its sections.
// Its own function so This machine (tab-machine.js)
// draws the controller's own machine with it.
function ndRowHtml(n, lead = ""){
    const labels = Object.entries(n.labels || {})
      .map(([k, v]) => `<span class="pill">${esc(k)}=${esc(v)}</span>`).join(" ");
    const seen = n.agent?.last_seen
      ? `seen ${ago(n.agent.last_seen)}` : (n.kind === "agent" ? "never seen" : "");
    const census = n.reported?.cpu
      ? `${n.reported.cpu} cpu · ${Math.round((n.reported.mem_mb || 0) / 1024)} GB`
      : "";
    const where = n.kind === "local" ? "this container"
      : n.agent?.addr ? `dials in from ${n.agent.addr}${n.channel_said ? `, ${n.channel_said}` : ""}` : "";
    // Behind when the node's agent is not the file this controller ships.
    // Said on the row before anybody presses anything: a five-version-old
    // agent otherwise looks exactly like a current one.
    const stale = nodeStale(n);
    // A job of this type queued or running on this node. pressing() grays a
    // button for the round trip; this is what keeps it gray afterwards,
    // through the repaint that replaces the element.
    const inflight = t => (n.jobs || []).some(j => j.type === t || j.apply === t);
    // What a session is waiting on, as root, on THIS machine:
    // above everything else on the row, because somebody is blocked on it
    // and it is the one thing here that runs as root. From the phone's
    // answer, which carries every ask for this account; the server sends a
    // root ask to administrators only, so a user sees none.
    // Every node's, not only the picked one's: the tab shows one machine at
    // a time and a request on another would otherwise wait unseen here
    // (the row names its node). The bell carries them too.
    const rootAsks = (typeof ph !== "undefined" && ph?.asks || []).filter(a => a.kind === "root");
    const askRows = rootAsks.map(a => `<div class="row ndask">
      <div class="grow"><div class="name">root: ${esc(a.why)}</div>
        <div class="phcmd">${askCmd(a)}</div>
        <div class="sub">${esc(askWho(a))} asks to run this as root on ${esc(a.node_name)} · ${askLeft(a)}</div></div>
      <span class="acts">${askActs(a, {deny: "data-rdeny", allow: "data-rallow"})}</span></div>`).join("");
    // An update was pressed less than three minutes ago and the agent has
    // not come back with the new digest: the job row is gone the moment the
    // agent swaps itself in, but the row only learns that from its next
    // hello, so for that gap the button stays busy and the line says what
    // is being waited for, rather than offering the same press again.
    const updating = stale && (inflight("self-update")
      || Date.now() - (nodesUpdating[n.id] || 0) < 180000);
    // ...and while it is queued the controller hands the node nothing new
    // until what runs there has finished, so the line says what it
    // is waiting for rather than "Updating" for minutes.
    const held = (n.jobs || []).some(j => j.type === "self-update" && j.state === "queued")
      ? (n.jobs || []).filter(j => j.type !== "self-update" && j.state !== "queued").length : 0;
    // The agent a fact; an update for it a pill beside the node's state.
    const agentVer = n.kind === "agent" && n.agent?.version
      ? `${n.agent.version}${n.agent.digest ? " " + n.agent.digest.slice(7, 15) : ""}${
        // When it was built, so a person with a problem can say how old it is.
        n.agent.built && !isNaN(Date.parse(n.agent.built)) ? ` · built ${fmtTime(Date.parse(n.agent.built), {day: "numeric", month: "short", year: "numeric"})}` : ""}` : "";
    const stalePill = n.kind === "agent" && n.agent?.version && stale
      ? ` <span class="pill warn ndstale" title="this controller ships agent ${
          esc(nodesAgent.version)} ${esc(nodesAgent.digest.slice(7, 15))}">update available → ${esc(nodesAgent.version)}</span>` : "";
    const pending = n.state === "pending";
    // A waiting row says what its script was made with (the operator, 11
    // Oct), and offers the script again: a new one, since a token is good
    // once and never kept, so the old script stops working.
    const picks = c => [`jobs run as ${esc(c.user || "bb")}`,
      c.host_only ? "hosting only" : "runs sessions",
      c.tunnel?.kind === "public" ? `reaches the controller at https://${esc(c.tunnel.host || "?")}`
        : "reaches the controller on this network",
      c.door?.kind ? `SSH door: ${esc(c.door.kind)}${c.door.host ? ` at ${esc(c.door.host)}` : ""}` : "",
      c.nginx ? "nginx once enrolled" : ""].filter(Boolean).join(" · ");
    const pendingBar = n.kind === "agent" && pending ? `
        <div class="sub ndpicks">Made with: ${picks(n.config || {})}.</div>
        <div class="actbar ndpending">
          <span class="lead dim">Waiting for enroll-${esc(n.name)}-${esc(n.id)}.sh to run on the machine${helpIcon(
            "Download it again makes a new script with a new token, and the old one stops working; Discard takes the row off.")}</span>
          <button type="button" data-nd="reenroll" title="a new enroll script for this row, with a new token">Download it again</button>
          <button type="button" class="danger" data-nd="discard" title="take this waiting row off: nothing has enrolled with it">Discard</button>
        </div>` : "";
    const agentBar = n.kind === "agent" && !pending ? `
        <div class="actbar ndagent">
          <span class="lead dim${updating || (!stale && n.update_leads) ? " note"
                              : stale ? (windowGap(n) ? " bad" : " warn") : ""}">${
            updating ? (held ? `Update to agent ${esc(nodesAgent?.version || "")} waits for ${held} running job${
                held === 1 ? "" : "s"} to finish; the node takes no new work until then (10 minutes at most).`
              : `Updating to agent ${esc(nodesAgent?.version || "")}. This row refreshes when the node reports back.`)
            : stale ? `${windowGap(n) ? "out of window" : "behind"}: ${esc(staleWhy(n))}`
            // One node first, on the node that went first: what waits for it.
            : n.update_leads ? esc(n.update_leads)
            : ""}</span>
          ${stale && (n.update_held || n.state === "draining") && !updating ? `<button type="button" disabled>Update agent</button>`
            : stale ? `<button type="button" data-nd="update-agent"${runAttr(updating, "Updating the agent")}
            title="${updating ? "Update queued: this row refreshes when the node reports back"
              : `Update the agent to ${esc(nodesAgent.version)} once its running jobs finish`}">Update agent</button>` : ""}
          ${ndAgentButtons(false)}
          ${state?.can?.debug === false ? "" : `<button type="button" data-ndlog="${esc(n.id)}" data-ndlogname="${esc(n.name)}"
            title="the agent's own journal, in the dock, read again every ten seconds">Agent log</button>`}
        </div>
        <div class="sub ndtest" data-own hidden></div>` : "";
    // Whether it answers is the header's pill over the page, said once;
    // Health says only why a node that does not was turned away, which the
    // pill cannot.
    const health = docSection("nodes", "health", ndTitle("health"),
      n.kind !== "agent" || n.live ? "" : n.agent?.token_reuse?.at
        ? "turned away: it presented a token it had already replaced, as a machine restored from a snapshot does, or a copy of its disk; Enroll script brings it back if you restored it"
        : n.agent?.refused?.at
        ? `turned away: ${n.agent.refused.why || "its credential"}; enroll it again` : "", `
        ${nodeMeters(n) || `<div class="empty">nothing measured yet</div>`}
        ${nodeCharts(n)}
        <div class="ndhmore">
        ${nodeTools(n)}
        ${nodeGit(n)}
        ${nodeGpu(n)}
        ${nodeSound(n)}
        ${nodeInternet(n)}
        ${nodeHostUpdates(n)}
        ${labels ? `<div class="sub ndlabels">${labels}</div>` : ""}</div>`,
      {cls: n.kind === "agent" && n.live ? "ok" : "", open: true});
    // Every live agent node gets the plane: the runner needs no stamp. What
    // inside it needs one (Storage and Network) nodeConfSections decides.
    const plane = n.kind === "agent" && !pending;
    return askRows + `
    <div class="row stack2 ndrow" data-node="${esc(n.id)}">
      <div class="grow">
        ${
          // Not its name or its state: the group's header names the node on
          // show and says its state beside the picker, so what leads is a
          // mark the header does not carry: the controller's own machine,
          // installed bare metal, an ordinary node in every other way, behind
          // the wall, and an agent behind this controller's.
          n.config?.own || stalePill ? `<div class="name">${n.config?.own ? `<span class="tag ndown">this machine</span> ` : ""}${stalePill}</div>` : ""}
        ${
        // What it is doing now, on the status line every page's head opens
        // with (a line on some pages, none on
        // others, was all over the place), its facts under it.
        ndStatusLine(n)}
        ${
        // Its facts in the facts voice, its id among them:
        // the id is the one in its enroll script's name.
        ndFacts([where, census, seen, agentVer, ndUpdatesFact(n), n.kind === "agent" ? n.config?.user || "" : "",
                 // A VM AerieOS made on another node.
                 n.config?.vm_of ? `${nodeNameOf(n.config.vm_of, n.config.vm_of)}, as a VM` : "", n.id])}
        ${keepLine(n)}
        ${agentBar}${pendingBar}
      </div>
      <div class="ndsections">
        ${lead}${health}
        ${n.kind === "agent" && !pending ? nodeProjectsSection(n) : ""}
        ${n.kind === "agent" && !pending ? nodeSessionsSection(n) : ""}
        ${n.kind === "agent" && !pending ? nodeGpuSection(n) : ""}
        ${n.kind === "agent" && !pending ? nodeReportSection(n) : ""}
        ${n.kind === "agent" && !pending ? nodeMachineSection(n) : ""}
        ${n.kind === "agent" && !pending ? nodePowerSection(n) : ""}
        ${n.kind === "agent" && !pending ? nodeUsbSection(n) : ""}
        ${n.kind === "agent" && !pending ? nodeFeaturesSection(n) : ""}
        ${plane ? nodeConfSections(n) : ""}
        ${n.kind === "agent" && !pending ? nodeOnOffSection(n, inflight) : ""}
        ${n.kind === "agent" && !pending ? nodeAdvancedSection(n, stale, inflight) : ""}
      </div>
    </div>`;
}

// The node's page: a header band: name, state, where it is, its agent and
// the one control that is about the agent, then the sections.
function renderNodesInto(i){
  const d = docSurface(i, "nodes");
  if (!d) return;
  if (nodesList === null){
    // Its template: the bar, the sections' names and the jump
    // bar over them are the page's own; the node and what it says are on
    // their way. A section somebody shut is drawn shut, as it will land.
    // Drawn by the page's own builders given nothing
    // (a template written beside the page fell behind it): the bar, the
    // head card with its facts' labels and its two buttons, the sections a
    // node usually has under their own titles, and the jump bar sectJump
    // puts over them, as the page does.
    d.setBar(ndBar(null));
    drawHTML(d.list, skTpl(`<div class="row stack2 ndrow"><div class="grow">
        <div class="name">${skv(7)}</div>${statusLine([{value: GHOST, label: "sessions open"}], true)}${ndFacts(null)}
        <div class="actbar ndagent"><span class="lead dim"></span>${ndAgentButtons(true)}</div></div>
      <div class="ndsections">${ND_SECTS.filter(([k]) => !["gpu", "usb", "machine", "power", "report"].includes(k)).map(([k, t], j) =>
        // Storage's mounts and the Repositories are tables of records, as
        // the page draws them at a desk; on a phone its sections take turns.
        docSection("nodes", k, t, "", isPhone() ? skRows(j ? 1 : 3) : k === "storage" ? skTable(MOUNT_COLS, 2, "ndmounts")
          : k === "projects" ? skTable(NODE_PROJ_COLS, 2, "ndprojs") : skRows(j ? 1 : 3))).join("")}</div></div>`));
    sectJump(d.list.closest(".doctab") || d.el);
    loadNodes();
    return;
  }
  if (nodesErr){
    drawHTML(d.list, readFailed(nodesErr));
    wireReadAgain(d.list, () => loadNodes());
    return;
  }
  // One node at a time, picked at the top. Every node's whole configuration
  // on one page was a wall: mounts, four stores, network, the runner, the
  // actions, per row, for every machine, and the fold that hid it only
  // moved the problem: the settings you came for were two taps down and the
  // ones you did not care about were still in the way. So the tab is a
  // picker and one machine, in sections, like the Docker manager and the
  // Installed page already are (docs/nodes.md §13: one tab, re-rendered per pick).
  // Enrolled machines only. The controller has a node record of its own;
  // that is how a share it mounts is recognized as the same store a node
  // mounts, and how install arbitration works across the pair, but it is
  // not a machine anybody configures from here: it runs no work (roadmap
  // #16), takes no toolchains (#26), and every section on this tab is about
  // something it does not have. So it is registry plumbing, not a row.
  const live = nodesList.filter(n => n.state !== "retired" && n.kind !== "local");
  const asked = !!nodesAsked && nodesAsked === nodesPick;
  if (!live.some(n => n.id === nodesPick) && !asked) nodesPick = live[0]?.id || "";
  const n = live.find(x => x.id === nodesPick) || (asked ? live[0] : undefined);
  // Picked as every node-scoped page picks one (nodePick).
  d.setBar(ndBar(live));
  const rows = n ? ndRowHtml(n, state?.bare_metal && n.config?.own ? machineNodeSections(n) : "") : "";
  // Nothing enrolled. Said where the rows would be, rather than an empty
  // picker over an empty page: the Enroll button above is the whole of what
  // there is to do here.
  const none = live.length ? "" : state?.can?.admin === false
    ? `<div class="empty ndnone">None of your spaces is on a node yet. An administrator sets a space's node.</div>`
    : `<div class="empty ndnone">No node yet. Press <b>Enroll node</b> to get the command
      that adds a machine for builds, tests and sessions.</div>`;
  // Enrolling is a dialog now (#ndmodal), not two panels appended here; see
  // the markup's comment. Which means a poll landing while it is open cannot
  // take the name being typed with it, because this list is not where it is.
  // Patched into what is there: a setting being typed, a fold turned
  // and what a press wrote into the row stay where they were.
  // (A read that failed returned above, with its own line and Read again:
  // an empty list here is a list that was read, and `none` says what it is.)
  patch(d.list, ndOffLine() + ndNotHereHtml() + rows + none);
  d.el.querySelectorAll("[data-ndcopyline]").forEach(b => b.onclick = async () => {
    await copyText(b.parentElement.querySelector("code").textContent, "the line is on the clipboard");
  });
  wireNodesTab(d.el);
  if (state?.bare_metal && n?.config?.own) wireHeld(d.el);
  nodesReadOnly(d.el);
  // What openNodesTab was asked to show, once it is drawn.
  const want = nodesReveal && d.el.querySelector(nodesReveal);
  if (want){
    nodesReveal = null;
    requestAnimationFrame(() => want.scrollIntoView({block: "center", behavior: noMotion() ? "instant" : "smooth"}));
  }
}

// The CI runner tab: a node picked in its bar, and that node's runners
// below, drawn and wired exactly as the Nodes tab drew them (nodeRunnerSection
// and wireNodeConf, one draft per node), so the two cannot disagree.
let runnerNode = "";
function openRunnerTab(nid){
  // The CI runner tab is a grant:
  // the card's status stays for everybody; the tab does not open for an
  // account without it, and the server refuses its writes regardless.
  if (state?.can?.runner === false) return notify("the CI runner is an administrator's: its status is on the card", true);
  if (nid) runnerNode = nid;
  openTab({kind: "runner", arg: "__runner", label: "CI runner"});
}
// Every node's runner, one row each, above the chosen node's section: which
// is busy, idle or quiet across the install, a question the per-node section
// cannot answer. A runner
// job in flight comes first, a failure carries its time, and a row picks
// its node.
// What the controller says of a runner on a public repository, or "".
function exposedOf(nid, slot){
  return (state?.node_runners || []).find(r => r.id === nid && r.slot === slot)?.exposed || "";
}
function runnerRows(){
  const rows = state?.node_runners || [];
  if (!rows.length) return "";
  const when = t => fmtTime((t || 0) * 1000, {day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit"});
  return `<div class="runnersall">${rows.map(n => {
    const [word, cls] = !n.live ? ["quiet: the node is not answering", "warn"]
      : n.installing ? ["installing now", "warn"]
      : n.removing ? ["removing now", "warn"]
      : n.busy ? ["running a job", "ok"]
      : n.listening ? ["listening, idle", "ok"]
      : n.installed ? ["installed, not listening", "bad"]
      : n.failed ? [`install failed ${when(n.failed.ended)}: ${n.failed.why || "its job on the Jobs page says why"}`, "bad"]
      : ["install asked for; not reported yet", "warn"];
    return `<button type="button" class="row${n.id === runnerNode ? " on" : ""}" data-runnode="${esc(n.id || "")}"><span class="grow"><b>${esc(n.node)}</b>${
      n.url ? ` <span class="dim">${esc(n.url.replace(/^https?:\/\//, ""))}</span>` : ""}
      <span class="sub ${cls}">${esc(word)}</span></span></button>`;
  }).join("")}</div>`;
}

function renderRunnerInto(i){
  const d = docSurface(i, "runner");
  if (!d) return;
  if (nodesList === null){
    // Its template: the bar and the state row's words are the
    // page's own; the node and its runners are on their way.
    // In the node's panel, as it lands: its rows are bands there, not a card.
    d.setBar("");
    drawHTML(d.list, skTpl(`<div class="ndrow runnerpanel"><div class="ndruns"><div class="field ndrunhead"><b>Runners</b><span class="sp"></span><span class="actbar ndrunadd"><button type="button" class="primary" disabled>Add runner</button></span></div>${skRows(1)}</div></div>`));
    return;
  }
  // The nodes' read failed: said, with Try again, as the Nodes page says
  // it. An empty list after a failed read is not "No node yet".
  if (nodesErr){
    d.setBar("");
    drawHTML(d.list, readFailed(nodesErr));
    wireReadAgain(d.list, () => loadNodes());
    return;
  }
  const ns = liveAgents();
  const has = n => (n.reported?.services?.runners || []).length || Object.keys(n.services?.runners || {}).length;
  if (!ns.some(n => n.id === runnerNode)) runnerNode = (ns.find(has) || ns[0])?.id || "";
  const n = ns.find(x => x.id === runnerNode);
  // The node is the Build group's header's, and Add runner sits on
  // the head's action row under its facts (the bar
  // it stood in left a gap), so the bar carries nothing.
  d.setBar("");
  patch(d.list, n
    ? `<div class="ndrow runnerpanel" data-node="${esc(n.id)}"><div class="ndconf">${nodeRunnerSection(n, nodeDraft(n),
        // Several to compare; one is what the section under it says already.
        (state?.node_runners || []).length > 1 ? runnerRows() : "", runnerAddBtn(n, nodeDraft(n)))}</div></div>`
    : noNodeYet("a runner is added to a node"));
  const show = d.list.querySelector("[data-nrunnershow]");
  if (show) show.onclick = () => { nodeDraft(n).addRunner = true; readMoved("nodes"); drawPanes(); };
  if (n) wireNodeConf(d.list.querySelector(".ndrow"), n.id);
  d.list.querySelectorAll(".ndrunro button").forEach(b => { b.disabled = true; });
  // CI runners switched off on this install: every control here dead,
  // the sentence above them.
  if (featureOff("runner")){
    d.list.querySelectorAll("button, input, select").forEach(b => { b.disabled = true; });
    d.list.insertAdjacentHTML("afterbegin", `<div class="field">${deadWhy(featureOff("runner"))}</div>`);
    drawn(d.list.firstElementChild);
  }
  d.list.querySelectorAll("[data-runnode]").forEach(r => r.onclick = () => { runnerNode = r.dataset.runnode; readMoved("nodes"); drawPanes(); });
}

// Add runner, the page's main action, on the head's action row; while the
// add band is open it is the band's to finish or cancel.
function runnerAddBtn(n, c){
  // Not drawn where this account's roles do not give it.
  if (!n || c.addRunner || n.runner_new === false || nodeMay(n) !== "write") return "";
  return `<button type="button" class="primary" data-nrunnershow ${n.applying || nodeStale(n) || featureOff("runner") ? "disabled" : ""}
    title="a runner for another git host, or this one's under another address">Add runner</button>`;
}

// An account that does not administer sees a node's settings and changes
// none of them: every control on the tab is dead for it but the picker and
// its own Claude sign-in, with nothing saying why
// (a role somebody lacks is not advertised). Once,
// after the draw and its wiring, rather than in each section: a control a
// later section adds is dead for that account without anybody remembering.
// Node by node: a role may write one node and read another, so
// a row is dead where the server says its account may only read it (the
// row's `may`), and the page's own controls only when it may write none.
const nodeMay = n => n?.may || (state?.can?.admin === false ? "read" : "write");
function nodesReadOnly(root){
  const dead = el => el.querySelectorAll("button, input, select, textarea").forEach(c => {
    // A phone is its owner's, any account's (tab-phone.js): its section
    // stays live, and the server holds who may press what there.
    if (c.id !== "ndPick" && !c.closest("[data-signin]") && !c.closest(".phonetab")) c.disabled = true;
  });
  root.querySelectorAll(".ndrow[data-node]").forEach(r => {
    if (nodeMay(nodeOf(r.dataset.node)) !== "write") dead(r);
  });
  if (!(nodesList || []).some(n => nodeMay(n) === "write")) dead(root);
}

// The enroll and sandbox VM dialogs, drawn into #ndmodal (outside every
// page's DOM, so a poll landing mid-type cannot take what was typed): the
// Nodes page's two buttons open them, and so does first run's node step
// (page-setup.js), so there is one way to enroll. Built on each
// call, as they were on each wiring of the Nodes page.
function ndDialogs(){
  // ---- enrolling, in a dialog -------------------------------------------
  // Written here rather than into the tab, so a poll landing mid-type cannot
  // take the name with it: the box is outside this tab's DOM and survives
  // every repaint. Painted only when it opens, for the same reason.
  const modal = document.getElementById("ndmodal");
  const body = document.getElementById("ndBody");
  const shut = () => { modal.hidden = true; body.innerHTML = ""; };
  // The box narrows for the question and widens for the answer: one field
  // does not want 760px, and a shell line that wraps lies about what runs.
  const boxWidth = wide => modal.querySelector(".box").classList.toggle("wide", wide);
  // The questions, and one script as the answer: the provisioner
  // with the answers and the token inside,
  // built on the press and kept nowhere but the file the browser saves.
  // "Just a token" is the old way: the commands to paste.
  // `again` is a node already here: the form opens on its answers,
  // its name fixed, its secrets left out (the node keeps them), and the
  // script it makes carries that node's id and runs on its machine alone.
  const mintForm = (was = {}, again = null) => {
    // A node that has a machine: a pending one never ran its script,
    // so its new one is a first enrollment, worded and checked as one.
    const enrolled = !!again && again.state !== "pending";
    document.getElementById("ndTitle").textContent = again ? `Enroll ${again.name} again` : "Enroll a node";
    boxWidth(false);
    // One form: the machine and what runs on it; its SSH door; what
    // is put on it once it enrolls; how it reaches the controller. Each row a
    // choice shows or hides keeps its id (ndEn...Row).
    drawHTML(body, `<div class="field">${formBox({groups: [
      {fields: [
        formField("ndEnName", "Name", `<input id="ndEnName" maxlength="60" autocomplete="off" placeholder="buildbox">`),
        formField("ndEnUser", "Jobs run as", `<input id="ndEnUser" maxlength="32" autocomplete="off" spellcheck="false" value="bb">`,
          {help: "the account the provisioner makes and every job runs as. bb unless that name is taken on the machine"}),
        formField("ndEnSystem", "System", `<select id="ndEnSystem">${optionList((nodesSystems.length ? nodesSystems : [{id: "ubuntu", name: "Ubuntu 24.04 or later", vetted: true}])
            .map(s => [s.id, s.name]))}</select>`,
          {wide: true, help: "what the machine runs. The script is built for it and refuses another machine by name."}),
        `<div class="fcell fwide"><label class="ndcap"><input type="checkbox" id="ndEnSess" checked> Sessions run on it</label></div>`,
        `<div class="fcell fwide"><label class="ndcap"><input type="checkbox" id="ndEnHost"> Hosting only: it runs containers sent to it, and nothing of it comes back</label>
          <div class="hint" id="ndEnHostHint" hidden>No space's code, no sessions and no aerie go to it; its agent may ask the controller for its own jobs and nothing else. For a public box such as a cloud VPS.</div></div>`,
        `<div class="fcell fwide" id="ndEnFwRow" hidden><label class="ndcap"><input type="checkbox" id="ndEnFw" checked> Take in only 80 and 443</label>
          <div class="hint" id="ndEnFwHint" hidden>A firewall on the machine drops everything else coming in, a port a container publishes included, so nginx is the way to a container. Port 22 stays open unless the SSH door closes it. Going out is left alone.</div></div>`]},
      {head: "SSH door", fields: [
        formField("ndEnDoor", "Door", `<select id="ndEnDoor">
            <option value="">none</option>
            <option value="cloudflared">cloudflared: port 22 at a hostname</option>
          </select>`, {wide: true, help: "a way in for ssh, switched on and off from the node's row. cloudflared publishes the machine's port 22 at a hostname of its own, with a tunnel token from Zero Trust"}),
        formField("ndEnDoorHost", "The door's hostname", `<input id="ndEnDoorHost" autocomplete="off" spellcheck="false" placeholder="ssh-vps.example.com">`,
          {hidden: true, attrs: `id="ndEnDoorHostRow"`, help: "a public hostname of its own on the tunnel (not the controller's), set in Zero Trust to go to ssh://localhost:22"}),
        formField("ndEnDoorSecret", "The door's secret", `<input id="ndEnDoorSecret" type="password" autocomplete="off" spellcheck="false">`,
          {hidden: true, attrs: `id="ndEnDoorSecretRow"`, help: "cloudflared's tunnel token. It rides in the script until the script has run, then leaves it; the node keeps it"}),
        `<div class="fcell fwide" id="ndEnDoorCloseRow" hidden><label class="ndcap"><input type="checkbox" id="ndEnDoorClose"> Close port 22 to the internet once the door is up</label>
          <div class="hint" id="ndEnDoorHint" hidden>Who gets to the door is the tunnel's own say (Cloudflare Access); the machine's keys decide after that. Leave port 22 open until you have come in through the door once.</div></div>`]},
      {head: "Once it enrolls", fields: [
        `<div class="fcell fwide"><label class="ndcap"><input type="checkbox" id="ndEnVm"> VM host: run virtual machines on it</label>
          <div class="hint" id="ndEnVmHint" hidden>KVM through libvirt, installed once it has enrolled. It needs /dev/kvm: on a VM, its host passes virtualization through (CPU mode host-passthrough). Its Features section on this page installs and removes it later too.</div></div>`,
        `<div class="fcell fwide"><label class="ndcap"><input type="checkbox" id="ndEnNginx"> Put nginx on it once it is enrolled</label>
          <div class="hint" id="ndEnNginxHint" hidden>AerieOS's own reverse proxy, deployed the moment the node enrolls, with the routes and certificate the nginx page holds for it (set them there first or after).</div></div>`]},
      {head: "Reaches the controller", fields: [
        formField("ndEnReach", "Through", `<select id="ndEnReach">
            <option value="lan">on this network</option>
            <option value="public">a public hostname (a tunnel from home)</option>
          </select>`, {wide: true, help: "how the machine dials in. Through a public hostname, a tunnel at home (Cloudflare Tunnel, Tailscale Funnel, ngrok, frp) publishes the controller at a name and the machine dials that: nothing on your router changes and it never learns your address"}),
        formField("ndEnCtl", "Controller's address", `<input id="ndEnCtl" autocomplete="off" spellcheck="false" value="${esc(location.origin)}">`,
          {wide: true, help: "the URL the machine dials. Through a public hostname, the name the tunnel publishes, as https://bb.example.com"}),
        `<div class="fcell fwide" id="ndEnCfHint" hidden><div class="hint">Hosting only, and no sessions: the controller cannot reach back through the tunnel. The machine verifies the hostname's public certificate and never sees your home address.</div></div>`]}]})}</div>
      <div class="field"><div class="hint">${enrolled
        ? "A new script for this node: run it again on the same machine, as root, to set it up afresh or change what it reaches the controller through. It carries no secret (the node keeps its door's); a secret pasted here replaces the node's. It refuses to run on another machine, and so does the controller."
        : "The script carries a token good once, for a day, and runs as root on a Linux machine."}</div></div>
      ${dlgFoot(`<button type="button" id="ndEnCancel">Cancel</button>`,
        `<button type="button" id="ndEnTok">Just a token</button><button type="button" class="primary" id="ndEnGo">Make the script</button>`)}`);
    const $b = sel => body.querySelector(sel);
    if (again){
      const c = again.config || {};
      was = {"#ndEnName": again.name, "#ndEnUser": c.user || "bb", "#ndEnSystem": c.system,
             "#ndEnSess": !c.host_only, "#ndEnHost": !!c.host_only, "#ndEnNginx": !!c.nginx,
             "#ndEnReach": c.tunnel?.kind === "public" ? "public" : "lan",
             "#ndEnCtl": c.tunnel?.kind === "public" && c.tunnel.host ? `https://${c.tunnel.host}` : location.origin,
             "#ndEnDoor": c.door?.kind === "cloudflared" ? "cloudflared" : "", "#ndEnDoorHost": c.door?.host || "", ...was};
    }
    for (const [k, v] of Object.entries(was)) if ($b(k) && v !== undefined)
      $b(k)[typeof v === "boolean" ? "checked" : "value"] = v;
    if (again) $b("#ndEnName").disabled = true;
    const reach = $b("#ndEnReach");
    // Hosting only takes sessions with it: the box is to run containers.
    // Through a public hostname it is so by construction: the
    // switch is ticked and held, and the address field asks for the name.
    const host = $b("#ndEnHost"), sess = $b("#ndEnSess");
    const showHost = (slide = true) => {
      const cf = reach.value === "public";
      if (cf) host.checked = true;
      host.disabled = cf;
      showBlock($b("#ndEnHostHint"), host.checked, slide);
      showBlock($b("#ndEnFwRow"), host.checked, slide);
      showBlock($b("#ndEnFwHint"), host.checked && $b("#ndEnFw").checked, slide);
      showBlock($b("#ndEnCfHint"), cf, slide);
      sess.disabled = host.checked;
      if (host.checked) sess.checked = false;
    };
    $b("#ndEnFw").onchange = () => showHost();
    $b("#ndEnVm").onchange = () => slideShow($b("#ndEnVmHint"), $b("#ndEnVm").checked);
    const ngx = $b("#ndEnNginx");
    ngx.onchange = () => slideShow($b("#ndEnNginxHint"), ngx.checked);
    const door = $b("#ndEnDoor");
    const showDoor = (slide = true) => {
      showBlock($b("#ndEnDoorHostRow"), door.value === "cloudflared", slide);
      for (const id of ["#ndEnDoorSecretRow", "#ndEnDoorCloseRow", "#ndEnDoorHint"]) showBlock($b(id), !!door.value, slide);
    };
    door.onchange = () => showDoor();
    showDoor(false);
    const showReach = (slide = true) => {
      const ctl = $b("#ndEnCtl");
      if (reach.value === "public" && /^https?:\/\/(\d+\.|localhost|\[)/.test(ctl.value)) ctl.value = "https://";
      else if (reach.value !== "public" && ctl.value === "https://") ctl.value = location.origin;
      // The hostname the controller's own tunnel publishes, filled
      // in where the settings have one and nothing has been typed yet.
      const own = state?.settings?.settings?.tunnel_host?.value;
      if (reach.value === "public" && own && ctl.value === "https://") ctl.value = `https://${own}`;
      showHost(slide);
    };
    reach.onchange = () => showReach();
    host.onchange = () => showHost();
    showReach(false);
    // No focus, like every other dialog here: on a phone it would raise the
    // keyboard over the box it just opened.
    $b("#ndEnCancel").onclick = shut;
    const answers = () => ({name: $b("#ndEnName").value,
      // The account rides along, so the row says the right one before the
      // machine exists and the command below carries it. The record follows
      // whatever the agent reports at enrollment either way.
      user: $b("#ndEnUser").value.trim() || "bb",
      system: $b("#ndEnSystem")?.value || "ubuntu"});
    // What was typed comes back after a refusal: a redraw to its defaults
    // lost the name and the account on every one.
    const keep = () => ({"#ndEnName": $b("#ndEnName").value, "#ndEnUser": $b("#ndEnUser").value, "#ndEnSystem": $b("#ndEnSystem")?.value,
      "#ndEnSess": $b("#ndEnSess").checked, "#ndEnHost": $b("#ndEnHost").checked, "#ndEnFw": $b("#ndEnFw").checked, "#ndEnVm": $b("#ndEnVm").checked, "#ndEnNginx": ngx.checked,
      "#ndEnDoor": door.value, "#ndEnDoorHost": $b("#ndEnDoorHost").value, "#ndEnDoorClose": $b("#ndEnDoorClose").checked,
      "#ndEnReach": reach.value, "#ndEnCtl": $b("#ndEnCtl").value});
    const go = $b("#ndEnGo");
    go.onclick = () => pressing(go, async () => {
      const kept = keep();
      busy(go, "Making");
      const r = await nodeAct({action: "enroll", script: true, ...answers(), ...(again ? {node: again.id} : {}),
        sessions: $b("#ndEnSess").checked && !$b("#ndEnHost").checked, reach: reach.value,
        host_only: $b("#ndEnHost").checked, nginx: ngx.checked,
        firewall: $b("#ndEnHost").checked && $b("#ndEnFw").checked,
        features: $b("#ndEnVm").checked ? ["vmhost"] : [],
        door: door.value, door_host: $b("#ndEnDoorHost").value.trim(),
        door_secret: $b("#ndEnDoorSecret").value.trim(), door_close22: $b("#ndEnDoorClose").checked,
        controller: $b("#ndEnCtl").value.trim()});
      if (r.error){ mintForm(kept, again); return; }
      mintScript(r);
      readMoved("nodes"); drawPanes();              // the pending row joins the picker
    });
    const tok = $b("#ndEnTok");
    tok.onclick = () => pressing(tok, async () => {
      const kept = keep(), a = answers();
      busy(tok, "Minting");
      const r = await nodeAct({action: "enroll", ...a, host_only: $b("#ndEnHost").checked, nginx: ngx.checked,
                               controller: location.origin, ...(again ? {node: again.id} : {})});
      if (r.error){ mintForm(kept, again); return; }
      // The URL the node should dial: this page's origin, which is the only
      // address the browser knows the controller by, as the controller names
      // it back (pins.url: https at the same address, with what each fetch
      // and the node hold it to, where its own port answers there). A proxy
      // in front is the operator's to substitute.
      // ...and what each command carries beside the token, as the Enroll
      // script does (nodes.enroll_pins): the release key the node pins, and
      // what the agent it fetches is held to before it runs.
      mintToken({name: a.name || "node", token: r.token, url: r.pins?.url || location.origin, user: a.user, pins: r.pins || {}});
      readMoved("nodes"); drawPanes();
    });
    $b("#ndEnName").onkeydown = e => {
      if (e.key === "Enter"){ e.preventDefault(); go.click(); }
    };
  };
  // The script, saved the moment it arrives and again from the button: it
  // lives in this dialog and nowhere else, so closing it is the end of it.
  const mintScript = (r) => {
    document.getElementById("ndTitle").textContent = `${r.filename}: run it on the machine`;
    boxWidth(true);
    const url = URL.createObjectURL(new Blob([r.script], {type: "text/x-shellscript"}));
    drawHTML(body, `<div class="field ndtoken">
        <div class="hint">Copy it to the machine and run it once, as root; the row goes live when it is done${
          helpIcon(`It ${r.reach === "public" ? "checks the controller answers at its hostname, " : ""}provisions the machine and enrolls it.`)}</div>
        <pre class="ndcmd">sudo bash ${esc(r.filename)}</pre>
        <div class="hint">It holds a token good once, until ${esc(fmtTime(r.expires * 1000))}</div>
      </div>${r.home ? `
      <div class="field ndtoken">
        <label class="lbl">At home, on the tunnel</label>
        <pre class="ndcmd" id="ndHome">${esc(r.home)}</pre>
      </div>` : ""}
      ${dlgFoot(`<button type="button" id="ndTokDone">Done</button>`, `<button type="button" class="primary" id="ndScriptGet">Download ${esc(r.filename)}</button>`)}`);
    const save = () => Object.assign(document.createElement("a"), {href: url, download: r.filename}).click();
    body.querySelector("#ndScriptGet").onclick = save;
    save();
    body.querySelector("#ndTokDone").onclick = () => { URL.revokeObjectURL(url); shut(); };
  };
  const mintToken = (m) => {
    document.getElementById("ndTitle").textContent = `${m.name}: enroll it with one of these`;
    boxWidth(true);
    drawHTML(body, `<div class="field ndtoken">
        <div class="hint">Shown once. On a fresh Linux machine, as root:</div>
        <pre class="ndcmd">curl -fsSL${m.pins.curl ? ` ${esc(m.pins.curl)}` : ""} -H 'Authorization: Bearer ${esc(m.token)}' '${esc(m.url)}/api/v1/agent/download?what=provisioner' -o provision-linux.sh
sudo bash provision-linux.sh --controller ${esc(m.url)} --token ${esc(m.token)}${
          m.user && m.user !== "bb" ? ` --user ${esc(m.user)}` : ""}${m.pins.provisioner ? ` ${esc(m.pins.provisioner)}` : ""}</pre>
        <div class="hint">Or the agent alone, where python3 exists:</div>
        <pre class="ndcmd">curl -fsSL${m.pins.curl ? ` ${esc(m.pins.curl)}` : ""} -H 'Authorization: Bearer ${esc(m.token)}' ${esc(m.url)}/api/v1/agent/download -o /usr/local/sbin/aerieos-agent
chmod 755 /usr/local/sbin/aerieos-agent
aerieos-agent enroll --controller ${esc(m.url)} --token ${esc(m.token)}${
          m.user && m.user !== "bb" ? ` --user ${esc(m.user)}` : ""}${m.pins.agent ? ` ${esc(m.pins.agent)}` : ""}</pre>
      </div>
      ${dlgFoot(`<button type="button" id="ndTokDone">Done</button>`, "")}`);
    body.querySelector("#ndTokDone").onclick = shut;
  };
  // ---- a machine to enroll, before there is one -------------------------
  // The XML the hypervisor needs for a sandbox VM (nodes/unraid-vm.xml), rendered per VM rather than
  // copied: the uuid, the nvram file named after it and the MAC belong to
  // one machine, and a second VM wearing them answers to the first one's
  // address and writes over its firmware variables. The generator is
  // vmtemplate.py, over the same nodes/unraid-vm.xml the repository keeps.
  //
  // The two identities are fields rather than surprises. The hypervisor mints its own
  // pair when the VM is made in Form view: the nvram file on disk is named
  // after its uuid, and any DHCP reservation was made against its MAC, so a
  // minted pair is right for a machine that does not exist yet and the hypervisor's
  // is right the moment it does. Blank mints one.
  const vmDraft = {hv: "unraid", name: "bb-sandbox", cores: 6, memory_gb: 16,
                   disk_gb: 200, iso: "ubuntu-26.04-live-server-amd64.iso",
                   vmid: 9000, uuid: "", mac: ""};
  // The picker's own list, from the server: which hypervisors have a
  // template here, what each hands back, and which identity fields it takes.
  let vmKinds = null;
  const vmForm = (made) => {
    document.getElementById("ndTitle").textContent = "New VM";
    boxWidth(!!made);
    const f = (k, label, help, extra = "", o = {}) => formField("vm_" + k, label, `<input id="vm_${k}" data-vk="${k}" autocomplete="off" spellcheck="false" value="${esc(String(vmDraft[k]))}"${extra}>`, {help, ...o});
    const kinds = vmKinds || [{id: "unraid", label: "Unraid", wants: ["uuid", "mac"],
                              mac_prefix: "52:54:00", artifact: "domain XML"}];
    const kind = kinds.find(k => k.id === vmDraft.hv) || kinds[0];
    const takes = k => (kind.wants || []).includes(k);
    // One form: where it runs and its name, its three sizes across,
    // then what identifies it; the dialog's foot generates it.
    drawHTML(body, `<div class="field vmform">
        <div class="hint">Pick where it runs; the machine is written the same everywhere.</div>
        ${formBox({groups: [
          {fields: [
            formField("vm_hv", "Runs on", `<select id="vm_hv" data-vk="hv">${kinds.map(k =>
              `<option value="${esc(k.id)}"${k.id === kind.id ? " selected" : ""}>${esc(k.label)}</option>`).join("")}</select>`),
            f("name", "Name", "the machine's name, and the folder its disk goes in")]},
          {grid: "three", fields: [
            f("cores", "Cores", "", ' type="number" min="1" max="64"', {short: true}),
            f("memory_gb", "Memory GiB", "", ' type="number" min="1" max="512"', {short: true}),
            f("disk_gb", "Disk GiB", kind.id === "unraid" ? "set in the hypervisor's own form: the XML only names the file" : "", ' type="number" min="8" max="8192"', {short: true})]},
          {fields: [
            takes("vmid") ? f("vmid", "VM id", "Proxmox numbers its machines, 100 and up", ' type="number" min="100"', {short: true}) : "",
            f("iso", "Installer ISO", "a file you have already put where that manager keeps them. Ubuntu Server is the tested one", "", {wide: true}),
            takes("uuid") ? f("uuid", "UUID", "blank mints one. Made the VM already? Paste the manager's, or its firmware settings are left behind") : "",
            f("mac", "MAC", `blank mints one in ${kind.mac_prefix}, which is the range this one accepts`)]}]})}
      </div>
      ${made ? `<div class="field vmmade">
        <div class="hint">${esc(made.label)}: its own${made.uuid && takes("uuid")
          ? ` uuid <code>${esc(made.uuid)}</code> and` : ""} MAC
          <code>${esc(made.mac)}</code>: never a second machine's.</div>
        <pre class="ndcmd vmxml" id="vmXml">${esc(made.text)}</pre>
        <ol class="vmsteps">${(made.steps || []).map(x =>
          `<li>${esc(x)}</li>`).join("")}</ol>
      </div>` : ""}
      ${dlgFoot(`<button type="button" id="vmCancel">${made ? "Done" : "Cancel"}</button>`,
        `<button type="button" class="primary" id="vmGo">${made ? "Generate another" : "Generate"}</button>`,
        made ? `<button type="button" id="vmCopy">Copy</button>` : "")}`);
    body.querySelectorAll("[data-vk]").forEach(el => {
      el.oninput = () => { vmDraft[el.dataset.vk] = el.value; };
    });
    // Switching manager redraws the form: which fields it takes differ, and
    // so does the range a MAC has to be in: one typed for the old one would
    // be refused, so it goes back to being minted.
    const hvSel = body.querySelector("#vm_hv");
    if (hvSel) hvSel.onchange = () => {
      vmDraft.hv = hvSel.value;
      const k = (vmKinds || []).find(x => x.id === vmDraft.hv);
      if (k && vmDraft.mac && !vmDraft.mac.toLowerCase().startsWith(k.mac_prefix.toLowerCase()))
        vmDraft.mac = "";
      vmForm(null);
    };
    body.querySelector("#vmCancel").onclick = shut;
    const copy = body.querySelector("#vmCopy");
    if (copy) copy.onclick = async () => {
      await copyText(body.querySelector("#vmXml").textContent, `the ${made.artifact} is on the clipboard`);
    };
    const go = body.querySelector("#vmGo");
    go.onclick = () => pressing(go, async () => {
      busy(go, "Generating");
      const r = await nodeAct({action: "vm-xml", hv: vmDraft.hv, name: vmDraft.name,
                              cores: Number(vmDraft.cores) || 0,
                              memory_gb: Number(vmDraft.memory_gb) || 0,
                              disk_gb: Number(vmDraft.disk_gb) || 0,
                              vmid: Number(vmDraft.vmid) || 0,
                              iso: vmDraft.iso, uuid: vmDraft.uuid, mac: vmDraft.mac});
      if (r.catalog) vmKinds = r.catalog;     // the picker's list, on any answer
      if (r.error){ vmForm(null); return; }   // nodeAct has said why
      vmForm(r);
    });
  };
  const openVm = async () => {
    modal.hidden = false;
    vmForm(null);
    // The list of managers comes from the server; it is the templates that
    // are actually shipped, not a copy of them here. Asked once per dialog,
    // and the form redraws with the real picker when it lands.
    if (!vmKinds){
      const r = await nodeAct({action: "vm-xml", hv: vmDraft.hv});
      // Only onto the VM form it was asked for: closed by then and another
      // form opened in the same box (Enroll), a late catalog painted over
      // it and took what was typed.
      if (r.catalog){ vmKinds = r.catalog;
        if (!modal.hidden && body.querySelector("#vmGo") && !body.querySelector(".vmmade")) vmForm(null); }
    }
  };
  const openEnroll = () => { modal.hidden = false; mintForm(); };
  // The backdrop closes it, like every other dialog on the page. Not while
  // the token is up: that is the one thing here shown once, and closing it by
  // a stray click on the room around it would lose the command.
  modal.onclick = e => {
    if (e.target === modal && !body.querySelector(".ndtoken")) shut();
  };
  return {modal, body, shut, mintForm, mintScript, vmForm, openVm, openEnroll};
}

// The sessions the status poll holds on a node.
function sessionsOn(id){ return (state?.sessions || []).filter(x => x.node_id === id); }
// The sentence a question says of the sessions its verb ends, or "" where
// none is open there. `lead` and `tail` are the question's own words around
// the count and `after` what it says of whose they are; how many of them are
// a coding agent's conversation is said unless `whose` is false.
function sessionsEndSaid(here, {lead = "This ends", after = "", whose = true, tail = ""} = {}){
  if (!here.length) return "";
  const mine = whose ? here.filter(x => agentOfSession(tmuxBase(x.name))) : [];
  return `${lead} the ${here.length} session${here.length === 1 ? "" : "s"} open there${after}${
    mine.length ? ` (${mine.length} of them a ${agentsWord(mine.map(x => x.name))} conversation)` : ""}${tail}`;
}
// A reboot and a shutdown end every session on the node, so the question
// names them. Everybody's, as the node reports them, not only this
// account's: each is ended cleanly before the machine
// goes, so none is left open on the record.
function ndPowerSaid(id){
  return sessionsEndSaid(nodeOf(id)?.reported?.sessions || sessionsOn(id),
    {lead: "It ends", after: ", everybody's", tail: ", each closed before the machine goes; transcripts are kept. "});
}
// A question whose button askYes would word or color wrongly from its first
// word: Lock down revokes the node's credential and shuts its door for good,
// so its yes is the row's own words in red, where "Lock" alone reads as the
// lock that is taken off again.
const ND_ASK_AS = {lockdown: {verb: "Lock down", danger: true}, "poweroff-force": {verb: "Force shut down", danger: true},
                   poweroff: {verb: "Shut down"}};
// What a node's verb (data-nd) asks before it is sent: the question's words
// for that node and that button, or "" where this press costs nothing. A
// verb that is not here asks nothing (a press asks only where its yes
// costs something): Disable keeps the node enrolled with its sessions
// running and Enable on the same row puts it back, the SSH door opens again
// from the row that shut it, and Drain, Lock and a feature's Install are
// undone the same way. The title, the word on the button and its color are
// askYes's reading of the words: red for what cannot be taken back, amber
// for what interrupts and loses nothing, the accent for the rest.
const ND_ASK = {
  retire: () => "Remove this node from every list? Its containers and "
    + "its data stay on the machine; the row is kept as "
    + "history.",
  uninstall: () => "Uninstall AerieOS from this machine?\n\nThe agent, its accounts, "
    + "mounts and runners are removed. Docker and the shares stay. "
    + "Enrolling it again starts from scratch.",
  lockdown: id => `Lock down ${nodeNameOf(id)}?\n\nFrom now it may ask this controller for nothing but the job that stops `
    + "every container there, its nginx with them, keeps them from starting at a boot and shuts its SSH door. "
    + "Its credential is revoked when that job ends, or in five minutes if the box never answers, and the node is removed.\n\n"
    + "If the box itself may be taken over, also power it off from its provider's console: that stop does not need the agent.",
  // Both name the sessions they end; a shutdown says as well that the
  // machine does not come back by itself.
  reboot: id => `Reboot ${nodeNameOf(id)}?\n\nIt takes no new work and waits for the jobs running there. ${ndPowerSaid(id)}Its VMs are shut down, its containers stop with it, and it takes work again when it is back up.`,
  poweroff: id => `Shut down ${nodeNameOf(id)}?\n\nIt takes no new work and waits for the jobs running there. ${ndPowerSaid(id)}Its VMs are shut down and its containers stop with it. It does not come back on its own: switch it on from its console or its hypervisor.`,
  "poweroff-force": id => `Force ${nodeNameOf(id)} to shut down now?\n\nNothing is waited for and nothing is stopped first: the jobs running there are cut, `
    + "its sessions are not ended, and its VMs and containers are not shut down cleanly. It does not come back on its own.",
  "gpu-display": id => `Set up the GPU display on ${nodeNameOf(id)}?\n\n`
    + "This installs the NVIDIA driver and a headless X server on the card, which "
    + "takes minutes, and the driver takes the card only after a reboot: the row "
    + "says when to press Reboot.",
  // Leaving the synced copy ends the sessions, as a reboot does;
  // cleaning up removes the copies, which only the drain allows.
  "sync-stop": id => `Stop syncing ${nodeNameOf(id)}?\n\n`
    + sessionsEndSaid(sessionsOn(id), {whose: false, tail: "; transcripts are kept. "})
    + "No session starts there while it sends up what is left; then Clean up /workspace removes its copies.",
  "sync-clean": id => `Remove the space copies on ${nodeNameOf(id)}?\n\n`
    + "Everything there has reached the controller. The node then holds no spaces until it moves to a synced copy again.",
  "host-only": id => `Make ${nodeNameOf(id)} hosting only?\n\nIt keeps running the containers sent to it. `
    + "No space may list it, no session or synced copy runs there, and its agent may ask "
    + "the controller for nothing but its own jobs. A space that lists it now has to be "
    + "moved off it first.",
  discard: id => `Discard ${nodeNameOf(id, "this row")}?\n\nNothing has enrolled with its script, so the row goes outright and the script it was made for stops working.`,
  // A feature coming off, by which one it is.
  feature: (id, b) => b.dataset.op !== "remove" ? ""
    : b.dataset.feature === "vmhost"
    ? `Uninstall VM host from ${nodeNameOf(id)}?\n\nThe packages AerieOS added for it come off; what the machine had before stays. It is refused while any VM is still there.`
    : b.dataset.feature === "iommu"
    ? `Take the IOMMU off ${nodeNameOf(id)}'s kernel command line?\n\nAfter its next restart no PCI device or USB controller can go to a VM there.`
    : `Turn the hosting firewall off on ${nodeNameOf(id)}?\n\nEvery port this box and its containers publish is reachable from the internet again.`,
  "cache-clear": () => "Clear this node's build caches? Every space's Gradle, "
    + "npm and snapshot cache there goes; the next build of "
    + "each re-downloads what it needs.",
};
// The word a verb's button wears on this page where it is not the shared
// table's (BUSY_WORDS, page-motion.js).
const ND_BUSY = {drain: "Pausing", online: "Resuming", "reenroll-now": "Making", "sess-save": "Saving", "poweroff-force": "Forcing", "power-now": "Going"};

// The verbs this page sends as a system job on the node, which queue behind
// one already at work there (nodes.system_job_for).
const ND_SYSTEM_VERBS = new Set(["feature", "reboot", "poweroff", "door", "lockdown"]);   // a forced shut down waits behind nothing
// A system job's apply, as a sentence names it.
const ND_APPLY_WORD = {storage: "a storage apply", network: "a network apply", runner: "a runner's install or removal",
  machine: "a change of its name and time", gpu: "the GPU display's setup", "gpu-off": "the GPU display's removal",
  door: "a change to its SSH door", lockdown: "its lock down", uninstall: "its uninstall", reboot: "a reboot",
  poweroff: "a shut down", console: "a console password change", "os-kept": "a change to its older versions",
  "os-update": "a system update", "host-update": "a system update", "controller-update": "the controller's update",
  "projects-folder": "the spaces folder's change", "system-pool": "the move to a pool", "storage-pool": "a pool's job",
  "storage-snapshot": "a snapshot's job", "storage-array": "an array job", "storage-share": "a share change",
  "storage-backup": "a backup run", "storage-adopt": "an adoption job", "storage-key": "a pool key's change"};
const ND_FEATURE_WORD = {vmhost: "VM host", firewall: "the hosting firewall", iommu: "the IOMMU", gpuvm: "the NVIDIA card to a VM",
  storage: "Storage", shares: "Shares", ups: "the UPS"};
// The system job at work on a node, in words, or "": one pressed meanwhile
// is queued behind it, never refused, and the press says so.
// A quick root command neither waits nor is waited for.
function ndAhead(n){
  const j = (n?.jobs || []).find(x => x.type === "system" && (x.state === "assigned" || x.state === "running") && x.apply !== "root");
  if (!j) return "";
  const a = n.applying?.id === j.id ? n.applying : null;
  if (j.apply === "feature" && a?.feature) return `the ${a.op === "remove" ? "removal" : "install"} of ${ND_FEATURE_WORD[a.feature] || a.feature}`;
  return ND_APPLY_WORD[j.apply] || "a change to this node";
}
// ...said on a press that went in behind it: `what` is the press's own word.
function ndQueuedSay(n, ahead, what){
  if (ahead) notify(queuedSaid(what, `${ahead} on ${n?.name || "the node"}`));
}

function wireNodesTab(root){
  // The own machine's hold-next checkbox beside Reboot.
  wireHoldNext(root);
  wireSignin(root);
  wireCharts(root);
  root.querySelectorAll("[data-ndopen]").forEach(b => b.onclick = () => openNotebook(b.dataset.ndopen));
  root.querySelectorAll("[data-ndproj]").forEach(b => b.onclick = () => openSpaceSettings(b.dataset.ndproj, "runs"));
  // The root asks answer through the phone's endpoint, which holds the one
  // list of asks; phFetch redraws this tab when the answer comes back.
  root.querySelectorAll("[data-rallow]").forEach(b => b.onclick = () => {
    b.disabled = true; b.textContent = "running";
    phFetch({action: "allow", id: Number(b.dataset.rallow)});
  });
  root.querySelectorAll("[data-rdeny]").forEach(b => b.onclick = () =>
    phFetch({action: "deny", id: Number(b.dataset.rdeny)}));
  // New VM and Enroll node are the group's header's (wired
  // by page-shell.js wireGroupHeader); the dialogs stay the page's.
  const {modal, body, shut, mintForm, mintScript, vmForm} = ndDialogs();
  wireSections(root);
  root.querySelectorAll(".ndrow").forEach(box => {
    const id = box.dataset.node;
    // The driver is a card in the Library: this opens the Library on the node.
    box.querySelectorAll("[data-ndtc]").forEach(b => b.onclick = () => openLibraryOn(b.dataset.ndtc));
    // The agent's journal in the dock.
    box.querySelectorAll("[data-ndlog]").forEach(b => b.onclick = () =>
      openLogTab(`log:node:${b.dataset.ndlog}:agent`, `Log: ${b.dataset.ndlogname}'s agent`));
    box.querySelectorAll("[data-nd]").forEach(b => b.onclick = () => pressing(b, async () => {
      const act = b.dataset.nd;
      // The two that send nothing from here: each opens a dialog of its own,
      // Un-enroll's with its own question and Enroll again's form.
      if (act === "unenroll" || act === "reenroll"){
        const n = nodeOf(id);
        if (n && act === "unenroll") openUnenroll(n);
        else if (n){ modal.hidden = false; mintForm({}, n); }
        return;
      }
      // What the verb asks first, where its yes costs something (ND_ASK).
      const asks = ND_ASK[act]?.(id, b);
      if (asks && !await askYes(asks, ND_ASK_AS[act] || {})) return;
      // The verb, said on the button for the round trip and, for the
      // actions whose effect the row cannot see at once: beyond it.
      // A system job pressed while another is at work on the node is queued
      // behind it, never refused (nodes.system_job_for): said once it is in,
      // by the press's own name.
      const ahead = ND_SYSTEM_VERBS.has(act) ? ndAhead(nodeOf(id)) : "";
      const named = act === "feature" ? `The ${b.dataset.op === "remove" ? "removal" : "install"} of ${ND_FEATURE_WORD[b.dataset.feature] || b.dataset.feature}`
        : b.textContent.trim();
      busyFor(b, act, {...ND_BUSY, feature: b.dataset.op === "remove" ? "Uninstalling" : "Installing"});
      // The verbs whose press is more than one post, each with its own steps.
      if (act === "update-agent"){
        nodesUpdating[id] = Date.now();
        const j = await nodeAct({action: "update-agent", id});
        if (j.current){ delete nodesUpdating[id]; notify(`already on ${j.version}`); }
        // A failed update frees the button at once, never retried: the
        // person reads why on the toast and presses again. A good one
        // keeps it busy until the agent's hello brings the new digest.
        else if (j.ok) notifyJob(j.job, `agent update on ${nodeNameOf(id, "the node")}`,
          r => { if (r.state !== "succeeded"){ delete nodesUpdating[id]; readMoved("nodes"); drawPanes(); } });
        else delete nodesUpdating[id];
        return;
      }
      if (act === "reenroll-now"){
        // The row's own script: built on the controller from what
        // the node was enrolled with, saved the moment it arrives.
        const r = await nodeAct({action: "enroll", script: true, node: id, as_row: true, controller: location.origin});
        if (r.error) return;
        modal.hidden = false; mintScript(r);
        readMoved("nodes"); drawPanes();
        return;
      }
      if (act === "rename"){
        const inp = box.querySelector('.ndnameform [data-k="name"]');
        const name = (inp ? inp.value : "").trim();
        const was = nodeNameOf(id, "");
        if (!name || name === was) return notify("type the new name first", true);
        const j = await nodeAct({action: "update", id, fields: {name}});
        // A refusal is nodeAct's to say, once.
        if (j.error) return;
        const c = nodesConf[id]; if (c && c.draft) c.draft.nameText = undefined;
        notify(`${was} is now ${name}; a runner already installed there keeps the label ${was} until it is reinstalled`);
        return;
      }
      if (act === "sess-revert"){
        const c = nodesConf[id];
        if (c && c.draft){
          for (const k of ["rootAsks", "portsLocal", "turnsText", "workersText", "agentWay"]) c.draft[k] = undefined;
          for (const [k] of ND_ROOM) c.draft[`room.${k}`] = undefined;
        }
        readMoved("nodes"); drawPanes();
        return;
      }
      if (act === "sess-save"){
        // The Sessions section's one Save: what
        // changed of its switches and numbers, each by its own action, said
        // in one line.
        const n0 = nodeOf(id) || {}, conf = n0.config || {};
        const val = k => box.querySelector(`[data-k="${k}"]`);
        const said = [];
        // The section's drafts as they stood at the press: one typed over
        // while the save was on its way is not this save's to drop.
        const pressed = {...(nodesConf[id]?.draft || {})};
        // Drawn at work until the last of its actions has answered.
        const sc = nodesConf[id];
        if (sc) sc.sessSaving = true;
        try{
        const step = async (el, was, body, line) => {
          if (!el) return true;
          const now = el.type === "checkbox" ? el.checked : String(Number(el.value) || 0);
          if (now === was) return true;
          const k = await nodeAct({...body(now), id});
          if (k.error) return false;
          said.push(line(now, k));
          return true;
        };
        const ok = await step(val("turns"), String((n0.turns || {}).limit || 0), v => ({action: "turns", limit: Number(v)}),
                              v => Number(v) ? `at most ${v} session${Number(v) === 1 ? "" : "s"} work here at once` : "no limit on sessions working here at once")
          && await step(val("workers"), String(conf.test_workers || 0), v => ({action: "test-workers", workers: Number(v)}),
                        v => Number(v) ? `test runs here may use ${v} worker${Number(v) === 1 ? "" : "s"}` : "test runs here may use every core")
          && await step(val("rootasks"), !conf.no_root, v => ({action: "root-asks", on: v}),
                        v => v ? "a session here may ask for a root command" : "a session here asking for a root command is refused")
          && await step(val("portslocal"), "ports_local" in conf ? !!conf.ports_local : !!conf.host_only, v => ({action: "ports-local", on: v}),
                        v => v ? "published ports here bind to 127.0.0.1 from the next hello; docker restarts once" : "published ports here bind to every address from the next hello; docker restarts once");
        // ...and its Room, one action for the three: blank for the install's.
        const room = {};
        box.querySelectorAll("[data-room]").forEach(el => { if (el.value.trim() !== nodeRoomHas(n0, el.dataset.room)) room[el.dataset.room] = el.value.trim(); });
        let roomOk = true;
        if (ok && Object.keys(room).length){
          const k = await nodeAct({action: "room", id, ...room});
          roomOk = !k.error;
          if (roomOk) said.push("its room is set here: " + ND_ROOM.filter(([r]) => r in room).map(([r, label]) => `${label.toLowerCase()} ${room[r] === "" ? "this install's" : room[r]}`).join(", "));
        }
        // ...and how its agent takes a controller's update: its own, or the install's again.
        const wayEl = val("agentway");
        let wayOk = true;
        if (ok && roomOk && wayEl && wayEl.value !== nodeAgentWayHas(n0)){
          const k = await nodeAct({action: "agent-updates", id, way: wayEl.value});
          wayOk = !k.error;
          if (wayOk) said.push(wayEl.value === "press" ? "its agent waits for Update agent after a controller update"
            : wayEl.value === "auto" ? "its agent updates itself once the node is idle" : "its agent is updated as this install says");
        }
        const c = nodesConf[id];
        if (ok && roomOk && wayOk && c && c.draft){
          for (const k of ["rootAsks", "portsLocal", "turnsText", "workersText", "agentWay", ...ND_ROOM.map(([r]) => `room.${r}`)]){
            if (c.draft[k] === pressed[k]) c.draft[k] = undefined;
          }
        }
        if (said.length) notify(said.join("; "));
        } finally{ if (sc){ sc.sessSaving = false; readMoved("nodes"); drawPanes(); } }
        await loadNodes();
        return;
      }
      if (act === "gpu-apply"){
        // The GPU section's Apply: each switch only where its tick differs
        // from what the node has. The emulator's is a job on the node.
        const n = nodeOf(id) || {};
        const ge = box.querySelector('[data-k="gpuemu"]'), gc = box.querySelector('[data-k="gpucomp"]');
        const emuWas = /^(up|starting|reboot)/.test(n.reported?.gpu_display || "");
        const compWas = !n.config?.no_gpu_compute;
        const c = nodesConf[id];
        const said = [];
        if (gc && gc.checked !== compWas){
          const k = await nodeAct({action: "gpu-compute", id, on: gc.checked});
          if (k.error) return;
          if (c && c.draft) c.draft.gpuComp = undefined;
          said.push(gc.checked ? "sessions started here from now on may compute on the card"
                               : "sessions started here from now on find no card to compute on");
        }
        if (ge && !ge.disabled && ge.checked !== emuWas){
          const want = ge.checked, ahead = ndAhead(nodeOf(id));
          const k = await nodeAct({action: "gpu-display", id, on: want});
          if (k.error) return;
          // Kept as asked until the node reports the new state, which moves
          // gpuEmuFrom and puts the box on the machine's word again.
          if (c && c.draft){ c.draft.gpuEmu = want; c.draft.gpuEmuFrom = emuWas; }
          said.push((ge.checked ? "setting the emulator up on the card" : "taking the emulator off the card")
                    + (ahead ? `, queued behind ${ahead}` : ""));
        }
        notify(said.length ? said.join("; ") : "nothing changed");
        return;
      }
      if (act === "test"){
        const out = root.querySelector(`.ndrow[data-node="${CSS.escape(id)}"] .ndtest`);
        if (out){ out.hidden = false; out.textContent = "asking…"; }
        const j = await nodeAct({action: "test", id});
        // Repainted underneath by the loadNodes() in nodeAct: find the
        // row again rather than writing to the one that was replaced.
        const now = root.querySelector(`.ndrow[data-node="${CSS.escape(id)}"] .ndtest`) || out;
        if (!now) return;
        now.hidden = false;
        // ...and, for a node that answered, whether it takes what this
        // controller ships: the round trip proves the channel alone.
        now.textContent = (j.on ? (j.why || "answers, and says it is a sandbox")
                                : (j.why || "no answer")) + (j.on && j.trust?.said ? `; ${j.trust.said}` : "");
        now.classList.toggle("warn", !j.on || j.trust?.ok === false);
        return;
      }
      // Every other verb is its name, sent with the node: the door's press
      // says which way and a feature's which one. nodeAct says a
      // refusal and reads the nodes again.
      const j = await nodeAct({action: act, id, ...(act === "door" ? {on: b.dataset.on === "1"} : {}),
                               ...(act === "feature" ? {feature: b.dataset.feature, op: b.dataset.op} : {})});
      if (act === "to-sync" && j.ok && !j.error) notify("Moved: each space is copied down now");
      // A reboot waits for an install, which the answer names; anything
      // else behind the system job at work, which the row named.
      if (!j.error && j.waits) notify(`queued: ${j.waits}`);
      else if (!j.error && ahead) ndQueuedSay(nodeOf(id), ahead, named);
    }));
    wireNodeConf(box, id);
    wireNodePaths(box, id);
    // ...and the name under Advanced: without it a heartbeat's repaint
    // between typing a new name and pressing Rename put the old one back,
    // and Rename said to type one (nodes.mjs's rename wait timed out
    // on exactly that, now and then).
    const ni = box.querySelector('.ndnameform [data-k="name"]');
    if (ni){
      ni.oninput = () => { const c = nodeDraft(nodeOf(id)); c.draft.nameText = ni.value;
                           // Rename wakes on a new name.
                           const rn = box.querySelector('[data-nd="rename"]'), v = ni.value.trim();
                           if (rn) rn.disabled = !v || v === nodeNameOf(id, ""); };
    }
    // The same for the limit on sessions working at once, in the Sessions
    // section: a number is typed across a heartbeat as easily as a path.
    // The update-before-a-session switch is Controller settings' alone:
    // one setting for every node, behind an Apply there. It used to be a
    // checkbox on this section too, written on the click.
    // Each session kept to its own project's network: a draft until
    // the section's Save, like the limit beside it.
    // The Sessions section's drafts: each change wakes its one Save and
    // Revert, which sleep again when every field is back where it was.
    const sessWake = () => { const dirty = nodeSessDirty(nodeOf(id) || {});
      box.querySelectorAll('[data-nd="sess-save"], [data-nd="sess-revert"]').forEach(x => {
        // A Save at work stays dead until it answers, whatever is typed.
        x.disabled = !dirty || x.getAttribute("aria-busy") === "true"; }); };
    for (const [k, key] of [["rootasks", "rootAsks"], ["portslocal", "portsLocal"]]){
      const el = box.querySelector(`[data-k="${k}"]`);
      if (el) el.onchange = () => { const c = nodeDraft(nodeOf(id)); c.draft[key] = el.checked; sessWake(); };
    }
    wireUsbSection(box, nodeOf(id) || {});
    wireMachineSection(box, nodeOf(id) || {});
    wireReportSection(box, nodeOf(id) || {});
    // The GPU section's two switches: drafts until its Apply.
    const ge = box.querySelector('[data-k="gpuemu"]');
    if (ge) ge.onchange = () => { const c = nodeDraft(nodeOf(id)); c.draft.gpuEmu = ge.checked; };
    const gc = box.querySelector('[data-k="gpucomp"]');
    if (gc) gc.onchange = () => { const c = nodeDraft(nodeOf(id)); c.draft.gpuComp = gc.checked; };
    const ti = box.querySelector('[data-k="turns"]');
    if (ti){
      ti.oninput = () => { const c = nodeDraft(nodeOf(id)); c.draft.turnsText = ti.value; sessWake(); };
    }
    const wi = box.querySelector('[data-k="workers"]');
    if (wi){
      wi.oninput = () => { const c = nodeDraft(nodeOf(id)); c.draft.workersText = wi.value; sessWake(); };
    }
    box.querySelectorAll("[data-room]").forEach(el => el.oninput = () => {
      const c = nodeDraft(nodeOf(id)); c.draft[`room.${el.dataset.room}`] = el.value; sessWake();
    });
    const aw = box.querySelector('[data-k="agentway"]');
    if (aw) aw.onchange = () => { const c = nodeDraft(nodeOf(id)); c.draft.agentWay = aw.value; sessWake(); };
  });
}
// The path mapping's records: one open at a time, its form kept across a
// repaint, its Save writing the whole mapping with that pair changed.
function wireNodePaths(box, id){
  const n = nodeOf(id);
  if (!n) return;
  const c = nodeDraft(n);
  const pairs = () => Object.entries(nodeOf(id)?.config?.paths || {});
  const open = (i, form) => {
    c.pathEdit = {i, form};
    readMoved("nodes"); drawPanes();
    document.querySelector(`.ndrow[data-node="${CSS.escape(id)}"] .ndpath.open [data-pf="here"]`)?.focus();
  };
  const save = async (list, btn) => {
    busy(btn, "Saving");
    // The form this Save was pressed in: one opened while the save was on
    // its way is left open.
    const mine = c.pathEdit;
    const r = await nodeAct({action: "paths", id, paths: list.map(([h, t]) => `${h}:${t}`).join(", ")});
    if (!r.error){ if (c.pathEdit === mine) c.pathEdit = null; readMoved("nodes"); drawPanes(); }
  };
  const add = box.querySelector("[data-padd]");
  if (add) add.onclick = () => open(-1, {here: "", there: ""});
  box.querySelectorAll("[data-pedit]").forEach(b => b.onclick = () => {
    const [here, there] = pairs()[Number(b.dataset.pedit)] || ["", ""];
    open(Number(b.dataset.pedit), {here, there});
  });
  box.querySelectorAll("[data-pf]").forEach(el => el.oninput = () => { if (c.pathEdit) c.pathEdit.form[el.dataset.pf] = el.value; });
  box.querySelectorAll("[data-pcancel]").forEach(b => b.onclick = () => { c.pathEdit = null; readMoved("nodes"); drawPanes(); });
  box.querySelectorAll("[data-psave]").forEach(b => b.onclick = () => pressing(b, () => {
    const {i, form} = c.pathEdit || {};
    if (i === undefined) return;
    const list = pairs(), pair = [String(form.here || "").trim(), String(form.there || "").trim()];
    if (i < 0) list.push(pair); else list[i] = pair;
    return save(list, b);
  }));
  // Delete writes the mapping without the pair at once, so it asks first.
  box.querySelectorAll("[data-pdel]").forEach(b => b.onclick = () => pressing(b, async () => {
    const i = c.pathEdit?.i;
    if (!(i >= 0)) return;
    if (!await askYes(`Delete the path mapping of ${pairs()[i]?.[0] || "this path"}?`)) return;
    return save(pairs().filter((_, j) => j !== i), b);
  }));
}

// A config Save has answered: the draft goes back to what the record
// holds, and over that whatever was typed while the save was on its way (a
// field that moved since `sent`), which stays typed and unsaved. The whole
// draft used to be dropped when the answer came, so a store's path typed as
// the button still read Saving was gone with nothing said, and so was a
// number typed in the Sessions section, whose drafts ride the same record
// and were never this Save's to drop.
function ndConfSaved(n, c, sent){
  const typed = c.draft || {}, was = JSON.parse(sent);
  const same = (x, y) => JSON.stringify(x) === JSON.stringify(y);
  c.draft = null; c.dirty = false;
  if (!n) return;
  const d = nodeDraft(n).draft;
  for (const k of Object.keys(typed)){
    if (k === "stores" || k === "network"){
      for (const f of Object.keys(typed[k] || {})){
        if (!same(typed[k][f], was[k]?.[f])){ d[k][f] = typed[k][f]; c.dirty = true; }
      }
    } else if (k === "mounts"){
      if (!same(typed.mounts, was.mounts)){ d.mounts = typed.mounts; d.fromNode = typed.fromNode; c.dirty = true; }
    } else if (k !== "fromNode" && typed[k] !== undefined) d[k] = typed[k];
  }
}

function wireNodeConf(row, id){
  const fold = row.querySelector(".ndconf");
  if (!fold) return;
  const c = nodesConf[id];
  const touch = () => { c.dirty = true; };
  // The page is patched, so a field keeps its caret through the
  // heartbeat's redraw with nothing kept by hand.
  fold.querySelectorAll("[data-k]").forEach(el => {
    const on = () => {
      const k = el.dataset.k;
      const d = c.draft;
      if (k.startsWith("store:")){
        d.stores[k.slice(6)] = el.value;
      } else if (k.startsWith("net:")){
        const f = k.slice(4);
        d.network[f] = f === "dns" ? el.value.split(",").map(x => x.trim()).filter(Boolean)
          // A route a line, "TO via VIA" (or "TO VIA"); what does not read as
          // one is kept as typed for the server to refuse by name at Save.
          : f === "routes" ? el.value.split("\n").map(l => l.trim()).filter(Boolean).map(l => {
              const [to, via] = l.replace(/\s+via\s+/, " ").split(/\s+/);
              return {to: to || "", via: via || ""};
            })
          : el.value;
      } else if (k.startsWith("runner:")){
        // The runner's fields are sent with Install, not with Save: they
        // are not part of the storage-and-network record.
        d.runner[k.slice(7)] = el.value;
        return;
      }
      touch();
      // Only the two that change what else is enabled repaint now; a
      // keystroke in a path field does not need the whole tab redrawn.
      if (k === "net:mode"){ readMoved("nodes"); drawPanes(); }
      else {
        // Both editors carry a Save and the status line: one record, two
        // sections, so every copy moves.
        // ...but one at work stays dead until its save answers: a keystroke
        // woke it under its ring, to be pressed into a second save.
        fold.querySelectorAll("[data-nsave]").forEach(b => { if (b.getAttribute("aria-busy") !== "true") b.disabled = false; });
        fold.querySelectorAll("[data-napply]").forEach(x => { x.disabled = true; });
        fold.querySelectorAll(".ndconfstate").forEach(st => {
          st.textContent = "Unsaved: press Save, then Apply.";
          st.className = "state ndconfstate warn";
        });
      }
    };
    el.oninput = on;
    el.onchange = on;
  });
  // The mounts' records: one open at a time, its form kept across the
  // repaints a heartbeat brings, its Save writing that record at once.
  const mountOpen = (i, form) => {
    c.mountEdit = {i, form};
    readMoved("nodes"); drawPanes();
    // ...and its first field takes the keyboard.
    document.querySelector(`.ndrow[data-node="${CSS.escape(id)}"] .ndmount.open [data-mf="source"]`)?.focus();
  };
  const add = fold.querySelector("[data-madd]");
  if (add) add.onclick = () => mountOpen(-1, {type: "nfs", source: "", path: "", ro: false});
  fold.querySelectorAll("[data-medit]").forEach(b => b.onclick = () => mountOpen(Number(b.dataset.medit), {...c.draft.mounts[Number(b.dataset.medit)]}));
  fold.querySelectorAll("[data-mf]").forEach(el => {
    const on = () => {
      if (!c.mountEdit) return;
      c.mountEdit.form[el.dataset.mf] = el.type === "checkbox" ? el.checked : el.value;
      // The kind changes what the source looks like.
      if (el.dataset.mf === "type"){ readMoved("nodes"); drawPanes(); }
    };
    el.oninput = on; el.onchange = on;
  });
  fold.querySelectorAll("[data-mcancel]").forEach(b => b.onclick = () => { c.mountEdit = null; readMoved("nodes"); drawPanes(); });
  fold.querySelectorAll("[data-msave]").forEach(b => b.onclick = () => pressing(b, () => {
    const {i, form} = c.mountEdit || {};
    if (i === undefined) return;
    const m = {type: form.type || "nfs", source: String(form.source || "").trim(), path: String(form.path || "").trim(), ro: !!form.ro};
    const mounts = c.draft.mounts.map(x => ({...x}));
    if (i < 0) mounts.push(m); else mounts[i] = m;
    return nodeMountsSave(id, c, mounts, b);
  }));
  // Delete takes the record away at once, so it asks first; the node keeps
  // the mount until Apply storage, which asks again for what it unmounts.
  fold.querySelectorAll("[data-mdel]").forEach(b => b.onclick = () => pressing(b, async () => {
    const i = c.mountEdit?.i;
    if (!(i >= 0)) return;
    const gone = c.draft.mounts[i];
    if (!await askYes(`Delete the mount ${gone?.path || gone?.source || ""}?\n\nIts record goes now; the node keeps it mounted until Apply storage.`)) return;
    return nodeMountsSave(id, c, c.draft.mounts.filter((_, j) => j !== i).map(x => ({...x})), b);
  }));
  // A runner's record: Edit opens it in place, one at a time, what is typed
  // in it kept across a repaint.
  fold.querySelectorAll("[data-nredit]").forEach(b => b.onclick = () => {
    const n = nodeOf(id);
    const want = n?.services?.runners?.[b.dataset.nredit] || {};
    c.runEdit = {slot: b.dataset.nredit, form: {token: "", labels: (want.labels || []).join(", ")}};
    readMoved("nodes"); drawPanes();
  });
  fold.querySelectorAll("[data-rf]").forEach(el => el.oninput = () => {
    if (!c.runEdit) return;
    c.runEdit.form[el.dataset.rf] = el.value;
    // A token typed wakes Install where none was stored.
    const inst = el.closest(".ndrunform")?.querySelector('[data-nrunner="install"]');
    if (inst && el.dataset.rf === "token" && !n0Busy()) inst.disabled = !el.value && !(nodeOf(id)?.runner_tokens || []).includes(c.runEdit.slot);
  });
  const n0Busy = () => { const n = nodeOf(id); return !!(n?.applying || nodeStale(n)); };
  fold.querySelectorAll("[data-nruncancel]").forEach(b => b.onclick = () => { c.runEdit = null; readMoved("nodes"); drawPanes(); });
  fold.querySelectorAll("[data-nrunner]").forEach(b => b.onclick = async () => {
    const n = nodeOf(id);
    const want = b.dataset.nrunner === "install", slot = b.dataset.slot;
    if (!want && !await askYes(`Remove the runner ${slot} from ${n?.name || "this node"}?\n\nIt is deregistered `
        + `from its host first; workflows that target its label will wait for a runner.`)) return;
    // The labels typed in its open record, or in the add form, apply to
    // the install pressed next; a token typed there is stored first.
    const form = c.runEdit?.slot === slot ? c.runEdit.form : null;
    const typed = ((form ? form.labels : c.addRunner ? c.draft.runner?.labels : "") || "").split(",").map(x => x.trim()).filter(Boolean);
    await pressing(b, async () => {
      if (want && form?.token){
        busy(b, "Storing the token");
        const rec = n?.services?.runners?.[slot] || {};
        const t = await nodeAct({action: "runner-token", id, url: rec.url || "", forge: rec.forge || "", token: form.token, labels: typed});
        form.token = "";
        if (t.error) return;
      }
      busy(b, want ? "Installing" : "Removing");
      const r = await nodeAct({action: "runner", id, slot, want, ...(typed.length ? {labels: typed} : {})});
      if (!r.error){ c.runEdit = null; readMoved("nodes"); drawPanes(); }
    });
  });
  const showBtn = fold.querySelector("[data-nrunnershow]");
  if (showBtn) showBtn.onclick = () => { c.addRunner = true; readMoved("nodes"); drawPanes(); };
  const cancelBtn = fold.querySelector("[data-nrunnercancel]");
  if (cancelBtn) cancelBtn.onclick = () => { c.addRunner = false; c.draft.runner = undefined; readMoved("nodes"); drawPanes(); };
  const addBtn = fold.querySelector("[data-nrunneradd]");
  if (addBtn) addBtn.onclick = () => pressing(addBtn, async () => {
    busy(addBtn, "Adding");
    const r = await nodeAct({action: "runner-token", id, url: c.draft.runner?.url || "",
                             forge: c.draft.runner?.forge || "", token: c.draft.runner?.token || "",
                             labels: (c.draft.runner?.labels || "").split(",").map(x => x.trim()).filter(Boolean)});
    // The token leaves the page the moment it is handed over, either way;
    // the form rolls up once the runner is on the list.
    if (c.draft.runner) c.draft.runner.token = "";
    if (!r.error){ c.addRunner = false; c.draft.runner = undefined; readMoved("nodes"); drawPanes(); }
  });
  fold.querySelectorAll("[data-nrunnerforget]").forEach(b => b.onclick = async () => {
    const slot = b.dataset.slot;
    if (!await askYes(`Forget the token for ${slot}?\n\nA runner already registered keeps running; installing or removing one later needs a token again.`)) return;
    pressing(b, async () => { busy(b, "Forgetting");
      const r = await nodeAct({action: "runner-forget", id, slot});
      if (!r.error){ readMoved("nodes"); drawPanes(); } });
  });
  fold.querySelectorAll("[data-nrevert]").forEach(b => b.onclick = () => {
    c.draft = null; c.dirty = false; readMoved("nodes"); drawPanes();
  });
  fold.querySelectorAll("[data-nsave]").forEach(save => { save.onclick = () => pressing(save, async () => {
    const was = save.textContent;
    busy(save, "Checking");
    // At work from the press, which may wait its turn behind a mount's
    // Save: drawn so, a redraw meanwhile does not hand it back to press.
    c.saving = true;
    try{
      await ndWrite(c, async () => {
        if (!await ndStoreAsk(nodeOf(id), c)){ unbusy(save, was); return; }
        busy(save, "Saving");
        const sent = JSON.stringify(c.draft);
        const r = await nodeAct({action: "config", id, config: c.draft});
        if (!r.error) ndConfSaved(nodeOf(id), c, sent);
      });
    } finally{ c.saving = false; }
    readMoved("nodes"); drawPanes();
  }); });
  fold.querySelectorAll("[data-napply]").forEach(b => b.onclick = async () => {
    const what = b.dataset.napply;
    const n = nodeOf(id);
    const desired = n?.config?.desired || {};
    if (what === "network" && !await askYes(
        `Apply the network change to ${n?.name || "this node"}?\n\nThe node re-addresses `
        + `itself and must dial back in within three minutes, or it puts the old `
        + `config back on its own. ${desired.network?.mode === "static"
            ? `Static ${desired.network.address}` : "DHCP"}.`)) return;
    if (what === "storage"){
      const gone = (n?.reported?.mounts || []).filter(m => !(desired.mounts || []).some(x => x.path === m.path));
      // Moving a store copies what is in it, which can be tens of gigabytes
      // and take a while, so it is asked about rather than started by a
      // text field losing focus. What it unmounts and what it moves are one
      // question (they were two in a row).
      const moving = storeMoves(n);
      const copied = moving.filter(m => !m.empty), fresh = moving.filter(m => m.empty);
      if ((gone.length || moving.length) && !await askYes("", {title: `Apply storage to ${n?.name || "this node"}?`, verb: "Apply", parts: [
        {head: "Unmounted and taken out of fstab, the directories and data staying", lines: gone.map(m => m.path)},
        {head: "Moved: the contents copied first, the old copy staying for you to remove", lines: copied.map(m => `${m.role} from ${m.from} to ${m.to}`)},
        {head: "Starting empty, what was there left where it is", lines: fresh.map(m => `${m.role} in ${m.to}, leaving ${m.from}`)}]})) return;
    }
    const r = await pressing(b, () => { busy(b, "Applying"); return nodeAct({action: "apply", id, what}); });
    // A storage apply is followed to its end, which is kept on the record:
    // a store move can wait for the node to go quiet and then
    // run for hours, and its end is news to whoever pressed it.
    if (what === "storage" && r?.job) notifyJob(r.job, `Storage on ${n?.name || "the node"}`);
  });
}

// Why an idle session's token was not refreshed on this node, as its agent
// said it on its last hello: its complaints went only to the node's
// own journal, which nothing here reads. The newest of the last day, in the
// warning color, with when a token was last kept beside it.
function keepLine(n){
  const k = n.agent?.keep;
  if (!k) return "";
  const day = Date.now() / 1000 - 86400;
  const said = (k.said || []).filter(x => x.at > day);
  if (!said.length) return "";
  const last = said[said.length - 1];
  return `<div class="sub warn ndkeep">session tokens: ${esc(last.msg)}, ${esc(ago(last.at))}${
    said.length > 1 ? ` (and ${said.length - 1} more today)` : ""}${
    k.ok ? `; one was last kept ${esc(ago(k.ok))}` : "; none kept since the agent started"}</div>`;
}
