"""What happened while nobody was looking, written into each account's
history (notices.py) by the controller itself.

Three sources, each looked at once a minute (server._reach_loop) and the
last two also the moment they move:

  tick       what broke and when it was over: an account's own bell rows
             that are a trouble (bellwords.trouble), compared with the last
             pass's. One entry a trouble, amended when it is over.
  asks       each ask that ended: who answered it, or that nobody did, and
             how what it allowed went.
  jobs       a job a person started from a page: how it ended, with that
             page open or shut.

What is being watched is kept (<state>/notices-open.json), so a restart
neither says a trouble twice nor forgets one that ended while the controller
was away. A row is written once it has been there for SEEN passes and over
once it has been gone for GONE: a blip is no news. The first WARM_S after a
start compare nothing, since the nodes and the CI hosts have not answered
yet and every trouble would read as over.
"""
import copy
import threading
import time
from pathlib import Path

import bellwords
import notices
import statefile

FILE = None                  # <state>/notices-open.json, set by configure()
write_json = None
_lock = threading.Lock()
_started = time.time()
SEEN = 2
GONE = 3
WARM_S = 300
# A trouble back this soon after it was over is the same one going on.
BACK_S = 900
JOB_KEPT_S = 2 * 86400


def configure(*, state, write_json):
    globals().update(FILE=Path(state) / "notices-open.json", write_json=write_json, _started=time.time())


def _load():
    d = statefile.read_json(FILE) if FILE else None
    return d if isinstance(d, dict) else {}


def _mine(d, uid):
    # A copy: what statefile hands back is the one every reader shares.
    m = copy.deepcopy(d.get(uid))
    m = m if isinstance(m, dict) else {}
    return {"open": m["open"] if isinstance(m.get("open"), dict) else {}, "jobs": m["jobs"] if isinstance(m.get("jobs"), dict) else {}}


def _keep(uid, mine):
    """One account's record written back, under _lock."""
    d = dict(_load())
    if mine["open"] or mine["jobs"]:
        d[uid] = mine
    else:
        d.pop(uid, None)
    write_json(FILE, d)


def tick(rows_for, people, label=str, now=None):
    """One pass over every account's troubles. `rows_for(uid)` is its bell's
    rows, what it has put away among them (a row put away is not over), or
    None where they could not be read; a pass that cannot read an account's
    leaves it as it was. Returns how many entries were written or amended."""
    now = int(now or time.time())
    if now - _started < WARM_S:
        return 0
    moved = 0
    for uid in people:
        try:
            rows = rows_for(uid)
        except Exception as e:                                  # noqa: BLE001 (one account's rows failing is not the pass's end)
            print(f"[dashboard] history: {uid}'s rows could not be read: {type(e).__name__}: {e}", flush=True)
            continue
        if rows is None:
            continue
        on = {bellwords.same(r): r for r in rows if bellwords.trouble(r)}
        with _lock:
            mine = _mine(_load(), uid)
            before = copy.deepcopy(mine["open"])
            moved += _compare(uid, mine["open"], on, label, now)
            if mine["open"] != before:
                _keep(uid, mine)
    return moved


def _compare(uid, was, on, label, now):
    """One account's troubles as they were (`was`, changed in place) held to
    the ones there are: {trouble: {at, seen, ref, once, since, gone, over,
    times}}."""
    moved = 0
    for k, r in on.items():
        w = was.setdefault(k, {"at": int(r.get("at") or r.get("since") or 0) or now})
        w["seen"] = min(SEEN, int(w.get("seen") or 0) + 1)
        w.pop("gone", None)
        w.pop("since", None)
        if w.pop("over", None):
            w["times"] = int(w.get("times") or 0) + 1
            if notices.amend(uid, w.get("ref"), over=None, open=True, times=w["times"]):
                moved += 1
            else:
                # Its entry was cleared meanwhile: this is news again.
                w.pop("ref", None)
                w["at"] = now
        if w["seen"] >= SEEN and not w.get("ref"):
            title, line = bellwords.row(r, label)
            w["ref"], w["once"] = f"{k}#{w['at']}", r.get("kind") in bellwords.EVENTS
            notices.add(uid, title, kind="trouble", level="bad" if r.get("bad") or r.get("window") or r.get("kind") == "ci" else "warn",
                        at=w["at"], sub=line, go=bellwords.go(r), ref=w["ref"], going=not w["once"])
            moved += 1
    for k in [k for k in was if k not in on]:
        w = was[k]
        if w.get("over"):
            # Kept a while past its end, for one that comes straight back.
            if now - int(w["over"]) > BACK_S:
                was.pop(k)
            continue
        if not w.get("ref"):
            was.pop(k)                  # a blip, never written
            continue
        w["gone"] = int(w.get("gone") or 0) + 1
        w.setdefault("since", now)
        if w["gone"] < GONE:
            continue
        # Over when it was first missed, not three passes later. An event is
        # never over: its row left the bell, and that is all.
        if not w.get("once") and notices.amend(uid, w["ref"], over=int(w["since"]), open=None):
            moved += 1
            w["over"] = int(w["since"])
            w.pop("gone", None)
            w.pop("since", None)
        else:
            was.pop(k)
    return moved


