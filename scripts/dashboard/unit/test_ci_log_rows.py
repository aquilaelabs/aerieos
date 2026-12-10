"""aerie ci-log's list of the kept logs, once a release's tag keeps one log
for several jobs: the lint, the unit tier and the browser suites run
before anything is built to publish, each adds its part under the first's
head, and the run reads as its worst job's result, where the first job to
finish said only how it went itself."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import product  # noqa: E402  (the product's names)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
AERIE = os.path.join(ROOT, "scripts", "aerie")


class Rows(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        # A space of the test's own naming: the verb finds the space it is
        # run from by its place under the workspace, which a CI runner's
        # checkout is not in (the rehearsal of 14 Nov listed nothing there).
        self.logs = os.path.join(self.d, "cirows")
        os.makedirs(self.logs)

    def keep(self, name, text, age):
        p = os.path.join(self.logs, name + ".log")
        with open(p, "w") as f:
            f.write(text)
        os.utime(p, (1_700_000_000 - age, 1_700_000_000 - age))

    def listed(self):
        env = product.unset(dict(os.environ), "ACCOUNT_UID", "PROJECT", "READS", "CILOG_PROJECT")
        p = subprocess.run(["bash", AERIE, "ci-log", "--list", "--project", "cirows"], cwd=ROOT, capture_output=True,
                           text=True, check=False, env=dict(env, AERIE_RELAYED="1", AERIE_CI_LOG_DIR=self.d))
        self.assertEqual(p.returncode, 0, p.stderr)
        return {ln.split()[0]: ln for ln in p.stdout.splitlines() if ln.startswith("  ")}

    def test_a_run_of_several_jobs_reads_as_its_worst(self):
        self.keep("900-1", "# build image on o/aerieos\nrun: 900\n\nlint: clean\n\nresult: success\n\n== unit ==\nOK\n\nresult: success\n"
                           "\n== dashboard ==\nFAIL  a check\n\nresult: failure\n\n== the run ==\njob build: skipped\nresult: failure\n", 30)
        self.keep("901-1", "# lint on o/aerieos\n\nresult: success\n\n== unit ==\nresult: success\n", 20)
        self.keep("902-1", "# build image on o/aerieos\n\nresult: success\n\n== unit ==\nresult: cancelled\n", 10)
        self.keep("903-1", "# dashboard tests on o/aerieos\n\nstill going\n", 0)
        got = self.listed()
        self.assertRegex(got["900-1"], r"build image\s+failure")
        self.assertRegex(got["901-1"], r"lint\s+success")
        self.assertRegex(got["902-1"], r"build image\s+" + "cancel" + "led")     # GitHub's own spelling of it
        self.assertIn("(unfinished)", got["903-1"])

    def reason(self, text):
        self.keep("950-1", text, 5)
        p = subprocess.run(["bash", AERIE, "ci-log", "--list", "--project", "cirows"], cwd=ROOT, capture_output=True,
                           text=True, check=False,
                           env=dict(product.unset(dict(os.environ), "ACCOUNT_UID", "PROJECT", "READS", "CILOG_PROJECT"),
                                    AERIE_RELAYED="1", AERIE_CI_LOG_DIR=self.d))
        self.assertEqual(p.returncode, 0, p.stderr)
        lines = p.stdout.splitlines()
        at = next(i for i, ln in enumerate(lines) if ln.split()[:1] == ["950-1"])
        return lines[at + 1].strip() if at + 1 < len(lines) and "\u21b3" in lines[at + 1] else ""

    def test_the_reason_is_a_failed_test_not_a_tests_expected_output(self):
        why = self.reason("# lint on o/aerieos\n\nlint: clean\n\nresult: success\n\n== unit ==\n"
                          f"{product.said} ERROR: adb shell is not root\n"
                          "FAIL: test_what (test_sig.Signer.test_what)\nERROR: test_b (test_x.X.test_b)\n"
                          "Ran 3000 tests in 50s\n\nFAILED (failures=11, errors=1)\n\nresult: failure\n")
        self.assertIn("unit: FAIL: test_what (test_sig.Signer.test_what) (failures=11, errors=1)", why)
        self.assertNotIn("adb shell", why)

    def test_an_error_line_in_a_part_that_passed_is_not_the_reason(self):
        why = self.reason("# build image on o/aerieos\n\nlint: clean\n\nresult: success\n\n== dashboard ==\n"
                          f"{product.said} == git.mjs ==\nPASS  a refused push says why (remote: error: denied)\n\n"
                          "result: success\n\n== the run ==\njob build: success\njob bundle: failure\n"
                          "result: failure\n")
        self.assertIn("job bundle failed: a hosted job, whose log is on the run page", why)
        self.assertNotIn("git.mjs", why)

    def test_a_failed_suite_is_named_by_its_failed_check(self):
        why = self.reason("# dashboard tests on o/aerieos\n\n"
                          f"{product.said} == home.mjs ==\nPASS  one\n: error: a thing a check printed\n"
                          "[+1.20s] FAIL  the card is drawn\n1 passed, 1 failed\n\nresult: failure\n")
        self.assertIn("home.mjs: [+1.20s] FAIL  the card is drawn", why)

    def test_a_run_still_going_says_what_it_has_met(self):
        why = self.reason("# dashboard tests on o/aerieos\n\n"
                          f"{product.said} == home.mjs ==\nlocator.click: Timeout 30000ms exceeded.\n")
        self.assertIn("home.mjs: locator.click: Timeout 30000ms exceeded.", why)

    def test_every_job_adds_to_the_runs_log_and_none_begins_it_again(self):
        # The workflows that keep a log: the head is written only where the
        # log is new, so a later job of the same run cannot take what an
        # earlier one wrote.
        for wf, opens in (("lint.yml", 2), ("dashboard.yml", 1), ("build-image.yml", 1)):
            with open(os.path.join(ROOT, ".github", "workflows", wf), encoding="utf-8") as f:
                text = f.read()
            self.assertEqual(text.count('if [ -s "$log" ]; then'), opens, wf)
            for block in text.split('if [ -s "$log" ]; then')[1:]:
                self.assertIn('} > "$log"', block.split("\n          fi\n")[0], wf)
            # ...and nothing writes over it outside that guard.
            self.assertEqual(text.count('} > "$log"'), opens, wf)


if __name__ == "__main__":
    unittest.main()
