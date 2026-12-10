"""A tree the version calls dirty says which files make it so.

A file nobody added counts as much as an edit, and a copy of the space can
hold one its other copy does not: the version read +SHA.dirty over a tree
whose own git status was empty, and nothing named the file. The facts name
a few and count the rest, and aerie version prints them. In a scratch
repository."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import version  # noqa: E402

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
VERBS = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib", "version-verbs.py"))


class DirtyNamed(unittest.TestCase):
    def setUp(self):
        self.ws = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.ws, ignore_errors=True)
        p = mock.patch.object(version.time, "sleep", lambda s: None)
        p.start()
        self.addCleanup(p.stop)
        st = self.ws / ".state"
        st.mkdir()
        version.configure(workspace=self.ws, state=st, write_json=lambda *_a, **_k: None)
        self.app = self.ws / "app"
        self.app.mkdir()
        self.git("init", "-q", "-b", "main")
        (self.app / "VERSION").write_text("1.2.0\n")
        (self.app / "a.txt").write_text("a\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "start")

    def git(self, *a):
        return subprocess.run(["git", "-C", str(self.app), *a], capture_output=True, text=True,
                              env={**os.environ, **GIT_ENV}, check=True).stdout.strip()

    def test_a_clean_tree_names_nothing(self):
        v = version.render("app")
        self.assertEqual((v["dirty"], v["dirty_files"], v["dirty_count"]), (False, [], 0))

    def test_a_file_nobody_added_is_named_as_that(self):
        (self.app / "left-here.log").write_text("x\n")
        v = version.render("app")
        self.assertTrue(v["dirty"])
        self.assertEqual(v["dirty_files"], ["left-here.log (not in git)"])
        self.assertTrue(v["forms"]["semver"].endswith(".dirty"))

    def test_an_edit_and_a_removal_are_named_and_the_rest_counted(self):
        (self.app / "a.txt").write_text("b\n")
        (self.app / "VERSION").unlink()
        for i in range(version.DIRTY_NAMED + 2):
            (self.app / f"new{i:02}.txt").write_text("x\n")
        repo = version._repo("app")
        self.assertIn("a.txt (changed)", repo["dirty_files"])
        self.assertIn("VERSION (deleted)", repo["dirty_files"])
        self.assertEqual(len(repo["dirty_files"]), version.DIRTY_NAMED)
        self.assertEqual(repo["dirty_count"], version.DIRTY_NAMED + 4)

    def test_the_verb_prints_them(self):
        (self.app / "left-here.log").write_text("x\n")
        env = {**os.environ, "DASHBOARD_STATE": str(self.ws / ".state"), "AERIE_WORKSPACE": str(self.ws),
               "AERIE_VERSION_PROJECT": "app", "BUILDERBOT_ROLE": "controller"}
        env.pop("AERIE_RELAYED", None)
        here = os.path.join(os.path.dirname(VERBS), "..", "dashboard", "version.py")
        for relayed, tail in (("", ""), ("1", ", in the controller's copy of this space")):
            p = subprocess.run([sys.executable, VERBS, here, "app"], capture_output=True, text=True,
                               timeout=60, check=False, cwd=str(self.app),
                               env={**env, **({"AERIE_RELAYED": relayed} if relayed else {})})
            self.assertIn("  uncommitted       left-here.log (not in git)" + tail + "\n", p.stdout, p.stdout + p.stderr)
        p = subprocess.run([sys.executable, VERBS, here, "app", "--json"], capture_output=True, text=True,
                           timeout=60, check=False, cwd=str(self.app), env=env)
        self.assertEqual(json.loads(p.stdout)["dirty_files"], ["left-here.log (not in git)"], p.stderr)


if __name__ == "__main__":
    unittest.main()
