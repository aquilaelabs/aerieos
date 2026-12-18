"""The proofs of the services a release carries (no coding agent comes
with AerieOS: each is the catalog's, proven there by a walk per pin).

A carried pack (a folder of packs/services) is proven when
a walk of it on a running install passed and its result is kept:
config/proofs/NAME.json is the walk's own result file
(tools/proof/service-walk.sh), held to the
folder by its digest, so a manifest edited after its walk is unproven
again. One nobody has proven is named in config/proofs/carried.json with
the reason, and is then offered only on an install whose dev features are
on: every other install stays on the copy it holds, and a new one lists
none. A release is cut only when each carried pack is one or the other
(version.unproven_carried, the release rule `proofs`).

Stdlib only, and nothing here has an effect: the server asks which names
are dev-only, the release gate and tools/proof/carried.py ask the rest.
"""
import datetime
import hashlib
import json
import os
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.normpath(os.path.join(HERE, "..", "..", "config", "proofs"))
SAID = "carried.json"
# The toolchain recipes the tree took from the catalog: {recipes: {name:
# {commit, sha256, proof}}}, written by tools/packs-export.py --take.
RECIPES = "recipes.json"
MANIFEST = "bbtool.json"
# The walks a proof may name, and the least revision of each that records
# the pack it walked.
WALKS = {"agent-walk": 2, "service-walk": 1}


def folder_digest(folder):
    """The digest a carried pack's folder is kept under (services.digest):
    every file by its path under the folder, in path order, name and bytes."""
    folder = Path(folder)
    seen = hashlib.sha256()
    for p in sorted(p for p in folder.rglob("*") if p.is_file()):
        seen.update(str(p.relative_to(folder)).encode() + b"\0" + p.read_bytes() + b"\0")
    return seen.hexdigest()


def said(proofs=DIR):
    """What carried.json says: {folders, folder (the first of them),
    recipes (the folder of toolchain recipes), unproven: {name: why}}, {}
    where there is none or it is not that."""
    try:
        with open(os.path.join(proofs, SAID), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(d, dict):
        return {}
    un = d.get("unproven")
    folders = [str(f) for f in d.get("folders") or [] if isinstance(f, str) and f] if isinstance(d.get("folders"), list) else []
    folders = folders or [str(d["folder"])] if folders or d.get("folder") else []
    return {"folders": folders, "folder": folders[0] if folders else "", "recipes": str(d.get("recipes") or ""),
            "each_release": tuple(f for f in d.get("each_release") or () if isinstance(f, str)) if isinstance(d.get("each_release"), list) else (),
            "unproven": {str(k): str(v) for k, v in un.items() if isinstance(v, str) and v.strip()} if isinstance(un, dict) else {}}


def dev_only(proofs=DIR):
    """The carried packs and recipes nobody has proven, by name: offered
    only where dev features are on."""
    return frozenset(said(proofs).get("unproven") or ())


def refused(result, name, digest):
    """Why this walk's result does not prove the carried pack `name` whose
    folder's digest is `digest`, or ""."""
    if not isinstance(result, dict) or result.get("walk") not in WALKS:
        return f"it names no walk that proves a pack ({', '.join(sorted(WALKS))})"
    if not isinstance(result.get("rev"), int) or result["rev"] < WALKS[result["walk"]]:
        return f"it is {result['walk']} revision {result.get('rev')}, from before a walk recorded the pack it walked: walk it again"
    if result.get("agent") != name:
        return f"it is a walk of {result.get('agent')}, not of {name}"
    steps = result.get("steps")
    if result.get("ok") is not True or not isinstance(steps, list) or not steps or not all(isinstance(s, dict) and s.get("ok") is True for s in steps):
        missed = [str(s.get("name")) for s in steps or [] if isinstance(s, dict) and s.get("ok") is not True]
        return "the walk did not pass" + (f": {', '.join(missed)}" if missed else "")
    if not result.get("aerieos") or not result.get("at"):
        return "it does not say the build it ran on and when"
    pack = result.get("pack")
    if not isinstance(pack, dict) or not pack.get("installed"):
        return "it does not say the pack it walked as installed on the node"
    if pack.get("bundled") != digest:
        return ("the walk was of another copy of the pack than this tree carries (the folder changed since, or the install walked "
                "kept it from somewhere else): walk this one")
    return ""


def kept_form(result):
    """A walk's result as a proof keeps it: the walk, the build, when, the
    pack walked and each step's verdict. What the walk saw on the way (a
    terminal's rows, a session's rows, the node's and the account's names)
    is the walker's own evidence and stays with them: a kept proof is read
    by everybody who reads the tree."""
    pack = result.get("pack") if isinstance(result.get("pack"), dict) else {}
    return {"walk": result.get("walk"), "rev": result.get("rev"), "agent": result.get("agent"), "at": result.get("at"),
            "aerieos": result.get("aerieos"), "ok": result.get("ok"),
            "steps": [{"name": s.get("name"), "ok": s.get("ok")} for s in result.get("steps") or [] if isinstance(s, dict)],
            "pack": {k: pack.get(k) for k in ("kind", "program", "installed", "url", "commit", "path", "bundled") if k in pack}}


def _when(text):
    """An ISO time as a moment, or None."""
    try:
        t = datetime.datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=datetime.timezone.utc)


