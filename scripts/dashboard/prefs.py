#!/usr/bin/env python3
"""Which model and effort a project's Claude session runs on.

Per project, set at the bottom of that project's settings dialog. It began as
a pair of pickers inside every send box, became one standing preference on a
sidebar card, and is now per project, because the thing it governs is per
project. Each directory has one long-lived conversation, and which model suits
a Kotlin app is not which model suits a shell script.

**It is applied at launch, not typed into a running session.** bb-tty passes
`--model` and `--effort` when it starts claude. That matters for two reasons
the slash-command route could not manage:

  - `/model` now raises a confirmation, and there is no IPC into a session
    (only tmux send-keys), so the dashboard was typing the next line into a
    dialog. notify.py predicted exactly this: it refuses to recognize dialogs,
    because that means pattern-matching a TUI that changes every release.
  - a slash-command switch is saved as claude's default for NEW sessions too,
    so a per-send switch quietly changed global state. A launch flag is the
    process's own and leaks nowhere.

Empty means what "leave as is" meant: pass no flag, and claude uses its own
default. Changing it for a project with a session already running is the one
case that cannot wait for a launch, so the dialog says so and the session is
respawned onto the same transcript.
"""
import contextlib
import json
import re
import os
import sys
from pathlib import Path

# Loaded by path too (bb's dash.load), so its own directory is put on the
# path for what it imports beside itself.
_here = os.path.dirname(os.path.abspath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)
import agents  # noqa: E402

write_json = None
FILE = None
# The canonical tables. roadmap.py and bugs.py carry copies for their own
# switching; a value stored here must satisfy theirs, so keep them equal.
# The space's own models and efforts are the agent's whose pick is the
# space's, as its row lists them (agents.SPACE_MODELS, SPACE_EFFORTS).
MODELS = tuple(agents.SPACE_MODELS)
EFFORTS = tuple(agents.SPACE_EFFORTS)
# How much the operator wants to be in the loop on what a session ENTERS
# into each notebook tab (roadmap #27): auto lands it, ask holds it for
# approval, deny refuses it. Creation only; see pending.py. Kept here
# because it is a project setting, edited in the same dialog as the rest.
GATE_KINDS = ("roadmap", "bugs", "rules", "settings", "design", "wiki")
# The git policy's questions, and what they read as when nothing is set:
# a session may push the branch it works on, may not push to main, and a
# push that looks sensitive is held.
GITPOL_KEYS = ("push", "main", "scan")
GITPOL_MODES = ("allow", "deny")
# `scan`: whether a push with lines that look sensitive is held for a
# person's approval on the bell, or goes without the hold
# (a test's made-up address held a push fifteen minutes).
GITPOL_KEY_MODES = {"push": GITPOL_MODES, "main": GITPOL_MODES, "scan": ("hold", "off")}
GITPOL_DEFAULT = {"push": "allow", "main": "deny", "scan": "hold"}
# What an agent may do on the git host over what the project's token allows:
# one per ability in forgeaccess.ABILITIES, which a unit test holds
# equal, allow or deny, merging off until somebody turns it on.
FORGEPOL_DEFAULT = {"code_read": "allow", "push": "allow", "workflows": "allow", "pr_read": "allow",
                    "pr_write": "allow", "merge": "deny", "issues_read": "allow", "issues_write": "allow",
                    "actions_read": "allow", "actions_write": "allow", "releases_read": "allow",
                    "releases_write": "allow"}
# The abilities another setting governs, with where: no deny here.
FORGEPOL_FIXED = {"code_read": "a session has the tree itself", "push": "it is set under Pushing",
                  "releases_write": "it is set under Agents may: Tag and publish a release"}
GATE_MODES = ("auto", "ask", "deny")
# Agents may: every dial, once, in the order they are said, each as (the key
# it is stored under, the name it is shown by, what it is when nothing is
# set, the verb of a session's it decides). A key under gate. is one of the
# notebook's (GATE_KINDS), kept together in the record's `gate`. The
# briefing's line (preamble.dials_line), `aerie settings` and the refusals'
# own words read this; the space's dialog and the Permissions view are held
# to its names (unit/test_dials_once.py). Who may move the version is the
# version module's policy and is said after these.
DIALS = (("gate.roadmap", "Add to roadmap", "auto", "aerie roadmap add"),
         ("gate.bugs", "File bugs", "auto", "aerie bug add"),
         ("gate.rules", "Add rules", "auto", "aerie rules add"),
         ("gate.settings", "Fill in build and test", "auto", "aerie settings set"),
         ("gate.design", "Add to the design", "auto", "aerie design save"),
         ("gate.wiki", "Write the wiki", "auto", "aerie wiki save"),
         ("devbuild", "Run its container", "deny", "aerie devapp"),
         ("makevms", "Make VMs", "deny", "aerie vm"),
         ("kube", "Deploy to Kubernetes", "deny", "aerie k8s"),
         ("discord", "Manage Discord", "deny", "aerie discord"),
         ("schedules", "Set schedules", "ask", "aerie schedule"),
         ("installpacks", "Install a tool pack", "ask", "aerie tool install"),
         ("report", "Report AerieOS bugs", "auto", "aerie report"),
         ("sign", "Sign a build", "ask", "aerie sign"),
         ("keys", "Manage signing keys", "ask", "aerie sign key"),
         ("release", "Tag and publish a release", "ask", "aerie version release"),
         ("pc", "Use a lent PC", "deny", "aerie pc"))
# The dials a space with no repository keeps: what a session may run and ask
# for, none of what it would enter into a notebook or ship.
WORK_DIALS = ("devbuild", "makevms", "schedules", "installpacks", "report", "pc")


def dial_label(key):
    """The name a dial is shown by, or the key where there is none by it."""
    return next((label for k, label, _d, _v in DIALS if k == key), key)


def dials_of(rec, work=False):
    """Every dial of a space's record as it stands: [(label, value, key)],
    in the table's order; `work` for a space with no repository, which
    keeps only WORK_DIALS."""
    rec = rec if isinstance(rec, dict) else {}
    gate = rec.get("gate") if isinstance(rec.get("gate"), dict) else {}
    out = []
    for key, label, dflt, _verb in DIALS:
        if work and key not in WORK_DIALS:
            continue
        v = gate.get(key[5:]) if key.startswith("gate.") else rec.get(key)
        out.append((label, v or dflt, key))
    return out
# The modes a gate takes beyond those three, by kind: the wiki may also be
# hidden, which keeps it from a session altogether, reading included
# (wiki.py).
GATE_EXTRA = {"wiki": ("hidden",)}


def gate_ok(kind, mode):
    return mode in GATE_MODES or mode in GATE_EXTRA.get(kind, ())
# ...and the same three words for whether a SESSION may rebuild this
# project's dev instance. One vocabulary: a person who has set a notebook
# tab to "ask me" knows what this one does without being told twice.
DEVBUILD_MODES = ("deny", "ask", "auto")
# What one project's VMs may hold in all, at most: how many, and
# their vCPUs, memory and disk added up. An administrator's to raise.
VM_CAPS = {"count": 4, "vcpus": 8, "mem_mb": 16384, "disk_gb": 200}
VM_CAPS_MAX = {"count": 64, "vcpus": 256, "mem_mb": 1048576, "disk_gb": 16384}


def _vm_caps(v):
    """The project's VM limits: each a whole number from 0 to its ceiling, the
    default where the file says nothing usable."""
    v = v if isinstance(v, dict) else {}
    out = {}
    for k, d in VM_CAPS.items():
        x = v.get(k)
        out[k] = x if isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= VM_CAPS_MAX[k] else d
    return out
# Agents may: Sign a build. Ask by default: a signed build is
# something that leaves, and a person reads which build and which key.
SIGN_MODES = ("deny", "ask", "auto")
# Where `aerie test` runs a project's tests: on the node and
# never in its dev instance, which is the default; inside the instance when
# it is up and on the node otherwise; or inside it and nowhere else.
TESTS_IN = ("node", "up", "only")
# What a change asked for during a test run does (Claude settings): waits
# for the run, or ends it, lands, and the run starts again. Two house rules
# used to disagree about this per project; it is a setting now (25 Sep).
TEST_CHANGE = ("wait", "restart")
# Whether this project's sessions, builds and tests may compute on their
# node's NVIDIA card: on unless somebody said otherwise, since an
# unused card costs nothing; off runs them as if the machine had none.
GPU = ("on", "off")
# Whether this project's sessions report AerieOS's own problems with
# `aerie report` (reports.py): on everywhere by default, and off where the
# project IS AerieOS, whose sessions file those in its own tracker.
# Two of the gates' words, since there is nothing to ask.
REPORT_MODES = ("auto", "deny")
# The colors a person gives a space, worn by its card, its notebook tab and
# its row so that eight open notebooks can be told apart at a glance: each
# person's own (projects.set_mark), no longer kept in a space's settings
# (statemigrations 0032). Names, not hex: the page maps each to a tone that
# sits on its palette, and a name survives a theme change where a hex value
# picked against one background does not.
COLORS = ("red", "orange", "yellow", "green", "teal", "blue", "violet", "pink")

import statefile  # noqa: E402
# Against the other processes that write the settings too (aerie's verbs),
# not this one's threads alone.
_lock = statefile.FileLock(lambda: FILE)


def _register():
    """The replay for a held settings change, registered with the queue.
    bb loads this module by path (spec_from_file_location) with nothing on
    sys.path, so the directory it sits in is put there first: pending.py is
    beside it, and it imports statefile the same way."""
    import sys                                                  # noqa: PLC0415
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import pending                                              # noqa: PLC0415
    pending.applier("settings", replay)


def configure(*, write_json, state):
    _register()
    globals().update(write_json=write_json)
    globals()["FILE"] = Path(state) / "claude-prefs.json"


# ---- a project of several repositories ------------------------------
#
# What one session in all of a project's repositories needs, and what the
# project grants others, is the project's: kept on its own record (its key in
# registry.py) and laid over each repository's as it is read, so every
# caller of get sees a repository's settings as its project has them. Each
# repository's own values for these are kept as they were, untouched, so a
# repository split out is back to them. The rest (its build and test, its
# outputs, its captures and snapshots, its tests' place, its gate on what a
# session enters into its notebook) stays the repository's.
GROUP_FIELDS = ("node", "nodes", "hosts", "reads", "sees", "reaches", "tc_off", "packs_on", "test_node",
                "agents_off", "agent_default", "agent_slots", "gitpol", "forgepol", "devbuild", "makevms", "vm_caps", "installpacks",
                "kube", "discord", "schedules", "test_change", "gpu", "report", "sign", "keys", "release", "pc", "log_from", "diag")
