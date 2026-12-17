"""Behind `aerie login --check` (claude_login_check in aerie): is this
account signed in to each coding agent on this machine, and as whom, told
to the controller.

One sentence an agent, going up, and no secret in it: "signed in here as
X", or "not signed in here". The login itself stays on this machine, which
signed in for itself and is the one that signs out. Never fatal, and quiet:
bb-tty runs this on every connection.

Every agent's sign-in is read by the readers `aerie login --list` uses,
from what its row or its pack says of it: the heartbeat carries them too,
but a sign-in made in a job or a terminal is said at once.

Arguments: `--loud` for the interactive verb, or nothing; then the agent
whose flow just ran (the table's first where none is named), which is the
one the loud lines are about. The session's auth header is bbapi's own
(AERIE_AUTH_HEADER, from api_py in aerie); HOME and AERIE_NODE are the machine's,
and AERIE_NODE_ID its id as bb-tty was told it.
"""
import json
import os
import shutil
import subprocess
import sys

import agentids
import bbapi
import dash
from say import SAY


loud = len(sys.argv) > 1 and sys.argv[1] == "--loud"
# The agent a call that names none is about, and the one the controller
# reads a report that names none as (agentids.first).
FIRST = agentids.first()
FOR = (sys.argv[2] if len(sys.argv) > 2 else "") or FIRST
NODE = os.environ.get("AERIE_NODE", "this node")
# Which machine this is, by id: a project may work on several nodes, and the
# controller believes the one named only when it is one of the project's.
NODE_ID = os.environ.get("AERIE_NODE_ID", "")


def say(msg):
    print(f"{SAY} {msg}")


def warn(msg):
    print(f"{SAY} WARN: {msg}", file=sys.stderr)


def readers():
    """login-list.py, which holds the one reading of every agent's sign-in
    (who_of): the files are read as `aerie login --list` reads them."""
    return dash.load_path("login_list", os.path.join(os.path.dirname(os.path.abspath(__file__)), "login-list.py"))


def whoami(ll, agent, a):
    """(signed in here, as whom, the plan): read from the FILES, not by
    asking the agent's program.

    This runs on every connection, and a status verb puts one more process
    on the one credentials file an account has. An agent that refreshes its
    sign-in locks that file, because a refresh rotates the refresh token;
    two sessions of one account already contend, and the loser's turn
    fails. `aerie login --list` has read these same facts out of the files
    since it was written, for exactly this reason, and this is that reader.

    What this CANNOT see is a credential the server has since refused,
    because no file records that; it surfaces the moment a session runs,
    and is a rarer thing than the failed turns asking cost. (None, why, "")
    for a sign-in that could not be read: unread is not signed out.
    """
    said = (agentids.row(agent).get("launch") or {}).get("signed_in") or {}
    # Where a row says so, its program being HERE is part of the question,
    # and reading files does not answer that by itself: a home kept after an
    # uninstall would otherwise report a login this machine cannot use.
    if said.get("here") and not shutil.which(str(agentids.row(agent).get("command") or agent)):
        return False, "", ""
    home = os.environ.get("HOME") or ""
    got = ll.who_of(home, agent, a) if home else None
    if got and got.get("error"):
        return None, str(got["error"]), ""
    email = str((got or {}).get("email") or "")
    return bool(email), email, str((got or {}).get("plan") or "")


def plan_now(agent):
    """The plan, for an agent whose files do not carry it in the form the
    row shows and whose row names the field of its status verb's answer
    that does (launch.signed_in.plan).

    Asked of its program, but only when the CONTROLLER has none for this
    machine, which is once after a sign-in: every prompt in between touches
    no credential. An empty plan never overwrites a stored one, so a
    failure here loses nothing.
    """
    said = (agentids.row(agent).get("launch") or {}).get("signed_in") or {}
    if not (said.get("plan") and said.get("status")):
        return ""
    try:
        r = subprocess.run([str(w) for w in said["status"]], capture_output=True, text=True, timeout=20, check=False)
        return str(json.loads(r.stdout).get(str(said["plan"])) or "")[:40] if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError):
        return ""


