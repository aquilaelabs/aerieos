"""An account's history, kept (notices.py): newest news first and capped,
amended as a trouble ends, deleted one at a time, cleared whole, by kind or
the problems alone; one file per account, nothing for a request with none,
and nothing a page can write."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import notices  # noqa: E402

A, B = "u_0000000a", "u_0000000b"


def write_json(path, data):
    with open(path, "w") as f:
        json.dump(data, f)


class Notices(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        notices.configure(state=self.tmp, write_json=write_json)

    def texts(self, uid=A):
        return [n["text"] for n in notices.listing(uid)[0]["notices"]]

    def test_kept_newest_first_per_account_and_capped(self):
        notices.add(A, "one", at=100)
        notices.add(A, "two", at=200, level="bad", kind="job", job="j_1a2b", go={"to": "storage", "id": "n1"})
        got = notices.listing(A)[0]["notices"]
        self.assertEqual([n["text"] for n in got], ["two", "one"])
        self.assertEqual((got[0]["level"], got[0]["kind"], got[0]["job"], got[0]["go"]), ("bad", "job", "j_1a2b", {"to": "storage", "id": "n1"}))
        self.assertEqual(self.texts(B), [], "another account's is its own")
        self.addCleanup(setattr, notices, "CAP", notices.CAP)
        notices.CAP = 3
        for i in range(5):
            notices.add(A, f"x{i}")
        self.assertEqual(len(self.texts()), 3)

    def test_odd_values_are_tamed(self):
        notices.add(A, "t", kind="nonsense", level="loud", job="rm -rf", go="storage")
        n = notices.listing(A)[0]["notices"][0]
        self.assertEqual((n["kind"], n["level"], "job" in n, "go" in n), ("said", "info", False, False))
        self.assertEqual(notices.add(A, "  "), "")

    def test_a_trouble_over_is_news_again_and_one_that_goes_on_is_not_recent(self):
        notices.add(A, "disk", kind="trouble", at=100, ref="d", going=True)
        notices.add(A, "later", at=200)
        self.assertEqual([n["text"] for n in notices.recent(A)], ["later"], "what goes on stands above, not under Recent")
        self.assertTrue(notices.amend(A, "d", over=300, open=None))
        self.assertEqual(self.texts(), ["disk", "later"])
        self.assertEqual([n["text"] for n in notices.recent(A)], ["disk", "later"])
        self.assertFalse(notices.amend(A, "gone", over=1))

    def test_delete_and_clear(self):
        notices.add(A, "a", at=1)
        notices.add(A, "b", kind="ask", at=2)
        notices.add(A, "c", at=3)
        got = notices.listing(A)[0]["notices"]
        notices.act(A, {"action": "delete", "id": got[0]["id"]})
        self.assertEqual(self.texts(), ["b", "a"])
        notices.act(A, {"action": "clear", "kind": "ask"})
        self.assertEqual(self.texts(), ["a"])
        notices.act(A, {"action": "clear"})
        self.assertEqual(self.texts(), [])

    def test_clearing_the_problems_leaves_the_rest(self):
        notices.add(A, "ci", kind="trouble", level="warn", at=1)
        notices.add(A, "install failed", kind="job", level="bad", at=2)
        notices.add(A, "rebuild done", kind="job", at=3)
        self.assertEqual(notices.act(A, {"action": "clear", "kind": "problems"})[0]["cleared"], 2)
        self.assertEqual(self.texts(), ["rebuild done"])
        self.assertEqual(notices.act(A, {"action": "clear", "kind": "everything"})[1], 400, "a kind there is none of clears nothing")
        self.assertEqual(self.texts(), ["rebuild done"])

    def test_a_page_writes_nothing(self):
        self.assertEqual(notices.act(A, {"action": "add", "text": "Copied"})[1], 400)
        self.assertEqual(self.texts(), [])

    def test_nothing_for_a_request_with_no_account(self):
        self.assertEqual(notices.listing("")[1], 400)
        self.assertEqual(notices.act("../x", {"action": "clear"})[1], 400)
        self.assertEqual(notices.add("../x", "t"), "")


if __name__ == "__main__":
    unittest.main()
