"""The census reads the toolchain store by running programs out of it,
and a toolchain job replaces and removes those folders. A reading asked for
while such a job runs answers what the last one found and starts nothing,
and a job waits for a reading already under way: a java started from a
folder being removed kept its files open on the share and failed the
remove."""
import contextlib
import threading
import time
import unittest

import agentpkg  # noqa: E402

agent = agentpkg.load("toolchain_census_waits")
tc = agent.module("toolchains")
jobs = agent.module("jobs")


class Readings(unittest.TestCase):
    def setUp(self):
        tc._READ.clear()
        self.ran = []
        was = (tc._toolchains_now, tc._sdk_versions_now)
        self.addCleanup(lambda: (setattr(tc, "_toolchains_now", was[0]), setattr(tc, "_sdk_versions_now", was[1])))
        tc._toolchains_now = lambda state: self.ran.append("probe") or {"java": "21.0.%d" % len(self.ran)}
        tc._sdk_versions_now = lambda state: self.ran.append("list") or {"jdk": "21.0.%d" % len(self.ran)}

    def test_a_reading_during_a_job_answers_the_last_and_runs_nothing(self):
        self.assertEqual(tc._toolchains({}), {"java": "21.0.1"})
        self.assertEqual(tc.sdk_versions({}), {"jdk": "21.0.2"})
        with tc.store_changing():
            self.assertEqual(tc._toolchains({}), {"java": "21.0.1"})
            self.assertEqual(tc.sdk_versions({}), {"jdk": "21.0.2"})
            self.assertEqual(self.ran, ["probe", "list"], "nothing was started from the store")
        self.assertEqual(tc._toolchains({}), {"java": "21.0.3"}, "the job over, the store is read again")

    def test_a_job_waits_for_a_reading_under_way(self):
        inside, go, order = threading.Event(), threading.Event(), []

        def slow(state):
            inside.set()
            go.wait(5)
            order.append("read done")
            return {"java": "21"}
        tc._toolchains_now = slow
        t = threading.Thread(target=lambda: tc._toolchains({}))
        t.start()
        self.assertTrue(inside.wait(5))

        def job():
            with tc.store_changing():
                order.append("job runs")
        j = threading.Thread(target=job)
        j.start()
        time.sleep(0.1)
        self.assertEqual(order, [], "the job has not begun while java -version runs")
        go.set()
        t.join(5)
        j.join(5)
        self.assertEqual(order, ["read done", "job runs"])
        self.assertEqual(tc._CHANGING[0], 0)

    def test_the_toolchain_job_is_run_that_way(self):
        seen = []

        class Ctl:
            def call(self, verb, body=None, timeout=30):
                return 200, {}

        class Agent:
            ctl = Ctl()

            def toolchain(self, job, spec):
                seen.append(tc._CHANGING[0])
                raise KeyError("ends here")
        j = jobs.Job(Agent(), {"id": "j_1", "type": "toolchain", "spec": {"action": "check"}})
        j.report = lambda *a, **k: None
        was = jobs.log
        jobs.log = lambda *a, **k: None
        try:
            # What follows the job's own work is not this test's.
            with contextlib.suppress(Exception):
                j.run()
        finally:
            jobs.log = was
        self.assertEqual(seen, [1], "the store is marked as changing while the job's own work runs")
        self.assertEqual(tc._CHANGING[0], 0, "and given back however the job ends")


if __name__ == "__main__":
    unittest.main()
