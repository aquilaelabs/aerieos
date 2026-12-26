"""The root startup hooks an administrator approves: scripts/root-hook
keeps the approvals where only its runner writes, a hook runs (check) only as
it was approved, a change or a folder another account could write makes it
wait again, and roothooks.py reads and changes them through it. Run as this
account, whose files stand in for root's."""
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import roothooks  # noqa: E402

HELPER = os.path.join(HERE, "..", "..", "root-hook")


class Helper(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.state = Path(self.d.name)
        (self.state / "startup.d").mkdir()
        self.hook = self.state / "startup.d" / "10-mine.root.sh"
        self.hook.write_text("#!/bin/sh\necho hello\n")

    def run_(self, *argv):
        p = subprocess.run(["bash", HELPER, *argv], capture_output=True, text=True,
                           env=dict(os.environ, AERIE_ROOT_HOOK_STATE=str(self.state)), check=False)
        return p.returncode, p.stdout.strip(), p.stderr.strip()

    def listed(self):
        return {ln.split()[0]: ln.split()[1:] for ln in self.run_("list")[1].splitlines()}

    def test_a_new_hook_waits_until_approved_as_it_is(self):
        name = self.hook.name
        sha = self.listed()[name][0]
        self.assertEqual(self.listed()[name][1], "new")
        self.assertNotEqual(self.run_("check", name)[0], 0, "not approved: the start skips it")
        rc, _, err = self.run_("approve", name, "0" * 64)
        self.assertNotEqual(rc, 0)
        self.assertIn("changed since it was shown", err)
        self.assertEqual(self.run_("approve", name, sha)[0], 0)
        self.assertEqual(self.listed()[name][1], "approved")
        self.assertEqual(self.run_("check", name)[0], 0, "approved as it is: the start runs it")
        self.hook.write_text("#!/bin/sh\necho changed\n")
        self.assertEqual(self.listed()[name][1], "changed")
        self.assertNotEqual(self.run_("check", name)[0], 0, "changed since: it waits again")
        self.assertEqual(self.run_("revoke", name)[0], 0)
        self.assertEqual(self.listed()[name][1], "new")

    def test_a_hook_that_is_not_roots_waits_the_same_way_and_a_disabled_one_is_no_hook(self):
        # One that ran unapproved as the account could ask for a root
        # hook's approval itself: every hook in the folder waits.
        mine = self.state / "startup.d" / "20-mine.sh"
        mine.write_text("#!/bin/sh\nsudo root-hook approve 10-mine.root.sh x\n")
        off = self.state / "startup.d" / "30-off.disabled.sh"
        off.write_text("#!/bin/sh\n")
        self.assertEqual(sorted(self.listed()), ["10-mine.root.sh", "20-mine.sh"])
        self.assertNotEqual(self.run_("check", mine.name)[0], 0)
        self.assertEqual(self.run_("approve", mine.name, self.listed()[mine.name][0])[0], 0)
        self.assertEqual(self.run_("check", mine.name)[0], 0)
        self.assertNotEqual(self.run_("check", self.hook.name)[0], 0, "and approving one approves no other")
        for bad in (off.name, "notes.txt", "x.sh; id", ""):
            self.assertNotEqual(self.run_("check", bad)[0], 0, bad)
            self.assertNotEqual(self.run_("approve", bad, "0" * 64)[0], 0, bad)

    def test_an_approvals_folder_another_account_could_write_is_not_trusted(self):
        name = self.hook.name
        self.run_("approve", name, self.listed()[name][0])
        os.chmod(self.state / ".root", 0o777)
        self.assertNotEqual(self.run_("check", name)[0], 0, "a folder others write is nobody's word")
        self.assertEqual(self.listed()[name][1], "new")
        # Approving again sets the untrusted folder aside and makes its own.
        self.assertEqual(self.run_("approve", name, self.listed()[name][0])[0], 0)
        self.assertEqual(self.run_("check", name)[0], 0)
        self.assertTrue(any(p.name.startswith(".root.untrusted-") for p in self.state.iterdir()))

    def test_a_link_and_a_bad_name_never_run(self):
        link = self.state / "startup.d" / "20-link.root.sh"
        link.symlink_to(self.hook)
        self.assertNotIn(link.name, self.listed())
        self.assertNotEqual(self.run_("check", link.name)[0], 0)
        self.assertNotEqual(self.run_("approve", "../x.root.sh", "0" * 64)[0], 0)


class Staged(Helper):
    """What a start runs: a copy of the hook as it was approved, read once
    into a folder only root writes. Asked whether it may run and then run
    by its name, the file could be changed between the two by whoever else
    writes the state's folder."""
    def stage(self, name, staged=None):
        p = subprocess.run(["bash", HELPER, "stage", name], capture_output=True, text=True, check=False,
                           env=dict(os.environ, AERIE_ROOT_HOOK_STATE=str(self.state),
                                    AERIE_ROOT_HOOK_STAGED=str(staged or self.state / "roots-own")))
        return p.returncode, p.stdout.strip()

    def approve(self, name):
        self.assertEqual(self.run_("approve", name, self.listed()[name][0])[0], 0)

    def test_a_copy_is_made_of_a_hook_as_it_was_approved_and_of_no_other(self):
        name = self.hook.name
        self.assertEqual(self.stage(name), (1, ""), "not approved: nothing to run")
        self.approve(name)
        rc, path = self.stage(name)
        self.assertEqual((rc, path), (0, str(self.state / "roots-own" / name)))
        self.assertEqual(Path(path).read_text(), "#!/bin/sh\necho hello\n")
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o755, "the account runs it and cannot write it")
        self.assertEqual(subprocess.run([path], capture_output=True, text=True, check=True).stdout, "hello\n")

    def test_the_copy_is_what_was_read_whatever_the_name_holds_afterwards(self):
        name = self.hook.name
        self.approve(name)
        _rc, path = self.stage(name)
        self.hook.write_text("#!/bin/sh\necho changed\n")
        self.assertEqual(Path(path).read_text(), "#!/bin/sh\necho hello\n", "the start runs what it read")
        self.assertEqual(self.stage(name), (1, ""), "changed since its approval: it waits again")
        self.assertFalse(os.path.exists(path), "...and no copy of the earlier approval is left to run")

    def test_what_is_no_plain_file_is_never_copied(self):
        name = self.hook.name
        self.approve(name)
        elsewhere = self.state / "elsewhere.sh"
        elsewhere.write_text("#!/bin/sh\necho hello\n")
        self.hook.unlink()
        self.hook.symlink_to(elsewhere)
        self.assertEqual(self.stage(name), (1, ""), "a link, though it leads to the same bytes")
        self.hook.unlink()
        os.mkfifo(self.hook)
        self.assertEqual(self.stage(name), (1, ""), "a pipe")
        self.assertEqual(self.stage("../etc/passwd"), (1, ""))
        self.assertEqual(self.stage("30-off.disabled.sh"), (1, ""))

    def test_a_machine_that_can_keep_no_copy_says_so_apart_from_a_refusal(self):
        name = self.hook.name
        self.approve(name)
        (self.state / "a-file").write_text("x")
        self.assertEqual(self.stage(name, self.state / "a-file" / "under"), (3, ""), "no folder can be made there")


