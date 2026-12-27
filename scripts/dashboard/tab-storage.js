// The Storage tab: what a node's disks hold, and whose. One node at
// a time, picked in the bar like Toolchains (the node-switcher rule):
// a state row saying when it was measured, its
// filesystems as a meter stack, its stores and Docker's share, then each
// project's folders on it (the synced copy, the build cache, artifacts, a
// dev instance's data, emulators, the accounts' build caches), largest
// first, with every project this account may not see folded into one
// line. The numbers are the agent's hourly walk, said with their age;
// Measure now asks for a fresh one, which the next hello brings.
//
// Chrome from docSurface; the hard rules are uniform.mjs's. Data from
// /api/storage, read when the tab opens and after Measure now; redrawn on
// the nodes revision, since a hello carries a new walk.

"use strict";

let storageList = null;          // last answer, or null before the first
let storageErr = "";
let storageMay = false;          // whether this account may measure now
let storageNode = "";            // the node the tab shows
let storageDisk = "";
const storageAskedNodes = new Set();   // nodes read into the node list for the header            // the disk its chips picked, "" for all

function openStorageTab(node){
  if (node) storageNode = node;
  openTab({kind: "storage", arg: "__storage", label: "Storage"});
}

function loadStorage(){
  return readKept("storage", "/api/storage", {
    err: said => { storageErr = said; },
    keep: () => { storageList = storageList || []; },
    land: j => { storageList = j.nodes || []; storageMay = !!j.may_measure; },
  });
}

// A record forgotten from this page (a backup, a mount, a schedule) goes on
// the press: its "kind:id" is held here and left out
// of each drawing until the read after the answer, and a refusal brings it
// back saying why.
async function storageForget(key, path, body, said, row){
  const j = await goNow("storage:" + key, {rows: [row], redraw: () => { readMoved("storage"); drawPanes(); },
    send: () => postJSON(path, body),
    after: async () => { notify(said); try{ await loadStorage(); }catch(e){ /* the read says its own failure */ } }});
  refresh();
  return j;
}
// What a machine job's press says once it is in: `what`, then how it runs,
// or, with a system job already at work on the node, that it is queued
// behind that one (nodes.system_job_for: queued, never refused) and starts
// once it has ended. Read when the press is made.
function storageJobSaid(n, what, runs){
  const ahead = ndAhead(nodeOf(n.node));
  return ahead ? queuedSaid(what, `${ahead} on the machine`) : `${what}: ${runs}`;
}
// A node's schedules as this page draws them, less any removed on the way.
// After a press: the status read, and the storage read the page draws from
// (the machine's record, with its schedules and backups), so what was saved
// shows at once; refreshed alone, a saved schedule's pill went on saying none.
const storageAgain = () => { refresh(); loadStorage(); };
const storageScheds = n => (n.snapshot_schedules || []).filter(x => !going(`storage:sched:${x.id}`));

// The node the tab opens on: the one it showed last (remembered in this
// browser), else the first in the answer, else nothing.
function storagePick(){
  const have = storageList || [];
  storageNode = keptNode("storage", {have, idOf: n => n.node});
  return have.find(n => n.node === storageNode) || null;
}

// MB as a person reads it: TB above ten million, GB from one (a decimal
// under a hundred), MB below, "?" for unmeasured. One unit per view where
// it can be: the meters said GB while the rows under them said 7737 MB.
const sgb = mb => mb === null || mb === undefined ? "?"
  : mb >= 10485760 ? (mb / 1048576).toFixed(1) + " TB"
  : mb >= 1024 ? (mb / 1024).toFixed(mb >= 102400 ? 0 : 1) + " GB" : Math.round(mb) + " MB";

// Everything AerieOS holds on the node, one item each: the stores, the
// synced copies (their size is the projects' workspace column, summed),
// the accounts' homes and Docker's data root. Each names the filesystem it
// sits on, which is what groups it under a meter below.
function storageHeld(n){
  const items = Object.entries(n.stores || {}).map(([role, st]) => ({
    name: `${role} store`, path: st.path, fs: st.fs || "", slow: !!st.slow, mb: st.slow ? null : (st.used_mb || 0)}));
  if (n.workspace?.path){
    const ws = [...(n.projects || []), n.other || {}].reduce((a, p) => a + (p.workspace || 0), 0);
    items.push({name: "synced copies", path: n.workspace.path, fs: n.workspace.fs || "", mb: ws, note: "per space below"});
  }
  if (n.homes?.path) items.push({name: "the accounts' homes", path: n.homes.path, fs: n.homes.fs || "", mb: n.homes.mb || 0,
                                 note: "their build caches per space below"});
  const dk = n.docker || {};
  if (dk.kinds?.length){
    const total = dk.kinds.reduce((a, k) => a + (k.mb || 0), 0);
    const recl = dk.kinds.reduce((a, k) => a + (k.reclaimable_mb || 0), 0);
    // The one number in Docker's share a person acts on is what a prune
    // would free; the kind-by-kind list (images 3095 MB (7), ...) is the
    // Docker tab's to tell.
    items.push({name: "Docker", path: dk.root || "its data root", fs: dk.fs || "", mb: total,
                note: recl ? `${sgb(recl)} of it reclaimable` : "", prune: recl ? n.node : ""});
  }
  return items;
}

function storageRow(h){
  return `<div class="row"><div class="grow"><div class="name">${esc(h.name)} <span class="dim">· ${esc(h.path)}</span></div>
      <div class="sub">${h.mb === null ? "not measured in time" : sgb(h.mb)}${h.note ? `; ${esc(h.note)}` : ""}${
        // ...and the way to it: the Containers page on this node with its
        // Images and volumes open, where the prunes are.
        h.prune ? `: <a href="#" data-stprune="${esc(h.prune)}">prune on the Containers page</a>` : ""}</div></div></div>`;
}

