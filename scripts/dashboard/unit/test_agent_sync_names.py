"""The agent's workspace sync holds every name and path the controller
sends to the workspace itself: a space is a folder of the workspace's own or
a worktree's unit, and a file's path stays inside its tree. The folders are
made, and handed to their owner, by root, so a name spelled `../etc` by a
controller that was taken over was a folder outside the workspace made and
given away."""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import agentpkg  # noqa: E402

AGENT = agentpkg.load("sync_names")
node_sync = AGENT.module("wssync")


class Ctl:
    def __init__(self):
        self.answer = {"mode": "sync", "projects": {}, "reads": {}}
        self.asked = []

    def call(self, verb, body, timeout=0):
        self.asked.append((verb, dict(body)))
        if body.get("action") == "projects":
            return 200, json.loads(json.dumps(self.answer))
        return 404, {"error": "not asked for in this test"}


class Agent:
    def __init__(self, data):
        self.state = {"stores": {"data": data}}
        self.ctl = Ctl()
        self.hello_at = 1

    def hello_again(self, why):
        self.hello_at = 0

    def session_account(self):
        return ""


class Names(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="syncnames-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ws = os.path.join(self.tmp, "workspace")
        os.makedirs(self.ws)
        self.agent = Agent(os.path.join(self.tmp, "data"))
        self.s = node_sync.WorkspaceSync(self.agent, root=self.ws)

    def test_a_name_is_a_folder_of_the_workspaces_own(self):
        for good in ("web", "My.Space-2", "a", ".worktrees/web/u_0123abcd", ".worktrees/web/u_0123abcd-claude-2"):
            self.assertTrue(node_sync.name_held(good), good)
        for bad in ("../etc", "/etc", "..", ".", "", "a/b", "web/../../etc", ".ssh", ".worktrees/web/../../x",
                    "../etc/systemd/system/ssh.service.d", "web\0x"):
            self.assertFalse(node_sync.name_held(bad), repr(bad))

    def test_a_path_stays_inside_its_tree(self):
        for good in ("a.txt", "src/a.py", ".git/HEAD", "a b/c"):
            self.assertTrue(node_sync.rel_held(good), good)
        for bad in ("../x", "/etc/passwd", "a/../../x", "a//b", "./a", "a/.", "", "a\0b", "..", "a/.."):
            self.assertFalse(node_sync.rel_held(bad), repr(bad))
            self.assertTrue(node_sync.skipped(bad), "and such a path is never read, written or removed")

    def test_a_space_named_out_of_the_workspace_is_not_synced(self):
        outside = os.path.join(self.tmp, "outside")
        self.agent.ctl.answer = {"mode": "sync", "reads": {"../read-me": 1},
                                 "projects": {"web": 1, "../outside": 1, "/abs": 1, "..": 1}}
        self.s.asked_at = 0.0
        self.s.step()
        self.assertEqual(sorted(self.s.projects), ["web"])
        self.assertFalse(os.path.exists(outside), "nothing was made outside the workspace")
        asked = [b.get("project") for v, b in self.agent.ctl.asked if b.get("action") != "projects"]
        self.assertTrue(all(p == "web" for p in asked), asked)

    def test_a_file_named_out_of_its_tree_is_not_fetched_or_linked(self):
        top = os.path.join(self.ws, "web")
        os.makedirs(top)
        p = node_sync.Project("web", os.path.join(self.tmp, "web.json"))
        for rel in ("../escaped.txt", "/abs.txt", "a/../../b"):
            with self.assertRaises(OSError):
                self.s.fetch(p, top, rel, "0" * 64, 0o644)
            with self.assertRaises(OSError):
                self.s.place_link(top, rel, "target")
        self.assertEqual(os.listdir(self.tmp).count("escaped.txt"), 0)
        self.assertEqual(os.listdir(self.ws), ["web"])

    def test_only_a_tree_under_the_workspace_is_handed_to_its_owner(self):
        self.s.owner = lambda: (os.getuid(), os.getgid())
        outside = os.path.join(self.tmp, "outside")
        os.makedirs(outside)
        self.assertEqual(self.s.claim(outside), 0)
        self.assertEqual(self.s.claim(self.ws), 0, "nor the workspace's own folder")
        link = os.path.join(self.ws, "linked")
        os.symlink(outside, link)
        self.assertEqual(self.s.claim(link), 0)


if __name__ == "__main__":
    unittest.main()
