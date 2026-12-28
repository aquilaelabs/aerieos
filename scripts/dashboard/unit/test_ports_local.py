"""Published ports bound to 127.0.0.1 by default on a hosting node:
the daemon.json the agent writes, and the row's address for a port that is
on the node alone."""
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import devapp  # noqa: E402
from agentpkg import load  # noqa: E402


class DaemonJson(unittest.TestCase):
    def setUp(self):
        self.m = load()

    def test_the_ip_is_set_beside_what_is_there_and_taken_off_again(self):
        f = self.m.base.daemon_json_with_ip
        both = json.loads(f("", True))
        self.assertEqual(both, {"ip": "127.0.0.1", "default-network-opts": {"bridge": {
            "com.docker.network.bridge.host_binding_ipv4": "127.0.0.1"}},
            "log-opts": {"max-size": "20m", "max-file": "3"}},
            "the default bridge's and every network compose makes (a hosting node, 11 Oct), and bounded container logs")
        kept = f('{"labels": ["aerieos.sandbox=1"], "log-driver": "json-file"}', True)
        self.assertIn('"labels"', kept)
        self.assertIn('"ip": "127.0.0.1"', kept)
        self.assertIsNone(f(kept, True), "already so: nothing to write, no docker restart")
        # A node an earlier agent wrote, with `ip` alone, gets the other.
        self.assertIn("host_binding_ipv4", f('{"ip": "127.0.0.1"}', True))
        off = f(kept, False)
        self.assertNotIn('"ip"', off)
        self.assertNotIn("default-network-opts", off)
        self.assertIn('"labels"', off)
        mixed = f('{"default-network-opts": {"bridge": {"com.docker.network.bridge.mtu": "1400"}}}', True)
        self.assertIn("mtu", mixed, "another bridge option is kept")
        self.assertIn("mtu", f(mixed, False))
        self.assertEqual(json.loads(f("", False)), {"log-opts": {"max-size": "20m", "max-file": "3"}},
                         "never set: nothing to take off, and the container logs bounded")
        self.assertIsNone(f(f("", False), False), "and then nothing more to write")
        mine = '{"log-opts": {"max-size": "100m"}}'
        self.assertEqual(json.loads(f(mine, True))["log-opts"], {"max-size": "100m"}, "a node's own log options are kept")
        self.assertNotIn("log-opts", json.loads(f('{"log-driver": "journald"}', True)), "and its own driver")
        self.assertIsNone(f("not json {", True), "a file that is not JSON is left alone")
        # The machine's owner had chosen loopback before AerieOS came.
        own = '{"ip": "127.0.0.1", "log-opts": {}}'
        self.assertIsNone(f(own, False, False), "an address the owner chose stays where the switch is off")
        self.assertNotIn('"ip"', f(own, False, True), "one AerieOS set is taken off")


class Applied(unittest.TestCase):
    """apply_ports_local with its file, its state and Docker stood in for."""

    def setUp(self):
        self.m = load().configplane
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.file = os.path.join(self.d, "daemon.json")
        self.ran, self.up, self.back = [], ["aaa", "bbb", "ccc"], ["aaa"]

        def run(argv, **_kw):
            self.ran.append(argv[1:])
            if argv[1] == "restart":
                self.up = self.back
            return subprocess.CompletedProcess(argv, 0, "\n".join(self.up if argv[1] == "ps" else argv[2:]) + "\n", "")

        for k, v in {"os.geteuid": lambda: 0, "shutil.which": lambda n: "/bin/" + n, "subprocess.run": run,
                     "os.path.isfile": lambda p, r=os.path.isfile: r(self.file if p == "/etc/docker/daemon.json" else p)}.items():
            q = mock.patch(k, v)
            q.start()
            self.addCleanup(q.stop)
        for k, v in {"save_state": lambda st: None, "log": lambda *a: None,
                     "write_atomic": lambda _p, text, **_k: pathlib.Path(self.file).write_text(text),
                     "open": lambda _p, **_k: io.StringIO(pathlib.Path(self.file).read_text())}.items():
            q = mock.patch.object(self.m, k, v, create=True)
            q.start()
            self.addCleanup(q.stop)
        plane = next(c for c in vars(self.m).values() if isinstance(c, type) and "apply_ports_local" in vars(c))
        self.a = plane.__new__(plane)
        self.a.state, self.a.hello_again = {}, lambda why: self.ran.append([why])

    def put(self, d):
        with open(self.file, "w") as f:
            json.dump(d, f)

    def got(self):
        with open(self.file) as f:
            return json.load(f)

    def test_the_owners_own_address_stays_and_docker_is_left_alone(self):
        self.put({"ip": "127.0.0.1", "log-opts": {"max-size": "20m"}})
        self.a.apply_ports_local(False)
        self.assertEqual((self.got()["ip"], self.ran), ("127.0.0.1", []))

    def test_one_aerieos_set_goes_when_the_switch_does(self):
        self.put({"log-opts": {}})
        self.a.apply_ports_local(True)
        self.assertEqual((self.got()["ip"], self.a.state["ports_bound"]), ("127.0.0.1", True))
        self.a.apply_ports_local(False)
        self.assertEqual((self.got(), self.a.state["ports_bound"]), ({"log-opts": {}}, False))

    def test_what_did_not_come_back_by_itself_is_started_again(self):
        self.put({})
        self.a.apply_ports_local(False)
        self.assertEqual(self.ran, [["ps", "-q", "--no-trunc"], ["restart", "docker"], ["ps", "-q", "--no-trunc"],
                                    ["start", "bbb", "ccc"], ["docker's defaults changed"]])


class RowAddress(unittest.TestCase):
    def test_a_loopback_bound_port_is_published_and_known_as_local(self):
        ports = ["127.0.0.1:8380->80/tcp", "0.0.0.0:8381->8080/tcp", "9000->9000/tcp"]
        self.assertEqual(devapp._published(ports), [8380, 8381, 9000])
        self.assertEqual(devapp._published(ports, local=True), [8380])
        self.assertEqual(devapp._published([{"published": 80, "proto": "tcp", "host_ip": "127.0.0.1"}], local=True), [80])

    def test_the_listing_keeps_a_loopback_address_and_names_the_open_ones(self):
        raw = "0.0.0.0:8380->80/tcp, [::]:8380->80/tcp, 127.0.0.1:8381->8080/tcp"
        self.assertEqual(devapp._ports(raw), ["8380->80/tcp", "127.0.0.1:8381->8080/tcp"],
                         "one entry per port, the loopback one saying so")
        self.assertEqual(devapp._published(devapp._ports(raw), local=True), [8381])


if __name__ == "__main__":
    unittest.main()
