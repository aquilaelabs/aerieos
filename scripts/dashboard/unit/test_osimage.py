"""AerieOS updated from the page: the agent's os-update
job fetches the release's ISO (or takes it from a folder), holds it to its
sha256, takes the slot, kernel, initrd and release stamp out of its live/
folder, writes the slot not in use, puts the kernel beside it on
the ESP and names the slot for the next boot; a file that does not match
writes nothing; the census says the image, the slot and the next; the
controller queues the job only for a machine that runs the image; the
update window applies once per release at its hour and never by default."""
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(HERE, ".."))
import agentpkg  # noqa: E402
import sealedroot  # noqa: E402


class Job:
    def __init__(self):
        self.log = []

    def say(self, s):
        self.log.append(s)

    def step(self, s):
        self.log.append(f"[{s}]")

    def text(self):
        return "".join(self.log)


def sha(data):
    return hashlib.sha256(data).hexdigest()


# Where image/build.sh puts each piece on the ISO.
IN_ISO = {"root.squashfs": "live/filesystem.squashfs", "vmlinuz": "live/vmlinuz",
          "initrd": "live/initrd", "release": "live/release", "verity": "live/verity"}


class World:
    """An AerieOS machine in a folder: the release file, a slot tool that
    keeps the next slot in a file, two slot partitions as files, an ESP, and
    a release's files served by file://."""
    def __init__(self, slot="a", version="0.9.0"):
        self.d = tempfile.mkdtemp()
        self.release = os.path.join(self.d, "release")
        with open(self.release, "w") as f:
            f.write(f"AERIE_OS_VERSION={version}\nDEBIAN_SNAPSHOT=20261020T000000Z\nBUILT=2026-10-20T00:00:00Z\n")
        self.nextf = os.path.join(self.d, "next")
        self.tool = os.path.join(self.d, "slot")
        self.trialf = os.path.join(self.d, "trial")
        with open(self.tool, "w") as f:
            f.write(f'#!/usr/bin/env bash\ncase "$1" in current) echo {slot};; other) echo {"b" if slot == "a" else "a"};; '
                    f'next) if [ -n "$2" ]; then echo "$2" > {self.nextf}; else cat {self.nextf} 2>/dev/null || echo a; fi;; '
                    f'trial) echo "prev=$2 ver=$3" > {self.trialf};; good) rm -f {self.trialf};; '
                    f'hold) echo {slot} > {self.nextf}; rm -f {self.trialf};; '
                    f'switch) [ -z "$AERIE_FAKE_SWITCH_FAILS" ] || exit 1; echo "$2" > {self.nextf}; echo "prev=$3 ver=$4" > {self.trialf};; '
                    f'status) echo "booted: slot {slot}"; [ -f {self.trialf} ] && echo "trial: on";; fell-back) echo no;; esac\n')
        self.state = os.path.join(self.d, "state", "config")
        os.makedirs(self.state)
        with open(os.path.join(self.state, "state.json"), "w") as f:
            f.write("{}")
        os.makedirs(os.path.join(self.state, "logs"))
        with open(os.path.join(self.state, "logs", "big.log"), "w") as f:
            f.write("x" * 1000)
        os.chmod(self.tool, stat.S_IRWXU)
        self.dev = {}
        for s in "ab":
            self.dev[s] = os.path.join(self.d, f"dev-{s}")
            with open(self.dev[s], "wb") as f:
                f.write(b"\0" * 4096)
        self.esp = os.path.join(self.d, "esp")
        os.makedirs(os.path.join(self.esp, "aerieos", "a"))
        self.work = os.path.join(self.d, "work")
        self.env = {"AERIE_OS_RELEASE": self.release, "AERIE_OS_SLOT": self.tool, "AERIE_OS_DEV_A": self.dev["a"], "AERIE_OS_DEV_B": self.dev["b"],
                    "AERIE_OS_ESP": self.esp, "AERIE_OS_WORK": self.work, "AERIE_OS_RELEASE_URL": "file://" + os.path.join(self.d, "rel"),
                    "AERIE_OS_STATE": self.state, "AERIE_OS_ATTEST_URL": "file://" + os.path.join(self.d, "attestations.json"),
                    "AERIE_OS_TRUSTED_ROOT": os.path.join(self.d, "trusted-root.jsonl"),
                    # An install that names this test's own key as its
                    # release's signer, whatever this machine's own
                    # /opt/aerieos holds: the signed list's rules are
                    # test_release_signing.py's.
                    "AERIE_RELEASE_SIGNERS": os.path.join(self.d, "release-signers")}
        with open(os.path.join(self.d, "trusted-root.jsonl"), "w") as f:
            f.write("{}\n")
        self.key = os.path.join(self.d, "release-key")
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "release", "-f", self.key], check=True, capture_output=True)
        with open(self.key + ".pub", encoding="utf-8") as f:
            kind, pub = f.read().split()[:2]
        with open(os.path.join(self.d, "release-signers"), "w") as f:
            f.write(f"aerieos-release {kind} {pub}\n")

    def publish(self, version, bad=False, without="", sealed=False, change=None):
        """The release's ISO under rel/vVERSION with its sha256: here a tar
        holding the ISO's live/ folder, which the test's mount unpacks. `bad`
        makes the sha256 file lie; `without` leaves a piece out. `sealed` is
        an image whose root carries its dm-verity tree (image/seal-root),
        the hash on the ISO and in the initrd; `change` is handed the pieces
        to change one after the seal."""
        d = os.path.join(self.d, "rel", "v" + version)
        os.makedirs(d, exist_ok=True)
        files = {"root.squashfs": b"hsqs" + version.encode() * 300, "vmlinuz": b"MZkernel" + version.encode(),
                 "initrd": b"initrd" + version.encode(), "release": f"AERIE_OS_VERSION={version}\n".encode()}
        if sealed:
            root, want = sealedroot.seal(sealedroot.root(version.encode(), blocks=200))
            files.update({"root.squashfs": root, "verity": (want + "\n").encode(),
                          "initrd": sealedroot.initrd(want, len(root), b"initrd" + version.encode())})
            if change:
                change(files)
        live = os.path.join(self.d, "live-" + version)
        os.makedirs(os.path.join(live, "live"), exist_ok=True)
        for piece, data in files.items():
            if piece != without:
                with open(os.path.join(live, IN_ISO[piece]), "wb") as f:
                    f.write(data)
        iso = os.path.join(d, f"aerieos-os-{version}.iso")
        with tarfile.open(iso, "w") as t:
            t.add(os.path.join(live, "live"), arcname="live")
        with open(iso, "rb") as f:
            want = sha(f.read())
        with open(iso + ".sha256", "w") as f:
            f.write(f"{'0' * 64 if bad else want}  aerieos-os-{version}.iso\n")
        # Its build attestation: what GitHub's API answers for the ISO's
        # digest, and the bundle the release carries beside it.
        bundle = {"mediaType": "application/vnd.dev.sigstore.bundle.v0.3+json", "subject": want}
        with open(os.path.join(self.d, "attestations.json"), "w") as f:
            json.dump({"attestations": [{"bundle": bundle}]}, f)
        with open(os.path.join(d, f"aerieos-os-{version}.attestation.jsonl"), "w") as f:
            f.write(json.dumps(bundle) + "\n")
        # The list of its files, signed by the key this install names.
        sums = os.path.join(d, "SHA256SUMS")
        with open(sums, "w") as f:
            f.write(f"{want}  aerieos-os-{version}.iso\n")
        if os.path.exists(sums + ".sig"):
            os.unlink(sums + ".sig")
        subprocess.run(["ssh-keygen", "-Y", "sign", "-q", "-f", self.key, "-n", "aerieos-release", sums], check=True, capture_output=True)
        return d, files


