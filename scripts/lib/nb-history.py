"""Behind `aerie history` (cmd_history in bb): one search over all of the
notebook's logs (the roadmap, the bugs, what the dashboard did to the
memories, the findings and the approval queue), tagged by source and
merged by time.

Arguments: the dashboard directory, the project, then the filters
(-n N, --since D, --find TEXT). DASHBOARD_STATE says where the notebook's
files are.
"""
import os
import sys
import time
import histflags

import dash

dirname, proj, argv = sys.argv[1], sys.argv[2], sys.argv[3:]
state = os.environ.get("DASHBOARD_STATE", "/config")
# One implementation of the atomic write, from beside the modules it serves.
write_json = dash.statefile(dirname).write_json
roadmap = dash.load("roadmap", dirname)
roadmap.configure(write_json=write_json, state=state, actor=lambda: dash.account_name(state))
import ids  # noqa: E402  (roadmap.py put its directory on sys.path)
bugs = dash.load("bugs", dirname)
bugs.configure(write_json=write_json, state=state, actor=lambda: dash.account_name(state))
memory = dash.load("memory", dirname)
memory.configure_log(write_json=write_json, state=state, actor=lambda: dash.account_name(state))
findings = dash.load("findings", dirname)
findings.configure(write_json=write_json, state=state)

limit, since, find = histflags.read(argv, "history")

rows = []
# All four views, so "when did anything here mention X" means all of it. The
# findings log is the one nobody wrote: its rows carry no `by`, which reads
# correctly in this column as a blank rather than a name.
# ...and the approval queue's own log (roadmap #27): what was held, and what
# the operator decided: the one place "denied" is written down.
pending = dash.load("pending", dirname)
pending.configure(write_json=write_json, state=state)
# ...and the rules, the design and the wiki, so all six parts of the notebook
# are one search, each change with the id aerie undo takes.
rules = dash.load("rules", dirname)
rules.configure(write_json=write_json, state=state, actor=lambda: dash.account_name(state))
design = dash.load("design", dirname)
design.configure(workspace=os.environ.get("AERIE_WORKSPACE", "/workspace"), state=state, write_json=write_json)
wiki = dash.load("wiki", dirname)
wiki.configure(state=state, workspace=os.environ.get("AERIE_WORKSPACE", "/workspace"), write_json=write_json,
               push_record_fn=lambda p: None, token_helper_fn=lambda p: "", parse_fn=None, config_fn=None, env_fn=None)


class _Wiki:
    """The wiki's commits as the other logs' events: its subject the words."""
    @staticmethod
    def history(p, since=None, find=None):
        try:
            got = wiki.history(p, 100)
        except Exception:                                   # noqa: BLE001 (a space with no wiki)
            return []
        out = [{**e, "text": e.get("what", ""), "act": "commit"} for e in got]
        if since:
            out = [e for e in out if e.get("at", 0) >= since]
        if find:
            out = [e for e in out if find.lower() in e["text"].lower()]
        return out


class _Design:
    @staticmethod
    def history(p, since=None, find=None):
        out = design.history(p)
        if since:
            out = [e for e in out if e.get("at", 0) >= since]
        if find:
            out = [e for e in out if find.lower() in str(e.get("text", "")).lower()]
        return out


for tag, mod in (("roadmap", roadmap), ("bugs", bugs), ("memory", memory), ("rules", rules),
                 ("design", _Design), ("wiki", _Wiki), ("scanner", findings), ("waiting", pending)):
    # The memory log is read as the memories are: the asker's own alone.
    mine = (dash.account_name(state),) if mod is memory else ()
    for e in mod.history(proj, *mine, since=since, find=find):
        rows.append((tag, e))
rows.sort(key=lambda te: -te[1].get("at", 0))
if limit:
    rows = rows[:limit]
if not rows:
    print(f"nothing in {proj}'s notebook matches that")
for tag, e in rows:
    when = time.strftime("%d %b %H:%M", time.localtime(e.get("at", 0)))
    where = (f" step {e['step'] + 1}" + (f" (R{e['sid'][0]}.{e['sid'][1]})" if isinstance(e.get("sid"), list) and len(e["sid"]) == 2 else "")
             + " of") if e.get("step") is not None else ""
    # The tab's own letter on the number, because a merged log is
    # exactly where a bare number could be read against the wrong list.
    kind = tag
    if tag == "waiting":
        # The queue's rows carry which tab and that tab's number.
        k2 = e.get("kind")
        ident = (f" {ids.label(k2, e['number'])}" if e.get("number") is not None
                 and k2 in ids.LETTERS else
                 f" rule {e['number']}" if e.get("number") else "")
    else:
        ident = (f" {ids.label(kind, e['id'])}" if e.get("id") is not None
                 and kind in ids.LETTERS else "")
    if tag == "rules" and e.get("name"):
        ident = f" {e['name']}"
    print(f"  {when}  {tag:>7}  {dash.wrote(e):>6}  {e.get('act', ''):<11}"
          f"{where}{ident}  {e.get('text', '')}" + (f"  [{e['eid']}]" if e.get("eid") else ""))
    if e.get("was"):
        print(f"{'':>41}was: {e['was']}")
    for k in ("why", "note"):
        if e.get(k):
            print(f"{'':>41}{k}: {e[k]}")
    if e.get("approved"):
        print(f"{'':>41}approved by the operator")
