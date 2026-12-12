"""The node agent's legacy.py: what a node still holds of the coding agents
as a release from before every agent was a pack installed them. The copies
stay on a session's PATH and are said in the census until the node's
toolchain store holds that agent's pack; then they are taken away, the
pinned folder and what the installer left under the session account's
home, and never a path outside either."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agentpkg  # noqa: E402

node = agentpkg.load("aerieos_agent_legacy")
legacy = node.module("legacy")


class Case(unittest.TestCase):
    def setUp(self):
        self.d = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        self.root, self.store, self.home = (os.path.join(self.d, x) for x in ("lib", "store", "home"))
        for x in (self.root, self.store, self.home):
            os.makedirs(x)
        p = mock.patch.object(legacy, "PINNED_ROOT", self.root)
        p.start()
        self.addCleanup(p.stop)
        legacy.log = lambda *a, **k: None
        self.table = legacy.table()
        self.assertTrue(self.table, "the file beside the module reads")
        self.ids = list(self.table)

    def program(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("#!/bin/sh\n")
        os.chmod(path, 0o755)
        return path

    def pin(self, agent):
        r = self.table[agent]
        return self.program(os.path.join(self.root, r["pinned"], r["command"]))

    def in_store(self, agent):
        return self.program(os.path.join(self.store, agent, "bin", self.table[agent]["command"]))


class Table(Case):
    def test_every_row_is_plain_paths_and_a_program_s_name(self):
        for agent, r in self.table.items():
            self.assertRegex(agent, r"^[a-z][a-z0-9]{1,15}$")
            for rel in (r["pinned"], *r["home"]):
                self.assertFalse(rel.startswith("/") or ".." in rel.split("/"), (agent, rel))
            self.assertRegex(r["command"], r"^[a-z][a-z0-9._-]{0,39}$")

    def test_a_row_that_is_not_plain_is_no_row(self):
        doc = {"agents": {"good": {"pinned": "agents/good", "command": "good", "home": [".local/bin/good", "/etc/passwd", "../x", 5]},
                          "Bad": {"pinned": "x", "command": "x"}, "up": {"pinned": "../etc", "command": "x"},
                          "abs": {"pinned": "/etc", "command": "x"}, "cmd": {"pinned": "x", "command": "rm -rf"}, "no": "row"}}
        with mock.patch.object(legacy.pkgutil, "get_data", lambda *_a: json.dumps(doc).encode()):
            self.assertEqual(legacy.table(), {"good": {"pinned": "agents/good", "command": "good", "home": [".local/bin/good"]}})
        with mock.patch.object(legacy.pkgutil, "get_data", lambda *_a: b"not json"):
            self.assertEqual(legacy.table(), {})
        with mock.patch.object(legacy.pkgutil, "get_data", lambda *_a: b"[]"):
            self.assertEqual(legacy.table(), {})


class Held(Case):
    def test_what_is_held_is_what_is_still_pinned_and_it_stays_on_the_path(self):
        self.assertEqual((legacy.held(), legacy.path_dirs()), ([], []))
        a, b = self.ids[0], self.ids[1]
        self.pin(a), self.pin(b)
        self.assertEqual(legacy.held(), [a, b], "in the file's order")
        self.assertEqual(legacy.path_dirs(), [os.path.join(self.root, self.table[x]["pinned"]) for x in (a, b)])
        # A folder with no program in it, or one that cannot run, is none.
        os.chmod(os.path.join(self.root, self.table[b]["pinned"], self.table[b]["command"]), 0o644)
        self.assertEqual(legacy.held(), [a])


class Sweep(Case):
    def left(self, agent):
        """What the older installer left under the home, each made here."""
        out = []
        for rel in self.table[agent]["home"]:
            out.append(self.program(os.path.join(self.home, rel)))
        return out

    def test_only_an_agent_whose_pack_the_store_holds_is_taken_away(self):
        a, b = self.ids[0], self.ids[1]
        self.pin(a), self.pin(b)
        mine, theirs = self.left(a), self.left(b)
        self.assertEqual(legacy.sweep(self.store, self.home), [], "the store holds neither: each copy is all a session has")
        self.assertEqual(legacy.held(), [a, b])
        self.in_store(a)
        self.assertEqual(legacy.sweep(self.store, self.home), [a])
        self.assertEqual(legacy.held(), [b])
        self.assertFalse(os.path.exists(os.path.join(self.root, self.table[a]["pinned"])))
        self.assertFalse(any(os.path.lexists(p) for p in mine))
        self.assertTrue(all(os.path.exists(p) for p in theirs), "the other agent's is left where it is")
        self.assertEqual(legacy.sweep(self.store, self.home), [], "and nothing is taken twice")
        self.assertEqual(legacy.sweep("", self.home), [], "no store: nothing")

    def test_a_folder_under_the_home_goes_whole_and_with_no_home_only_the_pin(self):
        a = next(x for x in self.ids if any(os.path.dirname(h) for h in self.table[x]["home"]))
        self.pin(a)
        self.in_store(a)
        folder = os.path.join(self.home, self.table[a]["home"][-1])
        os.makedirs(os.path.join(folder, "versions"))
        self.assertEqual(legacy.sweep(self.store), [a])
        self.assertTrue(os.path.isdir(folder), "no home named: nothing under one is touched")
        self.pin(a)
        self.assertEqual(legacy.sweep(self.store, self.home), [a])
        self.assertFalse(os.path.exists(folder))

    def test_nothing_outside_the_home_is_touched_and_no_link_is_followed(self):
        a = self.ids[0]
        self.in_store(a)
        outside = os.path.join(self.d, "outside")
        kept = self.program(os.path.join(outside, os.path.basename(self.table[a]["home"][0])))
        # The folder a copy would be in is a link out of the home.
        rel = self.table[a]["home"][0]
        os.makedirs(os.path.dirname(os.path.dirname(os.path.join(self.home, rel))), exist_ok=True)
        os.symlink(outside, os.path.dirname(os.path.join(self.home, rel)))
        legacy.sweep(self.store, self.home)
        self.assertTrue(os.path.isfile(kept), "what a link leads to outside the home stays")
        # A copy that is itself a link is unlinked, and what it names stays.
        os.unlink(os.path.dirname(os.path.join(self.home, rel)))
        os.makedirs(os.path.dirname(os.path.join(self.home, rel)))
        os.symlink(kept, os.path.join(self.home, rel))
        legacy.sweep(self.store, self.home)
        self.assertFalse(os.path.lexists(os.path.join(self.home, rel)))
        self.assertTrue(os.path.isfile(kept))
        # A pinned folder that is a link is left alone.
        pinned = os.path.join(self.root, self.table[a]["pinned"])
        os.makedirs(os.path.dirname(pinned), exist_ok=True)
        os.symlink(outside, pinned)
        legacy.sweep(self.store, self.home)
        self.assertTrue(os.path.islink(pinned) and os.path.isfile(kept))


if __name__ == "__main__":
    unittest.main()
