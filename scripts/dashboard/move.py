"""Moving a controller to another home without losing its nodes:
from a container to another container on another host, from a
container to bare metal, and back.

Prepare to move on the old controller arms the move: a move token shown
once, a key derived from it kept here, and from then on every node hears
on its hello where the controller is going and a challenge of its own that
only a holder of the key answers. The move stays armed until it is
forgotten or it lands (no life on the token, so a controller is
prepared days ahead and a node off for a weekend still hears it). The
bundle is packed fresh under that key each time it is downloaded or pulled,
so what moves is the state at the moment of moving: the whole state (the
JSON records, the database, the stores paths.py may have moved: project
snapshots, the git relay, the Git view's area, images), the canonical
repositories under the workspace when asked (left out when both homes mount
the same share), the deploy key, and what is sealed under the install key,
with the install key itself carried only when the person ticks it. The new
install's first run takes the bundle and the token, or the old controller's
address and the token and pulls the bundle from it, holds it to the version
gate (never onto an older build), restores it and restarts; each node knocks
on the new address when the old goes quiet, checks the answer and re-adopts
the controller by itself. The landing is told both ways under the move key
(the new controller tells the old, the old asks the new), and the old one
marks itself moved on either: read-only, saying where it went, and handing
a node that never heard the move its challenge in the same breath, so a
late node knocks and follows too. A node that outlived the old controller
is followed by hand with one line the new controller's Nodes page gives
(the agent's follow verb), never enrolled again.

The bundle's shape: a header line BBMOVE1, a JSON manifest (version, state
version, made at, the old address, what it carries, the sha256 of the
token, nothing secret, and a MAC under the bundle's key over the rest), a
newline, then the sealed tar.gz (ChaCha20-Poly1305 under HKDF(token)), whose
first entry, bundle.json, says the manifest carries that MAC.
"""
import sys
import base64
import contextlib
import errno
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import shutil
import ssl
import subprocess
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

sys.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))  # the product's names
import paths
import product
import seams
import statefile
import stateversion
from pathlib import Path

STATE = Path("/config")
WORKSPACE = Path("/workspace")
SECRETS = ""
HEADER = b"BBMOVE1\n"
# A stick's backup (backup.py): the same bundle sealed under a
# password's key, with its own header, opened by restore with the key.
BACKUP_HEADER = b"BBBACKUP1\n"
# What the state carries that is nobody's to move: logs, CI logs, the job
# trees, the apps fetched from the releases, this module's own output.
# The install key kept beside the state (an install with no secrets folder,
# lib/boot.sh install_key_made) is left out too: it travels only as the
# ticked install-key entry, as the one under the secrets does. So
# are the state's own copies, which are this install's way back and no use
# elsewhere: the copies taken before each update (backups/) and the
# stick's configuration copies (backup/). On the dev instance they were
# 2.1 GB of a 2.2 GB bundle, copies of copies, and a stick's state lands
# on its small partition.
LEAVE = {"os-draft", "logs", "ci-logs", "snapshots", "apps", "move", "csp-reports.json", "held.json", "clean-shutdown", "booted", "hold-next",
         ".install-key", "backups", "backup"}

_lock = threading.Lock()
write_json = None
seal = None
unseal = None
open_with = None
checkpoint = lambda: None     # noqa: E731 (configured: db.checkpoint)
open_nt = None                # (account record) -> its SMB password's hash opened, or "" (users.smb_nt_of)



# What a bundle is called.
BUNDLE_SUFFIX = ".aeriemove"


def _key_beside_state(key, state_dir):
    """A carried install key where an install with no secrets folder keeps
    its own: the server hands this over to installkey.landed."""
    keydir = Path(state_dir) / ".install-key"
    keydir.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(keydir / "key", "wb") as f:
        f.write(key)
    os.chmod(keydir / "key", 0o600)


install_landed_key = _key_beside_state
state_version = lambda: 0           # noqa: E731
build_version = lambda: ""          # noqa: E731
install_key = lambda: b""           # noqa: E731
store_paths = lambda: {}            # noqa: E731
page_url = lambda: ""               # noqa: E731
node_ids = lambda: []               # noqa: E731
bare_metal = lambda: False          # noqa: E731
node_name = lambda nid: nid         # noqa: E731
audit = lambda who, what, detail: None    # noqa: E731
# The other controller, asked over HTTP(S): a wait of this many seconds.
PEER_TIMEOUT = 15
# How often the loop asks or tells (server._move_loop), and how long a
# fetch's nonce is good: a replayed fetch repacks the state for nobody.
TICK_S = 60
NONCE_LIFE = 600


def configure(*, state, workspace, secrets_dir, write_json_fn, seal_fn, open_fn, state_version_fn, build_version_fn,
              install_key_fn, store_paths_fn, page_url_fn, node_ids_fn, bare_metal_fn, node_name_fn=None, audit_fn=None):
    globals().update(STATE=Path(state), WORKSPACE=Path(workspace), SECRETS=secrets_dir or "", write_json=write_json_fn,
                     seal=seal_fn, open_with=open_fn, state_version=state_version_fn, build_version=build_version_fn,
                     install_key=install_key_fn, store_paths=store_paths_fn, page_url=page_url_fn, node_ids=node_ids_fn,
                     bare_metal=bare_metal_fn, node_name=node_name_fn or (lambda nid: nid),
                     audit=audit_fn or (lambda who, what, detail: None))


def _file():
    return STATE / "move.json"


_store = statefile.Store(_file, write=lambda: write_json)


def _load():
    return _store.load()


def _save(d):
    _store.save(d)


def new_token():
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")


# The account the first page makes for a person moving a controller here,
# whose password is the move token, and which goes when the move lands.
SETUP_ACCOUNT = "setup"


# The move token the person gave on the first page, kept for the landing
# (the walk asked for it twice). Sealed under the
# install key where there is one, since the walk's steps restart the
# controller; in memory where there is none yet. Dropped when the move
# lands or the setup ends.
SETUP_TOKEN_FILE = "move-setup-token.sealed"
_setup_token = {"tok": ""}


def keep_setup_token(token):
    if not token_shaped(token):
        return
    _setup_token["tok"] = token
    if seal is None:
        return
    with contextlib.suppress(Exception):     # noqa: BLE001 (no install key yet: memory alone)
        statefile.write_bytes(STATE / SETUP_TOKEN_FILE, seal(token.encode()), mode=0o600)


def setup_token():
    """The token kept from the first page, or ""."""
    if _setup_token["tok"]:
        return _setup_token["tok"]
    if unseal is None:
        return ""
    try:
        tok = unseal((STATE / SETUP_TOKEN_FILE).read_bytes()).decode()
    except Exception:                        # noqa: BLE001 (missing, or under a key no longer here)
        return ""
    if token_shaped(tok):
        _setup_token["tok"] = tok
        return tok
    return ""


def drop_setup_token(state_dir=None):
    _setup_token["tok"] = ""
    with contextlib.suppress(OSError):
        (Path(state_dir or STATE) / SETUP_TOKEN_FILE).unlink()


def token_shaped(token):
    """Whether a string could be what new_token() printed. Only the shape: a
    move token is proved against its bundle when the move lands."""
    return bool(re.fullmatch(r"[A-Za-z0-9_-]{43}", str(token or "")))


def key_of(token):
    """The sealing key from the token: HKDF-SHA256 with a fixed info."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=f"{product.ORIGIN} move v1".encode()).derive(token.encode())


def token_hash(token):
    return hashlib.sha256(f"{product.ORIGIN} move token\0".encode() + token.encode()).hexdigest()


def challenge(key, nid):
    """What the old controller tells a node to expect, and the answer only
    a holder of the key gives (the new controller, once restored)."""
    return hmac.new(key, b"challenge\0" + str(nid).encode(), hashlib.sha256).hexdigest()


# The proofs the two controllers show each other, each an HMAC under
# the move key over what it is for, so one is never good for another, and
# none of them is the token or opens the bundle.
def landed_proof(key, at):
    """The new controller's word that the bundle landed, at `at`."""
    return hmac.new(key, b"landed\0" + str(int(at)).encode(), hashlib.sha256).hexdigest()


def asked_proof(key, nonce):
    """The old controller's question, did it land here: fresh each time."""
    return hmac.new(key, b"asked\0" + str(nonce).encode(), hashlib.sha256).hexdigest()


def fetch_proof(key, nonce, at=None):
    """The new controller's right to pull the bundle, once per nonce, at
    `at` by its own clock: the old controller holds the time to its own, so
    a proof read off the wire is worth nothing once its nonce has been
    forgotten. With no `at`, the form a controller from before proofs
    carried a time checks, which a pull still sends beside this one."""
    timed = b"" if at is None else b"\0" + str(int(at)).encode()
    return hmac.new(key, b"fetch\0" + str(nonce).encode() + timed, hashlib.sha256).hexdigest()


def pack_proof(key, nonce, pack):
    """The old controller's word on which pack it hands a pull: the pack's
    id under the move key with the pull's own nonce. Every pack of one move
    is sealed under that one key, so without this an older pack of the same
    move could stand in for the one packed for the pull."""
    return hmac.new(key, b"pack\0" + str(nonce).encode() + b"\0" + str(pack).encode(), hashlib.sha256).hexdigest()


def _key():
    try:
        return base64.b64decode(_load()["key_b64"])
    except (KeyError, ValueError):
        return b""


def armed():
    """An armed move on this, the old, controller: prepared and not
    forgotten, whether or not it has landed; never on the controller the
    state landed on (its record came with the bundle)."""
    d = _load()
    return bool(d.get("made_at") and d.get("key_b64") and not d.get("restored_at"))


def status():
    """What Controller settings shows: a move armed (where to, when, how
    many nodes have heard it, when the bundle was last packed and its
    size), or this controller moved (where to, how it learned), or nothing."""
    d = _load()
    out = {"prepared": False, "moved": False}
    if d.get("moved_to"):
        out.update(moved=True, to=d["moved_to"], at=d.get("moved_at", 0), how=d.get("moved_how", "pressed"),
                   landed_at=int(d.get("landed_at") or 0))
    if d.get("made_at") and not d.get("used") and not d.get("restored_at"):
        ids = list(node_ids())
        heard = [nid for nid in ids if nid in (d.get("told") or [])]
        out.update(prepared=True, to=d.get("to", ""), made_at=d["made_at"], heard=len(heard), nodes=len(ids),
                   bundle=d.get("bundle", ""), packed_at=int(d.get("packed_at") or 0), size=int(d.get("size") or 0),
                   repos=bool(d.get("repos")), carries_key=bool(d.get("carries_key")),
                   stores=d.get("stores") if isinstance(d.get("stores"), list) else sorted(k for k in (store_paths() or {}) if k not in STORES_OFF),
                   asked_at=int(d.get("asked_at") or 0), asked_error=d.get("asked_error", ""))
    return out


def bundle_path():
    d = _load()
    p = STATE / "move" / str(d.get("bundle") or "")
    return p if d.get("bundle") and p.is_file() else None


# Inside the state and never carried: what a landing or a reset set aside, and
# a landing's own spool and working folder.
# ...nor the running dashboard's own files (its pid, which the supervisor
# watches, and the lock that keeps it the one server on this folder): a
# landing that swapped in the old controller's had the supervisor start a
# second dashboard on the half-swapped state, which took the free lock.
NEVER_PACKED = (".moved-", ".move-", ".reset-", ".server.")
# The landing's mark while the state is being swapped, under the
# state folder and never packed; left behind only by a landing cut midway.
LANDING_MARK = ".move-landing.json"


def cut_landing(state_dir=None):
    """A landing cut midway, as its mark says: {at, stamp, aside, from,
    phase, stayed}, or None. The mark is written before the state is
    swapped and taken off once the landing's record is written, so one
    found at a start names a state that is part old and part new."""
    try:
        d = json.loads((Path(state_dir or STATE) / LANDING_MARK).read_text())
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and d.get("stamp") else None


