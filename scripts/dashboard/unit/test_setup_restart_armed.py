"""A first-run move or restore sets its restart off before it writes its
answer: the state is swapped by then and nothing writes until the restart,
so a browser that left during a long restore does not leave the controller
serving the state it replaced."""
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import server  # noqa: E402


class Gone(io.BytesIO):
    def write(self, b):
        raise BrokenPipeError("the browser left")


class Asker:
    def __init__(self):
        self.wfile, self.rfile, self.headers = Gone(), io.BytesIO(b"form"), {"Content-Type": "multipart/form-data"}
        self._landed = False
        self.pages = []

    def send_response(self, code):
        pass

    def send_header(self, k, v):
        pass

    def end_headers(self):
        pass

    def _setup_shut(self):
        return ""

    def _receive_move(self, where, work_root=None):
        return {"from": "old", "counts": {}, "nodes": []}, ""

    def _restore_page(self, error=""):
        self.pages.append(error)

    def _move_page(self, error=""):
        self.pages.append(error)

    def _login_page(self, error="", setup=False):
        self.pages.append(error)


class Armed(unittest.TestCase):
    def run_it(self, fn, *args):
        a, timers = Asker(), []

        class Timer:
            def __init__(self, seconds, what):
                self.seconds = seconds

            def start(self):
                timers.append(self.seconds)
        with mock.patch.object(server.threading, "Timer", Timer), \
                mock.patch.object(server, "STATE", tempfile.mkdtemp()), \
                mock.patch.object(server.users, "unreadable", lambda: False), \
                mock.patch.object(server.users, "all_users", lambda: []), \
                mock.patch.object(server.nodes, "on_stick", lambda: False), \
                mock.patch.object(server.move, "drop_setup_token", lambda: None), \
                mock.patch.object(server.move, "split_form", lambda *x: ({"password": "p", "found": "/pool/copy"}, False)), \
                mock.patch.object(server.backup, "found", lambda mounts: [{"path": "/pool/copy"}]), \
                mock.patch.object(server, "_own_pool_mounts", lambda: []), \
                mock.patch.object(server.backup, "restore", lambda src, password: {"counts": {}}), \
                mock.patch.object(server.featuresoff, "banner_html", lambda: ""), \
                mock.patch("builtins.print"):
            with self.assertRaises(BrokenPipeError):
                fn(a, *args)
        return a, timers

    def test_a_first_run_move_whose_browser_left_still_restarts(self):
        a, timers = self.run_it(server.Handler._setup_move_post)
        self.assertEqual(a.pages, [])
        self.assertEqual(timers, [1.5])

    def test_a_first_run_restore_whose_browser_left_still_restarts(self):
        a, timers = self.run_it(server.Handler._setup_restore_held, 4)
        self.assertEqual(a.pages, [])
        self.assertEqual(timers, [1.5])
        self.assertTrue(a._landed, "the landing lock is kept through the restart")

    def test_a_restore_that_did_not_land_arms_nothing(self):
        a, timers = Asker(), []
        with mock.patch.object(server.threading, "Timer", lambda *x: timers.append(x)), \
                mock.patch.object(server, "STATE", tempfile.mkdtemp()), \
                mock.patch.object(server.move, "split_form", lambda *x: ({"password": "p", "found": "/pool/copy"}, False)), \
                mock.patch.object(server.backup, "found", lambda mounts: [{"path": "/pool/copy"}]), \
                mock.patch.object(server, "_own_pool_mounts", lambda: []), \
                mock.patch.object(server.backup, "restore", lambda src, password: {"error": "the password is wrong"}):
            server.Handler._setup_restore_held(a, 4)
        self.assertEqual((a.pages, timers, a._landed), (["the password is wrong"], [], False))


if __name__ == "__main__":
    unittest.main()
