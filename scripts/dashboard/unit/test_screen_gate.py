"""A VM's Screen asks what its Console asks (a shell and VMs Write on the
space, an administrator alone where Make VMs is deny), and asks again while
it is open: a screen no longer allowed is ended within a few seconds, as a
terminal is."""
import os
import socket
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import server  # noqa: E402

ANN = {"name": "ann", "uid": "u_1"}


class Gate(unittest.TestCase):
    def why(self, lacks=(), admin=False, dial="auto", what="screens"):
        with mock.patch.object(server.users, "may", lambda me, action, project=None: f"no {action}" if action in lacks else ""), \
                mock.patch.object(server.users, "is_admin", lambda me: admin), \
                mock.patch.object(server.prefs, "get", lambda p: {"makevms": dial}), \
                mock.patch.object(server, "vm_target", lambda p, n: {"where": "refused", "why": "no terminal on its node"}):
            return server.Handler._vm_con_refused(None, "vm:app:vm1", ANN, screen=what == "screens")

    def test_a_shell_and_vms_write(self):
        self.assertEqual(self.why(), "")
        self.assertEqual(self.why(lacks=("terminal",)), "no terminal")
        self.assertEqual(self.why(lacks=("vms-write",)), "no vms-write")

    def test_at_deny_an_administrator_alone(self):
        self.assertIn("screens are an administrator's", self.why(dial="deny"))
        self.assertIn("consoles are an administrator's", self.why(dial="deny", what="consoles"))
        self.assertEqual(self.why(dial="deny", admin=True), "")

    def test_the_console_asks_the_same_and_its_node_s_terminal_besides(self):
        self.assertEqual(self.why(lacks=("terminal",), what="consoles"), "no terminal")
        self.assertEqual(self.why(lacks=("vms-write",), what="consoles"), "no vms-write")
        self.assertEqual(self.why(what="consoles"), "no terminal on its node")
        self.assertEqual(self.why(), "", "a screen opens no terminal on the node")


class Relay:
    Refused = OSError

    def __init__(self, up):
        self.up = up

    def subject(self, domain, nonce):
        return domain

    def connect(self, host, port, pin, timeout=5):
        return self.up


class Screen:
    """What _screen_proxy reads of a request."""
    def __init__(self, conn, refusals):
        self.connection, self.refusals, self.said = conn, refusals, None
        self.headers = {"Upgrade": "websocket"}
        self.wfile = mock.Mock()
        self.asked = 0

    def _ws_refused(self):
        return False

    def _q(self):
        return {"vm": ["app/vm1"]}

    def _refused(self, action, project=None):
        return False

    def _who(self):
        return ANN

    def _who_raw(self):
        return ANN

    def _principal(self):
        return "ann"

    def _json(self, payload, status=200):
        self.said = (payload, status)

    def _vm_con_refused(self, arg, me, screen=False):
        self.asked += 1
        return self.refusals.pop(0) if self.refusals else "no vms-write"


class Proxy(unittest.TestCase):
    def run_it(self, refusals):
        down, browser = socket.socketpair()
        up, node = socket.socketpair()
        a = Screen(down, refusals)
        rec = {"name": "vm1", "node": "n_1", "node_name": "one", "domain": "app-vm1"}
        with mock.patch.object(server.registry, "is_project", lambda p: True), \
                mock.patch.object(server.vms, "view", lambda ps: [rec]), \
                mock.patch.object(server.vms, "present", lambda *x: "here"), \
                mock.patch.object(server.vms, "gone", lambda h: None), \
                mock.patch.object(server.nodes, "route_host", lambda n: "10.0.0.9"), \
                mock.patch.object(server.nodes, "screen_key", lambda n: "key"), \
                mock.patch.object(server.nodes, "relay_of", lambda n: {"pin": "", "once": False}), \
                mock.patch.object(server.termws, "relaytls", lambda: Relay(up)), \
                mock.patch.object(server.termws, "CHECK_S", 0.05), \
                mock.patch.object(server, "kept_out", lambda who: False):
            t = threading.Thread(target=server.Handler._screen_proxy, args=(a,), daemon=True)
            t.start()
            t.join(5)
        alive = t.is_alive()
        for s in (browser, node, down):
            s.close()
        return a, alive

    def test_refused_at_the_door(self):
        a, alive = self.run_it(["no terminal"])
        self.assertFalse(alive)
        self.assertEqual(a.said, ({"error": "no terminal"}, 403))

    def test_an_open_screen_ends_when_its_right_does(self):
        a, alive = self.run_it(["", ""])
        self.assertFalse(alive, "the relay went on after the right ended")
        self.assertIsNone(a.said)
        self.assertGreaterEqual(a.asked, 3)


if __name__ == "__main__":
    unittest.main()
