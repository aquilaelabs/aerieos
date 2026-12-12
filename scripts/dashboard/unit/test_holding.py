"""The page a container serves when its build may not start on /config
(holding.py): every path and method answers 503 with the refusal's own
sentence and the way back, plain HTML with no script and nothing fetched,
on a /config that is refused or cannot be read at all, and the process
ends once the build may start; and the shell side holds it for the
container alone."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import holding  # noqa: E402
import product  # noqa: E402
import stateversion as sv  # noqa: E402

SCRIPTS = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))


class Held(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.state, True)
        (self.state / "users.json").write_text("{}")
        (self.state / "state.json").write_text(json.dumps({"state": sv.current() + 1, "by": "99.0.0"}))
        self.srv = holding.serve(self.state, 0, "127.0.0.1")
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def ask(self, path="/", method="GET", data=None):
        req = urllib.request.Request(self.base + path, method=method, data=data)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:      # noqa: S310 (this test's own server)
                return r.status, dict(r.headers), r.read().decode()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, dict(e.headers), e.read().decode()

    def test_every_path_and_method_says_why_with_503(self):
        for path, method, data in (("/", "GET", None), ("/login", "GET", None), ("/api/status", "GET", None),
                                   ("/api/v1/nodes", "POST", b"{}"), ("/anything/at/all?x=1", "DELETE", None)):
            code, head, body = self.ask(path, method, data)
            self.assertEqual(code, 503, path)
            self.assertIn("Downgrades are not supported", body, path)
            self.assertIn("99.0.0", body)
            self.assertIn(f"<title>{product.NAME} did not start</title>", body)
            self.assertEqual(head.get("Cache-Control"), "no-store")
            self.assertTrue(head.get("Retry-After"))
        code, head, body = self.ask("/", "HEAD")
        self.assertEqual((code, body), (503, ""))

    def test_the_page_is_plain_and_fetches_nothing(self):
        _, head, body = self.ask()
        low = body.lower()
        for word in ("<script", "<link", "<img", "<iframe", "src=", "href=", "url(", "@import", "http://", "https://"):
            self.assertNotIn(word, low, word)
        self.assertIn("default-src 'none'", head.get("Content-Security-Policy", ""))
        self.assertNotIn("—", body)

    def test_the_way_back_names_the_copy_and_the_command_where_there_is_a_copy(self):
        _, _, body = self.ask()
        self.assertNotIn("stateversion.py back", body, "no copy this build reads: no command offered")
        self.assertIn("Do what the sentence above says", body)
        copy = self.state / sv.BACKUPS / "before-99.0.0"
        copy.mkdir(parents=True)
        (copy / "state.json").write_text(json.dumps({"state": sv.current(), "by": "0.9.0"}))
        with mock.patch.dict(os.environ, {"HOST_CONTAINERNAME": "Aerie-Workshop"}):
            _, _, body = self.ask()
        self.assertIn("put back before-99.0.0", body)
        self.assertIn("docker exec Aerie-Workshop python3 ", body)
        self.assertIn("stateversion.py back", body)
        self.assertIn("the install key stays where it is", body)

    def test_what_the_sentence_holds_is_escaped(self):
        (self.state / "state.json").write_text(json.dumps({"state": sv.current() + 1, "by": "<b>9&9</b>"}))
        _, _, body = self.ask()
        self.assertIn("&lt;b&gt;9&amp;9&lt;/b&gt;", body)
        self.assertNotIn("<b>9", body)

    def test_a_config_that_cannot_be_read_is_said_as_that(self):
        (self.state / "state.json").write_text("{nope")
        code, _, body = self.ask()
        self.assertEqual(code, 503)
        self.assertIn("cannot be read", body)
        with mock.patch.object(sv, "wont_start", side_effect=PermissionError("no")):
            self.assertIn("could not be read (PermissionError: no)", holding.why(self.state))

    def test_it_ends_once_the_build_may_start(self):
        self.assertTrue(holding.why(self.state))
        (self.state / "state.json").write_text(json.dumps({"state": sv.current(), "by": "0.9.0"}))
        self.assertEqual(holding.why(self.state), "")
        with mock.patch.object(holding, "serve", return_value=mock.Mock()), mock.patch.object(holding.time, "sleep") as nap:
            self.assertEqual(holding.main([str(self.state)]), holding.READY)
        nap.assert_not_called()

    def test_a_port_that_cannot_be_taken_is_said_and_the_gates_code_kept(self):
        with mock.patch.object(holding, "serve", side_effect=OSError("in use")):
            self.assertEqual(holding.main([str(self.state)]), 78)


class TheShellSide(unittest.TestCase):
    """holds_refused: the container's entrypoint says so, and a bare-metal
    install never holds the port, since its update tells a build that came
    up by whether anything answers there."""
    def holds(self, **env):
        base = {k: v for k, v in os.environ.items() if k not in ("AERIE_HOLD_REFUSED", "AERIE_INSTALL")}
        body = f'. "{SCRIPTS}/lib/common.sh"\nholds_refused() {{ {self.body()}\n}}\nholds_refused && echo yes || echo no\n'
        r = subprocess.run(["bash", "-c", body], capture_output=True, text=True, timeout=30, check=False, env={**base, **env})
        return r.stdout.strip()

    def body(self):
        """The function's own body, its check for the installed page taken
        out: the tree under test is not at /opt."""
        with open(os.path.join(SCRIPTS, "lib", "common.sh"), encoding="utf-8") as f:
            text = f.read()
        body = text[text.index("holds_refused() {") + len("holds_refused() {"):]
        body = body[:body.index("\n}\n")]
        self.assertIn("[ -f /opt/aerieos/scripts/dashboard/holding.py ]", body)
        return body.replace("[ -f /opt/aerieos/scripts/dashboard/holding.py ]", "true")

    def test_the_container_alone_holds_the_port(self):
        self.assertEqual(self.holds(), "no", "nothing said so")
        self.assertEqual(self.holds(AERIE_HOLD_REFUSED="1"), "yes")
        self.assertEqual(self.holds(AERIE_HOLD_REFUSED="1", AERIE_INSTALL="bare-metal"), "no")

    def test_the_entrypoint_says_so_and_the_bare_metal_boot_does_not(self):
        with open(os.path.join(SCRIPTS, "entrypoint.sh"), encoding="utf-8") as f:
            self.assertIn("export AERIE_HOLD_REFUSED=1", f.read())
        with open(os.path.join(SCRIPTS, "host-boot.sh"), encoding="utf-8") as f:
            self.assertNotIn("AERIE_HOLD_REFUSED", f.read())

    def test_the_gate_and_the_supervisor_both_hold_and_both_still_end_where_nothing_is_held(self):
        for name, ends in (("lib/boot.sh", "nothing was changed"), ("supervisor.sh", "the service stops")):
            with open(os.path.join(SCRIPTS, name), encoding="utf-8") as f:
                text = f.read()
            at = text.index("if holds_refused; then")
            self.assertIn("hold_refused", text[at:at + 400], name)
            self.assertIn(f'die "${{{"state" if name == "lib/boot.sh" else "DASHBOARD_STATE:-/config"}}} is not one this build may start on; {ends}"',
                          text[at:], name)


if __name__ == "__main__":
    unittest.main()
