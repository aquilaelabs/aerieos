"use strict";
// This controller (split the operator): on a bare-metal
// install, what is the controller's and not the node's, in the Controller
// rail group: the head (the release this install runs, how long it has been
// up, a held start's Start), the Updates section (Controller settings' own)
// and the older versions kept to boot. The machine as a node is
// the Nodes page's row like any node's, with the sections only it carries
// (machineNodeSections). The container edition has no own machine and says
// so if the page is opened.
// Chrome from docSurface; the hard rules are uniform.mjs's.

function openMachineTab(what){
  if (what) sectOpen["nodes:" + what] = true;
  openTab({kind: "machine", arg: "__machine", label: "This controller"});
  loadNodes();
}

// The own machine's row, or null before the node list lands.
function ownMachine(){
  return (nodesList || []).find(n => n.config?.own && n.state !== "retired") || null;
}
// ...and only where the install's own marker says the controller runs on a
// machine of its own (the status read's bare_metal), never guessed from a
// row: what first run waits for and what a group's header says of a
// controller with no other node.
function ownMachineHere(){
  return state?.bare_metal ? ownMachine() : null;
}

// The own node's row on the Nodes page, as an address.
function ownNodeAt(){
  return `#/machines/nodes/${encodeURIComponent(ownMachine()?.id || "")}`;
}

function machineHead(n){
  const r = n.reported || {};
  const img = state?.image || {};
    const wall = r.session?.up ? "in force" : r.session?.why ? `down: ${r.session.why}` : n.live ? "not reported yet" : "";
  // A held start: Start lifts it. Holding the next one is the
  // checkbox beside Reboot and Shut down.
  const h = state?.held || {};
  // Beside it, Check parity once the array is up: the
  // check runs after the start, never holding it; an old system's array
  // adopted as it is waits until it is taken over, its parity not ours.
  const ar = r.array || {}, oldParity = (state?.firstboot?.adopt?.want?.parity || []).length;
  const verify = !h.held ? "" : (ar.data || []).length
    ? `<label class="ndcap"><input type="checkbox" id="heldVerify"> Check parity once the array is up</label>`
    : oldParity ? `<label class="ndcap"><input type="checkbox" disabled> Check parity <span class="sub dim">waits until the array is taken over: its parity is the old system's until then</span></label>` : "";
  const actions = h.held ? `${verify}<button type="button" class="primary" data-heldstart title="${esc((h.why || []).join("; "))}">Start</button>` : "";
  return pageHead({about: true, title: n.name, pills: `<span class="tag ndown">this machine</span> ${nodeStatePill(n)}${h.held ? ` <span class="pill bad">held</span>` : ""}`, actions, facts: [
    ["System", [r.os, r.hostname && r.hostname !== n.name ? r.hostname : ""].filter(Boolean).join(" · ")],
    ["Release", `${img.version || "unstamped"}${img.rev ? ` (${img.rev.slice(0, 7)})` : ""}`],
    // AerieOS: the image, the slot this boot came from
    // and the one that boots next when an update has been written.
    ...(r.os_image?.version ? [["Image", `AerieOS ${r.os_image.version}, slot ${r.os_image.slot || "?"}${r.os_image.next && r.os_image.next !== r.os_image.slot ? `; slot ${r.os_image.next} boots next: restart to finish the update` : r.os_image.trial ? "; on trial until the health check marks it good" : ""}${r.os_image.fell_back ? `; ${r.os_image.fell_back}` : ""}${
      r.os_image.damaged ? "; a block of its root no longer verifies (a failing disk, or the slot changed)" : r.os_image.sealed ? "; its root verified as it is read" : ""}`]] : []),
    ["Up", shortUptime(state?.uptime || 0)],
    ...(r.timezone ? [["Time zone", r.timezone]] : []),
    ["Sessions kept apart", wall],
    ["As a node", pageLink("nodes", `${n.name} on the Nodes page`, ownNodeAt()), {html: true}]]});
}

function renderMachineInto(i){
  const d = docSurface(i, "machine");
  if (!d) return;
  d.setBar("");
  if (!state?.bare_metal){
    drawHTML(d.list, `<div class="empty">This controller is a bare-metal install's page: the release it runs on its own computer and that computer's updates. This AerieOS runs in a container, which has no machine of its own here; its nodes are on the Nodes page.</div>`);
    return;
  }
  if (nodesList === null){
    drawHTML(d.list, skTpl(pageHead({about: true, title: GHOST, facts: [["System", GHOST], ["Release", GHOST], ["Up", GHOST]]})
      + docSection("nodes", "updates", "Updates", "", skRows(2))));
    loadNodes();
    return;
  }
  const n = ownMachine();
  if (!n){
    drawHTML(d.list, `<div class="empty">This install's own machine is not enrolled as a node yet: the setup page shows it being set up, and the installer's --install does it (install-controller.sh --no-node leaves it out, and then there is nothing here).</div>`);
    return;
  }
  // Everything about updating this machine, drawn here and nowhere else:
  // the release and its channel, the update window (from
  // Controller settings' table, as the Network page draws its groups) and
  // the older versions kept.
  const groups = settingsSections().filter(g => MACHINE_GROUPS.includes(g.key));
  patch(d.list, machineHead(n)
    + (state?.release?.running !== undefined ? docSection("nodes", "updates", "Updates", updatesWord(), updatesSection()) : "")
    + groups.map(g => docSection("nodes", g.key, g.title, g.status, withRevert(g.html, g.key).replace(/<h4>[^<]*<\/h4>\s*/, ""), {cls: g.cls})).join("")
    + olderVersionsSection(n));
  d.el.querySelectorAll("[data-srevert]").forEach(b => b.onclick = () => {
    b.closest("details.sect")?.querySelectorAll("input, select").forEach(i => { if (i.id) delete settingsDraft[i.id]; });
    readMoved("settings");
    drawPanes();
  });
  wireSettingsSections(d.el);
  settingsKeep(d.el);
  wireNodesTab(d.el);
  nodesReadOnly(d.el);
  wireUpdates(d.el);
  wireOlderVersions(d.el);
  wireHeld(d.el);
}

// The settings groups about updating this machine, drawn on This controller
// where a bare-metal install has its own machine, and in Controller settings
// otherwise, never both.
const MACHINE_GROUPS = ["updwin"];
const updatesOnMachine = () => !!(state?.bare_metal && state?.own_node);

// What only the controller's own machine carries, among its sections on the
// Nodes page: where it keeps things, its screen, what its stick prepared and
// the disks and apps it took over from an old system.
function machineNodeSections(n){
  return stickSection(n) + machineConsoleSection(n) + firstbootSection() + adoptSection(n) + adoptBackSection(n) + adoptAppsPointer(n);
}

// A press's words once its system job on this machine is in: with another
// at work here it is queued behind that one, never refused
// (nodes.system_job_for), and the words say so.
// Read when the press is made; a string, or a function of the answer.
function machineSaid(said){
  const ahead = ndAhead(ownMachine());
  if (!ahead) return said;
  return j => queuedSaid(typeof said === "function" ? said(j) : said, ahead);
}

