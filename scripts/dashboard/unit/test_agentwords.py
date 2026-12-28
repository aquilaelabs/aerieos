"""agentwords.py: what an agent's adapter says of its launch, held to its
shape. Every shipped row passes it as an AerieOS entry and comes back as it
was written, so the table and a pack's manifest are one dialect; a third
party may say all of it but what names a part of AerieOS itself; a word a
shell would act on, a status verb that runs another program and a key this
build does not know are each refused by name; and a pack that says its
launch is started by the same writer a shipped agent is."""
import copy
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import agentwords  # noqa: E402
import packformat  # noqa: E402
import toolpacks  # noqa: E402

import agents  # noqa: E402
sys.path.insert(0, HERE)
import rowsfile  # noqa: E402

# The agents this release carries, each as its manifest says its own.
ROWS = [dict(agents.fixture_manifest(i)["agent"], id=i) for i in agents.fixture_ids()]
with open(os.path.join(HERE, "packformat", "6", "dunlin.json"), encoding="utf-8") as _f:
    DUNLIN = json.load(_f)


def plain(d):
    """A row's words without its notes."""
    return {k: plain(v) for k, v in d.items() if not k.startswith("//")} if isinstance(d, dict) else d


def checked(row, official):
    errors = []
    cmd = row.get("command") or row["id"]
    return (agentwords.launch_checked(row["launch"], cmd, errors, official=official, model_from=row.get("model_from") or "list"),
            agentwords.beside_checked(row, errors, official=official), agentwords.hooks_place_checked(row["hooks"], errors, official=official), errors)


class Shipped(unittest.TestCase):
    def test_every_row_passes_as_an_aerieos_entry_and_comes_back_as_written(self):
        for row in ROWS:
            launch, beside, place, errors = checked(row, True)
            self.assertEqual(errors, [], row["id"])
            self.assertEqual(launch, plain(row["launch"]), row["id"])
            for k in ("efforts", "model_from", "state_from", "log", "page", "mcp", "plugins"):
                if row.get(k) is not None:
                    self.assertEqual(beside.get(k), plain(row[k]), (row["id"], k))
            for k in ("home_env", "home", "keep", "log", "matchers"):
                self.assertEqual(place.get(k), row["hooks"].get(k), (row["id"], k))

    def test_a_third_party_says_all_of_it_but_what_names_a_part_of_aerieos(self):
        own = {"claude": ("resume.store", "trust", "model_from", "matchers"), "codex": ("hook_trust",), "open": ("env_from", "briefing.how", "hooks.log")}
        for row in ROWS:
            errors = checked(row, False)[3]
            self.assertEqual(len(errors), len(own.get(row["id"], ())), (row["id"], errors))
            for word in own.get(row["id"], ()):
                self.assertTrue(any(word in e for e in errors), (row["id"], word, errors))


