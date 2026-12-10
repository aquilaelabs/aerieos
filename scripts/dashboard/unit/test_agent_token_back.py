"""The token before the last rotation tried when the controller does not
know the newest: written to node.json first, taken for the next
call, once per rotation, and nothing to go back to without a rotation."""
import contextlib
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "agent"))
from aerieos_agent import agent as agentmod  # noqa: E402


class Ctl:
    def __init__(self, token):
        self.token = token


def bare(token, prev=None):
    a = agentmod.Agent.__new__(agentmod.Agent)
    a.state = {"token": token, "node_id": "n_1"}
    a.ctl = Ctl(token)
    if prev is not None:
        a.prev_token = (prev, 0.0)
    return a


class TokenBack(unittest.TestCase):
    def test_the_token_before_is_taken_once(self):
        a, kept = bare("bbn_new", "bbn_old"), []
        with mock.patch.object(agentmod, "save_state", kept.append), mock.patch.object(agentmod, "log"):
            self.assertTrue(a.token_back())
            self.assertEqual(kept[-1]["token"], "bbn_old", "written before it is used")
            self.assertEqual((a.state["token"], a.ctl.token), ("bbn_old", "bbn_old"))
            self.assertFalse(a.token_back(), "once per rotation: the second refusal is a real one")

    def test_nothing_to_go_back_to_without_a_rotation(self):
        a = bare("bbn_only")
        with mock.patch.object(agentmod, "save_state"), mock.patch.object(agentmod, "log"):
            self.assertFalse(a.token_back())
        a = bare("bbn_same", "bbn_same")
        with mock.patch.object(agentmod, "save_state"), mock.patch.object(agentmod, "log"):
            self.assertFalse(a.token_back())

    def test_the_newest_is_kept_ahead_of_the_one_gone_back_to(self):
        # A move's new home refused the newest (it had not issued it),
        # the node went back a token and was taken back there; the old home,
        # running again, holds the newest live and the one before retired.
        a = bare("bbn_x", "bbn_w")
        a.state["past_tokens"] = [["bbn_w", 2000000000], ["bbn_v", 1999999999]]
        with mock.patch.object(agentmod, "save_state"), mock.patch.object(agentmod, "log"):
            self.assertTrue(a.token_back())
            self.assertEqual([p[0] for p in a.state["past_tokens"]], ["bbn_x", "bbn_w", "bbn_v"])
            a.take_token("bbn_s1")
            a.take_token("bbn_s2")
        self.assertEqual([p[0] for p in a.state["past_tokens"]], ["bbn_s1", "bbn_x", "bbn_w", "bbn_v"],
                         "the token gone back to keeps its place behind the newer one, offered after it")

    def test_a_write_that_fails_keeps_the_newest(self):
        a = bare("bbn_new", "bbn_old")
        with mock.patch.object(agentmod, "save_state", side_effect=OSError(30, "read-only")), mock.patch.object(agentmod, "log"):
            self.assertFalse(a.token_back())
        self.assertEqual(a.state["token"], "bbn_new")




class Recovered(unittest.TestCase):
    """A controller restored from a backup: the node
    keeps a month of its tokens, newest first, and offers them a chunk a call
    until the controller answers with a fresh one."""
    def test_each_rotation_keeps_the_one_before_and_a_month_alone(self):
        a = bare("bbn_1")
        a.state["past_tokens"] = [["bbn_ancient", 1]]
        with mock.patch.object(agentmod, "save_state"), mock.patch.object(agentmod, "log"):
            a.take_token("bbn_2")
            a.take_token("bbn_3")
        self.assertEqual([p[0] for p in a.state["past_tokens"]], ["bbn_2", "bbn_1"], "newest first, the month's alone")

    def test_the_past_is_offered_a_chunk_a_call_until_one_is_taken(self):
        a = bare("bbn_newest")
        a.state["past_tokens"] = [[f"bbn_{i}", 2000000000] for i in range(450)]
        calls = []

        def call(verb, body, timeout=30):
            calls.append((verb, len(body["tokens"]), body["node"]))
            return (200, {"ok": True, "token": "bbn_fresh"}) if len(calls) == 3 else (401, {"error": "unknown token"})
        a.ctl.call = call
        with mock.patch.object(agentmod, "save_state"), mock.patch.object(agentmod, "log"):
            self.assertTrue(a.recover_token())
        self.assertEqual(calls, [("recover", 200, "n_1"), ("recover", 200, "n_1"), ("recover", 50, "n_1")])
        self.assertEqual(a.state["token"], "bbn_fresh")
        a.ctl.call = lambda *x, **k: (0, {"error": "no answer"})
        with mock.patch.object(agentmod, "save_state"), mock.patch.object(agentmod, "log"):
            self.assertFalse(a.recover_token(), "no answer is not a refusal: tried again later")

class OneHelloAtATime(unittest.TestCase):
    """A hello is said on job threads beside the loop's. Each is one at a
    time from its call to the token it answers being taken, so the token
    this node holds is always the last one the controller handed out."""

    def test_two_hellos_never_cross(self):
        import threading
        import time

        class Controller:
            """Hands out a token a hello and retires the one before, as the
            controller does; slow to answer the first caller, so an
            unserialized second would be answered first."""

            def __init__(self):
                self.token, self.n, self.inside, self.crossed = "bbn_0", 0, 0, False
                self.gate = threading.Lock()

            def call(self, verb, body=None, timeout=30):
                with self.gate:
                    self.inside += 1
                    self.crossed = self.crossed or self.inside > 1
                    self.n += 1
                    mine, n = f"bbn_{self.n}", self.n
                time.sleep(0.15 if n == 1 else 0)
                with self.gate:
                    self.inside -= 1
                return 200, {"token": mine}

        a = bare("bbn_0")
        a.ctl = ctl = Controller()
        a.census_beating = lambda: {}
        a.token_census = lambda: None
        a.running_ids = lambda: []
        a.keep_report = lambda: {}
        took = []
        real = a.take_token
        a.take_token = lambda new: (took.append(new), real(new))[1]

        def hello():
            # What follows the token in a hello is the agent's whole start; a
            # stand-in agent has none of it, and the token is taken before it.
            with contextlib.suppress(Exception):
                a.hello()
        with mock.patch.object(agentmod, "save_state"), mock.patch.object(agentmod, "log"), \
                mock.patch.object(agentmod, "own_digest", lambda: ""), mock.patch.object(agentmod, "back_note", lambda: None):
            ts = [threading.Thread(target=hello) for _ in range(2)]
            ts[0].start()
            time.sleep(0.03)
            ts[1].start()
            for t in ts:
                t.join(10)
        self.assertFalse(ctl.crossed, "the second hello waited for the first")
        self.assertEqual(took, ["bbn_1", "bbn_2"])
        self.assertEqual((a.state["token"], a.ctl.token), ("bbn_2", "bbn_2"), "the last one handed out is the one held")

    def test_going_back_and_being_taken_back_wait_for_a_hello(self):
        a = bare("bbn_new", "bbn_old")
        with mock.patch.object(agentmod, "save_state"), mock.patch.object(agentmod, "log"):
            self.assertTrue(agentmod.Agent.token_lock.acquire(False))
            try:
                import threading
                done = []
                t = threading.Thread(target=lambda: done.append(a.token_back()))
                t.start()
                t.join(0.2)
                self.assertEqual(done, [], "held while a hello has the token")
            finally:
                agentmod.Agent.token_lock.release()
            t.join(10)
            self.assertEqual(done, [True])


if __name__ == "__main__":
    unittest.main()
