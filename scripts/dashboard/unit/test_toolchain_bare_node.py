"""A press that would queue a toolchain job on a node with nothing to run it
is refused with the reason: a clean machine that refused this controller's
bundle has none from before, and the job ended there with a bare exit."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import toolchains  # noqa: E402

SAID = "box refused this controller's bundle (the controller sent no signature with it) and has none from before"


class Nodes:
    bare = SAID
    queued = []

    @staticmethod
    def node(nid):
        return {"id": nid, "name": "box", "kind": "agent", "reported": {"stores": {"toolchains": {}}}}

    @classmethod
    def bundle_bare(cls, n):
        return cls.bare


class Refused(unittest.TestCase):
    def setUp(self):
        was = toolchains.nodes
        toolchains.nodes = Nodes
        self.addCleanup(setattr, toolchains, "nodes", was)

    def test_no_job_is_queued_and_the_reason_is_the_answer(self):
        for action in ("install", "remove", "check", "sysdeps"):
            self.assertEqual(toolchains.node_job("user:a", "n_1", action, ["node"]), {"error": SAID}, action)

    def test_an_action_it_does_not_take_is_still_said_first(self):
        self.assertIn("not 'burn'", toolchains.node_job("user:a", "n_1", "burn", ["node"])["error"])


if __name__ == "__main__":
    unittest.main()
