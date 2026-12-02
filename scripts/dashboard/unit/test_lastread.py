"""lastread keeps what an account was last answered by a slow read: for that
account and that address alone, never an error, never a session's, never
once who may see what has moved, within a budget, and through a restart."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import lastread  # noqa: E402
import statefile  # noqa: E402


class LastRead(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.stamp = ["a"]
        self.conf()
        self.addCleanup(lambda: lastread.configure(state=self.tmp, write_json_fn=None, stamp=None))

    def conf(self):
        lastread.configure(state=self.tmp, write_json_fn=statefile.write_json, stamp=lambda: self.stamp[0])

    def test_an_answer_is_handed_back_to_its_account_at_its_address(self):
        got = {"instances": [{"name": "web"}]}
        self.assertIs(lastread.keep("u1", "/api/docker?node=n1", got), got)
        out, code = lastread.take("u1", "/api/docker?node=n1")
        self.assertEqual((out["j"], code), (got, 200))
        self.assertGreater(out["at"], 1_600_000_000_000)
        self.assertEqual(lastread.take("u1", "/api/docker?node=n2"), ({}, 200))
        self.assertEqual(lastread.take("u2", "/api/docker?node=n1"), ({}, 200))

    def test_nobody_and_a_session_are_kept_nothing(self):
        lastread.keep("", "/api/docker", {"instances": []})
        self.assertEqual(lastread.take("", "/api/docker"), ({}, 200))
        self.assertEqual(lastread._load(), {})

    def test_an_error_and_what_is_not_an_object_are_never_kept(self):
        for bad in ({"error": "the node did not answer", "instances": []}, [1, 2], "text", None):
            lastread.keep("u1", "/api/docker", bad)
        self.assertEqual(lastread.take("u1", "/api/docker"), ({}, 200))

    def test_nothing_is_handed_out_once_who_may_see_what_has_moved(self):
        lastread.keep("u1", "/api/git?project=p&what=all", {"branch": "main"})
        self.stamp[0] = "b"
        self.assertEqual(lastread.take("u1", "/api/git?project=p&what=all"), ({}, 200))
        self.stamp[0] = "a"
        self.assertEqual(lastread.take("u1", "/api/git?project=p&what=all"), ({}, 200), "and it is gone, not waiting")

    def test_an_answer_over_the_size_is_not_kept_and_the_oldest_go_first(self):
        lastread.keep("u1", "/api/big", {"x": "y" * (lastread.MAX_ONE + 1)})
        self.assertEqual(lastread.take("u1", "/api/big"), ({}, 200))
        for i in range(lastread.MAX_ALL + 5):
            lastread.keep("u1", f"/api/version?project=p{i}", {"n": i})
            lastread._load()[f"u1\n/api/version?project=p{i}"]["at"] = i
        self.assertEqual(len(lastread._load()), lastread.MAX_ALL)
        self.assertEqual(lastread.take("u1", "/api/version?project=p0"), ({}, 200))
        self.assertEqual(lastread.take("u1", f"/api/version?project=p{lastread.MAX_ALL + 4}")[0]["j"], {"n": lastread.MAX_ALL + 4})

    def test_what_was_kept_is_read_back_after_a_restart(self):
        lastread.keep("u1", "/api/version?project=p", {"target": "1.2.3"})
        self.assertEqual(json.loads((self.tmp / "lastread.json").read_text())["u1\n/api/version?project=p"]["j"], {"target": "1.2.3"})
        self.conf()
        self.assertEqual(lastread.take("u1", "/api/version?project=p")[0]["j"], {"target": "1.2.3"})

    def test_a_store_that_is_not_what_it_wrote_reads_as_empty(self):
        for text in ("{not json", "[1]", '{"u1\\n/api/x": 7}', '{"u1\\n/api/x": {"j": [1]}}'):
            (self.tmp / "lastread.json").write_text(text)
            self.conf()
            self.assertEqual(lastread.take("u1", "/api/x"), ({}, 200), text)


class TheStampOfWhoMaySeeWhat(unittest.TestCase):
    """users.grants_stamp is what server.py stamps a kept answer with: it
    moves with an account's rights and never with a sign-in, which writes
    the same store."""

    def setUp(self):
        import users
        self.users = users
        self.rows = {"ann": {"uid": "u_1", "role": "owner", "roles": [], "projects": [], "seen": 0},
                     "bo": {"uid": "u_2", "role": "user", "roles": ["builder"], "projects": ["alpha"], "seen": 0}}
        patch = mock.patch.object(users, "load", lambda: {"users": self.rows})
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_sign_in_does_not_move_it(self):
        before = self.users.grants_stamp()
        self.rows["bo"]["seen"] = 1_800_000_000
        self.rows["bo"]["prefs"] = {"theme": "moss"}
        self.assertEqual(self.users.grants_stamp(), before)

    def test_a_role_a_space_or_an_account_does(self):
        seen = {self.users.grants_stamp()}
        self.rows["bo"]["role"] = "admin"
        seen.add(self.users.grants_stamp())
        self.rows["bo"]["projects"] = ["alpha", "beta"]
        seen.add(self.users.grants_stamp())
        self.rows["bo"]["roles"] = []
        seen.add(self.users.grants_stamp())
        self.rows["cy"] = {"uid": "u_3", "role": "user", "roles": [], "projects": []}
        seen.add(self.users.grants_stamp())
        del self.rows["ann"]
        seen.add(self.users.grants_stamp())
        self.assertEqual(len(seen), 6)


if __name__ == "__main__":
    unittest.main()
