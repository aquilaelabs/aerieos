"""One conversation in two of the account's folders (a resume in another
tree copied it there and carried on in the copy): the file read, downloaded
and fetched for a resume is the newest written, as the listing shows it,
and a line that is JSON but not an object is passed over, not a crash."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import transcripts  # noqa: E402


def _line(text):
    return json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n"


class Newest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        ws, st = self.tmp / "ws", self.tmp / "state"
        st.mkdir()
        self.home = self.tmp / "home" / "ann"
        saved = {k: getattr(transcripts, k) for k in ("WORKSPACE", "WORKTREES", "root_for", "SHARED", "write_json")}
        self.addCleanup(lambda: [setattr(transcripts, k, v) for k, v in saved.items()])
        transcripts.configure(workspace=ws, root_for=lambda _uid: self.home, state=st,
                              write_json=lambda p, d: Path(p).write_text(json.dumps(d)))
        self.ws = ws
        self.old = time.time() - 3600

    def _put(self, tree, sid, lines, when):
        d = self.home / transcripts._slug(tree)
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"{sid}.jsonl"
        f.write_text("".join(lines))
        os.utime(f, (when, when))
        return f

    def test_the_newest_copy_is_the_conversation(self):
        # Begun in the project directory, resumed in slot 2 and carried
        # on there: the project directory's copy is older and shorter.
        first = self._put(self.ws / "web", "abc-1", [_line("hello")], self.old)
        later = self._put(transcripts.WORKTREES / "web" / "ann-2", "abc-1", [_line("hello"), _line("and more")], self.old + 600)
        self.assertEqual(transcripts._find("ann", "web", "abc-1"), later, "not the first folder's, the newest")
        self.assertEqual(transcripts.raw("ann", "web", "abc-1"), later)
        rows = [r for r in transcripts.mine("ann", ["web"]) if r["id"] == "abc-1"]
        self.assertEqual(len(rows), 1, "one row for one conversation")
        self.assertEqual(rows[0]["at"], int(self.old + 600))
        # ...and carried on in the project directory again, it is that one.
        os.utime(first, (self.old + 1200, self.old + 1200))
        self.assertEqual(transcripts._find("ann", "web", "abc-1"), first)

    def test_a_subagents_log_beside_the_sessions_is_no_conversation(self):
        # Claude Code's older layout: agent-<id>.jsonl in the sessions' folder.
        self._put(self.ws / "web", "abc-1", [_line("hello")], self.old)
        self._put(self.ws / "web", "agent-a1b2c3", [_line("a subagent's task")], self.old + 60)
        self.assertEqual([r["id"] for r in transcripts.mine("ann", ["web"])], ["abc-1"])

    def test_a_labeled_conversation_is_listed_however_many_are_newer(self):
        self._put(self.ws / "web", "old-one", [_line("the one to find again")], self.old - 9000)
        self._put(self.ws / "web", "old-two", [_line("nobody marked this")], self.old - 9000)
        for n in range(transcripts.MAX_LIST):
            self._put(self.ws / "web", f"new-{n}", [_line("hi")], self.old + n)
        transcripts.annotate("ann", "web", "old-one", label="The plan")
        ids = [r["id"] for r in transcripts.mine("ann", ["web"])]
        self.assertEqual(len(ids), transcripts.MAX_LIST + 1)
        self.assertEqual(ids[-1], "old-one")
        self.assertNotIn("old-two", ids)

    def test_a_row_names_the_slot_it_was_recorded_in(self):
        # Recorded in slot 2 and copied into the first session's folder by a
        # resume there: the slot is the first copy's, the row the newest's.
        self._put(transcripts.WORKTREES / "web" / "ann-2", "abc-3", [_line("hello")], self.old)
        self._put(transcripts.WORKTREES / "web" / "ann", "abc-3", [_line("hello"), _line("more")], self.old + 600)
        self._put(self.ws / "web", "abc-4", [_line("in the space's own tree")], self.old)
        rows = {r["id"]: r for r in transcripts.mine("ann", ["web"])}
        self.assertEqual((rows["abc-3"]["slot"], rows["abc-3"]["at"]), (2, int(self.old + 600)))
        self.assertEqual(rows["abc-4"]["slot"], 1)
        self.assertEqual(transcripts.slot_of("ann", "web", "abc-3", transcripts.OWN_AGENT), 2)
        self.assertEqual(transcripts.slot_of("ann", "web", "none", transcripts.OWN_AGENT), 0)

    def test_a_json_line_that_is_not_an_object_is_passed_over(self):
        self._put(self.ws / "web", "abc-2", ["null\n", "[1, 2]\n", '"words"\n', _line("after the odd lines")], self.old)
        rows = transcripts.mine("ann", ["web"])
        self.assertEqual([r["id"] for r in rows], ["abc-2"], "the listing stands")
        self.assertEqual(rows[0]["first"], "after the odd lines")
        text, _name = transcripts.render("ann", "web", "abc-2")
        self.assertIn("after the odd lines", text or "")
        payload, status = transcripts.turns("ann", "web", "abc-2")
        self.assertEqual(status, 200)
        self.assertIn("after the odd lines", json.dumps(payload))


if __name__ == "__main__":
    unittest.main()
