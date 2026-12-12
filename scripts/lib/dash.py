"""The dashboard's modules, for the aerie verbs that read and write the notebook's
files directly rather than through the API (roadmap, bug, history, findings,
rules, tests, settings, users, nodes, jobs, work, version, changelog,
preamble, and the doctor's and the lint's probes): each loaded by path from
the dashboard directory beside the bb that is running, so a checkout's bb
works with the checkout's modules and the running image's bb with the
image's, and neither imports a dashboard.

bb hands each verb the module's path (or the dashboard directory) as its
first argument, and DASHBOARD_STATE in its environment says where the
notebook's files are.
"""
import importlib.util
import json
import os
import sys
from say import SAY


def beside(path):
    """The directory a module's path names: where the rest of the dashboard's modules are."""
    return os.path.dirname(os.path.abspath(path))


def load(name, here):
    """The dashboard module NAME from the directory HERE, executed fresh.
    A notebook module puts its own directory on sys.path as it loads, so
    what it imports beside itself (ids, pending) is importable after this
    the way it is inside the server."""
    return load_path(name, os.path.join(here, name + ".py"))


def load_path(name, path):
    """The module in the file PATH, registered nowhere and executed fresh,
    under NAME: for a file a plain import cannot name (login-list.py) and
    for a dashboard module a caller was handed by its whole path."""
    # Its own folder on the path first, so what it imports beside itself is
    # found, at load and later: a module that reaches for a sibling inside a
    # function (overlap's guarded git) found none from a verb's process.
    here = os.path.dirname(os.path.abspath(path))
    if here not in sys.path:
        sys.path.insert(0, here)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def statefile(here):
    """The atomic write the notebook's modules share (statefile.py), which
    carries the file lock that stops this process and the dashboard losing
    each other's writes. Registered under its name so a module that imports
    it gets this copy."""
    sf = load("statefile", here)
    sys.modules["statefile"] = sf
    return sf


def fresh_store(here, state):
    """Whether STATE is a folder no controller has started on and nothing
    has written a record into: no stamp and none of the records a used one
    holds (stateversion, from the dashboard directory HERE)."""
    sv = load("stateversion", here)
    return sv.read(state)[0] is None and not sv.used(state)


def stamp_if_fresh(here, state, fresh):
    """A record made from a shell on a new install, before its first start:
    the folder is stamped with this build's state, as a first start stamps a
    fresh one, or that start reads a record with no stamp beside it as a
    /config from before the stamp and refuses it. FRESH is fresh_store's
    answer from before the verb wrote anything; every verb that can make the
    first record of a folder asks it and calls this."""
    if not fresh:
        return
    sv = load("stateversion", here)
    if sv.read(state)[0] is None:
        sv.stamp(state, sv.current())


# Which account this session belongs to, for the notebook's logs: the session's word
# says a session wrote it, and with two people each running one that does not
# say whose. Read from the users file the way `aerie settings` reads the commit
# identity: no configure, two fields.
def account_name(state_dir):
    uid = os.environ.get("AERIE_ACCOUNT_UID", "")
    try:
        with open(os.path.join(state_dir, "users.json")) as f:
            store = json.load(f).get("users") or {}
    except (OSError, ValueError):
        return ""
    for name, u in store.items():
        if isinstance(u, dict) and ((uid and u.get("uid") == uid)
                                    or (not uid and u.get("role") == "owner")):
            return str(name)
    return ""


def wrote(e):
    """Who made a change, for a log line: the mark, and the person behind it
    where the entry carries one. "you" and the session's word say a person or a
    session; with two people on a project the name is the half that answers
    which. Entries written before this carry no name and read as they did."""
    by = str(e.get("by", "") or "")
    who = str(e.get("who", "") or "")
    return f"{by} {who}".strip() if who else by


def format_flag(words):
    """`--format json|yaml|markdown|text` or `--json` taken out of a verb's
    words: (format, the words left). Text is what the verb prints
    today; the rest are records.py's documents."""
    fmt, out, i = "text", [], 0
    while i < len(words):
        if words[i] == "--json":
            fmt = "json"; i += 1
        elif words[i] == "--format" and i + 1 < len(words):
            fmt = words[i + 1].lower(); i += 2
        elif words[i].startswith("--format="):
            fmt = words[i].split("=", 1)[1].lower(); i += 1
        else:
            out.append(words[i]); i += 1
    if fmt not in ("text", "json", "yaml", "markdown"):
        raise SystemExit(f"{SAY} ERROR: --format takes json, yaml, markdown or text, not {fmt}")
    return fmt, out
