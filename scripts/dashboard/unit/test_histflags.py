"""The notebook's history verbs read their flags one way (histflags.py): a
count that is not a whole number above nought, an unknown word or a flag
with no value is refused with the usage, where -n x was a traceback on
aerie bug history and aerie history and showed every line on aerie roadmap
history."""
import contextlib
import io
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import histflags  # noqa: E402


class Flags(unittest.TestCase):
    def read(self, words):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            try:
                return histflags.read(words, "bug history"), ""
            except SystemExit:
                return None, err.getvalue()

    def test_a_count_that_is_not_a_number_is_refused(self):
        got, err = self.read(["-n", "x"])
        self.assertIsNone(got)
        self.assertIn("a whole number from 1", err)
        self.assertIn("usage: aerie bug history", err)

    def test_an_unknown_word_and_a_bare_flag_are_refused(self):
        self.assertIsNone(self.read(["--last-week"])[0])
        self.assertIsNone(self.read(["--find"])[0])

    def test_the_flags_read(self):
        (limit, since, find), _ = self.read(["-n", "5", "--since", "7d", "--find", "nginx"])
        self.assertEqual((limit, find), (5, "nginx"))
        self.assertAlmostEqual(since, time.time() - 7 * 86400, delta=5)
        self.assertEqual(self.read(["--all"])[0], (None, None, None))
        self.assertEqual(self.read([])[0], (20, None, None))


class Reason(unittest.TestCase):
    """A removal's reason the same way in every part: --why or the words."""
    def test_either_form(self):
        self.assertEqual(histflags.reason(["filed", "twice"]), "filed twice")
        self.assertEqual(histflags.reason(["--why", "filed twice"]), "filed twice")
        self.assertEqual(histflags.reason([]), "")


if __name__ == "__main__":
    unittest.main()
