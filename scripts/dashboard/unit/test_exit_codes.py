"""How a verb ends, by its exit code: done 0, failed or refused 1, held 10
(asked, waiting for a person), denied 11 (a person said no), unanswered 12
(nobody answered while the verb waited). A script tells them apart without
reading the words; held used to be 0, the same as done, and a No and
silence both 1, the same as any failure."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.join(HERE, "..")
LIB = os.path.join(HERE, "..", "..", "lib")
sys.path.insert(0, LIB)
import say  # noqa: E402
import waits  # noqa: E402
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import product  # noqa: E402  (the names table's reader, in the library)


class TheCodes(unittest.TestCase):
    def test_they_are_five_and_apart(self):
        codes = (0, 1, say.EXIT_HELD, say.EXIT_DENIED, say.EXIT_UNANSWERED)
        self.assertEqual(codes, (0, 1, 10, 11, 12))
        self.assertEqual(len(set(codes)), 5)

    def test_the_help_says_each(self):
        out = subprocess.run(["bash", os.path.join(LIB, "..", "aerie"), "help"], capture_output=True, text=True, check=True).stdout
        block = out[out.index("How a verb ends"):]
        for code, word in ((0, "done"), (1, "failed"), (say.EXIT_HELD, "held"), (say.EXIT_DENIED, "denied"), (say.EXIT_UNANSWERED, "unanswered")):
            self.assertRegex(block, rf"(?m)^  {code} +{word}")

    def test_held_prints_its_line_and_ends_with_its_code(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as e:
            say.held("held for approval as the next item")
        self.assertEqual((e.exception.code, out.getvalue()), (say.EXIT_HELD, "held for approval as the next item\n"))

    def test_a_no_and_silence_end_a_wait_each_with_its_own(self):
        err = io.StringIO()
        with mock.patch.object(waits.time, "sleep", lambda s: None), contextlib.redirect_stderr(err):
            with mock.patch.object(waits.bbapi, "request", lambda *a, **k: (200, {"state": "denied"})), self.assertRaises(SystemExit) as no:
                waits.outcome("", 7, "the operator said no")
            with mock.patch.object(waits.bbapi, "request", lambda *a, **k: (200, {"state": "waiting"})), self.assertRaises(SystemExit) as quiet:
                waits.outcome("", 8, "the operator said no")
            asked = []
            with mock.patch.object(waits.bbapi, "request", lambda *a, **k: asked.append(1) or (200, {"state": "expired"})), self.assertRaises(SystemExit) as over:
                waits.outcome("", 9, "the operator said no")
        self.assertEqual((over.exception.code, len(asked)), (say.EXIT_UNANSWERED, 1), "one the controller says is over is waited on no longer")
        self.assertEqual((no.exception.code, quiet.exception.code), (say.EXIT_DENIED, say.EXIT_UNANSWERED))
        self.assertIn(f"{product.said} the operator said no\n", err.getvalue())
        self.assertIn(f"{product.said} nobody answered within fifteen minutes: nothing was done, and the ask is over: ask again "
                      "when a person is there to answer\n", err.getvalue())


class AVerbHeld(unittest.TestCase):
    """The verbs themselves: a setting a session fills in under Ask."""

    def run_set(self, gate):
        state = tempfile.mkdtemp()
        with open(os.path.join(state, "claude-prefs.json"), "w") as f:
            json.dump({"projects": {"app": {"gate": {"settings": gate}}}}, f)
        return subprocess.run([sys.executable, os.path.join(LIB, "settings-verbs.py"), "set", DASH, "app"],
                              env=dict(os.environ, DASHBOARD_STATE=state, PYTHONPATH=LIB, AERIE_SET_FIELD="test", AERIE_SET_VALUE="make test"),
                              capture_output=True, text=True, check=False)

    def test_done_held_and_refused_are_three_codes(self):
        done, held, refused = self.run_set("auto"), self.run_set("ask"), self.run_set("deny")
        self.assertEqual((done.returncode, held.returncode, refused.returncode), (0, say.EXIT_HELD, 1), (done.stderr, held.stderr, refused.stderr))
        self.assertIn("set test for app", done.stdout)
        self.assertIn("held for approval: test for app", held.stdout)
        self.assertIn("Agents may: Fill in build and test is deny", refused.stderr)


if __name__ == "__main__":
    unittest.main()
