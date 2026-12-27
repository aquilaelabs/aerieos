"""A rule's check held to its files: one that begins `touched:` is a gate's
only for a change that touches one of the rule's files, so a check that
costs minutes (an app's own test task) is paid by the changes it is about.
Asked for by name it runs as any check does, without the word."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

CHECK = os.path.join(os.path.dirname(__file__), "..", "..", "lib", "rules-check.py")
RULES = [{"name": "lint", "paths": ["scripts"], "check": "true"},
         {"name": "app-tests", "paths": ["apps/android"], "check": "touched: echo ran-the-app-tests"},
         {"name": "everywhere", "paths": [], "check": "touched: true"},
         {"name": "words", "paths": ["docs"], "text": "no check"}]


def run(*args, rules=RULES):
    tree = tempfile.mkdtemp()
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        f.write(json.dumps(rules))
    r = subprocess.run([sys.executable, CHECK, tree, *args], capture_output=True, text=True,
                       env=dict(os.environ, RULES_JSON_FILE=f.name), check=False)
    os.unlink(f.name)
    os.rmdir(tree)
    return r.returncode, r.stdout


class Touched(unittest.TestCase):
    def test_a_gate_plans_it_only_for_a_change_to_its_files(self):
        self.assertEqual(run("--names", "--touched", "scripts/aerie", "docs/api.md")[1].split(), ["lint", "everywhere"])
        self.assertEqual(run("--names", "--touched", "apps/android/app/src/main/A.kt")[1].split(), ["lint", "app-tests", "everywhere"])
        self.assertEqual(run("--names", "--touched")[1].split(), ["lint", "everywhere"], "a change of no file touches none")

    def test_every_check_is_named_where_nobody_says_what_changed(self):
        self.assertEqual(run("--names")[1].split(), ["lint", "app-tests", "everywhere"])

    def test_asked_for_by_name_it_runs_without_the_word(self):
        code, out = run("app-tests")
        self.assertEqual(code, 0, out)
        self.assertIn("== app-tests: echo ran-the-app-tests", out)
        self.assertIn("ran-the-app-tests", out)
        self.assertIn("PASS  app-tests (exit 0)", out)

    def test_a_check_that_is_the_word_alone_is_no_check(self):
        code, out = run("--names", rules=[{"name": "empty", "paths": ["a"], "check": "touched:"}])
        self.assertEqual((code, out.strip()), (0, ""))


if __name__ == "__main__":
    unittest.main()
