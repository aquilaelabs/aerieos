"""An install whose only coding agents are not the unnamed one's.

No agent ships with AerieOS, so an install may hold Codex or Copilot and
no Claude Code. What a record, a file or a tree that names no agent is
filed under is the stored word (agent-words.json), whichever agents are
installed: it was once "the first agent here", so on such an install the
other agent's sign-in was kept in the unnamed one's file, its briefing was
written as the unnamed one's, its conversations were read by the unnamed
one's reader, its sessions took the unnamed one's tree, and each of those
changed owner the day the unnamed one was installed.

Each case runs in a process of its own, as an install is: the test runner
is handed agent packs at import, and an install is not."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.normpath(os.path.join(HERE, ".."))
LIB = os.path.normpath(os.path.join(DASH, "..", "lib"))
PACKS = os.path.normpath(os.path.join(DASH, "..", "..", "test", "agent-packs"))

HEAD = r"""
import json, sys
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
import agents, toolpacks
def kept(ids):
    rows = []
    for i in ids:
        with open(f"{sys.argv[2]}/{i}/bbtool.json", encoding="utf-8") as f:
            clean, _ = toolpacks.validate(json.load(f), official=True)
        rows.append((i, i, clean["pack_agent"]))
    return lambda: tuple(rows)
def install(*ids):
    agents.pack_source = kept(ids)
out = {}
"""


def as_an_install(body):
    env = {k: v for k, v in os.environ.items() if k not in ("AERIE_TEST_AGENT_PACKS", "AERIE_AGENTS_JSON")}
    p = subprocess.run([sys.executable, "-I", "-c", HEAD + body + "\nprint(json.dumps(out))", DASH, PACKS, LIB],
                       env=env, capture_output=True, text=True, timeout=120, check=False)
    if p.returncode:
        raise AssertionError(p.stderr[-1200:])
    return json.loads(p.stdout.strip().splitlines()[-1])


class WithoutClaude(unittest.TestCase):
    def test_the_unnamed_id_is_the_stored_word_and_the_pick_is_what_is_here(self):
        got = as_an_install(r"""
out["unnamed"] = agents.UNNAMED
out["none"] = [agents.default_id(), agents.default() and agents.default().id]
install("codex", "copilot")
out["others"] = [agents.default_id(), agents.default().id]
install("codex", "copilot", "claude")
out["with"] = [agents.default_id(), agents.default().id]
""")
        u = got["unnamed"]
        self.assertTrue(u)
        self.assertEqual(got["none"], [u, None], "with no agent: the stored word for a record, and nobody to open")
        self.assertEqual(got["others"][0], u, "an install without the unnamed agent files an unnamed record under the stored word still")
        self.assertIn(got["others"][1], ("codex", "copilot"), "and opens one that is here for a person who names none")
        self.assertEqual(got["with"], [u, u], "and with it installed both are it")

    def test_another_agents_sign_in_is_kept_in_its_own_file_whatever_is_installed(self):
        got = as_an_install(r"""
import claudegrant
install("codex")
out["alone"] = [str(claudegrant._path("/h", "codex")), str(claudegrant._path("/h", ""))]
install("codex", "claude")
out["beside"] = [str(claudegrant._path("/h", "codex")), str(claudegrant._path("/h", "claude"))]
""")
        self.assertEqual(got["alone"][0], got["beside"][0], "its file is the same before and after the unnamed agent is installed")
        self.assertNotEqual(got["alone"][0], got["alone"][1], "and is never the unnamed agent's")
        self.assertEqual(got["alone"][1], got["beside"][1], "whose file is its own whether or not it is installed")

    def test_its_briefing_says_which_agent_it_is(self):
        got = as_an_install(r"""
import preamble
install("codex")
out["alone"] = preamble.for_agent("codex", "the block")
install("codex", "claude")
out["beside"] = preamble.for_agent("codex", "the block")
out["claude"] = preamble.for_agent("claude", "the block")
""")
        self.assertIn("This session runs", got["alone"], "the only agent on an install is told what it is, as it is beside others")
        self.assertEqual(got["alone"], got["beside"])
        self.assertEqual(got["claude"], "the block")

    def test_its_conversations_are_read_by_its_own_reader(self):
        got = as_an_install(r"""
