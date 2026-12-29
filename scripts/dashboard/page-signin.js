// The Claude sign-in, which is one account's on one node: who this account
// is signed in as there, the flow that signs that node in, the code a
// person pastes back into it, and signing that node out. Drawn inside the
// agent's row of the Installed page on that node, and reached
// from a project's Claude button when its node has no sign-in yet.
//
// One classic script beside index.html (docs/design-language.md, Files):
// pure declarations, nothing runs at load. What runs at load is
// page-boot.js's, under the section's header.

"use strict";

// ---- a coding agent's sign-in ---------------------------------------------

// Who this account is signed in to a coding agent as on a node, {email,
// plan}, or null. A report, from that node, kept per agent (claudegrant.py):
// the login itself is the machine's, and no other node's counts for it.
const agentOn = (id, nid) => { const v = state?.agent_auth?.[id]?.nodes?.[nid]; return v && !v.refused ? v : null; };
// ...and the account a node's files still name though the agent's own
// program refused it there, {email, plan, refused}: a sign-in to make again.
const agentRefused = (id, nid) => { const v = state?.agent_auth?.[id]?.nodes?.[nid]; return v?.refused ? v : null; };

// What the sign-in has to say that the node list does not carry, as one
// string: the Nodes tab repaints when this moves as well as on its own
// revision, so a link arriving or a code being taken shows at once.
function signinRev(){
  const lg = state?.signin || {};
  return JSON.stringify([state?.agent_auth || {}, lg.node, lg.agent, lg.running, lg.url, lg.code,
                         lg.waiting, lg.sent, lg.done, lg.ok, lg.error,
                         state?.can?.admin, claudeSessions().length]);
}

// The code being typed, kept here and not in the field: the tab repaints on
// every heartbeat, and a field that emptied itself under a thumb mid-paste
// is how this looked broken. Whether the field had the focus is kept the
// same way, from its own focus and blur.
let signinCode = "";
let signinHadFocus = false;
// What the last press on a node answered, when it was a refusal: on the
// row, not only in a toast.
let signinSaid = {};

// Why a sign-in cannot be made on this node now, or "": the server's own
// test (signin.cannot), said before the press.
function signinCannot(n, id = ""){
  if (n.state !== "online") return `${n.name} is ${n.state === "draining" ? "paused" : n.state || "not online"} and takes no new work: sign in or out there when it takes work again`;
  if (n.live === false) return `${n.name} is not answering: sign in or out there when it is back`;
  if (!n.reported?.session?.up) return `${n.name} runs no sessions, so there is nowhere for a ${agentOr(id)?.name || "coding agent's"} login to live`;
  return "";
}

// This account's sessions of an agent open on a node, as project names:
// signing out there pulls the ground from under them. Every slot of each,
// as the server counts them (a second session alone left Sign out live,
// and the press was refused).
function signinBusy(n, id = ""){
  id = agentOr(id)?.id || id;
  return (state?.projects || []).filter(p => mySlots(p.name).some(x => x.agent.id === id && x.row.node_id === n.id)).map(p => p.name);
}

