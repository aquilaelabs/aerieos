"""What git says of a project is kept while its HEAD and its config stand:
a file made in .git (git's own lock, the sync's record) moves the folder's
time and nothing these facts are read from, and asking git again for it
made every status poll of a tree in use three forks dearer."""
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import server  # noqa: E402


class Kept(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = pathlib.Path(self.tmp.name)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.d)], check=True)
        server._git_facts_kept.clear()
        self.asked = []
        real = server.gitview.read
        self.patch = mock.patch.object(server.gitview, "read", lambda d, *a, **k: self.asked.append(a[0]) or real(d, *a, **k))
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        server._git_facts_kept.clear()
        self.tmp.cleanup()

    def test_a_file_made_in_git_does_not_ask_again(self):
        first = server._git_facts(self.d)
        self.assertTrue(first[0])
        self.assertEqual(first[5], "main")
        n = len(self.asked)
        (self.d / ".git" / ".bbsync-state").write_text("moved")
        os.utime(self.d / ".git", (1, 1))
        self.assertEqual(server._git_facts(self.d), first)
        self.assertEqual(len(self.asked), n, "git was asked again though neither HEAD nor config moved")

    def test_a_branch_switch_and_a_remote_ask_again(self):
        server._git_facts(self.d)
        subprocess.run(["git", "-C", str(self.d), "symbolic-ref", "HEAD", "refs/heads/next"], check=True)
        self.assertEqual(server._git_facts(self.d)[5], "next")
        subprocess.run(["git", "-C", str(self.d), "remote", "add", "origin", "https://example.org/a/b.git"], check=True)
        got = server._git_facts(self.d)
        self.assertTrue(got[1])
        self.assertEqual(got[2], "example.org")

    def test_nothing_is_kept_past_its_time_and_trees_differ(self):
        first = server._git_facts(self.d)
        n = len(self.asked)
        stamp, at, facts = server._git_facts_kept[str(self.d)]
        server._git_facts_kept[str(self.d)] = (stamp, at - server.GIT_FACTS_S * 1.5 - 1, facts)
        self.assertEqual(server._git_facts(self.d), first)
        self.assertGreater(len(self.asked), n)
        spans = {server._git_facts_for(pathlib.Path(f"/workspace/p{i}")) for i in range(40)}
        self.assertGreater(len(spans), 5)
        self.assertTrue(all(server.GIT_FACTS_S <= s <= server.GIT_FACTS_S * 1.5 for s in spans))


if __name__ == "__main__":
    unittest.main()
