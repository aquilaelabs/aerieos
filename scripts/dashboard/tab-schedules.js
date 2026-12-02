// The Schedules page: an administrator's own cron. Each schedule a row: its name, whether it is on, its
// timetable said in words, the node it runs on and as whom, its last run
// (its state, when, and its log on the Jobs page) and its next; Run now,
// Edit, Turn on or off, and Remove behind its More. New schedule in the
// bar opens the same dialog a row's Edit does. The static analysis scan, once
// built in: off until turned on, which asks for its node and its paths.
// A space's own schedules (one of its named actions, asked for by its agents
// with aerie schedule) are a section of their own under these, each row
// saying its space: run, turned on or off and removed here, never edited,
// since what one does is its space's to say.
//
// Chrome from docSurface; the hard rules are uniform.mjs's. Data from
// /api/schedules, read when the page opens, after every press and on the
// jobs revision, since a run is a job.

"use strict";

let schedData = null;            // the last answer, or null before the first
let schedErr = "";
let schedDraft = {};             // what the open dialog holds

function openSchedulesTab(){
  openTab({kind: "schedules", arg: "__schedules", label: "Schedules"});
}

function loadSchedules(){
  return readKept("schedules", "/api/schedules", {
    err: said => { schedErr = said; },
    keep: () => { schedData = schedData || {schedules: [], nodes: [], may: false}; },
    land: j => { schedData = j.error ? {schedules: [], nodes: [], may: false} : j; },
  });
}

// A schedule's action: a refusal said, the answer back.
function postSchedule(body){ return poster("/api/schedules")(body); }

