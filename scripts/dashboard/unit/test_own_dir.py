"""What AerieOS keeps at a path under the shared temporary folder that is
known in advance is kept in a folder of the user's own: made 0700, closed
where it was open, and refused where the name is a link or a file (another
user's folder is the root tier's case, roottier/test_root_own_dir.py). The
kept fixture's file, the capture scratch, the scope folder of a machine
with no home and the card's shared lock all go through it."""
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.normpath(os.path.join(HERE, "..", "..", "lib"))
sys.path.insert(0, LIB)
import capture  # noqa: E402
import gpu  # noqa: E402
import owndir  # noqa: E402
import scopedir  # noqa: E402
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import product  # noqa: E402  (the product's names)


def sh(script, **env):
    return subprocess.run(["bash", "-c", f'. "{LIB}/common.sh"; {script}'], capture_output=True, text=True, check=False,
                          env={"PATH": os.environ["PATH"], **env})


def mode(p):
    return stat.S_IMODE(os.lstat(p).st_mode)


class Python(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.d, True)
        self.p = os.path.join(self.d, "own")

    def test_it_is_made_closed_and_one_open_to_others_is_closed(self):
        self.assertEqual(owndir.own_dir(self.p), self.p)
        self.assertEqual(mode(self.p), 0o700)
        os.chmod(self.p, 0o777)
        owndir.own_dir(self.p)
        self.assertEqual(mode(self.p), 0o700)
        deep = os.path.join(self.d, "a", "b", "own")
        owndir.own_dir(deep)
        self.assertEqual(mode(deep), 0o700)

    def test_a_link_and_a_file_at_the_name_are_refused(self):
        target = os.path.join(self.d, "elsewhere")
        os.mkdir(target, 0o755)
        os.symlink(target, self.p)
        with self.assertRaises(PermissionError):
            owndir.own_dir(self.p)
        self.assertEqual(mode(target), 0o755, "and what the link points at is not touched")
        os.unlink(self.p)
        with open(self.p, "w") as f:
            f.write("x")
        with self.assertRaises(PermissionError):
            owndir.own_dir(self.p)

    def test_the_capture_scratch_is_such_a_folder(self):
        with mock.patch.dict(os.environ, {"TMPDIR": self.d}):
            os.environ.pop("AERIE_CAPTURE_SCRATCH", None)
            base = capture.scratch_base()
            self.assertEqual((base, mode(base)), (os.path.join(self.d, f"bb-capture-{os.getuid()}"), 0o700))
            work = capture.scratch("one")
            self.assertTrue(work.startswith(base + os.sep))
            os.rmdir(work)
            os.rmdir(base)
            os.symlink(self.d, base)
            with self.assertRaises(PermissionError):
                capture.scratch("one")
        with mock.patch.dict(os.environ, {"AERIE_CAPTURE_SCRATCH": self.p}):
            self.assertEqual(capture.scratch_base(), self.p, "a folder the operator named is theirs to answer for")

    def test_the_scope_folder_with_no_home_is_such_a_folder(self):
        made = []
        with mock.patch.dict(os.environ, {"HOME": "", "AERIE_ACCOUNT_UID": "u_1"}), \
                mock.patch.object(owndir, "own_dir", lambda p: made.append(p) or p):
            os.environ.pop("XDG_CACHE_HOME", None)
            got = scopedir.scope_dir("space", "token")
        self.assertEqual(made, [f"/tmp/bb-scope-{os.getuid()}"])
        self.assertEqual(got, f"/tmp/bb-scope-{os.getuid()}/{product.SLUG}/u/u_1/project/space/token")
        with mock.patch.dict(os.environ, {"HOME": self.d}), mock.patch.object(owndir, "own_dir", lambda p: self.fail("a home is not asked")):
            os.environ.pop("XDG_CACHE_HOME", None)
            self.assertTrue(scopedir.scope_dir("space").startswith(self.d))

    def test_the_cards_lock_and_its_note_are_never_opened_through_a_link(self):
        victim = os.path.join(self.d, "victim")
        with open(victim, "w") as f:
            f.write("mine\n")
        with mock.patch.object(gpu, "LOCK", os.path.join(self.d, "lock")), mock.patch.object(gpu, "NOTE", os.path.join(self.d, "note")):
            fd = gpu._open_lock()
            os.close(fd)
            self.assertEqual(mode(gpu.LOCK), 0o666, "every account's sessions open it")
            gpu._write_note({"project": "space", "since": 1, "cmd": "x"})
            gpu._write_note({"project": "space", "since": 2, "cmd": "y"})
            with open(gpu.NOTE) as f:
                self.assertIn('"since": 2', f.read())
            for name in (gpu.LOCK, gpu.NOTE):
                os.unlink(name)
                os.symlink(victim, name)
            with self.assertRaises(OSError):
                gpu._open_lock()
            with self.assertRaises(OSError):
                gpu._write_note({"project": "space"})
            self.assertEqual(gpu.holder(), "", "and asking who holds it follows no link either")
            os.unlink(gpu.NOTE)
            os.link(victim, gpu.NOTE)
            with self.assertRaises(OSError):
                gpu._write_note({"project": "space"})
        with open(victim) as f:
            self.assertEqual(f.read(), "mine\n")


