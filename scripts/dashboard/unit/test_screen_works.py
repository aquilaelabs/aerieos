"""Whether a coding agent is at work, by its screen: the witness beside what
its hooks say. The node reads whether each agent's screen goes on showing
something new with nobody at the keys; the controller takes a session whose
hooks said working and whose screen has been still since for waiting (a turn
stopped with Escape runs no hook), and marks one that works turn after turn
with nothing heard from its hooks, for every agent as for Claude."""
import os
import sys
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", "agent"))
import nodes  # noqa: E402
import server  # noqa: E402
import turns  # noqa: E402
from aerieos_agent import sessions as node  # noqa: E402

NAME = "u_00000001~codex-web"
ROWS = ({"id": "codex"}, {"id": "claude", "state_from": "title"})


class OnTheNode(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(node, "agent_rows", lambda bundle="": ROWS))
        self.words, self.reads, self.at = "ready", 0, 1000

        def text(_name):
            self.reads += 1
            return self.words
        self.screens = node.Screens(text)

    def look(self, words=None, drew=True, typed=0, name=NAME, made=1, **more):
        self.at += 2
        self.words = self.words if words is None else words
        row = {"name": name, "created": made, "drew": self.at if drew else 0, "typed": typed, **more}
        self.screens.look([row], now=self.at)
        return row.get("works")

    def turn(self, looks):
        return [self.look(f"working {self.at}") for _ in range(looks)]

    def test_it_works_once_its_words_go_on_changing_and_rests_once_they_stop(self):
        self.assertIsNone(self.look(), "a session just met is neither")
        self.assertIs([self.look() for _ in range(11)][-1], False)
        said = self.turn(8)
        self.assertIs(said[0], False, "one change is no work")
        self.assertIs(said[-1], True)
        said = [self.look() for _ in range(11)]
        self.assertIs(said[0], True, "a pause between two changes is no rest")
        self.assertIs(said[-1], False)

    def test_the_same_words_drawn_again_are_no_work(self):
        """Gemini draws its screen every two seconds while it waits."""
        self.assertIs([self.look("ready") for _ in range(60)][-1], False)

    def test_a_screen_that_goes_back_to_what_it_showed_is_no_work(self):
        """Copilot's face blinks every few seconds while it waits."""
        said = [self.look("ready -" if i % 3 == 0 else "ready o") for i in range(60)]
        self.assertIs(said[-1], False)
        self.assertNotIn(True, said)
        self.assertIs(self.turn(8)[-1], True)

    def test_a_screen_not_drawn_since_is_not_read_again(self):
        self.look()
        self.look()
        reads = self.reads
        for _ in range(20):
            self.look(drew=False)
        self.assertEqual(self.reads, reads)

    def test_what_a_person_types_is_no_work_and_no_rest(self):
        for _ in range(12):
            self.look()
        for i in range(20):
            self.assertIs(self.look(f"ready {i}", typed=self.at + 2), False)
        self.assertIs(self.look("ready and typed"), False)
        self.assertIs(self.turn(8)[-1], True)
        # Half a minute of typing ahead while it works.
        for i in range(15):
            self.assertIs(self.look(f"working {i}", typed=self.at + 2), True)
        self.assertIs(self.turn(3)[-1], True)

    def test_a_session_made_again_under_its_name_is_met_afresh(self):
        for _ in range(12):
            self.look()
        self.assertIsNone(self.look(made=2))

    def test_whose_title_says_it_and_what_is_no_agent_are_left_alone(self):
        for name in ("u_00000001~claude-web", "u_00000001~sh-web", "u_00000001~codexish"):
            self.assertIsNone([self.look(f"{i}", name=name) for i in range(30)][-1], name)
        self.assertEqual(self.reads, 0)

    def test_a_screen_that_cannot_be_read_says_nothing(self):
        self.screens.text = lambda _name: None
        self.assertIsNone([self.look() for _ in range(5)][-1])

    def test_a_turnover_is_told_at_once_and_a_heartbeat_carries_it(self):
        sent, now = [], [time.time()]

        class Me(node.SessionsMixin):
            session_up = True

            class ctl:
                @staticmethod
                def call(verb, body, timeout=0):
                    sent.append(body["sessions"][0].get("works"))
                    return 200, {}

            def _tmux(self, argv, **_k):
                if argv[0] == "capture-pane":
                    return f"{words[0]}\n"
                return f"{NAME}\t1\t0\t/workspace/web\t100\t0\t\t{int(now[0])}\t0\tFix the login\n"
        words, me = ["ready"], Me()
        me.screens = node.Screens(me.screen_text)
        w = node.SessionWatch(me)
        with mock.patch.object(node.time, "time", lambda: now[0]):
            for i in range(24):
                now[0] += 2
                words[0] = f"working {i}" if i > 12 else "ready"
                w.step()
            self.assertEqual(sent, [False, True])
            self.assertIs(me.sessions_now()[0]["works"], True)


