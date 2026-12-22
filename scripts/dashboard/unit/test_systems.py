"""Enroll node's systems: a vetted one is offered as it is, and one nobody
has walked is not offered."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import systems  # noqa: E402


class Offered(unittest.TestCase):
    def test_only_a_vetted_system_is_offered(self):
        got = {s["id"]: s for s in systems.offered()}
        self.assertIn("ubuntu", got)
        self.assertTrue(all(s["vetted"] for s in got.values()))
        for unwalked in ("void", "gentoo", "rhel"):
            self.assertNotIn(unwalked, got)
            self.assertFalse(systems.allowed(unwalked), unwalked)
        self.assertNotIn("why", got["ubuntu"])


if __name__ == "__main__":
    unittest.main()
