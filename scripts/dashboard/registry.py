"""Projects by id.

A project has three things that used to be one: a permanent number (its id),
the directory it lives in under /workspace, and the name people see. The
directory is still what every store keys a project by (the notebook, the
settings, the containers, the sessions, Claude Code's own paths), so nothing
of those moved; what changed is that a directory is never handed out twice.
A name taken by a live project, one in the trash or one deleted for good gets
the next free directory (Name-2, Name-3), and the name shown stays Name. So
a restore always fits back where it was, a new project never inherits an old
one's notebook or containers, and a rename is the shown name alone.

projects.json: {"next": N, "projects": {dir: {"id", "name", "state", "at",
"moved"}}}, state being live, trashed or purged, and moved when it last
changed (the trash's "deleted 2 min ago"). A project (repos.py) is a
record of its own in state `repos`: a key shaped like a directory and counted
as one, so no folder ever takes it, though none is on disk; its id and name
are the project's, and every repository is in one, keeping its own record,
folder and name. A project's name is a title (spaces and punctuation kept,
title); a repository's is GitHub's (clean_name). Each is unique among its
own kind, so a project and its repository may share one. Only AerieOS
makes a repository: a folder made by hand on the share is not one. On the
first run every folder already there is recorded, which is the whole
migration.
"""
import contextlib
import json
import os
import re
import threading
import time
from pathlib import Path

import statefile

FILE = None
WORKSPACE = None
write_json = None
TRASH = ".trash"
STATES = ("live", "trashed", "purged", "repos")
# The states a name is taken in: a live project's, and a project of
# repositories'.
NAMED = ("live", "repos")
# GitHub's for a repository's name: a project is one,
# or becomes one, and a name GitHub would refuse or rewrite is not one to show.
NAME_MAX = 100

_lock = threading.RLock()
# The file held against every other process too (a verb adopting a folder
# from a shell while the server brings its records in step): taken inside
# _lock by whatever reads the records, changes them and saves, and never by
# a look that changes nothing, which a status read makes many times.
_file = statefile.FileLock(lambda: FILE)
_cache = {"mtime": None, "data": None}
# Whether this process has read or written the records' file: one that was
# there and is gone is a state being moved away, not a first run.
_had = {"file": False}


def configure(*, state, workspace, write_json):
    globals().update(FILE=Path(state) / "projects.json", WORKSPACE=Path(workspace),
                     write_json=write_json)
    _cache.update(mtime=None, data=None)
    _had["file"] = False


def _load():
    # What the file is, looked at once a request (statefile.sig):
    # a status read asked here some seven hundred times.
    m = statefile.sig(FILE) if FILE is not None else None
    if m is not None and m == _cache["mtime"] and _cache["data"] is not None:
        return _cache["data"]
    try:
        text = FILE.read_text()
        _had["file"] = True
        d = json.loads(text)
    except (OSError, ValueError, AttributeError):
        d = {}
    if not isinstance(d, dict):
        d = {}
    ps = d.get("projects") if isinstance(d.get("projects"), dict) else {}
    d = {"next": int(d.get("next") or 1), "projects": {
        str(k): v for k, v in ps.items() if isinstance(v, dict)}}
    _cache.update(mtime=m, data=d)
    return d


def _save(d):
    write_json(FILE, d)
    _had["file"] = True
    statefile.forget(FILE)
    m = statefile.sig(FILE)
    _cache.update(mtime=m, data=d if m is not None else None)


@contextlib.contextmanager
def _writing():
    """For a read of the records, a change and a save as one: this
    process's threads held, then every other process, so the records
    loaded inside are the file as it is and no other writer's save is
    lost under this one."""
    with _lock, _file:
        yield


def _add(d, dirname, name, state="live"):
    n = d["next"]
    d["next"] = n + 1
    d["projects"][dirname] = {"id": n, "name": name, "state": state, "at": int(time.time())}
    return d["projects"][dirname]


def _folders(top):
    """The folders in `top` by name, none for a `top` that is not there.
    Raises OSError where the listing, or the look at one entry, fails: a
    share that drops half-way is not a shorter list."""
    out = set()
    try:
        with os.scandir(top) as entries:
            for e in entries:
                if not e.name.startswith(".") and e.is_dir():
                    out.add(e.name)
    except (FileNotFoundError, NotADirectoryError):
        return set()
    return out


