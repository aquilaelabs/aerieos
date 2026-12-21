"""ZFS pools on the controller's own machine: the agent reads
zpool's list and status into the census, its storage-pool job holds every
argument to its shape and every disk to the census before zpool runs, and
names disks by their by-id links; the controller keeps the census's pools
to their shape and queues the job for the own machine alone. Snapshots
(step 5): counted by kind for the census, taken with the oldest of the
kind pruned, rolled back only with the name typed again, and scheduled as
a system schedule the Storage page lists per pool."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import agentpkg  # noqa: E402

LIST = "tank\t4000000000000\t1000000000000\t3000000000000\tONLINE\t-\n"
STATUS = """  pool: tank
 state: ONLINE
  scan: scrub repaired 0B in 00:10:00 with 0 errors on Sun Oct 25 04:10:00 2026
config:

\tNAME                        STATE     READ WRITE CKSUM
\ttank                        ONLINE       0     0     0
\t  mirror-0                  ONLINE       0     0     0
\t    ata-WDC_WD20EFRX_WD-A   ONLINE       0     0     0
\t    ata-WDC_WD20EFRX_WD-B   ONLINE       0     0     0

errors: No known data errors
"""
SNAPS = ("tank@bb-hourly-20261027-2200\t1761602400\t1048576\n"
         "tank/data@bb-hourly-20261027-2200\t1761602400\t2097152\n"
         "tank@bb-hourly-20261027-2300\t1761606000\t1048576\n"
         "tank@bb-daily-20261028-0400\t1761624000\t3145728\n"
         "tank@manual-old\t1761000000\t10\n"
         "other@bb-manual-20261028-0900\t1761642000\t0\n")
DISKS = [{"name": "sda", "model": "WDC", "serial": "A", "size_mb": 1907729, "system": False, "holds": "", "parts": [{"name": "sda1", "holds": "ZFS pool tank"}]},
         {"name": "sdb", "model": "WDC", "serial": "B", "size_mb": 1907729, "system": False, "holds": "nothing", "parts": []},
         {"name": "sdc", "model": "WDC", "serial": "C", "size_mb": 1907729, "system": False, "holds": "nothing", "parts": []},
         {"name": "nvme0n1", "model": "SSD", "serial": "S", "size_mb": 488386, "system": True, "holds": "", "parts": [{"name": "nvme0n1p2", "holds": "squashfs at /"}]}]


class Job:
    def __init__(self):
        self.log = []

    def say(self, s):
        self.log.append(s)

    def step(self, s):
        self.log.append(f"[{s}]")

    def text(self):
        return "".join(self.log)


class BackupFolder(unittest.TestCase):
    """Each pool's folder for the controller's configuration copies is
    the controller's account's, so a copy reaches the pools at all."""

    def setUp(self):
        self.agent = agentpkg.load("aerieos_agent_pools_bk")
        self.pm = sys.modules[self.agent.Agent.__module__.rsplit(".", 1)[0] + ".pools"]

    def test_the_folder_is_made_the_accounts_and_a_link_is_left_alone(self):
        import tempfile
        top = tempfile.mkdtemp()
        me = (os.getuid(), os.getgid())
        names = sys.modules[self.agent.Agent.__module__.rsplit(".", 1)[0] + ".names"]
        today, *before = (f".{s}" for s in (names.SLUG, *names.EARLIER_SLUGS))
        self.pm.give_backup_dir(top, me)
        back = os.path.join(top, today, "backup")
        st = os.stat(back)
        self.assertEqual(((st.st_uid, st.st_gid), oct(st.st_mode & 0o777)), (me, "0o700"), "a pool with none gets today's name")
        kept = tempfile.mkdtemp()
        os.makedirs(os.path.join(kept, before[0]))
        self.pm.give_backup_dir(kept, me)
        self.assertEqual(sorted(os.listdir(kept)), [before[0]], "a pool that has one under an earlier name keeps it")
        self.assertTrue(os.path.isdir(os.path.join(kept, before[0], "backup")))
        other = tempfile.mkdtemp()
        top2 = tempfile.mkdtemp()
        os.symlink(other, os.path.join(top2, today))
        self.pm.give_backup_dir(top2, me)
        self.assertFalse(os.path.exists(os.path.join(other, "backup")), "a link where the folder goes is not followed")

    def test_another_disk_or_share_mounted_to_write_gets_the_folder_too(self):
        """The one place a copy is off the machine: a disk's or an NFS
        export's folder is given to the account, an SMB share's is made
        and left (its files' owner is the mount's), and one read-only or
        off is not touched."""
        import tempfile
        from unittest import mock
        root = tempfile.mkdtemp()
        for n in ("usb", "smb", "ro", "off"):
            os.makedirs(os.path.join(root, n))
        pm = self.pm
        array = sys.modules[self.agent.Agent.__module__.rsplit(".", 1)[0] + ".array"]

        class A(pm.PoolsMixin):
            state = {"ext_mounts": [{"name": "usb", "kind": "disk", "on": True}, {"name": "smb", "kind": "smb", "on": True},
                                    {"name": "ro", "kind": "nfs", "on": True, "ro": True}, {"name": "off", "kind": "nfs", "on": False}]}
        given = []
        with mock.patch.dict(os.environ, {"AERIE_OTHER_ROOT": root}), mock.patch.object(pm.os, "geteuid", return_value=0), \
             mock.patch.object(pm, "controller_account", return_value=(1, 2)), mock.patch.object(pm, "pools_now", return_value=[]), \
             mock.patch.object(array, "array_now", return_value={}), mock.patch.object(pm.os.path, "ismount", return_value=True), \
             mock.patch.object(pm, "give_backup_dir", side_effect=lambda top, acct, owned=True: given.append((os.path.basename(top), acct, owned))):
            A().backup_dirs_pass()
        self.assertEqual(given, [("usb", (1, 2), True), ("smb", (1, 2), False)])
        top = tempfile.mkdtemp()
        self.pm.give_backup_dir(top, (os.getuid() + 1, os.getgid()), owned=False)
        names = sys.modules[self.agent.Agent.__module__.rsplit(".", 1)[0] + ".names"]
        self.assertTrue(os.path.isdir(os.path.join(top, f".{names.SLUG}", "backup")), "made, and no owner asked of a share")

    def test_the_account_is_read_from_the_controllers_environment(self):
        import tempfile
        import pwd
        env = os.path.join(tempfile.mkdtemp(), "controller.env")
        me = pwd.getpwuid(os.getuid()).pw_name
        with open(env, "w") as f:
            f.write(f'AERIE_ACCOUNT="{me}"\n')
        with mock.patch.dict(os.environ, {"AERIE_CONTROLLER_ENV": env}):
            self.assertEqual(self.pm.controller_account(), (os.getuid(), os.getgid()))
        with mock.patch.dict(os.environ, {"AERIE_CONTROLLER_ENV": env + ".none"}):
            self.assertIsNone(self.pm.controller_account(), "no controller here: nothing to give")


class TheAgent(unittest.TestCase):
    def setUp(self):
        self.agent = agentpkg.load("aerieos_agent_pools")
        self.pm = sys.modules[self.agent.Agent.__module__.rsplit(".", 1)[0] + ".pools"]
        pm = self.pm
        ran = self.ran = []

        class A(pm.PoolsMixin):
            def _sh(self, job, argv, timeout=0, **kw):
                ran.append(argv)
                return 0

            def hello_again(self, why):
                self.said = why
        self.A = A

    def fake_out(self, argv, timeout=0):
        if argv[1:4] == ["list", "-H", "-p"] and "snapshot" in argv:
            return SNAPS
        if argv[1:2] == ["list"]:
            return LIST
        if argv[1:2] == ["status"]:
            return STATUS
        if argv[1:3] == ["get", "-H"]:
            return "/mnt/tank\n"
        if argv[1:3] == ["get", "-Hp"] and "used,available" in argv:
            return "1073741824\n2147483648\n"
        return ""

    def test_the_census_reads_each_pool_whole(self):
        with mock.patch.object(self.pm, "_out", side_effect=self.fake_out), mock.patch.object(self.pm.shutil, "which", return_value="/usr/sbin/zpool"):
            got = self.pm.pools_now()
        self.assertEqual(len(got), 1)
        p = got[0]
        self.assertEqual((p["name"], p["size_mb"], p["alloc_mb"], p["health"], p["mount"]), ("tank", 3814697, 953674, "online", "/mnt/tank"))
        self.assertEqual(p["vdevs"], [{"type": "mirror", "state": "online", "disks": [{"id": "ata-WDC_WD20EFRX_WD-A", "state": "online"}, {"id": "ata-WDC_WD20EFRX_WD-B", "state": "online"}]}])
        self.assertIn("scrub repaired 0B", p["scrub"])
        self.assertEqual(p["errors"], "No known data errors")
        # What can be stored, beside the raw size zpool list counts.
        self.assertEqual((p["used_mb"], p["avail_mb"]), (1024, 2048))

    def run_job(self, cfg):
        job = Job()
        with mock.patch.object(self.pm, "_out", side_effect=self.fake_out), mock.patch.object(self.pm, "disks_now", return_value=DISKS), \
             mock.patch.object(self.pm.shutil, "which", return_value="/usr/sbin/zpool"), mock.patch.object(self.pm.os, "geteuid", return_value=0), \
             mock.patch.object(self.pm, "by_id", side_effect=lambda n: f"/dev/disk/by-id/ata-{n}"):
            state, code = self.A()._apply_storage_pool(job, cfg)
        return state, code, job.text()

    def test_a_pool_another_machine_made_is_imported_as_it_is_and_again_after_a_boot(self):
        # Zpool import's list read; imported with no -f and no
        # upgrade, its datasets under /mnt, kept out of zpool.cache and
        # imported again by the minute pass; export forgets it.
        found = ("   pool: nas\n     id: 1234567890\n  state: ONLINE\n action: The pool can be imported using its name or numeric identifier.\n"
                 " config:\n\n\tnas  ONLINE\n\n   pool: Bad Name\n     id: 99\n  state: ONLINE\n")
        with mock.patch.object(self.pm, "_out", return_value=found), mock.patch.object(self.pm.shutil, "which", return_value="/usr/sbin/zpool"):
            got = self.pm.importable_now()
        self.assertEqual(got, [{"name": "nas", "id": "1234567890", "state": "online", "said": "The pool can be imported using its name or numeric identifier.", "elsewhere": False}])
        rec = os.path.join(tempfile.mkdtemp(), "imported.json")
        with mock.patch.dict(os.environ, {"AERIE_POOLS_IMPORTED": rec}):
            state, code, text = self.run_job({"pool": "import", "name": "nas", "id": "1234567890"})
            self.assertEqual(state, "succeeded", text)
            self.assertEqual(self.ran[-1], ["/usr/sbin/zpool", "import", "-o", "altroot=/mnt", "-o", "cachefile=none", "1234567890", "nas"])
            self.assertFalse([a for a in self.ran if "-f" in a or "upgrade" in a])
            self.ran.clear()
            with mock.patch.object(self.pm, "pools_now", return_value=[]), mock.patch.object(self.pm.shutil, "which", return_value="/usr/sbin/zpool"), \
                 mock.patch.object(self.pm.os, "geteuid", return_value=0), mock.patch.object(self.pm.subprocess, "run") as run:
                self.A().pools_pass()
            self.assertEqual(run.call_args[0][0][-2:], ["1234567890", "nas"])
            # Never forced: this machine's host id is pinned, and a
            # pool another machine has now is never taken from it.
            self.assertNotIn("-f", run.call_args[0][0])
            # ...and only by its number: a row with none is a name another
            # pool plugged in could carry, and is left.
            with open(rec, "w") as f:
                json.dump([{"name": "nas", "id": ""}], f)
            with mock.patch.object(self.pm, "pools_now", return_value=[]), mock.patch.object(self.pm.shutil, "which", return_value="/usr/sbin/zpool"), \
                 mock.patch.object(self.pm.os, "geteuid", return_value=0), mock.patch.object(self.pm.subprocess, "run") as run:
                self.A().pools_pass()
            self.assertFalse(run.called)
            state, code, text = self.run_job({"pool": "import", "name": "tank"})
            self.assertIn("is here already", text)
            with open(rec, "w") as f:
                json.dump([{"name": "nas", "id": "1"}, {"name": "tank", "id": "2"}], f)
            self.run_job({"pool": "export", "name": "tank"})
            with open(rec) as f:
                self.assertEqual([x["name"] for x in json.load(f)], ["nas"])
            # A pool destroyed is no longer one to import again.
            with open(rec, "w") as f:
                json.dump([{"name": "nas", "id": "1"}, {"name": "tank", "id": "2"}], f)
            self.run_job({"pool": "destroy", "name": "tank", "confirm": "tank"})
            with open(rec) as f:
                self.assertEqual([x["name"] for x in json.load(f)], ["nas"])

    def test_the_disks_are_read_for_pools_to_import_only_when_something_changed(self):
        # zpool import spins every disk up: a census every few minutes kept
        # them from ever spinning down.
        found = "   pool: nas\n     id: 1234567890\n  state: ONLINE\n"
        world = {"lsblk": "sda 100 A zfs_member nas\n", "list": "tank 1\n"}
        scans = []

        def out(argv, timeout=0):
            if argv[0] == "lsblk":
                return world["lsblk"]
            if argv[1] == "list":
                return world["list"]
            scans.append(argv)
            return found
        with mock.patch.object(self.pm, "_out", side_effect=out), mock.patch.object(self.pm.shutil, "which", return_value="/usr/sbin/zpool"):
            first = self.pm.importable_now()
            self.assertEqual((self.pm.importable_now(), len(scans)), (first, 1))
            self.assertEqual(first[0]["name"], "nas")
            world["lsblk"] += "sdb 100 B  \n"
            self.pm.importable_now()
            self.assertEqual(len(scans), 2, "a disk came")
            world["list"] = ""
            self.pm.importable_now()
            self.assertEqual(len(scans), 3, "a pool was exported")
            with mock.patch.object(self.pm.time, "monotonic", return_value=self.pm.time.monotonic() + self.pm.IMPORTABLE_AGE + 1):
                self.pm.importable_now()
            self.assertEqual(len(scans), 4, "and once a day")

    def test_this_machines_own_pool_from_before_comes_back_as_it_was(self):
        # A stick that died leaves its pools never exported, under
        # another host id; imported anyway with the name typed, one AerieOS
        # made comes back where it was and at every boot.
        found = ("   pool: tank\n     id: 42\n  state: ONLINE\n status: The pool was last accessed by another system.\n"
                 " action: The pool can be imported using its name or numeric identifier and\n\tthe '-f' flag.\n")
        with mock.patch.object(self.pm, "_out", return_value=found), mock.patch.object(self.pm.shutil, "which", return_value="/usr/sbin/zpool"):
            self.assertTrue(self.pm.importable_now()[0]["elsewhere"])
        state, code, text = self.run_job({"pool": "import", "name": "old", "id": "42", "force": True, "confirm": "ol"})
        self.assertEqual(state, "failed")
        self.assertIn("typed again", text)
        self.ran.clear()
        real = self.fake_out

        def out(argv, timeout=60):
            if argv[1:2] == ["list"]:
                return "old\t/mnt/old\ton\tno\nold/x\t/etc\ton\tno\n"
            return "/mnt/old\n" if argv[1:3] == ["get", "-H"] else real(argv, timeout)
        self.fake_out = out
        with mock.patch.object(self.pm, "pools_now", return_value=[]):
            state, code, text = self.run_job({"pool": "import", "name": "old", "id": "42", "force": True, "confirm": "old"})
        self.assertEqual(state, "succeeded", text)
        self.assertEqual(self.ran[0], ["/usr/sbin/zpool", "import", "-f", "-N", "-o", "cachefile=none", "42", "old"])
        self.assertIn(["/usr/sbin/zpool", "set", "cachefile=", "old"], self.ran)
        self.assertFalse([a for a in self.ran if "upgrade" in a or "altroot=/mnt" in a], "never upgraded, and back where it was")
        # Its datasets mounted only under /mnt, never all at once.
        mounts = [a[-1] for a in self.ran if a[1:2] == ["mount"]]
        self.assertEqual(mounts, ["old"])
        self.assertIn("old/x is not mounted: its mountpoint /etc is outside /mnt", text)
        # ...and the start of the machine, which imports this pool by
        # itself from now on, does not mount it there either.
        self.assertIn(["/usr/sbin/zpool", "set", "canmount=noauto", "old/x"], self.ran)

    def test_a_mirror_is_made_of_disks_that_hold_nothing_by_their_links(self):
        state, code, text = self.run_job({"pool": "create", "name": "data", "layout": "mirror", "disks": ["sdb", "sdc"]})
        self.assertEqual((state, code), ("succeeded", 0), text)
        argv = self.ran[-1]
        self.assertEqual(argv[1], "create")
        self.assertNotIn("-f", argv)
        self.assertEqual(argv[-3:], ["mirror", "/dev/disk/by-id/ata-sdb", "/dev/disk/by-id/ata-sdc"])
        self.assertIn("-m", argv)
        self.assertEqual(argv[argv.index("-m") + 1], "/mnt/data")

    def test_the_system_disk_a_held_disk_and_a_bad_shape_are_refused_before_zpool(self):
        for cfg, why in (({"pool": "create", "name": "x", "layout": "single", "disks": ["nvme0n1"]}, "system disk"),
                         ({"pool": "create", "name": "x", "layout": "single", "disks": ["sda"]}, "holds ZFS pool tank"),
                         ({"pool": "create", "name": "x", "layout": "mirror", "disks": ["sdb"]}, "takes 2 disk"),
                         ({"pool": "create", "name": "Tank!", "layout": "single", "disks": ["sdb"]}, "not a pool name"),
                         ({"pool": "create", "name": "tank", "layout": "single", "disks": ["sdb"]}, "here already"),
                         ({"pool": "destroy", "name": "tank"}, "takes its name again"),
                         ({"pool": "shrink", "name": "tank"}, "not a pool action"),
                         ({"pool": "scrub", "name": "nope"}, "no pool called")):
            self.ran.clear()
            state, code, text = self.run_job(cfg)
            self.assertEqual(state, "failed", cfg)
            self.assertIn(why, text)
            self.assertEqual(self.ran, [], cfg)

    def test_a_disk_with_something_mounted_on_it_is_refused_wipe_or_not(self):
        busy = [dict(d, mounted=True, parts=[{"name": "sdb1", "holds": "ext4 at /mnt/media"}], holds="") if d["name"] == "sdb" else d for d in DISKS]
        for cfg in ({"pool": "create", "name": "x", "layout": "single", "disks": ["sdb"], "wipe": True},
                    {"pool": "add", "name": "tank", "layout": "mirror", "disks": ["sdb", "sdc"], "wipe": True}):
            self.ran.clear()
            with mock.patch.object(sys.modules[__name__], "DISKS", busy):
                state, code, text = self.run_job(cfg)
            self.assertEqual((state, code), ("failed", 65), text)
            self.assertIn("sdb has something mounted on it", text)
            self.assertEqual(self.ran, [], cfg)

    def test_a_held_disk_goes_in_when_the_job_says_wipe_and_the_rest_run_as_named(self):
        # A single disk into a mirror pool is refused, wipe or not: it could
        # never be taken out again.
        state, code, text = self.run_job({"pool": "add", "name": "tank", "layout": "single", "disks": ["sda"], "wipe": True})
        self.assertEqual((state, code), ("failed", 64), text)
        self.assertIn("could not be taken out again", text)
        # ...and the same layout goes in, its held disk's labels wiped first,
        # zpool add itself never forced.
        state, code, text = self.run_job({"pool": "add", "name": "tank", "layout": "mirror", "disks": ["sda", "sdb"], "wipe": True})
        self.assertEqual(state, "succeeded", text)
        self.assertIn(["wipefs", "-a", "/dev/sda"], self.ran)
        self.assertEqual(self.ran[-1][1:4], ["add", "tank", "mirror"])
        self.run_job({"pool": "scrub", "name": "tank"})
        self.assertEqual(self.ran[-1][1:], ["scrub", "tank"])
        self.run_job({"pool": "replace", "name": "tank", "old": "ata-WDC_WD20EFRX_WD-A", "new": "sdb"})
        self.assertEqual(self.ran[-1][1:], ["replace", "tank", "ata-WDC_WD20EFRX_WD-A", "/dev/disk/by-id/ata-sdb"])
        self.run_job({"pool": "destroy", "name": "tank", "confirm": "tank"})
        self.assertEqual(self.ran[-1][1:], ["destroy", "-f", "tank"])
        self.run_job({"pool": "export", "name": "tank"})
        self.assertEqual(self.ran[-1][1:], ["export", "tank"])

    def test_a_disk_whose_name_moved_since_the_pick_is_refused(self):
        # The job carries the serial the person saw under sdb; another
        # disk under that name now is never written.
        state, code, text = self.run_job({"pool": "create", "name": "data", "layout": "mirror", "disks": ["sdb", "sdc"],
                                           "ids": {"sdb": {"serial": "Z"}, "sdc": {"serial": "C"}}})
        self.assertEqual(state, "failed", text)
        self.assertIn("is not the disk that was picked", text)
        self.assertFalse([a for a in self.ran if a[1:2] == ["create"]])
        state, code, text = self.run_job({"pool": "create", "name": "data", "layout": "mirror", "disks": ["sdb", "sdc"],
                                           "ids": {"sdb": {"serial": "B"}, "sdc": {"serial": "C"}}})
        self.assertEqual(state, "succeeded", text)

    def test_the_census_counts_each_pools_snapshots_by_kind_once_across_its_datasets(self):
        with mock.patch.object(self.pm, "_out", side_effect=self.fake_out), mock.patch.object(self.pm.shutil, "which", return_value="/usr/sbin/zfs"):
            got = self.pm.snapshots_now()
        self.assertEqual(sorted(got), ["other", "tank"])
        t = got["tank"]
        self.assertEqual((t["count"], t["used_mb"], t["kinds"]), (3, 7, {"hourly": 2, "daily": 1, "weekly": 0, "manual": 0}))
        self.assertEqual([x["name"] for x in t["newest"]], ["bb-daily-20261028-0400", "bb-hourly-20261027-2300", "bb-hourly-20261027-2200"])
        self.assertEqual(t["newest"][0]["at"], 1761624000)

    def run_snap(self, cfg):
        job = Job()
        with mock.patch.object(self.pm, "_out", side_effect=self.fake_out), mock.patch.object(self.pm.shutil, "which", return_value="/usr/sbin/zfs"), \
             mock.patch.object(self.pm.os, "geteuid", return_value=0), mock.patch.object(self.pm.time, "strftime", return_value="bb-hourly-20261028-0900"):
            state, code = self.A()._apply_storage_snapshot(job, cfg)
        return state, code, job.text()

    def test_a_snapshot_taken_prunes_the_oldest_of_its_kind_past_what_is_kept(self):
        state, code, text = self.run_snap({"snapshot": "take", "pool": "tank", "kind": "hourly", "keep": 2})
        self.assertEqual((state, code), ("succeeded", 0), text)
        self.assertEqual(self.ran[0][1:], ["snapshot", "-r", "tank@bb-hourly-20261028-0900"])
        # Three hourly with the new one, two kept: the oldest goes, whole.
        self.assertEqual(self.ran[1][1:], ["destroy", "-r", "tank@bb-hourly-20261027-2200"])
        self.assertEqual(len(self.ran), 2)
        self.assertIn("pruned tank@bb-hourly-20261027-2200", text)

    def test_a_rollback_takes_the_name_again_and_the_rest_are_refused_before_zfs(self):
        for cfg, why in (({"snapshot": "rollback", "pool": "tank", "name": "bb-daily-20261028-0400"}, "name again"),
                         ({"snapshot": "rollback", "pool": "tank", "name": "nope", "confirm": "nope"}, "named bb-KIND"),
                         ({"snapshot": "destroy", "pool": "tank", "name": "bb-daily-20261028-0500"}, "no snapshot"),
                         ({"snapshot": "destroy", "pool": "tank", "dataset": "other", "name": "bb-daily-20261028-0400"}, "named bb-KIND"),
                         ({"snapshot": "take", "pool": "nope"}, "not a pool"),
                         ({"snapshot": "take", "pool": "tank", "kind": "yearly"}, "kind is one of"),
                         ({"snapshot": "freeze", "pool": "tank"}, "not a snapshot action")):
            self.ran.clear()
            state, code, text = self.run_snap(cfg)
            self.assertEqual(state, "failed", cfg)
            self.assertIn(why, text)
            self.assertEqual(self.ran, [], cfg)
        self.run_snap({"snapshot": "rollback", "pool": "tank", "dataset": "tank/data", "name": "bb-hourly-20261027-2200", "confirm": "bb-hourly-20261027-2200"})
        self.assertEqual(self.ran[-1][1:], ["rollback", "-r", "tank/data@bb-hourly-20261027-2200"])
        self.run_snap({"snapshot": "destroy", "pool": "tank", "name": "bb-daily-20261028-0400"})
        self.assertEqual(self.ran[-1][1:], ["destroy", "tank@bb-daily-20261028-0400"])


class TheController(unittest.TestCase):
    def test_the_census_keeps_each_pool_to_its_shape(self):
        import nodes
        got = nodes._census({"pools": [{"name": "tank", "size_mb": 10, "alloc_mb": "x", "free_mb": 4, "health": "ONLINE<b>", "mount": "/mnt/tank",
                                        "scrub": "none requested", "errors": "No known data errors",
                                        "vdevs": [{"type": "mirror", "state": "online", "disks": [{"id": "ata-A", "state": "online"}, "junk"]}]},
                                       {"name": "Bad Name"}]})
        self.assertEqual(got["pools"], [{"name": "tank", "size_mb": 10, "alloc_mb": 0, "free_mb": 4, "health": "ONLINEb", "mount": "/mnt/tank", "encrypted": False, "locked": False,
                                         "scrub": "none requested", "errors": "No known data errors",
                                         "vdevs": [{"type": "mirror", "state": "online", "disks": [{"id": "ata-A", "state": "online"}]}]}])

    def test_the_verb_is_the_own_machines_and_holds_the_shapes(self):
        import nodes
        nodes.configure(state=tempfile.mkdtemp())
        self.assertEqual(nodes.node_storage_pool("user:t", "n_none", {"pool": "scrub", "name": "tank"})["error"], "no such node")

    def test_a_pool_to_import_is_one_the_census_lists(self):
        import nodes
        got = nodes._census({"pools_importable": [{"name": "nas", "id": "123", "state": "ONLINE", "said": "ok"}, {"name": "Bad"}, {"name": "x", "id": "1;rm"}]})
        self.assertEqual(got["pools_importable"], [{"name": "nas", "id": "123", "state": "ONLINE", "said": "ok", "elsewhere": False},
                                                   {"name": "x", "id": "", "state": "", "said": "", "elsewhere": False}])
        n = {"id": "n1", "name": "box", "kind": "agent", "live": True, "config": {"own": True},
             "reported": {"administers": True, "features": {"storage": {"zfs": True}}, "pools": [], "disks": [], "pools_importable": [{"name": "nas", "id": "123"}]}}
        with mock.patch.object(nodes, "node", return_value=n), mock.patch.object(nodes, "own_machine", return_value=True), \
             mock.patch.object(nodes, "node_locked", return_value=""), mock.patch.object(nodes, "system_job_for", return_value=None), \
             mock.patch.object(nodes, "audit"), mock.patch.object(nodes, "job_add", side_effect=lambda *a: {"ok": True, "job": "j1", "spec": a[3]}) as add:
            self.assertIn("waiting to be imported", nodes.node_storage_pool("user:t", "n1", {"pool": "import", "name": "data2"})["error"])
            self.assertIn("means something else", nodes.node_storage_pool("user:t", "n1", {"pool": "import", "name": "user"})["error"])
            r = nodes.node_storage_pool("user:t", "n1", {"pool": "import", "name": "nas"})
            self.assertTrue(r.get("ok"), r)
            self.assertEqual(add.call_args[0][3]["config"], {"pool": "import", "name": "nas", "id": "123"})
            # One another system used last is forced with its name typed.
            self.assertIn("name typed again", nodes.node_storage_pool("user:t", "n1", {"pool": "import", "name": "nas", "force": True, "confirm": "na"})["error"])
            r = nodes.node_storage_pool("user:t", "n1", {"pool": "import", "name": "nas", "force": True, "confirm": "nas"})
            self.assertEqual(add.call_args[0][3]["config"], {"pool": "import", "name": "nas", "id": "123", "force": True, "confirm": "nas"})
            # A census with no list says no pool waits: no word on the agent's age.
            del n["reported"]["pools_importable"]
            self.assertEqual(nodes.node_storage_pool("user:t", "n1", {"pool": "import", "name": "nas"})["error"],
                             "no pool called nas is waiting to be imported on box")

    def test_the_census_keeps_each_pools_snapshots_to_their_shape(self):
        import nodes
        got = nodes._census({"snapshots": {"tank": {"count": 2, "used_mb": "x", "kinds": {"hourly": 2, "odd": 1},
                                                    "newest": [{"name": "bb-hourly-20261027-2300", "at": 5}, {"name": "rm -rf", "at": 1}, "junk"]},
                                           "Bad Name": {"count": 1}, "other": "junk"}})
        self.assertEqual(got["snapshots"], {"tank": {"count": 2, "used_mb": 0, "kinds": {"hourly": 2, "daily": 0, "weekly": 0, "manual": 0},
                                                     "newest": [{"name": "bb-hourly-20261027-2300", "at": 5}]}})

    def test_the_snapshot_verb_is_the_own_machines_and_holds_the_shapes(self):
        import nodes
        nodes.configure(state=tempfile.mkdtemp())
        self.assertEqual(nodes.node_storage_snapshot("user:t", "n_none", {"snapshot": "take", "pool": "tank"})["error"], "no such node")
        with mock.patch.object(nodes, "node", return_value={"id": "n1", "name": "box", "kind": "agent", "live": True, "config": {"own": True},
                                                            "reported": {"administers": True, "features": {"storage": {"zfs": True}}, "pools": [{"name": "tank"}]}}), \
             mock.patch.object(nodes, "own_machine", return_value=True), mock.patch.object(nodes, "node_locked", return_value=""), \
             mock.patch.object(nodes, "system_job_for", return_value=None), mock.patch.object(nodes, "audit"), \
             mock.patch.object(nodes, "job_add", side_effect=lambda *a: {"ok": True, "job": "j1", "spec": a[3]}) as add:
            self.assertIn("not a pool", nodes.node_storage_snapshot("user:t", "n1", {"snapshot": "take", "pool": "nope"})["error"])
            self.assertIn("kind", nodes.node_storage_snapshot("user:t", "n1", {"snapshot": "take", "pool": "tank", "kind": "yearly"})["error"])
            self.assertIn("typed again", nodes.node_storage_snapshot("user:t", "n1", {"snapshot": "rollback", "pool": "tank", "name": "bb-daily-20261028-0400"})["error"])
            self.assertIn("named bb-KIND", nodes.node_storage_snapshot("user:t", "n1", {"snapshot": "destroy", "pool": "tank", "name": "x"})["error"])
            self.assertEqual(add.call_count, 0)
            r = nodes.node_storage_snapshot("user:t", "n1", {"snapshot": "take", "pool": "tank", "kind": "daily", "keep": 7})
            self.assertTrue(r.get("ok"), r)
            self.assertEqual(add.call_args[0][3]["config"], {"snapshot": "take", "pool": "tank", "kind": "daily", "keep": 7})
            r = nodes.node_storage_snapshot("user:t", "n1", {"snapshot": "rollback", "pool": "tank", "dataset": "tank/data", "name": "bb-daily-20261028-0400", "confirm": "bb-daily-20261028-0400"})
            self.assertEqual(add.call_args[0][3]["config"], {"snapshot": "rollback", "pool": "tank", "name": "bb-daily-20261028-0400", "dataset": "tank/data", "confirm": "bb-daily-20261028-0400"})


if __name__ == "__main__":
    unittest.main()
