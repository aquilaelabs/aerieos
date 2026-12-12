"""A newer AerieOS release, for a controller installed bare metal:
the newest published release asked of GitHub a while after the
start and then on its cadence (weekly unless set), kept in memory, said on the bell and under Controller
settings when it is newer than the build running, and applied when pressed
as a system job on the controller's own node (its root agent runs the
installer's --update; the controller's account never does).

The container edition has its own path (the image, pulled by the host), so
nothing here is drawn for it: `attention` and `status` answer nothing when
the install is not bare metal.

What a release says its container image is is read here too, for
whoever compares an image with a registry's tag (imagecheck.py): each
release carries one line naming the image its tag pushed by digest
(aerieos-image-VER.digest), in the release's signed list of its files, so a
registry's `:dev` or `:latest` can be held to what the newest signed
release names (signed_image).
"""
import contextlib
import hashlib
import json
import os
import re
import shutil
import sys
import threading
import time
import urllib.request

# After this folder's own modules, never before them: the two folders share a
# name (diag.py), and the one beside this file is the dashboard's.
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
import addresses  # noqa: E402
import seams  # noqa: E402

# The releases by the name of where they are kept: what a test stands in
# for (seams.py), and what is asked directly with a token. An install asks
# the project's own site first, which sends the ask on there (asked).
RELEASES_FAR = addresses.RELEASES[1].partition("?")[0]
RELEASES_URL = seams.get("AERIE_APPS_RELEASES_URL") or RELEASES_FAR
BOOT_DELAY = float(os.environ.get("AERIE_RELEASE_BOOT_DELAY") or 120)
TIMEOUT = 30
VER = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
# A dev build's tag: the release it heads for and its ordinal.
# A pre-release of any name: vX.Y.Z-dev.N, -rc.N, -beta.N, N the
# commit's ordinal whatever the name, so one number orders them all.
DEV = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)-[a-z][a-z0-9]*\.(\d+)(?:\+[0-9a-f]+)?$")
# A release's tag by its shape, which is what says which release it is: a
# stable one is vX.Y.Z, a pre-release has a name and the commit's ordinal
# after it. The channel a release is offered on and who may have signed its
# list of files both follow the tag, never the flag the git host
# keeps beside it, which whoever can edit a release can flip.
STABLE_TAG = re.compile(r"v\d+\.\d+\.\d+")
PRE_TAG = re.compile(r"v\d+\.\d+\.\d+-[a-z][a-z0-9]*\.\d+")
# AerieOS's own container image, as a registry names it, and the tags of it
# people follow: publishing a release moves :dev onto it, and a stable
# release :latest too (publish-release.yml).
IMAGE = seams.get("AERIE_RELEASE_IMAGE") or "ghcr.io/aquilaelabs/aerieos"
FOLLOWED = ("dev", "latest")
# The one line of a release's aerieos-image-VER.digest: the image by digest.
IMAGE_LINE = re.compile(r"([a-z0-9][a-z0-9._/:-]{0,200})@(sha256:[0-9a-f]{64})")
# How many of the newest releases are asked for one that names its image.
IMAGE_LOOK = 3
# The release line updates follow, X.Y, when the install names one
# (AERIE_RELEASE_LINE, a stick's aerieos.env line the boot hands the
# controller's environment): releases and dev builds of that line alone are
# offered. Anything else named there is no line, and every release is.
LINE = re.compile(r"v?(\d+)\.(\d+)")

