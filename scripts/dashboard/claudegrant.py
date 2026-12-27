#!/usr/bin/env python3
"""Which nodes each AerieOS account is signed in to Claude on, and as whom.

**A Claude login belongs to one account on one node.** A person signs in on
each node they want Claude to work on, from that node's row on the Nodes
tab, and signs out there. Nothing carries a login from one machine to
another and the controller holds no credential at all, which is also what
lets this container carry no Claude.

That is not a convenience given up lightly: every failure this has had came
from one OAuth grant living on several machines. A refresh ROTATES the
refresh token, so two copies sign each other out (bug #64), and a node that
was away holds one the server has retired. Claude issues a grant per
login, so a login per machine is the supported shape.

**What the controller keeps is what each node reported**, per AerieOS
account:

    nodes   {node id: {email, plan, at}}: the Anthropic account that node
            says this AerieOS account is signed in as there

It is a report, not a rule: a person may sign one node in to one Anthropic
account and another node in to another, and the row of each says which.
The Users page says when two AerieOS accounts are on one Anthropic
account, since Anthropic's terms allow one person per Claude account.

The other coding agents keep the same record, one file per
agent: what each node reported the account is signed in to ChatGPT (Codex
CLI) or GitHub (Copilot CLI) as there. Every function takes the agent's id,
Claude's when none is named, whose file is where it always was.

Path-pure, like changelog.py: handed the account's home, never resolving one.
"""
import json
import os
import time
from pathlib import Path

import agents

# What logins_of needs from the server, set by server.py: an account's uid
# to its home, where its record is.
home_for = None

MARK = ".bb-grant.json"
MAX_NODES = 64


def _path(home, agent=""):
    """The table's first agent's record where it always was (and the one a
    caller that names no agent means); another agent's beside it, in
    the account's own .claude. Not under .config: on the controller that is
    one of the box's shared dotfiles (AERIE_SHARED_DOTFILES), so every account
    read and wrote one file, and a node's report that a second account had
    no Codex login took the first one's away."""
    if agent in ("", agents.default_id()):
        return Path(home) / ".claude" / MARK
    return Path(home) / ".claude" / f".bb-grant-{agent}.json"


def sealed_on(tokseal, uid, agent=""):
    """Whether a node's census (its reported tokseal) holds this account's
    sealed sign-in to `agent`. Such a seal is a sign-in there, which the
    next terminal opens again, whatever a check that could not see it
    said; only a sign-out takes it away."""
    sealed = (tokseal or {}).get("sealed") if isinstance(tokseal, dict) else None
    mine = sealed.get(str(uid or "")) if isinstance(sealed, dict) else None
    return bool(uid) and isinstance(mine, dict) and isinstance(mine.get(agent or agents.default_id()), dict)


def rev(home):
    """A number that moves when a node reports this account's sign-in to any
    coding agent, or that it is gone: the newest of the account's records.
    The page re-reads on it (a sign-in finished on
    the node and the page said so only after a reload)."""
    if not home:
        return 0
    try:
        return max((x.stat().st_mtime_ns for x in (Path(home) / ".claude").glob(".bb-grant*.json")), default=0)
    except OSError:
        return 0


def _read(home, agent=""):
    try:
        d = json.loads(_path(home, agent).read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _write(home, d, agent=""):
    p = _path(home, agent)
    p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".new")
    tmp.write_text(json.dumps(d))
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def nodes_of(home, agent=""):
    """{node id: {email, plan, at}}: every node that reports this account
    signed in, which is what the node rows and the project rows draw."""
    if not home:
        return {}
    d = _read(home, agent)
    on = d.get("nodes")
    # A record from when the plan was the account's carries it beside the
    # nodes: read from there once, and each node's next report writes its own.
    # ...and `refused` where the agent's own program, asked with the sign-in
    # open, said it is not signed in: the files still name the account, and
    # the provider no longer takes what they hold.
    return {str(k): {"email": str(v.get("email") or ""),
                     "plan": str(v.get("plan") or d.get("plan") or ""),
                     "at": int(v.get("at") or 0),
                     **({"refused": True} if v.get("refused") else {})}
            for k, v in (on.items() if isinstance(on, dict) else [])
            if isinstance(v, dict) and v.get("email")}


def on(home, node_id, agent=""):
    """What this account is signed in as on one node: {email, plan, at}, or
    {} when that node reports no login of theirs."""
    return nodes_of(home, agent).get(str(node_id or ""), {})


