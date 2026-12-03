"use strict";
// An installed thing's own page: a coding
// agent, a toolchain, a tool pack or a service on one node, opened by Open or
// Configure on its Installed row (or Configure on the router's container),
// never by a tab of its own. A page a press opens: the small top header with
// Back, then the thing's head (its name, its version, where it stands, its
// verbs) and its sections, each drawn from THING_SECTS by its kind.
//
// THING_SECTS is the one table a later plugin system would add a pack's own
// sections to from its manifest (step 3); nothing a manifest says draws
// markup until that is designed.

let thingKey = "";   // KIND:NAME on show, on instNode

// Open one thing's page on a node, at its Configure section when asked.
function openThing(node, key, at = ""){
  if (node && node !== instNode){ instNode = node; inst = null; }
  thingKey = key;
  if (at) thingAt = at;
  // Its own address, and where it was opened from kept before it draws, so
  // its top header names that page on the first paint (Back).
  const was = location.hash;
  const to = `#/machines/installed/${encodeURIComponent(instNode || "")}/${encodeURIComponent(thingKey)}`;
  shellCame(was, to);
  openTab({kind: "thing", arg: "__thing", label: "Installed"});
  readMoved("installed");
  if (to !== was) shellPush(to, was);
  // Read afresh, as opening Installed is: a press is somebody asking now.
  loadInstalled();
}
let thingAt = "";    // a section to open on once drawn (configure)

function thingRow(){
  // (an address kept from before a pack's row said what it is names it
  // pack:NAME: the row of that name that comes as a pack)
  return (inst?.rows || []).find(r => `${r.kind}:${r.name}` === thingKey)
    || (inst?.rows || []).find(r => r.pack && `pack:${r.name}` === thingKey) || null;
}
function thingLabel(){ return thingRow()?.label || thingKey.split(":").slice(1).join(":") || "Installed"; }

// Each kind's sections: [key, title, the body for its row or ""]. A section
// with nothing to say is not drawn.
const THING_SECTS = {
  agent: [
    ["about", "What it is", r => instAboutLines(r)],
    ["signin", "Your sign-in", r => {
      const n = (nodesList || []).find(x => x.id === instNode), a = agentById(r.agent);
      return n && (r.installed || r.agent === agentFirst()?.id) && a?.provider ? signinBlock(n, r.agent) : "";
    }],
    ["yours", "Yours", r => { const a = agentById(r.agent); return r.installed && a ? agExtras(a) : ""; }],
  ],
  toolchain: [
    ["about", "What it is", r => instAboutLines(r)],
    ["configure", "Configure", r => instConfigLines(r)],
  ],
  pack: [
    ["about", "What it is", r => instAboutLines(r)],
    // A pack's coding agent whose pack says how it signs in is signed in
    // here as a shipped one is; one that does not signs in in
    // its own session's terminal, said here, where every agent's sign-in is
    // looked for.
    ["signin", "Your sign-in", r => {
      const a = r.kind === "agent" ? agentById(r.name) : null;
      const n = (nodesList || []).find(x => x.id === instNode);
      if (a && r.installed && a.signin && n) return signinBlock(n, a.id);
      return a && r.installed ? `<span class="sub">${esc(a.name)} signs in${a.provider ? ` with ${/^(?:[AEIOU]|x(?=[A-Z]))/.test(a.provider) ? "an" : "a"} ${esc(a.provider)} account` : ""} in its own terminal: start a ${esc(a.name)} session on a space on ${esc(inst?.name || "this node")} (Start agent on the space's card), open the link it shows, and paste the code it gives back into that terminal.</span>
        <span class="sub">A sign-in is this node's alone: each node you work on is signed in from a session there.</span>` : "";
    }],
    ["configure", "Configure", r => instConfigLines(r)],
  ],
  service: [
    ["about", "What it is", r => instServiceLines(r)],
    ["configure", "Configure", r => instConfigForm(r)],
  ],
};

function renderThingInto(i){
  const d = docSurface(i, "thing");
  if (!d) return;
  d.setBar("");
  // A page that came back without the thing it was for (the browser's kept
  // layout after a reload that did not land on its address) has nothing to
  // name: it is the Installed page then, where the row is.
  if (!thingKey){ d.list.innerHTML = ""; setTimeout(() => { if (!thingKey) openInstalledTab(); }, 0); return; }
  if (inst === null){
    drawHTML(d.list, skTpl(pageHead({title: GHOST, line: [{value: GHOST, label: ""}]}) + docSection("thing", "about", "What it is", "", skRows(3))));
    if (!readRev("installed") && !readBusy("installed")) loadInstalled();
    return;
  }
  const r = thingRow();
  if (inst.error || !r){
    patch(d.list, `<div class="field"><div class="notice ${inst.error ? "bad" : "warn"}">${esc(inst.error
      ? "could not read what is installed: " + inst.error
      : `${thingLabel()} is not installed on ${inst.name || "this node"} now: the Library installs it.`)}</div></div>`);
    return;
  }
  const may = inst.may || {};
  // Its version and an update as the row wears them, then where it stands.
  const pills = `${packVersionPill(r)}${packOutPill(r)}`;
  const head = pageHead({title: r.label, pills, line: [inst.name ? {text: `on ${inst.name}`} : null], actions: `<span class="irow" data-irow="${esc(thingKey)}" data-style="display:contents">${instState(r)}${instActs(r, may)}</span>`})
    // Its glyph or its own icon beside its name, as a Library entry's page
    // draws it (the two pressed pages one shape).
    .replace('<div class="name">', `<div class="name">${libIcon(r)}`);
  const bad = packJobErr(r, inst?.job), err = bad && `<div class="field">${bad}</div>`;
  // A thing that comes as a pack has a pack's sections, whatever it is: its
  // coding agent's sign-in is among them.
  const sects = (THING_SECTS[r.pack ? "pack" : r.kind] || THING_SECTS.toolchain).map(([k, title, body]) => {
    const html = body(r);
    return html ? docSection("thing", k, title, "", `<div class="field irow idetail" data-irow="${esc(thingKey)}">${html}</div>`, {open: true}) : "";
  }).join("");
  patch(d.list, `<div data-instnode="${esc(instNode)}" data-thing="${esc(thingKey)}">${head}${err}${sects}</div>`);
  wireInstalled(d.el);
  if (thingAt){
    // Opened as well as brought into view: on a phone one section stands
    // open at a time, and the one a door named was left folded.
    sectGoTo(d.el.querySelector(`details.sect[data-sect="${CSS.escape("thing:" + thingAt)}"]`), {smooth: false});
    thingAt = "";
  }
}
