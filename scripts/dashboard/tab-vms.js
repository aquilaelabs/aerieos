"use strict";
// ---- the VMs page ----------------------------------------------------
// A project's VMs, on the nodes whose VM host feature is installed: the
// Containers page's pieces (a card per project with its heading in the
// project's color, a row per VM with its state as a pill, the action bar and
// ⋯), so the two read as one manager. Everything it
// shows is /api/vms: the records, the node's census laid over them.

let vmsData = null;             // the last /api/vms answer, null before the first
let vmsErr = "";
let vmsSearch = "";
let vmsNode = "";               // the node the page is about: the Containers group's, picked in its header
let vmsChip = "";               // the project chip pressed, "" for All (a view, never saved)
// Cards or a list, as Containers has them: the same card either way, whole
// as a row or behind one line that opens into it. This browser's choice.
let vmView = (() => { try{ return localStorage.getItem("bb.vmview") === "list" ? "list" : "cards"; }catch(e){ return "cards"; } })();
const VM_COLS = [{label: "VM"}, {label: "State", w: "8.5rem"}, {label: "Node", w: "minmax(0,.7fr)"},
                 {label: "System", w: "minmax(0,.8fr)"}, {label: "Address", w: "minmax(0,.9fr)"}];
// When this page asked each VM (PROJECT/NAME) to shut down: a system that
// ignores the request stays up with its job a success, and the row says so
// rather than leaving Stop looking broken.
const vmStopAsked = {};

// On `node` where an opener names one (a notebook whose VMs are there):
// the page is that node's, and the group's picker follows it.
function openVmsTab(node = ""){
  if (node && node !== vmsNode) vmsNode = node;
  openTab({kind: "vms", arg: "__vms", label: "VMs"});
}

function loadVms(){
  return readKept("vms", "/api/vms", {
    err: said => { vmsErr = said; },
    keep: () => { vmsData = vmsData || {vms: [], images: [], hosts: [], can: {}}; },
    land: j => { vmsData = j; },
    after: () => { vmReapConsoles(); if (shown("vms")) drawPanes(); },
  });
}
// A console tab is the account's and outlives the page, so one whose VM was
// removed while no page watched it stayed in the dock onto nothing:
// dropped once the records are read and the VM is not among them.
const vmConsoleTab = t => t.kind === "term" && /^(vm|screen):/.test(String(t.arg));
// ...and read once for a page that opens with one, since the first poll's
// tokens fire nothing.
let vmsAskedForConsoles = false;
function vmConsolesChecked(){
  if (vmsData || vmsAskedForConsoles || !tabs.some(vmConsoleTab)) return;
  vmsAskedForConsoles = true;
  loadVms();
}
function vmReapConsoles(){
  if (!vmsData || vmsErr) return;
  const have = new Set((vmsData.vms || []).map(v => `${v.project}:${v.name}`));
  tabs.filter(t => vmConsoleTab(t) && !have.has(String(t.arg).replace(/^(vm|screen):/, ""))).map(t => t.id).forEach(dropTab);
}

// What a VM's state says, in its level's tone.
function vmPill(v){
  // What was asked of it and is not so yet (vms.doing) is said first: the
  // press's own word, from the press, until its node reports the rest.
  const st = v.doing || v.state || "unknown";
  const tone = {running: "ok", made: "ok", failed: "bad", crashed: "bad", missing: "warn",
                making: "note", removing: "note", stopping: "note", starting: "note", restarting: "note"}[st] || "";
  const word = {made: "starting", making: "being made", removing: "being removed", missing: "not on its node"}[st] || st;
  return `<span class="pill stat dmpill${tone ? " " + tone : ""}${st === "running" ? " live" : ""}">${esc(word)}</span>`;
}

const vmMay = p => (vmsData?.can || {})[p] === "write";

