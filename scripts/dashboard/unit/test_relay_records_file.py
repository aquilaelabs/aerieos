"""A records file named on a node reaches the controller: `aerie bug
add --from FILE` and `aerie roadmap add --from FILE` were relayed with the
path alone, and the controller's copy of the tree holds nothing in dist/ or
/tmp, so the read said No such file for a file that was there. The node's
side reads it and sends it as the verb's stdin, the words saying --from -,
and the controller hands it to that verb and to no other."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import bbrelay  # noqa: E402

LIB = os.path.join(os.path.dirname(__file__), "..", "..", "lib")


class Controller(BaseHTTPRequestHandler):
    seen = []
    most = 0

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        Controller.seen.append(json.loads(self.rfile.read(n) or b"{}"))
        data = json.dumps({"code": 0, "out": "filed B9\n", "err": ""}).encode()
        if Controller.most and n > Controller.most:
            data = json.dumps({"error": f"body too large: {n} bytes, and this takes {Controller.most}"}).encode()
        self.send_response(413 if Controller.most and n > Controller.most else 200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format, *args):     # noqa: A002 (the base class's name)
        pass


class NodeSide(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Controller)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        Controller.seen = []
        self.env = {**os.environ, "AERIE_CONTROLLER": f"http://127.0.0.1:{self.srv.server_port}",
                    "AERIE_AUTH_HEADER": "Bearer x", "AERIE_RELAY_PROJECT": "alpha", "HOME": self.tmp,
                    "WORKSPACE": self.tmp}
        self.env.pop("AERIE_CONTROLLER_PIN", None)

    def relay(self, *words):
        return subprocess.run([sys.executable, os.path.join(LIB, "relay.py"), "", *words], cwd=self.tmp,
                              env=self.env, capture_output=True, text=True, timeout=60, check=False)

    def test_the_file_goes_as_stdin(self):
        f = Path(self.tmp) / "x.json"
        f.write_text('{"kind": "bugs", "records": [{"title": "One"}]}')
        for verb in ("bug", "roadmap"):
            Controller.seen = []
            r = self.relay(verb, "add", "--from", str(f))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(Controller.seen[0]["argv"], [verb, "add", "--from", "-"])
            self.assertEqual(Controller.seen[0]["stdin"], f.read_text())

    def test_a_missing_file_is_said_here(self):
        r = self.relay("bug", "add", "--from", os.path.join(self.tmp, "nope.json"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("No such file", r.stderr)
        self.assertEqual(Controller.seen, [], "nothing sent")

    def test_a_file_the_controller_will_not_take_whole_says_to_split_it(self):
        f = Path(self.tmp) / "big.json"
        f.write_text('{"kind": "bugs", "records": [' + ", ".join(['{"title": "One"}'] * 400) + "]}")
        Controller.most = 4096
        self.addCleanup(setattr, Controller, "most", 0)
        r = self.relay("bug", "add", "--from", str(f))
        self.assertEqual(r.returncode, 1)
        self.assertIn(f"{f} is too large to send", r.stderr)
        self.assertIn("Split its records into several files", r.stderr)
        self.assertIn("nothing was added", r.stderr)

    def test_other_words_carry_no_stdin(self):
        self.relay("bug", "add", "a title", "--repro", "--from here")
        self.assertNotIn("stdin", Controller.seen[0])


class ControllerSide(unittest.TestCase):
    def ran(self, argv, stdin):
        seen = {}

        def fake(cmd, **kw):
            seen.update(kw)
            return subprocess.CompletedProcess(cmd, 0, "ok\n", "")
        users = mock.Mock(mint_session=lambda p, uid="": "t", seat_of=lambda me: "")
        with tempfile.TemporaryDirectory() as ws, mock.patch.object(bbrelay, "WORKSPACE", Path(ws)), \
                mock.patch.object(bbrelay, "users", users), mock.patch.object(bbrelay.subprocess, "run", fake):
            (Path(ws) / "alpha").mkdir()
            out, status = bbrelay.run({"session": False}, {"argv": argv, "stdin": stdin, "cwd": ""}, "alpha")
        return out, status, seen

    def test_stdin_reaches_a_from_dash_verb_and_no_other(self):
        _out, status, kw = self.ran(["bug", "add", "--from", "-"], "{}")
        self.assertEqual((status, kw.get("input")), (200, "{}"))
        _out, _status, kw = self.ran(["bug", "list"], "{}")
        self.assertNotIn("input", kw)
        self.assertEqual(kw.get("stdin"), subprocess.DEVNULL)


class RouteLimit(unittest.TestCase):
    def test_the_relay_route_takes_the_megabyte_the_relay_allows(self):
        """The route's own limit is above the megabyte of text bbrelay
        holds a records file to: at the default a file over 64 KB was
        refused before the relay saw it."""
        import re
        src = (Path(__file__).resolve().parents[1] / "server.py").read_text(encoding="utf-8")
        m = re.search(r'Route\("POST", "exact", "/api/v1/bb",[^\n]*max_body=([0-9* ]+)\)', src)
        self.assertTrue(m, "the route names its own limit")
        n = 1
        for part in m.group(1).split("*"):
            n *= int(part)
        self.assertGreater(n, 1_000_000)


if __name__ == "__main__":
    unittest.main()
