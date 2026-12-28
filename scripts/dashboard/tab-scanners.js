// The Scanners page: AerieOS's own static
// analysis scanners (Semgrep, Trivy, mobsfscan) deployed to each node that
// holds projects and run there on one schedule. Every node at once rather
// than one picked in the bar: the question here is whether every project
// is covered, which one node's view cannot answer. Each node is a section
// with its state (not deployed, deployed with its versions, behind), the
// projects it scans, its last run with its log, and Deploy, Update, Run now
// or Remove; the schedule is a section of its own (off, or a timetable in
// words with Run now on every node); the projects no scanner covers close
// the page, each with why. The SARIF a run sends up lands on the Analysis
// page as a host scanner's report did.
//
// Chrome from docSurface; the hard rules are uniform.mjs's. Data from
// /api/scanners, read when the page opens, after each press and on the
// jobs revision while a run or a deploy is going.

"use strict";

let scannersData = null;          // {nodes, schedule, latest, uncovered}, or null before the first read
let scannersErr = "";
let scannersStaged = null;        // {cron, custom} picked or typed and not saved yet, or null

function openScannersTab(){
  openTab({kind: "scanners", arg: "__scanners", label: "Scanners"});
}

function loadScanners(){
  return reading("scanners", async () => {
    const j = await getJSON("/api/scanners");
    scannersErr = j.error || "";
    if (!j.error) scannersData = j;
  });
}

async function scannersAct(body, {queued = false} = {}){
  const j = await postJSON("/api/scanners", body);
  if (j.error) notify(j.error, true);
  else if (j.note) notify(j.note, true);
  else if (body.action === "deploy") notify("deploying the scanners: the pull is a job on the Jobs page");
  else if (body.action === "deploy-all") notify(`deploying on ${Object.keys(j.nodes || {}).length} node${Object.keys(j.nodes || {}).length === 1 ? "" : "s"}`);
  else if (body.action === "update") notify(queued ? queuedSaid("updating the scanners", "their deploy")
                                                       : "updating the scanners: the pull is a job on the Jobs page");
  else if (body.action === "run"){
    const errs = Object.values(j.nodes || {}).filter(x => x.error).map(x => x.error);
    notify(errs.length ? errs.join("; ") : "scanning: each node's run is a job on the Jobs page", errs.length > 0);
  }
  else if (body.action === "check") notify("the newest versions were read");
  // The reports that node sent are forgotten with it, so what this page
  // holds of them is read again where it is next shown.
  else if (body.action === "remove") findings = null;
  await loadScanners();
  return j;
}

// Whether a node's deploy or scan is still going, as last read: what the
// jobs revision re-reads the page for (page-boot.js).
const SCAN_GOING = ["queued", "assigned", "running"];
function scannersGoing(){
  return (scannersData?.nodes || []).some(n => SCAN_GOING.includes(n.deploy_state) || SCAN_GOING.includes(n.last?.state));
}

const SCAN_WHEN = [["0 4 * * *", "Daily, at 4:00"], ["0 4 * * 0", "Weekly, Sundays at 4:00"], ["0 4 1 * *", "Monthly, on the 1st at 4:00"]];
const SCAN_NAMES = {semgrep: "Semgrep", trivy: "Trivy", mobsfscan: "mobsfscan"};
const SCAN_STATE = {queued: ["", "queued"], assigned: ["", "starting"], running: ["", "running"], succeeded: ["ok", "done"],
                    failed: ["bad", "failed"], canceled: ["", "stopped"]};

function scannersVersions(v){
  return Object.keys(SCAN_NAMES).map(k => `${SCAN_NAMES[k]} ${v?.[k] || "?"}`).join(", ");
}

function scannersLastRun(n){
  const last = n.last || {};
  if (!last.at) return "never run";
  const st = SCAN_STATE[last.state] || ["", last.state || ""];
  return last.error ? `<span class="pill bad">not run</span> ${esc(last.error)}`
    : `<span class="pill ${st[0]}">${esc(st[1])}</span> ${esc(ago(last.at))}${last.late ? `, ${esc(last.late)}` : ""}${
        last.projects?.length ? ` over ${last.projects.length} space${last.projects.length === 1 ? "" : "s"}` : ""}${
        last.job ? ` <a href="#" data-scanlog="${esc(last.job)}">its log</a>` : ""}`;
}

