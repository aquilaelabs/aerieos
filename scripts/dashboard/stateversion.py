#!/usr/bin/env python3
"""The version of what /config holds, and the one door every upgrade takes.

/config outlives every image: an update replaces the container and keeps
the volume, so a build reads state an older build wrote, and a rollback has
an older build read state a newer one wrote. The SQLite store carries its
schema's version (db.py's schema_migrations); the JSON stores beside it
(the accounts, the settings, the notebook, the tool packs) carried nothing,
and a one-off migrator at start was the only thing between a new build and
an old shape. This is that number, held in code rather than in a rule only
a briefed session reads:

  * /config/state.json is {"state": N, "by": VERSION, "at": TIME}: N is the
    newest numbered migration in statemigrations/ that has run on it, and
    BY the build that ran it. No state.json on a /config that holds records
    is state 0, an install from before the stamp; on one that holds nothing
    it is a fresh install, stamped current with nothing to run.
  * At start, before anything writes, gate refuses a /config NEWER than
    this build (a downgrade: put back the copy taken before the upgrade,
    `stateversion.py back`) and
    one OLDER than SUPPORTED_FROM (nothing updates from it: install fresh),
    each in one sentence, and the controller does not start. The
    entrypoint asks the same question (`stateversion.py check`) before its
    hooks run, so a refused container writes nothing at all.
  * When the state is to move, the copy of /config is taken first
    (backups/before-VERSION, the newest three kept), then migrate runs
    every numbered migration past the stamp, in order, once all the
    modules are configured, and stamps the last one that ran.

A migration is statemigrations/NNNN_name.py with run(ctx): idempotent, so a
start cut short runs it again safely, or NNNN_name.sql, a change to the
database's schema, its statements apart by blank lines (migrations/0001's
contract) and run in one transaction (one place
and one numbered sequence for every migration; migrations/ beside db.py is
the schema every supported install already has, and takes no new file). A
fresh /config runs no .py, there being nothing in it to move, and every
.sql past the floor, since its database starts at that schema. Neither is
edited once a release has shipped it (`aerie lint` holds every one above SUPPORTED_FROM that the
newest v* tag carries, byte-for-byte). Adding one moves CURRENT, since
CURRENT is the newest file.
Stdlib only, and importable on its own: the entrypoint runs it as a script.
"""
import contextlib
import json
import os
import re
import shutil
import sqlite3
import sys
import time
from pathlib import Path

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
import product  # noqa: E402  (the product's names: the database's file)

HERE = Path(__file__).resolve().parent
MIGRATIONS = HERE / "statemigrations"
FILE = "state.json"
BACKUPS = "backups"
KEEP = 3

# The oldest state this build reads, and the state the first migration in
# the tree runs from: a /config under it is refused, and one at it runs every
# migration there is. A move from a controller at this state lands. It is
# the state v0.9.0-dev.6645 wrote, the oldest release there is.
SUPPORTED_FROM = 44
# ...and that release by its version: the oldest an install updates from,
# which is also the oldest whose node agent a controller must still take
# forward (the docs say it, and the suite that enrolls a released agent
# starts from it). It moves with the floor, in the same change.
SUPPORTED_RELEASE = "0.9.0-dev.6645"

# What the copy before a migration leaves out: what grows and is not state
# (each kind paths.py lets the Settings page move: logs, the trees jobs ran
# from, each project's daily snapshots, dev-instance images in transit, the
# relay and Git view repositories rebuilt from the projects), the apps fetched
# from a release, the copies themselves, a Reset's moved-aside state, and
# lock and temporary files. The JSON records, the database, the signing keys,
# the git credentials and the wiki are all kept.
# runner-tokens is a Docker volume of its own, root-only by design and kept
# across an update by Docker, which this copy (made as the dashboard's
# account) could not read anyway.
# The install key, where an install with no secrets folder keeps it beside
# the state: it unseals every secret the copy holds, so a copy that carried
# it was the secrets in the clear for whoever read the copy. It is no
# version's (an update never changes it), and a copy put back leaves what
# is skipped where it is, so the key in place still opens what comes back.
SKIP = {BACKUPS, "logs", "snapshots", "project-snapshots", "images", "gitrelay",
        "gitview", "apps", "ci-logs", "runner-tokens", "state-held", ".install-key",
        # What a start says about itself, no version's state: the note of an
        # update that did not land, and the running server's pid.
        "update-did-not-land.txt", ".server.pid"}
