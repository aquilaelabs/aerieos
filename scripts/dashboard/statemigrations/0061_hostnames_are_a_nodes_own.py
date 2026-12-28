"""State 60 to 61: nginx's hostnames are each node's own.

The names a route can be given were one list for the whole install
(nginx-hostnames.json), so a node's nginx page listed the names added for
another node's. A hostname is a node's own, as its routes and certificates
are: each node's record in nginx.json keeps its list under `hosts`.

Each kept name goes to the nodes that route it. A name no route uses goes
to every node whose nginx holds a route or a certificate, and to every
node with an nginx record where none holds either. A name a node routes is
on its list whether it was on the old one or not. With no nginx record at
all there is no page the names were for, and they go with the file.

The file is taken away once its names are placed. Idempotent: with no
file there is nothing to move. Never edited once shipped
(stateversion.py).
"""
import json
import os
from pathlib import Path


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(path, d):
    tmp = path.with_name(path.name + ".new")
    tmp.write_text(json.dumps(d, indent=2), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def run(ctx):
    state = Path(ctx["state"])
    old = state / "nginx-hostnames.json"
    if not old.exists():
        return
    kept = _read(old)
    kept = [str(h) for h in kept if isinstance(h, str) and h] if isinstance(kept, list) else []
    recs = _read(state / "nginx.json")
    recs = recs if isinstance(recs, dict) else {}
    nodes = [nid for nid, rec in recs.items() if isinstance(rec, dict)]
    if nodes:
        routed = {nid: {str(r.get("host")) for r in (recs[nid].get("routes") or [])
                        if isinstance(r, dict) and r.get("host") and r.get("host") != "*"} for nid in nodes}
        working = [nid for nid in nodes if recs[nid].get("routes") or
                   any((c or {}).get("set") for c in (recs[nid].get("certs") or {}).values() if isinstance(c, dict))]
        for nid in nodes:
            mine = set(routed[nid])
            for h in kept:
                if any(h in routed[n] for n in nodes):
                    continue                      # routed somewhere: those nodes have it
                if nid in (working or nodes):
                    mine.add(h)
            have = [str(h) for h in (recs[nid].get("hosts") or []) if isinstance(h, str)]
            if mine - set(have):
                recs[nid]["hosts"] = sorted(set(have) | mine)
        _write(state / "nginx.json", recs)
    old.unlink()
