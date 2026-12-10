"""An NFS share on an IPv6 server: the agent takes its source with the
address in brackets and no other way, and bb-sandbox's add-nfs reads the
bracketed address whole, so the export and the mountpoint are the fields
after it and the fstab line names the server as mount.nfs takes it."""
import os
import subprocess
import unittest

import agentpkg  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.join(HERE, "..", "..", "..", "nodes", "provision-linux.sh")
agent = agentpkg.load("nfs_source")


def add_nfs(spec):
    """cmd_add_nfs as the bash it is, with the two things it calls standing
    in: what it would write to fstab and mount, or what it refused with."""
    with open(CORE, encoding="utf-8") as f:
        src = f.read()
    a = src.index("cmd_add_nfs() {")
    fn = src[a:src.index("\n}\n", a) + 3]
    pre = ('die() { echo "refused: $*"; exit 1; }\nadd_fstab() { echo "fstab: $1"; }\n'
           'mount_one() { echo "mount: $1"; }\n')
    r = subprocess.run(["bash", "-c", "set -euo pipefail\n" + pre + fn + 'cmd_add_nfs "$1"', "bash", spec],
                       capture_output=True, text=True, timeout=30, check=False)
    return r.stdout.strip().split("\n")


class Agent(unittest.TestCase):
    def test_a_server_is_a_name_an_address_or_a_bracketed_ipv6_address(self):
        ok = agent.NFS_SOURCE.fullmatch
        for src in ("nas:/mnt/user/appdata", "nas.lan:/export", "192.168.1.9:/srv/a+b", "[2001:db8::1]:/export",
                    "[fe80::1]:/", "[::ffff:192.168.1.9]:/export"):
            self.assertTrue(ok(src), src)
        for src in ("2001:db8::1:/export", "[2001:db8::1]/export", "[nas]:/export", "nas:export", "nas :/x",
                    "[2001:db8::1]:/a b", "nas:/x\ny:/z", "[]:/x"):
            self.assertFalse(ok(src), src)


class Sandbox(unittest.TestCase):
    def test_a_bracketed_server_keeps_its_colons(self):
        self.assertEqual(add_nfs("[2001:db8::1]:/export:/mnt/x"),
                         ["fstab: [2001:db8::1]:/export /mnt/x nfs defaults,nofail,_netdev 0 0", "mount: /mnt/x"])
        self.assertEqual(add_nfs("[2001:db8::1]:/export:/mnt/x:ro")[0],
                         "fstab: [2001:db8::1]:/export /mnt/x nfs defaults,ro,nofail,_netdev 0 0")

    def test_a_named_server_is_read_as_before(self):
        self.assertEqual(add_nfs("nas.lan:/mnt/user/media:/auxiliary:ro"),
                         ["fstab: nas.lan:/mnt/user/media /auxiliary nfs defaults,ro,nofail,_netdev 0 0", "mount: /auxiliary"])

    def test_what_has_no_mountpoint_is_still_refused(self):
        self.assertIn("has no mountpoint", add_nfs("[2001:db8::1]:/export")[0])
        self.assertIn("has no mountpoint", add_nfs("nas:/export")[0])
        self.assertIn("must be absolute", add_nfs("[2001:db8::1]:/export:mnt")[0])
        self.assertIn("nothing is mounted there", add_nfs("[2001:db8::1]:/export:/workspace/x")[0])


if __name__ == "__main__":
    unittest.main()
