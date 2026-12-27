"""The configuration backed up and found again: the same
bundle a move carries (move.pack: the state without its logs, the stores,
the secrets, and the install key what they are sealed under opens with),
sealed under a key the backup password derives, written after
every change to the state (a quiet quarter of an hour after the last, and
once a day however busy the install is) onto
every pool of the controller's own machine (/mnt/POOL/.SLUG/backup, under the
product's slug the folder was first made with: product.found)
and under the state, the five newest kept in each, and downloadable. A new
install finds the copies on its pools at first run, takes the password and
becomes the controller as it was (move.restore with the key). Pushing a
copy to another AerieOS or a node is the next piece.
"""
import sys
import base64
import contextlib
import hashlib
import json
import os
import secrets
import shutil
import threading
import time
from pathlib import Path

sys.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))  # the product's names
import product

STATE = Path("/config")
# ...and the copies taken before each update (backups/), each a whole
# state, which a copy of the configuration held again and again.
LEAVE = {"logs", "ci-logs", "snapshots", "apps", "move", "backup", "backups", "csp-reports.json", "held.json", "clean-shutdown", "booted", "hold-next", "backup.json"}
KEEP = 5
QUIET_S = 15 * 60
EVERY_S = 10 * 60
# The longest a changed state goes without a copy, quiet or not: a day.
AT_MOST_S = 24 * 3600
# The database's files, under every name it has had. Each node's hello
# writes its row there twice a minute, so they are never quiet, and what
# they hold (the nodes, their tokens, the jobs) is state like the rest.
DB_FILES = tuple(n + end for n in product.every("{slug}.db") for end in ("", "-wal", "-shm", "-journal"))
SUFFIX = ".bbbackup"
_lock = threading.Lock()
_bundle = None                  # move.write_bundle: (dest, header, manifest_of, key) -> (manifest, counts)
_restore = lambda *a, **k: {}   # noqa: E731 (move.restore)
_manifest = lambda p: (None, "")  # noqa: E731 (move.read_manifest)
_password = lambda: ""          # noqa: E731 (the setting, sealed)
_dirs = lambda: []              # noqa: E731 (the own machine's pools' mounts)
_version = lambda: ""           # noqa: E731
_state_version = lambda: 0      # noqa: E731
_write_json = None
_host = lambda: ""              # noqa: E731
_bare_metal = lambda: False     # noqa: E731 (whether this controller runs on a machine of its own)


def configure(*, state, bundle_fn, restore_fn, manifest_fn, password_fn, dirs_fn, version_fn, state_version_fn, write_json_fn, host_fn=None,
              bare_metal_fn=None):
    globals().update(STATE=Path(state), _bundle=bundle_fn, _restore=restore_fn, _manifest=manifest_fn, _password=password_fn,
                     _dirs=dirs_fn, _version=version_fn, _state_version=state_version_fn, _write_json=write_json_fn, _host=host_fn or _host,
                     _bare_metal=bare_metal_fn or _bare_metal)


# How a backup's key is made from its password, said in the copy's manifest
# so the build that restores it years later derives the same key whatever it
# makes its own copies with by then. A copy from before the manifest said
# it is these, which is what every one was made with.
KDF = {"name": "scrypt", "n": 2 ** 15, "r": 8, "p": 1}
# The most a manifest may ask of the machine restoring it: a copy is opened
# by whoever is handed it, before anybody has signed in on a first run, and
# the manifest is not sealed. 128 * n * r bytes: 256 MB, eight times this
# build's own.
KDF_MOST = {"n": 2 ** 18, "r": 8, "p": 4}


def kdf_of(m):
    """The key parameters a copy's manifest says, or (None, why) where they
    are none this build derives a key with."""
    said = m.get("kdf")
    if said is None:
        return dict(KDF), ""
    if not isinstance(said, dict) or said.get("name") != "scrypt":
        return None, "the copy's key is made from its password in a way this build does not know"
    out = {"name": "scrypt"}
    for k, most in KDF_MOST.items():
        v = said.get(k)
        if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= most or (k == "n" and v & (v - 1)):
            return None, f"the copy's manifest asks for a key no build makes ({k}: {str(v)[:20]})"
        out[k] = v
    return out, ""


def key_from(password, salt, kdf=None):
    """The sealing key from the backup password: scrypt, so a copy on a disk
    somebody carries off is not opened by a guess in an afternoon. `kdf` is
    the copy's own parameters (kdf_of), this build's where none is given."""
    k = kdf or KDF
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=k["n"], r=k["r"], p=k["p"], dklen=32,
                          maxmem=max(256 << 20, 256 * k["n"] * k["r"]))


