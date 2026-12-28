"""aerie rules add and edit read their words one way: an unknown flag, or a
known one with no value after it, is refused rather than kept as the rule's
words ('aerie rules add foo text --file x' stored "text --file x", and
'aerie rules edit foo --doc' reworded the rule to "--doc"); after -- every
word is the rule's."""
import ast
import contextlib
import io
import os
import sys
import unittest

SRC = os.path.join(os.path.dirname(__file__), "..", "..", "lib", "rules-verbs.py")
sys.path.append(os.path.dirname(SRC))
from say import SAY  # noqa: E402


def lift():
    with open(SRC) as f:
        tree = ast.parse(f.read())
    body = [n for n in tree.body
            if (isinstance(n, ast.FunctionDef) and n.name == "rule_words")
            or (isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "RULE_FLAGS" for t in n.targets))]
    ns = {"sys": sys, "SAY": SAY}
    exec(compile(ast.Module(body=body, type_ignores=[]), SRC, "exec"), ns)  # noqa: S102 (our own source)  # nosemgrep: python.lang.security.audit.exec-detected.exec-detected
    return ns["rule_words"]


class Words(unittest.TestCase):
    def setUp(self):
        self.rw = lift()

    def run_it(self, words):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            try:
                return self.rw(words, "usage"), None
            except SystemExit as e:
                return None, str(e.code)

    def test_an_unknown_flag_is_refused(self):
        got, why = self.run_it(["text", "--file", "x"])
        self.assertIsNone(got)
        self.assertIn("does not take --file", why)

    def test_a_flag_with_no_value_is_refused(self):
        got, why = self.run_it(["--doc"])
        self.assertIsNone(got)
        self.assertIn("--doc needs its value", why)

    def test_known_flags_and_words(self):
        self.assertEqual(self.run_it(["run", "them", "--files", "test/", "--why", "speed"])[0],
                         ("run them", {"files": "test/", "why": "speed"}))

    def test_a_list_not_quoted_is_refused_and_not_put_in_the_rule(self):
        got, why = self.run_it(["the", "rule", "--files", "a", "b", "--words", "w"])
        self.assertIsNone(got)
        self.assertIn('--files takes one value, and b came after it: quote a list, --files "a b"', why)
        self.assertEqual(self.run_it(["the", "rule", "--files", "a b", "--words", "w"])[0], ("the rule", {"files": "a b", "words": "w"}))
        self.assertEqual(self.run_it(["--files", "a", "the", "rule"])[0], ("the rule", {"files": "a"}), "the rule after its flags")

    def test_after_two_dashes_every_word_is_the_rules(self):
        self.assertEqual(self.run_it(["--", "--weird", "rule"])[0], ("--weird rule", {}))


if __name__ == "__main__":
    unittest.main()
