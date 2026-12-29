#!/usr/bin/env python3
"""Signing in to Claude, without a terminal in it.

`claude auth login` is interactive: it prints a URL and waits for the code the
browser gives back. That made it look like a job for a terminal, so it got
one: a tmux session behind ttyd behind a tab. Every part of that turned out
to be a place for it to go wrong. ttyd reconnects a dropped socket, so closing
the flow started another; a phone cannot select a wrapped URL out of a canvas,
and a paste into one silently does not arrive, so the code reaching the prompt
empty read as a rejected code; and the tab itself zooms and reflows under a
thumb while you are trying to work in it.

None of that was the sign-in. The sign-in is two lines of text going in
opposite directions, and a program that wants a terminal only wants a pty.

So the pty is held where Claude IS, which is a node: the flow runs there as a
`claude-login` job, its output comes back as that job's log, and the code goes
down on the reply to a log post, the channel `cancel` has always used. What
the operator sees is a link and a text field, which is what a phone is good
at, and it is the same card whichever machine is answering.

The grant the flow makes stays on that machine. Nothing is copied anywhere
(claudegrant.py says why), and this container carries no Claude Code to run a
flow of its own with. So a sign-in is asked for on one node, from that
node's row, and signing out is asked of the same node: `claude auth logout`
there, as a job.
"""
import os
import re
import sqlite3
import sys
import threading
import time

import agents
sys.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))  # the product's names
import product  # noqa: E402

# The words the card waits for where a flow wants a code pasted back.
PROMPT = "Paste code"

# Every coding agent's flow reads the same in its job's log:
# its own screens are driven on the node by
# scripts/lib/login-flow.py from what its row in the agents' table or its
# pack's manifest says of them (signin.flow), and what comes up the log is
# that driver's lines, the link on one, a one-time code on another (the
# person types it on the provider's page, and nothing comes back down), and
# the prompt's words where the flow wants a code pasted back.
FLOW = {"url": re.compile(r"(?<=\[aerieos\] open this link to sign in: )https://[^\s\x1b]+"),
        "code": re.compile(r"\[aerieos\] then enter this code there: ([A-Za-z0-9-]{4,40})"),
        "prompt": PROMPT}


def flow_of(agent):
    """How an agent's flow reads in its job's log, or None for one that
    signs in nowhere the page can run."""
    a = agents.get(agent)
    return FLOW if a is not None and a.signs_in else None


def pastes(agent):
    """Whether the agent's flow wants a code pasted back (a field on the
    card), as against showing one to type on the provider's page."""
    return bool((agents.flow_of(agent) or {}).get("prompt"))


# How long start_on_node() waits for the URL before answering. The flow takes
# about a second to print it once the node picks the job up, and a button that
# returns before then leaves the card saying "starting the sign-in…" until the
# next poll, which is how a link that is ready in a second took fifteen to
# appear. Longer than the local flow's six, because a job has to be handed out
# by the long-poll first.
URL_WAIT = 10

_lock = threading.Lock()
# The flow running for each account, {uid: flow}: each is a job on its own
# node, so two people signing in at once is two jobs, and an account's new
# sign-in replaces only its own.
_flows = {}

# What verb() and take_code() need from the server, set by server.py: the
# node registry a flow runs on, and a session token minted for the account
# the flow signs in.
nodes = None
mint = None

# What a job's pty adds to the driver's lines that is not what they say:
# escapes and carriage returns.
ESCAPES = re.compile(r"\x1b\]8;[^;\x07\x1b]*;[^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b|\r")


def plain(out):
    """A log as it reads on a screen: escapes and carriage returns out."""
    return ESCAPES.sub("", out or "")


def link(out):
    """The flow's link, whole, from the driver's line: it reads the
    program's screen on the node and says the link on one line."""
    m = FLOW["url"].search(plain(out))
    return m.group(0) if m else ""