# The dials a repository may set apart from its project: only those that
# act on the repository itself (its tree, its git host, its releases and
# version), since a session runs in the space and works in every one of its
# repositories, so a dial for something of the space's (its VMs, its
# schedules, the tool packs it may install, its notebook) is one switch on
# the space (the operator, 18 Dec). A service the space is attached to (its
# Discord server) is the space's too: the session uses it, not a repository.
# The project's Agents may holds the defaults, and a repository inherits each
# unless its record names the dial in `overrides`. A gate is named gate.KIND.
# "inherit" written to one takes the override away.
OVERRIDABLE = ("devbuild", "kube", "sign", "keys", "release", "test_change", "test_node")
# The notebook's gates a repository may set apart: what a session fills in
# of its build and test. The rest of the notebook's are the space's.
REPO_GATES = ("settings",)
INHERIT = "inherit"


# What each dial reads as when nothing is set.
DIAL_DEFAULTS = {"devbuild": "deny", "makevms": "deny", "kube": "deny", "discord": "deny", "schedules": "ask", "installpacks": "ask", "report": "auto", "sign": "ask",
                 "keys": "ask", "release": "ask", "pc": "deny", "test_change": "wait", "test_node": ""}


def _dict_dials():
    """The dials made of parts, each part a repository may set apart from
    its space on its own: the gates, and how it pushes and what the git host
    allows (a space default with each
    repository's override; they were the space's alone while edited on one
    repository's Permissions view, so a change there changed every one)."""
    return {"gate": (GATE_KINDS, lambda k: "auto"),
            "gitpol": (tuple(GITPOL_DEFAULT), lambda k: GITPOL_DEFAULT[k]),
            "forgepol": (tuple(FORGEPOL_DEFAULT), lambda k: FORGEPOL_DEFAULT[k])}


def _dial_parts():
    """The parts of the dials made of parts that a repository may set apart:
    how it pushes and what its git host allows, whole, and of the gates
    REPO_GATES alone."""
    return {f"{d}.{k}" for d, (keys, _) in _dict_dials().items() for k in keys
            if d != "gate" or k in REPO_GATES}


def _overrides_of(rec):
    """The dials this repository sets apart from its project, as names: the
    record's own list (migration 0037 wrote one for every record from before
    there was one)."""
    ok = set(OVERRIDABLE) | _dial_parts()
    return sorted({str(x) for x in rec.get("overrides") or [] if str(x) in ok}) if isinstance(rec.get("overrides"), list) else []
# repos.py's answers, handed over by the server: (project_of, members,
# is_repos). Unset (bb loading this by path), _rp reads the same from the files.
_repos = None


def configure_repos(*, project_of, members, is_repos, keys=None):
    globals()["_repos"] = (project_of, members, is_repos)
    # Every project's key (registry.repos_keys), so the whole-list read
    # names a repository whose project has no record yet.
    globals()["_keys"] = keys


_keys = None


def _rp():
    """repos.py's answers: the server's, or, in a process with no server (a
    bb verb loading this by path), the same three read from the state files
    themselves, so a repository is read with its project's settings there
    too."""
    return _repos or _file_repos()


def _file_repos():
    if FILE is None:
        return None
    st = Path(FILE).parent

    def read(name):
        try:
            d = json.loads((st / name).read_text())
        except (OSError, ValueError):
            return {}
        return d.get("projects") if isinstance(d, dict) and isinstance(d.get("projects"), dict) else {}
    groups, recs = read("project-repos.json"), read("projects.json")
    if not groups:
        return None

    def is_repos(k):
        return (recs.get(k) or {}).get("state") == "repos"

    def members(k):
        g = groups.get(k) if is_repos(k) else None
        return [m for m in ((g or {}).get("members") or []) if (recs.get(m) or {}).get("state") == "live"]

    def project_of(n):
        return next((k for k, g in groups.items() if is_repos(k) and n in ((g or {}).get("members") or [])), "")
    return (project_of, members, is_repos)


def _over(project, rec, raw):
    """`rec`, a repository's settings, with its project's laid over them:
    every project-wide field, and each dial the repository does not
    override (OVERRIDABLE, the gates). `project_dials` carries the
    project's own values beside them, for the notebook's "as the project"
    choice to say what it inherits."""
    key = _rp()[0](project) if _rp() else ""
    if key:
        g = _clean(raw.get(key))
        # Only what a repository may set apart: an override of a space's
        # dial left in a record from before is not read.
        own = set(_overrides_of(rec))
        dicts = _dict_dials()
        mine = {d: dict(rec.get(d) or {}) for d in dicts}
        rec.update({f: g[f] for f in GROUP_FIELDS if not (f in OVERRIDABLE and f in own) and f not in dicts})
        for d, (keys, _) in dicts.items():
            rec[d] = {k: mine[d].get(k, g[d][k]) if f"{d}.{k}" in own else g[d][k] for k in keys}
        rec["project_dials"] = {f: g[f] for f in DIAL_DEFAULTS} | {d: dict(g[d]) for d in dicts}
        # Which dials this repository may set apart; the others are the
        # space's, shown and saved as the space's from its notebook too.
        rec["repo_dials"] = sorted(set(OVERRIDABLE) | _dial_parts())
        # The space's hosting nodes, less the ones this repository keeps its
        # containers off; the space's whole list beside them.
        off = set(rec.get("hosts_off") or [])
        rec["space_hosts"] = list(rec.get("hosts") or [])
        rec["hosts"] = [h for h in rec["space_hosts"] if h not in off]
        rec["repos_of"] = key
        # ...and the folders of its repositories, this one among them, as a
        # session's verb that works across them reads them (aerie version
        # follow).
        rec["space_repos"] = list(_rp()[1](key))
    return rec


def reads_trees(project):
    """The trees a session on `project` reads (prefs.reads): each project it
    names, a project of repositories as every repository in it now (so one
    added later is read with nothing changed), and the other repositories of
    its own project; never itself."""
    names = list(get(project).get("reads") or [])
    if not _rp():
        return names
    project_of, members, is_repos = _rp()
    mine = members(project) if is_repos(project) else members(project_of(project))
    out = []
    for n in names + mine:
        for t in (members(n) if is_repos(n) else [n]):
            if t != project and t not in out:
                out.append(t)
    return out


def adopt(key, first):
    """A project made around a repository (repos.place) takes the settings
    that repository had for what a project holds, so nothing a session there
    runs with changes."""
    with _lock:
        d = _load()
        was = d["projects"].get(first) if isinstance(d["projects"].get(first), dict) else {}
        # ...the gates too, which are a project's defaults now,
        # and each moves rather than copies, so the repository inherits
        # them instead of reading as having set each apart.
        moved = tuple(GROUP_FIELDS) + ("gate",)
        rec = {f: was[f] for f in moved if f in was}
        if rec:
            # What the space holds already (a dial of the space's saved from
            # this repository's door is written there) stands over the move.
            have = d["projects"].get(key) if isinstance(d["projects"].get(key), dict) else {}
            d["projects"][key] = rec | have
            for f in moved:
                was.pop(f, None)
            was.pop("overrides", None)
            write_json(FILE, d)


def regrant(key, members):
    """Every project that reads one of these repositories reads their project
    instead, and so every repository in it, the ones added later too
    (what one project grants another goes by the project).
    The projects whose reads changed, for a move to say who reads more now."""
    changed = []
    with _lock:
        d = _load()
        for name, rec in d["projects"].items():
            if not isinstance(rec, dict) or name == key or name in members:
                continue
            got = _reads_of(rec)
            if any(m in got for m in members):
                new = []
                for r in got:
                    r = key if r in members else r
                    if r not in new:
                        new.append(r)
                rec["reads"] = new
                changed.append(name)
        if changed:
            write_json(FILE, d)
    return changed


# ---- what is the PERSON's rather than the project's ------------------------
#
# The operator's call: the model and the effort a session launches on
# are facts about whoever is at the keyboard, not about the directory. Two
# people on one project want different ones, and the old per-project pair made
# one of them change the other's sessions. The author a commit carries is the
# same kind of fact, and git_identity already says so for the account; this
# adds the per-project override, for somebody who commits to one repository
# under a different name or address.
#
# Kept here, keyed by uid, and NOT in users.json: that file holds password
# hashes and is not a session's to read, while this one is read by the
# launcher at exec time so a respawn picks up a change. Nothing here is a
# secret; a git author is on every commit by design.
# `reply`: how wordy Claude's replies to this person are on this project,
# "" (Claude's own), normal or minimal. Theirs, not the project's: it is what
# they read, and the notebook, commits and files are written as ever.
# `asks`: how often Claude puts a question to this person on this project,
# "" (Claude's own), fewer or rarely. Theirs too: it is their attention.
# A terminal's colors: Default the plain dark ground,
# Dashboard the color scheme the page is in, and the tints a person gives a
# project to know it at a glance (a production one red). The rest of the
# look is the person's alone, on their Profile.
TERM_SCHEMES = ("default", "amber", "blue", "dashboard", "green", "light", "red")
def _user_choices():
    return {"model": MODELS, "effort": EFFORTS, "reply": ("minimal",),
            "asks": ("more", "fewer", "rarely"),
            # Each other agent's model and effort, this person's on this
            # project, from that agent's own lists: what
            # Start's step opens on next time.
            **{f"{a}_{k}": tuple(getattr(agents, k.upper() + "S").get(a, ()))
               for a in agents.MODELS for k in ("model", "effort")}}


USER_CHOICES = _user_choices()


def retable():
    """The lists read off the coding agents' rows, read again: a pack was
    added, updated or removed, and an agent's models are its pack's to say."""
    global MODELS, EFFORTS, YOURS
    MODELS, EFFORTS = tuple(agents.SPACE_MODELS), tuple(agents.SPACE_EFFORTS)
    YOURS = _yours()
    USER_CHOICES.clear()
    USER_CHOICES.update(_user_choices())
USER_TEXT = {"git_name": 120, "git_email": 200}


