// A Claude session, started: which of the project's nodes it runs on, what
// each node has, whether it resumes a conversation or starts a fresh one,
// and the way to a node's sign-in where this account has none there, all
// from the chooser the Claude button opens.
//
// One classic script beside index.html (docs/design-language.md, Files):
// pure declarations, nothing runs at load. What runs at load is
// page-boot.js's, under the section's header.

"use strict";

// ---- a Claude session: which node, and resume or fresh ------------------

// Which project's chooser is open, if any.
let resumeFor = null;
// The chooser is a dialog at every width, the page dimmed behind it, each
// of its steps the dialog's box: floated beside its button it was hard to
// see over the cards on a phone, and moved from above the button to below
// it when a step changed its height. This is the dialog.
function resumeHostNow(){
  return document.getElementById("rmModal");
}
// The project's Start agent on show, which a chooser needs to be asked for
// from: none (Install Claude in its place, a role that may not, no node)
// is nowhere to start, and nothing opens.
function resumeButton(name){
  return [...document.querySelectorAll(`[data-c="${CSS.escape(name)}"]`)].find(x => x.offsetParent !== null) || null;
}
// The chooser kept in step with a redraw of the page: the same one stays
// as it is (drawn again on every poll, its buttons were replaced under the
// pointer), a stale one goes, one asked for is drawn, and the dialog is up
// exactly while one is.
function syncResumeMenu(){
  const dlg = resumeHostNow();
  if (!dlg) return;
  // Its backdrop puts it away (Escape too, which presses the backdrop).
  dlg.onclick = e => { if (e.target === dlg) closeResumeMenu(); };
  const keep = resumeFor && resumePick && resumeFor === resumePick.project
    ? dlg.querySelector(`:scope > .resumemenu[data-pick="${CSS.escape(resumePick.project)}"]`) : null;
  if (resumeFor && !keep) placeResumeMenu();
  // Its title is named while it holds one (modalOpened names it as it
  // opens), and not after, when no step is drawn.
  if (!resumeFor){ dlg.replaceChildren(); dlg.removeAttribute("aria-labelledby"); }
  if (dlg.hidden !== !resumeFor) dlg.hidden = !resumeFor;
  // Held at its height once it is up: a box measured while the dialog was
  // hidden has none.
  const box = resumeFor && dlg.querySelector(":scope > .resumemenu");
  if (box) rmHold(box, resumeFor);
}
// A step's box put in the dialog, in the place of the one up already:
// without the entrance a box opening plays, and the focus kept in it.
function rmPut(dlg, m, was){
  const had = !!was && was.contains(document.activeElement);
  if (was){ m.classList.add("still"); was.replaceWith(m); }
  else dlg.appendChild(m);
  if (had){ m.setAttribute("tabindex", "-1"); m.focus({preventScroll: true}); }
}
// The chooser put away: by its Close, its backdrop, Escape, or a press in
// it that leaves for somewhere else.
function closeResumeMenu(){
  resumeFor = null;
  resumePick = null;
  if (state) drawProjects(state.projects);
  syncResumeMenu();
}
// The second step of the Claude button's menu: which
// conversation on which node was picked, and the model and effort it is to
// start on, chosen there each time rather than kept in the project's
// settings. Kept here as they are picked, since the menu is drawn again on
// every poll. null while the menu offers its first step.
let resumePick = null;
// Which node the chooser's first step shows, of a project on several.
let rmNode = {project: "", node: ""};
// The chooser's height while it is open on a project: the most it has
// been, so going to New, or Back, never shrinks the box.
let rmSize = {project: "", w: 0, h: 0};
function rmHold(m, project){
  if (rmSize.project !== project) rmSize = {project, w: 0, h: 0};
  // Its layout height, not its box on screen, which its entrance scales.
  m.style.minHeight = "";
  rmSize.h = Math.max(rmSize.h, m.offsetHeight);
  m.style.minHeight = `${rmSize.h}px`;
}
// The agent picked in the chooser's Start pulldown, kept across its redraws.
let rmAgent = {project: "", agent: ""};
// Your conversations on the project the chooser is open on, for its Resume
// band: the Sessions view's list, read as it opens. rows null while
// it is on its way.
let rmConvs = {project: "", rows: null, error: ""};
// ...and the one its pulldown is on, the newest until another is picked.
let rmConv = {project: "", id: ""};
function loadRmConvs(name){
  return reading("rmconvs", async () => {
    rmConvs = {project: name, rows: null, error: ""};
    try{
      const j = await getJSON("/api/transcripts?project=" + encodeURIComponent(name));
      if (rmConvs.project !== name) return;
      rmConvs = j.error ? {project: name, rows: [], error: j.error} : {project: name, rows: j.rows || [], error: "", unfound: j.unfound || {}};
    }catch(e){ if (rmConvs.project === name) rmConvs = {project: name, rows: [], error: "could not read your conversations: " + failWords(e)}; }
    if (resumeFor === name && !resumePick) placeResumeMenu();
  });
}

// `ps -o etime=` gives MM:SS under an hour, HH:MM:SS under a day, and
// D-HH:MM:SS beyond one. Rendered raw in a header with four buttons beside it
// that is exactly what ran out of room on a phone, and it did not wrap or
// shrink, it ELLIPSISED, so "09:52:31" became "09:52:…", which reads as a
// perfectly good and completely different number. Two units is all anybody
// reads off a header anyway; the About popup keeps the precise one.
function shortUptime(raw){
  const t = String(raw || "").trim();
  const m = t.match(/^(?:(\d+)-)?(?:(\d+):)?(\d+):(\d+)$/);
  if (!m) return t;                       // "?" from a ps that would not answer
  const [d, h, mi, sec] = [+(m[1] || 0), +(m[2] || 0), +m[3], +m[4]];
  // Only where the third field exists is the first hours; without it ps is
  // counting minutes and seconds, and calling those hours would be a lie in
  // the direction nobody checks.
  const parts = m[2] === undefined
    ? [[mi, "m"], [sec, "s"]]
    : [[d, "d"], [h, "h"], [mi, "m"], [sec, "s"]];
  const shown = parts.filter(([n]) => n > 0).slice(0, 2);
  return shown.length ? shown.map(([n, u]) => n + u).join(" ") : "0s";
}

const ago = s => {
  const d = Math.max(0, Math.floor(Date.now()/1000) - s);
  return d < 90 ? "just now"
       : d < 5400 ? `${Math.round(d/60)} min ago`
       : d < 172800 ? `${Math.round(d/3600)} h ago`
       : `${Math.round(d/86400)} days ago`;
};

