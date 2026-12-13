"""What the roadmap and the bug tracker share: the file, its log and a batch.

Each of the two keeps one JSON file of the same shape:

    {"projects": {name: [row, ...]},     the rows as they stand
     "history":  {name: [event, ...]},   every change, capped
     "batch":    {name: {...}},          a session's open batch, if any: its
                                         rows as they were, its own events,
                                         whose it is (seat) and how many
                                         changes anyone else made (others)
     "reserved": {name: n}}              the highest number ever handed out

and each reads it, logs to it, opens, commits and reverts a batch on it and
numbers its rows the same way. That half is here, once. What a row is, what
its verbs are, how a batch's events fold down and how a line reaches a
session stay in roadmap.py and bugs.py, which are different about all four.

A module makes one Tracker and keeps its own functions under the names its
callers know (begin, commit, history, _log and the rest), each a call into
it. Nothing is configured here: what differs between the two is handed to
the Tracker as it is made, and what the server or `aerie` injects into a
module later (its file, its writer, who is asking) is handed over as a call
that looks the module's name up when it runs.
"""
import json
import secrets
import os
import sys
import time

# Beside this file, whichever way the module that imports it was loaded: see
# roadmap.py for why its neighbors come through sys.path.
_here = os.path.dirname(os.path.abspath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)
import agents  # noqa: E402
import pending  # noqa: E402
import statefile  # noqa: E402


def _view(b):
    """An open batch as the status poll reads it."""
    return {"at": b.get("at", 0), "by": b.get("by", ""),
            "changes": len(b.get("events") or [])}


# How many of a list's newest events keep the row an undo puts back.
KEEP_BEFORE = 100


