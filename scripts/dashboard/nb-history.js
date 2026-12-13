// The notebook's History panes: the roadmap's own log with its Put back, and
// the one pane the memory, bug and analysis views share. One classic script
// beside index.html (docs/nodes.md §13): one file per notebook view. A
// factory makeNotebook calls per notebook.

"use strict";

// What an empty History says when its bar narrowed it, naming what did: a
// search, a window, or both; "" when neither did, and the log is simply empty.
function histNarrowed(find, when){
  const q = (find && find.value || "").trim();
  const w = when && when.value !== "0" ? when : null;
  const span = w ? (w.value === "1" ? "today" : "in the last " + w.selectedOptions[0].textContent.trim()) : "";
  if (q && w) return `Nothing ${span} matches that search. Widen the window, or clear the search.`;
  if (q) return "Nothing in the log matches that search. Clear it to see every change.";
  if (w) return `Nothing changed ${span}. Widen the window to see older changes.`;
  return "";
}

// The toast an Undo in History leaves: what the pressed row said it was
// (what it did, to which line, and its words), never the event's id alone.
function undoneWords(row, eid){
  const act = (row.querySelector(".tag.act")?.textContent || "").trim().toLowerCase();
  const what = row.querySelector(".what")?.cloneNode(true);
  what?.querySelectorAll(".who, .note, .was, button").forEach(x => x.remove());
  const said = `${act} ${(what?.textContent || "").replace(/\s+/g, " ").trim()}`.trim();
  return said ? "Undone: " + (said.length > 80 ? said.slice(0, 79).trimEnd() + "\u2026" : said) : `Undone: ${eid}`;
}

