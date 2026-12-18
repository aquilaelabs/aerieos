"""agents.py: the coding agents as rows, each made from its pack's manifest
(the tests' packs, test/agent-packs: none comes with AerieOS). Every name and argument reads as it did when the rows were
a table; the page is sent the rows and keeps none, and the node agent's
prefixes are held to them here."""
import glob
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import agents  # noqa: E402
import idle  # noqa: E402
import names  # noqa: E402
import projsessions  # noqa: E402
import toolpacks  # noqa: E402
sys.path.insert(0, HERE)
import agentpkg  # noqa: E402
import rowsfile  # noqa: E402

node = agentpkg.load("aerieos_agent")


class Table(unittest.TestCase):
    def test_five_agents_with_claude_first_and_every_one_live(self):
        self.assertEqual([a.id for a in agents.rows()], ["claude", "codex", "copilot", "grok", "open"])
        self.assertEqual([a.id for a in agents.live()], ["claude", "codex", "copilot", "grok", "open"])
        self.assertEqual((agents.get("open").provider, agents.get("open").hooks["shape"]), ("", "plugin"))
        self.assertIs(agents.default(), agents.get("claude"))

    def test_every_row_is_well_formed(self):
        ids = set()
        for a in agents.rows():
            self.assertRegex(a.id, r"^[a-z]+$")
            self.assertNotIn(a.id, ids)
            ids.add(a.id)
            self.assertEqual(a.row["id"], a.id)
            self.assertTrue(a.hooks.get("events") and a.launch, a.id)
            self.assertTrue(a.name and a.product and a.command)
            # No session prefix is another's prefix, so no name reads as two.
            for b in agents.rows():
                if b is not a:
                    self.assertFalse(b.session.startswith(a.session))
            # One that says how its sign-in goes names whose account it is.
            self.assertEqual(a.signs_in, bool(a.provider))

    def test_claude_is_named_as_it_always_was(self):
        c = agents.get("claude")
        self.assertEqual((c.arg, c.session, c.command), ("claude:", "claude-", "claude"))
        # Every agent signs in and out by the one pair of jobs.
        self.assertEqual((agents.LOGIN_JOB, agents.LOGOUT_JOB), ("agent-login", "agent-logout"))
        self.assertEqual(c.transcripts, ".claude/projects")


