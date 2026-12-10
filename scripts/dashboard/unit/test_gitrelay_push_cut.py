"""A push cut at its time limit is judged by what the remote holds.

git's last words can arrive after the remote has taken the push, so a push
killed at the limit was reported failed while the branch stood at the commit
it sent. The relay asks the remote: every ref it named at the commit it
sent is a push that landed, and anything else is not."""
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import gitrelay  # noqa: E402

ENV = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null",
           GIT_AUTHOR_NAME="a", GIT_AUTHOR_EMAIL="a@example.invalid",
           GIT_COMMITTER_NAME="a", GIT_COMMITTER_EMAIL="a@example.invalid")


def git(cwd, *args):
    r = subprocess.run(["git", *args], cwd=cwd, env=ENV, capture_output=True, text=True, check=True, timeout=60)
    return r.stdout.strip()


class PushCut(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.remote = os.path.join(tmp.name, "remote.git")
        self.tree = os.path.join(tmp.name, "tree")
        git(tmp.name, "init", "--quiet", "--bare", self.remote)
        git(tmp.name, "init", "--quiet", "-b", "work", self.tree)
        git(self.tree, "commit", "--quiet", "--allow-empty", "-m", "one")
        git(self.tree, "remote", "add", "origin", self.remote)
        self.oid = git(self.tree, "rev-parse", "HEAD")
        self.d = os.path.join(self.tree, ".git")

    def landed(self, *pos, flags=()):
        return gitrelay._landed(self.d, "origin", list(flags), ["origin", *pos], "refs/heads/work")

    def test_nothing_on_the_remote_is_a_push_that_did_not_land(self):
        self.assertIsNone(self.landed())
        self.assertIsNone(self.landed(f"{self.oid}:refs/heads/topic"))

    def test_the_branch_at_the_commit_sent_landed_and_its_tracking_ref_moves(self):
        git(self.tree, "push", "--quiet", "origin", f"{self.oid}:refs/heads/topic")
        self.assertEqual(self.landed(f"{self.oid}:refs/heads/topic"), {"refs/heads/topic": self.oid})
        self.assertEqual(git(self.tree, "rev-parse", "refs/remotes/origin/topic"), self.oid)
        # The bare push is of the branch HEAD is on, which is not there.
        self.assertIsNone(self.landed())
        git(self.tree, "push", "--quiet", "origin", "work")
        self.assertEqual(self.landed(), {"refs/heads/work": self.oid})
        self.assertEqual(self.landed("work"), {"refs/heads/work": self.oid})

    def test_an_older_commit_there_is_not_the_push(self):
        git(self.tree, "push", "--quiet", "origin", "work")
        git(self.tree, "commit", "--quiet", "--allow-empty", "-m", "two")
        self.assertIsNone(self.landed("work"))

    def test_a_delete_or_a_push_of_everything_is_not_judged(self):
        git(self.tree, "push", "--quiet", "origin", "work")
        self.assertIsNone(self.landed(":work"))
        self.assertIsNone(self.landed("work", flags=("--delete",)))
        self.assertIsNone(self.landed(flags=("--all",)))


if __name__ == "__main__":
    unittest.main()