// The places a Claude session of this project could run, as the chooser
// draws them: the project's several nodes, its one, or this machine
// where a session runs here (id ""), which has no sign-in of a node's to ask
// about. None where there is nowhere, and session_why says so.
function claudeNodes(p){
  if ((p?.session_nodes || []).length > 1) return p.session_nodes;
  if (p?.session_node) return [(p.session_nodes || []).find(n => n.id === p.session_node)
    || {id: p.session_node, name: p.session_at, where: "node", why: ""}];
  return p && !p.session_why ? [{id: "", name: "", where: "node", why: ""}] : [];
}
// Whether this account can start an agent's session there without signing
// in first: this machine has no sign-in of a node's to ask about, and an
// agent the page does not sign in (its keys are another's, or it signs in
// in its own terminal) has none to wait for.
const agentSigned = (a, n) => !n.id || !a?.signin || !!agentOn(a.id, n.id);
// Whether this account has a session of an agent on this project running on
// one of the places claudeNodes lists: by node, since a project on several
// may have one on each; the place with no node is this account's one session.
const agentLiveOn = (id, name, n, slot = 1) => (state?.sessions || []).some(s => s.name === myAgentSession(id, name, slot)
  && (!n.id || s.node_id === n.id));

// An agent's session tab on a project, dropped as its session ends: matched
// with what it was opened on (a resumed conversation, a model, an effort)
// taken off, which only the node it runs on is left beside.
function dropAgentTab(id, name, node, slot = 1){
  const t = agentTab(id, name, node, slot);
  if (t) dropTab(t.id);
}
function agentTab(id, name, node, slot = 1){
  const arg = agentArg(id, name) + slotArg(slot) + (node ? `:n:${node}` : "");
  return tabs.find(x => x.kind === "term" && String(x.arg).replace(/:[rme]:[^:]*/g, "") === arg) || null;
}

// Restart: end the session and pick its conversation
// up again, which is how a session sees what changed since it started (a
// toolchain on its node's PATH, AerieOS's briefing; the project row says
// which). The menu turns to the model and effort first, the conversation it
// was in already chosen; its Restart is the yes, and only then is the
// session ended and started again (restartNow). Ended at once, it left a
// person picking a model with no session running; asked again after that
// step, it was a third screen for one decision.
function agentRestart(name, n, several, agent, slot = 1){
  const p = (state?.projects || []).find(x => x.name === name);
  agent = agentOr(agent)?.id;
  if (!agent) return;
  const [mk, ek] = agentKept(agent);
  // The conversation that slot is in, as the server knows it (said at its
  // start where it resumed one, and by its hooks with each prompt); one in
  // none yet starts fresh. It fell back to the space's last conversation,
  // which with two slots was the other slot's: a Restart joined it, or was
  // refused as running there and the session was gone.
  const conv = mySlots(name).find(x => x.agent.id === agent && x.slot === slot)?.row?.claude?.conv;
  resumeFor = name;
  resumePick = {project: name, sessionId: conv || null, node: several ? n.id : "", slot,
                model: p?.yours?.[mk] || "", effort: p?.yours?.[ek] || "", agent,
                restart: {id: n.id || "", name: n.name || "", several: !!several}};
  if (state) drawProjects(state.projects);
}

// The restart itself, once the model and effort are picked and Restart is
// pressed: end the session, the server answering once the node says it has
// ended, then start the same conversation. Started while the old one was
// still going down, the new tab attached to the dying session and showed it
// end, and a second press was what got a session.
// A node that has not said so within the server's half minute is waited on
// here, said as it goes, for RESTART_WAIT_S in all: its agent takes the end
// at its next poll, which after the agent's own update is over a minute
// away (its first census), and the page said to press Restart again for a
// restart that was about to happen by itself.
async function restartNow(name, r, say = () => {}){
  const RESTART_WAIT_S = 240;
  const n = r.restart, id = agentOr(r.agent)?.id || "", slot = r.slot || 1;
  if (!id) return;
  const node = n.name || "the node";
  const j = await endSession(myAgentSession(id, name, slot), n.id, true).catch(e => ({error: failWords(e)}));
  if (j.error) return j.error;
  dropAgentTab(id, name, n.several && n.id ? n.id : "", slot);
  if (j.gone === false){
    const began = Date.now() - 25000;
    // The words count the seconds; the question is asked when the sessions
    // move (live) or every five seconds besides, where it was every two.
    const words = () => say(`Waiting for ${node} to end it: its agent is busy or starting, ${Math.round((Date.now() - began) / 1000)} seconds so far`);
    words();
    const count = setInterval(words, 1000);
    const gone = !j.name ? false : !!(await revUntil("live",
      async () => (await postJSON("/api/session", {action: "gone", node: j.node, name: j.name}).catch(() => ({}))).gone === true,
      {max: RESTART_WAIT_S * 1000 - (Date.now() - began), slow: 5000}));
    clearInterval(count);
    if (!gone)
      return `${node} has not said your session ended in ${RESTART_WAIT_S / 60} minutes: its row on the Nodes page says whether its agent is away; Restart again once it is back`;
    say("");
  }
  await refresh();
  return "";
}

// Something started a session on a node this account has not signed in on
// (a step sent from the notebook, a brief): it goes to that node's sign-in
// instead of to a session that would start and say so. True when it did.
// The chooser itself offers the sign-in; this is the same answer for every
// other way in, whichever agent. A session of theirs already running is left
// alone, since the record is a report and the session is the fact.
function agentSigninFirst(id, name, nodeId){
  const a = agentOr(id);
  if (!a || agentSigned(a, {id: nodeId}) || agentLiveOn(a.id, name, {id: nodeId})) return false;
  resumeFor = null;
  if (state) drawProjects(state.projects);
  const at = (nodesList || []).find(n => n.id === nodeId)?.name
    || claudeNodes((state?.projects || []).find(x => x.name === name)).find(n => n.id === nodeId)?.name || "its node";
  notify(`sign in to ${a.name} on ${at} first: a sign-in is each node's own`);
  openNodeClaude(nodeId, a.id);
  return true;
}

// A choice arises whenever there is something to choose: a running session
// (open its tab, or end it, with the project's other nodes still offered
// beside it: the operator), a transcript to resume (which is what a
// restart leaves behind), several nodes to run on, or a node this account
// has yet to sign in on, whose sign-in the chooser offers in place of a
// session there.
function openClaude(name, ev){
  ev?.stopPropagation();
  const p = (state?.projects || []).find(x => x.name === name);
  const ns = claudeNodes(p);
  // Nowhere for it to run opens the reason under the row rather than a
  // tab, which is the whole of what the press can do.
  // Always the menu now: a session starts on the model and effort picked in
  // it, so even one node and nothing to resume asks.
  void ns;
  resumeFor = resumeFor === name ? null : name;
  rmSize = {project: "", w: 0, h: 0};          // opened afresh: its own size
  resumeModelNow = {project: "", model: ""};    // ...and the last session's model read again
  resumePick = null;
  if (resumeFor) loadRmConvs(name);
  drawProjects(state.projects);
  syncResumeMenu();
}

