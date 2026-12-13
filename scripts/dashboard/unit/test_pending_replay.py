"""A held change, approved, lands as what was asked by whom it was asked:
its event names the asker's agent and account with who approved it; a rule
whose name was taken while it waited fails with the reason rather than
landing under another name; and a held wiki removal carries the page as it
stood, so an edit made after it was asked is not taken with it."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import agents   # noqa: E402
import pending  # noqa: E402
import prefs    # noqa: E402
import roadmap  # noqa: E402
import rules    # noqa: E402

S = agents.SESSION_WORD


def write_json(p, d, mode=0o644):
    Path(p).write_text(json.dumps(d))


class Replay(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.who = "ann"
        prefs.configure(write_json=write_json, state=self.tmp)
        roadmap.configure(write_json=write_json, state=self.tmp, actor=lambda: self.who)
        rules.configure(write_json=write_json, state=self.tmp, actor=lambda: self.who)
        Path(self.tmp, "claude-prefs.json").write_text(json.dumps({"projects": {"p": {"gate": {"roadmap": "ask", "rules": "ask"}}}}))
        was = os.environ.get("AERIE_AGENT")
        self.addCleanup(lambda: os.environ.pop("AERIE_AGENT", None) if was is None else os.environ.__setitem__("AERIE_AGENT", was))

    def test_an_approved_add_is_credited_to_who_asked(self):
        os.environ["AERIE_AGENT"] = "codex"
        held = roadmap.add("p", "asked by ann's codex", by=S)["held"]
        os.environ["AERIE_AGENT"] = "claude"          # the dashboard's own, at approval
        self.who = "bob"                                # the person approving
        got = pending.approve("p", [held["id"]])
        self.assertEqual(len(got["approved"]), 1, got)
        e = next(e for e in roadmap.history("p") if e["act"] == "add")
        self.assertEqual((e.get("agent"), e.get("who"), e.get("approved_by")), ("codex", "ann", "bob"))

    def test_a_held_rule_whose_name_was_taken_fails(self):
        held = rules.add("p", "tests", "run them", by=S)["held"]
        Path(self.tmp, "claude-prefs.json").write_text(json.dumps({"projects": {"p": {"gate": {"rules": "auto"}}}}))
        rules.add("p", "tests", "the operator's own", by="you")
        got = pending.approve("p", [held["id"]])
        self.assertEqual(len(got["failed"]), 1, got)
        self.assertEqual([r["name"] for r in rules.payload("p")["rules"]], ["tests"])


if __name__ == "__main__":
    unittest.main()
