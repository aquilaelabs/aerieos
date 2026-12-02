"""What an Update is, said one way for everything the Library installs on a
node: a coding agent, a toolchain or a tool pack, shipped with AerieOS or
kept from the catalog (GET /api/library?node=ID&key=KIND:NAME&update=1).

Every Update press opens one dialog, and this is what it reads: the version
on the node and the version the Library serves, what the update interrupts
there, and what changed between the two. What changed is the entry's own
history (packformat.HISTORY), read from its folder at the pin the signed
index names and cut to the entries between what is installed and what is
served (packformat.history_between), so nothing a person reads here is
about a version newer than the one they are about to get. No maker is asked
anything when the dialog opens.

What a row is decides what its update interrupts, never how it was
delivered: a coding agent's sessions on the node are counted whether
AerieOS ships it or a pack brought it.

server.py hands over what this reads (configure): nothing here reads the
index, a node or a pack's files by itself.
"""
import re

import packformat

history_at = None    # (url, commit, sha256, path) -> an entry's history at a pin, [] for none (toolpacks.history_at)
entry_of = None      # (name, official) -> the signed index's entry of that name at the pin this build takes, or None
look = None          # (url, commit, sha256, path) -> a pack at a pin as Look answers it, or {"error"} (toolpacks.fetch)
kept = None          # name -> the manifest of the pack kept here under that name, or None
notes_of = None      # row -> where its maker's notes for a version are (packformat.notes_refused), or None
running = None       # (node id, agent id) -> the project of each of that agent's sessions running on the node


def configure(**given):
    globals().update(given)


# How many entries one dialog shows; the rest are behind the link.
SHOWN_MOST = 12
DRIVER = "nvidia-driver"
_COMMIT = re.compile(r"[0-9a-f]{8,40}")


def _pin(e):
    return (e["url"], e["commit"], e["sha256"], e.get("path") or "") if e else None


def _history(e):
    return list(history_at(*_pin(e))) if e and history_at else []


def interrupts(row, node_id, node_name):
    """What updating `row` on the node interrupts: {sessions, projects,
    says}, the sentence the dialog reads out. A coding agent's own sessions
    there end first, whatever brought it; a toolchain or a pack interrupts
    nothing, and the node refuses it while something runs from its folder;
    the NVIDIA driver takes the card at the next restart."""
    where = node_name or "this machine"
    if row.get("kind") == "agent":
        live = list(running(node_id, row.get("agent") or row["name"])) if running else []
        n = len(live)
        return {"sessions": n, "projects": sorted(set(live)),
                "says": (f"{row['label']}'s 1 session on {where} ends first, and starts again from its space's row." if n == 1
                         else f"{row['label']}'s {n} sessions on {where} end first, and start again from their spaces' rows.") if n
                        else f"No {row['label']} session is running on {where}, so nothing is interrupted."}
    if row.get("machine"):
        return {"sessions": 0, "projects": [],
                "says": "It takes the card when the machine restarts, which ends every session on it." if row["name"] == DRIVER
                        else "Running containers keep running."}
    return {"sessions": 0, "projects": [],
            "says": f"Nothing is interrupted: {where} refuses the update while a session or a build runs from its folder."}


def _said(version, commit=""):
    """A version as the dialog says it: the tool's own where the entry
    names one, a short commit said as a revision otherwise."""
    if version and version != "newer":
        return version
    if version == "newer":
        return "a newer version"
    return f"revision {commit[:8]}" if commit else ""


def plan(row, node_id, node_name="", may_look=False):
    """One row's update on one node, for the dialog: {key, kind, label,
    node, from, to, interrupts, changes, more, link, repin, seen}.
    `changes` are history entries, newest first, each {on, version, was,
    moved, says, notes, url}; `more` says older ones were left out; `link`
    is the served version's notes at its maker, for a row with no text.
    For a kept pack whose pin moved, `repin` is the pin Update keeps first
    and `seen` the pack at that pin as Look answers it (where the person
    may look), so what its manifest changes is read beside the notes."""
    out = {"key": f"{row['kind']}:{row['name']}", "kind": row["kind"], "label": row.get("label") or row["name"], "node": node_name,
           "interrupts": interrupts(row, node_id, node_name), "repin": None, "seen": None}
    notes = notes_of(row) if notes_of else None
    pack = row.get("pack")
    if pack:
        have = (kept(row["name"]) if kept else None) or {}
        have_v, repin = packformat.version_of(have), row.get("repin")
        if repin:
            # The pin moved: what is kept changes first, then the node's copy.
            seen = look(repin["url"], repin["commit"], repin["sha256"], repin.get("path") or "") if look else {"error": "no look"}
            new = seen.get("manifest") if not seen.get("error") else {}
            new_v = packformat.version_of(new)
            hist = list(history_at(repin["url"], repin["commit"], repin["sha256"], repin.get("path") or "")) if history_at else []
            rows = packformat.history_between(hist, installed=have_v if have_v != new_v else "", kept=pack.get("commit") or "")
            notes = (new or {}).get("notes") or notes
            out.update({"from": _said(have_v, pack.get("commit") or ""), "to": _said(new_v, repin["commit"]), "served": new_v,
                        "repin": {k: repin.get(k, "") for k in ("url", "commit", "sha256", "path")},
                        "seen": {k: v for k, v in seen.items() if k != "icon_bytes"} if may_look and not seen.get("error") else None})
        else:
            # The node's copy is behind the pack as kept here.
            e = entry_of(row["name"], False) if entry_of else None
            hist = _history(e) if e and e["commit"] == pack.get("commit") else []
            on_node = str(row.get("version") or "")
            full = next((x["after"] for x in hist if _COMMIT.fullmatch(on_node) and str(x.get("after") or "").startswith(on_node)), "")
            was_v = next((x.get("was") or "" for x in hist if full and x.get("after") == full), "")
            rows = packformat.history_between(hist, kept=full) if full else []
            out.update({"from": _said(was_v, on_node if _COMMIT.fullmatch(on_node) else ""), "to": _said(have_v, pack.get("commit") or ""),
                        "served": have_v})
    else:
        # One AerieOS ships: its history is its official entry's, shown only
        # down from the version served here, which may be the release's own
        # pin where the catalog is ahead of what this build takes.
        name = row.get("agent") or row["name"].replace(":", "-")
        served, have_v = str(row.get("latest") or ""), str(row.get("version") or "")
        e = entry_of(name, True) if entry_of and not row.get("machine") else None
        rows = packformat.history_between(_history(e), served=served, installed=have_v) if served and served != "newer" else []
        out.update({"from": _said(have_v), "to": _said(served), "served": served if served != "newer" else ""})
    out["more"] = len(rows) > SHOWN_MOST
    out["changes"] = [{k: e[k] for k in ("on", "version", "was", "moved", "says", "notes", "url") if k in e} for e in rows[:SHOWN_MOST]]
    out["link"] = (packformat.notes_url(notes, str(out.get("served") or "")) if notes else "") or next((e["url"] for e in rows if e.get("url")), "")
    return out
