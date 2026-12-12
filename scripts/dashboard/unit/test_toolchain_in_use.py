"""A toolchain update or removal on a node is refused while anything runs
from it, naming whose: an update replaces files in
place, and a session's build or emulator running from them breaks under it."""
import os
import shutil
import subprocess
import tempfile
import time
import unittest
import agentpkg  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
agent = agentpkg.load("aerieos_agent_tc")
agent.log = lambda *a, **k: None


class InUse(unittest.TestCase):
    def setUp(self):
        self.store = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.store, ignore_errors=True)
        os.makedirs(os.path.join(self.store, "jdk", "bin"))
        os.makedirs(os.path.join(self.store, "android", "emulator"))
        os.makedirs(os.path.join(self.store, "android", "platforms", "android-36"))

    def test_where_each_kind_lives(self):
        s = self.store
        self.assertEqual(agent.tc_dir(s, "jdk", {"source": {"kind": "tarball"}}, "remove"), os.path.join(s, "jdk"))
        self.assertEqual(agent.tc_dir(s, "android:emulator", {"source": {"package": "emulator"}}, "install"),
                         os.path.join(s, "android", "emulator"))
        # Not installed: nothing to pull out from under anybody.
        self.assertEqual(agent.tc_dir(s, "node", {"source": {"kind": "tarball"}}, "install"), "")
        # A new platform level installs beside the old.
        self.assertEqual(agent.tc_dir(s, "android:platforms", {"source": {"package": "platforms", "versioned": True}},
                                      "install"), "")

    def test_a_process_running_from_it_is_named_with_its_project(self):
        d = os.path.join(self.store, "jdk")
        p = subprocess.Popen(["sleep", "30"], cwd=d, env={**os.environ, "AERIE_PROJECT": "Sample-TaskBoard"})
        self.addCleanup(p.kill)
        time.sleep(0.2)
        users = agent.tc_users(d)
        mine = [u for u in users if u["pid"] == p.pid]
        self.assertEqual(len(mine), 1, users)
        self.assertEqual(mine[0]["project"], "Sample-TaskBoard")
        said = agent.tc_users_said("jdk", mine).splitlines()
        # Who, with the pid and the session, on a line of its own...
        self.assertEqual(said[0], f"  in use by sleep (pid {p.pid}, Sample-TaskBoard's session)")
        # ...and the refusal a page shows: one sentence, no pid, no program.
        self.assertEqual(said[-1], "refused: jdk is in use, so it was left as it is: try again once that has finished")

    def test_an_install_of_what_is_there_is_an_update_by_the_verb_that_works(self):
        """Swift on a node: an
        install of a toolchain that is there already is `update` where that
        verb knows the recipe, and a remove and the install where it does
        not or the recipe refuses an existing directory; one not installed,
        or a versioned Android package, is the one verb."""
        s = self.store
        os.makedirs(os.path.join(s, "swift"))
        os.makedirs(os.path.join(s, "python"))
        self.assertEqual(agent.tc_verbs(s, "jdk", {"source": {"kind": "tarball"}}, "install"), ["remove", "install"])
        self.assertEqual(agent.tc_verbs(s, "jdk", {"source": {"kind": "tarball"}}, "remove"), ["remove"])
        self.assertEqual(agent.tc_verbs(s, "swift", {"updatable": True, "source": {"kind": "tarball", "fresh_only": True}}, "install"),
                         ["update"], "updatable and fresh_only both: update knows swift (it went to install, which refused)")
        self.assertEqual(agent.tc_verbs(s, "python", {"updatable": True, "source": {"kind": "script", "fresh_only": True}}, "install"),
                         ["remove", "install"], "update does not know python, whatever the catalog says")
        self.assertEqual(agent.tc_verbs(s, "node", {"source": {"kind": "tarball"}}, "install"), ["install"], "not there yet")
        self.assertEqual(agent.tc_verbs(s, "android:emulator", {"source": {"package": "emulator"}, "updatable": True}, "install"),
                         ["update"], "sdkmanager updates an installed android package")
        self.assertEqual(agent.tc_verbs(s, "android:platforms", {"source": {"package": "platforms", "versioned": True}}, "install"),
                         ["install"], "a new level installs beside the old")

    def test_what_a_person_chose_to_end_is_ended_and_nothing_else(self):
        """The row's End these and update: the pids the refusal named and
        the person read are ended where they still use the folder; another
        holder stands, and a pid that uses nothing there is never touched."""
        d = os.path.join(self.store, "jdk")
        named = subprocess.Popen(["sleep", "30"], cwd=d)
        other = subprocess.Popen(["sleep", "30"], cwd=d)
        outside = subprocess.Popen(["sleep", "30"], cwd=self.store)
        for p in (named, other, outside):
            self.addCleanup(p.wait)
            self.addCleanup(p.kill)
        time.sleep(0.2)
        said = []
        was, agent.os.geteuid = agent.os.geteuid, lambda: 0
        try:
            left = agent.tc_end_named(d, agent.tc_users(d), [named.pid, outside.pid], said.append)
        finally:
            agent.os.geteuid = was
        self.assertEqual([u["pid"] for u in left], [other.pid], "the one not named still holds it")
        named.wait(timeout=5)
        self.assertIsNone(outside.poll(), "a pid that uses nothing in the folder was left alone")
        self.assertIn(f"sleep (pid {named.pid})", said[0])
        self.assertNotIn(str(outside.pid), said[0])

    def test_ending_is_roots_alone(self):
        d = os.path.join(self.store, "jdk")
        p = subprocess.Popen(["sleep", "30"], cwd=d)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        time.sleep(0.2)
        if os.geteuid() == 0:
            self.skipTest("run as an account that is not root")
        users, said = agent.tc_users(d), []
        self.assertEqual(agent.tc_end_named(d, users, [p.pid], said.append), users)
        self.assertIsNone(p.poll())
        # ...and the job's log says why nothing ended, so the refusal after
        # it is not the same sentence with no reason.
        self.assertIn("does not run as root", "".join(said))

    def test_an_interpreters_program_is_named_beside_it(self):
        d = os.path.join(self.store, "jdk")
        script = os.path.join(d, "pyright-langserver")
        with open(script, "w", encoding="utf-8") as f:
            f.write("sleep 30\n")
        p = subprocess.Popen(["sh", script, "--stdio"], cwd=d)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        time.sleep(0.2)
        mine = [u for u in agent.tc_users(d) if u["pid"] == p.pid]
        self.assertEqual(mine[0]["what"], "sh (pyright-langserver)", mine)

    def test_nothing_running_from_it_is_free(self):
        self.assertEqual(agent.tc_users(os.path.join(self.store, "android", "emulator")), [])


if __name__ == "__main__":
    unittest.main()
