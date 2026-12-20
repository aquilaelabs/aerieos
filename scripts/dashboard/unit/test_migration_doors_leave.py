"""Migration 0049: a node enrolled with the Tailscale door keeps no door on
its record, since no row switches one any more; a cloudflared door and a
node's WireGuard tunnel are kept as they are."""
import json
import os
import sqlite3
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.dirname(HERE)
SCHEMA = os.path.join(DASH, "migrations", "0001_init.sql")
MIGRATION = os.path.join(DASH, "statemigrations", "0052_doors_leave.sql")


class DoorsLeave(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        with open(SCHEMA, encoding="utf-8") as f:
            self.db.executescript(f.read())

    def put(self, nid, kind, config):
        self.db.execute("INSERT INTO nodes VALUES (?, ?, ?, '', 0, 'online', 1, '', '[]', '{}', '[]', '{}', '{}', '{}', ?)",
                        (nid, nid, kind, json.dumps(config)))

    def config(self, nid):
        return json.loads(self.db.execute("SELECT config FROM nodes WHERE id = ?", (nid,)).fetchone()[0])

    def run_it(self):
        with open(MIGRATION, encoding="utf-8") as f:
            self.db.executescript(f.read())

    def test_a_tailscale_door_goes_and_the_rest_stays(self):
        tunnel = {"kind": "wireguard", "addr": "10.6.0.5"}
        self.put("n_ts", "agent", {"user": "bb", "door": {"kind": "tailscale", "host": ""}, "tunnel": tunnel})
        self.put("n_cf", "agent", {"user": "bb", "door": {"kind": "cloudflared", "host": "ssh.example.com"}})
        self.put("n_none", "agent", {"user": "bb"})
        self.run_it()
        self.assertEqual(self.config("n_ts"), {"user": "bb", "tunnel": tunnel})
        self.assertEqual(self.config("n_cf"), {"user": "bb", "door": {"kind": "cloudflared", "host": "ssh.example.com"}})
        self.assertEqual(self.config("n_none"), {"user": "bb"})
        # A second run finds nothing to do.
        self.run_it()
        self.assertEqual(self.config("n_ts"), {"user": "bb", "tunnel": tunnel})


if __name__ == "__main__":
    unittest.main()
