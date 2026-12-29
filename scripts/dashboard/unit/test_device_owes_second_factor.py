"""A person's device is held at the door while a role of the account requires
a second factor it has not set up, as the dashboard holds the account to its
setup page. The sign-in minted and kept a token at every try (for an app
whose first read was then refused), and a device signed in before the role
came to require one went on being answered."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import server  # noqa: E402


class Asker:
    """What _device reads of a request, and where its answer goes."""
    command = "POST"
    client_address = ("192.0.2.9", 1)

    def __init__(self, verb, body=None, token=""):
        self.path = "/api/v1/device/" + verb
        self.headers = {"Authorization": f"Bearer {token}"} if token else {}
        self.body, self.said = body or {}, None

    _device_owes = staticmethod(server.Handler._device_owes)

    def _feature_off(self, *a):
        return False

    def _read_json(self):
        return self.body

    def _q(self):
        return {}

    def _peer(self):
        return "192.0.2.9"

    def _json(self, payload, status=200):
        self.said = (payload, status)


class Held(unittest.TestCase):
    def setUp(self):
        self.minted, self.required, self.has = [], True, False
        me = {"name": "ann", "uid": "u_1"}
        users = mock.Mock()
        users.authenticate.return_value = me
        users.get.return_value = me
        users.uid_of.return_value = "u_1"
        devices = mock.Mock()
        devices.door_refused.return_value = ""
        devices.mint_for.side_effect = lambda u, name, kind: (self.minted.append(kind) or {"id": "d_1"}, {"token": "t"})
        devices.authenticate.return_value = {"account": me, "device": "d_1", "name": "a phone", "kind": "phone"}
        devices.verb.return_value = ({"ok": True}, 200)
        self.devices = devices
        mfa = mock.Mock()
        mfa.enabled.side_effect = lambda uid: self.has
        roles = mock.Mock()
        roles.two_factor_required.side_effect = lambda u: self.required
        for name, value in (("users", users), ("devices", devices), ("mfa", mfa), ("roles", roles),
                            ("NODES_DOWN", False), ("kept_out", lambda u: False)):
            p = mock.patch.object(server, name, value)
            p.start()
            self.addCleanup(p.stop)

    def ask(self, verb, body=None, token=""):
        a = Asker(verb, body, token)
        server.Handler._device(a)
        return a.said

    def test_a_sign_in_mints_nothing_while_the_account_owes_its_second_factor(self):
        body, status = self.ask("signin", {"username": "ann", "password": "x"})
        self.assertEqual(status, 403)
        self.assertTrue(body["two_factor_setup"])
        self.assertIn("set it up on the dashboard first", body["error"])
        self.assertEqual(self.minted, [])

    def test_where_no_role_requires_one_it_signs_in_as_ever(self):
        self.required = False
        body, status = self.ask("signin", {"username": "ann", "password": "x", "kind": "phone"})
        self.assertEqual((status, self.minted), (200, ["phone"]))

    def test_a_device_signed_in_before_is_held_too_and_may_still_sign_out(self):
        body, status = self.ask("whoami", token="t")
        self.assertEqual(status, 403)
        self.assertTrue(body["two_factor_setup"])
        self.devices.verb.assert_not_called()
        self.assertEqual(self.ask("signout", token="t")[1], 200)
        self.has = True
        self.assertEqual(self.ask("whoami", token="t")[1], 200)


if __name__ == "__main__":
    unittest.main()
