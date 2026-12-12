"""No store is written over when it could not be read. statefile.write_json
refuses to replace a file that is there and is not JSON (Unreadable), keeps
a copy beside it, and says which file; a missing or empty file is written,
one of the kept answers (a cache) is replaced whatever it holds, and a
caller that is mending the file says so. And where a store's empty view
does harm by itself, that harm is held while the file cannot be read: every
account is taken to have a second factor, the own machine's agent is told
nothing about its mounts, and no build is pruned."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import artifacts  # noqa: E402
import extmounts  # noqa: E402
import mfa  # noqa: E402
import statefile  # noqa: E402


class Guard(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(statefile.end_request)

    def write(self, path, obj, **kw):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            try:
                statefile.write_json(path, obj, **kw)
            finally:
                self.said = err.getvalue()

    def test_a_file_that_cannot_be_read_is_never_written_over(self):
        f = self.tmp / "project-owners.json"
        f.write_text('{"projects": {"alpha": "u_1"}, "cut short')
        with self.assertRaises(statefile.Unreadable) as cm:
            self.write(f, {"projects": {}})
        self.assertEqual(str(cm.exception), "project-owners.json cannot be read, so nothing is saved over it: mend the file, or put back a copy of it from a backup")
        self.assertIsInstance(cm.exception, OSError)
        self.assertEqual(f.read_text(), '{"projects": {"alpha": "u_1"}, "cut short', "as it was")
        kept = [p.name for p in self.tmp.iterdir() if ".unreadable-" in p.name]
        self.assertEqual(len(kept), 1, "a copy is kept beside it")
        self.assertIn("a copy is kept as", self.said)
        with self.assertRaises(statefile.Unreadable):
            self.write(f, {"projects": {}})
        self.assertEqual(len([p for p in self.tmp.iterdir() if ".unreadable-" in p.name]), 1, "once for the same file")
        self.assertEqual([p.name for p in self.tmp.iterdir() if p.name.endswith(".tmp")], [], "and no temporary is left")

    def test_the_doctor_says_which_until_each_is_mended(self):
        statefile._unread.clear()
        self.addCleanup(statefile._unread.clear)
        self.assertEqual(statefile.doctor_lines(), [])
        f, g = self.tmp / "roles.json", self.tmp / "tabs.json"
        f.write_text("{broken")
        g.write_text("{broken")
        with self.assertRaises(statefile.Unreadable):
            self.write(f, {})
        statefile.note_unreadable(g, "a kept answer is nobody's to mend")
        got = statefile.doctor_lines()
        self.assertEqual((len(got), got[0]["level"], got[0]["text"]), (1, "FAIL", "1 state file cannot be read, and nothing is saved over it"))
        self.assertTrue(got[0]["detail"].startswith("roles.json: what it holds reads as empty until the file is mended"), got[0]["detail"])
        f.write_text("{}")
        self.assertEqual(statefile.doctor_lines(), [], "mended, it is said no more")

    def test_mended_or_missing_or_empty_it_is_written(self):
        f = self.tmp / "roles.json"
        self.write(f, {"a": 1})
        self.write(f, {"a": 2})
        self.assertEqual(json.loads(f.read_text()), {"a": 2})
        f.write_text("")
        self.write(f, {"a": 3})
        f.write_text("  \n")
        self.write(f, {"a": 4})
        f.write_text("{broken")
        with self.assertRaises(statefile.Unreadable):
            self.write(f, {"a": 5})
        f.write_text('{"a": 4}')
        self.write(f, {"a": 6})
        self.assertEqual(json.loads(f.read_text()), {"a": 6}, "mended by hand, it is a store again")
        f.write_text("{broken again")
        self.write(f, {"a": 7}, over=True)
        self.assertEqual(json.loads(f.read_text()), {"a": 7}, "and a caller that is the mending says so")

    def test_a_kept_answer_is_replaced_whatever_it_holds(self):
        for name in ("catalog-index.json", "tabs.json", "toolchain-versions.json"):
            f = self.tmp / name
            f.write_text("{broken")
            self.write(f, {"fresh": True})
            self.assertEqual(json.loads(f.read_text()), {"fresh": True}, name)
        f = self.tmp / "ciwatch" / "alpha.json"
        f.parent.mkdir()
        f.write_text("{broken")
        self.write(f, {"fresh": True})
        self.assertTrue(statefile.droppable(f))
        self.assertFalse(statefile.droppable(self.tmp / "users.json"))
        self.assertFalse(statefile.droppable(self.tmp / "ciwatcher" / "alpha.json"), "a folder by its whole name")

    def test_bad_says_why_and_reads_a_file_once_while_it_is_the_same(self):
        f = self.tmp / "poolkeys.json"
        self.assertEqual(statefile.bad(f), "", "missing is not bad")
        f.write_text("")
        self.assertEqual(statefile.bad(f), "")
        f.write_text("{no")
        self.assertTrue(statefile.bad(f))
        f.write_text('{"pools": {}}')
        self.assertEqual(statefile.bad(f), "")
        with mock.patch("builtins.open", side_effect=AssertionError("read again")):
            self.assertEqual(statefile.bad(f), "", "the same file is not parsed twice")


class Harm(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(statefile.end_request)

    def test_every_account_has_a_second_factor_while_the_record_cannot_be_read(self):
        with mock.patch.object(mfa, "STATE", self.tmp, create=True):
            self.assertFalse(mfa.enabled("u_1"), "no record, no factor")
            (self.tmp / "two-factor.json").write_text('{"u_2": {"totp": {"on": true}}}')
            statefile.end_request()
            self.assertEqual((mfa.enabled("u_1"), mfa.enabled("u_2"), mfa.unreadable()), (False, True, ""))
            (self.tmp / "two-factor.json").write_text('{"u_2": {"totp": {"on": tr')
            statefile.end_request()
            self.assertTrue(mfa.unreadable())
            self.assertEqual((mfa.enabled("u_1"), mfa.enabled("u_2")), (True, True), "nobody is signed in on a password alone")
            with self.assertRaises(statefile.Unreadable), contextlib.redirect_stderr(io.StringIO()):
                mfa._save({})

    def test_the_agent_is_told_nothing_about_mounts_while_their_record_cannot_be_read(self):
        with mock.patch.object(extmounts, "STATE", str(self.tmp)):
            self.assertEqual(extmounts.wanted(), [], "none kept: none wanted")
            (self.tmp / "extmounts.json").write_text('{"mounts": [{"id": "m1", "kind": "disk", "name": "films", "source": "/dev/sdb1", "on": true}]}')
            self.assertEqual([m["name"] for m in extmounts.wanted()], ["films"])
            (self.tmp / "extmounts.json").write_text('{"mounts": [{"id": "m1", "kind"')
            self.assertIsNone(extmounts.wanted(), "not an empty list, which would take every mount down")

    def test_no_build_is_pruned_while_the_pins_cannot_be_read(self):
        ws = self.tmp / "ws"
        dist = ws / "alpha" / "dist"
        dist.mkdir(parents=True)
        for n in range(6):
            (dist / f"alpha-1.0.0-dev.{n}-abcdef{n}.apk").write_text("x")
            os.utime(dist / f"alpha-1.0.0-dev.{n}-abcdef{n}.apk", (1000 + n, 1000 + n))
        pins = self.tmp / "artifact-pins.json"
        pins.write_text('{"alpha": {"dist/alpha-1.0.0-dev.0-abcdef0.apk": {"by": "x"')
        with mock.patch.object(artifacts, "WORKSPACE", ws), mock.patch.object(artifacts, "PINS", str(pins)):
            self.assertEqual(artifacts.sweep_dev_builds("alpha", 3), [], "which builds a person kept is not known")
            self.assertEqual(len(list(dist.iterdir())), 6)
            pins.write_text('{"alpha": {"dist/alpha-1.0.0-dev.0-abcdef0.apk": {"by": "x", "at": 1}}}')
            gone = artifacts.sweep_dev_builds("alpha", 3)
            self.assertEqual(sorted(gone), ["alpha-1.0.0-dev.1-abcdef1.apk", "alpha-1.0.0-dev.2-abcdef2.apk"], "mended: the pinned one and the newest three stay")


if __name__ == "__main__":
    unittest.main()
