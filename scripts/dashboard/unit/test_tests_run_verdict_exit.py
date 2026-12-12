"""aerie tests run fails when its verdict names failures.

A test command that exits 0 with FAIL lines or a crashed file in its log
ended "exits 0: the test command passed" under a verdict that said
otherwise: the fallback that was to make the exit 1 never applied, since the
exit was always set by then. The line that reads the verdict is run here
with each verdict and each exit the command can have had."""
import os
import re
import subprocess
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
AERIE = os.path.normpath(os.path.join(HERE, "..", "..", "aerie"))


def verdict_line():
    with open(AERIE, encoding="utf-8") as f:
        src = f.read()
    m = re.search(r'^ +(tests_verdict "\$log" \|\|.*)$', src, re.M)
    assert m, "aerie tests run reads its verdict"
    return m.group(1)


class VerdictExit(unittest.TestCase):
    def ended(self, rc, verdict):
        script = f'set -euo pipefail; log=x; rc={rc}; tests_verdict() {{ return {verdict}; }}; {verdict_line()}; echo "$rc"'
        p = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout.strip()

    def test_a_verdict_of_failures_under_an_exit_of_zero_is_a_failure(self):
        self.assertEqual(self.ended(0, 1), "1")

    def test_the_commands_own_exit_is_kept_when_it_failed(self):
        self.assertEqual(self.ended(7, 1), "7")
        self.assertEqual(self.ended(7, 0), "7")

    def test_a_clean_verdict_under_a_clean_exit_passes(self):
        self.assertEqual(self.ended(0, 0), "0")


if __name__ == "__main__":
    unittest.main()