import transcripts
from pathlib import Path
transcripts.OWN_AGENT = agents.UNNAMED
install("copilot")
out["copilot_alone"] = transcripts._own_shape(Path("/t/copilot/x.jsonl"))
out["unnamed_alone"] = transcripts._own_shape(Path("/t/-ws-alpha/x.jsonl"))
install("copilot", "claude")
out["copilot_beside"] = transcripts._own_shape(Path("/t/copilot/x.jsonl"))
out["unnamed_beside"] = transcripts._own_shape(Path("/t/-ws-alpha/x.jsonl"))
""")
        self.assertEqual([got["copilot_alone"], got["copilot_beside"]], [False, False], "an events log is never read as the reader's own shape")
        self.assertEqual([got["unnamed_alone"], got["unnamed_beside"]], [True, True], "and the unnamed agent's kept conversations are, installed or not")

    def test_a_tree_that_names_no_agent_is_the_stored_words_on_a_node_too(self):
        with tempfile.TemporaryDirectory() as d:
            rows = os.path.join(d, "agents.json")
            out = {}
            for name, ids in (("alone", ["codex"]), ("beside", ["claude", "codex"]), ("none", [])):
                with open(rows, "w", encoding="utf-8") as f:
                    json.dump({"agents": [{"id": i, "name": i} for i in ids]}, f)
                env = {**os.environ, "AERIE_AGENTS_JSON": rows}
                out[name] = [subprocess.run([sys.executable, "-I", os.path.join(LIB, "agentids.py"), flag], env=env,
                                            capture_output=True, text=True, timeout=60, check=False).stdout.strip() for flag in ("--first", "--pick")]
        self.assertEqual(out["alone"][0], out["beside"][0], "the tree with no agent's name is one agent's, before and after it is installed")
        self.assertEqual(out["alone"][1], "codex", "a command that names none is about one that is here")
        self.assertEqual(out["beside"][1], out["beside"][0])
        self.assertEqual(out["none"][1], "")


if __name__ == "__main__":
    unittest.main()


SESSION_DIR = r"""
set -u
. "$1/common.sh"
session_dir "$2" "$3" "$4"
"""


class Trees(unittest.TestCase):
    """Where a session works (common.sh session_dir), by which agents the
    install holds: another agent's tree is its own before and after the
    unnamed one is installed, for the owner and for anybody else. It moved:
    the first agent installed took the tree with no agent's name, and gave
    it up to the unnamed one the day that one was added."""

    def trees(self, ids):
        with tempfile.TemporaryDirectory() as d:
            ws = os.path.join(d, "ws")
            repo = os.path.join(ws, "alpha")
            os.makedirs(repo)
            git = ["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "init.defaultBranch=main"]
            subprocess.run([*git, "init", "-q"], check=True)
            subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "first"], check=True)
            rows = os.path.join(d, "agents.json")
            with open(rows, "w", encoding="utf-8") as f:
                json.dump({"agents": [{"id": i, "name": i} for i in ids]}, f)
            env = {"PATH": os.environ["PATH"], "HOME": d, "WORKSPACE": ws, "AERIE_AGENTS_JSON": rows,
                   "AERIE_OWNER_UID": "u_0000000a", "AERIE_WORKTREES": os.path.join(ws, ".worktrees")}
            out = {}
            for who, uid in (("owner", "u_0000000a"), ("other", "u_0000000b")):
                p = subprocess.run(["bash", "-c", SESSION_DIR, "-", LIB, "alpha", uid, "codex"], env=env, capture_output=True, text=True, timeout=60, check=False)
                self.assertEqual(p.returncode, 0, p.stderr[-600:])
                out[who] = os.path.relpath(p.stdout.strip(), ws)
            return out

    def test_another_agents_tree_is_its_own_with_or_without_the_unnamed_one(self):
        alone, beside = self.trees(["codex"]), self.trees(["claude", "codex"])
        self.assertEqual(alone, beside, "the same trees before and after the unnamed agent is installed")
        self.assertEqual(alone["owner"], os.path.join(".worktrees", "alpha", "u_0000000a-codex"), "the owner's is a worktree named for the agent, not the space's own tree")
        self.assertEqual(alone["other"], os.path.join(".worktrees", "alpha", "u_0000000b-codex"))
