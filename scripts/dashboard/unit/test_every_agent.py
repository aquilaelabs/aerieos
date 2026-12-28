"""What holds for every coding agent alike, run over each manifest this tree
carries and over two nobody has written yet: a test run is never refused for
want of a background the agent cannot ask for, a line that only reads needs
no asking, and no two agents' names or files can run together."""
import contextlib
import copy
import glob
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
DASH, TREE = os.path.join(HERE, ".."), os.path.join(HERE, "..", "..", "..")
sys.path[:0] = [DASH, os.path.join(TREE, "scripts", "lib"), HERE]
import agents  # noqa: E402
import cmdreads  # noqa: E402
import rules  # noqa: E402
import toolpacks  # noqa: E402


def script(name):
    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_"), os.path.join(DASH, name))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    return mod


HOOK, RULE = script("bb-agent-hook"), script("bb-rule-hook")
CARRIED = {}
for _p in sorted(glob.glob(os.path.join(TREE, "test", "agent-packs", "*", "bbtool.json"))):
    with open(_p, encoding="utf-8") as _f:
        _m = json.load(_f)
    CARRIED[_m["name"]] = _m
# How each carried agent hands over a shell call, in its own payload's words,
# with `more` among its tool's arguments.
CALLS = {
    "claude": lambda c, more={}: {"tool_name": "Bash", "tool_input": {"command": c, **more}},
    "codex": lambda c, more={}: {"tool_name": "exec_command", "tool_input": {"command": ["bash", "-lc", c], **more}},
    "copilot": lambda c, more={}: {"toolName": "bash", "toolArgs": json.dumps({"command": c, **more})},
    "grok": lambda c, more={}: {"toolName": "run_terminal_command", "toolInput": {"command": c, **more}},
    # OpenCode 2's shell tool, which says whether it runs in the background.
    "open": lambda c, more={}: {"tool": "shell", "args": {"command": c, **more}},
}


def kept_hooks(m):
    """An agent's hooks as the controller keeps its row: its manifest validated."""
    return toolpacks.validate(copy.deepcopy(m), official=True)[0]["pack_agent"]["hooks"]


class Background(unittest.TestCase):
    def judged(self, hooks, raw):
        """What the rule guard says of this call: ("deny" | "told" | "", the words).
        An agent whose own settings call the guard (shape settings) hands it
        its raw call, and the guard reads its row; every other's goes
        through bb-agent-hook first."""
        if hooks.get("shape") == "settings":
            call = raw
        else:
            with mock.patch.object(HOOK, "adapter", lambda a: {"hooks": hooks}):
                call = HOOK.as_claude("x", raw)
        out = io.StringIO()
        with mock.patch.object(RULE, "guards", lambda p: rules.ALWAYS), mock.patch.object(RULE, "map_first", lambda *a: None), \
                mock.patch.object(RULE.agentids, "settings_row", lambda a="": {"hooks": hooks}), contextlib.redirect_stdout(out):
            RULE.guard("web", call)
        said = json.loads(out.getvalue() or "{}").get("hookSpecificOutput") or {}
        if said.get("permissionDecision") == "deny":
            return "deny", said["permissionDecisionReason"]
        return ("told" if said.get("additionalContext") else ""), said.get("additionalContext") or ""

    def test_every_carried_agent_is_held_to_its_own_background_or_told_and_its_tests_run(self):
        self.assertEqual(set(CALLS), set(CARRIED), "an agent added here says how it hands over a shell call")
        for name, m in CARRIED.items():
            hooks = kept_hooks(m)
            how = hooks.get("background")
            if isinstance(how, dict):
                # Said how: refused in the foreground, with how it is said, and let run in the background.
                kind, words = self.judged(hooks, CALLS[name]("aerie test"))
                self.assertEqual(kind, "deny", name)
                self.assertIn(f"Your tool runs one in the background with {how['arg']}", words, name)
                away = {how["arg"]: how.get("is", how.get("most", True))}
                self.assertEqual(self.judged(hooks, CALLS[name]("aerie test", away))[0], "", name)
            elif how != "always":
                kind, words = self.judged(hooks, CALLS[name]("aerie test"))
                self.assertEqual(kind, "told", name)
                self.assertIn("tests-in-the-background", words, name)
            self.assertEqual(self.judged(hooks, CALLS[name]("pkill -f node"))[0], "deny", f"{name}: another rule still refuses")
            self.assertEqual(self.judged(hooks, CALLS[name]("ls"))[0], "", name)

    def test_claude_code_says_its_background_in_its_manifest_like_any_agent(self):
        self.assertEqual(kept_hooks(CARRIED["claude"]).get("background"), {"arg": "run_in_background"})
        # ...and a settings-shaped agent that says none is told, never refused for it.
        hooks = {**kept_hooks(CARRIED["claude"])}
        hooks.pop("background")
        self.assertEqual(self.judged(hooks, CALLS["claude"]("aerie test"))[0], "told")

    def test_the_guard_reads_the_settings_agent_by_its_row(self):
        import agentids
        rows = [{"id": "kite", "hooks": {"shape": "grouped"}}, {"id": "own", "hooks": {"shape": "settings", "background": {"arg": "bg"}}}]
        with mock.patch.object(agentids, "rows", lambda: rows):
            self.assertEqual(agentids.settings_row("kite")["id"], "own")
            self.assertEqual(agentids.settings_row("own")["id"], "own")
            self.assertEqual(agentids.settings_row()["id"], "own")
        with mock.patch.object(agentids, "rows", lambda: rows[:1]):
            self.assertEqual(agentids.settings_row(), {})

    def test_one_that_says_how_is_held_to_it_and_told_its_own_way(self):
        pay = {"session": ["id"], "tool": ["t"], "input": ["a"], "args": {"command": ["CommandLine"]}}
        for how, yes, no, words in (({"arg": "WaitMs", "most": 1000}, 500, 10000, "WaitMs at 1000 or less"), ({"arg": "mode", "is": "async"}, "async", "sync", "mode set to async"),
                                    ({"arg": "bg"}, True, False, "bg set to true")):
            hooks = {"payload": pay, "background": how, "tools": {"shell": ["run_command"]}}
            at = lambda v, how=how: {"id": "1", "t": "run_command", "a": {"CommandLine": "aerie test", **({} if v is None else {how["arg"]: v})}}  # noqa: E731
            self.assertEqual(self.judged(hooks, at(yes))[0], "", how)
            for v in (no, None):
                kind, said = self.judged(hooks, at(v))
                self.assertEqual(kind, "deny", (how, v))
                self.assertIn(words, said)
        # A program that hands its arguments over as text means the same.
        import agentids
        for how, v, runs in (({"arg": "WaitMs", "most": 1000}, "500", True), ({"arg": "WaitMs", "most": 1000}, "10000", False), ({"arg": "WaitMs", "most": 1000}, "soon", False),
                             ({"arg": "bg"}, "true", True), ({"arg": "bg"}, "false", False), ({"arg": "bg"}, "1", False), ({"arg": "mode", "is": "5"}, "5", True)):
            self.assertEqual(agentids.background({"background": how}, {how["arg"]: v})[0], runs, (how, v))
        self.assertEqual(self.judged({"payload": pay, "background": "always", "tools": {"shell": ["run_command"]}},
                                     {"id": "1", "t": "run_command", "a": {"CommandLine": "aerie test"}})[0], "")

    def test_the_field_is_held_to_its_shape(self):
        base = copy.deepcopy(CARRIED["grok"]["agent"]["hooks"])
        for good in ("always", {"arg": "bg"}, {"arg": "mode", "is": "async"}, {"arg": "WaitMs", "most": 1000}):
            errors = []
            out, _ = toolpacks.hooks_checked({**base, "background": good}, errors)
            self.assertEqual((errors, out["background"]), ([], good))
        for bad in ("sometimes", {}, {"is": "x"}, {"arg": "a b"}, {"arg": "x", "most": "1"}, {"arg": "x", "most": -1}, {"arg": "x", "is": "y", "most": 1}, 5, {"arg": "x", "is": "$(id)"}):
            errors = []
            out, _ = toolpacks.hooks_checked({**base, "background": bad}, errors)
            self.assertTrue(any("background" in e for e in errors), bad)
            self.assertNotIn("background", out)


