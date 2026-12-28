// The Profile tab: the signed-in account's own settings, who they are,
// how their commits are signed, and their password. Its own classic script
// beside index.html, per the new-surface rule; chrome from docSurface(),
// conformance held by uniform.mjs.
//
// Per ACCOUNT, and only ever the account asking: the server answers
// /api/profile for whoever is signed in, so there is nothing here to pick
// and nothing an administrator does on somebody's behalf; that is the
// Users tab. The commit identity lives here rather than in a project's
// settings because two people on one project are two authors: it reaches
// every session this account starts as git's environment, which outranks
// whatever a repository has configured.

"use strict";

let profile = null, profileErr = "";
// Typed and not yet saved, kept across the poll's redraws: a field that
// emptied itself mid-sentence would be unusable (docs/design-language.md,
// Settings; nothing takes effect until Save).
const profileDraft = {};
// This browser's zone and every zone it knows, alphabetically after it. UTC
// by that name, which some browsers leave out of their own list. `browser`:
// the gear's pick, where nothing is the person's own zone when they set one
// and "device" this device's; `person`: Profile's, where nothing is the
// controller's clock.
function tzOptions(cur, {browser = false, person = false} = {}){
  const own = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
  let zones = [];
  try{ zones = Intl.supportedValuesOf("timeZone"); }catch(e){ zones = own ? [own] : []; }
  if (!zones.includes("UTC")) zones = [...zones, "UTC"];
  const device = `This device's own${own ? ` (${own})` : ""}`, mine = state?.tz || "";
  const first = person ? [["", `None: the controller's clock${state?.clock_tz ? ` (${state.clock_tz})` : ""}`]]
    : browser && mine ? [["", `Your own, from your Profile (${mine})`], ["device", device]]
    : [["", device]];
  return optionList([...first, ...[...zones].sort()], cur || "");
}

function openProfileTab(){
  openTab({kind: "profile", arg: "__profile", label: "Profile"});
}

function loadProfile(){
  return reading("profile", async () => {
    const j = await getJSON("/api/profile");
    // Kept for the page to say with Try again: a first read that failed
    // left the page on its placeholder for good, a toast its only word.
    profileErr = j.error || "";
    if (j.error){ notify("profile: " + j.error, true); return; }
    profile = j;
  });
}

// Key, label, what the ? beside it says, input type. The label sits above
// the field and the explanation rides the help icon (docs/design-language.md,
// Controls): a filled-in field still says what it is.
const PROFILE_FIELDS = [
  ["account", "Account name", "what you sign in with. Changing it signs your other browsers out", "text"],
  ["full_name", "Your name", "", "text"],
  ["email", "Your email", "", "email"],
  ["git_name", "Git name", "on your commits. Blank means your name", "text"],
  ["git_email", "Git email", "on your commits. Blank means your email; a GitHub noreply address keeps yours out of the log", "email"],
];

// Each section's line on the list beside it.
const PROFILE_SAYS = {
  you: "your name, email, commit author and time zone", may: "what your roles let you do",
  password: "change it, signing out everywhere",
  twofactor: "an authenticator app, passkeys and recovery codes",
  mykey: "your key, who holds it, the tokens you gave repositories, Unlock and Lock",
  uses: "each time a token of yours was opened, and for what",
  agents: "each coding agent's sign-in on each node you work on, to sign in or out",
  terminal: "the size, cursor and colors of your terminals",
  shares: "the shares on this machine you may reach, the address of each, and your SMB password",
  devices: "your browsers and apps, to sign out, and the certificate's key the phone app asks about",
  reach: "a webhook, ntfy, Gotify, Pushover, Telegram, Discord or Slack, each with what it takes and a quiet window",
};
// The apps signed in as this account on its own machines, the
// last of Profile's sections: a table, a line a device (its name,
// what it is, when it last called) with Disconnect at its end, which signs
// that one out.
const PF_DEVICE_COLS = [{label: "Device"}, {label: "Kind", w: "6rem"}, {label: "Last call", w: "minmax(0,.6fr)"}, {act: true, w: "8rem"}];
// ...and the browsers signed in as the account, each bound
// to the browser it was made in, this one first; Sign out ends one, and a
// cookie copied elsewhere already opens nothing.
const PF_SIGNIN_COLS = [{label: "Browser"}, {label: "From", w: "minmax(0,.7fr)"}, {label: "Last used", w: "minmax(0,.6fr)"}, {act: true, w: "8rem"}];

function profileSignins(rows){
  if (!rows.length) return "";
  return tblWrap(PF_SIGNIN_COLS, rows.map(r => `<div class="row" data-signin="${esc(r.id)}">${tblLine(PF_SIGNIN_COLS, [
    esc(r.agent) + (r.mine ? ` <span class="dim">(this one)</span>` : ""), esc(r.ip || ""), esc(r.last ? ago(r.last) : "never"),
    `<button type="button"${r.mine ? "" : ' class="caution"'} data-pfsignout="${esc(r.id)}">Sign out</button>`])}</div>`).join(""), "pfsignins");
}
const PF_DEVICE_KIND = {pc: "PC", phone: "Phone", editor: "Editor"};
// `of` names the account when an administrator reads it on the Users page,
// whose Disconnect asks for that account.
function profileDevices(rows, of = ""){
  if (!rows.length) return of ? `<div class="hint">No device is signed in as ${esc(of)}.</div>`
    : `<div class="empty">No device yet. The phone app signs in here with your name and password, and is listed for you to disconnect.</div>`;
  return tblWrap(PF_DEVICE_COLS, rows.map(d => `<div class="row" data-device="${esc(d.id)}">${tblLine(PF_DEVICE_COLS, [
    esc(d.name), esc(PF_DEVICE_KIND[d.kind] || d.kind), esc(d.seen ? ago(d.seen) : "never"),
    `<button type="button" class="caution" data-pfdevout="${esc(d.id)}"${of ? ` data-devof="${esc(of)}"` : ""}>Disconnect</button>`])}</div>`).join(""), "pfdevices");
}

// The key of the dashboard's own certificate, as the phone app shows the one
// it met before it sends a password (Pins.words): the two are compared by eye.
function profileCertKey(key){
  return key ? `<div class="field pfcert">${factGrid([["Certificate key", key.split("\n").map(esc).join("<br>"), {cls: "keyfp", html: true}]])}
    <div class="hint">The phone app shows a key and asks before it first signs in here. It must be this one.</div></div>` : "";
}

