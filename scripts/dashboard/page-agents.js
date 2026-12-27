"use strict";
// The coding agents a session may run. The page names none itself: the
// server sends the table (agents.py page_rows: the shipped in their order,
// then the ones installed packs bring) inside the page, where it is read as
// this script loads, and again with each status read. A place on the page
// that needs to know which agent a session name or a terminal argument is
// asks here, so another agent is a row of data and nothing on the page. A
// row whose `live` is false is planned and not wired: no name is read as
// its and no Start offers it.

// ---- the table ----
// The rows, with each one's models and efforts (what Start's model and
// effort step offers for it) and which of AerieOS's guards hold for it and
// through what, as a space's settings say it rather than implying parity.
const AGENTS = [], AGENT_MODELS = {}, AGENT_GUARDS = {};
// The word a record stores for a change a session made, whichever agent
// ran it (agents.py SESSION_WORD): the table's to say, with its rows.
let AGENT_SESSION_WORD = "";

// The table as the server sends it: every row replaced in the server's
// order, and one it no longer sends dropped with its models and guards.
function agentsAdopt(table){
  if (!Array.isArray(table?.agents)) return;
  AGENT_SESSION_WORD = String(table.session_word || "");
  const want = table.agents.filter(r => r && r.id);
  for (const a of AGENTS) if (!want.some(r => r.id === a.id)){ delete AGENT_MODELS[a.id]; delete AGENT_GUARDS[a.id]; }
  // `signin`: its manifest says how it signs in, so the page signs it in.
  AGENTS.splice(0, AGENTS.length, ...want.map(r => ({id: r.id, name: r.name, product: r.product, command: r.command,
    provider: r.provider || "", live: r.live !== false, signin: !!r.signin,
    // Whether a session of it is refused while its account is signed out,
    // or starts and asks in its own terminal.
    heldSignedOut: !!r.held_signed_out,
    // Whether its program goes on with a conversation only in the tree it
    // was recorded in: Resume then picks that tree's slot (resumeSlot).
    resumeSameTree: !!r.resume_same_tree,
    // Whether it has plugins of its own an account adds, and how what an
    // account added to it is changed, in its row's words.
    plugins: !!r.plugins, extras: r.extras || "",
    // Where Start's models are read (its own list, the space's router, or the
    // space's own dialog, whose pick the launcher reads and no argument
    // carries), and the keys this account's kept model and effort are under.
    // Whether its program reads agent skills, so a space's packs give it theirs.
    skills: !!r.skills,
    model_from: r.model_from || "list", kept: Array.isArray(r.kept) ? r.kept : [`${r.id}_model`, `${r.id}_effort`]})));
  for (const r of want){
    // A row whose models are its own list offers what it lists, none
    // included; one that reads them elsewhere (the space's router) has no
    // list of its own to offer.
    if ((r.models || []).length || (r.efforts || []).length || (r.model_from || "list") === "list")
      AGENT_MODELS[r.id] = {models: Array.isArray(r.models) ? r.models : [], efforts: Array.isArray(r.efforts) ? r.efforts : []};
    else delete AGENT_MODELS[r.id];
    AGENT_GUARDS[r.id] = r.guards || "";
  }
}
// ...and as the page carries it, read once as this script loads.
try { agentsAdopt(JSON.parse(document.getElementById("agentsTable")?.textContent || "{}")); } catch (e) { /* the status read brings it */ }