class Shell(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.d, True)
        self.p = os.path.join(self.d, "own")

    def test_bb_own_dir_makes_closes_and_refuses_as_pythons_does(self):
        self.assertEqual(sh(f'bb_own_dir "{self.p}"').returncode, 0)
        self.assertEqual(mode(self.p), 0o700)
        os.chmod(self.p, 0o755)
        self.assertEqual(sh(f'bb_own_dir "{self.p}"').returncode, 0)
        self.assertEqual(mode(self.p), 0o700)
        os.rmdir(self.p)
        target = os.path.join(self.d, "elsewhere")
        os.mkdir(target, 0o755)
        os.symlink(target, self.p)
        self.assertEqual(sh(f'bb_own_dir "{self.p}"').returncode, 1)
        self.assertEqual(mode(target), 0o755)
        os.unlink(self.p)
        with open(self.p, "w") as f:
            f.write("x")
        self.assertEqual(sh(f'bb_own_dir "{self.p}"').returncode, 1)

    def test_the_kept_fixtures_file_is_in_such_a_folder_and_nowhere_when_it_is_not(self):
        r = sh('bb_keep_file; echo "$? $_bb_keep"', TMPDIR=self.d)
        own = os.path.join(self.d, f"bb-suite-{os.getuid()}")
        self.assertEqual(r.stdout.strip(), f"0 {own}/keep")
        self.assertEqual(mode(own), 0o700)
        os.rmdir(own)
        os.symlink(self.d, own)
        r = sh('bb_keep_file; echo "$? [$_bb_keep]"', TMPDIR=self.d)
        self.assertEqual(r.stdout.strip(), "1 []", "a planted folder's file is never sourced")

    def test_the_harness_and_the_cli_name_the_same_file_and_neither_the_old_one(self):
        root = os.path.normpath(os.path.join(LIB, ".."))
        with open(os.path.join(root, "dashboard", "test", "run.sh"), encoding="utf-8") as f:
            run = f.read()
        with open(os.path.join(root, "aerie"), encoding="utf-8") as f:
            cli = f.read()
        self.assertIn('KEEPD="${TMPDIR:-/tmp}/bb-suite-${UID:-$(id -u)}"', run)
        self.assertIn('KEEPF="$KEEPD/keep"', run)
        self.assertIn('[ ! -O "$KEEPD" ]', run)
        for src in (run, cli):
            self.assertNotIn("/bb-suite.keep", src, "a file anybody can put there first is sourced by nobody")

    def test_the_scope_folder_with_no_home_is_held_or_is_nowhere(self):
        uid = os.getuid()
        r = sh('bb_own_dir() { return 1; }; HOME= XDG_CACHE_HOME= bb_scope_dir space u_1; echo "$_bb_scope"')
        self.assertEqual(r.stdout.strip(), f"/nonexistent/bb-scope-refused/{product.SLUG}/u/u_1/project/space")
        self.assertIn(f"/tmp/bb-scope-{uid} is not this user's own folder", r.stderr)
        r = sh('bb_own_dir() { echo "asked $1"; }; HOME= XDG_CACHE_HOME= bb_scope_dir space u_1; echo "$_bb_scope"')
        self.assertEqual(r.stdout.split("\n")[:2], [f"asked /tmp/bb-scope-{uid}", f"/tmp/bb-scope-{uid}/{product.SLUG}/u/u_1/project/space"])
        r = sh(f'bb_own_dir() {{ echo asked; }}; HOME="{self.d}" bb_scope_dir space u_1; echo "$_bb_scope"')
        self.assertEqual(r.stdout.strip(), f"{self.d}/.cache/{product.SLUG}/u/u_1/project/space", "a home is not asked")


if __name__ == "__main__":
    unittest.main()
