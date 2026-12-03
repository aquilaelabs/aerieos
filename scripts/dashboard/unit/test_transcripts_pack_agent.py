"""A pack agent's conversations are read back as a shipped agent's are:
the copy its Stop hook keeps in its own folder of the tree's transcripts
is listed under its name and read by the shape of log its manifest says
(pack format 6, agent.log). The reader walked the shipped agents' folders
alone, so a pack's agent had nothing in the Sessions view and nothing to
resume."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import agents  # noqa: E402
import toolpacks  # noqa: E402
import transcripts  # noqa: E402

with open(os.path.join(os.path.dirname(__file__), "packformat", "6", "dunlin.json"), encoding="utf-8") as _f:
    DUNLIN = toolpacks.validate(json.load(_f))[0]["pack_agent"]


class PackAgent(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        ws, st, home = self.tmp / "ws", self.tmp / "state", self.tmp / "home"
        st.mkdir()
        saved = {k: getattr(transcripts, k) for k in ("WORKSPACE", "WORKTREES", "root_for", "SHARED", "write_json")}
        self.addCleanup(lambda: [setattr(transcripts, k, v) for k, v in saved.items()])
        transcripts.configure(workspace=ws, root_for=lambda uid: home, state=st, write_json=lambda p, d: Path(p).write_text(json.dumps(d)))
        was = agents.pack_source
        self.addCleanup(lambda: (setattr(agents, "pack_source", was), agents.retable()))
        self.packs = []
        agents.pack_source = lambda: tuple(self.packs)
        agents.retable()
        # Its Stop hook's copy: under the worktree its sessions work in, in a folder by its id.
        tree = transcripts.WORKTREES / "web" / "u_00000001-dunlin"
        d = home / transcripts._slug(tree) / "dunlin"
        d.mkdir(parents=True)
        f = d / "conv-1.jsonl"
        f.write_text(json.dumps({"type": "user", "message": {"role": "user", "content": "hello from a pack's agent"}}) + "\n"
                     + json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "hello back"}]}}) + "\n")
        old = time.time() - 3600
        os.utime(f, (old, old))

    def test_listed_under_its_name_once_its_pack_brings_it_and_read_by_its_log_s_shape(self):
        self.assertEqual(transcripts.mine("u_00000001", ["web"]), [], "no such agent here: its folder is nobody's")
        # A pack written before a pack could say its log's shape: passed over, as it was.
        self.packs.append(("dunlin", "Dunlin", {k: v for k, v in DUNLIN.items() if k != "log"}))
        agents.retable()
        self.assertEqual(transcripts.mine("u_00000001", ["web"]), [])
        self.packs[:] = [("dunlin", "Dunlin", DUNLIN)]
        agents.retable()
        self.assertIn("dunlin", transcripts.others())
        rows = transcripts.mine("u_00000001", ["web"])
        self.assertEqual([(r["id"], r["agent"], r["agent_name"]) for r in rows], [("conv-1", "dunlin", "Dunlin")])
        self.assertIn("hello from a pack's agent", rows[0].get("first") or "")
        got = transcripts.turns("u_00000001", "web", "conv-1")
        self.assertEqual((got[0].get("agent"), got[0].get("agent_name"), got[1]), ("dunlin", "Dunlin", 200))
        said = json.dumps(got)
        self.assertIn("hello from a pack's agent", said)
        self.assertIn("hello back", said)


if __name__ == "__main__":
    unittest.main()
