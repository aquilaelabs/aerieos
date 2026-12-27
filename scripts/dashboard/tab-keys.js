// The Keys page, Controller's, an administrator's: the install key
// and everything the install keeps sealed under it. With INSTALL_KEY not
// set the install made its own key at its first start (lib/boot.sh), which
// this page shows to save and changes, live: what is kept under it is
// sealed again under the new one at once. A key set in the environment is
// shown and changed there. Each account's own key, for its sign-ins on the
// nodes, is on its Profile (keyMineSection).
//
// Chrome from docSurface; the hard rules are uniform.mjs's. Data from
// POST /api/keys, read when the page opens and after each change.

"use strict";

let keysData = null;             // {install, kept}, or null before the first read
let keysErr = "";
let keysShown = "";              // the key, while an administrator has it shown

function openKeysTab(){
  openTab({kind: "keys", arg: "__keys", label: "Keys"});
}

// Everything this page asks: a refusal said, the answer back.
function postKeys(body){ return poster("/api/keys")(body); }

function loadKeys(){
  return reading("keys", async () => {
    const j = await postKeys({action: "status"});
    keysErr = j.error || "";
    keysData = j.error ? keysData : j;
  });
}

// Where the key is kept, in a person's words.
const KEYS_WHERE = {secrets: "the secrets folder", state: "beside the state, in /config", env: "the environment (INSTALL_KEY)"};
const KEYS_KIND = {git: "Git token", setting: "Controller setting", signing: "Signing key", "two-factor": "Two-factor",
                   account: "Account key", forge: "Linked forge", "sign-in": "Agent sign-in", reach: "Bell destination", router: "Model router",
                   tls: "Certificate key", certificate: "Certificate key", share: "Share password", adopted: "Adopted containers"};
const KEYS_WHEN = s => s ? fmtTime(s * 1000, {day: "numeric", month: "short", year: "numeric"}) : "";

function keysNotices(k){
  const out = [];
  if (!k.where){
    out.push(`<div class="notice warn">This install has no key, so what it keeps is not sealed. One is made at the next start
      when INSTALL_KEY is not set and the secrets folder or the state can take it.</div>`);
    return out.join("");
  }
  if (k.where === "state")
    out.push(`<div class="notice warn">The key is kept beside the state, so a copy of /config carries it. Mount a secrets
      folder the controller may write to and restart, and it moves there.</div>`);
  if (k.changeable && !k.saved)
    out.push(`<div class="notice warn">Save a copy of this key somewhere apart from /config: restoring a backup on a new
      install opens nothing that was sealed without it.</div>`);
  if (k.previous)
    out.push(`<div class="notice">The key before this one is kept while ${k.previous_on_nodes} sign-in${
      k.previous_on_nodes === 1 ? "" : "s"} on the nodes ${k.previous_on_nodes === 1 ? "is" : "are"} still sealed
      under it; each moves to this key when its person next opens a terminal there.</div>`);
  return out.join("");
}

function keysInstallBody(k){
  if (!k.where) return keysNotices(k);
  const shown = keysShown ? `<div class="field keyshown"><code class="keyval">${esc(keysShown)}</code>
    <div class="actbar"><button type="button" id="bKeyCopy">Copy</button><button type="button" id="bKeyDown">Download</button>${
      k.saved ? "" : `<button type="button" class="primary" id="bKeySaved">I saved it</button>`}
      <button type="button" id="bKeyHide">Hide</button></div></div>` : "";
  const acts = k.changeable
    ? `<div class="actbar">${keysShown ? "" : `<button type="button" id="bKeyShow">Show</button>`}
        <button type="button" id="bKeyChange">Change</button></div>`
    : k.adopted === "yes"
      ? `<div class="notice">INSTALL_KEY is copied into the secrets folder's key folder. Take it out of your secrets folder's
          .env file and restart: the install carries on with this same key, and it is changed here from then on.</div>`
    : k.adopted === "other"
      ? `<div class="notice warn">The key folder holds another key than INSTALL_KEY, which is the one in use. Keep INSTALL_KEY set,
          or move the key folder's key aside so the next start copies this one in.</div>`
    : `<div class="hint">Set in the environment. Mount the secrets folder read-write and restart, and it is copied into a key
        folder there, after which INSTALL_KEY can be taken out and the key changed here.</div>`;
  return keysNotices(k) + shown + acts;
}

