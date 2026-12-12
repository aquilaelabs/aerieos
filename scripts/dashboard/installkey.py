"""The install key, made by the install and changed from the page.

With INSTALL_KEY not set, the boot makes a key in a folder only the
controller's account reads (lib/boot.sh install_key_made): the secrets
folder's install-key/ when root may write there, else .install-key beside
the state, which the page warns of since a copy of /config then carries it.
This module reads and writes that folder (AERIE_INSTALL_KEY_DIR):

  key           today's key, 64 hex characters
  key-previous  the one before it, while anything is still sealed under it
  about.json    when it was made and changed, and the fingerprint of the
                one a person said they saved; nothing in it opens anything

A change seals everything kept under the install key again under the new
one at once (the passes handed to configure); the previous goes when every
pass has run clean with both keys and no node holds a sign-in sealed under
it any more, and until then the key is not changed again: a second change
would put today's key in the previous one's place, and what is still
sealed under that one would open for nothing. A key set in the environment
is the environment's: shown, never changed here.
"""
import sys
import contextlib
import hashlib
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

sys.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))  # the product's names
import product
import signing

_lock = threading.Lock()
# Set by configure(): the passes that seal again what is kept under the
# install key, each (again=True) -> how many; and () -> how many sign-ins on
# the nodes are still sealed under a key before today's (tokenkeys).
reseal = ()
on_nodes_previous = None
# A file in the state that asks the next start for one round of every pass
# under today's key, written by a migration whose change needs everything
# sealed again (a new seal format) and gone once the round is clean.
again_file = None


def configure(*, passes, nodes_previous, again=None):
    globals().update(reseal=tuple(passes), on_nodes_previous=nodes_previous,
                     again_file=Path(again) if again else None)


def _dir():
    d = os.environ.get("AERIE_INSTALL_KEY_DIR") or ""
    return Path(d) if d else None


def where():
    """"env", "secrets", "state", or "" when the install has no key."""
    w = os.environ.get("AERIE_INSTALL_KEY_IN") or ""
    if w == "env" or (w in ("secrets", "state") and _dir()):
        return w if signing.MASTER is not None else ""
    return ""


def fingerprint(key):
    """Eight hex characters in two groups that name a key and open nothing."""
    h = hashlib.sha256(f"{product.ORIGIN} install key fingerprint\0".encode() + key).hexdigest()[:8]
    return f"{h[:4]} {h[4:]}"


def _about():
    d = _dir()
    try:
        a = json.loads((d / "about.json").read_text()) if d else {}
    except (OSError, ValueError):
        a = {}
    return a if isinstance(a, dict) else {}


def _write(path, data, mode=0o600):
    tmp = path.with_name(path.name + ".new")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def _save_about(a):
    _write(_dir() / "about.json", json.dumps(a).encode())


def _drop_previous():
    """The key before today's gone once nothing on the nodes is sealed
    under it, and whether it is gone. For a caller whose round of every
    pass has just run clean (_round): the passes are what say nothing here
    is sealed under it."""
    d = _dir()
    if not d or signing.PREVIOUS is None or where() == "env":
        return False
    if on_nodes_previous and on_nodes_previous():
        return False
    with contextlib.suppress(OSError):
        (d / "key-previous").unlink()
    if (d / "key-previous").exists():
        return False
    signing.load_master()
    return True


def _round():
    """Every pass run again with today's key and the one before:
    (how many were sealed again, the passes that failed). A pass leaves
    what it cannot open as it is; one that raises has something still
    under the key before."""
    moved, failed = 0, []
    for p in reseal:
        try:
            moved += p(again=True) or 0
        except Exception:                                   # noqa: BLE001 (said, and run again at the next start)
            failed.append(p)
    return moved, failed


def status():
    """What the page shows of the install key: nothing that opens anything."""
    w = where()
    out: dict = {"where": w, "folder": str(_dir() or "") if w in ("secrets", "state") or (w == "env" and _dir()) else ""}
    if not w:
        return out
    a = _about()
    fp = fingerprint(signing.MASTER)
    if w == "env":
        # Copied into the key folder at start (lib/boot.sh install_key_adopt):
        # "yes" means INSTALL_KEY can be taken out and nothing changes.
        out["adopted"] = os.environ.get("AERIE_INSTALL_KEY_ADOPTED") or "no"
    out.update(fingerprint=fp, changeable=w != "env", made=a.get("made", 0), changed=a.get("changed", 0),
               saved=a.get("saved") == fp, previous=signing.PREVIOUS is not None, left=list(a.get("left") or []),
               previous_on_nodes=int(on_nodes_previous() if on_nodes_previous and signing.PREVIOUS else 0))
    return out


def reveal():
    """Today's key, to save, for an administrator: the page shows it only
    when asked and says to keep it apart from /config."""
    if where() not in ("secrets", "state"):
        return {"error": "this install's key is set in its environment, which is where it is kept"}, 409
    return {"key": signing.MASTER.decode(), "fingerprint": fingerprint(signing.MASTER)}, 200


def saved(fp):
    """A person says they saved the key with this fingerprint."""
    if where() not in ("secrets", "state"):
        return {"error": "nothing to save: the key is set in the environment"}, 409
    if fp != fingerprint(signing.MASTER):
        return {"error": "that is not today's key: show it again and save that one"}, 409
    with _lock:
        a = _about()
        a["saved"] = fp
        _save_about(a)
    return {"ok": True}, 200


