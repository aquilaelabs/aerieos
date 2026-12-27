"""A hook in the state's own folder runs at a start only as an administrator
approved it, root or not, as root for real: the start that reads the
approvals is root's, and a hook that ran unapproved as the dashboard's
account could have asked for a root hook's approval itself."""
import os
import subprocess
import unittest

import world

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.abspath(os.path.join(HERE, "..", ".."))
# The tree's own helper, which is the one the tree's boot library asks: the
# tier runs in whatever image is at hand, and that image's copy may be older.
HELPER = os.path.join(SCRIPTS, "root-hook")


class AtAStart(unittest.TestCase):
    def setUp(self):
        self.w = world.World(self)
        self.state = self.w.folder("state")
        self.hooks = self.w.folder(os.path.join("state", "startup.d"))
        for name in ("10-mine.sh", "20-root.root.sh"):
            path = os.path.join(self.hooks, name)
            with open(path, "w") as f:
                f.write(f"#!/bin/sh\necho {name}\n")
            os.chmod(path, 0o755)
        self.env = dict(os.environ, DASHBOARD_STATE=self.state, AERIE_ROOT_HOOK_STATE=self.state)

    def may(self, name, folder=None):
        """Whether the start would run the hook: its own question, as root."""
        pre = f'set -euo pipefail\n. "{SCRIPTS}/lib/common.sh"\n. "{SCRIPTS}/lib/boot.sh"\n'
        r = subprocess.run(["bash", "-c", pre + f'hook_approved "{folder or self.hooks}" "{name}"'], capture_output=True, text=True,
                           timeout=60, check=False, env=self.env)
        return r.returncode == 0

    def approve(self, name):
        listed = subprocess.run(["bash", HELPER, "list"], capture_output=True, text=True, check=True, env=self.env).stdout
        sha = next(ln.split()[1] for ln in listed.splitlines() if ln.split()[0] == name)
        subprocess.run(["bash", HELPER, "approve", name, sha], capture_output=True, text=True, check=True, env=self.env)

    def test_neither_runs_until_approved_and_each_runs_once_it_is(self):
        self.assertEqual((self.may("10-mine.sh"), self.may("20-root.root.sh")), (False, False))
        self.approve("10-mine.sh")
        self.assertEqual((self.may("10-mine.sh"), self.may("20-root.root.sh")), (True, False), "the one approved, and not the root hook beside it")
        # Changed after its approval, it waits again.
        with open(os.path.join(self.hooks, "10-mine.sh"), "a") as f:
            f.write("echo more\n")
        self.assertFalse(self.may("10-mine.sh"))
        # The image's own hooks are root's already, and are never asked.
        self.assertTrue(self.may("10-mine.sh", "/opt/aerieos/scripts/startup.d"))

    def test_the_start_walks_its_hooks_through_that_question(self):
        with open(os.path.join(SCRIPTS, "lib", "boot.sh"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn('if ! hook_approved "$dir" "$name"; then', text[text.index("run_hooks() {"):])
        # ...and runs the copy root-hook made, never the name it asked about.
        body = text[text.index("run_hooks() {"):text.index("boot_ready() {")]
        self.assertIn('run="$(bash "$BOOT_SCRIPTS/root-hook" stage "$name" 2>/dev/null)" || st=$?', body)
        self.assertNotIn('"${bare[@]}" "$script"', body)
        self.assertNotIn('HOME="$BUILDER_HOME" "$script"', body)

    def stage(self, name):
        r = subprocess.run(["bash", HELPER, "stage", name], capture_output=True, text=True, check=False,
                           env=dict(self.env, AERIE_ROOT_HOOK_STAGED=os.path.join(self.w.top, "staged-hooks")))
        return r.returncode, r.stdout.strip()

    def test_what_a_start_runs_is_roots_own_copy_which_the_account_runs_and_cannot_change(self):
        self.assertEqual(self.stage("10-mine.sh"), (1, ""))
        self.approve("10-mine.sh")
        rc, path = self.stage("10-mine.sh")
        self.assertEqual(rc, 0, path)
        st = os.stat(path)
        self.assertEqual((st.st_uid, st.st_mode & 0o777, os.stat(os.path.dirname(path)).st_uid), (0, 0o755, 0))
        # As an account that is not root: it runs, and neither it nor its folder takes a write.
        _name, uid, gid = world.account()
        as_nobody = lambda *argv: subprocess.run(list(argv), user=uid, group=gid, extra_groups=[],  # noqa: E731
                                                 capture_output=True, text=True, check=False)
        self.assertEqual(as_nobody(path).stdout, "10-mine.sh\n")
        self.assertNotEqual(as_nobody("sh", "-c", f'echo more >> "{path}"').returncode, 0)
        self.assertNotEqual(as_nobody("sh", "-c", f'mv "{path}" "{path}.away"').returncode, 0)
        # Changed where the account writes it, between the question and the run: the copy is what was approved.
        with open(os.path.join(self.hooks, "10-mine.sh"), "a") as f:
            f.write("echo swapped\n")
        self.assertEqual(as_nobody(path).stdout, "10-mine.sh\n")
        self.assertEqual(self.stage("10-mine.sh"), (1, ""), "and the next start waits for its approval")
        self.assertFalse(os.path.exists(path))


if __name__ == "__main__":
    unittest.main()
