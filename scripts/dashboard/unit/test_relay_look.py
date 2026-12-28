"""A node dials in, so one behind another machine's address is online and runs
every job while the controller cannot call it back. The controller tries each
node's relay, as a terminal would open it, and its row says what it met once
two tries running have failed."""
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import nodes  # noqa: E402

PIN = "sha256:" + "a" * 64


class Look(unittest.TestCase):
    def setUp(self):
        nodes.configure(state=tempfile.mkdtemp())
        self.enterContext(mock.patch.dict(nodes._relay_looks, {}, clear=True))
        self.tries, self.fails = [], None
        self.enterContext(mock.patch.object(nodes, "relay_open", self.open))
        self.now = 1000.0
        self.enterContext(mock.patch.object(nodes.time, "time", lambda: self.now))
        mint = nodes.enroll_mint("user:test", "box")
        nodes.enroll(nodes.authenticate(mint["token"]), {"cpu": 2, "mem_mb": 4096, "arch": "x86_64", "system": "linux",
                                                         "relay": {"tls": PIN}, "session": {"up": True, "user": "b", "screen": 7684}},
                     "172.18.0.1", user="bb")
        self.nid = mint["id"]

    def open(self, host, port, pin):
        self.tries.append((host, port, pin))
        if self.fails:
            raise self.fails

    def look(self, later=25):
        self.now += later
        t = nodes.relay_look(self.nid)
        if t:
            t.join(10)
        return nodes.relay_unreached(self.nid)

    def test_one_that_answers_is_tried_now_and_then_and_says_nothing(self):
        self.assertEqual(self.look(), {})
        self.assertEqual(self.tries, [("172.18.0.1", 7684, PIN)])
        self.assertEqual([self.look() for _ in range(10)], [{}] * 10)
        self.assertEqual(len(self.tries), 1)
        self.look(nodes.RELAY_OK_S)
        self.assertEqual(len(self.tries), 2)

    def test_two_misses_running_are_said_and_an_answer_takes_it_back(self):
        self.fails = OSError(113, "No route to host")
        self.assertEqual(self.look(), {}, "one miss is a relay starting again")
        rev = nodes._rev[0] if isinstance(getattr(nodes, "_rev", None), list) else nodes.rev()
        self.assertEqual(self.look(), {"at": "172.18.0.1:7684", "why": "No route to host", "met": False})
        self.assertNotEqual(nodes._rev[0] if isinstance(getattr(nodes, "_rev", None), list) else nodes.rev(), rev, "no page was told")
        tries = len(self.tries)
        self.look(5)
        self.assertEqual(len(self.tries), tries, "a minute between tries")
        self.fails = None
        self.assertEqual(self.look(nodes.RELAY_BAD_S), {})

    def test_what_answers_and_is_not_the_node_is_told_apart(self):
        self.fails = OSError("the node's relay presented another certificate")
        self.look()
        self.assertEqual(self.look(), {"at": "172.18.0.1:7684", "why": "the node's relay presented another certificate", "met": True})
        self.fails = TimeoutError("timed out")
        self.assertEqual(self.look(nodes.RELAY_BAD_S), {"at": "172.18.0.1:7684", "why": "no answer", "met": False})

    def test_an_address_that_moved_is_tried_at_once(self):
        self.fails = OSError(113, "No route to host")
        self.look()
        self.look()
        self.fails = None
        with mock.patch.object(nodes, "route_host", lambda _nid: "10.0.0.5"):
            self.assertEqual(self.look(1), {})
        self.assertEqual(self.tries[-1][0], "10.0.0.5")

    def test_the_heartbeat_makes_the_try_and_the_row_carries_what_it_met(self):
        self.fails = OSError(113, "No route to host")
        with mock.patch.object(nodes.threading, "Thread", lambda target, args, **_k: mock.Mock(start=lambda: target(*args))):
            for _ in range(2):
                self.now += 25
                nodes.heartbeat(self.nid, {"cpu_pct": 1}, "172.18.0.1")
        row = nodes.node(self.nid)
        with mock.patch.object(nodes, "turns_of", lambda _n: {}):
            nodes.tab_view([row], admin=False)
        self.assertEqual(row["unreached"]["why"], "No route to host")

    def test_one_that_runs_no_session_or_said_no_certificate_is_not_tried(self):
        for rep in ({"session": {"up": False}, "relay": {"tls": PIN}}, {"session": {"up": True}}, {}):
            with mock.patch.object(nodes, "node", lambda _nid, rep=rep: {"id": self.nid, "kind": "agent", "reported": rep, "agent": {"addr": "10.0.0.5"}}):
                self.assertEqual(self.look(), {}, rep)
        self.assertEqual(self.tries, [])


if __name__ == "__main__":
    unittest.main()
