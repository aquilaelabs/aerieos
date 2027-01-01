"""The slot a session starts in is the server's to pick: the lowest the
space's cap leaves free for the account, held from the answer so a second
ask a moment later (a second browser, a phone) gets another, though the
first start's session is in nobody's rows yet."""
import dataclasses
import os
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import server  # noqa: E402

CONV = "0123abcd-aaaa-bbbb-cccc-0123456789ab"


def row(slot, agent="claude", conv=""):
    name = server.tmux_name(server.agents.session_name(agent, "app", slot))
    return (agent, slot, {"name": name, "claude": {"conv": conv}})


class Take(unittest.TestCase):
    def setUp(self):
        self.rows = []
        self.cap = 3
        for target, name, value in (
                (server, "_SLOT_HOLDS", {}),
                (server, "AGENT_CONV", {}),
                (server, "my_agent_sessions", lambda project, uid: list(self.rows) if uid == "u_1" else []),
                (server.prefs, "get", lambda p: {"agent_slots": self.cap})):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def take(self, uid="u_1", agent="claude", conv="", project="app"):
        return server.slot_take(project, uid, agent, conv)

    def test_two_asks_a_moment_apart_get_two_slots(self):
        self.assertEqual(self.take(), ({"slot": 1}, 200))
        self.assertEqual(self.take(), ({"slot": 2}, 200), "the first start is in no row yet, and its slot is held")
        self.assertEqual(self.take(), ({"slot": 3}, 200))
        body, code = self.take()
        self.assertEqual(code, 409)
        self.assertIn("lets each person run 3 Claude sessions at once", body["error"])
        self.assertIn("0 of yours are running and 3 are starting", body["error"])

    def test_a_slot_that_runs_is_passed_over_and_the_lowest_free_is_taken(self):
        self.rows = [row(1), row(3)]
        self.assertEqual(self.take(), ({"slot": 2}, 200))
        body, code = self.take()
        self.assertEqual(code, 409, "one held and two running is the cap of three")
        self.assertIn("2 of yours are running and 1 is starting", body["error"])

    def test_a_hold_is_the_accounts_the_spaces_and_the_agents_own(self):
        self.assertEqual(self.take(), ({"slot": 1}, 200))
        self.assertEqual(self.take(uid="u_2"), ({"slot": 1}, 200), "another account's first slot is its own")
        self.assertEqual(self.take(project="other"), ({"slot": 1}, 200), "and another space's")
        other = next(i for i in server.agents.IDS if i != "claude")
        self.assertEqual(self.take(agent=other), ({"slot": 1}, 200), "and another agent's")
        self.assertEqual(server.slot_holds("u_1"),
                         sorted([{"project": "app", "agent": "claude", "slot": 1},
                                 {"project": "other", "agent": "claude", "slot": 1},
                                 {"project": "app", "agent": other, "slot": 1}],
                                key=lambda h: (h["project"], h["agent"], h["slot"])))
        self.assertEqual(server.slot_holds("u_2"), [{"project": "app", "agent": "claude", "slot": 1}])

    def test_a_hold_ends_by_itself(self):
        clock = [1000.0]
        with mock.patch.object(server.time, "monotonic", lambda: clock[0]):
            self.assertEqual(self.take(), ({"slot": 1}, 200))
            clock[0] += server.SLOT_HOLD_S - 1
            self.assertEqual(self.take(), ({"slot": 2}, 200))
            clock[0] += 2
            self.assertEqual(self.take(), ({"slot": 1}, 200), "the first hold is over, and nothing runs there")
            self.assertEqual([h["slot"] for h in server.slot_holds("u_1")], [1, 2])
            clock[0] += server.SLOT_HOLD_S
            self.assertEqual(server.slot_holds("u_1"), [])

    def test_a_slot_a_session_left_is_taken_again_at_once(self):
        self.rows = [row(1)]
        self.assertEqual(self.take(), ({"slot": 2}, 200))
        self.rows = []
        self.assertEqual(self.take(), ({"slot": 1}, 200), "the session in the first slot ended: the next start takes it")

    def test_a_session_ended_by_its_name_frees_its_slot_at_once(self):
        self.assertEqual(self.take(), ({"slot": 1}, 200))
        self.assertEqual(self.take(), ({"slot": 2}, 200))
        name = server.tmux_name(server.agents.session_name("claude", "app", 1))
        with mock.patch.object(server, "tmux_owner", lambda s: "u_1"):
            server.slot_hold_drop(name)
        self.assertEqual([h["slot"] for h in server.slot_holds("u_1")], [2])
        self.assertEqual(self.take(), ({"slot": 1}, 200))

    def test_many_asks_at_once_are_each_answered_their_own(self):
        self.cap = 9
        got, gate = [], threading.Barrier(9)

        def ask():
            gate.wait()
            got.append(self.take()[0].get("slot"))
        threads = [threading.Thread(target=ask) for _ in range(9)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(got), list(range(1, 10)))

    def test_a_resume_takes_the_lowest_free_and_one_running_elsewhere_is_refused(self):
        self.rows = [row(1)]
        self.assertEqual(self.take(conv=CONV), ({"slot": 2}, 200))
        self.rows = [row(1, conv=CONV)]
        server._SLOT_HOLDS.clear()
        body, code = self.take(conv=CONV)
        self.assertEqual(code, 409)
        self.assertIn("running in your Claude session", body["error"])
        self.assertEqual(server.slot_holds("u_1"), [], "a refused ask holds nothing")

    def test_a_conversation_that_stays_in_its_tree_is_answered_its_slot_alone(self):
        a = server.agents.get("claude")
        bound = dataclasses.replace(a, launch={**(a.launch or {}), "resume": {"args": ["--resume", "{id}"], "same_tree": True}})
        with mock.patch.object(server.agents, "get", lambda i: bound if i == "claude" else None), \
                mock.patch.object(server.agents, "of_arg", lambda arg: (bound, str(arg)[len(bound.arg):])), \
                mock.patch.object(server.transcripts, "slot_of", lambda uid, project, sid, agent: 2 if sid == CONV else 0):
            self.assertEqual(self.take(conv=CONV), ({"slot": 2}, 200), "where it was recorded, though the first is free")
            body, code = self.take(conv=CONV)
            self.assertEqual(code, 409, "and never anywhere else while that slot is taken")
            self.assertIn("only where it was recorded", body["error"])
            self.assertEqual(self.take(), ({"slot": 1}, 200), "a new conversation still takes the lowest free")

    def test_what_is_not_an_agent_or_a_conversation_is_refused(self):
        self.assertEqual(self.take(agent="nobody")[1], 400)
        self.assertEqual(self.take(conv="../../etc")[1], 400)
        self.assertEqual(server.slot_holds("u_1"), [])


if __name__ == "__main__":
    unittest.main()