function vmRow(v){
  const may = vmMay(v.project);
  const busy = ["making", "removing"].includes(v.state);
  const up = v.state === "running";
  // Starting, stopping or restarting at a person's word: Start, Stop and
  // Restart are drawn dead until it is so; Force stop is not, since it is
  // what ends a guest that does not answer.
  const going = v.doing ? " disabled" : "";
  const disks = [v.disk_gb, ...(v.disks || [])];
  const size = `${v.vcpus} vCPU · ${v.mem_mb >= 1024 ? `${+(v.mem_mb / 1024).toFixed(1)} GB` : `${v.mem_mb} MB`} · ${
    disks.length > 1 ? `disks of ${disks.join(", ")} GB` : `${v.disk_gb} GB disk`}`;
  const origin = [esc(v.os_name || v.os || ""), esc(v.node_name || ""), esc(size)].filter(Boolean).join(`<span class="sep"></span>`);
  // From an installer: its ISO in the drive until ejected, and no
  // account of AerieOS's to ssh in as.
  const reach = up && v.iso ? `installing from ${esc(v.iso)}: its Screen shows the installer`
    : up && v.ip && v.os !== "installer" ? `ssh ${esc(v.user || "builder")}@${esc(v.ip)}`
    : up && v.ip ? `at ${esc(v.ip)}`
    // On the LAN its address is the LAN's DHCP's, which only QEMU's
    // guest agent inside it tells the node.
    : up && v.hw?.net === "lan" && !v.node_id ? "on the LAN: its address shows once QEMU's guest agent runs inside it"
    : up ? "taking its address" : "";
  // What its guest agent says of it
  // (like VMware Tools): its own name, system and kernel, who is signed in,
  // and its addresses when it has more than the one the reach line says.
  const g = up ? v.guest || {} : {};
  const more = (g.ips || []).filter(ip => ip !== v.ip);
  const inside = [g.hostname, g.os, g.kernel && `kernel ${g.kernel}`, g.users ? `${g.users} signed in` : "",
                  more.length ? `also at ${more.join(", ")}` : ""].filter(Boolean).map(esc).join(`<span class="sep"></span>`);
  // Made a node (step 14): its row on the Nodes page.
  const asNode = v.node_id ? `<div class="sub dmorigin">a node too: ${pageLink("nodes", "on the Nodes page", `#/machines/nodes/${encodeURIComponent(v.node_id)}`)}</div>` : "";
  const snaps = v.snapshots || [];
  // Who else is on it now: a Screen is shared, one
  // keyboard among them; a Console is one person's at a time.
  const me = vmsData?.me || "";
  const who = list => list.map(w => w.uid && w.uid === me ? "you" : w.name);
  const onScreen = who(v.on?.screen || []), onConsole = who(v.on?.console || []);
  const others = [...onScreen, ...onConsole].some(w => w !== "you");
  const onLine = onScreen.length || onConsole.length ? `<div class="sub dmstate${others ? " warn" : ""}">${[
      onScreen.length ? `${esc(andList(onScreen))} ${onScreen.length > 1 || onScreen[0] === "you" ? "are" : "is"} on its Screen, sharing one keyboard` : "",
      onConsole.length ? `${esc(andList(onConsole))} ${onConsole[0] === "you" ? "have" : "has"} its Console` : ""].filter(Boolean).join("; ")}</div>` : "";
  // Asked to shut down here a while ago and still up: its system did not take
  // the power button, which Force stop pulls the plug on.
  const asked = vmStopAsked[`${v.project}/${v.name}`];
  if (asked && !up) delete vmStopAsked[`${v.project}/${v.name}`];
  const ignored = asked && up && Date.now() - asked > 45000
    ? `<div class="sub dmstate warn">asked to shut down ${Math.max(1, Math.round((Date.now() - asked) / 60000))} min ago and still running: its system may not answer the power button, and Force stop under More ends it at once</div>` : "";
  // Being made or removed, it takes nothing else (vms.act refuses it): its
  // presses are drawn dead and the row says why, never left out, so the
  // bar does not change shape under the person.
  const held = busy ? " disabled" : "";
  const waitLine = v.state === "making" ? `<div class="sub dim vmwait">Its presses wait until it is made.</div>`
    : v.state === "removing" ? `<div class="sub dim vmwait">It is being removed: nothing else runs on it.</div>` : "";
  const acts = !may ? "" : `
    ${!up && v.state !== "failed" ? `<button type="button" class="primary" data-vm="start"${held || going}>Start</button>` : ""}
    ${up && v.screen ? `<button type="button" data-vmscreen title="its screen, keyboard and mouse, in the dock">Screen</button>` : ""}
    ${up && v.os !== "installer" ? `<button type="button" data-vmcon title="its serial console, in the dock">Console</button>` : ""}
    ${up ? `<button type="button" data-vm="stop"${going} title="ask it to shut down, as its power button would">Stop</button>` : ""}
    ${actMore([
      up ? `<button type="button" data-vm="restart"${going}>Restart</button>` : "",
      up ? `<button type="button" data-vm="stop" data-force="1" title="pull the plug: it stops at once, unsaved work in it lost">Force stop</button>` : "",
      v.state !== "failed" ? `<button type="button" data-vm="snapshot"${held} title="its state saved under a name; a running VM's memory too">Snapshot…</button>` : "",
      v.iso ? `<button type="button" data-vm="eject"${held} title="take ${esc(v.iso)} out of its drive, so it boots from its disk">Eject ISO</button>` : "",
      v.state === "stopped" ? `<button type="button" data-vm="disk-grow" title="make one of its disks larger; it never shrinks">Grow disk…</button>` : "",
      v.state === "stopped" && (v.disks || []).length < 3 ? `<button type="button" data-vm="disk-add" title="another disk, there at its next start">Add disk…</button>` : "",
      v.state !== "making" && v.state !== "removing" ? `<button type="button" data-vmhw title="whether it starts with its host, and its CPU threads, memory ceiling, network, shared folder and devices">Settings…</button>` : "",
      `<button type="button" class="danger" data-vm="remove"${v.state === "removing" ? " disabled" : ""}
        title="destroy it, with its disk and its snapshots">Remove</button>`])}`;
  const inner = `
    <div class="grow">
      <div class="dmhead">
        <div class="dmid">
          <div class="name">${esc(v.name)}${vmPill(v)}</div>
          ${origin ? `<div class="sub data dmorigin">${origin}</div>` : ""}
          ${reach ? `<div class="sub dmstate${v.ip ? " ok" : ""}">${reach}</div>` : ""}
          ${inside ? `<div class="sub data dmorigin vmguest">${inside}</div>` : ""}
          ${asNode}
          ${vmHwLine(v)}
          ${onLine}${ignored}${may ? waitLine : ""}
          ${v.autostart ? `<div class="sub dim vmauto">starts with its host</div>` : ""}
          ${v.error ? `<div class="sub dmstate bad">${esc(v.error)}</div>` : ""}
        </div>
        <div class="actbar dmacts">${acts}</div>
      </div>
      ${snaps.length ? `<div class="vmsnaps"><span class="vmsnaplbl">Snapshots</span>${snaps.map(s => `<div class="vmsnap"><code>${esc(s)}</code>${may && !busy ? `
        <button type="button" data-vm="revert" data-snap="${esc(s)}" title="back to ${esc(s)}: what changed since is lost">Revert</button>
        <button type="button" class="danger" data-vm="snapshot-rm" data-snap="${esc(s)}" title="delete this snapshot">Delete</button>` : ""}</div>`).join("")}</div>` : ""}
    </div>`;
  if (vmView !== "list") return `<div class="row stack2" data-vm-key="${esc(v.key)}">${inner}</div>`;
  return `<details class="row stack2 dmline" data-vm-key="${esc(v.key)}"${sectAttr(`vms:line:${v.key}`)}>
    ${tblLine(VM_COLS, [`<span class="name">${esc(v.name)}</span>`, vmPill(v), esc(v.node_name || ""),
                        esc(v.os_name || v.os || ""), up && v.ip ? esc(v.ip) : ""], "summary", "dmsum")}
    <div class="dmbody">${inner}</div></details>`;
}

