// The one Update dialog: every press that updates something the Library
// installs on a node (a coding agent, a toolchain, a tool pack; on a
// Library card, an entry's page, an Installed row) opens it, whatever the
// thing is and however it came, and so does Update on a container's row
// (a newer image of it, and nginx's own newer line), which says what is
// pulled and that the container starts again. It says the version there and the version
// served, what the update interrupts on that node, and what changed
// between the two: the entry's own history, kept beside its manifest in
// the catalog and read by the server at the pin the signed index names
// (updates.plan), so nothing here is about a version newer than the one on
// offer. Where a version has no notes kept, the link to its maker's is
// given in their place.
//
// The house dialog (a-dialog): `.modal > .box`, its h3 the question, each
// line a `.field` band, the foot's verbs in words with the way out last. It
// opens on the press with what the row already says and fills in when the
// server answers.
//
// One classic script beside index.html (docs/design-language.md, Files):
// pure declarations, nothing runs at load.

"use strict";

let updSeq = 0;

// What an update of `r` on `node` is, as the server says it.
async function updatePlan(node, r){
  try{
    const j = await getJSON(`/api/library?node=${encodeURIComponent(node)}&key=${encodeURIComponent(`${r.kind}:${r.name}`)}&update=1`);
    return j.update || {error: j.error || "what this update is could not be read"};
  }catch(e){ return {error: "what this update is could not be read: " + failWords(e)}; }
}

// A day as a history entry says it (2026-12-02), in a few words, through
// the page's one way of showing a time; read at its noon, so a person's own
// time zone names the same day.
function updateDay(on){
  const t = Date.parse(`${on}T12:00:00Z`);
  return Number.isNaN(t) ? String(on || "") : fmtTime(t, {day: "numeric", month: "short", year: "numeric"});
}

// One entry of what changed: the version and its day, what whoever moved
// the pin says, the maker's notes as plain text, and the way to them.
function updateChange(c){
  const head = [c.version ? esc(c.version) : "", c.on ? esc(updateDay(c.on)) : ""].filter(Boolean).join(" · ");
  const moved = !c.notes && !c.says && (c.moved || []).length
    ? `<div class="sub">${c.moved.map(m => `${esc(m.what)}${m.from || m.to ? `: ${esc(m.from || "new")} to ${esc(m.to || "gone")}` : ""}`).join("; ")}</div>` : "";
  return `<div class="updchg">
    <div class="updhead">${head}</div>
    ${c.says ? `<div class="sub">${esc(c.says)}</div>` : ""}
    ${c.notes ? `<div class="updnotes" tabindex="0">${esc(c.notes)}</div>` : ""}${moved}
    ${c.url ? `<div class="sub"><a href="${esc(c.url)}" target="_blank" rel="noopener">${c.notes ? "The whole of it at its maker" : "Its notes at its maker"}</a></div>` : ""}
  </div>`;
}

