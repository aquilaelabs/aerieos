"""A session a person just ended is kept off the lists until its node drops
it, and a Restart's new session under the same name is listed at once:
which of the two a row is, is the moment the node says it was made,
compared with what the node said of the one ended, so a node whose clock
is behind or ahead of the controller's changes nothing."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import nodes  # noqa: E402

NOW = 1_800_000_000.0


class Ending(unittest.TestCase):
    def setUp(self):
        self.listed = []
        for name, value in (("node", lambda nid: {"id": nid, "kind": "agent", "reported": {"sessions": self.listed}}),
                            ("_exec", lambda *a, **k: None), ("_ended", {})):
            p = mock.patch.object(nodes, name, value)
            p.start()
            self.addCleanup(p.stop)

    def end(self, at=NOW):
        with mock.patch.object(nodes.time, "time", lambda: at):
            self.assertEqual(nodes.session_kill("n_1", "claude-app"), {"ok": True, "queued": True})

    def test_the_session_ended_is_off_the_list_and_a_new_one_of_its_name_is_on(self):
        # The node's clock against the controller's: with it, behind it, ahead of it.
        for skew in (0, -45, 45, -3600, 3600):
            with self.subTest(skew=skew):
                nodes._ended.clear()
                old = {"name": "claude-app", "created": int(NOW - 500 + skew)}
                self.listed[:] = [old]
                self.end()
                self.assertTrue(nodes.still_ending("n_1", old, NOW + 5), "the one ended, until the node drops it")
                new = {"name": "claude-app", "created": int(NOW + 2 + skew)}
                self.assertFalse(nodes.still_ending("n_1", new, NOW + 5), "what Restart started")
                self.assertFalse(nodes.still_ending("n_1", {"name": "sh-1-app", "created": old["created"]}, NOW + 5))
                self.assertFalse(nodes.still_ending("n_2", old, NOW + 5))
                self.assertFalse(nodes.still_ending("n_1", old, NOW + 61), "after the minute the node's word stands")

    def test_one_the_node_had_not_listed_is_judged_by_the_clocks(self):
        self.listed[:] = []
        self.end()
        self.assertTrue(nodes.still_ending("n_1", {"name": "claude-app", "created": int(NOW - 3)}, NOW + 5))
        self.assertFalse(nodes.still_ending("n_1", {"name": "claude-app", "created": int(NOW + 3)}, NOW + 5))

    def test_what_was_ended_is_forgotten_after_the_minute(self):
        self.listed[:] = [{"name": "claude-app", "created": 5}]
        self.end()
        nodes._ended[("n_9", "old")] = (NOW - 300, 1.0)
        self.end(NOW + 30)
        self.assertEqual(sorted(nodes._ended), [("n_1", "claude-app")])


if __name__ == "__main__":
    unittest.main()
