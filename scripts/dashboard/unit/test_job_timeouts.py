"""A job's timeout is a clock, and it ends what the job started:
jobs.stream looked at its deadline only when a line
arrived, so a child that printed nothing was never ended, and a timed-out
command was killed alone and then waited on, for as long as anything it had
started held its pipe."""
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import jobs  # noqa: E402


class Run:
    def __init__(self):
        self.said, self.held = "", []

    def line(self, text):
        self.said += text

    def hold(self, proc):
        self.held.append(proc)


def alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    # A zombie still answers kill 0: read what it is.
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


class Stream(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)

    def test_a_job_that_says_nothing_still_runs_out_of_time(self):
        run, t0 = Run(), time.time()
        got = jobs.stream(["sh", "-c", "sleep 30"], run, 1)
        self.assertLess(time.time() - t0, 8)
        self.assertEqual(got["code"], 124)
        self.assertIn("timed out after 1s", run.said)

    def test_what_it_started_goes_with_it(self):
        pidf = os.path.join(self.d, "child.pid")
        run, t0 = Run(), time.time()
        got = jobs.stream(["sh", "-c", f"sleep 60 & echo $! > {pidf}; echo started; wait"], run, 1)
        self.assertLess(time.time() - t0, 8)
        self.assertEqual(got["code"], 124)
        self.assertIn("started", run.said)
        with open(pidf) as f:
            child = int(f.read())
        for _ in range(40):
            if not alive(child):
                break
            time.sleep(0.1)
        self.assertFalse(alive(child), "the sleep the job started was ended with it")

    def test_one_that_ends_in_time_is_as_it_was(self):
        run = Run()
        got = jobs.stream(["sh", "-c", "echo one; echo two; exit 3"], run, 30)
        self.assertEqual((got["code"], got["out"]), (3, "one\ntwo\n"))
        self.assertNotIn("timed out", run.said)

    def test_a_job_that_ignores_term_is_killed(self):
        run, t0 = Run(), time.time()
        got = jobs.stream(["sh", "-c", "trap '' TERM; echo deaf; sleep 60"], run, 1)
        self.assertLess(time.time() - t0, 12)
        self.assertEqual(got["code"], 124)


class End(unittest.TestCase):
    def test_a_grandchild_holding_the_pipe_does_not_hold_the_caller(self):
        # server.run's case without a group of its own: the child is ended,
        # and the wait on its output is bounded where it was not.
        p = subprocess.Popen(["sh", "-c", "sleep 20 & echo $!; wait"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        child = int(p.stdout.readline())
        self.addCleanup(lambda: alive(child) and os.kill(child, 9))
        t0 = time.time()
        jobs.end(p, grouped=False, grace=1)
        self.assertLess(time.time() - t0, 4)
        self.assertIsNotNone(p.poll())
        self.assertTrue(p.stdout.closed)


class Cancel(unittest.TestCase):
    """A canceled job is ended as one out of time is: TERM, then KILL for
    one that does not go, with what it started, and nobody waits on it."""

    def start(self, script):
        p = subprocess.Popen(["sh", "-c", script], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
        self.addCleanup(jobs.end, p, grace=1)
        return p

    def setUp(self):
        was = jobs.CANCEL_GRACE_S
        jobs.CANCEL_GRACE_S = 1
        self.addCleanup(setattr, jobs, "CANCEL_GRACE_S", was)
        self.run_ = jobs.Run({"id": "j_cancel", "node": "local"})

    def gone(self, pid, within):
        until = time.time() + within
        while time.time() < until and alive(pid):
            time.sleep(0.05)
        return not alive(pid)

    def test_a_job_that_ignores_term_is_killed_with_what_it_started(self):
        p = self.start("trap '' TERM; sleep 60 & echo $!; wait")
        child = int(p.stdout.readline())
        self.addCleanup(lambda: alive(child) and os.kill(child, 9))
        self.run_.hold(p)
        t0 = time.time()
        self.run_.cancel()
        self.assertLess(time.time() - t0, 0.5, "the caller is not held while it ends")
        self.assertTrue(self.run_.canceled)
        self.assertTrue(self.gone(p.pid, 6), "killed once TERM went unanswered")
        self.assertTrue(self.gone(child, 3), "and so was the sleep it started")
        self.assertFalse(p.stdout.closed, "its pipe is the reading thread's to close")

    def test_one_that_listens_ends_on_term_and_a_second_ask_starts_nothing(self):
        p = self.start("echo up; sleep 60")
        p.stdout.readline()
        self.run_.hold(p)
        before = threading.active_count()
        self.run_.cancel()
        self.run_.cancel()
        self.assertLessEqual(threading.active_count(), before + 1, "one ending for one process")
        self.assertTrue(self.gone(p.pid, 3))
        self.assertEqual(p.wait(timeout=3), -15)

    def test_with_nothing_held_it_is_only_marked(self):
        self.run_.cancel()
        self.assertTrue(self.run_.canceled)


if __name__ == "__main__":
    unittest.main()
