"""The bare-metal lab suite asks of the wall what the installer makes.

The installer writes the wall's folders with no port and only takes a port
table away; the suite still looked for that table and for it alone, so its
check could not pass on any machine. The two are held to each other, and
the suite's own command is run against stand-ins for a machine with a table
left over and one without."""
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(os.path.abspath(__file__)).parents[3]
SUITE = (ROOT / "scripts" / "dashboard" / "test" / "lab-baremetal.mjs").read_text(encoding="utf-8")
INSTALLER = (ROOT / "nodes" / "install-controller.sh").read_text(encoding="utf-8")


def asked():
    """The command the suite runs in the machine for the wall, as shell."""
    m = re.search(r'const walls = await inVm\(ip, "((?:[^"\\]|\\.)*)"\);', SUITE)
    assert m, "the suite reads the wall"
    return m.group(1).replace('\\"', '"').replace("/etc/bb-session.wall", "$WALL")


class Wall(unittest.TestCase):
    def test_the_installer_names_no_port_and_makes_no_table(self):
        self.assertIn("COVER=%s\\nPORTS=\\n", INSTALLER)
        self.assertNotRegex(INSTALLER, r"nft (?:add|create) table")
        self.assertNotRegex(INSTALLER, r"nft -f")

    def test_the_suite_asks_for_no_table(self):
        self.assertNotIn("guard-up", SUITE)
        self.assertNotRegex(SUITE, r"nft list table inet \w+_wall")
        self.assertIn("/^PORTS=$/m.test(walls) && /^wall-tables=0$/m.test(walls)", SUITE)

    def said(self, tables):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        with open(os.path.join(d, "wall"), "w") as f:
            f.write("ACCOUNT=builder\nJOBS_USER=bb\nCOVER=/var/lib/aerieos-controller\nPORTS=\n")
        nft = os.path.join(d, "nft")
        with open(nft, "w") as f:
            f.write("#!/bin/sh\nprintf '%s' \"$TABLES\"\n")
        os.chmod(nft, os.stat(nft).st_mode | stat.S_IXUSR)
        return subprocess.run(["bash", "-c", asked()], capture_output=True, text=True, check=False, timeout=30,
                              env={"PATH": d + ":" + os.environ.get("PATH", "/usr/bin:/bin"),
                                   "WALL": os.path.join(d, "wall"), "TABLES": tables}).stdout

    def test_its_command_counts_a_table_left_over(self):
        clean = self.said("table inet filter\ntable ip nat\n")
        self.assertRegex(clean, r"(?m)^PORTS=$")
        self.assertRegex(clean, r"(?m)^wall-tables=0$")
        self.assertRegex(self.said("table inet filter\ntable inet builderbot_wall\n"), r"(?m)^wall-tables=1$")
        self.assertRegex(self.said(""), r"(?m)^wall-tables=0$")


if __name__ == "__main__":
    unittest.main()
