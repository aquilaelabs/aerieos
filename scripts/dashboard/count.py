"""This install, counted: which release it runs, and nothing that names it.

Once a week the controller asks AerieOS's site for one address that carries
the release it runs and its edition. On its first start on a release it
asks once more, with the release it came from (none where this is the first
it has counted), and where an update it had asked for did not come up and
the machine went back, once for that. The site keeps one line of what was
asked and when, and no address (the website's cgi/here); nothing that names
an install, an account, a space or a machine is sent, and nothing is read
back. docs/privacy.md says the same to whoever runs one.

Controller settings, Update checks, Count this install turns it off, and
then nothing is asked. An install's very first ask waits a day from the
first start that could make it (GRACE_S): first run says the count before
Finish and an update's What changed says it too, and a person who reads
either has that day to switch it off before anything is asked. What was
last said is kept in STATE/count.json, so a restart says nothing twice; an
ask that does not get through is made again on a later pass, quietly, and
holds nothing up.

A build run from AerieOS's own source tree (the suites, a unit test) counts
nowhere: only a test's seam names an address there.
"""
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

import seams
import statefile

sys.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))  # the product's names
import product  # noqa: E402

URL = f"https://{product.DOMAIN}/cgi-bin/here"
WEEK_S = 7 * 86400
# A check-in comes a week after the last give or take half a day, drawn anew
# each time: at a fixed week from its first, an install's asks fell on the
# same second every week, which with few installs strings its lines together.
JITTER_S = 86400
GRACE_S = 86400      # before an install's very first ask: time to read that it is counted, and switch it off
BOOT_DELAY = 300     # after the start: an update on trial has been marked good, or the machine has gone back
NAP_S = 3600
TIMEOUT = 15
EDITIONS = ("os", "bare", "workshop")
STATE = Path("/config")
_version = lambda: ""        # noqa: E731 (configured: the build's version)
_edition = lambda: "workshop"  # noqa: E731 (configured)
_on = lambda: True           # noqa: E731 (configured: the setting)
_fell = lambda: False        # noqa: E731 (configured: this boot went back from an update)
_lock = threading.Lock()


def configure(*, state, version, edition, on, fell_back=None):
    globals().update(STATE=Path(state), _version=version, _edition=edition, _on=on)
    if fell_back:
        globals().update(_fell=fell_back)


def release(v=None):
    """The release a version is, as its tag says it without the v (a build's
    own version by default), or "" for one that names none."""
    v = str(_version() if v is None else v or "").lstrip("v").split("+")[0]
    return v if re.fullmatch(r"\d+\.\d+\.\d+(-[a-z][a-z0-9]*\.\d+)?", v) else ""


def _where():
    """The address asked: the site's, or in the source tree a test's alone."""
    return (seams.get("AERIE_COUNT_URL") or "") if seams.IN_TREE else URL


def _file():
    return STATE / "count.json"


def _rec():
    try:
        d = json.loads(_file().read_text())
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _keep(rec):
    statefile.write_text(_file(), json.dumps(rec))


def say(what, rel, came=""):
    """One ask of the site: True when it answered. Whatever goes wrong is
    this ask's alone."""
    base = _where()
    edition = _edition()
    if not base or not rel or edition not in EDITIONS:
        return False
    q = urllib.parse.urlencode({"what": what, "v": rel, "e": edition, **({"from": came} if came else {})})
    req = urllib.request.Request(f"{base}?{q}", headers={"User-Agent": "aerieos-count"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:   # noqa: S310 (the site's fixed address, or a test's)  # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected
            return 200 <= r.status < 300
    except (OSError, ValueError):
        return False


def update_asked(to):
    """An update to `to` was asked for: kept, so the start after it can say
    that the machine went back where it did. Nothing is kept while the
    count is off."""
    rel = release(to)
    if not rel or not _on():
        return
    with _lock:
        rec = _rec()
        if rec.get("asked") != rel:
            rec["asked"] = rel
            _keep(rec)


# What a bare-metal update that went back leaves, for the controller it went
# back to: the installer's own line, root's file, "RELEASE EPOCH". An update
# run at the console is asked of no page, so nothing else says there was one.
WENT_BACK = "/etc/aerieos-controller/went-back"


def went_back():
    """(release, mark) of the bare-metal update that last went back, as the
    installer wrote it down, or ("", ""): the mark tells one going back
    from the next, so each is said once."""
    try:
        with open(seams.get("AERIE_WENT_BACK") or WENT_BACK, encoding="utf-8", errors="replace") as f:
            words = f.readline(200).split()
    except OSError:
        return "", ""
    rel = release(words[0]) if words else ""
    at = words[1] if len(words) > 1 and words[1].isdigit() else ""
    return (rel, f"{rel} {at}") if rel and at else ("", "")


def owed(rec, me, now, fell, back=("", "")):
    """What a pass has to say, in order: [(what, release, came from)]. A
    first start on a release is its arrival, and stands for that week's
    check-in; an update asked for that this boot went back from is said for
    the release that did not come up, and so is one the installer wrote
    down as gone back from (`back`, went_back's) and this install has not
    said yet; then the weekly check-in."""
    out = []
    # Never counted before: nothing is said until its day of grace is out.
    if not rec.get("arrived") and now - int(rec.get("since") or now) < GRACE_S:
        return out
    if rec.get("arrived") != me:
        out.append(("arrived", me, str(rec.get("arrived") or "")))
    asked = str(rec.get("asked") or "")
    if asked and asked != me and fell:
        out.append(("fell-back", asked, me))
    elif back[0] and back[0] != me and rec.get("back_said") != back[1]:
        out.append(("fell-back", back[0], me))
    if rec.get("arrived") == me and now - int(rec.get("here_at") or 0) >= int(rec.get("here_wait") or WEEK_S):
        out.append(("here", me, ""))
    return out


def _next_wait():
    """How long until the next weekly check-in: a week, half a day either
    way."""
    return WEEK_S - JITTER_S // 2 + secrets.randbelow(JITTER_S)


def pass_(now=None):
    """Say what is owed now: [(what, release)] of what got through."""
    if not _on():
        return []
    me = release()
    if not me or not _where():
        return []
    now = int(time.time() if now is None else now)
    said = []
    with _lock:
        rec = _rec()
        if not rec.get("arrived") and not rec.get("since"):
            rec["since"] = now
            _keep(rec)
        back = went_back() if _edition() == "bare" else ("", "")
        for what, rel, came in owed(rec, me, now, bool(_fell()), back):
            if not say(what, rel, came):
                break
            said.append((what, rel))
            if what == "arrived":
                rec.update(arrived=me, here_at=now, here_wait=_next_wait())
                if rec.get("asked") == me:
                    rec.pop("asked")
            elif what == "fell-back":
                rec.pop("asked", None)
                if back[1]:
                    rec["back_said"] = back[1]
            else:
                rec.update(here_at=now, here_wait=_next_wait())
        if said:
            _keep(rec)
    return said


def view():
    """What Controller settings says of it: on or off, and when it last
    checked in."""
    rec = _rec()
    return {"on": bool(_on()), "release": release(), "at": int(rec.get("here_at") or 0)}


def start():
    """The passes on a thread: a while after the start, then hourly, each
    saying only what is owed."""
    def loop():
        time.sleep(BOOT_DELAY)
        while True:
            try:
                pass_()
            except Exception as e:                                  # noqa: BLE001 (the loop outlives one bad pass)
                print(f"[dashboard] count: {type(e).__name__}: {e}", flush=True)
            time.sleep(NAP_S)
    threading.Thread(target=loop, name="count", daemon=True).start()
