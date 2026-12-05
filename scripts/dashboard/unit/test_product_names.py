"""The product's names are said once (scripts/lib/names) and read from there:
by python (lib/product.py), by a shell (lib/common.sh), and by nothing that
spells one itself."""
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
LIB = os.path.join(ROOT, "scripts", "lib")
sys.path.append(LIB)
import product  # noqa: E402


def lint_checks():
    spec = importlib.util.spec_from_file_location("lint_checks_names", os.path.join(LIB, "lint-checks.py"))
    m = importlib.util.module_from_spec(spec)
    old = sys.argv
    sys.argv = ["lint-checks.py"]
    try:
        spec.loader.exec_module(m)
    finally:
        sys.argv = old
    return m


def renamed_node(t):
    """The node id's earlier whole name, renamed when its prefix moved, and
    that prefix: the one the history of this table's variables is under."""
    old = next(k for k, v in t.RENAMED.items() if v == "NODE_ID")
    return old, next(p for p in t.EARLIER_PREFIXES if old.startswith(p + "_"))


class TheTable(unittest.TestCase):
    def test_every_name_a_reader_asks_for_is_in_it(self):
        t = product.read()
        for key in ("NAME", "COMMAND", "SAY", "PREFIX", "SLUG", "DOMAIN", "MAKER", "REPOSITORY", "IMAGE",
                    "EARLIER_COMMANDS", "EARLIER_PREFIXES", "EARLIER_SLUGS"):
            self.assertIn(key, t, f"PRODUCT_{key} is in scripts/lib/names")
        for key in ("NAME", "SHORT", "EDITION", "COMMAND", "SAY", "PREFIX", "SLUG", "DOMAIN"):
            self.assertTrue(t[key], f"PRODUCT_{key} says something")

    def test_the_edition_is_named_as_a_container_and_a_host_are(self):
        self.assertEqual(product.EDITION_FOLDER, product.EDITION.replace(" ", "-"))
        self.assertEqual(product.EDITION_HOST, product.EDITION_FOLDER.lower())
        self.assertNotIn(" ", product.EDITION_FOLDER)
        got = subprocess.run(["bash", "-c", '. "$1"; printf "%s|%s" "$PRODUCT_SHORT" "${PRODUCT_EDITION// /-}"', "sh",
                              os.path.join(LIB, "names")], capture_output=True, text=True, check=True).stdout
        self.assertEqual(got, f"{product.SHORT}|{product.EDITION_FOLDER}")

    def test_a_shell_and_python_read_the_same_values(self):
        got = subprocess.run(["bash", "-c", '. "$1"; printf "%s|" "$PRODUCT_NAME" "$PRODUCT_COMMAND" "$PRODUCT_SAY" "$PRODUCT_PREFIX" '
                              '"$PRODUCT_SLUG" "$PRODUCT_EARLIER_PREFIXES"', "sh", os.path.join(LIB, "names")],
                             capture_output=True, text=True, check=True).stdout
        self.assertEqual(got, "|".join((product.NAME, product.COMMAND, product.SAY, product.PREFIX, product.SLUG,
                                        " ".join(product.EARLIER_PREFIXES))) + "|")

    def test_the_table_is_nothing_but_plain_lines(self):
        with open(os.path.join(LIB, "names"), encoding="utf-8") as f:
            lines = f.read().split("\n")
        for n, line in enumerate(lines, 1):
            if not line or line.startswith("#"):
                continue
            self.assertRegex(line, r'^PRODUCT_[A-Z_]+="[A-Za-z0-9 ./:_=-]*"$', f"line {n}: KEY=\"value\", nothing a shell would expand")

    def test_a_renamed_table_is_what_is_read(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "names")
            with open(p, "w", encoding="utf-8") as f:
                f.write('# a rename\nPRODUCT_NAME="Other"\nPRODUCT_COMMAND="oth"\nPRODUCT_EARLIER_COMMANDS="aerie bb"\n')
            self.assertEqual(product.read(p), {"NAME": "Other", "COMMAND": "oth", "EARLIER_COMMANDS": "aerie bb"})
        self.assertEqual(product.read(os.path.join(d, "gone")), {}, "a table that is not there reads as none, and never raises")