class TheAgent(unittest.TestCase):
    def setUp(self):
        self.agent = agentpkg.load("aerieos_agent_os")
        self.av = sys.modules[self.agent.Agent.__module__.rsplit(".", 1)[0] + ".osimage"]
        av = self.av

        class A(av.OsImageMixin):
            def _sh(self, job, argv, timeout=0, **kw):
                # The ISO is opened by mount, which needs root: here the
                # test's ISO is a tar, unpacked where it would be mounted.
                if argv[0] == "mount":
                    self.mounted = argv
                    with tarfile.open(argv[-2]) as t:
                        t.extractall(argv[-1], filter="data")
                    return 0
                if argv[0] == "umount":
                    self.unmounted = argv
                    return 0
                r = subprocess.run(argv, capture_output=True, text=True, check=False)
                job.say(r.stdout + r.stderr)
                return r.returncode

            def hello_again(self, why):
                self.said = why
        self.A = A
        # A gh that answers as AERIE_FAKE_GH_RC says, standing in for GitHub's
        # attestation check; AERIE_FAKE_NO_GH takes it away.
        real = self.av.shutil.which
        self.ghd = tempfile.mkdtemp()
        gh = os.path.join(self.ghd, "gh")
        with open(gh, "w") as f:
            # It wants --bundle, a file holding a bundle for the ISO's digest,
            # as the real one checks the bundle against the file.
            f.write('#!/bin/sh\necho "gh $*"\nf="$3"; b="$5"\n[ "$4" = --bundle ] || exit 9\n'
                    'grep -q "$(sha256sum "$f" | cut -d" " -f1)" "$b" || exit 8\nexit "${AERIE_FAKE_GH_RC:-0}"\n')
        os.chmod(gh, stat.S_IRWXU)
        self.fakegh = mock.patch.object(self.av.shutil, "which", side_effect=lambda n: (
            None if os.environ.get("AERIE_FAKE_NO_GH") else gh) if n == "gh" else real(n))
        self.fakegh.start()
        self.addCleanup(self.fakegh.stop)

    def run_update(self, w, cfg):
        with mock.patch.dict(os.environ, w.env):
            job = Job()
            state, code = self.A()._apply_os_update(job, cfg)
        return state, code, job.text()

    def test_the_partitions_are_the_images(self):
        sh = open(os.path.join(ROOT, "image", "partitions.sh")).read()
        for slot, key in (("a", "AERIE_PART_ROOT_A"), ("b", "AERIE_PART_ROOT_B")):
            uuid = re.search(rf"^{key}=([0-9a-f-]+)", sh, re.M).group(1)
            self.assertEqual(self.av.SLOT_DEV[slot], f"/dev/disk/by-partuuid/{uuid}")
        self.assertEqual(str(self.av.SLOT_MIB), re.search(r"^AERIE_SIZE_SLOT_MIB=(\d+)", sh, re.M).group(1))
        self.assertEqual(self.av.DATA_PARTUUID, re.search(r"^AERIE_PART_DATA=(\S+)", sh, re.M).group(1))

    def test_the_older_versions_menu_asks_grub_for_what_every_laid_disk_s_grub_has(self):
        """GRUB itself is the one a disk was laid with, never updated: the
        menu the agent writes uses the commands and modules that GRUB
        carries, and finds the data partition as the fifth of the ESP's own
        disk, which is where every layout puts it (image/lay-disk)."""
        import tempfile
        esp = tempfile.mkdtemp()
        os.makedirs(os.path.join(esp, "grub"))
        with mock.patch.object(self.av, "kept_list", lambda: [{"version": "0.9.0"}]):
            self.av.write_kept_menu(esp)
        text = open(os.path.join(esp, "grub", "kept.cfg"), encoding="utf-8").read()
        words = {ln.split()[0] for ln in text.splitlines() if ln.strip()}
        self.assertEqual(words - {"insmod", "regexp", "set", "if", "export", "submenu", "menuentry", "linux", "initrd", "}"}, set())
        self.assertEqual(set(re.findall(r"^insmod (\S+)", text, re.M)), {"regexp", "part_gpt", "ext2"})
        self.assertIn('set aerie_data="($aerie_disk,gpt5)"', text)
        lay = open(os.path.join(ROOT, "image", "lay-disk"), encoding="utf-8").read()
        table = lay[lay.index("label: gpt"):lay.index("\nPT\n")].splitlines()
        parts = [ln for ln in table if "uuid=" in ln]
        self.assertEqual(len(parts), 5)
        self.assertIn("name=aeriedata", parts[4], "the data partition is the fifth a disk is laid with, for good")

    def test_the_data_partition_is_found_on_its_disk_by_what_it_is(self):
        """Not by its number, which is only where every layout so far has
        put it, nor by its UUID alone, which a stick in the same machine
        shares."""
        import json
        data = self.av.DATA_PARTUUID
        laid = {"blockdevices": [{"name": "/dev/nvme0n1", "partuuid": None, "children": [
            {"name": "/dev/nvme0n1p1", "partuuid": "6a5c2f3e-0b7d-4b2a-9c1e-b0b1de5b0e00"},
            {"name": "/dev/nvme0n1p2", "partuuid": "6a5c2f3e-0b7d-4b2a-9c1e-b0b1de5b0e01"},
            {"name": "/dev/nvme0n1p7", "partuuid": data.upper()}]}]}
        self.assertEqual(self.av.data_part("/dev/nvme0n1", json.dumps(laid)), "/dev/nvme0n1p7", "wherever a layout puts it")
        self.assertEqual(self.av.data_part("/dev/sdb", json.dumps({"blockdevices": [{"name": "/dev/sdb", "children": [{"name": "/dev/sdb1", "partuuid": "x"}]}]})),
                         "/dev/sdb5", "a disk lsblk shows no such partition on: its fifth, as before")
        self.assertEqual(self.av.data_part("/dev/nvme0n1", "not json"), "/dev/nvme0n1p5")
        self.assertEqual(self.av.data_part("/dev/vda", "{}"), "/dev/vda5")

    def test_a_sealed_root_is_held_to_its_hash_before_the_slot_is_written_and_as_it_reads_back(self):
        w = World(slot="a")
        _, files = w.publish("0.9.1", sealed=True)
        state, code, text = self.run_update(w, {"release": "v0.9.1"})
        self.assertEqual((state, code), ("succeeded", 0), text)
        self.assertLess(text.index("the root is the one its dm-verity hash names"), text.index("slot b reads back as the root its dm-verity hash names"))
        with open(w.dev["b"], "rb") as f:
            self.assertEqual(f.read(), files["root.squashfs"], "the root whole, its tree with it")
        with open(os.path.join(w.esp, "aerieos", "b", "initrd"), "rb") as f:
            self.assertEqual(f.read(), files["initrd"])
        self.assertFalse(os.path.exists(os.path.join(w.esp, "aerieos", "b", "verity")), "the hash that boots is the initrd's own")
        self.assertEqual(open(w.nextf).read().strip(), "b")

    def test_a_sealed_root_that_does_not_answer_to_its_hash_is_never_written(self):
        def flip(files):
            b = bytearray(files["root.squashfs"])
            b[150 * 4096 + 7] ^= 1
            files["root.squashfs"] = bytes(b)

        def other_hash(files):
            files["verity"] = b"0" * 64 + b"\n"
            files["initrd"] = sealedroot.initrd("0" * 64, 1)

        def initrd_of_another(files):
            files["initrd"] = sealedroot.initrd("1" * 64, 1)

        def no_hash(files):
            files["verity"] = b"not a hash\n"
        for change, said in ((flip, "the image's root is not the root its tree was made of"), (other_hash, "answers to another hash"),
                             (initrd_of_another, "the image's initrd does not carry the root hash the image names"),
                             (no_hash, "the image's initrd does not carry the root hash the image names")):
            w = World(slot="a")
            w.publish("0.9.1", sealed=True, change=change)
            state, code, text = self.run_update(w, {"release": "v0.9.1"})
            self.assertEqual((state, code), ("failed", 69), text)
            self.assertIn(said, text)
            self.assertIn("nothing written", text)
            with open(w.dev["b"], "rb") as f:
                self.assertEqual(f.read(), b"\0" * 4096, "the slot to fall back to is as it was")
            self.assertFalse(os.path.exists(w.trialf))

    def test_a_slot_that_reads_back_changed_is_not_the_next_boot(self):
        w = World(slot="a")
        w.publish("0.9.1", sealed=True)
        real, calls = self.av.verity_why, []

        def why(path, want):
            calls.append(path)
            return real(path, want) if len(calls) == 1 else "is not the root its tree was made of: a block of it was changed or did not write"
        with mock.patch.object(self.av, "verity_why", side_effect=why):
            state, code, text = self.run_update(w, {"release": "v0.9.1"})
        self.assertEqual((state, code), ("failed", 71), text)
        self.assertEqual(calls[1], w.dev["b"], "the second look is at the slot itself")
        self.assertIn("slot b as written is not the root its tree was made of", text)
        self.assertIn("the next boot stays on slot a", text)
        self.assertEqual(open(w.nextf).read().strip(), "a")
        self.assertFalse(os.path.exists(w.trialf))
        self.assertFalse(os.path.exists(os.path.join(w.esp, "aerieos", "b", "vmlinuz")), "no kernel beside a slot that did not take")

    def test_an_image_built_before_roots_were_sealed_is_written_and_said(self):
        w = World(slot="a")
        w.publish("0.9.1")
        state, code, text = self.run_update(w, {"release": "v0.9.1"})
        self.assertEqual((state, code), ("succeeded", 0), text)
        self.assertIn("0.9.1 was built before roots were sealed", text)

    def test_the_census_says_the_image_the_slot_and_the_next(self):
        w = World(slot="b")
        with mock.patch.dict(os.environ, w.env):
            got = self.av.os_release()
        self.assertEqual((got["version"], got["snapshot"], got["slot"], got["next"]), ("0.9.0", "20261020T000000Z", "b", "a"))
        # A next slot with no release beside its kernel names no version, and
        # a boot that stays on its own slot has none waiting.
        self.assertEqual(got["next_version"], "")
        w = World(slot="a")
        with mock.patch.dict(os.environ, w.env):
            self.assertEqual(self.av.os_release()["next_version"], "")
        with mock.patch.dict(os.environ, {"AERIE_OS_RELEASE": os.path.join(w.d, "none")}):
            self.assertEqual(self.av.os_release(), {})

    def test_a_release_is_written_into_the_other_slot_and_named_for_the_next_boot(self):
        w = World(slot="a")
        _, files = w.publish("0.9.1")
        state, code, text = self.run_update(w, {"release": "v0.9.1"})
        self.assertEqual((state, code), ("succeeded", 0), text)
        with open(w.dev["b"], "rb") as f:
            self.assertTrue(f.read().startswith(files["root.squashfs"]))
        with open(w.dev["a"], "rb") as f:
            self.assertEqual(f.read(), b"\0" * 4096, "the running slot is untouched")
        for piece in ("vmlinuz", "initrd", "release"):
            with open(os.path.join(w.esp, "aerieos", "b", piece), "rb") as f:
                self.assertEqual(f.read(), files[piece])
        self.assertEqual(open(w.nextf).read().strip(), "b")
        self.assertIn("slot b holds AerieOS 0.9.1", text)
        # On trial, going back to slot a; and the configuration
        # as it was kept beside it, without its logs.
        self.assertEqual(open(w.trialf).read().strip(), "prev=a ver=0.9.1")
        kept = os.path.join(w.work, "before", "0.9.0.tar.gz")
        self.assertTrue(os.path.isfile(kept), text)
        names = subprocess.run(["tar", "-tzf", kept], capture_output=True, text=True, check=False).stdout
        self.assertIn("config/state.json", names)
        self.assertNotIn("big.log", names)
        with mock.patch.dict(os.environ, w.env):
            got = self.av.os_release()
        self.assertTrue(got["trial"])
        self.assertEqual(got["fell_back"], "")
        # ...and the census says which version waits there for a restart.
        self.assertEqual((got["slot"], got["next"], got["next_version"]), ("a", "b", "0.9.1"))
        self.assertIn("gh attestation verify", text)
        # ...held to the release workflow on a version's tag, not the
        # repository alone.
        self.assertIn("--cert-identity-regex", text)
        self.assertIn("build-image", text)
        self.assertFalse(os.path.exists(os.path.join(w.work, "update")), "the working files are gone")

    def test_a_write_cut_short_leaves_the_slot_reading_as_empty(self):
        # The old release stayed on the ESP over a half-written root, and the
        # next update kept that root under the old version's name.
        w = World(slot="a")
        w.publish("0.9.1")
        os.makedirs(os.path.join(w.esp, "aerieos", "b"), exist_ok=True)
        open(os.path.join(w.esp, "aerieos", "b", "release"), "w").write("AERIE_OS_VERSION=0.8.9\n")
        os.chmod(w.dev["b"], 0o400)
        self.addCleanup(os.chmod, w.dev["b"], 0o600)
        if os.access(w.dev["b"], os.W_OK):
            self.skipTest("run as root: every file writes")
        state, code, text = self.run_update(w, {"release": "v0.9.1"})
        self.assertEqual((state, code), ("failed", 71), text)
        self.assertFalse(os.path.exists(os.path.join(w.esp, "aerieos", "b", "release")))

    def test_no_copy_of_the_configuration_no_update(self):
        # Going back to this slot needs the copy; without it nothing is written.
        w = World(slot="a")
        w.publish("0.9.1")
        locked = os.path.join(w.state, "locked")
        os.makedirs(locked)
        open(os.path.join(locked, "f"), "w").write("x")
        os.chmod(locked, 0)
        self.addCleanup(os.chmod, locked, 0o700)
        if os.access(locked, os.R_OK):
            self.skipTest("run as root: every folder reads")
        state, code, text = self.run_update(w, {"release": "v0.9.1"})
        self.assertEqual((state, code), ("failed", 74), text)
        self.assertIn("did not take, so nothing was written", text)
        with open(w.dev["b"], "rb") as f:
            self.assertEqual(f.read(), b"\0" * 4096, "the other slot untouched")

    def test_a_slot_on_trial_is_never_the_one_an_update_runs_from(self):
        # Running slot b on trial, slot a is the only good one, and an
        # update would have written it.
        w = World(slot="b")
        with open(w.nextf, "w") as f:
            f.write("b\n")
        with open(w.trialf, "w") as f:
            f.write("prev=a ver=0.9.1\n")
        w.publish("0.9.2")
        state, code, text = self.run_update(w, {"release": "v0.9.2"})
        self.assertEqual((state, code), ("failed", 79), text)
        with open(w.dev["a"], "rb") as f:
            self.assertEqual(f.read(), b"\0" * 4096, "the good slot is untouched")

    def test_an_image_with_no_attestation_check_writes_nothing(self):
        w = World(slot="a")
        w.publish("0.9.1")
        for env, said in (({"AERIE_FAKE_NO_GH": "1"}, "no gh here"), ({"AERIE_FAKE_GH_RC": "1"}, "did not verify")):
            with mock.patch.dict(os.environ, env):
                state, code, text = self.run_update(w, {"release": "v0.9.1"})
            self.assertEqual((state, code), ("failed", 68), text)
            self.assertIn(said, text)
            with open(w.dev["b"], "rb") as f:
                self.assertEqual(f.read(), b"\0" * 4096)
            self.assertFalse(os.path.exists(os.path.join(w.work, "update")), "a failed update leaves nothing behind")

    def test_an_image_that_would_not_fit_is_not_fetched(self):
        # Refused before a byte is written, saying how much.
        w = World(slot="a")
        w.publish("0.9.1")
        full = mock.Mock(f_bavail=10, f_frsize=4096)
        with mock.patch.object(self.av.os, "statvfs", return_value=full):
            state, code, text = self.run_update(w, {"release": "v0.9.1"})
        self.assertEqual((state, code), ("failed", 66), text)
        self.assertIn("the update needs about", text)
        with open(w.dev["b"], "rb") as f:
            self.assertEqual(f.read(), b"\0" * 4096)

    def test_an_offline_folder_without_its_attestation_writes_nothing(self):
        # A folder on a share is no proof of who built it.
        w = World(slot="a")
        d, _ = w.publish("0.9.2")
        os.unlink(os.path.join(d, "aerieos-os-0.9.2.attestation.jsonl"))
        state, code, text = self.run_update(w, {"from": d})
        self.assertEqual((state, code), ("failed", 68), text)
        self.assertIn("attestation.jsonl", text)
        with open(w.dev["b"], "rb") as f:
            self.assertEqual(f.read(), b"\0" * 4096)

    def test_an_offline_folder_without_the_signed_list_is_the_folder_s_fault(self):
        # The folder is short of two of its five files: said of the folder,
        # never of the release, which carries them.
        w = World(slot="a")
        d, _ = w.publish("0.9.2")
        os.unlink(os.path.join(d, "SHA256SUMS.sig"))
        state, code, text = self.run_update(w, {"from": d})
        self.assertEqual((state, code), ("failed", 69), text)
        self.assertIn(f"{d} does not hold the signed list", text)
        self.assertNotIn("before releases were signed", text)
        with open(w.dev["b"], "rb") as f:
            self.assertEqual(f.read(), b"\0" * 4096)

    def test_github_with_no_attestation_for_the_image_writes_nothing(self):
        w = World(slot="a")
        w.publish("0.9.1")
        with open(os.path.join(w.d, "attestations.json"), "w") as f:
            f.write('{"attestations": []}')
        state, code, text = self.run_update(w, {"release": "v0.9.1"})
        self.assertEqual((state, code), ("failed", 68), text)
        self.assertIn("no build attestation", text)

    def test_a_trial_not_set_leaves_the_next_boot_here(self):
        w = World(slot="a")
        w.publish("0.9.1")
        with mock.patch.dict(os.environ, {"AERIE_FAKE_SWITCH_FAILS": "1"}):
            state, code, text = self.run_update(w, {"release": "v0.9.1"})
        self.assertEqual((state, code), ("failed", 73), text)
        self.assertEqual(open(w.nextf).read().strip(), "a")
        self.assertFalse(os.path.exists(w.trialf))

    def test_a_fallback_the_health_check_recorded_is_said_until_the_next_update(self):
        w = World(slot="a")
        os.makedirs(w.work)
        with open(os.path.join(w.work, "fell-back"), "w") as f:
            f.write("the slot written by the last update did not come up healthy twice, so this boot is back on slot a as it was\n")
        with mock.patch.dict(os.environ, w.env):
            self.assertIn("back on slot a", self.av.os_release()["fell_back"])
        w.publish("0.9.3")
        state, code, text = self.run_update(w, {"release": "v0.9.3"})
        self.assertEqual(state, "succeeded", text)
        self.assertFalse(os.path.exists(os.path.join(w.work, "fell-back")))

    def test_a_trial_marked_good_is_said_at_once_and_then_asked_no_more(self):
        # The census that said on trial was taken before the health check
        # passed: the minute pass sees the trial end and asks for a hello.
        w = World(slot="b")
        a = self.A()
        with mock.patch.dict(os.environ, w.env):
            with open(w.trialf, "w") as f:
                f.write("prev=a ver=0.9.2\n")
            a.trial_pass()
            self.assertTrue(a.os_trial)
            self.assertFalse(hasattr(a, "said"), "a trial still on is nothing to say")
            os.unlink(w.trialf)
            a.trial_pass()
            self.assertEqual(a.said, "the slot on trial is marked good")
            self.assertIs(a.os_trial, False)
            # Over: the tool is not asked again, whatever it would say.
            del a.said
            with open(w.trialf, "w") as f:
                f.write("prev=a ver=0.9.3\n")
            a.trial_pass()
            self.assertFalse(hasattr(a, "said"))
        # A boot that was never on trial says nothing either.
        b = self.A()
        with mock.patch.dict(os.environ, World(slot="a").env):
            b.trial_pass()
        self.assertIs(b.os_trial, False)
        self.assertFalse(hasattr(b, "said"))

    def test_an_image_that_does_not_match_its_sha256_writes_nothing(self):
        w = World(slot="a")
        w.publish("0.9.1", bad=True)
        state, code, text = self.run_update(w, {"release": "v0.9.1"})
        self.assertEqual((state, code), ("failed", 67), text)
        self.assertIn("aerieos-os-0.9.1.iso: its sha256 does not match", text)
        with open(w.dev["b"], "rb") as f:
            self.assertEqual(f.read(), b"\0" * 4096)
        self.assertFalse(os.path.exists(w.nextf))

    def test_an_image_missing_a_piece_writes_nothing_and_is_closed_again(self):
        w = World(slot="a")
        w.publish("0.9.1", without="initrd")
        a = self.A()
        with mock.patch.dict(os.environ, w.env):
            job = Job()
            state, code = a._apply_os_update(job, {"release": "v0.9.1"})
        self.assertEqual((state, code), ("failed", 66), job.text())
        self.assertIn("the image has no live/initrd", job.text())
        self.assertEqual(a.mounted[:3], ["mount", "-o", "loop,ro,nodev,nosuid,noexec"])
        self.assertEqual(a.unmounted[-1], a.mounted[-1])
        with open(w.dev["b"], "rb") as f:
            self.assertEqual(f.read(), b"\0" * 4096)

    def test_an_offline_machine_takes_the_files_from_a_folder(self):
        w = World(slot="b")
        d, files = w.publish("0.9.2")
        state, code, text = self.run_update(w, {"from": d})
        self.assertEqual((state, code), ("succeeded", 0), text)
        with open(w.dev["a"], "rb") as f:
            self.assertTrue(f.read().startswith(files["root.squashfs"]))
        self.assertEqual(open(w.nextf).read().strip(), "a")
        # Verified with no network, against the root the image was built with.
        self.assertIn("--custom-trusted-root", text)
        state, code, text = self.run_update(w, {"from": os.path.join(w.d, "nowhere")})
        self.assertEqual(state, "failed")
        self.assertIn("is not a folder", text)

    def test_a_folders_file_that_is_no_plain_file_is_never_read(self):
        # A folder may be on a share others write: a link to a device in a
        # file's place would be copied until the disk was full.
        for name in ("aerieos-os-0.9.2.iso", "SHA256SUMS", "aerieos-os-0.9.2.iso.sha256", "aerieos-os-0.9.2.attestation.jsonl"):
            w = World(slot="b")
            d, _files = w.publish("0.9.2")
            os.unlink(os.path.join(d, name))
            os.symlink("/dev/zero", os.path.join(d, name))
            state, code, text = self.run_update(w, {"from": d})
            self.assertEqual(state, "failed", name + text)
            with open(w.dev["a"], "rb") as f:
                self.assertEqual(f.read(), b"\0" * 4096, name)
            self.assertFalse(os.path.exists(os.path.join(w.work, "update")), name)

    def test_a_folders_image_of_no_releases_size_costs_no_kept_version(self):
        # A sparse file says any size: kept versions gave way for it
        # before a byte of it was checked.
        w = World(slot="b")
        d, _files = w.publish("0.9.2")
        with open(os.path.join(d, "aerieos-os-0.9.2.iso"), "r+b") as f:
            f.truncate(self.av.ISO_MOST + 1)
        with mock.patch.object(self.av, "kept_list", return_value=[{"version": "0.9.0"}]), \
                mock.patch.object(self.av, "_drop_kept") as dropped, mock.patch.object(self.av, "write_kept_menu"):
            state, code, text = self.run_update(w, {"from": d})
        self.assertEqual((state, code), ("failed", 66), text)
        self.assertIn("more than such a file is", text)
        dropped.assert_not_called()

    def test_kept_versions_give_way_for_what_comes_out_of_an_image_only_once_it_is_proven(self):
        # Room for the copy alone before the image is held to the signed
        # list, room for the rest after.
        w = World(slot="b")
        d, _files = w.publish("0.9.2")
        asked = []
        real = self.av._room

        def room(where, size, room=self.av.ROOM):
            asked.append(room)
            return real(where, size, room)
        with mock.patch.object(self.av, "_room", side_effect=room):
            state, code, text = self.run_update(w, {"from": d})
        self.assertEqual((state, code), ("succeeded", 0), text)
        self.assertEqual(asked[0], 1)
        self.assertAlmostEqual(sum(asked), self.av.ROOM)
        with open(os.path.join(d, "aerieos-os-0.9.2.iso"), "ab") as f:
            f.write(b"x")
        asked.clear()
        with mock.patch.object(self.av, "_room", side_effect=room):
            state, code, text = self.run_update(w, {"from": d})
        self.assertEqual(state, "failed", text)
        self.assertEqual(asked, [1])

    def test_an_image_whose_name_is_not_its_release_writes_nothing(self):
        # The folder's file name named the version, never read
        # against the image's own release file. (A renamed file is refused
        # by the release's signed list first; this is what an image whose
        # inside says another version than its name meets after it.)
        w = World(slot="b")
        d, _files = w.publish("0.9.3")
        with mock.patch.object(self.av, "release_version", return_value="0.9.2"):
            state, code, text = self.run_update(w, {"from": d})
        self.assertEqual((state, code), ("failed", 69), text)
        self.assertIn("the image's own release says 0.9.2, and its name says 0.9.3", text)

    def test_an_older_version_is_not_taken(self):
        # An update only goes forward; the version before is on the
        # boot menu.
        w = World(slot="b", version="0.9.5")
        d, _files = w.publish("0.9.2")
        state, code, text = self.run_update(w, {"from": d})
        self.assertEqual((state, code), ("failed", 69), text)
        self.assertIn("0.9.2 is older than 0.9.5", text)
        self.assertLess(self.av.version_key("0.9.1-dev.12"), self.av.version_key("0.9.1"))
        self.assertLess(self.av.version_key("0.9.1"), self.av.version_key("0.9.2-dev.3"))

    def test_a_dev_build_is_taken_by_its_tag(self):
        # The dev channel's update names a dev build, v0.9.1-dev.12.
        w = World(slot="a")
        w.publish("0.9.1-dev.12")
        state, code, text = self.run_update(w, {"release": "v0.9.1-dev.12"})
        self.assertEqual((state, code), ("succeeded", 0), text)
        self.assertIn("aerieos-os-0.9.1-dev.12", text)

    def test_what_is_refused(self):
        w = World()
        state, code, text = self.run_update(w, {"release": "latest"})
        self.assertEqual((state, code), ("failed", 64))
        state, code, text = self.run_update(w, {})
        self.assertIn("names a release", text)
        with mock.patch.dict(os.environ, {**w.env, "AERIE_OS_RELEASE": os.path.join(w.d, "none")}):
            state, code = self.A()._apply_os_update(Job(), {"release": "v0.9.1"})
        self.assertEqual(code, 77)


