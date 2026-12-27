"""Migration 0049: a container's AMD card setting is taken off its record
and a Mac node is named, each said once to every administrator, and a
second run changes nothing."""
import importlib.util
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "m0049", os.path.join(os.path.dirname(HERE), "statemigrations", "0051_amd_mac_leave.py"))
m0049 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m0049)


class AmdLeaves(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.state, True)
        (self.state / "users.json").write_text(json.dumps({"users": {
            "owner": {"uid": "u_0000000a", "role": "owner"}, "ann": {"uid": "u_0000000b", "role": "user"}}}))

    def notices(self, uid):
        f = self.state / "notices" / f"{uid}.json"
        return json.loads(f.read_text()) if f.exists() else []

    def test_an_amd_setting_is_taken_off_and_said(self):
        (self.state / "devapps.json").write_text(json.dumps({
            "media": {"main": {"rev": "a", "gpu": "amd"}, "web-b": {"gpu": "amd"}},
            "ml": {"main": {"gpu": "nvidia"}}, "plain": {"main": {}}}))
        m0049.run({"state": str(self.state)})
        doc = json.loads((self.state / "devapps.json").read_text())
        self.assertEqual(doc["media"], {"main": {"rev": "a"}, "web-b": {}})
        self.assertEqual(doc["ml"]["main"], {"gpu": "nvidia"}, "an NVIDIA setting stays")
        said = self.notices("u_0000000a")
        self.assertEqual(len(said), 1)
        self.assertIn("media, media (web-b)", said[0]["text"])
        self.assertEqual(self.notices("u_0000000b"), [], "a plain account is not told")
        m0049.run({"state": str(self.state)})
        self.assertEqual(len(self.notices("u_0000000a")), 1, "a second run finds nothing")

    def test_a_mac_node_is_named_once_and_left_on_its_row(self):
        con = sqlite3.connect(self.state / "aerieos.db")
        con.execute("CREATE TABLE nodes (id TEXT, name TEXT, state TEXT, reported TEXT)")
        rows = [("n_1", "macbook", "online", {"distro": {"family": "macos"}}),
                ("n_2", "oldmac", "retired", {"distro": {"family": "macos"}}),
                ("n_3", "box", "online", {"distro": {"family": "deb"}}),
                ("n_4", "odd", "online", "not json")]
        con.executemany("INSERT INTO nodes VALUES (?, ?, ?, ?)",
                        [(i, n, s, r if isinstance(r, str) else json.dumps(r)) for i, n, s, r in rows])
        con.commit()
        con.close()
        m0049.run({"state": str(self.state)})
        said = self.notices("u_0000000a")
        self.assertEqual(len(said), 1)
        self.assertIn("remove macbook on the Nodes page", said[0]["text"])
        self.assertNotIn("oldmac", said[0]["text"], "a retired one is not named")
        m0049.run({"state": str(self.state)})
        self.assertEqual(len(self.notices("u_0000000a")), 1, "named once")
        con = sqlite3.connect(self.state / "aerieos.db")
        self.assertEqual(con.execute("SELECT count(*) FROM nodes").fetchone()[0], 4, "no row is touched")
        con.close()

    def test_nothing_to_take_off_writes_nothing(self):
        m0049.run({"state": str(self.state)})
        self.assertFalse((self.state / "devapps.json").exists())
        self.assertEqual(self.notices("u_0000000a"), [])


if __name__ == "__main__":
    unittest.main()
