// A project's settings dialog: its name, its nodes, the model and effort
// every session starts on, its color, the dials of what an agent may do
// there, the git credential, and the submit that applies each change in
// turn. Unlinking and deleting a project start here too.
//
// One classic script beside index.html (docs/design-language.md, Files):
// pure declarations, nothing runs at load. What runs at load is
// page-boot.js's, under the section's header.

"use strict";

// ---- a project's settings: model, effort, color and the dials ----------

// The Claude card: the standing model/effort every send applies. Options are
// the same tables the send box used to carry; "the agent's default" is the empty
// value, which sends no switch at all.
// What each policy MEANS, since the stored word is a permission level and
// the question the operator is answering is "how much of this may Claude
// move?". The values are unchanged: only the reading is.
const POLICY_LABEL = {
  locked: "locked, only me",
  // Creating the first version and moving one after are different
  // decisions: the first has nothing to overwrite. This is the one that
  // delegates only that.
  start: "may start one, not move it",
  patch: "patch only",
  minor: "patch and minor",
  open: "anything, including major",
};
// The models and efforts the space's own dialog offers: the lists of the
// agent whose pick is the space's own (its row's model_from space), a model
// said with a capital. Read from the agents' rows, so a row that gains a
// model offers it here with no line of this page's.
function spaceOffers(){
  const a = AGENTS.find(x => x.model_from === "space"), m = (a && AGENT_MODELS[a.id]) || {models: [], efforts: []};
  return {models: m.models.map(x => [x, x.charAt(0).toUpperCase() + x.slice(1)]), efforts: m.efforts.map(x => [x, x])};
}
// What the dialog was opened showing, so Save can tell a real change from a
// dialog that was merely looked at: the difference decides whether a running
// session is restarted, which is not something to do because somebody opened
// a menu.
let rnPrefWas = {git_name: "", git_email: "",
                 node: "", nodes: "", hosts: "", hosts_off: "", reads: "", tc_off: "", packs_on: "", sees: "", reaches: "", build: "", test: "", outputs: "",
                 capture_days: "7", snapshot_days: "14", dev_keep: "3", gate: "", release_gate: "refuse", files_table: "on", build_local: "on"};
// What this window saved last, and for which space: a Save that finds it
// saved is not told somebody else changed it (rnSubmit).
let rnSavedHere = null;
// The colors a project can be, by the names prefs.py stores (COLORS there)
// and the tone each is drawn in. Named at the store and mapped here so the
// tone can be retuned for a scheme without touching what anybody saved.
const PROJECT_COLORS = [["", ""], ["red", "#e5534b"], ["orange", "#e8883a"],
                        ["yellow", "#d4b33a"], ["green", "#57ab5a"], ["teal", "#39b5b0"],
                        ["blue", "#539bf5"], ["violet", "#a371f7"], ["pink", "#e0669e"]];
const colorTone = name => (PROJECT_COLORS.find(([n]) => n === name) || [])[1] || "";
// The class and variable an element wears for a project's color, or
// nothing for a project with none.
const colorAttrs = name => {
  const tone = colorTone(name);
  return tone ? {cls: " pc", style: ` data-style="--pc:${tone}"`} : {cls: "", style: ""};
};
// This account's color for a project (a person's own,
// set from its card), or "", by its project's key or any of its repositories.
const projectColor = name => state?.repos?.[name]?.color
  ?? (state?.projects || []).find(x => x.name === name)?.color ?? "";
// The name a project is shown under: its directory is `name` and the
// key everywhere, and what a person reads is the registry's `label`. A name
// not in the poll (a project since deleted) is shown as it is. A project's
// own key reads as the project's name.
const projLabel = name =>
  (state?.projects || []).find(x => x.name === name)?.label || state?.repos?.[name]?.name || String(name ?? "");
// The project a tab is about, for its color: a notebook's, the project whose
// Claude session a terminal tab holds, or for a shell the project its label
// names, the directory it is in (sessionLabels), so a tab that reads
// "sh: droid" wears droid's color wherever it was opened (the operator, 18
// Oct). Before the poll has its directory, the project it was opened on
// (sh:N:NAME). A container's shell and one outside every project have none.
const tabProject = t => {
  if (t.kind === "notebook") return t.arg;
  const a = String(t.kind === "term" ? t.arg : "");
  if (agentOfArg(a)) return agentOfArg(a).project;
  if (a.startsWith("ctr:") || !a) return "";
  const cwd = (state?.sessions || []).find(s => s.name === sessionOf(a))?.cwd;
  if (!cwd) return a.startsWith("sh:") ? a.split(":")[2] || "" : "";
  const here = baseOf(cwd);
  return (state?.projects || []).some(p => p.name === here) ? here : "";
};
// The gate's three pickers, one per notebook tab (roadmap #27).
const GATE_MODES = [["auto", "auto"], ["ask", "ask me"], ["deny", "deny"]];
// A dial's choices beyond those three, by the kind it gates: the wiki may
// also be hidden, kept from a session altogether, reading included
// (prefs.GATE_EXTRA).
const GATE_EXTRA = {wiki: [["hidden", "hidden"]]};
const gateChoices = k => [...GATE_MODES, ...(GATE_EXTRA[k] || [])];
const GATE_IDS = {roadmap: "rnGateRoadmap", bugs: "rnGateBugs", rules: "rnGateRules", settings: "rnGateSettings",
                  design: "rnGateDesign", wiki: "rnGateWiki"};
const rnGateNow = () => Object.fromEntries(
  Object.entries(GATE_IDS).map(([k, id]) => [k, $(id).value || "auto"]));
const gateKey = g => Object.keys(GATE_IDS).map(k => g?.[k] || "auto").join(",");

// How the form holds a dial: on the project's own door its
// defaults; in a repository's notebook that repository's override, or "as
// the project" where it sets none, which is what a new repository starts
// on; on a repository in no project, and on a project with no repository,
// plainly the value.
const rnDialMode = p => rnMode === "project" ? "project"
  : p?.project && p.project !== p.name && p?.prefs?.project_dials ? "inherit" : "plain";
// A dial made of parts is named DIAL.PART: a gate ("gate.roadmap"), how a
// repository pushes ("gitpol.main"), an ability on the git host
// ("forgepol.workflows"), each part a repository may set apart.
const RN_DICT_DIALS = ["gate", "gitpol", "forgepol"];
function rnDialPart(f){
  const [d, part] = f.split(".");
  return part && RN_DICT_DIALS.includes(d) ? [d, part] : ["", ""];
}
// A dial of the space's (anything that is not the repository's own tree,
// git host or releases) has no override in a repository's notebook: it
// reads and saves as the space's there too (prefs.repo_dials).
const rnSpaceOnly = (p, f) => rnDialMode(p) === "inherit" && !(p?.prefs?.repo_dials || []).includes(f);
// A dial's value as the form holds it.
function rnDialVal(p, f, dflt){
  const [d, part] = rnDialPart(f);
  const own = d ? p?.prefs?.[d]?.[part] : p?.prefs?.[f];
  if (rnSpaceOnly(p, f)) return own || dflt;
  const mode = rnDialMode(p);
  if (mode === "project"){
    const pd = p?.prefs?.project_dials;
    return (d ? pd?.[d]?.[part] : pd?.[f]) || own || dflt;
  }
  if (mode === "inherit") return (p?.prefs?.overrides || []).includes(f) ? own || dflt : "inherit";
  return own || dflt;
}
// ...and its choices: the modes, with "as the project (word)" first where
// the dial can be inherited.
function rnDialChoices(p, f, modes, dflt){
  if (rnDialMode(p) !== "inherit" || rnSpaceOnly(p, f)) return modes;
  const [d, part] = rnDialPart(f);
  const pd = p?.prefs?.project_dials, v = (d ? pd?.[d]?.[part] : pd?.[f]) || dflt;
  const word = (modes.find(([m]) => m === v) || [v, v])[1];
  return [["inherit", `as the space (${word})`], ...modes];
}

// What the form draws of a saved value that it cannot draw as it is stored,
// read here by the baseline (rnPrefsOf) and by the fill alike: compared as
// stored, a field nobody touched read as a change and leaving Settings asked.
//
// Reads: each space by its key, one written as one of its repositories too.
const rnReadKeys = l => [...new Set((l || []).map(r => reposOf(r) || r))];
// Also reaches: a row's nodes in one order.
const rnReachSaid = l => (l || []).filter(e => e.addr).map(e => ({addr: e.addr, nodes: [...(e.nodes || [])].sort()}));
// The agent Start opens: the one picked while this space has it on, else the
// first it has.
function rnStartAgent(id, off){
  const on = agentsLive().filter(a => !(off || []).includes(a.id)), want = id || agentFirst()?.id || "";
  return on.some(a => a.id === want) ? want : on[0]?.id || want;
}

// A project's settings as the form holds them, from its row: what the form
// opens on, and what a section's Save compares with what is saved now.
function rnPrefsOf(p){
  return {node: p?.prefs?.node || "",
               nodes: (p?.prefs?.nodes || []).join(","),
               hosts: (p?.prefs?.hosts || []).join(","),
               hosts_off: (p?.prefs?.hosts_off || []).join(","),
               reads: rnReadKeys(p?.prefs?.reads).join(","),
               tc_off: (p?.prefs?.tc_off || []).join(","), packs_on: (p?.prefs?.packs_on || []).join(","),
               agents_off: (p?.prefs?.agents_off || []).join(","),
               agent_default: rnStartAgent(p?.prefs?.agent_default, p?.prefs?.agents_off),
               sees: (p?.prefs?.sees || []).join(", "),
               reaches: JSON.stringify(rnReachSaid(p?.prefs?.reaches)),
               gate: Object.keys(GATE_IDS).map(k => rnDialVal(p, "gate." + k, "auto")).join(","),
               tests_in: p?.prefs?.tests_in || "node", test_node: rnDialVal(p, "test_node", ""),
               test_change: rnDialVal(p, "test_change", "wait"),
               vm_caps: rnVmCapsOf(p),
               version: p?.version_policy || "locked",
               // The simple fields, each by its row of RN_FIELDS.
               ...Object.fromEntries(RN_SIMPLE.map(f => [f.k, rnFieldOf(f, p)]))};
}

function rnFillPrefs(p){
  // Saved belongs to the save just made, not to a fresh open.
  document.querySelectorAll(".rnbar").forEach(b => { delete b.dataset.saved; });
  // A fresh open draws the node list from what is saved, not from the ticks
  // the last project's dialog left in it (the merged list, 13 Oct).
  const nm = $("rnNodesMore");
  if (nm) delete nm.dataset.drawn;
  rnMore = null;
  // ...nor the test node picked there: thrown away on the way out of the
  // view, it was the first thing the next open of the same space held.
  if ($("rnTestNode")) delete $("rnTestNode").dataset.proj;
  rnPrefWas = rnPrefsOf(p);
  // The simple fields (RN_FIELDS), each element set to its value; a dial is
  // drawn with its choices in rnFillPrefsRest. A select with no value of
  // its own reads as its first option, and the form collects every field
  // whichever section is saved: set on every open, so saving another
  // section never takes the sessions cap down to 1.
  for (const f of RN_SIMPLE) if (!f.dial) $(f.id).value = rnPrefWas[f.k];
  // Said where it is typed: the Profile is the default, this is the exception,
  // and a commit needs both halves from somewhere.
  $("rnGitHint").textContent = rnPrefWas.git_name || rnPrefWas.git_email
    ? "Your commits here use these instead of your Profile."
    : "Empty uses your Profile. Set these to commit here under a different name.";
  $("rnSees").value = rnPrefWas.sees;
  // The last project's rows go before this one's draft is drawn, or the
  // first draw would read them back into it.
  $("rnReachRows").innerHTML = "";
  rnReachDraft = JSON.parse(rnPrefWas.reaches || "[]");
  rnReachEdit = null;
  rnFillNode();
  rnFillPrefsRest(p);
  rnFillReads();
  rnFillAgents();
  rnLoadTools(p);
  rnLockSettings(p);
}

// The project's own sections, read only for an account whose roles do not
// hold Project settings: every control in them dead, and why said on
// each in red, not in a tooltip. Just for you stays live, being the
// account's own; Snapshots and Running sessions say their own reasons.
const RN_LOCKED_SAID = "Read only for you: changing these needs a role that holds Space settings on this space.";
function rnLockSettings(p){
  const locked = p?.may_settings === false;
  document.querySelectorAll("details.rngroup").forEach(d => {
    const k = (d.dataset.sect || "").replace(/^rn:/, "");
    // Repository is each person's own token and its owner's link, each
    // gated where it is drawn, not Space settings'.
    if (["yours", "snapshots", "sessions", "repo"].includes(k)) return;
    const body = d.querySelector(":scope > .body");
    if (!body) return;
    body.querySelector(":scope > .rnlocked")?.remove();
    body.querySelectorAll("input, select, textarea, button").forEach(c => {
      if (locked && !c.disabled){ c.disabled = true; c.dataset.rnlock = "1"; }
      else if (!locked && c.dataset.rnlock){ c.disabled = false; delete c.dataset.rnlock; }
    });
    // Only over something to read: in a section with no field on show (a
    // space's door has no General) the note alone would bring it back.
    if (locked && d.querySelector(RN_SHOWN))
      body.insertAdjacentHTML("afterbegin", `<div class="field rnlocked"><div class="hint">${esc(RN_LOCKED_SAID)}</div></div>`);
  });
}

// The project's node: every node but this container, because local can
// host neither a build (no workspace of its own) nor, on purpose, a
// docker daemon. Shown when there is one to pick; "none" is spelled as an
// option so clearing the binding is a pick rather than a mystery.
//
// The list arrives on its own schedule. The first dialog opened after a
// page load is the one that asks for it, and it fills the picker when the
// answer lands rather than on the next opening, which is what a dialog
// that showed no node until it was closed and opened again was: a
// container restart, then the first press of Settings.
function rnFillNode(){
    const sel = $("rnNode"), wrap = $("rnNodeField");
    // A hosting-only node is a row under Also works on, marked Hosting
    // only, and never the primary (primaryNodes).
    const pick = primaryNodes(rnPrefWas.node);
    if (nodesList === null){
      const opened = rnFor;
      loadNodes().then(() => { if (opened !== null && rnFor === opened){ rnFillNode(); rnBars(); } });
    }
    // Hidden with the rest of the project's own settings when this dialog was
    wrap.hidden = !pick.length;
    // Shown to everybody on the project and changed by grant:
    // a node is shared, so the picker is read-only without `node`.
    sel.disabled = state?.can?.node === false;
    // The places a session is shown are places on a node, so the field is
    // there when a node is.
    $("rnSeesField").hidden = $("rnReachField").hidden = wrap.hidden;
    // What each node carries, on its own option: the node does everything
    // for this project, so the only question left is what is installed on it.
    const tools = n => Object.keys(n.reported?.toolchains || {});
    // The node this project was on, when it has since been un-enrolled: kept,
    // selected and marked "(removed)" in italics, so the person sees where it
    // used to run. Offered on this project's picker
    // only, never on another's. One saved that is not offered for any other
    // reason (not on show to this account) is kept by its name the same way,
    // never drawn as none.
    const row = (state?.projects || []).find(p => p.name === rnFor);
    const kept = !!rnPrefWas.node && nodesList !== null && !pick.some(n => n.id === rnPrefWas.node), removed = kept && !!row?.node_removed;
    const gone = kept
      ? `<option value="${esc(rnPrefWas.node)}"${removed ? ` class="removed"` : ""} selected>${
          esc(row?.node_name || nodesList.find(n => n.id === rnPrefWas.node)?.name || rnPrefWas.node)}${removed ? " (removed)" : ""}</option>` : "";
    drawHTML(sel, `<option value="">none: no builds, tests or sessions until one is picked</option>`
      + gone
      + pick.map(n => `<option value="${esc(n.id)}"${n.id === rnPrefWas.node ? " selected" : ""}>${
          esc(n.name)} (${n.config?.own ? "this machine, " : ""}${esc(n.kind)}, ${n.state === "draining" ? "paused: takes no new work" : esc(n.state)}${n.live === false ? ", quiet" : ""}${
          tools(n).length ? " · " + esc(tools(n).slice(0, 4).join(", ")) : ""})</option>`).join(""));
    sel.value = gone ? rnPrefWas.node : pick.some(n => n.id === rnPrefWas.node) ? rnPrefWas.node : "";
    // The closed picker is italic while the removed node is the one shown.
    sel.classList.toggle("removed", removed && sel.value === rnPrefWas.node);
    // ...and the field shows for it even when no other node is enrolled.
    if (gone) wrap.hidden = $("rnSeesField").hidden = $("rnReachField").hidden = false;
    rnFillNodesMore();
}

// Which of the rows under Also works on are hosting-only nodes (prefs.hosts
// rather than prefs.nodes): the ones the node list marks so, and a named
// one that is gone or no longer hosting-only, kept ticked so Save does not
// drop it without anybody seeing.
function rnHostIds(){
  const was = rnPrefWas.hosts.split(",").filter(Boolean);
  const marked = (nodesList || []).filter(n => n.config?.host_only).map(n => n.id);
  return new Set([...marked, ...was.filter(id => !(nodesList || []).some(n => n.id === id && !n.config?.host_only))]);
}

// Also reaches: addresses a session here may still
// reach where its node filters, each on the project's nodes ticked in its
// form, every one when the project is on one node. All ticked is stored as
// none named, which also covers a node added later.
let rnReachDraft = [];

function rnReachNodes(){
  const primary = $("rnNode").value;
  // The nodes a session may run on: a hosting-only row holds no session.
  const hosts = rnHostIds();
  const more = rnMoreIds().filter(id => !hosts.has(id));
  const ids = primary ? [primary, ...more.filter(x => x !== primary)] : [];
  return ids.map(id => (nodesList || []).find(n => n.id === id) || {id, name: id});
}

// Also reaches as records (the record-lists rule: a
// record's Save writes it at once): an address a row with the nodes it is
// on, read-only with Edit at its right, Edit opening it in place (its
// address, its nodes where the space works on several, Delete, Cancel and
// Save), Add an address over the table. A Save writes the space's list with
// that one changed; the section's own Save is for its other fields.
const REACH_COLS = [{label: "Address"}, {label: "On", w: "minmax(0,1fr)"}, {act: true, w: "5rem"}];
let rnReachEdit = null;           // {i, form: {addr, nodes}}: the row open, i -1 for a new one
function rnDrawReach(focus){
  const box = $("rnReachRows");
  // Nodes Write, as the server asks, not the administrator
  // role: a role of anybody's may give it. A repository's view draws the
  // space's dead (rnSpaceRelock, after each draw).
  const ns = rnReachNodes(), ro = state?.areas ? state.areas.nodes !== "write" : !state?.admin;
  const named = id => ns.find(n => n.id === id)?.name || (nodesList || []).find(n => n.id === id)?.name || id;
  const ed = rnReachEdit;
  const form = (f, i) => formBox({cls: "recform", attrs: `data-i="${i}"`, fields: [
      formField("rnReachAddr", "Address", `<input id="rnReachAddr" data-reachf="addr" value="${esc(f.addr || "")}" autocomplete="off" spellcheck="false"
        placeholder="192.168.1.20 or 192.168.1.20:8080" data-ph-short="address" aria-label="an address a session here may reach">`, {wide: true}),
      ns.length > 1 ? `<div class="fcell fwide rnreachnodes">${ns.map(n => `<label class="ndcap"><input type="checkbox" data-reachfnode value="${esc(n.id)}"${
        !f.nodes.length || f.nodes.includes(n.id) ? " checked" : ""}> ${esc(n.name)}</label>`).join("")}</div>` : ""],
    foot: [i >= 0 ? `<button type="button" class="danger lead" data-reachdel>Delete</button>` : "",
      `<button type="button" data-reachcancel>Cancel</button>`, `<button type="button" class="primary" data-reachsave>Save</button>`]});
  const rows = rnReachDraft.map((e, i) => `<div class="row rnreach${ed?.i === i ? " open" : ""}" data-i="${i}">${tblLine(REACH_COLS, [
      `<code>${esc(e.addr)}</code>`, esc(e.nodes.length ? e.nodes.map(named).join(", ") : "every node it works on"),
      ed?.i === i || ro ? "" : `<button type="button" data-reachedit="${i}">Edit</button>`])}${ed?.i === i ? form(ed.form, i) : ""}</div>`).join("");
  const fresh = ed?.i === -1 ? `<div class="row rnreach open" data-i="-1">${form(ed.form, -1)}</div>` : "";
  drawHTML(box, rows || fresh ? tblWrap(REACH_COLS, fresh + rows, "rnreaches") : "");
  // Empty is no box at all, so the field keeps its rhythm under the label.
  box.hidden = !rows && !fresh;
  $("rnReachAdd").hidden = ro;
  $("rnReachAdd").disabled = ed?.i === -1;
  const keep = () => {
    if (!rnReachEdit) return;
    const o = box.querySelector(".rnreach.open");
    rnReachEdit.form.addr = o?.querySelector("[data-reachf]")?.value.trim() ?? rnReachEdit.form.addr;
    const ticks = [...(o?.querySelectorAll("[data-reachfnode]") || [])];
    if (ticks.length){
      const on = ticks.filter(t => t.checked).map(t => t.value);
      rnReachEdit.form.nodes = on.length === ns.length ? [] : on;
    }
  };
  box.querySelectorAll("[data-reachf], [data-reachfnode]").forEach(el => { el.oninput = keep; el.onchange = keep; });
  box.querySelectorAll("[data-reachedit]").forEach(b => b.onclick = () => {
    const e = rnReachDraft[+b.dataset.reachedit];
    rnReachEdit = {i: +b.dataset.reachedit, form: {addr: e.addr, nodes: [...e.nodes]}};
    rnDrawReach(true);
  });
  box.querySelectorAll("[data-reachcancel]").forEach(b => b.onclick = () => { rnReachEdit = null; rnDrawReach(); });
  box.querySelectorAll("[data-reachsave]").forEach(b => b.onclick = () => {
    keep();
    const {i, form} = rnReachEdit;
    const list = rnReachDraft.map(e => ({addr: e.addr, nodes: [...e.nodes]}));
    const e = {addr: form.addr, nodes: [...form.nodes].sort()};
    if (i < 0) list.push(e); else list[i] = e;
    return rnReachSave(list.filter(x => x.addr));
  });
  box.querySelectorAll("[data-reachdel]").forEach(b => b.onclick = () =>
    rnReachSave(rnReachDraft.filter((_, j) => j !== rnReachEdit.i).map(e => ({addr: e.addr, nodes: [...e.nodes]}))));
  if (focus) box.querySelector(".rnreach.open [data-reachf]")?.focus();
  rnSpaceRelock();
  // Every node keeps each session to its own project's network.
  $("rnReachHint").textContent = !ns.length ? "" : "An address for the whole machine, or address:port for one service.";
}
// A record's Save: the space's list with that one changed, written now;
// running sessions take it at once. The list is drawn as saved on the press,
// and a refusal opens the record again as it was
// typed, saying why.
function rnReachSave(list){
  const was = {draft: rnReachDraft, edit: rnReachEdit, saved: rnPrefWas.reaches};
  return drawNow(() => {
    rnReachDraft = list;
    rnPrefWas.reaches = JSON.stringify(rnReachNow());
    rnReachEdit = null;
    rnDrawReach();
    rnBars();
    return () => { rnReachDraft = was.draft; rnReachEdit = was.edit; rnPrefWas.reaches = was.saved; rnDrawReach(); rnBars(); };
  }, () => postJSON("/api/prefs", {project: rnFor, scope: rnMode === "project" ? "project" : "repository", reaches: list}));
}

