"""The VM manager: the OS asked for in words found in the catalog, a
person's OS refused to a session, the project's limits and the node's room
said in one sentence, a create recorded and queued as its node's vm job, the
job's end landing on the record; and the agent building its commands from its
own table, reading a publisher's checksum file, and refusing anything outside
the shapes it takes."""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import vms  # noqa: E402

KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGJ0ZXN0a2V5Zm9ydGhldm1tYW5hZ2VydGVzdHMx test"


class Fake:
    def __init__(self):
        self.jobs = []
        self.audits = []
        self.caps = {"count": 4, "vcpus": 8, "mem_mb": 16384, "disk_gb": 200}
        self.nodes = {"n1": {"id": "n1", "name": "box", "kind": "agent", "state": "online", "live": True,
                             "reported": {"arch": "x86_64", "mem_mb": 16384, "vm_pool": {"free_mb": 200 * 1024},
                                          "features": {"vmhost": {"installed": True, "kvm": True}}, "vms": []}}}

    def job_add(self, by, placement, type_, spec, project=""):
        self.jobs.append((placement, type_, spec, project))
        return {"ok": True, "job": f"j{len(self.jobs)}"}


class Controller(unittest.TestCase):
    def setUp(self):
        self.f = Fake()
        vms.configure(state=tempfile.mkdtemp(), write_json=lambda p, d: p.write_text(json.dumps(d)),
                      node=lambda nid: self.f.nodes.get(nid), node_list=lambda: list(self.f.nodes.values()),
                      job_add=self.f.job_add, audit=lambda *a: self.f.audits.append(a),
                      prefs_get=lambda p: {"vm_caps": self.f.caps})

    def new(self, **kw):
        return vms.create("user:test", "web", {"name": "db", "os": "debian 13", "keys": [KEY], **kw}, ["n1"])

    def test_a_vm_may_belong_to_the_machine_rather_than_a_project(self):
        # Keyed under the machine's own name, on any VM host a
        # person may use, listed by that name and by no project's.
        r = vms.create("user:test", vms.MACHINE, {"name": "ha", "os": "debian 13", "keys": [KEY]}, ["n1"])
        self.assertNotIn("error", r, r)
        self.assertEqual([v["key"] for v in vms.view([vms.MACHINE])], ["machine/ha"])
        self.assertEqual(vms.view(["web"]), [])

    def test_a_vm_s_hardware_is_checked_before_its_node_sees_it(self):
        # A thread another VM is pinned to is refused unless shared, a
        # memory ceiling under its start is refused (none is its start), the
        # shared folder is the project's own, and a device is an
        # administrator's.
        self.f.nodes["n1"]["reported"]["vms"] = [{"name": "bbvm-web-a", "hw": {"cpuset": [2, 3]}}]
        hw, why = vms.hardware({"hw": {"cpuset": [3, 4]}}, "web", "n1", False, 2048)
        self.assertIsNone(hw)
        self.assertIn("bbvm-web-a is pinned", why)
        self.assertEqual(vms.hardware({"hw": {"cpuset": [3, 4]}}, "web", "n1", False, 2048, but="bbvm-web-a")[0]["cpuset"], [3, 4])
        self.assertEqual(vms.hardware({"hw": {"cpuset": [4, 3], "share_cpus": True}}, "web", "n1", False, 2048)[0]["cpuset"], [3, 4])
        self.assertIn("under what it starts", vms.hardware({"hw": {"mem_max_mb": 1024}}, "web", "n1", False, 2048)[1])
        self.assertEqual(vms.hardware({"hw": {"mem_max_mb": 0}}, "web", "n1", False, 2048)[0]["mem_max_mb"], 2048)
        sh = vms.hardware({"hw": {"share": {"path": "data/in", "ro": True}}}, "web", "n1", False, 2048)[0]["share"]
        self.assertEqual(sh, {"path": "/workspace/web/data/in", "tag": "project", "ro": True})
        self.assertIn("inside the space", vms.hardware({"hw": {"share": {"path": "../api"}}}, "web", "n1", False, 2048)[1])
        dev = {"devices": [{"type": "usb", "vendor": "046d", "product": "c52b"}]}
        self.assertIn("administrator", vms.hardware({"hw": dev}, "web", "n1", False, 2048)[1])
        self.assertEqual(vms.hardware({"hw": dev}, "web", "n1", True, 2048)[0]["devices"], dev["devices"])
        self.assertIn("administrator", vms.vbios("user:test", {"node": "n1", "addr": "0000:01:00.0"}, False)["error"])
        import base64
        self.f.nodes["n1"]["reported"]["features"]["vmhost"]["installed"] = True
        self.assertIn("not a vBIOS", vms.vbios("user:test", {"node": "n1", "addr": "0000:01:00.0",
                                                            "rom": base64.b64encode(b"MZ" + b"\0" * 4000).decode()}, True).get("error", ""))
        ok = vms.vbios("user:test", {"node": "n1", "addr": "0000:01:00.0", "rom": base64.b64encode(b"\x55\xaa" + b"\0" * 4000).decode()}, True)
        self.assertTrue(ok.get("ok"), ok)
        self.assertTrue(self.f.jobs[-1][2]["rom"])
        # The LAN is a person's: a session's own VM stays behind its
        # project's firewall.
        self.assertIn("a person's", vms.hardware({"hw": {"net": "lan"}}, "web", "n1", False, 2048, person=False)[1])
        self.assertEqual(vms.hardware({"hw": {"net": "project"}}, "web", "n1", False, 2048, person=False)[0], {"net": "project"})
        # A bridge or a libvirt network by name is a person's too, and the
        # model and MAC are checked.
        self.assertIn("a person's", vms.hardware({"hw": {"net": "br:virbr0"}}, "web", "n1", False, 2048, person=False)[1])
        got = vms.hardware({"hw": {"net": "net:default", "model": "e1000", "mac": "52:54:00:AA:bb:cc"}}, "web", "n1", False, 2048)[0]
        self.assertEqual(got, {"net": "net:default", "model": "e1000", "mac": "52:54:00:aa:bb:cc"})
        self.assertIn("bridge on the host", vms.hardware({"hw": {"net": "net:bbvm-other"}}, "web", "n1", False, 2048)[1])
        self.assertIn("model", vms.hardware({"hw": {"model": "ne2000"}}, "web", "n1", False, 2048)[1])
        self.assertIn("multicast", vms.hardware({"hw": {"mac": "01:00:5e:00:00:01"}}, "web", "n1", False, 2048)[1])
        r = self.new(hw={"cpuset": [0, 1], "net": "lan"}, autostart=True)
        self.assertTrue(r.get("ok"), r)
        spec = self.f.jobs[-1][2]
        self.assertEqual((spec["hw"], spec["autostart"]), ({"cpuset": [0, 1], "net": "lan"}, True))

    def test_a_usb_device_is_given_to_a_vm_and_taken_back(self):
        # Named as the node's census names it; an administrator's;
        # refused for one the host uses, one not here, and one another VM
        # here holds; a take names what the VM holds, plugged in or not.
        r = self.new()
        self.assertTrue(r.get("ok"), r)
        vms.vm_done({"node": "n1", "spec": {"action": "create", "domain": "bbvm-web-db"}, "error": ""}, "succeeded")
        stick = {"vendor": "0x0781", "product": "0x5583", "name": "SanDisk Ultra Fit", "serial": "4C53", "port": "1-3", "bus": 1, "use": []}
        boot = {"vendor": "0x0781", "product": "0x5583", "name": "SanDisk Ultra Fit", "serial": "BOOT", "port": "1-4", "bus": 1,
                "use": ["the host boots from it (sda1 is /)"]}
        mouse = {"vendor": "0x046d", "product": "0xc52b", "name": "Receiver", "serial": "", "port": "1-5", "bus": 1, "use": []}
        self.f.nodes["n1"]["reported"]["vm_host"] = {"usb": [stick, boot, mouse], "pci": [], "cpus": [], "iommu": False}
        self.f.nodes["n1"]["reported"]["vms"] = [{"name": "bbvm-web-db", "state": "running", "usb": []},
                                                 {"name": "bbvm-web-other", "state": "stopped", "usb": [{"vendor": "0x046d", "product": "0xc52b", "serial": "", "port": "1-5"}]}]
        act = lambda a, usb, admin=True: vms.act("user:t", "web", "db", a, {"usb": usb, "_admin": admin})  # noqa: E731
        self.assertIn("administrator", act("usb-give", stick, admin=False)["error"])
        self.assertIn("vendor and product", act("usb-give", {"vendor": "0781"})["error"])
        self.assertIn("boots from it", act("usb-give", {"vendor": "0x0781", "product": "0x5583", "serial": "BOOT"})["error"])
        self.assertIn("not plugged into box", act("usb-give", {"vendor": "0x1234", "product": "0x5678"})["error"])
        self.assertIn("take it back", act("usb-give", {"vendor": "0x046d", "product": "0xc52b", "port": "1-5"})["error"])
        r = act("usb-give", {"vendor": "0x0781", "product": "0x5583", "serial": "4C53"})
        self.assertTrue(r.get("ok"), r)
        spec = self.f.jobs[-1][2]
        self.assertEqual((spec["action"], spec["usb"]["serial"], spec["usb"]["port"], spec["usb"]["name"]),
                         ("usb-give", "4C53", "1-3", "SanDisk Ultra Fit"))
        self.assertEqual(self.f.audits[-1][1], "vm-usb-give")
        self.assertIn("does not hold", act("usb-take", {"vendor": "0x1234", "product": "0x5678"})["error"])
        self.f.nodes["n1"]["reported"]["vms"][0]["usb"] = [{"vendor": "0x0781", "product": "0x5583", "serial": "4C53", "port": "1-3", "name": "SanDisk Ultra Fit"}]
        self.f.nodes["n1"]["reported"]["vm_host"]["usb"] = [boot]      # pulled out: still taken back by name
        r = act("usb-take", {"vendor": "0x0781", "product": "0x5583", "serial": "4C53"})
        self.assertTrue(r.get("ok"), r)
        self.assertEqual(self.f.jobs[-1][2]["action"], "usb-take")
        # The view names what each VM holds.
        row = next(v for v in vms.view(["web"]) if v["name"] == "db")
        self.assertEqual(row["usb"][0]["name"], "SanDisk Ultra Fit")

    def test_a_refused_job_leaves_the_agent_s_reason_on_the_row(self):
        # The agent's refusal from the job's log, not "exit 64".
        self.new()
        vms.vm_done({"id": "j1", "node": "n1", "spec": {"action": "create", "domain": "bbvm-web-db"}, "error": "exit 64"}, "failed")
        self.assertEqual(vms.view()[0]["error"], "exit 64", "with no log to read, the code is all there is")
        vms.job_tail = lambda jid: "image: cached\nrefused: /workspace/web/docs is not a folder on this node\n"
        self.addCleanup(setattr, vms, "job_tail", None)
        vms.vm_done({"id": "j1", "node": "n1", "spec": {"action": "create", "domain": "bbvm-web-db"}, "error": "exit 64"}, "failed")
        self.assertEqual(vms.view()[0]["error"], "/workspace/web/docs is not a folder on this node")

    def test_the_os_is_found_however_it_is_said(self):
        for said, want in (("Debian 12", "debian-12"), ("debian", "debian-13"), ("ubuntu-24.04", "ubuntu-24.04"),
                           ("rocky", "rocky-10"), ("Ubuntu 26.04 LTS", "ubuntu-26.04"), ("noble", "ubuntu-24.04"),
                           ("AlmaLinux 9", "almalinux-9"), ("centos stream", "centos-9"), ("arch", "arch-latest"),
                           ("leap 16", "opensuse-16.0"), ("tumbleweed", "opensuse-tumbleweed"), ("gentoo", "gentoo-latest")):
            self.assertEqual((vms.find_os(said)[0] or {}).get("id"), want, said)
        # Images with no BIOS boot partition hang under SeaBIOS.
        for said in ("debian", "gentoo"):
            self.assertEqual(vms.find_os(said)[0].get("boot"), "uefi", said)
        img, why = vms.find_os("debain 13")
        self.assertIsNone(img)
        self.assertIn("nearest: debian-13", why)

    def test_a_person_s_os_is_never_a_session_s(self):
        r = vms.create("session:web", "web", {"name": "w", "os": "windows", "keys": [KEY]}, ["n1"], session=True)
        self.assertIn("a person's to do", r["error"])
        self.assertIn("Ask a person", r["error"])
        self.assertEqual(self.f.jobs, [])

    def test_a_create_is_recorded_and_queued_on_its_node(self):
        r = self.new(vcpus=2, mem_mb=4096)
        self.assertTrue(r.get("ok"), r)
        placement, type_, spec, project = self.f.jobs[0]
        self.assertEqual((placement, type_, project), ({"node": "n1"}, "vm", "web"))
        self.assertEqual((spec["action"], spec["domain"], spec["mem_mb"], spec["subnet"]),
                         ("create", "bbvm-web-db", 4096, "10.232.0.0/24"))
        self.assertTrue(spec["image"]["url"].startswith("https://cloud.debian.org/"))
        self.assertEqual(vms.view()[0]["state"], "making")
        self.assertIn("already", self.new()["error"])

    def test_a_vm_aerieos_did_not_make_is_cloned_into_a_space(self):
        # An administrator's, from a shut-off VM the node lists
        # as not AerieOS's; recorded as making, as New VM's is.
        self.f.nodes["n1"]["reported"]["vms_other"] = [{"name": "Windows 11", "state": "stopped", "vcpus": 4, "mem_mb": 8192},
                                                       {"name": "Ubuntu", "state": "running", "vcpus": 2, "mem_mb": 2048}]
        req = {"node": "n1", "from": "Windows 11", "name": "win11"}
        self.assertIn("administrator", vms.clone("user:t", "web", req)["error"])
        self.assertIn("shut it down", vms.clone("user:t", "web", dict(req, **{"from": "Ubuntu"}), admin=True)["error"])
        self.assertIn("not a VM AerieOS did not make", vms.clone("user:t", "web", dict(req, **{"from": "nope"}), admin=True)["error"])
        r = vms.clone("user:t", "web", req, admin=True)
        self.assertTrue(r.get("ok"), r)
        _p, type_, spec, project = self.f.jobs[-1]
        self.assertEqual((type_, spec["action"], spec["domain"], spec["from"], project), ("vm", "clone", "bbvm-web-win11", "Windows 11", "web"))
        row = vms.view()[0]
        self.assertEqual((row["state"], row["vcpus"], row["mem_mb"], row["cloned_from"]), ("making", 4, 8192, "Windows 11"))
        vms.vm_done({"spec": spec, "node": "n1"}, "succeeded")
        self.assertEqual(vms._load()["vms"]["web/win11"]["state"], "made")
        self.assertIn("already", vms.clone("user:t", "web", req, admin=True)["error"])

    def test_two_projects_names_that_make_one_machine_name_are_refused_on_one_node(self):
        # web's db-x and web-db's x are both bbvm-web-db-x: the second is
        # refused on that node, and every action names its project.
        self.assertTrue(vms.create("user:test", "web", {"name": "db-x", "os": "debian 13", "keys": [KEY]}, ["n1"]).get("ok"))
        r = vms.create("user:test", "web-db", {"name": "x", "os": "debian 13", "keys": [KEY]}, ["n1"])
        self.assertIn("share its machine name (bbvm-web-db-x) with web's db-x", r.get("error", ""), r)
        self.assertEqual(self.f.jobs[0][2]["project"], "web")

    def test_remove_waits_for_a_create_still_going(self):
        # Remove while the create still ran dropped the record and the
        # create then made a VM nobody had; a create that stalled may still
        # be cleared.
        self.assertTrue(self.new().get("ok"))
        jid = vms._load()["vms"]["web/db"]["job"]
        states = {jid: "running"}
        vms.job_get = lambda j, with_log=True: {"id": j, "state": states[j]}
        self.addCleanup(setattr, vms, "job_get", None)
        self.assertIn("still being made", vms.act("user:test", "web", "db", "remove").get("error", ""))
        states[jid] = "failed"
        self.assertNotIn("still being made", vms.act("user:test", "web", "db", "remove").get("error", ""))

    def test_a_report_from_before_a_vm_was_made_is_an_earlier_vms(self):
        # Made again under a name an earlier VM had: the node's report, taken
        # before, describes that one, and its address is nobody's now.
        self.new()
        d = vms._load()
        rec = next(iter(d["vms"].values()))
        rec.update(state="running", made_at=2000)
        vms._save(d)
        self.f.nodes["n1"]["reported"].update(at=1000, vms=[{"name": "bbvm-web-db", "state": "running",
                                                             "ip": "10.232.0.9", "guest": {"hostname": "old"}}])
        row = vms.view()[0]
        self.assertEqual((row["state"], row["ip"], row["guest"]), ("running", "", {}))
        self.f.nodes["n1"]["reported"].update(at=3000, vms=[{"name": "bbvm-web-db", "state": "running", "ip": "10.232.0.12"}])
        self.assertEqual(vms.view()[0]["ip"], "10.232.0.12")

    def test_a_project_keeps_its_network_and_another_gets_its_own(self):
        self.new()
        vms.create("user:test", "api", {"name": "x", "os": "debian", "keys": [KEY]}, ["n1"])
        self.new(name="db2")
        subnets = [j[2]["subnet"] for j in self.f.jobs]
        self.assertEqual(subnets, ["10.232.0.0/24", "10.232.1.0/24", "10.232.0.0/24"])

    def test_the_project_s_limits_and_the_node_s_room_are_said(self):
        self.f.caps = dict(self.f.caps, count=1)
        self.new()
        self.assertIn("may hold 1 VMs in all", self.new(name="b")["error"])
        self.f.caps = dict(self.f.caps, count=4, disk_gb=4000)
        self.assertIn("less than the 2048 MB it keeps", self.new(name="c", mem_mb=14000)["error"])
        self.assertIn("less than the 10 GB it keeps", self.new(name="d", disk_gb=195)["error"])

    def test_made_a_node_it_carries_enroll_node_s_script_and_goes_with_it(self):
        made, retired, marked = [], [], []
        vms.enroll_script = lambda by, req: made.append(req) or {"id": "n_vm", "script": "#!/usr/bin/env bash\n# AerieOS: enroll x"}
        vms.node_retire = lambda by, nid: retired.append(nid)
        vms.node_mark = lambda nid, host: marked.append((nid, host))
        try:
            r = self.new(node_agent=True, ctl="http://192.168.1.77:7680")
            self.assertTrue(r.get("ok"), r)
            self.assertEqual((made[0]["system"], made[0]["controller"], made[0]["sessions"]), ("debian", "http://192.168.1.77:7680", True))
            self.assertTrue(self.f.jobs[-1][2]["enroll"].startswith("#!/usr/bin/env bash\n# AerieOS: enroll"))
            self.assertEqual(marked, [("n_vm", "n1")])
            # Its own account is not the sessions', which cloud-init would give sudo.
            self.assertEqual(self.f.jobs[-1][2]["user"], "admin")
            self.assertIn("something else", self.new(name="n2", node_agent=True, user="builder")["error"])
            vms.vm_done({"node": "n1", "spec": {"action": "remove", "domain": "bbvm-web-db"}}, "succeeded")
            self.assertEqual(retired, ["n_vm"])
        finally:
            vms.enroll_script = vms.node_retire = vms.node_mark = None

    def test_a_vm_refused_makes_no_node_row_to_stand_in_the_way(self):
        # A create past the cap minted the node's enroll row first, and the
        # next try was refused by that row's name.
        made, dropped = [], []
        vms.enroll_script = lambda by, req: made.append(req) or {"id": "n_vm", "script": "#!/usr/bin/env bash\n# AerieOS: enroll x"}
        vms.node_discard = lambda by, nid: dropped.append(nid)
        try:
            self.f.caps = dict(self.f.caps, count=1)
            self.new()
            self.assertIn("may hold 1 VMs", self.new(name="b", node_agent=True)["error"])
            self.assertEqual(made, [])
            # ...and one refused by the node after its row was made takes it off.
            self.f.caps = dict(self.f.caps, count=4)
            self.f.job_add = lambda *a, **k: {"error": "the node is offline"}
            vms.configure(state=vms.STATE, write_json=vms.write_json, node=vms.node, node_list=vms.node_list,
                          job_add=self.f.job_add, audit=vms.audit, prefs_get=vms.prefs_get,
                          enroll_script=vms.enroll_script, node_discard=vms.node_discard)
            self.assertIn("offline", self.new(name="c", node_agent=True)["error"])
            self.assertEqual(dropped, ["n_vm"])
        finally:
            vms.enroll_script = vms.node_discard = None

    def test_from_an_installer(self):
        # A person's VM from an ISO on the node, with further disks, a
        # MAC and a screen password; never a session's, never a node.
        self.f.nodes["n1"]["reported"]["vm_isos"] = [{"name": "ubuntu-26.04-live-server-amd64.iso", "mb": 3100}]
        r = self.new(os="", iso="ubuntu-26.04-live-server-amd64.iso", keys=[], disks=[20], mac="52:54:00:aa:bb:cc",
                     console_password="pw", boot="uefi")
        self.assertTrue(r.get("ok"), r)
        spec = self.f.jobs[-1][2]
        self.assertEqual((spec["installer"], spec["disks"], spec["mac"], spec["boot"]),
                         ({"iso": "ubuntu-26.04-live-server-amd64.iso"}, [20], "52:54:00:aa:bb:cc", "uefi"))
        self.assertNotIn("image", spec)
        self.assertIn("not on box", self.new(name="b", os="", iso="other.iso", keys=[])["error"])
        self.assertIn("a person's", vms.create("session:web", "web", {"name": "c", "iso": "ubuntu-26.04-live-server-amd64.iso"},
                                                ["n1"], session=True)["error"])
        self.assertIn("MAC", self.new(name="d", mac="01:00:5e:00:00:01")["error"])
        self.assertIn("eight", self.new(name="e", console_password="far-too-long")["error"])

    def test_an_iso_is_fetched_against_its_sha256(self):
        r = vms.iso("user:test", "iso-add", {"node": "n1", "url": "https://releases.example/ubuntu.iso", "sha256": "a" * 64})
        self.assertTrue(r.get("ok"), r)
        self.assertEqual(self.f.jobs[-1][2]["iso"], {"name": "ubuntu.iso", "url": "https://releases.example/ubuntu.iso", "sha256": "a" * 64})
        self.assertIn("SHA-256", vms.iso("user:test", "iso-add", {"node": "n1", "url": "https://x/y.iso"})["error"])
        self.assertIn("https", vms.iso("user:test", "iso-add", {"node": "n1", "url": "http://x/y.iso", "sha256": "a" * 64})["error"])

    def test_an_uploaded_iso_is_spooled_hashed_and_fetched_by_its_job_alone(self):
        import hashlib
        import io
        body = b"\x00" * 4096
        r = vms.iso_upload("user:test", io.BytesIO(body), len(body), "n1", "own.iso")
        self.assertTrue(r.get("ok"), r)
        spec = self.f.jobs[-1][2]
        self.assertEqual(spec["iso"]["sha256"], hashlib.sha256(body).hexdigest())
        path = vms.upload_path(spec["iso"]["upload"])
        self.assertEqual(path.read_bytes(), body)
        self.assertIn("ended early", vms.iso_upload("user:test", io.BytesIO(body[:10]), len(body), "n1", "x.iso")["error"])
        vms.vm_done({"node": "n1", "spec": spec}, "succeeded")
        self.assertIsNone(vms.upload_path(spec["iso"]["upload"]), "the spool is emptied when its job ends")

    def test_a_disk_grows_and_never_shrinks(self):
        self.new()
        vms.vm_done({"node": "n1", "spec": {"action": "create", "domain": "bbvm-web-db"}}, "succeeded")
        self.assertIn("never shrinks", vms.act("user:test", "web", "db", "disk-grow", {"disk": "vda", "gb": 5})["error"])
        r = vms.act("user:test", "web", "db", "disk-grow", {"disk": "vda", "gb": 40})
        self.assertTrue(r.get("ok"), r)
        self.assertEqual((self.f.jobs[-1][2]["disk"], self.f.jobs[-1][2]["gb"]), ("vda", 40))
        r = vms.act("user:test", "web", "db", "disk-add", {"gb": 50})
        self.assertTrue(r.get("ok"), r)
        vms.vm_done({"node": "n1", "spec": {"action": "disk-add", "domain": "bbvm-web-db", "gb": 50}}, "succeeded")
        self.assertEqual([v for v in vms.view() if v["name"] == "db"][0]["disks"], [50])

    def test_a_vm_takes_seven_further_disks(self):
        # Room for a NAS made in a VM: a pool of several disks and one for
        # its backups; it was three, and a fourth could not be added.
        self.new()
        vms.vm_done({"node": "n1", "spec": {"action": "create", "domain": "bbvm-web-db"}}, "succeeded")
        for _ in range(7):
            self.assertTrue(vms.act("user:test", "web", "db", "disk-add", {"gb": 8}).get("ok"))
            vms.vm_done({"node": "n1", "spec": {"action": "disk-add", "domain": "bbvm-web-db", "gb": 8}}, "succeeded")
        self.assertEqual(len([v for v in vms.view() if v["name"] == "db"][0]["disks"]), 7)
        self.assertIn("8 disks already", vms.act("user:test", "web", "db", "disk-add", {"gb": 8})["error"])

    def test_who_is_on_a_vm_is_on_its_row_while_it_lasts(self):
        self.new()
        before = vms.rev()
        a = vms.present("web/db", "screen", "Ada")
        b = vms.present("web/db", "screen", "Ben")
        c = vms.present("web/db", "console", "Ada", "u_ada")
        self.assertNotEqual(vms.rev(), before, "the page re-reads when somebody comes or goes")
        row = [v for v in vms.view() if v["name"] == "db"][0]
        self.assertEqual(row["on"], {"screen": [{"name": "Ada", "uid": ""}, {"name": "Ben", "uid": ""}],
                                     "console": [{"name": "Ada", "uid": "u_ada"}]})
        self.assertEqual(vms.holders("web/db", "console", but="u_ada"), [])
        self.assertFalse(vms.may_take("u_ben", "web/db"))
        vms.take("u_ben", "web/db")
        self.assertTrue(vms.may_take("u_ben", "web/db"), "a take-over is good for its minute")
        for t in (a, b, c):
            vms.gone(t)
        self.assertEqual([v for v in vms.view() if v["name"] == "db"][0]["on"], {})

    def test_no_key_no_node_no_vm(self):
        self.assertIn("ssh public key", vms.create("user:test", "web", {"name": "a", "os": "debian"}, ["n1"])["error"])
        self.assertIn("no node web works on", vms.create("user:test", "web", {"name": "a", "os": "debian",
                                                                              "keys": [KEY]}, [])["error"])

    def test_the_job_s_end_lands_on_the_record(self):
        self.new()
        job = {"node": "n1", "spec": {"action": "create", "domain": "bbvm-web-db"}, "error": ""}
        vms.vm_done(job, "succeeded")
        self.assertEqual(vms._load()["vms"]["web/db"]["state"], "made")
        self.f.nodes["n1"]["reported"]["vms"] = [{"name": "bbvm-web-db", "state": "running", "ip": "10.232.0.12",
                                                   "snapshots": ["clean"]}]
        row = vms.view()[0]
        self.assertEqual((row["state"], row["ip"], row["snapshots"]), ("running", "10.232.0.12", ["clean"]))
        self.assertIn("no snapshot called gone", vms.act("user:test", "web", "db", "revert", {"snapshot": "gone"})["error"])
        # One its own job just made is there before the node says so.
        vms.vm_done({"node": "n1", "spec": {"action": "snapshot", "domain": "bbvm-web-db", "snapshot": "fresh"}}, "succeeded")
        self.assertTrue(vms.act("user:test", "web", "db", "revert", {"snapshot": "fresh"}).get("ok"))
        self.assertEqual(vms.view()[0]["snapshots"], ["clean", "fresh"])
        self.assertTrue(vms.act("user:test", "web", "db", "revert", {"snapshot": "clean"}).get("ok"))
        vms.act("user:test", "web", "db", "remove")
        vms.vm_done({"node": "n1", "spec": {"action": "remove", "domain": "bbvm-web-db"}}, "succeeded")
        self.assertEqual(vms._load()["vms"], {})