def _mark_landing(state_dir, mark):
    """The landing's mark written whole and through to the disk before the
    step it names begins, so a power loss in that step finds it. Raises
    OSError where it cannot be written: nothing is swapped unmarked."""
    path = Path(state_dir) / LANDING_MARK
    tmp = path.with_name(".move-landing.new")
    with open(tmp, "w") as f:
        json.dump(mark, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _old_state_back(state_dir, aside, phase, stayed=(), work=None):
    """What a landing set aside, back where it was. While the old state was
    still going aside (`phase` "aside") nothing of the bundle is in the
    folder yet, so what is aside is moved back and nothing is removed. Once
    the bundle was coming in ("in") what the folder holds is the bundle's
    and goes first, all but what never left: a mount point (its rename
    refused), the names in `stayed` (theirs failed), and the landing's own
    files."""
    state_dir, aside = Path(state_dir), Path(aside)
    if phase == "in":
        for p in list(state_dir.iterdir()):
            if p.name.startswith(NEVER_PACKED) or p == work or p.name in stayed or os.path.ismount(p):
                continue
            if p.is_dir() and not p.is_symlink():
                shutil.rmtree(p, ignore_errors=True)
            else:
                with contextlib.suppress(OSError):
                    p.unlink()
    _into(aside, state_dir)
    shutil.rmtree(aside, ignore_errors=True)


def put_back(state_dir=None):
    """A landing cut midway undone by its own mark, for a start to call
    before it reads the folder: the state that was here is put back whole
    from the folder the landing set it aside in, what the bundle had brought
    so far is removed, and the mark comes off. Answers the one sentence of
    what was done, and "" where no landing was cut. Where it cannot be told
    what is whose (a mark that names no step, the folder aside gone) nothing
    is moved or removed and the sentence says so, the mark left in place."""
    state_dir = Path(state_dir or STATE)
    c = cut_landing(state_dir)
    if not c:
        return ""
    when = time.strftime("%d %b %H:%M", time.localtime(int(c.get("at") or 0)))
    stamp, phase = str(c.get("stamp")), c.get("phase")
    aside = state_dir / f".moved-{stamp}"
    stayed = [n for n in (c.get("stayed") or []) if isinstance(n, str)] if isinstance(c.get("stayed"), list) else []
    if not re.fullmatch(r"[0-9]{8}-[0-9]{6}(?:-[0-9]+)?", stamp) or phase not in ("aside", "in") or aside.is_symlink() or not aside.is_dir():
        return f"A move's landing was cut midway on {when} and could not be undone, so nothing here was changed"
    try:
        _old_state_back(state_dir, aside, phase, stayed)
    except (OSError, shutil.Error) as e:
        return f"A move's landing was cut midway on {when} and what was here could not all be put back from {aside} ({str(e)[:200]})"
    with contextlib.suppress(OSError):
        (state_dir / LANDING_MARK).unlink()
    return f"A move's landing was cut midway on {when}: what was here is back as it was, and the same bundle can be landed again"


# The cut landings the log has named the folder of, once each.
_cut_said = set()


def cut_landing_rows():
    """The bell's row for a landing cut midway: that landing the
    same bundle with its token again finishes it. What was here is kept
    whole in the folder the record names, under the state folder, said in
    the log once, and the first-run page shown meanwhile is not a fresh
    install."""
    c = cut_landing()
    if not c:
        return []
    when = time.strftime("%d %b %H:%M", time.localtime(int(c.get("at") or 0)))
    if c["stamp"] not in _cut_said:
        _cut_said.add(c["stamp"])
        print(f"[dashboard] move: a landing was cut midway on {when}; what was here is kept whole in "
              f"{c.get('aside') or 'the state folder'}", flush=True)
    return [{"kind": "move", "id": f"cut-{c['stamp']}", "bad": True, "key": f"movecut:{c['stamp']}",
             "why": f"A move's landing was cut midway on {when}: landing the same bundle again with its token, "
                    "from Controller settings, finishes it"}]


def _tar_tree(tar, src, arc, leave=()):
    src = Path(src)
    if not src.exists():
        return 0
    n = 0
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src)
        if rel.parts and (rel.parts[0] in leave or rel.parts[0].startswith(NEVER_PACKED)):
            continue
        # A link goes as a link, never followed (a repository's committed
        # links, node_modules/.bin): skipped, a moved repository showed them
        # deleted and a commit -a deleted them for good. The restore
        # takes back only one that stays inside what it restores.
        if p.is_symlink():
            tar.add(str(p), arcname=f"{arc}/{rel.as_posix()}", recursive=False)
            n += 1
            continue
        if not (p.is_file() or p.is_dir()):
            continue
        if p.is_file():
            tar.add(str(p), arcname=f"{arc}/{rel.as_posix()}", recursive=False)
            n += 1
    return n


# The stores a bundle leaves out unless ticked: what LEAVE
# leaves out of the state when they live under it.
STORES_OFF = {"logs", "job-snapshots"}
# What the secrets folder holds that is not the secrets: the install key's
# folder (installkey.py), carried only by its own tick.
SECRETS_LEAVE = {"install-key"}


# The secrets folder on a machine of its own is root's: the dashboard's
# account can neither read it nor write into it, so a bundle carried none of
# it and a landing left the copy to a person, as root. The root
# helper the account may run through sudo carries it instead
# (scripts/secrets-carry: pack on the old home, land on the new, where each
# *.env line is held to a secret's name and a value with no shell in it,
# since the controller's start reads those files as root). A coding agent's
# session runs as another account, which may not run it, and a move is the
# owner's alone. A test names a stand-in with AERIE_SECRETS_CARRY.
CARRY = seams.get("AERIE_SECRETS_CARRY") or str(Path(__file__).resolve().parent.parent / "secrets-carry")
CARRY_MAX = 4 << 20
# What the helper hands over and takes: a *.env file, or a plain file under ssh/.
_CARRIED = re.compile(r"(?:[A-Za-z0-9][A-Za-z0-9._-]{0,99}\.env|ssh/[A-Za-z0-9][A-Za-z0-9._-]{0,99})")


def _carry(verb, data=None, timeout=60):
    """The root helper run with `verb`: (exit code, stdout bytes, stderr
    text), (127, b"", why) where it cannot be run at all."""
    stand_in = bool(seams.get("AERIE_SECRETS_CARRY"))
    # Only on a machine of its own, as its account: the helper serves root's
    # folder there and nowhere else, and a process that is root already (a
    # test run as root) must never be the one to ask it.
    if not stand_in and not (bare_metal() and os.geteuid() != 0 and os.path.isfile(CARRY)):
        return 127, b"", "no root helper on this install"
    argv = [CARRY, verb] if stand_in else ["sudo", "-n", CARRY, verb]
    try:
        r = subprocess.run(argv, input=data, capture_output=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError) as e:
        return 127, b"", str(e)[:200]
    return r.returncode, r.stdout, r.stderr.decode("utf-8", "replace").strip()[:600]


def _secrets_closed():
    """Whether the secrets folder is there and closed to this account: the
    case the root helper serves."""
    return bool(SECRETS) and Path(SECRETS).is_dir() and not os.access(SECRETS, os.R_OK | os.X_OK)


# How long a piece is measured for (the workspace on a share took
# minutes and the section never drew): past it the size is "at least".
SIZE_BUDGET_S = 1.0
_sizes = {}      # path: (at, bytes, over), kept a while


def _size_of(src, leave=(), budget=None):
    """(bytes, over) under a tree, symlinks not followed, within
    SIZE_BUDGET_S: `over` says the walk stopped and the bytes are a floor.
    Kept for ten minutes per path."""
    src = Path(src)
    if not src.exists():
        return 0, False
    key = (str(src), tuple(sorted(leave)))
    got = _sizes.get(key)
    if got and time.time() - got[0] < 600:
        return got[1], got[2]
    n, over, t0 = 0, False, time.monotonic()
    for root, dirs, files in os.walk(src):
        rel = Path(root).relative_to(src)
        if rel.parts and rel.parts[0] in leave:
            dirs[:] = []
            continue
        for f in files:
            try:
                st = os.lstat(os.path.join(root, f))
            except OSError:
                continue
            if not os.path.islink(os.path.join(root, f)):
                n += st.st_size
        if time.monotonic() - t0 > (SIZE_BUDGET_S if budget is None else budget):
            over = True
            break
    _sizes[key] = (time.time(), n, over)
    return n, over


# A piece whose walk ran out of time is walked whole once more behind the
# page, so the next read says its size rather than a floor; one at a time.
SIZE_BEHIND_S = 120
_behind = threading.Lock()


def _measure_behind(jobs):
    def run():
        with _behind:
            for path, leave in jobs:
                _sizes.pop((str(Path(path)), tuple(sorted(leave))), None)
                with contextlib.suppress(OSError):
                    _size_of(path, leave, budget=SIZE_BEHIND_S)
    if not _behind.locked():
        threading.Thread(target=run, name="move-sizes", daemon=True).start()


def pieces():
    """What a bundle may carry, each with its size here, for the ticks on
    Controller settings: the state always; each store kept
    outside it (on unless it is logs or the job trees); the repositories
    (off: both homes may mount the same share); the install key (off: the
    new home asks for it)."""
    # Each tree walked beside the others, so the page waits a walk's budget
    # once rather than once per piece (two seconds and more on a cold read).
    asked = []

    def piece(key, label, about, path, on, fixed=False, leave=()):
        row = {"key": key, "label": label, "about": about, "size": 0, "over": False, "on": on, "fixed": fixed}
        asked.append((row, path, tuple(leave)))
        return row
    out = [piece("state", "The state", "accounts, nodes, spaces, settings, the notebooks, the database, what is sealed", STATE, True, True, LEAVE)]
    for kind, path in (store_paths() or {}).items():
        if path and not paths.inside(path, STATE):
            out.append(piece(f"store:{kind}", kind, str(path), path, kind not in STORES_OFF))
    if SECRETS and Path(SECRETS).is_dir():
        if os.access(SECRETS, os.R_OK | os.X_OK):
            out.append(piece("secrets", "The deploy key and the secrets", SECRETS, SECRETS, True, True, leave=SECRETS_LEAVE))
        else:
            # Root's alone on a machine of its own: the dashboard cannot
            # list it, so AerieOS's root helper packs it; where that
            # cannot run either, the piece is off and says what to copy.
            rc, said, _why = _carry("--can", timeout=15)
            got = re.match(rb"(\d+) files, (\d+) bytes", said or b"")
            if rc == 0 and got:
                out.append({"key": "secrets", "label": "The deploy key and the secrets", "size": int(got.group(2)), "over": False,
                            "on": True, "fixed": True,
                            "about": f"{SECRETS} is root's alone here: AerieOS packs its *.env files and ssh/ as root ({int(got.group(1))} file(s))"})
            elif rc == 3:
                out.append({"key": "secrets", "label": "The deploy key and the secrets", "size": 0, "on": False, "fixed": True,
                            "about": f"{SECRETS} is root's alone here and holds no *.env file or ssh key to carry"})
            else:
                out.append({"key": "secrets", "label": "The deploy key and the secrets", "size": 0, "on": False, "fixed": True,
                            "about": f"{SECRETS} is root's alone here, so a bundle carries none of it: copy its *.env files "
                                     "and ssh/ to the new home by hand, as root"})
    out.append(piece("repos", "The repositories", f"{WORKSPACE}: leave off when the new home reaches the same folder, a share both mount, or the disks the new machine adopts, where the Nodes page names it as the spaces folder", WORKSPACE, False))
    out.append({"key": "install_key", "label": "The install key", "about": "else the new home asks for it", "size": len(install_key() or b""), "on": False})
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=max(1, len(asked))) as pool:
        got = list(pool.map(lambda a: _size_of(a[1], a[2]), asked))
    for (row, _, _), (size, over) in zip(asked, got, strict=True):
        row["size"], row["over"] = size, over
    behind = [(path, leave) for (row, path, leave) in asked if row["over"]]
    if behind:
        _measure_behind(behind)
    return out


