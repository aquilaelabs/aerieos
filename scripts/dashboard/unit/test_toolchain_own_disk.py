"""A tool that cannot run from a network share is kept on the node's own
disk: where its entry says so (source.local_disk), the node's toolchain store
is a share and the agent is root, its folder is made on the node's own disk, the job account's, and
mounted at its place in the store; put back after a restart; and taken away
with a failed install or a removal. The mount and the account's commands
are stood in for here (the root tier makes the real mount)."""
import os
import shutil
import tempfile
import unittest
from unittest import mock

import agentpkg  # noqa: E402

agent = agentpkg.load("aerieos_agent_own")
agent.log = lambda *a, **k: None
tc = agent.module("toolchains")
ROW = {"layout": {"tool": "bin/flutter"}, "source": {"kind": "git", "local_disk": "its tools take a lock that a network share refuses"}}
WHO = {"user": os.getuid(), "group": os.getgid()}


class OwnDisk(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.store = os.path.join(self.root, "store", "n_abcd")
        os.makedirs(self.store)
        self.own = os.path.join(self.root, "own")
        self.ran, self.said, self.mounted = [], [], set()
        self.fail = ""

        def run(who, argv, timeout=120):
            self.ran.append((bool(who), argv))
            if argv[0] == self.fail:
                return False, f"{argv[0]}: not permitted"
            if argv[0] == "mkdir":
                os.makedirs(argv[-1], exist_ok=True)
            elif argv[0] == "rm":
                shutil.rmtree(argv[-1], ignore_errors=True)
            elif argv[0] == "rmdir":
                os.rmdir(argv[-1])
            elif argv[0] == "mount":
                self.mounted.add(argv[-1])
            elif argv[0] == "umount":
                self.mounted.discard(argv[-1])
            return True, ""
        for name, value in (("OWN_ROOT", self.own), ("_as", run), ("_own_said", set())):
            p = mock.patch.object(tc, name, value)
            p.start()
            self.addCleanup(p.stop)
        for target, value in (("os.geteuid", lambda: 0), ("os.chown", lambda *a: None)):
            p = mock.patch(target, value)
            p.start()
            self.addCleanup(p.stop)
        real = os.path.ismount
        p = mock.patch("os.path.ismount", lambda d: d in self.mounted or real(d))
        p.start()
        self.addCleanup(p.stop)

    def share(self, yes=True):
        p = mock.patch.object(tc, "on_share", lambda d: yes)
        p.start()
        self.addCleanup(p.stop)

    def test_a_share_is_known_by_what_it_is_mounted_as_as_the_installer_knows_it(self):
        self.assertNotEqual(tc.fs_type(self.store), "", "what this folder is mounted as is read from the mount table")
        for kind, want in (("nfs4", True), ("cifs", True), ("ext4", False), ("fuse.mergerfs", False), ("", False)):
            with mock.patch.object(tc, "fs_type", lambda d, kind=kind: kind):
                self.assertEqual(tc.on_share(self.store), want, kind)
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
        import sdkmeta
        self.assertEqual(tc.SHARE_FS, sdkmeta.SHARE_FS, "the agent and the installer call the same filesystems a share")

    def test_only_an_entry_that_says_it_on_a_store_that_is_a_share_and_only_as_root(self):
        self.share()
        self.assertTrue(tc.tc_wants_own(self.store, "flutter", ROW))
        self.assertFalse(tc.tc_wants_own(self.store, "jdk", {"source": {"kind": "tarball"}}), "an entry that does not say it stays in the store")
        self.assertFalse(tc.tc_wants_own(self.store, "android:emulator", ROW), "a name that is no folder of the store")
        with mock.patch("os.geteuid", lambda: 1000):
            self.assertFalse(tc.tc_wants_own(self.store, "flutter", ROW), "an agent that is not root mounts nothing")
        self.share(False)
        self.assertFalse(tc.tc_wants_own(self.store, "flutter", ROW), "a store on the node's own disk keeps the toolchain")

    def test_it_is_made_on_the_nodes_own_disk_and_mounted_at_its_place(self):
        at = os.path.join(self.store, "flutter")
        self.assertTrue(tc.tc_place(self.store, "flutter", ROW, WHO, self.said.append))
        self.assertTrue(os.path.isdir(os.path.join(self.own, "flutter")) and os.path.isdir(at))
        self.assertEqual(self.ran, [(True, ["mkdir", "-p", "--", at]), (False, ["mount", "--bind", os.path.join(self.own, "flutter"), at])],
                         "the place is made as the job account, whose the store is, and the mount as root")
        self.assertIn("kept on this node's own disk", self.said[-1])
        # Asked again it is there already, and nothing more is run.
        self.assertTrue(tc.tc_place(self.store, "flutter", ROW, WHO, self.said.append))
        self.assertEqual(len(self.ran), 2)

    def test_what_an_unfinished_install_left_is_cleared_and_a_whole_one_is_left(self):
        at = os.path.join(self.store, "flutter")
        os.makedirs(os.path.join(at, "bin", "internal"))
        self.assertTrue(tc.tc_place(self.store, "flutter", ROW, WHO, self.said.append))
        self.assertEqual(self.ran[0], (True, ["rm", "-rf", "--", at]))
        self.assertEqual(os.listdir(at), [])
        # A whole install found in the store is not mounted over.
        self.mounted.clear()
        with open(os.path.join(at, "bin-flutter"), "w"):
            pass
        os.makedirs(os.path.join(at, "bin"))
        with open(os.path.join(at, "bin", "flutter"), "w"):
            pass
        ran = len(self.ran)
        self.assertFalse(tc.tc_place(self.store, "flutter", ROW, WHO, self.said.append))
        self.assertEqual(len(self.ran), ran)

    def test_a_mount_that_fails_leaves_nothing_on_the_disk_and_says_why(self):
        self.fail = "mount"
        self.assertFalse(tc.tc_place(self.store, "flutter", ROW, WHO, self.said.append))
        self.assertFalse(os.path.exists(os.path.join(self.own, "flutter")))
        self.assertIn("could not put flutter on this node's own disk: mount: not permitted", self.said[-1])

    def test_it_goes_with_the_toolchain(self):
        at = os.path.join(self.store, "flutter")
        tc.tc_place(self.store, "flutter", ROW, WHO, self.said.append)
        with open(os.path.join(self.own, "flutter", "left"), "w"):
            pass
        del self.ran[:]
        tc.tc_unplace(self.store, "flutter", WHO, self.said.append)
        self.assertEqual(self.ran, [(False, ["umount", at]), (True, ["rmdir", "--", at])])
        self.assertFalse(os.path.exists(os.path.join(self.own, "flutter")) or os.path.exists(at))
        # One never placed is left alone: a toolchain in the store itself.
        os.makedirs(os.path.join(self.store, "jdk", "bin"))
        del self.ran[:]
        tc.tc_unplace(self.store, "jdk", WHO, self.said.append)
        self.assertEqual(self.ran, [])
        self.assertTrue(os.path.isdir(os.path.join(self.store, "jdk", "bin")))

    def test_a_mount_that_will_not_come_off_keeps_what_it_holds(self):
        tc.tc_place(self.store, "flutter", ROW, WHO, self.said.append)
        self.fail = "umount"
        tc.tc_unplace(self.store, "flutter", WHO, self.said.append)
        self.assertTrue(os.path.isdir(os.path.join(self.own, "flutter")))
        self.assertIn("could not take flutter's mount off", self.said[-1])

    def test_a_restart_puts_each_back_at_its_place(self):
        os.makedirs(os.path.join(self.own, "flutter", "bin"))
        os.makedirs(os.path.join(self.own, "empty"))                      # an install that never landed
        os.makedirs(os.path.join(self.own, "taken", "bin"))
        os.makedirs(os.path.join(self.store, "taken", "something-else"))  # its place holds another thing
        tc.tc_replace(self.store, WHO, self.said.append)
        at = os.path.join(self.store, "flutter")
        self.assertEqual(self.mounted, {at})
        self.assertFalse(os.path.exists(os.path.join(self.own, "empty")))
        self.assertTrue(any("taken is on this node's own disk and not at its place" in s for s in self.said), self.said)
        # Looked at again, nothing is run and the same failure is not said twice.
        ran, said = len(self.ran), len(self.said)
        tc.tc_replace(self.store, WHO, self.said.append)
        self.assertEqual((len(self.ran), len(self.said)), (ran, said))

    def test_an_agent_that_is_not_root_looks_at_nothing(self):
        os.makedirs(os.path.join(self.own, "flutter", "bin"))
        with mock.patch("os.geteuid", lambda: 1000):
            tc.tc_replace(self.store, WHO, self.said.append)
        self.assertEqual((self.ran, self.said), ([], []))


class Leftovers(unittest.TestCase):
    """What an install that did not finish left running is ended by a root
    agent before the next install, and never a session's process."""

    def setUp(self):
        self.store = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.store, True)
        self.d = os.path.join(self.store, "flutter")
        os.makedirs(os.path.join(self.d, "bin", "internal"))
        self.said = []

    def running(self, **env):
        import subprocess
        import time
        p = subprocess.Popen(["sleep", "30"], cwd=self.d, env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), **env})
        self.addCleanup(p.kill)
        time.sleep(0.2)
        return p

    def test_an_install_that_did_not_finish_is_known_by_its_marker_or_its_missing_tool(self):
        self.assertTrue(tc.tc_unfinished(self.store, "flutter", ROW), "a folder with no bin/flutter")
        os.makedirs(os.path.join(self.store, "jdk", "bin"))
        with open(os.path.join(self.store, "jdk", "bin", "java"), "w"):
            pass
        row = {"layout": {"tool": "bin/java"}}
        self.assertFalse(tc.tc_unfinished(self.store, "jdk", row), "a whole one")
        with open(os.path.join(self.store, ".bb-installing.jdk"), "w"):
            pass
        self.assertTrue(tc.tc_unfinished(self.store, "jdk", row), "the installer's marker says so whatever the folder holds")
        self.assertFalse(tc.tc_unfinished(self.store, "go", {"layout": {"tool": "bin/go"}}), "nothing there is nothing unfinished")
        os.makedirs(os.path.join(self.store, "zig"))
        self.assertFalse(tc.tc_unfinished(self.store, "zig", {"layout": {"tool": "zig"}}), "an empty folder is no install at all")

    def test_what_it_left_running_is_ended_by_a_root_agent(self):
        p = self.running()
        users = tc.tc_users(self.d)
        self.assertEqual([u["pid"] for u in users], [p.pid])
        with mock.patch("os.geteuid", lambda: 0):
            left = tc.tc_end_leftovers(self.d, users, self.said.append)
        self.assertEqual(left, [])
        self.assertIsNotNone(p.wait(timeout=5), "ended")
        self.assertIn(f"sleep (pid {p.pid})", self.said[0])

    def test_a_sessions_process_is_never_ended(self):
        p = self.running(AERIE_PROJECT="Sample-TaskBoard")
        users = tc.tc_users(self.d)
        with mock.patch("os.geteuid", lambda: 0):
            left = tc.tc_end_leftovers(self.d, users, self.said.append)
        self.assertEqual(([u["pid"] for u in left], self.said, p.poll()), ([p.pid], [], None))

    def test_an_agent_that_is_not_root_ends_nothing(self):
        p = self.running()
        users = tc.tc_users(self.d)
        with mock.patch("os.geteuid", lambda: 1000):
            left = tc.tc_end_leftovers(self.d, users, self.said.append)
        self.assertEqual(([u["pid"] for u in left], self.said, p.poll()), ([p.pid], [], None))


