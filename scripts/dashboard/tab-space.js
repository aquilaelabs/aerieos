"use strict";
// A space's own page: what is the space's as a whole, rather than one
// repository's, nested under Spaces as an installed thing's page is under
// Installed. Opened by a press (the card's Settings, a repository's Open the
// space's settings, a node's Spaces) and by its address, #/spaces/space/KEY;
// the small top header's Back goes to where it was opened from. Its one view
// today is Settings: the settings form the dialog held, moved here whole
// (settingsInto), its sections a list beside the one picked (rnSplit).

let spaceArg = "";   // the repository or space key the page was opened on
let spaceAt = "";    // a section to open on once drawn (a node's Spaces opens Nodes)
let spaceFresh = false;  // opened by a press: what others may have changed is read again once

// The space's key, which its address carries: the key of a space of several
// repositories or with none, else the one repository's own name.
function spaceKeyOf(name){ return reposOf(name) || name; }
// ...and back from an address: the name the form opens on, a repository of
// the space where it has one, else the key itself.
function spaceNameOf(key){
  const r = state?.repos?.[key];
  return r ? (r.members || []).find(m => (state?.projects || []).some(p => p.name === m)) || key : key;
}
function spaceLabel(){ return spaceArg ? projectName(spaceArg) : "Space"; }

// A form with unsaved sections held elsewhere (a notebook's Settings view, or
// this page for another space) is not taken from under them: that place is
// opened instead, with the reason said, and false comes back.
function spaceFormFree(name, mode){
  if (!rnFor || (rnFor === name && rnMode === mode)) return true;
  let d = [];
  try { d = rnDirty(); } catch { d = []; }
  if (!d.length) return true;
  const where = rnMode === "project" ? `${projectName(rnFor)}'s settings` : `${projLabel(rnFor)}'s Settings view`;
  notify(`${where} has unsaved changes: save or revert them first`, "warn");
  if (rnMode === "project") spaceGo(rnFor); else openNotebook(rnFor, "settings");
  return false;
}

// Open a space's page on any repository of it or its key, at one of its
// settings' sections when `sect` names it.
function openSpacePage(name, sect = ""){
  if (!spaceFormFree(name, "project")) return;
  // Pressed from a repository's dialog (its Open the space's settings):
  // the dialog is put away, so the page takes the form from it.
  if (!rnHost && !$("rnmodal").hidden) closeRename();
  if (sect){ SPLIT["sp:" + name] = {pick: sect, open: true}; spaceAt = sect; rnOpenAsked = name; }
  spaceGo(name);
}
function spaceGo(name){
  if (name !== spaceArg){ spaceArg = name; }
  spaceFresh = true;
  const was = location.hash, to = `#/spaces/space/${encodeURIComponent(spaceKeyOf(name))}`;
  shellCame(was, to);
  openTab({kind: "space", arg: "__space", label: spaceLabel()});
  if (to !== was) shellPush(to, was);
}

function renderSpaceInto(i){
  const d = docSurface(i, "space");
  if (!d) return;
  d.setBar("");
  // Back after a reload that did not land on its address: nothing to name,
  // so Spaces, where its card is.
  if (!spaceArg){ d.list.innerHTML = ""; setTimeout(() => { if (!spaceArg) openProjectsTab(); }, 0); return; }
  const key = spaceKeyOf(spaceArg), p = (state?.projects || []).find(x => x.name === spaceArg);
  const known = !!state?.repos?.[key] || !!p;
  if (state && !known){
    patch(d.list, `<div class="field"><div class="notice warn">${esc(projectName(spaceArg))} is no space here now: it may have been renamed or removed.</div></div>`);
    return;
  }
  const spid = String(state?.repos?.[key]?.pid || p?.pid || "").replace(/^P?/, "");
  const repos = (state?.repos?.[key]?.members || (p && !p.work ? [p.name] : [])).length;
  const line = [spid ? {text: `Space P${spid}`} : null,
                p?.work ? {text: `its folder is /workspace/${p.name}`}
                  : {text: repos === 1 ? "1 repository" : `${repos || "no"} repositories`}];
  // The head once, the form's host under it: patched alone, the host keeps
  // the form moved into it across every draw.
  let head = d.list.querySelector(":scope > .sphead");
  if (!head){
    drawHTML(d.list, `<div class="sphead"></div><div class="modal inline spsettings"></div>`);
    head = d.list.querySelector(":scope > .sphead");
  }
  // ...and where the rest is, under it: the form's own line saying so sat
  // apart from the column of sections beside the list.
  const note = `<div class="field"><div class="hint">${p?.work
    ? "A space with no repository: its sessions build containers and VMs in its own folder, and have no git and no notebook. Add repository on its card makes it a coding space."
    : "Git, build and test, file access and snapshots are each repository's: open its notebook's Settings."}</div></div>`;
  patch(head, pageHead({title: projectName(spaceArg), line}) + note, true);
  const host = d.list.querySelector(":scope > .spsettings");
  // The form is taken only when nothing on show is using it: a draw of this
  // page under a repository's dialog (the Git view's door) took it from
  // there, emptying the dialog under the person's hand. A host in a page
  // that is on its way out (.leaving, kept visible while it fades) is not
  // on show: the press that brought this page came from it, and held to
  // it, this page drew its head and nothing under it.
  const held = !host.querySelector(":scope > .box")
    && (!$("rnmodal").hidden || (rnHost && rnHost !== host && rnHost.isConnected && !rnHost.closest(".doc.leaving") && rnHost.checkVisibility?.()));
  if (held) return;
  // Drawn by a poll with the form already here: nothing is read again (an
  // idle page asks only its polls); opened by a press, it is, once.
  if (host.querySelector(":scope > .box") && rnFor === spaceArg && rnMode === "project" && !spaceFresh && !spaceAt) return;
  spaceFresh = false;
  if (!spaceFormFree(spaceArg, "project")) return;
  settingsInto(spaceArg, host, "project");
  if (spaceAt){
    const s = host.querySelector(`details.rngroup[data-sect="rn:${CSS.escape(spaceAt)}"]`);
    if (s) sectGoTo(s, {smooth: false});
    spaceAt = "";
  }
}
