"""A press of Check now waits for a look already going at the same space's
CI, and not for ever: past its deadline the answer is what the last look
kept, and the look still going is left its claim."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import server  # noqa: E402


class Asker:
    said = None

    def _project_asked(self, req=None):
        return "app"

    def _json(self, payload, status=200):
        self.said = (payload, status)


class CiWatchWait(unittest.TestCase):
    def press(self, claims):
        a, released, looked = Asker(), [], []
        claims = list(claims)
        with mock.patch.object(server.ciwatch, "claim", lambda name: claims.pop(0) if claims else False), \
                mock.patch.object(server.ciwatch, "release", released.append), \
                mock.patch.object(server.ciwatch, "look", lambda name: looked.append(name) or {"at": 2}), \
                mock.patch.object(server.ciwatch, "read", lambda name: {"at": 1}), \
                mock.patch.object(server, "CI_WATCH_WAIT_S", 0.2), \
                mock.patch.object(server.time, "sleep", lambda s: None):
            server.Handler._ci_watch(a, {"project": "app"})
        return a.said, looked, released

    def test_nothing_looking_it_looks(self):
        self.assertEqual(self.press([True]), (({"at": 2}, 200), ["app"], ["app"]))

    def test_a_look_that_ends_is_waited_for(self):
        self.assertEqual(self.press([False, False, True]), (({"at": 2}, 200), ["app"], ["app"]))

    def test_a_look_that_never_ends_answers_what_was_kept(self):
        said, looked, released = self.press([])
        self.assertEqual(said, ({"at": 1}, 200))
        self.assertEqual((looked, released), ([], []), "the claim is the other look's to let go")


if __name__ == "__main__":
    unittest.main()