function keysKeptBody(rows){
  if (!rows.length) return `<div class="empty">nothing is kept under the key yet</div>`;
  const cols = [{label: "Name"}, {label: "Kind", w: "9rem"}, {label: "Used for"}, {label: "Kept", w: "6rem"}, {act: true, w: "5.5rem"}];
  return tblWrap(cols, rows.map((r, i) => `<div class="row">${tblLine(cols, [
    esc(r.name), esc(KEYS_KIND[r.kind] || r.kind), esc(r.uses),
    r.sealed ? "sealed" : `<span class="warn">not sealed</span>`,
    `<button type="button" data-keygo="${i}" title="where this is changed">Open</button>`])}</div>`).join(""), "keystbl");
}

function renderKeysInto(i){
  const d = docSurface(i, "keys");
  if (!d) return;
  if (keysData === null){
    d.setBar("");
    drawHTML(d.list, keysErr ? `<div class="field"><div class="notice bad">${esc(keysErr)}</div></div>`
      : skTpl(pageHead({about: true, facts: [["Install key", GHOST], ["Kept in", GHOST], ["Saved", GHOST]]})
        + docSection("keys", "install", "Install key", "", skRows(1)) + docSection("keys", "kept", "Kept under it", "", skRows(3))));
    if (!keysErr) loadKeys();
    return;
  }
  const k = keysData.install || {}, rows = keysData.kept || [];
  d.setBar("");
  // One line: a key not saved yet is news; the rest is Details.
  patch(d.list, pageHead({line: [k.where ? {text: `kept in ${KEYS_WHERE[k.where]}`} : {text: "no install key"},
                                 k.where && k.changeable && !k.saved ? {text: "not saved yet", tone: "warn"} : null], about: true, facts: k.where ? [
      ["Install key", k.fingerprint, {cls: "keyfp"}], ["Kept in", KEYS_WHERE[k.where]],
      ["Made", KEYS_WHEN(k.made)], ["Changed", k.changed && k.changed !== k.made ? KEYS_WHEN(k.changed) : ""],
      ["Saved", k.changeable ? (k.saved ? "yes" : "not yet") : ""]] : [["Install key", "none"]]})
    + docSection("keys", "install", "Install key", k.where ? k.fingerprint : "none", keysInstallBody(k),
                 {cls: k.where && (k.where === "state" || (k.changeable && !k.saved)) ? "warn" : ""})
    + docSection("keys", "kept", "Kept under it", String(rows.length), keysKeptBody(rows)));
  wireKeys(d.el);
}

function keysGo(r){
  const [where, arg] = r.go || [];
  if (where === "project") return openProjectSettings(arg);
  if (where === "controller") return openSettingsTab();
  if (where === "profile") return openProfileTab();
  if (where === "user") return openUsersTab();
  if (where === "agents") return arg ? openLibraryOn(arg) : openLibrary();
  // The router's keys on its node's page, the certificate on the Network
  // page's Connection: both opened nothing.
  if (where === "nodes") return openThing(arg, "service:model-router");
  if (where === "settings") return openNetworkTab();
}

async function keysChange(btn){
  const how = await ask({title: "Change the install key?",
    text: "Everything kept under it is sealed again under the new key at once, and the one before is kept while the "
      + "nodes still need it. People stay signed in until the next restart, when each signs in once more.\n\n"
      + "Save the new key afterwards: a backup made before the change needs the key it was made under.",
    choices: [{label: "Make a new key", value: "make"}, {label: "Paste one", value: "paste"}]});
  if (!how) return;
  let key = "";
  if (how === "paste"){
    key = await askText("The new install key", {verb: "Change", label: "32 to 256 letters, digits or + / = _ . -"});
    if (!key) return;
  }
  busy(btn, "Changing");
  const j = await postKeys({action: "change", key});
  if (!j.error){
    notify(`install key changed; ${j.resealed} sealed again under it`);
    keysShown = "";
  }
  loadKeys();
}

