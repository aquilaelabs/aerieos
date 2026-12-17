"""One undo across the notebook: a change to the roadmap, the bug
tracker, the rules, the design, the memories or the wiki is taken back by
its event id, the same way from the page, aerie undo and the API.

An id says its part by its letter: R- the roadmap, B- the bug tracker, U-
the rules, D- the design, M- the memories, W- the wiki (its commit). Each
part keeps its own log and its own undo (tracker.py for the two numbered
lists, nbundo.py for the rules, the design's, memory's and the wiki's own);
this module only finds the part, finds the change and asks whether this
writer may take it back.

Who may: anyone who may change a space's notebook
may undo anyone's change, as they could change it back by hand. A session
undoes its own changes, and anyone's where the space's Agents may dial for
that part is auto; under ask or deny it says in its reply which change it
would undo. Memories have no dial: they are an account's own notes, which a
session reads and writes as that account, and its own are the only ones it
can name.
"""
import agents
from fields import field

LETTERS = {"R": "roadmap", "B": "bugs", "U": "rules", "D": "design", "M": "memory", "W": "wiki"}
# The part's dial on the space's settings (pending.KINDS); memory has none.
DIALS = {"roadmap": "roadmap", "bugs": "bugs", "rules": "rules", "design": "design", "wiki": "wiki"}

parts = {}
pending = None   # pending.py, handed over by configure()


def configure(*, roadmap, bugs, rules, design, memory, wiki, pending_mod):
    parts.update(roadmap=roadmap, bugs=bugs, rules=rules, design=design, memory=memory, wiki=wiki)
    globals()["pending"] = pending_mod


def part_of(eid):
    eid = str(eid or "")
    return LETTERS.get(eid[:1]) if len(eid) > 2 and eid[1] == "-" else None


def _events(part, project, who):
    """A part's events as its history reads them, newest first."""
    m = parts[part]
    if part == "memory":
        return m.history(project, who)
    if part == "wiki":
        return m.history(project, 100)
    return m.history(project)


def find(project, eid, who=""):
    """The event with this id, or None."""
    part = part_of(eid)
    if part is None:
        return None
    return next((e for e in _events(part, project, who) if e.get("eid") == eid), None)


def latest_own(project, who, agent, *, session=True, only=None, since=None):
    """The newest change this writer made: a session's across the parts
    (aerie undo with no id), or a person's in the part a toast's Undo names,
    made at or after the press it answers (`since`), so another tab's later
    change is never the one taken back."""
    best = None
    for part in (only or ("roadmap", "bugs", "rules", "design", "memory")):
        if parts.get(part) is None or part == "wiki":
            continue
        evs = _events(part, project, who)
        undone = {e.get("undoes") for e in evs if e.get("act") == "undo"}   # taken back already
        for e in evs:
            mine = _own(e, who, agent) if session else (e.get("by") == "you" and (e.get("who") or "") == (who or ""))
            if e.get("eid") and e.get("act") != "undo" and (e.get("op") or e["eid"]) not in undone and e["eid"] not in undone \
                    and mine and (since is None or e.get("at", 0) >= since):
                if best is None or e.get("at", 0) > best.get("at", 0):
                    best = e
                break
    return best


def _own(e, who, agent=""):
    """A session's own change: made by a session of this account, and of
    this agent where the agent is known."""
    return (e.get("by") == agents.SESSION_WORD and (e.get("who") or "") == (who or "")
            and (not agent or (e.get("agent") or agent) == agent))