# A bundle's body (format 2): the gzipped tar sealed a PIECE at a
# time as it is made, each piece's seal over its number and whether it is the
# last, so no piece can be dropped, repeated, moved or cut off unseen, and
# neither end ever holds more than a piece. Format 1, the tar sealed whole in
# memory, is from before the oldest release anything updates from, and is
# refused by its number.
FORMAT = 2
PIECE = 8 << 20
# The formats this build opens: every one a release has written. A format
# is added here and never taken off: a backup made years ago is somebody's
# only copy, so a build that writes a newer format still reads this one.
FORMATS = (2,)
# How a bundle is sealed, said in its manifest (under its MAC) so a later
# build reads what it was and never infers it from the format's number: the
# seal's own mark, the cipher, how the key is derived from the token or the
# password, and the size of a piece. A bundle from before this was written
# down is these, which is all format 2 ever was. A manifest that says
# another is one this build does not open, and says so.
SEALED_AS = {"seal": "BBSEAL2", "cipher": "chacha20-poly1305", "key": "hkdf-sha256", "piece": PIECE}


def sealed_as_refused(m):
    """Why a bundle whose manifest is `m` is sealed in a way this build does
    not open, or "": one that says nothing is format 2's own."""
    said = m.get("sealed_as")
    if said is None:
        return ""
    if not isinstance(said, dict):
        return "a bundle whose manifest does not say how it was sealed in words this build reads"
    for k, v in SEALED_AS.items():
        if said.get(k, v) != v:
            return f"a bundle sealed another way than this build opens ({k}: {str(said.get(k))[:40]})"
    return ""


class _Sealer:
    """A file to write the tar into: each PIECE sealed under `key` and
    written to `f` as its length (4 bytes) and its seal."""

    def __init__(self, f, key):
        self.f, self.key, self.buf, self.n = f, key, bytearray(), 0

    def _out(self, data, last):
        blob = seal(self.n.to_bytes(8, "big") + (b"\1" if last else b"\0") + bytes(data), self.key)
        self.f.write(len(blob).to_bytes(4, "big") + blob)
        self.n += 1

    def write(self, b):
        self.buf += b
        while len(self.buf) >= PIECE:
            self._out(self.buf[:PIECE], False)
            del self.buf[:PIECE]
        return len(b)

    def finish(self):
        self._out(self.buf, True)
        self.buf = bytearray()


class _Opener:
    """The tar back out of a format 2 body, a piece at a time: each piece
    opened under `key` and held to its number; the body must end on the
    piece marked last, and nothing after it. ValueError otherwise."""

    def __init__(self, f, key):
        self.f, self.key, self.buf, self.n, self.done = f, key, b"", 0, False

    def _next(self):
        head = self.f.read(4)
        if len(head) < 4:
            raise ValueError("the bundle ends before its last piece")
        size = int.from_bytes(head, "big")
        if size > PIECE + 256:
            raise ValueError("a piece of the bundle is larger than any written")
        blob = self.f.read(size)
        try:
            data = open_with(self.key, blob)
        except Exception as e:                                     # noqa: BLE001 (Locked, or a damaged piece)
            raise ValueError("a piece of the bundle did not open") from e
        if len(data) < 9 or int.from_bytes(data[:8], "big") != self.n:
            raise ValueError("the bundle's pieces are out of order")
        self.n += 1
        self.done = data[8:9] == b"\1"
        if self.done and self.f.read(1):
            raise ValueError("the bundle goes on past its last piece")
        self.buf += data[9:]

    def close(self):
        self.f.close()

    def read(self, n=-1):
        while not self.done and (n < 0 or len(self.buf) < n):
            self._next()
        if n < 0:
            out, self.buf = self.buf, b""
        else:
            out, self.buf = self.buf[:n], self.buf[n:]
        return out


def split_form(src, content_type, file_field, dest, small=64 << 10):
    """A multipart form read from the file `src` a megabyte at a time (a
    landing's upload: never whole in memory): the `file_field` part
    written to `dest`, each other part kept as text up to `small` bytes.
    Returns (fields, whether the file part came with any bytes); ValueError
    for a form it cannot read."""
    import re as _re
    m = _re.search(r'boundary="?([^";]+)"?', content_type or "")
    if not m:
        raise ValueError("the upload is not a form")
    delim = b"\r\n--" + m.group(1).encode()
    fields, got_file, buf = {}, False, b"\r\n"
    name, sink, out = None, None, None
    with open(src, "rb") as f, open(dest, "wb") as fout:
        def more():
            return f.read(1 << 20)
        state = "start"
        while True:
            if state in ("start", "body"):
                at = buf.find(delim)
                if at < 0:
                    keep = len(delim) + 4
                    if state == "body" and len(buf) > keep:
                        sink(buf[:-keep])
                        buf = buf[-keep:]
                    chunk = more()
                    if not chunk:
                        raise ValueError("the upload ends inside its form")
                    buf += chunk
                    continue
                if state == "body":
                    sink(buf[:at])
                    if out is not None:
                        # A handful of fields is all a landing's form has:
                        # a form of thousands kept each in memory.
                        if name not in fields and len(fields) >= 16:
                            raise ValueError("the form has more fields than a landing's")
                        fields[name] = bytes(out).decode("utf-8", "replace").strip()
                buf = buf[at + len(delim):]
                while len(buf) < 2:
                    chunk = more()
                    if not chunk:
                        raise ValueError("the upload ends inside its form")
                    buf += chunk
                if buf[:2] == b"--":
                    return fields, got_file
                state = "head"
            else:
                at = buf.find(b"\r\n\r\n")
                if at < 0:
                    if len(buf) > 16 << 10:
                        raise ValueError("a part of the form has headers past 16 KiB")
                    chunk = more()
                    if not chunk:
                        raise ValueError("the upload ends inside its form")
                    buf += chunk
                    continue
                head = buf[:at].decode("utf-8", "replace")
                buf = buf[at + 4:]
                nm = _re.search(r'name="([^"]*)"', head)
                name = nm.group(1) if nm else ""
                if name == file_field:
                    out = None

                    def sink(b):
                        nonlocal got_file
                        if b:
                            got_file = True
                            fout.write(b)
                else:
                    out = bytearray()

                    def sink(b, out=out, name=name):
                        out.extend(b)
                        if len(out) > small:
                            raise ValueError(f"the form's {name or 'unnamed'} field is past {small} bytes")
                state = "body"


# The manifest line is plain, read before anything is opened, so it is held
# to the body by a MAC under the bundle's key, checked once the body is
# unpacked and before anything here changes. Every bundle carries
# the mark below as its first sealed entry, so a MAC taken off the line is
# caught too, and a body with no mark is refused.
MANIFEST_MARK = "bundle.json"


def _manifest_mac(key, m):
    body = json.dumps({k: v for k, v in m.items() if k != "mac"}, sort_keys=True, separators=(",", ":")).encode()
    return hmac.new(hmac.new(key, f"{product.ORIGIN} bundle manifest".encode(), hashlib.sha256).digest(), body, hashlib.sha256).hexdigest()


def _manifest_held(path, key, work):
    """Why the manifest line is not the one the bundle was sealed with, or
    "" when it is."""
    try:
        mark = json.loads((Path(work) / MANIFEST_MARK).read_text())
    except (OSError, ValueError):
        mark = None
    if not isinstance(mark, dict) or not mark.get("mac"):
        return "the bundle comes from a build too old to land here: nothing here was changed"
    try:
        with open(path, "rb") as f:
            f.readline()
            m = json.loads(f.readline())
    except (OSError, ValueError):
        m = None
    if not isinstance(m, dict) or not hmac.compare_digest(str(m.get("mac") or ""), _manifest_mac(key, m)):
        return "the bundle's outer details were changed after it was made (its kind, origin or version): nothing here was changed"
    # Which pack it is, said by the details and sealed in the body: the two
    # are sealed apart under one key, so the id is what holds a body to its
    # own details. A bundle from before packs had one carries none in either.
    if str(m.get("pack") or "") != str(mark.get("pack") or ""):
        return "the bundle's body is not the one its outer details were written for: nothing here was changed"
    return ""


# The manifest's room ahead of the body: the line is padded to it with
# spaces (whitespace JSON reads past), so the body is written once, in
# place, rather than to a file beside it and copied after, which needed
# twice the bundle's size free on the disk it was packed on.
MANIFEST_SLOT = 64 << 10


def write_bundle(dest, header, manifest, key, **pack_kw):
    """A bundle written to `dest` as it is packed, never whole in memory:
    `header`, the manifest line (`manifest(counts)`, a dict, its format
    set here), then the body sealed under `key` a piece at a time. The
    manifest names the body's counts, so its line is a slot of spaces
    filled in once the body is written. Each bundle is given an id of its
    own, in its manifest (`pack`) and sealed in its body's first entry.
    Returns (manifest, counts)."""
    dest = Path(dest)
    pack_id = secrets.token_hex(16)
    # The database's log folded into it first, so the copy is not torn.
    with contextlib.suppress(Exception):
        checkpoint()
    with open(dest, "wb") as out:
        out.write(header)
        out.write(b" " * (MANIFEST_SLOT - 1) + b"\n")
        sealer = _Sealer(out, key)
        with tarfile.open(fileobj=sealer, mode="w|gz") as tar:
            mark = json.dumps({"mac": True, "pack": pack_id}).encode()
            info = tarfile.TarInfo(MANIFEST_MARK)
            info.size, info.mtime, info.mode = len(mark), int(time.time()), 0o600
            tar.addfile(info, io.BytesIO(mark))
            counts = _pack_into(tar, **pack_kw)
        sealer.finish()
        m = dict(manifest(counts), format=FORMAT, pack=pack_id, sealed_as=dict(SEALED_AS))
        m["mac"] = _manifest_mac(key, m)
        line = json.dumps(m).encode()
        if len(line) >= MANIFEST_SLOT:
            raise OSError(f"the bundle's details ran past their {MANIFEST_SLOT >> 10} KiB")
        out.seek(len(header))
        out.write(line + b" " * (MANIFEST_SLOT - 1 - len(line)))
    return m, counts


def pack(repos=False, carry_key=False, stores=None):
    """The tree a move or a backup carries, as one gzipped tar in memory (a
    small tree, as the tests make; a bundle is write_bundle's, streamed).
    Returns (bytes, counts)."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        counts = _pack_into(tar, repos=repos, carry_key=carry_key, stores=stores)
    return buf.getvalue(), counts


# The database's files under every name it has had: an install made before
# keeps the name it made it under (product.found).
DB_FILES = tuple(n + end for n in product.every("{slug}.db") for end in ("", "-wal", "-shm", "-journal"))


def _db_name(state):
    """The database's file name in `state`, as that install has it."""
    return product.found(Path(state), "{slug}.db").name


def _db_snapshot():
    """A consistent copy of the state's database, by SQLite's backup, in a
    file under the state the walk never packs (.move-); None where there is
    no database there or it could not be read, and the file goes as it is."""
    src = STATE / _db_name(STATE)
    if not src.is_file():
        return None
    import sqlite3
    dest = STATE / f".move-db-{os.getpid()}-{threading.get_ident()}"
    try:
        a = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=30)
        try:
            b = sqlite3.connect(str(dest))
            try:
                a.backup(b)
            finally:
                b.close()
        finally:
            a.close()
        os.chmod(dest, 0o600)
        return dest
    except (sqlite3.Error, OSError):
        dest.unlink(missing_ok=True)
        return None


