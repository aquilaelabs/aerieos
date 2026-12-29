"""/config's state version: a fresh /config is stamped, one newer
than the build or older than it migrates from is refused in one sentence,
one about to move is copied first (the newest three kept, what grows left
out), and the numbered migrations past the stamp run once, in order, each
stamped as it lands."""
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import stateversion as sv  # noqa: E402


def write_json(p, d, mode=0o644):
    with open(p, "w") as f:
        json.dump(d, f)


class Gate(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.state, True)
        self.cur = sv.current()

    def stamp(self, n, by="9.9.9"):
        (self.state / "state.json").write_text(json.dumps({"state": n, "by": by}))

    def lived_in(self):
        (self.state / "users.json").write_text('{"users": {}}')
        (self.state / "logs").mkdir()
        (self.state / "logs" / "dashboard.log").write_text("big\n")
        (self.state / "wiki" / "alpha").mkdir(parents=True)
        (self.state / "wiki" / "alpha" / "Home.md").write_text("# Home\n")
        (self.state / "roadmap.json.lock").write_text("")
        db = sqlite3.connect(self.state / "aerieos.db")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE t (x)")
        db.execute("INSERT INTO t VALUES (7)")
        db.commit()
        return db

    def test_this_build_writes_its_newest_migration(self):
        ms = sv.migrations()
        self.assertEqual(self.cur, ms[-1][0] if ms else sv.SUPPORTED_FROM)
        self.assertLessEqual(sv.SUPPORTED_FROM, self.cur)
        self.assertEqual([n for n, _ in ms if n <= sv.SUPPORTED_FROM], [], "a migration at or under the floor never runs")

    def test_with_no_migration_past_the_floor_the_floor_is_the_state(self):
        # A tree whose migrations were all folded into the floor still
        # writes a state, the floor's, and the next migration is one past it.
        with tempfile.TemporaryDirectory() as d, mock.patch.object(sv, "MIGRATIONS", Path(d)):
            self.assertEqual(sv.migrations(), [])
            self.assertEqual(sv.current(), sv.SUPPORTED_FROM)
            (Path(d) / f"{sv.SUPPORTED_FROM + 1:04d}_next.py").write_text("def run(ctx):\n    pass\n")
            self.assertEqual(sv.current(), sv.SUPPORTED_FROM + 1)

    def test_a_fresh_config_is_stamped_current_with_nothing_copied(self):
        self.assertEqual(sv.gate(self.state, "0.5.0"), self.cur)
        self.assertEqual(sv.read(self.state), (self.cur, "0.5.0"))
        self.assertFalse((self.state / "backups").exists())

    def a_migration_ahead(self):
        """A tree with one migration past the floor, so a /config at the
        floor is a step behind it."""
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        (d / f"{sv.SUPPORTED_FROM + 1:04d}_next.py").write_text("def run(ctx):\n    pass\n")
        held = mock.patch.object(sv, "MIGRATIONS", d)
        held.start()
        self.addCleanup(held.stop)
        self.cur = sv.current()
        self.assertEqual(self.cur, sv.SUPPORTED_FROM + 1)

    def test_a_config_a_step_behind_is_copied_before_it_moves(self):
        self.a_migration_ahead()
        db = self.lived_in()
        self.addCleanup(db.close)
        self.stamp(self.cur - 1, "0.8.0")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(sv.gate(self.state, "0.9.0"), self.cur - 1)
        dest = self.state / "backups" / "before-0.9.0"
        self.assertTrue((dest / "users.json").is_file())
        self.assertTrue((dest / "wiki" / "alpha" / "Home.md").is_file(), "the wiki is state")
        self.assertFalse((dest / "logs").exists(), "logs are not")
        self.assertFalse((dest / "roadmap.json.lock").exists())
        self.assertFalse((dest / "backups").exists())
        got = sqlite3.connect(dest / "aerieos.db").execute("SELECT x FROM t").fetchall()
        self.assertEqual(got, [(7,)], "the database copied whole, its WAL folded in")
        self.assertEqual(sv.read(self.state), (self.cur - 1, "0.8.0"), "the stamp moves when the migrations have run")

    def test_a_second_try_keeps_the_first_copy(self):
        self.a_migration_ahead()
        self.lived_in().close()
        self.stamp(self.cur - 1, "0.8.0")
        with redirect_stdout(io.StringIO()):
            sv.gate(self.state, "0.9.0")
            (self.state / "users.json").write_text('{"half": "migrated"}')
            sv.gate(self.state, "0.9.0")
        self.assertEqual((self.state / "backups" / "before-0.9.0" / "users.json").read_text(), '{"users": {}}')

    def test_a_copy_put_back_is_used_once(self):
        # The copy goes with what it replaced, so a later start of that
        # version copies afresh rather than reusing the first try's.
        (self.state / "users.json").write_text('{"v": "old"}')
        sv.backup(self.state, "0.9.0")
        (self.state / "users.json").write_text('{"v": "migrated"}')
        aside = sv.restore(self.state, "0.9.0")
        self.assertEqual((self.state / "users.json").read_text(), '{"v": "old"}')
        self.assertEqual((Path(aside) / "users.json").read_text(), '{"v": "migrated"}', "what it held, kept")
        self.assertFalse((self.state / "backups" / "before-0.9.0").exists())
        self.assertTrue((Path(aside) / "used-before-0.9.0").is_dir())
        (self.state / "users.json").write_text('{"v": "a week on"}')
        sv.backup(self.state, "0.9.0")
        self.assertEqual((self.state / "backups" / "before-0.9.0" / "users.json").read_text(), '{"v": "a week on"}')

    def test_a_restore_that_fails_leaves_the_state_as_it_was(self):
        (self.state / "users.json").write_text('{"v": "old"}')
        (self.state / "roadmap.json").write_text('{"r": "old"}')
        sv.backup(self.state, "0.9.0")
        (self.state / "users.json").write_text('{"v": "migrated"}')
        (self.state / "roadmap.json").write_text('{"r": "migrated"}')
        real, calls = os.replace, []

        def flaky(a, b):
            calls.append(a)
            if len(calls) == 4:
                raise OSError(28, "No space left on device")
            return real(a, b)
        with mock.patch.object(sv.os, "replace", flaky), self.assertRaises(OSError):
            sv.restore(self.state, "0.9.0")
        self.assertEqual((self.state / "users.json").read_text(), '{"v": "migrated"}')
        self.assertEqual((self.state / "roadmap.json").read_text(), '{"r": "migrated"}')
        self.assertTrue((self.state / "backups" / "before-0.9.0" / "users.json").is_file(), "the copy is still there to try again")

    def test_the_newest_three_copies_are_kept(self):
        (self.state / "users.json").write_text("{}")
        for i, v in enumerate(("0.5.0", "0.5.1", "0.5.2", "0.6.0")):
            sv.backup(self.state, v)
            os.utime(self.state / "backups" / f"before-{v}", (1000 + i, 1000 + i))
        self.assertEqual(sorted(p.name for p in (self.state / "backups").iterdir()),
                         ["before-0.5.1", "before-0.5.2", "before-0.6.0"])

    def test_a_newer_config_is_refused_naming_the_copy_to_restore(self):
        (self.state / "users.json").write_text("{}")
        self.stamp(self.cur, "0.5.0")
        sv.backup(self.state, "0.9.0")
        self.stamp(self.cur + 1, "0.9.0")
        why = sv.refusal(self.state, "0.5.0")
        self.assertIn("Downgrades are not supported", why)
        self.assertIn("0.9.0", why)
        self.assertIn(str(self.state / "backups" / "before-0.9.0"), why)
        # Never told to copy the folder over /config: the copy holds no
        # install key, and the command named does the swap whole.
        self.assertNotIn(f"over {self.state}", why)
        self.assertIn(f"stateversion.py back {self.state}", why)
        self.assertNotIn("—", why)
        err = io.StringIO()
        with mock.patch.object(sys, "stderr", err), self.assertRaises(SystemExit) as cm:
            sv.gate(self.state, "0.5.0")
        self.assertEqual(cm.exception.code, 78)
        self.assertIn("will not start", err.getvalue())
        self.assertEqual(sv.read(self.state)[0], self.cur + 1, "nothing written")

    def test_the_oldest_release_an_install_updates_from_is_said_one_way(self):
        root = Path(__file__).resolve().parents[3]
        rel = sv.SUPPORTED_RELEASE
        self.assertRegex(rel, r"^\d+\.\d+\.\d+(-[a-z][a-z0-9]*\.\d+)?$")
        for page in ("docs/versions.md", "docs/install.md"):
            self.assertIn(rel, (root / page).read_text(), f"{page} names the floor's release")
        # ...and no page names another dev build as the oldest.
        import re
        said = set(re.findall(r"0\.9\.0-dev\.\d+", (root / "docs" / "install.md").read_text().split("**What is supported:**", 1)[1].split("\n\n", 2)[1]))
        self.assertEqual(said, {rel})
        self.assertIn("SUPPORTED_RELEASE", (root / "scripts" / "dashboard" / "test" / "agent.mjs").read_text(), "the released-agents suite starts from it")

    def test_nothing_older_than_the_floor_starts_and_it_says_to_install_fresh(self):
        self.stamp(sv.SUPPORTED_FROM, "0.9.0")
        self.assertEqual(sv.refusal(self.state, "0.9.0"), "", "the floor is what the controller moving over holds")
        for n, by in ((sv.SUPPORTED_FROM - 1, "0.9.0-dev.5641"), (2, "0.6.0"), (0, "")):
            self.stamp(n, by)
            why = sv.refusal(self.state, "0.9.0")
            self.assertIn("install fresh", why)
            self.assertIn(f"AerieOS {by}" if by else "an older build", why)
            # One sentence, with nothing to type in it.
            self.assertEqual(why.count(". "), 0, why)
            self.assertTrue(why.endswith("with a new /config."), why)
        (self.state / "state.json").unlink()
        self.lived_in().close()
        # A lived-in /config whose stamp is gone is not told to start over:
        # the stamp may only be lost, and the copies kept are named.
        why = sv.refusal(self.state, "0.9.0")
        self.assertNotIn("install fresh", why)
        self.assertIn("its stamp (state.json) is missing", why)
        self.assertIn(f"restore {self.state} from your own backup", why)
        kept = self.state / sv.BACKUPS / "before-0.9.0-dev.7000"
        kept.mkdir(parents=True)
        self.assertIn(f"restore {self.state} from your own backup", sv.refusal(self.state, "0.9.0"),
                      "a copy that holds no state this build reads is not named")
        (kept / "state.json").write_text(json.dumps({"state": self.cur, "by": "0.9.0"}))
        self.assertIn(f"put back {kept}, the copy kept from before the update", sv.refusal(self.state, "0.9.0"))
        self.assertNotIn(f"over {self.state}", sv.refusal(self.state, "0.9.0"))
        self.assertEqual(sv.refusal(self.state, "0.9.0").count(". "), 0, "one sentence")
        shutil.rmtree(self.state / sv.BACKUPS)
        with mock.patch.object(sv, "SUPPORTED_FROM", 0):
            self.assertEqual(sv.refusal(self.state, "0.5.0"), "", "a build with no floor migrates from 0")

    def copy(self, name, n, by, at):
        d = self.state / sv.BACKUPS / name
        d.mkdir(parents=True)
        (d / "state.json").write_text(json.dumps({"state": n, "by": by}))
        (d / "users.json").write_text(json.dumps({"from": name}))
        os.utime(d, (at, at))
        return d

    def test_the_copy_named_is_the_one_this_build_reads_not_the_newest(self):
        (self.state / "users.json").write_text('{"from": "now"}')
        self.stamp(self.cur + 2, "0.9.2")
        mine = self.copy("before-0.9.1", self.cur, "0.9.0", 1000)
        newest = self.copy("before-0.9.2", self.cur + 1, "0.9.1", 2000)
        self.assertEqual(sv.copy_for(self.state, "0.9.0"), mine, "the newest holds a state this build refuses too")
        why = sv.refusal(self.state, "0.9.0")
        self.assertIn(str(mine), why)
        self.assertNotIn(str(newest), why)
        # Of two it reads, the one this very build wrote; else the higher state.
        older = self.copy("before-0.9.0", self.cur, "0.8.9", 3000)
        self.assertEqual(sv.copy_for(self.state, "0.9.0"), mine)
        self.assertEqual(sv.copy_for(self.state, "0.8.8"), older, "equals: the newest")
        # None it reads: none is named.
        with mock.patch.object(sv, "current", lambda: sv.SUPPORTED_FROM - 1):
            self.assertIsNone(sv.copy_for(self.state, "0.1.0"))

    def test_back_puts_the_matching_copy_back_and_leaves_the_install_key(self):
        (self.state / "users.json").write_text('{"from": "now"}')
        (self.state / ".install-key").write_text("the key\n")
        (self.state / "logs").mkdir()
        self.stamp(self.cur + 1, "0.9.1")
        mine = self.copy("before-0.9.1", self.cur, "0.9.0", 1000)
        with mock.patch.object(sv, "build_version", lambda: "0.9.0"):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(sv.main(["back", str(self.state)]), 0)
            self.assertIn("is back to before-0.9.1", out.getvalue())
            self.assertIn("The install key was not in the copy and stays where it is", out.getvalue())
            self.assertEqual(sv.refusal(self.state), "", "the build starts on it now")
            self.assertEqual(json.loads((self.state / "users.json").read_text()), {"from": "before-0.9.1"})
            self.assertEqual((self.state / ".install-key").read_text(), "the key\n", "the key is where it was")
            self.assertTrue((self.state / "logs").is_dir())
            self.assertFalse(mine.exists(), "the copy is used once")
            aside = [d for d in (self.state / sv.BACKUPS).iterdir() if d.name.startswith("rolled-back-")]
            self.assertEqual(json.loads((aside[0] / "users.json").read_text()), {"from": "now"}, "what it held is kept")
            # Nothing to put back now, and it says so.
            err = io.StringIO()
            with mock.patch.object(sys, "stderr", err):
                self.assertEqual(sv.main(["back", str(self.state)]), 1)
            self.assertIn("nothing to put back", err.getvalue())

    def test_back_refuses_while_a_controller_runs_and_with_no_copy(self):
        import fcntl
        (self.state / "users.json").write_text("{}")
        self.stamp(self.cur + 1, "0.9.1")
        with self.assertRaises(ValueError) as e:
            sv.back(self.state, "0.9.0")
        self.assertIn("there is no copy", str(e.exception))
        self.copy("before-0.9.1", self.cur, "0.9.0", 1000)
        with open(self.state / ".server.lock", "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            with self.assertRaises(ValueError) as e:
                sv.back(self.state, "0.9.0")
            self.assertIn("a controller is running", str(e.exception))
        self.assertEqual(sv.read(self.state)[0], self.cur + 1, "nothing moved")

    def test_an_unreadable_stamp_is_refused_rather_than_guessed(self):
        (self.state / "state.json").write_text("{nope")
        self.assertIn("cannot be read", sv.refusal(self.state, "0.5.0"))
        (self.state / "state.json").write_text('{"state": "1"}')
        self.assertIn("no state number", sv.refusal(self.state, "0.5.0"))

    def test_the_entrypoint_check_says_the_same(self):
        self.stamp(self.cur + 5)
        err = io.StringIO()
        with mock.patch.object(sys, "stderr", err):
            self.assertEqual(sv.main(["check", str(self.state)]), 78)
        self.assertIn("Downgrades are not supported", err.getvalue())
        self.stamp(self.cur)
        self.assertEqual(sv.main(["check", str(self.state)]), 0)


class ClaimFromAShell(unittest.TestCase):
    """The owner made from a shell on a new install, before its first
    start, leaves a stamped store, which that start takes as its own."""
    def test_a_claim_on_a_fresh_store_stamps_it(self):
        import subprocess
        here = Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, DASHBOARD_STATE=d, AERIE_USERS_PW="longenough1")
            r = subprocess.run([sys.executable, str(here.parent / "lib" / "users-verbs.py"), "claim", str(here / "users.py"), "owner1"],
                               env=env, capture_output=True, text=True, check=False)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(sv.read(d)[0], sv.current())
            self.assertEqual(sv.refusal(d, "0.9.0"), "")