function wireKeys(root){
  wireSections(root);
  const on = (id, fn) => { const b = root.querySelector("#" + id); if (b) b.onclick = () => fn(b); };
  on("bKeyShow", async b => {
    busy(b, "Showing");
    const j = await postKeys({action: "show"});
    keysShown = j.key || "";
    readMoved("keys");
    drawPanes();
  });
  on("bKeyHide", () => { keysShown = ""; readMoved("keys"); drawPanes(); });
  on("bKeyCopy", async () => {
    await copyText(keysShown, "install key copied");
  });
  on("bKeyDown", () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([`INSTALL_KEY=${keysShown}\n`], {type: "text/plain"}));
    a.download = "install-key.env";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  });
  on("bKeySaved", async b => {
    busy(b, "Saving");
    await postKeys({action: "saved", fingerprint: keysData?.install?.fingerprint || ""});
    keysShown = "";
    loadKeys();
  });
  on("bKeyChange", keysChange);
  root.querySelectorAll("[data-keygo]").forEach(b => b.onclick = () => { const r = (keysData?.kept || [])[+b.dataset.keygo]; if (r) keysGo(r); });
}

// ---- an account's own key store, on its Profile ---------------------------
// What is kept under the account's own key: the key, made for it and
// kept by the controller, which its coding agents' sign-ins on the nodes are
// sealed with; and each token it gave a repository (a project's settings, a
// clone, a link to a host), kept here and not in the install's store, with
// the projects that use it. Nothing is added here:
// a token arrives with the repository it was given for. Never shown and
// never downloaded: Change makes another key, Remove takes out a token no
// project uses, and Purge empties the store after a plain confirmation, no
// password or code asked, since a person who forgot theirs, or fears it
// stolen, must still be able to.
//
// An unlock that gives up less: a token is opened per use for
// the window picked here (a quarter of an hour, an hour, eight hours, or
// while signed in), Lock lets go of everything opened, and the uses are
// listed under the store. A key of the person's own: Hold the key
// yourself moves the store under a passkey's PRF secret or a key they keep,
// which the controller never holds, so it opens only while they unlock it.
let keyMine = null;
// The unlock window picked and not yet saved, or null: a setting, written by
// its own Save (Unlock takes the pick as it stands too).
let ksForStaged = null;
let keyMineAsked = false;
let keyMineUses = null;

function loadKeyMine(){
  return reading("keymine", async () => {
    keyMineAsked = true;
    keyMine = await postKeys({action: "mine"});
    keyMineUses = (await postKeys({action: "uses"})).uses || [];
  });
}

const KS_FORGE_COLS = [{label: "Token"}, {label: "Signed in as", w: "minmax(0,.7fr)"}, {label: "Used by"}, {act: true, w: "6.5rem"}];
const KS_USE_COLS = [{label: "When", w: "7rem"}, {label: "Token"}, {label: "For"}, {label: "By", w: "minmax(0,.6fr)"}];
const KS_FOR = [[900, "a quarter of an hour"], [3600, "an hour"], [28800, "eight hours"], [0, "while signed in"]];
const KS_WHY = {push: "a push", fetch: "a fetch", pull: "a pull", "ls-remote": "a look at the remote", read: "a read",
                git: "git", ci: "watching CI", release: "a release", wiki: "the wiki", unlocked: "unlocked", locked: "locked",
                "the window ended": "the window ended", "signed out everywhere": "signed out everywhere", purged: "purged",
                "moved to the space": "moved to the space's own keeping", "moved under your own key": "moved under your own key",
                "given back to this AerieOS": "given back to this AerieOS", "the controller restarted": "the controller restarted"};

function keyStoreHeld(m){
  return !m.own ? "this AerieOS (the install key)" : m.how === "passkey" ? "your passkey" : "a key you keep";
}

