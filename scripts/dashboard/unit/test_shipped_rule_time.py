"""A rule AerieOS ships reads the same at every read.

A rule with no time kept is given the time it is read at, and the shipped
ones are never kept: every read of a space's rules said another second for
each of them, so two reads never compared equal (a check that took the list
whole failed for it)."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import rules  # noqa: E402


class Shipped(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        was = {k: getattr(rules, k) for k in ("STATE", "write_json") if hasattr(rules, k)}
        self.addCleanup(lambda: [setattr(rules, k, v) for k, v in was.items()])
        rules.configure(write_json=lambda p, d, **k: None, state=self.tmp)

    def test_two_reads_at_two_moments_are_the_same(self):
        with mock.patch.object(rules.time, "time", return_value=1000.0):
            first = rules.builtins()
        with mock.patch.object(rules.time, "time", return_value=2000.0):
            second = rules.builtins()
        self.assertTrue(first, "there are shipped rules")
        self.assertEqual(first, second)
        self.assertEqual({r["at"] for r in first}, {0}, "made at no moment here")

    def test_a_rule_somebody_wrote_still_has_the_time_it_was_written(self):
        with mock.patch.object(rules.time, "time", return_value=1000.0):
            got = rules._clean({"name": "mine", "text": "do it this way"}, 0)
        self.assertEqual(got["at"], 1000)
        self.assertEqual(rules._clean({"name": "mine", "text": "do it this way", "at": 77}, 0)["at"], 77)


if __name__ == "__main__":
    unittest.main()