// Domains on a node's libvirt that AerieOS did not make:
// an administrator reads them by name, state and size, and nothing on the
// page acts on one; libvirt's own tools do, on the machine.
function vmOthersHtml(rows){
  const size = v => [v.vcpus ? `${v.vcpus} vCPU` : "", v.mem_mb ? (v.mem_mb >= 1024 ? `${+(v.mem_mb / 1024).toFixed(1)} GB` : `${v.mem_mb} MB`) : ""].filter(Boolean).join(" · ");
  // Clone into a space: its disks copied, the original left
  // as it is; offered once it is shut off, its reason on the row otherwise.
  const off = v => ["stopped", "shut off", "crashed"].includes(v.state);
  return `<section class="dmcard vmothers"><div class="field dmgroup"><b>Not AerieOS's</b><span class="sub"> · on a node's libvirt, made outside AerieOS: read here; Clone makes a copy one of a space's, the original left as it is</span></div>
    <div class="rows">${rows.map(v => `<div class="row stack2 vmother" data-vmother="${esc(v.node)}/${esc(v.name)}"><div class="grow"><div class="dmhead"><div class="dmid">
      <div class="name">${esc(v.name)}<span class="pill${v.state === "running" ? " ok" : ""}">${esc(v.state || "unknown")}</span></div>
      <div class="sub dmorigin">${[esc(v.node_name || ""), esc(size(v)), off(v) ? "" : "shut it down to clone it"].filter(Boolean).join(`<span class="sep"></span>`)}</div>
    </div><span class="acts"><button type="button" data-vmclone="${esc(v.node)}" data-vmfrom="${esc(v.name)}"${off(v) ? "" : " disabled"}>Clone into a space…</button></span></div></div></div>`).join("")}</div></section>`;
}
// Ask which space and under what name, then queue the clone.
async function vmCloneAsk(nodeId, from){
  const spaces = (state?.projects || []).filter(p => !p.locked).map(p => ({label: projLabel(p.name), value: p.name}));
  const choices = [{label: "This machine's own", value: "machine"}, ...spaces].slice(0, 10);
  const a = await ask({title: `Clone ${from} into a space?`, text: `Each of its disks is copied into the node's VM folder, the original untouched and still defined, so you can try the copy before removing it. The copy keeps its vCPUs, memory, firmware, MAC address and passthrough: run one of the two at a time.\n\nThe copy's name, then the space it goes to.`,
                       choices, field: {value: from.toLowerCase().replace(/[^a-z0-9-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 31) || "vm", label: "Name"}});
  if (!a) return;
  const j = await postJSON("/api/vms", {action: "clone", project: a.value, node: nodeId, from, name: String(a.text || "").trim()});
  notify(j.error || `cloning ${from}: its disks are copied on the node, then it is on the VMs page under ${a.value === "machine" ? "This machine's own" : projLabel(a.value)}`, !!j.error);
  if (!j.error) loadVms();
}

// A VM whose repository is gone is in no project,
// grouped and chipped as No project.
// ...and the machine's own: the NAS's apps and desktops, no
// project's, grouped and chipped as such.
// A VM is kept by its repository and stands in the group of the space that
// repository is in, never a repository's own, as a
// container does (dmSpaceOf); every one in no space is one group.
const vmKey = v => v.project === "machine" ? "machine" : (vmsData?.unowned || []).includes(v.project) ? "none" : dmSpaceOf(v.project);
const vmOwner = k => k === "machine" ? "This machine's own" : k === "none" ? "No space" : dmSpaceLabel(k);
function vmGroupsHtml(rows){
  const byName = (a, b) => a.localeCompare(b, undefined, {sensitivity: "base"});
  const keys = [...new Set(rows.map(vmKey))].sort((a, b) => byName(vmOwner(a), vmOwner(b)));
  const group = k => {
    const html = rows.filter(v => vmKey(v) === k).sort((a, b) => byName(a.name, b.name)).map(vmRow).join("");
    return vmView === "list" ? tblWrap(VM_COLS, html, "dmtbl") : html;
  };
  return keys.map(k => `<section class="dmcard"><div class="field dmgroup" data-style="--gc:${colorTone(projectColor(k)) || "var(--accent)"}"><b>${
      esc(vmOwner(k))}</b></div>${group(k)}</section>`).join("");
}

// Cards or a list, this browser's choice: the page's and a notebook's VMs
// view's, which keep the one choice between them, as Containers' do.
function vmViewSeg(dead = ""){
  return viewSeg("vmview", vmView, "each VM as a card", "one line per VM, opening into its card", dead);
}
// The press on it, then `redraw`; kept for the next open.
function vmViewWire(el, redraw){
  el.querySelectorAll("[data-vmview]").forEach(b => b.onclick = () => {
    vmView = b.dataset.vmview === "list" ? "list" : "cards";
    try{ localStorage.setItem("bb.vmview", vmView); }catch(e){ /* private mode */ }
    redraw();
  });
}

// The bar, as Containers' is: the search, Cards and List, and New VM. The
// node is the group's, picked in the header over the page, never here.
function vmBar(ghost){
  const dead = ghost ? " disabled" : "";
  const any = !ghost && Object.values(vmsData?.can || {}).includes("write");
  // The gear is the node's and New VM a space's: either may be there alone.
  const gear = featureOff("vms") ? "" : vmHostGear(ghost);
  const add = (any || ghost) && !featureOff("vms");
  return `<div class="field docbarrow dmpick"><input${ghost ? "" : ` id="vmSearch"`} type="search"
      placeholder="name, OS or space" data-ph-short="search" autocomplete="off" aria-label="narrow the VMs: name, OS or space" value="${esc(vmsSearch)}"${dead}><span class="sp"></span>
      ${vmViewSeg(dead)}${
      add || gear ? `<span class="actbar">${gear}${add ? `<button type="button"${ghost ? "" : ` id="bVmNew"`} class="primary"${
        dead || !(vmsData?.hosts || []).length ? " disabled" : ""}>${barSaid("New VM", "New")}</button>` : ""}</span>` : ""}</div>`;
}

// The status line in the page's head, as Containers has it: how many run of
// how many, the projects they are under, and any that failed or are not on
// their node, in their tone.
function vmTiles(vms, projects){
  const running = vms.filter(v => v.state === "running").length;
  const broke = vms.filter(v => ["failed", "crashed", "missing"].includes(v.state)).length;
  return pageHead({line: [
    {label: "running", value: running, sub: `of ${vms.length}${matchMedia("(max-width:440px)").matches ? "" : ` VM${vms.length === 1 ? "" : "s"}`}`,
     tone: vms.length && !running ? "warn" : ""},
    {label: projects === 1 ? "space" : "spaces", value: projects},
    (n => ({label: n === 1 ? "snapshot" : "snapshots", value: n}))(vms.reduce((n, v) => n + (v.snapshots || []).length, 0)),
    {label: broke === 1 ? "needs a look" : "need a look", value: broke, tone: "bad", omit: !broke,
     title: "failed, crashed, or not on its node"},
  ]});
}
// A chip per space with a VM here (the chips rule), by name.
function vmChipGroups(vms){
  const keys = [...new Set(vms.map(vmKey))];
  return keys.map(k => ({key: k, label: vmOwner(k), count: vms.filter(v => vmKey(v) === k).length}))
    .sort((a, b) => a.label.localeCompare(b.label, undefined, {sensitivity: "base"}));
}

function renderVmsInto(i){
  const el = $("doc" + i);
  if (!el) return;
  el.classList.add("flush");
  if (!vmsData){
    drawHTML(el, `<div class="doctab vmtab">${skTpl(`${vmBar(true)}${pageHead({line: [{label: "running", value: GHOST, sub: GHOST},
        {label: "spaces", value: GHOST}, {label: "snapshots", value: GHOST}]})}
      <section class="dmcard"><div class="field dmgroup"><b>${skv(8)}</b></div>${skRows(2)}</section>`)}</div>`);
    loadVms();
    return;
  }
  const q = vmsSearch.trim().toLowerCase();
  // The header's node is the page's: everything under the bar is that
  // node's, the tiles and the chips counting what it hosts; a chip and the
  // search narrow the rows. With no node picked yet (none enrolled, the
  // list not read) nothing is narrowed.
  // A VM whose record names no node is shown whichever is picked: it is on
  // none, and a page a node at a time would otherwise never list it.
  const onNode = (vmsData.vms || []).filter(v => !vmsNode || !v.node || v.node === vmsNode);
  const chips = vmChipGroups(onNode);
  if (vmsChip && !chips.some(c => c.key === vmsChip)) vmsChip = "";
  const rows = onNode.filter(v => !vmsChip || vmKey(v) === vmsChip).filter(v => !q || [v.name, v.os, v.os_name, v.node_name, projLabel(v.project), vmOwner(vmKey(v)), v.ip]
    .some(s => String(s || "").toLowerCase().includes(q)));
  const hosts = vmsData.hosts || [];
  // Switched off on this install (FEATURES_OFF=vms): said where the list
  // would be, and New VM goes with it.
  const off = featureOff("vms");
  const empty = off ? `<div class="field">${deadWhy(off)}</div>`
    : vmsErr ? `<div class="hint bad">${esc(vmsErr)}</div>`
    : !hosts.length ? `<div class="empty vmnone">No node has VM host yet: its Features section on the ${pageLink("nodes", "Nodes page")} installs it, where the machine has /dev/kvm.</div>`
    // The node picked has none, and another does: said as the sub-tab says
    // it, with the one thing that makes it available here.
    : vmsNode && !hosts.some(h => h.id === vmsNode) ? `<div class="empty vmnone vmnohost">VM host is not installed on this node: its Features section on the ${
        pageLink("nodes", "Nodes page", `#/machines/nodes/${encodeURIComponent(vmsNode)}`)} installs it, where the machine has /dev/kvm. ${
        esc(hosts.map(h => h.name).join(", "))} ${hosts.length === 1 ? "has" : "have"} it.</div>`
    : vmsNode && !onNode.length && (vmsData.vms || []).length ? `<div class="empty vmnone">No VM on this node yet. ${Object.values(vmsData.can || {}).includes("write")
        ? "Press <b>New VM</b>, or ask the agent in a session for one: <code>aerie vm add NAME --os debian</code>."
        : "A space's sessions make them with <code>aerie vm add</code> where its settings allow it."}</div>`
    : !(vmsData.vms || []).length ? `<div class="empty vmnone">No VM yet. ${Object.values(vmsData.can || {}).includes("write")
        ? "Press <b>New VM</b>, or ask the agent in a session for one: <code>aerie vm add NAME --os debian</code>."
        : "A space's sessions make them with <code>aerie vm add</code> where its settings allow it."}</div>`
    : !rows.length ? `<div class="empty">No VM matches “${esc(vmsSearch)}”.</div>` : "";
  const head = off || vmsErr || !onNode.length ? "" : vmTiles(onNode, chips.length) + chipBar(chips, vmsChip, "data-vmchip");
  // Written only when it says something new, and then patched into what is
  // there, as the Containers page is: a read bringing the same VMs
  // leaves the page alone, and one bringing news keeps the search box being
  // typed in, its caret, and a fold or a menu that is open.
  // The domains a node's libvirt has that AerieOS did not make:
  // read here by an administrator, under the node picked, with no
  // button on them; not counted in the tiles or the chips, which are
  // AerieOS's own VMs.
  const others = off ? [] : (vmsData.others || []).filter(v => !vmsNode || v.node === vmsNode)
    .filter(v => !q || [v.name, v.node_name].some(x => String(x || "").toLowerCase().includes(q)));
  const html = `<div class="doctab vmtab">${vmBar(false)}${head}${empty || vmGroupsHtml(rows)}${others.length ? vmOthersHtml(others) : ""}</div>`;
  // Rows the redraw puts elsewhere (one arriving on top, one whose state
  // sorts it anew) slide there, and a new one fades in (reflow).
  if (!reflow(el, "[data-vm-key]", e => e.dataset.vmKey, () => patch(el, html)) && el.querySelector(":scope > .vmtab")) return;
  wireVms(el);
}

// ---- VM host's settings ----------------------------------------------
// What VM host on the node picked lets its VMs do, on the VMs page and
// not on the node's Features row, which installs and removes it: a feature's
// settings are on its own page, and a node without VM host has none to show.
// For whoever may change that node, as the controller holds it. Behind the page's gear (pageGear), beside Cards and
// List: the tick stages, Apply writes it, and the card shut without Apply
// drops it (vmHostLan keeps a tick not yet applied through a repaint).
const vmHostLan = {};
function vmHostGear(ghost){
  const h = ghost ? null : (vmsData?.hosts || []).find(x => x.id === vmsNode);
  if (!h?.may) return "";
  const staged = h.id in vmHostLan;
  const on = staged ? vmHostLan[h.id] : !!h.lan;
  return pageGear("vmhost", {title: `VM host on ${h.name}`, staged,
    body: `<label class="ndcap" data-vmhost="${esc(h.id)}"><input type="checkbox" data-vmhostlan${on ? " checked" : ""}> Its VMs may reach this machine's LAN too</label>
      <div class="hint">Off, they reach the internet, the controller and their own space's network.</div>`});
}
function wireVmHost(el){
  const box = el.querySelector("[data-vmhost]");
  if (!box) return;
  const id = box.dataset.vmhost;
  const saved = () => !!(vmsData?.hosts || []).find(h => h.id === id)?.lan;
  const tick = box.querySelector("[data-vmhostlan]");
  const ok = () => el.querySelector('[data-pgear="vmhost"] [data-pgapply]');
  tick.onchange = () => {
    if (tick.checked === saved()) delete vmHostLan[id]; else vmHostLan[id] = tick.checked;
    ok().disabled = !(id in vmHostLan);
  };
  wirePageGear(el, "vmhost", {
    drop: () => { delete vmHostLan[id]; tick.checked = saved(); const b = ok(); if (b) b.disabled = true; },
    // A refusal says why and leaves the tick staged, the card open.
    apply: async b => {
      if (!(id in vmHostLan)) return false;
      const on = vmHostLan[id];
      busy(b, "Applying");
      const j = await postJSON("/api/v1/nodes", {action: "vm-lan", id, on});
      unbusy(b);
      if (j.error){ notify(j.error, true); return false; }
      const h = (vmsData?.hosts || []).find(x => x.id === id);
      if (h) h.lan = on;
      delete vmHostLan[id];
      notify(on ? "Applied: its VMs may reach this machine's LAN" : "Applied: its VMs are kept off this machine's LAN");
      loadVms();
      return true;
    }});
}