class Tracker:
    """One module's file, read, logged and batched.

    file()          where the file is, asked at each read
    lock            the lock every read-modify-write of it holds
    save(d)         the module's own write of the whole file
    number(v)       the module's reader of an id: a whole number or None,
                    its own tab's letter accepted
    actor()         the callable that names the account writing, or None
    limit()         how many events a project's history keeps
    keep(event)     whether the trim keeps this event whatever its age
    coalesce(evs)   a batch's events folded to what happened, on commit
    noun            what a sentence calls the list: "this list"
    already_open    the refusal when a batch is opened over an open one
    find_keys       the fields of an event that history's `find` reads
    sections        other top-level keys the file always has, each a dict
    counts_revn     whether every logged change also moves a counter per
                    project, `revn`, that outlives the history's cap
    on_revert       called with (d, project) as a revert puts the rows
                    back, before the save
    view            an open batch as the status poll reads it
    """

    def __init__(self, *, file, lock, save, number, actor, limit, keep,
                 coalesce, noun, already_open, find_keys, sections=(),
                 counts_revn=False, on_revert=None, view=None, letter="",
                 label=None):
        self.file, self.lock, self.save = file, lock, save
        self.number, self.actor = number, actor
        self.limit, self.keep, self.coalesce = limit, keep, coalesce
        self.noun, self.already_open = noun, already_open
        self.find_keys, self.sections = tuple(find_keys), tuple(sections)
        self.counts_revn, self.on_revert = counts_revn, on_revert
        self.view = view or _view
        # The undo: an event's id starts with the list's letter (R, B), and
        # `label(n)` names a row in a refusal (R12, B7).
        self.letter = letter
        self.label = label or (lambda n: f"{letter}{n}")


    # ---- the file ----------------------------------------------------------

    def load(self):
        """The file, or an empty one of its shape when it is missing, cut
        short, or not what this wrote."""
        try:
            with open(self.file()) as f:
                d = json.load(f)
            if isinstance(d, dict) and isinstance(d.get("projects"), dict):
                for k in self.sections:
                    d.setdefault(k, {})
                d.pop("_op", None)             # the last change's op, written with it
                return d
            # There and not what this wrote: kept, as one that is not JSON
            # is, before the next save writes the empty one over it.
            statefile.keep_unreadable(self.file(), f"not a {self.noun} file")
        except OSError:
            pass
        except ValueError as e:
            statefile.keep_unreadable(self.file(), str(e)[:160])
        return {"projects": {}, **{k: {} for k in self.sections}}

    # ---- the log -----------------------------------------------------------

    def by_whom(self):
        """{"who": name} for the account behind this change, or {}.

        "you" and the session's word say a person or a session and stop there; with two
        people on a project that answers nothing about which of them it was.
        The name is asked at the moment an event is logged, and behind a
        session it is the person the session was minted for.
        """
        actor = self.actor()
        name = str((actor() if actor else "") or "")[:60]
        return {"who": name} if name else {}

    def seat(self, by, ev=None):
        """Whose hand a change is, as closely as this process can tell: for
        a session, the person it runs for, its agent and its slot; for a
        person, their name. A batch is one seat's, so another session's
        change, or another person's session's, is never folded into it."""
        ev = ev if ev is not None else {**agents.asker(by), **self.by_whom()}
        mark = agents.SESSION_WORD if by == agents.SESSION_WORD else "you"
        slot = os.environ.get("AERIE_SLOT", "") if mark != "you" else ""
        return "|".join((mark, str(ev.get("who") or ""), str(ev.get("agent") or ""), slot))

    def trim(self, h):
        """A project's log cut to its last limit() events, in place, less the
        older ones keep() holds on to; and the rows an undo puts back kept on
        the newest KEEP_BEFORE alone, since a row can be long and the log is
        read whole with the list."""
        limit = self.limit()
        if len(h) > limit:
            cut = len(h) - limit
            h[:cut] = [e for e in h[:cut] if self.keep(e)]
        for e in h[:-KEEP_BEFORE]:
            e.pop("before", None)

    def log(self, d, project, by, ev):
        """Record one event, in the history or in an open batch.

        Called inside the lock, before the save that commits the change it
        describes, so the record and the change land together or neither
        does.

        While a batch is open its owner's events go into it instead. A
        session working something out rewords the same line three times
        before it is happy, and three entries saying so is a log nobody can
        read to find the one change that mattered. The batch is coalesced on
        commit into what actually happened.
        """
        if self.counts_revn:
            # Counted here because every write comes through here, batched or
            # not, and a history's length stops moving at its cap.
            d.setdefault("revn", {})[project] = int(d.get("revn", {}).get(project) or 0) + 1
        ev = {"at": int(time.time()),
              "by": agents.SESSION_WORD if by == agents.SESSION_WORD else "you", **agents.asker(by),
              **self.by_whom(),
              # A replay of something the operator approved: said on the event,
              # so the log reads "claude, approved" rather than the session's word.
              **({"approved": True} if pending.replaying() else {}),
              # ...credited to the agent and account that asked, not to the
              # dashboard's own agent and the person approving.
              **pending.replay_as(), **ev}
        ev.update(self._undoable(d, project, ev))
        b = d.get("batch", {}).get(project)
        if b is not None and ev["by"] == b.get("by", agents.SESSION_WORD) and b.get("seat") in (None, self.seat(by, ev)):
            b.setdefault("events", []).append(ev)
            return
        # Anyone else's change goes straight to the history, and is counted
        # on the open batch: revert's guard reads the count, since putting
        # the batch's copy of the rows back would undo that change too.
        if b is not None:
            b["others"] = int(b.get("others") or 0) + 1
        h = d.setdefault("history", {}).setdefault(project, [])
        h.append(ev)
        self.trim(h)

    # ---- the undo ----------------------------------------------------------
    # Every event carries its own id (eid), the op it was written in (the
    # events of one change share it: a step moved between items is two
    # events and one op), and the row it changed as it stood before (the
    # row and its place, or None for a row it made). The file on disk still
    # holds that state while the change is being logged, since the save
    # comes after the log, so the row is read from there.

    def _undoable(self, d, project, ev):
        if not self.letter or ev.get("id") is None:
            return {}
        taken = {e.get("eid") for e in self._events(d, project)}
        eid = ""
        while not eid or eid in taken:
            eid = f"{self.letter}-{secrets.token_hex(3)}"
        # The op rides on the loaded file itself, which is one object for
        # one locked change; load() drops it, so the next change starts its own.
        op = d.setdefault("_op", eid)
        rid = self.number(ev.get("id"))
        rows = self.load()["projects"].get(project) or []
        at = next((i for i, r in enumerate(rows) if self.number(r.get("id")) == rid), None)
        return {"eid": eid, "op": op,
                "before": {"row": json.loads(json.dumps(rows[at])) if at is not None else None,
                           "at": at if at is not None else len(rows)}}

    @staticmethod
    def _events(d, project):
        return [*(d.get("history", {}).get(project) or []),
                *((d.get("batch", {}).get(project) or {}).get("events") or [])]

    def undo(self, project, eid, by="you"):
        """Take back one change: every event of the op the event `eid` was
        written in, each row put back as it stood before it. Refused, with
        the change named, where a later change touched one of those rows
        (putting the row back would take that change with it), and where the
        log no longer keeps the row as it was. The undo is itself logged, so
        it can be undone. {ok, undid, eid} or {error}."""
        with self.lock:
            d = self.load()
            evs = self._events(d, project)
            hit = next((e for e in evs if e.get("eid") == eid), None)
            if hit is None:
                return {"error": f"no change {eid} in {self.noun}'s log: aerie history lists them with their ids"}
            op = [e for e in evs if e.get("op") == hit.get("op")]
            if any(not isinstance(e.get("before"), dict) for e in op):
                return {"error": f"{eid} is older than the log keeps rows for: change it back by hand"}
            last = max(evs.index(e) for e in op)
            rows_of = {self.number(e.get("id")) for e in op}
            later = next((e for e in evs[last + 1:] if self.number(e.get("id")) in rows_of), None)
            if later is not None:
                return {"error": f"{self.label(self.number(later.get('id')))} was changed after {eid}, by "
                                 f"{later.get('who') or later.get('by', '')} ({later.get('eid') or later.get('act', '')}): "
                                 "undo that first, or change it back by hand"}
            first = {}
            for e in op:                       # each row as it stood before the op's first event on it
                first.setdefault(self.number(e.get("id")), e["before"])
            rows = d["projects"].setdefault(project, [])
            for rid, before in first.items():
                rows[:] = [r for r in rows if self.number(r.get("id")) != rid]
            d.pop("_op", None)             # the undo is an op of its own
            for rid, before in sorted(first.items(), key=lambda kv: kv[1].get("at", 0)):
                if before.get("row") is not None:
                    rows.insert(min(int(before.get("at") or 0), len(rows)), before["row"])
            d["projects"][project] = rows
            # Logged per row, the rows as they stood before the undo read
            # from the file as every event's are, so the undo is undone the
            # same way.
            undone = None
            for rid, before in first.items():
                text = ((before.get("row") or {}).get("text") or (before.get("row") or {}).get("title")
                        or next((e.get("text") for e in op if self.number(e.get("id")) == rid), ""))
                self.log(d, project, by, {"act": "undo", "id": rid, "text": text, "undoes": hit.get("op") or eid})
                undone = undone or self._events(d, project)[-1].get("eid")
            if self.on_revert:
                self.on_revert(d, project)
            self.save(d)
        return {"ok": True, "undid": eid, "eid": undone}

    def history(self, project, limit=None, since=None, find=None):
        """What has happened here, newest first, optionally narrowed: to the
        events at or after `since`, to those with `find` in one of
        find_keys, to the first `limit`."""
        with self.lock:
            h = self.load().get("history", {}).get(project) or []
        # Sorted, not merely reversed: a batch's events are written at commit,
        # so the order they sit in the file is not the order they happened in.
        # Ties newest first, as the log was written: two changes in one
        # second listed oldest first, under the newer.
        out = sorted(reversed(h), key=lambda e: -e.get("at", 0))
        if since is not None:
            cut = self.number(since)
            if cut is not None:
                out = [e for e in out if e.get("at", 0) >= cut]
        if find:
            needle = str(find).lower()
            out = [e for e in out
                   if any(needle in str(e.get(k, "")).lower()
                          for k in self.find_keys)]
        n = self.number(limit)
        if n is not None and n > 0:
            out = out[:n]
        return out

    def moved_by(self, d, project, row_id):
        """Who last changed this row and when, out of the log, for a refusal
        that is worth nothing without a name and a time on it.

        An open batch is searched first: its events are newer than anything
        in the history, and a session working something out is the likeliest
        other writer.
        """
        b = (d.get("batch", {}).get(project) or {}).get("events") or []
        h = d.get("history", {}).get(project) or []
        for e in reversed(list(h) + list(b)):
            if self.number(e.get("id")) == row_id:
                return {"by": e.get("by", ""), "at": e.get("at", 0)}
        return {}

    # ---- a batch -----------------------------------------------------------
    # `begin` takes a copy of the rows, the work happens normally on top of
    # it, and `commit` writes what changed rather than every step of getting
    # there. `revert` puts the copy back.

    def begin(self, project, by=agents.SESSION_WORD):
        with self.lock:
            d = self.load()
            if d.get("batch", {}).get(project):
                return {"error": self.already_open}
            # How many of the operator's changes the log already held. Counted,
            # not timed: `at` has one-second resolution, so "later than the
            # batch opened" caught anything that happened in the same second
            # as it, which made revert refuse for a change that came before
            # the work it was asked to undo.
            h = d.get("history", {}).get(project) or []
            d.setdefault("batch", {})[project] = {
                "at": int(time.time()), "by": by, "events": [],
                "seat": self.seat(by), "others": 0,
                "yours": sum(1 for e in h if e.get("by") == "you"),
                "rows": json.loads(json.dumps(d["projects"].get(project) or []))}
            self.save(d)
        return {"ok": True}

    def batches(self):
        """Every project with a batch open, for the status poll.

        One read of the file for all of them: this runs on every poll, and
        asking per project would be a load and a lock each.
        """
        with self.lock:
            d = self.load().get("batch", {})
        return {p: self.view(b) for p, b in d.items() if b}

    def batch(self, project):
        """The open batch here, or None."""
        with self.lock:
            b = self.load().get("batch", {}).get(project)
        return None if not b else self.view(b)

    def commit(self, project):
        with self.lock:
            d = self.load()
            b = d.get("batch", {}).get(project)
            if not b:
                return {"error": "nothing is open here"}
            kept = self.coalesce(b.get("events") or [])
            h = d.setdefault("history", {}).setdefault(project, [])
            h.extend(kept)
            self.trim(h)
            del d["batch"][project]
            self.save(d)
        return {"ok": True, "written": len(kept),
                "folded": len(b.get("events") or []) - len(kept)}

    def revert_blocked(self, project):
        """Why a revert would refuse, or None. Asked before anything is undone.

        Only the session's own work goes back. If the operator changed
        something while the batch was open, restoring a copy taken before it
        would quietly undo their change too, so it is refused and said.

        Its own call because a notebook batch spans two files: both guards
        have to answer before either is put back, or a refusal from the
        second would leave the first already reverted.
        """
        with self.lock:
            return self._blocked(self.load(), project)

    def _blocked(self, d, project):
        """revert_blocked's answer for the file as read, inside the lock."""
        b = d.get("batch", {}).get(project)
        if not b:
            return "nothing is open here"
        h = d.get("history", {}).get(project) or []
        if sum(1 for e in h if e.get("by") == "you") > b.get("yours", 0):
            return (f"the operator has changed {self.noun} since the batch "
                    "opened; reverting would undo their work too. "
                    "Commit it and correct what is wrong.")
        if b.get("others"):
            return (f"somebody else has changed {self.noun} since the batch "
                    "opened; reverting would undo their work too. "
                    "Commit it and correct what is wrong.")
        return None

    def revert(self, project):
        # Asked and put back under one hold of the lock: a change that
        # lands between the two would be undone unseen.
        with self.lock:
            d = self.load()
            why = self._blocked(d, project)
            if why:
                return {"error": why}
            b = d["batch"][project]
            d["projects"][project] = b.get("rows") or []
            del d["batch"][project]
            # The rows went back, which is a change an open tab must hear
            # about: the count it is told by moves, as every write moves it.
            if self.counts_revn:
                d.setdefault("revn", {})[project] = int(d.get("revn", {}).get(project) or 0) + 1
            if self.on_revert:
                self.on_revert(d, project)
            self.save(d)
        return {"ok": True, "dropped": len(b.get("events") or [])}

    # ---- numbers -----------------------------------------------------------

    def next_id(self, rows, d=None, project=None):
        """One above the highest number ever handed out here.

        Among `rows`, and, where the file and the project are given, held for
        approval (pending.py) or finished and gone as well: the file keeps
        the high-water mark under `reserved`, and it never comes down. A
        number is the row's own, and "a gap means something was removed"
        only holds if nothing is ever numbered twice.
        """
        top = max((int(r.get("id", 0)) for r in rows), default=0)
        if d is not None and project is not None:
            top = max(top, self.number((d.get("reserved") or {}).get(project)) or 0)
        return top + 1

    def took(self, d, project, n):
        """Record that `n` has been handed out, so it never is again."""
        r = d.setdefault("reserved", {})
        r[project] = max(self.number(r.get(project)) or 0, int(n))
