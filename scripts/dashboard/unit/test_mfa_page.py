"""The second step of signing in is served as the sign-in page is: its
cookie Secure where the browser came over TLS, and the page under the
content security policy with its inline script allowed by hash."""
import base64
import hashlib
import io
import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import server  # noqa: E402


class Asker:
    def __init__(self, tls):
        self.tls, self.sent, self.status, self.wfile = tls, [], None, io.BytesIO()

    def _over_tls(self):
        return self.tls

    def send_response(self, status):
        self.status = status

    def send_header(self, k, v):
        self.sent.append((k, v))

    def end_headers(self):
        pass


class OwesASecondFactor(unittest.TestCase):
    """An account whose role requires a second factor it has not set up sets
    that up on its Profile and changes nothing else there: a share password
    set first opened its shares, which ask for no second factor."""

    def press(self, action, owes=True):
        h = mock.Mock(spec=server.Handler)
        h._account.return_value = ({"name": "ann", "uid": "u_1"}, "u_1")
        h._who.return_value = {"name": "ann", "uid": "u_1"}
        h._owes_second_factor.side_effect = lambda: server.Handler._owes_second_factor(h)
        h._json.side_effect = lambda body, code=200, cookie=None: (code, body)
        with mock.patch.object(server.mfa, "enabled", lambda uid: not owes), \
                mock.patch.object(server.roles, "two_factor_required", lambda u: True), \
                mock.patch.object(server.users, "get", lambda n: {"name": n}), \
                mock.patch.object(server.profiletab, "verb", lambda me, act, req, origin="": ({"did": act}, 200, None)):
            return server.Handler._profile(h, {"action": action, "password": "x"})

    def test_it_sets_the_factor_up_and_nothing_else(self):
        for act in ("2fa-totp-begin", "2fa-totp-confirm", "2fa-passkey-add"):
            self.assertEqual(self.press(act), (200, {"did": act}))
        for act in ("smb-password", "save", "password", "reach-set", "device-signout", ""):
            code, body = self.press(act)
            self.assertEqual((code, body.get("two_factor_setup")), (403, True), act)
        self.assertEqual(self.press("smb-password", owes=False)[0], 200, "once it has one, its Profile is its own")


class MfaPage(unittest.TestCase):
    def page(self, tls):
        a = Asker(tls)
        with mock.patch.object(server, "purpose_token", lambda u, purpose, ttl: "tok"), \
                mock.patch.object(server.mfa, "passkey_ids", lambda uid: []), \
                mock.patch.object(server.featuresoff, "banner_html", lambda: ""):
            server.Handler._mfa_page(a, {"name": "ann", "uid": "u_1"}, "/")
        return a, dict(a.sent)

    def test_the_cookie_is_secure_over_tls(self):
        _, h = self.page(True)
        self.assertTrue(h["Set-Cookie"].startswith("bb_mfa=tok; "))
        self.assertTrue(h["Set-Cookie"].endswith("; Secure"))
        self.assertIn("HttpOnly; SameSite=Strict", h["Set-Cookie"])

    def test_over_plain_http_it_is_kept(self):
        _, h = self.page(False)
        self.assertNotIn("Secure", h["Set-Cookie"])

    def test_the_login_page_s_headers(self):
        a, h = self.page(True)
        self.assertEqual(h["X-Content-Type-Options"], "nosniff")
        self.assertEqual(h["Cache-Control"], "no-store")
        body = a.wfile.getvalue()
        inline = [m for m in re.findall(rb"<script[^>]*>(.*?)</script>", body, re.S) if m.strip()]
        self.assertTrue(inline, "the passkey step is an inline script")
        for block in inline:
            self.assertIn("'sha256-" + base64.b64encode(hashlib.sha256(block).digest()).decode() + "'",
                          h["Content-Security-Policy"])
        self.assertNotIn("script-src 'self' 'unsafe-inline'", h["Content-Security-Policy"])


if __name__ == "__main__":
    unittest.main()