# What gets removed from a pasted code before it is handed to the flow:
# whitespace of every kind (a wrapped copy brings line breaks, a phone
# keyboard adds a trailing space), control characters, and the zero-width
# marks HTML copy buttons smuggle along. Everything printable stays. This is
# deliberately a strip-list and not an allow-list: two rounds of guessing the
# code's alphabet each refused a real code with advice to copy it again, to an
# operator who had copied it. The code is somebody else's credential format;
# judging it is the flow's job, and the flow says why in its own words.
CODE_JUNK = re.compile(r"[^!-~]+")


class NodeFlow:
    """The same flow, run on a NODE.

    Claude Code is installed where sessions run, and this container
    carries none, so the flow has to happen over there. It is a job of its
    own on the node, under a pty, as that machine's session account; what it
    prints comes back as the job's log and the code goes down on the reply to
    a log post, the channel `cancel` has always used.

    The same three questions the local Flow answers (what is the URL, is it
    asking, did it work) read off the job's log and state instead of a pty
    this process holds. Everything above this line is what the page sees, so
    the card does not know or care which of the two it is talking to.
    """

    def __init__(self, nodes, node_id, job_id, name="", uid="", agent=""):
        self._nodes, self.node, self.job = nodes, node_id, job_id
        self.node_name = name
        self.uid = str(uid or "")          # whose sign-in it is: theirs to type into
        self.agent = agent if flow_of(agent) else agents.default_id()
        self.sent = False
        self.seen_done = 0

    def _log(self):
        j = self._nodes.job(self.job) or {}
        return j, (j.get("log") or "")

    def submit(self, code):
        j, _ = self._log()
        if not j or j.get("state") in ("succeeded", "failed", "canceled"):
            return {"error": "that sign-in is over; start another"}
        r = self._nodes.job_input(self.job, code)
        if r.get("error"):
            return r
        self.sent = True
        return {"ok": True}

    def cancel(self):
        try:
            self._nodes.job_cancel("user:signin", self.job)
        except sqlite3.Error as e:
            print(f"dashboard: signin: cancel of {self.job} not recorded: {e}",
                  file=sys.stderr, flush=True)
        return {"ok": True}

    def state(self):
        j, out = self._log()
        done = (j.get("state") or "") in ("succeeded", "failed", "canceled")
        url = link(out)
        c = FLOW["code"].search(out)
        code = c.group(1) if c else ""
        prompt = PROMPT if pastes(self.agent) else None
        why = ""
        if done and j.get("state") != "succeeded":
            # The last line that says something: never a piece of the link.
            for line in reversed(plain(out).splitlines()):
                line = line.strip()
                if line and not line.startswith("http") and line not in url and not (url and url in line) and (not prompt or prompt not in line):
                    # Without the mark a driver's or a check's line opens with.
                    why = re.sub(rf"^(?:\[{re.escape(product.SLUG)}\]|{product.SAID_RE})\s*", "", line)[-300:]
                    break
            why = why or "the sign-in did not finish"
        return {"running": not done, "url": url,
                # A device flow's code, shown for the person to type on the
                # provider's page; "" for a flow that wants one pasted back.
                "code": code, "agent": self.agent,
                # Whether this flow takes a code back: the card draws the
                # field for one that does and the code to type for one that
                # does not.
                "paste": pastes(self.agent),
                "waiting": bool(prompt and prompt in out) and not self.sent and not done,
                "sent": self.sent and not done,
                "done": done, "ok": j.get("state") == "succeeded",
                # Which node's row draws it: the flow is that machine's.
                "node": self.node,
                "on": self.node_name, "job": self.job, "error": why,
                # When its job started on the node, for the seconds a card
                # still waiting for the link says it has waited.
                "since": int(j.get("started") or j.get("queued") or 0),
                # When it ended, for how long its row may go on saying it
                # is reading the account (state, below).
                "ended": self._ended(j, done)}

    def _ended(self, j, done):
        """When the flow's job ended: the job's own word, else the moment
        this first saw it over."""
        if not done:
            return 0
        if not self.seen_done:
            self.seen_done = int(j.get("ended") or time.time())
        return self.seen_done


