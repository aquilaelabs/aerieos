"""What a node still holds of the coding agents as a release before every
agent was a pack installed them, and taking it away.

Such a release installed an agent into the session account's home and kept
a root-owned copy of its program in a folder a session's PATH read first.
Every agent is a pack now, installed into the node's toolchain store by the
toolchain job, and nothing is put in those folders any more. A node that
was set up by such a release moves by itself: the copies it holds stay on a
session's PATH, so its sessions go on starting, and are said in its census
(`agents_legacy`); the controller installs each one's pack on the node; and
once the store holds an agent's pack its older copies are taken away here,
so the store's is the one a session runs.

Which folders those were is data (legacy-agents.json beside this module),
by the agent's id: this module names no agent, and the file is added to by
nobody. Once no node can hold them the file and this module go.

    held(home)         the ids whose older copy is still here
    path_dirs()        those copies' folders, for a session's PATH
    sweep(store, home) the copies of every agent the store holds, taken away
"""
import contextlib
import json
import os
import pkgutil
import re
import shutil

from .base import LIB_DIR, log

_REL = re.compile(r"(?!/)(?!.*(?:^|/)\.\.?(?:/|$))[A-Za-z0-9._/-]{1,200}")
_ID = re.compile(r"[a-z][a-z0-9]{1,15}")
# Where the pinned copies were kept, for a test's own folder.
PINNED_ROOT = os.environ.get("AERIE_LEGACY_AGENTS_ROOT") or LIB_DIR


def table():
    """{id: {pinned, command, home}} as the file has it, each path a plain
    one; {} where it does not read."""
    try:
        got = json.loads(pkgutil.get_data(__package__, "legacy-agents.json") or b"{}").get("agents")
    except (OSError, ValueError, AttributeError):
        return {}
    out = {}
    for agent, r in (got or {}).items() if isinstance(got, dict) else ():
        if not (isinstance(agent, str) and _ID.fullmatch(agent) and isinstance(r, dict)):
            continue
        pinned, command = r.get("pinned"), r.get("command")
        home = [h for h in r.get("home") or [] if isinstance(h, str) and _REL.fullmatch(h)]
        if isinstance(pinned, str) and _REL.fullmatch(pinned) and isinstance(command, str) and re.fullmatch(r"[a-z][a-z0-9._-]{0,39}", command):
            out[agent] = {"pinned": pinned, "command": command, "home": home}
    return out


def _pinned(row):
    return os.path.join(PINNED_ROOT, row["pinned"])


def held(home=""):
    """The ids of the agents an earlier release's copy of is still on this
    node, in the file's order: its pinned copy, or, on a node whose agent
    is not root and so pinned none, the program its installer left under
    the session account's home (`home`, the first of the places the file
    names for it), which is on a session's PATH as it always was."""
    out = []
    for a, r in table().items():
        mine = os.path.join(home, r["home"][0]) if home and r["home"] else ""
        if os.access(os.path.join(_pinned(r), r["command"]), os.X_OK) or (mine and os.path.isfile(mine) and os.access(mine, os.X_OK)):
            out.append(a)
    return out


def path_dirs():
    """The folders of those copies, which stay on a session's PATH until
    the store holds the agent's pack."""
    t = table()
    return [_pinned(t[a]) for a in held() if os.path.isdir(_pinned(t[a]))]


def _in_store(store, agent, command):
    """Whether the node's toolchain store holds this agent's pack: its
    program where every agent's pack puts one."""
    return bool(store) and os.access(os.path.join(store, agent, "bin", command), os.X_OK)


def sweep(store, home=""):
    """Take away the older copies of every agent the store holds: its
    pinned folder, and what its installer left under the session account's
    home (`home`, "" for none). The ids taken away. Never one the store
    does not hold: its copy is all a session there has to run."""
    gone = []
    base = os.path.realpath(home) if home else ""
    for agent, r in table().items():
        if not _in_store(store, agent, r["command"]):
            continue
        took = False
        d = _pinned(r)
        if os.path.isdir(d) and not os.path.islink(d):
            shutil.rmtree(d, ignore_errors=True)
            took = took or not os.path.exists(d)
        for rel in r["home"] if base else ():
            p = os.path.join(base, rel)
            # Under the home itself and nowhere a link leads.
            if not os.path.realpath(os.path.dirname(p)).startswith(base + os.sep) and os.path.realpath(os.path.dirname(p)) != base:
                continue
            if os.path.islink(p) or os.path.isfile(p):
                with contextlib.suppress(OSError):
                    os.unlink(p)
                    took = True
            elif os.path.isdir(p):
                shutil.rmtree(p, ignore_errors=True)
                took = took or not os.path.exists(p)
        if took:
            gone.append(agent)
    if gone:
        log(f"the copies of {', '.join(gone)} an earlier release installed here were taken away: the toolchain store holds each one's pack")
    return gone
