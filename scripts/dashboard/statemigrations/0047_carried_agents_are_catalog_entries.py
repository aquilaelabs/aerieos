"""State 46 to 47: no coding agent comes with AerieOS.

A release used to carry its coding agents and keep each as a pack at
every start, under an address that named no repository (bundled:NAME) and
a mark that it was the release's own (bundled). No release carries one
now: each is the catalog's entry, the folder packs/agents/NAME of the
catalog's repository, installed from the Library by a person's choice.

So an install that has one keeps it as it is (its copy on this
controller, the nodes that hold it, its sign-ins), and its record says it
is the catalog's entry: that repository's address and folder, the
catalog's tier, the mark gone. The Library then reads the catalog's pin
of it as a newer pin of the same pack, offered as an Update like any
other; nothing is installed again by this.

What an install stores changed, so the state moves, and a build from
before it is refused this /config.

Idempotent: a second run finds no record under such an address. Never
edited once shipped (stateversion.py).
"""
import json
from pathlib import Path

# The catalog's repository and the folder of its agents (scripts/lib/
# addresses.py), written out: a migration says what it did, whatever the
# tree says later.
CATALOG_REPO = "https://github.com/aquilaelabs/aerieos-catalog"
CATALOG_AGENTS = "packs/agents/"
CARRIED = "bundled:"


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
    moved = False
    for name, rec in packs.items():
        if not isinstance(rec, dict) or not str(rec.get("url") or "").startswith(CARRIED):
            continue
        rec.pop("bundled", None)
        rec.update({"url": CATALOG_REPO, "path": CATALOG_AGENTS + str(name), "tier": "official"})
        moved = True
    if moved:
        tmp = path.with_name(path.name + ".new")
        tmp.write_text(json.dumps(doc, indent=2), encoding="utf-8")
        tmp.replace(path)