// A node read without Configure Write there: said under what it reads,
// and nothing that changes it drawn (its section is .svcro).
const scannersRo = (ro, body, why = SVC_RO) => ro ? `${body}<div class="field"><div class="hint">${esc(why)}</div></div>` : body;

function scannersNodeSection(n){
  const key = `node-${n.node}`;
  const ro = n.may === "read";
  const projects = (n.projects || []).length;
  if (n.host_only) return docSection("scanners", key, n.name, "hosts containers only",
    `<div class="field"><div class="hint">This node hosts containers only and holds no space, so there is nothing here to scan.</div></div>`);
  if (!n.deployed){
    return docSection("scanners", key, n.name, "not deployed", scannersRo(ro,
      `<div class="field"><div class="hint">${projects ? `${projects} space${projects === 1 ? "" : "s"} here ${projects === 1 ? "is" : "are"} not scanned until the scanners are deployed.` : "No space is bound to this node; one bound later is scanned here once the scanners are deployed."}</div></div>
       <div class="field"><div class="actbar"><span class="sp"></span><button type="button" class="primary" data-scandeploy="${esc(n.node)}">Deploy</button></div></div>`),
      {sectCls: ro ? "svcro" : ""});
  }
  const behind = Object.keys(n.behind || {});
  const dep = n.deploy_state && !["succeeded", "failed", "canceled"].includes(n.deploy_state) ? "deploying" : "";
  const status = dep ? "deploying" : behind.length ? "update out" : "deployed";
  const facts = [["Runs", scannersVersions(n.versions)], ["Scans", projects ? (n.projects || []).join(", ") : "nothing yet: no space is bound here"],
                 ["Last run", scannersLastRun(n), {html: true}],
                 ["Reports", Object.keys(n.reports || {}).length ? Object.entries(n.reports).map(([k, r]) => `${SCAN_NAMES[k] || k} ${ago(r.at)}`).join(", ") : "none sent yet"]];
  const news = behind.length ? `${behind.map(k => `${SCAN_NAMES[k] || k} ${n.behind[k]}`).join(", ")} ${behind.length === 1 ? "is" : "are"} out: Update pins ${behind.length === 1 ? "it" : "them"} and pulls.` : "";
  // A run still going holds Run now (scanners.run_now skips the node), so
  // it is dead until that run ends and the row says why (the operator, 22
  // Nov); Update queues behind a deploy and stays live.
  const going = ["queued", "assigned", "running"].includes(n.last?.state);
  return docSection("scanners", key, n.name, status, scannersRo(ro,
    `${factGrid(facts)}
     ${news ? `<div class="field"><div class="hint warn">${esc(news)}</div></div>` : ""}
     ${going ? `<div class="field"><div class="hint scanwait">Run now waits for this run to end.</div></div>` : ""}
     <div class="field"><div class="actbar"><span class="sp"></span>
       <button type="button" data-scanrun="${esc(n.node)}"${projects && !going ? "" : " disabled"}>Run now</button>
       ${behind.length ? `<button type="button" class="primary" data-scanupdate="${esc(n.node)}">Update</button>` : ""}
       <button type="button" class="danger" data-scanremove="${esc(n.node)}">Remove</button></div></div>`),
    {cls: behind.length ? "warn" : "", sectCls: ro ? "svcro" : ""});
}

// The timetable is every node's, so its controls are Configure Write's on
// every node (may_all); a reader reads it with them dead. A pick of When
// or a Custom line typed stages, and Save writes it (the settings rule);
// Turn on and Turn off are presses.
function scannersScheduleSection(s, deployed, ro = false){
  const st = scannersStaged;
  const custom = st ? st.custom : !SCAN_WHEN.some(([c]) => c === s.cron);
  const cron = st ? st.cron : s.cron;
  const staged = scannersEdited(s);
  const dead = ro ? " disabled" : "";
  return docSection("scanners", "schedule", "Schedule", s.on ? s.words : "off", scannersRo(ro,
    `<div class="field"><div class="hint">One timetable for every node's scanners; each run is a job on its node, one at a time there, and a run missed while the controller was down runs once when it is back.</div></div>
     ${formBox({fields: [
       formField("scanWhen", "When", `<select id="scanWhen"${dead}>${optionList([...SCAN_WHEN, ["", "Custom"]], custom ? "" : s.cron)}</select>`),
       formField("scanCron", "Timetable", `<input id="scanCron" type="text" value="${esc(cron)}" spellcheck="false" autocomplete="off" placeholder="0 4 * * 0"${dead}>`,
         {help: "cron's five fields: minute, hour, day of the month, month, weekday", hidden: !custom, attrs: `id="scanCronF"`})],
       state: `<span class="state">${staged ? "unsaved" : [
       s.on && s.next_at ? `next ${esc(fmtTime(s.next_at * 1000, {weekday: "short", hour: "numeric", minute: "2-digit"}))}` : "",
       // On the bar's status line, in its voice, where it stood alone at body size.
       s.last?.at ? `last run ${esc(ago(s.last.at))}${s.last.by ? ` by ${esc(s.last.by)}` : ""}` : ""].filter(Boolean).join(" · ")}</span>`,
       foot: [`<button type="button" data-scanrunall${deployed ? "" : " disabled"}>Run now on every node</button>`,
         `<button type="button" class="${s.on ? "" : "primary"}" data-scanon="${s.on ? "0" : "1"}">${s.on ? "Turn off" : "Turn on"}</button>`,
         ...saveVerbs({save: "data-scansave", revert: "data-scanrevert", dead: ro || !staged})]})}`,
    "read only: the timetable is Configure Write's on every node"), {sectCls: ro ? "svcro" : ""});
}

