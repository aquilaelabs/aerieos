"""A node's features: bb-sandbox's feature command checks its verb and
id before it touches the machine, the controller queues the install as a
system job and refuses what could only fail with the reason the Features
section shows, and the agent hands bb-sandbox nothing outside its table."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import nodes  # noqa: E402
sys.path.append(os.path.join(HERE, "..", "..", "lib"))
import product  # noqa: E402  (the product's names)

PROVISIONER = os.path.join(HERE, "..", "..", "..", "nodes", "provision-linux.sh")
CENSUS = {"cpu": 2, "mem_mb": 4096, "arch": "x86_64", "system": "linux", "administers": True, "sandbox": True,
          "features": {"vmhost": {"installed": False, "kvm": True, "libvirt": "10.0.0"},
                       "firewall": {"installed": False}}}


class Helper(unittest.TestCase):
    """bb-sandbox feature, run as the bash it is, with id standing in for
    root: an unknown verb or feature is refused by name before anything."""
    def setUp(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        with open(PROVISIONER, encoding="utf-8") as f:
            m = re.search(r"^cat > \"\$BBSANDBOX_TMP\" <<'BBSANDBOX'\n(.*?)^BBSANDBOX$", f.read(), re.S | re.M)
        self.helper = os.path.join(d, "bb-sandbox")
        with open(self.helper, "w", encoding="utf-8") as f:
            f.write(m.group(1))
        os.mkdir(os.path.join(d, "bin"))
        with open(os.path.join(d, "bin", "id"), "w") as f:
            f.write("#!/bin/sh\necho 0\n")
        os.chmod(os.path.join(d, "bin", "id"), 0o755)
        self.env = os.environ | {"PATH": f"{d}/bin:{os.environ['PATH']}"}

    def run_helper(self, *args):
        return subprocess.run(["bash", self.helper, "feature", *args], capture_output=True, text=True,
                              timeout=30, env=self.env)

    def test_an_unknown_feature_or_verb_is_refused_by_name(self):
        r = self.run_helper("install", "warpdrive")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no such feature: warpdrive; one of: vmhost firewall iommu storage shares", r.stderr)
        r = self.run_helper("explode", "vmhost")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("usage: bb-sandbox feature install|remove|state", r.stderr)

    def test_state_reads_the_marker(self):
        r = self.run_helper("state", "vmhost")
        self.assertEqual((r.returncode, r.stdout.strip()),
                         (0, "installed" if os.path.exists("/etc/aerieos/features/vmhost") else "absent"))


class Controller(unittest.TestCase):
    def setUp(self):
        nodes.configure(state=tempfile.mkdtemp())
        mint = nodes.enroll_mint("user:test", "box")
        self.nid = mint["id"]
        nodes.enroll(nodes.authenticate(mint["token"]), dict(CENSUS), "203.0.113.5", user="bb")

    def census(self, **features):
        c = json.loads(json.dumps(CENSUS))
        for k, v in features.items():
            c["features"][k].update(v)
        rep = dict(nodes.node(self.nid).get("reported") or {}, features=c["features"])
        nodes._exec("UPDATE nodes SET reported = ? WHERE id = ?", (json.dumps(rep), self.nid))

    def test_an_install_is_a_system_job_with_its_feature(self):
        r = nodes.node_feature("user:test", self.nid, "vmhost", "install")
        self.assertTrue(r.get("job"), r)
        got = nodes.job_next(self.nid, 0)
        self.assertEqual((got or {}).get("spec", {}).get("apply"), "feature")
        self.assertEqual(got["spec"]["config"], {"id": "vmhost", "op": "install"})
        self.assertTrue(nodes.node_feature("user:test", self.nid, "vmhost", "install").get("job"), "a second press is queued")
        self.assertIsNone(nodes.job_next(self.nid, 0), "...and waits behind the first")

    def test_no_kvm_is_refused_with_the_host_setting(self):
        self.census(vmhost={"kvm": False})
        self.assertIn("host-passthrough", nodes.node_feature("user:test", self.nid, "vmhost", "install").get("error", ""))

    def test_a_kernel_without_kvm_says_so(self):
        self.census(vmhost={"kvm": False, "nokvm": "kernel"})
        self.assertIn("kernel-default", nodes.node_feature("user:test", self.nid, "vmhost", "install").get("error", ""))

    def test_a_stick_without_its_system_pool_says_what_vm_host_waits_for(self):
        self.census(vmhost={"kvm": True, "waits": "pool"})
        self.assertEqual(nodes.node(self.nid)["reported"]["features"]["vmhost"].get("waits"), "pool")
        why = nodes.node_feature("user:test", self.nid, "vmhost", "install").get("error", "")
        self.assertIn("system pool", why)
        self.assertIn("Storage page", why)
        # The pool there, the machine no longer says it and the install is queued.
        self.census(vmhost={"kvm": True})
        self.assertNotIn("waits", nodes.node(self.nid)["reported"]["features"]["vmhost"])
        self.assertTrue(nodes.node_feature("user:test", self.nid, "vmhost", "install").get("job"))

    def test_the_firewall_is_a_hosting_only_node_s(self):
        self.assertIn("hosting-only", nodes.node_feature("user:test", self.nid, "firewall", "install").get("error", ""))
        # ...whose machine runs no sessions: the switch alone left them, and
        # the job failed on the machine.
        nodes.node_update("user:test", self.nid, {"host_only": True})
        rep = dict(nodes.node(self.nid).get("reported") or {}, session={"up": True})
        nodes._exec("UPDATE nodes SET reported = ? WHERE id = ?", (json.dumps(rep), self.nid))
        self.assertIn("still runs sessions", nodes.node_feature("user:test", self.nid, "firewall", "install").get("error", ""))

    def test_the_card_to_a_vm_wants_a_card(self):
        # Refused without a card in the census; a job with one.
        self.assertIn("no NVIDIA card", nodes.node_feature("user:test", self.nid, "gpuvm", "install").get("error", ""))
        rep = dict(nodes.node(self.nid).get("reported") or {}, gpu_card="NVIDIA GeForce RTX 3070 Ti [10de:2482]")
        nodes._exec("UPDATE nodes SET reported = ? WHERE id = ?", (json.dumps(rep), self.nid))
        r = nodes.node_feature("user:test", self.nid, "gpuvm", "install")
        self.assertTrue(r.get("job"), r)
        self.assertEqual(nodes.job_next(self.nid, 0)["spec"]["config"], {"id": "gpuvm", "op": "install"})

    def test_an_unknown_one_is_refused(self):
        self.assertIn("no such feature", nodes.node_feature("user:test", self.nid, "warpdrive", "install").get("error", ""))

    def test_a_controller_update_is_the_own_node_s_job_on_a_bare_metal_install(self):
        # Refused on a container install and on any node but
        # the controller's own machine; there, a system job with the release
        # named only by its tag.
        from unittest import mock
        with mock.patch.dict(os.environ, {"AERIE_INSTALL": ""}):
            self.assertIn("installed bare metal", nodes.node_controller_update("user:test", self.nid).get("error", ""))
        with mock.patch.dict(os.environ, {"AERIE_INSTALL": "bare-metal"}):
            self.assertIn("own machine", nodes.node_controller_update("user:test", self.nid).get("error", ""))
            cfg = dict((nodes.node(self.nid) or {}).get("config") or {}, own=True)
            nodes._exec("UPDATE nodes SET config = ? WHERE id = ?", (json.dumps(cfg), self.nid))
            self.assertIn("vX.Y.Z", nodes.node_controller_update("user:test", self.nid, "main").get("error", ""))
            r = nodes.node_controller_update("user:test", self.nid, "v0.9.0")
            self.assertTrue(r.get("job"), r)
            got = nodes.job_next(self.nid, 0)
            self.assertEqual((got["spec"]["apply"], got["spec"]["config"]), ("controller-update", {"release": "v0.9.0"}))
            self.assertTrue(nodes.node_controller_update("user:test", self.nid).get("job"), "a second press is queued")
            self.assertIsNone(nodes.job_next(self.nid, 0), "...and waits behind the first")

    def test_a_controller_update_is_refused_on_a_machine_that_runs_the_image(self):
        # The image's root is the slot's: the installer's release laid out
        # there would be gone at the next restart, so the image update is
        # named in one sentence and nothing is queued.
        from unittest import mock
        with mock.patch.dict(os.environ, {"AERIE_INSTALL": "bare-metal"}):
            cfg = dict((nodes.node(self.nid) or {}).get("config") or {}, own=True)
            nodes._exec("UPDATE nodes SET config = ? WHERE id = ?", (json.dumps(cfg), self.nid))
            rep = dict(nodes.node(self.nid).get("reported") or {}, os_image={"version": "0.9.0", "slot": "a", "next": "a"})
            nodes._exec("UPDATE nodes SET reported = ? WHERE id = ?", (json.dumps(rep), self.nid))
            r = nodes.node_controller_update("user:test", self.nid, "v0.9.1")
            self.assertIn("runs the AerieOS image", r.get("error", ""))
            self.assertIn("This controller's Updates", r["error"])
            self.assertNotIn(". ", r["error"], "one sentence")
            self.assertIsNone(nodes.job_next(self.nid, 0), "nothing is queued")


class Agent(unittest.TestCase):
    def test_only_the_table_reaches_bb_sandbox(self):
        import agentpkg
        agent = agentpkg.load("aerieos_agent_features")
        a = object.__new__(agent.Agent)
        a.state = {}
        ran = []
        a._sh = lambda job, argv, **kw: ran.append(argv[1:]) or 0
        a.hello_again = lambda why: None

        class Job:
            def say(self, x):
                pass
        self.assertEqual(a._apply_feature(Job(), {"id": "vmhost; rm -rf /", "op": "install"}), ("failed", 64))
        self.assertEqual(a._apply_feature(Job(), {"id": "vmhost", "op": "purge"}), ("failed", 64))
        self.assertEqual(a._apply_feature(Job(), {"id": "vmhost", "op": "remove"}), ("succeeded", 0))
        self.assertEqual(ran, [["feature", "remove", "vmhost"]])
        # The controller's own update: only where the installer's
        # own-node marker and the installer are, and a release by its tag.
        from unittest import mock
        self.assertEqual(a._apply_controller_update(Job(), {}), ("failed", 77))
        with mock.patch("os.path.isfile", return_value=True):
            self.assertEqual(a._apply_controller_update(Job(), {"release": "main; rm -rf /"}), ("failed", 64))
            a._sh = lambda job, argv, **kw: ran.append(argv) or 0
            self.assertEqual(a._apply_controller_update(Job(), {"release": "v0.9.0"}), ("succeeded", 0))
            self.assertEqual(ran[-1], ["bash", "/opt/aerieos/nodes/install-controller.sh", "--update", "--release", "v0.9.0"])


class HelperFresh(unittest.TestCase):
    """A system job fetches the bundle before it compares bb-sandbox
    with the bundle's copy, so a job pressed right after a controller update
    does not run the helper from before it."""
    def test_the_bundle_is_fetched_first(self):
        import agentpkg
        agent = agentpkg.load("aerieos_agent_fresh")
        cp = sys.modules[agent.Agent.__module__.rsplit(".", 1)[0] + ".configplane"]
        a = object.__new__(agent.Agent)
        a.state = {"user": "bb", "stores": {"toolchains": "/nowhere"}}
        fetched = []
        a.bundle = lambda job, who: fetched.append(who) or ""
        a.as_user = lambda env, user: {"user": user}
        was = (cp.os.geteuid, cp.os.path.isfile, cp.tc_root)
        cp.os.geteuid, cp.os.path.isfile, cp.tc_root = (lambda: 0), (lambda p: p == cp.SANDBOX_BIN), (lambda st: "/nowhere")
        try:
            a.refresh_sandbox_tool(None)
        finally:
            cp.os.geteuid, cp.os.path.isfile, cp.tc_root = was
        self.assertEqual(fetched, [{"user": "bb"}])


class IommuOnAerieOS(unittest.TestCase):
    """The IOMMU feature on an AerieOS machine writes its arguments
    with the slot tool (GRUB's aerie_args), where it found no bootloader it
    knew and died."""
    def test_on_and_off_through_the_slot_tool(self):
        with open("/proc/cpuinfo", encoding="utf-8") as f:
            vendor = "intel" if "GenuineIntel" in f.read() else "amd"
        with open(PROVISIONER, encoding="utf-8") as f:
            src = f.read()
        fn = re.search(r"^AERIE_OS_SLOT=.*?^feature_iommu\(\) \{.*?^}\n", src, re.S | re.M).group(0)
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        slot = os.path.join(d, "slot")
        with open(slot, "w") as f:
            f.write(f'#!/bin/bash\n[ "$1" = current ] && {{ echo a; exit 0; }}\necho "$@" >> {d}/said\n')
        os.chmod(slot, 0o755)
        script = ("say(){ echo \"$*\"; }; warn(){ echo \"$*\" >&2; }; die(){ echo \"$*\" >&2; exit 1; }; have(){ command -v \"$1\" >/dev/null; }\n"
                  f"PRODUCT_SLUG={product.SLUG}; PRODUCT_EARLIER_SLUGS=\"{' '.join(product.EARLIER_SLUGS)}\"\n"
                  f"FEATURES_DIR={d}/features\n{fn}\nfeature_iommu \"$1\"\n")
        env = os.environ | {"AERIE_OS_SLOT_TOOL": slot}
        r = subprocess.run(["bash", "-c", script, "x", "install"], capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("by aerieos", r.stdout)
        r = subprocess.run(["bash", "-c", script, "x", "remove"], capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(os.path.join(d, "said")) as f:
            said = f.read().splitlines()
        self.assertEqual(said, [f"args {vendor}_iommu=on iommu=pt", f"args-off {vendor}_iommu iommu"])


class GpuToAVm(unittest.TestCase):
    """The NVIDIA card held for a VM from boot: the initramfs is built again
    with the file that holds it and again without it, since the drivers a
    system loads from there read the copy inside; and a machine whose only
    display card it is is told its own screen goes with it."""
    def setUp(self):
        with open(PROVISIONER, encoding="utf-8") as f:
            src = f.read()
        fn = re.search(r"^feature_gpuvm\(\) \{.*?^}\n", src, re.S | re.M).group(0)
        regen = re.search(r"^initramfs_regen\(\) \{.*?^}\n", src, re.S | re.M).group(0)
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.script = ("say(){ echo \"$*\"; }; warn(){ echo \"$*\" >&2; }; die(){ echo \"$*\" >&2; exit 1; }; have(){ command -v \"$1\" >/dev/null; }\n"
                       f"FEATURES_DIR={self.d}/features\n{fn}\n{regen}\nfeature_gpuvm \"$1\"\n")
        os.makedirs(f"{self.d}/bin")
        self.tool(0)
        self.card("0000:01:00.0", "0x10de", "0x2204", "0x030000")
        self.card("0000:01:00.1", "0x10de", "0x1aef", "0x040300")

    def tool(self, code):
        path = f"{self.d}/bin/update-initramfs"
        with open(path, "w") as f:
            f.write(f'#!/bin/bash\necho "$@" >> {self.d}/built\nexit {code}\n')
        os.chmod(path, 0o755)

    def card(self, addr, vendor, device, cls):
        os.makedirs(f"{self.d}/pci/{addr}")
        for k, v in (("vendor", vendor), ("device", device), ("class", cls)):
            with open(f"{self.d}/pci/{addr}/{k}", "w") as f:
                f.write(v + "\n")

    def run_it(self, op):
        env = os.environ | {"AERIE_PCI_DEVICES": f"{self.d}/pci", "AERIE_MODPROBE_DIR": f"{self.d}/modprobe.d",
                            "PATH": f"{self.d}/bin:" + os.environ["PATH"]}
        return subprocess.run(["bash", "-c", self.script, "x", op], capture_output=True, text=True, env=env, timeout=30)

    def built(self):
        try:
            with open(f"{self.d}/built") as f:
                return f.read().splitlines()
        except OSError:
            return []

    def test_the_initramfs_is_built_again_with_the_file_and_without_it(self):
        r = self.run_it("install")
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(f"{self.d}/modprobe.d/aerieos-gpu-vm.conf") as f:
            self.assertIn("options vfio-pci ids=10de:2204,10de:1aef\n", f.read())
        self.assertEqual(self.built(), ["-u"])
        self.assertIn("only display card", r.stdout)
        r = self.run_it("remove")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(f"{self.d}/modprobe.d/aerieos-gpu-vm.conf"))
        self.assertEqual(self.built(), ["-u", "-u"])

    def test_another_display_card_keeps_the_machines_screen_and_a_failed_build_is_said(self):
        self.card("0000:00:02.0", "0x8086", "0x3e92", "0x030000")
        self.tool(1)
        r = self.run_it("install")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("only display card", r.stdout)
        self.assertIn("10de:2204,10de:1aef", r.stdout)
        self.assertNotIn("8086", r.stdout)
        self.assertIn("the boot image did not build again", r.stderr)


if __name__ == "__main__":
    unittest.main()


class PowerEndsSessions(unittest.TestCase):
    """A reboot or a power-off ends every session on the machine first
    and says so to the controller before the machine goes, so none is left
    open on the record."""
    def test_sessions_end_before_the_machine_goes(self):
        import agentpkg
        agent = agentpkg.load("aerieos_agent_power")
        cp = sys.modules[agent.Agent.__module__.rsplit(".", 1)[0] + ".configplane"]
        a = object.__new__(agent.Agent)
        order = []
        a.sessions_now = lambda: [{"name": "u_12345678~claude-alpha"}, {"name": "sh-alpha"}]
        a.kill_sessions = lambda names, why="": order.append(("end", tuple(names), why))
        a.hello_at = 5.0
        a.hello_again = lambda why: order.append(("hello", why))
        a._vms_down = lambda job: order.append(("vms",))
        said = []

        class Job:
            def say(self, x):
                said.append(x)
        was = (cp.os.geteuid, cp.subprocess.Popen)
        cp.os.geteuid = lambda: 0
        # subprocess is the process's own module: another thread's Popen in
        # the same moment is that thread's, not the power-off.
        me, real = threading.get_ident(), was[1]
        cp.subprocess.Popen = lambda argv, **kw: (order.append(("power", argv[-2:])) if threading.get_ident() == me
                                                  else real(argv, **kw))
        try:
            got = a._apply_power(Job(), "poweroff")
        finally:
            cp.os.geteuid, cp.subprocess.Popen = was
        self.assertEqual(got, ("succeeded", 0))
        self.assertEqual([o[0] for o in order], ["end", "hello", "vms", "power"], "its VMs are shut down after its sessions and before the machine")
        self.assertEqual(order[0][1], ("u_12345678~claude-alpha", "sh-alpha"))
        self.assertIn("before a power off", order[0][2])
        self.assertTrue(any("ending 2 sessions first" in x for x in said))

    def test_a_forced_power_off_ends_and_stops_nothing_first(self):
        # For a machine that is stuck: no session ended, no VM shut down,
        # the system's own forced power-off and nothing before it.
        import agentpkg
        agent = agentpkg.load("aerieos_agent_power_force")
        cp = sys.modules[agent.Agent.__module__.rsplit(".", 1)[0] + ".configplane"]
        a = object.__new__(agent.Agent)
        order, said = [], []
        a.sessions_now = lambda: [{"name": "sh-alpha"}]
        a.kill_sessions = lambda names, why="": order.append(("end",))
        a._vms_down = lambda job: order.append(("vms",))

        class Job:
            job = {"spec": {"apply": "poweroff", "config": {"force": True}}}

            def say(self, x):
                said.append(x)
        was = (cp.os.geteuid, cp.subprocess.Popen, cp.shutil.which)
        cp.os.geteuid = lambda: 0
        cp.shutil.which = lambda name: "/usr/bin/" + name
        me, real = threading.get_ident(), was[1]
        cp.subprocess.Popen = lambda argv, **kw: (order.append(("power", argv[-3:])) if threading.get_ident() == me else real(argv, **kw))
        try:
            got = a._apply_power(Job(), "poweroff")
            # A reboot is never forced: the word is a shut down's alone.
            order.clear()
            a.hello_at = 5.0
            a.hello_again = lambda why: None
            a._apply_power(Job(), "reboot")
            orderly = [o[0] for o in order]
        finally:
            cp.os.geteuid, cp.subprocess.Popen, cp.shutil.which = was
        self.assertEqual(got, ("succeeded", 0))
        self.assertTrue(any("forced power off" in x and "not ended" in x for x in said), said)
        self.assertEqual(orderly, ["end", "vms", "power"])

    def test_its_vms_are_asked_to_shut_down_and_waited_for(self):
        import agentpkg
        agent = agentpkg.load("aerieos_agent_power_vms")
        cp = sys.modules[agent.Agent.__module__.rsplit(".", 1)[0] + ".configplane"]
        a = object.__new__(agent.Agent)
        up, ran, said = ["web", "db"], [], []

        def run(argv, **kw):
            ran.append(argv[3:])
            if argv[3] == "shutdown" and argv[4] == "web":
                up.remove("web")                    # one goes down, one does not
            return types.SimpleNamespace(returncode=0, stdout="\n".join(up) + "\n", stderr="")

        class Job:
            def say(self, x):
                said.append(x)
        was = (cp.shutil.which, cp.subprocess.run)
        cp.shutil.which = lambda name: "/usr/bin/virsh" if name == "virsh" else None
        cp.subprocess.run = run
        try:
            left = a._vms_down(Job(), limit=0.2)
            cp.shutil.which = lambda name: None
            none = a._vms_down(Job(), limit=0.2)
        finally:
            cp.shutil.which, cp.subprocess.run = was
        self.assertEqual(left, ["db"])
        self.assertIn(["shutdown", "web"], ran)
        self.assertIn(["shutdown", "db"], ran)
        self.assertTrue(any("shutting down 2 VMs first: web, db" in x for x in said))
        self.assertTrue(any("db did not shut down" in x for x in said))
        self.assertEqual(none, [], "a machine with no libvirt has none to shut down")