// One conversation picked to go on with (the notebook's Sessions view: the
// project's Claude button resumes only the last): the
// chooser opens with it picked under Resume, in the lowest slot of its
// agent free. One running in a session of yours already is
// opened there rather than started twice, which would write over it; with
// every slot taken it is said, and nothing starts.
function resumeConversation(name, id, when, ev, agent = ""){
  const p = (state?.projects || []).find(x => x.name === name);
  if (!p) return;
  ev?.stopPropagation();
  const a = agentOr(agent);
  if (!a) return notify(agentGoneWhy(agent), true);
  agent = a.id;
  const live = mySlots(name).find(x => x.row.claude?.conv === id);
  if (live){
    notify(`that conversation is running in your ${agentSlotName(live.agent, live.slot)} session: its tab is open`);
    const nid = (claudeNodes(p).length > 1 && live.row.node_id) || "";
    return launchAgent(agent, name, nid, "", "", "", live.slot);
  }
  const {slot, held} = resumeSlot(name, agent, rmConvs.project === name ? (rmConvs.rows || []).find(r => r.id === id) : null);
  if (held)
    return notify(`${a.name} goes on with that conversation only where it was recorded, in your ${agentSlotName(a, held)} session, which is running: end it to resume this`, true);
  if (!slot)
    return notify(`every ${agentById(agent).name} session you may run on ${projLabel(name)} is running: end one to resume this`, true);
  // A conversation resumes in the agent it is with, and in no other:
  // the chooser opens with it picked under Resume, whose press
  // starts it at once on that agent's kept model and effort.
  void when;
  resumeFor = name;
  resumePick = null;
  rmConv = {project: name, id};
  // ...and Start turned to that agent, since Resume lists the picked
  // agent's conversations alone: left on another, the band would pick
  // that one's newest in this one's place.
  rmAgent = {project: name, agent};
  loadRmConvs(name);
  drawProjects(state.projects);
  syncResumeMenu();
  // Nowhere to start it (placeResumeMenu found no Start agent on show, or
  // not this conversation's agent on the node picked, and turned Start to
  // another): said, rather than a press that does nothing or starts
  // another agent's conversation.
  if (resumeFor !== name || rmAgent.agent !== agent){
    if (resumeFor === name) closeResumeMenu();
    notify(agentInstall(p, a) ? `${a.product} is not installed on ${p.node_name || "this space's node"}: install it from the Library, then resume`
      : `${a.name} is not on ${p.node_name || "this space's node"}, so its conversation cannot be resumed there`, true);
  }
}

// The agent a send on a project reaches: the running session the server
// types into, Claude's first as names.running_session picks, else the one
// Start agent opens. A send reached a ChatGPT or Copilot session too, under
// a button that said Claude.
function sendAgent(project){
  const live = liveSessions();
  return AGENTS.find(a => live.has(myAgentSession(a.id, project)))
    || agentById((state?.projects || []).find(x => x.name === project)?.prefs?.agent_default) || AGENTS[0];
}
// Its name where a button says who a send reaches, and "an agent" on an
// install with none in its Library yet: the button is drawn all the same,
// and its press is told why nothing is there to take it (noSessionWhy).
const sendName = project => sendAgent(project)?.name || "an agent";
// Why a press that names an agent this install does not have did nothing:
// a conversation of an agent since removed, or any Start with none installed.
const agentGoneWhy = id => AGENTS.length && id
  ? `${id} is not installed on this AerieOS any more: the Library adds it again, and its conversations resume in it alone`
  : "no coding agent is installed yet: add one in the Library, then start a session here";
// Why a send found no session to arrive in, in the press's own toast.
const noSessionWhy = () => AGENTS.length ? "no session is running here: start one with Start agent first"
  : "no coding agent is installed yet: add one in the Library, then start a session here";
// ...and its tab, opened after a send to watch the answer: the session the
// server says it typed into, else the one a send reaches. A ChatGPT or
// Copilot session opens as itself; opening Claude's started a Claude session
// beside it.
function openSentTo(project, session = ""){
  const ag = (session && agentOfSession(tmuxBase(session))?.agent) || sendAgent(project);
  if (ag) startAgent(ag.id, project, null);
}

// Which of your sessions on a project a send goes to, where several run:
// asked, each by its agent and slot. "" with one or none, which the
// server answers as before; null when the asking was put away.
async function pickSend(project){
  const s = mySlots(project);
  if (s.length < 2) return "";
  const r = await ask({title: `Which of your sessions on ${projLabel(project)}?`,
                       text: "It arrives in that one as a prompt.",
                       choices: s.map(x => ({label: agentSlotName(x.agent, x.slot), value: x.name}))});
  return typeof r === "string" ? r : null;
}
// A button that sends something to a project's session asks first:
// what it sends arrives as a prompt and the agent starts on
// it at once, so a stray tap is work begun. The bug and roadmap sends ask in
// their own send box; every other Send asks here.
async function sendSure(project, what){
  // No agent on the install: nothing to ask about, and the press says so.
  if (!sendAgent(project)){ notify(noSessionWhy(), true); return false; }
  const a = sendName(project);
  return await askYes(`Send ${what} to ${projLabel(project)}'s ${a} session?\n\n`
                 + `It arrives as a prompt, and ${a} starts on it at once.`);
}

// A session of an agent on a space, started: to the node's sign-in first
// where this account has none there, and a new project's first session
// through its brief's dialog (a new conversation, nothing running, a brief
// still waiting in the tree: brief.py). Everything else starts at once. The
// model and effort ride the argument for an agent whose launcher takes them
// there (agentModelRides).
function startAgent(id, name, sessionId, node, slot = 1, model = "", effort = ""){
  const a = agentOr(id), p = (state?.projects || []).find(x => x.name === name);
  if (!a) return notify(agentGoneWhy(id), true);
  if (agentSigninFirst(a.id, name, node || p?.session_node || "")) return;
  if (!sessionId && p?.brief && (slot || freeSlot(name, a.id)) === 1 && !agentLiveOn(a.id, name, {id: node || ""}))
    return openBrief(name, node || "", a.id);
  const rides = agentModelRides(a) ? [model, effort] : ["", ""];
  if (!slot) return launchFree(a.id, name, node, ...rides, sessionId || "");
  launchAgent(a.id, name, node, ...rides, sessionId || "", slot);
}

