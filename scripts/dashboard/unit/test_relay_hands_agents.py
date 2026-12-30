"""A relayed verb's process is handed this controller's agents.

The agents are made in the server, from the packs it keeps; a verb a
session relays runs in a process of its own, which made none. There every
agent was unknown: a record a session made never named its agent (a Gemini
session's bug read as any session's), and a briefing never said which
agent it was for. The relay hands the rows over in a file, the way a node
is handed its bundle's."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

DASH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, DASH)
import agents  # noqa: E402
import bbrelay  # noqa: E402
import users  # noqa: E402

ASKS = ("import sys; sys.path.insert(0, sys.argv[1]); import agents; "
        "print(agents.asker(agents.SESSION_WORD).get('agent', ''), len(agents.rows()))")


class Handed(unittest.TestCase):
    def relayed_env(self):
        ws = Path(tempfile.mkdtemp())
        (ws / "space").mkdir()
        got = {}

        def run(argv, **kw):
            got["env"] = kw.get("env") or {}
            return subprocess.CompletedProcess(argv, 0, "", "")
        prefs = mock.Mock()
        prefs.get.return_value = {"gitpol": {}}
        with mock.patch.object(bbrelay, "users", users), \
                mock.patch.object(bbrelay, "WORKSPACE", ws, create=True), \
                mock.patch.object(bbrelay, "STATE", ws, create=True), \
                mock.patch.object(bbrelay, "prefs", prefs, create=True), \
                mock.patch.object(bbrelay.subprocess, "run", side_effect=run), \
                mock.patch.object(users, "_session_key", lambda: b"k" * 32), \
                mock.patch.object(users, "load", lambda: {"users": {"dana": {"uid": "u_1234abcd"}}}):
            bbrelay.run({"name": "session:space", "session": "space", "seat": "u_1234abcd"},
                        {"argv": ["bug", "list"], "from": "session", "agent": "codex"}, "space")
        return got.get("env") or {}

    def a_verbs_process(self, env):
        """What a process that is not the server makes of the agent asking:
        no test's packs, as on an install."""
        keep = {k: v for k, v in os.environ.items() if k not in (agents.FIXTURES_ENV, "AERIE_AGENTS_JSON", "AERIE_AGENT")}
        out = subprocess.run([sys.executable, "-c", ASKS, DASH], env={**keep, **env}, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.split()

    def test_the_verb_is_handed_the_rows_the_server_made(self):
        env = self.relayed_env()
        self.assertEqual(env.get("AERIE_AGENT"), "codex")
        with open(env["AERIE_AGENTS_JSON"], encoding="utf-8") as f:
            self.assertEqual(json.load(f), json.loads(agents.rows_json()))

    def test_a_record_made_there_names_its_agent(self):
        env = self.relayed_env()
        self.assertEqual(self.a_verbs_process({"AERIE_AGENT": "codex", "AERIE_AGENTS_JSON": env["AERIE_AGENTS_JSON"]})[0], "codex")

    def test_a_process_handed_nothing_knows_no_agent(self):
        # How every relayed verb ran: this is what the file is for.
        self.assertEqual(self.a_verbs_process({"AERIE_AGENT": "codex"}), ["0"])

    def test_other_rows_are_written_in_the_same_place(self):
        path = bbrelay.agent_rows_file()
        with mock.patch.object(agents, "rows_json", lambda: '{"agents": []}'):
            self.assertEqual(bbrelay.agent_rows_file(), path)
            with open(path, encoding="utf-8") as f:
                self.assertEqual(json.load(f), {"agents": []})
        self.assertEqual(bbrelay.agent_rows_file(), path)
        with open(path, encoding="utf-8") as f:
            self.assertEqual(json.load(f), json.loads(agents.rows_json()))


class Said(unittest.TestCase):
    """The verbs themselves, each in a process of its own as the relay runs
    one: what a Codex session files says so."""
    LIB = os.path.join(DASH, "..", "lib")

    def verb(self, state, rows, script, module, *argv, session=True):
        keep = {k: v for k, v in os.environ.items()
                if k not in (agents.FIXTURES_ENV, "AERIE_AGENTS_JSON", "AERIE_AGENT", "CLAUDECODE")}
        env = {**keep, "DASHBOARD_STATE": state, "AERIE_WORKSPACE": state, **({"AERIE_AGENTS_JSON": rows} if rows else {}),
               **({"CLAUDECODE": "1", "AERIE_AGENT": "codex"} if session else {})}
        out = subprocess.run([sys.executable, os.path.join(self.LIB, script), os.path.join(DASH, module), "alpha", *argv],
                             env=env, capture_output=True, text=True, timeout=60, cwd="/")
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout

    def filed(self, rows):
        with tempfile.TemporaryDirectory() as d:
            self.verb(d, rows, "bug-verbs.py", "bugs.py", "add", "a title for the proof", "--sev", "low")
            self.verb(d, rows, "roadmap-verbs.py", "roadmap.py", "add", "a plan for the proof")
            return (self.verb(d, rows, "bug-verbs.py", "bugs.py", "show", "1", session=False),
                    self.verb(d, rows, "roadmap-verbs.py", "roadmap.py", session=False))

    def test_a_bug_and_a_plan_filed_by_a_codex_session_say_codex(self):
        bug, plan = self.filed(bbrelay.agent_rows_file())
        self.assertRegex(bug, r"by: codex ")
        self.assertIn("a plan for the proof (codex)", plan)

    def test_filed_with_no_rows_they_read_as_any_sessions(self):
        bug, plan = self.filed("")
        self.assertRegex(bug, r"by: claude ")
        self.assertIn("a plan for the proof (claude)", plan)


if __name__ == "__main__":
    unittest.main()