// What the section's Save sends: the saved rows, in the stored shape.
function rnReachNow(){ return rnReachSaid(rnReachDraft); }

// What a link of this repository is doing, or why its last one stopped,
// said in its Repository section, where Link was pressed: the job is the
// poll's (state.project_job), which the Spaces list draws as a row of its
// own, and a failure said only there was not said to whoever linked from
// here. Read again whenever the job's poll lands (pJobSeen).
let rnLinking = "";               // the repository whose link this form watched running
function rnRepoJob(){
  const el = $("rnRepoJob");
  if (!el) return;
  const j = state?.project_job || null;
  const mine = !!rnFor && !!j && (j.name === rnFor || j.name === projLabel(rnFor)) && j.kind === "link";
  const failed = mine && !j.running && !!j.error;
  // A link that ended well while this form watched it: the Repository
  // section is read again, since it still said linked to no git host and
  // its fields, filled for the link, read as an unsaved change that the
  // next step out of the view asked about. Not while another section holds
  // an unsaved change, which a redraw would drop.
  if (mine && j.running) rnLinking = rnFor;
  else if (rnLinking && rnLinking === rnFor && mine && !failed){
    rnLinking = "";
    if (rnDirty().every(s => s === "repo")) refresh().then(() => { if (rnFor && !rnDirty().some(s => s !== "repo")) renameProject(rnFor, rnMode); });
  } else if (!mine || failed) rnLinking = "";
  el.hidden = !(mine && (j.running || failed));
  el.classList.toggle("bad", failed);
  if (el.hidden) return;
  if (failed) el.textContent = `The link did not finish: ${j.error}`;
  else drawHTML(el, `Linking: ${esc(j.step || "starting")}<span class="dots"></span>`);
}

// A listbox row: a checkbox, the name, and a quiet note at the right.
// `more` is {attr: its input's own attributes, cls: the row's own class,
// press: markup between the name and the note (a row's one press)}.
const lrow = (value, name, sub, on, more = {}) => `<label class="lrow${more.cls ? ` ${more.cls}` : ""}"><input type="checkbox" ${more.attr ? `${more.attr} ` : ""}value="${esc(value)}"${
    on ? " checked" : ""}><span>${esc(name)}</span>${more.press || ""}${sub ? `<span class="lsub">${esc(sub)}</span>` : ""}</label>`;

// The rest of the set and the hosting-only nodes (prefs.hosts) in one
// list, as records (the record-lists rule: a
// record's Save writes it at once): a node a row with
// what it takes (sessions and containers, or containers alone for one marked
// Hosting only) and its bin, nothing on it to edit, as Hostnames' rows; Add
// a node over the table, a pick of the ones not on it. Each written at once,
// with the primary as it is saved; the primary is never listed twice.
const MORE_COLS = [{label: "Node"}, {label: "Takes", w: "minmax(0,1fr)"}, {act: true, w: "3rem"}];
let rnMore = null;                // the saved set: node ids, the primary's set and the hosting ones
function rnMoreIds(){
  const primary = $("rnNode").value;
  return [...(rnMore || [])].filter(id => id && id !== primary);
}
function rnFillNodesMore(){
  const box = $("rnNodesMore"), hint = $("rnNodesMoreHint"), label = $("rnNodesLabel");
  if (!box) return;
  const primary = $("rnNode").value;
  // Read from what is saved on a fresh open, whether or not the node list
  // has arrived (a draw before it marked a saved second node gone).
  if (!box.dataset.drawn || rnMore === null)
    rnMore = new Set([...rnPrefWas.nodes.split(","), ...rnPrefWas.hosts.split(",")].filter(Boolean).filter(id => id !== rnPrefWas.node));
  // Without a primary there is nothing for a session to also work on, but
  // a hosting-only node still takes the project's containers.
  const others = (nodesList || []).filter(n => n.kind !== "local" && n.state !== "retired" && n.id !== primary
                                            && (primary || n.config?.host_only));
  const ids = rnMoreIds();
  box.parentElement.hidden = box.hidden = hint.hidden = label.hidden = !(others.length || ids.length);
  // Without the `node` grant the list is read alone; a
  // repository's view draws it dead (rnSpaceRelock, at the end).
  const ro = state?.can?.node === false;
  const node = id => (nodesList || []).find(n => n.id === id);
  const rows = ids.map(id => {
    const n = node(id), host = n ? !!n.config?.host_only : rnPrefWas.hosts.split(",").includes(id);
    return `<div class="row rnmore" data-id="${esc(id)}">${tblLine(MORE_COLS, [
      `${esc(n?.name || id)}${host ? ` <span class="pill">Hosting only</span>` : ""}`,
      esc(!n && host ? "not a hosting node now" : `${host ? "its containers" : "its sessions and containers"}${n ? `, ${n.state === "draining" ? "paused" : n.state}${n.live === false ? ", quiet" : ""}` : ""}`),
      ro ? "" : rmIcon(`data-morerm="${esc(id)}"`, `take ${n?.name || id} off`)])}</div>`;
  }).join("");
  const offer = others.filter(n => !ids.includes(n.id));
  drawHTML(box, `${ro || !offer.length ? "" : `<div class="addbar ctlrow rnmoreadd">
      <select data-moreadd aria-label="a node to add">${optionList(offer.map(n => [n.id, n.config?.host_only ? `${n.name} (Hosting only)` : n.name]), "")}</select>
      <button type="button" data-moreaddgo>Add a node</button></div>`}
    ${rows ? tblWrap(MORE_COLS, rows, "rnmores") : `<div class="hint">none: its sessions and containers are on its node alone</div>`}`);
  box.querySelector("[data-moreaddgo]")?.addEventListener("click", () => {
    const id = box.querySelector("[data-moreadd]")?.value;
    if (id) rnMoreSave(new Set([...(rnMore || []), id]));
  });
  box.querySelectorAll("[data-morerm]").forEach(b => b.onclick = () => {
    const keep = new Set(rnMore || []); keep.delete(b.dataset.morerm);
    return rnMoreSave(keep);
  });
  // Drawn from what is saved until a draw has had nodes to draw.
  if (nodesList !== null) box.dataset.drawn = "1";
  rnSpaceRelock();
  // Also reaches ticks among these, so it is drawn after them.
  rnDrawReach();
}
// A record's Save: the set written now, with the primary as it is saved; a
// session running keeps what it started with until it starts again. The row
// is added or taken off on the press, and put back
// saying why on a refusal.
async function rnMoreSave(set){
  const primary = rnPrefWas.node;
  const hosting = id => !!(nodesList || []).find(n => n.id === id)?.config?.host_only
    || (!(nodesList || []).some(n => n.id === id) && rnPrefWas.hosts.split(",").includes(id));
  const more = [...set].filter(id => id && id !== primary);
  const nodes = primary ? [primary, ...more.filter(id => !hosting(id))] : [];
  const hosts = more.filter(hosting);
  const was = {more: rnMore, nodes: rnPrefWas.nodes, hosts: rnPrefWas.hosts}, name = rnFor;
  const j = await drawNow(() => {
    rnMore = new Set(more);
    rnPrefWas.nodes = nodes.join(","); rnPrefWas.hosts = hosts.join(",");
    rnFillNodesMore();
    rnBars();
    return () => { rnMore = was.more; rnPrefWas.nodes = was.nodes; rnPrefWas.hosts = was.hosts; rnFillNodesMore(); rnBars(); };
  }, () => postJSON("/api/prefs", {project: name, scope: rnMode === "project" ? "project" : "repository", nodes, hosts}));
  if (!j.error && myLiveSession(name)) notify(`${projLabel(name)} saved; its running session keeps the nodes it started with until it starts again`);
}

// ---- Releases: what each of a release's files is for ---------------
// A list of records (the record-lists rule): a file's name and what it is
// for, each row's Edit opening it in place and its Save writing the whole
// list at once; Add a file over the table.
const REL_COLS = [{label: "File", w: "minmax(0,14rem)"}, {label: "What it is for", w: "minmax(0,1fr)"}, {act: true, w: "4.5rem"}];
let rnRelFiles = [], rnRelEdit = null;     // the saved rows; the row open for editing (-1: a new one)
function rnDrawRelFiles(){
  const box = $("rnRelFiles");
  if (!box) return;
  const ro = rnFor && (state?.projects || []).find(x => x.name === rnFor)?.may_settings === false;
  // A row's Edit opens its form in place, as every record's does.
  const edit = (r, i) => `<div class="row rnrelf open" data-relf="${i}">${formBox({cls: "recform", fields: [
      formField(`rnRelName${i}`, "File", `<input id="rnRelName${i}" data-relname maxlength="120" spellcheck="false" autocomplete="off" value="${esc(r.name)}" placeholder="myapp-@VER@.apk">`),
      formField(`rnRelWhat${i}`, "What it is for", `<textarea id="rnRelWhat${i}" class="proseline" rows="1" data-relwhat maxlength="400" placeholder="The Android app">${esc(r.what)}</textarea>`)],
    foot: [i >= 0 ? `<button type="button" class="danger lead" data-relrm="${i}">Delete</button>` : "",
      `<button type="button" class="stop" data-relstop>Cancel</button>`, `<button type="button" class="primary" data-relsave>Save</button>`]})}</div>`;
  const rows = (rnRelEdit === -1 ? edit({name: "", what: ""}, -1) : "")
    + rnRelFiles.map((r, i) => rnRelEdit === i ? edit(r, i)
    : `<div class="row rnrelf" data-relf="${i}">${tblLine(REL_COLS, [
        `<span class="data">${esc(r.name)}</span>`, esc(r.what || "not described: listed by its name"),
        ro ? "" : `<button type="button" data-reledit>Edit</button>`])}</div>`).join("");
  drawHTML(box, `${ro || rnRelEdit !== null ? "" : `<div class="addbar ctlrow"><button type="button" data-reladd>Add a file</button></div>`}
    ${rows ? tblWrap(REL_COLS, rows, "rnrelfs") : `<div class="hint">none described: a release's files are listed by their names</div>`}`);
  box.querySelector("[data-reladd]")?.addEventListener("click", () => { rnRelEdit = -1; rnDrawRelFiles(); box.querySelector("[data-relname]")?.focus(); });
  box.querySelectorAll("[data-reledit]").forEach(b => b.onclick = () => { rnRelEdit = Number(b.closest("[data-relf]").dataset.relf); rnDrawRelFiles(); });
  box.querySelectorAll("[data-relstop]").forEach(b => b.onclick = () => { rnRelEdit = null; rnDrawRelFiles(); });
  box.querySelectorAll("[data-relrm]").forEach(b => b.onclick = () => rnSaveRelFiles(rnRelFiles.filter((_, i) => i !== Number(b.dataset.relrm))));
  box.querySelectorAll("[data-relsave]").forEach(b => b.onclick = () => {
    const row = b.closest("[data-relf]"), i = Number(row.dataset.relf);
    const name = row.querySelector("[data-relname]").value.trim(), what = row.querySelector("[data-relwhat]").value.trim();
    if (!name) return notify("a file's name is needed: myapp-@VER@.apk, or *.sha256", true);
    if (rnRelFiles.some((r, k) => k !== i && r.name === name)) return notify(`${name} is described already`, true);
    const next = rnRelFiles.slice();
    if (i < 0) next.push({name, what}); else next[i] = {name, what};
    return rnSaveRelFiles(next, {name, what});
  });
}
// The list drawn as saved on the press; a refusal
// opens the row again with what was `typed` in it, saying why.
function rnSaveRelFiles(files, typed = null){
  const was = {files: rnRelFiles, edit: rnRelEdit};
  return drawNow(() => {
    rnRelFiles = files;
    rnRelEdit = null;
    rnDrawRelFiles();
    return () => {
      rnRelFiles = was.files; rnRelEdit = was.edit;
      rnDrawRelFiles();
      const row = typed && $("rnRelFiles")?.querySelector(`[data-relf="${was.edit}"]`);
      if (row){
        row.querySelector("[data-relname]").value = typed.name;
        // A prose line grows as it is typed in: told so, since what was typed is put back by hand.
        const what = row.querySelector("[data-relwhat]");
        what.value = typed.what;
        what.dispatchEvent(new Event("input"));
      }
    };
  }, () => postJSON("/api/prefs", {project: rnFor, scope: "repository", files}));
}

// The projects a session here may read: every other project this account
// sees, a listbox row each, ticked from the settings. Read-only there by
// construction (users.with_reads), so the hint under it can say so plainly.
// ---- the Toolchains group -------------------------------------------
// The toolchains installed on the project's node, as the Installed page
// lists them, and every tool pack: a row each, ticked when its sessions may
// use it. Fetched when the settings open; null until it has arrived.
let rnToolsList = null;
// The agent skills AerieOS ships, as the server names them: [{name, about}].
let rnSkillsOwn = [];
// The node whose store the rows are of: where a pack's skill is read.
let rnToolsNode = "";
function rnLoadTools(p){
  return reading("rn.tools", async () => {
    rnToolsList = null;
    $("rnToolsField").hidden = false;
    drawHTML($("rnTools"), `<div class="hint">reading the toolchains on its node…</div>`);
    const node = p?.prefs?.node || "";
    const j = await getJSON("/api/toolchains" + (node ? `?node=${encodeURIComponent(node)}` : ""));
    if (p?.name && p.name !== rnFor) return;          // another project's settings opened meanwhile
    // A coding agent's pack is no toolchain to switch here: it follows the
    // space's Coding agents, under it.
    rnToolsList = (j.items || []).filter(i => (i.installed || i.pack) && i.pack?.kind !== "agent");
    rnSkillsOwn = Array.isArray(j.skills_shipped) ? j.skills_shipped : [];
    rnToolsNode = node;
    rnFillTools();
  });
}
// What a pack's row calls it: a tool pack, one that also carries agent
// skills, or a pack that is its skills alone, with how many.
function rnPackSaid(pack){
  const n = (pack.skills || []).length, skills = n === 1 ? "one agent skill" : `${n} agent skills`;
  return n ? `tool pack with ${skills}` : "tool pack";
}
const RN_OWN_SKILLS = "aerie-skills";
function rnFillTools(){
  const box = $("rnTools");
  if (!box || rnToolsList === null) return;
  const off = new Set(rnPrefWas.tc_off.split(",").filter(Boolean)), on = new Set(rnPrefWas.packs_on.split(",").filter(Boolean));
  const shipped = rnToolsList.filter(i => !i.pack).sort((a, b) => a.label.localeCompare(b.label));
  // A pack that is its skills alone is a row of the skills' own list below.
  const packs = rnToolsList.filter(i => i.pack && i.pack.kind !== "skills").sort((a, b) => a.label.localeCompare(b.label));
  const skillPacks = rnToolsList.filter(i => i.pack?.kind === "skills").sort((a, b) => a.label.localeCompare(b.label));
  const row = (i, attr, ticked, sub) => lrow(i.name, i.label, sub, ticked, {attr});
  const added = i => `added by ${i.pack.by || "an administrator"}${i.installed ? "" : "; not installed on its node yet"}`;
  // One skill of a pack, under its pack's row: ticked unless the space left
  // it off, which is kept among the toolchains left off as PACK;NAME
  // (skillsshipped.off_key), so the one Save of the section writes it. Its
  // tick is held while its pack's is off, and kept for when it is on again.
  // Read shows its SKILL.md: AerieOS's own from the controller (read true),
  // a pack's from the space's node where the pack is installed there (read
  // its pack's name), asked of that node's agent.
  const skill = (pack, k, read) => lrow(`${pack};${k.name}`, k.name, k.about || "", !off.has(`${pack};${k.name}`),
    {cls: "lskill", attr: `data-shipped data-rnskill="${esc(pack)}"`,
     press: read ? `<button type="button" class="link" data-rnskillread="${esc(k.name)}"${read === true ? "" : ` data-rnskillpack="${esc(read)}"`}>Read</button>` : ""});
  const skills = (pack, ks, read) => (ks || []).map(k => skill(pack, k, read)).join("");
  const count = ks => (ks || []).length === 1 ? "one skill" : `${(ks || []).length} skills`;
  // A pack's skills are read where they are: on the space's node, once the pack is installed there.
  const readAt = i => i.installed && rnToolsNode ? i.name : false;
  drawHTML(box, shipped.map(i => row(i, "data-shipped", !off.has(i.name), i.version || "installed"))
    .concat(packs.map(i => row(i, "data-pack", on.has(i.name), `${rnPackSaid(i.pack)}, ${added(i)}`) + skills(i.name, i.pack.skills, readAt(i)))).join("")
    || `<div class="hint">nothing is installed on its node yet: the Library installs toolchains and tool packs there</div>`);
  // AerieOS's own agent skills, one row to switch all of them: on for
  // every space unless it is left unticked here, and kept among the
  // toolchains left off under the name the server reads
  // (skillsshipped.SWITCH). Then each skills pack. Under each, its skills.
  const sbox = $("rnSkills");
  if (sbox){
    drawHTML(sbox, (rnSkillsOwn.length ? [row({name: RN_OWN_SKILLS, label: "AerieOS's own"}, "data-shipped", !off.has(RN_OWN_SKILLS), count(rnSkillsOwn))
                                          + skills(RN_OWN_SKILLS, rnSkillsOwn, true)] : [])
      .concat(skillPacks.map(i => row(i, "data-pack", on.has(i.name), `${(i.pack.skills || []).length ? count(i.pack.skills) : "no skill listed"}; ${added(i)}`)
                                  + skills(i.name, i.pack.skills, readAt(i)))).join("")
      || `<div class="hint">none yet: the Library's Skills shelf has them</div>`);
  }
  for (const b of [box, sbox].filter(Boolean)){
    b.querySelectorAll("input").forEach(i => i.onchange = () => { rnSkillsHeld(); rnBars(); });
    b.querySelectorAll("[data-rnskillread]").forEach(x => x.onclick = e => { e.preventDefault(); rnSkillRead(x); });
  }
  rnSkillsHeld();
  rnSpaceRelock();
}
// A skill's tick answers only while its pack's is on: held, never cleared.
function rnSkillsHeld(){
  document.querySelectorAll("#rnTools input[data-rnskill], #rnSkills input[data-rnskill]").forEach(i => {
    if (i.dataset.spacelock) return;
    const own = [...i.closest(".lbox").querySelectorAll("input:not([data-rnskill])")].find(x => x.value === i.dataset.rnskill);
    i.disabled = !!own && !own.checked;
    i.closest(".lrow").classList.toggle("held", i.disabled);
  });
}
// Read beside a skill: its SKILL.md under its row, as a session's agent
// reads it; the press after puts it away.
async function rnSkillRead(b){
  const row = b.closest(".lrow"), open = row.nextElementSibling?.matches?.(".libskilltext") ? row.nextElementSibling : null;
  if (open){ open.remove(); b.textContent = "Read"; return; }
  if (b.dataset.reading) return;
  b.dataset.reading = "1"; drawHTML(b, `reading<span class="dots"></span>`);
  const pack = b.dataset.rnskillpack;
  const j = await getJSON(`/api/skills?name=${encodeURIComponent(b.dataset.rnskillread)}${
    pack ? `&pack=${encodeURIComponent(pack)}&node=${encodeURIComponent(rnToolsNode)}` : ""}`);
  delete b.dataset.reading;
  if (!b.isConnected) return;
  b.textContent = j.error ? "Read" : "Put away";
  if (j.error){ notify(j.error, true); return; }
  const pre = document.createElement("pre");
  pre.className = "libskilltext mono"; pre.textContent = String(j.text || "").trim();
  row.after(pre);
}
// The rows of the two lists a space's toolchains and skills are switched in.
function rnToolRows(attr){ return document.querySelectorAll(`#rnTools input[${attr}], #rnSkills input[${attr}]`); }

// A list setting read off its rows (toolchains and packs, the spaces read,
// the agents and the hosting nodes left off), in its saved order. A saved
// name with no row (a pack since removed, a toolchain gone from the node, a
// space deleted) stays as saved: the form cannot draw it, and not drawing it is no change
// (the group opened marked unsaved). A drawn one stays while its row
// still says so, and one newly said goes on the end.
function rnRowsList(saved, inputs, says){
  const rows = [...inputs], drawn = new Set(rows.map(i => i.value)), now = rows.filter(says).map(i => i.value);
  const was = saved.split(",").filter(Boolean);
  return [...was.filter(n => !drawn.has(n) || now.includes(n)), ...now.filter(n => !was.includes(n))].join(",");
}

// The coding agents a session here may run beside the table's first, which
// every space has: each a row to tick, from the agent table; ticked is allowed.
function rnFillAgents(off = rnPrefWas.agents_off, dflt = rnPrefWas.agent_default){
  const box = $("rnAgents");
  if (!box) return;
  const was = new Set(String(off || "").split(",").filter(Boolean));
  // None in the Library yet (none ships with AerieOS): said, where an empty
  // box under "One always stays on" said nothing; the pick of which one
  // Start opens and how each is guarded have nothing to list, and are away.
  const none = !agentsLive().length;
  drawHTML(box, none ? `<div class="empty">No coding agent is in the Library yet: one added there is listed here, to allow or leave out of this space.</div>`
    : agentsLive().map(a => lrow(a.id, a.name, a.product, !was.has(a.id))).join(""));
  for (const id of ["rnAgentDefault", "rnAgentGuards"]){ const cell = $(id)?.closest(".fcell"); if (cell) cell.hidden = none; }
  // Which guards hold for which agent, said rather than implied.
  const g = $("rnAgentGuards");
  if (g) drawHTML(g, agentsLive().map(a => `<div><b>${esc(a.name)}</b>: ${esc(AGENT_GUARDS[a.id] || "")}${
    a.skills ? "" : "; it is given no agent skills, its pack naming no folder it reads them from"}</div>`).join(""));
  // The one Start opens: an agent left ticked, the table's first first.
  const sel = $("rnAgentDefault");
  const offer = () => {
    const off2 = new Set([...box.querySelectorAll("input:not(:checked)")].map(i => i.value));
    const cur = sel.value || dflt;
    const on = agentsLive().filter(a => !off2.has(a.id));
    drawHTML(sel, on.map(a => `<option value="${esc(a.id)}"${a.id === cur ? " selected" : ""}>${esc(a.name)}</option>`).join(""));
    if (!sel.value) sel.value = on[0]?.id || "";
    // One agent stays on: the last one ticked is held, and its row says so.
    const ticked = [...box.querySelectorAll("input:checked")];
    box.querySelectorAll("input").forEach(i => {
      const held = ticked.length === 1 && i === ticked[0];
      if (!i.dataset.rnlock) i.disabled = held;
      const sub = i.closest(".lrow").querySelector(".lsub");
      if (!sub) return;
      sub.dataset.was ??= sub.textContent;
      sub.textContent = held ? `${sub.dataset.was} · one agent stays on` : sub.dataset.was;
    });
  };
  if (sel){ sel.value = ""; offer(); box.querySelectorAll("input").forEach(i => i.addEventListener("change", offer)); }
  // Drawn again on a revert, after rnLockSettings ran: held the same way.
  if ((state?.projects || []).find(x => x.name === rnFor)?.may_settings === false)
    box.querySelectorAll("input").forEach(i => { i.disabled = true; i.dataset.rnlock = "1"; });
}

function rnFillReads(){
  const box = $("rnReads"), wrap = $("rnReadsField");
  if (!box) return;
  // What it reads is projects: every other one, by its name, the
  // value its key, which is what a read names; a read written as one of its
  // repositories ticks it too.
  const was = new Set(rnPrefWas.reads.split(",").filter(Boolean));
  const own = reposOf(rnFor);
  const others = projectList().filter(c => c.key !== own).sort((a, b) => a.name.localeCompare(b.name));
  wrap.hidden = !others.length;
  drawHTML(box, others.map(c => lrow(c.key, c.name,
    c.rows.length === 1 ? (c.rows[0].git ? `git: ${c.rows[0].git}` : "no git") : c.rows.length ? `${c.rows.length} repositories` : "no repository yet",
    was.has(c.key))).join(""));
  // AerieOS's owner's alone: shown to everybody,
  // changed by the owner, and why not said on the row (not a tooltip).
  const mine = state?.can?.reads !== false;
  box.querySelectorAll("input").forEach(i => { i.disabled = !mine; });
  $("rnReadsWhy").hidden = mine;
}

// On the space's own door, under a dial, each repository that sets it apart
// and what it holds (the space's settings are the
// whole picture); nothing elsewhere.
function rnDialApart(el, p, f, modes){
  // Under the dial, in its cell.
  const at = el;
  if (!at) return;
  let line = at.nextElementSibling?.classList.contains("rnapart") ? at.nextElementSibling : null;
  const gate = f.startsWith("gate.") ? f.slice(5) : "";
  const members = rnMode === "project" ? (state?.repos?.[reposOf(p?.name)]?.members || []) : [];
  const apart = members.map(m => (state?.projects || []).find(x => x.name === m)).filter(Boolean)
    .filter(mp => (mp.prefs?.overrides || []).includes(f))
    .map(mp => { const v = gate ? mp.prefs?.gate?.[gate] : mp.prefs?.[f];
      return `${projLabel(mp.name)}: ${(modes.find(([m]) => m === v) || [v, v || "its own"])[1]}`; });
  if (!apart.length){ line?.remove(); return; }
  if (!line){ line = document.createElement("div"); line.className = "hint rnapart"; at.after(line); }
  line.textContent = `Set apart: ${apart.join("; ")}`;
}

// The test node picker: the session's own node, then each of the
// project's nodes by name as the Node picker names them; the field is
// drawn only when the project has a node to pick.
function rnFillTestNode(p){
  const sel = $("rnTestNode"), f = $("rnTestNodeF");
  if (!sel || !f) return;
  const names = new Map([...($("rnNode")?.options || [])].map(o => [o.value, o.textContent]));
  const ids = [...new Set([p?.prefs?.node, ...(p?.prefs?.nodes || [])].filter(Boolean))];
  // The one saved, still where the tests run when the node has since been
  // taken off the space: listed saying so, never drawn as another.
  const saved = rnDialVal(p, "test_node", ""), off = saved && saved !== "inherit" && !ids.includes(saved);
  if (off) ids.push(saved);
  // Filled again while the dialog is open (the nodes landing, a poll): a
  // pick made since stays, as long as it is this project's and still offered;
  // the saved value otherwise.
  const picked = sel.dataset.proj === `${rnMode}:${p?.name || ""}` && sel.options.length ? sel.value : null;
  // Named off the Node picker's options, else off the nodes list, else by
  // id (a dialog opened before the picker was drawn listed ids).
  const named = id => names.get(id) || (nodesList || []).find(n => n.id === id)?.name || id;
  // A repository may set its own apart from its space's, as a dial.
  const inh = rnDialMode(p) === "inherit", sv = p?.prefs?.project_dials?.test_node || "";
  drawHTML(sel, (inh ? `<option value="inherit">as the space (${esc(sv ? named(sv) : "the session's own node")})</option>` : "")
    + `<option value="">the session's own node</option>` + ids.map(id => `<option value="${esc(id)}">${esc(named(id))}${off && id === saved ? ", no longer one of its nodes" : ""}</option>`).join(""));
  sel.dataset.proj = `${rnMode}:${p?.name || ""}`;
  sel.value = picked !== null && (picked === "" || picked === "inherit" || ids.includes(picked)) ? picked : saved;
  f.hidden = true;
}
// Tests run, one choice: the test node (the space's, as the space,
// or the session's own) and, where the repository has a dev instance whose
// image may carry the tests, whether they run in it first or only there.
// The two pickers it sets stay the values' holders.
function rnFillTests(canDev){
  const sel = $("rnTests"), node = $("rnTestNode"), dev = $("rnDevTest");
  if (!sel || !node || !dev) return;
  const nodes = [...node.options].map(o => [o.value, o.textContent]);
  const on = t => /^as the space/.test(t) ? `on the space's test node (${t.replace(/^as the space \(|\)$/g, "")})` : `on ${t}`;
  const opts = [...nodes.map(([v, t]) => [`node|${v}`, on(t)]),
                ...(canDev ? [...nodes.map(([v, t]) => [`up|${v}`, `in its dev instance when it is up, else ${on(t)}`]),
                              ["only|", "only in its dev instance"]] : [])];
  drawHTML(sel, optionList(opts));
  const want = `${dev.value || "node"}|${dev.value === "only" ? "" : node.value}`;
  sel.value = opts.some(([v]) => v === want) ? want : opts[0]?.[0] || "";
  sel.onchange = () => {
    const [t, n] = sel.value.split("|");
    dev.value = t; if (t !== "only") node.value = n;
    dev.dispatchEvent(new Event("change", {bubbles: true}));
  };
}
// The model routers that allow this space, read-only: each
// a link to the router's page on its node, where it is granted.
function rnFillRouter(p){
  const el = $("rnRouterSaid");
  if (!el) return;
  const on = p?.router_on || [];
  drawHTML(el, on.length
    ? `may use the router on ${on.map(r => `<button type="button" class="namelink" data-rnrouter="${esc(r.node)}">${esc(r.name)}</button>${r.deployed ? "" : " (not deployed)"}`).join(", ")}${
        p?.router?.models?.length ? `, ${p.router.models.length} model${p.router.models.length === 1 ? "" : "s"}` : ""}: granted on its page`
    : "no model router allows this space: one is granted on the router's page, on its node");
  el.querySelectorAll("[data-rnrouter]").forEach(b => b.onclick = () => { if (!$("rnmodal").hidden) closeRename(); openThing(b.dataset.rnrouter, "service:model-router"); });
}

function rnFillPrefsRest(p){
  rnFillRouter(p);
  // Offered only where there is a container to run in: the Docker tab knows
  // which projects have one, and `has_compose` on the project row is the
  // same answer without asking it.
  const canDevTest = !!(p?.has_compose || (p?.prefs?.tests_in || "node") !== "node");
  $("rnTestWhere").hidden = true;
  $("rnDevTest").value = p?.prefs?.tests_in || "node";
  rnFillTestNode(p);
  rnFillTests(canDevTest);
  // In a repository's notebook the space's dials and its own sit side by
  // side; the line over them says which is which, so a change to one of the
  // space's is not mistaken for this repository's alone.
  $("rnGateMayLabel").textContent = "Auto lands it, Ask holds it for your approval, Deny refuses it."
    + (rnDialMode(p) === "inherit" ? " One with an \"as the space\" choice is this repository's own; the others are the space's, and a change to one here is the space's, for every repository in it." : "");
  // The test-run pick inherits too: its "as the project"
  // option is drawn here, the two words being the markup's own.
  {
    const el = $("rnTestChange"), inh = rnDialMode(p) === "inherit", opt = el.querySelector('option[value="inherit"]');
    const pv = p?.prefs?.project_dials?.test_change || "wait";
    if (inh && !opt) el.insertAdjacentHTML("afterbegin", `<option value="inherit"></option>`);
    else if (!inh && opt) opt.remove();
    if (inh) el.querySelector('option[value="inherit"]').textContent = `as the space (${pv === "restart" ? "interrupts" : "waits"})`;
    el.dataset.inherit = inh ? pv : "";
    el.value = rnDialVal(p, "test_change", "wait");
  }
  rnRelFiles = (p?.prefs?.files || []).map(r => ({name: r.name, what: r.what}));
  rnRelEdit = null;
  rnDrawRelFiles();
  // Every dial here is a select filled once with its words and set to the
  // project's value: one helper for all of them (consistency pass), where
  // each was a copy of the same eight lines.
  const pick = (id, choices, value) => {
    const el = $(id), sig = JSON.stringify(choices);
    // Built again when its words change: "as the project (deny)" names
    // the project's value, which another project's door may differ on.
    if (el.dataset.built !== sig){
      drawHTML(el, optionList(choices));
      el.dataset.built = sig;
    }
    el.value = value;
    // What "as the project" stands for, for the glance to count it as.
    el.dataset.inherit = choices[0]?.[0] === "inherit" ? (choices[0][1].match(/\(([^)]*)\)/) || [])[1] || "" : "";
    return el;
  };
  // Each dial: the project's default on its own door, this
  // repository's override or "as the project" in its notebook.
  const dial = (id, f, modes, dflt) => {
    const el = pick(id, rnDialChoices(p, f, modes, dflt), rnDialVal(p, f, dflt));
    rnDialApart(el, p, f, modes);
    return el;
  };
  // ...and a dial that is a row of RN_FIELDS, by its field: the row names
  // its element and its default.
  const fieldDial = (k, modes) => {
    const f = RN_SIMPLE.find(x => x.k === k);
    return dial(f.id, k, modes, f.dial);
  };
  for (const [k, id] of Object.entries(GATE_IDS)) dial(id, "gate." + k, gateChoices(k), "auto");
  // Auto and deny only: a report has nothing to hold for approval.
  fieldDial("report", GATE_MODES.filter(([v]) => v !== "ask"));
  fieldDial("sign", GATE_MODES);
  fieldDial("release", GATE_MODES);
  fieldDial("keys", GATE_MODES);
  pick("rnGateVersion", Object.entries(POLICY_LABEL), p?.version_policy || "locked");
  // docker-write's to change (the grant), so not offered otherwise.
  fieldDial("devbuild", GATE_MODES).closest(".fcell").hidden = state?.can?.["docker-write"] === false;
  // ...and its VMs', the VMs area's to change, deny unless set.
  fieldDial("makevms", GATE_MODES).closest(".fcell").hidden = state?.can?.["vms-write"] === false;
  // ...and its deploys, Deploy Write's to hand a session.
  fieldDial("kube", GATE_MODES).closest(".fcell").hidden = state?.can?.deploy === false;
  // A schedule of what a session may already do by hand: ask unless set.
  fieldDial("schedules", GATE_MODES);
  fieldDial("installpacks", GATE_MODES).closest(".fcell").hidden = state?.can?.curate === false;
  rnVmCapsSet(rnVmCapsOf(p));
  // What its VMs may hold, wherever this account may change VMs at all.
  // Never by the Make VMs dial: the limit holds whoever makes them, a
  // person on the VMs page included, and a space whose own dial is Deny
  // while one of its repositories sets it apart had no place to raise the
  // limit that repository's VMs are held to.
  const vmsCaps = (slide = true) => showBlock($("rnVmCapsRow"), state?.can?.["vms-write"] !== false, slide);
  rnVmCapsShown = vmsCaps;
  vmsCaps(false);
  rnDrawPrefs();
}