class Names(unittest.TestCase):
    def test_a_session_name_reads_back_its_agent_and_project(self):
        a, stem = agents.of_session("claude-alpha")
        self.assertEqual((a.id, stem), ("claude", "alpha"))
        self.assertEqual(agents.of_session("shell-alpha"), (None, ""))
        self.assertEqual(agents.of_session("claude-"), (None, ""))
        self.assertEqual(agents.of_session(""), (None, ""))

    def test_the_open_agent_s_names_are_read_as_its(self):
        # Any model: its sessions and its arguments are its.
        self.assertEqual(agents.of_session("open-alpha"), (agents.get("open"), "alpha"))
        self.assertEqual(agents.of_arg("open:alpha"), (agents.get("open"), "alpha"))
        self.assertTrue(idle.is_claude("open-alpha"))

    def test_a_second_slot_is_its_project_s_in_its_own_name(self):
        self.assertEqual(agents.session_name("claude", "ep.silon", 2), "claude-ep_silon~2")
        self.assertEqual(agents.session_name("codex", "alpha", 1), "codex-alpha")
        self.assertEqual(agents.session_name("codex", "alpha", 12), "codex-alpha")
        a, stem = agents.of_session("claude-alpha~2")
        self.assertEqual((a.id, stem, agents.slot_of("claude-alpha~2")), ("claude", "alpha", 2))
        self.assertEqual((agents.of_session("claude-al~1")[1], agents.slot_of("claude-alpha")), ("al~1", 1))
        self.assertEqual(agents.of_session("claude-~2"), (None, ""))
        self.assertEqual([agents.slot_of_arg(x) for x in ("claude:alpha:s:3:b:x", "codex:alpha:r:abc", "claude:alpha:s:12")], [3, 1, 1])
        every = names.agent_sessions("alpha")
        self.assertEqual((every[0], "claude-alpha~9" in every, "grok-alpha~2" in every, len(every)),
                         ("claude-alpha", True, True, agents.MAX_SLOTS * len(agents.live())))

    def test_two_slots_of_one_agent_are_two_sessions_to_the_notes(self):
        import overlap
        self.assertEqual((overlap.key("u_1", "claude"), overlap.key("u_1", "claude", 2), overlap.key("u_1", "codex", 3)),
                         ("u_1", "u_1#2", "u_1/codex#3"))
        self.assertEqual(overlap.said("u_1#2", {"u_1": "sam"}), "sam (Claude Code 2)")
        self.assertEqual(overlap.said("u_1/codex", {"u_1": "sam"}), "sam (Codex CLI)")

    def test_codex_and_copilot_sessions_are_read_as_theirs(self):
        a, stem = agents.of_session("codex-alpha")
        self.assertEqual((a.id, stem), ("codex", "alpha"))
        self.assertEqual(agents.of_arg("copilot:alpha")[0].id, "copilot")
        self.assertTrue(idle.is_claude("u_0123abcd~copilot-alpha"))

    def test_an_argument_reads_back_its_agent_and_project(self):
        a, rest = agents.of_arg("claude:alpha:r:abc-123:n:n1")
        self.assertEqual((a.id, rest), ("claude", "alpha:r:abc-123:n:n1"))
        self.assertEqual(agents.project_of_arg("claude:alpha:r:abc"), "alpha")
        self.assertEqual(agents.project_of_arg("shell:alpha"), "")

    def test_the_session_name_is_what_tmux_calls_it(self):
        self.assertEqual(agents.session_name("claude", "ex.ample:x"), "claude-ex_ample_x")
        self.assertEqual(names.claude_session("ex.ample"), "claude-ex_ample")
        self.assertEqual(names.agent_session("claude", "a"), "claude-a")

    def test_the_idle_rule_reads_an_account_s_agent_session(self):
        self.assertTrue(idle.is_claude("claude-alpha"))
        self.assertTrue(idle.is_claude("u_0123abcd~claude-alpha"))
        self.assertFalse(idle.is_claude("u_0123abcd~shell-alpha"))
        self.assertFalse(idle.is_claude("shell-claude-alpha"))


class Asker(unittest.TestCase):
    """The dials hold for every agent's session alike; which agent asked is
    named on the record beside `by`, for display."""

    def test_a_session_s_record_names_its_agent(self):
        with unittest.mock.patch.dict(os.environ, {"AERIE_AGENT": "codex"}):
            self.assertEqual(agents.asker("claude"), {"agent": "codex"})
            self.assertEqual(agents.asker("you"), {})

    def test_no_agent_or_an_unknown_one_adds_nothing(self):
        with unittest.mock.patch.dict(os.environ, {"AERIE_AGENT": "nonsense"}):
            self.assertEqual(agents.asker("claude"), {})
        env = {k: v for k, v in os.environ.items() if k != "AERIE_AGENT"}
        with unittest.mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(agents.asker("claude"), {})

    def test_a_held_change_names_the_agent_that_asked(self):
        import pending
        import tempfile
        import statefile
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d, True)
        pending.configure(write_json=statefile.write_json, state=d)
        with unittest.mock.patch.dict(os.environ, {"AERIE_AGENT": "copilot"}):
            r = pending.hold("alpha", "roadmap", "add", {}, "an item", number=3)
        self.assertEqual((r["held"]["by"], r["held"]["agent"]), ("claude", "copilot"))
        self.assertIn("Agents may: Add to roadmap", pending.refusal("roadmap"))


class Transcripts(unittest.TestCase):
    """aerie transcripts: the asking account's own
    conversations on the project, each marked with its agent, and never
    another account's."""

    def test_an_account_lists_its_own_marked_with_the_agent(self):
        import tempfile
        import transcripts
        root = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, root, True)
        ws = os.path.join(root, "ws")
        homes = {u: os.path.join(root, "share", u, "projects") for u in ("u_0000aaaa", "u_0000bbbb")}
        transcripts.configure(workspace=ws, root_for=lambda uid: homes[uid])
        for uid, sid in (("u_0000aaaa", "mine-1"), ("u_0000bbbb", "theirs-1")):
            d = os.path.join(homes[uid], (ws + "/alpha").replace("/", "-"))
            os.makedirs(d)
            with open(os.path.join(d, sid + ".jsonl"), "w") as f:
                f.write('{"type":"user","message":{"content":"hello"}}\n')
        rows = transcripts.mine("u_0000aaaa", ["alpha"])
        self.assertEqual([(r["id"], r["agent"]) for r in rows], [("mine-1", "claude")])
        self.assertIsNone(transcripts.raw("u_0000aaaa", "alpha", "theirs-1"))


