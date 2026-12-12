"""The unit tier reads the library of the tree it tests: a runner from
somewhere else (an installed aerie's) beside an older copy of a module never
has that copy imported in the tree's place."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

RUNNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib", "unitpar.py")


class Library(unittest.TestCase):
    def test_the_trees_module_is_the_one_tested_whoever_runs_the_tier(self):
        with tempfile.TemporaryDirectory() as d:
            def put(path, text):
                f = os.path.join(d, path)
                os.makedirs(os.path.dirname(f), exist_ok=True)
                with open(f, "w", encoding="utf-8") as out:
                    out.write(text)
            put("installed/shared_word.py", "WORD = 'installed'\n")
            put("tree/scripts/lib/shared_word.py", "WORD = 'tree'\n")
            put("tree/scripts/dashboard/unit/test_word.py",
                "import unittest\nimport shared_word\n\n\nclass W(unittest.TestCase):\n"
                "    def test_word(self):\n        self.assertEqual(shared_word.WORD, 'tree')\n")
            shutil.copy(RUNNER, os.path.join(d, "installed", "unitpar.py"))
            r = subprocess.run([sys.executable, os.path.join(d, "installed", "unitpar.py"), "--bucket",
                                os.path.join(d, "tree", "scripts", "dashboard", "unit"), "test_word"],
                               capture_output=True, text=True, timeout=60)
            rep = json.loads(r.stdout.strip().splitlines()[-1])
            self.assertEqual((rep["ran"], rep["failures"], rep["errors"]), (1, 0, 0), r.stdout)


if __name__ == "__main__":
    unittest.main()
