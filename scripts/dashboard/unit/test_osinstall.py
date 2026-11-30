"""The installer's page (osinstall): served only on a start the medium's
menu asked the installer of, taken from the machine's own screen alone, a disk
laid out only when it is one the node offers now and the box that says what
is lost is ticked; and the card says each state of it."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import osinstall  # noqa: E402

DISKS = [{"name": "/dev/sda", "size": 500 * 10**9, "model": "Old <Disk>", "tran": "sata",
          "holds": [{"name": "/dev/sda1", "size": 499 * 10**9, "fstype": "ntfs", "label": "Windows"}]},
         {"name": "/dev/nvme0n1", "size": 10**12, "model": "Fast", "tran": "nvme", "holds": []}]


class Nodes:
    """The controller's nodes, as far as the page reads them."""

    def __init__(self, report=None):
        self.n = {"id": "n_own", "state": "active", "reported": {"os_install": report} if report else {}}
        self.jobs, self.asked = [], []

    def node_list(self):
        return [self.n, {"id": "n_other", "state": "active", "reported": {"os_install": {"asked": True, "disks": DISKS}}}]

    def own_machine(self, n):
        return n["id"] == "n_own"

    def jobs_for(self, node_id=None, type=None, n=50, **_):
        return [j for j in self.jobs if node_id == "n_own" and type == "system"]

    def job(self, jid):
        return next(({**j, "log": j.get("log", "")} for j in self.jobs if j["id"] == jid), None)

    def os_install(self, n, disk, features):
        self.asked.append((n["id"], disk, list(features)))
        self.jobs.insert(0, {"id": "j1", "state": "running", "spec": {"apply": "os-install", "config": {"disk": disk}}})
        return {"ok": True, "job": "j1"}

    def os_install_restart(self, n):
        self.asked.append((n["id"], "restart"))
        self.jobs.insert(0, {"id": "j2", "state": "queued", "spec": {"apply": "reboot", "config": {}}})
        return {"ok": True, "job": "j2"}


def world(report=None, cmdline="quiet boot=live aerie_install=1\n"):
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "cmdline"), "w") as f:
        f.write(cmdline)
    nodes = Nodes(report)
    osinstall.configure(nodes=nodes, cmdline=os.path.join(d, "cmdline"))
    return nodes


READY = {"asked": True, "version": "0.9.0", "vmhost": True, "disks": DISKS}


class Asked(unittest.TestCase):
    def test_only_the_mediums_install_entry_asks_for_it(self):
        world()
        self.assertTrue(osinstall.asked())
        for line in ("quiet boot=live\n", "quiet aerie_install=10\n", "xaerie_install=1\n", "bbinstaller=1 aerie_install_to=/dev/vda\n"):
            world(cmdline=line)
            self.assertFalse(osinstall.asked(), line)
        osinstall.configure(nodes=Nodes(), cmdline="/nonexistent/cmdline")
        self.assertFalse(osinstall.asked(), "a line that cannot be read asks for nothing")

    def test_the_machines_own_screen_is_this_machine_and_nothing_in_front_of_it(self):
        self.assertTrue(osinstall.at_screen("127.0.0.1", {}))
        self.assertTrue(osinstall.at_screen("::1", {}))
        for peer in ("192.168.1.20", "10.0.0.1", "", None, "127.0.0.1.evil"):
            self.assertFalse(osinstall.at_screen(peer, {}), peer)
        for h in ("X-Forwarded-For", "Forwarded", "X-Real-IP"):
            self.assertFalse(osinstall.at_screen("127.0.0.1", {h: "192.168.1.20"}), h)


class Start(unittest.TestCase):
    def test_nothing_is_laid_out_until_the_machine_has_said_its_disks(self):
        nodes = world()
        v = osinstall.view()
        self.assertFalse(v["ready"])
        self.assertIn("still starting", osinstall.start("/dev/sda", True, []))
        self.assertEqual(nodes.asked, [])
        title, said, html, again = osinstall.fields(v)
        self.assertIn("starting from the medium", html)
        self.assertEqual(again, 3, "the page asks again by itself")
        self.assertNotIn("<button", html)

    def test_another_nodes_report_is_never_the_machines_own(self):
        nodes = world()
        self.assertEqual(osinstall.view()["disks"], [])
        self.assertTrue(osinstall.start("/dev/sda", True, []))
        self.assertEqual(nodes.asked, [])

    def test_a_disk_is_laid_out_only_when_offered_and_the_loss_is_ticked(self):
        nodes = world(READY)
        self.assertIn("Tick the box", osinstall.start("/dev/sda", False, []))
        for disk in ("", "/dev/sdb", "/dev/sda; rm -rf /", "sda", "/dev/../etc/passwd"):
            self.assertIn("Pick the disk", osinstall.start(disk, True, []), disk)
        self.assertEqual(nodes.asked, [])
        self.assertEqual(osinstall.start("/dev/sda", True, ["iommu", "ssh", "vmhost"]), "")
        self.assertEqual(nodes.asked, [("n_own", "/dev/sda", ["vmhost", "iommu"])], "only the features it offers, in its own order")
        # ...and never a second beside one that runs.
        self.assertIn("already running", osinstall.start("/dev/nvme0n1", True, []))
        self.assertEqual(len(nodes.asked), 1)

    def test_the_restart_waits_for_the_disk(self):
        nodes = world(READY)
        self.assertIn("not on a disk", osinstall.restart())
        osinstall.start("/dev/sda", True, [])
        self.assertIn("not on a disk", osinstall.restart(), "nor while it is being laid out")
        nodes.jobs[0]["state"] = "succeeded"
        self.assertEqual(osinstall.view()["state"], "done")
        self.assertEqual(osinstall.restart(), "")
        self.assertEqual(nodes.asked[-1], ("n_own", "restart"))
        self.assertEqual(osinstall.view()["state"], "restarting")
        self.assertIn("already running", osinstall.start("/dev/nvme0n1", True, []))


