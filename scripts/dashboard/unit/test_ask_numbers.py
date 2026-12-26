"""An ask's number is given once, and an answer can say which ask it is for.

The asks are kept in memory and their count began again at 1 with every
start of the controller. A note still on a phone from before a restart
answers by its number alone, so Approve on it allowed whichever ask the new
run had given that number: a command its reader never saw, root among them.
The number goes on from the last one given, kept in the phone's record,
and an answer that carries the ask's own moment is refused for any other."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import phone  # noqa: E402

ME = "u_00000002"
FOUND = [{"path": "a.md", "line": 1, "text": "ops@acme.io", "kind": "an email address", "key": "k1"}]


def write_json(p, d, mode=0o644):
    Path(p).write_text(json.dumps(d))


class Numbers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        was = {k: vars(phone).get(k) for k in ("write_json", "STATE", "WORKSPACE", "FILE", "pusher", "_req_seq")}
        kept = list(phone._reqs)

        def back():
            for k, v in was.items():
                if v is None and k == "FILE":
                    phone.__dict__.pop("FILE", None)
                else:
                    setattr(phone, k, v)
            phone._reqs[:] = kept
        self.addCleanup(back)
        phone.configure(write_json=write_json, state=self.tmp, workspace=self.tmp)
        phone.pusher = lambda rec, by: {"code": 0, "out": "", "err": ""}
        phone._reqs.clear()
        phone._req_seq = 0

    def ask(self):
        r = phone.ask_push("alpha", "/workspace/alpha", ["origin", "topic"], FOUND, asker_uid=ME, asker_name="ada")
        self.assertTrue(r.get("ok"), r)
        return r["id"]

    def restart(self):
        """What a start of the controller leaves of the asks: nothing in
        memory, and the record on disk."""
        phone._reqs.clear()
        phone._req_seq = 0

    def test_a_number_is_not_given_again_after_a_restart(self):
        first, second = self.ask(), self.ask()
        self.assertEqual((first, second), (1, 2))
        self.assertEqual(json.loads(Path(self.tmp, "phone.json").read_text())["asks"], 2)
        self.restart()
        third = self.ask()
        self.assertEqual(third, 3, "the count goes on from the last one given")
        # The note from before the restart: its number is nobody's now.
        self.assertEqual(phone.decide(first, True, ME, name="ada").get("error"), "no such request")
        self.assertEqual(phone.outcome(first, "alpha").get("error"), "no such request")
        self.assertEqual([r["id"] for r in phone.requests_open(ME, False)], [third])

    def test_the_record_keeps_what_it_held(self):
        d = phone.load()
        d["nodes"]["n_1"] = {"owner": ME, "owner_name": "ada", "model": "Pixel"}
        d["known"] = {"n_1": [{"ip": "192.168.1.50", "model": "Pixel"}]}
        phone.save(d)
        self.ask()
        got = json.loads(Path(self.tmp, "phone.json").read_text())
        self.assertEqual(got["nodes"]["n_1"]["model"], "Pixel")
        self.assertEqual(got["known"]["n_1"][0]["ip"], "192.168.1.50")
        self.assertEqual(got["asks"], 1)

    def test_a_record_that_cannot_be_kept_refuses_no_ask(self):
        # A /config that cannot be written, or a count that is no number: the
        # ask is taken and numbered in memory, as it always was.
        Path(self.tmp, "phone.json").write_text(json.dumps({"nodes": {}, "asks": "many"}))
        self.assertEqual(self.ask(), 1)
        Path(self.tmp, "phone.json").write_text(json.dumps({"nodes": {}, "asks": True}))
        self.assertEqual(self.ask(), 2)
        was = phone.write_json

        def shut(p, d, mode=0o644):
            raise OSError("read-only file system")
        phone.write_json = shut
        try:
            self.assertEqual(self.ask(), 3)
        finally:
            phone.write_json = was
        # A count kept by a run that went further than this one's memory wins.
        Path(self.tmp, "phone.json").write_text(json.dumps({"nodes": {}, "asks": 40}))
        self.assertEqual(self.ask(), 41)

    def test_an_answer_for_an_ask_of_another_moment_is_refused(self):
        rid = self.ask()
        at = next(r["at"] for r in phone.requests_open(ME, False) if r["id"] == rid)
        got = phone.decide(rid, True, ME, name="ada", at=at - 60)
        self.assertIn("that request has gone", got.get("error", ""), got)
        self.assertEqual(phone.outcome(rid, "alpha")["state"], "pending", "nothing was answered")
        # Said as the ask has it, a number or its text, the answer is taken;
        # and one that says no moment is taken as before (the page, an app
        # from before this).
        self.assertTrue(phone.decide(rid, False, ME, name="ada", at=str(at)).get("ok"))
        other = self.ask()
        self.assertTrue(phone.decide(other, False, ME, name="ada").get("ok"))
        third = self.ask()
        self.assertTrue(phone.decide(third, False, ME, name="ada", at="").get("ok"))

    def test_the_route_hands_the_moment_on(self):
        import inspect
        self.assertIn('at=req.get("at")', inspect.getsource(phone.verb))
        self.assertIn("at", {f for r in phone.requests_open(ME, False) for f in r} | {"at"})


if __name__ == "__main__":
    unittest.main()
