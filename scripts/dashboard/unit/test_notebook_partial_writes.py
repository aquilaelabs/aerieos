"""A write over the API changes what it sends and nothing else: a bug edit
that names the title alone keeps every other field and the severity, and a
rules save that sends no list is refused rather than read as an empty one;
a rev that is not a number is said, not a crash."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import bugs  # noqa: E402
import rules  # noqa: E402


def write_json(p, d, mode=0o644):
    Path(p).write_text(json.dumps(d))


class Partial(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (Path(self.tmp) / "ws" / "p").mkdir(parents=True)
        bugs.configure(write_json=write_json, state=self.tmp, workspace=str(Path(self.tmp) / "ws"))
        rules.configure(write_json=write_json, state=self.tmp)

    def test_a_bug_edit_naming_the_title_keeps_the_rest(self):
        b = bugs.add("p", "it crashes", severity="high", area="x.py", repro="open it", notes="seen twice")["bug"]
        got, status = bugs.verb("p", "edit", {"action": "edit", "id": b["id"], "title": "it crashes on open"},
                                sessions=lambda: [], prefix="")
        self.assertEqual(status, 200, got)
        now = next(x for x in bugs.payload("p")["bugs"] if x["id"] == b["id"])
        self.assertEqual(now["title"], "it crashes on open")
        self.assertEqual((now["severity"], now.get("area"), now.get("repro"), now.get("notes")),
                         ("high", "x.py", "open it", "seen twice"))

    def test_a_rules_save_with_no_list_is_refused(self):
        rules.replace("p", [{"name": "keep", "text": "kept"}])
        _, status = rules.verb("p", "save", {"action": "save", "globals_off": []})
        self.assertEqual(status, 400)
        self.assertEqual([r["name"] for r in rules.payload("p")["rules"]], ["keep"])

    def test_a_rev_that_is_not_a_number_is_said(self):
        got, status = rules.verb("p", "save", {"action": "save", "rules": [], "rev": "abc"})
        self.assertEqual(status, 400)
        self.assertIn("rev", str(got["error"]))


    def test_an_edit_that_changes_nothing_moves_no_revision(self):
        b = bugs.add("p", "it crashes")["bug"]
        rev = next(x for x in bugs.payload("p")["bugs"] if x["id"] == b["id"])["rev"]
        bugs.edit("p", b["id"], title="it crashes")
        self.assertEqual(next(x for x in bugs.payload("p")["bugs"] if x["id"] == b["id"])["rev"], rev)


if __name__ == "__main__":
    unittest.main()
