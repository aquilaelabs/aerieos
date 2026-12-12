"""The root agent asks a binary for its version as the account that owns
it, as root only where the binary and every folder above it are root's
alone, and as nobody otherwise (a build or a session could replace
the toolchain store's java or its own claude, which root ran). The name is
looked at once and the file it led to is what runs: a link in a store the
jobs account writes could otherwise be pointed at a root-owned program for
the look and at its own file for the run."""
import os
import shutil
import stat
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "agent"))
from aerieos_agent import base  # noqa: E402

ROOTS = {"user": 65534, "group": 65534, "extra_groups": []}


def st(uid, mode, kind=stat.S_IFREG):
    return mock.Mock(st_uid=uid, st_gid=uid, st_mode=kind | mode)


class ProbeAs(unittest.TestCase):
    def as_(self, uid, mode, folders=None):
        """What a root agent decides for /s/jdk/bin/java, owned by `uid`
        with `mode`, its folders root's 755 unless `folders` says."""
        folders = folders or {}

        def stat_of(p):
            if p == "/s/jdk/bin/java":
                return st(uid, mode)
            return folders.get(p) or st(0, 0o755, stat.S_IFDIR)
        with mock.patch.object(base.os, "geteuid", return_value=0), \
                mock.patch.object(base.os.path, "realpath", lambda p: p), \
                mock.patch.object(base.os, "stat", stat_of):
            return base._probe_as("/s/jdk/bin/java")

    def test_a_binary_an_account_owns_runs_as_that_account(self):
        self.assertEqual(self.as_(1001, 0o755), {"executable": "/s/jdk/bin/java", "user": 1001, "group": 1001, "extra_groups": []})

    def test_one_root_owns_that_others_may_write_runs_as_nobody(self):
        self.assertEqual(self.as_(0, 0o775)["user"], 65534)
        self.assertEqual(self.as_(0, 0o757)["user"], 65534)

    def test_one_root_owns_in_a_folder_an_account_writes_runs_as_nobody(self):
        self.assertEqual(self.as_(0, 0o755, {"/s/jdk": st(1001, 0o755, stat.S_IFDIR)})["user"], 65534)
        self.assertEqual(self.as_(0, 0o755, {"/s": st(0, 0o777, stat.S_IFDIR)})["user"], 65534)

    def test_one_root_alone_may_write_runs_as_root(self):
        self.assertEqual(self.as_(0, 0o755), {"executable": "/s/jdk/bin/java"})

    def test_nothing_there_runs_as_nobody(self):
        with mock.patch.object(base.os, "geteuid", return_value=0):
            self.assertEqual(base._probe_as("/nowhere/at/all/java"), ROOTS)

    def test_not_root_changes_nothing(self):
        with mock.patch.object(base.os, "geteuid", return_value=1000):
            self.assertEqual(base._probe_as("/bin/sh"), {})

    def test_a_link_runs_the_file_it_led_to_when_looked_at(self):
        true = os.path.realpath(shutil.which("true") or "/bin/true")
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        link = os.path.join(d, "java")
        os.symlink(true, link)                  # the account's link, to a program root's alone
        ran = []

        def run(argv, **kw):
            ran.append((argv, kw))
            return mock.Mock(communicate=lambda timeout=None: ("1.0", ""), returncode=0)
        with mock.patch.object(base.os, "geteuid", return_value=0), mock.patch.object(base.subprocess, "Popen", run):
            self.assertEqual(base._probe([link, "--version"]), ("1.0", ""))
        argv, kw = ran[0]
        self.assertEqual(argv, [link, "--version"], "the name it was asked by is its argv[0]")
        self.assertEqual(kw.get("executable"), true, "and what runs is the file the look found, whatever the link says by then")
        if base._root_alone(true):
            self.assertNotIn("user", kw)
        else:
            self.assertEqual(kw.get("user"), 65534)

    def test_a_probe_that_never_answers_is_ended_with_what_it_started(self):
        # A tool that is a script waits in something it forked (Flutter's
        # start, for a lock its store never grants): ended alone at the
        # limit, what it forked stayed, one more at every census.
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        tool, said = os.path.join(d, "tool"), os.path.join(d, "forked")
        with open(tool, "w") as f:
            # The forked shell's own id: inside it $$ is still its parent's.
            f.write(f"#!/bin/sh\n( sh -c 'echo $PPID' > {said}.tmp; mv {said}.tmp {said}; while :; do sleep 0.1; done ) &\nwait\n")
        os.chmod(tool, 0o755)
        out = base._probe([tool, "--version"], timeout=1)
        self.assertEqual(out, ("", "did not answer within 1s"))
        with open(said) as f:
            forked = int(f.read())

        def gone(pid):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return True
            except PermissionError:
                return False
            # Still there: a zombie nobody has waited for is gone all the same.
            try:
                with open(f"/proc/{pid}/stat") as f:
                    return f.read().rsplit(")", 1)[1].split()[0] == "Z"
            except OSError:
                return True
        import time
        end = time.time() + 5
        while not gone(forked) and time.time() < end:
            time.sleep(0.1)
        self.assertTrue(gone(forked), "what the probe's tool forked is ended with it")

    def test_a_tool_that_answers_is_read_as_before(self):
        self.assertEqual(base._probe(["/bin/sh", "-c", "echo 3.2.1"]), ("3.2.1", ""))
        self.assertEqual(base._probe(["/bin/sh", "-c", "echo odd >&2; exit 3"]), ("odd", ""))
        out, dead = base._probe(["/bin/sh", "-c", "kill -9 $$"])
        self.assertEqual((out, dead), ("", "died on signal 9"))
        self.assertIn("No such file", base._probe([os.path.join(tempfile.gettempdir(), "no-such-tool-here")])[1])


if __name__ == "__main__":
    unittest.main()
