"""A coding agent's sign-in job that succeeds takes the refused mark off its
node's row for the account (server._signin_done, on nodes.on_done): the
node's heartbeat says the same account as before, which is no news, so
without this the row went on reading the account after every new sign-in."""
import inspect
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import claudegrant  # noqa: E402
import server  # noqa: E402


class SigninDone(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        claudegrant.report(self.home, "n_1", "sam@example.org", "max", program="no", kept_at=1000)
        self.job = {"node": "n_1", "spec": {"uid": "u_0123abcd", "agent": ""}}

    def test_a_sign_in_that_succeeded_lifts_the_mark(self):
        with mock.patch.object(server, "home_for", lambda uid: self.home if uid == "u_0123abcd" else None):
            self.assertIsNone(server._signin_done(self.job, "succeeded"))
        on = claudegrant.on(self.home, "n_1")
        self.assertNotIn("refused", on)
        self.assertEqual(on["email"], "sam@example.org")

    def test_one_that_failed_or_is_another_nodes_leaves_it(self):
        with mock.patch.object(server, "home_for", lambda uid: self.home):
            server._signin_done(self.job, "failed")
            server._signin_done({**self.job, "node": "n_2"}, "succeeded")
            server._signin_done(None, "succeeded")
        self.assertTrue(claudegrant.on(self.home, "n_1")["refused"])

    def test_it_is_the_sign_in_jobs_hook(self):
        self.assertIn("nodes.on_done(agents.LOGIN_JOB, _signin_done)", inspect.getsource(server.wire))


if __name__ == "__main__":
    unittest.main()
