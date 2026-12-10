"""What a build fetches is fetched again when the network blinks, and a
source that never answers is said where it failed: a release's build is
over an hour of jobs, and one download that timed out for seconds ended it
at its last, or ended it somewhere else under another error."""
import os
import re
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


if __name__ == "__main__":
    unittest.main()
