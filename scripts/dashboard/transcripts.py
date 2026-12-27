"""A session's conversation as a text a person can keep: what they said,
what Claude said, every command it ran and what came back, from the
transcript Claude Code writes as it goes.

Claude Code keeps one .jsonl per session under the account's projects
directory on the share (/workspace/.claude/<uid>/projects/<slug>/, the
working directory's path with its slashes turned to dashes: common.sh's
claude_projects_link), which is why the controller can read a node's
sessions here. This lists an account's own, newest first, and renders one
as plain text: a turn a line, the tool calls with their command and the
whole of what the tool answered, so `aerie roadmap` and its reply are in it
as they were. Claude's private reasoning is not conversation and is left
out. A notebook's Sessions view offers each to resume, read, download,
delete, or make visible to every session on the project (shared);
otherwise only the account's own.

Every conversation is archived: the hourly sweep gives its file a second
name where no agent's own cleanup looks (archive()), so it is still there
to read and resume when the original has gone. A person gives one a label
and a note, kept here and not in the agent's file, and marks one Kept, a
pin the archive's trimming to its size (trim(), the controller's
Conversations setting) never takes.
"""
import contextlib
import json
import re
import os
import shutil
import threading
import time

import agents
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

WORKSPACE = Path("/workspace")
WORKTREES = WORKSPACE / ".worktrees"
# root_for(uid): the account's ~/.claude/projects, which is its directory
# on the share (server.home_for through lib/common.sh's user_home).
root_for = None
MAX_LIST = 60
# The most text one download carries: past this it says so and stops, since
# a person wants a file that opens. A day-long session's transcript runs to
# hundreds of megabytes on disk (the briefing rides on every turn) and
# renders to a tenth of that in a couple of seconds, so this is a fence,
# not a limit anybody meets.
MAX_OUT = 256 * 1024 * 1024


# The conversations made visible to every session on their project:
# {project: {session id: {"uid": whose, "at": when}}}, in the state directory
# (a file absent is none made visible, so no migration brought it).
SHARED = None
write_json = None
_shared_lock = threading.Lock()
# A conversation written to this recently is a session still going: not
# deleted under it.
BUSY_S = 120


# What a person says of their own conversations: {uid: {project:
# {session id: {"label", "note", "kept", "at"}}}}, in the state directory
# (a file absent is none said). A label is a line, a note a few.
NOTES = None
_notes_lock = threading.Lock()
LABEL_MAX, NOTE_MAX = 60, 500


def configure(*, workspace, root_for, state=None, write_json=None):
    globals().update(WORKSPACE=Path(workspace), WORKTREES=Path(workspace) / ".worktrees",
                     root_for=root_for)
    if state is not None:
        globals().update(SHARED=Path(state) / "transcripts-shared.json", NOTES=Path(state) / "conversations.json",
                         write_json=write_json)


def _shared_all():
    try:
        with open(SHARED) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def shared(project):
    """{session id: owner uid} for the conversations on the project made
    visible to every session there."""
    return {sid: str(v.get("uid") or "") for sid, v in (_shared_all().get(project) or {}).items()
            if isinstance(v, dict) and v.get("uid")}


def owner_of(uid, project, sid):
    """Whose conversation `sid` is, as `uid` may read it: its own, or one
    another account made visible on the project; None when neither."""
    if _find(uid, project, sid) is not None:
        return uid
    o = shared(project).get(sid or "")
    return o if o and _find(o, project, sid) is not None else None


def set_shared(uid, project, sid, on):
    """Make one of the account's own conversations visible to every session
    on the project, or private again. (payload, status)."""
    if _find(uid, project, sid) is None:
        return {"error": "no such conversation of yours"}, 404
    with _shared_lock:
        d = _shared_all()
        p = d.setdefault(project, {})
        if on:
            p[sid] = {"uid": uid, "at": int(time.time())}
        else:
            p.pop(sid, None)
            if not p:
                d.pop(project, None)
        write_json(SHARED, d)
    return {"ok": True, "shared": bool(on)}, 200


def _notes_all():
    try:
        with open(NOTES) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def notes_of(uid, project):
    """{session id: {label, note, kept}} for what this account said of its
    conversations on the project."""
    got = ((_notes_all().get(uid) or {}).get(project) or {}) if NOTES is not None else {}
    return {sid: {"label": str(v.get("label") or ""), "note": str(v.get("note") or ""), "kept": v.get("kept") is True}
            for sid, v in got.items() if isinstance(v, dict)}


def _kept_dir(uid, project):
    """Where this account's archive of its conversations on the project is:
    beside the folder the agents really write in, where no agent's own
    cleanup looks. Resolved, since the projects folder is often a link onto
    the share: beside the link it was on another filesystem, where no hard
    link can be made, and every conversation was archived as a whole copy."""
    return Path(root_for(uid)).resolve().parent / "kept" / project


def _kept_was(uid, project):
    """Where the archive was before (beside the projects folder's link), when
    that is another place: what is there is moved by archive()."""
    was = Path(root_for(uid)).parent / "kept" / project
    return None if was == _kept_dir(uid, project) else was


def _move_kept(uid, project):
    """What the archive held at its earlier place moved to its own, one file
    at a time (a copy where the two are on different filesystems), so a
    conversation is never in neither; one already at the new place is the
    one kept. The count moved."""
    was = _kept_was(uid, project)
    if was is None or not was.is_dir():
        return 0
    n = 0
    for f in was.glob("*/*.jsonl"):
        dest = _kept_dir(uid, project) / f.parent.name / f.name
        try:
            if not dest.exists():
                dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                tmp = dest.with_name(f".{dest.name}.new")
                shutil.copy2(f, tmp)
                os.replace(tmp, dest)
                n += 1
            f.unlink()
        except OSError:
            continue
    for d in sorted(was.glob("*"), reverse=True):
        with contextlib.suppress(OSError):
            d.rmdir()
    with contextlib.suppress(OSError):
        was.rmdir()
    return n


def _kept_find(uid, project, sid):
    for base in (_kept_dir(uid, project), _kept_was(uid, project)):
        for agent in (OWN_AGENT, *others()) if base is not None else ():
            f = base / agent / f"{sid}.jsonl"
            if f.is_file():
                return f
    return None


