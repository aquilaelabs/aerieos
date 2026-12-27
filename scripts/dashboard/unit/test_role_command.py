"""aerie build and aerie test run the space's command as it is written.

The words typed after the verb are put after the command, and the command
was always given a place for them: a setting that ends in a subshell or a
compound command was then a line sh cannot read, and the build ended in the
shell's own "Syntax error: word unexpected" with no word of the setting.
With no words the command runs as written; one that cannot take the words
typed, or cannot be read at all, is said by its space and its setting
before anything runs."""
import os
import re
import subprocess
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))


def lifted():
    """role_argv alone, as scripts/aerie has it."""
    with open(os.path.join(ROOT, "scripts", "aerie"), encoding="utf-8") as f:
        text = f.read()
    m = re.search(r"^role_argv\(\) \{\n.*?^\}\n", text, re.S | re.M)
    assert m, "scripts/aerie holds role_argv"
    return m.group(0)


class Role(unittest.TestCase):
    def run_it(self, cmd, *words, run=False):
        script = ('die() { echo "DIE: $*" >&2; exit 1; }\n' + lifted()
                  + 'role_argv test shop "$CMD" "$@"\n'
                  + ('"${ROLE_ARGV[@]}"\n' if run else 'printf "%s\\n" "${ROLE_ARGV[@]}"\n'))
        return subprocess.run(["bash", "-c", script, "aerie", *words], capture_output=True, text=True,
                              env={"PATH": os.environ["PATH"], "CMD": cmd}, check=False)

    def test_with_no_words_it_runs_as_written(self):
        r = self.run_it("make test")
        self.assertEqual((r.returncode, r.stdout.split("\n")[:3]), (0, ["sh", "-c", "make test"]))
        # ...whatever its shape: a subshell, a compound command, a loop.
        for cmd, want in (("(cd / && echo in $(pwd))", "in /\n"), ("for a in 1 2; do printf $a; done", "12"),
                          ("{ echo one; echo two; } | tail -1", "two\n")):
            with self.subTest(cmd=cmd):
                r = self.run_it(cmd, run=True)
                self.assertEqual((r.returncode, r.stdout), (0, want), r.stderr)

    def test_words_typed_go_after_the_command(self):
        r = self.run_it("printf '%s,'", "cards", "two words", run=True)
        self.assertEqual((r.returncode, r.stdout), (0, "cards,two words,"), r.stderr)

    def test_a_command_no_word_can_follow_is_said_before_anything_runs(self):
        r = self.run_it("(cd / && touch /nonexistent/never)", "cards", "auth", run=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("DIE: shop's test command cannot take the words after it (cards auth)", r.stderr)
        self.assertIn("aerie settings set test", r.stderr)
        self.assertNotIn("Syntax error", r.stderr)
        self.assertNotIn("nonexistent", r.stderr, "nothing of it ran")

    def test_a_command_sh_cannot_read_is_said_as_the_spaces_setting(self):
        for words in ((), ("cards",)):
            with self.subTest(words=words):
                r = self.run_it("if then fi (", *words, run=True)
                self.assertEqual(r.returncode, 1)
                self.assertIn("DIE: shop's test command is not one sh can read", r.stderr)


if __name__ == "__main__":
    unittest.main()
