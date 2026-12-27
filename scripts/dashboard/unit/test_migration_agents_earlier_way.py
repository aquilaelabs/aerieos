"""Migration 0059: a node that still runs a carried agent from an earlier
release's copy, with no record of it left, is said to the administrators,
and a Mac is named on an install whose database keeps its earlier name."""
import importlib.util
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "m0059", os.path.join(os.path.dirname(HERE), "statemigrations", "0059_agents_held_the_earlier_way_are_said.py"))
m0059 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m0059)


class EarlierWay(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.state, True)
        (self.state / "users.json").write_text(json.dumps({"users": {
            "ann": {"uid": "u_0000000a", "role": "owner"}, "bob": {"uid": "u_0000000b", "role": "user"}}}), encoding="utf-8")

    def nodes(self, rows, db="aerieos.db"):
        con = sqlite3.connect(self.state / db)
        con.execute("CREATE TABLE nodes (name TEXT, state TEXT, reported TEXT)")
        con.executemany("INSERT INTO nodes VALUES (?, ?, ?)", [(n, s, json.dumps(r)) for n, s, r in rows])
        con.commit()
        con.close()

    def packs(self, packs):
        (self.state / "toolpacks.json").write_text(json.dumps({"packs": packs}), encoding="utf-8")

    def notices(self, uid="u_0000000a"):
        f = self.state / "notices" / f"{uid}.json"
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []

    def run_it(self):
        m0059.run({"state": str(self.state)})

    def test_an_agent_held_the_earlier_way_with_no_record_is_said_once(self):
        self.nodes([("den", "draining", {"agents_legacy": ["claude", "codex"], "toolchain_versions": {"codex": "1.2"}}),
                    ("attic", "online", {"session": {"grok": "/usr/local/bin/grok", "tmux": "3.4"}}),
                    ("gone", "retired", {"agents_legacy": ["copilot"]}),
                    ("fine", "online", {"agents_legacy": [], "session": {"claude": "/usr/bin/claude"},
                                        "toolchain_versions": {"claude": "2.0"}})])
        self.packs({"codex": {"name": "codex"}})
        self.run_it()
        said = self.notices()
        self.assertEqual(len(said), 1)
        self.assertIn("den (claude)", said[0]["text"])
        self.assertIn("attic (grok)", said[0]["text"])
        self.assertNotIn("copilot", said[0]["text"], "a retired node is not named")
        self.assertNotIn("fine", said[0]["text"], "a node that names none, or holds it in its store, is not named")
        self.assertIn("Add each from the Library", said[0]["text"])
        self.assertEqual(self.notices("u_0000000b"), [], "only an administrator is told")
        self.run_it()
        self.assertEqual(len(self.notices()), 1, "said once")

    def test_an_agent_whose_record_was_kept_is_not_said(self):
        self.nodes([("den", "online", {"agents_legacy": ["claude"]})])
        self.packs({"claude": {"name": "claude"}})
        self.run_it()
        self.assertEqual(self.notices(), [])

    def test_a_mac_is_named_where_the_database_keeps_its_earlier_name(self):
        self.nodes([("macbook", "online", {"distro": {"family": "macos"}}), ("oldmac", "retired", {"distro": {"family": "macos"}})],
                   db=m0059.DB_NAMES[1])
        self.run_it()
        said = self.notices()
        self.assertEqual(len(said), 1)
        self.assertIn("remove macbook on the Nodes page", said[0]["text"])
        self.run_it()
        self.assertEqual(len(self.notices()), 1, "named once")

    def test_a_mac_under_todays_name_was_named_before_and_is_not_again(self):
        self.nodes([("macbook", "online", {"distro": {"family": "macos"}})])
        self.run_it()
        self.assertEqual(self.notices(), [])

    def test_no_database_or_one_that_cannot_be_read_says_nothing(self):
        self.run_it()
        (self.state / "aerieos.db").write_text("not a database", encoding="utf-8")
        self.run_it()
        self.assertEqual(self.notices(), [])
        self.assertFalse((self.state / "notices").exists())


if __name__ == "__main__":
    unittest.main()