// Hold the next start: an action, as Reboot beside it is, arming the one
// restart that follows (a tick that wrote on its click was a setting taking
// effect on a tick, which no setting does); its row says while it is armed
// and its button takes it back. A bare-metal install's alone.
function holdNextSaid(){
  return state?.held?.armed
    ? `<span class="warn">The next start is held: nothing runs after it until Start is pressed on This controller.</span>`
    : "The restart after this one comes back with nothing running, for a look first.";
}
function holdNextButton(){
  const armed = !!state?.held?.armed;
  return `<button type="button" data-holdnext="${armed ? "off" : "on"}">${armed ? "Don't hold it" : "Hold the next start"}</button>`;
}
// A refusal says why; the row is redrawn from what the controller says.
function wireHoldNext(root){
  root.querySelectorAll("[data-holdnext]").forEach(b => b.onclick = () => pressing(b, async () => {
    const on = b.dataset.holdnext === "on";
    busy(b, on ? "Holding" : "Letting it run");
    const j = await postJSON("/api/v1/nodes", {action: "hold-next", on});
    if (j.error) notify(j.error, true);
    else {
      if (state?.held) state.held.armed = on;
      notify(on ? "the next start is held: nothing runs after the restart until Start is pressed on This controller" : "the next start runs as usual");
    }
    readMoved("nodes");
    await refresh();
  }));
}

// Older versions: what updates pushed out of
// their slots, each one on the boot menu. Boot this next is one visit: the
// boot after is the version it came from again.
function olderVersionsSection(n){
  const k = n?.reported?.os_kept;
  if (!k?.booted && !(k?.versions || []).length) return "";
  // Live while one runs: another is queued behind it (nodes.system_job_for)
  // and its press says so (machineSaid); dead only with the agent away.
  const admin = !!state?.can?.admin, busy = (n.jobs || []).some(j => j.apply === "os-kept"), dead = !n.live;
  const rows = (k.versions || []).map(v => `<div class="row" data-oskept="${esc(v.version)}"><div class="grow"><span class="name">${esc(v.version)}</span>
      <div class="sub dim">${v.mb >= 1024 ? `${(v.mb / 1024).toFixed(1)} GB` : `${v.mb} MB`}, kept ${esc(ago(v.at))}${v.state ? ", with its configuration" : ""}</div></div>
      ${admin && k.booted !== v.version ? `<div class="acts"><button type="button" data-oskeptdo="next"${dead ? " disabled" : ""}>Boot this next</button><button type="button" class="danger" data-oskeptdo="remove"${dead ? " disabled" : ""}>Remove</button></div>` : ""}</div>`).join("");
  return docSection("nodes", "older", "Older versions", k.booted ? `visiting ${k.booted}` : String(k.versions.length), `<div class="field">
      ${k.booted ? `<div class="hint warn">This boot is a visit to ${esc(k.booted)}. Restart to go back to the version it came from; updates wait until then.</div>` : ""}
      ${rows}${busy ? `<div class="sub dim">Working on it now.</div>` : !n.live ? `<div class="sub dim">It is not answering.</div>` : ""}</div>
      <div class="field"><div class="hint">Each version an update replaced, kept to boot once from the boot menu's Older versions; your spaces, shares and VMs are not part of it${
        helpIcon("A visit lasts one boot. If the configuration has moved on further than that version reads, the copy from when it was left is used, and yours comes back when you restart. How many are kept is under Update window.")}</div></div>`);
}
function wireOlderVersions(root){
  root.querySelectorAll("[data-oskeptdo]").forEach(b => b.onclick = () => pressing(b, async () => {
    const verb = b.dataset.oskeptdo, version = b.closest("[data-oskept]")?.dataset.oskept || "";
    // Boot it next asks nothing (a press asks only where its yes costs something): it is once, at the next
    // restart, and nothing restarts until the person does. Remove deletes
    // the version's files, and asks.
    if (verb !== "next" && !await askYes(`Remove ${version} from this machine?\n\nIt goes from the boot menu and its files are deleted. A release can be installed again by updating to it.`,
        {title: "Remove it?", verb: "Remove", danger: true})) return;
    await sayPost(b, verb === "next" ? "Setting" : "Removing", "/api/v1/nodes", {action: "os-kept", id: ownMachine()?.id || "", verb, version},
      machineSaid(verb === "next" ? `${version} boots next, once: Reboot under Restart and shut down on the Nodes page starts it` : `removing ${version}`), () => loadNodes());
  }));
}

// The stick (read once and written
// rarely): the system runs from RAM, the stick keeps the configuration, and
// what writes all day (docker, the VMs, the toolchains, the projects) is on
// the system pool picked here, or waits for one. What still lives on the
// stick and what it has written, in the facts voice.
const STICK_WORDS = {docker: "docker's images", containerd: "containers' layers", libvirt: "the VMs", toolchains: "the toolchains", projects: "the spaces", secrets: "the secrets and the install key"};
// The system pool's picker: The stick's own, and the first-run walk's.
function stickPoolPick(n, s, none = "No pool or array here yet: make one on the Storage page, then pick it here.", row = false){
  // An adopted pool counts whatever its filesystem: the census's
  // pools are zpools alone. A data disk does not: it carries the old parity.
  const seen = new Set((n.reported?.pools || []).map(p => p.mount));
  const adopted = (n.reported?.adopted?.mounts || []).filter(m => m.mounted && !m.ro && !/\/disk\d+$/.test(m.where) && !seen.has(m.where));
  const mounts = [...(n.reported?.pools || []).filter(p => p.mount).map(p => [p.mount, `${p.name} (${p.mount})`]),
                  ...adopted.map(m => [m.where, `${m.where.split("/").pop()} (${m.where}, adopted)`]),
                  ...(n.reported?.array?.mount ? [[n.reported.array.mount, `the array (${n.reported.array.mount})`]] : [])];
  const busy = (n.jobs || []).some(j => j.apply === "system-pool");
  const admin = !!state?.can?.admin;
  const why = !mounts.length ? none
    : !n.live ? "It is not answering." : busy ? "Moving to the pool now: docker and the VMs are stopped until it ends." : "";
  if (!admin) return "";
  const sel = `<select id="stickPool" aria-label="system pool"${why ? " disabled" : ""}>${
      optionList([...(s.pool ? [] : [["", "pick a pool"]]), ...mounts], s.pool || "")}</select>`;
  const go = `<button type="button" class="primary" data-stickpool${why ? " disabled" : ""}>${s.pool ? "Move to this pool" : "Use this pool"}</button>`;
  const under = `${why ? `<div class="sub dim">${esc(why)}</div>` : ""}<div class="sub warn" id="stickPoolOther"${stickPoolOther(s, s.pool || "") ? "" : " hidden"}>${STICK_OTHER}</div>`;
  // A field of the setup walk's picks (setpicks): its label over it, the
  // control and its one verb on one line, what is said under them.
  if (row) return `<div class="setpick"><label class="pickw" for="stickPool">System pool</label><div class="setpickline">${sel}${go}</div>${under}</div>`;
  return formBox({fields: [formField("stickPool", "System pool", `${sel}${under}`)], foot: [go]});
}
// A pool holding another install's folder: never taken,
// set aside beside it when picked, for a person to delete once sure.
const STICK_OTHER = "This pool holds another AerieOS install's folder, aerieos-system. Using it renames that folder to aerieos-system.old (or .old-2 and on) and leaves it as it is, to delete once nothing in it is wanted.";
const stickPoolOther = (s, path) => !!path && (s?.others || []).includes(path);