def _keep(f, dest):
    """`dest` made a second name for the conversation's file `f`: a hard
    link where the share allows one, which stays current as the agent writes
    and outlives the first name's removal, and a copy where it does not."""
    with contextlib.suppress(OSError):
        if dest.samefile(f):
            return
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.name}.new")
    with contextlib.suppress(OSError):
        tmp.unlink()
    try:
        os.link(f, tmp)
    except OSError:
        shutil.copy2(f, tmp)
    os.replace(tmp, dest)


def _kept_current(f, dest):
    """A kept copy brought up to its original where the two are no longer
    one file (the agent wrote a new one in its place) and the original is
    the newer; never the other way, and never an error a listing would say."""
    with contextlib.suppress(OSError):
        if not dest.samefile(f) and f.stat().st_mtime > dest.stat().st_mtime:
            _keep(f, dest)


def archive(uid, project):
    """Every conversation of this account's on the project given its second
    name in the archive (the kept folder), whether or not a person marked it:
    a hard link, which costs nothing while the agent's own file is there and
    outlives the agent's own cleanup of it (Claude Code removes its own after
    30 days unless told otherwise), brought up to the original where the
    agent wrote a new file in its place. The count newly archived."""
    n = 0
    _move_kept(uid, project)
    base = _kept_dir(uid, project)
    for f, agent in _files(uid, project):
        dest = base / agent / f"{f.stem}.jsonl"
        try:
            if f.stat().st_size == 0:
                continue
            if dest.exists():
                # A copy (moved from the archive's earlier place, or made
                # where no link could be) of a file the agent still has, no
                # newer than it: made the link it can be, so it costs nothing.
                if not dest.samefile(f) and f.stat().st_mtime >= dest.stat().st_mtime:
                    _keep(f, dest)
                continue
            _keep(f, dest)
            n += 1
        except OSError:
            continue
    return n


def archive_all(uids, projects):
    """archive() for every account on every project, from the hourly sweep:
    each account's own folders only, so pairing every account with every
    project reaches no one else's. The count newly archived."""
    n = 0
    for uid in uids:
        for project in projects:
            try:
                n += archive(uid, project)
            except OSError:
                continue
    return n


def _archived(uid, project):
    """(sid, file) for each conversation in the account's archive on the
    project."""
    found, seen = [], set()
    for base in (_kept_dir(uid, project), _kept_was(uid, project)):
        try:
            got = list(base.glob("*/*.jsonl")) if base is not None else []
        except OSError:
            continue
        for f in got:
            if f.is_file() and not f.name.startswith(".") and f.stem not in seen:
                seen.add(f.stem)
                found.append((f.stem, f))
    return found


def trim(uid, projects, budget_gb, floor_days, now=None):
    """The account's archive brought under its size: what it costs is the
    conversations whose agent no longer has them (one whose agent's file is
    still there is a second name for it and costs nothing, or a copy the
    next sweep would only make again), and past `budget_gb` the oldest of
    those go first, never a kept one and never one written in the last
    `floor_days`. 0 GB trims nothing. The count let go."""
    if not budget_gb or budget_gb <= 0:
        return 0
    now = time.time() if now is None else now
    used, cand = 0, []
    for project in projects:
        live = {f.stem for f, _a in _files(uid, project)}
        pins = {sid for sid, m in notes_of(uid, project).items() if m.get("kept")}
        for sid, f in _archived(uid, project):
            try:
                st = f.stat()
            except OSError:
                continue
            if sid in live:
                continue
            used += st.st_size
            if sid in pins or now - st.st_mtime < floor_days * 86400:
                continue
            cand.append((st.st_mtime, st.st_size, project, sid, f))
    budget = budget_gb * 1024 ** 3
    gone = 0
    for _m, size, project, sid, f in sorted(cand, key=lambda c: c[0]):
        if used <= budget:
            break
        try:
            f.unlink()
        except OSError:
            continue
        used -= size
        gone += 1
        if NOTES is not None:
            _forget(uid, project, sid)
        if SHARED is not None:
            with _shared_lock:
                d = _shared_all()
                if sid in (d.get(project) or {}):
                    d[project].pop(sid, None)
                    if not d[project]:
                        d.pop(project, None)
                    write_json(SHARED, d)
    return gone


def trim_all(uids, projects, budget_gb, floor_days):
    """trim() for every account, from the hourly sweep after archive_all."""
    n = 0
    for uid in uids:
        try:
            n += trim(uid, projects, budget_gb, floor_days)
        except OSError:
            continue
    return n


def annotate(uid, project, sid, label=None, note=None, kept=None):
    """Say something of one of the account's own conversations: its label,
    its note, or whether it is kept; what is None is left as it was.
    (payload, status)."""
    f = _find(uid, project, sid)
    if f is None:
        return {"error": "no such conversation of yours"}, 404
    with _notes_lock:
        d = _notes_all()
        rec = dict(((d.get(uid) or {}).get(project) or {}).get(sid) or {})
        if label is not None:
            rec["label"] = " ".join(str(label).split())[:LABEL_MAX]
        if note is not None:
            rec["note"] = re.sub(r"[\x00-\x09\x0b-\x1f\x7f]", " ", str(note)).strip()[:NOTE_MAX]
        if kept is not None:
            # Every conversation is archived (archive()); kept is a pin on
            # top of that, never undone by the archive's own trimming, and
            # taking it off leaves the archived copy where it is.
            if kept:
                try:
                    _keep(f, _kept_dir(uid, project) / agent_of(f) / f"{sid}.jsonl")
                except OSError as e:
                    return {"error": f"could not keep it: {e.strerror}"}, 500
            rec["kept"] = bool(kept)
        rec = {k: v for k, v in rec.items() if v and k in ("label", "note", "kept")}
        mine_ = d.setdefault(uid, {}).setdefault(project, {})
        if rec:
            mine_[sid] = dict(rec, at=int(time.time()))
        else:
            mine_.pop(sid, None)
        if not mine_:
            d[uid].pop(project, None)
        if not d[uid]:
            d.pop(uid, None)
        write_json(NOTES, d)
    return {"ok": True, "label": rec.get("label", ""), "note": rec.get("note", ""), "kept": rec.get("kept") is True}, 200


def _forget(uid, project, sid):
    """What was said of a conversation, gone with it."""
    with _notes_lock:
        d = _notes_all()
        if sid in ((d.get(uid) or {}).get(project) or {}):
            d[uid][project].pop(sid, None)
            if not d[uid][project]:
                d[uid].pop(project, None)
            if not d[uid]:
                d.pop(uid, None)
            write_json(NOTES, d)


