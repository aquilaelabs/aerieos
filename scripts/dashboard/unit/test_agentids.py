"""agentids.py: the coding agents' rows for the programs that cannot import
the dashboard. A place that is handed a rows file reads it and nothing
else; one with none is told the rows agents.py makes, so the tree's own
scripts and a node's read one list; and bb-tty keeps no list of its own."""
import json
import os
import re
import sys
import tempfile
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import agentids  # noqa: E402
import agents  # noqa: E402


class TheList(unittest.TestCase):
    def test_with_no_file_the_rows_are_the_dashboard_s(self):
        with unittest.mock.patch.dict(os.environ, {"AERIE_AGENTS_JSON": os.path.join(HERE, "no-such-file.json")}):
            self.assertEqual(agentids.rows(), [a.row for a in agents.computed()])
            self.assertEqual(agentids.ids(), tuple(a.id for a in agents.computed()))
            self.assertEqual(agentids.first(), agents.default().id)
            self.assertEqual(agentids.commands(), tuple(a.command for a in agents.computed()))

    def test_the_two_stored_words_are_the_file_s(self):
        with open(os.path.join(HERE, "..", "agent-words.json"), encoding="utf-8") as f:
            words = json.load(f)
        self.assertEqual((agentids.SESSION_WORD, agentids.UNNAMED), (words["session_word"], words["unnamed"]))
        self.assertEqual((agents.SESSION_WORD, agents.UNNAMED), (words["session_word"], words["unnamed"]))

    def test_bb_tty_asks_which_agent_a_prefix_names(self):
        # It keeps no list of its own: a prefix is an agent's when its row
        # says so (--agent-facts), and its own shell and ctr are all it
        # passes over first.
        with open(os.path.join(HERE, "..", "bb-tty"), encoding="utf-8") as f:
            text = f.read()
        m = re.search(r'case "\$pa" in ([a-z|]+)\|\*\[!a-z0-9\]\*\) ;;', text)
        self.assertIsNotNone(m, "the case that passes over the names that are no agent's")
        self.assertEqual(m.group(1).split("|"), ["shell", "ctr"])
        self.assertIn('--agent-facts "$pa"', text)
        for agent in agentids.ids():
            self.assertNotRegex(text, rf'(?m)^\s*{agent}\)\s+agent_name=', agent)


class Standing(unittest.TestCase):
    """The files a program wants standing before it reads its sign-in
    (signin.present): made empty, the account's own, before it is asked."""

    def rows(self, d, present):
        p = os.path.join(d, "agents.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"agents": [{"id": "heron", "signin": {"present": present}}, {"id": "plain"}]}, f)
        return unittest.mock.patch.dict(os.environ, {"AERIE_AGENTS_JSON": p, "HOME": os.path.join(d, "home")})

    def test_each_is_made_empty_and_private_once_and_its_folder_with_it(self):
        with tempfile.TemporaryDirectory() as d, self.rows(d, [".heron/cli/token-session", ".heron/mark"]):
            home = os.path.join(d, "home")
            self.assertEqual(agentids.stand("heron"), [".heron/cli/token-session", ".heron/mark"])
            for rel in (".heron/cli/token-session", ".heron/mark"):
                st = os.stat(os.path.join(home, rel))
                self.assertEqual((st.st_size, st.st_mode & 0o777), (0, 0o600), rel)
            # There already: left as it is, whatever it holds.
            with open(os.path.join(home, ".heron/mark"), "w") as f:
                f.write("the program's own")
            self.assertEqual(agentids.stand("heron"), [])
            with open(os.path.join(home, ".heron/mark")) as f:
                self.assertEqual(f.read(), "the program's own")
            self.assertEqual(agentids.stand("plain"), [], "an agent that names none")
            self.assertEqual(agentids.stand("nobody"), [], "no such agent")

    def test_nothing_is_made_outside_the_home_or_through_a_link(self):
        with tempfile.TemporaryDirectory() as d, self.rows(d, ["../out", ".heron/../../up", ".heron/link", ".heron/ok", ".heron/fifth"]):
            home = os.path.join(d, "home")
            os.makedirs(os.path.join(home, ".heron"))
            os.symlink(os.path.join(d, "elsewhere"), os.path.join(home, ".heron", "link"))
            self.assertEqual(agentids.stand("heron"), [".heron/ok"], "four names at most, and only the plain one of them made")
            self.assertFalse(os.path.exists(os.path.join(d, "out")) or os.path.exists(os.path.join(d, "elsewhere")) or os.path.exists(os.path.join(d, "up")))
            self.assertFalse(os.path.exists(os.path.join(home, ".heron", "fifth")))
        with tempfile.TemporaryDirectory() as d, self.rows(d, ["/etc/aerie-x", 5, {}]):
            self.assertEqual(agentids.stand("heron"), [])
        with tempfile.TemporaryDirectory() as d, self.rows(d, "not a list"):
            self.assertEqual(agentids.stand("heron"), [])


class AFile(unittest.TestCase):
    def read(self, text):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "agents.json")
            if text is not None:
                with open(p, "w", encoding="utf-8") as f:
                    f.write(text)
            with unittest.mock.patch.dict(os.environ, {"AERIE_AGENTS_JSON": p}):
                return agentids.file_rows(), agentids.rows()

    def test_the_rows_of_the_file_named_are_all_there_is(self):
        filed, rows = self.read(json.dumps({"agents": [{"id": "kite", "command": "kitecli"}, "odd", {"name": "no id"}, {"id": ""}]}))
        self.assertEqual(filed, [{"id": "kite", "command": "kitecli"}])
        self.assertEqual(rows, filed, "a place that is handed its rows reads those alone")

    def test_a_file_that_is_missing_or_is_not_one_is_no_file(self):
        for text in (None, "not json", "[]", json.dumps({"agents": {"id": "kite"}}), json.dumps({})):
            filed, rows = self.read(text)
            self.assertIsNone(filed, text)
            self.assertEqual(rows, [a.row for a in agents.computed()], text)

    def test_the_bundle_s_own_file_is_two_folders_up(self):
        with unittest.mock.patch.dict(os.environ):
            os.environ.pop("AERIE_AGENTS_JSON", None)
            lib = os.path.dirname(os.path.realpath(agentids.__file__))
            self.assertEqual(os.path.normpath(agentids.rows_file()), os.path.normpath(os.path.join(lib, "..", "..", "config", "agents.json")))


if __name__ == "__main__":
    unittest.main()
