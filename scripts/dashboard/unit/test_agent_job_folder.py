"""What the agent writes into a folder a job's account owns goes through no
link the account left there.

A job's fetched input was linked into its folder, and its project's cache
stamped as used, by path and as the agent itself, which on a node is root:
a link at the stamp's name had root make an empty file or move a file's
time wherever it led, and a job's folder made a link had root remove an
entry there and put a link in its place. The fetch beside them was already
done as the account."""
import os
import shutil
import tempfile
import time
import unittest

import agentpkg  # noqa: E402
agent = agentpkg.load("aerieos_agent_job_folder")
agent.log = lambda *a, **k: None
jobs = agent.module("jobs")


class Stamp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="jobfolder-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cache = os.path.join(self.tmp, "cache", "proj")
        os.makedirs(self.cache)
        self.else_ = os.path.join(self.tmp, "elsewhere")
        os.makedirs(self.else_)

    def test_a_cache_is_stamped_and_stamped_again(self):
        jobs.stamp_used(self.cache)
        used = os.path.join(self.cache, ".used")
        self.assertTrue(os.path.isfile(used))
        old = time.time() - 40 * 86400
        os.utime(used, (old, old))
        jobs.stamp_used(self.cache)
        self.assertGreater(os.stat(used).st_mtime, time.time() - 60, "its time is now")

    def test_a_link_at_the_stamps_name_is_not_written_through(self):
        # To a name that is not there: no file is made where it leads.
        os.symlink(os.path.join(self.else_, "made"), os.path.join(self.cache, ".used"))
        jobs.stamp_used(self.cache)
        self.assertEqual(os.listdir(self.else_), [])
        # To a file that is: its time stays.
        os.remove(os.path.join(self.cache, ".used"))
        theirs = os.path.join(self.else_, "theirs")
        with open(theirs, "w") as f:
            f.write("kept")
        old = time.time() - 40 * 86400
        os.utime(theirs, (old, old))
        os.symlink(theirs, os.path.join(self.cache, ".used"))
        jobs.stamp_used(self.cache)
        self.assertLess(os.stat(theirs).st_mtime, time.time() - 86400, "not moved")
        with open(theirs) as f:
            self.assertEqual(f.read(), "kept")

    def test_a_cache_that_is_a_link_is_not_stamped_where_it_leads(self):
        shutil.rmtree(self.cache)
        os.symlink(self.else_, self.cache)
        jobs.stamp_used(self.cache)
        self.assertEqual(os.listdir(self.else_), [])
        # ...and a cache that is not there says nothing.
        jobs.stamp_used(os.path.join(self.tmp, "none"))


class Link(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="jobfolder-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cwd, self.keep = os.path.join(self.tmp, "job"), os.path.join(self.tmp, "keep")
        os.makedirs(self.cwd)
        os.makedirs(self.keep)
        self.dest = os.path.join(self.keep, "app.apk")
        with open(self.dest, "w") as f:
            f.write("apk")

    def test_the_input_is_linked_at_its_name_and_a_stale_one_replaced(self):
        jobs.link_input(self.cwd, "app.apk", self.dest, None)
        self.assertEqual(os.readlink(os.path.join(self.cwd, "app.apk")), self.dest)
        other = os.path.join(self.keep, "other.apk")
        jobs.link_input(self.cwd, "app.apk", other, None)
        self.assertEqual(os.readlink(os.path.join(self.cwd, "app.apk")), other)

    def test_it_is_done_as_the_jobs_account_and_not_at_all_where_that_cannot_be(self):
        asked = []
        self.addCleanup(setattr, jobs, "fs_holds", jobs.fs_holds)

        class Held:
            def __enter__(self):
                asked.append("in")

            def __exit__(self, *a):
                asked.append("out")
                return False
        jobs.fs_holds = lambda who: asked.append(who) or Held()
        jobs.link_input(self.cwd, "app.apk", self.dest, "builder")
        self.assertEqual(asked, ["builder", "in", "out"], "inside the account's own identity")
        self.assertTrue(os.path.islink(os.path.join(self.cwd, "app.apk")))
        # A machine that cannot act as the account: nothing is linked as root.
        os.remove(os.path.join(self.cwd, "app.apk"))

        def refuse(who):
            raise jobs.NotHeld("this machine could not do it as the account")
        jobs.fs_holds = refuse
        jobs.link_input(self.cwd, "app.apk", self.dest, "builder")
        self.assertFalse(os.path.lexists(os.path.join(self.cwd, "app.apk")))

    def test_the_job_calls_both(self):
        import inspect
        body = inspect.getsource(jobs.Job)
        self.assertIn("link_input(cwd, name, dest, who)", body)
        self.assertIn("stamp_used(cache)", body)
        self.assertNotIn('".used"), "a")', body)


if __name__ == "__main__":
    unittest.main()
