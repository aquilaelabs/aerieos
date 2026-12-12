"""The address a VM made a node dials the controller at: a person's is where
their own request reached it, a session's is the hostname the settings name
and never a header of its own request, since the script built with it runs
as root in the new machine once an administrator allows the ask."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import server  # noqa: E402


class Asker:
    """What _vms reads of a request, with a session's gates open."""
    def __init__(self, who, headers):
        self.who, self.headers, self.said = who, headers, None

    def _who(self):
        return self.who

    def _json(self, payload, status=200):
        self.said = (payload, status)

    def _result(self, r):
        self.said = (r, 200)

    def _session_elsewhere(self, project, words):
        return False

    def _session_held(self, action, sess):
        return False

    _node_dials = server.Handler._node_dials


FORGED = {"Host": "attacker.example", "X-Forwarded-Proto": "https"}


class NodeDials(unittest.TestCase):
    def dials(self, sess, headers, hosts):
        with mock.patch.object(server.settings, "get", lambda k: hosts.get(k, "")):
            return server.Handler._node_dials(Asker({}, headers), sess)

    def test_a_person_s_is_where_their_request_reached(self):
        self.assertEqual(self.dials("", {"Host": "10.0.0.5:7680"}, {}), "http://10.0.0.5:7680")
        self.assertEqual(self.dials("", {"Host": "box.example", "X-Forwarded-Proto": "https"}, {}), "https://box.example")

    def test_a_session_s_is_the_settings_hostname(self):
        self.assertEqual(self.dials("app", FORGED, {"tls_host": "box.example"}), "https://box.example")
        self.assertEqual(self.dials("app", FORGED, {"tunnel_host": "t.example"}), "https://t.example")
        self.assertEqual(self.dials("app", FORGED, {}), "")

    def ask(self, hosts):
        a = Asker({"name": "ann", "uid": "u_1", "session": "app"}, FORGED)
        kept = []
        with mock.patch.object(server.settings, "get", lambda k: hosts.get(k, "")), \
                mock.patch.object(server.users, "is_admin", lambda me: False), \
                mock.patch.object(server.registry, "is_project", lambda p: True), \
                mock.patch.object(server.prefs, "get", lambda p: {"makevms": "ask"}), \
                mock.patch.object(server.phone, "ask_vm", lambda why, project, req, asker_name="": kept.append(req) or {"ok": True}):
            server.Handler._vms(a, {"action": "new", "name": "vm1", "node_agent": True, "ctl": "http://attacker.example"})
        return a.said, kept

    def test_the_ask_keeps_the_settings_address(self):
        said, kept = self.ask({"tls_host": "box.example"})
        self.assertEqual(said[1], 200)
        self.assertEqual(kept[0]["ctl"], "https://box.example")

    def test_no_hostname_refuses_before_anybody_is_asked(self):
        said, kept = self.ask({})
        self.assertEqual(said[1], 409)
        self.assertIn("no hostname", said[0]["error"])
        self.assertEqual(kept, [])


if __name__ == "__main__":
    unittest.main()
