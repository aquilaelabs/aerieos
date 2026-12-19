// The Kubernetes page, in the Containers group beside Containers and VMs:
// a place things run, as a node's Docker is. Each cluster is added once
// from a kubeconfig, its credential kept sealed on the controller and never
// shown again. Each cluster a section of its own that folds open (rows you
// open): its facts as its API last said, a table of its namespaces with the
// space that owns each and what runs there, as Containers lists every
// container with its space, and Test, Rename and Forget on its action bar.
// Add cluster is on the page's head, its form opening under the list, or the
// page itself while there is none; a node running k3s from the Library is a
// press of its own beside it. Its old address, #/machines/clusters, still
// opens it (openRoute).
//
// Chrome from docSurface; data from GET /api/clusters, read when the page
// opens and after each change.

"use strict";

let clustersData = null;         // {clusters: [...]}, or null before the first read
let clustersErr = "";
let clAdding = false;            // the Add form shown with clusters already kept
let clDraft = {name: "", text: ""};

function openClustersTab(){
  openTab({kind: "clusters", arg: "__clusters", label: "Kubernetes"});   // its kind's open reads the list
}

function loadClusters(){
  return reading("clusters", async () => {
    const j = await getJSON("/api/clusters");
    clustersErr = j.error || "";
    if (!j.error) clustersData = j;
  });
}

// A cluster's line on its heading: its version and nodes ready of all, or
// why its API did not answer the last time it was asked.
function clStatus(c){
  const f = c.facts || {};
  if (f.error) return "not answering";
  return f.version ? `${f.version} · ${f.ready} of ${f.nodes} ready` : "";
}

function clBody(c){
  const f = c.facts || {}, may = !!c.may;
  const ns = (f.namespaces || []).filter(n => !/^kube-/.test(n.name));
  const facts = factGrid([["API server", c.server], ["Signs in with", c.auth === "token" ? "a token" : "a client certificate"],
    ["Added", c.added_at ? `${ago(c.added_at)}${c.added_by ? ` by ${principalWords(c.added_by)}` : ""}` : ""],
    // What its nodes hold, and what is in use where it runs metrics-server.
    ["CPU", f.cpu ? `${f.cpu_used !== undefined ? `${f.cpu_used} of ` : ""}${f.cpu} core${f.cpu === 1 ? "" : "s"}${f.cpu_used !== undefined ? " in use" : ""}` : ""],
    ["Memory", f.mem ? `${f.mem_used !== undefined ? `${humanBytes(f.mem_used)} of ` : ""}${humanBytes(f.mem)}${f.mem_used !== undefined ? " in use" : ""}` : ""],
    ["Asked", f.at ? ago(f.at) : "never"]].filter(([, v]) => v), "clfacts");
  const nsList = ns.length ? `<div class="field"><label>Namespaces</label>${clNamespaces(ns)}</div>` : "";
  return `<div class="field">${facts}</div>
    ${f.error ? `<div class="field"><div class="notice warn">${esc(f.error)}</div></div>` : ""}
    ${c.insecure ? `<div class="field"><div class="hint warn">Its certificate is not checked: the kubeconfig says insecure-skip-tls-verify.</div></div>` : ""}
    ${nsList}
    ${may ? `<div class="field"><div class="actbar"><span class="sp"></span>
      <button type="button" data-clact="test" data-cl="${esc(c.id)}">Test</button>
      <button type="button" data-clact="rename" data-cl="${esc(c.id)}">Rename</button>
      <button type="button" class="caution" data-clact="forget" data-cl="${esc(c.id)}">Forget</button></div></div>` : ""}`;
}

