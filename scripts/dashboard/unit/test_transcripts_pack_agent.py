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
        self.addCleanup(lambda: setattr(agents, "pack_source", was))
        self.packs = []
        agents.pack_source = lambda: tuple(self.packs)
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
        self.assertEqual(transcripts.mine("u_00000001", ["web"]), [])
        self.packs[:] = [("dunlin", "Dunlin", DUNLIN)]
        self.assertIn("dunlin", transcripts.others())
        rows = transcripts.mine("u_00000001", ["web"])
        self.assertEqual([(r["id"], r["agent"], r["agent_name"]) for r in rows], [("conv-1", "dunlin", "Dunlin")])
        self.assertIn("hello from a pack's agent", rows[0].get("first") or "")
        got = transcripts.turns("u_00000001", "web", "conv-1")
        self.assertEqual((got[0].get("agent"), got[0].get("agent_name"), got[1]), ("dunlin", "Dunlin", 200))
        said = json.dumps(got)
        self.assertIn("hello from a pack's agent", said)
        self.assertIn("hello back", said)

    def test_an_agent_whose_conversation_was_not_found_is_said(self):
        self.packs[:] = [("dunlin", "Dunlin", DUNLIN)]
        self.assertEqual(transcripts.unfound("u_00000001", "web"), {})
        tree = transcripts.WORKTREES / "web" / "u_00000001-dunlin"
        d = self.tmp / "home" / transcripts._slug(tree) / "dunlin"
        (d / "unfound.json").write_text(json.dumps({"expected": "~/.dunlin/x.jsonl", "at": 5}))
        self.assertEqual(transcripts.unfound("u_00000001", "web"), {"dunlin": {"expected": "~/.dunlin/x.jsonl", "at": 5}})
        self.assertEqual([r["id"] for r in transcripts.mine("u_00000001", ["web"])], ["conv-1"], "the note is no conversation")

    def test_a_conversation_whose_id_has_an_underscore_is_found_and_a_path_never(self):
        self.packs[:] = [("dunlin", "Dunlin", DUNLIN)]
        tree = transcripts.WORKTREES / "web" / "u_00000001-dunlin"
        d = self.tmp / "home" / transcripts._slug(tree) / "dunlin"
        (d / "conv-1.jsonl").rename(d / "ses_d98f3c628ffenuY9lStCUmoC5c.jsonl")
        got = transcripts.turns("u_00000001", "web", "ses_d98f3c628ffenuY9lStCUmoC5c")
        self.assertEqual(got[1], 200)
        self.assertIn("hello back", json.dumps(got))
        for bad in ("../ses_x", "-x", "_x", "a/b", ".x"):
            self.assertIsNone(transcripts._find("u_00000001", "web", bad), bad)


