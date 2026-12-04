"""A space's own schedules: one of a short list of named actions on a
timetable, set by the space's agents with `aerie schedule` as its Set
schedules dial says.

An administrator's schedule is a script (schedules.py), kept out of every
session's reach, and stays so. A space's is never a script: it names an
action from ACTIONS, each something the space's agents already do by hand
under a dial of its own (rebuild its container, deploy to one of its
environments), and what it acts on. A build or a test run is not among
them: a job runs as its node's jobs account, outside every space's view, so
a command a space writes is not one a timer may run there.

The record is kept with the others (schedules.json: `project` and `space`
beside the name and the timetable), so one timer fires both and the
Schedules page lists both. A run goes through the call the action's own
verb makes and is held, at that minute, to both dials: Set schedules at
deny stops every run, the action's own at deny stops its runs, and where
the action's own asks a person, a run needs a person to have allowed the
schedule (their Allow on the bell, or their turning it on). A run never
says yes to anything: a compose file that asks for more than a person has
acknowledged is refused, as a session's own rebuild is put to a person.
A refusal is the run's result, on the bell, and the schedule stays.
"""
import re

import schedules

# The named actions: the dial each is held to with its name in a space's
# settings, what it does in words after "agents do not", and what follows
# it on the command line.
ACTIONS = {
    "rebuild": {"dial": "devbuild", "named": "Run its container", "does": "rebuild its container",
                "usage": "rebuild [CONTAINER]"},
    "deploy": {"dial": "kube", "named": "Deploy to Kubernetes", "does": "deploy to its Kubernetes environments",
               "usage": "deploy ENV [BRANCH|TAG|COMMIT]"},
}
NAMED = "Set schedules"
REF_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,119}")

prefs_get = None       # (project) -> its settings
devapp = None
devactions = None
kube = None
key_of = None          # (repository) -> its space's key
label = None           # (project) -> the name it is shown under
is_project = None
deploy = None          # (project, env, ref, principal, uid, said) -> {job} or {error}
ask = None             # phone.ask_schedule
owner = None           # (project) -> (uid, name) of the space's owner
audit = None


def configure(**given):
    globals().update(given)


def _shown(project):
    return (label(project) if label else "") or project


def _dials(project):
    """(Set schedules, {action: its own dial}) as the space's settings say now."""
    pf = (prefs_get(project) if prefs_get else None) or {}
    return pf.get("schedules") or "ask", {k: pf.get(a["dial"]) or "deny" for k, a in ACTIONS.items()}


def what(project, action, args):
    """What a schedule would do, held to the table and to what the space
    has: ({action, target, ref}, "") or (None, why)."""
    a = ACTIONS.get(action)
    if not a:
        return None, (f"a space's schedule runs one of: {', '.join(x['usage'] for x in ACTIONS.values())}; "
                      f"not {str(action)[:40] or 'nothing'}, and never a script")
    args = [str(x) for x in (args or [])]
    if action == "rebuild":
        if len(args) > 1:
            return None, f"usage: {a['usage']}"
        inst = devapp.instance_key(project, args[0]) if args else devapp.only_instance(project)
        if not inst or inst not in devapp.instances(project) or devapp.compose_file(project, inst) is None:
            return None, (f"{_shown(project)} has no container called {args[0]}: aerie devapp lists them" if args
                          else f"{_shown(project)} has no container to rebuild: aerie devapp add makes one")
        return {"action": "rebuild", "target": inst}, ""
    if not 1 <= len(args) <= 2:
        return None, f"usage: {a['usage']}"
    env = kube.env_of(key_of(project), args[0])
    if not env:
        return None, f"{_shown(project)} has no environment called {args[0]}: aerie k8s lists them"
    if env.get("production"):
        return None, f"{args[0]} is marked production, where every deploy waits for a person: it takes no schedule"
    ref = args[1] if len(args) > 1 else "HEAD"
    if not REF_RE.fullmatch(ref):
        return None, "the ref is a branch, a tag or a commit"
    return {"action": "deploy", "target": str(env.get("name") or args[0]), "ref": ref}, ""


def said(project, does):
    """What a schedule does, in words, for its row and its ask."""
    does = does or {}
    if does.get("action") == "rebuild":
        return f"rebuild {devapp.pname(project, does.get('target') or devapp.MAIN)}"
    if does.get("action") == "deploy":
        return f"deploy {does.get('ref') or 'HEAD'} to {does.get('target') or ''}"
    return str(does.get("action") or "")


def node_of(project, does):
    """(id, name) of the node a schedule's run lands on, where it has one."""
    if (does or {}).get("action") != "rebuild":
        return "", ""
    nid = devapp.instance_nodes(project).get(does.get("target") or "") or ((prefs_get(project) or {}).get("node") or "")
    return nid, (devapp.node_name(nid) if nid else "")


