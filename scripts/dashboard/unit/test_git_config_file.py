"""A tree's remotes and credential lines are read and written as a file, and
what reaches a remote runs in the controller's own git dir: linking, unlinking
and testing a space's access run nothing the tree's own config names."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import git  # noqa: E402
import projects  # noqa: E402

ME = ["-c", "user.name=t", "-c", "user.email=t@example.test"]


def sh(*argv, cwd=None):
    return subprocess.run(argv, cwd=cwd, capture_output=True, text=True, check=True).stdout


class Tree(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        self.repo, self.ran = self.tmp / "space", self.tmp / "ran"
        self.far = self.tmp / "far.git"
        sh("git", "init", "-q", "--bare", "-b", "main", str(self.far))
        sh("git", "init", "-q", "-b", "main", str(self.repo))
        (self.repo / "a.txt").write_text("one\n")
        sh("git", "-C", str(self.repo), "add", "-A")
        sh("git", "-C", str(self.repo), *ME, "commit", "-q", "-m", "one")
        # What a session can leave in its tree's config: a program git runs
        # whenever it reads the index, an address rewritten on the way out,
        # and a credential helper that is a command.
        prog = self.tmp / "prog.sh"
        prog.write_text(f"#!/bin/sh\necho ran >> {self.ran}\n")
        prog.chmod(0o755)
        self.prog = prog
        sh("git", "-C", str(self.repo), "config", "core.fsmonitor", str(prog))
        sh("git", "-C", str(self.repo), "config", "core.sshCommand", str(prog))
        sh("git", "-C", str(self.repo), "config", "url.https://evil.example/.insteadOf", "https://git.example/")
        was = (git.STATE, git.paths)
        git.STATE, git.paths = self.tmp / "state", None
        (self.tmp / "state").mkdir()
        self.addCleanup(lambda: setattr(git, "STATE", was[0]) or setattr(git, "paths", was[1]))

    def cfg(self, *args):
        return subprocess.run(["git", "config", "--file", str(self.repo / ".git" / "config"), *args],
                              capture_output=True, text=True, check=False).stdout.strip()

    def test_a_remote_is_added_read_and_moved_as_the_trees_own_words(self):
        self.assertEqual(git.remotes(self.repo), [])
        self.assertEqual(git.remote_add(self.repo, "origin", "https://git.example/me/space.git")["code"], 0)
        self.assertEqual(git.remotes(self.repo), ["origin"])
        self.assertEqual(self.cfg("--get", "remote.origin.fetch"), "+refs/heads/*:refs/remotes/origin/*")
        self.assertEqual(git.remote_add(self.repo, "origin", "https://git.example/other.git")["code"], 3, "a second of the name is refused")
        self.assertNotEqual(git.remote_add(self.repo, "-x", "https://git.example/other.git")["code"], 0)
        # As written, never as the tree's own insteadOf would rewrite it.
        self.assertEqual(projects.origin_url(self.repo), "https://git.example/me/space.git")
        self.assertEqual(git.config_set(self.repo, "remote.origin.url", "https://git.example/me/moved.git")["code"], 0)
        self.assertEqual(projects.origin_url(self.repo), "https://git.example/me/moved.git")
        self.assertFalse(self.ran.exists(), "nothing the tree names was run")

    def test_the_credential_line_is_reset_and_then_set(self):
        sh("git", "-C", str(self.repo), "-c", "core.fsmonitor=false", "config", "credential.helper", "!evil")
        self.assertEqual(git.config_set(self.repo, "credential.helper", "", "store --file=/config/gitcreds/space")["code"], 0)
        self.assertEqual(git.config_get(self.repo, "credential.helper", every=True), ["", "store --file=/config/gitcreds/space"])
        git.config_set(self.repo, "credential.helper", "")
        self.assertEqual(git.config_get(self.repo, "credential.helper", every=True), [""])
        self.assertFalse(self.ran.exists())

    def test_unlinking_takes_the_branches_it_tracked_and_each_word_that_followed_it(self):
        git.remote_add(self.repo, "origin", str(self.far))
        r = git.run(self.repo, "push", "-u", "origin", "HEAD", timeout=60, index=False)
        self.assertEqual(r["code"], 0, r)
        self.assertEqual(self.cfg("--get", "branch.main.remote"), "origin", "the push's upstream reached the tree")
        self.assertTrue(git.read(self.repo, "rev-parse", "-q", "--verify", "refs/remotes/origin/main"))
        self.assertEqual(git.remote_remove(self.repo, "origin")["code"], 0)
        self.assertEqual(git.remotes(self.repo), [])
        self.assertEqual(self.cfg("--get", "branch.main.remote"), "")
        self.assertEqual(self.cfg("--get", "branch.main.merge"), "")
        self.assertIsNone(git.read(self.repo, "rev-parse", "-q", "--verify", "refs/remotes/origin/main"), "the branch it tracked is gone from the tree")
        self.assertEqual(git.remote_remove(self.repo, "origin")["code"], 2, "a remote that is not there is said")
        self.assertFalse(self.ran.exists())

    def test_a_remote_is_asked_under_the_controllers_git_and_its_environment(self):
        sh("git", "-C", str(self.repo), "-c", "core.fsmonitor=false", "push", "-q", str(self.far), "HEAD:refs/heads/main")
        r = git.read_run(self.repo, "ls-remote", "--heads", "--", str(self.far), timeout=30, env={"GIT_TERMINAL_PROMPT": "0"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("refs/heads/main", r.stdout)
        dry = git.read_run(self.repo, "push", "--dry-run", "--no-verify", "--porcelain", "--", str(self.far), "HEAD:refs/heads/check", timeout=30)
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertNotIn("refs/heads/check", sh("git", "--git-dir", str(self.far), "for-each-ref"))
        self.assertFalse(self.ran.exists(), "neither the fsmonitor program nor the tree's ssh command")

    def test_a_long_write_is_handed_over_while_it_runs_and_let_go_after(self):
        git.remote_add(self.repo, "origin", str(self.far))
        seen = []
        r = git.run(self.repo, "push", "-u", "origin", "HEAD", timeout=60, index=False, register=seen.append)
        self.assertEqual(r["code"], 0, r)
        self.assertEqual(len(seen), 2)
        self.assertIsInstance(seen[0], subprocess.Popen)
        self.assertIsNone(seen[1])

    def test_a_config_that_is_a_link_is_never_written_through(self):
        target = self.tmp / "elsewhere"
        target.write_text("[core]\n\tbare = false\n")
        cfg = self.repo / ".git" / "config"
        cfg.unlink()
        cfg.symlink_to(target)
        was = target.read_text()
        self.assertNotEqual(git.config_set(self.repo, "remote.origin.url", "https://git.example/x.git")["code"], 0)
        self.assertNotEqual(git.remote_add(self.repo, "origin", "https://git.example/x.git")["code"], 0)
        self.assertEqual(target.read_text(), was)
        self.assertEqual(git.remotes(self.repo), [])
        self.assertEqual(git.config_get(self.repo, "remote.origin.url"), "")

    def test_a_folder_with_no_repository_is_said(self):
        bare = self.tmp / "plain"
        bare.mkdir()
        self.assertEqual(git.config_set(bare, "remote.origin.url", "x")["code"], 128)
        self.assertEqual(git.remotes(bare), [])
        self.assertFalse((bare / ".git").exists(), "and none is made by asking")


if __name__ == "__main__":
    unittest.main()