class Reads(unittest.TestCase):
    def test_lines_an_agent_asked_about_in_a_review_need_no_asking(self):
        for line in ("git status && git ls-files", "wc -l app.py db.py", "git log -n 8 --oneline", "git diff HEAD~1 -- a.py", "tail -50 x.log", "rg -n foo src",
                     'grep -n "def api_" app.py | grep -E "score|config"', "grep -n -A 30 'x' a.py 2>/dev/null | head -n 40",
                     "find . -maxdepth 3 -not -path './.git/*' | sort", 'grep -n "MAX\\|| safe" app.py templates/*.html', "ls -la; pwd", "cat a 2>&1"):
            self.assertTrue(cmdreads.reads_only(line), line)

    def test_a_line_that_writes_runs_or_is_filled_in_by_the_shell_is_asked_about(self):
        for line in ("rm a", "cat a > b", "cat a >> b", "grep x a; rm b", "cat $(ls)", "echo `id`", 'echo "$HOME"', "find . -exec rm {} +", "find . -delete",
                     "find . -name *", "find . -fprintf x y", "sort -o a a", "sort -ro a a", "sort --output=a a", "git push", "git diff --output=x", "git diff -o x",
                     "git -c core.pager=x log", "git log --ext-diff", "git diff *", "tail -f x", "tail -nf x", "rg --pre sh x", "cat a & rm b", "cat a\nrm b",
                     "python3 -c 'print(1)'", "sed -n 1p a", "FOO=1 ls", '"rm" a', "ls | xargs rm", "cat <(ls)", "cat a |", "uniq a b", "env", "tee x", "./cat a",
                     "/bin/cat a", "cat a 2> err", "cat a 2>/dev/nullx", "(ls)", "ls {a,b}", "cat 'a", "", "x" * 5000, "cat a # b", "awk 1 a", "file -C"):
            self.assertFalse(cmdreads.reads_only(line), line)


class OwnHome(unittest.TestCase):
    def test_a_path_read_under_the_agents_own_home_never_names_that_home_again(self):
        for a in CARRIED:
            errors = []
            self.assertIsNotNone(toolpacks._pack_agent(a, copy.deepcopy(CARRIED[a]["agent"]), errors, official=True), (a, errors))
        row = copy.deepcopy(CARRIED["codex"]["agent"])
        home = row["hooks"]["home"]
        row["hooks"]["file"] = home + "/hooks.json"
        row["launch"]["trust"]["file"] = home + "/config.toml"
        row["launch"]["resume"]["store"]["find"] = home + "/sessions"
        errors = []
        self.assertIsNone(toolpacks._pack_agent("codex", row, errors, official=True))
        said = " ".join(errors)
        for name in ("agent.hooks.file", "agent.launch.trust.file", "agent.launch.resume.store.find"):
            self.assertIn(name + " is read under the agent's own home", said)
        self.assertEqual(len(errors), 3, errors)


class OwnFolder(unittest.TestCase):
    def test_every_path_an_agent_names_is_inside_its_own_folder(self):
        def said(change):
            row = copy.deepcopy(CARRIED["codex"]["agent"])
            change(row)
            errors = []
            self.assertIsNone(toolpacks._pack_agent("codex", row, errors, official=True), errors)
            return " ".join(errors)
        self.assertIn("agent.allow.file (.ssh/config) is outside", said(lambda r: r["allow"].update(file=".ssh/config")))
        self.assertIn("agent.signin.flow.kept (.ssh/id_ed25519) is outside", said(lambda r: r["signin"]["flow"].update(kept=".ssh/id_ed25519")))
        self.assertIn("agent.mcp.file (.claude.json) is outside", said(lambda r: r["mcp"].update(file=".claude.json")))
        self.assertIn("agent.hooks.home (.ssh) is the agent's own folder", said(lambda r: r["hooks"].update(home=".ssh")))
        self.assertIn("agent.hooks.home (.config) is the agent's own folder", said(lambda r: r["hooks"].update(home=".config")))
        self.assertIn("agent.transcripts.dir (Documents/x) is the agent's own folder", said(lambda r: r["transcripts"].update(dir="Documents/x")))
        for path, own in ((".codex/sessions", ".codex"), (".config/opencode", ".config/opencode"), (".local/share/opencode/x", ".local/share/opencode"),
                          (".bashrc", ".bashrc"), (".ssh/config", ""), (".config", ""), ("bin/x", ""), (".aerie/x", "")):
            self.assertEqual(toolpacks._own_folder(path), own, path)
        # A file is inside the folder, never the folder's own name: .bashrc as
        # both an agent's "folder" and its hooks file is refused.
        out = {"hooks": {"file": ".bashrc"}, "transcripts": {"dir": ".bashrc"}}
        self.assertTrue(any("agent.hooks.file (.bashrc) is outside" in e for e in toolpacks._own_folder_errors(out)))
        # ...and the one file a program keeps beside its folder is its own.
        self.assertEqual(toolpacks._own_folder_errors({"transcripts": {"dir": ".claude/projects"}, "mcp": {"file": ".claude.json"}}), [])


class Names(unittest.TestCase):
    def test_no_two_agents_names_run_together_whatever_the_space_is_called(self):
        for bad in ("claude-2", "foo-bar", "Foo", "1ab", "a", "a" * 17, "foo.bar", "foo~2", "shell", "ctr", "node", "owner", "aerie"):
            errors = []
            toolpacks._pack_agent(bad, copy.deepcopy(CARRIED["grok"]["agent"]), errors)
            self.assertTrue(errors, bad)
        ids = [*CARRIED, "gemini", "kite2"]
        seen = {}
        for a in ids:
            for space in ("x", "bar-x", "2", "claude-x"):
                for slot in (1, 2):
                    name = f"{a}-{space}" + ("" if slot == 1 else f"~{slot}")
                    self.assertNotIn(name, seen)
                    seen[name] = a
                    self.assertEqual(name.split("-", 1)[0], a)

    def test_an_agent_names_files_of_its_own(self):
        # As they are kept: validated, which is what add hands over.
        kept = [toolpacks.validate(m, official=True)[0] for m in CARRIED.values()]
        self.assertTrue(all(m and toolpacks.agent_files(m) for m in kept if m["name"] != "claude"), "each says where its hooks are")
        for m in kept:
            self.assertEqual(toolpacks.agent_overlap(m, kept), "", m["name"])
        taken = {"name": "kite", "agent": {"hooks": {"file": "hooks.json", "home": ".codex"}}}
        said = toolpacks.agent_overlap(taken, kept)
        self.assertIn("~/.codex/hooks.json", said)
        self.assertIn("codex keeps its hooks", said)
        rules_at = {"name": "kite", "agent": {"hooks": {"file": ".kite/h.json"}, "allow": {"file": "./.codex/rules/../rules/aerieos.rules"}}}
        self.assertIn("codex keeps its rules", toolpacks.agent_overlap(rules_at, kept))
        self.assertEqual(toolpacks.agent_overlap({"name": "kite", "agent": {"hooks": {"file": ".kite/h.json"}}}, kept), "")
        slug = {"name": "kite", "agent": {"hooks": {"file": ".copilot/hooks/aerieos.json"}}}
        self.assertIn("copilot keeps its hooks", toolpacks.agent_overlap(slug, kept))

    def test_an_agent_the_controller_holds_no_pack_for_is_never_written_down_as_another(self):
        import hooks
        heard = []
        users = mock.Mock(load=lambda: {"users": {}})
        with mock.patch.object(hooks, "users", users, create=True), mock.patch.object(hooks, "heard_from", lambda *a: heard.append(a)), \
                mock.patch.object(hooks, "agents", mock.Mock(get=lambda a: None, default=lambda: mock.Mock(id="claude"), default_id=lambda: "claude", MAX_SLOTS=agents.MAX_SLOTS)):
            for word in ("kite", "", "no such-agent"):
                hooks.verb("alive", {"agent": word}, {}, "u1", "web")
        self.assertEqual([h[2] for h in heard], ["kite", "claude", "claude"])