def _row(project, s):
    nid, node = node_of(project, s.get("space"))
    return {"id": s["id"], "name": s.get("name", ""), "cron": s.get("cron", ""), "words": s.get("words", ""),
            "on": bool(s.get("on")), "action": (s.get("space") or {}).get("action", ""),
            "does": said(project, s.get("space")), "node": nid, "node_name": node, "next_at": s.get("next_at"),
            "last": s.get("last") or {}, "by": s.get("by", ""), "allowed_by": s.get("allowed_by", ""),
            "made": s.get("made", 0), "project": project, "space": True}


def rows(project):
    """A space's schedules, as its pages and `aerie schedule list` show them."""
    return [_row(project, s) for s in schedules.of_space(project)]


def listing(project):
    mode, _ = _dials(project)
    return {"schedules": rows(project), "actions": [a["usage"] for a in ACTIONS.values()],
            "max": schedules.SPACE_MAX, "dial": mode}


def _refused_by_dial(project, action=""):
    """Why the space's dials refuse a session this, or "": Set schedules
    at deny, or the action's own."""
    mode, own = _dials(project)
    if mode == "deny":
        return (f"{_shown(project)}'s settings say agents set no schedules (Agents may: {NAMED} is deny): "
                "a person changes that in the space's settings")
    if action and own.get(action) == "deny":
        a = ACTIONS[action]
        return (f"{_shown(project)}'s settings say agents do not {a['does']} (Agents may: {a['named']} is deny), "
                "so a schedule of it would be refused at every run")
    return ""


def _asks(project, does):
    """Whether making this schedule waits for a person: where either dial
    says ask, and for a container on the controller's own machine, where
    what a session builds always does."""
    mode, own = _dials(project)
    return (mode == "ask" or own.get(does["action"]) == "ask"
            or (does["action"] == "rebuild" and devapp.on_own_machine(project, does["target"])))


def add(project, req, *, uid="", asker="", principal=""):
    """A session's `aerie schedule add NAME CRON -- ACTION [ARGS]`: refused
    where a dial says deny or the request is not one a schedule may be,
    put to the space's owner on the bell where one says ask, made at once
    otherwise. (payload, status)."""
    does, why = what(project, str(req.get("does") or ""), req.get("args") if isinstance(req.get("args"), list) else [])
    if not does:
        return {"error": why}, 400
    why = _refused_by_dial(project, does["action"])
    if why:
        return {"error": why}, 403
    name, cron, why = schedules.space_fit(project, req.get("name"), req.get("cron"))
    if why:
        return {"error": why}, 400
    by = f"a session of {asker}" if asker else "a session"
    if not _asks(project, does):
        r = schedules.space_add(project, name, cron, does, by=by, uid=uid)
        if r.get("schedule") and audit:
            audit(principal, "space-schedule-add", project, {"name": name, "cron": cron, **does})
        return ({"schedule": _row(project, r["schedule"])}, 200) if r.get("schedule") else (r, 400)
    nid, node = node_of(project, does)
    # To whoever allows the action itself: a rebuild is the administrators',
    # a deploy the space's owner's.
    to_uid, to_name = ("admins", "the administrators") if does["action"] == "rebuild" else (owner(project) if owner else ("", ""))
    held = {"name": name, "cron": cron, "does": does, "uid": uid, "by": by, "principal": principal,
            # The action's words as they were typed, for the row's command.
            "args": [str(x)[:120] for x in (req.get("args") if isinstance(req.get("args"), list) else [])][:3],
            "words": schedules.words(cron), "said": said(project, does), "node": nid, "node_name": node}
    r = ask(str(req.get("why") or ""), project, held, to_uid, to_name or "the space's owner", asker_name=asker) \
        if ask else {"error": "no ask is wired up here"}
    return (r, 400) if r.get("error") else (r | {"name": name, "asked": True}, 200)


def allowed(project, held, allowed_by):
    """A person's Allow on a held add: the schedule made as it was asked,
    once what it names is looked at again. {schedule, said} or {error}."""
    does = held.get("does") or {}
    args = [does.get("target") or ""] + ([does["ref"]] if does.get("ref") else [])
    if does.get("action") == "rebuild" and does.get("target") == devapp.MAIN:
        args = []
    again, why = what(project, str(does.get("action") or ""), args)
    if not again:
        return {"error": why}
    name, cron, why = schedules.space_fit(project, held.get("name"), held.get("cron"))
    if why:
        return {"error": why}
    r = schedules.space_add(project, name, cron, again, by=str(held.get("by") or "a session"),
                            uid=str(held.get("uid") or ""), allowed_by=str(allowed_by or ""))
    if r.get("error"):
        return r
    if audit:
        audit(str(held.get("principal") or ""), "space-schedule-add", project,
              {"name": name, "cron": cron, **again, "allowed_by": allowed_by})
    return {"schedule": _row(project, r["schedule"]), "said": f"{name}: {schedules.words(cron)}, {said(project, again)}"}