def _there(top, name):
    """Whether folder `name` is in `top` now, by a look at it alone: what
    a listing read a moment ago cannot say of a folder made or moved
    since."""
    try:
        return (top / name).is_dir()
    except OSError:
        return False


def _on_disk():
    """(live dirs, trashed dirs) as the workspace holds them now, or None
    where it could not be read whole. A listing cut short is no answer: a
    record follows its folder, and every space the listing had not reached
    would be taken for gone, purged, and its owners put away at the next
    start."""
    try:
        return _folders(WORKSPACE), _folders(WORKSPACE / TRASH)
    except OSError:
        return None


def sync():
    """Bring the records in step with the disk. Only AerieOS makes a
    project (create, clone, an imported archive: claim); a folder made by
    hand on the share is not one and is not listed.
    The one exception is the first run, when every folder already there is
    recorded, which is the whole migration. After that a record follows its
    folder: gone from the workspace it is trashed or purged, and moved back
    by hand from the trash it is live again."""
    on_disk = _on_disk()
    if on_disk is None:
        # The workspace could not be read: the records stay as they are,
        # and nothing is written, a first run's record least of all.
        with _lock:
            return _load()
    live, gone = on_disk
    with _lock:
        first = not FILE.exists()
        d = _load()
        if first and _had["file"]:
            # The file this process read or wrote is gone: the state was
            # moved aside (a reset, a landing) and a restart is coming.
            # Nothing is recorded into the emptied folder, where a record
            # with no stamp beside it is a state no start takes.
            return d
        if not _bring(d, live, gone, first):
            return d
        # Something to save: under the file's lock, and from the file as it
        # is now where another process wrote it since this pass read it.
        with _file:
            if first != (not FILE.exists()) or (not first and statefile.sig(FILE) != _cache["mtime"]):
                _cache.update(mtime=None, data=None)
                first = not FILE.exists()
                d = _load()
                if not _bring(d, live, gone, first):
                    return d
            _save(d)
        return d


def _bring(d, live, gone, first):
    """The records in `d` brought in step with the folders found (sync):
    whether anything changed."""
    ps, changed = d["projects"], first
    if first:
        for name in sorted(live):
            _add(d, name, unique_name(name, but=name))
        for name in sorted(gone - live):
            # A numbered delete from before ids (X-2) was X.
            _add(d, name, re.sub(r"-\d+$", "", name), "trashed")["legacy"] = True
    # A name stored before GitHub's rules held here ("Tundra Lens", or a
    # clash numbered "Name (2)") is brought to them once, as it would have
    # been given: numbered if another live project already has it. A
    # repository's name alone: a project's keeps its spaces and
    # punctuation.
    for name, r in ps.items():
        was = str(r.get("name") or "")
        if was and r.get("state") != "repos" and not r.get("project") and clean_name(was) != was:
            r["name"] = clean_name(was) or name
            if r.get("state") == "live":
                r["name"] = unique_name(r["name"], but=name)
            changed = True
    # Not a folder of the projects there, and records say there were: the
    # disk is not (not mounted yet, a stick's hold, a move landed before
    # its folder was named), not every project gone at once. A purge has
    # no way back and takes the owners with it.
    absent = not live and not gone
    for name, r in ps.items():
        st = r.get("state")
        if st == "live" and name not in live:
            if absent:
                continue
            # The folders were listed before the records were read: one
            # made since (a create's, claimed in between) or put back
            # since is in the workspace though the listing lacks it, and
            # its record was purged, the space listed with nothing in it
            # and the folder left unlisted. The folder is looked at itself
            # before its record leaves it; the next listing has it.
            if _there(WORKSPACE, name):
                continue
            r["state"] = "trashed" if name in gone or _there(WORKSPACE / TRASH, name) else "purged"
            changed = True
        elif st == "trashed" and name in live and name not in gone:
            # Put back by hand with a mv: the same folder, so the same
            # project. One made by hand while the trashed one is still
            # in the trash is not, and stays unlisted.
            r["name"] = unique_name(str(r.get("name") or name), but=name)
            r["state"] = "live"
            changed = True
        elif st == "trashed" and name not in gone and name not in live:
            # In neither listing, and in one of the two now: moved while
            # they were read (put back as the trash was listed).
            if _there(WORKSPACE / TRASH, name) or _there(WORKSPACE, name):
                continue
            r["state"] = "purged"
            changed = True
    return changed


