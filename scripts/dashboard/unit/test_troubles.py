"""What happened while nobody was looking (troubles.py): what broke and when
it was over, on one entry; a blip and a restart say nothing false; an ask's
answer and how what it allowed went; a followed job's end; and what was put
away, which can come back."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import notices  # noqa: E402
import troubles  # noqa: E402

A, B = "u_0000000a", "u_0000000b"
T0 = 1_800_000_000


def write_json(path, data):
    with open(path, "w") as f:
        json.dump(data, f)


def ci(run=1):
    return {"kind": "ci", "project": "web", "text": "2 of 214", "key": f"ci:web@run{run}", "active": True}


UPDATE = {"kind": "image", "id": "n1", "node": "atlas", "key": "image:n1@x", "containers": [{"name": "web"}]}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        notices.configure(state=self.tmp, write_json=write_json)
        self.start()
        self.now = T0

    def start(self):
        """A controller started long enough ago to compare."""
        troubles.configure(state=self.tmp, write_json=write_json)
        troubles._started = 0

    def pass_(self, rows, n=1, uid=A):
        for _ in range(n):
            troubles.tick(lambda u: rows if u == uid else [], [A, B], now=self.now)
            self.now += 60

    def got(self, uid=A):
        return notices.listing(uid)[0]["notices"]


class Tick(Base):
    def test_one_entry_from_when_it_began_to_when_it_was_over(self):
        self.pass_([ci()], 5)
        (n,) = self.got()
        self.assertEqual((n["kind"], n["text"], n["open"], n["at"], n["go"]), ("trouble", "CI failing in web", True, T0, {"to": "git", "id": "web"}))
        self.pass_([ci(2)], 2)
        self.assertEqual(len(self.got()), 1, "another run failing is the same trouble")
        gone = self.now
        self.pass_([], 5)
        (n,) = self.got()
        self.assertEqual((n["over"], "open" in n), (gone, False), "over when it was first missed")
        self.assertEqual(self.got(B), [], "nobody else's")

    def test_a_blip_and_an_update_are_no_news(self):
        self.pass_([ci()])
        self.pass_([], 4)
        self.pass_([UPDATE], 5)
        self.assertEqual(self.got(), [])

    def test_a_pass_that_missed_it_is_not_its_end(self):
        self.pass_([ci()], 3)
        self.pass_([], 2)
        self.pass_([ci()], 1)
        self.pass_([], 2)
        self.assertTrue(self.got()[0]["open"], "two passes, twice, are not three together")

    def test_back_at_once_is_the_same_one_going_on(self):
        self.pass_([ci()], 3)
        self.pass_([], 4)
        self.pass_([ci()], 3)
        (n,) = self.got()
        self.assertEqual((n["open"], n["times"], "over" in n), (True, 1, False))
        self.pass_([], 30)
        self.pass_([ci()], 3)
        self.assertEqual(len(self.got()), 2, "hours later it is another")

    def test_a_restart_says_nothing_twice_and_ends_what_ended_meanwhile(self):
        self.pass_([ci()], 3)
        self.start()
        self.pass_([ci()], 3)
        self.assertEqual(len(self.got()), 1)
        self.start()
        self.pass_([], 4)
        self.assertIn("over", self.got()[0])

    def test_the_first_minutes_after_a_start_compare_nothing(self):
        self.pass_([ci()], 3)
        troubles._started = self.now
        self.pass_([], 4)
        self.assertTrue(self.got()[0]["open"], "the nodes have not answered yet")

    def test_rows_that_could_not_be_read_end_nothing(self):
        self.pass_([ci()], 3)
        for _ in range(5):
            troubles.tick(lambda u: None, [A], now=self.now)
            self.now += 60

        def broken(_uid):
            raise OSError("no")
        for _ in range(5):
            troubles.tick(broken, [A], now=self.now)
            self.now += 60
        self.assertTrue(self.got()[0]["open"])

    def test_an_event_is_never_over_and_each_is_its_own(self):
        def read(at):
            return {"kind": "token-read", "id": "n1", "node": "atlas", "key": f"tokenread:n1@{at}", "at": at, "in": "needs", "comm": "cat"}
        self.pass_([read(T0)], 3)
        self.pass_([read(T0 + 500)], 3)
        self.pass_([], 5)
        got = self.got()
        self.assertEqual(len(got), 2)
        self.assertFalse(any("over" in n or "open" in n for n in got))

    def test_one_cleared_while_it_goes_on_stays_cleared(self):
        self.pass_([ci()], 3)
        notices.act(A, {"action": "clear"})
        self.pass_([ci()], 3)
        self.pass_([], 4)
        self.assertEqual(self.got(), [])


class Asks(Base):
    ASK = {"id": 7, "at": T0, "kind": "root", "node_name": "atlas", "cmd": ["docker", "image", "prune"], "why": "the disk is full"}

    def test_who_answered_and_how_it_went(self):
        troubles.asks([({**self.ASK, "state": "running", "ended": T0 + 9, "told": False}, (A, "alex"), [A, B])])
        mine, other = self.got()[0], self.got(B)[0]
        self.assertEqual(mine["text"], "You approved: root on atlas")
        self.assertEqual((other["text"], other["kind"], other["sub"]), ("alex approved: root on atlas", "ask", "docker image prune · the disk is full"))
        troubles.asks([({**self.ASK, "state": "done", "code": 1, "told": True}, (A, "alex"), [A, B])])
        self.assertEqual([(n["text"], n["level"]) for n in self.got()], [("You approved: root on atlas; it failed (exit 1)", "bad")])

    def test_nobody_answered(self):
        troubles.asks([({**self.ASK, "state": "expired", "told": False}, ("", ""), [A])])
        self.assertEqual(self.got()[0]["text"], "Nobody answered in time: root on atlas")

    def test_what_was_okayed_is_kept_and_what_was_denied_is_not(self):
        box = {"id": 8, "at": T0, "kind": "container", "name": "db", "node_name": "atlas", "detail": "services: {}", "cmd": []}
        troubles.asks([({**box, "state": "running", "told": False}, (A, "alex"), [A])])
        self.assertEqual((self.got()[0]["what"], self.got()[0]["detail"]), ("the compose file", "services: {}"))
        troubles.asks([({**box, "id": 9, "state": "denied", "told": False}, (B, "sam"), [B])])
        self.assertNotIn("detail", self.got(B)[0])


class Jobs(Base):
    def test_a_followed_job_is_written_once_with_no_page_open(self):
        troubles.follow(A, "j_1a", "install rust on atlas")
        state = {"state": "running"}
        self.assertEqual(troubles.jobs(lambda j: state), 0)
        self.start()
        state = {"state": "failed", "error": "refused: the download did not match its checksum. Its mirror is stale; try later"}
        self.assertEqual(troubles.jobs(lambda j: state), 1)
        self.assertEqual(troubles.jobs(lambda j: state), 0)
        n = self.got()[0]
        self.assertEqual((n["text"], n["level"], n["job"]), ("install rust on atlas: failed (the download did not match its checksum)", "bad", "j_1a"))

    def test_a_reason_that_is_not_theirs_to_read_is_left_out(self):
        troubles.follow(A, "j_1b", "update atlas", plain=False)
        troubles.jobs(lambda j: {"state": "failed", "error": "a path on the node"})
        self.assertEqual(self.got()[0]["text"], "update atlas: failed")

    def test_one_the_queue_has_not_got_is_let_go(self):
        troubles.follow(A, "j_1c", "x")
        troubles.jobs(lambda j: None)
        self.assertEqual((self.got(), troubles._load()), ([], {}))


class PutAway(Base):
    def test_each_row_put_away_can_come_back(self):
        tools = {"kind": "toolchain", "id": "n1", "node": "atlas", "tools": [{"label": "Go", "key": "tc:n1:go@2"}, {"label": "Rust", "key": "tc:n1:rust@3"}]}
        troubles.put_away(A, [UPDATE, tools], ["tc:n1:go@2"])
        n = self.got()[0]
        self.assertEqual((n["text"], n["sub"], n["keys"], n["kind"]), ("Put away: 1 toolchain update on atlas", "Go", ["tc:n1:go@2"], "away"))


if __name__ == "__main__":
    unittest.main()