function renderProfileInto(i){
  const d = docSurface(i, "profile");
  if (!d) return;
  if (!profile && profileErr){
    d.setBar("");
    splitOff(d.list);
    drawHTML(d.list, readFailed("Your profile could not be read: " + profileErr));
    wireReadAgain(d.list, () => loadProfile().then(() => drawPanes()));
    return;
  }
  if (!profile){
    // Its template: every heading and field label here is the
    // page's own; what is yours to fill them is on its way.
    // A page of settings as it lands (skSplit): the sections listed, Who
    // you are picked beside them with its fields.
    const fld = label => skField(label, 18);
    d.setBar("");
    splitOff(d.list);                   // drawn before: its grid is the template's to bring
    // Every section the page always has, so none arrives after
    // (settings popping in on a page that never changes);
    // Your shares, a machine install's alone, comes with its answer.
    drawHTML(d.list, skTpl(skSplit([["Who you are", PROFILE_SAYS.you], ["What you may do", PROFILE_SAYS.may],
      ["Password", PROFILE_SAYS.password], ["Two-factor sign-in", PROFILE_SAYS.twofactor], ["Your key store", PROFILE_SAYS.mykey],
      ["Uses of your tokens", PROFILE_SAYS.uses], ...(AGENTS.length ? [["Your coding agents", PROFILE_SAYS.agents]] : []), ["Your terminal", PROFILE_SAYS.terminal],
      ["Where the bell reaches you", PROFILE_SAYS.reach], ["Signed in as you", PROFILE_SAYS.devices]], "Who you are", PROFILE_FIELDS.map(([, label]) => fld(label)).join("") + fld("Your time zone"),
      pageHead({title: GHOST, line: [{value: GHOST, label: ""}]}))));
    return;
  }
  const p = {...(profile.profile || {}), account: profile.name, tz: state?.tz || ""}, g = profile.git || {};
  const val = k => profileDraft[k] ?? p[k] ?? "";
  const dirty = [...PROFILE_FIELDS.map(([k]) => k), "tz"].some(k => (profileDraft[k] ?? p[k] ?? "") !== (p[k] ?? ""));
  const wm = profile.what_may || {roles: [], may: []};
  // Who this is, as a node's head says what it is
  // (a run-on mono line could not be read): the name, the roles as facts,
  // the projects owned on a line of their own, each agent's account its own.
  d.setBar("");
  const owns = wm.roles.filter(r => /^Owner of /.test(r)).map(r => r.slice(9));
  const held = wm.roles.filter(r => !/^Owner of /.test(r));
  const by = {...(profile.claude ? {claude: profile.claude} : {}), ...(profile.agents || {})};
  // Who they are on the line: their roles and what they own; the
  // accounts each agent is signed in as are its own section's.
  const head = pageHead({title: profile.name, line: [
    {text: held.length ? held.join(", ") : "no role"},
    owns.length ? {text: `owner of ${owns.join(", ")}`} : null]});
  // A page of settings (page-docs.js splitSects):
  // each block a section, the sections a list beside the one picked; who
  // you are first, since that is what is changed here most.
  const sec = (id, title, inner) => docSection("profile", id, title, "",
    `<div class="row stack2"><div class="grow">${inner}</div></div>`);
  patch(d.list, `${head}
    ${sec("you", "Who you are", formBox({
      fields: [...PROFILE_FIELDS.map(([k, label, hint, type]) => formField("pf_" + k, label, `<input id="pf_${k}" type="${type}" data-pf="${k}" value="${esc(val(k))}" spellcheck="false" autocomplete="off">`, {help: hint})),
        formField("pf_tz", "Your time zone", `<select id="pf_tz" data-pf="tz">${tzOptions(val("tz"), {person: true})}</select>`,
          {help: "the hours of your quiet windows on the bell, and the times every browser of yours shows unless it picks its own in the gear's menu"})],
      state: `<span class="state${profile.git_ready === false ? " warn" : ""}">${profile.git_ready === false
        ? "no author for commits yet: a session waits for a name and an email here"
        : `commits are signed ${esc(g.name)} &lt;${esc(g.email)}&gt;`}</span>`,
      foot: [`<button type="button" id="pfSave"${dirty ? "" : " disabled"}>Save</button>`,
        `<button type="button" id="pfRevert" class="caution"${dirty ? "" : " disabled"}>Revert</button>`]}))}
    ${sec("may", "What you may do", `
        ${wm.may.length ? factGrid(wm.may) : `<div class="hint">nothing yet: an administrator gives you a role</div>`}`)}
    ${sec("password", "Password", formBox({
      // The one in use on a line of its own, the new one and its repeat
      // side by side under it.
      groups: [{fields: [formField("pfCur", "Current password", `<input id="pfCur" type="password" autocomplete="current-password"><div class="notice bad" id="pfCurWhy" hidden></div>`)]},
        {fields: [formField("pfNew", "New password", `<input id="pfNew" type="password" autocomplete="new-password"><div class="notice bad" id="pfNewWhy" hidden></div>`,
          {help: "at least 8 characters; every browser signed in as you signs out"}),
        formField("pfNew2", "New password again", `<input id="pfNew2" type="password" autocomplete="new-password"><div class="notice bad" id="pfNew2Why" hidden></div>`)]}],
      foot: [`<button type="button" id="pfPasswd" disabled>Change password</button>`]}))}
    ${sec("twofactor", "Two-factor sign-in", profileTwoFactor(profile.two_factor || {}, !!profile.two_factor_required))}
    ${keyMineSection()}
    ${profileAgentsSection()}
    ${sec("terminal", "Your terminal", profileTerminal())}
    ${profile.smb ? docSection("profile", "shares", "Your shares", profile.smb.rows?.length ? String(profile.smb.rows.length) : "", profileShares(profile.smb)) : ""}
    ${docSection("profile", "reach", "Where the bell reaches you", (pfReach?.dest || []).length ? String(pfReach.dest.length) : "", profileReach())}
    ${docSection("profile", "devices", "Signed in as you", "", profileSignins(profile.signins || []) + profileDevices(profile.devices || [])
      + profileCertKey(profile.cert_key))}`);
  wireSections(d.list);
  splitSects(d.list, "profile", {says: PROFILE_SAYS, back: "Profile"});
  wireProfile(d.el);
  wireDeviceOut(d.el);
  wireReach(d.el);
  wireTwoFactor(d.el);
  wireKeyMine(d.el);
  wireTerminalLook(d.el);
  wireShares(d.el);
  wireProfileAgents(d.el);
}