KEY_RE = re.compile(r"[0-9A-Za-z+/=_.-]{32,256}")


def change(new=""):
    """A new install key, made or pasted, and everything kept under the one
    before sealed again under it at once; the one before is kept while
    nodes still hold sign-ins sealed under it."""
    w = where()
    if w == "env":
        return {"error": "this install's key is set in its environment (INSTALL_KEY): change it there and restart"}, 409
    if w not in ("secrets", "state"):
        return {"error": "this install has no key folder: it is made at start when INSTALL_KEY is not set"}, 409
    new = (new or "").strip()
    if new and not KEY_RE.fullmatch(new):
        return {"error": "a key is 32 to 256 letters, digits or + / = _ . - with no spaces"}, 400
    with _lock:
        key = (new or secrets.token_hex(32)).encode()
        if key == signing.MASTER:
            return {"error": "that is today's key"}, 400
        if signing.PREVIOUS is not None:
            # The key before is still kept: the change that left it is
            # finished first, every pass run again with both keys, and it
            # goes only when all of them ran clean. Written over while a
            # pass had something under it, that was locked for good.
            unfinished = ({"error": "the last change of this key is not finished: what it left is sealed again at the next start, "
                                    "and the key can be changed after that"}, 409)
            if _round()[1]:
                return unfinished
            if not _drop_previous():
                n = on_nodes_previous() if on_nodes_previous else 0
                if not n:
                    return unfinished
                return {"error": f"the key before this one still opens {n} sign-in{'' if n == 1 else 's'} on the nodes: "
                                 "each opens, and moves to today's key, when its person next opens a terminal there"}, 409
        d = _dir()
        _write(d / "key-previous", signing.MASTER)
        _write(d / "key", key)
        signing.load_master()
        # A pass that fails is run again at the next start (settle), the
        # key before kept for it; the rest go on, and the page says which.
        moved, failed = _round()
        left = len(failed)
        a = _about()
        a.pop("saved", None)
        a["left"] = [getattr(p, "__module__", "") or getattr(p, "__name__", "") for p in failed]
        a["changed"] = int(time.time())
        a.setdefault("made", a["changed"])
        _save_about(a)
        # The key before is kept until the next start has run every pass
        # again with both keys (settle): dropped here, anything a pass
        # skipped (a keystore it could not write a moment ago) was left
        # under a key that was gone for good.
    return {"ok": True, "fingerprint": fingerprint(key), "resealed": moved,
            **({"note": f"{left} of the stores could not be sealed again now; the key before is kept, "
                        "and they are sealed again at the next start"} if left else {})}, 200


def landed(key, state_dir=None):
    """The install key a move carried, in place of the one this install made
    for itself, with that one kept as the one before, and loaded now:
    what the moved state sealed opens under it. A key set in the environment
    is the environment's, and a move does not change it."""
    key = bytes(key).strip()
    if len(key) < 16:
        return "the carried install key is too short to be one: not taken"
    if not os.environ.get("AERIE_INSTALL_KEY_DIR"):
        # Said, not swallowed: the landing reported ok and the
        # moved state's sealed settings and sign-ins answered Locked.
        return ("this install's key is set in its environment (INSTALL_KEY), so the carried key was not taken: "
                "set INSTALL_KEY to the old install's, or its sealed settings and sign-ins stay locked")
    d = _dir()
    # A folder this account may not write (root's secrets on a machine of
    # its own) is said too: raised, it undid the whole landing for a key
    # Controller, Keys takes afterwards.
    try:
        d.mkdir(parents=True, exist_ok=True, mode=0o700)
        was = (d / "key").read_bytes().strip() if (d / "key").is_file() else b""
        if was and was != key:
            _write(d / "key-previous", was)
        _write(d / "key", key)
    except OSError as e:
        return (f"the carried install key could not be written in {d} ({e.strerror or e}), so it was not taken: "
                "give the old install's key under Controller, Keys, or its sealed settings and sign-ins stay locked")
    with contextlib.suppress(Exception):
        signing.MASTER = key
        signing.PREVIOUS = was if was and was != key else None


def settle(asked_only=False):
    """At start, while the key before today's is kept, or a migration asked
    for it (again_file): every pass run again under today's key, then the
    one before let go once nothing on the nodes is sealed under it, and the
    ask dropped. A pass leaves what it cannot open as it is. `asked_only`,
    after the migrations: only for an ask one of them just wrote. Returns
    how many were sealed again."""
    asked = bool(again_file and again_file.exists())
    if not asked and (asked_only or signing.PREVIOUS is None):
        return 0
    with _lock:
        moved, failed = _round()
        clean = not failed
        if clean and signing.PREVIOUS is not None:
            _drop_previous()
            a = _about()
            if a.pop("left", None) is not None:
                _save_about(a)
        if clean and asked:
            with contextlib.suppress(OSError):
                again_file.unlink()
    return moved


def note_made():
    """At start: the day a key the install made was first seen, so the page
    can say it was made, and has not been saved yet."""
    if where() not in ("secrets", "state"):
        return
    with _lock:
        a = _about()
        if not a.get("made"):
            a["made"] = int(time.time())
            with contextlib.suppress(OSError):
                _save_about(a)