function keyMineSection(){
  // Its two sections in their places while the store is read, so they do
  // not arrive after the rest of Profile.
  if (keyMine === null){
    if (!keyMineAsked) loadKeyMine();
    return docSection("profile", "mykey", "Your key store", "", `<div class="field loading">${skRows(2)}</div>`)
      + docSection("profile", "uses", "Uses of your tokens", "", `<div class="field loading">${skRows(1)}</div>`);
  }
  const m = keyMine;
  if (m.error || !m.sealing) return "";
  const forgesHtml = (m.forges || []).length
    ? tblWrap(KS_FORGE_COLS, m.forges.map(f => `<div class="row">${tblLine(KS_FORGE_COLS, [
        esc(f.scheme === "http" ? "http://" + f.host : f.host), esc(f.login || "not said"),
        esc((f.projects || []).join(", ") || "nothing now"),
        (f.projects || []).length ? "" : `<button type="button" data-ksunlink="${esc(f.id)}">Remove</button>`])}</div>`).join(""), "ksforges")
    : `<div class="hint">No token yet. One you give a space's repository, in its settings or when you clone or link it, is kept here under your key.</div>`;
  const until = m.locked ? "locked" : m.until ? `until ${fmtTime(m.until * 1000, {hour: "numeric", minute: "2-digit"})}` : m.own ? "while signed in" : "";
  const locked = m.own && m.locked;
  const body = `${m.has || m.own ? factGrid([["Key", m.fingerprint, {cls: "keyfp"}], ["Held by", keyStoreHeld(m)],
      ["Open", locked ? "no" : until || "yes"], ["Made", KEYS_WHEN(m.made)],
      ["Changed", m.changed && m.changed !== m.made ? KEYS_WHEN(m.changed) : ""]]) : ""}${m.previous
      ? `<div class="notice">The key before this one is kept while ${m.previous_on_nodes} of your sign-in${
        m.previous_on_nodes === 1 ? "" : "s"} on the nodes ${m.previous_on_nodes === 1 ? "is" : "are"} still sealed under it.</div>` : ""}${locked
      ? `<div class="notice">Locked: nothing of yours opens until you unlock it, your pushes and pulls wait, and a terminal you open on a node asks for it first.</div>`
      : m.own ? `<div class="hint">Not even this AerieOS's owner opens what is here without ${m.how === "passkey" ? "your passkey" : "the key you keep"}. Forgetting it means signing in to every agent again and giving each space a token again; Purge still works without it.</div>` : ""}
    ${forgesHtml}
    ${formBox({cls: "ksforbox", fields: [formField("ksFor", "Unlock for", `<select id="ksFor">${KS_FOR.map(([v, l]) => `<option value="${v}"${v === (ksForStaged ?? m.for) ? " selected" : ""}>${l}</option>`).join("")}</select>`)],
      state: `<span class="state">${ksForStaged !== null ? "unsaved" : ""}</span>`,
      foot: saveVerbs({save: "data-ksforsave", revert: "data-ksforrevert", dead: ksForStaged === null})})}
    ${formBox({
      foot: [`<button type="button" class="danger lead" id="bKsPurge">Purge</button>`,
        m.own ? `<button type="button" id="bKsOwnBack"${locked ? " disabled" : ""}>Give the key back</button>`
              : `${m.has ? `<button type="button" id="bKeyMine">Change key</button>` : ""}<button type="button" id="bKsOwn">Hold the key yourself</button>`,
        locked ? `<button type="button" class="primary" id="bKsUnlock">Unlock</button>` : `<button type="button" id="bKsLock">Lock</button>`]})}`;
  const uses = (keyMineUses || []).slice(0, 20);
  const usesHtml = uses.length
    ? tblWrap(KS_USE_COLS, uses.map(u => `<div class="row">${tblLine(KS_USE_COLS, [
        esc(ago(u.at)), esc(u.host ? `${u.host}${u.login ? ", as " + u.login : ""}` : "the store"),
        esc((KS_WHY[u.why] || u.why) + (u.project ? ` on ${u.project}` : "")),
        esc(u.by ? u.by : u.host ? "work that is nobody's" : "you")])}</div>`).join(""), "ksuses")
    : `<div class="hint">Nothing opened yet. Each time a token of yours is opened, for a push, a pull, CI or a release, it is listed here.</div>`;
  return docSection("profile", "mykey", "Your key store", m.own && m.locked ? "locked" : m.has || m.own ? m.fingerprint : "", body)
    + docSection("profile", "uses", "Uses of your tokens", String((keyMineUses || []).length || ""), usesHtml);
}

// The person's secret for their own key: their passkey's PRF answer, with
// the passkey's own proof, or the key they keep, typed. `said` is the
// question; null when they cancel.
async function keyStoreSecret(said, how = ""){
  const m = keyMine || {};
  const use = how || (m.how === "passkey" ? "passkey" : "key");
  if (use === "passkey"){
    if (!window.PublicKeyCredential) { notify("this browser has no passkeys: type the key you keep instead", true); return null; }
    try{
      const o = await postKeys({action: "prf-begin"});
      if (o.error) return null;
      const c = await navigator.credentials.get({publicKey: {challenge: pfU8(o.challenge), rpId: location.hostname,
        allowCredentials: o.ids.map(id => ({type: "public-key", id: pfU8(id)})), userVerification: "required", timeout: 60000,
        extensions: {prf: {eval: {first: pfU8(o.salt)}}}}});
      let first = null;
      try{ first = c.getClientExtensionResults().prf?.results?.first || null; }catch(e){ first = null; }
      return {passkey: {id: pfB64(c.rawId), client: pfB64(c.response.clientDataJSON), auth: pfB64(c.response.authenticatorData),
                        sig: pfB64(c.response.signature), prf: first ? pfB64(first) : ""}};
    }catch(e){ if (e.name !== "NotAllowedError") notify("the passkey did not answer: " + (e.message || e), true); return null; }
  }
  const key = await askText(said, {verb: "Unlock", label: "The key you keep (64 hex characters)"});
  return key ? {key: key.trim()} : null;
}

// Unlock, asked for by the Profile's button or by a terminal about to open:
// resolves once the store is open or the person declined.
async function keyStoreUnlock(said = "Unlock your key store?"){
  if (keyMine === null) keyMine = await postKeys({action: "mine"});
  const m = keyMine || {};
  if (!m.own || !m.locked) return true;
  const got = await keyStoreSecret(said);
  if (!got) return false;
  const j = await postKeys({action: "unlock", ...got, for: Number(document.getElementById("ksFor")?.value ?? m.for)});
  if (j.error) return false;
  ksForStaged = null;
  notify("your key store is unlocked");
  if (state?.store) state.store.locked = false;
  await loadKeyMine();
  return true;
}

// The move under a key of the person's own: how it is held,
// the projects whose background work runs with a token of theirs, said
// before they choose, and what it costs.
async function keyStoreOwn(b){
  const pre = await postKeys({action: "own-preview"});
  if (pre.error) return;
  const prfKeys = (pre.passkeys || []).filter(k => k.prf);
  const bg = pre.projects || [];
  const costs = "Not even this AerieOS's owner opens your store without it. Forgetting it means signing in to every agent "
    + "again and giving each space a token again; Purge still works without it, an administrator's too.";
  const how = await ask({title: "Hold the key yourself?",
    text: costs + (window.PublicKeyCredential ? (prfKeys.length ? "\n\nYour passkey can hold it: the authenticator gives a secret the page only relays."
                                                 : "\n\nNone of your passkeys answers PRF, which holding a key needs: add one that does under Two-factor sign-in, or keep a key yourself.")
                                               : "\n\nThis browser has no passkeys, so the key is one you keep."),
    choices: [...(prfKeys.length ? [{label: "With my passkey", value: "passkey"}] : []), {label: "A key I keep", value: "key"}]});
  if (!how) return;
  let keep = [];
  if (bg.length){
    const list = bg.map(p => `${p.label} (${p.host}${p.login ? ", as " + p.login : ""})`).join(", ");
    const pick = await ask({title: "The tokens spaces run with in the background?",
      text: `${bg.length === 1 ? "One space runs" : bg.length + " spaces run"} CI watching and releases with a token of yours: ${list}.\n\n`
        + "Moved to each space's own keeping, that work goes on while your store is locked; kept under your key, it waits for you to unlock.",
      choices: [{label: "Move them to the spaces", value: "move"}, {label: "Keep them under my key", value: "keep"}]});
    if (!pick) return;
    keep = pick === "keep" ? bg.map(p => p.project) : [];
  }
  let got;
  if (how === "passkey"){
    got = await keyStoreSecret("", "passkey");
  }else{
    const key = keyStoreNewKey();
    const saved = await ask({title: "Your key", text: "Save this key where you keep secrets (a password manager); it is shown once and never again:\n\n" + key,
      choices: [{label: "I saved it", value: true}]});
    if (!saved) return;
    got = {key};
  }
  if (!got) return;
  busy(b, "Moving");
  const j = await postKeys({action: "own-key", ...got, keep});
  if (!j.error) notify(`your key store is under ${how === "passkey" ? "your passkey" : "the key you keep"}${(j.moved || []).length ? `; ${j.moved.length} space${j.moved.length === 1 ? "" : "s"} keep their own token now` : ""}`);
  loadKeyMine();
}

function keyStoreNewKey(){
  const a = new Uint8Array(32);
  crypto.getRandomValues(a);
  return [...a].map(x => x.toString(16).padStart(2, "0")).join("");
}

async function keyStorePurge(account = ""){
  const whose = account ? `${account}'s` : "your";
  const ok = await askYes(`Purge ${whose} key store?`, {verb: "Purge", danger: true,
    title: `Purge ${whose} key store?`});
  if (!ok) return null;
  const j = await postKeys(account ? {action: "purge-for", account} : {action: "purge"});
  if (!j.error) notify(`${account ? account + "'s" : "your"} key store purged${(j.unlinked || []).length
    ? `; ${j.unlinked.length} space${j.unlinked.length === 1 ? "" : "s"} unlinked` : ""}`);
  return j;
}