function wireVms(el){
  wireVmHost(el);
  el.querySelectorAll("[data-vmclone]").forEach(b => b.onclick = () => pressing(b, () => vmCloneAsk(b.dataset.vmclone, b.dataset.vmfrom)));
  const s = el.querySelector("#vmSearch");
  // The patch keeps the box, its focus and its caret; a word an input
  // method is still composing is filtered on once it is chosen.
  if (s){
    onTyping(s, () => { vmsSearch = s.value; drawPanes(); });
  }
  el.querySelectorAll("[data-vmchip]").forEach(c => c.onclick = () => chipMove(
    () => el, ".row, .sect", () => { vmsChip = c.dataset.vmchip; drawPanes(); }));
  // Each VM's box tweening to its new size as its drawing fades through,
  // as the Containers page's switch does.
  vmViewWire(el, () => morphThrough(".pane .doc.on .vmtab [data-vm-key]", () => drawPanes(), e => e.dataset.vmKey));
  const nb = el.querySelector("#bVmNew");
  if (nb) nb.onclick = () => openNewVm();
  el.querySelectorAll("[data-vm-key]").forEach(row => {
    const v = (vmsData?.vms || []).find(x => x.key === row.dataset.vmKey);
    if (!v) return;
    row.querySelectorAll("[data-vmcon]").forEach(b => b.onclick = async () => {
      // One person's at a time: somebody else's is
      // refused, but for the project's owner and the administrators, who
      // may take it over, asked first, and the person is told.
      const held = (v.on?.console || []).filter(w => !w.uid || w.uid !== vmsData?.me).map(w => w.name);
      if (held.length){
        if (!vmsData?.take?.[v.project])
          return notify(`${andList(held)} ${held.length > 1 ? "have" : "has"} ${v.name}'s Console open, one person's at a time: its Screen can be shared, or ask them`, true);
        if (!await askYes(`Take ${v.name}'s Console from ${andList(held)}?\n\nA console is one person's at a time: theirs ends, and they are told you took it. Its Screen can be shared instead.`)) return;
        const j = await postJSON("/api/vms", {action: "console-take", project: v.project, name: v.name});
        if (j.error) return notify(j.error, true);
      }
      openTab({kind: "term", arg: `vm:${v.project}:${v.name}`, label: `console ${v.name}`});
    });
    row.querySelectorAll("[data-vmhw]").forEach(b => b.onclick = () => openVmHardware(v));
    row.querySelectorAll("[data-vmscreen]").forEach(b => b.onclick = () =>
      openTab({kind: "term", arg: `screen:${v.project}:${v.name}`, label: `screen ${v.name}`}));
    row.querySelectorAll("[data-vm]").forEach(b => b.onclick = () => pressing(b, async () => {
      const action = b.dataset.vm;
      const body = {action, project: v.project, name: v.name};
      if (action === "remove" && !await askYes(`Remove ${v.name}?\n\nThe VM is destroyed with its disk${
            (v.snapshots || []).length ? ` and its ${v.snapshots.length} snapshot${v.snapshots.length === 1 ? "" : "s"}` : ""}${
            v.node_id ? ", and its node is retired with its credential revoked" : ""}. It cannot be undone.`)) return;
      if (action === "stop" && b.dataset.force && !await askYes(`Force ${v.name} to stop?\n\nIt stops at once, as if unplugged: what it had not saved is lost.`)) return;
      if (action === "revert" && !await askYes(`Revert ${v.name} to ${b.dataset.snap}?\n\nWhat changed in it since that snapshot is lost.`)) return;
      if (action === "snapshot-rm" && !await askYes(`Delete the snapshot ${b.dataset.snap} of ${v.name}?`)) return;
      if (action === "snapshot"){
        const name = await askText(`A snapshot of ${v.name}\n\nIts name: letters, digits, dots and dashes.`,
          {value: "before-" + new Date().toISOString().slice(0, 10), verb: "Take snapshot", label: "Name"});
        if (!name) return;
        body.snapshot = name.trim();
      }
      if (action === "disk-grow"){
        const devs = [..."abcdefgh"].map(c => `vd${c}`).slice(0, 1 + (v.disks || []).length);
        const sizes = [v.disk_gb, ...(v.disks || [])];
        const dev = devs.length > 1 ? await ask({text: `Which disk of ${v.name} grows?`,
          choices: devs.map((d, i) => ({label: `${d}, ${sizes[i]} GB`, value: d}))}) : "vda";
        if (!dev || !devs.includes(dev.trim())) return;
        const gb = await askText(`Grow ${dev.trim()} of ${v.name}\n\nIt is ${sizes[devs.indexOf(dev.trim())]} GB now.`,
          {value: String(sizes[devs.indexOf(dev.trim())] * 2), verb: "Grow", label: "New size, GB"});
        if (!gb) return;
        body.disk = dev.trim(); body.gb = +gb;
      }
      if (action === "disk-add"){
        const gb = await askText(`Add a disk to ${v.name}`, {value: "20", verb: "Add disk", label: "Size, GB"});
        if (!gb) return;
        body.gb = +gb;
      }
      if (b.dataset.snap) body.snapshot = b.dataset.snap;
      if (b.dataset.force) body.force = true;
      busyFor(b, action);
      const j = await sayPost(null, "", "/api/vms", body, `${v.name}: ${action === "snapshot-rm" ? "snapshot delete" : action} queued`);
      if (!j.error && action === "stop" && !body.force) vmStopAsked[`${v.project}/${v.name}`] = Date.now();
      await loadVms();
    }));
  });
}