// What AerieOS could free on a filesystem: its projects'
// phones, its build caches and Docker's reclaimable, where they sit on it.
function storageFreeable(n, fs){
  const on = path => fs.path === path || (path || "").startsWith(fs.path === "/" ? "/" : fs.path + "/");
  const phones = (n.phones || []).filter(p => !p.running).reduce((a, p) => a + (p.mb || 0), 0);
  const builds = (n.projects || []).reduce((a, r) => a + (r.builds || 0), 0);
  const cache = n.stores?.cache && n.stores.cache.fs === fs.path
    ? (n.projects || []).reduce((a, r) => a + (r.cache || 0), 0) : 0;
  const dk = n.docker || {};
  const docker = dk.fs === fs.path ? (dk.kinds || []).reduce((a, k) => a + (k.reclaimable_mb || 0), 0) : 0;
  const home = n.homes?.fs === fs.path || on(n.homes?.path || "");
  // Each named with the page that frees it: this page only measures.
  const parts = [[home ? phones : 0, "phones not running (the Emulator page)"],
                 [(home ? builds : 0) + cache, "build caches (Clear cache on the node's row on the Nodes page)"],
                 [docker, "Docker's reclaimable (the Containers page)"]].filter(([mb]) => mb > 0);
  return parts.length ? `${sgb(parts.reduce((a, [mb]) => a + mb, 0))} of it can be freed: ${
    andList(parts.map(([mb, what]) => `${what.replace(/ \(/, ` ${sgb(mb)} (`)}`))}` : "";
}

// A list of names as a sentence: "cache, artifacts and appdata".
function andList(xs){
  return xs.length <= 1 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`;
}

// One picture per filesystem: its meter, then what AerieOS holds
// on it, largest first, with the stores holding nothing folded into one
// line. A flat list of nine stores under a separate meter stack said 37.8
// TB used above rows adding up to 10 GB, and left the reader to join them.
function storageDisks(n){
  const fss = n.filesystems || [];
  const held = storageHeld(n);
  if (!fss.length) return `<div class="empty">no filesystem measured yet</div>`;
  const block = (fs, mine) => {
    const some = mine.filter(h => h.mb === null || h.mb > 0).sort((a, b) => (b.mb || 0) - (a.mb || 0));
    const none = mine.filter(h => h.mb === 0);
    const ours = some.reduce((a, h) => a + (h.mb || 0), 0);
    const pct = fs.total_mb ? (fs.used_mb || 0) / fs.total_mb * 100 : 0;
    const also = fs.also?.length ? `, also at ${fs.also.join(", ")}` : "";
    // Each filesystem a card of its own:
    // its mount the heading, used of its size the status, then its meter,
    // what of it is AerieOS's and the rows of what that is.
    return docSection("storage", `fs:${fs.path}`, fs.path, `${sgb(fs.used_mb)} of ${sgb(fs.total_mb)}`,
      `<div class="field stdisk"><div class="ndmeters">${
        // "used": the card's heading already names the filesystem.
        meter("used", pct, `${sgb(fs.used_mb)} / ${sgb(fs.total_mb)}`,
              `${fs.source} (${fs.type}${fs.ro ? ", read-only" : ""})${also}`)}</div>${
        mine.length ? `<div class="sub">${ours ? `${sgb(ours)} of it is AerieOS's` : "nothing of it is AerieOS's yet"}</div>` : ""}${
        pct >= 90 && storageFreeable(n, fs) ? `<div class="sub warn">${esc(storageFreeable(n, fs))}.</div>` : ""}</div>${
      some.map(storageRow).join("")}${
      none.length ? `<div class="empty stnone">${esc(andList(none.map(h => h.name)))} hold${none.length === 1 ? "s" : ""} nothing yet.</div>` : ""}`,
      {cls: pct >= 92 ? "bad" : pct >= 80 ? "warn" : "", item: true});
  };
  // The disks are the node's, as many as it has: big chips pick one,
  // where small pills listed them as if they were the page's sections.
  const off = held.filter(h => !fss.some(fs => fs.path === h.fs));
  const keys = [...fss.map(fs => fs.path), ...(off.length ? ["elsewhere"] : [])];
  if (storageDisk && !keys.includes(storageDisk)) storageDisk = "";
  const chips = chipBar([...fss.map(fs => ({key: fs.path, label: fs.path, count: null})),
                         ...(off.length ? [{key: "elsewhere", label: "Elsewhere", count: null}] : [])],
                        storageDisk, "data-stdisk");
  const out = fss.filter(fs => !storageDisk || storageDisk === fs.path).map(fs => block(fs, held.filter(h => h.fs === fs.path)));
  if (off.length && (!storageDisk || storageDisk === "elsewhere"))
    out.push(docSection("storage", "fs:elsewhere", "Elsewhere", "not measured", off.map(storageRow).join(""), {item: true}));
  return chips + out.join("");
}

// The controller's own machine's disks, as its census lists
// them: each by name, model, size, serial, kind and what it holds, with
// SMART's health, temperature and hours where the machine has smartctl;
// the system disk marked. Read before anything is written to one; the
// pools and the shares come next on this page.
function storageMachineDisks(n){
  if (!n.own) return "";
  const disks = n.disks || [];
  const body = !disks.length ? `<div class="empty">No disk reported yet${n.live ? ": the next check-in brings them" : ": it is not answering"}.</div>`
    : (() => {
      const cols = [{label: "Disk"}, {label: "Model"}, {label: "Size", w: "6.5rem"}, {label: "Serial"}, {label: "Health", w: "9rem"}, {label: "Holds"}];
      return tblWrap(cols, disks.map(d => {
        const sm = d.smart || {};
        const health = [sm.health === "failing" ? `<span class="pill bad">failing</span>` : sm.health === "ok" ? `<span class="pill ok">ok</span>` : "",
                        sm.temp_c !== undefined ? `${esc(String(sm.temp_c))} °C` : "", sm.hours !== undefined ? `${Math.round(Number(sm.hours) / 24) || 0} d on` : ""].filter(Boolean).join(" · ") || "<span class=\"dim\">no SMART</span>";
        const holds = d.parts?.length ? d.parts.map(p => `${esc(p.name)}: ${esc(p.holds)}`).join("<br>") : esc(d.holds || "nothing");
        return `<div class="row${sm.health === "failing" ? " bad" : ""}" data-disk="${esc(d.name)}">${tblLine(cols, [
          `<span class="name">${esc(d.name)}</span>${d.system ? ` <span class="tag ndown">system</span>` : ""}${d.removable ? ` <span class="pill">removable</span>` : ""}`,
          esc(d.model || "unnamed"), esc(humanBytes((d.size_mb || 0) * 1048576)), `<code>${esc(d.serial || "none")}</code>`,
          health, `${holds}<div class="sub dim">${esc([d.ssd ? "solid state" : "spinning", d.tran].filter(Boolean).join(" · "))}</div>`])}</div>`;
      }).join(""), "stdisks");
    })();
  const failing = disks.filter(d => d.smart?.health === "failing").length;
  return docSection("storage", "disks", "Disks", disks.length ? `${disks.length}${failing ? `, ${failing} failing` : ""}` : "", body, {cls: failing ? "bad" : ""});
}

// A share's places on an array taken over: where its new files
// land, and what the mover does with them, from what to what; each a pool
// in front of the data disks (the adopted ones, in their order) or the
// array. A select's value for the mover is "FROM>TO", or "" for off.
function movePools(){
  const own = ownMachine();
  return ((own?.reported?.adopted || {}).mounts || []).map(m => String(m.where || "")).filter(w => w && !/^\/mnt\/disk\d+$/.test(w)).map(w => w.split("/").pop());
}
const movePlace = p => p === "array" ? "the array" : p;
function moveLandOpts(pools){ return [...pools.map(p => [p, `the pool ${p}`]), ["array", "the array (its data disks)"]]; }
function moveMoverOpts(pools){
  const all = [...pools, "array"];
  return [["", "Off: files stay where they land"], ...all.flatMap(a => all.filter(b => b !== a).map(b => [`${a}>${b}`, `From ${movePlace(a)} to ${movePlace(b)}`]))];
}
function moveSaid(m){
  return `New files land on ${movePlace(m.land)}; ${m.from ? `the mover takes them from ${movePlace(m.from)} to ${movePlace(m.to)}` : "the mover leaves them"}`;
}
// One share's two selects, ids made from `key`.
function moveFields(key, pools, m){
  return formField(`${key}Land`, "New files land on", `<select id="${key}Land" data-moveland>${optionList(moveLandOpts(pools), m?.land || pools[0] || "array")}</select>`)
    + formField(`${key}Mover`, "The mover", `<select id="${key}Mover" data-movemover>${optionList(moveMoverOpts(pools), m?.from ? `${m.from}>${m.to}` : "")}</select>`);
}
function moveRead(share, land, mover){
  const [from, to] = mover ? mover.split(">") : ["", ""];
  return {share, land, from: from || "", to: to || ""};
}

// The controller's own machine's shares: each as AerieOS's
// own two files say it (the path, SMB with its users or as a guest, NFS
// with its clients), with Remove; and a form for a new one, every press a
// system job the root agent runs, which writes the files whole and tells
// Samba and NFS to read again. The SMB password an account sets is its Profile's.
// Why a section's form is dead, as its line above the rows: the words
// escaped, and "Features section" in them made the link to this machine's
// Features (pageLink's markup escaped with the words was printed as text).
// The plain words are what a control's title says.
const stWhyHtml = why => !why ? "" : `<div class="sub dim">${esc(why).replace("Features section", pageLink("nodes", "Features section", ownNodeAt()))}</div>`;
function storageShares(n){
  if (!n.own) return "";
  const admin = !!state?.admin && n.may_measure;
  const why = !n.smb && !n.nfs ? `No Samba or NFS on this machine yet: Shares on its Features section installs them.`
    : !n.live ? ND_UNREACHED : "";
  const shares = n.shares || [];
  // On an array taken over, each share at the top of /mnt/user has its
  // places (where new files land, the mover's from and to).
  const moves = n.array?.adopted && Array.isArray(n.array.moves) ? n.array.moves : null, pools = moves ? movePools() : [];
  const moveOf = s => moves && s.path === `${n.array.mount || "/mnt/user"}/${s.name}` ? moves.find(m => m.share === s.name) || null : null;
  const lockedMounts = (n.pools || []).filter(p => p.locked && p.mount).map(p => p.mount);
  // What a share is, as a person reads it: exported or kept on this machine.
  const access = s => {
    const m = s.smb || {};
    if (m.guest) return (m.users || []).length ? `secure: everybody reads, ${(s.accounts || m.users).map(esc).join(", ")} write` : m.ro ? "public, read-only" : "public: everybody";
    const names = [...(s.accounts || m.users || []).map(x => `${esc(x)}: read/write`), ...(s.readers || m.readers || []).map(x => `${esc(x)}: read-only`)];
    return `private: ${names.join(", ") || "nobody yet"}`;
  };
  // Somebody named with no share password yet: it is kept only for
  // people a share names, and made as they next sign in.
  const waiting = s => (s.waiting || []).length
    ? `<div class="sub warn">${s.waiting.map(esc).join(", ")}: it opens for ${s.waiting.length === 1 ? "them" : "each"} once they have signed in to AerieOS again, or set a share password on Profile</div>` : "";
  const rows = shares.map(s => `<div class="row stack2 stshare" data-share="${esc(s.name)}"><div class="grow">
      <div class="name">${esc(s.name)} <code>${esc(s.path)}</code>${s.smb?.on || s.nfs?.on ? ` <span class="pill ok">exported</span>` : ` <span class="pill">internal</span>`}${lockedMounts.some(m => s.path === m || s.path.startsWith(m + "/")) ? ` <span class="pill warn">its pool is locked: unlock it under Pools</span>` : ""}</div>
      ${s.smb?.on ? `<div class="sub">SMB${s.smb.tm ? ", a Time Machine target" : ""}, ${access(s)}</div>${waiting(s)}` : ""}
      ${s.nfs?.on ? `<div class="sub">NFS${s.nfs.ro ? ", read-only" : ""}: ${(s.nfs.clients || []).map(esc).join(", ")} · ${esc(n.name)}:${esc(s.path)}</div>` : ""}
      ${s.smb?.on || s.nfs?.on ? "" : `<div class="sub">On this machine only: nothing serves it until you export it.</div>`}
      ${moveOf(s) ? `<div class="sub">${esc(moveSaid(moveOf(s)))}.</div>` : ""}
      </div>${admin && !why ? `<span class="acts"><button type="button" data-stshareedit="${esc(s.name)}">Edit</button><button type="button" class="danger" data-stshare="remove" data-name="${esc(s.name)}">Remove</button></span>` : ""}</div>`).join("");
  // A share names the one pool it lives on, chosen when it is made:
  // the pools and the array are the places,
  // and the share's folder sits under the one picked, nothing moved behind
  // a person's back.
  // The main pool first: a fast one is for apps and VMs, not for shares.
  const places = [...(n.pools || []).filter(p => p.mount).sort((a, b) => (a.name === "fast") - (b.name === "fast")).map(p => [p.mount, `the pool ${p.name} (${p.mount})`]),
                  ...(n.array?.mounted ? [[n.array.mount || "/mnt/array", `the array (${n.array.mount || "/mnt/array"})`]] : [])];
  // As a NAS's share works: a folder first, internal until
  // Export is on; then its security, and each person's access. A share has no
  // password of its own: each person signs in as they do here.
  const people = (n.accounts || []).map(a => `<div class="stwho"><span class="grow">${esc(a)}</span>
      <select data-stwho="${esc(a)}" aria-label="${esc(a)}'s access">${optionList([["", "No access"], ["ro", "Read-only"], ["rw", "Read/write"]], "")}</select></div>`).join("");
  const form = !admin || why ? "" : `<div class="field stnewshare">${formBox({groups: [
      {head: "A new share", says: "A folder on a pool. It stays on this machine until you export it.", fields: [
        formField("stShareName", "Name", `<input type="text" id="stShareName" placeholder="media" maxlength="63" autocomplete="off" spellcheck="false">`),
        places.length ? formField("stSharePool", "On", `<select id="stSharePool">${optionList(places, places[0][0])}</select>`) : "",
        formField("stSharePath", "Folder", `<input type="text" id="stSharePath" placeholder="the share's name, or ${esc(places[0] ? places[0][0] + "/media" : "/mnt/tank/media")}" data-ph-short="share or path" autocomplete="off" spellcheck="false">`,
          {help: "A name is a folder on the place picked, made when it is missing. A whole path is taken as it is.", wide: true})]},
      {head: "Export", fields: [
        formField("stShareExport", "Over the network", `<select id="stShareExport">${optionList([["", "No: internal only"], ["smb", "Yes: over SMB (Windows, a Mac, a phone)"]], "")}</select>`),
        formField("stShareSecurity", "Security", `<select id="stShareSecurity">${optionList([["private", "Private: only the people below"], ["secure", "Secure: everybody reads, the people below write"], ["public", "Public: everybody reads and writes"]], "private")}</select>`,
          {hidden: true, attrs: `id="stShareSecRow"`}),
        `<div class="fcell fwide" id="stShareOver" hidden>
          <div id="stShareWho" class="stwholist"><div class="sub">Each person signs in with their name and password here.</div>${people || `<div class="hint">No accounts to name yet.</div>`}</div>
          <label class="ndcap"><input type="checkbox" id="stShareTm"> A Mac's Time Machine target</label></div>`]},
      moves ? {head: "Where its files go", says: `For a share in ${n.array.mount || "/mnt/user"}: the mover runs on the array's schedule.`, attrs: `id="stShareMoveGroup"`,
        fields: [moveFields("stShare", pools, null)]} : null,
      {head: "NFS", says: "For Linux machines and hypervisors. Most people leave this off.", fields: [
        `<div class="fcell fwide"><label class="ndcap"><input type="checkbox" id="stShareNfs"> Also export over NFS</label></div>`,
        formField("stShareClients", "Clients", `<input type="text" id="stShareClients" placeholder="192.168.1.0/24, or * for any" data-ph-short="addresses, or *" autocomplete="off" spellcheck="false">`,
          {wide: true, hidden: true, attrs: `id="stShareNfsRow"`})]}].filter(Boolean),
    foot: [`<button type="button" class="primary" data-stshare="set">Save the share</button>`]})}</div>`;
  const body = `${stWhyHtml(why)}${rows ? `<div class="rows">${rows}</div>` : `<div class="empty">No share yet${n.smb || n.nfs ? ": the form below makes one" : ""}.</div>`}${form}`;
  return docSection("storage", "shares", "Shares", shares.length ? String(shares.length) : "", body);
}
function wireStorageShares(root, n){
  const over = root.querySelector("#stShareOver"), ex = root.querySelector("#stShareExport"), sec = root.querySelector("#stShareSecurity"), who = root.querySelector("#stShareWho");
  const secRow = root.querySelector("#stShareSecRow"), nfs = root.querySelector("#stShareNfs"), nfsRow = root.querySelector("#stShareNfsRow");
  // What each choice asks for slides in under it (the motion rule).
  const fit = () => {
    const on = ex?.value === "smb";
    showBlock(over, on);
    showBlock(secRow, on);
    if (sec) showBlock(who, sec.value !== "public");
    if (nfs) showBlock(nfsRow, nfs.checked);
  };
  if (ex) ex.onchange = fit;
  if (sec) sec.onchange = fit;
  if (nfs) nfs.onchange = fit;
  // Edit fills the form with what the share is now.
  root.querySelectorAll("[data-stshareedit]").forEach(b => b.onclick = () => {
    const s = (n.shares || []).find(x => x.name === b.dataset.stshareedit);
    if (!s) return;
    $("stShareName").value = s.name; $("stSharePath").value = s.path;
    ex.value = s.smb?.on ? "smb" : "";
    sec.value = !s.smb?.guest ? "private" : (s.smb.users || []).length ? "secure" : "public";
    root.querySelectorAll("[data-stwho]").forEach(x => { x.value = (s.accounts || []).includes(x.dataset.stwho) ? "rw" : (s.readers || []).includes(x.dataset.stwho) ? "ro" : ""; });
    $("stShareTm").checked = !!s.smb?.tm; $("stShareNfs").checked = !!s.nfs?.on; $("stShareClients").value = (s.nfs?.clients || []).join(" ");
    const m = (n.array?.moves || []).find(x => x.share === s.name);
    if ($("stShareLand")){ $("stShareLand").value = m?.land || $("stShareLand").options[0]?.value || "array"; $("stShareMover").value = m?.from ? `${m.from}>${m.to}` : ""; }
    fit();
    $("stShareName").scrollIntoView({block: "center"}); $("stShareName").focus();
  });
  root.querySelectorAll("[data-stshare]").forEach(b => b.onclick = () => pressing(b, async () => {
    const act = b.dataset.stshare, body = {action: "storage-share", id: n.node, share: act, name: b.dataset.name || ""};
    if (act === "set"){
      body.name = ($("stShareName")?.value || "").trim();
      body.path = ($("stSharePath")?.value || "").trim() || body.name;
      // A folder name is under the place picked; a whole path stands as typed.
      if (body.path && !body.path.startsWith("/")) body.path = `${$("stSharePool")?.value || ""}/${body.path}`;
      const on = $("stShareExport")?.value === "smb", sec = $("stShareSecurity")?.value || "private";
      const pick = want => [...root.querySelectorAll("[data-stwho]")].filter(x => x.value === want).map(x => x.dataset.stwho);
      body.smb = {on, guest: on && sec !== "private", ro: false, tm: on && !!$("stShareTm")?.checked,
                  users: on && sec !== "public" ? pick("rw") : [], readers: on && sec === "private" ? pick("ro") : []};
      body.nfs = {on: !!$("stShareNfs")?.checked, ro: false, clients: ($("stShareClients")?.value || "").split(/[\s,]+/).filter(Boolean)};
      if (!body.name || !body.path){ notify("a share takes a name and a folder", true); return; }
    } else if (!await askYes(`Remove the share ${body.name}? The folder and what is in it stay; nobody reaches it over the network after.`, {title: "Remove the share?", verb: "Remove", danger: true})) return;
    busy(b, act === "set" ? "Saving" : "Removing");
    const j = await postJSON("/api/v1/nodes", body);
    // A share at the top of the merged tree of an array taken over has its
    // places set beside it, once the share itself was taken.
    const top = `${n.array?.mount || "/mnt/user"}/${body.name}`;
    if (!j.error && act === "set" && $("stShareLand") && body.path === top){
      const m = moveRead(body.name, $("stShareLand").value, $("stShareMover").value);
      const k = await postJSON("/api/v1/nodes", {action: "storage-array", id: n.node, array: "moves", moves: [m]});
      notify(k.error ? `the share is saved; where its files go was not: ${k.error}` : `saved: ${moveSaid(m).toLowerCase()}; the jobs run on the machine`, !!k.error);
      await refresh();
      return;
    }
    notify(j.error || storageJobSaid(n, act === "set" ? "saved" : "removed", "the job runs on the machine; the page follows its next check-in"), !!j.error);
    await refresh();
  }));
}

// The controller's own machine's ZFS pools: each as zpool
// says it (size, used, health, the members by layout, the last scrub), with
// Scrub, Export and Destroy on its row; and New pool, a form that names the
// disks by model, size and serial before anything is written, every press
// a system job the root agent runs from its table.
// The old system's parity disk, until the array is taken over: it holds no
// filesystem, so it reads as free, but erasing it ends the way back to the
// old system. A picker offers it only behind the wipe tick, named as what
// it is.
function oldParityDisks(disks){
  if (ownMachine()?.reported?.adopted?.taken) return [];
  return (state?.firstboot?.adopt?.want?.parity || []).map(x => adoptFoundIn(disks, String(x.id || ""))).filter(Boolean);
}
function heldPill(d, old){
  return old.includes(d) ? ` <span class="pill warn">the old system's parity</span>`
    : ` <span class="pill warn">holds ${esc((d.parts || []).find(p => p.holds && p.holds !== "nothing")?.holds || d.holds)}</span>`;
}

function storagePools(n){
  if (!n.own) return "";
  const admin = !!state?.admin && n.may_measure;
  const why = !n.zfs ? `No zpool on this machine yet: Storage on its Features section installs it.`
    : !n.live ? ND_UNREACHED : "";
  const pools = n.pools || [];
  const old = oldParityDisks(n.disks || []);
  const free = (n.disks || []).filter(d => !d.system && !old.includes(d) && !(d.parts || []).some(p => p.holds && p.holds !== "nothing") && (!d.holds || d.holds === "nothing"));
  // A disk with something mounted on it is in use: the machine refuses it
  // for a pool whatever is ticked, so it is counted and never offered.
  const busy = (n.disks || []).filter(d => !d.system && d.mounted);
  const used = (n.disks || []).filter(d => !d.system && !d.mounted && !free.includes(d));
  const diskLine = d => `${esc(d.name)}: ${esc(d.model || "unnamed")}, ${esc(humanBytes((d.size_mb || 0) * 1048576))}, serial ${esc(d.serial || "none")}`;
  const rows = pools.map(p => {
    // What can be stored, where the machine says: the raw size counts a
    // raidz's parity and a mirror's copies, which nothing can be written to.
    const room = typeof p.avail_mb === "number" && typeof p.used_mb === "number";
    const usedMb = room ? p.used_mb : p.alloc_mb || 0, sizeMb = room ? p.used_mb + p.avail_mb : p.size_mb, freeMb = room ? p.avail_mb : p.free_mb;
    const pct = sizeMb ? usedMb / sizeMb * 100 : 0;
    const bad = !["online", ""].includes(p.health);
    return `<div class="row stack2 stpool${bad ? " bad" : ""}" data-pool="${esc(p.name)}"><div class="grow">
      <div class="name">${esc(p.name)} <span class="pill${bad ? " bad" : " ok"}">${esc(p.health || "unknown")}</span>${p.mount ? ` <span class="pill">${esc(p.mount)}</span>` : ""}${
        p.locked ? ` <span class="pill warn">locked</span>` : p.encrypted ? ` <span class="pill">encrypted, ${(n.key_modes || {})[p.name] === "kept" ? "key kept here" : "key asked after each boot"}</span>` : ""}</div>
      ${p.locked && admin && !why ? `<div class="field">${formBox({fields: [
          formField(`stUnlock-${p.name}`.replace(/[^\w-]/g, "_"), "Passphrase", `<input type="password" id="${`stUnlock-${p.name}`.replace(/[^\w-]/g, "_")}" data-stunlock="${esc(p.name)}" autocomplete="off">`,
            {hint: "Its shares wait until it is unlocked; the passphrase goes to the machine once and is not kept."})],
        foot: [`<button type="button" data-stkey="unlock" data-name="${esc(p.name)}">Unlock</button>`]})}</div>` : ""}
      <div class="ndmeters">${meter("used", pct, `${sgb(usedMb)} / ${sgb(sizeMb)}`, `${sgb(freeMb)} free`)}</div>
      ${(p.vdevs || []).map(v => `<div class="sub">${esc(v.type === "single" ? "disk" : v.type)}: ${v.disks.map(d => `<code>${esc(d.id.replace(/^\/dev\/disk\/by-id\//, ""))}</code>${d.state && d.state !== "online" ? ` <span class="pill bad">${esc(d.state)}</span>` : ""}`).join(", ")}</div>`).join("")}
      ${p.scrub ? `<div class="sub dim">${esc(p.scrub)}</div>` : ""}${p.errors && !/no known data errors/i.test(p.errors) ? `<div class="sub bad">${esc(p.errors)}</div>` : ""}
      </div>${admin && !why ? `<span class="acts"><button type="button" data-stpool="scrub" data-name="${esc(p.name)}">Scrub</button>${actMore([
        p.encrypted && (n.key_modes || {})[p.name] === "kept" ? `<button type="button" data-stkey="forget" data-name="${esc(p.name)}" title="asked for on this page after every boot from now on">Stop keeping its key here</button>` : "",
        p.encrypted && (n.key_modes || {})[p.name] !== "kept" ? `<button type="button" data-stkey="keep" data-name="${esc(p.name)}" title="kept sealed on this machine, so the pool unlocks at boot">Keep its key here</button>` : "",
        `<button type="button" data-stpool="export" data-name="${esc(p.name)}" title="unmount its datasets and let the disks go, to import elsewhere">Export</button>`,
        `<button type="button" class="danger" data-stpool="destroy" data-name="${esc(p.name)}" title="everything on it is gone">Destroy</button>`])}</span>` : ""}</div>`;
  }).join("");
  const form = !admin || why ? "" : `<div class="field stnewpool">${formBox({groups: [
      {head: "A new pool", says: `Each of its disks is erased. ${free.length ? `${free.length} disk${free.length === 1 ? " is" : "s are"} free` : "No disk is free"}${used.length ? `; ${used.length} hold${used.length === 1 ? "s" : ""} something and need${used.length === 1 ? "s" : ""} a tick to erase` : ""}${busy.length ? `; ${busy.length} ${busy.length === 1 ? "is" : "are"} in use (something on ${busy.length === 1 ? "it" : "them"} is mounted) and not offered` : ""}.`, fields: [
        formField("stPoolName", "Name", `<input type="text" id="stPoolName" placeholder="tank" maxlength="31" autocomplete="off" spellcheck="false">`),
        formField("stPoolLayout", "Layout", `<select id="stPoolLayout">
          <option value="mirror">mirror: two or more disks, one may fail</option>
          <option value="raidz2">raidz2: four or more disks, any two may fail</option>
          <option value="raidz1">raidz1: three or more disks, one may fail</option>
          <option value="single">single: one disk, nothing protects it</option></select>`),
        `<div class="fcell fwide">${lbl("stPoolDisks", "Disks")}<div class="lbox" id="stPoolDisks">${[...free, ...used].map(d => `<label class="ndcap"><input type="checkbox" data-stdiskpick="${esc(d.name)}"${used.includes(d) ? ' data-held="1"' : ""}> ${diskLine(d)}${used.includes(d) ? heldPill(d, old) : ""}</label>`).join("") || `<div class="empty">No disk to make a pool from.</div>`}</div></div>`,
        `<div class="fcell fwide"><label class="ndcap"><input type="checkbox" id="stPoolWipe"> wipe disks that hold something (what is on them is gone)</label></div>`,
        `<div class="fcell fwide"><label class="ndcap"><input type="checkbox" id="stPoolEncrypt"> encrypt it (ZFS native encryption, a passphrase)</label></div>`]},
      // Its passphrase slides in under the tick that asks for it.
      {attrs: `id="stPoolKeyF" hidden`, fields: [
        formField("stPoolPass", "Passphrase", `<input type="password" id="stPoolPass" autocomplete="new-password">`),
        formField("stPoolPass2", "Again", `<input type="password" id="stPoolPass2" autocomplete="new-password">`),
        `<div class="fcell fwide"><label class="ndcap"><input type="checkbox" id="stPoolKeepKey" checked> keep the key on this machine, sealed under its install key, so the pool unlocks at every boot</label>
          <div class="hint">Kept here, the pool opens at boot; not kept, it waits for the passphrase on this page after every boot. Write it down: nothing here recovers a pool without it${
            helpIcon("Kept here, the disks are unreadable pulled from this machine, but the machine as a whole opens them. Not kept, the pool and its shares wait after every boot until the passphrase is typed here, which also protects against the whole machine taken.")}</div></div>`]}],
    foot: [`<button type="button" class="primary" data-stpool="create">Make the pool</button>`]})}</div>`;
  // Pools another machine made, found on its disks: each
  // imported as it is, never upgraded, its datasets under /mnt.
  const found = n.pools_importable || [];
  const importRows = found.map(p => `<div class="row stack2 stpoolfound" data-poolfound="${esc(p.name)}"><div class="grow">
      <div class="name">${esc(p.name)} <span class="pill${p.state === "online" ? "" : " warn"}">${esc(p.state || "unknown")}</span></div>
      ${p.said ? `<div class="sub dim">${esc(p.said)}</div>` : ""}</div>${admin && !why
        ? `<span class="acts"><button type="button" data-stpool="import" data-name="${esc(p.name)}"${p.elsewhere ? ` data-elsewhere="1"` : ""} title="imported as it is, never upgraded">${p.elsewhere ? "Import anyway" : "Import"}</button></span>` : ""}</div>`).join("");
  const importBox = found.length ? `<div class="field"><div class="hint">Found on the disks: an import keeps it as it is, so the system that made it can take it back; one never exported is imported with its name typed.</div><div class="rows">${importRows}</div></div>` : "";
  // The old system's pools adopted here (a btrfs cache, a ZFS pool it
  // made), each as it is mounted: theirs to release under The old
  // system's disks, never this section's to scrub or destroy.
  const own = ownMachine();
  const adopted = own && own.id === n.node ? ((own.reported?.adopted || {}).mounts || [])
    .filter(m => m.where && !/^\/mnt\/disk\d+$/.test(m.where) && !pools.some(p => p.name === String(m.where).split("/").pop())) : [];
  const adoptedRows = adopted.map(m => `<div class="row stack2 stpooladopted" data-pooladopted="${esc(m.where)}"><div class="grow">
      <div class="name">${esc(String(m.where).split("/").pop())} <span class="pill">${esc(m.fs || "pool")}</span>${m.mounted ? "" : ` <span class="pill warn">not mounted</span>`}</div>
      <div class="sub dim">Adopted from the old system at ${esc(m.where)}${m.ro ? ", read only" : ""}: released with its disks under The old system's disks.</div></div></div>`).join("");
  const body = `${stWhyHtml(why)}${rows || adoptedRows ? `<div class="rows">${rows}${adoptedRows}</div>` : `<div class="empty">No pool yet${n.zfs ? ": the form below makes one" : ""}.</div>`}${importBox}${form}`;
  const sick = pools.filter(p => !["online", ""].includes(p.health)).length;
  const count = pools.length + adopted.length;
  return docSection("storage", "pools", "Pools", count ? `${count}${sick ? `, ${sick} not online` : ""}` : "", body, {cls: sick ? "bad" : ""});
}
function wireStoragePools(root, n){
  const enc = $("stPoolEncrypt"), keyF = $("stPoolKeyF");
  if (enc && keyF) enc.onchange = () => slideShow(keyF, enc.checked);
  root.querySelectorAll("[data-stkey]").forEach(b => b.onclick = () => pressing(b, async () => {
    const act = b.dataset.stkey, body = {action: "storage-key", id: n.node, key: act, pool: b.dataset.name};
    if (act === "unlock"){
      body.passphrase = root.querySelector(`[data-stunlock="${b.dataset.name}"]`)?.value || "";
      if (body.passphrase.length < 8){ notify("type the pool's passphrase", true); return; }
    } else if (act === "keep"){
      const typed = await askText(`Keep ${b.dataset.name}'s key on this machine?\n\nType its passphrase: it is kept sealed under the install key, and the pool unlocks at every boot from now on.`, {verb: "Keep", label: "The pool's passphrase"});
      if (typed === null || typed === undefined) return;
      body.passphrase = String(typed);
    } else if (!await askYes(`Stop keeping ${b.dataset.name}'s key here? It is asked for on this page after every boot from now on, and the pool and its shares wait until then.`, {title: "Forget the key here?", verb: "Forget", danger: true})) return;
    await sayPost(b, act === "unlock" ? "Unlocking" : "Saving", "/api/v1/nodes", body,
      {unlock: "the passphrase goes to the machine at its next check-in; the pool opens within a minute", keep: "kept: the pool unlocks at boot from now on", forget: "forgotten here: asked after every boot from now on"}[act],
      storageAgain);
  }));
  root.querySelectorAll("[data-stpool]").forEach(b => b.onclick = () => pressing(b, async () => {
    const act = b.dataset.stpool, body = {action: "storage-pool", id: n.node, pool: act, name: b.dataset.name || ""};
    if (act === "create"){
      body.name = ($("stPoolName")?.value || "").trim();
      body.layout = $("stPoolLayout")?.value || "mirror";
      body.disks = [...root.querySelectorAll("[data-stdiskpick]:checked")].map(i => i.dataset.stdiskpick);
      body.wipe = !!$("stPoolWipe")?.checked;
      if (!body.name || !body.disks.length){ notify("a pool takes a name and at least one disk", true); return; }
      const held = [...root.querySelectorAll("[data-stdiskpick]:checked[data-held]")].length;
      if (held && !body.wipe){ notify(`${held} of the disks picked hold something: tick wipe to take them`, true); return; }
      if ($("stPoolEncrypt")?.checked){
        const p1 = $("stPoolPass")?.value || "", p2 = $("stPoolPass2")?.value || "";
        if (p1.length < 8){ notify("an encrypted pool takes a passphrase of 8 characters at least", true); return; }
        if (p1 !== p2){ notify("the passphrase and its repeat differ", true); return; }
        body.encrypt = true; body.passphrase = p1; body.keep_key = !!$("stPoolKeepKey")?.checked;
      }
      const names = body.disks.map(d => { const x = (n.disks || []).find(y => y.name === d); return x ? `${d} (${x.model || "unnamed"}, ${humanBytes((x.size_mb || 0) * 1048576)}, serial ${x.serial || "none"})` : d; });
      if (!await askYes(`Make the pool ${body.name} as a ${body.layout} of:\n\n${names.join("\n")}\n\nEverything on these disks is gone.${body.encrypt ? `\n\nEncrypted, its key ${body.keep_key ? "kept on this machine" : "asked for after every boot"}; nothing recovers it without the passphrase.` : ""}`, {title: "Make the pool?", verb: "Make it", danger: true})) return;
    } else if (act === "destroy"){
      // Everything on it is lost and nothing takes that back, so its name
      // is typed, as a rollback's and a forced import's are.
      if (!await askTyped(`Destroy the pool ${body.name}?\n\nEverything on it is gone; its disks hold nothing after.\n\nType the pool's name to destroy it.`,
                          body.name, {title: "Destroy the pool?", verb: "Destroy it", label: "The pool's name", refused: "that is not the pool's name: nothing was destroyed"})) return;
      body.confirm = body.name;
    } else if (act === "export"){
      if (!await askYes(`Export the pool ${body.name}? Its datasets are unmounted and the disks let go, to import elsewhere or here again.`, {title: "Export the pool?", verb: "Export"})) return;
    } else if (act === "import" && b.dataset.elsewhere){
      // Last used by another system: the machine's own pools after
      // its stick died, or disks still in use elsewhere, which this would
      // break; said so, and its name typed.
      if (!await askTyped(`Import ${body.name} anyway?\n\nIt was last used by another system and never exported. That is what this machine's own pools look like after its stick died and a new one was written: then this brings it back as it was. If these disks are in use by another machine that is still running, importing it here damages it.\n\nType the pool's name to import it.`,
                          body.name, {title: "Import anyway?", verb: "Import anyway", label: "The pool's name", refused: "that is not the pool's name: nothing was imported"})) return;
      body.force = true; body.confirm = body.name;
    }
    // A pool exported cleanly is imported with no question (a press asks only where its yes costs something): it
    // is taken as it is, never upgraded, and Export lets it go again.
    busyFor(b, act);
    await sayPost(null, "", "/api/v1/nodes", body, storageJobSaid(n, act, "the job runs on the machine; the page follows its next check-in"), storageAgain);
  }));
}

// Snapshots: each pool's bb- snapshots as the census counts
// them, the pool's hourly, daily and weekly schedules (the Schedules
// page's rows, made here as system jobs on the machine), Snapshot now, and
// the newest ten with Roll back (the name typed again) and Delete.
const SNAP_KINDS = [["hourly", "Hourly", "0 * * * *"], ["daily", "Daily, at 4:00", "0 4 * * *"], ["weekly", "Weekly, Sundays at 4:00", "0 4 * * 0"]];
function storageSnapshots(n){
  if (!n.own) return "";
  const admin = !!state?.admin && n.may_measure;
  const why = !n.zfs ? `No zfs on this machine yet: Storage on its Features section installs it.`
    : !n.live ? ND_UNREACHED : "";
  const pools = n.pools || [], snaps = n.snapshots || {}, scheds = storageScheds(n);
  const when = at => at ? fmtTime(at * 1000) : "";
  const rows = pools.map(p => {
    const v = snaps[p.name] || {count: 0, used_mb: 0, kinds: {}, newest: []};
    const mine = scheds.filter(x => x.pool === p.name);
    const kinds = SNAP_KINDS.map(([k, label]) => {
      const sch = mine.find(x => x.kind === k);
      return `<span class="pill${sch?.on ? " ok" : ""}" data-snapkind="${k}">${esc(label.split(",")[0].toLowerCase())}: ${sch ? `${sch.keep} kept${sch.on ? "" : ", off"}` : "none"}</span>`;
    }).join(" ");
    const newest = (v.newest || []).map(x => `<div class="row stsnap" data-snap="${esc(x.name)}"><div class="grow"><code>${esc(x.name)}</code> <span class="dim">${esc(when(x.at))}</span></div>${
      admin && !why ? `<span class="acts">${actMore([
        `<button type="button" data-stsnap="rollback" data-pool="${esc(p.name)}" data-name="${esc(x.name)}" title="the pool as it was then; everything since is gone">Roll back</button>`,
        `<button type="button" class="danger" data-stsnap="destroy" data-pool="${esc(p.name)}" data-name="${esc(x.name)}">Delete</button>`], true)}</span>` : ""}</div>`).join("");
    return `<div class="row stack2 stpoolsnaps" data-pool="${esc(p.name)}"><div class="grow">
      <div class="name">${esc(p.name)} <span class="pill">${v.count} snapshot${v.count === 1 ? "" : "s"}${v.used_mb ? `, ${esc(humanBytes(v.used_mb * 1048576))}` : ""}</span></div>
      <div class="sub">${kinds}</div>
      ${newest ? `<div class="rows">${newest}</div>` : `<div class="empty">No snapshot of ${esc(p.name)} yet.</div>`}
      </div>${admin && !why ? `<span class="acts"><button type="button" data-stsnap="take" data-pool="${esc(p.name)}" title="one of every dataset, kept beside the manual ones">Snapshot now</button></span>` : ""}</div>`;
  }).join("");
  const form = !admin || why || !pools.length ? "" : `<div class="field stsnapform">${formBox({groups: [{head: "A schedule", says: "How many of that kind to keep: the oldest past that goes when the next is taken.", grid: "three", fields: [
      formField("stSnapPool", "Pool", `<select id="stSnapPool">${optionList(pools.map(p => [p.name, p.name]), pools[0].name)}</select>`),
      formField("stSnapKind", "How often", `<select id="stSnapKind">${optionList(SNAP_KINDS.map(([k, label]) => [k, label]), "daily")}</select>`),
      formField("stSnapKeep", "Keep", `<input type="number" id="stSnapKeep" min="1" max="200" value="7">`)]}],
    foot: [scheds.length ? actMore(scheds.map(x => `<button type="button" class="danger" data-stsnapsched="${esc(x.id)}">Remove ${esc(x.pool)} ${esc(x.kind)}</button>`), true) : "",
      `<button type="button" class="primary" data-stsnap="schedule">Save the schedule</button>`]})}</div>`;
  const body = `${stWhyHtml(why)}${rows ? `<div class="rows">${rows}</div>` : `<div class="empty">No pool yet: snapshots are a pool's.</div>`}${form}`;
  const total = pools.reduce((a, p) => a + ((snaps[p.name] || {}).count || 0), 0);
  return docSection("storage", "snapshots", "Snapshots", pools.length ? `${total}${scheds.length ? `, ${scheds.filter(x => x.on).length} scheduled` : ""}` : "", body);
}
function wireStorageSnapshots(root, n){
  root.querySelectorAll("[data-stsnap]").forEach(b => b.onclick = () => pressing(b, async () => {
    const act = b.dataset.stsnap;
    if (act === "schedule"){
      const pool = $("stSnapPool")?.value || "", kind = $("stSnapKind")?.value || "daily", keep = parseInt($("stSnapKeep")?.value || "0", 10);
      if (!pool || !(keep >= 1 && keep <= 200)){ notify("a schedule takes a pool and keeps 1 to 200 snapshots", true); return; }
      const was = (n.snapshot_schedules || []).find(x => x.pool === pool && x.kind === kind);
      const body = {action: "save", ...(was ? {id: was.id} : {}), name: `Snapshots of ${pool}, ${kind}`, cron: SNAP_KINDS.find(k => k[0] === kind)[2],
                    node: n.node, on: true, system: {apply: "storage-snapshot", config: {pool, kind, keep}}};
      await sayPost(b, "Saving", "/api/schedules", body,
        j => `${pool}: ${kind} snapshots, ${keep} kept (${j.schedule?.words || ""}); the row is on the Schedules page too`, storageAgain);
      return;
    }
    const body = {action: "storage-snapshot", id: n.node, snapshot: act, pool: b.dataset.pool || "", name: b.dataset.name || "", dataset: b.dataset.pool || ""};
    if (act === "rollback"){
      if (!await askTyped(`Roll ${body.pool} back to ${body.name}?\n\nEverything written to the pool since then is gone, and every snapshot since it with it.`,
                          body.name, {verb: "Roll back", label: "The snapshot's name, typed again", refused: "the name typed is not the snapshot's; nothing rolled back"})) return;
      body.confirm = body.name;
    } else if (act === "destroy"){
      if (!await askYes(`Delete the snapshot ${body.name} of ${body.pool}?`, {title: "Delete the snapshot?", verb: "Delete it", danger: true})) return;
    } else {
      body.kind = "manual"; body.keep = 50;
    }
    busyFor(b, act);
    await sayPost(null, "", "/api/v1/nodes", body, storageJobSaid(n, act, "the job runs on the machine; the page follows its next check-in"), storageAgain);
  }));
  root.querySelectorAll("[data-stsnapsched]").forEach(b => b.onclick = () => pressing(b, async () => {
    const x = (n.snapshot_schedules || []).find(y => y.id === b.dataset.stsnapsched);
    if (!await askYes(`Remove the ${x?.kind || ""} schedule of ${x?.pool || "the pool"}? The snapshots it took stay.`, {title: "Remove the schedule?", verb: "Remove"})) return;
    await storageForget(`sched:${b.dataset.stsnapsched}`, "/api/schedules", {action: "remove", id: b.dataset.stsnapsched}, "the schedule is gone", b.closest(".row, tr"));
  }));
}

// The array: disks of mixed sizes each their own filesystem,
// one tree over them by mergerfs, parity on one or two disks kept by
// SnapRAID on a schedule (not in real time: what was written since the last
// sync is unprotected until the next, said on the section). Each disk by
// slot with its room, Sync now, Scrub and Check, a disk added or a slot's
// disk replaced, the sync and scrub schedules (the Schedules page's rows),
// and a form for a new array that names the disks by model, size and
// serial and says the whole again before anything is written.
const ARRAY_POLICIES = [["mfs", "most free space: the emptiest disk"], ["epmfs", "existing path first: a folder's files stay together"],
                        ["lfs", "fill up: one disk fills before the next is used"], ["ff", "the first disk with room"]];
const ARRAY_KINDS = [["sync", "Sync", "0 4 * * *", "Daily, at 4:00"], ["scrub", "Scrub", "0 5 * * 0", "Weekly, Sundays at 5:00"],
                     ["verify", "Parity check", "0 3 1 * *", "Monthly, the 1st at 3:00"], ["mover", "Mover", "40 3 * * *", "Daily, at 3:40"]];
// The last full parity check, in words.
function arrayVerifyWord(v){
  if (!v?.at) return "never";
  const r = !v.ok ? "did not finish" : !v.found ? "all good" : v.corrected
    ? `${v.found} differed, ${v.fixed} corrected${v.unfixed ? `, ${v.unfixed} could not be` : ""}` : `${v.found} differed, not corrected`;
  return `${ago(v.at)}: ${r}`;
}
function storageArray(n){
  if (!n.own) return "";
  const admin = !!state?.admin && n.may_measure;
  const why = !n.mergerfs || !n.snapraid ? `No mergerfs or SnapRAID on this machine yet: Storage on its Features section installs them.`
    : !n.live ? ND_UNREACHED : "";
  const a = n.array || {}, has = (a.data || []).length > 0, scheds = storageScheds(n).filter(x => x.array);
  const old = oldParityDisks(n.disks || []);
  const free = (n.disks || []).filter(d => !d.system && !old.includes(d) && !(d.parts || []).some(p => p.holds && p.holds !== "nothing") && (!d.holds || d.holds === "nothing"));
  const used = (n.disks || []).filter(d => !d.system && !free.includes(d) && !(d.parts || []).some(p => /^(xfs|btrfs) at \/mnt\/(disks|parity)\//.test(p.holds || "")) && !/^(xfs|btrfs) at \/mnt\/(disks|parity)\//.test(d.holds || ""));
  const diskLine = d => `${esc(d.name)}: ${esc(d.model || "unnamed")}, ${esc(humanBytes((d.size_mb || 0) * 1048576))}, serial ${esc(d.serial || "none")}`;
  const when = t => t ? ago(t) : "never";
  const slotRow = (kind, x) => {
    const pct = x.size_mb ? (x.used_mb || 0) / x.size_mb * 100 : 0;
    return `<div class="row stslot${x.mounted ? "" : " bad"}" data-slot="${kind}${x.slot}"><div class="grow">
      <div class="name">${kind}${x.slot} <span class="pill">${kind === "d" ? "data" : "parity"}</span>${x.mounted ? "" : ` <span class="pill bad">not mounted</span>`} <code>${esc(x.id.replace(/^\/dev\/disk\/by-id\//, ""))}</code></div>
      ${x.mounted ? `<div class="ndmeters">${meter("used", pct, `${sgb(x.used_mb)} / ${sgb(x.size_mb)}`, `${sgb((x.size_mb || 0) - (x.used_mb || 0))} free`)}</div>` : ""}
      </div>${admin && !why && free.length && !a.adopted ? `<span class="acts">${actMore([`<button type="button" data-starray="replace" data-which="${kind}${x.slot}" title="a new disk takes this slot; ${kind === "d" ? "its files are rebuilt from parity" : "parity is rebuilt on it"}">Replace</button>`], true)}</span>` : ""}</div>`;
  };
  const pick = (id, held) => `<div class="lbox" id="${id}">${[...free, ...(held ? used : [])].map(d => `<label class="ndcap"><input type="checkbox" data-${id}="${esc(d.name)}"${used.includes(d) ? ' data-held="1"' : ""}> ${diskLine(d)}${used.includes(d) ? heldPill(d, old) : ""}</label>`).join("") || `<div class="empty">No disk free for it.</div>`}</div>`;
  let body;
  if (has){
    // An array taken over has the mover beside its schedules;
    // another array has no pool in front of it to move from.
    const kindsHere = ARRAY_KINDS.filter(k => k[0] !== "mover" || a.adopted);
    const kinds = kindsHere.map(([k, label]) => { const sch = scheds.find(x => x.array === k); return `<span class="pill${sch?.on ? " ok" : ""}">${label.toLowerCase()}: ${sch ? `${esc(sch.words || "")}${sch.on ? "" : ", off"}` : "not scheduled"}</span>`; }).join(" ");
    const moving = (Array.isArray(a.moves) ? a.moves : []).filter(m => m.from).length;
    const total = (a.data || []).reduce((s, x) => s + (x.size_mb || 0), 0), usedT = (a.data || []).reduce((s, x) => s + (x.used_mb || 0), 0);
    body = `<div class="row stack2"><div class="grow">
        <div class="name">${esc(a.mount || "/mnt/array")} <span class="pill${a.mounted ? " ok" : " bad"}">${a.mounted ? "mounted" : "not mounted"}</span>${a.running ? ` <span class="pill warn">${esc(a.running === "verify" ? "parity check" : a.running)} running${a.progress ? `, ${esc(a.progress)}` : ""}</span>` : ""}</div>
        ${pctBar(a.running ? a.progress : "", `${a.running === "verify" ? "parity check" : a.running} progress`)}
        <div class="ndmeters">${meter("used", total ? usedT / total * 100 : 0, `${sgb(usedT)} / ${sgb(total)}`, `${(a.data || []).length} data, ${(a.parity || []).length} parity`)}</div>
        ${factGrid([["Last sync", when(a.last_sync)], ["Last scrub", when(a.last_scrub)], ["Last check", when(a.last_check)],
                    ["Last parity check", arrayVerifyWord(a.verify), {cls: a.verify?.at && (!a.verify.ok || (a.verify.found && a.verify.fixed < a.verify.found)) ? "bad" : ""}],
                    ["New files land on", (ARRAY_POLICIES.find(p => p[0] === a.policy) || [a.policy, a.policy])[1]]])}
        <div class="sub">${kinds}</div>
        ${a.status ? `<div class="sub dim">${esc(a.status)}</div>` : ""}
        ${a.adopted ? `<div class="hint">Taken over from another system: its data disks stay at /mnt/diskN, merged at /mnt/user, and the mover takes ${moving === 1 ? "1 share's" : `${moving || "no"} shares'`} files where each share's Edit says${a.last_move ? `, last ${ago(a.last_move)}` : ""}.</div>` : ""}
        <div class="hint">Parity is periodic: what was written since the last sync is not protected until the next one runs.</div>
      </div>${admin && !why ? `<span class="acts"><button type="button" data-starray="sync" title="bring the parity up to date now">Sync now</button>${actMore([
        `<button type="button" data-starray="scrub" title="read a part of the array back against its parity">Scrub</button>`,
        `<button type="button" data-starray="check" title="SnapRAID's status: what is out of date and what it found">Check</button>`,
        ...(a.adopted ? [`<button type="button" data-starray="mover" title="each share's files from one place to another now, as its settings say">Move now</button>`] : []),
        `<button type="button" data-starray="verify" title="every block of every data disk read back against the parity; hours for a large array">Check parity</button>`,
        `<button type="button" class="danger" data-starray="destroy" title="unmounted and forgotten; the disks keep their files">Destroy</button>`])}</span>` : ""}</div>
      <div class="rows">${(a.data || []).map(x => slotRow("d", x)).join("")}${(a.parity || []).map(x => slotRow("p", x)).join("")}</div>
      ${admin && !why ? `${a.adopted ? "" : `<div class="field stnewslot">${formBox({fields: [
          `<div class="fcell fwide">${lbl("stArrayAdd", "Add a data disk", "it is wiped, takes the next slot, and the parity is synced after")}${pick("stArrayAdd", true)}</div>`,
          `<div class="fcell fwide"><label class="ndcap"><input type="checkbox" id="stArrayWipe2"> wipe disks that hold something (what is on them is gone)</label></div>`],
        foot: [`<button type="button" data-starray="add">Add the disk</button>`]})}</div>`}
      <div class="field">${formBox({fields: [
          formField("stArraySched", "Run", `<select id="stArraySched">${optionList(kindsHere.map(([k, label, , said]) => [k, `${label}, ${said.toLowerCase()}`]), "sync")}</select>`,
            {hint: "A schedule: the parity synced daily and a scrub weekly is the usual pair."})],
        foot: [scheds.length ? actMore(scheds.map(x => `<button type="button" class="danger" data-stsnapsched="${esc(x.id)}">Remove the ${esc(x.array)} schedule</button>`), true) : "",
          `<button type="button" class="primary" data-starray="schedule">Save the schedule</button>`]})}</div>` : ""}`;
  } else {
    const form = !admin || why ? "" : `<div class="field stnewarray">${formBox({groups: [{head: "A new array", says: "Data disks of any sizes, each wiped and given its own filesystem, and one or two parity disks.", fields: [
        `<div class="fcell fwide">${lbl("stArrayData", "Data disks")}${pick("stArrayData", true)}</div>`,
        `<div class="fcell fwide">${lbl("stArrayParity", "Parity disks", "one or two, each at least as large as the largest data disk")}${pick("stArrayParity", true)}</div>`,
        formField("stArrayFs", "Filesystem", `<select id="stArrayFs"><option value="xfs">xfs: the usual choice</option><option value="btrfs">btrfs: checksums per file</option></select>`),
        formField("stArrayPolicy", "New files land on", `<select id="stArrayPolicy">${optionList(ARRAY_POLICIES, "mfs")}</select>`),
        `<div class="fcell fwide"><label class="ndcap"><input type="checkbox" id="stArrayWipe"> wipe disks that hold something (what is on them is gone)</label></div>`]}],
      foot: [`<button type="button" class="primary" data-starray="create">Make the array</button>`]})}</div>`;
    body = `<div class="empty">No array yet${n.mergerfs && n.snapraid ? ": the form below makes one" : ""}.</div>${form}`;
  }
  return docSection("storage", "array", "Array", has ? `${(a.data || []).length} data, ${(a.parity || []).length} parity` : "", `${stWhyHtml(why)}${body}`,
                    {cls: has && (!a.mounted || (a.data || []).some(x => !x.mounted)) ? "bad" : ""});
}
function wireStorageArray(root, n){
  const picked = id => [...root.querySelectorAll(`[data-${id}]:checked`)].map(i => i.getAttribute(`data-${id}`));
  const heldAmong = id => [...root.querySelectorAll(`[data-${id}]:checked[data-held]`)].length;
  const say = names => names.map(d => { const x = (n.disks || []).find(y => y.name === d); return x ? `${d} (${x.model || "unnamed"}, ${humanBytes((x.size_mb || 0) * 1048576)}, serial ${x.serial || "none"})` : d; });
  root.querySelectorAll("[data-starray]").forEach(b => b.onclick = () => pressing(b, async () => {
    const act = b.dataset.starray;
    if (act === "schedule"){
      const kind = $("stArraySched")?.value || "sync", k = ARRAY_KINDS.find(x => x[0] === kind);
      const was = (n.snapshot_schedules || []).find(x => x.array === kind);
      const body = {action: "save", ...(was ? {id: was.id} : {}), name: `Array ${kind}`, cron: k[2], node: n.node, on: true, system: {apply: "storage-array", config: {array: kind}}};
      await sayPost(b, "Saving", "/api/schedules", body,
        j => `the array's ${kind}: ${j.schedule?.words || ""}; the row is on the Schedules page too`, storageAgain);
      return;
    }
    const body = {action: "storage-array", id: n.node, array: act};
    if (act === "create"){
      body.data = picked("stArrayData"); body.parity = picked("stArrayParity");
      body.fs = $("stArrayFs")?.value || "xfs"; body.policy = $("stArrayPolicy")?.value || "mfs"; body.wipe = !!$("stArrayWipe")?.checked;
      if (!body.data.length || !body.parity.length){ notify("an array takes at least one data disk and one parity disk", true); return; }
      if (body.data.some(d => body.parity.includes(d))){ notify("a disk is data or parity, not both", true); return; }
      const held = heldAmong("stArrayData") + heldAmong("stArrayParity");
      if (held && !body.wipe){ notify(`${held} of the disks picked hold something: tick wipe to take them`, true); return; }
      if (!await askYes(`Make the array?\n\nData, each ${body.fs}:\n${say(body.data).join("\n")}\n\nParity:\n${say(body.parity).join("\n")}\n\nEverything on these disks is gone. Parity is kept by SnapRAID on a schedule, not in real time.`, {title: "Make the array?", verb: "Make it", danger: true})) return;
    } else if (act === "add"){
      body.disk = picked("stArrayAdd")[0] || ""; body.wipe = !!$("stArrayWipe2")?.checked;
      if (!body.disk){ notify("pick the disk to add", true); return; }
      if (heldAmong("stArrayAdd") && !body.wipe){ notify("the disk picked holds something: tick wipe to take it", true); return; }
      if (!await askYes(`Add ${say([body.disk])[0]} to the array as its next data disk? Everything on it is gone, and the parity is synced after.`, {title: "Add the disk?", verb: "Add it", danger: true})) return;
    } else if (act === "replace"){
      body.which = b.dataset.which;
      const free = (n.disks || []).filter(d => !d.system && !(d.parts || []).some(p => p.holds && p.holds !== "nothing") && (!d.holds || d.holds === "nothing"));
      const choice = await ask({title: `Replace ${body.which}`, text: `The disk that takes the slot ${body.which}; it is wiped, then ${body.which[0] === "d" ? "its files are rebuilt from parity" : "the parity is rebuilt on it"}, which takes hours.`,
                                choices: free.map(d => ({label: say([d.name])[0], value: d.name}))});
      if (!choice) return;
      body.new = choice;
    } else if (act === "verify"){
      const how = await ask({title: "Check the parity?", text: "Every block of every data disk is read back against the parity: hours for a large array, the disks busy throughout. What differs is counted; it is corrected only if you ask for that here, and the count is said before anything is written.",
                             choices: [{label: "Check", value: "check"}, {label: "Check and correct", value: "correct"}]});
      if (!how) return;
      body.correct = how === "correct";
    } else if (act === "destroy"){
      if (!await askTyped("Destroy the array?\n\nIt is unmounted and forgotten; every data disk keeps its files, readable on any Linux, and the parity disks are left as they are.",
                          "array", {verb: "Destroy", label: "Type array to go on", refused: "the word typed is not array; nothing destroyed"})) return;
      body.confirm = "array";
    }
    busyFor(b, act);
    await sayPost(null, "", "/api/v1/nodes", body, storageJobSaid(n, act, "the job runs on the machine; its log is on the Jobs page and the page follows the next check-in"), storageAgain);
  }));
}

