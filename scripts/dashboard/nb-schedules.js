// A space's own schedules, in its Docker view under its containers: each one
// of the space's named actions on a timetable (a rebuild of its container, a
// deploy), asked for by its agents with aerie schedule and never a script.
// A row is the Schedules page's own (schedRow): when it runs in words, what a
// run does, where, its last run with its log and its next, who allowed it;
// Run now, Turn on or off and Remove for whoever may act on the space's
// containers. Nothing is drawn where the space has none: a schedule is asked
// for in a session, so there is nothing here to add one with.
//
// Data from /api/space-schedules, read when the view is and after each press.

"use strict";

function nbSchedLoad(nb){
  return getJSON("/api/space-schedules?project=" + encodeURIComponent(nb.project))
    .then(j => { nb.schedGot = j && !j.error ? j : null; nbSchedDraw(nb); }, () => {});
}

function nbSchedDraw(nb){
  const host = nb.$("dkSched");
  if (!host) return;
  const rows = nb.schedGot?.schedules || [], may = !!nb.schedGot?.may;
  patch(host, rows.length ? docSection("docker", "schedules", "Schedules", `${rows.length}`,
    `<div class="schedrows">${rows.map(s => schedRow(s, may, true)).join("")}</div>`) : "");
  if (!rows.length) return;
  wireSections(host);
  const send = body => poster("/api/space-schedules")({project: nb.project, ...body});
  const named = id => rows.find(x => x.id === id)?.name || "";
  host.querySelectorAll("[data-schedon]").forEach(b => b.onclick = async () => {
    const turning = b.dataset.on === "1";
    busy(b, turning ? "Turning on" : "Turning off");
    await send({action: turning ? "resume" : "pause", name: named(b.dataset.schedon)});
    nbSchedLoad(nb);
  });
  host.querySelectorAll("[data-schedrun]").forEach(b => b.onclick = async () => {
    busy(b, "Running");
    const j = await send({action: "run", name: named(b.dataset.schedrun)});
    unbusy(b, "Run now");
    if (j.job) notify(`${named(b.dataset.schedrun)} is running: its log is on the Jobs page`);
    nbSchedLoad(nb);
  });
  host.querySelectorAll("[data-schedrm]").forEach(b => b.onclick = async () => {
    const name = named(b.dataset.schedrm);
    if (!await askYes(`Remove ${name || "this schedule"}?\n\nThis space's agents may ask for it again; the logs of its runs stay on the Jobs page.`)) return;
    await send({action: "rm", name});
    nbSchedLoad(nb);
  });
  host.querySelectorAll("[data-schedlog]").forEach(a => a.onclick = e => { e.preventDefault(); openJob(a.dataset.schedlog); });
}
