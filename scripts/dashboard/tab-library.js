// The Library (one place for everything a
// AerieOS installs or runs, not a page each for toolchains, agents and
// apps): one list, read whole from /api/library for one node, of the
// toolchains the catalog offers and what the node's store holds, the coding
// agents with their versions, the tool packs a person added, the apps a NAS
// runs as containers, the vetted catalog's offers and the companions a
// person downloads; each a row of one shape (its kind, its tier, what it is,
// where it stands on the node) with one verb, and opening on its whole
// description. The node picker in the bar, a search box and chips by kind
// and tier under the head; the rows under a section per kind.
//
// Nothing here installs a second way: a toolchain's Install is the
// Toolchains job (tcAct), a coding agent's the same job, a pack's the Add
// tool pack dialog (tpOpen, tpOpenCatalog) and an app's the New container
// dialog with the app picked, so what each did yesterday it does today.
// Chrome from docSurface; the hard rules are uniform.mjs's. Loaded before
// the page's own script, so everything here is a declaration.

"use strict";

let lib = null, libNode = "";
// The narrowing the list is waiting on (libQuery()), "" when none: while a
// press's read is out its list is its placeholder, drawn by the page's own
// render so the patcher's record is what is on screen.
let libWaitFor = "";
let libQ = "", libKind = "", libTier = "";
// The rest of what narrows it: a topic, the order, and whether what
// runs on other systems is shown too; all in the address, none saved.
let libTopic = "", libSort = "", libAll = false;
// Cards or a list, this browser's (the Spaces page's Cards and List): a list
// on a phone opens in rows until somebody picks.
let libView = (() => { try{ return localStorage.getItem("bb.libview") || ""; }catch(e){ return ""; } })();
// How many a list asks for at a time.
const LIB_PAGE = 30;
// Whether the source chips drew the last time the page did: a library whose
// cards all come from one source draws none, and its waiting template then
// holds no row for them (it stood a row lower than the page it waited for
// once every catalog entry was Packaged by Aerie).
let libHadTiers = false;
const libSeen = {};            // what a pack's Look brought back, by row key ("looking" while it is asked)
// The node's version check picked and not saved yet: {node, value}.
let libCheckStaged = null;
let libWantAgent = "";         // the agent whose card a door asked to open, until the rows land
// The sections, in the page's order: what a session runs first, then what
// it builds with, then what a person adds, then what the box hosts, then
// what the person takes to their own machines.
const LIB_KINDS = [["agent", "Coding agents"], ["toolchain", "Toolchains"], ["pack", "Tool packs"], ["skills", "Skills"], ["service", "Services"], ["app", "Apps"], ["companion", "For you"]];
// The chips after All that pick cards by where they stand rather than by
// kind, each across every kind's section (Installed,
// then Updates).
// An update is a newer version of what is installed, or a newer pin of a
// pack kept from the catalog. Both wear the accent and both count under
// Updates, and each says which it is: Software
// update puts a newer program on the node, Manifest update keeps the
// catalog's newer definition of a pack, and two presses reading Update for
// two different things were confusing.
// ...and one whose update is under way counts there until its job ends
// (updating), so the card stays where it was pressed.
const LIB_STANDS = {installed: r => r.installed, update: r => r.update || r.updating};
// An update pressed and not yet queued: taking a pack's newer pin is its
// first half, and a read between that and the job found nothing left to
// update, so the card went and the page fell back to All mid-press. The
// list waits for the press, which reads it again as it ends.
let libUpdatePress = 0;
// The section a card sits in: its kind, or the group it names (a
// pack that brings a coding agent is a pack's card under Coding agents).
// Whether a row is a thing of the node's toolchain store: a toolchain, or
// anything that comes as a pack's manifest (a tool pack, and a coding
// agent or a toolchain somebody's pack brings), kept or still an offer.
// How it is fetched and installed, never what it is: that is r.kind.
function libStored(r){ return r.kind === "toolchain" || r.kind === "pack" || r.kind === "skills" || !!r.pack || (!!r.catalog && r.kind !== "app"); }
// The agent skills a pack carries, by name with what each is for: what a
// session on a space with it switched on finds among its agent's own. One
// line for the Library's entry and the pack's page on Installed.
function libSkillsLine(r){
  if (r.builtin) return libOwnSkills(r);
  const ks = r.pack?.skills || [];
  if (!ks.length) return "";
  return `<span class="sub" data-libskills>Carries ${ks.length === 1 ? "one agent skill" : `${ks.length} agent skills`}: ${
    ks.map(k => `<code>${esc(k.name)}</code>${k.about ? ` (${esc(k.about)})` : ""}`).join(", ")}. A space switches the pack on in its settings, under Toolchains and skills, and its sessions find ${
    ks.length === 1 ? "it" : "them"} among their agent's own skills. One of the same name an account keeps itself is covered while such a session runs.</span>${
    ks.filter(k => k.note).map(k => `<span class="sub" data-libskillnote="${esc(k.name)}">A session's copy of <code>${esc(k.name)}</code> opens with a note from the pack's maker: ${esc(k.note)}</span>`).join("")}${
    // Installed on this node, each is read there: its SKILL.md behind Read, as AerieOS's own are.
    r.installed && libNode ? ks.map(k => libSkillRow(k, `${r.name}:${k.name}`, r.name, false)).join("") : ""}`;
}
// AerieOS's own agent skills on their card: who is given them, then each by
// name with what it is for and its SKILL.md whole behind Read, as a
// session's agent reads it (libSkillRead: "reading" while it is asked).
const libSkillRead = {};
// One skill's line with its Read: `key` is what its text is kept under
// (its name for AerieOS's own, PACK:NAME for a pack's), `pack` the pack it
// is read from on this node ("" for AerieOS's own), `about` whether the
// line says what it is for (a pack's card has said so above).
function libSkillRow(k, key, pack, about = true){
  const got = libSkillRead[key];
  const press = got === "reading" ? `reading<span class="dots"></span>`
    : `<button type="button" class="link" data-libskillread="${esc(k.name)}"${pack ? ` data-libskillpack="${esc(pack)}"` : ""}>${got ? "Put away" : "Read"}</button>`;
  return `<span class="sub libskill" data-libskill="${esc(key)}"><span><code>${esc(k.name)}</code>${about && k.about ? ` ${esc(k.about)}` : ""}</span>${press}</span>${
    got?.error ? `<span class="sub bad">${esc(got.error)}</span>` : got?.text ? `<pre class="libcompose libskilltext mono">${esc(got.text.trim())}</pre>` : ""}`;
}
function libOwnSkills(r){
  return `<span class="sub" data-libskills>Every space's sessions find these among their agent's own skills, unless the space leaves AerieOS's own unticked in its settings, under Toolchains and skills. Where one disagrees with a house rule, the rule holds.</span>${
    (r.skills || []).map(k => libSkillRow(k, k.name, "")).join("")}`;
}
// Read on one of them: its text fetched once and kept, the press after
// putting it away. A pack's is asked of this node, where it is installed.
async function libSkillPress(name, pack = ""){
  const key = pack ? `${pack}:${name}` : name;
  if (libSkillRead[key] === "reading") return;
  if (libSkillRead[key]){ delete libSkillRead[key]; readMoved("library"); readMoved("entry"); drawPanes(); return; }
  libSkillRead[key] = "reading"; readMoved("library"); readMoved("entry"); drawPanes();
  libSkillRead[key] = await getJSON(`/api/skills?name=${encodeURIComponent(name)}${pack ? `&pack=${encodeURIComponent(pack)}&node=${encodeURIComponent(libNode)}` : ""}`);
  readMoved("library"); readMoved("entry"); drawPanes();
}
// Who stands behind a card: what AerieOS ships or
// its maintainers wrote, a verified vendor's own pack, anybody's pack the
// maintainers reviewed, and what a person added themselves.
const LIB_TIERS = [["official", "Packaged by Aerie"], ["verified", "Verified"], ["vetted", "Vetted"], ["sideloaded", "Sideloaded"]];
// ...and the catalog's stored word for the first, aerie (a kept short tag),
// as an app's record from the server carries it, says the same.
function libTierWord(t){ const k = t === "aerie" ? "official" : t; return (LIB_TIERS.find(([x]) => x === k) || [t, t])[1]; }
// Every row the page holds now: a list's page so far, or the front page's
// shelves and what is on the node, and the entry page's own.
function libKnown(){
  return [...(lib?.rows || []), ...(lib?.here || []), ...(lib?.shelves || []).flatMap(s => s.rows || []), ...(entryLib?.rows || [])];
}
function libFind(f){ return libKnown().find(f) || null; }
// What the page asks for: the server narrows, counts and pages, so
// the page never holds the whole catalog.
function libQuery(offset = 0){
  const p = new URLSearchParams({node: libNode, view: "browse", limit: String(LIB_PAGE), offset: String(offset)});
  for (const [k, v] of [["q", libQ.trim()], ["kind", libKind], ["topic", libTopic], ["tier", libTier], ["sort", libSort]]) if (v) p.set(k, v);
  if (libAll) p.set("all", "1");
  return "/api/library?" + p;
}
// The narrowing as the address carries it (?kind=app&topic=media&q=...).
function libAddr(){
  const p = new URLSearchParams();
  for (const [k, v] of [["q", libQ.trim()], ["kind", libKind], ["topic", libTopic], ["tier", libTier], ["sort", libSort]]) if (v) p.set(k, v);
  if (libAll) p.set("all", "1");
  const s = p.toString();
  return s ? "?" + s : "";
}
// ...and read back from one, as the page opens on it.
function libFromAddr(query){
  const p = new URLSearchParams(query || "");
  libQ = p.get("q") || ""; libKind = p.get("kind") || ""; libTopic = p.get("topic") || "";
  libTier = p.get("tier") || ""; libSort = p.get("sort") || ""; libAll = p.get("all") === "1";
}