def _clean_user(rec):
    """One person's settings on one project; unset and invalid read the same,
    for the reason _clean gives: a hand-edited typo means "leave as is"."""
    rec = rec if isinstance(rec, dict) else {}
    out = {k: (rec.get(k) if rec.get(k) in vals else "") for k, vals in USER_CHOICES.items()}
    out.update({k: str(rec.get(k) or "").strip()[:n] for k, n in USER_TEXT.items()})
    # Any model's pick: a model name as the router lists it, held to
    # its shape here and to the router's list where it is read.
    om = str(rec.get("open_model") or "").strip()
    out["open_model"] = om if agents.OPEN_MODEL.match(om) else ""
    return out


def for_user(uid, project):
    """What this account chose on this project. Empty for anybody with no uid,
    which is a terminal opened before accounts existed."""
    if not uid:
        return _clean_user(None)
    d = _load()
    return _clean_user(((d.get("users") or {}).get(str(uid)) or {}).get(str(project)))


def all_for_user(uid):
    """{project: settings} for one account, in ONE read. project_list resolves
    a row per project on the poll and cannot afford a file read per row."""
    if not uid:
        return {}
    users = _load().get("users") or {}
    mine = users.get(str(uid)) or {}
    return {k: _clean_user(v) for k, v in mine.items()} if isinstance(mine, dict) else {}


def set_for_user(uid, project, patch):
    """Write one person's settings on one project; the cleaned record back.

    A field left out of the patch is left alone, and one set to "" is cleared,
    so the dialog can unset a model without unsetting an email beside it.
    """
    if not uid or not project:
        return _clean_user(None)
    patch = patch if isinstance(patch, dict) else {}
    with _lock:
        d = _load()
        users = d.setdefault("users", {})
        mine = users.setdefault(str(uid), {})
        cur = _clean_user(mine.get(str(project)))
        for k in list(USER_CHOICES) + list(USER_TEXT):
            if k in patch:
                cur[k] = patch[k]
        cur = _clean_user(cur)
        if any(cur.values()):
            mine[str(project)] = cur
        else:
            # Nothing set is no record, so the file does not grow a row per
            # person per project that says "default, default".
            mine.pop(str(project), None)
        if not mine:
            users.pop(str(uid), None)
        write_json(FILE, d)
        return cur



def _load():
    """The whole file, in the per-project shape, tolerating the old one.

    Was a single global pair. It moved onto each project because the sessions
    it governs are per project: one long-lived conversation per directory, and
    which model is right for a Kotlin app is not which model is right for a
    shell script. The old global value is not thrown away: `migrate` puts it
    on every project that exists at the time, so nothing changes underfoot for
    an install that had one.
    """
    # Read once while it is the same file (statefile.read_json):
    # every space's row asks; its own copy each, as the shaping below edits it.
    d = statefile.read_json(FILE)
    if not isinstance(d, dict):
        return {"projects": {}, "users": {}}
    p = d.get("projects")
    u = d.get("users")
    p = p if isinstance(p, dict) else {}
    return {"projects": p, "users": u if isinstance(u, dict) else {}}


def _clean(rec):
    """One project's pair, with anything unrecognized read as "leave as is".

    Unset and invalid deliberately land in the same place: an entry
    hand-edited into nonsense should mean claude's own default, not an error
    every time a session starts.
    """
    rec = rec if isinstance(rec, dict) else {}
    return {
            # Which docker-host node this project's containers default to.
            # A node id, opaque here: prefs stores the choice, the pickers
            # resolve it, and "" means auto, the default docker node.
            # The project's node (docs/nodes.md §6, §13): where EVERYTHING
            # this project does on a node goes: its containers, builds,
            # tests, CI and emulation. One setting, by the operator's
            # decision: per-role pickers were more control than
            # anybody wanted. A node id, "" meaning none.
            "node": str(rec.get("node") or "")[:40],
            # ...and the set it works on: the primary first, then the
            # others, so a project with a Linux node and a Windows one can be
            # worked on from either. Everything that reads one node keeps
            # reading `node`; containers may live on any of these.
            "nodes": _nodes_of(rec),
            # The node its test suites run on: one of its nodes, or
            # "" for the session's own node, which is what aerie tests run and
            # the gate used before there was a choice.
            "test_node": str(rec.get("test_node") or "")[:40],
            # The nodes outside that set its containers may also run on: a
            # hosting-only node (nodes.host_only) holds no code and no
            # session, and a container of this project there is built on
            # its own node and shipped. Naming one here lets the
            # project's sessions make, rebuild and remove containers there
            # under its Run its container dial.
            "hosts": _hosts_of(rec),
            # The space's hosting nodes this repository's containers may not
            # go to: a repository narrows its
            # space's list, never adds to it.
            "hosts_off": _hosts_of({"hosts": rec.get("hosts_off")}),
            # The other projects a session here may READ: their trees, bound
            # read-only into the session's view on a node, and their
            # notebooks through the API and the relayed verbs, every write
            # to them refused. Named here by the operator, never by a
            # session; a project never reads itself.
            "reads": _reads_of(rec),
            # Which toolchains its sessions may use: the shipped ones
            # switched off here, and the tool packs switched on. Shipped
            # toolchains are on and packs off until somebody says otherwise,
            # so adding a pack hands it to no project by itself.
            "tc_off": _toolchain_names(rec, "tc_off"),
            # The coding agents beside Claude its sessions may not run:
            # every live one allowed until somebody says otherwise.
            "agents_off": _agents_off(rec),
            # The agent its Start opens: Claude's unless the
            # project says another, which must be one it allows.
            "agent_default": _agent_default(rec),
            # How many sessions of one agent each person may run on it at
            # once, each a slot of its own: 3 unless it says.
            "agent_slots": _agent_slots(rec),
            "packs_on": _toolchain_names(rec, "packs_on"),
            # The places on its node a session here is shown besides its own
            # project: a share it works with. A session's view is built from
            # what it is given (bb-session), so a share mounted on the
            # node is out of it unless it is named here, by whoever may set
            # the project's node.
            "sees": _sees_of(rec),
            # Addresses a session here may still reach where its node keeps
            # each session to its own project's network: a machine or
            # one port on it, named by the operator so a project need not be
            # made to read another for its sessions to reach a service, each
            # on the project's nodes it names, every one when it names none.
            # devapp.session_net_own hands them on.
            "reaches": _reaches_of(rec),
            # What `aerie build` / `aerie test` run there, and the globs whose
            # matches come back into dist/.
            "build": str(rec.get("build") or "")[:500],
            "test": str(rec.get("test") or "")[:500],
            "outputs": [str(g)[:200] for g in (rec.get("outputs") or [])
                        if str(g)][:16] if isinstance(rec.get("outputs"), list) else [],
            # Anything unrecognized reads as auto, for the same reason an
            # unknown model reads as "leave as is": a hand-edited file must
            # not lock a session out of the notebook by typo.
            # What a session may do with git's network half:
            # push its own branch, and push to main. Enforced where the
            # controller runs git (the relay) and read by a session with
            # aerie git policy; a local commit or merge cannot be forbidden.
            "gitpol": {k: ((rec.get("gitpol") or {}).get(k)
                           if isinstance(rec.get("gitpol"), dict)
                           and (rec.get("gitpol") or {}).get(k) in GITPOL_KEY_MODES[k] else GITPOL_DEFAULT[k])
                       for k in GITPOL_KEYS},
            # ...and on the git host, over what its token allows.
            "forgepol": {k: ((rec.get("forgepol") or {}).get(k)
                             if isinstance(rec.get("forgepol"), dict)
                             and (rec.get("forgepol") or {}).get(k) in GITPOL_MODES else v)
                         for k, v in FORGEPOL_DEFAULT.items()},
            "gate": {k: ((rec.get("gate") or {}).get(k)
                         if isinstance(rec.get("gate"), dict)
                         and gate_ok(k, (rec.get("gate") or {}).get(k)) else "auto")
                     for k in GATE_KINDS},
            # The dials this repository sets apart from its project;
            # every other reads the project's.
            "overrides": _overrides_of(rec),
            # Whether a SESSION may rebuild this project's dev instance,
            # and it is a real grant rather than a nicety: a rebuild runs the
            # project's own Dockerfile and brings the container up, on the
            # node's daemon. `deny` by default; `auto` for a project whose
            # whole loop is "change it, rebuild it, look at it"; `ask` puts
            # the reason in front of a person, who allows one rebuild.
            # Creating, removing and Up/Down are not on this dial at all:
            # those are docker-write, which a session never has.
            "devbuild": _devbuild(rec.get("devbuild")),
            # Whether a session may make, start, stop and remove this
            # project's VMs, read as devbuild is: `deny` by
            # default, `ask` puts each in front of a person, `auto` lets it.
            "makevms": _devbuild(rec.get("makevms")),
            # Whether a session may deploy to and roll back this space's
            # Kubernetes environments, read as devbuild is:
            # `deny` by default, `ask` puts each in front of a person, `auto`
            # lets it; an environment marked production asks whatever it says.
            "kube": _devbuild(rec.get("kube")),
            # Whether a session may apply its space's Discord layout,
            # read as kube is; a change that removes, changes a permission or
            # reaches members asks a person whatever it says.
            "discord": _devbuild(rec.get("discord")),
            # Whether a session may add a tool pack from the vetted catalog:
            # `ask` by default puts it to a person who may
            # curate, `auto` adds it at the index's pin, `deny` refuses.
            "installpacks": rec.get("installpacks") if rec.get("installpacks") in DEVBUILD_MODES else "ask",
            # Whether a session may set a schedule of one of the space's
            # named actions (spaceschedules.py): `ask` by default puts it
            # to the space's owner, each run held to the action's own dial.
            "schedules": rec.get("schedules") if rec.get("schedules") in DEVBUILD_MODES else "ask",
            "vm_caps": _vm_caps(rec.get("vm_caps")),
            # Where `aerie test` runs the tests, one of TESTS_IN. On the node
            # unless the project says otherwise: an image built to ship
            # carries no tests, and a run inside one found none and reported
            # success. "only" makes a down instance a refusal that
            # names it, with nothing run on the node. Per project because
            # only a project with a compose file has a container to run in.
            "tests_in": _tests_in(rec),
            # During a test run, a change asked for: one of TEST_CHANGE.
            "test_change": rec.get("test_change") if rec.get("test_change") in TEST_CHANGE else "wait",
            # May compute on the node's NVIDIA card: one of GPU.
            "gpu": rec.get("gpu") if rec.get("gpu") in GPU else "on",
            # Agents may: Report AerieOS bugs. Off takes `aerie report` and
            # the rule that points at it away from this project's sessions.
            "report": "deny" if rec.get("report") == "deny" else "auto",
            # Agents may: Sign a build, one of SIGN_MODES (aerie sign).
            "sign": rec.get("sign") if rec.get("sign") in SIGN_MODES else "ask",
            # Agents may: Manage signing keys, one of SIGN_MODES: a new
            # generated key or a package mapped to a key.
            "keys": rec.get("keys") if rec.get("keys") in SIGN_MODES else "ask",
            # Agents may: Tag and publish a release, one of SIGN_MODES (bb
            # version release): the tag and the forge's release, made on the
            # controller with the project's own credentials, which no session
            # holds. Ask by default.
            "release": rec.get("release") if rec.get("release") in SIGN_MODES else "ask",
            # Agents may: Use a lent PC, one of SIGN_MODES (aerie pc):
            # the verbs a person's Windows companion lends this
            # project. Deny by default: it is somebody's own machine.
            "pc": rec.get("pc") if rec.get("pc") in SIGN_MODES else "deny",
            # How long a capture (a reel's sheet, an emulator shot) stays in
            # dist/ before the Artifacts tab's sweep removes it. By
            # age and never by need: two sessions on one project may each
            # be reading a reel the other made. 0 keeps them.
            "capture_days": _capture_days(rec.get("capture_days")),
            "snapshot_days": _snapshot_days(rec.get("snapshot_days")),
            # Releases: whether a fixed bug with no changelog line and
            # no reason refuses a release or goes out with it said, and the
            # table of what each of a release's files is for, put over its
            # notes unless switched off.
            "release_gate": "warn" if rec.get("release_gate") == "warn" else "refuse",
            "files_table": rec.get("files_table") is not False,
            "files": _files(rec.get("files")),
            # How many dev builds of each kind the Artifacts tab keeps in
            # dist/ before it removes the older; 0 keeps them all.
            "dev_keep": _dev_keep(rec.get("dev_keep")),
            # What this project's sessions may read for debugging, by an
            # administrator's grant: the machine logs
            # of these nodes, and the controller's diagnostics. Per project,
            # not per node: a node's tick reached every project on it.
            "log_from": _log_from(rec),
            "diag": rec.get("diag") is True,
            # Gradle builds on the node's own disk rather than the projects
            # share: a build folder emptied on NFS while the daemon
            # holds a file in it keeps a .nfs file and will not go. On unless
            # the project says otherwise.
            "build_local": rec.get("build_local") is not False}


