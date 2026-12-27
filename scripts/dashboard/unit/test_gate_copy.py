"""A gate judges one tree: aerie tests preflight copies the working tree as it
stands when the gate starts (gate_copy) and runs the unit tier, the suites
and the rules' checks from that copy. The copy is the tree as git records it
at HEAD plus everything the tree has changed, added or dropped since; what
git ignores stays behind, but for the code map. An edit after the copy is
made reaches nothing the gate reads."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

LIB = os.path.join(os.path.dirname(__file__), "..", "..", "lib", "preflight.sh")


def sh(script, cwd):
    return subprocess.run(["bash", "-c", script], cwd=cwd, capture_output=True, text=True, check=False,
                          env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"})


class OneTree(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = os.path.join(self.tmp.name, "repo")
        os.mkdir(self.repo)
        for name, text in (("kept.txt", "as committed\n"), ("edited.txt", "before\n"), ("staged.txt", "before\n"),
                           ("dropped.txt", "to be removed\n"), (".gitignore", "ignored/\n.bb-map/\n")):
            Path(self.repo, name).write_text(text)
        made = sh("git init -q -b main . && git add -A && git commit -q -m first", self.repo)
        self.assertEqual(made.returncode, 0, made.stderr)
        Path(self.repo, "edited.txt").write_text("after\n")
        Path(self.repo, "staged.txt").write_text("after, and staged\n")
        sh("git add staged.txt && rm dropped.txt", self.repo)
        os.makedirs(os.path.join(self.repo, "sub dir"))
        Path(self.repo, "sub dir", "new file.txt").write_text("added, never committed\n")
        os.makedirs(os.path.join(self.repo, "ignored"))
        Path(self.repo, "ignored", "big.bin").write_text("a build's output\n")
        os.makedirs(os.path.join(self.repo, ".bb-map"))
        Path(self.repo, ".bb-map", "coverage.json").write_text("{}\n")

    def copy(self):
        r = sh(f'source "{LIB}"; TMPDIR="{self.tmp.name}" gate_copy "{self.repo}"', self.repo)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.addCleanup(lambda: sh(f'source "{LIB}"; gate_copy_gone "{self.repo}" "{r.stdout}"', self.repo))
        return r.stdout

    def test_the_copy_is_the_tree_as_it_stands(self):
        c = self.copy()
        self.assertRegex(c, r"/bb-gatetree\.\w{6}/tree$")
        read = lambda *p: Path(c, *p).read_text()   # noqa: E731
        self.assertEqual(read("kept.txt"), "as committed\n")
        self.assertEqual(read("edited.txt"), "after\n", "an edit not yet committed")
        self.assertEqual(read("staged.txt"), "after, and staged\n", "one staged")
        self.assertEqual(read("sub dir", "new file.txt"), "added, never committed\n", "a file git does not hold yet")
        self.assertFalse(os.path.exists(os.path.join(c, "dropped.txt")), "one removed is not there")
        self.assertFalse(os.path.exists(os.path.join(c, "ignored")), "what git ignores stays behind")
        self.assertEqual(read(".bb-map", "coverage.json"), "{}\n", "but for the code map")
        # ...and git answers in it as in the tree: the checks that ask what
        # the branch changed are asked there.
        said = sh("git status --porcelain", c).stdout
        for line in (" M edited.txt", " M staged.txt", " D dropped.txt", "?? \"sub dir/\""):
            self.assertIn(line, said)

    def test_an_edit_after_the_copy_reaches_nothing_in_it(self):
        c = self.copy()
        Path(self.repo, "edited.txt").write_text("changed while the gate ran\n")
        Path(self.repo, "late.txt").write_text("made while the gate ran\n")
        self.assertEqual(Path(c, "edited.txt").read_text(), "after\n")
        self.assertFalse(os.path.exists(os.path.join(c, "late.txt")))

    def test_taken_away_it_leaves_nothing_in_gits_record(self):
        c = self.copy()
        self.assertIn(c, sh("git worktree list", self.repo).stdout)
        sh(f'source "{LIB}"; gate_copy_gone "{self.repo}" "{c}"', self.repo)
        self.assertFalse(os.path.exists(os.path.dirname(c)))
        self.assertNotIn("bb-gatetree", sh("git worktree list", self.repo).stdout)
        # ...and only a gate's own copy is ever removed by it.
        sh(f'source "{LIB}"; gate_copy_gone "{self.repo}" "{self.repo}"', self.repo)
        self.assertTrue(os.path.exists(os.path.join(self.repo, "kept.txt")))

    def test_a_tree_that_is_no_repository_has_no_copy(self):
        bare = os.path.join(self.tmp.name, "plain")
        os.mkdir(bare)
        r = sh(f'source "{LIB}"; TMPDIR="{self.tmp.name}" gate_copy "{bare}"', bare)
        self.assertEqual((r.returncode, r.stdout), (1, ""), "the gate then reads the tree itself")


if __name__ == "__main__":
    unittest.main()