class Card(unittest.TestCase):
    def test_the_card_lists_each_disk_with_what_it_holds_and_asks_for_the_loss(self):
        world(READY)
        title, said, html, again = osinstall.fields(osinstall.view())
        self.assertEqual((said, again), ("Install AerieOS 0.9.0", 0))
        self.assertIn('name="disk" value="/dev/sda" required', html)
        self.assertIn("Old &lt;Disk&gt;", html)
        self.assertNotIn("<Disk>", html, "a disk's own words are never markup")
        self.assertIn("Holds now: sda1 499 GB ntfs Windows", html)
        self.assertIn("nothing on it that this machine can read", html)
        self.assertNotIn(" checked> <span><b>/dev/sda", html, "with two disks none is picked for the person")
        self.assertIn('value="/dev/sda" required autofocus', html, "and the keys start on the disks")
        self.assertEqual(html.count("autofocus"), 1)
        self.assertIn('name="sure" value="1" required', html)
        self.assertIn('name="feature" value="vmhost" checked', html)
        self.assertIn('name="feature" value="iommu">', html)
        self.assertIn("Install AerieOS</button>", html)

    def test_one_disk_is_picked_and_a_cpu_without_virtualization_is_said(self):
        world({**READY, "vmhost": False, "disks": DISKS[:1]})
        html = osinstall.fields(osinstall.view())[2]
        self.assertIn('value="/dev/sda" required checked', html)
        self.assertIn('name="sure" value="1" required autofocus', html, "the keys start on the one answer left")
        self.assertIn('value="vmhost" disabled', html)
        self.assertIn("this CPU shows no virtualization", html)

    def test_no_disk_is_said_and_looked_for_again(self):
        world({**READY, "disks": []})
        title, said, html, again = osinstall.fields(osinstall.view())
        self.assertIn("No disk to install onto", html)
        self.assertNotIn("<button", html)
        self.assertEqual(again, 5)

    def test_a_running_install_says_its_lines_and_a_failed_one_says_why(self):
        nodes = world(READY)
        osinstall.start("/dev/sda", True, [])
        nodes.jobs[0]["log"] = "laying out /dev/sda\n\n<b>partitions</b>\n"
        title, said, html, again = osinstall.fields(osinstall.view())
        self.assertEqual((said, again), ("Installing AerieOS 0.9.0", 3))
        self.assertIn("<li>laying out /dev/sda</li><li>&lt;b&gt;partitions&lt;/b&gt;</li>", html)
        self.assertNotIn("<button", html)
        nodes.jobs[0].update(state="failed", log="laying out /dev/sda\nsgdisk: the disk is read-only\n")
        html = osinstall.fields(osinstall.view())[2]
        self.assertIn("Nothing was installed on /dev/sda", html)
        self.assertIn("sgdisk: the disk is read-only", html)
        self.assertIn("Install AerieOS</button>", html, "and the disks are offered again")

    def test_an_installed_disk_says_to_take_the_medium_out_then_restart(self):
        nodes = world(READY)
        osinstall.start("/dev/sda", True, [])
        nodes.jobs[0]["state"] = "succeeded"
        title, said, html, again = osinstall.fields(osinstall.view())
        self.assertEqual((said, again), ("AerieOS 0.9.0 is installed", 0))
        self.assertIn("Take the medium out, then press Restart", html)
        self.assertIn('formaction="/install/restart" autofocus>Restart</button>', html)
        self.assertNotIn('name="disk"', html)
        osinstall.restart()
        html = osinstall.fields(osinstall.view())[2]
        self.assertIn("restarting from its disk", html)
        self.assertNotIn("<button", html)

    def test_a_browser_elsewhere_is_told_where_and_given_nothing_to_press(self):
        world(READY)
        title, said, html, again = osinstall.away_fields(osinstall.view())
        self.assertIn("is being installed", said)
        self.assertIn("at its own screen", html)
        for part in ("<button", "<input", "/dev/sda"):
            self.assertNotIn(part, html, part)

    def test_a_browser_elsewhere_is_told_how_far_it_is_and_never_which_disk(self):
        nodes = world(READY)
        osinstall.start("/dev/sda", True, [])
        self.assertIn("is being installed", osinstall.away_fields(osinstall.view())[1])
        self.assertIn("being laid out now", osinstall.away_fields(osinstall.view())[2])
        nodes.jobs[0]["state"] = "failed"
        self.assertIn("did not finish", osinstall.away_fields(osinstall.view())[2])
        nodes.jobs[0]["state"] = "succeeded"
        for _ in range(2):
            title, said, html, again = osinstall.away_fields(osinstall.view())
            self.assertIn("is installed", said)
            for part in ("<button", "<input", "/dev/sda"):
                self.assertNotIn(part, html, part)
            osinstall.restart()


if __name__ == "__main__":
    unittest.main()