def delete(uid, project, sid):
    """Remove one of the account's own conversations, its kept copy, what
    was said of it and its visibility with it. One still being written (a
    session going) is refused: its session would write it again. (payload,
    status)."""
    f = _find(uid, project, sid)
    if f is None:
        return {"error": "no such conversation of yours"}, 404
    try:
        if time.time() - f.stat().st_mtime < BUSY_S:
            return {"error": "a session is still writing this conversation: end it first"}, 409
        os.unlink(f)
        held = _kept_find(uid, project, sid)
        if held is not None:
            os.unlink(held)
    except OSError as e:
        return {"error": f"could not remove it: {e.strerror}"}, 500
    if NOTES is not None:
        _forget(uid, project, sid)
    with _shared_lock:
        d = _shared_all()
        if sid in (d.get(project) or {}):
            d[project].pop(sid, None)
            if not d[project]:
                d.pop(project, None)
            write_json(SHARED, d)
    return {"ok": True}, 200


def visible(uid, project, name_of=lambda u: u):
    """Other accounts' conversations on the project made visible to every
    session there, newest first, each with whose it is."""
    rows = []
    for sid, o in shared(project).items():
        if o == uid:
            continue
        f = _find(o, project, sid)
        if f is None:
            continue
        try:
            st = f.stat()
        except OSError:
            continue
        # ...each marked with its agent, as the account's own rows are.
        # ...and under the label its person gave it, where they gave one.
        rows.append({"project": project, "id": sid, "at": int(st.st_mtime), "bytes": st.st_size,
                     "first": _first_prompt(f), "by": name_of(o), "agent": agent_of(f), "agent_name": _name(agent_of(f)),
                     "label": (notes_of(o, project).get(sid) or {}).get("label", "")})
    rows.sort(key=lambda r: r["at"], reverse=True)
    return rows[:MAX_LIST]


def _slug(path):
    return str(path).replace("/", "-")


# The coding agents beside Claude whose conversations are kept here too:
# each session's own log, copied at the end of every turn by
# its Stop hook (bb-agent-hook) into an <agent>/ folder of the transcripts
# folder of the tree it works in, so the share and claudesync carry it
# exactly as they carry Claude Code's.
# Read from the agents' rows, so a new agent is not a second list to keep.
# The one a record that names no agent is read as is the one whose
# program's own folder the transcripts folder is: its conversations lie in
# it, every other agent's in a folder under it by the agent's id.
OWN_AGENT = agents.UNNAMED


def others():
    """Every other agent whose conversations are read here: one whose
    manifest says the shape of log its program writes (agent.log). One
    that does not say is passed over: a log nothing here can read is not
    listed as a conversation with nothing in it. Read at each use, since a
    pack is added and removed while this runs."""
    return tuple(a.id for a in agents.rows() if a.id != OWN_AGENT and a.row.get("log"))
# Who a turn is by, in turns()'s shape, when it is the agent's, whichever
# agent: the word a record stores for a session (agents.SESSION_WORD).
AGENT = agents.SESSION_WORD


def _name(agent):
    """The agent as a person reads it, by its row; its id where it has none."""
    a = agents.get(agent)
    return a.name if a else str(agent or "")


# The shape the reader below reads: a line a message, its content in blocks.
# The shape's own word, as a pack's manifest says it (agent.log), and not
# "whatever the unnamed agent's row says": with that agent not installed
# its row is not here to ask, and every other shape was then taken for it.
OWN_LOG = "messages"


def _own_shape(path):
    """Whether a conversation's log is in the shape the reader below reads
    (OWN_LOG), whichever agent wrote it; every other shape is read by
    _agent_turns."""
    return _log(agent_of(path)) == OWN_LOG


def _log(agent):
    """The shape of the conversation log this agent's program writes, as its
    row says (agents.py `log`). One with no row here: the unnamed agent's
    is the reader's own shape, as its logs were before any pack said so;
    any other's is read as events."""
    a = agents.get(agent)
    return a.log if a else OWN_LOG if agent in ("", OWN_AGENT) else "events"


def _dirs(uid, project):
    """Where this account's sessions on the project wrote: the project's
    own tree, the account's worktree of it, and each other agent's worktree
    of the account's, each also under the name Claude Code itself
    gives a tree's folder (every character not a letter or a digit a dash),
    which is the one another agent's log is kept under."""
    return list(_trees(uid, project))


def _trees(uid, project):
    """{folder: slot} for the same: each folder this account's sessions on
    the project wrote under, with the slot of the session whose tree it is
    named for (1 for the space's own tree and the account's first)."""
    base = Path(root_for(uid))
    # Worked out once an account, space and root: a status
    # read asked it a dozen times, and the list's own membership test
    # compared every path with every other, some five thousand a call.
    mine = others()
    key = (str(base), str(WORKSPACE), uid, project, mine)
    got = _dirs_kept.get(key)
    if got is not None:
        return got
    out = {}
    # ...and each slot's past the first: u_x-2, u_x-codex-2.
    firsts = [uid, *(f"{uid}-{a}" for a in mine)]
    trees = [(WORKSPACE / project, 1), *((WORKTREES / project / t, 1) for t in firsts)]
    trees += [(WORKTREES / project / f"{t}-{n}", n) for t in firsts for n in range(2, agents.MAX_SLOTS + 1)]
    for p, slot in trees:
        for name in (_slug(p), re.sub(r"[^A-Za-z0-9]", "-", str(p))):
            out.setdefault(base / name, slot)
    if len(_dirs_kept) > 4096:
        _dirs_kept.clear()
    _dirs_kept[key] = out
    return out


_dirs_kept = {}


def _files(uid, project):
    """Every conversation of this account's on the project: (file, agent)."""
    for d in _dirs(uid, project):
        for sub, agent in ((d, OWN_AGENT), *((d / a, a) for a in others())):
            try:
                found = [f for f in sub.glob("*.jsonl") if f.is_file()]
            except OSError:
                continue
            for f in found:
                # Claude Code's older layout kept each subagent's log beside
                # the sessions as agent-<id>.jsonl: a part of a conversation,
                # never one to list or resume.
                if agent == OWN_AGENT and f.name.startswith("agent-"):
                    continue
                yield f, agent


def _slot(uid, project, f, agent):
    """The slot of the session whose tree this conversation's file is kept
    under: its folder's, an agent's own folder being one below it."""
    return _trees(uid, project).get(f.parent if agent == OWN_AGENT else f.parent.parent, 1)


