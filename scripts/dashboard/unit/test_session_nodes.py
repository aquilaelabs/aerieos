"""A session's token looks at the nodes its own space runs and hosts on, and
those of the spaces it reads: not at every node's record, which it once
could (other accounts' session names and working folders among it)."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import server  # noqa: E402

PREFS = {"web": {"node": "n_web", "nodes": ["n_host"]}, "lib": {"node": "n_lib", "nodes": []},
         "other": {"node": "n_other", "nodes": ["n_else"]}, "bare": {"node": "", "nodes": []}}


class SessionNodes(unittest.TestCase):
    def scope(self, names):
        with mock.patch.object(server, "project_names", lambda me: names), \
                mock.patch.object(server.prefs, "get", lambda name: PREFS[name]):
            return server.session_nodes({"session": names[0] if names else "", "kind": "session"})

    def test_its_own_space_s_nodes_and_its_reads(self):
        self.assertEqual(self.scope(["web"]), {"n_web", "n_host"})
        self.assertEqual(self.scope(["web", "lib"]), {"n_web", "n_host", "n_lib"}, "a space it reads")
        self.assertNotIn("n_other", self.scope(["web", "lib"]))

    def test_a_space_on_no_node_sees_none(self):
        self.assertEqual(self.scope(["bare"]), set())

    def test_the_handler_asks_it_for_a_session(self):
        src = open(server.__file__, encoding="utf-8").read()
        self.assertIn('if (me or {}).get("session"):\n            return session_nodes(me)', src)


if __name__ == "__main__":
    unittest.main()
