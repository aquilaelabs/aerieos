"""The array: the agent renders snapraid.conf and the fstab
lines from its record, reads the array into the census, and holds the
storage-array job to its shapes (a parity disk at least as large as the
largest data disk, no held disk without wipe, never the system disk) before
mkfs, mergerfs or SnapRAID run; the controller keeps the census's array
to its shape and queues the job for the own machine alone."""
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import agentpkg  # noqa: E402

DISKS = [{"name": "sda", "model": "WDC", "serial": "A", "size_mb": 3815447, "system": False, "holds": "nothing", "parts": []},
         {"name": "sdb", "model": "WDC", "serial": "B", "size_mb": 1907729, "system": False, "holds": "nothing", "parts": []},
         {"name": "sdc", "model": "WDC", "serial": "C", "size_mb": 3815447, "system": False, "holds": "nothing", "parts": []},
         {"name": "sdd", "model": "WDC", "serial": "D", "size_mb": 7630885, "system": False, "holds": "", "parts": [{"name": "sdd1", "holds": "ext4, not mounted"}]},
         {"name": "nvme0n1", "model": "SSD", "serial": "S", "size_mb": 488386, "system": True, "holds": "", "parts": [{"name": "nvme0n1p2", "holds": "squashfs at /"}]}]
REC = {"policy": "epmfs", "data": [{"slot": 1, "id": "ata-WDC_A", "uuid": "1111", "fs": "xfs"}, {"slot": 2, "id": "ata-WDC_B", "uuid": "2222", "fs": "xfs"}],
       "parity": [{"slot": 1, "id": "ata-WDC_C", "uuid": "3333", "fs": "xfs"}]}


class Job:
    def __init__(self):
        self.log = []

    def say(self, s):
        self.log.append(s)

    def text(self):
        return "".join(self.log)


