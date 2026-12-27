"""A project's file access over FTP: whether it
is on, the port, and which accounts may sign in to it with read or read and
write, kept in ftp.json by project.

The server is the node's: the ftp toolchain's bb-ftpd, one per project,
started by the agent on the project's primary node from what hello hands it
(for_node). It never sees a password's answer. Each login is relayed by the
agent to the ftp-auth verb, which lands in login here: the name and the
password checked as the dashboard's sign-in checks them, then the access
this project's settings give that account. Nothing is cached on the node,
so taking an access away holds from the next login.

Who may change any of it is File access Write on the space (the `ftp`
action, roles.CAP_AREA): its owner and an administrator, and a role that
gives it. Nobody on the list reaches more than their own roles give.
"""
import socket
import threading
import time
from pathlib import Path

FILE = None
WORKSPACE = None
write_json = None
users = None
audit = None
project_node = None          # project -> its primary node id, "" for none
ask_hello = None             # node id -> the agent is told now, not in ten minutes
node_info = None             # node id -> {"name", "addr", "has_ftp": True|False|None}
mfa = None                   # the second factors (mfa.py): enabled(uid), totp_check(uid, code)
# A locked project's refusal for an account (projects.locked_out), set by
# server.py: a lock makes every way into the files read-only.
locked_out = lambda name, uid: None  # noqa: E731

ACCESS = ("r", "rw")
PORT_MIN, PORT_MAX = 1024, 65535
# The port and the nine after it, which bb-ftpd's passive data connections
# use (bbftp.PASSIVE): two projects on one node are kept this far apart.
SPAN = 10
# The node's own: its screen relay, which its terminals and its VMs'
# screens come in on (the agent's SCREEN_PORT).
RESERVED = {7684: "the node's terminals and VMs' screens"}

_lock = threading.Lock()
# What each node's agent last said about its servers: {node: {project:
# {"up", "why", "addr", "port", "at"}}}. In memory: the agent says it again
# after every change and every hello.
_status = {}
# Failed logins by address, for the throttle: {addr: [times]}.
_fails = {}
FAIL_WINDOW_S = 300
FAIL_LIMIT = 10


def configure(*, state, workspace, write_json, users, audit, project_node, ask_hello=None, node_info=None, mfa=None):
    globals().update(FILE=Path(state) / "ftp.json", WORKSPACE=Path(workspace), write_json=write_json,
                     users=users, audit=audit, project_node=project_node, ask_hello=ask_hello,
                     node_info=node_info, mfa=mfa)
    # A timer set before a restart, armed again.
    for rec in _load().values():
        r = _clean(rec)
        if r["on"] and r["until"]:
            _arm(r["until"])


def _node(node):
    return (node_info(node) if node and node_info else None) or {}


def missing_why(node):
    """Why `node` cannot run file access before anything is tried, or "":
    the ftp toolchain not in its store, as its last report says. Unknown is
    not missing."""
    n = _node(node)
    if n.get("has_ftp") is False:
        return (f"{n.get('name') or 'its node'} does not have the ftp toolchain: "
                "install it from the Library")
    return ""


def _answers(addr, port, timeout=0.8):
    """True when something accepts a connection there, False when it is
    refused, None when nothing was heard (a firewall that drops, a node
    that is away)."""
    try:
        with socket.create_connection((addr, port), timeout=timeout):
            return True
    except ConnectionRefusedError:
        return False
    except OSError:
        return None