function wireKeyMine(root){
  const on = (id, fn) => { const b = root.querySelector("#" + id); if (b) b.onclick = () => fn(b); };
  on("bKsUnlock", async b => { busy(b, "Unlocking"); await keyStoreUnlock(); loadKeyMine(); });
  on("bKsLock", async b => { busy(b, "Locking"); await postKeys({action: "lock"}); if (state?.store) state.store.locked = !!keyMine?.own; loadKeyMine(); });
  on("bKsOwn", keyStoreOwn);
  on("bKsOwnBack", async b => {
    if (!await askYes("Give the key back to this AerieOS? Its install key then opens your store again, and no passkey or key of yours is asked for.", {verb: "Give it back"})) return;
    busy(b, "Giving back");
    const j = await postKeys({action: "own-back"});
    if (!j.error) notify("your key store is under this AerieOS's key again");
    loadKeyMine();
  });
  // The window is a setting: the pick stages, Save writes it and Revert puts
  // the saved one back.
  const redraw = () => { readMoved("profile"); drawPanes(); };
  const sel = root.querySelector("#ksFor");
  if (sel) sel.onchange = () => { const v = Number(sel.value); ksForStaged = v === keyMine?.for ? null : v; redraw(); };
  root.querySelectorAll("[data-ksforrevert]").forEach(b => b.onclick = () => { ksForStaged = null; redraw(); });
  root.querySelectorAll("[data-ksforsave]").forEach(b => b.onclick = () => pressing(b, async () => {
    if (ksForStaged === null) return;
    busy(b, "Saving");
    const j = await postKeys({action: "unlock-for", for: ksForStaged});
    if (j.error) return;
    if (keyMine) keyMine.for = ksForStaged;
    ksForStaged = null;
    notify(`Saved: an unlock lasts ${KS_FOR.find(([v]) => v === keyMine?.for)?.[1] || "as picked"}`);
    redraw();
  }));
  on("bKeyMine", async b => {
    const how = await ask({title: "Change your key?",
      text: "What your key store keeps is sealed again under the new key at once. Your sign-ins on the nodes move to it the next time you open a terminal there.",
      choices: [{label: "Make a new key", value: "make"}, {label: "Paste one", value: "paste"}]});
    if (!how) return;
    let key = "";
    if (how === "paste"){
      key = await askText("Your new key", {verb: "Change", label: "64 hex characters"});
      if (!key) return;
    }
    busy(b, "Changing");
    const j = await postKeys({action: "change-mine", key});
    if (!j.error) notify("your key changed");
    loadKeyMine();
  });
  on("bKsPurge", async b => {
    busy(b, "Purging");
    await keyStorePurge();
    loadKeyMine();
  });
  root.querySelectorAll("[data-ksunlink]").forEach(b => b.onclick = async () => {
    if (!await askYes("Remove this token from your key store?", {verb: "Remove", danger: true})) return;
    busy(b, "Removing");
    await postKeys({action: "unlink-forge", id: b.dataset.ksunlink});
    loadKeyMine();
  });
}