function stickSection(n){
  const s = n?.reported?.os_stick;
  if (!s?.stick) return "";
  const gb = kb => kb === null || kb === undefined ? "" : kb >= 1048576 ? `${(kb / 1048576).toFixed(1)} GB` : `${Math.round(kb / 1024)} MB`;
  const admin = !!state?.can?.admin;
  const rows = [
    ["Runs from", "memory: the stick is read at boot"],
    ["On the stick", (s.on_stick || []).length ? `the configuration, and ${s.on_stick.map(k => STICK_WORDS[k] || k).join(", ")}` : "the configuration alone"],
    ["Docker and the VMs", s.ready ? `on ${s.pool}` : s.pool ? `waiting for ${s.pool} to mount` : "waiting for a system pool", {cls: s.ready ? "ok" : "warn"}],
    ["The spaces", s.projects ? (s.projects_bound ? `in ${s.projects}` : `${s.projects}, waiting for its disks`) : s.ready ? `on ${s.pool}` : "held until a pool or a folder on the disks is named: none is made on the stick",
     {cls: s.projects ? (s.projects_bound ? "ok" : "warn") : s.ready ? "" : "warn"}],
    ["Written to the stick", [gb(s.written_kb) && `${gb(s.written_kb)} in its life`, gb(s.boot_written_kb) && `${gb(s.boot_written_kb)} since this boot`].filter(Boolean).join(", ")],
    // The stick's own partition, which the controller stops with when it is full.
    ...(typeof s.var_total_mb === "number" ? [["Room on the stick", `${gb(s.var_free_mb * 1024)} free of ${gb(s.var_total_mb * 1024)}`,
        {cls: s.var_free_mb < 1024 || s.var_free_mb * 10 < s.var_total_mb ? (s.var_free_mb < 512 ? "bad" : "warn") : ""}]] : []),
  ];
  const pick = stickPoolPick(n, s);
  return docSection("nodes", "stick", "Pool and spaces", s.ready ? "written rarely" : (s.on_stick || []).length ? "writes on the stick" : "waiting for a pool",
    // The facts and why a pool, then its two forms: the pool, and the
    // folder the spaces already sit in.
    `<div class="field">${factGrid(rows, "stickfacts")}<div class="hint">They write all day, so they live on a pool with the secrets and the install key, never on the stick; until one is picked, Docker, the VMs and new spaces wait.</div></div>${pick}${projectsFolderField(n, s, admin)}`,
    {cls: s.ready ? "" : "warn"});
}

// A projects folder of the machine's own: a
// controller moved here without its repositories takes the folder its
// projects already sit in on the adopted disks, nothing copied. Offered
// where those disks are: the plan's shares, then the merged views.
function projectsFolderField(n, s, admin, row = false){
  if (!admin) return "";
  const ad = n.reported?.adopted || {};
  const roots = Object.keys(ad.merged || {}).filter(k => ad.merged[k]);
  const pools = [...(n.reported?.pools || []).map(p => p.mount), n.reported?.array?.mount].filter(Boolean);
  if (!roots.length && !pools.length) return "";
  const shares = (state.firstboot?.shares?.rows || []).map(r => r.path).filter(p => typeof p === "string" && p.startsWith("/"));
  const offer = [...new Set([...shares, ...roots.map(r => `${r}/projects`)])];
  const busy = (n.jobs || []).some(j => j.apply === "projects-folder");
  const why = !n.live ? "It is not answering." : busy ? "Taking the folder now: the controller restarts on it when it ends." : "";
  const input = `<input id="projFolder" type="text" list="projFolderOffer" spellcheck="false" autocomplete="off" aria-label="spaces folder"
      value="${esc(s.projects || "")}" placeholder="${esc(offer[0] || (roots[0] || pools[0]) + "/projects")}"${why ? " disabled" : ""}>
      <datalist id="projFolderOffer">${offer.map(p => `<option value="${esc(p)}">`).join("")}</datalist>`;
  const acts = `${s.projects ? `<button type="button" data-projfolder="release"${why ? " disabled" : ""}>Let it go</button>` : ""}
      <button type="button" data-projfolder="use"${why ? " disabled" : ""}>Use this folder</button>`;
  // The walk's row: the step's own words say what the folder is for.
  if (row) return `<div class="setpick"><label class="pickw" for="projFolder">Spaces folder</label><div class="setpickline">${input}${acts}</div>${why ? `<div class="sub dim">${esc(why)}</div>` : ""}</div>`;
  return formBox({fields: [formField("projFolder", "Spaces folder", `${input}${why ? `<div class="sub dim">${esc(why)}</div>` : ""}`,
    {wide: true, hint: `Only if the spaces already sit on these disks: the controller works there, and nothing is copied${
      helpIcon("Its files become AerieOS's own, nothing in them changes, and a move here can then leave its repositories out of the bundle. The system that had it cannot read it until Let it go gives it back.")}`})],
    foot: [acts]});
}
function wireStick(root){
  root.querySelectorAll("[data-projfolder]").forEach(pb => pb.onclick = () => pressing(pb, async () => {
    const release = pb.dataset.projfolder === "release", path = (root.querySelector("#projFolder")?.value || "").trim();
    if (!release && !path) return notify("name the folder the spaces are in first", true);
    if (!await askYes(release
        ? "Let the spaces folder go?\n\nThe controller restarts on the pool's spaces folder (or the stick's). The folder and its files stay where they are, given back to who had them."
        : `Take ${path} as the spaces folder?\n\nThe controller restarts and works in it from then on, every boot. Its files are handed to AerieOS's own account, so git and the controller can write them, and the folder is closed to other accounts: the system that had it can no longer read it until it is given back. Who had it is kept in the folder, in ${path}/.aerieos-give-back.sh: Let it go runs that, and so can root on that system. Their owner changes, nothing in them does, and a share of this folder stops serving other people.`,
        {title: release ? "Let it go?" : "Use this folder?", verb: release ? "Let it go" : "Use it"})) return;
    await sayPost(pb, release ? "Letting go" : "Taking it", "/api/v1/nodes", {action: "projects-folder", id: ownMachine()?.id || "", path, release},
      machineSaid("taking the folder: the job says which spaces it found, and the controller restarts on it"), () => loadNodes());
  }));
  const b = root.querySelector("[data-stickpool]"), sel = root.querySelector("#stickPool");
  if (!b || !sel) return;
  const s = (ownMachine()?.reported?.os_stick) || {};
  const note = root.querySelector("#stickPoolOther");
  sel.onchange = () => slideShow(note, stickPoolOther(s, sel.value));
  b.onclick = () => pressing(b, async () => {
    const path = sel.value, aside = stickPoolOther(s, path);
    if (!path) return notify("pick a pool first", true);
    if (!await askYes(`${aside ? `${path} holds another AerieOS install's folder. It is renamed to ${path}/aerieos-system.old (or .old-2 and on) and nothing in it is read, taken or deleted: delete it yourself once nothing in it is wanted.\n\n` : ""}Put docker, the VMs, the toolchains, the spaces and the secrets on ${path}?\n\nDocker and the VMs stop while what the stick holds of theirs is moved there, and start again on the pool. From then on they write there, the install key and the secrets live there, and the stick keeps the configuration alone.`,
        {title: aside ? "Set it aside and use this pool?" : "Use this pool?", verb: aside ? "Set aside and move" : "Move"})) return;
    await sayPost(b, "Moving", "/api/v1/nodes", {action: "system-pool", id: ownMachine()?.id || "", path, aside},
      machineSaid("moving to the pool: the Nodes page says when it is done"), () => loadNodes());
  });
}

// A way in at the screen: AerieOS's console takes a password
// set here, logging in as admin with sudo for root; the boot menu's Rescue
// entry is the way in when nothing else answers. Only on AerieOS.
function machineConsoleSection(n){
  const c = n.reported?.console;
  if (!c?.os) return "";
  return docSection("nodes", "console", "Console", c.set ? "password set" : "no password", `<div class="field">
      <div class="hint">At this machine's screen or a KVM, log in as <code>admin</code> with this password; <code>sudo</code> gives root${
        helpIcon("It is not your dashboard password, and it is kept on the machine, not here. When nothing else answers, the boot menu's Rescue entry opens a root shell at the screen.")}</div>
      ${formBox({fields: [
        formField("conPw", "Password", `<input type="password" id="conPw" autocomplete="new-password" placeholder="ten characters at least" data-ph-short="10 or more">`),
        formField("conPw2", "Again", `<input type="password" id="conPw2" autocomplete="new-password">`)],
        foot: [c.set ? `<button type="button" class="danger lead" data-console="clear">Take it away</button>` : "",
          `<button type="button" class="primary" data-console="set">${c.set ? "Change it" : "Set it"}</button>`]})}</div>`);
}