# A carried agent, one with a digit in its name, and one nobody has a pack for.
IDS = [*CARRIED, "foo2", "gone"]


class Trees(unittest.TestCase):
    """A worktree's folder and branch, taken apart the one way."""
    def test_every_agents_tree_in_every_slot_is_its_accounts_everywhere_it_is_read(self):
        import agentids
        import agentpkg
        import claudesync
        import wssync
        node = agentpkg.load("every_agent")
        node_ws, node_tr = node.module("wssync"), node.module("claudesync")
        for agent in ["", *IDS]:
            for slot in (1, 2, 9):
                folder = "u_0123abcd" + (f"-{agent}" if agent else "") + (f"-{slot}" if slot > 1 else "")
                self.assertEqual(agentids.tree_of(folder), ("u_0123abcd", agent, slot), folder)
                self.assertTrue(wssync.worktree_of(f".worktrees/web/{folder}"), folder)
                self.assertTrue(wssync.WT_FOLDER.fullmatch(folder), folder)
                self.assertTrue(node_ws.WT_UNIT.fullmatch(f".worktrees/web/{folder}"), folder)
                with mock.patch.object(claudesync, "WORKSPACE", claudesync.Path("/w"), create=True):
                    self.assertEqual(claudesync.project_of(claudesync.slug(f"/w/.worktrees/web/{folder}"), ["web", "we"]), "web", folder)
                self.assertEqual(node_tr.project_of(node_tr.slug(f"/w/.worktrees/web/{folder}"), "/w", ["web", "we"]), "web", folder)
        for bad in ("u_0123abcd-", "u_0123abcd-Foo", "u_0123abcd-a-b", "u_0123abcd-1", "u_0123abc", "x", "u_0123abcd-codex-10", "../u_0123abcd"):
            self.assertIsNone(agentids.tree_of(bad), bad)

    def test_every_agents_branch_is_its_accounts(self):
        import git
        names = {"u_1": "sam", "u_2": "ana-2"}
        for agent in IDS:
            for branch, want in ((f"{agent}/sam", "u_1"), (f"{agent}/sam-2", "u_1"), (f"{agent}/ana-2", "u_2"), (f"{agent}/ana-2-3", "u_2"),
                                 (f"{agent}/topic", ""), (f"{agent}/ana", "")):
                self.assertEqual(git.branch_owner("/w/web", branch, {}, "main", names), want, branch)
            with mock.patch.object(git, "WORKTREES", git.Path("/w/.worktrees")):
                self.assertEqual(git.branch_owner("/w/web", "topic", {"refs/heads/topic": f"/w/.worktrees/web/u_0123abcd-{agent}-2"}, "main", names), "u_0123abcd")

    def test_the_shell_gives_every_agent_a_tree_of_its_own(self):
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            ws = os.path.join(d, "ws")
            os.makedirs(os.path.join(ws, "web"))
            for args in (["init", "-q"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x"]):
                subprocess.run(["git", "-C", os.path.join(ws, "web"), *args], check=True, capture_output=True)
            lib = os.path.join(TREE, "scripts", "lib", "common.sh")
            for agent in IDS:
                r = subprocess.run(["bash", "-c", f'. "{lib}" >/dev/null 2>&1; session_dir web u_0123abcd {agent}'], capture_output=True, text=True, timeout=30,
                                   env={**os.environ, "WORKSPACE": ws, "AERIE_WORKTREES": f"{ws}/.worktrees", "AERIE_OWNER_UID": "u_ffffffff", "DASHBOARD_STATE": d})
                tail = "" if agent == "claude" else f"-{agent}"
                self.assertEqual(r.stdout, f"{ws}/.worktrees/web/u_0123abcd{tail}", r.stderr[-300:])


def edit_call(m, tool, args):
    """An edit tool's call as this agent's hooks hand it over, in its own
    payload's words (its manifest's hooks.payload)."""
    where = m["agent"]["hooks"].get("payload")
    where = HOOK.PAYLOADS.get(where, HOOK.PAYLOADS["snake"]) if isinstance(where, str) else where
    first = lambda p: p if isinstance(p, str) else p[0]  # noqa: E731
    raw = {}
    for key, value in (("tool", tool), ("input", args), ("cwd", "")):
        cur, parts = raw, first(where[key]).split(".")
        for k in parts[:-1]:
            cur = cur.setdefault(k, {})
        cur[parts[-1]] = value
    return raw


PATCH = ("*** Begin Patch\n*** Update File: src/a.py\n@@\n-x\n+y\n*** Update File: src/b.py\n*** Move to: {moved}\n"
         "*** Add File: src/new.py\n+z\n*** End Patch\n")


class Edits(unittest.TestCase):
    """An edit is held by every file it names, whichever agent made it and
    whatever it calls the argument the patch is in, and by one rule of
    where a session may write, which Claude's deny list is written from."""
    def setUp(self):
        import tempfile
        self.d = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.d, True))
        self.ws = f"{self.d}/ws"
        self.tree = f"{self.ws}/.worktrees/web/u_0123abcd-codex"
        for p in (self.tree, f"{self.ws}/web", f"{self.ws}/other", f"{self.ws}/.worktrees/web/u_0123abcd", f"{self.ws}/.worktrees/web/u_99999999",
                  f"{self.ws}/.worktrees/other/u_0123abcd", f"{self.ws}/.claude/u_0123abcd/projects", f"{self.ws}/.claude/u_99999999/projects"):
            os.makedirs(p)

    def env(self, **more):
        return mock.patch.dict(os.environ, {"AERIE_TREE": self.tree, "WORKSPACE": self.ws, "AERIE_CLAUDE_SHARE": f"{self.ws}/.claude",
                                            "AERIE_WORKTREES": f"{self.ws}/.worktrees", "AERIE_AGENT_WHO": "u_0123abcd",
                                            "AERIE_WORKS": "", "AERIE_WORK_DIRS": "", **more})

    def calls(self, moved):
        """(agent, its arguments, its call in Claude's shape) for every
        carried agent, every key a patch may come under and the shapes it
        comes in."""
        patch = PATCH.format(moved=moved)
        for name, m in CARRIED.items():
            tools = (m["agent"]["hooks"].get("tools") or {}).get("edit") or ["apply_patch"]
            with mock.patch.object(HOOK, "adapter", lambda a, m=m: m["agent"]):
                for args in (patch, {"input": patch}, {"patch": patch}, {"patchText": patch}, {"command": ["apply_patch", patch]},
                             {"command": f"apply_patch <<'EOF'\n{patch}EOF"}, {"anything": {"nested": [patch]}}):
                    yield name, args, HOOK.as_claude(name, edit_call(m, tools[0], args))

    def test_every_file_a_patch_names_is_read_under_any_key(self):
        for name, args, call in self.calls("src/c.py"):
            self.assertEqual(call["tool_name"], "Edit", (name, args))
            self.assertEqual(call["edit_paths"], ["src/a.py", "src/b.py", "src/c.py", "src/new.py"], (name, args))
            self.assertEqual(call["tool_input"]["file_path"], "src/a.py", (name, args))

    def test_an_edit_is_refused_where_any_file_it_names_is_walled(self):
        ws = self.ws
        with self.env():
            for moved, out in ((f"{ws}/web/main.py", True), (f"{ws}/.worktrees/web/u_0123abcd/x.py", True),
                               (f"{ws}/.claude/u_99999999/projects/x/memory/a.md", True), (f"{ws}/.claude/notes.md", True),
                               ("src/c.py", False), (f"{ws}/.claude/u_0123abcd/projects/x/memory/a.md", False), ("/tmp/scratch.txt", False)):
                for name, args, call in self.calls(moved):
                    why = HOOK.walled(call)
                    self.assertEqual(bool(why), out, (name, moved, args, why))
                    if out:
                        self.assertIn(moved, why)

    def test_a_link_in_the_tree_that_leads_out_is_out(self):
        os.symlink(f"{self.ws}/web", f"{self.tree}/sneak")
        os.symlink(f"{self.ws}/.claude/u_99999999", f"{self.tree}/theirs")
        with self.env():
            for name, _args, call in self.calls("sneak/main.py"):
                self.assertIn("outside this session's tree", HOOK.walled(call), name)
            for name, _args, call in self.calls("theirs/projects/x.jsonl"):
                self.assertIn("outside this session's tree", HOOK.walled(call), name)
            self.assertIn("outside", HOOK.wall("sneak/../VERSION", self.tree), "read where it leads, the space above it")
            self.assertIn("aerie version", HOOK.wall("VERSION", self.tree))

    def test_claudes_deny_list_is_written_from_the_same_rule(self):
        ws = self.ws
        for tree, works, workdirs in ((self.tree, "", ""), (f"{ws}/web", "", ""), (self.tree, "other", f"{ws}/.worktrees/other/u_0123abcd")):
            with self.env(AERIE_TREE=tree, AERIE_WORKS=works, AERIE_WORK_DIRS=workdirs):
                listed = HOOK.walls_listed(tree, "u_0123abcd", works, workdirs)
                self.assertIn(f"{ws}/.claude/u_99999999", listed, tree)
                self.assertNotIn(f"{ws}/.claude", listed, "the share is opened, never walled whole")
                self.assertNotIn(f"{ws}/.claude/u_0123abcd", listed)
                self.assertNotIn(tree, listed)
                self.assertFalse(any(tree.startswith(d + "/") for d in listed), (tree, listed))
                for w in works.split():
                    self.assertTrue(HOOK.wall(f"{ws}/{w}/f.py", tree), "a sibling's own folder is its owner's checkout to a session given a worktree of it")
                if tree != f"{ws}/web":
                    self.assertIn(f"{ws}/web", listed, "the space's own folder is another tree to a worktree")
                    self.assertIn(f"{ws}/.worktrees/web/u_0123abcd", listed, "the first agent's worktree is another tree to a second agent's")
                # Every folder listed is walled by the hook, and every one of
                # the session's own is not: one rule, read twice.
                for d in listed:
                    self.assertTrue(HOOK.wall(f"{d}/f.py", tree), (tree, d))
                for own in [tree, f"{ws}/.claude/u_0123abcd", *workdirs.split()]:
                    self.assertEqual(HOOK.wall(f"{own}/f.py", tree), "", (tree, own))
        # ...and bb-tty writes Claude's deny list from it, not from a list of its own.
        with open(os.path.join(DASH, "bb-tty"), encoding="utf-8") as f:
            text = f.read()
        body = text[text.index("walls_around() {"):]
        self.assertIn("bb-agent-hook\" --walls", body[:body.index("\n}\n")])

    def test_every_file_an_edit_names_is_noted(self):
        for name, args, call in self.calls("src/c.py"):
            notes = [p["tool_input"]["file_path"] for argv, _t, p in HOOK.handed("pre", call, "web", "u_0123abcd")
                     if os.path.basename(argv[0]) == "bb-work-note"]
            self.assertEqual(notes, ["src/a.py", "src/b.py", "src/c.py", "src/new.py"], (name, args))

    def test_a_plain_edit_of_one_file_is_one_file(self):
        for name, m in CARRIED.items():
            tools = (m["agent"]["hooks"].get("tools") or {}).get("edit") or ["Edit"]
            with mock.patch.object(HOOK, "adapter", lambda a, m=m: m["agent"]):
                call = HOOK.as_claude(name, edit_call(m, tools[0], {"file_path": "src/a.py", "old_string": "x", "new_string": "*** not a patch"}))
            self.assertEqual(call["edit_paths"], ["src/a.py"], name)


