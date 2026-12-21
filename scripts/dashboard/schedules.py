"""Scheduled scripts: an administrator's own cron in AerieOS. Each
schedule is a script, a timetable in cron's
five fields (said in words: "Sundays at 4:00"), the node it runs on, and
whether it runs there as the node's jobs account or as root (a sandbox node
alone, as `aerie root run` is). Every run is a job, its log on the Jobs page.

Kept out of every session's reach: the scripts are in the controller's own
state (<state>/schedules.json, never the share), the API refuses a session's
token, and aerie has no verb for them. The page is its own role area
(`schedules`), an administrator's, given to no other role by default.

A space's own schedule is kept here too and is never a script: it names its
space (`project`) and one action of a fixed table (`space`, which
spaceschedules.py holds and runs), set by the space's agents as its Set
schedules dial says. Nothing here turns one into a script or a script into
one, and each kind's own door changes only its own.

The timer (tick) fires a schedule's job on the minute it is due; one run of
a schedule at a time, so one still going when the next falls due is said
and that run skipped; and a run the controller was down for is run once
when it comes back and said, never once per minute it missed.
"""
import calendar
import json
import re
import secrets
import threading
import time
from pathlib import Path

FILE = None                  # <state>/schedules.json, set by configure()
write_json = None
_lock = threading.Lock()

MAX = 64                     # schedules kept
# A space's own: how many each may have, and the shape of a name, which is a
# word on its command line.
SPACE_MAX = 8
SPACE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}")
SCRIPT_MAX = 64 * 1024
# A run is stopped after a day unless its schedule says less: the form asks
# nothing about it, and a hung script holds its
# node's job slot no longer than that.
TIMEOUT_MAX = 24 * 3600
TIMEOUT_DEFAULT = TIMEOUT_MAX
# A tick later than this past a run's minute is a controller that was down
# for it: run once, and say how late.
LATE_S = 180
AS = ("job", "root")
# A schedule the controller's own pages make: a system job
# from the root agent's table rather than a script, on the node named;
# the table's entries a page may schedule, each with the shape its config
# must have, checked here before the record and again on the node.
SYSTEM_APPLIES = {"storage-snapshot": {"pool": str, "kind": str, "keep": int},
                  "storage-array": {"array": str}, "storage-backup": {"name": str}}
# What a scheduled one always is, added to its config when it is queued: a
# snapshot schedule takes one (the job also rolls back and destroys, by
# hand alone), and the agent refuses a snapshot job that names no action.
SYSTEM_FIXED = {"storage-snapshot": {"snapshot": "take"}}
# How long each may run as a job: a snapshot is quick, a parity sync or
# scrub of a large array takes hours.
SYSTEM_TIMEOUT = {"storage-snapshot": 900, "storage-array": 86400, "storage-backup": 86400}


def system_timeout(sysj):
    """A scheduled system job's time limit: a parity check reads every disk
    whole, two days for a large array."""
    if sysj.get("apply") == "storage-array" and (sysj.get("config") or {}).get("array") == "verify":
        return 172800
    return SYSTEM_TIMEOUT.get(sysj.get("apply"), 900)


def system_config(sysj):
    """The config a system schedule's job is queued with: what the record
    holds and what such a job always is."""
    return dict(sysj.get("config") or {}) | SYSTEM_FIXED.get(sysj.get("apply"), {})
DAYS = ("Sundays", "Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays")
DAY_NAMES = {d[:3].lower(): i for i, d in enumerate(DAYS)}
MONTH_NAMES = {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}


def configure(*, state, write_json):
    globals().update(FILE=Path(state) / "schedules.json", write_json=write_json)


# ---- the timetable -----------------------------------------------------------

# A week's 7 is its Sunday as well as 0, as cron's is.
_FIELDS = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))