def verb(project, req, *, session, who, agent, home, author):
    """POST /api/undo: {event} taken back, once server.py has let this account
    write to the space; a session's event may be left out, for its newest
    own change. (payload, status)."""
    eid = field(req, "event").strip()
    if not eid:
        # A toast's Undo names its part and the time of the press it
        # answers; a session's aerie undo names nothing.
        only = [field(req, "part")] if field(req, "part") in LETTERS.values() else None
        try:
            since = int(req.get("since")) if req.get("since") not in (None, "") else None
            # The press was timed by the browser's clock and the changes by
            # this one's: the browser says its now, and the difference is
            # taken off, so a clock running ahead does not miss the change.
            if since is not None and req.get("now") not in (None, ""):
                import time
                since += int(time.time()) - int(float(req.get("now")))
        except (TypeError, ValueError):
            since = None
        if not session and (only is None or since is None):
            return {"error": "name the change to undo: History lists each with its id"}, 400
        if req.get("all") and since is not None:
            # A Save's toast: every change of this writer's in those parts
            # since the press, newest first, each its own undo (a Save of
            # three changes is three, taken back together).
            undid = []
            for part in (only or ["roadmap", "bugs", "rules", "design", "memory"]):
                while True:
                    e = latest_own(project, who, agent, session=session, only=[part], since=since)
                    if e is None or e.get("eid") in undid:
                        break
                    got, st = verb(project, {"event": e["eid"]}, session=session, who=who, agent=agent,
                                   home=home, author=author)
                    if st != 200:
                        return {**got, "undid_first": undid}, st
                    undid.append(e["eid"])
            if not undid:
                return {"error": "no change of yours here since then can be undone: History lists them"}, 400
            return {"ok": True, "undid": ", ".join(undid), "all": undid}, 200
        e = latest_own(project, who, agent, session=session, only=only, since=since)
        if e is None:
            return {"error": "no change of yours here since then can be undone: History lists them"}, 400
        eid = e["eid"]
    part = part_of(eid)
    if part is None:
        return {"error": f"{eid} is not a change's id: History lists them (R-, B-, U-, D-, M-, W-)"}, 400
    if session and part != "memory":
        e = find(project, eid, who)
        if e is None:
            return {"error": f"no change {eid} here: History lists them with their ids"}, 400
        dial = pending.mode(project, DIALS[part])
        if not _own(e, who) and dial != "auto":
            return {"error": f"{eid} is not this session's own change, and this space's Agents may "
                             f"setting for its {part} is {dial}: say in your reply which change to undo and why"}, 403
    by = agents.SESSION_WORD if session else "you"
    m = parts[part]
    try:
        if part == "design":
            return m.undo(project, eid, who if not session else agents.SESSION_WORD)
        if part == "memory":
            r = m.undo(project, eid, home=home, by=by)
        elif part == "wiki":
            r = m.undo(project, eid, who=author)
        else:
            r = m.undo(project, eid, by=by)
    except Exception as e:                          # noqa: BLE001 (a part's refusal, raised its way)
        if type(e).__name__ != "Refused":
            raise
        return {"error": str(e)}, 409
    if r.get("error"):
        later = "changed after" in r["error"] or "not what" in r["error"]
        return r, 409 if later else 400
    return {**r, "part": part}, 200


def history(project, part_names, who, *, since=None, find=None, limit=None):
    """GET /api/notebook-history: the asked parts' changes merged, newest first, each
    marked with its part and without what an undo puts back: one reader for
    every part's log over HTTP, its filters read the one way (a time from
    `since`, words in `find`, the first `limit`). Memories are the asking
    account's own, as they are read."""
    def num(v):
        try:
            return int(v) if v not in (None, "") else None
        except (TypeError, ValueError):
            return None
    out = []
    for part in part_names:
        if parts.get(part) is None:
            continue
        for e in _events(part, project, who):
            ev = {k: v for k, v in e.items() if k != "before"}
            if part == "wiki":
                ev.setdefault("text", ev.get("what", ""))
                ev.setdefault("act", "commit")
            out.append({**ev, "part": part})
    cut = num(since)
    if cut:
        out = [e for e in out if e.get("at", 0) >= cut]
    if find:
        f = str(find).lower()
        out = [e for e in out if any(f in str(e.get(k, "")).lower() for k in ("text", "name", "act", "why", "was"))]
    out.sort(key=lambda e: -e.get("at", 0))
    n = num(limit)
    return out[:n] if n and n > 0 else out