class Transcripts(unittest.TestCase):
    """A session's view keeps the conversations of every agent's tree in
    every slot on the disk, not only the first agent's first."""
    def setUp(self):
        import pwd
        import tempfile
        self.s = script_at(os.path.join(TREE, "nodes", "bb-session"), "bb_session_every_agent")
        self.d = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.d, True))
        self.ws, self.home, self.account = f"{self.d}/ws", f"{self.d}/home", "u_0123abcd"
        for p in (f"{self.ws}/web", f"{self.ws}/.claude/{self.account}/projects", f"{self.home}/users/{self.account}"):
            os.makedirs(p)
        self.c = {"SESSION_USER": pwd.getpwuid(os.getuid()).pw_name, "WORKSPACE": self.ws, "HOME_ROOT": self.home, "DATA_STORE": "",
                  "ARTIFACTS_STORE": "", "RUNNER_DIR": "/nonexistent", "HIDE": "", "STATE_DIR": "", "TOOLCHAINS_STORE": ""}

    def plan(self, cwd):
        with mock.patch.dict(os.environ, {"AERIE_SESSION_WALL": "/nonexistent/wall", "AERIE_SESSION_MARKS": "/nonexistent/x"}):
            return self.s.plan(self.c, {"project": "web", "account": self.account, "home": f"{self.home}/users/{self.account}", "cwd": cwd}, None)

    def test_bb_sessions_copy_of_the_tree_name_is_the_one_parser(self):
        import agentids
        self.assertEqual(self.s.TREE, agentids.TREE)
        for agent in ["", *IDS]:
            for slot in (1, 2, 9):
                folder = "u_0123abcd" + (f"-{agent}" if agent else "") + (f"-{slot}" if slot > 1 else "")
                self.assertEqual(self.s.tree_of(folder), agentids.tree_of(folder), folder)
        for bad in ("u_0123abcd-", "u_0123abcd-Foo", "u_0123abcd-1", "x", "u_0123abcd-codex-10", "../u_0123abcd"):
            self.assertIsNone(self.s.tree_of(bad), bad)

    def test_every_agents_tree_in_every_slot_keeps_its_conversations(self):
        trees = self.ws + "/.worktrees/web"
        folders = ["u_0123abcd" + (f"-{a}" if a else "") + (f"-{n}" if n > 1 else "") for a in ["", *IDS] for n in (1, 2)]
        for f in [*folders, "u_99999999-codex"]:
            os.makedirs(f"{trees}/{f}")
        os.makedirs(f"{self.ws}/.claude/{self.account}/projects/{self.s._slug(trees + '/u_0123abcd-foo2-2')}")
        for start in folders:
            steps = self.plan(f"{trees}/{start}")
            bound = {s[-1].rsplit("/", 1)[1] for s in steps if s[0] == "bindmine"}
            for f in folders:
                self.assertIn(self.s._slug(f"{trees}/{f}"), bound, (start, f))
            self.assertNotIn(self.s._slug(f"{trees}/u_99999999-codex"), bound, "another account's tree is not made a folder of this one's")
            self.assertFalse(any(s[0] == "make" and "u-99999999" in s[1] for s in steps), start)

    def test_a_tree_not_made_yet_is_kept_from_its_first_conversation(self):
        os.makedirs(f"{self.ws}/.worktrees/web")
        steps = self.plan(f"{self.ws}/.worktrees/web/u_0123abcd-codex-2")
        name = self.s._slug(f"{self.ws}/.worktrees/web/u_0123abcd-codex-2")
        self.assertIn(("make", f"{self.ws}/.claude/{self.account}/projects/{name}"), steps)
        self.assertTrue(any(s[0] == "bindmine" and s[-1].endswith("/" + name) for s in steps))