// Other disks and shares: a USB or eSATA disk here, or a
// remote SMB share or NFS export, mounted at /mnt/other/NAME as a backup
// target or a source to copy in, never pooled. The record is the
// controller's; the machine's agent mounts what it says within a minute,
// and Eject turns a row off so the disk is unmounted before it is pulled.
function storageOther(n){
  if (!n.own) return "";
  const admin = !!state?.admin && n.may_measure;
  const why = !n.live ? ND_UNREACHED : "";
  const recs = (n.extmounts || []).filter(r => !going(`storage:mount:${r.id}`)), live = n.ext_mounts || [];
  const kindWord = {disk: "a disk here", smb: "an SMB share", nfs: "an NFS export"};
  const rows = recs.map(r => {
    const st = live.find(x => x.id === r.id) || {};
    const src = r.kind === "disk" ? r.source : r.kind === "smb" ? `\\\\${r.host}\\${r.path}` : `${r.host}:${r.path}`;
    // Off in the record and still mounted on the machine is not unmounted
    // yet: safe to pull is said only once the machine says it let go.
    const pill = !r.on && st.mounted ? `<span class="pill note">unmounting</span>`
      : !r.on ? `<span class="pill">unmounted${r.kind === "disk" ? ", safe to pull" : ""}</span>` : st.mounted ? `<span class="pill ok">mounted</span>`
      : r.kind === "disk" && st.present === false ? `<span class="pill warn">not plugged in</span>` : `<span class="pill warn">not mounted yet</span>`;
    const pct = st.size_mb ? (st.used_mb || 0) / st.size_mb * 100 : 0;
    return `<div class="row stack2 stother${st.error && r.on ? " bad" : ""}" data-extmount="${esc(r.id)}"><div class="grow">
      <div class="name">${esc(r.name)} ${pill}${r.ro ? ` <span class="pill">read-only</span>` : ""} <span class="dim">${esc(kindWord[r.kind] || r.kind)}</span></div>
      <div class="sub"><code>/mnt/other/${esc(r.name)}</code> from <code>${esc(src)}</code>${r.kind === "smb" ? ` as ${esc(r.user || "a guest")}` : ""}</div>
      ${st.mounted ? `<div class="ndmeters">${meter("used", pct, `${sgb(st.used_mb)} / ${sgb(st.size_mb)}`, `${sgb((st.size_mb || 0) - (st.used_mb || 0))} free`)}</div>` : ""}
      ${st.error && r.on ? `<div class="sub bad">${esc(st.error)}</div>` : ""}
      </div>${admin && !why ? `<span class="acts"><button type="button" data-stother="${r.on ? "off" : "on"}" data-id="${esc(r.id)}" title="${r.on ? "unmount it, so it is safe to pull or to take elsewhere" : "mount it again"}">${r.on ? (r.kind === "disk" ? "Eject" : "Unmount") : "Mount"}</button>${actMore([
        `<button type="button" class="danger" data-stother="remove" data-id="${esc(r.id)}" title="unmounted and forgotten; nothing on it is touched">Remove</button>`], true)}</span>` : ""}</div>`;
  }).join("");
  const spare = (n.disks || []).filter(d => !d.system && (d.removable || d.tran === "usb" || (d.parts || []).some(p => /not mounted/.test(p.holds || "")) || /not mounted/.test(d.holds || "")));
  const form = !admin || why ? "" : `<div class="field stnewother">${formBox({groups: [{head: "Mount a disk or a share", says: "By itself: a backup target, or a source to copy in. Nothing on it is changed; it is never pooled.", fields: [
      formField("stOtherKind", "What", `<select id="stOtherKind"><option value="disk">a disk plugged in here (USB, eSATA)</option><option value="smb">an SMB share on another machine</option><option value="nfs">an NFS export on another machine</option></select>`),
      formField("stOtherName", "Name", `<input type="text" id="stOtherName" placeholder="backup" maxlength="31" autocomplete="off" spellcheck="false">`),
      formField("stOtherDisk", "Disk", `<select id="stOtherDisk">${spare.length ? optionList(spare.map(d => [d.name, `${d.name}: ${d.model || "unnamed"}, ${humanBytes((d.size_mb || 0) * 1048576)}, serial ${d.serial || "none"}`]), spare[0].name) : `<option value="">no disk here is spare</option>`}</select>`, {wide: true, attrs: `data-stotherk="disk"`}),
      formField("stOtherHost", "Host", `<input type="text" id="stOtherHost" placeholder="nas.local or 192.168.1.20" data-ph-short="host" autocomplete="off" spellcheck="false">`, {hidden: true, attrs: `data-stotherk="smb nfs"`}),
      formField("stOtherPath", "Share", `<input type="text" id="stOtherPath" placeholder="media" autocomplete="off" spellcheck="false">`, {hidden: true, attrs: `data-stotherk="smb nfs"`}),
      formField("stOtherUser", "User", `<input type="text" id="stOtherUser" placeholder="leave empty for a guest" data-ph-short="optional" autocomplete="off" spellcheck="false">`, {hidden: true, attrs: `data-stotherk="smb"`}),
      formField("stOtherPass", "Password", `<input type="password" id="stOtherPass" autocomplete="new-password">`, {hidden: true, attrs: `data-stotherk="smb"`}),
      `<div class="fcell fwide"><label class="ndcap"><input type="checkbox" id="stOtherRo"> read-only</label></div>`]}],
    foot: [`<button type="button" class="primary" data-stother="set">Mount it</button>`]})}</div>`;
  const body = `${stWhyHtml(why)}${rows ? `<div class="rows">${rows}</div>` : `<div class="empty">Nothing else mounted${admin ? ": the form below mounts a disk or a share" : ""}.</div>`}${form}`;
  return docSection("storage", "other", "Other disks and shares", recs.length ? `${recs.length}, ${recs.filter(r => (live.find(x => x.id === r.id) || {}).mounted).length} mounted` : "", body);
}
function wireStorageOther(root, n){
  const kind = $("stOtherKind");
  const showKind = (slide = true) => root.querySelectorAll("[data-stotherk]").forEach(f => showBlock(f, f.dataset.stotherk.split(" ").includes(kind.value), slide));
  if (kind){ kind.onchange = () => { showKind(); const pw = root.querySelector(`label[for="stOtherPath"]`); if (pw) pw.textContent = kind.value === "nfs" ? "Path" : "Share"; const p = $("stOtherPath"); if (p) p.placeholder = kind.value === "nfs" ? "/export/media" : "media"; }; showKind(false); }
  root.querySelectorAll("[data-stother]").forEach(b => b.onclick = () => pressing(b, async () => {
    const act = b.dataset.stother;
    let body;
    if (act === "set"){
      const k = kind?.value || "disk";
      body = {action: "set", kind: k, name: ($("stOtherName")?.value || "").trim(), ro: !!$("stOtherRo")?.checked};
      if (k === "disk"){
        const d = (n.disks || []).find(x => x.name === $("stOtherDisk")?.value);
        if (!d){ notify("pick the disk to mount", true); return; }
        body.source = d.by_id || "";
        if (!body.source){ notify(`${d.name} has no by-id link the machine lists; a virtual disk cannot be mounted this way`, true); return; }
      } else {
        body.host = ($("stOtherHost")?.value || "").trim(); body.path = ($("stOtherPath")?.value || "").trim();
        if (k === "smb"){ body.user = ($("stOtherUser")?.value || "").trim(); body.password = $("stOtherPass")?.value || ""; }
      }
      if (!body.name){ notify("a mount takes a name: its folder under /mnt/other", true); return; }
    } else if (act === "remove"){
      if (!await askYes("Forget this mount? It is unmounted first; nothing on it is touched.", {title: "Remove the mount?", verb: "Remove", danger: true})) return;
      await storageForget(`mount:${b.dataset.id}`, "/api/extmounts", {action: "remove", id: b.dataset.id}, "forgotten", b.closest(".row, tr"));
      return;
    } else body = {action: act, id: b.dataset.id};
    busyFor(b, act);
    await sayPost(null, "", "/api/extmounts", body,
      {set: "recorded: the machine mounts it within a minute", remove: "forgotten", off: "unmounted within a minute: the row says when it is safe to pull", on: "mounted within a minute"}[act],
      storageAgain);
  }));
}