// Your coding agents: each agent with a sign-in of its own on
// each node this person may sign in on, a person's own connection and so on
// their Profile (the connections rule), where the Installed page has it one
// node at a time. Which rows there are is the profile read's (scoped as a
// sign-in is); whether each is signed in is the status's, so a sign-in
// finishing shows here at once. Sign in runs the flow on this page, its link
// and its code under the table while it runs.
const PF_AGENT_COLS = [{label: "Agent"}, {label: "Node", w: "minmax(0,.8fr)"}, {label: "Signed in as", w: "minmax(0,1.3fr)"}, {act: true, w: "8rem"}];
// A row's node as the sign-in's own block reads one: answering, since the
// block is drawn only for a flow the server started there.
const pfAgentNode = r => ({id: r.node, name: r.node_name, state: "online", live: true, reported: {session: {up: true}}});
function profileAgentsSection(){
  // An install with no coding agent (one used as a NAS) has no such
  // section at all, rather than an empty one telling it to get one.
  if (!AGENTS.length) return "";
  const rows = profile?.agent_signins || [];
  const on = rows.filter(r => agentOn(r.agent, r.node)).length;
  const lg = state?.signin || {};
  const flow = lg.running ? rows.find(r => r.node === lg.node && r.agent === agentOr(lg.agent)?.id) : null;
  const body = !rows.length
    ? `<div class="empty">No node your spaces work on has a coding agent with a sign-in of its own yet: the Library installs one on a node.</div>`
    : tblWrap(PF_AGENT_COLS, rows.map(r => {
        const me = agentOn(r.agent, r.node), busyOn = me ? signinBusy({id: r.node}, r.agent) : [];
        const why = r.cannot || (busyOn.length ? `end your ${r.agent_name} session${busyOn.length === 1 ? "" : "s"} on ${busyOn.join(", ")} first` : "");
        const running = flow === r;
        const who = me ? `${esc(me.email)}${me.plan ? ` <span class="dim">· ${esc(me.plan)}</span>` : ""}`
          : `<span class="warn">not signed in</span>`;
        const btn = running ? `<button type="button" disabled>Signing in</button>`
          : me ? `<button type="button" class="caution" data-pfagent="out" data-node="${esc(r.node)}" data-agent="${esc(r.agent)}" data-nname="${esc(r.node_name)}"${why ? " disabled" : ""}>Sign out</button>`
          : `<button type="button" data-pfagent="in" data-node="${esc(r.node)}" data-agent="${esc(r.agent)}"${why || lg.running ? " disabled" : ""}>Sign in</button>`;
        return `<div class="row" data-pfagentrow="${esc(r.node)}:${esc(r.agent)}">${tblLine(PF_AGENT_COLS, [
          esc(r.agent_name), esc(r.node_name), who + (why ? `<div class="sub">${esc(why)}</div>` : ""), btn])}</div>`;
      }).join(""), "pfagents")
      + (flow ? `<div class="pfagentflow">${signinBlock(pfAgentNode(flow), flow.agent)}</div>` : "");
  return docSection("profile", "agents", "Your coding agents", rows.length ? `${on} of ${rows.length} signed in` : "",
    `<div class="row stack2"><div class="grow">${body}
      <div class="hint">A sign-in is one node's alone: each node you work on is signed in on its own row.</div></div></div>`);
}
function wireProfileAgents(root){
  const flow = root.querySelector(".pfagentflow");
  if (flow) wireSignin(flow);
  root.querySelectorAll("[data-pfagent]").forEach(b => b.onclick = async () => {
    const {node, agent, nname} = b.dataset;
    if (b.dataset.pfagent === "in") await signIn(node, b, agent);
    else await signOut(node, b, agent, nname);
    readMoved("profile"); drawPanes();
  });
}

// Your shares: the SMB shares on the controller's own machine
// this account may reach (named on them, or everybody as a guest), each
// with the address to map it by on Windows and on a Mac, and the SMB
// password, set here and never shown: the machine keeps what Samba keeps.
function profileShares(sm){
  const host = sm.host || "", addr = sm.address || "";
  const rows = (sm.rows || []).map(r => `<div class="row"><div class="grow">
      <div class="name">${esc(r.name)}${r.ro ? ` <span class="pill">read-only</span>` : ""}${r.guest ? ` <span class="pill">everybody</span>` : ""}${r.tm ? ` <span class="pill">Time Machine</span>` : ""}</div>
      <div class="sub"><code>\\${esc(host)}\${esc(r.name)}</code> on Windows, <code>smb://${esc(host)}/${esc(r.name)}</code> on a Mac${addr ? `, or by the address ${esc(addr)}` : ""}</div>
    </div></div>`).join("");
  // Kept only while a share names you: made from your password as you next sign in.
  const when = sm.follows ? "your shares use your sign-in password" : sm.at ? `a separate password, set ${esc(ago(sm.at))}`
    : sm.named ? "none yet: sign in again and your shares use your sign-in password" : "nothing is kept for shares while none names you";
  return `<div class="row stack2"><div class="grow">
    ${rows ? `<div class="rows">${rows}</div>` : `<div class="empty">No share names you yet. An administrator names you on one from the Storage page.</div>`}
    ${formBox({fields: [
      formField("pfSmb", "A separate password for shares", `<input id="pfSmb" type="password" autocomplete="new-password">`,
        {help: "only if you want one: a share asks for your name and, unless you set this, your sign-in password. At least 8 characters"}),
      formField("pfSmb2", "The same again", `<input id="pfSmb2" type="password" autocomplete="new-password">`),
      formField("pfSmbCur", "Your sign-in password", `<input id="pfSmbCur" type="password" autocomplete="current-password">`,
        {help: "so a browser left signed in cannot give somebody your files"})],
      state: `<span class="state">${when}${sm.set ? ` · sign in to a share as <code>${esc(profile.name)}</code>` : ""}</span>`,
      foot: [sm.set ? `<button type="button" id="pfSmbClear">Clear</button>` : "", `<button type="button" id="pfSmbSet" class="primary" disabled>${sm.set ? "Change" : "Set"}</button>`]})}
    </div></div>`;
}
function wireShares(root){
  const a = root.querySelector("#pfSmb"), b = root.querySelector("#pfSmb2"), cur = root.querySelector("#pfSmbCur"),
        set = root.querySelector("#pfSmbSet"), clear = root.querySelector("#pfSmbClear");
  if (!a || !b || !set) return;
  const check = () => { set.disabled = !(a.value.length >= 8 && a.value === b.value && cur?.value); };
  a.oninput = b.oninput = check;
  if (cur) cur.oninput = check;
  const post = async (btn, password, word) => {
    busy(btn, word);
    try{
      const j = await postJSON("/api/profile", {action: "smb-password", password, current: password ? cur?.value || "" : ""});
      if (j.error){ notify(j.error, true); return; }
      notify(password ? "your separate share password is set: the machine takes it up within a minute" : "cleared: sign in again and your shares follow your password");
      await loadProfile();
    }finally{ unbusy(btn, word); }
  };
  set.onclick = () => post(set, a.value, "Setting");
  if (clear) clear.onclick = async () => {
    if (!await askYes("Clear your SMB password? The shares named to you refuse you until you set another.", {title: "Clear it?", verb: "Clear", danger: true})) return;
    post(clear, "", "Clearing");
  };
}