// The project's VM limits, as one string so the dirty check
// compares it as it does every other field; memory shown in GB.
function rnVmCapsOf(p){
  const c = p?.prefs?.vm_caps || {count: 4, vcpus: 8, mem_mb: 16384, disk_gb: 200};
  return JSON.stringify({count: c.count, vcpus: c.vcpus, mem_mb: c.mem_mb, disk_gb: c.disk_gb});
}
function rnVmCapsNow(){
  const n = id => Math.max(0, Math.round(+$(id).value || 0));
  // A saved memory that is no whole number of GB is drawn rounded, and is
  // itself until the number drawn is another.
  const was = JSON.parse(rnPrefWas.vm_caps || "{}").mem_mb, gb = n("rnVmMem");
  return JSON.stringify({count: n("rnVmCount"), vcpus: n("rnVmCpus"), mem_mb: was !== undefined && Math.round(was / 1024) === gb ? was : gb * 1024,
                         disk_gb: n("rnVmDisk")});
}
function rnVmCapsSet(s){
  const c = JSON.parse(s || "{}");
  $("rnVmCount").value = c.count ?? 4; $("rnVmCpus").value = c.vcpus ?? 8;
  $("rnVmMem").value = Math.round((c.mem_mb ?? 16384) / 1024); $("rnVmDisk").value = c.disk_gb ?? 200;
}

function rnDrawPrefs(){
  const p = (state?.projects || []).find(x => x.name === rnFor);
  // Ghosted where no session can start: a project locked against this
  // account. The model and effort are not here any more: a session
  // starts on the ones picked in the agent's menu each time.
  const shut = !!p?.locked_me;
  $("rnReply").disabled = $("rnAsks").disabled = shut;
  $("rnPrefHint").textContent = shut
    ? lockedWhy(p) + "."
    : "Applied the next time a session starts here. The model and effort are picked each time a session starts, in Start agent's menu.";
}

// ---- the dialog's forms, drawn at load ----------------------------------

// Seven sections of the dialog are forms, written here rather than in
// index.html so each is formBox: its Save bar is the form's foot (rnBars puts
// its verbs there) and ends where its fields end, as a row of a field's own
// buttons does (no .ctlrow cap in a form). Drawn once by bootMarkup, before
// boot wires the dialog, with every id the dialog fills and reads.
const RN_STATE = `<span class="state"></span>`;
// What a section has on show, from its <details>: a field, or a form's field;
// its own Save bar does not count. The stylesheet's .rngroup rule is the same.
const RN_SHOWN = ":scope > .body > .field:not([hidden]):not(.rnbarf), :scope > .body > .fbox:not([hidden]) > .fgrid > :not([hidden]), "
  + ":scope > .body > .fbox:not([hidden]) > .fgroup:not([hidden]) > .fgrid > :not([hidden])";
