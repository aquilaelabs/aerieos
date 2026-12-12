"""A project's daily snapshots: what the sync carries, stored once by
content, a day reusing what did not change, pruned to the project's days
with the objects nobody names removed, and restored whole or a file at a
time after a snapshot of the tree as it is, so the restore can be undone."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import paths  # noqa: E402
import snapshots  # noqa: E402
import wssync  # noqa: E402


class Nodes:
    @staticmethod
    def sync_hint(*a):
        pass

    @staticmethod
    def sync_node_ids():
        return frozenset()


class Snap(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ws = self.tmp / "ws"
        self.tree = self.ws / "alpha"
        (self.tree / "src").mkdir(parents=True)
        (self.tree / "src" / "a.py").write_text("one\n")
        (self.tree / "README").write_text("readme\n")
        (self.tree / "node_modules" / "x").mkdir(parents=True)
        (self.tree / "node_modules" / "x" / "big.js").write_text("rebuilt, not kept\n")
        os.symlink("src/a.py", self.tree / "link")
        (self.tmp / "state").mkdir()
        paths.configure(state=self.tmp / "state", workspace=self.ws)
        wssync.configure(workspace=self.ws, nodes_module=Nodes, bound_nodes=lambda p: [])
        self.keep = {"alpha": 14}
        self.audited = []
        snapshots.configure(workspace=self.ws, days=lambda p: self.keep[p], names=lambda: ["alpha"],
                            audit_fn=lambda *row: self.audited.append(row))

    def objects(self):
        return sorted(p.name for p in (paths.of("project-snapshots") / "objects").glob("??/*"))

    def test_what_is_kept_and_stored_once(self):
        r = snapshots.take("alpha")
        self.assertEqual(r["files"], 3, "the two files and the link; nothing the sync leaves out")
        m = json.loads((paths.of("project-snapshots") / "days" / "alpha" / f"{r['day']}.json").read_text())
        self.assertNotIn("node_modules/x/big.js", m["files"])
        self.assertEqual(m["files"]["link"][4], "src/a.py")
        before = self.objects()
        self.assertEqual(len(before), 2)
        o = paths.of("project-snapshots") / "objects" / before[0][:2] / before[0]
        self.assertEqual(o.stat().st_mode & 0o777, 0o444, "an object is read-only")
        snapshots.take("alpha", why="before-restore")
        self.assertEqual(self.objects(), before, "a second day of the same tree adds nothing")

    def test_restore_whole_and_one_file_and_undo(self):
        day = snapshots.take("alpha")["day"]
        (self.tree / "src" / "a.py").write_text("tampered\n")
        (self.tree / "README").unlink()
        (self.tree / "planted.sh").write_text("rm -rf /\n")
        r = snapshots.restore("alpha", day, "src/a.py", who="op")
        self.assertTrue(r["ok"], r)
        self.assertEqual((self.tree / "src" / "a.py").read_text(), "one\n")
        self.assertTrue((self.tree / "planted.sh").exists(), "one file's restore touches that file alone")
        (self.tree / "src" / "a.py").write_text("tampered again\n")
        r = snapshots.restore("alpha", day, who="op")
        self.assertEqual((r["wrote"], r["removed"]), (2, 1), r)
        self.assertEqual((self.tree / "README").read_text(), "readme\n")
        self.assertFalse((self.tree / "planted.sh").exists(), "what the day did not have is removed")
        self.assertTrue((self.tree / "node_modules" / "x" / "big.js").exists(), "and nothing outside the sync")
        undo = r["undo"]
        self.assertIn("before-restore", undo)
        snapshots.restore("alpha", undo, "planted.sh")
        self.assertEqual((self.tree / "planted.sh").read_text(), "rm -rf /\n", "the restore can be undone")
        self.assertEqual(self.audited[-1][1], "snapshot-restore")

    def test_a_take_waits_for_the_daily_pass_and_a_restore_takes_inside_it(self):
        # Take now and the pass that removes objects no day names never run
        # at once: an object just stored is named by no day until the take ends.
        import threading
        done = []
        with snapshots._lock:
            t = threading.Thread(target=lambda: done.append(snapshots.take("alpha")))
            t.start()
            t.join(0.3)
            self.assertEqual(done, [], "held while the pass runs")
        t.join(5)
        self.assertTrue(done and done[0]["ok"])
        self.assertTrue(snapshots.restore("alpha", done[0]["day"])["ok"], "a restore takes its own snapshot under the same lock")

    def test_a_day_whose_contents_are_gone_is_not_restored_in_part(self):
        day = snapshots.take("alpha")["day"]
        (self.tree / "src" / "a.py").write_text("changed\n")
        (self.tree / "README").write_text("changed too\n")
        m = json.loads((paths.of("project-snapshots") / "days" / "alpha" / f"{day}.json").read_text())
        gone = snapshots._obj(m["files"]["src/a.py"][0])
        os.chmod(gone, 0o644)
        gone.unlink()
        r = snapshots.restore("alpha", day)
        self.assertEqual(r.get("error"), "the store no longer holds 1 of that day's files, so nothing was restored", r)
        self.assertEqual((self.tree / "README").read_text(), "changed too\n", "nothing was written")
        self.assertEqual(len(snapshots.days("alpha")), 1, "nor a snapshot taken for an undo of nothing")
        self.assertIn("error", snapshots.restore("alpha", day, "src/a.py"))
        # The file whose contents are still kept is restored by itself.
        self.assertTrue(snapshots.restore("alpha", day, "README").get("ok"))
        self.assertEqual((self.tree / "README").read_text(), "readme\n")
        # And one that is already as it was that day needs nothing from the store.
        (self.tree / "src" / "a.py").write_text("one\n")
        self.assertTrue(snapshots.restore("alpha", day).get("ok"))

    def test_refused(self):
        day = snapshots.take("alpha")["day"]
        self.assertIn("not a snapshot", snapshots.restore("alpha", "../../etc")["error"])
        self.assertIn("no snapshot", snapshots.restore("alpha", "2000-01-01")["error"])
        self.assertIn("was not in", snapshots.restore("alpha", day, "nope.txt")["error"])

    def test_daily_prune_and_gc(self):
        snapshots.daily()
        kept = snapshots.days("alpha")
        self.assertEqual(len(kept), 1, "one a day")
        snapshots.daily()
        self.assertEqual(len(snapshots.days("alpha")), 1, "not twice in one day")
        old = paths.of("project-snapshots") / "days" / "alpha" / "2000-01-01.json"
        (self.tree / "gone.txt").write_text("only in the old day\n")
        snapshots.take("alpha", why="before-restore")
        f = next(p for p in (paths.of("project-snapshots") / "days" / "alpha").glob("*before-restore.json"))
        d = json.loads(f.read_text())
        d["at"] = int(time.time()) - 30 * 86400
        old.write_text(json.dumps(d))
        f.unlink()
        n = len(self.objects())
        snapshots.daily()
        self.assertFalse(old.exists(), "a day older than the space keeps goes")
        self.assertEqual(len(self.objects()), n - 1, "and the object only it named")
        self.keep["alpha"] = 0
        snapshots.daily()
        # 0 days is no snapshot taken, and what a repository has stays:
        # it removed them all at the next daily look.
        had = snapshots.days("alpha")
        self.assertTrue(had)
        for f in (paths.of("project-snapshots") / "days" / "alpha").glob("*.json"):
            d = json.loads(f.read_text())
            d["at"] = int(time.time()) - 400 * 86400
            f.write_text(json.dumps(d))
        snapshots.daily()
        self.assertEqual([d["day"] for d in snapshots.days("alpha")], [d["day"] for d in had], "0 takes none and removes none")
        self.assertTrue(self.objects())
        # Some days kept again: the ones past them go, and the next look takes one.
        self.keep["alpha"] = 7
        snapshots.daily()
        self.assertEqual(snapshots.days("alpha"), [])
        self.assertEqual(self.objects(), [])
        snapshots.daily()
        self.assertEqual(len(snapshots.days("alpha")), 1)


    def test_a_pinned_day_outlives_the_days_kept_and_none_kept_takes_none(self):
        snapshots.daily()
        day = snapshots.days("alpha")[0]["day"]
        self.assertTrue(snapshots.pin("alpha", day).get("ok"))
        self.assertTrue(snapshots.days("alpha")[0]["pinned"])
        self.assertIn("already", snapshots.pin("alpha", day)["error"])
        self.assertIn("not kept", snapshots.pin("alpha", "1999-01-01")["error"])
        self.assertIn("not a day", snapshots.pin("alpha", "../x")["error"])
        # Older than the days kept: pinned, it stays.
        f = paths.of("project-snapshots") / "days" / "alpha" / f"{day}.json"
        d = json.loads(f.read_text())
        d["at"] = int(time.time()) - 30 * 86400
        f.write_text(json.dumps(d))
        self.keep["alpha"] = 7
        snapshots.daily()
        self.assertEqual([d["day"] for d in snapshots.days("alpha")], [day], "a pinned day outlives the days kept")
        self.assertTrue(self.objects(), "and the objects it names")
        self.assertTrue(snapshots.pin("alpha", day, False).get("ok"))
        snapshots.daily()
        self.assertEqual(snapshots.days("alpha"), [], "unpinned, it goes with the rest")
        # No days kept: none is taken.
        self.keep["alpha"] = 0
        snapshots.daily()
        self.assertEqual(snapshots.days("alpha"), [], "0 days takes none")
        self.keep["alpha"] = 14
        snapshots.daily()
        self.assertEqual(len(snapshots.days("alpha")), 1, "days kept again, one a day")

if __name__ == "__main__":
    unittest.main()