SKIP_GLOBS = (".reset-*", "*.lock", "*.tmp")

# Why this start migrates nothing, when the copy before it failed; written
# to /config/state-held too, which aerie doctor says in red.
HELD = ""
HELD_FILE = "state-held"


# An update whose migration failed: /config was put back as it was and the
# start refused. This file, in /config, says which
# build and why. The same build does not try again by itself while it is
# there (each try would copy the whole state and move another aside), and a
# start that migrates clean takes it away.
FAILED_FILE = "update-did-not-land.txt"
# In a copy whose update landed: every migration it was taken for ran. A
# build of the same name that migrates again (a dev build made twice from
# one commit, each with a migration more) takes a copy of its own, where it
# reused this one and a failure put back the state from before the first.
LANDED = ".landed"
# In a new /config from its first stamp until its database has had its
# schema files: a first start that ended between the two left a stamp that
# said every migration had run and a database at the floor's schema, and no
# later start ran the files. While this is there a start runs the ones the
# database does not say it has had.
FRESH_FILE = "state-fresh"
# The version this start's copy was taken for (gate), which is how migrate
# finds the copy to put back.
_COPY = {"version": ""}


def failed_before(state, version):
    """What FAILED_FILE says when it is about this build, else ""."""
    try:
        lines = (Path(state) / FAILED_FILE).read_text().splitlines()
    except OSError:
        return ""
    return "\n".join(lines[1:]).strip() if lines and lines[0].strip() == f"build {version}" else ""


def _held(state, why):
    """Say why the state is held, or clear it once nothing is."""
    f = Path(state) / HELD_FILE
    with contextlib.suppress(OSError):
        if why:
            f.write_text(why + "\n")
        else:
            f.unlink(missing_ok=True)

# A /config holding any of these has been used: one without state.json is
# state 0, not a fresh install.
RECORDS = ("users.json", *product.every("{slug}.db"), "settings.json", "projects.json",
           "roadmap.json", "bugs.json", "rules.json")


def migrations():
    """[(number, path)] of statemigrations/NNNN_*.py and NNNN_*.sql, in
    order: one numbered sequence for /config's files and the database's
    schema."""
    if not MIGRATIONS.is_dir():
        return []
    return sorted((int(p.name[:4]), p) for p in MIGRATIONS.iterdir()
                  if re.fullmatch(r"\d{4}_[A-Za-z0-9_]+\.(?:py|sql)", p.name))


def current():
    """The state this build writes: its newest migration's number, or the
    floor's where no migration is past it."""
    ms = migrations()
    return max(ms[-1][0], SUPPORTED_FROM) if ms else SUPPORTED_FROM


def build_version():
    """This build's version: the image's AERIE_VERSION, else the tree's
    VERSION file (a checkout run by hand), else "unknown"."""
    v = (os.environ.get("AERIE_VERSION") or "").strip()
    if not v:
        with contextlib.suppress(OSError):
            v = (HERE.parent.parent / "VERSION").read_text().strip()
    return v or "unknown"


def read(state):
    """(state number, the build that wrote it) of `state`, or (None, "") for
    a /config with no stamp. A stamp that cannot be read is refused rather
    than guessed: a guess is how an old build migrates a newer /config."""
    p = Path(state) / FILE
    try:
        d = json.loads(p.read_text())
    except FileNotFoundError:
        return None, ""
    except (OSError, ValueError) as e:
        raise ValueError(f"{p} cannot be read ({e})") from None
    n = d.get("state") if isinstance(d, dict) else None
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        raise ValueError(f"{p} holds no state number")
    return n, str(d.get("by") or "")


