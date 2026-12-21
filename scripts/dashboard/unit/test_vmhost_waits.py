"""A stick's boot before its system pool is there says so in the VM host
feature's report: libvirtd is held until the pool is ready, and the row
then names the way on where an Install failed with a bare exit 1."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import agentpkg  # noqa: E402

CENSUS = agentpkg.load("aerieos_agent_vmhost_waits").module("census")


class Waits(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.hold, self.ready = os.path.join(self.d, "hold.conf"), os.path.join(self.d, "ready")
        for name, val in (("STICK_HOLD", self.hold), ("POOL_READY", self.ready)):
            p = mock.patch.object(CENSUS, name, val)
            p.start()
            self.addCleanup(p.stop)

    def vm(self):
        return CENSUS.features_now()["vmhost"]

    def test_an_installed_disk_says_nothing(self):
        self.assertNotIn("waits", self.vm())

    def test_a_stick_without_its_pool_waits_for_it(self):
        open(self.hold, "w").close()
        self.assertEqual(self.vm().get("waits"), "pool")

    def test_and_no_longer_once_the_pool_is_ready(self):
        open(self.hold, "w").close()
        open(self.ready, "w").close()
        self.assertNotIn("waits", self.vm())


if __name__ == "__main__":
    unittest.main()