def report(home, node_id, email, plan="", signed_in=True, agent="", program="", kept_at=0):
    """A node saying what this account is signed in as there, or that it is
    not. {ok, plan} or {error}. An empty plan leaves a stored one be, and
    the answer carries what is stored: the plan is asked of Claude Code only
    when the controller has none, which is once after a sign-in.

    `program` is the agent's own program's word where it was asked with
    the sign-in open: "no" marks the node's sign-in refused (the files name
    an account the provider no longer takes), kept with when the sign-in's
    file was last written (`kept_at`); "yes" takes the mark off. A report
    read from the files alone says nothing of it either way, so the mark
    stands until the program says yes or the file is written again (a new
    sign-in), and the answer says `refused` while it does."""
    if not home:
        return {"error": "this account has no home here"}
    if not node_id:
        return {"error": "a report says which node it is from"}
    d = _read(home, agent)
    rows = d.get("nodes") if isinstance(d.get("nodes"), dict) else {}
    email = " ".join(str(email or "").split())[:120]
    if not signed_in:
        # Said on every terminal's connection, for every agent: a node that
        # was not signed in is not written again.
        if str(node_id) not in rows:
            return {"ok": True}
        rows.pop(str(node_id), None)
        _write(home, {"nodes": rows}, agent)
        return {"ok": True}
    if not email:
        return {"error": "a node reporting a sign-in says which account"}
    was = rows.get(str(node_id)) if isinstance(rows.get(str(node_id)), dict) else {}
    # Another Anthropic account on the same node is another sign-in, and its
    # plan is not the last one's.
    kept = str(was.get("plan") or d.get("plan") or "") if str(was.get("email") or "").lower() == email.lower() else ""
    row = {"email": email, "plan": " ".join(str(plan or "").split())[:40] or kept,
           "at": int(time.time())}
    kept_at = kept_at if isinstance(kept_at, int) and kept_at > 0 else 0
    same = str(was.get("email") or "").lower() == email.lower()
    if program == "no":
        row["refused"] = kept_at or int(was.get("refused") or 0) or 1
    elif program != "yes" and same and was.get("refused") and not (kept_at and kept_at > int(was["refused"])):
        row["refused"] = int(was["refused"])
    rows[str(node_id)] = row
    _write(home, {"nodes": dict(list(rows.items())[:MAX_NODES])}, agent)
    return {"ok": True, "plan": row["plan"], **({"refused": True} if row.get("refused") else {})}


def accepted(home, node_id, agent=""):
    """A sign-in made on a node just took (its job succeeded there): the
    mark a refusal left on that node's row comes off. The node's reports say
    the same account as before, which the heartbeat reads as no news, so
    left to them the mark stood and the row went on reading the account
    after every new sign-in. Whether a mark came off."""
    if not home or not node_id:
        return False
    d = _read(home, agent)
    rows = d.get("nodes") if isinstance(d.get("nodes"), dict) else {}
    row = rows.get(str(node_id))
    if not isinstance(row, dict) or not row.get("refused"):
        return False
    row.pop("refused", None)
    row["at"] = int(time.time())
    _write(home, {"nodes": rows}, agent)
    return True


def emails_of(home):
    """{agent id: "a@x, b@y"}: the accounts each live coding agent is signed
    in as on any node, for whoever is shown them (People, Profile), an agent
    with none left out (a ChatGPT sign-in read as no login at all)."""
    out = {}
    for a in agents.live():
        emails = sorted({v["email"] for v in nodes_of(home, a.id).values() if v.get("email")}, key=str.lower)
        if emails:
            out[a.id] = ", ".join(emails)
    return out


def logins_of(rows):
    """Which accounts each AerieOS account is signed in to a coding agent
    as, on any node, and whether two of them share one, for the Users page.

    From the record, not from a credential: no login lives on this container,
    and what it keeps instead is what each node reported.

    A provider's terms commonly allow one person per account, so two
    AerieOS accounts on one login of an agent is said on the row rather
    than left for somebody to work out: `shared_with`, {agent: [names]}.
    The agent a record that names none is for is also said in the two
    fields a row had before every agent had a sign-in (claude,
    claude_shared_with).
    """
    out = []
    for u in rows:
        home = home_for(u.get("uid", "")) or os.environ.get("BUILDER_HOME", str(Path.home()))
        emails = sorted({v["email"] for v in nodes_of(home).values()}, key=str.lower)
        by = {a.id: {v["email"].lower() for v in nodes_of(home, a.id).values() if v.get("email")} for a in agents.rows()}
        out.append(u | {"claude": ", ".join(emails), "agents": emails_of(home), "_emails": {e.lower() for e in emails}, "_by": by})
    for u in out:
        u["claude_shared_with"] = [o["name"] for o in out
                                   if o["name"] != u["name"] and o["_emails"] & u["_emails"]]
        shared = {a: [o["name"] for o in out if o["name"] != u["name"] and o["_by"].get(a, set()) & mine]
                  for a, mine in u["_by"].items() if mine}
        u["shared_with"] = {a: names for a, names in shared.items() if names}
    for u in out:
        del u["_emails"], u["_by"]
    return out