def change(project, act, name, *, session=False, by="", principal="", queue=None):
    """pause, resume, rm and run of one of a space's schedules, by name.
    A session's are under the dials: none at deny; a resume where a dial
    asks is a person's; a run now only where the action's own dial lets a
    session do it unasked, since that is what it is. A person's are held
    by the handler. (payload, status)."""
    s = next((x for x in schedules.of_space(project) if x.get("name") == name), None)
    if not s:
        return {"error": f"{_shown(project)} has no schedule called {str(name)[:40] or 'nothing'}: aerie schedule list lists them"}, 404
    does = s.get("space") or {}
    action = does.get("action") if does.get("action") in ACTIONS else ""
    if session:
        why = _refused_by_dial(project, action if act in ("resume", "run") else "")
        if why:
            return {"error": why}, 403
        if act == "resume" and action and _asks(project, does):
            return {"error": "turning a schedule on asks a person here: aerie schedule add, with its name, timetable "
                             "and action again, puts it on their bell"}, 400
        if act == "run" and (not action or _dials(project)[1].get(action) != "auto"
                             or (action == "rebuild" and devapp.on_own_machine(project, does.get("target") or devapp.MAIN))):
            return {"error": f"a run now is the action itself, which waits for a person here (Agents may: "
                             f"{ACTIONS[action]['named'] if action else NAMED}): ask with the action's own verb"}, 400
    if act == "rm":
        r = schedules.space_remove(project, name)
    elif act in ("pause", "resume"):
        r = schedules.space_set(project, name, act == "resume", by=by, allowed_by=None if session else by)
    elif act == "run":
        r = schedules.fire({**s, "run_by": principal, "person": not session}, by or "schedule", queue)
    else:
        return {"error": "a schedule is added, listed, paused, resumed, run or removed"}, 400
    if r.get("error"):
        return r, 400
    if audit:
        audit(principal, f"space-schedule-{act}", project, {"name": name, **({"job": r["job"]} if r.get("job") else {})})
    return {"ok": True, "name": name, **({"job": r["job"]} if r.get("job") else {}),
            "schedules": rows(project)}, 200


def run(s):
    """One run of a space's schedule, for the timer and for Run now: held
    to both dials as they stand, to the space still having what it names,
    and to nothing a person has not acknowledged; then the action's own
    call. {job} or {error}."""
    project, does = str(s.get("project") or ""), s.get("space") or {}
    a = ACTIONS.get(does.get("action"))
    if not a or not (is_project(project) if is_project else True):
        return {"error": "its space or its action is gone: remove it"}
    mode, own = _dials(project)
    # A person's own Run now is under no dial, as their press of Rebuild is not.
    if s.get("person") is not True:
        if mode == "deny":
            return {"error": f"Agents may: {NAMED} is deny in {_shown(project)}'s settings, so it did not run"}
        if own[does["action"]] == "deny":
            return {"error": f"Agents may: {a['named']} is deny in {_shown(project)}'s settings, so it did not run"}
        asks = own[does["action"]] == "ask" or (does["action"] == "rebuild"
                                                and devapp.on_own_machine(project, does.get("target") or devapp.MAIN))
        if asks and not s.get("allowed_by"):
            return {"error": f"{a['named']} asks a person here and nobody allowed this schedule: "
                             "a person turns it on again from the Schedules page"}
    principal = str(s.get("run_by") or "") or f"space-schedule:{s.get('name', '')}"
    if does["action"] == "rebuild":
        inst = does.get("target") or devapp.MAIN
        if inst not in devapp.instances(project) or devapp.compose_file(project, inst) is None:
            return {"error": "the container it rebuilds is gone: remove the schedule or make the container again"}
        reach = devapp.unacked_risks(project, inst)
        if reach:
            return {"error": "its compose file asks for more than its own folder, which nobody has acknowledged: "
                             "a person rebuilds it once from the Containers page"}
        if not devapp.is_file_source(project, inst):
            beside = devapp.beside_new(project, inst, devapp._config(project, inst))
            if beside:
                return {"error": f"its compose file now runs {', '.join(beside[:4])} beside the app, which its last build "
                                 "did not ship: a person rebuilds it once from the Containers page"}
        with devactions.acting_as(principal):
            r = devactions.rebuild(project, inst, gate=False, approved=False)
        return {"job": r["job"]} if r.get("job") else {"error": str(r.get("error") or "the rebuild did not start")}
    env = kube.env_of(key_of(project), does.get("target") or "")
    if not env or env.get("production"):
        return {"error": "the environment it deploys to is gone or is marked production now: remove the schedule"}
    r = deploy(project, does.get("target") or "", does.get("ref") or "HEAD", principal, str(s.get("uid") or ""),
               f"the schedule {s.get('name', '')}" + (f", allowed by {s['allowed_by']}" if s.get("allowed_by") else ""))
    return {"job": r["job"]} if r.get("job") else {"error": str(r.get("error") or "the deploy did not start")}
