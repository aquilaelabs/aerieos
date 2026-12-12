"""While the node store is down a request through the controller's own
tunnel still reaches the agent's API and nothing else: that much is known
from the settings and the request, without the store. The store up, the
nodes' own tunnels are asked of it as well."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import server  # noqa: E402


class Asker:
    def __init__(self, path, host, peer, ray=False):
        self.path, self.client_address, self.said = path, (peer, 5555), None
        self.headers = {"Host": host} | ({"Cf-Ray": "1"} if ray else {})

    def _safely(self, fn):
        return fn()

    def _json(self, payload, status=200):
        self.said = (payload, status)


class StoreDown(unittest.TestCase):
    def refused(self, path, host="10.0.0.5:7680", peer="10.0.0.9", ray=False, down="the file is damaged", store=None):
        a = Asker(path, host, peer, ray)
        asked = []

        def tunnel_refuses(addr, p, host="", edge=False):
            asked.append((addr, p, host, edge))
            return store or ""
        with mock.patch.object(server, "NODES_DOWN", down), \
                mock.patch.object(server.settings, "get", lambda k: "dash.example" if k == "tunnel_host" else ""), \
                mock.patch.object(server.nodes, "tunnel_refuses", tunnel_refuses):
            got = server.Handler._tunnel_refused(a)
        return got, a.said, asked

    def test_the_own_tunnel_s_hostname_reaches_no_page(self):
        got, said, asked = self.refused("/login", host="dash.example")
        self.assertTrue(got)
        self.assertEqual(said[1], 403)
        self.assertEqual(asked, [], "the store is not asked while it is down")
        self.assertTrue(self.refused("/api/status", host="DASH.example:443")[0])

    def test_its_edge_s_mark_from_loopback_reaches_no_page(self):
        self.assertTrue(self.refused("/", host="other.example", peer="127.0.0.1", ray=True)[0])
        self.assertFalse(self.refused("/", host="other.example", peer="10.0.0.9", ray=True)[0], "Cf-Ray alone is any proxied request")

    def test_the_agent_s_api_is_answered_through_it(self):
        self.assertEqual(self.refused("/api/v1/agent/work", host="dash.example")[:2], (False, None))

    def test_the_page_is_still_reached_on_the_controller_s_address(self):
        self.assertEqual(self.refused("/login")[:2], (False, None))

    def test_the_store_up_it_is_asked_with_the_same_mark(self):
        got, said, asked = self.refused("/login", host="dash.example", down="", store="this hostname is a node's tunnel")
        self.assertTrue(got)
        self.assertEqual(asked, [("10.0.0.9", "/login", "dash.example", True)])


if __name__ == "__main__":
    unittest.main()