function wireMachineConsole(root){
  root.querySelectorAll("[data-console]").forEach(b => b.onclick = () => pressing(b, async () => {
    const clear = b.dataset.console === "clear", n = ownMachine();
    const pw = $("conPw")?.value || "", pw2 = $("conPw2")?.value || "";
    if (!clear && pw !== pw2) return notify("the two passwords differ", true);
    if (clear && !await askYes("Take the console password away?\n\nNobody can log in at the screen as admin until one is set again; the boot menu's Rescue entry still opens a root shell there.",
        {title: "Take it away?", verb: "Take it away", danger: true})) return;
    await sayPost(b, clear ? "Taking it away" : "Setting", "/api/v1/nodes", {action: "console", id: n?.id || "", ...(clear ? {clear: true} : {password: pw})},
      machineSaid(clear ? "taking the console password away" : "setting it: log in at the screen as admin"), () => loadNodes());
  }));
}

// What a stick's prepared configuration did at the first boot
// (firstboot.py): each piece applied, waiting for disks to be adopted, or not
// applied with why, in the facts voice. Nothing on an install that had none.
function firstbootSection(){
  const f = state?.firstboot;
  if (!f) return "";
  const line = (x, cls) => [x.what, `${x.said}${x.count ? ` (${x.count})` : ""}`, {cls}];
  const rows = [...(f.done || []).map(x => line(x, "ok")), ...(f.waiting || []).map(x => line(x, "")), ...(f.failed || []).map(x => line(x, "warn"))];
  const status = (f.failed || []).length ? `${f.failed.length} not applied` : (f.waiting || []).length ? `${f.waiting.length} waiting` : "applied";
  return docSection("nodes", "firstboot", "First boot", status,
    `<div class="field">${factGrid(rows, "fbfacts")}<div class="hint">What the stick's prepared settings did ${esc(ago(f.at))}. What waits comes once its disks are adopted.</div></div>`);
}

// The disks and pools the stick's plan names, adopted as they are:
// each found here by its serial or not, the parity disk
// left alone, read only or writable said in what each costs, Check for the
// dry run and Adopt; once adopted, what is mounted where and Release.
let adoptWritable = false;
function adoptFound(n, id){
  return adoptFoundIn(n.reported?.disks || [], id);
}
function adoptFoundIn(disks, id){
  return disks.find(d => { const link = String(d.by_id || "").split("/").pop();
    return link === id || link.endsWith("-" + id) || link.endsWith("_" + id) || (d.serial && String(d.serial).length >= 4 && (id === d.serial || id.endsWith("_" + d.serial))); });
}
function adoptSection(n){
  const p = adoptParts(n);
  return p ? docSection("nodes", p.id, p.title, p.status, p.body, p.opts) : "";
}
// The way back to the old system, for the state the disks
// are in: read-only, nothing to do; written to, its parity checked or
// rebuilt there; taken over, its parity rebuilt there. What is never done
// here, which keeps that way open, is said once.
function adoptBackSection(n){
  const had = n.reported?.adopted;
  if (!had || !(had.mounts || []).length) return "";
  const steps = had.taken ? [
      "Shut this machine down and boot the old system's own stick.",
      "On the old system, make a new configuration that keeps every disk in the slot it had, with the parity not trusted: its parity disk holds this machine's parity now.",
      "Start its array: the parity sync that follows rebuilds the parity from the data disks, and the array is unprotected until it ends.",
      "The data disks mount as they were. The .snapraid.content file at the top of each is this machine's, and may be deleted."]
    : had.writable ? [
      "Shut this machine down and boot the old system's own stick.",
      "Start its array and run its parity check with corrections on: what was written here is what its parity did not see, and the array is not fully protected until the check ends."]
    : ["Shut this machine down and boot the old system's own stick: nothing on its data disks was written here, so its array starts as it was, its parity good."];
  return docSection("nodes", "adoptback", "Going back to the old system", had.taken ? "a parity sync there" : had.writable ? "a parity check there" : "nothing to do",
    `<div class="field"><ol class="setsteps">${steps.map(x => `<li>${esc(x)}</li>`).join("")}</ol>
      <div class="hint">Nothing here repartitions or reformats a data disk, upgrades a ZFS pool or turns on a btrfs feature the old system cannot read, and its stick is never written, so this way stays open.</div></div>`);
}

// What the section says, apart from its fold: the first-run walk draws the
// same body in its own card.
// The old array degraded: a disk its old system marked disabled or
// missing, whose files may live only in the parity, so nothing writes to
// the array until that system has rebuilt it.
const adoptDegraded = () => (state?.firstboot?.adopt?.degraded || []).length > 0;
function adoptDegradedSaid(){
  const d = state?.firstboot?.adopt?.degraded || [];
  return `The old system's array is degraded: ${d.slice(0, 4).map(x => `${x.slot || x.id} (${x.status})`).join(", ")}. Its files may live only in the parity, so nothing writes to the array until that disk is rebuilt or replaced on the old system and the stick made again.`;
}
// What Check last said, drawn above the presses where it was asked: the
// job's lines once it ends, a word while it runs. Null until Check is
// pressed, and again once Adopt or Release is.
let adoptChecked = null;
function adoptCheckedHTML(){
  const c = adoptChecked;
  if (!c) return "";
  if (c.running) return `<div class="hint adcheck">Checking each disk against the plan; nothing is mounted.</div>`;
  const lines = String(c.log || "").split("\n").filter(l => l.trim()).slice(-40);
  const head = c.state === "succeeded" ? "Checked: each disk can be adopted as planned, and nothing was mounted"
    : c.state === "failed" ? "Checked: what is refused below stops the adoption, and nothing was mounted"
    : `The check ${c.state || "ended"}`;
  return `<div class="field adcheck"><div class="hint${c.state === "failed" ? " warn" : ""}">${esc(head)}</div>${
    lines.length ? `<pre class="dmlog">${esc(lines.join("\n"))}</pre>` : ""}</div>`;
}

