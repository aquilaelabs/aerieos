"""A shipped coding agent's adapter, read from the catalog when the
catalog's is newer.

Every coding agent AerieOS ships is a row of agent-table.json, and each is
also an official pack in the catalog, written from that row
(tools/packs-export.py). Most of a row is another program's facts: the
option its model is picked with, the name of its hook before a tool, the
file its sign-in is kept in, the models it offers. When one of those moves
upstream the fix used to wait for a release of AerieOS. Now a row has a
`rev`, its catalog entry repeats it (`adapter_rev`), and an install that
reads a signed index whose rev is higher than its own row's fetches that
pack at its pin, under its sha256, holds its adapter to the one reading
every adapter is held to (toolpacks.validate, agentwords.py) and to no less
than the release's row holds the agent to (weaker, below), and keeps it
under the state. The controller's table then carries the adapter in the
row's place (agents.retable), and the bundle every node installs from
carries it in the file of the catalog's newer rows
(config/toolchains.catalog.json, its `agents`), which the launcher and the
hook on a node read (lib/agentids.py merged): agent-table.json itself goes
as its release signed it. The image's row is what runs with no network, at
first boot, and whenever the catalog's is no newer.

What an adapter may say is the format's, not the catalog's: a word this
build does not know is refused by name, the entry is one this build is too
old for, and the release's row stays. Who an agent is (its id, its program,
its jobs) is never the catalog's to change: lib/agentids.py ADAPTER lists
what is.

How an agent is installed travels the same way under a rev of its own
(agentcode.recipe, `install_rev`); a coding agent nobody ships is not a row
here: it is a pack, whose manifest says the same words.
"""
import json
import threading
import time

import agentids
import packformat

FILE = None            # the state's catalog-agents.json
write_json = None
audit = None           # db.audit: an adapter taken from the catalog, or refused, is a line there
changed = None         # called with nothing once what is kept moved, so the table and the bundle follow
_refused = set()       # {(id, commit)} said in the audit already
_lock = threading.RLock()
_trying = {}           # {(id, commit): when it was last tried}
RETRY_S = 3600


def configure(*, state, write_json, audit=None, changed=None):
    globals().update(FILE=f"{state}/catalog-agents.json", write_json=write_json, audit=audit, changed=changed)


def _audit(action, name, was, now):
    if audit:
        audit("catalog", action, f"{name} rev {was} to {now}", {})


def rev_of(row):
    """A row's or an adapter's rev: a whole number from 1, 1 when it says none."""
    v = (row or {}).get("rev", 1)
    return v if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 9999 else 1


def adapter_of(agent):
    """What a checked official manifest's `agent` says of its adapter: the
    keys the catalog's copy takes a row's place with, and its rev. None for
    one that says no adapter (a pack written before a pack could)."""
    if not (isinstance(agent, dict) and isinstance(agent.get("hooks"), dict) and isinstance(agent.get("launch"), dict)):
        return None
    return {**{k: agent[k] for k in agentids.ADAPTER if agent.get(k) is not None}, "rev": rev_of(agent)}


def weaker(theirs, row):
    """Why the catalog's adapter holds an agent to less than this release's
    row does, or "": a higher rev never takes a guard away. Its hooks ride
    the same way and name every event the row's do, its sign-in is kept in
    the same file (which a node seals and watches by the release's word),
    and a hooks' trust the row answers is still answered."""
    mine, new = row.get("hooks") or {}, theirs.get("hooks") or {}
    if (new.get("shape") or "") != (mine.get("shape") or ""):
        return f"its hooks would ride {new.get('shape') or 'a layout of its own'} where this release's ride {mine.get('shape') or 'a layout of its own'}"
    gone = sorted(set(mine.get("events") or {}) - set(new.get("events") or {}))
    if gone:
        return f"it names no hook for {', '.join(gone)}, which this release's row holds"
    for k in ("home_env", "home", "file"):
        if (new.get(k) or "") != (mine.get(k) or ""):
            return f"its hooks file would be somewhere else (hooks.{k})"
    was, now = ((row.get("signin") or {}).get("flow") or {}), ((theirs.get("signin") or {}).get("flow") or {})
    if bool(was) != bool(now) or (was.get("kept") or "") != (now.get("kept") or "") \
            or ((was.get("who") or {}).get("file") or "") != ((now.get("who") or {}).get("file") or ""):
        return "its sign-in would be kept somewhere else than the file this release's nodes seal and watch"
    if (row.get("launch") or {}).get("hook_trust") and not (theirs.get("launch") or {}).get("hook_trust"):
        return "it no longer answers its hooks' trust, which this release's row does"
    if (theirs.get("model_from") or "list") != (row.get("model_from") or "list"):
        return "its models would be read from somewhere else (model_from)"
    return ""