class TheFirstName(unittest.TestCase):
    """What was made under the product's first name is read with it, so the
    labels a key's derivation, a seal, a bundle or the catalog's signature
    carry come from ORIGIN, which a rename never moves (docs/compatibility.md,
    "Labels made under the first name")."""

    def test_the_catalog_s_keys_carry_the_first_name_s_word(self):
        with open(os.path.join(ROOT, "config", "catalog.pub"), encoding="utf-8") as f:
            words = {ln.split()[0] for ln in f if ln.strip()}
        self.assertEqual(words, {f"{product.ORIGIN}-catalog-ed25519"})

    def test_the_agent_holds_the_same_word(self):
        sys.path.append(os.path.join(ROOT, "scripts", "agent"))
        from aerieos_agent import names
        self.assertEqual(names.ORIGIN, product.ORIGIN)
        self.assertTrue(product.ORIGIN)


class WhatIsSaid(unittest.TestCase):
    def test_the_word_the_command_s_lines_start_with_is_the_table_s(self):
        self.assertEqual(product.said, f"[{product.SAY}]")
        import say
        self.assertEqual(say.SAY, product.said)

    def test_the_shell_s_own_lines_start_with_it(self):
        got = subprocess.run(["bash", "-c", '. "$1/common.sh"; log one; warn two 2>&1; (die three) 2>&1', "sh", LIB],
                             capture_output=True, text=True, check=False).stdout.splitlines()
        self.assertEqual(got, [f"{product.said} one", f"{product.said} WARN: two", f"{product.said} ERROR: three"])


class AKeptLine(unittest.TestCase):
    """A log outlives a name: a line written under an earlier word is read as one written today."""

    def test_today_s_word_and_each_earlier_one_come_off(self):
        self.assertEqual(product.unsaid(f"{product.said} ERROR: no"), (True, "ERROR: no"))
        for word in product.EARLIER_SAYS:
            self.assertEqual(product.unsaid(f"[{word}] WARN: old"), (True, "WARN: old"), word)
        self.assertEqual(product.unsaid("curl: (22) 404"), (False, "curl: (22) 404"), "a program's own line is left as it is")
        self.assertEqual(product.unsaid("[someone else] hello"), (False, "[someone else] hello"))

    def test_a_job_s_reason_reads_a_log_written_under_an_earlier_word(self):
        sys.path.insert(0, os.path.join(HERE, ".."))
        import toolchains
        for word in (product.SAY, *product.EARLIER_SAYS):
            got = toolchains._reason([f"[{word}] ERROR: kit: k.zip is not the file its entry pins: nothing is installed"], "install kit, exit 1")
            self.assertNotIn(f"[{word}]", got, word)
            self.assertIn("k.zip is not the file its entry pins", got)

    def test_a_run_log_s_sections_are_read_under_each_word(self):
        import re
        for word in (product.SAY, *product.EARLIER_SAYS):
            self.assertRegex(f"[{word}] == home.mjs ==", rf"^{product.SAID_RE} == (\S+) ==", word)
        self.assertIsNone(re.match(rf"^{product.SAID_RE} == ", "[other] == home.mjs =="))

    def test_the_command_s_word_is_its_own_name(self):
        self.assertEqual(product.SAY, product.COMMAND, "the lines a person greps for start with the command they typed")


class AHomeWithBoth(unittest.TestCase):
    """A home keeps the accounts' folders under the slug it first had, and
    another of AerieOS's folders may already be under today's (the sign-in
    flow's): the scope folder is found by what it holds."""

    def test_the_scope_folder_is_where_the_accounts_folders_are(self):
        if not product.EARLIER_SLUGS:
            self.skipTest("the table holds no earlier slug")
        with tempfile.TemporaryDirectory() as home:
            cache = os.path.join(home, ".cache")
            os.makedirs(os.path.join(cache, product.SLUG, "signin"))
            os.makedirs(os.path.join(cache, product.EARLIER_SLUGS[0], "u", "u_1", "project", "p"))
            env = {"HOME": home, "PATH": os.environ["PATH"], "AERIE_ACCOUNT_UID": "u_1"}
            want = os.path.join(cache, product.EARLIER_SLUGS[0], "u", "u_1", "project", "p")
            got = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import scopedir; print(scopedir.scope_dir('p'))", LIB],
                                 capture_output=True, text=True, env=env, check=True).stdout.strip()
            self.assertEqual(got, want, "python")
            got = subprocess.run(["bash", "-c", '. "$1/common.sh"; bb_scope_dir p; printf %s "$_bb_scope"', "sh", LIB],
                                 capture_output=True, text=True, env=env, check=False).stdout
            self.assertEqual(got, want, "the shell")
        with tempfile.TemporaryDirectory() as home:
            env = {"HOME": home, "PATH": os.environ["PATH"], "AERIE_ACCOUNT_UID": "u_1"}
            got = subprocess.run(["bash", "-c", '. "$1/common.sh"; bb_scope_dir p; printf %s "$_bb_scope"', "sh", LIB],
                                 capture_output=True, text=True, env=env, check=False).stdout
            self.assertEqual(got, os.path.join(home, ".cache", product.SLUG, "u", "u_1", "project", "p"), "a new home gets today's")