// ---- reading names ----
// The agent a record, an argument or a press that names none means: the
// table's first.
const agentFirst = () => AGENTS[0] || null;
// The agent a record or a press names, the first of the table where it
// names none (a record from before agents were named), and null where it
// names one this install does not have: another agent is never taken for
// it, since a conversation resumes only in the program it is with. A
// caller holds null as "not here".
const agentOr = id => agentById(id) || (id ? null : AGENTS[0]) || null;
// The keys this account's kept model and effort for a space are under.
const agentKept = id => agentById(id)?.kept || [`${id}_model`, `${id}_effort`];
// Whether an agent's model and effort ride the terminal's argument: all but
// the one whose pick is the space's own, which its launcher reads.
const agentModelRides = a => a?.model_from !== "space";
// The agents a session may run today, Claude first.
function agentsLive(){ return AGENTS.filter(a => a.live); }
function agentById(id){ return AGENTS.find(a => a.id === id) || null; }
// Who an account is signed in as with each agent, in the agents' order, as
// "Claude: a@x · ChatGPT: b@y", from a record's agents ({id: emails}), with
// Claude's own field for a server that sends only it; "" for none.
function agentLogins(rec){
  const by = {...(rec?.claude ? {claude: rec.claude} : {}), ...(rec?.agents || {})};
  return AGENTS.filter(a => by[a.id]).map(a => `${esc(a.name)}: ${esc(by[a.id])}`).join(" · ");
}
// The most sessions of one agent a person may have on one project, and the
// mark a second one's name carries (agents.py MAX_SLOTS, SLOT_SEP).
const AGENT_MAX_SLOTS = 9;
// {agent, stem, slot} for a session name with its account prefix already
// off (`claude-alpha`, `claude-alpha~2` its second slot), or null for
// a shell or anything else. The stem is the project's tmux name in either.
function agentOfSession(base){
  const b = String(base ?? "");
  for (const a of agentsLive())
    if (b.startsWith(a.id + "-") && b.length > a.id.length + 1){
      const tail = b.slice(a.id.length + 1), m = tail.match(/~([2-9])$/);
      const stem = m ? tail.slice(0, -m[0].length) : tail;
      return stem ? {agent: a, stem, slot: m ? +m[1] : 1} : null;
    }
  return null;
}
// {agent, project, slot, rest} for a terminal argument
// (`claude:alpha:r:UUID`, `claude:alpha:s:2`), or null for any other.
function agentOfArg(arg){
  const s = String(arg ?? "");
  for (const a of agentsLive())
    if (s.startsWith(a.id + ":")){
      const rest = s.slice(a.id.length + 1), m = rest.match(/:s:([1-9])(?::|$)/);
      return {agent: a, project: rest.split(":")[0], slot: m ? +m[1] : 1, rest};
    }
  return null;
}
// A coding agent's session as a person says it: "ChatGPT on web", by the
// agent its name carries and the project's own name, never the tmux one.
function agentSessionWords(name){
  const b = tmuxBase(name), at = agentOfSession(b);
  if (!at) return b;
  return `${agentSlotName(at.agent, at.slot)} on ${projLabel(projFor(at.stem) ?? at.stem)}`;
}
// An agent's slot as a person reads it: its name, then its name and 2;
// the table's first for a session that names none.
const agentSlotName = (a, slot = 1) => `${a?.name || AGENTS[0]?.name || ""}${slot > 1 ? ` ${slot}` : ""}`;
// What a count of agent sessions is called: the one agent's name when they
// are all one agent's ("2 of them Claude"), else "coding agents".
function agentsWord(names){
  const ids = new Set(names.map(n => agentOfSession(tmuxBase(n))?.agent.id).filter(Boolean));
  return ids.size === 1 ? agentById([...ids][0]).name : "coding agents";
}
// Who a record says asked, when it was a session (the stored word for any
// session's): the agent it names, by its id where its pack is gone, or the
// table's first for a record that names none, whose sessions were the only
// ones before a record named its agent.
function agentAsker(rec){ return rec?.agent ? agentById(rec.agent)?.name || rec.agent : AGENTS[0]?.name || ""; }
// Who did it, from the word a record stores: a session by its agent's name
// (agentAsker, with the record that names it), a person as "you", and
// anything else as it is stored. Without a record a session reads the table's first.
function byWho(by, rec){ return by && by === AGENT_SESSION_WORD ? agentAsker(rec) : by || ""; }
// The argument that opens an agent's session on a project: `claude:alpha`.
function agentArg(id, project){ return `${(agentById(id) || AGENTS[0])?.id || id}:${project}`; }
// ...and its slot's, which bb-tty reads by suffix before the boot, so
// it goes after a resume, a model and an effort, and before a node.
const slotArg = slot => slot > 1 ? `:s:${slot}` : "";
