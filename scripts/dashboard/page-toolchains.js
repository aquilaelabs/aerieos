// The toolchain store's state and verbs, shared by the Library (what the
// catalog offers), the Installed page (what the node holds) and the pack
// dialogs: the read of a node's store (/api/toolchains), the jobs it
// runs one at a time, queued behind each other (tcAct: install, remove, check, the system packages, abort),
// the lines a toolchain's row says (its terms, system packages, what it
// needs, how its download was checked), where a row stands and the presses
// the two pages share, the machine's own rows (the NVIDIA
// driver and the container toolkit) and the tool pack dialog. Not a
// page: the Toolchains page it was went, the Library in its place.
//
// Loaded BEFORE the page's own script, so everything here is a declaration
// and nothing runs at load.

// ---- toolchains --------------------------------------------------------
// An install is a job on the node, read back here as it runs, so a page
// keeps saying what it is doing rather than waiting on a request that
// cannot return.

"use strict";

let toolchains = null;

// The sizes are measured by a worker on the server, so the first draw after
// an install (or after a restart) carries the catalog's estimates and the
// real numbers land a moment later. One follow-up ask while that is true,
// not a poll: the flag clears when the measurement finishes, and nothing else
// on this tab changes on its own.
let tcSizeTimer = null;
function loadToolchains(){
  return reading("toolchains", async () => {
    if (nodesList === null || nodesStale) await nodesKnown();
    if (!tcPick()){
      toolchains = {nonode: true};
      clearTimeout(tcSizeTimer); tcSizeTimer = null;
      return;
    }
    // A reply is kept while it is still about the node on show; reading
    // lands every other one in the order asked, since dropping each reply
    // a later ask had overtaken was a livelock on a loaded box: the revision
    // watch, the sizing timer and the settling poll each ask again, and when
    // they asked faster than one read came back, the page sat on its
    // template, and Forward to a node never said what it held.
    const node = tcNode;
    const got = await getJSON("/api/toolchains" + (node !== "local" ? `?node=${encodeURIComponent(node)}` : ""));
    if (tcNode !== node) return;
    toolchains = got;
    clearTimeout(tcSizeTimer); tcSizeTimer = null;
    // The sizes a worker measures land without a job: one follow-up while
    // they do. A row's own install is a job, read on the jobs revision.
    if (toolchains && toolchains.sizing) tcSizeTimer = setTimeout(loadToolchains, 1500);
  });
}

// The animated ellipsis. One counter for the tab, ticked on its own timer and
// written straight into the spans, so the once-a-second redraw neither
// restarts it nor resets it: a rebuild simply renders the count it is on.
let tcDots = 0, tcDotsTimer = null;
// Every animated ellipsis on the page, not just the toolchain rows': the
// Projects card grew one when clones moved to a background job, and two
// tickers running at different phases would read as a fault.
// Which node's store is read: the Library's and the Installed page's node,
// which each set here before they read. Empty until tcPick() chooses one,
// and empty when there is none to choose: toolchains are installed on
// NODES (roadmap #26), and this container is never offered: what it keeps is
// the Playwright browsers its boot hook put on its store for aerie capture shot.
// "local" is still what that installer is called (`aerie toolchains install`
// from a shell and the suite address it) but no page sets it.
let tcNode = "";

// The node the store is read for: the one a page showed last (remembered
// in this browser), else the first live agent node, else nothing. Re-asked
// on every load, so a node retired under a page is not read as if it were
// still there.
function tcPick(){
  const live = liveAgents();
  if (tcNode === "local") return tcNode;
  let want = tcNode;
  if (!live.some(n => n.id === want)) want = live[0]?.id || "";
  tcNode = want;
  return tcNode;
}

function tcTickDots(){
  const spans = document.querySelectorAll(".dots");
  if (!spans.length){ clearInterval(tcDotsTimer); tcDotsTimer = null; return; }
  tcDots = (tcDots + 1) % 4;
  // Only the ones on show are written: a page left behind
  // with a job still running there was written to every 400 ms. Kept going
  // while any is on the page, so that page's dots move again when it is.
  const dots = ".".repeat(tcDots);
  spans.forEach(e => { if (e.checkVisibility?.({ visibilityProperty: true }) ?? true) e.textContent = dots; });
}

// What a row pulls onto the picked machine from its own package manager,
// named, so which tool needed which library is on the row before Install
// rather than in a job log after it. Held ones say which are missing here.
// Whether the picked node was provisioned as a sandbox, which is the one
// condition the server takes a sysdeps action under (toolchains.py); read
// off the payload each draw so the row's repair and the tab's banner agree.
let tcSandboxNow = false;
function tcSystemLine(p, managed){
  const sys = p.system;
  if (!sys?.names?.length) return "";
  const n = sys.names.length, plural = n === 1 ? "" : "s";
  const miss = sys.missing || [];
  // An entry naming alternatives ("libasound2t64|libasound2") is whichever
  // this machine's release carries; a missing one is already the one it takes.
  const show = (miss.length ? miss : sys.names).map(x => x.split("|").join(" or "));
  const list = show.length <= 6 ? esc(show.join(", "))
    : `${esc(show.slice(0, 4).join(", "))}<details class="tcsysl"${sectAttr(`toolchains:sysl:${tcNode}|${p.name}`)}><summary> and ${show.length - 4} more</summary>, ${
        esc(show.slice(4).join(", "))}</details>`;
  const head = !p.installed ? `Installs ${n} system package${plural} with it here (${esc(sys.manager)})`
    : miss.length ? `${miss.length} of its ${n} system package${plural} missing here (${esc(sys.manager)})${
        managed ? ", installed by itself" : ", for this machine's owner to install"}`
    : `Uses ${n} system package${plural} here (${esc(sys.manager)}), all installed`;
  // The repair, on the row that needs it: one press puts this row's missing
  // packages on the node and leaves the toolchain alone. Only where the
  // agent administers the machine; a guest node's owner installs them.
  const fix = p.installed && miss.length && tcSandboxNow && mayToolchains(tcNode)
    ? ` <button type="button" class="link" data-tcsys="${esc(p.name)}">Install them now</button>` : "";
  return `<span class="sub tcsysd${miss.length ? " warn" : ""}">${head}: ${list}.${fix}</span>`;
}

// A toolchain this one needs that is not on this node: what it runs on was
// removed since, or never arrived. Said on the row, with that row's own
// install one press away.
function tcNeedsLine(p){
  const gone = p.needs_missing || [];
  if (!gone.length) return "";
  return `<span class="sub warn tcneed">Needs ${esc(gone.join(", "))}, which ${gone.length === 1 ? "is" : "are"} not installed here.${
    mayToolchains(tcNode) ? gone.map(n => ` <button type="button" class="link" data-tcneed="${esc(n)}">Install ${esc(n)}</button>`).join("") : ""}</span>`;
}

// What installing a toolchain is under, on its own row (the operator, 7
// Oct): an agreement Install accepts said as one, then the licenses.
function tcTermsLine(p){
  const link = t => t.url ? `<a href="${esc(t.url)}" target="_blank" rel="noreferrer">${esc(t.label)}</a>` : esc(t.label);
  const acc = (p.terms || []).filter(t => t.accept), rest = (p.terms || []).filter(t => !t.accept);
  const lic = rest.filter(t => !tcTermSaid(t)), said = rest.filter(tcTermSaid);
  if (!acc.length && !rest.length) return "";
  return `<span class="sub tcterms">${[acc.length ? `Installing it asks you to accept ${acc.map(link).join(" and ")}.` : "",
    lic.length ? `Licensed: ${lic.map(link).join(", ")}.` : "", ...said.map(link)].filter(Boolean).join(" ")}</span>`;
}
// A term that is a sentence of its own, ending in its period: what a maker
// asks to be shown as written (the attribution its logo is used under),
// said whole after the licenses and never as one of their list.
function tcTermSaid(t){ return /\.$/.test(t.label || ""); }

// How an installed toolchain's download was checked when it was installed:
// against what its publisher states, or not, and why not. Nothing
// for one installed before AerieOS checked.
function tcVerifiedLine(p){
  const v = p.installed ? p.verified : null;
  if (!v) return "";
  return v.algo === "none"
    ? `<span class="sub tcverified">Not checked when it was installed: ${esc(v.where)}</span>`
    : v.algo === "gpg" ? `<span class="sub tcverified">Checked when it was installed: ${esc(v.where)}</span>`
    : `<span class="sub tcverified">Checked when it was installed: its ${esc(v.algo)} matched ${esc(v.where)}</span>`;
}
// An installed pack's receipt (what a pack's
// install downloads from somewhere else had no paper trail): the manifest
// commit the copy here came from, when, how many files landed and how big,
// and one hash over them all. Under it, each thing the receipt shows that a
// person would act on: a copy from an earlier manifest than the one kept
// now, the same manifest having left other files here the time before, and
// another node's copy of the same manifest being another set of files,
// which is what an install that fetches "the latest" looks like. Nothing for
// one installed before receipts were kept.
// What an entry's downloads are held to, as its Details says it in one
// line (one mechanism for every entry, and no
// paragraph where a phrase does): every download pinned, its installer
// pinned with what it fetches by itself in the entry's own sentence, or not
// pinned. Which part of an entry is not held is its author's to read (Look
// and the catalog's check say it), and on this page it was a paragraph.
// "" for an entry that says none (an app, a card from a catalog whose index
// does not carry it).
function tcHeldLine(p){
  const h = p.held;
  if (!h?.word) return "";
  const why = esc(String(h.why || "").replace(/\.+$/, ""));
  if (h.word === "pinned") return `<span class="sub tcheld">Every download is pinned, and its install runs with no network.</span>`;
  if (h.word === "installer") return `<span class="sub tcheld">Its installer is pinned${why ? `; ${why}` : " and downloads the rest itself"}.</span>`;
  return `<span class="sub tcheld">Its downloads are not pinned: what its install fetches is not checked against anything it carries.</span>`;
}