def _field(text, lo, hi, names=None):
    """One cron field as the set of values it allows, or None when it is
    not one: *, N, A-B, a list of those, each with a /STEP."""
    out = set()
    for part in str(text).lower().split(","):
        base, _, step = part.partition("/")
        if step and not step.isdigit():
            return None
        n = int(step) if step else 1
        if n < 1:
            return None
        if base == "*":
            a, b = lo, hi
        else:
            a_s, _, b_s = base.partition("-")
            vals = []
            for v in (a_s, b_s) if b_s else (a_s,):
                if names and v in names:
                    vals.append(names[v])
                elif v.isdigit():
                    vals.append(int(v))
                else:
                    return None
            a, b = vals[0], vals[-1]
            if not (lo <= a <= hi and lo <= b <= hi and a <= b):
                return None
            if not b_s and not step:
                b = a
        out.update(range(a, b + 1, n))
    return out or None


def parse(expr):
    """(minutes, hours, days of the month, months, days of the week, dom
    named, dow named) for five cron fields, or None."""
    parts = str(expr or "").split()
    if len(parts) != 5:
        return None
    sets = []
    for i, (p, (lo, hi)) in enumerate(zip(parts, _FIELDS, strict=True)):
        s = _field(p, lo, hi, MONTH_NAMES if i == 3 else DAY_NAMES if i == 4 else None)
        if s is None:
            return None
        sets.append({0 if v == 7 else v for v in s} if i == 4 else s)
    return (*sets, parts[2] != "*", parts[4] != "*")


def next_after(expr, after):
    """The next minute after `after` (epoch seconds) the timetable names, in
    this controller's local time, or None. A day matches as cron's does:
    with both its day of the month and its day of the week named, either."""
    p = parse(expr)
    if not p:
        return None
    mins, hours, doms, months, dows, dom_named, dow_named = p
    t = time.localtime(int(after) - int(after) % 60 + 60)
    y, mo, d = t.tm_year, t.tm_mon, t.tm_mday
    for _ in range(366 * 5):
        if mo in months:
            wd = (calendar.weekday(y, mo, d) + 1) % 7      # cron's 0 is Sunday
            day_ok = (d in doms or wd in dows) if dom_named and dow_named \
                else (d in doms) if dom_named else (wd in dows)
            if day_ok:
                for h in sorted(hours):
                    for m in sorted(mins):
                        at = time.mktime((y, mo, d, h, m, 0, 0, 0, -1))
                        if at > after:
                            return int(at)
        d += 1
        if d > calendar.monthrange(y, mo)[1]:
            d, mo = 1, mo + 1
            if mo > 12:
                mo, y = 1, y + 1
    return None


def system_words(sysj):
    """What a system schedule does, in words, for its row."""
    if not isinstance(sysj, dict):
        return ""
    cfg = sysj.get("config") or {}
    if sysj.get("apply") == "storage-snapshot":
        return f"a {cfg.get('kind', '')} snapshot of the pool {cfg.get('pool', '')}, {cfg.get('keep', 0)} kept"
    if sysj.get("apply") == "storage-backup":
        return f"the backup {cfg.get('name', '')}: its source copied to its destination, a run kept beside the ones before"
    if sysj.get("apply") == "storage-array":
        return {"sync": "a SnapRAID sync of the array: the parity brought up to date", "scrub": "a SnapRAID scrub of the array: a part of it read back and checked",
                "check": "a SnapRAID status of the array",
                "verify": "a parity check of the array: every block read back against the parity, nothing corrected",
                "mover": "the mover: each share's files off the pools onto the array's data disks"}.get(cfg.get("array", ""), f"the array's {cfg.get('array', '')}")
    return str(sysj.get("apply") or "")


SNAP_CRON = {"hourly": "0 * * * *", "daily": "0 4 * * *", "weekly": "0 4 * * 0"}


def scheduled_backups(node_id):
    """The names of the backups with a schedule turned on, on one node."""
    return {(r.get("system") or {}).get("config", {}).get("name") for r in listing()
            if r.get("node") == node_id and r.get("on") and (r.get("system") or {}).get("apply") == "storage-backup"}


