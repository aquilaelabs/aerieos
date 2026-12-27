"""bb-agent-hook: Codex's, Copilot's and Grok's hooks hold Claude's
guards. Their payloads said again in Claude Code's shape, the same hooks run
in the same order, and a refusal answered in each agent's own way; against
stand-in hooks, never the real controller."""
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shlex
import subprocess
import shutil
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "..", "bb-agent-hook")


def load():
    loader = importlib.machinery.SourceFileLoader("bb_agent_hook", PATH)
    spec = importlib.util.spec_from_loader("bb_agent_hook", loader)
    m = importlib.util.module_from_spec(spec)
    loader.exec_module(m)
    return m


class Shape(unittest.TestCase):
    def setUp(self):
        self.h = load()

    def test_a_codex_shell_call_reads_as_bash_and_its_script(self):
        got = self.h.as_claude("codex", {"tool_name": "shell", "tool_input": {"command": ["bash", "-lc", "git push --force"]}})
        self.assertEqual((got["tool_name"], got["tool_input"]), ("Bash", {"command": "git push --force"}))

    def test_a_codex_patch_reads_as_an_edit_of_its_file(self):
        got = self.h.as_claude("codex", {"tool_name": "apply_patch",
                                         "tool_input": {"input": "*** Begin Patch\n*** Update File: src/a.py\n@@\n"}})
        self.assertEqual((got["tool_name"], got["tool_input"]), ("Edit", {"file_path": "src/a.py"}))

    def test_a_copilot_call_comes_in_camel_case(self):
        got = self.h.as_claude("copilot", {"sessionId": "s1", "toolName": "bash", "toolArgs": json.dumps({"command": "ls"}),
                                           "cwd": "/w"})
        self.assertEqual((got["session_id"], got["tool_name"], got["tool_input"], got["cwd"]),
                         ("s1", "Bash", {"command": "ls"}, "/w"))

    def test_a_grok_call_comes_in_camel_case_with_its_own_tool_names(self):
        got = self.h.as_claude("grok", {"sessionId": "g1", "toolName": "run_terminal_command",
                                        "toolInput": {"command": "ls"}, "cwd": "/w"})
        self.assertEqual((got["session_id"], got["tool_name"], got["tool_input"], got["cwd"]),
                         ("g1", "Bash", {"command": "ls"}, "/w"))
        got = self.h.as_claude("grok", {"toolName": "search_replace", "toolInput": {"file_path": "src/a.rs"}})
        self.assertEqual((got["tool_name"], got["tool_input"]), ("Edit", {"file_path": "src/a.rs"}))

    def test_grok_s_events_are_claude_s_names_without_the_asking_mark(self):
        self.assertEqual(self.h.agent_events("grok"),
                         [["PreToolUse", "pre", 120], ["PostCompact", "recall", 30],
                          ["UserPromptSubmit", "prompt", 900], ["Stop", "stop", 3600]])


