"""What a build fetches is fetched again when the network blinks, and a
source that never answers is said where it failed: a release's build is
over an hour of jobs, and one download that timed out for seconds ended it
at its last, or ended it somewhere else under another error."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


class Apt(unittest.TestCase):
    def test_the_image_s_apt_tries_again_and_an_update_that_fetched_no_index_fails_as_that(self):
        # apt-get update exits 0 when every index failed to download, so
        # the build died in the install after it, as fifty packages it
        # could not locate, with the archive's silence 150 lines above.
        src = read("Dockerfile")
        live = "\n".join(ln for ln in src.splitlines() if not ln.lstrip().startswith("#"))
        updates = re.findall(r"^\s*(apt-get\b[^;\n]*\bupdate)\b", live, re.M)
        self.assertEqual(len(updates), 3, updates)
        for u in updates:
            self.assertIn("-o APT::Update::Error-Mode=any", u)
        # Every download of every apt in the build, Playwright's own
        # apt-get install among them, by a file apt reads: written before
        # the first update.
        conf = "printf 'Acquire::Retries \"5\";\\n' > /etc/apt/apt.conf.d/80-aerieos-retries"
        self.assertIn(conf, live)
        self.assertLess(live.index(conf), live.index("apt-get"))
        self.assertLess(live.index(conf), live.index("playwright install-deps"))


class OsImage(unittest.TestCase):
    def again(self):
        src = read("image", "build.sh")
        m = re.search(r"^again\(\) \{\n.*?^\}\n", src, re.M | re.S)
        self.assertTrue(m, "build.sh has its again")
        return m.group(0)

    def test_build_sh_tries_its_own_downloads_again(self):
        src = read("image", "build.sh")
        self.assertRegex(src, r"\nagain curl -fsSL [^\n]*gh\.tar\.gz")
        self.assertIn("if again trusted_root; then", src)
        self.assertNotRegex(src, r"\ncurl -fsSL", "no download of its own is tried once")
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        script = self.again() + f"""
flaky() {{ echo x >> "{d}/tries"; [ "$(wc -l < "{d}/tries")" -ge "$1" ]; }}
again flaky "$1"
"""
        for passes_at, rc, tries in ((1, 0, 1), (4, 0, 4), (9, 1, 5)):
            if os.path.exists(os.path.join(d, "tries")):
                os.unlink(os.path.join(d, "tries"))
            p = subprocess.run(["bash", "-c", script, "again", str(passes_at)], env=dict(os.environ, BUILD_FETCH_WAIT="0"),
                               capture_output=True, text=True, timeout=60, check=False)
            self.assertEqual(p.returncode, rc, p.stderr)
            with open(os.path.join(d, "tries"), encoding="utf-8") as f:
                self.assertEqual(len(f.read().splitlines()), tries)

    def test_the_workflow_builds_again_for_any_download_that_failed_and_for_nothing_else(self):
        # Only a 502, 503 or 504 from the snapshot was tried again: a
        # timeout there, or a vendor's archive, ended a job of hours.
        wf = read(".github", "workflows", "os-image.yml")
        m = re.search(r"grep -qE '([^']+)' build\.log \|\| break", wf)
        self.assertTrue(m, "the build's loop reads its log for a failed download")
        pat = m.group(1)

        def again(line):
            return subprocess.run(["grep", "-qE", pat], input=line + "\n", text=True, check=False).returncode == 0
        for line in ("E: Failed to fetch https://snapshot.debian.org/archive/debian/20261101T000000Z/pool/main/a/apt/apt_3.0_amd64.deb  503  Service Unavailable",
                     "E: Failed to fetch https://snapshot.debian.org/archive/debian/20261101T000000Z/dists/trixie/InRelease  Connection timed out",
                     "E: Failed to fetch https://nvidia.github.io/libnvidia-container/stable/deb/amd64/Packages  Could not connect to nvidia.github.io:443",
                     "  Temporary failure resolving 'deb.debian.org'",
                     "build.sh: gh 2.102.0's archive could not be downloaded",
                     "build.sh: gh attestation trusted-root gave nothing: an update from a folder would have nothing to verify against"):
            self.assertTrue(again(line), line)
        for line in ("E: Unable to locate package no-such-package",
                     "build.sh: gh 2.102.0's archive does not match its pinned sha256",
                     "build.sh: no AerieOS tree at /out/mkosi/tree",
                     "dpkg: error processing package aerieos (--configure)"):
            self.assertFalse(again(line), line)
        # ...and what build.sh says of each of its own downloads is what the loop reads.
        src = read("image", "build.sh")
        self.assertIn("archive could not be downloaded\"", src)
        self.assertIn("die \"gh attestation trusted-root gave nothing", src)


class Signing(unittest.TestCase):
    def test_the_image_s_signature_is_made_and_verified_again_after_a_wait_as_it_is_rehearsed(self):
        # The transparency log answers 404 for a while after an entry is
        # made: the attestations waited for it and this did not.
        tag = read(".github", "workflows", "build-image.yml")
        rehearsal = read(".github", "workflows", "release-rehearsal.yml")
        self.assertIn('again 3 60 cosign sign --yes "$img@$DIGEST"', tag)
        self.assertIn('again 5 30 cosign verify "$img@$DIGEST"', tag)
        self.assertIn("again 3 60 cosign sign-blob --yes --bundle rehearsal.bundle rehearsal.txt", rehearsal)
        self.assertIn("again 5 30 cosign verify-blob --bundle rehearsal.bundle", rehearsal)
        fn = re.compile(r"^( +)again\(\) \{.*?\n\1\}\n", re.M | re.S)
        a, b = fn.search(tag), fn.search(rehearsal)
        self.assertTrue(a and b)
        self.assertEqual(a.group(0), b.group(0), "the rehearsal tries again by the tag's own lines")
        script = "set -euo pipefail\n" + a.group(0) + 'asked=0; flaky() { asked=$((asked + 1)); [ "$asked" -ge "$1" ]; }\nagain 3 0 flaky "$1" > /dev/null\n'
        for passes_at, rc in ((1, 0), (3, 0), (4, 1)):
            p = subprocess.run(["bash", "-c", script, "again", str(passes_at)], capture_output=True, text=True, timeout=60, check=False)
            self.assertEqual(p.returncode, rc, p.stderr)

    def test_the_exe_s_signature_asks_more_than_one_timestamp_server(self):
        wf = read(".github", "workflows", "companion-app.yml")
        m = re.search(r"for ts in ([^;\n]+); do\n\s+if \"\$signtool\" sign [^\n]*\\\n\s+//tr \"\$ts\" //td sha256 \"\$EXE\" \"\$USBEXE\"; then", wf)
        self.assertTrue(m, "signtool is given each server in turn")
        servers = m.group(1).split()
        self.assertGreaterEqual(len(servers), 3)
        self.assertEqual(len({s.split("/")[2] for s in servers}), len(servers), "each another host")
        self.assertNotRegex(wf, r"//tr http", "no one server is written into the signing itself")
        # A signing no server answered is a failure, the certificate removed first.
        tail = wf[m.end():]
        self.assertLess(tail.index('rm -f "$RUNNER_TEMP/cert.pfx"'), tail.index('[ -n "$signed" ] || {'))


if __name__ == "__main__":
    unittest.main()