// Your terminal: its text size, cursor and colors, yours in
// every tab of AerieOS's own terminal, applied as picked as the gear's
// appearance is. A project's own colors, in your settings for it, win there.
const PF_TERM = [
  ["size", "Text size", [9, 10, 11, 12, 13, 14, 15, 16, 18, 20, 24].map(n => [String(n), `${n}px`]), "13"],
  ["cursor", "Cursor", [["bar", "bar"], ["block", "block"], ["underline", "underline"]], "block"],
  // Default first, as the page's own Default leads its schemes; the rest A to Z.
  ["scheme", "Colors", [["default", "default"], ["amber", "amber"], ["blue", "blue"], ["dashboard", "the dashboard's scheme"],
                        ["green", "green"], ["light", "light"], ["red", "red"]], "default"],
];
// The look picked and not yet saved, or null: drawn over the saved one
// through a repaint, and only Save writes it.
let pfTermStaged = null;
// Two looks compared as what they say, whatever order their keys are in.
const termLookKey = t => JSON.stringify([String(t?.size ?? 13), t?.cursor || "block", t?.scheme || "default", t?.blink !== false,
  Object.entries(t?.colors || {}).filter(([, v]) => Object.keys(v || {}).length).sort().map(([k, v]) => [k, Object.entries(v).sort()])]);
function profileTerminal(){
  const look = pfTermStaged || state?.term_look || {}, scheme = look.scheme || "default";
  const mine = (look.colors || {})[scheme] || {}, pal = termPalette(scheme, mine), base = termPalette(scheme);
  // Under the preset, each of its colors with its own swatch:
  // a change is this person's to that preset, Reset takes it away.
  const swatch = ([k, name]) => `<label class="tcolor${k in mine ? " mine" : ""}">
      <input type="color" data-pftcolor="${k}" data-base="${esc(base[k] || "#000000")}" value="${esc(pal[k] || "#000000")}" aria-label="${esc(name)}">
      <span>${esc(name)}</span></label>`;
  // A setting, as every one is: the fields change the preview as they
  // change, and Save writes the look, Revert putting the saved one back;
  // Reset to the preset, there when some of the colors are this person's
  // own, takes them away and stages that too.
  const n = Object.keys(mine).length;
  const staged = !!pfTermStaged && termLookKey(pfTermStaged) !== termLookKey(state?.term_look || {});
  return formBox({groups: [
      {fields: [...PF_TERM.map(([k, label, opts, dflt]) => formField("pfTerm_" + k, label, `<select id="pfTerm_${k}" data-pfterm="${k}">${opts.map(([v, w]) =>
          `<option value="${v}"${String(look[k] ?? dflt) === v ? " selected" : ""}>${esc(w)}</option>`).join("")}</select>`)),
        `<div class="fcell fwide"><label class="ndcap"><input type="checkbox" data-pfterm="blink"${look.blink === false ? "" : " checked"}> The cursor blinks</label></div>`]},
      {fields: [formField("pfTermColors", `The colors of ${PF_TERM[2][2].find(([v]) => v === scheme)?.[1] || scheme}`,
          `<div class="tcolors" id="pfTermColors">${TERM_COLOR_NAMES.map(swatch).join("")}</div>`, {wide: true}),
        formField("pfTermPreview", "How it looks", `<div id="pfTermPreview">${termPreview(pal, look)}</div>`, {wide: true})]}],
    state: `<span class="state">${[staged ? "unsaved" : "", n ? `${n} of them yours` : ""].filter(Boolean).join(" · ")}</span>`,
    foot: [n ? `<button type="button" class="lead" data-pftreset>Reset to the preset</button>` : "",
           ...saveVerbs({save: "data-pftsave", revert: "data-pftrevert", dead: !staged})]});
}
// The look as the fields say it now, the colors changed of the scheme picked:
// a swatch is this person's when it is another color than the preset's it was
// drawn beside (data-base). Against the preset as it is now, a page still
// showing the last theme's colors gave them to the person as their own, and
// the terminal followed no theme after.
function termLookPicked(root){
  const term = {}, was = pfTermStaged || state?.term_look || {};
  root.querySelectorAll("[data-pfterm]").forEach(x => {
    const k = x.dataset.pfterm;
    term[k] = k === "blink" ? x.checked : k === "size" ? Number(x.value) : x.value;
  });
  const colors = {...(was.colors || {})};
  const mine = {};
  root.querySelectorAll("[data-pftcolor]").forEach(i => { if (i.value.toLowerCase() !== i.dataset.base.toLowerCase()) mine[i.dataset.pftcolor] = i.value; });
  // The swatches are the scheme's that was showing: a new scheme brings its own.
  if (term.scheme === (was.scheme || "default")){
    if (Object.keys(mine).length) colors[term.scheme] = mine; else delete colors[term.scheme];
  }
  term.colors = colors;
  return term;
}
function wireTerminalLook(root){
  const redraw = () => { readMoved("profile"); drawPanes(); };
  // Staged, and the form drawn again for it: a new scheme brings its swatches.
  const stage = term => {
    pfTermStaged = termLookKey(term) === termLookKey(state?.term_look || {}) ? null : term;
    redraw();
  };
  const preview = () => {
    const t = termLookPicked(root), box = root.querySelector("#pfTermPreview");
    if (box) drawHTML(box, termPreview(termPalette(t.scheme, t.colors[t.scheme]), t));
  };
  root.querySelectorAll("[data-pfterm]").forEach(el => el.onchange = () => stage(termLookPicked(root)));
  // A swatch redraws the preview as it is dragged and stages when it is let go.
  root.querySelectorAll("[data-pftcolor]").forEach(el => {
    el.oninput = preview;
    el.onchange = () => stage(termLookPicked(root));
  });
  root.querySelectorAll("[data-pftreset]").forEach(b => b.onclick = () => {
    const t = termLookPicked(root);
    delete t.colors[t.scheme];
    stage(t);
  });
  root.querySelectorAll("[data-pftrevert]").forEach(b => b.onclick = () => { pfTermStaged = null; redraw(); });
  root.querySelectorAll("[data-pftsave]").forEach(b => b.onclick = () => pressing(b, async () => {
    const term = pfTermStaged;
    if (!term) return;
    busy(b, "Saving");
    const j = await postJSON("/api/users", {action: "prefs", prefs: {term}});
    if (j.error) return notify(j.error, true);
    if (state) state.term_look = term;
    // ...and said to a terminal in a window of its own (terminal.html).
    try{ localStorage.setItem("bb.termlook", JSON.stringify(term)); }catch(e){ /* no storage: it is met at the next open */ }
    pfTermStaged = null;
    notify("Saved: the terminal's look, on every tab of it");
    redraw();
    refresh();
  }));
}

