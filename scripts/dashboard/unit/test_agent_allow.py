"""What a coding agent need not ask about: the aerie verbs the
controller decides and the ones that only read, said to each agent the way
its manifest says it is told, and nothing that runs a command of the
session's own."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import agents  # noqa: E402
import toolpacks  # noqa: E402


class Allow(unittest.TestCase):
    def test_each_shipped_agent_is_told_in_its_own_words(self):
        claude = agents.allow_plan("claude")
        self.assertIn("Bash(aerie version *)", claude["settings"])
        self.assertIn("Bash(aerie bug *)", claude["settings"])
        self.assertFalse([r for r in claude["settings"] if r.startswith("Bash(bb ")], "a name no PATH carries is allowed nothing")
        self.assertEqual((claude["args"], claude["file"]), ([], None))
        grok = agents.allow_plan("grok")["args"]
        self.assertEqual(grok[:2], ["--allow", "Bash(aerie version:*)"])
        # Copilot's rules name a command by its first word alone, so a rule
        # for one aerie verb matched nothing and one for all of aerie would
        # hand it `aerie run`: it is told nothing, and its page says why.
        self.assertEqual(agents.allow_plan("copilot"), {"settings": [], "args": [], "file": None})
        self.assertIn("Copilot asks before each aerie command", agents.allow_says("copilot"))
        self.assertEqual(agents.allow_says("claude"), "")
        # The sentence is the manifest's: no page script names an agent to say it.
        here = os.path.join(os.path.dirname(__file__), "..")
        for name in ("page-agents.js", "tab-installed.js"):
            with open(os.path.join(here, name), encoding="utf-8") as f:
                self.assertNotIn("Copilot asks", f.read(), name)
        codex = agents.allow_plan("codex")["file"]
        self.assertEqual(codex["path"], ".codex/rules/aerieos.rules")
        self.assertIn('prefix_rule(pattern=["aerie", "version"], decision="allow")', codex["text"])
        # OpenCode is started with every command allowed already, and an
        # agent nobody knows is told nothing.
        for nobody in ("open", "nosuch"):
            self.assertEqual(agents.allow_plan(nobody), {"settings": [], "args": [], "file": None})

    def test_nothing_that_runs_a_command_of_the_sessions_own(self):
        plans = [agents.allow_plan(a) for a in ("claude", "codex", "grok")]
        said = json.dumps(plans)
        for verb in ("run", "gpu", "shell", "browser", "login", "token", "users", "-p"):
            self.assertNotIn(f"aerie {verb}", said, verb)
            self.assertNotIn(json.dumps(["aerie", verb]), said, verb)
        # Never the whole command: that would hand `aerie run -- anything` past the agent's check.
        self.assertNotIn("Bash(aerie *)", said)
        self.assertNotIn("shell(aerie:*)", said)
        for verb in ("version", "roadmap", "bug", "git", "forge", "devapp", "sign"):
            self.assertIn(f"aerie {verb}", said)
        # A verb one of whose sub-verbs runs the session's own script is
        # told by its other sub-verbs, never whole.
        claude = plans[0]["settings"]
        for whole in ("tests", "capture", "dashboard"):
            self.assertNotIn(f"Bash(aerie {whole} *)", claude, whole)
        self.assertIn("Bash(aerie tests run *)", claude)
        self.assertNotIn("Bash(aerie tests probe *)", claude)
        self.assertIn("Bash(aerie capture shot *)", claude)
        self.assertNotIn("Bash(aerie capture reel *)", claude)
        self.assertIn('prefix_rule(pattern=["aerie", "tests", "unit"], decision="allow")', plans[1]["file"]["text"])

    def test_what_only_reads_is_not_asked_about_either(self):
        """An agent asked at each reading verb the first time it met it:
        thirty questions for what nobody would refuse."""
        claude = agents.allow_plan("claude")["settings"]
        for verb in ("status", "help", "map", "catchup", "jobs", "logs", "ci-log", "node", "toolchains", "transcripts",
                     "lint", "build", "test", "emu"):
            self.assertIn(f"Bash(aerie {verb} *)", claude, verb)
        self.assertEqual(len(claude), len(set(claude)), "each said once")
        self.assertTrue(agents.own_command(["aerie", "map", "find", "render"]))
        self.assertTrue(agents.own_command(["aerie", "tests", "preflight", "--dry"]))
        for words in (["aerie", "run", "--", "rm", "-rf", "x"], ["aerie", "tests", "probe", "x.mjs"], ["aerie", "tests"],
                      ["aerie", "-p", "other", "roadmap"], ["aeriex", "status"], ["aerie"], ["bb", "status"]):
            self.assertFalse(agents.own_command(words), words)
        # Every verb named is one aerie has: a verb renamed would be a rule for nothing.
        with open(os.path.join(os.path.dirname(__file__), "..", "..", "aerie"), encoding="utf-8") as f:
            script = f.read()
        for _name, verb, *_sub in agents.own_patterns():
            self.assertRegex(script, r"(?m)^\s+(?:[a-z0-9|-]+\|)?" + verb.replace("-", r"\-") + r"(?:\|[a-z0-9|-]+)?\)", verb)

    def test_a_manifest_s_words_are_held_to_a_shape(self):
        ok = {"how": "flag", "flag": "--allow", "rule": "Bash({cmd}:*)"}
        self.assertEqual(agents.allow_checked(ok), (ok, ""))
        self.assertEqual(agents.allow_checked(None), (None, ""))
        self.assertEqual(agents.allow_checked({"how": "none"}), (None, ""))
        why = {"how": "none", "says": "It asks before each aerie command: its rules name a command by its first word."}
        self.assertEqual(agents.allow_checked(why), (why, ""))
        self.assertEqual(agents.allow_plan("zed", why), {"settings": [], "args": [], "file": None})
        for bad in ({"how": "none", "says": "<b>x</b> " * 4}, {"how": "none", "says": "short"}, {"how": "none", "says": ["a list"]}):
            spec, said = agents.allow_checked(bad)
            self.assertIsNone(spec, bad)
            self.assertTrue(said, bad)
        for bad in ({"how": "magic", "rule": "x {cmd}"}, {"how": "flag", "flag": "allow", "rule": "x({cmd})"},
                    {"how": "flag", "flag": "--allow", "rule": "no place for the command"},
                    {"how": "flag", "flag": "--allow", "rule": "x({cmd}); rm -rf $HOME"},
                    {"how": "rules-file", "file": "../etc/x", "rule": "r({argv})"},
                    {"how": "rules-file", "file": "/etc/x", "rule": "r({argv})"}):
            spec, why = agents.allow_checked(bad)
            self.assertIsNone(spec, bad)
            self.assertTrue(why, bad)

    def test_a_pack_s_agent_says_its_own(self):
        plan = agents.allow_plan("zed", {"how": "flag", "flag": "--auto-approve", "rule": "{cmd}"})
        self.assertEqual(plan["args"][:2], ["--auto-approve", "aerie version"])
        errors, out = [], {}
        toolpacks._agent_allow({"allow": {"how": "flag", "flag": "--auto-approve", "rule": "{cmd}"}}, out, errors)
        self.assertEqual((errors, out["allow"]["flag"]), ([], "--auto-approve"))
        errors, out = [], {}
        toolpacks._agent_allow({"allow": {"how": "flag", "flag": "nope", "rule": "{cmd}"}}, out, errors)
        self.assertTrue(errors)
        self.assertNotIn("allow", out)


if __name__ == "__main__":
    unittest.main()
