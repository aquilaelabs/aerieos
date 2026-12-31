"""Which conversation each agent session is in is known from its start,
where it resumes one, kept across a controller restart, and dropped when
the session ends: so a conversation live in one slot is never started a
second time in another in the window before its first prompt, or after
an update."""
import dataclasses
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import server  # noqa: E402

ANN = {"name": "ann", "uid": "u_1"}
NODE = {"where": "node", "id": "n_1", "name": "box", "host": "10.0.0.2", "screen": 7682, "term": True}


class Asker:
    _term_refused = server.Handler._term_refused
    _claude_held = server.Handler._claude_held

    def _who(self):
        return ANN


class Known(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        for target, name, value in (
                (server, "STATE", self.tmp),
                (server, "AGENT_CONV", {}),
                (server.users, "uid_of", lambda me: me["uid"]),
                (server.users, "git_ready", lambda me, want="": True),
                (server.held, "is_held", lambda: False),
                (server.mapping, "held", lambda p: ""),
                (server, "session_target", lambda *a, **k: NODE),
                (server.nodeagents, "start_hold", lambda *a, **k: ""),
                (server, "my_agent_sessions", lambda project, uid: []),
                (server.prefs, "get", lambda p: {})):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def key(self, agent="claude", slot=1):
        return ("u_1", server.tmux_name(server.agents.session_name(agent, "app", slot)))

    def test_a_start_that_resumes_names_its_conversation_and_a_fresh_one_clears_it(self):
        held = Asker()._claude_held("?arg=claude%3Aapp%3Ar%3A0123abcd-aaaa-bbbb-cccc-0123456789ab%3As%3A2", me=ANN)
        self.assertEqual(held, "")
        self.assertEqual(server.AGENT_CONV.get(self.key(slot=2)), "0123abcd-aaaa-bbbb-cccc-0123456789ab")
        held = Asker()._claude_held("?arg=claude%3Aapp%3As%3A2", me=ANN)
        self.assertEqual(held, "")
        self.assertNotIn(self.key(slot=2), server.AGENT_CONV, "a fresh start under the name is in no conversation")

    def test_a_tab_opened_onto_a_running_session_leaves_its_conversation(self):
        # The argument that starts a session is the one a tab opens it
        # again with (a page loaded again, a second device): asked of a
        # session that runs, it changes nothing of what its prompts said.
        server.agent_conv_set("app", "u_1", "claude", 2, "0123abcd-aaaa-bbbb-cccc-0123456789ab")
        running = [("claude", 2, {"claude": {"conv": "0123abcd-aaaa-bbbb-cccc-0123456789ab"}})]
        with mock.patch.object(server, "my_agent_sessions", lambda project, uid: running):
            self.assertEqual(Asker()._claude_held("?arg=claude%3Aapp%3As%3A2", me=ANN), "")
            self.assertEqual(server.AGENT_CONV.get(self.key(slot=2)), "0123abcd-aaaa-bbbb-cccc-0123456789ab",
                             "a fresh-start argument asked of a running session cleared what it is in")
            # ...and a tab that began as a resume of another conversation,
            # opened again after the session moved on, does not put the old one back.
            older = "99999999-aaaa-bbbb-cccc-0123456789ab"
            with mock.patch.object(server.transcripts, "slot_of", lambda *a, **k: 2):
                self.assertEqual(Asker()._claude_held(f"?arg=claude%3Aapp%3Ar%3A{older}%3As%3A2", me=ANN), "")
            self.assertEqual(server.AGENT_CONV.get(self.key(slot=2)), "0123abcd-aaaa-bbbb-cccc-0123456789ab")
        # With nothing running in the slot it is a start, as before.
        self.assertEqual(Asker()._claude_held("?arg=claude%3Aapp%3As%3A2", me=ANN), "")
        self.assertNotIn(self.key(slot=2), server.AGENT_CONV)

    def test_what_is_known_outlives_a_restart(self):
        server.agent_conv_set("app", "u_1", "codex", 1, "abc-123")
        self.assertTrue((self.tmp / server.AGENT_CONV_FILE).is_file())
        server.AGENT_CONV.clear()
        server.agent_conv_load()
        self.assertEqual(server.AGENT_CONV.get(self.key("codex")), "abc-123")
        # ...and an entry the file holds that is not a conversation id is left out.
        (self.tmp / server.AGENT_CONV_FILE).write_text('[["u_1", "x", "../etc"], ["u_2", "codex-app", "ok-1"], 7]')
        server.AGENT_CONV.clear()
        server.agent_conv_load()
        self.assertEqual(server.AGENT_CONV, {("u_2", "codex-app"): "ok-1"})

    def test_a_session_ended_drops_its_conversation(self):
        # Another account's session carries its prefix, the owner's none:
        # a bare name ended is the owner's record gone, as the rows read
        # it, where it outlived every session the owner ended.
        server.agent_conv_set("app", "u_0a1b2c3d", "codex", 1, "abc-123")
        server.agent_conv_set("app", "u_owner", "codex", 2, "abc-456")
        name = server.tmux_name(server.agents.session_name("codex", "app", 1))
        with mock.patch.object(server.users, "owner_uid", lambda: "u_owner"):
            server.agent_conv_drop("u_0a1b2c3d~" + name)
            self.assertEqual(server.AGENT_CONV, {("u_owner", name + "~2"): "abc-456"})
            server.agent_conv_drop(name + "~2")
        self.assertEqual(server.AGENT_CONV, {})
        self.assertEqual(Path(self.tmp / server.AGENT_CONV_FILE).read_text().strip(), "[]")

    def test_a_resume_of_a_conversation_running_in_another_slot_is_refused(self):
        server.agent_conv_set("app", "u_1", "claude", 1, "0123abcd-aaaa-bbbb-cccc-0123456789ab")
        name = server.tmux_name(server.agents.session_name("claude", "app", 1))
        rows = [("claude", 1, {"name": name, "claude": {"conv": "0123abcd-aaaa-bbbb-cccc-0123456789ab"}})]
        with mock.patch.object(server, "my_agent_sessions", lambda project, uid: rows):
            why = server.slot_held("app", "u_1", "claude:app:r:0123abcd-aaaa-bbbb-cccc-0123456789ab:s:2")
        self.assertIn("running in your Claude session", why)


    def test_a_conversation_that_stays_in_its_tree_is_resumed_in_its_slot_alone(self):
        conv = "0123abcd-aaaa-bbbb-cccc-0123456789ab"
        a = server.agents.get("claude")
        bound = dataclasses.replace(a, launch={**(a.launch or {}), "resume": {"args": ["--resume", "{id}"], "same_tree": True}})
        with mock.patch.object(server.agents, "of_arg", lambda arg: (bound, str(arg)[len(bound.arg):])), \
                mock.patch.object(server.transcripts, "slot_of", lambda uid, project, sid, agent: 1 if sid == conv else 0):
            self.assertIn("only where it was recorded", server.slot_held("app", "u_1", f"claude:app:r:{conv}:s:2"))
            self.assertEqual(server.slot_held("app", "u_1", f"claude:app:r:{conv}:s:1"), "")
        # ...and an agent that says no such thing resumes in any slot.
        with mock.patch.object(server.transcripts, "slot_of", lambda *a: 1):
            self.assertEqual(server.slot_held("app", "u_1", f"claude:app:r:{conv}:s:2"), "")

if __name__ == "__main__":
    unittest.main()