// A cluster's namespaces as a table: each with the space that owns it, a
// link to that space's Kubernetes view, and what runs there with how much
// of it is ready. A credential that may not list workloads leaves those two
// cells empty rather than saying none.
const CL_NS_COLS = [{label: "Namespace"}, {label: "Space"}, {label: "Runs"}, {label: "Ready", w: "6rem", num: true}];
function clNamespaces(ns){
  const runs = n => (n.workloads || []).map(w => `${w.name}${w.desired !== 1 || w.ready !== 1 ? ` ${w.ready}/${w.desired}` : ""}`).join(", ");
  const ready = n => {
    const w = n.workloads || [];
    if (!w.length) return "";
    const up = w.filter(x => x.ready >= x.desired).length;
    return up === w.length ? `${up} of ${w.length}` : `<span class="pill warn">${up} of ${w.length}</span>`;
  };
  return tblWrap(CL_NS_COLS, ns.map(n => `<div class="row">${tblLine(CL_NS_COLS, [
    esc(n.name),
    n.space ? (state?.projects || []).some(p => p.name === n.space)
      ? `<a href="#/spaces/${esc(encodeURIComponent(n.space))}/kubernetes" class="pagelink">${esc(projLabel(n.space))}</a>` : esc(projLabel(n.space))
      : `<span class="dim">none here</span>`,
    Array.isArray(n.workloads) ? (n.workloads.length ? esc(runs(n)) : `<span class="dim">nothing</span>`) : "",
    ready(n)])}</div>`).join(""), "clns");
}

function clAddBody(canCancel){
  return `<div class="field"><div class="hint">A kubeconfig with a token or a client certificate; its current context is the cluster added. One that signs in through a cloud CLI is refused, and says what to give instead.</div></div>
    <div class="field">${formBox({
      fields: [
        formField("clName", "Name", `<input id="clName" type="text" autocomplete="off" spellcheck="false" value="${esc(clDraft.name)}" placeholder="production">`,
          {help: "what this cluster is called here, as spaces and the bell name it"}),
        formField("clText", "Kubeconfig", `<textarea id="clText" rows="8" spellcheck="false" autocomplete="off" placeholder="apiVersion: v1&#10;kind: Config&#10;...">${esc(clDraft.text)}</textarea>`,
          {help: "pasted, or read from its file; kept sealed on the controller and never shown again", wide: true}),
      ],
      foot: [`<input type="file" id="clFile" hidden accept=".yaml,.yml,.json,.conf,.config,text/plain">`,
        `<button type="button" id="clPick">Read its file</button>`,
        canCancel ? `<button type="button" class="stop" id="clCancel">Cancel</button>` : "",
        `<button type="button" class="primary" id="clAdd"${clDraft.name.trim() && clDraft.text.trim() ? "" : " disabled"}>Add cluster</button>`],
    })}</div>`;
}

function renderClustersInto(i){
  const d = docSurface(i, "clusters");
  if (!d) return;
  d.setBar("");
  if (clustersData === null){
    drawHTML(d.list, clustersErr ? `<div class="field"><div class="notice bad">${esc(clustersErr)}</div></div>`
      : skTpl(pageHead({title: "Kubernetes", line: [{value: GHOST, label: ""}]}) + docSection("clusters", "add", "Add cluster", "", skRows(2))));
    if (!clustersErr && !readBusy("clusters")) loadClusters();
    return;
  }
  const rows = clustersData.clusters || [], may = !!clustersData.may_add;
  const down = rows.filter(c => c.facts?.error).length;
  // A node running k3s from the Library is one press away (k3s.py).
  const k3s = (clustersData.k3s || []).map(k => `<button type="button" data-clk3s="${esc(k.node)}" data-clk3sname="${esc(k.name)}">Add k3s on ${esc(k.name)}</button>`).join("");
  // Add cluster on the head's action row once one is kept, as Schedules,
  // Users and Roles have theirs: it stood alone at the list's foot.
  const head = pageHead({title: "Kubernetes", line: [{text: rows.length ? `${rows.length} cluster${rows.length === 1 ? "" : "s"}` : "none yet"},
    down ? {text: `${down} not answering`, tone: "warn"} : null],
    actions: may && rows.length && !clAdding ? `${k3s}<button type="button" id="clAddOpen">Add cluster</button>` : ""});
  const items = rows.map(c => docSection("clusters", `c:${c.id}`, c.name, clStatus(c), clBody(c),
    {item: true, cls: c.facts?.error ? "warn" : "", open: false})).join("");
  const add = !may ? (rows.length ? "" : `<div class="empty">No cluster is kept yet. Adding one is Clusters Write on every cluster.</div>`)
    : !rows.length || clAdding ? docSection("clusters", "add", "Add cluster", "",
        (k3s ? `<div class="field"><div class="actbar"><span class="state">k3s runs on ${esc((clustersData.k3s || []).map(k => k.name).join(", "))}.</span><span class="sp"></span>${k3s}</div></div>` : "")
        + clAddBody(rows.length > 0))
    : "";
  patch(d.list, head + items + add);
  wireSections(d.el);
  wireClusters(d.el);
}