def ports_taken(node, port):
    """Of the port and the nine after it, the ones something on `node`
    already answers on, asked from here at once. Empty when none do, or
    when the node's address is not known."""
    addr = _node(node).get("addr") or ""
    if not addr:
        return []
    got = {}
    ts = [threading.Thread(target=lambda p=p: got.__setitem__(p, _answers(addr, p)), daemon=True)
          for p in range(port, port + SPAN)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(2)
    return sorted(p for p, v in got.items() if v)


def _load():
    import json
    try:
        d = json.loads(FILE.read_text())
    except (OSError, ValueError, TypeError, AttributeError):
        return {}
    return d if isinstance(d, dict) else {}


def _clean(rec):
    rec = rec if isinstance(rec, dict) else {}
    try:
        port = int(rec.get("port") or 0)
    except (TypeError, ValueError):
        port = 0
    acc = rec.get("access") if isinstance(rec.get("access"), dict) else {}
    # The editor's and the apps' door is open unless the project closed it:
    # being on a project is what lets a person's own machine in.
    until = rec.get("until") if isinstance(rec.get("until"), int) and not isinstance(rec.get("until"), bool) else 0
    return {"on": bool(rec.get("on")), "port": port, "editor": bool(rec.get("editor", True)),
            "access": {str(k): v for k, v in acc.items() if v in ACCESS}, "until": until if rec.get("on") else 0}


# How long FTP may be kept on: until turned off,
# or for an hour, a day or a week, after which it turns itself off.
FOR = (0, 3600, 86400, 7 * 86400)


def expire(now=None):
    """Each project whose time is up turned off, said in the audit and told
    to its node at once. The projects turned off."""
    now = now or int(time.time())
    gone = []
    with _lock:
        d = _load()
        for project, rec in list(d.items()):
            r = _clean(rec)
            if r["on"] and r["until"] and r["until"] <= now:
                d[project] = {**r, "on": False, "until": 0}
                gone.append(project)
        if gone:
            write_json(FILE, d, mode=0o600)
    for project in gone:
        audit("system:ftp-timer", "ftp", project, {"on": False, "why": "its time was up"})
        node = project_node(project) or ""
        if node and ask_hello:
            ask_hello(node)
    return gone


def _arm(until):
    """A timer that turns it off on the second, the hello at the check
    being the way back after a restart."""
    import threading as _t
    t = _t.Timer(max(1, until - int(time.time())) + 1, expire)
    t.daemon = True
    t.start()


def get(project):
    with _lock:
        return _clean(_load().get(project))


def _port_why(project, port, node, d):
    """Why this port cannot be this project's on `node`, or ""."""
    if not PORT_MIN <= port <= PORT_MAX - (SPAN - 1):
        return f"a port from {PORT_MIN} to {PORT_MAX - (SPAN - 1)}, since the nine after it carry the data"
    for p, why in RESERVED.items():
        if port <= p < port + SPAN:
            return f"{p} is {why}; pick a port at least {SPAN} away from it"
    for other, rec in d.items():
        rec = _clean(rec)
        if other == project or not rec["on"] or not rec["port"]:
            continue
        if node and project_node(other) == node and abs(rec["port"] - port) < SPAN:
            return (f"{other} uses {rec['port']} to {rec['port'] + SPAN - 1} on the same node; "
                    f"keep {SPAN} ports apart, since each server uses its port and the nine after it")
    return ""


def free_port(project, node, d=None):
    """The first port from 2121 up, in steps of SPAN, that nothing on the
    node takes: the one a project is offered when it has none."""
    d = _load() if d is None else d
    port = 2121
    while port <= PORT_MAX - SPAN and _port_why(project, port, node, d):
        port += SPAN
    return port


def save(project, req, by):
    """{on, port, access: {uid: "r"|"rw"|""}} as the settings send it. The
    caller has checked the ftp grant. (payload, status)."""
    node = project_node(project) or ""
    with _lock:
        d = _load()
        rec = _clean(d.get(project))
        if "on" in req:
            rec["on"] = bool(req.get("on"))
        if "for" in req:
            try:
                f = int(req.get("for") or 0)
            except (TypeError, ValueError):
                f = -1
            if f not in FOR:
                return {"error": "FTP is kept on until turned off, or for an hour, a day or a week"}, 400
            rec["until"] = int(time.time()) + f if f else 0
        if not rec["on"]:
            rec["until"] = 0
        # The editor's door: the same people and access, through the
        # controller's device door rather than an FTPS server on the node.
        if "editor" in req:
            rec["editor"] = bool(req.get("editor"))
        if "port" in req:
            try:
                rec["port"] = int(req.get("port") or 0)
            except (TypeError, ValueError):
                return {"error": "the port is a number"}, 400
        if rec["on"] and not rec["port"]:
            rec["port"] = free_port(project, node, d)
        if rec["on"]:
            if not node:
                return {"error": "this space has no node to run its file access on: "
                                 "pick one under Nodes in its settings"}, 400
            why = _port_why(project, rec["port"], node, d)
            if why:
                return {"error": f"port {rec['port']}: {why}"}, 400
            # Something else on the node already on it (the operator, 7
            # Oct): asked when it is turned on or moved, never of the
            # project's own server, which holds the port it already has.
            was = _clean(d.get(project))
            # Read without the lock, which save holds: one dict read.
            mine = (_status.get(node) or {}).get(project) or {}
            ours = mine.get("up") and mine.get("port") == rec["port"]
            if (not was["on"] or was["port"] != rec["port"]) and not ours:
                taken = ports_taken(node, rec["port"])
                if taken:
                    name = _node(node).get("name") or "its node"
                    which = (f"port {taken[0]} is" if len(taken) == 1
                             else "ports " + ", ".join(map(str, taken)) + " are")
                    return {"error": f"{which} already in use on {name}; the server needs {rec['port']} "
                                     f"and the {SPAN - 1} after it free, so pick another"}, 400
        if isinstance(req.get("access"), dict):
            known = {users.uid_of(u) for u in users.all_users()}
            for uid, a in req["access"].items():
                uid = str(uid)
                if uid not in known:
                    continue
                if a in ACCESS:
                    rec["access"][uid] = a
                else:
                    rec["access"].pop(uid, None)
        d[project] = rec
        write_json(FILE, d, mode=0o600)
    audit(by, "ftp", project, {"on": rec["on"], "port": rec["port"], "editor": rec["editor"],
                               "access": rec["access"], "until": rec["until"]})
    if rec["on"] and rec["until"]:
        _arm(rec["until"])
    if node and ask_hello:
        ask_hello(node)
    return view(project, True), 200


def for_node(node):
    """What `node`'s agent runs: every project whose primary node it is,
    with file access on and a tree to serve. Rides hello."""
    expire()
    out = []
    with _lock:
        d = _load()
    for project, rec in sorted(d.items()):
        rec = _clean(rec)
        if rec["on"] and rec["port"] and project_node(project) == node \
                and (WORKSPACE / project).is_dir():
            out.append({"project": project, "port": rec["port"], "root": f"/workspace/{project}"})
    return out


def report(node, servers):
    """The agent's word on its servers: [{project, up, why, addr, port}]."""
    rows = {}
    for s in servers if isinstance(servers, list) else []:
        if not isinstance(s, dict) or not s.get("project"):
            continue
        rows[str(s["project"])[:120]] = {"up": bool(s.get("up")), "why": str(s.get("why") or "")[:300],
                                         "addr": str(s.get("addr") or "")[:80],
                                         "port": int(s.get("port") or 0), "at": int(time.time())}
    with _lock:
        _status[node] = rows
    return {"ok": True}, 200


def view(project, may_set, asker=""):
    """What the settings' File access section draws: the record, every
    account that can see the project with its access, and what the node
    said about the server. `asker` is the uid of the account asking: whether it signs in
    with a second factor rides along (two_factor), since over FTP its
    password is then typed with the code after it (login)."""
    expire()
    rec = get(project)
    node = project_node(project) or ""
    people = []
    for u in sorted(users.all_users(), key=lambda u: u["name"].lower()):
        if not users.may_see(u, project):
            continue
        uid = users.uid_of(u)
        people.append({"uid": uid, "name": u["name"], "access": rec["access"].get(uid, ""),
                       "role": u.get("role") or "user"})
    with _lock:
        st = dict((_status.get(node) or {}).get(project) or {})
    # Nothing heard yet: a node without the toolchain has nothing to run.
    if rec["on"] and not st and node:
        why = missing_why(node)
        if why:
            st = {"up": False, "why": why}
    # Where it answers before the node has said so: the node's own address,
    # so the section names the machine to connect to from the start.
    n = _node(node)
    return {"missing": missing_why(node), "on": rec["on"], "editor": rec["editor"], "until": rec["until"],
            "addr": str(n.get("addr") or ""), "node_name": str(n.get("name") or ""),
            "port": rec["port"] or free_port(project, node),
            "node": node, "people": people, "status": st, "may_set": bool(may_set), "span": SPAN,
            "two_factor": bool(asker) and mfa is not None and bool(mfa.enabled(asker))}


def _throttled(addr):
    now = time.time()
    with _lock:
        ts = [t for t in _fails.get(addr, []) if now - t < FAIL_WINDOW_S]
        _fails[addr] = ts
        if len(_fails) > 1000:
            for a in [a for a, v in _fails.items() if not v]:
                _fails.pop(a, None)
        return len(ts) >= FAIL_LIMIT


def _failed(addr):
    with _lock:
        _fails.setdefault(addr, []).append(time.time())


def login(node, project, name, password, addr):
    """One FTP login, relayed by `node`'s agent: {"access": "r"|"rw"} when
    this account may, else {"access": "", "why"}. The why is the server's
    to show and says no more than a sign-in page would."""
    addr = str(addr or "")[:80]
    denied = {"access": "", "why": "Authentication failed."}
    rec = get(project)
    if not rec["on"] or project_node(project) != node:
        # Said to the audit log as the other refusals are, so the
        # Audit page tells this from a wrong password: the server's own
        # words stay the same, since they say no more than a sign-in page.
        audit(f"ftp:{addr}", "ftp-login-refused", project,
              {"name": str(name or "")[:60], "why": "file access is off for the space" if not rec["on"]
               else "the login came through another node's agent than the space's"})
        return denied
    if _throttled(addr):
        return {"access": "", "why": "Too many failed logins from this address; try again in a few minutes."}
    # Counted against the node the login came through as well as the
    # address it names: the node writes that address, so a node
    # changing it on every try was never held.
    name, password = str(name or ""), str(password or "")
    # An account with two-factor sign-in types its password with its
    # authenticator's six digits right after it, the one way an FTP client
    # can carry a code: its password alone opened its files here, where it
    # opens nothing anywhere else. Read that way first for such an account:
    # tried whole first, every right sign-in counted as a wrong password, and
    # a client that opens several connections slowed its own account and, in
    # a while, had its node held.
    two = mfa is not None and mfa.enabled((users.get(name) or {}).get("uid", ""))
    u = coded = None
    if two and len(password) > 6 and password[-6:].isdigit():
        coded = users.authenticate(name, password[:-6], where=f"node:{node}")
    if coded:
        # The account's hold on wrong codes is the web sign-in's too: an
        # FTP client guessing codes was held by nothing but the node's
        # password count.
        keys = (f"acct:{coded['uid']}",)
        if mfa.held(*keys):
            _failed(addr)
            return {"access": "", "why": "Too many wrong codes for this account; try again in a few minutes."}
        if mfa.totp_check(coded["uid"], password[-6:]):
            u = coded
        else:
            mfa.missed(*keys)
            audit(coded["name"], "2fa-wrong", project, {"addr": addr, "door": "ftp"})
    else:
        u = users.authenticate(name, password, where=f"node:{node}")
        if u and two:
            _failed(addr)
            audit(u["name"], "ftp-login-refused", project, {"addr": addr, "why": "its password alone, and the account has two-factor sign-in"})
            return {"access": "", "why": "This account has two-factor sign-in: give your password with your authenticator's "
                                         "six-digit code right after it."}
    if not u:
        _failed(addr)
        audit(f"ftp:{addr}", "ftp-login-failed", project, {"name": name[:60]})
        return denied
    access, why = access_for(u, project, "ftp")
    if not access:
        audit(u["name"], "ftp-login-refused", project, {"addr": addr, "why": why})
        return {"access": "", "why": why}
    audit(u["name"], "ftp-login", project, {"addr": addr, "access": access})
    return {"access": access}


def access_for(u, project, door):
    """(access, why): what this account may do with `project`'s files
    through `door`, "ftp" (the node's FTPS server) or "editor" (a person's
    own machine through the device door). "r" or "rw", or "" with the
    sentence why not. The one answer both doors give, asked afresh on every
    login and every request, so access taken away holds from the next one.
    A session is never a person and has the tree already: none."""
    rec = get(project)
    if not u or u.get("session"):
        return "", "This account has no file access to this space."
    if not rec["on" if door == "ftp" else "editor"]:
        return "", ("File access over FTPS is off for this space." if door == "ftp" else
                    "Opening this space in an editor is off in its settings (File access).")
    access = rec["access"].get(users.uid_of(u), "")
    # Taken off the project since: its access went with it.
    if access and not users.may_see(u, project):
        access = ""
    # ...and no more than the account's roles give on this project:
    # a role without File access refuses even the project's owner.
    lvl = users.roles.level_of(u, "files", project, users.may_work)
    # The editor's and the apps' door: someone on the project has what their
    # roles' File access gives, with no grant of their own needed;
    # a grant on the list still narrows it. FTPS keeps
    # its list, being a server on the network with passwords of its own.
    if door == "editor" and not rec["access"].get(users.uid_of(u)) and users.may_see(u, project):
        access = {"write": "rw", "read": "r"}.get(lvl, "")
    if access and not lvl:
        return "", "Your roles give no file access to this space."
    if access == "rw" and lvl == "read":
        access = "r"
    if not access:
        return "", "This account has no file access to this space."
    # A project locked against this account is read here as it is on
    # the page: nothing of it changes, through this door either.
    if access == "rw" and locked_out(project, users.uid_of(u)):
        access = "r"
    return access, ""