def _log_from(rec):
    """The node ids this project's sessions may read machine logs from."""
    got = rec.get("log_from") if isinstance(rec.get("log_from"), list) else []
    out = []
    for n in got:
        n = str(n or "")[:40]
        if n and n not in out:
            out.append(n)
    return out[:32]


def debug_changed(project, req):
    """Whether the dialog's debug grants differ from the stored ones: the
    dialog sends every field on every save, and only a change is gated."""
    cur = get(project) or {}
    return (("log_from" in req and _log_from({"log_from": req.get("log_from")}) != cur.get("log_from"))
            or ("diag" in req and (req.get("diag") is True) != cur.get("diag")))


CAPTURE_DAYS = 7
# How many days of the project's daily snapshots are kept, 0 for none:
# what a node gone wrong through its synced copy can be undone from.
SNAPSHOT_DAYS = 14
DEV_KEEP = 3


def _dev_keep(v):
    """A whole number of builds, 0 to 99; anything else is the default."""
    try:
        n = int(v)
    except (TypeError, ValueError):
        return DEV_KEEP
    return n if 0 <= n <= 99 else DEV_KEEP


FILES_MOST = 40


def _files(v):
    """A release's files described: [{name, what}], a name being a
    file's name with @VER@ for the version or * for any run of characters."""
    out = []
    for r in v if isinstance(v, list) else []:
        if not isinstance(r, dict):
            continue
        name = " ".join(str(r.get("name") or "").split())[:160]
        what = " ".join(str(r.get("what") or "").split())[:400]
        if name and not any(o["name"] == name for o in out):
            out.append({"name": name, "what": what})
    return out[:FILES_MOST]


def _snapshot_days(v):
    """A whole number of days, 0 to 3650; anything else is the default."""
    try:
        n = int(v)
    except (TypeError, ValueError):
        return SNAPSHOT_DAYS
    return n if 0 <= n <= 3650 else SNAPSHOT_DAYS


def _capture_days(v):
    """A whole number of days, 0 to 365; anything else is the default."""
    try:
        n = int(v)
    except (TypeError, ValueError):
        return CAPTURE_DAYS
    return n if 0 <= n <= 365 else CAPTURE_DAYS


def _tests_in(rec):
    """One of TESTS_IN, from the file; anything else is the default, "node"."""
    v = rec.get("tests_in")
    return v if v in TESTS_IN else "node"


def _devbuild(v):
    """One of DEVBUILD_MODES; anything else reads as `deny`."""
    return v if v in DEVBUILD_MODES else "deny"


def get(project):
    raw = _load()["projects"]
    return _over(project, _clean(raw.get(project)), raw)


# How a project of each shape runs its tests, in the order a tree is asked.
# The command is never WRITTEN anywhere: the record stays exactly what the
# operator typed, and this answers when that is empty, so `aerie test` on a
# project nobody has configured runs the thing that project obviously runs,
# and the settings field shows it as the placeholder it would use.
#
# Tests only. "Run the tests" has one conventional answer per ecosystem;
# "build" does not (which target, which flavor, which of an Android
# project's four), so `aerie build` still refuses and says so rather than
# guessing at somebody's release variant.
def all_projects(workspace=None):
    """Every project's pair, for the status payload. Cheap (one small file,
    no subprocess), which is what lets this ride the poll at all.

    `workspace` is accepted and unused: the status poll passes it.
    """
    d = _load()["projects"]
    out = {k: _over(k, _clean(v), d) for k, v in d.items() if isinstance(k, str)}
    # ...and every repository of a project with no record of its own yet (one
    # made into it), which reads the project's settings all the same.
    if _rp():
        # ...reached through a project's record or any of its repositories'
        # (a dial set in a notebook leaves the project with no
        # record of its own).
        seen = set()
        keys = [k if _rp()[2](k) else _rp()[0](k) for k in list(d)]
        if _keys:
            with contextlib.suppress(Exception):                # a registry that cannot answer adds none
                keys += list(_keys())
        for key in keys:
            if not key or key in seen:
                continue
            seen.add(key)
            for m in _rp()[1](key):
                if m not in out:
                    out[m] = _over(m, _clean({}), d)
    return out


def _agent_default(rec):
    """The coding agent a project's Start names: a live agent's id it does
    not switch off; when it names none (or one it switched off), the first
    of the table's it leaves on; "" where no agent is installed, since none
    comes with AerieOS and Start then names none."""
    a = agents.get(rec.get("agent_default"))
    off = _agents_off(rec)
    if a and a.id not in off:
        return a.id
    d = agents.default()
    return next((x.id for x in agents.live() if x.id not in off), d.id if d else "")


# A person's sessions of one agent on one project at once, unless
# the project says otherwise: at most agents.MAX_SLOTS.
AGENT_SLOTS = 3


def _agent_slots(rec):
    """How many slots of one agent a person may have on the project: 1 to
    agents.MAX_SLOTS, AGENT_SLOTS when it names none."""
    v = rec.get("agent_slots")
    return v if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= agents.MAX_SLOTS else AGENT_SLOTS


def _agents_off(rec):
    """The coding agents switched off for a project, as stored: ids of the
    agent table's, in its order. One agent stays on: a list that would
    leave no live agent is read with the table's first live one left out
    of it."""
    got = rec.get("agents_off") if isinstance(rec.get("agents_off"), list) else []
    off = [a.id for a in agents.rows() if a.id in {str(x) for x in got}]
    live = [a.id for a in agents.live()]
    if live and all(i in off for i in live):
        off.remove(live[0])
    return off


def _toolchain_names(rec, key):
    """A list of toolchain names as stored: a catalog name's characters
    (android:<package> included, and a skill left off as PACK;NAME), at most
    256, in the order given."""
    got = rec.get(key) if isinstance(rec.get(key), list) else []
    out = []
    for n in got:
        n = str(n or "").strip()[:80]
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9:;._-]*", n) and n not in out:
            out.append(n)
    return out[:256]


def _reads_of(rec):
    """The projects this one reads, as stored: names that could be a
    project directory, at most 16, in the order given."""
    got = rec.get("reads") if isinstance(rec.get("reads"), list) else []
    out = []
    for n in got:
        n = str(n or "").strip()[:80]
        if n and "/" not in n and not n.startswith(".") and n not in out:
            out.append(n)
    return out[:16]


def reads_changed(project, reads):
    """Whether `reads`, as the dialog sends it, names other projects than the
    ones stored: the dialog sends every field on every save."""
    got = reads if isinstance(reads, list) else str(reads).split(",")
    # By project, as the setter keeps them: a repository named is its
    # project, and the project itself is never one it reads.
    home = (lambda r: r if _rp()[2](r) else (_rp()[0](r) or r)) if _rp() else (lambda r: r)
    own = home(project)
    want = sorted({home(r) for r in _reads_of({"reads": got})} - {project, own})
    return want != sorted({home(r) for r in (get(project) or {}).get("reads") or []})


def sees_changed(project, sees):
    """Whether `sees`, as the dialog sends it, is another list than the one
    stored: the dialog sends every field on every save."""
    got = sees if isinstance(sees, list) else str(sees).split(",")
    got = [str(p).strip().rstrip("/") for p in got if str(p).strip()]
    return got != ((get(project) or {}).get("sees") or [])


def node_changed(project, req):
    """Whether the node fields the dialog sent name another node set than
    the one stored: the dialog sends every field on every save, and a user
    changing their commit name was refused over the node riding along
    unchanged."""
    cur = get(project) or {}
    want = {"node": req.get("node") if "node" in req else cur.get("node"),
            "nodes": req.get("nodes") if "nodes" in req else cur.get("nodes")}
    # The primary on its own as well as the set: moving the primary onto a
    # node already in the set is a move (seen on the dev instance, 5 Oct).
    return (str(want["node"] or "")[:40] != str(cur.get("node") or "")[:40]
            or _nodes_of(want) != _nodes_of(cur))

def _hosts_of(rec):
    """The hosting nodes a project's containers may also go to, as stored:
    node ids, at most 16, in the order given."""
    got = rec.get("hosts") if isinstance(rec.get("hosts"), list) else []
    out = []
    for n in got:
        n = str(n or "").strip()[:40]
        if n and n not in out:
            out.append(n)
    return out[:16]


