"""A shipped coding agent's adapter from the catalog when the catalog's is
newer: every row's adapter comes back from its official pack's manifest
meaning what the row means, a newer one is fetched at its pin and held to
the one reading of an adapter, the controller's table carries it in the
row's place and the nodes' bundle in the catalog's file beside the shipped
one, one that would hold the agent to less is refused, and the release's
row is what runs whenever the catalog's is no newer."""
import copy
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import agentids  # noqa: E402
import agents  # noqa: E402
import catalogagents  # noqa: E402
import catalogindex  # noqa: E402
import toolpacks  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
ROWS = catalogagents.shipped()


def plain(d):
    """A row's words without its notes."""
    return {k: plain(v) for k, v in d.items() if not k.startswith("//")} if isinstance(d, dict) else d


def manifest(agent):
    return json.loads((ROOT / "packs" / "agents" / agent / "bbtool.json").read_text())


def entry(agent, rev, commit="a" * 40):
    return {"name": agent, "url": "https://example.com/catalog", "commit": commit, "sha256": "b" * 64, "tier": "official",
            "format": toolpacks.LAUNCH_FORMAT, "adapter_rev": rev, "path": f"packs/agents/{agent}"}


def serving(m):
    return lambda *a, **k: {"files": {"bbtool.json": json.dumps(m).encode()}}


class Whole(unittest.TestCase):
    def test_every_row_s_adapter_comes_back_from_its_pack_no_weaker_and_started_the_same(self):
        self.assertEqual(sorted(p.name for p in (ROOT / "packs" / "agents").iterdir()), sorted(r["id"] for r in ROWS))
        for r in ROWS:
            got, errors = toolpacks.validate(manifest(r["id"]), official=True)
            self.assertEqual(errors, [], r["id"])
            self.assertEqual(got["format"], toolpacks.LAUNCH_FORMAT, r["id"])
            theirs = catalogagents.adapter_of(got["agent"])
            self.assertEqual(theirs["rev"], catalogagents.rev_of(r), r["id"])
            self.assertEqual(catalogagents.weaker(theirs, r), "", r["id"])
            # The words a launcher is written from are the row's own.
            self.assertEqual(theirs["launch"], plain(r["launch"]), r["id"])
            self.assertEqual(theirs["hooks"]["events"], r["hooks"]["events"], r["id"])
            for k in ("models", "efforts", "model_from", "state_from", "log", "mcp", "plugins"):
                self.assertEqual(theirs.get(k), plain(r.get(k)) if isinstance(r.get(k), dict) else r.get(k), (r["id"], k))

    def test_the_index_carries_the_adapter_s_rev_with_a_pin(self):
        pin = catalogindex._pin({"commit": "a" * 40, "sha256": "b" * 64, "format": 6, "adapter_rev": 3, "install_rev": 2})
        self.assertEqual((pin["adapter_rev"], pin["install_rev"]), (3, 2))
        self.assertNotIn("adapter_rev", catalogindex._pin({"commit": "a" * 40, "sha256": "b" * 64, "format": 6, "adapter_rev": "3"}))


