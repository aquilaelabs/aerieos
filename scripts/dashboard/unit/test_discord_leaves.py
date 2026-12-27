"""Migration 0049: what an install kept for a space's Discord server is
taken off (the connections file with its sealed tokens, the Manage Discord
dial, the Connected services rows), the administrators told once which
spaces had one, and a second run finds nothing."""
import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "m0049", os.path.join(os.path.dirname(HERE), "statemigrations", "0050_discord_leaves.py"))
m0049 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m0049)


class DiscordLeaves(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.state, True)

    def put(self, name, doc):
        (self.state / name).write_text(json.dumps(doc))

    def got(self, name):
        return json.loads((self.state / name).read_text())

    def test_a_connected_space_is_taken_off_and_the_administrators_told(self):
        self.put("discord.json", {"alpha": {"token": "sealed", "guild": "1", "plans": []}})
        self.put("claude-prefs.json", {"projects": {"alpha": {"discord": "auto", "kube": "ask"},
                                                    "beta": {"overrides": ["discord", "kube"], "discord": "ask"}}})
        self.put("connections.json", {"discord:alpha": {"by": "ada"}, "git:alpha": {"by": "ada"}})
        self.put("projects.json", {"projects": {"alpha": {"name": "Alpha"}}})
        self.put("users.json", {"users": {"ada": {"uid": "u_0000000a", "role": "owner"},
                                          "bo": {"uid": "u_0000000b", "role": "user"}}})
        m0049.run({"state": str(self.state)})
        self.assertFalse((self.state / "discord.json").exists(), "the connections and their tokens are gone")
        recs = self.got("claude-prefs.json")["projects"]
        self.assertEqual(recs["alpha"], {"kube": "ask"})
        self.assertEqual(recs["beta"], {"overrides": ["kube"]})
        self.assertEqual(self.got("connections.json"), {"git:alpha": {"by": "ada"}})
        said = self.got("notices/u_0000000a.json")
        self.assertEqual(len(said), 1)
        self.assertIn("Alpha", said[0]["text"])
        self.assertIn("developer portal", said[0]["text"])
        self.assertFalse((self.state / "notices" / "u_0000000b.json").exists(), "an account that is no administrator is not told")
        m0049.run({"state": str(self.state)})
        self.assertEqual(len(self.got("notices/u_0000000a.json")), 1, "a second run says nothing more")

    def test_an_install_that_never_connected_one_is_left_as_it_was(self):
        self.put("claude-prefs.json", {"projects": {"alpha": {"kube": "ask"}}})
        before = (self.state / "claude-prefs.json").read_text()
        m0049.run({"state": str(self.state)})
        self.assertEqual((self.state / "claude-prefs.json").read_text(), before)
        self.assertFalse((self.state / "notices").exists())
        m0049.run({"state": str(self.state / "nowhere")})


if __name__ == "__main__":
    unittest.main()
