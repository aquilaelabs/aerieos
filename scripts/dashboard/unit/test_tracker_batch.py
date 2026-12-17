"""A batch is one seat's (tracker.py): the session that opened it folds
its own changes into it, anyone else's change lands in the log at once,
and a revert that would undo somebody else's change is refused, asked and
put back under one hold of the lock."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import agents   # noqa: E402
import roadmap  # noqa: E402

S = agents.SESSION_WORD


def write_json(path, data, mode=0o644):
    del mode
    with open(path, "w") as f:
        json.dump(data, f)


class Batch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.who = "ann"
        roadmap.configure(write_json=write_json, state=self.tmp, actor=lambda: self.who)
        was = {k: os.environ.get(k) for k in ("AERIE_SLOT", "AERIE_AGENT")}
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v) for k, v in was.items()])
        self.sit("ann", "1")

    def sit(self, who, slot):
        self.who = who
        os.environ["AERIE_SLOT"] = slot

    def rows(self):
        return [r["text"] for r in roadmap.load()["projects"].get("alpha") or []]

    def batch(self):
        return roadmap.load()["batch"]["alpha"]

    def test_its_own_changes_fold_into_it_and_go_back_with_it(self):
        roadmap.add("alpha", "before", by=S)
        self.assertTrue(roadmap.begin("alpha").get("ok"))
        roadmap.add("alpha", "mine", by=S)
        roadmap.add("alpha", "mine too", by=S)
        self.assertEqual((len(self.batch()["events"]), self.batch()["others"]), (2, 0))
        self.assertEqual(roadmap.revert("alpha"), {"ok": True, "dropped": 2})
        self.assertEqual(self.rows(), ["before"])

    def test_another_persons_session_is_not_swept_into_it(self):
        self.assertTrue(roadmap.begin("alpha").get("ok"))
        roadmap.add("alpha", "ann's", by=S)
        self.sit("bob", "1")
        roadmap.add("alpha", "bob's", by=S)
        self.assertEqual((len(self.batch()["events"]), self.batch()["others"]), (1, 1))
        self.assertIn("bob's", [e.get("text") for e in roadmap.history("alpha")], "logged at once, under his name")
        self.sit("ann", "1")
        said = "somebody else has changed this list since the batch opened; reverting would undo their work too. Commit it and correct what is wrong."
        self.assertEqual(roadmap.revert_blocked("alpha"), said)
        self.assertEqual(roadmap.revert("alpha"), {"error": said})
        self.assertEqual(self.rows(), ["ann's", "bob's"])
        self.assertTrue(roadmap.commit("alpha").get("ok"))
        self.assertEqual(self.rows(), ["ann's", "bob's"])

    def test_the_same_persons_second_session_is_not_either(self):
        self.assertTrue(roadmap.begin("alpha").get("ok"))
        self.sit("ann", "2")
        roadmap.add("alpha", "from the second slot", by=S)
        self.sit("ann", "1")
        self.assertEqual((self.batch()["events"], self.batch()["others"]), ([], 1))
        self.assertIn("somebody else has changed", roadmap.revert("alpha")["error"])
        self.assertEqual(self.rows(), ["from the second slot"])

    def test_a_persons_change_still_refuses_in_its_own_words(self):
        self.assertTrue(roadmap.begin("alpha").get("ok"))
        roadmap.add("alpha", "typed on the page", by="you")
        self.assertIn("the operator has changed this list", roadmap.revert("alpha")["error"])
        self.assertEqual(self.rows(), ["typed on the page"])

    def test_the_guard_is_asked_inside_the_lock_that_puts_the_rows_back(self):
        # A change that lands after the guard was asked and before the rows
        # go back: the revert asks again under its own hold, so there is no
        # such moment. Stood in for by a guard that answers once from outside.
        self.assertTrue(roadmap.begin("alpha").get("ok"))
        roadmap.add("alpha", "mine", by=S)
        t = roadmap._tracker
        real = t.revert_blocked

        def then_somebody_writes(project):
            why = real(project)
            self.sit("bob", "1")
            roadmap.add("alpha", "between the two", by=S)
            self.sit("ann", "1")
            return why
        t.revert_blocked = then_somebody_writes
        self.addCleanup(delattr, t, "revert_blocked")
        self.assertIsNone(t.revert_blocked("alpha"))
        self.assertIn("somebody else has changed", roadmap.revert("alpha")["error"])
        self.assertEqual(self.rows(), ["mine", "between the two"])

    def test_a_batch_opened_before_seats_were_kept_reads_as_it_did(self):
        self.assertTrue(roadmap.begin("alpha").get("ok"))
        d = roadmap.load()
        for k in ("seat", "others"):
            d["batch"]["alpha"].pop(k)
        roadmap.save(d)
        self.sit("bob", "3")
        roadmap.add("alpha", "any session's", by=S)
        self.assertEqual(len(self.batch()["events"]), 1)
        self.assertEqual(roadmap.revert("alpha"), {"ok": True, "dropped": 1})


class Coalesce(unittest.TestCase):
    """A batch's commit folds its events into what happened and loses none
    of it: a reword and details on one item are two events, an add then its
    details logs the add with its own words, and steps are told apart by
    the number they were first given, so a step edited after the one above
    it was removed is not folded into that removal."""
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        roadmap.configure(write_json=write_json, state=self.tmp, actor=lambda: "ann")
        was = os.environ.get("AERIE_SLOT")
        self.addCleanup(lambda: os.environ.pop("AERIE_SLOT", None) if was is None else os.environ.__setitem__("AERIE_SLOT", was))
        os.environ["AERIE_SLOT"] = "1"

    def committed(self):
        roadmap.commit("alpha")
        return [(e["act"], e.get("text")) for e in reversed(roadmap.history("alpha"))]

    def test_a_reword_and_details_are_both_kept(self):
        n = roadmap.add("alpha", "a goal", by=S)["item"]["id"]
        roadmap.begin("alpha")
        roadmap.edit("alpha", n, "a better goal", by=S)
        roadmap.set_info("alpha", n, "the why", by=S)
        got = self.committed()
        self.assertIn(("edit", "a better goal"), got)
        self.assertIn(("info", "the why"), got)

    def test_an_add_then_its_details_keeps_the_adds_words(self):
        roadmap.begin("alpha")
        n = roadmap.add("alpha", "a goal", by=S)["item"]["id"]
        roadmap.set_info("alpha", n, "the details paragraph", by=S)
        got = self.committed()
        self.assertIn(("add", "a goal"), got)
        self.assertIn(("info", "the details paragraph"), got)

    def test_a_step_removed_then_the_next_edited_are_both_kept(self):
        n = roadmap.add("alpha", "a goal", steps=["one", "two", "three"], by=S)["item"]["id"]
        roadmap.begin("alpha")
        roadmap.remove("alpha", n, step=0, by=S)
        roadmap.edit("alpha", n, "two, reworded", step=0, by=S)
        got = self.committed()
        self.assertIn("remove-step", [a for a, _ in got])
        self.assertIn(("edit-step", "two, reworded"), got)


class Unlogged(unittest.TestCase):
    """Every write is logged and counted: a step reordered by a person while
    a session's batch is open is in the History and refuses the batch's
    revert; a repeated move by somebody else, or during a batch, is a line
    of its own rather than folded into the last."""
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.who = "ann"
        roadmap.configure(write_json=write_json, state=self.tmp, actor=lambda: self.who)
        was = os.environ.get("AERIE_SLOT")
        self.addCleanup(lambda: os.environ.pop("AERIE_SLOT", None) if was is None else os.environ.__setitem__("AERIE_SLOT", was))
        os.environ["AERIE_SLOT"] = "1"

    def test_a_step_reorder_is_logged_and_blocks_a_revert(self):
        n = roadmap.add("alpha", "a goal", steps=["one", "two"], by=S)["item"]["id"]
        roadmap.begin("alpha")
        roadmap.add("alpha", "the session's", by=S)
        roadmap.move("alpha", n, step=0, dir=1, by="you")
        self.assertIn("moved-step", [e["act"] for e in roadmap.history("alpha")])
        self.assertTrue(roadmap.revert_blocked("alpha"))

    def test_step_to_is_logged(self):
        n = roadmap.add("alpha", "a goal", steps=["one", "two", "three"], by="you")["item"]["id"]
        roadmap.step_to("alpha", n, 0, 3, by="you")
        e = next(e for e in roadmap.history("alpha") if e["act"] == "moved-step")
        self.assertEqual((e["from"], e["to"], e["text"]), (1, 3, "one"))

    def test_a_move_by_somebody_else_is_its_own_line(self):
        roadmap.add("alpha", "a", by="you")
        roadmap.add("alpha", "b", by="you")
        roadmap.add("alpha", "c", by="you")
        first = roadmap.load()["projects"]["alpha"][0]["id"]
        roadmap.move("alpha", first, dir=1, by="you")
        self.who = "bob"
        roadmap.move("alpha", first, dir=1, by="you")
        self.assertEqual(len([e for e in roadmap.history("alpha") if e["act"] == "moved"]), 2)


class InsideABatch(unittest.TestCase):
    """What a batch did is read with the history: an item dropped inside an
    open batch is put back by restore before the batch commits; and a bugs
    revert moves the count an open tab is told by."""
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        roadmap.configure(write_json=write_json, state=self.tmp, actor=lambda: "ann")
        was = os.environ.get("AERIE_SLOT")
        self.addCleanup(lambda: os.environ.pop("AERIE_SLOT", None) if was is None else os.environ.__setitem__("AERIE_SLOT", was))
        os.environ["AERIE_SLOT"] = "1"

    def test_an_item_dropped_inside_a_batch_is_restored(self):
        n = roadmap.add("alpha", "a goal", by=S)["item"]["id"]
        roadmap.begin("alpha")
        roadmap.remove("alpha", n, by=S)
        got = roadmap.restore("alpha", n, by=S)
        self.assertTrue(got.get("ok"), got)
        self.assertIn("a goal", [r["text"] for r in roadmap.load()["projects"]["alpha"]])

    def test_a_bugs_revert_moves_the_count(self):
        import bugs
        from pathlib import Path
        (Path(self.tmp) / "ws" / "alpha").mkdir(parents=True)
        bugs.configure(write_json=write_json, state=self.tmp, workspace=str(Path(self.tmp) / "ws"))
        bugs.begin("alpha")
        bugs.add("alpha", "a slip", by=S)
        before = bugs.revisions().get("alpha")
        self.assertTrue(bugs.revert("alpha").get("ok"))
        self.assertNotEqual(bugs.revisions().get("alpha"), before)


class SendBySid(unittest.TestCase):
    """A send marks the step it typed, found by the number it was first
    given after the line went: a step removed above it meanwhile no longer
    puts the mark on the step that moved into its place."""
    def test_a_step_removed_while_the_line_is_typed(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        def tell(session, line, sessions):
            roadmap.remove("alpha", n, step=0, by="you")    # step one goes while step two is typed
            return {"sent": True}
        roadmap.configure(write_json=write_json, state=tmp, actor=lambda: "ann", tell=tell, tmux_name=lambda *a: "claude-alpha")
        n = roadmap.add("alpha", "a goal", steps=["one", "two", "three"], by="you")["item"]["id"]
        roadmap.load()
        import time as _t
        rows = roadmap.load()["projects"]["alpha"]
        rows[0]["steps"][0]["sent"] = int(_t.time())             # step one went already
        write_json(os.path.join(tmp, "roadmap.json"), {**roadmap.load(), "projects": {"alpha": rows}})
        got = roadmap.send("alpha", n, step=1, sessions={"claude-alpha"})
        self.assertTrue(got.get("ok"), got)
        steps = roadmap.load()["projects"]["alpha"][0]["steps"]
        self.assertEqual([(st["text"], bool(st.get("sent"))) for st in steps], [("two", True), ("three", False)])


class NotebookRevert(unittest.TestCase):
    """One revert across the roadmap and the tracker, under both locks at
    once: it lands whole, and a lock taken again inside it does not stall."""
    def test_both_halves_go_back_together(self):
        import bugs
        import notebook
        from pathlib import Path
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        was = os.environ.get("AERIE_SLOT")
        self.addCleanup(lambda: os.environ.pop("AERIE_SLOT", None) if was is None else os.environ.__setitem__("AERIE_SLOT", was))
        os.environ["AERIE_SLOT"] = "1"
        (Path(tmp) / "ws" / "alpha").mkdir(parents=True)
        roadmap.configure(write_json=write_json, state=tmp, actor=lambda: "ann")
        bugs.configure(write_json=write_json, state=tmp, workspace=str(Path(tmp) / "ws"))
        notebook.configure(roadmap_mod=roadmap, bugs_mod=bugs)
        self.assertTrue(notebook.begin("alpha", by=S).get("ok"))
        roadmap.add("alpha", "the session's item", by=S)
        bugs.add("alpha", "the session's bug", by=S)
        got = notebook.revert("alpha")
        self.assertTrue(got.get("ok"), got)
        self.assertEqual((roadmap.load()["projects"].get("alpha"), bugs.payload("alpha")["bugs"]), ([], []))


if __name__ == "__main__":
    unittest.main()
