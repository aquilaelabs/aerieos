"""AerieOS installed from the page on the machine's own screen: the agent's
os-install job lays a disk out only on a start the medium's menu asked the
installer of, only as root, and only onto a disk the image's own list offers
at that moment; the node reports its disks on that start and on no other; and
the image's list leaves out the medium and a disk in use."""
import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(HERE, ".."))
import agentpkg  # noqa: E402

TOOL = os.path.join(ROOT, "image", "mkosi.extra", "usr", "lib", "aerieos-os", "install-disks")


class Job:
    def __init__(self):
        self.log = []

    def say(self, s):
        self.log.append(s)

    def text(self):
        return "".join(self.log)


def script(path, body):
    with open(path, "w") as f:
        f.write("#!/usr/bin/env bash\n" + body)
    os.chmod(path, stat.S_IRWXU)
    return path


class World:
    """A machine started from the medium, in a folder: the kernel's line, the
    medium's live folder, a list of disks that offers /dev/vda alone and a
    lay-disk that writes down what it was asked."""

    def __init__(self, cmdline="boot=live components quiet aerie_install=1"):
        self.d = tempfile.mkdtemp()
        with open(os.path.join(self.d, "cmdline"), "w") as f:
            f.write(cmdline + "\n")
        live = os.path.join(self.d, "medium", "live")
        os.makedirs(live)
        for name in ("filesystem.squashfs", "vmlinuz", "initrd"):
            with open(os.path.join(live, name), "w") as f:
                f.write(name)
        with open(os.path.join(live, "release"), "w") as f:
            f.write("AERIE_OS_VERSION=0.9.0\n")
        with open(os.path.join(self.d, "cpuinfo"), "w") as f:
            f.write("processor\t: 0\nflags\t\t: fpu vme vmx sse\n")
        self.laid = os.path.join(self.d, "laid")
        disks = json.dumps([{"name": "/dev/vda", "size": 24 * 2**30, "model": "QEMU", "tran": "virtio", "holds": []}])
        self.env = {
            "AERIE_CMDLINE": os.path.join(self.d, "cmdline"), "AERIE_LIVE_MEDIUM": os.path.join(self.d, "medium"),
            "AERIE_CPUINFO": os.path.join(self.d, "cpuinfo"),
            "AERIE_OS_INSTALL_DISKS": script(os.path.join(self.d, "install-disks"),
                                          f"case \"$1\" in --json) echo '{disks}';; --check) [ \"$2\" = /dev/vda ];; esac\n"),
            "AERIE_OS_LAY_DISK": script(os.path.join(self.d, "lay-disk"), f'echo "$@" > {self.laid}\nexit "${{AERIE_FAKE_LAY_FAILS:-0}}"\n')}


