"""Ending a session: this controller's own by its exact tmux name, never a
prefix another space's session also begins with."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import server  # noqa: E402

NODES = {"n_1": {"id": "n_1", "name": "one", "kind": "agent"}, "n_2": {"id": "n_2", "name": "two", "kind": "agent"},
         "n_0": {"id": "n_0", "name": "here", "kind": "local"}}


class EndSession(unittest.TestCase):
    def end(self, session, node="", here=(), there=()):
        self.ran, self.killed, self.cut = [], [], []

        def run(argv, timeout=0):
            self.ran.append(argv)
            return {"code": 0, "out": "", "err": ""}

        def kill(nid, name):
            self.killed.append((nid, name))
            return {"ok": True}
        with mock.patch.object(server, "tmux_sessions", lambda: [{"name": n} for n in here]), \
                mock.patch.object(server, "node_tmux_sessions",
                                  lambda: [{"name": n, "node_id": nid, "node_name": n} for n, nid in there]), \
                mock.patch.object(server, "run", run), \
                mock.patch.object(server, "tmux_forget", lambda: None), \
                mock.patch.object(server, "cut_tokens_of", lambda s, n: self.cut.append((s, n))), \
                mock.patch.object(server, "NODES_DOWN", False), \
                mock.patch.object(server.nodes, "node", lambda nid: NODES.get(nid)), \
                mock.patch.object(server.nodes, "session_kill", kill):
            return server.end_session(session, node)

    def test_this_controller_s_own_by_its_exact_name(self):
        r = self.end("claude-app", here=["claude-app", "claude-app2"])
        self.assertEqual(r["code"], 0)
        self.assertEqual(self.ran, [["tmux", "kill-session", "-t", "=claude-app"]])
        self.assertEqual(self.cut, [("claude-app", "")])

    def test_a_name_that_is_no_session_runs_nothing(self):
        r = self.end("claude-app", here=["claude-app2"])
        self.assertTrue(r["gone"])
        self.assertEqual(self.ran, [])


if __name__ == "__main__":
    unittest.main()
