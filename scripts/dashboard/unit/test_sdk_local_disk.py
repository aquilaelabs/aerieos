"""A tool that cannot run from a network share says so in its entry
(source.local_disk, a sentence), and on a toolchain store that is a share its
install is refused at once with that sentence, before anything is fetched:
what the store is mounted as is read from the mount table, which a file
stands in for here. A store on the machine's own disk installs as ever, an
entry that does not say it is never asked, a first run that ran out its
time on a share says what its entry could say, and the folder a node
mounted for a toolchain is emptied, never removed."""
import os
import shutil
import tempfile
import unittest

import sdkstore

SENTENCE = "its tools take a lock that a network share refuses"
INSTALLER = """#!/bin/sh
touch "{mark}"
mkdir -p "$1/bin"
printf '#!/bin/sh\\necho kit\\n' > "$1/bin/kit"
chmod +x "$1/bin/kit"
"""


class LocalDisk(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.s = sdkstore.Store(self.root)
        self.mark = os.path.join(self.root, "installer-ran")

    def kit(self, **source):
        url, sha = self.s.file("kit-install.sh", INSTALLER.format(mark=self.mark))
        self.s.row("kit", {"kind": "script", "url": url, "run": ["sh", "{script}", "{dir}"],
                           "checksum": {"from": "pin", "sha256": sha}, "online": "it fetches nothing more", **source},
                   layout={"bin": ["bin"], "env": {}, "tool": "bin/kit"})

    def table(self, kind):
        """A mount table in which the store is mounted as `kind`, for
        FAKE_MOUNTINFO."""
        path = os.path.join(self.root, "mountinfo")
        with open(path, "w") as f:
            f.write("21 1 8:1 / / rw,relatime - ext4 /dev/sda1 rw\n"
                    f"80 21 0:55 / {self.s.store} rw,relatime - {kind} nas:/export rw\n")
        return path

    def test_a_store_is_a_share_by_what_it_is_mounted_as(self):
        for kind, want in (("nfs4", "nfs4"), ("nfs", "nfs"), ("cifs", "cifs"), ("fuse.sshfs", "fuse.sshfs"),
                           ("ext4", ""), ("xfs", ""), ("fuse.mergerfs", ""), ("zfs", "")):
            rc, out = self.s.sh(f'printf "[%s]" "$(sdk_share "{self.s.store}/here/kit")"', FAKE_MOUNTINFO=self.table(kind))
            self.assertIn(f"[{want}]", out, kind)
        # The mount that holds a folder is the deepest one over it: a folder of
        # the node's own disk mounted at a toolchain's place is no share.
        table = self.table("nfs4")
        with open(table, "a") as f:
            f.write(f"91 80 8:1 /var/lib/aerieos/toolchains-own/kit {self.s.dir('kit')} rw - ext4 /dev/sda1 rw\n")
        rc, out = self.s.sh(f'printf "[%s][%s]" "$(sdk_share "{self.s.dir("kit")}")" "$(sdk_share "{self.s.dir("jdk")}")"',
                            FAKE_MOUNTINFO=table)
        self.assertIn("[][nfs4]", out)

    def test_on_a_store_that_is_a_share_the_install_is_refused_at_once(self):
        self.kit(local_disk=SENTENCE)
        rc, out = self.s.sh("sdk_install kit", FAKE_MOUNTINFO=self.table("nfs4"))
        self.assertNotEqual(rc, 0, out)
        self.assertIn(f"kit cannot be kept on this toolchain store, a share (nfs4): {SENTENCE}", out)
        self.assertFalse(os.path.exists(self.mark), "nothing of it ran")
        self.assertFalse(os.path.exists(self.s.dir("kit")), "and nothing of it is in the store")

    def test_on_a_disk_of_the_machines_own_it_installs_as_ever(self):
        self.kit(local_disk=SENTENCE)
        rc, out = self.s.sh("sdk_install kit", FAKE_MOUNTINFO=self.table("ext4"))
        self.assertEqual(rc, 0, out)
        self.assertTrue(os.path.exists(os.path.join(self.s.dir("kit"), "bin", "kit")))

    def test_an_entry_that_does_not_say_it_goes_in_the_store_share_or_not(self):
        self.kit()
        rc, out = self.s.sh("sdk_install kit", FAKE_MOUNTINFO=self.table("nfs4"))
        self.assertEqual(rc, 0, out)
        self.assertTrue(os.path.exists(self.mark))

    def test_a_first_run_out_of_time_on_a_share_says_what_its_entry_could_say(self):
        self.kit()
        rc, out = self.s.sh(f'sdk_share_said kit "{self.s.dir("kit")}"', FAKE_MOUNTINFO=self.table("nfs4"))
        self.assertIn("this toolchain store is a share (nfs4): a tool that cannot run from one says local_disk in its entry", out)
        # Nothing to say on a disk of its own, or of an entry that says it already.
        rc, out = self.s.sh(f'sdk_share_said kit "{self.s.dir("kit")}"', FAKE_MOUNTINFO=self.table("ext4"))
        self.assertNotIn("local_disk", out)
        self.kit(local_disk=SENTENCE)
        rc, out = self.s.sh(f'sdk_share_said kit "{self.s.dir("kit")}"', FAKE_MOUNTINFO=self.table("nfs4"))
        self.assertNotIn("is a share", out)

    def test_a_folder_that_is_no_mount_is_removed_whole(self):
        d = os.path.join(self.root, "plain")
        os.makedirs(os.path.join(d, "bin"))
        rc, out = self.s.sh(f'sdk_placed "{d}" && echo placed; sdk_clear_dir "{d}"; [ -e "{d}" ] || echo gone')
        self.assertNotIn("placed", out)
        self.assertIn("gone", out)

    # A folder of the node's own disk mounted at a toolchain's place: no
    # test here may mount one, so the one question (is it a mount) is
    # answered yes for the folder named, and what follows is the real code.
    MOUNTED = 'is_mountpoint() {{ [ "${{1%/}}" = "{d}" ]; }}\n'

    def test_a_mounted_place_is_emptied_and_stays(self):
        d = os.path.join(self.root, "placed")
        os.makedirs(os.path.join(d, "bin", "cache"))
        for name in (".git", "bin/flutter"):
            with open(os.path.join(d, name), "w"):
                pass
        rc, out = self.s.sh(self.MOUNTED.format(d=d) + f'sdk_placed "{d}" && echo placed; sdk_clear_dir "{d}"')
        self.assertIn("placed", out)
        self.assertEqual((rc, os.listdir(d)), (0, []), out)
        # ...by a removal too, which leaves the folder to the node's agent.
        os.makedirs(os.path.join(d, "bin"))
        rc, out = self.s.sh(self.MOUNTED.format(d=d) + f'sdk_rm_tree "{d}"')
        self.assertEqual((rc, os.listdir(d)), (0, []), out)

    def test_an_install_that_fails_in_a_mounted_place_leaves_it_empty(self):
        url, sha = self.s.file("kit-install.sh", '#!/bin/sh\nmkdir -p "$1/half"\nexit 3\n')
        self.s.row("kit", {"kind": "script", "url": url, "run": ["sh", "{script}", "{dir}"], "local_disk": SENTENCE,
                           "checksum": {"from": "pin", "sha256": sha}, "online": "it fetches nothing more"},
                   layout={"bin": ["bin"], "env": {}, "tool": "bin/kit"})
        d = self.s.dir("kit")
        os.makedirs(d)
        rc, out = self.s.sh(self.MOUNTED.format(d=d) + "sdk_install kit")
        self.assertNotEqual(rc, 0, out)
        self.assertTrue(os.path.isdir(d), "the place stays: it is the agent's to take away")
        self.assertEqual(os.listdir(d), [], out)
        self.assertEqual([f for f in os.listdir(os.path.dirname(d)) if f.startswith(".bb-installing")], [], out)


if __name__ == "__main__":
    unittest.main()