def _file():
    return STATE / "backup.json"


def _load():
    try:
        with open(_file(), encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d):
    if _write_json:
        _write_json(_file(), d)
    else:
        with open(_file(), "w", encoding="utf-8") as f:
            json.dump(d, f)


def pool_dir(top):
    """A pool's own backup folder: under the name this pool has it by,
    today's on a pool that has none."""
    return product.found(Path(top), ".{slug}") / "backup"


def name_ok(name):
    """Whether `name` is a copy's file name as one is made, under today's
    slug or one a copy was made under before."""
    import re
    return any(re.fullmatch(re.escape(s) + r"-backup-[A-Za-z0-9.+-]+-\d{8}-\d{6}(-\d+)?" + re.escape(SUFFIX), name)
               for s in (product.SLUG, *product.EARLIER_SLUGS))


def where():
    """The folders a copy goes to: under the state, and on each pool."""
    out = [STATE / "backup"]
    for d in _dirs() or []:
        if d and str(d).startswith(("/mnt/", "/srv/")):
            out.append(pool_dir(d))
    return out


def _changed_since(at):
    """Whether anything under the state (its records, not its logs) was
    written after `at`, and when the newest was. The database is not looked
    at here: it is written all day by the nodes' hellos, and counted with
    the records it would say the state is never quiet (_db_changed_since)."""
    newest = 0
    for root, dirs, files in os.walk(STATE):
        rel = Path(root).relative_to(STATE)
        if rel.parts and rel.parts[0] in LEAVE:
            dirs[:] = []
            continue
        for f in files:
            if rel.parts == () and (f in LEAVE or f in DB_FILES):
                continue
            with contextlib.suppress(OSError):
                newest = max(newest, int(os.stat(os.path.join(root, f)).st_mtime))
    return newest > at, newest


def _db_changed_since(at):
    """Whether the database or its log was written after `at`."""
    for f in DB_FILES:
        with contextlib.suppress(OSError):
            if int(os.stat(STATE / f).st_mtime) > at:
                return True
    return False


def due(now=None):
    """Why the loop takes a copy now, or "": the records changed since the
    last copy and have been quiet a quarter of an hour; or anything
    changed, the database too, and the last copy is a day old, so an
    install whose state is never quiet still has one from today."""
    now = time.time() if now is None else now
    last = int(_load().get("made_at") or 0)
    changed, newest = _changed_since(last)
    if changed and now - newest >= QUIET_S:
        return "the state changed"
    if (changed or _db_changed_since(last)) and now - last >= AT_MOST_S:
        return "the state changed, and the last copy was a day old"
    return ""


def make(principal, why="asked"):
    """One copy, now, to every folder where(): {ok, name, size, where, made_at} or {error}."""
    pw = _password() or ""
    if len(pw) < 8:
        return {"error": "no backup password set (eight characters at least): Controller settings, Backup"}
    salt = secrets.token_bytes(16)
    made_at = int(time.time())
    base = f"{product.SLUG}-backup-{_version() or 'unstamped'}-{time.strftime('%Y%m%d-%H%M%S', time.gmtime(made_at))}"
    name = base + SUFFIX
    n = 1
    while any((d / name).exists() for d in where()):
        n += 1
        name = f"{base}-{n}{SUFFIX}"

    def manifest_of(counts):
        return {"kind": "backup", "version": _version(), "state_version": int(_state_version() or 0), "made_at": made_at,
                "salt": base64.b64encode(salt).decode(), "kdf": dict(KDF), "host": _host(), "counts": counts, "why": why,
                "by": str(principal)[:80],
                # As a move's bundle says it: restored onto another machine of
                # its own, the machine this copy came from is that one's no more.
                "bare_metal": bool(_bare_metal()),
                "carries_key": bool(counts.get("install_key"))}
    # Packed once, as it is sealed, into the first folder that takes it
    # (never whole in memory), and copied from there to the rest.
    written, failed, first, size = [], [], None, 0
    for d in where():
        try:
            d.mkdir(parents=True, exist_ok=True, mode=0o700)
            tmp = d / (name + ".partial")
            if first is None:
                # With the install key inside, sealed like the rest:
                # the password alone then restores what
                # the state keeps sealed, the sign-ins and the tokens too,
                # where a copy without it brought them back locked.
                _bundle(tmp, move_header(), manifest_of, key_from(pw, salt), carry_key=True)
            else:
                shutil.copyfile(first, tmp)
            # Kept to its account where the folder holds a mode at all: on
            # another machine's share a file's mode is the mount's, and the
            # refusal stopped the one copy that was off this machine. The
            # copy is sealed with the backup password either way.
            with contextlib.suppress(OSError):
                os.chmod(tmp, 0o600)
            os.replace(tmp, d / name)
            first = first or d / name
            size = (d / name).stat().st_size
            olds = sorted(d.glob("*" + SUFFIX), key=lambda p: p.stat().st_mtime)
            for old in olds[:-KEEP]:
                old.unlink(missing_ok=True)
            written.append(str(d))
        except OSError as e:
            with contextlib.suppress(OSError):
                (d / (name + ".partial")).unlink()
            failed.append(f"{d}: {e.strerror or e}")
    if not written:
        return {"error": "the copy was written nowhere: " + "; ".join(failed)}
    with _lock:
        d = _load()
        d.update(made_at=made_at, name=name, size=size, where=written, failed=failed, why=why, by=str(principal)[:80])
        _save(d)
    return {"ok": True, "name": name, "size": size, "where": written, "failed": failed, "made_at": made_at}


