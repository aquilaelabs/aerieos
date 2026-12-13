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


if __name__ == "__main__":
    unittest.main()