class TheController(unittest.TestCase):
    def test_the_census_keeps_the_image_to_its_shape(self):
        import nodes
        got = nodes._census({"os_image": {"version": "0.9.1<b>", "snapshot": "20261020T000000Z", "built": "2026-10-20T00:00:00Z", "slot": "a", "next": "c",
                                          "next_version": "0.9.2-dev.7<i>", "trial": True, "fell_back": "back on slot a <b>"}})
        self.assertEqual(got["os_image"], {"version": "0.9.1b", "snapshot": "20261020T000000Z", "built": "2026-10-20T00:00:00Z", "slot": "a", "next": "",
                                           "next_version": "0.9.2-dev.7i", "trial": True, "fell_back": "back on slot a b",
                                           "sealed": False, "damaged": False})
        # An agent that does not say which version waits says none.
        self.assertEqual(nodes._census({"os_image": {"version": "0.9.1", "slot": "a", "next": "b"}})["os_image"]["next_version"], "")
        self.assertNotIn("os_image", nodes._census({"os_image": {}}))

    def test_a_written_slot_is_a_restart_on_the_bell_and_no_longer_an_update(self):
        import releasecheck
        releasecheck._latest.update(version="0.9.5", tag="v0.9.5")
        self.addCleanup(lambda: releasecheck._latest.update(version="", tag=""))
        releasecheck.configure(version=lambda: "0.9.0", bare_metal=lambda: True)
        # Nothing written: the update is the news, keyed on its version.
        here = {"version": "0.9.0", "slot": "a", "next": "a", "next_version": ""}
        self.assertEqual(releasecheck.written(here), "")
        self.assertEqual(releasecheck.attention("n_own", here), [{"kind": "release", "id": "n_own", "from": "0.9.0", "to": "0.9.5", "key": "release:0.9.5"}])
        self.assertEqual(releasecheck.attention("n_own"), releasecheck.attention("n_own", here), "an install on another system says the same")
        # The offered version written to the other slot: a restart finishes
        # it, under a key of its own so a dismissed update does not hide it.
        waits = dict(here, next="b", next_version="0.9.5")
        self.assertEqual(releasecheck.written(waits), "0.9.5")
        self.assertEqual(releasecheck.attention("n_own", waits),
                         [{"kind": "release", "id": "n_own", "from": "0.9.0", "to": "0.9.5", "waits": True, "key": "release-restart:0.9.5"}])
        # An older one written and a newer one out: the update is offered still.
        self.assertEqual(releasecheck.attention("n_own", dict(waits, next_version="0.9.3"))[0]["key"], "release:0.9.5")
        # A version the slot names that the next boot is not: nothing waits.
        self.assertEqual(releasecheck.written(dict(waits, next="a")), "")
        # A slot that waits with nothing newer on the channel is said too
        # (a folder's update, a version picked by hand).
        releasecheck._latest.update(version="0.9.0", tag="v0.9.0")
        self.assertEqual(releasecheck.attention("n_own", dict(waits, next_version="0.9.1-dev.7000"))[0]["key"], "release-restart:0.9.1-dev.7000")
        self.assertEqual(releasecheck.attention("n_own", here), [])
        # Never on a container install.
        releasecheck.configure(version=lambda: "0.9.0", bare_metal=lambda: False)
        self.assertEqual(releasecheck.attention("n_own", waits), [])

    def test_the_update_window_applies_once_at_its_hour_and_never_by_default(self):
        import releasecheck
        applied = []
        releasecheck._latest.update(version="0.9.5", tag="v0.9.5")
        self.addCleanup(lambda: releasecheck._latest.update(version="", tag=""))
        self.addCleanup(lambda: releasecheck._applied.update(version=""))
        window = ["", 4]
        releasecheck.configure(version=lambda: "0.9.0", bare_metal=lambda: True, window=lambda: tuple(window), apply=applied.append)
        at = time.mktime(time.localtime()[:3] + (4, 30, 0, 0, 0, -1))
        self.assertEqual(releasecheck.window_pass(at), "", "no window set: nothing by itself")
        window[0] = "daily"
        self.assertEqual(releasecheck.window_pass(at + 3600), "", "an hour later is outside the window")
        self.assertEqual(releasecheck.window_pass(at), "0.9.5")
        self.assertEqual(releasecheck.window_pass(at), "", "one window queues one release once")
        self.assertEqual(applied, ["0.9.5"])
        window[0] = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")[time.localtime(at).tm_wday]
        releasecheck._applied["version"] = ""
        self.assertEqual(releasecheck.window_pass(at), "0.9.5", "the weekday named")
        releasecheck._applied["version"] = ""
        window[0] = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")[(time.localtime(at).tm_wday + 1) % 7]
        self.assertEqual(releasecheck.window_pass(at), "", "another weekday")