// ---- New VM, a dialog ----------------------------------------------------
// The Containers page's New's shape: what it is, where, and the one filled
// button; the OS from the catalog, a person's OS (Windows) said as theirs.
function openNewVm(forProject = ""){
  let m = document.getElementById("vmnewmodal");
  if (!m){
    m = document.createElement("div");
    m.id = "vmnewmodal"; m.className = "modal"; m.hidden = true;
    m.setAttribute("role", "dialog"); m.setAttribute("aria-modal", "true");
    document.body.appendChild(m);
    armModal(m);
  }
  const projects = Object.entries(vmsData?.can || {}).filter(([, l]) => l === "write").map(([p]) => p).sort();
  const imgs = (vmsData?.images || []).filter(i => !i.person);
  const hosts = vmsData?.hosts || [];
  // On the node the page is about, where that one hosts VMs.
  const at = hosts.some(h => h.id === vmsNode) ? vmsNode : hosts[0]?.id || "";
  // What a VM is made from: a catalog image, or an installer's ISO
  // already on the picked node, or one to fetch there first.
  const fromOptions = nid => {
    const isos = (hosts.find(h => h.id === nid)?.isos || []);
    return `<optgroup label="Cloud images">${optionList(imgs.map(i => [i.id, i.name]))}</optgroup>
      <optgroup label="Installers on this node">${optionList(isos.map(i => ["iso:" + i.name, `${i.name} (${i.mb} MB)`]))}
        <option value="iso-add">Add an ISO…</option></optgroup>`;
  };
  // One form over the dialog's own foot: what the VM is and where, an ISO to
  // fetch or upload when From asks for one, its size three across, who logs
  // in (a cloud image's), and its firmware (an installer's).
  drawHTML(m, `<div class="box"><h3>New VM</h3>
    <div class="field">${formBox({fields: [
      formField("vmName", "Name", `<input id="vmName" maxlength="31" autocomplete="off" spellcheck="false" placeholder="db">`),
      formField("vmProject", "Belongs to", `<select id="vmProject">${optionList(projects.map(p => [p, p === "machine" ? vmOwner(p) : dmOwnerSaid(p)]), forProject)}</select>`, {help: "a space, whose sessions reach it; or this machine's own, an administrator's alone"}),
      formField("vmNode", "Node", `<select id="vmNode">${optionList(hosts.map(h => [h.id, h.name]), at)}</select>`, {help: "a node with VM host installed"}),
      formField("vmOs", "From", `<select id="vmOs">${fromOptions(at)}</select>`,
        {help: "a publisher's cloud image, checked against its checksums and set up by cloud-init; or an installer's ISO on the node, which you install on the VM's Screen yourself, the way Windows or your own system goes on"}),
      `<div class="fcell fwide" id="vmIsoAdd" hidden><div class="fgrid">${[
        formField("vmIsoUrl", "The ISO's address", `<input id="vmIsoUrl" type="url" spellcheck="false" autocomplete="off" placeholder="https://releases.ubuntu.com/…/ubuntu-26.04-live-server-amd64.iso" data-ph-short="ISO address">`, {help: "an https link to the installer's .iso", wide: true}),
        formField("vmIsoSum", "Its SHA-256", `<input id="vmIsoSum" spellcheck="false" autocomplete="off" maxlength="64" placeholder="64 hex digits">`,
          {help: "from the publisher's SHA256SUMS: the ISO is kept only when it matches", wide: true}),
        `<div class="fcell fwide"><div class="actbar"><button type="button" id="vmIsoGo">Fetch it onto the node</button></div></div>`,
        formField("vmIsoFile", "Or upload one", `<input id="vmIsoFile" type="file" accept=".iso">`,
          {help: "an .iso from this computer, sent through the controller to the node and checked there", wide: true}),
        `<div class="fcell fwide"><div class="actbar"><button type="button" id="vmIsoUp" disabled>Upload it to the node</button></div></div>`].join("")}</div></div>`,
      `<div class="fcell fwide"><div class="fgrid three">${[
        formField("vmCpu", "vCPUs", `<input id="vmCpu" type="number" min="1" max="64" value="2">`),
        formField("vmMem", "Memory, GB", `<input id="vmMem" type="number" min="1" max="256" value="2">`),
        formField("vmDisk", "Disk, GB", `<input id="vmDisk" type="number" min="2" max="4096" value="20">`)].join("")}</div></div>`,
      `<div class="fcell fwide" id="vmCloud"><div class="fgrid">${[
        formField("vmKey", "SSH public key", `<textarea id="vmKey" rows="3" spellcheck="false" autocomplete="off" placeholder="ssh-ed25519 AAAA… you@laptop"></textarea>`,
          {help: "who may log in: yours, as in ~/.ssh/id_ed25519.pub. The account is builder (admin on a VM made a node), with sudo", wide: true}),
        `<div class="fcell fwide"><label class="ndcap"><input type="checkbox" id="vmAgent"> Make it a node: enroll it with an agent at its first boot</label>
          <div class="hint" id="vmAgentHint" hidden>It joins your LAN as its own machine and appears on the Nodes page once it has booted, a node like any other, marked as a VM on its host; removing the VM retires the node and revokes its credential.</div></div>`].join("")}</div></div>`,
      formField("vmFw", "Firmware", `<select id="vmFw">${optionList([["uefi", "UEFI"], ["bios", "BIOS"]], "uefi")}</select>`,
        {help: "UEFI for most current installers (Windows 11 also wants the TPM, under More); BIOS for an older one", hidden: true, attrs: `id="vmFwRow"`})]})}</div>
    <details class="vmmore chev"><summary>More: disks, network, screen password, hardware</summary>
      <div class="field">${formBox({fields: [
        formField("vmDisks", "Further disks, GB", `<input id="vmDisks" spellcheck="false" autocomplete="off" placeholder="none">`,
          {help: "up to seven more, each its own virtio disk (vdb to vdh), comma-separated: 100, 500", wide: true}),
        formField("vmMac", "MAC address", `<input id="vmMac" spellcheck="false" autocomplete="off" placeholder="52:54:00:…">`,
          {help: "kept for good, so a DHCP reservation holds; libvirt picks one when empty"}),
        formField("vmPw", "Screen password", `<input id="vmPw" type="password" maxlength="8" autocomplete="new-password">`,
          {help: "asked when its Screen opens; one to eight characters, VNC's limit"}),
        `<div class="fcell fwide"><label class="ndcap"><input type="checkbox" id="vmAuto"> Starts with its host</label></div>`]})}</div>
      <div id="vmHwBox"></div>
    </details>
    <div class="field" id="vmWhyF" hidden><div class="hint bad" id="vmWhy"></div></div>
    ${dlgFoot(`<button type="button" id="vmCancel">Cancel</button>`, `<button type="button" id="vmGo" class="primary">Make it</button>`)}</div>`);
  m.hidden = false;
  const $m = s => m.querySelector(s);
  // More opens as every fold here does, slid rather than snapped.
  $m(".vmmore > summary").onclick = e => { e.preventDefault(); const d = e.currentTarget.parentElement; slideDetails(d, !foldOpen(d)); };
  // Brought into view when said: at the dialog's foot, under More, it sat
  // behind the footer and a refused press looked like nothing.
  const say = t => { $m("#vmWhy").textContent = t; $m("#vmWhyF").hidden = !t;
    if (t) $m("#vmWhyF").scrollIntoView({block: "nearest"}); };
  const from = () => {
    const v = $m("#vmOs").value;
    $m("#vmIsoAdd").hidden = v !== "iso-add";
    $m("#vmCloud").hidden = v.startsWith("iso");
    $m("#vmFwRow").hidden = !v.startsWith("iso:");
    $m("#vmGo").disabled = v === "iso-add";
  };
  const hwBox = () => {
    const nid = $m("#vmNode").value;
    document.getElementById("vmhwmodal")?.replaceChildren();   // one set of the fields' ids on the page
    drawHTML($m("#vmHwBox"), vmHwFields((vmsData?.hosts || []).find(h => h.id === nid), {}, !!state?.can?.admin));
    vmHwWire($m("#vmHwBox"), nid, $m("#vmProject").value);
  };
  hwBox();
  $m("#vmNode").onchange = () => { drawHTML($m("#vmOs"), fromOptions($m("#vmNode").value)); from(); hwBox(); };
  $m("#vmOs").onchange = from;
  $m("#vmCancel").onclick = () => { m.hidden = true; };
  $m("#vmAgent").onchange = () => slideShow($m("#vmAgentHint"), $m("#vmAgent").checked);
  $m("#vmIsoGo").onclick = () => pressing($m("#vmIsoGo"), async () => {
    busy($m("#vmIsoGo"), "Asking");
    const j = await postJSON("/api/vms", {action: "iso-add", project: $m("#vmProject").value, node: $m("#vmNode").value,
      url: $m("#vmIsoUrl").value.trim(), sha256: $m("#vmIsoSum").value.trim()});
    unbusy($m("#vmIsoGo"), "Fetch it onto the node");
    if (j.error) return say(j.error);
    say("");
    notify(`${j.iso}: downloading onto ${j.node}, then checked; it is offered under From once it is there`);
  });
  $m("#vmIsoFile").onchange = () => { $m("#vmIsoUp").disabled = !$m("#vmIsoFile").files.length; };
  $m("#vmIsoUp").onclick = () => pressing($m("#vmIsoUp"), async () => {
    const f = $m("#vmIsoFile").files[0];
    if (!f) return;
    busy($m("#vmIsoUp"), "Uploading");
    const q = new URLSearchParams({project: $m("#vmProject").value, node: $m("#vmNode").value, name: f.name});
    const j = await postFile("/api/vms-iso-upload?" + q, f, "application/octet-stream");
    unbusy($m("#vmIsoUp"), "Upload it to the node");
    if (j.error) return say(j.error);
    say("");
    notify(`${j.iso}: uploaded; ${j.node} takes it from the controller and checks it, then it is offered under From`);
  });
  $m("#vmGo").onclick = () => pressing($m("#vmGo"), async () => {
    busy($m("#vmGo"), "Making");
    const v = $m("#vmOs").value, iso = v.startsWith("iso:") ? v.slice(4) : "";
    const disks = $m("#vmDisks").value.split(",").map(x => x.trim()).filter(Boolean).map(Number);
    const j = await postJSON("/api/vms", {action: "new", project: $m("#vmProject").value,
      name: $m("#vmName").value.trim(), node: $m("#vmNode").value,
      ...(iso ? {iso, boot: $m("#vmFw").value} : {os: v, keys: $m("#vmKey").value.split("\n").map(s => s.trim()).filter(Boolean),
                                                  node_agent: $m("#vmAgent").checked}),
      vcpus: +$m("#vmCpu").value, mem_mb: Math.round(+$m("#vmMem").value * 1024), disk_gb: +$m("#vmDisk").value,
      ...(disks.length ? {disks} : {}), ...($m("#vmMac").value.trim() ? {mac: $m("#vmMac").value.trim()} : {}),
      ...($m("#vmPw").value ? {console_password: $m("#vmPw").value} : {}),
      hw: vmHwRead($m("#vmHwBox")), autostart: $m("#vmAuto").checked});
    if (j.error){ say(j.error); unbusy($m("#vmGo"), "Make it"); return; }
    m.hidden = true;
    notify(iso ? `${j.key}: starting from ${iso} on ${j.node}; open its Screen to install`
               : `${j.key}: being made on ${j.node}; the image downloads once per node`);
    await loadVms();
  });
  from();
}

