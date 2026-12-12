"""State 45 to 46: every coding agent is a pack, switched for a space by
its Coding agents.

A coding agent a release carried used to be a row of a table with jobs of
its own, and the vetted catalog's newer copy of its adapter was kept beside
that table (catalog-agents.json). Every agent is a pack now: the ones a
release carries are kept as packs when the controller starts, a later one
is the catalog's pack kept in its place, and nothing reads that file, so it
goes.

A pack that brings a coding agent used to be switched on for a space among
its tool packs (packs_on), beside the space's own list of the coding agents
it leaves off (agents_off): two switches for one agent. The agent's own
switch is the one that is read now, so its pack's name is taken out of
every packs_on, where it would otherwise sit as a tool pack nobody lists.
A build from before this state reads a pack not named there as off for the
space, which is why the state moves.

Idempotent: a second run finds no file and no such name. Never edited once
shipped (stateversion.py).
"""
import json
from pathlib import Path


def _agent_packs(state):
    """The names of the kept packs that bring a coding agent."""
    try:
        packs = json.loads((state / "toolpacks.json").read_text(encoding="utf-8")).get("packs") or {}
    except (OSError, ValueError, AttributeError):
        return set()
    return {n for n, r in packs.items() if isinstance(r, dict) and (r.get("manifest") or {}).get("pack_agent")}


def _without(node, names):
    """Whether any packs_on under `node` lost one of `names`, edited in place."""
    moved = False
    if isinstance(node, dict):
        on = node.get("packs_on")
        if isinstance(on, list) and any(x in names for x in on):
            node["packs_on"] = [x for x in on if x not in names]
            moved = True
        for v in node.values():
            moved = _without(v, names) or moved
    elif isinstance(node, list):
        for v in node:
            moved = _without(v, names) or moved
    return moved


def run(ctx):
    state = Path(ctx["state"])
    (state / "catalog-agents.json").unlink(missing_ok=True)
    names = _agent_packs(state)
    prefs = state / "claude-prefs.json"
    if not names or not prefs.is_file():
        return
    try:
        doc = json.loads(prefs.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if _without(doc, names):
        tmp = prefs.with_name(prefs.name + ".new")
        tmp.write_text(json.dumps(doc, indent=2), encoding="utf-8")
        tmp.replace(prefs)
