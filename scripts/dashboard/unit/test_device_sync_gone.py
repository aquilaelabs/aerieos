"""The device door takes several removals in one call, as the agent's door
does: a companion's sync sends a batch of them as sync's gone action, each
answered as a single removal is, for a space its person may edit and no
other."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import db       # noqa: E402
import devices  # noqa: E402


class Gone(unittest.TestCase):
    def setUp(self):
        db.configure(state=tempfile.mkdtemp())
        self.auth = {"device": "d_1", "name": "PC", "kind": "pc", "account": {"name": "ann", "uid": "u_0000000a"}}
        self.access = {"alpha": "rw", "beta": "r"}
        p = mock.patch.object(devices, "ACCESS", lambda account, project: self.access.get(project, ""))
        p.start()
        self.addCleanup(p.stop)
        self.asked = []
        self.real = devices.wssync.gone

        def gone(nid, project, paths):
            self.asked.append((nid, project, paths))
            return {"results": [{"ok": True, "rev": 7, "code": 200} for _ in paths]}, 200
        p = mock.patch.object(devices.wssync, "gone", gone)
        p.start()
        self.addCleanup(p.stop)

    def test_a_batch_of_removals_is_taken_as_the_devices_own(self):
        paths = [["a.txt", "0" * 64], ["b/c.txt", "1" * 64]]
        r, code = devices.verb("sync", self.auth, {"action": "gone", "project": "alpha", "paths": paths})
        self.assertEqual((code, len(r["results"])), (200, 2))
        self.assertEqual(self.asked, [(devices.wssync.DEV + "d_1", "alpha", paths)])

    def test_a_space_read_only_for_the_person_takes_none(self):
        for project in ("beta", "gamma"):
            r, code = devices.verb("sync", self.auth, {"action": "gone", "project": project, "paths": [["a", ""]]})
            self.assertEqual(code, 403, project)
        self.assertEqual(self.asked, [])

    def test_the_batchs_own_limits_are_the_agent_doors(self):
        with mock.patch.object(devices.wssync, "gone", self.real):
            r, code = devices.verb("sync", self.auth, {"action": "gone", "project": "alpha", "paths": []})
        self.assertEqual(code, 400)

    def test_an_action_the_door_does_not_take_is_still_refused(self):
        r, code = devices.verb("sync", self.auth, {"action": "nothing", "project": "alpha"})
        self.assertEqual((code, r["error"]), (400, "no such sync action: nothing"))


if __name__ == "__main__":
    unittest.main()