function tcReceiptLines(p){
  const r = p.installed ? p.receipt : null;
  if (!r) return "";
  const short = h => esc(String(h || "").slice(0, 12));
  // A pack's copy came from its manifest at a commit. A toolchain AerieOS
  // ships has no manifest: its receipt is filed under the sha256 its own
  // download was held to, or under nothing where a signature held it.
  const from = p.pack ? ` from manifest <code>${short(r.commit)}</code>` : r.commit ? `, its download <code>${short(r.commit)}</code>` : "";
  const lines = [`<span class="sub tcreceipt">Installed ${esc(flWhen(r.at))}${from}: ${
    r.files === 1 ? "1 file" : `${esc(String(r.files))} files`}, ${esc(flSize(r.bytes))}, receipt <code>${short(r.tree)}</code>.</span>`];
  // What it downloaded was held to what its entry carries (a sha256, or its
  // publisher's signature), and what ran after that ran with no network, or
  // with it on a node that cannot cut it, or with it because its installer
  // downloads the rest by itself and its entry says so (pack format 5).
  const how = (r.downloads || []).some(d => d.held === "signed") ? "its sha256 or its publisher's signature" : "its sha256";
  const said = p.pack || (r.downloads || []).length ? `Its downloads are declared` : "";
  if (r.net === "cut") lines.push(`<span class="sub tcreceipt">${said ? `${said}: each matched ${how}, and its install steps ran with no network.`
    : "Its download was checked, and what it ran after that ran with no network."}</span>`);
  if (r.net === "open") lines.push(`<span class="sub tcreceipt">${said ? `${said} and each matched ${how}, but this node cannot cut the network for a step, so its install steps ran with it.`
    : "Its download was checked, but this node cannot cut the network for a step, so what it ran after that ran with it."}</span>`);
  if (r.net === "online") lines.push(`<span class="sub tcreceipt">${said ? `${said} and each matched ${how}` : "Its download was checked"}; its installer kept the network${
    r.why ? `: ${esc(String(r.why).replace(/\.+$/, ""))}` : ""}.</span>`);
  // A pack's steps had a view of their own, or this node makes none.
  if (r.wall === "walled") lines.push(`<span class="sub tcreceipt">Its install steps ran in a view of their own: only its own folder was theirs to write, and this node's other tools and files were out of their reach.</span>`);
  if (r.wall === "open") lines.push(`<span class="sub tcreceipt">This node gives a pack's steps no view of their own, so its install steps ran as the node's job account does, with that account's files in reach.</span>`);
  if (r.stale) lines.push(`<span class="sub warn tcreceipt">This copy is from an earlier manifest: the one kept now is <code>${short(r.stale)}</code>. Install again takes what that one installs.</span>`);
  if (r.before) lines.push(`<span class="sub warn tcreceipt">The same manifest left other files here the time before (receipt <code>${short(r.before)}</code>): something its install fetches has changed.</span>`);
  if (r.differs?.length) lines.push(`<span class="sub warn tcreceipt">The same manifest left other files on ${esc(r.differs.map(d => d.node).join(", "))} (receipt ${
    r.differs.map(d => `<code>${short(d.tree)}</code>`).join(", ")}): something its install fetches is not pinned.</span>`);
  return lines.join("");
}

// ---- what a row says and does on both pages ---------------------------------
// The Library's card and the Installed page's row are about the same thing
// on the same node, each from its own read of /api/library: the facts and
// the presses the two share are here, and each page keeps its own markup
// around them (a card there, a row here).

// Where a row stands, as the few words at its right: the one shape both
// pages draw them in.
function packState(words, cls = ""){ return `<span class="state${cls ? " " + cls : ""}">${words}</span>`; }
// One of the machine's own two rows, the NVIDIA driver or the container
// toolkit. `absent` is what the page says of one that is not installed:
// nothing on a Library card, whose Install says it, and "not installed" on
// the Installed page's row.
function packMachineState(r, absent = ""){
  const m = r.machine, st = m.state;
  if (!m.managed) return packState("installed by hand on this machine");
  if (r.name === TC_DRIVER) return st === "absent" ? packState(absent) : st === "loaded" ? packState("installed and in use", "ok")
    : packState(st === "nocard" ? "installed, no card now" : st === "leaving" ? "removed, until a restart" : st === "update" ? "updated, needs a restart"
      : m.newer ? "software update available" : "installed, takes the card at a restart", "warn");
  return st === "absent" ? packState(absent) : st === "ready" ? packState(m.driver_loaded ? "ready" : m.driver_next ? "installed, needs a restart" : "installed, needs the driver running", m.driver_loaded ? "ok" : "warn")
    : packState(st === "nocard" ? "installed, no card now" : "installed, Docker not configured", "warn");
}
// A toolchain, a pack or an agent with nothing else to say of it: installed,
// behind what is out, a copy an earlier manifest made, or on a node that
// has not listed its store yet, where nobody knows whether it is there.
function packHeldState(r){
  if (r.installed && !r.update && r.receipt?.stale) return packState("installed from an earlier manifest", "warn");
  if (r.installed) return packState(r.update ? "software update available" : "installed", r.update ? "warn" : "ok");
  if (r.unknown) return packState("not reported by the node yet");
  return packState("");
}
// The version installed, as a pill, or "" where there is none to name: a
// row not installed, and one that is only known to be present.
function packVersionPill(r){
  return r.version && r.version !== "-" && r.version !== "present" ? `<span class="pill" title="installed">${esc(r.version)}</span>` : "";
}
// The pill that says a newer version is out, or "" where none is: the one a
// Library card, an Installed row and a thing's own page wear.
function packOutPill(r){
  return r.update && r.latest ? ` <span class="pill warn" title="update available">${esc(r.latest)} is out</span>` : "";
}
// What a row's running job is doing, in one word, the same on every page
// that draws the row: one already on the node is being updated, whichever
// page pressed it.
function packDoing(r){
  return r.doing === "remove" ? "removing" : r.doing === "check" ? "checking" : r.doing === "deploy" ? "deploying"
    : r.installed ? "updating" : "installing";
}
// What the node's last job said went wrong with a toolchain or a pack, as
// the line under its name, or "": nothing while its own job runs.
// Where that was a refusal because something runs from it, and this person
// may install there: who holds it, and the press that ends those and tries
// again (tcEndHeld).
function packJobErr(r, job, may){
  if (r.running || r.queued || !(r.kind === "toolchain" || r.kind === "pack" || r.kind === "skills") || !job?.errors?.[r.name]) return "";
  const held = may?.install && job.node && job.node !== "local" ? job.held?.[r.name] || [] : [];
  return `<div class="sub bad">${esc(job.errors[r.name])}</div>` + (held.length
    ? `<div class="sub tcheld">Held by ${esc(tcHeldSaid(held))}. <button type="button" data-tcend="${esc(r.name)}" data-tcnode="${esc(job.node)}">End ${held.length === 1 ? "it" : "these"} and ${job.action === "remove" ? "remove" : "update"}</button></div>` : "");
}
// What holds a toolchain, in words: each program, and whose session it is.
function tcHeldSaid(held){
  return held.map(u => u.project ? `${u.what} in ${u.project}'s session` : u.what).join(", ");
}
// The press on a refused row's End these and update: asked once, naming
// what ends, then the refused job (an install or a removal) sent again
// with those to end first. The holders are the ones the page's read of
// that node's last job named.
async function tcEndHeld(b){
  const name = b.dataset.tcend, node = b.dataset.tcnode;
  const job = [lib?.job, inst?.job, entryLib?.job, toolchains?.job]
    .find(j => j && j.node === node && j.held?.[name]);
  const held = job?.held?.[name] || [];
  if (!held.length) return;
  const gone = job.action === "remove", word = gone ? "remove" : "update";
  if (!await askYes("A language server starts again by itself; a build or a test run ended here is lost.",
      {title: `End what holds ${name} and ${word} it?`, verb: `End and ${word}`, danger: true, parts: [
        {head: "Ended on the node", lines: held.map(u => u.project ? `${u.what}, in ${u.project}'s session` : u.what)}]})) return;
  await pressing(b, async () => {
    busy(b, "Ending");
    const j = await postJSON("/api/toolchains", {action: gone ? "remove" : "install", names: [name], node, end: held.map(u => u.pid)});
    if (j.error) notify(j.error, true);
    else notifyJob(j.job, `${gone ? "removing" : "updating"} ${name}`);
    await Promise.all([shown("library") || shown("entry") ? loadLibrary() : null, shown("entry") ? loadEntry() : null,
      shown("installed") || shown("thing") ? loadInstalled() : null]);
  });
}