def carried_all(root, proofs=DIR, since="", release=""):
    """carried for every folder carried.json names, under `root`, and
    recipes for the folder of toolchain recipes it names. `since` is when
    the last release was made (an ISO time) and `release` its name: a pack
    in a folder carried.json walks for each release (`each_release`) is
    proven only by a walk made after it. The rest are
    walked when they are added or changed, and not again."""
    s = said(proofs)
    return ([row for folder in s.get("folders") or []
             for row in carried(os.path.join(str(root), folder), proofs, *((since, release) if folder in s.get("each_release", ()) else ()))]
            + (recipes(os.path.join(str(root), s["recipes"]), proofs) if s.get("recipes") else []))


def recipe_digest(doc):
    """The digest a toolchain's recipe is known by: its manifest's own
    words, however the file is laid out."""
    return hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def recipes(folder, proofs=DIR):
    """Each carried toolchain recipe's standing, [(name, state, words)]. A
    recipe is the catalog's own (tools/packs-export.py --take writes the
    row from the pin and RECIPES says which pin, the recipe's digest and
    the pin's proof): `proven` where the folder still holds that recipe
    and the pin was proven, `dev-only` where carried.json names it, else
    `unproven` with why."""
    try:
        with open(os.path.join(proofs, RECIPES), encoding="utf-8") as f:
            took = json.load(f).get("recipes") or {}
    except (OSError, ValueError, AttributeError):
        took = {}
    un = said(proofs).get("unproven") or {}
    try:
        names = sorted(d for d in os.listdir(folder) if os.path.isfile(os.path.join(folder, d, MANIFEST)))
    except OSError:
        names = []
    out = []
    for name in names:
        t = took.get(name) if isinstance(took.get(name), dict) else None
        try:
            with open(os.path.join(folder, name, MANIFEST), encoding="utf-8") as f:
                digest = recipe_digest(json.load(f))
        except (OSError, ValueError):
            digest = ""
        proof = t.get("proof") if t and isinstance(t.get("proof"), dict) else None
        why = ("it was not taken from a pin of the catalog" if not t
               else "the recipe changed since it was taken from the catalog: pin it there and take it again" if t.get("sha256") != digest
               else "" if proof else f"the pin it was taken from ({str(t.get('commit'))[:12]}) is not proven: walk it there and take it again")
        if not why:
            out.append((name, "proven", f"{proof.get('walk')} on {proof.get('aerieos')}"))
        elif name in un:
            out.append((name, "dev-only", un[name]))
        else:
            out.append((name, "unproven", why))
    return out


def carried(folder, proofs=DIR, since="", release=""):
    """Each carried pack's standing in one folder, [(name, state, words)]: `proven` with
    the build its walk ran on, `dev-only` with the reason carried.json
    gives, or `unproven` with why the kept result (or the want of one) does
    not prove the folder as it is."""
    out = []
    un = said(proofs).get("unproven") or {}
    try:
        names = sorted(d for d in os.listdir(folder) if os.path.isfile(os.path.join(folder, d, MANIFEST)))
    except OSError:
        names = []
    for name in names:
        try:
            with open(os.path.join(proofs, f"{name}.json"), encoding="utf-8") as f:
                result = json.load(f)
        except (OSError, ValueError):
            result = None
        why = "no walk's result is kept for it" if result is None else refused(result, name, folder_digest(os.path.join(folder, name)))
        if not why and since and (_when(result.get("at")) is None or _when(since) is None or _when(result["at"]) <= _when(since)):
            why = f"its walk was made before the last release ({release or since}): a coding agent is walked again for each release"
        if not why:
            out.append((name, "proven", f"{result['walk']}/{result['rev']} on {result['aerieos']}"))
        elif name in un:
            out.append((name, "dev-only", un[name]))
        else:
            out.append((name, "unproven", why))
    return out
