"""State 58 to 59: a coding agent a node still runs from the copy an
earlier release installed is said, and so is a Mac on an install whose
database has its earlier name.

State 47 kept a carried agent's record where some node's toolchain store
holds it, and took the record of one no node holds. A node that has not
moved yet (paused, its system changes locked to its console, or away
since) holds its agents the earlier way instead: it names them in its
report (agents_legacy), and an agent older than that names each program
among its session facts. Such a node's agents had no record left, so the
node could not move to the catalog's entry by itself and the agent was
off the page. Nothing can be put back from here (the copy is the
catalog's to give), so every administrator is told which node and which
agents: added from the Library, the node moves to it by itself.

States 47 and 49 also read the nodes from the database under today's
name alone. On an install whose database keeps an earlier name, 47 kept
every carried record (which stands: each is an entry the Library can
remove) and 49 named no Mac. The Mac is named here, once.

It writes rows on the Notifications page and nothing else. Run again it
says nothing a notice already says. Never edited once shipped
(stateversion.py).
"""
import json
import re
import sqlite3
import time
from pathlib import Path

# The database's name today and the earlier one, written out: a migration
# says what it did, whatever the tree says later.
DB_NAMES = ("aerieos.db", "builderbot.db")
# The agents a release carried until state 47, each program named as its id.
CARRIED = ("claude", "codex", "copilot", "grok", "open")
HELD_SAID = "from the copy an earlier release installed"
MAC_SAID = "A Mac is no longer a node"


def _read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(path, doc):
    tmp = Path(path).with_name(Path(path).name + ".new")
    tmp.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    tmp.replace(path)


def _tell(state, text):
    """One row on every administrator's Notifications page."""
    users = ((_read(state / "users.json") or {}).get("users") or {})
    for u in users.values() if isinstance(users, dict) else []:
        uid = str((u or {}).get("uid") or "")
        if (u or {}).get("role") not in ("owner", "admin") or not re.fullmatch(r"u_[0-9a-f]{8}", uid):
            continue
        f = state / "notices" / f"{uid}.json"
        rows = _read(f)
        rows = rows if isinstance(rows, list) else []
        row = {"id": f"n{time.time_ns():x}0", "at": int(time.time()), "kind": "said", "level": "info", "text": text[:600]}
        f.parent.mkdir(parents=True, exist_ok=True)
        _write(f, [row] + rows[:299])


def _said(state, words):
    """Whether a notice on anybody's page already says `words`."""
    return any(words in str(r.get("text") or "")
               for f in (state / "notices").glob("*.json")
               for r in (_read(f) or []) if isinstance(r, dict))


def _nodes(state):
    """(the database's name, its nodes as (name, state, report)); (None, [])
    when no database is there or it cannot be read."""
    for name in DB_NAMES:
        db = state / name
        if not db.is_file():
            continue
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            try:
                rows = con.execute("SELECT name, state, reported FROM nodes").fetchall()
            finally:
                con.close()
        except sqlite3.Error:
            return None, []
        out = []
        for nm, st, rep in rows:
            try:
                doc = json.loads(rep or "{}")
            except ValueError:
                doc = {}
            out.append((str(nm or "a node"), st, doc if isinstance(doc, dict) else {}))
        return name, out
    return None, []


def _earlier_way(rep):
    """The carried agents this report says the node runs from an earlier
    release's copy: the ones it names so, or, from an agent too old to name
    them, each whose program is among its session facts. One its toolchain
    store holds is not among them."""
    held = rep.get("toolchain_versions") if isinstance(rep.get("toolchain_versions"), dict) else {}
    if isinstance(rep.get("agents_legacy"), list):
        got = [a for a in rep["agents_legacy"] if isinstance(a, str)]
    else:
        se = rep.get("session") if isinstance(rep.get("session"), dict) else {}
        got = [a for a in CARRIED if se.get(a) and isinstance(se.get(a), str)]
    return [a for a in CARRIED if a in got and not held.get(a)]


def run(ctx):
    state = Path(ctx["state"])
    db, nodes = _nodes(state)
    if db is None:
        return
    packs = (_read(state / "toolpacks.json") or {}).get("packs")
    packs = packs if isinstance(packs, dict) else {}
    lost = []
    for name, st, rep in nodes:
        if st == "retired":
            continue
        gone = [a for a in _earlier_way(rep) if a not in packs]
        if gone:
            lost.append(f"{name} ({', '.join(gone)})")
    if lost and not _said(state, HELD_SAID):
        _tell(state, "A node still runs a coding agent " + HELD_SAID + ", and no release carries one now: "
              + "; ".join(lost) + ". Add each from the Library, and the node moves to it by itself.")
    if db != DB_NAMES[0] and not _said(state, MAC_SAID):
        macs = [name for name, st, rep in nodes
                if st != "retired" and (rep.get("distro") or {}).get("family") == "macos"]
        if macs:
            _tell(state, MAC_SAID + ": remove " + ", ".join(macs) + " on the Nodes page, "
                  "and take the agent off each Mac with the provisioner it was enrolled by (--remove).")