# What a check says when the list holds no release for the normal channel.
NO_RELEASE = "no published release"
_lock = threading.Lock()
_latest = {"version": "", "tag": "", "at": 0, "error": "", "checking": False, "url": "", "dev": {"version": "", "tag": "", "url": ""}}
_version = lambda: ""       # noqa: E731 (configured)
_bare = lambda: False       # noqa: E731
_channel = lambda: "normal"  # noqa: E731 (configured: the release channel picked)
_debug = lambda: False      # noqa: E731 (configured: a controller in debug mode)
_window = lambda: ("", 4)   # noqa: E731 (the update window: day, hour)
_apply = lambda v: None     # noqa: E731 (queue the update to version v: what the queue answered, an error in it for a refusal)
_waiting = lambda: False    # noqa: E731 (configured: a slot is written and waits for its restart)
# The signer lines this install holds (apps.signers: config/release-signers),
# or None where nothing says, and every release is then taken as one it can check.
_signers = lambda: None     # noqa: E731 (configured)
# The names a signer line starts with, which say the channel it signs for
# (the updater's own rule, osimage.tag_namespaces and the installer's
# release_signed): a stable release takes the first alone, a pre-release either.
SIG_RELEASE, SIG_DEV = "aerieos-release", "aerieos-dev"
_went = lambda: ("", "")    # noqa: E731 (configured: the bare-metal update that last went back, count.went_back)
_fell = lambda: ""          # noqa: E731 (configured: AerieOS's own word that this boot fell back, the census's fell_back)
_tried = lambda: ""         # noqa: E731 (configured: the release the last image update here named)
# What the window last tried, on which day, how often, and whether its job was queued.
_applied = {"version": "", "day": "", "tries": 0, "queued": False}
# How often one window day tries a release whose job was never queued.
TRIES = 2
# Drafts: a controller in debug mode on the dev channel
# holding a token for AerieOS's repository sees its draft releases too,
# and updates from one by fetching its files with that token.
_draft_token = lambda: ""   # noqa: E731 (configured)
_drafts = {}                # tag: its assets, from the last check that saw drafts
_fetch = {"tag": "", "at": 0, "error": "", "done": False}
_versions = []              # {tag, draft}, newest first, from the last check
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def configure(*, version, bare_metal, window=None, apply=None, channel=None, debug=None, draft_token=None, waiting=None,
              went_back=None, fell_back=None, tried=None, signers=None):
    globals().update(_signers=signers or _signers,
                     _version=version, _bare=bare_metal, _window=window or _window, _apply=apply or _apply,
                     _waiting=waiting or _waiting, _went=went_back or _went, _fell=fell_back or _fell, _tried=tried or _tried,
                     _channel=channel or (lambda: "normal"), _debug=debug or (lambda: False),
                     _draft_token=draft_token or (lambda: ""))


def asked(url=None, direct=False):
    """The addresses the releases list is asked at, in turn: the project's
    site and then where the releases are kept, for an install on the
    default; one address alone for a stand-in, and for an ask that carries
    a token (`direct`), which goes to the far end by its own name and
    nowhere else."""
    url = RELEASES_URL if url is None else url
    if url == RELEASES_FAR and not direct:
        return addresses.RELEASES
    return (url + ("?per_page=100" if url.startswith("https://") else ""),)


# How many releases one page of the list holds: the most the far end gives.
PAGE = 100


def latest_asked(direct=False):
    """Where the newest stable release alone is asked, for a read whose page
    was full and held none: the site's address and the far one, the far one
    alone for an ask that carries a token, and nowhere for a stand-in, which
    is one file."""
    if RELEASES_URL != RELEASES_FAR:
        return ()
    return addresses.RELEASE_LATEST[1:] if direct else addresses.RELEASE_LATEST


def _token():
    """The token drafts are asked with: on the dev channel alone, and only
    ever to GitHub's own API."""
    if channel() != "dev" or not RELEASES_URL.startswith("https://api.github.com/"):
        return ""
    try:
        return str(_draft_token() or "")
    except Exception:                                               # noqa: BLE001 (no token is the answer)
        return ""


def channel():
    """The channel in force."""
    return "dev" if _channel() == "dev" else "normal"


def in_window(now=None):
    """Whether this hour is the update window the person set:
    daily or one weekday, at the hour named; "" is no window, the default,
    and nothing is applied by itself then."""
    day, hour = _window()
    if not day:
        return False
    t = time.localtime(now if now is not None else time.time())
    if day != "daily" and DAYS[t.tm_wday] != day:
        return False
    return t.tm_hour == int(hour)


