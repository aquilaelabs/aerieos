#!/usr/bin/env python3
"""The proofs of the coding agents this tree carries (packs/agents).

    tools/proof/carried.py                      each carried agent: proven, dev-only or unproven, and why;
                                                exit 1 while any is unproven
    tools/proof/carried.py stamp NAME RESULT.json
                                                keep a walk's result as config/proofs/NAME.json

RESULT.json is what tools/proof/agent-walk.sh wrote. It is kept only when
the walk passed and was of this tree's own copy of the pack: the folder's
digest as the walked install kept it. A manifest edited after its walk is
unproven again, and a release is refused while any carried agent is
(scripts/dashboard/proofs.py; the release rule `proofs`). One nobody can
walk yet is named under `unproven` in config/proofs/carried.json with the
reason, and an install then keeps it only with its dev features on.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts", "dashboard"))
import proofs  # noqa: E402

DIR = os.path.join(ROOT, "config", "proofs")


def folder():
    return os.path.join(ROOT, proofs.said(DIR).get("folder") or os.path.join("packs", "agents"))


def main(argv):
    if argv[:1] == ["stamp"] and len(argv) == 3:
        name, path = argv[1], argv[2]
        if not os.path.isfile(os.path.join(folder(), name, proofs.MANIFEST)):
            print(f"carried: this tree carries no {name}", file=sys.stderr)
            return 1
        try:
            with open(path, encoding="utf-8") as f:
                result = json.load(f)
        except (OSError, ValueError):
            print(f"carried: {path} is not a walk's result", file=sys.stderr)
            return 1
        why = proofs.refused(result, name, proofs.folder_digest(os.path.join(folder(), name)))
        if why:
            print(f"carried: {name} is not proven by {path}: {why}", file=sys.stderr)
            return 1
        os.makedirs(DIR, exist_ok=True)
        # What the walk saw on the way stays with the walker (proofs.kept_form).
        with open(os.path.join(DIR, f"{name}.json"), "w", encoding="utf-8") as f:
            f.write(json.dumps(proofs.kept_form(result), indent=1) + "\n")
        print(f"carried: {name} is proven by {result['walk']}/{result['rev']} on {result['aerieos']}; kept as config/proofs/{name}.json")
        return 0
    if argv:
        print(__doc__, file=sys.stderr)
        return 2
    rows = proofs.carried(folder(), DIR)
    for name, state, words in rows:
        print(f"  {state:9} {name}: {words}")
    owed = sum(1 for _n, state, _w in rows if state == "unproven")
    print(f"carried: {len(rows)} coding agent(s), {owed} unproven" + ("" if not owed else ": a release is refused until each is walked or named"))
    return 1 if owed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
