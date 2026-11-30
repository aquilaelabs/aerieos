"""What a node's sync may not put under a tree's .git on the controller: the
files that name another place as the repository, beside the hooks, the top
.git file and the links it already refused; and a file's mode is its
permission bits alone."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import wssync  # noqa: E402


class Guard(unittest.TestCase):
    def test_what_repoints_the_repository_is_refused(self):
        for rel in (".git/commondir", ".git/gitdir", ".git/objects/info/alternates",
                    ".git/objects/info/http-alternates", "sub/.git/commondir",
                    ".git/modules/x/commondir", ".git/modules/x/objects/info/alternates"):
            self.assertTrue(wssync.git_guard(rel, ""), rel)

    def test_what_was_refused_still_is(self):
        self.assertTrue(wssync.git_guard(".git", ""))
        self.assertTrue(wssync.git_guard(".git/hooks/pre-commit", ""))
        self.assertTrue(wssync.git_guard(".git/refs/heads/x", "../../elsewhere"))
        self.assertTrue(wssync.git_guard("a/b", "../../../etc/passwd"))

    def test_a_repositorys_own_files_and_a_worktrees_pointers_are_synced(self):
        for rel in (".git/HEAD", ".git/index", ".git/config", ".git/packed-refs", ".git/refs/heads/main",
                    ".git/objects/ab/cdef", ".git/objects/pack/pack-1.pack", ".git/objects/info/packs",
                    ".git/info/exclude", ".git/logs/HEAD", ".git/worktrees/w/commondir", ".git/worktrees/w/gitdir",
                    ".git/worktrees/w/HEAD", "src/commondir", "docs/gitdir", "a.txt"):
            self.assertEqual(wssync.git_guard(rel, ""), "", rel)

    def test_a_synced_files_mode_is_its_permission_bits_alone(self):
        src = open(wssync.__file__, encoding="utf-8").read()
        self.assertEqual(re.findall(r"& 0o7777", src), [], "no setuid, setgid or sticky bit comes across")
        self.assertGreaterEqual(len(re.findall(r"& 0o777\b", src)), 2)


if __name__ == "__main__":
    unittest.main()
