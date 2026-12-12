"""A session's bb waits for its node's synced copy: up before a
relayed verb acts on the controller's copy, down after it changed it."""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import syncwait  # noqa: E402


class Clock:
    """The module's clock, stood in for: a sleep moves it on and does what
    was due by then, so a wait is measured in the module's own seconds and
    a busy machine changes nothing."""
    def __init__(self):
        self.now = 1000.0
        self.due = []

    def time(self):
        return self.now

    def sleep(self, s):
        self.now += s
        ready = sorted((d for d in self.due if d[0] <= self.now), key=lambda d: d[0])
        self.due = [d for d in self.due if d[0] > self.now]
        for _, fn in ready:
            fn()


class Wait(unittest.TestCase):
    def setUp(self):
        self.ws = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.ws, "alpha", ".git"))
        self.f = os.path.join(self.ws, "alpha", ".git", ".bbsync-state")
        self.env = os.environ.get("WORKSPACE")
        os.environ["WORKSPACE"] = self.ws
        self.clock = Clock()
        for name, v in (("time", self.clock), ("UP_S", 2), ("DOWN_S", 2), ("MOVING_S", 10)):
            self.addCleanup(setattr, syncwait, name, getattr(syncwait, name))
            setattr(syncwait, name, v)

    def tearDown(self):
        shutil.rmtree(self.ws, ignore_errors=True)
        if self.env is None:
            os.environ.pop("WORKSPACE", None)
        else:
            os.environ["WORKSPACE"] = self.env

    def say(self, **kw):
        with open(self.f, "w") as fh:
            json.dump({"rev": 1, "pending": 0, "started": self.clock.now, "ready": True, "error": ""} | kw, fh)

    def later(self, s, **kw):
        self.clock.due.append((self.clock.now + s, lambda: self.say(**kw)))

    def test_a_worktrees_state_is_read_in_the_folder_its_git_file_names(self):
        own = os.path.join(self.ws, "alpha", ".git", "worktrees", "one")
        os.makedirs(own)
        tree = os.path.join(self.ws, "tree")
        os.makedirs(tree)
        with open(os.path.join(tree, ".git"), "w") as f:
            f.write(f"gitdir: {own}\n")
        self.assertEqual(syncwait.state_file("tree"), "")
        for at in (tree, own):           # an agent from before wrote it beside the files
            with open(os.path.join(at, ".bbsync-state"), "w") as f:
                f.write("{}")
            self.assertEqual(syncwait.state_file("tree"), os.path.join(at, ".bbsync-state"))

    def test_no_synced_copy_is_nothing_to_wait_for(self):
        self.assertTrue(syncwait.up("beta"))
        self.assertTrue(syncwait.down("beta", 9))

    def test_up_waits_for_a_tick_that_began_after_it_was_asked(self):
        began = self.clock.now
        self.say(started=began - 5)
        self.later(0.5)
        self.assertTrue(syncwait.up("alpha"))
        self.assertGreater(self.clock.now - began, 0.4)

    def test_up_is_not_done_while_something_waits_to_go_up(self):
        began = self.clock.now
        self.say(pending=2, error="alpha/a.txt: ConnectionRefusedError")
        self.assertFalse(syncwait.up("alpha"))
        self.assertAlmostEqual(self.clock.now - began, 2, delta=0.3, msg="UP_S and no longer")

    def test_up_goes_on_waiting_while_the_copy_is_moving(self):
        # A minute's wait failed a push with thousands of changes
        # still going up; each fall in what is left buys another UP_S.
        syncwait.UP_S = 1
        began = self.clock.now
        self.say(pending=30, started=began - 5)
        self.later(0.6, pending=20, started=began - 5)
        self.later(1.4, pending=10, started=began - 5)
        self.later(2.2, pending=0, started=began + 2.2)
        self.assertTrue(syncwait.up("alpha"), "it was still moving, so the wait went past UP_S and saw it finish")
        self.assertGreater(self.clock.now - began, 2.0)

    def test_up_gives_up_once_the_copy_stops_moving(self):
        syncwait.UP_S = 1
        began = self.clock.now
        self.say(pending=30, started=began - 5)
        self.later(0.5, pending=25, started=began - 5)
        self.assertFalse(syncwait.up("alpha"))
        self.assertGreater(self.clock.now - began, 1.4, "one fall bought one more UP_S")
        self.assertLess(self.clock.now - began, 2, "and then it stood still")

    def test_up_stops_at_the_longest_wait_however_long_the_copy_moves(self):
        syncwait.UP_S, syncwait.MOVING_S = 1, 3
        began = self.clock.now
        self.say(pending=30, started=began - 5)
        for i in range(1, 20):
            self.later(i * 0.5, pending=30 - i, started=began - 5)
        self.assertFalse(syncwait.up("alpha"))
        self.assertAlmostEqual(self.clock.now - began, 3, delta=0.3)

    def test_down_waits_for_the_revision(self):
        self.say(rev=3)
        self.later(0.5, rev=5)
        self.assertTrue(syncwait.down("alpha", 5))
        self.assertFalse(syncwait.down("alpha", 9))


if __name__ == "__main__":
    unittest.main()
