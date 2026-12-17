"""Agent skills a pack carries (framework 7.11): the manifest lists them by
name, a pack that is its skills alone says kind skills and names no verb,
a coding agent's manifest names the folder its program reads skills from,
the briefing names a space's skills with the rule for a disagreement, and
the root helper binds each into that folder of the session's view."""
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import agentwords  # noqa: E402
import packformat  # noqa: E402
import preamble  # noqa: E402
import toolpacks  # noqa: E402

KEPT = HERE / "packformat" / "8" / "dunnock.json"
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "lib"))
import skillsshipped  # noqa: E402

SHIPPED = ["aerie-ask", "aerie-diagnose", "aerie-handoff", "aerie-plan", "aerie-prove"]


def kept():
    return json.loads(KEPT.read_text())


class Manifest(unittest.TestCase):
    def test_a_pack_that_is_its_skills_alone_validates_with_no_verb(self):
        clean, errors = toolpacks.validate(kept())
        self.assertEqual(errors, [])
        self.assertEqual(clean["kind"], "skills")
        self.assertEqual([k["name"] for k in clean["skills"]], ["reading-a-review", "answering-a-review"])
        # What its maker tells a session about one of them here is kept, a line.
        self.assertEqual([("note" in k, (k.get("note") or "")[:14]) for k in clean["skills"]], [(False, ""), (True, "What a comment")])
        self.assertEqual(clean["verbs"], {})
        self.assertEqual(packformat.kind_of(kept()), "skills")
        self.assertTrue(packformat.packed(kept()))

    def test_a_tool_pack_carries_skills_beside_its_verbs(self):
        m = {**kept(), "verbs": {"sort": {"about": "Sort a review.", "run": ["{dir}/bin/sort"]}}}
        del m["kind"]
        clean, errors = toolpacks.validate(m)
        self.assertEqual(errors, [])
        self.assertEqual((clean["kind"], len(clean["skills"])), ("pack", 2))

    def test_what_is_refused(self):
        said = lambda **over: toolpacks.validate({**kept(), **over})[1]  # noqa: E731
        self.assertTrue(any("framework 7.11" in e for e in said(framework="8.10")))
        # The kind is pack format 8's: an AerieOS from before it refuses the word, so the manifest says the number.
        self.assertTrue(any("pack format 8's" in e for e in said(format=7, framework="7.11")))
        m = kept()
        del m["skills"]
        self.assertTrue(any("lists none under skills" in e for e in toolpacks.validate(m)[1]))
        for bad, why in (([], "lists 1 to"), ([{"name": "Bad_Name", "path": "skills/Bad_Name"}], "name is the skill's own name"),
                         ([{"name": "a", "path": "../a"}], "path is the skill's folder"),
                         ([{"name": "a", "path": "skills/b"}], "path ends in the skill's own name"),
                         ([{"name": "a", "path": "skills/a"}, {"name": "a", "path": "more/a"}], "listed twice"),
                         ([{"name": "a", "path": "skills/a", "run": ["x"]}], "is no key of a skill"),
                         ([{"name": "a", "path": "skills/a", "note": "x" * 601}], "note says how the skill is used"),
                         ([{"name": "a", "path": "skills/a", "note": ""}], "note says how the skill is used"),
                         ([{"name": "aerie-ask", "path": "skills/aerie-ask"}], "is one of AerieOS's own skills")):
            self.assertTrue(any(why in e for e in said(skills=bad)), (bad, said(skills=bad)))

    def test_a_coding_agent_carries_none(self):
        _clean, errors = packformat.skills_checked(kept()["skills"])
        self.assertEqual(errors, [])
        self.assertTrue(any("not switched on for a space" in e
                            for e in toolpacks.validate({**kept(), "agent": {"name": "Kite"}})[1]))


class AgentFolder(unittest.TestCase):
    def test_an_agent_names_a_folder_of_its_own_or_the_shared_one(self):
        for d, ok in ((".kite/skills", True), (".agents/skills", True), (".config/kite/skills", True),
                      ("skills", False), ("/etc/skills", False), (".kite/../x", False), (7, False)):
            errors = []
            got = agentwords.beside_checked({"skills": {"dir": d}}, errors)
            self.assertEqual(bool(got) and not errors, ok, (d, errors))
        errors = []
        self.assertIsNone(agentwords.beside_checked({"skills": {"dir": ".kite/skills", "also": 1}}, errors))

    def test_every_shipped_agent_names_one(self):
        root = HERE.parents[2] / "packs" / "agents"
        for f in sorted(root.glob("*/bbtool.json")):
            m = json.loads(f.read_text())
            self.assertRegex(m["agent"]["skills"]["dir"], r"skills$", f.parent.name)
            self.assertEqual(m["framework"], "7.11", f.parent.name)