# How long a flow that ended signed in stays its row's: the node says whose
# account it is at its next report, seconds later.
READING_S = 90


def start_on_node(nodes, node_id, uid, name="", token="", agent=""):
    """Begin a flow on a node for account `uid`: it replaces that account's
    own, if one was running, and waits a moment for the URL, so the button
    that is already waiting gets the link in its own answer."""
    with _lock:
        old = _flows.get(str(uid))
    if old:
        old.cancel()
    # The token is what lets the flow REPORT what it signed in as: minted
    # for the account and scoped to this node, it is the credential
    # aerie login --flow speaks to the controller with. Without one the flow
    # ended and nobody was told, and the next check signed the node out
    # again as stale (16 Sep).
    a = agents.get(agent) or agents.default()
    if a is None:
        return {"error": "no coding agent is installed to sign in to"}
    r = nodes.job_add("user:signin", {"node": node_id}, agents.LOGIN_JOB,
                      {"uid": str(uid), "timeout": 900, "token": str(token or ""), "agent": a.id})
    if r.get("error"):
        return r
    f = NodeFlow(nodes, node_id, r["job"], name, uid=uid, agent=a.id)
    with _lock:
        _flows[str(uid)] = f
    t0 = time.time()
    while time.time() - t0 < URL_WAIT and not f.state()["url"] \
            and f.state()["running"]:
        time.sleep(0.1)
    return {"ok": True, "job": r["job"], "on": name}




def resume():
    """The flows found again after the controller restarted:
    a sign-in is a job on a node, which the restart did not end, and what
    its page draws is read from that job's log, so each one still going is
    its account's flow again, its link shown and its code taken. They were
    kept in memory alone, and a person half-way through was left with a job
    running on the node and a page that said no sign-in was. The count."""
    if nodes is None:
        return 0
    found = 0
    for j in nodes.jobs_going("user:signin"):
        uid = str(j["spec"].get("uid") or "")
        if not uid or not j["node"]:
            continue
        n = nodes.node(j["node"]) or {}
        f = NodeFlow(nodes, j["node"], j["id"], n.get("name") or "", uid=uid, agent=str(j["spec"].get("agent") or agents.default_id()))
        with _lock:
            # The newest of an account's, as a new sign-in replaces its own.
            _flows[uid] = f
        found += 1
    return found


def submit(code, uid):
    with _lock:
        f = _flows.get(str(uid))
    return f.submit(code) if f else {"error": "no sign-in of yours is running"}


def cancel(uid):
    """Stop this account's flow and forget it. Forgotten at once, not when
    the node reports the job stopped: a node that has gone quiet never does,
    and a flow nobody can finish must not hold the next sign-in back."""
    with _lock:
        f = _flows.pop(str(uid), None)
    if f:
        f.cancel()
    return {"ok": True}


def state(uid):
    """This account's flow as its row draws it: the link a flow prints signs
    somebody in, so it is shown to the person it was started for and nobody
    else."""
    with _lock:
        f = _flows.get(str(uid or ""))
    st = f.state() if f else {"running": False}
    # A flow that ended signed in is the row's for the moment the node takes
    # to say as whom, and no longer: kept, it held the row on "reading the
    # account", with no button, for a sign-in the program then refused or
    # one taken off in a terminal, until the controller was restarted.
    if st.get("done") and st.get("ok") and time.time() - (st.get("ended") or 0) > READING_S:
        with _lock:
            if _flows.get(str(uid or "")) is f:
                _flows.pop(str(uid or ""), None)
        return {"running": False}
    return st


def running(uid):
    """Whether this account has a flow going."""
    return bool(state(uid).get("running"))


# ---- the row's verbs, one call each from the dashboard -------------------------

