"""A session's trees of its space's other repositories are laid out when it
starts, as the tree it starts in is.

bb-session makes every worktree with no files in it (nothing of a
repository's own configuration runs outside a view), and the session that
first enters one lays its files out. Only the tree it started in was, so in
a space of several repositories every session that is not its owner's first
had each other repository as a folder holding a .git file and nothing else:
it read the owner's own tree instead, git status there said every file was
deleted, and a commit made there took them all off that branch."""
import importlib.machinery
import importlib.util
import inspect
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


session = load("bb_session_works", os.path.join(ROOT, "nodes", "bb-session"))
ME = "u_0123abcd"
ENV = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": "/nonexistent", "GIT_CONFIG_GLOBAL": "/dev/null",
       "GIT_CONFIG_NOSYSTEM": "1"}


def git(cwd, *argv):
    r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *argv],
                       cwd=cwd, capture_output=True, text=True, check=False, env=ENV)
    return r


class Works(unittest.TestCase):
    def setUp(self):
        self.ws = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.ws, True)
        self.c = {"WORKSPACE": self.ws}
        self.trees = {}
        # A space of three repositories, and a session that is not its
        # owner's first: its tree of each is a worktree made with no files.
        for repo in ("alpha", "site", "docs", "other"):
            src = os.path.join(self.ws, repo)
            os.makedirs(os.path.join(src, "src"))
            for name in ("README.md", "VERSION", "src/a.py", "src/b.py"):
                with open(os.path.join(src, name), "w") as f:
                    f.write(f"{repo} {name}\n")
            self.assertEqual(git(src, "init", "-q", "-b", "main", ".").returncode, 0)
            git(src, "add", "-A")
            self.assertEqual(git(src, "commit", "-qm", "one").returncode, 0)
            wt = os.path.join(self.ws, ".worktrees", repo, f"{ME}-codex")
            os.makedirs(os.path.dirname(wt))
            r = git(src, "worktree", "add", "--no-checkout", "-b", "codex/t", wt)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.trees[repo] = wt
        self.a = {"project": "alpha", "cwd": self.trees["alpha"], "works": ["site", "docs"]}
        self.env = dict(ENV, AERIE_WORK_DIRS=f"{self.trees['site']} {self.trees['docs']} ")

    def files(self, wt):
        return sorted(n for n in os.listdir(wt) if n != ".git")

    def test_every_tree_of_the_session_is_laid_out_when_it_starts(self):
        for repo in ("alpha", "site", "docs"):
            self.assertEqual(self.files(self.trees[repo]), [], "made with no files")
        self.assertEqual(session.works_unfilled(self.c, self.a, self.env), [self.trees["site"], self.trees["docs"]])
        session.fill_trees(self.c, self.a, self.env)
        for repo in ("alpha", "site", "docs"):
            wt = self.trees[repo]
            self.assertEqual(self.files(wt), ["README.md", "VERSION", "src"], repo)
            self.assertEqual(git(wt, "status", "--porcelain").stdout, "", f"{repo}: the tree is its branch's, nothing deleted")
            self.assertFalse(session.worktree_unfilled(wt))
        self.assertEqual(session.works_unfilled(self.c, self.a, self.env), [])
        # One that holds a person's work is never laid out again: a second
        # start changes nothing in a tree that is filled.
        with open(os.path.join(self.trees["site"], "README.md"), "w") as f:
            f.write("mine, not committed\n")
        session.fill_trees(self.c, self.a, self.env)
        with open(os.path.join(self.trees["site"], "README.md")) as f:
            self.assertEqual(f.read(), "mine, not committed\n")
        # The session that starts is handed to this, and to nothing less.
        self.assertIn("fill_trees(c, a, env)", inspect.getsource(session.enter))

    def test_a_commit_in_a_tree_laid_out_adds_its_file_and_takes_none(self):
        # What the empty tree cost, held from the other side: in a tree with
        # no index a commit of one new file is that file alone, every other
        # gone from the branch.
        wt = self.trees["docs"]
        with open(os.path.join(wt, "new.md"), "w") as f:
            f.write("new\n")
        git(wt, "add", "new.md")
        self.assertEqual(git(wt, "commit", "-qm", "two").returncode, 0)
        gone = git(wt, "show", "--stat", "--format=", "HEAD").stdout
        self.assertIn("4 deletions", gone, "the fault this file is about: an unfilled tree's commit drops the rest")
        # The same in a tree this session was given filled.
        session.fill_trees(self.c, self.a, self.env)
        wt = self.trees["site"]
        with open(os.path.join(wt, "new.md"), "w") as f:
            f.write("new\n")
        git(wt, "add", "new.md")
        self.assertEqual(git(wt, "commit", "-qm", "two").returncode, 0)
        kept = git(wt, "show", "--stat", "--format=", "HEAD").stdout
        self.assertIn("1 file changed, 1 insertion", kept)
        self.assertNotIn("deletion", kept)

    def test_only_its_own_trees_of_the_repositories_it_works_in_are_touched(self):
        # The names come from the session's own environment: each is held to
        # a worktree of a repository this session works in, so a path that
        # is another space's, a repository's own folder or no folder at all
        # is never laid out from here.
        bare = os.path.join(self.ws, "elsewhere")
        os.makedirs(bare)
        for said in (self.trees["other"],                                   # a repository this session does not work in
                     os.path.join(self.ws, "site"),                         # a repository's own folder
                     bare, "/", "", "site", f".worktrees/site/{ME}-codex",   # no worktree, or not said whole
                     os.path.join(self.ws, ".worktrees", "site", "..", "other", f"{ME}-codex"),   # said through another's
                     os.path.join(self.ws, ".worktrees", "site-2", f"{ME}-codex")):              # a name that only starts the same
            with self.subTest(said=said):
                self.assertEqual(session.works_unfilled(self.c, self.a, dict(ENV, AERIE_WORK_DIRS=said)), [])
        self.assertEqual(session.works_unfilled(self.c, self.a, ENV), [], "a session of one repository names none")
        self.assertEqual(session.works_unfilled(self.c, dict(self.a, works=[]), self.env), [], "nor one that works in no other")
        session.fill_trees(self.c, dict(self.a, works=[]), dict(ENV, AERIE_WORK_DIRS=self.trees["other"]))
        self.assertEqual(self.files(self.trees["other"]), [])
        self.assertEqual(self.files(self.trees["alpha"]), ["README.md", "VERSION", "src"], "the tree it starts in, as before")

    def test_a_tree_git_cannot_lay_out_is_said_and_the_rest_still_are(self):
        # Its branch gone from under it: said in a sentence, and the next
        # tree is laid out all the same.
        shutil.rmtree(os.path.join(self.ws, "site", ".git", "worktrees", f"{ME}-codex", "refs"), ignore_errors=True)
        with open(os.path.join(self.ws, "site", ".git", "worktrees", f"{ME}-codex", "HEAD"), "w") as f:
            f.write("ref: refs/heads/never-was\n")
        r = subprocess.run([sys.executable, "-c",
                            "import importlib.machinery,importlib.util\n"
                            f"l=importlib.machinery.SourceFileLoader('s',{os.path.join(ROOT, 'nodes', 'bb-session')!r})\n"
                            "sp=importlib.util.spec_from_loader('s',l); m=importlib.util.module_from_spec(sp); l.exec_module(m)\n"
                            f"m.fill_trees({self.c!r}, {self.a!r}, {self.env!r})\n"],
                           capture_output=True, text=True, check=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"the files of {self.trees['site']} were not laid out", r.stderr)
        self.assertIn("before anything is committed there", r.stderr)
        self.assertEqual(self.files(self.trees["docs"]), ["README.md", "VERSION", "src"])


if __name__ == "__main__":
    unittest.main()