class Shipped(unittest.TestCase):
    """Every file under config/ the dashboard's modules read beside
    themselves is copied into the image: the catalog read empty on the dev
    instance because the Dockerfile left it out."""
    def test_every_config_file_read_is_in_the_image(self):
        import re as _re
        root = os.path.join(HERE, "..", "..", "..")
        docker = open(os.path.join(root, "Dockerfile"), encoding="utf-8").read()
        read = set()
        dash = os.path.join(root, "scripts", "dashboard")
        for f in os.listdir(dash):
            if f.endswith(".py"):
                read |= set(_re.findall(r'"config"\s*/\s*"([\w.-]+\.json)"', open(os.path.join(dash, f), encoding="utf-8").read()))
        self.assertIn("vm-images.json", read)
        missing = [f for f in sorted(read) if f"COPY config/{f} " not in docker]
        self.assertEqual(missing, [], "read from config/ and not copied into the image")


class Census(unittest.TestCase):
    """What a node reports of its VMs reaches the record: the cleaner keeps
    the VMs and their pool, field by field, and drops what is not ours."""
    def test_the_vms_and_their_pool_are_kept(self):
        import nodes
        got = nodes._census({"vms": [{"name": "bbvm-web-db", "state": "running", "ip": "10.232.0.12", "vcpus": 2,
                                      "mem_mb": 2048, "snapshots": ["clean", "no way!"]},
                                     {"name": "someone-elses", "state": "running"}],
                             "vm_pool": {"free_mb": 39000, "total_mb": 60000, "path": "/x"}})
        self.assertEqual(got["vms"], [{"name": "bbvm-web-db", "state": "running", "ip": "10.232.0.12", "vcpus": 2,
                                       "mem_mb": 2048, "snapshots": ["clean"], "screen": False, "iso": "",
                                   "autostart": False, "hw": {"cpuset": [], "devices": [], "net": "project"}, "usb": []}])
        self.assertEqual(got["vm_pool"], {"free_mb": 39000, "total_mb": 60000})

    def test_the_domains_aerieos_did_not_make_reach_the_record_by_name_state_and_size(self):
        # read-only on the VMs page, so only what names and
        # sizes one is kept, each to its shape.
        import nodes
        got = nodes._census({"vms_other": [{"name": "win11", "state": "running", "vcpus": 4, "mem_mb": 8192, "disk": "/x"},
                                           {"name": "bad name!", "state": "running"}, "junk",
                                           {"name": "old-box", "state": "shut <b>off</b>", "vcpus": "2"}]})
        self.assertEqual(got["vms_other"], [{"name": "win11", "state": "running", "vcpus": 4, "mem_mb": 8192, "autostart": False},
                                            {"name": "old-box", "state": "shut boffb", "vcpus": 0, "mem_mb": 0, "autostart": False}])
        self.assertEqual(vms.others.__doc__ is not None, True)

    def test_a_usb_device_s_name_and_use_reach_the_record(self):
        # The fields that name a device again and say what the host
        # does with it, each kept to its shape; a VM's devices as named; the
        # IOMMU feature's two facts.
        import nodes
        got = nodes._census({"vm_host": {"usb": [{"vendor": "0x0781", "product": "0x5583", "name": "SanDisk <b>Ultra</b>", "serial": "4C53 0001",
                                                   "port": "1-3.2", "bus": 1, "dev": 7, "speed": "5000", "driver": "usb-storage,uas", "ctl": "0000:00:14.0",
                                                   "use": ["sda1 is mounted at /mnt/x", 7]}],
                                         "pci": [{"addr": "0000:00:14.0", "class": "0x0c0330", "vendor": "0x8086", "device": "0x1234",
                                                  "group": "7", "driver": "xhci_hcd", "host": "sda1 is mounted at /mnt/x"}]},
                             "vms": [{"name": "bbvm-web-db", "state": "running", "usb": [{"vendor": "0x0781", "product": "0x5583", "serial": "4C53",
                                                                                            "port": "bad port", "name": "Stick"}, "junk"]}],
                             "features": {"vmhost": {"installed": True, "kvm": True}, "iommu": {"installed": True, "on": False}}})
        u = got["vm_host"]["usb"][0]
        self.assertEqual((u["name"], u["serial"], u["port"], u["bus"], u["speed"], u["driver"], u["ctl"], u["use"]),
                         ("SanDisk bUltra/b", "4C530001", "1-3.2", 1, "5000", "usb-storage,uas", "0000:00:14.0", ["sda1 is mounted at /mnt/x"]))
        self.assertEqual(got["vm_host"]["pci"][0]["host"], "sda1 is mounted at /mnt/x")
        self.assertEqual(got["vms"][0]["usb"], [{"vendor": "0x0781", "product": "0x5583", "serial": "4C53", "port": "", "name": "Stick"}])
        self.assertEqual(got["features"]["iommu"], {"installed": True, "on": False})


