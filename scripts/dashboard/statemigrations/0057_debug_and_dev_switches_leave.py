"""State 56 to 57: no debug mode and no dev features switch.

An install offers what has been proven and nothing else, and no session
reads the controller's diagnostics or a machine's log: a person downloads
them (Controller settings, Download diagnostics) and `aerie diag read FILE`
reads the file. So what an install kept for the two switches is taken away:
the switches themselves, the token for unpublished builds and the test
catalog's key in settings.json, the Connected services ledger's row for that
token, and each space's grants of the diagnostics and of the nodes whose
machine logs its sessions read.

What went is said once on the Notifications page, to every administrator,
and only where something was set.

The names are written out here, as they stand at this state, and never read
from settings.py or prefs.py, which move on. Idempotent: a second run finds
nothing to take. Never edited once shipped (stateversion.py).
"""
import json
import re
import time
from pathlib import Path

SWITCHES = ("debug_mode", "offer_unvetted")
KEPT_FOR_THEM = ("release_token", "catalog_test_key")
LEDGER_ROW = "setting:release_token"
GRANTS = ("diag", "log_from")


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
    went = []
    path = state / "settings.json"
    doc = _read(path)
    if isinstance(doc, dict) and any(k in doc for k in SWITCHES + KEPT_FOR_THEM):
        if doc.get("offer_unvetted") is True:
            went.append("Offer dev features is gone, and what it offered with it: only what has been proven is listed")
        if str(doc.get("release_token") or "").strip():
            went.append("the token for unpublished builds is no longer kept")
        if str(doc.get("catalog_test_key") or "").strip():
            went.append("the test catalog's key is no longer kept, and the Library reads the maintainers' catalog alone")
        for k in SWITCHES + KEPT_FOR_THEM:
            doc.pop(k, None)
        _write(path, doc, mode=0o600)
    path = state / "connections.json"
    doc = _read(path)
    if isinstance(doc, dict) and LEDGER_ROW in doc:
        doc.pop(LEDGER_ROW, None)
        _write(path, doc)
    path = state / "claude-prefs.json"
    doc = _read(path)
    spaces = doc.get("projects") if isinstance(doc, dict) else None
    granted, changed = 0, False
    if isinstance(spaces, dict):
        for rec in spaces.values():
            if isinstance(rec, dict) and any(k in rec for k in GRANTS):
                granted += 1 if (rec.get("diag") is True or rec.get("log_from")) else 0
                for k in GRANTS:
                    rec.pop(k, None)
                changed = True
        if changed:
            _write(path, doc, mode=path.stat().st_mode & 0o777)
    if granted:
        went.append(f"{granted} space{'' if granted == 1 else 's'} had been granted the controller's diagnostics or a "
                    "machine's logs for their sessions: no session reads those now. Download diagnostics under "
                    "Controller settings writes the file a session reads with aerie diag read FILE")
    if not went:
        return
    users = ((_read(state / "users.json") or {}).get("users") or {})
    for u in users.values() if isinstance(users, dict) else []:
        if (u or {}).get("role") in ("owner", "admin"):
            _say(state, str((u or {}).get("uid") or ""), "Debug mode and the dev features switch are gone. " + "; ".join(went) + ".")
