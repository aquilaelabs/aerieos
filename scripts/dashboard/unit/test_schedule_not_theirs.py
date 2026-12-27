"""Nobody runs through a schedule what they may not run as a job.

The Schedules page's save and run asked Schedules Write and nothing else.
Through a role of their own a person scheduled, and ran at once, a script
as root on a sandbox node (every other root there is an administrator's to
allow) and as a job on any node, whatever Jobs their roles held. A
schedule that runs as root or as one of the system's own jobs is an
administrator's, and anybody else's runs on a node they hold Jobs Write
on. A space's own is for whoever may change that space's containers."""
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
            self.assertIn("is an administrator's to save, run or remove", self.said(who, **{"as": "root"}))
            self.assertIn("is an administrator's to save, run or remove", self.said(who, system={"apply": "storage-array"}))
        self.assertEqual(self.said(self.boss, **{"as": "root"}), "")
        self.assertEqual(self.said(self.boss, system={"apply": "storage-array"}), "")

    def test_a_job_runs_where_its_author_holds_jobs_write(self):
        self.assertEqual(self.said(self.ria), "", "Jobs Write on that node")
        self.assertIn("do not give Jobs Write on two", self.said(self.ria, node="n_2"))
        self.assertIn("do not give Jobs Write on one", self.said(self.sam), "Schedules Write alone runs nowhere")
        self.assertEqual(self.said(self.boss, node="n_2"), "")
        # One with no node yet is saved, and cannot be run until it has one.
        self.assertEqual(self.said(self.sam, node=""), "")

    def test_a_spaces_own_schedule_is_for_who_may_change_its_containers(self):
        roles.set_role("boats", "projects", {"projects": "read", "containers": "write"})
        with users._lock:
            d = users.load()
            d["users"]["dee"] = {"uid": "u_4", "role": "user", "projects": ["alpha"], "roles": ["cron"], "project_roles": {"alpha": ["boats"]}}
            users._save(d)
        its = {"project": "alpha", "space": {"does": "rebuild"}, "as": "job"}
        self.assertTrue(server.schedule_not_theirs(self.sam, its), "Schedules Write and nothing on the space")
        self.assertEqual(server.schedule_not_theirs(users.get("dee"), its), "")
        self.assertTrue(server.schedule_not_theirs(users.get("dee"), {**its, "project": "beta"}), "another space's")
        self.assertEqual(server.schedule_not_theirs(self.boss, its), "")

    def ask(self, who, act, was, **req):
        """One press of the Schedules page by `who` on a record that stands
        as `was`: what was answered, and what was done."""
        done = []
        h = mock.Mock(spec=server.Handler)
        h._refused.return_value = False
        h._who.return_value = who
        h._principal.return_value = "person"
        h._json.side_effect = lambda body, code=200: (code, body)
        h._result.side_effect = lambda r: (200, r)
        with mock.patch.object(server.schedules, "get", lambda i: dict(was) if was else None), \
                mock.patch.object(server.schedules, "save", lambda r, by: done.append("save") or {"schedule": {"id": "s_1"}}), \
                mock.patch.object(server.schedules, "remove", lambda i: done.append("remove") or {"ok": True}), \
                mock.patch.object(server.schedules, "fire", lambda *a, **k: done.append("fire") or {"ok": True}), \
                mock.patch.object(server.db, "audit"):
            code, body = server.Handler._schedules(h, {"action": act, "id": "s_1", **req})
        return code, body, done

    def test_the_route_holds_each_verb_to_it(self):
        root = {"id": "s_1", "as": "root", "node": "n_1"}
        space = {"id": "s_1", "project": "alpha", "space": {"does": "rebuild"}}
        for was in (root, space, {"id": "s_1", "node": "n_1", "system": {"apply": "storage-array"}}):
            for act in ("save", "run", "remove"):
                with self.subTest(was=was, act=act):
                    code, body, done = self.ask(self.ria, act, was)
                    self.assertEqual((code, done), (403, []), body)
                    self.assertEqual(self.ask(self.boss, act, was)[0], 200)
        # A root one is not made a job by whoever may not run it, nor a job a root one.
        self.assertEqual(self.ask(self.ria, "save", root, **{"as": "job"})[::2], (403, []))
        self.assertEqual(self.ask(self.ria, "save", {"id": "s_1", "as": "job", "node": "n_1"}, **{"as": "root"})[::2], (403, []))
        self.assertEqual(self.ask(self.ria, "save", None, **{"as": "root", "node": "n_1"})[::2], (403, []))
        # Their own, on a node they hold, is theirs to save, run and remove.
        for act, did in (("save", "save"), ("run", "fire"), ("remove", "remove")):
            self.assertEqual(self.ask(self.ria, act, {"id": "s_1", "as": "job", "node": "n_1"})[::2], (200, [did]))


if __name__ == "__main__":
    unittest.main()
