"""A session's push held for a person: the flagged lines go to the
account whose session pushes, and to the administrators; Approve runs the
push through the relay's own repository with the lines okayed, and the
outcome the waiting bb reads carries the push's apply; Deny runs nothing."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import phone  # noqa: E402

FOUND = [{"path": "config.py", "line": 2, "text": 'TOKEN = "ghp_x"', "kind": "a GitHub token", "key": "k1"},
         {"path": "a.md", "line": 1, "text": "ops@acme.io", "kind": "an email address", "key": "k2"}]


class PushAsk(unittest.TestCase):
    def setUp(self):
        self.ran = []
        self.was = phone.pusher
        phone.pusher = lambda rec, by: (self.ran.append((rec["project"], rec["cwd"], rec["args"], [f["key"] for f in rec["findings"]], by))
                                        or {"code": 0, "out": "pushed\n", "err": "", "apply": {"upstream": [["topic", "origin", "refs/heads/topic"]]}})
        self.addCleanup(setattr, phone, "pusher", self.was)

    def test_it_waits_on_the_asking_account_and_shows_the_lines(self):
        r = phone.ask_push("alpha", "/workspace/alpha", ["origin", "topic"], FOUND, asker_uid="u_00000002", asker_name="ada")
        self.assertTrue(r.get("ok"), r)
        self.assertIn("your own account", r["to"])
        mine = [x for x in phone.requests_open("u_00000002", False) if x["id"] == r["id"]]
        self.assertEqual(mine[0]["kind"], "push")
        self.assertEqual(mine[0]["cmd"], ["git", "push", "origin", "topic"])
        self.assertIn("2 lines look sensitive", mine[0]["why"])
        self.assertIn("config.py:2  (a GitHub token)", mine[0]["detail"])
        self.assertEqual(mine[0]["count"], 2)
        self.assertNotIn("findings", mine[0], "the listing carries the text, not the keys")
        self.assertTrue([x for x in phone.requests_open("u_00000009", True) if x["id"] == r["id"]],
                        "an administrator sees it too")
        self.assertFalse([x for x in phone.requests_open("u_00000009", False) if x["id"] == r["id"]],
                         "another user does not")

    def test_approve_pushes_with_the_lines_okayed_and_hands_back_the_apply(self):
        r = phone.ask_push("alpha", "/workspace/alpha", ["origin", "topic"], FOUND, asker_uid="u_00000002", asker_name="ada")
        self.assertIn("for the account", phone.decide(r["id"], True, "u_00000009", name="bob", admin=False).get("error", ""))
        got = phone.decide(r["id"], True, "u_00000002", name="ada", admin=False)
        self.assertTrue(got.get("ok"), got)
        self.assertEqual(self.ran, [("alpha", "/workspace/alpha", ["origin", "topic"], ["k1", "k2"], "ada")])
        o = phone.outcome(r["id"], "alpha")
        self.assertEqual((o["state"], o["code"], o["out"]), ("done", 0, "pushed\n"))
        self.assertEqual(o["apply"], {"upstream": [["topic", "origin", "refs/heads/topic"]]})
        self.assertIn("no such request", phone.outcome(r["id"], "beta")["error"], "another space cannot read it")

    def test_the_ask_keeps_what_was_read_for_the_push_it_approves(self):
        # The pusher is handed the commits the hold read, so the push it runs
        # is of those and of no later ones (gitrelay.run's `only`).
        seen = []
        phone.pusher = lambda rec, by: seen.append(rec.get("read")) or {"code": 0, "out": "", "err": ""}
        read = {"refs/heads/topic": "a" * 40}
        r = phone.ask_push("alpha", "/workspace/alpha", ["origin", "topic"], FOUND, asker_uid="u_00000002", asker_name="ada", read=read)
        self.assertTrue(phone.decide(r["id"], True, "u_00000002", name="ada", admin=False).get("ok"))
        self.assertEqual(seen, [read])
        # One asked with none (an ask an earlier build kept) carries none.
        r = phone.ask_push("alpha", "/workspace/alpha", ["origin", "topic"], FOUND, asker_uid="u_00000002", asker_name="ada")
        phone.decide(r["id"], True, "u_00000002", name="ada", admin=False)
        self.assertEqual(seen, [read, None])

    def test_deny_runs_nothing(self):
        r = phone.ask_push("alpha", "/workspace/alpha", [], FOUND, asker_uid="u_00000002", asker_name="ada")
        phone.decide(r["id"], False, "u_00000002", name="ada", admin=False)
        self.assertEqual(self.ran, [])
        self.assertEqual(phone.outcome(r["id"], "alpha")["state"], "denied")

    def test_an_ask_that_ended_is_listed_with_how_it_went(self):
        # Answered or expired, an ask moves to the bell's Earlier,
        # saying how it ended; it is the asked account's, not another's.
        done = phone.ask_push("alpha", "/workspace/alpha", ["origin", "topic"], FOUND, asker_uid="u_00000002", asker_name="ada")
        no = phone.ask_push("alpha", "/workspace/alpha", ["origin", "x"], FOUND, asker_uid="u_00000002", asker_name="ada")
        old = phone.ask_push("alpha", "/workspace/alpha", ["origin", "y"], FOUND, asker_uid="u_00000002", asker_name="ada")
        phone.decide(done["id"], True, "u_00000002", name="ada", admin=False)
        phone.decide(no["id"], False, "u_00000002", name="ada", admin=False)
        with phone._lock:
            next(r for r in phone._reqs if r["id"] == old["id"])["at"] -= phone.WAIT_SECONDS + 5
        ended = {x["id"]: x for x in phone.requests_ended("u_00000002", False)}
        self.assertEqual((ended[done["id"]]["state"], ended[done["id"]]["code"]), ("done", 0))
        self.assertEqual(ended[no["id"]]["state"], "denied")
        self.assertEqual(ended[old["id"]]["state"], "expired")
        self.assertTrue(all(ended[i].get("ended") for i in (done["id"], no["id"], old["id"])))
        self.assertFalse([x for x in phone.requests_open("u_00000002", False) if x["id"] in ended], "none of them waits any more")
        self.assertFalse([x for x in phone.requests_ended("u_00000009", False) if x["id"] in ended], "another user's list has none")

    def test_a_deploy_waits_on_the_owner_and_any_administrator(self):
        asks = (phone.ask_deploy("the fix for testers", "alpha", "deploy", {"name": "staging"}, "v1", "u_00000002", "ada"),)
        for r in asks:
            self.assertTrue(r.get("ok"), r)
            self.addCleanup(phone.decide, r["id"], False, "u_00000002", "ada")
            self.assertTrue([x for x in phone.requests_open("u_00000002", False) if x["id"] == r["id"]], "the owner")
            self.assertTrue([x for x in phone.requests_open("u_00000009", True) if x["id"] == r["id"]], "an administrator")
            self.assertFalse([x for x in phone.requests_open("u_00000007", False) if x["id"] == r["id"]], "nobody else")
            with phone._lock:
                rec = phone._find(r["id"])
            self.assertTrue(phone._for(rec, "u_00000009", True) and not phone._for(rec, "u_00000007", False))

    def test_nothing_to_ask_about_is_refused(self):
        self.assertIn("nothing", phone.ask_push("alpha", "/w", [], [], asker_uid="u_1")["error"])

    def test_the_box_lists_every_line_its_approve_okays(self):
        import pushscan  # noqa: PLC0415
        many = [{"path": "a.txt", "line": i, "text": f"ops{i}@acme.io", "kind": "an email address", "key": f"k{i}"} for i in range(1, 91)]
        r = phone.ask_push("alpha", "/workspace/alpha", [], many, asker_uid="u_00000002", asker_name="ada")
        mine = next(x for x in phone.requests_open("u_00000002", False) if x["id"] == r["id"])
        self.assertIn("a.txt:90  (an email address)", mine["detail"])
        self.assertNotIn("more", mine["detail"])
        # A list that stopped at the most that is read is not one ask.
        full = [dict(many[0], line=i, key=f"c{i}") for i in range(pushscan.MAX_FINDINGS)]
        self.assertIn("more lines look sensitive than one ask lists", phone.ask_push("alpha", "/w", [], full, asker_uid="u_00000002")["error"])


if __name__ == "__main__":
    unittest.main()