function rnDrawForms(){
  // One of Agents may's dials: its words filled in when the space is read.
  const rnGate = (id, label, help, attrs = "") => formField(id, label, `<select id="${id}"></select>`, {help, attrs});
  const forms = {
    // A repository's name; a space's door has no General, its name being the
    // card's back's (.rngroup's own rule draws a group with nothing shown as
    // nothing).
    project: formBox({state: RN_STATE, fields: [
      formField("rnName", "Name", `<input id="rnName" maxlength="100" autocomplete="off" spellcheck="false"><div class="hint" id="rnHint"></div><div class="hint" id="rnPreview" hidden></div>`,
        {attrs: `id="rnNameField"`})]}),
    // Agents may: everything a session may or may not do on this space, in one
    // place, each dial on its own, asking first, or not
    // at all, in the groups a person looks for it under
    // (one grid of fifteen read as a heap). What a session ENTERS into the
    // notebook is creation only: what is already on a list a session may still
    // tick, note and reword (roadmap #27). A code-less door has no notebook,
    // no shipping and no test runs (data-rncode). Lent to the Permissions view
    // (nb-permissions.js lendDials).
    agents: `<div class="field"><div class="hint" id="rnGateMayLabel">Auto lands it, Ask holds it for your approval, Deny refuses it.</div></div>${
      formBox({state: RN_STATE, attrs: `id="rnGateField"`, groups: [
      {head: "The notebook", attrs: "data-rncode", fields: [
        rnGate("rnGateRoadmap", "Add to roadmap", "new roadmap items from a session"),
        rnGate("rnGateBugs", "File bugs", "new bug reports from a session"),
        rnGate("rnGateRules", "Add rules", "new house rules from a session"),
        rnGate("rnGateDesign", "Add to the design", "the design language and pages saved from a session"),
        rnGate("rnGateWiki", "Write the wiki", "wiki pages written or removed by a session")]},
      // The space's container (devbuild: rebuild it, change its env, create it
      // where there is none, remove it), its VMs, its Kubernetes
      // environments (one marked production asks a person
      // whatever this says): deny by default. A tool on a session's node asks by default: a
      // toolchain goes into a node's store and a pack joins every node's
      // catalog, so a person who may curate it answers. A person's lent
      // Windows PC is somebody's own machine: deny by default,
      // and Ask puts each use in front of the person at it.
      {head: "Building and running", fields: [
        rnGate("rnGateSettings", "Fill in build and test", "the build, test and outputs fields from a session", "data-rncode"),
        rnGate("rnGateDocker", "Run its container", "rebuilding, changing the env of, creating or removing this space's container, from a session"),
        rnGate("rnGateVms", "Make VMs", "making, starting, stopping, snapshotting and removing this space's VMs, from a session"),
        rnGate("rnGateKube", "Deploy to Kubernetes", "deploying to and rolling back this space's Kubernetes environments, from a session"),
        rnGate("rnGateSched", "Set schedules", "putting a rebuild of its container or a deploy on a timetable, from a session, each run held to that action's own setting"),
        rnGate("rnGatePacks", "Install a tool pack", "installing a toolchain, or a tool pack from the vetted catalog, on a session's node, from a session")]},
      // What its VMs may hold in all, whoever makes them: shown whatever
      // the dial above says (rnVmCapsShown).
      {head: "Its VMs may hold", says: "In all, whoever makes them: a VM that would pass one is refused with the limit named. Each node also keeps 2 GB of memory and 10 GB of disk for itself.",
       attrs: `id="rnVmCapsRow" data-own-show`, fields: [
        formField("rnVmCount", "VMs", `<input id="rnVmCount" type="number" min="0" max="64" step="1" inputmode="numeric">`, {short: true}),
        formField("rnVmCpus", "vCPUs", `<input id="rnVmCpus" type="number" min="0" max="256" step="1" inputmode="numeric">`, {short: true}),
        formField("rnVmMem", "Memory, GB", `<input id="rnVmMem" type="number" min="0" max="1024" step="1" inputmode="numeric">`, {short: true}),
        formField("rnVmDisk", "Disk, GB", `<input id="rnVmDisk" type="number" min="0" max="16384" step="1" inputmode="numeric">`, {short: true})]},
      // Signing with the space's keys, which the session never receives
      // (aerie sign), a new key or an app mapped to one (a
      // new sideload key is an app's identity for good), the tag and the
      // forge's release (aerie version release), each asking by default
      // and waiting for the space's owner; and who may move the version,
      // version.py's policy, the same setting the Artifacts tab's version row
      // writes (an owner who set every dial here to auto still found the
      // version locked, report #48), in its own words, since a policy
      // says how far, not whether to ask.
      {head: "Shipping", attrs: "data-rncode", fields: [
        rnGate("rnGateSign", "Sign a build", "signing an APK or bundle with this space's keys, from a session"),
        rnGate("rnGateKeys", "Manage signing keys", "making a signing key or mapping an app to one, from a session"),
        rnGate("rnGateRelease", "Tag and publish a release", "tagging this commit and publishing the release, from a session"),
        rnGate("rnGateVersion", "Move the version", "moving the space's version, from a session")]},
      // aerie report sends AerieOS's own problems to its maintainers rather
      // than this space's tracker: off for the space that is AerieOS.
      {head: "AerieOS itself", fields: [
        rnGate("rnGateReport", "Report AerieOS bugs", "reporting problems with AerieOS itself, from a session")]},
      {head: "While a test runs", attrs: "data-rncode", fields: [
        formField("rnTestChange", "A change asked for", `<select id="rnTestChange">
          <option value="wait">waits: the ask in hand is finished and tested first</option>
          <option value="restart">interrupts any test run for the new ask</option></select>`, {wide: true})]},
      // The coding agents beside Claude its sessions may run, each
      // installed and signed in on a node, ticked here to be offered; what
      // each part is for said where it is ("confused
      // what any of this is for"); how many sessions of one agent each person
      // may run here at once, each its own tree and branch; and how
      // each is guarded, reference rather than a setting, folded. The space's
      // own, lent dead to a repository's view (RN_SPACE_PARTS).
      {head: "Coding agents", says: "One left unticked does not start here. One always stays on.", attrs: `id="rnAgentsField"`, fields: [
        `<div class="fcell fwide"><div class="lbox" id="rnAgents" role="group" aria-label="the coding agents that may start here"></div></div>`,
        formField("rnAgentDefault", "Start opens", `<select id="rnAgentDefault"></select>`, {hint: "the agent the space's Start agent button opens"}),
        formField("rnAgentSlots", "Sessions of one agent, each person", `<select id="rnAgentSlots">${optionList([1, 2, 3, 4, 5, 6, 7, 8, 9].map(n => [String(n), String(n)]), "3")}</select>`,
          {hint: "how many a person may run here at once, each in a worktree of its own"}),
        `<div class="fcell fwide"><details class="guards chev" data-sect="rn:guards"><summary>How each agent is guarded</summary><div class="hint" id="rnAgentGuards"></div></details></div>`]}]})}`,
    // Yours, not the space's, and last so that is legible from the shape of
    // the dialog: nothing here reaches anybody else's sessions or commits.
    // Kept per uid in claude-prefs.json, applied as launch flags by bb-tty
    // and as git's environment for the author. A code-less door has no
    // commit identity (data-rncode).
    yours: formBox({state: RN_STATE, fields: [
      `<div class="fcell fwide"><div class="hint">Yours alone; the other sections are the space's, for everybody on it.</div></div>`,
      formField("rnReply", "Replies", `<select id="rnReply" aria-label="how wordy an agent's replies to you are here">
        <option value="">the agent's default</option><option value="minimal">minimal: the answer and what is left</option></select>`),
      formField("rnAsks", "Questions", `<select id="rnAsks" aria-label="how often a coding agent asks you questions here">
        <option value="more">more: checked with you before a judgment call</option><option value="">the agent's default</option>
        <option value="fewer">fewer: routine calls made, not asked</option><option value="rarely">rarely: only when going on would be unsafe or useless</option></select>`),
      `<div class="fcell fwide"><div class="hint" id="rnPrefHint"></div></div>`,
      formField("rnGitName", "Commit name", `<input id="rnGitName" type="text" autocomplete="off" spellcheck="false" maxlength="120" aria-label="name your commits here carry">`, {attrs: "data-rncode"}),
      formField("rnGitEmail", "Commit email", `<input id="rnGitEmail" type="text" autocomplete="off" spellcheck="false" maxlength="120" aria-label="email your commits here carry">`, {attrs: "data-rncode"}),
      `<div class="fcell fwide" data-rncode><div class="hint" id="rnGitHint"></div></div>`]}),
    // What this repository pushes with and where its remote is; the chain on
    // its card opens this section. Unlink is at the foot's left, apart from
    // Save: the remote and its stored token go, the commits stay.
    repo: formBox({state: RN_STATE, foot: [`<button type="button" id="rnUnlink" class="danger lead" hidden>Unlink</button>`], fields: [
      // What its remote is, and Link to a git host where it has none.
      `<div class="fcell fwide" id="rnRepoSum" hidden><div class="setrow ctlrow"><span class="hint grow" id="rnRepoSay"></span>
        <button type="button" id="rnRepoGo"></button></div>
        <div class="hint" id="rnRepoJob" hidden></div></div>`,
      // A remote it can only read, and the way out of that: Allow pushes,
      // with a token the person keeps, one typed, or a deploy key, each tried
      // against the repository before anything is recorded.
      `<div class="fcell fwide" id="rnGitNone" hidden><div class="hint"></div>
        <div id="rnAllowPicks" class="keptrows" role="radiogroup" aria-label="what it pushes with" hidden></div></div>`,
      formField("rnAllowToken", "Access token", `<input id="rnAllowToken" type="password" autocomplete="off" spellcheck="false" placeholder="ghp_… or github_pat_…">
        <a class="link whichperms" href="/#/help/git-hosts" target="_blank" rel="noopener">Which permissions?</a>`,
        {help: "one that can push to this repository; kept in your own key store, as a token given at a clone is", wide: true, hidden: true, attrs: `id="rnAllowTokenField"`}),
      formField("rnAllowKey", "Deploy key", `<select id="rnAllowKey"></select>`,
        {help: "one of the agent's keys; its public half has to be among the repository's deploy keys, with write access", wide: true, hidden: true, attrs: `id="rnAllowKeyField"`}),
      `<div class="fcell fwide" id="rnAllow" hidden><div class="logdays setrow ctlrow"><span class="hint grow" id="rnAllowSay"></span>
        <button type="button" id="rnAllowGo">Allow pushes</button></div></div>`,
      // A stored token is not shown and not typed over: Clear is the way in,
      // staged like the rest. What to give it for is the git hosts page, in a
      // tab of its own; the person's own key store's entries for this
      // host are under it.
      formField("rnToken", "Your access token", `<input id="rnToken" type="password" autocomplete="off" spellcheck="false" placeholder="ghp_… or github_pat_…">
        <a class="link whichperms" href="/#/help/git-hosts" target="_blank" rel="noopener">Which permissions?</a>
        <button type="button" id="rnTokenClear" class="link" hidden></button>
        <div class="hint" id="rnTokenHint"></div><div id="rnStore" hidden></div>`,
        {help: "yours alone: your pushes and pulls here use it; leave it empty to keep the one you gave", wide: true, hidden: true, attrs: `id="rnTokenField"`}),
      // Its own deploy key, made or pasted here: acts
      // at the press, the private half to the root-only helper and never shown
      // again, the public half shown to add on the host.
      formField("rnKeyPaste", "Deploy key", `<div id="rnKeyPub" tabindex="0" aria-label="the deploy key's public half" hidden></div><textarea id="rnKeyPaste" rows="4" autocomplete="off" spellcheck="false" data-bwignore hidden placeholder="-----BEGIN OPENSSH PRIVATE KEY-----"></textarea>
        <div class="logdays setrow ctlrow"><span class="hint grow" id="rnKeyHint"></span>
          <button type="button" id="rnKeyMake">Make a key</button>
          <button type="button" id="rnKeyPasteBtn">Paste a key</button>
          <button type="button" id="rnKeyCopy" hidden>Copy public key</button>
          <button type="button" id="rnKeyForget" class="danger" hidden>Forget</button></div>
        <div class="hint" id="rnKeyOut" hidden></div>`,
        {help: "made or pasted here, kept where sessions can push with it and never read it", wide: true, hidden: true, attrs: `id="rnKeyField"`}),
      // Which of the two credentials git reaches for, where it holds both:
      // switching removes neither, so it is a switch and not a migration.
      `<div class="fcell fwide" id="rnAuthField" hidden><label class="lbl" id="rnAuthLabel">Authentication</label>
        <div class="pseg" role="group" aria-labelledby="rnAuthLabel">
          <button id="rnAuthNone" type="button">Off</button>
          <button id="rnAuthKey" type="button">Deploy key</button>
          <button id="rnAuthToken" type="button">Each person's token</button></div>
        <div class="hint" id="rnAuthHint"></div></div>`,
      // Test: whether it can read and push, what it is
      // missing said under the button; a token typed and not saved is tested.
      `<div class="fcell fwide" id="rnTestField" hidden><div class="logdays setrow ctlrow"><span class="hint grow" id="rnTestHint">Test tries a read and a dry-run push with this, which sends nothing.</span>
        <button type="button" id="rnTest">Test</button></div><div class="hint" id="rnTestOut" hidden></div></div>`,
      // The same repository at a new address, an owner renamed on the host
      // (projects.set_address).
      formField("rnAddr", "Repository address", `<input id="rnAddr" type="text" autocomplete="off" spellcheck="false" inputmode="url">
        <div class="hint" id="rnAddrHint">Change it after renaming your account or organization on the host. Saving checks it is this repository: another one is refused.</div>`,
        {help: "the same repository's new address after its owner was renamed on the host; its token, key and push rights move with it", wide: true, hidden: true, attrs: `id="rnAddrField"`})]}),
    // Where everything the space does on a node goes: one node by decision
    // (docs/nodes.md §13), the rest of the set and the hosting-only nodes in
    // one list (rnFillNodesMore), and the card. Its first group is the space's
    // own, lent dead to a repository's view (RN_SPACE_PARTS); the second is
    // the repository's: its hosting nodes narrowed, where its tests
    // run in its dev instance and its test node.
    runs: formBox({state: RN_STATE, attrs: `id="rnNodeField" hidden`, groups: [
      {attrs: `id="rnNodeSpace"`, fields: [
        formField("rnNode", "Node", `<select id="rnNode"></select><div class="hint" id="rnNodeHint">Builds, tests, CI, containers and the emulator run here.</div>`,
          {help: "where this space's work runs: builds, tests, CI, the emulator"}),
        `<div class="fcell fwide" hidden><label class="lbl" id="rnNodesLabel" hidden>Also works on</label>
          <div class="rnmorebox" id="rnNodesMore" role="group" aria-labelledby="rnNodesLabel" hidden></div>
          <div class="hint" id="rnNodesMoreHint" hidden>A session can start on any of these and its containers live on any of them; one marked Hosting only takes containers alone, built on the space's node and sent there.</div></div>`,
        formField("rnGpu", "The node's GPU", `<select id="rnGpu" aria-label="whether this space's sessions, builds and tests may compute on its node's NVIDIA card">
          <option value="on">may be computed on, where the node has one and allows it</option>
          <option value="off">is not for this space: it runs as if the machine had none</option></select>`, {wide: true})]},
      {fields: [
        `<div class="fcell fwide" id="rnHostsOwn" hidden><label class="lbl" id="rnHostsOwnLabel">Its containers may go to</label>
          <div class="lbox" id="rnHostsOwnBox" role="group" aria-labelledby="rnHostsOwnLabel"></div>
          <div class="hint">The space's hosting nodes: untick one to keep this repository's containers off it.</div></div>`,
        formField("rnDevTest", "Tests run", `<select id="rnDevTest">
          <option value="node">on the node, never in its dev instance</option>
          <option value="up">in its dev instance when it is up, else on the node</option>
          <option value="only">only in its dev instance, never on the node</option></select>`,
          {help: "inside the dev instance only when its image carries the tests", hidden: true, attrs: `id="rnTestWhere"`}),
        formField("rnTestNode", "Test node", `<select id="rnTestNode"><option value="">the session's own node</option></select>`,
          {help: "where aerie tests run, aerie dashboard test and the gate run the suites: this session's own node unless one of the space's is picked here; the tree goes there as a job's snapshot and the lines stream back; it needs the playwright toolchain",
           attrs: `id="rnTestNodeF"`})]}]}),
    // What aerie build and aerie test run and what a build leaves, each with
    // its own label; where its tests run (one choice) and where a
    // Gradle build writes; and how long what a session leaves is kept,
    // three counts across (captures, snapshots, dev builds).
    build: formBox({state: RN_STATE, groups: [
      {fields: [
        formField("rnBuildCmd", "Build command", `<input id="rnBuildCmd" autocomplete="off" spellcheck="false" placeholder="e.g. ./gradlew assembleDebug">`,
          {help: "what aerie build runs, from the tree's root on the node", wide: true}),
        formField("rnTestCmd", "Test command", `<input id="rnTestCmd" autocomplete="off" spellcheck="false" placeholder="e.g. ./gradlew test">`,
          {help: "what aerie test runs, from the tree's root on the node; a test run finds AERIE_TEST_WORKERS in its environment: how many workers this node lets it use", wide: true}),
        formField("rnOutputs", "Outputs", `<input id="rnOutputs" autocomplete="off" spellcheck="false" placeholder="app/build/outputs/apk/**/*.apk">`,
          {help: "globs from the tree's root: the files a build leaves that match them land in dist/", wide: true}),
        formField("rnTests", "Tests run", `<select id="rnTests"></select>`,
          {help: "where aerie tests run, aerie dashboard test and the gate run its suites: a node of the space's, or its dev instance where its image carries the tests", attrs: `id="rnTestsF"`}),
        formField("rnBuildLocal", "Gradle builds into", `<select id="rnBuildLocal"><option value="on">The node's own disk</option><option value="off">The repository's tree</option></select>`,
          {help: "a Gradle build in a session puts each module's build folder on the node's own disk, linked from its usual place, so build output is not carried in the synced copy or the snapshots; The repository's tree leaves it where Gradle puts it, beside the code"})]},
      {grid: "three", fields: [
        formField("rnCaptureDays", "Days a capture is kept", `<input id="rnCaptureDays" type="number" min="0" max="365" step="1" inputmode="numeric">`,
          {help: "a session's reels and emulator shots are removed from dist/ this many days after they were taken; 0 keeps them until somebody removes them"}),
        formField("rnSnapDays", "Days a snapshot is kept", `<input id="rnSnapDays" type="number" min="0" max="3650" step="1" inputmode="numeric">`,
          {help: "the space's tree is snapshotted once a day on the controller, where no node reaches, and each day is kept this long; 0 takes none, and the ones already kept stay. Restored from Snapshots below"}),
        formField("rnDevKeep", "Dev builds kept", `<input id="rnDevKeep" type="number" min="0" max="99" step="1" inputmode="numeric">`,
          {help: "of each product in dist/, every file of its newest this many builds stays and older builds are removed, a signed build keeping its signed copy alone; a release and anything pinned always stay; 0 keeps everything"})]}]}),
    // How a release is checked and what its notes open with; the files'
    // descriptions are records under the form, each saved on its own press.
    releases: formBox({state: RN_STATE, fields: [
      formField("rnRelGate", "A fixed bug with no changelog line", `<select id="rnRelGate"><option value="refuse">Holds the release</option><option value="warn">Is said; the release goes ahead</option></select>`,
        {help: "a bug fixed since the last release that it had, with no line tied to it and no reason it needs none: the release check lists them on the changelog editor and on each bug's row, and the release waits until each has a line or a reason, or goes ahead saying which it lacked",
         attrs: `id="rnRelGateF"`}),
      formField("rnRelTable", "The notes start with what each file is for", `<select id="rnRelTable"><option value="on">Yes</option><option value="off">No</option></select>`,
        {help: "a table over a release's notes: each file the release holds, with what it is for from the list below; checksums and attestations fold into one row, and a file nobody described is listed by its name",
         attrs: `id="rnRelTableF"`})]})
      + `<div class="field" id="rnRelFilesF"><label>What each file is for</label><div id="rnRelFiles"></div>
        <div class="hint">A name may hold @VER@ for the version and * for anything. A repository holding docs/release-notes/downloads.md uses that file in place of this list.</div></div>`,
    // Who the space belongs to and who joins it (membership.py): its owner
    // and Invite only are the form, staged until Save; who is on it, the
    // invitations and Invite act on the press, so they sit under its foot.
    // Filled by rnDrawPeople.
    people: formBox({state: RN_STATE, attrs: `id="rnPeopleField" hidden`, fields: [
      formField("rnOwner", "Space owner", `<select id="rnOwner"></select><div class="hint" id="rnOwnerSays" hidden></div>
        <label class="ndcap"><input type="checkbox" id="rnInviteOnly"> Invite only</label>`,
        {help: "who the space belongs to; offering it to somebody else makes them its owner once they accept from their bell. Invite only means people join by accepting an invitation, and its owner decides that"})]})
      + `<div class="field" id="rnPeopleWho" hidden>
        <label id="rnPeopleLabel">People<span class="help" data-help="who is on it and who is invited. Any administrator can add people, themselves included; a role on this space puts somebody on it, and the Roles page sets who holds which" tabindex="0">?</span></label>
        <div id="rnPeople" role="group" aria-labelledby="rnPeopleLabel"></div></div>`,
    // What sessions reach: the spaces a session here may read (prefs.reads:
    // their trees bound read-only into its view on a node, their notebooks
    // answering aerie from inside them, every write refused; the operator's
    // to name, never a session's) and the places on its node it is shown
    // (prefs.sees: a share mounted on the node is out of a session's view
    // unless it is named here) are the form. Under its foot, the addresses
    // a session may still reach outside its space's network (prefs.reaches,
    // as records, each saved on its own press, applied
    // without a restart), and the model router it may use
    // (granted where the router lives, said here).
    sees: formBox({state: RN_STATE, fields: [
      `<div class="fcell fwide" id="rnReadsField" hidden>
        <label id="rnReadsLabel">Reads<span class="help" data-help="other spaces a session here may read, code and notebook alike, and never change" tabindex="0">?</span></label>
        <div class="lbox" id="rnReads" role="group" aria-labelledby="rnReadsLabel"></div>
        <div class="hint">A session here reads these spaces, code and notebook, read-only; only a session on that space changes them.</div>
        <div class="hint" id="rnReadsWhy" hidden>Only AerieOS's owner chooses which other spaces a space's sessions may read.</div></div>`,
      formField("rnSees", "Also sees", `<input id="rnSees" autocomplete="off" spellcheck="false" placeholder="/mnt/media, /mnt/samples" data-ph-short="folders">`,
        {help: "a share or a disk mounted on the node that a session here works with, by its path there. A session sees no other; one started after the save sees these",
         wide: true, hidden: true, attrs: `id="rnSeesField"`})]})
      + `<div class="field" id="rnReachField" hidden>
        <label id="rnReachLabel">Also reaches<span class="help" data-help="other machines a session here may still reach outside its space's network: an address for the whole machine, or address:port for one service, on the nodes you tick. Running sessions get it at once" tabindex="0">?</span></label>
        <div id="rnReachRows" role="group" aria-labelledby="rnReachLabel"></div>
        <div class="addbar ctlrow rnreachadd"><button type="button" id="rnReachAdd">Add an address</button></div>
        <div class="hint" id="rnReachHint"></div></div>
      <div class="field" id="rnRouterField">
        <label id="rnRouterLabel">Model router<span class="help" data-help="the router its Any model sessions call providers through, and the models it offers them; granted where the router lives, on its node's page, never here" tabindex="0">?</span></label>
        <div id="rnRouterSaid" class="sub"></div></div>`,
    // Which toolchains a session here may use: every one installed on
    // the space's node (a new node has none until the Library installs
    // one), AerieOS's own on and tool packs off until ticked. One
    // left off is not on a session's PATH or in its view of the store, and
    // aerie refuses it by this setting's name. Filled by rnFillTools.
    tools: formBox({state: RN_STATE, fields: [
      `<div class="fcell fwide" id="rnToolsField">
        <label id="rnToolsLabel">Its sessions use<span class="help" data-help="what a session here has on its PATH and in its view of the toolchain store; one left off is not there for it, and aerie says this setting is why. A session started after the save takes it" tabindex="0">?</span></label>
        <div class="lbox" id="rnTools" role="group" aria-labelledby="rnToolsLabel"></div>
        <div class="hint" id="rnToolsHint">What is installed on its node. A toolchain AerieOS packages starts on; a tool pack an administrator added starts off, until it is ticked here.</div></div>`,
      // The agent skills its sessions are given: AerieOS's own, on unless
      // left unticked, and each pack that is its skills alone, off until
      // ticked. A tool pack that also carries skills is a row above, and
      // its one tick gives both. Filled by rnFillTools.
      `<div class="fcell fwide" id="rnSkillsField">
        <label id="rnSkillsLabel">Agent skills they are given<span class="help" data-help="a skill is a written procedure a coding agent loads when a task calls for it. Each is placed among the agent's own skills for this space's sessions alone, never in the space's files; where one disagrees with a house rule, the rule holds. A session started after the save takes it" tabindex="0">?</span></label>
        <div class="lbox lnames" id="rnSkills" role="group" aria-labelledby="rnSkillsLabel"></div>
        <div class="hint" id="rnSkillsHint">AerieOS's own start on, and a skills pack from the Library off until it is ticked here. Under each, a skill left unticked is not given; a session finds the change when it next starts.</div></div>`]}),
    // The space's tree over FTPS from outside AerieOS (ftp.py), and
    // in an editor through this controller: on, how long, the port,
    // and each account's access, staged until Save. Set by an account with
    // the ftp grant (the owner, until a role names it); anybody else sees
    // whether it is on and where. Filled by rnDrawFtp.
    files: formBox({state: RN_STATE, attrs: `id="rnFtpField" hidden`, fields: [
      `<div class="fcell fwide" id="rnFtpTop">
        <label id="rnFtpLabel">Over FTP<span class="help" data-help="its tree over FTPS from the space's node, and from people's own machines through this controller; each account signs in with its own AerieOS name and password and gets the access picked below" tabindex="0">?</span></label>
        <div id="rnFtp" role="group" aria-labelledby="rnFtpLabel"></div></div>`,
      formField("rnFtpFor", "Keep it on", `<select id="rnFtpFor"></select>`, {hidden: true, attrs: `id="rnFtpForF"`}),
      formField("rnFtpPort", "Port", `<input id="rnFtpPort" type="number" min="1024" max="65526" step="1" inputmode="numeric">`,
        {help: "the port and the ports after it, which carry the data", hint: `<span id="rnFtpSpan"></span>`, short: true, hidden: true, attrs: `id="rnFtpPortF"`}),
      `<div class="fcell fwide" id="rnFtpSaid" hidden></div>`,
      `<div class="fcell fwide rnftppeople" id="rnFtpPeople" role="group" aria-label="each account's file access" hidden></div>`]}),
  };
  for (const [k, html] of Object.entries(forms)){
    const body = document.querySelector(`details[data-sect="rn:${k}"] > .body[data-rnform]`);
    if (body) body.innerHTML = html;
  }
}

// ---- a project's settings dialog, wired ---------------------------------

// Unlinking asks, and the question lists what goes rather than asking twice:
// a stored token is not recoverable and a push grant frees the repository for
// another project. Nothing in the tree is touched, which is the half worth
// saying out loud; somebody pressing this is worried about their commits.
async function unlinkProject(name){
  const p = (state?.projects || []).find(x => x.name === name);
  const where = p?.forge_host || p?.forge_name || "its remote";
  if (!await askYes(`Unlink ${projLabel(name)} from ${where}?\n\n`
      + `The remote and its stored token go; every commit and branch stays. `
      + `You can link it elsewhere afterwards.`)) return;
  const stop = m => { $("rnErr").textContent = m; $("rnErrWrap").hidden = false;
                      unbusy($("rnUnlink"), `Unlink from ${p?.forge_name || "its remote"}`); };
  busy($("rnUnlink"), "Unlinking");
  try{
    const j = await postJSON("/api/unlink", {name});
    if (j.error) return stop(j.error);
    closeRename();
    notify(`${projLabel(name)} is unlinked: ${(j.removed || []).join(", ")}`
           + (j.others?.length ? `. Its other remotes are untouched: ${j.others.join(", ")}` : ""));
  }catch(e){ return stop("unlink failed: " + e); }
  refresh();
}

// ---- a project's settings dialog: open, drawn and sent ------------------

// Renaming asks, because it moves a directory and a dozen keyed stores with
// it, and because the answer it gives back is worth reading: what moved, and
// anything that did not. A rename that half-worked is the case this reports
// rather than hides: the alternative is a project whose roadmap silently
// stayed behind under a name nothing points at any more.
let rnFor = null;                        // the project the dialog is open on
let rnMode = "all";                      // "all" in a notebook's Settings view, "project" from a card
let rnOpens = 0;                         // which opening of the dialog this is

