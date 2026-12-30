"""An approved ask tells its session how it ended, whatever stopped it.

A root command approved on the bell ran nothing and made no job, and the
session's verb ended 'nobody answered within fifteen minutes': the ask was
left `running` when what carried it out raised, on its thread, and the verb
read a running ask at the end of its quarter hour as silence. Now a raise
ends the ask done and failed with its reason, on the thread and off it, and
the verb waits on what an approval started from the moment it is approved.

The page read its asks again when the count of those waiting moved, which
it does not when one ends as another arrives: the token it watches now says
which asks there are and how each stands."""
import os
import sys
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import phone  # noqa: E402
import waits  # noqa: E402


def boom(*a, **k):
    raise RuntimeError("database is locked")


class Carried(unittest.TestCase):
    def setUp(self):
        self.was = list(phone._reqs)
        phone._reqs.clear()

    def tearDown(self):
        phone._reqs[:] = self.was

    def ask(self, kind):
        return phone._queue(kind, "a reason", ["true"], "n_1", "box", "alpha", "claude", "u1", "Owner")["id"]

    def test_a_root_command_that_could_not_start_ends_its_ask_with_the_reason(self):
        rid = self.ask("root")
        with mock.patch.object(phone, "_root", boom), mock.patch.object(phone.traceback, "print_exc", lambda: None):
            self.assertEqual(phone.decide(rid, True, "u1", "Owner", admin=True), {"ok": True, "state": "running"})
            for t in threading.enumerate():
                if t.name == f"root-{rid}":
                    t.join(5)
        o = phone.outcome(rid)
        self.assertEqual((o["state"], o["code"]), ("done", 1))
        self.assertIn("could not run it: RuntimeError: database is locked", o["out"])

    def test_a_raise_off_the_thread_is_said_to_whoever_approved_too(self):
        rid = self.ask("phone")
        with phone._lock:
            next(r for r in phone._reqs if r["id"] == rid)["to"] = "u1"
        with mock.patch.object(phone, "_adb", boom), mock.patch.object(phone, "_rec", lambda nid: {}), \
             mock.patch.object(phone.traceback, "print_exc", lambda: None):
            said = phone.decide(rid, True, "u1", "Owner")
        self.assertIn("could not run it", said["error"])
        o = phone.outcome(rid)
        self.assertEqual((o["state"], o["code"], o["out"]), ("done", 1, said["error"]))


class Told(unittest.TestCase):
    """The page reads its asks again on which there are, not on how many."""
    def setUp(self):
        self.was = list(phone._reqs)
        phone._reqs.clear()

    def tearDown(self):
        phone._reqs[:] = self.was

    def test_one_ending_as_another_arrives_moves_the_token(self):
        ask = lambda: phone._queue("root", "a reason", ["true"], "n_1", "box", "alpha", "claude", "u1", "Owner")["id"]  # noqa: E731
        first = ask()
        before, waiting = phone.asks_rev(), len(phone.requests_open())
        self.assertEqual(phone.asks_rev(), before, "nothing moved: the same token")
        phone.decide(first, False, "u1", "Owner", admin=True)
        ask()
        self.assertEqual(len(phone.requests_open()), waiting, "as many wait as before")
        self.assertNotEqual(phone.asks_rev(), before)

    def test_an_ask_ending_moves_it_too(self):
        rid = phone._queue("root", "a reason", ["true"], "n_1", "box", "alpha", "claude", "u1", "Owner")["id"]
        with phone._lock:
            next(r for r in phone._reqs if r["id"] == rid)["state"] = "running"
        before = phone.asks_rev()
        with phone._lock:
            next(r for r in phone._reqs if r["id"] == rid).update(state="done", code=0)
        self.assertNotEqual(phone.asks_rev(), before)


class Waited(unittest.TestCase):
    def wait(self, answers):
        answers = iter(answers)
        with mock.patch.object(waits.time, "sleep", lambda s: None), \
             mock.patch.object(waits.bbapi, "request", lambda *a, **k: next(answers)):
            return waits.outcome("", 7, "denied")

    def test_an_approval_in_the_last_second_is_waited_on(self):
        got = self.wait([(200, {"state": "pending"})] * 899 + [(200, {"state": "running"})] * 300
                        + [(200, {"state": "done", "code": 0, "out": "ran"})])
        self.assertEqual(got["out"], "ran")

    def test_what_never_ends_is_said_as_approved_not_as_silence(self):
        with self.assertRaises(SystemExit) as e:
            self.wait([(200, {"state": "pending"})] * 10 + [(200, {"state": "running"})] * 2000)
        self.assertIn("ask #7 was approved, and what it started has not ended", str(e.exception.code))

    def test_silence_is_still_the_quarter_hour(self):
        with self.assertRaises(SystemExit) as e, mock.patch.object(waits.sys, "stderr", mock.Mock()):
            self.wait([(200, {"state": "pending"})] * 2000)
        self.assertEqual(e.exception.code, waits.EXIT_UNANSWERED)


if __name__ == "__main__":
    unittest.main()
