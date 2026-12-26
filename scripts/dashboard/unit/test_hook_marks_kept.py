"""What the hooks leave for the next session is kept where every view of
the account keeps it.

A session's view covers the cache with a folder of its own and keeps only
the account's, the space's and the machine's parts of it. The hooks' marks
(which space a conversation belongs to, that its briefing was handed over)
were beside those, so they went with their session and no other session
ever saw one: a conversation that one space's session had stamped was
unknown to another space's, which the guard of 22 Dec was for, and a
resumed conversation got its whole briefing again at every start."""
import importlib.machinery
import importlib.util
import os
import shutil
import tempfile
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


HOOK = load("bb_agent_hook_marks", os.path.join(DASH, "bb-agent-hook"))
ME = "u_0123abcd"
SID = "0f12bf90-751e-49e9-b5bd-8f50d1b5eaae"


class Marks(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        self.u = HOOK.product.found(os.path.join(self.home, ".cache"), "{slug}/u")

    def env(self, **more):
        return mock.patch.dict(os.environ, {"HOME": self.home, "AERIE_AGENT_WHO": ME, **more})

    def test_an_accounts_marks_are_in_its_own_part_of_the_cache(self):
        os.makedirs(os.path.join(self.u, ME, "account"))
        with self.env():
            self.assertEqual(HOOK.marks_dir(), os.path.join(self.u, ME, "account", "turns"))
            self.assertTrue(HOOK.mark_write("gemini", SID, "brief", "1"))
            self.assertEqual(HOOK.mark_read("gemini", SID, "brief"), "1")
        self.assertTrue(os.path.isfile(os.path.join(self.u, ME, "account", "turns", f"gemini-{SID}.brief")))
        # Another account's session on the same machine has its own.
        os.makedirs(os.path.join(self.u, "u_9999ffff", "account"))
        with self.env(AERIE_AGENT_WHO="u_9999ffff"):
            self.assertIsNone(HOOK.mark_read("gemini", SID, "brief"))

    def test_a_conversation_one_spaces_session_stamped_is_known_to_anothers(self):
        os.makedirs(os.path.join(self.u, ME, "account"))
        ws = os.path.join(self.home, "workspace")
        with self.env(WORKSPACE=ws, AERIE_TREE=f"{ws}/alpha", AERIE_WORKS=""):
            self.assertEqual(HOOK.elsewhere("gemini", SID, "alpha"), "", "the first to hear of it stamps it")
        # A session of another space, in a view of its own: what it sees of
        # the cache is what a view keeps, the account's part among it.
        with self.env(WORKSPACE=ws, AERIE_TREE=f"{ws}/beta", AERIE_WORKS=""):
            said = HOOK.elsewhere("gemini", SID, "beta")
        self.assertIn("This conversation belongs to the session on alpha", said)
        # Within one space, between its trees, it moves as a resume does.
        with self.env(WORKSPACE=ws, AERIE_TREE=f"{ws}/.worktrees/alpha/{ME}-gemini", AERIE_WORKS=""):
            self.assertEqual(HOOK.elsewhere("gemini", SID, "alpha"), "")

    def test_where_no_accounts_part_is_there_they_are_under_the_cache_as_before(self):
        with self.env():
            self.assertEqual(HOOK.marks_dir(), HOOK.product.found(os.path.join(self.home, ".cache"), "{slug}/turns"))
        with self.env(AERIE_AGENT_WHO="../../etc"):
            os.makedirs(os.path.join(self.u, ME, "account"))
            self.assertEqual(HOOK.marks_dir(), HOOK.product.found(os.path.join(self.home, ".cache"), "{slug}/turns"),
                             "a name that is no account's names no folder")

    def test_the_launcher_makes_the_accounts_part_before_the_view_is(self):
        with open(os.path.join(DASH, "bb-tty"), encoding="utf-8") as f:
            text = f.read()
        body = text[text.index("agent_project_env() {"):]
        body = body[:body.index("\n}\n")]
        self.assertIn('mine="${mine%/project/*}/account"', body)
        self.assertIn('mkdir -p "$mine"', body)
        # ...and the view keeps that folder (bb-session plan).
        with open(os.path.join(DASH, "..", "..", "nodes", "bb-session"), encoding="utf-8") as f:
            self.assertIn('(f"u/{account}/account", "machine")', f.read())


if __name__ == "__main__":
    unittest.main()