def ask_said(a, by, you, label=str):
    """How an ask ended, as a line and how it reads: (text, level)."""
    what = bellwords.ask(a, label)
    if a.get("state") == "expired":
        return f"Nobody answered in time: {what}", "warn"
    who = "You" if you else by or "Somebody"
    if a.get("state") == "denied":
        return f"{who} denied: {what}", "warn"
    if a.get("state") == "done" and a.get("code"):
        return f"{who} approved: {what}; it failed (exit {a['code']})", "bad"
    return f"{who} approved: {what}", "info"


def asks(ended, label=str):
    """Each ask that ended or moved on since the last look (phone.untold):
    [(the ask as the page reads it, who answered: uid and name, the accounts
    it waited on or came from)]. Written the first time, amended as what it
    allowed ends."""
    n = 0
    for a, (by_uid, by), uids in ended:
        ref = f"ask:{a.get('id')}@{a.get('at')}"
        cmd = " ".join(str(c) for c in a.get("cmd") or [])
        for uid in uids:
            text, level = ask_said(a, by, bool(by_uid) and uid == by_uid, label)
            if notices.amend(uid, ref, text=text[:600], level=level):
                n += 1
                continue
            if a.get("told"):
                continue                # written before, and cleared since
            what, detail = ask_long(a) if a.get("state") not in ("denied", "expired") else ("", "")
            n += bool(notices.add(uid, text, kind="ask", level=level, at=a.get("ended"), ref=ref, what=what, detail=detail,
                                  sub=" · ".join(x for x in (cmd[:300], str(a.get("why") or "")[:300]) if x)))
    return n


def ask_long(a):
    """What an ask okayed, whole, and what it is called (page-bell.js
    askLong): a denied ask's lines went nowhere and are not kept."""
    return {"push": ("the flagged lines", a.get("detail") or ""), "container": ("the compose file", a.get("detail") or ""),
            "release-edit": ("the new notes", a.get("detail") or "")}.get(a.get("kind"), ("", ""))


def follow(uid, job, label, plain=True):
    """A job this account started from a page, its end to be written down.
    `plain` is whether the reason it fails for is this account's to read
    whole."""
    if not notices._file(uid) or not str(label or "").strip():
        return False
    with _lock:
        mine = _mine(_load(), uid)
        mine["jobs"] = {**mine["jobs"], str(job): {"label": str(label).strip()[:200], "at": int(time.time()), "plain": bool(plain)}}
        _keep(uid, mine)
    return True


def jobs(read, only="", now=None):
    """The followed jobs that ended, each written once: read(id) is a job's
    {state, error}, or None for one the queue has not got."""
    now = int(now or time.time())
    n = 0
    for uid, m in list(_load().items()):
        if only and uid != only:
            continue
        for jid, f in list(_mine({uid: m}, uid)["jobs"].items()):
            j = read(jid)
            over = bool(j) and j.get("state") in ("succeeded", "failed", "canceled")
            if not over and j and now - int(f.get("at") or 0) < JOB_KEPT_S:
                continue
            with _lock:
                mine = _mine(_load(), uid)
                if mine["jobs"].pop(jid, None) is None:
                    continue            # another pass has it
                _keep(uid, mine)
            if over:
                why = _why(j.get("error")) if j["state"] == "failed" and f.get("plain", True) else ""
                n += bool(notices.add(uid, f"{f.get('label')}: {j['state']}{f' ({why})' if why else ''}", kind="job", job=jid,
                                      level={"failed": "bad", "canceled": "warn"}.get(j["state"], "info")))
    return n


def _why(error):
    """A failure's first sentence, as the job's own pop-up says it
    (page-bell.js toastWhy): the whole of it is on the job."""
    s = " ".join(str(error or "").split())
    for lead in ("refused:", "error:"):
        if s.lower().startswith(lead):
            s = s[len(lead):].strip()
    for i, c in enumerate(s):
        if c in ".;" and i and (i + 1 == len(s) or s[i + 1] == " "):
            s = s[:i]
            break
    return s if len(s) <= 140 else s[:139].rstrip() + "…"


def put_away(uid, rows, keys, label=str):
    """What a Dismiss put away, as one entry that can bring it back: the
    account's rows whose keys these are."""
    keys = [str(k) for k in keys or []]
    for r in rows or []:
        tools = [t for t in r.get("tools") or [] if t.get("key") in keys]
        if not tools and r.get("key") not in keys:
            continue
        title, line = bellwords.row({**r, "tools": tools} if tools else r, label)
        of = [t["key"] for t in tools] or [r["key"]]
        notices.add(uid, f"Put away: {title}", kind="away", sub=line, keys=of, go=bellwords.go(r), ref="away:" + " ".join(of)[:190])
        keys = [k for k in keys if k not in of]
    return True