def tty_function(name):
    """One shell function of bb-tty's, as its text."""
    with open(os.path.join(DASH, "bb-tty"), encoding="utf-8") as f:
        text = f.read()
    body = text[text.index(f"\n{name}() {{") + 1:]
    return body[:body.index("\n}\n") + 3]


class OwnFiles(unittest.TestCase):
    """Each agent in each slot keeps its own briefing and its own session
    environment, so one's start never rewrites another's."""
    def stem(self, agent="", slot="", num=""):
        import subprocess
        script = tty_function("own_stem") + 'own_stem'
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}
        for k, v in (("agent", agent), ("AERIE_SLOT", slot), ("num", num)):
            if v:
                env[k] = v
        return subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True, check=True).stdout

    def test_every_agent_and_slot_has_files_of_its_own(self):
        seen = {}
        for agent in IDS:
            for slot in ("", "1", "2", "9"):
                got = self.stem(agent, slot)
                self.assertEqual(got, agent if slot in ("", "1") else f"{agent}-{slot}")
                seen.setdefault(got, set()).add((agent, slot or "1"))
        for num in ("", "1", "2"):
            seen.setdefault(self.stem(num=num), set()).add(("shell", num))
        self.assertTrue(all(len(v) == 1 for v in seen.values()), seen)

    def test_the_briefing_and_the_environment_are_named_by_it(self):
        with open(os.path.join(DASH, "bb-tty"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn('/$(own_stem)-session.env"', text)
        self.assertIn('/$(own_stem)-preamble.txt"', text)
        self.assertEqual(text.count('$(own_stem)-first-prompt.txt'), 2, "the brief is written and read under the agent's own name")
        self.assertNotIn('/first-prompt.txt"', text)
        self.assertIn('/$(own_stem)-instructions"', text)
        self.assertNotIn('/session.env"', text)
        self.assertNotIn('/preamble.txt"', text)


class Launcher(unittest.TestCase):
    """A session whose launcher cannot be written does not start: its bare
    command would run with none of the guards the launcher names it to."""
    def launch(self, agent, written):
        import shlex
        import subprocess
        stubs = (f"agent_launcher() {{ {'echo /c/' + agent + '-run.sh' if written else 'return 1'}; }}\n"
                 "tree_slug() { printf x; }\nsess() { printf %s \"$1\"; }\n"
                 "in_view() { RUN=(\"view\" \"$3\"); echo \"in_view $*\"; }\nstart() { echo \"start $*\"; }\n")
        script = ("set -euo pipefail\n" + tty_function("bad") + stubs + tty_function("agent_launch")
                  + f"agent={agent} agent_name={shlex.quote(CARRIED.get(agent, {}).get('agent', {}).get('name', agent))} proj=web dir=/w/web slot_tail='' HOME=/h\n"
                  "cmd=(" + agent + " --flag) prompt=()\nagent_launch\n")
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)

    def test_no_agent_runs_its_bare_command(self):
        for agent in IDS:
            r = self.launch(agent, False)
            self.assertEqual(r.returncode, 1, agent)
            self.assertNotIn("start", r.stdout, agent)
            self.assertNotIn("in_view", r.stdout, agent)
            said = r.stderr.strip()
            self.assertEqual(said.count("\n"), 0, said)
            self.assertIn("cannot start", said)
            self.assertIn("guards", said)
            r = self.launch(agent, True)
            self.assertEqual(r.returncode, 0, (agent, r.stderr))
            self.assertIn(f"in_view web /w/web /c/{agent}-run.sh", r.stdout)


def payload(m, **things):
    """A hook's payload in this agent's own words: each of AerieOS's names
    (session, prompt, ...) at the first path its manifest gives it."""
    where = m["agent"]["hooks"].get("payload")
    where = HOOK.PAYLOADS.get(where, HOOK.PAYLOADS["snake"]) if isinstance(where, str) else where
    raw = {}
    for key, value in things.items():
        if key not in where:
            continue
        cur, parts = raw, (where[key] if isinstance(where[key], str) else where[key][0]).split(".")
        for k in parts[:-1]:
            cur = cur.setdefault(k, {})
        cur[parts[-1]] = value
    return raw


class StopMark(unittest.TestCase):
    """A stop refused in one turn is let go of when the next turn opens,
    for every agent, so a later turn's first stop is checked again."""
    SID = "conv-1"

    def setUp(self):
        import tempfile
        self.home = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.home, True))

    def hook(self, m, event, raw):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"HOME": self.home, "AERIE_TREE": ""}), mock.patch.object(HOOK, "adapter", lambda a: m["agent"]), \
                mock.patch.object(HOOK, "plan", lambda *a: []), mock.patch.object(HOOK, "keep", lambda *a: None), \
                mock.patch.object(HOOK, "settle", lambda *a: None), mock.patch.object(sys, "stdin", io.StringIO(json.dumps(raw))), \
                contextlib.redirect_stdout(out):
            return HOOK.main([m["name"], event, "web", "u_0123abcd"])

    def marked(self, name):
        with mock.patch.dict(os.environ, {"HOME": self.home}):
            return HOOK.mark_read(name, self.SID, "stop")

    def test_every_agents_refused_stop_is_let_go_at_its_next_prompt(self):
        for name, m in CARRIED.items():
            with mock.patch.dict(os.environ, {"HOME": self.home}):
                self.assertTrue(HOOK.mark_write(name, self.SID, "stop", "1"))
            self.hook(m, "prompt", payload(m, session=self.SID, prompt="next thing", call=0))
            self.assertIsNone(self.marked(name), name)

    def test_one_that_asks_before_every_call_keeps_it_within_the_turn(self):
        m = copy.deepcopy(CARRIED["grok"])
        m["name"] = "kite2"
        m["agent"]["hooks"].update(prompt_fires="each-call", answers={"prompt": {"pass": {}}, "stop": {"pass": {}}, "pre": {"pass": {}}})
        self.hook(m, "prompt", payload(m, session=self.SID, prompt="do it"))
        with mock.patch.dict(os.environ, {"HOME": self.home}):
            HOOK.mark_write("kite2", self.SID, "stop", "1")
        self.hook(m, "prompt", payload(m, session=self.SID, prompt="do it"))
        self.assertEqual(self.marked("kite2"), "1", "a call inside the same turn is no new turn")
        self.hook(m, "prompt", payload(m, session=self.SID, prompt="something else"))
        self.assertIsNone(self.marked("kite2"))