def hosts_changed(project, hosts):
    """Whether `hosts`, as the dialog sends it, names other nodes than the
    ones stored."""
    got = hosts if isinstance(hosts, list) else str(hosts).split(",")
    return _hosts_of({"hosts": got}) != ((get(project) or {}).get("hosts") or [])


def _nodes_of(rec):
    """The project's node set, primary (`node`) first, then the rest of its
    `nodes` list."""
    primary = str(rec.get("node") or "")[:40]
    more = rec.get("nodes") if isinstance(rec.get("nodes"), list) else []
    out = [primary] if primary else []
    for n in more:
        n = str(n or "")[:40]
        if n and n not in out:
            out.append(n)
    return out[:16]


# A place on a node, as bb-session takes one: plain characters, from the
# top, and nothing of the system's own, which the helper refuses whatever
# the settings say. The first names here are the ones it keeps.
SEES = re.compile(r"(?:/[A-Za-z0-9._-]{1,80}){1,12}")
SEES_NEVER = ("bin", "boot", "dev", "etc", "home", "lib", "lib32", "lib64", "libx32",
              "lost+found", "nix", "opt", "proc", "root", "run", "sbin", "snap", "sys",
              "tmp", "usr", "var", "workspace")
SEES_MAX = 8


def sees_problem(path):
    """Why `path` is not a place a project could be shown, or ""."""
    if not SEES.fullmatch(path) or ".." in path.split("/"):
        return (f"{path} is not a place on a node: a path from the top, in letters, "
                f"digits, dots, dashes and underscores")
    if path.split("/")[1] in SEES_NEVER:
        return (f"{path} is the machine's own or AerieOS's: a space is shown a share "
                f"or a disk mounted on its node, like /mnt/media")
    return ""


def _sees_of(rec):
    """The places this project sees, as stored: the ones that could be a
    place, at most SEES_MAX, in the order given."""
    got = rec.get("sees") if isinstance(rec.get("sees"), list) else []
    out = []
    for p in got:
        p = str(p or "").strip().rstrip("/")
        if p and p not in out and not sees_problem(p):
            out.append(p)
    return out[:SEES_MAX]


REACH = re.compile(r"((?:\d{1,3}\.){3}\d{1,3})(?::(\d{1,5}))?")
REACH_MAX = 16


def reaches_problem(entry):
    """Why `entry` is not an address a session could be let reach, or ""."""
    m = REACH.fullmatch(entry)
    if not m:
        return (f"{entry} is not an address: an IPv4 address, or one with a port "
                "(192.168.1.20 or 192.168.1.20:8080); a name or a range is not taken")
    parts = [int(x) for x in m.group(1).split(".")]
    if any(x > 255 for x in parts):
        return f"{entry} is not an address: each part is 0 to 255"
    if parts[0] in (0, 127) or parts[0] >= 224:
        return f"{entry} is not a machine a session can be let reach (this machine, multicast or reserved)"
    if parts[:2] == [10, 231]:            # SESSNET_CIDR, the agent's
        return f"{entry} is in the range sessions themselves are addressed from"
    if m.group(2) and not 1 <= int(m.group(2)) <= 65535:
        return f"{entry}: a port is 1 to 65535"
    return ""


def _reach_entry(e):
    """{"addr", "nodes"} from what is stored or sent: a dict, or a bare
    address, which applies on every node of the project."""
    if isinstance(e, dict):
        addr = str(e.get("addr") or "").strip()
        nodes = e.get("nodes") if isinstance(e.get("nodes"), list) else []
    else:
        addr, nodes = str(e or "").strip(), []
    return {"addr": addr, "nodes": sorted({str(n).strip()[:40] for n in nodes if str(n).strip()})[:16]}


def _reaches_of(rec):
    """The addresses this project's sessions may reach, as stored: one entry
    per address, its nodes merged."""
    got = rec.get("reaches") if isinstance(rec.get("reaches"), list) else []
    out = {}
    for e in got:
        e = _reach_entry(e)
        if not e["addr"] or reaches_problem(e["addr"]):
            continue
        if e["addr"] in out:
            have = out[e["addr"]]["nodes"]
            out[e["addr"]]["nodes"] = [] if not have or not e["nodes"] else sorted(set(have) | set(e["nodes"]))
        else:
            out[e["addr"]] = e
    return list(out.values())[:REACH_MAX]


def reaches_changed(project, reaches):
    """Whether `reaches`, as the dialog sends it, is another list than the
    one stored: the dialog sends every field on every save."""
    got = reaches if isinstance(reaches, list) else str(reaches).split(",")
    return _reaches_of({"reaches": got}) != ((get(project) or {}).get("reaches") or [])


def reaches_on(project, node):
    """The addresses this project's sessions on `node` may reach."""
    return [e["addr"] for e in (get(project) or {}).get("reaches") or []
            if not e["nodes"] or node in e["nodes"]]


def set_prefs(project, scope=None, **kw):
    """Change any of one project's settings; None leaves it, "" clears it.
    For a repository in a project, what the project holds (GROUP_FIELDS) is
    written to the project and the rest to the repository, but for
    the dials (OVERRIDABLE and the gates): from a notebook
    (no `scope`, or "repository") a dial lands on the repository as its
    own override, and "inherit" takes the override away; from the
    project's own door (`scope` "project") the dials land on the project,
    as its defaults for every repository."""
    key = _rp()[0](project) if _rp() and project else ""
    if not key:
        return _set_prefs(project, **_no_inherit(kw))
    to_project = scope == "project"
    # A gate of the space's, saved from a repository's door, is the space's.
    if not to_project and isinstance(kw.get("gate"), dict):
        space = {k: v for k, v in kw["gate"].items() if k not in REPO_GATES and v != INHERIT}
        kw = kw | {"gate": {k: v for k, v in kw["gate"].items() if k in REPO_GATES}}
        if space:
            got = _set_prefs(key, gate=space)
            if got.get("error"):
                return got
    dial = lambda k: k in OVERRIDABLE or k in _dict_dials()            # noqa: E731
    mine = {k: v for k, v in kw.items() if (k not in GROUP_FIELDS or dial(k)) and not (to_project and dial(k))}
    theirs = {k: v for k, v in kw.items() if v is not None and ((k in GROUP_FIELDS and not dial(k)) or (to_project and dial(k)))}
    if theirs:
        got = _set_prefs(key, **_no_inherit(theirs))
        if got.get("error"):
            return got
    if not to_project:
        # The repository's own: a value is its override, inherit lifts it.
        over = {}
        for k in OVERRIDABLE:
            v = mine.pop(k, None)
            if v is None:
                continue
            if v == INHERIT:
                over[k] = False
            else:
                mine[k] = v
                over[k] = True
        for d in _dict_dials():
            parts = mine.get(d)
            if not isinstance(parts, dict):
                continue
            kept = {}
            for k, v in parts.items():
                if v == INHERIT:
                    over[f"{d}.{k}"] = False
                else:
                    kept[k] = v
                    over[f"{d}.{k}"] = True
            mine[d] = kept
        if over:
            mine["overrides"] = over
    got = _set_prefs(project, **mine)
    return got if got.get("error") else get(project) | {"ok": True, "project": project}


def _no_inherit(kw):
    """`kw` with "inherit" read as nothing to change: a project, or a
    repository in none, has nothing to inherit from."""
    out = {}
    for k, v in kw.items():
        if k in DIAL_DEFAULTS and v == INHERIT:
            continue
        if k in _dict_dials() and isinstance(v, dict):
            v = {gk: gv for gk, gv in v.items() if gv != INHERIT}
        out[k] = v
    return out