def snapshot_schedules(node_id):
    """The storage-snapshot and storage-array schedules on one node,
    for the Storage page: [{id, pool, kind, keep, array,
    on, words, next_at}], a pool's hourly, daily and weekly and the
    array's sync and scrub each one row."""
    out = []
    for r in listing():
        sysj = r.get("system") or {}
        if r.get("node") != node_id or sysj.get("apply") not in ("storage-snapshot", "storage-array", "storage-backup"):
            continue
        cfg = sysj.get("config") or {}
        out.append({"id": r["id"], "pool": cfg.get("pool", ""), "kind": cfg.get("kind", ""), "keep": cfg.get("keep", 0),
                    # ...and the array's sync and scrub rows, told apart by `array`.
                    "array": cfg.get("array", "") if sysj.get("apply") == "storage-array" else "",
                    # ...and the backups' rows, told apart by `backup`.
                    "backup": cfg.get("name", "") if sysj.get("apply") == "storage-backup" else "",
                    "on": bool(r.get("on")), "words": r.get("words", ""), "next_at": r.get("next_at")})
    return out


def words(expr):
    """A timetable as a person says it: "every 15 minutes", "hourly at :30",
    "daily at 4:00", "Sundays at 4:00", "on the 1st at 4:00"; the fields
    themselves where none of those says it."""
    p = parse(expr)
    if not p:
        return "not a timetable"
    mins, hours, doms, months, dows, dom_named, dow_named = p
    parts = str(expr).split()
    every_month = len(months) == 12
    one = lambda s: len(s) == 1  # noqa: E731
    at = f"{min(hours)}:{min(mins):02d}" if one(mins) and one(hours) else ""
    if parts[0] == "*" and parts[1] == "*" and not dom_named and not dow_named and every_month:
        return "every minute"
    m = re.fullmatch(r"\*/(\d+)", parts[0])
    if m and parts[1] == "*" and not dom_named and not dow_named and every_month:
        return f"every {m.group(1)} minutes"
    if one(mins) and parts[1] == "*" and not dom_named and not dow_named and every_month:
        return f"hourly at :{min(mins):02d}"
    if not at or not every_month:
        return f"cron {expr}"
    if not dom_named and not dow_named:
        return f"daily at {at}"
    if dow_named and not dom_named:
        if dows == {1, 2, 3, 4, 5}:
            return f"weekdays at {at}"
        return f"{', '.join(DAYS[i] for i in sorted(dows))} at {at}"
    if dom_named and not dow_named and one(doms):
        n = min(doms)
        suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
        return f"on the {n}{suf} at {at}"
    return f"cron {expr}"


# ---- the store ------------------------------------------------------------------

def rev():
    """A token that moves when a schedule is written: made, changed, run,
    refused or removed. The pages that show schedules re-read on it."""
    try:
        return FILE.stat().st_mtime_ns
    except (OSError, AttributeError):
        return 0


def _load():
    try:
        d = json.loads(FILE.read_text())
        if isinstance(d, dict) and isinstance(d.get("schedules"), dict):
            return d
    except (OSError, ValueError, AttributeError):
        pass
    return {"schedules": {}}


def _save(d):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    write_json(FILE, d)


def listing():
    """Every schedule, each with its words and its next run."""
    rows = _load()["schedules"]
    now = time.time()
    out = []
    for s in rows.values():
        r = dict(s)
        r["words"] = words(r.get("cron"))
        r["does"] = system_words(r.get("system")) if r.get("system") else ""
        r["next_at"] = next_after(r.get("cron"), now) if r.get("on") else None
        out.append(r)
    return out


def get(sid):
    return next((s for s in listing() if s["id"] == sid), None)


