"""A pack's install step in a view of its own (nodes/bb-netcut --own), as
root makes it for an ordinary account: the pack's own folder is the one
place it writes, another tool's folder in the same store is read-only to
it, the account's home and what else is hidden are empty, it sees no
process but its own, the docker group is gone and /run is covered, and the
network is cut unless its entry keeps it. A wall that cannot be made runs
nothing. Needs a machine where root may make mount and process namespaces:
skipped, and said, in a container that may not."""
import ctypes
import os
import subprocess
import sys
import unittest

import world

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.abspath(os.path.join(HERE, "..", "..", "..", "nodes", "bb-netcut"))
NAME, UID, GID = world.account()
WHO = (UID, GID)


def may_wall():
    """Whether root here may make the namespaces a wall is made of."""
    pid = os.fork()
    if pid == 0:
        libc = ctypes.CDLL(None, use_errno=True)
        os._exit(0 if libc.unshare(0x00020000 | 0x20000000) == 0 else 1)
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) == 0


@unittest.skipUnless(os.geteuid() == 0 and may_wall(), "root may make no mount or process namespace here (a container without that right)")
class Walled(unittest.TestCase):
    def setUp(self):
        self.w = world.World(self)
        self.store = self.w.folder("store", WHO)
        self.mine = self.w.folder(os.path.join("store", "mine"), WHO)
        self.other = self.w.folder(os.path.join("store", "other"), WHO)
        self.home = self.w.folder("home", WHO, 0o700)
        for d, name in ((self.other, "tool"), (self.home, "secret")):
            path = os.path.join(d, name)
            with open(path, "w") as f:
                f.write("as it was\n")
            os.chown(path, *WHO)

    def run_step(self, script, *options, own=None):
        r = subprocess.run([sys.executable, "-I", TOOL, "--own", os.path.realpath(own or self.mine), "--hide", os.path.realpath(self.home), *options,
                            "--", "sh", "-c", script], capture_output=True, text=True, timeout=120, check=False,
                           env={"PATH": os.environ["PATH"], "SUDO_UID": str(UID)})
        return r

    def test_its_own_folder_is_the_one_place_it_writes(self):
        other, home = os.path.realpath(self.other), os.path.realpath(self.home)
        r = self.run_step(f'''
            echo "wall=$BB_NETCUT_WALL run=$BB_NETCUT_RUN uid=$(id -u) groups=$(id -G)"
            echo made > made && echo "own: wrote"
            echo x > "{other}/planted" 2>/dev/null && echo "other: WROTE" || echo "other: refused"
            echo x >> "{other}/tool" 2>/dev/null && echo "tool: CHANGED" || echo "tool: refused"
            cat "{other}/tool" >/dev/null && echo "other: read"
            [ -e "{home}/secret" ] && echo "hidden: SEEN" || echo "hidden: empty"
            echo x > "{home}/scratch" 2>/dev/null && echo "hidden: WROTE" || echo "hidden: refused"
            echo x > /etc/planted 2>/dev/null && echo "etc: WROTE" || echo "etc: refused"
            echo x > /tmp/scratch && echo "tmp: its own"
            echo "processes: $(ls /proc | grep -c '^[0-9]')"
            [ -S /run/docker.sock ] && echo "docker: SEEN" || echo "docker: gone"
            ls /sys/class/net | tr '\\n' ' '
        ''')
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout
        self.assertIn(f"wall=walled run=covered uid={UID} groups={GID}\n", out)
        for line in ("own: wrote", "other: refused", "tool: refused", "other: read", "hidden: empty", "hidden: refused", "etc: refused",
                     "tmp: its own", "docker: gone"):
            self.assertIn(line + "\n", out, out)
        self.assertRegex(out, r"processes: [1-4]\n", "it sees nothing but what it started")
        self.assertEqual(out.strip().split("\n")[-1].split(), ["lo"], "no network but a loopback")
        # ...and outside the view everything is as it was, what it made is the account's.
        with open(os.path.join(self.mine, "made")) as f:
            self.assertEqual(f.read(), "made\n")
        self.assertEqual(os.stat(os.path.join(self.mine, "made")).st_uid, UID)
        with open(os.path.join(self.other, "tool")) as f:
            self.assertEqual(f.read(), "as it was\n")
        self.assertEqual(os.listdir(self.home), ["secret"], "what was hidden is as it was")
        self.assertFalse(os.path.exists("/tmp/scratch") and os.stat("/tmp/scratch").st_uid == UID and open("/tmp/scratch").read() == "x\n")
        self.assertEqual(self.w.intact(), "")

    def test_the_account_s_own_home_is_a_scratch_one_for_the_step(self):
        import pwd
        home = os.path.realpath(pwd.getpwuid(UID).pw_dir)
        if not os.path.isdir(home) or home == "/":
            self.skipTest("the account here has no home folder")
        before = sorted(os.listdir(home))
        r = subprocess.run([sys.executable, "-I", TOOL, "--own", os.path.realpath(self.mine), "--hide", home, "--", "sh", "-c",
                            'ls -A "$HOME" | wc -l; echo x > "$HOME/scratch" && echo wrote'], capture_output=True, text=True, timeout=120, check=False,
                           env={"PATH": os.environ["PATH"], "SUDO_UID": str(UID)})
        self.assertEqual((r.returncode, r.stdout.split()), (0, ["0", "wrote"]), r.stderr)
        self.assertEqual(sorted(os.listdir(home)), before, "its scratch was its own, not the account's")

    def test_an_entry_that_keeps_the_network_keeps_it_inside_the_wall(self):
        other = os.path.realpath(self.other)
        r = self.run_step(f'echo "wall=$BB_NETCUT_WALL run=${{BB_NETCUT_RUN:-none}}"; echo x > "{other}/planted" 2>/dev/null || echo refused; '
                          'ls /sys/class/net | wc -l', "--keep-net")
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.strip().split("\n")
        self.assertEqual(lines[:2], ["wall=walled run=none", "refused"])
        self.assertEqual(int(lines[2]), len(os.listdir("/sys/class/net")), "the machine's own interfaces")

    def test_a_store_under_a_hidden_folder_is_still_there_read_only(self):
        inner = self.w.folder(os.path.join("home", "sdk"), WHO)
        mine = self.w.folder(os.path.join("home", "sdk", "mine"), WHO)
        other = self.w.folder(os.path.join("home", "sdk", "other"), WHO)
        with open(os.path.join(other, "tool"), "w") as f:
            f.write("as it was\n")
        r = self.run_step(f'echo made > made && echo wrote; cat "{os.path.realpath(other)}/tool"; echo x > "{os.path.realpath(other)}/p" 2>/dev/null || echo refused; '
                          f'[ -e "{os.path.realpath(self.home)}/secret" ] && echo SEEN || echo hidden', own=mine)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip().split("\n"), ["wrote", "as it was", "refused", "hidden"])
        self.assertTrue(os.path.isfile(os.path.join(mine, "made")))
        self.assertTrue(os.path.isdir(inner))

    def test_a_folder_that_is_not_the_callers_or_not_real_runs_nothing(self):
        roots = self.w.folder(os.path.join("store", "roots"))
        link = os.path.join(self.store, "link")
        os.symlink(self.mine, link)
        mark = os.path.join(self.mine, "ran")
        for own in (roots, link):
            r = subprocess.run([sys.executable, "-I", TOOL, "--own", own if own == link else os.path.realpath(own), "--", "sh", "-c", f"touch {mark}"],
                               capture_output=True, text=True, timeout=60, check=False, env={"PATH": os.environ["PATH"], "SUDO_UID": str(UID)})
            self.assertNotEqual(r.returncode, 0, own)
            self.assertFalse(os.path.exists(mark), own)

    def test_how_the_step_ended_is_how_it_ends(self):
        self.assertEqual(self.run_step("exit 7").returncode, 7)
        self.assertEqual(self.run_step("kill -TERM $$").returncode, 128 + 15)
        self.assertEqual(self.run_step("(sleep 30 &) ; exit 0").returncode, 0, "what it leaves running ends with it")


if __name__ == "__main__":
    unittest.main()