// Backups: a folder here copied to another place by rsync,
// each run a dated folder hard-linked to the one before, the oldest pruned
// past what is kept; Run now, a daily or weekly schedule (the Schedules
// page's row), the last run from the census, and a form for a new one.
function storageBackups(n){
  if (!n.own) return "";
  const admin = !!state?.admin && n.may_measure;
  const why = !n.live ? ND_UNREACHED : "";
  const recs = (n.backups || []).filter(r => !going(`storage:backup:${r.id}`)), live = n.store_backups || [], scheds = storageScheds(n).filter(x => x.backup);
  const places = [...(n.pools || []).map(p => [p.mount, `the pool ${p.name} (${p.mount})`]).filter(x => x[0]),
                  ...(n.array?.mounted ? [[n.array.mount || "/mnt/array", `the array (${n.array.mount || "/mnt/array"})`]] : []),
                  ...(n.extmounts || []).filter(m => (n.ext_mounts || []).find(x => x.id === m.id)?.mounted).map(m => [`/mnt/other/${m.name}`, `${m.name} (/mnt/other/${m.name})`]),
                  ["/var/lib/aerieos-controller", "the controller's state"]];
  const rows = recs.map(r => {
    const st = live.find(x => x.id === r.id || x.name === r.name) || {};
    const sch = scheds.find(x => x.backup === r.name);
    const pill = !st.last_at ? `<span class="pill">never run</span>` : st.ok ? `<span class="pill ok">last run ${esc(ago(st.last_at))}</span>` : `<span class="pill bad">failed ${esc(ago(st.last_at))}</span>`;
    return `<div class="row stack2 stbackup${st.last_at && !st.ok ? " bad" : ""}" data-backup="${esc(r.id)}"><div class="grow">
      <div class="name">${esc(r.name)} ${pill}${sch ? ` <span class="pill${sch.on ? " ok" : ""}">${esc(sch.words || "scheduled")}${sch.on ? "" : ", off"}</span>` : ""}</div>
      <div class="sub"><code>${esc(r.source)}</code> to <code>${esc(r.dest)}/${esc(r.name)}</code>, ${r.keep} run${r.keep === 1 ? "" : "s"} kept${st.size_mb ? ` · ${esc(humanBytes(st.size_mb * 1048576))} in ${st.runs} run${st.runs === 1 ? "" : "s"}` : ""}${st.took_s ? ` · the last took ${st.took_s < 120 ? `${st.took_s} s` : `${Math.round(st.took_s / 60)} min`}` : ""}</div>
      ${st.error && !st.ok ? `<div class="sub bad">${esc(st.error)}</div>` : ""}
      </div>${admin && !why ? `<span class="acts"><button type="button" data-stbackup="run" data-name="${esc(r.name)}">Run now</button>${actMore([
        `<button type="button" data-stbackup="daily" data-name="${esc(r.name)}">${sch ? "Schedule: daily at 4:00" : "Schedule daily at 4:00"}</button>`,
        `<button type="button" data-stbackup="weekly" data-name="${esc(r.name)}">Schedule weekly, Sundays at 4:00</button>`,
        sch ? `<button type="button" data-stsnapsched="${esc(sch.id)}">Remove the schedule</button>` : "",
        `<button type="button" class="danger" data-stbackup="remove" data-id="${esc(r.id)}" title="forgotten here; the runs already copied stay where they are">Remove</button>`], true)}</span>` : ""}</div>`;
  }).join("");
  // A pool of one disk has no redundancy (an SSD pool holding
  // the hot data): where the array stands, one press makes its nightly
  // backup there, and a dead disk is restored from last night's.
  const lone = (n.pools || []).filter(p => p.mount && (p.vdevs || []).length === 1 && (p.vdevs[0].disks || []).length === 1 && p.vdevs[0].type !== "mirror"
                                        && !recs.some(r => r.source === p.mount));
  const presets = !admin || why || !n.array?.mounted || !lone.length ? "" : `<div class="field"><div class="hint">A pool of one disk has nothing to fall back on: nightly to the array, and a dead disk is restored from last night's run.</div>
      <div class="actbar"><span class="sp"></span>${lone.map(p => `<button type="button" data-stbackup="nightly" data-pool="${esc(p.name)}" data-mount="${esc(p.mount)}">Back up ${esc(p.name)} to the array nightly</button>`).join("")}</div></div>`;
  const form = !admin || why ? "" : `${presets}<div class="field stnewbackup">${formBox({groups: [{head: "A new backup", says: "To a folder on another pool, the array, a disk or a share. Each run is whole and shares what did not change.", fields: [
      formField("stBackupName", "Name", `<input type="text" id="stBackupName" placeholder="media" maxlength="31" autocomplete="off" spellcheck="false">`),
      formField("stBackupKeep", "Keep", `<input type="number" id="stBackupKeep" min="1" max="365" value="7">`, {short: true}),
      formField("stBackupSrc", "Copy", `<input type="text" id="stBackupSrc" list="stBackupPlaces" placeholder="${esc(places[0]?.[0] || "/mnt/tank/media")}" autocomplete="off" spellcheck="false">`),
      formField("stBackupDest", "To", `<input type="text" id="stBackupDest" list="stBackupPlaces" placeholder="/mnt/other/backup" autocomplete="off" spellcheck="false">
        <datalist id="stBackupPlaces">${places.map(([v, w]) => `<option value="${esc(v)}">${esc(w)}</option>`).join("")}</datalist>`)]}],
    foot: [`<button type="button" class="primary" data-stbackup="set">Add the backup</button>`]})}</div>`;
  const body = `${stWhyHtml(why)}${rows ? `<div class="rows">${rows}</div>` : `<div class="empty">No backup yet${admin ? ": the form below adds one" : ""}.</div>`}${form}`;
  const bad = recs.filter(r => { const st = live.find(x => x.name === r.name) || {}; return st.last_at && !st.ok; }).length;
  return docSection("storage", "backups", "Backups", recs.length ? `${recs.length}${bad ? `, ${bad} failed` : ""}` : "", body, {cls: bad ? "bad" : ""});
}
function wireStorageBackups(root, n){
  root.querySelectorAll("[data-stbackup]").forEach(b => b.onclick = () => pressing(b, async () => {
    const act = b.dataset.stbackup;
    if (act === "set"){
      const body = {action: "set", name: ($("stBackupName")?.value || "").trim(), source: ($("stBackupSrc")?.value || "").trim(), dest: ($("stBackupDest")?.value || "").trim(), keep: parseInt($("stBackupKeep")?.value || "7", 10)};
      if (!body.name || !body.source || !body.dest){ notify("a backup takes a name, a folder to copy and where its runs go", true); return; }
      await sayPost(b, "Adding", "/api/storebackups", body, "added: Run now copies it, or give it a schedule", storageAgain);
      return;
    }
    if (act === "remove"){
      if (!await askYes("Forget this backup? The runs already copied stay where they are.", {title: "Remove the backup?", verb: "Remove", danger: true})) return;
      await storageForget(`backup:${b.dataset.id}`, "/api/storebackups", {action: "remove", id: b.dataset.id}, "forgotten", b.closest(".row, tr"));
      return;
    }
    if (act === "nightly"){
      // The record and its schedule in one press: the pool to the array's
      // backups folder, seven nights kept, daily at 4:00.
      const name = `pool-${b.dataset.pool}`;
      busy(b, "Adding");
      const j = await postJSON("/api/storebackups", {action: "set", name, source: b.dataset.mount, dest: `${n.array.mount || "/mnt/array"}/backups`, keep: 7});
      if (j.error){ notify(j.error, true); await refresh(); return; }
      const k = await postJSON("/api/schedules", {action: "save", name: `Backup ${name}`, cron: "0 4 * * *", node: n.node, on: true,
                                                        system: {apply: "storage-backup", config: {name}}});
      notify(k.error || `${b.dataset.pool} is backed up to the array nightly at 4:00; Run now takes the first copy`, !!k.error);
      await refresh(); return;
    }
    if (act === "daily" || act === "weekly"){
      const was = (n.snapshot_schedules || []).find(x => x.backup === b.dataset.name);
      const body = {action: "save", ...(was ? {id: was.id} : {}), name: `Backup ${b.dataset.name}`, cron: act === "daily" ? "0 4 * * *" : "0 4 * * 0", node: n.node, on: true,
                    system: {apply: "storage-backup", config: {name: b.dataset.name}}};
      await sayPost(b, "Saving", "/api/schedules", body,
        j => `${b.dataset.name}: ${j.schedule?.words || act}; the row is on the Schedules page too`, storageAgain);
      return;
    }
    await sayPost(b, "Copying", "/api/v1/nodes", {action: "storage-backup", id: n.node, name: b.dataset.name},
      storageJobSaid(n, "copying", "the job runs on the machine; its log is on the Jobs page and the row follows the next check-in"), storageAgain);
  }));
}