// Whether a timetable is staged that is not the one saved.
function scannersEdited(s){
  return !!scannersStaged && scannersStaged.cron.trim() !== (s?.cron || "");
}

function scannersUncovered(rows){
  if (!rows.length) return docSection("scanners", "uncovered", "Not covered", "every space is", `<div class="field"><div class="sub">Every space is scanned on its node.</div></div>`);
  const cols = [{label: "Space"}, {label: "Why"}];
  return docSection("scanners", "uncovered", "Not covered", String(rows.length),
    tblWrap(cols, rows.map(r => `<div class="row">${tblLine(cols, [esc(r.project), esc(r.why)])}</div>`).join(""), "scanuncovered"));
}

// The page's buttons, on its head (never a row of
// their own over a gap).
function scannersActs(d){
  if (d && d.may_all === false) return "";
  const undeployed = d ? (d.nodes || []).filter(n => !n.deployed && !n.host_only && (n.projects || []).length).length : 0;
  return undeployed ? `<button type="button" class="primary" data-scandeployall>Deploy on ${undeployed === 1 ? "the node" : `${undeployed} nodes`}</button>` : "";
}

function renderScannersInto(i){
  const d = docSurface(i, "scanners");
  if (!d) return;
  if (scannersData === null){
    d.setBar("");
    drawHTML(d.list, scannersErr ? `<div class="hint bad">${esc(scannersErr)}</div>`
      : skTpl(pageHead({line: [{value: GHOST, label: "nodes scanning"}], actions: scannersActs(null)})
        + docSection("scanners", "schedule", "Schedule", "", `<div class="field">${skRows(2)}</div>`)
        // A node's section before its name is read: a word, since a
        // section's title is words and the ghost is a fact's value.
        + docSection("scanners", "node-", "Nodes", "", `<div class="field">${skRows(3)}</div>`)
        + docSection("scanners", "uncovered", "Not covered", "", `<div class="field">${skRows(1)}</div>`)));
    if (!scannersErr) loadScanners();
    return;
  }
  const data = scannersData;
  const lt = data.latest || {};
  d.setBar("");
  const deployed = (data.nodes || []).some(n => n.deployed);
  // One line: how many nodes scan; the versions this AerieOS names
  // at the foot, under the nodes that run them.
  const names = scannersVersions(lt.versions);
  patch(d.list, pageHead({line: [(n => ({value: n, label: n === 1 ? "node scanning" : "nodes scanning"}))((data.nodes || []).filter(x => x.deployed).length)], actions: scannersActs(data)})
    // With no node there is nothing to time and nothing to cover: the one
    // sentence that says so stands alone, where a timetable with a dead Run
    // now, a Turn on with nothing to run on and "every space is covered"
    // stood around it.
    + ((data.nodes || []).length
      ? scannersScheduleSection(data.schedule || {}, deployed, data.may_all === false)
        + (data.nodes || []).map(scannersNodeSection).join("")
        + scannersUncovered(data.uncovered || [])
      : noNodeYet("the scanners run on a node"))
    + (names ? `<div class="field"><div class="hint">This AerieOS names ${esc(names)}.</div></div>` : ""));
  wireScannersTab(d.el);
}

