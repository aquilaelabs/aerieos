"""The coding agents this place runs, as rows, for the programs that cannot
import the dashboard.

    rows()             every agent's row, in the one order
    row(agent)         one of them, {} for no such agent
    ids()              their ids
    first()            the one a record or an argument that names none is
    commands()         the programs they run as, by the name a process list shows
    SESSION_WORD       what a record stores for a session's change

An agent is a pack, and its row is its manifest's `agent` as the controller
checked it (scripts/dashboard/agents.py row_of): the ones a release carries
and the ones a person added, alike. The controller writes the rows into the
bundle every node takes (config/agents.json), and that file is what is read
here: bb-agent-hook (how an agent is held to its hooks and launched),
login-list.py and login-flow.py (how one signs in and who is signed in) and
tidy.py read no other. Where there is no such file (the controller's own
tree, a test) the rows are asked of agents.py beside this folder.

Here, standard library only, because a node carries this folder and its root
reads a sign-in with nothing else on its path (python3 -I login-list.py).
"""
import json
import os

_HERE = os.path.dirname(os.path.realpath(__file__))
# The rows as a bundle carries them, beside its catalog of toolchains.
ROWS = os.path.join("config", "agents.json")


def _json(path):
    try:
        with open(path, encoding="utf-8") as f:
            got = json.load(f)
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) else None


# The two words a released install's records hold that are no agent's own
# facts (scripts/dashboard/agent-words.json, which a bundle carries).
_WORDS = _json(os.path.join(_HERE, "..", "dashboard", "agent-words.json")) or {}
# What a record stores for a change a session made, whichever agent ran it.
SESSION_WORD = str(_WORDS.get("session_word") or "")
# ...and what one AerieOS ships carries as its author, beside the operator's
# and a session's.
SHIPPED_WORD = "shipped"
# The agent a record, an argument or a job that names none is read as.
UNNAMED = str(_WORDS.get("unnamed") or "")


def rows_file():
    """Where this place's rows are: the file AERIE_AGENTS_JSON names (a
    test's), else the bundle's, two folders above this one by this file's
    own path with its links followed, since a hook may be reached through a
    link and the bundle is where the link leads."""
    return os.environ.get("AERIE_AGENTS_JSON") or os.path.join(_HERE, "..", "..", ROWS)


def file_rows():
    """The rows that file holds, None where there is no such file: a place
    that is handed none asks agents.py (rows, below)."""
    doc = _json(rows_file())
    got = doc.get("agents") if doc is not None else None
    if not isinstance(got, list):
        return None
    return [r for r in got if isinstance(r, dict) and isinstance(r.get("id"), str) and r["id"]]


_kept = {"stamp": None, "rows": []}


def rows():
    """Every agent's row, in the one order: the file's, read again when it
    changes, or agents.py's where this place has no file."""
    path = rows_file()
    try:
        st = os.stat(path)
        stamp = (path, st.st_mtime_ns, st.st_size)
    except OSError:
        stamp = (path, None, None)
    if stamp != _kept["stamp"]:
        got = file_rows()
        if got is None:
            got = _asked()
        _kept.update(stamp=stamp, rows=got)
    return list(_kept["rows"])


def _asked():
    """The rows as agents.py beside this folder makes them, [] where it is
    not there or cannot (a node, which has the file)."""
    import sys
    there = os.path.join(_HERE, "..", "dashboard")
    if there not in sys.path:
        sys.path.insert(0, there)
    try:
        import agents  # noqa: PLC0415
        return [dict(a.row) for a in agents.computed()]
    except Exception:  # noqa: BLE001 (a reader with no dashboard beside it has no rows to ask for)
        return []


def row(agent):
    """An agent's row, {} for no such agent."""
    return next((r for r in rows() if r["id"] == str(agent or "")), {})


def ids():
    """The agents' ids, in the one order."""
    return tuple(r["id"] for r in rows())


def first():
    """The agent a record or an argument that names none is read as: the
    one the stored word names, the first of them where it is not here, ""
    with none."""
    got = ids()
    return UNNAMED if UNNAMED in got else (got[0] if got else "")


def commands():
    """The programs a session's agent runs as, by the name a process list
    shows."""
    return tuple(dict.fromkeys(str(r.get("command") or r["id"]) for r in rows()))


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--first"]:
        # The agent a session that names none is, for the shell library.
        print(first())
