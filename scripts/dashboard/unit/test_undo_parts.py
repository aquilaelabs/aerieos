"""The one undo in the parts that are not numbered lists: a rule
reworded from the tab is taken back by itself, a design save is put back
as the record stood, and a memory write puts back every file it changed,
refused where the file was written since outside the notebook."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import design   # noqa: E402
import memory   # noqa: E402
import rules    # noqa: E402


def write_json(p, d, mode=0o644):
    Path(p).write_text(json.dumps(d))


class Parts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ws = Path(self.tmp) / "ws"
        (self.ws / "p").mkdir(parents=True)

    def test_a_reworded_rule_is_taken_back_by_itself(self):
        rules.configure(write_json=write_json, state=self.tmp, actor=lambda: "ann")
        rules.replace("p", [{"name": "tests", "text": "run them"}, {"name": "lint", "text": "lint it"}])
        rules.replace("p", [{"name": "tests", "text": "run them all"}, {"name": "lint", "text": "lint it twice"}])
        e = next(e for e in rules.history("p") if e["act"] == "edit" and e["name"] == "tests")
        got = rules.undo("p", e["eid"])
        self.assertTrue(got.get("ok"), got)
        self.assertEqual({r["name"]: r["text"] for r in rules.payload("p")["rules"]},
                         {"tests": "run them", "lint": "lint it twice"})

    def test_a_design_save_is_put_back(self):
        design.configure(workspace=str(self.ws), state=self.tmp, write_json=write_json)
        lang = {"themes": [{"name": "Day", "mode": "light", "colors": [{"name": "bg", "hex": "#ffffff", "means": "the page"}]}]}
        design.save("p", {"language": lang, "pages": []}, "ann")
        design.save("p", {"language": {"themes": []}, "pages": []}, "ann")
        last = design.history("p")[0]
        got, st = design.undo("p", last["eid"], "ann")
        self.assertEqual(st, 200, got)
        self.assertEqual([t["name"] for t in design.view("p")["language"]["themes"]], ["Day"])
        first = design.history("p")[-1]
        self.assertEqual(design.undo("p", first["eid"], "ann")[1], 409, "refused once a later save landed")

    def test_a_memory_write_is_put_back_and_refused_over_a_direct_write(self):
        home = Path(self.tmp) / "home"
        memory.configure(run=None, workspace=str(self.ws), claude_projects=str(home / ".claude" / "projects"),
                         tmux_name=None, write_json=write_json, state=self.tmp)
        memory.configure_log(write_json=write_json, state=self.tmp, actor=lambda: "ann")
        got = memory.create("p", "a-note", "A note", "what it is", "project", "first body")
        self.assertTrue(got.get("ok"), got)
        d = memory.memory_dir("p")
        e = memory.history("p", "ann")[0]
        self.assertTrue(memory.undo("p", e["eid"]).get("ok"))
        self.assertFalse((d / "a-note.md").exists(), "the memory it wrote is gone again")
        memory.create("p", "b-note", "B note", "what it is", "project", "body")
        e = memory.history("p", "ann")[0]
        (d / "b-note.md").write_text("written by the agent directly\n")
        self.assertIn("outside the notebook", memory.undo("p", e["eid"]).get("error", ""))


    def test_one_history_merges_the_asked_parts_without_what_an_undo_puts_back(self):
        import pending
        import undo
        rules.configure(write_json=write_json, state=self.tmp, actor=lambda: "ann")
        design.configure(workspace=str(self.ws), state=self.tmp, write_json=write_json)
        undo.configure(roadmap=None, bugs=None, rules=rules, design=design, memory=None, wiki=None, pending_mod=pending)
        rules.replace("p", [{"name": "tests", "text": "run them"}])
        design.save("p", {"language": {"themes": []}, "pages": []}, "ann")
        got = undo.history("p", ["rules", "design"], "ann")
        self.assertEqual(sorted(e["part"] for e in got), ["design", "rules"])
        self.assertTrue(all(e.get("eid") and "before" not in e for e in got))
        self.assertEqual([e["part"] for e in undo.history("p", ["rules"], "ann", find="run them")], ["rules"])


if __name__ == "__main__":
    unittest.main()
