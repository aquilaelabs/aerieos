"""The editor's search (files.py): plain text, a word, an expression; and
an expression that would take for ever on one line holds nothing still:
it runs in a process of its own, ended when the time is up, with what it
had found by then."""
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import files  # noqa: E402


class Search(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / "alpha"
        (self.root / "src").mkdir(parents=True)
        (self.root / "node_modules").mkdir()
        (self.root / "a.txt").write_text("first Needle here\nnothing\nneedles and a needle\n")
        (self.root / "src" / "b.py").write_text("x = 1\nneedle = 2\n")
        (self.root / "node_modules" / "c.js").write_text("needle\n")
        files.configure(workspace=self.tmp, audit=None)
        was = files.SEARCH_SECONDS
        self.addCleanup(setattr, files, "SEARCH_SECONDS", was)

    def search(self, query, **flags):
        out, status = files.verb("search", "alpha", {"query": query, **{k: True for k, v in flags.items() if v}}, "r", "ann")
        self.assertEqual(status, 200, out)
        return out

    def test_text_a_word_and_an_expression_find_the_same_lines_either_way(self):
        where = lambda out: [(m["path"], m["line"], m["col"], m["len"]) for m in out["matches"]]   # noqa: E731
        plain = self.search("needle")
        self.assertEqual(where(plain), [("a.txt", 1, 6, 6), ("a.txt", 3, 0, 6), ("src/b.py", 2, 0, 6)])
        self.assertTrue(plain["complete"])
        self.assertEqual(where(self.search("needle", case=True)), [("a.txt", 3, 0, 6), ("src/b.py", 2, 0, 6)])
        self.assertEqual(where(self.search("needle", word=True, case=True)), [("a.txt", 3, 14, 6), ("src/b.py", 2, 0, 6)])
        rx = self.search(r"n[e]+dles?", regex=True)
        self.assertEqual(where(rx), [("a.txt", 1, 6, 6), ("a.txt", 3, 0, 7), ("src/b.py", 2, 0, 6)])
        self.assertTrue(rx["complete"])
        self.assertEqual(rx["matches"][0]["text"], "first Needle here")
        self.assertEqual(self.search("no such thing", regex=True), {"matches": [], "complete": True})

    def test_what_is_not_a_search_is_refused(self):
        for req, said in (({"query": "(", "regex": True}, "not a regular expression"), ({"query": ""}, "what to search for"),
                          ({"query": "x" * (files.SEARCH_PATTERN_MAX + 1)}, "at most")):
            out, status = files.verb("search", "alpha", req, "r", "ann")
            self.assertEqual(status, 400)
            self.assertIn(said, out["error"])

    def test_an_expression_that_backtracks_for_ever_holds_nothing_still(self):
        # One repeat inside another, and a line that almost matches: each
        # letter more doubles the work, and a match holds every thread of
        # the process it runs in.
        (self.root / "src" / "zz.txt").write_text("a" * 27 + "!\n")
        files.SEARCH_SECONDS = 1
        ticks, stop = [], threading.Event()

        def beat():
            while not stop.is_set():
                ticks.append(time.monotonic())
                time.sleep(0.05)
        t = threading.Thread(target=beat, daemon=True)
        t.start()
        t0 = time.monotonic()
        out = self.search(r"(a+)+$|needle", regex=True)
        took = time.monotonic() - t0
        stop.set()
        t.join(5)
        self.assertLess(took, 6, "ended when its time was up")
        self.assertFalse(out["complete"], "and said to be cut short")
        self.assertEqual([(m["path"], m["line"]) for m in out["matches"]], [("a.txt", 1), ("a.txt", 3), ("src/b.py", 2)],
                         "with what it had found by then")
        gaps = [b - a for a, b in zip(ticks, ticks[1:], strict=False)]
        self.assertLess(max(gaps or [0]), 0.75, "the other threads of the server went on meanwhile")

    def test_a_long_file_is_left_when_the_time_is_up(self):
        (self.root / "long.txt").write_text("needle\n" * 5000)
        import re
        hits, done = files._search_tree(self.root, re.compile("needle"), 100000, time.monotonic() - 1)
        self.assertEqual((hits, done), ([], False))
        calls = [0]
        real = time.monotonic

        def clock():
            calls[0] += 1
            return real() + (100 if calls[0] > 3 else 0)
        files.time.monotonic = clock
        self.addCleanup(setattr, files.time, "monotonic", real)
        hits, done = files._search_tree(self.root, re.compile("needle"), 100000, real() + 50)
        self.assertFalse(done)
        self.assertLess(len(hits), 5000, "inside a file, not only between two")


if __name__ == "__main__":
    unittest.main()
