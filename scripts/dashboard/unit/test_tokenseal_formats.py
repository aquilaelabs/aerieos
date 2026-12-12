"""The two seal formats side by side: a node seals with
X25519 and ChaCha20-Poly1305 and with nothing else, and the controller
opens a node's seal of either kind, one made the way before among them, and
moves the old one to the new at the next terminal its person opens. The
install key's seal is the vetted kind alone: one of the format before is
known by its mark and refused in one sentence."""
import importlib.util
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import agentpkg  # noqa: E402
import signing  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "bb_tokenseal_formats", os.path.join(os.path.dirname(__file__), "..", "..", "agent", "aerieos_agent", "tokenseal.py"))
ts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ts)
KEY = bytes(range(32))


class NodeSeals(unittest.TestCase):
    def test_the_new_seal_opens_with_the_controllers_key_and_nobody_elses(self):
        a = ts.secret(KEY, "n_1", "u_1")
        self.assertEqual(len(a), 32)
        pub = ts.public(a)
        self.assertTrue(ts.is_v2(pub))
        blob = ts.seal(pub, b'{"claudeAiOauth": "x"}', {"agent": "claude"})
        self.assertTrue(blob.startswith(ts.MAGIC))
        head = ts.header(blob)
        self.assertTrue(ts.is_v2(head["R"]))
        self.assertEqual(ts.open_with(ts.key_for(a, head["R"]), blob), b'{"claudeAiOauth": "x"}')
        for other in (ts.secret(KEY, "n_2", "u_1"), ts.secret(b"another install key!", "n_1", "u_1")):
            with self.assertRaises(ts.Refused):
                ts.open_with(ts.key_for(other, head["R"]), blob)
        bad = bytearray(blob); bad[-1] ^= 1
        with self.assertRaises(ts.Refused):
            ts.open_with(ts.key_for(a, head["R"]), bytes(bad))

    def test_a_point_that_gives_no_shared_key_is_refused(self):
        # An all-zero R raised ValueError, which no caller catches.
        a = ts.secret(KEY, "n_1", "u_1")
        with self.assertRaises(ts.Refused):
            ts.key_for(a, "0" * 64)

    def test_the_old_seal_is_opened_and_never_made(self):
        a1 = ts.secret1(KEY, "n_1", "u_1")
        pub1 = ts.public(a1)
        self.assertEqual(len(pub1) > 64, True)
        with self.assertRaises(ts.Refused):
            ts.seal(pub1, b"old", {"agent": "codex"})
        blob = agentpkg.seal_the_way_before(ts, pub1, b"old", {"agent": "codex"})
        self.assertTrue(blob.startswith(ts.MAGIC1))
        R = ts.header(blob)["R"]
        self.assertFalse(ts.is_v2(R))
        self.assertEqual(ts.open_with(ts.key_for(a1, R), blob), b"old")
        with self.assertRaises(ts.Refused):
            ts.key_for(ts.secret(KEY, "n_1", "u_1"), R)

    def test_with_no_library_nothing_is_sealed(self):
        pub = ts.public(ts.secret(KEY, "n_1", "u_1"))
        was = ts.HAVE
        self.addCleanup(setattr, ts, "HAVE", was)
        ts.HAVE = False
        for p in (pub, ts.public(ts.secret1(KEY, "n_1", "u_1"))):
            with self.assertRaises(ts.Refused) as e:
                ts.seal(p, b"secret")
            self.assertEqual(str(e.exception), ts.NO_LIBRARY)
        # Its boot key is the old group's, so a seal held from before still
        # reaches it wrapped.
        e = ts.boot_secret()
        self.assertIsInstance(e, int)
        ts.HAVE = was
        C, blob = ts.wrap(ts.public(e), {"r1": b"k" * 32})
        ts.HAVE = False
        self.assertEqual(ts.unwrap(e, C, blob), {"r1": b"k" * 32})

    def test_a_wrap_of_each_kind(self):
        for e in (ts.boot_secret(), ts.secret1(KEY, "boot", "x")):
            C, blob = ts.wrap(ts.public(e), {"r1": b"k" * 32})
            self.assertEqual(ts.unwrap(e, C, blob), {"r1": b"k" * 32})
            with self.assertRaises(ts.Refused):
                ts.unwrap(ts.boot_secret() if isinstance(e, bytes) else ts.secret1(KEY, "other", "x"), C, blob)


class ControllerSeals(unittest.TestCase):
    def setUp(self):
        self.was = signing.MASTER, signing.PREVIOUS
        signing.MASTER, signing.PREVIOUS = KEY, None
        self.addCleanup(lambda: setattr(signing, "MASTER", self.was[0]) or setattr(signing, "PREVIOUS", self.was[1]))

    def test_new_seals_are_the_vetted_kind_and_one_of_the_format_before_is_refused(self):
        new = signing.seal(b"secret")
        self.assertTrue(new.startswith(signing.MAGIC))
        self.assertEqual(signing.unseal(new), b"secret")
        self.assertTrue(signing.current(new))
        # The format before, by its mark: whatever it holds is not opened.
        old = signing.OLD + b"n" * 16 + b"secret" + b"t" * 32
        with self.assertRaises(signing.Locked) as got:
            signing.unseal(old)
        self.assertEqual(str(got.exception), signing.TOO_OLD)
        self.assertFalse(signing.current(old))
        bad = bytearray(new); bad[-1] ^= 1
        with self.assertRaises(signing.Locked):
            signing.unseal(bytes(bad))

    def test_with_no_vetted_cipher_nothing_is_sealed(self):
        # It fell back to a cipher built here from HMAC, silently.
        from unittest import mock
        with mock.patch.object(signing, "_have_aead", lambda: False):
            with self.assertRaises(signing.NoCipher) as e:
                signing.seal(b"secret")
        self.assertIn("nothing can be sealed", str(e.exception))

    def test_the_format_is_told_by_its_mark(self):
        self.assertTrue((signing.OLD + b"x" * 60).startswith(signing.OLD))
        self.assertFalse(signing.seal(b"y").startswith(signing.OLD))
        self.assertNotEqual(signing.MAGIC, signing.OLD)
        for gone in ("_subkeys", "_stream", "old_format", "MAGIC1"):
            self.assertFalse(hasattr(signing, gone), f"{gone}: the reader built here is gone")


if __name__ == "__main__":
    unittest.main()
