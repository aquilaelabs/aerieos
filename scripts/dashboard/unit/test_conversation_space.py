"""A conversation is its space's: every agent keeps its conversations in the
account's one home, which the account's sessions on a node share, and one
went on with a conversation of another space in its own session's view. The
hooks stamp a conversation with the tree it was first heard in, and a
session of another space refuses its prompts and its tool calls."""
import importlib.machinery
import importlib.util
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.join(HERE, "..")
sys.path[:0] = [DASH, os.path.join(DASH, "..", "lib")]
_loader = importlib.machinery.SourceFileLoader("bb_agent_hook_space", os.path.join(DASH, "bb-agent-hook"))
HOOK = importlib.util.module_from_spec(importlib.util.spec_from_loader(_loader.name, _loader))
_loader.exec_module(HOOK)

SID = "3e6b18ef-1c31-47f8-a479-ae94d73c5ead"


class Space(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)

    def at(self, tree, proj, works=""):
        env = {"HOME": self.home, "AERIE_TREE": tree, "AERIE_WORKS": works, "WORKSPACE": "/workspace"}
        with mock.patch.dict(os.environ, env):
            return HOOK.elsewhere("gemini", SID, proj)

    def test_a_conversation_begun_in_one_space_is_refused_in_another(self):
        self.assertEqual(self.at("/workspace/.worktrees/media/u_0123abcd-gemini", "media"), "", "first heard here: stamped, and let through")
        self.assertEqual(self.at("/workspace/.worktrees/media/u_0123abcd-gemini", "media"), "")
        why = self.at("/workspace/.worktrees/board/u_0123abcd-gemini", "board")
        self.assertIn("belongs to the session on media", why)
        self.assertIn("this session is on board", why)
        self.assertEqual(self.at("/workspace/.worktrees/media/u_0123abcd-gemini", "media"), "", "and still its own space's")

    def test_within_a_space_it_may_move_between_its_trees(self):
        self.at("/workspace/media", "media")
        self.assertEqual(self.at("/workspace/.worktrees/media/u_0123abcd-2", "media"), "", "another slot's worktree")
        self.assertEqual(self.at("/workspace/.worktrees/notes/u_0123abcd", "notes", works="media notes"), "", "another repository of the same space")

    def test_a_tree_outside_the_workspace_or_no_conversation_refuses_nothing(self):
        self.at("/srv/elsewhere", "media")
        self.assertEqual(self.at("/workspace/board", "board"), "")
        with mock.patch.dict(os.environ, {"HOME": self.home, "AERIE_TREE": "/workspace/board"}):
            self.assertEqual(HOOK.elsewhere("gemini", "", "board"), "")

    def test_every_carried_agents_hooks_refuse_it_in_their_own_words(self):
        import glob
        import io
        import json
        packs = sorted(glob.glob(os.path.join(DASH, "..", "..", "test", "agent-packs", "*", "bbtool.json")))
        self.assertTrue(packs)
        for p in packs:
            with open(p, encoding="utf-8") as f:
                name = json.load(f)["name"]
            row = HOOK.adapter(name)
            if not row or "prompt" not in ((row.get("hooks") or {}).get("events") or {"prompt": 1}):
                continue
            where = HOOK.PAYLOADS.get((row.get("hooks") or {}).get("payload")) if isinstance((row.get("hooks") or {}).get("payload"), str) else (row.get("hooks") or {}).get("payload")
            key = (where or {}).get("session") or "session_id"
            key = key[0] if isinstance(key, list) else key
            if "." in str(key):
                continue
            with self.subTest(agent=name):
                shutil.rmtree(os.path.join(self.home, ".cache"), True)
                said = []
                for tree, proj in (("/workspace/media", "media"), ("/workspace/board", "board")):
                    out, err = io.StringIO(), io.StringIO()
                    env = {"HOME": self.home, "AERIE_TREE": tree, "AERIE_WORKS": "", "WORKSPACE": "/workspace"}
                    with mock.patch.dict(os.environ, env), mock.patch.object(sys, "stdin", io.StringIO(json.dumps({key: SID}))), \
                            mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err), \
                            mock.patch.object(HOOK, "handed", lambda *a, **k: []), mock.patch.object(HOOK, "turn_opens", lambda *a, **k: True), \
                            mock.patch.object(HOOK, "briefed", lambda *a, **k: ""):
                        code = HOOK.main([name, "prompt", proj, "u_0123abcd"])
                    said.append((code, out.getvalue() + err.getvalue()))
                self.assertNotIn("belongs to the session on", said[0][1], "its own space: taken")
                self.assertIn("belongs to the session on media", said[1][1], f"another space: refused ({said[1]})")


if __name__ == "__main__":
    unittest.main()
