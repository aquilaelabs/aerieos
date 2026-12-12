"""Link, to a repository that already holds work: it is linked where it holds
this space's own history, pushed to only as a fast-forward or not at all, and
refused where the two share no commit. Nothing is ever forced, so nothing the
repository holds is replaced. Real git throughout, the far side a bare
repository in a folder."""
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import forges  # noqa: E402
import git as guard  # noqa: E402
import projects  # noqa: E402

ME = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.test",
          GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.test")


def run(cmd, cwd=None, timeout=120, env=None, split_err=False, register=None):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env=env, timeout=timeout, check=False, stdin=subprocess.DEVNULL)
    out, err = p.stdout or "", p.stderr or ""
    if not split_err:
        out, err = out + err, ""
    return {"cmd": shlex.join(cmd), "code": p.returncode, "out": out, "err": err}


def git(*a, cwd=None):
    return subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True, env=ME, stdin=subprocess.DEVNULL).stdout.strip()


class Adopt(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        ws, state = self.tmp / "ws", self.tmp / "state"
        ws.mkdir()
        state.mkdir()
        projects.configure(run=run, workspace=ws, agent_keys=lambda: [], gh_authed=lambda: False,
                           ensure_deploy_alias=lambda *a: "", project_name=re.compile(r"[A-Za-z0-9._-]+"),
                           state=state, home=self.tmp, write_json=lambda p, d: Path(p).write_text(json.dumps(d)))
        was = (guard.STATE, guard.paths)
        guard.STATE, guard.paths = state, None
        self.addCleanup(lambda: setattr(guard, "STATE", was[0]) or setattr(guard, "paths", was[1]))
        self.here, self.far = ws / "app", self.tmp / "far.git"
        self.here.mkdir()
        git("init", "-q", "-b", "main", cwd=self.here)
        self.commit(self.here, "one")
        self.one = git("rev-parse", "HEAD", cwd=self.here)
        git("init", "-q", "--bare", "-b", "main", str(self.far))
        self.forge = forges.forge_of("example.test")

    def commit(self, tree, word):
        (Path(tree) / f"{word}.txt").write_text(word + "\n")
        git("add", "-A", cwd=tree)
        git("commit", "-qm", word, cwd=tree)
        return git("rev-parse", "HEAD", cwd=tree)

    def far_has(self, ref="refs/heads/main"):
        r = subprocess.run(["git", "--git-dir", str(self.far), "rev-parse", "-q", "--verify", ref], capture_output=True, text=True, check=False)
        return r.stdout.strip()

    def seed(self, sha, ref="refs/heads/main"):
        """The far repository given this space's history up to `sha`."""
        git("push", "-q", str(self.far), f"{sha}:{ref}", cwd=self.here)

    def other_side(self, word):
        """A commit made on the far side, on top of what it holds."""
        w = self.tmp / "elsewhere"
        if not w.exists():
            git("clone", "-q", str(self.far), str(w))
        sha = self.commit(w, word)
        git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=w)
        return sha

    def link(self):
        return projects._link(str(self.here), "app", self.forge, "example.test", "owner/app", str(self.far), False, False)

    def test_an_empty_repository_is_pushed_to_as_before(self):
        err, note = self.link()
        self.assertEqual((err, note), ("", "pushed main"))
        self.assertEqual(self.far_has(), self.one)

    def test_one_at_this_spaces_commit_is_linked_with_nothing_to_push(self):
        self.seed(self.one)
        err, note = self.link()
        self.assertEqual(err, "")
        self.assertIn("nothing to push", note)
        self.assertEqual(guard.remotes(self.here), ["origin"])
        self.assertEqual(guard.config_get(self.here, "branch.main.remote"), "origin", "the branch follows the repository's own")
        self.assertEqual(git("rev-parse", "refs/remotes/origin/main", cwd=self.here), self.one)

    def test_one_behind_is_given_the_commits_it_lacks(self):
        self.seed(self.one)
        two = self.commit(self.here, "two")
        three = self.commit(self.here, "three")
        err, note = self.link()
        self.assertEqual(err, "")
        self.assertIn("2 commits here that it lacks: pushed", note)
        self.assertEqual(self.far_has(), three)
        self.assertEqual(git("merge-base", "--is-ancestor", two, three, cwd=self.here), "")

    def test_one_ahead_is_linked_and_nothing_is_pushed(self):
        self.seed(self.one)
        there = self.other_side("theirs")
        err, note = self.link()
        self.assertEqual(err, "")
        self.assertIn("nothing pushed", note)
        self.assertIn("1 commit this space lacks. Pull", note)
        self.assertEqual(self.far_has(), there, "what it holds is as it was")
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.here), self.one, "and the space is not moved either")
        self.assertEqual(git("rev-parse", "refs/remotes/origin/main", cwd=self.here), there, "its view of the repository is there to pull")
        self.assertEqual(guard.config_get(self.here, "branch.main.merge"), "refs/heads/main")

    def test_two_that_moved_apart_are_linked_and_nothing_is_pushed(self):
        self.seed(self.one)
        there = self.other_side("theirs")
        self.commit(self.here, "mine")
        err, note = self.link()
        self.assertEqual(err, "")
        self.assertIn("nothing pushed", note)
        self.assertIn("Merge origin/main in the Git view, then Push", note)
        self.assertEqual(self.far_has(), there)

    def test_a_branch_it_does_not_have_is_pushed_beside_its_own(self):
        self.seed(self.one, "refs/heads/trunk")
        two = self.commit(self.here, "two")
        err, note = self.link()
        self.assertEqual(err, "")
        self.assertIn("main is pushed as a new branch beside trunk: pushed", note)
        self.assertEqual(self.far_has(), two)
        self.assertEqual(self.far_has("refs/heads/trunk"), self.one, "its own branch is untouched")

    def test_one_with_no_commit_in_common_is_refused_and_left_alone(self):
        w = self.tmp / "stranger"
        w.mkdir()
        git("init", "-q", "-b", "main", cwd=w)
        theirs = self.commit(w, "stranger")
        git("push", "-q", str(self.far), "HEAD:refs/heads/main", cwd=w)
        err, note = self.link()
        self.assertIn("shares no commit with this space, so nothing is linked", err)
        self.assertEqual(note, "")
        self.assertEqual(self.far_has(), theirs)
        self.assertEqual(guard.remotes(self.here), [], "no remote is set")
        self.assertEqual(git("for-each-ref", "refs/remotes", cwd=self.here), "", "and what was fetched to compare is gone")

    def test_a_space_on_no_branch_or_with_no_commit_says_what_to_do(self):
        self.seed(self.one)
        git("checkout", "-q", "--detach", cwd=self.here)
        err, _ = self.link()
        self.assertIn("on no branch", err)
        self.assertEqual(guard.remotes(self.here), [])
        fresh = self.here.parent / "fresh"
        fresh.mkdir()
        git("init", "-q", "-b", "main", cwd=fresh)
        err, _ = projects._link(str(fresh), "fresh", self.forge, "example.test", "owner/app", str(self.far), False, False)
        self.assertIn("clone that repository as a new space instead", err)

    def test_nothing_a_link_does_is_a_forced_push(self):
        with open(projects.__file__, encoding="utf-8") as f:
            src = f.read()
        body = src[src.index("def _held_already("):src.index("def unlink(")]
        for word in ("--force", '"-f"', "+HEAD", "--mirror", "force-with-lease"):
            self.assertNotIn(word, body, word)


if __name__ == "__main__":
    unittest.main()