// When a run was or will be, as a person reads it: a weekday and a time,
// the date where it is not this week, in their zone (fmtTime).
function schedWhen(s){
  if (!s) return "";
  const soon = Math.abs(s * 1000 - Date.now()) < 6 * 86400000;
  return fmtTime(s * 1000, soon ? {weekday: "short", hour: "numeric", minute: "2-digit"}
                                : {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"});
}

const SCHED_STATE = {succeeded: ["ok", "succeeded"], failed: ["bad", "failed"], canceled: ["warn", "canceled"],
                     running: ["live", "running"], queued: ["", "waiting"], assigned: ["", "waiting"]};

// `own` is a space's own view of its row, where naming the space says nothing.
function schedRow(s, may, own = false){
  const n = (schedData?.nodes || []).find(x => x.id === s.node);
  const last = s.last || {}, st = SCHED_STATE[last.state] || ["", last.state || ""];
  const where = s.space && own ? (s.node_name ? `on ${s.node_name}` : "on its environment's cluster")
    : s.space ? `in ${s.space_name || s.project || "its space"}${s.node_name ? `, on ${s.node_name}` : ""}`
    : !s.node ? "nowhere picked yet" : !n ? "on a node no longer enrolled"
    : n.controller ? "on the controller" : `on ${n.name}${s.as === "root" ? " as root" : ""}`;
  const lastSaid = last.error ? `<span class="pill bad">not run</span> ${esc(last.error)}`
    : last.job ? `<span class="pill ${st[0]}">${esc(st[1])}</span> ${esc(ago(last.at))}${last.late ? `, late: it was due ${esc(last.late)}` : ""}
        <a href="#" data-schedlog="${esc(last.job)}">its log</a>` : "never run";
  const acts = !may ? "" : `<span class="actbar">
      <button type="button" data-schedrun="${esc(s.id)}"${s.node || s.space ? "" : " disabled"} title="${s.node || s.space ? "run it now, once" : "pick its node first"}">Run now</button>
      ${s.space ? "" : `<button type="button" data-schededit="${esc(s.id)}">Edit</button>`}
      <button type="button" data-schedon="${esc(s.id)}" data-on="${s.on ? "0" : "1"}">${s.on ? "Turn off" : "Turn on"}</button>
      ${s.builtin ? "" : actMore([`<button type="button" class="danger" data-schedrm="${esc(s.id)}">Remove</button>`], true)}</span>`;
  return `<div class="row schedrow" data-sched="${esc(s.id)}">
      <div class="grow">
        <div class="top"><b>${esc(s.name || "")}</b> <span class="pill${s.on ? " ok" : ""}">${s.on ? "on" : "off"}</span>${
          s.builtin ? ` <span class="pill">built in</span>` : ""}${s.space ? ` <span class="pill">set by an agent</span>` : ""}</div>
        ${factGrid([["When", s.words || ""], ...(s.does ? [["Does", s.does]] : []), ["Where", where], ["Last run", lastSaid, {html: true}],
                    ["Next run", s.on && s.next_at ? schedWhen(s.next_at) : ""],
                    ...(s.space ? [["Allowed by", s.allowed_by || "nobody: its space's settings let its agents set it"]] : [])], "schedfacts")}
      </div>${acts}
    </div>`;
}

// When a schedule runs, as User Scripts says it: a pick of the usual ones,
// and cron's five fields under Custom for anything else.
const SCHED_WHEN = [["0 * * * *", "Hourly"], ["0 4 * * *", "Daily, at 4:00"], ["0 4 * * 0", "Weekly, Sundays at 4:00"],
                    ["0 4 1 * *", "Monthly, on the 1st at 4:00"]];

// The dialog a schedule is added or changed with (the a-dialog layout,
// as few fields as it can have): its name, when, where it
// runs, and its script; the scan's paths in place of a script. A run is
// stopped after a day, which is not asked.
function schedForm(s){
  const v = k => esc(String(schedDraft[k] ?? s?.[k] ?? ""));
  const nodes = (schedData.nodes || []);
  const cron = schedDraft.cron ?? s?.cron ?? SCHED_WHEN[1][0];
  const custom = schedDraft.custom ?? !SCHED_WHEN.some(([c]) => c === cron);
  // One form over the dialog's own foot; Runs as is a cell of its
  // own, drawn again when the node changes, and not drawn where there is
  // nothing to ask.
  const as = s?.system ? "" : schedAs(s);
  return `<div class="field" data-schedform="${esc(s?.id || "new")}">${formBox({fields: [
      formField("schName", "Name", `<input id="schName" data-schedf="name" type="text" value="${v("name")}" autocomplete="off">`, {wide: true}),
      formField("schWhen", "When", `<select id="schWhen">${optionList([...SCHED_WHEN, ["", "Custom"]], custom ? "" : cron)}</select>`),
      formField("schNode", "Runs on", `<select id="schNode" data-schedf="node">${s?.node || schedDraft.node ? "" : `<option value="">pick where</option>`}${
          optionList(nodes.map(n => [n.id, n.name]), schedDraft.node ?? s?.node)}</select>`),
      formField("schCron", "Timetable", `<input id="schCron" data-schedf="cron" type="text" value="${esc(cron)}" spellcheck="false" autocomplete="off" placeholder="0 4 * * 0">
        <div class="hint" id="schCronSaid">${esc(s?.words || "0 4 * * 0 is Sundays at 4:00")}</div>`,
        {wide: true, hidden: !custom, attrs: `id="schCronF"`,
         help: `cron's five fields: minute, hour, day of the month, month, weekday, on this controller's clock (${state?.clock_tz || "UTC"}); the times shown are in your own zone`}),
      ...(s?.system ? [formField("schDoes", "Does", `<div class="hint" id="schDoes">${esc(s.does || s.system.apply)}: one of the machine's own jobs, made on the Storage page, which is where its keep count is set.</div>`, {wide: true})]
        : [`<div class="fcell fwide" id="schAsRow"${as ? "" : " hidden"}>${as}</div>`,
           formField("schScript", "Script", `<textarea id="schScript" data-schedf="script" rows="8" spellcheck="false">${v("script")}</textarea>`,
             {wide: true, hint: "Run by bash where it runs: on the controller, as the controller's account, with all it holds; on a node, as its jobs account. Its output is the job's log on the Jobs page."})])]})}
    </div>`;
}

// As whom it runs on a node AerieOS provisioned as a sandbox, the one
// place root is AerieOS's to use (as aerie root run's): asked only there.
// Anywhere else it is the jobs account, with nothing to ask,
// and a schedule saved as root elsewhere says why it will not run.
function schedAs(s){
  const nid = schedDraft.node ?? s?.node ?? "", n = (schedData.nodes || []).find(x => x.id === nid);
  const as = schedDraft.as ?? s?.as ?? "job";
  if (n?.sandbox) return `${lbl("schAs", "Runs as", "root is offered only on a node AerieOS set up as a sandbox; anywhere else a schedule runs as the jobs account")}
    <select id="schAs" data-schedf="as">${optionList([["job", "the node's jobs account"], ["root", "root"]], as)}</select>`;
  return s?.as === "root" && n ? `<div class="hint warn">Saved to run as root, which ${esc(n.name)} does not allow: it is not an AerieOS sandbox. Saved again, it runs as the jobs account.</div>` : "";
}

// Open the dialog on a schedule, or on a new one.
function openSchedForm(s){
  let m = document.getElementById("schedmodal");
  if (!m){
    m = document.createElement("div");
    m.id = "schedmodal"; m.className = "modal"; m.hidden = true;
    m.setAttribute("role", "dialog"); m.setAttribute("aria-modal", "true"); m.setAttribute("aria-labelledby", "schT");
    document.body.appendChild(m);
    armModal(m);
  }
  // A new one runs on the controller, daily, unless picked otherwise.
  schedDraft = s ? {} : {as: "job", node: (schedData.nodes || []).find(n => n.controller)?.id || "", cron: SCHED_WHEN[1][0]};
  // One saved as root where root is not AerieOS's is saved as the jobs
  // account: the note under Runs on says so.
  const at = (schedData.nodes || []).find(n => n.id === s?.node);
  if (s?.as === "root" && at && !at.sandbox) schedDraft.as = "job";
  drawHTML(m, `<div class="box"><h3 id="schT">${s ? esc(s.name || "Schedule") : "New schedule"}</h3>
    ${schedForm(s)}
    ${dlgFoot(`<button type="button" data-schedcancel>Cancel</button>`,
              `<button type="button" class="primary" data-schedsave="${esc(s?.id || "")}">${s ? "Save" : "Add"}</button>`,
              `<span class="state" id="schSay"></span>`)}</div>`);
  wireSchedForm(m, s);
  m.hidden = false;
  m.onclick = e => { if (e.target === m) closeSchedForm(); };
}

function closeSchedForm(){
  const m = document.getElementById("schedmodal");
  schedDraft = {};
  if (m) m.hidden = true;
}

function wireSchedForm(m, s){
  m.querySelector("[data-schedcancel]").onclick = closeSchedForm;
  // The timetable says what it means as it is typed, and Runs as follows
  // the node picked.
  const wireField = f => f.oninput = f.onchange = () => {
    schedDraft[f.dataset.schedf] = f.value;
    if (f.dataset.schedf === "cron"){
      const said = m.querySelector("#schCronSaid");
      if (said) said.textContent = f.value.trim().split(/\s+/).length === 5 ? "said in words once saved" : "cron's five fields: minute hour day month weekday";
    }
    if (f.dataset.schedf === "node"){
      const row = m.querySelector("#schAsRow"), n = (schedData.nodes || []).find(x => x.id === f.value);
      // Off a sandbox, the jobs account: root is not this node's to give.
      if (!n?.sandbox && (schedDraft.as ?? s?.as) === "root") schedDraft.as = "job";
      if (!row) return;             // a system schedule has no Runs as
      const html = schedAs(s);
      row.hidden = !html;
      drawHTML(row, html);
      const as = row.querySelector("[data-schedf]");
      if (as) wireField(as);
    }
  };
  m.querySelectorAll("[data-schedf]").forEach(wireField);
  // A pick of When is its cron; Custom shows the five fields to type.
  const when = m.querySelector("#schWhen"), cronF = m.querySelector("#schCronF");
  when.onchange = () => {
    schedDraft.custom = !when.value;
    if (when.value){ schedDraft.cron = when.value; m.querySelector("#schCron").value = when.value; }
    slideShow(cronF, !when.value);
    if (!when.value) m.querySelector("#schCron").focus();
  };
  m.querySelector("[data-schedsave]").onclick = async e => {
    const b = e.currentTarget, id = b.dataset.schedsave, body = {action: "save", ...(id ? {id} : {})};
    for (const k of ["name", "cron", "node", "as", "script"]) if (k in schedDraft) body[k] = schedDraft[k];
    if (schedDraft.env) body.env = schedDraft.env;
    busy(b, id ? "Saving" : "Adding");
    const j = await postSchedule(body);
    unbusy(b, id ? "Save" : "Add");
    if (j.error){ const say = m.querySelector("#schSay"); if (say) say.textContent = j.error; return; }
    closeSchedForm();
    notify(`${j.schedule?.name || "the schedule"} saved: ${j.schedule?.on ? j.schedule.words : "off"}`);
    loadSchedules();
  };
}

function renderSchedulesInto(i){
  const d = docSurface(i, "schedules");
  if (!d) return;
  if (schedData === null){
    d.setBar("");
    drawHTML(d.list, skTpl(pageHead({line: [{value: GHOST, label: "turned on"}],
                                       actions: `<button type="button" class="primary" disabled>New schedule</button>`})
      + docSection("schedules", "list", "Schedules", "", skRows(2))));
    loadSchedules();
    return;
  }
  if (schedErr){
    d.setBar("");
    drawHTML(d.list, `<div class="field"><div class="notice bad">${esc(schedErr)}</div></div>`);
    return;
  }
  const all = schedData.schedules || [], may = !!schedData.may;
  const rows = all.filter(s => !s.space);
  const theirs = all.filter(s => s.space).sort((a, b) => String(a.space_name || "").localeCompare(String(b.space_name || "")) || String(a.name).localeCompare(String(b.name)));
  const on = all.filter(s => s.on), next = on.filter(s => s.next_at).sort((a, b) => a.next_at - b.next_at)[0];
  // New schedule on the head (not a row of its own).
  d.setBar("");
  // One line: how many run, and which is next; the count of all is
  // the section's.
  patch(d.list, pageHead({line: [{value: on.length, label: "turned on"},
                                 next ? {text: `next: ${next.name}, ${schedWhen(next.next_at)}`} : null],
                               actions: may ? `<button type="button" class="primary" id="bSchedNew">New schedule</button>` : ""})
    + docSection("schedules", "list", "Schedules", `${rows.length}`,
        rows.length ? `<div class="schedrows">${rows.map(s => schedRow(s, may)).join("")}</div>`
          // Nothing yet, said in words (the scan that used to stand here is
          // the Scanners page's own).
          : `<div class="empty">No schedule yet. New schedule runs a command on a node at the times you set, as cron runs one; the static analysis scan has a schedule of its own on the Scanners page.</div>`)
    // A space's own, where any space has one.
    + (theirs.length ? docSection("schedules", "spaces", "Spaces' own", `${theirs.length}`,
        `<div class="schedrows">${theirs.map(s => schedRow(s, may)).join("")}</div>`) : ""));
  wireSchedules(d.el);
}

function wireSchedules(root){
  wireSections(root);
  const nb = root.querySelector("#bSchedNew");
  if (nb) nb.onclick = () => openSchedForm(null);
  root.querySelectorAll("[data-schededit]").forEach(b => b.onclick = () =>
    openSchedForm((schedData.schedules || []).find(x => x.id === b.dataset.schededit)));
  root.querySelectorAll("[data-schedon]").forEach(b => b.onclick = async () => {
    const turning = b.dataset.on === "1";
    const s = (schedData.schedules || []).find(x => x.id === b.dataset.schedon);
    // Turning on a schedule with no node opens its form: the server would
    // refuse it, saying what is missing.
    if (turning && !s?.node && !s?.space){
      openSchedForm(s);
      return notify("pick its node first");
    }
    busy(b, turning ? "Turning on" : "Turning off");
    await postSchedule({action: "save", id: b.dataset.schedon, on: turning});
    loadSchedules();
  });
  root.querySelectorAll("[data-schedrun]").forEach(b => b.onclick = async () => {
    const s = (schedData.schedules || []).find(x => x.id === b.dataset.schedrun);
    busy(b, "Running");
    const j = await postSchedule({action: "run", id: b.dataset.schedrun});
    unbusy(b, "Run now");
    if (j.job) notify(`${s?.name || "the schedule"} is running: its log is on the Jobs page`);
    loadSchedules();
  });
  root.querySelectorAll("[data-schedrm]").forEach(b => b.onclick = async () => {
    const s = (schedData.schedules || []).find(x => x.id === b.dataset.schedrm);
    if (!await askYes(`Remove ${s?.name || "this schedule"}?\n\n${s?.space ? "Its space's agents may ask for it again" : "Its script goes with it"}; the logs of its runs stay on the Jobs page.`)) return;
    await postSchedule({action: "remove", id: b.dataset.schedrm});
    loadSchedules();
  });
  root.querySelectorAll("[data-schedlog]").forEach(a => a.onclick = e => { e.preventDefault(); openJob(a.dataset.schedlog); });
}