def used(state):
    """Whether `state` holds any record: a fresh /config holds none."""
    return any((Path(state) / r).exists() for r in RECORDS)


def stamp(state, n, version=None):
    """Write the stamp. Atomic, so a reader never meets half of it."""
    import statefile
    statefile.write_json(Path(state) / FILE, {"state": int(n), "by": version or build_version(),
                                              "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")})


def refusal(state, version=None):
    """The one sentence that keeps this build off `state`, or "" when it
    may start on it."""
    version = version or build_version()
    try:
        n, by = read(state)
    except ValueError as e:
        return (f"AerieOS {version} will not start: {e}, so which build wrote this /config is not "
                f"known. Restore {FILE} from a copy under {Path(state) / BACKUPS}, or put back the "
                f"build that wrote it.")
    cur = current()
    if n is None and used(state) and SUPPORTED_FROM > 0:
        # Used, and its stamp is gone: lost, or a /config from before one
        # was kept. Which it is cannot be told, so nothing is said to be
        # beyond saving: the copies kept here are named.
        back = copy_for(state, version)
        where = way_back(state, back) if back else f"restore {state} from your own backup"
        return (f"AerieOS {version} will not start: this /config has been used and its stamp ({FILE}) is missing, so "
                f"which build wrote it is not known and nothing in it is changed: put {FILE} back from a backup of "
                f"this /config, or {where}; a /config from before AerieOS kept a stamp is one nothing updates from.")
    if n is None:
        n = 0 if used(state) else cur
    if n > cur:
        back = copy_for(state, version)
        where = way_back(state, back) if back else f"restore {state} from your own backup"
        return (f"AerieOS {version} will not start: this /config is at state {n}, written by "
                f"AerieOS {by or 'a newer build'}, and this build reads state {cur} and older. "
                f"Downgrades are not supported: start {by or 'the newer build'} again, or {where}.")
    if n < SUPPORTED_FROM:
        return (f"AerieOS {version} will not start: this /config is from "
                f"{f'AerieOS {by}' if by else 'an older build'}, which nothing updates from, "
                f"so install fresh with a new /config.")
    return ""


def wont_start(state, version=None):
    """Why this build does not start on `state`, or "": a state it may not
    read (refusal), or one this same build already failed to migrate and put
    back, which is said again with nothing touched until somebody takes the
    note away. What the boot asks before it writes anything (`check`), the
    supervisor before it starts the dashboard again, and gate()."""
    why = refusal(state, version)
    if why:
        return why
    version = version or build_version()
    again = failed_before(state, version)
    if again:
        return (f"AerieOS {version} will not start: {again}\n"
                f"It is not tried again by itself. Start the release this /config ran before{ran_before(state)}, or, "
                f"with the cause fixed, remove {Path(state) / FAILED_FILE} and start this one again.")
    return ""


def gate(state, version=None):
    """At the very start, before anything writes: refuse, or stamp a fresh
    /config, or, where the state is to move, take the copy before the
    migrations do (migrate() runs them once every module is configured).
    Exits the process on a refusal. Returns the state found."""
    why = wont_start(state, version)
    if why:
        print(why, file=sys.stderr, flush=True)
        sys.exit(78)              # EX_CONFIG: nothing to retry until /config changes
    version = version or build_version()
    _COPY["version"] = version
    n, _ = read(state)
    if n is None and not used(state):
        with contextlib.suppress(OSError):
            Path(state).mkdir(parents=True, exist_ok=True)
            (Path(state) / FRESH_FILE).touch()
        with contextlib.suppress(OSError):
            stamp(state, current(), version)
        # Its database starts at the floor's schema: migrate() runs the
        # schema files past it, and nothing else.
        _COPY["fresh"] = True
        return current()
    # A first start that ended before its schema files ran: they run now.
    _COPY["fresh"] = (Path(state) / FRESH_FILE).exists()
    n = n or 0
    if n < current():
        try:
            dest = backup(state, version)
        except OSError as e:
            # No copy, no migration: the start goes on, on the state as it
            # is, and the next one tries the copy again.
            globals()["HELD"] = f"the copy of /config before migrating could not be made ({e})"
            print(f"dashboard: /config is at state {n} and stays there: {HELD}", flush=True)
            _held(state, f"/config is at state {n} and was not upgraded: {HELD}")
            return n
        print(f"dashboard: /config is at state {n} and this build at {current()}: "
              f"copied to {dest} before migrating", flush=True)
    _held(state, "")
    return n


