"""The Windows companion learns what it holds its controller to before it
sends anything: the name's certificate by the system's authorities, else
the key the controller presents, on connections that carry no request; the
sign-in that carries the password is held to what was learned, and so is
every call after it, the window's own list among them.

Real sockets on loopback, served by the dashboard's own tls.py."""
import json
import os
import shutil
import ssl
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(REPO, "apps", "windows"))
import signing  # noqa: E402
import tls  # noqa: E402
from bbcompanion import core  # noqa: E402


class Handler(BaseHTTPRequestHandler):
    """Enough of a device door: a sign-in answered, and every request kept."""
    protocol_version = "HTTP/1.0"

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        self.server.asked.append((self.path, body, self.headers.get("Authorization", "")))
        raw = json.dumps({"token": "bbd_made", "device": {"id": "d1", "name": "pc"}, "account": "me",
                          "projects": []}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, format, *args):
        del format, args


class Both(tls.WrapOnItsThread, ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        del request, client_address          # a client that leaves mid-handshake is the test's own doing


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        was = signing.MASTER, signing.PREVIOUS, tls.RUN_DIR
        signing.MASTER, signing.PREVIOUS = bytes(range(32)), None
        self.addCleanup(lambda: setattr(signing, "MASTER", was[0]) or setattr(signing, "PREVIOUS", was[1])
                        or setattr(tls, "RUN_DIR", was[2]))
        tls.RUN_DIR = self.tmp
        tls.configure(state=self.tmp, seal_fn=signing.seal, unseal_fn=signing.unseal,
                      sealing_fn=lambda: signing.MASTER is not None)
        tls._ctx, tls._pending, tls._mode = None, {}, "http"
        self.addCleanup(lambda: setattr(tls, "_ctx", None))
        self.pin = tls.apply({"tls_mode": "http"}.get, names=["127.0.0.1"])["pin"]
        self.srv = Both(("127.0.0.1", 0), Handler)
        self.srv.asked = []
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.port = self.srv.server_address[1]


class LearnedFirst(Case):
    def test_the_key_is_learned_on_a_connection_that_asks_nothing(self):
        self.assertEqual(core.learn_pin(f"https://127.0.0.1:{self.port}"), self.pin)
        self.assertTrue(self.pin.startswith("sha256//"))
        self.assertEqual(self.srv.asked, [])

    def test_plain_http_holds_to_nothing(self):
        self.assertEqual(core.learn_pin(f"http://127.0.0.1:{self.port}"), "")
        self.assertEqual(self.srv.asked, [])

    def test_a_name_the_authorities_vouch_for_is_held_to_them(self):
        import contextlib
        import socket

        class Ctx:
            def wrap_socket(self, raw, server_hostname=None):
                return contextlib.nullcontext()
        with mock.patch.object(socket, "create_connection", lambda *a, **k: contextlib.nullcontext()), \
                mock.patch.object(ssl, "create_default_context", lambda: Ctx()):
            self.assertEqual(core.learn_pin("https://aerie.example"), "ca")

    def test_the_sign_in_is_held_to_the_key_and_keeps_it(self):
        r = core.sign_in(f"https://127.0.0.1:{self.port}", "me", "pw", "pc")
        self.assertEqual((r.get("error"), r["token"], r["pin"]), (None, "bbd_made", self.pin))
        self.assertEqual([(p, b["password"]) for p, b, _ in self.srv.asked], [("/api/v1/device/signin", "pw")])

    def test_another_key_at_the_sign_in_is_sent_no_password(self):
        other = tls.key_pin_of(tls.self_signed(["127.0.0.1"])[0])
        with mock.patch.object(core, "learn_pin", lambda url: other):
            r = core.sign_in(f"https://127.0.0.1:{self.port}", "me", "pw", "pc")
        self.assertIn("controller key changed", r["error"])
        self.assertNotIn("token", r)
        self.assertEqual(self.srv.asked, [])

    def test_a_key_that_cannot_be_read_is_sent_no_password(self):
        with mock.patch.object(core, "learn_pin", lambda url: ""):
            r = core.sign_in(f"https://127.0.0.1:{self.port}", "me", "pw", "pc")
        self.assertIn("nothing was sent", r["error"])
        self.assertEqual(self.srv.asked, [])

    def test_every_door_made_from_what_is_kept_is_held_to_the_pin(self):
        url = f"https://127.0.0.1:{self.port}"
        c = {"url": url, "token": "bbd_made"}
        other = tls.key_pin_of(tls.self_signed(["127.0.0.1"])[0])
        st, _ = core.door_of(c, {"pin": self.pin}).ctl.call("projects", {})
        self.assertEqual((st, [a for _, _, a in self.srv.asked]), (200, ["Bearer bbd_made"]))
        st, r = core.door_of(c, {"pin": other}).ctl.call("projects", {})
        self.assertEqual(st, 0)
        self.assertIn("controller key changed", r["error"])
        self.assertEqual(len(self.srv.asked), 1, "and the token went to no other key")
        comp = core.companion_of(c, {"pin": other, "picked": {"alpha": self.tmp}}, os.path.join(self.tmp, "data"))
        self.assertEqual(comp.door.ctl.pin, other)

    def test_no_door_is_made_beside_the_one_helper(self):
        for name in ("app.py", "__main__.py"):
            with open(os.path.join(REPO, "apps", "windows", "bbcompanion", name), encoding="utf-8") as f:
                text = f.read()
            self.assertNotIn("DeviceDoor(", text, name)
            self.assertNotIn("core.Companion(", text, name)

    def test_a_controller_that_is_not_there_is_said(self):
        self.srv.shutdown()
        self.srv.server_close()
        r = core.sign_in(f"https://127.0.0.1:{self.port}", "me", "pw", "pc")
        self.assertIn("Error", r["error"])


if __name__ == "__main__":
    unittest.main()