// Disconnect: asked, then that device signed out; the app finds its token
// refused on its next call and says to sign in again. One of another
// account's, on the Users page, is an administrator's to cut off for them.
// Where the bell reaches you (reach.py): each destination a row
// with its kind, name, what it takes and its quiet window, Test and Remove;
// Add opens the form for one kind, its fields the channel's own. A secret
// field (a token, a webhook address) says only that it is set.
let pfReach = null;              // {dest, kinds, channels}, or null before the first read
let pfReachAsked = false;
let pfReachForm = null;          // {kind, id?} while the form is open

function loadReach(){
  pfReachAsked = true;
  return reading("profile.reach", async () => {
    pfReach = await pfTf({action: "reach-list"});
    readMoved("profile");
  });
}


// One block per channel kind (the Add pulldown
// hid that several can be on): each a row with its switch, its destinations
// under it and Add for another of that kind, the form opening in place.
function profileReach(){
  if (pfReach === null){ if (!pfReachAsked) loadReach(); return `<div class="field">${skRows(1)}</div>`; }
  if (pfReach.error) return `<div class="hint bad">${esc(pfReach.error)}</div>`;
  const ch = pfReach.channels || {}, kinds = pfReach.kinds || [], dests = pfReach.dest || [];
  const blocks = Object.entries(ch).map(([k, c]) => {
    const mine = dests.filter(d => d.kind === k), on = mine.filter(d => d.on).length;
    const rows = mine.map(d => `<div class="row" data-reach="${esc(d.id)}"><div class="grow">
        <div class="name">${esc(d.name)}${d.on ? "" : ` <span class="pill">off</span>`}${
          d.last?.at ? ` <span class="pill ${d.last.ok ? "ok" : "bad"}">${d.last.ok ? "sent" : "failed"} ${esc(ago(d.last.at))}</span>` : ""}</div>
        <div class="sub">Takes ${esc((d.kinds || []).map(x => (kinds.find(y => y[0] === x) || [x, x])[1].replace(/^(a |an )/, "")).join(", ") || "nothing")}${
          d.quiet ? `; quiet ${esc(d.quiet.from)} to ${esc(d.quiet.to)}` : ""}${d.last?.why ? `; ${esc(d.last.why)}` : ""}</div></div>
        <div class="acts"><button type="button" data-reachedit="${esc(d.id)}">Edit</button><button type="button" data-reachtest="${esc(d.id)}">Test</button>
          <button type="button" class="danger" data-reachrm="${esc(d.id)}">Remove</button></div></div>`).join("");
    const form = pfReachForm && pfReachForm.kind === k ? profileReachForm(pfReachForm, ch, kinds) : "";
    const status = on ? `${on} on` : mine.length ? "off" : "";
    return docSection("profile", `reach-${k}`, c.label, status, `${rows ? `<div class="rows">${rows}</div>` : ""}${form}
      <div class="field"><div class="addbar ctlrow" data-add="reach-${esc(k)}"${form ? " hidden" : ""}><button type="button" data-reachadd="${esc(k)}">${mine.length ? `Add another ${esc(c.label)}` : `Set up ${esc(c.label)}`}</button></div></div>`,
      {cls: on ? "ok" : "", item: true});
  }).join("");
  return `${dests.length ? "" : `<div class="field"><div class="hint">Nothing yet: the bell's rows can reach you here too (an ask waiting on you, what a node needs, a red CI run), on as many as you add.</div></div>`}${blocks}`;
}

function profileReachForm(f, ch, kinds){
  const c = ch[f.kind] || {label: f.kind, fields: []};
  const was = (pfReach?.dest || []).find(d => d.id === f.id) || {};
  // One form: what it is, its name and the channel's own fields, what
  // it takes, and the quiet window, Cancel and Save at the foot.
  return `<div class="reachform" data-reachform="${esc(f.kind)}">${formBox({fields: [
    `<div class="fcell fwide"><div class="hint">${esc(c.label)}</div></div>`,
    formField("pfReachName", "Name", `<input id="pfReachName" type="text" value="${esc(was.name || c.label)}" autocomplete="off">`),
    // On or off is the destination's setting like the rest, saved with them:
    // off keeps them, so it is turned on again as it was.
    `<div class="fcell fwide"><label class="ndcap"><input type="checkbox" id="pfReachOn"${was.on === false ? "" : " checked"}> On: the bell reaches you here</label></div>`,
    ...c.fields.map(([n, label, secret]) => formField("pfReachF_" + n, label, `<input id="pfReachF_${esc(n)}" data-reachf="${esc(n)}" type="${secret ? "password" : "text"}" value="${esc(secret ? "" : (was.fields || {})[n] || "")}" placeholder="${secret && (was.fields || {})[n] ? "set: type to replace" : ""}" autocomplete="off" spellcheck="false">`)),
    formField("pfReachKinds", "Takes", `<div class="fticks" id="pfReachKinds">${kinds.map(([k, w]) => `<label class="ndcap"><input type="checkbox" data-reachk="${esc(k)}" ${!was.kinds || was.kinds.includes(k) ? "checked" : ""}> ${esc(w)}</label>`).join("")}</div>`, {wide: true}),
    formField("pfReachQf", "Quiet from", `<input id="pfReachQf" type="time" value="${esc(was.quiet?.from || "")}">`),
    formField("pfReachQt", "until", `<input id="pfReachQt" type="time" value="${esc(was.quiet?.to || "")}">`),
    `<div class="fcell fwide"><div class="hint">Nothing is sent inside the quiet window; what came up then is sent once it ends.</div></div>`],
    state: `<span class="state" id="pfReachSaid"></span>`,
    foot: [`<button type="button" data-reachcancel>Cancel</button>`, `<button type="button" class="primary" data-reachsave>Save</button>`]})}</div>`;
}