class Plugin(unittest.TestCase):
    """The plugin an agent whose guards are one is written: its program's
    plugin shape (a default export with an id and a setup), and every word
    of the agent's its row's."""

    def setUp(self):
        self.h = load()

    def test_it_is_written_from_the_row_and_none_for_an_agent_with_a_hooks_file(self):
        text = self.h.plugin_text("open", "/opt/x/bb-agent-hook")
        self.assertIsNone(self.h.plugin_text("codex", "/opt/x/bb-agent-hook"))
        self.assertIn("export default {", text)
        self.assertRegex(text, r"\n  id: \"[a-z]+\.guards\",\n  setup: async \(api\) =>")
        self.assertNotIn("export const", text, "the 1.x form, which OpenCode 2 refuses to load")
        self.assertIn('const HOOK = "/opt/x/bb-agent-hook";', text)
        self.assertIn('const AGENT = "open";', text)
        events = json.loads(re.search(r"^const EVENTS = (.*);$", text, re.M).group(1))
        self.assertEqual(events, self.h.adapter("open")["hooks"]["events"])
        self.assertEqual(json.loads(re.search(r"^const EXPORT = (.*);$", text, re.M).group(1)),
                         self.h.adapter("open")["launch"]["resume"]["store"]["has"])
        limits = json.loads(re.search(r"^const LIMITS = (.*);$", text, re.M).group(1))
        self.assertEqual(limits, {ev: self.h.TIMEOUTS[ev] for ev in events})
        self.assertNotRegex(text, r"@[A-Z_]+@", "every word filled")
        # A refusal before a tool and of a prompt is thrown; a stop sent back
        # starts the next turn with its reason; what a hook says goes on.
        self.assertIn("if (no) throw new Error(no);", text)
        self.assertIn("api.session.synthetic(", text)

    def test_the_plugin_reads_as_a_module(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("no node here to read the module with")
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        path = os.path.join(d, "guards.mjs")
        with open(path, "w") as f:
            f.write(self.h.plugin_text("open", "/opt/x/bb-agent-hook"))
        p = subprocess.run([node, "--check", path], capture_output=True, text=True, check=False)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_a_conversation_id_of_any_agent_is_one_word_and_never_a_path(self):
        for good in ("0199aaaa-bbbb-7ccc-8ddd-eeeeffff0001", "ses_d98f3c628ffenuY9lStCUmoC5c", "a"):
            self.assertTrue(self.h.SID.fullmatch(good), good)
        for bad in ("", "-rf", "_x", "a/b", "../x", "a b", "a.b", "x" * 101, "ses_x;id"):
            self.assertFalse(self.h.SID.fullmatch(bad), bad)


class Runs(unittest.TestCase):
    def setUp(self):
        self.h = load()
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.log = os.path.join(self.d, "log")
        # A stand-in for every hook: records its argv and what it read, and
        # refuses each in the real one's own way, which is what Claude Code
        # reads: bb-rule-hook a command with "rm -rf" in it as a denial on
        # stdout, bb-gate one with "held" in it as exit 2 and its sentence,
        # bb-check-relay a stop while a check fails as a block on stdout.
        stub = os.path.join(self.d, "hook")
        with open(stub, "w") as f:
            f.write("#!/usr/bin/env python3\nimport json, os, sys\nd = json.load(sys.stdin)\n"
                    f"open({self.log!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n"
                    "me, cmd = os.path.basename(sys.argv[0]), (d.get('tool_input') or {}).get('command', '')\n"
                    "if sys.argv[1:2] == ['guard'] and 'rm -rf' in cmd:\n"
                    "    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',\n"
                    "                                             'permissionDecisionReason': 'a rule refuses rm -rf here'}}))\n"
                    "if me == 'bb-gate' and 'held' in cmd:\n"
                    "    print('this session is held', file=sys.stderr); sys.exit(2)\n"
                    "if sys.argv[1:2] == ['prompt']:\n"
                    "    print(json.dumps({'hookSpecificOutput': {'additionalContext': 'RULE TEXT'}}))\n"
                    f"if me == 'bb-check-relay' and os.path.exists({self.d!r} + '/failing') and not d.get('stop_hook_active'):\n"
                    "    print(json.dumps({'decision': 'block', 'reason': 'the tests fail: fix them'}))\n")
        os.chmod(stub, 0o755)
        # The marks a stop leaves are under the account's home.
        home = mock.patch.dict(os.environ, {"HOME": self.d})
        home.start()
        self.addCleanup(home.stop)
        # ...under each script's own name, in a directory of its own.
        hooks = os.path.join(self.d, "hooks")
        os.mkdir(hooks)
        for spec in self.h.HOOKS.values():
            for script, *_ in spec["steps"]:
                if not os.path.exists(os.path.join(hooks, script)):
                    os.symlink(stub, os.path.join(hooks, script))
        self.h.HERE = hooks

    def call(self, agent, event, payload, env=None):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, env or {"AERIE_PROJECT": "alpha", "AERIE_AGENT_WHO": "u_0123abcd"}), \
                mock.patch("sys.stdin", io.StringIO(json.dumps(payload))), \
                mock.patch("sys.stdout", out), mock.patch("sys.stderr", err):
            code = self.h.main([agent, event])
        return code, out.getvalue(), err.getvalue()

    def ran(self):
        with open(self.log) as f:
            return [l.split()[:2] for l in f.read().splitlines()]

    def test_codex_runs_the_gate_then_the_rule_guard_and_a_refusal_is_exit_2(self):
        code, out, err = self.call("codex", "pre", {"tool_name": "shell", "tool_input": {"command": ["bash", "-lc", "rm -rf /"]}})
        self.assertEqual((code, err.strip()), (2, "a rule refuses rm -rf here"))
        self.assertEqual(self.ran(), [["alpha", "u_0123abcd"], ["guard", "alpha"]])

    def test_the_gate_s_refusal_exit_2_and_its_sentence_is_passed_on_too(self):
        code, _, err = self.call("codex", "pre", {"tool_name": "shell", "tool_input": {"command": ["bash", "-lc", "held here"]}})
        self.assertEqual((code, err.strip()), (2, "this session is held"))
        self.assertEqual(self.ran(), [["alpha", "u_0123abcd"]], "the guards after it are not asked")

    def test_before_a_tool_the_guards_run_in_this_process(self):
        # Each guard was a python of its own before every tool
        # call. A refusal is passed on as before, and nothing was started.
        real = self.h.subprocess.run
        started = []
        self.h.subprocess.run = lambda *a, **k: started.append(a) or real(*a, **k)
        self.addCleanup(setattr, self.h.subprocess, "run", real)
        code, out, _ = self.call("codex", "pre", {"tool_name": "shell", "tool_input": {"command": "rm -rf /tmp/x"}})
        self.assertEqual(code, 2)
        self.assertEqual(started, [])
        self.assertEqual(self.ran(), [["alpha", "u_0123abcd"], ["guard", "alpha"]])
        # ...while a prompt's steps, which may wait a long time, keep theirs.
        self.call("codex", "prompt", {"prompt": "hello"})
        self.assertTrue(started)

    def test_a_stop_a_check_sends_back_is_refused_once_a_turn_whether_the_agent_says_so_or_not(self):
        open(os.path.join(self.d, "failing"), "w").close()
        sid = "0199aaaa-bbbb-7ccc-8ddd-eeeeffff0001"
        # OpenCode 2 names a conversation ses_ and letters: its mark is kept
        # by that id as a UUID's is.
        for agent, stop in (("codex", {"session_id": sid}), ("grok", {"sessionId": sid}), ("open", {"session_id": "ses_d98f3c628ffenuY9lStCUmoC5c"})):
            code, _, err = self.call(agent, "stop", stop)
            self.assertEqual((code, err.strip()), (2, "the tests fail: fix them"), agent)
            self.assertEqual(self.call(agent, "stop", stop)[0], 0, f"{agent}: sent back once, then let go")
            self.assertEqual(self.call(agent, "stop", stop)[0], 2, f"{agent}: the stop after that is checked afresh")
            self.call(agent, "stop", stop)
        code, _, err = self.call("codex", "stop", {})
        self.assertEqual(code, 0, "no conversation to remember it by: never looped")
        os.unlink(os.path.join(self.d, "failing"))
        self.assertEqual(self.call("codex", "stop", {"session_id": sid})[0], 0)

    def test_copilot_is_told_deny_in_its_own_words(self):
        code, out, _ = self.call("copilot", "pre", {"toolName": "bash", "toolArgs": {"command": "rm -rf build"}})
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"permissionDecision": "deny", "permissionDecisionReason": "a rule refuses rm -rf here"})

    def test_grok_is_refused_as_claude_is_exit_2_and_the_reason(self):
        code, _, err = self.call("grok", "pre", {"toolName": "run_terminal_command", "toolInput": {"command": "rm -rf build"}})
        self.assertEqual((code, err.strip()), (2, "a rule refuses rm -rf here"))

    def test_an_edit_is_noted_and_a_plain_command_passes(self):
        self.assertEqual(self.call("codex", "pre", {"tool_name": "apply_patch", "tool_input": "*** Update File: a.py\n"})[0], 0)
        self.assertEqual(self.ran()[-1][0], "alpha")
        self.assertEqual(len(self.ran()), 2)

    def test_an_edit_outside_the_sessions_tree_or_to_version_is_walled_as_claudes_are(self):
        env = {"AERIE_PROJECT": "alpha", "AERIE_AGENT_WHO": "u_0123abcd", "WORKSPACE": "/workspace",
               "AERIE_TREE": "/workspace/.worktrees/alpha/codex-u_0123abcd", "AERIE_CLAUDE_SHARE": "/workspace/.claude"}
        code, _, err = self.call("codex", "pre", {"tool_name": "apply_patch",
                                                  "tool_input": "*** Update File: /workspace/alpha/main.py\n"}, env)
        self.assertEqual(code, 2)
        self.assertIn("outside this session's tree", err)
        code, out, _ = self.call("copilot", "pre", {"toolName": "edit", "toolArgs": {"path": "VERSION"},
                                                    "cwd": env["AERIE_TREE"]}, env)
        self.assertEqual(json.loads(out)["permissionDecision"], "deny")
        self.assertEqual(self.call("codex", "pre", {"tool_name": "apply_patch",
                                                    "tool_input": "*** Update File: src/a.py\n"}, env)[0], 0)
        self.assertEqual(self.call("codex", "pre", {"tool_name": "apply_patch",
                                                    "tool_input": "*** Add File: /tmp/scratch.txt\n"}, env)[0], 0)

    def test_a_projects_other_repositories_are_its_trees_too(self):
        # A session of a project of several repositories writes in its own
        # tree of each, as Claude's walls let it, each one's VERSION held;
        # where that is a worktree the repository's folder is its owner's.
        env = {"AERIE_PROJECT": "alpha", "AERIE_AGENT_WHO": "u_0123abcd", "WORKSPACE": "/workspace",
               "AERIE_TREE": "/workspace/.worktrees/alpha/codex-u_0123abcd", "AERIE_CLAUDE_SHARE": "/workspace/.claude",
               "AERIE_WORKS": "beta", "AERIE_WORK_DIRS": "/workspace/.worktrees/beta/codex-u_0123abcd "}
        def edit(path):
            return self.call("codex", "pre", {"tool_name": "apply_patch", "tool_input": f"*** Update File: {path}\n"}, env)[0]
        self.assertEqual(edit("/workspace/.worktrees/beta/codex-u_0123abcd/main.py"), 0)
        self.assertEqual(edit("/workspace/beta/main.py"), 2, "the owner's checkout, as /workspace/alpha is")
        self.assertEqual(edit("/workspace/.worktrees/beta/codex-u_0123abcd/VERSION"), 2)
        self.assertEqual(edit("/config/rules.json"), 2)
        # The owner's own first session is given the folders themselves.
        env.update(AERIE_TREE="/workspace/alpha", AERIE_WORK_DIRS="/workspace/beta ")
        self.assertEqual(edit("/workspace/beta/main.py"), 0)
        self.assertEqual(edit("/workspace/gamma/main.py"), 2, "a space it does not hold is still walled")

    def test_a_copilot_search_runs_the_map_hook_as_claudes_grep_does(self):
        self.assertEqual(self.call("copilot", "pre", {"toolName": "grep", "toolArgs": {"pattern": "def main"}})[0], 0)
        self.assertEqual(self.ran(), [["alpha", "u_0123abcd"], ["map", "alpha"]])

    def test_a_prompt_runs_the_relay_the_rules_and_the_turn_and_passes_on_what_they_said(self):
        code, out, _ = self.call("codex", "prompt", {"prompt": "hello"})
        self.assertEqual(code, 0)
        self.assertEqual([r[0] for r in self.ran()], ["alpha", "prompt", "--turn"])
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["additionalContext"], "RULE TEXT")

    def test_outside_a_aerieos_session_nothing_runs(self):
        self.assertEqual(self.call("codex", "pre", {"tool_name": "shell", "tool_input": {"command": "rm -rf /"}}, env={"AERIE_PROJECT": ""})[0], 0)
        self.assertFalse(os.path.exists(self.log))