class Briefing(unittest.TestCase):
    """One briefing for every agent, named where it matters."""

    def test_another_agent_is_told_what_it_is_ahead_of_the_block(self):
        import preamble
        self.assertEqual(preamble.for_agent("claude", "BODY"), "BODY")
        self.assertEqual(preamble.for_agent("", "BODY"), "BODY")
        got = preamble.for_agent("copilot", "BODY")
        self.assertTrue(got.startswith("This session runs Copilot CLI, AerieOS's Copilot agent."))
        self.assertTrue(got.endswith("\n\nBODY"))
        self.assertEqual(preamble.for_agent("codex", ""), "")


class State(unittest.TestCase):
    """Another agent's session says working, waiting and asking
    through its hooks, and its turn is its own beside a Claude one's."""

    def test_a_turn_marks_it_working_and_its_end_waiting_under_its_own_name(self):
        import hooks
        keep = {k: getattr(hooks, k) for k in ("users", "agent_state", "turn_scope", "asking_set", "asking_clear")}
        self.addCleanup(lambda: hooks.configure(**keep))
        said, scoped, asked = [], [], []
        users_stub = type("U", (), {"load": staticmethod(lambda: {"users": {}})})
        hooks.configure(users=users_stub, agent_state=lambda *a: said.append(a),
                        turn_scope=lambda p, u, a="claude", n=1: scoped.append((a, n)) or None,
                        asking_set=lambda *a: asked.append(a), asking_clear=lambda *a: asked.append(("clear",) + a))
        self.assertEqual(hooks.verb("turn", {"agent": "codex"}, {}, "u_0123abcd", "alpha"), ({"ok": True, "go": True}, 200))
        hooks.verb("turn-done", {"agent": "codex"}, {}, "u_0123abcd", "alpha")
        hooks.verb("asking", {"agent": "copilot", "text": "may I?"}, {}, "u_0123abcd", "alpha")
        hooks.verb("turn", {}, {}, "u_0123abcd", "alpha")
        # A second slot says which it is; a slot out of range is the first.
        hooks.verb("turn", {"agent": "codex", "slot": "2"}, {}, "u_0123abcd", "alpha")
        hooks.verb("turn", {"agent": "codex", "slot": "12"}, {}, "u_0123abcd", "alpha")
        self.assertEqual(said, [("alpha", "u_0123abcd", "codex", "working", 1), ("alpha", "u_0123abcd", "codex", "waiting", 1),
                                ("alpha", "u_0123abcd", "codex", "working", 2), ("alpha", "u_0123abcd", "codex", "working", 1)])
        self.assertEqual(scoped, [("codex", 1), ("codex", 1), ("claude", 1), ("codex", 2), ("codex", 1)])
        self.assertIn(("clear", "alpha", "u_0123abcd", "codex", 1), asked)
        self.assertIn(("alpha", "u_0123abcd", "may I?", "copilot", 1), asked)


class ByPath(unittest.TestCase):
    """bb loads the notebook's modules by path (lib/dash.py), with nothing of
    the dashboard on sys.path: each that reads the agent table finds it."""

    def test_every_module_bb_loads_by_path_loads(self):
        import subprocess
        lib = os.path.join(HERE, "..", "..", "lib")
        for m in ("prefs", "pending", "rules", "testreg", "bugs", "roadmap", "memory", "nodes"):
            code = f"import sys; sys.path.insert(0, {lib!r}); import dash; dash.load({m!r}, {os.path.join(HERE, '..')!r})"
            p = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, cwd="/")
            self.assertEqual(p.returncode, 0, (m, p.stderr[-300:]))