class TheAgent(unittest.TestCase):
    def setUp(self):
        self.agent = agentpkg.load("aerieos_agent_osinstall")
        self.av = sys.modules[self.agent.Agent.__module__.rsplit(".", 1)[0] + ".osimage"]

        class A(self.av.OsImageMixin):
            def _sh(self, job, argv, timeout=0, **kw):
                r = subprocess.run(argv, capture_output=True, text=True, check=False)
                job.say(r.stdout + r.stderr)
                return r.returncode

        self.A = A

    def run_job(self, w, cfg, root=True, extra=None):
        job = Job()
        with mock.patch.dict(os.environ, {**w.env, **(extra or {})}), \
                mock.patch.object(self.av.os, "geteuid", lambda: 0 if root else 1000), \
                mock.patch.object(self.av.subprocess, "run", self.no_mount(self.av.subprocess.run)):
            return self.A()._apply_os_install(job, cfg), job.text()

    @staticmethod
    def no_mount(real):
        """mount, umount and sync are root's and the machine's: refused here
        as a disk with no fifth partition refuses, and never run."""
        def run(argv, *a, **k):
            if argv[0] in ("mount", "umount", "sync"):
                return subprocess.CompletedProcess(argv, 32 if argv[0] == "mount" else 0, b"", b"")
            return real(argv, *a, **k)
        return run

    def test_the_node_reports_its_disks_only_on_the_installers_start(self):
        w = World()
        with mock.patch.dict(os.environ, w.env):
            m = self.av.install_medium()
        self.assertEqual((m["asked"], m["version"], m["vmhost"]), (True, "0.9.0", True))
        self.assertEqual([d["name"] for d in m["disks"]], ["/dev/vda"])
        for line in ("boot=live components quiet", "bbinstaller=1 aerie_install_to=/dev/vda", "aerie_install=10"):
            with mock.patch.dict(os.environ, World(line).env):
                self.assertEqual(self.av.install_medium(), {}, line)

    def test_a_list_that_names_something_other_than_a_device_is_not_passed_on(self):
        w = World()
        script(w.env["AERIE_OS_INSTALL_DISKS"], "echo '[{\"name\": \"/dev/vda; reboot\"}, {\"name\": \"/etc/passwd\"}, 7, {\"name\": \"/dev/vdb\", \"holds\": [3]}]'\n")
        with mock.patch.dict(os.environ, w.env):
            self.assertEqual([d["name"] for d in self.av.install_disks()], ["/dev/vdb"])
        script(w.env["AERIE_OS_INSTALL_DISKS"], "echo not json\n")
        with mock.patch.dict(os.environ, w.env):
            self.assertEqual(self.av.install_disks(), [])

    def test_the_disk_is_laid_out_with_the_mediums_own_pieces(self):
        w = World()
        (state, code), said = self.run_job(w, {"disk": "/dev/vda", "features": ["vmhost"]})
        self.assertEqual((state, code), ("succeeded", 0), said)
        live = os.path.join(w.d, "medium", "live")
        with open(w.laid) as f:
            self.assertEqual(f.read().split(), ["/dev/vda", f"{live}/filesystem.squashfs", f"{live}/vmlinuz", f"{live}/initrd",
                                                f"{live}/release", os.path.join(w.d, "grub.cfg"), "--grow"])
        self.assertIn("AerieOS is on /dev/vda", said)
        self.assertIn("could not be written", said, "features that did not reach the disk are said, not dropped in silence")

    def test_never_on_a_machine_that_was_not_started_from_the_installer(self):
        w = World("root=/dev/mapper/aerieroot aerieslot=a quiet")
        (state, code), said = self.run_job(w, {"disk": "/dev/vda"})
        self.assertEqual((state, code), ("failed", 77))
        self.assertIn("was not started from the installer", said)
        self.assertFalse(os.path.exists(w.laid))

    def test_never_without_root_and_never_a_disk_the_list_does_not_offer(self):
        w = World()
        (state, code), said = self.run_job(w, {"disk": "/dev/vda"}, root=False)
        self.assertEqual((state, code), ("failed", 77))
        for disk in ("/dev/vdb", "", "/dev/vda --grow", "vda", "/dev/../tmp/x", None):
            (state, code), said = self.run_job(w, {"disk": disk})
            self.assertEqual((state, code), ("failed", 64), disk)
            self.assertIn("is not one AerieOS can be installed onto here", said)
        self.assertFalse(os.path.exists(w.laid))

    def test_a_medium_with_no_root_image_and_a_layout_that_fails_install_nothing(self):
        w = World()
        (state, code), said = self.run_job(w, {"disk": "/dev/vda"}, extra={"AERIE_FAKE_LAY_FAILS": "3"})
        self.assertEqual((state, code), ("failed", 3))
        self.assertIn("nothing is installed", said)
        self.assertNotIn("AerieOS is on", said)
        os.remove(os.path.join(w.d, "medium", "live", "filesystem.squashfs"))
        os.remove(w.laid)
        (state, code), said = self.run_job(w, {"disk": "/dev/vda"})
        self.assertEqual((state, code), ("failed", 66))
        self.assertFalse(os.path.exists(w.laid))

    def test_the_job_is_one_the_agent_answers(self):
        plane = sys.modules[self.agent.Agent.__module__.rsplit(".", 1)[0] + ".configplane"]
        with open(plane.__file__, encoding="utf-8") as f:
            self.assertIn('"os-install": ("_apply_os_install", False, "cfg")', f.read())


