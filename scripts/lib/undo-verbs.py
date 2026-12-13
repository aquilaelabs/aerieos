"""Behind `aerie undo` (cmd_undo in aerie): one change to the space's notebook
taken back by its id, through the controller's API as the caller (undo.py on
the dashboard's side). The id is the one aerie history and every notebook
view's History print beside a change: R- the roadmap, B- the bug tracker, U-
the rules, D- the design, M- the memories, W- the wiki. With none, a
session's own newest change. AERIE_PROJECT is the space; the auth header is
bbapi's own (AERIE_AUTH_HEADER, from api_py in aerie).
"""
import os
import sys

import bbapi
from say import die

argv = sys.argv[1:]
if argv and argv[0] in ("-h", "--help"):
    print("aerie undo [EVENT]   take back one change to this space's notebook by its id (aerie history lists them); "
          "with none, this session's own newest change")
    raise SystemExit(0)
if len(argv) > 1:
    die("aerie undo [EVENT]: one change at a time, by the id aerie history prints beside it")
r = bbapi.call("/api/undo", {"project": os.environ["AERIE_PROJECT"], "event": argv[0] if argv else "",
                             "agent": os.environ.get("AERIE_AGENT", "")})
if not isinstance(r, dict):
    die("the controller answered something that is not an undo")
if r.get("error"):
    die(r["error"])
pages = f" ({', '.join(r['pages'])})" if r.get("pages") else ""
print(f"undid {r.get('undid')}{pages}" + (f"; the undo is {r['eid']}, and aerie undo {r['eid']} puts it back"
                                          if r.get("eid") else ""))
