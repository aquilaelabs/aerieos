// Long lists, more as the reader gets there (in place
// of Previous and Next): the first page of rows on screen, and the next one
// shown when the foot of the list comes into view, until all of it is. The
// foot says how much is on screen of the whole, "50 of 80 bugs", and keeps a
// Show more for a keyboard or a reader who would rather press; with all of
// it shown there is no foot. The order still means something (bugs by
// severity, the roadmap in the order the work has to happen in), and nothing
// above the rows moves as more arrive under them.
// One classic script beside index.html (docs/design-language.md, Files): pure
// declarations, nothing runs at load.

"use strict";

const PAGE = 25;

const pageState = {};      // list id -> how many pages of it are shown, from 1

// The notebook this list is in, folded into the key. A notebook is a CLONE
// of one template, so every id inside it is shared by every open notebook,
// and a key of "artList" was one bucket for all of them: a SHORT list in
// another notebook took the branch that deletes the key, and the long list
// went back to its first page on the next poll. A list outside a notebook
// has one instance and keeps its plain key.
function pageKey(host, name){
  const nb = host.closest?.(".nb")?.dataset.project;
  return (nb ? nb + ":" : "") + (name || host.id);
}

// How many of a long list's rows to build: the pages shown so far
// (a list of 795 bugs built every row on each press and
// hid all but 25, three seconds on a phone). The caller builds that many
// and hands paginate `total` and `more`, which builds the next page.
function pageLimit(host, name, total, size = PAGE){
  const key = pageKey(host, name);
  if (total <= size + 5){ delete pageState[key]; return total; }
  return Math.min(total, size * Math.max(pageState[key] || 1, 1));
}

// ...and a row somebody is working in (one being edited, one just added)
// kept on show: the pages shown grow to reach the first `count` rows.
function pageReach(host, name, count, size = PAGE){
  if (!host || !(count > 0)) return;
  const key = pageKey(host, name);
  pageState[key] = Math.max(pageState[key] || 1, Math.ceil(count / size));
}

function paginate(host, rowSel, opts = {}){
  if (!host) return;
  const key = pageKey(host, opts.key);
  const rows = [...host.querySelectorAll(rowSel)];
  // Every foot this list drew, wherever it is now: one is the code's own, so
  // a patch steps over it, and a redraw that made the list's element into
  // another (the Library's grid into a card, its chip changed) carried the
  // foot inside that one, out of this list's reach, saying "6 of 61" of a
  // list of six. The one still at this list's own foot is kept and brought
  // up to date (pageFoot): made anew at every draw, its Show more was a new
  // button each time a read drew the list, and a press under way on it did
  // nothing.
  let kept = null;
  document.querySelectorAll(".pagemore").forEach(old => {
    if (old.dataset.pagekey !== key && old.parentElement !== host) return;
    old.__io?.disconnect();
    if (!kept && old.parentElement === host && old.dataset.pagekey === key) kept = old; else old.remove();
  });
  const size = opts.size || PAGE;
  // Built a page at a time (pageLimit): the rows here are all that is built,
  // `total` how many there are, and `more` builds the next page.
  if (opts.total !== undefined && opts.more){
    rows.forEach(r => r.hidden = false);
    if (rows.length >= opts.total){ kept?.remove(); return; }
    pageFoot(host, key, kept, `${rows.length} of ${opts.total}${opts.noun ? " " + opts.noun : ""}`, () => {
      pageState[key] = Math.ceil(rows.length / size) + 1;
      opts.more();
    });
    return;
  }
  // A list that only just crosses the line is worse cut than whole.
  if (rows.length <= size + 5){
    rows.forEach(r => r.hidden = false);
    delete pageState[key];
    kept?.remove();
    return;
  }
  // Clamped to the list: one that shrank under a poll shows what it has.
  const shown = Math.min(rows.length, size * Math.max(pageState[key] || 1, 1));
  rows.forEach((r, i) => { r.hidden = i >= shown; });
  if (shown >= rows.length){ kept?.remove(); return; }
  pageFoot(host, key, kept, `${shown} of ${rows.length}${opts.noun ? " " + opts.noun : ""}`, () => {
    pageState[key] = Math.ceil(shown / size) + 1;
    paginate(host, rowSel, opts);
  });
}
// A long list's foot: how much of it is on show, and Show more. `kept` is
// the foot the draw before left at this list's end, brought up to date
// rather than made again, so its button is the one a person may be pressing;
// its handler is set, never added, and what watches it come into view is
// this draw's.
function pageFoot(host, key, kept, said, more){
  const bar = kept || document.createElement("div");
  if (!kept){
    bar.className = "pagemore";
    bar.dataset.pagekey = key;
    bar.setAttribute("data-own", "");      // the list's code's: a patch steps over it
    drawHTML(bar, `<span></span>
      <button type="button" class="next">Show more</button>`);
  }
  setText(bar.querySelector("span"), said);
  const go = () => {
    if (!bar.isConnected) return;
    bar.__io?.disconnect();
    more();
  };
  bar.querySelector(".next").onclick = go;
  // ...and by itself, as the foot comes into view: a page's worth of rows
  // under the reader, which a short screen may take again at once.
  if (typeof IntersectionObserver === "function"){
    const io = bar.__io = new IntersectionObserver(es => { if (es.some(e => e.isIntersecting)) go(); }, {rootMargin: "0px 0px 120px 0px"});
    requestAnimationFrame(() => bar.isConnected && bar.__io === io && io.observe(bar));
  }
  // Last in its list: rows a patch brought are put in after a foot it stepped
  // over. Moved only then, the focus given back to what in it had it.
  if (host.lastElementChild !== bar){
    const had = bar.contains(document.activeElement) ? document.activeElement : null;
    host.appendChild(bar);
    had?.focus({preventScroll: true});
  }
}