class Agent(unittest.TestCase):
    def setUp(self):
        import agentpkg
        self.agent = agentpkg.load("aerieos_agent_vms")
        self.av = sys.modules[self.agent.Agent.__module__.rsplit(".", 1)[0] + ".vms"]

    def test_a_vm_s_state_is_virsh_s_word_within_its_time_or_no_answer(self):
        # Nothing where virsh knows no such VM, and no answer where libvirt
        # holds the question past fifteen seconds: a check that the VM is
        # off then says libvirt did not answer, never to stop a VM that may
        # be off, and a clone says the same, never that there is no such VM.
        from unittest import mock
        asked = []

        def sub(argv, **kw):
            asked.append((argv[-2:], kw.get("timeout")))
            if argv[-1] == "slow":
                raise subprocess.TimeoutExpired(argv, kw["timeout"])
            there = argv[-1] == "bbvm-web-db"
            return mock.Mock(returncode=0 if there else 1, stdout="shut off\n\n" if there else "")

        class Job:
            def __init__(self):
                self.t = []

            def say(self, x):
                self.t.append(x)
        with mock.patch.object(self.av.subprocess, "run", side_effect=sub):
            state = self.av.VmsMixin._vm_state
            self.assertEqual(state("bbvm-web-db", {}), "shut off")
            self.assertIsNone(state("gone", {}))
            self.assertEqual(state("slow", {}), self.av.NO_ANSWER)
            self.assertEqual(asked, [(["domstate", n], 15) for n in ("bbvm-web-db", "gone", "slow")])
            job = Job()
            got = self.av.VmsMixin._vm_disk_grow(self.av.VmsMixin(), job, {"disk": "vda", "gb": 20}, "slow", {})
            self.assertEqual((got, job.t), (("failed", 75), ["refused: libvirt did not say what state slow is in; try again in a moment\n"]))
            job = Job()
            got = self.av.VmsMixin._vm_disk_grow(self.av.VmsMixin(), job, {"disk": "vda", "gb": 20}, "gone", {})
            self.assertEqual((got, job.t), (("failed", 75), ["refused: stop the VM first; a disk grows while it is off\n"]))
            job = Job()
            inner = self.av.VmsMixin()
            inner._vm_exists = lambda name, who: False
            got = inner._vm_clone(job, {"from": "slow", "project": "web"}, "bbvm-web-copy", {})
            self.assertEqual((got, job.t), (("failed", 75), ["refused: libvirt did not say what state slow is in; try again in a moment\n"]))
            job = Job()
            got = inner._vm_clone(job, {"from": "gone", "project": "web"}, "bbvm-web-copy", {})
            self.assertEqual((got, job.t), (("failed", 66), ["refused: gone is not a VM on this node\n"]))

    def test_a_clone_copies_each_disk_and_keeps_the_rest(self):
        # Each file disk copied as qcow2 (the original
        # untouched), a cdrom left empty, a passed-through disk kept and
        # said, the variables copied, a new UUID and AerieOS's marker.
        from unittest import mock
        src = ("<domain type='kvm'><name>Windows 11</name><uuid>0f3a1b2c-1111-2222-3333-444455556666</uuid><memory unit='KiB'>8388608</memory>"
               "<vcpu>4</vcpu><os><loader readonly='yes' type='pflash'>/usr/share/OVMF/OVMF_CODE_4M.fd</loader>"
               "<nvram>/var/lib/libvirt/qemu/nvram/w_VARS.fd</nvram></os><devices>"
               "<disk type='file' device='disk'><driver name='qemu' type='raw'/><source file='/mnt/user/domains/w/vdisk1.img'/><target dev='hdc' bus='sata'/></disk>"
               "<disk type='file' device='cdrom'><source file='/mnt/user/isos/virtio.iso'/><target dev='hda' bus='sata'/></disk>"
               "<disk type='block' device='disk'><source dev='/dev/disk/by-id/nvme-X'/><target dev='vdb'/></disk>"
               "<interface type='bridge'><mac address='52:54:00:aa:bb:cc'/><source bridge='br0'/></interface></devices></domain>")
        ran, defined = [], []
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "disks"))

        def sub(argv, **kw):
            if "domstate" in argv:
                return mock.Mock(returncode=0, stdout="shut off\n")
            if "dumpxml" in argv:
                return mock.Mock(returncode=0, stdout=src)
            return mock.Mock(returncode=1, stdout="", stderr="")

        def vm_run(inner, job, argv, who, timeout=300, say=True):
            ran.append(argv)
            if "define" in argv:
                defined.append(open(argv[-1]).read())
            return 0

        class Job:
            def __init__(self):
                self.t = []

            def say(self, x):
                self.t.append(x)
        job = Job()
        with mock.patch.object(self.av, "VM_DIR", d), mock.patch.object(self.av.subprocess, "run", side_effect=sub), \
             mock.patch.object(self.av.VmsMixin, "_vm_run", vm_run), mock.patch.object(self.av.VmsMixin, "own_dir", lambda *a: None, create=True), \
             mock.patch.object(self.av.os.path, "isfile", return_value=True):
            st = self.av.VmsMixin._vm_clone(self.av.VmsMixin(), job, {"from": "Windows 11", "project": "web"}, "bbvm-web-win11", {})
        self.assertEqual(st, ("succeeded", 0), "".join(job.t))
        self.assertEqual([a[:6] for a in ran if a[0] == "qemu-img"],
                         [["qemu-img", "convert", "-p", "-f", "raw", "-O"], ["qemu-img", "convert", "-f", "raw", "-O", "qcow2"]])
        out = defined[0].replace('"', "'").replace(" />", "/>")
        self.assertIn(f"<source file='{d}/disks/bbvm-web-win11.qcow2'/>", out)
        self.assertIn("<driver name='qemu' type='qcow2'/>", out)
        self.assertIn("<source dev='/dev/disk/by-id/nvme-X'/>", out, "a passed-through disk kept")
        self.assertNotIn("virtio.iso", out)
        self.assertNotIn("<uuid>", out)
        self.assertIn("<mac address='52:54:00:aa:bb:cc'/>", out)
        self.assertIn(f"format='qcow2'>{d}/disks/bbvm-web-win11_VARS.qcow2</nvram>", out)
        self.assertIn(self.av.META_NS, out)
        self.assertIn("project='web'", out)
        self.assertIn("run one at a time", "".join(job.t))

    def test_a_clone_s_uefi_variables_are_its_own_where_the_original_has_no_file(self):
        # An original that never started has a path for its variables and
        # no file there: the clone is given a path of its own, made from the
        # firmware's template where that is here and left for libvirt to
        # make where it is not, and never the original's.
        from unittest import mock
        code, tpl = self.av.OVMF_PAIRS[0]

        def clone(nvram, have):
            src = (f"<domain type='kvm'><name>win</name><os><loader readonly='yes' type='pflash'>{code}</loader>{nvram}</os>"
                   "<devices/></domain>")
            ran, defined = [], []
            d = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, d, True)
            os.makedirs(os.path.join(d, "disks"))

            def sub(argv, **kw):
                if "domstate" in argv:
                    return mock.Mock(returncode=0, stdout="shut off\n")
                return mock.Mock(returncode=0 if "dumpxml" in argv else 1, stdout=src if "dumpxml" in argv else "", stderr="")

            def vm_run(inner, job, argv, who, timeout=300, say=True):
                ran.append(argv)
                if "define" in argv:
                    defined.append(open(argv[-1]).read())
                return 0
            job = mock.Mock()
            with mock.patch.object(self.av, "VM_DIR", d), mock.patch.object(self.av.subprocess, "run", side_effect=sub), \
                 mock.patch.object(self.av.VmsMixin, "_vm_run", vm_run), mock.patch.object(self.av.VmsMixin, "own_dir", lambda *a: None, create=True), \
                 mock.patch.object(self.av.os.path, "isfile", side_effect=lambda p: p in have):
                st = self.av.VmsMixin._vm_clone(self.av.VmsMixin(), job, {"from": "win", "project": "web"}, "bbvm-web-win", {})
            self.assertEqual(st, ("succeeded", 0))
            return d, [a for a in ran if a[0] == "qemu-img"], defined[0].replace('"', "'")
        old = "/var/lib/libvirt/qemu/nvram/win_VARS.fd"
        d, made, out = clone(f"<nvram>{old}</nvram>", {tpl})
        self.assertNotIn(old, out)
        self.assertIn(f"<nvram format='qcow2'>{d}/disks/bbvm-web-win_VARS.qcow2</nvram>", out)
        self.assertEqual(made, [["qemu-img", "convert", "-f", "raw", "-O", "qcow2", tpl, f"{d}/disks/bbvm-web-win_VARS.qcow2"]])
        # The template the original's own definition names comes first.
        d, made, out = clone(f"<nvram template='/fw/VARS.qcow2' templateFormat='qcow2' format='qcow2'>{old}</nvram>", {"/fw/VARS.qcow2", tpl})
        self.assertEqual(made, [["qemu-img", "convert", "-f", "qcow2", "-O", "qcow2", "/fw/VARS.qcow2", f"{d}/disks/bbvm-web-win_VARS.qcow2"]])
        # No template here: a path of its own for libvirt to fill.
        d, made, out = clone(f"<nvram>{old}</nvram>", set())
        self.assertEqual(made, [])
        self.assertNotIn(old, out)
        self.assertIn(f"<nvram>{d}/disks/bbvm-web-win_VARS.fd</nvram>", out)

    def test_a_removed_vm_leaves_nothing_of_its_own_and_takes_nothing_of_another_s(self):
        # Every disk its definition names goes, a clone's fifth among them,
        # with the list of USB devices it was given and the hostdev last
        # written for it; another VM's disk does not, whether the
        # definition names it or its name reads as this VM's second disk.
        from unittest import mock
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        dd = os.path.join(d, "disks")
        os.makedirs(dd)
        mine = ["bbvm-web-a.qcow2", "bbvm-web-a-d1.qcow2", "bbvm-web-a-d4.qcow2", "bbvm-web-a-d5.qcow2", "bbvm-web-a-seed.iso",
                "bbvm-web-a_VARS.qcow2", "bbvm-web-a.xml", "bbvm-web-a.usb.json", "bbvm-web-a.hostdev.xml"]
        theirs = ["bbvm-web-a-d2.qcow2", "bbvm-web-b.qcow2", "bbvm-web-ab.usb.json"]
        for f in mine + theirs:
            open(os.path.join(dd, f), "w").close()
        xml = ("<domain><name>bbvm-web-a</name><os><nvram format='qcow2'>" + dd + "/bbvm-web-a_VARS.qcow2</nvram></os><devices>"
               + "".join(f"<disk type='file' device='disk'><source file='{dd}/{f}'/></disk>"
                         for f in ("bbvm-web-a.qcow2", "bbvm-web-a-d1.qcow2", "bbvm-web-a-d4.qcow2", "bbvm-web-a-d5.qcow2", "bbvm-web-b.qcow2"))
               + f"<disk type='file' device='cdrom'><source file='{dd}/bbvm-web-a-seed.iso'/></disk>"
               + "<disk type='file' device='cdrom'><source file='/etc/hostname'/></disk></devices></domain>")
        here = {"bbvm-web-a", "bbvm-web-a-d2"}

        def sub(argv, **kw):
            if "dominfo" in argv:
                return mock.Mock(returncode=0 if argv[-1] in here else 1, stdout="")
            return mock.Mock(returncode=0, stdout=xml if "dumpxml" in argv else "", stderr="")

        def vm_run(inner, job, argv, who, timeout=300, say=True):
            if "undefine" in argv:
                here.discard("bbvm-web-a")
            return 0
        job = mock.Mock()
        with mock.patch.object(self.av, "VM_DIR", d), mock.patch.object(self.av.subprocess, "run", side_effect=sub), \
             mock.patch.object(self.av.VmsMixin, "_vm_run", vm_run):
            self.assertEqual(self.av.VmsMixin()._vm_remove(job, {}, "bbvm-web-a", {}), ("succeeded", 0))
            self.assertEqual(sorted(os.listdir(dd)), sorted(theirs))
            # One whose definition went before its files did: what carries
            # its name goes, by name alone.
            for f in ("bbvm-web-c.qcow2", "bbvm-web-c-d1.qcow2", "bbvm-web-c.usb.json"):
                open(os.path.join(dd, f), "w").close()
            self.assertEqual(self.av.VmsMixin()._vm_remove(job, {}, "bbvm-web-c", {}), ("succeeded", 0))
            self.assertEqual(sorted(os.listdir(dd)), sorted(theirs))

    def test_a_vm_whose_disk_file_is_anothers_is_not_made(self):
        # A VM's further disks are NAME-d1 and so on, the file a VM of that
        # very name keeps its first disk in.
        from unittest import mock
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        dd = os.path.join(d, "disks")
        os.makedirs(dd)
        for f in ("bbvm-web-a.qcow2", "bbvm-web-a-d1.qcow2"):
            open(os.path.join(dd, f), "w").close()
        here, ran = {"bbvm-web-a", "bbvm-web-b-d2"}, []
        me = self.av.VmsMixin()
        spec = {"project": "web", "user": "ana", "keys": [], "vcpus": 1, "mem_mb": 512, "disk_gb": 8}
        with mock.patch.object(self.av, "VM_DIR", d), mock.patch.object(me, "_vm_exists", lambda n, who: n in here), \
                mock.patch.object(me, "_vm_run", lambda *a, **k: ran.append(a) or 1), mock.patch.object(me, "_vm_image", lambda *a: ""):
            clash = lambda name, extra: me._vm_disks_clash(name, extra, {})   # noqa: E731
            self.assertIn("disk 2", clash("bbvm-web-a-d1", 0))
            self.assertIn("bbvm-web-b-d2", clash("bbvm-web-b", 2))
            # Its name alone is no clash, nor a disk it does not have, nor a
            # file left by a VM that is gone.
            self.assertEqual((clash("bbvm-web-a-d2", 0), clash("bbvm-web-b", 1), clash("bbvm-web-c", 3)), ("", "", ""))
            here.discard("bbvm-web-a")
            self.assertEqual(clash("bbvm-web-a-d1", 0), "")
            here.add("bbvm-web-a")
            job = mock.Mock()
            self.assertEqual(me._vm_create(job, spec, "bbvm-web-a-d1", {}), ("failed", 73))
            self.assertIn("give it another name", job.say.call_args.args[0])
            self.assertEqual(me._vm_create(mock.Mock(), {**spec, "disks": [4, 4]}, "bbvm-web-b", {}), ("failed", 73))
            self.assertEqual(ran, [])

    def test_the_domains_it_did_not_make_are_listed_and_never_ours(self):
        # A name without the prefix, or with it and without the
        # agent's marker, is somebody else's; one with both is AerieOS's
        # and stays out of this list.
        from unittest import mock
        def virsh(argv, timeout=0, **kw):
            verb = argv[len(self.av.VIRSH)]
            if verb == "list":
                return "bbvm-web-db\nwin11\nbbvm-fake\nbad/name\n"
            name = argv[len(self.av.VIRSH) + 1]
            if verb == "dumpxml":
                return f"<domain><metadata><bb:vm xmlns:bb='{self.av.META_NS}'/></metadata></domain>" if name == "bbvm-web-db" else "<domain/>"
            if verb == "dominfo":
                return {"win11": "State:          running\nCPU(s):         4\nMax memory:     8388608 KiB\n",
                        "bbvm-fake": "State:          shut off\nCPU(s):         1\nMax memory:     1048576 KiB\n"}.get(name, "")
            return ""
        with mock.patch.object(self.av, "_run", side_effect=virsh), mock.patch.object(self.av.shutil, "which", return_value="/usr/bin/virsh"):
            self.assertEqual(self.av.vms_other(), [{"name": "win11", "state": "running", "vcpus": 4, "mem_mb": 8192, "autostart": False},
                                                   {"name": "bbvm-fake", "state": "stopped", "vcpus": 1, "mem_mb": 1024, "autostart": False}])

    def test_an_action_on_another_projects_domain_is_refused(self):
        # A domain's marker names its project: a job for another project's
        # name that happens to make the same domain is refused before any
        # command; one for its own goes on; one naming no project is let by.
        from unittest import mock
        xml = f'<domain><metadata><bb:vm xmlns:bb="{self.av.META_NS}" project="foo"/></metadata></domain>'
        done = mock.Mock(returncode=0, stdout=xml, stderr="")
        a = self.agent.Agent.__new__(self.agent.Agent)
        a.drop_privileges = lambda kw: kw
        a.hello_again = lambda why: None
        a._vm_remove = mock.Mock(return_value=("succeeded", 0))
        job = mock.Mock()
        with mock.patch.object(self.av.subprocess, "run", return_value=done), \
             mock.patch.object(self.av.shutil, "which", return_value="/usr/bin/virsh"), \
             mock.patch.object(self.av.os.path, "isdir", return_value=True), \
             mock.patch.object(self.av, "own_here", return_value=False):
            self.assertEqual(a.vm(job, {"action": "remove", "domain": "bbvm-foo-bar-web", "project": "foo-bar"}), ("failed", 77))
            a._vm_remove.assert_not_called()
            self.assertEqual(a.vm(job, {"action": "remove", "domain": "bbvm-foo-bar-web", "project": "foo"}), ("succeeded", 0))
            self.assertEqual(a.vm(job, {"action": "remove", "domain": "bbvm-foo-bar-web"}), ("succeeded", 0))

    def test_the_agents_own_vm_folders_hold_no_link(self):
        # On the controller's own machine a link the jobs account left
        # where the root agent writes a disk named any file for root to write
        # over; the agent removes every link there before a VM job.
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "disks"))
            target = os.path.join(d, "passwd")
            open(target, "w").write("root:x:0:0\n")
            os.symlink(target, os.path.join(d, "disks", "bbvm-p-x.qcow2"))
            os.symlink(target, os.path.join(d, "iso"))
            a = self.agent.Agent.__new__(self.agent.Agent)
            job = mock.Mock()
            with mock.patch.object(self.av, "VM_DIR", d):
                a._vm_dirs_roots(job)
            self.assertFalse(os.path.lexists(os.path.join(d, "disks", "bbvm-p-x.qcow2")))
            self.assertFalse(os.path.lexists(os.path.join(d, "iso")))
            self.assertEqual(open(target).read(), "root:x:0:0\n", "the file it named untouched")

    def test_what_the_jobs_account_owns_in_the_agents_vm_folders_is_made_roots(self):
        # A machine provisioned before left the VMs' files the jobs
        # account's: a definition or a disk it still owns is one it can
        # write into after the folder is root's, so each is made root's,
        # folder first; a file of another account (a running VM's disk,
        # its emulator's for the time) is left alone.
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            dd = os.path.join(d, "disks")
            os.makedirs(os.path.join(dd, "left-by-a-job"))
            for f in ("bbvm-p-x.xml", "bbvm-p-x.qcow2"):
                open(os.path.join(dd, f), "w").close()
            os.chmod(os.path.join(dd, "bbvm-p-x.xml"), 0o666)
            me = os.getuid()
            if me == 0:
                me = 4242
                for f in ("bbvm-p-x.xml", "bbvm-p-x.qcow2", "left-by-a-job"):
                    os.chown(os.path.join(dd, f), me, me)
            a = self.agent.Agent.__new__(self.agent.Agent)
            job, owned = mock.Mock(), []
            with mock.patch.object(self.av, "VM_DIR", d), mock.patch.object(self.av.os, "lchown", lambda p, u, g: owned.append((p, u, g))):
                a._vm_dirs_roots(job, {"user": me, "group": me})
                got = [p for p, u, g in owned if (u, g) == (0, 0)]
                for f in ("bbvm-p-x.xml", "bbvm-p-x.qcow2", "left-by-a-job"):
                    self.assertIn(os.path.join(dd, f), got)
                if os.getuid():
                    self.assertLess(got.index(dd), got.index(os.path.join(dd, "bbvm-p-x.xml")), "the folder before what is in it")
                self.assertEqual(os.stat(os.path.join(dd, "bbvm-p-x.xml")).st_mode & 0o777, 0o644, "and no longer anybody's to write")
                del owned[:]
                a._vm_dirs_roots(job, {"user": me + 1, "group": me + 1})
                self.assertEqual([p for p, u, g in owned if os.path.dirname(p) == dd], [], "another account's file is left as it is")
                a._vm_dirs_roots(job)
                self.assertEqual([p for p, u, g in owned if os.path.dirname(p) == dd], [], "no account to take from: nothing is")

    def test_an_iso_already_here_is_taken_only_when_it_is_the_file_given(self):
        # ISOs are the node's, and the same name from another
        # person's own address answered an ask for the official one.
        import hashlib
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "iso"))
            with open(os.path.join(d, "iso", "ubuntu.iso"), "wb") as f:
                f.write(b"someone else's image")
            theirs = hashlib.sha256(b"someone else's image").hexdigest()
            a = self.agent.Agent.__new__(self.agent.Agent)
            a.own_dir = lambda *a_, **k: None
            job = mock.Mock()
            with mock.patch.object(self.av, "VM_DIR", d):
                got = a._vm_iso_add(job, {"iso": {"name": "ubuntu.iso", "url": "https://x/ubuntu.iso", "sha256": "b" * 64}}, "", {})
                said = "".join(c.args[0] for c in job.say.call_args_list)
                self.assertEqual(got, ("failed", 65), said)
                self.assertIn("as another file", said)
                got = a._vm_iso_add(job, {"iso": {"name": "ubuntu.iso", "url": "https://x/ubuntu.iso", "sha256": theirs}}, "", {})
                self.assertEqual(got, ("succeeded", 0))

    def test_on_the_controllers_own_machine_a_vm_job_runs_as_the_agent(self):
        # The wall's file says the machine is the controller's
        # own, and there the job keeps root rather than dropping to the jobs
        # account, which is out of libvirt's group on that machine.
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            wall = os.path.join(d, "wall")
            with mock.patch.dict(os.environ, {"AERIE_WALL_FILE": wall}):
                self.assertFalse(self.av.own_here())
                open(wall, "w").close()
                self.assertTrue(self.av.own_here())

    def test_a_publisher_s_checksums_are_read_in_each_style(self):
        h = "a" * 64
        self.assertEqual(self.av.sums_lookup(f"{h} *ubuntu.img\n{'b' * 64} *other.img\n", "ubuntu.img"), h)
        self.assertEqual(self.av.sums_lookup(f"{'c' * 128}  debian-13-generic-amd64.qcow2\n",
                                             "debian-13-generic-amd64.qcow2"), "c" * 128)
        self.assertEqual(self.av.sums_lookup(f"# x\nSHA256 (Rocky.qcow2) = {h}\n", "Rocky.qcow2"), h)
        self.assertEqual(self.av.sums_lookup("d" * 128 + "\n", "alpine.qcow2"), "d" * 128)
        self.assertEqual(self.av.sums_lookup(f"{h} *other.img\n", "missing.img"), "")

    def test_a_running_vm_s_filesystems_from_its_guest_agent(self):
        # Every one the guest agent names, the root among them, in guest_facts
        # alone: no second reader of the root's for a caller that is not there.
        from unittest import mock
        said = ("fs.count             : 2\nfs.0.name            : vda15\nfs.0.mountpoint      : /boot/efi\n"
                "fs.0.used-bytes      : 6\nfs.0.total-bytes     : 10\nfs.1.name            : vda1\n"
                "fs.1.mountpoint      : /\nfs.1.used-bytes      : 3221225472\nfs.1.total-bytes     : 10737418240\n")
        with mock.patch.object(self.av, "_answered", return_value=said):
            self.assertEqual(self.av.guest_facts("bbvm-web-db")["fs"], [["/boot/efi", 0, 0], ["/", 3072, 10240]])
        # What virsh says of a guest agent that does not answer is on its
        # error stream with a failed exit: no facts, never a fact named error.
        silent = mock.Mock(returncode=1, stdout="", stderr="error: Guest agent is not responding: QEMU guest agent is not connected\n")
        with mock.patch.object(self.av.subprocess, "run", return_value=silent):
            self.assertEqual(self.av.guest_facts("bbvm-web-db"), {})
        with mock.patch.object(self.av.subprocess, "run", side_effect=subprocess.TimeoutExpired(["virsh"], 10)):
            self.assertEqual(self.av.guest_facts("bbvm-web-db"), {})
        self.assertFalse(hasattr(self.av, "guest_root"))

    def test_a_vm_s_guest_agent_facts_and_its_balloon_memory(self):
        from unittest import mock
        said = ("hostname             : web-db\nos.pretty-name       : Debian GNU/Linux 13 (trixie)\n"
                "os.kernel-release    : 6.12.48-amd64\nuser.count           : 1\n"
                "if.0.name            : lo\nif.0.addr.0.addr     : 127.0.0.1\n"
                "if.1.name            : enp1s0\nif.1.addr.0.addr     : 10.232.0.12\nif.1.addr.1.addr     : fe80::1\n"
                # What a guest may say in an address's place is kept only
                # where it is an address, and none that is the guest's alone.
                "if.1.addr.2.addr     : <img src=x>\nif.1.addr.3.addr     : 10.232.0.12; rm -rf /\n"
                "if.1.addr.4.addr     : 2001:DB8::0012\nif.1.addr.5.addr     : 169.254.3.4\nif.1.addr.6.addr     : 0.0.0.0\n"
                "fs.0.mountpoint      : /\nfs.0.used-bytes      : 3221225472\nfs.0.total-bytes     : 10737418240\n"
                "fs.1.mountpoint      : /var/lib/data\nfs.1.used-bytes      : 1048576\nfs.1.total-bytes     : 2097152\n")
        done = mock.Mock(returncode=0, stdout=said, stderr="warning: something libvirt said beside it : here\n")
        with mock.patch.object(self.av.subprocess, "run", return_value=done):
            g = self.av.guest_facts("bbvm-web-db")
        self.assertEqual((g["hostname"], g["os"], g["kernel"], g["users"], g["ips"]),
                         ("web-db", "Debian GNU/Linux 13 (trixie)", "6.12.48-amd64", 1, ["10.232.0.12", "2001:db8::12"]))
        self.assertEqual(g["fs"], [["/", 3072, 10240], ["/var/lib/data", 1, 2]])
        stats = ("Domain: 'bbvm-web-db'\n  balloon.current=2097152\n  balloon.usable=104857\n  balloon.available=2000000\n"
                 "Domain: 'bbvm-web-new'\n  balloon.current=1048576\n\nDomain: 'someone-else'\n  balloon.usable=1\n")
        ran = []
        with mock.patch.object(self.av, "_run", side_effect=lambda argv, timeout=0: ran.append(argv) or (stats if "domstats" in argv else "")):
            self.assertEqual(self.av.vm_memory(), {"bbvm-web-db": [102, 1953]})
        self.assertTrue(any("dommemstat" in a and "bbvm-web-new" in a for a in ran), "a VM with no stats period is given one")

    def test_an_image_s_size_is_read_so_a_disk_is_never_smaller(self):
        from unittest import mock
        ran = mock.Mock(stdout=json.dumps({"virtual-size": 21474836480}))
        with mock.patch.object(self.av.subprocess, "run", return_value=ran):
            self.assertEqual(self.av.image_bytes("/v/gentoo.qcow2"), 20 * 2**30)
        with mock.patch.object(self.av.subprocess, "run", side_effect=OSError):
            self.assertEqual(self.av.image_bytes("/v/none.qcow2"), 0)

    def test_nothing_outside_the_shapes_reaches_a_command(self):
        a = object.__new__(self.agent.Agent)
        a.state = {}
        said = []

        class Job:
            def say(self, x):
                said.append(x)
        self.assertEqual(a.vm(Job(), {"action": "create", "domain": "bbvm-x; rm -rf /"}), ("failed", 64))
        self.assertEqual(a.vm(Job(), {"action": "explode", "domain": "bbvm-x"}), ("failed", 64))
        self.assertEqual(a.vm(Job(), {"action": "start", "domain": "someone-elses"}), ("failed", 64))

    def test_what_the_controller_sends_is_what_the_agent_takes(self):
        """Every catalog image, every arch, through the controller's create and
        into the agent's own shapes: the image id once carried an underscore
        (x86_64) the agent's shape refused, on the dev VM."""
        import vms as cv
        f = Fake()
        cv.configure(state=tempfile.mkdtemp(), write_json=lambda p, d: p.write_text(json.dumps(d)),
                     node=lambda nid: f.nodes.get(nid), node_list=lambda: list(f.nodes.values()),
                     job_add=f.job_add, audit=lambda *a: None, prefs_get=lambda p: {"vm_caps": {}})
        f.nodes["n1"]["reported"].update(mem_mb=10**6, vm_pool={"free_mb": 10**8})
        for arch in ("x86_64", "aarch64"):
            f.nodes["n1"]["reported"]["arch"] = arch
            for img in cv.catalog():
                if img.get("person") or arch not in img.get("arch", {}):
                    continue
                r = cv.create("user:t", "web", {"name": f"a{len(f.jobs)}", "os": img["id"], "keys": [KEY]}, ["n1"])
                self.assertTrue(r.get("ok"), (img["id"], arch, r))
                spec = f.jobs[-1][2]
                im = spec["image"]
                self.assertTrue(self.av.IMAGE_RE.fullmatch(im["id"]) and self.av.FILE_RE.fullmatch(im["file"]), im)
                self.assertTrue(self.av.DOMAIN_RE.fullmatch(spec["domain"]) and self.av.NETWORK_RE.fullmatch(spec["network"]), spec)

    def test_a_vm_reaches_the_internet_the_controller_and_its_own(self):
        t = self.av.vmnet_table([("192.168.1.77", 7680)])
        self.assertIn('iifname "bbvm-n*" oifname "bbvm-n*" drop', t)
        self.assertIn("elements = { 192.168.1.77 . 7680 }", t)
        self.assertIn("192.168.0.0/16", t)
        self.assertLess(t.index("@ctl accept"), t.index("192.168.0.0/16"), "the controller before the LAN's drop")
        self.assertIn('udp dport { 53, 67 } accept', t)
        self.assertNotIn("192.168.0.0/16", self.av.vmnet_table([], lan=True))

    def test_a_session_reaches_its_own_project_s_vms(self):
        sn = sys.modules[self.agent.Agent.__module__.rsplit(".", 1)[0] + ".sessnet"]
        sessions = [{"addr": "10.231.0.5", "project": "web"}, {"addr": "10.231.0.6", "project": "api"}]
        own = {"web": {"vmnets": ["10.232.0.0/24"]}, "api": {"vmnets": ["not a net"]}}
        self.assertEqual(sn.sessnet_vms(sessions, own), [("10.231.0.5", "10.232.0.0/24")])
        self.assertIn("vms { 10.231.0.5 . 10.232.0.0/24 }", sn.sessnet_fill([], [], [], vms=sn.sessnet_vms(sessions, own)))
        t = sn.sessnet_table()
        self.assertLess(t.index("@vms goto pass"), t.index("@local reject"))

    def test_the_node_keeps_the_switch_that_lets_its_vms_onto_the_lan(self):
        sn = sys.modules[self.agent.Agent.__module__.rsplit(".", 1)[0] + ".sessnet"]
        # What the controller sends is kept field by field: the LAN switch among them, which
        # was dropped, so the VMs' table was never written with the LAN open whatever the page said.
        said = {"on": True, "own": {"web": {"vmnets": ["10.232.0.0/24"]}}, "ctr_on": True, "ctr": {"web": {}}, "vm_lan": True}
        kept = sn.session_net_kept(said)
        self.assertEqual(kept, said)
        self.assertIs(sn.session_net_kept({"on": True})["vm_lan"], False)
        self.assertIs(sn.session_net_kept({"vm_lan": "yes"})["vm_lan"], False, "only the controller's true opens it")
        self.assertIsNone(sn.session_net_kept(None))
        # ...and every field a step reads off the node's state is one of the kept ones.
        import inspect
        import re
        read = set(re.findall(r'state\.get\("session_net"\) or \{\}\)\.get\("([a-z_]+)"\)', inspect.getsource(sn)))
        self.assertTrue(read and read <= set(kept), read - set(kept))
        # With it kept, the table leaves the LAN open; without, the private ranges are dropped.
        self.assertNotIn("192.168.0.0/16", self.av.vmnet_table([], lan=kept["vm_lan"]))
        self.assertIn("192.168.0.0/16", self.av.vmnet_table([], lan=False))

    def test_the_screen_relay_takes_the_controller_s_signature_alone(self):
        sc = sys.modules[self.agent.Agent.__module__.rsplit(".", 1)[0] + ".screen"]
        key = sc.screen_key("bbn_secret")
        import hashlib
        import hmac
        # Derived from the token, never the hash the controller's database keeps.
        self.assertEqual(key, hmac.new(b"bbn_secret", b"aerieos node relay v1", hashlib.sha256).hexdigest())
        self.assertNotEqual(key, hashlib.sha256(b"secret").hexdigest())
        t = 1_800_000_000
        sig = sc.sign(key, "bbvm-web-db", t)
        self.assertTrue(sc.signed(key, "bbvm-web-db", t, sig, now=t + 30))
        self.assertFalse(sc.signed(key, "bbvm-web-db", t, sig, now=t + 600), "a minute's signature, not forever")
        self.assertFalse(sc.signed(key, "bbvm-web-other", t, sig, now=t), "for one VM, not another")
        self.assertFalse(sc.signed(sc.screen_key("bbn_other"), "bbvm-web-db", t, sig, now=t), "this node's key")
        # A masked client frame read back whole, split across reads.
        payload, mask = b"RFB 003.008\n", b"\x01\x02\x03\x04"
        frame = bytes([0x82, 0x80 | len(payload)]) + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
        fr = sc._Frames()
        self.assertEqual(fr.feed(frame[:5]), [])
        self.assertEqual(fr.feed(frame[5:]), [(2, payload)])

    def test_a_shared_folder_is_where_it_really_is_and_the_projects_own(self):
        # Virtiofsd serves a link's target as root, so a link to / in
        # the project's tree gave its VM the host; the agent resolves the
        # path, keeps it inside the project's folder, and writes the target.
        from unittest import mock
        hw = sys.modules[self.av.__name__.rsplit(".", 1)[0] + ".vmhw"]
        links = {"/workspace/web/root": "/", "/workspace/web/other": "/workspace/api", "/workspace/web/data": "/workspace/web/store/data"}
        real = lambda p: links.get(p, p)
        with mock.patch.object(hw.os.path, "realpath", side_effect=real):
            self.assertIn("leads out", hw.clean({"share": {"path": "/workspace/web/root"}}, 2, 2048, project="web")[1])
            self.assertIn("leads out", hw.clean({"share": {"path": "/workspace/web/other"}}, 2, 2048, project="web")[1])
            self.assertIn("space's own", hw.clean({"share": {"path": "/workspace/api/x"}}, 2, 2048, project="web")[1])
            got, why = hw.clean({"share": {"path": "/workspace/web/data"}}, 2, 2048, project="web")
            self.assertEqual((why, got["share"]["path"]), ("", "/workspace/web/store/data"))

    def test_a_tpm_where_the_host_has_swtpm_and_refused_by_name_where_not(self):
        # Windows 11 will not install without a TPM 2.0.
        from unittest import mock
        hw = sys.modules[self.av.__name__.rsplit(".", 1)[0] + ".vmhw"]
        x = self.av.domain_xml("bbvm-web-win", "web", 2, 4096, "/v/d.qcow2", "/v/s.iso", "bbvm-n00", boot="uefi")
        with mock.patch.object(hw, "tpm_here", return_value=False):
            self.assertIn("no software TPM", hw.clean({"tpm": True}, 2, 4096)[1])
            self.assertEqual(hw.clean({"tpm": False}, 2, 4096), ({"tpm": False}, ""))
        with mock.patch.object(hw, "tpm_here", return_value=True):
            want, why = hw.clean({"tpm": True}, 2, 4096)
        out = hw.apply(x, want, 2, 4096).replace('"', "'").replace(" />", "/>")
        self.assertIn("<tpm model='tpm-crb'><backend type='emulator' version='2.0'/></tpm>", out)
        self.assertTrue(hw.read(out)["tpm"])
        self.assertFalse(hw.read(hw.apply(out, {"tpm": False}, 2, 4096))["tpm"])

    def test_a_vm_s_hardware_lands_in_its_domain_and_reads_back(self):
        # What clean lets through, apply writes, and read finds
        # again, so the row says what the VM has.
        hw = sys.modules[self.av.__name__.rsplit(".", 1)[0] + ".vmhw"]
        x = self.av.domain_xml("bbvm-web-db", "web", 2, 2048, "/v/d.qcow2", "/v/s.iso", "bbvm-n00", mac="52:54:00:12:34:56")
        want, why = hw.clean({"cpuset": [3, 2], "mem_max_mb": 4096, "net": "lan",
                              "share": {"path": "/workspace/web/data", "tag": "project", "ro": True},
                              "devices": [{"type": "usb", "vendor": "0x046d", "product": "0xc52b"},
                                          {"type": "pci", "addr": "0000:01:00.0", "rom": "0000-01-00.0.rom"}]}, 2, 2048)
        self.assertEqual(why, "")
        out = hw.apply(x, want, 2, 2048, "enp1s0", "bbvm-n00", "/v/vbios", fsd=hw.VIRTIOFSD_WRAP).replace('"', "'").replace(" />", "/>")
        self.assertIn(f"<binary path='{hw.VIRTIOFSD_WRAP}'/>", out, "VM host's wrapper, which maps the VM's uids to the folder's owner")
        self.assertIn("<vcpupin vcpu='0' cpuset='2'/>", out)
        self.assertIn("<memballoon model='virtio'", out)
        self.assertIn("<mac address='52:54:00:12:34:56'/>", out, "its MAC kept, so a DHCP reservation holds")
        self.assertIn("<source dev='enp1s0' mode='bridge'/>", out)
        self.assertIn("<driver type='virtiofs'", out)
        self.assertIn("<readonly/>", out)
        self.assertIn("<vendor id='0x046d'/>", out)
        self.assertIn("<rom file='/v/vbios/0000-01-00.0.rom'/>", out)
        self.assertEqual(hw.rom_name("0000:01:00.0"), "0000-01-00.0.rom", "the name vbios_dump writes is one clean() takes")
        back = hw.read(out)
        self.assertEqual((back["cpuset"], back["mem_max_mb"], back["net"], back["share"]["path"], len(back["devices"])),
                         ([2, 3], 4096, "lan", "/workspace/web/data", 2))
        # Taken off again: an empty record clears what it set.
        bare = hw.read(hw.apply(out, {"cpuset": [], "mem_max_mb": 2048, "net": "project", "share": {}, "devices": []},
                                2, 2048, "enp1s0", "bbvm-n00", "/v/vbios"))
        self.assertEqual((bare["cpuset"], bare.get("mem_max_mb"), bare["net"], bare.get("share"), bare["devices"]),
                         ([], None, "project", None, []))
        self.assertIsNone(hw.clean({"share": {"path": "/etc", "tag": "project"}}, 2, 2048)[0])
        self.assertIsNone(hw.clean({"devices": [{"type": "pci", "addr": "1:2"}]}, 2, 2048)[0])

    def test_a_usb_device_is_read_off_sysfs_named_again_and_written_as_a_hostdev(self):
        # The census from a sysfs laid out as the
        # kernel's (a stick behind a controller, with a mounted partition;
        # a receiver; a hub left out), the device found again by serial or
        # port, the hostdev XML, and the numbers refreshed after a replug.
        hw = sys.modules[self.av.__name__.rsplit(".", 1)[0] + ".vmhw"]
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        pci = os.path.join(root, "devices/pci0000:00/0000:00:14.0")
        def dev(path, **files):
            os.makedirs(path, exist_ok=True)
            for k, v in files.items():
                with open(os.path.join(path, k), "w") as f:
                    f.write(v + "\n")
        dev(f"{pci}/usb1/1-3", idVendor="0781", idProduct="5583", manufacturer="SanDisk", product="Ultra Fit", serial="4C53",
            busnum="1", devnum="7", speed="5000", bDeviceClass="00")
        dev(f"{pci}/usb1/1-3/1-3:1.0/host4/target4:0:0/4:0:0:0/block/sdb")
        os.makedirs(f"{root}/bus/usb/devices", exist_ok=True)
        os.symlink("/nonexistent/usb-storage", f"{pci}/usb1/1-3/1-3:1.0/driver")
        dev(f"{pci}/usb1/1-4", idVendor="046d", idProduct="c52b", product="Receiver", busnum="1", devnum="8", speed="12", bDeviceClass="00")
        dev(f"{pci}/usb1/1-5", idVendor="05e3", idProduct="0610", product="Hub", busnum="1", devnum="9", bDeviceClass="09")
        for d in ("1-3", "1-4", "1-5"):
            os.symlink(f"{pci}/usb1/{d}", f"{root}/bus/usb/devices/{d}")
        os.makedirs(f"{root}/bus/pci/devices", exist_ok=True)
        dev(pci, **{"class": "0x0c0330", "vendor": "0x8086", "device": "0x1234"})
        os.symlink(pci, f"{root}/bus/pci/devices/0000:00:14.0")
        os.makedirs(f"{root}/kernel/iommu_groups/7/devices", exist_ok=True)
        os.symlink(f"{root}/kernel/iommu_groups/7", f"{pci}/iommu_group")
        from unittest import mock
        with mock.patch.object(hw, "_mounts", return_value={"/dev/sdb1": "/mnt/x"}), mock.patch.object(hw, "_lan_pci", return_value=""):
            got = hw.host_hw(root)
        usb = {u["port"]: u for u in got["usb"]}
        self.assertEqual(sorted(usb), ["1-3", "1-4"], "the hub is the host's own")
        st = usb["1-3"]
        self.assertEqual((st["name"], st["serial"], st["bus"], st["dev"], st["speed"], st["driver"], st["ctl"]),
                         ("SanDisk Ultra Fit", "4C53", 1, 7, "5000", "usb-storage", "0000:00:14.0"))
        self.assertEqual(st["use"], ["sdb1 is mounted at /mnt/x"])
        self.assertEqual(usb["1-4"]["use"], [])
        ctl = got["pci"][0]
        self.assertEqual((ctl["addr"], ctl["group"], ctl["host"]), ("0000:00:14.0", "7", "sdb1 is mounted at /mnt/x"), "the controller carries what the host uses")
        self.assertTrue(got["iommu"])
        # Named again: by serial among alike ones, by port with no serial.
        twins = [dict(st, serial="A", port="1-1", dev=3), dict(st, serial="B", port="1-2", dev=4), dict(st, serial="", port="1-6", dev=5), dict(st, serial="", port="1-7", dev=6)]
        self.assertEqual(hw.usb_find(twins, {"vendor": st["vendor"], "product": st["product"], "serial": "B"})["dev"], 4)
        self.assertEqual(hw.usb_find(twins, {"vendor": st["vendor"], "product": st["product"], "serial": "", "port": "1-7"})["dev"], 6)
        self.assertIsNone(hw.usb_find(twins, {"vendor": "0x0000", "product": "0x0000"}))
        self.assertIsNone(hw.usb_want({"vendor": "0781", "product": "0x5583"}))
        self.assertIsNone(hw.usb_want({"vendor": "0x0781", "product": "0x5583", "port": "../x"}))
        # The hostdev: optional at start, and by its numbers when alike.
        x = hw.usb_hostdev(st).replace('"', "'").replace(" />", "/>")
        self.assertIn("<source startupPolicy='optional'><vendor id='0x0781'/><product id='0x5583'/></source>", x)
        self.assertIn("<address bus='1' device='7'/>", hw.usb_hostdev(st, by_address=True).replace('"', "'").replace(" />", "/>"))
        dom = f"<domain><devices>{hw.usb_hostdev(st, by_address=True)}</devices></domain>"
        kept = [{"vendor": "0x0781", "product": "0x5583", "serial": "4C53", "port": "1-3"}]
        idle = dict(st, use=[])
        self.assertIsNone(hw.usb_refresh(dom, kept, [idle]), "still where it was")
        moved = hw.usb_refresh(dom, kept, [dict(idle, dev=12)])
        self.assertIn('device="12"', moved)
        self.assertIn('bus="1" device="0"', hw.usb_refresh(dom, kept, [st]), "mounted on the host since: the VM starts without it")
        self.assertIsNone(hw.usb_refresh(dom, kept, []), "pulled out: its numbers stay, and the source is optional")
        # Given with no serial, by its port, and pulled out; the stick the
        # host boots from is the same model and has no serial either. The
        # hostdev is never pointed at it, and where a boot handed it the
        # numbers the given one had, the hostdev is pointed at no device.
        bare = dict(st, serial="", use=[])
        kept = [{"vendor": "0x0781", "product": "0x5583", "serial": "", "port": "1-3"}]
        boot = dict(bare, port="1-9", dev=11, use=["the host boots from it (sdb1 is /)"])
        self.assertIsNone(hw.usb_refresh(dom, kept, [boot]), "the host's own stick is nobody's to take")
        parked = hw.usb_refresh(dom, kept, [dict(boot, dev=7)])
        self.assertIn('bus="1" device="0"', parked)
        self.assertIn('device="12"', hw.usb_refresh(dom, kept, [boot, dict(bare, dev=12)]), "back in its port beside the host's")
        # Two alike given: each hostdev at its own device, the one that is
        # right already left alone, never both at one.
        two = f"<domain><devices>{hw.usb_hostdev(dict(bare, dev=7), by_address=True)}{hw.usb_hostdev(dict(bare, dev=8), by_address=True)}</devices></domain>"
        kept2 = [dict(kept[0]), dict(kept[0], port="1-4")]
        again = hw.usb_refresh(two, kept2, [dict(bare, port="1-3", dev=21), dict(bare, port="1-4", dev=8)])
        self.assertEqual(sorted(a.get("device") for a in ET.fromstring(again).iter("address")), ["21", "8"])

    def test_a_vm_is_refused_what_the_host_needs(self):
        # Its LAN card, a disk controller with a disk mounted, a card
        # in an IOMMU group with one of those, and a USB device it uses.
        from unittest import mock
        hw = sys.modules[self.av.__name__.rsplit(".", 1)[0] + ".vmhw"]
        a = object.__new__(self.agent.Agent)
        said = []

        class Job:
            def say(self, x):
                said.append(x)
        pci = [{"addr": "0000:03:00.0", "group": "12", "driver": "igc", "host": "the host's LAN interface"},
               {"addr": "0000:03:00.1", "group": "12", "driver": "", "host": ""},
               {"addr": "0000:00:17.0", "group": "5", "driver": "ahci", "host": "the host boots from it (sda1 is /)"},
               {"addr": "0000:01:00.0", "group": "1", "driver": "vfio-pci", "host": ""}]
        stick = {"vendor": "0x0781", "product": "0x5583", "name": "SanDisk Ultra Fit", "use": []}
        boot = {"vendor": "0x0951", "product": "0x1666", "name": "Kingston DataTraveler", "use": ["the host boots from it (sdb1 is /)"]}
        with mock.patch.object(hw, "host_hw", return_value={"usb": [stick, boot], "pci": pci, "cpus": [], "iommu": True}):
            ok = lambda *devs: a._vm_hw_ok(Job(), {"devices": list(devs)})  # noqa: E731
            self.assertFalse(ok({"type": "pci", "addr": "0000:03:00.0"}))
            self.assertIn("host's own: the host's LAN interface", said[-1])
            self.assertFalse(ok({"type": "pci", "addr": "0000:00:17.0"}))
            self.assertIn("boots from it", said[-1])
            self.assertFalse(ok({"type": "pci", "addr": "0000:03:00.1"}))
            self.assertIn("shares IOMMU group 12 with 0000:03:00.0", said[-1])
            self.assertFalse(ok({"type": "usb", "vendor": "0x0951", "product": "0x1666"}))
            self.assertIn("the host uses Kingston DataTraveler", said[-1])
            self.assertTrue(ok({"type": "pci", "addr": "0000:01:00.0"}, {"type": "usb", "vendor": "0x0781", "product": "0x5583"}))

    def test_what_the_agent_writes_in_the_vms_folder_is_written_as_its_account(self):
        # On a node that is not the controller's own machine the VMs'
        # folder is the jobs account's, and the agent is root: each file it
        # writes there is made as that account (fs_holds) and as a new file,
        # so a link the account left at the name is never written through.
        import base64
        import contextlib
        from unittest import mock
        hw = sys.modules[self.av.__name__.rsplit(".", 1)[0] + ".vmhw"]
        vmdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, vmdir, True)
        dd = os.path.join(vmdir, "disks")
        os.makedirs(dd)
        who = {"user": 4242, "group": 4242}
        acting, made = [], {}

        @contextlib.contextmanager
        def held(w):
            acting.append(w)
            try:
                yield
            finally:
                acting.pop()
        real = os.open

        def spy(path, flags, mode=0o777, **kw):
            if str(path).startswith(vmdir) and flags & (os.O_WRONLY | os.O_RDWR):
                made[os.path.relpath(str(path), vmdir)] = (list(acting), bool(flags & os.O_EXCL))
            return real(path, flags, mode, **kw)
        a = object.__new__(self.agent.Agent)
        a.state = {}
        job = mock.Mock()
        stick = {"vendor": "0x0781", "product": "0x5583", "name": "Stick", "serial": "4C53", "port": "1-3", "bus": 1, "dev": 7, "use": []}
        dom = f"<domain><devices>{hw.usb_hostdev(stick, by_address=True)}</devices></domain>"
        target = os.path.join(vmdir, "shadow")
        with open(target, "w") as f:
            f.write("root's\n")
        os.symlink(target, os.path.join(dd, "bbvm-web-db.xml"))

        def run(argv, **kw):
            return subprocess.CompletedProcess(argv, 0, dom if "dumpxml" in argv else "shut off\n" if "domstate" in argv else "", "")

        def tool(inner, j, argv, w, timeout=300, say=True):
            with open(argv[argv.index("-output") + 1], "wb") as f:
                f.write(b"cidata")
            return 0
        with mock.patch.object(self.av, "VM_DIR", vmdir), mock.patch.object(self.av, "fs_holds", held), \
                mock.patch.object(self.av.os, "open", spy), mock.patch.object(self.av.subprocess, "run", side_effect=run), \
                mock.patch.object(self.av, "_run", return_value=""), \
                mock.patch.object(hw, "host_hw", return_value={"usb": [dict(stick, dev=9)], "pci": [], "cpus": [], "iommu": False}):
            self.assertEqual(a._vm_usb(job, {"usb": stick}, "bbvm-web-db", who, give=True), ("succeeded", 0))
            self.assertEqual(a._vm_start(job, {}, "bbvm-web-db", who), ("succeeded", 0))
            with mock.patch.object(self.av.shutil, "which", side_effect=lambda t: "/usr/bin/genisoimage" if t == "genisoimage" else None), \
                    mock.patch.object(self.av.VmsMixin, "_vm_run", tool):
                self.assertTrue(a._vm_seed(job, os.path.join(dd, "bbvm-web-db-seed.iso"), "db", "builder", [], who))
            rom = base64.b64encode(b"\x55\xaa" + b"\0" * 4000).decode()
            self.assertEqual(a._vm_vbios(job, {"addr": "0000:01:00.0", "rom": rom}, "", who), ("succeeded", 0))
        for name in ("disks/bbvm-web-db.hostdev.xml", "disks/bbvm-web-db.usb.json", "disks/bbvm-web-db.xml",
                     "disks/bbvm-web-db-seed.iso.new", "vbios/0000-01-00.0.rom.new"):
            self.assertEqual(made.get(name), ([who], True), name)
        self.assertEqual(open(target).read(), "root's\n", "the file a link at a VM's XML named is as it was")
        self.assertFalse(os.path.islink(os.path.join(dd, "bbvm-web-db.xml")))
        self.assertEqual(open(os.path.join(dd, "bbvm-web-db-seed.iso"), "rb").read(), b"cidata")

    def test_a_seed_with_the_enroll_script_is_its_owners_alone_and_goes_once_spent(self):
        # The seed of a VM made a node carries the controller's enroll
        # script and its token: no other account of the machine reads it,
        # and it leaves the VM's drive and the disk at the next start, stop
        # or restart; a seed with keys alone is as it was, and stays.
        from unittest import mock
        vmdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, vmdir, True)
        dd = os.path.join(vmdir, "disks")
        os.makedirs(dd)
        a = object.__new__(self.agent.Agent)
        a.state = {}
        a.drop_privileges = lambda kw: {}
        a.hello_again = lambda why: None
        job = mock.Mock()
        ran = []

        def tool(inner, j, argv, w, timeout=300, say=True):
            ran.append(argv)
            if "-output" in argv:
                with open(argv[argv.index("-output") + 1], "wb") as out, open(argv[-2], "rb") as ud:
                    out.write(b"\0" * 4096 + ud.read())
            return 0
        state = {"now": "shut off"}

        def sub(argv, **kw):
            return subprocess.CompletedProcess(argv, 0, state["now"] + "\n" if "domstate" in argv else "", "")
        node, plain = os.path.join(dd, "bbvm-web-node-seed.iso"), os.path.join(dd, "bbvm-web-db-seed.iso")
        with mock.patch.object(self.av, "VM_DIR", vmdir), mock.patch.object(self.av.VmsMixin, "_vm_run", tool), \
                mock.patch.object(self.av.subprocess, "run", side_effect=sub), mock.patch.object(self.av, "own_here", return_value=True), \
                mock.patch.object(self.av.os.path, "isdir", return_value=True), \
                mock.patch.object(self.av.shutil, "which", side_effect=lambda t: "/usr/bin/" + t if t in ("genisoimage", "virsh") else None):
            self.assertTrue(a._vm_seed(job, node, "node", "builder", [], {}, self.av.ENROLL_HEAD + "x\ntoken=SECRET\n"))
            self.assertTrue(a._vm_seed(job, plain, "db", "builder", [], {}))
            self.assertEqual((os.stat(node).st_mode & 0o777, os.stat(plain).st_mode & 0o777), (0o600, 0o644))
            del ran[:]
            a.vm(job, {"action": "start", "domain": "bbvm-web-db"})
            self.assertFalse(any("change-media" in x for x in ran))
            self.assertTrue(os.path.exists(plain))
            a.vm(job, {"action": "snapshot", "domain": "bbvm-web-node", "snapshot": "s1"})
            self.assertTrue(os.path.exists(node), "only a start, a stop or a restart takes it")
            state["now"] = "running"
            a.vm(job, {"action": "restart", "domain": "bbvm-web-node"})
            self.assertIn(self.av.VIRSH + ["change-media", "bbvm-web-node", "sda", "--eject", "--config", "--live"], ran)
            self.assertFalse(os.path.exists(node))

    def test_a_card_is_woken_for_its_vbios_only_when_nothing_else_has_it(self):
        # The throwaway VM takes the card from whatever holds it: not
        # started for a card this machine's own driver has, nor for one a
        # running VM holds; where it is started, every step has a time
        # limit, the domain is taken away again when a step hangs, and it
        # is of this machine's own architecture.
        from unittest import mock
        hw = sys.modules[self.av.__name__.rsplit(".", 1)[0] + ".vmhw"]
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        addr = "0000:01:00.0"
        dev = f"{root}/bus/pci/devices/{addr}"
        os.makedirs(dev)
        for k, v in (("class", "0x030000\n"), ("rom", "")):
            with open(f"{dev}/{k}", "w") as f:
                f.write(v)
        out = os.path.join(root, "vbios")
        held = ("<domain><devices><hostdev mode='subsystem' type='pci' managed='yes'><source>"
                "<address domain='0x0000' bus='0x01' slot='0x00' function='0x0'/></source></hostdev></devices></domain>")
        ran, said, running, defined = [], [], [], []

        def sub(argv, **kw):
            verb = argv[3]
            ran.append((verb, kw.get("timeout")))
            if verb == "define":
                defined.append(open(argv[4]).read())
            if verb == "start" and "hangs" in running:
                raise subprocess.TimeoutExpired(argv, kw["timeout"])
            text = "\n".join(n for n in running if n != "hangs") + "\n" if verb == "list" else held if verb == "dumpxml" else ""
            return subprocess.CompletedProcess(argv, 0, text, "")

        def dump():
            del ran[:], said[:]
            with mock.patch.object(hw.subprocess, "run", side_effect=sub), mock.patch.object(hw.time, "sleep", lambda s: None):
                return hw.vbios_dump(addr, out, said.append, sys_root=root)
        os.symlink("/nonexistent/drivers/nvidia", f"{dev}/driver")
        self.assertEqual(dump(), "")
        self.assertEqual(ran, [])
        self.assertIn("this machine's own driver (nvidia) has the card", "".join(said))
        os.unlink(f"{dev}/driver")
        os.symlink("/nonexistent/drivers/vfio-pci", f"{dev}/driver")
        running.append("bbvm-web-games")
        self.assertEqual(dump(), "")
        self.assertEqual([v for v, _ in ran], ["list", "dumpxml"])
        self.assertIn("bbvm-web-games is running with the card", "".join(said))
        del running[:]
        self.assertEqual(dump(), "")
        self.assertEqual([v for v, _ in ran], ["list", "define", "start", "destroy", "undefine"])
        self.assertTrue(all(t for _, t in ran), ran)
        self.assertIn(f"arch='{os.uname().machine}'", defined[-1])
        running.append("hangs")
        self.assertEqual(dump(), "")
        self.assertEqual([v for v, _ in ran][-3:], ["start", "destroy", "undefine"])
        self.assertEqual(os.listdir(out), [], "the throwaway VM's file does not stay")

    def test_a_vm_goes_on_the_lan_only_by_an_interface_the_host_has(self):
        # A host with no default route has no interface to name: the ask is
        # refused in a sentence, and the XML is never written with an empty
        # one, which libvirt would define and then fail to start.
        from unittest import mock
        hw = sys.modules[self.av.__name__.rsplit(".", 1)[0] + ".vmhw"]
        a = object.__new__(self.agent.Agent)
        said = []

        class Job:
            def say(self, x):
                said.append(x)
        with mock.patch.object(hw, "host_hw", return_value={"usb": [], "pci": [], "cpus": [], "iommu": False}):
            with mock.patch.object(self.av, "lan_iface", return_value=""):
                self.assertFalse(a._vm_hw_ok(Job(), {"net": "lan"}))
                self.assertEqual(said, ["refused: this machine has no default route to put a VM on the LAN by\n"])
                self.assertTrue(a._vm_hw_ok(Job(), {"net": "project"}))
            with mock.patch.object(self.av, "lan_iface", return_value="enp1s0"):
                self.assertTrue(a._vm_hw_ok(Job(), {"net": "lan"}))
        dom = self.av.domain_xml("bbvm-web-db", "web", 2, 2048, "/v/d.qcow2", "/v/s.iso", "bbvm-n00")
        with self.assertRaises(ValueError):
            hw.apply(dom, {"net": "lan"}, 2, 2048, lan="", network="bbvm-n00")
        self.assertIn('dev="enp1s0"', hw.apply(dom, {"net": "lan"}, 2, 2048, lan="enp1s0", network="bbvm-n00"))

    def test_a_usb_give_attaches_live_and_keeps_the_device_by_name(self):
        # Give runs virsh attach-device --persistent with the
        # hostdev, keeps the device by name beside the disk, and says now or
        # at the next start; take detaches it; the refusals say why.
        from unittest import mock
        hw = sys.modules[self.av.__name__.rsplit(".", 1)[0] + ".vmhw"]
        vmdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, vmdir, True)
        os.makedirs(os.path.join(vmdir, "disks"))
        a = object.__new__(self.agent.Agent)
        a.state = {}
        said, ran = [], []

        class Job:
            def say(self, x):
                said.append(x)
        stick = {"vendor": "0x0781", "product": "0x5583", "name": "SanDisk Ultra Fit", "serial": "4C53", "port": "1-3", "bus": 1, "dev": 7, "use": []}
        boot = dict(stick, serial="BOOT", port="1-4", dev=8, use=["the host boots from it (sda1 is /)"])
        state = {"domstate": "running\n"}

        def run(argv, **kw):
            ran.append(argv)
            out = state["domstate"] if "domstate" in argv else ""
            return subprocess.CompletedProcess(argv, 0, out, "")
        with mock.patch.object(self.av, "VM_DIR", vmdir), mock.patch.object(self.av.subprocess, "run", side_effect=run), \
                mock.patch.object(self.av, "_run", return_value="bbvm-web-db\nbbvm-web-other\n"), \
                mock.patch.object(hw, "host_hw", return_value={"usb": [stick, boot], "pci": [], "cpus": [], "iommu": False}), \
                mock.patch.object(self.av, "lan_iface", return_value="eth0"):
            who = {}
            give = lambda usb: a._vm_usb(Job(), {"usb": usb}, "bbvm-web-db", who, give=True)  # noqa: E731
            self.assertEqual(give({"vendor": "0781"}), ("failed", 64))
            self.assertEqual(give({"vendor": "0x0781", "product": "0x5583", "serial": "BOOT"}), ("failed", 75))
            self.assertIn("boots from it", said[-1])
            self.assertEqual(give({"vendor": "0x1111", "product": "0x2222"}), ("failed", 66))
            self.assertEqual(give({"vendor": "0x0781", "product": "0x5583", "serial": "4C53", "name": "SanDisk Ultra Fit"}), ("succeeded", 0))
            attach = next(x for x in ran if "attach-device" in x)
            self.assertEqual(attach[-1], "--persistent")
            with open(attach[-2]) as f:
                xml = f.read()
            self.assertIn('bus="1" device="7"', xml, "two alike here: by its numbers")
            self.assertEqual(self.av.usb_kept("bbvm-web-db")[0]["serial"], "4C53")
            self.assertIn("now, and keeps it at its next start", said[-1])
            # Another VM holds it now: refused by name.
            self.av.usb_keep("bbvm-web-other", [{"vendor": "0x0781", "product": "0x5583", "serial": "BOOT", "port": "1-4"}])
            self.av.usb_keep("bbvm-web-db", [])
            self.assertEqual(give({"vendor": "0x0781", "product": "0x5583", "serial": "BOOT"}), ("failed", 75))
            self.av.usb_keep("bbvm-web-other", [])
            self.av.usb_keep("bbvm-web-db", [{"vendor": "0x0781", "product": "0x5583", "serial": "4C53", "port": "1-3", "name": "SanDisk Ultra Fit"}])
            # Taken back, the stick pulled out meanwhile: struck off the list.
            state["domstate"] = "shut off\n"
            with mock.patch.object(hw, "host_hw", return_value={"usb": [boot], "pci": [], "cpus": [], "iommu": False}):
                self.assertEqual(a._vm_usb(Job(), {"usb": {"vendor": "0x0781", "product": "0x5583", "serial": "4C53"}}, "bbvm-web-db", who, give=False),
                                 ("succeeded", 0))
            self.assertIn("detach-device", ran[-1])
            self.assertEqual(self.av.usb_kept("bbvm-web-db"), [])
            self.assertIn("the host's again", said[-1])
            # The start of a VM given a device by its numbers points the
            # hostdev at where the device is now.
            self.av.usb_keep("bbvm-web-db", [{"vendor": "0x0781", "product": "0x5583", "serial": "4C53", "port": "1-3", "name": "SanDisk Ultra Fit"}])
            dom = f"<domain><devices>{hw.usb_hostdev(stick, by_address=True)}</devices></domain>"
            with mock.patch.object(hw, "host_hw", return_value={"usb": [dict(stick, dev=12), boot], "pci": [], "cpus": [], "iommu": False}), \
                    mock.patch.object(self.av.subprocess, "run", side_effect=lambda argv, **kw: ran.append(argv) or subprocess.CompletedProcess(argv, 0, dom if "dumpxml" in argv else "", "")):
                self.assertEqual(a._vm_start(Job(), {}, "bbvm-web-db", who), ("succeeded", 0))
            self.assertTrue(any("define" in x for x in ran[-4:]), ran[-4:])
            with open(os.path.join(vmdir, "disks", "bbvm-web-db.xml")) as f:
                self.assertIn('device="12"', f.read())

    def test_the_domain_carries_its_marker_and_a_screen_on_a_socket_of_its_own(self):
        x = self.av.domain_xml("bbvm-web-db", "web", 2, 2048, "/v/d.qcow2", "/v/s.iso", "bbvm-n00")
        self.assertIn(f"<bb:vm xmlns:bb='{self.av.META_NS}' project='web'/>", x.replace('"', "'"))
        self.assertIn("host-passthrough", x)
        u = self.av.domain_xml("bbvm-web-db", "web", 2, 2048, "/v/d.qcow2", "/v/s.iso", "bbvm-n00", boot="uefi",
                               fw=("/usr/share/OVMF/OVMF_CODE_4M.fd", "/usr/share/OVMF/OVMF_VARS_4M.fd"), nvram="/v/d_VARS.fd")
        self.assertIn("<loader readonly='yes' type='pflash'>/usr/share/OVMF/OVMF_CODE_4M.fd</loader>", u)
        self.assertIn("<nvram format='qcow2'>/v/d_VARS.fd</nvram>", u, "qcow2, which a UEFI VM's snapshot needs")
        self.assertIn("machine='q35'", u)
        self.assertNotIn("<loader", x)
        # A screen for the dock, on a socket libvirt makes in the
        # domain's own folder: the agent's relay is the only way to it,
        # where a loopback port was any account's of the machine to dial.
        self.assertIn("<graphics type='vnc'><listen type='socket'/></graphics>", x)
        self.assertNotIn("127.0.0.1", x)
        self.assertIn("discard='unmap'", x)
        i = self.av.domain_xml("bbvm-web-win", "web", 2, 4096, "/v/w.qcow2", "/v/iso/ubuntu.iso", "bbvm-n00",
                               installer=True, extra=["/v/w-d1.qcow2"], mac="52:54:00:12:34:56", vnc_pw="s3cret")
        self.assertIn("<boot dev='cdrom'/><boot dev='hd'/>", i)
        self.assertIn("<target dev='vdb' bus='virtio'/><serial>bb", i)
        self.assertIn("-vdb</serial>", i)
        self.assertIn("<mac address='52:54:00:12:34:56'/>", i.replace('"', "'"))
        self.assertIn("<graphics type='vnc' passwd='s3cret'><listen type='socket'/></graphics>", i.replace('"', "'"))
        # A VM made a node is on the LAN by the host's own interface, where
        # the controller reaches it (behind the NAT it was not).
        self.assertIn("<source network='bbvm-n00'/>", x.replace('"', "'"))
        n = self.av.domain_xml("bbvm-web-db", "web", 2, 2048, "/v/d.qcow2", "/v/s.iso", "bbvm-n00", lan="enp1s0")
        self.assertIn("<interface type='direct'><source dev='enp1s0' mode='bridge'/>", n.replace('"', "'"))
        self.assertNotIn("bbvm-n00", n)
        ud = self.av.user_data("db", "builder", [KEY])
        self.assertIn("ssh_pwauth: false", ud)
        self.assertIn("    uid: 2000", ud, "one uid on every image, the one a shared folder's files are inside")
        # bash brought in where the image has none (Alpine), and the enroll
        # started from sh, which every image has.
        self.assertIn("apk add --no-cache bash sudo", ud)
        self.assertNotIn("bb-enroll", ud)
        en = self.av.user_data("db", "builder", [KEY], self.av.ENROLL_HEAD + "x")
        self.assertIn("[sh, -c, 'command -v bash", en)
        self.assertIn("bash /root/bb-enroll.sh", en)
        # Alpine's account takes its key, and the whole stays YAML cloud-init reads.
        self.assertIn('sed -i "s/^builder:!/builder:*/" /etc/shadow', ud)
        try:
            import yaml
        except ImportError:
            return
        self.assertEqual(yaml.safe_load(en)["runcmd"][0][0], "sh")
        self.assertIn(json.dumps(KEY), ud)

    def test_a_screen_on_the_loopback_moves_to_a_socket_at_the_next_start(self):
        from unittest import mock
        hw = sys.modules[self.av.__name__.rsplit(".", 1)[0] + ".vmhw"]
        old = ("<domain><name>bbvm-web-db</name><devices><graphics type='vnc' port='-1' autoport='yes' listen='127.0.0.1' passwd='s3cret' keymap='en-us'>"
               "<listen type='address' address='127.0.0.1'/></graphics><video/></devices></domain>")
        moved = hw.screen_private(old)
        g = ET.fromstring(moved).find("devices/graphics")
        self.assertEqual(dict(g.attrib), {"type": "vnc", "passwd": "s3cret", "keymap": "en-us"}, "the password and the rest are kept")
        self.assertEqual([dict(x.attrib) for x in g.findall("listen")], [{"type": "socket"}])
        self.assertIsNone(hw.screen_private(moved), "already there: nothing to define again")
        # One somebody pointed at the LAN is theirs, and one with no screen has none to move.
        lan = old.replace("127.0.0.1", "0.0.0.0")
        self.assertIsNone(hw.screen_private(lan))
        self.assertIsNone(hw.screen_private("<domain><devices><video/></devices></domain>"))
        self.assertIsNone(hw.screen_private("not xml"))
        # ...at the VM's next start, with no USB device kept for it.
        with tempfile.TemporaryDirectory() as vmdir:
            os.makedirs(os.path.join(vmdir, "disks"))
            self.av.VM_DIR = vmdir
            a = object.__new__(self.agent.Agent)
            ran = []

            class Job:
                def say(self, t):
                    pass

            def run(argv, **kw):
                ran.append(argv)
                return subprocess.CompletedProcess(argv, 0, old if "dumpxml" in argv else "", "")
            with mock.patch.object(self.av.subprocess, "run", side_effect=run):
                self.assertEqual(a._vm_start(Job(), {}, "bbvm-web-db", {}), ("succeeded", 0))
            self.assertIn("--security-info", next(x for x in ran if "dumpxml" in x), "read with its password, or the move would drop it")
            self.assertTrue(any("define" in x for x in ran), ran)
            with open(os.path.join(vmdir, "disks", "bbvm-web-db.xml")) as f:
                kept = f.read()
            self.assertIn('passwd="s3cret"', kept)
            self.assertIn('<listen type="socket"', kept)
            # Started again as it is now, nothing is defined a second time.
            ran.clear()
            with mock.patch.object(self.av.subprocess, "run", side_effect=lambda argv, **kw: ran.append(argv) or subprocess.CompletedProcess(argv, 0, kept if "dumpxml" in argv else "", "")):
                self.assertEqual(a._vm_start(Job(), {}, "bbvm-web-db", {}), ("succeeded", 0))
            self.assertFalse(any("define" in x for x in ran), ran)

    def test_a_start_of_one_that_runs_is_done_and_starts_nothing(self):
        from unittest import mock
        a = object.__new__(self.agent.Agent)
        ran, said = [], []
        job = mock.Mock(say=said.append)

        def run(argv, **kw):
            ran.append(argv)
            return subprocess.CompletedProcess(argv, 0, "running\n" if "domstate" in argv else "", "")
        with mock.patch.object(self.av.subprocess, "run", side_effect=run):
            self.assertEqual(a._vm_start(job, {}, "bbvm-web-db", {}), ("succeeded", 0))
        self.assertEqual(said, ["bbvm-web-db is running already\n"])
        self.assertFalse(any("start" in x for x in ran), ran)

    def test_a_running_vm_s_screen_is_found_on_its_socket_or_its_old_port(self):
        from unittest import mock
        hw = sys.modules[self.av.__name__.rsplit(".", 1)[0] + ".vmhw"]
        live = ("<domain><devices><graphics type='vnc' socket='/var/lib/libvirt/qemu/domain-3-bbvm-web-db/vnc.sock'>"
                "<listen type='socket' socket='/var/lib/libvirt/qemu/domain-3-bbvm-web-db/vnc.sock'/></graphics></devices></domain>")
        self.assertEqual(hw.screen_at(live), ("unix", "/var/lib/libvirt/qemu/domain-3-bbvm-web-db/vnc.sock"))
        was = "<domain><devices><graphics type='vnc' port='5903' autoport='yes' listen='127.0.0.1'><listen type='address' address='127.0.0.1'/></graphics></devices></domain>"
        self.assertEqual(hw.screen_at(was), ("tcp", 5903), "one started before the move is reached where it is until its next start")
        for none in ("<domain><devices/></domain>", "", was.replace("127.0.0.1", "0.0.0.0"), was.replace("5903", "-1"),
                     "<domain><devices><graphics type='spice' port='5900' listen='127.0.0.1'/></devices></domain>"):
            self.assertIsNone(hw.screen_at(none), none)
        # The relay dials what the live XML names: the socket itself.
        scr = sys.modules[self.av.__name__.rsplit(".", 1)[0] + ".screen"]
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "vnc.sock")
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            srv.bind(path)
            srv.listen(1)
            self.addCleanup(srv.close)
            with mock.patch.object(scr, "_run", return_value=live.replace("/var/lib/libvirt/qemu/domain-3-bbvm-web-db/vnc.sock", path)):
                c = scr.vnc_dial("bbvm-web-db")
            self.assertEqual(c.family, socket.AF_UNIX)
            c.close()
            with mock.patch.object(scr, "_run", return_value=""):
                self.assertIsNone(scr.vnc_dial("bbvm-web-db"), "not running: no XML, no screen")
            srv.close()
            os.unlink(path)
            with mock.patch.object(scr, "_run", return_value=live.replace("/var/lib/libvirt/qemu/domain-3-bbvm-web-db/vnc.sock", path)):
                with self.assertRaises(OSError):
                    scr.vnc_dial("bbvm-web-db")


