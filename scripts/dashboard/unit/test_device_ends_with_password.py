"""A phone's device token is the whole person, as a browser's cookie is, and
ends with the account's password the same way: one signed in before the
password last changed is signed out. A PC's and an editor's, which speak to
their own door alone, stay until Disconnect."""
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import db       # noqa: E402
import devices  # noqa: E402


class Ends(unittest.TestCase):
    def setUp(self):
        db.configure(state=tempfile.mkdtemp())
        self.accounts = {"users": {"ann": {"uid": "u_0000000a", "role": "owner"}}}
        was = devices.USERS
        devices.USERS = lambda: self.accounts
        self.addCleanup(lambda: setattr(devices, "USERS", was))
        self.ann = {**self.accounts["users"]["ann"], "name": "ann"}

    def sign_in(self, kind):
        row, tok = devices.mint_for(self.ann, f"a {kind}", kind)
        return row["id"], tok["token"]

    def test_a_phone_signed_in_before_the_password_changed_is_signed_out(self):
        phone, ptok = self.sign_in("phone")
        pc, ctok = self.sign_in("pc")
        self.assertEqual(devices.authenticate(ptok)["device"], phone)
        # The password changes a moment later.
        self.accounts["users"]["ann"]["password_at"] = int(time.time()) + 5
        self.ann = {**self.accounts["users"]["ann"], "name": "ann"}
        self.assertIn("signed out", devices.authenticate(ptok).get("error", ""))
        self.assertEqual(devices.authenticate(ctok)["device"], pc, "a PC's token is its own door's, and stays")
        self.assertEqual([d["id"] for d in devices.listed(self.ann)], [pc], "and the phone is not counted as signed in")

    def test_a_phone_signed_in_after_the_change_is_good(self):
        self.accounts["users"]["ann"]["password_at"] = int(time.time()) - 5
        self.ann = {**self.accounts["users"]["ann"], "name": "ann"}
        phone, tok = self.sign_in("phone")
        self.assertEqual(devices.authenticate(tok)["device"], phone)
        self.assertEqual([d["id"] for d in devices.listed(self.ann)], [phone])

    def test_an_account_that_never_changed_its_password_keeps_its_phone(self):
        phone, tok = self.sign_in("phone")
        self.assertEqual(devices.authenticate(tok)["device"], phone)


if __name__ == "__main__":
    unittest.main()