// What a page's read of a node tells the store's own state. The lines a
// toolchain's and an agent's row say read the node's sandbox flag (Install
// them now on a system line) and this person's plugins and MCP servers there
// (an agent's Yours). tcAct refuses a second job by the record of the one
// running, which the read keeps current: where the store's rows have not
// been read, a stand-in holding the job alone, marked `stub` so nothing
// takes it for the rows (toolchainsFor).
function toolchainsSeen(read){
  tcSandboxNow = !!read.sandbox; agYours = read.yours || {plugins: [], mcp: {}};
  if (toolchains && !toolchains.nonode && !toolchains.error) toolchains.job = read.job;
  else toolchains = {name: read.name, job: read.job, items: [], stub: true};
}
// A node's store with its rows, read first where they are not held. The pack
// dialogs find the pack they open on in the rows (tpOpen), and the stand-in
// a page keeps for the running job has none: taken for them, a kept pack was
// not found, and its Edit or its Manifest update opened as Add your own on
// an empty address.
async function toolchainsFor(node){
  if (!toolchains || toolchains.stub || toolchains.nonode || toolchains.error || tcNode !== node) await loadToolchains();
  return toolchains;
}
// A press on a page acts on that page's own node. The store's verbs act on
// tcNode, which each of the Library and Installed sets when it reads; side
// by side on two nodes, a press on one went to whichever had read last. A
// press says its page's node first: where that is another node than the
// store is on, the store moves to it and its rows are read before anything
// is asked or sent.
async function tcOn(node){
  if (!node || node === tcNode) return;
  tcNode = node; toolchains = null; tcDriverPick = "";
  await loadToolchains();
}

// Deploy a service on a node as a written container, or take it off: the
// build is a job whose row the Containers page has, said when one starts.
function packDeploy(b, node, r, act, after){
  const off = act === "remove";
  return sayPost(b, off ? "Removing" : "Deploying", "/api/library", {action: act, node, pack: r.name},
    j => j.job ? `${off ? "removing" : "deploying"} ${r.label}: its row on the Containers page has the build` : "", after);
}
// ---- tool packs -------------------------------------------------------
// The one dialog the Library's Add tool pack and a pack's Edit open (tpDraw).
// A pack is looked at before it is added: the dialog fetches its manifest at a
// commit and shows what it would download and run, and Add keeps exactly that
// commit.
let tpEdit = null;             // the dialog's pack: "" for Add tool pack, else the name of the pack in Edit
// `from` is where Add takes the pack (a repository, a pasted bbtool.json or
// an uploaded archive of its files); a pack made here edits by the last two.
// `path` and `commit` are the folder and the commit typed beside the
// repository (none: its root, its newest commit); `pointer` is the text of
// a pointer file that filled the three, kept while they stand as it wrote them.
// `appAt` is a sideloaded app kept by its address, opened from its card:
// {id, name, url, path, commit, by, at}, looked at where its repository is now.
let tpForm = {url: "", path: "", commit: "", pointer: "", pointerName: "", seen: null, error: "", busy: "", from: "repo", text: "", file: null, catalog: null, what: "pack", app: null, appAt: null};
const TP_BLANK = () => ({url: "", path: "", commit: "", pointer: "", pointerName: "", seen: null, error: "", busy: "", from: "repo", text: "", file: null, catalog: null, appAt: null,
                         // What is being added: a tool pack, or an app of the person's own (its compose file).
                         what: "pack", app: {id: "", name: "", what: "", port: "", compose: "", editing: ""}});
// The vetted catalog: its index as /api/catalog answers it,
// read when the page opens and on Refresh, never polled.
let tpCatalog = null;
function loadCatalog(fresh){
  return reading("catalog", async () => {
    tpCatalog = await getJSON("/api/catalog" + (fresh ? "?fresh=1" : ""));
    if (tpCatalog.error) tpCatalog = {error: "the catalog: " + tpCatalog.error};
  });
}

// What a pack would install and give a session, from the manifest a look
// fetched: its downloads are its install steps, its verbs the words each
// runs, so the person adding it reads both before Add.
// `offer` is whether Add or Update stands beside it: the plain-http warning
// is about approving what is shown, so it is said only then.
// On an update, `was` is the installed pack's (its verbs' words and its
// install steps): what the new commit changes is said on its line, and a
// verb it drops is listed as gone, so the approval is of the difference.
function tpSeen(seen, was, offer = true){
  const m = seen.manifest, w = a => `<code>${esc(a.join(" "))}</code>`;
  const same = (a, b) => JSON.stringify(a || null) === JSON.stringify(b || null);
  const mark = (now, then) => !was ? "" : then === undefined ? ` <span class="pill warn">new</span>`
    : same(now, then) ? "" : ` <span class="pill warn">changed</span> <span class="sub">was ${w(then)}</span>`;
  const verbs = Object.entries(m.verbs || {}).map(([v, x]) =>
    `<div class="sub">aerie tool ${esc(m.name)} ${esc(v)} ${esc(x.usage || "")} runs ${w(x.run)}${mark(x.run, was?.runs?.[v])}${
      x.about ? `: ${esc(x.about)}` : ""}</div>`).join("")
    + Object.keys(was?.runs || {}).filter(v => !(v in (m.verbs || {})))
      .map(v => `<div class="sub">aerie tool ${esc(m.name)} ${esc(v)} <span class="pill warn">gone</span></div>`).join("");
  const steps = (m.steps || []).map(w).join(", ") + (was && !same(m.steps || [], was.steps || [])
    ? ` <span class="pill warn">changed</span>${(was.steps || []).length ? ` <span class="sub">was ${(was.steps || []).map(w).join(", ")}</span>` : ""}` : "");
  // Its declared downloads as Look answers them (how each is held, and the
  // platform it is for), and the entry's own sentence where its installer
  // keeps the network (pack format 5); a Look from before those is read
  // from the manifest's own list.
  const dls = seen.downloads || (m.fetch || []).map(f => ({...f, held: f.sha256 ? "sha256" : "signed", keys: f.signed?.keys || "", platform: f.platform || ""}));
  const keeps = seen.held?.word === "installer" ? String(seen.held.why || "").replace(/\.+$/, "") : "";
  // Where its steps would run on the node the page is on, as the node says
  // before anything is installed: said for a pack that runs any.
  const ps = toolchains?.steps, on = esc(toolchains?.node_name || "this node");
  const where = !ps || !((m.steps || []).length || m.verify) ? ""
    : ps.wall ? `<div class="sub" data-tpwhere="walled">On ${on} its install steps run in a view of their own: only its own folder is theirs to write, and the node's other tools and files are out of their reach.</div>`
    : `<div class="sub" data-tpwhere="open">${on} gives a pack's steps no view of their own: they run as the node's job account, with that account's files${ps.docker ? " and its Docker access" : ""} in reach.</div>`;
  return `<div class="tpseen">
    <div class="name">${esc(m.label)} <span class="pill">${esc(m.name)}</span> <span class="sub">${seen.here
      ? `as given here, ${seen.nfiles} file${seen.nfiles === 1 ? "" : "s"}` : `at ${esc(seen.commit.slice(0, 12))}`}</span></div>
    ${m.about ? `<div class="sub">${esc(m.about)}</div>` : ""}
    ${(m.unread || []).map(k => `<div class="sub warn" data-tpunread>Not read by this AerieOS: <code>${esc(k)}</code>. A key written for a later version is passed over, and so is a misspelled one.</div>`).join("")}
    ${(m.going || []).map(g => `<div class="sub warn" data-tpgoing>Marked as going: <code>${esc(g.key)}</code>. ${esc(g.instead)}. This AerieOS still reads it.</div>`).join("")}
    <div class="sub">Installs ${seen.here ? "by copying these files to the node" : "by fetching the repository at that commit"}${steps ? `, then running ${steps}` : ""}${
      m.verify ? `, and checks it with ${w(m.verify)}` : ""}; on ${esc((m.platforms || []).join(", "))}.</div>
    ${verbs}
    ${where}
    ${Object.keys(m.system || {}).length ? `<div class="sub">System packages it installs first: ${Object.entries(m.system).map(([k, v]) => `${esc(k)} <code>${esc(v.join(" "))}</code>`).join("; ")}; a node of another package manager is not offered it.</div>` : ""}
    ${(m.fetch || []).length ? `<div class="sub">It declares what it downloads, each held to ${dls.some(f => f.held === "signed") ? "its sha256 or its publisher's signature" : "its sha256"} before its ${
      keeps ? `installer runs, which keeps the network (${esc(keeps)})` : "steps run with no network"}: ${
      dls.map(f => `<code>${esc(f.to)}</code> from <code>${esc(f.url)}</code> (${f.held === "signed" ? `signed, key <code>${esc(f.keys)}</code>` : `<code>${esc(String(f.sha256 || "").slice(0, 12))}</code>`})${
        f.platform ? ` on ${esc(f.platform)}` : ""}`).join("; ")}.${
      was && !same(m.fetch, was.fetch || []) ? ` <span class="pill warn">changed</span>` : ""}</div>`
      : seen.held?.word === "pinned" && (m.steps || []).length ? `<div class="sub">It declares that it downloads nothing: its install steps run with no network.</div>`
      : keeps ? `<div class="sub">Its installer keeps the network: ${esc(keeps)}.</div>`
      : (m.steps || []).length ? `<div class="sub">It declares no downloads: what its install steps fetch is not checked, and its receipt on a node says what landed.</div>` : ""}
    ${(m.touches?.hosts || []).length ? `<div class="sub">Its install fetches from ${m.touches.hosts.map(h => `<code>${esc(h)}</code>`).join(", ")}.</div>` : ""}
    ${(m.works_with || []).length ? `<div class="sub">It works with AerieOS ${esc(m.works_with.join(", "))}.</div>` : ""}
    ${m.pack_agent ? `<div class="sub">It brings a coding agent, ${esc(m.pack_agent.name || m.name)} (<code>${esc(m.pack_agent.command || "")}</code>), handed the briefing and held by AerieOS's guards through its own hooks.${
      tpForm?.catalog ? "" : " A pack added here offers its agent only where Controller settings, under Vetted catalog, says to offer coding agents from packs added here: nobody vetted this one."}</div>` : ""}
    ${m.touches?.root ? `<div class="hint warn">It needs root on the node to install: only an administrator adds it.</div>` : ""}
    ${(m.terms || []).length ? `<div class="sub">${(link => [m.terms.some(t => !tcTermSaid(t)) ? `Under ${m.terms.filter(t => !tcTermSaid(t)).map(link).join(", ")}.` : "",
      ...m.terms.filter(tcTermSaid).map(link)].filter(Boolean).join(" "))(t => /^https?:\/\//i.test(t.url || "")   // a web address and nothing else: this one is the pack's own word, read before anything is approved
        ? `<a href="${esc(t.url)}" target="_blank" rel="noopener">${esc(t.label)}</a>` : esc(t.label))}</div>` : ""}
    ${seen.guidance ? `<div class="sub">Comes with guidance a session reads as <code>aerie help tool-${esc(m.name)}</code>.</div>` : ""}
    ${seen.plain && offer ? `<div class="hint warn">Fetched over plain http: what Add keeps is this commit, checked by its hash, but read what it runs here before you add it.</div>` : ""}
  </div>`;
}

