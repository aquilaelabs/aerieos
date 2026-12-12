"""agents.py reads this tree's lib/agentids.py, whatever copy of that name
stands earlier on the path: another's says where its own rows are."""
import os
import subprocess
import sys
import tempfile
import unittest

DASH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


class OwnIds(unittest.TestCase):
    def test_a_copy_earlier_on_the_path_is_not_the_one_read(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "agentids.py"), "w", encoding="utf-8") as f:
                f.write("def rows_file():\n    return '/elsewhere'\n")
            code = ("import sys, os; sys.path.insert(0, %r); sys.path.insert(0, %r); import agents; "
                    "print(os.path.realpath(agents.agentids.__file__)); print(sys.modules['agentids'] is agents.agentids)" % (DASH, d))
            out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, check=False)
        lines = out.stdout.split()
        self.assertEqual(lines, [os.path.realpath(os.path.join(DASH, "..", "lib", "agentids.py")), "True"], out.stderr[-400:])


if __name__ == "__main__":
    unittest.main()