def backup(state, version=None):
    """Copy `state` to backups/before-VERSION, leaving out SKIP, and keep the
    newest KEEP copies. A copy already there for this version is kept as it
    is: it is the one from before the first try, and a second start after a
    failed one must not overwrite it with half-migrated state. The database
    is copied with SQLite's own backup, which is consistent where a file
    copy of a live WAL store may not be. The copy's path."""
    state = Path(state)
    name = "before-" + re.sub(r"[^A-Za-z0-9._+-]", "_", version or build_version())
    root = state / BACKUPS
    dest = root / name
    if dest.exists():
        if not (dest / LANDED).exists():
            return dest
        # The copy from an update that landed: kept under a name of its own,
        # and this migration gets the state as it is now.
        os.replace(dest, root / f"{name}~{time.strftime('%Y%m%d-%H%M%S')}")
    tmp = root / f".{name}.partial"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    # What this account cannot read (a root-only file an operator put here)
    # is left out and named, rather than holding the whole upgrade.
    unread = []

    def copy(src, dst, *, follow_symlinks=False):
        try:
            return shutil.copy2(src, dst, follow_symlinks=follow_symlinks)
        except PermissionError:
            unread.append(os.path.relpath(src, state))
            return dst
    for p in sorted(state.iterdir()):
        if _skipped(p.name):
            continue
        try:
            if p.is_file() and p.suffix == ".db":
                _copy_db(p, tmp / p.name)
            elif p.name.endswith((".db-wal", ".db-shm")):
                continue          # folded into the .db's own copy
            elif p.is_dir() and not p.is_symlink():
                shutil.copytree(p, tmp / p.name, symlinks=True, copy_function=copy,
                                ignore=lambda _d, names: [x for x in names if _skipped(x, inner=True)])
            else:
                copy(p, tmp / p.name)
        except (PermissionError, shutil.Error):
            # copytree gathers what it could not copy into one Error.
            unread.append(p.name)
    if unread:
        (tmp / "NOT-COPIED.txt").write_text("Left out of this copy, unreadable to the dashboard's account:\n"
                                           + "".join(f"  {u}\n" for u in unread))
        print(f"dashboard: the copy of /config left out what it could not read: {', '.join(unread[:10])}",
              flush=True)
    os.replace(tmp, dest)
    os.chmod(dest, 0o700)         # it holds the password hashes and the git credentials
    for old in sorted((d for d in root.glob("before-*") if d.is_dir()),
                      key=lambda d: d.stat().st_mtime)[:-KEEP]:
        shutil.rmtree(old, ignore_errors=True)
    return dest


def _skipped(name, inner=False):
    import fnmatch
    if not inner and name in SKIP:
        return True
    return any(fnmatch.fnmatch(name, g) for g in SKIP_GLOBS)


def _copy_db(src, dst):
    a = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    b = sqlite3.connect(dst)
    try:
        a.backup(b)
    finally:
        b.close()
        a.close()


def ran_before(state):
    """", AerieOS VERSION" for the release whose stamp `state` carries, the
    one it last ran, or "" where the stamp names none."""
    try:
        _, by = read(state)
    except ValueError:
        return ""
    return f", AerieOS {by}" if by else ""


