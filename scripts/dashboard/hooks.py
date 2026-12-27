"""What a session's hooks have to say, from a NODE (roadmap #24).

bb-work-note and bb-prompt-relay write this container's /config when they
run here: the overlap notes, the project's chat feed. On a node there is no
/config, so they post the same things to /api/v1/hook with the session's
token, and the same modules write them: `note` (a file the session is about
to edit, with a guess at the symbol; answers who else has it open), `asked`
(what the person typed, into the project feed), `started` (the session
began, and this is the only place that is announced from, since every
session is on a node), `seen` (what the notebook has done since this
session was last told; the answer goes back into the turn the hook is
already in, which is how a session stays current without anybody pressing
a button, roadmap #27), and `turn` and `turn-done` (a prompt about to
start, or a turn over: turns.py).

The house rules ride on the same round trips: a `note`'s
answer carries the named rules the file fires and a `seen`'s the ones the
prompt fires, said whole, with their names so the session's hook can
remember what fired; `guards` is what the Bash guard refuses here; and
`recall` says again, after a summary, the rules a conversation was told.

The account is the token's, never the request's: the server checks the
token and hands verb the account and project it was minted for, and
that is who the note is filed under and who the feed says asked.
"""
import re

import agents
from fields import field

# The server's, handed over by configure(): the account store, the overlap
# notes, the chat feed, the notebook's catch-up and what it had waiting, the
# turn queue and the node registry, and two of the server's own: what a
# session is told it has not seen (session_seen_note) and which node and
# limit its turns count against (turn_scope).
users = None
rules = None
preamble = None
overlap = None
chat = None
roadmap = None
pending = None
turns = None
nodes = None
seen_note = None
repos = None
agent_state = None     # (project, uid, agent, state): another agent's working or waiting
turn_scope = None
# server.asking_set and asking_clear: a session on its permission prompt.
asking_set = None
asking_clear = None
asked = None          # projsessions.asked: what a session was last asked
agent_conv = None     # (project, uid, agent, slot, id): the conversation a session is in
heard_from = None     # (project, uid, agent, slot): a hook of that session spoke
# (project, uid, agent, slot) -> [why]: what changed since the session
# started that its briefing does not know (server.session_behind), which the
# card says to the person and the prompt's notice says to the session.
behind = None


def configure(**deps):
    globals().update(deps)


AGENT_WORD = re.compile(r"[a-z][a-z0-9]{1,15}")


def stale_note(project, uid, agent, slot, told=()):
    """(what to tell a session whose briefing is out of date, the name it is
    remembered by), or ("", []): what changed since it started, once a
    change, with what to do about it."""
    import hashlib                                          # noqa: PLC0415
    try:
        why = list(behind(project, uid, agent, slot) or []) if behind else []
    except Exception:                                       # noqa: BLE001 (a notice is never worth a turn)
        why = []
    if not why:
        return "", []
    key = "behind:" + hashlib.sha256("; ".join(why).encode()).hexdigest()[:12]
    if key in told:
        return "", []
    return ("Your briefing is out of date: " + "; ".join(why) + ". What it says about those may no longer "
            "hold (what this space holds and reads, AerieOS's own rules), so check before acting on it, "
            "tell the person in your reply, and say that Restart under Manage agent starts you with a fresh one."), [key]


def _same_space(project, repo):
    """Whether `repo` is another repository of the space `project` is in."""
    if repos is None:
        return False
    key = repos.key_of(project)
    return bool(key) and repo in (repos.members(key) or [])


def _whose(project, req):
    """The repository a hook's word is about: another one of the session's
    space where the hook names it, else the session's own."""
    repo = str(req.get("repo") or "")
    return repo if repo and repo != project and _same_space(project, repo) else project


