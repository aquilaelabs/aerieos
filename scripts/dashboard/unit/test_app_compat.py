"""The released apps' windows: the device door (devices.py) and
the Files API (files.py) each refuse an app from before their window, by the
name it said, and let through one that said nothing, which speaks the first."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import devices  # noqa: E402
import files  # noqa: E402


class Windows(unittest.TestCase):
    def test_an_app_that_says_nothing_speaks_the_first(self):
        self.assertEqual(devices.door_refused(None), "")
        self.assertEqual(files.api_refused(None), "")

    def test_one_inside_the_window_is_let_through(self):
        self.assertEqual(devices.door_refused(str(devices.DOOR), "companion/1.0.0"), "")
        self.assertEqual(files.api_refused(str(files.API), "vscode/1.0.0"), "")

    def test_one_before_the_window_is_refused_by_name_with_the_way_to_update(self):
        with mock.patch.object(devices, "DOOR_MIN", 3):
            why = devices.door_refused("2", "companion/0.9.0")
        self.assertIn("companion/0.9.0 speaks the controller's door 2", why)
        self.assertIn("needs 3 or newer", why)
        with mock.patch.object(files, "API_MIN", 2):
            why = files.api_refused("1", "")
        self.assertIn("this extension speaks the Files API 1", why)
        self.assertIn("update the extension", why)

    def test_a_garbled_version_is_refused(self):
        self.assertTrue(devices.door_refused("two"))
        self.assertTrue(files.api_refused("x"))

    def test_the_window_is_never_inverted(self):
        self.assertLessEqual(devices.DOOR_MIN, devices.DOOR)
        self.assertLessEqual(files.API_MIN, files.API)


class TheSessionsCommand(unittest.TestCase):
    """The aerie a session runs says which session API it speaks, and the
    controller refuses one from before its window in a sentence."""

    def test_its_number_is_the_controllers_and_one_before_the_window_is_refused(self):
        import server
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
        import bbapi
        self.assertEqual(bbapi.CLI_API, server.SESSION_API, "the command in this tree speaks what this controller does")
        root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
        with open(os.path.join(root, "nodes", "bb-session"), encoding="utf-8") as f:
            helper = f.read()
        self.assertIn(f"\nCLI_API = {bbapi.CLI_API}\n", helper, "the node's session helper says the same number")
        # Every request that carries a session's token says the number: the
        # shared client's, and the two that reach the controller without it.
        for rel, n in (("scripts/lib/bbapi.py", 1), ("scripts/lib/transcripts-verbs.py", 1), ("nodes/bb-session", 1)):
            with open(os.path.join(root, rel), encoding="utf-8") as f:
                self.assertEqual(f.read().count('"X-Session-Api": str('), n, rel)
        self.assertLessEqual(server.SESSION_API_MIN, server.SESSION_API)
        self.assertEqual(server.session_api_refused(None), "", "one from before it said any speaks the first")
        self.assertEqual(server.session_api_refused(str(server.SESSION_API)), "")
        with mock.patch.object(server, "SESSION_API_MIN", 3), mock.patch.object(server, "SESSION_API", 4):
            why = server.session_api_refused("2")
            self.assertTrue(why.startswith("this aerie command speaks the session API 2 and the controller needs 3 or newer"), why)
            self.assertEqual(why.count(". "), 0, "one sentence")
            self.assertEqual(server.session_api_refused("3"), "")
            self.assertTrue(server.session_api_refused(None), "none said is 1")
            self.assertTrue(server.session_api_refused("soon"))


class ThePhoneApp(unittest.TestCase):
    """The Android app says the API it speaks in its User-Agent, and one from
    before the controller's window is refused in a sentence."""

    def test_one_before_the_window_is_refused_and_nothing_else_is(self):
        import server
        self.assertLessEqual(server.APP_API_MIN, server.APP_API)
        self.assertEqual(server.app_api_refused(f"AerieOS-app/0.9.0 api/{server.APP_API}"), "")
        self.assertEqual(server.app_api_refused(f"AerieOS-app/0.9.0 api/{server.APP_API_MIN}"), "")
        why = server.app_api_refused(f"AerieOS-app/0.9.0 api/{server.APP_API_MIN - 1}")
        self.assertEqual(why, f"this AerieOS app speaks API {server.APP_API_MIN - 1} and the controller needs {server.APP_API_MIN} or newer: "
                              "update the app from its card on the controller's Library")
        for other in (None, "", "Mozilla/5.0 (Android 14) Firefox/130.0", "aerieos", "AerieOS-app/0.9.0", "curl/8.5.0 api/1"):
            self.assertEqual(server.app_api_refused(other), "", other)

    def test_the_floor_is_what_the_oldest_supported_releases_app_speaks(self):
        """The app a person still has from the oldest release an install
        updates from keeps working against this controller."""
        import subprocess
        import re
        import server
        import stateversion
        root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
        tag = "v" + stateversion.SUPPORTED_RELEASE
        got = subprocess.run(["git", "-C", root, "show", f"{tag}:apps/android/app/build.gradle.kts"], capture_output=True, text=True, check=False)
        if got.returncode != 0:
            self.skipTest(f"this checkout does not hold {tag}")
        spoke = int(re.search(r'"TARGET_API", "(\d+)"', got.stdout).group(1))
        self.assertLessEqual(server.APP_API_MIN, spoke, f"the app of {tag} speaks {spoke}")


if __name__ == "__main__":
    unittest.main()