def copy_for(state, version=None):
    """The copy under backups/ to put back for the build being started, or
    None: one whose own stamp says a state this build reads. Of those, the
    one this very build wrote (its stamp's `by`), else the one at the
    highest state, the newest of equals: the copy a later build took of
    what this one left, never merely the newest by time, which may hold a
    state this build refuses as it refuses the /config itself."""
    version = version or build_version()
    cur = current()
    best, key = None, None
    for d in (Path(state) / BACKUPS).glob("before-*"):
        if not d.is_dir():
            continue
        try:
            n, by = read(d)
            when = d.stat().st_mtime
        except (ValueError, OSError):
            continue
        if n is None:
            n = 0 if used(d) else None
        if n is None or n > cur or n < SUPPORTED_FROM:
            continue
        k = (by == version, n, when)
        if key is None or k > key:
            best, key = d, k
    return best


def way_back(state, copy):
    """How a refusal says to put `copy` back: by the command that does the
    swap whole, never by copying the folder over /config, since a copy
    leaves out the install key and the rest of SKIP on purpose."""
    return (f"put back {copy}, the copy kept from before the update, by running python3 {HERE / 'stateversion.py'} "
            f"back {state} as the controller's account while the controller is stopped")


def held_by_a_server(state):
    """Whether a controller is running on `state`: it holds the one-server
    lock there for its whole life."""
    import fcntl
    try:
        f = open(Path(state) / ".server.lock", "a+")           # noqa: SIM115 (closed below)
    except OSError:
        return False
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        return False
    finally:
        f.close()
    return False


def back(state, version=None):
    """Put back the copy that matches the build being started (copy_for),
    with restore's own swap: (the folder what the state held went to, the
    copy used). A ValueError says why nothing moved: a controller running
    on the state, a state this build already reads, or no copy that it
    would read."""
    if held_by_a_server(state):
        raise ValueError(f"a controller is running on {state}: stop it first, since it would go on writing into "
                         "what is moved aside")
    if not refusal(state, version):
        raise ValueError(f"this build reads {state} as it is: nothing to put back")
    copy = copy_for(state, version)
    if copy is None:
        raise ValueError(f"there is no copy under {Path(state) / BACKUPS} holding a state this build reads: "
                         "start the release this /config ran before, or restore your own backup")
    return restore(state, "", copy=copy), copy


def migrate(state, ctx, version=None):
    """Run every migration past the stamp, in order, and stamp each as it
    lands. One that fails stops the start: /config
    is put back from the copy gate took before any of them ran, a note in
    it says which migration and why (FAILED_FILE), and the process exits,
    so the release from before starts on a /config that is as it left it.
    It went on before, with a line in the log, and the new build ran on
    state half changed. Where there is no copy to put back (none could be
    taken, which gate said), nothing ran and nothing runs. The numbers
    that ran."""
    if HELD:
        return []
    n, _ = read(state)
    n = n or 0
    fresh = bool(_COPY.get("fresh"))
    # What the database says it has had, where it can be asked: a fresh
    # start taken up again runs each schema file once.
    had = set(ctx["sql_applied"]()) if fresh and ctx.get("sql_applied") else set()
    ran = []
    for num, path in migrations():
        sql = path.suffix == ".sql"
        if num <= n and not (fresh and sql and num > SUPPORTED_FROM and num not in had):
            continue
        try:
            if sql:
                ctx["sql"](path.read_text(encoding="utf-8"), num, path.name)
            else:
                _load(path).run(ctx)
        except Exception as e:                                 # noqa: BLE001 (whatever a migration raises)
            _did_not_land(state, version or _COPY["version"] or build_version(), path.name, e, ran)
            break                                              # only where nothing could be put back
        if num > n:
            stamp(state, num, version)      # a fresh one's schema files run under the stamp it has
        ran.append(num)
    if ran:
        print(f"dashboard: /config migrated to state {ran[-1]} ({', '.join(f'{x:04d}' for x in ran)})",
              flush=True)
    # Clean: the copy taken for these is marked as one whose update landed,
    # and whatever an earlier try left to say is over.
    if ran:
        name = "before-" + re.sub(r"[^A-Za-z0-9._+-]", "_", version or _COPY["version"] or build_version())
        with contextlib.suppress(OSError):
            (Path(state) / BACKUPS / name / LANDED).touch()
    with contextlib.suppress(OSError):
        (Path(state) / FAILED_FILE).unlink(missing_ok=True)
    with contextlib.suppress(OSError):
        (Path(state) / FRESH_FILE).unlink(missing_ok=True)
    return ran


