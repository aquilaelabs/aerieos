"""Nobody runs through a schedule what they may not run as a job.

The Schedules page's save and run asked Schedules Write and nothing else.
Through a role of their own a person scheduled, and ran at once, a script
as root on a sandbox node (every other root there is an administrator's to
allow) and as a job on any node, whatever Jobs their roles held. A
schedule that runs as root or as one of the system's own jobs is an
administrator's, and anybody else's runs on a node they hold Jobs Write
on."""
import inspect
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import roles    # noqa: E402
import server   # noqa: E402
import users    # noqa: E402


def write_json(p, d, mode=0o644):
    with open(p, "w") as f:
        json.dump(d, f)


class NotTheirs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        roles.configure(state=self.tmp, write_json=write_json)
        users.configure(state=self.tmp, write_json=write_json)
        roles.set_role("cron", "global", {"schedules": "write"})
        roles.set_role("runs", "global", {"schedules": "write", "jobs": "read"}, only={"jobs": {"n_1": "write"}})
        with users._lock:
            d = users.load()
            d["users"] = {
                "boss": {"uid": "u_1", "role": "owner", "projects": ["*"]},
                "sam": {"uid": "u_2", "role": "user", "projects": [], "roles": ["cron"]},
                "ria": {"uid": "u_3", "role": "user", "projects": [], "roles": ["runs"]},
            }
            users._save(d)
        self.boss, self.sam, self.ria = (users.get(n) for n in ("boss", "sam", "ria"))
        p = mock.patch.object(server.nodes, "node", lambda nid: {"id": nid, "name": {"n_1": "one", "n_2": "two"}.get(nid, nid)})
        p.start()
        self.addCleanup(p.stop)

    def said(self, who, **s):
        return server.schedule_not_theirs(who, {"as": "job", "node": "n_1", **s})

    def test_root_and_the_systems_own_are_an_administrators(self):
        for who in (self.sam, self.ria):
            self.assertIn("is an administrator's to save or run", self.said(who, **{"as": "root"}))
            self.assertIn("is an administrator's to save or run", self.said(who, system={"apply": "storage-array"}))
        self.assertEqual(self.said(self.boss, **{"as": "root"}), "")
        self.assertEqual(self.said(self.boss, system={"apply": "storage-array"}), "")

    def test_a_job_runs_where_its_author_holds_jobs_write(self):
        self.assertEqual(self.said(self.ria), "", "Jobs Write on that node")
        self.assertIn("do not give Jobs Write on two", self.said(self.ria, node="n_2"))
        self.assertIn("do not give Jobs Write on one", self.said(self.sam), "Schedules Write alone runs nowhere")
        self.assertEqual(self.said(self.boss, node="n_2"), "")
        # One with no node yet is saved, and cannot be run until it has one.
        self.assertEqual(self.said(self.sam, node=""), "")

    def test_a_spaces_own_schedule_is_its_spaces_to_judge(self):
        self.assertEqual(server.schedule_not_theirs(self.sam, {"space": "alpha", "node": "n_2", "as": "job"}), "")

    def test_the_route_asks_before_a_save_and_a_run_of_the_record_as_it_would_stand(self):
        body = inspect.getsource(server.Handler._schedules)
        self.assertIn('if act in ("save", "run"):', body)
        self.assertIn("schedule_not_theirs(self._who() or {}, after)", body)
        self.assertLess(body.index("schedule_not_theirs("), body.index("schedules.save(req, by)"))
        self.assertLess(body.index("schedule_not_theirs("), body.index("schedules.fire("))
        # What a save changes is read into the record it is judged as.
        self.assertIn('for k in ("as", "node", "system") if k in req', body)


if __name__ == "__main__":
    unittest.main()