def slot_of(uid, project, sid, agent):
    """The slot a conversation of this account's was recorded in, 0 when
    it is not among them."""
    return next((r.get("slot") or 1 for r in mine(uid, [project]) if r["id"] == sid and r["agent"] == agent), 0)


def unfound(uid, project):
    """{agent: {expected, at}} for each coding agent whose last turn here
    found no conversation where its pack says it keeps one: the note the
    agent hook leaves beside its kept copies (bb-agent-hook keep), and takes
    away once one is found. What the Start dialog says under Resume, so a
    pack naming the wrong folder is seen rather than a list quietly short."""
    out = {}
    for d in _dirs(uid, project):
        for agent in others():
            f = d / agent / "unfound.json"
            try:
                got = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(got, dict) and int(got.get("at") or 0) > int((out.get(agent) or {}).get("at") or 0):
                out[agent] = {"expected": str(got.get("expected") or "")[:300], "at": int(got.get("at") or 0)}
    return out


def agent_of(f):
    """The coding agent a conversation's file is with: its folder says."""
    return f.parent.name if f.parent.name in others() else OWN_AGENT


def dirs(uid, project):
    """The same, for the server's resume offer: an account is offered
    its own newest conversation, never another account's."""
    return _dirs(uid, project)


def _first_prompt(path):
    """The first thing the person typed, for the row: a line, cut short."""
    if not _own_shape(path):
        t = next((t for t in _agent_turns(path, agent_of(path), None, 0, first=True)[0] if t["who"] == "you"), None)
        return " ".join(t["text"].split())[:120] if t else ""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for _ in range(400):
                line = fh.readline()
                if not line:
                    break
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(d, dict) or d.get("type") != "user" or d.get("isSidechain"):
                    continue
                for text in _texts((d.get("message") or {}).get("content")):
                    if text.strip():
                        return " ".join(text.split())[:120]
    except OSError:
        pass
    return ""


def has_turn(path):
    """Whether a conversation holds anything the person typed: one that
    does not (a 1 KB file of a session's start and nothing said) is not
    one Claude Code resumes, so it is never offered as Resume."""
    return bool(_first_prompt(path))


def _texts(content):
    """The text blocks of a message, whatever shape the content came in."""
    if isinstance(content, str):
        return [content]
    out = []
    for b in content if isinstance(content, list) else []:
        if isinstance(b, dict) and b.get("type") == "text":
            out.append(str(b.get("text") or ""))
        elif isinstance(b, str):
            out.append(b)
    return out


def mine(uid, projects):
    """This account's sessions on these projects, newest first:
    [{project, id, at, bytes, first}]."""
    rows = []
    for project in projects:
        on = shared(project) if SHARED is not None else {}
        said = notes_of(uid, project)
        seen = set()
        for f, agent in _files(uid, project):
            try:
                st = f.stat()
            except OSError:
                continue
            if st.st_size == 0:
                continue
            seen.add(f.stem)
            mark = said.get(f.stem) or {}
            if mark.get("kept"):
                _kept_current(f, _kept_dir(uid, project) / agent / f"{f.stem}.jsonl")
            # Which coding agent's: Claude Code's at the top of the
            # folder, another agent's in its own folder beside them. Only
            # ever this account's own, whichever agent it used.
            rows.append({"project": project, "id": f.stem, "at": int(st.st_mtime),
                         "slot": _slot(uid, project, f, agent),
                         "bytes": st.st_size, "first": _first_prompt(f),
                         "shared": f.stem in on, "agent": agent, "agent_name": _name(agent),
                         "label": mark.get("label", ""), "note": mark.get("note", ""), "kept": mark.get("kept") is True})
        # A conversation whose first name has gone (an agent's own
        # cleanup, a tree removed): still here, from the archive.
        for sid, f in _archived(uid, project):
            if sid in seen:
                continue
            seen.add(sid)
            mark = said.get(sid) or {}
            try:
                st = f.stat()
            except OSError:
                st = None
            if st is None or st.st_size == 0:
                continue
            rows.append({"project": project, "id": sid, "at": int(st.st_mtime), "bytes": st.st_size,
                         "first": _first_prompt(f), "shared": sid in on, "agent": agent_of(f), "agent_name": _name(agent_of(f)),
                         "label": mark.get("label", ""), "note": mark.get("note", ""), "kept": mark.get("kept") is True, "gone": True})
    # One conversation is one row: its file can stand in two of the account's
    # folders (a resume in another tree copies it there), and it was listed
    # once for each. The newest written is the one.
    # ...and the slot it was recorded in is the one of the copy left
    # behind first: an agent that goes on with a conversation only in the
    # tree it was recorded in is resumed there (launch.resume.same_tree).
    one, began = {}, {}
    for r in rows:
        k = (r["project"], r["agent"], r["id"])
        if r.get("slot") and (k not in began or r["at"] < began[k][0]):
            began[k] = (r["at"], r["slot"])
        if k not in one or r["at"] > one[k]["at"]:
            one[k] = r
    for k, r in one.items():
        if k in began:
            r["slot"] = began[k][1]
    rows = sorted(one.values(), key=lambda r: r["at"], reverse=True)
    # The newest, and past them every one its person labeled or kept: those
    # are the ones marked to be found again, however old.
    return rows[:MAX_LIST] + [r for r in rows[MAX_LIST:] if r.get("label") or r.get("kept")]


def _find(uid, project, sid):
    """The conversation's file: the newest written of its copies, since one
    resumed in another tree was copied there and carried on in the copy
    (mine() lists that one), or its kept copy where the conversation itself
    has gone: read, downloaded and fetched for a resume from there."""
    if not re.fullmatch(agents.agentids.CONV, str(sid or "")):
        return None
    best, when = None, -1.0
    for d in _dirs(uid, project):
        for sub in (d, *(d / a for a in others())):
            f = sub / f"{sid}.jsonl"
            try:
                m = f.stat().st_mtime if f.is_file() else None
            except OSError:
                m = None
            if m is not None and m > when:
                best, when = f, m
    return best if best is not None else _kept_find(uid, project, sid)


def raw(uid, project, sid):
    """The transcript file itself, for a synced node resuming it:
    its path, or None."""
    return _find(uid, project, sid)


def zone(name):
    """The zone a download's stamps are written in: the browser's, which
    the link carries, since that is the zone the dashboard beside it shows
    times in; the controller's own when the name is not a zone."""
    try:
        return ZoneInfo(name) if name and len(name) < 64 and "/" in name or name == "UTC" else None
    except (KeyError, ValueError, OSError):
        return None


