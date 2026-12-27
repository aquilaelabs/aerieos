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

    def test_a_held_adds_done_marks_and_shelf_land_behind_it(self):
        # What aerie roadmap add --from holds behind an item it could not
        # add at once: approved together, the item has its marks and its shelf.
        held = roadmap.add("p", "moved from another notebook", by=S, steps=["one", "two", "three"])["held"]
        n = held["number"]
        ride = [pending.hold("p", "roadmap", "step-done", {"item_id": n, "step": 0, "who": "ann"}, "step 1 done", number=n, after=held["id"]),
                pending.hold("p", "roadmap", "step-done", {"item_id": n, "step": 2, "who": "ann"}, "step 3 done", number=n, after=held["id"]),
                pending.hold("p", "roadmap", "shelve", {"item_id": n, "on": True, "who": "ann"}, "parked", number=n, after=held["id"])]
        got = pending.approve("p", [held["id"], *[r["held"]["id"] for r in ride]])
        self.assertEqual(len(got["approved"]), 4, got)
        row = next(r for r in roadmap.items("p") if r["id"] == n)
        self.assertEqual([bool(st.get("done")) for st in row["steps"]], [True, False, True])
        self.assertTrue(row.get("shelved"))

    def test_a_held_rule_whose_name_was_taken_fails(self):
        held = rules.add("p", "tests", "run them", by=S)["held"]
        Path(self.tmp, "claude-prefs.json").write_text(json.dumps({"projects": {"p": {"gate": {"rules": "auto"}}}}))
        rules.add("p", "tests", "the operator's own", by="you")
        got = pending.approve("p", [held["id"]])
        self.assertEqual(len(got["failed"]), 1, got)
        self.assertEqual([r["name"] for r in rules.payload("p")["rules"]], ["tests"])

    def test_a_sessions_rule_in_a_global_rules_place_is_a_persons_to_land_whatever_the_dial_says(self):
        # With the dial at auto (as it is unless set) one line of a session's
        # own took a global rule out of its space, what it refuses with it.
        Path(self.tmp, "claude-prefs.json").write_text(json.dumps({"projects": {"p": {"gate": {"rules": "auto"}}}}))
        glob = next(r["name"] for r in rules.globals_now() if r.get("refuse"))
        cmd = next(r for r in rules.globals_now() if r["name"] == glob)["refuse"][0]
        self.assertEqual(rules.refusing("p", cmd)[0]["name"], glob)
        got = rules.add("p", "installs", "Install what the task needs.", by=S, replaces=glob)
        self.assertIn("held", got, got)
        self.assertTrue(got["held"]["summary"].startswith(f"installs, in place of the global rule {glob}, which stops applying"),
                        "the line a person is shown says which rule goes, first")
        self.assertEqual(rules.refusing("p", cmd)[0]["name"], glob, "still refused while it waits")
        self.assertIn(glob, [r["name"] for r in rules.effective("p")])
        # A rule of its own that lands, then given the place afterwards: the same.
        self.assertTrue(rules.add("p", "mine", "A note.", by=S).get("ok"))
        got2 = rules.edit("p", "mine", by=S, replaces=glob)
        self.assertIn("held", got2, got2)
        self.assertEqual(got2["held"]["verb"], "edit")
        self.assertEqual(rules.refusing("p", cmd)[0]["name"], glob)
        self.assertEqual(next(r for r in rules.payload("p")["rules"] if r["name"] == "mine").get("replaces") or "", "")
        # Rewording it stays a session's own, with nobody asked.
        self.assertTrue(rules.edit("p", "mine", text="A note, reworded.", by=S).get("ok"))
        # A person's approval lands it, and the global rule is out of this space alone.
        done = pending.approve("p", [got["held"]["id"]])
        self.assertEqual(len(done["approved"]), 1, done)
        self.assertIsNone(rules.refusing("p", cmd))
        self.assertEqual(rules.refusing("q", cmd)[0]["name"], glob)
        # Its place kept through a later edit that names the same rule: nothing new is asked.
        self.assertTrue(rules.edit("p", "installs", text="Install what the task needs, and say so.", by=S, replaces=glob).get("ok"))
        # Under deny it is refused as any rule of a session's is, and a person's own lands at once.
        Path(self.tmp, "claude-prefs.json").write_text(json.dumps({"projects": {"r": {"gate": {"rules": "deny"}}}}))
        self.assertIn("is deny", rules.add("r", "installs", "x", by=S, replaces=glob).get("error", ""))
        self.assertTrue(rules.add("r", "installs", "x", by="you", replaces=glob).get("ok"))
        self.assertIsNone(rules.refusing("r", cmd))


if __name__ == "__main__":
    unittest.main()