class Taken(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.said = []

        def write(path, doc):
            with open(path, "w", encoding="utf-8") as f:
                json.dump(doc, f)
        catalogagents.configure(state=self.d, write_json=write, audit=lambda *a: self.said.append(a[1:3]),
                                changed=lambda: agents.retable(catalogagents.newer()))
        catalogagents._trying.clear()
        catalogagents._refused.clear()
        self.addCleanup(agents.retable)
        self.agent = next(r["id"] for r in ROWS if r.get("models") and (r.get("model_from") or "list") == "list")
        self.row = next(r for r in ROWS if r["id"] == self.agent)
        self.m = manifest(self.agent)

    def newer(self, rev=2, **agent):
        m = copy.deepcopy(self.m)
        m["agent"].update(rev=rev, **agent)
        return m

    def test_a_newer_adapter_is_in_the_table_and_the_bundle_s_file(self):
        idx = {"packs": [entry(self.agent, 2)]}
        self.assertEqual([n for n, _e in catalogagents.wanted(idx)], [self.agent])
        self.assertEqual(catalogagents.refresh(idx, serving(self.newer(models=["model-next"])), toolpacks.validate), [(self.agent, "")])
        a = agents.get(self.agent)
        self.assertEqual((a.models, a.rev, a.adapter_from, a.command), (("model-next",), 2, "catalog", self.row.get("command") or self.agent))
        self.assertEqual(agents.MODELS[self.agent], ("model-next",))
        self.assertIn(("agent-adapter-taken", f"{self.agent} rev 1 to 2"), self.said)
        self.assertEqual(catalogagents.wanted(idx), [], "taken: nothing newer is wanted")
        # The bundle's file of the catalog's newer rows carries it, with the toolchains' as they came.
        text = catalogagents.text(json.dumps({"toolchains": [{"name": "x"}]}))
        doc = json.loads(text)
        self.assertEqual((doc["toolchains"], doc["agents"][self.agent]["models"]), ([{"name": "x"}], ["model-next"]))
        self.assertEqual(json.loads(catalogagents.text("{}", json.dumps({"toolchains": [{"name": "newer"}]})))["toolchains"], [{"name": "newer"}])
        # ...which a node's readers lay over the table by the one rule.
        merged = agentids.merged(ROWS, doc["agents"])
        mine = next(r for r in merged if r["id"] == self.agent)
        self.assertEqual((mine["models"], mine["rev"], mine["adapter_from"], mine["reported"]), (["model-next"], 2, "catalog", self.row["reported"]))
        self.assertEqual([r for r in merged if r["id"] != self.agent], [r for r in ROWS if r["id"] != self.agent])

    def test_one_that_holds_the_agent_to_less_is_refused_and_the_row_stays(self):
        for change, why in ((lambda m: m["agent"]["hooks"]["events"].pop("stop"), None),
                            (lambda m: m["agent"]["hooks"]["events"].pop(next(k for k in m["agent"]["hooks"]["events"] if k not in ("pre", "prompt", "stop"))), "names no hook for"),
                            (lambda m: m["agent"]["hooks"].update(file="elsewhere/hooks.json"), "somewhere else"),
                            (lambda m: m["agent"]["signin"]["flow"].update(kept=".other/auth.json"), "seal and watch"),
                            (lambda m: m["agent"]["launch"].update(later=1), "does not read"),
                            (lambda m: m.update(name="other"), None)):
            catalogagents._trying.clear()
            m = self.newer()
            change(m)
            got = catalogagents.refresh({"packs": [entry(self.agent, 2, commit=os.urandom(20).hex())]}, serving(m), toolpacks.validate)
            self.assertEqual(len(got), 1)
            self.assertTrue(got[0][1], got)
            if why:
                self.assertIn(why, got[0][1])
            self.assertEqual(agents.get(self.agent).rev, 1)
            self.assertEqual(catalogagents.kept(), {})
        self.assertIn(("agent-adapter-refused", f"{self.agent} rev 1 to 2"), self.said)

    def test_no_newer_than_the_row_is_not_fetched_and_a_kept_one_an_upgrade_caught_up_with_is_dropped(self):
        fetched = []
        catalogagents.refresh({"packs": [entry(self.agent, 1)]}, lambda *a, **k: fetched.append(a) or {"error": "x"}, toolpacks.validate)
        self.assertEqual(fetched, [])
        catalogagents.refresh({"packs": [entry(self.agent, 2)]}, serving(self.newer()), toolpacks.validate)
        self.assertEqual(list(catalogagents.kept()), [self.agent])
        # The same state under a release whose own row is at that rev.
        caught = [{**r, "rev": 2} if r["id"] == self.agent else r for r in ROWS]
        self.assertEqual(catalogagents.newer(caught), {})
        catalogagents.refresh({"packs": []}, serving(self.m), toolpacks.validate, rows=caught)
        self.assertEqual(catalogagents.kept(), {})

    def test_a_pin_from_any_tier_but_official_is_never_an_adapter(self):
        for e in ({**entry(self.agent, 2), "tier": "vetted"}, {**entry(self.agent, 2), "withdrawn": True}, {**entry("nobody", 2)},
                  {**entry(self.agent, 2), "format": 99}):
            self.assertEqual(catalogagents.wanted({"packs": [e]}), [], e)


class OnANode(unittest.TestCase):
    """A bundle as a node unpacks it: the table as its release signed it,
    and the catalog's newer adapter in the file of the catalog's rows
    beside the toolchains' catalog, a member name a pinned node admits."""

    def setUp(self):
        self.b = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.b, True)
        for sub in ("scripts/lib", "scripts/dashboard", "config"):
            os.makedirs(os.path.join(self.b, sub))
        for rel in ("scripts/lib/agentids.py", "scripts/lib/product.py", "scripts/lib/names", "scripts/dashboard/agent-table.json", "scripts/dashboard/bb-agent-hook",
                    "scripts/dashboard/agents.py", "scripts/dashboard/agent-recipes.json"):
            shutil.copy(ROOT / rel, os.path.join(self.b, rel))
        self.agent = next(r["id"] for r in ROWS if r.get("models") and (r.get("model_from") or "list") == "list")
        self.row = next(r for r in ROWS if r["id"] == self.agent)
        with open(os.path.join(self.b, "config", "toolchains.json"), "w") as f:
            json.dump({"toolchains": [{"name": "zig", "rev": 1}]}, f)

    def hook(self, *args, **env):
        import subprocess
        r = subprocess.run([sys.executable, os.path.join(self.b, "scripts", "dashboard", "bb-agent-hook"), *args], capture_output=True, text=True,
                           env={"PATH": os.environ["PATH"], "HOME": self.b, **env}, timeout=60, check=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_the_launcher_reads_the_newer_adapter_and_the_release_s_row_without_one(self):
        self.assertIn(f"AGENT_MODELS='{' '.join(self.row['models'])}'", self.hook("--agent-facts", self.agent))
        adapter = {k: self.row[k] for k in agentids.ADAPTER if self.row.get(k) is not None}
        with open(os.path.join(self.b, "config", "toolchains.catalog.json"), "w") as f:
            json.dump({"toolchains": [{"name": "zig", "rev": 1}], "agents": {self.agent: {**adapter, "rev": 2, "models": ["model-next"]}}}, f)
        self.assertIn("AGENT_MODELS=model-next\n", self.hook("--agent-facts", self.agent))
        lines = self.hook("--launch-lines", self.agent, "/c", "/t", LAUNCH_MODEL="model-next")
        self.assertIn('case " model-next " in', lines)
        # One no newer than the row, and a file that does not read, leave the row.
        for doc in ({"agents": {self.agent: {**adapter, "rev": 1, "models": ["older"]}}}, "{", {"agents": []}):
            with open(os.path.join(self.b, "config", "toolchains.catalog.json"), "w") as f:
                f.write(doc if isinstance(doc, str) else json.dumps(doc))
            self.assertIn(f"AGENT_MODELS='{' '.join(self.row['models'])}'", self.hook("--agent-facts", self.agent), doc)

    def test_a_pinned_node_admits_the_file_and_its_toolchain_readers_pass_the_agents_over(self):
        sys.path.insert(0, str(ROOT / "scripts" / "agent"))
        from aerieos_agent import release, toolchains as agent_toolchains  # noqa: PLC0415
        self.assertTrue(release.BUNDLE_ADDS.fullmatch("config/toolchains.catalog.json"))
        self.assertFalse(release.BUNDLE_ADDS.fullmatch("scripts/dashboard/agent-table.catalog.json"), "no member of its own: an older agent would refuse the bundle")
        with open(os.path.join(self.b, "config", "toolchains.catalog.json"), "w") as f:
            json.dump({"toolchains": [{"name": "zig", "rev": 2}], "agents": {"x": {"rev": 9}}}, f)
        got = agent_toolchains.read_catalog(self.b)
        self.assertTrue(got)


if __name__ == "__main__":
    unittest.main()