// A new session, or a conversation gone on with, in the slot the server
// answers: the lowest free one for this account, or the one the
// conversation was recorded in for an agent that goes on only there. The
// server picks because it alone sees every start of the account (a second
// browser's, the phone's) and a session that ended since this page last
// read; the page's own count is what it draws meanwhile. A refusal is the
// server's sentence, and nothing opens.
async function launchFree(id, name, node, model = "", effort = "", sessionId = ""){
  const j = await postJSON("/api/agent/slot", {project: name, agent: id, ...(sessionId ? {conv: sessionId} : {})});
  if (j.error || !j.slot){ notify(j.error || "the controller named no slot to start in", true); return false; }
  launchAgent(id, name, node, model, effort, sessionId, j.slot);
  return true;
}

// An agent's session in a tab of its own, named for the agent: on one of
// the project's nodes, a new conversation or one resumed. Each agent's
// session is its own beside another's, in a tree of its own (session_dir),
// so one person may run several on a project at once.
function launchAgent(id, name, node, model = "", effort = "", sessionId = "", slot = 1){
  const a = agentById(id);
  if (!a) return;
  resumeFor = null;
  resumePick = null;
  slotHold(name, id, slot);
  if (state) drawProjects(state.projects);
  const p = (state?.projects || []).find(x => x.name === name);
  const nn = node ? (p?.session_nodes || []).find(x => x.id === node)?.name || node : "";
  // Its model and effort ride the argument, which bb-tty
  // holds to the agent's own lists.
  const me = (model ? `:m:${model}` : "") + (effort ? `:e:${effort}` : "");
  openTab({kind: "term", arg: agentArg(id, name) + (sessionId ? `:r:${sessionId}` : "") + me + slotArg(slot) + (node ? `:n:${node}` : ""),
           label: `${agentSlotName(a, slot)}: ${projLabel(name)}` + (nn ? ` (${nn})` : "")});
}
async function agentEnd(id, name, n, several, slot = 1){
  const a = agentById(id), said = agentSlotName(a, slot);
  const where = n.name ? ` on ${n.name}` : "";
  if (!await askYes(`End your ${said} session on ${projLabel(name)}${where}?\n\nThe transcript is kept and can be resumed later, but the conversation stops now.`)) return;
  resumeFor = null;
  if (state) drawProjects(state.projects);
  // Its tab and its row go on the press, and come back saying why on a
  // refusal (sessEndNow).
  const s = myAgentSession(id, name, slot);
  slotLetGo(name, id, slot);
  const j = await drawNow(() => sessEndNow(s, agentTab(id, name, several && n.id ? n.id : "", slot)),
                          () => endSession(s, n.id));
  if (j.error) return;
  notify(`ended your ${said} session on ${projLabel(name)}${where}`);
  await refresh();
  sessEndRead(s);
}

// ---- a new project's first session ------------------------------------------
// The brief the project was made with, editable, and the model and effort the
// session starts on, since nothing has started yet. Build it stages the brief
// for this account and opens the session, which takes it as its first prompt
// as it starts; Start without it opens one that was not given it and puts the
// brief away. Either way the brief leaves the project's tree then, and its
// notebook keeps it. Whichever agent the session is: Codex's and
// Copilot's first prompt is the brief as Claude's is, with their own models.
let briefFor = null;
// Its form: the brief over the model and effort this account's
// sessions here start on.
function briefDrawForm(){
  const at = document.querySelector('#briefModal [data-dlgform="brief"]');
  if (!at) return;
  at.innerHTML = formBox({groups: [
    {fields: [formField("briefText", "Brief", `<textarea id="briefText" spellcheck="false" aria-describedby="briefHint"></textarea>
      <div class="hint" id="briefHint">Build it starts the session on this. The brief then leaves the space, and its notebook keeps it.</div>`, {wide: true})]},
    {head: "Yours on this space", says: "What your sessions here start on.", fields: [
      formField("briefModel", "Model", `<select id="briefModel"></select>`),
      formField("briefEffort", "Effort", `<select id="briefEffort"></select>`)]}]});
}

async function openBrief(name, node, agent = ""){
  resumeFor = null;
  resumePick = null;
  if (state) drawProjects(state.projects);
  const p = (state?.projects || []).find(x => x.name === name);
  const a = agentOr(agent);
  if (!a) return;
  briefFor = {name, node, agent: a.id};
  $("briefTitle").textContent = `First ${a.name} session on ${projLabel(name)}`;
  $("briefErrWrap").hidden = true;
  $("briefText").value = "";
  // Its own models and efforts, its default first, opening on the ones this
  // account keeps for the space.
  const t = agentOffers(a, p), [mk, ek] = agentKept(a.id);
  for (const [id, xs, cur] of [["briefModel", t.models, p?.yours?.[mk] || ""],
                               ["briefEffort", t.efforts, p?.yours?.[ek] || ""]]){
    drawHTML($(id), optionList([["", `${a.name}'s default`], ...xs.map(v => Array.isArray(v) ? v : [v, v])], cur));
  }
  for (const b of ["briefGo", "briefSkip"]) $(b).disabled = true;
  $("briefModal").hidden = false;
  try{
    const j = await getJSON("/api/brief?project=" + encodeURIComponent(name));
    if (briefFor?.name !== name) return;
    if (j.error) throw new Error(j.error);
    $("briefText").value = j.text || "";
  }catch(e){
    dlgRefuse("briefErr", "could not read the brief: " + e.message);
  }
  for (const b of ["briefGo", "briefSkip"]) $(b).disabled = false;
}

function closeBrief(){ $("briefModal").hidden = true; briefFor = null; }

// Build it (skip false) or Start without it (skip true). The model and the
// effort are saved first, as the settings dialog saves them, so the session
// the press opens starts on them.
async function briefGo(skip){
  const f = briefFor;
  if (!f) return;
  const p = (state?.projects || []).find(x => x.name === f.name);
  const text = $("briefText").value.trim();
  const model = $("briefModel").value, effort = $("briefEffort").value;
  const fail = m => dlgRefuse("briefErr", m);
  if (!skip && !text) return fail("the brief is empty: Start without it starts a session with no brief");
  const b = $(skip ? "briefSkip" : "briefGo");
  const was = b.textContent;
  busy(b, "Starting");
  try{
    const [mk, ek] = agentKept(f.agent);
    if (model !== (p?.yours?.[mk] || "") || effort !== (p?.yours?.[ek] || "")){
      const j = await postJSON("/api/prefs", {project: f.name, [mk]: model, [ek]: effort});
      if (j.error) throw new Error(j.error);
    }
    const j = await postJSON("/api/brief", skip ? {project: f.name, action: "aside"}
                                                       : {project: f.name, action: "stage", text});
    if (j.error) throw new Error(j.error);
  }catch(e){
    unbusy(b, was);
    return fail(e.message);
  }
  unbusy(b, was);
  closeBrief();
  await launchFree(f.agent, f.name, f.node, ...(agentModelRides(agentById(f.agent)) ? [model, effort] : []));
  refreshSoon();
}