def _stores_under_state():
    """The stores kept under the state that a bundle carries with it, each
    as its path below the state: what is packed from where it is, outside
    the freeze. One the state's walk leaves out anyway (LEAVE) is not
    among them."""
    out = []
    for path in (store_paths() or {}).values():
        try:
            rel = Path(os.path.abspath(path)).relative_to(os.path.abspath(STATE))
        except (ValueError, TypeError):
            continue
        if rel.parts and rel.parts[0] not in LEAVE and not rel.parts[0].startswith(NEVER_PACKED) and rel not in out:
            out.append(rel)
    return sorted(out)


def _copy_records(src, dest, leave, big):
    """What the state holds besides its stores, copied into `dest` as it is
    at this moment: every file and link the walk would pack (_tar_tree),
    but for the top names in `leave` and the folders in `big`. Raises
    OSError or shutil.Error where a file cannot be copied."""
    src, dest = Path(src), Path(dest)
    dest.mkdir(mode=0o700)
    skip = {src / rel for rel in big}
    for at, dirs, files in os.walk(src):
        here = Path(at)
        if here == src:
            dirs[:] = [d for d in dirs if d not in leave and not d.startswith(NEVER_PACKED)]
            files = [f for f in files if f not in leave and not f.startswith(NEVER_PACKED)]
        # A link to a folder goes as the link it is, never walked into.
        links = [d for d in dirs if (here / d).is_symlink()]
        dirs[:] = sorted(d for d in dirs if d not in links and here / d not in skip)
        to = dest / here.relative_to(src)
        to.mkdir(parents=True, exist_ok=True)
        for name in sorted(files + links):
            p = here / name
            if p.is_symlink():
                os.symlink(os.readlink(p), to / name)
            elif p.is_file():
                shutil.copy2(p, to / name)


def _tar_carried(tar):
    """Into `tar`, under secrets/, what the root helper packs of a secrets
    folder this account cannot read: its count, 0 where the helper cannot
    run or the folder holds nothing to carry."""
    rc, data, _why = _carry("pack")
    if rc != 0 or not data or len(data) > CARRY_MAX:
        return 0
    n = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as src:
            for m in src.getmembers():
                name = m.name.removeprefix("./")
                if not m.isfile() or not _CARRIED.fullmatch(name):
                    continue
                info = tarfile.TarInfo(f"secrets/{name}")
                info.size, info.mtime, info.mode = m.size, m.mtime, 0o600
                tar.addfile(info, src.extractfile(m))
                n += 1
    except (tarfile.TarError, OSError):
        return n
    return n


def _pack_into(tar, repos=False, carry_key=False, stores=None):
    """Into `tar`, the tree a move or a backup carries: the state without
    its logs and job trees, the stores kept outside it (`stores` names the
    kinds; None is every kind but STORES_OFF), the repositories when asked,
    the secrets, the install key when asked. Returns the counts."""
    counts = {}
    # The database by SQLite's own backup, never as a file copy:
    # the server writes it all the while (its minute's fold among it), and
    # a copy read across a write is torn. The file and its log are left out
    # of the walk, the snapshot put in their place.
    # ...and the files beside it at that same moment: no state file lands
    # while the database and the records are copied (statefile.frozen), so
    # the bundle is not an account from before a change and its secrets
    # from after it. Only that copy is taken under the freeze. The stores
    # kept under the state (the relays, the Git view's trees, the daily
    # snapshots, the images) are no record of any moment and can be many
    # gigabytes: they are walked from where they are once writes go on
    # again, with the packing and the sealing of all of it, so no save
    # waits minutes on a bundle.
    big = _stores_under_state()
    copy = STATE / f".move-records-{os.getpid()}-{threading.get_ident()}"
    snap = None
    try:
        with statefile.frozen():
            snap = _db_snapshot()
            leave = LEAVE | (set(DB_FILES) if snap else set())
            try:
                _copy_records(STATE, copy, leave, big)
            except (OSError, shutil.Error):
                # No room for the copy, or a file of it unreadable: the
                # state is walked as it is, under the freeze, which is slow
                # and still one moment.
                shutil.rmtree(copy, ignore_errors=True)
                copy = None
                counts["state"] = _tar_tree(tar, STATE, "state", leave=leave)
        if copy is not None:
            counts["state"] = _tar_tree(tar, copy, "state")
            for rel in big:
                counts["state"] += _tar_tree(tar, STATE / rel, f"state/{rel.as_posix()}")
        if snap:
            tar.add(str(snap), arcname=f"state/{_db_name(STATE)}", recursive=False)
    finally:
        if snap:
            snap.unlink(missing_ok=True)
        if copy is not None:
            shutil.rmtree(copy, ignore_errors=True)
    for kind, path in (store_paths() or {}).items():
        if path and not paths.inside(path, STATE) and (kind in stores if stores is not None else kind not in STORES_OFF):
            counts[kind] = _tar_tree(tar, path, f"stores/{kind}")
    if repos:
        counts["repos"] = _tar_tree(tar, WORKSPACE, "workspace")
    # The install key's own folder under the secrets (lib/boot.sh
    # install_key_made) stays out: the key travels only as the entry below,
    # when ticked.
    if _secrets_closed():
        counts["secrets"] = _tar_carried(tar)
    elif SECRETS and Path(SECRETS).is_dir():
        counts["secrets"] = _tar_tree(tar, SECRETS, "secrets", leave=SECRETS_LEAVE)
    if carry_key:
        k = install_key() or b""
        if k:
            info = tarfile.TarInfo("install-key")
            info.size = len(k)
            info.mtime = int(time.time())
            tar.addfile(info, io.BytesIO(k))
            counts["install_key"] = 1
    return counts


def prepare(principal, to, repos=False, carry_key=False, stores=None):
    """The move armed: a new token, returned once and never kept, its key
    kept here, the nodes told from the next hello, and a first bundle
    packed under it (repacked fresh by each download or pull). `stores`
    names the store kinds it carries (None: every kind but STORES_OFF)."""
    to = str(to or "").strip().rstrip("/")
    if to and not to.startswith(("http://", "https://")):
        return {"error": "the new home's address is where its page will be reached, as http:// or https://"}
    if _load().get("moved_to"):
        return {"error": "this controller has moved already; nothing more leaves here"}
    token = new_token()
    key = key_of(token)
    made_at = int(time.time())
    # The record first, so the bundle carries it: the new home answers the
    # nodes' knocks from the key kept here, under the state that moved.
    with _lock:
        d = _load()
        for old in (STATE / "move").glob("*" + BUNDLE_SUFFIX):
            old.unlink(missing_ok=True)
        d = {k: v for k, v in d.items() if k in ("moved_to", "moved_at")}
        d.update(made_at=made_at, to=to, bundle="", size=0, used=False, repos=bool(repos), carries_key=bool(carry_key),
                 stores=sorted(str(k) for k in stores) if stores is not None else None,
                 token_hash=token_hash(token), key_b64=base64.b64encode(key).decode(), by=str(principal)[:80])
        _save(d)
    r = pack_bundle()
    if r.get("error"):
        return r
    return {"ok": True, "token": token, "bundle": r["bundle"], "size": r["size"], "counts": r["counts"], "to": to, "made_at": made_at}


def far_nodes(to, nodes):
    """The nodes that cannot follow a move to `to`: a new home named by an
    address of the local network, and a node that dials in from outside it
    (a node on a server elsewhere stayed quiet after a
    move to a LAN address), unless it dials a public hostname, which it is
    told to keep (node_url). `nodes` is [(name, address, hostname)]; the
    names."""
    import ipaddress
    host = urllib.parse.urlsplit(str(to or "")).hostname or ""
    try:
        here = ipaddress.ip_address(host)
    except ValueError:
        return []
    if not (here.is_private or here.is_loopback or here.is_link_local):
        return []
    out = []
    for name, addr, *host in nodes:
        if host and host[0]:
            continue
        try:
            a = ipaddress.ip_address(str(addr or "").split("%")[0])
        except ValueError:
            continue
        if a.is_global:
            out.append(str(name))
    return out


def far_said(far, to):
    one = len(far) == 1
    return (f"{', '.join(far)} {'dials' if one else 'dial'} in from outside this network, so {to} cannot be reached from "
            f"{'it' if one else 'them'}: prepare the move with an address {'it reaches' if one else 'they reach'}, or enroll "
            f"{'it' if one else 'them'} again first at the hostname Reach from outside gives this controller")


def pack_bundle():
    """The bundle packed fresh under the armed move's key, written under
    STATE/move in place of the one before (what moves is the state
    at the moment of moving, not at Prepare). {ok, bundle, size, counts}
    or {error}."""
    d = _load()
    key = _key()
    if not d.get("made_at") or not key or d.get("restored_at"):
        return {"error": "no move is prepared"}
    out_dir = STATE / "move"
    out_dir.mkdir(parents=True, exist_ok=True)
    # Named to the millisecond: two packs in one second are two bundles.
    stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}"
    name = f"{product.SLUG}-move-{stamp}{BUNDLE_SUFFIX}"
    tmp = out_dir / (name + ".partial")

    def manifest_of(counts):
        return {"version": build_version(), "state_version": int(state_version() or 0), "made_at": int(d["made_at"]),
                "packed_at": int(time.time()), "from": page_url(), "to": d.get("to", ""), "repos": bool(d.get("repos")),
                "carries_key": bool(d.get("carries_key") and counts.get("install_key")),
                "nodes": list(node_ids()), "bare_metal": bool(bare_metal()), "counts": counts, "token_hash": d.get("token_hash", "")}
    # The bundle before goes first: it is the state as it was then, never
    # what moves, and kept while the new one was packed it took its room
    # twice over on a disk the bundle may only just fit.
    for old in out_dir.glob("*"):
        if old.suffix == BUNDLE_SUFFIX or old.name.endswith((".partial", ".body")):
            old.unlink(missing_ok=True)
    try:
        manifest, counts = write_bundle(tmp, HEADER, manifest_of, key, repos=bool(d.get("repos")), carry_key=bool(d.get("carries_key")),
                                        stores=set(d["stores"]) if isinstance(d.get("stores"), list) else None)
        os.replace(tmp, out_dir / name)
        with _lock:
            d = _load()
            d.update(bundle=name, size=(out_dir / name).stat().st_size, packed_at=manifest["packed_at"], carries_key=manifest["carries_key"],
                     pack=manifest["pack"])
            _save(d)
    except OSError as e:
        tmp.unlink(missing_ok=True)
        (out_dir / name).unlink(missing_ok=True)
        return {"error": f"the bundle could not be written: {_no_room_said(e, out_dir, bool(d.get('repos')))}"}
    return {"ok": True, "bundle": name, "size": d["size"], "counts": counts}


def _no_room_said(e, where, repos):
    """An error packing a bundle as a sentence; a full disk said with
    where it is and what to do about it."""
    if getattr(e, "errno", None) != errno.ENOSPC:
        return str(e.strerror or e)
    try:
        free = f"{shutil.disk_usage(str(where)).free / 1e9:.1f} GB"
    except OSError:
        free = "too little"
    return (f"the disk holding this controller's state filled up, with {free} free once the unfinished bundle was removed"
            + (", so free room there or prepare the move without the repositories" if repos else ", so free room there and try again"))


# A backup of the controller under a token of its own:
# kept here under a name never packed, the newest alone.
BACKUP_DIR = ".move-backup"
# Named for the product, and found under each name it has had, so a backup
# made just before a rename is still downloaded after it.
BACKUP_NAME = re.compile("(?:" + "|".join(re.escape(s) for s in (product.SLUG, *product.EARLIER_SLUGS) if s)
                         + r")-backup-[0-9-]+" + re.escape(BUNDLE_SUFFIX))