class Record(unittest.TestCase):
    """A VMs' record that is JSON and not an object reads as empty, kept
    aside, where it raised and took the VMs page with it."""

    def test_a_record_that_is_not_an_object_reads_as_empty(self):
        import contextlib
        import io
        d = tempfile.mkdtemp()
        vms.configure(state=d, write_json=lambda p, x: p.write_text(json.dumps(x)), node=lambda nid: None,
                      node_list=list, job_add=lambda *a, **k: {}, audit=lambda *a: None, prefs_get=lambda p: {})
        for bad in ("[]", "null", '{"vms": [], "nets": 3}'):
            vms._file().write_text(bad)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(vms._load(), {"vms": {}, "nets": {}}, bad)


class SessionsReachTheirSpacesVms(unittest.TestCase):
    """A session reaches the VMs of every repository of its space on a node,
    and no other space's (vms.with_nets, what the agent's session rules are filled from)."""

    def test_a_sibling_repository_s_vms_are_the_space_s(self):
        was = vms.nets_on
        self.addCleanup(setattr, vms, "nets_on", was)
        vms.nets_on = lambda nid: {"bed": "10.232.0.0/24", "other": "10.233.0.0/24"} if nid == "n1" else {}
        space = {"app": ["app", "bed"], "bed": ["app", "bed"], "other": ["other"]}
        got = vms.with_nets("n1", {"app": {"compose": {"app-dev"}}}, lambda p: space.get(p))
        self.assertEqual(got["app"], {"compose": {"app-dev"}, "vmnets": ["10.232.0.0/24"]}, "a session started in app reaches bed's VMs")
        self.assertEqual(got["bed"]["vmnets"], ["10.232.0.0/24"])
        self.assertEqual(got["other"]["vmnets"], ["10.233.0.0/24"], "another space's stays its own")
        # With nobody to say which repositories a space has, a project's VMs are its own alone, as before.
        self.assertEqual(vms.with_nets("n1", {}), {"bed": {"vmnets": ["10.232.0.0/24"]}, "other": {"vmnets": ["10.233.0.0/24"]}})
        self.assertEqual(vms.with_nets("n2", {"app": {}}), {"app": {}})