class Refused(unittest.TestCase):
    def errors(self, **launch):
        m = json.loads(json.dumps(DUNLIN))
        m["agent"]["launch"].update(launch)
        return [e for e in toolpacks.validate(m)[1] if e.startswith("agent.")]

    def test_resume_words_may_name_the_session_s_tree_once(self):
        store = {"find": "sessions", "name": "rollout-*-{id}.jsonl", "put": "sessions/{date}/rollout-{stamp}-{id}.jsonl"}
        self.assertEqual(self.errors(resume={"args": ["resume", "{id}", "-C", "{tree}"], "store": store}), [])
        for bad in (["resume", "{tree}"], ["resume", "{id}", "-C", "{tree}", "{tree}"], ["{id}", "--cd={tree}", "{tree}"]):
            self.assertTrue(any("resume.args" in e for e in self.errors(resume={"args": bad, "store": store})), bad)
        # ...and a manifest that uses it says a framework that has it.
        m = json.loads(json.dumps(DUNLIN))
        m["agent"]["launch"]["resume"] = {"args": ["resume", "{id}", "-C", "{tree}"], "store": store}
        m["framework"] = "7.5"
        self.assertTrue(any("7.8" in e and "{tree}" in e for e in toolpacks.validate(m)[1]), toolpacks.validate(m)[1])
        m["framework"] = "7.8"
        self.assertEqual([e for e in toolpacks.validate(m)[1] if "7.8" in e], [])

    def test_resume_words_may_say_a_conversation_stays_in_its_tree(self):
        store = {"find": "sessions", "path": "*/{id}/updates.jsonl", "only_here": True}
        m = json.loads(json.dumps(DUNLIN))
        m["agent"]["launch"]["resume"] = {"args": ["--resume", "{id}"], "same_tree": True, "store": store}
        m["framework"] = "7.8"
        self.assertTrue(any("7.9" in e and "same_tree" in e for e in toolpacks.validate(m)[1]), toolpacks.validate(m)[1])
        m["framework"] = "7.9"
        got, errors = toolpacks.validate(m)
        self.assertEqual(errors, [])
        self.assertIs(got["pack_agent"]["launch"]["resume"]["same_tree"], True)
        self.assertTrue(any("same_tree" in e for e in self.errors(resume={"args": ["--resume", "{id}"], "same_tree": "yes", "store": store})))

    def test_a_setting_that_lets_it_past_its_own_tree_is_plain_and_beside_launch(self):
        m = json.loads(json.dumps(DUNLIN))
        good = {"flag": "--settings", "json": {"allowOutside": True, "mode": "ask", "most": 3}}
        m["agent"]["elsewhere"] = good
        m["framework"] = "8.11"
        self.assertTrue(any("8.12" in e and "elsewhere" in e for e in toolpacks.validate(m)[1]), toolpacks.validate(m)[1])
        m["framework"] = "8.12"
        got, errors = toolpacks.validate(m)
        self.assertEqual((errors, got["pack_agent"]["elsewhere"]), ([], good))
        for bad in ({"flag": "--settings", "json": {}}, {"flag": "settings", "json": {"a": True}}, {"flag": "--settings", "json": {"a": "$(id)"}},
                    {"flag": "--settings", "json": {"a'b": True}}, {"flag": "--settings", "json": {"a": {"b": 1}}}, ["--settings", "x"],
                    {"flag": "--settings", "json": {"a": True}, "more": 1}):
            m["agent"]["elsewhere"] = bad
            self.assertTrue(any("agent.elsewhere" in e for e in toolpacks.validate(m)[1]), bad)

    def test_how_a_program_says_it_asks_is_its_titles_marks_and_beside_its_title(self):
        m = json.loads(json.dumps(DUNLIN))
        m["agent"]["asking"] = {"title": ["\u2691"]}
        m["framework"] = "8.12"
        self.assertTrue(any("8.13" in e and "asking" in e for e in toolpacks.validate(m)[1]), toolpacks.validate(m)[1])
        m["framework"] = "8.13"
        got, errors = toolpacks.validate(m)
        self.assertEqual((errors, got["pack_agent"]["asking"]), ([], {"title": ["\u2691"]}))
        self.assertEqual(agents.row_of("dunlin", got["pack_agent"])["asking"], {"title": ["\u2691"]}, "its row carries the word to the nodes")
        for bad in ({}, {"title": []}, {"title": ["ab"]}, {"title": ["a"]}, {"title": "\u2691"}, {"title": ["<"]}, {"title": ["\u2691"], "screen": "x"}, ["\u2691"]):
            m["agent"]["asking"] = bad
            self.assertTrue(any("agent.asking" in e for e in toolpacks.validate(m)[1]), bad)

    def test_the_kept_manifest_is_taken_at_format_6_and_refused_at_5(self):
        got, errors = toolpacks.validate(DUNLIN)
        self.assertEqual(errors, [])
        self.assertEqual(got["format"], toolpacks.LAUNCH_FORMAT)
        self.assertEqual(got["pack_agent"]["launch"], DUNLIN["agent"]["launch"])
        self.assertIn("how it is launched is pack format 6's", " ".join(toolpacks.validate({**DUNLIN, "format": 5})[1]))
        self.assertIn(6, packformat.FORMATS)

    def test_a_word_a_shell_acts_on_is_no_word(self):
        for launch in ({"model_args": ["--model", "$(id){model}"]}, {"model_args": ["--model", "`id`{model}"]}, {"effort_args": ["-e", "{effort}; id"]},
                       {"base": ["--x", "a b"]}, {"base": ["$(id)"]}, {"own_server": "--x*) id ;; *"}, {"own_server": "x"},
                       {"briefing": {"how": "arg-json", "args": ["-c", "x=$(id){json}"]}}, {"briefing": {"how": "arg-json", "args": ["-c", "x"]}},
                       {"briefing": {"how": "flag-text", "flag": "--r; id"}}, {"briefing": {"how": "dir-env", "env": "PATH", "file": "A.md"}},
                       {"briefing": {"how": "dir-env", "env": "DUNLIN_DIR", "file": "../A.md"}}, {"briefing": {"how": "config"}},
                       {"respawn": {"newest": "../x", "flag": "--resume"}}, {"respawn": {"newest": "", "flag": "--r $(id)"}},
                       {"env": {"PATH": "x"}}, {"env": {"DUNLIN_X": "a b"}}, {"env_from": {"DUNLIN_X": "/etc/{dir}/../x"}},
                       {"env_from": {"DUNLIN_KEY": "{router_key}"}}, {"env_from": {"AERIE_TOKEN": "{id}"}},
                       {"trust": {"how": "toml-table", "file": "config.toml", "table": "t", "line": "x = 1\nrm = 2"}},
                       {"trust": {"how": "toml-table", "file": "../config.toml", "table": "t", "line": "x = 1"}}, {"trust": {"how": "own"}},
                       {"resume": {"args": ["--resume", "{id}"], "store": {"at": "../{id}.jsonl"}}}, {"resume": {"args": ["--resume"]}},
                       {"resume": {"args": ["--resume", "{id}"], "store": {"own": True}}},
                       {"hook_trust": {"script": "x", "home_env": "X_HOME", "home": ".x", "arg": "-c", "bypass": "--b"}},
                       {"more_dirs": ["--add-dir", "/etc"]}, {"first_prompt": {"how": "flag", "flag": "x"}},
                       {"model_env": {"DUNLIN_CONFIG": '{"model":"r/$(id){model}"}'}}, {"model_env": {"DUNLIN_CONFIG": '{"model":"`id`{model}"}'}},
                       {"model_env": {"DUNLIN_CONFIG": '{"model":"r/{model}","k":"{router_key}"}'}}, {"model_env": {"DUNLIN_CONFIG": '{"model":"r"}'}},
                       {"model_env": {"PATH": "{model}"}}, {"model_env": {"DUNLIN_A": "{model}", "DUNLIN_B": "{model}"}},
                       {"model_env": {"DUNLIN_CONFIG": "{model}{model}"}}):
            self.assertTrue(self.errors(**launch), launch)
        self.assertEqual(self.errors(model_env={"DUNLIN_CONFIG": '{"model":"router/{model}"}'}), [],
                         "a model handed over in its config's own variable")

    def test_a_status_verb_runs_the_agent_s_own_program(self):
        ok = {"status": ["dunlin", "auth", "status"], "out_starts": "not signed in"}
        self.assertEqual(self.errors(signed_in=ok), [])
        for bad in ({"status": ["rm", "-rf", "x"], "out_starts": "no"}, {"status": ["dunlin", "status"]},
                    {"status": ["dunlin", "status"], "out_starts": "no", "out_squeezed": "x"}, {"file": "/etc/passwd"}, {}):
            self.assertTrue(self.errors(signed_in=bad), bad)

    def test_a_key_this_build_does_not_know_is_refused_by_name(self):
        said = self.errors(later={"x": 1})
        self.assertEqual(len(said), 1)
        self.assertIn("agent.launch says later, which this AerieOS does not read", said[0])
        self.assertTrue(self.errors(resume={"args": ["--resume", "{id}"], "store": {"at": "s/{id}.jsonl", "later": 1}}))

    def test_what_a_view_keeps_for_an_agent_is_plain_names_inside_its_own_folder(self):
        # (pack format 7) A folder of its own under /tmp, and one under its
        # own folder in the home: names, never a path out of either.
        m = copy.deepcopy(DUNLIN)
        m["agent"]["launch"]["view"] = {"tmp": "dunlin-{uid}", "own": ".dunlin/sessions"}
        self.assertIn("pack format 7", " ".join(toolpacks.validate(m)[1]), "said in a manifest of an earlier format")
        m.update(format=7, framework="7.5")
        got, errors = toolpacks.validate(m)
        self.assertEqual(errors, [])
        self.assertEqual(got["pack_agent"]["launch"]["view"], {"tmp": "dunlin-{uid}", "own": ".dunlin/sessions"})
        for bad in ({"tmp": "../etc"}, {"tmp": "a/b"}, {"tmp": "x-{uid}-{uid}"}, {"tmp": ".X11-unix"}, {"own": "sessions"},
                    {"own": "../.ssh/x"}, {"own": ".ssh/keys"}, {"own": "/etc/x"}, {}, {"tmp": "ok", "elsewhere": "x"}):
            m["agent"]["launch"]["view"] = bad
            self.assertTrue(toolpacks.validate(m)[1], bad)

    def test_a_manifest_says_its_launch_or_the_older_words_never_both(self):
        m = json.loads(json.dumps(DUNLIN))
        m["agent"]["respawn"] = ["-c"]
        self.assertIn("the older way of saying the same", " ".join(toolpacks.validate(m)[1]))
        m = json.loads(json.dumps(DUNLIN))
        del m["agent"]["launch"]["model_args"]
        self.assertIn("agent.launch.model_args", " ".join(toolpacks.validate(m)[1]))