// The form shown in a notebook's Settings view instead of the dialog:
// one form, moved to where it is wanted. `rnHost` is the view's
// .modal.inline while the form is there, else null and the form is the
// dialog's.
let rnHost = null;
function settingsOut(){
  if (!rnHost) return;
  const box = rnHost.querySelector(":scope > .box");
  splitOff(box);
  if (box) $("rnmodal").appendChild(box);
  rnHost = null;
  $("rnCancel").hidden = false;
}
function settingsInto(name, host, mode = "all"){
  if (!host) return;
  // Already here for this project: nothing to move, and redoing it would
  // put every field back and hide People until its read lands again
  // (People there one time and not the next).
  if (rnHost === host && rnFor === name && rnMode === mode && host.querySelector(":scope > .box")){
    // ...but what others may have changed is read again, in place: the
    // days kept, who is on it, the sessions running.
    rnLoadSnapshots(name, true);
    rnLoadPeople(name, true);
    rnSessionsLoad(name);
    // ...and a section asked for (the chain, on this view already) shown.
    const here = host.querySelector(":scope > .box");
    if (rnOpenAsked === name && here) rnSplit(here, name);
    rnOpenAsked = "";
    return;
  }
  // Lent to another view still: taken back first, so the form is the
  // dialog's again before it moves here.
  if (rnHost && rnHost !== host) settingsOut();
  renameProject(name, mode);
  $("rnmodal").hidden = true;
  const box = $("rnmodal").querySelector(":scope > .box");
  // The scroll hints mark a dialog's box that can scroll, and the class
  // came along with the box into the view, where nothing scrolls and the
  // hint's rule re-drew the dialog's drop shadow around the form.
  if (box) box.classList.remove("scrollup", "scrolldown");
  if (box) host.appendChild(box);
  // A view, never a dialog to shut: whatever hid it is undone here.
  host.removeAttribute("hidden");
  rnHost = host;
  // In place there is nothing to close: each section's Revert puts its
  // fields back.
  $("rnCancel").hidden = true;
  // On a phone it opens on the list, or on the section asked for.
  if (box){
    const k = rnSplitKey(name), s = SPLIT[k] || (SPLIT[k] = {pick: "", open: false});
    if (rnOpenAsked !== name) s.open = false;
    rnSplit(box, name);
  }
  rnOpenAsked = "";
}

// ---- the Settings view: the sections as a list beside the one picked ----
// Twelve sections open one under another were hard to
// find a setting in. In the notebook they are a page of settings
// (page-docs.js splitSects): a list of them, each with what is in it,
// beside the one picked; on a phone the list, then the section with Back.
// The dialog (the Git view's remote door) keeps them open under a jump bar.
const RN_LIST = {
  project: "the name it is shown under", people: "owner, who is on it, invitations",
  deploy: "the Kubernetes environments its software goes to",
  agents: "what its sessions do on their own, ask about, or may not",
  yours: "your replies, questions and commit name here",
  repo: "how it pushes and pulls", runs: "the space's nodes, and where its containers go",
  build: "commands, outputs, and what is kept", releases: "what a release waits for, and its files described",
  sees: "other spaces, shares, addresses",
  tools: "the toolchains, tool packs and agent skills its sessions use",
  files: "its files over FTP and in an editor", snapshots: "the days kept, and putting one back",
  sessions: "every account's sessions here, to end",
};

// A repository's sections are kept apart from its space's (the same name
// names both when the space is one repository).
const rnSplitKey = name => (rnMode === "project" ? "sp:" : "rn:") + name;
// What the space's page lists: its own sections, never a repository's
// (General, Repository, Build and test, Releases, File access, Snapshots),
// and on a space with no repository neither Deploy.
const RN_SPACE_LEAVES = ["project", "repo", "build", "releases", "files", "snapshots"];
function rnSplit(box, name){
  const space = rnMode === "project";
  // Agents may is the Permissions view's on a repository, and not
  // listed there; the space's page lists it, the space's dials being its own.
  const leave = space ? [...RN_SPACE_LEAVES, ...(box.classList.contains("rnwork") ? ["deploy"] : [])] : ["agents"];
  splitSects(box, rnSplitKey(name), {says: RN_LIST, back: "Settings",
    sel: `:scope > details.rngroup${leave.map(k => `:not([data-sect="rn:${k}"])`).join("")}`,
    marks: k => RN_SECTS.includes(k) && rnSectChanges(k).said.length > 0});
}
// A project's settings: its notebook's Settings view, at one of its sections
// when `sect` names it (a node's Projects section opens Where it runs).
// On a phone too: the view opens on the list unless a section was asked for.
let rnOpenAsked = "";
function openProjectSettings(name, sect = ""){
  if (sect){ SPLIT["rn:" + name] = {pick: sect, open: true}; rnOpenAsked = name; }
  openNotebook(name, "settings");
}
// ...and the space's own settings, its page's Settings (tab-space.js) its
// card's Settings opens, at one of its sections (a node's Spaces opens
// Nodes). `name` is any repository of the space, or the space's own key.
function openSpaceSettings(name, sect = ""){
  openSpacePage(name, sect);
}

// The Agents may section, lent to a notebook's Permissions view
// (nb-permissions.js), goes back to its place in the form, marked by this
// comment, before the form is used anywhere else.
const RN_DIALS_MARK = "rn:agents lent to Permissions";
function rnDialsHome(){
  const box = $("rnmodal").querySelector(":scope > .box") || rnHost?.querySelector(":scope > .box");
  const at = box && [...box.childNodes].find(n => n.nodeType === Node.COMMENT_NODE && n.data === RN_DIALS_MARK);
  if (!at) return;
  const sect = [...document.querySelectorAll('details[data-sect="rn:agents"]')].find(d => !d.closest(".fghost"));
  if (sect) at.parentNode.insertBefore(sect, at);
  at.remove();
}

function renameProject(name, mode = "all"){
  rnDialsHome();
  settingsOut();
  rnFor = name;
  rnMode = mode;
  rnOpens++;
  const p = (state?.projects || []).find(x => x.name === name);
  // A card's door: what is the project's as a whole, in a dialog.
  // The repository's own sections (Repository, Build and test, File access,
  // Snapshots) are each notebook's Settings view's and are not drawn; on a
  // project with no repository the dials that need code are not either.
  const proj = mode === "project";
  const box = $("rnmodal").querySelector(":scope > .box");
  box.classList.toggle("rnproject", proj);
  box.classList.toggle("rnwork", proj && !!p?.work);
  $("rnTitle").textContent = proj ? `${projectName(name)} settings` : projLabel(name);
  // The project's name is renamed on its card's back; the field here
  // renames a repository, which the project's door is not about.
  $("rnNameField").hidden = proj;
  // The space's own id: one of several repositories has an id of its own as
  // a folder, and that was said as the space's (aerieos read P18, its first
  // repository's, for P39).
  // A space's id comes as "P8", a folder's as 8.
  const ph = $("rnProjectHead"), spid = String(state?.repos?.[reposOf(name)]?.pid || p?.pid || "").replace(/^P?/, "");
  ph.hidden = !proj || !spid;
  ph.firstElementChild.textContent = `Space P${spid}${p?.work ? `; its folder is /workspace/${name}` : ""}.`;
  const pn = $("rnProjectNote");
  pn.hidden = !proj;
  pn.firstElementChild.textContent = p?.work
    ? "A space with no repository: its sessions build containers and VMs in its own folder, and have no git and no notebook. Add repository on its card makes it a coding space."
    : `Git, build and test, file access and snapshots are each repository's: open its notebook's Settings. ${
        (state?.repos?.[reposOf(name)]?.members || []).length > 1 ? "These settings are the space's as a whole." : ""}`.trim();
  $("rnName").value = projLabel(name);
  $("rnToken").value = "";
  $("rnErrWrap").hidden = true;
  $("rnPreview").hidden = true;
  $("rnName").classList.remove("bad");
  // Where the project is on disk and its id, said from the start.
  $("rnHint").textContent = rnFolderLine(name);
  // Offered where a token would mean something: a project that already has
  // one, and a project that may push but pushes with a deploy key; that
  // second case is the way off deploy keys, and without it there was no way
  // to give such a project a token at all.
  //
  // Still hidden for a read-only clone and for a local repo: a credential
  // there has nothing to authenticate against, and offering one would imply
  // it grants something. Push rights are granted once, at clone. Drawn in
  // the Repository section itself (it was one line and
  // a button to a dialog, over an empty page).
  const how = p?.push_how || "";
  const linked = !proj && !!p?.linked;
  // Whether this space's git host access is this account's at all, by its
  // grants on this space; where not, none of it is drawn (a reader).
  const gitMay = (p?.may_gitauth ?? state?.can?.["git-auth"]) !== false;
  $("rnTokenField").hidden = !linked || !(p?.has_token || p?.push) || !gitMay;
  // The deploy-key case is tested FIRST and stays true after a token is set:
  // storing one does not change what git uses (git never asks a credential
  // helper about an ssh remote), and a hint that stopped saying so the moment
  // a token existed would be wrong exactly when it mattered. One line each,
  // per the site-text rule: the reasoning lives here and in the README.
  // The field is the asker's own.
  $("rnTokenHint").textContent = how === "key"
    ? "This space pushes with a deploy key, so a token here does nothing "
      + "until the switch below says to use each person's."
    : "Kept in your own key store and used for your own pushes and pulls here, "
      + "while you are signed in; nobody else's work uses it. A shell here can read it.";
  // Nothing to set is an answer, not an empty box: a linked project with no
  // token and no push rights has a remote it can only read.
  $("rnGitNone").hidden = !(linked && gitMay && $("rnTokenField").hidden);
  if (!$("rnGitNone").hidden)
    $("rnGitNone").firstElementChild.textContent =
      `${projLabel(name)} was set up without push rights: it reads its remote and cannot push to it.`;
  rnAllowShow(false);
  // What the remote is heads the section, and one not linked yet has Link
  // to a git host there, the section's one thing to do.
  const sum = $("rnRepoSum");
  sum.hidden = proj || !p?.git_ok;
  if (!sum.hidden){
    $("rnRepoSay").textContent = !p.linked ? `${projLabel(name)} is linked to no git host yet.`
      : `Linked to ${p.forge_name || "its host"}${p.forge_host ? ` (${p.forge_host})` : ""}.`;
    const go = $("rnRepoGo");
    go.hidden = !!p.linked;
    go.textContent = "Link to a git host";
    go.disabled = !gitMay;
    go.onclick = () => openLinkProject(name);
    rnRepoJob();
  }
  // Unlink is at the Repository section's foot, apart from its Save: it is
  // about the remote, and it is the way a project moves from one host to
  // another, since linking refuses a repo that already has one.
  $("rnUnlink").hidden = !linked || !gitMay;
  unbusy($("rnUnlink"), `Unlink from ${p?.forge_name || "its remote"}`);
  // The bin, on the repository's settings and not the space's door.
  // Not drawn for a role that does not give it.
  $("rnDelete").hidden = proj || !p || !!p?.trash_why;
  $("rnKeyOut").hidden = true; $("rnKeyPaste").hidden = true; $("rnKeyPaste").value = "";
  rnLoadAuth(name);
  // A project with no repository has no snapshots and no files over
  // FTP: the server refuses both, so neither is asked for.
  if (!p?.work) rnLoadSnapshots(name);
  rnLoadPeople(name);
  if (!p?.work) rnLoadFtp(name);
  if (!p?.work) rnLoadDeploy(name);
  rnFillPrefs(p);
  rnSpaceMarks(name, proj);
  rnFillHostsOwn(p);
  // The sessions at the foot, an administrator's.
  $("rnSessField").hidden = true;
  // Asked of the server, which answers by the account's areas on this
  // project, and its refusal said under the section.
  rnSessionsLoad(name);
  $("rnmodal").hidden = false;
  rnFolds();
  // Each section's Save and Revert, drawn dead until something changes.
  document.querySelectorAll(".rnbar .state.bad").forEach(x => { x.classList.remove("bad"); x.textContent = ""; });
  rnBars();
}

// What every repository of a space shares, on one repository's view:
// one value, the space's (prefs.GROUP_FIELDS), which
// the repository's view used to edit as its own. Drawn as the space's, its
// controls dead, with one press to the space's own dialog; the repository's
// own settings beside them stay live. A section wholly the space's, and the
// parts of a section that are.
const RN_SPACE_SECTS = ["rn:people", "rn:deploy", "rn:sees", "rn:tools"];
// (rnVmCapsRow: what the space's VMs may hold is the space's, and a
// repository's view never sends it, so numbers typed there were saved
// nowhere and the page said nothing.)
const RN_SPACE_PARTS = ["rnNodeSpace", "rnAgentsField", "rnVmCapsRow"];
let rnSpaceOn = false;
let rnVmCapsShown = () => {};
// The space's fields (prefs.GROUP_FIELDS less the overridable dials), which a
// repository's view never sends.
const RN_GROUP = new Set(["node", "nodes", "hosts", "reads", "sees", "reaches", "tc_off", "packs_on", "agents_off", "agent_default",
                          "agent_slots", "gpu", "vm_caps"]);
// The space's hosting nodes, each a tick: unticked keeps this repository's
// containers off it. Drawn on a repository's view alone.
function rnFillHostsOwn(p){
  const f = $("rnHostsOwn"), box = $("rnHostsOwnBox");
  if (!f || !box) return;
  const all = p?.prefs?.space_hosts || [];
  f.hidden = !rnSpaceOn || !all.length;
  if (f.hidden) return;
  const off = new Set(String(rnPrefWas.hosts_off || "").split(",").filter(Boolean));
  const named = id => (nodesList || []).find(n => n.id === id)?.name || id;
  drawHTML(box, all.map(id => lrow(id, named(id), "hosting only", !off.has(id))).join(""));
}
// The space's parts locked again: People and Toolchains draw themselves once
// their lists arrive, after the dialog has opened.
function rnSpaceRelock(){
  if (!rnSpaceOn) return;
  const els = [...RN_SPACE_SECTS.flatMap(sect => [...document.querySelectorAll(`details[data-sect="${sect}"] > .body`)]),
               ...RN_SPACE_PARTS.map(id => $(id)).filter(Boolean)];
  for (const el of els) el.querySelectorAll("input, select, textarea, button").forEach(x => {
    if (x.disabled || x.closest(".rnspaceband, .rnbar")) return;
    x.disabled = true; x.dataset.spacelock = "1";
  });
}
function rnSpaceMarks(name, door){
  const key = reposOf(name);
  const on = !door && !!key && key !== name;
  rnSpaceOn = on;
  document.querySelectorAll("[data-spacelock]").forEach(x => { x.disabled = false; delete x.dataset.spacelock; });
  document.querySelectorAll(".rnspaceband").forEach(x => x.remove());
  if (!on) return;
  const band = () => {
    const d = document.createElement("div");
    d.className = "field rnspaceband";
    drawHTML(d, `<div class="actbar"><span class="state">The space's, for every repository in ${esc(projectName(name))}: changed in its settings.</span>
      <span class="sp"></span><button type="button" data-rnspacego>Open the space's settings</button></div>`);
    d.querySelector("[data-rnspacego]").onclick = () => openSpaceSettings(name);
    return d;
  };
  for (const sect of RN_SPACE_SECTS){
    const body = document.querySelector(`details[data-sect="${sect}"] > .body`);
    if (body) body.prepend(band());
  }
  // ...under a group's own head where it has one.
  for (const id of RN_SPACE_PARTS){
    const part = $(id), head = part?.querySelector(":scope > .fgrouphead");
    if (head) head.after(band()); else part?.prepend(band());
  }
  rnSpaceRelock();
}

// Sections, every one open unless this person shut it here
// (too much was hidden in folds), with the jump bar over them.
function rnFolds(){
  const all = [...document.querySelectorAll("details.rngroup")];
  // Moved by a door, not by a hand: the press mark comes off first, so the
  // toggle this fires does not record a fold shut as this person shutting it.
  for (const d of all){
    const want = sectOpen[d.dataset.sect] !== false;
    if (d.open === want) continue;
    delete d.dataset.pressed;
    d.open = want;
  }
  const box = document.querySelector("#rnmodal [data-sects]");
  if (box) sectJump(box);
}

// What the remote uses now, and what the operator has picked instead. Both
// null until this open's /api/project-auth answers: the dialog draws without
// them rather than waiting, so the token field is typeable before the request
// lands and the switch appears under it when it does.
// ---- people (membership.py) ----
// The project's owner, whether it is invite only, who is on it and who is
// invited. The owner and the restriction are a draft until Save; Invite and
// Withdraw act on the press, as the actions they are.
let rnPeople = null, rnPeopleDraft = {};

// `keep`: read again in place, and drawn only when nothing there is being
// changed, so a staged owner or Invite only is not put back under the hand.
function rnLoadPeople(name, keep = false){
  if (!keep){
    rnPeople = null; rnPeopleDraft = {};
    $("rnPeopleField").hidden = $("rnPeopleWho").hidden = true;
    setHidden($("rnPeopleField").closest("details"), true);
  }
  postJSON("/api/members", {action: "view", project: name})
    .then(j => { if (rnFor !== name || j.error) return;
                 if (keep && Object.keys(rnPeopleDraft).length) return;
                 rnPeople = j; rnDrawPeople(); })
    .catch(() => {});
}

function rnDrawPeople(){
  // The chain's door is the remote's alone, and a load the gear's door
  // started can land after it opens.
  if (!rnPeople) return;
  const v = rnPeople, d = rnPeopleDraft;
  const owner = d.owner ?? v.owner, only = d.invite_only ?? v.invite_only;
  const invitable = v.accounts.filter(n => !v.members.includes(n) && !v.invites.some(i => i.name === n));
  $("rnPeopleField").hidden = $("rnPeopleWho").hidden = false;
  setHidden($("rnPeopleField").closest("details"), false);
  // The form (rnDrawForms): its owner, offered to another on Save, and
  // Invite only; read-only to somebody who may not manage it.
  const o = $("rnOwner"), io = $("rnInviteOnly"), says = $("rnOwnerSays");
  drawHTML(o, v.may_manage ? optionList(v.accounts, owner) : optionList([[v.owner || "", v.owner || "AerieOS's owner"]], v.owner || ""));
  // A lock (rnLockSettings) holds them however the account stands.
  o.disabled = !v.may_manage || !!o.dataset.rnlock;
  io.disabled = !v.may_manage || !!io.dataset.rnlock;
  io.checked = !!only;
  const offering = v.may_manage && !v.bb_owner && d.owner && d.owner !== v.owner;
  says.hidden = !offering;
  says.textContent = offering ? `Saving offers it to ${d.owner}, who becomes its owner on accepting from their bell.` : "";
  drawHTML($("rnPeople"), `
    ${v.offer ? `<div class="rninvite">Ownership offered to ${esc(v.offer.name)} <span class="dim">${esc(ago(v.offer.at))}, waiting for them to accept</span>
      ${v.may_manage ? `<button type="button" class="link" data-withdraw="${v.offer.id}">Withdraw</button>` : ""}</div>` : ""}
    <div class="sub whoson">On it: ${v.members.length ? v.members.map(n => v.may_manage
      ? `<button type="button" class="namelink" data-rnaccess="${esc(n)}" title="what ${esc(n)} holds here and everywhere">${esc(n)}</button>`
      : esc(n)).join(", ") : "nobody yet"}</div>
    ${v.invites.map(i => `<div class="rninvite">${esc(i.name)} <span class="dim">invited${i.role ? ` as ${esc(i.role)}` : ""} by ${esc(i.by || "somebody")} ${esc(ago(i.at))}</span>
      <button type="button" class="link" data-withdraw="${i.id}">Withdraw</button></div>`).join("")}
    ${v.may_invite && invitable.length ? (v.roles || []).length ? formBox({cls: "rninvitebar", fields: [
      formField("rnInviteWho", "Invite", `<select id="rnInviteWho">${invitable.map(n => `<option>${esc(n)}</option>`).join("")}</select>`),
      formField("rnInviteRole", "As", `<select id="rnInviteRole">${v.roles.map(n => `<option>${esc(n)}</option>`).join("")}</select>`)],
      foot: [`<button type="button" id="rnInviteGo">Invite</button>`]})
      : `<div class="sub warn">no role on this space to invite anybody with: add one on the ${pageLink("roles", "Roles page")}</div>` : ""}`);
  if (v.may_manage) o.onchange = () => { d.owner = o.value; rnDrawPeople(); };
  // What each person holds: a name opens their roles, which a
  // project's owner gives on the projects they own
  // (the Roles page lists roles alone).
  const pn = rnFor;
  $("rnPeople").querySelectorAll("[data-rnaccess]").forEach(x => x.onclick = () =>
    rolesAccessOpen(x.dataset.rnaccess, () => rnLoadPeople(pn, true)));
  if (v.may_manage) io.onchange = () => { d.invite_only = io.checked; rnDrawPeople(); };
  // An invitation is listed, and a withdrawn one gone, on the press:
  // `to` is the list as it will be. A refusal puts it back
  // and says why; the answer is the list as the server has it.
  const act = (body, to) => {
    const was = rnPeople;
    return drawNow(() => { rnPeople = to(was); rnDrawPeople(); return () => { rnPeople = was; rnDrawPeople(); }; },
                   () => postJSON("/api/members", body))
      .then(j => { if (!j.error){ rnPeople = j; rnDrawPeople(); } return j; });
  };
  const go = $("rnInviteGo");
  if (go) go.onclick = () => {
    const name = $("rnInviteWho").value, role = $("rnInviteRole").value, proj = rnFor;
    return act({action: "invite", project: proj, name, role},
               v => ({...v, invites: [...v.invites, {name, role, by: state?.me || "", at: Date.now() / 1000}]}))
      .then(j => { if (!j.error) notify(`invited to ${projLabel(proj)}: they say yes or no from their bell`); });
  };
  $("rnPeople").querySelectorAll("[data-withdraw]").forEach(b => b.onclick = () => {
    const id = Number(b.dataset.withdraw);
    return act({action: "withdraw", id},
               v => ({...v, invites: v.invites.filter(i => i.id !== id), offer: v.offer?.id === id ? null : v.offer}));
  });
  rnSpaceRelock();
}

// The staged owner and restriction, sent by Save; "" when they landed.
async function rnSavePeople(name){
  const d = rnPeopleDraft, v = rnPeople;
  if (!v) return "";
  const owner = d.owner && d.owner !== v.owner ? d.owner : "";
  const only = d.invite_only !== undefined && d.invite_only !== v.invite_only ? d.invite_only : undefined;
  if (!owner && only === undefined) return "";
  const j = await postJSON("/api/members", {action: "set", project: name, owner,
                                                   ...(only !== undefined ? {invite_only: only} : {})});
  if (j.offered) notify(`${projLabel(name)}: offered to ${j.offered}, who becomes its owner on accepting from their bell`);
  return j.error || "";
}

