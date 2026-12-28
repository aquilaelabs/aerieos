"""What a space's card says where its node has no account for a session to
run as: that, and how the machine is given one. It read "runs none yet",
named an option of a script nobody had mentioned, called a bare-metal
install a container and said to wait for the machine to come back, which was
up all along."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import nodes  # noqa: E402
import server  # noqa: E402


class NoAccount(unittest.TestCase):
    def said(self, session):
        node = {"id": "n_1", "name": "shed", "kind": "agent", "state": "online", "live": True, "reported": {"session": session}, "config": {}}
        with mock.patch.object(server, "NODES_DOWN", ""), mock.patch.object(nodes, "node", lambda _n: node), \
                mock.patch.object(nodes, "power_pending", lambda _n: None), mock.patch.object(nodes, "host_only", lambda _n: False), \
                mock.patch.object(server, "_ask_hello", lambda _n: None), mock.patch.object(server.roles, "shown", lambda p: p), \
                mock.patch.object(server.prefs, "get", lambda _p: {"node": "n_1"}):
            return server.session_target("web", claude=True)

    def test_it_says_what_is_missing_and_how_it_is_given(self):
        got = self.said({"up": False, "user": "", "why": "no session account; provision with --session-user"})
        self.assertEqual((got["where"], got["name"]), ("refused", "shed"))
        self.assertIn("shed, which has no account for them to run as", got["why"])
        self.assertIn("--session-user", got["why"])
        self.assertNotIn("coming back", got["why"], "the machine is up")

    def test_no_reason_calls_the_controller_a_container(self):
        got = self.said({"up": False, "why": "tmux is not installed"})
        self.assertIn("tmux is not installed. Sessions run on a node and nowhere else", got["why"])
        self.assertNotIn("container", got["why"])


if __name__ == "__main__":
    unittest.main()
