"""The sync's own file in a worktree, whichever coding agent's it is: in the
folder git keeps for that worktree, never beside the files, where git status
read it as untracked."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agentpkg  # noqa: E402

wssync = agentpkg.load("wssync_worktree").module("wssync")


def git(d, *a):
    return subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t", *a], capture_output=True, text=True, check=True).stdout


class Worktree(unittest.TestCase):
    def setUp(self):
        self.d = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        self.repo, self.tree = os.path.join(self.d, "repo"), os.path.join(self.d, "tree")
        os.makedirs(self.repo)
        git(self.repo, "init", "-q")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "one")
        git(self.repo, "worktree", "add", "-q", self.tree)

    def say(self, top):
        p = types.SimpleNamespace(rev=3, moving=[], ready=True, error="")
        wssync.WorkspaceSync.say(types.SimpleNamespace(), p, top, 5.0)

    def test_it_is_in_gits_own_folder_and_status_is_clean(self):
        open(os.path.join(self.tree, ".bbsync-state"), "w").close()      # left by an agent from before
        self.say(self.tree)
        self.assertEqual(git(self.tree, "status", "--porcelain"), "")
        with open(os.path.join(self.repo, ".git", "worktrees", "tree", ".bbsync-state"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["rev"], 3)
        self.say(self.repo)
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")

    def test_a_git_file_that_names_anywhere_else_is_not_followed(self):
        away = os.path.join(self.d, "away")
        shaped = os.path.join(self.d, "x", ".git", "worktrees", "link")
        os.makedirs(away)
        os.makedirs(os.path.dirname(shaped))
        os.symlink(away, shaped)
        f = os.path.join(self.tree, ".git")
        for said in (f"gitdir: {away}\\n", f"gitdir: {shaped}\\n", "gitdir: ../repo/.git/worktrees/tree\\n", "gitdir: /nowhere/.git/worktrees/a\\n", "", "x" * 9000):
            with open(f, "w", encoding="utf-8") as out:
                out.write(said.replace("\\n", "\n"))
            self.assertEqual(wssync.worktree_git(f), "", said[:60])
            self.say(self.tree)
            self.assertEqual(os.listdir(away), [])



class Lost(unittest.TestCase):
    """A worktree git has on the node and the controller has no folder for
    was asked about for good and never sent: this copy's record said every
    file had gone up. And a folder a removal left, git's record of it gone,
    was named to the controller as a worktree."""

    def setUp(self):
        self.d = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        self.repo = os.path.join(self.d, "web")
        self.tree = os.path.join(self.d, ".worktrees", "web", "u_0123abcd")
        os.makedirs(self.repo)
        git(self.repo, "init", "-q")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "one")
        git(self.repo, "worktree", "add", "-q", self.tree)
        self.left = os.path.join(self.d, ".worktrees", "web", "u_0123abcd-2")
        os.makedirs(self.left)
        with open(os.path.join(self.left, ".git"), "w", encoding="utf-8") as out:
            out.write(f"gitdir: {self.repo}/.git/worktrees/u_0123abcd-2\n")
        ctl = types.SimpleNamespace(call=lambda verb, body, timeout=0: (404, {"error": "no such worktree"}))
        self.s = wssync.WorkspaceSync(types.SimpleNamespace(state={"stores": {"data": os.path.join(self.d, "data")}}, ctl=ctl),
                                      root=self.d)
        self.s.owner = lambda: None

    def test_only_a_folder_git_has_a_worktree_for_is_named(self):
        self.assertEqual(self.s.local_worktrees(["web"]), [".worktrees/web/u_0123abcd"])

    def test_a_worktree_the_controller_has_no_folder_for_is_sent_whole_once(self):
        p = wssync.Project(".worktrees/web/u_0123abcd", os.path.join(self.d, "rec.json"))
        p.ready, p.rev = True, 4
        said = []
        with mock.patch.object(wssync, "log", said.append), mock.patch.object(wssync, "log_once", lambda key, msg: said.append(msg)):
            self.s.pull(p, self.tree)
            self.assertFalse(p.ready, "started over, so its first copy sends the tree")
            self.assertIn("sent whole", said[-1])
            p.ready = True
            self.s.pull(p, self.tree)
            self.assertTrue(p.ready, "once: a controller that still refuses it is not sent the tree every two minutes")
            self.assertIn("404: no such worktree", said[-1])


class MadeHere(unittest.TestCase):
    """A worktree made on a node goes up without its .git line, and the
    controller writes its own. That line coming back as a change is not one
    this copy takes or is behind for: held, it kept the copy's revision
    where it was and the node asking again on every pass, for good."""

    def setUp(self):
        self.d = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        self.top = os.path.join(self.d, "tree")
        os.makedirs(self.top)
        with open(os.path.join(self.top, ".git"), "w", encoding="utf-8") as out:
            out.write("gitdir: /workspace/web/.git/worktrees/u_0123abcd-2\n")
        self.answer = {"rev": 9, "changes": [[".git", "a" * 64, 52, 0o644, "", False]]}
        self.status = 200
        ctl = types.SimpleNamespace(call=lambda verb, body, timeout=0: (self.status, self.answer))
        self.s = wssync.WorkspaceSync(types.SimpleNamespace(state={"stores": {"data": os.path.join(self.d, "data")}}, ctl=ctl),
                                      root=self.d)
        self.s.fetch = lambda *a: self.fail("the controller's .git line was fetched over this one")

    def unit(self, name):
        p = wssync.Project(name, os.path.join(self.d, "rec.json"))
        p.ready, p.rev = True, 4
        return p

    def test_the_controllers_git_line_is_not_a_change_held(self):
        p = self.unit(".worktrees/web/u_0123abcd-2")
        self.s.pull(p, self.top)
        self.assertEqual(p.rev, 9, "the copy is at the controller's revision")
        self.assertFalse(p.hinted, "and does not ask again on the next pass")
        with open(os.path.join(self.top, ".git"), encoding="utf-8") as f:
            self.assertIn("u_0123abcd-2", f.read())

    def test_a_worktree_without_one_takes_it(self):
        os.remove(os.path.join(self.top, ".git"))
        took = []
        self.s.fetch = lambda p, top, rel, sha, mode: took.append(rel) or sha
        self.s.agree = lambda *a: None
        p = self.unit(".worktrees/web/u_0123abcd-2")
        self.s.pull(p, self.top)
        self.assertEqual(took, [".git"])
        self.assertEqual(p.rev, 9)

    def test_a_copy_held_by_the_same_paths_asks_at_the_slow_pace_and_says_which(self):
        p = self.unit("web")
        self.s.fetch = lambda *a: self.fail("fetched over a change made here")
        said = []
        with mock.patch.object(wssync, "log", said.append):
            self.s.pull(p, self.top)
            self.assertTrue(p.hinted, "held for the first time: a push may send it, so the next pass asks")
            self.assertEqual(said, [])
            self.s.pull(p, self.top)
            self.assertFalse(p.hinted, "the same path held again: asked about at the slow pace, not on every pass")
            self.s.pull(p, self.top)
        self.assertEqual(len(said), 1, "said once, not on every pass")
        self.assertIn("'.git'", said[0])
        self.assertIn("held at revision 4", said[0])
        self.assertEqual(p.rev, 4)
        self.answer = {"rev": 9, "changes": []}
        self.s.pull(p, self.top)
        self.assertEqual((p.rev, p.held), (9, ()), "and it moves on once nothing holds it")

    def test_a_copy_the_controller_refuses_asks_at_the_slow_pace_and_says_why(self):
        p = self.unit(".worktrees/web/u_0123abcd-2")
        self.status, self.answer = 403, {"error": "web is not a space this node holds as a synced copy"}
        said = []
        with mock.patch.object(wssync, "log_once", lambda key, msg: said.append(msg)):
            self.s.pull(p, self.top)
        self.assertFalse(p.hinted)
        self.assertLess(wssync.time.monotonic() - p.pulled_at, wssync.PULL_EVERY, "asked: not asked again on the next pass")
        self.assertIn("403: web is not a space", said[0])
        self.assertEqual(p.rev, 4)
        self.status, self.answer, p.pulled_at = 502, {}, 0.0
        self.s.pull(p, self.top)
        self.assertTrue(p.hinted, "a controller that was not reached is asked again")

    def test_a_space_s_own_tree_still_holds_what_changed_on_both_sides(self):
        p = self.unit("web")
        self.s.fetch = lambda *a: self.fail("fetched over a change made here")
        self.s.pull(p, self.top)
        self.assertEqual(p.rev, 4)
        self.assertTrue(p.hinted)


if __name__ == "__main__":
    unittest.main()