def _set_prefs(project, node=None, nodes=None, hosts_off=None, build=None, test=None,
              outputs=None, gate=None, gitpol=None, forgepol=None,
              devbuild=None, tests_in=None, test_node=None, report=None, workspace=None, sign=None, keys=None,
              test_change=None, capture_days=None, reads=None, sees=None, gpu=None, dev_keep=None,
              snapshot_days=None, release_gate=None, files_table=None, files=None,
              release=None, log_from=None, diag=None, build_local=None, reaches=None, hosts=None,
              pc=None, tc_off=None, packs_on=None, makevms=None, kube=None, discord=None, vm_caps=None, installpacks=None, schedules=None, agents_off=None,
              agent_default=None, agent_slots=None, overrides=None):
    """Change any of one project's settings; None leaves it, "" clears it.
    `overrides` is {dial name: True to set it apart from the project,
    False to inherit again}."""
    if not project:
        return {"error": "no space"}
    with _lock:
        d = _load()
        cur = _clean(d["projects"].get(project))
        if overrides is not None:
            if not isinstance(overrides, dict):
                return {"error": "overrides is {dial: true|false}"}
            have = set(cur["overrides"])
            ok = set(OVERRIDABLE) | _dial_parts()
            for k, on in overrides.items():
                if k not in ok:
                    return {"error": f"not a dial a repository may set apart: {k}"}
                (have.add if on else have.discard)(k)
                # Lifted, the value goes back to its default too, so a
                # record read as one from before the list (the stored
                # value alone) does not bring the override back.
                if not on:
                    dial_name, _, part = k.partition(".")
                    if part and dial_name in _dict_dials():
                        cur[dial_name][part] = _dict_dials()[dial_name][1](part)
                    else:
                        cur[k] = DIAL_DEFAULTS[k]
            cur["overrides"] = sorted(have)
        if nodes is not None:
            got = nodes if isinstance(nodes, list) else str(nodes).split(",")
            cur["nodes"] = [str(n).strip()[:40] for n in got if str(n).strip()][:16]
            # The primary is the first of the set unless `node` says which.
            if node is None and cur["nodes"] and cur["node"] not in cur["nodes"]:
                cur["node"] = cur["nodes"][0]
        if node is not None:
            cur["node"] = str(node)[:40]
            if cur["node"] and cur["node"] not in cur["nodes"]:
                cur["nodes"] = [cur["node"]] + cur["nodes"]
        if agents_off is not None:
            got = agents_off if isinstance(agents_off, list) else [x for x in str(agents_off).split(",") if x]
            bad = [x for x in got if x not in {a.id for a in agents.rows()}]
            if bad:
                return {"error": f"agents_off names coding agents, not {', '.join(map(str, bad))}"}
            # Where none is installed there is none to leave on: no coding agent comes with AerieOS.
            if agents.live() and all(a.id in got for a in agents.live()):
                return {"error": f"one coding agent stays on for {project}: leave at least one ticked"}
            cur["agents_off"] = _agents_off({"agents_off": got})
        if agent_default is not None and (agent_default or agents.live()):
            a = agents.get(str(agent_default or agents.default_id()))
            if not a:
                return {"error": f"agent_default is one of {', '.join(x.id for x in agents.live())}, not {agent_default}"}
            if a.id in cur["agents_off"]:
                return {"error": f"{a.name} is switched off for {project}: allow it before making it the one Start opens"}
            cur["agent_default"] = a.id
        if agent_slots is not None:
            try:
                n = int(agent_slots)
            except (TypeError, ValueError):
                n = 0
            if not 1 <= n <= agents.MAX_SLOTS:
                return {"error": f"agent_slots is 1 to {agents.MAX_SLOTS}, not {agent_slots}"}
            cur["agent_slots"] = n
        # An agent switched off is no longer the one Start opens.
        if cur.get("agent_default") in cur["agents_off"]:
            cur["agent_default"] = _agent_default({"agents_off": cur["agents_off"]})
        for key, val in (("tc_off", tc_off), ("packs_on", packs_on)):
            if val is not None:
                got = val if isinstance(val, list) else str(val).split(",")
                cur[key] = _toolchain_names({key: [str(x).strip() for x in got]}, key)
        if reads is not None:
            got = reads if isinstance(reads, list) else str(reads).split(",")
            # By project: a repository named is read as the project
            # it is in now, so a later move changes nobody's reads.
            if _rp():
                home = lambda r: r if _rp()[2](r) else (_rp()[0](r) or r)  # noqa: E731
                own = home(project)
                got = list(dict.fromkeys(home(r) for r in _reads_of({"reads": got})))
                cur["reads"] = [r for r in got if r not in (project, own)]
            else:
                cur["reads"] = [r for r in _reads_of({"reads": got}) if r != project]
        if sees is not None:
            got = sees if isinstance(sees, list) else str(sees).split(",")
            got = [str(p).strip().rstrip("/") for p in got if str(p).strip()]
            for p in got:
                if sees_problem(p):
                    return {"error": sees_problem(p)}
            if len(set(got)) > SEES_MAX:
                return {"error": f"a space is shown {SEES_MAX} places at most, not {len(set(got))}"}
            cur["sees"] = _sees_of({"sees": got})
        if reaches is not None:
            got = reaches if isinstance(reaches, list) else str(reaches).split(",")
            got = [_reach_entry(e) for e in got]
            got = [e for e in got if e["addr"]]
            for e in got:
                if reaches_problem(e["addr"]):
                    return {"error": reaches_problem(e["addr"])}
            if len({e["addr"] for e in got}) > REACH_MAX:
                return {"error": f"a space's sessions may be let reach {REACH_MAX} addresses at most, "
                                 f"not {len({e['addr'] for e in got})}"}
            cur["reaches"] = _reaches_of({"reaches": got})
        if build is not None:
            cur["build"] = str(build)[:500].strip()
        if test is not None:
            cur["test"] = str(test)[:500].strip()
        if outputs is not None:
            got = outputs if isinstance(outputs, list) else str(outputs).split(",")
            cur["outputs"] = [str(g).strip()[:200] for g in got if str(g).strip()][:16]
        if gitpol is not None:
            if not isinstance(gitpol, dict):
                return {"error": "gitpol is {push|main: allow|deny, scan: hold|off}"}
            for k, v in gitpol.items():
                if k not in GITPOL_KEYS:
                    return {"error": f"not a git policy: {k}; one of {', '.join(GITPOL_KEYS)}"}
                if v not in GITPOL_KEY_MODES[k]:
                    return {"error": f"{k}: {' or '.join(GITPOL_KEY_MODES[k])}, not {v}"}
                cur["gitpol"][k] = v
        if forgepol is not None:
            if not isinstance(forgepol, dict):
                return {"error": "forgepol is {ability: allow|deny}"}
            for k, v in forgepol.items():
                if k not in FORGEPOL_DEFAULT:
                    return {"error": f"not an ability on the git host: {k}; one of {', '.join(FORGEPOL_DEFAULT)}"}
                if v not in GITPOL_MODES:
                    return {"error": f"{k}: allow or deny, not {v}"}
                if k in FORGEPOL_FIXED and v != "allow":
                    return {"error": f"{k} has no switch here: {FORGEPOL_FIXED[k]}"}
                cur["forgepol"][k] = v
        if gate is not None:
            if not isinstance(gate, dict):
                return {"error": "gate is {roadmap|bugs|rules: auto|ask|deny}"}
            for k, v in gate.items():
                if k not in GATE_KINDS:
                    return {"error": f"not a gate: {k}; one of {', '.join(GATE_KINDS)}"}
                if not gate_ok(k, v):
                    return {"error": f"{k}: one of {', '.join(GATE_MODES + GATE_EXTRA.get(k, ()))}, not {v}"}
                cur["gate"][k] = v
        if devbuild is not None:
            mode = devbuild
            if mode not in DEVBUILD_MODES:
                return {"error": f"devbuild is one of {', '.join(DEVBUILD_MODES)}, "
                                 f"not {devbuild}"}
            cur["devbuild"] = mode
        if makevms is not None:
            if makevms not in DEVBUILD_MODES:
                return {"error": f"makevms is one of {', '.join(DEVBUILD_MODES)}, not {makevms}"}
            cur["makevms"] = makevms
        if kube is not None:
            if kube not in DEVBUILD_MODES:
                return {"error": f"kube is one of {', '.join(DEVBUILD_MODES)}, not {kube}"}
            cur["kube"] = kube
        if discord is not None:
            if discord not in DEVBUILD_MODES:
                return {"error": f"discord is one of {', '.join(DEVBUILD_MODES)}, not {discord}"}
            cur["discord"] = discord
        if installpacks is not None:
            if installpacks not in DEVBUILD_MODES:
                return {"error": f"installpacks is one of {', '.join(DEVBUILD_MODES)}, not {installpacks}"}
            cur["installpacks"] = installpacks
        if schedules is not None:
            if schedules not in DEVBUILD_MODES:
                return {"error": f"schedules is one of {', '.join(DEVBUILD_MODES)}, not {schedules}"}
            cur["schedules"] = schedules
        if vm_caps is not None:
            if not isinstance(vm_caps, dict):
                return {"error": "vm_caps is {count, vcpus, mem_mb, disk_gb}"}
            caps = dict(cur["vm_caps"])
            for k, x in vm_caps.items():
                if k not in VM_CAPS:
                    return {"error": f"not a VM limit: {k}; one of {', '.join(VM_CAPS)}"}
                if not isinstance(x, int) or isinstance(x, bool) or not 0 <= x <= VM_CAPS_MAX[k]:
                    return {"error": f"{k} is a whole number from 0 to {VM_CAPS_MAX[k]}, not {x}"}
                caps[k] = x
            cur["vm_caps"] = caps
        if sign is not None:
            if sign not in SIGN_MODES:
                return {"error": f"sign is one of {', '.join(SIGN_MODES)}, not {sign}"}
            cur["sign"] = sign
        if keys is not None:
            if keys not in SIGN_MODES:
                return {"error": f"keys is one of {', '.join(SIGN_MODES)}, not {keys}"}
            cur["keys"] = keys
        if release is not None:
            if release not in SIGN_MODES:
                return {"error": f"release is one of {', '.join(SIGN_MODES)}, not {release}"}
            cur["release"] = release
        if pc is not None:
            if pc not in SIGN_MODES:
                return {"error": f"pc is one of {', '.join(SIGN_MODES)}, not {pc}"}
            cur["pc"] = pc
        if report is not None:
            if report not in REPORT_MODES:
                return {"error": f"report is one of {', '.join(REPORT_MODES)}, not {report}"}
            cur["report"] = report
        if tests_in is not None:
            if tests_in not in TESTS_IN:
                return {"error": f"tests_in is one of {', '.join(TESTS_IN)}, not {tests_in}"}
            cur["tests_in"] = tests_in
        if test_node is not None:
            # One of the project's own nodes, where its tree is synced
            # and its session may run a job; "" is the session's own node.
            tn = str(test_node or "").strip()[:40]
            # A repository's are its space's: its own record holds none.
            sk = _rp()[0](project) if _rp() else ""
            sp = _clean(d["projects"].get(sk)) if sk and sk != project else {}
            if tn and tn not in _nodes_of(cur) + _nodes_of(sp) and tn not in (cur.get("node"), sp.get("node")):
                return {"error": "the test node is one of the space's nodes: add it under Node first"}
            cur["test_node"] = tn
        if test_change is not None:
            if test_change not in TEST_CHANGE:
                return {"error": f"test_change is one of {', '.join(TEST_CHANGE)}, not {test_change}"}
            cur["test_change"] = test_change
        if gpu is not None:
            if gpu not in GPU:
                return {"error": f"gpu is one of {', '.join(GPU)}, not {gpu}"}
            cur["gpu"] = gpu
        if capture_days is not None:
            try:
                n = int(capture_days)
            except (TypeError, ValueError):
                n = -1
            if not 0 <= n <= 365:
                return {"error": f"captures kept is a number of days, 0 to 365, not {capture_days}"}
            cur["capture_days"] = n
        if snapshot_days is not None:
            try:
                n = int(snapshot_days)
            except (TypeError, ValueError):
                n = -1
            if not 0 <= n <= 3650:
                return {"error": f"snapshots kept is a number of days, 0 to 3650, not {snapshot_days}"}
            cur["snapshot_days"] = n
        if release_gate is not None:
            if release_gate not in ("refuse", "warn"):
                return {"error": f"a release's owed lines refuse or warn, not {release_gate}"}
            cur["release_gate"] = release_gate
        if files_table is not None:
            cur["files_table"] = bool(files_table)
        if files is not None:
            if not isinstance(files, list):
                return {"error": "a release's files are a list of {name, what}"}
            if len(files) > FILES_MOST:
                return {"error": f"at most {FILES_MOST} files are described"}
            cur["files"] = _files(files)
        if dev_keep is not None:
            try:
                n = int(dev_keep)
            except (TypeError, ValueError):
                n = -1
            if not 0 <= n <= 99:
                return {"error": f"dev builds kept is a number of builds, 0 to 99, not {dev_keep}"}
            cur["dev_keep"] = n
        if hosts is not None:
            cur["hosts"] = _hosts_of({"hosts": hosts if isinstance(hosts, list) else str(hosts).split(",")})
        if hosts_off is not None:
            cur["hosts_off"] = _hosts_of({"hosts": hosts_off if isinstance(hosts_off, list) else str(hosts_off).split(",")})
        if log_from is not None:
            cur["log_from"] = _log_from({"log_from": log_from})
        if diag is not None:
            cur["diag"] = diag is True
        if build_local is not None:
            cur["build_local"] = build_local is not False
        # An empty pair is removed rather than stored: the file then says only
        # what somebody chose, and a project left alone leaves no trace to read
        # past when its directory is renamed or deleted.
        if (cur["node"] or cur["hosts"] or cur["hosts_off"] or cur["reads"] or cur["sees"] or cur["reaches"]
                or cur["tc_off"] or cur["packs_on"] or cur["agents_off"] or cur["agent_default"] not in ("", agents.default_id())
                or cur["agent_slots"] != AGENT_SLOTS
                or cur["log_from"] or cur["diag"]
                or not cur["build_local"]
                or cur["build"] or cur["test"] or cur["outputs"]
                or any(v != "auto" for v in cur["gate"].values())
                or cur["devbuild"] != "deny" or cur["tests_in"] != "node" or cur["test_node"]
                or cur["test_change"] != "wait" or cur["gpu"] != "on"
                or cur["report"] != "auto" or cur["capture_days"] != CAPTURE_DAYS
                or cur["snapshot_days"] != SNAPSHOT_DAYS
                or cur["release_gate"] != "refuse" or not cur["files_table"] or cur["files"]
                or cur["sign"] != "ask" or cur["keys"] != "ask" or cur["release"] != "ask"
                or cur["pc"] != "deny" or cur["installpacks"] != "ask" or cur["schedules"] != "ask"
                or cur["makevms"] != "deny" or cur["kube"] != "deny" or cur["discord"] != "deny"
                or cur["vm_caps"] != VM_CAPS
                or cur["dev_keep"] != DEV_KEEP
                or cur["overrides"]
                or cur["gitpol"] != GITPOL_DEFAULT or cur["forgepol"] != FORGEPOL_DEFAULT):
            # Stored without the all-auto gate or the default policy, so the
            # file says only what somebody chose; _clean puts the defaults
            # back on the way out.
            rec = dict(cur)
            if not cur["overrides"]:
                rec.pop("overrides", None)
            if all(v == "auto" for v in cur["gate"].values()):
                rec.pop("gate", None)
            if cur["gitpol"] == GITPOL_DEFAULT:
                rec.pop("gitpol", None)
            if cur["forgepol"] == FORGEPOL_DEFAULT:
                rec.pop("forgepol", None)
            if cur["devbuild"] == "deny":
                rec.pop("devbuild", None)
            if cur["makevms"] == "deny":
                rec.pop("makevms", None)
            if cur["kube"] == "deny":
                rec.pop("kube", None)
            if cur["discord"] == "deny":
                rec.pop("discord", None)
            if cur["installpacks"] == "ask":
                rec.pop("installpacks", None)
            if cur["schedules"] == "ask":
                rec.pop("schedules", None)
            if cur["vm_caps"] == VM_CAPS:
                rec.pop("vm_caps", None)
            if cur["tests_in"] == "node":
                rec.pop("tests_in", None)
            if not cur["test_node"]:
                rec.pop("test_node", None)
            if cur["report"] == "auto":
                rec.pop("report", None)
            if cur["sign"] == "ask":
                rec.pop("sign", None)
            if cur["keys"] == "ask":
                rec.pop("keys", None)
            if cur["release"] == "ask":
                rec.pop("release", None)
            if cur["pc"] == "deny":
                rec.pop("pc", None)
            if cur["gpu"] == "on":
                rec.pop("gpu", None)
            if cur["capture_days"] == CAPTURE_DAYS:
                rec.pop("capture_days", None)
            if cur["snapshot_days"] == SNAPSHOT_DAYS:
                rec.pop("snapshot_days", None)
            if cur["release_gate"] == "refuse":
                rec.pop("release_gate", None)
            if cur["files_table"]:
                rec.pop("files_table", None)
            if not cur["files"]:
                rec.pop("files", None)
            if cur["dev_keep"] == DEV_KEEP:
                rec.pop("dev_keep", None)
            if cur["build_local"]:
                rec.pop("build_local", None)
            if cur["agent_default"] in ("", agents.default_id()):
                rec.pop("agent_default", None)
            if cur["agent_slots"] == AGENT_SLOTS:
                rec.pop("agent_slots", None)
            for k in ("tc_off", "packs_on", "agents_off"):
                if not cur[k]:
                    rec.pop(k, None)
            d["projects"][project] = rec
        else:
            d["projects"].pop(project, None)
        write_json(FILE, d)
    # Into the repo's own config at once, so the next commit from any session
    # in it wears the name. Repo-local rather than global: two projects may be
    # two people's, and the tree is what a session's git reads.
    return {"ok": True, "project": project} | cur


