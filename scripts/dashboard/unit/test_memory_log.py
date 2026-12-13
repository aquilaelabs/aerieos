"""The memory log is read as the memories are: each account's memories are
its own, and an event names the file and its one-line description, so an
account reads the events of its own memories alone, and a read that names
no account reads nothing."""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import memory  # noqa: E402


def write_json(path, d):
    with open(path, "w") as f:
        json.dump(d, f)


class MemoryLog(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.actor = ""
        memory.configure_log(write_json=write_json, state=self.d, actor=lambda: self.actor)

    def wrote(self, who, file, note):
        self.actor = who
        memory._log("alpha", "you", {"act": "wrote", "text": file, "note": note})

    def test_an_account_reads_its_own_memories_events_alone(self):
        self.wrote("alice", "alice-plan.md", "what alice is planning")
        self.wrote("bob", "alice-is-leaving.md", "alice gives notice in January")
        self.assertEqual([e["text"] for e in memory.history("alpha", "alice")], ["alice-plan.md"])
        self.assertEqual([e["text"] for e in memory.history("alpha", "bob")], ["alice-is-leaving.md"])

    def test_a_read_naming_no_account_reads_nothing(self):
        self.wrote("bob", "b.md", "secret")
        self.assertEqual(memory.history("alpha", ""), [])

    def test_the_api_reads_as_the_account_asking(self):
        self.wrote("alice", "a.md", "hers")
        self.wrote("bob", "b.md", "his")
        self.actor = "alice"
        got, status = memory.verb("alpha", "history", {"action": "history"}, home=None)
        self.assertEqual(status, 200)
        self.assertEqual([e["text"] for e in got["history"]], ["a.md"])


    def test_a_sessions_write_is_logged_as_the_sessions(self):
        import agents
        self.actor = "alice"
        memory._log("alpha", agents.SESSION_WORD, {"act": "forgot", "text": "x.md"})
        memory._log("alpha", "you", {"act": "wrote", "text": "y.md"})
        got = {e["text"]: e["by"] for e in memory.history("alpha", "alice")}
        self.assertEqual(got, {"x.md": agents.SESSION_WORD, "y.md": "you"})


if __name__ == "__main__":
    unittest.main()
