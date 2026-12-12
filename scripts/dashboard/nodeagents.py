"""The coding agents on the nodes: which a node holds and at what version,
whether one is being installed there, and what an install ends.

A coding agent is a pack, and a pack is installed into a node's toolchain
store by the node's toolchain job, updated by the same job and removed by
it: there is no other way one arrives, whoever packed it. So everything
here is read from what the toolchains already know (the store a node
reports, its jobs, the pack as it is kept) and asked for an agent by its
id, which is its pack's name. Nothing here names an agent.

    version(n, agent)        the version of it a node's store holds, "" for none
    has(n, agent)
    updating(node, agent)    its pack's job is queued or running there
    start_hold(...)          why a session of it cannot start there now, or ""
    holds() / missing_nodes()  the nodes that run sessions and hold no agent
    end_sessions(node, a)    its sessions there ended, before its program moves
    rows(n)                  each agent's row for one node (GET /api/agents)
    verb(principal, req)     install, update or remove one there (POST /api/agents)

UPDATING IS A PERSON'S, NEVER A SESSION'S. The store is the job account's
and read-only in a session's view, so nothing typed in a session changes
what runs. An install ends that agent's sessions on the node first, since a
conversation mid-turn is the wrong place to swap the program under, and
nobody starts them again: the space rows do, when a person presses them;
while the job runs those starts are held with the reason.
"""
import time

import agents

nodes = None               # nodes.py: node, node_list, jobs_for, session_kill
node_sessions = None       # server.node_tmux_sessions
tmux_base = None           # server.tmux_base
toolchains = None          # toolchains.py: payload_for_node, verb, store_known
audit = None
# {(agent id, node id): when} for an install pressed and not yet queued:
# ending the node's sessions comes first and is a round trip each, and in
# those seconds the hold read nothing, so a space's button was live and a
# press on it started a session the install was about to end. The job is
# the fact once it exists; this is the fact until then.
_pressed = {}


def configure(*, nodes_module, node_sessions, tmux_base, toolchains_module, audit=None):
    globals().update(nodes=nodes_module, node_sessions=node_sessions, tmux_base=tmux_base,
                     toolchains=toolchains_module, audit=audit)


def version(n, agent_id):
    """The version of this agent a node's toolchain store holds, as the
    node reports its store (toolchain_versions, by the pack's name), or ""."""
    held = ((n or {}).get("reported") or {}).get("toolchain_versions")
    return str(held.get(str(agent_id)) or "") if isinstance(held, dict) else ""


def has(n, agent_id):
    """Whether a node has this agent to run: its pack in its store, or the
    copy an earlier release installed there until that has moved to its
    pack (agents.on_node)."""
    a = agents.get(agent_id)
    return bool(a) and agents.on_node((n or {}).get("reported"), a)


def runs_sessions(n):
    """Whether a node runs sessions at all: an agent node with a session
    account, that is not kept for hosting alone."""
    se = ((n or {}).get("reported") or {}).get("session") or {}
    return bool(n) and n.get("kind") == "agent" and bool(se.get("up")) and not (n.get("config") or {}).get("host_only")


def _says_its_store(n):
    """Whether a node has said what its store holds: one that has not is
    not evidence that an agent is absent."""
    held = ((n or {}).get("reported") or {}).get("toolchain_versions")
    return isinstance(held, dict) and (bool(held) or bool(toolchains and toolchains.store_known(n)))


def updating(node_id, agent_id):
    """True while this agent's pack is being installed, updated or removed
    on the node: the fact the holds and the rows read, taken from the job
    list rather than a flag, so a restart cannot leave a hold up with
    nothing behind it."""
    if nodes is None:
        return False
    if time.time() - _pressed.get((str(agent_id), node_id), 0) < 120:
        return True
    return any(str(agent_id) in [str(x) for x in ((j.get("spec") or {}).get("names") or [])]
               and (j.get("spec") or {}).get("action") in ("install", "remove")
               for j in nodes.jobs_for(node_id=node_id, n=20, type="toolchain", active=True))


def start_hold(project, node_id, agent_id):
    """A sentence when a session of this agent on this node has to wait,
    or "": its pack's job running there holds every start until it ends,
    and a node whose store does not hold it has nothing to start. Nothing
    updates by itself: a node stays on what it has until Update is
    pressed."""
    n = nodes.node(node_id) if nodes else None
    a = agents.get(agent_id)
    if not n or not a or n.get("kind") != "agent":
        return ""
    if updating(node_id, a.id):
        return (f"{a.product} is being installed on {n['name']}: start {a.name} on {project} again when its "
                "row on the Installed page comes back")
    if runs_sessions(n) and _says_its_store(n) and not has(n, a.id):
        return f"{a.product} is not installed on {n['name']}: the Library installs it"
    return ""


