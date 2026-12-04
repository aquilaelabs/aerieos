"""scripts/aerie names its verbs in four places: the dispatcher's case, the
list of those the controller answers (lib/relay-verbs, read by the server
too), the subcommands of a relayed verb that run where they are typed, and
the verbs `aerie -p` refuses because they answer for this machine. A verb
added to one and not the others was refused on arrival, never sent, or
answered for the wrong space; this holds the four to each other."""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.normpath(os.path.join(HERE, "..", ".."))


def text():
    with open(os.path.join(SCRIPTS, "aerie"), encoding="utf-8") as f:
        return f.read()


def dispatched(src):
    """The verbs of the last `case "${1:-help}" in`, the dispatcher."""
    body = src[src.rindex('case "${1:-help}" in'):]
    body = body[:body.index("\nesac")]
    return {v for line in re.findall(r"^    ([a-z][a-z0-9|-]*)\)", body, re.M) for v in line.split("|")}


def relayed():
    with open(os.path.join(SCRIPTS, "lib", "relay-verbs"), encoding="utf-8") as f:
        return set(f.read().split())


def kept_here(src):
    """The `VERB SUB` pairs of a relayed verb that run on the node."""
    m = re.search(r'^        ((?:"[a-z-]+ [a-z-]+"\|?)+)\) ', src, re.M)
    return [tuple(p.split()) for p in re.findall(r'"([a-z-]+ [a-z-]+)"', m.group(1))]


def refused_for_another_space(src):
    m = re.search(r'^        ([a-z|-]+)\)\n\s+die "aerie -p: aerie \$\{1\} answers for this machine', src, re.M)
    return set(m.group(1).split("|"))


def named(text_):
    """The verbs a text names as a command to run: `aerie VERB ...` in
    backticks, which is how the briefing, a rule and a doc write one."""
    return {m.group(1) for m in re.finditer(r"`aerie ([a-z][a-z0-9-]*)\b", text_)}


class WhatSessionsAreToldToRun(unittest.TestCase):
    """A session is told which verbs to run by the briefing, the shipped
    rules and its agent's allow rules, and a person by the docs. A verb
    renamed or removed and still named there is an instruction nobody can
    follow: each one named is a verb the dispatcher has."""

    def setUp(self):
        self.verbs = dispatched(text()) | {"help"}
        self.root = os.path.normpath(os.path.join(SCRIPTS, ".."))

    def read(self, *rel):
        with open(os.path.join(self.root, *rel), encoding="utf-8") as f:
            return f.read()

    def test_the_reader_finds_a_verb_and_not_a_flag_or_a_bare_name(self):
        self.assertEqual(named("run `aerie build`, then `aerie roadmap pending`; `aerie -p NAME` and `aerie` alone name none"),
                         {"build", "roadmap"})

    def test_every_verb_the_briefing_names_exists(self):
        said = named(self.read("config", "templates", "briefing.md"))
        self.assertGreater(len(said), 30)
        self.assertEqual(sorted(said - self.verbs), [])

    def test_every_verb_a_shipped_rule_names_exists(self):
        said = named(self.read("scripts", "dashboard", "rules.py"))
        self.assertGreater(len(said), 5)
        self.assertEqual(sorted(said - self.verbs), [])

    def test_every_verb_an_agents_allow_rules_name_exists(self):
        import sys
        sys.path.insert(0, os.path.join(SCRIPTS, "dashboard"))
        import agents
        allowed = set(agents.OWN_VERBS) | {words[0] for words in agents.READ_VERBS}
        self.assertGreater(len(allowed), 15)
        self.assertEqual(sorted(allowed - self.verbs), [])

    def test_every_verb_the_docs_and_the_trees_own_instructions_name_exists(self):
        docs = os.path.join(self.root, "docs")
        missing = {}
        for rel in ["CLAUDE.md", "README.md", "CONTRIBUTING.md"] + [os.path.join("docs", f) for f in sorted(os.listdir(docs)) if f.endswith(".md")]:
            if not os.path.isfile(os.path.join(self.root, rel)):
                continue
            gone = named(self.read(rel)) - self.verbs
            if gone:
                missing[rel] = sorted(gone)
        self.assertEqual(missing, {})


def audiences():
    """lib/verb-audience as [(name, audience)], a name one word or two."""
    out = []
    with open(os.path.join(SCRIPTS, "lib", "verb-audience"), encoding="utf-8") as f:
        for line in f:
            words = line.split()
            if words and not words[0].startswith("#"):
                out.append((" ".join(words[:-1]), words[-1]))
    return out


class WhoEachVerbIsFor(unittest.TestCase):
    """The help's last block says who each verb is for, which is what a
    release may change of it. It is read from one file, and every verb the
    dispatcher has is in that file once."""

    def test_every_verb_is_said_once_and_nothing_else_is(self):
        rows = audiences()
        names = [n for n, _a in rows]
        self.assertEqual(len(names), len(set(names)), "a name twice")
        verbs = dispatched(text())
        self.assertEqual(sorted(verbs - {n for n in names if " " not in n}), [], "a verb the file does not say")
        self.assertEqual(sorted({n.split()[0] for n in names} - verbs), [], "a name that is no verb")
        self.assertEqual({a for _n, a in rows} - {"public", "session", "internal"}, set())
        for name, aud in rows:
            if " " in name:
                self.assertNotEqual(aud, dict(rows)[name.split()[0]], f"{name} says what its verb already does")

    def test_the_help_ends_with_it_and_one_verbs_help_does_not(self):
        import subprocess
        out = subprocess.run(["bash", os.path.join(SCRIPTS, "aerie"), "help"], capture_output=True, text=True, check=True).stdout
        tail = out[out.index("Who each verb is for"):]
        said = {}
        kind = ""
        for line in tail.rstrip("\n").split("\n\n")[-1].splitlines():
            head, rest = line[:12].strip(), line[12:].strip()
            kind = head or kind
            for name in filter(None, (w.strip() for w in rest.split(","))):
                said[name] = kind
        self.assertEqual(said, dict(audiences()))
        one = subprocess.run(["bash", os.path.join(SCRIPTS, "aerie"), "help", "verb", "toolchains"], capture_output=True, text=True, check=True).stdout
        self.assertNotIn("Who each verb", one)
        self.assertIn("aerie toolchains", one)


class Verbs(unittest.TestCase):
    def setUp(self):
        self.src = text()
        self.verbs = dispatched(self.src)

    def test_the_dispatcher_is_read(self):
        for v in ("status", "roadmap", "tests", "toolchains", "map"):
            self.assertIn(v, self.verbs)

    def test_every_relayed_verb_is_a_verb(self):
        self.assertEqual(relayed() - self.verbs, set())

    def test_a_subcommand_kept_on_the_node_belongs_to_a_relayed_verb(self):
        pairs = kept_here(self.src)
        self.assertIn(("tests", "run"), pairs)
        self.assertEqual({v for v, _ in pairs} - relayed(), set())

    def test_what_p_refuses_is_a_verb_of_this_machine(self):
        refused = refused_for_another_space(self.src)
        self.assertIn("status", refused)
        self.assertEqual(refused - self.verbs, set())
        self.assertEqual(refused & relayed(), set())


if __name__ == "__main__":
    unittest.main()
