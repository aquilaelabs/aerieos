"""A rebuild is recorded as the commit it built, not the one the tree is on
when it ends.

With commits made while a build ran, the record took the tree's HEAD as the
build finished, and `aerie devapp rebuild` said "rebuilt from commit X" for a
commit the instance was built before. The build's own step says the commit
it is made from as it begins, and that is what the record keeps."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import devactions  # noqa: E402
import devapp  # noqa: E402
import statefile  # noqa: E402

GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


class Queue:
    def __init__(self, log):
        self.log = log

    def job_tail(self, _job_id, n=4000, chunks=40):
        del chunks
        return self.log[-n:]


class BuiltCommit(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def git(self, *a):
        return subprocess.run(["git", "-C", str(self.tmp), *a], env=GIT_ENV, capture_output=True, text=True,
                              check=True, timeout=60).stdout.strip()

    def test_a_builds_step_says_the_commit_it_is_made_from_and_the_other_steps_do_not(self):
        self.git("init", "-q")
        self.git("commit", "-q", "--allow-empty", "-m", "one")
        head = self.git("rev-parse", "HEAD")
        said = subprocess.run(devactions._stamped(str(self.tmp), say=True) + ["sh", "-c", 'echo "rev=$AERIE_BUILD_REV"'],
                              capture_output=True, text=True, check=True, timeout=60).stdout
        self.assertEqual(said, f"{devactions.BUILDING} {head}\nrev={head}\n")
        quiet = subprocess.run(devactions._stamped(str(self.tmp)) + ["sh", "-c", 'echo "rev=$AERIE_BUILD_REV"'],
                               capture_output=True, text=True, check=True, timeout=60).stdout
        self.assertEqual(quiet, f"rev={head}\n")

    def test_a_folder_that_is_no_repository_says_none_and_still_runs(self):
        out = subprocess.run(devactions._stamped(str(self.tmp), say=True) + ["echo", "ran"],
                             capture_output=True, text=True, check=True, timeout=60, env=GIT_ENV).stdout
        self.assertEqual(out, "ran\n")

    def test_the_commit_is_read_from_the_jobs_log(self):
        job = {"id": "j1", "spec": {"project": "alpha", "action": "rebuild"}}
        log = (f"$ sh -c ...\n{devactions.BUILDING} be79768aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\n"
               "#1 [internal] load build definition\n a line that says building commit 1234567 in passing\n")
        with mock.patch.object(devapp, "queue", Queue(log)), mock.patch.object(devapp, "is_file_source", lambda p: False):
            self.assertEqual(devactions._built_commit(job), "be79768")
            self.assertEqual(devactions._built_commit({"id": "j1", "spec": {"project": "alpha", "ship": "run"}}), "")
        with mock.patch.object(devapp, "queue", Queue("no word of it\n")), \
                mock.patch.object(devapp, "is_file_source", lambda p: False):
            self.assertEqual(devactions._built_commit(job), "")
        with mock.patch.object(devapp, "queue", Queue(log)), mock.patch.object(devapp, "is_file_source", lambda p: True):
            self.assertEqual(devactions._built_commit(job), "", "a written container's revision is its definition")

    def test_the_record_keeps_the_commit_the_build_named(self):
        was = (devapp.FILE, devapp.write_json)
        self.addCleanup(lambda: (setattr(devapp, "FILE", was[0]), setattr(devapp, "write_json", was[1])))
        devapp.FILE, devapp.write_json = self.tmp / "devapps.json", statefile.write_json
        devapp.FILE.write_text(json.dumps({"alpha": {"main": {"rev": "0000000"}}}))
        with mock.patch.object(devapp, "built_rev", lambda p, i=None: "9e282a7"), \
                mock.patch.object(devapp, "daemon_id", lambda: "d"), mock.patch.object(devapp, "_uid", lambda: "u"):
            self.assertTrue(devactions._record_build("alpha", "main", "be79768"))
            self.assertEqual(json.loads(devapp.FILE.read_text())["alpha"]["main"]["rev"], "be79768")
            # ...and the tree's own where the build named none.
            self.assertTrue(devactions._record_build("alpha", "main"))
            self.assertEqual(json.loads(devapp.FILE.read_text())["alpha"]["main"]["rev"], "9e282a7")

    def test_a_finished_rebuild_is_recorded_from_its_log(self):
        with open(os.path.join(os.path.dirname(devactions.__file__), "devactions.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn("_record_build(project, instance, _built_commit(job))", src)
        self.assertIn('"argv": _stamped(pdir, say=True) + base + ["build"]', src)


if __name__ == "__main__":
    unittest.main()
