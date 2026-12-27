"""The newest conversation of a space, kept for a status poll: past its
half minute it is still answered and read again behind the poll, where the
poll itself read every space's and waited on the share."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import server  # noqa: E402


class Kept(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        (self.d / "acct" / "space").mkdir(parents=True)
        self.folders = [self.d / "acct" / "space"]
        self.reads = 0
        server._last_kept.clear()
        self.addCleanup(server._last_kept.clear)

    def read(self):
        self.reads += 1
        return {"n": self.reads}

    def ask(self):
        return server._last_cached("t", "/workspace/space", "u_1", self.folders, self.read)

    def settle(self):
        for _ in range(200):
            with server._last_lock:
                if not server._last_due and server._last_worker[0] is None:
                    return
            time.sleep(0.01)
        self.fail("the read behind the poll never ended")

    def test_a_fresh_answer_is_not_read_again(self):
        self.assertEqual(self.ask(), {"n": 1})
        self.assertEqual(self.ask(), {"n": 1})
        self.assertEqual(self.reads, 1)

    def test_an_old_answer_is_given_at_once_and_read_again_behind_the_poll(self):
        self.ask()
        key = ("t", "/workspace/space", "u_1")
        seen, _at, value, watch = server._last_kept[key]
        server._last_kept[key] = (seen, time.monotonic() - server._LAST_KEEP_S - 1, value, watch)
        self.assertEqual(self.ask(), {"n": 1}, "the poll does not wait for the read")
        self.settle()
        self.assertEqual(self.ask(), {"n": 2}, "and the next poll has it")

    def test_a_folder_that_moved_is_read_in_the_poll(self):
        self.ask()
        (self.d / "acct" / "space" / "new.jsonl").write_text("{}\n")
        os.utime(self.d / "acct" / "space", (1, 1))
        self.assertEqual(self.ask(), {"n": 2})


if __name__ == "__main__":
    unittest.main()
