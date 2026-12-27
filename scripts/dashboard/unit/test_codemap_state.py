"""aerie map state: a name given a default in a parameter list is that
function's own, never an assignment to the page-level let spelled the same
(a script whose helper took `count = ...` had every other script's `count`
read as written twice)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import codemap  # noqa: E402


class Parameter(unittest.TestCase):
    def says(self, code, want):
        self.assertIs(codemap.is_parameter(code, code.index("count")), want, code)

    def test_a_default_in_a_parameter_list_is_the_functions_own(self):
        for code in ('const group = (title, list, foot = "", count = ` ${x}`, cls = "") => list',
                     "async (a, count = 2) => a",
                     "function f({open = true, count = 1} = {}){",
                     "x = function(count = 0){ y(); }"):
            self.says(code, True)

    def test_an_assignment_is_one_wherever_it_stands(self):
        for code in ("count = 4;", "b.onclick = () => { count = 1; };", "go(() => { count = 1; }, 5)",
                     "if ((count = next()) > 1) return;", "for (count = 0; count < 3; ) y();",
                     "list.forEach(x => (count = x))", "f(a => { let b; count = b; })"):
            self.says(code, False)


if __name__ == "__main__":
    unittest.main()