// The sign-in's part of a node's Claude Code section. Every state is one
// action bar: what is so on its `.state` line, the press after it, and the
// reason a press is dead on a line of its own under it.
// The words of a sign-in still waiting for its link, with what shows it is
// going: the moving ellipsis and how long it has been (the progress rule: a
// word and its time, never a bar), and past SIGNIN_SLOW_S one plain line of
// what to do, since a program that never prints its link waits for good.
const SIGNIN_SLOW_S = 45;
let signinClock = null;
function signinWaited(lg){
  const s = lg.since ? Math.max(0, Math.floor(Date.now() / 1000 - lg.since)) : 0;
  return s >= 60 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${s} s`;
}
function signinWaitWords(lg, word, timed = true){
  // The dots and the clock tick while one is on the page, and stop with it.
  if (!signinClock) signinClock = setInterval(() => {
    const es = document.querySelectorAll("[data-siwait]");
    if (!es.length){ clearInterval(signinClock); signinClock = null; return; }
    es.forEach(e => { const lg = state?.signin || {}, clock = e.querySelector(".siwaited");
      if (clock) clock.textContent = signinWaited(lg);
      // ...every ellipsis of its card, the line above it included.
      (e.closest(".ndsignin") || e).querySelectorAll(".dots").forEach(d => { d.textContent = ".".repeat(Math.floor(Date.now() / 400) % 4); });
      const late = e.closest(".ndsignin")?.querySelector(".sislow");
      if (late) late.hidden = !(lg.since && Date.now() / 1000 - lg.since >= SIGNIN_SLOW_S); });
  }, 400);
  return `<span class="state" data-siwait>${esc(word)}<span class="dots"></span>${
    timed ? ` <span class="dim"><span class="siwaited">${esc(signinWaited(lg))}</span> so far</span>` : ""}</span>`;
}
const signinSlow = (lg, a, n) => `<div class="hint warn sislow"${lg.since && Date.now() / 1000 - lg.since >= SIGNIN_SLOW_S ? "" : " hidden"}>${
  esc(a.product || a.name)} on ${esc(n.name)} has not shown its sign-in link yet. Start over tries again; if it waits again, update ${esc(a.product || a.name)} here first.</div>`;

function signinBlock(n, id = ""){
  const a = agentOr(id);
  if (!a) return "";
  id = a.id;
  const me = agentOn(id, n.id), lg = state?.signin || {};
  const mine = lg.node === n.id && agentOr(lg.agent)?.id === id;
  const cannot = signinCannot(n, id);
  const key = `${n.id}:${id}`;
  const said = signinSaid[key] ? `<div class="sub bad">${esc(signinSaid[key])}</div>` : "";
  // Which kind of flow it is, by what the flow says of itself (signin.py
  // pastes): one that wants a code pasted back draws the field for it, one
  // that shows a code draws the code to type on the provider's page.
  const paste = !!lg.paste;
  let inner;
  if (mine && lg.running && !me && !paste){
    // A device flow (Codex, Copilot): its link and its one-time code, which
    // the person enters on the provider's page; nothing is pasted back.
    inner = `
      <div class="sub">${lg.url
        ? `<a href="${esc(lg.url)}" target="_blank" rel="noopener">Open the sign-in page ↗</a>, sign in to ${esc(a.provider || a.name)}, and enter this code there.`
        : `Starting the sign-in on ${esc(n.name)}<span class="dots"></span>`}</div>
      ${lg.code ? `<div class="field"><code class="sicode">${esc(lg.code)}</code></div>` : ""}
      <div class="actbar">${lg.code ? `<span class="state">waiting for you to enter the code</span>` : signinWaitWords(lg, "waiting for the link")}
        <button type="button" class="stop" data-si="cancel">Cancel</button>
        <button type="button" data-si="in" title="start the sign-in again with a new code">Start over</button>
      </div>${lg.url ? "" : signinSlow(lg, a, n)}`;
  } else if (mine && lg.running && !me){
    inner = `
      <div class="sub">${lg.url
        ? `<a href="${esc(lg.url)}" target="_blank" rel="noopener">Open the sign-in page ↗</a>, sign in to ${esc(a.provider || a.name)}, and paste the code it gives you.`
        : `Starting the sign-in on ${esc(n.name)}<span class="dots"></span>`}</div>
      <div class="setrow col ctlrow">${lbl("authCode", "Code", "the code the sign-in page shows once you approve")}
        <input id="authCode" autocomplete="off" spellcheck="false" autocapitalize="none"
          placeholder="paste the code here" aria-label="sign-in code"${lg.waiting ? "" : " disabled"}></div>
      <div class="actbar">${lg.sent ? signinWaitWords(lg, "checking the code", false)
          : lg.waiting ? `<span class="state">waiting for the code</span>` : signinWaitWords(lg, "waiting for the link")}
        <button type="button" class="stop" data-si="cancel">Cancel</button>
        <button type="button" data-si="in" title="start the sign-in again: the code from the one before it will not be accepted">Start over</button>
        <button type="button" class="primary" id="bAuthCode" data-si="code"${lg.waiting ? "" : " disabled"}>${lg.sent ? "Signing in" : "Send"}</button>
      </div>${lg.url || lg.waiting || lg.sent ? "" : signinSlow(lg, a, n)}`;
  } else if (me){
    const busy = signinBusy(n, id);
    const dead = busy.length || cannot;
    inner = `
      <div class="actbar"><span class="state">You are signed in here as ${esc(me.email)}${me.plan ? ` · ${esc(me.plan)}` : ""}</span>
        <button type="button" data-si="out"${dead ? " disabled" : ""}>Sign out</button></div>
      ${busy.length ? `<div class="hint warn">End your ${esc(a.name)} session${busy.length === 1 ? "" : "s"} on ${esc(busy.join(", "))} before signing out here.</div>`
        : cannot ? `<div class="hint warn">${esc(cannot)}.</div>` : ""}`;
  } else if (mine && lg.done && lg.ok && !agentRefused(id, n.id)){
    // The flow ended signed in and the node has not said as whom yet: a
    // second or two in which the card fell back to Sign in, as if it had
    // not taken. It says it is signed in and what it is waiting for. Not
    // where the program has since refused it: that row says so, with Sign
    // in, and the server lets go of the flow a minute and a half after it
    // ended (signin.state), so nothing holds a row here for good.
    inner = `
      <div class="actbar">${signinWaitWords(lg, `Signed in to ${a.name} on ${n.name}: reading the account`, false)}</div>`;
  } else {
    const failed = mine && lg.done && !lg.ok;
    inner = `
      <div class="actbar"><span class="state warn">${agentRefused(id, n.id)
        // The files still name the account, and its own program says no.
        ? `${esc(a.provider || a.name)} no longer accepts the sign-in kept here for ${esc(agentRefused(id, n.id).email)}: sign in again`
        : `You are not signed in to ${esc(a.name)} on ${esc(n.name)}: ${a.heldSignedOut
        ? `your ${esc(a.name)} sessions will not start here`
        // One that starts signed out asks in its own terminal; here is
        // the other way in, which a phone can use.
        : `sign in here, or in the terminal of a ${esc(a.name)} session there`}`}</span>
        <button type="button" class="primary" data-si="in"${cannot ? " disabled" : ""}>${failed ? "Try again" : "Sign in"}</button></div>
      ${cannot ? `<div class="hint warn">${esc(cannot)}.</div>`
        : failed ? `<div class="sub bad">${esc(lg.error || "the sign-in did not finish")}</div>` : ""}`;
  }
  return `<div class="ndsignin" data-signin="${esc(n.id)}" data-siagent="${esc(id)}">${inner}${said}
    <div class="hint">A sign-in is this node's alone: each node you work on is signed in from its own row.</div></div>`;
}

