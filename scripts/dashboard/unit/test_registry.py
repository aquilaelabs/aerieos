"""Projects by id (registry.py): every directory has a number and a
shown name, a directory is never handed out twice, shown names are unique
among live projects with -2 after a second, a name follows GitHub's rules
for a repository's, and the trash keeps a project's directory for it."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import registry  # noqa: E402


def write_json(p, d, mode=0o644):
    Path(p).write_text(json.dumps(d))


class Registry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ws = Path(self.tmp) / "ws"
        (self.ws / "alpha").mkdir(parents=True)
        (self.ws / ".trash" / "old-2").mkdir(parents=True)
        registry.configure(state=self.tmp, workspace=self.ws, write_json=write_json)

    def test_the_first_run_records_what_is_there_and_nothing_after(self):
        ps = registry.sync()["projects"]
        self.assertEqual((ps["alpha"]["id"], ps["alpha"]["name"], ps["alpha"]["state"]), (1, "alpha", "live"))
        self.assertEqual((ps["old-2"]["name"], ps["old-2"]["state"], ps["old-2"].get("legacy")),
                         ("old", "trashed", True), "a numbered delete from before ids was the name without it")
        (self.ws / "byhand").mkdir()
        self.assertNotIn("byhand", registry.sync()["projects"], "a folder made by hand is no space")
        self.assertFalse(registry.is_project("byhand"))
        self.assertTrue(registry.is_project("alpha"))
        self.assertEqual(registry.new_dir("byhand"), "byhand-2", "...and its name is not handed out")

    def test_a_file_that_was_here_and_is_gone_is_no_first_run(self):
        # A reset moves the state aside while requests are still served: a
        # listing in that moment records nothing into the emptied folder.
        registry.sync()
        for seen in ("written by this process", "read by it"):
            if seen == "read by it":
                registry.configure(state=self.tmp, workspace=self.ws, write_json=write_json)
                self.assertIn("alpha", registry.sync()["projects"])
            aside = Path(self.tmp) / "aside.json"
            os.rename(registry.FILE, aside)
            self.assertEqual(registry.sync()["projects"], {}, seen)
            self.assertFalse(registry.FILE.exists(), f"{seen}: nothing is written back")
            os.rename(aside, registry.FILE)
        # A new process on a folder with no file is the first run.
        os.unlink(registry.FILE)
        registry.configure(state=self.tmp, workspace=self.ws, write_json=write_json)
        self.assertIn("alpha", registry.sync()["projects"])
        self.assertTrue(registry.FILE.exists())

    def test_a_listing_cut_short_is_no_answer_and_purges_nothing(self):
        # A share that drops half-way through the listing (ESTALE, ENOTCONN):
        # the spaces not reached yet are not gone, and a purge has no way back.
        for name in ("beta", "gamma"):
            (self.ws / name).mkdir()
        registry.sync()
        real = os.scandir

        class Entry:
            def __init__(self, e):
                self.name, self._e = e.name, e

            def is_dir(self):
                if self.name == "beta":
                    raise OSError(116, "Stale file handle")
                return self._e.is_dir()

        class Cut:
            def __init__(self, top):
                self._it = real(top)

            def __enter__(self):
                return (Entry(e) for e in sorted(self._it, key=lambda e: e.name))

            def __exit__(self, *a):
                self._it.close()
        registry.os.scandir = Cut
        self.addCleanup(setattr, registry.os, "scandir", real)
        before = registry.FILE.read_text()
        ps = registry.sync()["projects"]
        self.assertEqual({k: r["state"] for k, r in ps.items() if k != "old-2"}, {"alpha": "live", "beta": "live", "gamma": "live"})
        self.assertEqual(registry.FILE.read_text(), before, "nothing was written")
        self.assertIn("gamma", registry.taken_dirs(), "a name on record is still taken")
        # The listing that fails outright, the same.

        def gone(top):
            raise OSError(107, "Transport endpoint is not connected")
        registry.os.scandir = gone
        self.assertEqual(registry.sync()["projects"]["gamma"]["state"], "live")
        # ...and on a first run nothing is recorded from it, so the folders are taken in once it reads.
        os.unlink(registry.FILE)
        registry.configure(state=self.tmp, workspace=self.ws, write_json=write_json)
        self.assertEqual(registry.sync()["projects"], {})
        self.assertFalse(registry.FILE.exists())
        registry.os.scandir = real
        self.assertEqual(sorted(k for k, r in registry.sync()["projects"].items() if r["state"] == "live"), ["alpha", "beta", "gamma"])

    def test_a_change_holds_the_file_against_other_processes_and_a_look_does_not(self):
        # A verb adopting a folder from a shell writes the same file: every
        # read, change and save here is under the file's own lock, and a
        # listing that changes nothing asks for no lock at all.
        statefile = registry.statefile
        held, asked, real_flock = [], [], statefile._flock

        def writing(p, d, mode=0o644):
            ent = statefile._locks.get(os.fspath(registry.FILE))
            held.append(bool(ent and ent[2] is not None))
            write_json(p, d)

        def flock(key):
            asked.append(key)
            return real_flock(key)
        statefile._flock = flock
        self.addCleanup(setattr, statefile, "_flock", real_flock)
        registry.configure(state=self.tmp, workspace=self.ws, write_json=writing)
        registry.sync()
        self.assertEqual(held, [True], "the first run's save")
        (self.ws / "beta").mkdir()
        registry.claim("beta", "Beta")
        registry.set_name("beta", "Beta Two")
        registry.mark("beta", "trashed")
        registry.note_project("alpha", "p1")
        self.assertEqual(held, [True] * 5)
        registry.sync()                      # beta's folder is still there: live again, and saved
        self.assertEqual(held, [True] * 6)
        del asked[:]
        for _ in range(3):
            registry.sync()
            registry.taken_dirs()
            registry.get("alpha")
        self.assertEqual(asked, [], "a look that changes nothing takes no lock on the file")

    def test_a_save_starts_from_what_another_process_wrote_since_the_request_looked(self):
        statefile = registry.statefile
        self.addCleanup(statefile.end_request)
        registry.sync()
        statefile.begin_request()
        self.assertIn("alpha", registry.sync()["projects"])
        # The shell's verb, meanwhile: a folder adopted, written by another process.
        d = json.loads(registry.FILE.read_text())
        d["projects"]["theirs"] = {"id": d["next"], "name": "theirs", "state": "live", "at": 1}
        d["next"] += 1
        registry.FILE.write_text(json.dumps(d))
        (self.ws / "theirs").mkdir()
        (self.ws / "mine").mkdir()
        r = registry.claim("mine", "mine")
        on_disk = json.loads(registry.FILE.read_text())["projects"]
        self.assertEqual({k for k, v in on_disk.items() if v["state"] == "live"}, {"alpha", "theirs", "mine"})
        self.assertNotEqual(r["id"], on_disk["theirs"]["id"], "and no id is handed out twice")

    def test_an_empty_workspace_is_a_disk_not_there_not_every_project_gone(self):
        # A purge has no way back, and the disk may only be late.
        (self.ws / "beta").mkdir()
        registry.sync()
        shutil.rmtree(self.ws)
        self.ws.mkdir()
        ps = registry.sync()["projects"]
        self.assertEqual((ps["alpha"]["state"], ps["beta"]["state"]), ("live", "live"), "nothing there at all: nothing changes")
        (self.ws / "alpha").mkdir()
        (self.ws / "beta").mkdir()
        self.assertEqual(registry.sync()["projects"]["alpha"]["state"], "live")
        shutil.rmtree(self.ws / "beta")
        self.assertEqual(registry.sync()["projects"]["beta"]["state"], "purged", "one gone while others are there is one gone")

    def test_a_folder_made_or_moved_after_the_listing_is_not_taken_for_gone(self):
        # The folders are listed before the records are read. A create that
        # makes its folder and claims it in between was met as a live
        # record with no folder and purged, which has no way back.
        registry.sync()
        real = registry._on_disk

        def then(after):
            def listed():
                got = real()
                after()
                return got
            return listed

        def create():
            (self.ws / "made").mkdir()
            registry.claim("made", "made")
        registry._on_disk = then(create)
        self.addCleanup(setattr, registry, "_on_disk", real)
        self.assertEqual(registry.sync()["projects"]["made"]["state"], "live", "claimed after the listing: its folder is there")
        registry._on_disk = real
        self.assertEqual(registry.sync()["projects"]["made"]["state"], "live")
        # Put back as the two folders were listed: out of the trash after
        # the workspace was read and before the trash was, so in neither.
        (self.ws / "made").rename(self.ws / ".trash" / "made")
        self.assertEqual(registry.sync()["projects"]["made"]["state"], "trashed")
        real_folders = registry._folders

        def moving(top):
            got = real_folders(top)
            if Path(top) == self.ws:
                (self.ws / ".trash" / "made").rename(self.ws / "made")
            return got
        registry._folders = moving
        self.addCleanup(setattr, registry, "_folders", real_folders)
        self.assertEqual(registry.sync()["projects"]["made"]["state"], "trashed", "in neither listing, and in the workspace: not purged")
        registry._folders = real_folders
        self.assertEqual(registry.sync()["projects"]["made"]["state"], "live", "...and the next listing has it")
        # The same move with its record already live again, as Put back leaves it.
        (self.ws / "made").rename(self.ws / ".trash" / "made")
        registry.sync()

        def back(top):
            got = real_folders(top)
            if Path(top) == self.ws:
                (self.ws / ".trash" / "made").rename(self.ws / "made")
                registry.mark("made", "live")
            return got
        registry._folders = back
        self.assertEqual(registry.sync()["projects"]["made"]["state"], "live")
        registry._folders = real_folders
        # One that is gone is still gone.
        shutil.rmtree(self.ws / "made")
        self.assertEqual(registry.sync()["projects"]["made"]["state"], "purged")

    def test_a_directory_is_never_handed_out_twice(self):
        registry.sync()
        self.assertEqual(registry.new_dir("alpha"), "alpha-2")
        self.assertEqual(registry.new_dir("ALPHA"), "ALPHA-2", "case does not make another")
        self.assertEqual(registry.new_dir("old-2"), "old-2-2")
        registry.claim("gone", "Gone")
        registry.mark("gone", "purged")
        self.assertEqual(registry.new_dir("gone"), "gone-2", "deleted for good still counts")
        self.assertEqual(registry.new_dir("fresh"), "fresh")
        # What the New project dialog reads to say so before Create.
        taken = registry.taken_dirs()
        self.assertIn("gone", taken, "a purged directory is listed as taken")
        self.assertIn("alpha", taken)
        self.assertNotIn("fresh", taken)

    def test_two_directories_that_would_share_memories_are_never_both_handed_out(self):
        # A memory and a conversation are kept under the directory's path
        # with every character but a letter or a digit read as a dash, so
        # web.app and web-app are one there: the second is numbered.
        registry.sync()
        registry.claim("web.app", "web.app")
        self.assertEqual(registry.new_dir("web-app"), "web-app-2")
        self.assertEqual(registry.new_dir("web_app"), "web_app-2")
        self.assertEqual(registry.new_dir("WEB.APP"), "WEB.APP-2")
        self.assertEqual(registry.new_dir("webapp"), "webapp", "a name that reads apart is its own")
        registry.claim("web-app-2", "web-app")
        self.assertEqual(registry.new_dir("web_app"), "web_app-3", "and the number passes one alike it too")
        self.assertEqual(registry.new_dir("web.app.2"), "web.app.2-2")
        # A space's own key is made the same way.
        self.assertEqual(registry.claim_repos("web_app")["key"], "web_app-3")
        self.assertEqual((registry.alike("a.b/c_d"), registry.alike("A-B-C-D")), ("a-b-c-d", "a-b-c-d"))

    def test_shown_names_are_unique_among_live_repositories(self):
        registry.sync()
        (self.ws / "alpha-2").mkdir()
        self.assertEqual(registry.claim("alpha-2", "alpha")["name"], "alpha-2")
        (self.ws / "alpha-3").mkdir()
        self.assertEqual(registry.claim("alpha-3", "Alpha")["name"], "Alpha-3")
        self.assertIn("already a repository's name", registry.set_name("alpha-3", "ALPHA 2")["error"])
        self.assertEqual(registry.set_name("alpha-3", "Third")["name"], "Third")
        self.assertEqual(registry.label("alpha-3"), "Third")
        self.assertEqual(registry.resolve("Third"), "alpha-3")
        self.assertEqual(registry.resolve("alpha-3"), "alpha-3")
        self.assertEqual(registry.resolve("nope"), "")

    def test_a_project_is_named_by_its_id_too(self):
        registry.sync()
        pid = registry.pid("alpha")
        self.assertRegex(pid, r"^P\d+$")
        self.assertEqual(registry.resolve(pid), "alpha")
        self.assertEqual(registry.resolve(pid.lower()), "alpha")
        self.assertEqual(registry.resolve("P99999"), "")
        self.assertEqual(registry.pid("nope"), "")

    def test_a_restore_whose_name_was_taken_meanwhile_is_numbered(self):
        registry.sync()
        registry.mark("alpha", "trashed")
        (self.ws / "alpha-2").mkdir()
        registry.claim("alpha-2", "alpha")
        self.assertEqual(registry.label("alpha-2"), "alpha", "a trashed one does not block the name")
        registry.mark("alpha", "live")
        self.assertEqual(registry.label("alpha"), "alpha-2")

    def test_a_trashed_folder_moved_back_by_hand_is_live_and_one_made_beside_it_is_not(self):
        registry.sync()
        (self.ws / "alpha").rename(self.ws / ".trash" / "alpha")
        self.assertEqual(registry.sync()["projects"]["alpha"]["state"], "trashed")
        (self.ws / "alpha").mkdir()
        self.assertEqual(registry.sync()["projects"]["alpha"]["state"], "trashed",
                         "made by hand while the trashed one is in the trash: not it")
        (self.ws / "alpha").rmdir()
        (self.ws / ".trash" / "alpha").rename(self.ws / "alpha")
        self.assertEqual(registry.sync()["projects"]["alpha"]["state"], "live", "moved back: it")

    def test_names_follow_githubs_rules_for_a_repository(self):
        # a rename to "Tundra Lens" kept the space
        self.assertEqual(registry.clean_name("Tundra Lens"), "Tundra-Lens")
        self.assertEqual(registry.clean_name("  My   App\n\x07 "), "My-App")
        self.assertEqual(registry.clean_name("Clatter-Detector"), "Clatter-Detector")
        self.assertEqual(registry.clean_name("a__b.c"), "a__b.c")
        self.assertEqual(registry.clean_name("café crème!"), "caf-cr-me")
        self.assertEqual(registry.clean_name(".."), "")
        self.assertEqual(registry.clean_name("---"), "")
        self.assertEqual(len(registry.clean_name("x" * 200)), registry.NAME_MAX)
        self.assertEqual(registry.NAME_MAX, 100)
        registry.sync()
        self.assertEqual(registry.set_name("alpha", "Tundra Lens")["name"], "Tundra-Lens")

    def test_a_name_stored_before_the_rule_is_brought_to_it(self):
        registry.sync()
        d = json.loads(registry.FILE.read_text())
        d["projects"]["alpha"]["name"] = "Tundra Lens"
        registry.FILE.write_text(json.dumps(d))
        registry._cache.update(mtime=None, data=None)
        registry.sync()
        self.assertEqual(registry.label("alpha"), "Tundra-Lens")
        self.assertEqual(registry.resolve("Tundra-Lens"), "alpha")


if __name__ == "__main__":
    unittest.main()
