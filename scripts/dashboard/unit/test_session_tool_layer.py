"""A session's own layer over a toolchain it writes into as it runs (flutter):
an overlay's top folder is its upper's, so the upper is the session
account's with the tree's own mode (root's and 0700, the account could not
list the tree); the tree is read through a mapping that makes its owner the
account, so what the session writes under folders that are the job account's
lands in its own layer; and where the tree cannot be mapped the layer still
opens over the tree as it is."""
import importlib.machinery
import importlib.util
import os
import shutil
import stat
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


session = load("bb_session_tool_layer", os.path.join(ROOT, "nodes", "bb-session"))
UID, GID = 4242, 4243          # the session account
OWNER = (os.getuid(), os.getgid())   # the tree's owner here: whoever runs the test


class Layer(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.tree = os.path.join(self.d, "store", "flutter")
        os.makedirs(os.path.join(self.tree, "bin"))
        os.chmod(self.tree, 0o755)
        self.over = os.path.join(self.d, "tmp", ".bb-flutter")
        self.mounts, self.owned, self.mapped = [], {}, []

    def apply(self, userns="ns", maps=True, refuse_mapped=False):
        def mount(src, target, fstype, flags, data=None):
            if refuse_mapped and data and f"lowerdir={self.over}/lower" in data:
                raise OSError(22, "Invalid argument")
            self.mounts.append((fstype, target, data))

        def bind(src, target, ns):
            self.mapped.append((src, target, ns))
            return maps
        with mock.patch.object(session, "_mount", mount), mock.patch.object(session, "_bind_idmapped", bind), \
                mock.patch.object(session, "_USERNS_TOOLS", userns), \
                mock.patch("os.chown", lambda p, u, g: self.owned.__setitem__(p, (u, g))):
            session._apply(("overlay", self.tree, self.over), UID, GID)
        return self.mounts[-1][2] if self.mounts else ""

    def test_the_tree_is_read_as_the_accounts_and_the_layer_is_the_accounts_own(self):
        data = self.apply()
        self.assertEqual(self.mapped, [(self.tree, f"{self.over}/lower", "ns")])
        self.assertEqual(data, f"lowerdir={self.over}/lower,upperdir={self.over}/upper,workdir={self.over}/work")
        self.assertEqual(self.owned[f"{self.over}/upper"], (UID, GID))
        self.assertEqual(stat.S_IMODE(os.stat(f"{self.over}/upper").st_mode), 0o755, "the tree's own mode, never 0700")
        # What the overlay keeps for itself stays root's and shut.
        self.assertEqual((self.owned[self.over], self.owned[f"{self.over}/work"]), ((0, 0), (0, 0)))
        self.assertEqual(stat.S_IMODE(os.stat(f"{self.over}/work").st_mode), 0o700)

    def test_a_tree_that_cannot_be_mapped_is_still_listed_and_run(self):
        data = self.apply(maps=False)
        self.assertEqual(data, f"lowerdir={self.tree},upperdir={self.over}/upper,workdir={self.over}/work")
        self.assertEqual(self.owned[f"{self.over}/upper"], OWNER, "the top folder is the tree's owner's, with its mode")
        self.assertEqual(stat.S_IMODE(os.stat(f"{self.over}/upper").st_mode), 0o755)
        # ...and so with no mapping made at all (a kernel that makes none).
        self.mounts.clear(); self.mapped.clear()
        self.assertIn(f"lowerdir={self.tree},", self.apply(userns=None))
        self.assertEqual(self.mapped, [])

    def test_an_overlay_that_will_not_take_a_mapped_tree_opens_over_the_tree_itself(self):
        data = self.apply(refuse_mapped=True)
        self.assertEqual(data, f"lowerdir={self.tree},upperdir={self.over}/upper,workdir={self.over}/work")
        self.assertEqual(self.owned[f"{self.over}/upper"], OWNER)

    def test_a_tree_that_is_the_accounts_already_needs_no_mapping(self):
        with mock.patch.object(session, "_mount", lambda *a, **k: self.mounts.append(a)), \
                mock.patch.object(session, "_bind_idmapped", lambda *a: self.mapped.append(a) or True), \
                mock.patch.object(session, "_USERNS_TOOLS", "ns"), mock.patch("os.chown", lambda p, u, g: self.owned.__setitem__(p, (u, g))):
            session._apply(("overlay", self.tree, self.over), *OWNER)
        self.assertEqual(self.mapped, [])
        self.assertEqual(self.owned[f"{self.over}/upper"], OWNER)


if __name__ == "__main__":
    unittest.main()
