"""A space's Discord server is no longer something AerieOS connects.

What an install kept for it is taken off: discord.json (each connected
space's bot token, sealed, its server and its last plans), the Manage
Discord dial on each space's record and on a repository's overrides, and
the Connected services ledger's rows for it. The layout file a repository
carries (.aerie/discord.yml, or deploy/discord.yml) is the person's and
stays in their tree.

Where a space had a server connected, every administrator is told once,
on the Notifications page, which spaces they were, and that the bot's
token still works at Discord until it is reset there.

Idempotent: a second run finds nothing of it. Never edited once shipped
(stateversion.py).
"""
import json
import re
import time
from pathlib import Path


def _read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(path, doc):
    tmp = Path(path).with_name(Path(path).name + ".new")
    tmp.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    tmp.replace(path)


def run(ctx):
    state = Path(ctx["state"])
    # The connections and their tokens.
    servers = state / "discord.json"
    had = _read(servers)
    spaces = sorted(str(k) for k in had) if isinstance(had, dict) else []
    if servers.exists():
        servers.unlink()
    # The dial, on a space's record and in a repository's overrides.
    path = state / "claude-prefs.json"
    doc = _read(path)
    recs = doc.get("projects") if isinstance(doc, dict) else None
    if isinstance(recs, dict):
        changed = False
        for rec in recs.values():
            if not isinstance(rec, dict):
                continue
            if "discord" in rec:
                rec.pop("discord", None)
                changed = True
            if isinstance(rec.get("overrides"), list) and "discord" in rec["overrides"]:
                rec["overrides"] = [o for o in rec["overrides"] if o != "discord"]
                changed = True
        if changed:
            _write(path, doc)
    # The Connected services ledger's rows.
    ledger = state / "connections.json"
    rows = _read(ledger)
    if isinstance(rows, dict) and any(str(k).startswith("discord:") for k in rows):
        _write(ledger, {k: v for k, v in rows.items() if not str(k).startswith("discord:")})
    if not spaces:
        return
    shown = (_read(state / "projects.json") or {}).get("projects") or {}
    names = [str(((shown.get(k) or {}) if isinstance(shown, dict) else {}).get("name") or k) for k in spaces]
    text = ("Discord: AerieOS no longer connects a space's Discord server. Taken off: the connection of "
            + ", ".join(names) + ", with its bot's token. The layout file in each repository stays. "
            "The token still works at Discord until it is reset in Discord's developer portal.")[:600]
    users = ((_read(state / "users.json") or {}).get("users") or {})
    for u in users.values() if isinstance(users, dict) else []:
        uid = str((u or {}).get("uid") or "")
        if (u or {}).get("role") not in ("owner", "admin") or not re.fullmatch(r"u_[0-9a-f]{8}", uid):
            continue
        f = state / "notices" / f"{uid}.json"
        rows = _read(f)
        rows = rows if isinstance(rows, list) else []
        row = {"id": f"n{time.time_ns():x}0", "at": int(time.time()), "kind": "said", "level": "info", "text": text}
        f.parent.mkdir(parents=True, exist_ok=True)
        _write(f, [row] + rows[:299])