def _when(d, tz=None):
    """The line's stamp: Claude Code writes UTC, and a person reads the log
    beside a dashboard that shows their own time."""
    t = str(d.get("timestamp") or "")
    try:
        at = datetime.fromisoformat(t.replace("Z", "+00:00"))
    except ValueError:
        return ""
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return at.astimezone(tz).strftime("%Y-%m-%d %H:%M")


def _tool_line(b):
    """One tool call as the person would read it: the command for a shell,
    the path for a read or an edit, the input otherwise."""
    name = str(b.get("name") or "tool")
    inp = b.get("input") if isinstance(b.get("input"), dict) else {}
    if name == "Bash":
        head = f"$ {inp.get('command', '')}"
        return head + (f"\n  ({inp['description']})" if inp.get("description") else "")
    for key in ("file_path", "path", "pattern", "url", "command", "prompt", "query"):
        if inp.get(key):
            return f"{name}: {inp[key]}"
    return f"{name}: " + json.dumps(inp, ensure_ascii=False)[:2000]


def _result_text(b):
    c = b.get("content")
    if isinstance(c, str):
        return c
    parts = []
    for x in c if isinstance(c, list) else []:
        if isinstance(x, dict) and x.get("type") == "text":
            parts.append(str(x.get("text") or ""))
        elif isinstance(x, dict) and x.get("type") == "image":
            parts.append("[an image]")
    return "\n".join(parts)


def render(uid, project, sid, tz=None, tail=0):
    """(text, filename) for one of the account's sessions, or (None, why).
    `tz` is the zone the stamps are written in (zone()), or the controller's.
    `tail`, when not 0, is how many bytes of a longer file are read, from its
    end: read from the start, a day-long conversation (900 MB on 19 Oct)
    outran `aerie transcripts show`'s wait and printed nothing."""
    f = _find(uid, project, sid)
    if f is None:
        return None, "no such conversation of yours on this space"
    if not _own_shape(f):
        return _agent_render(f, agent_of(f), project, sid, tz, tail)
    try:
        mtime = f.stat().st_mtime
    except OSError as e:
        return None, f"could not read it: {e}"
    started = datetime.fromtimestamp(mtime, timezone.utc).astimezone(tz).strftime("%Y-%m-%d %H:%M")
    out = [f"Conversation on {project}, session {sid}, last written {started}",
           "What was said, every tool call with its command, and what each answered, as the "
           "transcript Claude Code wrote holds them. A line headed System is what AerieOS "
           "or Claude Code put in front of Claude (a hook's verdict, a subagent's report, a "
           "summary after the context filled). Claude's private reasoning is not in it.", ""]
    total = 0
    try:
        with open(f, encoding="utf-8", errors="replace") as fh:
            size = f.stat().st_size
            if tail and size > tail:
                fh.seek(size - tail)
                fh.readline()                          # to the next whole record
                out.append(f"[the newest {tail // (1024 * 1024)} MB of {size // (1024 * 1024)} MB]")
                out.append("")
            for line in fh:
                if total > MAX_OUT:
                    out.append("[cut here: the conversation is longer than this download carries]")
                    break
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(d, dict) or d.get("isSidechain"):
                    continue
                kind, msg = d.get("type"), d.get("message") or {}
                stamp = _when(d, tz)
                if kind == "user":
                    content = msg.get("content")
                    for b in content if isinstance(content, list) else []:
                        if isinstance(b, dict) and b.get("type") == "tool_result":
                            text = _result_text(b)
                            out.append(("Result (error):" if b.get("is_error") else "Result:") + (("\n" + text) if text.strip() else " (nothing)"))
                            total += len(text)
                            out.append("")
                    texts = [t for t in _texts(content) if t.strip()]
                    if texts:
                        who = "System" if d.get("isMeta") or d.get("isCompactSummary") else "You"
                        out.append(f"{who} ({stamp}):" if stamp else f"{who}:")
                        out.extend(texts)
                        total += sum(len(t) for t in texts)
                        out.append("")
                elif kind == "assistant":
                    content = msg.get("content")
                    for b in content if isinstance(content, list) else []:
                        if not isinstance(b, dict):
                            continue
                        if b.get("type") == "text" and str(b.get("text") or "").strip():
                            out.append(f"Claude ({stamp}):" if stamp else "Claude:")
                            out.append(str(b["text"]))
                            total += len(b["text"])
                            out.append("")
                        elif b.get("type") == "tool_use":
                            out.append(_tool_line(b))
    except OSError as e:
        return None, f"could not read it: {e}"
    name = f"claude-{project}-{time.strftime('%Y%m%d-%H%M', time.localtime(mtime))}-{sid[:8]}.txt"
    return "\n".join(out).rstrip() + "\n", name


# The reader's cap on one tool's answer: the folded line is a glance, and the
# download holds the whole of it.
TURN_RESULT_MAX = 4000


def turns(uid, project, sid, tz=None, tail=0):
    """(payload, status) for the dashboard's reader: the conversation as
    turns, {who: "you" | the session's word | "system", at, text, tools: [{call, result,
    error}]}, each tool's answer attached to the call it answers, from the
    same records render writes the text download from."""
    f = _find(uid, project, sid)
    if f is None:
        return {"error": "no such conversation of yours on this space"}, 404
    if not _own_shape(f):
        got, partial = _agent_turns(f, agent_of(f), tz, tail)
        a = agent_of(f)
        return {"project": project, "id": sid, "partial": partial, "turns": got, "agent": a,
                "agent_name": (agents.get(a).name if agents.get(a) else a)}, 200
    out, calls, total, partial = [], {}, 0, False
    try:
        size = f.stat().st_size
        with open(f, encoding="utf-8", errors="replace") as fh:
            if tail and size > tail:
                fh.seek(size - tail)
                fh.readline()
                partial = True
            for line in fh:
                if total > MAX_OUT:
                    partial = True
                    break
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(d, dict) or d.get("isSidechain"):
                    continue
                kind, msg = d.get("type"), d.get("message") or {}
                content = msg.get("content")
                stamp = _when(d, tz)
                if kind == "user":
                    for b in content if isinstance(content, list) else []:
                        if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("tool_use_id") in calls:
                            text = _result_text(b)
                            calls[b["tool_use_id"]].update(result=text[:TURN_RESULT_MAX], cut=len(text) > TURN_RESULT_MAX,
                                                           error=bool(b.get("is_error")))
                            total += min(len(text), TURN_RESULT_MAX)
                    texts = [t for t in _texts(content) if t.strip()]
                    if texts:
                        who = "system" if d.get("isMeta") or d.get("isCompactSummary") else "you"
                        out.append({"who": who, "at": stamp, "text": "\n".join(texts), "tools": []})
                        total += sum(len(t) for t in texts)
                elif kind == "assistant":
                    for b in content if isinstance(content, list) else []:
                        if not isinstance(b, dict):
                            continue
                        if b.get("type") == "text" and str(b.get("text") or "").strip():
                            out.append({"who": AGENT, "at": stamp, "text": str(b["text"]), "tools": []})
                            total += len(b["text"])
                        elif b.get("type") == "tool_use":
                            if not out or out[-1]["who"] != AGENT:
                                out.append({"who": AGENT, "at": stamp, "text": "", "tools": []})
                            call = {"call": _tool_line(b), "result": "", "cut": False, "error": False}
                            out[-1]["tools"].append(call)
                            calls[str(b.get("id") or "")] = call
    except OSError as e:
        return {"error": f"could not read it: {e}"}, 500
    # Whose it is where it is not the first agent's own: a pack's agent
    # whose program writes the same shape of log.
    a = agent_of(f)
    return {"project": project, "id": sid, "partial": partial, "turns": out,
            **({"agent": a, "agent_name": _name(a)} if a != OWN_AGENT else {})}, 200


