"""Behind `aerie phone` (cmd_phone in bb): what phone each node carries, and one adb
command put in front of the operator with its reason, run when they allow it.

The first argument is the verb (status or run); for run the rest are the adb
arguments. AERIE_PHONE_WHY is the sentence the operator reads, AERIE_PHONE_PROJECT
the project asking. The auth header is bbapi's own (AERIE_AUTH_HEADER, from
api_py in aerie).
"""
import os
import sys

import bbapi
import waits
from say import SAY, need


def status():
    d = bbapi.call("/api/phone")
    if d.get("error"):
        sys.exit(f"{SAY} ERROR: could not reach the dashboard at {bbapi.url()}: {d['error']}")
    rows = d.get("nodes") or []
    proj = os.environ.get("AERIE_PHONE_PROJECT", "")
    if not rows:
        print("phone:   no node of this space's to drive a phone from: the space's settings name its node")
    for n in rows:
        p = n.get("phone")
        who = (n.get("owner") or {}).get("name")
        print("{:<16} {}".format(n.get("name", "?") + ":",
              "{} ({}){}".format(p.get("model") or "phone", p.get("serial"), f", connected by {who}" if who else "")
              if p else ("not answering" if not n.get("live") else
                         "no phone connected: somebody connects theirs in the Phone page, on this node")))
        # What is missing for a session to use it, said rather than left to
        # the next refusal.
        if p and who and proj:
            print(f"{'':<16} aerie phone run --why asks {who} for each command")
        elif p and not who:
            print(f"{'':<16} seen by adb but connected outside the Phone page, so nobody answers for it: connect it there")
    for a in d.get("asks") or []:
        print("waiting: #{} {} ({} on {})".format(a.get("id"), a.get("why"), a.get("project") or "a session", a.get("node_name")))


def run():
    post = lambda body: bbapi.call("/api/phone", body)  # noqa: E731


    # The project names the node, and the node's phone names who is asked: a
    # session's token carries its project; a person running this names theirs.
    r = post({"action": "ask", "why": os.environ["AERIE_PHONE_WHY"], "cmd": sys.argv[2:],
              "project": os.environ.get("AERIE_PHONE_PROJECT", "")})
    need(r)
    rid = r["id"]
    if r.get("allowed"):
        print(f"{SAY} #{rid}: {r.get('to') or 'the owner'} allowed this session's commands to the phone",
              file=sys.stderr)
    else:
        print(f"{SAY} asked {r.get('to') or 'the operator'} (#{rid}), waiting up to 15 minutes "
              "for Approve in the bell, or the Phone page", file=sys.stderr)
    # Polled rather than pushed: this is a shell command waiting on a person, and
    # a person is slow in a way no callback improves.
    o = waits.outcome("", rid, "the operator said no")
    sys.stdout.write(o.get("out") or "")
    sys.exit(o.get("code") or 0)


VERBS = {"status": status, "run": run}


if __name__ == "__main__":
    VERBS[sys.argv[1]]()