def window_pass(now=None):
    """One look, every few minutes from the loop: in the window with a
    newer release, the update is queued (the own node's job: the image on
    AerieOS, the installer elsewhere), and said where the job's log and the
    bell say the rest. Returns what it queued.

    A release is marked tried for the day only once its job is queued: a
    try that was refused or raised is made again at a later look, TRIES
    times a day at most, so one bad moment does not cost the window and a
    lasting refusal is not asked every few minutes. The next window day
    tries a release still not running again, unless its slot is written
    and waits for the restart (`waiting`), which a second write would only
    repeat. A release this install took and went back from is never
    tried again by itself."""
    v = newer() if _bare() else ""
    if not v or not in_window(now):
        return ""
    day = time.strftime("%Y-%m-%d", time.localtime(now if now is not None else time.time()))
    if _applied.get("version") != v or _applied.get("day") != day:
        _applied.update(version=v, day=day, tries=0, queued=False)
    if _applied["queued"] or _applied["tries"] >= TRIES:
        return ""
    # A release this install went back from is a person's to try again.
    if back_from(v):
        return ""
    waits = False
    with contextlib.suppress(Exception):                            # no word of the slot is no reason to hold the window
        waits = bool(_waiting())
    if waits:
        return ""
    _applied["tries"] += 1
    try:
        r = _apply(v)
    except Exception as e:                                          # noqa: BLE001 (said, and a later look tries again)
        print(f"[dashboard] update window: {type(e).__name__}: {e}", flush=True)
        return ""
    if queued(r):
        _applied["queued"] = True
        return v
    return ""


def queued(answer):
    """Whether what `apply` answered says the update's job is queued: an
    answer with an error, or False, is a try that was refused; anything
    else is taken as queued."""
    if answer is False:
        return False
    return not (isinstance(answer, dict) and answer.get("error"))


def tag_kind(tag):
    """"stable" for a stable release's tag, "pre" for a pre-release's, ""
    for anything else."""
    t = str(tag or "")
    return "stable" if STABLE_TAG.fullmatch(t) else "pre" if PRE_TAG.fullmatch(t) else ""