// ---- a VM's hardware beyond size -----------------------------------
// One set of fields for New VM's More and the Hardware dialog of a stopped VM:
// CPU threads in their core pairs (as a hypervisor's form draws them), a memory ceiling it
// may balloon to, its network, a TPM, a folder of the project shared in, and
// the host's devices passed through, which only an administrator is shown.
function vmHwLine(v){
  const hw = v.hw || {}, bits = [];
  if ((hw.cpuset || []).length) bits.push(`pinned to threads ${hw.cpuset.join(", ")}`);
  if (hw.mem_max_mb) bits.push(`memory up to ${+(hw.mem_max_mb / 1024).toFixed(1)} GB`);
  if (hw.net === "lan" && !v.node_id) bits.push("on the LAN");
  if (hw.tpm) bits.push("TPM 2.0");
  if (hw.share?.path) bits.push(`sees ${hw.share.path.replace(/^\/workspace\//, "")}${hw.share.ro ? " read-only" : ""} as "${hw.share.tag}"`);
  // The USB devices it was given from its node's page, by name;
  // the rest of what is passed through, counted.
  const usb = v.usb || [];
  if (usb.length) bits.push(`USB: ${usb.map(u => u.name || `${u.vendor.slice(2)}:${u.product.slice(2)}`).join(", ")}`);
  const rest = (hw.devices || []).filter(d => d.type !== "usb" || !usb.some(u => u.vendor === d.vendor && u.product === d.product));
  if (rest.length) bits.push(`${rest.length} device${rest.length > 1 ? "s" : ""} passed through`);
  return bits.length ? `<div class="sub data dmorigin">${esc(bits.join(" · "))}</div>` : "";
}
function vmHwFields(host, hw, admin){
  const pin = new Set(hw?.cpuset || []);
  const cpus = (host?.hw?.cpus || []).map(pair => `<label class="ndcap vmcpu"><input type="checkbox" data-cpus="${pair.join(",")}"${
    pair.every(c => pin.has(c)) ? " checked" : ""}> ${pair.map(c => `cpu ${c}`).join(" / ")}</label>`).join("");
  const sh = hw?.share || {};
  const devs = admin ? [
    ...(host?.hw?.usb || []).map(u => `<label class="ndcap"><input type="checkbox" data-usb="${esc(u.vendor)}:${esc(u.product)}"${
      (hw?.devices || []).some(d => d.type === "usb" && d.vendor === u.vendor && d.product === u.product) ? " checked" : ""}> USB: ${esc(u.name)}</label>`),
    // A display card the host's own driver holds is this machine's:
    // the node's Features section marks it for a VM, which binds
    // it to vfio-pci from the next boot; only then is it offered.
    ...(host?.hw?.pci || []).map(p => { const mine = p.class.startsWith("0x03") && /^(nvidia|nouveau|amdgpu)$/.test(p.driver || "");
      return `<label class="ndcap"><input type="checkbox" data-pci="${esc(p.addr)}"${
      (hw?.devices || []).some(d => d.type === "pci" && d.addr === p.addr) ? " checked" : ""}${host?.hw?.iommu && !mine ? "" : " disabled"}> PCI ${esc(p.addr)} (${
      esc(p.class.startsWith("0x03") ? "display" : p.class.startsWith("0x04") ? "sound" : p.class.startsWith("0x0c03") ? "USB controller" : p.class.startsWith("0x02") ? "network" : "storage")}, ${esc(p.driver || "no driver")}${p.group ? `, group ${esc(p.group)}` : ""})${
      p.class.startsWith("0x0300") ? ` <button type="button" data-vbios="${esc(p.addr)}" title="read this card's vBIOS, which passing a GPU through may need">Dump vBIOS</button>
        <button type="button" data-vbiosgive="${esc(p.addr)}" title="the card maker's .rom, or one from a collection, used instead of a dump">Give a .rom…</button>` : ""}${
      mine ? `<span class="sub dim">this machine's: Features on its node marks it for a VM</span>` : ""}</label>`; })] : [];
  return `<div class="field">${formBox({fields: [
      `<div class="fcell fwide">${lbl("vmHwCpus", "CPU threads", "pin its vCPUs to these host threads, each core's pair together; none ticked leaves the host to schedule it")}
        <div class="fticks" id="vmHwCpus">${cpus || `<span class="sub">the node has not said its CPUs yet</span>`}</div>
        <label class="ndcap"><input type="checkbox" id="vmHwShareCpus"> Share them with another VM pinned there</label></div>`,
      // The network's fields on one line with the hint they share under
      // them, then memory and the shared folder side by side.
      vmNetFields(host, hw, !!hw?.mac),
      formField("vmHwMemMax", "Memory ceiling, GB", `<input id="vmHwMemMax" type="number" min="1" max="256" step="0.5" value="${hw?.mem_max_mb ? +(hw.mem_max_mb / 1024).toFixed(1) : ""}">`, {help: "it starts with its memory and may balloon up to this; empty for none"}),
      formField("vmHwShare", "Shared folder", `<input id="vmHwShare" spellcheck="false" autocomplete="off" placeholder="none" value="${esc(sh.path ? sh.path.replace(/^\/workspace\/[^/]+\/?/, "") || "." : "")}">
        <label class="ndcap"><input type="checkbox" id="vmHwShareRo"${sh.ro ? " checked" : ""}> read-only</label>`,
        {help: "a folder of the space, seen inside the VM by: mount -t virtiofs space /mnt; empty for none, a dot for the whole space"}),
      `<div class="fcell fwide"><label class="ndcap"><input type="checkbox" id="vmHwTpm"${hw?.tpm ? " checked" : ""}${host?.hw?.tpm || hw?.tpm ? "" : " disabled"}> TPM 2.0</label>
        <div class="hint">${host?.hw?.tpm || hw?.tpm ? "An emulated TPM whose state stays with the VM: Windows 11 will not install without one."
        : "This node has no software TPM (swtpm) yet: turning VM host on again under its Features installs it."}</div></div>`,
      `${admin ? `<div class="fcell fwide">${lbl("vmHwDevs", "Devices passed through", "the host's own, given to this VM alone while it runs; a PCI device needs the IOMMU on")}
      <div id="vmHwDevs">${devs.join("") || `<span class="sub">none on this node</span>`}${host?.hw?.iommu ? "" : `<div class="sub warn">The IOMMU is off on this node, so no PCI device can be passed through.</div>`}</div></div>` : ""}`]})}</div>`;
}
// ---- a VM's network: source, model, MAC ----
// The source is its space's own network, the LAN (the host's br0 on AerieOS,
// the card itself elsewhere), any other bridge on the host, or a libvirt
// network, grouped as the old system's form groups them; the model is
// QEMU's; the MAC is kept unless changed, and Regenerate makes a new one.
const VM_NET_MODELS = [["virtio", "virtio"], ["e1000e", "e1000e"], ["e1000", "e1000"], ["rtl8139", "rtl8139"], ["vmxnet3", "vmxnet3"]];
function vmNetOptions(host, cur){
  const opt = (v, l) => `<option value="${esc(v)}"${v === cur ? " selected" : ""}>${esc(l)}</option>`;
  const brs = (host?.hw?.bridges || []).filter(b => b !== "br0");
  const nets = host?.hw?.vnets || [];
  // One the VM has that the host no longer lists stays offered, as it is.
  const extraBr = cur?.startsWith("br:") && !brs.includes(cur.slice(3)) ? [cur.slice(3)] : [];
  const extraNet = cur?.startsWith("net:") && !nets.includes(cur.slice(4)) ? [cur.slice(4)] : [];
  return opt("project", "Its space's network") + opt("lan", "The LAN")
    + (brs.length + extraBr.length ? `<optgroup label="Bridges">${[...brs, ...extraBr].map(b => opt(`br:${b}`, b)).join("")}</optgroup>` : "")
    + (nets.length + extraNet.length ? `<optgroup label="libvirt networks">${[...nets, ...extraNet].map(n => opt(`net:${n}`, n)).join("")}</optgroup>` : "");
}
function vmNewMac(){
  const b = crypto.getRandomValues(new Uint8Array(3));
  return "52:54:00:" + [...b].map(x => x.toString(16).padStart(2, "0")).join(":");
}
function vmNetFields(host, hw, made){
  // New VM has its own MAC address field above, so the MAC is the Hardware
  // dialog's alone, for a VM that has one (said once, never twice).
  // Its cells, for the form that holds them (vmHwFields).
  return formField("vmHwNet", "Network source", `<select id="vmHwNet">${vmNetOptions(host, hw?.net || "project")}</select>`)
    + formField("vmHwModel", "Network model", `<select id="vmHwModel">${optionList(VM_NET_MODELS, hw?.model || "virtio")}</select>`)
    + (made ? formField("vmHwMac", "Network MAC", `<input id="vmHwMac" spellcheck="false" autocomplete="off" value="${esc(hw?.mac || "")}">`)
      + `<div class="fcell fcellbtn"><button type="button" id="vmHwMacNew">Regenerate MAC</button></div>` : "")
    + `<div class="fcell fwide"><div class="hint">Its space's network keeps it to its space; the LAN, a bridge or a libvirt network takes it past that, a person's to pick. virtio is fastest; e1000 or rtl8139 for a guest with no virtio driver.${made ? " The MAC stays unless changed, since a router's reservation knows it." : ""}</div></div>`;
}
function vmHwRead(root){
  const cpus = [...root.querySelectorAll("[data-cpus]:checked")].flatMap(c => c.dataset.cpus.split(",").map(Number));
  const mx = +root.querySelector("#vmHwMemMax")?.value || 0;
  const share = root.querySelector("#vmHwShare")?.value.trim() || "";
  const devices = [...root.querySelectorAll("[data-usb]:checked")].map(c => { const [vendor, product] = c.dataset.usb.split(":"); return {type: "usb", vendor, product}; })
    .concat([...root.querySelectorAll("[data-pci]:checked")].map(c => ({type: "pci", addr: c.dataset.pci})));
  return {cpuset: cpus, share_cpus: !!root.querySelector("#vmHwShareCpus")?.checked, mem_max_mb: Math.round(mx * 1024),
          net: root.querySelector("#vmHwNet")?.value || "project",
          model: root.querySelector("#vmHwModel")?.value || "",
          mac: root.querySelector("#vmHwMac")?.value.trim() || "",
          share: share ? {path: share === "." ? "" : share, ro: !!root.querySelector("#vmHwShareRo")?.checked} : {},
          ...(root.querySelector("#vmHwDevs") ? {devices} : {}),
          ...(root.querySelector("#vmHwTpm") ? {tpm: !!root.querySelector("#vmHwTpm").checked} : {})};
}
function vmHwWire(root, nodeId, project){
  const mb = root.querySelector("#vmHwMacNew");
  if (mb) mb.onclick = e => { e.preventDefault(); root.querySelector("#vmHwMac").value = vmNewMac(); };
  root.querySelectorAll("[data-vbios]").forEach(b => b.onclick = e => { e.preventDefault(); pressing(b, async () => {
    busy(b, "Asking");
    const j = await postJSON("/api/vms", {action: "vbios", project, node: nodeId, addr: b.dataset.vbios});
    unbusy(b, "Dump vBIOS");
    notify(j.error || `reading ${b.dataset.vbios}'s vBIOS on the node; the job says how it went`, !!j.error);
  }); });
  root.querySelectorAll("[data-vbiosgive]").forEach(b => b.onclick = e => {
    e.preventDefault();
    const pick = document.createElement("input");
    pick.type = "file"; pick.accept = ".rom,.bin";
    pick.onchange = () => pressing(b, async () => {
      const f = pick.files[0];
      if (!f) return;
      if (f.size > 2 * 1024 * 1024) return notify("a vBIOS is 2 MB at most", true);
      const bytes = new Uint8Array(await f.arrayBuffer());
      let bin = "";
      for (let i = 0; i < bytes.length; i += 32768) bin += String.fromCharCode(...bytes.subarray(i, i + 32768));
      const j = await postJSON("/api/vms", {action: "vbios", project, node: nodeId, addr: b.dataset.vbiosgive, rom: btoa(bin)});
      notify(j.error || `${f.name}: kept on the node for ${b.dataset.vbiosgive}`, !!j.error);
    });
    pick.click();
  });
}
function openVmHardware(v){
  let m = document.getElementById("vmhwmodal");
  if (!m){
    m = document.createElement("div");
    m.id = "vmhwmodal"; m.className = "modal"; m.hidden = true;
    m.setAttribute("role", "dialog"); m.setAttribute("aria-modal", "true");
    document.body.appendChild(m);
    armModal(m);
  }
  const host = (vmsData?.hosts || []).find(h => h.id === v.node);
  document.getElementById("vmHwBox")?.replaceChildren();   // New VM's, so the fields' ids are this dialog's alone
  // Its settings, one Save for them all: whether it starts with its host,
  // heard at once, and its hardware, which a stopped VM takes at its next
  // start and a running one shows, asleep, until it is shut down.
  const stopped = v.state === "stopped";
  drawHTML(m, `<div class="box"><h3>${esc(v.name)}'s settings</h3>
    ${formBox({fields: [`<div class="fcell fwide"><label class="ndcap"><input type="checkbox" id="vmSetAuto"${v.autostart ? " checked" : ""}> Starts with its host</label>
        <div class="hint">It starts whenever its node boots.</div></div>`]})}
    ${stopped ? "" : `<div class="field"><div class="hint">Its hardware changes once it is shut down.</div></div>`}
    <fieldset class="vmhwset"${stopped ? "" : " disabled"}>${vmHwFields(host, v.hw || {}, !!state?.can?.admin)}</fieldset>
    <div class="field" id="vmHwWhyF" hidden><div class="hint bad" id="vmHwWhy"></div></div>
    ${dlgFoot(`<button type="button" id="vmHwCancel">Cancel</button>`, `<button type="button" id="vmHwGo" class="primary">Save</button>`)}</div>`);
  m.hidden = false;
  vmHwWire(m, v.node, v.project);
  m.querySelector("#vmHwCancel").onclick = () => { m.hidden = true; };
  m.querySelector("#vmHwGo").onclick = () => pressing(m.querySelector("#vmHwGo"), async () => {
    busy(m.querySelector("#vmHwGo"), "Saving");
    const refused = why => { m.querySelector("#vmHwWhy").textContent = why; m.querySelector("#vmHwWhyF").hidden = false;
                             unbusy(m.querySelector("#vmHwGo"), "Save"); };
    const auto = m.querySelector("#vmSetAuto").checked, said = [];
    if (auto !== !!v.autostart){
      const j = await postJSON("/api/vms", {action: "autostart", project: v.project, name: v.name, on: auto});
      if (j.error) return refused(j.error);
      v.autostart = auto;
      said.push(auto ? "it starts with its host" : "it no longer starts with its host");
    }
    if (stopped){
      const j = await postJSON("/api/vms", {action: "hardware", project: v.project, name: v.name, hw: vmHwRead(m)});
      if (j.error) return refused(j.error);
      said.push("its hardware changes on the node, there at its next start");
    }
    m.hidden = true;
    notify(said.length ? `${v.name}: ${said.join("; ")}` : `${v.name}: nothing changed`);
    await loadVms();
  });
}
