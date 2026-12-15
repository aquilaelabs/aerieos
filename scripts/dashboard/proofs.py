"""The proofs of the coding agents and the services a release carries.

A carried pack (a folder of packs/agents or packs/services) is proven when
a walk of it on a running install passed and its result is kept:
config/proofs/NAME.json is the walk's own result file
(tools/proof/agent-walk.sh, tools/proof/service-walk.sh), held to the
folder by its digest, so a manifest edited after its walk is unproven
again. One nobody has proven is named in config/proofs/carried.json with
the reason, and is then offered only on an install whose dev features are
on: every other install stays on the copy it holds, and a new one lists
none. A release is cut only when each carried pack is one or the other
(version.unproven_carried, the release rule `proofs`).

Stdlib only, and nothing here has an effect: the server asks which names
are dev-only, the release gate and tools/proof/carried.py ask the rest.
"""
import hashlib
import json
import os
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.normpath(os.path.join(HERE, "..", "..", "config", "proofs"))
SAID = "carried.json"
MANIFEST = "bbtool.json"
# The walks a proof may name, and the least revision of each that records
# the pack it walked.
WALKS = {"agent-walk": 2, "service-walk": 1}


def folder_digest(folder):
    """The digest a carried pack's folder is kept under (toolpacks.keep_bundled):
    every file by its path under the folder, in path order, name and bytes."""
    folder = Path(folder)
    seen = hashlib.sha256()
    for p in sorted(p for p in folder.rglob("*") if p.is_file()):
        seen.update(str(p.relative_to(folder)).encode() + b"\0" + p.read_bytes() + b"\0")
    return seen.hexdigest()


def said(proofs=DIR):
    """What carried.json says: {folders, folder (the first of them),
    unproven: {name: why}}, {} where there is none or it is not that."""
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
    return {"folders": folders, "folder": folders[0] if folders else "",
            "unproven": {str(k): str(v) for k, v in un.items() if isinstance(v, str) and v.strip()} if isinstance(un, dict) else {}}


def dev_only(proofs=DIR):
    """The carried agents nobody has proven, by name: kept only where dev
    features are on."""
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


def carried_all(root, proofs=DIR):
    """carried for every folder carried.json names, under `root`."""
    return [row for folder in said(proofs).get("folders") or [] for row in carried(os.path.join(str(root), folder), proofs)]


def carried(folder, proofs=DIR):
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
        if not why:
            out.append((name, "proven", f"{result['walk']}/{result['rev']} on {result['aerieos']}"))
        elif name in un:
            out.append((name, "dev-only", un[name]))
        else:
            out.append((name, "unproven", why))
    return out
