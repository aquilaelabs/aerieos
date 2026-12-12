"""What a PC lends a space is what its person named and no more: a stop
comes with its start, and a picture of the screen, which shows whatever is
on it, is lent by name like any other verb and comes with none of them."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "apps", "windows"))
from bbcompanion import __main__ as cli, pc, settings  # noqa: E402


class Lent(unittest.TestCase):
    def test_a_picture_comes_with_no_other_verb(self):
        self.assertEqual(pc.lent_verbs({"log": "C:/game/editor.log"}), ["log"])
        self.assertEqual(pc.lent_verbs({"editor-start": ["editor.exe"], "build": ["make"]}),
                         ["build", "editor-start", "editor-stop"])
        self.assertEqual(pc.lent_verbs({}), [])

    def test_a_picture_is_lent_by_name(self):
        self.assertEqual(pc.lent_verbs({"log": "x.log", "shot": True}), ["log", "shot"])
        self.assertEqual(pc.lent_verbs({"shot": True}), ["shot"])
        self.assertEqual(pc.lent_verbs({"log": "x.log", "shot": False}), ["log"])

    def test_a_picture_not_lent_is_not_taken(self):
        with mock.patch.object(pc, "shot", side_effect=AssertionError("the screen was pictured")):
            r = pc.Lender().run({"verb": "shot", "project": "game"}, {"log": "x.log"}, "/tmp/game")
        self.assertEqual((r["ok"], "picture" in r), (False, False))
        self.assertIn("not set up", r["text"])
        with mock.patch.object(pc, "shot", lambda: {"ok": True, "text": "a picture of the screen", "picture": "eA=="}):
            r = pc.Lender().run({"verb": "shot", "project": "game"}, {"shot": True}, "/tmp/game")
        self.assertEqual(r["picture"], "eA==")


class Command(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        p = mock.patch.object(settings, "home", lambda: self.home)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(cli, "_say", lambda msg: None)
        p.start()
        self.addCleanup(p.stop)

    def test_the_command_lends_a_picture_and_takes_it_back(self):
        self.assertEqual(cli.main(["lend", "game", "log", "--", "C:/game/editor.log"]), 0)
        self.assertEqual(settings.load()["lend"], {"game": {"log": "C:/game/editor.log"}})
        self.assertEqual(cli.main(["lend", "game", "shot", "yes"]), 0)
        self.assertEqual(settings.load()["lend"]["game"], {"log": "C:/game/editor.log", "shot": True})
        self.assertEqual(cli.main(["lend", "game", "shot", "no"]), 0)
        self.assertEqual(settings.load()["lend"]["game"], {"log": "C:/game/editor.log"})
        cli.main(["lend", "game", "shot", "yes"])
        self.assertEqual(cli.main(["lend", "game", "shot"]), 0)
        self.assertEqual(settings.load()["lend"]["game"], {"log": "C:/game/editor.log"})
        self.assertEqual(cli.main(["lend", "game", "editor-stop"]), 2, "a stop is lent with its start, not by itself")


if __name__ == "__main__":
    unittest.main()
