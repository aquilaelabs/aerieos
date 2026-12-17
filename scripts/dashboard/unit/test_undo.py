"""One undo for the roadmap and the bug tracker (tracker.py): every change
carries its event id, the op it was written in and its row as it stood, so
any one change is taken back by its id, put back where it was with all it
held; a step moved between items goes back on both; an undo over a later
change to the same row is refused naming it; and an undo is undone the
same way."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import bugs     # noqa: E402
import roadmap  # noqa: E402


def write_json(p, d, mode=0o644):
    Path(p).write_text(json.dumps(d))


class Undo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.who = "ann"
        roadmap.configure(write_json=write_json, state=self.tmp, actor=lambda: self.who)
        (Path(self.tmp) / "ws" / "p").mkdir(parents=True)
        bugs.configure(write_json=write_json, state=self.tmp, workspace=str(Path(self.tmp) / "ws"),
                       actor=lambda: self.who)

    def last(self, act=None):
        # In the order written: history() sorts by the second, and two
        # changes in one second came back oldest first.
        return next(e for e in reversed(roadmap.load()["history"]["p"]) if act is None or e["act"] == act)

    def items(self):
        return roadmap.load()["projects"].get("p") or []

    def test_a_reword_is_taken_back(self):
        n = roadmap.add("p", "a goal")["item"]["id"]
        roadmap.edit("p", n, "a better goal")
        got = roadmap.undo("p", self.last("edit")["eid"])
        self.assertTrue(got.get("ok"), got)
        self.assertEqual([r["text"] for r in self.items()], ["a goal"])

    def test_a_removed_step_comes_back_in_its_place_with_its_marks(self):
        n = roadmap.add("p", "a goal", steps=["one", "two", "three"])["item"]["id"]
        roadmap.step_done("p", n, 1, note="landed")
        roadmap.set_info("p", n, "how", step=1)
        roadmap.remove("p", n, step=1)
        self.assertTrue(roadmap.undo("p", self.last("remove-step")["eid"]).get("ok"))
        steps = self.items()[0]["steps"]
        self.assertEqual([st["text"] for st in steps], ["one", "two", "three"])
        self.assertTrue(steps[1].get("done"))
        self.assertEqual(steps[1].get("info"), "how")

    def test_a_dropped_item_comes_back_where_it_was(self):
        for t in ("a", "b", "c"):
            roadmap.add("p", t)
        b = self.items()[1]["id"]
        roadmap.remove("p", b)
        self.assertTrue(roadmap.undo("p", self.last("remove")["eid"]).get("ok"))
        self.assertEqual([r["text"] for r in self.items()], ["a", "b", "c"])

    def test_an_undo_over_a_later_change_is_refused_and_an_undo_is_undone(self):
        n = roadmap.add("p", "a goal")["item"]["id"]
        roadmap.edit("p", n, "second")
        first = self.last("edit")["eid"]
        roadmap.edit("p", n, "third")
        refused = roadmap.undo("p", first)
        self.assertIn("was changed after", refused.get("error", ""))
        self.assertTrue(roadmap.undo("p", self.last("edit")["eid"]).get("ok"))
        self.assertEqual(self.items()[0]["text"], "second")
        self.assertTrue(roadmap.undo("p", self.last("undo")["eid"]).get("ok"))
        self.assertEqual(self.items()[0]["text"], "third")

    def test_a_step_moved_between_items_goes_back_on_both(self):
        a = roadmap.add("p", "from", steps=["x", "y"])["item"]["id"]
        b = roadmap.add("p", "to", steps=["z"])["item"]["id"]
        got = roadmap.step_mv("p", a, 1, b)
        self.assertFalse(got.get("error"), got)
        self.assertTrue(roadmap.undo("p", self.last("mv-step")["eid"]).get("ok"))
        by = {r["id"]: [st["text"] for st in r["steps"]] for r in self.items()}
        self.assertEqual((by[a], by[b]), (["x", "y"], ["z"]))

    def test_a_bug_removed_and_a_bug_edited_are_taken_back(self):
        b = bugs.add("p", "it breaks", area="x.py")["bug"]
        bugs.edit("p", b["id"], title="it breaks badly")
        e = next(e for e in bugs.history("p") if e["act"] == "edited")
        self.assertTrue(bugs.undo("p", e["eid"]).get("ok"))
        self.assertEqual(bugs.payload("p")["bugs"][0]["title"], "it breaks")
        bugs.remove("p", b["id"], why="filed twice")
        e = next(e for e in bugs.history("p") if e["act"] == "deleted")
        self.assertTrue(bugs.undo("p", e["eid"]).get("ok"))
        self.assertEqual([(x["title"], x.get("area")) for x in bugs.payload("p")["bugs"]], [("it breaks", "x.py")])


class WhoMayUndo(unittest.TestCase):
    """undo.verb: a person undoes anyone's change; a
    session its own, and somebody else's only where the space's Agents may
    dial for that part is auto; with no id, a session's newest own change."""
    def setUp(self):
        import agents
        import pending
        import prefs
        import undo
        self.S, self.undo = agents.SESSION_WORD, undo
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        prefs.configure(write_json=write_json, state=self.tmp)
        roadmap.configure(write_json=write_json, state=self.tmp, actor=lambda: "ann")
        undo.configure(roadmap=roadmap, bugs=bugs, rules=None, design=None, memory=None, wiki=None, pending_mod=pending)
        Path(self.tmp, "claude-prefs.json").write_text(json.dumps({"projects": {"p": {"gate": {"roadmap": "ask"}}}}))

    def call(self, event, session):
        return self.undo.verb("p", {"event": event}, session=session, who="ann", agent="", home=None, author={})

    def test_a_session_undoes_its_own_and_not_a_persons_under_ask(self):
        n = roadmap.add("p", "the person's", by="you")["item"]["id"]
        roadmap.edit("p", n, "reworded by the person", by="you")
        theirs = next(e for e in reversed(roadmap.load()["history"]["p"]) if e["act"] == "edit")["eid"]
        got, st = self.call(theirs, True)
        self.assertEqual(st, 403, got)
        self.assertIn("ask", got["error"])
        m = roadmap.add("p", "the session's", by=self.S)
        self.assertIn("held", m)                             # under ask a session's add waits
        Path(self.tmp, "claude-prefs.json").write_text(json.dumps({"projects": {"p": {"gate": {"roadmap": "auto"}}}}))
        k = roadmap.add("p", "the session's", by=self.S)["item"]["id"]
        roadmap.edit("p", k, "reworded by the session", by=self.S)
        Path(self.tmp, "claude-prefs.json").write_text(json.dumps({"projects": {"p": {"gate": {"roadmap": "ask"}}}}))
        got, st = self.call("", True)                         # its newest own change
        self.assertEqual(st, 200, got)
        self.assertIn("the session's", [r["text"] for r in roadmap.load()["projects"]["p"]])

    def test_a_person_undoes_anyones(self):
        k = roadmap.add("p", "x", by="you")["item"]["id"]
        Path(self.tmp, "claude-prefs.json").write_text(json.dumps({"projects": {"p": {"gate": {"roadmap": "auto"}}}}))
        roadmap.edit("p", k, "by a session", by=self.S)
        e = next(e for e in reversed(roadmap.load()["history"]["p"]) if e["act"] == "edit")["eid"]
        got, st = self.call(e, False)
        self.assertEqual(st, 200, got)
        self.assertEqual(roadmap.load()["projects"]["p"][0]["text"], "x")


    def test_a_saves_toast_takes_back_every_change_it_wrote(self):
        import time as _t
        a = roadmap.add("p", "one", by="you")["item"]["id"]
        b = roadmap.add("p", "two", by="you")["item"]["id"]
        _t.sleep(1.1)                                # the press, a second after the adds
        since = int(_t.time())
        roadmap.edit("p", a, "one, reworded", by="you")
        roadmap.edit("p", b, "two, reworded", by="you")
        got, st = self.undo.verb("p", {"part": "roadmap", "since": since, "all": True}, session=False,
                                 who="ann", agent="", home=None, author={})
        self.assertEqual(st, 200, got)
        self.assertEqual(sorted(r["text"] for r in roadmap.load()["projects"]["p"]), ["one", "two"])


if __name__ == "__main__":
    unittest.main()
