"""The second factor asked again on the Profile page (to remove a factor, to
make new recovery codes, to add another) counts wrong answers as the sign-in
doors do, and an authenticator secret this start cannot open answers no
without taking the recovery code down with it."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import mfa         # noqa: E402
import profiletab  # noqa: E402

UID = "u_0000000a"


class Fresh(unittest.TestCase):
    def setUp(self):
        mfa._misses.clear()
        self.addCleanup(mfa._misses.clear)
        was = getattr(profiletab, "mfa", None)
        profiletab.mfa = mfa
        self.addCleanup(lambda: setattr(profiletab, "mfa", was))
        self.asked = []
        for name, right in (("totp_check", "123456"), ("recovery_use", "recover-me")):
            held = mock.patch.object(mfa, name, lambda uid, code, right=right: self.asked.append(code) or code == right)
            held.start()
            self.addCleanup(held.stop)
        slept = mock.patch.object(profiletab.time, "sleep", lambda s: None)
        slept.start()
        self.addCleanup(slept.stop)

    def test_wrong_codes_are_counted_and_then_nothing_is_looked_at(self):
        for n in range(mfa.HOLD_AFTER):
            self.assertFalse(profiletab._fresh(UID, {"code": f"{n:06d}"}, ""))
        looked = len(self.asked)
        self.assertTrue(mfa.held(f"acct:{UID}"))
        self.assertFalse(profiletab._fresh(UID, {"code": "123456"}, ""), "held: the right code is not looked at either")
        self.assertEqual(len(self.asked), looked)
        self.assertIn("too many wrong codes", profiletab._fresh_words(UID))

    def test_a_right_answer_clears_the_count_and_an_empty_one_is_not_a_guess(self):
        for n in range(3):
            self.assertFalse(profiletab._fresh(UID, {"code": f"{n:06d}"}, ""))
        self.assertFalse(profiletab._fresh(UID, {}, ""), "nothing offered")
        self.assertEqual(len(mfa._misses.get(f"acct:{UID}", [])), 3)
        self.assertTrue(profiletab._fresh(UID, {"code": "recover-me"}, ""))
        self.assertEqual(mfa._misses.get(f"acct:{UID}", []), [])
        self.assertIn("second factor", profiletab._fresh_words(UID))


class Locked(unittest.TestCase):
    def test_a_secret_that_cannot_be_opened_answers_no(self):
        record = {"totp": {"on": True, "sealed": "AAAA"}}

        def update(uid, put):
            return put(record)

        def locked(_):
            raise RuntimeError("the install key is not loaded")
        with mock.patch.object(mfa, "_update", update), mock.patch.object(mfa, "unseal", locked, create=True):
            self.assertIs(mfa.totp_check(UID, "123456"), False)


if __name__ == "__main__":
    unittest.main()