def is_project(dirname):
    """Whether this folder is a project: recorded live, never just present."""
    r = _load()["projects"].get(str(dirname or ""))
    return bool(r) and r.get("state") == "live"


def get(dirname):
    return dict((_load()["projects"].get(str(dirname or "")) or {}))


def label(dirname):
    """The name shown for a project's directory: its own, or the directory."""
    r = _load()["projects"].get(str(dirname or ""))
    return str((r or {}).get("name") or dirname or "")


def pid(dirname):
    """The project's id as it is written, P and its number (P3), or "": the
    registry's number, never handed out twice, so it names one project for
    good where a name can change."""
    n = (_load()["projects"].get(str(dirname or "")) or {}).get("id")
    return f"P{n}" if n else ""


def labels():
    return {k: str(v.get("name") or k) for k, v in _load()["projects"].items()}


def clean_name(raw):
    """A shown name by GitHub's rules for a repository's: ASCII letters,
    digits, - _ and. only, each run of anything else one -, as GitHub turns
    "Tundra Lens" into Tundra-Lens, at most NAME_MAX, and never. or ..
    (a rename to "Tundra Lens" kept the space)."""
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", str(raw or "").strip()).strip("-")
    s = s[:NAME_MAX].strip("-")
    return "" if s in (".", "..") else s


def title(raw):
    """A project's name: what was typed, spaces
    and punctuation kept, each run of whitespace one space, no control
    character, at most NAME_MAX."""
    s = " ".join("".join(ch for ch in str(raw or "") if ch.isprintable()).split())
    return s[:NAME_MAX].strip()


def live_named(name, but=None, kind=None):
    """The live repository's directory, or the project's key, shown under
    `name` (any case), or "". `kind` "live" or "repos" asks one kind alone;
    with neither, a repository first: a project and its repository commonly
    share a name, and what a name is asked for by (a session's bb -p NAME, a
    notebook) is a repository's."""
    want = str(name or "").strip().lower()
    want_live = clean_name(name).lower()
    found = ""
    for k, r in _load()["projects"].items():
        st = r.get("state")
        if k == but or st not in NAMED or (kind and st != kind):
            continue
        shown = str(r.get("name") or k).lower()
        if st == "live" and shown == want_live:
            return k
        if st == "repos" and shown == want:
            found = found or k
    return found


def is_repos(key):
    """Whether this key is a project's, as against a repository's."""
    r = _load()["projects"].get(str(key or ""))
    return bool(r) and r.get("state") == "repos"


def repos_keys():
    """Every project's key."""
    return sorted(k for k, r in _load()["projects"].items() if r.get("state") == "repos")


def claim_repos(name):
    """A new project: its key, a directory nothing has had, made from
    its name, and its record under the name, refused where another project
    has it. The record with its key, or {error}."""
    with _writing():
        d = _load()
        shown = title(name)
        if not shown or not any(ch.isalnum() for ch in shown):
            return {"error": "a space's name needs at least one letter or digit in it"}
        if live_named(shown, kind="repos"):
            return {"error": f"{shown} is already a space's name"}
        key = new_dir(clean_name(shown) or "project")
        r = _add(d, key, shown, "repos")
        _save(d)
        return dict(r, key=key)


def drop_repos(key):
    """A project deleted (only with no repository left in it): purged,
    so its key and id are never handed out again, as a deleted
    repository's are."""
    with _writing():
        d = _load()
        r = d["projects"].get(key)
        if r is not None and r.get("state") == "repos":
            r["state"] = "purged"
            r["project"] = True             # a project's, its name kept as typed
            r["moved"] = int(time.time())
            _save(d)


def unique_name(name, but=None):
    """`name`, or `name-2`, `name-3`, as a directory is numbered: never the
    name a live project is shown under, so two clones of one repository read
    apart, and a name GitHub would take as it is."""
    name = clean_name(name)
    cand, n = name, 2
    while live_named(cand, but=but, kind="live"):
        sfx = f"-{n}"
        cand = name[:NAME_MAX - len(sfx)] + sfx
        n += 1
    return cand


def taken_dirs():
    """Every directory a new project may not have, lowercased: each record,
    purged ones too (their notebook, settings, containers and transcripts
    are kept under it, and a new project would inherit them), and anything
    on disk. The New project dialog reads it to say before Create when the
    folder will be numbered."""
    with _lock:
        ps = _load()["projects"]
        live, gone = _on_disk() or (set(), set())
        return sorted({k.lower() for k in ps} | {k.lower() for k in live | gone})


