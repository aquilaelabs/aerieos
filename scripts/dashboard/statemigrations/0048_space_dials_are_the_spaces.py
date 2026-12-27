"""State 47 to 48: a dial for something of the space's is the space's alone.

A session runs in its space and works in every repository of it, so a
repository could set apart (override) any of the space's Agents may dials,
and one that did made the same session refused in one folder and allowed
in the next. Now only the dials that act on a repository itself are its
own to set apart: Run its container, Deploy to Kubernetes, Sign a build,
Manage signing keys, Tag and publish a release, the test run's waiting and
node, Fill in build and test, how it pushes and what its git host allows.
The others (Make VMs, Manage Discord, Set schedules, Install a tool pack,
Report AerieOS bugs, Use a lent PC, and the notebook's Add to roadmap, File
bugs, Add rules, Add to the design, Write the wiki) are one switch on the
space.

So each repository's override of one of those is taken off its record. In
a space of one repository the value it set becomes the space's, since that
was the person's setting for the space and nothing they chose changes. In
a space of several the space's value stands, and what went is said once to
every administrator, on the Notifications page, by repository, dial and the
value it had, so one that was meant can be set on the space.

The lists are written out here, as they stand at this state, and never read
from prefs.py, which moves on. Idempotent: a second run finds no such
override. Never edited once shipped (stateversion.py).
"""
import json
import re
import time
from pathlib import Path

# What a repository may still set apart, at state 48.
KEPT = {"devbuild", "kube", "sign", "keys", "release", "test_change", "test_node", "gate.settings"}
KEPT_DICTS = ("gitpol.", "forgepol.")
# The names the dials were shown by, for the notice.
SHOWN = {"makevms": "Make VMs", "discord": "Manage Discord", "schedules": "Set schedules", "installpacks": "Install a tool pack",
         "report": "Report AerieOS bugs", "pc": "Use a lent PC", "gate.roadmap": "Add to roadmap",
         "gate.bugs": "File bugs", "gate.rules": "Add rules", "gate.design": "Add to the design",
         "gate.wiki": "Write the wiki"}


def _read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(path, doc):
    tmp = Path(path).with_name(Path(path).name + ".new")
    tmp.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    tmp.replace(path)


def _kept(name):
    return name in KEPT or name.startswith(KEPT_DICTS)


def run(ctx):
    state = Path(ctx["state"])
    path = state / "claude-prefs.json"
    doc = _read(path)
    recs = doc.get("projects") if isinstance(doc, dict) else None
    if not isinstance(recs, dict):
        return
    shown = (_read(state / "projects.json") or {}).get("projects") or {}
    spaces = (_read(state / "project-repos.json") or {}).get("projects") or {}
    members = {}
    for key, sp in spaces.items() if isinstance(spaces, dict) else []:
        for m in (sp or {}).get("members") or [] if isinstance(sp, dict) else []:
            members[str(m)] = (str(key), len((sp or {}).get("members") or []))
    went, changed = [], False
    for name, rec in list(recs.items()):
        if not isinstance(rec, dict) or not isinstance(rec.get("overrides"), list):
            continue
        keep = [str(o) for o in rec["overrides"] if _kept(str(o))]
        gone = [str(o) for o in rec["overrides"] if not _kept(str(o))]
        if not gone:
            continue
        rec["overrides"] = keep
        changed = True
        label = str(((shown.get(name) or {}) if isinstance(shown, dict) else {}).get("name") or name)
        space, count = members.get(name, ("", 0))
        for o in gone:
            kind, _, part = o.partition(".")
            had = (rec.get(kind) or {}).get(part) if part and isinstance(rec.get(kind), dict) else rec.get(o)
            if space and count == 1 and isinstance(had, str) and had:
                # The space's one repository: what it set is what the person
                # set for the space, so it becomes the space's and nothing
                # they chose changes.
                srec = recs.setdefault(space, {})
                if not isinstance(srec, dict):
                    continue
                if part:
                    srec[kind] = srec[kind] if isinstance(srec.get(kind), dict) else {}
                    srec[kind][part] = had
                else:
                    srec[o] = had
                continue
            went.append(f"{label}'s {SHOWN.get(o, o)}" + (f" ({had})" if isinstance(had, str) and had else ""))
    if not changed:
        return
    _write(path, doc)
    if not went:
        return
    text = ("Agents may: a setting for something of the space's is now one switch on the space, with no "
            "repository's own. Taken off, the space's value standing: " + "; ".join(went) + ".")[:600]
    users = ((_read(state / "users.json") or {}).get("users") or {})
    for u in users.values() if isinstance(users, dict) else []:
        uid = str((u or {}).get("uid") or "")
        if (u or {}).get("role") not in ("owner", "admin") or not re.fullmatch(r"u_[0-9a-f]{8}", uid):
            continue
        f = state / "notices" / f"{uid}.json"
        rows = _read(f)
        rows = rows if isinstance(rows, list) else []
        row = {"id": f"n{time.time_ns():x}0", "at": int(time.time()), "kind": "said", "level": "info", "text": text}
        f.parent.mkdir(parents=True, exist_ok=True)
        _write(f, [row] + rows[:299])