class Migrate(unittest.TestCase):
    """The runner, over a directory of migrations of the test's own."""
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        self.mig = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.state, True)
        self.addCleanup(shutil.rmtree, self.mig, True)
        for n, body in ((1, "ctx['ran'].append(1)"), (2, "ctx['ran'].append(2)"),
                        (3, "ctx['ran'].append(3)\n    if ctx.get('fail'): raise ValueError('no')")):
            (self.mig / f"{n:04d}_m.py").write_text(f"def run(ctx):\n    {body}\n")
        patch = mock.patch.object(sv, "MIGRATIONS", self.mig)
        patch.start()
        self.addCleanup(patch.stop)
        # The runner's own behavior, below any floor a build sets.
        floor = mock.patch.object(sv, "SUPPORTED_FROM", 0)
        floor.start()
        self.addCleanup(floor.stop)
        (self.state / "users.json").write_text("{}")

    def test_each_runs_once_in_order_and_is_stamped(self):
        ctx = {"ran": []}
        with redirect_stdout(io.StringIO()):
            self.assertEqual(sv.migrate(self.state, ctx, "0.6.0"), [1, 2, 3])
            self.assertEqual(sv.migrate(self.state, ctx, "0.6.0"), [])
        self.assertEqual(ctx["ran"], [1, 2, 3])
        self.assertEqual(sv.read(self.state), (3, "0.6.0"))

    def test_a_schema_change_runs_in_the_one_sequence_and_on_a_fresh_install_alone_of_the_two_kinds(self):
        # statemigrations/ holds the database's changes too, numbered
        # with /config's; a fresh /config runs the schema files and no .py.
        (self.mig / "0004_add_t.sql").write_text("CREATE TABLE t (x INTEGER);\n")
        (self.mig / "0005_m.py").write_text("def run(ctx):\n    ctx['ran'].append(5)\n")
        ctx = {"ran": [], "sql": lambda text, num, name: ctx["ran"].append((text.split()[2], num, name)[0])}
        with redirect_stdout(io.StringIO()):
            self.assertEqual(sv.migrate(self.state, ctx, "0.6.0"), [1, 2, 3, 4, 5])
        self.assertEqual(ctx["ran"], [1, 2, 3, "t", 5])
        self.assertEqual(sv.read(self.state), (5, "0.6.0"))
        fresh = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, fresh, True)
        ctx2 = {"ran": [], "sql": lambda text, num, name: ctx2["ran"].append((text.split()[2], num, name)[0])}
        sv._COPY.pop("fresh", None)
        with redirect_stdout(io.StringIO()):
            sv.gate(fresh, "0.6.0")
            self.assertEqual(sv.migrate(fresh, ctx2, "0.6.0"), [4])
        sv._COPY.pop("fresh", None)
        self.assertEqual(ctx2["ran"], ["t"], "the schema made, and nothing of /config's moved")
        self.assertEqual(sv.read(fresh), (5, "0.6.0"), "the stamp stays where the fresh install put it")

    def test_a_first_start_that_ended_before_its_schema_files_ran_runs_them_at_the_next(self):
        """The stamp is written before the database has its schema files. A
        first start that ended between the two left a stamp at the newest
        state, and every later start read it as nothing to do."""
        (self.mig / "0004_add_t.sql").write_text("CREATE TABLE t (x INTEGER);\n")
        (self.mig / "0005_add_u.sql").write_text("CREATE TABLE u (x INTEGER);\n")
        fresh = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, fresh, True)
        self.addCleanup(sv._COPY.pop, "fresh", None)
        had = set()
        ctx = {"ran": [], "sql": lambda text, num, name: (ctx["ran"].append(num), had.add(num)), "sql_applied": lambda: had}
        sv._COPY.pop("fresh", None)
        with redirect_stdout(io.StringIO()):
            sv.gate(fresh, "0.6.0")
        self.assertTrue((fresh / sv.FRESH_FILE).exists())
        self.assertFalse(sv.used(fresh), "the mark is no record: the folder is still a new one")
        # The process ends here. The next start: the stamp says 5 already,
        # and one of the two files had landed before the end.
        sv._COPY.pop("fresh", None)
        had.add(4)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(sv.gate(fresh, "0.6.0"), 5)
            self.assertEqual(sv.migrate(fresh, ctx, "0.6.0"), [5])
        self.assertEqual(ctx["ran"], [5], "the file the database lacks, once")
        self.assertFalse((fresh / sv.FRESH_FILE).exists())
        # And the start after that has nothing to run.
        with redirect_stdout(io.StringIO()):
            sv.gate(fresh, "0.6.0")
            self.assertEqual(sv.migrate(fresh, ctx, "0.6.0"), [])

    def listing(self):
        """Everything in the state but what a copy leaves where it is."""
        return {str(p.relative_to(self.state)): p.read_bytes() for p in sorted(self.state.rglob("*"))
                if p.is_file() and not sv._skipped(p.relative_to(self.state).parts[0])}

    def test_a_failure_puts_the_state_back_and_stops_the_start(self):
        # It went on, the new build running on state
        # half changed, with one line in the log.
        (self.state / "state.json").write_text('{"state": 1, "by": "0.5.0"}')
        (self.state / "roadmap.json").write_text('{"items": [1, 2, 3]}')
        before = self.listing()
        ctx = {"ran": [], "fail": True}
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), mock.patch.object(sv.sys, "stderr", err):
            sv.gate(self.state, "0.6.0")
            # What a migration that landed and one that failed half-way both left.
            (self.state / "roadmap.json").write_text('{"items": "half changed"}')
            with self.assertRaises(SystemExit) as e:
                sv.migrate(self.state, ctx)
        self.assertEqual(e.exception.code, 78)
        self.assertEqual(ctx["ran"], [2, 3], "2 landed, 3 failed")
        self.assertEqual(self.listing(), before, "the stamp and every file as before the update")
        self.assertEqual(sv.read(self.state), (1, "0.5.0"))
        note = (self.state / sv.FAILED_FILE).read_text()
        self.assertTrue(note.startswith("build 0.6.0\n"))
        self.assertIn("its migration 0003_m.py failed (ValueError: no)", note)
        self.assertIn("the 1 migration(s) before it were undone with it", note)
        self.assertIn("AerieOS 0.6.0 will not start", err.getvalue())
        self.assertIn("Start the release this /config ran before, AerieOS 0.5.0.", err.getvalue())
        self.assertIn("Start the release this /config ran before, AerieOS 0.5.0, or,", sv.wont_start(self.state, "0.6.0"))
        # What the failed start left is kept aside, never deleted.
        aside = [d for d in (self.state / "backups").iterdir() if d.name.startswith("rolled-back-")]
        self.assertEqual(len(aside), 1)
        self.assertEqual((aside[0] / "roadmap.json").read_text(), '{"items": "half changed"}')

        # The same build again: said again, nothing copied, nothing run.
        folders = sorted(p.name for p in (self.state / "backups").iterdir())
        err = io.StringIO()
        with mock.patch.object(sv.sys, "stderr", err), self.assertRaises(SystemExit) as e:
            sv.gate(self.state, "0.6.0")
        self.assertEqual(e.exception.code, 78)
        self.assertIn("It is not tried again by itself", err.getvalue())
        self.assertEqual(sorted(p.name for p in (self.state / "backups").iterdir()), folders)
        self.assertEqual(ctx["ran"], [2, 3])
        # ...and the boot's own question, and the supervisor's before it
        # starts the dashboard again, are answered the same: the container
        # stops with the sentence where it kept starting a server that ended.
        self.assertIn("It is not tried again by itself", sv.wont_start(self.state, "0.6.0"))
        self.assertEqual(sv.wont_start(self.state, "0.6.1"), "")
        with mock.patch.object(sv, "build_version", lambda: "0.6.0"), mock.patch.object(sv.sys, "stderr", io.StringIO()):
            self.assertEqual(sv.main(["check", str(self.state)]), 78)
        with mock.patch.object(sv, "build_version", lambda: "0.6.1"):
            self.assertEqual(sv.main(["check", str(self.state)]), 0)
        with open(os.path.join(os.path.dirname(os.path.abspath(sv.__file__)), "..", "supervisor.sh"), encoding="utf-8") as f:
            sup = f.read()
        self.assertLess(sup.index("stateversion.py check"), sup.index("starting it again"),
                        "the supervisor asks before it starts the dashboard again")

        # Another build is not held by it, and one that migrates clean takes the note away.
        ctx = {"ran": []}
        with redirect_stdout(io.StringIO()):
            sv.gate(self.state, "0.6.1")
            self.assertEqual(sv.migrate(self.state, ctx), [2, 3])
        self.assertFalse((self.state / sv.FAILED_FILE).exists())
        self.assertEqual(sv.read(self.state)[0], 3)

    def test_the_cause_fixed_and_the_note_removed_it_is_tried_again(self):
        (self.state / "state.json").write_text('{"state": 2, "by": "0.5.0"}')
        ctx = {"ran": [], "fail": True}
        with redirect_stdout(io.StringIO()), mock.patch.object(sv.sys, "stderr", io.StringIO()):
            sv.gate(self.state, "0.6.0")
            with self.assertRaises(SystemExit):
                sv.migrate(self.state, ctx)
        (self.state / sv.FAILED_FILE).unlink()
        ctx = {"ran": []}
        with redirect_stdout(io.StringIO()):
            sv.gate(self.state, "0.6.0")
            self.assertEqual(sv.migrate(self.state, ctx), [3])

    def test_a_build_of_the_same_name_that_migrates_again_takes_a_copy_of_its_own(self):
        # A dev build made twice from one commit, the second with a migration
        # more, which fails: what comes back is the state from just before
        # it, never the copy the first one took before its own migration.
        (self.state / "state.json").write_text('{"state": 2, "by": "0.5.0"}')
        ctx = {"ran": []}
        with redirect_stdout(io.StringIO()):
            sv.gate(self.state, "0.6.0")
            self.assertEqual(sv.migrate(self.state, ctx), [3])
        first = self.state / "backups" / "before-0.6.0"
        self.assertTrue((first / sv.LANDED).exists(), "the copy is marked: its update landed")
        (self.state / "roadmap.json").write_text('{"items": "written since the first update"}')
        (self.state / "state.json").write_text('{"state": 2, "by": "0.6.0"}')      # as if one more were to run
        ctx = {"ran": [], "fail": True}
        with redirect_stdout(io.StringIO()), mock.patch.object(sv.sys, "stderr", io.StringIO()):
            sv.gate(self.state, "0.6.0")
            with self.assertRaises(SystemExit):
                sv.migrate(self.state, ctx)
        self.assertEqual((self.state / "roadmap.json").read_text(), '{"items": "written since the first update"}')
        self.assertFalse((self.state / sv.LANDED).exists(), "the mark is the copy's, never the state's")
        kept = [d.name for d in (self.state / "backups").iterdir() if d.name.startswith("before-0.6.0~")]
        self.assertEqual(len(kept), 1, "and the first copy is still there, under a name of its own")

    def test_with_no_copy_to_put_back_it_goes_on_and_says_so(self):
        # Never the case after gate(), which takes the copy or holds every
        # migration: kept for a caller that runs them without it.
        (self.state / "state.json").write_text('{"state": 1}')
        ctx = {"ran": [], "fail": True}
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), mock.patch.object(sv.sys, "stderr", err), \
                mock.patch.dict(sv._COPY, {"version": ""}):
            self.assertEqual(sv.migrate(self.state, ctx, "0.6.0"), [2])
        self.assertIn("could not be put back as it was", err.getvalue())
        self.assertEqual(sv.read(self.state)[0], 2)
        self.assertIn("0003_m.py failed", (self.state / sv.HELD_FILE).read_text())

    def test_no_copy_no_migration(self):
        with mock.patch.object(sv, "backup", side_effect=OSError("disk full")), \
                mock.patch.object(sv, "HELD", ""), redirect_stdout(io.StringIO()):
            sv.gate(self.state, "0.6.0")
            self.assertIn("disk full", sv.HELD)
            self.assertEqual(sv.migrate(self.state, {"ran": []}), [])
        self.assertEqual(sv.read(self.state), (None, ""))
        # Said where aerie doctor reads it, and cleared once nothing is held.
        self.assertIn("disk full", (self.state / sv.HELD_FILE).read_text())
        with mock.patch.object(sv, "HELD", ""), redirect_stdout(io.StringIO()):
            sv.gate(self.state, "0.6.0")
        self.assertFalse((self.state / sv.HELD_FILE).exists())

    @unittest.skipIf(os.geteuid() == 0, "root reads everything")
    def test_what_it_cannot_read_does_not_hold_the_upgrade(self):
        # The root-only runner-tokens volume stopped every upgrade.
        (self.state / "users.json").write_text('{"users": {}}')
        (self.state / "wiki" / "alpha").mkdir(parents=True)
        rt = self.state / "runner-tokens"
        rt.mkdir()
        (rt / "n_1").write_text("secret")
        rt.chmod(0)
        secret = self.state / "wiki" / "alpha" / "hidden.md"
        secret.write_text("no")
        secret.chmod(0)
        self.addCleanup(rt.chmod, 0o700)
        with redirect_stdout(io.StringIO()) as out:
            sv.gate(self.state, "0.5.0")
        dest = self.state / "backups" / "before-0.5.0"
        self.assertTrue((dest / "users.json").is_file(), out.getvalue())
        self.assertFalse((dest / "runner-tokens").exists(), "its own volume, not copied")
        self.assertIn("wiki/alpha/hidden.md", (dest / "NOT-COPIED.txt").read_text())
        self.assertEqual(sv.HELD, "")