LSBLK = {"blockdevices": [
    {"name": "/dev/sda", "size": 8 * 10**9, "model": "Flash_Drive", "tran": "usb", "type": "disk", "mountpoints": [None],
     "children": [{"name": "/dev/sda1", "size": 8 * 10**9, "fstype": "iso9660", "label": "AERIE_OS", "type": "part", "mountpoints": ["/run/live/medium"]}]},
    {"name": "/dev/sdb", "size": 500 * 10**9, "model": "WDC  WD5000", "tran": "sata", "type": "disk", "mountpoints": [None],
     "children": [{"name": "/dev/sdb1", "size": 499 * 10**9, "fstype": "ntfs", "label": "Data", "type": "part", "mountpoints": [None]}]},
    {"name": "/dev/sdc", "size": 10**12, "model": None, "tran": "sata", "type": "disk", "mountpoints": [None],
     "children": [{"name": "/dev/sdc1", "size": 10**12, "fstype": "ext4", "label": None, "type": "part", "mountpoints": ["/mnt/in-use"]}]},
    {"name": "/dev/sdd", "size": 16 * 10**9, "model": "Stick", "tran": "usb", "type": "disk", "mountpoints": [None]},
    {"name": "/dev/nvme0n1", "size": 2 * 10**12, "model": "Fast NVMe", "tran": "nvme", "type": "disk", "fstype": "zfs_member", "label": "tank", "mountpoints": [None]},
    {"name": "/dev/loop0", "size": 10**9, "type": "loop", "mountpoints": ["/run/rootfs"]},
    {"name": "/dev/sr0", "size": 10**9, "type": "rom", "mountpoints": [None]},
    {"name": "/dev/zram0", "size": 10**9, "type": "disk", "mountpoints": ["[SWAP]"]}]}


class TheList(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_loader("install_disks", SourceFileLoader("install_disks", TOOL))
        self.tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.tool)

    def test_the_medium_a_disk_in_use_and_what_is_no_disk_are_never_offered(self):
        got = self.tool.disks(json.dumps(LSBLK), skip={"sdd"})
        self.assertEqual([d["name"] for d in got], ["/dev/sdb", "/dev/nvme0n1"],
                         "sda holds the mounted medium, sdc is in use, sdd is the medium's own disk, and loop, rom and zram are no disk")
        b, n = got
        self.assertEqual((b["model"], b["tran"]), ("WDC WD5000", "sata"))
        self.assertEqual(b["holds"], [{"name": "/dev/sdb1", "size": 499 * 10**9, "fstype": "ntfs", "label": "Data"}])
        self.assertEqual(n["holds"], [{"name": "/dev/nvme0n1", "size": 2 * 10**12, "fstype": "zfs_member", "label": "tank"}],
                         "a filesystem on the whole disk is what it holds")
        self.assertEqual(self.tool.what(b), "500 GB WDC WD5000 · sata")
        self.assertEqual(self.tool.disks("not json", skip=set()), [])

    def test_the_console_installer_reads_the_same_list(self):
        with open(os.path.join(os.path.dirname(TOOL), "installer"), encoding="utf-8") as f:
            inst = f.read()
        self.assertIn('disk_rows() { "$LIB/install-disks"; }', inst)
        self.assertNotIn("lsblk -J", inst, "one list, in one place")
        self.assertTrue(os.access(TOOL, os.X_OK))


if __name__ == "__main__":
    unittest.main()
