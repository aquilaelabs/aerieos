#!/usr/bin/env python3
"""The node data plane: the node registry and, from phase 3, the agent
channel (enrollment tokens, node credentials, the heartbeat with its census,
and the job rows an `exec` job rides in on; docs/nodes.md §4, §9).

Phase 1 seeded a `local` node for the container itself, answered a read-only
list, stamped which node a piece of work ran on, and wrote an audit row for
every mutation the server takes. It also mirrored DOCKER_HOST into an `ssh`
node so the sandbox VM had a record; that kind is retired (roadmap #24) and
`local` and `agent` are the two that remain. Phase 2 made the registry
editable. Phase 3 is the
first time something OTHER than this container writes here: an agent on a
node dials in with a bearer token, says what it is, asks for work, and
reports what happened. Phase 4 made the job rows the queue: placement is a
function (pick), a job may name a selector instead of a node and is frozen to
the node that takes it, cancel is a flag the runner reads, and a node that
stops answering loses its jobs rather than holding them forever. The store
under all of it (the connection, the migrations, ids and the audit trail) is
db.py's, and so are the one-way doors it was built to keep.
"""
import contextlib
import hashlib
import hmac
import importlib.util
import json
import math
import os
import platform
import re
import secrets
import sqlite3
import threading
import time
import urllib.parse
from pathlib import Path
import sys
# Beside this file, whichever way it was loaded: bb's own Python and the
# doctor's probe load this module by path.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import names   # noqa: E402
import agents  # noqa: E402
import seams   # noqa: E402
from fields import field   # noqa: E402
import db   # noqa: E402
import turns   # noqa: E402
import timing   # noqa: E402
import enrollscript   # noqa: E402
sys.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))  # the product's names
import product   # noqa: E402
from db import _exec, _lock, _rows, audit, mint   # noqa: E402

HERE = Path(__file__).resolve().parent

# The controller's own node id. Well-known rather than minted, from the brief:
# a single-container deployment must work with zero remote hosts, and `local`
# is the one id that may exist before any enrollment has ever happened.
LOCAL = "local"



def configure(*, state):
    """Open the store (db.py) and make sure the controller's own node is in
    it: the one row the registry holds before any enrollment."""
    db.configure(state=state)
    _seed_local()


# ---------------------------------------------------------------------------
# nodes

_JSON_COLS = ("capabilities", "services", "labels", "agent", "reported",
              "routing", "config")


def _inflate(row):
    for k in _JSON_COLS:
        with contextlib.suppress(ValueError, TypeError):
            row[k] = json.loads(row[k])
    return row


# One read of the record per request (pages took
# seconds to load). The status read asked for the same node rows dozens of
# times, once per project per node and again for each of the bell's sources,
# and every ask queued on the store's one lock behind the agents' writes:
# inside held, each is read once and handed out as a copy.
_held = threading.local()


@contextlib.contextmanager
def held():
    """Read each node once for the length of the block, on this thread.
    Nested blocks share the outer one's reads."""
    if getattr(_held, "rows", None) is not None:
        yield
        return
    _held.rows = {}
    try:
        yield
    finally:
        _held.rows = None


def _once(key, read):
    """`read()`, or what it gave earlier in this held() block; a copy of
    each row either way, so a caller that writes on one writes on its own."""
    memo = getattr(_held, "rows", None)
    if memo is None:
        return read()
    if key not in memo:
        memo[key] = read()
    got = memo[key]
    if isinstance(got, list):
        return [dict(r) for r in got]
    return dict(got) if got else got


def node_list(all=False):
    """The nodes, JSON columns inflated. Read once per held() block."""
    return _once(("list", bool(all)), lambda: _node_list(all))


def _node_list(all=False):
    """The nodes, JSON columns inflated. Retired rows are history: kept in
    the table (door 1: ids are never reused, and an old record must stay
    explicable) and left out of every list unless asked for. Each row also
    names the system job in flight on it, so the tab can say "applying"
    without a second fetch."""
    rows = [_live(_inflate(r)) for r in _rows(
        "SELECT * FROM nodes ORDER BY kind = 'local' DESC, created")]
    busy, inflight = {}, {}
    # Every job that has not finished, not only the system ones. A button
    # whose job type was not tracked here came back live on the repaint that
    # followed the press: pressing() grays it for the round trip, and then
    # the render put a fresh, enabled one in its place. Update agent did
    # exactly that, which is what the operator kept seeing.
    for j in _rows("SELECT id, node, type, spec, state, step, started FROM jobs WHERE "
                   "state IN ('queued', 'assigned', 'running')"):
        # Its step and when it started ride along: a
        # page holding its steps behind the job says what runs and how long.
        entry = {"id": j["id"], "type": j["type"], "state": j["state"], "step": (j["step"] or "")[:60], "started": j["started"] or 0}
        inflight.setdefault(j["node"], []).append(entry)
        if j["type"] != "system":
            continue
        try:
            sp = json.loads(j["spec"])
            # The apply's name beside the type: a system job is one type
            # for six things, and the Uninstall button was reading "is an
            # uninstall in flight" off the type alone and never graying.
            entry["apply"] = sp.get("apply", "")
            # A light one (a quick read as root: a log's last lines for its
            # tab, asked again every few seconds) changes nothing on the
            # node and holds nothing of it: the row is not applying, and
            # its sections' Apply are not held behind it.
            if sp.get("light"):
                continue
            busy[j["node"]] = {"id": j["id"], "what": sp.get("apply", ""),
                               # A store move waiting for the node to be quiet
                               # says so, not "applying".
                               "quiet": bool(sp.get("quiet")), "state": j["state"],
                               "slot": str((sp.get("config") or {}).get("slot") or ""),
                               # Which feature and which way, for its row.
                               "feature": str((sp.get("config") or {}).get("id") or "") if sp.get("apply") == "feature" else "",
                               "op": str((sp.get("config") or {}).get("op") or "") if sp.get("apply") == "feature" else ""}
        except (ValueError, AttributeError):
            busy[j["node"]] = {"id": j["id"], "what": ""}
    # ...and the last system job that FINISHED on each, which is the only
    # account of an apply that did not work. Without it the operator pressed
    # Apply storage, the job ran, failed, and the section went straight back
    # to "4 changes to apply", with no sign an attempt had happened at all,
    # which reads as a button that does nothing. Bounded: the newest rows
    # are the only ones that could be anybody's last.
    done, runner = {}, {}
    for j in _rows("SELECT id, node, spec, state, error, ended FROM jobs "
                   "WHERE type = 'system' AND state IN ('succeeded', 'failed', "
                   "'canceled') ORDER BY ended DESC, rowid DESC LIMIT 200"):
        if j["node"] in done and j["node"] in runner:
            continue
        try:
            spec = json.loads(j["spec"])
        except (ValueError, TypeError):
            spec = {}
        # The last RUNNER apply too, which the last apply of any kind hides
        # as soon as anything else runs there: one root ask after a failed
        # install, and that failure was nobody's last.
        if spec.get("apply") == "runner" and j["node"] not in runner:
            runner[j["node"]] = {"id": j["id"], "state": j["state"], "ended": j["ended"],
                                 "want": (spec.get("config") or {}).get("want", True),
                                 "slot": str((spec.get("config") or {}).get("slot") or "")}
        if j["node"] in done:
            continue
        done[j["node"]] = {"id": j["id"], "what": spec.get("apply", ""),
                           "state": j["state"], "error": (j["error"] or "")[:200],
                           "ended": j["ended"], "cfg": spec.get("config"),
                           "feature": str((spec.get("config") or {}).get("id") or "") if spec.get("apply") == "feature" else "",
                           "op": str((spec.get("config") or {}).get("op") or "") if spec.get("apply") == "feature" else ""}
    for r in rows:
        r["applying"] = busy.get(r["id"])
        r["jobs"] = inflight.get(r["id"], [])
        la = done.get(r["id"])
        if la:
            # Whether it is still about the record as it stands. Compared by
            # the config the job CARRIED rather than by when it ran: a save
            # and an apply land in the same second often enough that a clock
            # cannot tell them apart, and this can. A failure the operator
            # has since saved past is about a record that no longer exists.
            la = dict(la)
            la["current"] = la.pop("cfg", None) == apply_cfg(
                (r.get("config") or {}).get("desired"), la["what"])
        r["last_apply"] = la
        r["going"] = power_gone(r, done.get(r["id"]))
        r["runner_failed"] = _runner_failed(r, runner.get(r["id"]), r["applying"])
    return rows if all else [r for r in rows if r["state"] != "retired"]



def runner_slot(url):
    """The slot a runner's address maps to: its host and path, lowercase,
    letters, digits, dots and dashes, so it can name a directory on the
    node, a token file on the controller and a row on the tab. One runner
    per slot per node, since a runner's name on its host is the node's.
    The same function lives in scripts/agent/aerieos_agent/runners.py; the two must agree."""
    rest = re.sub(r"^[a-z]+://", "", str(url or "").strip().lower()).rstrip("/")
    rest = re.sub(r"\.git$", "", rest)
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9.]+", "-", rest)).strip("-.")[:60]


def runners_of(row):
    """The runners a node's record asks for, by slot: {slot: {url, forge,
    want, labels}}."""
    r = (row.get("services") or {}).get("runners")
    return r if isinstance(r, dict) else {}


def runners_reported(row):
    """The runners a node's census reports, as a list."""
    r = ((row.get("reported") or {}).get("services") or {}).get("runners")
    return r if isinstance(r, list) else []


def _runner_failed(row, last, applying):
    """The runner install that failed on a node: {id, slot, ended, why}, or
    None.

    Only while it is still the answer: the record asks for that runner and
    no runner apply is in flight that could be the retry. A runner the census
    reports as installed can carry one too: a reinstall that failed left it
    standing, and the row says both. The census knows only what is
    installed, so without this a failed install read as "asked for; not
    reported yet" for as long as nobody pressed Install again."""
    if not last or last["state"] != "failed" or not last["want"]:
        return None
    if (applying or {}).get("what") == "runner":
        return None
    slot = last.get("slot") or ""
    want = runners_of(row).get(slot) or {}
    if not want.get("want"):
        return None
    return {"id": last["id"], "slot": slot, "ended": last["ended"], "why": failed_why(last["id"])}


_WHY = {}


def failed_why(job_id):
    """What a failed job's log says about why, for one line on a row.

    A job that ran a command failed on it, so it is that command's output,
    the last two lines of it because a tool's advice tends to follow its
    reason (config.sh names the missing libicu, then says to run a script).
    A job that failed before running one ends on the agent's own sentence,
    so it is the last line. A finished job's log never changes: read once."""
    if job_id not in _WHY:
        lines = [x.strip() for x in job_tail(job_id).splitlines() if x.strip()]
        cmd = max((i for i, x in enumerate(lines) if x.startswith("$ ")), default=-1)
        said = lines[cmd + 1:] if 0 <= cmd < len(lines) - 1 else lines[-1:]
        # Long enough for the helper's 403 line, whose second half says which
        # permission the token lacks: the part that is worth reading.
        _WHY[job_id] = " · ".join(x[:400] for x in said[-2:])[:700]
    return _WHY[job_id]


def node(node_id):
    """One node's row, JSON columns inflated; read once per held() block."""
    return _once(("node", node_id), lambda: _node(node_id))


def _node(node_id):
    got = _rows("SELECT * FROM nodes WHERE id = ?", (node_id,))
    return _live(_inflate(got[0])) if got else None


# How long an agent may go unheard before its row says offline: three polls,
# so one slow answer or a controller restart is not an outage on the screen.
LIVE_S = 3 * 25


def quiet(n):
    """A node whose agent has gone quiet, said the one way every refusal and
    row says it: "box is not answering", or "" while it answers (and for a
    node with no agent to answer). A caller adds what follows from it."""
    if not n or n.get("live") is not False:
        return ""
    return f"{n.get('name') or n.get('id') or 'the node'} is not answering"


def reachable(n):
    """Why nothing new can be handed to a node now, or "" when it takes
    work and its agent answers: what it is set to (draining, disabled,
    retired, waiting for enrollment), then an agent gone quiet. The state
    is the person's setting and liveness the machine's fact (_live); a
    caller that asks both asks here."""
    if not n:
        return "no such node"
    if n.get("state") != "online":
        return f"{n.get('name') or n.get('id')} is {n.get('state') or 'not online'}"
    return quiet(n)


def _live(rec):
    """Liveness is derived, never stored. The `state` column is the
    OPERATOR's intent (online, draining, retired, pending), and whether an
    agent is actually talking to us is a different fact with a different
    owner, so it rides beside it: `live` is True while the last heartbeat is
    recent, False once it is not, and None for a node kind that has no
    heartbeat to be late with, which since roadmap #24 is only local: us."""
    if rec.get("kind") == "agent":
        seen = (rec.get("agent") or {}).get("last_seen") or 0
        rec["live"] = (time.time() - seen) < LIVE_S
    else:
        rec["live"] = None
    return rec


def _insert_node(rec):
    # ssh_addr is written empty and read by nothing: the kind that used it is
    # retired (roadmap #24). The column stays because migrations are numbered
    # and append-only (dropping one is a one-way door across two engines for
    # a cosmetic gain), so it is written rather than special-cased away.
    cols = ("id", "name", "kind", "pool", "created", "state", "concurrency",
            "ssh_addr", "os", "arch", *_JSON_COLS)
    vals = [json.dumps(rec.get(c, {})) if c in _JSON_COLS
            else rec.get(c, "") if c in ("os", "arch") else rec.get(c)
            for c in cols]
    _exec(f"INSERT INTO nodes ({', '.join(cols)}) VALUES "
          f"({', '.join('?' * len(cols))})", vals)


STORE_ID_FILE = ".bb-store-id"

# Where this container keeps its toolchains. `aerie toolchains root` is the authority
# and toolchains.py asks it, but nodes.py is imported at boot before any of
# that and must not shell out on the seed path, so the same two answers bb
# itself resolves between, in the same order.
def sdk_root_of_controller():
    r = (os.environ.get("SDK_ROOT") or "").strip()
    if r:
        return r
    return "/sdk" if os.path.isdir("/sdk") else ""


def store_id(path, make=True):
    """A stable id for the store at `path`, from a marker inside it.

    Two machines mounting one share have no way to recognize each other by
    path: this container reaches the toolchain store through the host's user-share layer
    (fstype fuse.shfs, source "shfs") while a node reaches the same bytes
    over NFS (nas:/mnt/user/sdk). Neither string can be derived from the
    other without knowing the host, so pairing on the mount cannot work.

    A file in the store answers exactly, whatever the transport, and it is
    store-specific rather than machine-specific, so it is the one kind of
    thing that belongs in a shared store.
    """
    if not path:
        return ""
    f = os.path.join(path, STORE_ID_FILE)
    try:
        with open(f) as fh:
            got = fh.read().strip()[:64]
        if got:
            return got
    except OSError:
        pass
    if not make:
        return ""
    made = "s_" + secrets.token_hex(8)
    try:
        # Exclusive, so two machines racing the first mount cannot each
        # believe they created it: the loser reads the winner's.
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        with os.fdopen(fd, "w") as fh:
            fh.write(made + "\n")
        return made
    except FileExistsError:
        return store_id(path, make=False)
    except OSError:
        return ""


def _seed_local():
    """The controller as a node, present from the first boot.

    Re-seeded shallowly on every boot: the row survives, but the reported
    census is refreshed because it describes this container, and this boot is
    the authority on this container. No capabilities at all (roadmap #24,
    10c): the image carries no JDK and no Android SDK, so package-build is a
    node's; docker-host was never here (the local node is not a sandbox,
    docs/nodes.md §12). The row
    stays so the controller is recognized as sharing a store with a node,
    and so a selector job can still be placed here on purpose.
    """
    reported = {
        "cpu": os.cpu_count() or 0,
        "mem_mb": _mem_mb(),
        "os": f"{platform.system().lower()} {platform.machine()}",
    }
    # This container's own toolchain store, reported like any node's. Without
    # it the controller could not be recognized as sharing a store with a
    # node, so the "one install at a time across all of them" arbitration
    # never engaged for the pair that most obviously needs it: the toolchain store,
    # mounted here and on the sandbox at once.
    root = sdk_root_of_controller()
    if root:
        st = {"path": root, "id": store_id(root)}
        with contextlib.suppress(OSError):
            u = os.statvfs(root)
            st["free_mb"] = int(u.f_bavail * u.f_frsize / 1048576)
            st["total_mb"] = int(u.f_blocks * u.f_frsize / 1048576)
        reported["stores"] = {"toolchains": st}
    system, arch = platform.system().lower(), platform.machine()
    if node(LOCAL):
        _exec("UPDATE nodes SET reported = ?, os = ?, arch = ? WHERE id = ?",
              (json.dumps(reported), system, arch, LOCAL))
        return
    _insert_node({
        "id": LOCAL, "name": "controller", "kind": "local",
        "pool": "default", "created": int(time.time()), "state": "online",
        "concurrency": 1, "ssh_addr": "", "os": system, "arch": arch,
        "capabilities": [],
        "services": {},                    # no runner here: CI is a node's
        "labels": {"arch": platform.machine()},
        "agent": {}, "reported": reported, "routing": {}, "config": {},
    })
    audit("system", "node-seed", LOCAL, {})


def _mem_mb():
    try:
        with open("/proc/meminfo") as f:
            m = re.search(r"MemTotal:\s+(\d+) kB", f.read())
        return int(m.group(1)) // 1024 if m else 0
    except OSError:
        return 0


def parse_paths(text):
    """"/here:/there, /a:/b" -> ({here: there}, "") or ({}, why)."""
    out = {}
    for pair in str(text or "").replace("\n", ",").split(","):
        pair = pair.strip()
        if not pair:
            continue
        here, _, there = pair.partition(":")
        here, there = here.strip().rstrip("/"), there.strip().rstrip("/")
        if not here.startswith("/") or not there.startswith("/") or " " in here + there:
            return {}, f"{pair} is not a /container:/host pair"
        out[here[:200]] = there[:200]
    return out, ""


def node_paths(node_id):
    """What this container's paths are called on the node's machine: the
    daemon resolves bind sources over there. {} when nothing is set."""
    n = node(node_id) if node_id else None
    p = (n.get("config") or {}).get("paths") if n else None
    return dict(p) if isinstance(p, dict) else {}


def node_paths_set(principal, node_id, text):
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if n["kind"] == "local":
        return {"error": "local's paths are its own; there is nothing to map"}
    paths, why = parse_paths(text)
    if why:
        return {"error": why}
    cfg = dict(n.get("config") or {})
    cfg["paths"] = paths
    _exec("UPDATE nodes SET config = ? WHERE id = ?", (json.dumps(cfg), node_id))
    _touch(node_id, principal, "node-paths", {"n": len(paths)})
    return {"ok": True, "paths": paths}


# The bindings the Docker tab's first pick is derived from: {project: node
# id}, set by the server from the projects' settings.
project_nodes = None


def first_up(nids):
    """(node id, fell_over_from): the first of a project's node set that is
    online and live, the primary first. The primary when it is
    up, or when none is, so a refusal still names the node the project is
    set to; else the first that is, with the primary it stood in for."""
    nids = [n for n in (nids or []) if n]
    if not nids:
        return "", ""
    for nid in nids:
        n = node(nid)
        if n and n.get("state") == "online" and (n.get("live") or n.get("kind") != "agent"):
            return nid, ("" if nid == nids[0] else nids[0])
    return nids[0], ""


def only_node():
    """The one node a space could be on, "" with none or several: not the
    controller's container, never one retired or for hosting alone, as the
    page's own pick (primaryNodes)."""
    got = [n["id"] for n in node_list() if n["kind"] != LOCAL and n["state"] != "retired" and not (n.get("config") or {}).get("host_only")]
    return got[0] if len(got) == 1 else ""


def node_for():
    """The node the Containers page opens on when nobody has picked one, and
    nothing more: not a default that work falls to. A project's containers
    go to the project's node, and a project with no node has nowhere to
    send, since there is no primary docker manager
    (after every new project landed on the newest enrolled node).

    Derived from the projects: the node most of them are bound to, so the
    tab opens where the work is. With nothing bound anywhere, the newest
    enrolled node that runs docker, else the newest enrolled, else local:
    the first pick on a box with no projects yet."""
    try:
        bound = {}
        for nid in (project_nodes() if project_nodes else {}).values():
            if nid:
                bound[nid] = bound.get(nid, 0) + 1
        if bound:
            have = {n["id"]: n for n in docker_nodes() if n["kind"] != "local"}
            live = [nid for nid in bound if nid in have]
            if live:
                return sorted(live, key=lambda nid: (-bound[nid], have[nid]["created"]))[0]
        # The newest node whose census says docker runs there, else the newest
        # the manager has somewhere to send to. An address is not a
        # daemon: a machine enrolled as a guest, with ssh and no docker, would
        # otherwise be the host of every instance nobody bound to a node. The
        # census is what the node last said about itself, so nothing is asked
        # on the status poll's path, and the choice holds still while a
        # machine is off instead of following its uptime around.
        #
        # Still better than "newest online", which is what it replaced: an
        # agent node that has never dialed in has no address at all, so it
        # could hold a project's containers only in principle, and picking it
        # left the manager talking to nothing.
        got = [n for n in docker_nodes() if n["kind"] != "local"]
        runs = [n for n in got if (n.get("reported") or {}).get("docker")]
        if runs or got:
            return sorted(runs or got, key=lambda n: n["created"])[-1]["id"]
    except sqlite3.Error:
        pass                     # a broken store falls back to the answer
    return LOCAL                 # that was always true before it existed


# ---------------------------------------------------------------------------
# mutations, phase 2: the Nodes tab's verbs. Every one writes an audit row
# with the principal the server hands it, because these ARE the mutations the
# audit table was built ahead of.

# What the tab may toggle. An unknown capability is refused rather than
# stored: the scheduler will one day place work on these strings, and a typo
# that sits in the table until then is a job that never places.
# What a node may be asked to do. NOT a setting any more (2 Sep): every node
# gets all of it at enrollment, because a project names one node and that node
# does everything for it. What the project can actually do there is what is
# INSTALLED on it, which the census reports as toolchains. This stays as the
# vocabulary of the node-side refusal (§15 door 7: an agent refuses a job
# outside what it enrolled with), so a restricted node remains expressible
# without anybody having to configure one to get ordinary work done.
CAPABILITIES = ("docker-host", "package-build", "deploy-target")
_rev = [0]


def rev():
    """Bumped on every node mutation and every heartbeat; /api/revs carries
    it so open views refetch instead of the list riding the status poll
    (docs/nodes.md §13). Liveness is derived, not written, so a node going
    QUIET writes nothing; the count of live nodes is folded in so that its
    row goes gray without anyone touching the store."""
    return f"{_rev[0]}.{sum(1 for n in node_list() if n.get('live'))}"


def _bump():
    _rev[0] += 1


# The heartbeat's numbers alone (cpu, memory, store headroom): what the Nodes
# page draws and nothing else does, so a token of their own.
_sample_rev = [0]
HEARTBEAT_NEWS = ("published", "sessions", "sync", "sync_drain", "sync_clean", "held")


def sample_rev():
    return str(_sample_rev[0])


# A node's containers changing, by the fingerprint its heartbeat carries:
# the Containers page re-reads on it, so a container that crashed or that a
# shell started is on the page with no Refresh.
_ctr_rev = [0]


def ctr_rev():
    return str(_ctr_rev[0])


def _touch(node_id, principal, action, fields):
    audit(principal, action, node_id, fields)
    _bump()


def node_add(principal, name, ssh_addr, capabilities=None, pool="default"):
    """Gone (roadmap #18): a node is enrolled with a token, and only with a
    token. It stayed until compose could run on the agent, because until
    then a node still needed an ssh key on top of its token for docker,
    which meant two enrollments for one machine, and a token-only node (the
    cloud case) could take every job EXCEPT docker. Compose is an agent job
    now and proved on a real VM, so the key buys nothing and the second
    enrollment can go.

    Kept as a refusal rather than deleted so the endpoint answers with the
    way in rather than a 404.
    """
    return {"error": "ssh nodes are gone; enroll the machine with a token "
                     "instead: Enroll node mints one, and provision-linux.sh "
                     "--controller URL --token bbe_… on the machine does the "
                     "rest. It needs no key from this container, and it then "
                     "takes every kind of job, docker included."}


NODE_NAME_SAID = "a node name is letters, digits, dots, dashes and underscores, starting with a letter or digit"


def node_update(principal, node_id, fields):
    """Rename, re-pool, relabel, set concurrency, and (for a deliberately
    restricted node, which nothing in the UI makes) capabilities:
    the editable half of a row. Never the id, the kind or the address: an
    address is an identity question, and the answer to "this node moved"
    is a new node (door 1), not an edit that makes old records lie."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    sets, args = [], []
    if "name" in fields:
        # The name is what a node is called everywhere here: the pickers,
        # the project rows, and the label a runner registers with. One
        # word, the charset a label and a hostname both take, and not one
        # another live node already wears. The controller's own row is not
        # a node anybody names.
        name = str(fields["name"]).strip()[:60]
        if n["kind"] == "local":
            return {"error": "this container is not a node to rename"}
        if not names.PROJECT_NAME.fullmatch(name):
            return {"error": NODE_NAME_SAID}
        if any(o["id"] != node_id and o["state"] != "retired"
               and o["name"].lower() == name.lower() for o in node_list()):
            return {"error": f"another node is already called {name}"}
        sets.append("name = ?"); args.append(name)
    if "pool" in fields:
        sets.append("pool = ?")
        args.append(str(fields["pool"]).strip()[:60] or "default")
    if "concurrency" in fields:
        try:
            c = max(1, min(64, int(fields["concurrency"])))
        except (TypeError, ValueError):
            return {"error": "concurrency is a small whole number"}
        sets.append("concurrency = ?"); args.append(c)
    if "capabilities" in fields:
        caps = [c for c in fields["capabilities"] if c in CAPABILITIES]
        if n["kind"] == "local" and "docker-host" in caps:
            # The local node is not a sandbox (docs/nodes.md §12): jobs here
            # run beside /config and the dashboard credential, and a docker
            # socket is not something this container mounts by default.
            return {"error": "the local node cannot be a docker host"}
        if own_machine(n) and "docker-host" in caps:
            # Nor the controller's own machine, installed bare metal:
            # its job account stays out of the docker group, since docker is
            # root there and root holds the controller's state. Its containers
            # are the root agent's, which this capability has no say in.
            return {"error": "this machine is the controller's own: its containers run through its root agent, "
                             "and the wall keeps docker from the node's accounts"}
        sets.append("capabilities = ?"); args.append(json.dumps(caps))
    if "labels" in fields and isinstance(fields["labels"], dict):
        clean = {str(k)[:40]: str(v)[:120]
                 for k, v in list(fields["labels"].items())[:24]}
        sets.append("labels = ?"); args.append(json.dumps(clean))
    if "check_versions" in fields:
        # Its own version check's cadence: the Library's answers for
        # this node, asked daily, weekly (the default), monthly or never.
        v = str(fields["check_versions"] or "")
        if v not in ("daily", "weekly", "monthly", "off"):
            return {"error": "a node's version check is daily, weekly, monthly or off"}
        cfg = dict(n.get("config") or {})
        if v == "weekly":
            cfg.pop("check_versions", None)
        else:
            cfg["check_versions"] = v
        sets.append("config = ?"); args.append(json.dumps(cfg))
    if "host_only" in fields:
        on = fields["host_only"] is True
        if on:
            import wssync
            held = wssync.bound_projects(node_id)
            if held:
                return {"error": f"{', '.join(held)} {'lists' if len(held) == 1 else 'list'} this node "
                                 "among its nodes: take it out of their settings first, so no code "
                                 "or session is left on a node that is to host containers only"}
        if not on and ((n.get("config") or {}).get("tunnel") or {}).get("kind") == "public":
            # Enrolled through a public hostname, it is a public box by
            # construction: off, its next hello would hand it the bb
            # bundle, session tokens and FTP.
            return {"error": f"{n['name']} reaches this controller through a public hostname, so it "
                             "hosts containers only; enroll it again on the LAN or a VPN to run sessions"}
        cfg = dict(n.get("config") or {}, host_only=True)
        if not on:
            cfg.pop("host_only", None)
        sets.append("config = ?"); args.append(json.dumps(cfg))
        _synced["at"] = 0.0
    if not sets:
        return {"error": "nothing to change"}
    args.append(node_id)
    _exec(f"UPDATE nodes SET {', '.join(sets)} WHERE id = ?", args)
    _touch(node_id, principal, "node-update", fields)
    return {"ok": True}


def node_storage_measure(principal, node_id):
    """The Storage page's Measure now: a job the agent answers by
    walking its disks at once rather than at the next hour, then a hello
    with the result."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if n.get("kind") != "agent":
        return {"error": "only an agent node measures its disks"}
    why = _reachable(n, lock=False)
    if why:
        return {"error": why}
    r = job_add(principal, {"node": node_id}, "storage", {"timeout": 900})
    if r.get("ok"):
        audit(principal, "node-storage", node_id, {"job": r["job"]})
    return r


def node_avd_remove(principal, node_id, project, uid, name):
    """The Storage page's Remove on a project's phone: a job the
    agent runs, which checks the names again and refuses a phone that is
    running."""
    n = node(node_id)
    if not n or n.get("kind") != "agent":
        return {"error": "only an agent node keeps phones"}
    why = _reachable(n, lock=False)
    if why:
        return {"error": why}
    phones = ((n.get("reported") or {}).get("storage") or {}).get("phones") or []
    ph = next((p for p in phones if p.get("project") == project and p.get("uid") == uid
               and p.get("name") == name), None)
    if not ph:
        return {"error": f"{name} is not one of {project}'s phones on {n['name']} as last measured"}
    if ph.get("running"):
        return {"error": f"{name} is running on {n['name']}: stop it first (aerie emu stop in a {project} session)"}
    r = job_add(principal, {"node": node_id}, "avd-remove",
                {"timeout": 900, "project": project, "uid": uid, "name": name})
    if r.get("ok"):
        audit(principal, "node-avd-remove", node_id, {"job": r["job"], "project": project, "name": name})
    return r


def node_discard(principal, node_id):
    """A row that never enrolled, taken off outright:
    its script was discarded, so there is no history to keep and no
    machine to tell. Only a waiting row; an enrolled node is retired."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if n.get("state") != "pending":
        return {"error": f"{n['name']} has enrolled: Remove retires it, and its history stays"}
    revoke_tokens(node_id)
    _exec("DELETE FROM nodes WHERE id = ?", (node_id,))
    _synced["at"] = 0.0
    audit(principal, "node-discard", node_id, {"name": n.get("name")})
    return {"ok": True}


def node_state(principal, node_id, state):
    """Drain and undrain, plus retire, which is what Remove means: rows
    are history and an id is never reused, so a removed node keeps its row
    and leaves every list (door 1)."""
    # draining is Pause new work on the page: the node's agent dials in and
    # what runs there goes on, and it is handed no new work and no new
    # session until it takes work again. A node could also be disabled,
    # off every picker; the two were one intent under two names, and a
    # node stored as disabled is paused (its migration), as one asked to
    # be is.
    if state == "disabled":
        state = "draining"
    if state not in ("online", "draining", "retired"):
        return {"error": "state is online, draining or retired"}
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if n["kind"] == "local" and state == "retired":
        return {"error": "the local node is this container; it cannot be "
                         "removed, only left with nothing to do"}
    if state == "online" and n["state"] == "pending":
        return {"error": "a pending node comes online by enrolling"}
    _exec("UPDATE nodes SET state = ? WHERE id = ?", (state, node_id))
    if state == "retired":
        # A retired node's agent keeps dialing in until somebody stops the
        # unit; its credential failing closed is what tells it (and the
        # operator) that "removed" meant it (docs/nodes.md §4, rotation
        # and revocation are rows).
        revoke_tokens(node_id)
    _touch(node_id, principal, "node-" + state, {})
    if state == "retired" and was_retired:
        try:
            was_retired(node_id)
        except Exception as e:                                       # noqa: BLE001
            print(f"[nodes] was_retired hook: {type(e).__name__}: {e}", flush=True)
    return {"ok": True}


def node_lock(principal, node_id, lock):
    """Lock a node's system changes to its own console: with the lock on,
    Apply storage, Apply network and a root command are refused here, and
    the machine's mounts, address and root are its administrator's at the
    OS level only. For a node somebody manages by hand, or one whose fstab
    and netplan are not the dashboard's to rewrite. The desired config is
    kept and still shown beside what the node reports; only applying it
    stops. The runner is AerieOS's own footprint and is not covered."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if n["kind"] != "agent":
        return {"error": "only an agent node has a configuration plane to lock"}
    conf = dict(n.get("config") or {})
    if bool(conf.get("lock")) == bool(lock):
        return {"ok": True, "lock": bool(lock)}
    conf["lock"] = bool(lock)
    _exec("UPDATE nodes SET config = ? WHERE id = ?", (json.dumps(conf), node_id))
    _touch(node_id, principal, "node-lock" if lock else "node-unlock", {})
    return {"ok": True, "lock": bool(lock)}


def node_locked(n):
    """The sentence a locked node refuses with, or "" when it is not."""
    if n and (n.get("config") or {}).get("lock"):
        return (f"system changes on {n['name']} are locked to its own console: "
                "its mounts, address and root are managed at the OS level; Unlock "
                "under Advanced on the Nodes page to change that")
    return ""


def _reachable(n, also="", lock=True):
    """Why a verb cannot act on a node's machine now, or "" when it can:
    the lock's sentence first (node_locked), then an agent that is not
    dialing in. `also` ends that second sentence with what the person can
    do instead. `lock=False` is for a verb the lock does not cover, which
    asks only whether the agent is there."""
    why = node_locked(n) if lock else ""
    if why:
        return why
    if not n.get("live"):
        return f"{n['name']} is not answering, so nothing from here reaches the machine{also}"
    return ""


def _queue_system(principal, n, apply, config, timeout, action, detail=None, **spec_extra):
    """Queue a system job on a node and, once it is queued, write the verb's
    audit row: `action` on the node, with the job's id and then `detail`.
    The spec is the one the agent reads (apply, config, timeout, then
    whatever `spec_extra` names). The answer is job_add's own, a refusal
    included, for the verb to hand back or add to."""
    r = job_add(principal, {"node": n["id"]}, "system",
                {"apply": apply, "config": config, "timeout": timeout, **spec_extra})
    if r.get("ok"):
        audit(principal, action, n["id"], {"job": r["job"], **(detail or {})})
    return r


def docker_nodes():
    """The docker-host nodes, for every picker: active ones with somewhere
    to send docker to. An agent node that has never dialed in has no known
    address yet, so it is not offered: a row with no way in would be a row
    that only ever says 'no answer'. Somewhere to send to, note, and not a
    daemon that answers: nothing here asks, and the tab is where a node that
    does not answer says so."""
    # Every node with a way in. Not narrowed by capability any more (a node
    # does everything), so the two exclusions left are the honest ones: a
    # node the manager cannot reach would be a row that only ever says "no
    # answer", and `local` is the controller, whose daemon is whatever socket
    # somebody deliberately mounted (docs/nodes.md §12: containers there run
    # beside /config and the dashboard credential), so it appears only when
    # that was done, which is what docker-host on local means.
    return [n for n in node_list()
            if n["state"] not in ("retired", "pending")
            and (_addr(n) if n["kind"] != "local"
                 else "docker-host" in n["capabilities"])]


def _addr(n):
    """Where docker on this node answers, for whichever kind it is.

    An agent node's address is informational and refreshed by the node
    itself on every dial-in (docs/nodes.md §2: the id is the identity, the
    address is data), so it changes without anything on this side being
    edited.

    A compose action reaches the node as a job on the agent, not through
    this; a row still shows where the node answered from.
    """
    if n["kind"] == "agent":
        addr = (n.get("agent") or {}).get("addr") or ""
        user = (n.get("config") or {}).get("user") or ""
        if addr and user and (n.get("reported") or {}).get("sshd"):
            return f"ssh://{user}@{addr}"
    return ""


# The relay's keys: an HMAC of each node token, worked out from the
# token as the node presents it (authenticate) and kept in this process's
# memory alone, {node id: {token id: key}}. Nothing on disk signs a relay
# request, so a copy of the database or of /config opens no terminal; after a
# restart a node's key is back with its next call, within its 20 seconds.
_relay_keys = {}
_relay_lock = threading.Lock()


def relay_key(bearer):
    """The key a node's relay takes, from its token (the agent's screen_key)."""
    return hmac.new(str(bearer or "").encode(), b"aerieos node relay v1", hashlib.sha256).hexdigest() if bearer else ""


def _relay_learn(node_id, tid, bearer):
    with _relay_lock:
        held = _relay_keys.setdefault(node_id, {})
        held.pop(tid, None)
        held[tid] = relay_key(bearer)
        while len(held) > 4:
            held.pop(next(iter(held)))


def relay_unheard(name):
    """What a relay to a node whose key is not known yet says (screen_key's
    "" for a node not heard from since this start)."""
    return f"{name} has not called in since the controller started: try again in a few seconds"


def screen_key(node_id):
    """The key a relay request to this node (a VM's screen, a terminal, its
    files) is signed with: the key derived from its live token, held in
    memory; "" for a node with none, or not heard from since this start.
    Nothing kept in the database signs one."""
    rows = _rows("SELECT id FROM tokens WHERE node_id = ? AND kind = 'node' AND state = 'live' "
                 "ORDER BY created DESC LIMIT 1", (node_id,))
    if not rows:
        return ""
    with _relay_lock:
        return (_relay_keys.get(node_id) or {}).get(rows[0]["id"], "")


def ssh_addr_of(node_id):
    """The address a node's daemon answers on; '' for local/unknown."""
    n = node(node_id)
    return _addr(n) if n else ""


# ---------------------------------------------------------------------------
# tokens, phase 3. Two kinds, one table (door 8: the kind is data).
#
# An ENROLL token is minted by the operator, bound to a node row created
# pending for it, and burned by the one enrollment it admits. A NODE token is
# what enrollment hands back: the bearer credential every later call carries.
# Only the sha256 of a secret is stored, so the table is worthless to read;
# the secret itself is shown exactly once, at mint, and never again.
#
# Secrets are self-describing (bbe_… enrolls, bbn_… is a node), so the
# server can route a bearer to the right lookup without a second header, and
# a token pasted in the wrong place fails with the right sentence.

TOKEN_PREFIX = {"enroll": "bbe_", "node": "bbn_"}
ENROLL_TTL = 24 * 3600           # a token the operator minted and forgot
                                 # should not admit a machine next month


def _hash(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


# What a token is, in a column of its own (the revoked column
# carried all four as 0, 1, 2 and 3 until migration 0008, and a statement
# written for two of them, revoked = 0, passed over the other two: a pending
# token outlived the enrollment that was to end every token before it).
TOKEN_LIVE, TOKEN_PENDING, TOKEN_RETIRED, TOKEN_REVOKED = "live", "pending", "retired", "revoked"


def _token_mint(kind, node_id, ttl=None, state=TOKEN_LIVE):
    secret = secrets.token_urlsafe(32)
    tid = mint("t")
    now = int(time.time())
    _exec("INSERT INTO tokens (id, kind, node_id, secret_hash, created, "
          "expires, state, uses) VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
          (tid, kind, node_id, _hash(secret), now,
           now + ttl if ttl else None, state))
    return tid, TOKEN_PREFIX[kind] + secret


# A node's token rotated: each hello of an agent that rotates is
# answered with a fresh token, held PENDING until the node first uses it,
# which makes it the node's token and RETIRES the one before. A retired token
# is still taken for GRACE_S, for calls that were already on their way; after
# that, presenting it means a copy of the node's credential is in use
# somewhere (a copied disk, a stolen file), and the node's tokens are revoked
# and the bell says so.
ROTATE_GRACE_S = 180
RETIRED_KEEP_S = 30 * 86400


def rotate_token(node_id):
    """A fresh pending token for an agent that rotates, the bearer it holds.
    A pending one it never used is dropped; retired ones older than a month
    are forgotten."""
    now = int(time.time())
    # One transaction: the pending one dropped and its
    # successor made together, born pending, so no moment holds two pending
    # tokens or a new one that is live before the node has used it.
    with db.transaction():
        _exec("UPDATE tokens SET state = ? WHERE node_id = ? AND kind = 'node' AND state = ?",
              (TOKEN_REVOKED, node_id, TOKEN_PENDING))
        _exec("DELETE FROM tokens WHERE node_id = ? AND kind = 'node' AND state = ? AND created < ?",
              (node_id, TOKEN_RETIRED, now - RETIRED_KEEP_S))
        _tid, bearer = _token_mint("node", node_id, state=TOKEN_PENDING)
    # In the database file before the node is told it: a token handed out
    # and then lost with the log (a controller re-created on a mount that
    # does not keep it, 3 Nov) is a node this side no longer knows.
    db.through()
    return bearer


def _refused(node_id, why):
    """A node's agent turned away, kept on its row so the page says why it
    is quiet: the agent asked every five minutes for two days with
    its token expired while the Nodes page said only quiet. Written at most
    once a minute; its next good hello takes it off."""
    # Read and written under the store's lock, the row read afresh:
    # a hello, a heartbeat or a session report landing between this
    # read and its write was written over, the census with it.
    with _lock:
        n = _node(node_id) if node_id else None
        if not n:
            return
        ag = dict(n.get("agent") or {})
        was = ag.get("refused") if isinstance(ag.get("refused"), dict) else {}
        now = int(time.time())
        if was.get("why") == why and now - int(was.get("at") or 0) < 60:
            return
        ag["refused"] = {"at": now, "why": why, "since": int(was.get("since") or now) if was.get("why") == why else now}
        _exec("UPDATE nodes SET agent = ? WHERE id = ?", (json.dumps(ag), node_id))
    _bump()


# A node offers at most this many of its old tokens in one recovery call.
RECOVER_MOST = 9000
RECOVER_WINDOW_S = 20
_recover_at = {}


def recover_token(node_id, bearers, peer=""):
    """A node this controller no longer knows by its newest token, taken
    back by an older one it still holds (a controller
    restored from a backup re-adopts every node still there): the node's
    tokens of the last month offered newest first, the first this record
    knows and has not retired decides. One live or pending is the node's own: a fresh
    token answers, minted as a hello's rotation is. One it holds retired is
    passed over, since a newer one may follow; one revoked ends the
    search with nothing, never the alarm a stolen copy raises, since a node
    offering its own past is not a copy. The tokens
    themselves are offered, never their hashes, which the record keeps and a
    backup's reader would hold.

    An agent offers its month (up to 9000) a few hundred a call, back to
    back, so the limit is on how many one address offers for one node in
    twenty seconds, not on calls (the second call of a sweep was
    always refused, and a node never reached past its newest 200). Kept per
    address, so a stranger naming a node cannot use up the node's own, and
    only for a node this record has. The bearer, or None."""
    if not (isinstance(node_id, str) and re.fullmatch(r"n_[0-9a-f]{8,32}", node_id)) or not isinstance(bearers, list):
        return None
    n = node(node_id)
    if not n or n.get("kind") != "agent" or n.get("state") == "retired":
        return None
    now = time.monotonic()
    for k in [k for k, (at, _c) in _recover_at.items() if now - at >= RECOVER_WINDOW_S]:
        _recover_at.pop(k, None)
    key = (node_id, str(peer or ""))
    at, used = _recover_at.get(key, (now, 0))
    offered = bearers[:RECOVER_MOST]
    if used + len(offered) > RECOVER_MOST:
        return None
    _recover_at[key] = (at, used + len(offered))
    pre = TOKEN_PREFIX["node"]
    for b in offered:
        if not isinstance(b, str) or not b.startswith(pre):
            continue
        # What the row says and the check made on it, as one.
        with db.transaction():
            rows = _rows("SELECT * FROM tokens WHERE secret_hash = ? AND kind = 'node'", (_hash(b[len(pre):]),))
            if not rows:
                continue
            t = rows[0]
            if t["node_id"] != node_id or t["state"] == TOKEN_REVOKED:
                return None
            # A retired one is passed over: the node holds a newer one this
            # record may know further down its list (a token a move's new
            # home handed out sat ahead of the one this record still held live).
            if t["state"] == TOKEN_RETIRED:
                continue
            if authenticate(b).get("error"):
                return None
        print(f"dashboard: node {node_id} came back by a token from before its newest (a restored record); a fresh one handed over", flush=True)
        return rotate_token(node_id)
    return None


def refused_unknown(node_id):
    """A hello whose token this controller has no record of, from an agent
    that says which node it is: its credential went with a /config
    restored from before its last hellos, and it is turned away every five
    minutes with nothing on its row to say so. Kept on the row only when the
    node is quiet anyway (no good hello in ten minutes), so a stranger
    naming a live node cannot paint it refused."""
    n = node(node_id) if isinstance(node_id, str) and re.fullmatch(r"n_[0-9a-f]{8,32}", node_id) else None
    if not n or n.get("kind") != "agent" or n.get("state") == "retired":
        return
    if time.time() - int((n.get("agent") or {}).get("last_seen") or 0) < 600:
        return
    _refused(node_id, "this controller has no record of its credential (its state went back to before the agent's last hellos)")


def _token_reused(t):
    """A retired token presented after its grace: every token of the node
    revoked, and the bell told, with when and from where."""
    nid = t["node_id"]
    # Every one, live, pending and retired: a pending token the copy was
    # handed must not come alive later.
    _exec("UPDATE tokens SET state = ? WHERE node_id = ? AND kind = 'node'", (TOKEN_REVOKED, nid))
    # Read and written under the store's lock, the row read afresh:
    # a hello, a heartbeat or a session report landing between this
    # read and its write was written over, the census with it.
    with _lock:
        n = _node(nid)
        if n:
            ag = dict(n.get("agent") or {})
            ag["token_reuse"] = {"at": int(time.time()), "token": t["id"]}
            _exec("UPDATE nodes SET agent = ? WHERE id = ?", (json.dumps(ag), nid))
        _bump()
    print(f"dashboard: node {nid} presented a retired token after its grace; its tokens are revoked "
          "(a machine restored from a snapshot or a backup, or a copy of its credential in use somewhere)", flush=True)


def authenticate(bearer):
    """A bearer credential to a principal, or the reason it is not one.

    Returns {"principal": "node:<id>", "node": <id>, "kind": ..} or
    {"error": ..}. Enroll tokens authenticate only the enrollment itself
    (and the agent download that precedes it); a node token authenticates
    the node it was issued to, for as long as neither it nor the node has
    been revoked. Fail-closed on every doubt: a token that cannot be found
    and one that was revoked read the same from outside, on purpose.
    """
    bearer = (bearer or "").strip()
    kind = next((k for k, p in TOKEN_PREFIX.items() if bearer.startswith(p)),
                None)
    if not kind:
        return {"error": "not an AerieOS token"}
    # The row read and whatever its state then makes of it, as one
    # transaction: each statement was its own commit, so two
    # of an agent's calls carrying its new token at once each read it pending
    # and each retired the live one, the second catching the first's
    # (mended afterwards by handing a live token its life back).
    with db.transaction():
        t = _token_checked(kind, bearer[len(TOKEN_PREFIX[kind]):])
    if t.get("error"):
        return t
    # The node's own state after it, outside the transaction: a lockdown
    # that has run out retires the node, which reaches past this table.
    n = node(t["node_id"])
    if n and kind == "node" and lockdown_over(n):
        node_state(f"node:{n['id']}", n["id"], "retired")
        n = node(n["id"])
    if not n or n["state"] == "retired":
        return {"error": "credential revoked"}
    if kind == "node":
        _relay_learn(n["id"], t["id"], bearer)
    return {"principal": f"node:{n['id']}", "node": n["id"], "kind": kind,
            "token": t["id"]}


def _token_checked(kind, secret):
    """The token's row once its state has been moved by this use, or
    {"error"}: called inside one transaction."""
    rows = _rows("SELECT * FROM tokens WHERE secret_hash = ? AND kind = ?",
                 (_hash(secret), kind))
    if not rows:
        return {"error": "unknown token"}
    t = rows[0]
    if kind == "node" and t["state"] == TOKEN_PENDING:
        # Its first use: this token is the node's now, and
        # the one before retires with its grace. The one coming live comes
        # live with no expiry: only an enroll token's time and a retired
        # one's grace carry one.
        _exec("UPDATE tokens SET state = ?, expires = ? WHERE node_id = ? AND kind = 'node' AND state = ? AND id != ?",
              (TOKEN_RETIRED, int(time.time()) + ROTATE_GRACE_S, t["node_id"], TOKEN_LIVE, t["id"]))
        _exec("UPDATE tokens SET state = ?, expires = NULL WHERE id = ?", (TOKEN_LIVE, t["id"]))
        t = dict(t, state=TOKEN_LIVE, expires=None)
    elif kind == "node" and t["state"] == TOKEN_RETIRED:
        if not (t["expires"] and t["expires"] >= time.time()):
            _token_reused(t)
            _refused(t["node_id"], "credential revoked")
            return {"error": "credential revoked"}
        t = dict(t, state=TOKEN_LIVE, expires=None)
    if t["state"] != TOKEN_LIVE:
        if kind == "node":
            _refused(t["node_id"], "credential revoked")
        return {"error": "credential revoked" if kind == "node"
                else "enrollment token already used"}
    if t["expires"] and t["expires"] < time.time():
        return {"error": "token expired"}
    return t


def revoke_tokens(node_id, kinds=("node", "enroll")):
    """Every token of those kinds the node has, whatever its state: one
    still pending or retired inside its grace goes too."""
    _exec("UPDATE tokens SET state = 'revoked' WHERE node_id = ? AND state != 'revoked' "
          f"AND kind IN ({', '.join('?' * len(kinds))})",
          (node_id, *kinds))


# ---------------------------------------------------------------------------
# enrollment

def own_machine(n):
    """Whether a node is the machine the controller itself runs on, a
    controller installed bare metal enrolling itself: an ordinary
    agent row in every other way, and marked as this machine."""
    return bool(n) and n.get("kind") == "agent" and bool((n.get("config") or {}).get("own"))


def only_this_machine():
    """Whether the controller's nodes are nothing but its own built-in row and
    the machine it runs on, as a fresh install's are: what a landing move would
    replace nothing of."""
    return all(n["kind"] == LOCAL or own_machine(n) for n in node_list())


def enroll_mint(principal, name, capabilities=None, user="bb", tunnel=None, host_only=False, nginx=False, door=None,
                existing=None, own=False, system=""):
    """Add node, agent kind: a pending row and the one token that fills it.
    With `existing`, no row: a node already here gets a new enroll
    token, its config brought to the answers, and the row's id and state
    kept, so the script can be run again on that same machine (the
    agent's machine fingerprint, which enroll holds it to).

    The row exists BEFORE the machine does, which is the operator's view of
    "waiting for enrollment" (a line on the tab with the command to paste),
    and it is where the token's scope lives: the capabilities the controller
    intended are on the row, so enrollment adds nothing the operator did not
    ask for. The id is minted now and kept; a token that expires unused
    leaves a pending row the tab offers to remove, never a reused id.

    With `own`, the row is the controller's own machine, installed
    bare metal: builds and sessions, its containers run by the root agent
    (its job account is out of the docker group), and each session in a
    network of its own from its first hello, since the wall a session there
    meets needs one.
    """
    name = (name or "").strip()[:60] or "node"
    # A new row's name is held to what a rename takes (node_update): it is
    # written into the enroll script, a metrics label and every picker.
    if not existing and not names.PROJECT_NAME.fullmatch(name):
        return {"error": NODE_NAME_SAID}
    caps = [c for c in (capabilities or CAPABILITIES) if c in CAPABILITIES]
    if own and not existing:
        mine = next((o for o in node_list() if own_machine(o) and o.get("state") != "retired"), None)
        # Its row still waiting is an enrollment that did not finish (the
        # controller restarting under the machine's first boot): the row
        # is given a new token, where every later try of that boot was
        # refused and the machine never became a node until a person ran
        # the script from its row.
        if mine and mine.get("state") == "pending":
            existing = mine["id"]
        elif mine:
            return {"error": "this controller's own machine is a node already: Enroll script on its row runs it again"}
        else:
            caps, host_only, nginx, tunnel, door = ["package-build"], False, False, None, None
    user = re.sub(r"[^a-z0-9_-]", "", (user or "bb").lower())[:32] or "bb"
    if existing:
        n = node(existing)
        if not n or n.get("kind") != "agent" or n.get("state") == "retired":
            return {"error": "no such node to enroll again"}
        cfg = dict(n.get("config") or {})
        cfg["user"] = user
        for key, val in (("tunnel", tunnel), ("host_only", True if host_only else None),
                         ("nginx", True if nginx else None), ("door", door), ("system", system or None)):
            if val:
                cfg[key] = val
            else:
                cfg.pop(key, None)
        _exec("UPDATE nodes SET config = ? WHERE id = ?", (json.dumps(cfg), existing))
        revoke_tokens(existing, ("enroll",))
        tid, secret = _token_mint("enroll", existing, ENROLL_TTL)
        _touch(existing, principal, "node-enroll-mint", {"token": tid, "again": True})
        return {"ok": True, "id": existing, "token": secret, "again": True,
                "expires": int(time.time()) + ENROLL_TTL}
    # One name, one node: a second script made with
    # a name that is already a row's, waiting or enrolled, is refused rather
    # than a second row. A waiting row gets its script again from Enroll
    # script on the row, or is discarded.
    taken = next((o for o in node_list() if o.get("state") != "retired"
                  and str(o.get("name") or "").lower() == name.lower()), None)
    if taken:
        return {"error": f"there is already a node called {name}"
                         + (": Enroll script on its row makes it a new script, or Discard takes the waiting row off"
                            if taken.get("state") == "pending" else ": pick another name, or Enroll script on its row")}
    nid = mint("n")
    _insert_node({
        "id": nid, "name": name, "kind": "agent",
        "pool": "default", "created": int(time.time()), "state": "pending",
        "concurrency": 1, "ssh_addr": "",
        "capabilities": caps, "services": {},
        "labels": {"disposable": "true"},
        "agent": {}, "reported": {}, "routing": {},
        # The node's address in a tunnel, from the config the script
        # carries: what the controller refuses all but the agent's
        # own API from, before the node has said anything itself.
        "config": {"user": user, **({"tunnel": tunnel} if tunnel else {}),
                   # Its projects as a synced copy, the one way a node
                   # holds them: no node mounts the controller's disk.
                   "workspace": "sync",
                   # Hosting only from its first hello (a cloud box enrolled
                   # to run containers): no code, sessions or bb, ever.
                   **({"host_only": True} if host_only else {}),
                   # nginx put on it once it has enrolled (ON_ENROLL).
                   **({"nginx": True} if nginx else {}),
                   # The door in for SSH the script sets up: its kind
                   # and name, so the row knows before the machine reports.
                   **({"door": door} if door else {}),
                   # The system its script was built for: what a
                   # script made again for the row is built for too.
                   **({"system": system} if system else {}),
                   # The controller's own machine.
                   **({"own": True, "session_net": True} if own else {})},
    })
    tid, secret = _token_mint("enroll", nid, ENROLL_TTL)
    _touch(nid, principal, "node-enroll-mint", {"token": tid, "caps": caps})
    return {"ok": True, "id": nid, "token": secret,
            "expires": int(time.time()) + ENROLL_TTL}


def system_of(n):
    """The system a node's script is built for: the one recorded on
    its row at mint, else the one its census names, else the default."""
    import systems
    cfg = n.get("config") or {}
    if systems.get(cfg.get("system") or ""):
        return cfg["system"]
    return systems.of_os((n.get("reported") or {}).get("os")) or systems.DEFAULT


def row_answers(n, origin=""):
    """Enroll node's questions as the row answers them: what an
    enrolled node's Enroll script builds from, with no dialog. The
    controller's address is the browser's own, as the dialog fills it,
    unless the node reaches a public hostname, which the row names; the
    secrets are the node's (enrollscript.check with again)."""
    cfg = n.get("config") or {}
    t = cfg.get("tunnel") if isinstance(cfg.get("tunnel"), dict) else {}
    reach = "public" if t.get("kind") == "public" else "lan"
    door = cfg.get("door") if isinstance(cfg.get("door"), dict) and cfg["door"].get("kind") == "cloudflared" else {}
    return {"node": n["id"], "name": n.get("name") or "", "script": True,
            "user": cfg.get("user") or "bb", "system": system_of(n),
            "sessions": not cfg.get("host_only"), "host_only": bool(cfg.get("host_only")),
            "nginx": bool(cfg.get("nginx")), "reach": reach,
            "controller": f"https://{t['host']}" if reach == "public" and t.get("host") else origin,
            "door": str(door.get("kind") or ""), "door_host": str(door.get("host") or "")}


def enroll_script(principal, req):
    """Enroll node's questions answered, as one script to download
    (enrollscript.py): checked before anything is minted, so a config that
    cannot be used leaves no pending row; then the row and its token, and
    the provisioner with the answers inside. Nothing of it is kept here."""
    ho = req.get("host_only") is True
    # Again, for a node that is here: the row's answers where the
    # request leaves them out, its secrets never (the node keeps them),
    # and the script bound to the machine the node reported.
    again = node(field(req, "node")) if field(req, "node") else None
    if field(req, "node") and not again:
        return {"error": "no such node to enroll again"}
    # Again for a machine only once there is one: a pending node never ran
    # its script, so the new one is a first enrollment under the same row,
    # its secrets asked for and carried, and its words those of a first
    # (it said "run it again on the same machine", "no secret").
    enrolled = bool(again) and again.get("state") != "pending"
    # The row's own answers: Enroll script on an enrolled node's row
    # sends `as_row` and the address the browser reached the controller by,
    # and the script is built from what the row was enrolled with, the
    # Features section's Enroll again being where an answer is changed.
    if enrolled and req.get("as_row") is True:
        req = row_answers(again, str(req.get("controller") or ""))
        ho = req["host_only"]
    import systems
    if enrolled and not req.get("system"):
        req = req | {"system": system_of(again)}
    ans = enrollscript.check(req | ({"sessions": False} if ho else {}), again=enrolled)
    if ans.get("error"):
        return ans
    # On the LAN the node dials this controller's own
    # port: named as https with the pin of its key where that port answers
    # a handshake under it at the address given. A public
    # hostname is the name's certificate, by the system's authorities.
    if ans["reach"] != "public":
        url, pin = tls_reach(ans["controller"])
        ans = ans | {"controller": url, "controller_pin": pin}
    prov = HERE.parent.parent / "nodes" / "provision-linux.sh"
    if not prov.is_file():
        return {"error": "this controller ships no provisioner"}
    user = re.sub(r"[^a-z0-9_-]", "", (field(req, "user") or "bb").lower())[:32] or "bb"
    tunnel = {"kind": "public", "host": ans["tunnel_host"]} if ans["reach"] == "public" else None
    # Through a public hostname the node is hosting only, whatever was
    # ticked (enrollscript.check): the session ports cannot be reached back.
    ho = ho or ans["reach"] == "public"
    m = enroll_mint(principal, field(req, "name"), req.get("capabilities"), user, tunnel=tunnel, host_only=ho,
                    nginx=req.get("nginx") is True,
                    door={"kind": ans["door"], "host": ans.get("door_host", "")} if ans.get("door") else None,
                    existing=again["id"] if again else None, system=ans["system"])
    _synced["at"] = 0.0
    if m.get("error"):
        return m
    name = node(m["id"])["name"]
    u = urllib.parse.urlparse(ans["controller"])
    port = u.port or (443 if u.scheme == "https" else 80)
    machine = ((again or {}).get("reported") or {}).get("machine") or ""
    # Its stores as it reports them: a script run again had handed
    # the provisioner nothing, and the node came back on the defaults.
    stores = {role: s.get("path") for role, s in (((again or {}).get("reported") or {}).get("stores") or {}).items()
              if isinstance(s, dict) and s.get("path")} if enrolled else {}
    fam = systems.family_file(ans.get("system") or systems.DEFAULT)
    return m | {"script": enrollscript.build(ans, name=name, user=user, token=m["token"],
                                              expires=m["expires"], provisioner=prov.read_bytes(),
                                              family=fam.read_bytes() if fam and fam.is_file() else b"",
                                              again=enrolled, machine=machine, stores=stores,
                                              agent=agent_carried()),
                "filename": enrollscript.filename(name, m["id"]), "reach": ans["reach"],
                "home": enrollscript.home_rules(ans, port)}


# What runs once a node has enrolled, each handed its id (the nginx tab's
# deploy for a node the Enroll dialog ticked it on): filled by the
# server, run after the row is online, each on its own so one's failure
# never costs the enrollment.
ON_ENROLL = []


def enroll(auth, census, addr, version="", digest="", user=""):
    """The one call an enroll token admits: burn it, issue the node token,
    bring the row online. `auth` is authenticate()'s answer for the token."""
    nid = auth["node"]
    n = node(nid)
    if not n or n["state"] == "retired":
        return {"error": "this node is not waiting for enrollment"}
    # A node enrolling again is held to the machine it enrolled
    # from: the fingerprint its census reports against the one on the row.
    # Said before the token is burned, so the right machine can still use it.
    had = (n.get("reported") or {}).get("machine") or ""
    got = str((census or {}).get("machine") or "") if isinstance(census, dict) else ""
    if n["state"] != "pending" and had and got and had != got:
        return {"error": f"this script was made for {n['name']}, which is another machine: "
                         "make a script for this one on the Nodes page (Enroll node)"}
    # Burned in one statement, so two enrolments racing on one token (a
    # provisioner's retry) cannot both pass and mint two node tokens.
    cur = _exec("UPDATE tokens SET state = 'revoked', uses = uses + 1 WHERE id = ? AND state = 'live'",
                (auth["token"],))
    if cur.rowcount != 1:
        return {"error": "this enrollment token was already used"}
    # Every earlier token goes with the enrollment: the node token the
    # last agent held, so a script run again leaves one agent, not two.
    revoke_tokens(nid, ("enroll", "node"))
    tid, secret = _token_mint("node", nid)
    cfg = n.get("config") or {}
    if user:
        cfg["user"] = re.sub(r"[^a-z0-9_-]", "", user.lower())[:32] or "bb"
    rep = _census(census)
    _exec("UPDATE nodes SET state = 'online', agent = ?, reported = ?, "
          "config = ?, os = ?, arch = ? WHERE id = ?",
          (json.dumps({"token_id": tid, "version": str(version)[:40],
                       "digest": str(digest)[:80], "addr": addr,
                       "last_seen": int(time.time())}),
           json.dumps(rep), json.dumps(cfg), rep["system"], rep["arch"], nid))
    _touch(nid, auth["principal"], "node-enroll", {"addr": addr})
    for fn in ON_ENROLL:
        try:
            fn(nid)
        except Exception as e:  # noqa: BLE001 (said, never the enrollment's failure)
            print(f"[nodes] after enrolling {nid}: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
    # The node's first token on the disk before the node holds it:
    # lost with the log, the machine is enrolled as far as it knows and
    # unknown here, with no older token to come back by.
    db.through()
    return {"ok": True, "node_id": nid, "token": secret,
            "name": n["name"], "capabilities": n["capabilities"],
            "user": cfg.get("user", "bb"), "poll": POLL_S}


# ---------------------------------------------------------------------------
# the channel: hello, and the long-poll that carries the heartbeat
#
# Long-poll only (docs/nodes.md §4): the agent POSTs `work` with
# its current sample and the request is held until there is a job for it or
# the poll window closes, so one request per node per POLL_S is the whole
# cost of liveness, metrics and job pickup together. The design wrote the
# poll as a GET; a heartbeat is a body, and a GET with a body is not a thing,
# so the verb is POST and the doc was corrected to say so.


def agent_window(version):
    """The compatibility window a version string promises: "0.4" of
    "0.4.27", and "1" of "1.3.812". Before 1.0 the window is the minor;
    from 1.0 it is the major, so no 1.x release ends a node's sessions:
    within a major a node's agent updates itself while it is idle, and only
    the next major may break the protocol.

    Empty for anything that is not WINDOW.BUILD (a node that has not said
    hello yet, or the suite's stub, which says "harness"). Empty means
    "cannot say", and every caller reads it that way rather than guessing.
    """
    m = re.match(r"^(\d+)\.(\d+)\.", str(version or ""))
    if not m:
        return ""
    return m.group(1) if int(m.group(1)) >= 1 else f"{m.group(1)}.{m.group(2)}"


def window_moves(version):
    """The parts of a version whose bump moves the window from `version`
    on: the minor and the major before 1.0, the major alone from it."""
    m = re.match(r"^(\d+)\.", str(version or ""))
    return ("major",) if m and int(m.group(1)) >= 1 else ("minor", "major")


def agent_order(version):
    """(major, minor, BUILD) of a WINDOW.BUILD version, to say which of two
    is newer; None for anything else, which is never read as either."""
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", str(version or ""))
    return tuple(int(x) for x in m.groups()) if m else None


def agent_newer(n):
    """"window" where this node's agent is from a newer window than the
    one this controller ships, "build" where it is a newer build in the
    same one, "" otherwise: a controller gone back to an older image (a
    backup restored under one), its nodes still on the agents the newer one
    sent them. A node that pinned a release key refuses the older agent
    this controller ships (its release.may_install), so sending it is a
    failed job and nothing more."""
    mine = agent_order((n.get("agent") or {}).get("version"))
    ours = agent_order(agent_file()["version"])
    if not mine or not ours or mine <= ours:
        return ""
    return "build" if agent_window((n.get("agent") or {}).get("version")) == agent_window(agent_file()["version"]) else "window"
# Held below the 30s most proxies allow. Settable only so the suite can stop
# waiting on it: an agent does its housekeeping (reporting a session that
# appeared) once per turn of this loop, so a test
# that watches for any of it waits a poll window per thing it watches, and
# three of them were the slowest intervals in the suite. Nothing else sets it.
POLL_S = int(os.environ.get("AERIE_NODE_POLL") or 25)
# What a held poll waits on: a lock of its own, not the
# store's. It was a condition on the store's one lock, so each poll scanned
# the queue holding it, and every wake had every node's poll scan in turn
# while each status read and audit row waited behind them. A wake is
# counted (_wake_gen), so one that lands while a poll is scanning is not
# missed when it goes back to waiting; _notify is how anything wakes them.
_wake = threading.Condition(threading.Lock())
_wake_gen = [0]
# One scan at a time per node (an agent that restarted can leave its last
# poll held beside its new one): two would each count a free slot.
_scanning = {}
_scanning_lock = threading.Lock()


def _notify():
    """Wake every held poll: something they wait for may have moved."""
    with _wake:
        _wake_gen[0] += 1
        _wake.notify_all()


def _await_wake(gen, seconds):
    """Wait up to `seconds` for a wake past the one numbered `gen` (read
    before the look that found nothing). A job's end wakes (job_result),
    so whoever waits on one hears it when it lands."""
    if seconds <= 0:
        return
    with _wake:
        if _wake_gen[0] == gen:
            _wake.wait(seconds)


def _wake_now():
    with _wake:
        return _wake_gen[0]


# How long a waiter looks again with no wake: an end that wakes nobody (a job
# marked lost by a hello) is heard by then.
WAIT_LOOK_S = 1.0


def _scan_lock(node_id):
    with _scanning_lock:
        return _scanning.setdefault(node_id, threading.Lock())

# The last hour of samples per node, for its charts (docs/
# nodes.md §9), and of each running container's on an agent node, sampled
# once a minute by the agent: memory only, and lost on restart, which is the
# honest scope: the row keeps the current sample in the DB, and history
# longer than an hour is /metrics plus whatever the operator points at it.
# Kept by time rather than by count, since the poll's interval is a setting.
_samples = {}
_ctr_samples = {}
SAMPLES_KEEP_S = 3600
SAMPLES_CAP = 600


def _mb(v):
    """A megabyte count from the agent, or None: a store that is not there
    reports null, and null is kept apart from zero all the way to the row."""
    if v is None:
        return None
    try:
        return max(0, int(v))
    except (TypeError, ValueError, OverflowError):
        # OverflowError: json.loads takes Infinity, and int of it raises.
        # A number no disk has is no number.
        return 0



USB_ID_RE = re.compile(r"0x[0-9a-f]{4}")
PCI_ADDR_RE = re.compile(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]")


def _vm_usb(rows):
    """The USB devices a VM holds as its node names them: vendor,
    product, serial, port and name, whitelisted field by field."""
    out = []
    for r in (rows or [])[:8] if isinstance(rows, list) else []:
        if not isinstance(r, dict) or not (USB_ID_RE.fullmatch(str(r.get("vendor"))) and USB_ID_RE.fullmatch(str(r.get("product")))):
            continue
        out.append({"vendor": r["vendor"], "product": r["product"],
                    "serial": re.sub(r"[^\w.:+/-]", "", str(r.get("serial") or ""))[:64],
                    "port": str(r.get("port") or "") if re.fullmatch(r"\d{1,3}-[\d.]{1,20}", str(r.get("port") or "")) else "",
                    "name": re.sub(r"[^\w .,:()+/-]", "", str(r.get("name") or ""))[:80]})
    return out

def _vm_hw(hw):
    """A VM's hardware as its node reported it, kept to its shapes."""
    hw = hw if isinstance(hw, dict) else {}
    net = str(hw.get("net") or "")
    kind, _, name = net.partition(":")
    # The network as the node read it: its space's, the LAN, a
    # bridge or a libvirt network by name; anything else its space's.
    ok = net == "lan" or (kind in ("br", "net") and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,31}", name)
                          and not name.startswith("bbvm-"))
    out = {"cpuset": [int(c) for c in (hw.get("cpuset") or [])[:512] if isinstance(c, int)],
           "net": net if ok else "project"}
    if hw.get("model") in ("virtio", "e1000e", "e1000", "rtl8139", "vmxnet3"):
        out["model"] = hw["model"]
    if re.fullmatch(r"([0-9a-f]{2}:){5}[0-9a-f]{2}", str(hw.get("mac") or "").lower()):
        out["mac"] = str(hw["mac"]).lower()
    if isinstance(hw.get("mem_max_mb"), int):
        out["mem_max_mb"] = hw["mem_max_mb"]
    sh = hw.get("share") if isinstance(hw.get("share"), dict) else None
    if sh and str(sh.get("path") or "").startswith("/workspace/"):
        out["share"] = {"path": str(sh["path"])[:300], "tag": re.sub(r"[^a-z0-9_-]", "", str(sh.get("tag") or ""))[:31],
                        "ro": sh.get("ro") is True}
    if isinstance(hw.get("tpm"), bool):
        out["tpm"] = hw["tpm"]
    out["devices"] = [{"type": d.get("type"), **({"addr": str(d.get("addr"))[:12]} if d.get("type") == "pci" else
                                                  {"vendor": str(d.get("vendor"))[:6], "product": str(d.get("product"))[:6]})}
                      for d in (hw.get("devices") or [])[:8] if isinstance(d, dict) and d.get("type") in ("usb", "pci")]
    return out


# An installer ISO's name on a node, as the agent's ISO_RE.
VM_ISO_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,100}\.iso")


# The plain fields of a census: whole numbers, 0 for none and left out
# where int() refuses; and strings cut at 120, left out where the agent
# said nothing. Written first, before the table's rows.
CENSUS_INTS = ("cpu", "mem_mb")
CENSUS_STRINGS = ("os", "docker", "docker_id", "gpu", "hostname", "git")


def _c_machine(c, out):
    # The machine's fingerprint: what a re-enrollment is held to.
    if re.fullmatch(r"[0-9a-f]{32}", str(c.get("machine") or "")):
        out["machine"] = str(c["machine"])


def _c_placement(c, out):
    # The two placement dimensions (door 9), as fields the agent reports.
    out["system"] = re.sub(r"[^a-z0-9]", "", str(c.get("system") or "").lower())[:20]
    out["arch"] = re.sub(r"[^a-zA-Z0-9_]", "", str(c.get("arch") or ""))[:20]


def _c_sshd(c, out):
    out["sshd"] = bool(c.get("sshd"))


def _c_stores(c, out):
    stores = c.get("stores") if isinstance(c.get("stores"), dict) else {}
    out["stores"] = {}
    for role, s in list(stores.items())[:8]:
        if isinstance(s, dict):
            out["stores"][str(role)[:20]] = {
                "path": str(s.get("path") or "")[:200],
                # The marker inside the store (store_id): what says two
                # machines mounting it at different paths, over different
                # transports, are looking at one directory. Dropping it here
                # is how the pair stays invisible, the same way store_dirs
                # was lost before it was whitelisted.
                "id": str(s.get("id") or "")[:64],
                "free_mb": _mb(s.get("free_mb")),
                "total_mb": _mb(s.get("total_mb")),
                # What the store holds, from the census's du (phase 6): the
                # cache's number beside Clear cache. None when not measured.
                "used_mb": _mb(s.get("used_mb")),
                # The node's own directory in the store: linux-x86_64,
                # darwin-arm64.
                "scope": re.sub(r"[^A-Za-z0-9_-]", "", str(s.get("scope") or ""))[:40]}


def _c_tunnel(c, out):
    # The tunnel the node reaches the controller through: its kind,
    # its address there, and whether the interface is up.
    t = c.get("tunnel") if isinstance(c.get("tunnel"), dict) else {}
    if t.get("addr") and re.fullmatch(r"[0-9.]{7,15}", str(t["addr"])):
        out["tunnel"] = {"kind": re.sub(r"[^a-z]", "", str(t.get("kind") or ""))[:20],
                         "addr": str(t["addr"]), "up": bool(t.get("up"))}


# How many rows of a node's store are kept, by each of the fields that list
# them (its folders, each one's version, how it was checked, its receipt): the
# shipped toolchains and the agents are 34, and a catalog's packs come on top.
# Forty of them were kept once, and the forty-first read as installed with no
# version.
STORE_ROWS = 200


def _c_toolchain_versions(c, out):
    # {name: version} from `aerie toolchains versions` on the node: the controller's
    # own generator, run there. Whitelisted like store_dirs, and for the same
    # reason: a value the agent reports and this drops is a value that does
    # not exist.
    pv = c.get("toolchain_versions") if isinstance(c.get("toolchain_versions"), dict) else {}
    out["toolchain_versions"] = {str(k)[:40]: str(v)[:40] for k, v in list(pv.items())[:STORE_ROWS]}


def _c_agents_legacy(c, out):
    # The coding agents an earlier release installed on the node its own
    # way, whose copies a session there still runs: ids alone. Each moves
    # to its pack in the node's store by itself (toolchains.auto_agents).
    got = c.get("agents_legacy") if isinstance(c.get("agents_legacy"), list) else []
    out["agents_legacy"] = [a for a in got[:16] if isinstance(a, str) and re.fullmatch(r"[a-z][a-z0-9]{1,15}", a)]


def _c_tokseal(c, out):
    # The coding agents' sign-ins sealed there: the agent's public
    # half for this boot and each seal's R with what its login said of
    # itself, all public. Hex held to the group's width.
    tk = c.get("tokseal") if isinstance(c.get("tokseal"), dict) else None
    if tk and re.fullmatch(r"[0-9a-f]{1,520}", str(tk.get("E") or "")):
        sealed = {}
        for acct, seals in list((tk.get("sealed") or {}).items())[:500] if isinstance(tk.get("sealed"), dict) else []:
            if not re.fullmatch(r"u_[0-9a-f]{8}", str(acct)) or not isinstance(seals, dict):
                continue
            # Every agent the node seals a sign-in for, named as an agent
            # may be (the node's base.agent_signins): kept to a list of
            # some, the others' seals never reached a terminal's open.
            for ag, v in list(seals.items())[:24]:
                if re.fullmatch(r"[a-z][a-z0-9]{1,15}", str(ag)) and isinstance(v, dict) and re.fullmatch(r"[0-9a-f]{1,520}", str(v.get("R") or "")):
                    sealed.setdefault(acct, {})[ag] = {"R": v["R"], "K": re.sub(r"[^0-9a-f]", "", str(v.get("K") or ""))[:24],
                                                       "email": str(v.get("email") or "")[:120],
                                                       "plan": str(v.get("plan") or "")[:40]}
        # ...and that it has no library to seal with, where it has none.
        out["tokseal"] = {"E": tk["E"], "sealed": sealed, **({"nolib": True} if tk.get("nolib") is True else {})}


def _c_toolchain_verified(c, out):
    # How each was checked when it was installed: the algorithm, or
    # none, and where the publisher said it.
    tv = c.get("toolchain_verified") if isinstance(c.get("toolchain_verified"), dict) else {}
    out["toolchain_verified"] = {str(k)[:40]: {"algo": str(v.get("algo") or "")[:8], "where": str(v.get("where") or "")[:200]}
                                 for k, v in list(tv.items())[:STORE_ROWS] if isinstance(v, dict)
                                 and str(v.get("algo") or "") in ("sha1", "sha256", "sha512", "gpg", "none")}


# The sentence of an entry whose installer keeps the network, as a receipt
# carries it: as long as the format lets one be (packformat.ONLINE_MAX).
RECEIPT_WHY_MAX = 300


def _c_toolchain_receipts(c, out):
    # What each pinned install left behind: the commit it came from,
    # one sha256 over every file that landed, how many and how big, when,
    # and the tree the same commit made there before where it was another;
    # what its steps ran with (cut, open, or online: the entry kept the
    # network), and for online the entry's own sentence, as `why`.
    tr = c.get("toolchain_receipts") if isinstance(c.get("toolchain_receipts"), dict) else {}
    out["toolchain_receipts"] = {}
    for k, v in list(tr.items())[:STORE_ROWS]:
        if not isinstance(v, dict) or not re.fullmatch(r"[0-9a-f]{64}", str(v.get("tree") or "")):
            continue
        with contextlib.suppress(TypeError, ValueError):
            out["toolchain_receipts"][str(k)[:40]] = {
                "commit": re.sub(r"[^0-9a-f]", "", str(v.get("commit") or ""))[:64], "tree": v["tree"],
                "files": max(0, int(v.get("files") or 0)), "bytes": max(0, int(v.get("bytes") or 0)), "at": max(0, int(v.get("at") or 0)),
                "before": v["before"] if re.fullmatch(r"[0-9a-f]{64}", str(v.get("before") or "")) else "",
                "net": v.get("net") if v.get("net") in ("cut", "open", "online") else ""}
            if v.get("net") == "online":
                why = " ".join(v["why"].split()) if isinstance(v.get("why"), str) else ""
                out["toolchain_receipts"][str(k)[:40]]["why"] = "".join(ch for ch in why if ch.isprintable())[:RECEIPT_WHY_MAX]
            # A pack's steps in a view of their own, or as the node's job
            # account where the node walls none: said only where it is one.
            if v.get("wall") in ("walled", "open"):
                out["toolchain_receipts"][str(k)[:40]]["wall"] = v["wall"]


def _c_pack_steps(c, out):
    # Where a pack's install steps run on the node: kept only as the two
    # answers it is, and only from an agent that says.
    ps = c.get("pack_steps")
    if isinstance(ps, dict) and isinstance(ps.get("wall"), bool):
        out["pack_steps"] = {"wall": ps["wall"], "docker": ps.get("docker") is True}


def _c_store_dirs(c, out):
    # Kept only when the agent sent one: a listing that is there and empty
    # is a store with nothing in it, a key that is absent is a node
    # that has not said, and the Installed page reads the two apart.
    sd = c.get("store_dirs") if isinstance(c.get("store_dirs"), dict) else None
    if sd is not None:
        out["store_dirs"] = {k: [str(x)[:60] for x in (sd.get(k) or [])[:STORE_ROWS]]
                             for k in ("top", "android", "incomplete", "roots")}
        # ...and the versions under android's families, kept only
        # when the agent lists them (a node with a toolchain store): the
        # Library reads a version a project pins against this, and a
        # node that cannot say must not read as a store that lacks it.
        if isinstance(sd.get("versions"), dict):
            out["store_dirs"]["versions"] = {
                str(k)[:20]: [str(x)[:60] for x in (v or [])[:64]]
                for k, v in list(sd["versions"].items())[:8] if isinstance(v, list)}


def _c_images(c, out):
    # The android system images in the toolchain store, and the AVDs built on
    # each (roadmap #20). Whitelisted like store_dirs and toolchain_versions,
    # and for the same reason: a field the agent reports and this drops is a
    # field that does not exist. Absent rather than empty when the agent did
    # not send it at all: a node that has not answered is not a node with
    # none, and the tab must not say "nothing installed" on its behalf.
    if isinstance(c.get("images"), list):
        out["images"] = []
        for im in c["images"][:64]:
            if not isinstance(im, dict) \
                    or not str(im.get("id") or "").startswith("system-images;"):
                continue
            out["images"].append({
                "id": re.sub(r"[^A-Za-z0-9;._-]", "", str(im["id"]))[:120],
                "api": str(im.get("api") or "")[:20], "kind": str(im.get("kind") or "")[:40],
                "abi": str(im.get("abi") or "")[:20],
                "avds": [str(a)[:60] for a in (im.get("avds") or [])[:16]]})


def _c_toolchains(c, out):
    tc = c.get("toolchains") if isinstance(c.get("toolchains"), dict) else {}
    out["toolchains"] = {str(k)[:30]: (str(v)[:40] if v else None)
                         for k, v in list(tc.items())[:16]}


def _c_docker_ip(c, out):
    # The address docker binds published ports to by default.
    out["docker_ip"] = str(c.get("docker_ip") or "")[:40]


def _c_docker_gid(c, out):
    # ...and its docker group's id, passed to a compose as AERIE_DOCKER_GID.
    g = c.get("docker_gid")
    out["docker_gid"] = g if isinstance(g, int) and not isinstance(g, bool) and 0 <= g < 2**31 else None


def _c_internet(c, out):
    # ...and whether it reaches the internet; None where the report's
    # answer is not one.
    out["internet"] = c.get("internet") if isinstance(c.get("internet"), bool) else None


def _c_store_ro(c, out):
    # ...and whether its toolchain store is read-only to it.
    out["store_ro"] = c.get("store_ro") is True


def _c_store_noexec(c, out):
    # ...and whether it is mounted noexec, which stops every terminal there.
    out["store_noexec"] = c.get("store_noexec") is True


def _c_features(c, out):
    # The features bb-sandbox installs and removes, each not installed
    # where the report says nothing usable of it.
    fe = c.get("features") if isinstance(c.get("features"), dict) else {}
    vm = fe.get("vmhost") if isinstance(fe.get("vmhost"), dict) else {}
    fw = fe.get("firewall") if isinstance(fe.get("firewall"), dict) else {}
    io = fe.get("iommu") if isinstance(fe.get("iommu"), dict) else {}
    sto = fe.get("storage") if isinstance(fe.get("storage"), dict) else {}
    sh = fe.get("shares") if isinstance(fe.get("shares"), dict) else {}
    out["features"] = {"vmhost": {"installed": vm.get("installed") is True, "kvm": vm.get("kvm") is True,
                                  "libvirt": re.sub(r"[^0-9.]", "", str(vm.get("libvirt") or ""))[:20],
                                  # A kernel built without KVM (openSUSE).
                                  **({"nokvm": "kernel"} if vm.get("nokvm") == "kernel" else {}),
                                  # A stick's boot whose system pool is
                                  # not there yet: libvirtd waits on it.
                                  **({"waits": "pool"} if vm.get("waits") == "pool" else {}),
                                  # A shared folder's virtiofsd, which an
                                  # install from before it did not bring.
                                  **({"virtiofs": vm["virtiofs"] is True} if "virtiofs" in vm else {})},
                       "firewall": {"installed": fw.get("installed") is True},
                       # The IOMMU on the kernel's command line:
                       # put there by AerieOS, and on now, which a restart
                       # and the firmware decide.
                       "iommu": {"installed": io.get("installed") is True, "on": io.get("on") is True},
                       "storage": {k: sto.get(k) is True for k in ("installed", "zfs", "mergerfs", "snapraid", "smart")},
                       "shares": {k: sh.get(k) is True for k in ("installed", "smb", "nfs")},
                       "ups": {k: (fe.get("ups") or {}).get(k) is True for k in ("installed", "nut")} if isinstance(fe.get("ups"), dict) else {},
                       # The NVIDIA card marked for a VM: the
                       # marker, whether vfio-pci holds it now, its ids.
                       "gpuvm": {"installed": (fe.get("gpuvm") or {}).get("installed") is True, "bound": (fe.get("gpuvm") or {}).get("bound") is True,
                                 "cards": int((fe.get("gpuvm") or {}).get("cards") or 0) if str((fe.get("gpuvm") or {}).get("cards") or 0).isdigit() else 0,
                                 "ids": re.sub(r"[^0-9a-f:,]", "", str((fe.get("gpuvm") or {}).get("ids") or ""))[:200]} if isinstance(fe.get("gpuvm"), dict) else {}}


def _c_disks(c, out):
    # The machine's disks, each to its shape: a name, a model,
    # a serial, a size, what each partition holds, SMART's three facts.
    if isinstance(c.get("disks"), list):
        word = lambda v, n: re.sub(r"[^\w .,:/()+-]", "", str(v or ""))[:n]  # noqa: E731
        out["disks"] = []
        for dsk in c["disks"][:32]:
            if not isinstance(dsk, dict) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,32}", str(dsk.get("name") or "")):
                continue
            sm = dsk.get("smart") if isinstance(dsk.get("smart"), dict) else {}
            out["disks"].append({"name": dsk["name"], "model": word(dsk.get("model"), 64), "serial": word(dsk.get("serial"), 64),
                                 "size_mb": int(dsk["size_mb"]) if isinstance(dsk.get("size_mb"), int) else 0,
                                 "ssd": dsk.get("ssd") is True, "tran": word(dsk.get("tran"), 16), "removable": dsk.get("removable") is True,
                                 "by_id": re.sub(r"[^A-Za-z0-9_.:-]", "", str(dsk.get("by_id") or ""))[:120],
                                 "system": dsk.get("system") is True, "mounted": dsk.get("mounted") is True,
                                 "holds": word(dsk.get("holds"), 80),
                                 "parts": [{"name": word(p.get("name"), 32), "size_mb": int(p["size_mb"]) if isinstance(p.get("size_mb"), int) else 0,
                                            "holds": word(p.get("holds"), 80)}
                                           for p in (dsk.get("parts") or [])[:16] if isinstance(p, dict)],
                                 "smart": {k: v for k, v in (("health", sm.get("health") if sm.get("health") in ("ok", "failing") else None),
                                                             ("temp_c", int(sm["temp_c"]) if isinstance(sm.get("temp_c"), int) else None),
                                                             ("hours", int(sm["hours"]) if isinstance(sm.get("hours"), int) else None))
                                           if v is not None}})


def _c_shares(c, out):
    # ...and its shares: a name, a path, SMB's and NFS's halves; and the
    # account their folders are, two ids.
    ids = c.get("share_ids")
    if isinstance(ids, list) and len(ids) == 2 and all(isinstance(i, int) and not isinstance(i, bool) and 0 < i < 4294967295 for i in ids):
        out["share_ids"] = ids
    if isinstance(c.get("shares"), list):
        sw = lambda v, n: re.sub(r"[^\w .,:/()*@+-]", "", str(v or ""))[:n]  # noqa: E731
        out["shares"] = []
        for sh in c["shares"][:64]:
            if not isinstance(sh, dict) or not re.fullmatch(r"(?=.{1,63}$)[A-Za-z0-9][A-Za-z0-9_.-]*(?: [A-Za-z0-9_.-]+)*", str(sh.get("name") or "")):
                continue
            smb = sh.get("smb") if isinstance(sh.get("smb"), dict) else {}
            nfs = sh.get("nfs") if isinstance(sh.get("nfs"), dict) else {}
            out["shares"].append({"name": sh["name"], "path": sw(sh.get("path"), 200),
                                  "smb": {"on": smb.get("on") is True, "guest": smb.get("guest") is True, "ro": smb.get("ro") is True,
                                          "tm": smb.get("tm") is True,
                                          "users": [sw(u, 32) for u in (smb.get("users") or [])[:64] if isinstance(u, str)],
                                          "readers": [sw(u, 32) for u in (smb.get("readers") or [])[:64] if isinstance(u, str)]},
                                  "nfs": {"on": nfs.get("on") is True, "ro": nfs.get("ro") is True,
                                          "clients": [sw(c, 80) for c in (nfs.get("clients") or [])[:64] if isinstance(c, str)]}})


def _c_pools(c, out):
    # ...and its ZFS pools: name, sizes, health, the members
    # by layout, the last scrub and the errors line, each to its shape.
    if isinstance(c.get("pools"), list):
        pw = lambda v, n: re.sub(r"[^\w .,:;/()'@+-]", "", str(v or ""))[:n]  # noqa: E731
        out["pools"] = []
        for pl in c["pools"][:32]:
            if not isinstance(pl, dict) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,30}", str(pl.get("name") or "")):
                continue
            out["pools"].append({"name": pl["name"],
                                 **{k: int(pl[k]) if isinstance(pl.get(k), int) else 0 for k in ("size_mb", "alloc_mb", "free_mb")},
                                 # What its datasets hold and can still take, where the agent says
                                 # (a raidz's parity and a mirror's copies left out).
                                 **{k: int(pl[k]) for k in ("used_mb", "avail_mb") if isinstance(pl.get(k), int) and not isinstance(pl.get(k), bool)},
                                 "health": pw(pl.get("health"), 16), "mount": pw(pl.get("mount"), 120),
                                 "encrypted": pl.get("encrypted") is True, "locked": pl.get("locked") is True,
                                 "scrub": pw(pl.get("scrub"), 160), "errors": pw(pl.get("errors"), 120),
                                 "vdevs": [{"type": pw(v.get("type"), 12), "state": pw(v.get("state"), 12),
                                            "disks": [{"id": pw(d.get("id"), 120), "state": pw(d.get("state"), 12)}
                                                      for d in (v.get("disks") or [])[:64] if isinstance(d, dict)]}
                                           for v in (pl.get("vdevs") or [])[:32] if isinstance(v, dict)]})


def _c_pools_importable(c, out):
    # ...and the pools on its disks another machine made.
    if isinstance(c.get("pools_importable"), list):
        out["pools_importable"] = [{"name": str(x["name"]), "id": str(x.get("id") or "")[:24] if str(x.get("id") or "").isdigit() else "",
                                    "state": re.sub(r"[^\w -]", "", str(x.get("state") or ""))[:16],
                                    "said": re.sub(r"[^\w .,:;/()'@+-]", "", str(x.get("said") or ""))[:200],
                                    # Last used by another system and never exported.
                                    "elsewhere": x.get("elsewhere") is True}
                                   for x in c["pools_importable"][:16]
                                   if isinstance(x, dict) and re.fullmatch(r"[a-z][a-z0-9_-]{0,30}", str(x.get("name") or ""))]


def _c_snapshots(c, out):
    # ...and its snapshots per pool: counts by kind, the newest.
    if isinstance(c.get("snapshots"), dict):
        out["snapshots"] = {}
        for pool, v in list(c["snapshots"].items())[:32]:
            if not re.fullmatch(r"[a-z][a-z0-9_-]{0,30}", str(pool)) or not isinstance(v, dict):
                continue
            kinds = v.get("kinds") if isinstance(v.get("kinds"), dict) else {}
            out["snapshots"][pool] = {"count": int(v["count"]) if isinstance(v.get("count"), int) else 0,
                                      "used_mb": int(v["used_mb"]) if isinstance(v.get("used_mb"), int) else 0,
                                      "kinds": {k: int(kinds[k]) if isinstance(kinds.get(k), int) else 0 for k in ("hourly", "daily", "weekly", "manual")},
                                      "newest": [{"name": str(x["name"]), "at": int(x["at"]) if isinstance(x.get("at"), int) else 0}
                                                 for x in (v.get("newest") or [])[:10]
                                                 if isinstance(x, dict) and re.fullmatch(r"bb-(hourly|daily|weekly|manual)-\d{8}-\d{4}", str(x.get("name") or ""))]}


def _c_array(c, out):
    # ...and its array: the disks by slot with their room,
    # the merged tree, and SnapRAID's last sync, scrub and check.
    if isinstance(c.get("array"), dict):
        ar = c["array"]
        aw = lambda v, n: re.sub(r"[^\w .,:;/()'@%+-]", "", str(v or ""))[:n]  # noqa: E731
        mb = lambda v: int(v) if isinstance(v, int) and not isinstance(v, bool) else 0  # noqa: E731
        rows = lambda key, most: [{"slot": mb(x.get("slot")), "id": aw(x.get("id"), 120), "fs": aw(x.get("fs"), 8),  # noqa: E731
                                   "size_mb": mb(x.get("size_mb")), "used_mb": mb(x.get("used_mb")), "mounted": x.get("mounted") is True}
                                  for x in (ar.get(key) or [])[:most] if isinstance(x, dict) and 1 <= mb(x.get("slot")) <= 99]
        out["array"] = {} if not ar.get("data") else {
            "policy": aw(ar.get("policy"), 8), "mount": aw(ar.get("mount"), 40), "mounted": ar.get("mounted") is True,
            "data": rows("data", 24), "parity": rows("parity", 2),
            **{k: mb(ar.get(k)) for k in ("last_sync", "last_scrub", "last_check")},
            "status": aw(ar.get("status"), 400), "running": aw(ar.get("running"), 16),
            "progress": aw(ar.get("progress"), 40), "adopted": ar.get("adopted") is True,
            "last_move": mb(ar.get("last_move"))}
        # Each share's places, kept only from an agent that sends them.
        if out["array"] and isinstance(ar.get("moves"), list):
            out["array"]["moves"] = [{"share": aw(x.get("share"), 63), **{k: aw(x.get(k), 32) for k in ("land", "from", "to")}}
                                     for x in ar["moves"][:128] if isinstance(x, dict)]
        # The last full parity check, kept only from an agent that has it.
        if out["array"] and isinstance(ar.get("verify"), dict):
            v = ar["verify"]
            out["array"]["verify"] = {k: mb(v.get(k)) for k in ("at", "found", "fixed", "unfixed")} | {
                "ok": v.get("ok") is True, "corrected": v.get("corrected") is True} if v else {}


def _c_console(c, out):
    # ...and whether its console takes a password (AerieOS).
    if isinstance(c.get("console"), dict) and c["console"]:
        out["console"] = {k: c["console"].get(k) is True for k in ("os", "set", "open")}


def _c_adopted(c, out):
    # ...and what it adopted of another NAS: each mount, its
    # filesystem, read-only or not and mounted now, the merged trees, and
    # the parity disk left alone.
    if isinstance(c.get("adopted"), dict) and c["adopted"]:
        ad = c["adopted"]
        aw = lambda v, n: re.sub(r"[^\w .,:;/()'@%+-]", "", str(v or ""))[:n]  # noqa: E731
        out["adopted"] = {
            "from": aw(ad.get("from"), 16), "writable": ad.get("writable") is True,
            # Whether its array is taken over; its presence says the agent has the verb.
            **({"taken": ad.get("taken") is True} if "taken" in ad else {}),
            "at": ad["at"] if isinstance(ad.get("at"), int) and not isinstance(ad.get("at"), bool) else 0,
            "mounts": [{"where": aw(m.get("where"), 120), "fs": aw(m.get("fs"), 8), "ro": m.get("ro") is True, "mounted": m.get("mounted") is True}
                       for m in (ad.get("mounts") or [])[:64] if isinstance(m, dict)],
            "merged": {aw(k, 120): v is True for k, v in list((ad.get("merged") or {}).items())[:4]} if isinstance(ad.get("merged"), dict) else {},
            "parity": [aw(x, 32) for x in (ad.get("parity") or [])[:2]],
            # The folders at the top of its merged tree.
            "folders": [str(x) for x in (ad.get("folders") or [])[:128]
                        if isinstance(x, str) and re.fullmatch(r"(?=.{1,63}$)[A-Za-z0-9][A-Za-z0-9_.-]*(?: [A-Za-z0-9_.-]+)*", x)]}
        # ...and what its Docker and libvirt said ran.
        ap = ad.get("apps") if isinstance(ad.get("apps"), dict) else {}
        if ap:
            dk = ap.get("docker") if isinstance(ap.get("docker"), dict) else {}
            nm = lambda v: re.sub(r"[^A-Za-z0-9 ._-]", "", str(v or ""))[:64]  # noqa: E731
            out["adopted"]["apps"] = {
                "docker": {"autostart": [nm(x) for x in (dk.get("autostart") or [])[:256]],
                           "digests": {nm(k): re.sub(r"[^\w./:@-]", "", str(v or ""))[:200] for k, v in list((dk.get("digests") or {}).items())[:256]}},
                "vms": [{"name": nm(v.get("name")), "autostart": v.get("autostart") is True, "nvram": v.get("nvram") is True}
                        for v in (ap.get("vms") or [])[:64] if isinstance(v, dict)],
                "said": [aw(x, 300) for x in (ap.get("said") or [])[:16]],
                # ...and when it read them, so the page fetches the rows again.
                "at": ap["at"] if isinstance(ap.get("at"), int) and not isinstance(ap.get("at"), bool) else 0}


def _c_timezone(c, out):
    # The machine's time zone, a name under zoneinfo.
    if isinstance(c.get("timezone"), str):
        out["timezone"] = re.sub(r"[^A-Za-z0-9_+./-]", "", c["timezone"])[:64]


def _c_store_backups(c, out):
    # ...and its backups' last runs, each to its shape.
    if isinstance(c.get("store_backups"), list):
        mb = lambda v: int(v) if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0  # noqa: E731
        out["store_backups"] = [{"id": re.sub(r"[^a-z0-9_]", "", str(b.get("id") or ""))[:16], "name": str(b["name"]), "last_at": mb(b.get("last_at")),
                                 "ok": b.get("ok") is True, "error": re.sub(r"[^\w .,:;/()'@%+-]", "", str(b.get("error") or ""))[:200],
                                 "size_mb": mb(b.get("size_mb")), "runs": mb(b.get("runs")), "took_s": mb(b.get("took_s"))}
                                for b in c["store_backups"][:32] if isinstance(b, dict) and re.fullmatch(r"[a-z][a-z0-9-]{0,30}", str(b.get("name") or ""))]


def _c_ext_mounts(c, out):
    # ...and its other disks and shares, each to its shape.
    if isinstance(c.get("ext_mounts"), list):
        out["ext_mounts"] = [{"id": re.sub(r"[^a-z0-9_]", "", str(m.get("id") or ""))[:16], "name": str(m["name"]), "kind": str(m.get("kind") or "")[:4],
                              "mounted": m.get("mounted") is True, "present": m.get("present") is True,
                              "size_mb": int(m["size_mb"]) if isinstance(m.get("size_mb"), int) else 0, "used_mb": int(m["used_mb"]) if isinstance(m.get("used_mb"), int) else 0,
                              "error": re.sub(r"[^\w .,:;/()'@%+-]", "", str(m.get("error") or ""))[:200]}
                             for m in c["ext_mounts"][:32] if isinstance(m, dict) and re.fullmatch(r"[a-z][a-z0-9-]{0,30}", str(m.get("name") or ""))]


def _c_ups(c, out):
    # ...and its UPS and its own packages' updates, each to its shape.
    if isinstance(c.get("ups"), dict) and c["ups"]:
        up = c["ups"]
        num = lambda k: int(up[k]) if isinstance(up.get(k), int) and not isinstance(up.get(k), bool) and 0 <= up[k] <= 10 ** 7 else None  # noqa: E731
        out["ups"] = {"model": re.sub(r"[^\w .,()/+-]", "", str(up.get("model") or ""))[:64], "status": re.sub(r"[^A-Z ]", "", str(up.get("status") or ""))[:32],
                      "words": re.sub(r"[^a-z ,]", "", str(up.get("words") or ""))[:80], "answers": up.get("answers") is True,
                      "charge": num("charge"), "runtime_s": num("runtime_s"), "load": num("load")}


def _c_host_updates(c, out):
    if isinstance(c.get("host_updates"), dict) and c["host_updates"]:
        hu = c["host_updates"]
        out["host_updates"] = {k: (int(hu[k]) if isinstance(hu.get(k), int) and not isinstance(hu.get(k), bool) and hu[k] >= 0 else 0)
                               for k in ("pending", "security", "checked")} | {"reboot": hu.get("reboot") is True}


def _c_spindown(c, out):
    # ...and its disks' spin-down in minutes, 0 for never.
    if isinstance(c.get("spindown"), int) and not isinstance(c.get("spindown"), bool) and c["spindown"] in SPINDOWN_MINUTES:
        out["spindown"] = c["spindown"]


def _c_os_image(c, out):
    # AerieOS on the machine: the image's version and
    # snapshot, the slot this boot came from and the one GRUB boots next.
    if isinstance(c.get("os_image"), dict) and c["os_image"].get("version"):
        o = c["os_image"]
        out["os_image"] = {"version": re.sub(r"[^A-Za-z0-9.+-]", "", str(o.get("version") or ""))[:40],
                     "snapshot": re.sub(r"[^0-9TZ]", "", str(o.get("snapshot") or ""))[:20],
                     "built": re.sub(r"[^0-9TZ:-]", "", str(o.get("built") or ""))[:24],
                     "slot": o.get("slot") if o.get("slot") in ("a", "b") else "",
                     "next": o.get("next") if o.get("next") in ("a", "b") else "",
                     # The version an update wrote to the other slot, where
                     # that slot boots next and a restart finishes it.
                     "next_version": re.sub(r"[^A-Za-z0-9.+-]", "", str(o.get("next_version") or ""))[:40],
                     # On trial, and a fallback said.
                     "trial": o.get("trial") is True,
                     "fell_back": re.sub(r"[^\w .,:;()'-]", "", str(o.get("fell_back") or ""))[:200],
                     # The root read through its dm-verity tree, and a block
                     # of it met since the boot that does not verify.
                     "sealed": o.get("sealed") is True,
                     "damaged": o.get("sealed") is True and o.get("damaged") is True}


def _c_os_kept(c, out):
    # The older versions kept on its boot menu, and whether this boot is one.
    if isinstance(c.get("os_kept"), dict) and (c["os_kept"].get("versions") or c["os_kept"].get("booted")):
        vs = c["os_kept"].get("versions")
        num = lambda v: v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0  # noqa: E731
        out["os_kept"] = {"booted": re.sub(r"[^A-Za-z0-9.+-]", "", str(c["os_kept"].get("booted") or ""))[:60],
                          "versions": [{"version": re.sub(r"[^A-Za-z0-9.+-]", "", str(x.get("version") or ""))[:60], "mb": num(x.get("mb")),
                                        "at": num(x.get("at")), "state": x.get("state") is True}
                                       for x in (vs if isinstance(vs, list) else [])[:16] if isinstance(x, dict) and x.get("version")]}


def _c_os_install(c, out):
    # A boot the ISO's menu asked the installer of: the disks AerieOS may go
    # on, each with what it holds now, for the page on the machine's screen.
    i = c.get("os_install")
    if not isinstance(i, dict) or i.get("asked") is not True:
        return
    num = lambda v: v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0  # noqa: E731
    out["os_install"] = {
        "asked": True, "version": str(i.get("version") or "")[:40], "vmhost": i.get("vmhost") is True,
        "disks": [{"name": d["name"], "size": num(d.get("size")), "model": str(d.get("model") or "")[:40], "tran": str(d.get("tran") or "")[:16],
                   "holds": [{"name": str(h.get("name") or "")[:64], "size": num(h.get("size")),
                              "fstype": str(h.get("fstype") or "")[:32], "label": str(h.get("label") or "")[:64]}
                             for h in (d.get("holds") if isinstance(d.get("holds"), list) else [])[:32] if isinstance(h, dict)]}
                  for d in (i.get("disks") if isinstance(i.get("disks"), list) else [])[:64]
                  if isinstance(d, dict) and re.fullmatch(r"/dev/[A-Za-z0-9/_-]{1,60}", str(d.get("name") or ""))]}


def _c_os_stick(c, out):
    # A stick boot: its system pool, whether docker and the
    # VMs may run yet, what still lives on the stick, what it has written.
    if isinstance(c.get("os_stick"), dict) and c["os_stick"].get("stick") is True:
        s = c["os_stick"]
        kb = lambda v: v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None  # noqa: E731
        out["os_stick"] = {"stick": True, "pool": str(s.get("pool") or "")[:200] if str(s.get("pool") or "").startswith("/") else "",
                           "ready": s.get("ready") is True,
                           "on_stick": [x for x in (s.get("on_stick") or []) if x in ("docker", "containerd", "libvirt", "toolchains", "projects", "secrets")],
                           "written_kb": kb(s.get("written_kb")), "boot_written_kb": kb(s.get("boot_written_kb")),
                           # A folder of the machine's own as the projects folder.
                           "projects": str(s.get("projects") or "")[:300] if str(s.get("projects") or "").startswith("/") else "",
                           "projects_bound": s.get("projects_bound") is True,
                           "projects_home": s.get("projects_home") if s.get("projects_home") in ("folder", "pool", "held") else "",
                           # Pools holding another install's folder, set aside if picked.
                           "others": [str(x)[:200] for x in (s.get("others") or []) if isinstance(x, str) and x.startswith("/")][:16],
                           # The id its system pool is marked with.
                           "install_id": str(s.get("install_id") or "") if re.fullmatch(r"[0-9a-f]{32,64}", str(s.get("install_id") or "")) else "",
                           "other_marks": {str(k)[:200]: str(v) for k, v in list((s.get("other_marks") or {}).items())[:16]
                                           if isinstance(k, str) and k.startswith("/") and re.fullmatch(r"[0-9a-f]{32,64}", str(v))}
                                          if isinstance(s.get("other_marks"), dict) else {},
                           # The stick's own partition: its size and its room, from an agent that says them.
                           **{k: kb(s.get(k)) for k in ("var_total_mb", "var_free_mb") if kb(s.get(k)) is not None}}


def _c_vms_other(c, out):
    # The domains its libvirt has that AerieOS did not make:
    # a name, a state and a size, read-only on the VMs page.
    if isinstance(c.get("vms_other"), list):
        out["vms_other"] = [{"name": str(v["name"]), "state": re.sub(r"[^a-z ]", "", str(v.get("state") or ""))[:20],
                             "vcpus": int(v["vcpus"]) if isinstance(v.get("vcpus"), int) else 0,
                             "mem_mb": int(v["mem_mb"]) if isinstance(v.get("mem_mb"), int) else 0, "autostart": v.get("autostart") is True}
                            for v in c["vms_other"][:64]
                            if isinstance(v, dict) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}", str(v.get("name") or ""))]


def _c_vms(c, out):
    # ...and the VMs it runs, each as libvirt says, with the room their
    # disks have: whitelisted field by field like the rest.
    if isinstance(c.get("vms"), list):
        out["vms"] = []
        for v in c["vms"][:64]:
            if not isinstance(v, dict) or not re.fullmatch(r"bbvm-[a-z0-9][a-z0-9-]{0,62}", str(v.get("name") or "")):
                continue
            ip = str(v.get("ip") or "")
            out["vms"].append({"name": v["name"], "state": re.sub(r"[^a-z ]", "", str(v.get("state") or ""))[:20],
                               "ip": ip if re.fullmatch(r"[0-9.]{7,15}", ip) else "",
                               "vcpus": int(v["vcpus"]) if isinstance(v.get("vcpus"), int) else 0,
                               "mem_mb": int(v["mem_mb"]) if isinstance(v.get("mem_mb"), int) else 0,
                               "snapshots": [str(x)[:41] for x in (v.get("snapshots") or [])[:32]
                                             if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,40}", str(x))],
                               # Its screen, and an installer's ISO in its drive.
                               "screen": v.get("screen") is True,
                               # Its hardware beyond size and whether it starts with
                               # its host, whitelisted field by field.
                               "autostart": v.get("autostart") is True,
                               "hw": _vm_hw(v.get("hw")),
                               # The USB devices it was given from the node's
                               # page, as they were named.
                               "usb": _vm_usb(v.get("usb")),
                               # What its guest agent says: hostname,
                               # OS, kernel, addresses, who is signed in, every
                               # filesystem, whitelisted field by field.
                               **({"guest": _vm_guest(v["guest"])} if isinstance(v.get("guest"), dict) else {}),
                               "iso": str(v.get("iso") or "") if VM_ISO_RE.fullmatch(str(v.get("iso") or "")) else ""})


def _c_vm_pool(c, out):
    vp = c.get("vm_pool") if isinstance(c.get("vm_pool"), dict) else None
    if vp:
        out["vm_pool"] = {k: int(vp[k]) for k in ("free_mb", "total_mb") if isinstance(vp.get(k), int)}


def _c_vm_host(c, out):
    # ...and what a VM there could be given.
    vh = c.get("vm_host") if isinstance(c.get("vm_host"), dict) else None
    if vh:
        hex_ = lambda x: str(x or "")[:8] if re.fullmatch(r"0x[0-9a-f]{1,6}", str(x or "")) else ""  # noqa: E731
        out["vm_host"] = {
            "cpus": [[int(c) for c in pr[:4] if isinstance(c, int)] for pr in (vh.get("cpus") or [])[:256] if isinstance(pr, list)],
            # ...each USB device with what names it again and what the host
            # does with it: its serial, its port, its speed, the
            # driver holding it, the controller it hangs off, and the use.
            "usb": [{"vendor": hex_(u.get("vendor")), "product": hex_(u.get("product")),
                     "name": re.sub(r"[^\w .,:()+/-]", "", str(u.get("name") or ""))[:80],
                     "serial": re.sub(r"[^\w.:+/-]", "", str(u.get("serial") or ""))[:64],
                     "port": str(u.get("port") or "") if re.fullmatch(r"\d{1,3}-[\d.]{1,20}", str(u.get("port") or "")) else "",
                     "bus": int(u.get("bus")) if isinstance(u.get("bus"), int) and 0 <= u["bus"] < 1000 else 0,
                     "speed": re.sub(r"[^0-9.]", "", str(u.get("speed") or ""))[:8],
                     "driver": re.sub(r"[^\w,-]", "", str(u.get("driver") or ""))[:60],
                     "ctl": str(u.get("ctl") or "") if PCI_ADDR_RE.fullmatch(str(u.get("ctl") or "")) else "",
                     "use": [re.sub(r"[^\w .,:()+/-]", "", str(x))[:120] for x in (u.get("use") or [])[:8] if isinstance(x, str)]}
                    for u in (vh.get("usb") or [])[:64] if isinstance(u, dict)],
            "pci": [{"addr": str(d.get("addr")), "class": hex_(d.get("class")), "vendor": hex_(d.get("vendor")),
                     "device": hex_(d.get("device")), "group": re.sub(r"\D", "", str(d.get("group") or ""))[:6],
                     "driver": re.sub(r"[^\w-]", "", str(d.get("driver") or ""))[:30],
                     # What the host itself needs of it, in words.
                     "host": re.sub(r"[^\w .,:()+/-]", "", str(d.get("host") or ""))[:120]}
                    for d in (vh.get("pci") or [])[:64]
                    if isinstance(d, dict) and PCI_ADDR_RE.fullmatch(str(d.get("addr")))],
            "iommu": vh.get("iommu") is True,
            # The host's bridges and libvirt networks a VM can be put on.
            "bridges": [str(x) for x in (vh.get("bridges") or [])[:32]
                        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,31}", str(x))
                        and not re.fullmatch(r"docker\d+|br-[0-9a-f]{12}|bbvm-.*", str(x))],
            "vnets": [str(x) for x in (vh.get("vnets") or [])[:32]
                      if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,31}", str(x))],
            # Whether a VM can be given a TPM here (swtpm).
            "tpm": vh.get("tpm") is True}


def _c_vm_isos(c, out):
    # ...and the installer ISOs fetched onto it.
    if isinstance(c.get("vm_isos"), list):
        out["vm_isos"] = [{"name": str(i["name"]), "mb": int(i.get("mb") or 0) if isinstance(i.get("mb"), int) else 0}
                          for i in c["vm_isos"][:64]
                          if isinstance(i, dict) and VM_ISO_RE.fullmatch(str(i.get("name") or ""))]


def _c_sandbox(c, out):
    # The configuration plane's reported half (docs/nodes.md §12): whether
    # the node was provisioned as a sandbox (bb-sandbox is there: the stamp
    # system jobs are gated on), what it mounts as bb-sandbox reads it, and
    # the address it is on. Facts about the machine, drawn against the
    # operator's desired config on the row; never treated as the config.
    out["sandbox"] = bool(c.get("sandbox"))


def _c_release(c, out):
    # Whose agent updates it takes (the agent's release.py): the release key
    # it pinned, shortened, the keys added at its console beside it (four at
    # most, shortened the same way; the row counts them, so what is not a
    # key's hex is left out), whether its console allows unsigned builds,
    # and whether a person there chose to pin no release key.
    out["release_key"] = re.sub(r"[^0-9a-f]", "", str(c.get("release_key") or ""))[:16]
    out["release_spare"] = re.sub(r"[^0-9a-f]", "", str(c.get("release_spare") or ""))[:16]
    also = c.get("release_also")
    out["release_also"] = [x[:16] for x in (also if isinstance(also, list) else [])
                           if isinstance(x, str) and re.fullmatch(r"[0-9a-f]{16,64}", x)][:4]
    out["unsigned_ok"] = c.get("unsigned_ok") is True
    # ...and whether it said an older signed agent may be put back (older on).
    out["older_ok"] = c.get("older_ok") is True
    out["release_unpinned"] = c.get("release_unpinned") is True


def _c_channel(c, out):
    # How it reaches this controller, as it says (the agent's
    # census.channel_now): plain http or https, what an https channel is
    # held to by its kind, and in a phrase why it is still on plain http
    # where this controller names a key to pin. Absent from an agent from
    # before this, which says nothing of it.
    ch = c.get("channel")
    if not isinstance(ch, dict) or ch.get("scheme") not in ("http", "https"):
        return
    out["channel"] = {"scheme": ch["scheme"], "pin": ch.get("pin") if ch.get("pin") in ("key", "cert", "ca", "none") else "none",
                      **({"why": re.sub(r"[^ -~]", " ", ch["why"])[:120]} if isinstance(ch.get("why"), str) and ch["why"] else {})}


def channel_said(n):
    """What a node's row says of its channel, a phrase, or "": that it is
    plain http, for a node that says so of itself. Nothing for one over
    https."""
    ch = ((n or {}).get("reported") or {}).get("channel") or {}
    return "over plain http" if ch.get("scheme") == "http" else ""


def _c_bundle_refused(c, out):
    # The bundle it refused and keeps refusing (the agent's
    # release.may_keep_bundle): which one, by its digest, and
    # why in the node's own words, kept to what prints. Absent while it
    # refuses none, and whenever what it sent names no digest.
    b = c.get("bundle_refused")
    if isinstance(b, dict) and re.fullmatch(r"sha256:[0-9a-f]{64}", str(b.get("digest") or "")):
        out["bundle_refused"] = {"digest": b["digest"], "why": re.sub(r"[^ -~\u2026]", " ", str(b.get("why") or ""))[:600],
                                 **({"bare": True} if b.get("bare") is True else {})}


def _c_root_off(c, out):
    # Root commands switched off at its own console.
    out["root_off"] = c.get("root_off") is True


def _c_file_work(c, out):
    # Whether its agent does file work in an account's folder as that
    # account, or refuses it until a try holds (the agent's base.fs_holds);
    # absent where nothing was tried.
    if c.get("file_work") in ("holds", "refused"):
        out["file_work"] = c["file_work"]


def _c_gpu(c, out):
    # The GPU: the NVIDIA card by its PCI id, before any driver, and
    # what the display's unit last said; absent where there is no card.
    for k in ("gpu_card", "gpu_display"):
        if c.get(k):
            out[k] = str(c[k])[:200]


def _c_gpu_driver(c, out):
    # Where the NVIDIA driver stands: installed for this kernel,
    # loaded now, and which driver has the card, for the driver's
    # row in the Library and on the Installed page.
    # Kept without a card too when the agent says it was left for one that
    # has gone (nocard), so its row can remove it.
    gd = c.get("gpu_driver")
    if isinstance(gd, dict) and (c.get("gpu_card") or gd.get("nocard")):
        clean = lambda v, n=60: re.sub(r"[^A-Za-z0-9._~+:-]", "", str(v or ""))[:n]  # noqa: E731
        out["gpu_driver"] = {k: clean(gd.get(k)) for k in
                             ("installed", "loaded", "bound", "package", "pkg_version", "candidate", "recommended")}
        # The branches apt offers there, for the row's pulldown: a package
        # name, its version, and whether it is the open-kernel variant.
        out["gpu_driver"]["options"] = [
            {"pkg": clean(o.get("pkg")), "version": clean(o.get("version"), 30), "open": bool(o.get("open"))}
            for o in (gd.get("options") or [])[:16]
            if isinstance(o, dict) and DRIVER_PKG.fullmatch(str(o.get("pkg") or ""))]
        if not c.get("gpu_card"):
            out["gpu_driver"]["nocard"] = True


def _c_gpu_container(c, out):
    # ...and the container toolkit: the version installed, what apt
    # would move it to, and whether Docker lists the nvidia runtime.
    gc = c.get("gpu_container")
    if isinstance(gc, dict) and (c.get("gpu_card") or gc.get("nocard")):
        ver = lambda v: re.sub(r"[^A-Za-z0-9._~+:-]", "", str(v or ""))[:60]  # noqa: E731
        out["gpu_container"] = {"installed": ver(gc.get("installed")), "candidate": ver(gc.get("candidate")),
                                "runtime": bool(gc.get("runtime")),
                                **({} if c.get("gpu_card") else {"nocard": True})}


def _c_sound(c, out):
    # The sound it has: ALSA's cards, real and virtual apart, and the
    # sound server installed.
    snd = c.get("sound")
    if isinstance(snd, dict):
        word = lambda v: re.sub(r"[^A-Za-z0-9 ._()/:+-]", "", str(v or ""))[:80]  # noqa: E731
        out["sound"] = {"cards": [word(x) for x in (snd.get("cards") or [])[:8]],
                        "virtual": [word(x) for x in (snd.get("virtual") or [])[:8]],
                        "server": snd.get("server") if snd.get("server") in ("pipewire", "pulseaudio") else ""}


def _c_administers(c, out):
    # Whether the agent may install system packages there: the stamp and
    # root.
    out["administers"] = bool(c.get("administers"))


def _c_isolation(c, out):
    # Whether a session there sees only its own project, in the
    # helper's own answer, and why not. Absent until the node has said,
    # which the row says as unknown rather than as a no.
    iso = c.get("isolation")
    if isinstance(iso, dict):
        out["isolation"] = {"sessions": bool(iso.get("sessions")), "why": str(iso.get("why") or "")[:200]}


def _c_session_net(c, out):
    # ...and whether each session there reaches only its own project's
    # containers: whether the node can, why not, whether it is in
    # force, how many sessions have a network of their own, and what went
    # wrong setting it up. Empty before its first look, which the row reads
    # as not told.
    sn = c.get("session_net")
    if isinstance(sn, dict) and sn:
        out["session_net"] = {"can": bool(sn.get("can")), "why": str(sn.get("why") or "")[:200],
                              "wanted": bool(sn.get("wanted")), "active": bool(sn.get("active")),
                              "sessions": int(sn.get("sessions") or 0) if str(sn.get("sessions") or 0).isdigit() else 0,
                              "error": str(sn.get("error") or "")[:300]}
        # ...and the containers' table, the same words.
        ct = sn.get("ctr")
        if isinstance(ct, dict) and ct:
            out["session_net"]["ctr"] = {"wanted": bool(ct.get("wanted")), "can": bool(ct.get("can")),
                                         "why": str(ct.get("why") or "")[:200], "active": bool(ct.get("active")),
                                         "error": str(ct.get("error") or "")[:300],
                                         "bridges": int(ct.get("bridges") or 0) if str(ct.get("bridges") or 0).isdigit() else 0}


def _c_sysdeps(c, out):
    # Which held recipes need system packages the machine lacks:
    # the family and, per recipe, the package names, both bounded.
    sd = c.get("sysdeps") if isinstance(c.get("sysdeps"), dict) else {}
    unmet = sd.get("unmet") if isinstance(sd.get("unmet"), dict) else {}
    out["sysdeps"] = {
        "family": re.sub(r"[^a-z]", "", str(sd.get("family") or ""))[:12],
        "unmet": {re.sub(r"[^A-Za-z0-9:._-]", "", str(k))[:40]:
                  [re.sub(r"[^A-Za-z0-9:._+/-]", "", str(x))[:60] for x in v if str(x)][:64]
                  for k, v in list(unmet.items())[:32] if isinstance(v, list) and v}}


def _c_storage(c, out):
    # What the disks hold (the agent's storage.py): the last hourly
    # walk, bounded, for the Storage tab; the tab folds projects an account
    # may not see into one total (storage.py here).
    st = c.get("storage") if isinstance(c.get("storage"), dict) else {}
    if st.get("at"):
        def mb(v):
            try:
                return int(v) if v is not None else None
            except (TypeError, ValueError):
                return None
        out["storage"] = {
            "at": int(st.get("at") or 0), "took_s": int(st.get("took_s") or 0),
            "filesystems": [{"path": str(f.get("path") or "")[:200], "source": str(f.get("source") or "")[:200],
                             "type": str(f.get("type") or "")[:16], "ro": bool(f.get("ro")),
                             "total_mb": mb(f.get("total_mb")), "free_mb": mb(f.get("free_mb")),
                             "used_mb": mb(f.get("used_mb")),
                             "also": [str(x)[:200] for x in (f.get("also") or [])[:8]]}
                            for f in (st.get("filesystems") or [])[:32] if isinstance(f, dict)],
            "stores": {str(k)[:20]: {"path": str(v.get("path") or "")[:200], "fs": str(v.get("fs") or "")[:200],
                                     "used_mb": mb(v.get("used_mb")), "slow": bool(v.get("slow"))}
                       for k, v in list((st.get("stores") or {}).items())[:8] if isinstance(v, dict)},
            "projects": {str(k)[:100]: {str(w)[:20]: mb(n) for w, n in list(v.items())[:8]}
                         for k, v in list((st.get("projects") or {}).items())[:300] if isinstance(v, dict)},
            "workspace": {"path": str((st.get("workspace") or {}).get("path") or "")[:200],
                          "fs": str((st.get("workspace") or {}).get("fs") or "")[:200]},
            "homes": {"path": str((st.get("homes") or {}).get("path") or "")[:200],
                      "mb": mb((st.get("homes") or {}).get("mb")),
                      "fs": str((st.get("homes") or {}).get("fs") or "")[:200]},
            "docker": {"kinds": [{"kind": str(k.get("kind") or "")[:40], "count": int(k.get("count") or 0),
                                  "mb": mb(k.get("mb")) or 0, "reclaimable_mb": mb(k.get("reclaimable_mb")) or 0}
                                 for k in ((st.get("docker") or {}).get("kinds") or [])[:8] if isinstance(k, dict)],
                       "root": str((st.get("docker") or {}).get("root") or "")[:200],
                       "fs": str((st.get("docker") or {}).get("fs") or "")[:200]},
            "slow": [str(x)[:200] for x in (st.get("slow") or [])[:16]],
            # Each project's phones, for the page's Remove.
            "phones": [{"project": str(p.get("project") or "")[:100], "uid": str(p.get("uid") or "")[:20],
                        "name": str(p.get("name") or "")[:80], "mb": mb(p.get("mb")), "running": bool(p.get("running")),
                        "ran": mb(p.get("ran")) or 0, "snap_mb": mb(p.get("snap_mb")) or 0}
                       for p in (st.get("phones") or [])[:200] if isinstance(p, dict)]}


def _c_mounts(c, out):
    out["mounts"] = []
    for m in (c.get("mounts") if isinstance(c.get("mounts"), list) else [])[:32]:
        if isinstance(m, dict) and str(m.get("path") or "").startswith("/"):
            out["mounts"].append({
                "path": str(m["path"])[:200], "source": str(m.get("source") or "")[:200],
                "type": str(m.get("type") or "")[:16], "ro": bool(m.get("ro")),
                "mounted": bool(m.get("mounted")), "real": str(m.get("real") or "")[:200],
                "stale": bool(m.get("stale")),
                # What mount said when it failed: the server's own reason,
                # or the agent's for a stale handle, which ends on what to
                # do and ran past 200, so the row read 'then Apply s'.
                # Long enough for either, and cut at a word when it is not.
                "error": _words_upto(str(m.get("error") or ""), 400)})


def _words_upto(s, n):
    """`s` kept to `n` characters, cut at the last word that fits, with an
    ellipsis, rather than inside a word."""
    if len(s) <= n:
        return s
    cut = s[:n - 1]
    at = cut.rfind(" ")
    return (cut[:at] if at > n // 2 else cut).rstrip(" ,;:") + "\u2026"


def _c_door(c, out):
    # The door in for SSH, as the machine has it: its kind, its
    # name, whether the client is there and whether it is up.
    dr = c.get("door") if isinstance(c.get("door"), dict) else {}
    if dr.get("kind") == "cloudflared":
        out["door"] = {"kind": dr["kind"], "host": re.sub(r"[^a-z0-9.-]", "", str(dr.get("host") or "").lower())[:253],
                       "installed": bool(dr.get("installed")), "active": bool(dr.get("active"))}


def _c_services(c, out):
    sv = c.get("services") if isinstance(c.get("services"), dict) else {}

    def one_runner(ar):
        url = str(ar.get("url") or "")[:200]
        return {
            "installed": bool(ar.get("installed")), "active": bool(ar.get("active")),
            "busy": bool(ar.get("busy")), "name": str(ar.get("name") or "")[:80],
            "url": url,
            "slot": re.sub(r"[^a-z0-9.-]", "", str(ar.get("slot") or ""))[:60],
            # Which host's runner it is: GitHub's, or Gitea's act_runner.
            "forge": re.sub(r"[^a-z]", "", str(ar.get("forge") or ""))[:16],
            # The systemd unit its output goes to, when it has one: what the
            # runner log stream journalctls. Empty from a node running it in
            # the foreground, and the stream reads runner.log then.
            "unit": re.sub(r"[^A-Za-z0-9._@-]", "", str(ar.get("unit") or ""))[:120],
            "labels": [re.sub(r"[^A-Za-z0-9._-]", "", str(x))[:40]
                       for x in (ar.get("labels") or [])[:16] if str(x)]}
    # One runner per git host.
    listed = sv.get("runners") if isinstance(sv.get("runners"), list) else []
    runners = [one_runner(x) for x in listed[:16] if isinstance(x, dict)]
    out["services"] = {"runners": runners}


def _c_files(c, out):
    # The file explorer's port: its presence says the agent serves it.
    if isinstance(c.get("files"), dict):
        out["files"] = {"port": _mb(c["files"].get("port")) or 0}
        # ...and whether it also reads one skill of an installed pack (the agent's files.serve_skill).
        if c["files"].get("skill") is True:
            out["files"]["skill"] = True


def _c_relay(c, out):
    # How that port is spoken to: the sha256 of the certificate the
    # node made for itself, which is the only one the controller then takes
    # there (relay_of), and whether it takes a signed request once. A report
    # is kept key by key, so one not named here never reached relay_of: the
    # first walk of this on a test install opened its terminal unencrypted.
    if isinstance(c.get("relay"), dict):
        tls = str(c["relay"].get("tls") or "")
        out["relay"] = {"tls": tls if re.fullmatch(r"sha256:[0-9a-f]{64}", tls) else "",
                        "once": c["relay"].get("once") is True, "derived": c["relay"].get("derived") is True}


def _c_session(c, out):
    # The session half (roadmap #24): whether this node runs sessions, the
    # port its terminals come in on, as which account, and whether /workspace, where its
    # synced copy is, is there. Absent (not empty) until the node has
    # said, so the row can tell "no sessions here" from "did not say"; the
    # proxy relays a project's session to a node only on the
    # strength of this.
    se = c.get("session")
    if isinstance(se, dict):
        out["session"] = {
            "up": bool(se.get("up")),
            # The screen relay's port, which its terminals and its
            # VMs' screens come in on: 7684 but in the suite.
            "screen": _mb(se.get("screen")) or 0,
            # The container terminal, as the docker account;
            # false from a node that could not set it up, with why.
            "ctr": bool(se.get("ctr")),
            "ctr_why": str(se.get("ctr_why") or "")[:120],
            "user": re.sub(r"[^A-Za-z0-9._-]", "", str(se.get("user") or ""))[:32],
            "workspace": bool(se.get("workspace")),
            # None is "not probed", read as unknown rather than read-only:
            # a /workspace the agent could not test is not one it found
            # closed. Said in aerie diag; no gate reads it since the synced
            # copy is the node's own directory.
            "writable": None if "writable" not in se else bool(se.get("writable")),
            "bundle": str(se.get("bundle") or "")[:80],
            # The agent's own sentence for a half that is down (no session
            # account, no bb-tty in the bundle), which the row's dead button
            # repeats. Dropped once, and the button said only "runs none yet".
            "why": str(se.get("why") or "")[:120],
            # The node's own boot id, which a terminal's URL has to carry for
            # a session THERE (bb-tty compares against the machine it runs
            # on); the row hands it to the page per project.
            "boot": re.sub(r"[^0-9.]", "", str(se.get("boot") or ""))[:40],
            # Accounts as their own users: how far the move is.
            "accounts": {"users": _mb((se.get("accounts") or {}).get("users")) or 0,
                         "moved": _mb((se.get("accounts") or {}).get("moved")) or 0,
                         "waiting": _mb((se.get("accounts") or {}).get("waiting")) or 0,
                         "error": str((se.get("accounts") or {}).get("error") or "")[:160]}
                        if isinstance(se.get("accounts"), dict) else {},
            # Seconds since the machine booted. Finite: json.loads takes
            # Infinity and NaN, and int of either
            # raised, failing the node's whole hello.
            "up_s": max(-1, int(se["up_s"])) if isinstance(se.get("up_s"), (int, float))
                    and math.isfinite(se["up_s"]) else None}


def _c_network(c, out):
    net = c.get("network") if isinstance(c.get("network"), dict) else {}
    out["network"] = {
        "interface": str(net.get("interface") or "")[:32],
        "addresses": [str(a)[:64] for a in (net.get("addresses") or [])[:8]],
        "gateway": str(net.get("gateway") or "")[:64],
        "dns": [str(a)[:64] for a in (net.get("dns") or [])[:8]],
        # Its static routes beside the default one.
        "routes": [{"to": str(r.get("to") or "")[:64], "via": str(r.get("via") or "")[:64]}
                   for r in (net.get("routes") or [])[:32] if isinstance(r, dict)]}


def _c_distro(c, out):
    # The machine's own tools, as the agent detected them: its package
    # manager and the service that owns its network. A system job's spec is
    # the same for every node; this says what the agent there would turn it
    # into, so the row can say so, and absent until the agent has looked,
    # which the row reads as "not reported", not as none.
    d = c.get("distro") if isinstance(c.get("distro"), dict) else None
    if d is not None:
        out["distro"] = {k: re.sub(r"[^a-zA-Z0-9 ._()/-]", "", str(d.get(k) or ""))[:80]
                         for k in ("id", "family", "pretty", "pkg", "network")}


# The census, field by field. Each row is the census keys a cleaner reads
# and the cleaner, which writes what it keeps of them into the record,
# each to its caps. In the order the record has always been written, which
# is the order its keys are stored in; no cleaner reads what another wrote.
# A key no row reads is dropped, and said once on stderr: a field the agent
# reports and this drops is a field that does not exist, and a field
# dropped without a word went unnoticed until a page read it as missing.
CENSUS = (
    (("machine",), _c_machine),
    (("system", "arch"), _c_placement),
    (("sshd",), _c_sshd),
    (("stores",), _c_stores),
    (("tunnel",), _c_tunnel),
    (("toolchain_versions",), _c_toolchain_versions),
    (("agents_legacy",), _c_agents_legacy),
    (("tokseal",), _c_tokseal),
    (("toolchain_verified",), _c_toolchain_verified),
    (("toolchain_receipts",), _c_toolchain_receipts),
    (("pack_steps",), _c_pack_steps),
    (("store_dirs",), _c_store_dirs),
    (("images",), _c_images),
    (("toolchains",), _c_toolchains),
    (("docker_ip",), _c_docker_ip),
    (("docker_gid",), _c_docker_gid),
    (("internet",), _c_internet),
    (("store_ro",), _c_store_ro),
    (("store_noexec",), _c_store_noexec),
    (("features",), _c_features),
    (("disks",), _c_disks),
    (("shares", "share_ids"), _c_shares),
    (("pools",), _c_pools),
    (("pools_importable",), _c_pools_importable),
    (("snapshots",), _c_snapshots),
    (("array",), _c_array),
    (("console",), _c_console),
    (("adopted",), _c_adopted),
    (("timezone",), _c_timezone),
    (("store_backups",), _c_store_backups),
    (("ext_mounts",), _c_ext_mounts),
    (("ups",), _c_ups),
    (("host_updates",), _c_host_updates),
    (("spindown",), _c_spindown),
    (("os_image",), _c_os_image),
    (("os_kept",), _c_os_kept),
    (("os_stick",), _c_os_stick),
    (("os_install",), _c_os_install),
    (("vms_other",), _c_vms_other),
    (("vms",), _c_vms),
    (("vm_pool",), _c_vm_pool),
    (("vm_host",), _c_vm_host),
    (("vm_isos",), _c_vm_isos),
    (("sandbox",), _c_sandbox),
    (("release_key", "release_spare", "release_also", "unsigned_ok", "older_ok", "release_unpinned"), _c_release),
    (("bundle_refused",), _c_bundle_refused),
    (("channel",), _c_channel),
    (("root_off",), _c_root_off),
    (("gpu_card", "gpu_display"), _c_gpu),
    (("gpu_driver", "gpu_card"), _c_gpu_driver),
    (("gpu_container", "gpu_card"), _c_gpu_container),
    (("sound",), _c_sound),
    (("administers",), _c_administers),
    (("isolation",), _c_isolation),
    (("session_net",), _c_session_net),
    (("sysdeps",), _c_sysdeps),
    (("storage",), _c_storage),
    (("mounts",), _c_mounts),
    (("door",), _c_door),
    (("services",), _c_services),
    (("files",), _c_files),
    (("relay",), _c_relay),
    (("session",), _c_session),
    (("network",), _c_network),
    (("distro",), _c_distro),
    (("file_work",), _c_file_work),
)
# Every census key a table reads; census_unknown is the rest.
CENSUS_KEYS = frozenset(CENSUS_INTS + CENSUS_STRINGS + tuple(k for keys, _ in CENSUS for k in keys))
# The unknown keys already said, so each is said once a process and not on
# every hello; at most CENSUS_SAID_MOST of them, since the keys come from a
# machine that could be lying, and one that sends fresh ones each time must
# grow neither this nor the log without end.
_census_said = set()
CENSUS_SAID_MOST = 64


def census_unknown(c):
    """The keys of a census that no table here reads, in the census's
    order: what the controller drops of what the node said."""
    return [k for k in c if k not in CENSUS_KEYS] if isinstance(c, dict) else []


def _finite(v):
    """What a node sent with every number that is not one (NaN, an
    infinity) read as nothing: Python's JSON reads and writes those words,
    a browser's refuses the whole answer that carries one, and one node's
    number is on pages every account reads."""
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, dict):
        return {k: _finite(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_finite(x) for x in v]
    return v


def _census(c):
    """What a node says about itself, kept to the fields the row shows.
    Whitelisted rather than stored whole: a census is a JSON blob from a
    machine that could be lying, and the row is rendered from it. The
    plain fields come from CENSUS_INTS and CENSUS_STRINGS, the rest from
    CENSUS's rows in turn, and a key none of them reads is said once."""
    c = _finite(c) if isinstance(c, dict) else {}
    out = {}
    for k in census_unknown(c):
        if k not in _census_said and len(_census_said) < CENSUS_SAID_MOST:
            _census_said.add(k)
            print(f"[nodes] a node's census carries {json.dumps(str(k)[:80])}, which the controller "
                  "does not keep: add it to nodes.CENSUS", file=sys.stderr, flush=True)
    for k in CENSUS_INTS:
        with contextlib.suppress(TypeError, ValueError):
            out[k] = int(c.get(k) or 0)
    for k in CENSUS_STRINGS:
        if c.get(k):
            out[k] = str(c[k])[:120]
    # One field the machine sent in a shape its cleaner does not take (a
    # list where a dict goes, a word where a number does) is left out and
    # said once, never the whole hello refused with it.
    for keys, clean in CENSUS:
        was = dict(out)
        try:
            clean(c, out)
        except (TypeError, ValueError, KeyError, AttributeError, IndexError) as e:
            out.clear()
            out.update(was)
            name = "/".join(keys)
            if "shape " + name not in _census_said and len(_census_said) < CENSUS_SAID_MOST:
                _census_said.add("shape " + name)
                print(f"[nodes] a node's census has {json.dumps(name[:80])} in a shape the controller "
                      f"does not read ({type(e).__name__}): left out of its record", file=sys.stderr, flush=True)
    return out


# ---------------------------------------------------------------------------
# the configuration plane (docs/nodes.md §12, phase 5)
#
# The operator's DESIRED storage and network for a node live on its record
# (config.desired); the agent reports what is APPLIED in its census
# (reported.mounts / .stores / .network); and a change is a `system` job the
# agent runs as root: audited like any mutation, offered only to nodes that
# enrolled as a sandbox, refused on the node without the stamp as well.
# bb-sandbox at the console reads and writes the same on-node state, so the
# GUI and a rescue shell cannot disagree about what the node is meant to be.

MOUNT_TYPES = ("nfs", "virtiofs")
STORE_ROLES = ("data", "toolchains", "cache", "artifacts", "appdata")
# The same refusal the agent makes of a store path, made here so the tab says
# no before anybody presses. Deliberately in both places: a store is a
# directory this system creates, fills and (for the cache) empties, so one
# pointed at /etc is a delete waiting to happen, and the node refuses whatever
# it is told regardless (docs/nodes.md §15 door 7, applied to disk).
STORE_DENY_EXACT = {"/", "/bin", "/boot", "/dev", "/etc", "/home", "/lib",
                    "/lib32", "/lib64", "/libx32", "/media", "/mnt", "/opt",
                    "/proc", "/root", "/run", "/sbin", "/srv", "/sys", "/tmp",
                    "/usr", "/var", "/var/lib", "/var/log"}
STORE_DENY_UNDER = ("/bin/", "/boot/", "/dev/", "/etc/", "/lib/", "/lib32/",
                    "/lib64/", "/libx32/", "/proc/", "/root/", "/run/",
                    "/sbin/", "/sys/", "/usr/", "/var/run/",
                    "/var/lock/", "/var/spool/", "/var/cache/")
# ...and a folder of its own under /var/log is a place for one,
# though /var/log itself is not. Held equal on both sides by
# unit/test_store_paths.py.


def store_path_ok(path, what="a store"):
    """"" if this is a safe place for a store, else why not."""
    p = str(path or "").rstrip("/") or "/"
    if not p.startswith("/"):
        return f"{path!r} is not an absolute path"
    if " " in p or ".." in p.split("/"):
        return f"{path!r} must be a plain absolute path, with no spaces or .."
    if p in STORE_DENY_EXACT:
        return (f"{p} is a system directory (or the root of the mounts): {what} "
                "is a directory of its own, like /var/lib/aerieos/x or /mnt/<share>/<dir>")
    for bad in STORE_DENY_UNDER:
        if (p + "/").startswith(bad):
            return f"{p} is inside {bad.rstrip('/')}, which the agent will not write to"
    return ""
_IP = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")
_CIDR = re.compile(r"^\d{1,3}(\.\d{1,3}){3}/\d{1,2}$")


def _clean_config(cfg):
    """The desired config, validated to its shape, or an error string. Every
    field is bounded here so a system job's spec is never a blob from the
    page. The agent writes what arrives into fstab and into whichever
    backend owns its network (netplan, NetworkManager); the spec names the
    address, never the tool."""
    cfg = cfg if isinstance(cfg, dict) else {}
    out = {}
    mounts = []
    for m in (cfg.get("mounts") if isinstance(cfg.get("mounts"), list) else [])[:32]:
        if not isinstance(m, dict):
            continue
        path = str(m.get("path") or "").strip()
        src = str(m.get("source") or "").strip()
        kind = str(m.get("type") or "nfs").strip()
        if not path and not src:
            continue                              # an empty editor row
        if not path and src:
            # A mountpoint nobody typed: /mnt/<what the export is called>,
            # which is where a Linux box puts a mount and is what the
            # operator meant. The agent's bb-sandbox mkdir -p's it, so
            # naming a directory that does not exist yet is not a problem.
            # Only a default: anything that matters is typed.
            tail = src.rsplit("/", 1)[-1] if kind == "nfs" else src
            tail = re.sub(r"[^A-Za-z0-9._-]", "", tail).strip(".")
            if not tail:
                return None, f"nothing to name a mountpoint after in {src!r}; type one"
            path = "/mnt/" + tail
        if not path.startswith("/") or " " in path or ":" in path:
            return None, f"a mountpoint must be an absolute path without spaces: {path!r}"
        # ...and never over a system directory: a share mounted on
        # /etc hides the machine's own configuration until it is unmounted.
        if (why := store_path_ok(path, "a mount point")):
            return None, f"the mount at {path}: {why}"
        if path.rstrip("/") == "/workspace" or path.startswith("/workspace/"):
            # The node's own synced copy of its projects is there: a
            # mount would cover it, and no node mounts the controller's disk.
            return None, "/workspace holds this node's synced copy of its spaces; nothing is mounted there"
        if kind not in MOUNT_TYPES:
            return None, f"a mount is nfs or virtiofs, not {kind!r}"
        if kind == "nfs" and (":" not in src or src.startswith(":") or src.endswith(":")):
            return None, f"an NFS source is HOST:/export, not {src!r}"
        if kind == "virtiofs" and (not src or ":" in src or "/" in src):
            return None, f"a virtiofs source is the share's tag, not {src!r}"
        if any(x["path"] == path for x in mounts):
            return None, f"{path} is listed twice"
        mounts.append({"path": path[:200], "source": src[:200], "type": kind,
                       "ro": bool(m.get("ro"))})
    out["mounts"] = mounts
    stores = {}
    for role, path in (cfg.get("stores") if isinstance(cfg.get("stores"), dict) else {}).items():
        path = str(path or "").strip()
        if role not in STORE_ROLES or not path:
            continue
        why = store_path_ok(path)
        if why:
            return None, f"the {role} store: {why}"
        stores[role] = path[:200]
    out["stores"] = stores
    # The stores whose path changes without their data coming along:
    # the person was asked, and said start it empty.
    out["keep"] = sorted({str(r) for r in (cfg.get("keep") if isinstance(cfg.get("keep"), list) else [])
                          if r in STORE_ROLES})
    net = cfg.get("network") if isinstance(cfg.get("network"), dict) else {}
    mode = "static" if net.get("mode") == "static" else "dhcp"
    n = {"mode": mode, "interface": re.sub(r"[^A-Za-z0-9_.-]", "", str(net.get("interface") or ""))[:32]}
    if mode == "static":
        addr, gw = str(net.get("address") or "").strip(), str(net.get("gateway") or "").strip()
        if not _CIDR.match(addr):
            return None, f"a static address is written with its prefix, like 10.0.0.12/24, not {addr!r}"
        if gw and not _IP.match(gw):
            return None, f"the gateway is an address, not {gw!r}"
        # str: a hand-made request's [1] raised on .strip instead of
        # being told a resolver is an address.
        dns = [str(d).strip() for d in (net.get("dns") if isinstance(net.get("dns"), list)
                                        else str(net.get("dns") or "").split(",")) if str(d).strip()]
        for d in dns:
            if not _IP.match(d):
                return None, f"a resolver is an address, not {d!r}"
        n.update(address=addr, gateway=gw, dns=dns[:4])
    # Static routes, in either mode: a network beyond
    # this one and the router that reaches it, as {to, via} or "TO via VIA".
    routes = []
    for r in net.get("routes") or []:
        if isinstance(r, dict):
            to, via = str(r.get("to") or "").strip(), str(r.get("via") or "").strip()
        else:
            parts = str(r).replace(" via ", " ").split()
            to, via = (parts + ["", ""])[:2]
        if not to and not via:
            continue
        if not _CIDR.match(to) or to.split("/")[1] in ("0",) or int(to.split("/")[1]) > 32:
            return None, (f"a route's network is written with its prefix, like 10.20.0.0/24, not {to!r}"
                          + (" (the default route is the gateway above)" if to.endswith("/0") else ""))
        if not _IP.match(via):
            return None, f"a route goes via a router's address, not {via!r}"
        if {"to": to, "via": via} not in routes:
            routes.append({"to": to, "via": via})
    if len(routes) > 32:
        return None, f"a node takes 32 static routes at most, not {len(routes)}"
    n["routes"] = routes
    out["network"] = n
    return out, ""


def node_config_set(principal, node_id, cfg):
    """Store what the operator wants this node to be. Nothing is applied
    here: apply is a job, and the row shows desired beside reported until
    one has run."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if n["kind"] != "agent":
        return {"error": "only an agent node has a configuration plane; "
                         "an ssh node is configured at its own console"}
    clean, why = _clean_config(cfg)
    if why:
        return {"error": why}
    conf = dict(n.get("config") or {})
    conf["desired"] = clean
    _exec("UPDATE nodes SET config = ? WHERE id = ?", (json.dumps(conf), node_id))
    _touch(node_id, principal, "node-config",
           {"mounts": len(clean["mounts"]), "stores": sorted(clean["stores"]),
            "network": clean["network"]["mode"]})
    return {"ok": True, "desired": clean}


# ---- debug: which machine's logs a node's sessions may read ---------------
# A session on a node reads the logs of its own WORK (the CI runs for its
# project, what its test runs left), and nothing of the machine. The
# machine's own logs are root's there: the enrolled account is in neither
# `adm` nor `systemd-journal`, so `journalctl -u aerieos-agent` from a
# session answers "No journal files were opened due to insufficient
# permissions". That is a real boundary and not a convention, and no session
# is let past it: a machine's log is read by a person whose role holds the
# Debug grant, from the node's row.
#
# What can be read is a TABLE, the way everything the web UI can execute is:
# a stream name resolves to an argv here, and nothing else is reachable
# through this door however it is asked for.
LOG_STREAMS = {
    # The journal where there is one; on an OpenRC or runit node, the file
    # the provisioner has its service write (/var/log/aerieos-agent.log),
    # which read nothing at all before. Under both names the service has
    # had: a node the Enroll script has not met since still runs the
    # one before, and one it has met keeps the journal of both.
    "agent": {"what": "the agent's own journal: what it did, and why a job failed",
              "argv": ["sh", "-c", "if command -v journalctl >/dev/null 2>&1; "
                       "then journalctl " + " ".join(f"-u {s}-agent" for s in (product.SLUG, *product.EARLIER_SLUGS))
                       + " --no-pager -n {lines}; else cat " + " ".join(f"/var/log/{s}-agent.log" for s in (*product.EARLIER_SLUGS, product.SLUG))
                       + " 2>/dev/null | tail -n {lines}; fi"]},
    # TWO SHAPES, and the node says which it is in. Under systemd the runner
    # is a service and its output is the journal's; with no systemd the agent
    # runs run.sh itself and redirects it into runner.log under the data
    # store. Reading the file unconditionally is what this did, so the answer
    # on every properly installed runner was "No such file or directory".
    # `unit` picks the first; a runner with no unit (a node with no systemd)
    # the second.
    "runner": {"what": "the CI runner's service log", "store": "data",
               "argv": ["tail", "-n", "{lines}", "{data}/runner.log"],
               "unit_argv": ["journalctl", "-u", "{unit}", "--no-pager",
                             "-n", "{lines}"]},
    # The node's nginx, where the nginx tab put one: what each request
    # it routed met, which is what a session chasing a 502 on a route to its
    # container wants. The container's name is the node's (nginx_for).
    "nginx": {"what": "the node's nginx: each request it routed and what the proxy met",
              "argv": ["docker", "logs", "--tail", "{lines}", "{nginx}"], "nginx": True},
    # The box itself: this boot's whole journal, the kernel ring, and
    # the previous boot's last lines, which is where a panic's words are.
    "system": {"what": "the system journal of this boot, every unit",
               "argv": ["journalctl", "--system", "--no-pager", "-n", "{lines}"]},
    "kernel": {"what": "the kernel ring of this boot",
               "argv": ["journalctl", "-k", "--no-pager", "-n", "{lines}"]},
    "crash": {"what": "the previous boot's last lines: what the box said before it went",
              "argv": ["journalctl", "-b", "-1", "--no-pager", "-n", "{lines}"]},
}
LOG_LINES_MAX = 2000
# One of this product's own tokens (a session's, a node's, an enrollment's)
# in a log's text: said, never shown. A node's journal held a session's
# token for every terminal opened on it, in the line sudo writes for the
# command that carried one, and the lines written before that ended stay
# there; a job's log is what its command printed. Long enough that a name
# in somebody's build output is not taken for one.
TOKEN_SHOWN = re.compile(r"(?<![A-Za-z0-9_-])bb[a-z]_[A-Za-z0-9_-]{24,}")


def tokens_out(text):
    """A log's text as a reader is shown it."""
    return TOKEN_SHOWN.sub("<a token, not shown>", text) if isinstance(text, str) else text
# The deployed nginx container's name on a node, or "" where the nginx tab has
# not put one there: the server hands this in (nginxproxy.container_name).
nginx_for = lambda nid: ""  # noqa: E731


def node_turn_limit(principal, node_id, limit):
    """How many Claude sessions on this node may work on a prompt at once
    (turns.py): 0 for no limit. An administrator's, like the rest of the
    config plane; a session that could raise its own node's limit would make
    it a suggestion."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if n["kind"] != "agent":
        return {"error": "only an agent node runs sessions"}
    want = turns.limit_of(limit)
    if want is None:
        return {"error": f"a limit is a whole number from 0 (none) to {turns.LIMIT_MAX}"}
    conf = dict(n.get("config") or {})
    conf["turns"] = want
    _exec("UPDATE nodes SET config = ? WHERE id = ?", (json.dumps(conf), node_id))
    _touch(node_id, principal, "node-turn-limit", {"limit": want})
    return {"ok": True, "limit": want}


def node_vm_of(node_id, host_id):
    """A node that is a VM AerieOS made on another node,
    said on its row; retired with the VM."""
    n = node(node_id)
    if not n:
        return
    conf = dict(n.get("config") or {}, vm_of=str(host_id))
    _exec("UPDATE nodes SET config = ? WHERE id = ?", (json.dumps(conf), node_id))
    _bump()


def node_vm_lan(principal, node_id, on):
    """Whether this node's VMs may reach its LAN: off, they
    reach the internet, the controller and their own project's network; on,
    the rest of the network too. An administrator's, heard at once."""
    n = node(node_id)
    if not n or n["kind"] != "agent":
        return {"error": "no such node"}
    conf = dict(n.get("config") or {})
    conf["vm_lan"] = bool(on)
    _exec("UPDATE nodes SET config = ? WHERE id = ?", (json.dumps(conf), node_id))
    _touch(node_id, principal, "node-vm-lan", {"on": bool(on)})
    ask_hello(node_id)
    return {"ok": True, "on": bool(on)}


def node_root_asks(principal, node_id, on):
    """Whether a session on this node may ask for a root command (aerie root
    run): on, the ask goes to a person as ever; off, it is refused with the
    sentence root_refused says. An administrator's, like the rest of the
    config plane."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if n["kind"] != "agent":
        return {"error": "only an agent node runs sessions"}
    conf = dict(n.get("config") or {})
    if on:
        conf.pop("no_root", None)
    else:
        conf["no_root"] = True
    _exec("UPDATE nodes SET config = ? WHERE id = ?", (json.dumps(conf), node_id))
    _touch(node_id, principal, "node-root-asks", {"on": bool(on)})
    return {"ok": True, "on": bool(on)}


def account_users_on(nid):
    """Each account a Unix user of its own on this node: on wherever
    sessions run, which is every node but a hosting-only one."""
    return not host_only(nid)


def token_seal_on(nid):
    """The coding agents' sign-ins sealed on this node: on wherever
    sessions run, as long as this controller has an install key to make
    each account's sealing key from (a fresh install makes one at its first
    start)."""
    return account_users_on(nid) and bool(can_seal and can_seal())


# Each account's public key for sealing on a node: the server's,
# made from the install key (tokenkeys.py). nid -> {uid: hex}, or {} where
# the controller has no install key and so cannot ever open a seal.
token_pubs = None
# The accounts' SMB passwords for the controller's own machine:
# users.smb_users, and the resolver of a share's names (users.smb_resolve).
smb_users = None
pack_config = None         # nid -> [{pack, store, values, env}] (packconfig.for_node)
pack_people = None         # nid -> [{uid, pack, env}] (packconfig.for_people)
smb_resolve = None
# The reporting's intake (history.add), on the controller's own machine's samples.
history_add = None
# The other disks and shares the own machine mounts (extmounts.wanted).
ext_mounts = None
# ...and the backups it copies (storebackups.wanted), with its scheduled names for the bell.
store_backups = None
backup_summary = None
# ...and the passphrases of its encrypted pools (poolkeys.wanted), given what is unlocked.
pool_keys = None
pool_keys_set = None
# ...and how many of a node's seals are under a key before today's.
token_stale = None
# ...and whether there is an install key to make any of it from.
can_seal = None


def root_off(n):
    """The sentence a node that runs no root command refuses with, or "":
    its own console's word (aerieos-agent root-asks off), which
    nothing here turns back on. Said before a person is asked to allow
    one, and before a schedule or an administrator sends one."""
    if n and (n.get("reported") or {}).get("root_off"):
        return f"{n['name']} runs no root command: only its own console switches it back on"
    return ""


def root_refused(n):
    """The sentence a node whose sessions may not ask for root refuses with,
    or "" when they may."""
    if root_off(n):
        return root_off(n)
    if n and (n.get("config") or {}).get("no_root"):
        return (f"root commands from sessions are off on {n['name']}: the Sessions "
                "section on its row on the Nodes page turns them back on")
    return ""


def ports_local_on(node_id):
    """Whether published ports on this node bind to 127.0.0.1 by default:
    the config says, and a hosting-only node has it unless switched
    off, since that is the node reached over the internet, where a port
    published on every address is open to the world and not only to its
    nginx. A compose that names an address
    (0.0.0.0:PORT:80) publishes where it says, switch or no switch."""
    n = node(node_id) or {}
    conf = n.get("config") or {}
    if "ports_local" in conf:
        return bool(conf.get("ports_local"))
    return bool(host_only(n))


def node_ports_local(principal, node_id, on):
    """The switch, an administrator's like the rest of the config
    plane; the next hello carries it to the agent, which writes docker's
    daemon.json and restarts docker once."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if n["kind"] != "agent":
        return {"error": "only an agent node binds its published ports"}
    conf = dict(n.get("config") or {})
    conf["ports_local"] = bool(on)
    _exec("UPDATE nodes SET config = ? WHERE id = ?", (json.dumps(conf), node_id))
    _touch(node_id, principal, "node-ports-local", {"on": bool(on)})
    _bump()
    ask_hello(node_id)
    return {"ok": True, "on": bool(on)}


def session_net_on(node_id):
    """Whether each session on a node is kept to its own project's network:
    on wherever sessions run; a hosting-only node runs none."""
    n = node(node_id) or {}
    return not host_only(n)


def session_net_nudge():
    """Every node that keeps sessions to their own network says hello again,
    so what the controller says each project owns there reaches it within a
    poll: after a container changes hands, or an instance comes or goes."""
    for n in node_list():
        # ...and every one keeps its containers apart, whose map moves
        # with the same changes.
        if n.get("kind") == "agent":
            ask_hello(n["id"])


def node_test_workers(principal, node_id, n):
    """How many workers a test run on this node may use: 0 means the
    node's own core count. Handed to every test job there as
    AERIE_TEST_WORKERS, for the project's test command and AerieOS's own
    harness to read. An administrator's, like the rest of the config plane;
    the node hears it by a fresh hello."""
    node_ = node(node_id)
    if not node_:
        return {"error": "no such node"}
    if node_["kind"] != "agent":
        return {"error": "only an agent node runs tests"}
    try:
        want = int(n)
    except (TypeError, ValueError):
        return {"error": "test workers is a whole number from 0 (the node's cores) to 256"}
    if not 0 <= want <= 256:
        return {"error": "test workers is a whole number from 0 (the node's cores) to 256"}
    conf = dict(node_.get("config") or {})
    if want:
        conf["test_workers"] = want
    else:
        conf.pop("test_workers", None)
    _exec("UPDATE nodes SET config = ? WHERE id = ?", (json.dumps(conf), node_id))
    _touch(node_id, principal, "node-test-workers", {"workers": want})
    ask_hello(node_id)
    return {"ok": True, "workers": want}


def test_workers(node_id):
    """The setting on a node, 0 when the node's cores are the answer."""
    v = ((node(node_id) or {}).get("config") or {}).get("test_workers")
    return v if isinstance(v, int) and v > 0 else 0


def turn_limit(node_id):
    """The limit set on a node, 0 when none is."""
    n = node(node_id)
    return turns.limit_of(((n or {}).get("config") or {}).get("turns")) or 0


def logs_for_download(principal, lines=400):
    """Each agent node's own agent log, for the diagnostics a person
    downloads: (name, text) a node, read side by side so the slowest is
    the wait, never their sum. A node that could not be read answers with
    the reason, so the file says why it holds nothing."""
    got = {}

    def one(n):
        r = node_log_read(principal, n["id"], "agent", lines, where="for the diagnostics download")
        got[n["name"]] = str(r.get("out") or "") if not r.get("error") else "not read: " + str(r["error"])

    ts = [threading.Thread(target=one, args=(n,), daemon=True) for n in node_list() if n.get("kind") == "agent"]
    for t in ts:
        t.start()
    for t in ts:
        t.join(LIGHT_S + 5)
    return sorted(got.items())


def node_log_read(principal, target_id, stream="agent", lines=200, where="from its row"):
    """A machine log off `target_id`, for a person reading it from the
    node's row. Their grant is their role's Debug, which the caller has held
    them to. Past that it is root_wait: the same job, the same log in the
    Jobs page, the same refusal on a machine that did not enroll as a
    sandbox. What stands in for the approval is the grant, and the job's log
    says so.
    """
    tgt = node(target_id)
    if not tgt:
        return {"error": "no such node"}
    spec = LOG_STREAMS.get(stream)
    if not spec:
        return {"error": "no such log: " + ", ".join(sorted(LOG_STREAMS))}
    try:
        n_lines = max(1, min(LOG_LINES_MAX, int(lines)))
    except (TypeError, ValueError):
        n_lines = 200
    fills = {"lines": str(n_lines)}
    # The unit form when the node reported one, and then the data store is not
    # needed at all: a node whose runner is a service may keep no runner.log.
    # Every runner's unit, not the first one's: a node with a runner per git
    # host showed one of them.
    units = [str(r["unit"]) for r in runners_reported(tgt) if r.get("unit")]
    if spec.get("unit_argv") and units:
        spec = dict(spec, argv=["journalctl", *[x for u in units for x in ("-u", u)],
                                "--no-pager", "-n", "{lines}"], store=None)
    if spec.get("nginx"):
        name = nginx_for(target_id) or ""
        if not name:
            return {"error": f"nginx is not deployed on {tgt['name']}: the nginx page puts it there"}
        fills["nginx"] = name
    if spec.get("store"):
        path = ((tgt.get("reported") or {}).get("stores") or {}).get(
            spec["store"], {}).get("path")
        if not path:
            return {"error": f"{tgt['name']} reports no {spec['store']} store, "
                             f"which is where that log is kept"}
        fills["data"] = str(path).rstrip("/")
    argv = [x.format(**fills) for x in spec["argv"]]
    why = f"{principal} reads {tgt['name']}'s {stream} log {where}, by the Debug grant of their role, not asked for here"
    # Light: a read of a few hundred lines, beside whatever holds the
    # node's slot, rather than behind it.
    got = root_wait(principal, target_id, argv, why=why, timeout=LIGHT_S, light=True)
    return dict(got, out=tokens_out(got["out"])) if "out" in got else got


# A runner set up before keeps the labels it was given, which are stored with it.
DEFAULT_RUNNER_LABELS = (product.SLUG, "self-hosted", "linux")


def runner_labels_for(n, labels=None):
    """The labels a node's runner carries: the defaults, its architecture,
    and its own name, the per-node label that lets a workflow's runs-on
    pick this machine. Extra ones from the tab are kept, cleaned."""
    want = [re.sub(r"[^A-Za-z0-9._-]", "", str(x))[:40] for x in (labels or [])]
    out = list(DEFAULT_RUNNER_LABELS)
    arch = (n.get("arch") or "").replace("x86_64", "x64").replace("aarch64", "arm64")
    if arch:
        out.append(arch)
    out.append(re.sub(r"[^A-Za-z0-9._-]", "-", n["name"])[:40])
    for x in want:
        if x and x not in out:
            out.append(x)
    return out[:16]


def node_runner_url(principal, node_id, slot, url, forge, labels=None):
    """The address and forge a runner registers with, onto the node's record
    under its slot, beside the ask, and its labels when they are given.
    Written when the token is stored (server), so the record says what the
    root-only store holds a token FOR; the token itself is never here."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    services = dict(n.get("services") or {})
    runners = dict(runners_of(n))
    ar = dict(runners.get(slot) or {})
    ar.update({"url": str(url or "")[:200], "forge": str(forge or "")[:16]})
    if isinstance(labels, list):
        ar["labels"] = runner_labels_for(n, labels)
    runners[slot] = ar
    services["runners"] = runners
    _exec("UPDATE nodes SET services = ? WHERE id = ?", (json.dumps(services), node_id))
    _touch(node_id, principal, "node-runner-url", {"slot": slot, "url": ar["url"], "forge": ar["forge"]})
    return {"ok": True}


def node_runner_forget(principal, node_id, slot):
    """A runner's entry off the node's record, with its token gone from
    the store (server): nothing left to install from."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    services = dict(n.get("services") or {})
    runners = dict(runners_of(n))
    runners.pop(slot, None)
    services["runners"] = runners
    _exec("UPDATE nodes SET services = ? WHERE id = ?", (json.dumps(services), node_id))
    _touch(node_id, principal, "node-runner-forget", {"slot": slot})
    return {"ok": True}


def runner_job_on(node_id, slot, kind):
    """Whether this node is running the job that installs its runner `slot`
    now, or for a "remove" token the one that installs or removes it:
    a runner's tokens are handed only to that job, so a stolen node
    token mints none."""
    for r in _rows("SELECT spec FROM jobs WHERE node = ? AND type = 'system' AND state IN ('assigned', 'running')",
                   (node_id,)):
        try:
            spec = json.loads(r["spec"] or "{}")
        except (ValueError, TypeError):
            continue
        cfg = spec.get("config") if isinstance(spec.get("config"), dict) else {}
        if spec.get("apply") == "runner" and str(cfg.get("slot") or "") == slot and (kind == "remove" or cfg.get("want")):
            return True
    return False


def node_runner(principal, node_id, slot, want, labels=None, token=False, pins=None):
    """Install or remove one of a node's runners, as a system job (phase
    7). The desired state per runner (wanted or not, with which labels)
    lives in the node's services column under its slot; the census reports
    what is there. `token` is the server's word that a token is stored for
    that runner, which an install cannot do without; the URL and forge are
    the record's, written with it. `pins` is what each runner's download is
    held to (runners.pins): the row for this runner's kind of git host
    goes with the job, and the agent takes a file only where it is those
    bytes. An install of a runner nothing pins is refused here."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if n["kind"] != "agent":
        return {"error": "the runner is installed by the agent; an ssh node has none"}
    # No sandbox stamp needed (roadmap #23): a runner is a tarball and a
    # token, not a change to the machine, so a container node or a guest
    # gets one too. Storage and network keep the stamp: node_apply.
    if n["state"] != "online":
        return {"error": f"the node is {n['state']}; system jobs go to an online node"}
    ar = dict(runners_of(n).get(slot) or {})
    if not ar:
        return {"error": "no such runner on this node: add one on the CI runner page first"}
    url = ar.get("url") or ""
    forge = ar.get("forge") or "github"
    if want and not token:
        return {"error": "no token stored for this runner: add it on the CI runner page "
                         "first, with the address it registers with"}
    if want and forge not in ("github", "gitea"):
        return {"error": "runners register with GitHub, Gitea or Forgejo: pick one of those "
                         "beside the address"}
    # http as well as https for a Gitea on the LAN (the token store and
    # the helper accept it too); GitHub is https://github.com/ whatever.
    if want and (not url.startswith(("https://", "http://"))
                 or (forge == "github" and not url.startswith("https://github.com/"))):
        return {"error": "the address is the https repository or organization the runner "
                         "registers with (http is accepted for a forge on your own network)"}
    pin = (pins or {}).get(forge) if want else None
    if want and not pin:
        # What a person reads, with no source path in it.
        return {"error": "this build of AerieOS pins no download for that git host's runner, so none is fetched"}
    # The runner's own labels unless new ones are typed with this press.
    labs = runner_labels_for(n, labels if isinstance(labels, list) else ar.get("labels")) if want else []
    services = dict(n.get("services") or {})
    runners = dict(runners_of(n))
    runners[slot] = {**ar, "want": bool(want), "labels": labs}
    services["runners"] = runners
    _exec("UPDATE nodes SET services = ? WHERE id = ?", (json.dumps(services), node_id))
    _touch(node_id, principal, "node-runner", {"slot": slot, "want": bool(want), "labels": labs})
    cfg = {"want": bool(want), "labels": labs, "url": str(url or ""), "name": n["name"],
           "forge": forge, "slot": slot, **({"pin": pin} if pin else {})}
    return job_add(principal, {"node": node_id}, "system",
                   {"apply": "runner", "config": cfg, "timeout": 1800})


def tunnel_addr(n):
    """A node's address in the WireGuard tunnel an earlier build enrolled
    it through, '' for any other: what its enroll script was made with.
    Such a node keeps working, refused all but the agent's API from that
    address and reached there for its sessions. Never what the node reports: every address here is refused all but the
    agent's API, and a node that named loopback would lock out every bb
    call."""
    t = ((n.get("config") or {}).get("tunnel") or {}).get("addr") or ""
    return t if re.fullmatch(r"[0-9.]{7,15}", t) else ""


_tunnels = {"at": 0.0, "addrs": frozenset()}


def tunnel_addrs():
    """Every node's tunnel address, read again at most every five seconds:
    the server asks on every request."""
    now = time.monotonic()
    if now - _tunnels["at"] > 5:
        tunnel_hosts()
    return _tunnels["addrs"]


def tunnel_hosts():
    """Every hostname a node reaches the controller at through a tunnel,
    read again at most every five seconds like tunnel_addrs."""
    now = time.monotonic()
    if now - _tunnels["at"] > 5 or "hosts" not in _tunnels:
        # A retired node's too: removing a box in an incident must not
        # open the dashboard on the name it was reached at.
        rows = node_list()
        _tunnels.update(at=now, addrs=frozenset(a for a in (tunnel_addr(n) for n in rows) if a),
                        hosts=frozenset(h for h in (tunnel_host(n) for n in rows) if h))
    return _tunnels["hosts"]


def tunnel_host(n):
    """The hostname a node dials the controller at through a tunnel from
    home, '' for any other node: its enroll script's answer."""
    t = (n.get("config") or {}).get("tunnel") or {}
    h = str(t.get("host") or "").lower() if t.get("kind") == "public" else ""
    return h if re.fullmatch(r"[a-z0-9.-]{1,253}", h) else ""


def own_tunnel_edge(has_ray, peer):
    """Whether a request came through the controller's own Cloudflare tunnel:
    Cloudflare's Cf-Ray, from this machine's loopback, which is where
    the controller's cloudflared asks. Cf-Ray alone is every request
    Cloudflare proxies, a dashboard put behind it under its own name too.
    """
    return bool(has_ray) and str(peer or "") in ("127.0.0.1", "::1")


def tunnel_refuses(addr, path, host="", edge=False):
    """Why a request from `addr` for `path` is refused, or "": a node that
    reaches the controller through a tunnel is answered on the agent's own
    API and nothing else, so the tunnel open on a machine somebody
    else may own reaches no login, no page and no other account's API.
    `host` is the request's Host header and `edge` whether it carries a
    tunnel edge's own headers: through a tunnel every request comes
    from the tunnel's local end, so the hostname a node was enrolled at is
    the mark instead. A header can only narrow what its writer gets,
    never widen it, which is why one is read here at all."""
    if path.startswith("/api/v1/agent/"):
        return ""
    if addr in tunnel_addrs():
        return "this address is a node's tunnel, which reaches the agent's API and nothing else"
    h = str(host or "").lower().rsplit(":", 1)[0].strip("[]") if host else ""
    if (h and h in tunnel_hosts()) or edge:
        return "this hostname is a node's tunnel, which reaches the agent's API and nothing else"
    return ""


def route_host(node_id):
    """The host a published port on this node is reached at from the LAN:
    its address in the tunnel it dials through, else the address the
    node last dialed in from. '' for local and the unknown."""
    n = node(node_id)
    if not n or n["kind"] == "local":
        return ""
    t = tunnel_addr(n)
    if t:
        return t
    a = (n.get("agent") or {}).get("addr") or ""
    a = re.sub(r"^[a-z][a-z0-9+.-]*://", "", a)
    a = a.split("@")[-1].split("/")[0].split(":")[0]
    return a


def agent_back(b):
    """What a node says of an update it went back from, held to its shapes:
    {digest, at, why}, or None."""
    if not isinstance(b, dict) or not re.fullmatch(r"sha256:[0-9a-f]{64}", str(b.get("digest") or "")):
        return None
    at = b.get("at")
    return {"digest": b["digest"], "at": at if isinstance(at, int) and not isinstance(at, bool) and at > 0 else 0,
            "why": re.sub(r"[^ -~]", " ", str(b.get("why") or ""))[:300]}


def went_back(n):
    """Why this node went back from the agent this controller ships, where
    it did: the build is not sent to it again unasked. "" otherwise."""
    b = (n.get("agent") or {}).get("back") if n else None
    if not isinstance(b, dict) or b.get("digest") != agent_file()["digest"]:
        return ""
    return b.get("why") or "it did not start there"


def refusal_phrase(said, most=120):
    """What a node said of an update it did not install, as one phrase for
    a row. An agent sends the cause alone (its release.Refusal); one from
    before sent the whole of it, a paragraph naming the keys it takes and
    its console's commands, and any job may fail with a long line. So
    whatever arrives is cut to its first sentence, with no leading
    "refused:", nothing from a console command on, no key or digest
    characters, and `most` characters at the longest."""
    s = re.sub(r"^refused:\s*", "", " ".join(str(said or "").split()))
    s = re.split(r"\.\s", s + " ", maxsplit=1)[0]
    s = re.split(r"\b(?:sudo|" + "|".join(re.escape(f"{w}-agent") for w in (product.SLUG, *product.EARLIER_SLUGS)) + r")\b", s, maxsplit=1)[0]
    s = re.sub(r"\s*\([^()]*[0-9a-f]{8,}[^()]*\)", "", s)
    s = re.sub(r"(?:sha256:)?[0-9a-f]{8,}…?", "", s)
    s = re.sub(r"\s{2,}", " ", s).strip(" :;,.")
    if len(s) > most:
        s = s[:most - 1].rstrip(" :;,.") + "…"
    return s or "it was refused"


# What an agent says of an update refused for its age (the agent's
# release.OLDER, held to it by unit/test_agent_way_back.py).
AGENT_OLDER = "older than the agent this node runs"


def unsigned_refused(n):
    """Why this node refuses the agent this controller ships for want of a
    release's signature, "" where it would take it: the build is not sent
    to it unasked, since nothing a second try sends is any different (the
    agent's release.py; a branch's build carries no signature, and one sent
    every two minutes was a failed job every two minutes). Known from what
    the node reports, a key pinned and unsigned builds not allowed at its
    console, with no signature here to send; and from its last answer to
    this same build, for a signature it did not accept. A node with keys
    added at its console and no release key pinned refuses an unsigned
    build the same way. One phrase either way, as the bell's row says it
    (refusal_phrase): what that node takes and what its console can do are
    in its own log."""
    if not n:
        return ""
    rep = n.get("reported") or {}
    ours = agent_file()
    if (rep.get("release_key") or rep.get("release_also")) and rep.get("unsigned_ok") is not True and not agent_sig(ours["digest"]):
        return ("it takes only agent updates " + ("a release signed" if rep.get("release_key") else "signed by a key added at its console")
                + ", and this controller's build is unsigned")
    last = next(iter(jobs_for(node_id=n["id"], n=1, type="self-update")), None)
    if last and last.get("state") == "failed" and last.get("exit_code") == 77 \
            and (last.get("spec") or {}).get("digest") == ours["digest"]:
        return refusal_phrase(last.get("error") or "it refused this build's signature")
    return ""


# What an agent's selfcheck says where file work as the account does not
# hold on its node (the agent's base.FS_REFUSED): that build would refuse
# the work, so the node keeps the agent it runs. Asked again by itself once
# an hour rather than every two minutes: a passing cause has cleared by
# then, and a lasting one is a failed job an hour.
FS_REFUSED = "file work as the account does not hold on this node"
FS_AGAIN_EVERY = 3600


def fs_refused_at(n):
    """When this node last refused the agent this controller ships because
    file work as the account does not hold there; 0 where it did not."""
    last = next(iter(jobs_for(node_id=n["id"], n=1, type="self-update")), None) if n else None
    if last and last.get("state") == "failed" and last.get("exit_code") == 78 and FS_REFUSED in (last.get("error") or "") \
            and (last.get("spec") or {}).get("digest") == agent_file()["digest"]:
        return int(last.get("ended") or 0)
    return 0


def agent_stale(n):
    """"" if this node runs the agent this controller ships, else why that
    matters right now.

    A controller is always newer than or equal to its nodes (it is where
    the agent file comes from), so a mismatch means the node may not
    understand a job this version would send it. Job types and spec fields
    have been added on nearly every phase (system, toolchain, cache-clear,
    compose plans, bb verbs, store listings), and an older agent meets an
    unknown one with a shrug rather than an error. So the rule is: an agent
    that is behind takes nothing but its own update.

    A node ahead of it inside the window (agent_newer) is current: within
    a window nothing is removed, so it works with this controller as one
    on the shipped build does, and the older build would only be refused.
    One from a newer window is held as one from an older is, and said as
    newer.
    """
    if not n or n["kind"] != "agent":
        return ""
    ours = agent_file()
    theirs = (n.get("agent") or {}).get("digest") or ""
    if not ours["digest"] or not theirs or theirs == ours["digest"]:
        return ""
    newer = agent_newer(n)
    if newer == "build":
        return ""
    mine = (n.get("agent") or {}).get("version") or "?"
    if newer == "window":
        return f"{n['name']} runs agent {mine}, newer than this controller works with"
    # One that will not take this build is told what keeps it: a
    # press of Update agent, or a wait for the controller's own, could only
    # be refused there.
    held = held_said(n)
    if held:
        return (f"{n['name']} runs agent {mine} and refuses this controller's "
                f"{'build of ' if mine == ours['version'] else ''}{ours['version']}: {held}")
    if agent_gap(n):
        return (f"{n['name']} runs agent {mine}, too old for this controller to work with: "
                "update it from the Nodes page")
    # Inside the window the controller sends the update by itself: nothing
    # for a person to press, so the line says to try again.
    todo = ("it updates itself once it is idle, so try again shortly" if auto_due(n)
            else first_said(n) if first_holds(n)
            else "press Update agent on its row first")
    if mine == ours["version"]:
        # The same number and a different file: the agent moved without its
        # version constant. Said as such, since "runs 0.6.92 and ships 0.6.92"
        # read as nonsense on a walk (23 Sep).
        return f"{n['name']} runs an older build of agent {mine}: {todo}"
    return f"{n['name']} runs agent {mine} and this controller ships {ours['version']}: {todo}"


def bundle_refused(n, serving=None):
    """What was wrong with the bundle, as the node's own phrase, where it
    reports that it refused the bundle this controller serves now (a node
    that pinned a release key, sent files no key it trusts signed: the
    agent's release.may_keep_bundle). "" where it refused none, or one this
    controller no longer serves: that refusal is of another bundle, and the
    node fetches this one at its next hello. `serving` is the bundle's
    digest where the caller has it already."""
    b = ((n or {}).get("reported") or {}).get("bundle_refused")
    if not isinstance(b, dict) or not b.get("digest"):
        return ""
    if b["digest"] != (serving or bundle_digest()):
        return ""
    # One phrase on a page (the row was a paragraph,
    # with the first characters of the keys the node takes): an agent that
    # sent its whole refusal is read up to where that phrase ended.
    why = str(b.get("why") or "")
    m = re.search(r"\(([^()]{1,200})\), so this node keeps", why)
    why = m.group(1) if m else why.split(", so this node keeps")[0].split(". ")[0]
    return why[:200] or "it is not signed by a key that node trusts"


def bundle_bare(n, serving=None):
    """Why no toolchain or coding agent installs on this node and no session
    starts there, "" where they do:
    it refused the bundle this controller serves (bundle_refused) and
    reports none from before to go on with, a clean machine enrolled to a
    build nobody signed. A job sent there ends at once with nothing to run
    it, so the press that would queue one is refused with this, and the
    pages say it before the press."""
    why = bundle_refused(n, serving)
    if not why or (((n or {}).get("reported") or {}).get("bundle_refused") or {}).get("bare") is not True:
        return ""
    return (f"{n.get('name') or 'this node'} refused this controller's bundle ({why}) and has none from before, "
            "so no toolchain or coding agent installs there and no session starts: its console can allow a build nobody signed (sudo aerieos-agent unsigned on)")


def bundle_attention():
    """The bell's rows for the nodes that refused the bundle this controller
    serves: one a node, for as long as the node reports it and the bundle
    is the same one, so it leaves when the node takes a bundle or the
    bundle moves. The row says what was wrong in the node's one phrase; the
    whole of what the node said (which keys it takes, what its console can
    do) is in its own log and the job's. A node that is away is skipped, as
    for an agent behind."""
    out, serving = [], None
    for n in node_list():
        if n["kind"] != "agent" or not n.get("live") or not ((n.get("reported") or {}).get("bundle_refused") or {}).get("digest"):
            continue
        # Asked once, and only when some node reports a refusal: the digest
        # is a look at every file of the bundle.
        serving = serving or bundle_digest()
        why = bundle_refused(n, serving)
        if not why:
            continue
        # A node on a newer agent than this controller ships (a controller
        # gone back to an older image) refuses its older bundle and keeps
        # working on the newer one it has: that is the node being right,
        # not news, as its agent is not called behind (agent_newer).
        if agent_newer(n) and AGENT_OLDER in why:
            continue
        out.append({"kind": "bundle-refused", "node": n["name"], "id": n["id"], "why": why,
                    "key": f"bundle:{n['id']}@{serving[7:23]}"})
    return out


def session_bundle_due(n):
    """Whether this node's terminals are still to take the bundle this
    controller serves: it runs sessions and is answering, they run another
    bundle, and the node has not refused this one. One that refused it
    goes on with the bundle it has, and waiting changes nothing."""
    if not n or host_only(n) or reachable(n):
        return False
    se = (n.get("reported") or {}).get("session")
    serving = bundle_digest()
    return bool(isinstance(se, dict) and se.get("up") and se.get("bundle") and serving and se["bundle"] != serving
                and not bundle_refused(n, serving))


def session_bundle_wait(nid, ask=None, limit=45, nap=time.sleep):
    """The node, once its terminals run the bundle this controller serves
    or it is plain they will not: asked to check in now (`ask`), it takes
    the new one within a poll, waited for here up to `limit` seconds rather
    than refusing with "try again in a minute". No wait at all for a
    node that is not due one (session_bundle_due), and the wait ends the
    moment it reports that it refused this bundle."""
    n = node(nid)
    if not session_bundle_due(n):
        return n
    if ask:
        ask(nid)
    deadline = time.time() + limit
    while time.time() < deadline:
        nap(0.5)
        n = node(nid)
        if not session_bundle_due(n):
            break
    return n


def agent_gap(n):
    """True when this node's agent is from ANOTHER compatibility window than
    the one this controller ships: 0.3 against 0.4. Inside a window any
    agent works with any controller and being behind is routine; across one
    that promise was never made. An empty window (a node that has not said
    which agent it runs) is never read as a gap."""
    ours = agent_window(agent_file()["version"])
    theirs = agent_window((n.get("agent") or {}).get("version"))
    return bool(ours and theirs and ours != theirs)


def attention(project_nodes):
    """The pinned alerts about nodes, for the bell: computed from the record
    on every poll, so one leaves the moment it stops being true. An agent
    node whose agent is behind (an update is available) or from another
    window (nothing routed to it is promised to work, and the projects on
    it are named). `project_nodes` is {project: node id}."""
    ours = agent_file()
    out = []
    for n in node_list():
        # Only a node that is dialing in: one that is away takes no job for
        # that reason first, and Update agent could not reach it anyway. An
        # alert nobody can act on would sit in the bell until the node came
        # back, which is the opposite of an alert that leaves when it stops
        # being true.
        if n["kind"] != "agent" or not n.get("live") or not agent_stale(n):
            continue
        mine = agent_window((n.get("agent") or {}).get("version") or "")
        auto = bool(mine) and mine == agent_window(ours["version"])
        # Inside a window the controller updates it once the node is idle:
        # the row says so, and says why when its last try failed.
        last = next((j for j in jobs_for(node_id=n["id"], n=5, type="self-update")), None) if auto else None
        # It took the update and went back to the agent it had: said,
        # and no longer the controller's to send by itself.
        back = went_back(n)
        # It takes only a signed release and this build is not one: held, and
        # said, where the row promised an update that was refused each time.
        held = unsigned_refused(n) if auto and not back else ""
        # It trusts none of the keys this build is signed under: held
        # whatever its window, and the row says the way out.
        known, way = build_held(n)
        if way:
            held = known
        # Paused, it is handed nothing, its update included: no promise of
        # one, and the row says what keeps it.
        paused = "paused" if n.get("state") == "draining" else ""
        auto = auto and not back and not held and not paused
        out.append({"kind": "agent", "node": n["name"], "id": n["id"],
                    "from": (n.get("agent") or {}).get("version") or "?",
                    "to": ours["version"], "window": agent_gap(n), "auto": auto, "back": back, "held": held, "way": way,
                    "paused": paused,
                    # Newer than this controller's: from a newer window, or
                    # refusing this build for its age.
                    "newer": agent_newer(n) == "window", "older": AGENT_OLDER in held,
                    "failed": refusal_phrase(last.get("error") or "it failed") if last and last.get("state") == "failed" else "",
                    "projects": sorted(p for p, nid in project_nodes.items() if nid == n["id"])})
    return out


def _vm_guest(g):
    """A VM's guest-agent facts, kept to their shapes."""
    s = lambda k, n: re.sub(r"[^\w .:+()/@-]", "", str(g.get(k) or ""))[:n]
    fs = [[re.sub(r"[^\w ./@-]", "", str(f[0]))[:64], int(f[1]), int(f[2])]
          for f in (g.get("fs") or [])[:16]
          if isinstance(f, list) and len(f) == 3 and all(isinstance(x, int) and x >= 0 for x in f[1:])]
    return {"hostname": s("hostname", 64), "os": s("os", 80), "kernel": s("kernel", 64),
            "ips": [ip for ip in (str(x) for x in (g.get("ips") or [])[:8]) if re.fullmatch(r"[0-9a-fA-F.:]{3,45}", ip)],
            "users": int(g["users"]) if isinstance(g.get("users"), int) and g["users"] >= 0 else 0, "fs": fs}


def floor_mb(floor_gb, total_mb):
    """The room a disk keeps, in MB: the floor, or a tenth of the disk where
    that is less, so a 16 GB VM is not short of room from the day it is
    made."""
    return min(floor_gb * 1024, int((total_mb or 0) * 0.1)) if total_mb else floor_gb * 1024


ROOM_WHAT = {"docker": "Docker's images and build cache", "root": "its root filesystem",
             "data": "its builds and their outputs", "cache": "its build caches"}


def room_short(nid, floor_gb, roles=("docker", "root"), need_mb=0):
    """Why work on `nid` would run out of disk, or "": the first of
    `roles` the node says (a disk, or a store) under the floor, or under
    `need_mb` where that is more (what the project's last build took).
    Docker's for a container build, the data store's for a project's build
    or test. A node that has said none of them is not refused."""
    n = node(nid) or {}
    smp = (n.get("reported") or {}).get("sample") or {}
    disks, stores, totals = smp.get("disks") or {}, smp.get("stores") or {}, smp.get("store_totals") or {}
    for role in roles:
        free, total = disks[role] if role in disks else (stores.get(role), totals.get(role)) if role in stores else (None, None)
        if free is None or not total:
            continue
        keep = floor_mb(floor_gb, total)
        if free >= max(keep, need_mb):
            return ""
        if need_mb > keep:
            return (f"{n.get('name') or nid} has {round(free / 1024, 1)} GB free for {ROOM_WHAT.get(role, role)}, "
                    f"and this space's last build took {round(need_mb / 1024, 1):g} GB: free some first "
                    "(its Storage page says what holds it)")
        return (f"{n.get('name') or nid} has {round(free / 1024, 1)} GB free for {ROOM_WHAT.get(role, role)}, "
                f"under the {round(keep / 1024, 1):g} GB a node keeps for itself: free some first (its Storage page says what holds it)")
    return ""


def homes_full(nid, pct=90):
    """Whether the filesystem holding the accounts' homes on `nid` is past
    `pct` used and a phone there is not running: where the room
    keeper's phones-idle job has something to give back."""
    st = ((node(nid) or {}).get("reported") or {}).get("storage") or {}
    fs = (st.get("homes") or {}).get("fs") or ""
    for f in st.get("filesystems") or []:
        if f.get("path") == fs and f.get("total_mb") and (f.get("used_mb") or 0) * 100 >= pct * f["total_mb"]:
            return any(not p.get("running") for p in st.get("phones") or [])
    return False


# Set by server.py: the floor in GB a build or test on a node is held
# to, 0 for none (Controller settings, Room).
room_floor_gb = lambda: 0  # noqa: E731

# Room on a node, each node's own where its page sets one:
# Controller settings' values are every node's default, so a small board
# and a big server are not held to one number, and Nodes Write on a node
# reaches its own. Each a whole number in its range; none is the default.
ROOM_KEYS = {"room_floor_gb": (1, 1000), "room_mem_pct": (50, 99), "container_mem_gb": (0, 1024)}
ROOM_WORDS = {"room_floor_gb": "disk kept free (GB)", "room_mem_pct": "the memory warning (% in use)",
              "container_mem_gb": "a container's default memory (GB, 0 for none)"}


def room_of(n, key, default):
    """A node's own room setting (`n` its row or its id), or `default`, the
    install's, where it sets none."""
    n = node(n) if isinstance(n, str) and n else n
    v = ((n or {}).get("config") or {}).get(key)
    lo, hi = ROOM_KEYS[key]
    return v if isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi else default


def room_floor_for(n):
    """The disk a node keeps free, in GB: its own, or the install's."""
    return room_of(n, "room_floor_gb", room_floor_gb())


def node_room(principal, node_id, req):
    """A node's own room: each of ROOM_KEYS that `req` names, a
    whole number in its range, or "" or null for the install's again."""
    node_ = node(node_id)
    if not node_:
        return {"error": "no such node"}
    if node_["kind"] != "agent":
        return {"error": "only an agent node has room of its own to set"}
    conf = dict(node_.get("config") or {})
    said = {}
    for k, (lo, hi) in ROOM_KEYS.items():
        if k not in req:
            continue
        v = req.get(k)
        if v is None or v == "":
            conf.pop(k, None)
            said[k] = None
            continue
        try:
            want = None if isinstance(v, bool) else int(str(v).strip())
        except ValueError:
            want = None
        if want is None or not lo <= want <= hi:
            return {"error": f"{ROOM_WORDS[k]} is a whole number from {lo} to {hi}, or none for this install's"}
        conf[k] = want
        said[k] = want
    if not said:
        return {"error": f"room names one of {', '.join(ROOM_KEYS)}"}
    _exec("UPDATE nodes SET config = ? WHERE id = ?", (json.dumps(conf), node_id))
    _touch(node_id, principal, "node-room", said)
    return {"ok": True, "room": {k: conf.get(k) for k in ROOM_KEYS}}


def last_took(project):
    """What the project's last build or test took on its node:
    {workspace, cache (bytes, or None), node, at}, from the room line the
    agent adds to a job's outputs, or {} before one has said."""
    for r in _rows("SELECT node, ended, outputs FROM jobs WHERE project = ? AND type = 'exec' "
                   "AND outputs LIKE '%\"room\"%' ORDER BY ended DESC LIMIT 1", (project,)):
        try:
            outs = json.loads(r["outputs"] or "[]")
        except ValueError:
            return {}
        for o in outs:
            if isinstance(o, dict) and o.get("kind") == "room" and isinstance(o.get("workspace"), int):
                cache = o.get("cache")
                return {"workspace": o["workspace"], "cache": cache if isinstance(cache, int) else None,
                        "node": r["node"], "at": r["ended"]}
    return {}


def room_attention(floor_gb, mem_pct, label=None, vm_pct=90, pool_keep_gb=10):
    """The bell's rows for a node short of room:
    a live agent node whose root filesystem, Docker's or a store has
    less free than `floor_gb`, or whose memory has stayed at `mem_pct` or
    more over its last ten minutes of samples, each the install's where the
    node sets none of its own (room_of). One row per node, naming
    what is short, keyed by that so a dismissal holds until it changes.
    `label` names a store's role for a person."""
    out = []
    for n in node_list():
        if n["kind"] != "agent" or not n.get("live"):
            continue
        smp = (n.get("reported") or {}).get("sample") or {}
        short, seen = [], set()
        fg, mp = room_of(n, "room_floor_gb", floor_gb), room_of(n, "room_mem_pct", mem_pct)
        now = time.time()
        recent_all = [x for x in samples(n["id"]) if (x.get("at") or 0) >= now - 600]
        places = [(r, f, t) for r, (f, t) in (smp.get("disks") or {}).items()]
        places += [(r, f, (smp.get("store_totals") or {}).get(r)) for r, f in (smp.get("stores") or {}).items()]
        for role, free, total in places:
            if free is None or not total or free >= floor_mb(fg, total):
                continue
            # A store on the root filesystem reads the same numbers: said once.
            if (free, total) in seen:
                continue
            seen.add((free, total))
            short.append({"what": (label(role) if label else role), "free_gb": round(free / 1024, 1),
                          "total_gb": round(total / 1024, 1)})
        # ...and its VMs: one whose own disk is `vm_pct` full
        # as its guest agent says, and the pool their disks grow into, under
        # what VM create keeps free there.
        rep = n.get("reported") or {}
        for v in rep.get("vms") or []:
            vn = v["name"].removeprefix("bbvm-")
            # Every filesystem its guest agent names.
            fss = (v.get("guest") or {}).get("fs") or []
            for mount, used, total in fss:
                if total and used * 100 >= total * vm_pct:
                    short.append({"what": f"the VM {vn}'s {'disk' if mount == '/' else mount}",
                                  "free_gb": round((total - used) / 1024, 1), "total_gb": round(total / 1024, 1)})
        # ...and a VM's memory as its balloon says, over the same ten minutes.
        vm_mem = {}
        for x in recent_all:
            for d, (usable, avail) in (x.get("vm_mem") or {}).items():
                if avail:
                    vm_mem.setdefault(d, []).append(100 - usable * 100 / avail)
        for d, pcts in sorted(vm_mem.items()):
            if len(pcts) >= 3 and sum(pcts) / len(pcts) >= mp:
                short.append({"what": f"the VM {d.removeprefix('bbvm-')}'s memory", "used_pct": round(sum(pcts) / len(pcts))})
        pool = rep.get("vm_pool") or {}
        if pool.get("total_mb") and pool.get("free_mb", 0) < pool_keep_gb * 1024 and (pool["free_mb"], pool["total_mb"]) not in seen:
            short.append({"what": "where its VM disks grow", "free_gb": round(pool["free_mb"] / 1024, 1),
                          "total_gb": round(pool["total_mb"] / 1024, 1)})
        recent = [x for x in recent_all if x.get("mem_mb")]
        mem = None
        if len(recent) >= 3:
            pct = sum(x.get("mem_used_mb", 0) / x["mem_mb"] for x in recent) / len(recent) * 100
            if pct >= mp:
                mem = round(pct)
        if short or mem is not None:
            out.append({"kind": "room", "node": n["name"], "id": n["id"], "short": short, "mem": mem,
                        "floor_gb": fg, "key": "room:" + n["id"] + ":" + ",".join(sorted(x["what"] for x in short))
                        + (":mem" if mem is not None else "")})
    return out


def held_attention(uid, admin):
    """The bell's rows for the sessions an outage stopped: one per
    session a node's gates held, each agent's in each slot its own, for that
    session's account or an administrator, keyed by the hold so Dismiss puts
    away this one and not the next. A node that is away is skipped: its
    Resume could not land."""
    out = []
    for n in node_list():
        if n["kind"] != "agent" or not n.get("live"):
            continue
        for h in (n.get("reported") or {}).get("held") or []:
            if not admin and h.get("uid") != uid:
                continue
            agent, slot = str(h.get("agent") or ""), int(h.get("slot") or 1)
            which = f"{h['session']}|{h.get('project', '')}|{agent}|{slot}"
            out.append({"kind": "held", "id": f"{n['id']}|{which}", "node": n["name"], "node_id": n["id"],
                        "project": h.get("project", ""), "session": h["session"], "uid": h.get("uid", ""),
                        "since": h.get("since", 0), "agent": agent, "slot": slot,
                        "key": f"held:{n['id']}|{which}@{h.get('since', 0)}"})
    return out


# An agent behind this controller inside its window is updated by the
# controller itself as soon as its node is idle: an agent that is behind
# takes no job but its own update, so every session's job on that node was
# refused until somebody pressed Update agent, after every controller update.
# Safe to do unasked: the self-update refuses while other jobs run and
# re-execs in place, keeping the node's terminals and sessions. Across a window
# it stays the operator's press, since that one ends the sessions on the node.
AUTO_UPDATE_EVERY = 120
_auto_tried = {}


# Set by server.py: how a node's agent takes this controller's update
# where its own page says nothing (Controller settings, Node agents).
agent_updates = lambda: "auto"  # noqa: E731
# by itself once the node is idle, or at a person's press of Update agent
UPDATE_WAYS = ("auto", "press")


def update_way_of(n):
    """How this node's agent takes a controller's update inside one window:
    the node's own choice where its page sets one, else the install's."""
    own = ((n or {}).get("config") or {}).get("agent_updates")
    if own in UPDATE_WAYS:
        return own
    said = agent_updates()
    return said if said in UPDATE_WAYS else "auto"


def node_agent_updates(principal, node_id, way):
    """A node's own answer to how its agent takes a controller's update:
    one of UPDATE_WAYS, or "" for the install's again."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if n["kind"] != "agent":
        return {"error": "only an agent node has an agent to update"}
    way = str(way or "").strip()
    if way and way not in UPDATE_WAYS:
        return {"error": "how a node's agent is updated is auto (by itself when idle), press (when a person presses), "
                         "or nothing for this install's"}
    conf = dict(n.get("config") or {})
    if way:
        conf["agent_updates"] = way
    else:
        conf.pop("agent_updates", None)
    _exec("UPDATE nodes SET config = ? WHERE id = ?", (json.dumps(conf), node_id))
    _touch(node_id, principal, "node-agent-updates", {"way": way or None})
    return {"ok": True, "way": way, "in_force": update_way_of(node(node_id))}


# One node first (Controller settings, Node agents): with it on, an update
# sent unasked goes to one node, and to the rest once that node has been
# heard on the new agent for FIRST_SETTLE_S, so a build that does not come
# up on a machine meets one machine. Set by server.py: () -> (whether it is
# on, the node picked to go first or "" for whichever is idle first).
agent_first = lambda: (False, "")  # noqa: E731
FIRST_SETTLE_S = 600
# One at a time decides and queues: two nodes idle on the same beat would
# each find no node ahead of it and both go first.
_first_lock = threading.Lock()


# What begins first_wait's answer where nothing more is sent unasked at all.
FIRST_STOPPED = "stopped: "


def first_said(n):
    """first_wait as what a person does about it, the end of a sentence
    about a node behind, or "" where one node first holds nothing."""
    why = first_wait(n)
    if not why:
        return ""
    if why.startswith(FIRST_STOPPED):
        return f"press Update agent on its row ({why[len(FIRST_STOPPED):]})"
    return f"it updates itself once {why}, or press Update agent on its row"


def first_wait(n):
    """Why this node's agent update, sent unasked, waits for another node
    under one node first, as the end of a sentence about it ("it updates
    itself once ..."; after FIRST_STOPPED, why none is sent unasked at
    all), or "" where nothing of that holds it: the setting is
    off, it is the node that goes first, or a node has run this agent for
    FIRST_SETTLE_S. Read from the nodes' own records, so a restart of the
    controller in the middle changes nothing: a node on the agent this
    controller ships says since when (agent.since), and one that took it
    before that was written has had its time."""
    on, pick = agent_first()
    if not on or not n or n.get("kind") != "agent":
        return ""
    ours = agent_file()["digest"]
    if not ours:
        return ""
    others = [x for x in node_list() if x.get("kind") == "agent" and x["id"] != n["id"]]
    # A node it did not start on: nothing more is sent unasked until a
    # person has looked (their press on a row sends it there).
    back = next((x for x in others if went_back(x)), None)
    if back:
        return f"{FIRST_STOPPED}{back['name']} went back from this build, so no node is sent it unasked"
    on_it = [x for x in others if (x.get("agent") or {}).get("digest") == ours]

    def heard(x):
        """How long this node has been heard on the agent shipped, in seconds."""
        ag = x.get("agent") or {}
        return int(ag.get("last_seen") or 0) - int(ag.get("since") or 0)
    if any(heard(x) >= FIRST_SETTLE_S for x in on_it):
        return ""
    # One is on it and still inside its ten minutes: answering, or gone
    # quiet since it took it, which is what this waits to see.
    settling = next((x for x in on_it if x.get("live")), None) or next(iter(on_it), None)
    if settling:
        mins = FIRST_SETTLE_S // 60
        if not settling.get("live"):
            return f"{settling['name']} answers again and has run the new agent {mins} minutes: it went quiet after taking it"
        return f"{settling['name']} has run the new agent {mins} minutes ({max(1, -(-(FIRST_SETTLE_S - heard(settling)) // 60))} to go)"
    taking = _rows("SELECT node FROM jobs WHERE type = 'self-update' AND state IN ('queued', 'assigned', 'running') "
                   "AND node != ? LIMIT 1", (n["id"],))
    if taking:
        who = next((x["name"] for x in others if x["id"] == taking[0]["node"]), "another node")
        return f"{who} has taken it first and run it {FIRST_SETTLE_S // 60} minutes"
    # Nobody has it yet: the node picked goes first, or this one where none
    # is picked or the one picked is no longer a node here.
    first = next((x for x in others if x["id"] == pick), None) if pick and pick != n["id"] else None
    if first:
        away = "" if first.get("live") and first.get("state") == "online" else (
            ", which is paused" if first.get("live") else ", which is not answering")
        return f"{first['name']} has taken it first{away}"
    return ""


def _update_again(nid):
    """What follows an update a busy node refused: inside the window the
    controller asks again by itself once the node is idle (auto_update), and
    across one it is a person's press."""
    n = node(nid)
    mine = agent_window(((n or {}).get("agent") or {}).get("version") or "")
    if mine and mine == agent_window(agent_file()["version"]) and not went_back(n) and update_way_of(n) == "auto":
        return "asked again once the node is idle"
    return "not retried; press Update agent again when they finish"


def first_leads(n):
    """What the node that took this agent first says while the rest wait for
    it under one node first: how many are sent it after, and in how many
    minutes; "" where it is not that node or none waits. The other half of
    first_wait: a person on the first node's page otherwise reads nothing
    of what hangs on it."""
    on, _ = agent_first()
    ag = (n or {}).get("agent") or {}
    ours = agent_file()["digest"]
    if not on or not n or n.get("kind") != "agent" or not ours or ag.get("digest") != ours:
        return ""
    heard = int(ag.get("last_seen") or 0) - int(ag.get("since") or 0)
    if heard >= FIRST_SETTLE_S:
        return ""
    named = n["name"] + " has run the new agent"
    # (a node already on this agent waits for nobody: the node sent it after
    # the first one read as first too, with the first one waiting for it)
    waits = sum(1 for x in node_list() if x.get("kind") == "agent" and x["id"] != n["id"]
                and (x.get("agent") or {}).get("digest") != ours and first_holds(x).startswith(named))
    if not waits:
        return ""
    mins = max(1, -(-(FIRST_SETTLE_S - heard) // 60))
    return (f"first on this agent: {waits} more {'node is' if waits == 1 else 'nodes are'} "
            f"sent it once this one has run it {mins} more {'minute' if mins == 1 else 'minutes'}")


def auto_due(n):
    """Whether the controller sends this node's agent update by itself once
    the node is idle: what auto_update queues, and what a line that says a
    node is behind reads to say whether a person has anything to press."""
    # One node first: the rest wait for the one that took it.
    return auto_own(n) and not first_wait(n)


def first_holds(n):
    """first_wait's answer where one node first is all that keeps this
    node's update from being sent by itself, else "": a node kept for a
    press, paused or refusing the build waits for a person, not for a node."""
    return first_wait(n) if auto_own(n) else ""


def auto_own(n):
    """auto_due but for one node first: whether this node, by its own
    record, is one the controller sends its agent update to unasked."""
    # The same window, known on both sides: a version that names none (the
    # suite's stub) is never a gap, but it is no proof of one either.
    mine = agent_window(((n or {}).get("agent") or {}).get("version") or "")
    if not mine or mine != agent_window(agent_file()["version"]):
        return False
    # An administrator keeps it for a person's press, on this node's page or
    # for every node (Controller settings): nothing is sent unasked.
    if update_way_of(n) != "auto":
        return False
    # Draining or disabled, it is handed nothing, its update included.
    if n.get("state") != "online":
        return False
    # A build this node went back from is a person's to send again:
    # no loop of update, fail and go back.
    if went_back(n):
        return False
    # ...and so is one this node refuses for want of a release's signature,
    # or for the key it is signed under: asked again it answers the same, a
    # failed job every two minutes.
    if build_refused(n) or unsigned_refused(n):
        return False
    return time.time() - fs_refused_at(n) >= FS_AGAIN_EVERY


def auto_update(nid):
    """Queue the self-update of an idle node whose agent is behind inside the
    window, at most once every AUTO_UPDATE_EVERY seconds per node (a busy
    refusal is asked again on a later idle beat). The job, or None."""
    n = node(nid)
    if not n or n["kind"] != "agent" or not agent_stale(n) or not auto_due(n):
        return None
    if time.time() - _auto_tried.get(nid, 0) < AUTO_UPDATE_EVERY:
        return None
    with _first_lock:
        return _auto_send(nid)


def _auto_send(nid):
    """auto_update's second half, one node at a time (one node first reads
    what the node before it queued)."""
    n = node(nid)
    if not n or not auto_due(n):
        return None
    # Idle is nothing handed out or running, as the gate that hands the
    # update over counts it (_update_gate). A job only queued does not keep
    # the update back: a node behind is handed nothing but its update, so
    # a job left queued across a controller's update and the update each
    # waited for the other. The update goes first and the job after it.
    if _rows("SELECT 1 FROM jobs WHERE node = ? AND state IN ('assigned', 'running') LIMIT 1", (nid,)):
        return None
    _auto_tried[nid] = time.time()
    r = node_update_agent("system:auto-update", nid)
    return r if r.get("ok") else None


def node_update_agent(principal, node_id):
    """Queue the self-update for a node's agent: the file this controller
    serves, named by digest so the node can never be handed anything else
    (door 4). The agent replaces itself in place and re-execs, so nothing on
    the node restarts and no running job is interrupted; it refuses while
    other jobs run. The operator presses it, and auto_update does inside a
    window once the node is idle."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if n["kind"] != "agent":
        return {"error": "only an agent node has an agent to update"}
    ours = agent_file()
    if not ours["digest"]:
        return {"error": "this controller ships no agent"}
    if (n.get("agent") or {}).get("digest") == ours["digest"]:
        return {"ok": True, "current": True, "version": ours["version"]}
    # Not sent where the node would refuse it: the job could only
    # fail there, and its failure said less than this.
    held = held_said(n)
    if held:
        return {"error": f"{n['name']} refuses this controller's agent: {held}"}
    # One already on its way is the one: a second press, or a press beside
    # the controller's own, queued the same update twice, and the second
    # reached the node after the first had replaced its agent.
    for j in jobs_for(node_id=node_id, n=10, active=True):
        if j.get("type") == "self-update" and (j.get("spec") or {}).get("digest") == ours["digest"]:
            return {"ok": True, "job": j["id"], "queued": True}
    r = job_add(principal, {"node": node_id}, "self-update",
                {"digest": ours["digest"], "version": ours["version"], "timeout": 300,
                 # A person's press sends again a build the node went back from.
                 **({"again": True} if principal != "system:auto-update" else {}),
                 **({"sig": agent_sig(ours["digest"])} if agent_sig(ours["digest"]) else {}),
                 **agent_release_keys(), **agent_spare_said()})
    if r.get("ok"):
        audit(principal, "node-update-agent", node_id, {"to": ours["digest"]})
    return r


def agent_shipped():
    """What this controller ships, for the row's comparison: digest and
    version only; the body is the download verb's."""
    f = agent_file()
    return {"digest": f["digest"], "version": f["version"]}


def agent_release_keys():
    """The release keys this build carries, named beside every agent update
    it sends (the spec's release_keys, and the hello's): a node that has
    pinned no key pins them on the first update whose signature is under
    one of them (the agent's release.first_pin), and a node that has any
    key reads none of this. {} while the build names none. Named and not
    vouched for: this side checks nothing here either."""
    keys = enrollscript.release_keys()
    return {"release_keys": keys} if keys else {}


def agent_spare_said():
    """The release key's signed word for its spare, where this build's
    agent.sig carries one (tools/sign-agent.py writes it when the release
    key itself signs the build), passed on beside every agent update and in
    every hello as release_spare_sig: {"key": the spare, "build": the
    build that said it, "build_sig": the signature over both}. A node that
    pinned the release key and no spare pins the spare on it, when the
    signature is the key's it pinned and the build is not below its own
    agent's (the agent's release.spare_pin); every other node reads none
    of it. {} for a build with none, and for a statement that names no
    build. Passed on as it is, less anything else beside it: this side
    holds no key and checks nothing, and its own word adds no key anywhere."""
    try:
        said = json.loads((AGENT_DIR / "agent.sig").read_text()).get("spare")
    except (OSError, ValueError, AttributeError):
        return {}
    if not isinstance(said, dict):
        return {}
    key, build, bsig = str(said.get("key") or "").lower(), said.get("build"), str(said.get("build_sig") or "").lower()
    if not re.fullmatch(r"[0-9a-f]{64}", key) or not isinstance(build, int) or isinstance(build, bool) or build < 0 \
            or not re.fullmatch(r"[0-9a-f]{128}", bsig):
        return {}
    return {"release_spare_sig": {"key": key, "build": build, "build_sig": bsig}}


def agent_carried():
    """What an enrollment made now carries of the agent (enrollscript.pins):
    the digest this controller ships, and the release's signature over it
    where its build made one. The provisioner holds the agent it fetches to
    them, so the first agent is no more this controller's word at the
    moment it is fetched than a later update is."""
    digest = agent_file()["digest"]
    return {"digest": digest, "sig": agent_sig(digest) if digest else ""}


def enroll_pins(controller=""):
    """What a token-only enrollment carries beside the token, as the Enroll
    script does (enrollscript.pins): the words each of the Nodes page's
    commands ends with. `provisioner` is for provision-linux.sh: the
    release key the node pins, and the digest and
    the signature the agent it fetches is held to. `agent` is for the agent
    fetched and enrolled by hand, which pins the key; nothing holds that
    file to anything but the person who fetched it. `words` is the first,
    a word each, for a shell (aerie nodes enroll-token --pins).

    With `controller`, the address the page reached this controller by,
    the commands name it as the Enroll script would (tls_reach): `url` is
    the address to name, https where this controller's own port answers a
    handshake there, `curl` the options each fetch takes to hold it to the
    controller's key, and the pin joins the provisioner's and the agent's
    words. `words` stays as it was: a shell that names its own address
    (the controller's own node, over the loopback) gets no pin for it."""
    words = enrollscript.pins(agent_carried())
    out = {"provisioner": " ".join(words), "words": words,
           "agent": " ".join(words[:2]) if words[:1] == ["--release-key"] else ""}
    if controller:
        url, pin = tls_reach(controller)
        reach = enrollscript.reach_words(url, pin)
        out.update({"url": reach["url"], "curl": reach["curl"],
                    "provisioner": " ".join(x for x in (out["provisioner"], reach["provisioner"]) if x),
                    "agent": " ".join(x for x in (out["agent"], reach["agent"]) if x)})
    return out


def agent_sig_key():
    """The key this build's agent is signed under, as agent.sig names it,
    or "" for a build with no signature over the agent it ships."""
    if not agent_sig():
        return ""
    try:
        key = str(json.loads((AGENT_DIR / "agent.sig").read_text()).get("key") or "").lower()
    except (OSError, ValueError, AttributeError):
        return ""
    return key if re.fullmatch(r"[0-9a-f]{64}", key) else ""


def build_taken(n):
    """(ok, words): whether this node takes the build this controller
    ships, in one phrase with no key in it. Read off what the node reports
    of its console's trust (the release key, its spare and the keys added
    there, each by its first characters, and whether unsigned builds are
    allowed) and the key this build's signature is under: what Test says
    beside its round trip, which proves the channel and nothing of this."""
    rep = (n or {}).get("reported") or {}
    pins = [str(k) for k in (rep.get("release_key"), rep.get("release_spare")) if k]
    also = [str(k) for k in rep.get("release_also") or [] if isinstance(k, str) and k]
    if not pins and not also:
        return True, "takes whatever this controller sends: no key is pinned there"
    by = agent_sig_key()[:16]
    who = ""
    if by and rep.get("release_key") and by == str(rep["release_key"]):
        who = "the release key"
    elif by and by in pins:
        who = "the release key's spare"
    elif by and by in also:
        who = "a key added at its console"
    if who:
        return True, f"takes this controller's builds, signed by {who}"
    if rep.get("unsigned_ok") is True:
        return True, "takes this controller's builds unchecked: its console allows unsigned builds"
    return False, "will not take this controller's builds: " + ("they are signed by a key it does not trust" if by else "they are unsigned")


# What keeps a node from the build this controller ships, in a few words
# with no key in them, and the one thing a person does about it: said after
# the first by the lines that say the node is behind.
BUILD_UNSIGNED = "the build is unsigned"
BUILD_OTHER_KEY = "it trusts a different key than the one this build is signed under"
WAY_ENROLL = "its Enroll script, run again on that machine, pins this controller's key"
WAY_CONSOLE = "that machine's own console can trust this build's key"


def build_held(n):
    """(why, way): what keeps this node from taking the build this
    controller ships, in a few words, and the way out as one phrase; ("",
    "") where nothing is known to keep it. Read off what the node reports
    of its console's trust (build_taken). An unsigned build is refused by
    a node that checks signatures and does not allow unsigned builds at its
    console, and has no way said here. A signed one is refused by a node
    that trusts keys, none of them the one the build is signed under: a
    node moved between a controller somebody built and a release's, either
    way round. Its Enroll script pins the keys this build names
    (enrollscript.release_keys) and keeps the ones added at its console
    (the agent's cli.py), so it is the way out where the build is signed
    under one of those; under any other key, the trust is that machine's
    console's to give.

    Not known to be refused: a node that holds the release key and no
    spare, sent a build its spare signed with the release key's own word
    for that spare beside it, which pins the spare during the update (the
    agent's take_spare); and a signature whose key this build does not
    name. A signature a node did not accept for any other reason is held
    after its answer (unsigned_refused)."""
    if build_taken(n)[0]:
        return "", ""
    if not agent_sig():
        return BUILD_UNSIGNED, ""
    by = agent_sig_key()
    if not by:
        return "", ""
    rep = (n or {}).get("reported") or {}
    said = agent_spare_said().get("release_spare_sig") or {}
    if rep.get("release_key") and not rep.get("release_spare") and said.get("key") == by:
        return "", ""
    return BUILD_OTHER_KEY, WAY_ENROLL if by in enrollscript.release_keys() else WAY_CONSOLE


def build_refused(n):
    """What keeps this node from taking the build this controller ships, in
    a few words, or "" where nothing is known to: what the lines that say a
    node is behind say in place of Update agent, which that node could only
    refuse (build_held, whose way out those lines say after it)."""
    return build_held(n)[0]


def held_said(n):
    """build_held as one phrase, the way out after a semicolon where there
    is one: what a refusal says after the node's name."""
    why, way = build_held(n)
    return f"{why}; {way}" if way else why


def agent_sig(digest=None):
    """The release's signature over the agent this controller ships, where
    its build made one (scripts/agent/agent.sig, tools/sign-agent.py), or
    "": a node that pinned the release key takes the update only with it
    (the agent's release.py). Passed on as it is: this side holds no key
    and checks nothing, since the node is the one that must not take this
    controller's word."""
    digest = digest or agent_file()["digest"]
    try:
        d = json.loads((AGENT_DIR / "agent.sig").read_text())
    except (OSError, ValueError):
        return ""
    sig = str(d.get("sig") or "") if isinstance(d, dict) and d.get("digest") == digest else ""
    return sig if re.fullmatch(r"[0-9a-f]{128}", sig) else ""


# What a build command obviously needs, by the tool it invokes. Only the
# unambiguous ones: a `make` or a `./build.sh` says nothing about its
# toolchain, and guessing at those would refuse builds that would have
# worked. Keys are what the census reports (agent `_toolchains`).
NEEDS = {
    "gradlew": "java", "gradle": "java", "mvn": "java", "javac": "java",
    "flutter": "flutter", "dotnet": "dotnet", "cargo": "rust", "rustc": "rust",
    "go": "go", "swift": "swift", "swiftc": "swift",
    "npm": "node", "npx": "node", "yarn": "node", "pnpm": "node", "node": "node",
    "sdkmanager": "android-sdk", "adb": "android-sdk", "apksigner": "android-sdk",
    "bundletool": "android-sdk", "emulator": "emulator",
}


def toolchain_for(argv):
    """The toolchain a command visibly needs, or "". Reads every word, so
    `sh -c './gradlew assembleDebug'` and a bare `gradle` both answer."""
    for word in argv or []:
        w = str(word).strip().strip("'\"")
        for part in re.split(r"[\s;&|]+", w):
            base = part.rsplit("/", 1)[-1]
            if base in NEEDS:
                return NEEDS[base]
    return ""


def toolchain_gap(node_id, argv):
    """"" if this node can plausibly run this command, else the toolchain
    it is missing. Only ever answers about a tool the command NAMES and the
    node's census does not report: an unknown build script is not refused,
    and a node that has never dialed in is not judged."""
    want = toolchain_for(argv)
    if not want:
        return ""
    n = node(node_id)
    if not n or n["kind"] != "agent":
        return ""
    tc = (n.get("reported") or {}).get("toolchains")
    if not isinstance(tc, dict) or not tc:
        return ""                       # nothing reported yet: not a verdict
    if tc.get(want):
        return ""
    # Refusing on evidence that can be ten minutes old, so the node is asked
    # for a fresh census and the caller is told how old this one was. The
    # alternative is what the operator met: a command refused, the identical
    # retry allowed, and nothing on screen to explain the difference.
    ask_hello(node_id)
    return want


def census_age(node_id):
    """How many seconds old this node's census is, or None when it has never
    sent one. What a refusal quotes, so "it worked a minute ago" has an
    answer other than a shrug."""
    n = node(node_id)
    at = ((n or {}).get("reported") or {}).get("at")
    return int(time.time()) - int(at) if at else None


def node_runner_label(node_id):
    """The label that pins a workflow's runs-on to THIS node's runner: its
    own name, cleaned the way runner_labels_for cleans it.

    "" when the node has no runner installed or asked for: advising a
    runs-on that nothing answers is the "Waiting for a runner" strand this
    exists to prevent, and an empty answer is how the caller knows to say
    nothing rather than to say something wrong.
    """
    n = node(node_id)
    if not n:
        return ""
    if not (any(r.get("installed") for r in runners_reported(n))
            or any(r.get("want") for r in runners_of(n).values())):
        return ""
    return re.sub(r"[^A-Za-z0-9._-]", "-", n["name"])[:40]


def runner_labels_known():
    """Every label a runner in the registry carries, reported or wanted, for
    the lint that checks a workflow's runs-on against what exists."""
    out = set()
    for n in node_list():
        for r in runners_reported(n):
            out.update(r.get("labels") or [])
        for r in runners_of(n).values():
            if r.get("want"):
                out.update(r.get("labels") or [])
    return sorted(out)


def node_in_use(n):
    """Why a node cannot be disabled or un-enrolled now:
    its Claude sessions and the containers running there, which the
    person ends and brings down first. "" when it is quiet."""
    rep = n.get("reported") or {}
    # The sessions the card lists: an account's (u_<uid>~name), the way
    # server._SESS_OWNER reads them. The node's tmux may hold others (the
    # harness's own, somebody's shell), which are not AerieOS's to end.
    sessions = [s for s in (rep.get("sessions") or []) if isinstance(s, dict)
                and re.match(r"^u_[0-9a-f]{8}~", str(s.get("name") or ""))]
    containers = list((rep.get("published") or {}).keys())
    bits = []
    if sessions:
        bits.append(f"{len(sessions)} session{'s' if len(sessions) != 1 else ''} running there (end them on the Sessions card)")
    if containers:
        bits.append(f"{len(containers)} container{'s' if len(containers) != 1 else ''} running there "
                    f"({', '.join(str(c) for c in containers[:4])}{', …' if len(containers) > 4 else ''}; Down on the Containers page)")
    return " and ".join(bits)


def node_uninstall(principal, node_id, rings=None):
    """Take AerieOS off a node from its row: a system job the agent
    answers by deregistering its runners and starting bb-sandbox uninstall
    detached, after which nothing of AerieOS's is left on the machine
    but docker, the packages and the shares' contents. The node is retired
    when the job succeeds (job_result), so the row leaves every list the
    way Remove's does."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if n.get("kind") != "agent":
        return {"error": "only an agent node can be uninstalled from here"}
    if not (n.get("reported") or {}).get("sandbox"):
        return {"error": "only a node provisioned as an AerieOS sandbox can be uninstalled from here"}
    busy = node_in_use(n)
    if busy:
        return {"error": f"{n['name']} is in use: {busy} first"}
    rings = {k: bool((rings or {}).get(k)) for k in ("stores", "configured", "doors")}
    return _queue_system(principal, n, "uninstall", rings, 900, "node-uninstall")


# How long a node locked down may still take its lockdown job and say how
# it went: past this its credential is revoked whether or not it answered.
LOCKDOWN_GRACE_S = 300


def lockdown_over(n):
    """Whether a node was locked down and its grace has run out."""
    at = ((n.get("config") or {}).get("lockdown") or {}).get("at") or 0
    return bool(at) and n.get("state") != "retired" and time.time() - at > LOCKDOWN_GRACE_S


# The features a node's Features section installs and removes, as
# bb-sandbox's FEATURE_IDS and the agent's census name them.
FEATURES = ("vmhost", "firewall", "iommu", "storage", "shares", "ups", "gpuvm")
FEATURE_NAMES = {"vmhost": "VM host", "firewall": "the hosting firewall", "iommu": "the IOMMU", "gpuvm": "the NVIDIA card to a VM",
                 "storage": "storage", "shares": "shares", "ups": "the UPS"}
# The installed edition's own: on the controller's own machine alone.
OWN_FEATURES = ("storage", "shares", "ups")


def node_feature(principal, node_id, fid, op):
    """Install or remove one of a node's features: a system job the
    agent answers with bb-sandbox's own feature install, the one the enroll
    script's flag ran, so a feature not picked at enrollment is added from
    the node's page afterwards. Refused here with the reason the page
    shows, before a job could only fail."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if fid not in FEATURES or op not in ("install", "remove"):
        return {"error": f"no such feature verb: {op} {fid}"}
    name = FEATURE_NAMES[fid]
    # The installed edition's parts are the controller's own
    # machine's, before any other gate: another node is told whose they are.
    if fid in OWN_FEATURES and not own_machine(n):
        return {"error": f"{name} is the controller's own machine's (the installed edition's part): {n['name']} is another node"}
    # The controller's own machine takes VM host too: there
    # the VMs run through the root agent and the jobs account stays out of
    # libvirt's group, which is root on that machine.
    rep = n.get("reported") or {}
    if n.get("kind") != "agent" or not rep.get("administers"):
        return {"error": f"{n['name']} was not provisioned as a managed node with its agent as root, so {name} cannot be "
                         "installed or removed from here"}
    fe = rep.get("features") or {}
    why = _reachable(n)
    if why:
        return {"error": why}
    if op == "install" and fid == "vmhost" and (fe.get("vmhost") or {}).get("nokvm") == "kernel":
        return {"error": f"{n['name']}'s running kernel was built without KVM (openSUSE's minimal kernel-default-base "
                         "is one): install its full kernel (kernel-default), restart the machine, then VM host"}
    if op == "install" and fid == "vmhost" and (fe.get("vmhost") or {}).get("waits") == "pool":
        return {"error": f"VM host waits for {n['name']}'s system pool, where its VMs are kept: finish first setup "
                         "(a pool made or adopted on the Storage page), then install it"}
    if op == "install" and fid == "vmhost" and not (fe.get("vmhost") or {}).get("kvm"):
        return {"error": f"{n['name']} has no /dev/kvm, so VMs would run in software, tens of times slower: on a VM, "
                         "its host passes virtualization through (CPU mode host-passthrough, nested KVM on)"}
    # The card to a VM wants a card: the census names one.
    if fid == "gpuvm" and op == "install" and not rep.get("gpu_card"):
        return {"error": f"no NVIDIA card on {n['name']} (none in what it reported), so there is no card to give a VM"}
    if fid == "iommu" and not str(rep.get("arch") or "").startswith(("x86_64", "amd64")):
        return {"error": f"the IOMMU switch is for an Intel or AMD machine; {n['name']} is {rep.get('arch') or 'another architecture'}"}
    if op == "install" and fid == "firewall" and not (n.get("config") or {}).get("host_only"):
        return {"error": "the hosting firewall is for a hosting-only node: it would shut the ports the controller "
                         "reaches sessions on"}
    # ...and one whose machine runs no sessions: the switch alone leaves the
    # session account and its ports, which the machine's helper then refused
    # with exit 1 after the job had been queued.
    if op == "install" and fid == "firewall" and ((n.get("reported") or {}).get("session") or {}).get("up"):
        return {"error": "this machine still runs sessions, so the firewall would shut the ports the controller "
                         "reaches them on: it is for a node enrolled hosting-only (Enroll node, sessions off)"}
    return _queue_system(principal, n, "feature", {"id": fid, "op": op}, 1800, "node-feature", {"id": fid, "op": op})


def node_storage_snapshot(principal, node_id, req):
    """A snapshot of a pool on the controller's own machine:
    taken now (and the oldest of its kind pruned past what is kept), a
    dataset rolled back to one (its name typed again), or one destroyed;
    a system job on its node. The schedules are the Schedules page's, made
    from the Storage page."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if not own_machine(n):
        return {"error": "snapshots are taken on the controller's own machine (the installed edition's Storage page)"}
    rep = n.get("reported") or {}
    if n.get("kind") != "agent" or not rep.get("administers"):
        return {"error": f"{n['name']}'s agent is not root on a managed machine, so it cannot take a snapshot"}
    if not ((rep.get("features") or {}).get("storage") or {}).get("zfs"):
        return {"error": "no zfs on the machine yet: install Storage on its Features section first"}
    action = str(req.get("snapshot") or "")
    pool = str(req.get("pool") or "").strip()
    if action not in ("take", "rollback", "destroy"):
        return {"error": "a snapshot action is take, rollback or destroy"}
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,30}", pool) or pool not in {p.get("name") for p in rep.get("pools") or [] if isinstance(p, dict)}:
        return {"error": f"{pool or 'nothing'} is not a pool {n['name']} lists"}
    cfg = {"snapshot": action, "pool": pool}
    if action == "take":
        kind = str(req.get("kind") or "manual")
        try:
            keep = int(req.get("keep") if req.get("keep") is not None else 10)
        except (TypeError, ValueError):
            keep = 0
        if kind not in ("hourly", "daily", "weekly", "manual") or not 1 <= keep <= 200:
            return {"error": "a snapshot has a kind (hourly, daily, weekly, manual) and keeps 1 to 200 of it"}
        cfg.update(kind=kind, keep=keep)
    else:
        name = str(req.get("name") or "")
        dataset = str(req.get("dataset") or pool)
        if not re.fullmatch(r"bb-(hourly|daily|weekly|manual)-\d{8}-\d{4}", name) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,30}(/[A-Za-z0-9_.-]{1,64}){0,8}", dataset) \
                or dataset.split("/", 1)[0] != pool:
            return {"error": "a snapshot is named bb-KIND-DATE-TIME on a dataset of the pool"}
        cfg.update(name=name, dataset=dataset)
        if action == "rollback":
            if str(req.get("confirm") or "") != name:
                return {"error": "rolling back takes the snapshot's name typed again: everything since it is gone"}
            cfg["confirm"] = name
    why = _reachable(n)
    if why:
        return {"error": why}
    return _queue_system(principal, n, "storage-snapshot", cfg, 900, "storage-snapshot", cfg)


ARRAY_ACTIONS = ("create", "add", "replace", "sync", "scrub", "check", "verify", "takeover", "mover", "moves", "destroy")
# A share's places on an array taken over: where its new files land,
# and the mover's from and to; a pool by name, or the array.
MOVE_SHARE = re.compile(r"(?=.{1,63}$)[A-Za-z0-9][A-Za-z0-9_.-]*(?: [A-Za-z0-9_.-]+)*")
MOVE_PLACE = re.compile(r"array|[a-z][a-z0-9_-]{0,31}")


def moves_cfg(raw, pools):
    """Each share's places as the agent takes them, [{share, land, from,
    to}], or an error: land a pool of `pools` or the array, the mover's from
    and to both one of those and different, or both empty (it leaves the
    share be). As the agent's array.moves_of holds them again."""
    if not isinstance(raw, list) or len(raw) > 128:
        return None, "each share's places are a list of at most 128"
    out = {}
    for x in raw:
        x = x if isinstance(x, dict) else {}
        s = str(x.get("share") or "")
        land, frm, to = (str(x.get(k) or "") for k in ("land", "from", "to"))
        if not MOVE_SHARE.fullmatch(s):
            return None, f"{s or 'a share'}: not a share's name"
        for w in (land, frm, to):
            if w and (not MOVE_PLACE.fullmatch(w) or (w != "array" and w not in pools)):
                return None, f"{s}: {w} is not a pool in front of the data disks ({', '.join(pools) or 'none'}) or the array"
        if not land:
            return None, f"{s}: where its new files land is a pool or the array"
        if bool(frm) != bool(to) or (frm and frm == to):
            return None, f"{s}: the mover takes files from one place to another, or is off"
        out[s] = {"share": s, "land": land, "from": frm, "to": to}
    return list(out.values()), ""
ARRAY_POLICIES = ("mfs", "lfs", "epmfs", "ff")
ARRAY_LONG = 86400


def _disk_ids(known, names):
    """Each named disk as the census showed it to the person (its by-id link
    and serial), for the agent to hold the name to: a kernel name can move
    to another disk between the pick and the job (a stick plugged in, a
    reboot), and the wipe would land on whichever disk took it."""
    return {d: {"by_id": str(known[d].get("by_id") or ""), "serial": str(known[d].get("serial") or "")}
            for d in names if d in known}

def _adopted_pools(ad):
    """The adopted pools by name, from the census's adopted mounts."""
    return [str(m.get("where") or "").rsplit("/", 1)[-1] for m in ad.get("mounts") or []
            if isinstance(m, dict) and m.get("where") and not re.fullmatch(r"/mnt/disk\d+", str(m.get("where")))]


def node_storage_array(principal, node_id, req):
    """The array on the controller's own machine: made of
    data disks and one or two parity disks, a disk added or a slot's disk
    replaced, SnapRAID's sync, scrub and check run now, or the array
    destroyed (the word typed again; the disks keep their files); a system
    job on its node, each argument checked here and again there, every
    disk one the census lists, a parity disk at least as large as the
    largest data disk. The schedules are the Schedules page's, made from
    the Storage page."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if not own_machine(n):
        return {"error": "the array is the controller's own machine's (the installed edition's Storage page); another node's disks are its own"}
    rep = n.get("reported") or {}
    if n.get("kind") != "agent" or not rep.get("administers"):
        return {"error": f"{n['name']}'s agent is not root on a managed machine, so it cannot make an array"}
    sto = (rep.get("features") or {}).get("storage") or {}
    if not (sto.get("mergerfs") and sto.get("snapraid")):
        return {"error": "no mergerfs or SnapRAID on the machine yet: install Storage on its Features section first"}
    action = str(req.get("array") or "")
    if action not in ARRAY_ACTIONS:
        return {"error": f"an array action is one of {', '.join(ARRAY_ACTIONS)}"}
    known = {d["name"]: d for d in rep.get("disks") or [] if isinstance(d, dict)}
    have = rep.get("array") if isinstance(rep.get("array"), dict) else {}
    cfg = {"array": action}

    def disks_ok(names):
        for d in names:
            if d not in known:
                return f"{d} is not a disk {n['name']} lists"
            if known[d].get("system"):
                return f"{d} is the system disk, which never goes into the array"
        return ""
    if action == "create":
        data = [str(x) for x in (req.get("data") or []) if isinstance(x, str)]
        parity = [str(x) for x in (req.get("parity") or []) if isinstance(x, str)]
        fs, policy = str(req.get("fs") or "xfs"), str(req.get("policy") or "mfs")
        if have.get("data"):
            return {"error": "an array is on the machine already: add to it, or destroy it first"}
        if fs not in ("xfs", "btrfs") or policy not in ARRAY_POLICIES:
            return {"error": "a filesystem is xfs or btrfs and a policy one of mfs, lfs, epmfs, ff"}
        if not 1 <= len(data) <= 24 or not 1 <= len(parity) <= 2 or len(set(data + parity)) != len(data) + len(parity):
            return {"error": "an array takes 1 to 24 data disks and 1 or 2 parity disks, each once"}
        why = disks_ok(data + parity)
        if why:
            return {"error": why}
        biggest = max(int(known[d].get("size_mb") or 0) for d in data)
        small = [p for p in parity if int(known[p].get("size_mb") or 0) < biggest]
        if small:
            return {"error": f"a parity disk is at least as large as the largest data disk; {', '.join(small)} is smaller"}
        cfg.update(data=data, parity=parity, fs=fs, policy=policy, wipe=req.get("wipe") is True,
                   ids=_disk_ids(known, data + parity))
    elif action in ("add", "replace"):
        new = str(req.get("new" if action == "replace" else "disk") or "")
        if not have.get("data"):
            return {"error": "no array on the machine yet"}
        why = disks_ok([new]) if new else "which disk?"
        if why:
            return {"error": why}
        if action == "replace":
            which = str(req.get("which") or "")
            slots = {f"d{x['slot']}" for x in have.get("data") or []} | {f"p{x['slot']}" for x in have.get("parity") or []}
            if which not in slots:
                return {"error": f"replace takes the slot to replace, one of {', '.join(sorted(slots))}"}
            cfg.update(which=which, new=new, wipe=req.get("wipe") is True, ids=_disk_ids(known, [new]))
        else:
            cfg.update(disk=new, wipe=req.get("wipe") is True, ids=_disk_ids(known, [new]))
    elif action == "destroy":
        if not have.get("data"):
            return {"error": "no array on the machine yet"}
        if str(req.get("confirm") or "") != "array":
            return {"error": "destroying the array takes the word array typed again"}
        cfg["confirm"] = "array"
    elif action == "takeover":
        # An adopted array taken over as SnapRAID's: what was
        # adopted, its parity disk on the machine; a dry run first.
        ad = rep.get("adopted") if isinstance(rep.get("adopted"), dict) else {}
        if have.get("data"):
            return {"error": "an array is on the machine already"}
        if not (ad.get("mounts") or []):
            return {"error": "nothing is adopted on the machine: adopt the old system's disks first"}
        if ad.get("taken"):
            return {"error": "the adopted array is taken over already"}
        why = _degraded_why("taking the array over formats the old parity, which holds their only copy") or _takeover_gaps_why(ad)
        if why:
            return {"error": why}
        cfg["dry"] = req.get("dry") is True
        if not cfg["dry"] and str(req.get("confirm") or "") != "parity":
            return {"error": "taking the array over overwrites the old parity: it takes the word parity typed"}
        if not cfg["dry"]:
            # The agent asks for the word itself, as destroy's does.
            cfg["confirm"] = "parity"
        # Each share's places (where its new files land, the mover's from
        # and to): as the person set them on the takeover, else from the
        # stick's plan as the old system had them.
        import firstboot
        pools = _adopted_pools(ad)
        if "moves" in req:
            cfg["moves"], err = moves_cfg(req.get("moves"), pools)
            if err:
                return {"error": err}
        else:
            cfg["moves"] = firstboot.mover_moves(pools)
    elif not have.get("data"):
        return {"error": "no array on the machine yet"}
    elif action == "mover":
        if not have.get("adopted"):
            return {"error": "the mover is for an array taken over from another system"}
    elif action == "moves":
        if not have.get("adopted"):
            return {"error": "a share's places are for an array taken over from another system"}
        ad = rep.get("adopted") if isinstance(rep.get("adopted"), dict) else {}
        cfg["moves"], err = moves_cfg(req.get("moves"), _adopted_pools(ad))
        if err:
            return {"error": err}
        if not cfg["moves"]:
            return {"error": "no share's places to set"}
    elif action == "verify":
        # Check parity, and with `correct` the blocks that
        # differ written back.
        cfg["correct"] = req.get("correct") is True
    why = _reachable(n)
    if why:
        return {"error": why}
    # A parity check reads every disk whole: two days for a large array.
    timeout = 900 if action in ("check", "destroy") else 2 * ARRAY_LONG if action == "verify" else ARRAY_LONG
    return _queue_system(principal, n, "storage-array", cfg, timeout, "storage-array", cfg)


def node_console(principal, node_id, password, clear=False):
    """A console password for AerieOS's screen: hashed here
    (SHA-512 crypt, by openssl, so neither the job nor its record holds the
    password itself), sent to the machine's agent, which makes the admin
    account from it at every boot. clear takes it away."""
    import subprocess
    n = node(node_id)
    if not n or not own_machine(n):
        return {"error": "a console password is the controller's own machine's"}
    rep = n.get("reported") or {}
    if not (rep.get("console") or {}).get("os"):
        return {"error": "a console password is AerieOS's; on a Linux of your own, log in with its own accounts"}
    cfg = {"clear": True} if clear else {}
    if not clear:
        pw = str(password or "")
        if len(pw) < 10 or len(pw) > 200 or "\n" in pw:
            return {"error": "a console password is ten characters at least"}
        try:
            r = subprocess.run(["openssl", "passwd", "-6", "-stdin"], input=pw + "\n", capture_output=True, text=True, timeout=20, check=False)
        except (OSError, subprocess.SubprocessError) as e:
            return {"error": f"the password could not be hashed here: {e}"}
        h = r.stdout.strip()
        if r.returncode != 0 or not re.fullmatch(r"\$6\$[A-Za-z0-9./]{1,16}\$[A-Za-z0-9./]{86}", h):
            return {"error": "the password could not be hashed here (openssl passwd -6)"}
        cfg["hash"] = h
    # Under the lock as every system change is: a node locked to its
    # own console has its console's password set there; Unlock is on its page.
    why = _reachable(n)
    if why:
        return {"error": why}
    return _queue_system(principal, n, "console", cfg, 60, "console-password", {"cleared": bool(clear)})


ADOPT_ACTIONS = ("dry", "adopt", "release", "read-apps", "define-vms", "docker-network", "vm")
ADOPT_FS = ("xfs", "btrfs", "zfs")


def _degraded_why(what):
    """Why nothing may write to the old array, or "": the stick's plan names
    a disk the old system marked disabled or missing, whose files may
    live only in its parity; the old system rebuilds it first."""
    import firstboot
    bad = (firstboot.adopt_want(firstboot.kept_config()) or {}).get("degraded") or []
    if not bad:
        return ""
    names = ", ".join(f"{d['slot'] or d['id']} ({d['status']})" for d in bad[:4])
    return (f"the old system's array is degraded: {names}. Its files may live only in the parity, so {what}; "
            "rebuild or replace the disk on the old system first, then make the stick again. Adopting it read-only is safe")


def _takeover_gaps_why(adopted):
    """Why the takeover waits, or "": a data disk the stick's plan names that
    is not adopted here (not on this machine, or set apart as encrypted),
    whose only protection is the old parity the takeover formats."""
    import firstboot
    aw = firstboot.adopt_want(firstboot.kept_config()) or {}
    have = {str(m.get("where") or "").rsplit("/", 1)[-1] for m in (adopted or {}).get("mounts") or [] if isinstance(m, dict)}
    out = [x["slot"] for x in (aw.get("want") or {}).get("data") or [] if x.get("slot") and x["slot"] not in have]
    out += [str(x.get("slot") or x.get("id")) for x in aw.get("skipped") or [] if re.fullmatch(r"disk\d+", str(x.get("slot") or ""))]
    if not out:
        return ""
    return (f"{', '.join(out[:6])} {'is' if len(out) == 1 else 'are'} not adopted here (not on this machine, or encrypted): "
            "taking the array over formats the old parity, their only protection. Adopt every data disk first")


def _adopt_want(req):
    """The disks and pools to adopt, as the request names them, each field
    checked for its shape; the agent checks each against the machine again.
    ({...}, "") or (None, why)."""
    w = req.get("want") if isinstance(req.get("want"), dict) else {}
    ok_id = lambda v: isinstance(v, str) and 0 < len(v) <= 120 and re.fullmatch(r"[A-Za-z0-9._:+\-]+", v)    # noqa: E731
    data, parity, pools = [], [], []
    for x in w.get("data") or []:
        if not isinstance(x, dict) or not re.fullmatch(r"disk[1-9][0-9]?", str(x.get("slot") or "")) or not ok_id(x.get("id")) \
                or str(x.get("fs") or "") not in ADOPT_FS:
            return None, "a data disk is {slot: disk1 to disk99, id: its model and serial, fs: xfs, btrfs or zfs}"
        data.append({"slot": x["slot"], "id": x["id"], "fs": x["fs"]})
    for x in w.get("parity") or []:
        if not isinstance(x, dict) or not ok_id(x.get("id")):
            return None, "a parity disk is {slot, id: its model and serial}"
        parity.append({"slot": str(x.get("slot") or "parity")[:16], "id": x["id"]})
    for x in w.get("pools") or []:
        if not isinstance(x, dict) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", str(x.get("name") or "")) \
                or str(x.get("fs") or "") not in ADOPT_FS or (x.get("uuid") and not ok_id(x.get("uuid"))) \
                or (x.get("disk_id") and not ok_id(x.get("disk_id"))):
            return None, "a pool is {name, fs: xfs, btrfs or zfs, uuid, or disk_id for one the old system kept in its cache slot}"
        # ...found by its disk where no pool record names its UUID.
        pools.append({"name": x["name"], "fs": x["fs"], "uuid": str(x.get("uuid") or ""),
                      **({"disk_id": str(x["disk_id"])} if x.get("disk_id") else {})})
    if len(data) > 30 or len(parity) > 2 or len(pools) > 8 or not (data or pools):
        return None, "name the data disks and pools to adopt (at most 30 disks, 2 parity, 8 pools)"
    return {"data": data, "parity": parity, "pools": pools, "writable": w.get("writable") is True,
            "from": str(w.get("from") or "adopted")[:16]}, ""


def node_storage_adopt(principal, node_id, req):
    """Another NAS's array and pools taken as they are on the controller's
    own machine: a dry run that says every mount, the
    adoption itself (data disks read-only unless writable is asked, parity
    never touched, pools writable, the old paths kept), or Release, which
    unmounts and forgets them; a system job on its node, nothing formatted
    or partitioned anywhere in it."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if not own_machine(n):
        return {"error": "disks are adopted on the controller's own machine (the installed edition's Storage page)"}
    rep = n.get("reported") or {}
    if n.get("kind") != "agent" or not rep.get("administers"):
        return {"error": f"{n['name']}'s agent is not root on a managed machine, so it cannot mount disks"}
    action = str(req.get("adopt") or "")
    if action not in ADOPT_ACTIONS:
        return {"error": f"an adopt action is one of {', '.join(ADOPT_ACTIONS)}"}
    cfg = {"adopt": action}
    held_now = (rep.get("adopted") or {}).get("mounts") or (rep.get("adopted") or {}).get("merged")
    img_ok = lambda v: isinstance(v, str) and re.fullmatch(r"/mnt/[A-Za-z0-9._/ +-]{1,200}", v) and ".." not in v.split("/")  # noqa: E731
    if action in ("read-apps", "define-vms", "docker-network", "vm") and not held_now:
        return {"error": "adopt the disks first: what ran is read from them"}
    if action == "read-apps":
        dk = req.get("docker") if isinstance(req.get("docker"), dict) else {}
        vm = req.get("vms") if isinstance(req.get("vms"), dict) else {}
        if dk.get("image") and not img_ok(dk["image"]) or vm.get("image") and not img_ok(vm["image"]):
            return {"error": "an image file is a path under /mnt"}
        af = str(dk.get("autostart_file") or "")
        if af and not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", af):
            return {"error": "the autostart file is a name in Docker's folder"}
        vfio = [str(a).lower() for a in (vm.get("vfio") or [])[:32]
                if isinstance(a, str) and re.fullmatch(r"[0-9a-fA-F]{4}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-7]", a)]
        cfg.update(docker={"image": dk.get("image") or "", "autostart_file": af}, vms={"image": vm.get("image") or "", "vfio": vfio})
    elif action == "vm":
        name, op = str(req.get("name") or ""), str(req.get("op") or "")
        if op not in ("start", "shutdown", "off", "autostart-on", "autostart-off") or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}", name):
            return {"error": "an adopted VM by its name, and start, shutdown, off, autostart-on or autostart-off"}
        cfg.update(name=name, op=op)
    elif action == "define-vms":
        names = [str(x) for x in (req.get("names") or []) if isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}", x)][:64]
        if not names:
            return {"error": "name the VMs to define"}
        cfg["names"] = names
    elif action == "docker-network":
        name, subnet, gw = str(req.get("name") or ""), str(req.get("subnet") or ""), str(req.get("gateway") or "")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}", name) or not re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}/\d{1,2}", subnet) \
                or (gw and not re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", gw)):
            return {"error": "a network is a name, a subnet like 192.168.1.0/24 and a gateway address"}
        cfg.update(name=name, subnet=subnet, gateway=gw)
    elif action != "release":
        want, why = _adopt_want(req)
        if why:
            return {"error": why}
        if want.get("writable") and action != "dry":
            why = _degraded_why("a writable adoption makes the old parity stale, and it holds their only copy")
            if why:
                return {"error": why}
        cfg["want"] = want
    elif not held_now:
        return {"error": "nothing is adopted on the machine"}
    why = _reachable(n)
    if why:
        return {"error": why}
    return _queue_system(principal, n, "storage-adopt", cfg, 600, "storage-adopt",
                         {"adopt": action, "writable": (cfg.get("want") or {}).get("writable") is True})


pool_keys_offer = pool_keys_forget = None


def node_storage_key(principal, node_id, req):
    """An encrypted pool's key: unlock (the passphrase typed
    after a boot, handed to the agent once), keep (the passphrase kept
    sealed here from now on) or forget (asked after every boot from now
    on); the own machine's, an administrator's."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if not own_machine(n):
        return {"error": "encrypted pools are the controller's own machine's"}
    act, pool = str(req.get("key") or ""), str(req.get("pool") or "")
    if act not in ("unlock", "keep", "forget") or not pool_keys_offer or not pool_keys_set or not pool_keys_forget:
        return {"error": "a key action is unlock, keep or forget"}
    if not any(p.get("name") == pool and p.get("encrypted") for p in (n.get("reported") or {}).get("pools") or []):
        return {"error": f"{pool or 'nothing'} is not an encrypted pool {n['name']} lists"}
    if act == "forget":
        r = pool_keys_forget(pool)
    elif act == "keep":
        r = pool_keys_set(pool, req.get("passphrase"), True)
    else:
        r = pool_keys_offer(pool, req.get("passphrase"))
    if r.get("ok"):
        audit(principal, "storage-key", node_id, {"pool": pool, "key": act})
        _bump()
    return r


def node_storage_share(principal, node_id, req):
    """A share on the controller's own machine: set (SMB,
    NFS or both, on a folder under a pool's mount) or removed, a system job
    on its node whose root agent writes AerieOS's own two files whole and
    tells Samba and NFS to read again. Refused anywhere else, and without
    the shares feature's daemons."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if not own_machine(n):
        return {"error": "shares are served from the controller's own machine (the installed edition's Storage page); another node's folders are its own"}
    rep = n.get("reported") or {}
    if n.get("kind") != "agent" or not rep.get("administers"):
        return {"error": f"{n['name']}'s agent is not root on a managed machine, so it cannot serve a share"}
    sh = (rep.get("features") or {}).get("shares") or {}
    action = str(req.get("share") or "")
    # Many at once: an adopted system's shares, each checked
    # as one alone is; one that does not pass is left out with why.
    if action == "set-many":
        rows, skipped = [], []
        for x in (req.get("shares") or [])[:64]:
            if not isinstance(x, dict):
                continue
            one, why = _share_cfg(sh, {**x, "share": "set"})
            if why:
                skipped.append({"name": str(x.get("name") or "")[:63], "why": why})
            else:
                rows.append({k: v for k, v in one.items() if k != "share"})
        if not rows:
            return {"error": "no share to serve" + (f": {skipped[0]['name']}: {skipped[0]['why']}" if skipped else "")}
        cfg = {"share": "set-many", "shares": rows}
    else:
        cfg, why = _share_cfg(sh, req)
        if why:
            return {"error": why}
        skipped = []
    why = _reachable(n)
    if why:
        return {"error": why}
    r = _queue_system(principal, n, "storage-share", cfg, 120 * max(1, len(cfg.get("shares") or [])), "storage-share",
                      {"share": "set-many", "names": [x["name"] for x in cfg["shares"]]} if action == "set-many" else cfg)
    if r.get("ok") and skipped:
        r["skipped"] = skipped
    return r


def _share_cfg(sh, req):
    """One share's request checked, as the job takes it: (cfg, "") or
    (None, why). `sh` is the shares feature's daemons on the machine."""
    action = str(req.get("share") or "")
    name = str(req.get("name") or "").strip()
    if action not in ("set", "remove"):
        return None, "a share action is set or remove"
    if not re.fullmatch(r"(?=.{1,63}$)[A-Za-z0-9][A-Za-z0-9_.-]*(?: [A-Za-z0-9_.-]+)*", name):
        return None, "a share's name is letters, digits, dots, hyphens and underscores, words parted by one space, 63 at most"
    cfg = {"share": action, "name": name}
    if action == "set":
        path = str(req.get("path") or "").strip()
        smb = req.get("smb") if isinstance(req.get("smb"), dict) else {}
        nfs = req.get("nfs") if isinstance(req.get("nfs"), dict) else {}
        if not (path.startswith(("/mnt/", "/srv/")) and ".." not in path.split("/") and len(path) <= 200):
            return None, "a share's path is a folder under /mnt or /srv"
        if smb.get("on") and not sh.get("smb"):
            return None, "no Samba on the machine yet: install Shares on its Features section first"
        if nfs.get("on") and not sh.get("nfs"):
            return None, "no NFS server on the machine yet: install Shares on its Features section first"
        users = [str(u).strip() for u in (smb.get("users") or []) if isinstance(u, str) and str(u).strip()]
        # An account's name or role:NAME to the Unix users Samba is told.
        if smb_resolve and users:
            users, why = smb_resolve(users)
            if why:
                return None, why
        readers = [str(u).strip() for u in (smb.get("readers") or []) if isinstance(u, str) and str(u).strip()]
        if smb_resolve and readers:
            readers, why = smb_resolve(readers)
            if why:
                return None, why
        readers = [u for u in readers if u not in users]
        clients = [str(c).strip() for c in (nfs.get("clients") or []) if isinstance(c, str) and str(c).strip()]
        if smb.get("on") and not smb.get("guest") and not users and not readers:
            return None, "an exported share takes the people who may reach it, or everybody as a guest"
        if nfs.get("on") and not clients:
            return None, "an NFS share takes the clients it is exported to (an address, a network, a name, or *)"
        for u in users + readers:
            if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", u):
                return None, f"{u!r} is not a user name"
        for c in clients:
            if not re.fullmatch(r"[A-Za-z0-9*][A-Za-z0-9*./:_-]{0,80}", c):
                return None, f"{c!r} is not a client (an address, a network like 192.168.1.0/24, a name, or *)"
        cfg.update(path=path, smb={"on": bool(smb.get("on")), "guest": bool(smb.get("guest")), "ro": bool(smb.get("ro")), "tm": smb.get("tm") is True, "users": users[:64], "readers": readers[:64]},
                   nfs={"on": bool(nfs.get("on")), "ro": bool(nfs.get("ro")), "clients": clients[:64]})
    return cfg, ""


def relay_of(node_id):
    """How a node's relay port is spoken to: {pin, once}, the words
    relaytls.connect and termws.node take. `pin` is the sha256 of the
    certificate its agent made and reported, the only one the controller
    then takes there, empty for a node that has none (a machine with neither
    the cryptography library nor openssl), whose relay relaytls.connect then
    refuses to open; `once`, that it takes a signed request a single time,
    so the controller signs a value of its own with each."""
    r = ((node(node_id) or {}).get("reported") or {}).get("relay") or {}
    return {"pin": str(r.get("tls") or ""), "once": bool(r.get("once"))}


# Whether the controller can open each node's relay, which every terminal,
# every session and what it reads of the node's files come through. A node
# dials in, so one behind another machine's address (a VM on its host's own
# network) is online and runs every job while nothing here can call it back,
# and the first sign of it was a terminal that would not open. {node: {to, at,
# bad, why, met, busy}}, in memory: asked again at the next start.
RELAY_OK_S = 900
RELAY_BAD_S = 60
_relay_looks = {}
relay_open = None       # (host, port, pin): opens it and hangs up, or raises OSError: server's (wire)


def relay_look(nid):
    """This node's relay tried where a try is due, beside the caller: now
    and then while it answers, each minute while it does not, and at once
    when its address or its certificate moved. Answers the thread, for a
    test to wait on, or None."""
    n = node(nid)
    rep = (n or {}).get("reported") or {}
    se = rep.get("session") if isinstance(rep.get("session"), dict) else {}
    pin = str((rep.get("relay") or {}).get("tls") or "")
    host = route_host(nid)
    if relay_open is None or not n or host_only(n) or not se.get("up") or not pin or not host:
        _relay_looks.pop(nid, None)
        return None
    to = (host, int(se.get("screen") or 7684), pin)
    now = time.time()
    with _relay_lock:
        r = _relay_looks.get(nid)
        if not r or r["to"] != to:
            r = _relay_looks[nid] = {"to": to, "at": 0, "bad": 0, "why": "", "met": False, "busy": False}
        # The second try is the next heartbeat's: one miss is a relay that
        # was starting again.
        if r["busy"] or now - r["at"] < (RELAY_OK_S if not r["bad"] else RELAY_BAD_S if r["bad"] > 1 else 0):
            return None
        r["busy"], r["at"] = True, now
    t = threading.Thread(target=_relay_try, args=(nid, r), name="relay-look", daemon=True)
    t.start()
    return t


def _relay_try(nid, r):
    was, why, met = relay_unreached(nid), "", False
    try:
        relay_open(*r["to"])
    except TimeoutError:
        why = "no answer"
    except OSError as e:
        # Something is there and is not this node's relay (relaytls.Refused,
        # which carries no errno), or nothing could be reached at all.
        why, met = str(e.strerror or e), e.errno is None
    except Exception as e:                                        # noqa: BLE001 (a try that could not be made says nothing of the node)
        print(f"[nodes] the relay of {nid} was not tried: {type(e).__name__}: {e}", flush=True)
        r["busy"] = False
        return
    with _relay_lock:
        r["bad"], r["why"], r["met"], r["busy"] = r["bad"] + 1 if why else 0, why, met, False
    if relay_unreached(nid) != was:
        _bump()


def relay_unreached(nid):
    """What the controller met where it cannot open a terminal on this node,
    once two tries running have failed: {at: "ADDRESS:PORT", why, met}, `met`
    where something answered there; {} otherwise."""
    r = _relay_looks.get(nid)
    return {"at": f"{r['to'][0]}:{r['to'][1]}", "why": r["why"], "met": r["met"]} if r and r["bad"] > 1 else {}


def smb_named():
    """The Unix users named on an SMB share the controller's own machine
    serves, its users and its readers: whose share password is kept
    (users._smb_follow). None while no own machine has said what it has."""
    out, known = set(), False
    for n in node_list():
        rep = n.get("reported") or {}
        if not own_machine(n) or not rep:
            continue
        known = True
        for sh in rep.get("shares") or []:
            sm = sh.get("smb") if isinstance(sh, dict) else None
            if isinstance(sm, dict) and sm.get("on"):
                out.update(str(u) for u in [*(sm.get("users") or []), *(sm.get("readers") or [])])
    return out if known else None


def smb_shares_for(uid):
    """The SMB shares on the controller's own machine a person reaches,
    for Profile: {host, address, rows: [{name, ro, guest, tm}]} with
    the address to map each by, or None where no own machine serves any."""
    me = "bbu-" + uid[2:] if re.fullmatch(r"u_[0-9a-f]{8}", str(uid or "")) else ""
    for n in node_list():
        if not own_machine(n):
            continue
        rep = n.get("reported") or {}
        if not ((rep.get("features") or {}).get("shares") or {}).get("smb"):
            return None
        def reads_only(sm):
            return bool(sm.get("ro")) or (me in (sm.get("readers") or [])) or (bool(sm.get("guest")) and bool(sm.get("users")) and me not in sm["users"])
        rows = [{"name": sh["name"], "ro": reads_only(sh["smb"]), "guest": bool(sh["smb"].get("guest")), "tm": bool(sh["smb"].get("tm"))}
                for sh in rep.get("shares") or [] if isinstance(sh, dict) and (sh.get("smb") or {}).get("on")
                and (sh["smb"].get("guest") or (me and me in [*(sh["smb"].get("users") or []), *(sh["smb"].get("readers") or [])]))]
        named = bool(me) and me in (smb_named() or ())
        addrs = ((rep.get("network") or {}).get("addresses") or [])
        return {"host": str(rep.get("hostname") or n.get("name") or ""), "address": str(addrs[0]).split("/")[0] if addrs else "",
                "rows": rows, "named": named}
    return None


POOL_ACTIONS = ("create", "add", "scrub", "replace", "export", "destroy", "import")
POOL_LAYOUTS = {"single": 1, "mirror": 2, "raidz1": 3, "raidz2": 4}


def node_storage_pool(principal, node_id, req):
    """A ZFS pool on the controller's own machine: a system
    job on its node, whose root agent runs zpool from its table with each
    argument checked here first and again there; the disks named must be
    ones the machine's census lists and none the system's. Refused anywhere
    else, and without the storage feature's zpool."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if not own_machine(n):
        return {"error": "pools are made on the controller's own machine (the installed edition's Storage page); another node's disks are its own"}
    rep = n.get("reported") or {}
    if n.get("kind") != "agent" or not rep.get("administers"):
        return {"error": f"{n['name']}'s agent is not root on a managed machine, so it cannot make a pool"}
    if not ((rep.get("features") or {}).get("storage") or {}).get("zfs"):
        return {"error": "no zpool on the machine yet: install Storage on its Features section first"}
    why = _reachable(n)
    if why:
        return {"error": why}
    action = str(req.get("pool") or "")
    name = str(req.get("name") or "").strip()
    if action not in POOL_ACTIONS:
        return {"error": f"a pool action is one of {', '.join(POOL_ACTIONS)}"}
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,30}", name):
        return {"error": "a pool's name is a letter, then letters, digits, hyphens and underscores, 31 at most"}
    # /mnt/NAME is where it mounts: not the array's folders, the other
    # mounts', or what disks adopted from another system are found under.
    held = {m.get("where", "").rsplit("/", 1)[-1] for m in ((rep.get("adopted") or {}).get("mounts") or [])}
    if action in ("create", "import") and (re.fullmatch(r"(user0?|disks?|disk[0-9]+|parity|array|other|remotes|addons|rootshare)", name) or name in held):
        return {"error": f"/mnt/{name} means something else on this machine (the array's folders, the other mounts', or adopted disks): pick another name"}
    known = {d["name"]: d for d in rep.get("disks") or [] if isinstance(d, dict)}
    cfg = {"pool": action, "name": name}
    if action in ("create", "add"):
        layout = str(req.get("layout") or "single")
        disks = [str(x) for x in (req.get("disks") or []) if isinstance(x, str)]
        if layout not in POOL_LAYOUTS:
            return {"error": f"a layout is one of {', '.join(POOL_LAYOUTS)}"}
        if len(disks) < POOL_LAYOUTS[layout] or len(set(disks)) != len(disks):
            return {"error": f"a {layout} takes {POOL_LAYOUTS[layout]} disk(s) at least, each once"}
        for d in disks:
            if d not in known:
                return {"error": f"{d} is not a disk {n['name']} lists"}
            if known[d].get("system"):
                return {"error": f"{d} is the system disk, which never goes into a pool"}
        cfg.update(layout=layout, disks=disks, wipe=req.get("wipe") is True, ids=_disk_ids(known, disks))
        # Native encryption: the passphrase goes to the key
        # record (kept sealed here, or asked after every boot), never into
        # the job; the hello hands it to the agent before the job runs.
        if action == "create" and req.get("encrypt") is True:
            if not pool_keys_set:
                return {"error": "encrypted pools are not set up on this controller"}
            r = pool_keys_set(name, req.get("passphrase"), req.get("keep_key") is True)
            if r.get("error"):
                return r
            cfg["encrypt"] = True
    elif action == "replace":
        old, new = str(req.get("old") or "")[:120], str(req.get("new") or "")
        if not old or new not in known or known[new].get("system"):
            return {"error": "replace takes the member to replace and a disk the machine lists that is not the system's"}
        cfg.update(old=old, new=new, wipe=req.get("wipe") is True, ids=_disk_ids(known, [new]))
    elif action == "destroy":
        if str(req.get("confirm") or "") != name:
            return {"error": "destroying a pool takes its name typed again"}
        cfg["confirm"] = name
    elif action == "import":
        # A pool another machine made, as the census lists it.
        found = next((x for x in rep.get("pools_importable") or [] if x.get("name") == name), None)
        if not found:
            return {"error": f"no pool called {name} is waiting to be imported on {n['name']}"}
        cfg["id"] = found.get("id") or ""
        # One another system used last is forced only with its name typed
        # again: a machine whose stick died meets its own pools so.
        if req.get("force") is True:
            if str(req.get("confirm") or "") != name:
                return {"error": "importing a pool another system used last takes its name typed again"}
            cfg.update(force=True, confirm=name)
    return _queue_system(principal, n, "storage-pool", cfg, 900, "storage-pool", cfg)


SPINDOWN_MINUTES = (0, 5, 10, 15, 20, 30, 60, 120)
DISK_HOT_C = 55


def storage_attention():
    """The bell's rows (kind disk) for the controller's own machine's
    storage, from the census on every poll so each leaves
    the moment it stops being true: a disk SMART calls failing (bad), a
    disk at DISK_HOT_C or more, a pool not online (bad), an array slot not
    mounted (bad), and AerieOS's own root with a block that does not verify
    against its dm-verity tree (bad). Keyed on what is wrong, so a dismissal
    holds until it changes."""
    out = []
    for n in node_list():
        if n.get("kind") != "agent" or not own_machine(n):
            continue
        rep = n.get("reported") or {}
        img = rep.get("os_image") if isinstance(rep.get("os_image"), dict) else {}
        if img.get("damaged"):
            out.append({"kind": "disk", "id": n["id"], "node": n["name"], "what": "root", "bad": True,
                        "key": f"root:damaged:{n['id']}:{img.get('slot') or ''}:{img.get('version') or ''}",
                        # Short enough for the bell's two lines: the cause is the Image fact's to say.
                        "said": f"slot {img.get('slot') or '?'} no longer matches AerieOS {img.get('version') or ''} as built: an update writes it again"})
        for d in rep.get("disks") or []:
            sm = d.get("smart") or {}
            who = f"{d.get('model') or 'a disk'} ({d.get('name')}, serial {d.get('serial') or 'none'})"
            if sm.get("health") == "failing":
                out.append({"kind": "disk", "id": n["id"], "node": n["name"], "what": "failing", "bad": True, "key": f"disk:failing:{n['id']}:{d.get('serial') or d.get('name')}",
                            "said": f"SMART says {who} is failing: replace it before it goes"})
            elif isinstance(sm.get("temp_c"), int) and sm["temp_c"] >= DISK_HOT_C:
                out.append({"kind": "disk", "id": n["id"], "node": n["name"], "what": "hot", "bad": False, "key": f"disk:hot:{n['id']}:{d.get('serial') or d.get('name')}:{sm['temp_c'] // 5 * 5}",
                            "said": f"{who} is at {sm['temp_c']} °C; {DISK_HOT_C} °C and over shortens its life"})
        for pl in rep.get("pools") or []:
            if pl.get("locked"):
                out.append({"kind": "disk", "id": n["id"], "node": n["name"], "what": "locked", "bad": False, "key": f"pool:locked:{n['id']}:{pl['name']}",
                            "said": f"the pool {pl['name']} is locked: its passphrase is asked for on the Storage page, and its shares wait until then"})
            if pl.get("health") and pl["health"] not in ("online", ""):
                out.append({"kind": "disk", "id": n["id"], "node": n["name"], "what": "pool", "bad": True, "key": f"pool:{n['id']}:{pl['name']}:{pl['health']}",
                            "said": f"the pool {pl['name']} is {pl['health']}{': ' + pl['errors'] if pl.get('errors') and 'no known data errors' not in pl['errors'].lower() else ''}"})
        ar = rep.get("array") if isinstance(rep.get("array"), dict) else {}
        for kind, key in (("d", "data"), ("p", "parity")):
            for x in ar.get(key) or []:
                if not x.get("mounted"):
                    out.append({"kind": "disk", "id": n["id"], "node": n["name"], "what": "array", "bad": True, "key": f"array:{n['id']}:{kind}{x.get('slot')}",
                                "said": f"the array's {kind}{x.get('slot')} ({x.get('id') or 'unknown disk'}) is not mounted: the disk is gone or failed; Replace on the Storage page rebuilds it"})
        # An old system's array adopted writable and not taken over:
        # its files change with no parity behind them until
        # Take the array over on the Nodes page builds SnapRAID's. A standing
        # row, not dismissed: it leaves when the array is taken or released.
        ad = rep.get("adopted") if isinstance(rep.get("adopted"), dict) else {}
        if ad.get("writable") and "taken" in ad and not ad.get("taken") and (ad.get("parity") or []) and not (ar.get("data") or []):
            out.append({"kind": "disk", "id": n["id"], "node": n["name"], "what": "untaken", "bad": False, "key": "",
                        "said": "the old system's disks are writable with no parity behind them: Take the array over, under Adopted disks on This "
                                "machine, builds SnapRAID's parity on the old parity disk, in the background; until then a disk lost loses its files"})
        # The stick's own partition running out of room (the operator, 8
        # Nov: it filled, and the controller went down with it): said while
        # it has under a tenth left or under a gigabyte, with what takes the
        # weight off it.
        st = rep.get("os_stick") if isinstance(rep.get("os_stick"), dict) else {}
        total, free = st.get("var_total_mb"), st.get("var_free_mb")
        if st.get("stick") and isinstance(total, int) and isinstance(free, int) and total > 0 and (free < 1024 or free * 10 < total):
            out.append({"kind": "disk", "id": n["id"], "node": n["name"], "what": "stick", "bad": free < 512, "key": f"stick:room:{n['id']}:{free // 256}",
                        "said": f"the stick's own partition has {free / 1024:.1f} GB free of {total / 1024:.1f} GB, and the controller stops when it is full"
                                + (": name a system pool under Pool and spaces on the Nodes page, which takes docker, the VMs, the spaces and the secrets off it"
                                   if not st.get("ready") else ": the Storage page says what is on it")})
        # The last Check parity's result, until dismissed:
        # clean, or what differed and what was or could not be corrected.
        v = ar.get("verify") if isinstance(ar.get("verify"), dict) else {}
        if v.get("at"):
            found, fixed, unfixed = v.get("found", 0), v.get("fixed", 0), v.get("unfixed", 0)
            said = ("the array's parity check read every block back: all good" if v.get("ok") and not found
                    else f"the array's parity check found {found} block{'' if found == 1 else 's'} differing: "
                         + (f"{fixed} corrected" + (f", {unfixed} could not be" if unfixed else "") if v.get("corrected")
                            else "nothing written; Check parity again with Correct to fix them") if found
                    else "the array's parity check did not finish: its job's log says why")
            out.append({"kind": "disk", "id": n["id"], "node": n["name"], "what": "parity", "bad": bool(unfixed or (found and not fixed) or not v.get("ok")),
                        "key": f"array:verify:{n['id']}:{v['at']}", "said": said})
    return out


def power_attention():
    """The bell's rows (kind power) for the controller's own machine:
    on battery (bad, with the minutes left), a low battery (bad),
    a battery to replace, a UPS that does not answer while its feature is
    installed; and, for every node whose agent counts them, its system's
    own packages (kind host): security updates waiting, and a
    restart the last update asked for. Keyed on the state, so a dismissal
    holds until it changes."""
    out = []
    for n in node_list():
        if n.get("kind") != "agent":
            continue
        rep = n.get("reported") or {}
        host = _host_rows(n, rep)
        if not own_machine(n):
            out += host
            continue
        # Said on the row: its updates are This controller's, where a node's
        # are on its own page, and the page that draws the row may not have
        # read the nodes yet.
        host = [dict(h, own=True) for h in host]
        up = rep.get("ups") or {}
        fe = (rep.get("features") or {}).get("ups") or {}
        if fe.get("installed") and up and not up.get("answers"):
            out.append({"kind": "power", "id": n["id"], "node": n["name"], "what": "silent", "bad": False, "key": f"ups:silent:{n['id']}",
                        "said": "the UPS does not answer: its USB cable, or NUT's driver (ups.conf names usbhid-ups)"})
        elif up.get("answers"):
            st = set((up.get("status") or "").split())
            left = f", {up['runtime_s'] // 60} min left" if isinstance(up.get("runtime_s"), int) else ""
            charge = f" at {up['charge']}%" if isinstance(up.get("charge"), int) else ""
            if "LB" in st or "FSD" in st:
                out.append({"kind": "power", "id": n["id"], "node": n["name"], "what": "low", "bad": True, "key": f"ups:low:{n['id']}",
                            "said": f"the UPS battery is low{charge}{left}: the machine shuts down cleanly when NUT says so"})
            elif "OB" in st:
                out.append({"kind": "power", "id": n["id"], "node": n["name"], "what": "battery", "bad": True, "key": f"ups:battery:{n['id']}",
                            "said": f"the machine runs on the UPS battery{charge}{left}"})
            elif "RB" in st:
                out.append({"kind": "power", "id": n["id"], "node": n["name"], "what": "replace", "bad": False, "key": f"ups:replace:{n['id']}",
                            "said": "the UPS says its battery needs replacing"})
        out += host
    return out


def _host_rows(n, rep):
    """A node's system packages on the bell (kind host): security updates
    waiting, and a restart the last update asked for."""
    out = []
    hu = rep.get("host_updates") or {}
    if hu.get("security"):
        out.append({"kind": "host", "id": n["id"], "node": n["name"], "what": "security", "bad": False, "key": f"host:security:{n['id']}:{hu['security']}",
                    "said": f"{hu['security']} security update{'s' if hu['security'] != 1 else ''} to the system's own packages wait{'s' if hu['security'] == 1 else ''} ({hu.get('pending', 0)} in all)"})
    if hu.get("reboot"):
        out.append({"kind": "host", "id": n["id"], "node": n["name"], "what": "reboot", "bad": False, "key": f"host:reboot:{n['id']}",
                    "said": "the last update of the system's packages needs a restart to run the new kernel or libraries"})
    return out


def backup_attention():
    """The bell's rows (kind backup) for the controller's own machine's
    backups: one whose last run failed (bad), one scheduled
    that has not had a good run in two days (or ever); keyed on the state."""
    out = []
    if not backup_summary:
        return out
    for n in node_list():
        if n.get("kind") != "agent" or not own_machine(n):
            continue
        rep = n.get("reported") or {}
        sm = backup_summary(rep.get("store_backups") or [])
        by = {r.get("name"): r for r in rep.get("store_backups") or []}
        for name in sm.get("failed") or []:
            out.append({"kind": "backup", "id": n["id"], "node": n["name"], "what": "failed", "bad": True, "key": f"backup:failed:{n['id']}:{name}:{(by.get(name) or {}).get('last_at', 0)}",
                        "said": f"the backup {name} failed: {(by.get(name) or {}).get('error') or 'see its job'}"})
        for name in sm.get("stale") or []:
            last = (by.get(name) or {}).get("last_at", 0)
            out.append({"kind": "backup", "id": n["id"], "node": n["name"], "what": "stale", "bad": False, "key": f"backup:stale:{n['id']}:{name}:{last // 86400}",
                        "said": f"the backup {name} has not run in two days" if last else f"the backup {name} is scheduled but has never run"})
    return out


def node_storage_backup(principal, node_id, name):
    """Run one of the own machine's backups now: a system job
    naming the record's row, which the agent copies with rsync; refused
    anywhere else and while a system job is in flight."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if not own_machine(n):
        return {"error": "backups are copied by the controller's own machine (the installed edition's Storage page)"}
    rep = n.get("reported") or {}
    if n.get("kind") != "agent" or not rep.get("administers"):
        return {"error": f"{n['name']}'s agent is not root on a managed machine, so it cannot copy a backup"}
    name = str(name or "").strip()
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,30}", name) or not any(b.get("name") == name for b in (store_backups() if store_backups else [])):
        return {"error": f"{name or 'nothing'} is not a backup on the record"}
    why = _reachable(n)
    if why:
        return {"error": why}
    return _queue_system(principal, n, "storage-backup", {"name": name}, 86400, "storage-backup", {"name": name})


def node_host_update(principal, node_id, reboot=False):
    """The controller's own machine's own packages updated:
    apt on its node by the root agent, a restart after when asked for;
    refused anywhere else, on AerieOS (whole images), and while a
    system job is in flight."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if not own_machine(n):
        return {"error": f"{n['name']}'s packages are its own administrator's: This controller updates the controller's own"}
    rep = n.get("reported") or {}
    if n.get("kind") != "agent" or not rep.get("administers"):
        return {"error": f"{n['name']}'s agent is not root on a managed machine, so it cannot update its packages"}
    if rep.get("os_image"):
        return {"error": "AerieOS updates as a whole image under Controller settings, never package by package"}
    why = _reachable(n)
    if why:
        return {"error": why}
    cfg = {"reboot": reboot is True}
    return _queue_system(principal, n, "host-update", cfg, 7200, "host-update", cfg)


def node_machine(principal, node_id, hostname="", timezone="", spindown=None):
    """The controller's own machine's name and time zone:
    a system job on its node, whose root agent sets them through
    hostnamectl and timedatectl; refused anywhere else, since another node's
    name is its own administrator's."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if not own_machine(n):
        return {"error": f"{n['name']}'s name and time zone are its own to set: only the controller's own machine is set from here"}
    rep = n.get("reported") or {}
    if n.get("kind") != "agent" or not rep.get("administers"):
        return {"error": f"{n['name']}'s agent is not root on a managed machine, so it cannot set its name"}
    why = _reachable(n)
    if why:
        return {"error": why}
    # The shapes before the queue: a name that is not one is told so
    # without a job in the way.
    host = str(hostname or "").strip().lower()
    tz = str(timezone or "").strip()
    if host and not re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?", host):
        return {"error": "a hostname is letters, digits and hyphens, 63 at most"}
    if tz and not re.fullmatch(r"[A-Za-z0-9_+-]{1,32}(/[A-Za-z0-9_+-]{1,32}){0,2}", tz):
        return {"error": "a time zone is named as Region/City"}
    spin = None
    if spindown is not None and spindown != "":
        try:
            spin = int(spindown)
        except (TypeError, ValueError):
            spin = -1
        if spin not in SPINDOWN_MINUTES:
            return {"error": f"a spin-down is one of {', '.join(str(m) for m in SPINDOWN_MINUTES)} minutes, 0 for never"}
    if not host and not tz and spin is None:
        return {"error": "nothing to set"}
    cfg = {k: v for k, v in (("hostname", host), ("timezone", tz)) if v}
    if spin is not None:
        cfg["spindown"] = spin
    return _queue_system(principal, n, "machine", cfg, 120, "machine", cfg)


# An update of the controller's own machine asked for, said to the count
# (count.update_asked, server's): the release named, "" for the newest.
update_asked = lambda tag: None  # noqa: E731

# How many pushed-out versions stay on the boot menu: settings.os_keep.
keep_versions = lambda: 3  # noqa: E731


def node_os_kept(principal, node_id, verb, version):
    """An older version on the boot menu: `next` boots it once,
    `remove` takes it away. A system job on the own machine's node."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    rep = n.get("reported") or {}
    if not own_machine(n) or not (rep.get("os_image") or {}).get("version"):
        return {"error": "older versions are AerieOS's, on this machine"}
    if verb not in ("next", "remove"):
        return {"error": "next or remove"}
    if version not in {x.get("version") for x in (rep.get("os_kept") or {}).get("versions") or []}:
        return {"error": f"{version or 'that version'} is not kept on this machine"}
    why = _reachable(n)
    if why:
        return {"error": why}
    return _queue_system(principal, n, "os-kept", {"verb": verb, "version": version}, 120, "os-kept", {"verb": verb, "version": version})


def node_os_update(principal, node_id, release="", from_dir=""):
    """Update AerieOS on the controller's own machine: a
    system job on its node, whose root agent fetches the release's image
    files (or takes them from a folder on the machine), checks each against
    its sha256 and the slot against its build attestation, writes the slot
    not in use and names it for the next boot; the restart is the person's.
    Refused anywhere but a machine whose census says it runs the image."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    rep = n.get("reported") or {}
    if not own_machine(n) or not (rep.get("os_image") or {}).get("version"):
        return {"error": "updating the image is for a machine that runs AerieOS, on its own node; "
                         "a bare-metal install on another system updates its controller, a container install pulls its image"}
    if n.get("kind") != "agent" or not rep.get("administers"):
        return {"error": f"{n['name']}'s agent is not root on a managed machine, so it cannot write a slot"}
    why = _reachable(n)
    if why:
        return {"error": why}
    tag = str(release or "").strip()
    src = str(from_dir or "").strip()
    if tag and not re.fullmatch(r"v?\d+\.\d+\.\d+(?:-[a-z][a-z0-9]*\.\d+)?", tag):
        return {"error": "a release is named as its tag, vX.Y.Z or a dev build's vX.Y.Z-dev.N"}
    if src and (not src.startswith("/") or ".." in src.split("/") or len(src) > 300):
        return {"error": "the folder is a path on the machine, from /"}
    if not tag and not src:
        return {"error": "name the release (vX.Y.Z), or a folder on the machine holding its files"}
    r = _queue_system(principal, n, "os-update", {**({"release": tag} if tag else {"from": src}), "keep": keep_versions()}, 3600,
                      "os-update", {"release": tag, "from": src})
    if tag and not r.get("error"):
        update_asked(tag)
    return r


def on_stick():
    """Whether this controller's own machine runs AerieOS from a stick."""
    return any(own_machine(n) and ((n.get("reported") or {}).get("os_stick") or {}).get("stick") for n in node_list())


def workspace_held():
    """Why no project may be made, cloned or moved in here now, or "": on a
    stick the projects are never written to the stick,
    so until a system pool or a folder on the machine's disks holds them,
    they are held (system-pool's hold)."""
    for n in node_list():
        if not own_machine(n):
            continue
        s = (n.get("reported") or {}).get("os_stick") or {}
        if not s.get("stick"):
            return ""
        if s.get("projects_home") == "held":
            return ("this machine runs from a stick, and the spaces are never kept on it: on the Nodes page, create or adopt "
                    "a pool and name it the system pool, or name the folder on its disks the spaces are in")
        if s.get("projects_home") == "folder" and not s.get("projects_bound"):
            return f"the spaces folder {s.get('projects') or ''} is waiting for its disks to mount"
        return ""
    return ""


def projects_folder_places(n):
    """The places a stick's projects folder may be named in: the adopted
    disks' merged views and mounts (writable ones alone), its pools and its
    array, by mount point; each with whether it is writable."""
    rep = n.get("reported") or {}
    out = {}
    ad = rep.get("adopted") or {}
    for where, up in (ad.get("merged") or {}).items():
        if up and str(where).startswith("/"):
            out[str(where)] = bool(ad.get("writable"))
    for m in ad.get("mounts") or []:
        if m.get("mounted") and str(m.get("where") or "").startswith("/"):
            out[str(m["where"])] = not m.get("ro")
    for p in rep.get("pools") or []:
        if isinstance(p, dict) and str(p.get("mount") or "").startswith("/"):
            out[str(p["mount"])] = True
    if str((rep.get("array") or {}).get("mount") or "").startswith("/"):
        out[rep["array"]["mount"]] = True
    return out


def node_projects_folder(principal, node_id, path="", release=False):
    """A folder already on a stick machine's disks named as its projects
    folder: a controller moved here without its
    repositories finds them where the disks held them, nothing copied. The
    folder must lie inside an adopted share, a pool or the array, writable;
    the job says which of the controller's projects it holds, hands its files
    to the controller's account and restarts the controller on it. `release`
    lets it go. A system job on the own machine's node."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    rep = n.get("reported") or {}
    if not own_machine(n) or not (rep.get("os_stick") or {}).get("stick"):
        return {"error": "a spaces folder of the machine's own is a stick's: this machine does not run AerieOS from a stick"}
    if n.get("kind") != "agent" or not rep.get("administers"):
        return {"error": f"{n['name']}'s agent is not root on a managed machine, so it cannot name a folder"}
    cfg = {"release": True}
    if not release:
        path = os.path.normpath(str(path or "").strip()) if str(path or "").strip() else ""
        if not path.startswith("/") or "\n" in path:
            return {"error": "name the folder by its path, as /mnt/user/projects"}
        places = projects_folder_places(n)
        inside = [p for p in places if path != p and path.startswith(p.rstrip("/") + "/")]
        if not inside:
            return {"error": "name a folder inside the disks this machine adopted, a pool or the array (a share, as /mnt/user/projects)"}
        if not any(places[p] for p in inside):
            return {"error": "those disks were adopted read only, so the spaces could not be written there: adopt them writable first"}
        cfg = {"path": path, "names": sorted(str(x) for x in (project_names() or []))[:500]}
    elif not (rep.get("os_stick") or {}).get("projects"):
        return {"error": "no folder of the machine's own is the spaces folder"}
    why = _reachable(n)
    if why:
        return {"error": why}
    return _queue_system(principal, n, "projects-folder", cfg, 6 * 3600, "projects-folder",
                         {"path": cfg["path"]} if "path" in cfg else {"release": True})


def adopted_pools(rep):
    """The mount points of the pools this machine adopted, mounted and
    writable, whatever their filesystem: the census's pools are zpools alone,
    so a btrfs or XFS cache from the old system was no pool to pick.
    A data disk is not one: its slot is /mnt/diskN, and it carries the old
    system's parity."""
    rows = ((rep or {}).get("adopted") or {}).get("mounts") or []
    return [str(m["where"]) for m in rows if isinstance(m, dict) and m.get("where") and m.get("mounted") and not m.get("ro")
            and not re.search(r"/disk\d+$", str(m["where"]))]


def node_system_pool(principal, node_id, path="", aside=False):
    """A stick's system pool: the pool, by its mount point,
    where docker, containerd, libvirt, the toolchains and the projects write
    instead of the stick; a system job on the own machine's node, whose root
    agent moves them there and binds them at every boot. Refused anywhere
    but a stick boot, and for a mount point no pool or array of its census has."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    rep = n.get("reported") or {}
    if not own_machine(n) or not (rep.get("os_stick") or {}).get("stick"):
        return {"error": "a system pool is a stick's: this machine does not run AerieOS from a stick"}
    if n.get("kind") != "agent" or not rep.get("administers"):
        return {"error": f"{n['name']}'s agent is not root on a managed machine, so it cannot move a pool"}
    path = str(path or "").strip()
    mounts = {p.get("mount") for p in (rep.get("pools") or []) if isinstance(p, dict) and p.get("mount")}
    if (rep.get("array") or {}).get("mount"):
        mounts.add(rep["array"]["mount"])
    mounts |= set(adopted_pools(rep))
    if path not in mounts:
        return {"error": "name a pool or the array this machine has mounted (the Storage page makes one)"}
    why = _reachable(n)
    if why:
        return {"error": why}
    # The id this controller's restored configuration names as its own pool's:
    # that pool is taken back, never refused as another install's.
    return _queue_system(principal, n, "system-pool", {"path": path, "aside": aside is True, "adopt_id": install_id_kept()}, 6 * 3600,
                         "system-pool", {"path": path, "aside": aside is True})


def node_controller_update(principal, node_id, release=""):
    """Update a controller installed bare metal: a system job
    on its own machine's node, whose root agent runs the installer's
    --update (the release's bundle fetched and verified, the state gate,
    the switch, and a rollback by itself when the new build does not
    answer); the controller's account never does. Refused anywhere else,
    and on a machine that runs the AerieOS image: its root is the slot's,
    read-only under an overlay kept in memory, so a release laid out there
    is gone at the next restart while the state it migrated is not. Such a
    machine takes the image whole (node_os_update)."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if os.environ.get("AERIE_INSTALL", "") != "bare-metal" or not own_machine(n):
        return {"error": "updating from here is for a controller installed bare metal, on its own machine's node; "
                         "the container edition is updated by pulling its image"}
    rep = n.get("reported") or {}
    if (rep.get("os_image") or {}).get("version"):
        return {"error": f"{n['name']} runs the AerieOS image, which is updated whole: use Update under This controller's Updates"}
    if n.get("kind") != "agent" or not rep.get("administers"):
        return {"error": f"{n['name']}'s agent is not root on a managed machine, so it cannot run the installer"}
    why = _reachable(n)
    if why:
        return {"error": why}
    tag = str(release or "").strip()
    if tag and not re.fullmatch(r"v?\d+\.\d+\.\d+(?:-[a-z][a-z0-9]*\.\d+)?", tag):
        return {"error": "a release is named as its tag, vX.Y.Z or a dev build's vX.Y.Z-dev.N"}
    r = _queue_system(principal, n, "controller-update", {"release": tag} if tag else {}, 3600,
                      "controller-update", {"release": tag})
    if not r.get("error"):
        update_asked(tag)
    return r


def node_lockdown(principal, node_id):
    """Lock down a hosting-only node, the press for a box that may
    have been taken over: from this moment its agent may ask for nothing
    but the lockdown job and say how it went, which stops every container
    there (and keeps it from starting again at a boot), its nginx with
    them, and its door in; when that job ends, or LOCKDOWN_GRACE_S after
    the press if it never does, the node is retired and its credential
    revoked. Neither the agent's answer nor a container that is running is
    waited on to refuse it: a box that is not on our side would never
    let either go."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if n.get("kind") != "agent" or not host_only(n):
        return {"error": "Lock down is for a hosting-only node: another is stopped with Disable, "
                         "Drain or Un-enroll"}
    if n.get("state") == "retired":
        return {"error": f"{n['name']} is removed already, its credential revoked"}
    if (n.get("config") or {}).get("lockdown"):
        return {"error": f"{n['name']} is locking down already"}
    cfg = dict(n.get("config") or {}, lockdown={"at": int(time.time()), "by": str(principal)[:80]})
    _exec("UPDATE nodes SET config = ? WHERE id = ?", (json.dumps(cfg), node_id))
    _bump()
    # Anything else queued for it is never handed over (fits). Where the
    # job cannot go (its agent away or behind), nothing is waited for.
    r = job_add(principal, {"node": node_id}, "system", {"apply": "lockdown", "timeout": 240}) \
        if n.get("live") else {"error": "it is not answering"}
    if r.get("error"):
        node_state(principal, node_id, "retired")
        r = {"ok": True, "retired": True, "why": r["error"]}
    audit(principal, "node-lockdown", node_id, {"job": r.get("job", ""), "live": bool(n.get("live"))})
    t = threading.Timer(LOCKDOWN_GRACE_S + 1, lambda: lockdown_over(node(node_id) or {})
                        and node_state(f"node:{node_id}", node_id, "retired"))
    t.daemon = True
    t.start()
    return r


def reset_unenroll(principal, ids, stores=False):
    """Un-enroll these nodes ahead of a Reset, so
    each machine is clean to enroll again afterwards: a node AerieOS
    provisioned and can reach is uninstalled, its job retiring it when the
    machine reports done; any other is retired here, its tokens revoked.
    [{id, name, how, error}], how being "uninstall" or "retired"."""
    out = []
    for nid in ids:
        n = node(nid)
        if not n or n.get("kind") != "agent" or n.get("state") == "retired":
            continue
        row = {"id": nid, "name": n["name"]}
        if n.get("live") and (n.get("reported") or {}).get("sandbox"):
            r = node_uninstall(principal, nid, {"stores": stores, "configured": True, "doors": True})
            row.update(how="uninstall", error=r.get("error") or "", job=r.get("job") or "")
        else:
            r = node_state(principal, nid, "retired")
            row.update(how="retired", error=(r or {}).get("error") or "")
        out.append(row)
    return out


def node_door(principal, node_id, on):
    """The door in for SSH on or off: a system job the agent answers
    by starting or stopping the door's client, cloudflared's service.
    Only a node provisioned with one."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    kind = ((n.get("reported") or {}).get("door") or (n.get("config") or {}).get("door") or {}).get("kind")
    if kind != "cloudflared":
        return {"error": f"{n['name']} was provisioned with no door in: Enroll node's SSH door sets one up"}
    why = _reachable(n)
    if why:
        return {"error": why}
    return _queue_system(principal, n, "door", {"on": on is not False}, 300, "node-door", {"on": on is not False})


def node_gpu_display(principal, node_id):
    """Set the GPU display up on a node from its row: a system job
    the agent answers with bb-sandbox gpu, which starts a headless X server
    on the card, on the driver the Library installed, and says
    whether a reboot has to follow. The machine's own answer decides: a node with no card gets that
    said, not refused here."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if n.get("kind") != "agent":
        return {"error": "only an agent node has a GPU display to set up"}
    if not (n.get("reported") or {}).get("sandbox"):
        return {"error": "only a node provisioned as an AerieOS sandbox is set up from here: "
                         "on the machine, sudo bb-sandbox gpu"}
    # The display runs on the driver and does not install it: the
    # driver's card in the Library is the one place it is installed.
    gd = (n.get("reported") or {}).get("gpu_driver")
    if isinstance(gd, dict) and not gd.get("installed"):
        return {"error": f"the NVIDIA driver is not installed on {n['name']}: install it on "
                         "the Library with that node picked first; the display runs on it"}
    why = _reachable(n)
    if why:
        return {"error": why}
    return _queue_system(principal, n, "gpu", {}, 1800, "node-gpu-display")


def node_gpu_display_off(principal, node_id):
    """Stop rendering the emulator on the card: a system job the
    agent answers with bb-sandbox gpu-off, which stops the headless X
    server and leaves the driver alone; an emulator there renders in
    software from its next start."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if n.get("kind") != "agent" or not (n.get("reported") or {}).get("sandbox"):
        return {"error": "only a node provisioned as an AerieOS sandbox is changed from here: "
                         "on the machine, sudo bb-sandbox gpu-off"}
    why = _reachable(n)
    if why:
        return {"error": why}
    return _queue_system(principal, n, "gpu-off", {}, 300, "node-gpu-display-off")


def node_gpu_compute(principal, node_id, on):
    """Whether sessions and jobs on this node may compute on its NVIDIA
    card: on unless switched off. Off, a session started there from
    now on has CUDA told there is no device and the device CUDA needs
    covered in its view; the emulator's rendering is its own switch."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if n["kind"] != "agent":
        return {"error": "only an agent node runs sessions"}
    conf = dict(n.get("config") or {})
    if on:
        conf.pop("no_gpu_compute", None)
    else:
        conf["no_gpu_compute"] = True
    _exec("UPDATE nodes SET config = ? WHERE id = ?", (json.dumps(conf), node_id))
    _touch(node_id, principal, "node-gpu-compute", {"on": bool(on)})
    return {"ok": True, "on": bool(on)}


# The jobs a Reboot or a Shut down waits for, and how the refusal names each.
POWER_WAITS = {"toolchain": "a toolchain install or removal", "image": "a system image install"}
# How long a Reboot or a Shut down waits for what the node is running to
# end before it says so and gives up; Go now on the row ends the wait.
POWER_QUIET_S = 1800


def _power_job(j):
    """A Reboot or a Shut down: it takes the node's new work away from the
    press and waits for what is running there to end (_update_gate)."""
    sp = j.get("spec") or {}
    return j.get("type") == "system" and sp.get("apply") in ("reboot", "poweroff")


def node_power(principal, node_id, what, force=False):
    """Reboot or shut a node down from its row, as an orderly stop: from the
    press the node is handed nothing new, what it is running is waited for
    (power_pending says the wait, node_power_now ends it), and then the
    agent ends the sessions, shuts its VMs down cleanly and powers the
    machine off or restarts it a few seconds out, so the job's result
    reaches here before the agent goes with it. Its containers are stopped
    by Docker's own shutdown, which stops each in turn and starts again at
    the boot the ones that restart. A node that was paused stays paused; one
    that was taking work takes it again when it is back, with nothing to
    press. `force` is a shut down that waits for nothing and stops nothing
    first, for a machine that is stuck. Refused where nothing from here
    would reach the machine (its agent away), where the machine is this
    controller's own (rebooted from its host, not from the dashboard it
    runs), and on a locked node."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if what not in ("reboot", "poweroff"):
        return {"error": "power is reboot or poweroff"}
    if force and what != "poweroff":
        return {"error": "only a shut down is forced"}
    verb = "reboot" if what == "reboot" else "shut down"
    if n.get("kind") != "agent":
        return {"error": f"{n['name']} is the controller's own machine: {verb} it from its host, "
                         "not from the dashboard running on it"}
    why = _reachable(n, also=f": {verb} it from its console or its hypervisor")
    if why:
        return {"error": why}
    if force:
        # A wait already under way is ended by it: the one job that goes.
        for j in (_job_out(r) for r in _rows("SELECT * FROM jobs WHERE node = ? AND type = 'system' AND state = 'queued'", (node_id,))):
            if _power_job(j):
                job_cancel(principal, j["id"])
        return _queue_system(principal, n, "poweroff", {"force": True}, 60, "node-poweroff-forced")
    if power_pending(node_id):
        return {"error": f"{n['name']} is already on its way to a {verb if what == 'reboot' else 'shut down'}: Go now on its row ends the wait"}
    # ...nor under an install: a restart in the middle of apt, or of a
    # toolchain being unpacked, leaves it half on the machine,
    # so it waits for one to end (job_waits), saying so.
    busy = [j["type"] for j in jobs_for(node_id=node_id, active=True, n=20)
            if j.get("type") in POWER_WAITS]
    r = _queue_system(principal, n, what, {}, 60, "node-" + what)
    if r.get("ok") and busy:
        r["waits"] = f"{POWER_WAITS[busy[0]]} is running on {n['name']}: it {verb}s once that has finished"
    return r


def power_pending(node_id):
    """{what, job, since, waiting: [words], force} while a Reboot or a Shut
    down is queued for this node or running on it, else None: what its row
    says, and why no session starts there meanwhile."""
    for j in (_job_out(r) for r in _rows("SELECT * FROM jobs WHERE node = ? AND type = 'system' AND "
                                          "state IN ('queued', 'assigned', 'running') ORDER BY queued, id", (node_id,))):
        if not _power_job(j):
            continue
        busy = _rows("SELECT type, COUNT(*) AS n FROM jobs WHERE node = ? AND state IN ('assigned', 'running') AND id != ? "
                     "GROUP BY type", (node_id, j["id"])) if j["state"] == "queued" else []
        return {"what": (j.get("spec") or {}).get("apply"), "job": j["id"], "since": int(j.get("queued") or 0),
                "state": "waiting" if j["state"] == "queued" else "going",
                "waiting": [f"{b['n']} {b['type']}" for b in busy],
                "force": bool(((j.get("spec") or {}).get("config") or {}).get("force"))}
    # ...and after the job, until the machine is down or back.
    n = _node(node_id)
    gone = power_gone(n) if n else None
    if gone:
        return {"what": gone["what"], "job": "", "since": gone["since"], "state": "gone", "waiting": [], "force": False}
    return None


# How long after its job a machine is still read as on its way: a restart
# until its agent says hello again, a shut down until it has gone quiet.
POWER_GONE_S = {"reboot": 600, "poweroff": 120}


def power_gone(n, last=None, now=None):
    """{what, since} between a Reboot's or a Shut down's job ending and the
    machine being down or back, else None. The agent reports the job done
    a few seconds before the machine goes, so its row had no power job and
    a node that still read as answering, with nothing said, until it had
    been quiet long enough to be read as away. `last` is the node's last
    finished system job, where the caller has it."""
    now = time.time() if now is None else now
    if last is None:
        rows = _rows("SELECT spec, state, ended FROM jobs WHERE node = ? AND type = 'system' AND state IN "
                     "('succeeded', 'failed', 'canceled') ORDER BY ended DESC, rowid DESC LIMIT 1", (n["id"],))
        if not rows:
            return None
        try:
            last = {"what": json.loads(rows[0]["spec"]).get("apply", ""), "state": rows[0]["state"], "ended": rows[0]["ended"]}
        except (ValueError, TypeError, AttributeError):
            return None
    what, ended = last.get("what"), int(last.get("ended") or 0)
    if what not in POWER_GONE_S or last.get("state") != "succeeded" or now - ended > POWER_GONE_S[what]:
        return None
    # Said hello since: it is back (or never went).
    if int((n.get("reported") or {}).get("at") or 0) > ended:
        return None
    # Shut down and quiet: off, which its row says in its own words.
    if what == "poweroff" and not n.get("live"):
        return None
    return {"what": what, "since": ended}


def node_power_now(principal, node_id):
    """Go now: the Reboot or Shut down that is waiting for the node's work
    to end stops waiting. What is still running there is cut, as it was by
    every power-off before the wait existed; the sessions are still ended
    and the VMs still shut down first."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    for j in (_job_out(r) for r in _rows("SELECT * FROM jobs WHERE node = ? AND type = 'system' AND state = 'queued' "
                                          "ORDER BY queued, id", (node_id,))):
        if _power_job(j):
            spec = dict(j.get("spec") or {})
            spec["config"] = dict(spec.get("config") or {}) | {"now": True}
            if _exec("UPDATE jobs SET spec = ? WHERE id = ? AND state = 'queued'", (json.dumps(spec), j["id"])).rowcount:
                _jstate_bump()
                audit(principal, "node-power-now", node_id, {"job": j["id"]})
                _notify()
                return {"ok": True, "job": j["id"]}
    return {"error": f"nothing on {n['name']} is waiting to reboot or shut down"}


def os_install(n, disk, features):
    """AerieOS laid out on a disk of the controller's own machine, from the
    medium it started from: the job the installer's page asks for
    (osinstall), which the node's agent holds to a boot the medium's menu
    asked the installer of and to a disk its own list offers."""
    return _queue_system("installer", n, "os-install", {"disk": disk, "features": list(features or [])}, 2 * 3600 + 600,
                         "os-install", {"disk": disk})


def os_install_restart(n):
    """...and the restart from that disk, which the page asks for once the
    medium is out. The own machine's, where node_power refuses: nothing is
    signed in or running on a machine that is only being installed."""
    return _queue_system("installer", n, "reboot", {}, 60, "os-install-restart")


# The system jobs that update the controller's own machine.
UPDATE_APPLIES = ("os-update", "controller-update")


def update_at_work(node_id):
    """The update of the controller's own machine queued or at work on its
    node, or {}: {job, release, state}, release the version it names (""
    for one taken from a folder) and state queued or running. What the
    Updates section says while it runs, on every page that draws it."""
    if not node_id:
        return {}
    for j in jobs_for(node_id=node_id, type="system", active=True, n=20):
        spec = j.get("spec") if isinstance(j.get("spec"), dict) else {}
        if spec.get("apply") in UPDATE_APPLIES:
            cfg = spec.get("config") if isinstance(spec.get("config"), dict) else {}
            return {"job": j["id"], "release": str(cfg.get("release") or "").lstrip("v"),
                    "state": "queued" if j["state"] == "queued" else "running"}
    return {}


def system_job_for(node_id, skip=""):
    """The system job at work on a node, if any: one at a time, because two
    applies racing on one fstab is not a state anybody wants. One pressed
    meanwhile is queued, not refused, and job_next hands it over once this
    has ended (the first-run page sent each only when the last had
    ended, and every other page refused the second press). A light one (a
    quick root command) neither waits nor is waited for."""
    for j in jobs_for(node_id=node_id, type="system", active=True, n=20):
        if j["state"] in ("assigned", "running") and j["id"] != skip and not (j.get("spec") or {}).get("light"):
            return j
    return None


def apply_cfg(desired, what):
    """The half of a desired config an apply of `what` carries. Its own
    function because node_list compares a finished job's spec against it to
    decide whether that job is still about the record as it stands, and a
    second copy of this shape would make a stale failure look current, or
    the other way about, whenever either moved."""
    desired = desired or {}
    if what == "storage":
        return {"mounts": desired.get("mounts") or [], "stores": desired.get("stores") or {},
                "keep": desired.get("keep") or []}
    if what == "network":
        return {"network": desired.get("network") or {}}
    return None


def node_apply(principal, node_id, what):
    """Queue the system job that makes the node match its desired config:
    storage (mounts and stores) or network, which is its own job because it
    is the one that can cut the cord (the agent reverts it if it cannot dial
    back in). Offered only to a live agent node that enrolled as a sandbox;
    the agent refuses without the stamp as well, whatever this says."""
    if what not in ("storage", "network"):
        return {"error": "apply storage or network"}
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if n["kind"] != "agent":
        return {"error": "only an agent node takes system jobs"}
    if not (n.get("reported") or {}).get("sandbox"):
        return {"error": "this node was not provisioned as an AerieOS sandbox "
                         "(no bb-sandbox on it), so system jobs are not offered to it"}
    if n["state"] != "online":
        return {"error": f"the node is {n['state']}; system jobs go to an online node"}
    if node_locked(n):
        return {"error": node_locked(n)}
    desired = (n.get("config") or {}).get("desired") or {}
    if not desired:
        return {"error": "nothing to apply; save a configuration first"}
    cfg = apply_cfg(desired, what)
    # A storage apply that repoints a store copies what is in it first, and a
    # toolchain store is tens of gigabytes: fifteen minutes is the right ceiling
    # for mounting a share and the wrong one for moving one. `cache` is not
    # copied (the agent says why), so it does not buy the longer clock.
    timeout = 900
    quiet = False
    if what == "storage":
        rep = (n.get("reported") or {}).get("stores") or {}
        if any(p and role != "cache" and (rep.get(role) or {}).get("path")
               and str((rep.get(role) or {}).get("path")).rstrip("/") != str(p).rstrip("/")
               for role, p in (desired.get("stores") or {}).items()):
            timeout = 6 * 3600 + 900
            # ...and it waits for the node to be quiet, and holds it while it
            # runs: sessions keep running and are told.
            quiet = True
    return _queue_system(principal, n, what, cfg, timeout, "node-apply", {"what": what}, **({"quiet": True} if quiet else {}))


def node_to_sync(principal, node_id):
    """Back onto its synced copy from off: the node holds its bound
    projects again, each copied down before a session there starts. The
    one way a node holds them; no node mounts the projects share."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if n["kind"] != "agent":
        return {"error": "only an agent node holds a synced copy"}
    conf = dict(n.get("config") or {})
    if (conf.get("workspace") or "sync") == "sync":
        return {"error": f"{n['name']} already holds its spaces as a synced copy"}
    if conf.get("clean") and not sync_cleaned(n):
        return {"error": f"{n['name']} is still removing its last copy; move it once that is done"}
    if node_locked(n):
        return {"error": node_locked(n)}
    conf["workspace"] = "sync"
    conf.pop("clean", None)
    conf.pop("leaving", None)
    _set_conf(node_id, conf)
    _touch(node_id, principal, "node-to-sync", {})
    return {"ok": True}


# ---- leaving a synced copy ------------------------------------------------------
#
# The way back from node_to_sync, in three presses with the node's word
# between them: Stop syncing ends the sessions and holds new ones while the
# agent sends up what is waiting (files, and conversations: claudesync.py);
# Clean up /workspace, offered once the node says nothing is left, has the
# agent remove its copies; and from there the node stays off, or moves to
# a synced copy again. There is no way back to the projects share: no node
# mounts the controller's disk. A copy is never
# removed while anything in it has not reached the controller: it may be
# the only place a change lives.

def _leave_check(node_id):
    n = node(node_id)
    if not n:
        return None, {"error": "no such node"}
    if n["kind"] != "agent":
        return None, {"error": "only an agent node holds a synced copy"}
    if node_locked(n):
        return None, {"error": node_locked(n)}
    return n, None


def _set_conf(node_id, conf):
    _exec("UPDATE nodes SET config = ? WHERE id = ?", (json.dumps(conf), node_id))
    _synced["at"] = 0.0
    # A hint naming no project: the agent asks again now how it holds them.
    sync_hint(node_id, "", 0)


def sync_drained(n):
    """Whether a leaving node has said nothing is left to send, after a
    whole walk of every project and a fresh look at its conversations."""
    d = (n.get("reported") or {}).get("sync_drain") or {}
    return bool(d.get("walked")) and not d.get("files") and not d.get("claude")


def sync_cleaned(n):
    """The node's answer to the clean-up asked of it, or None while it is
    still to come."""
    conf = n.get("config") or {}
    c = (n.get("reported") or {}).get("sync_clean") or {}
    return c if conf.get("clean") and c.get("token") == conf.get("clean") else None


def node_sync_stop(principal, node_id):
    """Stop syncing: the node's sessions ended and new ones held while what
    is waiting there goes up."""
    n, no = _leave_check(node_id)
    if no:
        return no
    conf = dict(n.get("config") or {})
    if (conf.get("workspace") or "sync") != "sync":
        return {"error": f"{n['name']} holds no spaces to stop syncing"}
    if conf.get("leaving"):
        return {"error": f"{n['name']} is already leaving its synced copy"}
    ended = []
    for s in (node_sessions().get(node_id) or ("", []))[1]:
        name = str((s or {}).get("name") or "")
        if name and not session_kill(node_id, name).get("error"):
            ended.append(name)
    conf["leaving"] = True
    _set_conf(node_id, conf)
    _touch(node_id, principal, "node-sync-stop", {"ended": len(ended)})
    return {"ok": True, "ended": ended}


def node_sync_resume(principal, node_id):
    """Keep syncing after all: a node still leaving holds sessions again."""
    n, no = _leave_check(node_id)
    if no:
        return no
    conf = dict(n.get("config") or {})
    if (conf.get("workspace") or "sync") != "sync" or not conf.get("leaving"):
        return {"error": f"{n['name']} is not leaving its synced copy"}
    conf.pop("leaving", None)
    _set_conf(node_id, conf)
    _touch(node_id, principal, "node-sync-resume", {})
    return {"ok": True}


def node_sync_clean(principal, node_id):
    """Clean up /workspace: the node off its synced copy, and asked to remove
    the copies, which it does once and answers by the token."""
    n, no = _leave_check(node_id)
    if no:
        return no
    conf = dict(n.get("config") or {})
    syncing = (conf.get("workspace") or "sync") == "sync"
    if syncing and not conf.get("leaving"):
        return {"error": f"press Stop syncing on {n['name']} first, so nothing is lost"}
    if syncing:
        if reachable(n):
            return {"error": f"{n['name']} is not answering, so it cannot say whether everything there has gone up"}
        if not sync_drained(n):
            d = (n.get("reported") or {}).get("sync_drain") or {}
            left = [f"{d['files']} file change{'s' if d['files'] != 1 else ''}" if d.get("files") else "",
                    f"{d['claude']} conversation file{'s' if d['claude'] != 1 else ''}" if d.get("claude") else ""]
            left = [x for x in left if x]
            return {"error": f"{n['name']} still has " + " and ".join(left) + " to send up; it is removed once they are there"
                    if left else f"{n['name']} has not finished looking at every file yet; try again in a moment"}
    conf["workspace"] = "off"
    conf.pop("leaving", None)
    conf["clean"] = secrets.token_hex(8)
    _set_conf(node_id, conf)
    _touch(node_id, principal, "node-sync-clean", {"token": conf["clean"]})
    return {"ok": True}



# Set by server.py at boot, because toolchains.py imports this one and the
# catalog is its business, not the registry's. Empty (a store that did not
# open) simply means the node keeps its built-in answer.
layout_of = lambda: []
bundle_digest = lambda: ""
# (the digest of the list of the files a release ships in that bundle, as
# this install holds them; whether this build's signature names that list):
# workspace.bundle()'s `files` and `files_signed`, set by server.py.
bundle_files = lambda: ("", False)   # noqa: E731
idle_minutes = lambda: 0            # noqa: E731  (idle.minutes, injected by server.py)
# {"on", "own"} for a node's agent: whether its sessions are kept to
# their own project's network, and what each project owns there
# (devapp.session_net_own, joined by server.py).
session_net_for = lambda nid: None  # noqa: E731
# A project's file access (ftp.for_node): the servers this node runs.
ftp_for = lambda nid: []  # noqa: E731
# server.session_tokens_for: fresh credentials for the Claude sessions alive
# on one node, so a session idle past its token's life is not locked out of
# its own controller. Injected, because minting is users.py's and the
# project list is the server's, and neither is the node store's business.
session_tokens_for = lambda nid, sessions: []   # noqa: E731


# Called with the node id when an agent dials in after being unheard: the
# doctor's cached lines about nodes are wrong the moment this happens, and
# waited out a half-hour cache after a reboot.
came_back = None
# Nodes whose toolchains are checked on the next turn of the weekly loop
# rather than at the week (toolchains.node_checks_due): one that came back
# from offline, or whose agent is a new file, which means it started again
# (check for updates at a node's start up).
checks_wanted = set()
# Called with the node id when a node is retired: its directory on the
# toolchain stores it used is taken off by a node that reaches them
# (toolchains.retired_clean_due).
was_retired = None


def agent_built(ag, digest, shipped, built):
    """When the agent a node runs was built, on its record: this
    controller's own image build, written the first time the node reports
    the agent this controller ships, and kept with that digest while it runs
    it, so a node left on an older one still says when that one was made.
    Gone with a digest it was not written for."""
    if ag.get("digest") != digest:
        ag.pop("built", None)
        ag.pop("since", None)
    built = str(built or "").strip()[:32]
    if digest and digest == shipped and built and not ag.get("built"):
        ag["built"] = built
    # ...and when it was first heard on that agent: what one node first
    # counts a node's ten minutes on a new build from (first_wait).
    if digest and digest == shipped and not ag.get("since"):
        ag["since"] = int(time.time())


def keep_clean(keep):
    """The agent's report on the session tokens it keeps, checked:
    {said: [{at, key, msg}] (the last eight), ok: when one was last kept}."""
    if not isinstance(keep, dict):
        return None
    said = []
    for x in (keep.get("said") if isinstance(keep.get("said"), list) else [])[-8:]:
        if isinstance(x, dict):
            try:
                said.append({"at": int(x.get("at") or 0), "key": str(x.get("key") or "")[:80],
                             "msg": str(x.get("msg") or "")[:300]})
            except (TypeError, ValueError):
                continue
    try:
        ok = int(keep.get("ok") or 0)
    except (TypeError, ValueError):
        ok = 0
    # Who opened an account's token there that was neither the account nor
    # the agent: the account read off the home in the path.
    reads = []
    for x in (keep.get("reads") if isinstance(keep.get("reads"), list) else [])[-32:]:
        if not isinstance(x, dict):
            continue
        path = str(x.get("path") or "")[:240]
        m = re.search(r"/users/(u_[0-9a-f]{8})/", path)
        try:
            reads.append({"at": int(x.get("at") or 0), "path": path, "account": m.group(1) if m else "",
                          "pid": int(x.get("pid") or 0), "uid": int(x.get("uid") if x.get("uid") is not None else -1),
                          "comm": re.sub(r"[^\w .:+()/@-]", "", str(x.get("comm") or ""))[:32]})
        except (TypeError, ValueError):
            continue
    return {"said": said, "ok": ok, "reads": reads}


def token_reads_audit(n, old, new):
    """Each token read this hello carries that the last did not, onto the
    audit as the node's: a row per reader, kept with the rest of history."""
    seen = {(r["at"], r["pid"], r["path"]) for r in (old or {}).get("reads") or []}
    for r in (new or {}).get("reads") or []:
        if (r["at"], r["pid"], r["path"]) not in seen:
            audit(f"node:{n.get('name') or n['id']}", "token-read", r["account"] or n["id"],
                  {"path": r["path"], "pid": r["pid"], "uid": r["uid"], "comm": r["comm"], "at": r["at"]})


TOKEN_READ_DAYS = 7


def token_attention():
    """The bell's rows: a node where something other than an
    account or the agent opened an account's coding-agent token in the last
    week, kind token-read, keyed on the newest read so a dismissal holds
    until another one."""
    out = []
    since = time.time() - TOKEN_READ_DAYS * 86400
    for n in node_list():
        reads = [r for r in ((n.get("agent") or {}).get("keep") or {}).get("reads") or [] if r.get("at", 0) > since]
        if n["kind"] != "agent" or not reads:
            continue
        last = max(reads, key=lambda r: r["at"])
        out.append({"kind": "token-read", "node": n["name"], "id": n["id"], "at": last["at"],
                    "count": len(reads), "comm": last["comm"], "uid": last["uid"], "pid": last["pid"],
                    "path": last["path"], "account": last["account"]})
    # ...and a node whose retired token was presented again.
    for n in node_list():
        ru = (n.get("agent") or {}).get("token_reuse")
        if isinstance(ru, dict) and ru.get("at"):
            out.append({"kind": "token-reuse", "node": n["name"], "id": n["id"], "at": int(ru["at"])})
    # ...and one whose agent is being turned away, not merely quiet:
    # it says why, and that enrolling it again is the way back.
    for n in node_list():
        rf = (n.get("agent") or {}).get("refused")
        if n.get("state") != "retired" and isinstance(rf, dict) and rf.get("at"):
            out.append({"kind": "node-refused", "node": n["name"], "id": n["id"], "at": int(rf["at"]),
                        "since": int(rf.get("since") or rf["at"]), "why": str(rf.get("why") or "")})
    return out


# The pin of the controller's own TLS key (tls.key_pin), set by the server;
# "" while no certificate is loaded, and wherever nothing set it.
tls_pin = lambda: ""  # noqa: E731
# ...and what an enrollment names the controller as, and holds its https to,
# for the address a node is to dial (tls.node_reach): (address, pin).
tls_reach = lambda url: (url, "")  # noqa: E731
# A move prepared, per node (move.for_node), set by the server; {} when none.
move_for_node = lambda nid: {}  # noqa: E731
# ...and the node's hello on the controller a move landed on.
move_here = lambda nid: None  # noqa: E731
# Whether a move is armed here, which holds every node's token still.
move_armed = lambda: False  # noqa: E731
# The install id the state keeps for this machine's system pool: seen
# from the census once the pool is set, read for the system-pool step.
install_id_seen = lambda iid: None  # noqa: E731
install_id_kept = lambda: ""  # noqa: E731


# The shares a restored own machine served (move.RESHARE, written by the
# restore's carry): {node, shares, tries}.
RESHARE = "reshare.json"


def reshare_due(nid, rep):
    """A configuration restored onto the machine it came from brought the
    shares it served, which the machine no longer serves (its removal took
    them, or it is a new stick): at the machine's first hello as itself,
    each one it does not report is served again, as an adopted system's
    are, in one job. Kept for the next hello where the job could not be
    queued, three times at most."""
    if not db.STATE:
        return
    f = Path(db.STATE) / RESHARE
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(d, dict) or d.get("node") != nid:
        return
    have = {s.get("name") for s in (rep.get("shares") or []) if isinstance(s, dict)}
    missing = [{"name": s.get("name"), "path": s.get("path"), "smb": s.get("smb") or {}, "nfs": s.get("nfs") or {}}
               for s in d.get("shares") or [] if isinstance(s, dict) and s.get("name") not in have]
    r = node_storage_share("restore", nid, {"share": "set-many", "shares": missing}) if missing else {"ok": True}
    tries = int(d.get("tries") or 0) + 1
    if r.get("ok") or tries >= 3:
        with contextlib.suppress(OSError):
            f.unlink()
        return
    with contextlib.suppress(OSError):
        tmp = f.with_name(f.name + ".new")
        tmp.write_text(json.dumps({**d, "tries": tries}), encoding="utf-8")
        os.replace(tmp, f)


def twins_retired(nid, rep):
    """This machine's own node, saying hello with its fingerprint of
    /etc/machine-id: any other record of the controller's own machine with
    the same fingerprint is one a restore made before it took its record
    back (move._same_machine) left beside it, which no agent answers for.
    Retired, as Remove does, so no page picks it for the machine and says
    the machine is not answering."""
    m = str(rep.get("machine") or "")
    if not m:
        return
    for o in node_list():
        if o["id"] != nid and own_machine(o) and o.get("state") != "retired" \
                and str((o.get("reported") or {}).get("machine") or "") == m:
            node_state("system", o["id"], "retired")


def hello(nid, census, addr, version="", digest="", running=None, keep=None, rotates=False, back=None):
    """The agent on connect: refresh the census, record the version it is
    running, and answer with what the controller expects of it: the
    transports, the poll window, the node's own capabilities (so it can
    refuse outside them, door 7) and the controller's agent file digest
    (so self-update is a comparison, door 4).

    `running` is the jobs the agent has going right now. An agent that
    restarted has none, and the rows this side still had as running there
    are then failed as lost: a subprocess does not survive its parent, so
    a row saying otherwise would say it forever."""
    # Read and written under the store's lock, the row read afresh:
    # a hello, a heartbeat or a session report landing between this
    # read and its write was written over, the census with it.
    with _lock:
        n = _node(nid)
        if not n:
            return {"error": "no such node"}
        was_live = bool(n.get("live"))
        if str((n.get("agent") or {}).get("digest") or "") != str(digest or "")[:80]:
            checks_wanted.add(nid)
        ag = n.get("agent") or {}
        if isinstance(running, list):
            jobs_reconcile(nid, [str(j) for j in running])
            ag["held"] = jobs_held(nid, [str(j) for j in running])
        agent_built(ag, str(digest)[:80], agent_file()["digest"], os.environ.get("AERIE_IMAGE_BUILT", ""))
        ag.update({"version": str(version)[:40], "digest": str(digest)[:80],
                   "addr": addr, "last_seen": int(time.time()),
                   })
        ag.pop("refused", None)
        # An update this node would not run and went back from, in the
        # shapes this side keeps; gone once it says none.
        went = agent_back(back)
        if went:
            ag["back"] = went
        else:
            ag.pop("back", None)
        # Why an idle session's token was not refreshed here, said by the agent
        # that tried.
        kc = keep_clean(keep)
        if kc is not None:
            token_reads_audit(n, ag.get("keep"), kc)
            ag["keep"] = kc
        rep = n.get("reported") or {}
        # The tmux sessions ride the HEARTBEAT, not the census, so the live set is
        # what the last one recorded rather than anything hello was handed. Read
        # before _census replaces the record below.
        live_sessions = rep.get("sessions") or []
        sample = rep.get("sample")
        # When this census was taken. The heartbeat is every 25 seconds but the
        # census only rides hello, every ten minutes, so "when did the node last
        # dial in" is not the same question as "how old is this answer", and it
        # is the second one a refusal is reasoning from.
        census_at = int(time.time())
        # What only the heartbeat carries is kept across the census replacing
        # the record: dropped, a synced project read as not copied (the session
        # gate held it) and the node's sessions as none (Move to a synced copy
        # ended nothing) until the next heartbeat, and hellos come every half
        # minute or so on a busy node.
        beat = {k: rep[k] for k in ("sessions", "published", "sync", "sync_drain", "sync_clean") if k in rep}
        rep = _census(census)
        rep["at"] = census_at
        # ...and which build of the controller read it: another keeps what
        # that one dropped (reread).
        ag["read_by"] = str(bundle_digest() or "")
        # A pool marked with the id this controller's restored state keeps
        # is its own from before, never another install's.
        st = rep.get("os_stick")
        if isinstance(st, dict) and st.get("other_marks") and install_id_kept():
            kept = install_id_kept()
            st["others"] = [p for p in st.get("others") or [] if st["other_marks"].get(p) != kept]
        if sample:
            rep["sample"] = sample
        rep.update(beat)
        _exec("UPDATE nodes SET agent = ?, reported = ?, os = ?, arch = ? "
              "WHERE id = ?", (json.dumps(ag), json.dumps(rep), rep["system"],
                               rep["arch"], nid))
    _bump()
    if not was_live:
        _revived(nid)
    ours = agent_file()
    # A node here after a move landed: off the not-yet-here list.
    move_here(nid)
    # ...and a restored own machine's shares, served again (reshare_due).
    if own_machine(n):
        reshare_due(nid, rep)
        twins_retired(nid, rep)
    # The id this machine's system pool is marked with, kept in the state
    # once the pool is set so a backup carries it.
    st = rep.get("os_stick") or {}
    if own_machine(n) and st.get("ready") and st.get("install_id"):
        install_id_seen(st["install_id"])
    moving = move_for_node(nid)
    # The key the node knocks under at the new home (the agent's follow):
    # this controller's own, which goes there with the rest of its state.
    # Said on this channel, which the node holds to that key already.
    if moving and tls_pin():
        moving = {**moving, "pin": tls_pin()}
    return {"ok": True, "transports": ["longpoll"],
            "poll": POLL_S, "node": {"id": nid, "name": n["name"],
                                     "state": n["state"],
                                     "capabilities": n["capabilities"],
                                     "concurrency": n["concurrency"]},
            "agent": {"digest": ours["digest"], "version": ours["version"],
                      **({"sig": agent_sig(ours["digest"])} if agent_sig(ours["digest"]) else {}),
                      **agent_release_keys(), **agent_spare_said()},
            # The pin of this controller's own key, where its port answers a
            # handshake under it (tls.key_pin): a node on plain http asks
            # the same address over TLS under it and stays there, and one
            # that pinned the certificate pins the key (the agent's
            # channel_move). Left out where there is none; an agent from
            # before this reads none of it.
            **({"tls": {"pin": tls_pin()}} if tls_pin() else {}),
            # Where every toolchain lands, from the catalog: the node has no
            # catalog of its own, and this is what stops it keeping a second
            # copy of the answer that drifts from ours.
            "layout": layout_of() or None,
            # The bb bundle's digest (roadmap #24): a node keeps an unpacked
            # copy for the sessions it runs, and refreshes it when this moves.
            "bundle": "" if host_only(nid) else bundle_digest() or "",
            # A hosting-only node is told so, and keeps no session half, no
            # synced copy and no bb of its own (host_only).
            "host_only": host_only(nid),
            # Published ports bound to 127.0.0.1 by default there.
            "ports_local": ports_local_on(nid),
            # Each account a Unix user of its own there.
            "account_users": account_users_on(nid),
            # ...and, on the controller's own machine, the accounts' SMB
            # passwords as Samba keeps them: its agent imports
            # them and removes the ones gone.
            "smb_users": (smb_users() if smb_users and own_machine(n) else []),
            # ...and what each added pack is configured with on this node:
            # its values, the secrets opened, for the pack's verbs.
            "pack_config": (pack_config(nid) if pack_config else []),
            # ...and each account's own answers there, written
            # into that account's home on the node.
            "pack_people": (pack_people(nid) if pack_people else []),
            # ...and the other disks and shares it mounts.
            "ext_mounts": (ext_mounts() if ext_mounts and own_machine(n) else []),
            # ...and the backups it copies.
            "store_backups": (store_backups() if store_backups and own_machine(n) else []),
            # ...and its encrypted pools' passphrases: the kept ones, and an
            # offered one until the census says the pool is open; none in Safe mode.
            "pool_keys": (pool_keys({p["name"] for p in (n.get("reported") or {}).get("pools") or [] if not p.get("locked")})
                          if pool_keys and own_machine(n) else []),
            # ...and its coding agents' sign-ins sealed there, with
            # each account's X25519 public to seal them with.
            "token_seal": token_seal_on(nid),
            "token_pubs2": (token_pubs(nid) if token_pubs and token_seal_on(nid) else {}),
            # The idle rule for Claude sessions (idle.py): the node enforces
            # it itself, so it holds while this controller is down.
            "session_idle_minutes": idle_minutes(),
            # How many workers a test run here may use: 0 for the
            # node's cores. Into every test job's environment there.
            "test_workers": test_workers(nid),
            # A fresh token for each Claude session alive on this node.
            # A session's token slides forward while it is TALKING, because
            # every answer it gets carries a renewal; one that sits idle past
            # twelve hours has nothing to slide it, and a dead token is never
            # renewed, which is what makes the life mean anything for a leaked
            # one. So the machine the session is on refreshes it instead, on
            # the beat it already has. A token lives as long as its tmux
            # session does, and none is ever accepted past its expiry.
            "session_tokens": [] if host_only(nid) else session_tokens_for(nid, live_sessions),
            # Whether each session here is kept to its own project's network,
            # and what each project owns here. The node keeps it, so it
            # holds while this controller is down.
            "session_net": session_net_for(nid),
            # The FTPS servers this node runs for its projects' file access:
            # one per project, rooted at its tree.
            "ftp": [] if host_only(nid) else ftp_for(nid),
            # A move prepared: the new address and this node's
            # challenge, which it keeps and knocks with when this one goes quiet.
            "move": moving,
            # Its next token, for an agent that rotates; none
            # while a move is armed, since the bundle carries the token this
            # node holds now and the new home knows that one alone.
            **({"token": rotate_token(nid)} if rotates and not move_armed() else {})}


# The census keys a node may send alone, between hellos (the agent's
# statewatch): what changes on a machine by itself, with no job to ask for
# a hello after it. A new one goes here and in the agent's PARTS.
# ...and what a job that changed the toolchain store says of it before its
# end (the agent's census.store_part): the store's keys alone, so the job
# does not wait for the whole census to say what landed.
STORE_KEYS = frozenset(("toolchains", "store_dirs", "sysdeps", "images",
                        "toolchain_versions", "toolchain_verified", "toolchain_receipts"))
PART_KEYS = frozenset(("vms", "vms_other", "array")) | STORE_KEYS


def part(nid, said):
    """Some of a node's census, sent alone the moment it changed (a VM that
    stopped, started or took its address): cleaned by the census's own
    cleaners and laid over the record its last hello left, the rest of
    which stands. Only PART_KEYS are taken; the whole census is hello's.
    Nothing is written, and no page told, when what it says is what the
    record says already. `heard` is each key of what was said that is taken
    alone, changed or not: an agent that sent the store's keys reads there
    whether this controller takes them, or say hello instead."""
    if not isinstance(said, dict):
        return {"error": "part is the census keys that changed, by name"}
    c = _finite({k: v for k, v in said.items() if k in PART_KEYS})
    heard = sorted(c)
    new = {}
    for keys, clean in CENSUS:
        if not any(k in c for k in keys) or not all(k in PART_KEYS for k in keys):
            continue
        was = dict(new)
        try:
            clean(c, new)
        except (TypeError, ValueError, KeyError, AttributeError, IndexError):
            new.clear()
            new.update(was)
    # ...and the fingerprint of its containers, which the heartbeat carries
    # too: a change of it moves the Containers page's token, not the nodes'.
    dig = re.sub(r"[^0-9a-f]", "", str(said.get("ctr_digest") or ""))[:32]
    # Read and written under the store's lock, the row read afresh, as
    # hello's is.
    with _lock:
        n = _node(nid)
        if not n:
            return {"error": "no such node"}
        rep = n.get("reported") or {}
        # Before its first hello there is no census to lay it over; that
        # hello is on its way and carries the same.
        if not rep.get("at"):
            return {"ok": True, "took": [], "heard": heard}
        new = {k: v for k, v in new.items() if rep.get(k) != v}
        ctr = bool(dig) and dig != rep.get("ctr_digest")
        if not new and not ctr:
            return {"ok": True, "took": [], "heard": heard}
        rep.update(new)
        if ctr:
            rep["ctr_digest"] = dig
            _ctr_rev[0] += 1
        _exec("UPDATE nodes SET reported = ? WHERE id = ?", (json.dumps(rep), nid))
    if new:
        _bump()
    return {"ok": True, "took": sorted([*new, *(["ctr_digest"] if ctr else [])]), "heard": heard}


def store_merge(census, free, totals):
    """The heartbeat's store readings onto the census's rows, the free space
    and, when the agent sent it, the size with it. Free alone against the
    census's size read a grown disk as empty for up to ten minutes: more
    free than the old total, so nothing used."""
    for role, mb in free.items():
        row = census.get(role)
        if row is None:
            continue
        row["free_mb"] = mb
        if totals.get(role):
            row["total_mb"] = totals[role]
    return census


def beat(nid):
    """The node is there, and nothing else: last_seen stamped in place, so a
    node whose loop is busy taking a census on the spot (a hello asked for
    after a job changed the machine, a minute and more on one node) is
    not read as not answering. One statement, so it
    cannot lose a hello's census written beside it."""
    n = node(nid)
    _exec("UPDATE nodes SET agent = json_set(agent, '$.last_seen', ?) WHERE id = ? AND kind = 'agent'",
          (int(time.time()), nid))
    if n and n.get("live") is False:
        _revived(nid)


def _revived(nid):
    """A quiet node is heard again, by whichever of its messages lands first.
    A starting agent beats while its first census is taken, so its hello
    then found the node live already and the doctor was never asked again:
    after a reboot it said "not dialing in" for its half hour (19 Oct). The
    token moves too: every page that says whether a node is online is told."""
    _bump()
    checks_wanted.add(nid)
    if came_back:
        try:
            came_back(nid)
        except Exception as e:                                       # noqa: BLE001
            print(f"[nodes] came_back hook: {type(e).__name__}: {e}", flush=True)


def sync_rows(sent):
    """Each synced unit's state as the node sent it, whitelisted. A unit is
    a project, or an account's worktree of one named .worktrees/P/u_x, so
    the slashes stay: stripped, the session gate looked the worktree's unit
    up under its real name, never found it ready, and a session on a
    project the account has a worktree of waited for a copy that was there
    all along."""
    return {re.sub(r"[^A-Za-z0-9._/-]", "", str(k))[:100]: {
        "ready": bool((v or {}).get("ready")), "rev": int((v or {}).get("rev") or 0),
        "pending": max(0, min(10**7, int((v or {}).get("pending") or 0))),
        "copying": max(0, min(10**7, int((v or {}).get("copying") or 0))),
        "error": str((v or {}).get("error") or "")[:200]}
        for k, v in list(sent.items())[:64] if isinstance(v, dict)}


def heartbeat(nid, sample, addr, running=0):
    """One sample per poll: the numbers the operator actually wants to see,
    riding the channel that exists anyway. Written to the row (current
    value) and to the ring (the last hour); last_seen is what liveness
    reads. The address is refreshed too; see _addr."""
    # Read and written under the store's lock, the row read afresh:
    # a hello, a heartbeat or a session report landing between this
    # read and its write was written over, the census with it.
    with _lock:
        n = _node(nid)
        if not n:
            return
        s = _finite(sample) if isinstance(sample, dict) else {}
        clean = {"at": int(time.time())}
        for k in ("cpu_pct", "load1", "mem_used_mb", "mem_mb"):
            with contextlib.suppress(TypeError, ValueError):
                clean[k] = round(float(s.get(k) or 0), 1)
        # The card's gauges only when the node has one answering: absent is
        # "no GPU", which a zero would not say.
        for k in ("gpu_pct", "gpu_mem_used_mb", "gpu_mem_mb"):
            if k in s:
                with contextlib.suppress(TypeError, ValueError):
                    clean[k] = round(float(s.get(k) or 0), 1)
        # What runs there by kind, its cores and who computes on its card, for
        # a session judging whether the machine is quiet enough to time
        # anything on. Only the kinds the agent counts, as numbers.
        with contextlib.suppress(TypeError, ValueError):
            if "cores" in s:
                clean["cores"] = max(0, min(4096, int(s.get("cores") or 0)))
            if "gpu_procs" in s:
                clean["gpu_procs"] = max(0, min(9999, int(s.get("gpu_procs") or 0)))
        if isinstance(s.get("kinds"), dict):
            clean["kinds"] = {k: max(0, min(9999, int(v))) for k, v in list(s["kinds"].items())[:16]
                              if proc_kind(k) and isinstance(v, (int, float))}
        # ...and the card's memory by what holds it, in MB, the same kinds and
        # "other": what filled the card is a kind, never a name.
        if isinstance(s.get("gpu_mem_kinds"), dict):
            clean["gpu_mem_kinds"] = {k: max(0, min(10**7, int(v))) for k, v in list(s["gpu_mem_kinds"].items())[:16]
                                      if (proc_kind(k) or k == "other") and isinstance(v, (int, float))}
        clean["running"] = int(running or 0)
        # The counters and the temperature the reporting takes its points from:
        # two non-negative integers each, a whole degree.
        for k in ("net", "io"):
            v = s.get(k)
            if isinstance(v, list) and len(v) == 2 and all(isinstance(x, int) and not isinstance(x, bool) and x >= 0 for x in v):
                clean[k] = [min(x, 10**15) for x in v]
        if isinstance(s.get("temp_c"), int) and not isinstance(s.get("temp_c"), bool) and 0 < s["temp_c"] < 150:
            clean["temp_c"] = s["temp_c"]
        # How long the agent's last turn spent before its poll, by part:
        # a job queued meanwhile waited for it.
        if isinstance(s.get("turn_ms"), dict):
            clean["turn_ms"] = {re.sub(r"[^a-z_]", "", str(k))[:24]: max(0, min(10**7, int(v)))
                                for k, v in list(s["turn_ms"].items())[:20] if isinstance(v, (int, float))}
        stores = s.get("stores") if isinstance(s.get("stores"), dict) else {}
        clean["stores"] = {str(r)[:20]: _mb((v or {}).get("free_mb"))
                           for r, v in list(stores.items())[:8]}
        totals = {str(r)[:20]: _mb((v or {}).get("total_mb"))
                  for r, v in list(stores.items())[:8]}
        # The root filesystem and Docker's, where a node fills that is no
        # store's: [free MB, total MB] each, for the bell's room check.
        disks = s.get("disks") if isinstance(s.get("disks"), dict) else {}
        clean["disks"] = {r: [_mb((disks.get(r) or {}).get("free_mb")), _mb((disks.get(r) or {}).get("total_mb"))]
                          for r in ("root", "docker") if isinstance(disks.get(r), dict)}
        clean["store_totals"] = totals
        # AerieOS's memory fence, [max MB, used MB], or None
        # from an agent that looked and found none; absent from an older one.
        if "fence" in s:
            f = s.get("fence")
            clean["fence"] = ([_mb(f.get("max_mb")), _mb(f.get("used_mb"))]
                              if isinstance(f, dict) and _mb(f.get("max_mb")) else None)
        # A running VM's memory as its balloon says, [usable MB, available MB],
        # for the bell's ten minutes.
        vm = s.get("vm_mem") if isinstance(s.get("vm_mem"), dict) else {}
        clean["vm_mem"] = {str(d)[:63]: [int(v[0]), int(v[1])] for d, v in list(vm.items())[:32]
                           if re.fullmatch(r"bbvm-[a-z0-9][a-z0-9-]{0,62}", str(d)) and isinstance(v, list) and len(v) == 2
                           and all(isinstance(x, int) and x >= 0 for x in v)}
        ag = n.get("agent") or {}
        ag["last_seen"] = clean["at"]
        rep = n.get("reported") or {}
        # What another page draws from this row, as it stood before this sample:
        # if none of it moved, the sample's numbers are the only news, and only
        # the Nodes page, which shows them, is told.
        was = _heartbeat_news(ag, rep)
        if addr:
            ag["addr"] = addr
        rep["sample"] = clean
        # What the node publishes, by compose project: the ports another
        # node's session of the same project may reach. A change re-sends every
        # firewall its allow list, so a container coming up on one node is
        # reachable from the other within a poll.
        moved = False
        if isinstance(s.get("published"), dict):
            pub = {}
            for k, v in list(s["published"].items())[:64]:
                ports = sorted({int(p) for p in (v if isinstance(v, list) else []) if str(p).isdigit()
                                and 0 < int(p) < 65536})[:32]
                if ports:
                    pub[str(k)[:100]] = ports
            moved = pub != (rep.get("published") or {})
            rep["published"] = pub
        # The node's tmux sessions (roadmap #24), for the Sessions card: name,
        # whether a client is attached, the active pane's directory and title
        # (a Claude session reports its state through the title). Whitelisted
        # like everything a node says; absent when the agent did not send it.
        if isinstance(s.get("sessions"), list):
            rep["sessions"] = _session_rows(s["sessions"])
            _sessions_at[nid] = time.time()
        # The sessions a controller outage held, for the bell's "stopped
        # by the update" once this answers again; whitelisted, and a heartbeat
        # without it keeps what was there.
        if isinstance(s.get("held"), list):
            rep["held"] = [{"project": re.sub(r"[^A-Za-z0-9._-]", "", str(h.get("project") or ""))[:100],
                            "uid": re.sub(r"[^A-Za-z0-9_]", "", str(h.get("uid") or ""))[:40],
                            "session": re.sub(r"[^A-Za-z0-9_~.:-]", "", str(h.get("session") or ""))[:120],
                            "since": _mb(h.get("since")) or 0,
                            # Which agent's session, in which slot: "" and 1
                            # from an agent or a gate from before they said.
                            "agent": h["agent"] if isinstance(h.get("agent"), str) and re.fullmatch(r"[a-z][a-z0-9]{1,15}", h["agent"]) else "",
                            "slot": h["slot"] if isinstance(h.get("slot"), int) and not isinstance(h.get("slot"), bool) and 1 <= h["slot"] <= 9 else 1}
                           for h in s["held"][:32] if isinstance(h, dict) and h.get("session")]
        # Each synced project's state on the node: whether its first
        # copy is done, what is waiting to go up, and why not when it cannot.
        if isinstance(s.get("sync"), dict):
            rep["sync"] = sync_rows(s["sync"])
        # ...leaving it: what is still to go up; absent when not leaving.
        if isinstance(s.get("sync_drain"), dict):
            d = s["sync_drain"]
            rep["sync_drain"] = {"files": max(0, min(10**7, int(d.get("files") or 0))),
                                 "claude": max(0, min(10**7, int(d.get("claude") or 0))),
                                 "walked": d.get("walked") is True}
        else:
            rep.pop("sync_drain", None)
        # ...and the answer to the clean-up asked of it, by the asker's token.
        if isinstance(s.get("sync_clean"), dict):
            c = s["sync_clean"]
            rep["sync_clean"] = {"token": str(c.get("token") or "")[:64],
                                 "freed": max(0, int(c.get("freed") or 0)),
                                 "error": str(c.get("error") or "")[:300]}
        # The fingerprint of its containers: kept on the row, and a change of it
        # moves the Containers page's token (a node with no docker sends none).
        dig = re.sub(r"[^0-9a-f]", "", str(s.get("ctr_digest") or ""))[:32]
        if dig and dig != rep.get("ctr_digest"):
            rep["ctr_digest"] = dig
            _ctr_rev[0] += 1
        store_merge(rep.get("stores") or {}, clean["stores"], totals)
        _exec("UPDATE nodes SET agent = ?, reported = ? WHERE id = ?",
              (json.dumps(ag), json.dumps(rep), nid))
    ring = _samples.setdefault(nid, [])
    ring.append(clean)
    _trim(ring, clean["at"])
    # ...and into the weeks-long record (history.py), on the
    # controller's own machine, with the hottest disk's reading beside it.
    if history_add and own_machine(n):
        temps = [d["smart"]["temp_c"] for d in rep.get("disks") or [] if isinstance(d.get("smart"), dict) and isinstance(d["smart"].get("temp_c"), int)]
        history_add(nid, clean, max(temps) if temps else None)
    # Each running container's use, once a minute: name to
    # [cpu %, memory %], whitelisted like everything a node says.
    if isinstance(s.get("ctr_stats"), dict):
        rings = _ctr_samples.setdefault(nid, {})
        for name, v in list(s["ctr_stats"].items())[:200]:
            key = re.sub(r"[^A-Za-z0-9_.-]", "", str(name))[:120]
            if not key or not isinstance(v, (list, tuple)) or len(v) < 2:
                continue
            with contextlib.suppress(TypeError, ValueError):
                r = rings.setdefault(key, [])
                r.append([clean["at"], round(max(0.0, float(v[0])), 1), round(max(0.0, min(100.0, float(v[1]))), 1)])
                _trim(r, clean["at"], at=lambda x: x[0])
        for key in [k for k, r in rings.items() if not r or r[-1][0] < clean["at"] - SAMPLES_KEEP_S]:
            del rings[key]
    # Every sample moves the numbers on the Nodes page, which watches the
    # sample's own token; the registry's token moves only when something any
    # other page draws moved with it (a session, a published port, a sync
    # state, the node's address). It moved with every sample, and every page
    # with a node picker re-read the node list and the status poll for each
    # node's every heartbeat.
    _sample_rev[0] += 1
    if _heartbeat_news(ag, rep) != was:
        _bump()
    if n.get("live") is False:
        _revived(nid)
    relay_look(nid)
    reread(nid, ag)
    with contextlib.suppress(Exception):
        auto_update(nid)
    if moved:
        session_net_nudge()


def _waiting_marks():
    """Every agent's waiting mark and asking mark, as its row says them
    (agent.title.waiting, agent.asking.title)."""
    return {m for a in agents.rows() for m in (*((a.title or {}).get("waiting") or ()), *((a.asking or {}).get("title") or ()))
            if isinstance(m, str) and len(m) == 1}


def _steady(title, keep=None):
    """A session's title with the frame of its working mark taken out. A
    coding agent says it is working with a mark at the head of its title
    that turns, several frames a second; which frame a sample caught is not
    news. A mark an agent's row says is its waiting one stays as it is, so
    working and waiting differ."""
    keep = _waiting_marks() if keep is None else keep
    if len(title) > 1 and title[1] == " " and title[0] not in keep and ord(title[0]) > 127 and not title[0].isalnum():
        return "~" + title[1:]
    return title


def _sessions_news(rows):
    """A node's session rows as far as a page draws them: which sessions,
    attached or not, where, and each one's title with its mark stilled."""
    keep = _waiting_marks()
    return [dict(r, title=_steady(str(r.get("title") or ""), keep)) for r in rows or [] if isinstance(r, dict)]


def _heartbeat_news(ag, rep):
    """What another page draws from a node's row, as one string to compare."""
    return json.dumps([ag.get("addr"), *[_sessions_news(rep.get(k)) if k == "sessions" else rep.get(k)
                                         for k in HEARTBEAT_NEWS]], sort_keys=True)


def _session_rows(rows):
    """A node's tmux sessions as the row keeps them (roadmap #24): name,
    whether a client is attached, the active pane's directory and title (a
    Claude session reports its state through the title). Whitelisted like
    everything a node says."""
    out = []
    for row in rows[:64]:
        if not isinstance(row, dict):
            continue
        name = re.sub(r"[^A-Za-z0-9_~.:-]", "", str(row.get("name") or ""))[:120]
        if not name:
            continue
        out.append({
            "name": name, "attached": bool(row.get("attached")),
            "cwd": str(row.get("cwd") or "")[:300],
            # When it started, so a toolchain installed since can say it is
            # not on its PATH.
            "created": _mb(row.get("created")) or 0,
            "title": str(row.get("title") or "")[:200],
            # Whether its screen says its program is at work, for an agent
            # whose hooks are all that says so otherwise; nothing until the
            # node knows, and nothing from an older node.
            **({"works": row["works"]} if isinstance(row.get("works"), bool) else {}),
            # A pane whose program ended, kept with its last words:
            # the session is over, whatever the tmux session still holds.
            **({"dead": True, "exit": row["exit"] if isinstance(row.get("exit"), int) and -256 < row["exit"] < 256 else None}
               if row.get("dead") is True else {})})
    return out


def sessions_report(nid, rows):
    """A node's sessions as they are right now, sent the moment one changes
    (a session starting, ending, or turning from waiting to working) rather
    than on the poll's turn: what the dot beside each name on a project's
    row is drawn from. The same rows the heartbeat
    carries, so nothing reads them two ways."""
    if not isinstance(rows, list):
        return {"error": "sessions is a list"}
    # Read and written under the store's lock, the row read afresh:
    # a hello, a heartbeat or a session report landing between this
    # read and its write was written over, the census with it.
    with _lock:
        n = _node(nid)
        if not n:
            return {"error": "no such node"}
        rep = n.get("reported") or {}
        new = _session_rows(rows)
        # Nothing a page draws moved (the same sessions, each working or waiting
        # as before, on another frame of its mark): nothing is written and no
        # page is told. Every frame was a write of the node's whole record and
        # a status read by every open page, every two seconds a session worked.
        if _sessions_news(new) == _sessions_news(rep.get("sessions")):
            return {"ok": True, "sessions": len(new)}
        rep["sessions"] = new
        _exec("UPDATE nodes SET reported = ? WHERE id = ?", (json.dumps(rep), nid))
    _bump()
    return {"ok": True, "sessions": len(rep["sessions"])}


def _trim(ring, now, at=lambda x: x.get("at") or 0):
    """A ring holds the last hour, and never more than SAMPLES_CAP points."""
    cut = 0
    while cut < len(ring) and at(ring[cut]) < now - SAMPLES_KEEP_S:
        cut += 1
    del ring[:max(cut, len(ring) - SAMPLES_CAP)]


def samples(nid):
    return list(_samples.get(nid, []))


def spark_of(nid):
    """A node's last hour for its charts: [[at, cpu %, memory %, gpu %,
    gpu memory %], ...], the card's two None in a sample from a node without
    one answering (GPU and GPU RAM charted beside CPU
    and memory where there is a card)."""
    out = []
    for x in _samples.get(nid, []):
        mem, gmem = x.get("mem_mb") or 0, x.get("gpu_mem_mb") or 0
        out.append([x.get("at") or 0, x.get("cpu_pct") or 0,
                    round((x.get("mem_used_mb") or 0) / mem * 100, 1) if mem else 0,
                    x["gpu_pct"] if "gpu_pct" in x else None,
                    round((x.get("gpu_mem_used_mb") or 0) / gmem * 100, 1) if gmem else None])
    return out


def ctr_spark(nid, names=None):
    """Each container's last hour on `nid`: {name: [[at, cpu %, memory %], ...]},
    narrowed to `names` when given."""
    rings = _ctr_samples.get(nid, {})
    return {k: list(v) for k, v in rings.items() if names is None or k in names}


# ---------------------------------------------------------------------------
# jobs: the queue (docs/nodes.md §2, phase 4)
#
# The queue is a list and placement is a function. A job names a node or a
# selector; a node with a free slot takes the oldest queued job it fits, and
# from then on the row says where it ran, not where it might have. There are
# two kinds of runner: an AGENT takes its jobs over the channel (exec and
# self-update), and the CONTROLLER runs the rest itself: compose actions
# against a node's daemon, and exec on the nodes that have no agent (local,
# ssh). Both ask the same question of the same table through job_next(), and
# concurrency is counted here from the rows rather than trusted from either.

# exec runs argv; compose is the controller's docker; self-update, system
# (phase 5), toolchain (an install against the node's toolchain store)
# and cache-clear (drop the node's build caches) are the agent's own.
JOB_TYPES = ("exec", "self-update", "compose", "system", "toolchain", "cache-clear", "vm",
             # A walk of the node's disks now, for the Storage tab.
             "storage",
             # The node's own scanners over the projects whose node it is
             # (the Scanners page).
             "scan",
             # One project's phone off the node, from the Storage page.
             "avd-remove",
             # The idle phones' quick-boot snapshots, the room keeper's.
             "phones-idle",
             # An Android system image onto a node's toolchain store, or off
             # it: there without being a toolchain (emulator.py).
             "image",
             # A coding agent's sign-in flow, on the machine its program is
             # installed on, and its sign-out (its own verb run there, in
             # one account's home, since the sign-in is that machine's to
             # let go): one pair of jobs for every agent, the spec naming
             # which. A job of its own because it opens a PTY and drops to
             # the SESSION account, not the job one. Both matter: the flow
             # prints a prompt with no newline after it, and the grant has
             # to land in the home a session will read it from. An agent
             # itself is installed by its pack's toolchain job.
             agents.LOGIN_JOB, agents.LOGOUT_JOB,
             # A line typed into a Claude session on the node, Enter pressed
             # only once the pane echoes it (notify.py's rule, run where the
             # pane is): the roadmap's and the tracker's Send to Claude.
             "tell",
             # A build in dist/ signed with one of the project's keys
             # (signing.py): the key fetched over the channel for this
             # job alone, used as the enrolled account, never a session's.
             "sign",
             # What the controller's signing keys need a jdk or build-tools
             # for (signing._on_node): a keystore checked, a key made, a
             # backup wrapped, a rotation's proof, a release's APK signed.
             "sign-key")
JOB_END = ("succeeded", "failed", "canceled")

# Probe jobs (run_wait's `forget`): a read the page makes to draw itself,
# such as the Docker manager's `docker ps` on an agent node. They move no
# revision at any point of their life, because a page that refetches on the
# jobs revision would otherwise probe, see the revision move, and refetch
# again without end; they are dropped once read and never listed.
_probe_ids = set()


def _quiet(job_id):
    return job_id in _probe_ids
JOB_ACTIVE = ("queued", "assigned", "running")
# The kinds an agent counts in its heartbeat (aerieos_agent/gpu.py
# proc_kinds), beside each coding agent's own program (proc_kind).
PROC_KINDS = ("emulator", "gradle", "java", "compile", "browser", "media", "docker build", "python", "display")


def proc_kind(k):
    """Whether a heartbeat's kind is one a node counts: one of the kinds
    above, or a coding agent's program."""
    return k in PROC_KINDS or k in {a.command for a in agents.rows()}
# A driver package apt may be asked for (the agent holds the same rule).
DRIVER_PKG = re.compile(r"nvidia-driver(-\d{3})?(-open)?")
# What a selector may name (door 9: os and arch are placement dimensions).
SELECT_KEYS = ("capability", "labels", "pool", "os", "arch")
_jrev = [0]
# type -> what to run on the controller when a job of that type ends,
# registered by the module that queues them (devactions for compose).
ON_DONE = {}


def on_done(job_type, fn):
    ON_DONE[job_type] = fn


def _done_fn(j):
    """The hook for a job that ended: its type's, or for an exec job whose
    spec names a `done` (a deploy's), TYPE:DONE's, so a module
    finishes its own exec jobs without claiming every exec."""
    j = j or {}
    named = str((j.get("spec") or {}).get("done") or "")
    return ON_DONE.get(f"{j.get('type') or ''}:{named}") if named else ON_DONE.get(j.get("type") or "")


def jobs_rev():
    """Bumped on every job mutation and every log chunk; /api/revs carries
    it so the Jobs page and the rows that watch a job refetch on change."""
    return _jrev[0]


def _jbump():
    _jrev[0] += 1


# The jobs rev without the log chunks: a job queued, taken, finished,
# canceled, or a new step word, and nothing for a line of output. What a
# ROW watches. The Docker manager followed the jobs rev and refetched its
# whole listing several times a second through every build, for a tail it
# has since stopped drawing; the Jobs tab, which does draw the log, keeps
# the full rev.
_jsrev = [0]


def jobs_state_rev():
    return _jsrev[0]


def _jstate_bump():
    """A job was queued, taken, finished or canceled: the jobs rev, and the
    nodes rev with it, because a node's row carries what is applying on it,
    its last apply and its last runner failure, all read off the jobs. An
    open Nodes page refetches on the nodes rev, so this is what lets it say
    "installing now" and then the result without anybody reloading. A log
    chunk moves only the jobs rev: a row does not change for one."""
    _jbump()
    _jsrev[0] += 1
    _bump()


def runner_of(job_type, kind):
    """Who executes a job of this type on a node of this kind.

    An agent runs everything for itself, compose included: the node's own
    docker, on the node, so the token it enrolled with is the only way in and
    the controller needs no ssh key. Only `local` is left here, and only
    because it IS here: the ssh kind, which used to leave compose on the
    controller over an ssh key, is gone (roadmap #24).
    """
    return "controller" if kind == "local" else "node"


def fits(job, n):
    """Placement, in one place: may this node take this job. An explicit
    node is exact; a selector is every key it names, all of which must hold.
    Nothing here about load: first free slot wins, which is the whole
    scheduling policy a single operator needs (docs/nodes.md §2)."""
    if n["state"] != "online":
        return False
    if (n.get("config") or {}).get("lockdown"):
        return job.get("type") == "system" and (job.get("spec") or {}).get("apply") == "lockdown" \
            and (job.get("placement") or {}).get("node") == n["id"]
    # An agent that is behind takes nothing but its own update. Here as well
    # as in job_add, because job_add only sees the explicitly-placed case:
    # a selector-placed job is matched to a node at take time, and this is
    # where that happens.
    if job.get("type") != "self-update" and runner_of(job.get("type") or "", n["kind"]) == "node" \
            and agent_stale(n):
        return False
    pl = job.get("placement") or {}
    if pl.get("node"):
        return pl["node"] == n["id"]
    # A hosting-only node takes by selector only what job_add would place
    # on it by name: an exec's argv and its output are not a public box's
    # to see or to write.
    if host_only(n) and job.get("type") not in HOST_JOBS and not host_exec_ok(job.get("type"), job.get("spec")):
        return False
    sel = pl.get("select") or {}
    if sel.get("capability") and sel["capability"] not in n["capabilities"]:
        return False
    if sel.get("pool") and sel["pool"] != n["pool"]:
        return False
    if sel.get("os") and sel["os"] != n.get("os"):
        return False
    if sel.get("arch") and sel["arch"] != n.get("arch"):
        return False
    for k, v in (sel.get("labels") or {}).items():
        if (n.get("labels") or {}).get(k) != v:
            return False
    return True


def pick(job, candidates):
    """The first node in `candidates` the job fits, or None. The one call
    site that decides where work goes; fair-share or quotas would be this
    function swapped, not four places edited."""
    for n in candidates:
        if fits(job, n):
            return n
    return None


def _placement(placement):
    """A placement as the caller wrote it, cleaned, or the reason it is
    not one. {"node": id} or {"select": {...SELECT_KEYS}}."""
    pl = placement if isinstance(placement, dict) else {}
    if pl.get("node"):
        return {"node": str(pl["node"])[:40]}, ""
    sel = pl.get("select") if isinstance(pl.get("select"), dict) else {}
    clean = {}
    for k in SELECT_KEYS:
        v = sel.get(k)
        if not v:
            continue
        if k == "labels":
            if isinstance(v, dict):
                clean[k] = {str(a)[:40]: str(b)[:80] for a, b in list(v.items())[:8]}
        else:
            clean[k] = str(v)[:40]
    if not clean:
        return None, "a job names a node or a selector (capability, labels, pool, os, arch)"
    return {"select": clean}, ""


def job_add(principal, placement, type, spec, project="", source=None):
    """Queue a job. With an explicit node the node is checked now: it must
    exist, be online, and hold a credential if it is an agent. With a
    selector, at least one node must fit right now: a job nothing could ever
    take would sit queued forever, and "no node has X" at the button is the
    honest answer (docs/nodes.md §18: the dashboard says which project has
    no node). Assignment itself happens when a node asks, in job_next."""
    if type not in JOB_TYPES:
        return {"error": f"job type is one of {', '.join(JOB_TYPES)}"}
    pl, why = _placement(placement)
    if why:
        return {"error": why}
    probe = {"placement": pl, "type": type, "spec": spec}
    if pl.get("node"):
        n = node(pl["node"])
        if not n:
            return {"error": "no such node"}
        # A paused node takes its own Reboot or Shut down, and nothing else.
        if n["state"] != "online" and not (n["state"] == "draining" and _power_job(probe)):
            return {"error": f"{n['name']} is paused and takes no new work: Take work again on its row"
                    if n["state"] == "draining" else f"node is {n['state']}; it takes no new work"}
        if host_only(n) and type not in HOST_JOBS and not host_exec_ok(type, spec):
            return {"error": f"{n['name']} hosts containers only, and a {type} job is not one of those"}
        if n["kind"] == "agent" and type != "compose" and not n.get("live"):
            return {"error": f"{n['name']} is not answering; the "
                             "job would wait until it does"}
        # Everything the AGENT runs waits for the agent to be current; its
        # own update is the way out and is never blocked.
        if type != "self-update" and runner_of(type, n["kind"]) == "node":
            why = agent_stale(n)
            if why:
                # Marked, so bb can wait for the update (auto_update queues it
                # inside a window) rather than give up on the job.
                # One that refuses this build waits for nothing.
                return {"error": why, "agent_behind": not agent_gap(n) and not build_refused(n), "node": n["id"]}
    elif pick(probe, node_list()) is None:
        want = ", ".join(f"{k}={v}" for k, v in pl["select"].items())
        return {"error": f"no node fits {want}"}
    probe = bool(isinstance(spec, dict) and spec.get("probe"))

    def put(jid):
        # A probe's id is known as one before its row can be read.
        if probe:
            _probe_ids.add(jid)
        try:
            _exec("INSERT INTO jobs (id, type, project, requested_by, placement, "
                  "source, spec, outputs, state, node, exit_code, queued, started, "
                  "ended, step, error, cancel) VALUES (?, ?, ?, ?, ?, ?, ?, ?, "
                  "'queued', ?, NULL, ?, NULL, NULL, '', '', 0)",
                  (jid, type, str(project or "")[:120], str(principal),
                   json.dumps(pl), json.dumps(source if isinstance(source, dict) else {}),
                   json.dumps(spec if isinstance(spec, dict) else {}),
                   json.dumps([]), pl.get("node") or "", int(time.time())))
        except sqlite3.Error:
            _probe_ids.discard(jid)
            raise
    # Under an id no job has (db.minted): one that met another's was an
    # error to whoever asked, and the job never ran.
    jid = db.minted("j", put)
    if not probe:
        audit(principal, "job-add", jid, {"placement": pl, "type": type})
        _jstate_bump()
    _notify()
    return {"ok": True, "job": jid}


def exec_out(log):
    """A waited-on command's output: its job's log without the line the
    agent opens every job's log with, which says what the job is ("exec")
    and is the Jobs page's, not the command's. Handed back as it was, it
    was the first line of every container log read on an agent node.
    """
    return log[len("exec\n"):] if log.startswith("exec\n") else log


def _await_job(job_id, timeout, grace=10):
    """Wait for a job to end: its row once it has, or None when `timeout`
    seconds and then `grace` have passed, the grace being the job's own way
    to the node and its answer's way back. It looks at every wake (a job's
    end is one) and each WAIT_LOOK_S besides. A job that never answered is
    left as it is: canceling it, and what to say of it, are the caller's."""
    deadline = time.time() + timeout + grace
    while time.time() < deadline:
        gen = _wake_now()
        j = job(job_id)
        if j and j["state"] in JOB_END:
            return j
        _await_wake(gen, min(WAIT_LOOK_S, deadline - time.time()))
    return None


def run_wait(principal, node_id, argv, env=None, timeout=30, files=None,
             sizes=None, project="", forget=False, outputs=None, title="", cwd="", docker=False):
    """One command on a node, waited for: queued as an exec job, picked up
    by the agent's next poll (which is held open, so at once), and its log
    and exit code handed back: the Nodes page's Test, generalised. For the
    phone: adb on the node that holds the handset, where the controller has
    no adb and no phone. {"code", "out"} or {"error"}.

    `forget` is for a READ nobody asked to see: the Docker manager's
    `docker ps` on an agent node runs this way each time a listing is
    drawn, and a row per draw on the Jobs page would bury the jobs somebody
    queued on purpose. The record is dropped once its answer is in hand;
    the audit line from job_add stays.

    `outputs` are globs, in the job's directory, of files the agent uploads
    into the project's dist/ when the command succeeds: a file that would
    otherwise ride the log as text (a phone's screenshot, report #53)."""
    spec = {"argv": [str(a) for a in argv], "timeout": int(timeout)}
    if title:
        spec["title"] = str(title)[:120]      # what the Jobs page calls it
    if cwd:
        spec["cwd"] = str(cwd)                 # where it runs on the node, else the data store
    if outputs:
        spec["outputs"] = [str(o) for o in outputs][:4]
        spec["project"] = project
    if forget:
        spec["probe"] = True
    # Docker work, which on the controller's own machine the root agent runs
    # itself, its job account being out of the docker group. Only the
    # controller's own docker verbs say so: a queued job carries no such field.
    if docker:
        spec["docker"] = True
    if env:
        spec["env"] = {str(k): str(v) for k, v in env.items()}
    if files:
        spec["files"] = list(files)
        spec["sizes"] = dict(sizes or {})
        spec["project"] = project
    r = job_add(principal, {"node": node_id}, "exec", spec, project)
    if r.get("error"):
        return {"error": r["error"]}
    j = _await_job(r["job"], timeout)
    if j:
        if forget:
            job_forget(r["job"])
        return {"code": j.get("exit_code") if j["state"] == "succeeded" or j.get("exit_code") is not None else 1,
                "out": exec_out(j.get("log") or ""), "job": r["job"], "state": j["state"]}
    # Taken back, not left in the queue: a probe nobody is waiting for any
    # more would otherwise run whenever the node's slot freed: an `adb
    # install` an hour after the operator read it as failed.
    why = _no_answer(r["job"], node_id, timeout)
    job_cancel(principal, r["job"])
    return {"error": why}


# What node_path_state runs there: read-only, stdlib, the python every node
# carries for its agent. One JSON line: {path: {exists, dir, files, store,
# mine}}: `store` when the folder carries AerieOS's store marker, and
# `mine` when it holds this node's own toolchain folder, <path>/<node id>
# with the marker, which is what a toolchain share looks like from the share.
_PATH_STATE = """
import json, os, sys
out = {}
nid = sys.argv[2] if len(sys.argv) > 2 else ""
for p in json.loads(sys.argv[1]):
    st = {"exists": os.path.exists(p), "dir": os.path.isdir(p), "files": False, "store": False, "mine": False}
    if st["dir"]:
        try:
            with os.scandir(p) as it:
                st["files"] = any(True for _ in it)
        except OSError:
            st["files"] = True
        st["store"] = os.path.isfile(os.path.join(p, ".bb-store-id"))
        st["mine"] = bool(nid) and os.path.isfile(os.path.join(p, nid, ".bb-store-id"))
    out[p] = st
print(json.dumps(out))
"""


def node_slug(name):
    """The folder named for a node inside a store's folder that already
    holds files: its name, as a path segment."""
    return re.sub(r"[^A-Za-z0-9._-]", "-", str(name or "")).strip(".-")[:60] or "node"


def node_path_state(principal, node_id, paths):
    """{paths: {path: {exists, dir, files, store, mine, own, why, sub,
    sub_state}}} for each path asked, or {error}: whether it is a place a
    store or a mount may go at all (store_path_ok), and what is there now.
    A path that holds files also carries the folder named for this node
    inside it, and what is there, which is where the page offers to put
    the store instead; one that already is a store (the marker,
    this node's own toolchain folder inside it, or the folder the page
    nested for this node before, `own`) is adopted as it is."""
    n = node(node_id)
    if not n or n.get("kind") != "agent":
        return {"error": "only an agent node says what is at a path"}
    want = []
    for p in (paths if isinstance(paths, list) else [])[:8]:
        p = str(p or "").strip().rstrip("/")
        if p and p not in want:
            want.append(p)
    if not want:
        return {"error": "no path to look at"}
    sub = {p: f"{p}/{node_slug(n.get('name'))}" for p in want}
    ask = want + [s for s in sub.values() if s not in want]
    r = run_wait(principal, node_id, ["python3", "-c", _PATH_STATE, json.dumps(ask), str(node_id)], timeout=20,
                 forget=True, title="what is at the storage paths")
    if r.get("error"):
        return {"error": r["error"]}
    try:
        got = json.loads((r.get("out") or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"error": f"{n.get('name') or node_id} did not say what is there"}
    out = {}
    for p in want:
        st = dict(got.get(p) or {})
        st["why"] = store_path_ok(p)
        st["sub"] = sub[p]
        st["sub_state"] = got.get(sub[p]) or {}
        # The folder the page nested for this node before (its name or its
        # id as the last segment), pointed at directly this time.
        st["own"] = bool(st.get("files")) and p.rsplit("/", 1)[-1] in (node_slug(n.get("name")), str(node_id))
        out[p] = st
    return {"paths": out}


def compose_read(principal, node_id, spec, timeout=15):
    """A compose job that only reads (nothing in its plan), run on its node
    and waited for as run_wait waits for a command: {"state", "outputs"},
    what the node said of what it was asked to look at, or {"error"}. A
    read nobody asked to see: its record is dropped once it is in hand,
    and one that did not come back is taken out of the queue."""
    r = job_add(principal, {"node": node_id}, "compose", dict(spec, plan=[], probe=True))
    if r.get("error"):
        return {"error": r["error"]}
    j = _await_job(r["job"], timeout, grace=5)
    if j:
        job_forget(r["job"])
        return {"state": j["state"], "outputs": [o for o in (j.get("outputs") or []) if isinstance(o, dict)]}
    why = _no_answer(r["job"], node_id, timeout)
    job_cancel(principal, r["job"])
    return {"error": why}


def _no_answer(job_id, node_id, timeout):
    """Why a waited-on job did not come back, in the words that are true.

    It used to say "the agent took the job but did not report back" whatever
    had happened, and mostly that was false: a node runs `concurrency`
    jobs at once, usually one, so a one-second `uname` queued behind a
    fifteen-minute build never STARTED, the agent was healthy and heartbeating
    throughout, and the person reading it concluded the machine had hung.
    Which of the two it was is on the job's own record.
    """
    j = job(job_id, with_log=False) or {}
    n = node(node_id) or {}
    name = n.get("name") or node_id
    if j.get("state") == "running":
        return (f"{name} started the job ({job_id}) and it did not finish within {timeout}s; "
                "it has been canceled")
    busy = [x for x in jobs_for(node_id=node_id, active=True, n=5)
            if x.get("id") != job_id and x.get("state") == "running"]
    if busy:
        b = busy[0]
        what = " ".join(str(x) for x in [b.get("type"), b.get("project") or ""] if x)
        return (f"{name} is busy with {what} ({b['id']}) and runs "
                f"{n.get('concurrency') or 1} job at a time: this waited {timeout}s for a "
                "slot and was taken back. The machine is fine; try again when that finishes")
    # Handed out and never started: the lane it holds is why this one waited.
    # Named with its age, and with when the agent last dialed in, so
    # the reader can tell a lost poll from a machine that is off.
    held = [x for x in jobs_for(node_id=node_id, active=True, n=10)
            if x.get("id") != job_id and x.get("state") == "assigned"]
    seen = int((n.get("agent") or {}).get("last_seen") or 0)
    ago = f"{int(time.time()) - seen}s ago" if seen else "never"
    if held:
        h = held[0]
        age = int(time.time()) - int(h.get("started") or time.time())
        what = " ".join(str(x) for x in [h.get("type"), h.get("project") or ""] if x)
        return (f"{name} was handed {what} ({h['id']}) {age}s ago and has not started it, "
                f"and this one waited {timeout}s behind it; the node is {n.get('state')}, "
                f"its agent last dialed in {ago}")
    return (f"{name} did not pick the job ({job_id}) up within {timeout}s: "
            f"the node is {n.get('state') or 'unknown'} and its agent last dialed in {ago}")


def tell_wait(node_id, session, text, timeout=20, who="dashboard", folded=""):
    """One line into an agent's session on a node, waited for: a `tell` job
    the agent runs as notify.tell runs here (type, look for the echo, Enter
    only if it appeared), answered in the same shape. {"sent": True} when
    it went, {"typed": True} when it was left unsent in the box, or
    {"error"}. `who` is the job's principal: the account that asked, where
    one did (two Resume lines nobody remembered sending)."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    r = job_add(who or "dashboard", {"node": node_id}, "tell",
                {"session": str(session), "text": str(text), "timeout": int(timeout),
                 # How its agent folds a long line, so the node counts that as the echo.
                 **({"folded": str(folded)[:40]} if folded else {})})
    if r.get("error"):
        return {"error": r["error"]}
    j = _await_job(r["job"], timeout)
    if j:
        code = j.get("exit_code")
        if j["state"] == "succeeded" and code == 0:
            return {"ok": True, "sent": True, "text": text, "job": r["job"]}
        if code == 3:
            return {"ok": True, "sent": False, "typed": True, "text": text, "job": r["job"]}
        last = [x for x in (j.get("log") or "").splitlines() if x.strip()]
        return {"error": last[-1] if last else f"the send failed on {n['name']} (exit {code})"}
    job_cancel("dashboard", r["job"])
    return {"error": f"the agent on {n['name']} took the send but did not report back within {timeout}s"}


def root_wait(principal, node_id, argv, why="", timeout=600, light=False):
    """One approved command as root on a node: a system job
    with `apply: root`, waited for like run_wait. The gate is node_apply's
    (an online agent node that enrolled as a sandbox, one system job at a
    time), because root on somebody's own machine is theirs, and the agent
    refuses it there too whatever this says. The reason and the approver
    ride in the spec so the job's log, which the Jobs page keeps, says who
    allowed what and why."""
    n = node(node_id)
    if not n:
        return {"error": "no such node"}
    if n["kind"] != "agent":
        return {"error": "only an agent node takes system jobs"}
    if not (n.get("reported") or {}).get("sandbox"):
        return {"error": "this node was not provisioned as an AerieOS sandbox, so root "
                         "there is its owner's"}
    if n["state"] != "online":
        return {"error": f"the node is {n['state']}; a root command goes to an online node"}
    if node_locked(n):
        return {"error": node_locked(n)}
    if root_off(n):
        return {"error": root_off(n)}
    spec = {"apply": "root", "timeout": int(timeout), **({"light": True} if light else {}),
            "config": {"argv": [str(a) for a in argv], "why": str(why)[:300],
                       # The person, for the log's first line; the audit row
                       # keeps the principal as it is.
                       "by": str(principal).removeprefix("user:"), "timeout": int(timeout)}}
    r = job_add(principal, {"node": node_id}, "system", spec)
    if r.get("error"):
        return {"error": r["error"]}
    audit(principal, "root-run", node_id, {"argv": argv, "why": why, "job": r["job"]})
    j = _await_job(r["job"], timeout)
    if j:
        return {"code": j.get("exit_code") if j["state"] == "succeeded" or j.get("exit_code") is not None else 1,
                "out": j.get("log") or "", "job": r["job"], "state": j["state"]}
    why = _no_answer(r["job"], node_id, timeout)
    job_cancel(principal, r["job"])
    return {"error": why}


def phone_nodes():
    """The nodes a phone can be driven from: agent nodes whose census
    reports adb, with whether they are dialing in. The Phone page's picker."""
    out = []
    for n in node_list():
        if n["kind"] != "agent" or n["state"] in ("retired", "pending"):
            continue
        tc = (n.get("reported") or {}).get("toolchains") or {}
        if not isinstance(tc, dict) or not (tc.get("adb") or tc.get("android-sdk")):
            continue
        out.append({"id": n["id"], "name": n["name"], "live": bool(n.get("live")),
                    "stores": (n.get("reported") or {}).get("stores") or {}})
    return out


def job_running(node_id):
    """How many jobs this node has going, from the rows: the count the
    slot check uses. Not the agent's own number: that rides a request as a
    snapshot, and a poll held with a stale one made the next job wait out
    the whole window after the last one ended."""
    return sum(1 for r in _rows("SELECT type FROM jobs WHERE node = ? AND state IN "
                                "('assigned', 'running')", (node_id,)) if r["type"] not in SIGNIN_JOBS)


# A coding agent's sign-in and sign-out: a person reading a link and pasting a
# code, the machine idle meanwhile. Neither waits for the node's slot nor
# holds it, so a sign-in is not held behind a build, nor a build behind a
# sign-in left open for its quarter of an hour.
SIGNIN_JOBS = frozenset((agents.LOGIN_JOB, agents.LOGOUT_JOB))


# Nodes whose census a refusal has just called into question. Set by the
# gate, cleared when the agent is told; in memory because it is a nudge, not
# a fact worth surviving a restart.
_hello_wanted = {}


_reread = set()


def reread(nid, ag):
    """A node's census asked for once where another build of this controller
    read the one kept: what an agent reports and that build did not keep was
    gone until the next ten-minute hello, and a press that needs it was
    refused with "update its agent" though the agent was the newest."""
    if nid in _reread:
        return
    _reread.add(nid)
    if ag.get("read_by") != str(bundle_digest() or ""):
        ask_hello(nid)


def ask_hello(node_id):
    if node_id:
        _hello_wanted[node_id] = True
        # A Condition over the store lock, not an Event: the held poll is
        # waiting on it, and notifying is how it hears without waiting out
        # its five seconds.
        _notify()


# Sessions to end on a node, until its agent's next poll takes them: kept in
# the store (the kills table), so an End pressed just before
# the controller restarts still reaches the node. It was in memory, and the
# row the press took off the page came back with its session running. Each
# is kept with when it was asked, which the node holds against the session's
# own start, so one that arrives late never ends a session started since;
# one nobody took in a day is dropped.
KILL_KEEP_S = 86400


def _kills_take(node_id):
    """{name: asked at} for the node, taken off the table in the same
    transaction that read them."""
    with db.transaction():
        rows = _rows("SELECT name, at FROM kills WHERE node_id = ?", (node_id,))
        if rows:
            _exec("DELETE FROM kills WHERE node_id = ?", (node_id,))
    since = time.time() - KILL_KEEP_S
    return {r["name"]: float(r["at"]) for r in rows if float(r["at"]) >= since}


# node id -> {project: revision}: synced projects that moved since the
# node's agent last heard, taken by its held work request.
_sync_hints = {}


def sync_hint(node_id, project, rev):
    with _wake:
        _sync_hints.setdefault(node_id, {})[project] = rev
        _wake_gen[0] += 1
        _wake.notify_all()


_synced = {"at": 0.0, "ids": frozenset()}


def sync_node_ids():
    """The nodes that hold their projects as a synced copy, which is
    every agent node not taken off it (config workspace "off").
    Read again at most every two seconds: it is asked per project."""
    now = time.monotonic()
    if now - _synced["at"] > 2:
        _synced.update(at=now, ids=frozenset(
            n["id"] for n in node_list()
            if n.get("kind") == "agent" and n.get("state") != "retired"
            and ((n.get("config") or {}).get("workspace") or "sync") == "sync"))
    return _synced["ids"]


# ---- a hosting-only node ---------------------------------
# A node that holds no project's code and runs no sessions, only containers
# sent to it (a web-facing box): nothing of it comes back to the controller
# but what running those containers needs. Its agent may say hello, beat,
# take work, report a job's log and result, update itself, fetch an image
# shipped to it and carry a container's data in a copy or a move; nothing
# else. No project may list it, no session runs there, and only container,
# storage and network, self-update and cache-clearing jobs go to it.
HOST_VERBS = frozenset(("hello", "beat", "part", "work", "log", "result", "download",
                        "devimage", "devdata", "devdata-put", "moved"))
# ...and of those, what a node locked down (node_lockdown) still asks: its
# one job, and saying how it went; and either knocks where its controller
# moved, or it could never follow.
LOCKDOWN_VERBS = frozenset(("hello", "beat", "work", "log", "result", "moved"))
HOST_JOBS = frozenset(("compose", "system", "self-update", "cache-clear", "storage"))
# ...and one docker verb at a time about the containers it hosts: the Docker
# tab's listing is a `docker ps` exec on the node (devapp._agent_read), and
# a container's log, start, stop and restart are one exec each
# (devapp._agent_exec). With exec refused whole, a hosting-only node's
# containers could be sent but never listed, read or restarted.
HOST_DOCKER = frozenset(("ps", "inspect", "version", "info", "logs", "start", "stop", "restart"))


def host_exec_ok(type, spec):
    """Whether an exec is a docker verb a hosting-only node answers, or the
    port probe, whose program is this controller's own, word for word."""
    argv = spec.get("argv") if isinstance(spec, dict) else None
    if type != "exec" or not isinstance(argv, list) or len(argv) < 2:
        return False
    if [str(a) for a in argv[:3]] == ["python3", "-c", PROBE]:
        return True
    if str(argv[0]).rsplit("/", 1)[-1] != "docker":
        return False
    # ...and a container's Start on boot, in the one form the Docker tab
    # sends: refused, the choice never reached a hosting-only node and the
    # controller asked again at every read of its list.
    if [str(a) for a in argv[1:3]] == ["update", "--restart"] and len(argv) > 4 \
            and str(argv[3]) in ("unless-stopped", "no"):
        return True
    # ...and k3s's certificate authority read from its container, the one
    # form Add k3s on NODE sends (k3s.py): a cluster is what a hosting-only
    # node is for, and the file is public.
    if len(argv) == 5 and str(argv[1]) == "exec" and re.fullmatch(r"k3s-[a-z0-9-]{1,56}", str(argv[2])) \
            and [str(a) for a in argv[3:]] == list(K3S_CA_READ):
        return True
    return str(argv[1]) in HOST_DOCKER


# What reading k3s's certificate authority runs in its container (k3s.CA_PATH).
K3S_CA_READ = ("cat", "/var/lib/rancher/k3s/server/tls/server-ca.crt")


# Whether a container answers on its node: a TCP connect to each port on
# the loopback, or on the machine's own address where the port is
# published there alone (a service bound to the node's address), then an
# HTTP GET of the path on the ones that took it, one JSON line a port. Run on the node by its agent, as the
# agent's user, read-only: it opens a connection and reads a status line.
# Fixed here, word for word, so a hosting-only node accepts this and no
# other program (host_exec_ok), and nothing a caller sends reaches it but
# the path and the port numbers, which probe_ports checks first.
PROBE = (
    "import json,socket,sys,time,urllib.request,urllib.error\n"
    "path=sys.argv[1]\n"
    "hosts=['127.0.0.1']\n"
    "try:\n"
    " u=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);u.connect(('192.0.2.1',9));hosts.append(u.getsockname()[0]);u.close()\n"
    "except OSError:\n"
    " pass\n"
    "for p in sys.argv[2:]:\n"
    " o={'port':int(p),'open':False,'http':None,'ms':None,'error':''}\n"
    " t=time.time()\n"
    " h=hosts[0]\n"
    " for h in hosts:\n"
    "  try:\n"
    "   socket.create_connection((h,int(p)),3).close();o['open']=True;o['error']='';break\n"
    "  except OSError as e:\n"
    "   o['error']=o['error'] or str(e)[:120]\n"
    " if o['open']:\n"
    "  try:\n"
    "   r=urllib.request.urlopen('http://%s:%s%s'%(h,p,path),timeout=5);o['http']=r.status\n"
    "  except urllib.error.HTTPError as e:\n"
    "   o['http']=e.code\n"
    "  except Exception as e:\n"
    "   o['error']='not http: '+str(e)[:100]\n"
    " o['ms']=int((time.time()-t)*1000)\n"
    " print(json.dumps(o),flush=True)\n")


def probe_ports(principal, node_id, ports, path="/", timeout=30):
    """[{port, open, http, ms, error}] for each port on node_id's loopback,
    or {"error"}: PROBE run there and waited for, its record dropped once
    read (a read nobody needs on the Jobs page)."""
    ports = [int(p) for p in ports][:16]
    if not ports:
        return {"error": "no port to probe"}
    if not isinstance(path, str) or not path.startswith("/") or len(path) > 200 \
            or any(c.isspace() or ord(c) < 32 for c in path):
        return {"error": "a path starts with / and holds no spaces: /health, /v1/stats"}
    r = run_wait(principal, node_id, ["python3", "-c", PROBE, path] + [str(p) for p in ports],
                 timeout=timeout, forget=True, title="probe the loopback")
    if r.get("error"):
        return r
    out = []
    for line in (r.get("out") or "").splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    if not out:
        return {"error": f"the probe said nothing back (exit {r.get('code')}): {(r.get('out') or '').strip()[-200:]}"}
    return {"ports": out}


def host_only(n):
    """Whether a node (its row or its id) hosts containers and nothing else."""
    n = node(n) if isinstance(n, str) else n
    return bool(((n or {}).get("config") or {}).get("host_only"))


# What a hosting-only node runs, of the Library's kinds
# (spaces build on a node of their own and deploy to a hosting one).
HOST_KINDS = ("service", "app")


def builds_elsewhere(nid):
    """Why a toolchain, a tool pack or a coding agent is not installed on
    `nid`, or "": a hosting-only node runs services and apps, and what a
    space builds with goes on the nodes where spaces build."""
    if not host_only(nid):
        return ""
    return (f"{(node(nid) or {}).get('name') or 'this node'} hosts containers only: toolchains, coding agents "
            "and tool packs go on a node where spaces build")


def host_refuses(nid, verb, what=""):
    """Why this node's agent may not use `verb`, or "": only a hosting-only
    node's are narrowed. `what` is a download's: the agent itself may come,
    the bb bundle may not."""
    if not host_only(nid):
        return ""
    if ((node(nid) or {}).get("config") or {}).get("lockdown"):
        return "" if verb in LOCKDOWN_VERBS else (f"this node is locked down: {verb} is refused, "
                                                  "and it may take only its lockdown job")
    if verb in HOST_VERBS and not (verb == "download" and what):
        return ""
    return (f"this node hosts containers only: {verb}"
            + (f" ({what})" if what else "") + " is not something it is given or may send")


# When a hosting-only node's refused verb was last audited (server's Handler._agent).
_host_refused_at = {}
_host_refused_lock = threading.Lock()
# How many verbs a node is audited for in an hour: a box asking made-up
# verbs on a loop neither fills the audit log nor grows the table.
HOST_REFUSED_VERBS = 16


# How many hellos a hosting-only node may say a minute: each writes its row
# and moves the token every page re-reads the nodes on, so a box saying it
# on a loop would keep every dashboard reading. The agent says one
# every ten minutes, and again after a job changed the machine.
HOST_HELLOS_A_MINUTE = 12
_host_hellos = {}


def host_hello_allowed(nid, now):
    """Whether a hosting-only node's hello is taken now, counted."""
    with _host_refused_lock:
        seen = [t for t in _host_hellos.get(nid, []) if now - t < 60]
        if len(seen) >= HOST_HELLOS_A_MINUTE:
            _host_hellos[nid] = seen
            return False
        _host_hellos[nid] = seen + [now]
        return True


def host_refused_audit(nid, verb, now):
    """Whether this refusal is audited now, kept: once an hour a node and
    verb, and HOST_REFUSED_VERBS verbs a node an hour, the last of them
    saying the rest go unrecorded."""
    with _host_refused_lock:
        for k in [k for k, t in _host_refused_at.items() if now - t >= 3600]:
            del _host_refused_at[k]
        if (nid, verb) in _host_refused_at:
            return ""
        seen = sum(1 for n, _v in _host_refused_at if n == nid)
        if seen >= HOST_REFUSED_VERBS:
            return ""
        _host_refused_at[(nid, verb)] = now
    return verb[:60] + (" (and any more verbs this hour, unrecorded)" if seen == HOST_REFUSED_VERBS - 1 else "")


def session_kill(node_id, name):
    """End a tmux session on a node: queued for the agent's held poll, and
    the poll woken so it goes now. The name is the node's own (the session
    account's prefix included); the page's name for it is translated back
    by the caller."""
    n = node(node_id)
    if not n or n["kind"] != "agent":
        return {"error": "no such node"}
    # When it was asked, kept with it: an agent that hears late (its held
    # poll down while the controller restarted) must not end a session
    # started under the same name since, which is what Restart makes.
    # Written before the wake's lock is taken, never under it: a wake may
    # come from inside the store's lock, so the two are taken in that order.
    _exec("INSERT OR REPLACE INTO kills (node_id, name, at) VALUES (?, ?, ?)", (node_id, str(name)[:120], time.time()))
    # Which session of that name it is: the one the node last listed, by
    # the moment the node says it was made.
    was = next((r for r in ((n.get("reported") or {}).get("sessions") or [])
                if isinstance(r, dict) and r.get("name") == str(name)[:120]), None)
    with _wake:
        # Off the list from this moment: the heartbeat that stops carrying
        # it is up to a poll away, and a row that stays after ✕ for twenty
        # seconds reads as a button that did nothing.
        now = time.time()
        for k in [k for k, (at, _made) in _ended.items() if now - at > ENDING_S]:
            del _ended[k]
        _ended[(node_id, str(name)[:120])] = (now, _made_at(was) if was else None)
        _wake_gen[0] += 1
        _wake.notify_all()
    return {"ok": True, "queued": True}


# (node id, session name) -> (when the operator ended it, when the node
# said that session was made), so the row goes at once rather than at the
# next heartbeat; forgotten after a minute (ENDING_S, at the next end), by
# which time the node has either dropped it or it is genuinely back. A row
# of that name the node says was made at another moment is another
# session, which is what Restart starts, and is listed at once
# (still_ending).
_ended = {}
ENDING_S = 60


def _made_at(row):
    """When the node says a session was made, by its own clock, or 0."""
    try:
        return float((row or {}).get("created") or 0)
    except (TypeError, ValueError):
        return 0


def still_ending(node_id, row, now=None):
    """Whether a node's session row is one a person just ended, to keep off
    the lists until the node drops it: ended within the minute, and the
    session that was ended. A Restart's new session has the old one's name,
    and for that minute the space's card said Start agent with the session
    running. Which session a row is, is the moment the node says it was
    made, compared with what the node said of the one ended and never
    with this controller's clock: a node a few seconds behind hid a
    Restart's new session for the minute, and one ahead listed a session
    just ended. Only where the node had not listed the session before it
    was ended are the two clocks compared.
    """
    at, was = _ended.get((node_id, str((row or {}).get("name") or "")), (0, None))
    if (time.time() if now is None else now) - at > ENDING_S:
        return False
    made = _made_at(row)
    return made == was if was else made <= at
# ...when the agent's poll took that kill, and when each node's heartbeat
# last listed its sessions: a heartbeat after the kill was taken that no
# longer lists it says it has ended (session_gone).
_kill_taken = {}
_sessions_at = {}


def session_gone(node_id, name):
    """True once the node has said the session it was told to end is gone:
    a heartbeat after its agent took the kill, without it."""
    taken = _kill_taken.get((node_id, str(name)[:120]))
    if not taken or _sessions_at.get(node_id, 0) <= taken:
        return False
    rows = ((node(node_id) or {}).get("reported") or {}).get("sessions") or []
    return not any(isinstance(r, dict) and r.get("name") == name for r in rows)


def session_kill_wait(node_id, name, timeout=25):
    """session_kill, answered once the node says the session has ended (a
    Restart's new one would otherwise attach to the one going down), or
    with gone False, the node and its name for the session when it has not
    said so within `timeout`."""
    r = session_kill(node_id, name)
    if r.get("error"):
        return r
    deadline = time.time() + timeout
    while time.time() < deadline:
        if session_gone(node_id, name):
            return {"ok": True, "gone": True}
        time.sleep(0.25)
    # Not yet, which is not never: an agent busy starting (its first census
    # after its own update is over a minute on a full node) takes the end
    # when it next polls. Named, so the page can go on asking session_gone
    # rather than tell the person to press again.
    return {"ok": True, "gone": False, "node": node_id, "name": name}


# tmux commands for a node's sessions (keys, a console's line, a macro),
# queued the same way, taken by the same poll. Each is {"session", "argv"}
# with the node's own session name already in argv, or {"session", "page"}
# for the paging decision the agent has to make on the pane it can see.
# Kept beside when each was asked, and typed only while that is recent:
# keys sent as a node dropped were kept with no age and typed,
# Enter and all, into whatever session held that name when it came back a
# day later. A kill queued the same way carries its age already.
_tmux_ops = {}
TMUX_KEEP_S = 120
TMUX_OPS_MAX = 64


def session_tmux(node_id, ops):
    n = node(node_id)
    if not n or n["kind"] != "agent":
        return {"error": "no such node"}
    now = time.time()
    with _wake:
        q = _tmux_ops.setdefault(node_id, [])
        q.extend((now, op) for op in ops[:16])
        del q[:-TMUX_OPS_MAX]
        _wake_gen[0] += 1
        _wake.notify_all()
    return {"ok": True, "queued": True}


def _tmux_take(node_id):
    """The node's queued tmux commands asked within TMUX_KEEP_S, in order;
    older ones are dropped, never typed."""
    with _wake:
        q = _tmux_ops.pop(node_id, None) or []
    since = time.time() - TMUX_KEEP_S
    return [op for at, op in q if at >= since]


def node_sessions():
    """{node id: (name, [session rows])} for every online agent node whose
    heartbeat carried its tmux sessions (roadmap #24)."""
    out = {}
    for n in node_list():
        if n["kind"] != "agent" or n["state"] != "online" or not n.get("live"):
            continue
        rows = (n.get("reported") or {}).get("sessions")
        if isinstance(rows, list):
            now = time.time()
            # A session whose program has ended is not running, though its
            # pane is kept for what it said: it read as running until
            # somebody pressed Restart, and its start is a fresh one.
            out[n["id"]] = (n["name"], [r for r in rows if not still_ending(n["id"], r, now) and not r.get("dead")])
    return out


# A read that takes a second does not queue behind a build that takes fifteen
# minutes. A node runs `concurrency` jobs at once, usually one, and the
# probes the dashboard draws itself from (uname for Test, `docker ps` for the
# manager, `adb devices` for the phone census, a log tail) waited for that one
# slot like a build would, timed out, and were reported as an agent that "did
# not report back", on a machine that was healthy and busy. They are exec jobs
# with a short timeout of their own, which is what marks them: nothing that
# builds, installs or deploys is asked to finish in half a minute. A couple may
# run beside whatever holds the slot. The agent needs nothing new for this: it
# polls for work whatever is running and leaves placement to these rows.
LIGHT_S = 30
LIGHT_SLOTS = 2


def _light(j):
    try:
        t = int((j.get("spec") or {}).get("timeout") or 0)
    except (TypeError, ValueError):
        return False
    # ...and a machine log read, a root `system` job marked light by
    # log_read_named: a journal tail waited up to a storage measurement's
    # fifteen minutes behind it, then was taken back.
    light = j.get("type") == "exec" or (j.get("type") == "system" and (j.get("spec") or {}).get("light") is True)
    return light and 0 < t <= LIGHT_S


def _light_running(node_id):
    return sum(1 for r in _rows("SELECT * FROM jobs WHERE node = ? AND "
                                "state IN ('assigned', 'running')", (node_id,))
               if _light(_job_out(r)))


# How long a job may sit `assigned` with no word from the agent before it
# goes back to the queue: a poll's answer can be lost (the agent restarted,
# the socket closed under it), and until now the job held a lane on the node
# until the agent's next hello, up to ten minutes, unnamed. An agent
# that took a job says so within seconds (its first step or the keepalive).
ASSIGN_LOST_S = 2 * POLL_S + 40


def _requeue_unclaimed(node_id):
    cut = int(time.time()) - ASSIGN_LOST_S
    for r in _rows("SELECT id FROM jobs WHERE node = ? AND state = 'assigned' AND "
                   "started < ?", (node_id, cut)):
        _exec("UPDATE jobs SET state = 'queued', started = NULL WHERE id = ? "
              "AND state = 'assigned'", (r["id"],))
        if not _quiet(r["id"]):
            _jstate_bump()


# ...and how long past its own timeout a job may stay `running` with no
# result before it is failed: a job whose end never came back held the
# node's one slot for good. A lent phone's base64 screenshot did,
# unseen because probes are not listed, and every sign and rebuild on
# that node queued behind it for hours while short execs went on the light
# lane (report #55). A job with no timeout gets the longest the agent gives
# any kind, a build's.
RUN_LOST_S = 300
RUN_DEFAULT_S = 6 * 3600


def _fail_overdue(node_id):
    now = int(time.time())
    for r in _rows("SELECT id, spec, started FROM jobs WHERE node = ? AND state = 'running'", (node_id,)):
        try:
            spec = json.loads(r["spec"] or "{}")
        except (ValueError, TypeError):
            spec = {}
        try:
            limit = int(spec.get("timeout") or RUN_DEFAULT_S) + RUN_LOST_S
        except (ValueError, TypeError):
            limit = RUN_DEFAULT_S + RUN_LOST_S
        if r["started"] and r["started"] < now - limit:
            _exec("UPDATE jobs SET state = 'failed', ended = ?, step = '', error = ? "
                  "WHERE id = ? AND state = 'running'",
                  (now, "lost: ran past its time limit and the node never sent its end", r["id"]))
            if not _quiet(r["id"]):
                _jstate_bump()


# Whether a queued toolchain or image job waits for another writing the
# store: toolchains.store_gate, handed in by the server.
store_gate = None


def _at_work(node_id, type=None, skip=""):
    """The jobs handed to a node and not finished, of a type or any, but `skip`."""
    return [x for x in jobs_for(node_id=node_id, type=type, active=True, n=50)
            if x["state"] in ("assigned", "running") and x["id"] != skip]


def job_waits(j, node_id):
    """Whether a queued job waits for one already at work that it would
    collide with. A press while such a job runs is queued behind it, never
    refused (every job queues unless there is a reason
    it cannot), and handed over here once that one has ended:

    - a toolchain or image job, for one writing the same part of the store,
      on this node or another sharing it (toolchains.store_gate);
    - a system job, for another system job on the node (two applies racing
      on one fstab), a light one (a quick root command) neither waiting nor
      waited for; a reboot or power-off, for an install there as well, since
      a restart in the middle of one leaves it half on the machine; an
      array's, for a SnapRAID run the census says is still going;
    - a coding agent's install, update or removal, for another of the same
      agent on the node;
    - a container's compose job, for another on the same instance."""
    t, sp = j.get("type") or "", j.get("spec") or {}
    if t in ("toolchain", "image"):
        return bool(store_gate and store_gate(j, node_id))
    if t == "system":
        if sp.get("light"):
            return False
        if sp.get("apply") in ("reboot", "poweroff") and any(x["type"] in POWER_WAITS for x in _at_work(node_id, skip=j["id"])):
            return True
        # SnapRAID's long runs (a sync, a scrub) go on after their job has
        # ended, so an array job waits for the census to say none is going.
        if sp.get("apply") == "storage-array":
            arr = ((node(node_id) or {}).get("reported") or {}).get("array")
            if isinstance(arr, dict) and arr.get("running"):
                return True
        return system_job_for(node_id, j["id"]) is not None
    if t in POWER_WAITS:                                     # an agent's update job
        return bool(_at_work(node_id, t, j["id"]))
    if t == "compose":
        inst = sp.get("instance") or ""
        return any(x.get("project") == j.get("project") and ((x.get("spec") or {}).get("instance") or "") == inst
                   for x in _at_work(node_id, "compose", j["id"]))
    return False


def job_next(node_id, wait, runner="node", alive=None):
    """The oldest queued job this node may take, for this runner, else wait
    up to `wait` seconds for one, or for a cancel request, which comes back
    as {"cancel": [ids]} so the agent's held poll hears it at once.

    `alive` says whether the poll's client is still connected, and is asked
    before anything is handed over. A held poll outlives the agent that
    made it: an agent that restarted (its self-update, a kill) leaves its
    last poll on this side for up to a poll length, and a job queued in
    that window was assigned to the dead poll, written to a closed socket,
    and marked lost by the new agent's first hello, which never had it. The
    same poll would have swallowed a cancel, a session kill or a hello
    request. So a poll nobody is listening to takes nothing.

    Drain is honored here: a draining node's agent keeps polling (that is
    how the operator sees it is alive) and is simply never handed work. So
    is concurrency, counted from the rows. The job's node is written at this
    moment and never again: placement frozen at assignment."""
    deadline = time.time() + max(0, float(wait))
    while True:
        if alive is not None and not alive():
            return None
        with _wake:
            gen = _wake_gen[0]
        with _scan_lock(node_id):
            got = _job_next_scan(node_id, runner)
        if got is not None:
            return got
        left = deadline - time.time()
        if left <= 0:
            return None
        with _wake:
            if _wake_gen[0] == gen:
                _wake.wait(min(left, 5))


def _job_next_scan(node_id, runner):
    """One look for what job_next hands this node's poll, or None. Each read
    and write takes the store's lock for itself, and a queued job is taken
    only while it is still queued (two nodes' polls may look at an unplaced
    one at once)."""
    n = node(node_id)
    if n and n["state"] == "draining" and runner == "node":
        # Paused, it is handed nothing but its own Reboot or Shut down.
        upd = _update_gate(node_id, power_only=True)
        if upd and _exec("UPDATE jobs SET state = 'assigned', node = ?, started = ? WHERE id = ? AND state = 'queued'",
                         (node_id, int(time.time()), upd["id"])).rowcount == 1:
            _jstate_bump()
            return upd | {"state": "assigned", "node": node_id}
        return None
    if n and n["state"] == "online":
        _requeue_unclaimed(node_id)
        _fail_overdue(node_id)
        # A slot free, or not: with none, a LIGHT job may still go
        # (see _light). Everything else waits for the slot as before.
        free = job_running(node_id) < n["concurrency"]
        lane = not free and _light_running(node_id) < LIGHT_SLOTS
        # An agent update waits for the node to go quiet: the
        # agent refuses it while another job runs, and a node always
        # doing something (a session building and testing all day)
        # refused every press. So while one is queued the node is
        # handed nothing new, and it is handed the update once what
        # was running has finished; a node not quiet within
        # UPDATE_QUIET_S fails it, saying so, and works again.
        # Not on a node locked down: its lockdown job is all it takes.
        upd = _update_gate(node_id) if runner == "node" and not (n.get("config") or {}).get("lockdown") else None
        # ...and while a store move runs, nothing else is handed out
        # either: what the node runs reads and writes the stores.
        # A sign-in is handed out past a full slot (SIGNIN_JOBS),
        # but not past either of these.
        stopped = False
        if upd is None and runner == "node" and (storage_moving(node_id) or {}).get("state") == "moving":
            free = lane = False
            stopped = True
        if upd is not None:
            free = lane = False
            stopped = True
            if upd and _exec("UPDATE jobs SET state = 'assigned', node = ?, started = ? "
                             "WHERE id = ? AND state = 'queued'",
                             (node_id, int(time.time()), upd["id"])).rowcount == 1:
                _jstate_bump()
                # ...naming what the agent last said it holds that
                # this side has finished or dropped. The agent
                # passes over only those of them whose work
                # has ended and that are only posting their end, so a
                # stuck job no longer blocks its own way out and a
                # job still working is never left behind.
                held = (n.get("agent") or {}).get("held") or []
                spec = (upd.get("spec") or {}) | {"settled": held}
                return upd | {"state": "assigned", "node": node_id, "spec": spec}
        for j in (_rows("SELECT * FROM jobs WHERE state = 'queued' AND "
                        "(node = ? OR node = '') ORDER BY queued, id",
                        (node_id,)) if not stopped else ()):
            j = _job_out(j)
            # Queued, but its plan is still being prepared
            # (devactions._submit): not this poll's.
            if (j.get("spec") or {}).get("hold"):
                continue
            if runner_of(j["type"], n["kind"]) != runner or not fits(j, n):
                continue
            if not free and not (lane and _light(j)) and j["type"] not in SIGNIN_JOBS:
                continue
            # One pressed while another it would collide with
            # runs waits its turn here (job_waits).
            if job_waits(j, node_id):
                continue
            # An agent's job is `assigned` until its first log post
            # says it started: the poll reply can be lost on the
            # wire. The controller's own runner starts it on the
            # thread that asked, so it is running from here.
            st = "running" if runner == "controller" else "assigned"
            if _exec("UPDATE jobs SET state = ?, node = ?, "
                     "started = ? WHERE id = ? AND state = 'queued'",
                     (st, node_id, int(time.time()), j["id"])).rowcount != 1:
                continue
            if not _quiet(j["id"]):
                _jstate_bump()
            return j | {"state": st, "node": node_id}
    if runner == "node":
        asked = [r["id"] for r in _rows(
            "SELECT id FROM jobs WHERE node = ? AND cancel = 1 AND "
            "state IN ('assigned', 'running')", (node_id,))]
        if asked:
            return {"cancel": asked}
        # ...and the sessions the operator has ended from the
        # Sessions card (roadmap #24): a node's tmux is the
        # session account's on that machine, so the agent kills
        # them, and the held poll is how it hears at once.
        kills = _kills_take(node_id)
        if kills:
            for k in kills:
                _kill_taken[(node_id, k)] = time.time()
            # The names as every agent reads them, and beside them how
            # long ago each was asked, in seconds: an age, not a time,
            # so the node's clock need not agree with this one's.
            now = time.time()
            return {"kill_sessions": sorted(kills),
                    "kill_ages": {k: round(now - at, 1) for k, at in kills.items()}}
        ops = _tmux_take(node_id)
        if ops:
            return {"tmux": ops}
        # ...and a request for a fresh census, when something has
        # been refused on the strength of an old one. The agent says
        # hello every ten minutes, which is fine for a display and
        # too coarse for a gate: a refusal can be reasoning about a
        # node as it was nine minutes ago, and the retry a human
        # makes five seconds later reasons about the same stale
        # answer. This is how the next one does not.
        if _hello_wanted.pop(node_id, None):
            return {"hello": True}
        # ...and setup having ended where the screen still takes
        # admin with no password.
        if _console_close_due(node_id):
            return {"console_close": True}
        # ...and the synced projects that moved (wssync.py):
        # the agent asks what changed, so a save on another node or
        # on the controller reaches this one in a second, not at its next
        # look of its own.
        with _wake:
            moved = _sync_hints.pop(node_id, None)
        if moved:
            return {"sync": moved}
    return None


# Whether this controller has finished being first set up: joined by
# server.py, which holds the accounts, the settings and the move.
setup_over = lambda: False
_console_asked = {}


def _console_close_due(node_id):
    """Whether to tell a node to close the login with no password at its
    screen: setup has ended and its census says the login is open. Not by
    the machine being the own one, since the row a landed move brings may
    not be marked so. At most once a minute, so a machine that cannot close
    it is not asked on every poll; its census says when it has."""
    if not setup_over():
        return False
    if not (((node(node_id) or {}).get("reported") or {}).get("console") or {}).get("open"):
        return False
    now = time.time()
    if now - _console_asked.get(node_id, 0) < 60:
        return False
    _console_asked[node_id] = now
    return True


UPDATE_QUIET_S = 600
# A store move waits longer for quiet: it also waits for every
# session there to finish its turn, and a turn can run a while.
STORAGE_QUIET_S = 1800


def _quiet_storage(j):
    """A storage apply that moves a store: it waits for the
    node to be quiet, and holds it while it runs."""
    sp = j.get("spec") or {}
    return j.get("type") == "system" and sp.get("apply") == "storage" and bool(sp.get("quiet"))


def _update_gate(node_id, power_only=False):
    """None when no agent update, no store move and no Reboot or Shut down
    is queued for this node (`power_only`: the last alone, which is all a
    paused node is handed);
    else the job to hand over now (the node is quiet), or {} while it waits
    for the node's running jobs to finish, and for a store move its sessions'
    turns too (working_on). One that has waited too long is failed with what
    kept the node busy, and the node works on."""
    rows = [_job_out(r) for r in _rows("SELECT * FROM jobs WHERE state = 'queued' AND node = ? "
                                       "AND type IN ('self-update', 'system') ORDER BY queued, id", (node_id,))]
    rows = [j for j in rows if j["type"] == "self-update" or _quiet_storage(j) or _power_job(j)]
    if power_only:
        rows = [j for j in rows if _power_job(j)]
    if not rows:
        return None
    j = rows[0]
    store = _quiet_storage(j)
    power = _power_job(j)
    # A shut down that is forced, or one told to go now, waits for nothing.
    if power and (((j.get("spec") or {}).get("config") or {}).get("force") or ((j.get("spec") or {}).get("config") or {}).get("now")):
        return j
    busy = _rows("SELECT type, COUNT(*) AS n FROM jobs WHERE node = ? AND state IN ('assigned', 'running') "
                 "GROUP BY type", (node_id,))
    turning = working_on(node_id) if store and working_on else 0
    if not busy and not turning:
        return j
    wait = STORAGE_QUIET_S if store else POWER_QUIET_S if power else UPDATE_QUIET_S
    if time.time() - int(j.get("queued") or 0) > wait:
        what = ", ".join([f"{b['n']} {b['type']}" for b in busy]
                         + ([f"{turning} session{'' if turning == 1 else 's'} working"] if turning else []))
        # Guarded on the state: one canceled since the read above stays canceled.
        cur = _exec("UPDATE jobs SET state = 'failed', ended = ?, step = '', error = ? WHERE id = ? AND state = 'queued'",
                    (int(time.time()), f"the node never went quiet for the {'store move' if store else 'restart or shut down' if power else 'update'} in "
                                       f"{wait // 60} minutes: still running {what}; press "
                                       + ("it again, and Go now to stop waiting" if power else
                                          f"{'Apply' if store else 'Update agent'} again when they finish"),
                     j["id"]))
        if cur.rowcount:
            _jstate_bump()
        return None
    return {}


def storage_moving(node_id):
    """{state: waiting|moving, job, since} while a store move is queued for
    this node or running on it, else None: what a session's
    next turn waits for, and what the node's row says."""
    for j in (_job_out(r) for r in _rows("SELECT * FROM jobs WHERE node = ? AND type = 'system' AND "
                                          "state IN ('queued', 'assigned', 'running') ORDER BY queued, id",
                                          (node_id,))):
        if _quiet_storage(j):
            return {"state": "waiting" if j["state"] == "queued" else "moving", "job": j["id"],
                    "since": int(j.get("started") or j.get("queued") or 0)}
    return None


def _job_out(j):
    j = dict(j)
    for k in ("placement", "source", "spec", "outputs"):
        with contextlib.suppress(ValueError, TypeError):
            j[k] = json.loads(j[k])
    j["cancel"] = bool(j.get("cancel"))
    return j


def jobs_going(requested_by):
    """The jobs one principal asked for that have not ended: [{id, node,
    spec}], oldest first."""
    out = []
    for r in _rows("SELECT id, node, placement, spec FROM jobs WHERE requested_by = ? AND state IN ('queued', 'assigned', 'running') "
                   "ORDER BY queued", (requested_by,)):
        try:
            spec, place = json.loads(r["spec"] or "{}"), json.loads(r["placement"] or "{}")
        except ValueError:
            continue
        out.append({"id": r["id"], "node": r["node"] or (place.get("node") if isinstance(place, dict) else "") or "",
                    "spec": spec if isinstance(spec, dict) else {}})
    return out


def job(job_id, with_log=True):
    got = _rows("SELECT * FROM jobs WHERE id = ?", (job_id,))
    if not got:
        return None
    j = _job_out(got[0])
    if with_log:
        j["log"] = "".join(r["chunk"] for r in _rows(
            "SELECT chunk FROM job_logs WHERE job_id = ? ORDER BY seq",
            (job_id,)))
    return j


# ---- retention on the job logs --------------------
#
# A job's log is the only copy of what a node's job wrote, and it lives in the
# controller's store: nothing else has it, and until this there was no DELETE
# for one anywhere in the tree. A build's log runs to megabytes, so a busy
# project fills /config's database and nothing says so.
#
# The ROW is kept and only the CHUNKS go. The job list, its state, its exit
# code and what it produced are the history and stay; what is dropped is the
# console output, which is the large part and the part nobody reads a month
# later. A list that forgets a build ran is worse than one that cannot show
# you its output.
#
# Hard-coded with a reason rather than a setting, per env-only-what-must: a
# limit is a default with a reason in the code or a field on the Settings tab,
# and that tab holds switches today. These two numbers are the same pair every
# other store here uses, a count and an age, and the count wins where they
# disagree: forty builds on a quiet project can be a year of history, and
# thirty days on a busy one can be a thousand.
JOB_LOG_KEEP = 40          # newest jobs per project whose logs are kept
JOB_LOG_DAYS = 30          # ...and nothing older than this, however few there are
# ...where "this" is the operator's Days of logs kept, the one policy every
# log here follows (logs.days, set by server.py); 30 is its default and the
# number until it is set.
log_days = lambda: JOB_LOG_DAYS   # noqa: E731
# A job's log while it runs, whatever the sweep says after: a chatty build
# stored every chunk it sent until it ended. Past this many 32 kB chunks
# (16 MB) the middle goes and a line says how much; the start and the end
# are what anyone reads.
JOB_LOG_MAX_CHUNKS = 512
JOB_LOG_HEAD_CHUNKS = 32
# The job ROWS (spec, outputs, error): kept far longer than their logs,
# because "did this ever run" is history, but not for ever.
JOB_ROWS_KEEP = 2000       # newest finished jobs per project kept as rows
JOB_ROWS_DAYS = 365


def prune_job_logs(project=None):
    """Drop the log chunks past the policy; how many jobs lost theirs.

    Per project, because one project building all day should not age out
    another's, and a controller serving several people is the case this
    exists for.
    """
    where = "WHERE project = ?" if project else ""
    args = (project,) if project else ()
    gone = 0
    cutoff = int(time.time()) - log_days() * 86400
    for row in _rows(f"SELECT DISTINCT project FROM jobs {where}", args):
        proj = row["project"]
        # Only the jobs past the policy that still HAVE a log, in one read:
        # asked one job at a time, every job ending looked at each of the
        # up to two thousand rows a project keeps, on the store's one lock,
        # which the trace put at over a second of the server's time per
        # result. Past the policy is beyond the newest
        # N by when they ended (a job still running has no `ended` and sorts
        # first, which is right: it is the one being read), or older than
        # the days a log is kept.
        doomed = _rows(
            "SELECT DISTINCT l.job_id FROM job_logs l JOIN jobs j ON j.id = l.job_id "
            "WHERE j.project = ? AND j.state IN ('succeeded', 'failed', 'canceled') "
            "AND (COALESCE(j.ended, j.queued) < ? OR j.id NOT IN ("
            "SELECT id FROM jobs WHERE project = ? AND state IN ('succeeded', 'failed', 'canceled') "
            "ORDER BY COALESCE(ended, queued) DESC LIMIT ?))",
            (proj, cutoff, proj, JOB_LOG_KEEP))
        for r in doomed:
            _exec("DELETE FROM job_logs WHERE job_id = ?", (r["job_id"],))
            gone += 1
    return gone


def forget_secrets(job_id=None):
    """A finished job's `secret_env` taken off its row: what a node
    was handed for one job (a deploy's cluster token, its registry password)
    is kept no longer than the job runs. One job's, or every finished job
    still carrying one (the sweep, for a row ended by a loss or a restart).
    How many rows changed."""
    q = ("SELECT id, spec FROM jobs WHERE state IN ('succeeded', 'failed', 'canceled') AND spec LIKE '%\"secret_env\"%'"
         + (" AND id = ?" if job_id else ""))
    n = 0
    for r in _rows(q, (job_id,) if job_id else ()):
        try:
            spec = json.loads(r["spec"] or "{}")
        except ValueError:
            continue
        if isinstance(spec, dict) and spec.pop("secret_env", None) is not None:
            _exec("UPDATE jobs SET spec = ? WHERE id = ?", (json.dumps(spec), r["id"]))
            n += 1
    return n


def prune_jobs():
    """Drop finished job rows past JOB_ROWS_KEEP per project and older than
    JOB_ROWS_DAYS, with whatever log they still have. How many went."""
    gone = 0
    cutoff = int(time.time()) - JOB_ROWS_DAYS * 86400
    for row in _rows("SELECT DISTINCT project FROM jobs"):
        old = _rows("SELECT id FROM jobs WHERE project = ? AND state IN ('succeeded', 'failed', 'canceled') "
                    "AND COALESCE(ended, queued) < ? ORDER BY COALESCE(ended, queued) DESC LIMIT -1 OFFSET ?",
                    (row["project"], cutoff, JOB_ROWS_KEEP))
        for r in old:
            _exec("DELETE FROM job_logs WHERE job_id = ?", (r["id"],))
            _exec("DELETE FROM jobs WHERE id = ?", (r["id"],))
            gone += 1
    return gone


def clear_job_logs():
    """Every finished job's log, for the Logs section's Clear: the rows stay,
    as the sweep keeps them. How many jobs lost theirs."""
    ids = [r["job_id"] for r in _rows(
        "SELECT DISTINCT l.job_id FROM job_logs l JOIN jobs j ON j.id = l.job_id "
        "WHERE j.state IN ('succeeded', 'failed', 'canceled')")]
    for jid in ids:
        _exec("DELETE FROM job_logs WHERE job_id = ?", (jid,))
    return len(ids)


def _cap_job_log(job_id):
    """Keep one job's log under JOB_LOG_MAX_CHUNKS while it runs: the first
    JOB_LOG_HEAD_CHUNKS and the newest, with the middle replaced by one line
    that says how much went, at the seq where the gap is."""
    n = _rows("SELECT COUNT(*) AS n FROM job_logs WHERE job_id = ?", (job_id,))[0]["n"]
    if n <= JOB_LOG_MAX_CHUNKS:
        return
    seqs = [r["seq"] for r in _rows("SELECT seq FROM job_logs WHERE job_id = ? ORDER BY seq", (job_id,))]
    drop = seqs[JOB_LOG_HEAD_CHUNKS:len(seqs) - (JOB_LOG_MAX_CHUNKS - JOB_LOG_HEAD_CHUNKS - 1)]
    if not drop:
        return
    size = sum(r["n"] for r in _rows(
        f"SELECT LENGTH(chunk) AS n FROM job_logs WHERE job_id = ? AND seq IN ({','.join('?' * len(drop))})",
        (job_id, *drop)))
    _exec(f"DELETE FROM job_logs WHERE job_id = ? AND seq IN ({','.join('?' * len(drop))})", (job_id, *drop))
    _exec("INSERT INTO job_logs (job_id, seq, at, chunk) VALUES (?, ?, ?, ?)",
          (job_id, drop[0], int(time.time()),
           f"\n{product.said} {size} characters of this job's output left out here: a job keeps "
           f"its first and its newest {JOB_LOG_MAX_CHUNKS * 32 // 1024} MB at most\n"))


def job_forget(job_id):
    """Drop a finished job and its log: only for a probe whose answer was
    read by the caller that queued it (run_wait's `forget`). A job somebody
    queued is a record and is never dropped here."""
    _exec("DELETE FROM job_logs WHERE job_id = ?", (job_id,))
    _exec("DELETE FROM jobs WHERE id = ? AND state IN "
          "('succeeded', 'failed', 'canceled')", (job_id,))
    _probe_ids.discard(job_id)


def job_tail(job_id, n=4000, chunks=40):
    """The end of a job's log, for a row that shows where it got to: the
    last `chunks` of what it posted, cut to the last n characters."""
    text = "".join(r["chunk"] for r in _rows(
        "SELECT chunk FROM job_logs WHERE job_id = ? ORDER BY seq DESC "
        "LIMIT ?", (job_id, int(chunks)))[::-1])
    return text[-n:]


def job_set(job_id, **fields):
    """The runner's progress: step, error. Nothing else is settable this
    way: state moves through job_next / job_result / job_cancel only."""
    sets = {k: str(v)[:500] for k, v in fields.items() if k in ("step", "error")}
    if sets:
        _exec("UPDATE jobs SET " + ", ".join(f"{k} = ?" for k in sets)
              + " WHERE id = ?", (*sets.values(), job_id))
        if not _quiet(job_id):
            # A step word or a reason is what a row draws, so the state-only
            # rev moves too: the controller's own runner sets them here.
            _jbump()
            _jsrev[0] += 1


def job_log(node_id, job_id, chunks, step=None):
    """Append log chunks. Each carries the agent's sequence number, and a
    chunk already stored is dropped, so an agent that lost the answer to a
    post and sends the batch again (door 5: it buffers what it could not
    report) never doubles a line. The answer carries the cancel flag: a
    runner posts output every half second, so this is how one that is busy
    hears it should stop."""
    got = _rows("SELECT node, state, cancel, error FROM jobs WHERE id = ?", (job_id,))
    # A job with no row is one this side dropped while the agent still ran it
    # (a probe forgotten once its row said finished). Refusing the post kept
    # it forever: the agent posts its log before its result and retries a
    # refused log for good, so the job never left the agent's count and every
    # self-update on that node failed "busy". Taken and stored
    # nowhere; the job is NOT told to stop (the operator: nothing is ended
    # unless it is stuck), so it runs to its own end, whose result is then
    # refused and dropped.
    if not got:
        return {"ok": True, "stored": 0, "gone": True}
    if got[0]["node"] != node_id:
        return {"error": "not this node's job"}
    # A job that ended takes no more of its log, or a node could fill each
    # of its old jobs to the cap again: taken and stored nowhere, as for a
    # job with no row. One this side called lost is still the node's to
    # finish (job_result takes its late end), so its lines are kept.
    lost = got[0]["state"] == "failed" and str(got[0]["error"] or "").startswith(("node lost", "lost:"))
    if got[0]["state"] not in ("assigned", "running") and not lost:
        return {"ok": True, "stored": 0, "ended": True}
    now = int(time.time())
    n = 0
    with _lock:
        for c in chunks if isinstance(chunks, list) else []:
            if not isinstance(c, dict):
                continue
            try:
                seq = int(c.get("seq"))
            except (TypeError, ValueError):
                continue
            if _rows("SELECT 1 FROM job_logs WHERE job_id = ? AND seq = ?",
                     (job_id, seq)):
                continue
            _exec("INSERT INTO job_logs (job_id, seq, at, chunk) VALUES "
                  "(?, ?, ?, ?)", (job_id, seq, now, str(c.get("chunk"))[:32768]))
            n += 1
        if n:
            _cap_job_log(job_id)
        if got[0]["state"] == "assigned":
            _exec("UPDATE jobs SET state = 'running' WHERE id = ?", (job_id,))
        # The word the row shows, when the agent sent one with this post.
        if step is not None:
            _exec("UPDATE jobs SET step = ? WHERE id = ?", (str(step)[:60], job_id))
    if (n or step is not None) and not _quiet(job_id):
        _jbump()
        if step is not None:
            _jsrev[0] += 1
    # ...and anything waiting to go DOWN to the job. The agent posts output
    # every half second, so this reply is the only channel the controller has
    # toward a running job: `cancel` has ridden it since the start, and a
    # sign-in's code rides it the same way. Popped, not left: a code is
    # delivered once, and a retried post must not type it twice.
    return {"ok": True, "stored": n, "cancel": bool(got[0]["cancel"]),
            **({"input": _job_input.pop(job_id)} if job_id in _job_input else {})}


# {job id: text waiting to be typed into that job}. In memory, like the
# presence register: a code is good for a minute and a controller restart is
# a sign-in the operator starts again, so there is nothing here worth a row.
_job_input = {}


def job_input(job_id, text):
    """Queue one line for a running job's pty. It leaves on the job's next
    log post, which is at most half a second away."""
    j = job(job_id)
    if not j:
        return {"error": "no such job"}
    if j["state"] in JOB_END:
        return {"error": f"that job is {j['state']}"}
    _job_input[job_id] = str(text)[:4096]
    return {"ok": True}


def job_result(node_id, job_id, state, exit_code=None, error="", outputs=None):
    """Terminal. Idempotent by design: the agent retries until it is
    acknowledged, so the second arrival of the same result is a no-op with
    the same answer, not a second audit row."""
    got = _rows("SELECT node, state, type, project, error FROM jobs WHERE id = ?", (job_id,))
    if not got or got[0]["node"] != node_id:
        return {"error": "not this node's job"}
    # A row this side failed as lost while the agent kept the job (a
    # controller restart, a network gap longer than the grace window) takes
    # the job's real end late rather than dropping it, and says so.
    late = (got[0]["state"] == "failed"
            and str(got[0].get("error") or "").startswith(("node lost", "lost:")))
    if got[0]["state"] in JOB_END and not late:
        return {"ok": True, "already": True}
    if state not in JOB_END:
        return {"error": "a result is succeeded, failed or canceled"}
    # Whether this is a quiet probe, decided BEFORE the state moves. The
    # waiter in run_wait polls for the end, and on seeing it forgets the job,
    # which takes it off the probe list; asked after the housekeeping below,
    # the question found it gone and bumped the revisions. The Docker tab
    # refetches on one of them and its read is a probe, so every read bumped
    # the next: a refresh every second or two for as long as the tab was
    # open (measured on the controller,
    # one bump per read).
    quiet = _quiet(job_id)
    code = None
    with contextlib.suppress(TypeError, ValueError):
        code = int(exit_code) if exit_code is not None else None
    # Guarded on the state, so a retry that overlaps the first arrival is the
    # no-op the docstring promises rather than a second audit row and a
    # second run of the hooks (the review of 26 Sep).
    err = str(error or "")[:500]
    # An update refused as busy on a node this side saw go quiet: what the
    # agent holds is jobs this side has finished or dropped, named from its
    # last hello, so the row says which rather than "exit 75".
    # Otherwise the row says what the node was busy with, in this side's
    # words (a toolchain job for web), and that nothing retries it.
    if got[0]["type"] == "self-update" and code == 75:
        held = ((node(node_id) or {}).get("agent") or {}).get("held") or []
        doing = [f"{r['type']} job" + (f" for {r['project']}" if r["project"] and r["project"] != "-" else "")
                 for r in _rows("SELECT type, project FROM jobs WHERE node = ? AND id != ? "
                                "AND state = 'running' ORDER BY started", (node_id, job_id))]
        if held:
            err = (f"the agent says other jobs are running ({', '.join(held)}), which this controller "
                   "has as finished; they leave when the agent next posts their end; press Update agent again")
        elif doing:
            err = f"busy with {', '.join(doing[:4])}{' and more' if len(doing) > 4 else ''}: {_update_again(node_id)}"
        elif not err.startswith("busy"):
            err = f"the agent says other jobs are running: {_update_again(node_id)}"
        else:
            err = err.replace("not retried; press Update agent again when they finish", _update_again(node_id))
        err = err[:500]
    if state == "canceled":
        err = _stopped_by(job_id, err)
    if late:
        err = ("reported late, after this side called the node lost" + (": " + err if err else ""))[:500]
    cur = _exec("UPDATE jobs SET state = ?, exit_code = ?, ended = ?, step = '', "
                "error = ? WHERE id = ? AND (state NOT IN ('succeeded', 'failed', 'canceled') "
                "OR (state = 'failed' AND (error LIKE 'node lost%' OR error LIKE 'lost:%')))",
                (state, code, int(time.time()), err, job_id))
    if cur.rowcount == 0:
        return {"ok": True, "already": True}
    # What the job left behind: the artifacts it uploaded and, for a failed
    # one, the workspace the node kept for inspection (docs/nodes.md §6).
    if isinstance(outputs, list):
        keep = [o for o in outputs[:64] if isinstance(o, dict)]
        _exec("UPDATE jobs SET outputs = ? WHERE id = ?", (json.dumps(keep), job_id))
    audit(f"node:{node_id}", "job-result", job_id, {"state": state, "exit": code})
    forget_secrets(job_id)
    # Swept here rather than on a timer: a job ending is exactly when a
    # project gains a log, so it is when one of its old ones can go, and the
    # work is bounded by that project's own history.
    # Housekeeping never loses a result: whatever goes wrong in the sweep, the
    # job that just finished is already recorded above.
    # Not after a quiet probe: its record is dropped once its answer is read,
    # it has no project, and a sweep with none swept every project's history
    # on each Docker read, which is most of what ends.
    try:
        if not quiet:
            with timing.timed("result:sweep"):
                prune_job_logs(got[0]["project"] if "project" in got[0].keys() else None)
    except sqlite3.Error as e:
        print(f"dashboard: nodes: job log sweep after {job_id} skipped: {e}",
              file=sys.stderr, flush=True)
    # An uninstall that ran retires the node: the agent is gone with it, so
    # the row leaves every list now rather than after a stale timeout. The
    # agent reports its own uninstall as done from its stop handler.
    if got[0]["type"] == "system" and state == "succeeded":
        spec = (job(job_id, with_log=False) or {}).get("spec") or {}
        if spec.get("apply") == "uninstall":
            node_state(f"node:{node_id}", node_id, "retired")
    # A lockdown that ran, or failed, retires the node either way.
    if got[0]["type"] == "system" and state in ("succeeded", "failed"):
        spec = (job(job_id, with_log=False) or {}).get("spec") or {}
        if spec.get("apply") == "lockdown":
            node_state(f"node:{node_id}", node_id, "retired")
        # Disks adopted or a share served change what the Storage page
        # shows, which the agent otherwise walks at the next hour: measured
        # now, so the page does not say 'not mounted' of a disk just mounted
        # (the VM walk of 2 Nov).
        if state == "succeeded" and spec.get("apply") in ("storage-adopt", "storage-share"):
            try:
                node_storage_measure(f"node:{node_id}", node_id)
            except Exception as e:  # noqa: BLE001 (a measure is a courtesy, never the job's verdict)
                print(f"dashboard: nodes: measure after {job_id} skipped: {e}", file=sys.stderr, flush=True)
    # An update that installed its file is the agent this node runs from now:
    # recorded here, since the hello that says so waits on the new agent's
    # census (a minute on one node), and meanwhile the node still read as
    # behind, so a second update went out, was refused as busy behind the
    # first, and the bell asked for a press nothing needed (19 Oct).
    if got[0]["type"] == "self-update" and state == "succeeded":
        spec = (job(job_id, with_log=False) or {}).get("spec") or {}
        if spec.get("digest"):
            # ...with when it was built, as the hello would write it: the
            # hello that follows finds the digest already here, so the date
            # an older agent left would stand under every agent after it.
            # ...and since when it runs it, which the hello would write too
            # and for the same reason does not: the time an older agent left
            # stood under the new one, so under one node first the node that
            # went first read as having run it its ten minutes already and the
            # rest were sent it seconds later.
            digest = str(spec["digest"])[:80]
            ag = dict((_node(node_id) or {}).get("agent") or {})
            agent_built(ag, digest, agent_file()["digest"], os.environ.get("AERIE_IMAGE_BUILT", ""))
            _exec("UPDATE nodes SET agent = json_set(json_remove(agent, '$.built', '$.since'), '$.digest', ?, '$.version', ?) "
                  "WHERE id = ?", (digest, str(spec.get("version") or "")[:40], node_id))
            for k in ("built", "since"):
                if ag.get(k):
                    _exec(f"UPDATE nodes SET agent = json_set(agent, '$.{k}', ?) WHERE id = ?", (ag[k], node_id))
            _bump()
    # The module that queued this kind of job gets to finish it. A compose
    # action run by the agent still has records to write here (what was
    # built, from which commit, on which daemon), and this is where they
    # land, once, whichever runner served it.
    ended = job(job_id, with_log=False)
    fn = _done_fn(ended)
    if fn:
        try:
            # A hook may also REWORD the failure. All a node can honestly say
            # is "exit 1" (it ran an argv somebody else composed), while the
            # module that wrote the plan knows the step was "starting" and
            # what that means. The row used to carry that sentence because
            # the controller ran compose itself; this is how it keeps it now
            # the node does (roadmap #24).
            with timing.timed(f"result:hook:{got[0]['type']}"):
                better = fn(ended, state)
            if state != "succeeded" and isinstance(better, str) and better.strip():
                _exec("UPDATE jobs SET error = ? WHERE id = ?",
                      (better.strip()[:500], job_id))
        except Exception as e:                   # noqa: BLE001 (another module's hook must not lose a result already recorded)
            print(f"dashboard: nodes: {got[0]['type']} hook after {job_id} failed: "
                  f"{type(e).__name__}: {e}", file=sys.stderr, flush=True)
    if not quiet:
        _jstate_bump()
    _notify()      # the slot is free: a held poll may take the next
    return {"ok": True}


def job_release(job_id, spec):
    """A queued job that was holding for its plan (spec["hold"], which
    job_next skips) gets the plan and joins the queue. False when the job
    is no longer queued: canceled meanwhile, and the plan is dropped."""
    if not _rows("SELECT 1 FROM jobs WHERE id = ? AND state = 'queued'", (job_id,)):
        return False
    _exec("UPDATE jobs SET spec = ? WHERE id = ?",
          (json.dumps(spec if isinstance(spec, dict) else {}), job_id))
    if not _quiet(job_id):
        _jstate_bump()
    _notify()
    return True


def job_refuse(job_id, why):
    """A queued job its preparation refused: failed with the reason, where
    the row and the Jobs page show the words. Nothing ran, so no
    completion hook is owed."""
    _exec("UPDATE jobs SET state = 'failed', ended = ?, error = ? WHERE id = ? "
          "AND state = 'queued'", (int(time.time()), str(why)[:500], job_id))
    if not _quiet(job_id):
        _jstate_bump()
    _notify()


def _canceler(principal):
    """The account a Cancel came from, by name, or "" when no person pressed
    it (a waiter giving up, the sign-in flow): a job's end says who stopped
    it rather than "the operator" whoever pressed."""
    p = str(principal or "")
    return p[len("user:"):] if p.startswith("user:") else ""


def _stopped_by(job_id, err):
    """A canceled job's reason with the account that pressed Cancel in it,
    read from the audit row job_cancel wrote; the runner's own words ("stopped",
    the agent's "stopped by the operator") are only that it was stopped."""
    if err not in ("", "stopped", "stopped by the operator"):
        return err
    got = _rows("SELECT principal FROM audit WHERE action = 'job-cancel' AND target = ? "
                "ORDER BY at DESC LIMIT 1", (job_id,))
    who = _canceler(got[0]["principal"]) if got else ""
    return f"stopped by {who}" if who else (err or "stopped")


def job_cancel(principal, job_id):
    """Stop a job. Queued: it simply ends, canceled. Assigned or running:
    the flag is set and the runner is woken (the agent hears it on its
    next log post or held poll, the controller's own runner reads it and
    kills the process group), and the row stays running until the runner
    reports the end, because that is when it actually ended."""
    got = _rows("SELECT state, cancel FROM jobs WHERE id = ?", (job_id,))
    if not got:
        return {"error": "no such job"}
    if got[0]["state"] in JOB_END:
        return {"ok": True, "already": True}
    # Guarded on the state, since a node can claim the job between the read
    # above and this write: the queued row is ended only if it is still
    # queued, and one that was claimed meanwhile gets the flag instead, so
    # the agent hears the cancel rather than running a job the row calls
    # canceled (the review of 26 Sep).
    if got[0]["state"] == "queued":
        who = _canceler(principal)
        cur = _exec("UPDATE jobs SET state = 'canceled', ended = ?, error = ? "
                    "WHERE id = ? AND state = 'queued'",
                    (int(time.time()), f"canceled by {who} before it started" if who
                     else "canceled before it started", job_id))
        if cur.rowcount == 0:
            _exec("UPDATE jobs SET cancel = 1 WHERE id = ?", (job_id,))
        else:
            forget_secrets(job_id)
    elif not got[0]["cancel"]:
        _exec("UPDATE jobs SET cancel = 1 WHERE id = ?", (job_id,))
    if not _quiet(job_id):
        audit(principal, "job-cancel", job_id, {})
        _jstate_bump()
    _notify()
    return {"ok": True}


def jobs_for(node_id=None, n=50, project=None, type=None, active=False):
    q, args = "SELECT * FROM jobs", []
    # Never a probe: they are dropped once read, and one mid-flight is not
    # a row anybody queued.
    where = ["spec NOT LIKE '%\"probe\": true%'"]
    if node_id:
        where.append("node = ?"), args.append(node_id)
    if project:
        where.append("project = ?"), args.append(project)
    if type:
        where.append("type = ?"), args.append(type)
    if active:
        where.append("state IN ('queued', 'assigned', 'running')")
    if where:
        q += " WHERE " + " AND ".join(where)
    # rowid breaks the tie: ids are random, and two jobs queued in the same
    # second used to come back in either order: the row then showed an
    # older job as the latest, or none at all.
    q += " ORDER BY queued DESC, rowid DESC LIMIT ?"
    return [_job_out(r) for r in _rows(q, (*args, int(n)))]


# How long past liveness a job's node may be silent before the job is lost:
# LIVE_S already allows three missed polls, and a job mid-build does not
# need the row hedging for another few minutes on top.
LOST_S = LIVE_S + 30


# When this controller process started: a node's last_seen is from before
# a restart, so a restart longer than the grace window read as every agent
# gone at the first tick, and failed every running job on every node as
# "node lost" while the agents were fine (the review of 26 Sep).
_BOOT = int(time.time())


def jobs_lost():
    """Fail every job assigned to an agent that has gone quiet: "node lost"
    after a grace window (docs/nodes.md §10). The agent is the durable side:
    if it comes back with the job still running it reports late, and the
    row is already terminal, so the late result is dropped as `already`.
    That loses a result in the rarest case and never a row in the common
    one, which is the right way round."""
    now = int(time.time())
    n = 0
    for j in _rows("SELECT j.id, j.node FROM jobs j JOIN nodes k ON k.id = "
                   "j.node WHERE j.state IN ('assigned', 'running') AND "
                   "k.kind = 'agent'"):
        nd = node(j["node"])
        seen = max((nd.get("agent") or {}).get("last_seen") or 0, _BOOT)
        if now - seen > LOST_S:
            # Guarded on the state: a result that landed since the read
            # above is the job's end, and is neither written over nor
            # followed by a second run of its hook.
            cur = _exec("UPDATE jobs SET state = 'failed', ended = ?, step = '', "
                        "error = 'node lost: the agent stopped answering' WHERE "
                        "id = ? AND state IN ('assigned', 'running')", (now, j["id"]))
            if cur.rowcount == 0:
                continue
            audit("system", "job-lost", j["id"], {"node": j["node"]})
            _lost_done(j["id"])
            n += 1
    if n:
        _jstate_bump()
    return n


def _lost_done(jid):
    """The module that queued a job hears that it was lost, as it hears a
    result: a compose rebuild failed as lost left the Docker row saying
    building, since only job_result ran the hook."""
    j = job(jid, with_log=False)
    fn = _done_fn(j)
    if not fn or not j:
        return
    try:
        fn(j, "failed")
    except Exception as e:                                                # noqa: BLE001
        print(f"[dashboard] {jid}: the done hook failed after the job was lost: {type(e).__name__}: {e}", flush=True)


# How long a job just handed out is left out of a hello's reconcile. It is
# `assigned` from the moment the poll's answer is written, and the agent
# holds it only once that answer has arrived; a hello said in between (an
# agent says one from a job's thread too, as a setting's job ends) lists
# what the agent held before, and the job was failed as lost though the
# agent then ran it. Whether it is `running` by the time that hello is
# read makes no difference: a slow hello is read after the job's first
# line came in. One the agent never took is _requeue_unclaimed's, and one
# whose agent did restart in those seconds is lost at its next hello.
HANDED_S = 10


def jobs_reconcile(node_id, running):
    """At hello: the jobs this side has as running on the node that the
    node does not: an agent that restarted, whose children died with it.
    Not one handed out in the last HANDED_S: its answer may be on its way."""
    young = int(time.time()) - HANDED_S
    have = {r["id"] for r in _rows(
        "SELECT id, state, started FROM jobs WHERE node = ? AND state IN ('assigned', "
        "'running')", (node_id,))
        if (r["started"] or 0) <= young}
    gone = have - set(running)
    lost = 0
    for jid in gone:
        # A compose job on an agent node is the controller's, and the agent
        # never had it: only what the agent RUNS is reconciled against it.
        j = job(jid, with_log=False)
        if not j or runner_of(j["type"], "agent") != "node":
            continue
        # Guarded on the state, as jobs_lost's: one that ended since the
        # read above keeps its end.
        cur = _exec("UPDATE jobs SET state = 'failed', ended = ?, step = '', error "
                    "= 'lost: the agent restarted without it' WHERE id = ? "
                    "AND state IN ('assigned', 'running')", (int(time.time()), jid))
        if cur.rowcount == 0:
            continue
        lost += 1
        audit("system", "job-lost", jid, {"node": node_id, "why": "restart"})
        _lost_done(jid)
    if lost:
        _jstate_bump()


def jobs_held(node_id, running):
    """The jobs the agent says it is running that this side has as finished
    or has no row for at all: the other half of jobs_reconcile. Each keeps
    the agent's count up, and an agent update is refused while any is held,
    so the refusal names them from here."""
    live = {r["id"] for r in _rows("SELECT id FROM jobs WHERE node = ? AND state IN "
                                   "('queued', 'assigned', 'running')", (node_id,))}
    return [j for j in running if j not in live][:20]


def jobs_restart_sweep():
    """At start: a job the controller itself was running when the process
    died is failed as lost: the subprocess died with it, and a row still
    saying running would say it forever. An agent's own jobs are left to
    the agent's hello, which reconciles against what it actually has."""
    now = int(time.time())
    n = 0
    for j in _rows("SELECT j.id, j.type, k.kind FROM jobs j LEFT JOIN nodes "
                   "k ON k.id = j.node WHERE j.state IN ('assigned', 'running')"):
        if runner_of(j["type"], j["kind"] or "local") != "controller":
            continue
        _exec("UPDATE jobs SET state = 'failed', ended = ?, step = '', error "
              "= 'lost: AerieOS restarted while it was running' WHERE "
              "id = ?", (now, j["id"]))
        audit("system", "job-lost", j["id"], {"why": "controller restart"})
        n += 1
    if n:
        _jstate_bump()
    return n


def job_counts():
    """Jobs by state, nodes by state and liveness: the numbers /healthz
    and /metrics are made of."""
    out = {"jobs": {s: 0 for s in JOB_ACTIVE + JOB_END}, "nodes": {}}
    for r in _rows("SELECT state, COUNT(*) AS n FROM jobs GROUP BY state"):
        out["jobs"][r["state"]] = r["n"]
    for n in node_list():
        k = n["state"] + ("/live" if n.get("live") else "")
        out["nodes"][k] = out["nodes"].get(k, 0) + 1
    return out


# ---------------------------------------------------------------------------
# the agent file: served to nodes, and the digest hello compares against

# The agent's sources, beside the dashboard; a test world's own copy where
# the harness names one (AERIE_AGENT_DIR), so a suite that makes its controller
# ship a newer agent changes only its own world's, not the copy every worker
# of a whole run serves from. A controller's seam, read
# only in the source tree (seams.get): the agent every node runs as root is
# never another folder an install's environment names.
AGENT_DIR = Path(seams.get("AERIE_AGENT_DIR") or HERE.parent / "agent")
AGENT_VERSION_PY = AGENT_DIR / "aerieos_agent" / "__init__.py"
_agent_cache = {}


# How often the agent's sources are looked at for a change (agent_file).
AGENT_LOOK_S = 2.0


def _agent_bundle():
    """aerieos_agent/bundle.py, loaded by path: it makes the zip a node
    runs, and the agent itself makes the same one to know its own digest."""
    if "bundle" not in _agent_cache:
        spec = importlib.util.spec_from_file_location("bb_agent_bundle", AGENT_DIR / "aerieos_agent" / "bundle.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _agent_cache["bundle"] = mod
    return _agent_cache["bundle"]


def agent_file():
    """The agent this controller ships: bytes, sha256, version string. The
    agent is a package now, shipped as one zip (bundle.py) that a node runs
    as it ran the single file. Built once per change of its sources, so the
    digest hello answers with is the sources on disk right now, which is
    what makes 'is my agent current' a byte comparison on the node rather
    than a version number anyone typed. Its sources are looked at every
    AGENT_LOOK_S at most: each status read and each node's
    hello asked, and each look stats every file of the package."""
    now = time.monotonic()
    if _agent_cache.get("digest") and now - _agent_cache.get("looked", 0) < AGENT_LOOK_S:
        return {k: v for k, v in _agent_cache.items() if k not in ("bundle", "looked")}
    try:
        b = _agent_bundle()
        mtime = b.newest(str(AGENT_DIR))
    except (OSError, ImportError, SyntaxError, ValueError):
        return {"body": b"", "digest": "", "version": ""}
    _agent_cache["looked"] = now
    if _agent_cache.get("mtime") != mtime:
        try:
            body = b.build(str(AGENT_DIR))
            init = AGENT_VERSION_PY.read_bytes()
        except OSError:
            return {"body": b"", "digest": "", "version": ""}
        m = re.search(rb'^AGENT_VERSION\s*=\s*"([^"]+)"', init, re.MULTILINE)
        digest = "sha256:" + hashlib.sha256(body).hexdigest()
        was = _agent_cache.get("digest")
        if was and was != digest:
            # The sources moved under a running controller (a tree edited
            # under aerie dashboard dev, a harness copy written mid-run):
            # every node enrolled on the old digest is held from here on, so
            # the file that moved is named, once, where the log is read.
            newest = max(b.sources(str(AGENT_DIR)), key=lambda t: os.stat(t[1]).st_mtime)[1]
            print(f"[nodes] the agent's sources changed on disk: {was[:19]}… is now {digest[:19]}… "
                  f"(newest {newest}, {time.strftime('%H:%M:%S', time.localtime(mtime))})",
                  file=sys.stderr, flush=True)
        _agent_cache.update({
            "mtime": mtime, "body": body, "digest": digest,
            "version": m.group(1).decode() if m else "?"})
    return {k: v for k, v in _agent_cache.items() if k not in ("bundle", "looked")}


# ---------------------------------------------------------------------------
# the Nodes tab's verbs, one call from the dashboard's /api/v1/nodes

# What the verbs compose with, handed over by server.py (configure_verbs),
# which configures each of them in its own order. Not imported: bb loads
# this file by path with none of them beside it.
vmtemplate = None        # what a new sandbox VM is made from
forges = None            # the git hosts' catalog, for a runner's forge
devapp = None            # a node's daemon, for the path check and the test
runner_store = None      # runners.py: each runner's token, root-only
workspace = None         # a project's tree snapshotted, a file in its dist/
project_prefs = None     # a project -> its settings (its node and node set)
may_push = None          # a project -> whether it was cloned with push rights
no_node_advice = None    # a project with no node -> what it can still do
turns_of = None          # a node row -> its sessions' turns: working, waiting, the limit
working_on = None        # a node id -> how many of its sessions are mid-turn
_VERB_PARTS = ("vmtemplate", "forges", "devapp", "runner_store",
               "workspace", "project_prefs", "may_push", "no_node_advice", "turns_of", "working_on", "project_names")
project_names = list   # the projects the controller knows, by name (prefs.all_projects)


def configure_verbs(**parts):
    """Join what verb() composes with. Only those names: a misspelt one
    would otherwise overwrite something of this module's own."""
    unknown = set(parts) - set(_VERB_PARTS)
    if unknown:
        raise TypeError(f"configure_verbs: nothing called {', '.join(sorted(unknown))}")
    globals().update(parts)


def agent_test(principal, n):
    """Test on an agent node: an exec job, waited for. The channel is
    the thing being tested, so the proof is a round trip through it
    (queued here, picked up by the next poll, run there, logged back),
    and a node that is not dialing in says so rather than timing out."""
    if not n.get("live"):
        return {"on": False, "why": ("waiting for enrollment"
                                     if n["state"] == "pending"
                                     else f"{n['name']} is not answering")}
    r = job_add(principal, {"node": n["id"]}, "exec",
                      {"argv": ["uname", "-srm"], "timeout": 20})
    if r.get("error"):
        return {"on": False, "why": r["error"]}
    # Fifteen seconds in all, with no grace on top: the page is waiting.
    j = _await_job(r["job"], 15, grace=0)
    if j:
        out = (j.get("log") or "").strip()
        db.audit(principal, "node-test", n["id"],
                 {"on": j["state"] == "succeeded"})
        got = {"on": j["state"] == "succeeded",
               "why": out or f"{j['state']} (exit {j['exit_code']})"}
        if got["on"]:
            # ...and whether it would take what this controller ships,
            # which the round trip says nothing of
            # (does Test test the signing key).
            ok, said = build_taken(n)
            got["trust"] = {"ok": ok, "said": said}
        return got
    return {"on": False, "why": "the agent took the job but did not "
                                "report back within 15s"}


def verb(principal, req):
    """One of the Nodes page's verbs, asked by an administrator: server.py
    holds that gate and this says what the verb means. The answer is
    (payload, status), a {ok} or {error} with 400 on the error unless the
    verb names its own status."""
    act = field(req, "action")
    nid = field(req, "id")
    # One closure per verb, in the table below; each answers with {ok} or
    # {error}, or with (payload, status) when its status is its own.

    def vm_xml():
        # What a new sandbox VM is made from, for whichever hypervisor is
        # picked. No node exists yet and nothing is written: a render of
        # a shipped machine with an identity of its own, which the
        # operator pastes into their manager or runs on its host.
        return vmtemplate.render(
            name=field(req, "name"), cores=req.get("cores"),
            memory_gb=req.get("memory_gb"), iso=field(req, "iso"),
            uid=field(req, "uuid"), hw=field(req, "mac"),
            hv=field(req, "hv"), disk_gb=req.get("disk_gb"),
            vmid=req.get("vmid")) | {"catalog": vmtemplate.catalog()}, 200

    def add():
        return node_add(principal, field(req, "name"),
                        field(req, "addr"),
                        req.get("capabilities"),
                        field(req, "pool") or "default")

    def update():
        return node_update(principal, nid, req.get("fields") or {})

    def uninstall():
        return node_uninstall(principal, nid, {k: req.get(k) is True for k in ("stores", "configured", "doors")})

    def state():
        return node_state(principal, nid,
                          {"drain": "draining", "online": "online",
                           "retire": "retired", "disable": "draining", "enable": "online"}[act])

    def lock():
        # System changes locked to the node's own console: Apply
        # storage, Apply network and a root command refused while on.
        return node_lock(principal, nid, act == "lock")

    def enroll():
        if req.get("script"):
            return enroll_script(principal, req)
        # Just a token for a node already here: the row's id rides
        # as `node`, as the script's does, so the mint lands on the row
        # rather than seeing its name as taken.
        m = enroll_mint(principal, field(req, "name"),
                        req.get("capabilities"),
                        field(req, "user") or "bb", host_only=req.get("host_only") is True,
                        nginx=req.get("nginx") is True, existing=field(req, "node") or None)
        # ...with what the commands the page then shows carry beside it.
        return m if m.get("error") else m | {"pins": enroll_pins(field(req, "controller"))}

    def power():
        return node_power(principal, nid, "poweroff" if act == "poweroff-force" else act, force=act == "poweroff-force")

    def power_now():
        return node_power_now(principal, nid)

    def gpu_display():
        # The emulator on the card, on or off: each a system job.
        if req.get("on") is False:
            return node_gpu_display_off(principal, nid)
        return node_gpu_display(principal, nid)

    def gpu_compute():
        return node_gpu_compute(principal, nid, req.get("on") is True)

    def config():
        # The configuration plane (docs/nodes.md §12): what the operator
        # wants the node to mount and be addressed as. Stored here,
        # applied by the next action as a system job the agent runs.
        return node_config_set(principal, nid, req.get("config"))

    def turns():
        # How many Claude sessions on the node may work at once; 0 for
        # no limit. An administrator's, like the rest of this handler.
        return node_turn_limit(principal, nid, req.get("limit"))

    def test_workers():
        # How many workers a test run on the node may use; 0 for
        # its cores. An administrator's, like the rest.
        return node_test_workers(principal, nid, req.get("workers"))


    def ports_local():
        # Whether published ports on the node bind to 127.0.0.1 by default.
        # An administrator's, like the rest.
        return node_ports_local(principal, nid, req.get("on") is True)

    def root_asks():
        # Whether a session on the node may ask for a root command at
        # all. An administrator's, like the rest.
        return node_root_asks(principal, nid, req.get("on") is True)

    def apply():
        return node_apply(principal, nid, field(req, "what"))

    def host_on():
        # Hosting only: containers and nothing of a project or a session.
        # An administrator's, like the rest.
        return node_update(principal, nid, {"host_only": True})

    def host_off():
        return node_update(principal, nid, {"host_only": False})

    def to_sync():
        # Back onto its synced copy from off. An administrator's,
        # like the rest.
        return node_to_sync(principal, nid)

    def sync_stop():
        # ...and off it again: stop, then clean up.
        return node_sync_stop(principal, nid)

    def sync_resume():
        return node_sync_resume(principal, nid)

    def sync_clean():
        return node_sync_clean(principal, nid)

    def runner():
        # One of the node's runners (phase 7, one per git host): a system
        # job, minting from the token stored for that runner. The URL is
        # the record's, written when the token was, so the token and the
        # address it was made for cannot come apart.
        slot = re.sub(r"[^a-z0-9.-]", "", field(req, "slot"))[:60]
        return node_runner(principal, nid, slot, bool(req.get("want", True)),
                           req.get("labels"),
                           token=slot in runner_store.tokens().get(nid, set()),
                           pins=runner_store.pins())

    def runner_token():
        # The node's runner token: forge and URL onto the record, the
        # token itself into the root-only store through the helper.
        # Not forges.parse: that wants owner/repo, and a runner's address
        # is as often an organization, one segment deep.
        url = field(req, "url").strip()
        # http as well as https: a Gitea on the LAN, the docker-compose
        # shape, serves plain http, and the enrollment already makes the
        # same trade with a note. GitHub is https whatever is typed.
        at = re.fullmatch(r"https?://([A-Za-z0-9.-]+(?::[0-9]{1,5})?)/[A-Za-z0-9._/-]+", url)
        if not at:
            return {"error": "the URL is the https address of the repository or "
                             "organization the runner registers with (http is "
                             "accepted for a forge on your own network)"}
        if not node(nid):
            return {"error": "no such node"}
        # The forge from the picker when it says, else from the host:
        # a private Gitea nobody has linked a project to yet is
        # "another git host" to the catalog, and the picker is how
        # the operator says otherwise.
        forge = field(req, "forge")
        if forge not in ("github", "gitea"):
            forge = forges.forge_of(at.group(1)).get("kind") or "git"
        slot = runner_slot(url)
        r = runner_store.store(nid, slot, url, forge, str(req.get("token") or "").strip())
        if not r.get("error"):
            r = node_runner_url(principal, nid, slot, url, forge,
                                req.get("labels") if isinstance(req.get("labels"), list) else None)
            r["slot"] = slot
        return r

    def runner_forget():
        slot = re.sub(r"[^a-z0-9.-]", "", field(req, "slot"))[:60]
        r = runner_store.forget(nid, slot)
        if not r.get("error"):
            r = node_runner_forget(principal, nid, slot)
        return r

    def paths():
        # What this container's paths are called on the node's machine
        # (docs/nodes.md §11): the mapping that was DOCKER_HOST_PATHS.
        return node_paths_set(principal, nid, field(req, "paths"))

    def path_state():
        # What is at each path on the node before a store or a mount is
        # pointed there: the page asks before it saves, so the
        # question it asks is about what is really there.
        return node_path_state(principal, nid, req.get("paths"))

    def update_agent():
        return node_update_agent(principal, nid)


    def cache_clear():
        # Drop a node's build caches, one project's or all (docs/nodes.md
        # §6): a job the agent runs, so it is logged and audited like
        # everything else that touches a node's disk.
        n = node(nid)
        if not n or n["kind"] != "agent":
            return {"error": "only an agent node keeps caches to clear"}
        return job_add(principal, {"node": nid}, "cache-clear",
                       {"project": field(req, "project")})

    def exec_():
        # The channel's one job type, from the tab or from curl: run
        # this argv on that node, as the enrolled account, and read the
        # log back from /api/v1/jobs. What the Test button sends, and
        # what a session holding the credential could: the same reach
        # a session already has over ssh to the sandbox, audited now.
        argv = [str(a) for a in (req.get("argv") or []) if str(a)][:64]
        if not argv:
            return {"error": "argv is empty"}
        spec = {"argv": argv, "timeout": 600}
        # What the job needs the node to be enrolled for. The node
        # checks it, not the row (door 7), and this is how that is exercised.
        need = [str(c) for c in (req.get("requires") or []) if str(c)][:8]
        if need:
            spec["requires"] = need
        # Placed on the node named, or (with `select` and no id) on
        # whichever node fits the selector when one asks (phase 4).
        place = ({"select": req["select"]} if not nid
                 and isinstance(req.get("select"), dict) else {"node": nid})
        return job_add(principal, place, "exec", spec, field(req, "project"))

    def test():
        n = node(nid)
        if not n:
            return {"error": "no such node"}
        if n["kind"] == "local":
            return {"on": False, "why": "the local node runs no daemon"}
        if n["kind"] == "agent":
            return agent_test(principal, n)
        # The same verdict the Docker manager gates on, asked of THIS
        # node's daemon right now: drop the memo, probe, answer. The
        # sandbox-stamp check rides along, because a node that answers
        # docker but is not a sandbox is the case worth a button.
        devapp.forget_available()
        with devapp.on_node(nid):
            got = devapp.available_cached()
        db.audit(principal, "node-test", nid, {"on": got.get("on")})
        return {"on": bool(got.get("on")), "why": got.get("why") or ""}

    verbs = {"vm-xml": vm_xml, "add": add, "update": update, "uninstall": uninstall,
             "drain": state, "online": state, "retire": state,
             "lock": lock, "unlock": lock, "enroll": enroll,
             "reboot": power, "poweroff": power, "poweroff-force": power, "power-now": power_now, "gpu-display": gpu_display,
             "gpu-compute": gpu_compute,
             "config": config, "turns": turns,
             "test-workers": test_workers, "ports-local": ports_local,
             "room": lambda: node_room(principal, nid, req),
             "agent-updates": lambda: node_agent_updates(principal, nid, req.get("way")),
             "root-asks": root_asks, "apply": apply, "to-sync": to_sync, "sync-stop": sync_stop,
             "host-only": host_on, "host-off": host_off,
             "door": lambda: node_door(principal, nid, req.get("on")),
             "lockdown": lambda: node_lockdown(principal, nid),
             "feature": lambda: node_feature(principal, nid, field(req, "feature"), field(req, "op")),
             "controller-update": lambda: node_controller_update(principal, nid, field(req, "release")),
             "os-update": lambda: node_os_update(principal, nid, field(req, "release"), field(req, "from")),
             "system-pool": lambda: node_system_pool(principal, nid, field(req, "path"), aside=req.get("aside") is True),
             "os-kept": lambda: node_os_kept(principal, nid, field(req, "verb"), field(req, "version")),
             "projects-folder": lambda: node_projects_folder(principal, nid, field(req, "path"), req.get("release") is True),
             "machine": lambda: node_machine(principal, nid, field(req, "hostname"), field(req, "timezone"), req.get("spindown")),
             "storage-share": lambda: node_storage_share(principal, nid, req),
             "storage-pool": lambda: node_storage_pool(principal, nid, req),
             "storage-snapshot": lambda: node_storage_snapshot(principal, nid, req),
             "storage-array": lambda: node_storage_array(principal, nid, req),
             "storage-adopt": lambda: node_storage_adopt(principal, nid, req),
             "console": lambda: node_console(principal, nid, req.get("password"), req.get("clear") is True),
             "storage-backup": lambda: node_storage_backup(principal, nid, field(req, "name")),
             "storage-key": lambda: node_storage_key(principal, nid, req),
             "host-update": lambda: node_host_update(principal, nid, req.get("reboot") is True),
             "vm-lan": lambda: node_vm_lan(principal, nid, req.get("on") is True),
             "discard": lambda: node_discard(principal, nid),
             "disable": state, "enable": state,
             "storage": lambda: node_storage_measure(principal, nid),
             "sync-resume": sync_resume, "sync-clean": sync_clean, "runner": runner,
             "runner-token": runner_token, "runner-forget": runner_forget,
             "paths": paths, "path-state": path_state,
             "update-agent": update_agent, "cache-clear": cache_clear,
             "exec": exec_, "test": test}
    if act not in verbs:
        return {"error": "unknown action"}, 400
    r = verbs[act]()
    return r if isinstance(r, tuple) else (r, 400 if r.get("error") else 200)

# A suite as the harness takes one (scripts/dashboard/test/run.sh), or the
# file a node's path may say; never an option, so nothing but names reaches it.
_SUITE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}")
SUITES_MAX = 30
ENGINES = ("chromium", "firefox", "webkit")


def suites_run(name, req):
    """A session's suites on its space's own test node, as the one command
    they are: the harness over the tree, with the suites and engines named.
    The session says which suites and no more; the node is the space's own
    setting and every other word of the command is written here, since a job
    runs outside the session's view and a person is asked to allow exactly
    this. {node, argv, outputs}, or {error}."""
    want = project_prefs(name).get("test_node") or ""
    n = node(want) if want else None
    if not n:
        return {"error": f"{name} has no test node: its settings name one under Build and test"}
    names, engines = req.get("suites") or [], req.get("engines") or []
    if not isinstance(names, list) or len(names) > SUITES_MAX or not all(
            isinstance(s, str) and _SUITE.fullmatch(s) for s in names):
        return {"error": f"a run on the test node takes up to {SUITES_MAX} suites by name, and --engine"}
    if not isinstance(engines, list) or not all(e in ENGINES for e in engines):
        return {"error": f"an engine is one of {', '.join(ENGINES)}"}
    try:
        workers = max(1, min(64, int(req.get("workers") or 1)))
    except (TypeError, ValueError):
        workers = 1
    cover = req.get("coverage") is True
    argv = ["env", f"AERIE_TEST_WORKERS={workers}", "AERIE_TEST_TIMING=1", *(["AERIE_COVERAGE=1"] if cover else []),
            "bash", "scripts/dashboard/test/run.sh", *[f"--engine={e}" for e in dict.fromkeys(engines)], *names]
    return {"node": n["id"], "node_name": n["name"], "argv": argv, "outputs": [".bb-map/coverage.json"] if cover else []}


def suites_allowed(name, run, who):
    """The suites a person allowed, queued as any test job is: the tree is
    snapshotted now, so what runs is the tree as it stands at their Allow."""
    got, _status = run_job(name, {"action": "run", "role": "test", "from": "session", "node": run.get("node") or "",
                                  "argv": run.get("argv") or [], "outputs": run.get("outputs") or [], "timeout": 7200}, f"user:{who}")
    return got


def run_job(name, req, principal):
    """`aerie run`, `aerie build` and `aerie test` from the controller (docs/nodes.md
    §6), once server.py has let an administrator queue one for this
    project: snapshot the project's working tree, dirty edits included, and
    queue an exec on the project's node, or on the node named; `emu` runs a
    bb verb there from the bundle instead. Outputs are globs; what matches
    comes back into dist/. The principal is the session when the request
    says so, which is a label the credential cannot prove (bug #16) but is
    worth writing down. (payload, status)."""
    argv = [str(a) for a in (req.get("argv") or []) if str(a)][:64]
    if not argv:
        return {"error": "argv is empty"}, 400
    # `emu` (docs/nodes.md phase 9): a bb verb the node runs from the
    # bundle with its own toolchain store as the SDK: no snapshot, since
    # the emulator is not the tree's; inputs come from dist/ by name and
    # what it writes comes back the same way.
    emu = field(req, "action") == "emu"
    pf = project_prefs(name)
    # The node named, else the project's primary, else the first of its
    # set that is up: a primary that is offline is a job
    # that runs elsewhere and says so, not a refusal.
    nid, fell_over = field(req, "node"), ""
    if not nid:
        nid, fell_over = first_up(pf.get("nodes") or ([pf["node"]] if pf["node"] else []))
    if not nid:
        return {"error": f"{name} has no node, so nothing can be compiled for it. "
                         + no_node_advice(name)}, 400
    n = node(nid)
    if not n:
        return {"error": f"no such node: {nid}"}, 400
    if n["kind"] != "agent":
        return {"error": f"{n['name']} runs no agent: a build node is an agent "
                         "node with a workspace of its own (docs/nodes.md §6)"}, 400
    # A node that visibly cannot run this is refused before the job is
    # queued rather than after it fails on "gradlew: not found", and the
    # two ways out are named. Only fires when the command NAMES a
    # toolchain the node's census does not report; an unknown build
    # script is left alone.
    gap = toolchain_gap(nid, argv)
    if gap:
        # How old that answer is, because the census rides hello every
        # ten minutes and a refusal can be reasoning about the node as
        # it was nine of them ago. The node has just been asked for a
        # fresh one, so the sentence says a retry may differ.
        age = census_age(nid)
        when = (f", as of what it reported {age // 60}m ago; it has been "
                "asked for a fresh answer, so a retry shortly may differ"
                if age and age > 90 else "")
        return {"error": f"{n['name']} has no {gap}{when}. Install it from the Library "
                         f"with {n['name']} picked, "
                         + ("or push and let CI build it."
                            if may_push(name)
                            else f"or give {name} push rights and let CI build it; "
                                 "it has none, so there is no fallback here.")}, 400
    outputs = [str(g)[:200] for g in (req.get("outputs") or []) if str(g)][:16]
    try:
        timeout = min(4 * 3600, max(30, int(req.get("timeout") or 3600)))
    except (TypeError, ValueError):
        timeout = 3600
    who = f"session:{name}" if field(req, "from") == "session" else principal
    if emu:
        files, sizes = [], {}
        for f in (req.get("files") or [])[:8]:
            p = workspace.file_path(name, str(f))
            if p is None:
                return {"error": f"{f} is not a file in {name}'s dist/"}, 400
            files.append(str(f))
            # So the node can tell its own copy from a new build without
            # fetching it again (docs/nodes.md §6, the artifacts store).
            sizes[str(f)] = p.stat().st_size
        spec = {"bb": argv, "files": files, "sizes": sizes, "timeout": timeout,
                "outputs": outputs, "project": name}
        r = job_add(who, {"node": nid}, "exec", spec, name)
        if r.get("error"):
            return r, 400
        return r | {"node": nid}, 200
    # A build or a test held to the node's room: it writes its
    # outputs and caches to the data store, and one started under the floor
    # fills the disk partway. aerie run is left alone: it is how room is made.
    floor = room_floor_for(nid)
    if floor and field(req, "role") in ("build", "test"):
        took = last_took(name).get("workspace") or 0
        why = room_short(nid, floor, roles=("data", "cache", "root"), need_mb=took >> 20)
        if why:
            return {"error": why}, 400
    snap = workspace.snapshot(name)
    if snap.get("error"):
        return snap, 400
    spec = {"argv": argv, "timeout": timeout, "outputs": outputs, "project": name}
    # A test run sits below the node's other work: the emulator, a docker
    # build and a session's own work keep the CPU when they want it.
    # The agent puts nice in front of the command.
    if field(req, "role") == "test":
        spec["nice"] = 10
    if fell_over:
        spec["fell_over"] = fell_over      # the primary it stood in for
    r = job_add(who, {"node": nid}, "exec", spec, name,
                source={"digest": snap["digest"], "project": name,
                        "files": snap["files"], "bytes": snap["bytes"]})
    if r.get("error"):
        return r, 400
    return r | {"node": nid, "snapshot": snap["digest"], "files": snap["files"]}, 200


# The project a job belongs to when it is not the one it names: a container
# written for a project (aerie container add --for) carries the container's own
# name as its project, and its owner is the record's. Set by server.py to
# devapp.owner_of; None reads every job as its own project's.
job_owner = None


def _job_mine(j, mine):
    """Whether this account sees a job: its project's, or one of a
    container that belongs to its project."""
    if j.get("project") in mine:
        return True
    return bool(job_owner) and job_owner(j) in mine


# What a list's row keeps of a job's spec: enough to name the job (its
# action, its names, the head of its command), not what it carried. A system
# job's spec holds the node's whole configuration and an exec's a script of
# tens of kilobytes; a hundred rows of those were over a megabyte, read again
# each time any job moved. One job, asked for by its id, has its spec whole.
ROW_TEXT, ROW_ITEMS, ROW_NESTED = 400, 40, 2000


def _row_value(v):
    if isinstance(v, str):
        return v if len(v) <= ROW_TEXT else v[:ROW_TEXT] + "…"
    if isinstance(v, list):
        return [_row_value(x) for x in v[:ROW_ITEMS] if not isinstance(x, (dict, list))
                or len(json.dumps(x, default=str)) <= ROW_NESTED]
    if isinstance(v, dict):
        return v if len(json.dumps(v, default=str)) <= ROW_NESTED else None
    return v


def job_row(j):
    """A job as a list carries it: itself, with its spec cut to what names
    it (a long text's head, a list's first items, nothing of a large nested
    part)."""
    spec = j.get("spec")
    if not isinstance(spec, dict):
        return j
    cut = {k: w for k, v in spec.items() if (w := _row_value(v)) is not None or v is None}
    return {**j, "spec": cut}


# What a job's spec carries for the node alone: the token a sign-in's flow
# reports with (signin.verb mints one for the account), and anything named
# as one is. A reader of the Jobs page or of /api/v1/jobs is handed the job
# without it, an administrator too: the list said a session's token to every
# reader of it for the half hour it was good.
_SPEC_NODES_OWN = re.compile(r"token|secret|passw|passphrase|credential", re.I)


def job_read(j):
    """A job as a person or a session reads it: its spec without what is
    the node's alone to hold."""
    spec = j.get("spec") if isinstance(j, dict) else None
    if not isinstance(spec, dict) or not any(_SPEC_NODES_OWN.search(str(k)) for k in spec):
        return j
    return {**j, "spec": {k: v for k, v in spec.items() if not _SPEC_NODES_OWN.search(str(k))}}


def jobs_view(jid, q, mine, system=None, hidden=None):
    """The Jobs page's whole read surface, and a test's: one job with its log
    so far, or the recent ones narrowed by the query's node, project, type,
    active and n. `mine` is None for an administrator, or the projects this
    account may see: a job and its log are the project's, or its project's
    container's, and a job with no project (a node's own: an update,
    a store move) is an administrator's, with the same answer as a typo so
    the listing says nothing about what else is queued on the box. With
    `system` (a redactor), the node's own jobs are seen as well, through it:
    the caller may read the controller's diagnostics, which list them. A job
    `hidden(job)` says is not this reader's (a schedule's run, to a session)
    is not there at all, the same answer as a typo. n counts
    what this account sees, not the node's last n before the filter, which
    showed one job of twelve and read as history pruned.
    (payload, status)."""
    def seen(j):
        if hidden is not None and hidden(j):
            return False
        return mine is None or _job_mine(j, mine) or (system is not None and not j.get("project"))

    def scrub(v):
        # Every string inside, the shape kept: aerie jobs and the Jobs tab read
        # a spec's fields by name.
        if isinstance(v, str):
            return system(v)
        if isinstance(v, list):
            return [scrub(x) for x in v]
        if isinstance(v, dict):
            return {k: scrub(x) for k, x in v.items()}
        return v

    def shown(j):
        if mine is None or system is None or j.get("project") or _job_mine(j, mine):
            return j
        return {k: scrub(v) if k in ("log", "error", "label", "spec") else v for k, v in j.items()}
    if jid:
        # ...or its log's last `tail` characters alone: the
        # Jobs page draws a row's last 4,000 and asked for the whole log of
        # every row it had open on every read of the list.
        try:
            tail = max(0, min(1 << 20, int(q.get("tail", ["0"])[0])))
        except ValueError:
            tail = 0
        j = job(jid, with_log=not tail)
        if j and tail:
            j["log"], j["tail"] = job_tail(jid, tail, chunks=400), True
        if j and j.get("log"):
            # Whoever reads it: the job's own readers here take job() itself.
            j["log"] = tokens_out(j["log"])
        if j and not seen(j):
            j = None
        return (shown(job_read(j)), 200) if j else ({"error": "no such job"}, 404)
    try:
        n = min(500, max(1, int(q.get("n", ["100"])[0])))
    except ValueError:
        n = 100
    # A node by its id or its name: `aerie jobs --node node-1` is how a
    # person or a session says it.
    nd = q.get("node", [""])[0] or None
    if nd and not nd.startswith("n_"):
        nd = next((x["id"] for x in node_list(all=True) if x.get("name") == nd), nd)
    rows = jobs_for(
        nd, n=500 if mine is not None else n,
        project=q.get("project", [""])[0] or None,
        type=q.get("type", [""])[0] or None,
        active=q.get("active", [""])[0] == "1")
    if mine is not None or hidden is not None:
        rows = [shown(j) for j in rows if seen(j)][:n]
    rows = [job_row(job_read(j)) for j in rows]
    # The names of the nodes these rows run on, and for an account that
    # is not an administrator no other: the whole registry rode here
    # past the scoping the nodes listing keeps (the probe of 26 Sep).
    names = {x["id"]: x["name"] for x in node_list(all=True)}
    if mine is not None:
        names = {k: v for k, v in names.items() if any(j.get("node") == k for j in rows)}
    return {"jobs": rows, "nodes": names}, 200


def tab_view(rows, admin):
    """The Nodes page's read: the rows the server has scoped to this account
    (an account that may not change a node sees the ones its own projects
    build on), each agent's with its sessions' turns, and for an
    administrator the agent this controller ships, which rides beside the
    rows once so a row can say when its node's agent is behind, and the
    node the Containers page opens on and New project offers (node_for). Not a
    default that work falls to: a project with no node has nowhere to send,
    and the dialogs make the person pick."""
    serving = None
    for n in rows:
        if n.get("kind") == "agent":
            # The controller's bundle it refused, and what was wrong with
            # it as one phrase, for its Sessions section.
            if ((n.get("reported") or {}).get("bundle_refused") or {}).get("digest"):
                serving = serving or bundle_digest()
                held = bundle_refused(n, serving)
                if held:
                    n["bundle_held"] = held
                    bare = bundle_bare(n, serving)
                    if bare:
                        n["bundle_bare"] = bare
            # ...and what the controller met where it cannot call it back.
            if relay_unreached(n["id"]):
                n["unreached"] = relay_unreached(n["id"])
            n["turns"] = turns_of(n)
            # What keeps it from taking this build, where it is behind and
            # would refuse it: Update agent is dead, and its row
            # says why.
            if admin and agent_stale(n):
                held, way = build_held(n)
                if held:
                    n["update_held"] = held
                if way:
                    n["update_way"] = way
                # Whether the controller sends it by itself once the node is
                # idle: the row then says to wait, not to press.
                if auto_due(n):
                    n["update_auto"] = True
                # ...or what it waits for under one node first.
                elif first_holds(n):
                    n["update_waits"] = first_said(n)
            # ...and on the node that went first, what waits for it.
            elif admin and first_leads(n):
                n["update_leads"] = first_leads(n)
            # Its channel in a phrase, where it is plain http.
            if channel_said(n):
                n["channel_said"] = channel_said(n)
            # Its last hour, for the charts on its page.
            n["spark"] = spark_of(n["id"])
            # Its sign-ins still sealed under the install key before a
            # rotation, for an administrator: what keeps the old one.
            tk = (n.get("reported") or {}).get("tokseal")
            if admin and tk and token_stale:
                n["tokseal_stale"] = token_stale(n["id"], tk)
    import systems
    # ...with the release key this build names and whether its agent is
    # signed, for the row's Updates fact (the agent's release.py), and the
    # list of the files its bundle ships (the first 16 of its digest's hex,
    # which tools/sign-agent.py --digests prints for a checkout) with
    # whether the build signed that same list: what a node that pinned a
    # release key holds the bundle to.
    listed, list_signed = bundle_files() if admin else ("", False)
    return {"nodes": rows, "agent": (agent_shipped() | {"release_key": enrollscript.release_key()[:16],
                                                        "release_spare": (enrollscript.release_keys()[1:] or [""])[0][:16],
                                                        # ...and whether this build carries the release key's
                                                        # word for that spare, which a node pins it from.
                                                        "spare_said": bool(agent_spare_said()),
                                                        "signed": bool(agent_sig()),
                                                        "files": listed.split(":", 1)[-1][:16],
                                                        "files_signed": bool(list_signed)}) if admin else {},
            "default": node_for() if admin else "",
            # What Enroll node's System pulldown offers.
            "systems": systems.offered() if admin else []}


def log_read_named(principal, want, stream, lines):
    """node_log_read with the target named by id or by name, for a person
    the server has held to their role's Debug grant. {..} or {error}."""
    tgt = node(want) or next((n for n in node_list() if n["name"] == want), None)
    return node_log_read(principal, (tgt or {}).get("id") or want, stream or "agent", lines or 200)
