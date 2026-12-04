"""A prepared configuration's first boot: the stick's root
step takes aerieos/firstboot.json off the ESP, sets the hostname and the
time zone, hands the rest over under /run and blanks the file in place; the
controller then makes the owner from a password hash and the people by name
with their SMB hashes, skips the setup page when asked, keeps the shares,
pools, array and apps as waiting, and keeps no hash in what it writes."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
TAKE = os.path.join(ROOT, "image", "mkosi.extra", "usr", "lib", "aerieos-os", "firstboot-take")
import firstboot  # noqa: E402
import settings  # noqa: E402
import users  # noqa: E402

NT = "8846F7EAEE8FB117AD06BDD830B7586C"
CFG = {"format": 1, "first_run": "skip", "hold_first_start": True, "machine": {"hostname": "tower", "timezone": "Europe/Berlin", "network": "dhcp"},
       "owner": {"name": "boss", "password_hash": users.hash_password("correct horse", iterations=1000)},
       "people": [{"name": "ann", "role": "admin", "smb_nt": NT}, {"name": "bad name!", "role": "user"}],
       "shares": [{"name": "media", "purpose": "array"}], "array": {"disks": [{"serial": "WD-1"}]}}


def wj(p, d):
    Path(p).write_text(json.dumps(d))


class Met(unittest.TestCase):
    def test_the_waits_the_machine_has_met_move_to_done(self):
        # The From the stick section kept saying the array and the
        # shares were waiting after both had landed.
        import firstboot
        waiting = [{"what": "shares", "said": "a share is served once they are adopted", "count": 2},
                   {"what": "array", "said": "adopted on This machine", "count": 1},
                   {"what": "pools", "said": "adopted on This machine", "count": 1}]
        rep = {"adopted": {"mounts": [{"where": "/mnt/disk1", "mounted": True}, {"where": "/mnt/disk2", "mounted": True},
                                      {"where": "/mnt/cache", "mounted": False}]}, "shares": []}
        still, done = firstboot.met(waiting, [{"what": "accounts", "said": "admin"}], rep)
        self.assertEqual([w["what"] for w in still], ["shares", "pools"])
        self.assertEqual(done[-1], {"what": "array", "said": "adopted: 2 data disks mounted", "count": 1})
        rep["shares"] = [{"name": "media"}, {"name": "backups"}]
        rep["adopted"]["mounts"][2]["mounted"] = True
        still, done = firstboot.met(waiting, [], rep)
        self.assertEqual(still, [])
        self.assertEqual([(d["what"], d["said"]) for d in done], [("shares", "2 served"), ("array", "adopted: 2 data disks mounted"), ("pools", "adopted: 1 mounted")])
        # Nothing reported: nothing moves.
        self.assertEqual(firstboot.met(waiting, [], None), (waiting, []))


class Take(unittest.TestCase):
    def test_the_root_step_takes_it_off_the_stick_and_blanks_it_in_place(self):
        with tempfile.TemporaryDirectory() as d:
            esp = Path(d, "esp", "aerieos"); esp.mkdir(parents=True)
            f = esp / "firstboot.json"
            body = b"AERIE-FIRSTBOOT-1\n" + json.dumps(CFG).encode() + b"\n"
            f.write_bytes(body + b" " * (65535 - len(body)) + b"\n")
            run = Path(d, "run")
            r = subprocess.run([sys.executable, TAKE], capture_output=True, text=True, check=False,
                               env=dict(os.environ, AERIE_ESP=str(Path(d, "esp")), AERIE_OS_RUN=str(run), AERIE_OS_WORK=str(run),
                                        AERIE_CONTROLLER_ENV=str(Path(d, "none")), PATH=d))
            self.assertEqual(r.returncode, 0, r.stderr)
            got = f.read_bytes()
            self.assertEqual(len(got), 65536, "its size kept, for the next write to find")
            self.assertTrue(got.startswith(b"AERIE-FIRSTBOOT-1\n") and not got[18:].strip(), "blanked: no hash left on the stick")
            handed = json.loads((run / "firstboot" / "firstboot.json").read_text())
            self.assertEqual(handed["config"]["owner"]["name"], "boss")
            self.assertIn("hostname", handed["machine"], "the machine's part is tried, and what it said kept")
            self.assertEqual(oct((run / "firstboot" / "firstboot.json").stat().st_mode & 0o777), "0o600")
            # A blank file is a plain stick: nothing handed over.
            shutil.rmtree(run)
            subprocess.run([sys.executable, TAKE], env=dict(os.environ, AERIE_ESP=str(Path(d, "esp")), AERIE_OS_RUN=str(run), AERIE_OS_WORK=str(run), PATH=d), check=False)
            self.assertFalse(run.exists())


    def test_the_hostname_and_time_zone_are_set_without_the_bus(self):
        # 2 Nov, the first boot of 0.9.0-dev.4809 in a VM: hostnamectl and
        # timedatectl answered 'Failed to connect to system scope bus', since
        # aerieos-os-env.service runs before D-Bus; the files are written
        # as those tools write them.
        with tempfile.TemporaryDirectory() as d:
            esp = Path(d, "esp", "aerieos"); esp.mkdir(parents=True)
            (esp / "firstboot.json").write_bytes(b"AERIE-FIRSTBOOT-1\n" + json.dumps(CFG).encode() + b"\n")
            etc = Path(d, "etc"); etc.mkdir()
            zi = Path(d, "zoneinfo", "Europe"); zi.mkdir(parents=True); (zi / "Berlin").write_bytes(b"TZif")
            khost = Path(d, "khost"); khost.write_text("localhost")
            run = Path(d, "run")
            r = subprocess.run([sys.executable, TAKE], capture_output=True, text=True, check=False,
                               env=dict(os.environ, AERIE_ESP=str(Path(d, "esp")), AERIE_OS_RUN=str(run), AERIE_OS_WORK=str(run), AERIE_CONTROLLER_ENV=str(Path(d, "none")),
                                        AERIE_ETC=str(etc), AERIE_ZONEINFO=str(Path(d, "zoneinfo")), AERIE_KERNEL_HOSTNAME=str(khost), PATH=d))
            self.assertEqual(r.returncode, 0, r.stderr)
            handed = json.loads((run / "firstboot" / "firstboot.json").read_text())
            self.assertEqual(handed["machine"], {"hostname": "applied", "timezone": "applied"}, handed)
            self.assertEqual((etc / "hostname").read_text(), "tower\n")
            self.assertEqual(khost.read_text(), "tower")
            self.assertEqual(os.readlink(etc / "localtime"), str(Path(d, "zoneinfo", "Europe", "Berlin")))
            self.assertEqual((etc / "timezone").read_text(), "Europe/Berlin\n")

    def test_each_shares_places_start_as_the_old_system_had_them(self):
        # A share that wrote to a pool and moved later lands on
        # the pool and moves to the array or its second pool; prefer the
        # other way; one kept on a pool stays; the rest land on the array.
        import firstboot
        cfg = {"shares": [{"name": "TV Shows", "cache": "yes", "pool": "cache"}, {"name": "backups", "cache": "no"},
                          {"name": "appdata", "cache": "only", "pool": "cache"}, {"name": "isos", "cache": "prefer", "pool": "fast"},
                          {"name": "elsewhere", "cache": "yes", "pool": "gone"}, {"name": "scratch", "cache": "yes", "pool": "fast", "pool2": "cache"}],
               "sharing": {"mover": "40 3 * * *"}}
        self.assertEqual(firstboot.mover_moves(["cache", "fast"], cfg), [
            {"share": "TV Shows", "land": "cache", "from": "cache", "to": "array"}, {"share": "backups", "land": "array", "from": "", "to": ""},
            {"share": "appdata", "land": "cache", "from": "", "to": ""}, {"share": "isos", "land": "fast", "from": "array", "to": "fast"},
            {"share": "elsewhere", "land": "array", "from": "", "to": ""}, {"share": "scratch", "land": "fast", "from": "fast", "to": "cache"}])
        self.assertEqual((firstboot.mover_cron(cfg), firstboot._cron_words("40 3 * * *")), ("40 3 * * *", "daily at 3:40"))
        self.assertEqual(firstboot.mover_cron({"sharing": {"mover": "40 3 * * *; reboot"}}), "")

    def test_kernel_arguments_and_features_from_the_machine_it_replaces(self):
        # CPUs kept for VMs and devices held for them, as the
        # old machine booted, from the next restart; the IOMMU turned on
        # with the node. An argument outside the list is said, not set.
        with tempfile.TemporaryDirectory() as d:
            esp = Path(d, "esp", "aerieos"); esp.mkdir(parents=True)
            cfg = {"format": 1, "machine": {"kernel_args": ["isolcpus=2-5", "pcie_acs_override=downstream,multifunction", "init=/bin/sh"],
                                            "features": ["iommu", "vmhost", "warpdrive"]}}
            (esp / "firstboot.json").write_bytes(b"AERIE-FIRSTBOOT-1\n" + json.dumps(cfg).encode() + b"\n")
            slot = Path(d, "slot"); slot.write_text(f"echo \"$@\" >> {d}/slot.said\n")
            feats = Path(d, "lib", "features")
            run = Path(d, "run")
            r = subprocess.run([sys.executable, TAKE], capture_output=True, text=True, check=False,
                               env=dict(os.environ, AERIE_ESP=str(Path(d, "esp")), AERIE_OS_RUN=str(run), AERIE_OS_WORK=str(run), AERIE_CONTROLLER_ENV=str(Path(d, "none")),
                                        AERIE_OS_SLOT_TOOL=str(slot), AERIE_OS_FEATURES=str(feats)))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(Path(d, "slot.said").read_text(), "args isolcpus=2-5 pcie_acs_override=downstream,multifunction\n")
            self.assertEqual(feats.read_text(), "iommu\nvmhost\n")
            handed = json.loads((run / "firstboot" / "firstboot.json").read_text())["machine"]
            self.assertIn("from the next restart", handed["kernel_args"])
            self.assertIn("left out", handed["kernel_args"])
            self.assertIn("iommu, vmhost", handed["features"])

    def test_a_static_address_becomes_the_sticks_own_network_settings(self):
        # The configuration's network written into the stick's
        # aerieos.env in its 4 KiB, for every boot's network step, and into
        # this boot's /run file; a stick that names an address keeps its own.
        def boot(net, env_lines=""):
            with tempfile.TemporaryDirectory() as d:
                esp = Path(d, "esp"); (esp / "aerieos").mkdir(parents=True)
                head = "# aerieos.env AERIE-STICK-ENV-1: x\n" + env_lines
                (esp / "aerieos.env").write_bytes(head.encode() + b" " * (4095 - len(head)) + b"\n")
                cfg = dict(CFG, machine={"hostname": "", "network": net})
                body = b"AERIE-FIRSTBOOT-1\n" + json.dumps(cfg).encode() + b"\n"
                (esp / "aerieos" / "firstboot.json").write_bytes(body + b" " * (65535 - len(body)) + b"\n")
                run = Path(d, "run")
                r = subprocess.run([sys.executable, TAKE], capture_output=True, text=True, check=False,
                                   env=dict(os.environ, AERIE_ESP=str(esp), AERIE_OS_RUN=str(run), AERIE_OS_WORK=str(run), AERIE_CONTROLLER_ENV=str(Path(d, "none")), PATH=d))
                self.assertEqual(r.returncode, 0, r.stderr)
                env = (esp / "aerieos.env").read_bytes()
                self.assertEqual(len(env), 4096, "its size kept")
                net_run = run / "net"
                handed = json.loads((run / "firstboot" / "firstboot.json").read_text())
                return ([x for x in env.decode().splitlines() if x.startswith("AERIE_")],
                        net_run.read_text() if net_run.exists() else "", handed["machine"].get("network"))
        lines, run_net, said = boot({"interface": "eth0", "address": "192.0.2.20", "netmask": "255.255.255.0", "gateway": "192.0.2.1", "dns": ["1.1.1.1", "9.9.9.9"]})
        self.assertEqual(lines, ["AERIE_NET_ADDRESS=192.0.2.20", "AERIE_NET_MASK=255.255.255.0", "AERIE_NET_GATEWAY=192.0.2.1", "AERIE_NET_DNS=1.1.1.1,9.9.9.9"])
        self.assertEqual(run_net.splitlines(), lines, "this boot's network step applies it too")
        self.assertEqual(said, "applied")
        lines, run_net, said = boot({"address": "192.0.2.20"}, "AERIE_NET_ADDRESS=192.0.2.9\n")
        self.assertEqual(lines, ["AERIE_NET_ADDRESS=192.0.2.9"])
        self.assertIn("own AERIE_NET_ADDRESS kept", said)
        self.assertEqual(boot("dhcp")[0], [])
        self.assertEqual(boot("dhcp")[2], None, "DHCP is nothing to say")
        lines, _, said = boot({"address": "192.0.2.20", "gateway": "router; rm -rf /"})
        self.assertEqual(lines, [])
        self.assertIn("is not an address: DHCP stands", said)

    def test_the_sticks_mirror_is_handed_over_at_every_boot(self):
        # A filled catalog-mirror.bin is copied out for the
        # controller, the stick left as it is; a blank one hands nothing.
        with tempfile.TemporaryDirectory() as d:
            esp = Path(d, "esp", "aerieos"); esp.mkdir(parents=True)
            data = b"\x1f\x8b mirror bytes"
            f = esp / "catalog-mirror.bin"
            head = b"BB-MIRROR-1\n" + f"{len(data):012d}\n".encode()
            f.write_bytes(head + data + b" " * 100 + b"\n")
            run = Path(d, "run")
            env = dict(os.environ, AERIE_ESP=str(Path(d, "esp")), AERIE_OS_RUN=str(run), AERIE_OS_WORK=str(run), AERIE_CONTROLLER_ENV=str(Path(d, "none")), PATH=d)
            r = subprocess.run([sys.executable, TAKE], capture_output=True, text=True, check=False, env=env)
            self.assertEqual(r.returncode, 0, r.stderr)
            got = run / "firstboot" / "catalog-mirror.tar.gz"
            self.assertEqual(got.read_bytes(), data)
            self.assertEqual(oct(got.stat().st_mode & 0o777), "0o600")
            self.assertTrue(f.read_bytes().startswith(head + data), "the stick keeps it")
            shutil.rmtree(run)
            f.write_bytes(b"BB-MIRROR-1\n000000000000\n" + b" " * 100 + b"\n")
            subprocess.run([sys.executable, TAKE], env=env, check=False, capture_output=True)
            self.assertFalse((run / "firstboot" / "catalog-mirror.tar.gz").exists())


class Apply(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        saved = (users.STATE if hasattr(users, "STATE") else None, settings.FILE, settings.write_json)
        users.configure(state=self.tmp, write_json=wj)
        settings.configure(write_json=wj, state=self.tmp)
        self.addCleanup(lambda: (setattr(settings, "FILE", saved[1]), setattr(settings, "write_json", saved[2])))
        self.holds = []
        firstboot.configure(state=self.tmp, write_json_fn=wj, users_mod=users, settings_mod=settings,
                            hold_first_fn=lambda: self.holds.append(1))
        self.handed = self.tmp / "handed.json"
        self.handed.write_text(json.dumps({"config": CFG, "machine": {"hostname": "applied", "timezone": "'Mars/Base' is not a time zone here"}}))

    def test_the_owner_and_the_people_are_made_and_the_setup_page_skipped(self):
        settings.set_many({"setup_done": False})
        r = firstboot.apply(self.handed)
        d = users.load()["users"]
        self.assertEqual(d["boss"]["role"], "owner")
        self.assertTrue(users.check_password(d["boss"]["password"], "correct horse"))
        self.assertEqual((d["ann"]["role"], d["ann"]["password"], d["ann"]["smb_nt"]), ("admin", "", NT))
        self.assertFalse(users.check_password(d["ann"]["password"], ""), "no password: the owner sets one")
        self.assertNotIn("bad name!", d)
        self.assertTrue(settings.get("setup_done"))
        self.assertFalse(self.handed.exists(), "the handed file goes")
        whats = lambda k: [x["what"] for x in r[k]]  # noqa: E731
        self.assertEqual(whats("done"), ["hostname", "accounts", "first run", "first start"])
        self.assertEqual(self.holds, [1], "the first start held on the disks")
        self.assertEqual(whats("waiting"), ["shares", "array"])
        self.assertIn("timezone", whats("failed"))
        kept = (self.tmp / "firstboot.json").read_text()
        self.assertNotIn("pbkdf2", kept)
        self.assertNotIn(NT, kept)
        self.assertEqual(firstboot.view()["waiting"][0]["what"], "shares")

    def test_the_old_systems_people_leave_the_controller_fresh_for_a_move(self):
        # Accounts the stick made from the old system's share users (no
        # password, never signed in) are not in use; a move may still land.
        firstboot.apply(str(self.handed))
        self.assertGreater(len(users.all_users()), 1, "the plan's people are made")
        self.assertEqual(users.accounts_in_use(), 1, "the owner alone is in use")
        d = users.load()
        other = next(n for n, u in d["users"].items() if u.get("role") != "owner")
        d["users"][other]["seen"] = 1
        users._save(d)
        self.assertEqual(users.accounts_in_use(), 2, "one that has signed in is")

    def test_it_never_makes_an_owner_on_a_store_that_has_one(self):
        users.claim("first", "a long password")
        r = firstboot.apply(self.handed)
        self.assertIn("accounts", [x["what"] for x in r["failed"]])
        self.assertNotIn("boss", users.load()["users"])

    def test_a_plan_that_names_disks_keeps_the_setup_page_which_walks_them(self):
        settings.set_many({"setup_done": False})
        wj(self.handed, {**json.loads(self.handed.read_text()),
                         "config": {**CFG, "array": {"disks": [{"slot": "disk1", "id": "WD_1", "fs": "xfs"}]}}})
        r = firstboot.apply(self.handed)
        self.assertEqual(users.load()["users"]["boss"]["role"], "owner", "the owner is still made")
        self.assertFalse(settings.get("setup_done"))
        self.assertNotIn("first run", [x["what"] for x in r["done"]])

    def test_no_password_leaves_the_owner_to_the_first_run_page(self):
        cfg = dict(CFG, owner={"name": "boss"})
        self.handed.write_text(json.dumps({"config": cfg, "machine": {}}))
        r = firstboot.apply(self.handed)
        self.assertEqual(users.load()["users"], {})
        self.assertIn("accounts", [x["what"] for x in r["waiting"]])
        self.assertIsNone(firstboot.apply(self.handed), "once")
        # Its people are kept for this account alone until the owner
        # is made, then made with their SMB passwords, and the file goes.
        kept = self.tmp / "firstboot-people.json"
        self.assertEqual(oct(kept.stat().st_mode & 0o777), "0o600")
        users.claim("boss", "a long password")
        firstboot.people_after_claim()
        d = users.load()["users"]
        self.assertEqual((d["ann"]["role"], d["ann"]["smb_nt"]), ("admin", NT))
        self.assertFalse(kept.exists())
        self.assertIn("accounts", [x["what"] for x in firstboot.view()["done"]])
        self.assertNotIn("accounts", [x["what"] for x in firstboot.view()["waiting"]])


if __name__ == "__main__":
    unittest.main()