if __name__ == "__main__":
    unittest.main()


class Verbs(unittest.TestCase):
    """aerie vm's hardware words: what is named is sent, none takes it
    off, and what is not a hardware word is left for the verb."""

    def setUp(self):
        import importlib.util
        lib = os.path.join(HERE, "..", "..", "lib")
        sys.path.insert(0, lib)
        spec = importlib.util.spec_from_file_location("vm_verbs", os.path.join(lib, "vm-verbs.py"))
        self.v = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.v)

    def test_hardware_words(self):
        hw, left = self.v.hw_opts(["--os", "debian", "--pin", "2,3", "--mem-max", "8G", "--share", "/data/", "--ro",
                                   "--autostart", "--why", "x"], ("--autostart",))
        self.assertEqual(hw, {"cpuset": [2, 3], "mem_max_mb": 8192, "share": {"path": "data", "ro": True}})
        self.assertEqual(left, ["--os", "debian", "--autostart", "--why", "x"])
        self.assertEqual(self.v.hw_opts(["--pin", "none", "--mem-max", "none", "--share", "none"], ())[0],
                         {"cpuset": [], "mem_max_mb": 0, "share": {}})
        self.assertEqual(self.v.hw_said({"hw": {"cpuset": [2, 3], "net": "lan"}, "autostart": True}),
                         "pinned to threads 2, 3 · on the LAN · starts with its host")