class OtherTranscripts(unittest.TestCase):
    """Codex's and Copilot's logs, kept by their Stop hook in
    an <agent>/ folder of the tree's transcripts folder, listed, read and
    shown as Claude's are, each marked with its agent."""

    CODEX = [
        {"timestamp": "2026-10-22T10:00:00Z", "type": "session_meta", "payload": {"cwd": "/w"}},
        {"timestamp": "2026-10-22T10:00:01Z", "type": "response_item",
         "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "<environment_context>x</environment_context>"}]}},
        {"timestamp": "2026-10-22T10:00:02Z", "type": "response_item",
         "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Make the page blue"}]}},
        {"timestamp": "2026-10-22T10:00:03Z", "type": "response_item",
         "payload": {"type": "function_call", "name": "shell", "call_id": "c1",
                     "arguments": json.dumps({"command": ["bash", "-lc", "aerie roadmap"]})}},
        {"timestamp": "2026-10-22T10:00:04Z", "type": "response_item",
         "payload": {"type": "function_call_output", "call_id": "c1", "output": {"output": "R1 the page"}}},
        {"timestamp": "2026-10-22T10:00:05Z", "type": "response_item",
         "payload": {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Done."}]}},
    ]
    COPILOT = [
        {"type": "user.message", "data": {"content": "Fix the build"}, "timestamp": "2026-10-22T11:00:00Z"},
        {"type": "tool.execution_start", "data": {"toolName": "bash", "toolCallId": "t1", "arguments": {"command": "make"}}},
        {"type": "tool.execution_complete", "data": {"toolCallId": "t1", "result": {"content": "ok"}}},
        {"type": "assistant.message", "data": {"content": "Built."}},
    ]

    # Grok Build's updates.jsonl: ACP session updates, a message streamed in
    # chunks, a tool call and its update by toolCallId.
    GROK = [
        {"sessionUpdate": "user_message_chunk", "content": {"type": "text", "text": "Fix "}},
        {"sessionUpdate": "user_message_chunk", "content": {"type": "text", "text": "the build"}},
        {"sessionUpdate": "tool_call", "toolCallId": "g1", "title": "run_terminal_command", "rawInput": {"command": "make"}},
        {"sessionUpdate": "tool_call_update", "toolCallId": "g1", "status": "completed",
         "content": [{"type": "content", "content": {"type": "text", "text": "ok"}}]},
        {"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "Built."}}},
    ]

    def setUp(self):
        import tempfile
        import transcripts
        self.t = transcripts
        self.root = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.root, True)
        self.ws = os.path.join(self.root, "ws")
        self.home = os.path.join(self.root, "share", "u_0000aaaa", "projects")
        transcripts.configure(workspace=self.ws, root_for=lambda uid: self.home)

    def put(self, tree, agent, sid, records):
        d = os.path.join(self.home, re.sub(r"[^A-Za-z0-9]", "-", tree), agent)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, sid + ".jsonl"), "w") as f:
            f.write("\n".join(json.dumps(r) for r in records) + "\n")

    def test_codex_and_copilot_conversations_are_listed_with_their_agent(self):
        self.put(f"{self.ws}/.worktrees/alpha/u_0000aaaa-codex", "codex", "0199aaaa-bbbb-cccc-dddd-eeeeffff0000", self.CODEX)
        self.put(f"{self.ws}/.worktrees/alpha/u_0000aaaa-copilot", "copilot", "cop-1", self.COPILOT)
        rows = {r["id"]: (r["agent"], r["first"]) for r in self.t.mine("u_0000aaaa", ["alpha"])}
        self.assertEqual(rows, {"0199aaaa-bbbb-cccc-dddd-eeeeffff0000": ("codex", "Make the page blue"),
                                "cop-1": ("copilot", "Fix the build")})

    def test_a_codex_conversation_reads_as_turns_and_as_text(self):
        self.put(f"{self.ws}/.worktrees/alpha/u_0000aaaa-codex", "codex", "cx-1", self.CODEX)
        got, st = self.t.turns("u_0000aaaa", "alpha", "cx-1")
        self.assertEqual(st, 200)
        self.assertEqual(got["agent_name"], "ChatGPT")
        self.assertEqual([(t["who"], t["text"]) for t in got["turns"]],
                         [("you", "Make the page blue"), ("claude", ""), ("claude", "Done.")])
        self.assertEqual(got["turns"][1]["tools"][0]["call"], "shell: $ aerie roadmap")
        self.assertEqual(got["turns"][1]["tools"][0]["result"], "R1 the page")
        text, name = self.t.render("u_0000aaaa", "alpha", "cx-1")
        self.assertIn("ChatGPT", text)
        self.assertIn("$ aerie roadmap", text)
        self.assertTrue(name.startswith("codex-alpha-"))

    def test_a_grok_conversation_joins_its_chunks_and_pairs_its_tools(self):
        self.put(f"{self.ws}/.worktrees/alpha/u_0000aaaa-grok", "grok", "gk-1", self.GROK)
        rows = {r["id"]: (r["agent"], r["first"]) for r in self.t.mine("u_0000aaaa", ["alpha"])}
        self.assertEqual(rows, {"gk-1": ("grok", "Fix the build")})
        got, st = self.t.turns("u_0000aaaa", "alpha", "gk-1")
        self.assertEqual((st, got["agent_name"]), (200, "Grok"))
        self.assertEqual([(t["who"], t["text"]) for t in got["turns"]],
                         [("you", "Fix the build"), ("claude", ""), ("claude", "Built.")])
        self.assertEqual((got["turns"][1]["tools"][0]["call"], got["turns"][1]["tools"][0]["result"]),
                         ("run_terminal_command: $ make", "ok"))

    def test_a_grok_turn_s_first_chunk_written_late_reads_in_its_place(self):
        ev = lambda n, u: {"params": {"update": u}, "_meta": {"eventId": f"gk-2-{n}"}}  # noqa: E731
        self.put(f"{self.ws}/.worktrees/alpha/u_0000aaaa-grok", "grok", "gk-2", [
            ev(2, self.GROK[1]), ev(3, self.GROK[4]["update"]), ev(1, self.GROK[0])])
        got, st = self.t.turns("u_0000aaaa", "alpha", "gk-2")
        self.assertEqual([(t["who"], t["text"]) for t in got["turns"]],
                         [("you", "Fix the build"), ("claude", "Built.")])

    def test_grok_s_stop_hook_finds_its_log_by_the_session_id(self):
        import importlib.machinery
        import importlib.util
        loader = importlib.machinery.SourceFileLoader("bbah", os.path.join(HERE, "..", "bb-agent-hook"))
        spec = importlib.util.spec_from_loader("bbah", loader)
        h = importlib.util.module_from_spec(spec)
        loader.exec_module(h)
        home = os.path.join(self.root, "home")
        sess = os.path.join(home, ".grok", "sessions", "enc-w", "0199bbbb-0000-7000-8000-000000000001")
        os.makedirs(sess)
        with open(os.path.join(sess, "updates.jsonl"), "w") as f:
            f.write("\n".join(json.dumps(r) for r in self.GROK) + "\n")
        os.makedirs(os.path.join(home, ".claude"))
        os.makedirs(self.home, exist_ok=True)
        os.symlink(self.home, os.path.join(home, ".claude", "projects"))
        tree = f"{self.ws}/.worktrees/alpha/u_0000aaaa-grok"
        with unittest.mock.patch.dict(os.environ, {"AERIE_TREE": tree, "HOME": home}):
            h.keep("grok", {"sessionId": "0199bbbb-0000-7000-8000-000000000001"})
        rows = [(r["id"], r["agent"]) for r in self.t.mine("u_0000aaaa", ["alpha"])]
        self.assertEqual(rows, [("0199bbbb-0000-7000-8000-000000000001", "grok")])

    def test_the_stop_hook_keeps_the_log_where_the_list_reads_it(self):
        import importlib.machinery
        import importlib.util
        loader = importlib.machinery.SourceFileLoader("bbah", os.path.join(HERE, "..", "bb-agent-hook"))
        spec = importlib.util.spec_from_loader("bbah", loader)
        h = importlib.util.module_from_spec(spec)
        loader.exec_module(h)
        src = os.path.join(self.root, "rollout-2026-10-22T10-00-00-0199aaaa-bbbb-cccc-dddd-eeeeffff0001.jsonl")
        with open(src, "w") as f:
            f.write("\n".join(json.dumps(r) for r in self.CODEX) + "\n")
        home = os.path.join(self.root, "home")
        os.makedirs(os.path.join(home, ".claude"))
        os.makedirs(self.home, exist_ok=True)
        os.symlink(self.home, os.path.join(home, ".claude", "projects"))
        tree = f"{self.ws}/.worktrees/alpha/u_0000aaaa-codex"
        with unittest.mock.patch.dict(os.environ, {"AERIE_TREE": tree, "HOME": home}):
            h.keep("codex", {"transcript_path": src})
        rows = [(r["id"], r["agent"]) for r in self.t.mine("u_0000aaaa", ["alpha"])]
        self.assertEqual(rows, [("0199aaaa-bbbb-cccc-dddd-eeeeffff0001", "codex")])


