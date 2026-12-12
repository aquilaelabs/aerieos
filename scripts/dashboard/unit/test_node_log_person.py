"""A node's log read from its row by a person with the Debug grant: they are
on no node and in no space, so the gates a session's read is held to (the
node it runs on, its space's grant) are not theirs; the controller's debug
switch still is, and a session is held as before."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import nodes  # noqa: E402

NODE = {"id": "n_1", "name": "draconis", "reported": {"stores": {"data": {"path": "/srv/data"}}}}


class Log(unittest.TestCase):
    def setUp(self):
        self.ran = []

        def root_wait(principal, node_id, argv, why="", timeout=600, light=False):
            self.ran.append((principal, node_id, argv, why, light))
            return {"ok": True, "out": "agent: hello\n"}
        for name, stand in (("node", lambda nid: NODE if nid == "n_1" else None), ("node_list", lambda: [NODE]),
                            ("root_wait", root_wait), ("runners_reported", lambda n: [])):
            p = mock.patch.object(nodes, name, stand)
            p.start()
            self.addCleanup(p.stop)

    def test_a_person_reads_it_from_the_row(self):
        r = nodes.log_read_named("user:ada", "", "n_1", "agent", 400, True, person=True)
        self.assertEqual(r.get("out"), "agent: hello\n", r)
        (principal, node_id, argv, why, light), = self.ran
        self.assertEqual((principal, node_id, light), ("user:ada", "n_1", True))
        self.assertIn("user:ada reads draconis's agent log from its row", why)
        self.assertIn("Debug grant of their role", why)

    def test_the_controllers_debug_switch_still_holds_a_person(self):
        r = nodes.log_read_named("user:ada", "", "n_1", "agent", 400, False, person=True)
        self.assertIn("debug mode is off", r["error"])
        self.assertNotIn("session", r["error"], "said to a person, not as a session's refusal")
        self.assertEqual(self.ran, [])

    def test_a_node_or_a_log_that_is_not_there_is_said(self):
        self.assertEqual(nodes.log_read_named("user:ada", "", "n_9", "agent", 400, True, person=True)["error"], "no such node")
        self.assertIn("no such log", nodes.log_read_named("user:ada", "", "n_1", "passwords", 400, True, person=True)["error"])
        self.assertEqual(self.ran, [])

    def test_a_session_is_held_to_its_node_and_its_spaces_grant_as_before(self):
        r = nodes.log_read_named("session:alpha", "", "n_1", "agent", 200, True, grants=("n_1",), project="alpha")
        self.assertIn("this session is not on a node", r["error"])
        r = nodes.log_read_named("session:alpha", "n_2", "n_1", "agent", 200, True, grants=(), project="alpha")
        self.assertIn("alpha has not been granted draconis's machine logs", r["error"])
        self.assertEqual(self.ran, [])
        r = nodes.log_read_named("session:alpha", "n_2", "n_1", "agent", 200, True, grants=("n_1",), project="alpha")
        self.assertEqual(r.get("out"), "agent: hello\n")
        self.assertIn("alpha reads draconis's agent log, granted in its settings' Debug", self.ran[0][3])


class Row(unittest.TestCase):
    """A log's read is a quick job on the node, asked again every few
    seconds while its tab is open: the node's row is not applying anything
    while one is out, where a change to the node is."""

    def setUp(self):
        import tempfile
        nodes.configure(state=tempfile.mkdtemp())
        mint = nodes.enroll_mint("user:test", "box")
        nodes.enroll(nodes.authenticate(mint["token"]), {"cpu": 2, "mem_mb": 4096, "arch": "x86_64", "system": "linux",
                                                         "sandbox": True, "administers": True}, "10.0.0.5", user="bb")
        self.nid = mint["id"]

    def row(self):
        return next(n for n in nodes.node_list() if n["id"] == self.nid)

    def test_a_light_read_is_not_an_apply_and_a_change_is(self):
        self.assertIsNone(self.row().get("applying"))
        r = nodes.job_add("user:ada", {"node": self.nid}, "system", {"apply": "root", "argv": ["journalctl", "-n", "5"], "timeout": 30, "light": True})
        self.assertTrue(r.get("ok"), r)
        row = self.row()
        self.assertIsNone(row.get("applying"), "a log being read is not the node being changed")
        self.assertTrue(any(j.get("apply") == "root" for j in row.get("jobs") or []), "the job is still on the row's list of what is out")
        r = nodes.job_add("user:ada", {"node": self.nid}, "system", {"apply": "storage", "config": {}, "timeout": 30})
        self.assertTrue(r.get("ok"), r)
        self.assertEqual((self.row().get("applying") or {}).get("what"), "storage")


if __name__ == "__main__":
    unittest.main()
