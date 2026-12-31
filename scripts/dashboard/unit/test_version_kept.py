"""version._git keeps what a read about history answered while the
repository's own files say nothing moved (the
Artifacts view ran sixteen git commands on the controller's share at half a
second each). A commit, a tag and a branch switch each move the stamp and are
answered fresh; the working tree is always asked."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import version  # noqa: E402

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]


def waited(slept):
    """The waits `_git` itself made, of a patched time.sleep's calls:
    subprocess sleeps too, a millisecond and up, while it waits out a git
    that has shut its pipes and not yet gone, which is none of the retry's."""
    return [c.args[0] for c in slept.call_args_list if c.args and c.args[0] >= 0.25]


class Kept(unittest.TestCase):
    def setUp(self):
        self.ws = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.ws, ignore_errors=True)
        version.configure(workspace=self.ws, state=self.ws / ".state", write_json=lambda *a, **k: None)
        version._git_kept.clear()
        self.p = self.ws / "app"
        self.p.mkdir()
        subprocess.run([*GIT, "init", "-q", "-b", "main", str(self.p)], check=True)
        self.commit("0.1.0\n")
        self.calls = 0
        real = subprocess.run

        def counted(*a, **k):
            if a and a[0][:1] == ["git"]:
                self.calls += 1
            return real(*a, **k)
        self.real, version.subprocess.run = version.subprocess.run, counted
        self.addCleanup(setattr, version.subprocess, "run", self.real)

    def commit(self, text, name="VERSION"):
        (self.p / name).write_text(text)
        subprocess.run([*GIT, "-C", str(self.p), "add", name], check=True)
        subprocess.run([*GIT, "-C", str(self.p), "commit", "-qm", "c"], check=True)

    def count(self):
        return version._git("app", "rev-list", "--count", "HEAD")

    def test_a_history_read_that_fails_is_tried_again_and_never_kept(self):
        # A push landing that moment failed one read, which was said
        # as no history and kept as the answer.
        fails = [2]
        real = version.subprocess.run

        def flaky(*a, **k):
            if a and a[0][:1] == ["git"] and fails[0]:
                fails[0] -= 1
                return subprocess.CompletedProcess(a[0], 128, "", "fatal: bad object")
            return real(*a, **k)
        version.subprocess.run = flaky
        with unittest.mock.patch.object(version.time, "sleep"):
            self.assertIsNone(self.count(), "two failures in a row: cannot tell")
            self.assertEqual(self.count(), "1", "the failure was not kept: the next ask asks again")
            fails[0] = 1
            version._git_kept.clear()
            self.assertEqual(self.count(), "1", "one failure: the second try answers")

    def test_a_plain_no_is_an_answer_asked_once_with_no_wait(self):
        # A path the commit does not hold, and a folder that is no
        # repository: git's words say so, and neither is a failure to wait
        # half a second on and ask again (every version read of a space
        # with no VERSION file did, each time).
        (self.ws / "bare").mkdir()
        with unittest.mock.patch.object(version.time, "sleep") as slept:
            self.assertIsNone(version._git("app", "show", "HEAD:NOSUCH"))
            self.assertEqual(self.calls, 1, "the commit holds no such path: asked once")
            self.assertIsNone(version._git("bare", "rev-parse", "--git-dir"))
            self.assertEqual(self.calls, 2, "no repository there: asked once")
            self.assertIsNone(version._git("app", "rev-parse", "--verify", "--quiet", "refs/tags/v9.9.9"))
            self.assertIsNone(version._git("app", "symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD"))
            self.assertEqual(self.calls, 4, "a ref that is not there, asked quietly: each asked once")
            self.assertEqual(waited(slept), [])

    def test_a_repository_with_no_commit_yet_is_asked_once_with_no_wait(self):
        # A space just made: every read about its history fails, and each
        # waited half a second to fail again (a bug filed there took two
        # seconds, its version four). Its own files say there is no commit.
        new = self.ws / "new"
        new.mkdir()
        subprocess.run([*GIT, "init", "-q", "-b", "main", str(new)], check=True)
        self.calls = 0
        with unittest.mock.patch.object(version.time, "sleep") as slept:
            self.assertIsNone(version._git("new", "rev-list", "--count", "HEAD"))
            self.assertIsNone(version._git("new", "log", "-1", "--format=%h"))
            self.assertEqual(self.calls, 2, "no commit yet: each asked once")
            # ...and kept while its files stand as they are: a git there is
            # no cheaper for having nothing to say.
            self.assertIsNone(version._git("new", "rev-list", "--count", "HEAD"))
            self.assertEqual(self.calls, 2, "the same question again: not asked")
            self.assertEqual(waited(slept), [])
        # ...and its first commit is seen at once, and a failure after it is
        # one to ask again as before.
        (new / "a").write_text("a\n")
        subprocess.run([*GIT, "-C", str(new), "add", "a"], check=True)
        subprocess.run([*GIT, "-C", str(new), "commit", "-qm", "c"], check=True)
        self.assertEqual(version._git("new", "rev-list", "--count", "HEAD"), "1")
        self.assertFalse(version._unborn(version._git_stamp(str(new))))
        self.assertFalse(version._unborn(version._git_stamp(str(self.p))))
        self.assertFalse(version._unborn(None))

    def test_a_history_read_is_asked_once_while_nothing_moves(self):
        self.assertEqual(self.count(), "1")
        self.assertEqual(self.count(), "1")
        self.assertEqual(self.calls, 1)

    def test_a_commit_is_seen_at_once(self):
        self.assertEqual(self.count(), "1")
        self.commit("0.1.1\n")
        self.assertEqual(self.count(), "2")

    def test_a_tag_is_seen_at_once(self):
        self.assertEqual(version._git("app", "tag", "-l", "v0.1.0"), "")
        subprocess.run([*GIT, "-C", str(self.p), "tag", "v0.1.0"], check=True)
        self.assertEqual(version._git("app", "tag", "-l", "v0.1.0"), "v0.1.0")

    def test_a_branch_switch_is_seen_at_once(self):
        subprocess.run([*GIT, "-C", str(self.p), "checkout", "-qb", "side"], check=True)
        self.commit("x\n", "other")
        self.assertEqual(self.count(), "2")
        subprocess.run([*GIT, "-C", str(self.p), "checkout", "-q", "main"], check=True)
        self.assertEqual(self.count(), "1")

    def test_a_remote_ref_moving_is_seen_at_once(self):
        head = subprocess.run([*GIT, "-C", str(self.p), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        self.assertIsNone(version._git("app", "rev-parse", "--verify", "-q", "origin/main"))
        subprocess.run([*GIT, "-C", str(self.p), "update-ref", "refs/remotes/origin/main", head], check=True)
        self.assertEqual(version._git("app", "rev-parse", "--verify", "-q", "origin/main"), head)

    def test_the_working_tree_is_always_asked(self):
        version._git("app", "status", "--porcelain")
        version._git("app", "status", "--porcelain")
        self.assertEqual(self.calls, 2)

    def test_a_write_is_never_kept(self):
        version._git("app", "tag", "v9")
        version._git("app", "tag", "-d", "v9")
        self.assertEqual(version._git("app", "tag", "-l", "v9"), "", "a tag made and deleted is gone")
        self.assertEqual(self.calls, 3)


if __name__ == "__main__":
    unittest.main()
