"""A machine that is a VM runs at the pace its host gives it, and what the
host withholds (steal) is in no load average. A test run says it with its
numbers, and names it before it calls a failed timing check real; aerie node
busy reads it where it stands, so a node whose host is busy is not called
quiet."""
import importlib.util
import os
import sys
import unittest
from unittest import mock

LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib")
sys.path.insert(0, LIB)
import bottleneck  # noqa: E402


def busy_verbs():
    spec = importlib.util.spec_from_file_location("busy_verbs", os.path.join(LIB, "busy-verbs.py"))
    m = importlib.util.module_from_spec(spec)
    with mock.patch.dict(os.environ, {"AERIE_PROJECT": "app"}):
        spec.loader.exec_module(m)
    return m


def run(**over):
    r = {"workers": 8, "cores": 16, "start": 0.0, "phase_end": 3600.0, "end": 3700.0,
         "suites": {"uniform-c": 1200.0, "veil": 40.0, "keyboard": 30.0}, "plan": {}, "worker_end": {},
         "load": [12.0, 14.0], "held_s": 0, "reruns": [], "again": []}
    r.update(over)
    return r


class Run(unittest.TestCase):
    def test_a_run_on_a_machine_given_all_its_time_says_nothing_of_its_host(self):
        got = bottleneck.judge(run())
        self.assertNotIn("withheld", got["facts"])
        self.assertNotIn("withheld", got["bound"])
        self.assertEqual(got["steal"], 0)

    def test_what_the_host_withheld_is_among_the_runs_numbers(self):
        got = bottleneck.judge(run(steal=0.31))
        self.assertIn("its host withheld 31% of the CPU time this machine asked for", got["facts"])
        self.assertEqual(got["steal"], 0.31)

    def test_what_a_full_machine_is_usually_short_is_said_and_bounds_nothing(self):
        got = bottleneck.judge(run(steal=0.17))
        self.assertIn("withheld 17%", got["facts"])
        self.assertNotIn("withheld", got["bound"])

    def test_a_suite_that_failed_again_alone_is_not_called_real_while_the_host_withheld(self):
        got = bottleneck.judge(run(steal=0.31, reruns=["veil", "keyboard", "agent"], again=["veil", "keyboard"]))
        self.assertIn("keyboard, veil failed, and failed again alone, while its host withheld 31%", got["bound"])
        self.assertIn("is the machine's here", got["bound"])
        self.assertNotIn("a real failure", got["bound"])
        self.assertIn("agent passed alone (flaky)", got["bound"])

    def test_and_is_called_real_on_a_machine_given_its_time(self):
        got = bottleneck.judge(run(steal=0.03, reruns=["veil"], again=["veil"]))
        self.assertIn("veil failed, and failed again alone: a real failure", got["bound"])

    def test_with_nothing_failed_the_host_is_what_bounded_the_run(self):
        got = bottleneck.judge(run(steal=0.27, reruns=["agent"]))
        self.assertIn("its host withheld 27% of the CPU time this machine asked for (it is a VM, and its host was busy)", got["bound"])
        self.assertIn("agent failed in it and passed alone", got["bound"])

    def test_a_reading_that_is_no_number_is_none_withheld(self):
        for bad in (None, "", "much", -1):
            self.assertEqual(bottleneck.judge(run(steal=bad))["steal"], 0, bad)
        self.assertEqual(bottleneck.judge(run(steal=7))["steal"], 1)


class Now(unittest.TestCase):
    def setUp(self):
        self.m = busy_verbs()

    def test_the_share_is_of_what_the_machine_asked_for(self):
        a = [100, 0, 50, 1000, 10, 0, 0, 40]
        b = [130, 0, 60, 1700, 12, 0, 0, 80]
        self.assertEqual(self.m.steal_share(a, b), 0.5, "40 withheld of the 80 it asked for; idle and waiting on a disk are neither")

    def test_a_machine_that_asked_for_next_to_nothing_says_nothing(self):
        self.assertIsNone(self.m.steal_share([0, 0, 0, 0, 0, 0, 0, 0], [3, 0, 2, 790, 0, 0, 0, 5]))

    def test_a_machine_that_never_had_any_withheld_is_not_waited_on(self):
        with mock.patch.object(self.m, "cpu_times", lambda: [9, 0, 9, 9, 0, 0, 0, 0]), \
                mock.patch.object(self.m.time, "sleep", lambda s: self.fail("waited on a machine that is no VM")):
            self.assertIsNone(self.m.now_steal())

    def test_a_node_whose_host_withholds_a_quarter_is_not_quiet(self):
        answer = {"node": "n", "verdict": "quiet", "why": [], "cores": 16}
        with mock.patch.object(self.m.bbapi, "call", lambda path: dict(answer)), \
                mock.patch.object(self.m, "now_load", lambda: 0.4), \
                mock.patch.object(self.m, "now_mem", lambda: None), \
                mock.patch.object(self.m, "now_steal", lambda: 0.37):
            d = self.m.ask()
        self.assertEqual(d["verdict"], "busy")
        self.assertEqual(d["why"], ["its host is withholding 37% of the CPU time it asks for right now"])
        self.assertEqual(d["steal_pct"], 37)

    def test_and_one_given_nearly_all_of_it_stays_quiet_with_the_number_kept(self):
        answer = {"node": "n", "verdict": "quiet", "why": [], "cores": 16}
        with mock.patch.object(self.m.bbapi, "call", lambda path: dict(answer)), \
                mock.patch.object(self.m, "now_load", lambda: 0.4), \
                mock.patch.object(self.m, "now_mem", lambda: None), \
                mock.patch.object(self.m, "now_steal", lambda: 0.16):
            d = self.m.ask()
        self.assertEqual((d["verdict"], d["why"], d["steal_pct"]), ("quiet", [], 16))


if __name__ == "__main__":
    unittest.main()