class OnTheController(unittest.TestCase):
    def setUp(self):
        for d in (turns._heard, turns._watch, turns._claims, turns._ended, turns._waiting):
            d.clear()
        self.enterContext(mock.patch.dict(server.AGENT_STATE, {}, clear=True))
        self.enterContext(mock.patch.dict(server.ASKING, {}, clear=True))
        self.key = ("u_00000001", "codex-web")

    def said(self, state, ago):
        server.AGENT_STATE[self.key] = {"state": state, "at": time.time() - ago}

    def state(self, works=None):
        return server.session_state("u_00000001", NAME, "", works)[0]

    def test_the_row_keeps_the_word_and_nothing_else_for_it(self):
        rows = nodes._session_rows([{"name": "u_1~codex-a", "works": True, "drew": 5, "typed": 6}, {"name": "u_1~codex-b", "works": "yes"},
                                    {"name": "u_1~codex-c"}])
        self.assertIs(rows[0]["works"], True)
        self.assertNotIn("drew", rows[0])
        self.assertNotIn("works", rows[1])
        self.assertNotIn("works", rows[2])
        self.assertNotEqual(nodes._sessions_news(rows[:1]), nodes._sessions_news([dict(rows[0], works=False)]), "a page is told as it turns over")

    def test_a_turn_stopped_by_hand_is_over_once_its_screen_is_still(self):
        self.said("working", 5)
        self.assertEqual(self.state(False), "working", "a turn that has just begun: the node's word is from before it")
        self.said("working", server.SCREEN_SETTLE + 5)
        self.assertEqual(self.state(False), "waiting")
        self.assertEqual(self.state(True), "working")
        self.assertEqual(self.state(None), "working", "an older node says nothing of it")
        self.said("waiting", 500)
        self.assertEqual(self.state(True), "waiting", "its hooks said the turn is over")

    def test_a_session_nothing_was_said_of_is_what_its_screen_says(self):
        self.assertEqual([self.state(w) for w in (None, False, True)], ["waiting", "waiting", "working"])

    def test_a_node_counts_it_as_its_row_reads(self):
        self.said("working", server.SCREEN_SETTLE + 5)
        n = {"live": True, "reported": {"sessions": [{"name": NAME, "works": False}], "sample": {"at": 5}}}
        self.assertEqual(server.node_heart(n), (set(), 5.0))
        n["reported"]["sessions"][0]["works"] = True
        self.assertEqual(server.node_heart(n), ({NAME}, 5.0))

    def beat(self, at, works):
        with mock.patch.object(turns.time, "time", return_value=at):
            server.guards_watch("n_1", [{"name": NAME, "works": works, "title": ""}, {"name": "u_00000001~codex-old", "title": ""}])

    def stretch(self, at):
        self.beat(at, False)
        self.beat(at + 25, True)
        self.beat(at + 100, True)
        self.beat(at + 125, False)
        self.beat(at + 160, False)

    def test_two_turns_running_with_no_hook_heard_are_a_session_without_its_guards(self):
        self.stretch(1000)
        self.assertEqual(turns.unguarded(), [], "one may be a conversation summarized, which runs no hook")
        self.stretch(2000)
        self.assertEqual(turns.unguarded(), [("n_1", NAME, 1025)], "from the first")
        with mock.patch.object(turns.time, "time", return_value=2200):
            server.guards_heard("web", "u_00000001", "codex", 1)
        self.assertEqual(turns.unguarded(), [])

    def test_turns_close_behind_one_another_are_each_counted(self):
        """The next prompt comes before the last turn's stop has been waited for."""
        self.beat(1000, False)
        for at in (1025, 1100):
            self.beat(at, True)
            self.beat(at + 25, True)
            self.beat(at + 50, False)
        self.assertEqual(turns.unguarded(), [])
        self.beat(1190, False)
        self.assertEqual(turns.unguarded(), [("n_1", NAME, 1025)])

    def test_a_long_turn_that_stops_to_ask_is_one_turn(self):
        self.beat(1000, False)
        server.AGENT_STATE[self.key] = {"state": "working", "at": 1020}
        for at in (1025, 1400, 1800, 2300):
            self.beat(at, True)
            self.beat(at + 300, True)
            self.beat(at + 325, False)
        self.beat(2700, False)
        self.assertEqual(turns.unguarded(), [], "its hooks said it began, and not yet that it is over")
        self.stretch(1020 + server.TURN_LONGEST_S)
        self.stretch(2020 + server.TURN_LONGEST_S)
        self.assertEqual(len(turns.unguarded()), 1, "one that never ended does not cover for good")

    def test_one_whose_hooks_are_not_heard_reads_as_its_screen_says(self):
        self.said("waiting", 900)
        self.beat(1000, False)
        self.assertEqual(self.state(True), "waiting", "work not seen to begin is its hooks' to say")
        self.beat(1025, True)
        self.assertEqual(self.state(True), "working")
        self.assertEqual(self.state(False), "waiting")
        with mock.patch.object(turns.time, "time", return_value=1030):
            server.guards_heard("web", "u_00000001", "codex", 1)
        self.assertEqual(self.state(True), "waiting", "...and theirs again once one is heard")

    def test_a_turn_heard_between_two_begins_the_count_again(self):
        self.stretch(1000)
        with mock.patch.object(turns.time, "time", return_value=2010):
            server.guards_heard("web", "u_00000001", "codex", 1)
        self.stretch(2000)
        self.stretch(3000)
        self.assertEqual(turns.unguarded(), [])
        self.stretch(4000)
        self.assertEqual(len(turns.unguarded()), 1)


if __name__ == "__main__":
    unittest.main()
