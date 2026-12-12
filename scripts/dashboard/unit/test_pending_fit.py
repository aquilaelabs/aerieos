"""A held change carries the version of the shape it was written in, and
its stored arguments are handed to today's function by name: one that has
moved since is looked up under the name it has now, and one the function no
longer takes is said in a sentence, with nothing applied, never a TypeError
from a record that waited across an update."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pending  # noqa: E402
import roadmap  # noqa: E402


def write_json(p, d, mode=0o644):
    del mode
    Path(p).write_text(json.dumps(d))


class Fit(unittest.TestCase):
    def test_stored_names_are_fitted_to_the_function_as_it_is_now(self):
        def add(project, text, by="you", steps=(), target=""):
            return (project, text, by, steps, target)
        self.assertEqual(pending.fit(add, {"text": "a", "steps": ["x"]}), ({"text": "a", "steps": ["x"]}, ""))
        # A name that moved since the record was held.
        self.assertEqual(pending.fit(add, {"title": "a"}, {"title": "text"}), ({"text": "a"}, ""))
        # One the function no longer takes: said, and nothing to call with.
        got, why = pending.fit(add, {"text": "a", "who": "x", "shade": "red"})
        self.assertEqual(got, {})
        self.assertIn("in a shape this one no longer takes (shade, who)", why)
        self.assertIn("ask for it again", why)

        def edit(project, bug_id, by="you", **fields):
            return fields
        self.assertEqual(pending.fit(edit, {"bug_id": 3, "anything": 1}), ({"bug_id": 3, "anything": 1}, ""), "a function that takes any name takes them all")
        self.assertEqual(pending.fit(add, None), ({}, ""))


class Held(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        roadmap.configure(state=self.d, write_json=write_json)

    def test_a_held_record_says_its_version(self):
        rec = pending.hold("alpha", "roadmap", "add", {"text": "worth doing"}, "worth doing")["held"]
        self.assertEqual(rec["v"], pending.RECORD_V)
        self.assertEqual(json.loads((Path(self.d) / "pending.json").read_text())["projects"]["alpha"][0]["v"], 1)

    def test_one_held_in_an_older_shape_lands_or_says_why(self):
        self.assertFalse(roadmap.replay("alpha", "add", {"text": "from before the update"}).get("error"))
        self.assertEqual([i["text"] for i in roadmap.items("alpha")], ["from before the update"])
        got = roadmap.replay("alpha", "add", {"text": "another", "priority": "high"})
        self.assertIn("no longer takes (priority)", got["error"])
        self.assertEqual(len(roadmap.items("alpha")), 1, "nothing is applied of it")
        with mock.patch.dict(roadmap._RENAMED, {"add": {"title": "text"}}):
            self.assertFalse(roadmap.replay("alpha", "add", {"title": "under its old name"}).get("error"))
        self.assertEqual(roadmap.items("alpha")[-1]["text"], "under its old name")
        # Who it is by is the replay's to say, whatever the record holds.
        self.assertFalse(roadmap.replay("alpha", "add", {"text": "by a session", "by": "somebody"}).get("error"))


if __name__ == "__main__":
    unittest.main()
