"""A node's Reboot and Shut down are an orderly stop: from the press the node
is handed nothing new and what it is running is waited for, Go now ends the
wait, a forced shut down waits for nothing, and a paused node still takes
its own. Disable is Pause, one state stored as draining."""
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import nodes  # noqa: E402


class Power(unittest.TestCase):
    def setUp(self):
        nodes.configure(state=tempfile.mkdtemp())
        mint = nodes.enroll_mint("user:test", "box")
        nodes.enroll(nodes.authenticate(mint["token"]), {"cpu": 2, "mem_mb": 4096, "arch": "x86_64", "system": "linux",
                                                         "sandbox": True, "administers": True, "session": {"up": True, "user": "b"}},
                     "box.lan", user="bb")
        self.nid = mint["id"]
        for name, stand in (("_reachable", lambda n, also="": ""),):
            p = mock.patch.object(nodes, name, stand)
            p.start()
            self.addCleanup(p.stop)

    def job(self, jid, type, state):
        nodes._exec("INSERT INTO jobs (id, type, project, requested_by, placement, source, spec, outputs, "
                    "state, node, queued) VALUES (?, ?, '', 'test', '{}', '{}', '{}', '[]', ?, ?, ?)",
                    (jid, type, state, self.nid, int(time.time())))

    def next(self):
        return nodes._job_next_scan(self.nid, "node")

    def test_it_waits_for_what_is_running_and_hands_the_node_nothing_new(self):
        self.job("j_build", "exec", "running")
        r = nodes.node_power("user:ada", self.nid, "reboot")
        self.assertTrue(r.get("ok"), r)
        self.job("j_new", "exec", "queued")
        self.assertIsNone(self.next(), "neither the reboot nor the new job while one runs")
        pend = nodes.power_pending(self.nid)
        self.assertEqual((pend["what"], pend["state"], pend["waiting"]), ("reboot", "waiting", ["1 exec"]))
        self.assertIn("already on its way", nodes.node_power("user:ada", self.nid, "poweroff")["error"])
        nodes._exec("UPDATE jobs SET state = 'succeeded' WHERE id = 'j_build'")
        got = self.next()
        self.assertEqual((got["id"], (got.get("spec") or {}).get("apply")), (r["job"], "reboot"), "the node quiet: the reboot, before the job queued after it")

    def test_between_its_job_ending_and_the_machine_going_it_is_still_on_its_way(self):
        # The agent says the job done a few seconds before the machine goes:
        # the row had no power job and a node that still answered.
        nodes.heartbeat(self.nid, {}, "box.lan")
        r = nodes.node_power("user:ada", self.nid, "reboot")
        ended = int(time.time())
        nodes._exec("UPDATE jobs SET state = 'succeeded', ended = ? WHERE id = ?", (ended, r["job"]))
        nodes._exec("UPDATE nodes SET reported = json_set(reported, '$.at', ?) WHERE id = ?", (ended - 30, self.nid))
        pend = nodes.power_pending(self.nid)
        self.assertEqual((pend["what"], pend["state"]), ("reboot", "gone"))
        row = next(n for n in nodes._node_list() if n["id"] == self.nid)
        self.assertEqual(row["going"], {"what": "reboot", "since": ended})
        # Back: its agent said hello after the job.
        nodes._exec("UPDATE nodes SET reported = json_set(reported, '$.at', ?) WHERE id = ?", (ended + 40, self.nid))
        self.assertIsNone(nodes.power_pending(self.nid))
        # ...or never back: after a while its row is its own again.
        nodes._exec("UPDATE nodes SET reported = json_set(reported, '$.at', ?) WHERE id = ?", (ended - 30, self.nid))
        n = nodes._node(self.nid)
        self.assertIsNone(nodes.power_gone(n, now=ended + nodes.POWER_GONE_S["reboot"] + 1))
        # A shut down is over once the machine has gone quiet.
        self.assertEqual(nodes.power_gone(dict(n, live=True), {"what": "poweroff", "state": "succeeded", "ended": ended})["what"], "poweroff")
        self.assertIsNone(nodes.power_gone(dict(n, live=False), {"what": "poweroff", "state": "succeeded", "ended": ended}))
        self.assertIsNone(nodes.power_gone(dict(n, live=True), {"what": "poweroff", "state": "failed", "ended": ended}))

    def test_go_now_ends_the_wait(self):
        self.job("j_build", "exec", "running")
        r = nodes.node_power("user:ada", self.nid, "poweroff")
        self.assertIsNone(self.next())
        self.assertTrue(nodes.node_power_now("user:ada", self.nid).get("ok"))
        self.assertEqual(self.next()["id"], r["job"])
        self.assertIn("nothing on box is waiting", nodes.node_power_now("user:ada", self.nid)["error"])

    def test_a_forced_shut_down_waits_for_nothing_and_takes_the_place_of_one_waiting(self):
        self.job("j_build", "exec", "running")
        waiting = nodes.node_power("user:ada", self.nid, "reboot")
        self.assertIn("only a shut down", nodes.node_power("user:ada", self.nid, "reboot", force=True)["error"])
        r = nodes.node_power("user:ada", self.nid, "poweroff", force=True)
        self.assertTrue(r.get("ok"), r)
        got = self.next()
        self.assertEqual(got["id"], r["job"])
        self.assertTrue(got["spec"]["config"]["force"])
        left = {j["id"]: j["state"] for j in nodes.jobs_for(node_id=self.nid, n=10)}
        self.assertNotEqual(left.get(waiting["job"]), "queued", "the reboot that was waiting does not go after it")

    def test_a_paused_node_takes_its_own_reboot_and_nothing_else(self):
        self.assertTrue(nodes.node_state("user:ada", self.nid, "draining").get("ok"))
        self.job("j_new", "exec", "queued")
        self.assertIsNone(self.next())
        r = nodes.node_power("user:ada", self.nid, "reboot")
        self.assertEqual(self.next()["id"], r["job"])
        self.assertEqual(nodes.node(self.nid)["state"], "draining", "and it is still paused when it is back")

    def test_disable_is_pause(self):
        self.assertTrue(nodes.node_state("user:ada", self.nid, "disabled").get("ok"))
        self.assertEqual(nodes.node(self.nid)["state"], "draining")
        self.assertIn("online, draining or retired", nodes.node_state("user:ada", self.nid, "asleep")["error"])

    def test_the_migration_pauses_a_node_stored_as_disabled(self):
        nodes._exec("UPDATE nodes SET state = 'disabled' WHERE id = ?", (self.nid,))
        mig = [f for f in os.listdir(os.path.join(HERE, "..", "statemigrations")) if f.endswith("_a_disabled_node_is_paused.sql")]
        self.assertEqual(len(mig), 1)
        with open(os.path.join(HERE, "..", "statemigrations", mig[0]), encoding="utf-8") as f:
            sql = "\n".join(ln for ln in f.read().splitlines() if not ln.startswith("--"))
        nodes._exec(sql.strip().rstrip(";"))
        self.assertEqual(nodes.node(self.nid)["state"], "draining")
        self.assertIsNotNone(json.dumps(nodes.node(self.nid)["state"]))


if __name__ == "__main__":
    unittest.main()