// What a node has and how busy it is, on its button in the chooser: the
// pick is a read (a card for the emulator, a quiet box), not a name.
function claudeNodeFacts(n){
  const s = n.sample || {};
  const bits = [];
  if (s.cpu_pct !== undefined) bits.push(`cpu ${s.cpu_pct}%`);
  if (s.mem_mb) bits.push(`${Math.round((s.mem_used_mb || 0) / 1024 * 10) / 10}/${Math.round(s.mem_mb / 1024)} GB`);
  if (n.gpu) bits.push(n.gpu);
  if ((n.tools || []).length) bits.push(n.tools.join(", "));
  return bits.join(" · ");
}

// The menu's second step: the model and effort a session starts on, picked
// each time, opening on the last ones picked here,
// and Start. Saved as this account's own for the project, which is what the
// launcher reads when the session starts, so nothing else changes.
let resumeModelNow = {project: "", model: ""};
function resumePicker(p, m, dlg, ns, several){
  const r = resumePick;
  const n = ns.find(x => x.id === r.node) || ns[0] || {};
  return agentPicker(p, m, dlg, n, several);
}

// What the last session here answered on, for Claude's default to name,
// read once per space the chooser opens on, in whichever Model it shows.
function rmLastSaid(a, model){
  return `${a.name}'s default (last session: ${(spaceOffers().models.find(([x]) => x === model) || [])[1] || model})`;
}
function rmLastModel(p){
  if (resumeModelNow.project === p.name) return;
  resumeModelNow = {project: p.name, model: ""};
  getJSON(`/api/claude-now?project=${encodeURIComponent(p.name)}`)
    .then(j => {
      if (!j.model || resumeModelNow.project !== p.name) return;
      resumeModelNow.model = j.model;
      // ...in the Model of the agent whose pick is the space's own.
      const a = AGENTS.find(x => x.model_from === "space");
      if (a) document.querySelectorAll(`#rmModel[data-agent="${CSS.escape(a.id)}"] option[value=""], #rmStartModel[data-agent="${CSS.escape(a.id)}"] option[value=""]`)
        .forEach(o => { o.textContent = rmLastSaid(a, j.model); });
    })
    .catch(() => {});
}

// What New and Resume start on: the
// agent picked's model and effort under it, this person's kept ones for
// the space, saved as they change, so New and Resume start at once where
// they turned the chooser to a step of its own. Restart keeps its step.
// The models and efforts Start offers for an agent on a space, each a
// value or a [value, label] pair: its own list, the ones the space's router
// offers, or the space's own dialog's.
function agentOffers(a, p){
  if (a.model_from === "space") return spaceOffers();
  if (a.model_from === "router") return routerModels(p);
  return AGENT_MODELS[a.id] || {models: [], efforts: []};
}
function rmStartOn(p, a){
  const t = agentOffers(a, p);
  if (!t.models.length && !t.efforts.length) return "";
  const [mk, ek] = agentKept(a.id), cur = p.yours || {};
  const first = a.model_from === "space" && resumeModelNow.project === p.name && resumeModelNow.model ? rmLastSaid(a, resumeModelNow.model) : `${a.name}'s default`;
  const sel = (id, label, rows, v, def) => formField(id, label, `<select id="${id}" data-agent="${esc(a.id)}">${optionList([["", def], ...rows], v)}</select>`);
  const warn = a.model_from === "router" ? routerSays(p, cur[mk] || "") : "";
  // Picked, kept at once (no foot): a form's fields all the same.
  return `${formBox({cls: "rmfields rmstarton", fields: [t.models.length ? sel("rmStartModel", "Model", t.models, cur[mk] || "", first) : "",
    t.efforts.length ? sel("rmStartEffort", "Effort", t.efforts, cur[ek] || "", `${a.name}'s default`) : ""]})}${
    warn ? `<div class="rmstate warn">${esc(warn)}</div>` : ""}`;
}

// The same step for another agent's new conversation: which
// agent, on which node, and that agent's own models and efforts, its
// default first; Start opens it. Nothing is saved: the pick rides the
// terminal's argument.
// Any model's models: the router's, as the project row
// carries them, each said with its provider, its context and its price
// where the router knows them; none when no router allows the project.
// A model walked with the open agent and AerieOS's tools is marked; the
// rest say untested and are offered all the same. One whose context cannot
// hold the briefing and the house rules says so here and under the picker.
function routerModels(p){
  const rows = p?.router?.models || [];
  const price = m => m.in_cost ? ` $${(m.in_cost * 1e6).toFixed(2)}/$${(m.out_cost * 1e6).toFixed(2)} per M` : "";
  const ctx = m => m.context ? ` ${Math.round(m.context / 1000)}k` : "";
  const mark = m => m.walked ? "" : routerTooSmall(p, m) ? " · too small for the briefing" : " · untested";
  return {models: rows.map(m => [m.id, `${m.id}${ctx(m)}${price(m)}${mark(m)}`]), efforts: []};
}
// Whether a model's context is under what the briefing and the house rules
// take (the server's count, bytes over four, with a quarter kept for the
// conversation): the picker's mark and Start's sentence.
function routerTooSmall(p, m){
  const need = p?.router?.briefing_tokens || 0;
  return !!(m?.context && need && m.context < need * 1.25);
}
function routerSays(p, id){
  const m = (p?.router?.models || []).find(x => x.id === id);
  if (!m || !routerTooSmall(p, m)) return "";
  return `${id}'s context (${Math.round(m.context / 1000)}k) is under what the briefing and the house rules take (about ${
    Math.round((p.router.briefing_tokens || 0) / 1000)}k): it starts without room for the conversation.`;
}

function agentPicker(p, m, dlg, n, several){
  const r = resumePick, a = agentOr(r.agent), t = agentOffers(a, p);
  const said = agentSlotName(a, r.slot || 1), as = (r.slot || 1) > 1 ? ` as ${said}` : "";
  // The default first, saying what the last session here answered on where
  // the agent's pick is the space's own and that is known.
  const first = a.model_from === "space" && resumeModelNow.project === p.name && resumeModelNow.model ? rmLastSaid(a, resumeModelNow.model) : `${a.name}'s default`;
  const opts = (xs, cur, def = `${a.name}'s default`) => [`<option value="">${esc(def)}</option>`]
    .concat(xs.map(v => { const [val, label] = Array.isArray(v) ? v : [v, v]; return `<option value="${esc(val)}"${val === cur ? " selected" : ""}>${esc(label)}</option>`; })).join("");
  drawHTML(m, `${rmTitle(p)}<div class="field rmhead"><b>${r.restart ? `Restart your ${esc(said)} session`
      : r.sessionId ? `Resume the ${esc(a.name)} conversation` : `A new ${esc(a.name)} conversation`}</b><span class="rmfacts">${
      r.restart ? (r.sessionId ? (r.when ? `ending the one running, resuming the one from ${esc(ago(r.when))} · ` : "ending the one running, resuming its conversation · ") : "ending the one running · ")
        : r.sessionId && (r.when ?? p.last_agents?.[a.id]?.when) ? `from ${esc(ago(r.when ?? p.last_agents[a.id].when))} · ` : ""}${esc(a.product)}${
      several || n.name ? ` on ${esc(n.name || "")}` : ""}${r.restart ? "" : esc(as)}</span></div>
    <div class="field">${formBox({cls: "rmfields", fields: [
      formField("rmModel", "Model", `<select id="rmModel" data-agent="${esc(a.id)}">${opts(t.models, r.model, first)}</select>`),
      formField("rmEffort", "Effort", `<select id="rmEffort">${opts(t.efforts, r.effort)}</select>`)]})}</div>
    ${dlgFoot(`<button type="button" data-back>Back</button>`,
      `<button type="button" class="${r.restart ? "caution" : "primary"}" data-start>${r.restart ? "Restart" : "Start"}</button>`, `<span class="state" id="rmSay"></span>`)}`);
  m.dataset.pick = p.name;
  rmPut(dlg, m, dlg.querySelector(":scope > .resumemenu"));
  const say = () => { if (a.model_from === "router"){ const w = routerSays(p, r.model); const el = m.querySelector("#rmSay"); el.textContent = w; el.classList.toggle("warn", !!w); } };
  m.querySelector("#rmModel").onchange = e => { r.model = e.target.value; say(); };
  m.querySelector("#rmEffort").onchange = e => { r.effort = e.target.value; };
  say();
  m.querySelector("[data-back]").onclick = () => { resumePick = null; drawProjects(state.projects); };
  m.querySelector("[data-start]").onclick = async e => {
    const label = r.restart ? "Restart" : "Start";
    // No question here: this step is the question (what ends, what resumes,
    // Back beside Restart). The picks are kept as this person's for the
    // space, per agent, so the step opens on them next time; the session
    // starts on them either way.
    const [mk, ek] = agentKept(a.id);
    busy(e.target, r.restart ? "Restarting" : "Starting");
    if (r.model !== (p.yours?.[mk] || "") || r.effort !== (p.yours?.[ek] || "")){
      const j = await postJSON("/api/prefs", {project: p.name, [mk]: r.model, [ek]: r.effort});
      if (j.error){ unbusy(e.target, label); m.querySelector("#rmSay").textContent = j.error; return; }
      if (p.yours) Object.assign(p.yours, {[mk]: r.model, [ek]: r.effort});
    }
    if (r.restart){
      const why = await restartNow(p.name, r, t => { const el = document.querySelector("#rmSay"); if (el) el.textContent = t; });
      if (why){ unbusy(e.target, label); m.querySelector("#rmSay").textContent = why; return; }
    }
    resumePick = null;
    startAgent(a.id, p.name, r.sessionId, r.node, r.slot || 1, r.model, r.effort);
  };
  rmLastModel(p);
  rmHold(m, p.name);
}