function openLibrary(){
  openTab({kind: "library", arg: "__library", label: "Library"});
}
// ...on its coding agents alone: where a person who wants one is sent
// (first run, an empty Spaces page). None comes with AerieOS.
function openLibraryAgents(){
  libFromAddr("kind=agent");
  openLibrary();
}
// ...on a node somebody named (the bell's rows, a node's page): read for
// first when the page has not listed it yet.
function openLibraryOn(id, agent = ""){
  // A door that names a coding agent (a project's Sign in on NODE, the
  // bell's row) opens that agent's card on its sign-in once the rows land.
  if (agent) libWantAgent = agent;
  openKindOn("library", id);
}

// The node the page opens on: the one it showed last, else the first agent
// node, as the Toolchains page picked. The toolchain and pack verbs act on
// tcNode, so the pick is theirs too.
function libPick(){
  // ...and where this browser kept none, the one a node's toolchains were
  // last read for (tcPick's key).
  const live = liveAgents(), want = keptNode("library", {have: live});
  libNode = want;
  if (want && want !== tcNode){ tcNode = want; toolchains = null; tcDriverPick = ""; }
  return live.find(n => n.id === want) || null;
}

// One read at a time (reading), an ask about the same node within half a
// second of a read's start sharing it: the page's open, its node's census
// and the revisions poll each asked at once, and the page waited on three
// reads where one would do. A call later than that reads again, so nothing
// it was asked about is missed.
function loadLibrary(){
  return reading("library", async () => {
    if (nodesList === null || nodesStale) await nodesKnown();
    if (!libPick()){ lib = {nonode: true}; return; }
    // A reply is kept while it is still about the node on show.
    const node = libNode, asked = libQuery();
    let got;
    try{ got = await getLast(asked, loadLibrary); }
    catch(e){ if (libWaitFor === asked) libWaitFor = ""; throw e; }
    // An answer about another node, or to words since changed, is not drawn,
    // and what the page wants now is asked for: a read sent before the
    // address's narrowing was applied (a reload of a list) answered the
    // front page, and dropped with nothing asked after it, the list never
    // came.
    if (libNode !== node || libQuery() !== asked){ if (libNode) setTimeout(loadLibrary); return; }
    lib = got;
    if (libWaitFor === asked) libWaitFor = "";
    if (libWantAgent && !lib.error){
      const want = libWantAgent;
      libWantAgent = "";
      // An agent's card may be past the shelf's eight: asked for by kind.
      const found = libFind(x => x.kind === "agent" && x.name === want)
        || ((await getJSON(`/api/library?node=${encodeURIComponent(node)}&view=browse&kind=agent&limit=60`)).rows || []).find(x => x.kind === "agent" && x.name === want);
      // The agent's own entry page, once the card is drawn.
      if (found) setTimeout(() => openEntry(libNode, `agent:${found.name}`));
    }
    // What the store's own lines and tcAct read off this page's read.
    if (!lib.error) toolchainsSeen(lib);
  }, {join: 500, about: libQuery()});
}

// After a press: the list, and the entry's page where it is on show.
function libReload(){ return Promise.all([loadLibrary(), entryKey && typeof shown === "function" && shown("entry") ? loadEntry() : null]); }

// A list narrowed anew starts from its first page.
function libPagesFrom(){ if (typeof pageState === "object") delete pageState.liblist; }

// A list's next page, put under the rows it has: one already there (the
// list moved under it) is not drawn twice.
async function libMore(){
  if (!lib?.rows || lib.moreAsked) return;
  lib.moreAsked = true;
  const node = libNode, asked = libQuery(lib.rows.length), was = lib;
  try{
    const got = await getJSON(asked);
    if (lib !== was || libNode !== node || got.error) return;
    const have = new Set(lib.rows.map(r => `${r.kind}:${r.name}`));
    lib.rows = [...lib.rows, ...(got.rows || []).filter(r => !have.has(`${r.kind}:${r.name}`))];
    lib.total = got.total;
  } finally {
    if (lib === was) lib.moreAsked = false;
  }
  readMoved("library"); drawPanes();
}

// The pills a row wears: its tier (the three read on every row), what is
// installed, and what an update would move it to, which alone is news.
// Who a tool is by, in a sentence for its Details:
// its maker, or, where a pack carries several makers' tools and is
// AerieOS's own putting together, each tool with who it is by.
function makerLine(r){
  if (!r.maker) return "";
  const cs = (r.credits || []).filter(c => c.name);
  if (!cs.length) return `<span class="sub lcmaker">By ${esc(r.maker)}.</span>`;
  return `<span class="sub lcmaker">Put together by ${esc(r.maker)} from other people's work: ${cs.map(c => `${esc(c.name)}${c.maker ? ` (${esc(c.maker)})` : ""}`).join(", ")}.</span>`;
}

// A card's line under its name: who the tool is by, in the quiet voice at
// the left, then who stands behind the pack (the tier), its version and
// what is out. The maker is the tool's, the tier the pack's: Google's
// program, packaged by Aerie.
function libPills(r){
  const by = r.maker ? `<span class="lcby" title="who ${esc(r.label)} is by">${esc(r.maker)}</span>` : "";
  const tier = `${by}<span class="pill${r.tier === "vetted" || r.tier === "verified" ? " ok" : ""}">${esc(libTierWord(r.tier).toLowerCase())}</span>`;
  const pill = packVersionPill(r), ver = pill && ` ${pill}`;
  return `${tier}${ver}${packOutPill(r)}`;
}

