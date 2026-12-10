"""What a suite started and left ends with the suite.

A suite that runs a server of its own and stops before ending it (a check
that threw, a time limit) left that server running from the run's copy of
the tree for hours after the run, one an engine. The harness runs each
suite as a process group and ends the group when the suite has ended:
run.sh's own lines, run here with a stand-in for node that leaves a child."""
import os
import shutil
import stat
import subprocess
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
RUN = os.path.abspath(os.path.join(HERE, "..", "test", "run.sh"))
with open(RUN, encoding="utf-8") as f:
    SRC = f.read()


def function(name):
    start = SRC.index(f"\n{name}() {{\n") + 1
    return SRC[start:SRC.index("\n}\n", start) + 3]


def the_run():
    """From the suite's start to where its pid is let go."""
    start = SRC.index('    DASHBOARD_TEST_URL="http://127.0.0.1:$PORT/" DASHBOARD_TEST_CHROME="$CHROME" \\\n')
    end = SRC.index('    suite_pid=""\n', start) + len('    suite_pid=""\n')
    return SRC[start:end]


def alive(pid):
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


class SuiteGroup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.left = os.path.join(self.tmp, "left.pid")
        node = os.path.join(self.tmp, "node")
        # The suite's stand-in: starts a server that outlives it, and ends.
        with open(node, "w") as f:
            f.write(f'#!/bin/bash\n$LEFT &\necho $! > {self.left}\nexit "${{SUITE_RC:-0}}"\n')
        os.chmod(node, os.stat(node).st_mode | stat.S_IXUSR)

    def run_suite(self, left, rc=0):
        script = ("set -uo pipefail\nPORT=1 CHROME= engine=chromium PW_BROWSERS= S=" + self.tmp + " rc=0\n"
                  + function("suite_group_end") + the_run() + 'echo "rc=$rc"\n')
        env = {"PATH": self.tmp + ":" + os.environ.get("PATH", "/usr/bin:/bin"), "LEFT": left, "SUITE_RC": str(rc)}
        r = subprocess.run(["bash", "-c", script, "run.sh", "suite.mjs"], capture_output=True, text=True, env=env,
                           timeout=60, check=False)
        with open(self.left, encoding="utf-8") as f:
            pid = int(f.read())
        self.addCleanup(lambda: alive(pid) and os.kill(pid, 9))
        return r, pid

    def test_a_server_the_suite_left_is_ended_with_it(self):
        r, pid = self.run_suite("sleep 300")
        self.assertIn("rc=0", r.stdout, r.stderr)
        self.assertFalse(alive(pid), "what the suite left is gone when the suite has ended")

    def test_one_that_ignores_the_ask_is_ended_anyway_and_the_suites_verdict_is_kept(self):
        t0 = time.time()
        r, pid = self.run_suite("bash -c 'trap \"\" TERM; sleep 300'", rc=1)
        self.assertIn("rc=1", r.stdout, r.stderr)
        self.assertFalse(alive(pid))
        self.assertLess(time.time() - t0, 30)

    def test_a_suite_that_left_nothing_ends_as_before(self):
        r, _pid = self.run_suite("true")
        self.assertIn("rc=0", r.stdout, r.stderr)
        self.assertEqual(r.stderr, "")


if __name__ == "__main__":
    unittest.main()