def backup_bundle(principal, repos=False, carry_key=False, stores=None):
    """A copy of the controller to keep: the state,
    the stores ticked, the spaces' repositories and the install key when
    ticked, packed as a move's bundle under a new token returned once and
    never kept, landed later on a controller being set up as a move is. No
    move is armed and no node told; landed, it never tells this controller,
    and nodes still there follow by the line the new Nodes page gives.
    {ok, token, bundle, size, counts} or {error}."""
    if _load().get("moved_to"):
        return {"error": "this controller has moved already; nothing more leaves here"}
    token = new_token()
    key = key_of(token)
    out_dir = STATE / BACKUP_DIR
    out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}"
    name = f"{product.SLUG}-backup-{stamp}{BUNDLE_SUFFIX}"
    tmp = out_dir / (name + ".partial")
    now = int(time.time())

    def manifest_of(counts):
        return {"kind": "token-backup", "version": build_version(), "state_version": int(state_version() or 0), "made_at": now,
                "packed_at": now, "from": page_url(), "to": "", "repos": bool(repos),
                "carries_key": bool(carry_key and counts.get("install_key")), "nodes": list(node_ids()),
                "bare_metal": bool(bare_metal()), "counts": counts, "token_hash": token_hash(token), "by": str(principal)[:80]}
    try:
        manifest, counts = write_bundle(tmp, HEADER, manifest_of, key, repos=bool(repos), carry_key=bool(carry_key),
                                        stores=set(stores) if stores is not None else None)
        os.replace(tmp, out_dir / name)
    except OSError as e:
        tmp.unlink(missing_ok=True)
        return {"error": f"the backup could not be written: {_no_room_said(e, out_dir, bool(repos))}"}
    for old in out_dir.glob("*"):
        if old.name != name:
            old.unlink(missing_ok=True)
    return {"ok": True, "token": token, "bundle": name, "size": (out_dir / name).stat().st_size, "counts": counts}


def backup_path(name):
    """The backup's file by its name, or None."""
    p = STATE / BACKUP_DIR / str(name or "")
    return p if BACKUP_NAME.fullmatch(str(name or "")) and p.is_file() else None


def forget(principal):
    """The armed move withdrawn: the bundle gone, the nodes told nothing more."""
    with _lock:
        d = _load()
        if not d.get("made_at") or d.get("restored_at"):
            return {"error": "no move is prepared"}
        if d.get("moved_to"):
            return {"error": "this controller has moved; the move is not withdrawn after it landed"}
        for old in (STATE / "move").glob("*" + BUNDLE_SUFFIX):
            old.unlink(missing_ok=True)
        d = {k: v for k, v in d.items() if k in ("moved_to", "moved_at")}
        _save(d)
    return {"ok": True}


# The root helper's keeping of a moved controller's deploy keys, set by
# the server: (folder) -> what to say of it; None where there is no helper.
place_deploy_keys = None


# The public hostname a node dials the controller at through the home tunnel
# (nodes.tunnel_host), "" for one on the network: handed in by the server.
tunnel_host = lambda nid: ""  # noqa: E731


def node_url(nid, here):
    """Where a node reaches the controller after a move: the public hostname
    it was enrolled at, which the tunnel's settings carry to the new home,
    else `here` (a node on a server elsewhere could
    never follow a move to a local address)."""
    h = tunnel_host(nid)
    return f"https://{h}" if h else here


def for_node(nid):
    """What a node's hello carries while a move is armed, and what the old
    controller's "moved" answer carries after (a node that never
    heard the move hears it then and knocks): the new address and that
    node's challenge; {} with no move armed, and {} on the controller the
    move landed on, whose record came with the bundle."""
    d = _load()
    if not d.get("made_at") or not d.get("to") or d.get("restored_at"):
        return {}
    key = _key()
    if not key:
        return {}
    if nid not in (d.get("told") or []):
        # Which nodes have heard it, for the section's count: written once
        # per node, not on every hello.
        with _lock:
            d = _load()
            told = [x for x in (d.get("told") or []) if isinstance(x, str)]
            if nid not in told and d.get("made_at"):
                d["told"] = told + [str(nid)]
                _save(d)
    return {"url": node_url(nid, d.get("moved_to") or d["to"]), "expect": challenge(key, nid)}


def moved_answer(nid, pin=""):
    """The old controller's answer to a node's call once it moved (the 410
    its agent door says): where to, and for a node it knows, that node's
    challenge (for_node) with the key it knocks under there: `pin`, this
    controller's own key, which went to the new home with the rest of its
    state ("" where its port answers under none). Said down the channel the
    node already holds, as the hello that armed the move said it, so a node
    that pinned a certificate before keys were pinned knocks under the key
    too, rather than with none."""
    mv = for_node(nid) if nid else {}
    if mv and pin:
        mv = {**mv, "pin": pin}
    return {"error": "this controller moved", "moved": True, "to": moved_to(), **({"move": mv} if mv else {})}


def answer_for(nid):
    """The new controller's answer to a node's knock, once the bundle is
    restored here (the record came with it): the challenge the old
    controller told that node to expect, which only a holder of the move
    key can say back; "" when no move landed here."""
    d = _load()
    if not d.get("key_b64") or not d.get("restored_at"):
        return ""
    try:
        key = base64.b64decode(d["key_b64"])
    except ValueError:
        return ""
    return challenge(key, nid)


def mark_moved(to, how="pressed", landed_at=0):
    """The old controller, once the new one is up: read-only, saying where,
    and how it learned (pressed, told by the new controller, or asked)."""
    with _lock:
        d = _load()
        d.update(moved_to=str(to or "")[:200], moved_at=int(time.time()), used=True, moved_how=how,
                 landed_at=int(landed_at or d.get("landed_at") or 0))
        _save(d)
    return {"ok": True, "to": d["moved_to"], "how": how}


def moved_to():
    return str(_load().get("moved_to") or "")


# ---- the landing, told both ways --------------------------------

def take_landing(req):
    """POST /api/v1/move/landed on the old controller: the new controller's
    word that the bundle landed, {hash, at, proof, here}. The hash names
    the armed move, the proof is HMAC(key, landed\0at); right, this
    controller marks itself moved to the address it was prepared for (or
    the one the new controller says it is at, when none was named).
    (payload, status)."""
    d = _load()
    if not armed():
        return {"error": "no move is prepared here"}, 404
    if d.get("moved_to"):
        return {"ok": True, "moved": True, "to": d["moved_to"]}, 200
    if str(req.get("hash") or "") != str(d.get("token_hash") or ""):
        return {"error": "not this controller's move"}, 403
    try:
        at = int(req.get("at") or 0)
    except (TypeError, ValueError):
        at = 0
    want = landed_proof(_key(), at)
    if not at or not hmac.compare_digest(str(req.get("proof") or ""), want):
        return {"error": "the proof does not verify"}, 403
    to = d.get("to") or str(req.get("here") or "").strip().rstrip("/")[:200]
    r = mark_moved(to, how="told", landed_at=at)
    audit("controller", "moved-by-landing", {"to": to, "landed_at": at})
    return {"ok": True, "moved": True, "to": r["to"]}, 200


def answer_asked(q):
    """GET /api/v1/move/landed?hash=..&nonce=..&proof=.. on the new
    controller: the old controller asking whether its bundle landed here.
    The proof is HMAC(key, asked\0nonce) under the key that came with the
    bundle. (payload, status)."""
    d = _load()
    if not d.get("restored_at") or not d.get("key_b64"):
        return {"error": "no move landed here"}, 404
    if str(q.get("hash") or "") != str(d.get("token_hash") or ""):
        return {"error": "not this controller's move"}, 403
    nonce = str(q.get("nonce") or "")[:64]
    if not nonce or not hmac.compare_digest(str(q.get("proof") or ""), asked_proof(_key(), nonce)):
        return {"error": "the proof does not verify"}, 403
    return {"ok": True, "landed_at": int(d["restored_at"]), "here": page_url() or d.get("to", "")}, 200


def _peer_ctx():
    """TLS to the other controller: not verified, since neither knows the
    other's certificate; what is said either way is an HMAC under the move
    key, which a listener can neither forge nor use, and the bundle is
    sealed. Said in docs/install.md."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _peer_json(url, body=None, timeout=None):
    """One call to the other controller: (status, dict)."""
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                 method="POST" if body is not None else "GET",
                                 headers={"User-Agent": "AerieOS", **({"Content-Type": "application/json"} if body is not None else {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout or PEER_TIMEOUT, context=_peer_ctx()) as r:
            raw = r.read()
            st = r.status
    except urllib.error.HTTPError as e:
        raw, st = e.read(), e.code
    except (OSError, ValueError) as e:
        return 0, {"error": f"{type(e).__name__}: {e}"}
    try:
        j = json.loads(raw) if raw else {}
    except ValueError:
        j = {"error": raw[:200].decode("utf-8", "replace")}
    return st, j if isinstance(j, dict) else {}


def ask_new(force=False):
    """The old controller, armed and not yet marked moved, asking the new
    address whether the bundle landed there; marked moved on a verified
    yes. Once per TICK_S unless forced. True when it learned so."""
    d = _load()
    if not armed() or d.get("moved_to") or not d.get("to"):
        return False
    now = int(time.time())
    if not force and now - int(d.get("asked_at") or 0) < TICK_S:
        return False
    nonce = secrets.token_hex(16)
    q = urllib.parse.urlencode({"hash": d.get("token_hash", ""), "nonce": nonce, "proof": asked_proof(_key(), nonce)})
    st, r = _peer_json(f"{d['to'].rstrip('/')}/api/v1/move/landed?{q}")
    with _lock:
        d = _load()
        d.update(asked_at=now, asked_error="" if st == 200 or st == 404 else (r.get("error") or f"answered {st}"))
        _save(d)
    if st == 200 and r.get("ok") and r.get("landed_at"):
        mark_moved(d.get("to") or r.get("here", ""), how="asked", landed_at=r["landed_at"])
        audit("controller", "moved-by-asking", {"to": d.get("to", ""), "landed_at": r["landed_at"]})
        return True
    return False


def tell_old(force=False):
    """The new controller, once the bundle landed here, telling the old
    address so until it answers (200: taken; 404: no move armed there any
    more, which is an answer too). Once per TICK_S unless forced. True
    once it has been told."""
    d = _load()
    if not d.get("restored_at") or d.get("told_at") or not d.get("came_from"):
        return bool(d.get("told_at"))
    now = int(time.time())
    if not force and now - int(d.get("tell_tried_at") or 0) < TICK_S:
        return False
    body = {"hash": d.get("token_hash", ""), "at": int(d["restored_at"]), "proof": landed_proof(_key(), int(d["restored_at"])),
            "here": page_url() or d.get("to", "")}
    st, r = _peer_json(f"{str(d['came_from']).rstrip('/')}/api/v1/move/landed", body)
    with _lock:
        d = _load()
        d["tell_tried_at"] = now
        if st in (200, 404):
            d["told_at"] = now
            d["told_how"] = "taken" if st == 200 else "no move armed there"
        else:
            d["tell_error"] = r.get("error") or (f"answered {st}" if st else "no answer")
        _save(d)
    return st in (200, 404)


def tick():
    """The loop's pass (server._move_loop): the old side asks, the new side
    tells, whichever this controller is."""
    ask_new()
    tell_old()


# ---- the pull ------------------------------------------------------

def serve_fetch(q):
    """GET /api/v1/move/bundle?hash=..&nonce=..&at=..&tproof=.. on the old
    controller: the new install pulling the bundle with a proof derived
    from the token (HMAC(key, fetch\0nonce\0at)), the bundle packed fresh
    for it. A nonce is good once, and its time has to be within half of
    NONCE_LIFE of this clock, either way: nonces are remembered for the
    whole of it, so a proof cannot outlive the memory of its nonce. A pull
    whose proof carries no time (an install older than this one) is
    refused. (path, "") or ("", why, status)."""
    d = _load()
    if not armed():
        return "", "no move is prepared here", 404
    if d.get("moved_to"):
        return "", "this controller has moved already", 410
    if str(q.get("hash") or "") != str(d.get("token_hash") or ""):
        return "", "not this controller's move", 403
    nonce = str(q.get("nonce") or "")[:64]
    now = int(time.time())
    try:
        at = int(str(q.get("at") or ""))
    except ValueError:
        return "", "this pull's proof carries no time, as an install older than this controller sends it: update the install that is pulling, then pull again", 403
    if not nonce or not hmac.compare_digest(str(q.get("tproof") or ""), fetch_proof(_key(), nonce, at)):
        return "", "the proof does not verify", 403
    if abs(now - at) > NONCE_LIFE // 2:
        return "", (f"the two controllers' clocks differ by about {max(1, abs(now - at) // 60)} minutes, and a pull's proof is good for "
                    f"{NONCE_LIFE // 120}: set the time on both, then pull again"), 403
    with _lock:
        d = _load()
        used = {k: v for k, v in (d.get("fetch_nonces") or {}).items() if now - int(v) < NONCE_LIFE}
        if nonce in used:
            return "", "that proof was used already", 403
        used[nonce] = now
        d["fetch_nonces"] = used
        _save(d)
    r = pack_bundle()
    if r.get("error"):
        return "", r["error"], 500
    audit("controller", "move-bundle-pulled", {"bundle": r["bundle"], "size": r["size"]})
    return str(STATE / "move" / r["bundle"]), "", 200


def pulled_headers(q):
    """What the old controller says beside the bundle it hands a pull: the
    id of the pack it just made for it, and that id's proof under the
    pull's nonce (pack_proof)."""
    pack = str(_load().get("pack") or "")
    if not pack:
        return {}
    return {"X-Aerie-Pack": pack, "X-Aerie-Pack-Proof": pack_proof(_key(), str(q.get("nonce") or "")[:64], pack)}