class Briefing(unittest.TestCase):
    def setUp(self):
        was = (preamble.packs_of, preamble.prefs_mod)
        self.addCleanup(lambda: [setattr(preamble, k, v) for k, v in zip(("packs_of", "prefs_mod"), was, strict=True)])

    def said(self, packs, on):
        preamble.packs_of = lambda: {n: preamble.pack_said(n, r) for n, r in packs.items()}
        preamble.prefs_mod = type("P", (), {"get": staticmethod(lambda _p: {"packs_on": on})})
        return preamble.packs_line("web")

    def test_a_space_s_skills_are_named_with_the_rule_for_a_disagreement(self):
        clean, _ = toolpacks.validate(kept())
        line = self.said({"dunnock": {"manifest": clean}}, ["dunnock"])
        self.assertIn("answering-a-review, reading-a-review", line)
        self.assertIn("this briefing and the house rules hold over any skill", line)
        self.assertIn("was not placed: carry on without it", line)
        self.assertIn("use the space's own record and verbs", line)
        self.assertNotIn("aerie tool dunnock", line, "a pack with no verb is no tool to call")

    def test_one_switched_off_is_not_named(self):
        clean, _ = toolpacks.validate(kept())
        self.assertNotIn("reading-a-review", self.said({"dunnock": {"manifest": clean}}, []))

    def test_a_skill_the_space_left_off_is_not_named(self):
        clean, _ = toolpacks.validate(kept())
        preamble.packs_of = lambda: {"dunnock": preamble.pack_said("dunnock", {"manifest": clean})}
        preamble.prefs_mod = type("P", (), {"get": staticmethod(lambda _p: {"packs_on": ["dunnock"], "tc_off": ["dunnock;reading-a-review", "aerie-skills;aerie-ask"]})})
        line = preamble.packs_line("web")
        self.assertIn("answering-a-review", line)
        self.assertNotIn("reading-a-review", line)
        self.assertNotIn("aerie-ask", line)
        self.assertIn("aerie-diagnose", line)

    def test_aerieos_s_own_are_named_unless_the_space_left_them_off(self):
        self.assertIn("AerieOS's own, aerie-ask, aerie-diagnose", self.said({}, []))
        preamble.prefs_mod = type("P", (), {"get": staticmethod(lambda _p: {"tc_off": ["aerie-skills"]})})
        self.assertNotIn("aerie-diagnose", preamble.packs_line("web"))


