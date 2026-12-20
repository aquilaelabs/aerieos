"""State 48 to 49: a phone or a PC is no longer lent to a space.

A phone connected on a node was lent to one space for a while, its sessions
driving that space's app on it without asking, and a person's Windows PC
was lent by its companion under the space's Agents may: Use a lent PC.
Neither is offered now: a session asks a phone's owner for each command
(aerie phone run), and a PC lends nothing.

So each phone's lease is taken off its record in phone.json, and the Use a
lent PC dial off every record in claude-prefs.json, its overrides list
included. Nothing else on either record moves: who connected a phone, the
phones a node remembers and every other dial stay as they were.

The names are written out here and never read from phone.py or prefs.py,
which move on. Idempotent: a second run finds nothing to take off. Never
edited once shipped (stateversion.py).
"""
import json
from pathlib import Path

DIAL = "pc"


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
    phone = _read(state / "phone.json")
    nodes = phone.get("nodes") if isinstance(phone, dict) else None
    if isinstance(nodes, dict):
        took = False
        for rec in nodes.values():
            if isinstance(rec, dict) and "lease" in rec:
                del rec["lease"]
                took = True
        if took:
            _write(state / "phone.json", phone)
    prefs = _read(state / "claude-prefs.json")
    recs = prefs.get("projects") if isinstance(prefs, dict) else None
    if isinstance(recs, dict):
        took = False
        for rec in recs.values():
            if not isinstance(rec, dict):
                continue
            if DIAL in rec:
                del rec[DIAL]
                took = True
            if isinstance(rec.get("overrides"), list) and DIAL in rec["overrides"]:
                rec["overrides"] = [o for o in rec["overrides"] if o != DIAL]
                took = True
        if took:
            _write(state / "claude-prefs.json", prefs)
