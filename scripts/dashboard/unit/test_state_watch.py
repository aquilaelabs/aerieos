"""What changes on a machine with no job to say so is told as it changes:
the agent's watch sends the part of the census whose fingerprint moved
(statewatch.py), the controller lays it over the census it keeps
(nodes.part), and a VM's row says what was asked of it from the press until
its node agrees (vms.doing). A VM asked to shut down read as running for
up to ten minutes: its job ended while the guest was still up, and nothing
looked again before the next hello."""
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import nodes  # noqa: E402
import vms  # noqa: E402

import agentpkg  # noqa: E402
agent = agentpkg.load("aerieos_agent_state_watch")
statewatch = agent.module("statewatch")

VM = {"name": "bbvm-web-db", "state": "running", "ip": "10.0.0.9", "vcpus": 2, "mem_mb": 2048}


class Ctl:
    def __init__(self, status=200):
        self.status, self.said = status, []

    def call(self, verb, body, timeout=30):
        self.said.append((verb, body))
        return self.status, {}


class Node:
    def __init__(self, status=200):
        self.ctl, self.asked = Ctl(status), []
        self.census_thread, self.census_stale = None, False

    def hello_again(self, why, changed=True):
        self.asked.append(why)


class Watch(unittest.TestCase):
    def watch(self, node, marks, reads):
        marks, reads = iter(marks), iter(reads)
        return statewatch.StateWatch(node, {"vms": (lambda: next(marks), lambda: next(reads), 0)})

    def test_a_part_is_sent_when_its_fingerprint_moves_and_only_then(self):
        n = Node()
        w = self.watch(n, ["a", "a", "b", "b"], [({"vms": [dict(VM, state="shut off")]}, True)])
        w.step()                                    # the first look is the census's own
        w.step()
        self.assertEqual(n.ctl.said, [])
        w.step()
        self.assertEqual(n.ctl.said, [("part", {"part": {"vms": [dict(VM, state="shut off")]}})])
        w.step()
        self.assertEqual(len(n.ctl.said), 1)
        self.assertEqual(n.asked, [], "no hello for what the part said")

    def test_a_part_the_controller_did_not_take_is_said_at_the_next_look(self):
        n = Node(status=0)
        w = self.watch(n, ["a", "b", "b"], [({"vms": []}, True), ({"vms": []}, True)])
        w.step()
        w.step()
        n.ctl.status = 200
        w.step()
        self.assertEqual([v for v, _ in n.ctl.said], ["part", "part"])

    def test_a_vm_with_no_address_yet_is_read_again_without_a_change(self):
        n = Node()
        up = dict(VM, ip="")
        w = self.watch(n, ["a", "b", "b", "b", "b"], [({"vms": [up]}, False), ({"vms": [VM]}, True)])
        w.step(now=0)
        w.step(now=2)                               # started: no address yet
        w.step(now=4)                               # not yet time to look again
        self.assertEqual(len(n.ctl.said), 1)
        w.step(now=2 + statewatch.UNSETTLED_EVERY_S)
        self.assertEqual(n.ctl.said[-1][1]["part"]["vms"][0]["ip"], "10.0.0.9")
        w.step(now=60)
        self.assertEqual(len(n.ctl.said), 2, "settled: nothing more until it changes")

    def test_a_controller_from_before_the_verb_is_told_with_a_hello(self):
        n = Node(status=404)
        w = self.watch(n, ["a", "b", "c"], [({"vms": []}, True), ({"vms": []}, True)])
        w.step()
        w.step()
        w.step()
        self.assertEqual(len(n.ctl.said), 1, "asked once, never again")
        self.assertEqual(n.asked, ["vms changed", "vms changed"])

    def test_a_census_on_its_way_is_let_go_since_it_predates_the_part(self):
        n = Node()
        gate = threading.Event()
        n.census_thread = threading.Thread(target=gate.wait, args=(5,), daemon=True)
        n.census_thread.start()
        self.addCleanup(gate.set)
        w = self.watch(n, ["a", "b"], [({"vms": []}, True)])
        w.step()
        w.step()
        self.assertTrue(n.census_stale)

    def test_a_machine_without_the_part_is_asked_nothing(self):
        n = Node()
        w = statewatch.StateWatch(n, {"vms": (lambda: None, lambda: self.fail("read"), 0)})
        w.step()
        w.step()
        self.assertEqual(n.ctl.said, [])

    def test_a_part_the_census_reads_asks_for_a_hello_and_no_more_than_one_in_a_while(self):
        # Mounts while a pool imports its datasets: one census, and one
        # more once they have stopped moving.
        n = Node()
        marks = iter(["a", "b", "c", "d", "d", "d"])
        w = statewatch.StateWatch(n, {"mounts": (lambda: next(marks), None, 0)})
        w.step(now=0)
        w.step(now=2)
        w.step(now=4)
        w.step(now=6)
        self.assertEqual(n.asked, ["mounts changed"])
        w.step(now=2 + statewatch.HELLO_FLOOR_S)
        self.assertEqual(n.asked, ["mounts changed", "mounts changed"], "the last move of the burst is said too")
        w.step(now=90)
        self.assertEqual(len(n.asked), 2)
        self.assertEqual(n.ctl.said, [], "nothing of its own is sent")

    def test_a_command_is_asked_less_often_than_a_look_and_at_once_when_a_job_says_look(self):
        n = Node()
        asked = []
        w = statewatch.StateWatch(n, {"pools": (lambda: asked.append(1) or "a", None, 10)})
        for t in (0, 2, 4, 6, 8):
            w.step(now=t)
        self.assertEqual(len(asked), 1)
        w.step(now=10)
        self.assertEqual(len(asked), 2)
        w.step(now=11, force=True)
        self.assertEqual(len(asked), 3)

    def test_a_hello_whose_census_was_taken_across_a_part_has_the_part_said_again(self):
        n = Node()
        marks, reads = iter(["a", "b", "b"]), iter([({"vms": []}, True), ({"vms": []}, True)])
        w = statewatch.StateWatch(n, {"vms": (lambda: next(marks), lambda: next(reads), 0)})
        w.step()
        w.step()
        w.again()
        w.step()
        self.assertEqual([v for v, _ in n.ctl.said], ["part", "part"])

    def test_the_mounts_that_are_news_are_the_ones_data_lives_on(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "mounts")

        def mark(lines):
            with open(p, "w") as f:
                f.write("\n".join(lines) + "\n")
            return statewatch._mounts_mark(p)
        base = ["/dev/sda2 / ext4 rw 0 0", "proc /proc proc rw 0 0", "tank /mnt/tank zfs rw 0 0"]
        self.assertEqual(mark(base), mark([*base, "overlay /var/lib/docker/overlay2/x/merged overlay rw 0 0",
                                           "nsfs /run/netns/s1 nsfs rw 0 0", "tmpfs /run/user/1000 tmpfs rw 0 0",
                                           "tank@a /mnt/tank/.zfs/snapshot/a zfs ro 0 0"]))
        self.assertNotEqual(mark(base), mark([*base, "nas:/media /mnt/other/media nfs4 rw 0 0"]))
        self.assertNotEqual(mark(base), mark(base[:2]))
        self.assertIsNone(statewatch._mounts_mark(os.path.join(d, "none")))

    def test_the_disks_that_are_news_are_real_ones(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        for name in ("sda", "nvme0n1", "loop3", "zd16", "dm-0"):
            os.mkdir(os.path.join(d, name))
        self.assertEqual(statewatch._disks_mark(d), "nvme0n1 sda")


class Part(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        nodes.configure(state=self.tmp)
        mint = nodes.enroll_mint("user:test", "box")
        self.census = {"cpu": 2, "mem_mb": 4096, "arch": "x86_64", "system": "linux", "hostname": "box", "vms": [VM]}
        nodes.enroll(nodes.authenticate(mint["token"]), self.census, "10.0.0.5", user="bb")
        self.nid = mint["id"]
        nodes.hello(self.nid, self.census, "10.0.0.5", version="0.9.1", digest="d")

    def test_a_part_is_laid_over_the_census_and_the_rest_stands(self):
        rev = nodes._rev[0]
        r = nodes.part(self.nid, {"vms": [dict(VM, state="shut off", ip="")]})
        self.assertEqual(r, {"ok": True, "took": ["vms"], "heard": ["vms"]})
        rep = nodes.node(self.nid)["reported"]
        self.assertEqual((rep["vms"][0]["state"], rep["vms"][0]["ip"]), ("shut off", ""))
        self.assertEqual((rep["cpu"], rep["hostname"]), (2, "box"))
        self.assertGreater(nodes._rev[0], rev, "the pages are told")

    def test_the_same_again_writes_nothing_and_tells_no_page(self):
        nodes.part(self.nid, {"vms": [dict(VM, state="shut off")]})
        rev = nodes._rev[0]
        self.assertEqual(nodes.part(self.nid, {"vms": [dict(VM, state="shut off")]})["took"], [])
        self.assertEqual(nodes._rev[0], rev)

    def test_what_a_toolchain_job_changed_in_the_store_is_taken_alone_and_said_heard(self):
        """The store's keys, said by a job before its end: laid over the
        census, the rest standing, and named in `heard` changed or not, which
        is how the agent knows this controller takes them."""
        store = {"toolchains": {"java": "21.0.4"}, "store_dirs": {"top": ["jdk", "gemini"], "android": []},
                 "sysdeps": {"family": "apt", "unmet": {}}, "images": [],
                 "toolchain_versions": {"jdk": "21.0.4", "gemini": "2931b46a"},
                 "toolchain_verified": {}, "toolchain_receipts": {}}
        self.assertEqual(set(store), set(nodes.STORE_KEYS))
        r = nodes.part(self.nid, store)
        self.assertEqual(r["heard"], sorted(store))
        self.assertIn("toolchain_versions", r["took"])
        rep = nodes.node(self.nid)["reported"]
        self.assertEqual((rep["toolchain_versions"]["gemini"], rep["store_dirs"]["top"], rep["hostname"]),
                         ("2931b46a", ["jdk", "gemini"], "box"))
        again = nodes.part(self.nid, store)
        self.assertEqual((again["took"], again["heard"]), ([], sorted(store)), "the same again is heard and writes nothing")

    def test_the_agent_s_store_part_is_those_keys(self):
        census = agent.module("census")
        for name in ("_toolchains", "store_dirs", "sysdeps_now", "sdk_images", "sdk_verified", "sdk_receipts"):
            setattr(census, name, lambda state: {})
        asked = []
        census.sdk_versions_moved = lambda state, names: asked.append(names) or {}
        self.assertEqual(set(census.store_part({}, ["gemini"])), set(nodes.STORE_KEYS))
        self.assertEqual(asked, [["gemini"]], "the versions asked again are the job's names alone")

    def test_only_the_keys_that_change_by_themselves_are_taken(self):
        r = nodes.part(self.nid, {"cpu": 64, "hostname": "other", "features": {"vmhost": {"installed": True}}})
        self.assertEqual(r["took"], [])
        rep = nodes.node(self.nid)["reported"]
        self.assertEqual((rep["cpu"], rep["hostname"]), (2, "box"))
        self.assertIn("error", nodes.part(self.nid, ["vms"]))

    def test_the_containers_fingerprint_moves_the_containers_page_s_token(self):
        was = nodes._ctr_rev[0]
        self.assertEqual(nodes.part(self.nid, {"ctr_digest": "0123abcd"})["took"], ["ctr_digest"])
        self.assertEqual(nodes._ctr_rev[0], was + 1)
        self.assertEqual(nodes.part(self.nid, {"ctr_digest": "0123abcd"})["took"], [])
        self.assertEqual(nodes._ctr_rev[0], was + 1)

    def test_a_part_is_cleaned_as_the_census_is(self):
        nodes.part(self.nid, {"vms": [dict(VM, state="shut off<script>", name="bbvm-web-db"), {"name": "not ours"}]})
        got = nodes.node(self.nid)["reported"]["vms"]
        self.assertEqual([(v["name"], v["state"]) for v in got], [("bbvm-web-db", "shut offscript")])


class Doing(unittest.TestCase):
    KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGJ0ZXN0a2V5Zm9ydGhldm1tYW5hZ2VydGVzdHMx test"

    def setUp(self):
        self.nodes = {"n1": {"id": "n1", "name": "box", "kind": "agent", "state": "online", "live": True,
                             "reported": {"arch": "x86_64", "mem_mb": 16384, "vm_pool": {"free_mb": 200 * 1024}, "at": 1,
                                          "features": {"vmhost": {"installed": True, "kvm": True}}, "vms": []}}}
        self.jobs = []

        def job_add(by, placement, type_, spec, project=""):
            self.jobs.append(spec)
            return {"ok": True, "job": f"j{len(self.jobs)}"}
        vms.configure(state=tempfile.mkdtemp(), write_json=lambda p, d: p.write_text(json.dumps(d)),
                      node=lambda nid: self.nodes.get(nid), node_list=lambda: list(self.nodes.values()),
                      job_add=job_add, audit=lambda *a: None,
                      prefs_get=lambda p: {"vm_caps": {"count": 4, "vcpus": 8, "mem_mb": 16384, "disk_gb": 200}})
        vms._doing.clear()
        r = vms.create("user:test", "web", {"name": "db", "os": "debian 13", "keys": [self.KEY]}, ["n1"])
        self.assertNotIn("error", r, r)
        vms.vm_done({"node": "n1", "spec": {"action": "create", "domain": "bbvm-web-db"}, "error": ""}, "succeeded")
        self.says("running")

    def says(self, state):
        self.nodes["n1"]["reported"]["at"] = 2 ** 40
        self.nodes["n1"]["reported"]["vms"] = [dict(VM, state=state)]

    def row(self):
        return vms.view(["web"])[0]

    def test_a_stop_says_stopping_until_the_node_says_it_is_off(self):
        self.assertNotIn("doing", self.row())
        self.assertNotIn("error", vms.act("user:test", "web", "db", "stop"))
        vms.vm_done({"node": "n1", "spec": {"action": "stop", "domain": "bbvm-web-db"}, "error": ""}, "succeeded")
        self.assertEqual((self.row()["state"], self.row()["doing"]), ("running", "stopping"))
        self.says("shut off")
        self.assertNotIn("doing", self.row())

    def test_a_start_says_starting_until_the_node_says_it_runs(self):
        self.says("shut off")
        vms.act("user:test", "web", "db", "start")
        self.assertEqual(self.row()["doing"], "starting")
        self.says("running")
        self.assertNotIn("doing", self.row())

    def test_a_restart_says_restarting_until_its_job_ends(self):
        vms.act("user:test", "web", "db", "restart")
        self.assertEqual(self.row()["doing"], "restarting")
        vms.vm_done({"node": "n1", "spec": {"action": "restart", "domain": "bbvm-web-db"}, "error": ""}, "succeeded")
        self.assertNotIn("doing", self.row())

    def test_a_job_that_failed_takes_the_word_back(self):
        vms.act("user:test", "web", "db", "stop")
        vms.vm_done({"id": "j9", "node": "n1", "spec": {"action": "stop", "domain": "bbvm-web-db"}, "error": "exit 1"}, "failed")
        self.assertNotIn("doing", self.row())

    def test_a_guest_that_never_stops_is_running_again_and_the_page_is_told(self):
        vms.act("user:test", "web", "db", "stop")
        before = vms.rev()
        vms._doing["web/db"]["at"] -= vms.DOING_S + 1
        self.assertNotEqual(vms.rev(), before)
        self.assertNotIn("doing", self.row())


if __name__ == "__main__":
    unittest.main()