// ---- file access over FTP and from people's own machines ----
// The project's tree over FTPS on its node, and on a person's own machine
// through the controller, each its own switch, for the
// accounts given read or read and write (ftp.py). Who may set it is the ftp
// grant; anybody else is shown what is on and where. The switches, the port
// and each account's access are a draft until Save.
const RN_FTP_ACCESS = [["", "No access"], ["r", "Read"], ["rw", "Read and write"]];
let rnFtp = null, rnFtpDraft = {};

function rnLoadFtp(name){
  rnFtp = null; rnFtpDraft = {};
  $("rnFtpField").hidden = true;
  postJSON("/api/project-ftp", {project: name})
    .then(j => { if (rnFor !== name || j.error) return; rnFtp = j; rnDrawFtp(); })
    .catch(() => {});
}

// Where FTPS answers: what the node said once it is up, else the node's own
// address and the saved port, so the machine to connect to is named from
// the moment it is switched on, not only once it runs.
function rnFtpWhere(v){
  const st = v.status || {}, addr = st.addr || v.addr || "", port = st.port || v.port || 0;
  return addr && port ? `${addr}:${port}` : "";
}

// How an account signs in over FTPS: its AerieOS name and password, and for
// one with two-factor sign-in the authenticator's six digits typed right
// after the password, which an FTP client has no second field for.
function rnFtpSignIn(v){
  return `your AerieOS name and password${v.two_factor ? ", with your authenticator's six digits typed right after the password" : ""}`;
}
// Where FTPS answers, as a value to copy, under its own tick: the space's
// node, which is not the address in the browser's bar when the node is
// another machine.
function rnFtpAt(where, node = ""){
  return where ? `<div class="hint" data-ftpat>At <code>${esc(where)}</code>, ${node ? `${esc(node)}, ` : ""}the space's node and not this controller's address. <button type="button" class="link" data-ftpcopy>Copy</button></div>` : "";
}

function rnDrawFtp(){
  if (!rnFtp) return;
  const v = rnFtp, d = rnFtpDraft;
  const on = d.on ?? v.on, editor = d.editor ?? v.editor, st = v.status || {}, where = rnFtpWhere(v);
  // The form (rnDrawForms): its top cell says or switches, and the rest
  // shows for what is switched on.
  const box = $("rnFtp"), cells = ["rnFtpForF", "rnFtpPortF", "rnFtpSaid", "rnFtpPeople"].map(id => $(id));
  const show = (forOn, peopleOn) => {
    cells[0].hidden = cells[1].hidden = !forOn;
    cells[3].hidden = !peopleOn;
  };
  cells[2].hidden = true;
  // Switched off on this install: the sentence, and nothing to set.
  if (featureOff("ftp")){
    $("rnFtpField").hidden = false;
    drawHTML(box, deadWhy(featureOff("ftp")));
    return show(false, false);
  }
  if (!v.may_set){
    $("rnFtpField").hidden = !v.on && !v.editor;
    drawHTML(box, `${v.on ? `<div>Served over FTPS.</div>${rnFtpAt(where, v.node_name)}` : ""}
      <div class="hint">Sign in with ${rnFtpSignIn(v)}, if you were given access.
        Who may is set by AerieOS's owner, or a role that grants ftp.</div>`);
    rnFtpWireCopy(box);
    return show(false, false);
  }
  $("rnFtpField").hidden = false;
  const port = d.port ?? v.port;
  drawHTML(box, `
    <label class="ndcap"><input type="checkbox" id="rnFtpOn"${on ? " checked" : ""}> Serve this space's files over FTPS</label>
    ${on && v.on ? rnFtpAt(where, v.node_name) : ""}
    <label class="ndcap"><input type="checkbox" id="rnFtpEditor"${editor ? " checked" : ""}> Open them from people's own machines</label>
    ${editor ? `<div class="hint">Through this controller, as each person's own account: everyone on the space gets what their roles' File access gives, and a choice on the list below narrows it.</div>` : ""}
    ${v.node || !on ? "" : `<div class="hint bad">It has no node to run on: pick one under Nodes.</div>`}`);
  show(on, on || editor);
  const fo = $("rnFtpFor");
  drawHTML(fo, optionList([
    ...(v.on && v.until ? [["", `until ${fmtTime(v.until * 1000, {weekday: "short", hour: "2-digit", minute: "2-digit"})}, then off`]] : []),
    ["0", "until turned off"], ["3600", "for an hour"], ["86400", "for a day"], ["604800", "for a week"]], String(d.for ?? (v.on && v.until ? "" : "0"))));
  const pi = $("rnFtpPort");
  if (pi.value !== String(port)) pi.value = String(port);
  $("rnFtpSpan").textContent = `and the ${v.span - 1} after it`;
  const help = $("rnFtpPortF").querySelector(".help");
  if (help) help.dataset.help = `the port and the ${v.span - 1} after it, which carry the data; spaces on one node are kept ${v.span} ports apart`;
  // Said as soon as it is ticked, before anything is tried.
  const status = on && !v.on && v.missing ? `<div class="hint bad">${esc(v.missing)}</div>`
    : !v.on ? ""
    : st.up ? `<div class="hint">Running. Use FTPS (FTP over explicit TLS, not SFTP) and
        ${rnFtpSignIn(v)}. The certificate is the node's own, so the client asks to trust it once.</div>`
    : st.why ? `<div class="hint bad">Not running: ${esc(st.why)}</div>`
    : `<div class="hint">Starting on its node.</div>`;
  cells[2].hidden = !status;
  drawHTML(cells[2], status);
  drawHTML(cells[3], v.people.map(p => {
    const a = d.access?.[p.uid] ?? p.access;
    return `<div class="rnftprow"><span class="grow">${esc(p.name)}</span>
      <select data-ftpuid="${esc(p.uid)}" aria-label="${esc(p.name)}'s file access">${optionList(RN_FTP_ACCESS, a)}</select></div>`;
  }).join(""));
  rnFtpWireCopy(box);
  $("rnFtpOn").onchange = e => { d.on = e.target.checked; rnDrawFtp(); };
  $("rnFtpEditor").onchange = e => { d.editor = e.target.checked; rnDrawFtp(); };
  fo.onchange = () => { d.for = fo.value; rnDrawFtp(); };
  pi.oninput = () => { d.port = pi.value.trim(); };
  cells[3].querySelectorAll("[data-ftpuid]").forEach(sel => sel.onchange = () => {
    d.access = {...(d.access || {}), [sel.dataset.ftpuid]: sel.value};
  });
}

function rnFtpWireCopy(box){
  box.querySelectorAll("[data-ftpcopy]").forEach(b => b.onclick = () =>
    copyText(b.parentElement.querySelector("code").textContent, "the FTPS address is on the clipboard"));
}

// What the draft changes, or null when nothing.
function rnFtpChange(){
  if (!rnFtp?.may_set) return null;
  const d = rnFtpDraft, v = rnFtp, out = {};
  if (d.on !== undefined && d.on !== v.on) out.on = d.on;
  if (d.editor !== undefined && d.editor !== v.editor) out.editor = d.editor;
  if (d.port !== undefined && String(d.port) !== String(v.port)) out.port = d.port;
  // How long it stays on: sent when picked, counted from the Save.
  if (d.for !== undefined && d.for !== "" && (out.on ?? v.on)) out.for = Number(d.for);
  // A port shown for a project turned on now is its offer, and is sent.
  if (out.on && out.port === undefined) out.port = v.port;
  const acc = Object.fromEntries(Object.entries(d.access || {})
    .filter(([uid, a]) => a !== (v.people.find(p => p.uid === uid)?.access ?? "")));
  if (Object.keys(acc).length) out.access = acc;
  return Object.keys(out).length ? out : null;
}

async function rnSaveFtp(name, change){
  const j = await postJSON("/api/project-ftp", {action: "set", project: name, ...change});
  return j.error || "";
}

// ---- what this account may not do here ----
// Why this account may not read or change the project's settings, sessions
// and snapshots, from its row, or "".
const rnSettingsWhy = name => (state?.projects || []).find(p => p.name === name)?.settings_why || "";
// A section this account may not use, shown with why under it, the
// server's own words naming the area and level that would open it,
// not hidden as if there were nothing there. Muted, as everything
// a role does not give is said: a refusal is no failure, and red is
// for what went wrong.
function rnWhyOff(field, body, why){
  drawHTML(body, `<div class="sub dim">${esc(why)}</div>`);
  field.hidden = false;
}

// The project's daily snapshots: each day kept, with Restore for the
// whole tree and a box to restore one file. An administrator's, and acted on
// at the press after a confirmation, not staged with Save: a restore is the
// thing done when something went wrong, and it first snapshots the tree as
// it is, so the line it leaves says how to undo it.
let rnSnap = null;

// `keep`: read again in place, the section left as it is until the answer.
function rnLoadSnapshots(name, keep = false){
  if (!keep){ rnSnap = null; $("rnSnapField").hidden = true; }
  // Not asked for where the row already says it would be refused, and
  // not drawn: what a role does not give is not shown.
  if (rnSettingsWhy(name)) return;
  return reading("rn.snapshots", async () => {
    const j = await getJSON("/api/snapshots?project=" + encodeURIComponent(name));
    if (rnFor !== name) return;
    if (j.error){ rnWhyOff($("rnSnapField"), $("rnSnapRows"), j.error); return; }
    rnSnap = j; rnDrawSnapshots();
  });
}

// A space's snapshots as a record list (the record-lists rule): a day a row,
// read-only in its columns (when, files, size, whether it is pinned), its
// Restore opening the row in place, where a file is restored by its path or
// the whole tree, and the day pinned or let go. Take one now is the
// section's own bar, over the list.
const SNAP_COLS = [{label: "Taken"}, {label: "Files", w: "5rem", num: true}, {label: "Size", w: "6rem", num: true},
  {label: "Kept", w: "6rem"}, {act: true, w: "6rem"}];
let rnSnapOpen = "";              // the day whose row is open
function rnDrawSnapshots(){
  if (!rnSnap) return;
  const name = rnFor;
  $("rnSnapField").hidden = false;
  const days = rnSnap.days || [];
  if (!days.some(d => d.day === rnSnapOpen)) rnSnapOpen = "";
  const when = d => d.at ? fmtTime(d.at * 1000, {dateStyle: "medium", timeStyle: "short"}) : d.day;
  // A day opened under its line (the day stays said): one file to restore,
  // or all of it, and its pin at the foot's left.
  const form = d => formBox({cls: "snapform", fields: [formField(`rnSnapFile-${esc(d.day)}`, "A file, from the tree's top",
      `<input type="text" id="rnSnapFile-${esc(d.day)}" data-snapfile placeholder="src/app.js" spellcheck="false" autocomplete="off">`, {wide: true})],
    foot: [`<button type="button" class="lead" data-snappin="${d.pinned ? "unpin" : "pin"}" title="${d.pinned
        ? "let it go with the rest when it is older than the days kept" : "keep this day whatever the days kept say"}">${d.pinned ? "Unpin" : "Pin"}</button>`,
      `<button type="button" data-snapcancel>Cancel</button>`,
      `<button type="button" data-snapone disabled>Restore file</button>`,
      `<button type="button" data-snapall>Restore all</button>`]});
  const row = d => `<div class="row snaprec${rnSnapOpen === d.day ? " open" : ""}" data-day="${esc(d.day)}">${tblLine(SNAP_COLS, [
      `${esc(when(d))}${d.why ? ` <span class="dim">(${esc(d.why.replace(/-/g, " "))})</span>` : ""}`,
      esc(String(d.files)), esc(humanBytes(d.bytes)),
      d.pinned ? `<span class="pill note" title="kept whatever the days kept say">pinned</span>` : "",
      rnSnapOpen === d.day ? "" : `<button type="button" data-snapopen>Restore</button>`])}${rnSnapOpen === d.day ? form(d) : ""}</div>`;
  drawHTML($("rnSnapRows"), `<div class="addbar ctlrow"><button type="button" data-snaptake>Take one now</button></div>`
    + (days.length ? tblWrap(SNAP_COLS, days.map(row).join(""), "snaprecords")
       : `<div class="dim">none yet: the first is taken within half an hour of the setting being above 0</div>`));
  const pinned = days.filter(d => d.pinned).length;
  $("rnSnapHint").textContent = (rnSnap.keep
    ? `One a day, kept ${rnSnap.keep} day${rnSnap.keep === 1 ? "" : "s"}. A restore snapshots the tree first, so it can be undone from the line it leaves.`
    : days.length ? "Snapshots kept is 0, so none are taken; the ones here stay until some days are kept again and they pass them."
    : "Snapshots kept is 0, so none are taken.")
    + (pinned ? ` ${pinned} pinned, kept until unpinned.` : "");
  // A take or a restore holds its button until it is done; the list is read
  // again in place after it.
  const act = async (b, body, ask) => {
    if (ask && !await askYes(ask)) return;
    await pressing(b, async () => {
      const j = await postJSON("/api/snapshots", {project: name, ...body});
      if (j.error) return notify(j.error, true);
      notify(body.action === "take" ? `snapshot taken: ${j.files} files`
        : `restored: ${j.wrote} written, ${j.removed} removed; undo from ${j.undo}`);
      rnLoadSnapshots(name, true);
    });
  };
  // A pin, or its letting go, is drawn on the press,
  // and put back saying why on a refusal.
  const pinNow = (day, action) => {
    const was = rnSnap;
    return drawNow(() => {
      rnSnap = {...was, days: (was.days || []).map(d => d.day === day ? {...d, pinned: action === "pin"} : d)};
      rnDrawSnapshots();
      return () => { rnSnap = was; rnDrawSnapshots(); };
    }, () => postJSON("/api/snapshots", {project: name, action, day})).then(j => {
      if (j.error) return;
      notify(action === "pin" ? `${j.day} pinned: kept until unpinned` : `${j.day} unpinned: it goes with the rest when it is old enough`);
      rnLoadSnapshots(name, true);
    });
  };
  $("rnSnapRows").querySelectorAll(".snaprec").forEach(row => {
    const day = row.dataset.day;
    const open = row.querySelector("[data-snapopen]");
    if (open) open.onclick = () => { rnSnapOpen = day; rnDrawSnapshots(); row.closest(".body")?.querySelector(`.snaprec[data-day="${CSS.escape(day)}"] [data-snapfile]`)?.focus(); };
    if (!row.classList.contains("open")) return;
    row.querySelector("[data-snapcancel]").onclick = () => { rnSnapOpen = ""; rnDrawSnapshots(); };
    row.querySelector("[data-snapall]").onclick = e => act(e.target, {action: "restore", day},
      `Put all of ${name} back as it was on ${day}?\n\nFiles changed since are written back and files added since are removed, on the controller and then every node. The tree as it is now is snapshotted first.`);
    const pin = row.querySelector("[data-snappin]");
    pin.onclick = () => pinNow(day, pin.dataset.snappin);
    // Restore file wakes once a file is typed.
    const one = row.querySelector("[data-snapone]"), file = row.querySelector("[data-snapfile]");
    file.oninput = () => { one.disabled = !file.value.trim(); };
    one.onclick = e => {
      const path = row.querySelector("[data-snapfile]").value.trim();
      if (!path) return notify("type the file to restore, from the tree's top", true);
      act(e.target, {action: "restore", day, path}, `Put ${path} back as it was on ${day}?`);
    };
  });
  const take = $("rnSnapRows").querySelector("[data-snaptake]");
  if (take) take.onclick = e => act(e.target, {action: "take"}, "");
}

let rnAuthNow = null, rnAuthPick = null, rnAuthOpts = null;
// Staged, like the name and the token: pressing Clear changes what the dialog
// says and nothing on disk. Rename is the only verb here that touches the
// project, which is what makes Cancel mean something.
let rnClearToken = false;

// Fetched per open, like the new-project dialog's keys: a project's remote can
// be rewritten from a terminal between two opens, and a cached answer here
// would offer to switch to the side it is already on. Only from the chain: the
// gear no longer shows either credential control, so asking would be a request
// per settings open for an answer nothing reads.
function rnLoadAuth(name){
  rnAuthNow = rnAuthPick = rnAuthOpts = null;
  rnClearToken = false;
  $("rnAuthField").hidden = true;
  $("rnKeyField").hidden = true;
  $("rnAddrField").hidden = true;
  $("rnAddr").value = "";
  $("rnTestField").hidden = true;
  $("rnTestOut").hidden = true;
  const p = (state?.projects || []).find(x => x.name === name);
  if (rnMode === "project" || !p?.linked || p.may_gitauth === false) return;
  postJSON("/api/project-auth", {name})
    .then(j => {
      if (rnFor !== name || j.error) return;   // closed, or reopened elsewhere
      rnAuthOpts = j;
      rnAuthNow = rnAuthPick = j.now || null;
      // Any project with a remote, a read-only clone included: its owner can
      // be renamed too, and it has nothing else here to save.
      $("rnAddr").value = j.url || "";
      $("rnAddrField").hidden = !j.url;
      $("rnTestField").hidden = !j.url;
      // The link is its owner's: anybody else reads where it points and
      // gives their own token, under one line saying whose it is.
      const mine = rnLinkMine();
      $("rnAddr").disabled = !mine;
      $("rnAddrHint").textContent = mine
        ? "Change it after renaming your account or organization on the host. Saving checks it is this repository: another one is refused."
        : "Where it points, set by its owner.";
      $("rnUnlink").hidden = !mine || $("rnUnlink").hidden;
      const say = $("rnRepoSay");
      say.textContent = say.textContent.replace(/ Where it links.*$/, "")
        + (mine ? "" : ` Where it links and how it pushes are ${rnLinkOwner()}'s, its owner, to change; your own token is yours.`);
      rnDrawAuth();
      rnDrawKey();
      rnDrawStore(name);
      rnLoadAllow(name, j.url || "");
      rnBars();
    })
    .catch(() => {});                          // the rename itself still works
}

// The project's own deploy key: made or pasted here,
// shown by its public half with where the host takes it, forgotten here.
// Shown wherever the token is: a project that may push.
// The person's own key store, for this remote's host: a token they
// gave another repository can be this one's too, and the project says whose
// store its token is in. Acts at the press.
function rnDrawStore(name){
  const box = $("rnStore");
  if (!box) return;
  const o = rnAuthOpts || {};
  let host = "";
  try{ host = new URL(String(o.url || "").replace(/^git@([^:]+):/, "https://$1/")).host.toLowerCase(); }catch(e){ host = ""; }
  const mine = (o.store || []).filter(f => f.host === host);
  // Who has given the project a token: each a person, their token
  // used for their own work while they are signed in; yours removable.
  const givers = o.givers || [], me = givers.find(g => g.mine);
  // Each person's own row: their pushes and pulls run with it, everyone's
  // at the same time (one row reading as the
  // space's one token said only one could push).
  const who = givers.map(g => `<div class="logdays setrow ctlrow"><span class="grow">${g.mine ? "Your" : esc(g.name) + "'s"} ${
    esc(g.host || host)} token${g.login ? `, as ${esc(g.login)}` : ""}: ${g.mine ? "your" : "their"} pushes and pulls here use it${g.live ? "" : `<span class="dim"> (signed out: not in use)</span>`}</span>${
    g.mine ? `<button type="button" data-rnunlink="1">Take it back</button>` : ""}</div>`).join("");
  // Pushes are off while Authentication is Off, whatever is given: said
  // first, where a token and a passing Test read as all well
  // (a space set to Disabled could not push, and nothing near the
  // token said why).
  const off = rnAuthNow === "none" && (givers.length || rnAuthOpts?.token)
    ? `<div class="notice warn rnauthoff">${rnLinkMine()
        ? "Pushes are off: Authentication below is Off, so nobody's token is used. Pick Each person's token there and Save."
        : `Pushes are off: ${esc(rnLinkOwner())}, its owner, has Authentication set to Off, so nobody's token is used.`}</div>` : "";
  const said = givers.length
    ? `<div class="hint">${givers.length === 1 ? "One person has" : givers.length + " people have"} given this space a token. Each person's pushes and pulls use their own, at the same time, while they are signed in${
        me ? "" : "; yours wait until you give one"}.</div>`
    : `<div class="hint">Nobody has given this space a token: each person's pushes and pulls wait until they give their own.</div>`;
  // Your other tokens for this host, each told apart by when it was saved;
  // never the one this space already uses (it was offered again, the two
  // rows reading the same).
  const rows = mine.filter(f => !(me && me.id === f.id)).map(f => `<div class="logdays setrow ctlrow"><span class="grow">Your ${me ? "other " : ""}${
    esc(f.host)} token${f.login ? `, as ${esc(f.login)}` : ""}${f.at ? `, saved ${esc(fmtTime(f.at * 1000, {day: "numeric", month: "short"}))}` : ""}</span>
    <button type="button" data-rnstore="${esc(f.id)}">${me ? "Use this one instead" : "Give it to this space"}</button></div>`).join("");
  drawHTML(box, off + said + who + rows);
  box.hidden = !(said || who || rows);
  box.querySelectorAll("[data-rnstore]").forEach(b => b.onclick = async () => {
    busy(b, "Linking");
    try{
      const j = await postJSON("/api/rename", {name, link_account: b.dataset.rnstore});
      if (j.error) notify(j.error, true);
      else notify(`${projLabel(name)} uses your token for your pushes and pulls`);
    }catch(e){ notify("link: " + failWords(e), true); }
    rnLoadAuth(name);
  });
  box.querySelectorAll("[data-rnunlink]").forEach(b => b.onclick = async () => {
    busy(b, "Taking back");
    try{
      const j = await postJSON("/api/rename", {name, unlink_mine: true});
      if (j.error) notify(j.error, true);
      else notify(`your token is no longer given to ${projLabel(name)}`);
    }catch(e){ notify("take back: " + failWords(e), true); }
    rnLoadAuth(name);
  });
}

// ---- allow pushes: a space cloned without push rights -------------------

// What Allow pushes offers, per open: the asker's kept tokens for the
// remote's host with what the host says of each for this repository, the
// agent's deploy keys, and the pick (a kept entry's id, "typed" or "key").
let rnAllow = {name: "", host: "", rows: [], keys: [], pick: "typed", seq: 0};

// Asked once the section knows the remote: only where the space reads its
// remote and cannot push, and only of its owner, whose link it is.
function rnLoadAllow(name, url){
  const seq = ++rnAllow.seq;
  rnAllow = {name, host: "", rows: [], keys: [], pick: "typed", seq};
  const on = !$("rnGitNone").hidden && !!url && rnLinkMine();
  rnAllowShow(on);
  if (!on) return;
  $("rnAllowToken").value = "";
  rnDrawAllow();
  Promise.all([postJSON("/api/link", {action: "kept", url}).catch(() => ({})), getJSON("/api/pubkeys").catch(() => ({}))]).then(([k, a]) => {
    if (seq !== rnAllow.seq || rnFor !== name) return;
    const rows = k.tokens || [], first = rows.find(r => r.reaches === true);
    rnAllow = {...rnAllow, host: k.host || "", rows, keys: a.keys || [], pick: first ? first.id : "typed"};
    rnDrawAllow();
  });
}

