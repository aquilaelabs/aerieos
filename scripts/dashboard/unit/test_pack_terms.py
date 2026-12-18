"""What installing a pack this tree ships is under, said by the pack: each
coding agent's manifest names its maker's own terms, every one with a link a
row can draw, and each service's entry the licenses of the programs it
runs, from the services' one table to its Library row."""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(HERE, ".."))
import library  # noqa: E402
import services  # noqa: E402
import toolpacks  # noqa: E402

AGENTS = os.path.join(ROOT, "test", "agent-packs")
# Whose site each agent's terms are read on: its maker's own, and the
# repository its program is released from.
OWN = {"claude": ("https://www.anthropic.com/",),
       "codex": ("https://openai.com/", "https://github.com/openai/codex/"),
       "copilot": ("https://docs.github.com/", "https://github.com/github/copilot-cli/"),
       "grok": ("https://x.ai/",),
       "open": ("https://github.com/anomalyco/opencode/", "https://opencode.ai/")}


def manifest(folder, name):
    with open(os.path.join(folder, name, "bbtool.json"), encoding="utf-8") as f:
        return json.load(f)


class AgentTerms(unittest.TestCase):
    def test_every_coding_agent_names_its_makers_own_terms(self):
        self.assertEqual(sorted(os.listdir(AGENTS)), sorted(OWN))
        for name, sites in OWN.items():
            terms = manifest(AGENTS, name)["terms"]
            self.assertTrue(terms, name)
            for t in terms:
                self.assertTrue(t["label"] and t["url"].startswith(sites), (name, t))
            # ...and the one reading of a pack keeps each as it is written.
            clean, errors = toolpacks.validate(manifest(AGENTS, name), official=True)
            self.assertEqual(errors, [], name)
            self.assertEqual(clean["terms"], [{"label": t["label"], "url": t["url"]} for t in terms], name)

    def test_no_agent_marks_a_term_as_one_install_asks_about(self):
        # A pack's terms are read as a label and a link alone
        # (toolpacks.validate), so `accept` on one would say what no install
        # of a pack does.
        for name in OWN:
            self.assertFalse([t for t in manifest(AGENTS, name)["terms"] if "accept" in t], name)
        m = dict(manifest(AGENTS, "claude"), terms=[{"label": "Terms", "url": "https://example.com/terms", "accept": True}])
        self.assertEqual(toolpacks.validate(m, official=True)[0]["terms"], [{"label": "Terms", "url": "https://example.com/terms"}])


class ServiceTerms(unittest.TestCase):
    # The programs each service runs, which its terms name one for one.
    RUNS = {"router": ("LiteLLM", "Ollama", "PostgreSQL"), "nginx": ("nginx",),
            "scanners": ("Semgrep", "Trivy", "mobsfscan"), "k3s": ("k3s",)}

    def test_the_table_names_a_license_for_each_program_a_service_runs(self):
        self.assertEqual(set(self.RUNS), set(services.KINDS))
        for kind, runs in self.RUNS.items():
            terms = services.TABLE[kind]["terms"]
            self.assertEqual([t["label"].split(" ")[0] for t in terms], list(runs), kind)
            for t in terms:
                self.assertTrue(t["url"].startswith("https://") and len(t["label"]) <= 120, (kind, t))

    def test_each_entry_and_its_written_pack_carry_the_tables_terms(self):
        for m in services.packs():
            kind = m["service"]["kind"]
            self.assertEqual(m["terms"], services.TABLE[kind]["terms"], kind)
            self.assertIsNot(m["terms"][0], services.TABLE[kind]["terms"][0], "the table's own rows are not handed out")
            self.assertEqual(manifest(os.path.join(ROOT, "packs", "services"), m["name"])["terms"], m["terms"], kind)

    def test_a_service_s_library_row_carries_its_terms(self):
        m = next(x for x in services.packs() if x["name"] == "nginx")
        clean, errors = toolpacks.validate(m, shipped=(), official=True)
        self.assertEqual(errors, [])
        tc = {"name": "box", "live": True, "platform": "linux/amd64", "items": []}
        rows = library.rows(tc, [], None, None, services=[{"manifest": clean, "status": {"deployed": False}, "ready": "", "removes": ""}])
        row = next(r for r in rows if r["kind"] == "service")
        self.assertEqual(row["terms"], [{"label": "nginx (2-clause BSD)", "url": "https://nginx.org/LICENSE"}])


if __name__ == "__main__":
    unittest.main()