class Job:
    def __init__(self, ends):
        self.said, self.ran, self.ends = "", [], ends

    def say(self, text):
        self.said += text

    def step(self, name):
        pass

    def exec(self, spec):
        self.ran.append(spec["argv"][-2:])
        return (self.ends, 0 if self.ends == "succeeded" else 1)


class TheJob(unittest.TestCase):
    """The toolchain job: the place is made for a first install alone, after
    its verbs are chosen, and goes with an install that did not land and
    with a removal."""

    def setUp(self):
        self.store = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.store, True)
        self.a = object.__new__(agent.Agent)
        self.a.state = {"user": "builder"}
        self.a.drop_privileges = lambda env: {"user": 1000, "group": 1000}
        self.a.bundle = lambda job, who: "/bundle"
        self.a.hello = lambda *x, **k: None
        self.a.refresh_netcut_tool = lambda: None
        self.a._system_deps = lambda job, name, into: True
        self.a.session_renew = lambda: None
        self.calls = []

    def toolchain(self, action, ends, wants=True, users=(), unfinished=False):
        work, job = agent.module("work"), Job(ends)
        using = list(users)
        ended = lambda d, us, say: self.calls.append(("ended", [u["pid"] for u in us])) or []      # noqa: E731
        place = lambda store, name, entry, who, say: self.calls.append(("place", name, who["user"])) or True   # noqa: E731
        unplace = lambda store, name, who, say: self.calls.append(("unplace", name))                            # noqa: E731
        with mock.patch.object(work, "tc_root", lambda state: self.store), \
                mock.patch.object(work, "read_catalog", lambda into: {"toolchains": [{"name": "flutter", **ROW}]}), \
                mock.patch.object(work, "tc_users", lambda d: using), mock.patch.object(work, "sdk_env", lambda state: {}), \
                mock.patch.object(work, "tc_unfinished", lambda store, name, entry: unfinished), \
                mock.patch.object(work, "tc_end_leftovers", ended), \
                mock.patch.object(work, "tc_wants_own", lambda store, name, entry: wants), \
                mock.patch.object(work, "tc_place", place), mock.patch.object(work, "tc_unplace", unplace):
            return self.a.toolchain(job, {"action": action, "names": ["flutter"]}), job

    def test_a_first_install_is_placed_before_it_runs(self):
        got, job = self.toolchain("install", "succeeded")
        self.assertEqual(got, ("succeeded", 0), job.said)
        self.assertEqual(self.calls, [("place", "flutter", 1000)])
        self.assertEqual(job.ran, [["install", "flutter"]], "its empty place is no install to update")

    def test_an_install_that_did_not_land_takes_its_place_away(self):
        got, job = self.toolchain("install", "failed")
        self.assertEqual(got, ("failed", 1))
        self.assertEqual(self.calls, [("place", "flutter", 1000), ("unplace", "flutter")])

    def test_a_store_that_holds_it_is_left_to(self):
        self.toolchain("install", "succeeded", wants=False)
        self.assertEqual(self.calls, [])

    def test_an_update_of_one_that_is_there_places_nothing(self):
        os.makedirs(os.path.join(self.store, "flutter", "bin"))
        got, job = self.toolchain("install", "succeeded")
        self.assertEqual(job.ran, [["update", "flutter"]])
        self.assertEqual(self.calls, [])

    def test_an_install_over_one_that_did_not_finish_ends_what_it_left_and_installs(self):
        os.makedirs(os.path.join(self.store, "flutter", "bin", "internal"))
        got, job = self.toolchain("install", "succeeded", users=[{"pid": 77, "what": "bash", "project": ""}], unfinished=True)
        self.assertEqual(got, ("succeeded", 0), job.said)
        self.assertEqual(self.calls, [("ended", [77]), ("place", "flutter", 1000)])
        self.assertEqual(job.ran, [["install", "flutter"]], "an install, not the update its half-made folder would have chosen")

    def test_one_that_is_whole_and_in_use_is_still_refused(self):
        os.makedirs(os.path.join(self.store, "flutter", "bin"))
        got, job = self.toolchain("install", "succeeded", users=[{"pid": 77, "what": "dart", "project": "Sample-TaskBoard"}])
        self.assertEqual(got, ("failed", 1))
        self.assertEqual((self.calls, job.ran), ([], []))
        self.assertIn("refused: flutter is in use", job.said)

    def test_a_removal_takes_it_off_the_nodes_own_disk_too(self):
        os.makedirs(os.path.join(self.store, "flutter", "bin"))
        got, job = self.toolchain("remove", "succeeded")
        self.assertEqual(job.ran, [["remove", "flutter"]])
        self.assertEqual(self.calls, [("unplace", "flutter")])
        # ...and one that failed keeps what it has.
        del self.calls[:]
        self.toolchain("remove", "failed")
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
