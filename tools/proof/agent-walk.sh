#!/usr/bin/env bash
# Walks one coding agent on a running install and says whether it is proven
# there (tools/proof/agent-walk.mjs is the walk): its sessions start, a
# refused command is refused, a resumed conversation goes on in its own
# slot's tree, and each session ends.
#
#   WALK_USER=NAME WALK_PASS=WORD tools/proof/agent-walk.sh URL AGENT SPACE [OUT.json]
#
# URL is the install's dashboard (one started with the dev switch: the walk
# drives the page's own functions), AGENT a coding agent's id (codex), SPACE
# a space the account may start it on, with nothing of that agent running.
# The account must be signed in to the agent on the space's node. The result
# file is what a proof keeps; the exit status is its verdict.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
[ $# -ge 3 ] || { sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2; }
: "${WALK_USER:?the account that walks (WALK_USER)}" "${WALK_PASS:?its password (WALK_PASS)}"
url="$1" agent="$2" space="$3"
out="${4:-$(mktemp -d)/agent-walk-$agent.json}"
rm -f "$out"
WALK_AGENT="$agent" WALK_SPACE="$space" WALK_OUT="$out" \
    aerie capture shot "$url" "${out%.json}.png" --drive "$here/agent-walk.mjs" --now >/dev/null
[ -s "$out" ] || { echo "agent-walk: $agent on $space: the walk wrote no result (the page did not load, or the sign-in was refused)" >&2; exit 1; }
python3 - "$out" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
for s in d["steps"]:
    saw = s.get("saw") or {}
    said = saw.get("hit") or saw.get("said") or saw.get("error") or ""
    print(f"  {'ok  ' if s['ok'] else 'MISS'}  {s['name']}" + (f": {said[:160]}" if said else ""))
    if not s["ok"]:
        for line in (saw.get("tail") or [])[-8:]:
            print(f"          | {line[:160]}")
print(f"agent-walk: {d['agent']} on {d['space']} (AerieOS {d.get('aerieos') or '?'}): " + ("proven" if d["ok"] else "NOT proven") + f"; the result is {sys.argv[1]}")
sys.exit(0 if d["ok"] else 1)
PY