def room_for(size, where):
    """"" when `where` has room for a bundle of `size` bytes and what it
    unpacks to (twice it, and a little), or why not (a stick before a
    system pool lands on its own small partition)."""
    try:
        free = shutil.disk_usage(str(where)).free
    except OSError:
        return ""
    need = 2 * int(size or 0) + (256 << 20)
    if free >= need:
        return ""
    gb = lambda n: f"{n / 1e9:.1f} GB"  # noqa: E731
    # A stick keeps a landing on itself until a system pool is named.
    return (f"this machine has {gb(free)} free where a move lands and the bundle needs about {gb(need)}: make it without the "
            "repositories, land it, then name their folder as the spaces folder on the Nodes page")


def fetch_bundle(old_url, token, dest):
    """The new install pulling the bundle from the old controller into
    `dest`, under the proof the token derives. "" or why."""
    old_url = str(old_url or "").strip().rstrip("/")
    if not old_url.startswith(("http://", "https://")):
        return "the old controller's address is where its page is reached, as http:// or https://"
    key = key_of(token)
    nonce, at = secrets.token_hex(16), int(time.time())
    # Both forms of the proof: the timed one a controller of this release
    # holds a pull to, and the one without, which is all an older one reads.
    q = urllib.parse.urlencode({"hash": token_hash(token), "nonce": nonce, "proof": fetch_proof(key, nonce),
                                "at": at, "tproof": fetch_proof(key, nonce, at)})
    req = urllib.request.Request(f"{old_url}/api/v1/move/bundle?{q}", headers={"User-Agent": "AerieOS"})
    try:
        with urllib.request.urlopen(req, timeout=3600, context=_peer_ctx()) as r:
            why = room_for(int(r.headers.get("Content-Length") or 0), Path(dest).parent)
            if why:
                return why
            pack, said = str(r.headers.get("X-Aerie-Pack") or ""), str(r.headers.get("X-Aerie-Pack-Proof") or "")
            # Never past what an upload may be, nor what room there is: an
            # answer with no length was read without end.
            most = 16 << 30
            got = 0
            with open(dest, "wb") as f:
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    got += len(chunk)
                    if got > most:
                        return "the old controller's answer ran past 16 GB, more than any bundle: stopped"
                    if got % (256 << 20) < len(chunk) and room_for(1 << 30, Path(dest).parent):
                        return "the disk here is filling up with the old controller's answer: stopped"
                    f.write(chunk)
    except urllib.error.HTTPError as e:
        try:
            why = json.loads(e.read()).get("error") or f"answered {e.code}"
        except (ValueError, AttributeError):
            why = f"answered {e.code}"
        return f"the old controller did not hand the bundle over: {why}"
    except (OSError, ValueError) as e:
        return f"the old controller at {old_url} did not answer: {type(e).__name__}: {e}"
    # Which pack this is, by the old controller's own word for this pull:
    # required of a move, so a controller from before packs had an id is
    # updated first, and a pack made earlier for the same move is not taken
    # for the one made now.
    if not pack:
        return "the old controller is on a build from before a bundle said which pack it is: update it, then move again"
    if not hmac.compare_digest(said, pack_proof(key, nonce, pack)):
        return "the old controller's word on which bundle it sent does not verify: nothing here was changed"
    m = read_manifest(dest)[0]
    if str((m or {}).get("pack") or "") != pack:
        return "the bundle that arrived is not the one the old controller packed for this pull: nothing here was changed"
    return ""


# ---- the nodes not yet here ------------------------------------------

def follow_line(nid):
    """The one line to run on a node that outlived the old controller: the
    agent's follow verb with this address and the challenge this
    controller holds the key for."""
    d = _load()
    key = _key()
    if not d.get("restored_at") or not key:
        return ""
    # The address the move named first: it is where the nodes were told to
    # go; the page's public name may be the tunnel's, which a node on the
    # network was never enrolled at.
    return f"aerieos-agent follow {node_url(nid, d.get('to') or page_url() or '')} {challenge(key, nid)}"


def node_here(nid):
    """A node's hello on the controller a move landed on (nodes.hello): the
    node is here now, written once; nothing elsewhere."""
    d = _load()
    if not d.get("restored_at") or nid not in (d.get("nodes") or []) or nid in (d.get("here") or []):
        return
    with _lock:
        d = _load()
        here = [x for x in (d.get("here") or []) if isinstance(x, str)]
        if nid not in here:
            d["here"] = here + [str(nid)]
            _save(d)


def not_yet_here():
    """On the controller a move landed on: the nodes the bundle named that
    have not said hello here since (node_here), each with its follow line;
    [] elsewhere."""
    d = _load()
    if not d.get("restored_at"):
        return []
    here = set(d.get("here") or [])
    return [{"id": nid, "name": node_name(nid), "line": follow_line(nid)} for nid in d.get("nodes") or [] if nid not in here]


def read_manifest(path):
    """The bundle's manifest, or (None, why)."""
    try:
        with open(path, "rb") as f:
            head = f.readline()
            if head not in (HEADER, BACKUP_HEADER):
                return None, "not an AerieOS move bundle or backup"
            line = f.readline()
        m = json.loads(line)
        if isinstance(m, dict) and head == BACKUP_HEADER:
            m["kind"] = "backup"
        if not isinstance(m, dict) or m.get("format") not in FORMATS:
            return None, "a bundle of a format this build does not read"
        if why := sealed_as_refused(m):
            return None, why
        return m, ""
    except (OSError, ValueError) as e:
        return None, f"could not read the bundle: {e}"


def _set_aside_clashes(carried, workspace_dir, stamp, state_dir):
    """A space folder this controller has, of the same name as one the
    bundle carries (or a deleted one in its trash), moved into the trash
    under a name of its own before the copy, never merged with the bundle's:
    two repositories' files mixed in one folder, and this one's
    space gone from the records the landing replaces. A landing cut midway
    and landed again finishes its own copy. What was set aside, said."""
    if cut_landing(state_dir):
        return []
    bin_ = workspace_dir / ".trash"
    said = []

    def aside(here, name):
        bin_.mkdir(exist_ok=True)
        dest, n = bin_ / f"{name}-before-move-{stamp}", 1
        while dest.exists():
            n += 1
            dest = bin_ / f"{name}-before-move-{stamp}-{n}"
        here.rename(dest)
        return dest.name

    for top in sorted(carried.iterdir()):
        here = workspace_dir / top.name
        if top.name == ".trash" and top.is_dir() and bin_.is_dir():
            for t in sorted(top.iterdir()):
                if (bin_ / t.name).exists():
                    said.append(f"{t.name}: a deleted space of that name was in this controller's trash; it is there now as {aside(bin_ / t.name, t.name)}")
            continue
        if top.name.startswith(".") or not (here.exists() or here.is_symlink()):
            continue
        if here.is_dir() and not here.is_symlink() and not any(here.iterdir()):
            continue
        said.append(f"{top.name}: this controller had a space folder of that name; it is in the workspace's trash as {aside(here, top.name)}, and the moved one in its place")
    return said


def _carry_share_people(aside, state_dir):
    """The accounts this controller made from an old system's share users
    (users.adopt: no password of their own, an SMB password's hash) carried
    into the landed accounts under the same id, so the shares already served
    to them keep their people; a name or an id the landed accounts
    already have is left and said. What was carried or left, said."""
    try:
        was = json.loads((aside / "users.json").read_text())
        now = json.loads((state_dir / "users.json").read_text())
    except (OSError, ValueError):
        return []
    if not isinstance(was, dict) or not isinstance(now, dict):
        return []
    old, new = was.get("users") or {}, now.setdefault("users", {})
    if not isinstance(old, dict) or not isinstance(new, dict):
        return []
    uids = {str((u or {}).get("uid") or "") for u in new.values() if isinstance(u, dict)}
    carried, left, lost = [], [], []
    for name, u in sorted(old.items()):
        if not isinstance(u, dict) or u.get("password") or not u.get("smb_nt") or u.get("role") == "owner":
            continue
        if name in new or str(u.get("uid") or "") in uids:
            left.append(name)
            continue
        # Its share password as this controller opens it, kept open in the
        # landed accounts: the install key may be another once the move has
        # landed, and the start after it seals what it finds open.
        nt = open_nt(u) if open_nt else str(u.get("smb_nt") or "")
        if not nt:
            lost.append(name)
            continue
        new[name] = dict(u, smb_nt=nt)
        carried.append(name)
    said = []
    if carried:
        tmp = state_dir / ".users.json.carry"
        try:
            fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(now, f, indent=1)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, state_dir / "users.json")
        except OSError as e:
            with contextlib.suppress(OSError):
                tmp.unlink()
            return [f"the share users made here ({', '.join(carried)}) could not be kept ({e}): make them again on the Users page"]
        said.append(f"the share users made here are kept as accounts with their SMB passwords: {', '.join(carried)}")
    if left:
        said.append(f"share users made here whose name the moved controller already has are its accounts now: {', '.join(left)}")
    if lost:
        said.append(f"share users made here whose SMB password could not be opened were not kept: make them again on the Users page ({', '.join(lost)})")
    return said


def _land_carried(src):
    """The bundle's secrets handed to the root helper to place: its own
    lines, [] where it could not be run or took nothing."""
    buf = io.BytesIO()
    n = 0
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for p in sorted(Path(src).rglob("*")):
            rel = p.relative_to(src).as_posix()
            if p.is_symlink() or not p.is_file() or not _CARRIED.fullmatch(rel):
                continue
            tar.add(str(p), arcname=rel, recursive=False)
            n += 1
    if not n or buf.tell() > CARRY_MAX:
        return []
    rc, out, _why = _carry("land", data=buf.getvalue())
    lines = [ln.removeprefix("secrets-carry: ") for ln in out.decode("utf-8", "replace").splitlines() if ln.strip()]
    if rc != 0:
        return []
    return [f"the old controller's secrets, placed as root: {'; '.join(lines)[:900]}"] if lines else []


def hooks_aside(state):
    """A landing's startup hooks set aside, never put where a start runs them:
    a bundle or a backup, made by anybody before an owner exists,
    could carry a *.root.sh that the next start ran as root. They land as
    startup.d.carried beside the state, for a person to read and put back by
    hand. Returns whether there were any."""
    hooks = Path(state) / "startup.d"
    if not hooks.is_dir():
        return False
    kept = Path(state) / "startup.d.carried"
    with contextlib.suppress(OSError):
        if kept.exists():
            shutil.rmtree(kept, ignore_errors=True)
        os.rename(hooks, kept)
    return True