// Where the row stands on the node, in a few words at its right.
function libState(r){
  const w = packState;
  if (r.running) return w(`${packDoing(r)}<span class="dots"></span>`);
  // Pressed while another job ran: it goes when that one ends, and says
  // which job that is.
  if (r.queued) return w(esc(`queued behind ${tcBehind(lib?.job) || tcBehind(entryLib?.job) || tcBehind() || "the job running now"}`));
  // One this AerieOS is too old for: said plainly, in the muted voice, since
  // nothing is wrong with the card or the machine.
  if (r.too_new) return w(esc(r.too_new.charAt(0).toUpperCase() + r.too_new.slice(1).replace(/ \(.*$/, "")));
  // AerieOS's own agent skills: part of the build, on no node's store.
  if (r.builtin) return w("comes with this AerieOS");
  // An app runs where Docker does: said when this node has none.
  // ...and a sideloaded one whose own repository has moved on says so, as a pack's card does.
  // (With one node there is no other to pick: its Features is where Docker is put on it.)
  if (r.kind === "app") return lib && !lib.docker
    ? w((nodesList || []).filter(n => n.kind !== "local" && n.state !== "retired").length > 1
        ? "this node runs no Docker: New container picks another" : "this node runs no Docker: its Features on the Nodes page installs it", "warn")
    : r.newer ? w("a newer commit is in its repository", "warn") : w("");
  if (r.kind === "service") return r.installed ? w("deployed", "ok") : r.ready ? w(esc(r.ready), "warn") : w("");
  if (r.kind === "companion") return r.download ? w(esc(r.version ? `held, ${r.version}` : "held")) : w(esc(r.absent ? `not in ${r.absent}` : "not fetched yet"), "warn");
  if (r.wrong_platform) return w(esc(r.wrong_platform), "warn");
  if (r.machine){
    const m = r.machine;
    // A newer version of what is here is the news, whatever runs the card
    // now: the card is where it is installed from, so it says that first.
    if (m.managed && m.here && m.newer && m.state !== "nocard" && m.state !== "leaving") return w("software update available", "warn");
    return packMachineState(r);
  }
  // A pack kept here that does not fit this AerieOS is switched off until
  // one that does is kept: said in the warning
  // voice, since it was working before the update.
  if (r.pack?.disabled) return w(esc(r.pack.disabled) + (r.repin ? ": Software update keeps one that fits" : r.tier === "sideloaded" ? ": Edit keeps a version that names this one" : ""), "warn");
  // A sideloaded pack whose own repository has moved on, as the last Check
  // for updates read it: said at once, and taken only through its dialog.
  if (r.newer && !r.update) return w("a newer commit is in its repository", "warn");
  return packHeldState(r);
}

// The one verb a row takes, and Remove where it is installed (the
// Toolchains page's Remove and the Agents page's, moved here).
// Why the store's verbs are held on every card, or "": a node not reporting,
// a store it cannot write. A job running there holds nothing: a press queues
// behind it (toolchains.store_gate).
// Set by the draw; the notice over the cards says the last two in full.
let libHold = "";
function libActs(r, may){
  const n = libNode, a = (act, words, cls = "", held = "") =>
    `<button type="button"${cls ? ` class="${cls}"` : ""} data-libact="${act}" data-libkind="${esc(r.kind)}" data-libname="${esc(r.name)}"${
      held ? ` disabled title="${esc(held)}"` : ""}>${esc(words)}</button>`;
  if (r.running || r.queued) return "";
  // Written in a format this AerieOS has not met: nothing to press,
  // and the card's state says which AerieOS takes it.
  if (r.too_new) return "";
  // AerieOS's own agent skills come with the build: nothing to install.
  if (r.builtin) return "";
  if (r.kind === "companion") return r.download
    ? `<a class="btn primary" href="${esc(r.download.url)}" download title="${esc(r.download.file)} · sha256 ${esc((r.download.sha256 || "").slice(0, 12))}…">Download</a>`
    : `<button type="button" class="primary" disabled>Download</button>`;
  // An app is not installed on the node from here:
  // its press sends it to the Containers page's New container with the app
  // picked, and each press makes another container under its own name.
  // (one kept by its address takes its repository's newer commit through Edit's dialog, as a pack does)
  if (r.kind === "app") return `${may.apps ? a("install", "New container", "primary") : ""}${r.tier === "sideloaded" && may.packs ? a("edit", r.newer ? "Manifest update" : "Edit") : ""}`;
  // A service deploys as a written container does (Configure on the node), once
  // something is behind it, set on the Installed page.
  if (r.kind === "service") return !may.configure || r.installed ? "" : `<button type="button" class="primary" data-libact="install" data-libkind="service" data-libname="${esc(r.name)}"${r.ready ? " disabled" : ""}${r.ready ? ` title="${esc(r.ready)}: set on the Installed page"` : ""}>Install</button>`;
  if (!may.install || !n) return "";
  // One for other systems, shown when somebody asked to see them:
  // its Install dead, the card's state saying why.
  if (r.wrong_platform && !r.installed) return a(r.catalog ? "add" : "install", "Install", "primary", r.wrong_platform);
  if (!r.installed && r.catalog) return a("add", "Install", "primary", libHold);
  if (r.machine && (!r.machine.managed || r.machine.imaged)) return "";
  // The container toolkit installed but unknown to Docker is put right by
  // installing it again, which its line on the Installed page says.
  const again = r.machine?.state === "unconfigured"
    // ...and a pack whose copy here an earlier manifest made.
    || !!(r.installed && r.receipt?.stale);
  // One switched off for not fitting this AerieOS is not installed anywhere
  // new: its way back is the catalog's newer pin, below.
  // Software update is one press for everything that updates, whatever it
  // is and however it came: a newer version of the program, a pack's copy
  // behind the pack as kept, the catalog pinning a newer manifest of it.
  // It opens the one dialog (updateRun), which says which and what changes.
  // One switched off for not fitting is offered the catalog's newer
  // manifest the same way, its way back.
  // One whose recipe was removed is uninstalled and nothing else.
  if (r.pack?.removed) return "";
  const verb = r.pack?.disabled ? (r.repin && may.packs ? a("update", "Software update", "primary") : "")
    : r.update ? a("update", "Software update", "primary", libHold) : again ? a("install", "Install again", "primary", libHold)
    : r.installed ? "" : a("install", "Install", "primary", libHold);
  // Edit on what a person added themselves, as on an app: a pack kept from
  // the catalog is not theirs to edit (no Edit on
  // Gemini's card), and its kept copy is reached from its Details page.
  // ...which, where its repository has a newer commit, is the way to it:
  // the dialog shows what that commit fetches and runs before it is kept.
  const edit = r.pack && r.tier === "sideloaded" ? a("edit", r.newer ? "Manifest update" : "Edit", r.newer && !verb ? "primary" : "") : "";
  return `${verb}${edit}`;
}

// The whole description, on the open row (rows-you-open): what it fetches
// and runs, its terms, its platforms, the verbs it gives a session, an
// agent's sign-in on this node, a pack's source, a companion's other files.
// How a companion is connected once it is installed:
// the controller's address is the one thing each asks for,
// written where it is typed.
function devHow(name){
  const at = `<code>${esc(location.origin)}</code>`;
  return {
    android: `Install it, open it and sign in at ${at} with your name and password.`,
  }[name] || "";
}

// The questions an entry's page answers, in the order it answers them; each
// of libDetail's lines stands under one.
const LIB_DETAIL = [["made", "Made by"], ["adds", "In a session"], ["runs", "Where it runs"], ["asks", "What it asks for"],
                    ["terms", "Terms"], ["from", "Where it comes from"]];

function libDetail(r){
  // The entry's metadata alone (the Library is the
  // catalog; what is installed is managed on the Installed page under
  // Machines): what it is in full, its platforms, terms, size and source, a
  // pack's Look, an app's compose with its blanks, a companion's files.
  const key = `${r.kind}:${r.name}`;
  // Each line under the question it answers, the questions in one order on
  // every entry's page: a run of two dozen sentences in one column read as
  // none of them.
  const groups = Object.fromEntries(LIB_DETAIL.map(([k]) => [k, []]));
  const put = (g, html) => { if (html) groups[g].push(html); };
  put("made", makerLine(r));
  // Written for a later framework than this AerieOS reads: taken, with what
  // is newer left out, said so nobody wonders where a part of it is.
  if (r.ahead) put("from", `<span class="sub warn">It is ${esc(r.ahead)}.</span>`);
  if (r.platforms?.length) put("runs", `<span class="sub">Platforms: ${esc(r.platforms.join(", "))}</span>`);
  if (libStored(r)){
    if (r.unoffered) put("runs", `<span class="sub warn">${esc(r.unoffered)}</span>`);
    if (libSkillsLine(r)) put("adds", libSkillsLine(r));
    if (r.tool && r.kind !== "agent" && r.kind !== "skills") put("adds", `<span class="sub">Adds <code>aerie tool ${esc(r.tool)}</code> to a session.</span>`);
    if (r.needs?.length) put("runs", `<span class="sub">Needs ${esc(r.needs.join(", "))}, installed with it.</span>`);
    put("terms", tcTermsLine(r));
    if (tcHeldLine(r)) put("from", tcHeldLine(r));
    if (r.size) put("runs", `<span class="sub">About ${esc(r.size)} on the store.</span>`);
    if (r.machine) put("runs", `<span class="sub">${r.name === TC_DRIVER ? "Built for the machine's kernel, installed as root, taking the card at the next restart." : "From NVIDIA's own package source, which installing adds and removing takes away."} Its state and Remove are on the Installed page.</span>`);
    if (r.pack?.removed) put("from", `<span class="sub warn">Its recipe was removed from the Library: this copy stays and goes on working, nothing installs or updates it, and Remove on the Installed page takes it off this node for good.</span>`);
    // Where it came from, where it came from anywhere: one AerieOS carries
    // has no repository to name, and "From at ." stood in the sentence's place.
    const from = r.pack?.here ? "Made here" : r.pack?.url ? `From <code>${esc(r.pack.url)}</code>${r.pack.path ? ` (${esc(r.pack.path)})` : ""} at ${esc((r.pack.commit || "").slice(0, 12))}` : "";
    const pin = r.pack && r.tier !== "sideloaded" && lib?.may?.install && !r.running
      ? `<button type="button" class="link" data-libact="edit" data-libkind="${esc(r.kind)}" data-libname="${esc(r.name)}">Look for a newer pin, or remove it</button>` : "";
    if (r.pack && (from || pin)) put("from", `<span class="sub">${from ? `${from}${r.pack.by ? `, added by ${esc(r.pack.by)}` : ""}. ` : ""}${pin}</span>`);
    // Its verb in a session, said once (a toolchain's own says it above).
    if (r.pack && r.kind !== "agent" && r.kind !== "skills" && !(r.tool && r.kind !== "agent"))
      put("adds", `<span class="sub">A session has <code>aerie tool ${esc(r.name)}</code>.</span>`);
    if (r.catalog) put("from", `<span class="sub">From <code>${esc(r.catalog.url)}</code>${r.catalog.path ? ` (${esc(r.catalog.path)})` : ""} at ${esc((r.catalog.commit || "").slice(0, 12))}, its archive's sha256 checked on the way in. Install opens the Add tool pack dialog on that commit, and Add keeps exactly that.</span>`);
    if (r.repin) put("from", `<span class="sub warn">The vetted catalog pins a newer commit, ${esc(r.repin.commit.slice(0, 12))}: ${r.installed ? "Software update shows what it changes before it is kept" : "Install takes it"}.</span>`);
    if (r.newer) put("from", `<span class="sub warn" data-libnewer>Its repository has a newer commit, ${esc(r.newer.slice(0, 12))}: Manifest update shows what it fetches and runs, and what changed, before it is kept. Nobody checked that commit.</span>`);
    if (libSubmitUrl(r)) put("from", `<span class="sub" data-libsubmit>Kept from a public repository: <a href="${esc(libSubmitUrl(r))}" target="_blank" rel="noopener">Submit to the catalog ↗</a> opens the catalog's form with its repository${
      r.pack.path ? " and its folder" : ""} filled in, and <button type="button" class="link" data-libpointer="${esc(r.name)}">Download the pointer</button> gives the file to attach there.</span>`);
    if (r.config?.length) put("asks", `<span class="sub">Asks for ${esc(r.config.map(f => f.label).join(", "))} on each node, set on the Installed page once it is there.</span>`);
    if (r.wrong_platform) put("runs", `<span class="sub warn">${esc(r.wrong_platform)}</span>`);
    if (r.pack?.disabled) put("from", `<span class="sub warn">It is ${esc(r.pack.disabled)}. No session uses it, and it offers no agent, until a version that names this AerieOS is kept; where it is installed it stays.</span>`);
    if (r.too_new) put("runs", `<span class="sub">This one ${esc(r.too_new)}. Nothing is fetched or added until then.</span>`);
    if (r.pack && !r.pack.here || r.catalog){
      const seen = libSeen[key];
      put("from", seen === "looking" ? `<span class="sub">Looking at the repository<span class="dots"></span></span>`
        : seen?.error ? `<span class="sub bad">${esc(seen.error)}</span>`
        : seen ? tpSeen(seen, null, false)
        : `<span class="sub"><button type="button" class="link" data-liblook="${esc(key)}">Look</button> at what it fetches and runs, before anything is installed.</span>`);
    }
  }
  if (r.kind === "service"){
    put("runs", `<span class="sub">Deployed on the node as a written container; configured, read and removed on the Installed page under Machines.</span>`);
    // A service that is a stored pack too has said its terms, its newer pin
    // and what it asks for above: each once.
    if (!libStored(r)){
      put("terms", tcTermsLine(r));
      if (r.repin) put("from", `<span class="sub warn">The vetted catalog pins a newer commit, ${esc(r.repin.commit.slice(0, 12))}: Manifest update shows what it changes before it is kept.</span>`);
      if (r.config?.length) put("asks", `<span class="sub">Asks for ${esc(r.config.map(f => f.label).join(", "))}.</span>`);
    }
  }
  // A coding agent, whoever packed it, once this install lists it: the
  // program a session runs, and how each person signs in to it.
  const ag = r.kind === "agent" ? agentById(r.name) : null;
  if (ag) put("made", `<span class="sub">${esc(ag.product)}, installed once per node for every session there${ag.provider ? `; each person signs in with ${/^(?:[AEIOU]|x(?=[A-Z]))/.test(ag.provider) ? "an" : "a"} ${esc(ag.provider)} account${ag.signin ? " on the Installed page" : ", in its own session's terminal"}` : ""}.</span>`);
  if (r.kind === "app"){
    // Whether every image it runs is named by its digest (pack format 5),
    // in one line, as a toolchain's Details says of its downloads.
    if (r.held?.word) put("from", `<span class="sub tcheld">${r.held.word === "pinned"
      ? "Every image it runs is named by its digest."
      : "Its images are named by tag alone: a tag is whatever was last pushed under it."}</span>`);
    if (r.tier === "sideloaded" && r.from) put("from", `<span class="sub">From <code>${esc(r.from.url)}</code>${r.from.path ? ` (${esc(r.from.path)})` : ""} at ${esc((r.from.commit || "").slice(0, 12))}, added${
      r.by ? ` by ${esc(r.by)}` : ""}${r.at ? ` ${ago(r.at)}` : ""}, kept as Sideloaded: Edit looks at its repository's newest commit, and Remove in there takes it off the catalog.</span>`);
    else if (r.tier === "sideloaded") put("from", `<span class="sub">Added${r.by ? ` by ${esc(r.by)}` : ""}${r.at ? ` ${ago(r.at)}` : ""}, kept as sideloaded: Edit changes it, and Remove in there takes it off the catalog.</span>`);
    if (r.newer) put("from", `<span class="sub warn" data-libnewer>Its repository has a newer commit, ${esc(r.newer.slice(0, 12))}: Manifest update shows what it runs and asks for before it is kept. Nobody checked that commit.</span>`);
    if (libSubmitUrl(r)) put("from", `<span class="sub" data-libsubmit>Kept from a public repository: <a href="${esc(libSubmitUrl(r))}" target="_blank" rel="noopener">Submit to the catalog ↗</a> opens the catalog's form with its repository${
      r.from.path ? " and its folder" : ""} filled in, and <button type="button" class="link" data-libpointer="${esc(r.name)}" data-libkind="app">Download the pointer</button> gives the file to attach there.</span>`);
    if (r.going) put("runs", `<span class="sub warn">${esc(r.going)}</span>`);
    put("runs", `<span class="sub">New container opens the Containers page's dialog on ${esc(r.label)}'s panel, and Create makes it a container there${
      r.network === "host" ? `, on the machine's own network, answering on ${esc(String(r.port))}` : r.port ? `, on port ${esc(String(r.port))} unless you pick another` : ""}. Each press makes another, under its own name.</span>`);
    // What its panel asks for: its own fields, then AerieOS's.
    const asks = [...(r.fields || []).map(f => f.kind === "secret" ? `${f.label} (made for it)` : f.label),
      ...(r.own || []).includes("PUID") ? ["who it runs as"] : [], ...(r.own || []).includes("TZ") ? ["the time zone"] : []];
    if (asks.length) put("asks", `<span class="sub">Asks for ${esc(asks.join(", "))}.</span>`);
    if (r.compose) put("asks", `<pre class="libcompose mono">${esc(r.compose.trim())}</pre>`);
  }
  if (r.kind === "companion"){
    put("runs", `<span class="sub">${devHow(r.name)}</span>`);
    if ((r.files || []).length > 1) put("from", `<span class="sub">Also: ${r.files.slice(1).map(f => `<a href="${esc(f.url)}" download>${esc(f.file)}</a>`).join(", ")}</span>`);
  }
  return LIB_DETAIL.filter(([k]) => groups[k].length).map(([k, head]) =>
    `<div class="ldgroup" data-ldgroup="${k}"><h4 class="ldhead">${esc(head)}</h4>${groups[k].join("")}</div>`).join("");
}

// Where a sideloaded pack kept from a public https repository is submitted,
// or "" for any other row: the catalog's own form for a new issue, with the
// pack's repository, its folder and what it is filled in under the form's
// field ids (repository, folder, kind: the catalog's submit-a-pack.yml).
// A sideloaded app kept by its address is submitted the same way, from
// where it is kept (`from`). Only for whoever may add a pack, and only an
// address with no account in it.
const LIB_SUBMIT_KINDS = {pack: "A tool pack", toolchain: "A tool pack", skills: "A tool pack", agent: "A coding agent", app: "A Docker app"};
function libSubmitUrl(r){
  const p = r.kind === "app" ? r.from : r.pack, repo = lib?.catalog_repo || "";
  if (!p || r.tier !== "sideloaded" || p.here || p.removed || !lib?.may?.packs) return "";
  if (!/^https:\/\/github\.com\/[^/]+\/[^/]+$/.test(repo) || !/^https:\/\/[A-Za-z0-9.-]+(:\d+)?\/[A-Za-z0-9._~\/+-]+$/.test(p.url || "")) return "";
  const q = new URLSearchParams({template: "submit-a-pack.yml", title: `Submit: ${r.name}`, repository: p.url, folder: p.path || "",
                                 kind: LIB_SUBMIT_KINDS[r.kind] || LIB_SUBMIT_KINDS.pack});
  return `${repo}/issues/new?${q}`;
}
// The pointer file of such a pack or app, handed over as a download: where
// it is and the commit kept, which the catalog's form takes as an attachment.
async function libPointer(b){
  const name = b.dataset.libpointer;
  await pressing(b, async () => {
    const j = b.dataset.libkind === "app" ? await postJSON("/api/nasapps", {action: "pointer-of", app: name})
      : await postJSON("/api/toolpacks", {action: "pointer-of", name});
    if (j.error){ notify(j.error, true); return; }
    const a = document.createElement("a"), url = URL.createObjectURL(new Blob([JSON.stringify(j.pointer, null, 1) + "\n"], {type: "application/json"}));
    a.href = url; a.download = `${name}-pointer.json`;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
}
// Check for updates, for what nobody vetted: each sideloaded pack kept by
// its address, and each sideloaded app, has its repository asked for its
// newest commit now, and the read that follows says on its card where one
// is. The repositories that did not answer are said in one line.
async function libHeads(){
  if (!lib?.may?.packs) return;
  const got = await Promise.all([postJSON("/api/toolpacks", {action: "heads"}), lib.may.apps ? postJSON("/api/nasapps", {action: "heads"}) : {}]);
  const silent = got.flatMap(j => j.error ? [] : j.silent || []);
  if (silent.length) notify(`no answer from the repository of ${silent.join(", ")}`, true);
}

// The glyph a card wears for its kind: the rail's and the tabs' own where
// one exists, a box with a tag for a pack and a screen for a companion.
const LIB_ICONS = {
  agent: () => TOOL_ICONS.agents, toolchain: () => TOOL_ICONS.toolchains, app: () => TOOL_ICONS.docker,
  pack: () => `<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 5.2 8 2.6l5.5 2.6v5.6L8 13.4l-5.5-2.6z"/><path d="M2.5 5.2 8 7.8l5.5-2.6"/><path d="M8 7.8v5.6"/><path d="M5.2 3.9l5.6 2.7"/></svg>`,
  companion: () => `<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="2.2" y="3" width="11.6" height="7.6" rx="1.2"/><path d="M6 13.4h4M8 10.6v2.8"/></svg>`,
  // A service: what a node runs for the others, as a box with a plug.
  service: () => `<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="2.4" y="4.2" width="11.2" height="7.6" rx="1.2"/><path d="M5.2 8h5.6M5.2 4.2V2.6M10.8 4.2V2.6"/></svg>`,
};

// One card (the Projects page's shape: a store browses as cards):
// its kind's glyph, its name with the tier and the versions as quiet pills,
// what it is in two lines, and at its foot where it stands, Details, and
// the verb. Open, it runs the grid's width with the whole description.
// A pack's Look on its row: the manifest fetched at the commit it is pinned
// to (an added pack at its own, a catalog offer at the catalog's, its archive
// checked against the catalog's sha256), drawn as the dialog draws it.
async function libLook(key){
  const r = libFind(x => `${x.kind}:${x.name}` === key);
  if (!r || libSeen[key] === "looking") return;
  libSeen[key] = "looking"; readMoved("library"); drawPanes();
  const body = r.catalog ? {action: "preview", url: r.catalog.url, commit: r.catalog.commit, sha256: r.catalog.sha256, path: r.catalog.path || ""}
    : {action: "preview", url: r.pack.url, commit: r.pack.commit, path: r.pack.path || ""};
  const j = await postJSON("/api/toolpacks", body);
  libSeen[key] = j;
  readMoved("library"); drawPanes();
}

// The driver's version on its card (the branch
// is picked before Install), as the Toolchains page's row had it: the
// recommended one first, the rest by version, dead once one is installed.
function libDriverPick(m){
  const opts = m.options || [];
  if (!opts.length || m.state === "nocard" || !m.managed) return "";
  const picked = m.here ? m.package : (opts.some(o => o.pkg === tcDriverPick) ? tcDriverPick : "");
  return `<label class="pick libdrvpick">Version <select id="libDrvSel" aria-label="driver version"${m.here || !lib?.may?.install ? " disabled" : ""}${
      m.here ? ` title="installed: remove it first to install another version"` : ""}>
      ${m.here ? "" : `<option value=""${picked ? "" : " selected"}>${esc(m.recommended
          ? tcDriverOption(opts.find(o => o.pkg === m.recommended) || {pkg: m.recommended, version: "recommended"}, m)
          : "the one recommended for this card")}</option>`}
      ${opts.filter(o => m.here || o.pkg !== m.recommended).map(o => `<option value="${esc(o.pkg)}"${o.pkg === picked ? " selected" : ""}>${esc(tcDriverOption(o, m))}</option>`).join("")}
    </select></label>`;
}

// ...Details opening the entry's own page, never the card in place.
function libRow(r, may){
  const key = `${r.kind}:${r.name}`;
  const err = packJobErr(r, lib?.job, may);
  return `<div class="lcard${r.running ? " busy" : ""}" data-lrow="${esc(key)}">
    <div class="lchead">${libIcon(r)}
      <div class="lctitle"><div class="name"><span class="lcname">${esc(r.label)}</span> <button type="button" class="link lmore" data-libmore="${esc(key)}">Details</button></div><div class="lcmeta">${libPills(r)}</div></div></div>
    <div class="lcabout">${esc(r.about)}</div>
    ${r.machine && r.name === TC_DRIVER ? libDriverPick(r.machine) : ""}${err}
    <div class="pcacts actbar">${libState(r)}${libActs(r, may)}</div>
  </div>`;
}

// The band under the head: the search, then the kind chips and the tier
// chips side by side (the chips rule: one band where a list is narrowed
// more than one way).
// The search on a line of its own with the page's buttons at its right
// (under the head, where the bar left a gap), then
// the chips under it.
// The sources count within the kind picked (a kind
// picked says how many of it each source has); the kinds, the first row,
// count the whole library, so a source picked never empties that row.
function libFilterBand(acts = ""){
  const c = lib.counts || {kind: {}, tier: {}, topic: {}, all: 0};
  // Installed, then Updates, first after All, each
  // drawn while it has cards; the counts are the server's, under the other
  // narrowings.
  const kinds = [{key: "installed", label: "Installed", count: c.kind.installed || 0},
                 {key: "update", label: "Updates", count: c.kind.update || 0},
                 ...LIB_KINDS.map(([k, l]) => ({key: k, label: l, count: c.kind[k] || 0}))];
  // A source picked keeps its chip while it narrows to nothing, so it can
  // be let go; the chips draw only where two sources are present.
  const tiers = LIB_TIERS.map(([k, l]) => ({key: k, label: l, count: c.tier[k] || (k === libTier ? 0.5 : 0)}));
  const tierChips = tiers.filter(t => t.count).length > 1 || libTier ? chipButtons(tiers.map(t => ({...t, count: Math.floor(t.count)})).filter(t => t.count || t.key === libTier), libTier, "data-libtier", undefined, "Any source") : "";
  libHadTiers = !!tierChips;
  // A topic (the catalog's fixed list) and the order, each a pulldown
  // beside the search; a topic with nothing under the rest is left out.
  const topics = (lib.topics || []).filter(([k]) => c.topic[k] || k === libTopic);
  const topicSel = topics.length ? `<label class="pick libtopic"><select id="libTopic" aria-label="topic">
      <option value="">Any topic</option>${topics.map(([k, l]) => `<option value="${esc(k)}"${k === libTopic ? " selected" : ""}>${esc(l)}${c.topic[k] ? ` (${c.topic[k]})` : ""}</option>`).join("")}</select></label>` : "";
  const sortSel = `<label class="pick libsort"><select id="libSort" aria-label="order">${[["", libQ.trim() ? "Best match" : "By name"], ...(libQ.trim() ? [["name", "By name"]] : []), ["added", "Recently added"]]
      .map(([k, l]) => `<option value="${k}"${k === libSort ? " selected" : ""}>${l}</option>`).join("")}</select></label>`;
  const view = viewSeg("libview", libViewNow(), "each a card with what it is", "one line each, more to a screen");
  return `<div class="field lfilter libfilter">
    <div class="libsearchrow"><input id="libFind" type="search" maxlength="80" autocomplete="off" spellcheck="false" aria-label="search the library"
      placeholder="search by name, maker or what it does" data-ph-short="search" value="${esc(libQ)}"><span class="libnarrow pickshare">${topicSel}${sortSel}${view}</span>${acts ? `<span class="actbar">${acts}</span>` : ""}</div>
    <div class="chips" data-chips="libkind">${chipButtons(kinds, libKind, "data-libkind", c.all)}</div>
    <div class="chips" data-chips="libtier">${tierChips}</div>
  </div>`;
}

// Cards or rows: the browser's pick, else rows for a list on a phone and
// cards everywhere else.
function libViewNow(){
  if (libView === "cards" || libView === "list") return libView;
  return innerWidth < 600 && libNarrowed() ? "list" : "cards";
}
function libNarrowed(){ return !!(libQ.trim() || libKind || libTopic || libTier); }

// What a group says over its cards: the catalog's trouble and the way to
// submit a pack, over the Tool packs (never in the node's head).
function libPackNote(may){
  const submit = lib.catalog_repo && may.packs
    ? `<div class="hint">Made a pack worth sharing? <a href="${esc(lib.catalog_repo)}" target="_blank" rel="noopener">Submit it to the vetted catalog ↗</a>: a pull request there, reviewed and signed by the maintainers.</div>` : "";
  const past = lib.catalog_past ? `<div class="hint warn">The catalog lists ${lib.catalog_past.toLocaleString()} more than this AerieOS reads; a newer AerieOS reads them all.</div>` : "";
  return (lib.catalog_error ? `<div class="hint warn">${esc(lib.catalog_error)}</div>` : "") + past + submit;
}

// A hosting-only node: its Library offers the
// services and apps it runs, and says once where the rest goes.
function libHostNote(){
  return lib.host_only ? `<div class="hint libhost">${esc(lib.name || "This node")} hosts containers only, so it is offered services and apps: toolchains, coding agents and tool packs go on the nodes where spaces build (<a href="#/machines/nodes">Nodes</a>).</div>` : "";
}

// Whose software the Library installs, said once at the foot of the page:
// every entry is another maker's, fetched from that maker's own source,
// and a card that names a maker claims nothing of that maker's.
function libMakersNote(){
  return `<div class="hint libmakers">Entries install other makers' software from each maker's own source, and are not affiliated with or endorsed by those makers.</div>`;
}

// `groups` (a list's, {kind: how many}): each kind's cards under its
// heading, as the front page's shelves are, in the one grid the list pages.
function libCards(rows, may, groups = null){
  let kind = null;
  const cards = rows.map(r => {
    const head = groups && r.kind !== kind
      ? `<h3 class="libgname libsep" data-libsep="${esc(r.kind)}">${esc((LIB_KINDS.find(([k]) => k === r.kind) || [r.kind, r.kind])[1])} <span class="dim">${esc(String(groups[r.kind] ?? ""))}</span></h3>` : "";
    kind = r.kind;
    return head + libRow(r, may);
  }).join("");
  return `<div class="lgrid${libViewNow() === "list" ? " lrows" : ""}">${cards}</div>`;
}

// The front page (shelves, never the whole
// catalog): what is on this node, then a shelf per kind of at most eight
// cards, Packaged by Aerie first, each with All N opening that kind's list.
function libShelves(may){
  const shelf = (key, title, total, rows, note = "") => `<div class="libgroup" data-libgroup="${esc(key)}">
    <h3 class="libgname">${esc(title)} <span class="dim">${esc(String(total))}</span>${
      total > rows.length ? `<button type="button" class="link libshelfall" data-libshelf="${esc(key)}">All ${esc(String(total))} ›</button>` : ""}</h3>${note}${libCards(rows, may)}</div>`;
  const here = lib.here || [];
  const mine = here.length ? shelf("installed", "On this node", here.length, here.slice(0, 8)) : "";
  const kinds = (lib.shelves || []).map(sh => {
    const title = (LIB_KINDS.find(([k]) => k === sh.kind) || [sh.kind, sh.kind])[1];
    if (sh.kind === "companion" && featureOff("apps")) return "";
    return shelf(sh.kind, title, sh.total, sh.rows, sh.kind === "pack" ? libPackNote(may) : "");
  }).join("");
  // No packs at all is no shelf, but what the
  // catalog has to say over them is still said.
  const packsSaid = !(lib.shelves || []).some(sh => sh.kind === "pack") && libPackNote(may)
    ? `<div class="libgroup" data-libgroup="pack"><h3 class="libgname">Tool packs</h3>${libPackNote(may)}</div>` : "";
  // No app at all is no shelf either (none is shipped), and an
  // install that read no catalog and keeps none says so in a line.
  const appsSaid = !(lib.shelves || []).some(sh => sh.kind === "app") && lib.apps_note
    ? `<div class="libgroup" data-libgroup="app"><h3 class="libgname">Apps</h3><div class="hint warn">${esc(lib.apps_note)}</div></div>` : "";
  // ...and the same of the coding agents, none of which comes with AerieOS.
  const agentsSaid = !(lib.shelves || []).some(sh => sh.kind === "agent") && lib.agents_note
    ? `<div class="libgroup" data-libgroup="agent"><h3 class="libgname">Coding agents</h3><div class="hint warn">${esc(lib.agents_note)}</div></div>` : "";
  return libHostNote() + (agentsSaid + mine + kinds + packsSaid + appsSaid || `<div class="empty">Nothing here yet.</div>`);
}

// A card in the page's placeholder, as a card is laid out.
function libSkCard(){
  return `<div class="lcard skcard"><div class="lchead"><span class="lcicon"></span><div class="lctitle">${skv(7, "name")}${skv(4)}</div></div>${skRows(1)}</div>`;
}
// The list a narrowing is reading, as its placeholder: drawn on the press,
// under the chip already lit and its count turned to the ring, and replaced
// by the server's page when it lands.
function libListSkel(){
  return skTpl(`<div class="libgroup libone"><div class="lgrid">${Array.from({length: 6}, libSkCard).join("")}</div></div>`);
}

// A list (a chip, a topic or the search): one sorted list, a page at a time.
function libList(may){
  const rows = lib.rows || [];
  const kindWord = LIB_STANDS[libKind] ? (libKind === "update" ? "with an update" : "installed") : "";
  const noun = libKind && !LIB_STANDS[libKind] ? (LIB_KINDS.find(([k]) => k === libKind) || ["", "entries"])[1].toLowerCase() : "entries";
  const hidden = lib.hidden ? `<div class="hint libhidden">${lib.hidden} more ${lib.hidden === 1 ? "runs" : "run"} only on other systems than ${esc(lib.name || "this node")}'s. <button type="button" class="link" data-liball="1">Show ${lib.hidden === 1 ? "it" : "them"}</button></div>`
    : libAll ? `<div class="hint libhidden">Showing what runs on other systems too, each marked. <button type="button" class="link" data-liball="0">Hide them</button></div>` : "";
  const note = libKind === "pack" ? libPackNote(may) : libKind === "app" && lib.apps_note ? `<div class="hint warn">${esc(lib.apps_note)}</div>`
    : libKind === "agent" && lib.agents_note ? `<div class="hint warn">${esc(lib.agents_note)}</div>` : "";
  const body = rows.length ? libCards(rows, may, lib.groups || {})
    : `<div class="empty">${libQ.trim() ? `Nothing ${kindWord ? kindWord + " " : ""}matches ${esc(libQ.trim())}.` : "Nothing here matches."}</div>`;
  return `${libHostNote()}<div class="libgroup libone" data-libgroup="list">${note}${hidden}${body}</div>`;
}

function renderLibraryInto(i){
  const d = docSurface(i, "library");
  if (!d) return;
  if (libUpdatePress && lib && libKind === "update") return;
  if (lib === null){
    d.setBar("");
    const skcard = libSkCard;
    drawHTML(d.list, skTpl(pageHead({line: [{value: GHOST, label: "updates due"}]})
      + `<div class="field lfilter libfilter"><div class="libsearchrow"><input type="search" disabled placeholder="search by name, maker or what it does" data-ph-short="search"><span class="libnarrow pickshare"><label class="pick libsort"><select disabled aria-label="order"><option>By name</option></select></label>${viewSeg("libviewsk", libViewNow(), "", "", " disabled", ["Cards", "Rows"])}</span><span class="actbar"><button type="button" disabled>${barSaid("Check for updates", "Check")}</button><button type="button" class="primary" disabled>${barSaid("Add your own", "Add")}</button></span></div><div class="chips">${skel("chips", 5)}</div>${libHadTiers ? `<div class="chips">${skel("chips", 3)}</div>` : ""}</div>`
      + `<div class="field libgroups">${[["installed", "On this node"], ...LIB_KINDS].map(([k, title]) => `<div class="libgroup"><h3 class="libgname">${esc(title)}<button type="button" class="link libshelfall" disabled>All ›</button></h3><div class="lgrid">${skcard()}${skcard()}${skcard()}</div></div>`).join("")}</div>`));
    if (!readRev("library") && !readBusy("library")) loadLibrary();
    return;
  }
  if (lib.nonode){
    d.setBar("");
    drawHTML(d.list, noNodeYet("toolchains and coding agents install on a node", "libnone"));
    return;
  }
  const may = lib.may || {};
  const job = lib.job || {}, busy = !!job.running;
  // The node's whole record: whether its agent is behind and its store
  // read-only are read off it.
  const node = (nodesList || []).find(x => x.id === libNode) || {};
  const stale = nodeStale(node), pro = node.reported?.store_ro === true;
  // A node that refused this controller's bundle and has none from before:
  // a job there has nothing to run it.
  const bare = node.bundle_bare || "";
  // The node is the Build group's header's, and the buttons sit on
  // the search's line under the head, so the bar carries nothing.
  d.setBar("");
  // No Abort beside them: a check is short, and a job
  // the page cannot stop here is the Jobs page's. While a check runs, Check
  // is dead and wears the ring in its word's place, its size kept; while
  // another job runs it is live, and its press queues behind that job.
  const checking = busy && job.action === "check";
  const acts = may.install
    ? `<button type="button" data-libcheck${stale && !checking ? " disabled" : ""}${runAttr(checking, "Checking for updates")} title="ask each upstream what it has now">${
         barSaid("Check for updates", "Check")}</button>${
        may.packs ? `<button type="button" class="primary" data-libadd>${barSaid("Add your own", "Add")}</button>` : ""}` : "";
  if (lib.error){
    patch(d.list, readFailed("could not read the library: " + lib.error));
    wireReadAgain(d.list, () => loadLibrary());
    return;
  }
  // What the head says is about the whole Library on the node, whatever is
  // narrowed: the server counts it. A card not for this node is left
  // out of a list and counted, and an entry this AerieOS does
  // not take is never shown.
  const f = lib.facts || {};
  // The last update installed takes the Updates chip with it, the last
  // thing removed the Installed chip: back to All.
  if (LIB_STANDS[libKind] && !(lib.counts?.kind?.[libKind]) && !(lib.rows || []).length && !libQ.trim()){ libKind = ""; setTimeout(loadLibrary); }
  const inst = f.installed || 0, due = f.updates || 0;
  // One line of what is news: updates due, and how fresh that is;
  // what is installed is the Installed chip's count, said once.
  const head = pageHead({line: [
    due ? {value: due, label: due === 1 ? "update due" : "updates due", tone: "warn"} : {text: `${inst} of ${f.offered || 0} installed, all up to date`},
    lib.store?.checked ? {text: `versions checked ${ago(lib.store.checked)}`} : null,
  ]});
  // What the Toolchains page said over its rows (step 5): a node that has
  // not reported, a store it cannot write, and the system packages its
  // held recipes lack, with the one press that installs them.
  const unmet = Object.entries(lib.sysdeps?.unmet || {});
  const notes = `${stale ? `<div class="field"><div class="notice warn libstale">${esc(staleWhy(node))}. Nothing installs here until it is.</div></div>` : ""}${
    bare ? `<div class="field"><div class="notice warn libbare">${esc(bare[0].toUpperCase() + bare.slice(1))}.</div></div>` : ""}${
    pro ? `<div class="field"><div class="notice warn libro">${esc(lib.name || "This node")}'s toolchain store is read-only to it, so nothing installs here: what is in it is what it has. Make it writable on the machine to install.</div></div>` : ""}${
    unmet.length ? `<div class="field"><div class="notice warn libsys">System packages ${esc(lib.name || "this node")} lacks for what its store holds (${esc(lib.sysdeps.family || "")}): ${
      unmet.map(([r, ps]) => `${esc(r)}: ${esc(ps.join(" "))}`).join("; ")}. ${lib.sandbox && may.install
        ? `<button type="button" data-libsysdeps${stale ? " disabled" : ""} title="install these on ${esc(lib.name || "the node")} without reinstalling the toolchains">Install system packages</button>`
        : "This node's owner installs them: the agent does not administer the machine."}</div></div>` : ""}`;
  libHold = stale ? "this node is not reporting" : pro ? "this node's store is read-only to it" : bare ? "this node refused this controller's bundle and has none" : "";
  // Patched into what is there: the search being typed in keeps its
  // focus and its caret through the redraw its own key brings. A narrowing
  // whose read is out is its placeholder.
  const waiting = !!libWaitFor && libWaitFor === libQuery();
  // ...each card that the redraw puts elsewhere (an update done sorts it
  // anew, one installed joins On this node) sliding there (reflow), named
  // by its shelf and its entry, since one entry stands on two shelves.
  reflow(d.list, ".lcard[data-lrow]", e => `${e.closest("[data-libgroup]")?.dataset.libgroup || ""}:${e.dataset.lrow}`,
    () => patch(d.list, `<div data-libnode="${esc(libNode)}">${notes}${head}${libFilterBand(libCheckGear(node, may) + (acts || ""))}<div class="field libgroups">${
      waiting ? libListSkel() : libNarrowed() || !lib.shelves ? libList(may) : libShelves(may)}${libMakersNote()}</div></div>`));
  // A list a page at a time (the long-lists rule): its foot says how much
  // of how many, and the next page comes as the foot scrolls into view. The
  // placeholder a narrowing draws on its press has no foot: the total is
  // still the list's before, and "6 of 61 coding agents" stood under six
  // placeholder cards, then inside the first card that took its place.
  const one = d.list.querySelector(".libone .lgrid");
  if (one) paginate(one, ":scope > .lcard", {key: "liblist", total: waiting ? 0 : lib.total || 0, more: libMore,
    noun: libKind && !LIB_STANDS[libKind] ? (LIB_KINDS.find(([k]) => k === libKind) || ["", "entries"])[1].toLowerCase() : "entries"});
  // The ellipsis on a card whose job runs is ticked by the one timer every
  // page shares (tcTickDots), so a redraw does not restart it.
  if (!tcDotsTimer && d.list.querySelector(".dots")) tcDotsTimer = setInterval(tcTickDots, 400);
  // The order's answers change with the search (Best match comes and goes):
  // each pulldown is held to its longest answer again.
  fitPickersSoon();
  wireLibrary(d.el);
}

// How often the Library asks what is newer for what this node holds: the
// Library's own setting for the node, so it is here and not among the
// machine's on its Advanced section, behind the page's gear (pageGear) in
// the control row. The pick stages, Apply writes it, and the card shut
// without Apply drops it.
const LIB_CHECKS = [["daily", "Daily"], ["weekly", "Weekly"], ["monthly", "Monthly"], ["off", "Off"]];
function libCheckGear(node, may){
  if (!may.install || node.kind !== "agent") return "";
  const saved = node.config?.check_versions || "weekly";
  const staged = libCheckStaged?.node === node.id && libCheckStaged.value !== saved ? libCheckStaged.value : null;
  return pageGear("libcheck", {title: `The Library on ${node.name || "this node"}`, staged: staged !== null,
    body: `<div class="libcheckset" data-libcheckset="${esc(node.id)}" data-saved="${esc(saved)}">${
      formField("libCheckEvery", "Version check", `<select id="libCheckEvery">${optionList(LIB_CHECKS, staged ?? saved)}</select>`,
        {help: `How often the Library asks what is newer for what ${node.name || "this node"} holds. Check for updates asks at once`})}</div>`});
}
function wireLibCheck(root){
  const box = root.querySelector("[data-libcheckset]"), sel = root.querySelector("#libCheckEvery");
  if (!box || !sel) return;
  const id = box.dataset.libcheckset, saved = box.dataset.saved;
  const ok = () => root.querySelector('[data-pgear="libcheck"] [data-pgapply]');
  sel.onchange = () => {
    libCheckStaged = sel.value === saved ? null : {node: id, value: sel.value};
    ok().disabled = !libCheckStaged;
  };
  wirePageGear(root, "libcheck", {
    drop: () => { libCheckStaged = null; sel.value = saved; const b = ok(); if (b) b.disabled = true; },
    apply: async b => {
      const now = libCheckStaged?.node === id ? libCheckStaged.value : "";
      if (!now) return false;
      busy(b, "Applying");
      const j = await postJSON("/api/v1/nodes", {action: "update", id, fields: {check_versions: now}});
      unbusy(b);
      if (j.error){ notify(j.error, true); return false; }
      const n = (nodesList || []).find(x => x.id === id);
      if (n) n.config = {...(n.config || {}), check_versions: now};
      libCheckStaged = null;
      notify(`Applied: its versions are checked ${now === "off" ? "only when asked" : now}`);
      readMoved("library"); drawPanes();
      return true;
    }});
}

// A card's glyph, or the pack's or app's own icon in its square, drawn
// as an image alone; one that does not load shows the kind's glyph instead.
function libIcon(r){
  const glyph = (LIB_ICONS[r.kind] || LIB_ICONS.toolchain)();
  return r.icon && /^\/api\/pack-icon\?/.test(r.icon)
    ? `<span class="lcicon own"><img src="${esc(r.icon)}" alt="" loading="lazy" decoding="async" width="19" height="19">${glyph}</span>`
    : `<span class="lcicon">${glyph}</span>`;
}

function wireLibrary(root){
  root.querySelectorAll(".lcicon.own img").forEach(i => {
    const broke = () => i.parentElement.classList.add("broken");
    if (i.complete && !i.naturalWidth) broke(); else i.onerror = broke;
  });
  wireSections(root);
  wireSignin(root);
  wireLibCheck(root);
  // Each narrowing asks the server again, the address following it,
  // and a list starts from its first page.
  // The list under it becomes its placeholder on the press, and the read is
  // the press's own, so a chip's count is the ring until it lands.
  // Drawn by the page's render, never written in under it: a placeholder put
  // straight into the list was taken by the patcher for its last draw, and a
  // search cleared while the read for its words was out left that list on
  // the screen.
  const ask = set => {
    set(); if (lib) lib.moreAsked = false; libPagesFrom(); shellSync();
    libWaitFor = libQuery();
    readMoved("library"); drawPanes();
    return loadLibrary();
  };
  const q = root.querySelector("#libFind");
  if (q){
    onTyping(q, () => { if (q.value === libQ) return; ask(() => { libQ = q.value; if (!libQ.trim() && libSort === "") libSort = ""; }); });
  }
  root.querySelectorAll("[data-libkind]").forEach(b => b.onclick = () => ask(() => { libKind = b.dataset.libkind; }));
  root.querySelectorAll("[data-libtier]").forEach(b => b.onclick = () => ask(() => { libTier = b.dataset.libtier; }));
  root.querySelectorAll("[data-libshelf]").forEach(b => b.onclick = () => ask(() => { libKind = b.dataset.libshelf; }));
  root.querySelectorAll("[data-liball]").forEach(b => b.onclick = () => ask(() => { libAll = b.dataset.liball === "1"; }));
  const tsel = root.querySelector("#libTopic");
  if (tsel) tsel.onchange = () => ask(() => { libTopic = tsel.value; });
  const ssel = root.querySelector("#libSort");
  if (ssel) ssel.onchange = () => ask(() => { libSort = ssel.value; });
  root.querySelectorAll("[data-libview]").forEach(b => b.onclick = () => {
    libView = b.dataset.libview;
    try{ localStorage.setItem("bb.libview", libView); }catch(e){ /* private */ }
    // Each entry's box moving and tweening to its new size as its drawing
    // fades through (the boxes popped to their size).
    morphThrough(".pane .doc.on .librarytab .lcard[data-lrow]", () => { readMoved("library"); drawPanes(); }, e => e.dataset.lrow);
  });
  root.querySelectorAll("[data-libmore]").forEach(b => b.onclick = () => openEntry(libNode, b.dataset.libmore));
  const chk = root.querySelector("[data-libcheck]");
  // ...and the vetted catalog read again with it: its index is kept for an
  // hour, so a newer pin showed up to an hour after Check.
  if (chk) chk.onclick = () => pressing(chk, async () => { busy(chk, "Checking"); await tcOn(libNode);
    await Promise.all([tcAct("check"), fetch("/api/catalog?fresh=1").catch(() => null), libHeads()]); await loadLibrary(); });
  const sd = root.querySelector("[data-libsysdeps]");
  // ...its word Queuing while a job runs, which it waits behind (tcAct says
  // which).
  if (sd) sd.onclick = () => pressing(sd, async () => { await tcOn(libNode); busy(sd, tcBehind() ? "Queuing" : "Installing"); await tcAct("sysdeps"); await loadLibrary(); });
  const dsel = root.querySelector("#libDrvSel");
  if (dsel) dsel.onchange = () => { tcDriverPick = dsel.value; };
  const add = root.querySelector("[data-libadd]");
  if (add) add.onclick = () => libWithToolchains(() => tpOpen(""));
  root.querySelectorAll("[data-libact]").forEach(b => b.onclick = () => libAct(b, b.dataset.libact, b.dataset.libkind, b.dataset.libname));
  root.querySelectorAll("[data-liblook]").forEach(b => b.onclick = () => libLook(b.dataset.liblook));
  root.querySelectorAll("[data-libskillread]").forEach(b => b.onclick = () => libSkillPress(b.dataset.libskillread, b.dataset.libskillpack || ""));
  root.querySelectorAll("[data-libpointer]").forEach(b => b.onclick = () => libPointer(b));
}

// The pack dialogs read the store's rows (tpOpen's Edit finds the pack
// there), so they are read for this node first where they are not yet.
async function libWithToolchains(f){
  await toolchainsFor(libNode);
  f();
}

async function libAct(b, act, kind, name){
  const r = libFind(x => x.kind === kind && x.name === name);
  if (!r) return;
  if (kind === "app"){
    // One kept by its address opens on its repository's newest commit; a
    // pasted one on its compose as kept.
    if (act === "edit"){ if (r.from) tpOpenAppAt(r); else tpOpenApp(name); return; }
    // One the vetted catalog offers is kept first, from its pin in the
    // signed index; then New container, on this node when it
    // runs Docker.
    if (r.catalog){
      busy(b, "Taking");
      const j = await postJSON("/api/nasapps", {action: "add-catalog", app: name});
      if (j.error){ notify(j.error, true); await libReload(); return; }
      if (typeof cApps !== "undefined") cApps = null;
      await libReload();
    }
    openNewContainerApp(name, lib?.docker ? libNode : "");
    return;
  }
  if (kind === "service"){ await packDeploy(b, libNode, r, "install", libReload); return; }
  // Every update is the one dialog, then what it said (updateRun).
  if (act === "update"){
    let held = true;
    const letGo = () => { if (held){ held = false; libUpdatePress--; } };
    libUpdatePress++;
    try{ await updateRun(b, libNode, r, () => { letGo(); return libReload(); }); }
    finally{ letGo(); }
    return;
  }
  // Add, Edit and Update a pin open the pack's dialog once the store's rows
  // are read, which is a round trip where they are not held: awaited, so
  // the press wears its ring until the dialog is up (pressHold).
  // (its dialog's press installs it on this node too, where there is one to
  // install on: the card's word is Install, and one press is one install)
  if (act === "add"){
    const node = libNode, on = (nodesList || []).find(x => x.id === node)?.name || lib?.name || "";
    const then = node && r.kind !== "app" ? async () => {
      if (libNode !== node) return;
      await libWithToolchains(() => {});
      await tcOn(node);
      await tcAct("install", [r.name], {asked: true, ...(tcBehind() ? {now: () => libQueuedNow(kind, name)} : {})});
      await libReload();
    } : null;
    await libWithToolchains(() => tpOpenCatalog({...r.catalog, name: r.name, label: r.label || r.name, tier: r.tier, about: r.about, platforms: r.platforms}, {then, on}));
    return;
  }
  // (on the pin the catalog serves, where the row knows a newer one: the
  // dialog's own copy of the index may be from before it moved)
  if (act === "edit"){ await libWithToolchains(() => tpOpen(r.name, r.repin || undefined)); return; }
  // A first install is asked, whatever the entry: one the catalog offers
  // opens its dialog (add, above), and one already kept here said nothing
  // and started, so two cards side by side answered the same press two ways.
  let asked = false;
  if (act === "install" && !r.installed){
    if (!await libInstallAsk(r)) return;
    asked = true;
  }
  // One kept here and not on this node is installed from the pin the
  // catalog serves: its newer manifest is kept first.
  if (act === "install" && r.pack && r.repin && !r.installed){
    busy(b, "Installing");
    const j = await postJSON("/api/toolpacks", {action: "add", url: r.repin.url, commit: r.repin.commit, sha256: r.repin.sha256, path: r.repin.path || ""});
    if (j.error){ notify(j.error, true); await libReload(); return; }
    await libWithToolchains(() => {});
  }
  // Install or update a toolchain or an added pack: the Toolchains job,
  // with its agreements asked the way that page asks them. While another
  // job runs on the node it is queued behind it, never refused:
  // the card says so once its questions are answered,
  // behind what, and its toast says it too (tcAct).
  await tcOn(libNode);
  if (tcBehind()){
    await tcAct("install", [r.name], {now: () => libQueuedNow(kind, name), asked});
  } else {
    busy(b, r.installed ? "Updating" : "Installing");
    await tcAct("install", [r.name], {asked});
  }
  await libReload();
}

// What a first install of `r` on this node is, said before it starts: what
// it is, who it is by, and what installing does here. True for Install.
// The driver's and the toolkit's own cautions are in it, so the store's
// job does not ask them again (tcAct's `asked`).
function libInstallAsk(r){
  const node = (nodesList || []).find(n => n.id === libNode)?.name || "this node";
  const what = r.kind === "agent" ? "A coding agent" : r.kind === "skills" ? "Skills for coding agents" : r.kind === "toolchain" ? "A toolchain" : "A tool pack";
  const from = [r.maker ? `By ${r.maker}.` : "", `${libTierWord(r.tier)}.`,
                r.version ? `Version ${r.version}.` : ""].filter(Boolean);
  const does = [`It is installed on ${node} alone, for every space whose sessions run there.`,
                r.needs?.length ? `Needs ${r.needs.join(", ")}, installed with it.` : "",
                r.size ? `About ${r.size} on the store.` : "",
                r.kind === "agent" ? "Each person signs in to it themselves, on the Installed page, before starting a session with it." : "",
                r.name === TC_DRIVER ? "It takes the card only when the machine restarts, which ends every session on it." : "",
                r.name === TC_TOOLKIT ? "It adds NVIDIA's own package source to the machine. Running containers keep running." : ""].filter(Boolean);
  return askYes("", {title: `Install ${r.label || r.name} on ${node}?`, verb: "Install", parts: [
    {head: what, lines: r.about ? [r.about] : []},
    {head: "Where it comes from", lines: from},
    {head: "What installing does", lines: does}]});
}

// A card pressed while a job runs, drawn queued behind it at once, every
// copy of it the page holds (a shelf, the list, its entry page); what this
// gives back takes the mark off again, for a press refused or not sent.
// The read after the answer says the same from the server's queue.
function libQueuedNow(kind, name){
  const rows = libKnown().filter(x => x.kind === kind && x.name === name && !x.queued && !x.running);
  rows.forEach(x => { x.queued = true; });
  readMoved("library"); drawPanes();
  return () => { rows.forEach(x => { x.queued = false; }); readMoved("library"); drawPanes(); };
}
