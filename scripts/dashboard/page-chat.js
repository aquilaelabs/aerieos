// Chat: the messages between people and sessions on a project, read and
// sent from the dock's Chat tab.
// One classic script beside index.html (docs/design-language.md, Files): pure
// declarations, nothing runs at load.

"use strict";

let chatWith = null;                 // {who} or {project}, or null for the list
let chatMsgs = [], chatDraft = {}, chatSeenRev = -1;
let chatDrawn = "";                  // what the open conversation was last painted from
// Messages sent and not yet answered for, drawn at the log's end on the press
// (a press must never look as if nothing happened)
// over every read of it, each until the answer or a read that has it.
let chatSending = [];                // {key, who, at, text}

const chatKey = w => w?.project ? `p:${w.project}` : w?.who ? `dm:${w.who}` : "";

function loadChat(){
  return reading("chat", async () => {
    if (!chatWith){ drawChat(); return; }
    // The answer is the conversation's it was asked for: one picked while
    // the read was out has a read of its own behind this one, and is never
    // drawn with these messages.
    const key = chatKey(chatWith);
    const r = await postJSON("/api/chat", { action: "read", ...chatWith }, {read: true});
    if (chatKey(chatWith) !== key) return;
    // A read that never landed leaves the conversation open as it was read
    // last: the poll says the controller is away and comes back to it. A
    // refusal is said, and shuts it.
    if (r.unreached) return;
    if (r.error){ notify(r.error, true); chatWith = null; }
    else { chatMsgs = r.messages || []; chatSeenRev = r.rev; }
    drawChat();
    refreshSoon();                     // the unread counts move with it
  });
}

// An open chat follows the chat's revision, which every message moves
// (page-poll.js's watch on "chat").
function chatOpen(w){ chatWith = w; chatMsgs = []; chatDrawn = ""; loadChat(); }

// The chat is the dock's Chat tab: a tab of its own kind that
// lives in the dock as a terminal does, its body the list of people and
// project channels beside the open conversation at a desk, one at a time
// on a phone, the composer at the foot. Chat on the dock's line opens it,
// and pressed again while it is in front puts the dock down.
function openChatTab(press = false){
  const t = tabs.find(x => x.kind === "chat");
  if (t){ dockShow(t.id, press); return; }
  openTab({kind: "chat", arg: "__chat", label: "Chat"});
}

function renderChatInto(i){
  const el = $("doc" + i);
  if (!el) return;
  if (!el.classList.contains("flush")) el.classList.add("flush");
  if (!el.querySelector(":scope > .chattab")){
    drawHTML(el, `<div class="chattab"><div class="chatlist"></div><div class="chatthread" id="chat"></div></div>`);
    chatDrawn = "";
  }
  drawChat();
}

function drawChat(){
  const box = document.querySelector(".chattab");
  if (!box) return;
  setClass(box, "chattab" + (chatWith ? " open" : ""));
  drawChatList(box.querySelector(".chatlist"));
  drawChatThread(box.querySelector(".chatthread"));
}

// The people and the project channels, each with its unread count.
function drawChatList(el){
  const c = state?.chat;
  if (!c || !c.people) return patch(el, `<div class="hint">sign in to chat</div>`);
  const unread = c.unread || {};
  const cur = chatKey(chatWith);
  const here = new Set(c.online || []);
  // When each was last here, beside the name: "here
  // now" for whoever is, the time since for everybody else.
  const seenAt = c.seen || {};
  const lastSeen = n => here.has(n) ? "here now" : seenAt[n] ? ago(seenAt[n]) : "never signed in";
  const people = (c.people || []).map(n =>
    `<button type="button" class="row chatrow${cur === "dm:" + n ? " on" : ""}" data-who="${esc(n)}">
       <span class="dot ${here.has(n) ? "ok" : ""}"></span>
       <span class="grow">${esc(n)} <span class="dim chatseen">(${esc(lastSeen(n))})</span></span>
       ${unread["dm:" + n] ? `<span class="pill">${unread["dm:" + n]}</span>` : ""}
     </button>`);
  // A project channel is the group chat for everybody on it, and it is where
  // the Claude sessions and the prompts land. An ADMIN is shown every one;
  // they are shown every project (roadmap #27) and the same rule decides
  // this, with the ones they have actually taken on marked and sorted
  // first, so "mine" and "everything else on the box" are one glance apart
  // rather than one read of a list of forty.
  const ps = [...(state?.projects || [])]
    .sort((a, b) => (notMine(a) - notMine(b)) || byProjectName(a, b));
  const projs = ps.map(p => {
    // Unread is only ever marked on a channel that is YOURS. An admin is
    // shown every project's channel and most are somebody else's business:
    // coloring those would be a page permanently asking to be read.
    const n = notMine(p) ? 0 : unread["p:" + p.name] || 0;
    return `<button type="button" class="row chatrow${notMine(p) ? " notmine" : ""}${
      n ? " unread" : ""}${cur === "p:" + p.name ? " on" : ""}" data-proj="${esc(p.name)}"
       ${notMine(p) ? `title="you have not taken this space on; you can read it"` : ""}>
       <span class="grow">#${esc(projLabel(p.name))}</span>
       ${n ? `<span class="pill">${n}</span>` : ""}
     </button>`;
  });
  const mine = ps.filter(p => !notMine(p)).length;
  if (!patch(el, `<div class="sub chathead">people</div>`
      + (people.length ? people.join("") : `<div class="hint">no other accounts</div>`)
      + (projs.length ? `<div class="sub chathead">projects${
           mine < ps.length ? `, yours first` : ""}</div>` + projs.join("") : ""))) return;
  el.querySelectorAll("[data-who]").forEach(b =>
    b.onclick = e => { e.stopPropagation(); chatOpen({ who: b.dataset.who }); });
  el.querySelectorAll("[data-proj]").forEach(b =>
    b.onclick = e => { e.stopPropagation(); chatOpen({ project: b.dataset.proj }); });
}

