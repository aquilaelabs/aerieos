"""The version and release code under the controller's guarded git, as the
server runs it: every release case of the scratch-repository tests holds
there too, a worktree is made with nothing the repository names run to fill
it and is the repository's own, and a branch's line is its config's words."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import git  # noqa: E402
import version  # noqa: E402
import test_release_prerelease as _pre  # noqa: E402
import test_release_pushed_commit as _pushed  # noqa: E402

ME = ["-c", "user.name=t", "-c", "user.email=t@example.test"]


def guard_on(case, state):
    """The server's wiring for one test: version asks the guard, whose own
    git dirs are under `state`."""
    was = (version.GUARD, git.STATE, git.paths)
    Path(state).mkdir(parents=True, exist_ok=True)
    version.GUARD, git.STATE, git.paths = git, Path(state), None
    case.addCleanup(lambda: (setattr(version, "GUARD", was[0]), setattr(git, "STATE", was[1]), setattr(git, "paths", was[2])))


def guarded(cls):
    class Guarded(cls):
        def setUp(self):
            super().setUp()
            guard_on(self, self.ws / ".gitstate")
    Guarded.__name__ = Guarded.__qualname__ = "Guarded" + cls.__name__
    return Guarded


GuardedPushed = guarded(_pushed.Pushed)
GuardedPreRelease = guarded(_pre.PreRelease)
# Counted in git's own runs, which the guard adds to with each read's look
# at the tree's config: the plain case holds the count.
GuardedPreRelease.test_a_long_tracker_asks_git_no_more = None


def sh(*argv, cwd=None):
    return subprocess.run(argv, cwd=cwd, capture_output=True, text=True, check=True, stdin=subprocess.DEVNULL).stdout


class Worktree(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo, self.ran = self.tmp / "ws" / "space", self.tmp / "ran"
        self.repo.parent.mkdir()
        sh("git", "init", "-q", "-b", "main", str(self.repo))
        (self.repo / "a.txt").write_text("one\n")
        (self.repo / ".gitattributes").write_text("*.txt filter=evil\n")
        sh("git", "-C", str(self.repo), "add", "-A")
        sh("git", "-C", str(self.repo), *ME, "commit", "-q", "-m", "one")
        self.one = sh("git", "-C", str(self.repo), "rev-parse", "HEAD").strip()
        (self.repo / "a.txt").write_text("two\n")
        sh("git", "-C", str(self.repo), *ME, "commit", "-q", "-a", "-m", "two")
        # What a session can leave in its repository: a filter that runs on
        # every file checked out, a hook that runs after a checkout, and a
        # program git runs when it reads the index.
        prog, watch = self.tmp / "prog.sh", self.tmp / "watch.sh"
        prog.write_text(f"#!/bin/sh\necho ran >> {self.ran}\ncat\n")
        watch.write_text(f"#!/bin/sh\necho watched >> {self.ran}\n")
        for f in (prog, watch):
            f.chmod(0o755)
        for key, what in (("filter.evil.smudge", prog), ("filter.evil.clean", prog), ("core.fsmonitor", watch)):
            sh("git", "-C", str(self.repo), "config", key, str(what))
        hook = self.repo / ".git" / "hooks" / "post-checkout"
        hook.write_text(f"#!/bin/sh\necho hook >> {self.ran}\n")
        hook.chmod(0o755)
        self.ran.unlink(missing_ok=True)
        guard_on(self, self.tmp / "state")
        version.configure(workspace=self.repo.parent, state=self.tmp / "vstate", write_json=lambda *_a, **_k: None)

    def test_a_worktree_is_filled_with_nothing_the_repository_names_run(self):
        at = self.tmp / "build"
        r = git.worktree_make(self.repo, at, self.one)
        self.assertEqual(r["code"], 0, r)
        self.assertEqual((at / "a.txt").read_text(), "one\n", "the commit's own bytes")
        self.assertFalse(self.ran.exists(), "no filter, no hook, no watcher")
        # ...where git in the tree would have run all of them: the case is real.
        sh("git", "-C", str(self.repo), "worktree", "add", "-q", "--detach", str(self.tmp / "plain"), self.one)
        self.assertTrue(self.ran.exists())
        self.ran.unlink()
        # Put on another commit, and it follows; still nothing run.
        self.assertEqual(git.worktree_put(at, "main")["code"], 0)
        self.assertEqual((at / "a.txt").read_text(), "two\n")
        self.assertEqual(git.read(at, "status", "--porcelain").strip(), "")
        self.assertFalse(self.ran.exists())
        for bad in ("", "--orphan", "-b"):
            self.assertEqual(git.worktree_make(self.repo, self.tmp / "no", bad)["code"], 64, bad)
            self.assertEqual(git.worktree_put(at, bad)["code"], 64, bad)
        self.assertFalse((self.tmp / "no").exists())

    def test_it_is_the_repositorys_own_and_goes_off_its_books(self):
        at = self.tmp / "build"
        self.assertEqual(git.worktree_make(self.repo, at, self.one)["code"], 0)
        # A tag made standing in it is the repository's tag.
        r = git.run(at, *ME, "tag", "-a", "v1", "-m", "v1", index=False)
        self.assertEqual(r["code"], 0, r)
        self.assertEqual(sh("git", "-C", str(self.repo), "-c", "core.fsmonitor=false", "rev-parse", "v1^{commit}").strip(), self.one)
        listed = lambda: sh("git", "-C", str(self.repo), "-c", "core.fsmonitor=false", "worktree", "list", "--porcelain")  # noqa: E731
        self.assertIn(str(at), listed())
        shutil.rmtree(at)
        self.assertEqual(git.worktree_prune(self.repo)["code"], 0)
        self.assertNotIn(str(at), listed())
        self.assertFalse(self.ran.exists())

    def test_the_releases_tree_of_a_commit_is_made_that_way(self):
        with version._commit_tree("space", self.one, "main") as tree:
            self.assertEqual((tree / "a.txt").read_text(), "one\n")
            self.assertEqual(version._git("space", "rev-parse", "HEAD"), self.one, "questions are answered from that tree")
            self.assertTrue(version.yes("space", "cat-file", "-e", f"{self.one}^{{commit}}"))
            self.assertFalse(version.yes("space", "cat-file", "-e", "0" * 40))
            self.assertIsNotNone(version._git("space", *ME, "tag", "-a", "v9", "-m", "v9"))
        self.assertFalse(tree.exists())
        self.assertEqual(version._git("space", "rev-parse", "v9^{commit}"), self.one, "the tag outlives the tree it was made in")
        self.assertNotIn("aerie-release-", sh("git", "-C", str(self.repo), "-c", "core.fsmonitor=false", "worktree", "list"))
        self.assertFalse(self.ran.exists())

    def test_a_branchs_line_is_its_configs_words(self):
        self.assertEqual(version.set_line("space", "0.9.0").get("line"), "0.9.0")
        self.assertEqual(git.config_get(self.repo, "branch.main.bbline"), "0.9.0")
        self.assertEqual(version.line("space"), "0.9.0")
        self.assertEqual(version.set_line("space", "").get("ok"), True)
        self.assertEqual(git.config_get(self.repo, "branch.main.bbline"), "")
        self.assertEqual(version.set_line("space", "").get("ok"), True, "taking out what is not there is no failure")
        self.assertFalse(self.ran.exists())

    def test_a_worktree_is_never_made_by_the_trees_rules(self):
        self.assertIsNone(version._ran(self.repo, ["worktree", "add", "--detach", str(self.tmp / "x"), self.one]))
        self.assertFalse((self.tmp / "x").exists())


if __name__ == "__main__":
    unittest.main()
