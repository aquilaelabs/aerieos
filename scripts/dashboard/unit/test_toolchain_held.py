"""A toolchain a node left as it was because something runs from it: the
controller reads who holds it from the job's log, the row offers to end
those, and only the pids that job named may be sent to be ended."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import toolchains  # noqa: E402

LOG = ("toolchain\n"
       "  in use by node-MainThread (pyright-langserver) (pid 3151136, sample's session)\n"
       "  in use by java (pid 77)\n"
       "refused: node is in use, so it was left as it is: try again once that has finished\n"
       "== aerie toolchains install go\n"
       "ERROR: no such release\n"
       "2 of 2 did not install\n")


class Nodes:
    state, names = "failed", ["node", "go"]

    @staticmethod
    def job_tail(job_id, n=0):
        return LOG

    @classmethod
    def jobs_for(cls, **kw):
        return [{"id": "j_1", "state": cls.state, "spec": {"action": "install", "names": cls.names}}]


class Held(unittest.TestCase):
    def setUp(self):
        was = toolchains.nodes
        toolchains.nodes = Nodes
        Nodes.state = "failed"
        self.addCleanup(setattr, toolchains, "nodes", was)

    def test_each_holder_is_read_with_its_pid_and_its_session(self):
        self.assertEqual(toolchains._node_held("j_1", ["node", "go"]), {"node": [
            {"pid": 3151136, "what": "node-MainThread (pyright-langserver)", "project": "sample"},
            {"pid": 77, "what": "java", "project": ""}]})

    def test_one_that_failed_another_way_has_no_holders(self):
        self.assertNotIn("go", toolchains._node_held("j_1", ["node", "go"]))

    def test_only_the_pids_the_last_job_named_for_these_names_may_be_ended(self):
        self.assertEqual(toolchains.held_pids("n_1", ["node"], [77, 1, 3151136, "9", True]), [77, 3151136])
        self.assertEqual(toolchains.held_pids("n_1", ["go"], [77]), [], "go was not held by anything")
        self.assertEqual(toolchains.held_pids("n_1", ["node"], [4242]), [], "a pid the job never named")

    def test_a_last_job_that_did_not_fail_names_nothing_to_end(self):
        Nodes.state = "succeeded"
        self.assertEqual(toolchains.held_pids("n_1", ["node"], [77]), [])


if __name__ == "__main__":
    unittest.main()
