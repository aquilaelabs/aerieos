"""bb-session's worktree verb takes any coding agent the node's own bundle
lists (config/agents.json, every agent's pack as the controller read it),
and a branch is the agent's own, AGENT/NAME. A name the bundle does not
list is refused, so the verb makes no tree under a word a caller invents,
and the program keeps no list of its own. The one whose tree goes by no
agent's name is the bundle's stored word for it."""
import importlib.machinery
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path

PATH = Path(__file__).resolve().parents[3] / "nodes" / "bb-session"


def load():
    loader = importlib.machinery.SourceFileLoader("bb_session_agents", str(PATH))
    spec = importlib.util.spec_from_loader("bb_session_agents", loader)
    m = importlib.util.module_from_spec(spec)
    loader.exec_module(m)
    return m


class Agents(unittest.TestCase):
    def setUp(self):
        self.s = load()
        self.d = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.d, "config"))
        Path(self.d, "config", "agents.json").write_text(json.dumps({"agents": [
            {"id": "claude"}, {"id": "grok"}, {"id": "gemini", "command": "agy"}, {"id": "Bad-Name"}, "codex", {"name": "otter"}]}))
        os.makedirs(os.path.join(self.d, "scripts", "dashboard"))
        Path(self.d, "scripts", "dashboard", "agent-words.json").write_text(json.dumps({"unnamed": "claude"}))
        self.c = {"BUNDLE": self.d}

    def test_the_agents_are_the_bundle_s_rows(self):
        self.assertEqual(self.s.agent_ids(self.c), ("claude", "grok", "gemini"))
        self.assertEqual(self.s.agent_ids({"BUNDLE": ""}), ())
        Path(self.d, "config", "agents.json").write_text("[")
        self.assertEqual(self.s.agent_ids(self.c), ())

    def test_the_one_whose_tree_goes_by_no_agent_s_name_is_the_bundle_s_word(self):
        self.assertEqual(self.s.unnamed_agent(self.c), "claude")
        self.assertEqual(self.s.unnamed_agent({"BUNDLE": ""}), "")
        tree = str(PATH.parents[1])
        with open(os.path.join(tree, "scripts", "dashboard", "agent-words.json"), encoding="utf-8") as f:
            self.assertEqual(self.s.unnamed_agent({"BUNDLE": tree}), json.load(f)["unnamed"])

    def test_every_agent_takes_a_branch_of_its_own(self):
        for agent, branch, ok in (("claude", "claude/pat", True), ("grok", "grok/pat-2", True), ("gemini", "gemini/pat", True),
                                  ("gemini", "gemini/pat.smith@x-3", True), ("gemini", "claude/pat", False), ("gemini", "gemini/", False),
                                  ("gemini", "gemini/../x", False), ("otter", "otter/pat", False), ("hexkit", "hexkit/pat", False),
                                  ("release", "release/1", False), ("", "/pat", False)):
            self.assertEqual(self.s.agent_branch(self.c, agent, branch), ok, (agent, branch))

    def test_what_a_view_keeps_for_an_agent_is_its_row_s_held_to_plain_names(self):
        rows = [{"id": "claude", "launch": {"view": {"tmp": "claude-{uid}", "own": ".claude/sessions"}}},
                {"id": "kite", "launch": {"view": {"tmp": "kite"}}},
                {"id": "grok", "launch": {}},
                # Each of these says something no view binds: a path out of
                # /tmp, two {uid}, a path above the home, a single part.
                {"id": "sly", "launch": {"view": {"tmp": "../etc", "own": "../../etc/shadow"}}},
                {"id": "two", "launch": {"view": {"tmp": "a-{uid}-{uid}", "own": "sessions"}}},
                {"id": "Bad-Name", "launch": {"view": {"tmp": "x"}}}, "odd"]
        Path(self.d, "config", "agents.json").write_text(json.dumps({"agents": rows}))
        self.assertEqual(self.s.agent_views(self.c), [("claude", {"tmp": "claude-{uid}", "own": ".claude/sessions"}), ("kite", {"tmp": "kite"})])
        self.assertEqual(self.s.agent_views({"BUNDLE": ""}), [])

    def test_a_slot_past_the_first_keeps_its_view_under_the_agent_s_name_with_the_slot(self):
        # The second slot of an agent on a space is its own view: the same
        # pid as the first in its own namespace, so a shared own folder
        # held one file for both.
        a, _rest = self.s.args(["--project", "web", "--slot", "2"])
        self.assertEqual(a["slot"], 2)
        for bad in ("1", "0", "10", "x"):
            with self.assertRaises(self.s.Refused, msg=bad):
                self.s.args(["--slot", bad])
        self.assertNotIn("slot", self.s.args(["--project", "web"])[0])

    def test_with_no_bundle_nothing_is_an_agent(self):
        # A worktree is made only where accounts are their own users, which
        # is where root keeps a bundle: with none there is no table to say.
        self.assertFalse(self.s.agent_branch({"BUNDLE": ""}, "grok", "grok/pat"))
        self.assertFalse(self.s.agent_branch({"BUNDLE": ""}, "gemini", "gemini/pat"))


if __name__ == "__main__":
    unittest.main()
