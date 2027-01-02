"""An instance whose compose file is gone from its tree, or empty there, is
still taken down and removed: by its name alone. The node was sent the
empty file and told to read it, compose stopped on "empty compose file",
and the container could be neither stopped nor removed."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import devapp  # noqa: E402
import devactions  # noqa: E402


def write_json(path, d):
    with open(path, "w") as f:
        json.dump(d, f)


class DownWithoutItsFile(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="downfile-"))
        self.was = {k: getattr(devapp, k, None) for k in
                    ("WORKSPACE", "STATE", "FILE", "OWNERS", "ENVDIR", "write_json", "label_of")}
        ws, st = self.tmp / "ws", self.tmp / "state"
        st.mkdir()
        devapp.configure(workspace=ws, state=st, write_json=write_json)
        self.file = ws / "alpha" / "compose.yml"
        self.file.parent.mkdir(parents=True)
        self.file.write_text("services:\n  web:\n    build: .\n")
        self.assertTrue(devapp.create_instance("alpha", "web-a").get("ok"))
        # Nothing here asks a docker program what the file means, or waits
        # on a version a scratch tree does not have.
        for name, stand in (("_run", lambda *a, **k: {"code": 1, "out": "", "err": ""}),
                            ("_build_env", lambda *a, **k: {})):
            p = mock.patch.object(devapp, name, stand)
            p.start()
            self.addCleanup(p.stop)
        self.named = [devapp.DOCKER, "compose", "--project-name", devapp._pname("alpha", "web-a"),
                      "down", "--remove-orphans"]

    def tearDown(self):
        for k, v in self.was.items():
            setattr(devapp, k, v)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def argv(self, action):
        steps = devactions._plan("alpha", "web-a", action)
        self.assertEqual([s["name"] for s in steps], ["stopping"])
        return steps[0]["argv"]

    def test_with_its_file_the_down_reads_it(self):
        for action in ("down", "remove"):
            self.assertIn("{cdir}/docker-compose.yml", self.argv(action))

    def test_its_file_gone_it_is_taken_down_by_name(self):
        self.file.unlink()
        self.assertEqual(devactions._plan_spec("alpha", "web-a", "remove")["files"]["docker-compose.yml"], "")
        for action in ("down", "remove"):
            self.assertEqual(self.argv(action), self.named)

    def test_taken_down_by_name_the_step_keeps_the_builds_variables(self):
        self.file.unlink()
        with mock.patch.object(devapp, "_build_env", lambda *a, **k: {"AERIE_BUILD_REV": "abc"}):
            for action in ("down", "rebuild"):
                stop = [s for s in devactions._plan("alpha", "web-a", action) if s["name"] == "stopping"]
                self.assertEqual([s["env"].get("AERIE_BUILD_REV") for s in stop], ["abc"])

    def test_an_empty_file_is_the_same(self):
        self.file.write_text("\n")
        for action in ("down", "remove"):
            self.assertEqual(self.argv(action), self.named)

    def test_the_controllers_own_runner_does_as_the_plan_does(self):
        self.assertIn(str(self.file), devactions._down_argv("alpha", "web-a"))
        self.file.unlink()
        self.assertEqual(devactions._down_argv("alpha", "web-a"), self.named)


if __name__ == "__main__":
    unittest.main()