def kept_at(agent, a):
    """When the file this agent's sign-in is kept in was last written, in
    whole seconds, or 0 where there is none to read (sealed and shut)."""
    row = agentids.row(agent)
    kept = str(((row.get("signin") or a.get("signin") or {}).get("flow") or {}).get("kept") or (row.get("signin") or {}).get("file") or "")
    try:
        return int(os.stat(os.path.join(os.environ.get("HOME") or "", kept)).st_mtime) if kept else 0
    except OSError:
        return 0


def program_says(agent):
    """The agent's own program's word on whether it is signed in (its row's
    launch.signed_in.status), True or False; None where it has no such verb
    or could not be asked."""
    said = (agentids.row(agent).get("launch") or {}).get("signed_in") or {}
    if not said.get("status"):
        return None
    try:
        r = subprocess.run([str(w) for w in said["status"]], capture_output=True, text=True, timeout=20, check=False, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    out = (r.stdout or "") + (r.stderr or "")
    if said.get("out_squeezed"):
        return str(said["out_squeezed"]) not in "".join(out.split())
    if said.get("out_starts"):
        return not out.strip().lower().startswith(str(said["out_starts"]).lower())
    return r.returncode == 0


def tell(ll, agent, a):
    """One agent's sign-in here said to the controller, signed in or not,
    and to the person where this call is loud and about it. Whether it is
    signed in, None for unread."""
    name = str(agentids.row(agent).get("name") or a.get("name") or agent)
    about = loud and agent == FOR
    # A report that names no agent is the first's, as it was before any
    # other had one.
    which = {} if agent == FIRST else {"agent": agent}
    here, mine, plan = whoami(ll, agent, a)
    if here is None:
        if about:
            warn(f"could not read this machine's {name} login: {mine}")
        return None
    if not here:
        if about:
            product = str(agentids.row(agent).get("product") or name)
            say(f"{name} is not signed in on {NODE}: Sign in on {product}'s row of the Installed page, with this node picked, runs the flow here")
        # Tell the controller this machine is not one of the signed-in ones,
        # so its row stops naming it.
        bbapi.call("/api/v1/claude-login", {**which, "signed_in": False, "node": NODE_ID})
        return False
    # What the agent's own program said, where the launcher just asked it
    # with the sign-in open (AERIE_LOGIN_REFUSED names the agent it said no
    # for), and when the file the sign-in is kept in was last written: a
    # sign-in the provider has stopped taking is still in the files.
    more = {"kept_at": kept_at(agent, a)}
    if agent == os.environ.get("AERIE_LOGIN_REFUSED", ""):
        more["program"] = "no"
    w = bbapi.call("/api/v1/claude-login", {**which, "email": mine, "plan": plan, "signed_in": True, "node": NODE_ID, **more})
    # Marked refused there, and not by this call: the program is asked once,
    # and its yes takes the mark off (a provider that refused for a moment).
    if w.get("refused") and "program" not in more and program_says(agent) is True:
        w = bbapi.call("/api/v1/claude-login", {**which, "email": mine, "plan": plan, "signed_in": True, "node": NODE_ID, **more, "program": "yes"})
    if w.get("error"):
        if about:
            warn(f"could not tell the controller about this machine's {name} login: {w['error']}")
        return True
    if not plan and not str(w.get("plan") or ""):
        plan = plan_now(agent)
        if plan:
            bbapi.call("/api/v1/claude-login", {**which, "email": mine, "plan": plan, "signed_in": True, "node": NODE_ID})
    plan = plan or str(w.get("plan") or "")
    if about:
        say(f"{name} signed in on {NODE} as {mine}" + (f" · {plan}" if plan else ""))
    return True


def main():
    ll = readers()
    rows = ll.signins()
    for agent in sorted(rows, key=lambda k: (k == FIRST, k)):
        tell(ll, agent, rows[agent])


main()
sys.exit(0)