function adoptParts(n, {take = true} = {}){
  const had = n.reported?.adopted;
  if (had && (had.mounts || []).length){
    const rows = [...had.mounts.map(m => [m.where, `${m.fs}, ${m.ro ? "read-only" : "writable"}${m.mounted ? "" : ", not mounted yet"}`, {cls: m.mounted ? "" : "warn"}]),
      ...Object.entries(had.merged || {}).map(([w, up]) => [w, up ? "merged" : "merged, not mounted yet", {cls: up ? "" : "warn"}]),
      ...(had.parity || []).map(p => ["parity", `${p}, left alone`])];
    // Taking the array over: SnapRAID's parity on the old
    // parity disk, the data disks writable where they are; offered by an
    // agent that has it, where the old parity disk is here.
    // The first-run walk leaves it out: the parity
    // is built after the walk, from here, and the bell says so until it is.
    const canTake = take && !had.taken && (had.parity || []).length && !(n.reported?.array?.data || []).length && !adoptDegraded();
    return {id: "adopted", title: "Adopted disks", status: had.taken ? "taken over" : had.writable ? "writable" : "read-only",
      body: `<div class="field">${factGrid(rows, "adfacts")}<div class="hint">${had.taken
        ? "Taken over: SnapRAID keeps the parity on the old parity disk, and the array, its schedules and each share's places are on the Storage page. Going back to the old system takes its own parity sync."
        : had.writable && !take
        ? "Writable: the shares are served, and the old parity disk is left alone until the array is taken over. That comes after this walk, under Adopted disks on the Nodes page, where Take the array over builds SnapRAID's parity in the background; the bell says so until it is done."
        : had.writable
        ? "Writable, a trial: the shares are served and the old parity disk is left alone, so going back to the old system takes a parity sync there, which leaves its array unprotected until it ends. Its plugins do not come over, and people's passwords reach the shares (SMB) but not the dashboard's sign-in, which each sets on Profile."
        : "Read-only: nothing on a data disk is written, so the old system's parity stays good. New files land on a pool."}</div>
        ${adoptSharesLine()}
        <div class="actbar">${
          (state?.firstboot?.shares?.rows || []).length ? `<button type="button" class="primary" data-adoptshares>Serve the shares</button>` : ""}${
          had.taken ? `<span class="sub dim">Release waits until the array is destroyed on the Storage page</span>`
          : `<button type="button" class="danger" data-adopt="release">Release</button>`}</div></div>
        ${canTake ? adoptTakeField() : adoptDegraded() && !had.taken ? `<div class="field"><div class="hint warn">${esc(adoptDegradedSaid())} The array is not taken over until it is.</div></div>` : ""}
        ${adoptFoldersField(n)}`};
  }
  const a = state?.firstboot?.adopt;
  if (!a) return null;
  const w = a.want || {};
  const found = id => adoptFound(n, id);
  const rows = [
    ...(w.data || []).map(x => { const d = found(x.id);
      return [x.slot, `${x.fs} · ${x.id}${d ? ` · here as ${d.name}` : " · not on this machine"}`, {cls: d ? "" : "warn"}]; }),
    ...(w.parity || []).map(x => { const d = found(x.id);
      return [x.slot, `${x.id}${d ? ` · here as ${d.name}, left alone` : " · not on this machine"}`]; }),
    ...(w.pools || []).map(p => [p.name, `${p.fs} pool, writable`]),
    ...(a.skipped || []).map(x => [x.slot || "disk", `${x.id} · ${x.why}`, {cls: "warn"}])];
  const missing = (w.data || []).filter(x => !found(x.id)).length;
  const deg = adoptDegraded();
  if (deg) adoptWritable = false;
  return {id: "adopt", title: "The old system's disks", status: deg ? "degraded" : missing ? `${missing} not here` : `${(w.data || []).length} disks, ${(w.pools || []).length} pools`,
    body: `<div class="field">${factGrid(rows, "adfacts")}
      ${deg ? `<div class="hint warn">${esc(adoptDegradedSaid())} Read only is safe meanwhile.</div>` : ""}
      <div class="adpick">
        <label class="ndcap"><input type="radio" name="adoptMode" value="ro"${adoptWritable ? "" : " checked"}> Read only: the old system's parity stays good, and new files land on a pool</label>
        <label class="ndcap"><input type="radio" name="adoptMode" value="rw"${adoptWritable ? " checked" : ""}${deg ? " disabled" : ""}> Writable: going back to the old system then takes a parity sync${deg ? " (not while the array is degraded)" : ""}</label>
      </div>
      <div class="hint">Each disk is mounted as it is, at the path it had, and never formatted.</div>
      ${adoptCheckedHTML()}
      <div class="actbar"><button type="button" data-adopt="dry">Check</button><button type="button" class="primary" data-adopt="adopt">Adopt</button></div></div>`, opts: {open: true}};
}