// Allow pushes' cells, shown or put away together; which of the two fields
// shows is the pick's (rnDrawAllow).
function rnAllowShow(on){
  $("rnAllow").hidden = !on;
  if (!on) for (const id of ["rnAllowPicks", "rnAllowTokenField", "rnAllowKeyField"]) $(id).hidden = true;
}

function rnDrawAllow(){
  const a = rnAllow, dead = r => r.reaches === false || r.locked;
  const row = (v, text, off = false) =>
    `<label class="ndcap"><input type="radio" name="rnAllowPick" value="${esc(v)}"${a.pick === v ? " checked" : ""}${off ? " disabled" : ""}> <span>${text}</span></label>`;
  const rows = a.rows.map(r => row(r.id, `Your ${esc(a.host)} token${r.login ? `, as ${esc(r.login)}` : ""}: <span class="dim">${esc(r.said)}</span>`, dead(r)));
  // One way to give it needs no question: the field alone.
  const picks = rows.length || a.keys.length
    ? rows.join("") + row("typed", rows.length ? "Use another token" : "An access token") + (a.keys.length ? row("key", "A deploy key") : "") : "";
  drawHTML($("rnAllowPicks"), picks);
  $("rnAllowPicks").hidden = !picks;
  $("rnAllowTokenField").hidden = a.pick !== "typed";
  const sel = $("rnAllowKey");
  $("rnAllowKeyField").hidden = a.pick !== "key";
  if (sel.dataset.built !== a.keys.map(k => k.name).join(" "))
    { drawHTML(sel, a.keys.map(k => `<option value="${esc(k.name)}">${esc(k.name)}</option>`).join("")); sel.dataset.built = a.keys.map(k => k.name).join(" "); }
  if (!$("rnAllowSay").classList.contains("bad"))
    $("rnAllowSay").textContent = a.pick === "key"
      ? "The key's public half has to be among the repository's deploy keys, with write access. It is tried first, with a push that sends nothing."
      : "Tried first, with a push that sends nothing; then this space may push, and one space pushes to a repository.";
  $("rnAllowPicks").onchange = e => { if (e.target.name === "rnAllowPick"){ rnAllow.pick = e.target.value; $("rnAllowSay").classList.remove("bad"); rnDrawAllow(); } };
  $("rnAllowGo").onclick = rnAllowGo;
}

// The press: the credential tried for write on the server, and only then
// the push rights recorded and the refusing hook taken off.
async function rnAllowGo(){
  const name = rnFor, a = rnAllow, say = $("rnAllowSay"), b = $("rnAllowGo");
  const body = {name, action: "allow"};
  if (a.pick === "typed"){
    body.token = $("rnAllowToken").value.trim();
    if (!body.token){ say.classList.add("bad"); say.textContent = "Type an access token that can push to this repository."; return; }
  } else if (a.pick === "key") body.key = $("rnAllowKey").value;
  else body.account = a.pick;
  say.classList.remove("bad");
  busy(b, "Trying a push");
  let j;
  try{ j = await postJSON("/api/link", body); }catch{ j = {error: "no answer from the dashboard"}; }
  unbusy(b, "Allow pushes");
  if (rnFor !== name) return j.error ? notify(`${projLabel(name)}: ${j.error}`, true) : notify(j.said);
  if (j.error){ say.classList.add("bad"); say.textContent = j.error; return; }
  notify(j.said);
  $("rnAllowToken").value = "";
  await refresh();
  // The section as a space that may push has it: its token, its key and
  // how it authenticates. Redrawn whole unless another section holds an
  // unsaved change, which a redraw would drop.
  if (rnFor !== name) return;
  if (!rnDirty().length) renameProject(name, rnMode);
  else { rnAllowShow(false); $("rnGitNone").firstElementChild.textContent = `${j.said}. Its token and key are here once what is unsaved is saved or reverted.`; }
}

// Where a repository links, how it pushes and its deploy key are its
// owner's; anybody else reads them here and gives
// or takes back their own token.
const rnLinkMine = () => rnAuthOpts?.owner?.me !== false;
const rnLinkOwner = () => rnAuthOpts?.owner?.name || "its owner";

function rnDrawKey(){
  const f = $("rnKeyField");
  if (!rnAuthOpts || $("rnTokenField").hidden){ f.hidden = true; return; }
  const k = rnAuthOpts.deploy, pasting = !$("rnKeyPaste").hidden, mine = rnLinkMine();
  // Nothing to read and nothing to do: not drawn for somebody else.
  f.hidden = !k && !mine;
  $("rnKeyPub").hidden = !k;
  $("rnKeyPub").textContent = k ? k.pub : "";
  $("rnKeyMake").hidden = !!k || pasting || !mine;
  $("rnKeyPasteBtn").hidden = !!k || !mine;
  $("rnKeyPasteBtn").textContent = pasting ? "Keep it" : "Paste a key";
  $("rnKeyCopy").hidden = !k;
  $("rnKeyForget").hidden = !k || !mine;
  drawHTML($("rnKeyHint"), !mine
    ? `Its deploy key, made by ${esc(rnLinkOwner())}.`
    : k
    ? `Add this on the host as a deploy key with write access${k.page ? `: <a href="${esc(k.page)}" target="_blank" rel="noopener">its deploy keys page</a>` : ""}, then pick Deploy key below and Save.`
    : pasting ? "Paste the whole private key, without a passphrase. It is kept where sessions can push with it and never read it."
    : "None made here. Make one, or paste one you have.");
}

async function rnKeyAct(action){
  const name = rnFor, btn = {"key-make": "rnKeyMake", "key-store": "rnKeyPasteBtn", "key-forget": "rnKeyForget"}[action];
  busy($(btn), action === "key-forget" ? "Forgetting" : action === "key-make" ? "Making" : "Keeping");
  let j;
  try{
    j = await postJSON("/api/project-auth", {name, action,
      key: action === "key-store" ? $("rnKeyPaste").value : ""});
  }catch{ j = {error: "no answer from the dashboard"}; }
  unbusy($(btn));
  if (rnFor !== name) return;
  const out = $("rnKeyOut");
  out.classList.toggle("bad", !!j.error);
  out.textContent = j.error || j.message || "";
  out.hidden = !out.textContent;
  if (!j.error){
    $("rnKeyPaste").value = "";
    $("rnKeyPaste").hidden = true;
    rnLoadAuth(name);
  } else rnDrawKey();
}

function rnDrawAuth(){
  // Gated on the token field as well as on having a remote: where a token
  // would mean nothing (a read-only clone, a local repo) the field above is
  // hidden, and a switch offering to use a credential the dialog will not let
  // you set is a dead end wearing a control's clothes.
  // rnAuthOpts is null from the gear, which never asks for it, so that door
  // leaves through the same test as a project with no remote.
  if (!rnAuthOpts || !rnAuthNow || $("rnTokenField").hidden){
    $("rnAuthField").hidden = true; return;
  }
  const typed = !!$("rnToken").value.trim();
  // What the project WILL have when Save lands, not what it has now: every
  // control here is staged, so they all have to agree about the same future.
  // A token survives unless it is being cleared; typing one is a new token
  // either way, which is also how you replace one you just cleared.
  const stored = rnAuthOpts.token && !rnClearToken;
  const canToken = stored || typed;
  const canKey = rnAuthOpts.ssh;

  // The field is the asker's own token: typed, it
  // replaces theirs; their row below takes it back. A token kept as the
  // space's own, from before each person gave their own, is its owner's to
  // clear.
  const mineGiven = (rnAuthOpts.givers || []).some(g => g.mine);
  $("rnToken").disabled = false;
  $("rnToken").placeholder = mineGiven ? "type a new one to replace yours" : "ghp_… or github_pat_…";
  $("rnTokenClear").hidden = !(rnAuthOpts.own && rnLinkMine() && !typed);
  $("rnTokenClear").textContent = rnClearToken
    ? "Keep the space's own token after all"
    : "Clear the token kept as the space's own";

  $("rnAuthField").hidden = false;
  // Disabled is always takeable: it is the absence of a credential rather than
  // the presence of one, and it is the honest answer for a project you want
  // pushing nowhere for now.
  const mine = rnLinkMine();
  $("rnAuthNone").disabled = !mine;
  $("rnAuthKey").disabled = !canKey || !mine;
  $("rnAuthToken").disabled = !canToken || !mine;
  segPick(["rnAuthNone", "rnAuthKey", "rnAuthToken"], {none: "rnAuthNone", ssh: "rnAuthKey", https: "rnAuthToken"}[rnAuthPick]);
  // The pick is NOT moved out from under the operator when clearing a token
  // takes its ground away. It stays where they put it and Save refuses, which
  // is the difference between being told and being corrected: silently sliding
  // to another mode is how you end up on a credential you did not choose.
  const invalid = rnAuthPick === "https" && !canToken;
  const changed = rnAuthPick !== rnAuthNow;
  $("rnAuthHint").classList.toggle("bad", invalid);
  $("rnAuthHint").textContent = invalid
    ? "Each person's token is picked but nobody's will be given: give yours above, "
      + "or pick Deploy key or Off."
    : (rnAuthNow === "ssh"
        ? "Pushes use the deploy key. "
      : rnAuthNow === "https"
        ? "Each person's pushes and pulls use their own token, at the same time. "
        : "Pushes are off: no credential is used. ")
      + (!mine
          ? `${rnLinkOwner()}, its owner, sets this.`
        : changed
          ? (rnAuthPick === "https"
              ? "Saving switches everyone's pushes to their own tokens; the key stays."
            : rnAuthPick === "ssh"
              ? "Saving switches pushes back to the deploy key; "
                + (rnClearToken ? "the space's own token is cleared." : "every token stays given.")
              : "Saving turns pushes off for everyone until you pick one; the tokens and the key stay.")
        : !canToken && !canKey
          ? "Nothing is given to switch to: give your token above, or clone it "
            + "again with a deploy key."
        : !canToken
          ? "Nobody has given it a token yet: give yours above and this becomes a choice."
        : !canKey
          ? "It has no deploy-key remote to go back to: it has only ever used https."
        : "Switching keeps every credential it has; nothing is removed either way.");
}

// Test: a read and a dry-run push with what the
// project authenticates with, or with the token typed above and not saved
// yet, and what it is missing in red under the button (projects.auth_test).
async function rnTestAuth(){
  const btn = $("rnTest"), out = $("rnTestOut"), name = rnFor;
  if (!name || btn.disabled) return;
  busy(btn, "Testing");
  out.hidden = true;
  let j;
  try{
    j = await postJSON("/api/project-auth", {name, action: "test",
      token: $("rnToken").disabled ? "" : $("rnToken").value.trim()});
  }catch{ j = {error: "no answer from the dashboard"}; }
  unbusy(btn);
  if (rnFor !== name) return;                   // closed, or reopened elsewhere
  const missing = j.missing || [];
  const good = !j.error && !missing.length;
  out.classList.toggle("bad", !good);
  out.classList.toggle("ok", good && j.push !== null);
  drawHTML(out, j.error ? esc(j.error)
    : missing.length
      ? `With ${esc(j.using)} it is missing:<ul>${missing.map(m => `<li>${esc(m)}</li>`).join("")}</ul>`
      : `With ${esc(j.using)} it can read${j.push ? " and push" : ""}.`);
  if (!j.error && (j.notes || []).length)
    out.innerHTML += `<div class="sub">${j.notes.map(esc).join(" ")}</div>`;
  out.hidden = false;
}

const rnAuthSet = m => { if (rnAuthPick === m) return; rnAuthPick = m; rnDrawAuth(); };

// A rename is the name shown and nothing else: the directory, the
// notebook, the sessions and the containers stay where they are, so nothing
// has to be closed first.
// Where the project is on disk, and its id, under the name:
// the name shown is a label, the folder is the project's for good.
function rnFolderLine(name){
  const pid = (state?.projects || []).find(p => p.name === name)?.pid;
  return `Folder: /workspace/${name}${pid ? ` · space #${pid}` : ""}. Renaming changes the name shown, never the folder.`;
}

// A shown name by GitHub's rules for a repository's, as the server keeps it
// (registry.clean_name): letters, digits, - _ and. only, each run of
// anything else one -, at most 100.
function ghName(raw){
  const s = String(raw || "").trim().replace(/[^A-Za-z0-9._-]+/g, "-").replace(/^-+|-+$/g, "")
    .slice(0, 100).replace(/-+$/, "");
  return s === "." || s === ".." ? "" : s;
}

function rnShow(){
  const typed = $("rnName").value.trim(), raw = ghName(typed);
  $("rnHint").textContent = rnFolderLine(rnFor);
  const taken = raw && raw.toLowerCase() !== projLabel(rnFor).toLowerCase()
                && (state?.projects || []).some(p => p.name !== rnFor
                     && String(p.label || p.name).toLowerCase() === raw.toLowerCase());
  $("rnName").classList.toggle("bad", !!taken || !raw);
  $("rnPreview").classList.toggle("bad", !!taken || !raw);
  // Said as it is typed: the name it will be, when GitHub's rule changes it.
  const as = raw && raw !== typed;
  $("rnPreview").hidden = !taken && !!raw && !as;
  $("rnPreview").textContent = !raw ? "A space needs a name: letters, digits, - _ or ."
    : taken ? `${raw} is already a space's name`
    : `Saved as ${raw}: names follow GitHub's rule, letters, digits, - _ and . only`;
}

function closeRename(){
  // In place, closing is reading again: the saved values, once the poll has
  // them (or Revert's, the ones it had).
  if (rnHost){
    const n = rnFor, h = rnHost, mode = rnMode;
    settingsOut();
    rnFor = null;
    Promise.resolve(refresh()).finally(() => {
      if (h.isConnected && (mode === "project" || (state?.projects || []).some(p => p.name === n))) settingsInto(n, h, mode);
    });
    return;
  }
  $("rnmodal").hidden = true; rnFor = null;
}

// ---- each section's own Save and Revert ---------------
// Every section that holds a setting carries its own Save and Revert at its
// foot, as the notebook's other views do (nb-core.js sectBar), and they write
// or put back that section's fields and nothing else. One Save at the foot of
// eleven sections was a long way from the field it saved, and its first press
// with a session running only asked a question: a person who pressed it once
// and moved on had saved nothing (Reads on AerieOS). Where the
// section holds something a running session takes only when it starts, its
// bar offers both answers at once: Save, keep it running and Save and end it.
const RN_SECTS = ["project", "people", "repo", "runs", "files", "sees", "tools", "build", "releases", "agents", "yours"];
// The settings' fields, a row each: `k` its name in rnPrefWas and in what
// /api/prefs takes, `sect` the section whose Save writes it, `label` what a
// change to it is called, `atStart` on one a running session takes only when
// it starts. A section's bar names its changes in the rows' order.
//
// A row with an `id` is a simple field, one element holding one plain
// value: `of` its value from a project's row, `read` its value off its
// element (as it stands where the row has none), `out` the value /api/prefs
// is sent where that is not the form's own, with undefined for one not sent
// at all. A `dial` is one of the Agents may dials, by its default: it reads
// through rnDialVal, and rnFillPrefsRest draws its choices. Opening the
// form, comparing it, putting a section back and saving one each take every
// simple field from here, so a new one is a row, and for a dial its line in
// rnFillPrefsRest.
//
// A row with no `id` is a field with code of its own in each of those
// places (rnPrefsOf, the fills, rnEnc, rnRevertSect, rnDec, rnSubmit): a
// list, a set of ticks, several dials in one string.
// A row's `norm` is the one reading of its value both sides of a comparison
// go through, the saved one and the one on the form: a line typed with
// outer spaces, or a list typed without a space after its commas, is the
// value it is saved as and never a change of its own.
const rnTrimmed = v => String(v ?? "").trim();
const rnListed = v => String(v ?? "").split(",").map(x => x.trim()).filter(Boolean).join(", ");
const RN_FIELDS = [
  {k: "node", sect: "runs", label: "Node", atStart: true},
  {k: "nodes", sect: "runs", label: "Node", atStart: true},
  {k: "hosts", sect: "runs", label: "Hosts its containers on"},
  {k: "hosts_off", sect: "runs", label: "Its containers may go to"},
  {k: "gpu", id: "rnGpu", sect: "runs", label: "The node's GPU", atStart: true,
   of: p => p?.prefs?.gpu || "on", read: el => el.value || "on"},
  {k: "tests_in", sect: "build", label: "Tests run"},
  {k: "test_node", sect: "build", label: "Tests run"},
  {k: "reads", sect: "sees", label: "Reads", atStart: true},
  {k: "sees", sect: "sees", label: "Also sees", atStart: true},
  {k: "reaches", sect: "sees", label: "Also reaches"},
  {k: "tc_off", sect: "tools", label: "Toolchains", atStart: true},
  {k: "packs_on", sect: "tools", label: "Tool packs", atStart: true},
  {k: "build", id: "rnBuildCmd", sect: "build", label: "Build",
   of: p => p?.prefs?.build || "", read: el => el.value, norm: rnTrimmed},
  {k: "test", id: "rnTestCmd", sect: "build", label: "Test",
   of: p => p?.prefs?.test || "", read: el => el.value, norm: rnTrimmed},
  // Stored as a yes or no, picked as where the build folders go.
  {k: "build_local", id: "rnBuildLocal", sect: "build", label: "Gradle builds into",
   of: p => p?.prefs?.build_local === false ? "off" : "on", read: el => el.value || "on", out: v => v !== "off"},
  // Typed as one line, stored as a list.
  {k: "outputs", id: "rnOutputs", sect: "build", label: "Outputs",
   of: p => (p?.prefs?.outputs || []).join(","), read: el => el.value, norm: rnListed,
   out: v => v.split(",").map(x => x.trim()).filter(Boolean)},
  // A count left blank is not sent, and the server keeps the one it has.
  {k: "capture_days", id: "rnCaptureDays", sect: "build", label: "Captures kept", atStart: true,
   of: p => String(p?.prefs?.capture_days ?? 7), read: el => el.value, norm: rnTrimmed, out: v => v !== "" ? +v : undefined},
  {k: "snapshot_days", id: "rnSnapDays", sect: "build", label: "Snapshots kept", atStart: true,
   of: p => String(p?.prefs?.snapshot_days ?? 14), read: el => el.value, norm: rnTrimmed, out: v => v !== "" ? +v : undefined},
  {k: "dev_keep", id: "rnDevKeep", sect: "build", label: "Dev builds kept", atStart: true,
   of: p => String(p?.prefs?.dev_keep ?? 3), read: el => el.value, norm: rnTrimmed, out: v => v !== "" ? +v : undefined},
  {k: "release_gate", id: "rnRelGate", sect: "releases", label: "A fixed bug with no changelog line",
   of: p => p?.prefs?.release_gate === "warn" ? "warn" : "refuse", read: el => el.value || "refuse"},
  // Stored as a yes or no, picked as "on" or "off".
  {k: "files_table", id: "rnRelTable", sect: "releases", label: "What each file is for",
   of: p => p?.prefs?.files_table === false ? "off" : "on", read: el => el.value || "on", out: v => v !== "off"},
  {k: "gate", sect: "agents", label: "Agents may"},
  {k: "test_change", sect: "agents", label: "During a test run, a change asked for", atStart: true},
  {k: "agents_off", sect: "agents", label: "Coding agents"},
  {k: "agent_default", sect: "agents", label: "Start opens"},
  {k: "agent_slots", id: "rnAgentSlots", sect: "agents", label: "Sessions of one agent",
   of: p => String(p?.prefs?.agent_slots ?? 3), read: el => el?.value || "3"},
  {k: "devbuild", id: "rnGateDocker", sect: "agents", label: "Agents may", dial: "deny"},
  {k: "makevms", id: "rnGateVms", sect: "agents", label: "Agents may", dial: "deny"},
  {k: "kube", id: "rnGateKube", sect: "agents", label: "Agents may", dial: "deny"},
  {k: "schedules", id: "rnGateSched", sect: "agents", label: "Agents may", dial: "ask"},
  {k: "vm_caps", sect: "agents", label: "Its VMs may hold"},
  {k: "installpacks", id: "rnGatePacks", sect: "agents", label: "Agents may", dial: "ask"},
  {k: "report", id: "rnGateReport", sect: "agents", label: "Agents may", dial: "auto"},
  {k: "sign", id: "rnGateSign", sect: "agents", label: "Agents may", dial: "ask"},
  {k: "keys", id: "rnGateKeys", sect: "agents", label: "Agents may", dial: "ask"},
  {k: "release", id: "rnGateRelease", sect: "agents", label: "Agents may", dial: "ask"},
  {k: "version", sect: "agents", label: "Move the version"},
  {k: "reply", id: "rnReply", sect: "yours", label: "Replies", atStart: true, of: p => p?.yours?.reply || ""},
  {k: "asks", id: "rnAsks", sect: "yours", label: "Questions", atStart: true, of: p => p?.yours?.asks || ""},
  {k: "git_name", id: "rnGitName", sect: "yours", label: "Commit name and email", atStart: true,
   of: p => p?.yours?.git_name || "", read: el => el.value, norm: rnTrimmed},
  {k: "git_email", id: "rnGitEmail", sect: "yours", label: "Commit name and email", atStart: true,
   of: p => p?.yours?.git_email || "", read: el => el.value, norm: rnTrimmed},
];
const RN_SIMPLE = RN_FIELDS.filter(f => f.id);
// A simple field's value from a project's row; its value on the form now;
// and every simple field as /api/prefs takes it, from what rnDec answers.
const rnFieldSame = (f, v) => f.norm ? f.norm(v) : v;
const rnFieldOf = (f, p) => f.dial ? rnDialVal(p, f.k, f.dial) : rnFieldSame(f, f.of(p));
const rnFieldNow = f => rnFieldSame(f, f.read ? f.read($(f.id)) : $(f.id).value || f.dial || "");
const rnFieldsOut = v => Object.fromEntries(
  RN_SIMPLE.map(f => [f.k, f.out ? f.out(v[f.k]) : v[f.k]]).filter(([, x]) => x !== undefined));
// Which section each of rnPrefWas's fields is in, and what it is called.
const RN_WAS = Object.fromEntries(RN_FIELDS.map(f => [f.k, [f.sect, f.label]]));
// What a running session takes only when it starts (the briefing, the launch
// flags, the view it runs in); everything else is read when it is used.
const RN_AT_START = new Set(RN_FIELDS.filter(f => f.atStart).map(f => f.k));

