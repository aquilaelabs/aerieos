"""State 49 to 50: a container is no longer published through Tailscale
Funnel, so one whose route was Funnel is reached on its node's address.

The route on its record goes to lan on the same port, which is what the
Containers page then shows and offers. Nothing here reaches the node: its
funnel is Tailscale's own and stays up until `tailscale funnel --https=443
off` is run there, so every administrator is told once, on the
Notifications page, which containers were published through it.

Idempotent: a second run finds no route of that mode. Never edited once
shipped (stateversion.py).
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
    path = state / "devapps.json"
    doc = _read(path)
    if not isinstance(doc, dict):
        return
    went = []
    for project, insts in doc.items():
        if not isinstance(insts, dict):
            continue
        for instance, rec in insts.items():
            route = rec.get("route") if isinstance(rec, dict) else None
            if isinstance(route, dict) and route.get("mode") == "funnel":
                route["mode"] = "lan"
                went.append(str(project) if instance == "main" else f"{project} ({instance})")
    if not went:
        return
    _write(path, doc)
    text = ("Tailscale Funnel is no longer how AerieOS publishes a container: these were published through it and "
            "are reached on their node's address now: " + ", ".join(went) + ". Each node keeps its funnel up until "
            "tailscale funnel --https=443 off is run on it.")[:600]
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
