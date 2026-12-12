"""A test catalog's key: for proving a catalog branch on a dev instance
before the maintainers sign it for everyone. An index signed with it is
read beside one signed with theirs, marked as a test catalog and said so;
and it is a build from a branch's alone: a release's build holds no test
key whatever its settings say, refuses the setting, and reads no index one
was taken under."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import catalogindex  # noqa: E402
import server  # noqa: E402
import settings  # noqa: E402
import workspace  # noqa: E402

try:
    from cryptography.hazmat.primitives.asymmetric import ed25519
    from cryptography.hazmat.primitives import serialization
except ImportError:                                                  # pragma: no cover
    ed25519 = None

BASE = "https://catalog.example.org/branch/"
INDEX = json.dumps({"version": 1, "generated": "2026-12-03T05:00:00Z", "formats": {}, "packs": []}).encode()


@unittest.skipUnless(ed25519, "needs the cryptography library")
class TestKey(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        was = {k: getattr(catalogindex, k) for k in ("STATE", "write_json", "test_keys", "mirror_index", "floor")}
        self.addCleanup(lambda: [setattr(catalogindex, k, v) for k, v in was.items()])
        # What is tested is the key, not the shipped floor, which moves at
        # every release past the fixture's own stamp.
        catalogindex.floor = lambda: (None, "")
        self.addCleanup(lambda: catalogindex._cache.update(at=0.0, index=None, error=""))
        catalogindex.configure(state=self.d, write_json=None)
        catalogindex.mirror_index = None
        catalogindex._cache.update(at=0.0, index=None, error="")
        self.key = ed25519.Ed25519PrivateKey.generate()
        self.pub = self.key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        self.sig = f"{catalogindex.product.ORIGIN}-catalog-ed25519-signature " + self.key.sign(INDEX).hex() + "\n"
        self.held = []
        catalogindex.test_keys = lambda: list(self.held)

    def served(self, url):
        return INDEX if url.endswith("index.json") else self.sig.encode() if url.endswith("index.sig") else b""

    def test_an_index_under_the_test_key_is_read_only_while_the_build_holds_it_and_says_what_it_is(self):
        got = catalogindex.fetch(BASE, opener=self.served)
        self.assertIn("signature does not match", got.get("error", ""), "no test key held: another key's index is refused")
        self.assertIsNone(catalogindex.said(BASE))
        self.held = [self.pub]
        got = catalogindex.fetch(BASE, opener=self.served)
        self.assertEqual(got.get("error", ""), "")
        self.assertTrue(got["index"]["test"])
        self.assertTrue(catalogindex.said(BASE)["test"], "said as a test catalog where the catalog's state is said")
        lines = [x["text"] for x in catalogindex.doctor_lines(BASE)]
        self.assertTrue(any("test catalog" in x and "not the maintainers'" in x for x in lines), lines)
        # The key let go of: what was taken under it is no index of this install's any more.
        self.held = []
        self.assertIsNone(catalogindex.known(BASE))
        self.assertIsNone(catalogindex._kept(BASE))
        self.assertIsNone(catalogindex.said(BASE))
        self.assertFalse(any("test catalog" in x["text"] for x in catalogindex.doctor_lines(BASE)))

    def test_a_key_that_is_no_key_is_none(self):
        for bad in ([b"short"], ["a" * 64], [None]):
            self.held = bad
            self.assertEqual(catalogindex._test_keys(), [])
        catalogindex.test_keys = lambda: 1 / 0
        self.assertEqual(catalogindex._test_keys(), [])


class OnlyABranchBuild(unittest.TestCase):
    HEX = "ab" * 32

    def given(self, signed, dev=True, key=None):
        vals = {"offer_unvetted": dev, "catalog_test_key": self.HEX if key is None else key}
        with mock.patch.object(workspace, "release_signed", lambda: signed), mock.patch.object(server.settings, "get", lambda k: vals.get(k)):
            return server.catalog_test_keys()

    def test_a_release_s_build_holds_none_whatever_its_settings_say(self):
        self.assertEqual(self.given(signed=False), [bytes.fromhex(self.HEX)])
        self.assertEqual(self.given(signed=True), [], "a release's build")
        self.assertEqual(self.given(signed=False, dev=False), [], "dev features off")
        self.assertEqual(self.given(signed=False, key="nothex"), [])
        self.assertEqual(self.given(signed=False, key=""), [])

    def test_the_setting_is_refused_by_a_released_build_and_outside_debug_mode(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        was = {k: getattr(settings, k) for k in ("FILE", "write_json", "released")}
        self.addCleanup(lambda: [setattr(settings, k, v) for k, v in was.items()])

        def write(path, doc):
            with open(path, "w", encoding="utf-8") as f:
                json.dump(doc, f)
        settings.configure(write_json=write, state=d)
        with mock.patch.dict(os.environ, {"DEBUG_MODE": "1"}):
            settings.released = lambda: True
            self.assertIn("never taken by a released build", settings.set_many({"catalog_test_key": self.HEX}).get("error", ""))
            settings.released = lambda: False
            self.assertIn("64 characters", settings.set_many({"catalog_test_key": "xyz"}).get("error", ""))
            self.assertNotIn("error", settings.set_many({"catalog_test_key": self.HEX.upper()}))
            self.assertEqual(settings.get("catalog_test_key"), self.HEX)
        with mock.patch.dict(os.environ, {"DEBUG_MODE": ""}):
            self.assertIn("only on a controller in debug mode", settings.set_many({"catalog_test_key": self.HEX}).get("error", ""))
            # ...and a start without debug mode puts it back to none.
            self.assertTrue(settings.reset_debug())
            self.assertEqual(settings.get("catalog_test_key"), "")


if __name__ == "__main__":
    unittest.main()
