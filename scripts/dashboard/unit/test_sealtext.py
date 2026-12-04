"""A sealed value kept as text is written one way (sealtext.py):
sealed:1:KEYID:BASE64, the key's name beside the seal, and the two
spellings the stores had before are read for good."""
import base64
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import sealtext  # noqa: E402

BLOB = b"BBSEAL2\n" + bytes(range(40))


class TheWrapper(unittest.TestCase):
    def setUp(self):
        was = sealtext.key_id
        self.addCleanup(lambda: setattr(sealtext, "key_id", was))
        sealtext.key_id = lambda: "da009e9a"

    def test_it_says_its_version_the_key_and_the_seal(self):
        text = sealtext.wrap(BLOB)
        self.assertEqual(text, "sealed:1:da009e9a:" + base64.b64encode(BLOB).decode())
        self.assertTrue(sealtext.is_sealed(text))
        self.assertEqual((sealtext.unwrap(text), sealtext.key_of(text), sealtext.current(text)), (BLOB, "da009e9a", True))

    def test_the_spellings_from_before_are_read_and_are_not_todays(self):
        for old in ("bbseal:", "sealed:"):
            text = old + base64.b64encode(BLOB).decode()
            self.assertTrue(sealtext.is_sealed(text), old)
            self.assertEqual((sealtext.unwrap(text), sealtext.key_of(text), sealtext.current(text)), (BLOB, "", False), old)

    def test_a_value_under_another_key_is_not_current(self):
        text = sealtext.wrap(BLOB)
        sealtext.key_id = lambda: "0123abcd"
        self.assertFalse(sealtext.current(text))
        self.assertEqual(sealtext.unwrap(text), BLOB, "it still unwraps: the key's name opens and shuts nothing")
        self.assertEqual(sealtext.key_of(sealtext.wrap(BLOB, key="")), "", "an account's own key is named by whoever seals with it, or not at all")
        self.assertEqual(sealtext.key_of(sealtext.wrap(BLOB, key="feed0001")), "feed0001")

    def test_what_is_no_sealed_text_is_none(self):
        for v in ("", None, "a plain value", "sealed", "sealed:1:nothex!:AAAA", "sealed:2:da009e9a:AAAA", "sealed:1:da009e9a:not base64 at all",
                  "bbseal:%%%", 7):
            self.assertIsNone(sealtext.unwrap(v), repr(v))
        self.assertFalse(sealtext.is_sealed("a plain value"))
        self.assertFalse(sealtext.is_sealed(None))

    def test_with_no_key_named_yet_the_wrapper_says_none(self):
        sealtext.key_id = None
        self.assertEqual(sealtext.wrap(BLOB), "sealed:1::" + base64.b64encode(BLOB).decode())
        self.assertEqual(sealtext.unwrap(sealtext.wrap(BLOB)), BLOB)


if __name__ == "__main__":
    unittest.main()