def verb(kind, req, me, uid, project):
    """One hook's word for the session `me` names, running as `uid` on
    `project`. (payload, status)."""
    store = users.load()["users"]
    name = next((n for n, u in store.items() if u.get("uid") == uid), "") or uid
    # Which coding agent's session spoke: its hooks say so,
    # Claude's when they do not.
    ag = agents.get(req.get("agent")) if isinstance(req, dict) else None
    # One this controller holds no pack for (its pack taken off while its
    # session ran on) goes by its own word: read as the default, its notes
    # and its turns were written over that agent's.
    word = str(req.get("agent") or "") if isinstance(req, dict) else ""
    agent = ag.id if ag else word if AGENT_WORD.fullmatch(word) else agents.default_id()
    # ...and which of its slots on the project, the first when the
    # hook does not say, as a session from before slots does not.
    slot = req.get("slot") if isinstance(req, dict) else 1
    slot = int(slot) if str(slot).isdigit() and 1 <= int(slot) <= agents.MAX_SLOTS else 1
    # ...and when its launcher started it, which tells it from an earlier
    # session of the same agent in the same slot.
    began = str(req.get("began") or "") if isinstance(req, dict) else ""
    began = began if began.isdigit() and len(began) <= 12 else ""
    # Any hook's word says the session's hooks run (turns.watch).
    if heard_from is not None:
        heard_from(project, uid, agent, slot)
    # A tool's call heard well after its question was asked means it was
    # answered: the mark came off only at the turn's end for an agent whose
    # title does not say it is at work.
    if kind in ("alive", "note") and asking_clear is not None:
        asking_clear(project, uid, agent, slot, older=3)
    if kind == "alive":
        return {"ok": True}, 200
    if kind == "note":
        path = str(req.get("path") or "")[:400]
        if not path:
            return {"error": "a note names a file"}, 400
        # A file in another repository of the session's space (the hook
        # names it) is that repository's: kept among its notes, where a
        # session of it and every other session of the space meet it, and
        # judged by its own rules, never this one's. Kept under the
        # session's own by its path there, it read as this repository's
        # file of that name: two sessions on two files were told of each
        # other, and a session of the other repository of nobody. A name
        # outside the space is not taken.
        judged = _whose(project, req)
        # Keyed by account and agent: a person's Codex session is told
        # of their own Claude session's edits, and named for its agent;
        # and among another repository's notes by the one it is on, which
        # tells it from the same person's session there.
        me_key = overlap.key(uid, agent, slot, home=project if judged != project else "")
        others = overlap.others_touching(judged, me_key, path)
        overlap.note(judged, me_key, path, str(req.get("symbol") or "")[:120])
        by_uid = {u.get("uid"): n for n, u in store.items() if u.get("uid")}
        told = set(req.get("told") or []) if isinstance(req.get("told"), list) else set()
        hit = [r for r in rules.matching(judged, path=path) if r["name"] not in told]
        # ...and which repository that was, for the hook's sentence.
        return {"ok": True, "others": [overlap.said(o, by_uid) for o in others], "under": judged,
                "rules": rules.said(hit, path=path), "names": [r["name"] for r in hit]}, 200
    if kind == "asked":
        text = str(req.get("text") or "").strip()[:800]
        if not text:
            return {"error": "nothing asked"}, 400
        chat.post(project, uid, f"{name} asked: {text}", kind="asked")
        return {"ok": True}, 200
    if kind == "started":
        chat.event(project, uid, f"{name} started a {getattr(agents.get(agent), 'name', agent)} session on {project}"
                                 + (f" ({field(req, 'node')})" if field(req, "node") else ""))
        if asking_clear is not None:
            asking_clear(project, uid, agent, slot)
        if agent_state is not None:
            agent_state(project, uid, agent, "", slot)
        seen_note(project, uid, field(req, "node"), who=me, begin=True, agent=agent, slot=slot, began=began)
        return {"ok": True}, 200
    if kind in ("seen", "turn-done") and asking_clear is not None:
        asking_clear(project, uid, agent, slot)
    if kind == "seen":
        # What this session has not been told about the notebook, and
        # marked told (roadmap #27). The answer rides back into the turn
        # the hook is already in, so nothing is spent on saying it.
        # ...and what the operator decided about anything it had waiting
        # for approval, which is the other half of #27.
        line = " ".join(x for x in (roadmap.catchup(project, uid),
                                    pending.settled_line(project),
                                    seen_note(project, uid, field(req, "node"), who=me, agent=agent, slot=slot, began=began)) if x)
        # ...and the rules the prompt raises, on the trip already being made.
        # ...less the ones this conversation was told already (`told`):
        # each named rule is said once a conversation, and again only
        # after a summary (recall), not on every prompt that names it.
        told = set(req.get("told") or []) if isinstance(req.get("told"), list) else set()
        prompt = str(req.get("prompt") or "")[:20000]
        # ...and what it was asked, for its row's task.
        if asked:
            asked(uid, project, prompt, agent=agent, slot=slot)
        hit = [r for r in rules.matching(project, prompt=prompt) if r["name"] not in told]
        # ...and the open items and bugs the prompt names, the same way.
        related, rnames = preamble.mentioned(project, prompt, told)
        # ...and a briefing gone stale: the card says
        # so to the person, and the session was never told, so it acted on
        # what its briefing said. Said once for each change, as a rule is.
        stale, snames = stale_note(project, uid, agent, slot, told)
        if stale:
            line = " ".join(x for x in (stale, line) if x)
        return {"ok": True, "line": line, "rules": rules.said(hit), "related": related,
                "names": [r["name"] for r in hit] + rnames + snames}, 200
    if kind == "asking":
        # Claude Code waits on its own permission prompt: marked until
        # it works again, its turn ends or it is sent a prompt.
        if asking_set is not None:
            asking_set(project, uid, str(req.get("text") or ""), agent, slot)
        return {"ok": True}, 200
    if kind == "guards":
        return {"ok": True, "guards": rules.guards(project)}, 200
    if kind == "recall":
        names = req.get("names") if isinstance(req.get("names"), list) else []
        return {"ok": True, "rules": rules.said(rules.by_names(_whose(project, req), names[:200]), again=True)}, 200
    if kind in ("turn", "turn-done"):
        # A prompt about to start, or a turn over (turns.py): how many
        # sessions on one node work at once, when an administrator has
        # said. No node to count on, or no limit, and every turn goes.
        # Another agent's session says working and waiting by its turns,
        # which is all it has to say it with.
        if agent_state is not None and getattr(agents.get(agent), "state_from", "hooks") != "title":
            agent_state(project, uid, agent, "working" if kind == "turn" else "waiting", slot)
        # ...and which conversation it is in, with every prompt: one
        # resumed or begun since the last is the one it is in now.
        if kind == "turn" and agent_conv is not None and req.get("conv"):
            agent_conv(project, uid, agent, slot, str(req.get("conv"))[:100])
        scope = turn_scope(project, uid, agent, slot)
        if not scope:
            return {"ok": True, "go": True}, 200
        nid, key, limit, heart, at = scope
        if kind == "turn-done":
            turns.done(nid, key)
            return {"ok": True}, 200
        # A store move on the node: no new turn starts while
        # it waits for the node to go quiet or runs; the session is kept,
        # and its prompt waits with the reason.
        mv = nodes.storage_moving(nid) if nodes is not None else None
        if mv:
            name = (nodes.node(nid) or {}).get("name") or nid
            return {"ok": True, "go": False, "working": [], "ahead": 0, "limit": limit, "node": name,
                    "why": (f"{name} is moving one of its data stores"
                            + (", and waits for its sessions to finish their turns first"
                               if mv["state"] == "waiting" else "")
                            + ". This prompt waits until it is done; your session is kept.")}, 200
        r = turns.ask(nid, key, limit, heart, at)
        if not r["go"]:
            n = nodes.node(nid) or {}
            r["node"] = n.get("name") or nid
        return {"ok": True, **r}, 200
    return {"error": "a hook is note, asked, started, seen, asking, guards, recall, alive, turn or turn-done"}, 400