def _did_not_land(state, version, name, err, ran):
    """A migration failed: /config back as it was, the note written, and
    the process ended. Returns only when there was no copy to put back."""
    why = f"its migration {name} failed ({type(err).__name__}: {err})"
    try:
        aside = restore(state, version)
    except (ValueError, OSError) as e:
        print(f"dashboard: state migration {name} failed ({type(err).__name__}: {err}) and /config could not be put "
              f"back as it was ({e}): this build runs on it as it is, and tries the migration again at the next start",
              file=sys.stderr, flush=True)
        _held(state, f"migration {name} failed and /config could not be put back: {type(err).__name__}: {err}")
        return
    said = (f"the update to AerieOS {version} did not land: {why}. /config is as it was before the update"
            + (f" (the {len(ran)} migration(s) before it were undone with it)" if ran else "")
            + f"; what the failed start left is in {aside}.")
    with contextlib.suppress(OSError):
        (Path(state) / FAILED_FILE).write_text(f"build {version}\n{said}\n")
    print(f"AerieOS {version} will not start: {said}\nStart the release this /config ran before{ran_before(state)}. "
          f"With the cause fixed, remove {Path(state) / FAILED_FILE} and start this one again.", file=sys.stderr, flush=True)
    sys.exit(78)


def restore(state, version, copy=None):
    """Put back the copy a build took before it migrated `state`
    (backups/before-VERSION, or `copy`, a copy's own folder there), for
    the build before it when an update did not come up. With the controller
    stopped: what the state holds of what the copy kept is moved aside, into
    backups/rolled-back-TIME, never deleted, and the copy's own is put in its
    place; what the copy leaves out on purpose (SKIP: the logs, the
    snapshots, the backups themselves) stays where it is. The folder the
    rest went to, or a ValueError saying why nothing moved."""
    state = Path(state)
    name = Path(copy).name if copy else "before-" + re.sub(r"[^A-Za-z0-9._+-]", "_", version or "")
    src = state / BACKUPS / name
    if copy:
        version = name
    if not version or not src.is_dir():
        raise ValueError(f"there is no copy of {state} from before {'that build' if copy or not version else version} "
                         f"({src}) to put back")
    aside = state / BACKUPS / time.strftime("rolled-back-%Y%m%d-%H%M%S")
    aside.mkdir(parents=True)
    # Moved, not copied: the copy is used once (below), and a rename within
    # one disk needs no room, where a copy that ran out of it halfway left
    # half a state for the newer build to start on. Every move is undone if
    # one fails, so it is the whole copy or the state as it was.
    done = []
    try:
        for p in sorted(state.iterdir()):
            if _skipped(p.name):
                continue
            os.replace(p, aside / p.name)
            done.append((aside / p.name, p))
        for p in sorted(src.iterdir()):
            if p.name in ("NOT-COPIED.txt", LANDED):
                continue
            os.replace(p, state / p.name)
            done.append((state / p.name, p))
    except OSError:
        for now, was in reversed(done):
            try:
                os.replace(now, was)
            except OSError:
                pass
        raise
    # ...and what the copy could not read is still in what was moved aside:
    # brought back rather than lost (a root-only file), a file inside
    # a folder the copy took the rest of included.
    for rel in _not_copied(src):
        was, now = aside / rel, state / rel
        if (was.exists() or was.is_symlink()) and not (now.exists() or now.is_symlink()):
            now.parent.mkdir(parents=True, exist_ok=True)
            os.replace(was, now)
    # The copy used goes with what it replaced, so the next start of that
    # version takes a fresh one: kept, a retry a week later reused the copy
    # from the first try, and a second rollback put that week-old state back.
    os.replace(src, aside / f"used-{name}")
    return aside