def script_at(path, name):
    loader = importlib.machinery.SourceFileLoader(name, path)
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    return mod


# Every carried agent's row, and one a person submitted (a kept manifest of
# the format's, which names no home of its own), as the controller keeps them.
def kept_row(m, official=True):
    return {"id": m["name"], **toolpacks.validate(copy.deepcopy(m), official=official)[0]["pack_agent"]}


with open(os.path.join(HERE, "packformat", "2", "gemini.json"), encoding="utf-8") as _f:
    SUBMITTED = json.load(_f)
GATE = script("bb-gate")


class Notes(unittest.TestCase):
    """While AerieOS is away a session may still keep its own notes: every
    agent's own folders and its own plan tools, as its row says them."""
    def noted(self, rows, call):
        import agentids
        with mock.patch.object(agentids, "rows", lambda: rows), mock.patch.object(GATE.sys, "stdin", io.StringIO(json.dumps(call))):
            return GATE.own_notes()

    def test_every_agent_keeps_its_own_notes_in_its_own_folders(self):
        import tempfile
        home = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, home, ignore_errors=True)
        rows = [kept_row(m) for m in CARRIED.values()] + [kept_row(SUBMITTED, official=False)]
        with mock.patch.dict(os.environ, {"HOME": home}):
            for r in rows:
                h, tdir = r.get("hooks") or {}, (r.get("transcripts") or {}).get("dir") or ""
                own = h.get("home") or tdir.split("/")[0]
                self.assertTrue(own, f"{r['id']} names a folder of its own")
                for d in (own, tdir):
                    if d:
                        self.assertTrue(self.noted([r], {"tool_name": "Edit", "tool_input": {"file_path": f"{home}/{d}/memory/where.md"}}), (r["id"], d))
                tmp = ((r.get("launch") or {}).get("view") or {}).get("tmp")
                if tmp:
                    at = "/tmp/" + tmp.replace("{uid}", str(os.getuid()))
                    self.assertTrue(self.noted([r], {"tool_name": "Write", "tool_input": {"file_path": f"{at}/x/scratchpad/n.md"}}), r["id"])
                for t in h.get("plan") or []:
                    self.assertTrue(self.noted([r], {"tool_name": t, "tool_input": {}}), (r["id"], t))
                for bad in ("/workspace/web/main.py", f"{home}/.elsewhere/x", f"{home}/{own}/../.elsewhere/x"):
                    self.assertFalse(self.noted([r], {"tool_name": "Write", "tool_input": {"file_path": bad}}), (r["id"], bad))
                self.assertFalse(self.noted([r], {"tool_name": "Bash", "tool_input": {"command": "ls"}}), r["id"])
            self.assertTrue(self.noted(rows, {"tool_name": "Edit", "tool_input": {"file_path": f"{home}/.gemini/notes.md"}}),
                            "a submitted agent's folder, found from where its conversations are kept")

    def test_the_plan_tools_are_the_manifests(self):
        self.assertEqual(kept_row(CARRIED["claude"])["hooks"]["plan"], ["TodoWrite"])
        self.assertEqual(kept_row(CARRIED["codex"])["hooks"]["plan"], ["update_plan"])
        for bad in ("TodoWrite", ["a b"], ["x"] * 9, [1]):
            errors = []
            out, _ = toolpacks.hooks_checked({**copy.deepcopy(CARRIED["grok"]["agent"]["hooks"]), "plan": bad}, errors)
            self.assertTrue(any("hooks.plan" in e for e in errors), bad)
            self.assertNotIn("plan", out)


class Held(unittest.TestCase):
    """A session an outage held is marked as that agent's in that slot, the
    mark is reported and carried to the bell's row, and Resume is typed into
    that session and said as a person reads it."""
    def test_every_agents_session_in_every_slot_is_marked_reported_and_resumed_as_its_own(self):
        import tempfile
        import agentpkg
        import nodes
        import server
        home = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, home, ignore_errors=True)
        node = agentpkg.load("every_agent_held")
        sess = node.module("sessions")
        uid = "u_0123abcd"
        stamp = os.path.join(home, ".cache", node.module("names").SLUG, "u", uid, "project", "web", "gate")
        os.makedirs(os.path.dirname(stamp))
        held = [(a, slot) for a in [*CARRIED, "foo2"] for slot in (1, 2)]
        for i, (a, slot) in enumerate(held):
            with mock.patch.object(GATE, "AGENT", a), mock.patch.object(GATE, "SLOT", str(slot)):
                GATE.held_mark(stamp, "sam", True, 1000 + i)
        # ...and a gate from before it named the agent: its first's.
        with open(os.path.join(os.path.dirname(stamp), "held"), "w") as f:
            json.dump({"session": "sam", "since": 999}, f)
        with mock.patch.dict(sess.SESSION, {"home": home}):
            got = sess.SessionsMixin.held_now(None)
        self.assertEqual(sorted((h["agent"], h["slot"]) for h in got), sorted([*held, ("", 1)]))
        # The controller keeps what a heartbeat says of each, and the bell has one row each.
        live = {"id": "n1", "name": "shed", "kind": "agent", "live": True, "reported": {"held": got}}
        with mock.patch.object(nodes, "node_list", lambda: [live]):
            rows = nodes.held_attention(uid, True)
        self.assertEqual(len({r["key"] for r in rows}), len(got), "one row, and one key to put away, for each")
        fake_users = mock.Mock(all_users=lambda: [{"uid": uid, "name": "sam"}], uid_of=lambda w: uid, may=lambda w, k: "",
                               tmux_prefix=lambda u: "sam-")
        with mock.patch.object(server, "nodes", mock.Mock(held_attention=lambda u, admin: [dict(r) for r in rows])), \
                mock.patch.object(server, "users", fake_users):
            said = server._held_rows({"name": "sam"})
        for r in said:
            a = r["agent"] or agents.default().id
            self.assertEqual(r["target"], "sam-" + agents.session_name(a, "web", r["slot"]), r)
            name = agents.get(a).name if agents.get(a) else a
            self.assertEqual(r["said"], name + (f" {r['slot']}" if r["slot"] > 1 else ""), r)
        # Resume names the row it is for: that agent's slot, and no other.
        told = []
        with mock.patch.object(server, "_held_rows", lambda w: said), mock.patch.object(server, "NODES_DOWN", False), \
                mock.patch.object(server, "users", fake_users), mock.patch.object(server, "sessions_anywhere", lambda: ()), \
                mock.patch.object(server, "bellseen", mock.Mock()), \
                mock.patch.object(server.notify, "tell", lambda t, line, s, who=None: told.append(t) or {"sent": True}):
            for a, slot in held:
                self.assertEqual(server._resume_held({}, "n1", "sam", "web", a, str(slot))[1], 200, (a, slot))
            self.assertEqual(server._resume_held({}, "n1", "sam")[1], 200, "a press from a page from before")
        self.assertEqual(told[:-1], ["sam-" + agents.session_name(a, "web", slot) for a, slot in held])

    def test_the_bell_says_the_session_as_a_person_reads_it(self):
        with open(os.path.join(DASH, "page-bell.js"), encoding="utf-8") as f:
            bell = f.read()
        self.assertIn("agentSessionWords(a.dataset.target)", bell)
        self.assertNotIn("dataset.claude", bell)


