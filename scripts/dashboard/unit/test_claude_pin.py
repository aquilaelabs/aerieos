"""Claude Code installs the build its recipe pins.

The vendor's install script always fetched and ran the newest build to
install whatever was asked for, so a pin on the script pinned nothing that
ran. The recipe fetches the pinned build itself, one file a platform, held
to the sha256 its release's manifest states, and the only thing run is that
file: made executable, then told to install its own version. Held here
from the recipe as it is shipped, and run with a stand-in for the build."""
import json
import os
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.normpath(os.path.join(HERE, ".."))


def recipe():
    with open(os.path.join(DASH, "agent-recipes.json"), encoding="utf-8") as f:
        return json.load(f)["recipes"]["claude"]


class Pinned(unittest.TestCase):
    def setUp(self):
        self.r = recipe()

    def test_the_build_is_fetched_for_each_platform_and_held_to_its_release_s_manifest(self):
        rows = self.r["fetch"]
        self.assertEqual(sorted(f["platform"] for f in rows), ["linux/amd64", "linux/arm64"])
        self.assertEqual({f["to"] for f in rows}, {"dl/claude"})
        self.assertEqual(len({f["version"] for f in rows}), 1, "one version, both platforms")
        for f in rows:
            self.assertRegex(f["version"], r"^\d+\.\d+\.\d+$")
            self.assertRegex(f["sha256"], r"^[0-9a-f]{64}$")
            arch = {"linux/amd64": "linux-x64", "linux/arm64": "linux-arm64"}[f["platform"]]
            self.assertEqual(f["url"], f"https://downloads.claude.ai/claude-code-releases/{{version}}/{arch}/claude")
            self.assertEqual(f["track"]["resolver"], "match")
            self.assertTrue(f["track"]["url"].endswith("/claude-code-releases/stable"), "the vendor's stable, not its newest")
            self.assertEqual(f["found"], {"from": "json", "url": "https://downloads.claude.ai/claude-code-releases/{version}/manifest.json",
                                          "path": f"platforms.{arch}.checksum"})
        self.assertNotEqual(rows[0]["sha256"], rows[1]["sha256"])

    def test_nothing_runs_but_the_pinned_file(self):
        steps = self.r["steps"]
        self.assertEqual(steps, [["chmod", "755", "{dir}/dl/claude"], ["{dir}/dl/claude", "install", "{version}"]])
        self.assertNotIn("install.sh", json.dumps(self.r), "the vendor's script bootstraps with the newest build whatever it is asked")
        self.assertIsNone(self.r["pin"], "the version is the fetched file's own, not a word handed to a script")
        self.assertIn("downloads.claude.ai", self.r["online"])

    def test_the_steps_run_the_file_and_tell_it_its_own_version(self):
        d = tempfile.mkdtemp(prefix="claude-pin-")
        self.addCleanup(subprocess.run, ["rm", "-rf", d], check=False)
        os.makedirs(os.path.join(d, "dl"))
        with open(os.path.join(d, "dl", "claude"), "w") as f:
            f.write(f'#!/bin/sh\necho "$*" > "{d}/asked"\n')
        os.chmod(os.path.join(d, "dl", "claude"), 0o644)
        version = self.r["fetch"][0]["version"]
        for step in self.r["steps"]:
            argv = [a.replace("{dir}", d).replace("{version}", version) for a in step]
            self.assertEqual(subprocess.run(argv, check=False, timeout=30).returncode, 0, step)
        with open(os.path.join(d, "asked")) as f:
            self.assertEqual(f.read().strip(), f"install {version}")


if __name__ == "__main__":
    unittest.main()
