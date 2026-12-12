"""A dashboard module that needs the library puts it after what is on the
path, never first.

scripts/dashboard and scripts/lib share a module's name (diag.py: the
dashboard's diagnostics, and the command behind aerie diag, which prints an
error and ends the process it runs in). agents.py put the library first, so
a process that imported agents before diag was given the command: a unit
run died saying "not signed in" with no report."""
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

DASH = Path(os.path.abspath(__file__)).parents[1]
LIB = DASH.parent / "lib"
# Modules that put the library on the path: imported first, then diag.
FIRST = ("agents", "rules", "records", "chartdraft", "clusters", "nasapps", "enrollscript", "workspace")


class LibraryAfterDashboard(unittest.TestCase):
    def test_no_dashboard_module_puts_the_library_first(self):
        first = []
        for f in sorted(DASH.glob("*.py")):
            text = f.read_text(encoding="utf-8")
            first += [f"{f.name}:{text.count(chr(10), 0, m.start()) + 1}"
                      for m in re.finditer(r"sys\.path\.insert\(0,[^\n]*\b_?lib\b[^\n]*\)", text)]
        self.assertEqual(first, [])

    def test_diag_is_the_dashboards_own_after_any_of_them(self):
        for name in FIRST:
            code = (f"import sys; sys.path.insert(0, {str(DASH)!r}); import {name}, diag; "
                    "print(diag.__file__)")
            p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, check=False,
                               cwd="/")
            self.assertEqual(p.returncode, 0, f"{name}: {p.stderr[-300:]}")
            self.assertEqual(os.path.realpath(p.stdout.strip()), str(DASH / "diag.py"), name)

    def test_the_names_the_two_folders_share_are_the_known_ones(self):
        """A second shared name is a second way to import the wrong module:
        it is given another name, or added here with the reason."""
        shared = {f.name for f in DASH.glob("*.py")} & {f.name for f in LIB.glob("*.py")}
        self.assertEqual(shared, {"diag.py"})


if __name__ == "__main__":
    unittest.main()