def alike(dirname):
    """What two directories share when their memories and conversations
    would: those are kept under the directory's path with every character
    that is not a letter or a digit read as a dash (preamble.py,
    transcripts.py, memory.py), so a.b and a-b are one there. Lowercased,
    as a taken directory is compared."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(dirname)).lower()


def new_dir(base):
    """A directory nothing has ever had: `base`, else base-2, base-3. Every
    record counts, purged ones too, and so does anything on disk; and one
    counts as had when a directory alike it was (alike), so no two are
    ever handed names whose memories and conversations would be one."""
    with _lock:
        taken = {alike(t) for t in taken_dirs()}
        cand, n = base, 2
        while alike(cand) in taken:
            cand = f"{base}-{n}"
            n += 1
        return cand


def claim(dirname, name):
    """Record a new project's directory under its shown name."""
    with _writing():
        d = _load()
        r = d["projects"].get(dirname)
        shown = unique_name(clean_name(name) or dirname, but=dirname)
        if r is None:
            r = _add(d, dirname, shown)
        else:
            r.update(name=shown, state="live")
        _save(d)
        return dict(r)


def forget(dirname):
    """A create that never took (a clone that failed, an archive refused,
    git init failing): its record goes, so its folder is free again and the
    next try with the name lands in it rather than in NAME-2. Only a
    record whose folder is not there: nothing was ever kept under it."""
    with _writing():
        d = _load()
        if dirname in d["projects"] and not (WORKSPACE / dirname).exists():
            d["projects"].pop(dirname)
            _save(d)
            return True
        return False


def live_dirs():
    """Every live repository's directory."""
    return sorted(k for k, r in _load()["projects"].items() if r.get("state") == "live")


def set_name(dirname, name):
    """A rename: the shown name alone, a repository's by GitHub's rules and a
    project's a title, unique among its own kind. {ok} or {error}."""
    with _writing():
        d = _load()
        r = d["projects"].get(dirname)
        if r is None or r.get("state") not in NAMED:
            return {"error": f"{dirname} is not a space"}
        kind = r.get("state")
        name = title(name) if kind == "repos" else clean_name(name)
        if not name or not any(ch.isalnum() for ch in name):
            return {"error": "a name needs at least one letter or digit in it"}
        other = live_named(name, but=dirname, kind=kind)
        if other:
            return {"error": f"{name} is already a {'space' if kind == 'repos' else 'repository'}'s name"}
        was = str(r.get("name") or dirname)
        r["name"] = name
        _save(d)
        return {"ok": True, "dir": dirname, "name": name, "was": was}


def note_project(dirname, key):
    """The project a repository last belonged to, kept on its record as it
    goes to the trash: what the trash says it belonged to, and where
    a restore puts it back."""
    with _writing():
        d = _load()
        r = d["projects"].get(str(dirname or ""))
        if r is not None:
            r["project"] = str(key or "")
            _save(d)


def last_project(dirname):
    """The project this repository belonged to when it went to the trash."""
    return str((_load()["projects"].get(str(dirname or "")) or {}).get("project") or "")


def mark(dirname, state):
    """A project's directory moved to the trash, back, or deleted for good.
    Back, its name gets a number when a live project took it meanwhile."""
    with _writing():
        d = _load()
        r = d["projects"].get(dirname)
        if r is None:
            r = _add(d, dirname, dirname, state)
        if state == "live" and r.get("state") != "live":
            r["name"] = unique_name(str(r.get("name") or dirname), but=dirname)
        r["state"] = state
        r["moved"] = int(time.time())
        _save(d)
        return dict(r)


def resolve(word):
    """A live project's directory, or a project of repositories' key,
    from what somebody typed: the directory or key itself, its id (P3), else
    a shown name that is one project's. "" when none of them."""
    word = str(word or "").strip()
    if not word:
        return ""
    ps = _load()["projects"]
    r = ps.get(word)
    if r is not None and r.get("state") in NAMED:
        return word
    # Its id, as the page and a session's name write it (P3).
    if re.fullmatch(r"[Pp]\d+", word):
        n = int(word[1:])
        for k, r in ps.items():
            if r.get("state") in NAMED and r.get("id") == n:
                return k
        return ""
    return live_named(word)