function storageProjects(n, where){
  const rows = [...(n.projects || [])];
  if (n.other) rows.push({name: "other spaces", other: true, ...n.other});
  if (!rows.length) return `<div class="empty">no space's folders here yet</div>`;
  // The ones holding nothing here are one line, not a row of "none" each:
  // four of five read none / 0 MB on a node that held one project.
  const empty = rows.filter(r => !r.other && !r.total);
  const shown = rows.filter(r => r.other || r.total);
  const cols = where.filter(w => shown.some(r => r[w]));
  // A table (the tables rule): a head naming the columns at a
  // desk, and on a phone each cell its column's word beside its number,
  // since a column of bare numbers under a name said nothing. An
  // empty cell says so.
  const tcols = [{label: "Space"}, ...cols.map(w => ({label: w, num: true})), {label: "total", num: true}];
  const tail = empty.length ? `<div class="field stnone"><div class="sub">${esc(andList(empty.map(r => projLabel(r.name))))} hold${empty.length === 1 ? "s" : ""} nothing here</div></div>` : "";
  if (!shown.length) return tail;
  return tblWrap(tcols, shown.map(r => `<div class="row stack2 stproj${r.other ? " dim" : ""}">${tblLine(tcols, [
      `<span class="name">${r.other ? "other spaces <span class=\"dim\">· ones you cannot see</span>" : esc(projLabel(r.name))}</span>`,
      ...cols.map(w => r[w] ? sgb(r[w]) : `<span class="dim">none</span>`), `<b>${sgb(r.total)}</b>`])}</div>`).join(""), "sttbl") + tail;
}

