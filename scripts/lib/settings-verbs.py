"""Behind `aerie settings` (cmd_settings in bb): a project's settings as the
dashboard holds them (dashboard/prefs.py), read for a session or bb-tty,
and the three a session may set (build, test, outputs), which go through
the approval queue.

The first argument is the verb, `set` or `show`, then the dashboard
directory and the project. For `set`, AERIE_SET_FIELD and AERIE_SET_VALUE are
the field and its value; for `show`, AERIE_SETTINGS_JSON=1 asks for the
record as JSON. DASHBOARD_STATE says where the dashboard's files are and
AERIE_ACCOUNT_UID which seat this session sits in.
"""
import contextlib
import json
import os
import re
import sys
from say import SAY

import dash

verb, here, proj = sys.argv[1], sys.argv[2], sys.argv[3]

# `aerie settings --json`: a document with a format number, and of a space's
# settings the fields named here and no others, each of the type said (the
# contracts' words: string, number, boolean, array, object; KEY? where only
# some answers carry it). It was the stored record as it stood, so whatever
# the store gained was printed and whatever it renamed was gone from every
# reader. A setting the record gains is printed once it is named here; one
# named is not retyped or dropped within a format
# (unit/test_settings_show.py holds the list to what is printed). Format 2
# has no discord, the space's Discord server having left the product.
JSON_FORMAT = 2
JSON_FIELDS = {
    "project": "string", "node": "string", "nodes": "array", "test_node": "string", "hosts": "array", "hosts_off": "array",
    "reads": "array", "sees": "array", "reaches": "array", "tc_off": "array", "toolchains_off": "array", "packs_on": "array",
    "packs_disabled": "array", "skills_on": "array", "skills_notes": "object", "skills_shipped": "array", "agents_off": "array", "agent_default": "string", "agent_slots": "number",
    "model": "string", "effort": "string", "build": "string", "test": "string", "outputs": "array", "build_local": "boolean",
    "gitpol": "object", "forgepol": "object", "gate": "object", "overrides": "array",
    "devbuild": "string", "makevms": "string", "kube": "string", "installpacks": "string", "schedules": "string",
    "report": "string", "sign": "string", "keys": "string", "release": "string", "pc": "string", "vm_caps": "object",
    "tests_in": "string", "test_change": "string", "gpu": "string", "release_gate": "string",
    "capture_days": "number", "snapshot_days": "number", "dev_keep": "number",
    "files_table": "boolean", "files": "array", "log_from": "array", "diag": "boolean",
    "locked": "boolean", "push": "object", "git_name": "string", "git_email": "string", "git_ready?": "boolean",
    # A repository of a space of several: the space's own beside it.
    "project_dials?": "object", "space_hosts?": "array", "repos_of?": "string", "space_repos?": "array",
}
# ...and the account's own pick for each coding agent, AGENT_model and
# AGENT_effort, a string each, whichever agents there are.
JSON_PICKS = re.compile(r"[a-z][a-z0-9-]*_(model|effort)")


def as_json(rec):
    """The document aerie settings --json prints for this record."""
    doc = {"format": JSON_FORMAT, "kind": "settings"}
    for key in JSON_FIELDS:
        k = key.rstrip("?")
        if k in rec:
            doc[k] = rec[k]
    doc.update({k: v for k, v in rec.items() if JSON_PICKS.fullmatch(k) and isinstance(v, str)})
    return doc


def set_field():
    sys.path.insert(0, here)
    import prefs, pending
    # The dashboard's own writer: a temporary of its own name, synced, and
    # the file's lock shared with the running server (statefile.py).
    import statefile
    _w = statefile.write_json
    prefs.configure(state=os.environ["DASHBOARD_STATE"], write_json=_w)
    pending.configure(state=os.environ["DASHBOARD_STATE"], write_json=_w)
    field, value = os.environ["AERIE_SET_FIELD"], os.environ["AERIE_SET_VALUE"]
    r = prefs.session_set(proj, **{field: value})
    if r.get("error"):
        print(f"{SAY} ERROR: " + r["error"], file=sys.stderr); raise SystemExit(1)
    if r.get("held"):
        from say import held as end_held
        end_held(f"held for approval: {field} for {proj} lands in its settings when the operator "
                 "approves it on the notebook; you are told on a later turn what they decided")
    else:
        print(f"set {field} for {proj}: {value}")


