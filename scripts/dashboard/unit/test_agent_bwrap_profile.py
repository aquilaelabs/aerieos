"""A managed node that holds user namespaces back and ships no profile for
bubblewrap is given one by its agent, so a coding agent's own sandbox can
start there (Ubuntu 24.04: Codex asked to run every command outside its
sandbox). Written only where it is needed, never over a file that is there,
and taken away again where AppArmor will not load it."""
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "agent"))
from aerieos_agent import configplane  # noqa: E402


class Bwrap(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.d, True)
        self.profile = os.path.join(self.d, "apparmor.d", "bwrap-userns-restrict")
        self.abis = os.path.join(self.d, "apparmor.d", "abi")
        self.held = os.path.join(self.d, "held")
        self.sandbox = os.path.join(self.d, "bb-sandbox")
        os.makedirs(self.abis)
        for path, text in ((self.held, "1\n"), (self.sandbox, "#!/bin/sh\n"), (os.path.join(self.abis, "4.0"), "")):
            with open(path, "w") as f:
                f.write(text)
        self.loads, self.logged = [], []
        for name, value in (("BWRAP_PROFILE", self.profile), ("BWRAP_ABI_DIR", self.abis), ("USERNS_HELD", self.held),
                            ("SANDBOX_BIN", self.sandbox), ("log", self.logged.append)):
            p = mock.patch.object(configplane, name, value)
            p.start()
            self.addCleanup(p.stop)
        for target, value in (("os.geteuid", lambda: 0), ("shutil.which", lambda n: "/usr/sbin/" + n)):
            p = mock.patch(target, value)
            p.start()
            self.addCleanup(p.stop)

    def node(self):
        class Node(configplane.ConfigPlaneMixin):
            pass
        return Node()

    def load(self, code=0, said=""):
        def go(path):
            self.loads.append(path)
            return code, said
        return go

    def test_it_is_written_and_loaded_where_namespaces_are_held_and_none_is_there(self):
        n = self.node()
        n.allow_bwrap(load=self.load())
        with open(self.profile) as f:
            text = f.read()
        self.assertEqual(self.loads, [self.profile])
        self.assertIn("abi <abi/4.0>,", text)
        self.assertIn("profile bwrap /usr/bin/bwrap ", text)
        # bwrap holds capabilities in its namespace; what it runs holds none.
        bwrap, _, child = text.partition("profile unpriv_bwrap")
        self.assertIn("allow capability,", bwrap)
        self.assertIn("allow userns,", bwrap)
        self.assertIn("audit deny capability,", child)
        self.assertNotIn("allow capability,", child)
        self.assertIn("allow pix /** -> &bwrap//&unpriv_bwrap,", bwrap)
        self.assertIn("written and loaded", self.logged[-1])
        # Once an agent run: a second call looks at nothing.
        n.allow_bwrap(load=self.load())
        self.assertEqual(len(self.loads), 1)

    def test_the_newest_policy_version_the_system_has_is_named(self):
        with open(os.path.join(self.abis, "5.0"), "w") as f:
            f.write("")
        self.node().allow_bwrap(load=self.load())
        with open(self.profile) as f:
            self.assertIn("abi <abi/5.0>,", f.read())

    def test_a_file_already_there_is_never_replaced(self):
        with open(self.profile, "w") as f:
            f.write("# the system's own\n")
        self.node().allow_bwrap(load=self.load())
        with open(self.profile) as f:
            self.assertEqual(f.read(), "# the system's own\n")
        self.assertEqual(self.loads, [])

    def test_nothing_is_written_where_it_is_not_needed_or_not_ours_to_write(self):
        def not_held():
            with open(self.held, "w") as f:
                f.write("0\n")
        cases = {"namespaces not held": not_held,
                 "no switch at all": lambda: os.unlink(self.held),
                 "no policy version this profile is written for": lambda: os.unlink(os.path.join(self.abis, "4.0")),
                 "not a managed node": lambda: os.unlink(self.sandbox)}
        for why, change in cases.items():
            with self.subTest(why):
                self.setUp()
                change()
                self.node().allow_bwrap(load=self.load())
                self.assertFalse(os.path.lexists(self.profile), why)
                self.assertEqual(self.loads, [], why)
        self.setUp()
        with mock.patch("os.geteuid", lambda: 1000):
            self.node().allow_bwrap(load=self.load())
        self.assertFalse(os.path.lexists(self.profile), "an agent that is not root")
        self.setUp()
        with mock.patch("shutil.which", lambda n: None):
            self.node().allow_bwrap(load=self.load())
        self.assertFalse(os.path.lexists(self.profile), "a system without AppArmor's loader")

    def test_one_apparmor_will_not_load_is_taken_away_again(self):
        self.node().allow_bwrap(load=self.load(1, "syntax error, unexpected TOK_ID"))
        self.assertFalse(os.path.lexists(self.profile))
        self.assertIn("did not load its profile", self.logged[-1])
        self.assertIn("syntax error", self.logged[-1])


if __name__ == "__main__":
    unittest.main()
