"""A toolchain whose tools take a lock its store refuses (its row's
source.locks, a sentence) is refused at once, with that sentence, where the
store does not grant an exclusive lock on a file opened for reading: asked
of the store as the tool asks it, with the system's own flock, which a
stand-in on the PATH answers for here. A store that grants it installs as
ever, a row that names no lock is never asked, and the folder a node mounted
for a toolchain is emptied, never removed."""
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


class Locks(unittest.TestCase):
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

    def refusing(self):
        """A PATH whose flock refuses every lock, as a share that will not
        grant one answers."""
        d = os.path.join(self.root, "nolock")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "flock"), "w") as f:
            f.write("#!/bin/sh\necho 'flock: 7: Bad file descriptor' >&2\nexit 65\n")
        os.chmod(os.path.join(d, "flock"), 0o755)
        return d + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin")

    def left(self):
        """The probe's files left anywhere under the store."""
        return [f for _, _, fs in os.walk(self.s.store) for f in fs if f.startswith(".bb-lock.")]

    def test_the_store_is_asked_as_the_tool_asks(self):
        rc, out = self.s.sh(f'sdk_lock_granted "{self.s.store}" && echo granted')
        self.assertIn("granted", out, "a folder on a local disk grants it")
        rc, out = self.s.sh(f'sdk_lock_granted "{self.s.store}" && echo granted || echo refused', PATH=self.refusing())
        self.assertIn("refused", out)
        # ...of the nearest folder that is there, and nothing is left behind.
        rc, out = self.s.sh(f'sdk_lock_granted "{self.s.store}/here/kit/not/yet" && echo granted')
        self.assertIn("granted", out)
        self.assertEqual(self.left(), [])

    def test_a_store_that_refuses_the_lock_refuses_the_install_at_once(self):
        self.kit(locks=SENTENCE)
        rc, out = self.s.sh("sdk_install kit", PATH=self.refusing())
        self.assertNotEqual(rc, 0, out)
        self.assertIn(f"kit cannot be kept on this toolchain store: {SENTENCE}", out)
        self.assertFalse(os.path.exists(self.mark), "nothing of it ran")
        self.assertFalse(os.path.exists(self.s.dir("kit")), "and nothing of it is in the store")
        self.assertEqual(self.left(), [])

    def test_a_store_that_grants_it_installs_as_ever(self):
        self.kit(locks=SENTENCE)
        rc, out = self.s.sh("sdk_install kit")
        self.assertEqual(rc, 0, out)
        self.assertTrue(os.path.exists(os.path.join(self.s.dir("kit"), "bin", "kit")))

    def test_a_row_that_names_no_lock_is_never_asked(self):
        self.kit()
        rc, out = self.s.sh("sdk_install kit", PATH=self.refusing())
        self.assertEqual(rc, 0, out)
        self.assertTrue(os.path.exists(self.mark))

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
        self.s.row("kit", {"kind": "script", "url": url, "run": ["sh", "{script}", "{dir}"], "locks": SENTENCE,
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