class Approval(unittest.TestCase):
    """A line that need not be asked about is answered yes only for an agent
    whose manifest says its hook answers for it (allow.how hook), whatever
    the shape of its hooks: one told nothing asks, as its page says."""
    def answer(self, row, raw):
        out = io.StringIO()
        with mock.patch.object(HOOK, "adapter", lambda a: row), mock.patch.object(HOOK, "plan", lambda *a: []), \
                mock.patch.object(HOOK.sys, "stdin", io.StringIO(json.dumps(raw))), mock.patch.dict(os.environ, {"AERIE_TREE": ""}), \
                contextlib.redirect_stdout(out):
            HOOK.main([row["id"], "pre", "web", "sam"])
        return out.getvalue()

    def test_every_agent_is_approved_as_its_manifest_says_and_no_other_way(self):
        for name, m in CARRIED.items():
            row = kept_row(m)
            if row["hooks"].get("shape") in ("settings", "plugin"):
                continue        # its settings or its plugin carry no answer of this script's
            for line in ("aerie version", "ls"):
                said = self.answer(row, CALLS[name](line))
                yes = (row.get("allow") or {}).get("how") == "hook"
                self.assertEqual('"allow"' in said or "approve" in said, yes, (name, line, said))

    def test_copilot_is_told_nothing_and_asks_as_its_page_says(self):
        row = kept_row(CARRIED["copilot"])
        self.assertEqual(row["allow"]["how"], "none")
        self.assertTrue(row["allow"].get("says"))
        self.assertEqual(self.answer(row, CALLS["copilot"]("aerie version")), "")

    def test_a_flat_agent_may_say_its_hook_answers_and_is_then_approved(self):
        m = copy.deepcopy(CARRIED["copilot"])
        m["agent"]["allow"] = {"how": "hook"}
        row, errors = kept_row(m), toolpacks.validate(copy.deepcopy(m), official=True)[1]
        self.assertEqual(errors, [])
        self.assertEqual(json.loads(self.answer(row, CALLS["copilot"]("aerie version"))), {"permissionDecision": "allow"})
        self.assertEqual(self.answer(row, CALLS["copilot"]("aerie run -- make")), "", "a command of the session's own is asked about")
        # ...and a grouped one, whose answer is its exit, cannot say it.
        g = copy.deepcopy(CARRIED["grok"])
        g["agent"]["allow"] = {"how": "hook"}
        self.assertTrue(any("allow.how hook" in e for e in toolpacks.validate(g, official=True)[1]))


class Screens(unittest.TestCase):
    """What a session's pane title and its input box show is its manifest's
    to say: the marks of working and waiting, the words of a title with no
    task, and the placeholder of a long line typed in, read for each agent
    from its row, on the controller and on a node alike."""
    def test_every_agents_title_is_read_by_its_own_marks(self):
        import server
        for name in CARRIED:
            a = agents.get(name)
            t = a.title or {}
            if a.state_from == "title":
                self.assertTrue(t.get("working"), f"{name} reads its state from its title, so says its marks")
            for mark in t.get("working") or ():
                self.assertEqual(server.title_state(a, f"{mark} Fix the login"), ("working", "Fix the login"), name)
            for mark in t.get("waiting") or ():
                self.assertEqual(server.title_state(a, f"{mark} Fix the login"), ("waiting", "Fix the login"), name)
                if t.get("fresh"):
                    self.assertEqual(server.title_state(a, f"{mark} {t['fresh']}"), ("waiting", ""), name)
            self.assertEqual(server.title_state(a, "hostname"), ("waiting", ""), name)
            if not t:
                # Marks it never said are nobody's: another agent's spinner is no work of this one's.
                self.assertEqual(server.title_state(a, "◐ Fix the login"), ("waiting", ""), name)
        self.assertEqual(agents.get("claude").title, {"working": list("◐◓◑◒"), "waiting": ["✳"], "fresh": "Claude Code"})

    def test_an_agent_whose_title_says_it_asks_reads_as_asking(self):
        """One whose hooks have no word for its own question: working by its
        hooks, asking while its title starts with its mark, and working
        again as the mark goes. The mark is stilled by nobody, so the change
        is sent as it happens."""
        import dataclasses

        import agentpkg
        import server
        node_sessions = agentpkg.load("every_agent_asks").module("sessions")
        a = dataclasses.replace(agents.get("codex"), asking={"title": ["\u2691"]})
        uid, name = "u_00000001", "codex-web"
        key = (uid, name)
        with mock.patch.object(agents, "of_session", lambda n: (a, "web")), mock.patch.dict(server.AGENT_STATE, {key: {"state": "working", "at": 0}}), \
                mock.patch.dict(server.ASKING, {}, clear=True):
            self.assertEqual(server.session_state(uid, name, "Tool \u00b7 Fix the login"), ("working", ""))
            state, said = server.session_state(uid, name, "\u2691 1 needs you \u00b7 Tool \u00b7 Fix the login")
            self.assertEqual(state, "asking")
            self.assertIn("answer it in its terminal", said)
            self.assertEqual(server.session_state(uid, name, "Tool \u00b7 Fix the login"), ("working", ""))
            # Another agent's title is no word of its own.
            a = dataclasses.replace(a, asking={})
            self.assertEqual(server.session_state(uid, name, "\u2691 1 needs you")[0], "working")
        with mock.patch.object(node_sessions, "agent_rows", lambda bundle="": ({"id": "tool", "asking": {"title": ["\u2691"]}},)):
            self.assertEqual(node_sessions.steady("\u2691 Fix the login"), "\u2691 Fix the login")
            self.assertEqual(node_sessions.steady("\u25d0 Fix the login"), "~ Fix the login")

    def test_a_title_and_a_placeholder_are_held_to_their_shape(self):
        import agentwords
        for bad in ({"working": []}, {"working": ["ab"]}, {"working": ["a"]}, {"working": ["<"]}, {"working": ["*"], "shape": 1},
                    {"working": ["*"], "fresh": "$(id)"}, "x"):
            errors = []
            self.assertNotIn("title", agentwords.beside_checked({"title": bad}, errors) or {}, bad)
            self.assertTrue(errors, bad)
        for bad in ("", "x" * 41, "a\nb", 5, "<b>"):
            errors = []
            agentwords.beside_checked({"pasted": bad}, errors)
            self.assertTrue(errors, bad)
        errors = []
        self.assertEqual(agentwords.beside_checked({"title": {"working": ["*", "+"]}, "pasted": "[Folded"}, errors),
                         {"title": {"working": ["*", "+"]}, "pasted": "[Folded"})
        self.assertEqual(errors, [])

    def test_every_agents_folded_line_counts_as_its_echo_where_its_pane_is(self):
        import notify
        import server
        for name in CARRIED:
            a = agents.get(name)
            sess = "u_0123abcd~" + agents.session_name(name, "web")
            fold = server.session_folded(sess)
            self.assertEqual(fold, a.pasted, name)
            # On the controller: the placeholder is the echo for the agent that says one, and for no other.
            self.assertEqual(notify._arrived("> [Pasted text #1]", "a long line", fold), 1 if fold == "[Pasted text" else 0, name)
            # ...and on a node, handed with the tell job.
            sent = []
            with mock.patch.object(notify, "run", lambda argv, timeout=0: {"code": 1, "out": ""}), \
                    mock.patch.object(notify, "on_node", lambda s: {"node_id": "n1", "node_name": "shed"}), \
                    mock.patch.object(notify, "node_tell", lambda *a, sent=sent, **k: sent.append(k) or {"sent": True}), \
                    mock.patch.object(notify, "folded", server.session_folded):
                notify.tell(sess, "a long line", [sess])
            self.assertEqual(sent[0].get("folded"), a.pasted, name)
            import agentpkg
            node = agentpkg.load("every_agent_tell")
            screen = {"typed": False}

            def pane(argv, screen=screen, fold=a.pasted):
                if argv[0] == "capture-pane":
                    return ("> " + (fold or "nothing like the line") + " #1") if screen["typed"] else "> "
                if argv[0] == "send-keys" and "-l" in argv:
                    screen["typed"] = True
                return ""
            me = mock.Mock(sessions_now=lambda sess=sess: [{"name": sess}], _tmux=pane)
            with mock.patch("time.sleep", lambda _s: None):
                got = node.SessionsMixin.tell(me, mock.Mock(), {"session": sess, "text": "a long line " * 30, **({"folded": a.pasted} if a.pasted else {})})
            self.assertEqual(got, ("succeeded", 0) if a.pasted else ("failed", 3), name)

    def test_a_node_stills_every_agents_working_frames_and_keeps_its_waiting_mark(self):
        import agentpkg
        node = agentpkg.load("every_agent_frames")
        rows = tuple(a.row for a in agents.rows())
        sess = node.module("sessions")
        with mock.patch.object(sess, "agent_rows", lambda bundle="": rows):
            for a in agents.rows():
                for mark in (a.title or {}).get("working") or ():
                    self.assertEqual(sess.steady(f"{mark} task"), "~ task", a.id)
                for mark in (a.title or {}).get("waiting") or ():
                    self.assertEqual(sess.steady(f"{mark} task"), f"{mark} task", a.id)


