"""The Windows companion kept current by its controller: a
newer copy fetched only when the controller holds one, kept only when it
matches the controller's sha256, and swapped in at the next start; a
checkout never replaced."""
import contextlib
import hashlib
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "apps", "windows"))
from bbcompanion import update  # noqa: E402


class Ctl:
    """The door's connection: what it holds, and the file it serves."""

    def __init__(self, version, body, sha=None, name=""):
        self.version, self.body, self.name = version, body, name or f"aerieos-companion-{version}.pyz"
        self.sha = sha or hashlib.sha256(body).hexdigest()
        self.fetched = []

    def call(self, verb, body=None, **_):
        return 200, {"apps": [{"name": "companion", "version": self.version,
                               "files": [{"file": self.name, "sha256": self.sha}]}]}

    def fetch(self, path, dest, **_):
        self.fetched.append(path)
        with open(dest, "wb") as f:
            f.write(self.body)
        return 200, ""


class Update(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.me = os.path.join(self.dir, "aerieos-companion.pyz")
        with open(self.me, "wb") as f:
            f.write(b"old")
        self.patches = [mock.patch.object(update, "running_as", lambda: ("pyz", self.me)),
                        mock.patch.object(update, "version", lambda: "1.0.0")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_an_update_is_held_to_the_releases_signed_list(self):
        # The controller's sha256 alone was the check; the list's
        # signature is checked here, with keys this copy carries.
        import base64
        import shutil
        import subprocess
        import tempfile
        from unittest import mock
        from bbcompanion import update
        if not shutil.which("ssh-keygen"):
            self.skipTest("no ssh-keygen here")
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        key = os.path.join(d, "k")
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", key], check=True)
        sha = "ab" * 32
        sums = f"{sha}  aerieos-companion-0.9.1-dev.5.exe\n"
        with open(os.path.join(d, "SHA256SUMS"), "w") as f:
            f.write(sums)
        subprocess.run(["ssh-keygen", "-Y", "sign", "-q", "-f", key, "-n", "aerieos-dev", os.path.join(d, "SHA256SUMS")], check=True)
        with open(os.path.join(d, "SHA256SUMS.sig"), "rb") as f:
            proof = {"sums": sums, "sig": base64.b64encode(f.read()).decode()}
        pub = open(key + ".pub").read().split()
        line = f'aerieos-dev namespaces="aerieos-dev" {pub[0]} {pub[1]}'
        with mock.patch.object(update, "signers", lambda: [line]):
            self.assertEqual(update.proven(proof, "aerieos-companion-0.9.1-dev.5.exe", sha), "")
            self.assertIn("not in the release's signed list", update.proven(proof, "aerieos-companion-0.9.1-dev.5.exe", "cd" * 32))
            self.assertIn("no signed list", update.proven(None, "x", sha))
        other = f'aerieos-dev namespaces="aerieos-dev" {pub[0]} AAAAC3NzaC1lZDI1NTE5AAAAIOPvfyW1PRPVrLqx4qcUHkV6vEGtM2WwOHrL7uAkNNt7'
        with mock.patch.object(update, "signers", lambda: [other]):
            self.assertIn("signed by no key this copy carries", update.proven(proof, "aerieos-companion-0.9.1-dev.5.exe", sha))
        with mock.patch.object(update, "signers", lambda: []):
            self.assertIn("carries no release signer", update.proven(proof, "aerieos-companion-0.9.1-dev.5.exe", sha))

    def test_a_later_dev_build_is_newer(self):
        # -dev.N was ignored, so a dev companion never moved on.
        from bbcompanion import update
        self.assertTrue(update.newer("0.9.0-dev.6312", "0.9.0-dev.6168"))
        self.assertTrue(update.newer("0.9.0", "0.9.0-dev.6312"), "the release above its dev builds")
        self.assertFalse(update.newer("0.9.0-dev.6168", "0.9.0-dev.6312"))
        self.assertFalse(update.newer("0.9.0-dev.9999", "0.9.0"))

    def test_versions_compare_as_numbers(self):
        self.assertTrue(update.newer("1.10.0", "1.9.3"))
        self.assertFalse(update.newer("1.0.0", "1.0.0"))
        self.assertTrue(update.newer("v2.0.0", "1.99.99"))

    def test_nothing_is_fetched_when_this_copy_is_current(self):
        ctl = Ctl("1.0.0", b"same")
        self.assertEqual(update.check(ctl), {"current": "1.0.0"})
        self.assertEqual(ctl.fetched, [])

    def test_a_newer_copy_is_fetched_beside_this_one(self):
        # Its signed list holds it (the check of that is the test above).
        with mock.patch.object(update, "proven", lambda proof, name, sha: ""):
            got = update.check(Ctl("1.1.0", b"new"))
        self.assertEqual(got, {"pending": "1.1.0"})
        with open(self.me + ".new", "rb") as f:
            self.assertEqual(f.read(), b"new")

    def test_one_that_does_not_match_its_sha256_is_not_kept(self):
        got = update.check(Ctl("1.1.0", b"new", sha="0" * 64))
        self.assertIn("did not match", got["said"])
        self.assertFalse(os.path.exists(self.me + ".new"))

    def test_one_no_signed_list_holds_is_not_kept(self):
        got = update.check(Ctl("1.1.0", b"new"))
        self.assertIn("no signed list", got["said"])
        self.assertFalse(os.path.exists(self.me + ".new"))

    def test_the_next_start_swaps_it_in_and_starts_from_it(self):
        with mock.patch.object(update, "proven", lambda proof, name, sha: ""):
            update.check(Ctl("1.1.0", b"new"))
        with mock.patch.object(update.subprocess, "Popen") as popen, self.assertRaises(SystemExit):
            update.apply_pending([])
        with open(self.me, "rb") as f:
            self.assertEqual(f.read(), b"new")
        self.assertEqual(popen.call_args[0][0][-1], self.me)
        self.assertTrue(os.path.exists(self.me + ".old"))

    def test_the_version_is_the_signed_files_own_not_the_controllers_word(self):
        # An older release's file, whose signed list is genuine, under a number the controller made up.
        with mock.patch.object(update, "proven", lambda proof, name, sha: ""):
            for name in ("aerieos-companion-0.9.0.pyz", "aerieos-companion-1.0.0.pyz", "anything-else-99.0.0.pyz",
                         "aerieos-companion-99.0.0.pyz.pyz", "../aerieos-companion-99.0.0.pyz"):
                ctl = Ctl("99.0.0", b"old", name=name)
                got = update.check(ctl)
                self.assertIn("not fetched", got.get("said", ""), name)
                self.assertEqual(ctl.fetched, [], name)
                self.assertFalse(os.path.exists(self.me + ".new"))
            got = update.check(Ctl("99.0.0", b"new", name="aerieos-companion-1.0.1-dev.7.pyz"))
        self.assertEqual(got, {"pending": "1.0.1-dev.7"}, "and what is pending is the file's version")

    def test_a_stable_releases_list_is_held_to_the_release_keys_namespace(self):
        import base64
        import shutil
        import subprocess
        if not shutil.which("ssh-keygen"):
            self.skipTest("no ssh-keygen here")
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        key = os.path.join(d, "k")
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", key], check=True)
        with open(key + ".pub") as f:
            pub = f.read().split()
        lines = [f'aerieos-dev namespaces="aerieos-dev" {pub[0]} {pub[1]}',
                 f'aerieos-release namespaces="aerieos-release" {pub[0]} {pub[1]}']
        sha = "ab" * 32

        def proof(ns, name):
            sums = f"{sha}  {name}\n"
            with open(os.path.join(d, "SHA256SUMS"), "w") as f:
                f.write(sums)
            with contextlib.suppress(OSError):
                os.remove(os.path.join(d, "SHA256SUMS.sig"))
            subprocess.run(["ssh-keygen", "-Y", "sign", "-q", "-f", key, "-n", ns, os.path.join(d, "SHA256SUMS")], check=True)
            with open(os.path.join(d, "SHA256SUMS.sig"), "rb") as f:
                return {"sums": sums, "sig": base64.b64encode(f.read()).decode()}
        with mock.patch.object(update, "signers", lambda: lines):
            stable, dev = "aerieos-companion-1.2.0.exe", "aerieos-companion-1.2.0-dev.4.exe"
            self.assertIn("the key dev builds are signed with", update.proven(proof("aerieos-dev", stable), stable, sha))
            self.assertEqual(update.proven(proof("aerieos-release", stable), stable, sha), "")
            self.assertEqual(update.proven(proof("aerieos-dev", dev), dev, sha), "")
            self.assertEqual(update.proven(proof("aerieos-release", dev), dev, sha), "")

    def test_a_signed_copy_takes_only_its_own_signers_update(self):
        who = {"me": "CN=aquilaeLabs LLC", "new": "CN=aquilaeLabs LLC"}
        trusted = {"me": True, "new": True}
        with mock.patch.object(update, "signed", lambda p: trusted[p]), \
                mock.patch.object(update, "signer", lambda p: who[p]):
            self.assertTrue(update.same_signer("me", "new"))
            who["new"] = "CN=Somebody Else"
            self.assertFalse(update.same_signer("me", "new"), "any signer Windows trusts was taken")
            who["new"], trusted["new"] = who["me"], False
            self.assertFalse(update.same_signer("me", "new"))
            trusted["new"], who["me"], who["new"] = True, "", ""
            self.assertFalse(update.same_signer("me", "new"), "a signer that cannot be read is no match")
            trusted["me"] = None
            self.assertTrue(update.same_signer("me", "new"), "a copy with no signature asks for none")
        with mock.patch.object(update, "proven", lambda proof, name, sha: ""), \
                mock.patch.object(update, "same_signer", lambda me, new: False):
            got = update.check(Ctl("1.1.0", b"new"))
        self.assertIn("not signed by the signer of this copy", got["said"])
        self.assertFalse(os.path.exists(self.me + ".new"))

    def test_a_checkout_is_never_replaced(self):
        with mock.patch.object(update, "running_as", lambda: ("", "")):
            got = update.check(Ctl("1.1.0", b"new"))
        self.assertIn("checkout", got["said"])


class Handshake(unittest.TestCase):
    """The app says which door and release it is on every call,
    and says plainly when its controller's door is older than it needs."""

    def test_every_call_says_the_door_and_the_release(self):
        with mock.patch.object(update, "version", lambda: "1.2.3"):
            self.assertEqual(update.headers(), {"X-BB-Door": str(update.DOOR), "X-BB-App": "companion/1.2.3"})

    def test_a_controller_that_says_no_door_speaks_the_first(self):
        self.assertEqual(update.controller_too_old({"projects": []}), "")
        self.assertEqual(update.controller_too_old({"door": update.NEEDS_DOOR}), "")

    def test_a_controller_older_than_this_app_is_said_plainly(self):
        with mock.patch.object(update, "NEEDS_DOOR", 3):
            said = update.controller_too_old({"door": 2})
            self.assertIn("speaks door 2", said)
            self.assertIn("update AerieOS on the controller", said)
            self.assertIn("speaks door 1", update.controller_too_old({}))
        self.assertIn("speaks door 0", update.controller_too_old({"door": 0}))

    def test_the_sync_is_told_nothing_while_the_controller_is_too_old(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "agent"))
        from bbcompanion import core

        door = core.DeviceDoor("http://127.0.0.1:9", "bbd_x", picked={"alpha": "/tmp/alpha"})
        self.assertEqual(door.ctl.headers["X-BB-App"].split("/")[0], "companion")
        answer = {"door": 1, "projects": [{"project": "alpha", "access": "rw", "rev": 4}]}
        with mock.patch.object(door.ctl, "call", lambda *a, **k: (200, answer)), \
                mock.patch.object(update, "NEEDS_DOOR", 2):
            st, r = door.call("sync", {"action": "projects"})
        self.assertEqual(st, 409)
        self.assertIn("needs 2 or newer", door.error)
        with mock.patch.object(door.ctl, "call", lambda *a, **k: (200, answer)):
            st, r = door.call("sync", {"action": "projects"})
        self.assertEqual((st, r["projects"], door.error), (200, {"alpha": 4}, ""))


if __name__ == "__main__":
    unittest.main()


class SignIn(unittest.TestCase):
    """https:// to a controller that serves plain HTTP is said as that, not as OpenSSL's words."""

    def said(self, url, error):
        from bbcompanion import core

        class Plain:
            def __init__(self, *a, **k):
                self.headers = {}

            def call(self, verb, body=None, **_):
                return 0, {"error": error}
        with mock.patch.object(core._controller, "Controller", Plain), \
                mock.patch.object(core, "learn_pin", lambda url: "ca" if url.startswith("https") else ""):
            return core.sign_in(url, "me", "pw", "pc")["error"]

    def test_a_tls_hello_to_plain_http_says_use_http(self):
        for e in ("SSLError: [SSL: WRONG_VERSION_NUMBER] wrong version number (_ssl.c:1010)",
                  "SSLError: [SSL: RECORD_LAYER_FAILURE] record layer failure (_ssl.c:1081)"):
            self.assertIn("use http://", self.said("https://ctl:7680", e))
        self.assertIn("RECORD_LAYER", self.said("http://ctl:7680", "SSLError: [SSL: RECORD_LAYER_FAILURE] x"))
        self.assertEqual(self.said("https://ctl", "wrong username or password"), "wrong username or password")

    def test_a_hello_refused_while_the_pin_is_learned_says_the_same(self):
        import ssl
        from bbcompanion import core
        with mock.patch.object(core, "learn_pin", side_effect=ssl.SSLError("[SSL: WRONG_VERSION_NUMBER] wrong version number")):
            self.assertIn("use http://", core.sign_in("https://ctl:7680", "me", "pw", "pc")["error"])
