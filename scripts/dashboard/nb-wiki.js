// The notebook's Wiki view: the project's wiki, its pages as rows
// you open to read, Edit on a row to rewrite it, New page at the top, and
// the status line's Export, Pull and Push. Writes through, like Bugs: a Save on
// a page is that page written, with no notebook foot behind it. The pages
// are kept by the controller as a forge-shaped repository (wiki.py), so
// Export is a zip of Markdown and Push sends them to the repository's own
// wiki when the project has push rights there. A session writes with
// aerie wiki, under Agents may: Write the wiki. One classic script beside
// index.html (docs/design-language.md, Files): a factory makeNotebook calls
// per notebook.

"use strict";

// Markdown as a forge's wiki shows it, enough of it to read a page here:
// headings, paragraphs, lists, quotes, rules, fenced code, tables, emphasis,
// inline code, links and [[wiki links]]. Everything is escaped first and
// only these shapes are put back, so a page can carry no markup of its own
// into the dashboard; a link is followed only to http(s) or another page.
function wikiMarkdown(src, titles){
  const lines = String(src || "").replace(/\r\n?/g, "\n").split("\n");
  const out = [];
  const inline = s => {
    const code = [];
    let t = esc(s).replace(/`([^`]+)`/g, (_, c) => { code.push(c); return `\u0000${code.length - 1}\u0000`; });
    // A link's own tag is put away, as inline code is, until the emphasis
    // below has run: run over the markup, it wrote <strong> into an address
    // (.../__init__.html) or a page's name, and the link led nowhere. A
    // link's words are still read for emphasis; an address or a page's
    // name shown as the words is kept as it is written.
    const tags = [];
    const away = h => { tags.push(h); return `\u0001${tags.length - 1}\u0001`; };
    const link = (tag, words, plain) => words ? `${away(tag)}${words}</a>` : away(`${tag}${plain}</a>`);
    t = t.replace(/\[\[([^\]|]+)(?:\|([^\]]+))?\]\]/g, (_, a, b) => {
      // GitHub's [[Text|Page]]: the text first, the page after the bar.
      const pageName = (b || a).trim(), text = a.trim();
      return link(`<a href="#" class="wklink" data-page="${pageName}">`, b ? text : "", text);
    });
    t = t.replace(/!?\[([^\]]*)\]\(([^)\s]+)\)/g, (m, text, url) => {
      if (/^https?:\/\//i.test(url)) return link(`<a href="${url}" target="_blank" rel="noopener noreferrer">`, text, url);
      const pageName = url.replace(/\.md$/i, "").replace(/^\.\//, "");
      // A link whose words are its own file name ([how-it-works.md](...))
      // reads as the page's title where the caller knows it: a file
      // name is the source's spelling, not what a reader looks for.
      const doc = pageName.replace(/#.*$/, ""), file = url.replace(/^\.\//, "").replace(/#.*$/, "");
      const titled = titles?.[doc] && (!text || text === file || text === url) ? esc(titles[doc]) : "";
      return /^[^:/]+$/.test(pageName) ? link(`<a href="#" class="wklink" data-page="${pageName}">`, titled ? "" : text, titled || pageName) : m;
    });
    t = t.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>").replace(/__([^_]+)__/g, "<strong>$1</strong>")
         .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, "$1<em>$2</em>").replace(/(^|\W)_([^_\s][^_]*)_(?=\W|$)/g, "$1<em>$2</em>")
         .replace(/~~([^~]+)~~/g, "<del>$1</del>");
    return t.replace(/\u0001(\d+)\u0001/g, (_, i) => tags[Number(i)] ?? "")
            .replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${code[Number(i)]}</code>`);
  };
  const cells = l => l.trim().replace(/^\||\|$/g, "").split("|").map(c => c.trim());
  let i = 0;
  while (i < lines.length){
    const l = lines[i];
    let m;
    if (/^\s*```/.test(l)){
      const body = [];
      for (i++; i < lines.length && !/^\s*```/.test(lines[i]); i++) body.push(lines[i]);
      i++;
      out.push(`<pre><code>${esc(body.join("\n"))}</code></pre>`);
    } else if ((m = l.match(/^(#{1,6})\s+(.*?)\s*#*\s*$/))){
      // A page's # is a section under the article's own title, the way an
      // encyclopedia article's headings sit under its name; each carries an
      // id the contents box links to.
      const n = Math.min(6, m[1].length + 1);
      out.push(`<h${n} id="${wikiSlug(m[2])}">${inline(m[2])}</h${n}>`);
      i++;
    } else if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(l)){
      out.push("<hr>");
      i++;
    } else if (/^\s*>/.test(l)){
      const body = [];
      for (; i < lines.length && /^\s*>/.test(lines[i]); i++) body.push(lines[i].replace(/^\s*>\s?/, ""));
      out.push(`<blockquote>${wikiMarkdown(body.join("\n"), titles)}</blockquote>`);
    } else if (/^\s*([-*+]|\d+[.)])\s+/.test(l)){
      const ordered = /^\s*\d/.test(l), items = [];
      // An item's wrapped lines, indented under it, are the item's own.
      for (; i < lines.length && /^\s*([-*+]|\d+[.)])\s+/.test(lines[i]); i++){
        items.push(lines[i].replace(/^\s*([-*+]|\d+[.)])\s+/, "").replace(/^\[( |x)\]\s+/i, (_, x) => x.trim() ? "☑ " : "☐ "));
        while (i + 1 < lines.length && /^\s+\S/.test(lines[i + 1]) && !/^\s*([-*+]|\d+[.)])\s+/.test(lines[i + 1]))
          items[items.length - 1] += " " + lines[++i].trim();
      }
      const tag = ordered ? "ol" : "ul";
      out.push(`<${tag}>${items.map(x => `<li>${inline(x)}</li>`).join("")}</${tag}>`);
    } else if (/\|/.test(l) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])){
      const head = cells(l), rows = [];
      for (i += 2; i < lines.length && /\|/.test(lines[i]) && lines[i].trim(); i++) rows.push(cells(lines[i]));
      // A head with nothing in it (| | |, a table of label and value) is no
      // head: drawn, it was a blank first row.
      out.push(`<table>${head.some(c => c.trim()) ? `<thead><tr>${head.map(c => `<th>${inline(c)}</th>`).join("")}</tr></thead>` : ""}<tbody>${
        rows.map(r => `<tr>${r.map(c => `<td>${inline(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`);
    } else if (!l.trim()){
      i++;
    } else {
      const body = [];
      for (; i < lines.length && lines[i].trim() && !/^\s*(```|#{1,6}\s|>|([-*+]|\d+[.)])\s)/.test(lines[i]); i++) body.push(lines[i]);
      // A line break in the source is a space, as a forge shows a file; two
      // spaces at a line's end are a break of its own.
      out.push(`<p>${body.map((x, k) => inline(x.trim()) + (k === body.length - 1 ? "" : / {2,}$/.test(x) ? "<br>" : " ")).join("")}</p>`);
    }
  }
  return out.join("");
}

// A heading's anchor, the same from the renderer and the contents box.
function wikiSlug(t){
  return "wk-" + String(t).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
}

// The page's headings, for its contents box: [{level, text, id}], outside
// fenced code, in order.
function wikiToc(src){
  const out = [];
  let fence = false;
  for (const l of String(src || "").split(/\r?\n/)){
    if (/^\s*```/.test(l)){ fence = !fence; continue; }
    const m = !fence && l.match(/^(#{1,3})\s+(.*?)\s*#*\s*$/);
    if (m) out.push({level: m[1].length, text: m[2].replace(/[*_`]/g, ""), id: wikiSlug(m[2])});
  }
  return out;
}

// ---- the reader, Help's and a project's Wiki view's ----------------------
// One reader for both (so the two cannot drift): the
// list beside the article with its picker on a phone, the article's head,
// its contents box and its page. The Wiki view adds its Read and Edit tabs
// and its footer; Help adds its search.

// The list of pages beside the article, and the picker that stands for it
// on a phone, the word beside it as a page bar's picker has.
function wikiNav(list, aria, {id, word, items, cur}){
  return `<nav class="wknav" aria-label="${esc(aria)}">${list}</nav><label class="pick wkpick"><span class="pickw">${esc(word)}</span><select id="${esc(id)}" aria-label="${esc(aria)}">${
    optionList(items, cur)}</select></label>`;
}
// A page's text without its own # title when that title is said by the
// article's head: always for Help's docs, when it is the page's name in a
// wiki.
function wikiUntitled(text, title = null){
  const first = String(text || "").match(/^\s*#\s+(.*?)\s*\n/);
  return first && (title === null || first[1].trim().toLowerCase() === title.toLowerCase()) ? text.slice(first[0].length) : text;
}
// The contents box for a page with three headings or more; a long one's goes
// two levels deep, every heading of it being a list longer than the page's
// first screen. A press scrolls to its heading (wikiWireAnchors).
function wikiContents(text){
  let toc = wikiToc(text);
  if (toc.length > 30) toc = toc.filter(h => h.level <= 2);
  return toc.length >= 3 ? `<div class="wktoc"><div class="wktochead">Contents</div><ol>${
    toc.map(h => `<li class="l${h.level}"><a href="#" data-anchor="${esc(h.id)}">${esc(h.text)}</a></li>`).join("")}</ol></div>` : "";
}
// A heading of `root`'s page by its anchor, scrolled to the top of what
// scrolls: the reader's own id (wk-...), or a forge's as a doc's links write
// it, which drops what the reader's ids turn into dashes. The pane is what
// scrolls, so the pane is scrolled: scrollIntoView moved the PAGE instead,
// the heading went up under the header and the article sat where it was.
// False when there is no such heading.
function wikiScroll(root, anchor){
  const doc = root?.querySelector(".wkpage");
  if (!doc || !anchor) return false;
  const flat = s => s.toLowerCase().replace(/^wk-/, "").replace(/[^a-z0-9]/g, "");
  const h = doc.querySelector(`[id="${CSS.escape(anchor)}"]`) || doc.querySelector(`[id="wk-${CSS.escape(anchor)}"]`)
    || [...doc.querySelectorAll("h2[id], h3[id], h4[id], h5[id], h6[id]")].find(x => flat(x.id) === flat(anchor));
  if (!h) return false;
  let sc = h.parentElement;
  while (sc && !(/(auto|scroll)/.test(getComputedStyle(sc).overflowY) && sc.scrollHeight > sc.clientHeight)) sc = sc.parentElement;
  if (!sc) return false;
  sc.scrollTo({top: sc.scrollTop + h.getBoundingClientRect().top - sc.getBoundingClientRect().top - 8,
               behavior: noMotion() ? "auto" : "smooth"});
  return true;
}
// The article: what goes over its title (the wiki's tabs), its title, the
// line under it, and its body.
function wikiArticle({name, title, meta, over = "", body}){
  return `<article class="wkarticle" data-name="${esc(name)}">${over}
      <h2 class="wktitle">${esc(title)}</h2>
      <div class="wkmeta">${meta}</div>
      ${body}</article>`;
}

function nbWikiView({$, nb, project}){
  // Read like an encyclopedia: one article at a time,
  // its title over a rule, a contents box for a page with sections, and
  // the pages listed beside it (the wiki's own _Sidebar when it has one),
  // a picker above it on a phone. Read and Edit are tabs over the article.
  nb.wkData = null;
  nb.wkRev = null;
  nb.wkPages = {};          // name -> the page as last read
  nb.wkCur = "";            // the article on screen
  nb.wkEdit = null;         // {name, text} while its editor is open
  nb.wkAdding = null;       // {name, text} while New page is unrolled
  nb.wkLog = false;
  const q = "?project=" + encodeURIComponent(project);
  const SPECIAL = ["_Sidebar", "_Footer"];

  // Whether something typed would be lost by a redraw from the server.
  const wikiDirty = () => !!nb.wkEdit || !!(nb.wkAdding && (nb.wkAdding.name || nb.wkAdding.text));
  const wikiClear = () => { nb.wkEdit = null; nb.wkAdding = null; };
  // For the notebook's leave and close questions.
  nb.stage("wiki", {count: () => (wikiDirty() ? 1 : 0), revert: wikiClear});

  const pages = () => nb.wkData?.pages || [];
  const articles = () => pages().filter(p => !SPECIAL.includes(p.name));
  const byName = n => pages().find(p => p.name.toLowerCase() === String(n).replace(/ /g, "-").toLowerCase());

  // A read on its way is shared by whoever asks while it is out.
  function loadWiki(){
    return reading(`${project}:wiki`, async () => {
      nb.wkData = await getJSON("/api/wiki" + q);
      if (nb.wkData.error) nb.wkData = {error: nb.wkData.error, pages: []};
      nb.wkRev = nb.wkData.rev ?? nb.wkRev;
      // A page that moved is read again.
      const now = new Map(pages().map(p => [p.name, p.rev]));
      for (const name of Object.keys(nb.wkPages))
        if (now.get(name) !== nb.wkPages[name].rev) delete nb.wkPages[name];
      if (!nb.wkCur || !now.has(nb.wkCur))
        nb.wkCur = (byName("Home") || articles()[0])?.name || "";
      drawWiki();
      const want = [nb.wkCur, ...SPECIAL.filter(n => now.has(n))].filter(n => n && !nb.wkPages[n]);
      await Promise.all(want.map(readPage));
    }, {join: Infinity});
  }

  async function readPage(name){
    try{
      const r = await getJSON("/api/wiki" + q + "&page=" + encodeURIComponent(name));
      nb.wkPages[name] = r.error ? {error: r.error} : r;
    }catch(e){ nb.wkPages[name] = {error: String(e)}; }
    drawWiki();
  }

  async function go(name){
    const p = byName(name);
    if (!p){ notify(`no page called ${name} yet: New page makes it`); return; }
    if (wikiDirty() && !await askYes("Leave the page you are editing? What you typed is not saved.")) return;
    wikiClear();
    // A history entry: the address names the page, and Back
    // returns to the one before.
    navPush(() => { nb.wkCur = p.name; shellSync(); });
    if (!nb.wkPages[p.name]) readPage(p.name); else drawWiki();
    $("wkBody")?.querySelector(".wkarticle")?.scrollIntoView({block: "nearest"});
  }
  // The page an address names: before the wiki is read, it is the page the
  // read lands on; after, it is opened as a press would.
  nb.wikiAt = name => {
    if (!nb.wkData){ nb.wkCur = name; return; }
    const p = byName(name);
    if (p && p.name !== nb.wkCur){ nb.wkCur = p.name; if (!nb.wkPages[p.name]) readPage(p.name); else drawWiki(); }
  };

  function head(){
    const d = nb.wkData || {};
    const n = articles().length;
    const rem = d.remote;
    // The glance: its pages, none while it has none, whose empty
    // state is said where the article would be; its status line, on the
    // control row's slot, where it goes, or why it could not be read.
    // An empty wiki is its empty state, not a fault: the line says its
    // buttons wait for a page, in the bar's voice, not in red.
    viewGlance($("wkHint"), [{label: n === 1 ? "page" : "pages", value: n, omit: !n}],
      d.error ? esc("wiki: " + d.error) : esc((rem?.label ? `${rem.label}'s wiki` : "no remote: Export is how it leaves")
        + (pages().length ? "" : rem?.label ? "; Export and Push wait for a page" : "; it waits for a page")), "", d.error ? "bad" : "");
    $("wkNew").hidden = !!projWriteWhy(project);
    $("wkNew").setAttribute("aria-expanded", String(!!nb.wkAdding));
    $("wkExport").disabled = !pages().length;
    $("wkPull").hidden = $("wkPush").hidden = !rem?.label;
    // A role that reads the project and does not write it: Pull and
    // Push dead, and that is the reason said under them.
    const ro = projWriteWhy(project);
    $("wkPull").disabled = !!ro;
    $("wkPush").disabled = !!ro || !rem?.auth || !pages().length;
    // Why Push is dead, on the row and not in a tooltip (the operator, 23
    // Sep): a phone has no hover.
    const why = ro && rem?.label ? ro : pages().length && rem?.label && !rem.auth
      ? `Push needs the space's push rights on ${rem.label}: grant them in the space's remote dialog. Pull works without them for a public wiki.` : "";
    $("wkWhy").textContent = why;
    $("wkWhy").hidden = !why;
  }

  // The list beside the article: the wiki's own _Sidebar when it has one,
  // drawn from its Markdown like any page, else every article by name.
  function nav(){
    const sb = nb.wkPages._Sidebar;
    const list = sb && !sb.error
      ? wikiMarkdown(sb.text)
      : `<ul>${articles().map(p => `<li><a href="#" class="wklink" data-page="${esc(p.name)}">${esc(p.title)}</a></li>`).join("")}</ul>`;
    return wikiNav(list, "the wiki's pages", {id: "wkPick", word: "Page", items: articles().map(p => [p.name, p.title]), cur: nb.wkCur});
  }

  function article(){
    const meta = byName(nb.wkCur);
    if (!meta) return `<article class="wkarticle"><div class="hint">No pages yet. Start with Home, the page a wiki opens on; a session adds pages with aerie wiki save${
      nb.wkData?.gate === "deny" ? ", though this space's Agents may: Write the wiki is deny" : ""}.</div></article>`;
    const pg = nb.wkPages[meta.name];
    // A reader gets no Edit, Rename or Remove on a page: New page,
    // dead above, says why.
    const ro = projWriteWhy(project);
    const editing = !ro && nb.wkEdit && nb.wkEdit.name === meta.name;
    const tabs = `<div class="wktabs" role="tablist">
        <button type="button" class="wktab${editing ? "" : " on"}" id="wkRead" role="tab" aria-selected="${!editing}">Read</button>${ro ? "" : `
        <button type="button" class="wktab${editing ? " on" : ""}" id="wkEditTab" role="tab" aria-selected="${!!editing}"${pg && !pg.error ? "" : " disabled"}>Edit</button>
        <span class="sp"></span>
        <button type="button" class="wktab" id="wkRename">Rename</button>
        <button type="button" class="wktab danger" id="wkRm">Remove</button>`}</div>`;
    let body;
    if (editing){
      body = `${lbl("wkText", "Markdown", "GitHub's wiki Markdown: [[Another page]] links to a page here")}
        <textarea class="wkText" id="wkText" spellcheck="true">${esc(nb.wkEdit.text)}</textarea>
        <div class="actbar macts"><span class="state">Save writes the page now</span>
          <button type="button" class="stop" id="wkCancel">Cancel</button>
          <button type="button" class="primary" id="wkSave">Save</button></div>`;
    } else if (!pg){
      body = `${skel("lines", 9)}`;
    } else if (pg.error){
      body = `<div class="hint bad">${esc(pg.error)}</div>`;
    } else {
      // A page that opens with its own title as a # heading says it once.
      const text = wikiUntitled(pg.text, meta.title);
      const foot = nb.wkPages._Footer && !nb.wkPages._Footer.error
        ? `<footer class="wkfooter">${wikiMarkdown(nb.wkPages._Footer.text)}</footer>` : "";
      body = `${wikiContents(text)}<div class="wkpage">${wikiMarkdown(text) || `<span class="dim">an empty page</span>`}</div>${foot}`;
    }
    return wikiArticle({name: meta.name, title: meta.title, over: tabs, body,
      meta: [meta.by ? `last edited by ${esc(meta.by)}` : "", meta.at ? esc(ago(meta.at)) : "",
             `<span class="mono">${esc(meta.file)}</span>`].filter(Boolean).join(" · ")});
  }

  function drawWiki(){
    const box = $("wkBody");
    if (!box) return;
    head();
    const d = nb.wkData;
    if (!d){ box.innerHTML = ""; return; }
    if (d.error){ drawHTML(box, `<div class="field"><div class="hint bad">${esc(d.error)}</div></div>`); return; }
    const ro = projWriteWhy(project);
    const a = ro ? null : nb.wkAdding;
    const add = a
      ? `<div class="field wkadd">${formBox({fields: [
          formField("wkNewName", "Page name", `<input id="wkNewName" maxlength="120" autocomplete="off" placeholder="${articles().length ? "Getting started" : "Home"}" value="${esc(a.name)}">`,
            {help: "Home is the page a wiki opens on; _Sidebar and _Footer frame every page", wide: true}),
          formField("wkNewText", "Markdown", `<textarea class="wkText" id="wkNewText" spellcheck="true">${esc(a.text)}</textarea>`, {wide: true})],
        state: `<span class="state">Create writes the page now</span>`,
        foot: [`<button type="button" class="stop" id="wkNewCancel">Cancel</button>`, `<button type="button" class="primary" id="wkNewSave">Create</button>`]})}</div>`
      : "";
    const log = !nb.wkLog ? "" : `<div class="field wklog">${(d.history || []).length
        ? (d.history || []).map(h => `<div class="wklogrow"><span class="mono">${esc(h.commit)}</span> ${esc(h.what)} <span class="dim">· ${esc(h.by)} · ${esc(ago(h.at))}</span>${
            // The one undo, on git's own record: the change put back as a
            // commit of its own, refused in this row over a later one.
            projWriteWhy(project) ? "" : `<button type="button" class="hundo" data-eid="${esc(h.eid || `W-${h.commit}`)}">Undo</button>`}</div>`).join("")
        : `<span class="dim">nothing yet</span>`}</div>`;
    // The add band is the first band under the head, above where the wiki
    // goes; the rest is the body.
    // Patched: a page's name and Markdown being typed, here or in a
    // page's editor, stay as they are when the wiki is read again.
    patch($("wkAddBox"), add);
    // The clash band is the editor's: it goes with it (Read, Cancel).
    if (nb.wkEdit?.name !== nb.wkCur) box.querySelector(":scope > .nbclash")?.remove();
    patch(box, log + `<div class="field wkreader">${articles().length ? nav() : ""}${article()}</div>`);
    // The log a page of changes at a time, newest first.
    paginate(box.querySelector(".wklog"), ":scope > .wklogrow", {key: "wklog", noun: "changes"});
    wire(box);
    wire($("wkAddBox"));
  }

  function failed(msg){ notify(msg, true); }

  // Every write of the wiki's own records through the notebook's one
  // poster (nbPoster): a refusal said, an unreachable server said, this
  // view's own write not read back as news; a conflict handed back for the
  // clash band. `wikiNow` is drawNow's shape (drawn on the press, put back
  // on a refusal) on it.
  const postWiki = nbPoster(nb, "/api/wiki", {proj: () => project, hold: false, conflict: j => j});
  const post = body => postWiki(body);
  const wikiNow = (now, body) => postWiki(body, {now});

  function wire(box){
    const on = (id, fn) => { const b = box.querySelector("#" + id); if (b) b.onclick = fn; };
    const name = nb.wkCur;
    // A [[link]], the nav's and the sidebar's: that page, in place.
    // A link to a page the wiki does not have is drawn as one, the way an
    // encyclopedia draws a red link: pressed, it says New page makes it.
    box.querySelectorAll(".wklog .hundo").forEach(b => b.onclick = async () => {
      const row = b.closest(".wklogrow");
      row.querySelector(".hnote")?.remove();
      busy(b, "Undoing");
      let j;
      try{ j = await postJSON("/api/undo", {project, event: b.dataset.eid}); }
      catch(e){ j = {error: "could not reach the server: " + failWords(e)}; }
      if (j && !j.error){ notify(`undid ${j.undid}`); nb.wkPages = {}; loadWiki(); return; }
      unbusy(b, "Undo");
      row.insertAdjacentHTML("beforeend", `<span class="note hnote bad">${esc(j?.error || "the undo failed")}</span>`);
    });
    box.querySelectorAll(".wklink").forEach(a => {
      a.classList.toggle("wkmissing", !!nb.wkData && !byName(a.dataset.page));
      a.onclick = ev => { ev.preventDefault(); go(a.dataset.page); };
    });
    box.querySelectorAll("[data-anchor]").forEach(a => a.onclick = ev => { ev.preventDefault(); wikiScroll(box, a.dataset.anchor); });
    const pick = box.querySelector("#wkPick");
    if (pick) pick.onchange = () => go(pick.value);
    on("wkRead", async () => { if (nb.wkEdit && !await askYes("Stop editing? What you typed is not saved.")) return; nb.wkEdit = null; drawWiki(); });
    // An edit keeps the revision it was begun from: the wiki is read again
    // under it as others save, and a Save measured against that read wrote
    // over theirs with nothing said.
    on("wkEditTab", () => { nb.wkEdit = {name, text: nb.wkPages[name]?.text || "", base: nb.wkPages[name]?.rev || ""}; drawWiki(); box.querySelector("#wkText")?.focus(); });
    const ta = box.querySelector("#wkText");
    if (ta) ta.oninput = () => { nb.wkEdit.text = ta.value; };
    // Cancel asks before it drops typing, as the Read tab does.
    on("wkCancel", async () => {
      if (nb.wkEdit && nb.wkEdit.text !== (nb.wkPages[name]?.text || "")
          && !await askYes("Stop editing? What you typed is not saved.")) return;
      nb.wkEdit = null; drawWiki();
    });
    // Save reads the page as typed on the press, its editor put away;
    // a refusal (somebody saved over it first) brings the
    // editor back holding the typing, and says why.
    on("wkSave", () => {
      const {text, base = ""} = nb.wkEdit, was = nb.wkPages[name];
      const back = () => { if (was) nb.wkPages[name] = was; else delete nb.wkPages[name]; };
      return wikiNow(() => {
        nb.wkPages[name] = {...(was || {}), text}; nb.wkEdit = null; drawWiki();
        return () => { back(); nb.wkEdit = {name, text, base}; drawWiki(); };
      }, {action: "save", name, text, base}).then(async j => {
        if (!j) return;
        // Refused because somebody saved the page since the edit began: the
        // editor keeps the typing, and only Use mine, pressed with theirs on
        // show, writes it over them.
        if (j.error){
          // The one clash band: the page as it now stands, Keep theirs or
          // Use mine (written over it against the revision just read).
          const c = j.conflict;
          if (c) nbClashBand($("wkBody") || box, {what: byName(name)?.title || name, c, show: pg => pg?.text || "",
            keep: () => { nb.wkEdit = null; if (c.current?.rev) nb.wkPages[name] = c.current; else delete nb.wkPages[name]; drawWiki(); },
            mine: rev => { if (nb.wkEdit) nb.wkEdit.base = rev; ($("wkBody") || box).querySelector("#wkSave")?.click(); }});
          return;
        }
        // The page drawn is the page written: it keeps its text under the
        // revision the answer gives, so the read after leaves it be.
        if (nb.wkPages[name] && j.rev) nb.wkPages[name].rev = j.rev; else delete nb.wkPages[name];
        loadWiki();
      });
    });
    // Remove takes the page off the list at once, with Undo on the toast
    // (the one undo, a commit of its own), and puts it back saying why if
    // the server refuses.
    on("wkRm", async () => {
      const j = await wikiNow(() => {
        const d = nb.wkData, was = d?.pages;
        if (!was) return null;
        // ...on to the page the wiki opens on, as a read without it would.
        d.pages = was.filter(p => p.name !== name);
        nb.wkCur = (byName("Home") || articles()[0])?.name || "";
        drawWiki();
        if (nb.wkCur && !nb.wkPages[nb.wkCur]) readPage(nb.wkCur);
        return () => { if (nb.wkData === d) d.pages = was; nb.wkCur = name; drawWiki(); };
      }, {action: "remove", name, base: nb.wkPages[name]?.rev || ""});
      if (!j || j.error){ if (j?.error) notify(j.error, true); return; }
      const title = byName(name)?.title || name;
      await loadWiki();
      // The commit the removal made is the log's newest: the toast's Undo
      // takes back that one, a commit of its own.
      const eid = nb.wkData?.history?.[0]?.eid;
      notify(`removed ${title} from the wiki`, false, eid ? {undo: async () => {
        let u;
        try{ u = await postJSON("/api/undo", {project, event: eid}); }
        catch(e){ u = {error: "could not reach the server: " + failWords(e)}; }
        if (u?.error){ notify(u.error, true); return; }
        notify(`undid ${u.undid}`); nb.wkPages = {}; loadWiki();
      }} : {});
    });
    on("wkRename", async () => {
      const at = $("wkBody")?.querySelector(".wktabs");
      const to = at ? await askInline(at, {label: "The page's new name", value: byName(name)?.title || name, ok: "Rename"})
        : await askText("Rename the page", {value: byName(name)?.title || name, verb: "Rename", label: "New name"});
      if (!to || !to.trim()) return;
      // The page wears the name typed on the press, in its title and the
      // list, and the old one again saying why if the server refuses.
      const j = await wikiNow(() => {
        const p = byName(name);
        if (!p) return null;
        const was = p.title;
        p.title = to.trim(); drawWiki();
        return () => { p.title = was; drawWiki(); };
      }, {action: "rename", name, to});
      if (!j || j.error){ if (j?.error) notify(j.error, true); return; }
      if (j.relinked) notify(`Renamed; the links to it on ${j.relinked} page${j.relinked === 1 ? "" : "s"} now use its new name`);
      // The page as read goes with it to its new name, so the read after
      // draws it rather than its placeholder; one whose text moved is read
      // again all the same (loadWiki).
      if (j.name && j.name !== name && nb.wkPages[name]){ nb.wkPages[j.name] = nb.wkPages[name]; delete nb.wkPages[name]; }
      nb.wkCur = j.name; loadWiki();
    });
    const nn = box.querySelector("#wkNewName"), nt = box.querySelector("#wkNewText");
    if (nn) nn.oninput = () => { nb.wkAdding.name = nn.value; };
    if (nt) nt.oninput = () => { nb.wkAdding.text = nt.value; };
    on("wkNewCancel", () => { const f = box.querySelector(".wkadd"), done = () => { nb.wkAdding = null; drawWiki(); };
      if (f && !noMotion()) slideHidden(f, false, done); else done(); });
    on("wkNewSave", async ev => {
      const n = (nb.wkAdding?.name || "").trim();
      if (!n){ failed("a page needs a name"); return; }
      busy(ev.target, "Creating");
      const j = await post({action: "save", name: n, text: nb.wkAdding.text, base: ""});
      if (ev.target.isConnected) unbusy(ev.target, "Create");
      if (!j) return;
      nb.wkAdding = null;
      nb.wkCur = j.name;
      loadWiki();
    });
  }

  // The control row's and the status line's controls: wired once, they
  // live in the markup.
  // New page, the control row's primary: its form unrolls under the row.
  // New page waits on the control row where it lands, for a role that
  // writes the space, which is known before the wiki is read.
  $("wkNew").hidden = !!projWriteWhy(project);
  // New page unrolls its form under the row, History its log, each over
  // its height, and each rolls back the same way (the motion rule).
  const viewOf = () => $("wkNew")?.closest(".nbview");
  const unroll = sel => { const f = viewOf()?.querySelector(sel); if (f && !noMotion()){ f.hidden = true; slideHidden(f, true); } };
  const rollBack = (sel, then) => { const f = viewOf()?.querySelector(sel); if (f && !noMotion()) slideHidden(f, false, then); else then(); };
  $("wkNew").onclick = () => {
    const was = !!nb.wkAdding;
    if (!nb.wkAdding) nb.wkAdding = {name: articles().length ? "" : "Home", text: ""};
    drawWiki();
    if (!was) unroll(".wkadd");
    $("wkNewName")?.focus();
  };
  $("wkExport").onclick = () => { location.href = "/api/wiki-export" + q; };
  $("wkLogBtn").onclick = () => {
    if (nb.wkLog) return rollBack(".wklog", () => { nb.wkLog = false; drawWiki(); });
    nb.wkLog = true; drawWiki(); unroll(".wklog");
  };
  $("wkPull").onclick = async ev => {
    busy(ev.target, "Pulling");
    const j = await post({action: "pull"});
    unbusy(ev.target, "Pull");
    if (j){ notify(j.took === "all" ? `took in ${j.pages} page${j.pages === 1 ? "" : "s"} from the forge's wiki`
                                    : "took in the forge's wiki's changes"); nb.wkPages = {}; loadWiki(); }
  };
  $("wkPush").onclick = async ev => {
    // A page being edited is not in the push and stays as typed: said, not
    // asked (a press asks only where its yes costs something).
    if (wikiDirty()) notify("pushing what is saved: the page being edited is not in it, and its edits stay here");
    busy(ev.target, "Pushing");
    let j = await postJSON("/api/wiki", {project, action: "push"});
    // The forge has something this wiki has not: most often the one page
    // GitHub makes you save before a wiki exists. Replacing it is offered,
    // said for what it is.
    if (j.error && /has not taken in/.test(j.error)
        && await askYes(`${j.error}.\n\nReplace the forge's wiki with this one? Pages there that are not here are removed from it (its own history keeps them). Cancel, then Pull, to merge instead.`)){
      j = await postJSON("/api/wiki", {project, action: "push", replace: true});
    }
    unbusy(ev.target, "Push");
    if (j.error) failed(j.error); else if (j.to) notify(`pushed the wiki to ${j.to}`);
  };

  // Another window's save, a session's aerie wiki or a pull is news when it
  // moved past what this panel read and nothing typed here would be lost;
  // the notebook's watch asks this while the view is on screen.
  const wikiNews = k => !!nb.wkData && revs[k] !== nb.wkRev && !wikiDirty();

  return {loadWiki, wikiNews};
}
