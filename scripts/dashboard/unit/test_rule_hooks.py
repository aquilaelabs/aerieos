"""A session is held to its house rules by more than reading them.

The shell reader (scripts/lib/cmdmatch.py) that decides what a Bash call
runs; a rule that refuses, and the briefing's never-do lines, through
bb-rule-hook guard; a project rule that replaces a global one; the named
rules a prompt fires remembered for the conversation and said again by
bb-rule-hook recall after a summary; and the hook endpoint a node's
session asks (hooks.py), which now carries the rules.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.join(HERE, "..")
LIB = os.path.join(DASH, "..", "lib")
sys.path.insert(0, DASH)
sys.path.insert(0, LIB)
import cmdmatch  # noqa: E402
import hooks  # noqa: E402
import rules  # noqa: E402


def write_json(p, d):
    with open(f"{p}.new", "w") as f:
        json.dump(d, f)
    os.replace(f"{p}.new", p)


class Reading(unittest.TestCase):
    PATS = ["apt install", "apt-get install", "pkill -f", "emulator -avd", "git config user.name"]

    def hit(self, line):
        m = cmdmatch.first_match(line, self.PATS)
        return m[1] if m else None

    def test_a_command_is_read_where_it_runs(self):
        for line, want in [
                ("sudo apt install jq", "apt install"),
                ("sudo -u root apt-get install -y jq && echo ok", "apt-get install"),
                ("ls | xargs echo; pkill -f node", "pkill -f"),
                ("echo $(apt install x)", "apt install"),
                ("X=1 timeout 30 apt install q", "apt install"),
                ("bash -c 'apt install jq'", "apt install"),
                ("aerie run -- apt install foo", "apt install"),
                ("$ANDROID_HOME/emulator/emulator -avd x &", "emulator -avd"),
                ("git config user.name x", "git config user.name")]:
            self.assertEqual(self.hit(line), want, line)

    def test_a_hash_inside_a_word_hides_nothing_after_it(self):
        for line, want in [
                ("[ $# -gt 0 ] && pkill -f x", "pkill -f"),
                ("echo a#b; apt install jq", "apt install"),
                ("echo ${#names[@]} && apt install jq", "apt install"),
                ("echo hi # a note\napt install jq", "apt install"),
                ("# see <<EOF\npkill -f x", "pkill -f"),
                ("cat <<EOF\nit's here\nEOF\npkill -f z", "pkill -f")]:
            self.assertEqual(self.hit(line), want, line)

    def test_a_backtick_and_a_redirection_are_read_through(self):
        for line, want in [
                ("echo `pkill -f x`", "pkill -f"),
                ("x=`apt install y`", "apt install"),
                ("2>/dev/null pkill -f x", "pkill -f"),
                ("&>/dev/null pkill -f x", "pkill -f"),
                (">out.txt 2>&1 pkill -f x", "pkill -f"),
                ("pkill 2>/dev/null -f x", "pkill -f"),
                ("ls 2>&1 | pkill -f y", "pkill -f")]:
            self.assertEqual(self.hit(line), want, line)
        self.assertEqual(cmdmatch.commands("grep -r foo 2>/dev/null >> out"), [["grep", "-r", "foo"]])
        self.assertEqual(cmdmatch.commands("echo 2 > f"), [["echo", "2"]], "a number that is an argument stays one")
        # A pattern that names a redirection still fits the command as typed.
        self.assertIsNotNone(cmdmatch.first_match("echo x > /etc/hosts", ["echo * > /etc/*"]))
        self.assertIsNone(cmdmatch.first_match("echo x > notes", ["echo * > /etc/*"]))

    def test_words_that_are_data_are_not_commands(self):
        for line in ['grep "apt install" notes.md', "pkill -x node", "apt list --installed",
                     'git commit -m "pkill -f is bad"', "cat <<EOF > f\napt install jq\nEOF\nls",
                     "ls # pkill -f x", 'echo "unbalanced', "echo '`pkill -f x`'",
                     "# pkill -f x", "ls;# apt install jq", "echo \\# pkill -f x > f"]:
            self.assertIsNone(self.hit(line), line)


class MapFirst(unittest.TestCase):
    def test_a_definition_or_a_call_is_a_lookup_and_text_is_not(self):
        import rulehook
        for pat, want in [("def claudeRestart", ["claudeRestart"]), ("^def _clean\\b", ["_clean"]),
                          ("function startClaude", ["startClaude"]), ("claudeLiveOn\\(", ["claudeLiveOn"]),
                          ("class Foo|def bar_baz", ["Foo", "bar_baz"]),
                          ("TODO", []), ("apt install", []), ("resumePick", []),
                          # A definition word inside English is text.
                          ("does not let run", []), ("the type field", []), ("a class name", []),
                          ("export function toastWhy", ["toastWhy"]), ("  async def worker", ["worker"])]:
            self.assertEqual(rulehook.symbols(pat), want, pat)

    def test_the_searches_a_shell_line_runs(self):
        import rulehook
        self.assertEqual(rulehook.search_patterns(
            'grep -rn "function startClaude" scripts | head; rg -e "def _clean" .; git grep -n "x(" ; ls'),
            ["function startClaude", "def _clean", "x("])


class Store(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = self.tmp.name
        rules.configure(write_json=write_json, state=self.state)
        # The agents' table the hooks read: no agent ships, and a table
        # another module left in the environment is not this test's.
        self.env = {**os.environ, "DASHBOARD_STATE": self.state, "AERIE_ROLE": "", "AERIE_AGENTS_JSON": "",
                    "AERIE_TEST_AGENT_PACKS": os.path.normpath(os.path.join(HERE, "..", "..", "..", "test", "agent-packs")),
                    "XDG_CACHE_HOME": os.path.join(self.state, "cache"), "AERIE_ACCOUNT_UID": "u_t"}

    def tearDown(self):
        self.tmp.cleanup()

    def hook(self, *argv, stdin):
        r = subprocess.run([sys.executable, os.path.join(DASH, argv[0]), *argv[1:]],
                           input=json.dumps(stdin), capture_output=True, text=True, env=self.env, timeout=30)
        return r.stdout

    def test_pgrep_f_is_refused_where_its_answer_is_acted_on(self):
        """Pgrep -f from a tool call matches the call's own shell: a wait
        loop on it never ends and a kill fed by it, through a substitution,
        backticks or a pipe, ends the call, so those are refused however the
        shell puts them; a pgrep -f that only lists is let run, as is pgrep
        by name."""
        import rules
        pats = next(r for r in rules.ALWAYS if r["name"] == "pkill-by-pid")["refuse"]
        for line in ("kill $(pgrep -f x.js)", "kill -9 `pgrep -f x`", "x=$(pgrep -f y); kill $x",
                     "pgrep -f x | xargs kill", "pgrep -af x | grep -v y | xargs kill -9",
                     "until ! pgrep -f x; do sleep 2; done",
                     # `);` run together after a substitution hid it.
                     "for i in $(seq 1 9); do pgrep -f x >/dev/null || break; done",
                     "while pgrep -f x >/dev/null; do sleep 1; done", "pkill -9 -f x"):
            self.assertIsNotNone(cmdmatch.first_match(line, pats), line)
        for line in ("pgrep -f ff/grant.js", "pgrep -af x", "pgrep -af x | head -3", "echo \"$(date)\"; pgrep -f x",
                     "pgrep -x firefox", "pgrep firefox", "aerie proc stop ff/grant.js", "echo until done",
                     "for i in 1 2; do echo $i; done", "kill $(cat x.pid)"):
            self.assertIsNone(cmdmatch.first_match(line, pats), line)
        self.assertIn("aerie proc", next(r for r in rules.ALWAYS if r["name"] == "pkill-by-pid")["text"])

    def test_a_session_reaches_a_remote_through_bb_git_alone(self):
        """Git's own push, fetch, pull, ls-remote and
        remote update are refused however written, a token in the URL or
        not, so the controller's credential, git policy and scan cannot be
        gone round; local git and aerie git are let be."""
        import rules
        g = next(r for r in rules.ALWAYS if r["name"] == "git-through-bb")
        for line in ("git push", "git push https://x:tok@github.com/o/r.git main", "git -C /w/x push",
                     "git -c credential.helper= push origin", "sudo git fetch", "bash -c 'git pull'",
                     "git --git-dir=/x/.git fetch", "git remote update", "git ls-remote origin"):
            self.assertIsNotNone(cmdmatch.first_match(line, g["refuse"]), line)
        for line in ("aerie git push", "git commit -m 'push it'", "git log --grep push", "git status",
                     "git remote -v", "git worktree add ../x", "git clone https://x", "echo git push"):
            self.assertIsNone(cmdmatch.first_match(line, g["refuse"]), line)
        self.assertIn("aerie git push", g["text"])

    def test_the_shipped_install_rule_refuses_and_says_why(self):
        out = self.hook("bb-rule-hook", "guard", "alpha", "u_t",
                        stdin={"tool_name": "Bash", "tool_input": {"command": "sudo apt-get install -y jq"}})
        said = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(said["permissionDecision"], "deny")
        self.assertIn("ask-do-not-install", said["permissionDecisionReason"])
        self.assertIn("ask for it with `aerie tool install NAME", said["permissionDecisionReason"])
        self.assertIn("is the operator's to install, from the Library", said["permissionDecisionReason"])
        self.assertEqual(self.hook("bb-rule-hook", "guard", "alpha", "u_t",
                                   stdin={"tool_name": "Bash", "tool_input": {"command": "ls -la"}}), "")

    def test_a_recording_is_met_with_the_reel(self):
        """A phone's screen recording was taken apart
        with ffmpeg by hand though aerie capture reel reads one. A video in the
        person's message, or ffmpeg reached for on one, has the reel said
        beside it; anything else has nothing."""
        said = json.loads(self.hook("bb-rule-hook", "prompt", "alpha", "u_t",
                                    stdin={"prompt": 'this is slow @"/home/u/uploads/b72-screen-1.mp4"'}))
        ctx = said["hookSpecificOutput"]
        self.assertEqual(ctx["hookEventName"], "UserPromptSubmit")
        self.assertIn("aerie capture reel --video FILE", ctx["additionalContext"])
        self.assertIn("/home/u/uploads/b72-screen-1.mp4", ctx["additionalContext"])
        self.assertIn("--dry", ctx["additionalContext"])
        self.assertEqual(self.hook("bb-rule-hook", "prompt", "alpha", "u_t", stdin={"prompt": "why is it slow"}), "")
        out = json.loads(self.hook("bb-rule-hook", "guard", "alpha", "u_t",
                                   stdin={"tool_name": "Bash", "tool_input": {"command": "ffmpeg -i /tmp/a.mov -vf fps=1 f%d.png"}}))
        self.assertIn("aerie capture reel --video FILE", out["hookSpecificOutput"]["additionalContext"])
        self.assertNotIn("permissionDecision", out["hookSpecificOutput"])
        self.assertEqual(self.hook("bb-rule-hook", "guard", "alpha", "u_t",
                                   stdin={"tool_name": "Bash", "tool_input": {"command": "cp a.mp4 b.mp4"}}), "")

    def test_a_dry_run_is_an_exception_and_a_scratch_identity_is_let_be(self):
        self.assertIsNone(rules.refusing("alpha", "apt-get install -s nvidia-driver-595"))
        self.assertIsNotNone(rules.refusing("alpha", "apt-get install -y nvidia-driver-595"))
        self.assertIsNone(rules.refusing("alpha", "git config user.email t@t"))
        self.assertIsNotNone(rules.refusing("alpha", "git config --global user.email me@x"))

    def test_a_test_run_is_refused_only_in_the_foreground(self):
        for line in ("aerie tests run", "bash scripts/aerie tests preflight --base HEAD",
                     "cd /workspace/aerieos && timeout 900 bash scripts/aerie dashboard test cards 2>&1 | tail",
                     "bash scripts/dashboard/test/run.sh cards",
                     "bash scripts/aerie tests probe /tmp/x.mjs", "aerie devapp rebuild --instance web-dev",
                     "aerie build", "cd app && aerie build -- ./gradlew assembleDebug"):
            g = rules.refusing("alpha", line)
            self.assertEqual(g and g[0]["name"], "tests-in-the-background", line)
            self.assertIsNone(rules.refusing("alpha", line, background=True), line)
        for line in ("aerie tests unit", "aerie tests log", "./run.sh", "bash run.sh", "aerie dashboard trace 30",
                     "aerie tests preflight --dry", "aerie tests preflight --files a.py --dry 2>&1 | tail",
                     "sed -n 1,5p scripts/dashboard/test/run.sh",         # reading the runner is not running it
                     "grep -n slow scripts/dashboard/test/run.sh | head",
                     # A verb's usage runs nothing.
                     "aerie dashboard test --help", "aerie tests probe -h", "aerie build --help 2>&1 | head"):
            self.assertIsNone(rules.refusing("alpha", line), line)     # --dry is the plan alone

    def test_a_wait_on_a_runs_log_is_refused_only_in_the_foreground(self):
        for line in ("timeout 590 bash -c 'until grep -q \"exited\" /tmp/t/tasks/b1.output; do sleep 10; done'",
                     "until grep -q exited /tmp/x.output 2>/dev/null; do sleep 5; done; tail -3 /tmp/x.output"):
            g = rules.refusing("alpha", line)
            self.assertEqual(g and g[0]["name"], "notified-not-waited", line)
            self.assertIsNone(rules.refusing("alpha", line, background=True), line)
        for line in ("grep -n FAIL gate.log", "grep -c passed run.log", "tail -8 /tmp/t/tasks/b1.output",
                     # A search for the word is a search.
                     "grep -n '\\[exited\\]' -r scripts/dashboard/*.js", "grep -n exited scripts/dashboard/rules.py"):
            self.assertIsNone(rules.refusing("alpha", line), line)
        for line in ("while ! grep -q exited f.output; do sleep 5; done", "for i in 1 2 3; do grep -q exited f && break; sleep 5; done"):
            self.assertEqual((rules.refusing("alpha", line) or [{}])[0].get("name"), "notified-not-waited", line)

    def test_what_claude_is_told_is_context_alone(self):
        rules.add("alpha", "agent-compat", "Add, do not change.", by="you", words="agent")
        out = json.loads(self.hook("bb-prompt-relay", "alpha", "u_t",
                                   stdin={"prompt": "the agent", "session_id": "c"}))
        self.assertIn("Add, do not change.", out["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(set(out), {"hookSpecificOutput"})
        self.assertEqual(self.hook("bb-rule-hook", "guard", "alpha", "u_t",
                                   stdin={"tool_name": "Bash", "tool_input": {"command": "aerie tests run",
                                                                              "run_in_background": True}}), "")

    def test_a_rule_keeps_its_why_and_never_sends_it(self):
        r = rules.add("alpha", "tidy", "Run aerie tidy after a task.", by="you",
                      why="A session left an emulator running for a day once.")
        self.assertEqual(r["rule"]["why"], "A session left an emulator running for a day once.")
        self.assertIn("Run aerie tidy after a task.", rules.block("alpha"))
        self.assertNotIn("emulator running for a day", rules.block("alpha"))
        self.assertNotIn("emulator running for a day", rules.said(rules.by_names("alpha", ["tidy"])))
        # An edit stores a new why, and one that says nothing about it keeps the old.
        r = rules.edit("alpha", "tidy", text="Run aerie tidy when a task is done.", by="you",
                       why="The emulator ran for a day.")
        self.assertEqual(r["rule"]["why"], "The emulator ran for a day.")
        r = rules.edit("alpha", "tidy", text="Run aerie tidy when a batch is done.", by="you")
        self.assertEqual(r["rule"]["why"], "The emulator ran for a day.")

    def test_turned_off_it_refuses_nothing_and_the_briefing_lines_still_do(self):
        rules.set_project_off("alpha", ["ask-do-not-install"])
        self.assertIsNone(rules.refusing("alpha", "apt install jq"))
        self.assertEqual(rules.refusing("alpha", "pkill -f node")[0]["name"], "pkill-by-pid")

    def test_an_operator_rule_refuses_what_it_names(self):
        rules.add("alpha", "builds", "Build with aerie build.", by="you", refuse="./gradlew assemble, make")
        g, cmd = rules.refusing("alpha", "cd app && ./gradlew assemble --info")
        self.assertEqual((g["name"], cmd), ("builds", "./gradlew assemble --info"))
        self.assertIsNone(rules.refusing("alpha", "./gradlew test"))
        self.assertIn("a command it names is refused", rules.block("alpha"))

    def test_a_project_rule_replaces_the_global_one_it_names(self):
        self.assertIn("side-quests", [r["name"] for r in rules.effective("alpha")])
        r = rules.add("alpha", "bugs-met", "File it and fix it.", by="you", replaces="side-quests")
        self.assertTrue(r.get("ok"), r)
        names = [r["name"] for r in rules.effective("alpha")]
        self.assertNotIn("side-quests", names)
        self.assertIn("side-quests", [r["name"] for r in rules.effective("beta")])
        self.assertIn("in place of the global rule side-quests", rules.block("alpha"))
        self.assertIn("no global rule", rules.add("alpha", "x", "y", by="you", replaces="nope")["error"])

    def test_a_fired_rule_is_said_and_said_again_after_a_summary(self):
        rules.add("alpha", "agent-compat", "Add, do not change.", by="you", words="agent")
        out = self.hook("bb-prompt-relay", "alpha", "u_t",
                        stdin={"prompt": "look at the agent", "session_id": "conv-1"})
        self.assertIn("Add, do not change.", out)
        again = json.loads(self.hook("bb-rule-hook", "recall", "alpha", "u_t",
                                     stdin={"source": "compact", "session_id": "conv-1"}))
        ctx = again["hookSpecificOutput"]["additionalContext"]
        self.assertIn("summarized", ctx)
        self.assertIn("Add, do not change.", ctx)
        self.assertEqual(self.hook("bb-rule-hook", "recall", "alpha", "u_t",
                                   stdin={"source": "compact", "session_id": "conv-2"}), "")

    def test_two_repositories_rules_of_one_name_are_each_said_and_said_again(self):
        # Two repositories of a space each with a rule called lint: the one
        # told was taken for both.
        rules.add("alpha", "lint", "Alpha is linted.", by="you", paths="scripts")
        rules.add("beta", "lint", "Beta is linted its own way.", by="you", paths="scripts")
        ws = os.path.join(self.state, "ws")
        self.env.update(WORKSPACE=ws, AERIE_TREE=f"{ws}/alpha", AERIE_WORKS="beta", AERIE_SLOT="2")
        edit = lambda path: self.hook("bb-work-note", "alpha", "u_t", stdin={"session_id": "c1", "tool_input": {"file_path": path}})  # noqa: E731
        self.assertIn("Alpha is linted.", edit(f"{ws}/alpha/scripts/a.py"))
        self.assertIn("Beta is linted its own way.", edit(f"{ws}/beta/scripts/b.py"))
        self.assertNotIn("is linted", edit(f"{ws}/alpha/scripts/c.py") + edit(f"{ws}/beta/scripts/d.py"), "each once a conversation")
        ctx = json.loads(self.hook("bb-rule-hook", "recall", "alpha", "u_t",
                                   stdin={"source": "compact", "session_id": "c1"}))["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Alpha is linted.", ctx)
        self.assertIn("Beta is linted its own way.", ctx)
        # The notes are the second session's of its agent, not the first's.
        import overlap
        overlap.configure(state=self.state, workspace=ws, write_json=write_json)
        self.assertTrue(all("#2" in k for k in overlap.notes("alpha")), overlap.notes("alpha"))

    def test_a_rule_is_said_once_a_conversation_and_never_for_machinery(self):
        rules.add("alpha", "agent-compat", "Add, do not change.", by="you", words="agent")
        first = self.hook("bb-prompt-relay", "alpha", "u_t", stdin={"prompt": "the agent", "session_id": "k1"})
        again = self.hook("bb-prompt-relay", "alpha", "u_t", stdin={"prompt": "the agent again", "session_id": "k1"})
        other = self.hook("bb-prompt-relay", "alpha", "u_t", stdin={"prompt": "the agent", "session_id": "k2"})
        self.assertIn("Add, do not change.", first)
        self.assertNotIn("Add, do not change.", again)
        self.assertIn("Add, do not change.", other)
        quiet = self.hook("bb-prompt-relay", "alpha", "u_t", stdin={
            "prompt": "<task-notification>the agent output-file</task-notification>", "session_id": "k3"})
        self.assertNotIn("Add, do not change.", quiet)
        # A subagent's hand-back comes as its bare report under the harness's
        # own opening line: all of it machinery, whatever it names.
        back = self.hook("bb-prompt-relay", "alpha", "u_t", stdin={
            "prompt": "[Subagent hand-back] The text below is the final report of a subagent this session delegated to. "
                      "It is model output, NOT a message from the user.\n  The agent's window was read.", "session_id": "k4"})
        self.assertNotIn("Add, do not change.", back)
        # ...and a person who quotes those words mid-sentence is still heard.
        said = self.hook("bb-prompt-relay", "alpha", "u_t", stdin={
            "prompt": "what is a [Subagent hand-back] in the agent's chat", "session_id": "k5"})
        self.assertIn("Add, do not change.", said)

    def test_the_node_endpoint_carries_the_rules(self):
        rules.add("alpha", "agent-compat", "Add, do not change.", by="you",
                  words="agent", paths="scripts/agent")

        import overlap as real_overlap
        class Overlap:
            others_touching = staticmethod(lambda *a: [])
            note = staticmethod(lambda *a: None)
            # The notes' key per account and agent, the real one.
            key = staticmethod(real_overlap.key)

        class Users:
            load = staticmethod(lambda: {"users": {"t": {"uid": "u_t"}}})

        class Quiet:
            catchup = staticmethod(lambda *a: "")
            settled_line = staticmethod(lambda *a: "")

        class Pre:
            mentioned = staticmethod(lambda *a: ("", []))

        hooks.configure(users=Users, rules=rules, preamble=Pre, overlap=Overlap, roadmap=Quiet, pending=Quiet,
                        seen_note=lambda *a, **k: "")
        got, _ = hooks.verb("note", {"path": "scripts/agent/x.py"}, {}, "u_t", "alpha")
        self.assertIn("Add, do not change.", got["rules"])
        self.assertEqual(got["names"], ["agent-compat"])
        got, _ = hooks.verb("seen", {"prompt": "the agent again"}, {}, "u_t", "alpha")
        self.assertEqual(got["names"], ["agent-compat"])
        got, _ = hooks.verb("seen", {"prompt": "the agent again", "told": ["agent-compat"]}, {}, "u_t", "alpha")
        self.assertEqual(got["names"], [])
        got, _ = hooks.verb("guards", {}, {}, "u_t", "alpha")
        self.assertIn("pkill-by-pid", [g["name"] for g in got["guards"]])
        got, _ = hooks.verb("recall", {"names": ["agent-compat"]}, {}, "u_t", "alpha")
        self.assertIn("summarized", got["rules"])
        # Another repository of the space is asked by its name; one outside it is not taken.
        rules.add("beta", "agent-compat", "Beta's own words.", by="you", words="agent")
        from unittest import mock
        with mock.patch.object(hooks, "_same_space", lambda p, r: r == "beta"):
            self.assertIn("Beta's own words.", hooks.verb("recall", {"names": ["agent-compat"], "repo": "beta"}, {}, "u_t", "alpha")[0]["rules"])
            self.assertIn("Add, do not change.", hooks.verb("recall", {"names": ["agent-compat"], "repo": "gamma"}, {}, "u_t", "alpha")[0]["rules"])


class OneSayingEach(unittest.TestCase):
    """The shipped rules say a thing once between them: the rule on a bug a
    task caused is side-quests' alone, where file-what-you-find repeated its
    sentence in every space's block; and the rule on installing names the
    verb the briefing sends a session to."""

    def text(self, name):
        return next(r["text"] for r in rules.BUILTIN if r["name"] == name)

    def test_a_bug_the_task_caused_is_said_by_one_rule(self):
        self.assertIn("A bug your own task caused is fixed as part of the work", self.text("side-quests"))
        self.assertNotIn("your own task", self.text("file-what-you-find"))
        self.assertIn("`aerie bug add`", self.text("file-what-you-find"))

    def test_installing_is_asked_for_with_the_verb(self):
        said = self.text("ask-do-not-install")
        self.assertIn("aerie tool install NAME --why", said)
        self.assertNotIn("installing is the operator's, from the Library", said)


if __name__ == "__main__":
    unittest.main()