def reset_debug():
    """Every project's Debug grants (machine logs, the diagnostics) taken
    off, on a controller started without DEBUG_MODE=1 (settings.reset_debug).
    How many projects had any."""
    n = 0
    with _lock:
        d = _load()
        for rec in d["projects"].values():
            if isinstance(rec, dict) and (rec.get("log_from") or rec.get("diag")):
                rec.pop("log_from", None)
                rec.pop("diag", None)
                n += 1
        if n:
            write_json(FILE, d)
    return n


def forget(project):
    """Drop a project's pair, for a project being deleted."""
    with _lock:
        d = _load()
        if d["projects"].pop(project, None) is not None:
            write_json(FILE, d)


# ---- a session fills in the build, test and outputs fields ------------------
# The three fields a session can know better than anybody: it has read the
# tree. What it may do with them is the project's fourth gate (roadmap #27's
# shape): auto lands the write, ask holds it for the operator on the notebook,
# deny refuses it with a sentence to quote. Only these three: the node, the
# policy and the gates themselves stay the operator's, since a session that
# could loosen its own gate has no gate.
SESSION_FIELDS = ("build", "test", "outputs")


def session_set(project, **fields):
    """A session's write to build, test or outputs, through the gate."""
    import pending                                              # noqa: PLC0415
    got = {k: v for k, v in fields.items() if k in SESSION_FIELDS and v is not None}
    if not got:
        return {"error": f"nothing to set: one of {', '.join(SESSION_FIELDS)}"}
    if not pending.replaying():
        g = pending.mode(project, "settings")
        if g == "deny":
            return {"error": pending.refusal("settings")}
        if g == "ask":
            words = "; ".join(f"{k}: {v if isinstance(v, str) else ', '.join(v)}" for k, v in got.items())
            return pending.hold(project, "settings", "set", got, summary=words)
    r = set_prefs(project, **got)
    return r if r.get("error") else {"ok": True, "set": sorted(got)}


def replay(project, verb, args):
    if verb != "set":
        return {"error": f"not a settings change that can be replayed: {verb}"}
    return session_set(project, **{k: v for k, v in (args or {}).items() if k in SESSION_FIELDS})


# ---- the settings dialog's save, one call from the dashboard ------------------

# What dialog_save needs from the server, set by configure_dialog: the
# projects' directory (set_prefs reads a project's files), a dev instance
# pinned to the node it is on before its project moves
# (devapp.pin_to_current_node), a project's agent sessions ended
# (end_agents), and the sessions' networks told.
WORKSPACE = None
pin_instances = None
end_agents = None
net_nudge = None
# ...and what its asks and refusals read: a node's row and whether it only
# hosts (nodes.node, nodes.host_only), whether the node store opened,
# whether debug mode can be on at all (settings.debug_available), and the
# synced nodes told that a space's node set moved (wssync.held_changed).
node_of = None
host_only = None
nodes_up = None
debug_available = None
held_changed = None


def configure_dialog(**parts):
    unknown = sorted(k for k in parts if k not in globals())
    if unknown:
        raise TypeError(f"prefs takes nothing called {', '.join(unknown)}")
    globals().update(parts)


# The dialog's fields that are the asking account's own on the project, not
# the project's: anybody on it sets these for themselves.
def _yours():
    return ("model", "effort", "git_name", "git_email", "reply", "asks",
            *(f"{a}_{k}" for a in agents.MODELS for k in ("model", "effort")), "open_model")


# Read again with the rest when a pack comes or goes (retable): built once, a
# pack's agent had its model asked for as the space's own setting.
YOURS = _yours()


def project_changes(name, req):
    """The fields of a settings save that would change the PROJECT's own
    settings: the asker's own (YOURS) left out, and a field sent with
    the value it already has, as the dialog sends the node beside a commit
    name, not counted."""
    cur = get(name) or {}
    out = []
    for k, v in req.items():
        if k in YOURS or k in ("project", "restart"):
            continue
        if k not in cur:
            # A field the record does not keep under that name (diag,
            # log_from and the like are kept; anything else is a change).
            out.append(k)
            continue
        c = cur[k]
        if isinstance(c, list):
            got = v if isinstance(v, list) else [x.strip() for x in str(v or "").split(",")]
            same = sorted(str(x) for x in got if str(x)) == sorted(str(x) for x in c)
        elif isinstance(c, dict):
            same = isinstance(v, dict) and {kk: v.get(kk, c[kk]) for kk in c} == c
        elif isinstance(c, bool):
            same = bool(v) == c
        else:
            same = str(v if v is not None else "") == str(c if c is not None else "")
        if not same:
            out.append(k)
    return out


# ---- what a save of the dialog asks, and what it refuses ----
# The dialog sends every field on every save, so what a save asks of the
# person saving is by what it would CHANGE. Each row of SAVE_ASKS: what is
# asked, when (the change), of which nodes where it is asked of nodes, and
# the row's own refusal once the ask has passed. What is asked: "node", the
# right to place a space on each node named (a node is shared: moving a
# space onto one reaches every other space there); "owner"; a permission of
# the install by its name; or one asked of the space, "space:NAME". A row
# that asks nothing only refuses. server.py's handler walks the rows in this
# order and adds nothing of its own, and the route record's names for
# /api/prefs are read off this table (scripts/lib/routegates.py).
OWNER_ONLY = "which other spaces a space's sessions may read is set by AerieOS's owner alone"


def debug_only(req):
    """A save from the Debug page: its grants and nothing else."""
    return set(req) <= {"project", "diag", "log_from"}


