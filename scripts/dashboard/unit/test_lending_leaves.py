"""Migration 0049: a phone's lease and the Use a lent PC dial come off the
records that held them, and nothing else on either record moves."""
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "m0049", os.path.join(os.path.dirname(HERE), "statemigrations", "0049_lending_leaves.py"))
m0049 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m0049)


class TheMigration(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())

    def put(self, name, doc):
        (self.state / name).write_text(json.dumps(doc), encoding="utf-8")

    def read(self, name):
        return json.loads((self.state / name).read_text(encoding="utf-8"))

    def test_a_lease_and_the_dial_go_and_the_rest_stays(self):
        self.put("phone.json", {"nodes": {"n1": {"owner": "u1", "owner_name": "ann", "model": "Pixel",
                                                 "lease": {"project": "game", "until": 0}},
                                          "n2": {"owner": "u2"}},
                                "ips": {"n1": "192.168.1.20"}})
        self.put("claude-prefs.json", {"projects": {"game": {"pc": "auto", "sign": "deny", "overrides": ["pc", "sign"]},
                                                    "notes": {"release": "auto"}}})
        m0049.run({"state": str(self.state)})
        ph = self.read("phone.json")
        self.assertEqual(ph["nodes"]["n1"], {"owner": "u1", "owner_name": "ann", "model": "Pixel"})
        self.assertEqual(ph["nodes"]["n2"], {"owner": "u2"})
        self.assertEqual(ph["ips"], {"n1": "192.168.1.20"})
        pr = self.read("claude-prefs.json")["projects"]
        self.assertEqual(pr["game"], {"sign": "deny", "overrides": ["sign"]})
        self.assertEqual(pr["notes"], {"release": "auto"})

    def test_a_second_run_and_an_install_without_either_file_change_nothing(self):
        m0049.run({"state": str(self.state)})
        self.assertEqual(list(self.state.iterdir()), [])
        self.put("phone.json", {"nodes": {"n1": {"owner": "u1"}}})
        before = (self.state / "phone.json").stat().st_mtime_ns
        m0049.run({"state": str(self.state)})
        self.assertEqual((self.state / "phone.json").stat().st_mtime_ns, before, "nothing to take off, nothing written")


if __name__ == "__main__":
    unittest.main()
