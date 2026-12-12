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
import packformat  # noqa: E402
import toolpacks  # noqa: E402
sys.path.insert(0, HERE)
import rowsfile  # noqa: E402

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

    def test_an_agent_is_started_by_the_one_writer_at_every_format_whoever_packed_it(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        rows, formats, own = [], set(), 0
        for n, _name, m in kept():
            # One of AerieOS's own is read by the same reading, on the
            # caller's word that it is one; an earlier release's shape of
            # one is no pack and is passed over (test_packformat).
            clean = toolpacks.validate(m, official=m.get("tier") == "official")[0]
            if clean and clean.get("pack_agent"):
                rows.append({"name": clean["name"], "agent": clean["pack_agent"]})
                formats.add(n)
                own += m.get("tier") == "official"
        self.assertTrue({1, 2, toolpacks.LAUNCH_FORMAT, toolpacks.AGENT_PACK_FORMAT} <= formats, formats)
        self.assertGreaterEqual(own, 1, "one of AerieOS's own among them")
        rowsfile.write_adapters(os.path.join(d, "agents.json"), {r["name"]: r["agent"] for r in rows})
        loader = importlib.machinery.SourceFileLoader("bb_agent_hook_corpus", os.path.join(HERE, "..", "bb-agent-hook"))
        spec = importlib.util.spec_from_loader("bb_agent_hook_corpus", loader)
        hook = importlib.util.module_from_spec(spec)
        with mock.patch.dict(os.environ, {"AERIE_AGENTS_JSON": os.path.join(d, "agents.json"), "HOME": d, "AERIE_AGENT_BRIEFING": os.path.join(d, "brief.txt")}):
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


if __name__ == "__main__":
    unittest.main()