// The open conversation: its head, the log and the composer at the foot.
function drawChatThread(el){
  const c = state?.chat;
  if (!c || !c.people){ chatDrawn = ""; return patch(el, ""); }
  if (!chatWith){
    chatDrawn = "";
    return patch(el, `<div class="hint chatpick">a person or a space's channel, from the list</div>`);
  }
  // A person's name carries when they were last here, as it does in the list.
  const lastIn = n => new Set(c.online || []).has(n) ? "here now"
    : c.seen?.[n] ? ago(c.seen[n]) : "never signed in";
  const title = chatWith.project ? "#" + projLabel(chatWith.project) : `${chatWith.who} (${lastIn(chatWith.who)})`;
  const key = chatKey(chatWith);
  // Painted only when the conversation changed: the poll repainted the
  // panel whole and pinned the log to its end, and a reader scrolled up to
  // an older message was dragged back down each time (the operator, 25
  // Sep). And when it is painted, the reader keeps their place unless they
  // were at the end, where the newest message is what they want. The minute
  // is in it so "3 min ago" still moves, once a minute.
  const msgs = chatShown(key);
  const sig = key + "\n" + Math.floor(Date.now() / 60000) + "\n"
    + msgs.map(m => `${m.at}\t${m.who}\t${m.kind}\t${m.text}`).join("\n");
  if (sig === chatDrawn && el.querySelector("#chatlog")) return;
  chatDrawn = sig;
  const was = el.querySelector("#chatlog");
  const atEnd = !was || was.scrollTop + was.clientHeight >= was.scrollHeight - 8;
  const keep = was ? was.scrollTop : 0;
  patch(el, `
    <div class="chathead">
      <button type="button" class="link" id="chatBack">‹ all</button>
      <b class="grow">${esc(title)}</b>
    </div>
    ${chatWith.project ? `<div class="sub chatnote">everyone on this space sees this</div>` : ""}
    <div class="chatlog" id="chatlog">${msgs.map(m => `
      <div class="chatmsg${m.kind === "did" || m.kind === "asked" ? " ev" : ""}">
        <span class="dim">${esc(m.who || "?")} · ${ago(m.at)}</span>
        <div>${esc(m.text)}</div>
      </div>`).join("") || `<div class="hint">nothing yet</div>`}</div>
    <div class="chatbar">
      <input id="chatIn" placeholder="message ${esc(title)}" data-ph-short="message" autocomplete="off"
        aria-label="message">
      <button type="button" class="primary" id="chatSend">Send</button>
    </div>`);
  const inp = el.querySelector("#chatIn");
  inp.value = chatDraft[key] || "";
  inp.oninput = () => { chatDraft[key] = inp.value; };
  // The message is in the log on the press, and back in the box saying why
  // on a refusal.
  const send = async () => {
    const text = inp.value, w = chatWith;
    if (!text.trim()) return;
    const mine = {key, who: state?.me || "", at: Date.now() / 1000, text};
    const r = await drawNow(() => {
      inp.value = ""; chatDraft[key] = "";
      chatSending.push(mine);
      drawChat();
      return () => {
        chatSending = chatSending.filter(m => m !== mine);
        chatDraft[key] = text;
        const box = document.querySelector("#chatIn");
        if (box && chatKey(chatWith) === key) box.value = text;
        drawChat();
      };
    }, () => postJSON("/api/chat", { action: "send", ...w, text }));
    if (r.error) return;
    chatSending = chatSending.filter(m => m !== mine);
    if (chatKey(chatWith) === key) chatMsgs = r.messages || [];
    drawChat();
  };
  inp.onkeydown = e => { if (e.key === "Enter"){ e.preventDefault(); send(); } };
  el.querySelector("#chatSend").onclick = send;
  el.querySelector("#chatBack").onclick = e => { e.stopPropagation(); chatWith = null; chatDrawn = ""; drawChat(); };
  // Newest last, and a reader at the end wants the newest: pinned to the
  // bottom the way the job logs are. One who scrolled up stays where they were.
  const log = el.querySelector("#chatlog");
  if (log) log.scrollTop = atEnd ? log.scrollHeight : keep;
}

// The open conversation's messages as the log draws them: what was read,
// and after it what this page sent and has no answer for yet, less any a read
// already has.
function chatShown(key){
  const mine = chatSending.filter(m => m.key === key && !chatMsgs.some(x => x.who === m.who && x.text === m.text && x.at >= m.at - 60));
  return mine.length ? [...chatMsgs, ...mine] : chatMsgs;
}

async function sendKey(key){
  const t = tabOf(panes[active]);
  if (!t || t.kind !== "term") return;
  // The terminal takes the key itself: typed down its socket,
  // or a page scrolled. One with no socket says why under its screen.
  if (termOwn(t)) termKey(t, key);
}
