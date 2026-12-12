"""The Windows companion makes no link in a person's folder: a link the
controller names, in a change, in the answer to a change sent up or in the
first copy's archive, is not made, a file it took the place of goes, and
its path is said among what was left out; and nothing is written or removed
under a link that is in the folder already."""
import io
import os
import shutil
import sys
import tarfile
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(REPO, "scripts", "agent"))
sys.path.insert(0, os.path.join(REPO, "apps", "windows"))
from bbcompanion import core  # noqa: E402


class Door:
    """The device door as the sync asks it: one answer per sync action."""

    def __init__(self):
        self.left_out, self.answers, self.fetched = {}, {}, []

    def call(self, verb, body=None, timeout=30, **_):
        return self.answers.get((body or {}).get("action"), (404, {"error": "not asked for in this test"}))

    def fetch(self, path, dest, timeout=600):
        self.fetched.append(path)
        with open(dest, "wb") as f:
            f.write(b"from the controller")
        return 200, ""


class NoLinks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="complinks-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.top = os.path.join(self.tmp, "MyGame")
        os.makedirs(self.top)
        self.door = Door()
        self.s = core.FolderSync(core.DeviceAgent(self.door, os.path.join(self.tmp, "data")), {"game": self.top})
        self.s.owner = lambda: None
        self.p = core._wssync.Project("game", os.path.join(self.tmp, "game.json"))

    def test_a_link_in_a_change_is_not_made_and_is_said(self):
        with open(os.path.join(self.top, "was-a-file"), "w") as f:
            f.write("x")
        self.p.ready, self.p.rev, self.p.ro = True, 1, True
        self.door.answers["since"] = (200, {"rev": 2, "changes": [
            ["was-a-file", "a" * 64, 0, 0o777, "../../outside", False],
            ["new-link", "b" * 64, 0, 0o777, "/etc/passwd", False]]})
        self.s.pull(self.p, self.top)
        self.assertEqual(os.listdir(self.top), [])
        self.assertEqual((self.p.rev, self.p.error, self.p.files), (2, "", {}))
        self.assertEqual(sorted(self.door.left_out["game"]), ["new-link", "was-a-file"])
        self.assertIn("is a link", self.door.left_out["game"]["new-link"])

    def test_a_link_answered_to_a_change_sent_up_is_not_made(self):
        path = os.path.join(self.top, "a.txt")
        with open(path, "w") as f:
            f.write("mine")
        e = core._wssync.entry(path)
        took = self.s.took(self.p, self.top, "a.txt", e, "c" * 64, 200,
                           {"conflict": True, "kept_as": "a.conflict-me-1.txt", "sha": "d" * 64, "link": "../x"})
        self.assertTrue(took)
        self.assertEqual(os.listdir(self.top), [])
        self.assertNotIn("a.txt", self.p.files)

    def test_nothing_is_written_under_a_link_that_is_here(self):
        outside = os.path.join(self.tmp, "outside")
        os.makedirs(outside)
        os.symlink(outside, os.path.join(self.top, "out"))
        with self.assertRaises(OSError):
            self.s.fetch(self.p, self.top, "out/a.bat", "0" * 64, 0)
        with self.assertRaises(OSError):
            self.s.place_link(self.top, "out/l", "x")
        self.assertEqual((os.listdir(outside), self.door.fetched), ([], []))

    def test_the_first_copys_archive_loses_its_links(self):
        tar_path = os.path.join(self.tmp, "first.tar")
        with tarfile.open(tar_path, "w", format=tarfile.PAX_FORMAT) as w:
            d = tarfile.TarInfo("src")
            d.type = tarfile.DIRTYPE
            w.addfile(d)
            f = tarfile.TarInfo("src/a.txt")
            f.size = 2
            w.addfile(f, io.BytesIO(b"hi"))
            ln = tarfile.TarInfo("src/out")
            ln.type, ln.linkname = tarfile.SYMTYPE, "../../.."
            w.addfile(ln)
            hard = tarfile.TarInfo("src/hard")
            hard.type, hard.linkname = tarfile.LNKTYPE, "src/a.txt"
            w.addfile(hard)
        core._drop_unheld(tar_path)
        with tarfile.open(tar_path) as t:
            self.assertEqual([(m.name, m.isfile() or m.isdir()) for m in t.getmembers()],
                             [("src", True), ("src/a.txt", True)])
            self.assertEqual(t.extractfile("src/a.txt").read(), b"hi")


if __name__ == "__main__":
    unittest.main()