class Copies(unittest.TestCase):
    def test_the_page_keeps_no_table_of_its_own(self):
        # The page is sent the table, in the page itself and with each
        # status read: its script holds no row, no model and no guard's words.
        with open(os.path.join(HERE, "..", "page-agents.js")) as f:
            src = f.read()
        self.assertIn("const AGENTS = [], AGENT_MODELS = {}, AGENT_GUARDS = {};", src)
        for a in agents.rows():
            self.assertNotIn(f'"{a.id}"', src, a.id)
            self.assertNotIn(f'"{a.name}"', src, a.name)
            self.assertNotIn(a.product, src, a.product)
        for xs in agents.MODELS.values():
            for m in xs:
                self.assertNotIn(f'"{m}"', src, m)

    def test_the_page_is_sent_every_live_row_in_the_table_s_order(self):
        table = agents.page_table()
        self.assertEqual(table["session_word"], agents.SESSION_WORD)
        rows = table["agents"]
        self.assertEqual([(r["id"], r["name"], r["product"], r["command"], r["provider"], r["live"]) for r in rows],
                         [(a.id, a.name, a.product, a.command, a.provider, True) for a in agents.rows()])
        # A row says nothing of how its agent was delivered: every one is a pack's.
        self.assertFalse(any(k in r for r in rows for k in ("pack", "reported", "adapter", "rev")))
        by = {r["id"]: r for r in rows}
        for ag, xs in agents.MODELS.items():
            self.assertEqual(tuple(by[ag]["models"]), xs, ag)
            self.assertEqual(tuple(by[ag]["efforts"]), agents.EFFORTS[ag], ag)
        # Each says which guards hold for it and through what, and whether
        # the page signs it in: by a job of its own, where it has one.
        for a in agents.rows():
            self.assertTrue(by[a.id]["guards"], a.id)
            self.assertEqual(by[a.id]["signin"], a.signs_in, a.id)

    def test_the_rows_are_data_and_the_module_names_no_agent(self):
        with open(os.path.join(HERE, "..", "agents.py")) as f:
            src = f.read()
        for a in agents.rows():
            self.assertNotIn(f'"{a.id}"', src, a.id)
        # Each is a folder of the tests' packs, its manifest read by the one
        # reading of a pack's: none is left out for not checking.
        self.assertEqual(sorted(agents.fixture_ids()), sorted(agents.IDS))
        for i in agents.fixture_ids():
            clean, errors = toolpacks.validate(agents.fixture_manifest(i), official=True)
            self.assertEqual(errors, [], i)
            self.assertEqual(agents.get(i).row, agents.row_of(i, clean["pack_agent"]), i)
        with open(os.path.join(HERE, "..", "agent-words.json")) as f:
            doc = json.load(f)
        self.assertEqual((doc["session_word"], doc["unnamed"]), (agents.SESSION_WORD, agents.default().id))

    def test_bb_tty_is_handed_each_agent_s_models_from_its_row(self):
        # The launcher keeps no list: bb-agent-hook --agent-facts says an
        # agent's models and efforts from the table's file, as its shell reads them.
        import importlib.machinery
        import importlib.util
        import shlex
        path = os.path.join(HERE, "..", "bb-agent-hook")
        spec = importlib.util.spec_from_loader("bb_agent_hook_facts", importlib.machinery.SourceFileLoader("bb_agent_hook_facts", path))
        hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hook)
        for a in agents.rows():
            got = dict(line.split("=", 1) for line in hook.agent_facts(a.id).splitlines())
            said = {k: shlex.split(v)[0] if shlex.split(v) else "" for k, v in got.items()}
            self.assertEqual((said["AGENT_ID"], said["AGENT_NAME"], said["AGENT_PRODUCT"]), (a.id, a.name, a.product))
            self.assertEqual(said["AGENT_CMD"], a.command, a.id)
            self.assertEqual(tuple(said["AGENT_MODELS"].split()), a.models, a.id)
            self.assertEqual(tuple(said["AGENT_EFFORTS"].split()), a.efforts, a.id)
        self.assertEqual(hook.agent_facts("nosuch"), "")
        with open(os.path.join(HERE, "..", "bb-tty")) as f:
            tty = f.read()
        for xs in agents.MODELS.values():
            for m in xs:
                if len(m) > 6:
                    self.assertNotIn(m, tty)

    def test_the_android_app_keeps_no_copy_and_reads_what_a_row_carries(self):
        # The companion app finds and starts any agent's session from the
        # rows the status sends (agents_table): it names no agent of its
        # own, and every field it reads of a row is one a row carries, as
        # the type the app's pinned surface says.
        app = os.path.join(HERE, "..", "..", "..", "apps", "android")
        # The app's id is its store's, kept through a rename: found, not spelled.
        main = os.path.dirname(next(iter(glob.glob(os.path.join(app, "app", "src", "main", "java", "*", "*", "app", "MainActivity.kt")))))
        src = {}
        for d, _dirs, files in os.walk(main):
            for f in files:
                if f.endswith(".kt"):
                    with open(os.path.join(d, f)) as fh:
                        src[f] = fh.read()
        self.assertNotIn("listOf(", src["Agents.kt"][src["Agents.kt"].index("var LIVE"):src["Agents.kt"].index("fun adopt")])
        for a in agents.live():
            for f, text in src.items():
                self.assertNotIn(f'Agent("{a.id}"', text, f)
        reader = src["Api.kt"][src["Api.kt"].index("fun agentRows("):src["Api.kt"].index("// JSON helpers")]
        read = set(re.findall(r'\.(?:str|strs|bool)\("(\w+)"', reader))
        self.assertEqual(read, {"id", "name", "product", "models", "efforts", "kept", "model_from", "signin"})
        with open(os.path.join(app, "api-surface.json")) as fh:
            types = json.load(fh)["types"]["/api/status"]
        kinds = {str: "string", bool: "boolean", list: "array"}
        for row in agents.page_rows():
            self.assertLessEqual(read, set(row), row["id"])
            for k in read:
                self.assertEqual(types[f"agents_table.agents[].{k}"], kinds[type(row[k])], (row["id"], k))

    def test_the_vscode_extension_s_copy_is_the_live_rows(self):
        # Its session terminal opens any live agent's session.
        with open(os.path.join(HERE, "..", "..", "..", "apps", "vscode", "extension.js")) as f:
            js = f.read()
        body = js[js.index("const AGENTS = ["):js.index("];", js.index("const AGENTS = ["))]
        rows = re.findall(r"\{ id: '(\w+)', name: '([^']+)', product: '([^']+)' \}", body)
        self.assertEqual(rows, [(a.id, a.name, a.product) for a in agents.live()])

    def a_node(self):
        """A node handed this controller's rows in its bundle."""
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        was = node.ROOT_BUNDLE_DIR
        self.addCleanup(lambda: setattr(node, "ROOT_BUNDLE_DIR", was))
        node.ROOT_BUNDLE_DIR = rowsfile.bundle(d)

    def test_the_node_agent_s_prefixes_are_the_rows_it_was_handed(self):
        # An empty folder for the bundle, not the one of the machine this
        # runs on, which is a node with rows of its own.
        none = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, none, True)
        was = node.ROOT_BUNDLE_DIR
        self.addCleanup(lambda: setattr(node, "ROOT_BUNDLE_DIR", was))
        node.ROOT_BUNDLE_DIR = none
        self.assertEqual(node.agent_prefixes(), (), "no bundle kept: it knows none")
        self.a_node()
        self.assertEqual(node.agent_prefixes(), agents.prefixes())
        self.assertEqual(node.agent_ids(), tuple(a.id for a in agents.rows()))
        self.assertEqual(node.unnamed_agent(), agents.default().id)
        self.assertEqual(node.agent_commands(), {a.id: a.command for a in agents.rows()})

    def test_each_agent_s_launcher_may_be_respawned(self):
        self.a_node()
        for a in agents.rows():
            self.assertTrue(node.respawnable(f"/home/x/.cache/aerieos/u/u_0000abcd/project/p/{a.id}-run.sh"), a.id)
            self.assertTrue(node.respawnable(f"/home/x/.cache/aerieos/u/u_0000abcd/project/p/{a.id}-2-run.sh"), a.id)
        self.assertFalse(node.respawnable("/home/x/.cache/aerieos/project/p/sh-run.sh"))

    def test_an_agent_s_own_worktree_syncs_as_its_account_s(self):
        import wssync
        self.assertEqual(wssync.worktree_of(".worktrees/alpha/u_0123abcd-codex"), ("alpha", "u_0123abcd", "u_0123abcd-codex"))
        self.assertEqual(wssync.worktree_of(".worktrees/alpha/u_0123abcd"), ("alpha", "u_0123abcd", "u_0123abcd"))
        self.assertIsNone(wssync.worktree_of(".worktrees/alpha/u_0123abcd-Codex"))
        self.assertTrue(node.module("wssync").WT_UNIT.fullmatch(".worktrees/alpha/u_0123abcd-copilot"))


