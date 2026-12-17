#!/usr/bin/env bash
# Walks one service an AerieOS release carries (nginx, scanners,
# model-router, k3s) on a running install and says whether it is proven
# there (tools/proof/service-walk.mjs is the walk): the Library lists it for
# the space's node, its own Install deploys it where it is not there, its
# container runs, and one real use of it passes.
#
#   WALK_USER=NAME WALK_PASS=WORD tools/proof/service-walk.sh [--fresh] URL NAME SPACE [OUT.json]
#
# NAME is the service's name in the Library. Its use is read from
# config/proofs/uses.json (the scanners' is a run asked for now); --fresh
# removes it from the node first, so the deploy itself is walked. The result
# file is what a proof keeps (tools/proof/carried.py stamp); the exit status
# is its verdict.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
fresh=0 update=0
while [ "${1:-}" = "--fresh" ] || [ "${1:-}" = "--update" ]; do
    [ "$1" = "--fresh" ] && fresh=1 || update=1
    shift
done
[ $# -ge 3 ] || { sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2; }
: "${WALK_USER:?the account that walks (WALK_USER)}" "${WALK_PASS:?its password (WALK_PASS)}"
url="$1" name="$2" space="$3"
out="${4:-$(mktemp -d)/service-walk-${name//:/-}.json}"
use="$(python3 -c 'import json, sys; u = json.load(open(sys.argv[1]))["uses"].get(sys.argv[2], ""); print(u if isinstance(u, str) else json.dumps(u))' "$here/../../config/proofs/uses.json" "$name")"
rm -f "$out"
WALK_NAME="$name" WALK_SPACE="$space" WALK_OUT="$out" WALK_USE="$use" WALK_FRESH="$fresh" WALK_UPDATE="$update" \
    aerie capture shot "$url" "${out%.json}.png" --drive "$here/service-walk.mjs" --now >/dev/null
[ -s "$out" ] || { echo "service-walk: $name on $space: the walk wrote no result (the page did not load, or the sign-in was refused)" >&2; exit 1; }
python3 - "$out" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
for s in d["steps"]:
    saw = s.get("saw") or {}
    said = saw.get("said") or saw.get("error") or saw.get("where") or saw.get("walked") or ""
    print(f"  {'ok  ' if s['ok'] else 'MISS'}  {s['name']}" + (f": {str(said)[:160]}" if said else ""))
    if not s["ok"]:
        for line in (saw.get("tail") or [])[-6:]:
            print(f"          | {line[:160]}")
print(f"service-walk: {d['agent']} on {d['space']} (AerieOS {d.get('aerieos') or '?'}): " + ("proven" if d["ok"] else "NOT proven") + f"; the result is {sys.argv[1]}")
sys.exit(0 if d["ok"] else 1)
PY