function wireScannersTab(root){
  wireSections(root);
  const act = (sel, fn) => root.querySelectorAll(sel).forEach(b => b.onclick = async () => { busyFor(b); await fn(b); });
  act("[data-scandeploy]", b => scannersAct({action: "deploy", node: b.dataset.scandeploy}));
  act("[data-scandeployall]", () => scannersAct({action: "deploy-all"}));
  // Behind a deploy still going on that node it is queued (one compose job
  // at a time on the scanners' container), and said so.
  // Update opens the dialog every update opens (page-update.js), then is
  // the press it was.
  root.querySelectorAll("[data-scanupdate]").forEach(b => b.onclick = async () => {
    const n = (scannersData?.nodes || []).find(x => x.node === b.dataset.scanupdate);
    const out = Object.keys(n?.behind || {}).map(k => `${SCAN_NAMES[k] || k} ${n.behind[k]}`);
    if (!await updateAsk(b.dataset.scanupdate, {label: "the scanners"}, () => ({from: "", to: out.join(", "),
          interrupts: {sessions: 0, says: "Nothing is interrupted: the newer images are pulled, and the next scan runs them."},
          changes: [], more: false, link: ""}))) return;
    busyFor(b);
    const queued = !!n?.deploy_state && !["succeeded", "failed", "canceled"].includes(n.deploy_state);
    await scannersAct({action: "update", node: b.dataset.scanupdate}, {queued});
  });
  act("[data-scanrun]", b => scannersAct({action: "run", node: b.dataset.scanrun}));
  act("[data-scanrunall]", () => scannersAct({action: "run"}));
  // Turn on and Turn off flip on the press: the
  // section's head and its button say it at once, and a refusal flips them
  // back saying why.
  root.querySelectorAll("[data-scanon]").forEach(b => b.onclick = async () => {
    const on = b.dataset.scanon === "1", s = scannersData?.schedule;
    const redraw = () => { readMoved("scanners"); drawPanes(); };
    await drawNow(() => {
      if (!s) return null;
      const was = s.on;
      s.on = on; redraw();
      return () => { s.on = was; redraw(); };
    }, () => postJSON("/api/scanners", {action: "schedule", on}));
    await loadScanners();
  });
  const redraw = () => { readMoved("scanners"); drawPanes(); };
  act("[data-scansave]", async () => {
    // What was saved is let go once it is written; a pick made while it
    // went is kept, staged.
    const sent = scannersStaged;
    const j = await scannersAct({action: "schedule", cron: sent?.cron ?? root.querySelector("#scanCron")?.value ?? ""});
    if (!j.error && scannersStaged === sent){ scannersStaged = null; redraw(); }
  });
  // Revert puts the fields back as saved: a select the person picked in
  // keeps its pick across a redraw, so its value is set here.
  root.querySelectorAll("[data-scanrevert]").forEach(b => b.onclick = () => {
    scannersStaged = null;
    const s = scannersData?.schedule || {}, w = root.querySelector("#scanWhen"), c = root.querySelector("#scanCron");
    if (w) w.value = SCAN_WHEN.some(([k]) => k === s.cron) ? s.cron : "";
    if (c) c.value = s.cron || "";
    redraw();
  });
  root.querySelectorAll("[data-scanremove]").forEach(b => b.onclick = async () => {
    const n = (scannersData?.nodes || []).find(x => x.node === b.dataset.scanremove);
    if (!await askYes(`Remove the scanners from ${n?.name || "this node"}? Its images and caches go, and the reports it sent are forgotten.`, {verb: "Remove", danger: true})) return;
    busy(b, "Removing");
    await scannersAct({action: "remove", node: b.dataset.scanremove});
  });
  // A pick stages; Custom opens the line on the timetable as it stands.
  const when = root.querySelector("#scanWhen");
  if (when) when.onchange = () => {
    scannersStaged = when.value ? {cron: when.value, custom: false}
      : {cron: root.querySelector("#scanCron")?.value || scannersData?.schedule?.cron || "0 4 * * 0", custom: true};
    redraw();
  };
  // Typing stages too, its Save and Revert woken in place so the field
  // keeps its caret.
  const cron = root.querySelector("#scanCron");
  if (cron) cron.oninput = () => {
    scannersStaged = {cron: cron.value, custom: true};
    const dead = !scannersEdited(scannersData?.schedule);
    root.querySelectorAll("[data-scansave],[data-scanrevert]").forEach(b => { b.disabled = dead; });
  };
  root.querySelectorAll("[data-scanlog]").forEach(a => a.onclick = e => { e.preventDefault(); openJob(a.dataset.scanlog); });
}
