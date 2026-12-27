"""An account whose role requires a second factor keeps its last one: Profile's
Remove is refused for it and allowed while another factor is left, or where
no role requires one."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import profiletab  # noqa: E402


class Mfa:
    def __init__(self, totp=True, passkeys=()):
        self.rec = {"totp": {"on": totp}, "passkeys": [{"id": k} for k in passkeys]}
        self.removed = []

    def enabled(self, uid):
        return bool(self.rec["totp"]["on"] or self.rec["passkeys"])

    def record(self, uid):
        return self.rec

    def totp_remove(self, uid):
        self.removed.append("totp")
        self.rec["totp"]["on"] = False

    def passkey_remove(self, uid, pid):
        self.removed.append(pid)
        self.rec["passkeys"] = [p for p in self.rec["passkeys"] if p["id"] != pid]

    def remove_all(self, uid):
        pass


class Users:
    def uid_of(self, me):
        return "u_1"

    def get(self, name):
        return {"name": name}


class KeepTheLast(unittest.TestCase):
    def remove(self, m, what, required=True):
        with mock.patch.object(profiletab, "mfa", m), mock.patch.object(profiletab, "users", Users()), \
                mock.patch.object(profiletab, "audit", lambda *a, **k: None), \
                mock.patch.object(profiletab, "two_factor_required", lambda u: required), \
                mock.patch.object(profiletab, "_fresh", lambda uid, req, origin: True):
            return profiletab.two_factor({"name": "ann"}, "2fa-remove", {"what": what}, "")

    def test_the_last_factor_of_a_required_account_is_kept(self):
        m = Mfa(totp=True)
        body, status = self.remove(m, "totp")
        self.assertEqual(status, 409)
        self.assertIn("requires a second factor", body["error"])
        self.assertEqual(m.removed, [])

    def test_one_of_two_goes(self):
        m = Mfa(totp=True, passkeys=("k1",))
        self.assertEqual(self.remove(m, "passkey:k1")[1], 200)
        self.assertEqual(m.removed, ["k1"])
        self.assertEqual(self.remove(m, "totp")[1], 409)

    def test_without_a_requirement_the_last_goes(self):
        m = Mfa(totp=True)
        self.assertEqual(self.remove(m, "totp", required=False)[1], 200)
        self.assertEqual(m.removed, ["totp"])


if __name__ == "__main__":
    unittest.main()