// The chooser's title, each step's: the space whose agents it starts and
// holds.
function rmTitle(p){
  return `<h3 id="rmTitle">Agents on ${esc(projectName(p.name))}</h3>`;
}
function placeResumeMenu(){
  const p = (state?.projects || []).find(x => x.name === resumeFor);
  const dlg = resumeHostNow();
  const ns = claudeNodes(p), several = ns.length > 1;
  if (!p || !dlg || !resumeButton(p.name)){ resumeFor = null; return; }
  let m = document.createElement("div");
  m.className = "box resumemenu";
  m.id = "resumemenu";
  // The second step takes the first's place.
  if (resumePick?.project === p.name) return resumePicker(p, m, dlg, ns, several);
  // Three bands: every session of yours on the
  // project, each agent's each slot on whichever node, with its state and
  // its Open, Restart and End; then Start, one line per agent installed on
  // the node picked, its New taking the lowest slot free; then Resume, your
  // conversations here to go on with, one running in a session of yours
  // shown and not offered, since two would write over each other. With
  // several nodes the node picker on top and its facts under it; the
  // project's default agent first.
  const at = several ? n => n.id : () => "";
  const mine = mySlots(p.name);
  const nodeOf = x => ns.find(y => y.id === x.row.node_id) || {id: x.row.node_id || "", name: x.row.node || ""};
  const runsOn = n => mine.some(x => !n.id || x.row.node_id === n.id);
  if (rmNode.project !== p.name || !ns.some(n => n.id === rmNode.node))
    rmNode = {project: p.name, node: (ns.find(runsOn) || ns.find(n => n.id === p.session_node) || ns[0] || {}).id || ""};
  const n = ns.find(x => x.id === rmNode.node) || ns[0];
  const line = (who, state, presses, cls = "", whoHtml = "") => `<div class="rmline${cls}"><span class="rmwho">${whoHtml || `<b>${esc(who)}</b>`}${
      state ? `<span class="rmsays">${esc(state)}</span>` : ""}</span><div class="actbar rmacts">${presses}</div></div>`;
  const STATE_WORDS = {working: "working", waiting: "waiting for you", asking: "asking you"};
  // Yours running: each agent's presses the same, naming its agent, its
  // slot (data-slot) and its node.
  const runningLine = x => {
    const nd = nodeOf(x), id = x.agent.id;
    const words = [STATE_WORDS[x.row.claude?.state] || "running", several && nd.name ? `on ${nd.name}` : ""].filter(Boolean).join(" · ");
    const sl = ` data-slot="${x.slot}"`;
    return line(agentSlotName(x.agent, x.slot), words,
      `<button data-aopen="${esc(id)}" data-node="${esc(at(nd))}"${sl} class="primary" title="open your session's tab">Open</button>`
        + `<button data-arestart="${esc(id)}" data-nid="${esc(nd.id)}"${sl} title="end it and resume the same conversation">Restart</button>`
        + `<button data-aend="${esc(id)}" data-nid="${esc(nd.id)}"${sl} class="caution" title="end your session here">End</button>`, " live");
  };
  // Start: a new conversation of each agent on the node picked, in the
  // lowest slot free, or why there is none.
  const startLine = (a, pick = "") => {
    const node = at(n);
    const line_ = (who, state, presses) => line(who, state, presses, "", pick);
    if (!agentSigned(a, n))
      return line_(a.name, "not signed in here",
        `<button data-asignin="${esc(a.id)}" data-nid="${esc(n.id)}" title="opens ${esc(n.name)} on the Installed page, at its ${esc(a.name)} sign-in">Sign in</button>`);
    const slot = freeSlot(p.name, a.id);
    const cap = Math.min(AGENT_MAX_SLOTS, p.prefs?.agent_slots || 3);
    if (!slot) return line_(a.name, `${cap} running, the most here: end one to start another`, "");
    const as = slot > 1 ? `, as ${agentSlotName(a, slot)}` : "";
    return line_(a.name, slot > 1 ? `as ${agentSlotName(a, slot)}` : "",
      `<button data-anew="${esc(a.id)}" data-node="${esc(node)}" data-slot="${slot}" title="a new conversation${esc(as)}">New</button>`);
  };
  // The agents Start offers on the node picked: the ones installed there
  // that the space has not switched off, the space's default first.
  const here = () => {
    const first = p.prefs?.agent_default || agentFirst()?.id;
    return agentsLive().filter(a => (n.agents || []).includes(a.id)
        && !(p.prefs?.agents_off || []).includes(a.id))
      .sort((x, y) => (y.id === first) - (x.id === first));
  };
  // One line for Start: the agents installed on the
  // node picked as a pulldown, the project's default first, and the one
  // picked's state and its press beside it; a plain name when there is one.
  const startBand = () => {
    const list = here();
    if (!list.length) return `<div class="rmstate">No coding agent this space uses is installed on ${esc(n.name || "its node")}.</div>`;
    if (rmAgent.project !== p.name || !list.some(a => a.id === rmAgent.agent)) rmAgent = {project: p.name, agent: list[0].id};
    const a = list.find(x => x.id === rmAgent.agent);
    const can = agentSigned(a, n) && freeSlot(p.name, a.id);
    return startLine(a, list.length > 1 ? `<select id="rmAgentSel" aria-label="the coding agent to start">${optionList(list.map(x => [x.id, x.name]), a.id)}</select>` : "")
      + (can ? rmStartOn(p, a) : "");
  };
  // Resume: your conversations here with the agent Start has picked, as
  // one pulldown (a list of rows with a button each was the longest thing
  // on the card), so the boxes above are the ones it goes on with; newest
  // first, each said by its label, or its first words where
  // it has none, its agent and when; one press beside it, the picked one's
  // note under it (its first words where it has a label, or where they
  // were cut), and the way to all of them, in the notebook's Sessions view.
  // A coding agent whose last turn here found no conversation where its
  // pack says it keeps them: said under Resume, so its missing rows have a
  // reason rather than the list being quietly short.
  const unfoundLines = () => Object.entries(rmConvs.unfound || {}).map(([id, u]) =>
    `<div class="rmfirst rmnote">${esc(agentOr(id)?.name || id)}'s conversations are not where its pack says (${esc(u.expected)}), so they cannot be listed or resumed here: its pack needs correcting.</div>`).join("");
  const convs = () => {
    if (rmConvs.project !== p.name || rmConvs.rows === null)
      return `<div class="rmstate">${rmConvs.error ? esc(rmConvs.error) : "Reading your conversations here…"}</div>`;
    const picked = here().find(a => a.id === rmAgent.agent);
    // One with nothing said in it and no label is not one to go on with (an
    // agent started and ended before a word): the Sessions view lists it.
    const rows = rmConvs.rows.filter(r => picked && agentOr(r.agent)?.id === picked.id && (r.first || r.label));
    const allLink = () => `<button type="button" class="link rmall" data-rmall title="every conversation of yours on this space: read, label, keep or delete one">${
        rmConvs.rows.length === 1 ? "Your conversation here" : `All ${rmConvs.rows.length} conversations`}</button>`;
    if (!rows.length) return `<div class="rmstate">${picked ? `No ${esc(picked.name)} conversation here yet` : "None yet"}: one started here is kept to go on with.</div>${
        rmConvs.rows.length ? allLink() : ""}`;
    if (rmConv.project !== p.name || !rows.some(r => r.id === rmConv.id)) rmConv = {project: p.name, id: rows[0].id};
    const r = rows.find(x => x.id === rmConv.id);
    const a = agentOr(r.agent), live = mine.find(x => x.row.claude?.conv === r.id);
    // Every slot of its agent taken: said in the press's place, not offered
    // and then refused on the press.
    const to = live ? {slot: 0, held: 0} : resumeSlot(p.name, a.id, r), full = !live && !to.slot && !to.held;
    // Cut short enough that its agent and when still show in the closed
    // pulldown; the whole of the picked one's first words is under it.
    const CUT = 26;
    const says = x => x.label || x.first;
    const opt = x => { const w = says(x); return `<option value="${esc(x.id)}"${x.id === r.id ? " selected" : ""}>${
      esc(w.length > CUT ? w.slice(0, CUT - 1).trimEnd() + "…" : w)} · ${esc(agentOr(x.agent)?.name || x.agent || "")} · ${esc(ago(x.at))}${x.kept ? " · kept" : ""}</option>`; };
    const under = r.note || (r.first && (r.label || r.first.length > CUT) ? r.first : "");
    return `<div class="rmline rmconv"><span class="rmwho rmpick"><select id="rmConvSel" aria-label="the conversation to go on with">${rows.map(opt).join("")}</select></span>${
        live ? `<span class="rmsays rmin">running in ${esc(agentSlotName(live.agent, live.slot))}</span>`
        : full ? `<span class="rmsays rmin">every ${esc(a.name)} session you may run here is running</span>`
        : to.held ? `<span class="rmsays rmin">goes on only in ${esc(agentSlotName(a, to.held))}, where it was recorded: end that session to resume this</span>`
             : `<div class="actbar rmacts"><button data-cv="${esc(r.id)}" data-cvagent="${esc(a.id)}" data-cvat="${esc(String(r.at))}" data-node="${esc(at(n))}" data-slot="${to.slot}" title="go on with this conversation${
                 to.slot > 1 ? esc(`, as ${agentSlotName(a, to.slot)}`) : ""}">Resume</button></div>`}${
        under ? `<div class="rmfirst${r.note ? " rmnote" : ""}">${esc(under)}</div>` : ""}</div>
      ${allLink()}`;
  };
  const facts = n && claudeNodeFacts(n);
  // Each line a dialog's field band, a group of them headed by a label as
  // every dialog's are, and Close at its foot.
  const html = rmTitle(p) + (!ns.length
    // No node, or one that refused, and there is nowhere else: a session
    // runs on a node and this container carries no Claude Code. The reason,
    // and no choice under it: a menu with nothing in it would be a button
    // that lies.
    ? `<div class="field"><div class="rmstate bad">${esc(p.session_why)}</div></div>`
    // Several nodes are the house's node picker (nodePick, the node-switcher
    // rule), which holds any number of them; one where a session of yours
    // runs says so after its name.
    : `${several ? `<div class="field rmnodes">${nodePick("rmNodeSel",
          ns.map(x => ({id: x.id, name: runsOn(x) && mine.length ? `${x.name} · yours running` : x.name})), n.id)}${
          facts ? `<div class="rmfacts">${esc(facts)}</div>` : ""}</div>`
        : n.name ? `<div class="field rmhead"><b>${esc(n.name)}</b>${facts ? `<span class="rmfacts">${esc(facts)}</span>` : ""}</div>` : ""}${
        mine.length ? `<div class="field rmgroup"><label class="rmtitle">Yours here</label>${mine.map(runningLine).join("")}</div>` : ""}${
        n.where !== "node" ? `<div class="field"><div class="rmstate bad">${esc(n.why)}</div></div>`
          : `<div class="field rmgroup"><label class="rmtitle">Start</label>${startBand()}</div>
             <div class="field rmgroup"><label class="rmtitle">Resume</label>${convs()}${unfoundLines()}</div>`}`)
    + `<div class="foot"><span class="sp"></span><button type="button" data-rmclose>Close</button></div>`;
  // The same menu as the one up already is left where it is:
  // drawn again on every poll, its buttons were replaced under the
  // pointer and its entrance played again, so a press that began on one
  // button ended on another and did nothing, and it blinked.
  const was = dlg.querySelector(":scope > .resumemenu");
  // What the last session answered on, read for this space whatever is
  // drawn: a menu left as it was returned before the read below, and a
  // space's model read again (a new session since) was never asked for.
  rmLastModel(p);
  if (was && was.dataset.for === p.name && !was.dataset.pick && was.dataset.sig === html) return;
  // ...and the same step drawn again with something new (its node's figures
  // at each heartbeat, your conversations landing, another node or agent
  // picked) is brought up to date where it is. Put in the old one's place,
  // as it was, every button and pulldown was a new one: a press that began
  // on New ended on a button no longer there and did nothing, and a pulldown
  // open at the time shut.
  if (was && was.dataset.for === p.name && !was.dataset.pick){
    const had = was.contains(document.activeElement);
    m = was;
    m.dataset.sig = html;
    patch(m, html, true);
    // What had the focus is gone from it (a New whose slot was taken): the
    // box has it, as a box put in another's place does.
    if (had && !m.contains(document.activeElement)){ m.setAttribute("tabindex", "-1"); m.focus({preventScroll: true}); }
  } else {
    // The box as it opens, or in the place of another step's (Back from the
    // second), which it takes without its entrance: it faded in twice.
    m.dataset.for = p.name;
    m.dataset.sig = html;
    patch(m, html, true);
    rmPut(dlg, m, was);
  }
  m.querySelectorAll("[data-rmclose]").forEach(b => b.onclick = () => closeResumeMenu());
  const nsel = m.querySelector("#rmNodeSel");
  if (nsel) nsel.onchange = () => { rmNode = {project: p.name, node: nsel.value}; placeResumeMenu(); };
  const asel = m.querySelector("#rmAgentSel");
  if (asel) asel.onchange = () => { rmAgent = {project: p.name, agent: asel.value}; placeResumeMenu(); };
  const csel = m.querySelector("#rmConvSel");
  if (csel) csel.onchange = () => { rmConv = {project: p.name, id: csel.value}; placeResumeMenu(); };
  // All of them: the notebook's Sessions view, where each is read, labeled,
  // kept or deleted.
  m.querySelectorAll("[data-rmall]").forEach(b => b.onclick = () => {
    resumeFor = null;
    drawProjects(state.projects);
    openNotebook(p.name, "sessions");
  });
  const slotOf = b => +(b.dataset.slot || 1);
  const nodeBy = id => ns.find(x => x.id === id) || {id: "", name: ""};
  // Model and Effort kept as they change: the page has the pick at once,
  // the server follows, and a refusal puts the old one back and says why.
  m.querySelectorAll("#rmStartModel, #rmStartEffort").forEach(sel => sel.onchange = async () => {
    const key = agentKept(sel.dataset.agent)[sel.id === "rmStartModel" ? 0 : 1];
    const was = p.yours?.[key] || "", v = sel.value;
    p.yours = {...(p.yours || {}), [key]: v};
    placeResumeMenu();
    const j = await postJSON("/api/prefs", {project: p.name, [key]: v});
    if (j.error){ p.yours = {...(p.yours || {}), [key]: was}; placeResumeMenu(); notify(j.error, true); }
  });
  // A new conversation starts at once on the picks above. A new project's
  // first session goes to its brief instead, which asks the same two beside
  // the brief.
  // (A brief still waiting is the first prompt whichever agent starts.)
  const kept = ag => { const [mk, ek] = agentKept(ag); return [p.yours?.[mk] || "", p.yours?.[ek] || ""]; };
  // Which slot it starts in is asked of the server on the press (slot 0:
  // launchFree), the button dead with its ring until that answers. A
  // start redraws the chooser away; anything else (a refusal under the
  // server's sentence, the brief's dialog, the way to a sign-in) gives the
  // button back.
  const asked = async (b, start) => {
    const word = b.textContent;
    busy(b, "Starting");
    if (await start() !== true) unbusy(b, word);
  };
  m.querySelectorAll("[data-anew]").forEach(b => b.onclick = () =>
    asked(b, () => startAgent(b.dataset.anew, p.name, null, b.dataset.node, 0, ...kept(b.dataset.anew))));
  // A conversation picked to go on with, at once, in the lowest slot of its
  // agent free, on that agent's kept model and effort.
  m.querySelectorAll("[data-cv]").forEach(b => b.onclick = () => {
    const ag = agentOr(b.dataset.cvagent)?.id || "";
    if (!ag) return notify(agentGoneWhy(b.dataset.cvagent), true);
    asked(b, () => startAgent(ag, p.name, b.dataset.cv, b.dataset.node, 0, ...kept(ag)));
  });
  m.querySelectorAll("[data-aopen]").forEach(b => b.onclick = () =>
    launchAgent(b.dataset.aopen, p.name, b.dataset.node, "", "", "", slotOf(b)));
  m.querySelectorAll("[data-arestart]").forEach(b => b.onclick = () =>
    agentRestart(p.name, nodeBy(b.dataset.nid), several, b.dataset.arestart, slotOf(b)));
  m.querySelectorAll("[data-aend]").forEach(b => b.onclick = () =>
    agentEnd(b.dataset.aend, p.name, nodeBy(b.dataset.nid), several, slotOf(b)));
  m.querySelectorAll("[data-asignin]").forEach(b => b.onclick = () => {
    resumeFor = null;
    drawProjects(state.projects);
    openNodeClaude(b.dataset.nid, b.dataset.asignin);
  });
  rmHold(m, p.name);
}
