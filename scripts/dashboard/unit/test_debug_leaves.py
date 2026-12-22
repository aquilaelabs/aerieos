"""No debug mode and no dev features switch: the migration takes away the
two switches, the token and the key kept for them, the ledger's row for the
token and each space's grants of diagnostics and machine logs, keeps every
other setting, and says once to the administrators what went, only where
something was set."""
import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "m0057", os.path.join(os.path.dirname(HERE), "statemigrations", "0057_debug_and_dev_switches_leave.py"))
m0057 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m0057)

OWNER, ANN, BOB = "u_00000001", "u_00000002", "u_00000003"


class DebugLeaves(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.state, True)
        self.put("users.json", {"users": {"owner": {"uid": OWNER, "role": "owner"}, "ann": {"uid": ANN, "role": "user"},
                                          "bob": {"uid": BOB, "role": "admin"}}})

    def put(self, name, doc):
        (self.state / name).write_text(json.dumps(doc))

    def get(self, name):
        return json.loads((self.state / name).read_text())

    def notices(self, uid):
        f = self.state / "notices" / f"{uid}.json"
        return [r["text"] for r in json.loads(f.read_text())] if f.exists() else []

    def lived_in(self):
        self.put("settings.json", {"debug_mode": True, "offer_unvetted": True, "release_token": "sealed:x",
                                   "catalog_test_key": "ab" * 32, "release_channel": "dev", "tls_email": "me@example.com"})
        self.put("connections.json", {"setting:release_token": {"by": "owner", "at": 1}, "git:web": {"by": "ann", "at": 2}})
        self.put("claude-prefs.json", {"projects": {"web": {"node": "n_1", "diag": True, "log_from": ["n_1"]},
                                                    "app": {"node": "n_2", "diag": False, "log_from": []},
                                                    "lib": {"node": "n_2"}},
                                       "users": {OWNER: {"web": {"model": "x"}}}})

    def test_what_the_switches_kept_goes_and_the_rest_stays(self):
        self.lived_in()
        m0057.run({"state": str(self.state)})
        self.assertEqual(self.get("settings.json"), {"release_channel": "dev", "tls_email": "me@example.com"})
        self.assertEqual(list(self.get("connections.json")), ["git:web"])
        prefs = self.get("claude-prefs.json")
        self.assertEqual(prefs["projects"], {"web": {"node": "n_1"}, "app": {"node": "n_2"}, "lib": {"node": "n_2"}})
        self.assertEqual(prefs["users"], {OWNER: {"web": {"model": "x"}}})

    def test_it_is_said_once_to_the_administrators(self):
        self.lived_in()
        m0057.run({"state": str(self.state)})
        m0057.run({"state": str(self.state)})
        for uid in (OWNER, BOB):
            said = self.notices(uid)
            self.assertEqual(len(said), 1, said)
            self.assertIn("Debug mode and the dev features switch are gone", said[0])
            self.assertIn("1 space had been granted", said[0])
            self.assertIn("aerie diag read FILE", said[0])
            self.assertIn("token for unpublished builds", said[0])
        self.assertEqual(self.notices(ANN), [])

    def test_an_install_that_set_nothing_is_told_nothing(self):
        self.put("settings.json", {"tls_email": "me@example.com", "offer_unvetted": False})
        self.put("claude-prefs.json", {"projects": {"web": {"node": "n_1"}}, "users": {}})
        m0057.run({"state": str(self.state)})
        self.assertEqual(self.get("settings.json"), {"tls_email": "me@example.com"})
        self.assertEqual(self.notices(OWNER), [])

    def test_an_empty_state_is_left_alone(self):
        m0057.run({"state": str(self.state)})
        self.assertFalse((self.state / "settings.json").exists())
        self.assertFalse((self.state / "claude-prefs.json").exists())


if __name__ == "__main__":
    unittest.main()