class TheAgent(unittest.TestCase):
    def setUp(self):
        self.agent = agentpkg.load("aerieos_agent_array")
        self.am = sys.modules[self.agent.Agent.__module__.rsplit(".", 1)[0] + ".array"]
        self.d = tempfile.mkdtemp()
        self.env = {"AERIE_ARRAY_RECORD": os.path.join(self.d, "array.json"), "AERIE_ARRAY_STATE": os.path.join(self.d, "state.json"),
                    "AERIE_ARRAY_FSTAB": os.path.join(self.d, "fstab"), "AERIE_SNAPRAID_CONF": os.path.join(self.d, "snapraid.conf")}
        open(self.env["AERIE_ARRAY_FSTAB"], "w").write("UUID=root / ext4 defaults 0 1\n")
        am = self.am
        ran = self.ran = []

        self.fail_mkfs = ""
        self.down = set()

        class A(am.ArrayMixin):
            def _sh(inner, job, argv, timeout=0, **kw):
                ran.append(argv)
                return 1 if self.fail_mkfs and argv[0].startswith("mkfs") and argv[-1] == self.fail_mkfs else 0

            def hello_again(self, why):
                self.said = why
        self.A = A

    def test_lines_an_earlier_name_marked_are_written_again_under_todays(self):
        with mock.patch.dict(os.environ, self.env):
            with open(self.env["AERIE_ARRAY_FSTAB"], "w") as f:
                f.write("UUID=root / ext4 defaults 0 1\n" + "".join(f"UUID=old /mnt/disks/d9 xfs defaults 0 0 {m}\n" for m in self.am.MARKS[1:]))
            self.am.write_fstab(REC)
            text = open(self.env["AERIE_ARRAY_FSTAB"]).read()
        self.assertNotIn("UUID=old", text, "a line an earlier release marked is ours, and goes")
        self.assertTrue(text.startswith("UUID=root / ext4 defaults 0 1\n"))
        self.assertIn(self.am.MARK, text)

    def test_the_files_are_rendered_from_the_record(self):
        conf = self.am.render_snapraid(REC)
        self.assertIn("parity /mnt/parity/p1/snapraid.parity\n", conf)
        # On a stick the system's content file is left out (the operator, 8
        # Nov: gigabytes, rewritten whole at every autosave, on the stick's
        # own partition); the data disks' copies are the record.
        cmd = os.path.join(self.d, "cmdline")
        with open(cmd, "w") as f:
            f.write("BOOT_IMAGE=/vmlinuz aerieslot=a aerietoram=1\n")
        with mock.patch.dict(os.environ, {"AERIE_CMDLINE": cmd}):
            stick = self.am.render_snapraid(REC)
        self.assertNotIn(f"content {self.am.CONTENT}", stick)
        self.assertIn("content /mnt/disks/d1/.aerie-snapraid/.snapraid.content\n", stick)
        self.assertNotIn("2-parity", conf)
        self.assertIn(f"content {self.am.CONTENT}\n", conf)
        self.assertIn("content /mnt/disks/d1/.aerie-snapraid/.snapraid.content\n", conf)
        self.assertIn("data d2 /mnt/disks/d2/\n", conf)
        two = self.am.render_snapraid({**REC, "parity": REC["parity"] + [{"slot": 2, "id": "x", "uuid": "4", "fs": "xfs"}]})
        self.assertIn("2-parity /mnt/parity/p2/snapraid.2-parity\n", two)
        fstab = self.am.render_fstab(REC)
        self.assertIn("UUID=1111 /mnt/disks/d1 xfs defaults,nofail,noatime,nosuid,nodev 0 0 " + self.am.MARK + "\n", fstab)
        self.assertIn("UUID=3333 /mnt/parity/p1 xfs defaults,nofail,noatime,nosuid,nodev 0 0 " + self.am.MARK + "\n", fstab)
        merged = [ln for ln in fstab.splitlines() if "fuse.mergerfs" in ln][0]
        self.assertTrue(merged.startswith("/mnt/disks/d* /mnt/array fuse.mergerfs "))
        self.assertIn("category.create=epmfs", merged)
        self.assertIn("minfreespace=20G", merged)
        self.assertIn("x-systemd.requires-mounts-for=/mnt/disks/d2", merged)
        with mock.patch.dict(os.environ, self.env):
            self.am.write_fstab(REC)
            self.am.write_fstab(REC)
            text = open(self.env["AERIE_ARRAY_FSTAB"]).read()
        self.assertEqual(text.count(self.am.MARK), 4, "written whole each time, the rest of fstab kept")
        self.assertTrue(text.startswith("UUID=root / ext4 defaults 0 1\n"))

    def test_the_census_reads_the_record_the_mounts_and_the_state(self):
        with mock.patch.dict(os.environ, self.env):
            self.assertEqual(self.am.array_now(), {}, "no record, no array")
            self.am.write_record(REC)
            self.am._state_set(last_sync=1761624000, status="Everything OK", running="")
            with mock.patch.object(self.am.os.path, "ismount", side_effect=lambda p: p in ("/mnt/disks/d1", "/mnt/array")), \
                 mock.patch.object(self.am, "_df", return_value=(1000, 400)):
                got = self.am.array_now()
        self.assertEqual((got["policy"], got["mounted"], got["last_sync"], got["status"]), ("epmfs", True, 1761624000, "Everything OK"))
        self.assertEqual([(x["slot"], x["mounted"], x["size_mb"], x["used_mb"]) for x in got["data"]], [(1, True, 1000, 400), (2, False, 0, 0)])
        self.assertEqual(got["parity"][0]["id"], "ata-WDC_C")

    def run_job(self, cfg, rec=None):
        job = Job()
        with mock.patch.dict(os.environ, self.env):
            if rec is not None:
                self.am.write_record(rec)
            elif os.path.exists(self.env["AERIE_ARRAY_RECORD"]):
                os.unlink(self.env["AERIE_ARRAY_RECORD"])
            with mock.patch.object(self.am, "disks_now", return_value=DISKS), mock.patch.object(self.am.shutil, "which", side_effect=lambda t: f"/usr/bin/{t}"), \
                 mock.patch.object(self.am.os, "geteuid", return_value=0), mock.patch.object(self.am, "by_id", side_effect=lambda n: f"ata-{n}"), \
                 mock.patch.object(self.am, "_out", return_value="uuid-x\n"), mock.patch.object(self.am.os.path, "ismount", return_value=False), \
                 mock.patch.object(self.am, "_mounted", side_effect=lambda p: p not in self.down), \
                 mock.patch.object(self.am.os, "makedirs"), mock.patch.object(self.am, "_df", return_value=(3815447, 10)):
                state, code = self.A()._apply_storage_array(job, cfg)
            return state, code, job.text(), self.am.read_record()

    def test_an_array_is_made_of_wiped_disks_and_synced_once(self):
        state, code, text, rec = self.run_job({"array": "create", "data": ["sda", "sdb"], "parity": ["sdc"], "fs": "xfs", "policy": "mfs"})
        self.assertEqual((state, code), ("succeeded", 0), text)
        argv = [a for a in self.ran if a[0] == "mkfs.xfs"]
        self.assertEqual([a[-1] for a in argv], ["/dev/sda", "/dev/sdb", "/dev/sdc"])
        self.assertEqual(argv[0][1:3], ["-L", "bb-d1"])
        self.assertEqual(argv[2][1:3], ["-L", "bb-p1"])
        self.assertNotIn("-f", argv[0], "mkfs keeps its own refusal where the job did not say to wipe")
        self.assertNotIn(["wipefs", "-a", "/dev/sda"], self.ran, "nothing to wipe without the word")
        self.assertEqual([a for a in self.ran if a[0] == "mount"], [["mount", "/mnt/disks/d1"], ["mount", "/mnt/disks/d2"], ["mount", "/mnt/parity/p1"], ["mount", "/mnt/array"]])
        self.assertEqual(self.ran[-1], ["/usr/bin/snapraid", "sync"])
        self.assertEqual([(d["slot"], d["id"], d["uuid"]) for d in rec["data"]], [(1, "ata-sda", "uuid-x"), (2, "ata-sdb", "uuid-x")])
        self.assertEqual(rec["policy"], "mfs")
        self.assertIn("data d2 /mnt/disks/d2/", open(self.env["AERIE_SNAPRAID_CONF"]).read())
        self.assertIn("fuse.mergerfs", open(self.env["AERIE_ARRAY_FSTAB"]).read())

    def test_a_create_that_stops_partway_says_which_disks_it_wrote(self):
        # No record holds them, so the job names them.
        self.fail_mkfs = "/dev/sdc"
        state, code, text, rec = self.run_job({"array": "create", "data": ["sda", "sdb"], "parity": ["sdc"], "fs": "xfs", "policy": "mfs"})
        self.assertEqual(state, "failed", text)
        self.assertIn("sdc did not take xfs", text)
        self.assertIn("sda, sdb were formatted already and are in no array", text)

    def test_what_is_refused_runs_nothing(self):
        for cfg, rec, why in (({"array": "create", "data": ["sda"], "parity": ["sdb"]}, None, "at least as large"),
                              ({"array": "create", "data": ["sdd"], "parity": ["sda"]}, None, "holds ext4"),
                              ({"array": "create", "data": ["nvme0n1"], "parity": ["sda"]}, None, "system disk"),
                              ({"array": "create", "data": ["sda"], "parity": ["sda"]}, None, "each once"),
                              ({"array": "create", "data": ["sdb"], "parity": ["sda"], "policy": "random"}, None, "a policy one of"),
                              ({"array": "create", "data": ["sdb"], "parity": ["sda"]}, REC, "here already"),
                              ({"array": "sync"}, None, "no array here"),
                              ({"array": "destroy"}, REC, "the word array again"),
                              ({"array": "replace", "which": "d9", "new": "sda"}, REC, "has no d9"),
                              ({"array": "shrink"}, REC, "not an array action")):
            self.ran.clear()
            state, code, text, _ = self.run_job(cfg, rec)
            self.assertEqual(state, "failed", cfg)
            self.assertIn(why, text)
            self.assertEqual(self.ran, [], cfg)

    def test_snapraid_never_runs_with_a_disk_of_the_array_unmounted(self):
        # A sync over an empty mount point writes the parity into the
        # stick's memory; a scrub or fix reads a missing disk as emptied.
        self.down = {"/mnt/parity/p1"}
        for cfg in ({"array": "sync"}, {"array": "scrub"}, {"array": "check"}, {"array": "verify", "correct": True}):
            self.ran.clear()
            state, code, text, _ = self.run_job(cfg, REC)
            self.assertEqual(state, "failed", cfg)
            self.assertIn("/mnt/parity/p1 is not mounted", text)
            self.assertFalse([a for a in self.ran if "snapraid" in a[0]], cfg)

    def test_a_disk_replaced_is_rebuilt_and_a_sync_is_one_at_a_time(self):
        state, code, text, rec = self.run_job({"array": "replace", "which": "d2", "new": "sdb", "wipe": True}, REC)
        self.assertEqual(state, "succeeded", text)
        self.assertIn(["wipefs", "-a", "/dev/sdb"], self.ran)
        self.assertEqual(self.ran[-2:], [["/usr/bin/snapraid", "fix", "-d", "d2"], ["/usr/bin/snapraid", "sync"]])
        self.assertEqual(rec["data"][1]["id"], "ata-sdb")
        self.ran.clear()
        state, code, text, rec = self.run_job({"array": "replace", "which": "p1", "new": "sda"}, REC)
        self.assertEqual(self.ran[-1], ["/usr/bin/snapraid", "sync", "-F"])
        with mock.patch.dict(os.environ, self.env):
            self.am._state_set(running="sync")
        state, code, text, _ = self.run_job({"array": "scrub"}, REC)
        self.assertEqual(state, "failed")
        self.assertIn("one at a time", text)
        with mock.patch.dict(os.environ, self.env):
            self.am._state_set(running="")

    def test_a_sync_runs_in_the_background_and_one_left_by_a_restart_is_cleared(self):
        # A sync held the machine's one job slot for
        # hours; the job ends at once, the sync's progress is the array's.
        bg = []

        def watched(argv, say, progress, timeout=0):
            bg.append(argv)
            progress(12, 250)
            return 1, "Error: disk d2 went away"
        # The thread writes the state as the agent's process would: the env
        # of the test held around it to its end.
        with mock.patch.dict(os.environ, self.env), mock.patch.object(self.am, "run_watched", watched):
            state, code, text, _ = self.run_job({"array": "sync"}, REC)
            # Waited for to its end, however long a loaded machine takes: a
            # thread that outlived five seconds wrote its last state after
            # the test's environment was gone, and the state read as running.
            thread = self.am._BG["thread"]
            thread.join(120)
            self.assertFalse(thread.is_alive(), "the sync's thread ended")
        self.assertEqual((state, bg), ("succeeded", [["/usr/bin/snapraid", "sync"]]), text)
        self.assertIn("in the background", text)
        with mock.patch.dict(os.environ, self.env):
            st = self.am._state()
            self.assertEqual(st.get("running"), "")
            self.assertIn("the sync failed (1): Error: disk d2 went away", st.get("status", ""))
            # A run the state says is going, with no thread behind it: the agent restarted mid-sync.
            self.am._state_set(running="sync", progress="40%", bg=True)
            self.am._BG["thread"] = None
            with mock.patch.object(self.am, "_mounted", return_value=True), mock.patch.object(self.am, "_df", return_value=(100, 10)):
                now = self.am.array_now()
            self.assertEqual(now.get("running"), "")
            self.assertIn("stopped with the agent; Sync now resumes it", now.get("status", ""))
        content = os.path.join(self.d, "snapraid.content")
        open(content, "w").close()
        with mock.patch.dict(os.environ, {"AERIE_SNAPRAID_CONTENT": content}):
            state, code, text, _ = self.run_job({"array": "destroy", "confirm": "array"}, REC)
        self.assertEqual(state, "succeeded", text)
        self.assertFalse(os.path.exists(content), "B704: the next array's sync would read it as this one's")
        self.assertFalse(os.path.exists(self.env["AERIE_ARRAY_RECORD"]))
        self.assertFalse(any(m in open(self.env["AERIE_ARRAY_FSTAB"]).read() for m in self.am.MARKS))


    def test_a_parity_check_reads_everything_and_corrects_only_when_asked(self):
        # A whole scrub, its findings read off SnapRAID's own
        # log (summary:error_*, and each file whose hash failed), the count
        # said, and the fix only with Correct: -e for the blocks SnapRAID
        # marked, and the files it named by name (as walked on the stick:
        # a silent change to a file is a file error -e fix does not touch).
        logs = {"scrub": "error:1:d1:TV Shows/a.bin: Data error at position 1, diff bits 62/128\n"
                         "summary:error_file:1\nsummary:error_io:0\nsummary:error_data:2\nsummary:exit:error\n",
                "-e": "summary:error_recovered:2\nsummary:error_unrecoverable:0\n",
                "-f": "fixed:1:d1:TV Shows/a.bin: Fixed\nsummary:error_recovered:0\nsummary:error_unrecoverable:1\n"}
        calls = []

        def watched(argv, say, progress, timeout=0, job=None):
            calls.append(argv[1:])
            log = argv[argv.index("-l") + 1]
            kind = "scrub" if "scrub" in argv else "-e" if "-e" in argv else "-f"
            with open(log, "w") as f:
                f.write(logs[kind])
            progress(55, 120)
            return (0, "")
        with mock.patch.object(self.am, "run_watched", side_effect=watched):
            state, code, text, _ = self.run_job({"array": "verify"}, REC)
            self.assertEqual(state, "succeeded", text)
            self.assertEqual([c[0] for c in calls], ["scrub"])
            self.assertIn("3 blocks differ from the parity; Correct what differs was not ticked, so nothing was written", text)
            with mock.patch.dict(os.environ, self.env):
                st = self.am._state()
            self.assertEqual((st["verify"]["found"], st["verify"]["fixed"], st["running"], st["progress"]), (3, 0, "", ""))
            calls.clear()
            state, code, text, _ = self.run_job({"array": "verify", "correct": True}, REC)
            self.assertEqual([[x for x in c if not x.startswith("/tmp")] for c in calls][1:],
                             [["-l", "-e", "fix"], ["-l", "fix", "-f", "/TV Shows/a.bin"]])
            self.assertIn("3 blocks differ from the parity: correcting them", text)
            with mock.patch.dict(os.environ, self.env):
                v = self.am.array_now()["verify"]
            self.assertEqual((v["found"], v["fixed"], v["unfixed"], v["corrected"], v["ok"]), (3, 2, 1, True, True))
        self.assertEqual(self.am.counts("  0 data errors\n  12 io errors"), {"data": 0, "io": 12})

    def test_a_run_whose_runner_is_gone_holds_nothing_back(self):
        # A power cut or a killed agent during a run a job waited on left
        # the array saying it ran, and every later run refused for good.
        for what in ("verify", "mover", "fix", "sync"):
            with mock.patch.dict(os.environ, self.env):
                self.am.write_record(REC)
                self.am._state_set(running=what, progress="40%")
                self.assertEqual(self.am._live().get("running"), what, "this process's own run is going")
                with mock.patch.object(self.am, "_OWNER", "another process"):
                    with mock.patch.object(self.am, "_mounted", return_value=True), mock.patch.object(self.am, "_df", return_value=(100, 10)):
                        now = self.am.array_now()
                    self.assertEqual((now["running"], now["progress"]), ("", ""), what)
                    self.assertIn(f"the {what} stopped with the agent", now["status"])
        with mock.patch.dict(os.environ, self.env):
            self.am._state_set(running="verify")
        with mock.patch.object(self.am, "_OWNER", "another process"), mock.patch.object(self.am, "run_watched", return_value=(0, "")):
            state, code, text, _ = self.run_job({"array": "verify"}, REC)
        self.assertEqual(state, "succeeded", text)
        # A run another process has going is its own: a command beside the
        # agent reads the array and takes nothing out of it.
        import subprocess
        other = subprocess.Popen(["sleep", "30"])
        try:
            theirs = f"{other.pid}.{self.am._started(other.pid)}.1"
            with mock.patch.dict(os.environ, self.env):
                with mock.patch.object(self.am, "_OWNER", theirs):
                    self.am._state_set(running="sync", bg=True)
                self.assertEqual(self.am._live().get("running"), "sync")
                other.kill()
                other.wait()
                self.assertEqual(self.am._live().get("running"), "")
        finally:
            other.kill()

    def test_nothing_is_added_or_replaced_under_a_run(self):
        for cfg in ({"array": "add", "disk": "sdb"}, {"array": "replace", "which": "d2", "new": "sdb", "wipe": True}):
            with mock.patch.dict(os.environ, self.env):
                self.am._state_set(running="scrub")
            self.ran.clear()
            state, code, text, _ = self.run_job(cfg, REC)
            self.assertEqual((state, code, self.ran), ("failed", 75, []), text)
            self.assertIn("one at a time", text)

    def test_a_rebuild_that_stopped_is_kept_and_goes_on_before_any_sync(self):
        # The new disk is in the record before its files are back: a sync
        # then would drop from the parity every file not rebuilt yet.
        class A(self.A):
            def _sh(inner, job, argv, timeout=0, **kw):
                self.ran.append(argv)
                return 130 if argv[1:2] == ["fix"] else 0
        whole, self.A = self.A, A
        state, code, text, rec = self.run_job({"array": "replace", "which": "d2", "new": "sdb", "wipe": True}, REC)
        self.assertEqual((state, rec.get("rebuilding")), ("failed", "d2"), text)
        self.assertFalse([a for a in self.ran if a[1:2] == ["sync"]])
        with mock.patch.dict(os.environ, self.env):
            self.assertIn("d2 is not rebuilt from parity yet", self.am._state().get("status", ""))
        self.ran.clear()
        state, code, text, rec2 = self.run_job({"array": "add", "disk": "sda"}, rec)
        self.assertEqual((state, code, self.ran), ("failed", 75, []), text)
        with mock.patch.dict(os.environ, self.env):
            self.assertIn("not rebuilt", self.A().background_run("sync", ["/usr/bin/snapraid", "sync"], rec=rec))
        # Sync now goes on with the rebuild, and the record says it is whole
        # only once that ended well.
        bg, ends = [], [1, 0]

        def watched(argv, say, progress, timeout=0, job=None):
            bg.append(argv)
            return ends.pop(0), "said"
        for left in ("d2", None):
            with mock.patch.dict(os.environ, self.env), mock.patch.object(self.am, "run_watched", watched):
                state, code, text, _ = self.run_job({"array": "sync"}, rec)
                self.am._BG["thread"].join(5)
                self.assertEqual((state, self.am.read_record().get("rebuilding")), ("succeeded", left), text)
        self.assertEqual(bg, [["/usr/bin/snapraid", "fix", "-d", "d2"]] * 2)
        # A rebuild that ends well in the job leaves nothing said.
        self.A = whole
        state, code, text, rec = self.run_job({"array": "replace", "which": "d2", "new": "sdb", "wipe": True}, REC)
        self.assertEqual((state, "rebuilding" in rec), ("succeeded", False), text)

    def test_a_canceled_job_ends_the_run_it_watches(self):
        class Canceled(Job):
            canceled = False
            proc = None
        job, said = Canceled(), []

        def progress(pct, rate):
            # The run is the job's process while it runs, in a group of its own.
            self.assertEqual(os.getpgid(job.proc.pid), job.proc.pid)
            job.canceled = True
            os.killpg(job.proc.pid, 15)
        rc, _text = self.am.run_watched(["sh", "-c", "printf '10%%, 100 MB\\r'; sleep 30"], said.append, progress, job=job)
        self.assertEqual((rc, job.proc), (-15, None))
        with mock.patch.object(self.am, "run_watched", return_value=(-15, "")):
            job.log = []
            with mock.patch.dict(os.environ, self.env):
                self.am.write_record(REC)
                with mock.patch.object(self.am.shutil, "which", side_effect=lambda t: f"/usr/bin/{t}"), mock.patch.object(self.am.os, "geteuid", return_value=0), \
                        mock.patch.object(self.am, "disks_now", return_value=DISKS), mock.patch.object(self.am, "_mounted", return_value=True), \
                        mock.patch.object(self.am.os, "makedirs"):
                    got = self.A()._apply_storage_array(job, {"array": "verify", "correct": True})
                st = self.am._state()
        self.assertEqual((got, st.get("running"), "verify" in st), (("failed", 130), "", False), job.text())

    def test_progress_is_read_off_snapraids_redrawn_line(self):
        seen, said = [], []
        sh = "printf 'Scrubbing...\\n10%%, 100 MB, 50 MB/s, CPU 1%%, 0:10 ETA\\r60%%, 600 MB, 80 MB/s\\r\\n  0 data errors\\n'"
        rc, text = self.am.run_watched(["sh", "-c", sh], said.append, lambda p, r: seen.append((p, r)))
        self.assertEqual((rc, seen), (0, [(10, 50), (60, 80)]))
        self.assertIn("0 data errors", text)
        self.assertNotIn("ETA", "".join(said))