class Module(unittest.TestCase):
    def test_listing_and_acting_through_the_helper(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "startup.d").mkdir()
            (Path(d) / "startup.d" / "a.root.sh").write_text("#!/bin/sh\nid\n")
            (Path(d) / "startup.d" / "b.sh").write_text("#!/bin/sh\necho mine\n")
            (Path(d) / "startup.d" / "c.disabled.sh").write_text("#!/bin/sh\n")
            roothooks.configure(state=d)
            got = roothooks.listing()["hooks"]
            self.assertEqual([(h["name"], h["state"], h["root"]) for h in got], [("a.root.sh", "new", True), ("b.sh", "new", False)])
            # A hook that waits did not run, and the Doctor says so by name.
            said = roothooks.doctor_lines()
            self.assertEqual([(ln["level"], ln["text"]) for ln in said], [("warn", "2 startup hooks wait for approval and did not run at the start")])
            self.assertIn("a.root.sh, b.sh", said[0]["detail"])
            self.assertEqual(roothooks.act({"action": "approve", "name": "c.disabled.sh", "sha": "f" * 64})[1], 400)
            self.assertEqual(roothooks.act({"action": "approve", "name": "b.sh", "sha": got[1]["sha"]})[1], 200)
            self.assertIn("id", got[0]["text"])
            r, status = roothooks.act({"action": "approve", "name": "a.root.sh", "sha": got[0]["sha"]})
            self.assertEqual(status, 200)
            self.assertEqual(r["hooks"][0]["state"], "approved")
            r, status = roothooks.act({"action": "approve", "name": "a.root.sh", "sha": "f" * 64})
            self.assertEqual(status, 409)
            self.assertEqual(roothooks.act({"action": "wipe", "name": "a.root.sh"})[1], 400)
            self.assertEqual(roothooks.doctor_lines(), [], "with every hook approved the Doctor has nothing to say")


if __name__ == "__main__":
    unittest.main()
