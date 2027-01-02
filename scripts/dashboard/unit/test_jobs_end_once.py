"""A job ends once (nodes.py): where this side fails one as lost, or an
update as never finding its node quiet, the write holds only while the
row is still as it was read, so an end that landed in between stands and
its hook is not run a second time."""
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import nodes  # noqa: E402
from test_update_gate import Gate  # noqa: E402


class EndOnce(Gate):
    def setUp(self):
        super().setUp()
        self.lost = []
        was = nodes._lost_done
        nodes._lost_done = self.lost.append
        self.addCleanup(setattr, nodes, "_lost_done", was)

    def quiet_agent(self):
        """The node's agent last seen long ago, and this process started before that."""
        nodes._exec("UPDATE nodes SET agent = ? WHERE id = ?", ('{"last_seen": 1}', self.n))
        boot = mock.patch.object(nodes, "_BOOT", 1)
        boot.start()
        self.addCleanup(boot.stop)

    def meanwhile(self, name, sql):
        """`sql` run the first time nodes.NAME is called: what lands between a read and its write."""
        real, done = getattr(nodes, name), []

        def first(*a, **k):
            if not done:
                done.append(1)
                nodes._exec(sql)
            return real(*a, **k)
        p = mock.patch.object(nodes, name, first)
        p.start()
        self.addCleanup(p.stop)

    def test_a_job_on_a_quiet_node_is_lost(self):
        self.quiet_agent()
        self.job("r1", "build", state="running")
        self.assertEqual(nodes.jobs_lost(), 1)
        self.assertEqual((self.state("r1")["state"], self.lost), ("failed", ["r1"]))

    def test_a_result_that_landed_first_is_not_written_over_as_lost(self):
        self.quiet_agent()
        self.job("r1", "build", state="running")
        self.meanwhile("node", "UPDATE jobs SET state = 'succeeded', ended = 5, error = '' WHERE id = 'r1'")
        self.assertEqual(nodes.jobs_lost(), 0)
        self.assertEqual((self.state("r1")["state"], self.state("r1")["error"] or "", self.lost), ("succeeded", "", []))

    def test_a_restarted_agents_job_is_lost_unless_it_ended_first(self):
        self.job("r1", "build", state="running")
        self.job("r2", "build", state="running")
        self.meanwhile("job", "UPDATE jobs SET state = 'succeeded', ended = 5 WHERE id IN ('r1', 'r2')")
        nodes.jobs_reconcile(self.n, [])
        self.assertEqual(({self.state(j)["state"] for j in ("r1", "r2")}, self.lost), ({"succeeded"}, []))
        self.job("r3", "build", state="assigned")
        nodes.jobs_reconcile(self.n, [])
        self.assertEqual((self.state("r3")["state"], self.state("r3")["error"], self.lost),
                         ("failed", "lost: the agent restarted without it", ["r3"]))

    def test_a_job_just_handed_out_is_not_lost_to_a_hello_said_before_it_arrived(self):
        self.job("r1", "build")
        got = nodes.job_next(self.n, 0)
        self.assertEqual((got["id"], got["state"]), ("r1", "assigned"))
        # The hello lists what the agent held before the poll's answer reached it.
        nodes.jobs_reconcile(self.n, [])
        self.assertEqual((self.state("r1")["state"], self.state("r1")["error"] or "", self.lost), ("assigned", "", []))
        # The agent has it now, and a hello that names it leaves it alone.
        nodes.jobs_reconcile(self.n, ["r1"])
        self.assertEqual((self.state("r1")["state"], self.lost), ("assigned", []))
        # One handed out longer ago that the agent still does not name is lost, as before.
        nodes._exec("UPDATE jobs SET started = ? WHERE id = 'r1'", (int(time.time()) - nodes.HANDED_S - 1,))
        nodes.jobs_reconcile(self.n, [])
        self.assertEqual((self.state("r1")["state"], self.state("r1")["error"], self.lost),
                         ("failed", "lost: the agent restarted without it", ["r1"]))

    def test_nor_is_one_the_agent_has_started_by_the_time_that_hello_is_read(self):
        self.job("r1", "self-update")
        self.assertEqual(nodes.job_next(self.n, 0)["id"], "r1")
        # The job's first line came in before the slow hello was read.
        nodes._exec("UPDATE jobs SET state = 'running' WHERE id = 'r1'")
        nodes.jobs_reconcile(self.n, [])
        self.assertEqual((self.state("r1")["state"], self.state("r1")["error"] or "", self.lost), ("running", "", []))
        # An agent that did restart without it says so again at its next hello.
        nodes._exec("UPDATE jobs SET started = ? WHERE id = 'r1'", (int(time.time()) - nodes.HANDED_S - 1,))
        nodes.jobs_reconcile(self.n, [])
        self.assertEqual((self.state("r1")["state"], self.state("r1")["error"], self.lost),
                         ("failed", "lost: the agent restarted without it", ["r1"]))

    def test_an_update_canceled_first_is_not_failed_for_waiting(self):
        self.job("r1", "build", state="running")
        self.job("u1", "self-update", ago=nodes.UPDATE_QUIET_S + 5)
        real = nodes._rows

        def rows(q, *a):
            if "GROUP BY type" in q:
                nodes._exec("UPDATE jobs SET state = 'canceled', ended = ?, error = 'canceled before it started' WHERE id = 'u1'", (int(time.time()),))
            return real(q, *a)
        with mock.patch.object(nodes, "_rows", rows):
            self.assertIsNone(nodes._update_gate(self.n))
        self.assertEqual((self.state("u1")["state"], self.state("u1")["error"]), ("canceled", "canceled before it started"))


if __name__ == "__main__":
    unittest.main()