// The containers and VMs the old system ran: read
// from its Docker and libvirt image files once the disks are adopted. The
// containers come back as compose files in a zip, each imported from New
// container (rather than made here on a press); the
// VMs are defined in this machine's libvirt, each started with the machine
// where it was. The containers' rows and their networks are the
// controller's (adopt-apps plan), fetched once a read lands.
let adoptPlan = null, adoptNets = {}, adoptPlanFor = "";
// The VMs the person unticked, kept across redraws: "v:NAME"
// (pick which to bring back, not all of them).
const adoptSkip = new Set();
// The old system's VMs' Starts with the machine ticks as staged and not yet
// saved, {VM name: true|false}: one Save under the list writes them.
const adoptVmAuto = {};
// Where the old system's Docker and VMs kept what ran: the stick's plan's
// words when it was made with one, else their usual places on the adopted
// disks (a stick made with no plan had no way to bring
// its containers back at all). A guess the read says plainly when it misses.
function oldAppsFrom(n){
  const from = state?.firstboot?.apps_from;
  if (from) return from;
  const ad = n?.reported?.adopted || {};
  const root = Object.keys(ad.merged || {}).filter(k => ad.merged[k]).find(k => /^\/mnt\/user$/.test(k)) || Object.keys(ad.merged || {}).find(k => ad.merged[k]);
  if (!root) return null;
  return {docker: {image: `${root}/system/docker/docker.img`, autostart_file: ""}, vms: {image: `${root}/system/libvirt/libvirt.img`, vfio: []}, networks: {}, guessed: true};
}
// The old system's containers and VMs, drawn on the
// Containers page of the controller's own machine, where they are looked
// for (it was on the Nodes page and never found).
function adoptAppsSection(n){
  const had = n.reported?.adopted, from = oldAppsFrom(n);
  if (!had || !(had.mounts || []).length || !from) return "";
  const apps = had.apps;
  const btn = (attr, word, cls = "") => `<button type="button"${cls ? ` class="${cls}"` : ""} ${attr}>${word}</button>`;
  if (!apps){
    return docSection("docker", "oldapps", "Containers and VMs from the old system", "not read yet",
      `<div class="field"><div class="hint">Its Docker and VMs keep what ran in two image files on the adopted disks${from.guessed ? ", read from where they usually are" : ""} (${esc(from.docker?.image || "no Docker image")}; ${esc(from.vms?.image || "no VM image")}): reading opens each read-only and runs nothing, and a VM that was one of your nodes comes back as that node.</div>
        <div class="actbar">${btn('data-adoptapp="read"', "Read what ran", "primary")}</div></div>`);
  }
  // A new read (its time) or other disks fetch the rows again.
  const key = JSON.stringify(apps.docker?.digests || {}) + (had.writable ? "w" : "r") + (apps.at || "");
  if (adoptPlanFor !== key){ adoptPlanFor = key; adoptPlan = null; loadAdoptPlan(); }
  // Each container a row: where it joins and what will not work as written.
  const rows = (adoptPlan || []).map(a => `<div class="ndcap adrow"><b>${esc(a.name)}</b> <span class="sub${a.notes.length || !a.ok ? " warn" : ""}">${esc(
    a.ok ? `${a.network}${a.autostart ? " · starts with the machine" : ""}${a.notes.length ? " · " + a.notes.join("; ") : ""}` : a.notes.join("; "))}</span></div>`).join("");
  // Each VM a tick, ticked unless the person took it off.
  const pick = (key, label, said, on) => `<label class="ndcap adrow"><input type="checkbox" data-adpick="${esc(key)}"${on ? " checked" : ""}>
      <b>${esc(label)}</b> <span class="sub">${esc(said)}</span></label>`;
  const other = Object.fromEntries((n.reported?.vms_other || []).map(v => [v.name, v]));
  // The VMs not defined here yet, each a tick, Define acting on them right
  // under them (it sat under the last defined VM's buttons, as if it
  // were that VM's).
  const toDefine = (apps.vms || []).filter(v => !other[v.name]);
  const ticks = toDefine.map(v => pick(`v:${v.name}`, v.name, `not defined here yet${v.autostart ? " · started with the machine there" : ""}`, !adoptSkip.has(`v:${v.name}`))).join("");
  const nOk = (adoptPlan || []).filter(a => a.ok).length;
  const nV = (apps.vms || []).filter(v => !other[v.name] && !adoptSkip.has(`v:${v.name}`)).length;
  // The networks a container joined: the read's, then a stick plan's.
  const nets = Object.entries({...adoptNets, ...(from.networks || {})}).filter(([k]) => (adoptPlan || []).some(a => a.network === k));
  // Each one defined here a row of its own: its name and state once with
  // its buttons beside them, why Clone waits said on the row, and whether
  // it starts with the machine a tick of its own under them (a yes or no).
  const vmRows = (apps.vms || []).filter(v => other[v.name]).map(v => { const s = other[v.name], off = ["stopped", "shut off", "crashed"].includes(s.state);
    return `<div class="vmrow"><div class="actbar"><span class="grow"><b>${esc(v.name)}</b> <span class="sub">${esc(`${s.state}${off ? "" : " · shut it down to clone it"}`)}</span></span><span class="vmacts">${s.state === "running"
      ? btn(`data-adoptvm="shutdown" data-vmname="${esc(v.name)}"`, "Shut down") : btn(`data-adoptvm="start" data-vmname="${esc(v.name)}"`, "Start")}${
      // Made AerieOS's own: its disks copied, the original kept.
      btn(`data-vmclone="${esc(n.id)}" data-vmfrom="${esc(v.name)}"${off ? "" : " disabled"}`, "Clone into a space…")}</span></div>
      <label class="ndcap"><input type="checkbox" data-adoptvmauto="${esc(v.name)}"${(v.name in adoptVmAuto ? adoptVmAuto[v.name] : s.autostart) ? " checked" : ""}> Starts with the machine</label></div>`; }).join("");
  // A setting each: the ticks stage, and one Save and Revert under the
  // list, asleep until a tick differs from what is saved, write or undo them.
  for (const k of Object.keys(adoptVmAuto)) if (!other[k] || !!other[k].autostart === adoptVmAuto[k]) delete adoptVmAuto[k];
  const vmStaged = Object.keys(adoptVmAuto).length;
  const vmAutoBar = vmRows ? saveBar({save: "data-adoptvmautosave", revert: "data-adoptvmautorevert", cls: "adoptvmautobar",
                                  state: vmStaged ? "unsaved" : "", dead: !vmStaged}) : "";
  return docSection("docker", "oldapps", "Containers and VMs from the old system",
    `${(adoptPlan || []).length} containers, ${(apps.vms || []).length} VMs`,
    `<div class="field"><div class="actbar"><span class="grow">${(apps.said || []).map(x => `<div class="sub">${esc(x)}</div>`).join("")}</span>${btn('data-adoptapp="read"', "Read again")}</div>
      ${adoptPlan === null ? skRows(2) : rows ? `<div class="adpick">${rows}</div>` : `<div class="hint">No container's settings were read: Read what ran again.</div>`}
      <div class="hint">Each is a compose file with the image, settings and paths it ran with, so it finds its files where they were. Import one with New container: Compose, Import a compose file${nets.length ? "; a container that joins a network needs that network made first" : ""}.</div>
      <div class="actbar">${nets.map(([k, v]) => btn(`data-adoptnet="${esc(k)}" data-subnet="${esc(v.subnet)}" data-gateway="${esc(v.gateway || "")}"`, `Make the ${esc(k)} network`)).join("")}
        ${btn(`data-adoptapp="zip"${nOk ? "" : " disabled"}`, "Download compose files", "primary")}</div>
      ${(apps.vms || []).length ? `<div class="sub">The VMs</div>${toDefine.length ? `<div class="adpick">${ticks}</div>
        <div class="actbar"><span class="grow hint">Each keeps its disks where they are, and one that started with the machine there does here.</span>${
          btn(`data-adoptapp="define"${nV ? "" : " disabled"}`, nV === toDefine.length ? "Define the VMs" : nV ? `Define the ${nV} ticked` : "Define the ticked", "primary")}</div>` : ""}${vmRows}${vmAutoBar}` : ""}
    </div>`);
}

// On the Nodes page, where it was: one line to the Containers page.
function adoptAppsPointer(n){
  if (!adoptAppsSection(n)) return "";
  return docSection("nodes", "adoptapps", "Containers and VMs from the old system", "on the Containers page",
    `<div class="field"><div class="actbar"><span class="grow sub">Read what the old system ran, download its containers' compose files and define its VMs, on this machine's Containers page.</span>
      <button type="button" data-oldapps>Containers page</button></div></div>`);
}
function loadAdoptPlan(){
  return reading("adoptplan", async () => {
    const j = await postJSON("/api/v1/nodes", {action: "adopt-apps", op: "plan", id: ownMachine()?.id || ""});
    adoptPlan = j.apps || [];
    adoptNets = j.networks || {};
    readMoved("nodes");
  });
}

// The zip of their compose files, saved where the browser saves: fetched
// rather than navigated to, so a refusal is said on the page.
async function downloadOldCompose(b){
  busy(b, "Writing");
  try{
    const r = await fetch("/api/old-compose");
    if (!r.ok){ const j = await r.json().catch(() => ({})); notify(j.error || `the compose files: ${r.status}`, true); return; }
    const url = URL.createObjectURL(await r.blob());
    const a = Object.assign(document.createElement("a"), {href: url, download: "old-system-compose.zip"});
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
    notify("saved old-system-compose.zip: import each with New container, Compose, Import a compose file");
  }catch(e){ notify("the compose files: " + failWords(e), true); }
  finally{ unbusy(b, "Download compose files"); }
}

function wireAdoptApps(root){
  root.querySelectorAll("[data-oldapps]").forEach(b => b.onclick = () => openDockerOn(ownMachine()?.id || ""));
  root.querySelectorAll("[data-vmclone]").forEach(b => b.onclick = () => pressing(b, () => vmCloneAsk(b.dataset.vmclone, b.dataset.vmfrom)));
  const n = ownMachine();
  root.querySelectorAll("[data-adpick]").forEach(c => c.onchange = () => {
    if (c.checked) adoptSkip.delete(c.dataset.adpick); else adoptSkip.add(c.dataset.adpick);
    readMoved("nodes"); drawPanes();
  });
  root.querySelectorAll("[data-adoptapp]").forEach(b => b.onclick = () => pressing(b, async () => {
    const act = b.dataset.adoptapp, from = oldAppsFrom(n) || {};
    if (act === "zip") return downloadOldCompose(b);
    if (act === "read"){
      await sayPost(b, "Reading", "/api/v1/nodes", {action: "storage-adopt", id: n.id, adopt: "read-apps", docker: from.docker, vms: from.vms},
        machineSaid("reading: the containers and VMs it ran are listed here when it is done"));
    } else if (act === "define"){
      const other = new Set((n.reported?.vms_other || []).map(v => v.name));
      const names = (n.reported?.adopted?.apps?.vms || []).map(v => v.name).filter(x => !other.has(x) && !adoptSkip.has(`v:${x}`));
      if (!await askYes(`Define ${names.length} VM${names.length === 1 ? "" : "s"} in this machine's libvirt?\n\n${names.join(", ")}\n\nEach keeps its disks where they are; its network bridge becomes the LAN through this machine's interface, and those that started with the machine there do here.`,
          {title: "Define the VMs?", verb: "Define"})) return;
      await sayPost(b, "Defining", "/api/v1/nodes", {action: "storage-adopt", id: n.id, adopt: "define-vms", names}, machineSaid("defining: its job says each VM's changes"));
    }
    await loadNodes();
  }));
  root.querySelectorAll("[data-adoptnet]").forEach(b => b.onclick = () => pressing(b, async () => {
    await sayPost(b, "Making", "/api/v1/nodes", {action: "storage-adopt", id: n.id, adopt: "docker-network", name: b.dataset.adoptnet, subnet: b.dataset.subnet, gateway: b.dataset.gateway},
      machineSaid(() => `making the ${b.dataset.adoptnet} network`), () => loadNodes());
  }));
  const savedAuto = name => !!(n.reported?.vms_other || []).find(v => v.name === name)?.autostart;
  const autoBar = () => {
    const on = Object.keys(adoptVmAuto).length > 0;
    root.querySelectorAll("[data-adoptvmautosave], [data-adoptvmautorevert]").forEach(b => { b.disabled = !on; });
    root.querySelectorAll(".adoptvmautobar .state").forEach(st => { st.textContent = on ? "unsaved" : ""; });
  };
  root.querySelectorAll("[data-adoptvmauto]").forEach(c => c.onchange = () => {
    const name = c.dataset.adoptvmauto;
    if (c.checked === savedAuto(name)) delete adoptVmAuto[name]; else adoptVmAuto[name] = c.checked;
    autoBar();
  });
  root.querySelectorAll("[data-adoptvmautorevert]").forEach(b => b.onclick = () => {
    for (const k of Object.keys(adoptVmAuto)) delete adoptVmAuto[k];
    root.querySelectorAll("[data-adoptvmauto]").forEach(c => { c.checked = savedAuto(c.dataset.adoptvmauto); });
    autoBar();
  });
  // Each staged tick written in turn; one refused says why and stays staged.
  root.querySelectorAll("[data-adoptvmautosave]").forEach(b => b.onclick = async () => {
    if (!Object.keys(adoptVmAuto).length || b.getAttribute("aria-busy")) return;
    busy(b, "Saving");
    const said = [];
    for (const [name, on] of Object.entries({...adoptVmAuto})){
      const j = await postJSON("/api/v1/nodes", {action: "storage-adopt", id: n.id, adopt: "vm", name, op: on ? "autostart-on" : "autostart-off"});
      if (j.error){ notify(`${name}: ${j.error}`, true); continue; }
      delete adoptVmAuto[name];
      // Read so until the node's next report says it.
      const was = (n.reported?.vms_other || []).find(v => v.name === name);
      if (was) was.autostart = on;
      said.push(`${name} ${on ? "starts" : "does not start"} with the machine`);
    }
    unbusy(b);
    autoBar();
    if (said.length) notify(`Saved: ${said.join("; ")}`);
    await loadNodes();
  });
  root.querySelectorAll("[data-adoptvm]").forEach(b => b.onclick = () => pressing(b, async () => {
    await sayPost(b, "Asking", "/api/v1/nodes", {action: "storage-adopt", id: n.id, adopt: "vm", name: b.dataset.vmname, op: b.dataset.adoptvm},
      machineSaid(() => `${b.dataset.vmname}: ${b.dataset.adoptvm.replace("-", " ")}`), () => loadNodes());
  }));
}

// The plan's shares, served from the merged tree once the disks are here:
// how many, and what of theirs cannot be carried.
function adoptSharesLine(){
  const s = state?.firstboot?.shares;
  if (!s || !(s.rows || []).length) return "";
  return `<div class="hint">The stick's ${s.rows.length} share${s.rows.length === 1 ? "" : "s"} (${s.rows.map(r => esc(r.name)).join(", ")}) can be served from /mnt/user as they were.${
    (s.notes || []).map(x => ` ${esc(x.name)}: ${esc(x.said)}.`).join("")}</div>`;
}

// The folders at the top of /mnt/user the plan has no share settings for:
// made on a disk directly, so the old system served them
// with its defaults (exported, public). Each is offered to tick, unticked.
function adoptFolders(n){
  const had = n?.reported?.adopted || {}, plan = new Set((state?.firstboot?.shares?.rows || []).map(r => r.name));
  const served = new Set((n?.reported?.shares || []).flatMap(s => [s.name, s.path]));
  return (had.folders || []).filter(f => !plan.has(f) && !served.has(f) && !served.has(`/mnt/user/${f}`));
}
function adoptFoldersField(n){
  const fs = adoptFolders(n);
  if (!fs.length) return "";
  return `<div class="field">${lbl("adoptFolders", "Folders with no share settings", "made on a disk directly, so the old system served each with its defaults: on SMB, everybody as a guest. Tick the ones to serve that way")}
    <div id="adoptFolders">${fs.map(f => `<label class="ndcap"><input type="checkbox" data-adoptfolder="${esc(f)}"> ${esc(f)}</label>`).join("")}</div>
    <div class="actbar"><button type="button" data-adoptfolders>Serve the ticked</button></div></div>`;
}

// Each share's places once the array is taken over: where its new
// files land and the mover's from and to, started from the old system's
// own settings and set before the takeover, with when the mover runs. What
// the person changed is kept across redraws.
const adoptMoves = new Map();
let adoptMoverCron = null;
const MOVER_TIMES = [["40 3 * * *", "Daily, at 3:40"], ["0 * * * *", "Hourly"], ["40 3 * * 0", "Weekly, Sundays at 3:40"], ["", "Not scheduled: Move now on the Storage page runs it"]];
function adoptMovesNow(){
  return (state?.firstboot?.moves || []).map(m => adoptMoves.get(m.share) || m);
}
function adoptTakeField(){
  const list = adoptMovesNow();
  const pools = movePools(), old = state?.firstboot?.mover_cron || "";
  const times = [...(old ? [[old, `As the old system ran it: ${state?.firstboot?.mover_words || old}`]] : []), ...MOVER_TIMES.filter(t => t[0] !== old)];
  if (adoptMoverCron === null) adoptMoverCron = old || MOVER_TIMES[0][0];
  // Each share a group at the field's margin, then when the mover runs,
  // then the takeover's own two presses under what they act on.
  // One form: a group a share, then when the mover runs.
  const moves = list.length ? [
    ...list.map((m, i) => ({head: m.share, attrs: `data-admove="${esc(m.share)}"`, fields: [moveFields(`adMove${i}`, pools, m)]})),
    {fields: [formField("adoptMoverWhen", "The mover runs", `<select id="adoptMoverWhen">${optionList(times, adoptMoverCron)}</select>`)]}] : [];
  return `<div class="field" id="adoptTake">${list.length ? `${lbl("adoptMoves", "Where each share's files go", "set as the old system had them: where new files land, and what the mover does with them, from what to what. Each share's Edit on the Storage page changes it later")}` : ""}${
    moves.length ? formBox({groups: moves, foot: [`<button type="button" data-adopttake="dry">Check the takeover</button>`, `<button type="button" class="danger" data-adopttake="go">Take the array over</button>`]})
      : `<div class="actbar"><button type="button" data-adopttake="dry">Check the takeover</button><button type="button" class="danger" data-adopttake="go">Take the array over</button></div>`}</div>`;
}

function wireAdopt(root){
  root.querySelectorAll("[data-admove]").forEach(r => r.onchange = () => {
    adoptMoves.set(r.dataset.admove, moveRead(r.dataset.admove, r.querySelector("[data-moveland]")?.value || "array", r.querySelector("[data-movemover]")?.value || ""));
  });
  const when = root.querySelector("#adoptMoverWhen");
  if (when) when.onchange = () => { adoptMoverCron = when.value; };
  root.querySelectorAll("[data-adopttake]").forEach(b => b.onclick = () => pressing(b, async () => {
    const n = ownMachine(), dry = b.dataset.adopttake === "dry";
    if (!n) return;
    let confirm = "";
    if (!dry){
      if (!await askTyped("Take the array over?\n\nThe data disks become writable where they are, nothing on them formatted. The old parity disk's partition is given a filesystem for SnapRAID's parity, so the old system's parity is gone: going back to it takes its own parity sync. The first sync builds the new parity from nothing, and the array is unprotected until it ends, hours for a large one.",
                          "parity", {verb: "Take it over", label: "Type parity to go on", refused: "the word typed is not parity; nothing taken over"})) return;
      confirm = "parity";
    }
    const queued = machineSaid("");
    busy(b, dry ? "Checking" : "Taking over");
    const moves = adoptMovesNow();
    const j = await postJSON("/api/v1/nodes", {action: "storage-array", id: n.id, array: "takeover", dry, confirm, ...(moves.length ? {moves} : {})});
    // The mover's schedule, as picked, once the takeover is on its way.
    let sched = "";
    if (!j.error && !dry && moves.some(m => m.from) && adoptMoverCron){
      const k = await postJSON("/api/schedules", {action: "save", name: "Array mover", cron: adoptMoverCron, node: n.id, on: true, system: {apply: "storage-array", config: {array: "mover"}}});
      sched = k.error ? `; the mover's schedule was not made (${k.error}): make it on the Storage page` : `; the mover runs ${String(k.schedule?.words || "on its schedule").toLowerCase()}`;
    }
    notify(j.error || (dry ? "checking the takeover: its job says each step, changing nothing" : `taking the array over: the first sync builds the parity, its progress on the Storage page${sched}`)
           + (j.error || typeof queued !== "function" ? "" : queued(j)), !!j.error || /not made/.test(sched));
    await loadNodes();
  }));
  root.querySelectorAll("[data-adoptfolders]").forEach(b => b.onclick = () => pressing(b, async () => {
    const n = ownMachine(), names = [...root.querySelectorAll("[data-adoptfolder]:checked")].map(c => c.dataset.adoptfolder);
    if (!n) return;
    if (!names.length) { notify("tick the folders to serve first", true); return; }
    const rows = names.map(name => ({name, path: `/mnt/user/${name}`,
      smb: {on: true, guest: true, ro: false, tm: false, users: [], readers: []}, nfs: {on: false, ro: false, clients: []}}));
    await sayPost(b, "Serving", "/api/v1/nodes", {action: "storage-share", id: n.id, share: "set-many", shares: rows},
      machineSaid(j => `serving ${rows.length - (j.skipped || []).length} folder${rows.length === 1 ? "" : "s"}${(j.skipped || []).length ? `; not ${j.skipped.map(x => `${x.name} (${x.why})`).join(", ")}` : ""}`),
      () => loadNodes());
  }));
  root.querySelectorAll("[data-adoptshares]").forEach(b => b.onclick = () => pressing(b, async () => {
    const n = ownMachine(), rows = state?.firstboot?.shares?.rows || [];
    if (!n || !rows.length) return;
    await sayPost(b, "Serving", "/api/v1/nodes", {action: "storage-share", id: n.id, share: "set-many", shares: rows},
      machineSaid(j => `serving ${rows.length - (j.skipped || []).length} shares${(j.skipped || []).length ? `; not ${j.skipped.map(x => `${x.name} (${x.why})`).join(", ")}` : ""}`),
      () => loadNodes());
  }));
  root.querySelectorAll('input[name="adoptMode"]').forEach(r => r.onchange = () => { adoptWritable = r.value === "rw"; });
  root.querySelectorAll("[data-adopt]").forEach(b => b.onclick = () => pressing(b, async () => {
    const act = b.dataset.adopt, n = ownMachine();
    if (!n) return;
    if (act === "release" && !await askYes("Unmount every adopted disk and pool and forget them?\n\nEach disk is left as it is. Containers and VMs using them stop finding their files.",
        {title: "Release the disks?", verb: "Release", danger: true})) return;
    if (act === "adopt" && adoptWritable && !await askYes("Adopt the data disks writable?\n\nA file written to one is a write the old system's parity did not see: going back to it then takes a parity sync, which leaves its array unprotected until it ends.",
        {title: "Writable?", verb: "Adopt writable"})) return;
    // A planned data disk not on this machine (replaced, or dead) no longer
    // holds the rest back: read only, the others adopt and its files
    // are missing from the merged tree until it is found; writable waits
    // for every disk, since the parity covers them all.
    const plan = state?.firstboot?.adopt?.want || {};
    const gone = act === "release" ? [] : (plan.data || []).filter(x => !adoptFound(n, x.id));
    if (gone.length && adoptWritable && act !== "dry"){
      notify(`${gone.map(x => x.slot).join(", ")} ${gone.length === 1 ? "is" : "are"} not on this machine: adopt read only until ${gone.length === 1 ? "it is" : "they are"} found, or rebuild on the old system`, true);
      return;
    }
    if (gone.length && act === "adopt" && !await askYes(`Adopt without ${gone.map(x => x.slot).join(", ")}?\n\n${gone.length === 1 ? "It is" : "They are"} not on this machine. The other disks are adopted read only, and the files on the missing ${gone.length === 1 ? "disk" : "disks"} are not in the merged shares until ${gone.length === 1 ? "it is" : "they are"} found; nothing is written to any disk.`,
        {title: "Adopt the rest?", verb: "Adopt the rest"})) return;
    const want = act === "release" ? undefined : {...plan, data: (plan.data || []).filter(x => !gone.includes(x)), writable: adoptWritable};
    // Each is a job on the machine: its toast follows it to its end, and
    // the section is drawn again then. Check's lines land in the section,
    // above the presses, where it was asked.
    busy(b, act === "dry" ? "Checking" : act === "adopt" ? "Adopting" : "Releasing");
    const j = await postJSON("/api/v1/nodes", {action: "storage-adopt", id: n.id, adopt: act, ...(want ? {want} : {})});
    if (j.error){ notify(j.error, true); return; }
    adoptChecked = act === "dry" ? {running: true} : null;
    notifyJob(j.job, act === "dry" ? "Checking the old system's disks" : act === "adopt" ? "Adopting the old system's disks" : "Releasing the old system's disks",
      async d => {
        if (act === "dry"){
          const full = await getJSON(`/api/v1/jobs?id=${encodeURIComponent(j.job)}`);
          adoptChecked = {state: d.state, log: full.log || ""};
        }
        await loadNodes();
        // Drawn again whether or not the read moved anything: what Check
        // said is the page's own, on Nodes and on Storage alike.
        readMoved("nodes"); readMoved("storage"); drawPanes();
      });
    await loadNodes();
    readMoved("nodes"); readMoved("storage"); drawPanes();
  }));
}

function wireHeld(root){
  root.querySelectorAll("[data-heldstart]").forEach(b => b.onclick = () => pressing(b, async () => {
    busy(b, "Starting");
    const check = !!root.querySelector("#heldVerify")?.checked;
    const j = await postJSON("/api/v1/nodes", {action: "start-held"});
    let v = null;
    if (!j.error && check){
      const n = ownMachine();
      v = await postJSON("/api/v1/nodes", {action: "storage-array", id: n?.id, array: "verify", correct: false});
    }
    notify(j.error || `started: sessions run again${v ? v.error ? `; the parity check did not start: ${v.error}` : "; the parity check runs now, its result on the bell" : ""}`, !!(j.error || v?.error));
    await refresh();
  }));
  wireHoldNext(root);
  wireStick(root);
  wireAdopt(root);
  wireAdoptApps(root);
  wireMachineConsole(root);
}
