"""A session's hooks speak with the token the session holds now, not the
one it started with: the environment's runs out twelve hours on and cannot
be changed under a running program, the kept copy is renewed by every
answer, and a hook that sent the first was refused as not signed in, so a
session a day old was never told the controller had updated."""
import base64
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import rulehook  # noqa: E402
import scopedir  # noqa: E402


def token(project, ends, tail="uid|sig"):
    body = f"{project}|{int(ends)}|{tail}".encode()
    return "bbs_" + base64.urlsafe_b64encode(body).decode().rstrip("=")


class Now(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        env = {"HOME": self.home, "AERIE_ACCOUNT_UID": "u_1", "AERIE_PROJECT": "app"}
        for k in ("XDG_CACHE_HOME", "AERIE_TOKEN"):
            env.setdefault(k, "")
        p = mock.patch.dict(os.environ, env)
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("XDG_CACHE_HOME", None)

    def keep(self, tok, project="app"):
        f = scopedir.scope_dir(project, "token")
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f, "w") as out:
            out.write(tok + "\n")

    def test_a_session_past_its_first_token_speaks_with_the_kept_one(self):
        old, new = token("app", time.time() - 3600), token("app", time.time() + 3600)
        os.environ["AERIE_TOKEN"] = old
        self.keep(new)
        self.assertEqual(rulehook.session_token(), new)
        sent = {}

        def call(path, body, auth="", timeout=0):
            sent.update(path=path, auth=auth)
            return {"ok": True}
        with mock.patch.dict(sys.modules, {"bbapi": mock.Mock(call=call)}):
            self.assertEqual(rulehook.post_hook({"kind": "seen"}), {"ok": True})
        self.assertEqual(sent, {"path": "/api/v1/hook", "auth": "Bearer " + new})

    def test_the_later_ending_of_the_two_is_the_one_sent(self):
        soon, later = token("app", time.time() + 600), token("app", time.time() + 7200)
        os.environ["AERIE_TOKEN"] = soon
        self.keep(later)
        self.assertEqual(rulehook.session_token(), later, "renewed since: the kept copy")
        os.environ["AERIE_TOKEN"] = later
        self.keep(soon)
        self.assertEqual(rulehook.session_token(), later, "a session just started over an older kept copy: its own")

    def test_a_kept_copy_that_has_run_out_is_never_sent_over_a_good_one(self):
        good, dead = token("app", time.time() + 600), token("app", time.time() - 600)
        os.environ["AERIE_TOKEN"] = good
        self.keep(dead)
        self.assertEqual(rulehook.session_token(), good)

    def test_with_nothing_kept_the_environments_is_sent_as_before(self):
        tok = token("app", time.time() + 600)
        os.environ["AERIE_TOKEN"] = tok
        self.assertEqual(rulehook.session_token(), tok)
        os.environ["AERIE_TOKEN"] = ""
        self.assertEqual(rulehook.session_token(), "")

    def test_the_space_is_the_one_the_token_names(self):
        old, new = token("other", time.time() - 60), token("other", time.time() + 3600)
        os.environ["AERIE_TOKEN"] = old
        self.keep(new, project="other")
        self.keep(token("app", time.time() + 9000))
        self.assertEqual(rulehook.session_token(), new, "a hook may run with AERIE_PROJECT set to another space")

    def test_what_is_not_a_session_token_is_left_alone(self):
        os.environ["AERIE_TOKEN"] = "something-else"
        self.keep("garbage")
        self.assertEqual(rulehook.session_token(), "something-else")


if __name__ == "__main__":
    unittest.main()
