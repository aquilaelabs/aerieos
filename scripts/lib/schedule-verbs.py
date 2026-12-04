"""Behind `aerie schedule` (cmd_schedule in aerie): a space's own schedules,
kept and fired by the controller (/api/space-schedules).

  aerie schedule [ls]                             the space's schedules
  aerie schedule add NAME "CRON" [--why "..."] -- ACTION [ARGS]
  aerie schedule pause NAME | resume NAME
  aerie schedule run NAME                         one run now
  aerie schedule remove NAME

A schedule runs one named action, never a script: rebuild [CONTAINER], or
deploy ENV [BRANCH|TAG|COMMIT]. The timetable is cron's five fields in the
controller's time, one minute of an hour at the most often. It is under the
space's Set schedules dial and the action's own: deny refuses, ask waits
for the space's owner on the bell, auto makes it; each run is held to both
again at its minute.

BB_PROJECT is the space; the auth header is bbapi's own (BB_AUTH_HEADER).
"""
import os
import sys
import time

import bbapi
import waits
from say import die

PROJECT = os.environ.get("BB_PROJECT", "")
USAGE = """usage: aerie schedule [list]
       aerie schedule add NAME "MIN HOUR DAY MONTH WEEKDAY" [--why "what it is for"] -- ACTION [ARGS]
           ACTION is rebuild [CONTAINER] or deploy ENV [BRANCH|TAG|COMMIT]
       aerie schedule pause NAME | resume NAME | run NAME | remove NAME"""


def post(body):
    return bbapi.call("/api/space-schedules", {"project": PROJECT, **body})


def when(at):
    return time.strftime("%a %d %b %H:%M", time.localtime(at)) if at else ""


def cmd_ls():
    r = post({"action": "ls"})
    if r.get("error"):
        die(r["error"])
    rows = r.get("schedules") or []
    if not rows:
        print(f"no schedule yet (Agents may: Set schedules is {r.get('dial') or 'ask'}); "
              f"one runs {' or '.join(r.get('actions') or [])}")
        return
    for s in rows:
        last = s.get("last") or {}
        ran = (f"not run: {last['error']}" if last.get("error")
               else f"last run {when(last.get('at'))}, job {last['job']}" if last.get("job") else "never run")
        print(f"{s['name']}: {s.get('words') or s.get('cron')}, {s.get('does')}"
              + (f" on {s['node_name']}" if s.get("node_name") else "")
              + (f"; next {when(s.get('next_at'))}" if s.get("on") else "; paused") + f"; {ran}"
              + (f"; allowed by {s['allowed_by']}" if s.get("allowed_by") else ""))


def cmd_add(args):
    if "--" not in args:
        die(USAGE)
    head, does = args[:args.index("--")], args[args.index("--") + 1:]
    why = ""
    if "--why" in head:
        i = head.index("--why")
        if i + 1 >= len(head):
            die(f"--why needs a value after it\n{USAGE}")
        why = head[i + 1]
        head = head[:i] + head[i + 2:]
    if len(head) != 2 or not does or any(a.startswith("--") for a in head):
        die(USAGE)
    r = post({"action": "add", "name": head[0], "cron": head[1], "does": does[0], "args": does[1:], "why": why})
    if r.get("error"):
        die(r["error"])
    if r.get("asked"):
        to = r.get("to") or "the space's owner"
        print(f"[builderbot] asked {to} (#{r['id']}): the schedule {head[0]} is on their bell, "
              "waiting up to 15 minutes for Allow", file=sys.stderr)
        o = waits.outcome("", r["id"], "denied on the dashboard; no schedule was made")
        if o.get("code"):
            die(o.get("out") or "refused")
        print(f"[builderbot] {o.get('out') or 'made'}")
        return
    s = r.get("schedule") or {}
    print(f"[builderbot] {s.get('name')}: {s.get('words')}, {s.get('does')}; next {when(s.get('next_at'))}")


def cmd_change(verb, args):
    if len(args) != 1:
        die(USAGE)
    r = post({"action": verb, "name": args[0]})
    if r.get("error"):
        die(r["error"])
    if verb == "run":
        jid = r.get("job")
        if not jid:
            die("the controller started nothing")
        print(f"[builderbot] {args[0]}: job {jid}", file=sys.stderr)
        _, state = waits.follow("", jid)
        if state != "succeeded":
            die(f"the run {state}: the job's log above says where")
        return
    print(f"[builderbot] {args[0]} {'removed' if verb == 'rm' else 'paused' if verb == 'pause' else 'is on again'}")


def main(argv):
    verb, rest = (argv[0], argv[1:]) if argv else ("ls", [])
    if verb in ("-h", "--help", "help"):
        print(USAGE)
        return
    if verb in ("ls", "list"):
        return cmd_ls()
    if verb == "add":
        return cmd_add(rest)
    if verb in ("pause", "resume", "run", "rm"):
        return cmd_change(verb, rest)
    die(USAGE)


if __name__ == "__main__":
    main(sys.argv[1:])
