"""Behind `aerie memory` (cmd_memory in bb): a repository's memories, the
account's own, through the controller's API as the caller (memory.py on the
dashboard's side, the notebook's Memory view). Every coding agent keeps
them here, in the folder Claude Code reads for that repository, so a
repository moved to another project keeps what was learned about it and a
session of any agent sees them. `list` prints the index; `show NAME`
one memory whole; `add NAME --type T --about "..." BODY` writes one and its
index line; `remove NAME` takes it out (`forget`, its word before, still does). `bb -p REPO memory ...` answers for
another repository of the project. AERIE_PROJECT is the repository. The auth
header is bbapi's own (AERIE_AUTH_HEADER, from api_py in aerie).
"""
import os
import sys
import urllib.parse

import bbapi
from say import die

argv = sys.argv[1:]
# `--format json` (or `--json`) on list and show, as every part of the
# notebook prints its records.
as_json = "--json" in argv or ("--format" in argv and argv[argv.index("--format") + 1:argv.index("--format") + 2] == ["json"])
argv = [a for i, a in enumerate(argv) if a != "--json" and a != "--format" and not (i and argv[i - 1] == "--format")]
verb = argv[0] if argv else "list"
proj = os.environ["AERIE_PROJECT"]
TYPES = ("user", "feedback", "project", "reference")


def read():
    r = bbapi.call(f"/api/memory?project={urllib.parse.quote(proj)}")
    if not isinstance(r, dict) or r.get("error"):
        die(r.get("error") if isinstance(r, dict) else "the controller answered something that is not a list")
    return r


def post(body):
    r = bbapi.call("/api/memory", body={"project": proj, **body})
    if not isinstance(r, dict):
        die("the controller answered something that is not a result")
    if r.get("error"):
        die(r["error"])
    return r


def named(r, name):
    file = name if name.endswith(".md") else name + ".md"
    return next((m for m in r.get("memories") or [] if m.get("file") == file or m.get("name") == name), None)


if verb == "list":
    r = read()
    ms = r.get("memories") or []
    if as_json:
        import json
        print(json.dumps({"format": 1, "kind": "memories", "project": proj, "records": ms}, indent=1))
        raise SystemExit(0)
    if not ms:
        print(f"no memories of yours on {proj} yet: aerie memory add saves one")
        raise SystemExit(0)
    print(f"your memories on {proj}, newest first:")
    for m in ms:
        print(f"  {m.get('name')}  [{m.get('type') or '?'}]  {m.get('hook') or m.get('description') or ''}")
    for i in r.get("issues") or []:
        print(f"  ! {i.get('text')}")
elif verb == "show":
    if len(argv) < 2:
        die("aerie memory show NAME")
    m = named(read(), argv[1])
    if not m:
        die(f"no memory called {argv[1]} on {proj}: aerie memory list names them")
    if as_json:
        import json
        print(json.dumps({"format": 1, "kind": "memories", "project": proj, "records": [m]}, indent=1))
        raise SystemExit(0)
    print(m.get("text") or "", end="" if (m.get("text") or "").endswith("\n") else "\n")
elif verb == "add":
    args, name, mtype, about, body = argv[1:], "", "", "", []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--type" and i + 1 < len(args):
            mtype, i = args[i + 1], i + 2
        elif a == "--about" and i + 1 < len(args):
            about, i = args[i + 1], i + 2
        elif not name:
            name, i = a, i + 1
        else:
            body.append(a)
            i += 1
    if not name or not body:
        die('aerie memory add NAME --type user|feedback|space|reference --about "one line" "what to remember"')
    # The word a person reads is space; the memory stores Claude Code's
    # own word for it, project, which is the file's format and stays.
    mtype = {"space": "project"}.get(mtype, mtype)
    if mtype not in TYPES:
        die("--type is one of: user, feedback, space, reference")
    if not about:
        die('--about "one line": what recall matches it against, and its line in the index')
    title = name.replace("-", " ").capitalize()
    r = post({"action": "create", "name": name, "title": title, "hook": about, "type": mtype, "body": " ".join(body)})
    print(f"saved {r.get('file')} on {proj}")
elif verb == "forget":
    if len(argv) < 2:
        die("aerie memory remove NAME")
    m = named(read(), argv[1])
    if not m:
        die(f"no memory called {argv[1]} on {proj}")
    post({"action": "delete", "file": m["file"]})
    print(f"forgot {m['file']} on {proj}")
elif verb == "history":
    # This account's own memories' changes, with the flags every notebook
    # history takes, each with the id aerie undo takes.
    import time
    import histflags
    limit, since, find = histflags.read(argv[1:], "memory history")
    r = post({"action": "history", "limit": limit, "since": since, "find": find or ""})
    rows = r.get("history") or []
    if not rows:
        print(f"nothing in your memories on {proj} matches that" if since or find else f"no change to your memories on {proj} yet")
    for e in rows:
        when = time.strftime("%d %b %H:%M", time.localtime(e.get("at", 0)))
        print(f"  {when}  {e.get('act', ''):<8} {e.get('text', '')}" + (f"  [{e['eid']}]" if e.get("eid") else ""))
else:
    die("aerie memory [list | show NAME | add NAME --type T --about \"...\" BODY | remove NAME | history]")