class OneList(unittest.TestCase):
    """Claude's settings, the other agents' hooks files and what their calls
    run all come from HOOKS, so none can hold a guard the others lack."""

    def setUp(self):
        self.h = load()
        self.settings = self.h.claude_settings("alpha", "u_x", self.h.HERE)

    def claude_runs(self, event, tool=None):
        """The commands Claude Code runs for an event and a tool, by its
        settings' own matchers (a regex on the tool name, or the event's)."""
        hooks = self.h.adapter("claude")["hooks"]
        name, matcher = hooks["events"][event], hooks.get("matchers", {}).get(event)
        out = []
        for group in self.settings.get(name, []):
            m = group.get("matcher")
            if m is not None and m != matcher and not (tool and re.fullmatch(m, tool)):
                continue
            # The gate's command carries what refuses when it cannot be run
            # (closed); what it runs is the part before that.
            out += [x["command"].split("; r=$?;")[0] for x in group["hooks"]]
        return out

    def test_the_gate_refuses_when_it_cannot_be_run_and_is_itself_otherwise(self):
        gate = self.settings["PreToolUse"][0]["hooks"][0]["command"]
        self.assertIn("bb-gate alpha u_x; r=$?;", gate)

        def run(command):
            return subprocess.run(["sh", "-c", command], input="{}", capture_output=True, text=True)
        gone = run(self.h.closed("/nonexistent/bb-gate alpha u_x"))
        self.assertEqual(gone.returncode, 2, "a gate that is not there is a refusal, not a hook passed over")
        self.assertIn("guard could not be run in this session", gone.stderr)
        barred = os.path.join(tempfile.mkdtemp(), "bb-gate")
        open(barred, "w").close()
        self.assertEqual(run(self.h.closed(barred)).returncode, 2, "nor one that may not be run")
        self.assertEqual(run(self.h.closed("true")).returncode, 0)
        held = run(self.h.closed("sh -c 'echo the controller is away >&2; exit 2'"))
        self.assertEqual((held.returncode, held.stderr.strip()), (2, "the controller is away"), "its own refusal goes through as it is")
        self.assertEqual(run(self.h.closed("sh -c 'exit 1'")).returncode, 1)
        others = [x["command"] for ev, groups in self.settings.items() for g in groups for x in g["hooks"] if "r=$?" not in x["command"]]
        self.assertTrue(others and all("exit 2" not in c for c in others), "only the gate before a tool refuses this way")

    def test_claude_runs_what_the_other_agents_run_for_every_event_and_tool(self):
        tools = [None, "Bash", "Edit", "Write", "Grep", "Read"]
        for event in self.h.HOOKS:
            for tool in tools if event == "pre" else [None]:
                call = {"tool_name": tool, "tool_input": {"file_path": "/workspace/alpha/a.py"}}
                theirs = [shlex.join(argv) for argv, _t in self.h.plan(event, call, "alpha", "u_x")]
                if tool in ("Write",):
                    # Codex's and Copilot's edits all arrive as Edit (as_claude).
                    continue
                self.assertEqual(sorted(self.claude_runs(event, tool)), sorted(theirs), f"{event} {tool}")

    def test_every_step_is_in_claudes_settings(self):
        said = json.dumps(self.settings)
        for event, spec in self.h.HOOKS.items():
            for script, args, *_ in spec["steps"]:
                argv = self.h._argv(script, args, "alpha", "u_x")
                self.assertIn(shlex.join(argv), said, event)

    def test_each_agent_hooks_file_calls_every_event_it_has(self):
        # Each agent's events are its row's to name (agent-table.json), and
        # its hooks file calls this script for every one it names.
        for agent in ("codex", "copilot", "grok", "open"):
            named = self.h.adapter(agent)["hooks"]["events"]
            got = self.h.agent_events(agent)
            self.assertEqual({ev for _n, ev, _t in got}, set(named) & set(self.h.HOOKS), agent)
            self.assertEqual({n for n, _ev, _t in got}, set(named.values()), agent)
            self.assertTrue(all(t == self.h.TIMEOUTS[ev] for _n, ev, t in got), agent)
        self.assertEqual({ev for _n, ev, _t in self.h.agent_events("codex")}, set(self.h.HOOKS))
        # Copilot has no hook after a summary, Grok none for its permission prompt alone.
        self.assertNotIn("recall", {ev for _n, ev, _t in self.h.agent_events("copilot")})
        self.assertNotIn("asking", {ev for _n, ev, _t in self.h.agent_events("grok")})

