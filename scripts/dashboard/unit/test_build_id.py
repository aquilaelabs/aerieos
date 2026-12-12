"""The word for the build a controller serves, which a page compares to tell
that the controller under it is now another: a bare-metal update starts the
service again on a new release, the machine and its first process as they
were, so the run's id (test_boot_id.py) says nothing of it."""
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import layout  # noqa: E402
import server  # noqa: E402


class BuildId(unittest.TestCase):
    def stamped(self, rev="", version=""):
        return mock.patch.dict(os.environ, {"AERIE_IMAGE_REV": rev, "AERIE_VERSION": version})

    def test_it_is_the_commit_or_the_version_where_there_is_no_commit(self):
        with self.stamped("abc1234def5678901234567890abcdef12345678", "0.9.1"):
            self.assertEqual(server.build_id(), "abc1234def5678901234567890abcdef12345678")
        with self.stamped("", "0.9.1"):
            self.assertEqual(server.build_id(), "0.9.1")
        with self.stamped():
            self.assertEqual(server.build_id(), "", "an unstamped build says nothing, and a page compares nothing")

    def test_another_build_moves_it_and_the_run_s_id_stays(self):
        run = layout.boot_id()
        with self.stamped("a" * 40, "0.9.1"):
            was = server.build_id()
            self.assertEqual(server.build_id(), was, "the same build started again says the same")
        with self.stamped("b" * 40, "0.9.2"):
            self.assertNotEqual(server.build_id(), was)
        self.assertEqual(layout.boot_id(), run, "the run's id is the machine's and its first process's, untouched")

    def test_the_page_reads_the_same_word_off_the_status_read(self):
        # The status read carries the stamp and the revs poll the word: the
        # page makes the one from the other the way the server does, and
        # holds each against the one it saw before.
        with self.stamped("c" * 40, "0.9.3"):
            stamp = server.image_stamp()
            self.assertEqual(stamp["rev"] or stamp["version"], server.build_id())
        page = (HERE / "page-poll.js").read_text(encoding="utf-8")
        self.assertIn('const buildOf = s => s?.image?.rev || s?.image?.version || "";', page)
        self.assertRegex(page, r"if \(buildOf\(state\) && buildSeen && buildOf\(state\) !== buildSeen\)\{ restartSeen\(\); return; \}")
        self.assertRegex(page, r"if \(revs\.build && now\.build && revs\.build !== now\.build\)\{ restartSeen\(\); return; \}")
        src = (HERE / "server.py").read_text(encoding="utf-8")
        self.assertTrue(re.search(r'"boot": layout\.boot_id\(\),\n(?:\s*#[^\n]*\n)*\s*"build": build_id\(\),', src),
                        "the revs poll names the build beside the run")


if __name__ == "__main__":
    unittest.main()
