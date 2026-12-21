"""The configuration backed up and found again (backup.py): a
copy is the move's bundle sealed under the password's key, written to every
folder where copies go with the five newest kept, listed, found by a fresh
install, and restored through the move's gate; nothing without a password."""
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import backup   # noqa: E402
import move     # noqa: E402
import signing  # noqa: E402

# The state a copy is made at here: the oldest this build restores.
FLOOR = move.stateversion.SUPPORTED_FROM


def write_json(path, obj):
    import json
    Path(path).write_text(json.dumps(obj))


class Backup(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state = self.tmp / "config"
        self.pool = self.tmp / "mnt" / "tank"
        for d in (self.state / "logs", self.pool):
            d.mkdir(parents=True)
        (self.state / "users.json").write_text('{"users": {"ann": {}}}')
        (self.state / "logs" / "old.log").write_text("not copied")
        self.password = "correct horse battery"
        move.configure(state=self.state, workspace=self.tmp / "ws", secrets_dir="", write_json_fn=write_json,
                       seal_fn=signing.seal, open_fn=signing.open_with, state_version_fn=lambda: FLOOR, build_version_fn=lambda: "0.9.0",
                       install_key_fn=lambda: b"", store_paths_fn=lambda: {}, page_url_fn=lambda: "", node_ids_fn=lambda: [], bare_metal_fn=lambda: True)
        self.configure(self.state)

    def configure(self, state, password=None):
        backup.configure(state=state, bundle_fn=move.write_bundle, restore_fn=move.restore, manifest_fn=move.read_manifest,
                         password_fn=lambda: self.password if password is None else password,
                         dirs_fn=lambda: [str(self.tmp / "mnt" / "tank").replace(str(self.tmp), "", 1) and "/mnt/tank"],
                         version_fn=lambda: "0.9.0", state_version_fn=lambda: FLOOR, write_json_fn=write_json, host_fn=lambda: "nas")
        # The pool's folder is under /mnt in life; here it is the temp dir's, so where() is told by hand.
        backup.where = lambda: [state / "backup", backup.pool_dir(self.pool)]

    def test_a_copy_is_written_sealed_to_every_folder_and_the_newest_five_kept(self):
        r = backup.make("user:ann", "asked")
        self.assertTrue(r.get("ok"), r)
        self.assertEqual(len(r["where"]), 2)
        for d in (self.state / "backup", backup.pool_dir(self.pool)):
            files = list(d.glob("*.bbbackup"))
            self.assertEqual(len(files), 1, d)
            raw = files[0].read_bytes()
            self.assertTrue(raw.startswith(b"BBBACKUP1\n"))
            self.assertNotIn(b'"users"', raw, "sealed, not readable")
            self.assertNotIn(b"not copied", raw)
        for i in range(6):
            time.sleep(0.01)
            backup.make("user:ann", f"again {i}")
        self.assertEqual(len(list((self.state / "backup").glob("*.bbbackup"))), 5, "the five newest kept")
        st = backup.status()
        self.assertTrue(st["on"] and st["made_at"] and len(st["copies"]) == 10)
        self.assertEqual(st["copies"][0]["version"], "0.9.0")

    def test_a_folder_that_holds_no_mode_still_takes_its_copy(self):
        """Another machine's share shows every file with the mount's mode
        and refuses a change of it: the copy landed nowhere off the
        machine, refused at the chmod."""
        from unittest import mock
        with mock.patch.object(backup.os, "chmod", side_effect=PermissionError(1, "Operation not permitted")):
            r = backup.make("user:ann", "asked")
        self.assertTrue(r.get("ok"), r)
        self.assertEqual((len(r["where"]), r.get("failed") or []), (2, []))

    def test_nothing_is_written_without_a_password(self):
        self.configure(self.state, password="short")
        r = backup.make("user:ann")
        self.assertIn("no backup password", r.get("error", ""))
        self.assertFalse((self.state / "backup").exists())

    def test_a_fresh_install_finds_the_copy_on_its_disks_and_restores_it_under_the_password(self):
        backup.make("user:ann", "asked")
        found = backup.found([str(self.pool)])
        self.assertEqual(len(found), 1)
        self.assertEqual((found[0]["host"], found[0]["version"]), ("nas", "0.9.0"))
        fresh = self.tmp / "fresh" / "config"
        fresh.mkdir(parents=True)
        (fresh / "nothing.json").write_text("{}")
        r = backup.restore(found[0]["path"], "wrong password", state_dir=fresh, workspace_dir=self.tmp / "ws2", build_state_version=FLOOR)
        self.assertIn("did not open under that password", r.get("error", ""))
        r = backup.restore(found[0]["path"], self.password, state_dir=fresh, workspace_dir=self.tmp / "ws2", build_state_version=FLOOR)
        self.assertTrue(r.get("ok"), r)
        self.assertIn('"ann"', (fresh / "users.json").read_text())
        self.assertFalse((fresh / "logs" / "old.log").exists())
        r = backup.restore(found[0]["path"], self.password, state_dir=fresh, build_state_version=FLOOR - 1)
        self.assertIn("never lands on an older build", r.get("error", ""))
        # A move bundle is not a backup, and a backup takes no move token.
        self.assertIn("password, not a move token", move.restore(found[0]["path"], "tok", state_dir=fresh).get("error", ""))

    def test_a_copy_carries_the_install_key_and_the_restore_takes_it(self):
        # The key inside, sealed like the
        # rest, so the password alone brings back what the state keeps sealed.
        from unittest import mock
        key = b"k" * 32
        with mock.patch.object(move, "install_key", lambda: key):
            backup.make("user:ann", "asked")
        found = backup.found([str(self.pool)])
        self.assertTrue(found[0]["carries_key"] and backup.status()["copies"][0]["carries_key"])
        self.assertNotIn(key, Path(found[0]["path"]).read_bytes(), "sealed with the rest, never in the clear")
        fresh = self.tmp / "fresh" / "config"
        fresh.mkdir(parents=True)
        took = []
        with mock.patch.object(move, "install_landed_key", lambda k, d: took.append(bytes(k)) and ""):
            r = backup.restore(found[0]["path"], self.password, state_dir=fresh, workspace_dir=self.tmp / "ws2", build_state_version=FLOOR)
        self.assertTrue(r.get("ok"), r)
        self.assertEqual(took, [key], "the landing is handed the key the copy carried")

    def test_a_copy_from_an_install_with_no_key_says_it_carries_none(self):
        backup.make("user:ann", "asked")
        self.assertFalse(backup.found([str(self.pool)])[0]["carries_key"])

    def test_the_loop_copies_once_the_state_has_been_quiet(self):
        backup.make("user:ann", "asked")
        at = backup.status()["made_at"]
        changed, newest = backup._changed_since(at)
        self.assertFalse(changed, "nothing moved since")
        time.sleep(1.1)
        (self.state / "users.json").write_text('{"users": {"ann": {}, "bo": {}}}')
        changed, newest = backup._changed_since(at)
        self.assertTrue(changed and newest > at)
        (self.state / "logs" / "new.log").write_text("x")
        changed2, newest2 = backup._changed_since(newest)
        self.assertFalse(changed2, "a log is not a change")

    def test_a_database_written_all_day_does_not_keep_the_copy_from_being_taken(self):
        # Each node's hello writes its row twice a minute: counted with the
        # records, the state was never quiet and no copy was ever taken.
        backup.make("user:ann", "asked")
        at = backup.status()["made_at"]
        self.assertEqual(backup.due(at + 1), "")
        (self.state / "users.json").write_text('{"users": {"ann": {}, "bo": {}}}')
        changed_at = at + 100
        os.utime(self.state / "users.json", (changed_at, changed_at))
        later = changed_at + backup.QUIET_S + 5
        for name in ("aerieos.db", "aerieos.db-wal"):
            (self.state / name).write_bytes(b"x")
            os.utime(self.state / name, (later, later))             # written this very second
        self.assertEqual(backup._changed_since(at), (True, changed_at), "the newest record, not the database")
        self.assertEqual(backup.due(changed_at + 60), "", "the records are not quiet yet")
        self.assertEqual(backup.due(later), "the state changed")

    def test_a_state_that_is_never_quiet_is_still_copied_once_a_day(self):
        backup.make("user:ann", "asked")
        at = backup.status()["made_at"]
        # Only the database moved: state like the rest, copied within the day.
        (self.state / "aerieos.db").write_bytes(b"x")
        os.utime(self.state / "aerieos.db", (at + 50, at + 50))
        self.assertEqual(backup.due(at + 3600), "")
        self.assertEqual(backup.due(at + backup.AT_MOST_S), "the state changed, and the last copy was a day old")
        # A record written every minute, never quiet a quarter of an hour.
        (self.state / "aerieos.db").unlink()
        now = at + backup.AT_MOST_S + 30
        os.utime(self.state / "users.json", (now - 20, now - 20))
        self.assertEqual(backup.due(at + 3600), "")
        self.assertEqual(backup.due(now), "the state changed, and the last copy was a day old")
        # Nothing changed at all: no copy of the same state, however old the last.
        os.utime(self.state / "users.json", (at - 500, at - 500))
        self.assertEqual(backup.due(at + 10 * backup.AT_MOST_S), "")


if __name__ == "__main__":
    unittest.main()
