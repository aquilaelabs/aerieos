"""The trace names a node's sync call by its action and its tree: a node
asking the controller twice a second read as one line, POST
/api/v1/agent/sync, that said neither which tree nor what was asked."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import server  # noqa: E402


class Named(unittest.TestCase):
    def test_the_action_and_the_tree_are_said(self):
        self.assertEqual(server.sync_trace({"action": "since", "project": ".worktrees/web/u_0123abcd", "rev": 7}),
                         "action=since&project=.worktrees/web/u_0123abcd")
        self.assertEqual(server.sync_trace({"action": "projects"}), "action=projects")

    def test_anything_that_is_no_plain_word_is_left_out(self):
        self.assertEqual(server.sync_trace({"action": "since&x=1", "project": ["a"]}), "")
        self.assertEqual(server.sync_trace({}), "")

    def test_the_route_uses_it(self):
        with open(os.path.join(os.path.dirname(__file__), "..", "server.py"), encoding="utf-8") as f:
            self.assertIn("self.trace_extra = sync_trace(req)", f.read())


if __name__ == "__main__":
    unittest.main()