function nbHistoryView({$, nb, project}){
  // ---- what happened to this list ----------------------------------------
  // The list shows the present tense and two people write it, so until this
  // there was no answer to "was that step always worded like that?" or "who
  // dropped the third one?". Removing is now the only way a line leaves: the
  // cross-off-by-hand is gone, which makes the log the thing that stops a
  // deletion being final: the words are still here to retype.
  nb.roadmapLogOn = false;  // the panel is showing the log instead of the list
  nb.roadmapLog = null;  // what it is showing, or null while it loads

  const ACT = {
    add:           ["added", "new"],
    "add-step":    ["added a step", "new"],
    edit:          ["reworded", ""],
    "edit-step":   ["reworded", ""],
    remove:        ["dropped", "gone"],
    "remove-step": ["dropped a step", "gone"],
    restored:      ["put back", "new"],
    done:          ["ticked off", ""],
    undone:        ["reopened", ""],
    reopen:        ["reopened", ""],
    moved:         ["moved", ""],
    info:          ["detailed", ""],
    "info-step":   ["detailed", ""],
    sent:          ["sent", ""],
    unsent:        ["put back", ""],
    "done-step":   ["finished a step", ""],
    "undone-step": ["took back a step", ""],
    shelved:       ["shelved", ""],
    unshelved:     ["off the shelf", ""],
    target:        ["targeted", ""],
    "target-step": ["targeted", ""],
    "moved-step":  ["moved a step", ""],
    "mv-step":     ["moved a step away", ""],
    "took-step":   ["took a step", "new"],
    split:         ["split", ""],
  };

  // In this browser's time zone (Profile), like every time on the page.
  const stamp = t => fmtTime(t * 1000,
    {day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: false});
  // A log read by day and by release: a heading at the head of
  // each day's first line, saying which release that day's work went out in
  // where the project has releases, and each id a link to its row.
  const dayOf = t => fmtTime(t * 1000, {weekday: "short", day: "2-digit", month: "short"});
  const dayHead = (e, prev, rel) => {
    const day = dayOf(e.at || 0);
    if (prev && dayOf(prev.at || 0) === day) return "";
    const v = shippedIn(e.at || 0, rel);
    return `<div class="hday">${esc(day)}${v === null ? " · unreleased" : v ? ` · in ${esc(v)}` : ""}</div>`;
  };
  // Who did it, in one word or name: a person is "you" when it is this
  // account and their name when it is another's, and a session is
  // the session's word, with its account's name when that is not this one's. "you ·
  // stencil" said a person twice.
  const whoSays = e => e.by === AGENT_SESSION_WORD
    ? `${agentAsker(e).toLowerCase()}${e.who && e.who !== state?.me ? ` · ${e.who}` : ""}`
    : e.who && e.who !== state?.me ? e.who : (e.by || "");
  const idLink = id => `<a href="#" class="hid" data-hid="${esc(id)}" title="open ${esc(id)}">${esc(id)}</a>`;
  const wireIds = pane => pane.querySelectorAll("[data-hid]").forEach(a => a.onclick = e => {
    e.preventDefault(); nb.closeSheet(); getNotebook(project).find(a.dataset.hid); });

  function drawHistory(){
    if (!nb.roadmapLog){
      drawHTML($("roadmapHist"), `${skel("rows")}`);
      return;
    }
    if (!nb.roadmapLog.length){
      const narrowed = histNarrowed($("histFind"), $("histWhen"));
      drawHTML($("roadmapHist"), `<div class="hint">${narrowed
        ? esc(narrowed)
        : `Nothing has happened to this list yet. Every add, reword, send, shelve
         and drop lands here from now on.`}</div>`);
      return;
    }
    // Only the entries on show are built, a page at a time (pageLimit);
    // each day's heading reads the one before it, so a page is the
    // log's first rows and not a slice from its middle.
    const lim = pageLimit($("roadmapHist"), "roadmapHist", nb.roadmapLog.length);
    const logAll = nb.roadmapLog;
    patch($("roadmapHist"), logAll.slice(0, lim).map((e, k) => {
      const all = logAll;
      const [word, tone] = ACT[e.act] || [e.act || "changed", ""];
      // R on the number, as everywhere an item is named (ids.py): a log line
      // is exactly where a bare number could be read against the bug tracker.
      const where = e.step != null ? `step ${e.step + 1} of ${idLink("R" + e.id)}` : idLink("R" + e.id);
      return `<div class="hist">${dayHead(e, all[k - 1], nb.roadmapReleases)}
      <span class="when">${esc(stamp(e.at || 0))}</span>
      <span class="tag act ${tone}">${esc(word)}</span>
      <span class="what">${where} · ${esc(e.text || "")}${
          e.was ? ` <span class="was">${esc(e.was)}</span>` : ""}${
          e.act === "moved" || e.act === "moved-step" ? ` <span class="was" data-style="text-decoration:none">(place ${esc(String(e.from))} to ${esc(String(e.to))})</span>` : ""}${
          e.steps ? ` <span class="was" data-style="text-decoration:none">(${e.steps} steps)</span>` : ""}${
          e.act === "target" || e.act === "target-step" || (e.act === "add" && e.target)
            ? ` <span class="was" data-style="text-decoration:none">(${e.target ? `for ${esc(e.target)}` : "no target"})</span>` : ""}
        <span class="who${e.by === "you" ? " you" : ""}">${esc(whoSays(e))}${
          e.approved ? ", approved by you" : ""}</span>${
          e.why ? `<span class="note">why: ${esc(e.why)}</span>` : ""}${
          // Any change with an id is taken back from here (the one undo):
          // a dropped item, a reword, a step moved. A drop from before ids
          // were kept still comes back by Put back, from the row it carries.
          e.eid ? undoButton(e, nb.nbUnsaved())
          : e.act === "remove" && e.step == null && e.row && !onList(e.id)
            ? `<button type="button" class="hput" data-id="${esc(String(e.id))}" data-at="${esc(String(e.at || 0))}"${
                nb.nbUnsaved() ? ` disabled title="${esc(`save or revert first: ${nb.nbUnsaved()} not on disk yet`)}"` : ""
              }>Put back</button>` : ""}</span>
    </div>`;
    }).join(""));
    $("roadmapHist").querySelectorAll(".hput").forEach(b => b.onclick = async () => {
      busy(b, "Putting back");
      const j = await nb.postRoadmap({action: "restore", id: Number(b.dataset.id), at: Number(b.dataset.at)});
      if (j) loadHistory(); else unbusy(b, "Put back");
    });
    wireUndo($("roadmapHist"), () => { loadHistory(); nb.loadRoadmap?.(nb.memGen); });
    wireIds($("roadmapHist"));
    // Paged like the other three, now that it has a pane to page.
    paginate($("roadmapHist"), ":scope > .hist", {key: "roadmapHist", noun: "entries", total: logAll.length,
                                                  more: () => drawHistory()});
  }
  const onList = id => nb.roadmapItems.some(r => String(r.id) === String(id));

  // The window the panel is asking for. Narrowed on the server, not here: the
  // log is capped at 300 events a project and most of a search is bytes that
  // never needed to travel.
  function histQuery(){
    const days = Number($("histWhen").value) || 0;
    return {action: "history",
            since: days ? Math.floor(Date.now() / 1000) - days * 86400 : 0,
            find: $("histFind").value.trim()};
  }

  nb.histTimer = null;
  function loadHistory(){
    return reading(`${project}:history`, async () => {
      nb.roadmapLog = null;
      nb.redrawRoadmap();
      // quiet, because the answer is not a list payload and nbRmDraw must not be
      // handed one that has no items in it.
      const j = await nb.postRoadmap(histQuery(), true);
      nb.roadmapLog = j?.history || [];
      nb.redrawRoadmap();
    });
  }

  // Typing searches, but not on every keystroke: each one is a round trip, and
  // a thumb types faster than a fetch comes back.
  onTyping($("histFind"), () => {
    clearTimeout(nb.histTimer);
    nb.histTimer = setTimeout(loadHistory, 250);
  });
  $("histFind").onkeydown = e => {
    if (e.key === "Enter"){ e.preventDefault(); clearTimeout(nb.histTimer); loadHistory(); }
    if (e.key === "Escape" && e.target.value){
      e.preventDefault(); e.stopPropagation(); e.target.value = ""; loadHistory();
    }
  };
  $("histWhen").onchange = loadHistory;

  $("roadmapLog").onclick = () => {
    if (nb.roadmapLogOn){ nb.closeSheet(); return; }
    nb.roadmapOrdering = false;
    nb.roadmapLogOn = true;
    nb.cancelSend();
    nb.openSheet("Roadmap: history", [$("histBar"), $("roadmapHist")],
                 () => { nb.roadmapLogOn = false; nb.roadmapLog = null; $("roadmapLog").classList.remove("on"); });
    loadHistory();
  };

  // ---- one History, four tabs ----------------------------------------------
  // The memory and bug views get the same log the roadmap has, through the
  // same bar: search, a window, a cap. One helper because "functionally the
  // same" should be structurally the same: a divergence here is a bug
  // somebody has to notice by feel.
  // ...each as a word: the tracker's states as the page says
  // them elsewhere, not their stored names.
  const LOG_WORDS = {wontfix: "won't fix", na: "not applicable", reopened: "reopened", filed: "filed",
                     fixed: "fixed", edited: "edited", noted: "noted", sent: "sent", deleted: "deleted",
                     linked: "tied to the changelog"};
  const LOG_ACTS = {
    filed: "new", fixed: "", wontfix: "gone", reopened: "",
    wrote: "new", forgot: "gone", edited: "", noted: "", deleted: "gone",
    // The findings log's three. Nobody performs these; they are the
    // difference between one scan and the last.
    found: "new", gone: "gone", changed: "",
  };

  // `letter` is the tab's own on a numbered entry, B for the tracker,
  // and nothing for logs whose entries are named rather than numbered.
  // ---- the one undo on every History line ----------------------------------
  // Each change with an id has Undo; a refusal (a later change to the same
  // thing, or a dial a session is held to) is said in its own row, never a
  // toast over a list it does not point at.
  function undoButton(e, unsaved){
    if (projWriteWhy(project)) return "";            // a space read and not changed here
    const label = e.act === "undo" ? "Undo the undo" : "Undo";
    return `<button type="button" class="hundo" data-eid="${esc(e.eid)}"${
      unsaved ? ` disabled title="${esc(`save or revert first: ${unsaved} not on disk yet`)}"` : ""}>${label}</button>`;
  }
  function wireUndo(pane, after){
    pane.querySelectorAll(".hundo").forEach(b => b.onclick = async () => {
      const was = b.textContent, row = b.closest(".hist");
      row.querySelector(".hnote")?.remove();
      busy(b, "Undoing");
      let j;
      try{ j = await postJSON("/api/undo", {project: nb.memProj, event: b.dataset.eid}); }
      catch(e){ j = {error: "could not reach the server: " + failWords(e)}; }
      if (j && !j.error){ notify(undoneWords(row, j.undid)); after(); return; }
      unbusy(b, was);
      row.insertAdjacentHTML("beforeend", `<span class="note hnote bad">${esc(j?.error || "the undo failed")}</span>`);
    });
  }

  function logPane({btnId, barId, paneId, title, fetchLog, emptyText, letter = "", releases = () => null, reloaded = null}){
    const btn = $(btnId), bar = $(barId), pane = $(paneId);
    let on = false, timer = null, asked = 0;
    const draw = rows => {
      drawHTML(pane, rows === null
        ? `${skel("rows")}`
        : !rows.length
        ? `<div class="hint">${esc(histNarrowed(bar.querySelector("input"), bar.querySelector(".hwhen"))
             || emptyText || "Nothing has happened here through the notebook yet.")}</div>`
        : rows.slice(0, pageLimit(pane, paneId, rows.length)).map((e, k) => `<div class="hist">${dayHead(e, rows[k - 1], releases())}
            <span class="when">${esc(stamp(e.at || 0))}</span>
            <span class="tag act ${LOG_ACTS[e.act] || ""}">${esc(LOG_WORDS[e.act] || e.act || "changed")}</span>
            <span class="what">${e.id != null ? `${letter ? idLink(letter + e.id) : esc(String(e.id))} · `
              : e.part === "rules" && e.name ? `rule ${esc(e.name)} · ` : ""}${esc(e.text || "")}
              <span class="who${e.by === "you" ? " you" : ""}">${esc(whoSays(e))}${
              e.approved ? ", approved by you" : ""}</span>${
              e.note ? `<span class="note">${esc(e.note)}</span>` : ""}${
              e.eid ? undoButton(e, "") : ""}</span>
          </div>`).join(""));
      if (rows){ wireIds(pane); wireUndo(pane, () => { load(); reloaded?.(); }); }
      // Every history through one pane means one place to page them, built
      // a page at a time.
      paginate(pane, ":scope > .hist", rows ? {key: paneId, noun: "entries", total: rows.length, more: () => draw(rows)}
                                            : {key: paneId, noun: "entries"});
    };
    // The newest ask's answer alone is drawn: typing, then Enter or a new
    // window, sent two reads, and the older one landing last showed what
    // an old search found under the new one.
    const load = async () => {
      const mine = ++asked;
      draw(null);
      const days = Number(bar.querySelector(".hwhen").value) || 0;
      const j = await fetchLog({
        since: days ? Math.floor(Date.now() / 1000) - days * 86400 : 0,
        find: bar.querySelector("input").value.trim()});
      if (mine === asked) draw(j?.history || []);
    };
    const toggle = () => {
      if (on){ nb.closeSheet(); return; }
      on = true;
      btn.classList.toggle("on", true);
      // The bar and the pane go into the sheet together and come back
      // together; the button un-presses itself whichever way it is closed.
      nb.openSheet(title, [bar, pane], () => { on = false; btn.classList.remove("on"); });
      load();
    };
    btn.onclick = toggle;
    const find = bar.querySelector("input");
    find.oninput = () => { clearTimeout(timer); timer = setTimeout(load, 250); };
    find.onkeydown = e => {
      if (e.key === "Enter"){ e.preventDefault(); clearTimeout(timer); load(); }
      if (e.key === "Escape" && e.target.value){
        e.preventDefault(); e.stopPropagation(); e.target.value = ""; load();
      }
    };
    bar.querySelector(".hwhen").onchange = load;
  }

  // The Briefing view's History: its memories and its rules, both, as the
  // button says (every change to this notebook view), each with its Undo.
  const readLog = (parts, q) => getJSON(`/api/notebook-history?project=${encodeURIComponent(project)}&parts=${parts}`
    + `&since=${q.since || ""}&find=${encodeURIComponent(q.find || "")}`).catch(e => ({history: [], error: String(e)}));
  logPane({btnId: "memLog", barId: "memHistBar", paneId: "memHist",
           title: "Briefing: history", reloaded: () => { nb.loadMemory?.(nb.memGen); nb.loadRules?.(); },
           fetchLog: q => readLog("memory,rules", q)});
  logPane({btnId: "dsLog", barId: "dsHistBar", paneId: "dsHist",
           title: "Design: history", reloaded: () => nb.loadDesign?.(),
           emptyText: "No save of the design has been logged yet.",
           fetchLog: q => readLog("design", q)});
  logPane({btnId: "bugLog", barId: "bugHistBar", paneId: "bugHist", letter: "B", releases: () => nb.bugReleases,
           title: "Bugs: history", reloaded: () => nb.loadBugs?.(),
           fetchLog: q => nb.postBug({action: "history", ...q})});

  // The fourth, so all four answer "what happened here" the same way.
  logPane({btnId: "anaLog", barId: "anaHistBar", paneId: "anaHist",
           title: "Analysis: history",
           emptyText: "Nothing has changed between scans yet. Changes show "
             + "from the second scan on.",
           fetchLog: async q => {
             const j = await postJSON("/api/findings", {project, action: "history", ...q});
             return j.error ? (notify(j.error, true), {history: []}) : j;
           }});

  return {drawHistory, stamp};
}