class Words(unittest.TestCase):
    """Where any coding agent is meant, a person reads "coding agent" or a
    session, never one agent's name: a message, a hint and a pill say no
    carried agent's name or product, nor one agent's own folder."""
    NAMES = sorted({m["agent"][k] for m in CARRIED.values() for k in ("name", "product") if m["agent"].get(k)} | {"CLAUDE.md"})

    def clean(self, text, what):
        for n in self.NAMES:
            self.assertNotIn(n, text, f"{what} says {n} where any agent is meant")

    def test_the_servers_words_name_no_agent(self):
        import brief
        import git
        import roadmap
        import tempfile
        for k, v in roadmap.LOOK.items():
            self.clean(v, f"roadmap.LOOK[{k}]")
            self.assertNotIn(".claude", v)
        self.assertIn("aerie memory", roadmap.LOOK["memory"])
        with tempfile.TemporaryDirectory() as d:
            self.clean(brief.write(d, "a brief"), "brief.write")
        with mock.patch.object(git, "OWNER_UID", lambda: "u_1"), mock.patch.object(git, "OWNER_NAME", lambda: "olga"), \
                mock.patch.object(git, "SESSION_OPEN", lambda p: True), mock.patch.object(git, "WORKING", lambda p, u: True):
            for action, args in (("switch", {"branch": "x"}), ("merge", {"from": "x"})):
                with contextlib.suppress(Exception):
                    said = git.in_use("web", action, args, "u_1")
                    if said:
                        self.clean(said, f"git.in_use {action}")

    def test_the_sources_say_no_agent_where_any_is_meant(self):
        # The lines a person reads, as their files say them.
        for f, gone in (("git.py", ("ask Claude", "Claude session is working", "Claude session is running", "merge to Claude")), ("ciwatch.py", ("send it to Claude",)),
                        ("memory.py", ("Claude sees it",)), ("server.py", ("settings say Claude", "carries no Claude Code", "first Claude session", "first Claude press")),
                        ("projects.py", ("first Claude session",)), (os.path.join("..", "lib", "brief-verbs.py"), ("first Claude session",)),
                        ("page-projsettings.js", ("Claude's default", "how often Claude asks")), ("tab-nodes.js", ("Claude sessions ticked",)),
                        ("nb-sessions.js", ('|| "Claude"',)), ("nb-analysis.js", ("CLAUDE.md alone", "space's CLAUDE.md", "first Claude session")),
                        ("brief.py", ("first Claude session",)), ("roadmap.py", ("cat ~/.claude",))):
            with open(os.path.join(DASH, f), encoding="utf-8") as fh:
                text = fh.read()
            for g in gone:
                self.assertNotIn(g, text, f"{f} still says {g}")


class Fallbacks(unittest.TestCase):
    """An agent that is named is that one, its pack here or not: only a
    record that names none is the first agent's."""
    def test_a_session_of_an_agent_whose_pack_is_gone_keeps_its_own_name(self):
        import overlap
        self.assertEqual(agents.session_name("gone", "web", 2), "gone-web~2")
        self.assertEqual(agents.session_name("", "web"), f"{agents.default().id}-web")
        self.assertEqual(overlap.said("u_1/gone", {"u_1": "sam"}), "sam (gone)")

    def test_a_persons_own_model_pick_is_theirs_for_an_agent_added_later(self):
        import prefs
        was = (prefs.agents.MODELS, prefs.YOURS)
        try:
            prefs.agents.MODELS = {**prefs.agents.MODELS, "foo2": ("a",)}
            prefs.retable()
            self.assertIn("foo2_model", prefs.YOURS)
        finally:
            prefs.agents.MODELS, prefs.YOURS = was
            prefs.retable()


class ConversationIds(unittest.TestCase):
    """Every reader of a conversation's id holds it to the one pattern
    (lib/agentids.py CONV): OpenCode 2's ses_ ids were refused by each that
    wrote its own, so its sessions could not be resumed or followed."""

    def test_every_reader_takes_an_underscore_and_no_path(self):
        import server  # noqa: PLC0415
        import subprocess  # noqa: PLC0415
        conv = agents.agentids.CONV
        sid = "ses_d98f3c628ffenuY9lStCUmoC5c"
        self.assertEqual((HOOK.SID.pattern, server._CONV_ID.pattern), (conv, conv))
        self.assertEqual(server._ARG_RESUME.search(f"open:web:r:{sid}:s:2").group(1), sid)
        with open(os.path.join(TREE, "scripts", "lib", "transcripts-verbs.py"), encoding="utf-8") as f:
            self.assertIn("re.fullmatch(agentids.CONV, sid)", f.read())
        # bb-tty's case, as it is written there, over the same ids.
        with open(os.path.join(DASH, "bb-tty"), encoding="utf-8") as f:
            case = next(l.strip() for l in f if '"Not a session id: ${resume}"' in l and "_-" in l)
        for word, ok in ((sid, True), ("0199aaaa-bbbb-7ccc-8ddd-eeeeffff0001", True), ("-rf", False), ("_x", False),
                         ("a/b", False), ("a b", False), ("", False)):
            got = subprocess.run(["bash", "-c", f'bad() {{ exit 1; }}; resume="$1"; case "$resume" in {case} esac', "x", word],
                                 capture_output=True, check=False).returncode
            self.assertEqual(got == 0, ok, word)


if __name__ == "__main__":
    unittest.main()