function wireReach(root){
  root.querySelectorAll("[data-reachadd]").forEach(b => b.onclick = () => { pfReachForm = {kind: b.dataset.reachadd}; readMoved("profile"); drawPanes(); });
  root.querySelectorAll("[data-reachedit]").forEach(b => b.onclick = () => {
    const d = (pfReach?.dest || []).find(x => x.id === b.dataset.reachedit);
    if (d){ pfReachForm = {kind: d.kind, id: d.id}; readMoved("profile"); drawPanes(); }
  });
  root.querySelectorAll("[data-reachcancel]").forEach(b => b.onclick = () => { pfReachForm = null; readMoved("profile"); drawPanes(); });
  root.querySelectorAll("[data-reachsave]").forEach(b => b.onclick = async () => {
    const form = root.querySelector("[data-reachform]");
    const fields = {};
    form.querySelectorAll("[data-reachf]").forEach(i => { fields[i.dataset.reachf] = i.value; });
    const kinds = [...form.querySelectorAll("[data-reachk]")].filter(i => i.checked).map(i => i.dataset.reachk);
    const qf = form.querySelector("#pfReachQf")?.value || "", qt = form.querySelector("#pfReachQt")?.value || "";
    busy(b, "Saving");
    const r = await pfTf({action: "reach-set", id: pfReachForm?.id || "", kind: pfReachForm?.kind, name: form.querySelector("#pfReachName")?.value || "",
                          fields, kinds, quiet: qf && qt ? {from: qf, to: qt} : null, on: !!form.querySelector("#pfReachOn")?.checked});
    if (r.error){ const s = form.querySelector("#pfReachSaid"); if (s){ s.textContent = r.error; s.classList.add("bad"); } unbusy(b, "Save"); return; }
    pfReachForm = null;
    notify(`the bell reaches you at ${r.dest.name}`);
    loadReach();
  });
  root.querySelectorAll("[data-reachtest]").forEach(b => b.onclick = async () => {
    busy(b, "Sending");
    const r = await pfTf({action: "reach-test", id: b.dataset.reachtest});
    notify(r.error || "a test went out: look for it there", !!r.error);
    loadReach();
  });
  root.querySelectorAll("[data-reachrm]").forEach(b => b.onclick = async () => {
    const id = b.dataset.reachrm;
    if (!await askYes("Remove this destination? The bell stays on the page.", {verb: "Remove", danger: true})) return;
    await drawNow(() => pfReachNow(dest => dest.filter(d => d.id !== id)),
                  () => pfTf({action: "reach-remove", id}));
    loadReach();
  });
}
// A destination's switch or its removal, drawn on the press
// (a press must never look as if nothing happened): `to` is the list
// as it will be. drawNow's first half; what it gives back puts it back.
function pfReachNow(to){
  const was = pfReach;
  pfReach = {...was, dest: to(was?.dest || [])};
  readMoved("profile"); drawPanes();
  return () => { pfReach = was; readMoved("profile"); drawPanes(); };
}

// A browser signed out or a device disconnected leaves its table on the press,
// and comes back saying why on a refusal; the list
// is read again after.
function wireDeviceOut(root){
  root.querySelectorAll("[data-pfsignout]").forEach(b => b.onclick = async () => {
    // Signing a browser out asks nothing: it signs in again.
    const id = b.dataset.pfsignout;
    const j = await drawNow(() => pfGone("signins", id), () => postJSON("/api/profile", {action: "signin-out", id}));
    // This very browser signed out: a sign-out, so the next sign-in here
    // opens on Home (signOutGo).
    if (j.this && !j.error){ signOutGo("/login"); return; }
    await loadProfile();
  });
  root.querySelectorAll("[data-pfdevout]").forEach(b => b.onclick = async () => {
    const of = b.dataset.devof || "", id = b.dataset.pfdevout;
    const d = [...(profile?.devices || []), ...(usersList || []).flatMap(u => u.devices || [])].find(x => x.id === id);
    if (!await askYes(`Disconnect ${d ? d.name : "this device"}${of ? ` of ${of}` : ""}? It stops syncing at once and signs in again to come back.`)) return;
    await drawNow(() => of ? pfDeviceGone(of, id) : pfGone("devices", id), () => postJSON(of ? "/api/users" : "/api/profile",
      of ? {action: "device-signout", name: of, device: id} : {action: "device-signout", device: id}));
    await (of ? loadUsers() : loadProfile());
  });
}
// drawNow's first half for one row of the profile's own lists (`key`, as
// the profile read has it), and for a device of another account on the
// Users page; what each gives back puts the row back.
function pfGone(key, id){
  const was = profile;
  profile = {...was, [key]: (was?.[key] || []).filter(x => x.id !== id)};
  readMoved("profile"); drawPanes();
  return () => { profile = was; readMoved("profile"); drawPanes(); };
}
function pfDeviceGone(of, id){
  const was = usersList;
  usersList = (usersList || []).map(u => u.name === of ? {...u, devices: (u.devices || []).filter(x => x.id !== id)} : u);
  readMoved("users"); drawPanes();
  return () => { usersList = was; readMoved("users"); drawPanes(); };
}

