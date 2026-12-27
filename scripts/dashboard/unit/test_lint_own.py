"""AerieOS's own source is linted by the linter it carries, whichever aerie
is asked: an installed one is a release's, and held a tree of another line to
that release's lists. Any other repository is linted by the one asked."""
import os
import subprocess
import tempfile
import unittest

AERIE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "aerie")


class OwnLinter(unittest.TestCase):
    def tree(self, *names):
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d, True)
        for n in names:
            os.makedirs(os.path.dirname(os.path.join(d, n)), exist_ok=True)
            with open(os.path.join(d, n), "w") as f:
                f.write('echo "its own linter, given $*, once ${AERIE_LINT_OWN:-}"\n' if n == "scripts/aerie" else "\n")
        return d

    def lint(self, d):
        env = {k: v for k, v in os.environ.items() if k != "AERIE_LINT_OWN"}
        return subprocess.run(["bash", AERIE, "lint", d], capture_output=True, text=True, timeout=120, check=False, env=env, cwd=d).stdout

    def test_a_tree_of_aerieos_is_linted_by_its_own(self):
        d = self.tree("scripts/aerie", "scripts/lib/lint-checks.py", "config/templates/briefing.md")
        self.assertEqual(self.lint(d).strip(), "its own linter, given lint, once 1")

    def test_any_other_repository_runs_nothing_of_its_own(self):
        self.assertNotIn("its own linter", self.lint(self.tree("scripts/aerie", "scripts/lib/lint-checks.py")))


if __name__ == "__main__":
    unittest.main()
