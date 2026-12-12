"""A write held inside a folder its caller names (beneath.py): a link that
stays inside is followed, one that leads out is refused however it is
spelled, and the file is made and renamed in the folder the walk ended in;
and the three writers into a space's tree that go through it: a snapshot's
restore, a job's upload into dist, the editor's save."""
import base64
import io
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import beneath    # noqa: E402
import files      # noqa: E402
import paths      # noqa: E402
import snapshots  # noqa: E402
import workspace  # noqa: E402
import wssync     # noqa: E402


class Nodes:
    @staticmethod
    def sync_hint(*a):
        pass

    @staticmethod
    def sync_node_ids():
        return frozenset()


class Tree(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ws = self.tmp / "ws"
        self.root = self.ws / "alpha"
        self.outside = self.tmp / "outside"
        (self.root / "src" / "deep").mkdir(parents=True)
        self.outside.mkdir()
        (self.root / "src" / "a.py").write_text("one\n")

    def write(self, rel, data=b"new\n", **kw):
        with beneath.replacing(self.root, rel, **kw) as f:
            f.write(data)

    def nothing_outside(self):
        self.assertEqual(sorted(p.name for p in self.outside.iterdir()), [])


class Beneath(Tree):
    def test_a_file_takes_its_place_whole_and_nothing_is_left_beside_it(self):
        os.chmod(self.root / "src" / "a.py", 0o750)
        self.write("src/a.py", keep_mode=True)
        self.assertEqual((self.root / "src" / "a.py").read_bytes(), b"new\n")
        self.assertEqual((self.root / "src" / "a.py").stat().st_mode & 0o777, 0o750)
        self.write("made/on/the/way.txt", make=True, mode=0o600)
        self.assertEqual((self.root / "made/on/the/way.txt").stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileNotFoundError):
            self.write("not/there.txt")
        with self.assertRaises(RuntimeError), beneath.replacing(self.root, "src/a.py") as f:
            f.write(b"half")
            raise RuntimeError("stopped")
        self.assertEqual((self.root / "src" / "a.py").read_bytes(), b"new\n", "a write that stopped changes nothing")
        self.assertEqual(sorted(p.name for p in (self.root / "src").iterdir()), ["a.py", "deep"])

    def test_a_link_that_stays_inside_is_followed(self):
        os.symlink("src/deep", self.root / "short")
        os.symlink("..", self.root / "src" / "deep" / "up")
        self.write("short/x.txt")
        self.write("short/up/y.txt")
        self.assertEqual((self.root / "src" / "deep" / "x.txt").read_bytes(), b"new\n")
        self.assertEqual((self.root / "src" / "y.txt").read_bytes(), b"new\n")

    def test_a_link_that_leads_out_is_refused_however_it_is_spelled(self):
        os.symlink(self.outside, self.root / "abs")
        os.symlink("../../outside", self.root / "rel")
        os.symlink(".", self.root / "here")
        os.symlink("..", self.root / "src" / "up")           # inside: the root
        os.symlink("loop", self.root / "loop")
        for rel in ("abs/x", "rel/x", "here/src/up/../outside/x", "../outside/x", "src/../../outside/x", "loop/x"):
            with self.assertRaises(beneath.Outside, msg=rel):
                self.write(rel, make=True)
        self.nothing_outside()
        self.write("here/src/up/ok.txt")
        self.assertTrue((self.root / "ok.txt").is_file())
        with self.assertRaises(beneath.Outside):
            self.write(".git/config", never={".git"}, make=True)
        os.symlink(".git", self.root / "g")
        with self.assertRaises(beneath.Outside):
            self.write("g/config", never={".git"}, make=True)
        self.assertFalse((self.root / ".git").exists())

    def test_a_link_left_at_the_working_name_is_not_written_through(self):
        (self.outside / "victim").write_text("kept")
        os.symlink(self.outside / "victim", self.root / "src" / ".work")
        self.write("src/a.py", tmp=".work")
        self.assertEqual((self.outside / "victim").read_text(), "kept")
        self.assertEqual((self.root / "src" / "a.py").read_bytes(), b"new\n")

    def test_a_link_is_made_only_where_it_stays_inside(self):
        beneath.link(self.root, "src/l", "deep")
        self.assertEqual(os.readlink(self.root / "src" / "l"), "deep")
        beneath.link(self.root, "src/l", "../src/a.py")
        self.assertEqual(os.readlink(self.root / "src" / "l"), "../src/a.py")
        for target in ("../../outside", str(self.outside), "deep/../../../x"):
            with self.assertRaises(beneath.Outside, msg=target):
                beneath.link(self.root, "src/m", target)
        self.assertFalse(os.path.lexists(self.root / "src" / "m"))
        with self.assertRaises(IsADirectoryError):
            beneath.link(self.root, "src/deep", "a.py")


class Writers(Tree):
    def setUp(self):
        super().setUp()
        (self.tmp / "state").mkdir()
        paths.configure(state=self.tmp / "state", workspace=self.ws)
        wssync.configure(workspace=self.ws, nodes_module=Nodes, bound_nodes=lambda p: [])
        snapshots.configure(workspace=self.ws, days=lambda p: 14, names=lambda: ["alpha"], audit_fn=None)
        was = workspace.WORKSPACE, workspace.SNAPS
        workspace.configure(workspace=self.ws, state=self.tmp / "state")
        self.addCleanup(lambda: workspace.__dict__.update(WORKSPACE=was[0], SNAPS=was[1]))
        files.configure(workspace=self.ws, audit=None)

    def test_a_restore_writes_nothing_through_a_folder_that_became_a_link_out(self):
        day = snapshots.take("alpha")["day"]
        shutil.rmtree(self.root / "src")
        os.symlink(self.outside, self.root / "src")
        r = snapshots.restore("alpha", day, "src/a.py")
        self.assertEqual((r.get("ok"), r.get("wrote"), r.get("skipped")), (True, 0, 1), r)
        self.nothing_outside()
        # A link the day recorded that climbs out is not made again.
        m = paths.of("project-snapshots") / "days" / "alpha" / f"{day}.json"
        import json
        d = json.loads(m.read_text())
        d["files"]["climb"] = ["", 0, 0, 0o777, "../../outside"]
        m.write_text(json.dumps(d))
        r = snapshots.restore("alpha", day, "climb")
        self.assertEqual((r.get("wrote"), r.get("skipped")), (0, 1), r)
        self.assertFalse(os.path.lexists(self.root / "climb"))
        # Whole, with the folder a folder again: the file is back.
        os.unlink(self.root / "src")
        r = snapshots.restore("alpha", day)
        self.assertEqual((self.root / "src" / "a.py").read_text(), "one\n")

    def test_an_upload_lands_in_dist_and_never_through_a_dist_that_leads_out(self):
        job = {"id": "j_1", "project": "alpha"}
        r = workspace.artifact_put(job, "app/x.apk", io.BytesIO(b"apk"), 3)
        self.assertEqual(r.get("path"), "dist/app/x.apk", r)
        self.assertEqual((self.root / "dist" / "app" / "x.apk").read_bytes(), b"apk")
        r = workspace.artifact_put(job, "short.apk", io.BytesIO(b"ap"), 3)
        self.assertIn("short upload", r.get("error", ""))
        self.assertEqual(sorted(p.name for p in (self.root / "dist").iterdir() if not p.name.startswith(".provenance")), ["app"])
        shutil.rmtree(self.root / "dist")
        os.symlink(self.outside, self.root / "dist")
        r = workspace.artifact_put(job, "x.apk", io.BytesIO(b"apk"), 3)
        self.assertEqual(r.get("error"), "the space's dist leads outside the space, so nothing was written", r)
        self.nothing_outside()

    def test_a_save_is_held_inside_the_space_as_it_is_written(self):
        req = {"path": "src/a.py", "data": base64.b64encode(b"saved\n").decode(), "overwrite": True}
        self.assertEqual(files.verb("write", "alpha", req, "rw", "ann")[1], 200)
        self.assertEqual((self.root / "src" / "a.py").read_text(), "saved\n")
        # The folder becomes a link out while the data is read, after the path was judged.
        real = files._b64

        def swapped(r):
            raw = real(r)
            os.rename(self.root / "src", self.root / "src.was")
            os.symlink(self.outside, self.root / "src")
            (self.outside / "a.py").write_text("theirs")
            return raw
        files._b64 = swapped
        self.addCleanup(setattr, files, "_b64", real)
        out, status = files.verb("write", "alpha", req, "rw", "ann")
        self.assertEqual((status, out.get("error")), (403, "that path leads outside the space"), out)
        self.assertEqual((self.outside / "a.py").read_text(), "theirs")
        self.assertEqual(sorted(p.name for p in self.outside.iterdir()), ["a.py"])


if __name__ == "__main__":
    unittest.main()
