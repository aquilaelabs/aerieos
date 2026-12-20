"""Migrations 0049 and 0050: the apps that left take what an install stored
for them with them. The settings of their switches leave settings.json, the
others stay as they were, and their devices leave the store; a phone's
device stays."""
import importlib.util
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
MIG = os.path.join(os.path.dirname(HERE), "statemigrations")
_spec = importlib.util.spec_from_file_location("m0049", os.path.join(MIG, "0049_desktop_apps_leave.py"))
m0049 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m0049)


class Settings(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        self.file = self.state / "settings.json"

    def test_the_gone_switches_leave_and_the_rest_stay(self):
        kept = {"apps_android": False, "offer_unvetted": True}
        self.file.write_text(json.dumps({**kept, **{k: False for k in m0049.GONE}}))
        m0049.run({"state": str(self.state)})
        self.assertEqual(json.loads(self.file.read_text()), kept)
        m0049.run({"state": str(self.state)})
        self.assertEqual(json.loads(self.file.read_text()), kept, "a second run changes nothing")

    def test_no_file_or_none_of_them_is_left_alone(self):
        m0049.run({"state": str(self.state)})
        self.assertFalse(self.file.exists())
        self.file.write_text('{"apps_android": true}')
        before = self.file.stat().st_mtime_ns
        m0049.run({"state": str(self.state)})
        self.assertEqual(self.file.stat().st_mtime_ns, before)


class Devices(unittest.TestCase):
    def test_the_gone_kinds_leave_the_store_and_a_phone_stays(self):
        db = sqlite3.connect(":memory:")
        with open(os.path.join(os.path.dirname(HERE), "migrations", "0006_devices.sql"), encoding="utf-8") as f:
            db.executescript(f.read())
        kinds = ("phone", "pc", "editor")
        for i, k in enumerate(kinds):
            db.execute("INSERT INTO devices (id, uid, name, kind, secret_hash, created) VALUES (?, 'u', ?, ?, ?, 0)",
                       (f"d{i}", k, k, f"h{i}"))
        with open(os.path.join(MIG, "0050_desktop_apps_devices_go.sql"), encoding="utf-8") as f:
            sql = f.read()
        db.executescript(sql)
        left = sorted(r[0] for r in db.execute("SELECT kind FROM devices"))
        self.assertIn("phone", left)
        self.assertNotIn("editor", left)
        self.assertNotIn("pc", left)


if __name__ == "__main__":
    unittest.main()