def cannot(n, agent=""):
    """Why a sign-in or a sign-out cannot run on this node now, or "". A
    node that runs SESSIONS, which is the same test session_target makes:
    the agent is installed for the session account and the login lands in
    a home a session reads, and a node with no session half has neither."""
    a = agents.get(agent) or agents.default()
    if a is None:
        return "no coding agent is installed to sign in to"
    if not n or n.get("kind") != "agent":
        return f"which node? A {a.name} sign-in is made on one node, from its row on the Installed page"
    if n.get("state") != "online":
        return f"{n['name']} is {'paused' if n.get('state') == 'draining' else n.get('state') or 'not online'} and takes no new work: sign in or out there when it takes work again"
    if n.get("live") is False:
        return f"{n['name']} is not answering: sign in or out there when it is back"
    if not ((n.get("reported") or {}).get("session") or {}).get("up"):
        return f"{n['name']} runs no sessions, so there is nowhere for a {a.name} login to live there"
    return ""


def verb(action, node_id, uid, agent=""):
    """Start a sign-in for account `uid` to `agent` on the node named, or
    stop the one that is running, once server.py has said this person may
    and that the node is theirs to see. (payload, status)."""
    if action == "cancel":
        return cancel(uid) | {"signin": state(uid)}, 200
    n = nodes.node(node_id) if nodes is not None and node_id else None
    why = cannot(n, agent)
    if why:
        return {"error": why}, 400
    tok = mint(f"node:{n['id']}", ttl=1800, uid=uid)
    return start_on_node(nodes, n["id"], uid, n["name"], token=tok, agent=agent) | {"signin": state(uid)}, 200


def sign_out(node_id, uid, agent=""):
    """Sign account `uid` out of a coding agent on one node: `claude auth
    logout` there for Claude, `codex logout` for Codex, in that account's
    home, as a job. The credential is that machine's, so that machine is the
    one that lets go of it, and a node that is not answering is asked when
    it is back. (payload, status)."""
    n = nodes.node(node_id) if nodes is not None and node_id else None
    why = cannot(n, agent)
    if why:
        return {"error": why}, 400
    a = agents.get(agent) or agents.default()
    r = nodes.job_add("user:signin", {"node": n["id"]}, agents.LOGOUT_JOB,
                      {"uid": str(uid), "timeout": 120, "agent": a.id})
    if r.get("error"):
        return r, 400
    # A flow that ended signed in here is over with the sign-out: left, its
    # row would go on saying it is signed in and reading the account.
    with _lock:
        f = _flows.get(str(uid))
        st = f.state() if f else {}
        if st.get("done") and st.get("node") == n["id"] and (st.get("agent") or agents.default_id()) == a.id:
            _flows.pop(str(uid), None)
    return {"ok": True, "job": r["job"], "on": n["name"]}, 200


def take_code(code, uid):
    """Hand the code from the browser to the sign-in flow.

    Transport, not judgment. The only property this end owes the pty is
    that a paste is one line of printable text, so the junk a copy brings
    along is stripped rather than refused, and whether what remains is a
    valid code is decided by the flow, whose refusal the card repeats in
    the flow's own words. Two shape checks in a row each turned out to
    refuse a real code (an allow-listed alphabet without base64's `+/=`,
    then the page's own authorize URL glued to the code by its Copy
    button); the only refusals left are the ones that cannot be wrong:
    nothing left to send, or far too much to be a code. (payload,
    status)."""
    # Anything from a URL onward was never part of the code. The page that
    # hands it out sets the authorize URL flush against it, so Copy takes
    # both. A code is base64url and a `#`, with no colon and no slash, so the
    # cut cannot land inside a real one.
    code = re.split(r"https?://", code, maxsplit=1)[0]
    code = CODE_JUNK.sub("", code)
    if not code:
        return {"error": "no code in that paste: copy the "
                         "code itself, not the page's link"}, 400
    if len(code) > 2048:
        return {"error": "that is far too long to be a code; "
                         "copy just the code"}, 400
    r = submit(code, uid)
    r = r | {"signin": state(uid)}
    return r, (400 if r.get("error") else 200)
