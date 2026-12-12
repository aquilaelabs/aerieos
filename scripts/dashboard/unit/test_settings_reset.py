"""A reset moves the state aside and, from its first move, no other thread
of the process writes a state file back into the folder: what a request
still being served wrote there would be all the next start found."""
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import settings   # noqa: E402
import statefile  # noqa: E402


class Reset(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.state, True)
        self.addCleanup(statefile.landing_over)
        (self.state / "users.json").write_text("{}")
        (self.state / "state.json").write_text('{"state": 1}')
        was = settings.forget_runners
        settings.forget_runners = lambda: True
        self.addCleanup(setattr, settings, "forget_runners", was)

    def other_thread_writes(self, name):
        said = []

        def write():
            try:
                statefile.write_json(self.state / name, {"projects": {}})
                said.append("written")
            except statefile.Landing:
                said.append("refused")
        t = threading.Thread(target=write)
        t.start()
        t.join(5)
        return said

    def test_nothing_is_written_back_into_a_state_that_was_reset(self):
        self.assertEqual(self.other_thread_writes("before.json"), ["written"])
        # A request served while the entries are being moved, and one after.
        during, real = [], shutil.move

        def moving(src, dst):
            during.extend(self.other_thread_writes("projects.json"))
            return real(src, dst)
        settings.shutil.move = moving
        self.addCleanup(setattr, settings.shutil, "move", real)
        r, status = settings.reset(self.state)
        self.assertEqual(status, 200, r)
        self.assertTrue(during and set(during) == {"refused"}, during)
        self.assertEqual(self.other_thread_writes("projects.json"), ["refused"], "until the restart")
        self.assertEqual([p.name for p in self.state.iterdir()], [Path(r["moved_to"]).name], "the folder holds what was set aside and nothing else")
        self.assertEqual(sorted(p.name for p in Path(r["moved_to"]).iterdir()), ["before.json", "state.json", "users.json"])
        # Another folder's files are nobody's business.
        elsewhere = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, elsewhere, True)
        statefile.write_json(os.path.join(elsewhere, "x.json"), {})
        self.assertEqual(json.loads(Path(elsewhere, "x.json").read_text()), {})

    def test_a_reset_that_could_not_begin_lets_writes_go_on(self):
        os.chmod(self.state, 0o555)
        self.addCleanup(os.chmod, self.state, 0o755)
        r, status = settings.reset(self.state)
        os.chmod(self.state, 0o755)
        if status == 200:
            self.skipTest("this account writes into a read-only folder")
        self.assertEqual(status, 500)
        self.assertIn("could not move the state aside", r["error"])
        self.assertEqual(self.other_thread_writes("projects.json"), ["written"])


if __name__ == "__main__":
    unittest.main()