def parse(v):
    """(major, minor, patch) of a released version, or None for anything
    else (a dev build, unstamped)."""
    m = VER.match(str(v or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None


def parse_dev(v):
    """(major, minor, patch, ordinal) of a dev build or any pre-release, or its tag, or None."""
    m = DEV.match(str(v or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None


def rank(v):
    """Where a version stands across both channels: a release above every
    dev build heading for it, a dev build by its ordinal; None for neither."""
    r = parse(v)
    if r:
        return (*r, 10 ** 9)
    return parse_dev(v)


def line():
    """The release line this install follows, "0.9", or "" for every one."""
    m = LINE.fullmatch(os.environ.get("AERIE_RELEASE_LINE", "").strip())
    return f"{int(m.group(1))}.{int(m.group(2))}" if m else ""


def on_line(tag, want):
    """Whether a release's tag is of the line `want` ("" takes every one)."""
    r = rank(str(tag or "").lstrip("v"))
    return bool(r) and (not want or f"{r[0]}.{r[1]}" == want)


def _read():
    """What the releases list says now, for the record: ({version, tag, url}
    of the newest release when there is one, with the dev channel's newest
    under dev when the list was read, why not). The versions debug mode
    picks from and the drafts' files are kept as it reads."""
    version, tag, url, error = "", "", "", ""
    token = _token()
    follow = line()
    try:
        # A page long enough that dev builds never push the newest release off it.
        def get(url_, wait):
            req = urllib.request.Request(url_, headers={"Accept": "application/json", "User-Agent": "aerieos-release"})
            if token:
                req.add_unredirected_header("Authorization", f"Bearer {token}")
            with urllib.request.urlopen(req, timeout=min(TIMEOUT, wait) if wait else TIMEOUT) as r:   # noqa: S310 (our releases, or a test's file://)  # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected
                return json.loads(r.read(8 << 20) or b"[]")
        rows = addresses.first(asked(direct=bool(token)), get)
        # A full page with no stable release in it says nothing about
        # whether there is one: a hundred dev builds after a release hid it
        # from the channel that takes nothing else. The newest stable
        # release is asked for by itself then, and read as a row like the
        # rest: its tag still says what it is.
        if isinstance(rows, list) and len(rows) >= PAGE and latest_asked() \
                and not any(isinstance(x, dict) and tag_kind(x.get("tag_name")) == "stable" for x in rows):
            try:
                one = addresses.first(latest_asked(direct=bool(token)), get)
            except (OSError, ValueError):
                one = None
            if isinstance(one, dict):
                rows.append(one)
        # The stable channel's: a release whose tag is a stable release's
        # (tag_kind), whatever the pre-release flag beside it says. The flag
        # is the git host's, flipped by whoever can edit a release; the tag
        # is what the release's files are signed for. A stable release's
        # draft too where asked with the token. Both channels keep to the
        # release line the install follows, where it names one.
        live = [x for x in rows if isinstance(x, dict) and (token or not x.get("draft")) and tag_kind(x.get("tag_name")) == "stable"
                and on_line(x.get("tag_name"), follow)]
        live.sort(key=lambda x: parse(x.get("tag_name")), reverse=True)
        if live:
            tag = str(live[0].get("tag_name") or "")
            version = ".".join(str(n) for n in parse(tag))
            url = str(live[0].get("html_url") or "")
        else:
            error = f"{NO_RELEASE} on the {follow} line" if follow else NO_RELEASE
        # The dev channel's newest: a pre-release whose tag is a dev
        # build's, never taken on the normal channel; a draft only where
        # it was asked with the token (debug mode, the dev channel).
        dev = [x for x in rows if isinstance(x, dict) and (token or not x.get("draft")) and parse_dev(x.get("tag_name"))
               and (x.get("prerelease") or x.get("draft")) and on_line(x.get("tag_name"), follow)]
        dev.sort(key=lambda x: parse_dev(x.get("tag_name")), reverse=True)
        devrec = {"version": str(dev[0]["tag_name"]).lstrip("v"), "tag": str(dev[0]["tag_name"]), "url": str(dev[0].get("html_url") or ""),
                  "draft": dev[0].get("draft") is True} if dev else {"version": "", "tag": "", "url": "", "draft": False}
        # Every version there is, newest first, for debug mode's picker.
        picks = [x for x in rows if isinstance(x, dict) and rank(str(x.get("tag_name") or "").lstrip("v"))
                 and (token or not x.get("draft"))]
        picks.sort(key=lambda x: rank(str(x["tag_name"]).lstrip("v")), reverse=True)
        _versions[:] = [{"tag": str(x["tag_name"]), "draft": x.get("draft") is True} for x in picks[:40]]
        if token:
            _drafts.clear()
            _drafts.update({str(x["tag_name"]): [a for a in x.get("assets") or [] if isinstance(a, dict)]
                            for x in rows if isinstance(x, dict) and x.get("draft") and x.get("tag_name")})
    except (OSError, ValueError) as e:
        # Said plainly to the page; the library's own reason is the log's.
        print(f"[dashboard] release check: the releases did not answer: {e}"[:400], flush=True)
        error = "the releases did not answer"
        devrec = None
    return {**({"version": version, "tag": tag, "url": url} if version else {}),
            **({"dev": devrec} if devrec is not None else {})}, error


def check():
    """Ask what the newest published release is, now. The record."""
    import checks
    return checks.guarded(_lock, lambda: _latest, _read)


def latest():
    with _lock:
        return dict(_latest)


def _running():
    """Where the build running stands (rank), or None for an unstamped one."""
    now = rank(_version()) or rank(str(_version() or "").split("+")[0]) or parse(str(_version() or "").split("-")[0])
    if now and len(now) == 3:
        now = (*now, 10 ** 9)
    return now


def checkable(version):
    """Whether this install holds a signer for release `version`, so an
    update to it could verify at all: a stable release needs a stable
    signer's line, a pre-release any signer's. Asked before anything is
    offered, as the updater asks before anything is fetched. True where
    nothing says which signers the install holds."""
    try:
        keys = _signers()
    except Exception:                                               # noqa: BLE001 (no word of the signers holds nothing back)
        keys = None
    if keys is None:
        return True
    names = {k.split(None, 1)[0] for k in keys if k.split()}
    kind = tag_kind("v" + str(version or "").lstrip("v").split("+")[0])
    if kind == "stable":
        return SIG_RELEASE in names
    return kind == "pre" and bool(names & {SIG_RELEASE, SIG_DEV})


def offer():
    """(the version to offer, the newer one this install cannot check): the
    newest on the channel in force when it is newer than the build running
    and this install holds a signer for it, and "" beside it. Where the
    newest is one it cannot check (a stable release, on an install whose
    build names no stable signer yet), the newest it can check is offered
    in its place, a pre-release on either channel since a later build is
    what brings the signer, and the one it cannot check is named beside it;
    "" is offered where there is none.

    On the normal channel a released version alone is the newest; on the
    dev channel the newest of the releases and the dev pre-releases. Both
    by rank, so a dev build moves to a later dev build (dev channel) or to
    the release it was heading for (either channel: a build that picked
    Releases again is offered the release)."""
    lt = latest()
    now = _running()
    if not now:
        return "", ""
    stable, dev = lt.get("version", ""), (lt.get("dev") or {}).get("version", "")
    ahead = lambda v: bool(rank(v)) and rank(v) > now   # noqa: E731
    best = max((v for v in ((stable, dev) if channel() == "dev" else (stable,)) if ahead(v)), key=rank, default="")
    if not best or checkable(best):
        return best, ""
    return max((v for v in (stable, dev) if ahead(v) and checkable(v)), key=rank, default=""), best


def newer():
    """The version an update is offered to, or "": offer()'s first."""
    return offer()[0]


def went_back():
    """The update this install took and went back from, or {}: {version,
    on, said, key}. `version` is the release that did not come up ("" where
    nothing here names it), `on` the build running, `said` the one sentence
    for a person, `key` what a dismissal holds to. A bare-metal install
    reads the installer's own note of it (count.went_back), which stands
    until a build at or past that release runs; AerieOS says a boot that
    fell back to the slot before (the census's fell_back), which stands
    until the next update is written, and the release is the one last
    asked for here when that is newer than the build running."""
    if not _bare():
        return {}
    on = str(_version() or "").split("+")[0]
    now = _running()
    try:
        rel, mark = _went()
        fell = str(_fell() or "")
    except Exception:                                               # noqa: BLE001 (no word of it is nothing to say)
        return {}
    version, key = "", ""
    if fell:
        with contextlib.suppress(Exception):
            version = str(_tried() or "")
        if not (rank(version) and now and rank(version) > now):
            version = ""
        key = f"update-back:{version or 'image'}@{on}"
    elif rel and rank(rel) and now and rank(rel) > now:
        version, key = rel, "update-back:" + "@".join(str(mark).split())
    if not key:
        return {}
    said = (f"{version} did not come up, so this install is back on {on or 'the build before'}" if version
            else f"The last update did not come up, so this install is back on {on or 'the build before'}")
    return {"version": version, "on": on, "said": said, "key": key}


def back_from(v, back=None):
    """Whether `v` is the release this install went back from: the one
    named, or any where AerieOS fell back and nothing names which. `back`
    is went_back's answer where the caller holds it already."""
    back = went_back() if back is None else back
    return bool(back) and back["version"] in ("", str(v or ""))


def status():
    """What the page draws: nothing on a container install. The channel in
    force, the dev channel's newest, and in debug mode every version to pick."""
    if not _bare():
        return {}
    lt = latest()
    dev_latest = (lt.get("dev") or {}).get("version", "")
    # No release yet is no fault on the dev channel once it has a newest of its own to say.
    error = lt.get("error", "")
    if error.startswith(NO_RELEASE) and channel() == "dev" and dev_latest:
        error = ""
    back = went_back()
    v, beyond = offer()
    # The page of the release on offer, which says what it contains: the
    # stable release's or the dev channel's newest, whichever is offered.
    notes = (lt.get("url", "") if v and v == lt.get("version") else (lt.get("dev") or {}).get("url", "") if v and v == dev_latest else "")
    return {"running": _version(), "latest": lt.get("version", ""), "newer": v, "at": lt.get("at", 0),
            "error": error, "url": lt.get("url", ""), "newer_url": notes if notes.startswith("https://") else "",
            # A newer release this build holds no signer for, so it cannot
            # check it yet: `newer` is then the one to take first, or ""
            # where nothing it can check is out.
            "uncheckable": beyond,
            # An update taken and gone back from, and whether the one on
            # offer is that same release: tried once already, not news.
            "went_back": {k: back[k] for k in ("version", "on", "said")} if back else {},
            "newer_went_back": bool(v) and back_from(v, back),
            "channel": channel(), "pick": list(_versions) if _debug() else [], "dev_latest": dev_latest,
            "dev_draft": bool((lt.get("dev") or {}).get("draft")), "draft_fetch": dict(_fetch)}


def is_draft(tag):
    """Whether `tag` is a draft the last check saw (with the token)."""
    return bool(_token()) and str(tag) in _drafts


# What an AerieOS update takes from a release's folder (osimage).
def _os_files(tag):
    ver = str(tag).lstrip("v")
    return {f"aerieos-os-{ver}.iso", f"aerieos-os-{ver}.iso.sha256", f"aerieos-os-{ver}.attestation.jsonl",
            "SHA256SUMS", "SHA256SUMS.sig"}


def fetch_draft(tag, dest):
    """The draft's AerieOS files fetched into `dest` with the token, as
    a folder update reads them: "" or why. Said on the Updates section as it
    goes (status's draft_fetch)."""
    token = _token()
    assets = _drafts.get(str(tag)) or []
    want = _os_files(tag)
    got = [a for a in assets if a.get("name") in want and str(a.get("url") or "").startswith("https://api.github.com/")]
    need = 2 * sum(int(a.get("size") or 0) for a in got)
    with contextlib.suppress(OSError):
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if shutil.disk_usage(os.path.dirname(dest)).free < need:
            _fetch.update(tag=str(tag), at=int(time.time()), error=f"no room for the draft's {need >> 20} MB here", done=False)
            return _fetch["error"]
    _fetch.update(tag=str(tag), at=int(time.time()), error="", done=False)
    if not token or not any(str(a.get("name")).endswith(".iso") for a in got):
        _fetch["error"] = f"{tag} is not a draft this controller can see, or it carries no AerieOS image yet"
        return _fetch["error"]
    try:
        os.makedirs(dest, exist_ok=True)
        for a in got:
            req = urllib.request.Request(str(a["url"]), headers={"Accept": "application/octet-stream", "User-Agent": "aerieos-release"})
            req.add_unredirected_header("Authorization", f"Bearer {token}")
            with urllib.request.urlopen(req, timeout=600) as r, open(os.path.join(dest, str(a["name"])), "wb") as f:  # noqa: S310 (GitHub's API, checked above)  # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected
                shutil.copyfileobj(r, f, 1 << 20)
    except (OSError, ValueError) as e:
        _fetch["error"] = f"the draft's files did not come: {e}"[:200]
        return _fetch["error"]
    _fetch["done"] = True
    return ""


def signed_image(follow):
    """What the newest signed release says its container image is, for the
    tag of it somebody follows (`dev`: every published release; `latest`:
    the stable ones): {tag, image, digest, ref, signed}, ref the image by
    its digest and signed who signed the release's list of files. {why}
    where none says: no release published, or none whose list this install
    takes (the one check the Library's downloads make, apps._signed_list).
    A release whose list is not taken is passed over for the one before
    it, since what it names is nobody's word; one that is signed and names
    no image, or whose image file is not the one its list names, ends the
    look with that said, never an older release's image in its place.
    Published releases alone, asked without a token."""
    import apps
    kinds = ("stable",) if follow == "latest" else ("stable", "pre")
    try:
        rows = json.loads(addresses.first(asked(), lambda u, wait: apps._get(u, 8 << 20, wait=wait)))
    except (OSError, ValueError) as e:
        return {"why": f"the releases did not answer: {e}"[:200]}
    live = [r for r in rows if isinstance(r, dict) and not r.get("draft") and tag_kind(r.get("tag_name")) in kinds]
    live.sort(key=lambda r: rank(str(r["tag_name"]).lstrip("v")), reverse=True)
    why = "there is no published release"
    for rel in live[:IMAGE_LOOK]:
        tag = str(rel["tag_name"])
        listed, signature, refused = apps._signed_list(rel)
        if listed is None:
            # Not taken: said if no release before it answers either.
            why = refused
            continue
        name = f"aerieos-image-{tag.lstrip('v')}.digest"
        asset = next((a for a in rel.get("assets") or [] if isinstance(a, dict) and a.get("name") == name), None)
        if name not in listed or not asset:
            return {"tag": tag, "why": f"{tag} is signed and names no image: it was made before a release said which image is its own"}
        try:
            body = apps._get(apps._where(asset), 4096)
        except (OSError, ValueError) as e:
            return {"tag": tag, "why": f"{tag}'s {name} did not come: {e}"[:200]}
        m = IMAGE_LINE.fullmatch(body.decode("utf-8", "replace").strip())
        if hashlib.sha256(body).hexdigest() != listed[name] or not m:
            return {"tag": tag, "why": f"{tag}'s {name} is not the file its signed list names, so which image is {tag}'s cannot be told"}
        return {"tag": tag, "image": m.group(1), "digest": m.group(2), "ref": f"{m.group(1)}@{m.group(2)}", "signed": signature}
    return {"why": why}


def written(os_image):
    """The version an update wrote to an AerieOS machine's other slot, where
    that slot boots next and a restart is all that is left, else "": what
    the own machine's census says of its image (os_image)."""
    o = os_image if isinstance(os_image, dict) else {}
    return str(o.get("next_version") or "") if o.get("next") and o.get("next") != o.get("slot") else ""


def attention(own_node_id, os_image=None):
    """The bell's rows for a bare-metal install: an update it took and went
    back from (kind update-back), keyed on that going back so a dismissal
    holds until another; and a newer release (kind release), keyed on the
    version it would move to, so a dismissal holds until the next one. A
    release this install went back from is said by the first row alone,
    never offered beside it as if it had not been tried. Where the newest
    version, or a later one, is written to the other slot already, the
    release row says a restart finishes it (`waits`), under a key of its
    own: the update is no longer the news."""
    if not _bare() or not own_node_id:
        return []
    back = went_back()
    rows = [{"kind": "update-back", "id": own_node_id, "version": back["version"], "on": back["on"],
             "said": back["said"], "key": back["key"]}] if back else []
    (v, beyond), w = offer(), written(os_image)
    if w and (not v or v == w or (rank(v) and rank(w) and rank(w) >= rank(v))):
        rows.append({"kind": "release", "id": own_node_id, "from": _version(), "to": w, "waits": True, "key": f"release-restart:{w}"})
    elif v and not back_from(v, back):
        rows.append({"kind": "release", "id": own_node_id, "from": _version(), "to": v, "key": f"release:{v}",
                     # The release this one is the step to, where there is one.
                     **({"then": beyond} if beyond else {})})
    return rows


def wants_check():
    """Whether the loop asks now: on its cadence (weekly unless set), from
    when it last ran, which outlives a restart; and once after a start, since
    the answer itself is kept in memory and a restart forgot it, which left
    the page saying nothing was checked and the window with nothing to apply
    until the cadence came round. Never while the check is off."""
    import checks
    if checks.every("release") is None:
        return False
    return not latest().get("at") or checks.due("release", checks.stamped("release"))


def start():
    """The check on a thread, a while after the start, then on its cadence
    (checks.py: weekly unless set), and the window looked at every ten
    minutes between checks."""
    def loop():
        time.sleep(BOOT_DELAY)
        import checks
        while True:
            try:
                if wants_check():
                    check()
                    checks.stamp("release")
                window_pass()
            except Exception as e:                                  # noqa: BLE001 (the loop outlives one bad pass)
                print(f"[dashboard] release check: {type(e).__name__}: {e}", flush=True)
            time.sleep(600)
    threading.Thread(target=loop, name="release-check", daemon=True).start()
