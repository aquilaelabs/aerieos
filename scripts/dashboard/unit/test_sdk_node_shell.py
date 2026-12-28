"""aerie toolchains typed in a node account's own shell is about that node's
store, the one its agent names, or it does nothing: it installed into the
account's home, where neither the Library nor any session there looked."""
import os
import shutil
import subprocess
import tempfile
import unittest

LIB = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "..", "lib"))


class NodeShell(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.scope = os.path.join(self.tmp, "store", "n_1")
        os.makedirs(self.scope)
        self.addCleanup(self.mode, 0o755)

    def mode(self, m):
        for d in (os.path.dirname(self.scope), self.scope):
            os.chmod(d, m)

    def sh(self, script, **env):
        p = subprocess.run(["bash", "-c", f'set -euo pipefail\n. "{LIB}/common.sh"\n. "{LIB}/sdk.sh"\n' + script], capture_output=True, text=True, check=False,
                           env={"PATH": os.environ["PATH"], "HOME": os.path.join(self.tmp, "home"), "AERIE_LIB": LIB, "AERIE_SCRIPTS": os.path.dirname(LIB), **env}, timeout=60)
        return p.returncode, p.stdout.strip() + p.stderr

    def named(self):
        return {"AERIE_ROLE": "node", "SDK_ROOT": self.scope, "AERIE_SDK_SCOPE": "n_1"}

    def test_a_shell_told_the_nodes_store_reads_and_writes_that_one(self):
        self.assertEqual(self.sh("sdk_root", **self.named()), (0, self.scope))
        self.assertEqual(self.sh("sdk_operator_only install flutter; echo goes on", **self.named()), (0, "goes on"))

    @unittest.skipIf(os.geteuid() == 0, "root writes anywhere")
    def test_an_account_that_may_not_write_it_still_reads_it_and_installs_nothing(self):
        self.mode(0o555)
        self.assertEqual(self.sh("sdk_root", **self.named()), (0, self.scope))
        code, said = self.sh("sdk_operator_only install flutter; echo goes on", **self.named())
        self.assertNotEqual(code, 0)
        self.assertIn(f"may not write this node's toolchain store ({self.scope})", said)
        self.assertNotIn("goes on", said)

    def test_a_shell_that_names_no_store_installs_nothing(self):
        code, said = self.sh("sdk_operator_only install flutter; echo goes on", AERIE_ROLE="node")
        self.assertNotEqual(code, 0)
        self.assertIn("does not know this node's toolchain store", said)
        self.assertNotIn("goes on", said)

    def test_a_session_is_told_whose_it_is_first(self):
        code, said = self.sh("sdk_operator_only install flutter", CLAUDECODE="1", AERIE_ROLE="node")
        self.assertNotEqual(code, 0)
        self.assertIn("the operator's decision", said)

    def test_off_a_node_nothing_moves(self):
        self.assertEqual(self.sh("sdk_operator_only install flutter; echo goes on"), (0, "goes on"))


if __name__ == "__main__":
    unittest.main()
