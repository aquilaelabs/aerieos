"""A session's token is its account's for as long as it is renewed, lasts as
long as it was minted for, and stops when the account's password changes or
the account goes: a renewal once came back minted for nobody, renewed a
half-hour token for twelve hours, and no password change reached one."""
import base64
import hashlib
import hmac
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import users  # noqa: E402


class Ends(unittest.TestCase):
    def setUp(self):
        from statefile import write_json
        users.configure(state=tempfile.mkdtemp(), write_json=write_json)
        users.claim("ann", "a-good-password")
        self.uid = users.get("ann")["uid"]

    def later(self, seconds):
        at = time.time() + seconds
        return mock.patch.object(users.time, "time", lambda: at)

    def test_a_renewed_token_keeps_its_seat(self):
        tok = users.mint_session("alpha", uid=self.uid)
        self.assertEqual(users.renewal(tok), "", "not before half its life")
        with self.later(users.SESSION_TTL / 2 + 60):
            new = users.renewal(tok)
            self.assertTrue(new.startswith(users.SESSION_PREFIX))
            me = users.session_principal(new)
            self.assertEqual((me["session"], me["seat"]), ("alpha", self.uid), "the same account, not nobody")
            self.assertEqual(users.account_of(me)["name"], "ann")

    def test_the_prefix_is_the_tokens_version_and_the_space_comes_first(self):
        # What the command on a node reads of a token, which may be an older
        # build's: the prefix, then base64 of fields joined by |, the space
        # first. Fields are added after those, before the signature.
        tok = users.mint_session("alpha", uid=self.uid)
        self.assertEqual(users.SESSION_PREFIX, "bbs_")
        self.assertTrue(tok.startswith("bbs_"))
        raw = tok[len("bbs_"):]
        parts = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode().split("|")
        self.assertEqual((parts[0], parts[2], len(parts)), ("alpha", self.uid, 5))
        self.assertTrue(parts[1].isdigit(), "when it ends, second")
        # The command's own reader takes the space from it the same way.
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
        import bbapi
        import scopedir
        d = tempfile.mkdtemp()
        with mock.patch.object(scopedir, "scope_dir", lambda project: os.path.join(d, project)):
            self.assertEqual(bbapi.keep_token(tok), "")
        self.assertEqual(os.listdir(d), ["alpha"])
        # A token of another version is no token of this one's: refused, never half read.
        self.assertIsNone(users.session_principal("bbs2_" + raw))
        self.assertIsNone(users.session_principal(raw))

    def test_a_short_token_renews_for_its_own_lifetime(self):
        tok = users.mint_session("node:n_1", ttl=1800, uid=self.uid)
        self.assertEqual(users.renewal(tok), "", "a new half-hour token is not yet past its half")
        with self.later(1000):
            new = users.renewal(tok)
            self.assertTrue(new)
            self.assertEqual(users._session_read(new)["ttl"], 1800)
            self.assertLessEqual(users._session_read(new)["exp"] - time.time(), 1800)
        with self.later(1000 + 1900):
            self.assertIsNone(users.session_principal(new), "and it ends half an hour on")

    def test_a_month_from_its_first_token_a_session_is_opened_again(self):
        tok = users.mint_session("alpha", uid=self.uid)
        born = users._session_read(tok)["born"]
        with self.later(users.SESSION_TTL / 2 + 60):
            new = users.renewal(tok)
            self.assertEqual(users._session_read(new)["born"], born, "the first mint is carried, not restarted")
        old = users.mint_session("alpha", uid=self.uid, born=time.time() - users.SESSION_MAX_AGE - 60)
        with self.later(users.SESSION_TTL / 2 + 60):
            self.assertTrue(users.session_principal(old), "it still works to its end")
            self.assertEqual(users.renewal(old), "", "and is renewed no more")

    def test_a_password_change_ends_the_accounts_tokens_and_no_other(self):
        users.add("bea", "another-good-one", "user")
        bea = users.get("bea")["uid"]
        mine, hers, nobodys = (users.mint_session("alpha", uid=self.uid), users.mint_session("alpha", uid=bea),
                               users.mint_session("alpha"))
        self.assertTrue(users.set_password("ann", "a-better-password").get("ok"))
        self.assertIsNone(users.session_principal(mine))
        self.assertEqual(users.renewal(mine), "")
        self.assertEqual(users.session_principal(hers)["seat"], bea)
        self.assertEqual(users.session_principal(nobodys)["seat"], "")
        self.assertEqual(users.session_principal(users.mint_session("alpha", uid=self.uid))["seat"], self.uid, "a new one is good")

    def test_ending_a_session_cuts_the_token_it_held_and_no_other(self):
        users.add("bea", "another-good-one", "user")
        bea = users.get("bea")["uid"]
        mine, other_space, hers = (users.mint_session("alpha", uid=self.uid), users.mint_session("beta", uid=self.uid),
                                   users.mint_session("alpha", uid=bea))
        with self.later(5):
            users.cut_session_tokens([("alpha", self.uid)])
            self.assertIsNone(users.session_principal(mine), "the ended session's token is no token, whoever holds a copy")
            self.assertEqual(users.renewal(mine), "", "and it renews for nobody")
            self.assertEqual(users.session_principal(other_space)["session"], "beta", "their session on another space goes on")
            self.assertEqual(users.session_principal(hers)["seat"], bea, "and another account's on the same space does")
            # The session started next, in the same second, holds.
            new = users.mint_session("alpha", uid=self.uid)
            self.assertEqual(users.session_principal(new)["seat"], self.uid)
        with self.later(users.SESSION_TTL / 2 + 600):
            again = users.renewal(new)
            self.assertEqual(users.session_principal(again)["seat"], self.uid, "and renews as itself")

    def test_a_cut_is_forgotten_once_nothing_from_before_it_could_renew(self):
        users.cut_session_tokens([("alpha", self.uid), ("", self.uid), ("alpha", "")])
        self.assertEqual(list(users.load()["session_cuts"]), [f"{self.uid}|alpha"], "a pair with no space or no account is no pair")
        with self.later(users.SESSION_MAX_AGE + users.SESSION_TTL + 60):
            users.cut_session_tokens([("beta", self.uid)])
            self.assertEqual(list(users.load()["session_cuts"]), [f"{self.uid}|beta"])
        self.assertIsNotNone(users.session_principal(users.mint_session("alpha")), "a token minted for nobody is cut by no account's end")

    def test_an_account_that_is_gone_has_no_tokens(self):
        users.add("bea", "another-good-one", "user")
        tok = users.mint_session("alpha", uid=users.get("bea")["uid"])
        users.remove("bea")
        self.assertIsNone(users.session_principal(tok))
        self.assertEqual(users.renewal(tok), "")

    def test_a_token_from_before_it_carried_its_lifetime_still_reads_and_renews_as_todays(self):
        exp = str(int(time.time()) + 3600)
        body = f"alpha|{exp}|{self.uid}"
        sig = hmac.new(users._session_key(), body.encode(), hashlib.sha256).hexdigest()[:32]
        old = users.SESSION_PREFIX + base64.urlsafe_b64encode(f"{body}|{sig}".encode()).decode().rstrip("=")
        self.assertEqual(users.session_principal(old)["seat"], self.uid)
        new = users.renewal(old)
        self.assertTrue(new, "under half of twelve hours left")
        self.assertEqual(len(base64.urlsafe_b64decode(new[len(users.SESSION_PREFIX):] + "==").decode().split("|")), 5)
        self.assertEqual(users.session_principal(new)["seat"], self.uid)

    def test_a_token_stays_within_what_the_nodes_read(self):
        # bb-session finds a token in text by bbs_ and up to 200 characters.
        tok = users.mint_session("a" * 60, uid=self.uid)
        self.assertLessEqual(len(tok) - len(users.SESSION_PREFIX), 200)
        self.assertEqual(base64.urlsafe_b64decode(tok[len(users.SESSION_PREFIX):] + "==").decode().split("|")[0], "a" * 60,
                         "the space is still its first field, which aerie reads")

    def test_a_changed_token_is_no_token(self):
        tok = users.mint_session("alpha", uid=self.uid)
        raw = base64.urlsafe_b64decode(tok[len(users.SESSION_PREFIX):] + "==").decode()
        for bad in (raw.replace("alpha", "gamma", 1), raw.replace(self.uid, "u_00000000", 1)):
            forged = users.SESSION_PREFIX + base64.urlsafe_b64encode(bad.encode()).decode().rstrip("=")
            self.assertIsNone(users.session_principal(forged))


if __name__ == "__main__":
    unittest.main()
