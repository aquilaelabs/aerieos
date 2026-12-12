"""What a node sends is held before it is kept (nodes.py): a number that
is not one (NaN, an infinity) never reaches a row or a chart, since a
browser refuses the whole answer that carries one; and a job that ended
takes no more of its log, but for one this side called lost."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import nodes  # noqa: E402

NAN, INF = float("nan"), float("inf")


def strict(v):
    """As a browser reads it: NaN and Infinity are not JSON."""
    return json.loads(json.dumps(v, allow_nan=False))


class Numbers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        nodes.configure(state=self.tmp)
        mint = nodes.enroll_mint("user:test", "box")
        self.census = {"cpu": 2, "mem_mb": 4096, "arch": "x86_64", "system": "linux", "session": {"up": True, "user": "b"}}
        nodes.enroll(nodes.authenticate(mint["token"]), self.census, "10.0.0.5", user="bb")
        self.nid = mint["id"]
        nodes._samples.pop(self.nid, None)
        nodes._ctr_samples.pop(self.nid, None)

    def test_a_heartbeat_with_numbers_that_are_not_is_kept_without_them(self):
        nodes.heartbeat(self.nid, {"cpu_pct": NAN, "load1": INF, "mem_used_mb": -INF, "mem_mb": 4000,
                                   "gpu_pct": NAN, "gpu_mem_used_mb": INF, "gpu_mem_mb": 8192,
                                   "cores": INF, "gpu_procs": NAN, "kinds": {"build": INF, "test": NAN},
                                   "gpu_mem_kinds": {"build": INF},
                                   "ctr_stats": {"web-1": [NAN, INF], "db-1": [5, 10]}}, "10.0.0.5")
        n = nodes.node(self.nid)
        sample = n["reported"]["sample"]
        self.assertEqual((sample["cpu_pct"], sample["load1"], sample["mem_used_mb"], sample["mem_mb"]), (0.0, 0.0, 0.0, 4000.0))
        self.assertEqual(strict(n)["id"], self.nid)
        self.assertTrue(strict(nodes.spark_of(self.nid)))
        self.assertEqual(strict(nodes.ctr_spark(self.nid)).get("db-1", [[0, 0, 0]])[-1][1:], [5.0, 10.0])
        self.assertTrue(strict(nodes._samples[self.nid]))

    def test_a_census_with_numbers_that_are_not_is_kept_without_them(self):
        self.assertEqual(nodes._finite({"a": NAN, "b": [1.5, INF, {"c": -INF, "d": "NaN", "e": 7}], "f": True}),
                         {"a": None, "b": [1.5, None, {"c": None, "d": "NaN", "e": 7}], "f": True})
        census = dict(self.census, cpu=NAN, mem_mb=INF, disks=[{"name": "sda", "size": INF, "smart": {"temp_c": NAN}}],
                      gpu={"mem_mb": INF, "name": "card"})
        r = nodes.hello(self.nid, census, "10.0.0.5", version="0.1.1", digest="d")
        self.assertNotIn("error", r, r)
        self.assertEqual(strict(nodes.node(self.nid))["id"], self.nid)
        self.assertTrue(strict(nodes._census(census)))


class EndedJob(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        nodes.configure(state=self.tmp)
        self.n = nodes.LOCAL

    def job(self, jid, state, error=""):
        nodes._exec("INSERT INTO jobs (id, type, project, requested_by, placement, source, spec, outputs, "
                    "state, node, queued, ended, error) VALUES (?, 'exec', 'p', 'test', '{}', '{}', '{}', '[]', ?, ?, ?, ?, ?)",
                    (jid, state, self.n, int(time.time()), None if state in ("assigned", "running") else int(time.time()), error))

    def lines(self, jid):
        return [r["chunk"] for r in nodes._rows("SELECT chunk FROM job_logs WHERE job_id = ? ORDER BY seq", (jid,))]

    def test_only_a_job_still_the_nodes_takes_its_log(self):
        for jid, state, error, kept in (("ja", "assigned", "", True), ("jr", "running", "", True),
                                        ("js", "succeeded", "", False), ("jf", "failed", "exit 1", False),
                                        ("jc", "canceled", "", False), ("jq", "queued", "", False),
                                        ("jl", "failed", "node lost: the agent stopped answering", True),
                                        ("jt", "failed", "lost: the agent restarted without it", True)):
            self.job(jid, state, error)
            r = nodes.job_log(self.n, jid, [{"seq": 1, "chunk": "a line\n"}], step="late")
            self.assertTrue(r.get("ok"), (jid, r))
            self.assertEqual((r["stored"], self.lines(jid)), (1, ["a line\n"]) if kept else (0, []), jid)
            self.assertEqual(bool(r.get("ended")), not kept, jid)
            row = nodes._rows("SELECT state, step FROM jobs WHERE id = ?", (jid,))[0]
            if not kept:
                self.assertEqual((row["state"], row["step"] or ""), (state, ""), "an ended job's row is left as it ended")
        self.assertEqual(nodes._rows("SELECT state FROM jobs WHERE id = 'ja'")[0]["state"], "running")
        self.assertEqual(nodes.job_log("n_other", "jr", [{"seq": 2, "chunk": "x"}]), {"error": "not this node's job"})


if __name__ == "__main__":
    unittest.main()
