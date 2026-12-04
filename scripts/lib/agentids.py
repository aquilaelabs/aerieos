"""The coding agents that ship with AerieOS, by id, and the tool packs a
bundle carries, for the programs that have to tell the one from the other.

    SHIPPED            the shipped agents' ids
    SESSION_WORD       what a record stores for a session's change
    commands(here)     the programs agents run as, shipped and packs'
    packs_file(here)   the bundle's config/toolpacks.json
    pack_rows(here)    its rows

A pack that brings a coding agent never takes a shipped agent's name, so
whoever reads a pack's agent passes over these five first: login-list.py
(how a pack's agent signs in), bb-agent-hook (how one is held to its hooks)
and bb-tty, whose case of the targets that are no pack's names the same five
beside its own shell and ctr. The dashboard's table of the agents is
agents.py, whose rows are agent-table.json beside it: this list is read from
that file, and unit/test_agentids.py holds it and bb-tty's to the table.
Here, standard library only, because a node carries this folder and its root
reads a sign-in with nothing else on its path (python3 -I login-list.py).
"""
import json
import os


# What of a shipped agent's row the vetted catalog's copy of its adapter
# takes the place of, when the catalog's rev is past the row's: how its
# guards reach it, how it is launched, what Start offers, how it signs in
# and how it is told a command needs no asking. Who it is (its id, its
# program, its jobs) is the release's alone.
ADAPTER = ("models", "efforts", "model_from", "state_from", "log", "page", "mcp", "plugins", "hooks", "launch", "allow", "signin")
# The bundle's file of the catalog's newer rows, beside its catalog of
# toolchains: its `agents` are these adapters, by id.
NEWER = os.path.join("config", "toolchains.catalog.json")


def _rev(row):
    v = row.get("rev", 1) if isinstance(row, dict) else 1
    return v if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 9999 else 1


def merged(rows, newer):
    """The table's rows with the catalog's newer adapter in each one's
    place: `newer` is {id: adapter with its rev}, taken for a row only
    where its rev is past the row's own. The adapter's keys take the row's
    whole (one it does not say is one the agent no longer has), the rest
    of the row stays the release's, and the row says where it came from."""
    if not isinstance(newer, dict) or not newer:
        return rows
    out = []
    for r in rows:
        c = newer.get(r.get("id")) if isinstance(r, dict) else None
        if not (isinstance(c, dict) and _rev(c) > _rev(r)):
            out.append(r)
            continue
        row = {k: v for k, v in r.items() if k not in ADAPTER}
        row.update({k: c[k] for k in ADAPTER if c.get(k) is not None}, rev=_rev(c), adapter_from="catalog")
        out.append(row)
    return out


def _newer(here):
    """The catalog's newer adapters this bundle carries, {} where it
    carries none."""
    try:
        with open(os.path.join(here, "..", "..", NEWER), encoding="utf-8") as f:
            got = json.load(f).get("agents")
    except (OSError, ValueError, AttributeError):
        return {}
    return got if isinstance(got, dict) else {}


def _table():
    """The agents' table as its file has it (scripts/dashboard/
    agent-table.json, which a bundle carries beside this folder), by this
    file's own path with its links followed, with the catalog's newer
    adapters the bundle carries in their rows' places; {} where it does
    not read."""
    here = os.path.dirname(os.path.realpath(__file__))
    try:
        with open(os.path.join(here, "..", "dashboard", "agent-table.json"), encoding="utf-8") as f:
            got = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(got, dict):
        return {}
    if isinstance(got.get("agents"), list):
        got["agents"] = merged(got["agents"], _newer(here))
    return got


def rows():
    """The shipped agents' rows, each as this bundle would run it: the
    table's, with the catalog's newer adapter where the bundle carries one."""
    got = _table().get("agents")
    return [r for r in got if isinstance(r, dict) and isinstance(r.get("id"), str) and r["id"]] if isinstance(got, list) else []


_rows = rows


def row(agent):
    """A shipped agent's row as the table's file has it, {} for no such
    agent."""
    return next((r for r in _rows() if r["id"] == agent), {})


# The shipped agents' ids in their table's order.
SHIPPED = tuple(r["id"] for r in _rows())
# What a record stores for a change a session made, whichever agent ran it.
SESSION_WORD = str(_table().get("session_word") or "")
# ...and what one AerieOS ships carries as its author, beside the operator's
# and a session's.
SHIPPED_WORD = "shipped"


def commands(here=None):
    """The programs a session's agent runs as, by the name a process list
    shows: each shipped agent's command, and each pack agent's where
    `here` (the caller's folder, as packs_file takes it) leads to a bundle's
    packs."""
    out = [str(r.get("command") or r["id"]) for r in _rows()]
    for r in pack_rows(here) if here else []:
        a = r.get("agent") if isinstance(r, dict) else None
        if isinstance(a, dict) and isinstance(a.get("command"), str) and a["command"]:
            out.append(a["command"])
    return tuple(dict.fromkeys(out))


def packs_file(here):
    """The tool packs this bundle carries, beside its catalog, or the file
    AERIE_TOOLPACKS_JSON names. `here` is the caller's own folder, two below
    the bundle's root, as the caller reads its own path: login-list.py as it
    was started, bb-agent-hook with its links followed, since a hook may be
    reached through one and the bundle is where the link leads."""
    return os.environ.get("AERIE_TOOLPACKS_JSON") or os.path.join(here, "..", "..", "config", "toolpacks.json")


def pack_rows(here):
    """That file's rows as it has them, [] when it cannot be read or holds
    no list of them. A row is checked by its reader: not every one is a
    dict, and few bring an agent."""
    try:
        with open(packs_file(here), encoding="utf-8") as f:
            rows = json.load(f).get("toolchains") or []
    except (OSError, ValueError, AttributeError):
        return []
    return rows if isinstance(rows, list) else []


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--first"]:
        # The agent a session that names none is, for the shell library.
        print(SHIPPED[0] if SHIPPED else "")
