"""Ending a session: this controller's own by its exact tmux name, never a
prefix another space's session also begins with; and a node the caller
names held to the session's own, so a session alive elsewhere is neither
ended in its place nor answered as gone."""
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

    def test_the_owner_s_token_is_cut_with_their_last_session_and_kept_for_another_slot(self):
        cut = []
        with mock.patch.object(server, "tmux_sessions", lambda: [{"name": "claude-app"}, {"name": "u_0a1b2c3d~claude-app"}]), \
                mock.patch.object(server, "node_tmux_sessions", lambda: self.there), \
                mock.patch.object(server, "session_space", lambda n: "app"), \
                mock.patch.object(server.repos, "project_of", lambda p: ""), \
                mock.patch.object(server.users, "owner_uid", lambda: "u_owner"), \
                mock.patch.object(server.users, "cut_session_tokens", cut.append):
            self.there = [{"name": "claude-app~2", "node_id": "n_1"}]
            server.cut_tokens_of("claude-app", "")
            self.assertEqual(cut, [])                     # their slot 2 runs on
            self.there = []
            server.cut_tokens_of("claude-app", "")
            self.assertEqual(cut, [[("app", "u_owner")]])  # another account's session holds nothing of theirs

    def test_the_owner_s_second_slot_is_listed_for_a_member_of_its_space(self):
        for name in ("claude-app", "claude-app~2"):
            self.assertTrue(server._session_visible(name, "u_0a1b2c3d", ["app"], False), name)
            self.assertFalse(server._session_visible(name, "u_0a1b2c3d", ["other"], False), name)

    def test_a_name_that_is_no_session_runs_nothing(self):
        r = self.end("claude-app", here=["claude-app2"])
        self.assertTrue(r["gone"])
        self.assertEqual(self.ran, [])

    def test_on_the_node_the_caller_names(self):
        r = self.end("claude-app", "n_1", here=["claude-app"], there=[("claude-app", "n_1"), ("claude-app", "n_2")])
        self.assertEqual(r, {"ok": True})
        self.assertEqual(self.killed, [("n_1", "claude-app")])
        self.assertEqual(self.ran, [])

    def test_a_node_that_is_no_node_s_id_is_refused(self):
        r = self.end("claude-app", "one", there=[("claude-app", "n_1")])
        self.assertEqual(r, {"error": "no node has the id one"})
        self.assertEqual((self.killed, self.ran), ([], []))

    def test_a_session_on_another_node_is_not_gone(self):
        r = self.end("claude-app", "n_2", there=[("claude-app", "n_1")])
        self.assertEqual(r, {"error": "claude-app runs somewhere else, not on two"})
        self.assertEqual((self.killed, self.ran), ([], []))

    def test_this_controller_s_own_is_not_ended_for_a_node_s(self):
        r = self.end("claude-app", "n_1", here=["claude-app"])
        self.assertIn("runs somewhere else", r["error"])
        self.assertEqual(self.ran, [])

    def test_ended_on_the_node_named_already_is_gone(self):
        self.assertTrue(self.end("claude-app", "n_1")["gone"])

    def test_this_machine_s_own_node_is_here(self):
        r = self.end("claude-app", "n_0", here=["claude-app"])
        self.assertEqual(r["code"], 0)
        self.assertEqual(self.ran, [["tmux", "kill-session", "-t", "=claude-app"]])


if __name__ == "__main__":
    unittest.main()