class AVariable(unittest.TestCase):
    def test_today_s_prefix_wins_and_an_earlier_one_still_answers(self):
        first, *rest = (product.PREFIX, *product.EARLIER_PREFIXES)
        self.assertNotIn(f"{rest[0]}_THING" if rest else "", product.RENAMED)
        self.assertEqual(product.env("THING", "none", {}), "none")
        self.assertEqual(product.env("THING", "none", {f"{first}_THING": "new"}), "new")
        if rest:
            self.assertEqual(product.env("THING", "none", {f"{rest[0]}_THING": "old"}), "old", "an earlier prefix is still read")
            self.assertEqual(product.env("THING", "none", {f"{rest[0]}_THING": "old", f"{first}_THING": "new"}), "new")
            self.assertEqual(product.env("THING", "none", {f"{first}_THING": "", f"{rest[0]}_THING": "old"}), "",
                             "today's name emptied on purpose is not answered by an earlier one")


class TakenOverAndHandedOn(unittest.TestCase):
    """A variable set under an earlier prefix is read as today's, and one
    handed to something older is set under both."""

    def test_python_takes_an_earlier_variable_over_and_leaves_today_s_alone(self):
        node_old, old = renamed_node(product)
        e = {f"{old}_ROLE": "node", node_old: "n_1", f"{product.PREFIX}_SHARE": "/new", f"{old}_SHARE": "/old", "PATH": "/bin"}
        product.takeover(e)
        self.assertEqual(e[f"{product.PREFIX}_ROLE"], "node")
        self.assertEqual(e[f"{product.PREFIX}_NODE_ID"], "n_1", "a renamed one lands on today's name")
        self.assertNotIn(f"{product.PREFIX}_NODE", e)
        self.assertEqual(e[f"{product.PREFIX}_SHARE"], "/new", "today's, where set, is never overwritten")

    def test_the_shell_takes_one_over_before_any_verb(self):
        node_old, old = renamed_node(product)
        env = {"PATH": os.environ["PATH"], f"{old}_ROLE": "node", node_old: "n_1", f"{product.PREFIX}_SHARE": "/new", f"{old}_SHARE": "/old"}
        got = subprocess.run(["bash", "-c", f'. "$1/common.sh"; printf "%s|" "${product.PREFIX}_ROLE" "${product.PREFIX}_NODE_ID" '
                              f'"${product.PREFIX}_SHARE" "$(on_node && echo node)"; env | grep -c "^{product.PREFIX}_ROLE=node$"', "sh", LIB],
                             capture_output=True, text=True, check=False, env=env).stdout
        self.assertEqual(got, "node|n_1|/new|node|1\n", "taken over, exported, and what reads the role sees a node")

    def test_handing_on_sets_today_s_name_and_each_it_had(self):
        roles = [h for h in product.HANDED if product.today(h) == f"{product.PREFIX}_ROLE"]
        nodes = [h for h in product.HANDED if product.today(h) == f"{product.PREFIX}_NODE_ID"]
        self.assertTrue(roles and nodes, "the role and the node are handed on under an earlier name")
        self.assertEqual(product.hand({}, "ROLE", "node"), {f"{product.PREFIX}_ROLE": "node", **dict.fromkeys(roles, "node")})
        self.assertEqual(product.hand({}, "NODE_ID", "n_1"), {f"{product.PREFIX}_NODE_ID": "n_1", **dict.fromkeys(nodes, "n_1")},
                         "a renamed one is handed under the name it had, never under a name it did not")
        self.assertEqual(product.hand({roles[0]: "controller"}, "ROLE", "node", unless_set=True)[roles[0]], "controller")
        self.assertEqual(product.env("NODE_ID", "", {nodes[-1]: "n_1"}), "n_1")


