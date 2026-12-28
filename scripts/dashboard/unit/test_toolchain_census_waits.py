"""The census reads the toolchain store by running programs out of it,
and a toolchain job replaces and removes those folders. A reading asked for
while such a job runs answers what the last one found and starts nothing,
and a job waits for a reading already under way: a java started from a
folder being removed kept its files open on the share and failed the
remove."""
import contextlib
import os
import pathlib
import shutil
import tempfile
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
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        keep = (tc.LISTING_KEPT, tc.tc_root)
        self.addCleanup(lambda: (setattr(tc, "LISTING_KEPT", keep[0]), setattr(tc, "tc_root", keep[1])))
        tc.LISTING_KEPT, tc.tc_root = os.path.join(d, "toolchains-listed.json"), lambda state: "/store"
        tc._OWED[0], tc._LISTED[0] = False, None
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

    def test_the_first_answer_of_a_process_is_the_last_ones(self):
        self.assertEqual((tc.sdk_versions({}), tc.listing_owed()), ({"jdk": "21.0.1"}, False), "none kept: the store is read")
        tc._READ.clear()                                             # the agent started again
        self.assertEqual((tc.sdk_versions({}), tc.listing_owed()), ({"jdk": "21.0.1"}, True), "said at once, and owed a reading")
        self.assertEqual(self.ran, ["list"], "nothing was started for it")
        self.assertEqual((tc.sdk_versions({}), tc.listing_owed()), ({"jdk": "21.0.2"}, False), "the store is read right after")
        tc._READ.clear()
        self.assertEqual(tc.sdk_versions({}), {"jdk": "21.0.2"}, "and that is what is kept")

    def test_a_listing_of_another_store_or_a_damaged_one_is_not_said(self):
        tc.sdk_versions({})
        for spoil in (lambda: setattr(tc, "tc_root", lambda state: "/another/store"),
                      lambda: pathlib.Path(tc.LISTING_KEPT).write_text('{"store": ["x"')):
            tc._READ.clear()
            spoil()
            tc.sdk_versions({})
            self.assertFalse(tc.listing_owed(), "the store is read before the hello, as with none")

    def test_a_job_s_names_are_asked_again_alone_and_laid_over_the_listing(self):
        """What a job installed or removed is said before its end from the
        last listing with its names alone asked again: the whole listing
        starts every tool there is."""
        asked = []
        rows = {"gemini": "2931b46a"}
        tc._sdk_versions_now = lambda state, names=(): asked.append(list(names)) or (
            {"jdk": "21.0.4", "gemini": "61363381", "go": "1.27"} if not names else {n: rows[n] for n in names if n in rows})
        self.assertEqual(tc.sdk_versions({})["gemini"], "61363381")
        got = tc.sdk_versions_moved({}, ["gemini", "--help", 7, "go"])
        self.assertEqual(asked, [[], ["gemini", "go"]], "the job's names, and nothing that is not a name")
        self.assertEqual(got, {"jdk": "21.0.4", "gemini": "2931b46a"}, "the new one, the rest as listed, and what left is gone")
        self.assertEqual(tc.sdk_versions({}), {"jdk": "21.0.4", "gemini": "61363381", "go": "1.27"}, "the next census reads it all")
        tc._READ.clear()
        self.assertEqual(tc._listing_kept({}), {"jdk": "21.0.4", "gemini": "61363381", "go": "1.27"})

    def test_with_no_listing_to_lay_them_over_the_whole_one_is_read(self):
        asked = []
        tc._sdk_versions_now = lambda state, names=(): asked.append(list(names)) or {"jdk": "21"}
        self.assertEqual(tc.sdk_versions_moved({}, ["jdk"]), {"jdk": "21"})
        self.assertEqual(asked, [[]])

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

    def ended(self, heard):
        """A toolchain job that installed something, to its end: what the
        agent was asked for after the work."""
        said = []

        class Ctl:
            def call(self, verb, body=None, timeout=30):
                return 200, {}

        class Agent:
            ctl = Ctl()

            def toolchain(self, job, spec):
                return "succeeded", 0

            def legacy_sweep(self):
                pass

            def session_renew(self):
                pass

            def store_said(self, names):
                said.append(("store", names, tc._CHANGING[0]))
                return heard

            def hello(self, taken=None):
                said.append(("hello",))
        j = jobs.Job(Agent(), {"id": "j_2", "type": "toolchain", "spec": {"action": "install", "names": ["gemini"]}})
        j.report = lambda *a, **k: None
        was = jobs.log
        jobs.log = lambda *a, **k: None
        try:
            with contextlib.suppress(Exception):
                j.run()
        finally:
            jobs.log = was
        return said

    def test_a_job_that_changed_the_store_says_the_store_alone_before_its_end(self):
        """The whole census, a minute on a busy node, was taken before the
        job could end: its log was finished and its row still running."""
        self.assertEqual(self.ended(True), [("store", ["gemini"], 0)],
                         "the store's part, read after the job let go of the store, and no census waited for")

    def test_a_controller_that_takes_no_part_of_the_store_is_said_hello_as_before(self):
        self.assertEqual(self.ended(False), [("store", ["gemini"], 0), ("hello",)])


class StoreSaid(unittest.TestCase):
    """Agent.store_said: the store's part read, the whole census asked for
    beside the loop, then the part to the controller, and whether it heard
    it."""
    def said(self, status, answer, part=None):
        mod = agent.module("agent")
        calls = []
        was = mod.store_part
        self.addCleanup(lambda: setattr(mod, "store_part", was))
        mod.store_part = part or (lambda state, names: calls.append(("read", names)) or {"toolchain_versions": {"gemini": "2931b46a"}})

        class Ctl:
            def call(self, verb, body=None, timeout=30):
                calls.append((verb, body))
                return status, answer

        class Node:
            state, ctl = {}, Ctl()

            def hello_again(self, why):
                calls.append(("again",))
        return mod.Agent.store_said(Node(), ["gemini"]), calls

    def test_heard_is_true_and_the_census_is_asked_for_before_the_part_is_sent(self):
        ok, calls = self.said(200, {"ok": True, "took": [], "heard": ["store_dirs", "toolchain_versions"]})
        self.assertTrue(ok)
        self.assertEqual(calls, [("read", ["gemini"]), ("again",),
                                 ("part", {"part": {"toolchain_versions": {"gemini": "2931b46a"}}})])

    def test_a_controller_from_before_or_one_that_did_not_answer_is_false(self):
        for status, answer in ((200, {"ok": True, "took": []}), (404, {}), (0, None), (200, {"error": "no such node"})):
            self.assertFalse(self.said(status, answer)[0], (status, answer))

    def test_a_store_that_could_not_be_read_is_false_and_nothing_is_sent(self):
        def broken(state, names):
            raise OSError("the share went away")
        was = agent.module("agent").log
        agent.module("agent").log = lambda *a, **k: None
        self.addCleanup(lambda: setattr(agent.module("agent"), "log", was))
        ok, calls = self.said(200, {"heard": ["toolchain_versions"]}, part=broken)
        self.assertEqual((ok, calls), (False, [("again",)]))


if __name__ == "__main__":
    unittest.main()