# ---- another agent's conversation -------------------------------
# Codex CLI writes a rollout, a line per record ({timestamp, type, payload}:
# a response_item a message, a function call or its output); Copilot CLI an
# events log ({type, data, timestamp}: user.message, assistant.message,
# tool.execution_start and _complete); Grok Build its updates.jsonl, a line
# per ACP session update (user_message_chunk and agent_message_chunk, a
# message streamed in pieces; tool_call and tool_call_update, by toolCallId).
# Each read here into the same turns Claude Code's are, the reader's and the
# download's. Read against the shapes Codex CLI 0.163.0 and Copilot CLI
# 1.0.102 write and Grok Build's user guide names; a record of any
# other shape is passed over, never a failure.

# What Codex puts in front of a conversation as the person's words, which
# the person did not type.
_CODEX_PREAMBLE = ("<environment_context>", "<user_instructions>", "<permissions", "<developer")


def _texts_of(content):
    if isinstance(content, str):
        return content
    return "\n".join(str(c.get("text") or "") for c in content if isinstance(c, dict) and c.get("text")) \
        if isinstance(content, list) else ""


def _acp_text(c):
    """The words in an ACP content block, or a list of them, a tool's
    content items ({type: content, content: {type: text, text}}) among them."""
    if isinstance(c, str):
        return c
    if isinstance(c, dict):
        return str(c.get("text") or "") or _acp_text(c.get("content"))
    if isinstance(c, list):
        return "\n".join(t for t in (_acp_text(x) for x in c) if t)
    return ""


def _by_event(lines):
    """Grok Build's updates in the order it raised them, by the number its
    event ids end in: a turn's first chunk can be written after the rest.
    A line with no id keeps the place of the one before it."""
    keyed, last = [], 0
    for i, line in enumerate(lines):
        m = re.search(r'"eventId":\s*"[^"]*-(\d+)"', line)
        last = int(m.group(1)) if m else last
        keyed.append((last, i, line))
    return [line for _, _, line in sorted(keyed)]


def _arg_names(agent):
    """What the agent's own tools call a command, a file and a search, as its
    manifest says for its hooks (hooks.payload.args): ((command names),
    (file and pattern names))."""
    a = agents.get(agent)
    pay = ((a.row.get("hooks") or {}) if a else {}).get("payload")
    said = pay.get("args") if isinstance(pay, dict) and isinstance(pay.get("args"), dict) else {}
    named = lambda k: tuple(said[k]) if isinstance(said.get(k), list) else (said[k],) if said.get(k) else ()  # noqa: E731
    return named("command"), named("file") + named("pattern")


def _args(a, names=((), ())):
    """A tool call's words on one line: the command it runs, else the file,
    the search or the address it is for, else all of it. `names` are the
    agent's own (_arg_names), read after the common ones."""
    if isinstance(a, str):
        try:
            a = json.loads(a)
        except ValueError:
            return a
    if isinstance(a, dict):
        cmd = next((a[k] for k in ("command", *names[0]) if a.get(k)), None)
        if isinstance(cmd, list):
            cmd = cmd[2] if len(cmd) == 3 and cmd[1] in ("-lc", "-c") else " ".join(map(str, cmd))
        if cmd:
            return f"$ {cmd}"
        for k in ("path", "file_path", "pattern", "query", "url", "input", *names[1]):
            if a.get(k):
                return str(a[k])[:2000]
        return json.dumps(a, ensure_ascii=False)[:2000]
    return str(a or "")


