"""What a node reports is kept by the build of the controller that read it,
which drops what it does not know. After an update of the controller each
node's report is asked for once, at its first heartbeat, not waited for until
its ten-minute hello."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import nodes  # noqa: E402

CENSUS = {"cpu": 2, "mem_mb": 4096, "arch": "x86_64", "system": "linux"}


class Reread(unittest.TestCase):
    def setUp(self):
        nodes.configure(state=tempfile.mkdtemp())
        self.asked, self.build = [], "sha256:one"
        self.enterContext(mock.patch.object(nodes, "bundle_digest", lambda: self.build))
        self.enterContext(mock.patch.object(nodes, "ask_hello", self.asked.append))
        self.enterContext(mock.patch.object(nodes, "_reread", set()))
        mint = nodes.enroll_mint("user:test", "box")
        nodes.enroll(nodes.authenticate(mint["token"]), CENSUS, "10.0.0.5", user="bb")
        self.nid = mint["id"]
        nodes.hello(self.nid, CENSUS, "10.0.0.5")

    def beats(self, n=3):
        for _ in range(n):
            nodes.heartbeat(self.nid, {"cpu_pct": 1}, "10.0.0.5")
        got, self.asked[:] = list(self.asked), []
        return got

    def start(self, build):
        nodes._reread.clear()
        self.build = build

    def test_a_report_this_build_read_is_not_asked_for_again(self):
        self.assertEqual(self.beats(), [])
        self.start("sha256:one")
        self.assertEqual(self.beats(), [], "the same build started again")

    def test_one_another_build_read_is_asked_for_once(self):
        self.start("sha256:two")
        self.assertEqual(self.beats(), [self.nid])
        self.assertEqual(self.beats(), [])
        nodes.hello(self.nid, CENSUS, "10.0.0.5")
        self.start("sha256:two")
        self.assertEqual(self.beats(), [])


if __name__ == "__main__":
    unittest.main()