def push_state(state, proj):
    """{rights, auth}: rights is whether the controller granted a push at all;
    auth is "ssh", "token", "none" (an https remote with no credential) or
    "" (no origin)."""
    try:
        rights = isinstance(json.load(open(os.path.join(state, "push-rights.json"))).get(proj), dict)
    except (OSError, ValueError, AttributeError):
        rights = False
    tree = os.path.join(os.environ.get("WORKSPACE", "/workspace"), proj)
    url = helper = ""
    try:
        import subprocess
        # Read from the tree's config as a file, which evaluates nothing: a
        # session writes that config, and git run in the tree obeys what it
        # names.
        cfg = os.path.join(tree, ".git", "config")

        def conf(*ask):
            if os.path.islink(cfg) or not os.path.isfile(cfg):
                return ""
            return subprocess.run(["git", "config", "--file", cfg, "--no-includes", *ask], capture_output=True,
                                  text=True, timeout=10, check=False).stdout
        url = conf("--get", "remote.origin.url").strip()
        helper = conf("--get-all", "credential.helper")
    except (OSError, subprocess.SubprocessError):
        pass
    # A token is the controller's credential helper on the space's token
    # file: git-credential-bb now, git's own store in the form older installs
    # wrote. Counting the old form alone told every space linked since that
    # its remote had no credential, and its session that it could not push.
    auth = ("" if not url
            else "ssh" if url.startswith(("git@", "ssh://")) or (":" in url and "://" not in url)
            else "token" if "git-credential-bb" in helper or "store --file=" in helper
            else "none")
    return {"rights": rights, "auth": auth}


def _bb_owner(state):
    try:
        us = json.load(open(os.path.join(state, "users.json"))).get("users") or {}
    except (OSError, ValueError, AttributeError):
        return ""
    return next((u.get("uid") or "" for u in us.values() if isinstance(u, dict) and u.get("role") == "owner"), "")


def _owner_of(state, proj):
    try:
        rec = (json.load(open(os.path.join(state, "project-owners.json"))).get("projects") or {}).get(proj) or {}
    except (OSError, ValueError, AttributeError):
        rec = {}
    return rec.get("owner") or _bb_owner(state)


