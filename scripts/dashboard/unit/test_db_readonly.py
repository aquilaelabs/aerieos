"""db.open_readonly: a look at the store never makes it. A boot hook's
look at a new machine's /config ran before the controller's first start,
and the empty database it left there was a record to the state gate: the
folder read as an old build's and the controller never started on it."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.join(HERE, "..")
sys.path.insert(0, DASH)
import db  # noqa: E402
import stateversion  # noqa: E402


class ReadOnly(unittest.TestCase):
    def setUp(self):
        self.state = tempfile.mkdtemp(prefix="dbro-")
        self.addCleanup(shutil.rmtree, self.state, True)

    def test_a_look_at_a_folder_with_no_store_makes_none(self):
        with self.assertRaises(FileNotFoundError):
            db.open_readonly(self.state)
        self.assertEqual(os.listdir(self.state), [], "nothing was written")
        self.assertFalse(stateversion.used(self.state), "the folder is still a fresh one to the state gate")

    def test_a_store_that_is_there_is_opened(self):
        db.configure(state=self.state)
        db.script("CREATE TABLE kept (x INTEGER);\n\nINSERT INTO kept (x) VALUES (1);\n")
        db.open_readonly(self.state)
        self.assertEqual(db._rows("SELECT x FROM kept"), [{"x": 1}])

    def test_the_boots_docker_probe_leaves_a_new_folder_fresh(self):
        # The hook's own probe, as 47-docker.sh runs it, before any start.
        probe = os.path.join(DASH, "..", "lib", "docker-probe.py")
        r = subprocess.run([sys.executable, probe, os.path.join(DASH, "devapp.py")], capture_output=True, text=True, timeout=60,
                           env={**os.environ, "DASHBOARD_STATE": self.state, "WORKSPACE": self.state})
        self.assertNotIn("Traceback", r.stderr, r.stderr[-400:])
        self.assertFalse(stateversion.used(self.state), f"left behind: {os.listdir(self.state)}")
        self.assertEqual(stateversion.refusal(self.state), "", "and the controller may start on it")


if __name__ == "__main__":
    unittest.main()
