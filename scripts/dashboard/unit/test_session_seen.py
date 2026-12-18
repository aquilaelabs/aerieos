"""What a session is told has moved since it began, for every coding agent
this tree carries: each agent's session in each slot has a record of its own,
and one that has just started is never told of an earlier one's start."""
import glob
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import server  # noqa: E402

CARRIED = sorted(os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(HERE, "..", "..", "..", "test", "agent-packs", "*", "bbtool.json")))


class Seen(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.state, self.build, self.revs = Path(d.name), "1.0", {"bug": "a"}
        for name, value in (("STATE", self.state), ("_build_now", lambda: self.build), ("_seen_now", lambda p, w: dict(self.revs)),
                            ("_diag_watch", lambda *a: []), ("_start_only", lambda p: {}),
                            ("write_json", lambda p, d, sync=True: Path(p).write_text(json.dumps(d)))):
            m = mock.patch.object(server, name, value)
            m.start()
            self.addCleanup(m.stop)

    def said(self, agent, slot=1, began="100", **kw):
        return server.session_seen_note("web", "u1", "n1", who={}, agent=agent, slot=slot, began=began, **kw)

    def test_every_agent_carried_is_told_once_of_a_build_that_moved_under_it(self):
        self.assertGreaterEqual(len(CARRIED), 5)
        for a in CARRIED:
            self.assertEqual(self.said(a, begin=True), "")
        self.build = "2.0"
        for a in CARRIED:
            self.assertIn("moved to 2.0 since this session began (it was on 1.0)", self.said(a), a)
            self.assertEqual(self.said(a), "", a)

    def test_a_session_just_started_hears_of_no_earlier_start_though_nothing_announced_it(self):
        for a in CARRIED:
            self.said(a, begin=True)
        self.build = "2.0"
        for a in CARRIED:
            self.assertEqual(self.said(a, began="200"), "", a)

    def test_one_agents_turn_does_not_use_up_anothers_news(self):
        for a in CARRIED:
            self.said(a, begin=True)
        self.said(CARRIED[0], slot=2, begin=True)
        self.revs = {"bug": "b"}
        for a, slot in [(a, 1) for a in CARRIED] + [(CARRIED[0], 2)]:
            self.assertIn("somebody else changed", self.said(a, slot=slot), (a, slot))
            self.assertEqual(self.said(a, slot=slot), "")

    def test_a_session_from_before_goes_on_from_the_record_it_shared(self):
        (self.state / server.SESSION_SEEN).write_text(json.dumps({"web|u1|n1": {"build": "1.0", "revs": self.revs}}))
        self.build = "2.0"
        self.assertIn("moved to 2.0", self.said("claude", began=""))
        self.assertEqual(self.said("claude", began=""), "")


if __name__ == "__main__":
    unittest.main()
