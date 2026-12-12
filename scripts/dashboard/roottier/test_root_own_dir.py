"""A folder at a name anybody can guess is used only when it is the user's
own, checked with two real users.

The kept test fixture's file is sourced, the capture scratch is deleted from
by name, and a machine with no home keeps a session's token under /tmp: each
at a name another user of the machine can put a folder of their own at
first. With one user that case cannot be made, so it is made here: the
account plants the folder, and root (the user being tricked) is refused it
in both languages, with what the account put inside never read."""
import os
import subprocess
import sys
import unittest

import world

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(SCRIPTS, "lib"))
import owndir  # noqa: E402

NAME, UID, GID = world.account()
WHO = (UID, GID)


def sh(script, **env):
    return subprocess.run(["bash", "-c", f'. "{SCRIPTS}/lib/common.sh"; {script}'], capture_output=True, text=True, timeout=60, check=False,
                          env={"PATH": os.environ["PATH"], **env})


class Planted(unittest.TestCase):
    def setUp(self):
        self.w = world.World(self)
        # The shared temporary folder: anybody's to make names in, sticky.
        self.tmp = self.w.folder("tmp", None, 0o1777)

    def test_another_users_folder_is_refused_by_both(self):
        theirs = self.w.folder(os.path.join("tmp", "own"), WHO, 0o777)
        with self.assertRaises(PermissionError):
            owndir.own_dir(theirs)
        self.assertEqual(sh(f'bb_own_dir "{theirs}"').returncode, 1)
        st = os.stat(theirs)
        self.assertEqual((st.st_uid, st.st_mode & 0o777), (UID, 0o777), "and it is left as it was, never made root's or closed")

    def test_a_kept_fixture_file_another_user_planted_is_never_named(self):
        planted = self.w.folder(os.path.join("tmp", f"bb-suite-{os.geteuid()}"), WHO, 0o755)
        mark = os.path.join(self.tmp, "ran")
        with open(os.path.join(planted, "keep"), "w") as f:
            f.write(f"touch {mark}\nKEEP_PID=1\n")
        r = sh('bb_keep_file; echo "$? [$_bb_keep]"; [ -n "$_bb_keep" ] && [ -f "$_bb_keep" ] && . "$_bb_keep"', TMPDIR=self.tmp)
        self.assertEqual(r.stdout.strip(), "1 []")
        self.assertFalse(os.path.exists(mark), "what was planted there did not run")
        # The harness itself ends there, before anything of a run. Started
        # as root it runs as the image's own account, so the folder at that
        # account's name is the one planted, by another user (root here).
        theirs = self.w.folder(os.path.join("tmp", f"bb-suite-{UID}"), None, 0o755)
        with open(os.path.join(theirs, "keep"), "w") as f:
            f.write(f"touch {mark}\nKEEP_PID=1\n")
        r = subprocess.run(["bash", os.path.join(SCRIPTS, "dashboard", "test", "run.sh"), "surface"], capture_output=True, text=True, timeout=120, check=False,
                           env={"PATH": os.environ["PATH"], "HOME": self.w.folder("home"), "TMPDIR": self.tmp})
        self.assertEqual(r.returncode, 1, r.stdout[-300:] + r.stderr[-300:])
        self.assertIn("is not this user's own folder", r.stderr)
        self.assertFalse(os.path.exists(mark))

    def test_a_folder_of_roots_own_is_made_closed_and_used(self):
        mine = os.path.join(self.tmp, "mine")
        self.assertEqual(owndir.own_dir(mine), mine)
        st = os.lstat(mine)
        self.assertEqual((st.st_uid, st.st_mode & 0o777), (0, 0o700))
        self.assertEqual(sh(f'bb_own_dir "{mine}"').returncode, 0)


if __name__ == "__main__":
    unittest.main()
