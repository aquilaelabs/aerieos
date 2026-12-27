"""Bundles and seals open forever. Each release keeps a backup, a move
bundle and a sealed value written by its own code (tools/kept-bundles.py,
unit/keptbundles/<release>/), and this build opens every one of them: a
backup is somebody's only copy, and the build that restores it is years
newer than the one that made it. A format is added to what a build reads
and never taken off."""
import base64
import hashlib
import io
import json
import os
import sys
import tarfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import backup   # noqa: E402
import move     # noqa: E402
import signing  # noqa: E402

KEPT = HERE / "keptbundles"
move.open_with = signing.open_with


def body(path, key):
    """{name: sha256} of the files a bundle's body holds, opened under `key`."""
    with open(path, "rb") as f:
        f.readline()
        f.readline()
        src = move._Opener(f, key)
        out = {}
        with tarfile.open(fileobj=io.BytesIO(src.read()), mode="r:gz") as tar:
            for ti in tar:
                if ti.isfile():
                    out[ti.name] = hashlib.sha256(tar.extractfile(ti).read()).hexdigest()
    return out


class EveryReleasesBundles(unittest.TestCase):
    def releases(self):
        return sorted(d for d in KEPT.iterdir() if (d / "said.json").is_file())

    def test_each_release_kept_one_and_the_last_release_is_among_them(self):
        names = [d.name for d in self.releases()]
        self.assertGreaterEqual(len(names), 2, names)
        self.assertIn("0.9.0-dev.6752", names, "written by that release's own code")
        self.assertIn((HERE.parent.parent.parent / "VERSION").read_text().strip(), names, "and by this tree's")

    def test_this_build_opens_every_backup_under_its_password(self):
        for d in self.releases():
            said = json.loads((d / "said.json").read_text())
            m, why = move.read_manifest(d / "backup.bbbackup")
            self.assertTrue(m, f"{d.name}: {why}")
            self.assertEqual((m["kind"], m["format"]), ("backup", said["format"]), d.name)
            kdf, why = backup.kdf_of(m)
            self.assertTrue(kdf, f"{d.name}: {why}")
            key = backup.key_from(said["password"], base64.b64decode(m["salt"]), kdf)
            self.assertTrue(move.hmac.compare_digest(m["mac"], move._manifest_mac(key, m)), f"{d.name}: its details are the ones it was sealed with")
            held = body(d / "backup.bbbackup", key)
            for name, digest in said["files"].items():
                self.assertEqual(held.get(f"state/{name}"), digest, f"{d.name}: {name} ({sorted(held)[:6]})")
            with self.assertRaises(ValueError, msg=d.name):
                body(d / "backup.bbbackup", backup.key_from("another password", base64.b64decode(m["salt"]), kdf))

    def test_this_build_opens_every_move_bundle_under_its_token(self):
        for d in self.releases():
            said = json.loads((d / "said.json").read_text())
            m, why = move.read_manifest(d / "move.bundle")
            self.assertTrue(m, f"{d.name}: {why}")
            self.assertEqual(m["token_hash"], move.token_hash(said["token"]), d.name)
            held = body(d / "move.bundle", move.key_of(said["token"]))
            for name, digest in said["files"].items():
                self.assertEqual(held.get(f"state/{name}"), digest, f"{d.name}: {name}")

    def test_this_build_opens_every_sealed_value_under_its_key(self):
        for d in self.releases():
            said = json.loads((d / "said.json").read_text())
            blob = (d / "sealed.bin").read_bytes()
            self.assertTrue(blob.startswith(said["seal"].encode() + b"\n"), d.name)
            self.assertEqual(signing.open_with(said["key"].encode(), blob), said["plain"].encode(), d.name)
            try:
                other = signing.open_with(b"another key, of the same length as the first one", blob)
            except signing.Locked:
                other = None
            self.assertIsNone(other, f"{d.name}: another key opens nothing")


class WhatABuildReads(unittest.TestCase):
    def test_the_formats_it_reads_include_the_one_it_writes_and_every_one_kept(self):
        self.assertIn(move.FORMAT, move.FORMATS)
        kept = {json.loads((d / "said.json").read_text())["format"] for d in KEPT.iterdir() if (d / "said.json").is_file()}
        self.assertTrue(kept <= set(move.FORMATS), "a format a release wrote is read for good")

    def test_a_manifest_says_how_it_was_sealed_and_another_way_is_refused_in_words(self):
        self.assertEqual(move.sealed_as_refused({"format": 2}), "", "a bundle from before it was said is format 2's own")
        self.assertEqual(move.sealed_as_refused({"sealed_as": dict(move.SEALED_AS)}), "")
        self.assertEqual(move.sealed_as_refused({"sealed_as": {**move.SEALED_AS, "note": "a word this build does not know"}}), "", "more is not another way")
        self.assertIn("cipher: aes-256-gcm", move.sealed_as_refused({"sealed_as": {**move.SEALED_AS, "cipher": "aes-256-gcm"}}))
        self.assertTrue(move.sealed_as_refused({"sealed_as": "BBSEAL9"}))

    def test_a_backup_says_how_its_key_is_made_and_one_that_asks_too_much_is_refused(self):
        self.assertEqual(backup.kdf_of({}), (dict(backup.KDF), ""), "a copy from before it was said is this")
        self.assertEqual(backup.kdf_of({"kdf": {"name": "scrypt", "n": 2 ** 14, "r": 8, "p": 1}})[0]["n"], 2 ** 14, "a copy's own parameters are used")
        for bad in ({"name": "argon2id"}, {"name": "scrypt", "n": 2 ** 30, "r": 8, "p": 1}, {"name": "scrypt", "n": 1000, "r": 8, "p": 1},
                    {"name": "scrypt", "n": 2 ** 15, "r": 8, "p": True}, {"name": "scrypt", "n": 2 ** 19, "r": 8, "p": 1}, {"name": "scrypt", "n": 2 ** 18, "r": 16, "p": 1}, "scrypt"):
            got, why = backup.kdf_of({"kdf": bad})
            self.assertIsNone(got, bad)
            self.assertTrue(why)
        salt = os.urandom(16)
        self.assertEqual(backup.key_from("pw", salt), backup.key_from("pw", salt, dict(backup.KDF)))
        self.assertNotEqual(backup.key_from("pw", salt), backup.key_from("pw", salt, {"name": "scrypt", "n": 2 ** 14, "r": 8, "p": 1}))

    def test_the_seal_before_this_one_is_still_known_by_its_mark(self):
        self.assertEqual((signing.MAGIC, signing.OLD), (b"BBSEAL2\n", b"BBSEAL1\n"))
        with self.assertRaises(signing.Locked):
            signing.unseal(signing.OLD + b"anything")


if __name__ == "__main__":
    unittest.main()
