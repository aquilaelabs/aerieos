"""A pack's install step in a view of its own (nodes/bb-netcut --own), as
root makes it for an ordinary account: the pack's own folder is the one
place it writes, another tool's folder in the same store is read-only to
it, the account's home and what else is hidden are empty, it sees no
process but its own, the docker group is gone and /run is covered, and the
network is cut unless its entry keeps it. A wall that cannot be made runs
nothing."""
import os
import pwd
import subprocess
import sys
import unittest

import world

TOOL = os.path.join(world.ROOT, "nodes", "bb-netcut")
NAME, UID, GID = world.account()
WHO = (UID, GID)


# What the runner reads (scripts/lib/roottier.py): this module's subject is
# made of namespaces, so it runs where root may make them.
NEEDS = "namespaces"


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

    def run_step(self, script, *options, own=None, cwd=None):
        r = subprocess.run([sys.executable, "-I", TOOL, "--own", os.path.realpath(own or self.mine), "--hide", os.path.realpath(self.home), *options,
                            "--", "sh", "-c", script], capture_output=True, text=True, timeout=120, check=False, cwd=cwd,
                           env={"PATH": os.environ["PATH"], "SUDO_UID": str(UID)})
        return r

    def test_it_starts_in_its_own_folder_whatever_folder_it_was_started_from(self):
        # Started from inside the hidden folder: the folder a process stands
        # in is held as it was before the view, so "." would still be it.
        mine = os.path.realpath(self.mine)
        for cwd in (self.home, self.other, "/"):
            r = self.run_step('pwd; cat ./secret 2>/dev/null && echo SEEN; ls -A . | wc -l; echo x > ./here && echo wrote', cwd=cwd)
            self.assertEqual((r.returncode, r.stdout.split()[0], r.stdout.split()[-1]), (0, mine, "wrote"), (cwd, r.stdout, r.stderr))
            self.assertNotIn("SEEN", r.stdout, cwd)
            os.unlink(os.path.join(self.mine, "here"))
        self.assertEqual(os.listdir(self.home), ["secret"])

    def test_its_own_folder_is_the_one_place_it_writes(self):
        other, home = os.path.realpath(self.other), os.path.realpath(self.home)
        r = self.run_step(f'''
            echo "wall=$AERIE_NETCUT_WALL run=$AERIE_NETCUT_RUN uid=$(id -u) groups=$(id -G)"
            echo made > made && echo "own: wrote"
            echo x > "{other}/planted" 2>/dev/null && echo "other: WROTE" || echo "other: refused"
            echo x >> "{other}/tool" 2>/dev/null && echo "tool: CHANGED" || echo "tool: refused"
            cat "{other}/tool" >/dev/null && echo "other: read"
            [ -e "{home}/secret" ] && echo "hidden: SEEN" || echo "hidden: empty"
            echo x > "{home}/scratch" 2>/dev/null && echo "hidden: WROTE" || echo "hidden: refused"
            echo x > /etc/planted 2>/dev/null && echo "etc: WROTE" || echo "etc: refused"
            echo x > /tmp/scratch && echo "tmp: its own"
            echo "processes: $(ls /proc | grep -c '^[0-9]')"
            echo "pid space: $(readlink /proc/self/ns/pid)"
            [ -S /run/docker.sock ] && echo "docker: SEEN" || echo "docker: gone"
            sed -n '3,$s/:.*//p' /proc/net/dev | tr -d ' ' | tr '\\n' ' '
        ''')
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout
        self.assertIn(f"wall=walled run=covered uid={UID} groups={GID}\n", out)
        for line in ("own: wrote", "other: refused", "tool: refused", "other: read", "hidden: empty", "hidden: refused", "etc: refused",
                     "tmp: its own", "docker: gone"):
            self.assertIn(line + "\n", out, out)
        seen = int(out.split("processes: ")[1].split()[0])
        self.assertLess(seen, 10, "it sees nothing but what it started")
        # Its own process space, whatever runs outside it: a container
        # running this tier may hold fewer processes than the wall does.
        self.assertNotEqual(out.split("pid space: ")[1].split()[0], os.readlink("/proc/self/ns/pid"))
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
        # An account with a home folder: the image's own first, else any
        # ordinary one this machine has.
        who = next((pw for pw in [pwd.getpwuid(UID), *sorted(pwd.getpwall(), key=lambda p: p.pw_uid)]
                    if pw.pw_uid and os.path.isdir(pw.pw_dir) and os.path.realpath(pw.pw_dir) not in ("/", "/nonexistent")
                    and not pw.pw_shell.endswith(("nologin", "false"))), None) or pwd.getpwuid(UID)
        home = os.path.realpath(who.pw_dir)
        self.assertTrue(os.path.isdir(home) and home != "/", f"{who.pw_name} has a home folder here ({home})")
        mine = self.w.folder(os.path.join("store", "homed"), (who.pw_uid, who.pw_gid))
        mark = f"bb-wall-scratch-{os.getpid()}"
        r = subprocess.run([sys.executable, "-I", TOOL, "--own", os.path.realpath(mine), "--hide", home, "--", "sh", "-c",
                            f'ls -A "$HOME" | wc -l; echo x > "$HOME/{mark}" && echo wrote'], capture_output=True, text=True, timeout=120, check=False,
                           env={"PATH": os.environ["PATH"], "SUDO_UID": str(who.pw_uid)})
        self.assertEqual((r.returncode, r.stdout.split()), (0, ["0", "wrote"]), r.stderr)
        self.assertFalse(os.path.lexists(os.path.join(home, mark)), "its scratch was its own, not the account's")

    def test_an_entry_that_keeps_the_network_keeps_it_inside_the_wall(self):
        other = os.path.realpath(self.other)
        r = self.run_step(f'echo "wall=$AERIE_NETCUT_WALL run=${{AERIE_NETCUT_RUN:-none}}"; echo x > "{other}/planted" 2>/dev/null || echo refused; '
                          "sed -n '3,$p' /proc/net/dev | wc -l", "--keep-net")
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.strip().split("\n")
        self.assertEqual(lines[:2], ["wall=walled run=none", "refused"])
        with open("/proc/net/dev") as f:
            self.assertEqual(int(lines[2]), len(f.read().strip().split("\n")) - 2, "the interfaces this test's own network has")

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

    def test_a_hidden_folder_inside_another_is_out_of_sight_with_it_in_any_order(self):
        inner = self.w.folder(os.path.join("home", "inner"), WHO)
        outer, inner = os.path.realpath(self.home), os.path.realpath(inner)
        for order in ((outer, inner), (inner, outer)):
            r = subprocess.run([sys.executable, "-I", TOOL, "--own", os.path.realpath(self.mine), "--hide", order[0], "--hide", order[1], "--",
                                "sh", "-c", "echo made > made && echo wrote"], capture_output=True, text=True, timeout=120, check=False,
                               env={"PATH": os.environ["PATH"], "SUDO_UID": str(UID)})
            self.assertEqual((r.returncode, r.stdout.split()), (0, ["wrote"]), r.stderr)

    def test_a_store_whose_files_are_all_one_owner_s_is_walled_by_what_the_step_may_write(self):
        # A share that gives every file one owner (a squashed export): the
        # pack's folder is not the account's by name, and is its to write.
        _, other, ogid = world.account(NAME)
        shared = self.w.folder(os.path.join("store", "shared"), (other, ogid), 0o777)
        beside = self.w.folder(os.path.join("store", "beside"), (other, ogid), 0o777)
        r = self.run_step(f'echo made > made && echo wrote; echo x > "{os.path.realpath(beside)}/p" 2>/dev/null || echo refused', own=shared)
        self.assertEqual((r.returncode, r.stdout.split()), (0, ["wrote", "refused"]), r.stderr)
        self.assertEqual(os.stat(os.path.join(shared, "made")).st_uid, UID)

    def test_a_folder_the_caller_may_not_write_or_not_real_runs_nothing(self):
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