// A conversation read here: its turns as the reader route gives them,
// the newest part of a long one, with the commands folded under Claude's.
async function openConversation(project, id){
  const m = $("cvModal"), body = $("cvBody");
  $("cvTitle").textContent = `Conversation on ${projLabel(project)}`;
  $("cvNote").textContent = "";
  drawHTML(body, skel("lines", 8, "reading…"));
  m.hidden = false;
  $("cvClose").onclick = () => { m.hidden = true; };
  const tz = userTZ() || Intl.DateTimeFormat().resolvedOptions().timeZone || "";
  const j = await getJSON(`/api/transcript?project=${encodeURIComponent(project)}&id=${encodeURIComponent(id)}&as=turns&tz=${encodeURIComponent(tz)}`);
  if (j.error){ drawHTML(body, `<div class="notice bad">${esc(j.error)}</div>`); return; }
  // The agent the conversation is with: Claude, or the one it names.
  const WHO = {you: "You", [AGENT_SESSION_WORD]: j.agent_name || agentFirst()?.name || "", system: "System"};
  drawHTML(body, (j.turns || []).map(t => `<div class="cvturn ${esc(t.who)}">
      <div class="cvwho">${esc(WHO[t.who] || t.who)}${t.at ? ` · ${esc(t.at)}` : ""}</div>
      ${t.text ? `<div class="cvtext">${esc(t.text)}</div>` : ""}
      ${(t.tools || []).map(c => `<details class="cvtool chev${c.error ? " err" : ""}"><summary>${esc(c.call.split("\n")[0])}</summary>
        <pre>${esc(c.result || "(nothing)")}${c.cut ? "\n[cut here: the download has the rest]" : ""}</pre></details>`).join("")}
    </div>`).join("") || `<div class="empty">Nothing said in it yet.</div>`);
  $("cvNote").textContent = j.partial ? "The newest part of a long conversation: the download has all of it." : "";
  body.scrollTop = body.scrollHeight;
}
function wireProfile(root){
  const p = {...(profile?.profile || {}), account: profile?.name, tz: state?.tz || ""};
  root.querySelectorAll("[data-pf]").forEach(inp => inp.oninput = () => {
    const k = inp.dataset.pf;
    if (inp.value === (p[k] ?? "")) delete profileDraft[k];
    else profileDraft[k] = inp.value;
    for (const id of ["#pfSave", "#pfRevert"]){
      const b = root.querySelector(id);
      if (b) b.disabled = !Object.keys(profileDraft).length;
    }
  });
  // Its own Revert beside Save, as every section of a page of settings has
  // (pages-of-settings): the fields back to what is kept.
  const revert = root.querySelector("#pfRevert");
  if (revert) revert.onclick = () => {
    for (const k of Object.keys(profileDraft)) delete profileDraft[k];
    root.querySelectorAll("[data-pf]").forEach(i => { i.value = p[i.dataset.pf] ?? ""; });
    for (const id of ["#pfSave", "#pfRevert"]){
      const b = root.querySelector(id);
      if (b) b.disabled = true;
    }
  };
  const save = root.querySelector("#pfSave");
  if (save) save.onclick = async () => {
    const body = {};
    root.querySelectorAll("[data-pf]").forEach(i => { if (i.dataset.pf !== "account") body[i.dataset.pf] = i.value; });
    const account = root.querySelector("#pf_account")?.value.trim() || "";
    for (const id of ["pf_email", "pf_git_email"]){
      const el = root.querySelector("#" + id);
      if (el && el.value && !el.checkValidity()) return notify(`${el.value} is not an email address`, true);
    }
    // The time zone is the account's own preference, kept with its theme.
    const tz = body.tz;
    delete body.tz;
    busy(save, "Saving");
    try{
      if (tz !== undefined && tz !== (state?.tz || "")){
        const t = await postJSON("/api/users", {action: "prefs", prefs: {tz}});
        if (t.error) return notify(t.error, true);
        if (state) state.tz = tz;
      }
      const j = await postJSON("/api/profile", {action: "save", profile: body, account});
      if (j.error) return notify(j.error, true);
      for (const k of Object.keys(profileDraft)) delete profileDraft[k];
      notify(j.name !== profile?.name
        ? `saved; you are ${j.name} now; other browsers signed in as you sign out`
        : "saved: your next session and shell carry it");
      await loadProfile();
      refresh();                      // the Claude buttons follow git_ready
    }finally{ if (save.isConnected) unbusy(save, "Save"); }
  };
  // Change password wakes once the current one is typed and the new one is
  // 8 or more, typed the same twice; what is wrong is said under the field
  // it is about as it is typed, and the server's refusal lands there too,
  // never only in a toast.
  const pw = root.querySelector("#pfPasswd");
  const fld = id => root.querySelector("#" + id);
  const sayAt = (id, t) => { setText(fld(id + "Why"), t); setHidden(fld(id + "Why"), !t); };
  const pwReady = () => {
    const cur = fld("pfCur").value, a = fld("pfNew").value, b2 = fld("pfNew2").value;
    sayAt("pfNew", a && a.length < 8 ? "The new password is shorter than 8 characters." : "");
    sayAt("pfNew2", a && b2 && a !== b2 ? "The two new passwords differ." : "");
    if (pw && !pw.getAttribute("aria-busy")) pw.disabled = !(cur && a.length >= 8 && a === b2);
  };
  if (pw){
    fld("pfCur").oninput = () => { sayAt("pfCur", ""); pwReady(); };
    fld("pfNew").oninput = fld("pfNew2").oninput = pwReady;
    pwReady();
  }
  if (pw) pw.onclick = async () => {
    const cur = fld("pfCur").value, a = fld("pfNew").value, b2 = fld("pfNew2").value;
    if (!cur || a.length < 8 || a !== b2) return pwReady();
    busy(pw, "Changing");
    try{
      const j = await postJSON("/api/profile", {action: "password", current: cur, password: a});
      // One that never landed is said under the current password, where
      // pwReady, which rewrites the lines under the new ones, leaves it.
      if (j.error){ sayAt(j.unreached || /current/.test(j.error) ? "pfCur" : "pfNew", j.error); return; }
      notify("password changed: sign in again where you are asked to");
      ["pfCur", "pfNew", "pfNew2"].forEach(id => { const el = fld(id); if (el) el.value = ""; });
    }finally{ if (pw.isConnected){ unbusy(pw, "Change password"); pwReady(); } }
  };
}

// ---- two-factor sign-in ----
// Profile's section: the authenticator app (added by its QR and a first
// code), passkeys by name, the recovery codes left and new ones, and the
// browsers remembered for 30 days. What is set up here is asked at every
// sign-in after the password; removing a factor asks for one first.
let pfTotp = null;          // {qr, secret} while an authenticator is being added
let pfCodes = null;         // recovery codes just made, shown once

function profileTwoFactor(tf, required){
  const t = tf.totp || {}, keys = tf.passkeys || [], trust = tf.trusted || [];
  const line = (name, sub, act) => `<div class="tfrow"><div class="grow"><b>${name}</b>${sub ? `<div class="hint">${sub}</div>` : ""}</div>${act}</div>`;
  return `<div class="logset tfset">
    <div class="state${tf.on ? "" : required ? " warn" : ""}">${tf.on
      ? "on: a password alone does not sign in as you"
      : required ? "a role of yours requires it: add an authenticator or a passkey" : "off: a password alone signs in as you"}</div>
    ${pfCodes ? `<div class="notice tfcodes"><div>Your recovery codes, shown this once: each signs you in once if your app or passkey is lost.</div>
      <pre>${pfCodes.map(esc).join("\n")}</pre><button type="button" data-tf="codes-done">I have kept them</button></div>` : ""}
    ${line("Authenticator app", t.on ? `added ${esc(ago(t.added))}` : "a six-digit code from an app on your phone",
      t.on ? `<button type="button" data-tf="totp-remove">Remove</button>` : pfTotp ? "" : `<button type="button" data-tf="totp-add">Add</button>`)}
    ${pfTotp ? `<div class="tfadd"><div class="tfqr">${pfTotp.qr}</div>
      <div class="hint">Scan it with the app, or type the secret: <code>${esc(pfTotp.secret)}</code></div>
      ${formBox({fields: [formField("pfTfCode", "The code the app shows", `<input id="pfTfCode" autocomplete="one-time-code" inputmode="numeric" spellcheck="false">`)],
        state: `<span class="state" id="pfTfSaid"></span>`,
        foot: [`<button type="button" data-tf="totp-cancel">Cancel</button>`, `<button type="button" class="primary" data-tf="totp-confirm">Turn it on</button>`]})}</div>` : ""}
    ${keys.map(k => line(`Passkey: ${esc(k.name || "a passkey")}`, `added ${esc(ago(k.added))}${k.used ? `, last used ${esc(ago(k.used))}` : ""}`,
      `<button type="button" data-tf="passkey-remove" data-id="${esc(k.id)}">Remove</button>`)).join("")}
    ${window.PublicKeyCredential ? line("Add a passkey", "this device's own, or a security key", `<button type="button" data-tf="passkey-add">Add a passkey</button>`) : ""}
    ${tf.on ? line("Recovery codes", `${tf.recovery_left} of 10 left`, `<button type="button" data-tf="recovery">Make new ones</button>`) : ""}
    ${trust.map(b => line(`Remembered: ${esc(b.name || "a browser")}`, `asks no second factor until ${esc(fmtTime(b.until * 1000, {day: "numeric", month: "short"}))}`,
      `<button type="button" data-tf="trust-remove" data-id="${esc(b.id)}">Forget</button>`)).join("")}
  </div>`;
}