class Sessions(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {"name": "claude-alpha", "claude": {"state": "working"}},
            {"name": "u_0123abcd~claude-alpha", "claude": {"state": "asking"}},
            {"name": "shell-alpha"},
            {"name": "shell-alpha-2"},
            {"name": "scratch-alpha"},
        ]
        projsessions.configure(
            sessions=lambda: self.rows,
            base=lambda n: n.split("~", 1)[1] if "~" in n else n,
            owner=lambda n: n.split("~", 1)[0] if "~" in n else "",
            accounts=lambda: {"u_0123abcd": "bo"}, owner_name=lambda: "al",
            end=lambda name, node: {"ok": True})

    def test_a_project_s_sessions_say_which_agent(self):
        got = [(r["who"], r["kind"], r["agent"]) for r in projsessions.of("alpha")]
        self.assertEqual(got, [("al", "claude", "Claude"), ("al", "shell", ""), ("al", "shell", ""),
                               ("bo", "claude", "Claude")])

    def test_the_list_is_read_fresh_and_the_poll_s_token_may_be_kept(self):
        # A list read on demand (a space's settings, an administrator's End)
        # names a session started a moment ago; the revisions poll's token may
        # use a listing a few seconds old.
        kept = [{"name": "claude-alpha", "claude": {"state": "working"}}]
        projsessions.configure(
            sessions=lambda: self.rows, live_sessions=lambda: kept,
            base=lambda n: n.split("~", 1)[1] if "~" in n else n,
            owner=lambda n: n.split("~", 1)[0] if "~" in n else "",
            accounts=lambda: {"u_0123abcd": "bo"}, owner_name=lambda: "al",
            end=lambda name, node: {"ok": True})
        self.assertEqual(len(projsessions.of("alpha")), 4)
        token = projsessions.live_token()
        kept.append({"name": "shell-alpha"})
        self.assertNotEqual(projsessions.live_token(), token)

    def test_the_maps_count_agent_sessions_as_before(self):
        m = projsessions.maps(self.rows, ["alpha"])
        self.assertEqual(sorted(m["claude_with"]["alpha"]), ["al", "bo"])
        self.assertEqual(m["claude_busy"], {"alpha": ["al"]})
        self.assertEqual(m["claude_asking"], {"alpha": ["bo"]})
        self.assertEqual([w["agent"] for w in m["claude_where"]["alpha"]], ["claude", "claude"])


if __name__ == "__main__":
    unittest.main()