class Takeover(unittest.TestCase):
    """An adopted array taken over as SnapRAID's. The
    data disks are made writable where they are and never formatted; the
    old parity disk's first partition is the one thing given a filesystem;
    SnapRAID's content files are the only new thing on a data disk; Release
    waits until the array is destroyed."""
    def setUp(self):
        self.agent = agentpkg.load("aerieos_agent_takeover")
        self.am = sys.modules[self.agent.Agent.__module__.rsplit(".", 1)[0] + ".array"]
        self.ad = sys.modules[self.agent.Agent.__module__.rsplit(".", 1)[0] + ".adopt"]
        self.d = tempfile.mkdtemp()
        self.env = {"AERIE_ARRAY_RECORD": os.path.join(self.d, "array.json"), "AERIE_ARRAY_STATE": os.path.join(self.d, "state.json"),
                    "AERIE_ARRAY_FSTAB": os.path.join(self.d, "fstab"), "AERIE_SNAPRAID_CONF": os.path.join(self.d, "snapraid.conf"),
                    "AERIE_ADOPT_RECORD": os.path.join(self.d, "adopted.json"), "AERIE_ADOPT_FSTAB": os.path.join(self.d, "fstab")}
        with open(self.env["AERIE_ARRAY_FSTAB"], "w") as f:
            f.write("UUID=root / ext4 defaults 0 1\n")
        self.plan = {"mounts": [{"what": "UUID=aaaa", "where": "/mnt/disk1", "fs": "xfs", "ro": True, "dev": "sdb1"},
                                {"what": "UUID=bbbb", "where": "/mnt/disk2", "fs": "btrfs", "ro": True, "dev": "sdc1"},
                                {"what": "UUID=cccc", "where": "/mnt/cache", "fs": "btrfs", "ro": False, "dev": "nvme0n1p1"}],
                     "zfs": [], "parity": [{"slot": "parity", "dev": "sdd", "id": "ST8000_PAR123"}],
                     "merged": {"/mnt/user": ["/mnt/cache=RW", "/mnt/disk1=RO", "/mnt/disk2=RO"], "/mnt/user0": ["/mnt/disk1=RO", "/mnt/disk2=RO"]}}
        self.disks = [{"name": "sdb", "size_mb": 4000000, "parts": [{"name": "sdb1", "holds": "xfs at /mnt/disk1"}], "mounted": True},
                      {"name": "sdc", "size_mb": 4000000, "parts": [{"name": "sdc1", "holds": "btrfs at /mnt/disk2"}], "mounted": True},
                      {"name": "sdd", "size_mb": 8000000, "serial": "PAR123", "by_id": "/dev/disk/by-id/ata-ST8000_PAR123", "parts": [{"name": "sdd1", "holds": "nothing"}]},
                      {"name": "nvme0n1", "size_mb": 1000000, "system": True, "parts": [{"name": "nvme0n1p2", "holds": "squashfs at /"}]}]
        ran = self.ran = []
        self.down = set()

        class A(self.am.ArrayMixin, self.ad.AdoptMixin):
            def _sh(inner, job, argv, timeout=0, **kw):
                ran.append(argv)
                return 0

            def hello_again(self, why):
                self.said = why
        self.A = A

    def adopt(self, **kw):
        with mock.patch.dict(os.environ, self.env):
            self.ad.write_record({"plan": self.plan, "writable": False, **kw})

    def take(self, cfg, out=None):
        job = Job()
        self.bg = getattr(self, "bg", [])

        def watched(argv, say, progress, timeout=0):
            self.bg.append(argv)
            progress(40, 300)
            return 0, "done"
        with mock.patch.dict(os.environ, self.env), mock.patch.object(self.am, "disks_now", return_value=self.disks), \
             mock.patch.object(self.am.shutil, "which", side_effect=lambda t: f"/usr/bin/{t}"), mock.patch.object(self.am.os, "geteuid", return_value=0), \
             mock.patch.object(self.am, "_df", return_value=(3815447, 10)), mock.patch.object(self.am, "_out", side_effect=out or (lambda argv: "pppp\n")), \
             mock.patch.object(self.am.os.path, "ismount", return_value=False), mock.patch.object(self.am.os, "makedirs"), \
             mock.patch.object(self.am, "_mounted", side_effect=lambda p: p not in self.down), mock.patch.object(self.am, "run_watched", watched):
            state, code = self.A()._apply_storage_array(job, cfg)
            t = self.am._BG.get("thread")
            if t:
                t.join(5)
            return state, code, job.text(), self.am.read_record(), self.ad.read_record()

    def test_a_dry_run_says_it_all_and_changes_nothing(self):
        self.adopt()
        state, code, text, rec, arec = self.take({"array": "takeover", "dry": True})
        self.assertEqual(state, "succeeded", text)
        self.assertEqual(self.ran, [])
        self.assertIn("sdd1 on sdd given an xfs filesystem for SnapRAID's parity file", text)
        self.assertIn("unprotected until it ends", text)
        self.assertEqual((rec, arec.get("writable")), ({}, False))

    def test_only_the_parity_partition_is_formatted_and_the_data_disks_stay_where_they_are(self):
        self.adopt()
        state, code, text, rec, arec = self.take({"array": "takeover", "confirm": "parity", "moves": [{"share": "TV Shows", "land": "cache", "from": "cache", "to": "array"},
                                                                                {"share": "x;y", "land": "cache"}, {"share": "isos", "land": "gone"}]})
        self.assertEqual(state, "succeeded", text)
        made = [a for a in self.ran if a[0].startswith(("mkfs", "wipefs", "sgdisk", "parted", "fdisk", "sfdisk"))]
        self.assertEqual(made, [["mkfs.xfs", "-L", "aerie-p1", "/dev/sdd1"]], "the parity partition alone, never a data disk, never a partition table")
        self.assertIn(["mount", "-T", self.env["AERIE_ADOPT_FSTAB"], "/mnt/disk1"], self.ran)
        # The first sync is the background's: the job
        # ends once the parity disk is mounted, the sync's progress is the
        # array's state, and its end stamps last_sync.
        self.assertEqual(self.ran[-1], ["mount", "/mnt/parity/p1"])
        self.assertEqual(self.bg, [["/usr/bin/snapraid", "sync"]])
        self.assertIn("in the background", text)
        with mock.patch.dict(os.environ, self.env):
            st = self.am._state()
        self.assertEqual((st.get("running"), st.get("bg")), ("", False))
        self.assertGreater(st.get("last_sync", 0), 0)
        self.assertTrue(rec["adopted"])
        self.assertEqual([(d["slot"], d["where"]) for d in rec["data"]], [(1, "/mnt/disk1"), (2, "/mnt/disk2")])
        self.assertEqual(rec["moves"], [{"share": "TV Shows", "land": "cache", "from": "cache", "to": "array"}], "a pool not in front of the disks is left out")
        self.assertIn("TV Shows: new files land on cache; the mover takes them from cache to the array", text)
        # Each share lands where its folder is from now on, at every boot.
        with open(self.env["AERIE_ADOPT_FSTAB"]) as f:
            user = next(ln for ln in f if " /mnt/user fuse.mergerfs" in ln)
        self.assertIn("category.create=epff", user)
        self.assertTrue(arec["taken"] and arec["writable"])
        self.assertFalse([m for m in arec["plan"]["mounts"] if m["ro"]])
        self.assertEqual(arec["plan"]["merged"]["/mnt/user"], ["/mnt/cache=RW", "/mnt/disk1=RW", "/mnt/disk2=RW"])
        conf = self.am.render_snapraid(rec)
        on_data = [ln for ln in conf.splitlines() if "/mnt/disk" in ln and not ln.startswith("data ")]
        self.assertEqual(on_data, ["content /mnt/disk1/.aerie-snapraid/.snapraid.content", "content /mnt/disk2/.aerie-snapraid/.snapraid.content"],
                         "SnapRAID's content files are the only new thing on a data disk")
        self.assertIn("parity /mnt/parity/p1/snapraid.parity", conf)
        lines = [ln for ln in self.am.render_fstab(rec).splitlines()]
        self.assertEqual(len(lines), 1, "the data disks and /mnt/user stay the adoption's lines")
        self.assertIn("/mnt/parity/p1 xfs", lines[0])
        with mock.patch.dict(os.environ, self.env):
            self.assertEqual(self.am.array_now()["mount"], "/mnt/user")
        # Release waits; add and replace are refused.
        job = Job()
        with mock.patch.dict(os.environ, self.env), mock.patch.object(self.ad.shutil, "which", return_value="/usr/bin/x"), \
             mock.patch.object(self.ad.os, "geteuid", return_value=0):
            st, _c = self.A()._apply_storage_adopt(job, {"adopt": "release"})
        self.assertEqual(st, "failed")
        self.assertIn("destroy the array", job.text())
        st, _c, text, _r, _a = self.take({"array": "replace", "which": "d1", "new": "sdd"})
        self.assertIn("not done on it yet", text)

    def test_a_parity_disk_too_small_for_what_the_fullest_data_disk_holds_is_refused(self):
        # A parity disk the size of a full data disk: the filesystem's own
        # overhead and each file's last block do not fit, and the first
        # sync would end out of parity with the old parity gone.
        self.adopt()
        self.disks[2]["size_mb"] = 3815447
        self.disks[2]["parts"] = [{"name": "sdd1", "holds": "nothing", "size_mb": 3815446}]
        with mock.patch.object(self.am, "parity_need_mb", return_value=3800000):
            state, code, text, rec, _a = self.take({"array": "takeover", "confirm": "parity"})
        self.assertEqual((state, code, rec), ("failed", 64, {}), text)
        self.assertIn("needs about", text)
        self.assertEqual([a for a in self.ran if a[0].startswith(("mkfs", "umount", "mount"))], [])
        with mock.patch.object(self.am, "parity_need_mb", return_value=3700000):
            state, code, text, rec, _a = self.take({"array": "takeover", "confirm": "parity", "dry": True})
        self.assertEqual(state, "succeeded", text)
        # What a disk needs: what its files hold and half a block a file.
        full = mock.Mock(f_files=1000000, f_ffree=600000)
        with mock.patch.object(self.am, "_df", return_value=(4000, 3000)), mock.patch.object(self.am.os, "statvfs", return_value=full):
            self.assertEqual(self.am.parity_need_mb("/mnt/disk1"), 3000 + 400000 * 128 // 1024)
        self.assertIn("blocksize 256\n", self.am.render_snapraid(REC))

    def test_a_parity_disk_with_no_partition_or_holding_a_filesystem_is_refused(self):
        self.adopt()
        self.disks[2]["parts"] = []
        state, code, text, rec, _a = self.take({"array": "takeover", "confirm": "parity"})
        self.assertIn("never rewritten", text)
        self.disks[2]["parts"] = [{"name": "sdd1", "holds": "ext4, not mounted"}]
        state, code, text, rec, _a = self.take({"array": "takeover", "confirm": "parity"})
        self.assertIn("holds ext4", text)
        self.assertEqual((rec, [a for a in self.ran if a[0].startswith("mkfs")]), ({}, []))

    def test_the_parity_disk_is_found_by_its_serial_never_by_its_old_name(self):
        # The adoption saw the parity as sdd; after a reboot sdd is a
        # spare holding nothing blkid knows, and the parity is sde.
        self.adopt()
        self.disks[2] = {"name": "sdd", "size_mb": 8000000, "serial": "SPARE9", "by_id": "/dev/disk/by-id/ata-ST8000_SPARE9",
                         "parts": [{"name": "sdd1", "holds": "nothing"}]}
        self.disks.append({"name": "sde", "size_mb": 8000000, "serial": "PAR123", "by_id": "/dev/disk/by-id/ata-ST8000_PAR123",
                           "parts": [{"name": "sde1", "holds": "nothing"}]})
        state, code, text, rec, arec = self.take({"array": "takeover", "confirm": "parity"})
        self.assertEqual(state, "succeeded", text)
        self.assertEqual([a for a in self.ran if a[0].startswith("mkfs")], [["mkfs.xfs", "-L", "aerie-p1", "/dev/sde1"]])
        self.disks.pop()
        self.ran.clear()
        self.adopt()
        with mock.patch.dict(os.environ, self.env):
            os.unlink(self.env["AERIE_ARRAY_RECORD"])
        state, code, text, rec, arec = self.take({"array": "takeover", "confirm": "parity"})
        self.assertEqual(state, "failed", text)
        self.assertIn("parity disk is not on this machine", text)
        self.assertEqual(self.ran, [], "the spare under the old name is never touched")

    def test_a_takeover_refuses_before_it_writes_anything(self):
        for plan, cfg, down, why in (
                (None, {"array": "takeover"}, set(), "the word parity"),
                (None, {"array": "takeover", "confirm": "parity"}, {"/mnt/disk2"}, "/mnt/disk2 is not mounted"),
                ({"parity": [{"slot": "parity", "dev": "sdd"}]}, {"array": "takeover", "confirm": "parity"}, set(), "by its name alone")):
            self.ran.clear()
            self.down = down
            if plan:
                self.plan = {**self.plan, **plan}
            self.adopt()
            state, code, text, rec, arec = self.take(cfg)
            self.assertEqual(state, "failed", cfg)
            self.assertIn(why, text)
            self.assertEqual(self.ran, [], why)
            self.assertFalse(arec.get("writable"), why)

    def test_a_takeover_that_stopped_after_the_parity_took_xfs_is_taken_up_again(self):
        self.adopt()
        self.disks[2]["parts"] = [{"name": "sdd1", "holds": "xfs"}]
        state, code, text, rec, arec = self.take({"array": "takeover", "confirm": "parity"},
                                                 out=lambda argv: "aerie-p1\n" if "LABEL" in argv else "pppp\n")
        self.assertEqual(state, "succeeded", text)
        self.assertIn("has the xfs an earlier takeover gave it", text)
        self.assertFalse([a for a in self.ran if a[0].startswith("mkfs")])
        self.disks[2]["parts"] = [{"name": "sdd1", "holds": "xfs"}]
        self.ran.clear()
        self.adopt()
        with mock.patch.dict(os.environ, self.env):
            os.unlink(self.env["AERIE_ARRAY_RECORD"])
        state, code, text, rec, arec = self.take({"array": "takeover", "confirm": "parity"})
        self.assertEqual(state, "failed", "an xfs this did not label is never taken")
        self.assertIn("holds xfs", text)

    def test_the_mover_takes_old_files_off_the_pool_and_leaves_new_ones(self):
        root = tempfile.mkdtemp()
        src = os.path.join(root, "cache", "TV Shows", "s1")
        os.makedirs(src)
        old, new = os.path.join(src, "e1.mkv"), os.path.join(src, "e2.mkv")
        for f in (old, new):
            open(f, "w").close()
        os.utime(old, (1000, 1000))
        seen = []

        class M(self.am.ArrayMixin):
            def _sh(inner, job, argv, timeout=0, pass_fds=(), **kw):
                lst = next(a for a in argv if a.startswith("--files-from="))[13:]
                # Folders handed by descriptors: kept as where each reaches.
                for x in argv[-2:]:
                    assert int(x.split("/")[4]) in pass_fds, (x, pass_fds)
                seen.append((argv[:3], open(lst).read(), [os.path.realpath(x) + "/" for x in argv[-2:]]))
                return 0
        job = Job()
        os.makedirs(os.path.join(root, "fast"))          # the pool's mount: there, as _mounted says
        os.makedirs(os.path.join(root, "user0", "isos"))
        os.utime(os.path.join(root, "user0", "isos"))
        open(os.path.join(root, "user0", "isos", "old.iso"), "w").close()
        os.utime(os.path.join(root, "user0", "isos", "old.iso"), (1000, 1000))
        with mock.patch.object(self.am, "_mounted", return_value=True), mock.patch.object(self.am, "_open_paths", return_value=set()):
            rc = M()._mover(job, [{"share": "TV Shows", "land": "cache", "from": "cache", "to": "array"}, {"share": "none", "land": "cache", "from": "cache", "to": "array"},
                                  {"share": "isos", "land": "fast", "from": "array", "to": "fast"}, {"share": "appdata", "land": "cache", "from": "", "to": ""}], root=root)
        self.assertEqual(rc, 0)
        self.assertEqual(seen, [(["rsync", "-aHAXS", "--ignore-existing"], "e1.mkv\0",
                                 [os.path.join(root, "cache", "TV Shows", "s1") + "/", os.path.join(root, "user0", "TV Shows", "s1") + "/"]),
                                (["rsync", "-aHAXS", "--ignore-existing"], "old.iso\0",
                                 [os.path.join(root, "user0", "isos") + "/", os.path.join(root, "fast", "isos") + "/"])])
        self.assertIn("isos: 1 file from the data disks to fast", job.text())

    def test_the_mover_never_writes_to_an_unmounted_place_over_a_newer_copy_through_a_link_or_under_an_open_file(self):
        # An empty mount point is the stick's memory; the copy on the
        # other side is the one /mnt/user shows; a link may point anywhere;
        # a file held open would lose what is written after the copy.
        root = tempfile.mkdtemp()
        for d in ("cache/media/a", "cache/media/keep", "user0/media/a", "cache/linked", "elsewhere", "user0"):
            os.makedirs(os.path.join(root, d), exist_ok=True)
        os.symlink(os.path.join(root, "elsewhere"), os.path.join(root, "user0", "linked"))
        files = {"cache/media/a/same.mkv": "older", "user0/media/a/same.mkv": "NEWER", "cache/media/a/move.mkv": "x",
                 "cache/media/a/open.db": "x", "cache/linked/f": "x", "elsewhere/g": "x"}
        for f, body in files.items():
            with open(os.path.join(root, f), "w") as fh:
                fh.write(body)
            os.utime(os.path.join(root, f), (1000, 1000))
        seen = []

        class M(self.am.ArrayMixin):
            def _sh(inner, job, argv, timeout=0, **kw):
                lst = next(a for a in argv if a.startswith("--files-from="))[13:]
                seen.append(open(lst).read().split("\0")[:-1])
                return 0
        mv = [{"share": "media", "land": "cache", "from": "cache", "to": "array"}, {"share": "linked", "land": "cache", "from": "cache", "to": "array"}]
        job = Job()
        with mock.patch.object(self.am, "_mounted", side_effect=lambda p: p != os.path.join(root, "user0")), \
             mock.patch.object(self.am, "_open_paths", return_value=set()):
            rc = M()._mover(job, mv, root=root)
        self.assertEqual((rc, seen), (1, []), "nothing moves while the data disks' tree is not mounted")
        self.assertIn("the data disks is not mounted", job.text())
        job = Job()
        with mock.patch.object(self.am, "_mounted", return_value=True), \
             mock.patch.object(self.am, "_open_paths", return_value={os.path.join(root, "user", "media", "a", "open.db")}):
            rc = M()._mover(job, mv, root=root)
        self.assertEqual(seen, [["move.mkv"]], "the newer copy, the open file and the linked folder are left")
        self.assertIn("1 file left on cache: the same path is on the data disks already", job.text())
        self.assertIn("1 file held open by a program", job.text())
        self.assertIn("linked: its folder on the data disks is a link", job.text())
        self.assertTrue(os.path.isdir(os.path.join(root, "cache", "media", "keep")), "a folder the mover did not empty is kept")

    def test_snapraid_keeps_its_catalog_in_a_folder_roots_alone_on_each_disk(self):
        # A disk's top is often everybody's to write, and SnapRAID
        # writes .snapraid.content.tmp beside its content file as root,
        # following a link planted at that name anywhere.
        root = tempfile.mkdtemp()
        d1, d2 = os.path.join(root, "disk1"), os.path.join(root, "disk2")
        os.makedirs(d1)
        os.makedirs(os.path.join(d2, ".aerie-snapraid"))
        os.chmod(os.path.join(d2, ".aerie-snapraid"), 0o777)          # somebody else's, opened to all
        os.symlink("/etc/passwd", os.path.join(d2, ".aerie-snapraid", ".snapraid.content.tmp"))
        with open(os.path.join(d1, ".snapraid.content"), "w") as f:
            f.write("the catalog")
        os.symlink("/etc/passwd", os.path.join(d2, ".snapraid.content"))
        rec = {"data": [{"slot": 1, "where": d1}, {"slot": 2, "where": d2}]}
        # Root here is this test's account: the folder is given to it.
        with mock.patch.object(self.am, "_mounted", return_value=True), \
                mock.patch.object(self.am.os, "fchown", side_effect=lambda fd, u, g: os.chown(f"/proc/self/fd/{fd}", os.getuid(), os.getgid())), \
                mock.patch.object(self.am, "_lstat_at", side_effect=lambda fd, n: (lambda st: st and os.stat_result(
                    (st.st_mode, st.st_ino, st.st_dev, st.st_nlink, 0 if st.st_uid == os.getuid() else st.st_uid) + tuple(st)[5:]))(
                    self.am.os.stat(n, dir_fd=fd, follow_symlinks=False) if os.path.lexists(f"/proc/self/fd/{fd}/{n}") else None)), \
                mock.patch.object(self.am, "log"):
            self.am.content_dirs(rec)
        for d in (d1, d2):
            st = os.lstat(os.path.join(d, ".aerie-snapraid"))
            self.assertEqual(st.st_mode & 0o7777, 0o700, d)
        with open(os.path.join(d1, ".aerie-snapraid", ".snapraid.content")) as f:
            self.assertEqual(f.read(), "the catalog", "the content from before is moved in")
        self.assertFalse(os.path.lexists(os.path.join(d1, ".snapraid.content")))
        self.assertEqual(os.listdir(os.path.join(d2, ".aerie-snapraid")), [], "the planted folder went aside whole")
        self.assertTrue([x for x in os.listdir(d2) if x.startswith(".aerie-snapraid.not-roots-")])
        self.assertTrue(os.path.islink(os.path.join(d2, ".snapraid.content")), "a link at the old name is left, never followed")

    def test_a_folder_swapped_for_a_link_while_it_moves_takes_nothing_elsewhere(self):
        # A share's users write its tree, and a folder swapped for a
        # link between the list and the copy took root's copy, and its
        # removal of the source, wherever the link pointed.
        root = tempfile.mkdtemp()
        for d in ("cache/media/a", "cache/media/b", "user0", "etc"):
            os.makedirs(os.path.join(root, d), exist_ok=True)
        os.chmod(os.path.join(root, "cache", "media", "b"), 0o2770)
        for f in ("cache/media/a/x.mkv", "cache/media/b/y.mkv", "etc/shadow"):
            with open(os.path.join(root, f), "w") as fh:
                fh.write("x")
            os.utime(os.path.join(root, f), (1000, 1000))
        seen = []

        class M(self.am.ArrayMixin):
            def _sh(inner, job, argv, timeout=0, **kw):
                seen.append([os.path.realpath(x) for x in argv[-2:]])
                return 0

        class Swap(Job):
            def say(self, s):
                super().say(s)
                if "files from" in s:            # the list is made: a share user swaps a folder
                    os.rename(os.path.join(root, "cache", "media", "a"), os.path.join(root, "cache", "media", "a.was"))
                    os.symlink(os.path.join(root, "etc"), os.path.join(root, "cache", "media", "a"))
        job = Swap()
        with mock.patch.object(self.am, "_mounted", return_value=True), mock.patch.object(self.am, "_open_paths", return_value=set()):
            rc = M()._mover(job, [{"share": "media", "land": "cache", "from": "cache", "to": "array"}], root=root)
        self.assertEqual(rc, 1)
        self.assertEqual(seen, [[os.path.join(root, "cache", "media", "b"), os.path.join(root, "user0", "media", "b")]],
                         "only the folder that is still a folder is copied")
        self.assertIn("media: a on cache has a link along it or moved", job.text())
        self.assertTrue(os.path.exists(os.path.join(root, "etc", "shadow")))
        self.assertEqual(os.stat(os.path.join(root, "user0", "media", "b")).st_mode & 0o7777, 0o2770,
                         "a folder made on the other side takes its source's mode")

    def test_a_share_lands_where_its_folder_is_and_nothing_with_files_is_touched(self):
        root = tempfile.mkdtemp()
        for d in ("user/TV Shows", "cache", "fast", "user0", "cache/backups", "fast/backups", "fast/TV Shows/s1", "cache/vol"):
            os.makedirs(os.path.join(root, d), exist_ok=True)
        os.chmod(os.path.join(root, "user", "TV Shows"), 0o2775)
        said = []
        mounts = {os.path.join(root, x) for x in ("cache", "fast", "user0")}
        with mock.patch.object(self.am.os.path, "ismount", side_effect=lambda p: p in mounts), mock.patch.object(self.am.os, "chown"):
            self.A()._landing(said.append, [{"share": "TV Shows", "land": "cache", "from": "cache", "to": "array"},
                                            {"share": "backups", "land": "array", "from": "", "to": ""},
                                            {"share": "gone", "land": "nowhere", "from": "", "to": ""}], ["cache", "fast"], root=root)
        self.assertTrue(os.path.isdir(os.path.join(root, "cache", "TV Shows")), "made on the pool it lands on")
        self.assertEqual(os.stat(os.path.join(root, "cache", "TV Shows")).st_mode & 0o7777, 0o2775, "made as the share's own folder is")
        self.assertTrue(os.path.isdir(os.path.join(root, "fast", "TV Shows", "s1")), "a folder with something in it is never touched")
        self.assertIn("TV Shows: files are still on fast, so its new files may land there until the mover takes them\n", said)
        self.assertTrue(os.path.isdir(os.path.join(root, "user0", "backups")), "a share landing on the array has its folder on the data disks")
        self.assertFalse(os.path.exists(os.path.join(root, "cache", "backups")) or os.path.exists(os.path.join(root, "fast", "backups")),
                         "and its empty folders on the pools removed")
        self.assertFalse(os.path.exists(os.path.join(root, "nowhere")), "nothing made where no pool is mounted")

    def test_a_shares_folder_swapped_for_a_link_as_it_is_made_changes_nothing_of_the_links(self):
        # A pool's root may be anybody's to write: the folder's mode and
        # owner are set on the folder made, never on what its name says next.
        root = tempfile.mkdtemp()
        for d in ("cache", "user/TV Shows", "victim"):
            os.makedirs(os.path.join(root, d))
        os.chmod(os.path.join(root, "user", "TV Shows"), 0o2775)
        os.chmod(os.path.join(root, "victim"), 0o700)
        here, real = os.path.join(root, "cache", "TV Shows"), os.mkdir

        def swapped(name, mode=0o777, dir_fd=None):
            real(name, mode, dir_fd=dir_fd)
            os.rename(here, here + ".made")
            os.symlink(os.path.join(root, "victim"), here)
        said = []
        with mock.patch.object(self.am.os.path, "ismount", side_effect=lambda p: p == os.path.join(root, "cache")), \
                mock.patch.object(self.am.os, "mkdir", side_effect=swapped), \
                mock.patch.object(self.am.os, "chown") as by_path, mock.patch.object(self.am.os, "chmod") as mode_by_path:
            self.A()._landing(said.append, [{"share": "TV Shows", "land": "cache", "from": "cache", "to": "array"}], ["cache"], root=root)
        self.assertEqual(os.stat(os.path.join(root, "victim")).st_mode & 0o7777, 0o700)
        self.assertIn("could not be made on cache", "".join(said))
        by_path.assert_not_called()
        mode_by_path.assert_not_called()

    def test_a_shares_places_change_one_at_a_time(self):
        self.adopt(taken=True)
        with mock.patch.dict(os.environ, self.env):
            self.am.write_record({"policy": "adopted", "adopted": True, "data": [{"slot": 1, "where": "/mnt/disk1"}], "parity": [],
                                  "moves": [{"share": "TV Shows", "land": "cache", "from": "cache", "to": "array"}, {"share": "isos", "land": "array", "from": "", "to": ""}]})
        state, code, text, rec, _a = self.take({"array": "moves", "moves": [{"share": "isos", "land": "cache", "from": "array", "to": "cache"}]})
        self.assertEqual(state, "succeeded", text)
        self.assertEqual(rec["moves"], [{"share": "TV Shows", "land": "cache", "from": "cache", "to": "array"}, {"share": "isos", "land": "cache", "from": "array", "to": "cache"}])
        for bad in ([{"share": "isos", "land": "tank"}], [{"share": "isos", "land": "cache", "from": "cache", "to": "cache"}], [{"share": "isos", "land": "cache", "from": "cache"}], []):
            state, code, text, rec2, _a = self.take({"array": "moves", "moves": bad})
            self.assertEqual((state, rec2["moves"]), ("failed", rec["moves"]), bad)


class TheController(unittest.TestCase):
    def test_the_census_keeps_the_array_to_its_shape(self):
        import nodes
        got = nodes._census({"array": {"policy": "mfs<b>", "mount": "/mnt/array", "mounted": True, "last_sync": "x", "last_scrub": 5, "status": "ok", "running": "",
                                       "data": [{"slot": 1, "id": "ata-A", "fs": "xfs", "size_mb": 10, "used_mb": 2, "mounted": True}, {"slot": 0}, "junk"],
                                       "parity": [{"slot": 1, "id": "ata-P", "fs": "xfs", "size_mb": 10, "used_mb": 1, "mounted": "yes"}]}})
        self.assertEqual(got["array"], {"policy": "mfsb", "mount": "/mnt/array", "mounted": True, "last_sync": 0, "last_scrub": 5, "last_check": 0, "status": "ok", "running": "", "progress": "", "adopted": False, "last_move": 0,
                                        "data": [{"slot": 1, "id": "ata-A", "fs": "xfs", "size_mb": 10, "used_mb": 2, "mounted": True}],
                                        "parity": [{"slot": 1, "id": "ata-P", "fs": "xfs", "size_mb": 10, "used_mb": 1, "mounted": False}]})
        self.assertEqual(nodes._census({"array": {"data": []}})["array"], {})

    def test_each_shares_places_are_held_to_the_adopted_pools(self):
        # Where a share's new files land and the mover's from and to,
        # set on the takeover or later, each a pool in front of the data
        # disks or the array.
        import nodes
        nodes.configure(state=tempfile.mkdtemp())
        ad = {"mounts": [{"where": "/mnt/disk1"}, {"where": "/mnt/cache"}, {"where": "/mnt/fast"}], "taken": False, "parity": ["sdd"]}
        n = {"id": "n1", "name": "box", "kind": "agent", "live": True, "config": {"own": True},
             "reported": {"administers": True, "features": {"storage": {"mergerfs": True, "snapraid": True}}, "disks": DISKS, "array": {}, "adopted": ad}}
        with mock.patch.object(nodes, "node", return_value=n), mock.patch.object(nodes, "own_machine", return_value=True), \
             mock.patch.object(nodes, "node_locked", return_value=""), mock.patch.object(nodes, "system_job_for", return_value=None), \
             mock.patch.object(nodes, "audit"), mock.patch.object(nodes, "job_add", side_effect=lambda *a: {"ok": True, "job": "j1", "spec": a[3]}) as add:
            mv = [{"share": "TV Shows", "land": "cache", "from": "cache", "to": "array"}, {"share": "isos", "land": "fast", "from": "array", "to": "fast"}]
            r = nodes.node_storage_array("user:t", "n1", {"array": "takeover", "dry": True, "moves": mv})
            self.assertTrue(r.get("ok"), r)
            self.assertEqual(add.call_args[0][3]["config"]["moves"], mv)
            for bad, said in (([{"share": "isos", "land": "tank"}], "tank is not a pool"), ([{"share": "isos", "land": "cache", "from": "cache", "to": "cache"}], "from one place to another"),
                              ([{"share": "a;b", "land": "cache"}], "not a share's name"), ([{"share": "isos", "land": ""}], "land is a pool")):
                self.assertIn(said, nodes.node_storage_array("user:t", "n1", {"array": "takeover", "dry": True, "moves": bad}).get("error", ""), bad)
            # Without the person's, the stick's plan as the old system had it.
            with mock.patch("firstboot.kept_config", return_value={"shares": [{"name": "TV Shows", "cache": "yes", "pool": "cache"}]}):
                nodes.node_storage_array("user:t", "n1", {"array": "takeover", "dry": True})
            self.assertEqual(add.call_args[0][3]["config"]["moves"], [{"share": "TV Shows", "land": "cache", "from": "cache", "to": "array"}])
            # Later, one share at a time, from an agent that has it.
            # Every agent in this window says its places, as none or not:
            # no word on the agent's age.
            n["reported"]["array"] = {"data": [{"slot": 1}], "adopted": True}
            r = nodes.node_storage_array("user:t", "n1", {"array": "moves", "moves": mv[1:]})
            self.assertEqual(add.call_args[0][3]["config"], {"array": "moves", "moves": mv[1:]}, r)
            self.assertIn("no share's places", nodes.node_storage_array("user:t", "n1", {"array": "moves", "moves": []})["error"])

    def test_the_verb_is_the_own_machines_and_holds_the_shapes(self):
        import nodes
        nodes.configure(state=tempfile.mkdtemp())
        self.assertEqual(nodes.node_storage_array("user:t", "n_none", {"array": "sync"})["error"], "no such node")
        n = {"id": "n1", "name": "box", "kind": "agent", "live": True, "config": {"own": True},
             "reported": {"administers": True, "features": {"storage": {"mergerfs": True, "snapraid": True}}, "disks": DISKS, "array": {}}}
        with mock.patch.object(nodes, "node", return_value=n), mock.patch.object(nodes, "own_machine", return_value=True), \
             mock.patch.object(nodes, "node_locked", return_value=""), mock.patch.object(nodes, "system_job_for", return_value=None), \
             mock.patch.object(nodes, "audit"), mock.patch.object(nodes, "job_add", side_effect=lambda *a: {"ok": True, "job": "j1", "spec": a[3]}) as add:
            self.assertIn("at least as large", nodes.node_storage_array("user:t", "n1", {"array": "create", "data": ["sda"], "parity": ["sdb"]})["error"])
            self.assertIn("system disk", nodes.node_storage_array("user:t", "n1", {"array": "create", "data": ["nvme0n1"], "parity": ["sda"]})["error"])
            self.assertIn("no array on the machine", nodes.node_storage_array("user:t", "n1", {"array": "sync"})["error"])
            self.assertEqual(add.call_count, 0)
            r = nodes.node_storage_array("user:t", "n1", {"array": "create", "data": ["sdb", "sda"], "parity": ["sdc"], "fs": "btrfs", "policy": "lfs", "wipe": True})
            self.assertTrue(r.get("ok"), r)
            self.assertEqual(add.call_args[0][3]["config"], {"array": "create", "data": ["sdb", "sda"], "parity": ["sdc"], "fs": "btrfs", "policy": "lfs", "wipe": True,
                             # Each disk as the person saw it, for the agent to hold its name to.
                             "ids": {"sdb": {"by_id": "", "serial": "B"}, "sda": {"by_id": "", "serial": "A"},
                                     "sdc": {"by_id": "", "serial": "C"}}})
            self.assertEqual(add.call_args[0][3]["timeout"], 86400)
            n["reported"]["array"] = {"data": [{"slot": 1}], "parity": [{"slot": 1}]}
            self.assertIn("one of d1, p1", nodes.node_storage_array("user:t", "n1", {"array": "replace", "which": "d3", "new": "sdb"})["error"])
            self.assertIn("typed again", nodes.node_storage_array("user:t", "n1", {"array": "destroy"})["error"])
            r = nodes.node_storage_array("user:t", "n1", {"array": "check"})
            self.assertEqual(add.call_args[0][3]["timeout"], 900)
            # Every agent in this window has Check parity, its last result
            # in the census or not: no word on the agent's age.
            self.assertNotIn("verify", n["reported"]["array"])
            r = nodes.node_storage_array("user:t", "n1", {"array": "verify", "correct": True})
            self.assertTrue(r.get("ok"), r)
            self.assertEqual((add.call_args[0][3]["config"], add.call_args[0][3]["timeout"]), ({"array": "verify", "correct": True}, 172800))

    def test_a_parity_checks_result_is_on_the_bell(self):
        import nodes
        base = {"id": "n1", "name": "box", "kind": "agent", "reported": {"array": {"data": [{"slot": 1, "mounted": True}], "parity": []}}}
        def rows(v):
            base["reported"]["array"]["verify"] = v
            with mock.patch.object(nodes, "node_list", return_value=[base]), mock.patch.object(nodes, "own_machine", return_value=True):
                return [r for r in nodes.storage_attention() if r["what"] == "parity"]
        self.assertEqual(rows({}), [])
        clean = rows({"at": 100, "ok": True, "found": 0})[0]
        self.assertEqual((clean["bad"], clean["said"]), (False, "the array's parity check read every block back: all good"))
        part = rows({"at": 101, "ok": True, "found": 3, "fixed": 2, "unfixed": 1, "corrected": True})[0]
        self.assertTrue(part["bad"])
        self.assertIn("3 blocks differing: 2 corrected, 1 could not be", part["said"])
        self.assertIn("Correct to fix them", rows({"at": 102, "ok": True, "found": 4})[0]["said"])


if __name__ == "__main__":
    unittest.main()
