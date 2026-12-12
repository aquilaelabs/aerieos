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
