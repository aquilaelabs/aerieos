#!/usr/bin/env bash
# Walks one Docker app of the catalog on a running install and says whether
# it is proven there (tools/proof/app-walk.mjs is the walk): the Library
# lists it for the space's node and keeps it at its pin, New container makes
# a container from its panel, its Build brings it up, it is working as its
# own manifest says to tell (its check; an app that carries none is asked
# for / on its ports), and Remove takes it off again.
#
#   WALK_USER=NAME WALK_PASS=WORD tools/proof/app-walk.sh URL NAME SPACE [OUT.json]
#
# NAME is the app's name in the catalog (jellyfin). The result file is what
# a proof keeps; the exit status is its verdict.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
[ $# -ge 3 ] || { sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2; }
: "${WALK_USER:?the account that walks (WALK_USER)}" "${WALK_PASS:?its password (WALK_PASS)}"
url="$1" name="$2" space="$3"
out="${4:-$(mktemp -d)/app-walk-${name}.json}"
rm -f "$out"
WALK_NAME="$name" WALK_SPACE="$space" WALK_OUT="$out" \
    aerie capture shot "$url" "${out%.json}.png" --drive "$here/app-walk.mjs" --now >/dev/null
[ -s "$out" ] || { echo "app-walk: $name on $space: the walk wrote no result (the page did not load, or the sign-in was refused)" >&2; exit 1; }
python3 - "$out" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
for s in d["steps"]:
    saw = s.get("saw") or {}
    said = saw.get("said") or saw.get("error") or ""
    print(f"  {'ok  ' if s['ok'] else 'MISS'}  {s['name']}" + (f": {str(said)[:200]}" if said else ""))
    if not s["ok"]:
        print(f"          | {json.dumps(saw)[:400]}")
print(f"app-walk: {d['agent']} on {d['space']} (AerieOS {d.get('aerieos') or '?'}): " + ("proven" if d["ok"] else "NOT proven") + f"; the result is {sys.argv[1]}")
sys.exit(0 if d["ok"] else 1)
PY
