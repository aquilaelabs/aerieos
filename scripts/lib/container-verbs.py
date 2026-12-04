"""Behind `aerie container` (cmd_container in bb): a container asked for with its
compose file and a reason, which an administrator reads on the
bell and allows or denies; Allow hands the file to the Containers page's own New
container path and starts the build.

The first argument is the verb (status or new). For new, AERIE_PHONE_WHY is the
reason, AERIE_PHONE_PROJECT the project asking, AERIE_C_NAME the container's name,
AERIE_C_COMPOSE and AERIE_C_ENV the files to send, AERIE_C_NODE the node and AERIE_C_FOR
the project it is for. The auth header is bbapi's own (AERIE_AUTH_HEADER, from
api_py in aerie).
"""
import os
import sys

import bbapi
import waits
from say import SAY, need


def status():
    d = bbapi.call("/api/phone")
    asks = [a for a in d.get("asks") or [] if a.get("kind") == "container"]
    if not asks:
        print("container: nothing is waiting")
    for a in asks:
        print("waiting: #{} {} ({}): {}".format(a.get("id"), a.get("name") or "?",
              a.get("node_name") or "the default node", a.get("why")))


def new():
    post = lambda body: bbapi.call("/api/phone", body)  # noqa: E731
    compose = open(os.environ["AERIE_C_COMPOSE"], encoding="utf-8", errors="replace").read()
    env = open(os.environ["AERIE_C_ENV"], encoding="utf-8", errors="replace").read() if os.environ.get("AERIE_C_ENV") else ""
    r = post({"action": "ask", "kind": "container", "why": os.environ["AERIE_PHONE_WHY"],
              "name": os.environ["AERIE_C_NAME"], "compose": compose, "env": env,
              "node": os.environ.get("AERIE_C_NODE", ""), "for": os.environ.get("AERIE_C_FOR", ""),
              "project": os.environ.get("AERIE_PHONE_PROJECT", "")})
    need(r)
    if not r.get("id"):
        # Done at once: the setting is auto and it is this project's own.
        print(f"{SAY} created {r.get('name') or 'it'}; the build is a job on the Jobs page")
        sys.exit(0)
    rid = r["id"]
    print(f"{SAY} asked {r.get('to') or 'the administrators'} (#{rid}): the compose file is on their "
          "bell, waiting up to 15 minutes for Approve", file=sys.stderr)
    o = waits.outcome("", rid, "denied on the dashboard; nothing ran")
    if o.get("code"):
        print(f"{SAY} ERROR: {o.get('out') or 'refused'}", file=sys.stderr); sys.exit(1)
    print(f"{SAY} allowed: {o.get('out')} (the build is a job on the Jobs page)")
    sys.exit(0)


VERBS = {"status": status, "new": new}

if __name__ == "__main__":
    VERBS[sys.argv[1]]()
