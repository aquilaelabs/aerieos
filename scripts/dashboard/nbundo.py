"""The notebook's one undo, for a part that keeps its records in a list:
every change carries its event id, the op it was written in, and the record
it changed as it stood before (the record and its place, or None for one it
made); an undo puts each record of the op back, refuses over a later change
to one of them naming it, and is itself logged so it is undone the same way.

tracker.py carries the same for the roadmap and the bug tracker, whose rows
are numbered; this is it for the parts whose records are named (the rules,
the design's one record). A part hands over how to read its records and name
them; nothing here knows what a rule or a design is.
"""
import json
import secrets

# How many of a part's newest events keep the record an undo puts back.
KEEP_BEFORE = 100


def _copy(x):
    return json.loads(json.dumps(x))


def stamp(d, project, ev, *, letter, events, disk_records, key_of):
    """The id, op and before-state for one event about to be logged, or {}
    for an event that names no record. `disk_records` is the part's records
    as the file on disk holds them (the state before the change, since the
    save comes after the log); `key_of(rec)` a record's name; ev["key"] the
    name of the one this event is about."""
    k = ev.get("key")
    if k is None:
        return {}
    taken = {e.get("eid") for e in events}
    eid = ""
    while not eid or eid in taken:
        eid = f"{letter}-{secrets.token_hex(3)}"
    op = d.setdefault("_op", eid)
    at = next((i for i, r in enumerate(disk_records) if key_of(r) == k), None)
    return {"eid": eid, "op": op,
            "before": {"rec": _copy(disk_records[at]) if at is not None else None,
                       "at": at if at is not None else len(disk_records)}}


def trim(h):
    """The record an undo puts back kept on the newest KEEP_BEFORE alone."""
    for e in h[:-KEEP_BEFORE]:
        e.pop("before", None)


def undo(d, project, eid, *, events, records, key_of, label, log, noun):
    """Take back the op the event `eid` was written in, on the loaded file
    `d`: `records` is the part's list in `d` (changed in place), `log(ev)`
    logs one event the part's way. {ok, undid, eid} or {error}; the caller
    saves on ok."""
    hit = next((e for e in events if e.get("eid") == eid), None)
    if hit is None:
        return {"error": f"no change {eid} in {noun}'s log: aerie history lists them with their ids"}
    op = [e for e in events if e.get("op") == hit.get("op")]
    if any(not isinstance(e.get("before"), dict) for e in op):
        return {"error": f"{eid} is older than the log keeps {noun} for: change it back by hand"}
    last = max(events.index(e) for e in op)
    keys = {e.get("key") for e in op}
    later = next((e for e in events[last + 1:] if e.get("key") in keys), None)
    if later is not None:
        return {"error": f"{label(later.get('key'))} was changed after {eid}, by "
                         f"{later.get('who') or later.get('by', '')} ({later.get('eid') or later.get('act', '')}): "
                         "undo that first, or change it back by hand"}
    first = {}
    for e in op:
        first.setdefault(e.get("key"), e["before"])
    records[:] = [r for r in records if key_of(r) not in first]
    d.pop("_op", None)
    for _k, before in sorted(first.items(), key=lambda kv: kv[1].get("at", 0)):
        if before.get("rec") is not None:
            records.insert(min(int(before.get("at") or 0), len(records)), before["rec"])
    undone = None
    for k in first:
        got = log({"act": "undo", "key": k, "name": k, "undoes": hit.get("op") or eid})
        undone = undone or got
    return {"ok": True, "undid": eid, "eid": undone}