def _not_copied(src):
    """The paths, relative to the state, a copy names as left out."""
    try:
        lines = (Path(src) / "NOT-COPIED.txt").read_text().splitlines()[1:]
    except OSError:
        return []
    return [ln.strip() for ln in lines if ln.strip() and ".." not in ln.strip().split("/")]


def _load(path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(f"statemigrations.m{path.name[:4]}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _as_owner(state):
    """Root becomes the account whose folder `state` is before anything in
    it is moved: root following a link that account planted in its own
    state would move files where the account chose, and what root makes
    there the controller could not tidy."""
    if os.geteuid() != 0:
        return
    st = os.stat(state)
    if st.st_uid == 0:
        return
    os.setgroups([])
    os.setgid(st.st_gid)
    os.setuid(st.st_uid)


def main(argv):
    """`stateversion.py check [STATE]`: the gate's question alone, for the
    entrypoint: exit 0 when this build may start, else the sentence and 78.
    `stateversion.py newer [STATE]`: exit 0 when a newer build wrote it.
    `stateversion.py policy`: the state this build writes and the oldest it
    migrates from, as JSON, for the upgrade suite and the snapshot tool.
    `stateversion.py restore STATE VERSION`: the copy VERSION took before it
    migrated, put back (restore()).
    `stateversion.py back [STATE]`: the way back for whoever starts an older
    build on a /config a newer one moved on, the container edition above
    all: the copy this build reads put back (back()), as the account whose
    folder the state is, with the controller stopped. The install key and
    whatever else a copy leaves out stay where they are."""
    if argv[:1] == ["policy"]:
        print(json.dumps({"current": current(), "supported_from": SUPPORTED_FROM}))
        return 0
    if argv[:1] == ["restore"] and len(argv) == 3:
        try:
            aside = restore(argv[1], argv[2])
        except (ValueError, OSError) as e:
            print(e, file=sys.stderr)
            return 1
        print(f"{argv[1]} is back to the copy from before {argv[2]}; what it held is in {aside}")
        return 0
    if argv[:1] == ["back"] and len(argv) <= 2:
        state = argv[1] if len(argv) > 1 else os.environ.get("DASHBOARD_STATE", "/config")
        try:
            _as_owner(state)
            aside, copy = back(state)
        except (ValueError, OSError) as e:
            print(e, file=sys.stderr)
            return 1
        print(f"{state} is back to {copy.name}, the copy from before the update; what it held is in {aside}. "
              f"The install key was not in the copy and stays where it is. Start the controller again.")
        return 0
    if argv[:1] == ["newer"]:
        # Whether the state was written by a newer build than this one, and
        # only that (restore-before: a slot picked by hand from the boot
        # menu puts back its own copy only then, never over a state that
        # is unreadable or too old).
        n, _ = read(argv[1] if len(argv) > 1 else os.environ.get("DASHBOARD_STATE", "/config"))
        return 0 if n is not None and n > current() else 1
    if argv[:1] != ["check"]:
        print("usage: stateversion.py check [STATE] | policy | restore STATE VERSION | back [STATE]", file=sys.stderr)
        return 2
    why = wont_start(argv[1] if len(argv) > 1 else os.environ.get("DASHBOARD_STATE", "/config"))
    if why:
        print(why, file=sys.stderr)
        return 78
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