class Told(unittest.TestCase):
    """What a session is told of its space (aerie settings --json): each
    skill of every pack switched on there, as PACK:NAME:PATH."""

    def told(self, on, off=()):
        import subprocess
        state = tempfile.mkdtemp()
        clean, _ = toolpacks.validate(kept())
        Path(state, "claude-prefs.json").write_text(json.dumps({"projects": {"app": {"packs_on": on, "tc_off": list(off)}}}))
        Path(state, "toolpacks.json").write_text(json.dumps({"packs": {"dunnock": {"manifest": clean}}}))
        lib = HERE.parents[1] / "lib"
        p = subprocess.run([sys.executable, str(lib / "settings-verbs.py"), "show", str(HERE.parent), "app"],
                           env=dict(os.environ, DASHBOARD_STATE=state, PYTHONPATH=str(lib), AERIE_SETTINGS_JSON="1"),
                           capture_output=True, text=True, check=False)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def test_the_skills_of_a_pack_switched_on(self):
        doc = self.told(["dunnock"])
        self.assertEqual(doc["skills_on"], ["dunnock:answering-a-review:skills/answering-a-review",
                                            "dunnock:reading-a-review:skills/reading-a-review"])
        self.assertNotIn("dunnock", doc["toolchains_off"])
        # ...with what its maker tells a session about one of them, by name.
        self.assertEqual(list(doc["skills_notes"]), ["dunnock:answering-a-review"])
        self.assertIn("aerie bug add", doc["skills_notes"]["dunnock:answering-a-review"])

    def test_one_skill_left_off_is_not_given_and_the_rest_are(self):
        doc = self.told(["dunnock"], off=["dunnock;answering-a-review", "aerie-skills;aerie-plan"])
        self.assertEqual(doc["skills_on"], ["dunnock:reading-a-review:skills/reading-a-review"])
        self.assertEqual(doc["skills_notes"], {}, "its maker's note goes with it")
        self.assertEqual(doc["skills_shipped"], [n for n in SHIPPED if n != "aerie-plan"])
        self.assertEqual([n for n in doc["toolchains_off"] if ";" in n], [], "a skill left off is no toolchain hidden from a session's view")
        self.assertNotIn("dunnock", doc["toolchains_off"])

    def test_none_of_one_left_off(self):
        doc = self.told([])
        self.assertEqual(doc["skills_on"], [])
        self.assertEqual(doc["skills_notes"], {})
        self.assertIn("dunnock", doc["toolchains_off"])


    def test_aerieos_s_own_unless_the_space_left_them_off(self):
        doc = self.told([])
        self.assertEqual(doc["skills_shipped"], SHIPPED)
        off = self.told([], off=["aerie-skills"])
        self.assertEqual(off["skills_shipped"], [])
        self.assertNotIn("aerie-skills", off["toolchains_off"], "the switch is no toolchain for a view to hide")
        self.assertIn("aerie-skills", off["tc_off"])


class Shipped(unittest.TestCase):
    """The skills AerieOS ships (config/skills): each a folder named for
    its skill, whose SKILL.md says that name and when to use it, short
    enough to read whole, and carried to nodes with the bundle."""

    def test_each_says_its_own_name_and_when_to_use_it(self):
        self.assertEqual(skillsshipped.names(), SHIPPED)
        for n in SHIPPED:
            text = (ROOT / "config" / "skills" / n / "SKILL.md").read_text()
            head = text.split("---")[1]
            self.assertIn(f"name: {n}\n", head, n)
            self.assertRegex(head, r"description: .{40,}\bUse (when|before|after)\b", n)
            self.assertLess(len(text.splitlines()), 60, n)
            self.assertTrue(packformat.SKILL_NAME.fullmatch(n))

    def test_one_is_read_whole_by_its_name_and_no_other_file_is(self):
        for n in SHIPPED:
            self.assertEqual(skillsshipped.text(n), (ROOT / "config" / "skills" / n / "SKILL.md").read_text(), n)
        for n in ("", "nope", "../skills/aerie-ask", "aerie-ask/SKILL.md", "README.md"):
            self.assertIsNone(skillsshipped.text(n), n)

    def test_they_ride_in_the_bundle_and_no_pack_takes_their_switch(self):
        sys.path.insert(0, str(ROOT / "scripts" / "lib"))
        import bundleparts
        self.assertIn("config/skills", bundleparts.PARTS)
        files = [rel for rel, _ in bundleparts.files(str(ROOT), bundleparts.PARTS)] if hasattr(bundleparts, "files") else []
        self.assertTrue(any(str(f).endswith("config/skills/aerie-prove/SKILL.md") for f in files), files[:3])
        self.assertTrue(any("switches AerieOS's own skills" in e for e in toolpacks.validate({**kept(), "name": "aerie-skills"})[1]))
        self.assertEqual(toolpacks.SKILLS_SWITCH, skillsshipped.SWITCH)