// Each project's virtual phones on the node, largest first,
// whoever's they are among the projects this account sees: measured here,
// removed on the Emulator page, the page that manages them.
function storagePhones(n){
  const rows = [...(n.phones || [])].sort((a, b) => (b.mb || 0) - (a.mb || 0));
  const cols = [{label: "Phone"}, {label: "Space"}, {label: "Account"}, {label: "last started"},
                {label: "snapshot", num: true}, {label: "size", num: true}];
  return `<div class="field"><div class="hint">Each is removed on the ${pageLink("emulator", "Emulator page")}, with this node picked.</div></div>`
    + tblWrap(cols, rows.map(p => `<div class="row stack2 stphone">${tblLine(cols, [
      `<span class="name">${esc(p.name)}</span>${p.running ? ` <span class="pill ok">running</span>` : ""}`,
      esc(projLabel(p.project)), `<span class="dim">${esc(p.uid === state?.uid ? "yours" : p.uid || "the session account")}</span>`,
      p.running ? "now" : p.ran ? esc(ago(p.ran)) : `<span class="dim">never</span>`,
      p.snap_mb ? sgb(p.snap_mb) : `<span class="dim">none</span>`,
      p.mb === null || p.mb === undefined ? `<span class="dim">?</span>` : sgb(p.mb)])}</div>`).join(""), "sttbl");
}