function wireSignin(root){
  root.querySelectorAll("[data-signin]").forEach(box => {
    const id = box.dataset.signin, ag = agentOr(box.dataset.siagent)?.id || "";
    const f = box.querySelector("#authCode");
    if (f){
      f.value = signinCode;
      f.oninput = () => { signinCode = f.value; };
      f.onfocus = () => { signinHadFocus = true; };
      // Forgotten only when the person left the field, not when a repaint
      // took it away from under the caret: the browser fires blur for both,
      // and a moment later only the first is still in the page.
      f.onblur = () => setTimeout(() => { if (f.isConnected) signinHadFocus = false; }, 0);
      f.onkeydown = e => { if (e.key === "Enter"){ e.preventDefault(); sendCode(); } };
      // Restoring focus, not taking it: the row was rebuilt under someone
      // who was already typing in this field, and only they put it there.
      if (signinHadFocus && !f.disabled) f.focus();
    }
    box.querySelectorAll("[data-si]").forEach(b => b.onclick = () => ({
      in: () => signIn(id, b, ag), out: () => signOut(id, b, ag), code: () => sendCode(),
      cancel: () => signinCancel(b)})[b.dataset.si]());
  });
}

// Open an agent's own page on one node at its sign-in, open and in view:
// where a Start sends its press when that node has no sign-in of this
// account's yet (the page opens the section once its rows land).
function openNodeClaude(nodeId, agent = ""){
  openInstalledOn(nodeId, agentOr(agent)?.id || "");
}

