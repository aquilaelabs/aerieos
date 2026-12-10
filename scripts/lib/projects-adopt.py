"""Behind `aerie projects adopt FOLDER [--name NAME]` (cmd_projects in bb): a
folder already under the projects share recorded as a project, under
its shown name, as a project AerieOS made is. Refused for a folder that
is not there, or that the registry already knows (live, trashed or deleted
for good: a directory is never handed out twice).

The argument is the dashboard directory; AERIE_ADOPT_DIR and AERIE_ADOPT_NAME are
the folder and the name, DASHBOARD_STATE and WORKSPACE say where.
"""
import os
import re
import sys

import dash
from say import SAY

sys.path.insert(0, sys.argv[1])
import registry  # noqa: E402


ws = os.environ.get("WORKSPACE", "/workspace")
folder, name = os.environ["AERIE_ADOPT_DIR"].strip().strip("/"), os.environ.get("AERIE_ADOPT_NAME", "").strip()
if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", folder):
    sys.exit(f"{SAY} ERROR: {folder!r} is not a folder name under {ws}")
if not os.path.isdir(os.path.join(ws, folder)):
    sys.exit(f"{SAY} ERROR: there is no folder {ws}/{folder}")
state = os.environ.get("DASHBOARD_STATE", "/config")
registry.configure(state=state, workspace=ws, write_json=registry.statefile.write_json)
if registry.get(folder):
    sys.exit(f"{SAY} ERROR: {folder} is a space already, or was one: the registry never hands a folder out twice")
# On a folder that never started this record is its first: stamped, as a
# first start stamps a fresh one, before it is written.
dash.stamp_if_fresh(sys.argv[1], state, dash.fresh_store(sys.argv[1], state))
r = registry.claim(folder, name or folder)
print(f"{folder} is a space, shown as {r['name']} (P{r['id']})")