// Measure now, the page's upkeep, on the head's action row under its facts,
// as a node's own buttons are on the Nodes page: the
// walk's numbers arrive with the node's census, which the page follows, so
// it has no Refresh.
// Given GHOST, the placeholder's: there and dead until the node is known.
function storageMeasureBtn(n){
  if (n === GHOST) return storageMay ? `<button type="button" disabled>Measure now</button>` : "";
  if (!n || !storageMay || n.may_measure === false) return "";
  return `<button type="button" data-stmeasure="${esc(n.node)}" ${n.live ? "" : "disabled"} title="${
    n.live ? "walk the disks now; the next report brings the numbers" : "the node is not answering"}">Measure now</button>`;
}
// What the tab says about one node: the state row, then its disks. Given
// null, the placeholder (drawn by the page's own
// code so it cannot drift): the same bands and By project, shimmering where
// the node's numbers go.
function storageBody(n, where){
  // Where its stores are set, a fact of the head's
  // (no loose words at a page's top).
  // A fact's value is short, as a node's head's are, never a sentence.
  const byProject = (count, body) => docSection("storage", "projects", "By space", count,
    `<div class="field"><div class="hint">What each space's folders hold${n ? ` on ${esc(n.name)}` : ""}.${helpIcon("Its synced copy, build cache, artifacts, dev instance data, emulators and the accounts' build caches.")}</div></div>
      ${body}`);
  if (!n) return `${pageHead({cls: "toolstate", line: [{value: GHOST, label: ""}], actions: storageMeasureBtn(GHOST)})}${skRows(2)}${byProject("", skRows(3))}`;
  const age = !n.measured ? "not measured yet"
    : n.age_s < 3600 ? `measured ${Math.round(n.age_s / 60)} min ago` : `measured ${Math.round(n.age_s / 3600)} h ago`;
  // A state is a pill (the voices rule); when it was measured is a fact.
  // ...said once, on the line, where it was a pill as well.
  const pill = "";
  // The walk as a head's facts, and
  // the memory AerieOS's work is kept to there.
  const fence = !("fence" in n) || !n.fence ? "" : `${humanBytes(n.fence[0] * 1048576)}, ${humanBytes(n.fence[1] * 1048576)} in use`;
  // Not fenced is a warning, said as one over the head, not as a fact.
  const unfenced = "fence" in n && !n.fence
    ? `<div class="field"><div class="notice warn">AerieOS's work on ${esc(n.name || "this node")} is not fenced from the system's memory: run its setup again.</div></div>` : "";
  // When it was measured, and how often, on the line; the memory
  // AerieOS's work is held to and where stores are set at the page's foot.
  const head = pageHead({pills: pill, cls: "toolstate", line: [n.measured ? {text: age} : {text: age, tone: "warn"},
    {text: n.measured ? "walked every hour" : "walked every hour, the first an hour after start"}], actions: storageMeasureBtn(n)});
  const foot = `<div class="field"><div class="hint">${fence ? `AerieOS's work here is held to ${esc(fence)}. ` : ""}Stores are set on ${pageLink("nodes", "the Nodes page")}.</div></div>`;
  return `<div data-stnode="${esc(n.node)}">
    ${unfenced}${head}
    ${storageMachineDisks(n)}
    ${storagePools(n)}
    ${storageArray(n)}
    ${storageAdopt(n)}
    ${storageSnapshots(n)}
    ${storageShares(n)}
    ${storageOther(n)}
    ${storageBackups(n)}
    ${storageDisks(n)}
    ${byProject(`${(n.projects || []).length} space${(n.projects || []).length === 1 ? "" : "s"}`, storageProjects(n, where))}
    ${(n.phones || []).length ? docSection("storage", "phones", "Phones", `${n.phones.length}, ${sgb(n.phones.reduce((a, p) => a + (p.mb || 0), 0))}`, storagePhones(n)) : ""}
    ${n.slow?.length ? `<div class="field"><div class="hint warn">Not measured in time: ${esc(n.slow.join(", "))}. A slow share; the next walk tries again.</div></div>` : ""}
    ${foot}
  </div>`;
}