// An app of the person's own (the Library's Add your own): a
// compose file with the blanks New container fills, its id, name, what it
// is and its port; Look checks it the way the catalog's apps are held (every
// image pinned, no blank but the known ones) and says what it would run;
// Add keeps it at tier sideloaded, and it is offered as any app is.
function tpAppCells(f){
  const a = f.app, ed = !!a.editing;
  return [
    formField("tpAppName", "Name", `<input id="tpAppName" value="${esc(a.name)}" maxlength="60" autocomplete="off" placeholder="Notes">`, {help: "what the card says"}),
    formField("tpAppId", "Id", `<input id="tpAppId" value="${esc(a.id)}" maxlength="32" autocomplete="off" spellcheck="false" placeholder="notes"${ed ? " disabled" : ""}>`,
      {help: "its name as a container and in the address: lower-case letters, digits and dashes"}),
    formField("tpAppWhat", "What it is", `<textarea id="tpAppWhat" class="proseline" rows="1" maxlength="200" placeholder="a notebook with a web page" data-ph-short="one line">${esc(a.what)}</textarea>`,
      {help: "one line, as the card says it"}),
    formField("tpAppPort", "Port", `<input id="tpAppPort" type="number" min="1" max="65535" value="${esc(String(a.port || ""))}" placeholder="8080">`,
      {help: "the port it answers on; New container offers it, and a person can pick another", short: true}),
    formField("tpAppCompose", "Its compose file", `<textarea id="tpAppCompose" class="mono" rows="12" spellcheck="false" autocomplete="off" placeholder='services:\n  notes:\n    image: ghcr.io/owner/notes:1.2.3\n    ports:\n      - "\${PORT}:8080"\n    volumes:\n      - \${DATA}/notes:/data'>${esc(a.compose)}</textarea>`,
      {help: "images pinned to a tag, never latest; ${PORT}, ${DATA}, ${MEDIA}, ${PUID}, ${PGID} and ${TZ} are the blanks New container fills", wide: true})];
}
function tpAppSeen(seen){
  return `<div class="tpseen">
    <div class="sub">Runs ${seen.services.length === 1 ? "one container" : `${seen.services.length} containers`}, each from a pinned image${seen.media ? ", with a media folder beside its data" : ""}:</div>
    ${seen.services.map(s => `<div class="sub"><b>${esc(s.name)}</b> from <code>${esc(s.image)}</code>${s.ports.length ? `, on ${s.ports.map(x => `<code>${esc(x)}</code>`).join(", ")}` : ""}${
      s.volumes.length ? `, keeping ${s.volumes.map(x => `<code>${esc(x)}</code>`).join(", ")}` : ""}</div>`).join("")}
    <div class="sub">Blanks New container fills: ${seen.blanks.map(b => `<code>${esc(b)}</code>`).join(", ")}.</div>
  </div>`;
}
async function tpAppLook(){
  const f = tpForm;
  f.busy = "look"; f.error = ""; tpDraw();
  const j = await postJSON("/api/nasapps", {action: "preview", compose: f.app.compose});
  if (tpEdit === null) return;
  f.busy = ""; f.seen = j.error ? null : j; f.error = j.error || ""; tpDraw();
}
// What a look at a repository's address found where its folder holds a
// Docker app (bbapp.json and compose.yml, no bbtool.json): the app's name
// and what it is, its port and network, each container with the image it
// runs and what its images are held to, what New container would ask for,
// and how it is told to be working, so the person adding it reads all of it
// before Add. `offer` is tpSeen's: whether Add or Update stands beside it.
const TP_APP_CHECKS = {
  http: c => `a GET of <code>${esc(c.path || "/")}</code> on port ${esc(String(c.port))} answers ${esc((c.status || []).join(" or "))} within ${esc(String(c.within))} seconds of its start`,
  tcp: c => `port ${esc(String(c.port))} takes a connection within ${esc(String(c.within))} seconds of its start`,
  none: c => `nothing of it can be asked: ${esc(c.says || "")}`,
};
function tpAppFacts(seen, offer = true){
  const asks = [...(seen.fields || []).map(f => f.kind === "secret" ? `${f.label} (made for it)` : f.label),
    ...(seen.own || []).includes("PUID") ? ["who it runs as"] : [], ...(seen.own || []).includes("TZ") ? ["the time zone"] : []];
  const how = seen.check && TP_APP_CHECKS[seen.check.how];
  return `<div class="tpseen" data-tpapp="${esc(seen.app)}">
    <div class="name">${esc(seen.name)} <span class="pill">${esc(seen.app)}</span> <span class="sub">a Docker app, at ${esc(seen.commit.slice(0, 12))}</span></div>
    ${seen.what ? `<div class="sub">${esc(seen.what)}</div>` : ""}
    ${seen.maker ? `<div class="sub">By ${esc(seen.maker)}, as its manifest says: nobody checked that.</div>` : ""}
    ${seen.going ? `<div class="sub warn" data-tpgoing>${esc(seen.going)}</div>` : ""}
    <div class="sub">Runs ${seen.services.length === 1 ? "one container" : `${seen.services.length} containers`}${
      seen.network === "host" ? `, on the machine's own network, answering on port ${esc(String(seen.port))}` : `, answering on port ${esc(String(seen.port))} unless another is picked`}${
      seen.media ? ", with a media folder beside its data" : ""}:</div>
    ${seen.services.map(x => `<div class="sub"><b>${esc(x.name)}</b> from <code>${esc(x.image)}</code>${(x.ports || []).length ? `, on ${x.ports.map(y => `<code>${esc(y)}</code>`).join(", ")}` : ""}${
      (x.volumes || []).length ? `, keeping ${x.volumes.map(y => `<code>${esc(y)}</code>`).join(", ")}` : ""}</div>`).join("")}
    ${seen.held?.word ? `<div class="sub tcheld" data-tpheld="${esc(seen.held.word)}">${seen.held.word === "pinned" ? "Every image it runs is named by its digest."
      : "Its images are named by tag alone: a tag is whatever was last pushed under it."}</div>` : ""}
    <div class="sub" data-tpasks>${asks.length ? `New container asks for ${esc(asks.join(", "))}.` : "New container asks for nothing of its own."}</div>
    ${how ? `<div class="sub" data-tpcheck>It is working when ${how(seen.check)}.</div>` : ""}
    ${seen.icon ? `<div class="sub">Comes with its own icon (${esc(seen.icon.type)}).</div>` : ""}
    <div class="sub">Kept as Sideloaded: offered in New container and on the Library's Apps cards. Nobody vetted it.</div>
    ${seen.plain && offer ? `<div class="hint warn">Fetched over plain http: what Add keeps is this commit, checked by its hash, but read what it runs here before you add it.</div>` : ""}
  </div>`;
}
// Edit on the card of a sideloaded app kept by its address: looked at
// where its repository is now, as a pack's Edit is, so a newer commit is
// read and approved here and Remove is at the foot.
function tpOpenAppAt(r){
  tpEdit = ""; tpForm = TP_BLANK();
  Object.assign(tpForm, {url: r.from.url, path: r.from.path || "", appAt: {id: r.name, name: r.label, url: r.from.url, path: r.from.path || "", commit: r.from.commit || "", by: r.by || "", at: r.at || 0}});
  tpForm.app.name = r.label;
  tpDraw(true);
  tpLook();
}
// Edit on a sideloaded app's card: its record as kept, to change in place.
async function tpOpenApp(id){
  tpEdit = ""; tpForm = TP_BLANK(); tpForm.what = "app"; tpForm.app.editing = id; tpForm.app.id = id;
  tpDraw(true);
  const j = await postJSON("/api/nasapps", {action: "source", app: id});
  if (tpEdit === null || tpForm.app.editing !== id) return;
  if (j.error) tpForm.error = j.error;
  else Object.assign(tpForm.app, {name: j.name, what: j.what, port: j.port, compose: j.compose});
  tpDraw();
}

// The dialog Add tool pack and a row's Edit open: the
// repository, Look, what it would install and run, then Add. A pack already
// here is looked at again as Edit opens, so its foot is Remove, Close and,
// when the repository has moved on, Update: three short words that sit on
// one row on a phone.
// Where a new pack comes from, and a pack made here's own two: its
// manifest as text, and an archive of its files.
// What is being added: a tool pack (a toolchain of the person's choosing,
// giving sessions aerie tool verbs) or an app (a container the Containers page
// runs). An agent pack is a tool pack with an agent block, so it is the first.
function tpWhatCell(f){
  return `<div class="fcell fwide"><span class="lbl" id="tpWhatLabel">What</span>
    <div class="pseg" role="group" aria-labelledby="tpWhatLabel">${[["pack", "A tool pack"], ["app", "An app"]]
      .map(([k, t]) => `<button type="button" data-tpwhat="${k}" class="${f.what === k ? "on" : ""}" aria-pressed="${f.what === k}">${t}</button>`).join("")}</div>
    <div class="hint">${f.what === "app" ? "A compose file of your own, offered in New container and on the Library's Apps cards like the catalog's, kept as sideloaded. An app with a bbapp.json in a repository is added by its address: choose A tool pack and give its repository."
      : `A tool pack installs on a node like any toolchain and gives a session aerie tool verbs; a pack with an agent block is a coding agent. Help's <a href="#/help/tool-packs">Tool packs</a> says how to write one, and <button type="button" class="link" data-tpbuild>Build a pack</button> writes its files from a form.`}
      One meant for everybody goes to the vetted catalog: <a href="#/help/submitting">Submitting to the catalog</a> says how.</div></div>`;
}
// Where it comes from: a vetted catalog's entry says so in a line; any other
// is cells of the form, the choice of where and then the repository, the
// text or the files.
function tpCatalogLine(f){
  return `<div class="field"><div class="sub">From the vetted catalog: <b>${esc(f.catalog.name)}</b> at <code>${esc(f.catalog.url)}</code>, commit ${esc(f.catalog.commit.slice(0, 12))}, its archive checked against the catalog's sha256 on the way in.</div></div>`;
}
function tpFromCells(f, here){
  // A pack comes from a repository: there is nothing to choose between.
  const seg = "";
  if (f.from === "repo") return [seg, formField("tpUrl", "Repository", `<input id="tpUrl" value="${esc(f.url)}" placeholder="https://github.com/owner/repo" data-ph-short="repository URL" autocomplete="off" spellcheck="false">`,
      {help: "a git repository with a bbtool.json, or a Docker app's bbapp.json and compose.yml, at its root or in one folder: https, ssh, or http for a git host on your network", wide: true}),
    formField("tpPath", "Folder", `<input id="tpPath" value="${esc(f.path)}" placeholder="packs/hexkit" data-ph-short="folder" autocomplete="off" spellcheck="false">`,
      {help: "the folder the bbtool.json or the bbapp.json is in; empty for the repository's root"}),
    formField("tpCommit", "Commit", `<input id="tpCommit" value="${esc(f.commit)}" placeholder="the newest" autocomplete="off" spellcheck="false">`,
      {help: "a commit's full 40 characters; empty for the newest on the default branch"}),
    // The builder's pointer file fills the three: read as data, never installed.
    formField("tpPointer", "Or a pointer file", `<input id="tpPointer" type="file" hidden accept=".json,application/json">
      <div class="filepick ctlline"><button type="button" data-tppointer>Choose a pointer file</button>
        <span class="dim">${f.pointerName ? esc(f.pointerName) : "none picked"}</span></div>`,
      {help: "the small .json the pack builder wrote: it fills the repository, the folder and the commit, and nothing in it is installed", wide: true})];
  const text = formField("tpText", here ? "Its bbtool.json" : "bbtool.json", `<textarea id="tpText" class="mono" rows="12" spellcheck="false" autocomplete="off" placeholder='{"name": "mytool", "platforms": ["linux/amd64"], "install": {...}, "verbs": {...}}'>${esc(f.text)}</textarea>`,
      {help: "the whole pack when its install steps fetch the tool itself; Help's Tool packs says what each field is", wide: true});
  const file = formField("tpFile", here ? "Or upload a new version" : "The pack's files", `<input id="tpFile" type="file" hidden accept=".zip,.tar,.tgz,.tar.gz,.tbz2,.tar.bz2,.txz,.tar.xz,application/zip,application/gzip,application/x-tar">
      <div class="filepick ctlline"><button type="button" data-tpfile>Choose an archive</button>
        <span class="dim">${f.file ? esc(f.file.name) : "none picked"}</span></div>`,
      {help: "a zip or tar with bbtool.json at its top and the scripts it runs; a single top-level folder is dropped; up to 8 MB", wide: true});
  return [seg, ...(here ? [text, file] : f.from === "paste" ? [text] : [file])];
}

