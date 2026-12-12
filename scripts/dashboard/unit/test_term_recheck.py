"""An open terminal is asked again every few seconds who may have it, and
never where it runs: the place is the one it opened on, so a node's late
heartbeat, a sync or an update's hold ends no terminal whose relay is up,
and the check asks nothing of tmux."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import server  # noqa: E402

ANN = {"name": "ann", "uid": "u_1"}
NODE = {"where": "node", "id": "n_1", "name": "box", "host": "10.0.0.2", "screen": 7682, "term": True}
REFUSED = {"where": "refused", "name": "box", "why": "box is not answering now"}


class Asker:
    """What _term_decide reads of a request."""
    _term_refused = server.Handler._term_refused
    _claude_held = server.Handler._claude_held
    _vm_con_refused = server.Handler._vm_con_refused
    _term_decide = server.Handler._term_decide

    def _who(self):
        return ANN

    def _term_ro(self, me, arg):
        return False

    def _area_read_why(self, area, project, me):
        return ""


class Recheck(unittest.TestCase):
    def setUp(self):
        self.lacks = set()
        self.asked = []

        def where(kind):
            def ask(*a, **k):
                self.asked.append(kind)
                return REFUSED
            return ask
        for target, name, value in (
                (server.users, "may", lambda me, action, project=None: f"no {action}" if action in self.lacks else ""),
                (server.users, "git_ready", lambda me, want="": True),
                (server.users, "is_admin", lambda me: False),
                (server.prefs, "get", lambda p: {}),
                (server.repos, "project_of", lambda p: ""),
                (server.held, "is_held", lambda: False),
                (server.mapping, "held", lambda p: ""),
                (server.featuresoff, "sentences", lambda: {}),
                (server.vms, "holders", lambda *a, **k: []),
                (server, "session_target", where("session")),
                (server, "vm_target", where("vm")),
                (server, "ctr_target", where("ctr")),
                (server, "slot_held", where("slot"))):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_a_terminal_about_to_open_is_refused_where_its_node_cannot_take_it(self):
        target, _vmm, no = Asker()._term_decide("?arg=sh%3A1%3Aapp")
        self.assertIsNone(target)
        self.assertEqual(no, ("box is not answering now", 503))
        self.assertEqual(self.asked, ["session"])

    def test_an_open_shell_is_not_asked_where_it_runs(self):
        target, _vmm, no = Asker()._term_decide("?arg=sh%3A1%3Aapp", opened=NODE)
        self.assertIsNone(no)
        self.assertIs(target, NODE)
        self.assertEqual(self.asked, [])

    def test_an_open_agent_session_is_asked_neither_its_place_nor_its_slot(self):
        arg = "?arg=" + server.agents.default().id + "%3Aapp"
        self.assertIsNotNone(server.agents.of_arg(server._term_arg(arg))[0])
        self.assertIsNone(Asker()._term_decide(arg, opened=NODE)[2])
        self.assertEqual(self.asked, [])
        # About to open, both are asked.
        Asker()._term_decide(arg)
        self.assertIn("slot", self.asked)

    def test_an_open_console_is_not_asked_of_its_vm_s_node(self):
        self.assertIsNone(Asker()._term_decide("?arg=vm%3Aapp%3Avm1", opened=NODE)[2])
        self.assertEqual(self.asked, [])
        self.assertEqual(Asker()._term_decide("?arg=vm%3Aapp%3Avm1")[2], ("box is not answering now", 403))

    def test_an_open_terminal_is_still_ended_when_the_account_may_no_longer_have_it(self):
        self.lacks.add("terminal")
        self.assertEqual(Asker()._term_decide("?arg=sh%3A1%3Aapp", opened=NODE)[2], ("no terminal", 403))
        self.assertEqual(Asker()._term_decide("?arg=vm%3Aapp%3Avm1", opened=NODE)[2], ("no terminal", 403))
        self.assertEqual(self.asked, [])


if __name__ == "__main__":
    unittest.main()
