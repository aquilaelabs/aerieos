"""Migration 0050: a container routed through Tailscale Funnel is reached on
its node's address, on the same port, and every administrator is told once
which containers were, since each node's funnel stays up until it is
turned off there."""
import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "m0050", os.path.join(os.path.dirname(HERE), "statemigrations", "0050_funnel_leaves.py"))
m0050 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m0050)


class FunnelLeaves(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.state, True)
        (self.state / "users.json").write_text(json.dumps({"users": {
            "boss": {"uid": "u_0000000a", "role": "owner"}, "ann": {"uid": "u_0000000b", "role": "admin"},
            "joe": {"uid": "u_0000000c", "role": "user"}}}), encoding="utf-8")

    def put(self, doc):
        (self.state / "devapps.json").write_text(json.dumps(doc), encoding="utf-8")

    def got(self):
        return json.loads((self.state / "devapps.json").read_text(encoding="utf-8"))

    def notices(self, uid):
        f = self.state / "notices" / f"{uid}.json"
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []

    def test_a_funnel_route_is_lan_on_its_port_and_the_administrators_are_told(self):
        self.put({"web": {"main": {"route": {"mode": "funnel", "port": 8080}, "node": "n_1"},
                          "preview": {"route": {"mode": "funnel", "port": None}}},
                  "api": {"main": {"route": {"mode": "lan", "port": 9000}}},
                  "bare": {"main": {}}})
        m0050.run({"state": str(self.state)})
        d = self.got()
        self.assertEqual(d["web"]["main"]["route"], {"mode": "lan", "port": 8080})
        self.assertEqual(d["web"]["main"]["node"], "n_1")
        self.assertEqual(d["web"]["preview"]["route"], {"mode": "lan", "port": None})
        self.assertEqual(d["api"]["main"]["route"], {"mode": "lan", "port": 9000})
        self.assertEqual(d["bare"]["main"], {})
        for uid in ("u_0000000a", "u_0000000b"):
            rows = self.notices(uid)
            self.assertEqual(len(rows), 1, uid)
            self.assertIn("web, web (preview)", rows[0]["text"])
            self.assertIn("tailscale funnel --https=443 off", rows[0]["text"])
        self.assertEqual(self.notices("u_0000000c"), [], "a user without the role is not told")
        # A second run finds nothing, and says nothing more.
        m0050.run({"state": str(self.state)})
        self.assertEqual(len(self.notices("u_0000000a")), 1)

    def test_no_store_or_no_funnel_changes_nothing(self):
        m0050.run({"state": str(self.state)})
        self.assertFalse((self.state / "devapps.json").exists())
        self.put({"api": {"main": {"route": {"mode": "lan", "port": 9000}}}})
        before = (self.state / "devapps.json").read_text(encoding="utf-8")
        m0050.run({"state": str(self.state)})
        self.assertEqual((self.state / "devapps.json").read_text(encoding="utf-8"), before)
        self.assertFalse((self.state / "notices").exists())


if __name__ == "__main__":
    unittest.main()
