"""An install's receipt (what a pack's install
downloads from somewhere else had no paper trail). The installer writes
every file that landed with its sha256 and one hash over them all
(sdkmeta.receipt), the agent reads the summary into its census, the
controller keeps the shape it knows, and an installed pack's row says what
the receipt shows: a copy from an earlier manifest, the same manifest
having left other files there before, and another node's copy differing."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import agentpkg  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import sdkmeta  # noqa: E402

agent = agentpkg.load("aerieos_agent_receipt")
C1, C2 = "a" * 40, "b" * 40
SENTENCE = "Its installer downloads the compiler from releases.example.org."


def put(root, rel, text="x", mode=0o644):
    full = os.path.join(root, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w") as f:
        f.write(text)
    os.chmod(full, mode)


class Receipt(unittest.TestCase):
    def store(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        return root

    def pack(self, store, name="hexkit", fetched="one"):
        d = os.path.join(store, name)
        put(d, "bbtool.json", "{}")
        put(d, "install.sh", "#!/bin/sh\n", 0o755)
        # What its install steps fetched from somewhere else.
        put(d, "bin/hexkit", fetched, 0o755)
        os.symlink("hexkit", os.path.join(d, "bin", "hk"))
        # What a receipt leaves out: git's own, AerieOS's marks, compiled python.
        put(d, ".git/HEAD", "ref")
        put(d, ".bb-verified", "sha1\t" + C1 + "\tthe commit\n")
        put(d, "verbs/__pycache__/report.cpython-312.pyc", "moment")
        put(d, "verbs/old.pyc", "moment")
        return d

    def read(self, d):
        with open(os.path.join(d, ".bb-receipt")) as f:
            head, *rows = f.read().splitlines()
        return head.split("\t"), rows

    def test_every_file_that_landed(self):
        store = self.store()
        d = self.pack(store)
        said = sdkmeta.receipt(d, C1)
        head, rows = self.read(d)
        self.assertEqual(head[:2], ["1", C1])
        self.assertEqual([r.split("  ")[-1] for r in rows], ["bbtool.json", "bin/hexkit", "bin/hk", "install.sh"])
        self.assertEqual(int(head[3]), 4)
        self.assertEqual(int(head[4]), len("{}") + len("one") + len("#!/bin/sh\n"))
        self.assertEqual(head[6], "")
        self.assertRegex(head[2], r"^[0-9a-f]{64}$")
        # A file says whether it runs, a link where it points.
        self.assertTrue(rows[1].split("  ")[1] == "x" and rows[0].split("  ")[1] == "-", rows)
        self.assertEqual(rows[2], "link  hexkit  bin/hk")
        self.assertIn("receipt: 4 files", said)
        # The store's own log, which a remove and a reinstall leave alone.
        with open(os.path.join(store, ".bb-receipts")) as f:
            log = [ln.split("\t") for ln in f.read().splitlines()]
        self.assertEqual([(r[1], r[2], r[3]) for r in log], [("hexkit", C1, head[2])])

    def test_the_same_files_are_the_same_receipt(self):
        a, b = self.pack(self.store()), self.pack(self.store())
        sdkmeta.receipt(a, C1)
        sdkmeta.receipt(b, C1)
        self.assertEqual(self.read(a)[0][2], self.read(b)[0][2])
        # ...written again over itself, it does not count its own file.
        sdkmeta.receipt(a, C1)
        self.assertEqual(self.read(a)[0][2], self.read(b)[0][2])

    def test_what_was_fetched_changed(self):
        store = self.store()
        d = self.pack(store, fetched="one")
        sdkmeta.receipt(d, C1)
        first = self.read(d)[0][2]
        # Removed and installed again from the same commit: its install
        # fetched something else this time.
        shutil.rmtree(d)
        d = self.pack(store, fetched="two")
        said = sdkmeta.receipt(d, C1)
        head, _ = self.read(d)
        self.assertNotEqual(head[2], first)
        self.assertEqual(head[6], first)
        self.assertIn("the same commit made " + first[:12], said)
        # From another commit, other files are what was asked for.
        shutil.rmtree(d)
        d = self.pack(store, fetched="three")
        sdkmeta.receipt(d, C2)
        self.assertEqual(self.read(d)[0][6], "")

    def test_the_agent_reads_each_summary(self):
        store = self.store()
        d = self.pack(store)
        sdkmeta.receipt(d, C1)
        head, _ = self.read(d)
        os.makedirs(os.path.join(store, "old"))
        put(os.path.join(store, "bad"), ".bb-receipt", "1\t" + C1 + "\tnot-a-hash\t1\t1\t1\t\n")
        put(os.path.join(store, "newer"), ".bb-receipt", "9\twhatever\n")
        mod = sys.modules[agent.sdk_receipts.__module__]
        with mock.patch.object(mod, "tc_root", lambda state: store):
            got = agent.sdk_receipts({})
        self.assertEqual(set(got), {"hexkit"})
        self.assertEqual({k: got["hexkit"][k] for k in ("commit", "tree", "files", "before", "net")},
                         {"commit": C1, "tree": head[2], "files": 4, "before": "", "net": ""})
        # A pack that declares its downloads: the installer left which it was
        # (sdk.sh sdk_net_cut), the receipt says it, and the mark is not counted.
        for mark in ("cut", "open"):
            put(d, ".bb-net", mark + "\n")
            said = sdkmeta.receipt(d, C1)
            self.assertIn("with no network" if mark == "cut" else "which this node cannot cut", said)
            self.assertEqual(self.read(d)[0][2], head[2])
            with mock.patch.object(mod, "tc_root", lambda state: store):
                got = agent.sdk_receipts({})["hexkit"]
            self.assertEqual((got["net"], "why" in got), (mark, False))
        # One whose entry kept the network for its steps (source.online):
        # the word, and the entry's own sentence beside it.
        put(d, ".bb-net", "online\n" + SENTENCE + "\n")
        said = sdkmeta.receipt(d, C1)
        self.assertIn("its steps kept the network, as its entry says: " + SENTENCE, said)
        self.assertEqual(self.read(d)[0][7:], ["online", SENTENCE])
        with mock.patch.object(mod, "tc_root", lambda state: store):
            got = agent.sdk_receipts({})["hexkit"]
        self.assertEqual((got["net"], got["why"]), ("online", SENTENCE))
        # A sentence past its bound is cut to it, and one the installer did not write is none.
        put(d, ".bb-receipt", "\t".join(self.read(d)[0][:7] + ["online", "x" * 900]) + "\n")
        with mock.patch.object(mod, "tc_root", lambda state: store):
            self.assertEqual(len(agent.sdk_receipts({})["hexkit"]["why"]), 300)
        put(d, ".bb-receipt", "\t".join(self.read(d)[0][:7] + ["online"]) + "\n")
        with mock.patch.object(mod, "tc_root", lambda state: store):
            self.assertEqual(agent.sdk_receipts({})["hexkit"]["why"], "")


    def test_where_a_pack_s_steps_would_run_is_said_before_any_is_installed(self):
        import nodes  # noqa: PLC0415
        mod = sys.modules[agent.sdk_receipts.__module__]
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        rule, helper = os.path.join(d, "rule"), os.path.join(d, "bb-netcut")
        # An agent that is not root walls nothing, whatever is on the disk.
        with mock.patch.object(mod, "NETCUT_SUDOERS", rule), mock.patch.object(mod, "NETCUT_BIN", helper):
            got = agent.pack_steps({"user": ""})
            self.assertEqual((got["wall"], set(got)), (False, {"wall", "docker"}))
            # Root, an account of its own for the jobs, the rule and root's helper: the helper is asked, once.
            put(d, "rule", "")
            put(d, "bb-netcut", "#!/bin/sh\n")
            os.chmod(helper, 0o755)
            asked = []
            me = __import__("pwd").getpwuid(os.getuid())

            def ran(argv, **kw):
                asked.append((argv, kw["env"].get("SUDO_UID")))
                return mock.Mock(returncode=0 if len(asked) < 3 else 71)
            lstat = os.lstat
            real = lstat(helper)
            as_roots = mock.Mock(st_mode=real.st_mode, st_uid=0, st_size=real.st_size, st_mtime_ns=real.st_mtime_ns)
            with mock.patch.object(mod.os, "geteuid", lambda: 0), \
                    mock.patch.object(mod.os, "lstat", lambda p, **kw: as_roots if p == helper else lstat(p, **kw)), \
                    mock.patch.object(mod.os, "chown", lambda *a: None), mock.patch.object(mod.subprocess, "run", ran), \
                    mock.patch.dict(mod._PACK_STEPS, {}, clear=True):
                self.assertFalse(agent.pack_steps({"user": "root"})["wall"])
                self.assertEqual(asked, [])
                self.assertTrue(agent.pack_steps({"user": me.pw_name})["wall"])
                self.assertTrue(agent.pack_steps({"user": me.pw_name})["wall"])
                self.assertEqual(len(asked), 1, "asked once for the helper as it stands")
                argv, uid = asked[0]
                self.assertEqual((argv[0], argv[1], argv[3:], uid), (helper, "--own", ["--keep-net", "--", "true"], str(me.pw_uid)))
                self.assertFalse(os.path.exists(argv[2]), "its probe folder is gone")
                # A helper that changed is asked again, and one that refuses is a node that walls nothing.
                as_roots.st_size += 1
                self.assertTrue(agent.pack_steps({"user": me.pw_name})["wall"])
                as_roots.st_size += 1
                self.assertFalse(agent.pack_steps({"user": me.pw_name})["wall"])
                # No rule for the account: nothing an install could use.
                os.unlink(rule)
                self.assertFalse(agent.pack_steps({"user": me.pw_name})["wall"])
        # The controller keeps the two answers and nothing else, and none from a word that is not one.
        keep = lambda ps: nodes._census({"pack_steps": ps}).get("pack_steps")  # noqa: E731
        self.assertEqual(keep({"wall": True, "docker": False, "x": 1}), {"wall": True, "docker": False})
        self.assertEqual(keep({"wall": False, "docker": "yes"}), {"wall": False, "docker": False})
        self.assertIsNone(keep({"wall": "yes"}))
        self.assertIsNone(keep("walled"))

    def test_a_pack_s_steps_walled_or_not_is_the_field_after_the_sentence(self):
        import nodes  # noqa: PLC0415
        store = self.store()
        d = self.pack(store)
        mod = sys.modules[agent.sdk_receipts.__module__]
        for net, wall in (("cut", "walled"), ("online", "walled"), ("", "open"), ("cut", "nonsense")):
            put(d, ".bb-net", (net + "\n" + (SENTENCE + "\n" if net == "online" else "")) if net else "\n")
            put(d, ".bb-wall", wall + "\n")
            said = sdkmeta.receipt(d, C1)
            want = wall if wall in ("walled", "open") else ""
            self.assertEqual("a view of their own" in said, want == "walled", said)
            self.assertEqual("walls no step" in said, want == "open", said)
            with mock.patch.object(mod, "tc_root", lambda state: store):
                got = agent.sdk_receipts({})["hexkit"]
            self.assertEqual((got["net"], got.get("wall", "")), (net, want), (net, wall))
            if net == "online":
                self.assertEqual(got["why"], SENTENCE)
            kept = nodes._census({"toolchain_receipts": {"hexkit": dict(got)}})["toolchain_receipts"]["hexkit"]
            self.assertEqual(kept.get("wall", ""), want)

    def test_the_controller_keeps_the_shape_it_knows(self):
        import nodes  # noqa: PLC0415
        t = "c" * 64
        out = nodes._census({"toolchain_receipts": {
            "hexkit": {"commit": C1, "tree": t, "files": 4, "bytes": 15, "at": 1700000000, "before": "d" * 64, "extra": "dropped"},
            "evil": {"commit": C1, "tree": "$(rm -rf /)", "files": 1}, "odd": "not a dict",
            "junk": {"commit": "zz; rm", "tree": t, "files": "many", "bytes": 1, "at": 1}}})
        self.assertEqual(out["toolchain_receipts"], {"hexkit": {"commit": C1, "tree": t, "files": 4, "bytes": 15, "at": 1700000000, "before": "d" * 64, "net": ""}})
        # Whether its steps ran with the network cut, for a pack that declares its downloads.
        for said, kept in (("cut", "cut"), ("open", "open"), ("wide open; rm", "")):
            out = nodes._census({"toolchain_receipts": {"hexkit": {"commit": C1, "tree": t, "files": 1, "bytes": 1, "at": 1, "net": said}}})
            self.assertEqual(out["toolchain_receipts"]["hexkit"]["net"], kept)
            self.assertNotIn("why", out["toolchain_receipts"]["hexkit"], "a sentence is an installer's that kept the network, and no other's")
        # The entry kept the network: the word, and its sentence, one line of
        # printable words within its bound.
        keep = lambda why: nodes._census({"toolchain_receipts": {"hexkit": {  # noqa: E731
            "commit": C1, "tree": t, "files": 1, "bytes": 1, "at": 1, "net": "online", "why": why}}})["toolchain_receipts"]["hexkit"]
        self.assertEqual((keep(SENTENCE)["net"], keep(SENTENCE)["why"]), ("online", SENTENCE))
        self.assertEqual(keep("  two\nlines \x1b[31m and a\ttab ")["why"], "two lines [31m and a tab")
        self.assertEqual(len(keep("y" * 900)["why"]), nodes.RECEIPT_WHY_MAX)
        for odd in (None, 7, ["a sentence"], {"a": 1}):
            self.assertEqual(keep(odd)["why"], "", odd)
        # A sentence beside another word is not kept.
        out = nodes._census({"toolchain_receipts": {"hexkit": {"commit": C1, "tree": t, "files": 1, "bytes": 1, "at": 1, "net": "cut", "why": SENTENCE}}})
        self.assertNotIn("why", out["toolchain_receipts"]["hexkit"])

    def test_what_a_row_says(self):
        import toolchains  # noqa: PLC0415
        t1, t2 = "1" * 64, "2" * 64
        mine = {"toolchain_receipts": {"hexkit": {"commit": C1, "tree": t1, "files": 4, "bytes": 15, "at": 5, "before": ""}}}

        class Nodes:
            others = []

            @staticmethod
            def node_list():
                return [{"id": "n_me", "name": "me", "reported": mine}, *Nodes.others]

        with mock.patch.object(toolchains, "nodes", Nodes):
            row = {"source": {"commit": C1}}
            got = toolchains.receipt_of("n_me", mine, "hexkit", row)
            self.assertEqual((got["tree"], got["stale"], got["before"], got["differs"]), (t1, "", "", []))
            # The manifest kept now is a later one: the copy there is stale.
            self.assertEqual(toolchains.receipt_of("n_me", mine, "hexkit", {"source": {"commit": C2}})["stale"], C2)
            # A shipped row says the same of the commit or the download it
            # pins: its receipt is written under one of those, and the
            # row keeps which, a download's for the machine it is on.
            shipped = {r["name"]: r for r in toolchains.load_toolchains()}
            with open(os.path.join(os.path.dirname(os.path.abspath(toolchains.__file__)), "..", "..", "config", "toolchains.json"), encoding="utf-8") as f:
                table = {r["name"]: r["source"] for r in json.load(f)["toolchains"]}
            git = next(n for n, s in table.items() if s.get("kind") == "git" and s.get("commit"))
            each = next(n for n, s in table.items() if isinstance((s.get("checksum") or {}).get("sha256"), dict)
                        and (s.get("checksum") or {}).get("from") == "pin")
            one = next(n for n, s in table.items() if isinstance((s.get("checksum") or {}).get("sha256"), str)
                       and (s.get("checksum") or {}).get("from") == "pin")
            other = next(n for n, s in table.items() if n in shipped and (s.get("checksum") or {}).get("from") != "pin" and s.get("kind") != "git")
            plat, sha = sorted(table[each]["checksum"]["sha256"].items())[0]
            for name, now, at in ((git, table[git]["commit"], ""), (each, sha, plat), (one, table[one]["checksum"]["sha256"], "linux/amd64")):
                self.assertEqual(toolchains.kept_id(shipped[name], at), now, name)
                for was, stale in ((now, ""), (C1 if len(now) == 40 else "0" * 64, now)):
                    rep = {"toolchain_receipts": {name: {"commit": was, "tree": t1, "files": 1, "bytes": 1, "at": 1}}}
                    self.assertEqual(toolchains.receipt_of("n_me", rep, name, shipped[name], at)["stale"], stale, (name, was))
            # A machine the row pins nothing for, and a row held another way, are never said to be behind.
            rep = {"toolchain_receipts": {n: {"commit": "0" * 64, "tree": t1, "files": 1, "bytes": 1, "at": 1} for n in (each, other)}}
            self.assertEqual(toolchains.receipt_of("n_me", rep, each, shipped[each], "plan9/mips")["stale"], "")
            self.assertEqual(toolchains.receipt_of("n_me", rep, each, shipped[each])["stale"], "", "a machine that has not said what it is")
            self.assertEqual(toolchains.receipt_of("n_me", rep, other, shipped[other], "linux/amd64")["stale"], "")
            # Another node's copy of the same manifest is other files; one
            # from another manifest, or the same files, is not said.
            Nodes.others = [{"id": "n_a", "name": "alder", "reported": {"toolchain_receipts": {"hexkit": {"commit": C1, "tree": t2}}}},
                            {"id": "n_b", "name": "birch", "reported": {"toolchain_receipts": {"hexkit": {"commit": C2, "tree": t2}}}},
                            {"id": "n_c", "name": "cedar", "reported": {"toolchain_receipts": {"hexkit": {"commit": C1, "tree": t1}}}}]
            self.assertEqual(toolchains.receipt_of("n_me", mine, "hexkit", row)["differs"], [{"node": "alder", "tree": t2}])
            # What its steps ran with, and the entry's sentence where it kept the network.
            self.assertEqual((got["net"], got["why"]), ("", ""))
            for net, why, said in (("cut", "", ""), ("open", "", ""), ("online", SENTENCE, SENTENCE), ("cut", SENTENCE, "")):
                rep = {"toolchain_receipts": {"hexkit": {**mine["toolchain_receipts"]["hexkit"], "net": net, **({"why": why} if why else {})}}}
                got = toolchains.receipt_of("n_me", rep, "hexkit", row)
                self.assertEqual((got["net"], got["why"]), (net, said))
            # Installed before receipts, or by an agent from before them.
            self.assertIsNone(toolchains.receipt_of("n_me", {}, "hexkit", row))
            self.assertIsNone(toolchains.receipt_of("n_me", mine, "other", row))


class SameInstall(unittest.TestCase):
    """A pack kept again with a change only the controller reads is a new
    commit in its repository here, and the copy a node has of the earlier
    one is what the new one would install: not stale. A change to what an
    install puts there is."""
    MANIFEST = {"name": "hexkit", "format": 7, "label": "Hexkit", "about": "Hex tools.",
                "platforms": ["linux/amd64"], "layout": {"bin": ["bin"], "tool": "bin/hexkit"},
                "install": {"steps": [["{dir}/install.sh"]], "verify": ["{dir}/bin/hexkit", "--version"]},
                "agent": {"hooks": {"stop": ["{dir}/bin/hexkit", "stop"]}}}

    def setUp(self):
        import toolpacks  # noqa: PLC0415
        import toolchains  # noqa: PLC0415
        self.tp, self.tc = toolpacks, toolchains
        self.hosted = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.hosted, True)
        patch = mock.patch.object(toolpacks, "HOSTED", Path(self.hosted))
        patch.start()
        self.addCleanup(patch.stop)
        toolpacks._same_install.clear()
        self.work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.work, True)
        toolpacks._git(["init", "-q", "--bare", "-b", "main", os.path.join(self.hosted, "hexkit.git")])

    def keep(self, manifest, files=None):
        shutil.rmtree(self.work)
        os.makedirs(self.work)
        put(self.work, "bbtool.json", json.dumps(manifest))
        for rel, text in (files or {"install.sh": "#!/bin/sh\n"}).items():
            put(self.work, rel, text)
        for args in (["read-tree", "--empty"], ["add", "-A", "."], ["commit", "-q", "--allow-empty", "-m", "kept"]):
            r = self.tp._git_here("hexkit", *args, work=self.work)
            self.assertEqual(r.returncode, 0, r.stderr)
        return self.tp._git_here("hexkit", "rev-parse", "refs/heads/main").stdout.strip()

    def stale(self, was, now):
        rep = {"toolchain_receipts": {"hexkit": {"commit": was, "tree": "1" * 64, "files": 2, "bytes": 1, "at": 1}}}
        with mock.patch.object(self.tc, "nodes", None):
            return self.tc.receipt_of("n_me", rep, "hexkit", {"source": {"commit": now}, "pack": {}})["stale"]

    def test_only_what_an_install_lands_makes_a_copy_stale(self):
        import copy  # noqa: PLC0415
        was = self.keep(self.MANIFEST)
        hooks = copy.deepcopy(self.MANIFEST)
        hooks["agent"]["hooks"]["stop"] = ["{dir}/bin/hexkit", "halt"]
        hooks["about"] = "Hex tools, said again."
        now = self.keep(hooks)
        self.assertNotEqual(was, now)
        self.assertEqual(self.stale(was, now), "", "a change to the agent's hooks and the page's words alone")
        # Asked again, it is answered from what was kept, git not run.
        with mock.patch.object(self.tp, "_git", side_effect=AssertionError("git ran again")):
            self.assertEqual(self.stale(was, now), "")
        steps = copy.deepcopy(self.MANIFEST)
        steps["install"]["steps"].append(["{dir}/install.sh", "--more"])
        now = self.keep(steps)
        self.assertEqual(self.stale(was, now), now, "its install steps")
        layout = copy.deepcopy(self.MANIFEST)
        layout["layout"]["bin"] = ["bin", "sbin"]
        now = self.keep(layout)
        self.assertEqual(self.stale(was, now), now, "its layout")
        now = self.keep(self.MANIFEST, {"install.sh": "#!/bin/sh\necho more\n"})
        self.assertEqual(self.stale(was, now), now, "another file of the pack")
        # A commit the repository no longer has, or one never kept here.
        self.assertEqual(self.stale("c" * 40, now), now)
        self.assertFalse(self.tp.same_install("absent", was, now))


if __name__ == "__main__":
    unittest.main()
