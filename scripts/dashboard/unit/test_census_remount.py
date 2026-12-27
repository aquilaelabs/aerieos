"""A mount whose handle went stale is mounted again by the agent, where the
row told a person to re-export the share on the host: the export still
answered, and a new mount on the node was the whole cure."""
import errno
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agentpkg  # noqa: E402

census = agentpkg.load("census_remount").module("census")


class Remount(unittest.TestCase):
    def setUp(self):
        self.ran, self.cured = [], True
        census._remounted.clear()

        def run(argv, **kw):
            self.ran.append(argv)
            return types.SimpleNamespace(returncode=0, stdout="", stderr="")

        def statvfs(path):
            if not (self.cured and ["mount", path] in self.ran):
                raise OSError(errno.ESTALE, "Stale file handle")
        for target, name, stand in ((census.subprocess, "run", run), (census.os, "statvfs", statvfs),
                                    (census.os, "geteuid", lambda: 0), (census, "log", lambda msg: None),
                                    (census, "_run", lambda *a, **k: '[{"path": "/mnt/a", "mounted": true, "source": "h:/a"}]'),
                                    (census.os, "access", lambda *a: True)):
            p = mock.patch.object(target, name, stand)
            p.start()
            self.addCleanup(p.stop)

    def test_a_stale_mount_is_mounted_again_and_reads(self):
        got = census.mounts_now()
        self.assertEqual(self.ran, [["umount", "-l", "/mnt/a"], ["mount", "/mnt/a"]])
        self.assertNotIn("stale", got[0])
        self.assertNotIn("error", got[0])

    def test_one_the_host_keeps_stale_is_said_and_not_tried_every_census(self):
        self.cured = False
        got = census.mounts_now()
        self.assertTrue(got[0]["stale"])
        self.assertIn("mounting it again here did not cure it", got[0]["error"])
        census.mounts_now()
        self.assertEqual(len(self.ran), 2, "tried once, not on every census")

    def test_an_agent_that_is_not_root_changes_nothing(self):
        with mock.patch.object(census.os, "geteuid", lambda: 1000):
            got = census.mounts_now()
        self.assertEqual(self.ran, [])
        self.assertTrue(got[0]["stale"])


if __name__ == "__main__":
    unittest.main()