def kept():
    """{id: {rev, commit, at, adapter}}: the adapters taken from the catalog."""
    try:
        with open(FILE, encoding="utf-8") as f:
            d = json.load(f)
        got = d.get("agents") if isinstance(d, dict) else None
        return {k: v for k, v in got.items() if isinstance(v, dict) and isinstance(v.get("adapter"), dict)} if isinstance(got, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def newer(rows=None):
    """{id: adapter with its rev} for every kept adapter this build would
    still take: past its own row's rev and no weaker than it. `rows` is the
    release's own rows (the table's file as it ships); what agents.retable
    and the bundle's file are handed."""
    if not FILE:
        return {}
    mine = kept()
    if not mine:
        return {}
    rows = shipped() if rows is None else rows
    out = {}
    for r in rows:
        rec = mine.get(r.get("id")) if isinstance(r, dict) else None
        if rec and rev_of(rec["adapter"]) > rev_of(r) and not weaker(rec["adapter"], r):
            out[r["id"]] = rec["adapter"]
    return out


def shipped():
    """The release's own rows, as agent-table.json has them: never the
    merged ones, since a kept adapter is always measured against these."""
    import agents                                               # noqa: PLC0415 (the table's own reader)
    got = agents._table_file().get("agents")
    return [r for r in got if isinstance(r, dict) and r.get("id")] if isinstance(got, list) else []


def text(shipped_text, rows_text=""):
    """What the bundle carries as config/toolchains.catalog.json once the
    catalog's newer adapters are in it: `rows_text` (the toolchains' newer
    rows, "" when there are none) or else the shipped catalog's own text,
    with `agents` added. `rows_text` as it came when no adapter is kept."""
    mine = newer()
    if not mine:
        return rows_text
    try:
        doc = json.loads(rows_text or shipped_text)
    except (ValueError, TypeError):
        return rows_text
    if not isinstance(doc, dict):
        return rows_text
    return json.dumps({**doc, "agents": mine}, indent=1) + "\n"


def wanted(index, rows=None):
    """The index's official entries whose adapter_rev is past the adapter
    this install would use today (its row's, or one kept already). Each is
    read at the pin this build takes (packformat.pin_for), so the rev and
    the commit are those of an adapter written in a format it reads."""
    rows = shipped() if rows is None else rows
    mine = newer(rows)
    have = {r["id"]: rev_of(mine.get(r["id"]) or r) for r in rows}
    out = []
    for listed in (index or {}).get("packs") or []:
        e = packformat.pin_for(listed)
        if e is None:
            continue
        rev = e.get("adapter_rev")
        if e.get("name") in have and e.get("tier") == "official" and not e.get("withdrawn") \
                and isinstance(rev, int) and not isinstance(rev, bool) and rev > have[e["name"]]:
            out.append((e["name"], e))
    return out


def refresh(index, fetch, validate, rows=None):
    """Take the catalog's newer adapters: each fetched at its pin under its
    sha256 (`fetch` is toolpacks.fetch_folder), its manifest held to the
    pack format as one of AerieOS's own (`validate`, toolpacks.validate:
    official by the signed index's word, never the manifest's), and its
    adapter to no less than the release's row holds (weaker). Each adapter
    taken is a line in the audit, by the catalog, with the revs it moved
    between, and each one refused a line too, once. Adapters an upgrade
    caught up with are dropped. [(id, "" or why)] for what was tried."""
    rows = shipped() if rows is None else rows
    by_id = {r["id"]: r for r in rows}
    said = []
    with _lock:
        mine = kept()
        stale = [n for n, rec in mine.items() if n not in by_id or rev_of(rec["adapter"]) <= rev_of(by_id[n])]
        for name, e in wanted(index, rows):
            key = (name, e["commit"])
            if time.time() - _trying.get(key, 0) < RETRY_S:
                continue
            _trying[key] = time.time()
            got = fetch(e["url"], e["commit"], e["sha256"], e.get("path", ""), ("bbtool.json",))
            if got.get("error"):
                said.append((name, got["error"]))
                continue
            try:
                m = json.loads(got["files"]["bbtool.json"].decode("utf-8"))
            except (ValueError, UnicodeDecodeError, KeyError):
                said.append((name, "its bbtool.json is not JSON"))
                continue
            checked, errors = validate(m, official=True)
            theirs = adapter_of((checked or {}).get("agent")) if not errors else None
            why = "; ".join(errors) if errors else "" if theirs else "its manifest says no adapter"
            if theirs and m.get("name") != name:
                why = f"its manifest is {m.get('name')}'s"
            if theirs and not why and rev_of(theirs) <= rev_of(by_id[name]):
                why = "its adapter is no newer than this release's after all"
            why = why or (weaker(theirs, by_id[name]) if theirs else "")
            was = rev_of(mine[name]["adapter"] if name in mine and name not in stale else by_id[name])
            if why:
                said.append((name, why))
                if key not in _refused:
                    _refused.add(key)
                    _audit("agent-adapter-refused", name, was, e.get("adapter_rev"))
                    print(f"dashboard: coding agent adapters: {name}: the catalog's adapter at rev {e.get('adapter_rev')} is refused: {why}", flush=True)
                continue
            mine[name] = {"rev": rev_of(theirs), "commit": e["commit"], "at": int(time.time()), "adapter": theirs}
            said.append((name, ""))
            _audit("agent-adapter-taken", name, was, rev_of(theirs))
        if stale or any(not why for _n, why in said):
            for n in stale:
                mine.pop(n, None)
            write_json(FILE, {"agents": mine})
            if changed:
                changed()
    return said
