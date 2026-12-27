"""A session whose trees are worktrees is told where they are.

The briefing is assembled on the controller, which names each repository of
a space by its own folder (/workspace/NAME) and says each is the session's
to write. Only the node knows which tree of each a session was given: every
session but its space's owner's first works in worktrees. Told the folders
alone, such a session read and wrote the owner's own trees. Its briefing
now ends with its own trees, and its launcher learns them before it writes
the briefing."""
import importlib.machinery
import importlib.util
import os
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.join(HERE, "..")


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


HOOK = load("bb_agent_hook_trees", os.path.join(DASH, "bb-agent-hook"))
WS = "/workspace"


class TreesSaid(unittest.TestCase):
    def said(self, *a):
        with mock.patch.dict(os.environ, {"WORKSPACE": WS}):
            return HOOK.trees_said(*a)

    def test_a_session_in_worktrees_is_told_each_tree_of_its_own(self):
        me = "u_0123abcd-gemini"
        got = self.said("alpha", f"{WS}/.worktrees/alpha/{me}", "site docs",
                        f"{WS}/.worktrees/site/{me} {WS}/.worktrees/docs/{me} ")
        self.assertTrue(got.startswith("## This session's own trees\n"))
        for line in (f"- alpha: {WS}/.worktrees/alpha/{me}", f"- site: {WS}/.worktrees/site/{me}", f"- docs: {WS}/.worktrees/docs/{me}"):
            self.assertIn(line + "\n", got)
        self.assertIn(f"not in the folders named above ({WS}/NAME)", got)
        self.assertIn("read them freely, and write, build, test and commit in yours", got)
        self.assertIn("change into its tree here, never into the folder of that name above", got)
        # A second session of one repository alone is told its one tree.
        got = self.said("alpha", f"{WS}/.worktrees/alpha/u_0123abcd-2", "", "")
        self.assertIn(f"- alpha: {WS}/.worktrees/alpha/u_0123abcd-2\n", got)
        # One whose worktree of a repository could not be made was handed
        # that repository's own folder, and is told that is what it has.
        got = self.said("alpha", f"{WS}/.worktrees/alpha/{me}", "site", f"{WS}/site ")
        self.assertIn(f"- site: {WS}/site (the space's own folder: this session has no other tree of it)", got)

    def test_the_owners_first_session_is_told_nothing_more(self):
        self.assertEqual(self.said("alpha", f"{WS}/alpha", "", ""), "")
        self.assertEqual(self.said("alpha", f"{WS}/alpha", "site docs", f"{WS}/site {WS}/docs "), "")
        self.assertEqual(self.said("alpha", f"{WS}/alpha/", "site", f"{WS}/site/"), "", "a slash at the end is the same folder")
        self.assertEqual(self.said("alpha", "", "", ""), "", "no tree known is nothing said")

    def test_the_launcher_learns_its_trees_before_it_writes_the_briefing(self):
        with open(os.path.join(DASH, "bb-tty"), encoding="utf-8") as f:
            text = f.read()
        flow = text[text.index("agent_session() {"):]
        flow = flow[:flow.index("\n}\n")]
        self.assertLess(flow.index("\n    agent_trees\n"), flow.index("\n    agent_briefing\n"),
                        "the briefing's last lines are the trees agent_trees made")
        body = text[text.index("agent_briefing() {"):]
        body = body[:body.index("\n}\n")]
        self.assertIn('bb-agent-hook" --trees-said "$proj" "${dir:-}" "${AERIE_WORKS:-}" "${AERIE_WORK_DIRS:-}"', body)
        self.assertLess(body.index("--trees-said"), body.index('printf \'%s\\n\' "$roadmap_block" > "$pref.new"'),
                        "said before the briefing is written to its file")


if __name__ == "__main__":
    unittest.main()
