"""The kept manifests are not only read: what an install does with each is
done. A pack of every format becomes the catalog row its install runs
from; an agent a pack brings, at every format one was written in, is one a
session may start, its launcher written and its hooks file laid out by the
one writer; and an official agent that carries its whole adapter gives the
adapter the catalog's copy takes a row's place with. A later AerieOS that
could read a manifest and no longer install from it fails here."""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import agentids  # noqa: E402
import catalogagents  # noqa: E402
import packformat  # noqa: E402
import toolpacks  # noqa: E402

KEPT = Path(HERE) / "packformat"


def kept():
    """(format, name, manifest) for every kept pack manifest."""
    for n in range(1, packformat.FORMAT + 1):
        for p in sorted((KEPT / str(n)).glob("*.json")):
            if not p.name.endswith(".bbapp.json"):
                yield n, p.name, json.loads(p.read_text())


class Runs(unittest.TestCase):
    def test_a_pack_of_every_format_is_the_row_its_install_runs_from(self):
        seen = set()
        for n, name, m in kept():
            if m.get("tier") == "official":
                continue
            clean, errors = toolpacks.validate(m)
            self.assertEqual(errors, [], name)
            row = toolpacks.recipe({"name": clean["name"], "url": "https://example.com/" + clean["name"], "commit": "a" * 40, "manifest": clean})
            self.assertEqual((row["name"], row["source"]["kind"], row["pack"]["commit"]), (clean["name"], "git", "a" * 40), name)
            self.assertEqual(row["verbs"], clean["verbs"], name)
            self.assertEqual(row["source"].get("fetch") or [], clean.get("fetch") or [], name)
            seen.add(n)
        self.assertTrue({1, 3, 5, packformat.FORMAT} <= seen, seen)

    def test_an_agent_a_pack_brings_is_started_by_the_one_writer_at_every_format(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        rows, formats = [], set()
        for n, _name, m in kept():
            clean = toolpacks.validate(m)[0] if m.get("tier") != "official" else None
            if clean and clean.get("pack_agent"):
                rows.append({"name": clean["name"], "agent": clean["pack_agent"]})
                formats.add(n)
        self.assertTrue({1, 2, toolpacks.LAUNCH_FORMAT} <= formats, formats)
        with open(os.path.join(d, "toolpacks.json"), "w", encoding="utf-8") as f:
            json.dump({"toolchains": rows}, f)
        loader = importlib.machinery.SourceFileLoader("bb_agent_hook_corpus", os.path.join(HERE, "..", "bb-agent-hook"))
        spec = importlib.util.spec_from_loader("bb_agent_hook_corpus", loader)
        hook = importlib.util.module_from_spec(spec)
        with mock.patch.dict(os.environ, {"AERIE_TOOLPACKS_JSON": os.path.join(d, "toolpacks.json"), "HOME": d, "AERIE_AGENT_BRIEFING": os.path.join(d, "brief.txt")}):
            loader.exec_module(hook)
            for r in rows:
                name = r["name"]
                self.assertIn(f"AGENT_ID={name}\n", hook.agent_facts(name), name)
                lines = hook.launch_lines(name, os.path.join(d, "cache"), os.path.join(d, "t"))
                self.assertIsNotNone(lines, name)
                self.assertIsNotNone(hook.launch_respawn(name, os.path.join(d, "t")), name)
                wrote = hook.pack_hooks(name, d, f"/b/bb-agent-hook {name}")
                self.assertTrue(wrote and os.path.isfile(wrote), name)
                with open(wrote, encoding="utf-8") as f:
                    self.assertIn(f"bb-agent-hook {name} pre", f.read(), name)
                self.assertIn(hook.protocol(name), ("exit", "decision", "answers"), name)

    def test_an_official_agent_s_whole_adapter_is_one_the_catalog_s_copy_can_be(self):
        found = 0
        for _n, name, m in kept():
            if m.get("tier") != "official" or not isinstance(m.get("agent"), dict) or not m["agent"].get("launch"):
                continue
            clean, errors = toolpacks.validate(m, official=True)
            self.assertEqual(errors, [], name)
            theirs = catalogagents.adapter_of(clean["agent"])
            self.assertTrue(theirs and theirs["rev"] >= 1, name)
            self.assertTrue(set(theirs) - {"rev"} <= set(agentids.ADAPTER), name)
            # Laid over a row of its id, it is the row's adapter whole.
            row = {"id": m["name"], "rev": 1, "command": clean["agent"]["command"], "reported": clean["agent"]["reported"], "mcp": {"file": "x", "key": "y"}}
            got = agentids.merged([row], {m["name"]: theirs})[0]
            self.assertEqual((got["rev"], got["launch"], got["command"], got.get("adapter_from")), (theirs["rev"], theirs["launch"], row["command"], "catalog"), name)
            found += 1
        self.assertGreaterEqual(found, 1)


if __name__ == "__main__":
    unittest.main()