def move_header():
    from move import BACKUP_HEADER
    return BACKUP_HEADER


def copies():
    """Every copy in every folder where(), newest first."""
    out = []
    for d in where():
        try:
            for p in d.glob("*" + SUFFIX):
                m, _ = _manifest(str(p))
                if m:
                    out.append({"where": str(d), "name": p.name, "size": p.stat().st_size, "made_at": int(m.get("made_at") or 0),
                                "version": str(m.get("version") or ""), "state_version": int(m.get("state_version") or 0),
                                "carries_key": bool(m.get("carries_key")),
                                # Under the state, so the dashboard can hand it over.
                                "own": d == STATE / "backup"})
        except OSError:
            continue
    out.sort(key=lambda c: -c["made_at"])
    return out[:64]


def status():
    d = _load()
    return {"on": len(_password() or "") >= 8, "made_at": int(d.get("made_at") or 0), "name": d.get("name") or "", "size": int(d.get("size") or 0),
            "where": [str(w) for w in where()], "failed": d.get("failed") or [], "copies": copies()}


def found(dirs):
    """What a fresh install finds on its disks: the copies
    under each pool's backup folder, newest first, with their versions,
    before anybody owns it."""
    out = []
    for d in dirs or []:
        base = pool_dir(d)
        try:
            for p in base.glob("*" + SUFFIX):
                m, _ = _manifest(str(p))
                if m:
                    out.append({"path": str(p), "name": p.name, "made_at": int(m.get("made_at") or 0), "version": str(m.get("version") or ""),
                                "state_version": int(m.get("state_version") or 0), "host": str(m.get("host") or ""),
                                "carries_key": bool(m.get("carries_key"))})
        except OSError:
            continue
    out.sort(key=lambda c: -c["made_at"])
    return out[:32]


def restore(path, password, **kw):
    """The copy opened under the password and put in place of the state here,
    through move.restore's gate (never onto an older build)."""
    m, why = _manifest(path)
    if not m:
        return {"error": why}
    if m.get("kind") != "backup":
        return {"error": "that is a move bundle, which takes its token on the move page"}
    try:
        salt = base64.b64decode(str(m.get("salt") or ""))
    except ValueError:
        salt = b""
    if len(salt) != 16:
        return {"error": "the copy's manifest carries no salt"}
    kdf, why = kdf_of(m)
    if not kdf:
        return {"error": why}
    return _restore(path, key=key_from(password or "", salt, kdf), **kw)


def start():
    """A copy after every change to the state, once it has been quiet for a
    quarter of an hour or the last copy is a day old (due), looked at every
    ten minutes; nothing without the password set."""
    def loop():
        while True:
            time.sleep(EVERY_S)
            try:
                if len(_password() or "") < 8:
                    continue
                why = due()
                if why:
                    r = make("system:backup", why)
                    print(f"[dashboard] backup: {r.get('name') or r.get('error')}", flush=True)
            except Exception as e:                                  # noqa: BLE001 (the loop outlives one bad pass)
                print(f"[dashboard] backup: {type(e).__name__}: {e}", flush=True)
    threading.Thread(target=loop, name="backup", daemon=True).start()
