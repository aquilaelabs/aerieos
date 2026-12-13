"""add --from files what the records hold, whole: a bug's notes come across
(a round trip of aerie bug show --format yaml lost them), and a record that
names AerieOS stops the file before any of it is filed, as one report is
asked, with --here answering for all of them."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.join(HERE, "..")
LIB = os.path.join(HERE, "..", "..", "lib")


class BugsFrom(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ws = Path(self.tmp) / "ws"
        (self.ws / "p").mkdir(parents=True)

    def run_verb(self, *args):
        env = {**os.environ, "DASHBOARD_STATE": self.tmp, "AERIE_WORKSPACE": str(self.ws),
               "PYTHONPATH": LIB}
        env.pop("AERIE_RELAYED", None)
        return subprocess.run([sys.executable, os.path.join(LIB, "bug-verbs.py"), os.path.join(DASH, "server.py"), "p", *args],
                              capture_output=True, text=True, env=env, cwd=self.tmp, check=False)

    def file(self, recs):
        f = Path(self.tmp) / "r.json"
        f.write_text(json.dumps({"format": 1, "kind": "bugs", "records": recs}))
        return str(f)

    def bugs(self):
        d = json.loads((Path(self.tmp) / "bugs.json").read_text()) if (Path(self.tmp) / "bugs.json").exists() else {}
        return (d.get("projects") or {}).get("p") or []

    def test_notes_come_across(self):
        r = self.run_verb("add", "--from", self.file([{"title": "it breaks", "severity": "low", "notes": "seen twice"}]))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([(b["title"], b.get("notes")) for b in self.bugs()], [("it breaks", "seen twice")])

    def test_a_record_naming_aerieos_stops_the_whole_file(self):
        r = self.run_verb("add", "--from", self.file([{"title": "a slip of ours"}, {"title": "AerieOS forgets a setting"}]))
        self.assertEqual(r.returncode, 1)
        self.assertIn("aerie report", r.stderr)
        self.assertEqual(self.bugs(), [], "nothing of the file is filed")
        r = self.run_verb("add", "--from", self.file([{"title": "a slip of ours"}, {"title": "AerieOS forgets a setting"}]), "--here")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.bugs()), 2)


class RoadmapFrom(BugsFrom):
    """A held item's details and step targets ride behind it rather than
    being dropped."""
    def run_verb(self, *args):
        env = {**os.environ, "DASHBOARD_STATE": self.tmp, "AERIE_WORKSPACE": str(self.ws), "PYTHONPATH": LIB}
        env.pop("AERIE_RELAYED", None)
        return subprocess.run([sys.executable, os.path.join(LIB, "roadmap-verbs.py"), os.path.join(DASH, "server.py"), "p", *args],
                              capture_output=True, text=True, env=env, cwd=self.tmp, check=False)

    test_notes_come_across = None
    test_a_record_naming_aerieos_stops_the_whole_file = None

    def test_a_held_items_details_ride_behind_it(self):
        (Path(self.tmp) / "claude-prefs.json").write_text(json.dumps({"projects": {"p": {"gate": {"roadmap": "ask"}}}}))
        f = Path(self.tmp) / "r.json"
        f.write_text(json.dumps({"format": 1, "kind": "roadmap", "records": [
            {"text": "a goal", "info": "the why", "steps": [{"text": "one", "info": "how", "target": "1.0.0"}]}]}))
        r = self.run_verb("add", "--from", str(f))
        self.assertEqual(r.returncode, 10, r.stderr + r.stdout)
        held = json.loads((Path(self.tmp) / "pending.json").read_text())
        rows = [x for x in (held.get("projects") or {}).get("p") or [] if x.get("kind") == "roadmap"]
        self.assertEqual(sorted(x["verb"] for x in rows), ["add", "info", "info", "target-step"])


class StepsByFirstNumber(RoadmapFrom):
    """A step named by the number it was first given is found where it
    is now, so a run of step verbs on one item does not drift when a removal
    shifts the places after it."""
    test_a_held_items_details_ride_behind_it = None

    def test_a_removal_then_the_next_by_its_first_number(self):
        f = Path(self.tmp) / "r.json"
        f.write_text(json.dumps({"format": 1, "kind": "roadmap", "records": [{"text": "a goal", "steps": [
            {"text": "one"}, {"text": "two"}, {"text": "three"}, {"text": "four"}]}]}))
        self.assertEqual(self.run_verb("add", "--from", str(f)).returncode, 0)
        n = json.loads((Path(self.tmp) / "roadmap.json").read_text())["projects"]["p"][0]["id"]
        for args in (("step", "rm", f"R{n}.2"), ("step", "rm", f"R{n}.3"), ("step", "done", f"R{n}.4")):
            r = self.run_verb(*args)
            self.assertEqual(r.returncode, 0, r.stderr)
        steps = json.loads((Path(self.tmp) / "roadmap.json").read_text())["projects"]["p"][0]["steps"]
        self.assertEqual([(st["text"], bool(st.get("done"))) for st in steps], [("one", False), ("four", True)])


if __name__ == "__main__":
    unittest.main()
