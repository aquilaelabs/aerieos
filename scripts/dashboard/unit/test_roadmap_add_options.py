"""aerie roadmap add refuses an option it does not take.

A word shaped like an option (--info, --steps) went into the item's title
with whatever followed it, and nothing said so. It is refused by name, with
the verb that sets details named for --info, and nothing is added."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
VERBS = os.path.join(REPO, "scripts", "lib", "roadmap-verbs.py")
ROADMAP = os.path.join(REPO, "scripts", "dashboard", "roadmap.py")


class AddOptions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def add(self, *argv):
        return subprocess.run([sys.executable, VERBS, ROADMAP, "alpha", "add", *argv], capture_output=True,
                              text=True, timeout=60, check=False, cwd="/",
                              env=dict(os.environ, DASHBOARD_STATE=self.tmp.name, BUILDERBOT_ROLE="controller"))

    def rows(self):
        try:
            with open(os.path.join(self.tmp.name, "roadmap.json"), encoding="utf-8") as f:
                return (json.load(f).get("projects") or {}).get("alpha") or []
        except OSError:
            return []

    def test_an_unknown_option_is_refused_and_nothing_is_added(self):
        p = self.add("A title", "--info", "details", "--step", "one")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("--info is not an option of aerie roadmap add", p.stderr)
        self.assertIn("aerie roadmap info N", p.stderr)
        self.assertEqual(self.rows(), [])

    def test_the_options_it_takes_still_work(self):
        p = self.add("A title", "--step", "one", "--target", "0.9.0")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        row = self.rows()[0]
        self.assertEqual((row["text"], [s["text"] for s in row["steps"]], row["target"]),
                         ("A title", ["one"], "0.9.0"))

    def test_a_dash_in_a_title_is_a_title(self):
        p = self.add("move -- the separator and a-b", "--", "stays")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.rows()[0]["text"], "move -- the separator and a-b -- stays")


if __name__ == "__main__":
    unittest.main()