class WhatCannotReadTheTable(unittest.TestCase):
    """The node agent and the provisioners run where the tree is not: each
    carries the words in a block tools/names-carry.py writes from the table."""

    def setUp(self):
        sys.path.insert(0, os.path.join(ROOT, "scripts", "agent"))
        from aerieos_agent import names
        self.names = names

    def test_the_agent_s_words_are_the_table_s(self):
        n = self.names
        self.assertEqual((n.SLUG, n.PREFIX), (product.SLUG, product.PREFIX))
        self.assertEqual((n.EARLIER_SLUGS, n.EARLIER_PREFIXES, n.RENAMED), (product.EARLIER_SLUGS, product.EARLIER_PREFIXES, product.RENAMED))

    def test_every_carried_block_is_what_the_table_says(self):
        got = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "names-carry.py"), "--check"], capture_output=True, text=True, check=False)
        self.assertEqual(got.returncode, 0, got.stdout)

    def test_the_agent_takes_over_and_hands_on_as_the_table_s_reader_does(self):
        n = self.names
        node_old, old = renamed_node(n)
        e = {f"{old}_NODE_JSON": "/x/node.json", f"{old}_RUN_DIR": "/r"}
        n.takeover(e)
        self.assertEqual((e[f"{n.PREFIX}_NODE_JSON"], e[f"{n.PREFIX}_SDK_RUN_DIR"]), ("/x/node.json", "/r"))
        for name, value in (("NODE_ID", "n_1"), ("JOB_WORKSPACE", "/w"), ("ROLE", "node")):
            self.assertEqual(n.hand({}, name, value), product.hand({}, name, value), name)
        roles = [h for h in n.HANDED if h.endswith("_ROLE")]
        self.assertEqual(n.hand({roles[0]: "controller"}, "ROLE", "node", unless_set=True)[roles[0]], "controller")
        self.assertEqual(n.handed("ROLE", "node"), " ".join(f"{k}=node" for k in (f"{n.PREFIX}_ROLE", *roles)))

    def test_an_image_s_release_file_is_read_under_either_prefix(self):
        n = self.names
        for prefix in (n.PREFIX, *n.EARLIER_PREFIXES):
            self.assertEqual(n.kept({f"{prefix}_OS_VERSION": "0.9.1"}, "OS_VERSION"), "0.9.1", prefix)
        self.assertEqual(n.kept({}, "OS_VERSION"), "")
        with open(os.path.join(ROOT, "image", "build.sh"), encoding="utf-8") as f:
            build = f.read()
        self.assertIn('for p in "$PRODUCT_PREFIX" ${PRODUCT_EARLIER_PREFIXES%% *}; do', build, "and written under both, for a reader from before")

    def test_a_provisioner_takes_an_earlier_variable_over(self):
        node_old, old = renamed_node(product)
        with open(os.path.join(ROOT, "nodes", "provision-linux.sh"), encoding="utf-8") as f:
            text = f.read()
        head = text[text.index("# >>> the product's words"):text.index("unset _p _v _n _pair")]
        got = subprocess.run(["bash", "-c", head + f'\nprintf "%s|" "${product.PREFIX}_HOME" "${product.PREFIX}_NODE_ID" "${product.PREFIX}_KEPT"'],
                             capture_output=True, text=True, check=False,
                             env={"PATH": os.environ["PATH"], f"{old}_HOME": "/foot", node_old: "n_1", f"{old}_KEPT": "old", f"{product.PREFIX}_KEPT": "new"})
        self.assertEqual(got.stdout, "/foot|n_1|new|", got.stderr)


class TheEarlierName(unittest.TestCase):
    """aerie lint's names check: each file's count of the name the product had
    before is held to tools/oldname-baseline.json, and only falls."""

    def setUp(self):
        self.m = lint_checks()

    def test_the_tree_holds_to_its_baseline(self):
        import json
        with open(os.path.join(ROOT, "tools", "oldname-baseline.json"), encoding="utf-8") as f:
            base = json.load(f)
        cwd = os.getcwd()
        os.chdir(ROOT)
        try:
            now = self.m.oldname_counts()
        finally:
            os.chdir(cwd)
        over = {f: (n, base.get(f, 0)) for f, n in now.items() if n > int(base.get(f, 0))}
        self.assertEqual(over, {}, "no file says it more than its baseline allows")

    def test_the_table_and_its_readers_say_it_only_as_an_earlier_name(self):
        for name in ("product.py", "say.py"):
            with open(os.path.join(LIB, name), encoding="utf-8") as f:
                self.assertIsNone(self.m._OLDNAME.search(f.read()), name)

    def test_what_a_release_kept_is_not_counted(self):
        for kept in ("/statemigrations/", "/test/upgrade/", "/unit/keptbundles/", "/unit/packformat/"):
            self.assertIn(kept, self.m._OLDNAME_KEPT)


if __name__ == "__main__":
    unittest.main()
