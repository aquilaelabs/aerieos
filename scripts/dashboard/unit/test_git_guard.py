"""Git on the controller never runs what a tree's own config names: a read
goes through the controller's own git dir, and where that dir cannot be made
nothing is run at all, where git in the tree used to be the fallback."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import git  # noqa: E402

ME = ["-c", "user.name=t", "-c", "user.email=t@example.test"]


def sh(*argv, cwd=None):
    return subprocess.run(argv, cwd=cwd, capture_output=True, text=True, check=True).stdout


class Guard(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        self.repo = self.tmp / "space"
        self.ran = self.tmp / "ran"
        sh("git", "init", "-q", "-b", "main", str(self.repo))
        (self.repo / "a.txt").write_text("one\n")
        sh("git", "-C", str(self.repo), "add", "-A")
        sh("git", "-C", str(self.repo), *ME, "commit", "-q", "-m", "one")
        # What a session can leave in its tree: a program git runs on a
        # status, and a hook git runs on a commit.
        prog = self.tmp / "prog.sh"
        prog.write_text(f"#!/bin/sh\necho ran >> {self.ran}\n")
        prog.chmod(0o755)
        sh("git", "-C", str(self.repo), "config", "core.fsmonitor", str(prog))
        hook = self.repo / ".git" / "hooks" / "pre-commit"
        hook.write_text(f"#!/bin/sh\necho hook >> {self.ran}\n")
        hook.chmod(0o755)
        was = (git.STATE, git.paths)
        git.STATE, git.paths = self.tmp / "state", None
        (self.tmp / "state").mkdir()
        self.addCleanup(lambda: setattr(git, "STATE", was[0]) or setattr(git, "paths", was[1]))

    def test_a_read_runs_nothing_the_tree_names(self):
        (self.repo / "a.txt").write_text("two\n")
        self.assertIn("a.txt", git.read(self.repo, "status", "--porcelain"))
        self.assertEqual(git.read(self.repo, "rev-parse", "--abbrev-ref", "HEAD").strip(), "main")
        self.assertFalse(self.ran.exists(), "the tree's fsmonitor program was not run")
        # ...and git in the tree would have run it: the case is a real one.
        sh("git", "-C", str(self.repo), "status", "--porcelain")
        self.assertTrue(self.ran.exists())

    def test_a_write_runs_no_hook_of_the_trees(self):
        (self.repo / "a.txt").write_text("two\n")
        r = git.run(self.repo, *ME, "commit", "-q", "-a", "-m", "two")
        self.assertEqual(r["code"], 0, r)
        self.assertFalse(self.ran.exists(), "neither the hook nor the fsmonitor program")
        self.assertEqual(sh("git", "-C", str(self.repo), "-c", "core.fsmonitor=false", "log", "-1", "--format=%s").strip(), "two")

    def test_a_head_the_reader_refuses_means_no_git_at_all(self):
        # A session writes a HEAD that names no branch and no commit: the
        # mirror cannot be made, and that used to mean git in the tree.
        (self.repo / ".git" / "HEAD").write_text("ref: refs/tags/x\n")
        self.assertIsNone(git.read(self.repo, "status", "--porcelain"))
        self.assertIsNone(git.read_run(self.repo, "status"))
        self.assertTrue(git.unsafe(self.repo))
        r = git.run(self.repo, "status")
        self.assertEqual((r["code"], r["out"]), (1, git.UNSAFE))
        self.assertFalse(git.is_repo(self.repo))
        self.assertFalse(self.ran.exists(), "nothing was run in the tree")

    def test_a_git_file_that_is_no_worktrees_is_refused(self):
        evil = self.tmp / "evil"
        sh("git", "init", "-q", str(evil))
        sh("git", "-C", str(evil), "config", "core.fsmonitor", str(self.tmp / "prog.sh"))
        there = self.tmp / "tree"
        there.mkdir()
        (there / ".git").write_text(f"gitdir: {evil / '.git'}\n")
        self.assertIsNone(git.read(there, "status", "--porcelain"))
        self.assertTrue(git.unsafe(there))
        (there / ".git").unlink()
        (there / ".git").symlink_to(evil / ".git")
        self.assertIsNone(git.read(there, "status", "--porcelain"))
        self.assertFalse(self.ran.exists())

    def test_a_worktree_is_read_and_written_as_itself(self):
        wt = self.tmp / "wt"
        sh("git", "-C", str(self.repo), "-c", "core.fsmonitor=false", "worktree", "add", "-q", "-b", "side", str(wt))
        self.ran.unlink(missing_ok=True)
        (wt / "b.txt").write_text("new\n")
        self.assertIn("b.txt", git.read(wt, "status", "--porcelain"))
        self.assertEqual(git.read(wt, "rev-parse", "--abbrev-ref", "HEAD").strip(), "side")
        self.assertEqual(git.read(self.repo, "rev-parse", "--abbrev-ref", "HEAD").strip(), "main", "each its own HEAD")
        # A write there stages in the worktree's own index and moves its own
        # branch: nothing of the main tree's, and no hook or program of the
        # repository's.
        main_was = sh("git", "-C", str(self.repo), "-c", "core.fsmonitor=false", "rev-parse", "main").strip()
        self.assertEqual(git.run(wt, "add", "-A")["code"], 0)
        staged = sh("git", "-C", str(wt), "-c", "core.fsmonitor=false", "diff", "--cached", "--name-only").split()
        self.assertEqual(staged, ["b.txt"], "in the worktree's own index")
        self.assertEqual(sh("git", "-C", str(self.repo), "-c", "core.fsmonitor=false", "diff", "--cached", "--name-only").strip(), "",
                         "and not in the main tree's")
        r = git.run(wt, *ME, "commit", "-q", "-m", "side's own")
        self.assertEqual(r["code"], 0, r)
        log = lambda where, ref: sh("git", "-C", str(where), "-c", "core.fsmonitor=false", "log", "-1", "--format=%s", ref).strip()  # noqa: E731
        self.assertEqual(log(wt, "HEAD"), "side's own")
        self.assertEqual(log(self.repo, "side"), "side's own", "the branch moved in the repository")
        self.assertEqual(sh("git", "-C", str(self.repo), "-c", "core.fsmonitor=false", "rev-parse", "main").strip(), main_was)
        self.assertEqual(git.read(wt, "status", "--porcelain").strip(), "")
        self.assertFalse(self.ran.exists(), "neither the hook nor the fsmonitor program")

    def test_a_folder_with_no_repository_is_asked_nothing_but_init(self):
        bare = self.tmp / "plain"
        bare.mkdir()
        self.assertIsNone(git.read(bare, "status"))
        self.assertEqual(git.unsafe(bare), "")
        self.assertEqual(git.run(bare, "status")["code"], 128)
        self.assertEqual(git.run(bare, "init", "-q", "-b", "main")["code"], 0)
        self.assertTrue(git.is_repo(bare))

    def test_a_process_handed_no_state_keeps_its_mirrors_in_a_folder_of_its_own(self):
        git.STATE = None
        was = os.environ.pop("DASHBOARD_STATE", None)
        self.addCleanup(lambda: os.environ.__setitem__("DASHBOARD_STATE", was) if was is not None else None)
        d = git._mirrors()
        self.assertEqual(os.stat(d).st_mode & 0o777, 0o700)
        self.assertEqual(os.stat(d).st_uid, os.getuid())
        self.assertIn("a.txt", git.read(self.repo, "ls-files"))
        self.assertFalse(self.ran.exists())

    def test_a_verbs_process_reaches_the_guarded_read_through_a_module_it_loaded_by_path(self):
        # aerie work loads overlap.py by its path, from a process whose path
        # holds no dashboard folder; overlap reaches for git.py as it reads.
        lib = os.path.join(os.path.dirname(__file__), "..", "..", "lib")
        dash = os.path.join(os.path.dirname(__file__), "..")
        (self.repo / "a.txt").write_text("two\n")
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import dash; "
                "o = dash.load('overlap', sys.argv[2]); print(sorted(o.changed(sys.argv[3])))")
        r = subprocess.run([sys.executable, "-I", "-c", code, lib, dash, str(self.repo)], capture_output=True, text=True,
                           env={"PATH": os.environ["PATH"], "DASHBOARD_STATE": str(self.tmp / "state")})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("a.txt", r.stdout)
        self.assertFalse(self.ran.exists())

    def test_the_trees_own_config_is_read_as_a_file(self):
        sh("git", "-C", str(self.repo), "-c", "core.fsmonitor=false", "remote", "add", "origin", "https://example.test/a.git")
        self.ran.unlink(missing_ok=True)
        self.assertEqual(git.config_get(self.repo, "remote.origin.url"), "https://example.test/a.git")
        self.assertEqual(git.config_get(self.repo, "remote.none.url"), "")
        self.assertEqual(git.config_get(self.repo, "credential.helper", every=True), [])
        self.assertFalse(self.ran.exists())


if __name__ == "__main__":
    unittest.main()