// The old system's disks: the section This machine draws,
// on the Storage page of the machine they are in (the controller's own),
// with the same Check, Adopt, Release and shares, folded as Storage's are.
function storageAdopt(n){
  const own = ownMachine();
  if (!own || own.id !== n.node) return "";
  const p = adoptParts(own);
  return p ? docSection("storage", p.id, p.title, p.status, p.body, p.opts) : "";
}

function renderStorageInto(i){
  const d = docSurface(i, "storage");
  if (!d) return;
  if (storageList === null){
    // The page's own bar and body, given nothing.
    d.setBar("");
    drawHTML(d.list, skTpl(storageBody(null)));
    loadStorage();
    return;
  }
  // The Machines header picks from the node list: a node this
  // page knows that the list does not yet (one just enrolled) is read in.
  const known = new Set((nodesList || []).map(n => n.id));
  const missing = (storageList || []).filter(n => !known.has(n.node) && !storageAskedNodes.has(n.node));
  if (missing.length){ missing.forEach(n => storageAskedNodes.add(n.node)); loadNodes(); }
  if (storageErr){
    drawHTML(d.list, readFailed(storageErr));
    wireReadAgain(d.list, () => loadStorage());
    return;
  }
  const where = ["workspace", "cache", "artifacts", "appdata", "emulator", "builds"];
  const n = storagePick();
  // The node is the group header's and Measure now the head's, so
  // the page's own bar has nothing to carry.
  d.setBar("");
  patch(d.list, n ? storageBody(n, where)
    : nodeLacks("storage", storageNode, "its disks, pools and shares") || noNodeYet("the disks measured here are a node's"));
  wireStorageTab(d.el);
  if (n) wireStorageShares(d.el, n);
  if (n) wireStoragePools(d.el, n);
  if (n) wireStorageSnapshots(d.el, n);
  if (n) wireStorageArray(d.el, n);
  if (n && storageAdopt(n)) wireAdopt(d.el);
  if (n) wireStorageOther(d.el, n);
  if (n) wireStorageBackups(d.el, n);
}

function wireStorageTab(root){
  // Its sections fold as every page's do: one open at a time on a phone,
  // sliding, where they snapped and stood open together.
  wireSections(root);
  root.querySelectorAll("[data-stdisk]").forEach(c => c.onclick = () => chipMove(
    () => document.querySelector(".pane .doc.on .storagetab") || root, ".sect", () => {
    storageDisk = c.dataset.stdisk; readMoved("storage"); drawPanes();
  }));
  root.querySelectorAll("[data-stprune]").forEach(a => a.onclick = e => {
    e.preventDefault();
    sectOpen["docker:images"] = true;
    openDockerOn(a.dataset.stprune);
  });
  root.querySelectorAll("[data-stmeasure]").forEach(b => b.onclick = async () => {
    await sayPost(b, "Asking", "/api/storage", {action: "measure", node: b.dataset.stmeasure},
      "measuring: the numbers arrive with the node's next report, in a minute or so", () => loadStorage());
  });
}
