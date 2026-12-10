"""A container removed while its build is under way stays removed: the two
writes that land late (a shipped build's started-marker, written once the
build node has parsed the compose file, and the env gate's wait for new
settings, written after the pull and the down) change a record that is
still there and never make one, and the gate's job says the container was
removed instead of succeeding."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import devactions  # noqa: E402
import devapp  # noqa: E402
import statefile  # noqa: E402


class Run:
    canceled = False

    def step(self, name):
        pass

    def line(self, text):
        pass

    def hold(self, proc):
        pass


class Queue:
    """The job queue as a shipped build's submit uses it."""

    def __init__(self):
        self.refused = []

    def first_up(self, nids):
        return nids[0], ""

    def job_add(self, by, where, kind, spec, project):
        return {"job": "j_1"}

    def job_release(self, jid, spec):
        return True

    def job_refuse(self, jid, why):
        self.refused.append(why)


class Now:
    """A thread that has run by the time start returns."""

    def __init__(self, target=None, **_kw):
        self.target = target

    def start(self):
        self.target()


class Removed(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.gated = []
        for target, name, value in (
                (devapp, "FILE", self.tmp / "devapps.json"), (devapp, "WORKSPACE", self.tmp), (devapp, "write_json", statefile.write_json),
                (devapp, "_bump", lambda: None), (devapp, "built_rev", lambda p, i: ""), (devapp, "work_tree", lambda p, i: None),
                (devapp, "_compose", lambda *a: ["true"]), (devapp, "_dev_data_env", lambda p, i: {}),
                (devapp, "_build_env", lambda p, i: {}), (devapp, "missing_env", lambda p, i: ["NEW"]),
                (devapp, "_gate_env", lambda p, i: self.gated.append((p, i))),
                (devactions, "_stamp", lambda rec, p, i, rev="": rec.update(rev="abc"))):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.keep({"alpha": {"main": {"rev": "old"}}})

    def keep(self, d):
        devapp.FILE.write_text(json.dumps(d))

    def kept(self):
        return json.loads(devapp.FILE.read_text())

    def rebuild(self, forget_at):
        """The rebuild on the controller's own runner, the record forgotten
        as the step `forget_at` runs."""
        def run(argv, **_k):
            return {"code": 0, "out": ""}

        def compose(project, instance, verb, *rest):
            if verb == forget_at:
                self.keep({})
            return ["true"]
        with mock.patch.object(devapp, "_run", run), mock.patch.object(devapp, "_compose", compose):
            return devactions._job_rebuild("alpha", "main", Run())

    def test_the_env_gate_waits_on_a_record_that_is_there(self):
        self.assertEqual(self.rebuild(""), {"state": "succeeded"})
        self.assertEqual(self.kept()["alpha"]["main"], {"rev": "abc", "await_env": True})
        self.assertEqual(self.gated, [("alpha", "main")])

    def test_removed_before_the_env_gate_it_is_not_made_again(self):
        for step in ("pull", "down"):
            self.keep({"alpha": {"main": {"rev": "old"}}})
            del self.gated[:]
            got = self.rebuild(step)
            self.assertEqual(got["state"], "failed", step)
            self.assertIn("removed from the Containers page", got["error"])
            self.assertEqual(self.kept(), {}, f"no record is made of one removed during {step}")
            self.assertEqual(self.gated, [], "and its env file is not written again")

    def ship(self, forget):
        q = Queue()

        def config(project, instance):
            if forget:
                self.keep({})
            return {}
        with mock.patch.object(devapp, "queue", q), mock.patch.object(devapp, "owner_of", lambda p, i: p), \
                mock.patch.object(devapp, "built_rev", lambda p, i: ""), \
                mock.patch.object(devapp, "nodes_of", lambda p: ["n_build"]), mock.patch.object(devapp, "node_name", lambda n: n), \
                mock.patch.object(devapp, "on_node", lambda nid: mock.MagicMock()), mock.patch.object(devapp, "_config", config), \
                mock.patch.object(devactions, "ship_binds", lambda p, cfg: []), \
                mock.patch.object(devactions, "_ship_build_spec", lambda p, i, j: {}), \
                mock.patch.object(devactions.threading, "Thread", Now):
            got = devactions._ship_submit("alpha", "main", "n_run")
        self.assertEqual((got.get("ok"), q.refused), (True, []))

    def test_a_shipped_build_marks_a_record_that_is_there(self):
        self.ship(forget=False)
        self.assertIn("building_since", self.kept()["alpha"]["main"])

    def test_removed_while_a_shipped_build_was_prepared_it_is_not_made_again(self):
        self.ship(forget=True)
        self.assertEqual(self.kept(), {})


if __name__ == "__main__":
    unittest.main()