def show():
    state = os.environ["DASHBOARD_STATE"]
    prefs = dash.load("prefs", here)
    prefs.configure(state=state, write_json=lambda *a: None)
    rec = dict(prefs.get(proj) or {})
    # The projects it reads as the repositories a session reads: kept
    # by project key, which `bb -p` and a person know by its repositories'
    # names, not "beta-2".
    with contextlib.suppress(Exception):
        if prefs._rp() and rec.get("reads"):
            _of, _members, _is = prefs._rp()
            rec["reads"] = list(dict.fromkeys(t for n in rec["reads"] for t in (_members(n) if _is(n) else [n])))
    # The model, the effort and any commit-author override are the ACCOUNT's on
    # this project, not the project's (prefs.for_user): two people on one project
    # are two authors on two models. AERIE_ACCOUNT_UID names the seat; no seat means
    # nothing set, which is claude's own default.
    _mine = prefs.for_user(os.environ.get("AERIE_ACCOUNT_UID", ""), proj) if proj else {}
    rec["model"], rec["effort"] = _mine.get("model", ""), _mine.get("effort", "")
    # ...and each other agent's pair, which its launcher reads
    # at exec as Claude's reads these two.
    rec.update({k: v for k, v in _mine.items() if k.endswith(("_model", "_effort"))})
    try:
        locks = json.load(open(os.path.join(state, "locked-projects.json")))
    except (OSError, ValueError):
        locks = {}
    lk = locks.get(proj) if isinstance(locks, dict) else None
    # Locked AGAINST this seat: an administrator's lock holds
    # everybody, its owner's everybody but the owner. The owner as
    # membership.owner_of reads it: the record's, or AerieOS's owner for a
    # project from before there were owners, who is also the seat with no
    # uid of its own.
    rec["locked"] = isinstance(lk, dict) and (bool(lk.get("admin")) or (
        os.environ.get("AERIE_ACCOUNT_UID", "") or _bb_owner(state)) != _owner_of(state, proj))
    rec["project"] = proj
    # The toolchains this project's sessions may not use, whole: the
    # shipped ones switched off here, every tool pack not switched on, and
    # the pack of every coding agent switched off here.
    # bb-tty takes them out of a session's PATH and its view of the store.
    try:
        held = json.load(open(os.path.join(state, "toolpacks.json"))).get("packs") or {}
    except (OSError, ValueError, AttributeError):
        held = {}
    packs = list(held)
    # ...and a pack that does not fit this AerieOS, which is switched off
    # for every space until one that does is kept (toolpacks.disabled says
    # the same of it: its works_with does not name this build's line).
    m = re.match(r"^v?(\d+)\.(\d+)", os.environ.get("AERIE_VERSION", "").strip())
    line = f"{m.group(1)}.{m.group(2)}" if m else ""
    unfit = {n for n, r in held.items() if line and isinstance(r, dict)
             and ((r.get("manifest") or {}).get("works_with") or []) and line not in r["manifest"]["works_with"]}
    on = set(rec.get("packs_on") or [])
    # A coding agent's pack is no tool pack to switch on: it is in a
    # session's view unless the space switched that agent off.
    agents = {n for n, r in held.items() if isinstance(r, dict) and (r.get("manifest") or {}).get("pack_agent")}
    agents_off = set(rec.get("agents_off") or [])
    rec["toolchains_off"] = sorted(set(rec.get("tc_off") or []) | {p for p in packs if (p in agents_off if p in agents else p not in on)} | unfit)
    rec["packs_disabled"] = sorted(unfit)
    # The agent skills this space's sessions are given: each skill of every
    # pack switched on here that fits, as PACK:NAME:PATH (the pack's folder
    # in the store, the name a session invokes it by, its folder inside the
    # pack). bb-tty puts each among the session's agent's own skills.
    # One skill the space left off (its settings' tick beside the skill,
    # kept as PACK;NAME among tc_off: skillsshipped.off_key) is not given.
    import skillsshipped
    skills_off = skillsshipped.left_off(rec.get("tc_off"))
    rec["skills_on"] = sorted(
        f"{p}:{k['name']}:{k['path']}" for p, r in held.items()
        if isinstance(r, dict) and p in on and p not in unfit and not r.get("removed")
        for k in ((r.get("manifest") or {}).get("skills") or [])
        if isinstance(k, dict) and isinstance(k.get("name"), str) and isinstance(k.get("path"), str)
        and skillsshipped.off_key(p, k["name"]) not in skills_off)
    # ...and what each one's packager tells a session about using it here
    # (its manifest's `note`), by PACK:NAME as above: bb-tty puts it at the
    # head of the copy the session reads, marked as the packager's.
    rec["skills_notes"] = {
        f"{p}:{k['name']}": " ".join(k["note"].split())[:600] for p, r in held.items()
        if isinstance(r, dict) and p in on and p not in unfit and not r.get("removed")
        for k in ((r.get("manifest") or {}).get("skills") or [])
        if isinstance(k, dict) and isinstance(k.get("name"), str) and isinstance(k.get("note"), str) and k["note"].strip()
        and skillsshipped.off_key(p, k["name"]) not in skills_off}
    # ...and the ones AerieOS ships, by name, unless the space switched
    # them off (skillsshipped.SWITCH among its toolchains left off). That
    # name is no toolchain's, so it is not one a session's view hides.
    rec["skills_shipped"] = skillsshipped.on(rec.get("tc_off"))
    rec["toolchains_off"] = [n for n in rec["toolchains_off"] if n != skillsshipped.SWITCH and n not in skills_off]
    # Whether a push can happen at all: the rights the controller
    # granted (push-rights.json, the clone dialog's or Link to a git host),
    # and what the remote authenticates with: an ssh address carries its
    # key, an https one needs the token the controller scoped into the
    # tree's config, and one with neither is refused by git with a prompt
    # error, late. Read from the files, never by running git's network half.
    rec["push"] = push_state(state, proj)
    # The commit identity is the ACCOUNT's (users.py's git_identity), for bb-tty
    # to put in a session's environment: AERIE_ACCOUNT_UID names the seat, and no
    # seat means the owner's. Read from the store directly rather than through
    # users.py, which wants the dashboard's configure(); the shape is two fields.
    def _identity(uid):
        """(name, email, found): found says the seat matched an account at all,
        so a stale uid (a deleted account, an old tab) is not read as an
        account with no author and told to fill in a Profile it cannot open."""
        try:
            with open(os.path.join(state, "users.json")) as f:
                store = json.load(f).get("users") or {}
        except (OSError, ValueError):
            return "", "", False
        for u in store.values():
            if not isinstance(u, dict):
                continue
            if (uid and u.get("uid") == uid) or (not uid and u.get("role") == "owner"):
                pr = u.get("prefs") if isinstance(u.get("prefs"), dict) else {}
                return (str(pr.get("git_name") or pr.get("full_name") or ""),
                        str(pr.get("git_email") or pr.get("email") or ""), True)
        return "", "", False
    rec["git_name"], rec["git_email"], _found = _identity(os.environ.get("AERIE_ACCOUNT_UID", ""))
    # ...with this project's override ahead of it, field by field, the way
    # users.identity_over resolves it. So somebody whose Profile carries no email
    # can still commit here, which is the whole point of the override.
    if _mine.get("git_name"):
        rec["git_name"] = _mine["git_name"]
        _found = True
    if _mine.get("git_email"):
        rec["git_email"] = _mine["git_email"]
        _found = True
    if _found:
        rec["git_ready"] = bool(rec["git_name"] and rec["git_email"])
    if os.environ.get("AERIE_SETTINGS_JSON") == "1":
        print(json.dumps(as_json(rec)))
        raise SystemExit(0)
    print(f"{proj}:")
    # Nodes by the names the Nodes page shows: the record keeps ids,
    # which say nothing to a person or a session reading this.
    named = {}
    with contextlib.suppress(Exception):
        nodes = dash.load("nodes", here)
        nodes.db.open_readonly(state)
        named = {n["id"]: n["name"] for n in nodes.node_list(all=True)}
    # Hosting-only nodes listed under Also works on (prefs' hosts), named
    # as the dialog shows them, so a session reads it has them.
    for k in ("node", "nodes", "hosts", "reads", "sees", "model", "effort", "build", "test", "outputs", "policy", "locked",
              "toolchains_off"):
        v = rec.get(k)
        if v in (None, "", [], False):
            continue
        if k in ("node", "nodes", "hosts"):
            v = [named.get(x, x) for x in v] if isinstance(v, list) else named.get(v, v)
        if k == "hosts":
            print(f"  hosts    {', '.join(v) if isinstance(v, list) else v} (hosting only: its containers, never a session)")
            continue
        print(f"  {k:<8} {', '.join(v) if isinstance(v, list) else v}")
    # The agents' settings as the dialog names them, so a session can read
    # its own dials (the review of 26 Sep: the briefing said the refusal
    # names the setting, and nothing here showed it).
    print("  Agents' settings:")
    print(f"    While a test runs: a change asked for   {rec.get('test_change') or 'wait'}")
    print(f"    Tests run                               {rec.get('tests_in') or 'node'}")
    print(f"    Captures kept (days; 0 keeps them)      {rec.get('capture_days', 7)}")
    print(f"    Snapshots kept (days; 0 takes none)     {rec.get('snapshot_days', 14)}")
    print(f"    Dev builds kept of each (0 keeps all)   {rec.get('dev_keep', 3)}")
    # Every dial, each as it stands. The five the notebook gates are kept
    # together under `gate`, and read from the record's top they were never
    # found: the list showed two dials of seven, and a session told that
    # its save goes through Add to the design could not see that dial (two
    # reports from other projects, 29 Sep).
    for label, value, _key in prefs.dials_of(rec):
        print(f"    Agents may: {label:<28} {value}")
    # Who may move the version is version.py's policy rather than a prefs
    # dial, and an owner who set every dial above to auto still found it
    # locked (report #48): printed with them, in the dial's own words.
    try:
        version = dash.load("version", here)
        version.configure(workspace=os.environ.get("WORKSPACE", "/workspace"), state=state,
                          write_json=lambda *a: None)
        print(f"    Agents may: {'Move the version':<28} {version.policy(proj)}")
    except Exception as e:  # noqa: BLE001 (an unreadable policy is said, not a crash)
        print(f"    Agents may: {'Move the version':<28} unknown ({str(e)[:60]})")


