"""aerie ends quietly when its reader closes early.

A session's shell can be started with the pipe signal ignored, which a
shell script cannot take back: every write after `| head` closed then said
"write error: Broken pipe" with the script's path and line. The command
begins again with the signal at its default, so the close ends it without
a word."""
import os
import subprocess
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
AERIE = os.path.normpath(os.path.join(HERE, "..", "..", "aerie"))


class ClosedPipe(unittest.TestCase):
    def run_ignoring(self, script):
        # restore_signals=False hands the child python's own ignored SIGPIPE.
        return subprocess.run(["bash", "-c", script, "bash", AERIE], capture_output=True, text=True,
                              timeout=120, check=False, restore_signals=False,
                              env=dict(os.environ, BUILDERBOT_ROLE="controller"))

    def test_a_reader_that_closes_gets_no_write_error(self):
        p = self.run_ignoring('bash "$1" help | head -n 1; echo "ended ${PIPESTATUS[0]}"')
        self.assertNotIn("Broken pipe", p.stderr)
        self.assertNotIn("write error", p.stderr)
        self.assertIn("ended 141", p.stdout, p.stdout + p.stderr)

    def test_the_arguments_and_the_whole_answer_survive_the_restart(self):
        p = self.run_ignoring('bash "$1" help roadmap')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("aerie roadmap", p.stdout)


if __name__ == "__main__":
    unittest.main()
