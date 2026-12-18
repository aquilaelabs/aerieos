"""State 46 to 47: no coding agent comes with AerieOS.

A release used to carry its coding agents and keep each as a pack at
every start, under an address that named no repository (bundled:NAME) and
a mark that it was the release's own (bundled). No release carries one
now: each is the catalog's entry, the folder packs/agents/NAME of the
catalog's repository, installed from the Library by a person's choice.

So an agent a node holds is kept as it is (its copy on this controller,
the nodes that hold it, its sign-ins), and its record says it is the
catalog's entry: that repository's address and folder, the catalog's
tier, the mark gone. The Library then reads the catalog's pin of it as a
newer pin of the same pack, offered as an Update like any other; nothing
is installed again by this.

One that no node holds was only ever the release's, never a person's
choice, so it goes: its record and its copy here. The Library then shows
it as any entry of the catalog not yet added. What the nodes hold is
what each last reported (the nodes table's census); where that cannot be
read, every record is kept and moved as above.

What an install stores changed, so the state moves, and a build from
before it is refused this /config.

Idempotent: a second run finds no record under such an address. Never
edited once shipped (stateversion.py).
"""
import json
import shutil
import sqlite3
from pathlib import Path

# The catalog's repository and the folder of its agents (scripts/lib/
# addresses.py), written out: a migration says what it did, whatever the
# tree says later.
CATALOG_REPO = "https://github.com/aquilaelabs/aerieos-catalog"
CATALOG_AGENTS = "packs/agents/"
CARRIED = "bundled:"


def held_anywhere(state):
    """The names some node last reported installed, or None when the
    controller's database cannot be read."""
    db = Path(state) / "aerieos.db"
    if not db.is_file():
        return None
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            rows = con.execute("SELECT reported FROM nodes").fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return None
    held = set()
    for (rep,) in rows:
        try:
            got = json.loads(rep or "{}").get("toolchain_versions")
        except (ValueError, AttributeError):
            continue
        if isinstance(got, dict):
            held.update(str(k) for k in got)
    return held


def run(ctx):
    path = Path(ctx["state"]) / "toolpacks.json"
    if not path.is_file():
        return
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    packs = doc.get("packs") if isinstance(doc, dict) else None
    if not isinstance(packs, dict):
        return
    held = held_anywhere(ctx["state"])
    moved = False
    for name, rec in list(packs.items()):
        if not isinstance(rec, dict) or not str(rec.get("url") or "").startswith(CARRIED):
            continue
        if held is not None and name not in held:
            del packs[name]
            if rec.get("hosted") and "/" not in name and name not in ("", ".", ".."):
                shutil.rmtree(Path(ctx["state"]) / "toolpacks" / f"{name}.git", ignore_errors=True)
                (Path(ctx["state"]) / "toolpacks" / f"{name}.bundle").unlink(missing_ok=True)
            moved = True
            continue
        rec.pop("bundled", None)
        rec.update({"url": CATALOG_REPO, "path": CATALOG_AGENTS + str(name), "tier": "official"})
        moved = True
    if moved:
        tmp = path.with_name(path.name + ".new")
        tmp.write_text(json.dumps(doc, indent=2), encoding="utf-8")
        tmp.replace(path)