class Bound(unittest.TestCase):
    def setUp(self):
        path = HERE.parents[2] / "nodes" / "bb-session"
        loader = importlib.machinery.SourceFileLoader("bb_session_skills", str(path))
        spec = importlib.util.spec_from_loader("bb_session_skills", loader)
        self.s = importlib.util.module_from_spec(spec)
        loader.exec_module(self.s)
        self.d = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.d, "config"))

    def rows(self, rows):
        Path(self.d, "config", "agents.json").write_text(json.dumps({"agents": rows}))
        return self.s.agent_skills({"BUNDLE": self.d})

    def test_the_folder_is_the_row_s_held_to_a_plain_path_under_the_home(self):
        got = self.rows([{"id": "claude", "skills": {"dir": ".claude/skills"}}, {"id": "codex", "skills": {"dir": ".agents/skills"}},
                         {"id": "kite", "skills": {"dir": "../etc"}}, {"id": "wren", "skills": {"dir": "/root/skills"}},
                         {"id": "grok"}, {"id": "Bad", "skills": {"dir": ".bad/skills"}}])
        self.assertEqual(got, {"claude": ".claude/skills", "codex": ".agents/skills"})

    def test_a_skills_folder_that_is_a_link_is_given_none_and_refuses_nothing(self):
        home = tempfile.mkdtemp()
        self.assertTrue(self.s._plain_under(home, ".claude/skills"), "not there yet: made as folders")
        os.makedirs(os.path.join(home, ".claude", "skills", "mine"))
        self.assertTrue(self.s._plain_under(home, ".claude/skills"))
        self.assertTrue(self.s._plain_under(home, ".claude/skills/aerie-ask"))
        os.symlink("/", os.path.join(home, ".claude", "skills", "etc"))
        self.assertFalse(self.s._plain_under(home, ".claude/skills/etc"), "a name that is a link is not bound on")
        other = tempfile.mkdtemp()
        os.makedirs(os.path.join(home, ".agents"))
        os.symlink(other, os.path.join(home, ".agents", "skills"))
        self.assertFalse(self.s._plain_under(home, ".agents/skills"), "the folder itself a link: no skills, no refusal")

    def test_the_helper_takes_the_agent_it_is_of(self):
        out, rest = self.s.args(["--project", "web", "--agent", "codex", "--", "run"])
        self.assertEqual((out["agent"], rest), ("codex", ["run"]))
        with self.assertRaises(self.s.Refused):
            self.s.args(["--agent", "../x"])


class Note(unittest.TestCase):
    """The launcher's skill_note: a pack's note at the head of the copy a
    session reads, under the front matter whatever the file's line endings,
    and nothing written where there is no note for that pack's skill."""

    def run_note(self, text, notes, key):
        import subprocess
        d = tempfile.mkdtemp()
        tty = (HERE.parent / "bb-tty").read_text()
        fn = tty[tty.index("skill_note() {"):]
        fn = fn[:fn.index("\n}\n") + 3]
        Path(d, "fn.sh").write_text(fn)
        Path(d, "SKILL.md").write_bytes(text)
        p = subprocess.run(["bash", "-c", f'. "{d}/fn.sh"; skill_note "{d}/SKILL.md" "$1"', "x", key],
                           env=dict(os.environ, AERIE_SKILLS_NOTES=json.dumps(notes)), capture_output=True, text=True, check=False)
        self.assertEqual(p.returncode, 0, p.stderr)
        return Path(d, "SKILL.md").read_bytes().decode()

    def test_the_note_goes_under_the_front_matter_and_the_skill_follows_whole(self):
        body = b"---\nname: a\ndescription: d\n---\n\n# A\n\nUse `x` & \"y\" --- here.\n"
        got = self.run_note(body, {"kit:a": 'Use `aerie bug add`, "quoted" & $HOME.'}, "kit:a")
        head, rest = got.split("> **On AerieOS**", 1)
        self.assertEqual(head, "---\nname: a\ndescription: d\n---\n\n")
        self.assertIn('added to this copy; what follows it is the skill as its author wrote it): Use `aerie bug add`, "quoted" & $HOME.\n', rest)
        self.assertTrue(rest.endswith("\n# A\n\nUse `x` & \"y\" --- here.\n"), rest)

    def test_windows_line_endings_and_a_mark_keep_the_front_matter_first(self):
        got = self.run_note(b"\xef\xbb\xbf---\r\nname: a\r\n---\r\nbody\r\n", {"kit:a": "local"}, "kit:a")
        self.assertLess(got.index("name: a"), got.index("On AerieOS"))
        self.assertLess(got.index("On AerieOS"), got.index("body"))

    def test_another_pack_s_note_for_the_same_name_is_not_this_one_s(self):
        body = b"---\nname: a\n---\nbody\n"
        self.assertEqual(self.run_note(body, {"other:a": "not yours"}, "kit:a"), body.decode())
        self.assertEqual(self.run_note(body, {}, "kit:a"), body.decode())


if __name__ == "__main__":
    unittest.main()
