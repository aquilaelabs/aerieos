"""What a push would add to its remote is read from the remote's own word
and the controller's copy, never from the tree.

The hold for what looks like a secret and the space's "sessions do not
change CI workflow files" both read a range: the commits a push sends,
against what the remote already holds. The base of that range was the
tree's own remote-tracking ref, a plain file a session writes, and a source
written as anything but a branch's name was passed over. Either made the
range empty, and with no range nothing was read: the push went out past
both. The remote is asked now, every source is resolved, and a push whose
range cannot be made is refused."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import gitrelay  # noqa: E402
import pushscan  # noqa: E402

ENV = dict({k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
           GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0",
           GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
           GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
# A line the push scan holds, the mildest of its kinds.
FLAGGED = "contact = owner@corp-internal.io\n"


def git(cwd, *args, ok=True):
    r = subprocess.run(["git", *args], cwd=str(cwd), env=ENV, capture_output=True, text=True, check=False, timeout=60)
    if ok and r.returncode:
        raise AssertionError(f"git {' '.join(args)}: {r.stderr}")
    return r.stdout.strip()


class PushReads(unittest.TestCase):
    def setUp(self):
        top = Path(tempfile.mkdtemp(prefix="push-reads-"))
        self.addCleanup(shutil.rmtree, top, True)
        self.ws, state = top / "ws", top / "state"
        self.ws.mkdir()
        state.mkdir()
        self.remote, self.tree = self.ws / "origin.git", self.ws / "proj"
        git(self.ws, "init", "--quiet", "--bare", "-b", "main", str(self.remote))
        git(self.ws, "init", "--quiet", "-b", "main", str(self.tree))
        (self.tree / "README").write_text("one\n")
        git(self.tree, "add", "README")
        git(self.tree, "commit", "--quiet", "-m", "first")
        git(self.tree, "remote", "add", "origin", str(self.remote))
        git(self.tree, "push", "--quiet", "origin", "main")
        git(self.tree, "fetch", "--quiet", "origin")
        # The work: a workflow file changed, and a line the scan holds.
        git(self.tree, "checkout", "--quiet", "-b", "work")
        (self.tree / ".github" / "workflows").mkdir(parents=True)
        (self.tree / ".github" / "workflows" / "ci.yml").write_text("on: push\njobs: {}\n")
        (self.tree / "notes.txt").write_text(FLAGGED)
        git(self.tree, "add", "-A")
        git(self.tree, "commit", "--quiet", "-m", "work")
        self.work = git(self.tree, "rev-parse", "work")
        # The two modules as the server hands them their places, put back after.
        was = {m: dict(vars(m)) for m in (gitrelay, pushscan)}
        self.addCleanup(lambda: [vars(m).update({k: v for k, v in was[m].items() if not k.startswith("__")}) for m in was])
        pushscan.configure(state=state, write_json=lambda p, d: Path(p).write_text(json.dumps(d)))
        gitrelay.configure(state=state, workspace=self.ws, push_record=lambda p: None, token_helper=lambda p, u: [],
                           parse_url=lambda u: None, host_of=lambda u: "", git_env=None)

    def push(self, *args, **kw):
        return gitrelay.run("proj", str(self.tree), "push", list(args), **kw)

    def held(self, *args):
        got = self.push(*args, scan="only")
        self.assertIn("held", got, got)
        return sorted({f.get("path") for f in got["held"]})

    def there(self, ref="refs/heads/work"):
        return git(self.ws, f"--git-dir={self.remote}", "rev-parse", "--verify", "--quiet", ref, ok=False)

    def refused_for_its_workflow(self, *args):
        got = self.push(*args, scan=False, workflows=False)
        self.assertIn("changes CI workflow files (.github/workflows/ci.yml)", got.get("error", ""), got)

    def test_the_trees_own_tracking_ref_decides_nothing(self):
        self.assertEqual(self.held("origin", "work"), ["notes.txt"])
        self.refused_for_its_workflow("origin", "work")
        # What a session can write in a tree it owns: the remote's branch
        # said to be at the commit being pushed already.
        git(self.tree, "update-ref", "refs/remotes/origin/work", self.work)
        self.assertEqual(self.held("origin", "work"), ["notes.txt"], "the range is the remote's, whatever the tree says")
        self.refused_for_its_workflow("origin", "work")
        got = self.push("origin", "work", scan=True, workflows=False)
        self.assertIn("changes CI workflow files", got.get("error", ""), got)
        self.assertEqual(self.there(), "", "nothing went out")
        # ...and with the workflow guard off for this push, the hold still holds it.
        got = self.push("origin", "work", scan=True)
        self.assertEqual([f.get("path") for f in got.get("held", [])], ["notes.txt"], got)
        self.assertEqual(self.there(), "")

    def test_a_source_is_read_as_the_commit_it_names_however_it_is_written(self):
        for spec in ("work", "refs/heads/work", "HEAD", "HEAD:work", f"{self.work}:refs/heads/work", "work~0:refs/heads/work",
                     "work^0:work", "+work~0:refs/heads/work", "work~0:refs/heads/another"):
            with self.subTest(spec=spec):
                self.assertEqual(self.held("origin", spec), ["notes.txt"])
                self.refused_for_its_workflow("origin", spec)
        self.assertEqual(self.held("origin"), ["notes.txt"], "the bare push is of the branch HEAD is on")
        self.assertEqual(self.there(), "")
        self.assertEqual(self.there("refs/heads/another"), "")

    def test_a_push_that_cannot_be_read_is_refused_not_passed(self):
        for spec, said in (("nosuch:refs/heads/work", "'nosuch' names no commit"), ("work~99:refs/heads/work", "names no commit"),
                           ("work:refs/heads/a..b", "is not a branch to push to")):
            with self.subTest(spec=spec):
                got = self.push("origin", spec, scan=True, workflows=False)
                self.assertIn(said, got.get("error", ""), got)
        # A remote that will not say what it holds (the network, the host, a
        # token it turned away): nothing is taken for granted of it.
        real = gitrelay._git
        gitrelay._git = lambda d, *a, **k: ({"code": 128, "out": "", "err": "fatal: unable to access the remote\n"}
                                            if a and a[0] == "ls-remote" else real(d, *a, **k))
        got = self.push("origin", "work", scan=True, workflows=False)
        self.assertIn("did not say what it holds", got.get("error", ""), got)
        self.assertEqual(self.there(), "")

    def test_a_line_one_commit_added_and_a_later_one_took_out_is_still_read(self):
        git(self.tree, "checkout", "--quiet", "-b", "tidy", "main")
        (self.tree / "scratch.txt").write_text(FLAGGED)
        git(self.tree, "add", "-A")
        git(self.tree, "commit", "--quiet", "-m", "a line by mistake")
        (self.tree / "scratch.txt").write_text("nothing here\n")
        git(self.tree, "commit", "--quiet", "-am", "taken out again")
        self.assertNotIn("corp-internal", git(self.tree, "diff", "main", "tidy"), "the two ends do not show it")
        self.assertEqual(self.held("origin", "tidy"), ["scratch.txt"], "it goes to the remote in the branch's history")

    def test_the_base_is_what_the_remote_holds_now_fetched_where_the_tree_never_sees_it(self):
        # Somebody else pushed to the branch since this tree last looked.
        other = self.ws / "other"
        git(self.ws, "clone", "--quiet", str(self.remote), str(other))
        git(other, "checkout", "--quiet", "-b", "work")
        (other / "theirs.txt").write_text("theirs\n")
        git(other, "add", "-A")
        git(other, "commit", "--quiet", "-m", "theirs")
        git(other, "push", "--quiet", "origin", "work")
        theirs = git(other, "rev-parse", "work")
        before = gitrelay.refs(self.tree / ".git")
        self.assertEqual(self.held("origin", "+work"), ["notes.txt"])
        self.refused_for_its_workflow("origin", "+work")
        self.assertEqual(gitrelay.refs(self.tree / ".git"), before, "the tree's refs are as they were")
        self.assertEqual(git(self.tree, "cat-file", "-t", theirs, ok=False), "", "and their commit is not in its objects")
        self.assertEqual(self.there(), theirs)

    def test_an_approved_push_is_of_the_commits_a_person_was_shown(self):
        got = self.push("origin", "work", scan=True)
        self.assertEqual([f.get("path") for f in got.get("held", [])], ["notes.txt"], got)
        self.assertEqual(got.get("read"), {"refs/heads/work": self.work}, "the hold says what it read")
        # The branch moves between the hold and the Approve: what would go
        # now nobody was shown, and it does not go.
        (self.tree / "later.txt").write_text("api_key = sk-live-0123456789abcdef0123456789abcdef\n")
        git(self.tree, "add", "-A")
        git(self.tree, "commit", "--quiet", "-m", "later")
        r = self.push("origin", "work", scan=False, only=got["read"])
        self.assertIn("has changed since it was read and approved", r.get("error", ""), r)
        self.assertEqual(self.there(), "")
        # Back at what was read, the approved push goes, unread a second time.
        git(self.tree, "reset", "--quiet", "--hard", self.work)
        r = self.push("origin", "work", scan=False, only=got["read"])
        self.assertEqual(r.get("code"), 0, r)
        self.assertEqual(self.there(), self.work)
        # An approval for another branch's commits is none for this one.
        git(self.tree, "checkout", "--quiet", "-b", "next")
        (self.tree / "next.txt").write_text("next\n")
        git(self.tree, "add", "-A")
        git(self.tree, "commit", "--quiet", "-m", "next")
        r = self.push("origin", "next", scan=False, only=got["read"])
        self.assertIn("has changed since it was read", r.get("error", ""), r)
        self.assertEqual(self.there("refs/heads/next"), "")

    def test_what_sends_nothing_is_not_read_and_an_ordinary_push_goes(self):
        d = gitrelay._shadow("proj", False)
        for flags, pos in ((["--delete"], ["origin", "work"]), (["-d"], ["origin", "work"]), ([], ["origin", ":work"])):
            self.assertEqual(gitrelay._pushed(d, flags, pos, "refs/heads/work", "work"), [])
        git(self.tree, "checkout", "--quiet", "-b", "plain", "main")
        (self.tree / "app.py").write_text("print('hello')\n")
        git(self.tree, "add", "-A")
        git(self.tree, "commit", "--quiet", "-m", "plain")
        got = self.push("origin", "plain", scan=True, workflows=False)
        self.assertEqual(got.get("code"), 0, got)
        self.assertEqual(self.there("refs/heads/plain"), git(self.tree, "rev-parse", "plain"))
        # The second push of it reads only what is new, against what the remote now holds.
        (self.tree / "app.py").write_text("print('hello again')\n")
        git(self.tree, "commit", "--quiet", "-am", "more")
        self.assertEqual(self.held("origin", "plain"), [])
        self.assertEqual(self.push("origin", "plain", scan=True, workflows=False).get("code"), 0)


if __name__ == "__main__":
    unittest.main()
