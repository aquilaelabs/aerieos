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

    def test_the_build_says_the_version_it_is_stamped_with_or_why_it_has_none(self):
        self.git("init", "-q")
        self.git("commit", "-q", "--allow-empty", "-m", "one")
        head = self.git("rev-parse", "HEAD")
        run = lambda argv, **env: subprocess.run(argv + ["echo", "ran"], capture_output=True, text=True,  # noqa: E731
                                                 check=True, timeout=60, env={**GIT_ENV, **env}).stdout
        self.assertEqual(run(devactions._stamped(str(self.tmp), say=True), AERIE_BUILD_VERSION="0.9.0-dev.7+abc1234"),
                         f"{devactions.BUILDING} {head}\nstamped as version 0.9.0-dev.7+abc1234\nran\n")
        note = "the version was not read as it should be: OSError: [Errno 116] Stale file handle"
        self.assertEqual(run(devactions._stamped(str(self.tmp), say=True, note=note)),
                         f"{devactions.BUILDING} {head}\n{note}\nran\n")
        self.assertEqual(run(devactions._stamped(str(self.tmp), note=note)), "ran\n", "only a build says it")

    def test_why_the_version_could_not_be_read_is_handed_to_the_caller(self):
        class Raises:
            @staticmethod
            def render(_project):
                raise OSError(116, "Stale file handle")

        class Fine:
            @staticmethod
            def render(_project):
                return {"forms": {"semver": "1.2.0-dev.3+abc1234", "file": "1.2.0-dev.3-abc1234"}}

        (self.tmp / "ws").mkdir()
        devapp._VERSIONED.discard("alpha")
        self.addCleanup(devapp._VERSIONED.discard, "alpha")
        with mock.patch.object(devapp, "WORKSPACE", self.tmp / "ws"), mock.patch.object(devapp, "VERSION_AGAIN_S", 0), \
                mock.patch.object(devapp, "_node_env", lambda p, i=None, data=True: {}), \
                mock.patch.object(devapp, "_read_rec", lambda p, i=None: {}):
            with mock.patch.dict(sys.modules, {"version": Raises}):
                said = []
                env = devapp._build_env("alpha", "main", said)
                self.assertNotIn("AERIE_BUILD_VERSION", env)
                self.assertEqual(said, ["OSError: [Errno 116] Stale file handle"])
                self.assertNotIn("AERIE_BUILD_VERSION", devapp._build_env("alpha", "main"), "and asked without a list")
            with mock.patch.dict(sys.modules, {"version": Fine}):
                said = []
                env = devapp._build_env("alpha", "main", said)
                self.assertEqual((env["AERIE_BUILD_VERSION"], env["AERIE_BUILD_TAG"], said),
                                 ("1.2.0-dev.3+abc1234", "1.2.0-dev.3-abc1234", []))

    def test_a_version_read_without_its_file_is_read_again_before_git_s_description_is_taken(self):
        class Flaky:
            calls = 0
            good_after = 1

            @classmethod
            def render(cls, _project):
                cls.calls += 1
                if cls.calls > cls.good_after:
                    return {"forms": {"semver": "1.2.0-dev.3+abc1234", "file": "1.2.0-dev.3-abc1234"}}
                return {"forms": {"semver": "v1.1.0-84-gabc1234", "file": None}}

        (self.tmp / "ws" / "alpha").mkdir(parents=True)
        devapp._VERSIONED.discard("alpha")
        self.addCleanup(devapp._VERSIONED.discard, "alpha")
        with mock.patch.object(devapp, "WORKSPACE", self.tmp / "ws"), mock.patch.object(devapp, "VERSION_AGAIN_S", 0), \
                mock.patch.object(devapp, "_git_read", lambda *a, **k: {"code": 1, "out": ""}), \
                mock.patch.dict(sys.modules, {"version": Flaky}):
            # No VERSION file anywhere: git's description is the version, asked once.
            self.assertEqual(devapp._version_forms("alpha"), ({"semver": "v1.1.0-84-gabc1234", "file": None}, ""))
            self.assertEqual(Flaky.calls, 1)
            # The tree holds one: the read without it is taken for a moment's failure and asked again.
            (self.tmp / "ws" / "alpha" / "VERSION").write_text("1.2.0\n")
            Flaky.calls = 0
            forms, why = devapp._version_forms("alpha")
            self.assertEqual((forms["semver"], why, Flaky.calls), ("1.2.0-dev.3+abc1234", "", 2))
            # ...and once read from its file, a later read without it is asked again with the file gone too.
            (self.tmp / "ws" / "alpha" / "VERSION").unlink()
            Flaky.calls, Flaky.good_after = 0, 99
            forms, why = devapp._version_forms("alpha")
            self.assertEqual((forms["semver"], Flaky.calls), ("v1.1.0-84-gabc1234", 3))
            self.assertIn("its VERSION file could not be read", why)
            self.assertIn("v1.1.0-84-gabc1234", why)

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
        self.assertIn('"argv": _stamped(pdir, say=True, note=', src)


if __name__ == "__main__":
    unittest.main()
