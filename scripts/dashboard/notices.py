"""Each account's history, kept (the design's the-dashboard/notifications
rule): what broke and when it was over, each ask and who answered it, how a
followed job ended, what was put away from the bell, and a line the
controller had to say. The controller writes it, so it is whole with no page
open; what a page says about a press is a pop-up and is not kept.

One file per account under <state>/notices/, newest first, capped: a log
that grew without end would make the page that reads it slow and the file
that holds it large. Each entry: id, at (epoch seconds), kind, level
("info", "warn", "bad") and the text. Optional beside them:

  sub       a second line: why, or the command
  over      when a trouble was over; `at` is when it began
  open      true while a trouble goes on
  times     how often it came back, past the first
  job       the job it is about, which the page opens
  go        where it leads: {to, id} (bellwords.go)
  what, detail   for an ask approved, what it okayed: `what` names it and
            `detail` is it whole, read again behind a fold
  keys      what a put-away entry put away, to show again
  ref       what the writer finds the entry by, to say more of it later

Kinds: "trouble", "ask", "job", "away", and "said" for the controller's own
line. An entry from before a word reads as it did without it.
"""
import json
import re
import threading
import time
from pathlib import Path

DIR = None                   # <state>/notices, set by configure()
write_json = None
_lock = threading.Lock()
CAP = 500
DETAIL_CAP = 20000           # characters of what an ask okayed, kept with its answer
KINDS = ("trouble", "ask", "job", "away", "said")
LEVELS = ("info", "warn", "bad")
RECENT = 5                   # how many the bell shows


def configure(*, state, write_json):
    globals().update(DIR=Path(state) / "notices", write_json=write_json)


def _file(uid):
    # The account id's own shape, nothing else, since it names a file.
    return DIR / f"{uid}.json" if re.fullmatch(r"u_[0-9a-f]{8}", str(uid or "")) else None


def _load(uid):
    f = _file(uid)
    if not f:
        return []
    try:
        v = json.loads(f.read_text())
        return [r for r in v if isinstance(r, dict)] if isinstance(v, list) else []
    except (OSError, ValueError):
        return []


def _save(uid, rows):
    DIR.mkdir(parents=True, exist_ok=True)
    write_json(_file(uid), rows[:CAP])


def _moved(r):
    """When an entry last had news: when it was over, else when it began."""
    return max(int(r.get("over") or 0), int(r.get("at") or 0))


def listing(uid):
    """The account's history, the newest news first. (payload, status)."""
    if not _file(uid):
        return {"error": "a history is kept for an account, and this request has none"}, 400
    return {"notices": sorted(_load(uid), key=_moved, reverse=True), "cap": CAP}, 200


def recent(uid, n=RECENT):
    """The latest few for the bell. A trouble that goes on is not among
    them: it stands above, under what needs a person."""
    return sorted((r for r in _load(uid) if not r.get("open")), key=_moved, reverse=True)[:n]


def add(uid, text, *, kind="said", level="info", at=None, sub="", job="", go=None, what="", detail="", keys=None, ref="", going=False):
    """One entry onto an account's history; its id, or "" where there is no
    account or nothing to say. `going` is a trouble that goes on."""
    text = str(text or "").strip()[:600]
    if not _file(uid) or not text:
        return ""
    row = {"id": f"n{time.time_ns():x}", "at": int(at or time.time()), "kind": kind if kind in KINDS else "said",
           "level": level if level in LEVELS else "info", "text": text}
    if str(sub or "").strip():
        row["sub"] = str(sub).strip()[:600]
    if re.fullmatch(r"j_[0-9a-f]+", str(job or "")):
        row["job"] = job
    if isinstance(go, dict) and go.get("to"):
        row["go"] = {"to": str(go["to"])[:40], "id": str(go.get("id") or "")[:200]}
    if str(detail or "").strip():
        # What an answered ask okayed: its flagged lines, its compose file,
        # its notes, cut at DETAIL_CAP with the cut said.
        detail = str(detail)
        row["what"] = str(what or "what was approved").strip()[:160]
        row["detail"] = detail[:DETAIL_CAP] + (f"\n... {len(detail) - DETAIL_CAP} more characters not kept" if len(detail) > DETAIL_CAP else "")
    if keys:
        row["keys"] = [str(k)[:200] for k in keys][:64]
    if ref:
        row["ref"] = str(ref)[:200]
    if going:
        row["open"] = True
    with _lock:
        _save(uid, [row, *_load(uid)])
    return row["id"]


def amend(uid, ref, **words):
    """More said of the entry `ref` names: each word set, or taken off where
    it is None. False where it is gone (deleted, cleared, fallen off the
    end): what a person cleared is not written again."""
    with _lock:
        rows = _load(uid) if ref else []
        r = next((x for x in rows if x.get("ref") == ref), None)
        if r is None:
            return False
        for k, v in words.items():
            if v is None:
                r.pop(k, None)
            else:
                r[k] = v
        _save(uid, rows)
    return True


def act(uid, req):
    """What the page may do to it: delete (one by id), or clear (all, one
    kind, or the failures alone). (payload, status)."""
    if not _file(uid):
        return {"error": "a history is kept for an account, and this request has none"}, 400
    action = str(req.get("action") or "")
    if action == "delete":
        ids = req.get("ids") if isinstance(req.get("ids"), list) else [req.get("id")]
        gone = set(map(str, ids))
        with _lock:
            rows = _load(uid)
            keep = [r for r in rows if r.get("id") not in gone]
            _save(uid, keep)
        return {"ok": True, "deleted": len(rows) - len(keep)}, 200
    if action == "clear":
        # What the page's chip shows is what goes: "problems" is every bad
        # one whatever its kind, and a trouble; no kind is all of it. A
        # trouble that goes on is cleared with the rest: it stands on the
        # bell until it is over.
        kind = str(req.get("kind") or "")
        if kind and kind != "problems" and kind not in KINDS:
            return {"error": f"no such kind: {kind}"}, 400
        with _lock:
            rows = _load(uid)
            keep = [r for r in rows if kind and not (problem(r) if kind == "problems" else r.get("kind") == kind)]
            _save(uid, keep)
        return {"ok": True, "cleared": len(rows) - len(keep)}, 200
    return {"error": f"no such action: {action or '(none)'}"}, 400


def problem(r):
    """What the Problems chip holds: a trouble, and anything that failed."""
    return r.get("kind") == "trouble" or r.get("level") == "bad"
