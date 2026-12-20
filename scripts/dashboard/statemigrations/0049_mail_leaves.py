"""State 48 to 49: AerieOS sends no mail.

The bell reaches a person through a webhook and its presets (ntfy, Gotify,
Pushover, Telegram, Discord, Slack); the mail server under Controller
settings and the email destination on Profile are gone. So what an install
kept for them is taken away: the mail server's settings in settings.json,
its password sealed beside them, the Connected services ledger's row for
that password, and each person's email destinations with what was sent to
them.

What went is said once on the Notifications page: to each person who had an
email destination, that it is gone and the other ways are on their Profile;
and to every administrator, where a mail server was set, that it is no
longer kept.

The names are written out here, as they stand at this state, and never read
from settings.py or reach.py, which move on. Idempotent: a second run finds
nothing to take. Never edited once shipped (stateversion.py).
"""
import json
import re
import time
from pathlib import Path

MAIL_KEYS = ("smtp_host", "smtp_port", "smtp_security", "smtp_user", "smtp_password", "smtp_from")
LEDGER_ROW = "setting:smtp_password"


def _read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(path, doc, mode=None):
    tmp = Path(path).with_name(Path(path).name + ".new")
    tmp.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    if mode is not None:
        tmp.chmod(mode)
    tmp.replace(path)


def _say(state, uid, text):
    if not re.fullmatch(r"u_[0-9a-f]{8}", uid):
        return
    f = state / "notices" / f"{uid}.json"
    rows = _read(f)
    rows = rows if isinstance(rows, list) else []
    row = {"id": f"n{time.time_ns():x}0", "at": int(time.time()), "kind": "said", "level": "info", "text": text[:600]}
    f.parent.mkdir(parents=True, exist_ok=True)
    _write(f, [row] + rows[:299])


def run(ctx):
    state = Path(ctx["state"])
    had_server = False
    path = state / "settings.json"
    doc = _read(path)
    if isinstance(doc, dict) and any(k in doc for k in MAIL_KEYS):
        had_server = bool(str(doc.get("smtp_host") or "").strip())
        for k in MAIL_KEYS:
            doc.pop(k, None)
        _write(path, doc, mode=0o600)
    path = state / "connections.json"
    doc = _read(path)
    if isinstance(doc, dict) and LEDGER_ROW in doc:
        doc.pop(LEDGER_ROW, None)
        _write(path, doc)
    path = state / "reach.json"
    doc = _read(path)
    lost = []
    if isinstance(doc, dict):
        changed = False
        for uid, mine in doc.items():
            if not isinstance(mine, dict) or not isinstance(mine.get("dest"), list):
                continue
            gone = [d for d in mine["dest"] if isinstance(d, dict) and d.get("kind") == "email"]
            if not gone:
                continue
            mine["dest"] = [d for d in mine["dest"] if d not in gone]
            sent = mine.get("sent") if isinstance(mine.get("sent"), dict) else {}
            for d in gone:
                sent.pop(str(d.get("id") or ""), None)
            changed = True
            lost.append(str(uid))
        if changed:
            _write(path, doc, mode=0o600)
    for uid in lost:
        _say(state, uid, "The bell no longer reaches you by email: AerieOS sends no mail. "
                         "A webhook, ntfy, Gotify, Pushover, Telegram, Discord or Slack can take its place, "
                         "on your Profile under Where the bell reaches you.")
    if had_server:
        users = ((_read(state / "users.json") or {}).get("users") or {})
        for u in users.values() if isinstance(users, dict) else []:
            if (u or {}).get("role") in ("owner", "admin"):
                _say(state, str((u or {}).get("uid") or ""),
                     "Controller settings no longer has Mail: AerieOS sends no mail, so the mail server "
                     "that was set, and its password, are no longer kept.")
