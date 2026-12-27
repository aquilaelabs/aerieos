"""An edit in another repository of a session's space is judged by that
repository, by its path there, whichever tree of it the session has.

bb-work-note files each edit under a repository and a path in it: the
overlap notes compare those across sessions, and a repository's house rules
that fire on a path are said from them. Another repository of the space was
recognized by its own folder alone. A session whose trees are worktrees
(every session but its space's owner's first) edits its own worktree of
that repository, which matched nothing: the edit was filed under the
session's own repository by an absolute path, no rule of either repository
fired, and nobody was told two sessions had one file open."""
import importlib.machinery
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


note = load("bb_work_note_where", os.path.join(HERE, "..", "bb-work-note"))
WS = "/workspace"


class Where(unittest.TestCase):
    def test_a_session_in_worktrees_has_each_edit_under_its_repository(self):
        env = {"AERIE_TREE": f"{WS}/.worktrees/alpha/u_0123abcd-codex", "WORKSPACE": WS, "AERIE_WORKS": "site docs"}
        for path, want in (
                (f"{WS}/.worktrees/alpha/u_0123abcd-codex/src/a.py", ("", "src/a.py")),
                (f"{WS}/.worktrees/site/u_0123abcd-codex/src/pages/index.astro", ("site", "src/pages/index.astro")),
                (f"{WS}/.worktrees/docs/u_0123abcd-codex/README.md", ("docs", "README.md")),
                # The same file in another session's worktree, or in the repository's own folder, is the same name.
                (f"{WS}/.worktrees/site/u_9999ffff-2/src/pages/index.astro", ("site", "src/pages/index.astro")),
                (f"{WS}/site/src/pages/index.astro", ("site", "src/pages/index.astro"))):
            with self.subTest(path=path):
                self.assertEqual(note.where(path, "alpha", env), want)

    def test_the_owners_first_session_is_as_it_was(self):
        env = {"AERIE_TREE": f"{WS}/alpha", "WORKSPACE": WS, "AERIE_WORKS": "site"}
        self.assertEqual(note.where(f"{WS}/alpha/src/a.py", "alpha", env), ("", "src/a.py"))
        self.assertEqual(note.where(f"{WS}/site/cgi/get", "alpha", env), ("site", "cgi/get"))

    def test_what_is_no_repository_of_the_space_is_left_by_its_whole_path(self):
        env = {"AERIE_TREE": f"{WS}/alpha", "WORKSPACE": WS, "AERIE_WORKS": "site"}
        for path in ("/etc/hosts", f"{WS}/other/a.py", f"{WS}/.worktrees/other/u_0123abcd-codex/a.py",
                     f"{WS}/.worktrees/site/loose-file", f"{WS}/alpha-site/x.py", f"{WS}/site-2/x.py"):
            with self.subTest(path=path):
                self.assertEqual(note.where(path, "alpha", env), ("", path))
        # A session of one repository names no other.
        self.assertEqual(note.where(f"{WS}/site/x.py", "alpha", {"AERIE_TREE": f"{WS}/alpha", "WORKSPACE": WS}), ("", f"{WS}/site/x.py"))
        # Worktrees kept somewhere else are found there.
        env = {"AERIE_TREE": "/mnt/pool/wt/alpha/u_1", "WORKSPACE": WS, "AERIE_WORKS": "site", "AERIE_WORKTREES": "/mnt/pool/wt"}
        self.assertEqual(note.where("/mnt/pool/wt/site/u_1/a.py", "alpha", env), ("site", "a.py"))


if __name__ == "__main__":
    unittest.main()
