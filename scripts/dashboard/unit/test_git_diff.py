"""The Git view's diff of one file (git.diff): an untracked file is shown
as added from a bounded read of it, a binary one is said to be binary, a
link is never read through, and a changed file too large to compare is
refused before git is asked."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import git  # noqa: E402

ME = ["-c", "user.name=t", "-c", "user.email=t@example.test"]


def sh(*argv):
    return subprocess.run(argv, capture_output=True, text=True, check=True).stdout


class Diff(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = self.tmp / "repo"
        sh("git", "init", "-q", "-b", "main", str(self.repo))
        (self.repo / "a.txt").write_text("one\n")
        sh("git", "-C", str(self.repo), "add", "-A")
        sh("git", "-C", str(self.repo), *ME, "commit", "-q", "-m", "one")
        was = (git.STATE, git.paths)
        git.STATE, git.paths = self.tmp / "state", None
        (self.tmp / "state").mkdir()
        self.addCleanup(lambda: (setattr(git, "STATE", was[0]), setattr(git, "paths", was[1])))

    def test_an_untracked_file_is_every_line_added(self):
        (self.repo / "new.txt").write_text("alpha\nbeta\n")
        got = git.diff(self.repo, "new.txt")
        self.assertEqual(got["diff"], "diff --git a/new.txt b/new.txt\nnew file mode 100644\n--- /dev/null\n+++ b/new.txt\n"
                                      "@@ -0,0 +1,2 @@\n+alpha\n+beta\n")
        (self.repo / "empty.txt").write_text("")
        self.assertEqual(git.diff(self.repo, "empty.txt")["diff"], "diff --git a/empty.txt b/empty.txt\nnew file mode 100644\n")

    def test_a_large_untracked_file_is_read_to_the_cap_alone(self):
        big = self.repo / "big.log"
        with open(big, "wb") as f:
            f.write(b"line of the log\n" * 10)
            f.truncate(4_000_000_000)        # sparse: four gigabytes nobody wrote
        opened = []
        real = os.fdopen

        def counting(fd, *a, **k):
            f = real(fd, *a, **k)
            # The file's own reads: git's few small files are read too.
            if not os.path.samestat(os.fstat(f.fileno()), os.stat(big)):
                return f
            read = f.read
            f = _Reads(f, lambda n=-1: opened.append(n) or read(n))
            return f
        os.fdopen = counting
        self.addCleanup(setattr, os, "fdopen", real)
        got = git.diff(self.repo, "big.log")
        self.assertEqual(opened, [git.DIFF_MAX + 1], "one bounded read")
        self.assertIn("Binary files /dev/null and b/big.log differ", got["diff"])

    def test_a_long_text_file_is_cut_with_a_line_saying_so(self):
        (self.repo / "long.txt").write_text("0123456789\n" * 40_000)
        got = git.diff(self.repo, "long.txt")["diff"]
        self.assertLess(len(got), git.DIFF_MAX + 400)
        self.assertIn("cut at 200kB", got)
        self.assertTrue(got.startswith("diff --git a/long.txt b/long.txt\n"))

    def test_a_link_is_named_and_never_read_through(self):
        secret = self.tmp / "outside.txt"
        secret.write_text("not the repository's\n")
        os.symlink(secret, self.repo / "link.txt")
        got = git.diff(self.repo, "link.txt")["diff"]
        self.assertIn(f"+{secret}\n", got)
        self.assertNotIn("not the repository's", got)

    def test_a_changed_file_is_compared_unless_it_is_too_large(self):
        (self.repo / "a.txt").write_text("one\ntwo\n")
        self.assertIn("+two", git.diff(self.repo, "a.txt")["diff"])
        was = git.DIFF_FILE_MAX
        git.DIFF_FILE_MAX = 4
        self.addCleanup(setattr, git, "DIFF_FILE_MAX", was)
        self.assertEqual(git.diff(self.repo, "a.txt"), {"error": "that file is too large to show its change here"})
        # What the last commit holds counts as much as what the tree holds.
        (self.repo / "a.txt").write_text("")
        git.DIFF_FILE_MAX = 3
        self.assertIn("too large", git.diff(self.repo, "a.txt").get("error", ""))
        self.assertEqual(git.diff(self.repo, "nowhere.txt"), {"error": "not a file this repository reports"})


class _Reads:
    """A file whose read is counted, everything else its own."""

    def __init__(self, f, read):
        self._f, self.read = f, read

    def __enter__(self):
        self._f.__enter__()
        return self

    def __exit__(self, *a):
        return self._f.__exit__(*a)

    def __getattr__(self, name):
        return getattr(self._f, name)


if __name__ == "__main__":
    unittest.main()