const pfU8 = s => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((s.length + 3) % 4)), c => c.charCodeAt(0));
const pfB64 = a => btoa(String.fromCharCode(...new Uint8Array(a))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

function pfTf(body){
  return postJSON("/api/profile", body);
}

// A fresh second factor for a change that wants one: a passkey where the
// account has one and this browser can, else a code typed.
async function pfFresh(){
  const keys = profile?.two_factor?.passkeys || [];
  if (keys.length && window.PublicKeyCredential && await askYes("Confirm it is you with your passkey? Cancel types a code instead.", {verb: "Use my passkey"})){
    try{
      const o = await pfTf({action: "2fa-fresh"});
      const c = await navigator.credentials.get({publicKey: {challenge: pfU8(o.challenge), rpId: location.hostname,
        allowCredentials: o.ids.map(id => ({type: "public-key", id: pfU8(id)})), userVerification: "preferred", timeout: 60000}});
      return {passkey: {id: pfB64(c.rawId), client: pfB64(c.response.clientDataJSON),
        auth: pfB64(c.response.authenticatorData), sig: pfB64(c.response.signature)}};
    }catch{ return null; }
  }
  const code = await askText("The code your authenticator app shows now, or a recovery code.", {verb: "Confirm", label: "Code"});
  return code ? {code} : null;
}

function wireTwoFactor(root){
  const redraw = async () => { await loadProfile(); readMoved("profile"); drawPanes(); };
  root.querySelectorAll("[data-tf]").forEach(b => b.onclick = async () => {
    const what = b.dataset.tf;
    // Adding to a sign-in that has a factor already takes it first, as a
    // removal does: a browser left signed in adds none of its own.
    const proof = async () => profile?.two_factor?.on ? await pfFresh() : {};
    if (what === "totp-add"){
      const fresh = await proof();
      if (!fresh) return;
      const r = await pfTf({action: "2fa-totp-begin", ...fresh});
      if (r.error){ notify(r.error, true); return; }
      pfTotp = r; readMoved("profile"); drawPanes(); return;
    }
    if (what === "totp-cancel"){ pfTotp = null; readMoved("profile"); drawPanes(); return; }
    if (what === "codes-done"){ pfCodes = null; readMoved("profile"); drawPanes(); return; }
    if (what === "totp-confirm"){
      const r = await pfTf({action: "2fa-totp-confirm", code: root.querySelector("#pfTfCode")?.value || ""});
      if (r.error){ const s = root.querySelector("#pfTfSaid"); if (s){ s.textContent = r.error; s.classList.add("bad"); } return; }
      pfTotp = null; if (r.recovery?.length) pfCodes = r.recovery;
      notify("Two-factor sign-in: the authenticator app is on");
      return redraw();
    }
    if (what === "passkey-add"){
      try{
        const fresh = await proof();
        if (!fresh) return;
        const o = await pfTf({action: "2fa-passkey-begin", ...fresh});
        if (o.error){ notify(o.error, true); return; }
        // The PRF extension asked for at creation: an authenticator
        // that answers it can hold a key of the person's own.
        const c = await navigator.credentials.create({publicKey: {challenge: pfU8(o.challenge), rp: {name: "AerieOS", id: location.hostname},
          user: {id: pfU8(o.user), name: o.name, displayName: o.name}, pubKeyCredParams: [{type: "public-key", alg: -7}],
          authenticatorSelection: {residentKey: "preferred", userVerification: "preferred"}, attestation: "none", timeout: 60000,
          excludeCredentials: (o.exclude || []).map(id => ({type: "public-key", id: pfU8(id)})), extensions: {prf: {}}}});
        let prf = false;
        try{ prf = !!c.getClientExtensionResults().prf?.enabled; }catch(e){ prf = false; }
        const name = await askText("A name for this passkey, so you know it in the list.", {verb: "Save", label: "Name", value: "this device"});
        const r = await pfTf({action: "2fa-passkey-add", name: name || "a passkey", client: pfB64(c.response.clientDataJSON), att: pfB64(c.response.attestationObject), prf});
        if (r.error){ notify(r.error, true); return; }
        if (r.recovery?.length) pfCodes = r.recovery;
        notify(`Passkey added: ${r.name}`);
        return redraw();
      }catch(e){ if (e.name !== "NotAllowedError") notify("the passkey was not made: " + (e.message || e), true); return; }
    }
    // A remembered browser forgotten, or a factor removed, leaves its row on
    // the press (pfTfNow), and comes back saying why on a refusal.
    if (what === "trust-remove"){
      const id = b.dataset.id;
      await drawNow(() => pfTfNow(tf => ({...tf, trusted: (tf.trusted || []).filter(x => x.id !== id)})),
                    () => pfTf({action: "2fa-trust-remove", id}));
      return redraw();
    }
    // A removal or new recovery codes: a fresh second factor first.
    if (what === "totp-remove" || what === "passkey-remove" || what === "recovery"){
      if (what !== "recovery" && !await askYes(what === "totp-remove" ? "Remove the authenticator app from your sign-in?" : "Remove this passkey from your sign-in?", {verb: "Remove", danger: true})) return;
      const fresh = await pfFresh();
      if (!fresh) return;
      const id = b.dataset.id;
      const r = what === "recovery" ? await pfTf({action: "2fa-recovery", ...fresh})
        : await drawNow(() => pfTfNow(tf => what === "totp-remove" ? {...tf, totp: {...(tf.totp || {}), on: false}}
                                                                    : {...tf, passkeys: (tf.passkeys || []).filter(k => k.id !== id)}),
                        () => pfTf({action: "2fa-remove", what: what === "totp-remove" ? "totp" : "passkey:" + id, ...fresh}));
      if (r.error){ if (what === "recovery") notify(r.error, true); return; }
      if (r.recovery?.length) pfCodes = r.recovery;
      return redraw();
    }
  });
}

// The two-factor section as it will be (`to` of what the profile read has),
// drawn on the press: drawNow's first half, and what it gives back puts it
// back.
function pfTfNow(to){
  const was = profile;
  profile = {...was, two_factor: to(was?.two_factor || {})};
  readMoved("profile"); drawPanes();
  return () => { profile = was; readMoved("profile"); drawPanes(); };
}

// Profile opened at its Two-factor section: the bell's Set up.
function openProfileTwoFactor(){
  SPLIT.profile = {pick: "twofactor", open: true};
  openProfileTab();
}