class Ask(unittest.TestCase):
    """A session's VM change asked of the administrators shows them the
    hardware in aerie vm's own words, and keeps what the Allow will need."""

    def test_the_bell_says_what_is_asked(self):
        import phone
        seen = {}
        self.addCleanup(setattr, phone, "_queue", phone._queue)
        phone._queue = lambda kind, why, shown, *a, **kw: seen.update(shown=shown, extra=kw.get("extra")) or {"id": 1}
        phone.ask_vm("pin it", "web", {"action": "hardware", "name": "db", "hw": {"cpuset": [2, 3], "mem_max_mb": 0,
                                                                                  "share": {"path": "data", "ro": True}}}, "s")
        self.assertEqual(seen["shown"][-7:], ["--pin", "2,3", "--mem-max", "none", "--share", "data", "--ro"])
        phone.ask_vm("bigger", "web", {"action": "disk-grow", "name": "db", "disk": "vdb", "gb": 60}, "s")
        self.assertEqual((seen["shown"][-2:], seen["extra"]["vm"]["gb"], seen["extra"]["vm"]["disk"]), (["vdb", "60G"], 60, "vdb"))
        # A USB device to a VM, as aerie vm usb names it.
        phone.ask_vm("the stick", "web", {"action": "usb-give", "name": "db", "usb": {"vendor": "0x0781", "product": "0x5583", "serial": "4C53"}}, "s")
        self.assertEqual(seen["shown"], ["vm", "usb", "db", "give", "0781:5583:4C53"])
        self.assertEqual(seen["extra"]["vm"]["usb"]["serial"], "4C53")
        phone.ask_vm("back", "web", {"action": "usb-take", "name": "db", "usb": {"vendor": "0x0781", "product": "0x5583", "port": "1-3"}}, "s")
        self.assertEqual(seen["shown"], ["vm", "usb", "db", "take", "0781:5583", "--port", "1-3"])
