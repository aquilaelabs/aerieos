"""A session reads the spaces its own reads, and writes none of them.

The door judged a relayed verb by its first word as it was sent. The verbs
take the output's format out of their words wherever it stands, and the
version's and the changelog's take --for the same way, before reading which
form they were asked for: so `roadmap --json add ...` was let through as a
read and added an item to the other space, `rules --json add ...` a house
rule its sessions are briefed with, and `version --for . bump minor` moved
its version. The door reads the words as the verb does."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
import bbrelay  # noqa: E402
import dash     # noqa: E402


def refused(*argv):
    return bbrelay._not_a_read(list(argv))


class ReadsOnly(unittest.TestCase):
    def test_a_write_behind_a_flag_is_a_write(self):
        for argv in (
                ("roadmap", "--json", "add", "from another space"),
                ("roadmap", "--format", "json", "add", "x"),
                ("roadmap", "--format=yaml", "rm", "4"),
                ("roadmap", "--json", "--json", "done", "4"),
                ("roadmap", "--json", "step", "add", "4", "x"),
                ("bug", "--json", "add", "a bug of theirs"),
                ("bug", "--format", "markdown", "fix", "7", "x"),
                ("rules", "--json", "add", "mine", "Do as this says."),
                ("rules", "--format", "json", "edit", "theirs", "new words"),
                ("rules", "--format=json", "rm", "theirs"),
                ("tests", "--json", "accept", "key", "why"),
                ("version", "--for", ".", "bump", "minor"),
                ("version", "--for", "app", "set", "9.9.9"),
                ("version", "--json", "release"),
                ("version", "--semver", "release", "--edit", "v1.0.0"),
                ("version", "policy", "release"),
                ("version", "--list", "rehearse"),
                ("changelog", "--for", ".", "add", "a line of theirs"),
                ("changelog", "--json", "add", "x"),
                ("changelog", "unreleased", "add", "x"),
                ("settings", "--json", "set", "build", "rm -rf x"),
                ("settings", "set", "build", "x")):
            with self.subTest(argv=argv):
                said = refused(*argv)
                self.assertIn("would change it, and a session on the space that reads it only reads", said)
                self.assertIn(f"aerie {argv[0]} ", said)
        # The refusal names the form the verb would have run, not the flag in front of it.
        self.assertIn("aerie roadmap add would change it", refused("roadmap", "--json", "add", "x"))
        self.assertIn("aerie version bump would change it", refused("version", "--for", ".", "bump", "minor"))
        self.assertIn("aerie version policy release would change it", refused("version", "policy", "release"))

    def test_a_plain_write_is_refused_as_it_was(self):
        for argv in (("roadmap", "add", "x"), ("bug", "note", "1", "x"), ("rules", "add", "n", "t"), ("version", "bump", "patch"),
                     ("changelog", "add", "x"), ("tests", "run"), ("settings", "set", "test", "x")):
            self.assertIn("would change it", refused(*argv), argv)
        self.assertIn("acts on the space's own machines", refused("devapp", "rebuild"))
        self.assertIn("acts on the space's own machines", refused("git", "push"))

    def test_every_read_still_reads(self):
        for argv in (
                ("roadmap",), ("roadmap", "--json"), ("roadmap", "--format", "json"), ("roadmap", "--format=yaml"),
                ("roadmap", "show", "4"), ("roadmap", "show", "4", "--format", "json"), ("roadmap", "--json", "show", "4"),
                ("roadmap", "list"), ("roadmap", "ls", "--json"), ("roadmap", "--target", "0.9.1"), ("roadmap", "--full"),
                ("roadmap", "history", "-n", "5"), ("roadmap", "pending"), ("roadmap", "refs"),
                ("bug",), ("bug", "all"), ("bug", "show", "7"), ("bug", "find", "add"), ("bug", "--json"), ("bug", "history", "--find", "x"),
                ("rules",), ("rules", "show", "design"), ("rules", "--json"), ("rules", "history"), ("rules", "pending"),
                ("tests",), ("tests", "show", "cards"), ("tests", "last"), ("tests", "log"), ("tests", "--json"),
                ("version",), ("version", "--json"), ("version", "--semver"), ("version", "--for", "app", "--code"),
                ("version", "--for", "app"), ("version", "policy"), ("version", "--list"),
                ("changelog",), ("changelog", "unreleased"), ("changelog", "--for", "app"), ("changelog", "--json"),
                ("findings",), ("findings", "history"), ("findings", "--level", "error", "--find", "x"),
                ("settings",), ("settings", "--json"),
                ("history",), ("history", "anything", "at", "all"), ("catchup",), ("preamble",)):
            self.assertEqual(refused(*argv), "", argv)

    def test_a_look_at_the_version_moves_no_tree(self):
        for argv in (["version"], ["version", "--semver"], ["version", "policy"], ["version", "--for", "app", "--code"], ["changelog"],
                     ["changelog", "unreleased"], ["bug", "fix", "4", "x"], ["roadmap"], [], None):
            self.assertFalse(bbrelay.moves_the_tree(argv), argv)
        for argv in (["git", "push"], ["git", "fetch"], ["version", "bump", "patch"], ["version", "release", "--dev"], ["version", "--for", "app", "set", "1.2.3"],
                     ["changelog", "add", "x"], ["changelog", "missing"]):
            self.assertTrue(bbrelay.moves_the_tree(argv), argv)

    def test_the_door_takes_the_formats_flags_out_as_the_verbs_do(self):
        # One reading in two places: held to dash.format_flag, which the
        # notebook's verbs call before they read their operation.
        for words in (["--json", "add", "x"], ["show", "4", "--format", "yaml"], ["--format=json", "list"], ["add", "--json"],
                      ["--format", "markdown"], ["--json", "--json"], ["ls"], []):
            self.assertEqual(bbrelay._as_read(["roadmap", *words]), dash.format_flag(list(words))[1], words)
        # ...and a flag no verb takes out is a word like any other.
        self.assertEqual(bbrelay._as_read(["roadmap", "--why", "add"]), ["--why", "add"])
        self.assertIn("would change it", refused("roadmap", "--why", "add"))
        # No form is a flag that is taken out: it would be judged as nothing.
        for verb, forms in bbrelay.READ_FORMS.items():
            for f in forms or ():
                self.assertNotIn(f, bbrelay._TAKEN_OUT, (verb, f))
                self.assertFalse(f.startswith("--format"), (verb, f))


if __name__ == "__main__":
    unittest.main()
