"""A session's view has the node's terminals out of it, as root for real.

Every terminal of a machine is a name in /dev/pts, and one account's
sessions are one user's, so a session of one space wrote to its person's
terminal in another space and opened it to read what was typed there. The
view's step for /dev/pts mounts a devpts of the view's own: a terminal
made outside is no name in it, one made inside is made there, its maker's,
and is no name outside."""
import importlib.machinery
import importlib.util
import os
import pty
import stat
import subprocess
import sys
import unittest

import world

# Mount and process namespaces: root in an ordinary container may not make
# them, and the tier says where this module then runs.
NEEDS = "namespaces"


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


HELPER = os.path.join(world.ROOT, "nodes", "bb-session")
session = load("bb_session_terminals", HELPER)
NAME, UID, GID = world.account()

# What a view's own mount namespace finds once the step is made: said a
# line a fact, by a child that is in one. The account's part runs as the
# account, as a session does once the helper has dropped.
INSIDE = r"""
import ctypes, importlib.machinery, importlib.util, os, pty, stat, sys
helper, outside, uid, gid = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
loader = importlib.machinery.SourceFileLoader("bb_session_inside", helper)
spec = importlib.util.spec_from_loader("bb_session_inside", loader)
s = importlib.util.module_from_spec(spec); loader.exec_module(s)
libc = ctypes.CDLL(None, use_errno=True)
if libc.unshare(s.CLONE_NEWNS) != 0:
    print("unshare failed"); sys.exit(3)
s.apply([("private", "/"), ("devpts", "/dev/pts")], uid, gid)
print("holds", ",".join(sorted(os.listdir("/dev/pts"))))
print("outside-is-a-name", os.path.lexists(outside))
os.setgroups([]); os.setgid(gid); os.setuid(uid)
# Asked before the view makes a terminal of its own: the first one made in
# a new devpts takes the first number, which the outside one may have too.
try:
    os.open(outside, os.O_RDWR | os.O_NOCTTY)
    print("opened-the-outside-one True")
except OSError as e:
    print("opened-the-outside-one False", e.errno)
m, sl = pty.openpty()
name = os.ttyname(sl)
st = os.stat(name)
print("made", name, st.st_uid == uid, oct(stat.S_IMODE(st.st_mode)))
print("holds-now", ",".join(sorted(os.listdir("/dev/pts"))))
"""


class ItsOwnTerminals(unittest.TestCase):
    def test_the_plan_gives_the_view_a_devpts_of_its_own(self):
        with open(HELPER, encoding="utf-8") as f:
            text = f.read()
        self.assertIn('steps.append(("devpts", "/dev/pts"))', text)

    def test_a_terminal_made_outside_is_no_name_inside_and_one_made_inside_is_none_outside(self):
        # A terminal of the machine's, as another session's is: made here,
        # by root, and given to the account so only the name is what stands
        # between a session and it.
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        outside = os.ttyname(slave)
        os.chown(outside, UID, GID)
        os.chmod(outside, 0o620)
        before = set(os.listdir("/dev/pts"))
        r = subprocess.run([sys.executable, "-c", INSIDE, HELPER, outside, str(UID), str(GID)],
                           capture_output=True, text=True, timeout=60, check=False)
        said = dict(line.split(" ", 1) for line in r.stdout.splitlines() if " " in line)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(said.get("holds"), "ptmx", "no terminal of the machine's is in the view")
        self.assertEqual(said.get("outside-is-a-name"), "False")
        made = said.get("made", "").split()
        self.assertEqual(made[1:], ["True", "0o620"], f"a terminal the session makes is its own ({said.get('made')})")
        self.assertTrue(made[0].startswith("/dev/pts/"))
        self.assertTrue(said.get("opened-the-outside-one", "").startswith("False"), said.get("opened-the-outside-one"))
        self.assertIn(os.path.basename(made[0]), said.get("holds-now", "").split(","))
        # ...and out here nothing of the view's shows: the machine's
        # terminals are as they were, the one made inside not among them.
        self.assertEqual(set(os.listdir("/dev/pts")), before)
        self.assertTrue(stat.S_ISCHR(os.stat(outside).st_mode), "the machine's own terminal is untouched")


if __name__ == "__main__":
    unittest.main()
