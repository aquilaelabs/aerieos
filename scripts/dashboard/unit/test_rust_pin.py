"""Rust installs one pinned toolchain.

The row carries the toolchain's channel list as a declared download, pinned
by version and sha256 and moved by tools/pins.py like any other. Its install
reads the version out of that list, tells rustup that version and no
channel, and fails unless the compiler rustup left says the same version.
Run here with a stand-in for rustup-init, from the row as it is shipped."""
import json
import os
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))


def row():
    with open(os.path.join(ROOT, "config", "toolchains.json"), encoding="utf-8") as f:
        rows = json.load(f)["toolchains"]
    return next(r for r in (rows if isinstance(rows, list) else rows.values()) if r["name"] == "rust")


class Pinned(unittest.TestCase):
    def setUp(self):
        self.src = row()["source"]
        self.list = next(f for f in self.src["fetch"] if f["to"] == "dl/channel-rust.toml")

    def install(self, listed, left):
        """(exit code, what was said, whether dl/ is still there) of the row's
        run in a scratch directory: `listed` the version its pinned list
        names, `left` the version the stand-in rustup's compiler reports."""
        d = tempfile.mkdtemp(prefix="rust-pin-")
        self.addCleanup(subprocess.run, ["rm", "-rf", d], check=False)
        os.makedirs(os.path.join(d, "dl"))
        with open(os.path.join(d, "dl", "channel-rust.toml"), "w") as f:
            f.write('manifest-version = "2"\n[pkg.cargo]\nversion = "0.1.0 (x 2026-01-01)"\n'
                    + (f'\n[pkg.rust]\nversion = "{listed} (ed61e7d7e 2026-11-07)"\n' if listed else ""))
        fake = os.path.join(d, "rustup-init")
        with open(fake, "w") as f:
            f.write(f'#!/bin/sh\necho "asked: $*"\nmkdir -p "{d}/cargo/bin"\n'
                    f'printf \'#!/bin/sh\\necho "rustc {left} (abc 2026-11-07)"\\n\' > "{d}/cargo/bin/rustc"\nchmod +x "{d}/cargo/bin/rustc"\n')
        os.chmod(fake, 0o755)
        argv = [a.replace("{script}", fake).replace("{dir}", d) for a in self.src["run"]]
        p = subprocess.run(argv, capture_output=True, text=True, check=False, timeout=60)
        return p.returncode, p.stdout + p.stderr, os.path.isdir(os.path.join(d, "dl"))

    def test_the_channel_list_is_a_pinned_download_the_pin_tool_can_move(self):
        self.assertRegex(self.list["version"], r"^\d+\.\d+\.\d+$")
        self.assertRegex(self.list["sha256"], r"^[0-9a-f]{64}$")
        self.assertIn("{version}", self.list["url"])
        self.assertEqual(self.list["track"]["resolver"], "match")
        self.assertEqual(self.list["found"], {"from": "file", "url": "{url}.sha256"})
        self.assertNotIn("stable", " ".join(self.src["run"]), "no channel is asked for: a channel moves")

    def test_rustup_is_told_the_version_the_pinned_list_names(self):
        code, said, left = self.install("1.100.1", "1.100.1")
        self.assertEqual(code, 0, said)
        self.assertIn("--default-toolchain 1.100.1", said)
        self.assertIn("--profile minimal", said)
        self.assertFalse(left, "the list is not kept in the toolchain's folder")

    def test_another_version_left_behind_fails_the_install(self):
        code, said, _ = self.install("1.100.1", "1.99.0")
        self.assertEqual(code, 1)
        self.assertIn("rustup did not leave Rust 1.100.1", said)

    def test_a_list_that_names_no_version_installs_nothing(self):
        code, said, _ = self.install("", "1.100.1")
        self.assertEqual(code, 1)
        self.assertIn("names no Rust version", said)
        self.assertNotIn("asked:", said, "rustup was never run")


if __name__ == "__main__":
    unittest.main()
