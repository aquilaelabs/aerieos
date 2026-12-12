"""The start's git hook (startup.d/30-git-and-auth.sh) on a home that is kept
across starts: safe.directory is one line however many starts there were,
and github.com in known_hosts is the keys GitHub publishes, carried in the
image, written with nothing asked of the network and in place of whatever
a scan once put there; every other host's lines stay."""
import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
HOOK = os.path.join(ROOT, "scripts", "startup.d", "30-git-and-auth.sh")
KEYS = os.path.join(ROOT, "config", "github-known-hosts")


class Hook(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        # The hook as the image runs it, reading this tree for /opt's copy,
        # and with a scan that says it was asked: nothing may ask it.
        self.bin = os.path.join(self.home, "bin")
        os.mkdir(self.bin)
        with open(os.path.join(self.bin, "ssh-keyscan"), "w", encoding="utf-8") as f:
            f.write(f'#!/bin/sh\necho asked >> "{self.home}/scanned"\necho "github.com ssh-ed25519 AAAAwhoeveranswered"\n')
        os.chmod(os.path.join(self.bin, "ssh-keyscan"), 0o755)
        with open(HOOK, encoding="utf-8") as f:
            self.text = f.read().replace("/opt/aerieos", ROOT)

    def start(self):
        env = {"HOME": self.home, "PATH": self.bin + os.pathsep + os.environ.get("PATH", ""),
               "GIT_CONFIG_NOSYSTEM": "1"}
        r = subprocess.run(["bash", "-c", self.text], capture_output=True, text=True, timeout=60, check=False, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def read(self, *rel):
        with open(os.path.join(self.home, *rel), encoding="utf-8") as f:
            return f.read()

    def published(self):
        with open(KEYS, encoding="utf-8") as f:
            return [ln for ln in f.read().splitlines() if ln and not ln.startswith("#")]

    def test_the_published_keys_are_three_of_github_s_own(self):
        keys = self.published()
        self.assertEqual([k.split()[:2] for k in keys],
                         [["github.com", "ssh-ed25519"], ["github.com", "ecdsa-sha2-nistp256"], ["github.com", "ssh-rsa"]])

    def test_safe_directory_is_one_line_however_many_starts(self):
        with open(os.path.join(self.home, ".gitconfig"), "w", encoding="utf-8") as f:
            f.write("[safe]\n" + "\tdirectory = *\n" * 5 + "[user]\n\tname = kept\n")
        for _ in range(3):
            self.start()
        conf = self.read(".gitconfig")
        self.assertEqual(conf.count("directory = *"), 1, conf)
        self.assertIn("name = kept", conf)

    def test_github_is_the_published_keys_and_no_scan_is_made(self):
        self.start()
        self.assertEqual(self.read(".ssh", "known_hosts").splitlines(), self.published())
        self.assertFalse(os.path.exists(os.path.join(self.home, "scanned")), "nothing is asked of the network")
        self.assertEqual(os.stat(os.path.join(self.home, ".ssh", "known_hosts")).st_mode & 0o777, 0o600)
        before = os.stat(os.path.join(self.home, ".ssh", "known_hosts")).st_mtime_ns
        self.assertNotIn("known_hosts", self.start().stdout + self.start().stderr, "a start that changes nothing says nothing")
        self.assertEqual(os.stat(os.path.join(self.home, ".ssh", "known_hosts")).st_mtime_ns, before)

    def test_what_a_scan_once_answered_is_replaced_and_other_hosts_are_kept(self):
        os.mkdir(os.path.join(self.home, ".ssh"))
        others = ["gitlab.com ssh-ed25519 AAAAgitlab", "[gitea.lan]:2222 ssh-rsa AAAAgitea", "mygithub.com ssh-rsa AAAAmine"]
        with open(os.path.join(self.home, ".ssh", "known_hosts"), "w", encoding="utf-8") as f:
            f.write("\n".join([others[0], "github.com ssh-ed25519 AAAAwhoeveranswered",
                               "github.com,140.82.112.3 ssh-rsa AAAAwhoeveranswered", *others[1:]]) + "\n")
        self.start()
        self.assertEqual(self.read(".ssh", "known_hosts").splitlines(), others + self.published())
        self.assertNotIn("whoeveranswered", self.read(".ssh", "known_hosts"))


if __name__ == "__main__":
    unittest.main()
