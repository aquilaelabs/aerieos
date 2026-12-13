"""The design record has a revision like the other parts of the notebook:
a save that names the one it read is refused once another landed since,
and a session's save held for approval carries the revision it was asked
over, so approving it after a person's save is refused rather than put over
theirs. Write the file refuses a link in the tree rather than writing
through it."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import design  # noqa: E402
import pending  # noqa: E402


def write_json(p, d, mode=0o644):
    Path(p).write_text(json.dumps(d))


LANG = {"themes": [{"name": "Day", "mode": "light", "colors": [{"name": "bg", "hex": "#ffffff", "means": "the page"}]}]}


class Rev(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (Path(self.tmp) / "ws" / "p").mkdir(parents=True)
        design.configure(workspace=str(Path(self.tmp) / "ws"), state=self.tmp, write_json=write_json)

    def test_a_save_over_a_newer_one_is_refused(self):
        r0 = design.view("p")["rev"]
        a, st = design.save("p", {"language": LANG, "pages": [], "rev": r0}, "alice")
        self.assertEqual((st, bool(a.get("ok"))), (200, True))
        self.assertNotEqual(a["rev"], r0)
        b, st = design.save("p", {"language": {"themes": []}, "pages": [], "rev": r0}, "bob")
        self.assertEqual(st, 200)
        self.assertEqual(b["conflict"]["rev"], a["rev"])
        self.assertEqual([t["name"] for t in design.view("p")["language"]["themes"]], ["Day"], "nothing written")

    def test_a_held_save_approved_after_a_persons_is_refused(self):
        with mock.patch.object(pending, "mode", return_value="ask"), \
             mock.patch.object(pending, "hold", return_value={"held": {"summary": "x"}}) as hold:
            got, st = design.verb("p", {"action": "save", "language": {"themes": []}, "pages": []}, "s", True)
        self.assertEqual(st, 202)
        args = hold.call_args.args[3]
        self.assertTrue(args.get("rev"), "the held save carries the revision it was asked over")
        design.save("p", {"language": LANG, "pages": []}, "alice")
        self.assertIn("error", design.replay("p", "save", args))
        self.assertEqual([t["name"] for t in design.view("p")["language"]["themes"]], ["Day"])

    def test_write_the_file_refuses_a_link(self):
        outside = Path(self.tmp) / "outside.txt"
        outside.write_text("keep me")
        docs = Path(self.tmp) / "ws" / "p" / "docs"
        docs.mkdir()
        (docs / "design-language.md").symlink_to(outside)
        got, st = design.write_file("p")
        self.assertEqual(st, 409)
        self.assertEqual(outside.read_text(), "keep me")


if __name__ == "__main__":
    unittest.main()
