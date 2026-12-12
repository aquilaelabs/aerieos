"""The Windows companion holds a path coming down against what its copy has
already, not only against the paths that came with it: a name that differs
only by case from one kept is left out and said, whenever it arrives; a
name that changed only its case leaves and arrives under the new one,
whether the two rows come together or apart; a removal of a path left out
removes nothing; and a change the sync holds is not asked for in a spin."""
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(REPO, "scripts", "agent"))
sys.path.insert(0, os.path.join(REPO, "apps", "windows"))
from bbcompanion import core, names  # noqa: E402


def row(rel, gone=False):
    return [rel, "" if gone else "a" * 64, 3, 0, "", gone]


class Held(unittest.TestCase):
    def test_two_names_that_differ_by_case_are_one_file(self):
        kept, out = names.held(["Makefile", "makefile", "src/a.c", "CON.txt"])
        self.assertEqual(kept, {"Makefile", "src/a.c"})
        self.assertEqual(sorted(out), ["CON.txt", "makefile"])

    def test_a_name_is_held_against_what_the_copy_has(self):
        kept, out = names.held(["makefile", "Makefile", "b.txt"], have={"Makefile"})
        self.assertEqual(kept, {"Makefile", "b.txt"})
        self.assertIn("only Makefile is kept", out["makefile"])

    def test_a_path_that_is_leaving_stands_in_no_names_way(self):
        kept, out = names.held(["Readme.md"], have={"README.md"}, gone={"README.md"})
        self.assertEqual((kept, out), ({"Readme.md"}, {}))

    def test_two_folders_that_differ_by_case_are_one_folder(self):
        kept, out = names.held(["src/b.c", "Docs/a.md", "docs/b.md"], have={"Src/a.c"})
        self.assertEqual(kept, {"Docs/a.md"})
        self.assertIn("only what is under Src is kept", out["src/b.c"])
        self.assertIn("only what is under Docs is kept", out["docs/b.md"])


class Changes(unittest.TestCase):
    def setUp(self):
        self.door = core.DeviceDoor("http://127.0.0.1:9", "bbd_x", picked={"game": "/tmp/game"})
        self.have = {"Makefile", "README.md"}
        self.door.kept = lambda project: self.have

    def since(self, rows):
        with mock.patch.object(self.door.ctl, "call", lambda *a, **k: (200, {"rev": 2, "changes": rows})):
            st, r = self.door.call("sync", {"action": "since", "project": "game", "rev": 1})
        return [(x[0], x[5]) for x in r["changes"]]

    def test_a_name_that_arrives_alone_later_is_left_out_and_said(self):
        self.assertEqual(self.since([row("makefile"), row("new.txt")]), [("new.txt", False)])
        self.assertIn("only Makefile is kept", self.door.left_out["game"]["makefile"])

    def test_a_removal_of_a_path_left_out_removes_nothing(self):
        self.since([row("makefile")])
        self.assertEqual(self.since([row("makefile", gone=True)]), [])
        self.assertEqual(self.door.left_out["game"], {})

    def test_a_name_that_changed_only_its_case_leaves_first_and_arrives(self):
        self.assertEqual(self.since([row("Readme.md"), row("README.md", gone=True)]),
                         [("README.md", True), ("Readme.md", False)])
        self.assertEqual(self.door.left_out["game"], {})

    def test_the_same_with_its_two_rows_apart(self):
        self.assertEqual(self.since([row("Readme.md")]), [])
        self.assertIn("Readme.md", self.door.left_out["game"])
        self.assertEqual(self.since([row("README.md", gone=True)]), [("README.md", True), ("Readme.md", False)])
        self.assertEqual(self.door.left_out["game"], {})

    def test_what_the_first_copy_left_out_is_tried_again_too(self):
        rows = [row("README.md"), row("Makefile"), row("readme.md")]
        with mock.patch.object(self.door.ctl, "call", lambda *a, **k: (200, {"rev": 1, "files": rows})):
            st, r = self.door.call("sync", {"action": "state", "project": "game"})
        self.assertEqual([x[0] for x in r["files"]], ["README.md", "Makefile"])
        self.assertEqual(self.since([row("README.md", gone=True)]), [("README.md", True), ("readme.md", False)])


class Sync(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="compnames-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.top = os.path.join(self.tmp, "MyGame")
        os.makedirs(self.top)
        self.comp = core.Companion("http://127.0.0.1:9", "bbd_x", {"game": self.top}, os.path.join(self.tmp, "data"))
        self.sync = self.comp.sync
        self.sync.owner = lambda: None
        self.p = core._wssync.Project("game", os.path.join(self.tmp, "game.json"))
        self.sync.projects["game"] = self.p
        path = os.path.join(self.top, "Makefile")
        with open(path, "w") as f:
            f.write("all:\n")
        self.p.files["Makefile"] = [core._wssync.sha_file(path), *core._wssync.entry(path)]
        self.p.ready, self.p.rev = True, 1

    def test_the_copy_moves_on_past_a_name_it_cannot_hold(self):
        fetched = []
        answer = {"rev": 2, "changes": [row("makefile")]}
        for ro in (False, True):
            self.p.ro, self.p.rev = ro, 1
            with mock.patch.object(self.comp.door.ctl, "call", lambda *a, **k: (200, dict(answer))), \
                    mock.patch.object(self.comp.door.ctl, "fetch", lambda *a, **k: fetched.append(a) or (200, "")):
                self.sync.pull(self.p, self.top)
            self.assertEqual((self.p.rev, self.p.error, fetched), (2, "", []))
            self.assertEqual(os.listdir(self.top), ["Makefile"])
            with open(os.path.join(self.top, "Makefile")) as f:
                self.assertEqual(f.read(), "all:\n")
        self.assertEqual(list(self.comp.door.left_out["game"]), ["makefile"])

    def test_a_change_the_sync_holds_is_not_asked_for_in_a_spin(self):
        asked = []

        def call(verb, body=None, timeout=30, **_):
            asked.append(body)
            return 200, {"rev": 2, "changes": [row("held.txt")]}
        with mock.patch.object(self.comp.door.ctl, "call", call), mock.patch.object(core, "POLL_HELD", 0.3):
            t = threading.Thread(target=self.comp._poll, args=("game",), daemon=True)
            t.start()
            time.sleep(0.75)
            self.comp.stop()
            t.join(2)
        self.assertFalse(t.is_alive())
        self.assertLessEqual(len(asked), 4, "asked once a hold, not as fast as it is answered")
        self.assertGreaterEqual(len(asked), 2)

    def test_the_poll_asks_again_as_soon_as_the_sync_has_moved(self):
        asked = []

        def call(verb, body=None, timeout=30, **_):
            asked.append(body["rev"])
            if len(asked) == 1:
                self.p.rev = 2            # the sync took the change at once
                return 200, {"rev": 2, "changes": [row("a.txt")]}
            self.comp.stop()
            return 200, {"rev": 2, "changes": []}
        began = time.monotonic()
        with mock.patch.object(self.comp.door.ctl, "call", call):
            self.comp._poll("game")
        self.assertEqual(asked, [1, 2])
        self.assertLess(time.monotonic() - began, 5)


if __name__ == "__main__":
    unittest.main()