def _clean(req, was):
    """A schedule as the page sends it, held to its shapes: the fields given
    over what was, each checked, or (None, why)."""
    s = dict(was)
    if "name" in req:
        s["name"] = re.sub(r"\s+", " ", str(req.get("name") or "")).strip()[:80]
        if not s["name"]:
            return None, "a schedule needs a name"
    if "cron" in req:
        cron = re.sub(r"\s+", " ", str(req.get("cron") or "")).strip()
        if not parse(cron):
            return None, ("a timetable is cron's five fields, minute hour day month weekday: "
                          f"'0 4 * * 0' is Sundays at 4:00, not '{cron[:40]}'")
        s["cron"] = cron
    if "node" in req:
        s["node"] = str(req.get("node") or "")[:40]
    if "as" in req:
        if req.get("as") not in AS:
            return None, "a schedule runs as the node's jobs account (job) or as root (root)"
        s["as"] = req["as"]
    if "timeout" in req:
        try:
            s["timeout"] = max(60, min(TIMEOUT_MAX, int(req.get("timeout"))))
        except (TypeError, ValueError):
            return None, "a timeout is a number of seconds"
    if "script" in req:
        script = str(req.get("script") or "")
        if len(script.encode()) > SCRIPT_MAX:
            return None, f"a script is at most {SCRIPT_MAX // 1024} KB"
        if not script.strip():
            return None, "a schedule needs a script"
        s["script"] = script
    if "system" in req:
        sysj = req.get("system")
        if sysj is None:
            s.pop("system", None)
        else:
            if not isinstance(sysj, dict) or sysj.get("apply") not in SYSTEM_APPLIES:
                return None, f"a system schedule runs one of the table's jobs: {', '.join(SYSTEM_APPLIES)}"
            shape = SYSTEM_APPLIES[sysj["apply"]]
            cfg = sysj.get("config") if isinstance(sysj.get("config"), dict) else {}
            for k, kind in shape.items():
                if not isinstance(cfg.get(k), kind) or isinstance(cfg.get(k), bool):
                    return None, f"the {sysj['apply']} job's {k} is missing or not a {kind.__name__}"
            if sysj["apply"] == "storage-array" and cfg.get("array") not in ("sync", "scrub", "check", "verify", "mover"):
                return None, "the array's schedule runs sync, scrub, check, a parity check (verify) or the mover"
            s["system"] = {"apply": sysj["apply"], "config": {k: cfg[k] for k in shape}}
            s["script"] = ""
            s["as"] = "root"
    if "on" in req:
        s["on"] = req.get("on") is True
    if s.get("space") and (s.get("script") or s.get("system")):
        return None, "a space's schedule is a named action, never a script"
    return s, ""


def save(req, by):
    """Add or change one schedule: {schedule} or {error}."""
    sid = str(req.get("id") or "")
    with _lock:
        d = _load()
        rows = d["schedules"]
        # One schedule per array verb on a node: a new one for a verb that
        # has one changes that one (the takeover's mover after an earlier).
        sysj = req.get("system") if isinstance(req.get("system"), dict) else {}
        if not sid and sysj.get("apply") == "storage-array":
            verb = (sysj.get("config") or {}).get("array")
            sid = next((k for k, r in rows.items() if r.get("node") == req.get("node") and (r.get("system") or {}).get("apply") == "storage-array"
                        and ((r.get("system") or {}).get("config") or {}).get("array") == verb), "")
        if sid:
            was = rows.get(sid)
            if not was:
                return {"error": "no such schedule"}
            # A space's own is turned on and off here and nothing more: its
            # timetable and its action are its space's, and it is no script.
            if was.get("space") and set(req) - {"id", "on", "action"}:
                return {"error": "a space's schedule runs a named action its space set: here it is turned on or off, run or removed"}
        else:
            if len(rows) >= MAX:
                return {"error": f"{MAX} schedules are kept, the most there may be"}
            sid = "s_" + secrets.token_hex(4)
            was = {"id": sid, "name": "", "cron": "", "node": "", "as": "job", "timeout": TIMEOUT_DEFAULT,
                   "script": "", "on": True, "by": by, "made": int(time.time())}
            for k in ("name", "cron", "script"):
                if k == "script" and isinstance(req.get("system"), dict):
                    continue
                if not str(req.get(k) or "").strip():
                    return {"error": f"a new schedule needs its {k}"}
        s, why = _clean(req, was)
        if why:
            return {"error": why}
        if s.get("on") and not s.get("node") and not s.get("space"):
            return {"error": "pick the node it runs on before it is turned on"}
        if s.get("space") and s.get("on") and not was.get("on"):
            s["allowed_by"] = by
        s["changed"] = int(time.time())
        s["changed_by"] = by
        # Due from now, never for a minute that went by while it was off.
        s["due"] = next_after(s["cron"], time.time()) if s.get("on") else None
        rows[sid] = s
        _save(d)
        return {"schedule": get(sid)}