def _nodes_sent(name, req):
    return "node" in req or "nodes" in req


def _nodes_change(name, req):
    return _nodes_sent(name, req) and node_changed(name, req)


def _nodes_named(name, req):
    return [req.get("node") or ""] + (req.get("nodes") if isinstance(req.get("nodes"), list) else [])


def _named(ids):
    return [(node_of(n) or {}).get("name") or n for n in ids]


def _nodes_fit(name, req):
    # A hosting-only node holds no project: its code and its sessions are
    # what the flag keeps off it (nodes.host_only).
    if not nodes_up():
        return None
    want = (req.get("nodes") if isinstance(req.get("nodes"), list) else []) + [req.get("node") or ""]
    host = _named([n for n in want if n and host_only(n)])
    if host:
        return {"error": f"{', '.join(host)} hosts containers only: no space's code "
                         "or sessions go there. Send a container to it from the "
                         "Containers page instead"}, 400
    # A disabled node is kept but not offered.
    off = _named([n for n in want if n and (node_of(n) or {}).get("state") == "disabled"])
    if off:
        return {"error": f"{', '.join(off)} is disabled on the Nodes page: Enable it there first"}, 400
    return None


def _hosts_change(name, req):
    return req.get("hosts") is not None and hosts_changed(name, req.get("hosts"))


def _hosts_named(name, req):
    return req.get("hosts") if isinstance(req.get("hosts"), list) else str(req.get("hosts")).split(",")


def _hosts_fit(name, req):
    # Only a hosting-only node is one of these: a node that holds the
    # project is in its node set already.
    if not nodes_up():
        return None
    bad = _named([n for n in _hosts_named(name, req) if str(n).strip() and not host_only(str(n).strip())])
    if bad:
        return {"error": f"{', '.join(bad)} is not a hosting-only node: a node the "
                         "space works on takes its containers already, from Nodes in its settings"}, 400
    return None


def _reads_change(name, req):
    return req.get("reads") is not None and reads_changed(name, req.get("reads"))


def _sees_change(name, req):
    return req.get("sees") is not None and sees_changed(name, req.get("sees"))


def _nodes_now(name, req):
    cur = get(name) or {}
    return [cur.get("node") or ""] + list(cur.get("nodes") or [])


def _reaches_change(name, req):
    return req.get("reaches") is not None and reaches_changed(name, req.get("reaches"))


def _reaches_fit(name, req):
    # The node's own address is not one this opens: a session's traffic
    # to its own node is judged on the way in, where only the controller
    # and the resolvers pass, and its containers are reached as its own.
    if not nodes_up():
        return None
    ids = req.get("nodes") if isinstance(req.get("nodes"), list) else (get(name) or {}).get("nodes") or []
    addr_of = {n: str(((node_of(n) or {}).get("agent") or {}).get("addr") or "") for n in ids}
    got = req.get("reaches") if isinstance(req.get("reaches"), list) else str(req.get("reaches")).split(",")
    for e in (_reach_entry(x) for x in got):
        on = e["nodes"] or ids
        own = [n for n in on if addr_of.get(n) and addr_of[n] == e["addr"].split(":")[0]]
        if own:
            return {"error": f"{e['addr']} is {_named(own[:1])[0]} itself: a session there reaches its "
                             "node's containers as its own, and nothing else on its node"}, 400
    return None


def _debug_fit(name, req):
    # Granted only where debug mode can be on at all (DEBUG_MODE=1); a
    # grant taken off is always allowed.
    if not debug_available() and (req.get("diag") is True or req.get("log_from")):
        return {"error": "the debug options are not available on this controller"}, 403
    return None


def _dial_change(key):
    return lambda name, req: req.get(key) is not None and str(req.get(key)) != get(name)[key]


def _vm_change(name, req):
    return _dial_change("makevms")(name, req) or (req.get("vm_caps") is not None and req.get("vm_caps") != get(name)["vm_caps"])


def _own_change(name, req):
    return bool(project_changes(name, req))


SAVE_ASKS = (
    # The nodes it works on: only a change is asked about.
    ("node", _nodes_change, _nodes_named, None),
    ("", _nodes_sent, None, _nodes_fit),
    # The hosting nodes its containers may also go to (hosts): naming one
    # is for whoever may set the space's node.
    ("node", _hosts_change, _hosts_named, _hosts_fit),
    # Which other spaces a session here may read: it hands one space's
    # sessions another's code and notebook, which no administrator or user
    # grants on their own say.
    ("owner", _reads_change, None, None),
    # The places on its nodes a session here is shown (sees): a share on a
    # node is every space's there.
    ("node", _sees_change, _nodes_now, None),
    # The addresses its sessions may still reach where the node filters
    # their network: a hole in a shared node's firewall.
    ("nodes-write", _reaches_change, None, _reaches_fit),
    # What its sessions may read for debugging (the machine logs of named
    # nodes, the controller's diagnostics): the debug grant's.
    ("", debug_changed, None, _debug_fit),
    ("debug", debug_changed, None, None),
    # The dial that hands a session this space's container: it lets a
    # session create one and set its env, which is Docker configuration.
    ("docker-write", _dial_change("devbuild"), None, None),
    # The tool pack dial: adding to the catalog every node shares is
    # Curate's to hand a session.
    ("curate", _dial_change("installpacks"), None, None),
    # The VM dial and the VMs' limits: a VM is a machine on a node.
    ("space:vms-write", _vm_change, None, None),
    # Deploy to Kubernetes: handing a session the space's deploys.
    ("space:deploy", _dial_change("kube"), None, None),
    # Handing a session the space's Discord server: the connection's own.
    ("space:settings", _dial_change("discord"), None, None),
    # Handing a session the space's own schedules, of what it may already do.
    ("space:settings", _dial_change("schedules"), None, None),
    # Then the rest: the space's own settings. What is the asker's own
    # here (YOURS) is anybody's on the space, and a field sent with the
    # value it has is no change.
    ("space:settings", _own_change, None, None),
)


def dialog_saved(name, req, uid):
    """dialog_save, with what follows a change: the sessions' networks told
    where the addresses they reach moved, and the synced nodes told at once
    where the space's node set or what it reads did, so a node that now
    holds it starts its first copy. What changed is read before the save.
    (payload, status)."""
    reach = _reaches_change(name, req)
    held = _nodes_change(name, req) or _reads_change(name, req)
    got = dialog_save(name, req, uid)
    if reach and not got[0].get("error"):
        net_nudge()
    if held and not got[0].get("error") and nodes_up():
        held_changed()
    return got


def dialog_save(name, req, uid):
    """A project's settings dialog saved, once server.py has let this person
    at the project, its node and its container dial: the project's own
    settings, and what is the asking account's. (payload, status)."""
    # A dev instance with no node of its own follows the project's, so a
    # node change would move its row onto a daemon that has none of it
    # while its containers carry on running where they are. They stay up
    # on purpose: an instance is removed from the Docker manager, never by
    # a setting changed somewhere else. So they keep their row too, pinned
    # to the machine they are actually on, and the manager can still stop
    # or remove them. Before the write, because afterwards the old node is
    # not recorded anywhere.
    moved = []
    moved_node = False
    if "node" in req and str(req.get("node") or "") != (get(name) or {}).get("node", ""):
        moved = pin_instances(name)
        moved_node = True
    r = set_prefs(name, scope=req.get("scope") if req.get("scope") in ("project", "repository") else None,
                  node=req.get("node"), nodes=req.get("nodes"),
                  build=req.get("build"),
                  test=req.get("test"), outputs=req.get("outputs"),
                  gate=req.get("gate"), gitpol=req.get("gitpol"), forgepol=req.get("forgepol"),
                  devbuild=req.get("devbuild"),
                  makevms=req.get("makevms"), kube=req.get("kube"), discord=req.get("discord"), vm_caps=req.get("vm_caps"), installpacks=req.get("installpacks"), schedules=req.get("schedules"),
                  tests_in=req.get("tests_in"), test_node=req.get("test_node"),
                  test_change=req.get("test_change"), gpu=req.get("gpu"),
                  report=req.get("report"), capture_days=req.get("capture_days"),
                  snapshot_days=req.get("snapshot_days"),
                  release_gate=req.get("release_gate"),
                  files_table=req.get("files_table") if isinstance(req.get("files_table"), bool) else None,
                  files=req.get("files"),
                  dev_keep=req.get("dev_keep"), sign=req.get("sign"), keys=req.get("keys"),
                  release=req.get("release"), pc=req.get("pc"),
                  reads=req.get("reads"), sees=req.get("sees"),
                  reaches=req.get("reaches"), hosts=req.get("hosts"), hosts_off=req.get("hosts_off"),
                  tc_off=req.get("tc_off"), packs_on=req.get("packs_on"),
                  agents_off=req.get("agents_off"), agent_default=req.get("agent_default"),
                  agent_slots=req.get("agent_slots"),
                  log_from=req.get("log_from"), diag=req.get("diag") if isinstance(req.get("diag"), bool) else None,
                  build_local=req.get("build_local") if isinstance(req.get("build_local"), bool) else None,
                  workspace=WORKSPACE)
    # ...and what is the ASKING ACCOUNT's rather than the project's: the
    # model and effort its sessions launch on, and the author its commits
    # here carry. Same dialog, same request, different store, because two
    # people on one project are two authors on two models and neither
    # should be able to change the other's (17 Sep).
    mine = {k: req[k] for k in YOURS if k in req}
    if mine and not r.get("error"):
        # From the space's own door, for every repository of it:
        # it wrote the first repository's alone, so a session on another
        # started on the defaults. A repository's own Settings view writes
        # that repository, its own choice over the space's.
        names = [name]
        if req.get("scope") == "project" and _rp():
            key = _rp()[0](name)
            names = list(dict.fromkeys([name, *(_rp()[1](key) or [])])) if key else [name]
        yours = None
        for n in names:
            got = set_for_user(uid, n, mine)
            if n == name:
                yours = got
        r = dict(r) | {"yours": yours}
    # The restart is asked for by the dialog, which is where the
    # operator was told what it costs, and never inferred here from the
    # change alone, because the same write happens when nothing is
    # running and there is nothing to interrupt.
    if not r.get("error") and req.get("restart"):
        r |= end_agents(name)
    if moved and not r.get("error"):
        r = dict(r) | {"pinned": moved}
    # A project on another node owns its instances somewhere else now.
    if moved_node and not r.get("error"):
        net_nudge()
    return r, (400 if r.get("error") else 200)
