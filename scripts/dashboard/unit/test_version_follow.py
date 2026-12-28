"""aerie version follow: what a release
owes once it is out, done by each repository of the space in its own
.aerie/after-release, handed the tag and a checkout of it, none waiting on
another; a repository outside the space is never run, and --check says what
is still owed."""
import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
AERIE = HERE.parent.parent / "aerie"
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.test", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.test", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


class Follow(unittest.TestCase):
    def setUp(self):
        self.ws = Path(tempfile.mkdtemp())
        self.state = Path(tempfile.mkdtemp())
        # A space of two repositories, alpha and beta, and gamma beside it in no space of theirs.
        (self.state / "projects.json").write_text(json.dumps({"projects": {
            "alpha": {"state": "live"}, "beta": {"state": "live"}, "gamma": {"state": "live"}, "sp": {"state": "repos"}}}))
        (self.state / "project-repos.json").write_text(json.dumps({"projects": {"sp": {"members": ["alpha", "beta"]}}}))
        for r in ("alpha", "beta", "gamma"):
            d = self.ws / r
            d.mkdir()
            self.git(d, "init", "-q", "-b", "main")
            (d / "VERSION").write_text("1.0.0\n")
            (d / ".aerie").mkdir()
            s = d / ".aerie" / "after-release"
            s.write_text("#!/bin/sh\n"
                         f"[ \"${{2:-}}\" = --check ] && {{ echo \"{r} owes $1\"; exit 1; }}\n"
                         f"echo \"{r} did $1 with $(cat \"$AERIE_RELEASE_TREE/VERSION\")\" >> \"{self.ws}/done\"\n"
                         f"echo \"{r} did $1\"\n")
            s.chmod(0o755)
            self.git(d, "add", "-A")
            self.git(d, "commit", "-q", "-m", "start")
        self.git(self.ws / "alpha", "tag", "-a", "v1.0.0", "-m", "1.0.0")

    def git(self, d, *a):
        subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, env={**os.environ, **GIT_ENV})

    def follow(self, *a):
        env = {**os.environ, **GIT_ENV, "WORKSPACE": str(self.ws), "DASHBOARD_STATE": str(self.state),
               "AERIE_PROJECT": "alpha", "AERIE_VERSION_PROJECT": "alpha", "AERIE_RELAYED": "1"}
        return subprocess.run(["bash", str(AERIE), "version", "follow", *a], cwd=str(self.ws / "alpha"),
                              capture_output=True, text=True, env=env, check=False)

    def test_check_asks_each_repository_of_the_space_and_none_outside_it(self):
        p = self.follow("v1.0.0", "--check")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("alpha: alpha owes v1.0.0", p.stdout)
        self.assertIn("beta: beta owes v1.0.0", p.stdout)
        self.assertNotIn("gamma", p.stdout + p.stderr)
        self.assertFalse((self.ws / "done").exists())
        # ...and the checkout it was handed is gone.
        self.assertEqual(subprocess.run(["git", "-C", str(self.ws / "alpha"), "worktree", "list"], capture_output=True,
                                        text=True, check=True).stdout.count("\n"), 1)

    def do(self):
        """The verb's own function with the release said to be out and the
        space's repositories to be alpha and beta, which it asks a dashboard."""
        src = AERIE.read_text()
        fns = "\n".join(re.search(rf"^{n}\(\) \{{\n.*?^\}}\n", src, re.M | re.S).group(0) for n in ("follow_part", "version_follow"))
        settings = self.ws / "settings"
        settings.write_text("#!/bin/sh\necho '{\"space_repos\": [\"alpha\", \"beta\"]}'\n")
        settings.chmod(0o755)
        return subprocess.Popen(["bash", "-c", "set -euo pipefail\n" + fns + """
cmd_forge() { echo "https://git.example/releases/tag/$3"; }
product_unset() { :; }
log() { echo "$*"; }
warn() { echo "$*"; }
die() { echo "$*"; exit 1; }
version_follow alpha v1.0.0""", str(settings)], env={**os.environ, **GIT_ENV, "WORKSPACE": str(self.ws)}, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True)

    def test_a_part_that_waits_on_a_person_holds_no_other(self):
        """alpha's part ends only once beta's has: one after the other, it never would."""
        s = self.ws / "alpha" / ".aerie" / "after-release"
        s.write_text("#!/bin/sh\necho 'waits for an Approve on the bell'\nn=0\n"
                     f"until grep -qs beta '{self.ws}/done'; do n=$((n + 1)); [ $n -lt 100 ] || {{ echo 'nobody answered'; exit 1; }}; sleep 0.1; done\n"
                     "echo 'answered'\n")
        p = self.do()
        out, _ = p.communicate(timeout=60)
        self.assertEqual(p.returncode, 0, out)
        for line in ("  alpha: waits for an Approve on the bell", "  alpha: answered", "  beta: beta did v1.0.0",
                     "v1.0.0 is followed in every repository that carries .aerie/after-release"):
            self.assertIn(line, out.splitlines())
        self.assertEqual((self.ws / "done").read_text(), "beta did v1.0.0 with 1.0.0\n")

    def test_one_part_that_failed_is_said_and_the_others_are_done(self):
        s = self.ws / "alpha" / ".aerie" / "after-release"
        s.write_text("#!/bin/sh\necho 'its ask ran out'\nexit 1\n")
        p = self.do()
        out, _ = p.communicate(timeout=60)
        self.assertEqual(p.returncode, 1, out)
        self.assertIn("  alpha: its ask ran out", out)
        self.assertIn("  beta: beta did v1.0.0", out)
        self.assertIn("a repository's part for v1.0.0 did not finish", out)
        self.assertEqual(subprocess.run(["git", "-C", str(self.ws / "alpha"), "worktree", "list"], capture_output=True,
                                        text=True, check=True).stdout.count("\n"), 1)

    def test_a_tag_this_repository_has_not_is_refused(self):
        p = self.follow("v9.9.9", "--check")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("no tag v9.9.9 here", p.stdout + p.stderr)

    def test_a_node_the_controller_does_not_answer_says_so(self):
        # On a node the space's repositories are the controller's to say; when
        # it gives no answer the verb says that, never ending without a word.
        env = {"PATH": os.environ["PATH"], "HOME": tempfile.mkdtemp(), **GIT_ENV, "WORKSPACE": str(self.ws),
               "AERIE_ROLE": "node", "AERIE_PROJECT": "alpha", "AERIE_VERSION_PROJECT": "alpha",
               "AERIE_CONTROLLER": "http://127.0.0.1:1", "AERIE_CONTROLLER_WAIT": "0"}
        p = subprocess.run(["bash", str(AERIE), "version", "follow", "v1.0.0", "--check"], cwd=str(self.ws / "alpha"),
                           capture_output=True, text=True, env=env, check=False)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("the space's repositories could not be read", p.stdout + p.stderr)
        self.assertNotIn("owes v1.0.0", p.stdout)

    def test_a_relayed_verb_with_no_sign_in_ends_at_its_sentence(self):
        # On a node with nothing to sign in with, a relayed verb says so and
        # ends: it used to go on to the controller with no header and wait
        # out its patience (ninety seconds) for a refusal.
        env = {"PATH": os.environ["PATH"], "HOME": tempfile.mkdtemp(), **GIT_ENV, "WORKSPACE": str(self.ws),
               "AERIE_ROLE": "node", "AERIE_PROJECT": "alpha", "AERIE_CONTROLLER": "http://127.0.0.1:1"}
        p = subprocess.run(["bash", str(AERIE), "settings", "--json"], cwd=str(self.ws / "alpha"),
                           capture_output=True, text=True, env=env, check=False, timeout=20)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertRegex(p.stderr, r"dashboard is not running|no dashboard credential")
        self.assertNotIn("waiting up to", p.stderr)

    def test_the_space_lists_its_repositories_for_the_verb(self):
        p = subprocess.run(["python3", str(HERE.parent.parent / "lib" / "settings-verbs.py"), "show", str(HERE.parent), "alpha"],
                           env={**os.environ, "DASHBOARD_STATE": str(self.state), "AERIE_SETTINGS_JSON": "1",
                                "PYTHONPATH": str(HERE.parent.parent / "lib"), "AERIE_WORKSPACE": str(self.ws)},
                           capture_output=True, text=True, check=False)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout).get("space_repos"), ["alpha", "beta"])


if __name__ == "__main__":
    unittest.main()