class Release(unittest.TestCase):
    """aerie version release, and the Artifacts view's Release, refuse a
    version with no snapshot where the tree keeps them."""
    def test_a_tree_that_keeps_snapshots_needs_this_ones(self):
        import version
        tree = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tree, True)
        with mock.patch.object(version, "root", lambda _p: tree):
            self.assertEqual(version.no_upgrade_snapshot("p", "", "0.5.0"), "", "a tree that keeps none")
            snaps = tree / "kept" / "snapshots"
            (snaps / "0.4.0").mkdir(parents=True)
            # A folder is held to nothing by its name: the repository says
            # it keeps them, and where (.aerie/release.json).
            (tree / "scripts" / "dashboard" / "test" / "upgrade" / "0.4.0").mkdir(parents=True)
            self.assertEqual(version.no_upgrade_snapshot("p", "", "0.5.0"), "", "a folder of the same name asks for nothing")
            (tree / ".aerie").mkdir()
            (tree / ".aerie" / "release.json").write_text('{"upgrade_snapshots": "kept/snapshots"}')
            self.assertIn("tools/upgrade-snapshot.py", version.no_upgrade_snapshot("p", "", "0.5.0"))
            self.assertIn("kept/snapshots/0.5.0/", version.no_upgrade_snapshot("p", "", "0.5.0"))
            (snaps / "0.5.0").mkdir()
            (snaps / "0.5.0" / "manifest.json").write_text("{}")
            self.assertEqual(version.no_upgrade_snapshot("p", "", "0.5.0"), "")
            self.assertIn("0.5.1", version.no_upgrade_snapshot("p", "", "0.5.1"))
            self.assertEqual(version.no_upgrade_snapshot("p", "android", "0.5.1"), "", "a component is its own")

    def test_and_one_taken_at_the_releases_own_state(self):
        import version
        tree = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tree, True)
        (tree / "scripts" / "dashboard" / "statemigrations").mkdir(parents=True)
        for n in (19, 20, 21):
            (tree / "scripts" / "dashboard" / "statemigrations" / f"{n:04d}_m.py").write_text("def run(ctx): pass\n")
        snap = tree / "scripts" / "dashboard" / "test" / "upgrade" / "0.9.0"
        snap.mkdir(parents=True)
        (tree / ".aerie").mkdir()
        (tree / ".aerie" / "release.json").write_text('{"upgrade_snapshots": "scripts/dashboard/test/upgrade"}')
        with mock.patch.object(version, "root", lambda _p: tree):
            (snap / "manifest.json").write_text('{"state": 19, "version": "0.9.0"}')
            said = version.no_upgrade_snapshot("p", "", "0.9.0")
            self.assertIn("was taken at state 19 and this tree is at 21", said)
            self.assertIn("tools/upgrade-snapshot.py again", said)
            (snap / "manifest.json").write_text('{"state": 21, "version": "0.9.0"}')
            self.assertEqual(version.no_upgrade_snapshot("p", "", "0.9.0"), "")
            # A manifest from before it carried its state is taken as it was.
            (snap / "manifest.json").write_text("{}")
            self.assertEqual(version.no_upgrade_snapshot("p", "", "0.9.0"), "")

    def test_a_snapshot_taken_again_keeps_the_older_one_beside_it(self):
        import importlib.util
        import stateversion
        spec = importlib.util.spec_from_file_location(
            "upgrade_snapshot", Path(__file__).resolve().parents[3] / "tools" / "upgrade-snapshot.py")
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        top = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, top, True)
        out = top / "0.9.0"
        now = stateversion.current()
        no, yes = (lambda v: False), (lambda v: True)
        self.assertIsNone(tool.older_state(out, "0.9.0", no), "none there")
        out.mkdir()
        (out / "manifest.json").write_text(json.dumps({"state": now, "version": "0.9.0"}))
        self.assertIsNone(tool.older_state(out, "0.9.0", no), "taken at this tree's state: --force is still asked")
        (out / "manifest.json").write_text(json.dumps({"state": now - 1, "version": "0.9.0"}))
        self.assertIsNone(tool.older_state(out, "0.9.0", yes), "a release that shipped is never taken again")
        self.assertEqual(tool.older_state(out, "0.9.0", no), now - 1)
        (out / "config.tar.gz").write_text("the older one")
        dest = tool.keep_older(out, "0.9.0", now - 1)
        self.assertEqual(dest.name, f"0.9.0-state{now - 1}")
        self.assertEqual((dest / "config.tar.gz").read_text(), "the older one")
        self.assertFalse(out.exists())
        # Never over one kept before.
        out.mkdir()
        with self.assertRaises(SystemExit):
            tool.keep_older(out, "0.9.0", now - 1)


if __name__ == "__main__":
    unittest.main()
