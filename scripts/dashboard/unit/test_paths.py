"""Where the controller keeps what grows (paths.py): the default in the state
directory, a move that switches only once everything has arrived, and the
places that are refused."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import paths  # noqa: E402


class Paths(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "state").mkdir()
        (self.root / "ws" / "alpha").mkdir(parents=True)
        paths.configure(state=self.root / "state", workspace=self.root / "ws")
        paths._moving.clear()


    def test_room_is_the_space_where_config_and_the_spaces_live_and_the_databases_size(self):
        (self.root / "state").mkdir(parents=True, exist_ok=True)
        (self.root / "ws").mkdir(parents=True, exist_ok=True)
        (self.root / "state" / "aerieos.db").write_bytes(b"x" * 1000)
        (self.root / "state" / "aerieos.db-wal").write_bytes(b"x" * 24)
        r = paths.room()
        self.assertTrue(r["config"]["total"] >= r["config"]["free"] > 0)
        self.assertTrue(r["spaces"]["total"] > 0)
        self.assertEqual(r["db"], 1024, "the database with its log")
        (self.root / "state" / "aerieos.db").unlink()
        (self.root / "state" / "aerieos.db-wal").unlink()
        self.assertNotIn("db", paths.room(), "no database, no size said")
    def tearDown(self):
        self.tmp.cleanup()

    def wait(self, name):
        for _ in range(200):
            if name not in paths._moving:
                return
            time.sleep(0.01)
        self.fail(f"{name} still moving: {paths._moving.get(name)}")

    def test_default_is_the_state_directory(self):
        self.assertEqual(paths.of("gitrelay"), self.root / "state" / "gitrelay")
        self.assertEqual({p["name"] for p in paths.view()["paths"]}, set(paths.KINDS))

    def test_a_move_carries_what_is_there_and_switches_after(self):
        src = paths.of("gitview")
        (src / "a" / "b").mkdir(parents=True)
        (src / "a" / "b" / "f").write_text("kept")
        to = self.root / "big" / "gitview"
        r = paths.set_path("gitview", str(to))
        self.assertTrue(r["ok"] and r["moving"], r)
        self.wait("gitview")
        self.assertEqual(paths.of("gitview"), to)
        self.assertEqual((to / "a" / "b" / "f").read_text(), "kept")
        self.assertFalse((src / "a").exists())
        r = paths.set_path("gitview", "")
        self.wait("gitview")
        self.assertEqual(paths.of("gitview"), src, "an empty path is the default again")
        self.assertEqual((src / "a" / "b" / "f").read_text(), "kept")
        self.assertNotIn("gitview", paths._load(), "the default is not stored")

    def test_an_empty_place_switches_at_once(self):
        r = paths.set_path("project-snapshots", str(self.root / "snaps"))
        self.assertEqual(r, {"ok": True, "moving": False})
        self.assertEqual(paths.of("project-snapshots"), self.root / "snaps")

    def test_a_place_made_is_the_controllers_alone(self):
        # Beside a controller installed bare metal, the node's accounts are on
        # the same machine: a store moved is made 0700.
        r = paths.set_path("project-snapshots", str(self.root / "deep" / "snaps"))
        self.assertTrue(r.get("ok"), r)
        self.assertEqual(os.stat(self.root / "deep" / "snaps").st_mode & 0o777, 0o700)

    def test_refused(self):
        for bad, why in ((str(self.root / "ws" / "alpha" / "x"), "inside the spaces"),
                         ("relative/path", "absolute"), ("/etc", "system"), (f"{self.root}/../x", "absolute")):
            self.assertIn(why, paths.set_path("gitview", bad).get("error", ""), bad)
        full = self.root / "full"
        full.mkdir()
        (full / "x").write_text("x")
        self.assertIn("not empty", paths.set_path("gitview", str(full))["error"])
        paths.set_path("gitrelay", str(self.root / "one"))
        self.assertIn("already holds gitrelay", paths.set_path("gitview", str(self.root / "one"))["error"])
        self.assertIn("not a kind", paths.set_path("nope", "/tmp/x")["error"])

    def test_a_place_inside_the_stores_own_folder_is_refused(self):
        # Its entries would be moved into one of themselves and the old
        # folder cleared after, the new one with it.
        at = self.root / "pool" / "aerie"
        self.assertTrue(paths.set_path("project-snapshots", str(at)).get("ok"))
        (at / "days").mkdir()
        (at / "days" / "kept.json").write_text("kept")
        r = paths.set_path("project-snapshots", str(at / "snaps"))
        self.assertEqual(r.get("error"), f"{at / 'snaps'} is inside the folder project-snapshots is in now", r)
        self.assertFalse(paths._moving, "nothing was started")
        self.assertEqual((at / "days" / "kept.json").read_text(), "kept")
        self.assertEqual(paths.of("project-snapshots"), at)
        self.assertIn("inside the folder", paths.problem("project-snapshots", str(at / "a" / "b")))
        # A folder beside it whose name begins the same is another place.
        self.assertEqual(paths.problem("project-snapshots", str(at) + "-2"), "")
        # The default, where the store is now a folder above it.
        (self.root / "state" / "paths.json").write_text('{"gitview": "%s"}' % (self.root / "state"))
        paths.statefile.forget(self.root / "state" / "paths.json")
        self.assertIn("inside the folder gitview is in now", paths.set_path("gitview", "").get("error", ""))

    def test_what_arrived_while_the_copy_ran_stays_where_it_is(self):
        # Across two filesystems an entry is copied, then removed: one
        # written into the old place meanwhile is in no copy.
        src = paths.of("gitview")
        (src / "a").mkdir(parents=True)
        (src / "a" / "f").write_text("kept")
        to = self.root / "other-disk" / "gitview"
        real_rename, real_copytree = os.rename, paths.shutil.copytree

        def rename(a, b):
            if Path(a).parent == src:
                raise OSError(18, "Invalid cross-device link")
            return real_rename(a, b)

        def copytree(a, b, **kw):
            (src / "late").mkdir()
            (src / "late" / "g").write_text("written during the copy")
            return real_copytree(a, b, **kw)
        paths.os.rename, paths.shutil.copytree = rename, copytree
        self.addCleanup(setattr, paths.os, "rename", real_rename)
        self.addCleanup(setattr, paths.shutil, "copytree", real_copytree)
        self.assertTrue(paths.set_path("gitview", str(to)).get("moving"))
        self.wait("gitview")
        self.assertEqual(paths.of("gitview"), to)
        self.assertEqual((to / "a" / "f").read_text(), "kept")
        self.assertFalse((src / "a").exists(), "what was copied is removed")
        self.assertEqual((src / "late" / "g").read_text(), "written during the copy")

    def test_a_store_from_a_bundle_lands_only_at_a_path_of_its_own(self):
        state, ws = self.root / "state", self.root / "ws"
        ok = lambda name, path: paths.carried_problem(name, path, state, ws)   # noqa: E731
        self.assertEqual(ok("gitrelay", self.root / "elsewhere" / "gitrelay"), "")
        self.assertEqual(ok("job-snapshots", state / "snapshots"), "", "its own folder under the state")
        self.assertEqual(ok("gitrelay", str(state) + "2/gitrelay"), "", "a folder whose name begins as the state's is not inside it")
        self.assertIn("not a kind of storage", ok("startup.d", self.root / "elsewhere"))
        self.assertIn("inside the state", ok("gitrelay", state / "startup.d"))
        self.assertIn("inside the state", ok("gitrelay", state))
        self.assertIn("inside the state", ok("gitrelay", state / "images"), "another kind's folder")
        self.assertIn("inside the spaces", ok("gitrelay", ws / "alpha" / "x"))
        self.assertIn("the system's", ok("gitrelay", "/etc/cron.d"))
        self.assertIn("the system's", ok("gitrelay", "/"))
        self.assertIn("not an absolute path", ok("gitrelay", "relative/x"))
        self.assertIn("not an absolute path", ok("gitrelay", f"{self.root}/elsewhere/../state/startup.d"))
        # Through a link, too: where it leads is what is held.
        os.symlink(state / "startup.d", self.root / "link")
        (state / "startup.d").mkdir()
        self.assertIn("inside the state", ok("gitrelay", self.root / "link"))

    def test_a_failed_move_leaves_the_old_place_in_use(self):
        src = paths.of("logs")
        src.mkdir(parents=True)
        (src / "f").write_text("x")
        real = paths.os.rename
        real_copy = paths.shutil.copy2

        def boom(*a, **k):
            raise OSError("disk full")
        paths.os.rename, paths.shutil.copy2 = boom, boom
        try:
            if paths.pinned("logs"):
                self.skipTest("logs are pinned by this container")
            paths.set_path("logs", str(self.root / "elsewhere"))
            for _ in range(200):
                if paths._moving.get("logs", {}).get("error"):
                    break
                time.sleep(0.01)
        finally:
            paths.os.rename, paths.shutil.copy2 = real, real_copy
        self.assertIn("disk full", paths._moving["logs"]["error"])
        self.assertEqual(paths.of("logs"), src)
        self.assertTrue((src / "f").exists())


if __name__ == "__main__":
    unittest.main()
