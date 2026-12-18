"""Migration 0047: a coding agent a release carried becomes the catalog's
entry on the install that has it, kept as it is, so the Library offers the
catalog's pin of it as an Update."""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.append(os.path.join(os.path.dirname(HERE), "..", "lib"))
import addresses  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "m0047", os.path.join(os.path.dirname(HERE), "statemigrations", "0047_carried_agents_are_catalog_entries.py"))
m0047 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m0047)


class CarriedAgents(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.state, True)

    def put(self, packs):
        (self.state / "toolpacks.json").write_text(json.dumps({"packs": packs}), encoding="utf-8")

    def got(self):
        return json.loads((self.state / "toolpacks.json").read_text(encoding="utf-8"))["packs"]

    def test_a_carried_agent_is_the_catalogs_entry_kept_as_it_is(self):
        carried = {"name": "codex", "url": "bundled:codex", "hosted": True, "commit": "c" * 40, "tier": "official",
                   "bundled": "d" * 64, "manifest": {"name": "codex", "pack_agent": {"command": "codex"}}, "by": "AerieOS", "at": 5}
        self.put({"codex": dict(carried)})
        m0047.run({"state": str(self.state)})
        rec = self.got()["codex"]
        self.assertEqual((rec["url"], rec["path"], rec["tier"]), (addresses.CATALOG_REPO, addresses.CATALOG_AGENTS + "codex", "official"))
        self.assertNotIn("bundled", rec)
        # Its copy here, its commit and what it is are as they were: nothing is installed again.
        self.assertEqual({k: rec[k] for k in ("hosted", "commit", "manifest", "by", "at")},
                         {k: carried[k] for k in ("hosted", "commit", "manifest", "by", "at")})

    def test_what_was_never_carried_is_left_alone_and_a_second_run_moves_nothing(self):
        theirs = {"name": "kite", "url": "https://example.org/kite", "commit": "a" * 40, "tier": "url"}
        catalogs = {"name": "grok", "url": addresses.CATALOG_REPO, "path": "packs/agents/grok", "commit": "b" * 40, "tier": "official", "hosted": True}
        self.put({"kite": theirs, "grok": catalogs, "claude": {"name": "claude", "url": "bundled:claude", "bundled": "e" * 64}})
        m0047.run({"state": str(self.state)})
        once = self.got()
        self.assertEqual((once["kite"], once["grok"]), (theirs, catalogs))
        before = (self.state / "toolpacks.json").stat().st_mtime_ns
        m0047.run({"state": str(self.state)})
        self.assertEqual(self.got(), once)
        self.assertEqual((self.state / "toolpacks.json").stat().st_mtime_ns, before, "nothing to move, nothing written")

    def test_an_install_with_no_packs_or_an_unreadable_file_is_left_as_it_is(self):
        m0047.run({"state": str(self.state)})
        self.assertFalse((self.state / "toolpacks.json").exists())
        (self.state / "toolpacks.json").write_text("not json", encoding="utf-8")
        m0047.run({"state": str(self.state)})
        self.assertEqual((self.state / "toolpacks.json").read_text(encoding="utf-8"), "not json")

    def test_the_migration_says_the_addresses_the_tree_does(self):
        # Written out in the migration, which is never edited once shipped:
        # held here to the one list while they are the same.
        self.assertEqual((m0047.CATALOG_REPO, m0047.CATALOG_AGENTS), (addresses.CATALOG_REPO, addresses.CATALOG_AGENTS))


if __name__ == "__main__":
    unittest.main()