class HostIdKept(unittest.TestCase):
    """Each image has its own /etc/hostid: a pool is held to the one that last
    had it, so the machine's is written through /etc's overlay and kept."""

    def setUp(self):
        agent = agentpkg.load("aerieos_agent_hostid")
        self.av = sys.modules[agent.Agent.__module__.rsplit(".", 1)[0] + ".osimage"]

    def test_it_is_written_through_the_overlay_once(self):
        with tempfile.TemporaryDirectory() as d:
            work, hostid = os.path.join(d, "work"), os.path.join(d, "hostid")
            os.makedirs(os.path.join(work, "etc", "upper"))
            with open(hostid, "wb") as f:
                f.write(b"\xcd\x65\x63\x3e")
            before = os.stat(hostid).st_ino
            with mock.patch.dict(os.environ, {"AERIE_OS_WORK": work, "AERIE_HOSTID": hostid}):
                self.av.pin_hostid()
                self.assertNotEqual(os.stat(hostid).st_ino, before, "written, which is what copies it up")
                with open(hostid, "rb") as f:
                    self.assertEqual(f.read(), b"\xcd\x65\x63\x3e")
                # ...and once the overlay holds it, never again.
                with open(os.path.join(work, "etc", "upper", "hostid"), "wb") as f:
                    f.write(b"kept")
                again = os.stat(hostid).st_ino
                self.av.pin_hostid()
                self.assertEqual(os.stat(hostid).st_ino, again)

    def test_nothing_where_there_is_no_overlay(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"AERIE_OS_WORK": os.path.join(d, "none"), "AERIE_HOSTID": os.path.join(d, "hostid")}):
            self.av.pin_hostid()
            self.assertFalse(os.path.exists(os.path.join(d, "hostid")))

    def test_the_image_imports_its_own_pools_by_force(self):
        conf = os.path.join(os.path.dirname(__file__), "..", "..", "..", "image", "mkosi.extra", "usr", "lib", "systemd", "system", "zfs-import-cache.service.d", "60-aerieos.conf")
        with open(conf, encoding="utf-8") as f:
            self.assertIn("-aN -f", f.read())


if __name__ == "__main__":
    unittest.main()
