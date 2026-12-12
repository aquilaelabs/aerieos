"""Which plugins each person has installed for a coding agent, on each node.

A plugin is a person's choice, made inside their own session of an agent that
has plugins of its own, and it lives in that account's home on the node the
session ran on, where the agent's manifest says it keeps them (plugins). Nothing
about it is AerieOS's to install or refuse (docs: only machine-wide managed
settings can restrict one). What is AerieOS's is being able to see them: a
tester whose session behaves oddly may have ten plugins adding their own hooks
and instructions beside AerieOS's, and "which plugins do you have" should
have an answer on the Profile page and in aerie diag rather than a trip to the
node.

The facts arrive the way a node's logins do: the agent runs `aerie login --list`
as the session account every few minutes and carries its rows up on the
heartbeat, each with the plugins that account installed there and its coding
agents' MCP servers; a row with neither means the account has none there, and
its entry for that node goes.

Kept as {uid: {node id: {"at": when, "plugins": {agent: [...]}}}} in its own file, and
written only when what a node says differs from what is stored, since this
arrives on a heartbeat and a heartbeat must not cost a write.
"""
import json
import time
from pathlib import Path

import agents
import statefile

STATE = Path("/config")
write_json = None


def configure(*, state, write_json):
    globals().update(STATE=Path(state), write_json=write_json)


def _file():
    return STATE / "claude-plugins.json"


def _load():
    try:
        d = json.loads(_file().read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _clean(rows):
    out = []
    for r in (rows if isinstance(rows, list) else [])[:64]:
        if not isinstance(r, dict) or not str(r.get("id") or "").strip():
            continue
        en = r.get("enabled")
        out.append({"id": str(r["id"])[:120], "version": str(r.get("version") or "")[:40],
                    "scope": str(r.get("scope") or "")[:12],
                    "project": str(r.get("project") or "")[:80],
                    "enabled": None if en is None else bool(en)})
    return sorted(out, key=lambda x: (x["id"], x["scope"], x["project"]))


def _clean_by(p):
    """{agent: [plugins]} as a node said it: each agent's own list, by its
    id. A bare list is the form a node's older bundle sends, the plugins of
    the agent a report that names none is for."""
    if isinstance(p, list):
        p = {agents.UNNAMED: p}
    if not isinstance(p, dict):
        return {}
    out = {str(a)[:20]: _clean(rows) for a, rows in p.items() if str(a) in agents.IDS}
    return {a: rows for a, rows in out.items() if rows}


def _clean_mcp(m):
    """{agent: [server names]} as a node said it."""
    if not isinstance(m, dict):
        return {}
    return {str(a)[:20]: sorted(str(x)[:80] for x in v)[:32]
            for a, v in m.items() if isinstance(v, list) and v and str(a) in agents.IDS}


def report(node_id, rows):
    """What a node's `aerie login --list` said about each account's plugins,
    and its coding agents' MCP servers beside them. True when
    anything was written."""
    if not isinstance(rows, list):
        return False
    with statefile.locked(_file()):
        d = _load()
        moved = False
        for r in rows[:64]:
            if not isinstance(r, dict):
                continue
            uid = str(r.get("uid") or "")
            if not uid.startswith("u_") or len(uid) > 16:
                continue
            got = _clean_by(r.get("plugins"))
            mcp = _clean_mcp(r.get("mcp"))
            mine = d.setdefault(uid, {})
            if not got and not mcp:
                if node_id in mine:
                    del mine[node_id]
                    moved = True
                if not mine:
                    d.pop(uid, None)
                continue
            was = mine.get(node_id) or {}
            if was.get("plugins") == got and (was.get("mcp") or {}) == mcp:
                continue
            mine[node_id] = {"at": int(time.time()), "plugins": got, **({"mcp": mcp} if mcp else {})}
            moved = True
        if moved:
            write_json(_file(), d)
        return moved


def _by(kept):
    """A stored entry's plugins by agent: a list kept before they were
    is the unnamed agent's."""
    return {agents.UNNAMED: kept} if isinstance(kept, list) and kept else kept if isinstance(kept, dict) else {}


def of(uid, node_names=None):
    """[{node, name, at, plugins, mcp}] for one account, one entry per node
    it has any on: `plugins` {agent: [...]} and `mcp` {agent: [names]}.
    `node_names` maps an id to the name to show; an id it does not name (a
    node since removed) is shown as its id."""
    names = node_names or {}
    return [{"node": nid, "name": names.get(nid, nid), "at": v.get("at", 0),
             "plugins": _by(v.get("plugins")), "mcp": v.get("mcp") or {}}
            for nid, v in sorted((_load().get(uid) or {}).items())]


def everyone():
    """{uid: {node id: [...]}} for aerie diag: every account's, on every
    node, each agent's plugins in one list."""
    return {uid: {nid: [p for rows in _by(v.get("plugins")).values() for p in rows] for nid, v in per.items()}
            for uid, per in _load().items()}
