"""AerieOS sends no mail: the migration takes away the mail server's
settings and password, the ledger's row for that password and each
person's email destinations, keeping every other setting and destination,
and says once what went to whom it touched."""
import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "m0049", os.path.join(os.path.dirname(HERE), "statemigrations", "0049_mail_leaves.py"))
m0049 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m0049)

OWNER, ANN, BOB = "u_00000001", "u_00000002", "u_00000003"


class MailLeaves(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.state, True)

    def put(self, name, doc):
        (self.state / name).write_text(json.dumps(doc))

    def get(self, name):
        return json.loads((self.state / name).read_text())

    def notices(self, uid):
        f = self.state / "notices" / f"{uid}.json"
        return [r["text"] for r in json.loads(f.read_text())] if f.exists() else []

    def lived_in(self):
        self.put("settings.json", {"smtp_host": "mail.example.com", "smtp_port": "587", "smtp_password": "sealed:x",
                                   "smtp_from": "AerieOS <a@example.com>", "tls_email": "me@example.com"})
        self.put("connections.json", {"setting:smtp_password": {"by": "owner", "at": 1}, "git:web": {"by": "ann", "at": 2}})
        self.put("reach.json", {ANN: {"dest": [{"id": "e1", "kind": "email", "fields": {"to": "ann@example.com"}},
                                               {"id": "w1", "kind": "webhook", "fields": {"url": "sealed:y"}}],
                                      "sent": {"e1": {"k": 1}, "w1": {"k": 2}}},
                                BOB: {"dest": [{"id": "n1", "kind": "ntfy", "fields": {}}], "sent": {}}})
        self.put("users.json", {"users": {"owner": {"uid": OWNER, "role": "owner"}, "ann": {"uid": ANN, "role": "user"},
                                          "bob": {"uid": BOB, "role": "admin"}}})

    def test_what_mail_kept_goes_and_the_rest_stays(self):
        self.lived_in()
        m0049.run({"state": str(self.state)})
        self.assertEqual(self.get("settings.json"), {"tls_email": "me@example.com"})
        self.assertEqual(list(self.get("connections.json")), ["git:web"])
        reach = self.get("reach.json")
        self.assertEqual([d["id"] for d in reach[ANN]["dest"]], ["w1"])
        self.assertEqual(list(reach[ANN]["sent"]), ["w1"])
        self.assertEqual([d["id"] for d in reach[BOB]["dest"]], ["n1"])

    def test_it_is_said_once_to_whom_it_touched(self):
        self.lived_in()
        m0049.run({"state": str(self.state)})
        self.assertEqual(len(self.notices(ANN)), 1)
        self.assertIn("no longer reaches you by email", self.notices(ANN)[0])
        for admin in (OWNER, BOB):
            self.assertEqual(len(self.notices(admin)), 1, admin)
            self.assertIn("no longer has Mail", self.notices(admin)[0])
        m0049.run({"state": str(self.state)})
        self.assertEqual((len(self.notices(ANN)), len(self.notices(OWNER))), (1, 1), "a second run says nothing again")

    def test_an_install_that_never_set_mail_is_left_as_it_was(self):
        self.put("settings.json", {"tls_email": "me@example.com"})
        self.put("reach.json", {BOB: {"dest": [{"id": "n1", "kind": "ntfy"}], "sent": {}}})
        before = {n: (self.state / n).read_text() for n in ("settings.json", "reach.json")}
        m0049.run({"state": str(self.state)})
        self.assertEqual({n: (self.state / n).read_text() for n in before}, before)
        self.assertFalse((self.state / "notices").exists())
        m0049.run({"state": str(self.state / "nowhere")})


if __name__ == "__main__":
    unittest.main()