def set_node():
    """The project's node from a shell on the controller, saved as its
    Settings page saves it. A project with containers is sent to that page:
    moving it there keeps them on the node they run on, which needs the
    running dashboard."""
    sys.path.insert(0, here)
    import prefs, dash
    # The dashboard's own writer: a temporary of its own name, synced, and
    # the file's lock shared with the running server (statefile.py).
    import statefile
    _w = statefile.write_json
    state = os.environ["DASHBOARD_STATE"]
    prefs.configure(state=state, write_json=_w)
    # The running dashboard's hooks, which a shell has none of: no container
    # to pin (one with containers is refused below), and a session or a
    # network to tell is the dashboard's next look at the setting.
    prefs.WORKSPACE = os.environ.get("WORKSPACE", "/workspace")
    prefs.pin_instances = lambda name: []
    prefs.end_agents = lambda name: {}
    prefs.net_nudge = lambda: None
    want = os.environ["AERIE_SET_VALUE"].strip()
    with contextlib.suppress(OSError, ValueError):
        if (json.load(open(os.path.join(state, "devapps.json"))) or {}).get(proj):
            sys.exit(f"{SAY} ERROR: {proj} has containers: change its node on its Settings page, "
                     "which keeps them on the machine they run on")
    nodes = dash.load("nodes", dash.beside(os.path.join(here, "nodes.py")))
    # No store yet is no node yet: the first enrollment token makes it.
    try:
        nodes.db.open_readonly(state)
        rows = nodes.node_list()
    except FileNotFoundError:
        rows = []
    hit = [n for n in rows if n.get("kind") == "agent" and n.get("state") != "retired"
           and want in (n.get("id"), n.get("name"))]
    if not hit:
        sys.exit(f"{SAY} ERROR: no node called {want}: aerie nodes lists them")
    body, code = prefs.dialog_save(proj, {"node": hit[0]["id"]}, "")
    if body.get("error"):
        sys.exit(f"{SAY} ERROR: " + body["error"])
    print(f"{proj} works on {hit[0]['name']} ({hit[0]['id']})")


{"set": set_field, "show": show, "node": set_node}[verb]()