if __name__ == "__main__":
    unittest.main()


class Unfound(unittest.TestCase):
    """A turn whose conversation is not where the agent's pack says leaves a
    note beside the kept copies, which the controller reads (transcripts.
    unfound) and the Start dialog says under Resume; found, it goes."""
    def test_said_when_missing_and_gone_once_found(self):
        import tempfile
        import shutil
        h = load()
        home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home, True)
        sid = "3e6b18ef-1c31-47f8-a479-ae94d73c5ead"
        ad = {"transcripts": {"dir": ".agent/brain", "file": "{session}/t.jsonl", "session_key": "conversationId"},
              "hooks": {"payload": {"session": "conversationId"}}}
        with mock.patch.object(h, "adapter", return_value=ad), \
             mock.patch.dict(os.environ, {"AERIE_TREE": "/workspace/web", "HOME": home}):
            h.keep("gemini", {"conversationId": sid})
            note = os.path.join(home, ".claude", "projects", "-workspace-web", "gemini", "unfound.json")
            self.assertTrue(os.path.isfile(note), "a missing conversation is said")
            with open(note) as f:
                self.assertEqual(json.load(f)["expected"], f"~/.agent/brain/{sid}/t.jsonl")
            os.makedirs(os.path.join(home, ".agent", "brain", sid))
            with open(os.path.join(home, ".agent", "brain", sid, "t.jsonl"), "w") as f:
                f.write("{}\n")
            h.keep("gemini", {"conversationId": sid})
            self.assertFalse(os.path.isfile(note), "...and unsaid once it is found")
            self.assertTrue(os.path.isfile(os.path.join(os.path.dirname(note), f"{sid}.jsonl")))
