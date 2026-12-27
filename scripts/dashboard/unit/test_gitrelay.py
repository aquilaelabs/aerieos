"""gitrelay.ref_ok and _wanted: which ref names read out of somebody's tree
may be written into a config file and packed-refs.
git check-ref-format's rules, held to ASCII and no quote."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import gitrelay  # noqa: E402


class RefOk(unittest.TestCase):
    def test_ordinary_refs(self):
        for name in ("refs/heads/main", "refs/tags/v1.0", "refs/heads/claude/a-b_c",
                     "refs/remotes/origin/main"):
            self.assertTrue(gitrelay.ref_ok(name), name)

    def test_what_git_refuses(self):
        for name in ("main", "refs/heads/a..b", "refs/heads/a@{b", "refs/heads/x.lock",
                     "refs/heads/.hidden", "refs/heads/a b", "refs/heads/a~1", "refs/heads/a^",
                     "refs/heads/a:b", "refs/heads/a?", "refs/heads/a*", "refs/heads/a[",
                     "refs/heads/a\\b", "refs/heads/", "refs/heads/a.", "refs/heads//a",
                     "refs/heads/a\x01", "refs/heads/a\x7f"):
            self.assertFalse(gitrelay.ref_ok(name), repr(name))

    def test_what_this_side_refuses_besides(self):
        self.assertFalse(gitrelay.ref_ok('refs/heads/a"b'))
        self.assertFalse(gitrelay.ref_ok("refs/heads/café"))
        self.assertFalse(gitrelay.ref_ok("refs/heads/" + "a" * 250))
        self.assertFalse(gitrelay.ref_ok(None))
        self.assertFalse(gitrelay.ref_ok(b"refs/heads/main"))


class Wanted(unittest.TestCase):
    def test_branches_tags_and_remotes_only(self):
        self.assertTrue(gitrelay._wanted("refs/heads/main"))
        self.assertTrue(gitrelay._wanted("refs/tags/v2"))
        self.assertTrue(gitrelay._wanted("refs/remotes/origin/x"))
        for name in ("refs/notes/commits", "refs/pull/1/head", "refs/stash", "refs/heads/a..b"):
            self.assertFalse(gitrelay._wanted(name), name)


class WhatATreeHolds(unittest.TestCase):
    """The tree's .git is its sessions' to write, on a machine that is the
    controller too as it stands here: nothing in it leads this account's
    reads and writes anywhere else, or holds them."""

    def setUp(self):
        self.r = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.r, True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.r)], check=True)
        self.git = self.r / ".git"
        self.out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.out, True)

    def test_a_head_that_is_a_link_or_a_pipe_is_no_head(self):
        self.assertEqual(gitrelay.head(self.git), "refs/heads/main")
        (self.out / "said").write_text("ref: refs/heads/elsewhere\n")
        (self.git / "HEAD").unlink()
        os.symlink(self.out / "said", self.git / "HEAD")
        with self.assertRaises(gitrelay.Refused):
            gitrelay.head(self.git)
        (self.git / "HEAD").unlink()
        os.mkfifo(self.git / "HEAD")
        with self.assertRaises(gitrelay.Refused):          # and does not wait on it
            gitrelay.head(self.git)

    def test_a_loose_ref_and_an_attributes_file_that_are_pipes_are_passed_over(self):
        (self.git / "refs" / "heads" / "good").write_text("a" * 40 + "\n")
        os.mkfifo(self.git / "refs" / "heads" / "held")
        self.assertEqual(gitrelay.refs(self.git), {"refs/heads/good": "a" * 40})
        os.mkfifo(self.r / ".gitattributes")
        self.assertFalse(gitrelay._lfs(self.r))
        (self.r / ".gitattributes").unlink()
        (self.r / ".gitattributes").write_text("*.bin filter=lfs\n")
        self.assertTrue(gitrelay._lfs(self.r))

    def test_a_repository_that_borrows_anothers_objects_is_refused(self):
        self.assertEqual(gitrelay._own_objects(self.git), self.git / "objects")
        info = self.git / "objects" / "info"
        info.mkdir(exist_ok=True)
        (info / "alternates").write_text("# none\n\n")
        self.assertEqual(gitrelay._own_objects(self.git), self.git / "objects")
        (info / "alternates").write_text("/workspace/other/.git/objects\n")
        with self.assertRaisesRegex(gitrelay.Refused, "borrows its objects from another folder"):
            gitrelay._own_objects(self.git)
        (info / "alternates").unlink()
        os.symlink(self.out / "list", info / "alternates")
        with self.assertRaises(gitrelay.Refused):
            gitrelay._own_objects(self.git)

    def test_the_folder_objects_are_handed_over_in_is_the_trees_own(self):
        with gitrelay._handover(self.git, make=True) as fd:
            os.close(os.open("a.bundle", os.O_WRONLY | os.O_CREAT, 0o644, dir_fd=fd))
        old = self.git / "bb-relay" / "a.bundle"
        os.utime(old, (1, 1))
        gitrelay._old_bundles(self.git)
        self.assertFalse(old.exists(), "one a tree never took goes after an hour")
        # A link at its name leads nothing there, and nothing away.
        (self.git / "bb-relay").rmdir()
        kept = self.out / "a-move.bundle"
        kept.write_text("somebody's")
        os.utime(kept, (1, 1))
        os.symlink(self.out, self.git / "bb-relay")
        gitrelay._old_bundles(self.git)
        self.assertTrue(kept.exists())
        with self.assertRaises(OSError), gitrelay._handover(self.git, make=True):
            pass


if __name__ == "__main__":
    unittest.main()


class WorkflowFiles(unittest.TestCase):
    """A push that changes a CI workflow file is the project's to
    allow; the files are read in the relay's own repository."""

    def test_the_workflow_files_a_push_would_change(self):
        import subprocess
        import tempfile
        r = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, r, True)
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x"}
        g = lambda *a: subprocess.run(["git", "-C", r, *a], check=True, capture_output=True, text=True, env=env).stdout.strip()
        g("init", "-q", "-b", "main")
        open(os.path.join(r, "app.py"), "w").write("x\n")
        g("add", "-A"); g("commit", "-qm", "one")
        base = g("rev-parse", "HEAD")
        open(os.path.join(r, "app.py"), "w").write("y\n")
        g("commit", "-qam", "code")
        code = g("rev-parse", "HEAD")
        os.makedirs(os.path.join(r, ".github", "workflows"))
        open(os.path.join(r, ".github", "workflows", "ci.yml"), "w").write("on: push\n")
        g("add", "-A"); g("commit", "-qm", "ci")
        ci = g("rev-parse", "HEAD")
        d = os.path.join(r, ".git")
        # Over the ranges the relay made (base, what is sent): test_gitrelay_push_reads.py
        # holds how those are made, from the remote's own word.
        self.assertEqual(gitrelay._workflow_files(d, [(base, code)]), [])
        self.assertEqual(gitrelay._workflow_files(d, [(base, ci)]), [".github/workflows/ci.yml"])
        self.assertEqual(gitrelay._workflow_files(d, [(base, code), (code, ci)]), [".github/workflows/ci.yml"])
        self.assertEqual(gitrelay._workflow_files(d, []), [])
        # A range git cannot list refuses the push: counted as no workflow file, it let it through.
        with self.assertRaises(gitrelay.Refused):
            gitrelay._workflow_files(d, [(base, "0" * 40)])
