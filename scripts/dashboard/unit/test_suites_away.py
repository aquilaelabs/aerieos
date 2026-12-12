"""A session's suites on its space's own test node. A job runs outside the
session's view, as the node's own account, so the session names suites and
nothing else: the node is the space's setting, the command is written by the
controller, and an administrator's Allow is what queues it."""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import nodes                                             # noqa: E402
import phone                                             # noqa: E402

NODE = {"id": "n1", "name": "big", "kind": "agent"}


class TheCommand(unittest.TestCase):
    def run_of(self, req, want="n1"):
        with mock.patch.object(nodes, "project_prefs", lambda p: {"test_node": want}), \
                mock.patch.object(nodes, "node", lambda nid: NODE if nid == "n1" else None):
            return nodes.suites_run("web", req)

    def test_it_is_the_harness_over_the_suites_named_on_the_spaces_own_test_node(self):
        r = self.run_of({"suites": ["cards", "library.mjs"], "engines": ["firefox"], "workers": 4, "coverage": True,
                         "node": "n2", "argv": ["sh", "-c", "id"], "outputs": ["/etc/*"]})
        self.assertEqual(r["node"], "n1")
        self.assertEqual(r["argv"], ["env", "AERIE_TEST_WORKERS=4", "AERIE_TEST_TIMING=1", "AERIE_COVERAGE=1", "bash",
                                     "scripts/dashboard/test/run.sh", "--engine=firefox", "cards", "library.mjs"])
        self.assertEqual(r["outputs"], [".bb-map/coverage.json"])

    def test_anything_but_a_suites_name_is_refused(self):
        for bad in ("--help", "../../x", "a b", "a;id", "$(id)", "", 7, None):
            self.assertIn("error", self.run_of({"suites": [bad]}), bad)
        self.assertIn("error", self.run_of({"suites": "cards"}))
        self.assertIn("error", self.run_of({"engines": ["lynx"]}))
        self.assertIn("error", self.run_of({"suites": ["a"] * (nodes.SUITES_MAX + 1)}))

    def test_the_longest_run_still_fits_what_a_person_is_shown(self):
        r = self.run_of({"suites": ["a"] * nodes.SUITES_MAX, "engines": list(nodes.ENGINES), "coverage": True, "workers": 64})
        self.assertEqual(phone._too_long(r["argv"]), "")

    def test_a_space_with_no_test_node_has_none_to_run_on(self):
        self.assertIn("no test node", self.run_of({"suites": []}, want="")["error"])
        self.assertIn("error", self.run_of({"suites": []}, want="gone"))


class TheAsk(unittest.TestCase):
    def setUp(self):
        self.ran = mock.Mock(return_value={"ok": True, "job": "j9"})
        for name, value in (("_reqs", []), ("suites_runner", self.ran)):
            p = mock.patch.object(phone, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.run = {"node": "n1", "node_name": "big", "argv": ["env", "bash"], "outputs": []}

    def test_nothing_runs_until_an_administrator_allows_it(self):
        r = phone.ask_tests("web", self.run, asker_uid="u1", asker_name="Ana")
        self.ran.assert_not_called()
        self.assertIn("error", phone.decide(r["id"], True, "u1", "Ana", admin=False))
        self.ran.assert_not_called()
        self.assertEqual(phone.decide(r["id"], True, "u2", "Bo", admin=True), {"ok": True})
        self.ran.assert_called_once_with("web", self.run, "Bo")
        self.assertEqual((phone._reqs[0]["state"], phone._reqs[0]["out"], phone._reqs[0]["code"]), ("done", "j9", 0))

    def test_a_no_runs_nothing(self):
        r = phone.ask_tests("web", self.run, asker_uid="u1", asker_name="Ana", asker_admin=True)
        phone.decide(r["id"], False, "u1", "Ana", admin=True)
        self.ran.assert_not_called()

    def test_the_run_allowed_is_the_one_shown(self):
        with mock.patch.object(nodes, "run_job", mock.Mock(return_value=({"job": "j1"}, 200))) as go:
            self.assertEqual(nodes.suites_allowed("web", self.run, "Bo"), {"job": "j1"})
        name, req, by = go.call_args.args
        self.assertEqual((name, req["argv"], req["node"], req["role"], by), ("web", ["env", "bash"], "n1", "test", "user:Bo"))


if __name__ == "__main__":
    unittest.main()
