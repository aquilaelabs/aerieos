"""A run attached to a kept fixture: run.sh's own block, run against a
scratch harness folder with a stand-in for node.

What is asked is read before anything runs: --loaded was taken for a second
suite's name, so the suite ran unloaded and the run then ended on a cp of
--loaded.mjs. And every engine runs in the one kept world in turn, so a later
engine's failure there is said as what it is."""
import os
import shutil
import stat
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
RUN = os.path.abspath(os.path.join(HERE, "..", "test", "run.sh"))
with open(RUN, encoding="utf-8") as f:
    SRC = f.read()


def block():
    start = SRC.index('KEEPD="${TMPDIR:-/tmp}/bb-suite-')
    end = SRC.index("# ...and never straight off the projects share.")
    return SRC[start:end]


class Attached(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.here = os.path.join(self.tmp, "tree", "scripts", "dashboard", "test")
        self.kept = os.path.join(self.tmp, "kept", "scripts", "dashboard", "test")
        self.state = os.path.join(self.tmp, "state")
        self.bin = os.path.join(self.tmp, "bin")
        for d in (self.here, self.kept, self.state, self.bin):
            os.makedirs(d)
        for name in ("lib", "keyboard", "signin"):
            with open(os.path.join(self.here, name + ".mjs"), "w") as f:
                f.write("// a suite\n")
        # node's stand-in: says which suite and engine it was given, and
        # fails for the engines FAIL_IN names.
        node = os.path.join(self.bin, "node")
        with open(node, "w") as f:
            f.write('#!/bin/bash\necho "NODE $(basename "$1") $DASHBOARD_TEST_ENGINE"\n'
                    'case " ${FAIL_IN:-} " in *" $DASHBOARD_TEST_ENGINE "*) exit 1 ;; esac\n')
        os.chmod(node, os.stat(node).st_mode | stat.S_IXUSR)

    def attached(self, *args, engines="chromium firefox webkit", fail_in=""):
        keepd = os.path.join(self.tmp, f"bb-suite-{os.getuid()}")
        os.makedirs(keepd, mode=0o700, exist_ok=True)
        script = ("set -euo pipefail\n"
                  f"HERE={self.here}\nSCRUB=()\nPW_BROWSERS=\n"
                  'die() { echo "died: $*" >&2; exit 1; }\n'
                  f"test_engines() {{ printf '%s\\n' {engines}; }}\n"
                  "suite_takes() { return 0; }\nsuite_why() { :; }\n"
                  f"cat > {keepd}/keep <<EOT\nKEEP_PID=$$\nKEEP_URL=http://127.0.0.1:1/\nKEEP_HERE={self.kept}\n"
                  f"KEEP_S={self.state}\nKEEP_CHROME=\nKEEP_ORIGIN={os.path.join(self.tmp, 'tree')}\nEOT\n"
                  + block() + "\necho FELL-THROUGH\n")
        env = {"PATH": self.bin + ":" + os.environ.get("PATH", "/usr/bin:/bin"), "TMPDIR": self.tmp,
               "HOME": self.tmp, "FAIL_IN": fail_in}
        return subprocess.run(["bash", "-c", script, "run.sh", *args], capture_output=True, text=True, env=env,
                              timeout=60, check=False)

    def ran(self, r):
        return [ln.split()[1:] for ln in r.stdout.splitlines() if ln.startswith("NODE ")]

    def test_a_suite_runs_against_the_kept_world(self):
        r = self.attached("keyboard", engines="chromium")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.ran(r), [["keyboard.mjs", "chromium"]])
        self.assertNotIn("FELL-THROUGH", r.stdout)

    def test_loaded_is_refused_before_anything_runs(self):
        for args in (("keyboard", "--loaded"), ("--loaded", "keyboard")):
            r = self.attached(*args)
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertEqual(self.ran(r), [], "nothing ran")
            self.assertIn("--loaded runs a suite beside a whole run's load", r.stderr)
            self.assertIn("aerie tests keep stop", r.stderr)
            self.assertNotIn("cannot stat", r.stderr)

    def test_at_another_option_and_a_name_that_is_no_suite_are_refused_too(self):
        for args, said in ((("keyboard", "--at", "HEAD"), "--at runs a commit from a copy of its own"),
                           (("keyboard", "--verbose"), "--verbose is not an option"),
                           (("keyboard", "nosuch"), "no suite named nosuch"),
                           (("/nowhere/probe.mjs",), "no such probe: /nowhere/probe.mjs")):
            r = self.attached(*args)
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertEqual(self.ran(r), [], args)
            self.assertIn(said, r.stderr)

    def test_a_later_engines_failure_on_the_used_world_is_said_as_no_verdict(self):
        # Every engine runs in the one kept world in turn: the second and
        # third meet what the first used up, where a whole run gives each a
        # fresh one, and their failures read as the suite's.
        r = self.attached("signin", fail_in="firefox webkit")
        self.assertEqual(r.returncode, 1, "a failure is still a failure")
        self.assertEqual(self.ran(r), [["signin.mjs", "chromium"], ["signin.mjs", "firefox"], ["signin.mjs", "webkit"]])
        self.assertIn("[firefox] runs in the world chromium left, not a fresh one", r.stdout)
        self.assertIn("[webkit] runs in the world chromium firefox left, not a fresh one", r.stdout)
        self.assertIn("WARN: signin.mjs failed in firefox webkit on a kept world the engines before had used", r.stderr)
        self.assertIn("aerie dashboard test signin --engine NAME", r.stderr)

    def test_the_first_engines_failure_is_its_own_and_one_engine_says_nothing_more(self):
        r = self.attached("signin", fail_in="chromium")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("WARN:", r.stderr)
        r = self.attached("signin", engines="firefox", fail_in="firefox")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("WARN:", r.stderr)
        self.assertNotIn("not a fresh one", r.stdout)
        r = self.attached("signin")
        self.assertEqual((r.returncode, r.stderr), (0, ""))


if __name__ == "__main__":
    unittest.main()
