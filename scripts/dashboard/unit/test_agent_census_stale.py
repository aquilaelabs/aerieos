"""A hello that takes its own census while one hello_step asked for is still
on its way lets that older one go: said after the job's own hello, it
put back what the job had just taken away (a removed GPU driver read as
waiting again until the next ten-minute hello)."""
import threading
import unittest

import agentpkg  # noqa: E402
agent = agentpkg.load("aerieos_agent_census_stale")
Agent = agent.module("agent").Agent


class Ctl:
    def __init__(self):
        self.said = []

    def call(self, verb, body, timeout=30):
        self.said.append(body["census"])
        return 503, {}                     # nothing after a refusal runs


class CensusStale(unittest.TestCase):
    def test_a_census_on_its_way_is_let_go_and_taken_again(self):
        a = Agent.__new__(Agent)
        a.ctl, a.state = Ctl(), {}
        a.hello_at, a.hello_said, a.census_asked = 0, True, True
        a.census_stale, a.census_next, a.census_thread = False, None, None
        a.running_ids = lambda: []
        a.keep_report = lambda: {}
        a.census_beating = lambda: {"driver": "absent"}
        # The seals a real node adds to its census are the machine's own
        # (a CI runner's node has them, a session's view does not).
        a.token_census = lambda: None
        gate = threading.Event()
        taken = iter([{"driver": "waiting"}, {"driver": "absent"}])

        def take():
            gate.wait(5)
            return next(taken)
        a.census_take = take
        self.assertIsNone(a.hello_step())            # the asked-for census starts beside the loop
        a.hello()                                    # the job's own hello, while it is on its way
        self.assertTrue(a.census_stale)
        gate.set()
        a.census_thread.join(5)
        self.assertIsNone(a.hello_step())            # the old one let go, a fresh one started
        a.census_thread.join(5)
        a.hello_step()
        self.assertEqual(a.ctl.said, [{"driver": "absent"}, {"driver": "absent"}])

    def test_the_controllers_repeated_ask_is_answered_by_the_census_on_its_way(self):
        # Asked once a minute of a node whose census takes longer than that,
        # each ask let the one on its way go: none was ever said.
        a = Agent.__new__(Agent)
        a.hello_at, a.census_asked, a.census_stale = 5.0, True, False
        a.hello_again("the controller asked for a fresh census", changed=False)
        self.assertFalse(a.census_stale)
        self.assertEqual(a.hello_at, 5.0, "nor is another hello asked for: this one answers it")
        a.hello_again("a job changed the machine")
        self.assertTrue(a.census_stale, "what changed the machine still takes it again")
        self.assertEqual(a.hello_at, 0)
        # With none on its way, the controller's ask starts one.
        a.hello_at, a.census_asked, a.census_stale = 5.0, False, False
        a.hello_again("the controller asked for a fresh census", changed=False)
        self.assertEqual((a.hello_at, a.census_stale), (0, False))



if __name__ == "__main__":
    unittest.main()