class Launched(unittest.TestCase):
    """The same writer a shipped agent's launcher comes from."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        rowsfile.write_adapters(os.path.join(self.d, "agents.json"), {"dunlin": toolpacks.validate(DUNLIN)[0]["pack_agent"]})
        patch = mock.patch.dict(os.environ, {"AERIE_AGENTS_JSON": os.path.join(self.d, "agents.json"), "HOME": self.d,
                                             "LAUNCH_MODEL": "dunlin-2", "LAUNCH_EFFORT": "high", "AERIE_AGENT_BRIEFING": os.path.join(self.d, "brief.txt")})
        patch.start()
        self.addCleanup(patch.stop)
        path = os.path.join(HERE, "..", "bb-agent-hook")
        loader = importlib.machinery.SourceFileLoader("bb_agent_hook_words", path)
        spec = importlib.util.spec_from_loader("bb_agent_hook_words", loader)
        self.h = importlib.util.module_from_spec(spec)
        loader.exec_module(self.h)

    def test_its_lines_put_its_own_words_on_its_command(self):
        with open(os.path.join(self.d, "brief.txt"), "w") as f:
            f.write('the "briefing"\n')
        lines = self.h.launch_lines("dunlin", os.path.join(self.d, "cache"), os.path.join(self.d, "t")) + self.h.launch_respawn("dunlin", os.path.join(self.d, "t"))
        script = "extra=()\n" + lines + 'printf "%s\\n" "${extra[@]}"; printf "env %s %s\\n" "$DUNLIN_TELEMETRY" "$DUNLIN_STATE_DIR"\n'
        out = subprocess.run(["bash", "-c", script, "launcher"], capture_output=True, text=True, check=True, env={"PATH": os.environ["PATH"]}).stdout.split("\n")
        self.assertEqual(out[:6], ["--model", "dunlin-2", "--set", 'effort="high"', "--set", 'instructions="the \\"briefing\\"\\n"'])
        self.assertIn(f"env off {self.d}/cache/dunlin", out)
        self.assertIn("AGENT_ELSEWHERE_FLAG=''\n", self.h.agent_facts("dunlin"))
        with mock.patch.object(self.h, "_launch", lambda a, real=self.h._launch: ({**real(a)[0], "elsewhere": {"flag": "--settings", "json": {"allowOutside": True, "mode": "ask"}}}, real(a)[1])):
            said = subprocess.run(["bash", "-c", self.h.agent_facts("dunlin") + 'printf "%s|%s" "$AGENT_ELSEWHERE_FLAG" "$AGENT_ELSEWHERE"'],
                                  capture_output=True, text=True, check=True).stdout
        self.assertEqual(said, '--settings|{"allowOutside":true,"mode":"ask"}')
        facts = self.h.agent_facts("dunlin")
        for line in ("AGENT_BRIEF_HOW=arg-json", "AGENT_RESUME_FLAG=--resume", "AGENT_TRUST_HOW=toml-table",
                     "AGENT_MORE_DIRS=--add-dir", "AGENT_FIRST_FLAG=-i", "AGENT_EFFORTS='low high'", "AGENT_BASE=(dunlin --no-update-check)"):
            self.assertIn(line + "\n", facts)

    def test_it_is_signed_in_by_its_own_words_and_its_files_are_under_its_own_home(self):
        self.assertFalse(self.h.signed_in("dunlin"))
        os.makedirs(os.path.join(self.d, ".dunlin"))
        with open(os.path.join(self.d, ".dunlin", "auth.json"), "w") as f:
            json.dump({"account": {"email": "pat@example.com"}}, f)
        self.assertTrue(self.h.signed_in("dunlin"))
        wrote = self.h.pack_hooks("dunlin", self.d, "/b/h dunlin")
        # Where the kept manifest says: its own words, which a rename never rewrites.
        self.assertEqual(wrote, os.path.realpath(os.path.join(self.d, ".dunlin", DUNLIN["agent"]["hooks"]["file"])))
        self.assertEqual(self.h.first_run("dunlin", "/w/tree"), os.path.join(self.d, ".dunlin", "config.toml"))
        with open(os.path.join(self.d, ".dunlin", "config.toml")) as f:
            self.assertIn('[folders."/w/tree"]\ntrusted = true', f.read())
        # A session's tree is a worktree, and an agent may ask about the
        # checkout behind it (Grok did, on a node no hand had answered on):
        # both are answered, once each.
        repo, wt = os.path.join(self.d, "space"), os.path.join(self.d, "wt")
        os.makedirs(os.path.join(repo, ".git", "worktrees", "wt"))
        os.makedirs(wt)
        with open(os.path.join(wt, ".git"), "w") as f:
            f.write(f"gitdir: {repo}/.git/worktrees/wt\n")
        self.assertEqual(self.h.first_run("dunlin", wt), os.path.join(self.d, ".dunlin", "config.toml"))
        with open(os.path.join(self.d, ".dunlin", "config.toml")) as f:
            text = f.read()
        self.assertIn(f'[folders."{wt}"]\ntrusted = true', text)
        self.assertIn(f'[folders."{repo}"]\ntrusted = true', text)
        self.assertEqual(self.h.first_run("dunlin", wt), "", "and nothing is added a second time")
        kept = os.path.join(self.d, "kept.jsonl")
        with open(kept, "w") as f:
            f.write("{}\n")
        words, why = self.h.resume_args("dunlin", "abc123", kept)
        self.assertEqual((words, why), (["--resume", "abc123"], ""))
        # {tree} in the words is the session's tree (framework 7.8): a
        # program that asks which directory a conversation recorded
        # elsewhere goes on in is told, and asks nobody.
        from unittest import mock
        row, L = self.h._launch("dunlin")[:2]
        L2 = {**L, "resume": {"args": ["resume", "{id}", "-C", "{tree}"], "store": {"at": "kept/{id}.jsonl"}}}
        with mock.patch.object(self.h, "_launch", lambda a: (row, L2)), mock.patch.dict(os.environ, {"AERIE_TREE": "/w/tree-2"}):
            self.assertEqual(self.h.resume_args("dunlin", "abc123", kept), (["resume", "abc123", "-C", "/w/tree-2"], ""))
        # ...and the launcher says which tree when it asks: the variable is
        # exported only as the session starts, and without it the words
        # named the launcher's own directory, the account's home (a Codex
        # resumed on dev sat in ~, 14 Dec).
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bb-tty"), encoding="utf-8") as f:
            asks = [line for line in f if "--resume-args" in line and "python3" in line]
        self.assertTrue(asks and all('AERIE_TREE="$dir" python3' in line for line in asks), asks)
        import glob
        self.assertEqual(len(glob.glob(os.path.join(self.d, ".dunlin", "sessions", "*", "*", "*", "abc123", "log.jsonl"))), 1)


if __name__ == "__main__":
    unittest.main()
