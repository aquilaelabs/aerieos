"""aerie emu list and the default AVD read the AVDs' own files, not
avdmanager, which scanned the whole shared SDK first and took 105 s: names,
the target and the image, and the newest SLUG-N as the default."""
import os
import sys
import subprocess
import tempfile
import time
import unittest
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import product  # noqa: E402  (the product's names)
OLD = product.EARLIER_SLUGS[0]  # the name a machine set up before has its files under

BB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "aerie")


class EmuList(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.avd = os.path.join(self.home, ".android", "avd")
        for api in ("35", "36"):
            d = os.path.join(self.avd, f"{OLD}-{api}.avd")
            os.makedirs(d)
            with open(os.path.join(self.avd, f"{OLD}-{api}.ini"), "w") as f:
                f.write(f"path={d}\ntarget=android-{api}\n")
            with open(os.path.join(d, "config.ini"), "w") as f:
                f.write("tag.id = google_apis\nabi.type = x86_64\n")

    def test_it_lists_them_from_their_files_and_quickly(self):
        env = dict(os.environ, HOME=self.home, ANDROID_AVD_HOME=self.avd, ANDROID_HOME=self.home,
                   PATH="/usr/bin:/bin")
        env.pop("ANDROID_AVD_NAME", None)
        t = time.time()
        p = subprocess.run(["bash", BB, "emu", "list"], env=env, capture_output=True, text=True,
                           timeout=60, check=False)
        self.assertLess(time.time() - t, 20)
        self.assertIn(f"Name: {OLD}-35\n  Based on: android-35 google_apis x86_64", p.stdout)
        self.assertIn(f"Name: {OLD}-36", p.stdout)
        self.assertIn(f"default for `aerie emu start`: {OLD}-36", p.stdout)


if __name__ == "__main__":
    unittest.main()
