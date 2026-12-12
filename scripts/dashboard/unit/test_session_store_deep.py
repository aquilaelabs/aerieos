"""The toolchain store in a session's view is read-only with everything
mounted in it: a toolchain the node keeps on its own disk is mounted at its
place in the store, and a read-only remount takes one mount, so the store's
bind is the kind that makes each mount under it read-only too."""
import importlib.machinery
import importlib.util
import os
import pwd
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


session = load("bb_session_store_deep", os.path.join(ROOT, "nodes", "bb-session"))
ME = pwd.getpwuid(os.getuid()).pw_name
NOWALL = {"AERIE_SESSION_WALL": "/nonexistent/wall", "AERIE_SESSION_MARKS": "/nonexistent/x"}


class StoreDeep(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.d, True))
        self.ws, home, self.store = f"{self.d}/ws", f"{self.d}/home", f"{self.d}/sdk/n_abcd"
        self.account = "u_0000abcd"
        for p in (f"{self.ws}/app", f"{home}/users/{self.account}", f"{self.store}/flutter/bin/cache", f"{self.store}/jdk/bin"):
            os.makedirs(p)
        self.c = {"SESSION_USER": ME, "WORKSPACE": self.ws, "HOME_ROOT": home, "DATA_STORE": "",
                  "ARTIFACTS_STORE": "", "RUNNER_DIR": "/nonexistent", "HIDE": "", "STATE_DIR": "",
                  "TOOLCHAINS_STORE": self.store}
        self.a = {"project": "app", "account": self.account, "home": f"{home}/users/{self.account}", "cwd": f"{self.ws}/app"}

    def test_the_store_is_bound_read_only_with_what_is_mounted_in_it(self):
        with mock.patch.dict(os.environ, NOWALL):
            steps = session.plan(self.c, dict(self.a), None)
        mine = [s for s in steps if s[-1] == self.store]
        self.assertEqual([s[0] for s in mine if s[0].startswith("bindro")], ["bindrodeep"], mine)
        # ...and Flutter's own layer still goes over its tree after it.
        kinds = [s[0] for s in steps]
        self.assertIn("overlay", kinds)
        self.assertLess(kinds.index("bindrodeep"), kinds.index("overlay"))

    def test_each_mount_under_it_is_made_read_only_the_shallowest_first(self):
        store = f"{self.d}/view/sdk"
        os.makedirs(store)
        calls = []
        table = [f"{self.d}/view", store, f"{store}/flutter/bin/cache", f"{store}/flutter", f"{store}-other/x"]
        ro = session.MS_BIND | session.MS_REMOUNT | session.MS_RDONLY
        with mock.patch.object(session, "_mount", lambda src, target, fstype, flags, data=None: calls.append((src, target, flags))), \
                mock.patch.object(session, "_mounts", lambda: table):
            session._apply(("bindrodeep", self.store, store), os.getuid(), os.getgid())
        self.assertEqual(calls[1], (self.store, store, ro))
        self.assertEqual(calls[2:], [(None, f"{store}/flutter", ro), (None, f"{store}/flutter/bin/cache", ro)])


if __name__ == "__main__":
    unittest.main()
