#!/usr/bin/env python3
"""A person's devices: an app a person signed in with on a
machine of their own (the phone app), each holding a token of its own that acts as that person for the
app's calls and nothing else.

A device token is `bbd_` and a secret, kept as its sha256 in the store's
devices table, as a node's is. It is minted by the app's sign-in, which
checks the person's password once and never keeps it, and it is accepted
only on the device routes (/api/v1/device/*), which the server answers apart
from the dashboard's, so a device token can never read a page or start a
session. It is revoked from the Devices list, one at a time, and dies with
the account; changing the password leaves it, since the app never had it.

The account is found by its uid on every call, so a rename keeps a person's
devices and a removed account takes them with it. When the app last called
is written at most once a minute: what the Devices list shows, not a log.
"""
import hashlib
import secrets
import time

import db
from db import _exec, _rows, mint

PREFIX = "bbd_"
KINDS = ("pc", "phone")
SEEN_EVERY = 60                 # seconds between writes of a device's last call
NAME_MAX = 60

USERS = None                    # () -> users.load(): who an account is, by uid
WAIT_MAX = 25                   # seconds a device's long poll is held
# The door's compatibility window, as the agent's:
# an app says which door it speaks in X-BB-Door (none is 1) and which app and
# release it is in X-BB-App ("app/0.3.1"), and one from before DOOR_MIN
# is refused with the way to update rather than half working. The controller
# says its own DOOR and DOOR_MIN in its whoami answer, so an app newer
# than its controller says so too. DOOR moves with a change an older
# app would misread; DOOR_MIN with the removal of what it superseded, never
# before the release after the apps were changed (apps/android/api-surface.json
# pins what the phone app reads).
DOOR = 1
DOOR_MIN = 1


def door_refused(said, app=""):
    """Why an app speaking door `said` is refused, or "". `app` is its
    X-BB-App, named in the refusal when it said one."""
    try:
        n = int(said or 1)
    except (TypeError, ValueError):
        n = 0
    if n >= DOOR_MIN:
        return ""
    who = " ".join(str(app or "").split())[:60] or "this app"
    return (f"{who} speaks the controller's door {n} and the controller needs {DOOR_MIN} or newer: "
            "update the app from the Library, or let it update itself")


def configure(*, users):
    global USERS
    USERS = users


def _hash(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


def _account(uid):
    """The account whose minted id this is, with its name, or None."""
    for name, rec in ((USERS() if USERS else {}).get("users") or {}).items():
        if isinstance(rec, dict) and rec.get("uid") == uid:
            return {**rec, "name": name}
    return None


def _cut(account, d):
    """Whether this device's sign-in ended with its account's password: a
    phone's token is the whole person, as a browser's cookie is, so one
    made before the password last changed is signed out with the browsers.
    The second matters: a device signed in again in the same
    second as the change is the new password's."""
    return d["kind"] == "phone" and int(d["created"] or 0) < int((account or {}).get("password_at") or 0)


def mint_for(account, name, kind):
    """A new device for this account: (its row, the token to hand the app
    once). The name is what the app says it is (the machine's), cut to
    fit; the kind one of KINDS."""
    uid = (account or {}).get("uid") or ""
    if not uid:
        return None, {"error": "only an account signs in a device"}
    if kind not in KINDS:
        return None, {"error": f"a device is one of {', '.join(KINDS)}"}
    name = " ".join(str(name or "").split())[:NAME_MAX] or "a device"
    secret = secrets.token_urlsafe(32)
    did, now = mint("d"), int(time.time())
    _exec("INSERT INTO devices (id, uid, name, kind, secret_hash, created, seen, revoked) "
          "VALUES (?, ?, ?, ?, ?, ?, ?, 0)", (did, uid, name, kind, _hash(secret), now, now))
    db.audit(f"user:{account.get('name', '')}", "device-signin", did, {"name": name, "kind": kind})
    return {"id": did, "name": name, "kind": kind, "created": now, "seen": now}, {"token": PREFIX + secret}


def authenticate(bearer):
    """A device token to its device and account, or the reason it is not
    one. Fail-closed as a node's is: unknown and revoked read the same."""
    bearer = (bearer or "").strip()
    if not bearer.startswith(PREFIX):
        return {"error": "not a device token"}
    rows = _rows("SELECT * FROM devices WHERE secret_hash = ?", (_hash(bearer[len(PREFIX):]),))
    if not rows or rows[0]["revoked"]:
        return {"error": "this device is signed out: sign in again"}
    d = rows[0]
    account = _account(d["uid"])
    if not account or _cut(account, d):
        return {"error": "this device is signed out: sign in again"}
    now = int(time.time())
    if not d["seen"] or now - d["seen"] >= SEEN_EVERY:
        _exec("UPDATE devices SET seen = ? WHERE id = ?", (now, d["id"]))
    return {"device": d["id"], "name": d["name"], "kind": d["kind"], "account": account}


def listed(account):
    """This account's devices, newest call first, never their secrets."""
    uid = (account or {}).get("uid") or ""
    if not uid:
        return []
    rows = _rows("SELECT id, name, kind, created, seen FROM devices WHERE uid = ? AND revoked = 0 "
                 "ORDER BY COALESCE(seen, created) DESC", (uid,))
    return [dict(r) for r in rows if not _cut(account, r)]


def revoke(account, did, by=""):
    """Sign one of this account's devices out. Another account's id is not
    found, the same as one that does not exist. `by` is an administrator
    doing it for them (a lost laptop cut off without its
    owner), the audit's principal in place of the account's own."""
    uid = (account or {}).get("uid") or ""
    rows = _rows("SELECT id, name FROM devices WHERE id = ? AND uid = ? AND revoked = 0", (str(did or ""), uid))
    if not uid or not rows:
        return {"error": "no such device"}
    _exec("UPDATE devices SET revoked = 1 WHERE id = ?", (rows[0]["id"],))
    db.audit(f"user:{by or account.get('name', '')}", "device-signout", rows[0]["id"],
             {"name": rows[0]["name"], "of": account.get("name", "")})
    return {"ok": True}


# ---- the device's door: what its app may ask (/api/v1/device/VERB) ---------------
# The server reads the token and the HTTP; each verb here answers
# (payload, status).

def verb(name, auth, req):
    """A JSON verb: whoami and signout, and the refusals an older release's
    PC lending still asks (pc-work, pc-result)."""
    if auth.get("error"):
        return {"error": auth["error"]}, 401
    # A PC is not lent to a space. A companion release that lent one still
    # holds this long poll and posts results: the poll is held as long as it
    # asks and hands it no work, so it does not spin, and a result is refused.
    if name == "pc-work":
        try:
            time.sleep(max(0.0, min(float(req.get("wait") or 0), WAIT_MAX)))
        except (TypeError, ValueError):
            pass
        return {"work": []}, 200
    if name == "pc-result":
        return {"error": "lending a PC to a space is not part of this release"}, 400
    if name == "signout":
        # A device ends its own sign-in, as Profile's Sign out ends it for
        # its person: the token opens nothing after.
        return revoke(auth["account"], auth["device"]), 200
    if name == "whoami":
        return {"device": auth["device"], "name": auth["name"], "kind": auth["kind"],
                "account": auth["account"]["name"], "door": DOOR, "door_min": DOOR_MIN}, 200
    return {"error": f"no such verb: {name}"}, 404