// The dialog's body from a plan, or its waiting shape while there is none.
function updateBody(p, r){
  if (!p) return `<div class="field"><div class="hint">Reading what this update changes<span class="dots"></span></div></div>`;
  if (p.error) return `<div class="field"><div class="hint bad">${esc(p.error)}</div></div>`;
  const span = p.from && p.to ? `${esc(p.from)} to ${esc(p.to)}` : p.to ? `To ${esc(p.to)}` : p.from ? `From ${esc(p.from)}` : "";
  // In the warning voice where something stops: an agent's sessions, or a
  // container that is down while it is pulled and started again.
  const ends = p.interrupts?.sessions > 0 || !!p.interrupts?.stops;
  const changes = (p.changes || []).map(updateChange).join("");
  const none = p.link
    ? `<p class="asksaid">No notes are kept here for this version: <a href="${esc(p.link)}" target="_blank" rel="noopener">its notes at its maker</a>.</p>`
    : `<p class="asksaid">No notes are kept for this version.</p>`;
  const accept = (p.accept || []).length
    ? `<div class="field"><label>It is under</label><p class="asksaid">Updating accepts ${p.accept.map(t =>
        `<a href="${esc(t.url)}" target="_blank" rel="noopener">${esc(t.label)}</a>`).join(" and ")}.</p></div>` : "";
  const seen = p.repin && p.seen
    ? `<div class="field"><details class="chev"${sectAttr("upd:seen")}><summary>What its manifest fetches and runs now</summary>${tpSeen(p.seen, r.pack, false)}</details></div>` : "";
  return `${span ? `<div class="field"><p class="asksaid updspan">${span}</p></div>` : ""}
    <div class="field"><label>What it interrupts</label><p class="asksaid${ends ? " warn" : ""}">${esc(p.interrupts?.says || "")}</p></div>
    <div class="field"><label>What changed</label>${changes || none}${p.more ? `<div class="sub">Earlier versions are in its maker's notes.</div>` : ""}</div>
    ${p.repin ? `<div class="field"><p class="asksaid sub">The catalog's newer manifest is kept first, for every machine; each other machine that has it is updated from its own row.</p></div>` : ""}
    ${seen}${accept}`;
}

// updateAsk(node, r): the dialog, opened at once. Its answer is the plan
// when Update is pressed and null for Cancel, Escape or a press around it.
// `read` answers what the update is, the server's for a row of the Library
// (updatePlan) and the caller's own for what the page already knows.
function updateAsk(node, r, read = () => updatePlan(node, r)){
  const where = nodeNameOf(node);
  return new Promise(resolve => {
    const id = `upd${++updSeq}`;
    const m = document.createElement("div");
    m.className = "modal upddlg";
    m.setAttribute("role", "dialog");
    m.setAttribute("aria-modal", "true");
    m.setAttribute("aria-labelledby", `${id}T`);
    m.hidden = true;
    let plan = null, over = false;
    const draw = () => {
      const ends = plan?.interrupts?.sessions > 0 || !!plan?.interrupts?.stops;
      drawHTML(m, `<div class="box">
        <h3 id="${id}T">Update ${esc(r.label)} on ${esc(where)}?</h3>
        <div data-updbody>${updateBody(plan, r)}</div>
        <div class="foot"><span class="sp"></span>
          <button type="button" data-updgo class="${ends ? "caution" : "primary"}"${!plan || plan.error ? " disabled" : ""}>Update</button>
          <button type="button" data-updcancel>${plan?.error ? "Close" : "Cancel"}</button></div>
      </div>`);
      m.querySelector("[data-updcancel]").onclick = () => done(null);
      m.querySelector("[data-updgo]").onclick = () => done(plan);
    };
    const done = v => {
      if (over) return;
      over = true;
      m.hidden = true;
      setTimeout(() => m.remove(), 400);
      resolve(v);
    };
    draw();
    document.body.appendChild(m);
    armModal(m);
    m.onclick = e => { if (e.target === m) done(null); };
    m.hidden = false;
    requestAnimationFrame(() => m.querySelector("[data-updcancel]")?.focus());
    Promise.resolve(read()).then(p => {
      if (over) return;
      plan = p;
      draw();
      requestAnimationFrame(() => m.querySelector(plan.error ? "[data-updcancel]" : "[data-updgo]")?.focus());
      // The test harness answers it as it answers a question (lib.mjs): told
      // the words, it says which button to press, 0 for Update, -1 for Cancel.
      if (typeof window.__bbAsk === "function" && !plan.error){
        const said = [plan.from && plan.to ? `${plan.from} to ${plan.to}` : plan.to ? `To ${plan.to}` : plan.from ? `From ${plan.from}` : "", plan.interrupts?.says || "",
                      ...(plan.changes || []).map(c => [c.version, c.says, c.notes].filter(Boolean).join(": ")),
                      plan.link && !(plan.changes || []).length ? `notes: ${plan.link}` : ""].filter(Boolean).join("\n\n");
        Promise.resolve(window.__bbAsk({title: `Update ${r.label} on ${where}?`, text: said, choices: ["Update"]}))
          .then(i => requestAnimationFrame(() => (i === -1 || i === null ? m.querySelector("[data-updcancel]") : m.querySelector("[data-updgo]"))?.click()));
      }
    });
  });
}

// The one way an update is run, from wherever it was pressed: the dialog
// first, then what it said. A shipped coding agent's is its own job, which
// ends its sessions; anything of the node's store is the store's job, a
// kept pack whose pin moved kept at the newer pin first (a pack's coding
// agent has its sessions ended by that job too). `after` re-reads the page
// the press was on.
async function updateRun(b, node, r, after){
  const p = await updateAsk(node, r);
  if (!p) return false;
  if (r.kind === "agent" && !r.pack){
    await sayPost(b, "Asking", "/api/agents", {action: "install", node, agent: r.agent || ""}, "", after);
    return true;
  }
  busy(b, "Updating");
  if (p.repin){
    const j = await postJSON("/api/toolpacks", {action: "add", url: p.repin.url, commit: p.repin.commit, sha256: p.repin.sha256, path: p.repin.path || ""});
    if (j.error){ notify(j.error, true); await after?.(); return false; }
  }
  // One kept here and not on this node (switched off until a manifest that
  // fits is kept): the newer manifest is all there is to take.
  if (!r.installed){ notify(`${r.label} is kept at the catalog's newer manifest`); await after?.(); return true; }
  await tcOn(node);
  // The job reads the store's record of this node: read afresh where the
  // page holds only its stand-in for it, or the pack kept has just changed.
  if (p.repin || !toolchains || toolchains.nonode || toolchains.error) await loadToolchains();
  await tcAct("install", [r.name], {accept: (p.accept || []).map(t => t.label), asked: true});
  await after?.();
  return true;
}