def missing(n):
    """True when a node runs sessions, has said what its store holds, and
    holds no coding agent at all: a session there has nothing to run."""
    return runs_sessions(n) and _says_its_store(n) and not any(has(n, a.id) for a in agents.rows())


def _agent_nodes():
    return [n for n in (nodes.node_list() if nodes else []) if n.get("kind") == "agent"]


def missing_nodes():
    """The ids of the nodes that run sessions and hold no coding agent."""
    return {n["id"] for n in _agent_nodes() if missing(n)}


def holds(reap=False):
    """{node id: why} where no session can start on a node for want of any
    coding agent, which the Library installs on purpose (a node's
    provisioner installs none). Never a hold that ends a session already
    running (`reap`): a running session shows one was there, so the reading
    is stale, and an install ends its own agent's sessions itself."""
    if reap:
        return {}
    return {n["id"]: f"No coding agent is installed on {n['name']}: the Library installs one" for n in _agent_nodes() if missing(n)}


def end_sessions(node_id, a):
    """End this agent's sessions on the node, before its program is
    replaced or taken away."""
    ended = []
    for s in node_sessions() if node_sessions else []:
        got, _stem = agents.of_session(tmux_base(s["name"]))
        if s.get("node_id") == node_id and got is not None and got.id == a.id:
            r = nodes.session_kill(node_id, s.get("node_name") or s["name"])
            if not r.get("error"):
                ended.append(s["name"])
    return ended


def row(n, item, job):
    """One agent's row for a node, from its pack's row among the node's
    toolchains (toolchains.payload_for_node): the version there against the
    one an install brings now, and whether its job is running."""
    a = agents.get(item["name"])
    if not a:
        return None
    pack = item.get("pack") or {}
    here = bool(item.get("installed"))
    behind = here and item.get("state") == "update"
    ver = (pack.get("version") if here and not behind and not item.get("unknown") else "") or item.get("version") or ""
    busy = bool(job.get("running")) and job.get("action") != "check" and a.id in [job.get("current"), *(job.get("queue") or [])]
    failed = a.id in (job.get("failed") or [])
    return {"name": a.id, "agent": a.id, "label": a.product, "for": a.name,
            "installed": ver if here else "", "here": here,
            "latest": (pack.get("version") if behind else "") or item.get("latest") or pack.get("version") or "",
            "state": "absent" if not here else "update" if behind else "current",
            "held": item.get("held"), "downloads": item.get("downloads") or [],
            "managed": bool(((n.get("reported") or {}).get("sandbox"))),
            "running": busy or updating(n["id"], a.id), "action": job.get("action") or "install",
            "error": str((job.get("errors") or {}).get(a.id) or "")[:200] if failed and isinstance(job.get("errors"), dict) else ""}


def rows(n):
    """Every coding agent's row for a node, in the agents' one order; none
    for a node that runs no session, whatever its store holds."""
    if not runs_sessions(n) or toolchains is None:
        return []
    tc = toolchains.payload_for_node(n["id"])
    by = {i["name"]: i for i in tc.get("items") or [] if (i.get("pack") or {}).get("kind") == "agent"}
    out = [row(n, by[a.id], tc.get("job") or {}) for a in agents.rows() if a.id in by]
    return [r for r in out if r]


def verb(principal, req):
    """The coding agents' presses for one agent on one node: install (or
    update) and remove, each the toolchain job any pack is installed by,
    that agent's sessions on the node ended first. The caller has decided
    who may. (payload, status)."""
    action = str(req.get("action") or "")
    nid = str(req.get("node") or "")
    a = agents.get(req.get("agent"))
    if action == "update":
        action = "install"
    if action not in ("install", "remove") or not a:
        return {"error": "install or remove, for one of the coding agents"}, 400
    n = nodes.node(nid) if nodes else None
    if not n:
        return {"error": "no such node"}, 400
    if not runs_sessions(n):
        return {"error": f"{n['name']} runs no session account, so there is nowhere for {a.product} to run"}, 400
    _pressed[(a.id, nid)] = time.time()
    try:
        return toolchains.verb(action, {"node": nid, "names": [a.id]}, principal)
    finally:
        _pressed.pop((a.id, nid), None)