def restore(path, token="", state_dir=None, workspace_dir=None, secrets_dir=None, build_state_version=None, here_bare_metal=None, key=None,
            work_root=None, pulled_from=""):
    """The bundle unsealed under the token and put in place of the state here
    (the state as it is moved aside, as a reset does), its stores where the
    records name them, the repositories into the workspace, the secrets into
    theirs, the install key where it is read; held to the version gate first:
    never onto a build whose state version is older than the bundle's.
    `pulled_from` is the address the bundle was pulled from, which stands
    as where it came from when the old controller named none of its own.
    Returns {ok, moved_aside, counts} or {error}."""
    state_dir = Path(state_dir or STATE)
    state_dir.mkdir(parents=True, exist_ok=True)
    workspace_dir = Path(workspace_dir or WORKSPACE)
    secrets_dir = Path(secrets_dir) if secrets_dir else (Path(SECRETS) if SECRETS else None)
    here_ver = int(build_state_version if build_state_version is not None else state_version() or 0)
    m, why = read_manifest(path)
    if not m:
        return {"error": why}
    # A bundle names the state it carries; one that names none is not landed.
    try:
        m["state_version"] = int(m.get("state_version") or 0)
    except (TypeError, ValueError):
        m["state_version"] = 0
    if m["state_version"] > here_ver:
        # Named both ways, with what to do: a stick cannot update
        # itself before a landing, so it is written again from a newer one.
        return {"error": f"the bundle comes from AerieOS {m.get('version') or 'a newer build'}, and a move never lands on an older build: "
                         f"update this install, or write this stick again from {m.get('version') or 'that release'} or newer, then land it"}
    # ...nor a state this build does not read: it would land, and the next
    # start refuse it.
    if m["state_version"] < stateversion.SUPPORTED_FROM:
        made_by = f"AerieOS {m['version']}" if m.get("version") else "an older build"
        return {"error": f"the bundle comes from {made_by}, which nothing updates from, so it cannot land here"}
    # A backup opens under the key its password derives (backup.py); a
    # move under its token's.
    if key is None:
        if m.get("kind") == "backup":
            return {"error": "a backup opens under its password, not a move token"}
        if token_hash(token) != m.get("token_hash"):
            return {"error": "that is not this bundle's move token"}
        key = key_of(token)
    wrong = "the bundle did not open under that " + ("password" if m.get("kind") == "backup" else "token")
    fh = open(path, "rb")
    fh.readline(); fh.readline()
    # A piece at a time; the first opened here, so a wrong token is said as
    # one before anything is unpacked.
    src, mode = _Opener(fh, key), "r|gz"
    try:
        src._next()
    except ValueError:
        fh.close()
        return {"error": wrong}
    # Unpacked inside the state, or where the caller says (`work_root`: on a
    # stick, the projects folder on the machine's disks, never the stick).
    work = Path(tempfile.mkdtemp(prefix=".move-", dir=str(work_root or state_dir)))
    counts = {}
    said = []   # what the landing could not do as asked, said in its result
    try:
        try:
            unpacked = _unpack(src, mode, work, counts)
        except (ValueError, EOFError, tarfile.TarError, zlib.error) as e:
            unpacked = f"the bundle is damaged or cut short ({e}); nothing here was changed"
        if unpacked:
            return {"error": unpacked}
        counts.pop(MANIFEST_MARK, None)
        changed = _manifest_held(path, key, work)
        if changed:
            return {"error": changed}
        # Room where the state goes, before anything is swapped: on a
        # stick the bundle unpacks on the disks, but the state lands on the
        # stick's own partition.
        if work_root and Path(work_root).resolve() != Path(state_dir).resolve():
            need = sum(f.stat().st_size for f in (work / "state").rglob("*") if f.is_file() and not f.is_symlink()) if (work / "state").is_dir() else 0
            try:
                free = shutil.disk_usage(state_dir).free
            except OSError:
                free = need + (64 << 20)
            if need + (64 << 20) > free:
                return {"error": f"the moved state is {need >> 20} MB and {free >> 20} MB is free where it lands, so nothing here was "
                                 "changed: untick the stores kept under the old controller's state, then land it again"}
        stamp = time.strftime("%Y%m%d-%H%M%S")
        aside = state_dir / f".moved-{stamp}"
        # A landing within the same second as one before (a retry after a
        # cut one) takes a name of its own rather than failing on it.
        n = 1
        while aside.exists():
            n += 1
            stamp = f"{time.strftime('%Y%m%d-%H%M%S')}-{n}"
            aside = state_dir / f".moved-{stamp}"
        # The workspace and the secrets first, which do not need the state;
        # the state swapped after, and anything failing from there on puts
        # what was here back: an error copying the workspace after
        # the swap left the new state half restored, the old one aside and
        # not said where.
        if (work / "workspace").is_dir():
            set_aside = []
            try:
                workspace_dir.mkdir(parents=True, exist_ok=True)
                set_aside = _set_aside_clashes(work / "workspace", workspace_dir, stamp, state_dir)
                said += set_aside
                shutil.copytree(str(work / "workspace"), str(workspace_dir), symlinks=True, dirs_exist_ok=True)
            except (OSError, shutil.Error) as e:
                # Said, with what was set aside and where, rather than
                # escaping the landing with those lines lost.
                return {"error": f"the spaces could not be copied into {workspace_dir} ({str(e)[:300]}); the state here was not changed"
                                 + (". Set aside before the copy: " + "; ".join(set_aside) if set_aside else "")}
        if (work / "secrets").is_dir() and secrets_dir:
            try:
                secrets_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
                shutil.copytree(str(work / "secrets"), str(secrets_dir), symlinks=True, dirs_exist_ok=True)
            except (OSError, shutil.Error) as e:
                # A secrets folder that is root's takes nothing the dashboard
                # writes: the root helper places them, each *.env line held
                # to a secret's name and a plain value, since root reads
                # those files at the controller's start. Where it
                # cannot run, the rest lands and the copy is a person's.
                placed = _land_carried(work / "secrets")
                if placed:
                    said += placed
                else:
                    said.append(f"the old controller's secrets were not written into {secrets_dir} ({str(e)[:200]}): "
                                "copy its *.env files and ssh/ there as root, then restart the controller")
        swapped = False
        stayed = []   # what could not be set aside and so is still the state that was here
        # The landing marked while the state is half old and half new, so a
        # power loss midway leaves a word of it for the next start:
        # the bell says what is where and that the same bundle lands again.
        marker = state_dir / LANDING_MARK
        try:
            # The state swapped inside its folder, never by renaming the folder:
            # its parent is root's on an installed machine and a container's
            # /config is a mount point. A mountpoint under it (a stick's
            # logs on a RAM disk) stays where it is, the bundle's merged in.
            aside.mkdir(mode=0o700)
            # From here no other thread's state file lands in this folder:
            # what those threads hold is the state being set
            # aside, and one written into the folder half-way through the
            # swap would be the old controller's record in the new one's
            # state. Refused, never held, until the process restarts on the
            # new state, or until the old one is back below.
            statefile.landing_begins(state_dir)
            # The mark says which step the swap is in and which names never
            # left the folder, so a start that finds it can put back what
            # was here (put_back) without guessing what is whose.
            mark = {"at": int(time.time()), "stamp": stamp, "aside": str(aside), "from": m.get("from", ""), "kind": m.get("kind", ""),
                    "phase": "aside", "stayed": []}
            _mark_landing(state_dir, mark)
            swapped = True
            for p in sorted(state_dir.iterdir()):
                if p.name.startswith(NEVER_PACKED) or p == work:
                    continue
                try:
                    os.rename(p, aside / p.name)
                except OSError:
                    stayed.append(p.name)
            mark.update(phase="in", stayed=list(stayed))
            _mark_landing(state_dir, mark)
            # The old controller's deploy keys, where this home keeps its own
            # in a folder only the root helper writes (every landing
            # carrying one stopped there and went back): the helper keeps them.
            carried_keys = None
            dk_src, dk_dest = work / "state" / "deploy-keys", state_dir / "deploy-keys"
            if dk_src.is_dir() and dk_dest.is_dir() and not os.access(dk_dest, os.W_OK) and place_deploy_keys:
                carried_keys = work / "deploy-keys-carried"
                os.rename(dk_src, carried_keys)
            hooks_aside(work / "state")
            _into(work / "state", state_dir)
            # The stores, where the restored records name them. Only a kind
            # there is lands, and only at a path of its own: a folder the
            # bundle calls a store by any other name is left out, and a
            # record naming a place no store belongs (another folder of the
            # state, the spaces, the system's) is not followed. That store,
            # and one whose path cannot be made on this machine, lands in
            # its own folder under the state, and the record says so for
            # the Storage page.
            named = store_paths() or {}
            for kind_dir in sorted((work / "stores").iterdir()) if (work / "stores").is_dir() else []:
                kind = kind_dir.name
                if kind not in paths.KINDS or kind_dir.is_symlink() or not kind_dir.is_dir():
                    said.append(f"the bundle's {kind} is not a kind of storage, so it was left out")
                    continue
                home = state_dir / paths.KINDS[kind][0]
                dest = Path(named.get(kind) or home)
                if paths.carried_problem(kind, dest, state_dir, workspace_dir):
                    said.append(f"{kind} was kept under the state, since {dest} is no place for it here")
                    _store_here(state_dir, kind)
                    dest = home
                try:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    _into(kind_dir, dest)
                except OSError:
                    _store_here(state_dir, kind)
                    _into(kind_dir, home)
            said += _carry_share_people(aside, state_dir)
            if (work / "install-key").is_file():
                # A key the landing could not take is said in the result
                # and kept on the record, never swallowed.
                why = install_landed_key((work / "install-key").read_bytes(), state_dir)
                if why:
                    said.append(str(why))
            else:
                # ...and one that did not come is said too: what the
                # old install sealed stays locked until it is given.
                said.append("the old install's key did not come with it, so what it sealed (sign-ins, git tokens, deploy keys, "
                            "the home tunnel's token) stays locked until that key is given under Controller settings, Keys")
            if carried_keys is not None:
                said.append(place_deploy_keys(str(carried_keys)))
            # A space whose folder is not here: repositories left
            # unticked with no shared or adopted folder stay behind.
            missing = _spaces_missing(state_dir, workspace_dir)
            if missing:
                said.append(f"{len(missing)} of the moved spaces have no folder here ({', '.join(missing[:6])}{', and more' if len(missing) > 6 else ''}): "
                            "pack the bundle again with the repositories ticked, or name the folder they are in as the spaces folder")
        except (OSError, shutil.Error) as e:
            with contextlib.suppress(OSError):
                marker.unlink()
            if swapped:
                # What stayed where it was through the swap (a mount point,
                # a name whose rename was refused) is this controller's, and
                # is never deleted on the way back.
                _old_state_back(state_dir, aside, "in", stayed, work)
            else:
                with contextlib.suppress(OSError):
                    aside.rmdir()
            statefile.landing_over()
            return {"error": f"the restore stopped ({e}); "
                             + ("the state that was here is back as it was" if swapped else "nothing of the state was changed")}
        # The move's own record, carried with the state: now the new home's,
        # which answers the nodes' knocks and knows where it came from.
        rec_path = state_dir / "move.json"
        try:
            with open(rec_path) as f:
                rec = json.load(f)
        except (OSError, ValueError):
            rec = {}
        backup = m.get("kind") in ("backup", "token-backup")
        # Where it came from: the address the old controller says its page
        # is reached at, else the one that just answered the pull (a
        # controller on a local network names none), so this one can tell it.
        came = "" if backup else m.get("from", "") or str(pulled_from or "").strip().rstrip("/")
        rec.update(restored_at=int(time.time()), used=True, came_from=came,
                   source_bare_metal=bool(m.get("bare_metal")),
                   here_bare_metal=bool(here_bare_metal if here_bare_metal is not None else bare_metal()),
                   nodes=list(m.get("nodes") or []))
        if backup:
            rec["came_from_backup"] = True
        # A backup under a token (no move armed where it came from): its key
        # is the one nodes still there follow by, with the Nodes page's line.
        if m.get("kind") == "token-backup":
            rec.update(key_b64=base64.b64encode(key).decode(), token_hash=m.get("token_hash", ""), made_at=int(m.get("made_at") or 0))
        rec["said"] = list(said)
        for k in ("moved_to", "moved_at", "moved_how", "landed_at", "asked_at", "asked_error", "fetch_nonces", "told_at", "tell_tried_at",
                  "tell_error", "told_how", "told", "here"):
            rec.pop(k, None)
        # The record whole before the mark comes off: a stop between
        # the two left a swapped state with the old controller's record, or
        # an empty one, and no word that the landing had not ended.
        tmp = rec_path.with_name(rec_path.name + ".new")
        with open(tmp, "w") as f:
            json.dump(rec, f)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, rec_path)
        with contextlib.suppress(OSError):
            marker.unlink()
        # A bare-metal home keeps its own node and its stick's plan (above).
        here = carry_here(aside, state_dir, source_bare_metal=rec["source_bare_metal"]) if swapped and rec["here_bare_metal"] else []
        return {"ok": True, "moved_aside": str(aside), "counts": counts, "from": m.get("from", "") or came,
                "nodes": list(m.get("nodes") or []), "kept_here": here, "said": said}
    finally:
        shutil.rmtree(work, ignore_errors=True)
        src.close()