function wireClusters(root){
  const name = root.querySelector("#clName"), text = root.querySelector("#clText"), add = root.querySelector("#clAdd");
  const wake = () => { if (add) add.disabled = !(clDraft.name.trim() && clDraft.text.trim()); };
  if (name) name.oninput = () => { clDraft.name = name.value; wake(); };
  if (text) text.oninput = () => { clDraft.text = text.value; wake(); };
  const file = root.querySelector("#clFile"), pick = root.querySelector("#clPick");
  if (pick && file) pick.onclick = () => file.click();
  if (file) file.onchange = async () => {
    const f = file.files?.[0];
    if (!f) return;
    if (f.size > 65536) return notify("that file is larger than a kubeconfig is", true);
    clDraft.text = await f.text();
    if (text) text.value = clDraft.text;
    wake();
  };
  const open = root.querySelector("#clAddOpen");
  if (open) open.onclick = () => { clAdding = true; readMoved("clusters"); drawPanes(); };
  const cancel = root.querySelector("#clCancel");
  if (cancel) cancel.onclick = () => { clAdding = false; clDraft = {name: "", text: ""}; readMoved("clusters"); drawPanes(); };
  if (add) add.onclick = async () => {
    busy(add, "Asking the cluster");
    const j = await postJSON("/api/clusters", {action: "add", name: clDraft.name.trim(), kubeconfig: clDraft.text});
    // Drawn again from the draft: the press given back as its markup was
    // drawn, before anything was typed, would come back dead.
    if (j.error){ notify(j.error, true); if (add.isConnected) unbusy(add, "Add cluster"); readMoved("clusters"); drawPanes(); return; }
    notify(`${j.cluster.name} added: ${clStatus(j.cluster)}`);
    clAdding = false; clDraft = {name: "", text: ""};
    await loadClusters();
  };
  root.querySelectorAll("[data-clk3s]").forEach(b => b.onclick = async () => {
    const name = await askText(`Add k3s on ${b.dataset.clk3sname}`, {verb: "Add", value: `${b.dataset.clk3sname} k3s`, label: "its name here"});
    if (!name) return;
    busy(b, "Asking the cluster");
    const j = await postJSON("/api/clusters", {action: "from-k3s", node: b.dataset.clk3s, name});
    if (j.error){ notify(j.error, true); if (b.isConnected) unbusy(b, `Add k3s on ${b.dataset.clk3sname}`); return; }
    notify(`${j.cluster.name} added: ${clStatus(j.cluster)}`);
    await loadClusters();
  });
  root.querySelectorAll("[data-clact]").forEach(b => b.onclick = async () => {
    const id = b.dataset.cl, c = (clustersData?.clusters || []).find(x => x.id === id);
    if (!c) return;
    const act = b.dataset.clact;
    if (act === "forget"){
      const sp = c.spaces || [];
      if (!await askYes(`Forget ${c.name}? Its credential leaves this controller${sp.length ? `, and ${sp.join(", ")} deploy${sp.length === 1 ? "s" : ""} to it no more` : ""}. Nothing on the cluster changes.`)) return;
    }
    let body = {action: act, id};
    if (act === "rename"){
      const to = await askText(`Rename ${c.name}`, {verb: "Rename", value: c.name, label: "its name here"});
      if (!to || to === c.name) return;
      body.name = to;
    }
    busy(b, act === "test" ? "Asking" : act === "forget" ? "Forgetting" : "Renaming");
    const j = await postJSON("/api/clusters", body);
    if (j.error) notify(`${c.name}: ${j.error}`, true);
    else notify(act === "test" ? `${c.name}: ${clStatus(j.cluster)}` : act === "forget" ? `${c.name} forgotten` : "renamed");
    await loadClusters();
  });
}
