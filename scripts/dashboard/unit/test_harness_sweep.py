"""The test harness's start-of-run sweep ends what a cut run left running:
its servers from a copy whose maker is gone, and a server whose copy an
earlier sweep already removed, while a live run's servers stay up."""
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest

RUN_SH = os.path.join(os.path.dirname(__file__), "..", "test", "run.sh")


def sweep_text():
    text = open(RUN_SH, encoding="utf-8").read()
    return re.search(r"^sweep_leftovers\(\) \{\n.*?^\}\n", text, re.S | re.M).group(0)


class SweepTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.procs = []

    def tearDown(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
            p.wait()
        subprocess.run(["rm", "-rf", "--", self.tmp], check=False)

    def server(self, path):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", path])
        self.procs.append(p)
        return p

    def test_a_cut_runs_servers_end_and_a_live_runs_stay(self):
        live = os.path.join(self.tmp, "bb-suite.Live01")
        dead = os.path.join(self.tmp, "bb-suite.Dead02")
        for d in (live, dead):
            os.makedirs(os.path.join(d, "scripts"))
        with open(os.path.join(live, ".bb-run-pid"), "w") as f:
            f.write(str(os.getpid()))
        cut = self.server(dead + "/scripts/dashboard//server.py")
        gone = self.server(os.path.join(self.tmp, "bb-suite.Gone03") + "/scripts/dashboard//server.py")
        kept = self.server(live + "/scripts/dashboard//server.py")
        other = self.server(os.path.join(self.tmp, "elsewhere", "scripts", "server.py"))
        subprocess.run(["bash", "-c", sweep_text() + "\nsweep_leftovers"],
                       env={**os.environ, "TMPDIR": self.tmp}, check=True)
        deadline = time.time() + 5
        while time.time() < deadline and (cut.poll() is None or gone.poll() is None):
            time.sleep(0.05)
        self.assertIsNotNone(cut.poll(), "a server of a copy whose maker is gone runs on")
        self.assertIsNotNone(gone.poll(), "a server of a copy already removed runs on")
        self.assertIsNone(kept.poll(), "a live run's server was ended")
        self.assertIsNone(other.poll(), "a process of no harness copy was ended")
        self.assertFalse(os.path.exists(dead))
        self.assertTrue(os.path.exists(live))


if __name__ == "__main__":
    unittest.main()