def _spaces_missing(state_dir, workspace_dir):
    """The spaces the moved state has settings for whose folder is not under
    `workspace_dir`, by name."""
    try:
        d = json.loads((Path(state_dir) / "claude-prefs.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    names = sorted((d.get("projects") or {}) if isinstance(d, dict) and isinstance(d.get("projects"), dict) else {})
    ws = Path(workspace_dir) if workspace_dir else None
    if not ws or not ws.is_dir():
        return []
    return [n for n in names if isinstance(n, str) and n and "/" not in n and not (ws / n).is_dir()]


def _into(src, dest):
    """What `src` holds moved into the folder `dest`, made if missing: a name
    there already is merged (a mountpoint stays a mountpoint)."""
    src, dest = Path(src), Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    for p in sorted(src.iterdir()):
        to = dest / p.name
        if to.is_dir() and not to.is_symlink() and p.is_dir() and not p.is_symlink():
            _into(p, to)
        else:
            shutil.move(str(p), str(to))


def _store_here(state_dir, kind):
    """A store's record back to its default, under the state (paths.json)."""
    f = Path(state_dir) / "paths.json"
    with contextlib.suppress(OSError, ValueError):
        d = json.loads(f.read_text())
        if isinstance(d, dict) and d.pop(kind, None) is not None:
            f.write_text(json.dumps(d))


def _unpack(src, mode, work, counts):
    """The bundle's tar unpacked into `work`, counting each top folder's
    files: a file, or a link where the data filter can hold it inside what
    is restored. "" when done."""
    with tarfile.open(fileobj=src, mode=mode) as tar:
        safe_links = hasattr(tarfile, "data_filter")
        for info in tar:
            if info.name.startswith("/") or ".." in Path(info.name).parts:
                continue
            # A link only where the data filter can check it: it refuses
            # one that is absolute or leads out of what is restored.
            if not (info.isfile() or (info.issym() and safe_links)):
                continue
            try:
                tar.extract(info, path=str(work), filter="data") if safe_links else tar.extract(info, path=str(work))
            except tarfile.FilterError:
                continue
            top = Path(info.name).parts[0]
            counts[top] = counts.get(top, 0) + 1
    return ""


def carry_here(aside, state_dir, source_bare_metal=True):
    """What belongs to this machine rather than to the controller that moved
    in, carried from the state set aside into the one put in place
    (a stick that came with a plan and a node of its own,
    then a controller moved onto it): the machine's own node, enrolled at
    its first boot, with its tokens, so its agent is known to the controller
    that moved here; and the stick's prepared configuration (firstboot.json),
    so what it names to adopt is still offered. Nothing the moved state has
    of its own is replaced. The lines said."""
    import sqlite3
    said = []
    old_db, new_db = Path(aside) / _db_name(aside), Path(state_dir) / _db_name(state_dir)
    if old_db.is_file() and new_db.is_file():
        try:
            src, dst = sqlite3.connect(str(old_db)), sqlite3.connect(str(new_db))
            try:
                cols = lambda c, t: [r[1] for r in c.execute(f"PRAGMA table_info({t})")]  # noqa: E731
                ncols = [x for x in cols(src, "nodes") if x in cols(dst, "nodes")]
                scols, dcols = cols(src, "tokens"), cols(dst, "tokens")
                own = [r for r in src.execute(f"SELECT {', '.join(ncols)} FROM nodes WHERE state != 'retired'")
                       if (json.loads(r[ncols.index("config")] or "{}") or {}).get("own")] if "config" in ncols else []
                for r in own:
                    nid = r[ncols.index("id")]
                    if dst.execute("SELECT 1 FROM nodes WHERE id = ?", (nid,)).fetchone():
                        continue
                    # The same machine the state came from (a saved
                    # configuration restored where it was made, or onto a
                    # new stick in the same box): its own record there is
                    # this machine, with its spaces, schedules and shares
                    # keyed to it. The fresh agent takes that record back
                    # (its tokens point there, and the hello names it), and
                    # the shares it served are kept to be served again, where
                    # a second record of the machine never answered.
                    same = _same_machine(dst, r, ncols)
                    if same:
                        for t in src.execute(f"SELECT {', '.join(scols)} FROM tokens WHERE node_id = ? AND kind = 'node'", (nid,)):
                            row = {c: v for c, v in zip(scols, t, strict=True) if c in dcols} | {"node_id": same[0]}
                            dst.execute(f"INSERT OR IGNORE INTO tokens ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
                        # Any other record of this machine (one a restore from
                        # before left beside it) is retired: one row, the one
                        # that answers.
                        for oid in same[3]:
                            dst.execute("UPDATE nodes SET state = 'retired' WHERE id = ?", (oid,))
                        kept = [s for s in (same[1].get("shares") or []) if isinstance(s, dict) and s.get("name")]
                        if kept:
                            write_json_at(Path(state_dir) / RESHARE, {"node": same[0], "shares": kept})
                        said.append(f"this machine's own node ({same[2]}) is the restored one again"
                                    + (f", its {len(kept)} share{'' if len(kept) == 1 else 's'} served again once it answers" if kept else ""))
                        continue
                    # The old home's own machine, where it was bare metal, is
                    # that machine's, not this one: retired here (step 5 of
                    # Moving a controller in docs/install.md).
                    # Only where the old home was bare metal: a container
                    # install has no machine of its own, and a node it
                    # holds is a node of its own to follow, never retired
                    # and its spaces handed to this machine
                    # (a space's container listed here after a move).
                    for oid, ocfg in (dst.execute("SELECT id, config FROM nodes WHERE state != 'retired'").fetchall() if source_bare_metal else []):
                        if (json.loads(ocfg or "{}") or {}).get("own"):
                            dst.execute("UPDATE nodes SET state = 'retired' WHERE id = ?", (oid,))
                            said += _own_node_handed_on(state_dir, oid, nid)
                    dst.execute(f"INSERT INTO nodes ({', '.join(ncols)}) VALUES ({', '.join('?' * len(ncols))})", r)
                    for t in src.execute(f"SELECT {', '.join(scols)} FROM tokens WHERE node_id = ? AND kind = 'node'", (nid,)):
                        row = {c: v for c, v in zip(scols, t, strict=True) if c in dcols}
                        dst.execute(f"INSERT OR IGNORE INTO tokens ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
                    said.append(f"this machine's own node ({r[ncols.index('name')]}) is the moved controller's too")
                dst.commit()
            finally:
                src.close()
                dst.close()
        except (sqlite3.Error, ValueError) as e:
            said.append(f"this machine's own node was not carried over ({e}): enroll it again from the Nodes page")
    fb_old, fb_new = Path(aside) / "firstboot.json", Path(state_dir) / "firstboot.json"
    if fb_old.is_file() and not fb_new.exists():
        shutil.copyfile(str(fb_old), str(fb_new))
        said.append("the stick's plan (its disks, shares, containers and VMs) is still offered on the Nodes page")
    return said


# The shares a restored own machine served, kept for its next hello to serve
# again (nodes.reshare_due): {node, shares: [the share records as it reported them]}.
RESHARE = "reshare.json"


def _same_machine(dst, r, ncols):
    """The restored own node that is this very machine (the same fingerprint
    of /etc/machine-id its census reports), as (id, its report, its name, the
    ids of any other record of the same machine), or None: a fresh own node
    with no fingerprint is never matched. The one with shares is taken where
    there are two."""
    if "reported" not in ncols:
        return None
    try:
        mine = (json.loads(r[ncols.index("reported")] or "{}") or {}).get("machine") or ""
    except ValueError:
        return None
    if not mine:
        return None
    hits = []
    for oid, ocfg, orep, oname in dst.execute("SELECT id, config, reported, name FROM nodes WHERE state != 'retired'").fetchall():
        try:
            cfg, rep = json.loads(ocfg or "{}") or {}, json.loads(orep or "{}") or {}
        except ValueError:
            continue
        if cfg.get("own") and rep.get("machine") == mine:
            hits.append((oid, rep, oname))
    if not hits:
        return None
    hits.sort(key=lambda h: not h[1].get("shares"))
    return (*hits[0], [h[0] for h in hits[1:]])


def write_json_at(path, doc):
    tmp = Path(str(path) + ".new")
    tmp.write_text(json.dumps(doc), encoding="utf-8")
    os.replace(tmp, path)


def _own_node_handed_on(state_dir, old, new):
    """The moved controller's own machine is retired for this one's: the
    projects that ran there run here now, their folder having come with the
    controller, and it is not a node to wait for. The lines said."""
    said = []
    f = Path(state_dir) / "claude-prefs.json"
    try:
        d = json.loads(f.read_text())
        moved = 0
        for p in (d.get("projects") or {}).values():
            if not isinstance(p, dict):
                continue
            was = (p.get("node"), list(p.get("nodes") or []))
            if p.get("node") == old:
                p["node"] = new
            if old in (p.get("nodes") or []):
                p["nodes"] = list(dict.fromkeys(new if x == old else x for x in p["nodes"]))
            moved += was != (p.get("node"), list(p.get("nodes") or []))
        if moved:
            tmp = f.with_name(f.name + ".new")
            tmp.write_text(json.dumps(d))
            os.replace(tmp, f)
            said.append(f"{moved} space{'' if moved == 1 else 's'} that ran on the old controller's machine run on this one now")
    except (OSError, ValueError):
        pass
    f = Path(state_dir) / "move.json"
    try:
        d = json.loads(f.read_text())
        if old in (d.get("nodes") or []):
            d["nodes"] = [x for x in d["nodes"] if x != old]
            tmp = f.with_name(f.name + ".new")
            tmp.write_text(json.dumps(d))
            os.replace(tmp, f)
    except (OSError, ValueError):
        pass
    return said


def restored():
    """Whether this state arrived by a move, and from where: for the first
    run's page and the Nodes page's "checking back in"."""
    d = _load()
    return {"restored_at": int(d.get("restored_at") or 0), "from": d.get("came_from", "") or ("a backup" if d.get("came_from_backup") else ""),
            "source_bare_metal": bool(d.get("source_bare_metal")), "told_at": int(d.get("told_at") or 0),
            "told_how": d.get("told_how", ""), "tell_error": d.get("tell_error", "")} if d.get("restored_at") else {}
