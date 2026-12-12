"""Behind `aerie run`, and so `aerie build` and `aerie test`, when the command travels
(cmd_run in bb): this tree snapshotted, the command run on the project's node
as a job, its log streamed here, and what --out names brought back into
dist/.

Arguments: the auth header, the project, the role (build or test), the node
or "", the timeout in seconds, then the command. AERIE_RUN_OUTS is the output
globs, one per line.

AERIE_RUN_SUITES, set by `aerie tests` where the space's test node is another
machine, says the command is the suites there. A session cannot queue a job,
which runs outside its view, so it asks for those: the request carries the
suites' names alone, the controller writes the command, and a person's Allow
queues it. Followed from there as any other job.
"""
import os
import sys

import bbapi
import syncwait
import waits
from say import SAY, need


auth, proj, role, node, timeout, *argv = sys.argv[1:]
auth = auth or os.environ.get("AERIE_AUTH_HEADER", "")
outs = [o for o in os.environ.get("AERIE_RUN_OUTS", "").split("\n") if o]
call = lambda path, body=None: bbapi.call(path, body, auth=auth)   # noqa: E731
nid = node
if node:
    # A node by name is what a person types; the API takes the id.
    got = call("/api/v1/nodes").get("nodes") or []
    hit = [n for n in got if n["id"] == node or n["name"] == node]
    if not hit:
        sys.exit(f"{SAY} ERROR: no node called {node}"
                 + (" that this session may use: a session sees only the nodes its space builds on"
                    if os.environ.get("CLAUDECODE") or os.environ.get("AERIE_AGENT") else " (aerie nodes lists them)"))
    nid = hit[0]["id"]
session = bool(os.environ.get("CLAUDECODE") or os.environ.get("AERIE_AGENT"))
names = {n["id"]: n["name"] for n in (call("/api/v1/nodes").get("nodes") or [])}
if session and os.environ.get("AERIE_RUN_SUITES"):
    given, suites, engines = argv[argv.index("scripts/dashboard/test/run.sh") + 1:], [], []
    while given:
        a = given.pop(0)
        if a == "--engine" and given:
            engines.append(given.pop(0))
        elif a.startswith("--engine="):
            engines.append(a.split("=", 1)[1])
        else:
            suites.append(a)
    syncwait.up(proj, "the suites run the controller's copy of the tree")
    env = dict(a.split("=", 1) for a in argv[1:argv.index("bash")])
    r = call("/api/v1/jobs", {"action": "tests", "project": proj, "suites": suites, "engines": engines,
                              "workers": int(env.get("AERIE_TEST_WORKERS") or 1), "coverage": bool(env.get("AERIE_COVERAGE"))})
    need(r)
    print(f"{SAY} a run on the test node {r['node']} is a person's to allow: ask #{r['id']} is with {r['to']}", flush=True)
    o = waits.outcome(auth, r["id"], "the run on the test node was not allowed",
                      "the suites start there once it is allowed, and aerie jobs shows them")
    if o.get("code"):
        sys.exit(f"{SAY} ERROR: {o.get('out') or 'the run would not start'}")
    r = {"job": o["out"], "node": nid}
else:
    r = call("/api/v1/jobs", {"action": "run", "project": proj, "role": role, "node": nid,
                              "argv": argv, "outputs": outs, "timeout": int(timeout),
                              "from": "session" if session else "operator"})
    need(r)
# Its place on that node: one job at a time runs there, so a
# run behind another says how many are ahead rather than looking stuck.
ahead = [j for j in (call("/api/v1/jobs?active=1").get("jobs") or [])
         if j.get("node") == r["node"] and j.get("id") != r["job"] and j.get("state") in ("queued", "assigned", "running")]
print(f"{SAY} {r['job']} queued on {names.get(r['node'], r['node'])}: "
      + (f"snapshot {r['snapshot'][7:19]}, {r['files']} files" if r.get("snapshot") else "allowed")
      + (f"; {len(ahead)} job{'s' if len(ahead) != 1 else ''} ahead of it there ({', '.join(str(j.get('type')) for j in ahead)})" if ahead else ""), flush=True)
j, state = waits.follow(auth, r["job"])
arts = [o for o in (j.get("outputs") or []) if o.get("kind") == "artifact"]
kept = [o for o in (j.get("outputs") or []) if o.get("kind") == "workspace"]
line = f"{SAY} {r['job']} {state}"
if j.get("error"):
    line += f": {j['error']}"
if arts:
    line += ", into dist/: " + ", ".join(a["path"][5:] for a in arts)
if kept:
    line += f", workspace kept on the node at {kept[0]['path']}"
print(line, flush=True)
sys.exit(0 if state == "succeeded" else (j.get("exit_code") or 1))
