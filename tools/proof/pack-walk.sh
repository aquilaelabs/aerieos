#!/usr/bin/env bash
# Walks one toolchain or tool pack on a running install and says whether it
# is proven there (tools/proof/pack-walk.mjs is the walk): the Library
# lists it for the space's node, it is installed by the Library's own job,
# the row says how its download was checked, and one real use of it runs in
# a shell of the space on that node. A pack that is its agent skills alone
# is used by a coding agent instead (WALK_AGENT, claude where none is
# named): the space is given it, a session starts, and the agent's own list
# names one of its skills.
#
#   WALK_USER=NAME WALK_PASS=WORD tools/proof/pack-walk.sh [--fresh|--update] URL NAME SPACE [OUT.json]
#
# NAME is the entry's name (jdk, android:emulator). Its uses are its own
# manifest's (`use`, which the Library's row carries), and for an entry
# whose manifest carries none the one config/proofs/uses.json names;
# --fresh removes the copy on the node first, so
# the install itself is walked and not the copy already there, and --update
# takes the Library's Update of a copy that is behind. The result
# file is what a proof keeps; the exit status is its verdict.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
fresh=0 update=0
while [ "${1:-}" = "--fresh" ] || [ "${1:-}" = "--update" ]; do
    [ "$1" = "--fresh" ] && fresh=1 || update=1
    shift
done
[ $# -ge 3 ] || { sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2; }
: "${WALK_USER:?the account that walks (WALK_USER)}" "${WALK_PASS:?its password (WALK_PASS)}"
url="$1" name="$2" space="$3"
out="${4:-$(mktemp -d)/pack-walk-${name//:/-}.json}"
use="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["uses"].get(sys.argv[2], ""))' "$here/../../config/proofs/uses.json" "$name")"
rm -f "$out"
WALK_NAME="$name" WALK_SPACE="$space" WALK_OUT="$out" WALK_USE="$use" WALK_FRESH="$fresh" WALK_UPDATE="$update" \
    aerie capture shot "$url" "${out%.json}.png" --drive "$here/pack-walk.mjs" --now >/dev/null
[ -s "$out" ] || { echo "pack-walk: $name on $space: the walk wrote no result (the page did not load, or the sign-in was refused)" >&2; exit 1; }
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
print(f"pack-walk: {d['agent']} on {d['space']} (AerieOS {d.get('aerieos') or '?'}): " + ("proven" if d["ok"] else "NOT proven") + f"; the result is {sys.argv[1]}")
sys.exit(0 if d["ok"] else 1)
PY