class OpenCodeExport(unittest.TestCase):
    """OpenCode's export, read in both its shapes: 1.x's messages of info and
    parts, and 2.x's of a type with the person's text and the agent's content."""

    def read(self, doc):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        f = d / "x.jsonl"
        f.write_text(json.dumps(doc) + "\n")
        got, _partial = transcripts._agent_turns(f, "open", None, 0)
        return [(t["who"], t["text"], [(c["call"], c["result"]) for c in t["tools"]]) for t in got]

    def test_the_second_shape(self):
        doc = {"info": {"id": "ses_a"}, "messages": [
            {"id": "msg_1", "type": "user", "text": "run the thing", "files": [], "time": {"created": 1797024646191}},
            {"id": "msg_2", "type": "assistant", "time": {"created": 1797024646226}, "content": [
                {"type": "tool", "id": "call_1", "name": "shell",
                 "state": {"status": "completed", "input": {"command": "echo hi"}, "content": [{"type": "text", "text": "hi\n"}]}}]},
            {"id": "msg_3", "type": "assistant", "content": [{"type": "text", "text": "done."}]},
            {"id": "msg_4", "type": "assistant", "content": [
                {"type": "tool", "id": "call_2", "name": "shell",
                 "state": {"status": "error", "input": {"command": "rm x"}, "error": {"message": "a rule refuses rm here"}}}]}]}
        got = self.read(doc)
        self.assertEqual(got[0][:2], ("you", "run the thing"))
        self.assertEqual(got[1][2], [("shell: $ echo hi", "hi\n")])
        self.assertEqual(got[-1], ("claude", "done.", [("shell: $ rm x", "a rule refuses rm here")]),
                         "a tool after words is that turn's, as every agent's is")

    def test_the_first_shape_still(self):
        doc = {"info": {"id": "ses_a"}, "messages": [
            {"info": {"role": "user"}, "parts": [{"type": "text", "text": "hello"}]},
            {"info": {"role": "assistant"}, "parts": [{"type": "text", "text": "hi back"},
                                                      {"type": "tool", "tool": "bash", "callID": "c1",
                                                       "state": {"input": {"command": "ls"}, "output": "a\n"}}]}]}
        got = self.read(doc)
        self.assertEqual(got[0][:2], ("you", "hello"))
        self.assertEqual(got[1][1:], ("hi back", [("bash: $ ls", "a\n")]))


    def test_a_long_export_shows_its_newest_messages(self):
        # One document on one line: its tail is by message, where a seek
        # into the line would skip the whole conversation.
        doc = {"info": {"id": "ses_a"}, "messages": [
            {"id": f"msg_{n}", "type": "user", "text": f"turn {n} " + "x" * 200} for n in range(40)]}
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        f = d / "x.jsonl"
        f.write_text(json.dumps(doc) + "\n")
        got, partial = transcripts._agent_turns(f, "open", None, f.stat().st_size // 4)
        self.assertTrue(partial)
        self.assertEqual(len(got), 10)
        self.assertTrue(got[-1]["text"].startswith("turn 39 "))


class StepsLog(unittest.TestCase):
    """A log written one row a step (agent.log steps, Gemini's Antigravity):
    the person's words out of <USER_REQUEST>, the model's reply with its tool
    calls, and each result after it matched to its call in order."""

    def test_read_as_turns(self):
        was = agents.pack_source
        self.addCleanup(lambda: setattr(agents, "pack_source", was))
        agents.pack_source = lambda: (("gemini", "Gemini", {**DUNLIN, "log": "steps"}),)
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        f = d / "transcript.jsonl"
        rows = [
            {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": "2026-12-12T18:58:52Z",
             "content": "<USER_REQUEST>\ncan you fix the bugs\n</USER_REQUEST>\n<ADDITIONAL_METADATA>x</ADDITIONAL_METADATA>"},
            {"step_index": 1, "source": "SYSTEM_SDK", "type": "SYSTEM_MESSAGE", "content": "the briefing"},
            {"step_index": 2, "source": "MODEL", "type": "PLANNER_RESPONSE", "content": "Looking at them.",
             "tool_calls": [{"name": "run_command", "args": {"CommandLine": "aerie bug"}},
                            {"name": "run_command", "args": {"CommandLine": "aerie status"}}]},
            {"step_index": 3, "source": "MODEL", "type": "GENERIC", "content": "one bug open"},
            {"step_index": 4, "source": "MODEL", "type": "GENERIC", "content": "a node"},
        ]
        f.write_text("".join(json.dumps(r) + "\n" for r in rows))
        got, _partial = transcripts._agent_turns(f, "gemini", None, 0)
        said = [(t["who"], t["text"], [c["result"] for c in t["tools"]]) for t in got]
        self.assertEqual(said[0][:2], ("you", "can you fix the bugs"))
        self.assertEqual(said[1], ("claude", "Looking at them.", ["one bug open", "a node"]))

    def test_a_tool_calls_words_are_read_by_the_agents_own_names_for_them(self):
        was = agents.pack_source
        self.addCleanup(lambda: setattr(agents, "pack_source", was))
        pay = {"session": "s", "tool": "t", "input": "i", "args": {"command": "CommandLine", "file": ["TargetFile", "Path"], "pattern": "Query"}}
        agents.pack_source = lambda: (("gemini", "Gemini", {**DUNLIN, "log": "steps", "hooks": {**DUNLIN["hooks"], "payload": pay}}),)
        names = transcripts._arg_names("gemini")
        for a, line in (({"CommandLine": "aerie bug", "WaitMsBeforeAsync": 500}, "$ aerie bug"), ({"TargetFile": "/w/a.py", "Content": "x"}, "/w/a.py"),
                        ({"Path": "docs"}, "docs"), ({"Query": "def main", "Includes": []}, "def main"), ({"command": ["bash", "-c", "ls"]}, "$ ls"),
                        ({"Other": 1}, '{"Other": 1}')):
            self.assertEqual(transcripts._args(a, names), line)
        # An agent whose hooks are one of the named shapes says none, and one with no row here has none.
        self.assertEqual(transcripts._arg_names("nobody"), ((), ()))


if __name__ == "__main__":
    unittest.main()