def remove(sid):
    with _lock:
        d = _load()
        if d["schedules"].pop(sid, None) is None:
            return {"error": "no such schedule"}
        _save(d)
        return {"ok": True}


def _record(sid, **fields):
    with _lock:
        d = _load()
        rows = d["schedules"]
        s = rows.get(sid)
        if s is None:
            return
        s.update(fields)
        rows[sid] = s
        _save(d)


# ---- a space's own ------------------------------------------------------------------

def of_space(project):
    """One space's schedules, each with its words and its next run."""
    return [s for s in listing() if s.get("space") and s.get("project") == project]


def space_fit(project, name, cron):
    """(name, timetable, "") for a schedule a space may have, or ("", "",
    why): a name that is one word, cron's five fields naming one minute of
    an hour (hourly at the most often), and room for it among the space's."""
    name = str(name or "").strip()
    if not SPACE_NAME.fullmatch(name):
        return "", "", "a schedule's name is one word of letters, digits, dots and dashes, 40 at most: nightly-site"
    cron = re.sub(r"\s+", " ", str(cron or "")).strip()
    p = parse(cron)
    if not p:
        return "", "", ("a timetable is cron's five fields in quotes, minute hour day month weekday: "
                        f"'0 4 * * *' is daily at 4:00, not '{cron[:40]}'")
    if len(p[0]) != 1:
        return "", "", f"a space's schedule runs hourly at the most often: name one minute, as '15 * * * *' does, not '{cron.split()[0][:20]}'"
    rows = _load()["schedules"]
    mine = [r for r in rows.values() if r.get("space") and r.get("project") == project]
    if not any(r.get("name") == name for r in mine):
        if len(mine) >= SPACE_MAX:
            return "", "", f"a space keeps {SPACE_MAX} schedules at most: remove one first"
        if len(rows) >= MAX:
            return "", "", f"{MAX} schedules are kept here, the most there may be"
    return name, cron, ""


def space_add(project, name, cron, does, *, by, uid="", allowed_by=""):
    """A space's schedule made, or the one of that name changed: `does` is
    its action as spaceschedules.what held it. {schedule} or {error}."""
    name, cron, why = space_fit(project, name, cron)
    if why:
        return {"error": why}
    now = int(time.time())
    with _lock:
        d = _load()
        rows = d["schedules"]
        was = next((r for r in rows.values() if r.get("space") and r.get("project") == project and r.get("name") == name), None)
        sid = was["id"] if was else "s_" + secrets.token_hex(4)
        rows[sid] = {"id": sid, "name": name, "cron": cron, "node": "", "as": "job", "timeout": TIMEOUT_DEFAULT,
                     "script": "", "on": True, "project": project, "space": dict(does),
                     "by": by, "uid": str(uid or ""), "allowed_by": str(allowed_by or ""),
                     "made": (was or {}).get("made") or now, "changed": now, "changed_by": by,
                     "due": next_after(cron, now), **({"last": was["last"]} if (was or {}).get("last") else {})}
        _save(d)
    return {"schedule": get(sid)}


def space_set(project, name, on, *, by, allowed_by=None):
    """One of a space's schedules paused or turned on again; `allowed_by`
    is the person who turned it on, where one did."""
    with _lock:
        d = _load()
        s = next((r for r in d["schedules"].values() if r.get("space") and r.get("project") == project and r.get("name") == name), None)
        if s is None:
            return {"error": "no such schedule"}
        s["on"] = bool(on)
        if on and allowed_by:
            s["allowed_by"] = str(allowed_by)
        s["changed"], s["changed_by"] = int(time.time()), by
        s["due"] = next_after(s["cron"], time.time()) if on else None
        _save(d)
    return {"ok": True}