// Sign in on one node, however many times it takes. No terminal: the flow
// runs under a pty on the NODE (which is where Claude Code is installed)
// and its row does the rest, so this is one request from here. The answer
// is read: a refusal is said on the row, since a press that changes nothing
// repaints nothing.
async function signIn(nodeId, btn, id = ""){
  id = agentOr(id)?.id || "";
  if (!id) return notify(agentGoneWhy(id), true);
  busy(btn, "Starting");
  signinCode = "";
  let j = {};
  try{
    j = await postJSON("/api/signin", {node: nodeId, agent: id});
  }catch(e){ j = {error: "could not reach the server: " + e}; }
  signinSaid[`${nodeId}:${id}`] = j.error || "";
  if (j.error) notify(j.error, true);
  await refresh();
  readMoved("nodes"); drawPanes();
}

async function signinCancel(btn){
  busy(btn, "Stopping");
  try{ await postJSON("/api/signin", {action: "cancel"}); }
  catch(e){ notify("could not reach the server: " + failWords(e), true); }
  signinCode = "";
  await refresh();
  readMoved("nodes"); drawPanes();
}

// While a sign-in is going, its row is worth more than one look every
// fifteen seconds: the URL arrives a second in, and the answer to the code
// lands a second after it is sent. The sign-in is a job on the node, so the
// jobs revision moves with each line it writes, and the page reads the status
// on it while one runs (page-boot.js); a timer of its own read the whole
// status every 1.2 s, hidden or not. Kept as the place a draw
// says a sign-in is on show.
function watchSignin(){ return !!state?.signin?.running; }

// The code from the browser, handed to the flow on the node: the two steps
// a phone is worst at are the two this takes off it.
async function sendCode(){
  const f = document.getElementById("authCode"), b = document.getElementById("bAuthCode");
  const code = (f?.value || "").trim();
  if (!code) return f?.focus();   // pressed Send with nothing in it
  busy(b, "Sending");
  try{
    const j = await postJSON("/api/login-code", {code});
    if (j.error) notify(j.error, true);
    else { signinCode = ""; notify("sent: the row says what the sign-in makes of it"); }
  }catch(e){ notify("could not reach the server: " + failWords(e), true); }
  await refresh();
  readMoved("nodes"); drawPanes();
}

// Sign this account out on one node. The login is that machine's, so the
// machine is asked to let go of it; another node's is untouched.
async function signOut(nodeId, btn, id = "", name = ""){
  const n = (nodesList || []).find(x => x.id === nodeId);
  const a = agentOr(id);
  if (!a) return;
  id = a.id;
  if (!await askYes(`Sign out of ${a.name} on ${n?.name || name || "this node"}?\n\nYour ${a.name} sessions stop working there until you sign in again. Your sign-in on any other node stays.`)) return;
  busy(btn, "Signing out");
  let j = {};
  try{
    j = await postJSON("/api/signout", {node: nodeId, agent: id});
  }catch(e){ j = {error: "could not reach the server: " + e}; }
  signinSaid[`${nodeId}:${id}`] = j.error || "";
  if (j.error) notify(j.error, true);
  else notify(`signed out on ${j.on || "the node"}`);
  await refresh();
  readMoved("nodes"); drawPanes();
}
