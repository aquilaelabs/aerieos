"""A retired node's directory goes off every toolchain store it used by
itself, by a live node that reaches that store, once (B1488): never a live
node's, never `shared`, never what is not named n_<hex>, and never a node's
never enrolled here, which another controller may share the store with."""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import nodes  # noqa: E402
import toolchains  # noqa: E402


def node(nid, scope, roots=(), state="online", live=True, share="share1"):
    return {"id": nid, "name": nid, "kind": "agent", "state": state, "live": live,
            "reported": {"os": "linux x86_64", "store_dirs": {"top": [], "android": [], "roots": list(roots)},
                         "stores": {"toolchains": {"path": "/s", "id": share, "scope": scope}}}}


class RetiredClean(unittest.TestCase):
    def setUp(self):
        test = self
        self.nodes_, self.jobs = [], []

        class Nodes:
            @staticmethod
            def node(nid):
                return next((n for n in test.nodes_ if n["id"] == nid), None)

            @staticmethod
            def node_list(all=False):
                return [n for n in test.nodes_ if all or n["state"] != "retired"]

            @staticmethod
            def job_add(principal, placement, type, spec):
                test.jobs.append((placement["node"], type, spec["action"], list(spec["names"])))
                return {"ok": True, "job": "j%d" % len(test.jobs)}
        saved = toolchains.nodes
        self.addCleanup(setattr, toolchains, "nodes", saved)
        toolchains.nodes = Nodes()
        toolchains._retired_queued.clear()

    def test_a_retired_nodes_directory_is_queued_once_on_one_node_of_the_share(self):
        roots = ["linux-x86_64", "n_aaaa1111", "n_cccc3333", "n_dddd4444", "n_eeee5555", "shared", "junk"]
        self.nodes_ = [node("n_aaaa1111", "n_aaaa1111", roots=roots),
                       node("n_cccc3333", "n_cccc3333", roots=roots),
                       node("n_dddd4444", "n_dddd4444", state="retired")]
        got = toolchains.retired_clean_due()
        self.assertEqual(got, [("n_aaaa1111", ["n_dddd4444"])],
                         "the retired node's alone, on one node of the share; never the unknown n_eeee5555")
        self.assertEqual(self.jobs, [("n_aaaa1111", "toolchain", "clean", ["n_dddd4444"])])
        self.assertEqual(toolchains.retired_clean_due(), [], "once: not asked again at the next report")

    def test_waits_for_a_live_node_on_that_store(self):
        roots = ["n_aaaa1111", "n_dddd4444"]
        self.nodes_ = [node("n_aaaa1111", "n_aaaa1111", roots=roots, live=False),
                       node("n_dddd4444", "n_dddd4444", state="retired")]
        self.assertEqual(toolchains.retired_clean_due(), [], "nobody reaches the store now")
        self.nodes_[0]["live"] = True
        self.assertEqual(toolchains.retired_clean_due(), [("n_aaaa1111", ["n_dddd4444"])],
                         "...and it is taken off when one next reports")

    def test_nothing_retired_queues_nothing(self):
        self.nodes_ = [node("n_aaaa1111", "n_aaaa1111", roots=["n_aaaa1111", "n_eeee5555"])]
        self.assertEqual(toolchains.retired_clean_due(), [])
        self.assertEqual(self.jobs, [])


class RetiringAsksForIt(unittest.TestCase):
    def test_node_state_retired_calls_the_hook(self):
        nodes.configure(state=tempfile.mkdtemp())
        mint = nodes.enroll_mint("user:test", "box")
        nodes.enroll(nodes.authenticate(mint["token"]), {"cpu": 2, "mem_mb": 4096, "arch": "x86_64",
                                                         "system": "linux"}, "10.0.0.5", user="bb")
        seen = []
        was = nodes.was_retired
        self.addCleanup(setattr, nodes, "was_retired", was)
        nodes.was_retired = seen.append
        nodes.node_state("user:test", mint["id"], "draining")
        self.assertEqual(seen, [], "only a retirement")
        self.assertTrue(nodes.node_state("user:test", mint["id"], "retired").get("ok"))
        self.assertEqual(seen, [mint["id"]])


if __name__ == "__main__":
    unittest.main()