def space_remove(project, name):
    with _lock:
        d = _load()
        sid = next((k for k, r in d["schedules"].items() if r.get("space") and r.get("project") == project and r.get("name") == name), "")
        if not sid:
            return {"error": "no such schedule"}
        del d["schedules"][sid]
        _save(d)
    return {"ok": True}


def space_forget(project):
    """A space that is gone takes its schedules with it. How many went."""
    with _lock:
        d = _load()
        gone = [k for k, r in d["schedules"].items() if r.get("space") and r.get("project") == project]
        for k in gone:
            del d["schedules"][k]
        if gone:
            _save(d)
    return len(gone)


# ---- running ----------------------------------------------------------------------

def _argv(s):
    """What the job runs: the script, by bash."""
    return ["bash", "-c", s.get("script") or ""]


def fire(s, by, queue, late="", at=None):
    """One run of a schedule now, through `queue(s, argv, by)`, which answers
    {job} or {error}: the job queued, recorded as the schedule's last run,
    at `at` (the timer's minute) or now."""
    r = queue(s, _argv(s), by)
    _record(s["id"], last={"at": int(time.time() if at is None else at), "job": r.get("job", ""), "error": r.get("error", ""),
                           "late": late, "by": by})
    return r


def tick(queue, job_state, now=None):
    """The timer's minute: every schedule that is on and due fires, unless
    its last run is still going (said, that run skipped), and is due next
    at its next minute after now. `job_state(id)` answers a job's state or
    "". What fired, by id."""
    now = time.time() if now is None else now
    fired = []
    for s in listing():
        if not s.get("on"):
            continue
        raw = _load()["schedules"].get(s["id"]) or {}
        due = raw.get("due")
        if not due:
            _record(s["id"], due=next_after(s["cron"], now))
            continue
        if now < due:
            continue
        nxt = next_after(s["cron"], now)
        last = (raw.get("last") or {}).get("job") or ""
        if last and job_state(last) in ("queued", "assigned", "running"):
            _record(s["id"], due=nxt, skipped={"at": int(now), "due": int(due), "job": last})
            continue
        late = ""
        if now - due > LATE_S:
            late = time.strftime("%a %d %b %H:%M", time.localtime(due))
        fire({**s, **raw}, "schedule", queue, late=late, at=now)
        _record(s["id"], due=nxt)
        fired.append(s["id"])
    return fired


def attention(job_state, shown=None):
    """The bell's rows (kind schedule): a schedule whose last run failed, or
    could not be queued, or was skipped because the one before was still
    going, each keyed on that run so a dismissal holds until the next.
    `shown(s)` says which this reader is shown, every one when not given; a
    space's own names its space, for the row to open it."""
    out = []
    for s in listing():
        if shown is not None and not shown(s):
            continue
        last, skip = s.get("last") or {}, s.get("skipped") or {}
        of = {"project": s["project"]} if s.get("space") and s.get("project") else {}
        if last.get("error"):
            out.append({"kind": "schedule", "id": s["id"], "name": s.get("name", ""), "bad": True, **of,
                        "why": last["error"], "at": last.get("at", 0), "key": f"sched:{s['id']}@{last.get('at', 0)}"})
        elif last.get("job") and job_state(last["job"]) == "failed":
            out.append({"kind": "schedule", "id": s["id"], "name": s.get("name", ""), "bad": True, "job": last["job"], **of,
                        "why": "its last run failed", "at": last.get("at", 0), "key": f"sched:{s['id']}@{last.get('at', 0)}"})
        if skip.get("at") and skip.get("at", 0) > last.get("at", 0):
            out.append({"kind": "schedule", "id": s["id"], "name": s.get("name", ""), "bad": False, **of,
                        "why": "a run was skipped: the one before it was still going", "at": skip["at"],
                        "key": f"sched-skip:{s['id']}@{skip['at']}"})
    return out