function tpModalHtml(){
  const p = tpEdit ? (toolchains?.items || []).find(i => i.name === tpEdit && i.pack) : null;
  const f = tpForm, fresh = !p, seen = f.seen, here = !!p?.pack?.here && !f.catalog;
  // An app of the person's own: its own form, look and foot.
  if (fresh && f.what === "app"){
    const ed = !!f.app.editing;
    const look = `<button type="button" data-tplook${f.busy && f.busy !== "look" ? " disabled" : ""}${runAttr(f.busy === "look", "Looking")}${seen ? "" : ` class="primary"`}>${seen ? "Look again" : "Look"}</button>`;
    const add = seen ? `<button type="button" class="primary" data-tpadd${f.busy && f.busy !== "add" ? " disabled" : ""}${runAttr(f.busy === "add", ed ? "Saving" : "Adding")}>${ed ? "Save" : "Add"}</button>` : "";
    const rm = ed ? `<button type="button" class="danger" data-tprmapp="${esc(f.app.editing)}">Remove</button>` : "";
    return `<div class="box wide"><h3>${ed ? `${esc(f.app.name || f.app.editing)}, an app you added` : "Add your own"}</h3>
      <div class="field">${formBox({fields: [ed ? "" : tpWhatCell(f), ...tpAppCells(f)]})}</div>
      ${seen ? `<div class="field">${tpAppSeen(seen)}</div>` : ""}
      ${f.error ? `<div class="field"><div class="hint bad">${esc(f.error)}</div></div>` : ""}
      ${dlgFoot(`<button type="button" data-tpcancel>Cancel</button>`, `${look}${add}`, rm)}</div>`;
  }
  // A sideloaded app kept by its address, opened from its card: where it
  // is kept from, what its repository holds now, and Manifest update where
  // that is a newer commit.
  if (f.appAt){
    const a = f.appAt, moved = !!(seen && seen.commit !== a.commit);
    const look = f.error ? `<button type="button" class="primary" data-tplook${f.busy && f.busy !== "look" ? " disabled" : ""}${runAttr(f.busy === "look", "Looking")}>Look again</button>` : "";
    const add = moved ? `<button type="button" class="primary" data-tpadd${f.busy && f.busy !== "add" ? " disabled" : ""}${runAttr(f.busy === "add", "Updating")}>Manifest update</button>` : "";
    return `<div class="box wide"><h3>${esc(a.name || a.id)}, an app you added</h3>
      <div class="field"><div class="sub">From <code>${esc(a.url)}</code>${a.path ? ` (${esc(a.path)})` : ""} at ${esc(a.commit.slice(0, 12))}, added by ${esc(a.by || "an administrator")}${a.at ? ` ${ago(a.at)}` : ""}.</div></div>
      ${seen ? `<div class="field">${tpAppFacts(seen, moved)}</div>` : ""}
      ${f.error ? `<div class="field"><div class="hint bad">${esc(f.error)}</div></div>` : ""}
      ${f.busy === "look" ? `<div class="field"><div class="hint">Looking for a newer commit…</div></div>` : ""}
      ${seen && !moved ? `<div class="field"><div class="hint">No newer commit: the repository's head is the one added.</div></div>` : ""}
      ${moved ? `<div class="field"><div class="hint" data-tpappnewer>${esc(seen.commit.slice(0, 12))} is newer: Manifest update keeps it. A container already made from ${esc(a.name || a.id)} keeps its own compose file, and its row offers the images this one names.</div></div>` : ""}
      ${dlgFoot(`<button type="button" data-tpcancel>${moved ? "Cancel" : "Close"}</button>`, `${look}${add}`, `<button type="button" class="danger" data-tprmapp="${esc(a.id)}">Remove</button>`)}</div>`;
  }
  const newer = !!(seen && p && !here && seen.commit !== p.pack.commit);
  // An app the look found at a typed or a pointer's address, kept already
  // from there at this very commit: nothing to add.
  const same = !!(fresh && seen?.app && seen.kept === seen.commit);
  const offer = !!(seen && (fresh || newer || here)) && !same;
  // Look is Add's first step, Edit's only after a look that failed, and a
  // pack made here's whenever its text or files are given again.
  const look = fresh || f.error || here ? `<button type="button" data-tplook${f.busy && f.busy !== "look" ? " disabled" : ""}${runAttr(f.busy === "look", "Looking")}${offer ? "" : ` class="primary"`}>${
    fresh || here ? "Look" : "Look again"}</button>` : "";
  const add = offer ? `<button type="button" class="primary" data-tpadd${f.busy && f.busy !== "add" ? " disabled" : ""}${runAttr(f.busy === "add", fresh ? "Adding" : "Updating")}>${
    // A pack already kept takes a newer manifest here, never a program on
    // a node: the press says so, as the card's does.
    fresh && !seen?.kept ? (f.then ? `Install${f.on ? ` on ${esc(f.on)}` : ""}` : "Add") : "Manifest update"}</button>` : "";
  const rm = p ? `<button type="button" class="danger" data-tprm="${esc(p.name)}">Remove</button>` : "";
  // What it is, in its own word: a coding agent is never called a pack.
  const what = p?.pack.kind === "agent" ? "a coding agent" : p?.pack.kind === "toolchain" ? "a toolchain" : "a tool pack";
  return `<div class="box wide"><h3>${fresh ? (f.catalog ? `Install ${esc(f.catalog.label || f.catalog.name)} from the catalog` : "Add your own") : `${esc(p.label)}, ${what}`}</h3>
    ${p ? `<div class="field"><div class="sub">${here ? "Made here" : `From <code>${esc(p.pack.url)}</code>`} at ${esc(p.pack.commit.slice(0, 12))}, added by ${
          esc(p.pack.by || "an administrator")}${p.pack.at ? ` ${ago(p.pack.at)}` : ""}.${(p.pack.verbs || []).length ? ` Verbs: ${esc(p.pack.verbs.join(", "))}.` : ""}</div></div>` : ""}
    ${f.catalog && (fresh || here) ? tpCatalogLine(f) : ""}
    ${(fresh || here) && !f.catalog ? `<div class="field">${formBox({fields: [fresh ? tpWhatCell(f) : "", ...tpFromCells(f, here)]})}</div>` : ""}
    ${seen ? `<div class="field">${seen.app ? tpAppFacts(seen, offer) : tpSeen(seen, p ? p.pack : null, offer)}</div>` : ""}
    ${fresh && seen ? tpDiffersLine(seen) : ""}
    ${same ? `<div class="field"><div class="hint" data-tpappsame>${esc(seen.name)} is kept from here at this commit already.</div></div>` : ""}
    ${fresh && seen?.app && seen.kept && !same ? `<div class="field"><div class="hint">${esc(seen.name)} is kept from here at ${esc(seen.kept.slice(0, 12))}: Manifest update keeps this commit in its place.</div></div>` : ""}
    ${f.error ? `<div class="field"><div class="hint bad">${esc(f.error)}</div></div>` : ""}
    ${p && !here && f.busy === "look" ? `<div class="field"><div class="hint">Looking for a newer commit…</div></div>` : ""}
    ${p && !here && seen && !newer ? `<div class="field"><div class="hint">${f.catalog ? "No newer pin: the vetted catalog pins the commit added." : "No newer commit: the repository's head is the one added."}</div></div>` : ""}
    ${newer ? `<div class="field"><div class="hint">${esc(seen.commit.slice(0, 12))} is ${f.catalog ? "the vetted catalog's newer pin: Update keeps it, its archive checked against the catalog's sha256," : "newer: Update keeps it,"} with the changes marked above.</div></div>` : ""}
    ${dlgFoot(`<button type="button" data-tpcancel>${fresh || offer ? "Cancel" : "Close"}</button>`, `${look}${add}`, rm)}</div>`;
}

// Where a pointer file's copy of the manifest stands beside the repository's
// at the commit looked at, in one sentence before Add: the keys that differ,
// or that none does. Nothing for a look no pointer's copy was compared in.
function tpDiffersLine(seen){
  if (!Array.isArray(seen.differs)) return "";
  const keys = seen.differs.map(k => `<code>${esc(k)}</code>`);
  return `<div class="field"><div class="hint${keys.length ? " warn" : ""}" data-tpdiffers="${keys.length}">${keys.length
    ? `The pointer file's copy of the manifest differs from the repository's at this commit in ${keys.length > 1 ? `${keys.slice(0, -1).join(", ")} and ${keys[keys.length - 1]}` : keys[0]}: Add keeps the repository's, shown above.`
    : "The pointer file's copy of the manifest is the repository's at this commit."}</div></div>`;
}

// A pointer file picked in Add your own: its text is held to its shape by
// the controller, the repository, the folder and the commit it names fill
// the form, and the look is the one a typed address gets, at that commit.
async function tpPointerPick(file){
  const f = tpForm;
  if (!file || tpEdit !== "") return;
  Object.assign(f, {seen: null, error: "", pointer: "", pointerName: file.name, busy: "look"});
  tpDraw();
  let text = "", j;
  if (file.size > 256 * 1024) j = {error: "a pointer file is text of up to 256 KB"};
  else {
    try{ text = await file.text(); }catch(e){ text = ""; }
    j = await postJSON("/api/toolpacks", {action: "pointer", text});
  }
  if (tpEdit !== "" || tpForm !== f) return;
  if (j.error){ Object.assign(f, {busy: "", error: j.error, pointerName: ""}); tpDraw(); return; }
  Object.assign(f, {url: j.repository, path: j.path, commit: j.commit, pointer: text});
  await tpLook();
}

// The pack builder as a dialog over Add your own: the one form
// (page-packbuilder.js) drawn with the page's own form parts and checked by
// this install's validator as it is typed. What was typed is kept while the
// page is open (the form's own state, read back from the last one drawn),
// so closing it by any way out loses nothing.
let tpBuilder = null;
function tpBuildOpen(){
  let m = document.getElementById("pbmodal");
  if (!m){
    m = document.createElement("div");
    m.id = "pbmodal"; m.className = "modal"; m.hidden = true;
    m.setAttribute("role", "dialog"); m.setAttribute("aria-modal", "true"); m.setAttribute("aria-labelledby", "pbTitle");
    document.body.appendChild(m);
    armModal(m);
  }
  drawHTML(m, `<div class="box wide"><h3 id="pbTitle">Build a pack</h3>
    <div class="field"><div class="sub">Fill in what the pack is, download its files and push them to a repository of your own. Then say where they are and download the pointer: Add your own reads it, and so does the catalog's submission form. Nothing here is installed from this form.</div></div>
    <div data-pbhost></div>
    ${dlgFoot(`<button type="button" data-pbclose>Close</button>`, "")}</div>`);
  const close = () => { m.hidden = true; };
  m.onclick = e => { if (e.target === m) close(); };
  m.querySelector("[data-pbclose]").onclick = close;
  tpBuilder = packBuilderMount(m.querySelector("[data-pbhost]"), {
    field: formField, box: formBox, esc, draw: drawHTML, help: helpIcon,
    check: body => postJSON("/api/toolpacks", {action: "check", ...body})}, tpBuilder ? tpBuilder.state() : null, tpBuilder ? tpBuilder.edited() : false);
  m.hidden = false;
  m.querySelector("[data-pbhost] input")?.focus();
}

// `then`: where the press was Install on a node's card, what installs it
// there once it is added, and the node's name for the button: one press and
// one dialog, where the card went on saying Install after the Add.
function tpOpenCatalog(entry, {then = null, on = ""} = {}){
  tpEdit = "";
  tpForm = {...TP_BLANK(), url: entry.url, catalog: entry, then, on};
  tpDraw(true);
  tpLook();
}

// A pack kept from the vetted catalog looks at the index's
// pin, never at its repository's head: the newer pin `pin` when the Library
// offers one, else the index's own pin for it, read first if not yet read.
// Update then keeps it at that pin with the index's sha256, its tier kept.
async function tpOpen(name, pin){
  const pack = name ? (toolchains?.items || []).find(i => i.name === name)?.pack : null;
  const vetted = pack && ["official", "aerie", "verified", "vetted"].includes(pack.tier);
  if (vetted && !pin && !tpCatalog?.index) await loadCatalog(false);
  pin = pin || (vetted ? tpPinOf(name, pack) : null);
  tpEdit = name || "";
  tpForm = TP_BLANK();
  if (pin) tpForm.catalog = {...pin, name};
  const here = !!pack?.here && !pin;
  if (here) tpForm.from = "paste";
  tpDraw(true);
  if (here) tpSource();
  else if (tpEdit) tpLook();
}
function tpPinOf(name, pack){
  const e = (tpCatalog?.index?.packs || []).find(x => x.name === name && x.url === pack.url && (x.path || "") === (pack.path || "") && !x.withdrawn);
  return e ? {url: e.url, commit: e.commit, sha256: e.sha256, path: e.path || ""} : null;
}

// A pack made here opens on its bbtool.json as kept, to change in place.
async function tpSource(){
  const name = tpEdit;
  const j = await postJSON("/api/toolpacks", {action: "source", name});
  if (tpEdit !== name) return;
  if (j.error) tpForm.error = j.error; else tpForm.text = j.text;
  tpDraw();
}

// Show what the pack holds: a repository fetched at its head (Add's Look,
// and what Edit does as it opens), or a pack made here from the text or the
// archive given, checked and held on the controller until Add.
async function tpLook(){
  const name = tpEdit, f = tpForm;
  const pack = name ? (toolchains?.items || []).find(i => i.name === name)?.pack : null;
  f.busy = "look"; f.error = ""; tpDraw();
  let body;
  if (pack && f.catalog) body = {action: "preview", url: f.catalog.url, commit: f.catalog.commit, sha256: f.catalog.sha256, path: f.catalog.path || ""};
  else if (pack && !pack.here) body = {action: "preview", url: pack.url, path: pack.path || ""};
  else if (!pack && f.catalog) body = {action: "preview", url: f.catalog.url, commit: f.catalog.commit, sha256: f.catalog.sha256, path: f.catalog.path || ""};
  else if (!pack && f.from === "repo") body = {action: "preview", url: f.url.trim(), path: f.path.trim(), commit: f.commit.trim(),
                                               ...(f.pointer ? {pointer: f.pointer} : {})};
  else if (f.file){
    // The archive goes up on its own first, as New project's does, and the
    // look quotes the id the spool hands back.
    const uj = await postFile("/api/upload-archive?name=" + encodeURIComponent(f.file.name), f.file);
    if (uj.error){
      if (tpEdit !== name) return;
      f.busy = ""; f.error = `the upload failed: ${uj.error}`; tpDraw(); return;
    }
    body = {action: "preview", archive: uj.id};
  } else body = {action: "preview", text: f.text};
  // (a kept app's own look, where the dialog was opened on one)
  const j = f.appAt ? await postJSON("/api/nasapps", {action: "look", url: f.appAt.url, path: f.appAt.path})
    : await postJSON("/api/toolpacks", body);
  if (tpEdit !== name || tpForm !== f) return;  // closed, or another opened, meanwhile
  f.busy = ""; f.seen = j.error ? null : j; f.error = j.error || ""; tpDraw();
}

function tpClose(){
  const m = document.getElementById("tpmodal");
  if (m) m.hidden = true;
  tpEdit = null;
}

// Drawn again on each step (looking, what came back, adding), the URL as
// typed kept in tpForm across the redraws. The height its From panes share,
// measured as it opens (holdPanes' way), held on every
// redraw since each draws the box anew.
let tpHeld = 0;
function tpDraw(first){
  let m = document.getElementById("tpmodal");
  if (!m){
    m = document.createElement("div");
    m.id = "tpmodal"; m.className = "modal"; m.hidden = true;
    m.setAttribute("role", "dialog"); m.setAttribute("aria-modal", "true");
    document.body.appendChild(m);
    armModal(m);
  }
  drawHTML(m, tpModalHtml());
  m.hidden = false;
  if (first){
    tpHeld = 0;
    // On a phone the box is the whole screen whatever From is chosen, so
    // nothing is held.
    if (m.querySelector("[data-tpfrom]") && !isPhone()){
      const was = tpForm.from;
      let h = 0;
      for (const k of [...m.querySelectorAll("[data-tpfrom]")].map(x => x.dataset.tpfrom)){
        tpForm.from = k;
        drawHTML(m, tpModalHtml());
        h = Math.max(h, m.querySelector(".box").getBoundingClientRect().height);
      }
      tpForm.from = was;
      drawHTML(m, tpModalHtml());
      tpHeld = Math.ceil(h);
    }
  }
  // Held while From is chosen; what a look brings back is a step of its own.
  // ...its buttons at the held box's foot, as holdPanes puts them.
  if (tpHeld && !tpForm.seen){
    const box = m.querySelector(".box");
    Object.assign(box.style, {boxSizing: "border-box", height: tpHeld + "px"});
    box.classList.add("held");
  }
  m.onclick = e => { if (e.target === m) tpClose(); };
  const url = m.querySelector("#tpUrl");
  // The repository, the folder and the commit: typing in one takes back
  // what a look said, and a pointer file's hold on the three.
  for (const [id, key] of [["tpUrl", "url"], ["tpPath", "path"], ["tpCommit", "commit"]]){
    const el = m.querySelector("#" + id);
    if (!el) continue;
    el.oninput = () => {
      tpForm[key] = el.value;
      if (tpForm.seen || tpForm.error || tpForm.pointer){
        Object.assign(tpForm, {seen: null, error: "", pointer: "", pointerName: ""});
        tpDraw();
        const again = m.querySelector("#" + id);
        if (again){ again.focus(); again.setSelectionRange(again.value.length, again.value.length); }
      }
    };
    el.onkeydown = e => { if (e.key === "Enter") m.querySelector("[data-tplook]")?.click(); };
  }
  if (url && first) url.focus();
  const pointer = m.querySelector("#tpPointer");
  m.querySelector("[data-tppointer]")?.addEventListener("click", () => pointer?.click());
  if (pointer) pointer.onchange = () => tpPointerPick(pointer.files[0] || null);
  const build = m.querySelector("[data-tpbuild]");
  if (build) build.onclick = tpBuildOpen;
  m.querySelectorAll("[data-tpwhat]").forEach(b => b.onclick = () => {
    if (tpForm.what === b.dataset.tpwhat) return;
    Object.assign(tpForm, {what: b.dataset.tpwhat, seen: null, error: ""});
    tpDraw();
    m.querySelector("#tpAppName, #tpUrl, #tpText")?.focus();
  });
  for (const [id, key] of [["tpAppName", "name"], ["tpAppId", "id"], ["tpAppWhat", "what"], ["tpAppPort", "port"], ["tpAppCompose", "compose"]]){
    const el = m.querySelector("#" + id);
    if (!el) continue;
    el.oninput = () => { tpForm.app[key] = el.value; if (key === "compose" && (tpForm.seen || tpForm.error)){ tpForm.seen = null; tpForm.error = ""; tpDraw(); m.querySelector("#tpAppCompose")?.focus(); } };
    if (first && id === "tpAppName" && tpForm.what === "app" && !tpForm.app.editing) el.focus();
  }
  const rmApp = m.querySelector("[data-tprmapp]");
  if (rmApp) rmApp.onclick = async () => {
    const id = rmApp.dataset.tprmapp;
    if (!await askYes(`Remove the app ${tpForm.app.name || id}? It leaves the Library; a container made from it keeps its own compose file.`)) return;
    const j = await postJSON("/api/nasapps", {action: "remove", app: id});
    if (j.error){ tpForm.error = j.error; tpDraw(); return; }
    notify(`${tpForm.app.name || id} removed from the Library`);
    if (typeof cApps !== "undefined") cApps = null;
    tpClose(); loadLibrary();
  };
  m.querySelectorAll("[data-tpfrom]").forEach(b => b.onclick = () => {
    if (tpForm.from === b.dataset.tpfrom) return;
    Object.assign(tpForm, {from: b.dataset.tpfrom, seen: null, error: ""});
    tpDraw();
    m.querySelector("#tpUrl, #tpText")?.focus();
  });
  const text = m.querySelector("#tpText");
  if (text){
    text.oninput = () => { tpForm.text = text.value; tpForm.file = null;
      if (tpForm.seen || tpForm.error){ tpForm.seen = null; tpForm.error = ""; tpDraw(); m.querySelector("#tpText")?.focus(); } };
    if (first && tpForm.from === "paste" && !tpEdit) text.focus();
  }
  const file = m.querySelector("#tpFile");
  m.querySelector("[data-tpfile]")?.addEventListener("click", () => file?.click());
  if (file) file.onchange = () => { tpForm.file = file.files[0] || null; tpForm.seen = null; tpForm.error = ""; tpDraw(); };
  m.querySelector("[data-tpcancel]").onclick = tpClose;
  const post = body => postJSON("/api/toolpacks", body);
  // The kept pack's address, or the catalog pin's the dialog was opened on.
  const packUrl = () => tpEdit ? (toolchains?.items || []).find(i => i.name === tpEdit)?.pack?.url || tpForm.catalog?.url || "" : tpForm.url.trim();
  const look = m.querySelector("[data-tplook]");
  if (look) look.onclick = tpForm.what === "app" && !tpEdit ? tpAppLook : tpLook;
  const add = m.querySelector("[data-tpadd]");
  if (add) add.onclick = async () => {
    tpForm.busy = "add"; tpDraw();
    // An app the look found at an address: kept from that address at the
    // commit shown, which the controller fetches again.
    if (tpForm.seen?.app){
      const seen = tpForm.seen;
      const j = await postJSON("/api/nasapps", {action: "add-address", url: tpForm.url.trim(), commit: seen.commit, path: seen.path || ""});
      if (j.error){ tpForm.busy = ""; tpForm.error = j.error; tpDraw(); return; }
      notify(j.replaced ? `${seen.name} updated: a container made from it is offered its images on its own row`
           : `${seen.name} added: New container on its card opens it`);
      if (typeof cApps !== "undefined") cApps = null;
      tpClose(); loadLibrary();
      return;
    }
    if (tpForm.what === "app" && !tpEdit){
      const a = tpForm.app;
      const j = await postJSON("/api/nasapps", {action: "add", app: a.id, name: a.name, what: a.what, port: a.port, compose: a.compose, replace: !!a.editing});
      if (j.error){ tpForm.busy = ""; tpForm.error = j.error; tpDraw(); return; }
      notify(a.editing ? `${a.name} saved` : `${a.name} added: Install on its card opens New container with it picked`);
      tpClose(); loadLibrary();
      return;
    }
    const j = await post(tpForm.seen?.staged ? {action: "add", staged: tpForm.seen.staged}
                                             : {action: "add", url: packUrl(), commit: tpForm.seen?.commit || tpForm.catalog?.commit || "",
                                                // A catalog pin's folder with its sha256; a typed or a pointer's address's as the look read it.
                                                ...(tpForm.catalog ? {sha256: tpForm.catalog.sha256, path: tpForm.catalog.path || ""}
                                                    : tpForm.seen?.path ? {path: tpForm.seen.path} : {})});
    if (j.error){ tpForm.busy = ""; tpForm.error = j.error; tpDraw(); return; }
    // Asked for from a node's card: added, it goes on to that node.
    const then = !j.replaced && tpForm.then;
    if (then){ tpClose(); await then(); return; }
    notify(j.unchanged ? `${j.pack.name}: nothing changed, so it is kept as it was`
         : j.replaced ? `${j.pack.name} updated: where it is installed, uninstall it and install it again to take the new version`
         : `${j.pack.name} added: install it below like any toolchain`);
    tpClose(); loadToolchains(); if (shown("library")) loadLibrary();
  };
  const rm = m.querySelector("[data-tprm]");
  if (rm) rm.onclick = async () => {
    const n = rm.dataset.tprm;
    // Where a node's store holds it, that is said in the question: its
    // recipe goes and those copies stay, each uninstalled on its node.
    const at = await post({action: "where", name: n});
    if (at.error){ tpForm.error = at.error; tpDraw(); return; }
    const on = at.installed || [];
    if (!await askYes(on.length
      ? `Remove the tool pack ${n}? Nothing can install it after that. It stays installed on ${on.join(", ")} and goes on working there until it is removed on the Installed page.`
      : `Remove the tool pack ${n}? It leaves the Library, and spaces that use it lose it.`)) return;
    const j = await post({action: "remove", name: n});
    if (j.error){ tpForm.error = j.error; tpDraw(); return; }
    tpClose(); loadToolchains(); if (shown("library")) loadLibrary();
  };
}

// The NVIDIA driver: installed by the same job as the store's
// toolchains and asked by the same Check for updates, but this machine's own: its kernel module is built for this machine's kernel and
// its libraries must match that module, so it is installed here as root and
// takes the card only when the machine restarts, since nouveau holds it
// until then. Its pulldown (on the Library's card) is the branches apt
// offers there, live only while no driver is installed: one branch at a
// time, so another version means removing this one first,
// the rule a recipe that cannot update in place already keeps.
const TC_DRIVER = "nvidia-driver";
let tcDriverPick = "";       // the package picked on the row; "" is the recommended one
function tcDriverLine(m){
  const nodesBtn = ` ${pageLink("nodes", "Open the Nodes page")}`;
  switch (m.state){
    case "absent": return `<span class="sub where">not installed: nouveau has the card, so nothing here can compute on it</span>`;
    case "waiting": return `<span class="sub warn">installed; it takes the card when the machine restarts, which Reboot on the node's row does and which ends every session there.${nodesBtn}</span>`;
    case "update": return `<span class="sub warn">${esc(m.next || m.installed)} is installed and takes over from ${esc(m.loaded)} when the machine restarts; until then nothing new can compute on the card.${nodesBtn}</span>`;
    case "leaving": return `<span class="sub warn">removed; it keeps the card until the machine restarts, when nouveau takes it back.${nodesBtn}</span>`;
    case "nocard": return `<span class="sub warn">installed, but this machine has no NVIDIA card now: it tries for one at every boot and fills the console with "No NVIDIA GPU found". Remove it unless the card is coming back.</span>`;
    default: return `<span class="sub where on">installed and in use</span>`;
  }
}
// One option's words: the version first, since that is what is being
// chosen, then what kind of branch it is.
function tcDriverOption(o, m){
  const branch = (o.pkg.match(/-(\d{3})/) || [])[1] || "";
  const rec = (m.recommended.match(/-(\d{3})/) || [])[1] || "";
  const tags = [o.open ? "open kernel modules" : "",
    o.pkg === m.recommended ? "recommended for this card" : "",
    rec && branch && +branch > +rec ? "newer than recommended" : ""].filter(Boolean);
  return `${o.version}${tags.length ? " · " + tags.join(", ") : ""}`;
}
// The NVIDIA container toolkit: the second of the machine's own
// rows, after the driver it needs. It is what lets a container on this
// machine reserve the card, and comes from NVIDIA's package source rather
// than the distribution's, which is said before it is added. Docker
// reloads its configuration for it; no container stops.
const TC_TOOLKIT = "nvidia-container-toolkit";
function tcToolkitLine(m){
  switch (m.state){
    case "absent": return `<span class="sub where">not installed: a container here cannot reserve the card${
      m.driver ? "" : ". It needs the driver: installed together, the driver goes on first"}</span>`;
    case "nocard": return `<span class="sub warn">installed, but this machine has no NVIDIA card now, and its refresh service restarts every second looking for one. Remove it unless the card is coming back.</span>`;
    case "unconfigured": return `<span class="sub warn">installed, but Docker here does not list the nvidia runtime: Install it again from the Library, which configures Docker again</span>`;
    default: return m.driver_loaded
      ? `<span class="sub where on">installed: a compose file reserves the card with deploy.resources.reservations.devices (driver: nvidia)</span>`
      : m.driver_next ? `<span class="sub warn">installed; a container is given the card again once the machine restarts for the driver above</span>`
      : `<span class="sub warn">installed; a container sees the card once the driver above is running it</span>`;
  }
}
// What a press now waits behind on this node, in words ("the install of
// Flutter"), or "" while no job runs there: one toolchain job at a time on a
// node, and a press while one runs is queued behind it, never refused
// (toolchains.start_job, store_gate). `job` is the read's record of it.
function tcBehind(job = toolchains?.job){
  if (!job?.running) return "";
  if (job.action === "check") return "the check for updates";
  if (job.action === "sysdeps") return "the install of the system packages";
  const on = job.current || (job.queue || [])[0] || "";
  const what = {install: "install", update: "update", remove: "removal", clean: "clean-up"}[job.action];
  if (!on || !what) return "the job running now";
  const row = (toolchains?.items || []).find(i => i.name === on) || (typeof libFind === "function" ? libFind(x => x.name === on) : null);
  return `the ${what} of ${row?.label || on}`;
}
// A press on the store's job: asked what it must ask first, then sent.
// `now`, where the page draws the press's own result (a card queued behind
// the job running), is drawn once the questions are answered and just
// before it is sent, and taken back by what it returns when nothing was
// queued. The answer comes back, or null when there was none to give.
async function tcAct(action, only, {now, accept = [], asked = false} = {}){
  // A press while a job runs is queued behind it, here and on a node alike.
  if (action === "abort"){
    // On a node the install is a job, and stopping it is the queue's Cancel.
    if (tcNode !== "local" && toolchains?.job?.id)
      await postJSON("/api/v1/jobs", {action: "cancel", id: toolchains.job.id});
    else
      await postJSON("/api/toolchains", {action});
    return loadToolchains();
  }

  // "Check for updates" asks about every row: the question is whether
  // anything is out of date and what the rest would install, not whether
  // one row is. Sending a selection made it answer for that one toolchain
  // and leave the others showing yesterday's answer.
  const names = only || [];
  if (!names.length && action !== "check" && action !== "sysdeps"){
    notify("nothing selected", true);
    return null;
  }
  // The driver is the one row whose install ends at a restart: said once,
  // before anything is queued.
  const drv = names.includes(TC_DRIVER) && action === "install";
  // ...and the toolkit is the one that adds a package source of somebody
  // else's to the machine. Both in one press are one question.
  const kit = names.includes(TC_TOOLKIT) && action === "install";
  // (`asked`: the press came through a dialog that said it, the Update dialog's)
  if ((drv || kit) && !asked && !await askYes("", {title: `Install on ${toolchains?.name || "this node"}?`, verb: "Install", parts: [
    {head: "NVIDIA's driver", lines: drv ? ["It takes the card only when the machine restarts, which ends every session on it."] : []},
    {head: "The NVIDIA container toolkit", lines: kit ? ["It adds NVIDIA's own package source to the machine. Running containers keep running."] : []}]}))
    return null;
  // What it will wait behind, read before it is sent: the answer from this
  // container's own store says nothing of it.
  const ahead = tcBehind();
  let undo = null;
  const draw = () => { try{ undo = now?.() || null; }catch(e){ console.error(e); } };
  const back = () => { try{ undo?.(); }catch(e){ console.error(e); } undo = null; };
  try{
    // (the agreements a person already accepted where the press was asked, the Update dialog's)
    const body = {action, names, node: tcNode, ...(drv && tcDriverPick ? {driver: tcDriverPick} : {}), ...(accept.length ? {accept} : {})};
    draw();
    let j = await postJSON("/api/toolchains", body);
    // An agreement a toolchain installs under (Google's Android SDK terms,
    // NVIDIA's CUDA license) is the person's to accept, named, before
    // anything is fetched: the server says which, and keeps who accepted.
    // Nothing was queued meanwhile, so what was drawn goes while it asks.
    if (Array.isArray(j.accept) && j.accept.length){
      back();
      if (!await askYes(`Installing ${names.join(", ")} accepts ${j.accept.map(t => t.label).join(" and ")}.\n\n${
            j.accept.map(t => `${t.label}: ${t.url}`).join("\n")}\n\nAccept and install?`)) return null;
      draw();
      j = await postJSON("/api/toolchains", {...body, accept: j.accept.map(t => t.label)});
    }
    // A toolchain that needs another used to be installed without it and fail
    // inside it: android-tools with no jdk, from sdkmanager, naming
    // neither. The catalog says so now, and so does this, rather than an
    // extra name appearing in the queue unexplained.
    if (j?.added?.length)
      notify(`also installing ${j.added.join(", ")}: needed by what you picked`);
    if (j.error){ back(); notify(j.error, true); return j; }
    // The job's own toast where there is one: it follows the
    // job to its end, which is kept on the record. One queued behind the
    // job running says so, and behind what: the
    // job's toast reads "queued" beside it, one with no job of its own
    // says the word itself.
    const on = tcNode !== "local" ? " on " + ((nodesList || []).find(n => n.id === tcNode)?.name || "the node") : "";
    const label = n => toolchains?.items?.find(t => t.name === n)?.label || n;
    const said = action === "check" ? "checking for updates" + on
      : action === "sysdeps" ? "installing the system packages" + on
      : `${action === "remove" ? "removing" : "installing"} ${names.map(label).join(", ")}${on}`;
    const behind = ahead || (j.waits ? "the job running there" : "");
    // The job names the one it is at by its id: said by its label, and not
    // again where it is the only one.
    notifyJob(j.job, behind ? queuedSaid(said, behind) : said, null, s => names.length === 1 && s === names[0] ? "running" : label(s));
    loadToolchains();
    return j;
  }catch(e){ back(); notify("could not start: " + failWords(e), true); return null; }
}
