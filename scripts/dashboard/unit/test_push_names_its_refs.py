"""What a push sends is never the tree's to decide: a person's Push from the
Git view names its branch at both ends whatever the tree's config says to
send, and a session's relayed push is held back from the default branch by
name, whatever branches the session has made in its tree."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import git       # noqa: E402
import gitrelay  # noqa: E402

ME = ["-c", "user.name=t", "-c", "user.email=t@example.test", "-c", "core.hooksPath=/dev/null"]
WHO = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.test",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.test"}


def sh(*argv):
    return subprocess.run(argv, capture_output=True, text=True, check=True).stdout.strip()


class Push(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.remote = self.tmp / "remote.git"
        sh("git", "init", "-q", "--bare", "-b", "main", str(self.remote))
        self.ws = self.tmp / "ws"
        self.repo = self.ws / "space"
        self.ws.mkdir()
        sh("git", "init", "-q", "-b", "main", str(self.repo))
        g = ["git", "-C", str(self.repo), *ME]
        (self.repo / "a.txt").write_text("one\n")
        sh(*g, "add", "-A")
        sh(*g, "commit", "-q", "-m", "one")
        sh(*g, "remote", "add", "origin", str(self.remote))
        sh(*g, "push", "-q", "-u", "origin", "main")
        self.g = g
        was = (git.STATE, git.paths, gitrelay.WORKSPACE)
        git.STATE, git.paths, gitrelay.WORKSPACE = self.tmp / "state", None, self.ws
        (self.tmp / "state").mkdir()
        self.addCleanup(lambda: (setattr(git, "STATE", was[0]), setattr(git, "paths", was[1]),
                                 setattr(gitrelay, "WORKSPACE", was[2])))

    def at(self, ref):
        return sh("git", "--git-dir", str(self.remote), "rev-parse", "--verify", "--quiet", ref)

    def test_a_persons_push_sends_its_branch_and_nothing_the_tree_names(self):
        g, main = self.g, self.at("refs/heads/main")
        # A session's doing, in the tree it writes: another branch, and a
        # config that says a push forces it over main and prunes the rest.
        sh(*g, "checkout", "-q", "-b", "evil")
        (self.repo / "a.txt").write_text("evil\n")
        sh(*g, "commit", "-q", "-a", "-m", "evil")
        sh(*g, "config", "remote.origin.push", "+refs/heads/evil:refs/heads/main")
        sh(*g, "config", "remote.origin.mirror", "true")
        # The person is on their own branch and presses Push.
        sh(*g, "checkout", "-q", "-b", "work", "main")
        (self.repo / "b.txt").write_text("work\n")
        sh(*g, "add", "-A")
        sh(*g, "commit", "-q", "-m", "work")
        r = git.act(self.repo, "push", {}, env=WHO)
        self.assertTrue(r.get("ok"), r)
        self.assertEqual(self.at("refs/heads/main"), main, "main is as it was")
        self.assertEqual(self.at("refs/heads/work"), sh(*g, "rev-parse", "work"))
        with self.assertRaises(subprocess.CalledProcessError):
            self.at("refs/heads/evil")
        # ...and again once it follows its upstream: still that one branch.
        (self.repo / "b.txt").write_text("more\n")
        sh(*g, "commit", "-q", "-a", "-m", "more")
        r = git.act(self.repo, "push", {}, env=WHO)
        self.assertTrue(r.get("ok"), r)
        self.assertEqual(self.at("refs/heads/work"), sh(*g, "rev-parse", "work"))
        self.assertEqual(self.at("refs/heads/main"), main)

    def test_the_controllers_copy_of_the_config_carries_no_word_on_what_to_send(self):
        sh(*self.g, "config", "remote.origin.push", "+refs/heads/x:refs/heads/main")
        sh(*self.g, "config", "remote.origin.mirror", "true")
        cfg = (git._own(self.repo) / "config").read_text()
        self.assertIn("url = ", cfg)
        self.assertNotIn("push", cfg.replace("pushurl", ""))
        self.assertNotIn("mirror", cfg)

    def test_main_and_master_are_both_held_whichever_the_tree_has(self):
        # A repository whose default is master, and a session that makes a
        # branch called main: master is still the default it may not push.
        sh(*self.g, "branch", "-m", "main", "master")
        sh(*self.g, "branch", "main")
        held = gitrelay.protected("space", self.repo)
        self.assertLessEqual({"main", "master"}, held)
        # ...and a default branch of another name is held where the tree
        # records the remote's HEAD.
        f = self.repo / ".git" / "refs" / "remotes" / "origin" / "HEAD"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("ref: refs/remotes/origin/trunk\n")
        self.assertIn("trunk", gitrelay.protected("space", self.repo))
        f.unlink()
        self.assertLessEqual({"main", "master"}, gitrelay.protected("space", self.repo), "taking the record away lifts nothing")

    def test_a_destination_named_by_a_ref_path_is_not_a_branch_name(self):
        for odd in ("heads/main", "remotes/origin/main", "refs/remotes/origin/main", "refs/notes/x", "tags/v1"):
            self.assertTrue(gitrelay.odd_dest(odd), odd)
        for plain in ("main", "claude/work", "refs/heads/claude/work", "refs/tags/v1", "feature/heads/x"):
            self.assertFalse(gitrelay.odd_dest(plain), plain)
        # push_plan leaves such a destination as written, for the door to refuse.
        self.assertEqual(gitrelay.push_plan(["origin", "x:heads/main"], "x")["dests"], ["heads/main"])


if __name__ == "__main__":
    unittest.main()