def _agent_turns(f, agent, tz, tail, first=False):
    """([turn], partial) for another agent's conversation, in turns()'s
    shape: who you, claude (the agent, whichever it is) or system."""
    out, calls, partial, total = [], {}, False, 0
    steps_waiting = []           # a step log's calls, awaiting their results in order

    def say(who, text, stamp):
        out.append({"who": who, "at": stamp, "text": text, "tools": []})

    def tool(call, key, stamp):
        if not out or out[-1]["who"] != AGENT:
            say(AGENT, "", stamp)
        c = {"call": call, "result": "", "cut": False, "error": False}
        out[-1]["tools"].append(c)
        if key:
            calls[key] = c

    def result(key, text):
        c = calls.get(key)
        if c is not None:
            text = str(text or "")
            c.update(result=text[:TURN_RESULT_MAX], cut=len(text) > TURN_RESULT_MAX)
    try:
        size = f.stat().st_size
        with open(f, encoding="utf-8", errors="replace") as fh:
            # An export is one document on one line: a seek into it lands
            # past its only record, so its newest part is taken by message
            # once it is read.
            whole = _log(agent) == "export"
            if tail and size > tail and not whole:
                fh.seek(size - tail)
                fh.readline()
                partial = True
            for line in (_by_event(fh) if _log(agent) == "acp" else fh):
                # The first words: read until the person's turn has ended,
                # which for Grok is a message streamed in chunks.
                if total > MAX_OUT or (first and any(t["who"] == "you" for t in out) and out[-1]["who"] != "you"):
                    partial = partial or total > MAX_OUT
                    break
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(d, dict):
                    continue
                stamp = _when(d, tz)
                if _log(agent) == "acp":
                    u = d.get("update") if isinstance(d.get("update"), dict) \
                        else (d.get("params") or {}).get("update") if isinstance(d.get("params"), dict) else d
                    if not isinstance(u, dict):
                        continue
                    t = str(u.get("sessionUpdate") or "")
                    if t in ("user_message_chunk", "agent_message_chunk"):
                        text = _acp_text(u.get("content"))
                        if not text:
                            continue
                        who = "you" if t == "user_message_chunk" else AGENT
                        # One message streamed in pieces is one turn.
                        if out and out[-1]["who"] == who and not out[-1]["tools"]:
                            out[-1]["text"] += text
                        else:
                            say(who, text, stamp)
                        total += len(text)
                    elif t == "tool_call":
                        tool(f"{u.get('title') or u.get('kind') or 'tool'}: {_args(u.get('rawInput'))}",
                             str(u.get("toolCallId") or ""), stamp)
                    elif t == "tool_call_update" and u.get("status") in ("completed", "failed"):
                        r = u.get("rawOutput")
                        result(str(u.get("toolCallId") or ""),
                               _acp_text(u.get("content")) if r is None else r if isinstance(r, str)
                               else json.dumps(r, ensure_ascii=False)[:TURN_RESULT_MAX])
                elif _log(agent) == "export":
                    # OpenCode's export, one JSON document a
                    # line: its messages, each a role and its parts (text,
                    # a tool with its input and its output).
                    said = d.get("messages") if isinstance(d.get("messages"), list) else []
                    if tail and size > tail and said:
                        said = said[-max(1, len(said) * tail // size):]
                        partial = True
                    for m in said:
                        if total > MAX_OUT:
                            partial = True
                            break
                        if isinstance(m, dict) and m.get("type") in ("user", "assistant") and "info" not in m:
                            # Its second shape (OpenCode 2): a message's
                            # type, the person's text, and the agent's
                            # content (text, and a tool with its state).
                            who = "you" if m["type"] == "user" else AGENT
                            ms = (m.get("time") or {}).get("created") if isinstance(m.get("time"), dict) else None
                            at = _when({"timestamp": datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat()}, tz) \
                                if isinstance(ms, (int, float)) and not isinstance(ms, bool) and 0 < ms < 1e14 else ""
                            parts = [{"type": "text", "text": m.get("text")}] if who == "you" else m.get("content") or []
                            for part in parts if isinstance(parts, list) else []:
                                if not isinstance(part, dict):
                                    continue
                                if part.get("type") == "text" and str(part.get("text") or "").strip():
                                    say(who, str(part["text"]), at or stamp)
                                    total += len(str(part["text"]))
                                elif part.get("type") == "tool":
                                    st = part.get("state") if isinstance(part.get("state"), dict) else {}
                                    key = str(part.get("id") or "")
                                    tool(f"{part.get('name') or 'tool'}: {_args(st.get('input'))}", key, at or stamp)
                                    if st.get("status") in ("completed", "error"):
                                        err = st.get("error")
                                        result(key, _texts_of(st.get("content")) or (err.get("message") if isinstance(err, dict) else err) or "")
                            continue
                        info = m.get("info") if isinstance(m, dict) and isinstance(m.get("info"), dict) else {}
                        who = "you" if info.get("role") == "user" else AGENT
                        for part in (m.get("parts") or []) if isinstance(m, dict) else []:
                            if not isinstance(part, dict):
                                continue
                            if part.get("type") == "text" and str(part.get("text") or "").strip():
                                text = str(part["text"])
                                if who == "you" and text.lstrip().startswith(_CODEX_PREAMBLE):
                                    continue
                                say(who, text, _when(info, tz) or stamp)
                                total += len(text)
                            elif part.get("type") == "tool":
                                st = part.get("state") if isinstance(part.get("state"), dict) else {}
                                tool(f"{part.get('tool') or 'tool'}: {_args(st.get('input'))}", str(part.get("callID") or part.get("id") or ""), stamp)
                                if st.get("output") is not None:
                                    result(str(part.get("callID") or part.get("id") or ""), st.get("output"))
                elif _log(agent) == "steps":
                    # One row a step (Gemini's Antigravity): the person's
                    # input inside <USER_REQUEST>, the model's reply with its
                    # tool calls, then each call's result as a row of its own
                    # in the order the calls were made (they carry no id).
                    t, src = str(d.get("type") or ""), str(d.get("source") or "")
                    at = _when({"timestamp": d.get("created_at")}, tz) or stamp
                    if t == "USER_INPUT":
                        text = str(d.get("content") or "")
                        m = re.search(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", text, re.S)
                        text = m.group(1) if m else text
                        if text.strip():
                            say("you", text, at)
                            total += len(text)
                    elif src == "MODEL" and t == "PLANNER_RESPONSE":
                        text = str(d.get("content") or "")
                        if text.strip():
                            say(AGENT, text, at)
                            total += len(text)
                        for n, c in enumerate(d.get("tool_calls") or []):
                            if isinstance(c, dict):
                                key = f"{d.get('step_index')}:{n}"
                                tool(f"{c.get('name') or 'tool'}: {_args(c.get('args'), _arg_names(agent))}", key, at)
                                steps_waiting.append(key)
                    elif src == "MODEL" and t == "GENERIC" and steps_waiting:
                        result(steps_waiting.pop(0), d.get("content") or d.get("error") or "")
                elif _log(agent) == "rollout":
                    p = d.get("payload") if isinstance(d.get("payload"), dict) else {}
                    if d.get("type") != "response_item":
                        continue
                    t = p.get("type")
                    if t == "message":
                        text = _texts_of(p.get("content"))
                        if not text.strip():
                            continue
                        if p.get("role") == "user" and not text.lstrip().startswith(_CODEX_PREAMBLE):
                            say("you", text, stamp)
                        elif p.get("role") == "assistant":
                            say(AGENT, text, stamp)
                        total += len(text)
                    elif t in ("function_call", "custom_tool_call", "local_shell_call"):
                        tool(f"{p.get('name') or 'shell'}: {_args(p.get('arguments') or p.get('input') or p.get('action'))}",
                             str(p.get("call_id") or ""), stamp)
                    elif t in ("function_call_output", "custom_tool_call_output"):
                        o = p.get("output")
                        result(str(p.get("call_id") or ""), o.get("output") if isinstance(o, dict) else o)
                else:
                    data = d.get("data") if isinstance(d.get("data"), dict) else {}
                    t = str(d.get("type") or "")
                    if t == "user.message":
                        text = _texts_of(data.get("content") or data.get("message") or "")
                        if text.strip():
                            say("you", text, stamp)
                            total += len(text)
                    elif t == "assistant.message":
                        text = _texts_of(data.get("content") or data.get("message") or "")
                        if text.strip():
                            say(AGENT, text, stamp)
                            total += len(text)
                    elif t == "tool.execution_start":
                        tool(f"{data.get('toolName') or 'tool'}: {_args(data.get('arguments') or data.get('args'))}",
                             str(data.get("toolCallId") or data.get("id") or ""), stamp)
                    elif t == "tool.execution_complete":
                        r = data.get("result")
                        result(str(data.get("toolCallId") or data.get("id") or ""),
                               r.get("content") if isinstance(r, dict) else r)
    except OSError:
        return [], False
    return out, partial


def _agent_render(f, agent, project, sid, tz, tail):
    """render()'s (text, filename) for another agent's conversation."""
    name = _name(agent)
    try:
        mtime = f.stat().st_mtime
    except OSError as e:
        return None, f"could not read it: {e}"
    started = datetime.fromtimestamp(mtime, timezone.utc).astimezone(tz).strftime("%Y-%m-%d %H:%M")
    got, partial = _agent_turns(f, agent, tz, tail)
    out = [f"Conversation on {project} with {name}, session {sid}, last written {started}",
           f"What was said, every tool call with its command, and what each answered, as the log "
           f"{name}'s program wrote them.", ""]
    if partial:
        out += ["[the newest part of a longer conversation]", ""]
    for t in got:
        who = {"you": "You", AGENT: name, "system": "System"}.get(t["who"], t["who"])
        if t["text"]:
            out += [f"{who} ({t['at']}):" if t["at"] else f"{who}:", t["text"], ""]
        for c in t["tools"]:
            out += [c["call"], "Result:" + (("\n" + c["result"]) if c["result"].strip() else " (nothing)"), ""]
    fname = f"{agent}-{project}-{time.strftime('%Y%m%d-%H%M', time.localtime(mtime))}-{sid[:8]}.txt"
    return "\n".join(out).rstrip() + "\n", fname


# ---- what the conversations did, against the house rules -----

AUDIT_DAYS = 7
_EXAMPLES = 3
# How much of one transcript the audit reads, from its end: a day-long
# conversation is hundreds of megabytes (the block rides on every turn), on
# the share, and reading all of it timed out the verb. The newest
# part is what the number is about; a file cut is said as `partial`.
AUDIT_MAX_BYTES = 48 * 1024 * 1024


def _simple_commands(command):
    """The commands a shell line runs, as cmdmatch reads them, imported
    from scripts/lib the way rules.py does."""
    import os
    import sys
    lib = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib")
    if lib not in sys.path:
        sys.path.append(lib)
    import cmdmatch
    return cmdmatch.commands(command)


def audit(uid, project, judge, days=AUDIT_DAYS):
    """How this account's conversations on the project have kept to the
    rules that can be counted, over the last `days`: each Bash call a guard
    refuses (or would have, before it refused anything), by the guard's
    name with a few of the commands; how many calls asked `aerie map` against
    how many searched the code (grep -r, rg, git grep, the Grep and Glob
    tools); and how many calls the guard did refuse. `judge(command, background)` is the
    guard's name for a shell line or "". A turn a person can read is
    counted, never Claude's reasoning; nothing here leaves the account."""
    since = time.time() - max(1, int(days)) * 86400
    out = {"days": int(days), "conversations": 0, "partial": 0, "bash": 0, "guards": {}, "examples": {},
           "map": 0, "grep": 0, "refused": 0}
    # A transcript writes one call into more than one record (a resumed or
    # summarized conversation carries its history again): counted once, by
    # the call's own id.
    seen = set()
    for d in _dirs(uid, project):
        try:
            files = [f for f in d.glob("*.jsonl") if f.is_file() and f.stat().st_mtime >= since]
        except OSError:
            continue
        for f in files:
            out["conversations"] += 1
            try:
                src = f.open("rb")
            except OSError:
                continue
            with src:
                try:
                    size = f.stat().st_size
                except OSError:
                    size = 0
                if size > AUDIT_MAX_BYTES:
                    src.seek(size - AUDIT_MAX_BYTES)
                    src.readline()                     # to the next whole record
                    out["partial"] += 1
                for raw in src:
                    line = raw.decode("utf-8", "replace")
                    # Most of a transcript is text and the briefing again;
                    # only a line with a tool in it is worth parsing.
                    if '"tool_use"' not in line and "Refused by" not in line:
                        continue
                    try:
                        rec = json.loads(line)
                    except ValueError:
                        continue
                    content = ((rec.get("message") or {}).get("content")) if isinstance(rec, dict) else None
                    for b in content if isinstance(content, list) else []:
                        if not isinstance(b, dict):
                            continue
                        key = b.get("id") or b.get("tool_use_id")
                        if key:
                            if (b.get("type"), key) in seen:
                                continue
                            seen.add((b.get("type"), key))
                        if b.get("type") == "tool_result" and "Refused by" in _result_text(b)[:200]:
                            out["refused"] += 1
                        if b.get("type") != "tool_use":
                            continue
                        name = b.get("name")
                        if name in ("Grep", "Glob"):
                            out["grep"] += 1
                            continue
                        if name != "Bash":
                            continue
                        cmd = str((b.get("input") or {}).get("command") or "")
                        out["bash"] += 1
                        # Once a call each: a search of the code (grep -r,
                        # rg, git grep), not a grep filtering a pipe.
                        mapped = searched = False
                        for w in _simple_commands(cmd):
                            if w[:1] in (["aerie"], ["bb"]) and "map" in w[1:4]:
                                mapped = True
                            elif w[:1] in (["rg"], ["ag"]) or w[:2] == ["git", "grep"] or (
                                    w[:1] in (["grep"], ["egrep"]) and any(
                                        x == "--recursive" or (x.startswith("-") and not x.startswith("--")
                                                               and ("r" in x or "R" in x)) for x in w[1:])):
                                searched = True
                        out["map"] += mapped
                        out["grep"] += searched
                        hit = judge(cmd, bool((b.get("input") or {}).get("run_in_background")))
                        if hit:
                            out["guards"][hit] = out["guards"].get(hit, 0) + 1
                            ex = out["examples"].setdefault(hit, [])
                            if len(ex) < _EXAMPLES:
                                ex.append(cmd[:200])
    return out