// The fields as they stand, in rnPrefWas's own shape, so each compares with
// its saved value directly.
function rnEnc(){
  // The node pickers are drawn once the node list has arrived: until then
  // they say nothing, and reading them as a change woke the Where it runs
  // bar on every open under load (the gate, 10 Oct).
  const node = nodesList !== null ? $("rnNode").value : rnPrefWas.node;
  // The rows beside the node write on their own press (rnMoreSave), so the
  // two lists are as saved until another node is picked over them.
  const drawn = node !== rnPrefWas.node;
  return {node, nodes: !drawn ? rnPrefWas.nodes
            : (node ? [node, ...rnMoreIds().filter(id => !rnHostIds().has(id))] : []).join(","),
          // The ticked rows marked Hosting only are prefs.hosts, the rest
          // prefs.nodes: one list on screen, two settings underneath.
          hosts: !drawn ? rnPrefWas.hosts : rnMoreIds().filter(id => rnHostIds().has(id)).join(","),
          // The space's hosting nodes this repository keeps its containers
          // off: the rows unticked.
          hosts_off: $("rnHostsOwn")?.hidden !== false ? rnPrefWas.hosts_off
            : rnRowsList(rnPrefWas.hosts_off, $("rnHostsOwnBox").querySelectorAll("input"), i => !i.checked),
          reads: rnRowsList(rnPrefWas.reads, $("rnReads").querySelectorAll("input"), i => i.checked),
          // The rows are drawn once the node's toolchains have arrived;
          // until then the saved values stand, so an open is no change.
          tc_off: rnToolsList === null ? rnPrefWas.tc_off
            : rnRowsList(rnPrefWas.tc_off, rnToolRows("data-shipped"), i => !i.checked),
          packs_on: rnToolsList === null ? rnPrefWas.packs_on
            : rnRowsList(rnPrefWas.packs_on, rnToolRows("data-pack"), i => i.checked),
          agents_off: rnRowsList(rnPrefWas.agents_off, $("rnAgents").querySelectorAll("input"), i => !i.checked),
          agent_default: $("rnAgentDefault")?.value || rnPrefWas.agent_default,
          sees: $("rnSees").value.split(",").map(x => x.trim()).filter(Boolean).join(", "),
          reaches: JSON.stringify(rnReachNow()),
          gate: gateKey(rnGateNow()),
          tests_in: $("rnDevTest").value || "node", test_node: $("rnTestNode")?.value || "", test_change: $("rnTestChange").value || "wait",
          vm_caps: rnVmCapsNow(), version: $("rnGateVersion").value || "locked",
          // The simple fields, each read as its row of RN_FIELDS says.
          ...Object.fromEntries(RN_SIMPLE.map(f => [f.k, rnFieldNow(f)]))};
}

// What one section holds unsaved, as the names its fields go by, and which
// of them a running session takes only at its start.
function rnSectChanges(sect, enc = rnEnc()){
  const said = [], start = [];
  for (const [k, [s, label]] of Object.entries(RN_WAS)){
    // The space's, drawn dead on a repository's view, is no change of that view's.
    if (s !== sect || (rnSpaceOn && RN_GROUP.has(k)) || String(enc[k] ?? "") === String(rnPrefWas[k] ?? "")) continue;
    if (!said.includes(label)) said.push(label);
    if (RN_AT_START.has(k) && !start.includes(label)) start.push(label);
  }
  if (sect === "project"){
    if ($("rnName").value.trim().replace(/\s+/g, " ") !== projLabel(rnFor) && !$("rnNameField").hidden) said.unshift("Name");
  }
  if (sect === "people"){
    if (rnPeople && ((rnPeopleDraft.owner && rnPeopleDraft.owner !== rnPeople.owner)
        || (rnPeopleDraft.invite_only !== undefined && rnPeopleDraft.invite_only !== rnPeople.invite_only))) said.push("People");
  }
  if (sect === "repo"){
    if ($("rnToken").value.trim() || rnClearToken) said.push("Token");
    if (rnAuthPick && rnAuthPick !== rnAuthNow) said.push("Authentication");
    const a = $("rnAddr").value.trim();
    if (!$("rnAddrField").hidden && rnAuthOpts?.url && a && a !== rnAuthOpts.url) said.push("Address");
  }
  if (sect === "files" && rnFtpChange()) said.push("File access");
  return {said, start};
}

const rnDirty = () => RN_SECTS.filter(s => rnSectChanges(s).said.length);
// What is changed on the form and not saved, by the names its fields go by,
// for a question that would drop it to say; "" with nothing changed.
function rnUnsaved(){
  const enc = rnEnc(), said = [...new Set(RN_SECTS.flatMap(s => rnSectChanges(s, enc).said))];
  return said.length ? `settings you changed (${said.join(", ")})` : "";
}

// The bars, put in once and then kept in step with what is typed: dead
// rather than gone while there is nothing to save, so nothing moves under a
// thumb (sectBar's rule).
// A section bar's own verbs: a form's foot holds others beside them (Unlink).
const RN_VERBS = "[data-rnsave],[data-rnkeep],[data-rnrevert],[data-rnend]";
function rnBars(){
  if (rnFor === null) return;
  const enc = rnEnc(), running = !!myLiveSession(rnFor);
  for (const sect of RN_SECTS){
    const body = document.querySelector(`details.rngroup[data-sect="rn:${sect}"] > .body`);
    if (!body) continue;
    // By its name, wherever it sits: the box moves out of the dialog into
    // the Settings view, so it is looked for in the page, not the dialog.
    let bar = document.querySelector(`.rnbar[data-rnbar="${sect}"]`);
    if (!bar){
      const verbs = `<button type="button" data-rnsave="${sect}">Save</button>
        <button type="button" data-rnkeep="${sect}" hidden>Save, keep it running</button>
        <button type="button" class="caution" data-rnrevert="${sect}">Revert</button>
        <button type="button" class="danger" data-rnend="${sect}" hidden>Save and end it</button>`;
      // A section that is a form (rnDrawForms) has its bar as the form's foot,
      // ending where its fields end; the rest keep one under their fields.
      const foot = body.querySelector(":scope > .fbox > .ffoot");
      if (foot){
        foot.classList.add("sectbar", "rnbar");
        foot.dataset.rnbar = sect;
        foot.insertAdjacentHTML("beforeend", verbs);
        bar = foot;
      } else {
        body.insertAdjacentHTML("beforeend", `<div class="field rnbarf"><div class="actbar sectbar rnbar" data-rnbar="${sect}">
          <span class="state"></span><span class="sp"></span>${verbs}</div></div>`);
        bar = body.querySelector(":scope > .rnbarf > .rnbar");
      }
    }
    // A remote it can only read has nothing here to save (rnGitNone), nor
    // has one not linked yet, whose one press is Link (rnRepoSum).
    const wrap = bar.classList.contains("ffoot") ? bar : bar.parentElement;
    wrap.hidden = sect === "repo" && (!$("rnGitNone").hidden
      || ["rnTokenField", "rnAuthField", "rnAddrField"].every(id => $(id).hidden));
    if (wrap !== bar && wrap.parentElement !== body) body.appendChild(wrap);
    // A form's group with nothing on show is not drawn: a repository's own
    // Nodes group, on a space with no node, was a hairline over nothing.
    // A group none of whose cells shows is not drawn; one its own code shows
    // and hides (Its VMs may hold, by the Make VMs dial) is left to it.
    for (const g of body.querySelectorAll(":scope > .fbox > .fgroup:not([data-own-show])")) g.hidden = !g.querySelector(":scope > .fgrid > :not([hidden])");
    if (bar.dataset.busy) continue;
    const {said, start} = rnSectChanges(sect, enc);
    const ask = running && start.length > 0;
    const st = bar.querySelector(".state");
    // A save says so on its bar until the next change in the section.
    if (said.length) delete bar.dataset.saved;
    if (!st.classList.contains("bad"))
      st.textContent = !said.length ? (bar.dataset.saved ? "Saved" : "")
        : ask ? `${said.join(", ")} changed; its running session takes ${start.join(", ")} only when it starts`
        : `${said.join(", ")} changed`;
    bar.querySelector("[data-rnsave]").hidden = ask;
    bar.querySelector("[data-rnkeep]").hidden = bar.querySelector("[data-rnend]").hidden = !ask;
    for (const b of bar.querySelectorAll(RN_VERBS)) b.disabled = !said.length;
  }
}

// One section put back to what it was when the settings were drawn or last
// saved; the other sections keep what is typed in them.
function rnRevertSect(sect){
  const w = rnPrefWas;
  // The section's simple fields (RN_FIELDS), then what has code of its own.
  for (const f of RN_SIMPLE) if (f.sect === sect) $(f.id).value = w[f.k];
  if (sect === "project"){
    $("rnName").value = projLabel(rnFor); rnShow();
    $("rnPreview").hidden = true; $("rnName").classList.remove("bad");
  } else if (sect === "people"){
    rnPeopleDraft = {}; rnDrawPeople();
  } else if (sect === "repo"){
    $("rnToken").value = ""; rnClearToken = false; rnAuthPick = rnAuthNow;
    if (rnAuthOpts?.url) $("rnAddr").value = rnAuthOpts.url;
    rnDrawAuth();
  } else if (sect === "runs"){
    delete $("rnNodesMore").dataset.drawn;
    rnFillNode();
  } else if (sect === "build"){
    // Tests run is Build and test's own choice, put back by its Revert: it
    // was put back by Where it runs', so Build and test's left it changed.
    $("rnDevTest").value = w.tests_in; if ($("rnTestNode")) $("rnTestNode").value = w.test_node || "";
    if ($("rnTests")) $("rnTests").value = `${w.tests_in || "node"}|${w.tests_in === "only" ? "" : (w.test_node || "")}`;
  } else if (sect === "files"){
    rnFtpDraft = {}; rnDrawFtp();
  } else if (sect === "tools"){
    rnFillTools();
  } else if (sect === "sees"){
    rnFillReads();
    $("rnSees").value = w.sees;
    $("rnReachRows").innerHTML = "";
    rnReachDraft = JSON.parse(w.reaches || "[]");
    rnReachEdit = null;
    rnDrawReach();
  } else if (sect === "agents"){
    const g = String(w.gate).split(",");
    Object.values(GATE_IDS).forEach((id, i) => { $(id).value = g[i] || "auto"; });
    $("rnTestChange").value = w.test_change; rnVmCapsSet(w.vm_caps);
    rnFillAgents(w.agents_off, w.agent_default);
    $("rnGateVersion").value = w.version;
  } else if (sect === "yours"){
    rnDrawPrefs();
  }
  rnBarSay(sect, "");
  rnBars();
}

// A sentence on one section's bar: an error in red, or nothing.
function rnBarSay(sect, msg, bad = true){
  const st = document.querySelector(`.rnbar[data-rnbar="${sect}"] .state`);
  if (!st) return;
  st.textContent = msg;
  st.classList.toggle("bad", !!msg && bad);
}

// rnPrefWas's shape back into what the server is sent.
function rnDec(w){
  const g = String(w.gate || "").split(",");
  return {...w,
    nodes: String(w.nodes || "").split(",").filter(Boolean),
    hosts: String(w.hosts || "").split(",").filter(Boolean),
    hosts_off: String(w.hosts_off || "").split(",").filter(Boolean),
    reads: String(w.reads || "").split(",").filter(Boolean),
    sees: String(w.sees || "").split(",").map(x => x.trim()).filter(Boolean),
    reaches: JSON.parse(w.reaches || "[]"),
    gate: Object.fromEntries(Object.keys(GATE_IDS).map((k, i) => [k, g[i] || "auto"]))};
}

// One section's Save: its own fields sent, every other section's as they
// were saved, so nothing typed elsewhere goes with it. `end` is the answer
// to a running session, from the bar's two buttons.
async function rnSubmit(sect, end = false){
  const name = rnFor, opens = rnOpens;
  const bar = document.querySelector(`.rnbar[data-rnbar="${sect}"]`);
  // The press answers at once: the button it was says Saving and the bar's
  // verbs go dead before the read of the space below, which on a busy
  // controller is seconds in which the bar said nothing and Save stayed lit.
  const pressed = bar.querySelector(end ? "[data-rnend]" : "[data-rnkeep]:not([hidden])") || bar.querySelector("[data-rnsave]");
  const word = pressed.textContent;
  bar.dataset.busy = "1";
  delete bar.dataset.saved;
  bar.querySelectorAll(RN_VERBS).forEach(b => { b.disabled = true; });
  busy(pressed, "Saving");
  const fail = m => { delete bar.dataset.busy; unbusy(pressed, word); rnBars(); rnBarSay(sect, m); return false; };
  rnBarSay(sect, "");
  const enc = rnEnc();
  const mine = Object.keys(RN_WAS).filter(k => RN_WAS[k][0] === sect);
  // What this section holds that somebody else saved since these settings
  // were opened (another person, another window): refused once, naming it,
  // so their change is not written over unseen; a
  // second press writes this one's over it. Read against the project as it
  // is now, the poll asked first. The one form is every space's in turn, so
  // what this save sends is read from it before that wait, and a save whose
  // settings were closed or opened on another space meanwhile sends nothing.
  // The name and the remote are their own sections' alone.
  const to = sect === "project" ? $("rnName").value : projLabel(name);
  const token = sect === "repo" ? $("rnToken").value.trim() : "";
  const auth = sect === "repo" && rnAuthPick && rnAuthPick !== rnAuthNow ? rnAuthPick : "";
  const clear_token = sect === "repo" && rnClearToken && !token;
  const addrNow = $("rnAddr").value.trim();
  const address = sect === "repo" && !$("rnAddrField").hidden && rnAuthOpts?.url && addrNow && addrNow !== rnAuthOpts.url
    ? addrNow : "";
  const tokenKept = !!(rnAuthOpts?.token && !rnClearToken) || !!token;
  const httpsPicked = sect === "repo" && rnAuthPick === "https";
  const ftpChange = sect === "files" ? rnFtpChange() : null;
  await refresh().catch(() => {});
  if (rnFor !== name || rnOpens !== opens) return fail("");
  const now = rnPrefsOf((state?.projects || []).find(x => x.name === name));
  // ...and never this window's own last save: settings shut while it still
  // said Saving and opened again were drawn from the space as it was before,
  // and the next Save there was refused as somebody else's change.
  const own = rnSavedHere?.name === name ? rnSavedHere.prefs : null;
  const theirs = mine.filter(k => k !== "version" && String(now[k] ?? "") !== String(rnPrefWas[k] ?? "")
                               && String(now[k] ?? "") !== String(enc[k] ?? "")
                               && !(own && String(now[k] ?? "") === String(own[k] ?? "")));
  const said = [...new Set(theirs.map(k => RN_WAS[k][1]))];
  if (said.length && bar?.dataset.over !== said.join()){
    if (bar) bar.dataset.over = said.join();
    return fail(`${said.join(", ")} changed since these settings were opened, by someone else or another window: `
                + "Revert shows what is saved now, or Save again to write yours over it");
  }
  if (bar) delete bar.dataset.over;
  const merged = {...rnPrefWas, ...Object.fromEntries(mine.map(k => [k, enc[k]]))};
  const v = rnDec(merged);
  const {start} = rnSectChanges(sect, enc);
  const prefsChanged = mine.some(k => k !== "version" && String(enc[k] ?? "") !== String(rnPrefWas[k] ?? ""));
  const running = !!myLiveSession(name);
  if (!to.trim()) return fail("a new name is needed");
  if (merged.capture_days !== "" && !/^\d{1,3}$/.test(merged.capture_days))
    return fail("captures kept is a number of days, 0 to 365");
  if (merged.snapshot_days !== "" && !/^\d{1,4}$/.test(merged.snapshot_days))
    return fail("snapshots kept is a number of days, 0 to 3650");
  if (merged.dev_keep !== "" && !/^\d{1,2}$/.test(merged.dev_keep))
    return fail("dev builds kept is a number of builds, 0 to 99");
  // The one combination this will not write: authenticating with a token it
  // is being told to throw away.
  if (httpsPicked && !tokenKept)
    return fail("pick a credential that will exist: there will be no access token after this save");
  const renaming = to.trim().replace(/\s+/g, " ") !== projLabel(name);
  const needRename = renaming || !!token || !!auth || clear_token || !!address;
  const restartNow = !!end && running && start.length > 0;
  const stop = fail;
  try{
    if (prefsChanged){
      // This section's own fields alone: every field
      // went with every save, the others as this window last read them, so a
      // save here put back what somebody had changed in another section.
      // ...and from a repository's view never the space's: they are drawn
      // there dead, and the repository's narrowed hosting list sent as the
      // space's would have cut the space's own.
      // ...nor a test node nobody moved: one taken off the space since is
      // kept, and naming it again is refused, the rest of the save with it.
      const only = new Set(mine.filter(k => !(rnSpaceOn && RN_GROUP.has(k)) && !(k === "test_node" && enc[k] === rnPrefWas[k])));
      const pick = o => Object.fromEntries(Object.entries(o).filter(([k]) => only.has(k)));
      const j = await postJSON("/api/prefs", {project: name, restart: restartNow,
                              // The project's own door writes the project's defaults;
                              // a notebook writes this repository's overrides.
                              scope: rnMode === "project" ? "project" : "repository",
                              ...pick({node: v.node, nodes: v.nodes, hosts: v.hosts, hosts_off: v.hosts_off, reads: v.reads, sees: v.sees, reaches: v.reaches,
                              tc_off: v.tc_off, packs_on: v.packs_on, agents_off: v.agents_off, agent_default: v.agent_default,
                              gate: v.gate, tests_in: v.tests_in, test_node: v.test_node, test_change: v.test_change,
                              vm_caps: JSON.parse(v.vm_caps || "{}"),
                              ...rnFieldsOut(v)})});
      if (j.error) return stop(j.error);
      // Said out loud when the session was left on what it started with,
      // and why, and when it was ended.
      if (running && start.length && !j.ended)
        notify(restartNow
                 ? `${projLabel(name)}: saved, but the session was not ended: ` + (j.why || "it is still on what it started with")
                 : `${projLabel(name)}: saved. Its running session keeps what it started with until you end it and press Start agent again.`,
               restartNow);
      else if (restartNow && j.ended)
        notify(`${projLabel(name)}: saved, and its session ended: press Start agent to start one on it, resuming the conversation`);
    }
    if (sect === "people" && rnPeople && ((rnPeopleDraft.owner && rnPeopleDraft.owner !== rnPeople.owner)
        || (rnPeopleDraft.invite_only !== undefined && rnPeopleDraft.invite_only !== rnPeople.invite_only))){
      const why = await rnSavePeople(name);
      if (why) return stop(why);
      rnLoadPeople(name);
    }
    // Move the version is version.py's policy: written where the Artifacts
    // tab writes it, so the two never disagree.
    if (sect === "agents" && enc.version !== rnPrefWas.version){
      const j = await postJSON("/api/version", {project: name, action: "policy", policy: enc.version});
      if (j.error) return stop(j.error);
    }
    if (ftpChange){
      const why = await rnSaveFtp(name, ftpChange);
      if (why) return stop(why);
      rnLoadFtp(name);
    }
    if (needRename){
      const j = await postJSON("/api/rename", {name, to, token, auth, clear_token, address});
      if (j.error) return stop(j.error);
      notify(renaming ? `${j.from || projLabel(name)} is now ${j.label || to}`
        : address ? `${projLabel(name)}: ${(j.moved || []).find(m => /points at/.test(m)) || "saved"}`
        : `${projLabel(name)} saved`);
      // A new name is a new project key everywhere: drawn again under it.
      if (renaming){ delete bar.dataset.busy; closeRename(); refresh(); return true; }
      $("rnToken").value = ""; rnClearToken = false;
      rnLoadAuth(name);
    }
  }catch(e){ return stop("save failed: " + e); }
  // Saved: what this section shows is now what is saved, and the rest keep
  // what is typed in them. Only on the form the press was made in: the one
  // form is every space's in turn.
  const here = () => rnFor === name && rnOpens === opens;
  if (here()) rnPrefWas = merged;
  rnSavedHere = {name, prefs: merged};
  // Saved is said once the page holds the space as saved. Said before that
  // read, settings shut and opened again at once showed the value from before
  // the save (on a busy controller the read is seconds), took it for what
  // they opened on, and refused the next Save as somebody else's change.
  await refresh().catch(() => {});
  delete bar.dataset.busy;
  unbusy(pressed, word);
  if (here()){ bar.dataset.saved = "1"; rnBarSay(sect, ""); }
  // Shut while it said Saving and opened again on the same space, with
  // nothing typed since: drawn again from what is saved now.
  else if (rnFor === name && !rnDirty().length) rnFillPrefs((state?.projects || []).find(x => x.name === name));
  rnBars();
  return true;
}


// Deleting asks once and says where the files go, rather than asking twice or
// making somebody type the name. The roadmap item this came from called for a
// typed confirmation, on the reasoning that it would be the one control here
// destroying work outside /config, and it is not that any more: the directory
// is moved to /workspace/.trash with everything in it, and the notebook is not
// touched at all. Putting one back is a mv. Friction proportionate to a
// reversible act, and the dialog names the path so the reversal is obvious.
async function deleteProject(name){
  // What keeps running with no project while it is in the trash,
  // said before it is asked.
  const own = await postJSON("/api/repos", {action: "owned", name});
  const left = [own.containers?.length ? `Its container${own.containers.length === 1 ? "" : "s"} ${own.containers.join(", ")} keep${own.containers.length === 1 ? "s" : ""} running, given to no space until it is put back.` : "",
                own.vms?.length ? `Its VM${own.vms.length === 1 ? "" : "s"} ${own.vms.join(", ")} keep${own.vms.length === 1 ? "s" : ""} running under No space, an administrator's to act on.` : ""].filter(Boolean).join(" ");
  if (!await askYes(`Delete ${projLabel(name)}?\n\n`
      + `It moves to /workspace/.trash/${name}, with every file kept. Its `
      + `roadmap, bugs, versions and memories stay where they are, `
      + `and Put back in the trash returns all of it.${left ? "\n\n" + left : ""}\n\n`
      + `Close its terminals first.`)) return;
  // Its row leaves its card on the press (goNow), and comes back saying why
  // on a refusal.
  const label = projLabel(name);
  // The path is named back because it may not be the one the dialog said:
  // a second delete of the same name is numbered rather than overwriting the
  // first, and the first is exactly the copy somebody would want back.
  await goNow("repo:" + name, {redraw: pjRedraw, send: () => postJSON("/api/trash", {name}),
    after: async j => { notify(`${label} moved to ${j.to}`); await refresh(); }});
}
