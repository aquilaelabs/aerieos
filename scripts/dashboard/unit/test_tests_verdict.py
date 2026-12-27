"""What `aerie tests run` says of its own log (lib/tests-verdict.py): a suite
is named with the browser it ran in, each browser's failure is its own, and
one that passed when run again is flaky and no failure. A heading with a
browser in it was no heading, so a run where everything passed ended with
"that log has no test output in it" and an exit of 1."""
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.normpath(os.path.join(HERE, "..", "..", "lib"))
RUN = open(os.path.join(HERE, "..", "test", "run.sh"), encoding="utf-8").read()


class Verdict(unittest.TestCase):
    def read(self, *lines):
        with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False, encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        self.addCleanup(os.unlink, f.name)
        p = subprocess.run([sys.executable, os.path.join(LIB, "tests-verdict.py")], capture_output=True, text=True, check=False,
                           env={**os.environ, "AERIE_VERDICT_LOG": f.name, "PYTHONPATH": LIB})
        return p.returncode, p.stdout + p.stderr

    def test_a_suite_named_with_its_browser_is_read(self):
        code, said = self.read("[aerie] == home.mjs [chromium] ==", "PASS  a", "2 passed, 0 failed in 3.0s",
                               "[aerie] == home.mjs [webkit] ==", "PASS  a", "2 passed, 0 failed in 3.0s")
        self.assertEqual((code, said.strip()), (0, "all 2 suites passed: 4 checks"))

    def test_one_browsers_failure_passed_alone_is_flaky(self):
        code, said = self.read("[aerie] == git.mjs [chromium] ==", "5 passed, 0 failed in 3.0s",
                               "[aerie] == git.mjs [firefox] ==", "FAIL  [+1.0s] the press", "4 passed, 1 failed in 3.0s",
                               "[aerie] == git.mjs [firefox] again ==", "5 passed, 0 failed in 3.0s")
        self.assertEqual(code, 0, said)
        self.assertIn("git.mjs [firefox]  the press", said)
        self.assertNotIn("git.mjs [chromium]", said)

    def test_a_failure_that_was_not_run_again_is_one(self):
        code, said = self.read("[aerie] == git.mjs [firefox] ==", "FAIL  the press", "4 passed, 1 failed in 3.0s")
        self.assertEqual(code, 1)
        self.assertIn("git.mjs [firefox]  1 failed", said)

    def test_a_heading_with_no_browser_still_is(self):
        self.assertEqual(self.read("[aerie] == home.mjs ==", "2 passed, 0 failed")[0], 0)

    def test_a_reruns_log_is_there_before_it_is_read(self):
        made, started = RUN.index(': > "${rlogs[k]}"'), RUN.index('bash "$0" "${failed[k]}" > "${rlogs[k]}"')
        self.assertLess(made, started)


if __name__ == "__main__":
    unittest.main()
