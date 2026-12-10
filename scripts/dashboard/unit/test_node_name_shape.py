"""A node's name is one shape wherever it is given, and what is written
from it stays where it was put: a new node's name is held to what a
rename takes, the enroll script's comment is one line whatever the name
and the address hold, an address with a line break in it is refused, and
a metrics label escapes what would end it."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import enrollscript as es  # noqa: E402
import jobs  # noqa: E402
import nodes  # noqa: E402


class Name(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        nodes.configure(state=self.tmp)

    def test_a_new_nodes_name_is_held_to_what_a_rename_takes(self):
        for bad in ("box\ntouch /tmp/x", "two words", "box\"; rm", "-dash", "a/b", "tab\tbed", "café"):
            r = nodes.enroll_mint("user:test", bad)
            self.assertEqual(r, {"error": nodes.NODE_NAME_SAID}, bad)
        self.assertEqual([n["name"] for n in nodes.node_list() if n["kind"] == "agent"], [])
        for good in ("box", "build-01", "gpu.lab_2", "9lives"):
            self.assertTrue(nodes.enroll_mint("user:test", good).get("ok"), good)
        self.assertTrue(nodes.enroll_mint("user:test", "").get("ok"), "no name given is the word node")
        # A row already here keeps its name, whatever it is, when its script is made again.
        nid = nodes.enroll_mint("user:test", "kept")["id"]
        nodes._exec("UPDATE nodes SET name = ? WHERE id = ?", ("an old name", nid))
        self.assertTrue(nodes.enroll_mint("user:test", "an old name", existing=nid).get("again"))
        self.assertEqual(nodes.node_update("user:test", nid, {"name": "two words"}), {"error": nodes.NODE_NAME_SAID})

    def test_a_metrics_label_escapes_what_would_end_it(self):
        self.assertEqual(jobs._label('a"b\\c\nd'), 'a\\"b\\\\c\\nd')
        nid = nodes.enroll_mint("user:test", "box")["id"]
        nodes._exec("UPDATE nodes SET name = ? WHERE id = ?", ('odd"} 1\nfake_metric{x="y', nid))
        was = jobs.nodes
        jobs.nodes = nodes
        self.addCleanup(setattr, jobs, "nodes", was)
        text = jobs.metrics_text()
        self.assertIn('node="odd\\"} 1\\nfake_metric{x=\\"y"', text)
        self.assertFalse([ln for ln in text.splitlines() if ln.startswith("fake_metric")])


class Script(unittest.TestCase):
    def build(self, name, controller="http://192.168.1.16:7680"):
        ans = es.check({"reach": "lan", "controller": "http://192.168.1.16:7680"})
        self.assertNotIn("error", ans, ans)
        ans["controller"] = controller
        return es.build(ans, name=name, user="bb", token="t", expires=1_800_000_000,
                        provisioner=b"#!/usr/bin/env bash\necho provisioned\n")

    def test_an_address_with_a_break_or_a_space_in_it_is_refused(self):
        said = "the controller's address is a URL the node dials, like http://192.168.1.10:7680"
        for url in ("http://192.168.1.16:7680/\ntouch /tmp/x", "http://192.168.1.16\r:7680", "http://192.168.1.16:7680/a b",
                    "http://192.168.1.16:7680/\ttab", "http://192.168.1.16:7680/\x00", "http://192.168.1.16:7680/ x"):
            self.assertEqual(es.check({"reach": "lan", "controller": url}), {"error": said}, repr(url))
        self.assertEqual(es.check({"reach": "lan", "controller": " http://192.168.1.16:7680/ "})["controller"], "http://192.168.1.16:7680")

    def test_the_comment_is_one_line_whatever_the_name_and_the_address_hold(self):
        mark = os.path.join(tempfile.mkdtemp(), "ran")
        self.addCleanup(shutil.rmtree, os.path.dirname(mark), True)
        s = self.build(f"box\ntouch {mark}\r touch {mark}", f"http://192.168.1.16:7680\ntouch {mark}")
        head = s.split("set -euo pipefail")[0].splitlines()
        self.assertTrue(all(ln.startswith("#") for ln in head), head)
        self.assertIn(f"# AerieOS: enroll box touch {mark}  touch {mark} as a node of http://192.168.1.16:7680 touch {mark}.", head)
        # Read by a shell as far as its comments go: nothing in them runs.
        r = subprocess.run(["bash", "-c", s.split("set -euo pipefail")[0]], capture_output=True, text=True, timeout=20, check=False)
        self.assertEqual((r.returncode, os.path.exists(mark)), (0, False), r.stderr)


if __name__ == "__main__":
    unittest.main()
