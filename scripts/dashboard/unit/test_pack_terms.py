"""What installing a pack this tree ships is under, said by the pack: each
coding agent's manifest names its maker's own terms, every one with a link a
row can draw."""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(HERE, ".."))
import toolpacks  # noqa: E402

AGENTS = os.path.join(ROOT, "packs", "agents")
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


if __name__ == "__main__":
    unittest.main()
