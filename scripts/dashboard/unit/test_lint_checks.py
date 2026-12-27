"""aerie lint's own checks (scripts/lib/lint-checks.py), which had no test:
the layout check answered 1 for a tracked file
its page does not name and the dispatcher dropped it, so lint printed FAIL
and was clean; and the checks that compare against the newest release took
git's version sort, which puts v0.9.0-dev.5341 above v0.9.0."""
import importlib.util
import inspect
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.normpath(os.path.join(HERE, "..", "..", "lib"))
TOOL = os.path.join(LIB, "lint-checks.py")
sys.path.insert(0, LIB)
spec = importlib.util.spec_from_file_location("lint_checks_under_test", TOOL)
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)


class NewestRelease(unittest.TestCase):
    def test_a_release_is_above_the_pre_releases_that_lead_to_it(self):
        f = checks.newest_release
        self.assertEqual(f(["v0.9.0-dev.5173", "v0.9.0-dev.5341", "v0.9.0"]), "v0.9.0")
        self.assertEqual(f(["v0.9.0-dev.5341", "v0.9.0-dev.5173"]), "v0.9.0-dev.5341")
        self.assertEqual(f(["v0.9.0", "v0.9.0-rc.2", "v0.9.0-dev.9999"]), "v0.9.0")
        # ...and the next version's first build is above the last release.
        self.assertEqual(f(["v0.9.0", "v0.10.0-dev.1", "v0.9.1"]), "v0.10.0-dev.1")
        self.assertEqual(f(["v0.9.2", "v0.9.10"]), "v0.9.10")
        self.assertEqual(f(["vetted", "v1", "nightly"]), "")
        self.assertEqual(f([]), "")


class FromBelowTheTop(unittest.TestCase):
    """A check started in a folder below the repository's top reads the same
    files as one started at the top: its globs are from the top, and from
    below they matched nothing, so the check passed without reading a file."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        os.makedirs(os.path.join(self.d, "scripts", "dashboard"))
        subprocess.run(["git", "init", "--quiet", self.d], check=True, timeout=60)
        with open(os.path.join(self.d, "broken.xml"), "w", encoding="utf-8") as f:
            f.write("<a><b></a>")
        with open(os.path.join(self.d, "scripts", "dashboard", "fine.xml"), "w", encoding="utf-8") as f:
            f.write("<a><b/></a>")

    def moved(self, cwd, *argv):
        code = ("import importlib.util, os, sys\n"
                f"sys.path.insert(0, {LIB!r})\n"
                f"sys.argv = ['lint-checks.py', *{list(argv)!r}]\n"
                f"spec = importlib.util.spec_from_file_location('lc', {TOOL!r})\n"
                "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
                "m.to_top()\n"
                "print(os.getcwd()); print('\\n'.join(m.args))\n")
        p = subprocess.run([sys.executable, "-c", code], cwd=cwd, capture_output=True, text=True, timeout=60, check=True)
        return [ln for ln in p.stdout.split("\n") if ln]

    def test_it_runs_from_the_top(self):
        below = os.path.join(self.d, "scripts", "dashboard")
        self.assertEqual(self.moved(below, "forms"), [os.path.realpath(self.d)])
        self.assertEqual(self.moved(self.d, "forms"), [os.path.realpath(self.d)])

    def test_a_file_named_from_below_is_still_that_file(self):
        below = os.path.join(self.d, "scripts", "dashboard")
        top, arg = self.moved(below, "xml", "fine.xml")
        self.assertEqual(os.path.realpath(arg), os.path.realpath(os.path.join(below, "fine.xml")))
        p = subprocess.run([sys.executable, TOOL, "xml", "../../broken.xml"], cwd=below, capture_output=True,
                           text=True, timeout=60, check=False)
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_outside_a_repository_nothing_moves(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        env_d = os.path.realpath(d)
        code_out = self.moved(d, "forms")
        self.assertEqual(code_out, [env_d])


class Verdicts(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        os.makedirs(os.path.join(self.d, "docs"))
        self.git("init", "-q")

    def git(self, *argv):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *argv],
                       cwd=self.d, capture_output=True, check=True)

    def put(self, rel, text):
        with open(os.path.join(self.d, rel), "w") as f:
            f.write(text)

    def run_check(self, verb):
        p = subprocess.run([sys.executable, TOOL, verb], cwd=self.d, capture_output=True, text=True, check=False)
        return p.returncode, p.stdout

    def test_a_file_the_layout_page_does_not_name_fails_lint(self):
        self.put("docs/layout.md", "The tree:\n\n```\ndocs/layout.md   this page\nREADME.md        the front page\n```\n")
        self.put("README.md", "words\n")
        self.git("add", "-A")
        self.assertEqual(self.run_check("layout")[0], 0)
        self.put("unnamed.py", "x = 1\n")
        self.git("add", "-A")
        rc, said = self.run_check("layout")
        self.assertIn("[FAIL] 1 tracked file(s) docs/layout.md does not name: unnamed.py", said)
        self.assertEqual(rc, 1, "what the check prints is what lint is told")

    def test_every_check_is_one_the_dispatcher_knows(self):
        self.assertEqual(set(checks.CHECKS), {"runner", "xml", "settings", "layout", "hosted", "pinned", "channels", "shipped",
                                              "formats", "packs", "unraid", "changelog", "dupes", "releasekey",
                                              "releasesigners", "selectors", "forms", "cites", "docids", "treegit", "entrynames", "agentpath", "unsaid", "held", "contracts", "oldname"})

    def test_from_1_0_the_state_floor_does_not_rise_within_a_major(self):
        os.makedirs(os.path.join(self.d, "scripts", "dashboard", "statemigrations"))
        os.makedirs(os.path.join(self.d, "scripts", "dashboard", "migrations"))

        def tree(version, floor):
            self.put("VERSION", version + "\n")
            self.put("scripts/dashboard/stateversion.py", f"SUPPORTED_FROM = {floor}\n")
            self.git("add", "-A")
            self.git("commit", "-qm", version, "--allow-empty")
        tree("0.9.0", 44)
        self.git("tag", "v0.9.0")
        tree("0.10.0", 50)
        self.assertEqual(self.run_check("shipped")[0], 0, "before 1.0 the floor may rise")
        tree("1.0.0", 50)
        self.git("tag", "v1.0.0")
        tree("1.1.0", 50)
        self.assertEqual(self.run_check("shipped")[0], 0)
        tree("1.2.0", 51)
        rc, said = self.run_check("shipped")
        self.assertEqual(rc, 1)
        self.assertIn("the state floor is 51 and v1.0.0 shipped 50: it does not rise within a major", said)
        tree("2.0.0", 60)
        self.assertEqual(self.run_check("shipped")[0], 0, "a major may raise it, before its own first release is tagged")

    def test_a_surface_that_lost_its_test_fails_lint(self):
        surface = ("# What stays the same\n\n## Stored\n\n### The state\n\n- **Who depends on it**: every install.\n"
                   "- **Versioned by**: a number.\n- **Held by**: `unit/test_state.py`,\n  and the `shipped` check.\n")
        self.put("docs/compatibility.md", surface)
        os.makedirs(os.path.join(self.d, "unit"))
        self.put("unit/test_state.py", "x = 1\n")
        rc, said = self.run_check("held")
        self.assertEqual((rc, "1 surfaces" in said), (0, True), said)
        os.unlink(os.path.join(self.d, "unit", "test_state.py"))
        rc, said = self.run_check("held")
        self.assertEqual(rc, 1)
        self.assertIn("[FAIL] docs/compatibility.md: The state: unit/test_state.py is not in the tree, so nothing holds it", said)
        # One that names no test, and one that does not say who depends on it.
        self.put("docs/compatibility.md", surface.replace("`unit/test_state.py`,\n  and the `shipped` check.", "the `shipped` check.")
                 + "\n### Another\n\n- **Versioned by**: a rule.\n- **Held by**: `docs/compatibility.md`.\n")
        rc, said = self.run_check("held")
        self.assertEqual(rc, 1)
        self.assertIn("The state: its Held by names no file of the tree", said)
        self.assertIn("Another: says no Who depends on it", said)
        os.unlink(os.path.join(self.d, "docs", "compatibility.md"))
        self.assertEqual(self.run_check("held")[0], 1, "and the page itself gone")

    def test_a_field_written_outside_formField_only_ever_gets_rarer(self):
        # A form is formBox and formField; the fields page code writes
        # outside them are counted per file against a baseline that only falls.
        os.makedirs(os.path.join(self.d, "scripts", "dashboard", "test"))
        self.put("scripts/dashboard/test/forms-baseline.json", '{"tab-x.js": 1}\n')
        self.put("scripts/dashboard/tab-x.js",
                 'const a = `<input id="n" type="text">`;\n'
                 'const b = formField("m", "Name", `<input id="m" type="text">`);\n'
                 'const c = `<input type="checkbox"><input type=\\"search\\"><input type="file" hidden>`;\n')
        rc, said = self.run_check("forms")
        self.assertEqual(rc, 0, "a formField line, a tick, a search and a file picker are not counted: " + said)
        self.put("scripts/dashboard/tab-x.js", 'const a = `<input id="n"><textarea id="t"></textarea>`;\n')
        rc, said = self.run_check("forms")
        self.assertEqual(rc, 1, said)
        self.assertIn("tab-x.js: 2 fields written outside formField, 1 before", said)
        self.put("scripts/dashboard/tab-x.js", "const none = 1;\n")
        rc, said = self.run_check("forms")
        self.assertEqual(rc, 1, "a count that fell is written down, so it cannot rise back: " + said)
        self.assertIn("lower it to 0", said)
        self.put("scripts/dashboard/tab-y.js", 'const y = `<select id="s"></select>`;\n')
        self.put("scripts/dashboard/test/forms-baseline.json", "{}\n")
        rc, said = self.run_check("forms")
        self.assertEqual(rc, 1, "a file the baseline does not name may write none: " + said)
        self.assertIn("tab-y.js: 1 fields written outside formField, 0 before", said)

    def test_a_number_of_the_notebook_s_or_a_dated_instruction_only_ever_gets_rarer(self):
        # A comment says what the code does and why; who asked and when is the
        # commit's, and a tracker's number is the notebook's. Counted per
        # tracked source file against a baseline that only falls.
        os.makedirs(os.path.join(self.d, "scripts", "dashboard", "statemigrations"))
        os.makedirs(os.path.join(self.d, "tools"))
        self.put("tools/cites-baseline.json", '{"scripts/ids.py": 2}\n')
        self.put("scripts/ids.py", '"""A roadmap item is R12 and a bug is B62."""\n')
        self.put("scripts/plain.py", "x = 1   # noqa: B018 (a linter's rule, not a bug)\nRFC = 'R2D2'\n")
        self.put("scripts/dashboard/statemigrations/0001_first.py", "# from before R152 (the operator, 7 Oct)\n")
        self.put("scripts/notes.md", "R4 and B7 are examples in a doc, which is not source\n")
        self.git("add", "-A")
        rc, said = self.run_check("cites")
        self.assertEqual(rc, 0, "the ids' own module at its baseline, a linter's code, a shipped migration and a doc: " + said)
        self.assertIn("2 left in 1 files", said)
        self.put("scripts/plain.py", "x = 1   # the fix for B340 (the operator, 3 Nov: no jump)\n")
        rc, said = self.run_check("cites")
        self.assertEqual(rc, 1, said)
        self.assertIn("scripts/plain.py: 2 tracker numbers or dated citations, 0 allowed", said)
        self.put("scripts/plain.py", "x = 1\n")
        self.put("scripts/ids.py", '"""A roadmap item is R12."""\n')
        rc, said = self.run_check("cites")
        self.assertEqual(rc, 1, "a count that fell is written down, so it cannot rise back: " + said)
        self.assertIn("scripts/ids.py: 1 tracker numbers or dated citations, 2 in tools/cites-baseline.json: lower it to 1", said)
        self.put("tools/cites-baseline.json", '{"scripts/ids.py": 1, "scripts/gone.py": 3}\n')
        rc, said = self.run_check("cites")
        self.assertEqual(rc, 1, said)
        self.assertIn("scripts/gone.py is in tools/cites-baseline.json and is no tracked source file", said)

    def test_a_doc_names_no_item_of_the_notebook(self):
        # A doc is read by people who cannot open the notebook: no roadmap
        # item's or bug's number in a Markdown file or a text file under
        # docs/, the commands' samples and the changelog aside.
        os.makedirs(os.path.join(self.d, "scripts"))
        os.makedirs(os.path.join(self.d, "apps", "android"))
        self.put("README.md", "Run `aerie roadmap show R4`, or `aerie bug fix B7 B8 \"...\"`; N is R12 or 12.\n")
        self.put("docs/storage.md", "A cloud store (S3, R2 or B2) is a share. A step is R4.2.\n")
        self.put("docs/notes.txt", "plain words\n")
        self.put("docs/shot.png", "R158 in a picture's bytes\n")
        self.put("CHANGELOG.md", "- held by its own check, R158\n")
        self.put("scripts/ids.py", "# R158 in source is the other check's\n")
        self.git("add", "-A")
        rc, said = self.run_check("docids")
        self.assertEqual(rc, 0, said)
        self.put("docs/security.md", "Written before it ships (R158), so each step\nnames B340's line and R56.9.\n")
        self.put("docs/notes.txt", "see R90 step 12\n")
        self.put("apps/android/README.md", "the phone app (R319)\n")
        self.git("add", "-A")
        rc, said = self.run_check("docids")
        self.assertEqual(rc, 1, said)
        for line in ("docs/security.md:1: R158 is a number of the notebook's", "docs/security.md:2: B340", "docs/security.md:2: R56.9",
                     "docs/notes.txt:1: R90", "apps/android/README.md:1: R319"):
            self.assertIn(line, said)
        self.assertNotIn("CHANGELOG.md", said)
        self.assertEqual(checks.doc_ids_in("an R2 bucket, RFC 2119, #B12, a path/R12x and `R4`"), [])

    def test_git_run_in_a_tree_only_ever_gets_rarer(self):
        # git -C runs under the tree's own config and hooks, which a session
        # writes: counted per dashboard module against a baseline that falls.
        os.makedirs(os.path.join(self.d, "scripts", "dashboard", "unit"))
        os.makedirs(os.path.join(self.d, "tools"), exist_ok=True)
        self.put("tools/treegit-baseline.json", '{"scripts/dashboard/old.py": 2}\n')
        self.put("scripts/dashboard/old.py", 'a = ["git", "-C", d, "status"]\nb = ["git", "-C", d, "log"]\n')
        self.put("scripts/dashboard/new.py", 'import git\nout = git.read(d, "status")\nrun(["git", "config", "--file", f])\n')
        self.put("scripts/dashboard/unit/test_x.py", 'sh(["git", "-C", d, "init"])   # a test makes its own repository\n')
        self.git("add", "-A")
        rc, said = self.run_check("treegit")
        self.assertEqual(rc, 0, said)
        self.assertIn("2 left in 1 files", said)
        self.put("scripts/dashboard/new.py", 'out = run(["git", "-C", d, "status"])\n')
        rc, said = self.run_check("treegit")
        self.assertEqual(rc, 1, said)
        self.assertIn("scripts/dashboard/new.py: 1 runs of git -C, 0 allowed", said)
        self.assertIn("git.read", said)
        self.put("scripts/dashboard/new.py", "out = 1\n")
        self.put("scripts/dashboard/old.py", 'a = ["git", "-C", d, "status"]\n')
        rc, said = self.run_check("treegit")
        self.assertEqual(rc, 1, "a count that fell is written down: " + said)
        self.assertIn("scripts/dashboard/old.py: 1 runs of git -C, 2 in tools/treegit-baseline.json: lower it to 1", said)

    def test_an_entry_s_own_name_in_code_only_ever_gets_rarer(self):
        # What one agent or toolchain needs is a field of its manifest: its
        # name as a quoted word in code is counted per file against a
        # baseline that falls. The names are read from what the tree ships.
        for d in ("scripts/dashboard/unit", "scripts/lib", "tools", "test/agent-packs/kite", "packs/official/zag", "packs/services/router", "config"):
            os.makedirs(os.path.join(self.d, d), exist_ok=True)
        self.put("test/agent-packs/kite/bbtool.json", '{"name": "kite", "agent": {"command": "kitecli"}}\n')
        self.put("packs/official/zag/bbtool.json", '{"name": "zag", "shipped": {}}\n')
        self.put("packs/services/router/bbtool.json", '{"name": "router", "service": {"kind": "router"}}\n')
        self.put("config/toolchains.json", '{"toolchains": [{"name": "zag"}, {"name": "node"}, {"name": "android:ndk"}]}\n')
        self.put("tools/entrynames-baseline.json", '{"scripts/dashboard/old.py": 2}\n')
        self.put("scripts/dashboard/old.py", 'if agent == "kite":\n    run("kitecli")\n')
        self.put("scripts/dashboard/new.py", 'x = entry["name"]\nmachine = "node"\nsvc = "router"\n# kite, in a comment\n')
        self.put("scripts/dashboard/unit/test_x.py", 'assert name == "kite"\n')
        self.put("scripts/lib/data.json", '{"agent": "kite"}\n')
        self.git("add", "-A")
        rc, said = self.run_check("entrynames")
        self.assertEqual(rc, 0, said)
        self.assertIn("2 left in 1 files", said)
        self.put("scripts/dashboard/new.py", "if tc == 'android:ndk' or tc == \"zag\":\n    pass\n")
        rc, said = self.run_check("entrynames")
        self.assertEqual(rc, 1, said)
        self.assertIn("scripts/dashboard/new.py: 2 of an entry's own name in quotes, 0 allowed", said)
        self.assertIn("a field of its manifest", said)
        self.put("scripts/dashboard/new.py", "x = 1\n")
        self.put("scripts/dashboard/old.py", 'if agent == "kite":\n    pass\n')
        rc, said = self.run_check("entrynames")
        self.assertEqual(rc, 1, "a count that fell is written down: " + said)
        self.assertIn("scripts/dashboard/old.py: 1 of an entry's own name in quotes, 2 in tools/entrynames-baseline.json: lower it to 1", said)
        self.put("scripts/dashboard/old.py", "x = 2\n")
        rc, said = self.run_check("entrynames")
        self.assertIn("none of an entry's own name left, 2 in tools/entrynames-baseline.json: take its line out", said)

    def test_a_name_the_repository_does_not_say_is_found_however_it_is_joined(self):
        # Held as hashes, so the check does not say the names either: tried
        # here with a made-up one. A name of ordinary words is matched only
        # where they are run together, another across a space too.
        tight, loose = {checks.said_hash("GardenGnome")}, {checks.said_hash("Velvet Anvil")}
        lengths = {len("gardengnome"), len("velvetanvil")}
        found = lambda line: checks.unsaid_in(line, tight, loose, lengths)
        for line in ("met on GardenGnome, once", "cd /workspace/gardengnome", "dev.garden.gnome_ime", "Garden-Gnome's dist/",
                     "class GardenGnomeIme", "a Velvet Anvil build", "velvet-anvil-site", "VELVET_ANVIL=1"):
            self.assertTrue(found(line), line)
        self.assertEqual(found("met on GardenGnome, once"), ["GardenGnome"])
        for line in ("a garden gnome on the lawn", "the garden's gnomes", "velvet and anvil", "gardengnomes", ""):
            self.assertEqual(found(line), [], line)
        self.put("README.md", "A page of plain words.\n")
        self.git("add", "-A")
        rc, said = self.run_check("unsaid")
        self.assertEqual(rc, 0, said)
        self.assertIn("no file names another project", said)

    def test_an_address_the_repository_does_not_say_is_found_as_a_name_is(self):
        # A machine's address is held as a name is, its numbers run
        # together: found in a URL, a fixture's tuple or a config line, and
        # not in an address that only begins the same.
        tight = {checks.said_hash("198.51.100.23")}
        found = lambda line: checks.unsaid_in(line, tight, set(), {len("1985110023")})   # noqa: E731
        for line in ('nodes = [("far", "198.51.100.23")]', "http://198.51.100.23:7680/", "Address=198.51.100.23/24", "at 198.51.100.23."):
            self.assertEqual(found(line), ["198.51.100.23"], line)
        for line in ("198.51.100.230", "198.51.100.2", "198 51 100 23", "1.198.51.100", ""):
            self.assertEqual(found(line), [], line)
        # The tree's own check says which kind it found.
        self.assertIn("is an address this repository does not say", inspect.getsource(checks.unsaid))

    def test_a_has_inside_a_has_is_refused_and_one_beside_another_is_not(self):
        # A browser drops a rule whose selector nests :has, every
        # selector in its list with it, and says nothing.
        os.makedirs(os.path.join(self.d, "scripts", "dashboard"))
        self.put("scripts/dashboard/page-x.css",
                 "/* .a:has(.b:has(.c)) in a comment is words */\n"
                 ".ok:has(.b):not(:has(.c)){color:red}\n")
        rc, said = self.run_check("selectors")
        self.assertEqual(rc, 0, said)
        self.put("scripts/dashboard/page-x.css", ".x .f:has(> .a:only-child):not(:has(.s:has(.t))){display:none}\n")
        rc, said = self.run_check("selectors")
        self.assertEqual(rc, 1, said)
        self.assertIn("page-x.css", said)

    def test_an_action_named_by_a_tag_is_a_note_anywhere_and_a_failure_here(self):
        # An action at @v4 runs whatever its publisher points v4 at,
        # in jobs that hold the release key.
        os.makedirs(os.path.join(self.d, ".github", "workflows"))
        sha = "3d3c42e5aac5ba805825da76410c181273ba90b1"
        self.put(".github/workflows/a.yml", f"jobs:\n  x:\n    steps:\n      - uses: actions/checkout@{sha}   # v7.0.1\n"
                                            "      - uses: ./.github/workflows/b.yml\n      # uses: nobody/commented@v1\n")
        self.assertEqual(self.run_check("pinned"), (0, "  [ok]   every action is pinned by its commit\n"))
        self.put(".github/workflows/b.yml", "jobs:\n  y:\n    steps:\n      - uses: docker/login-action@v4\n"
                                            "      - name: named first\n        uses: actions/upload-artifact@main\n      - uses: owner/unversioned\n")
        rc, said = self.run_check("pinned")
        self.assertEqual(rc, 0, "a note in a project that is not this one")
        self.assertIn("[note] b.yml:4 uses docker/login-action at v4, which its publisher can move", said)
        self.assertIn("b.yml:6 uses actions/upload-artifact at main", said)
        self.assertIn("b.yml:7 uses owner/unversioned at no version", said)
        p = subprocess.run([sys.executable, TOOL, "pinned", "--strict"], cwd=self.d, capture_output=True, text=True, check=False)
        self.assertEqual(p.returncode, 1)
        self.assertEqual(p.stdout.count("[FAIL]"), 3)

    def test_this_trees_own_workflows_are_all_pinned(self):
        root = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
        p = subprocess.run([sys.executable, TOOL, "pinned", "--strict"], cwd=root, capture_output=True, text=True, check=False)
        self.assertEqual((p.returncode, p.stdout.strip()), (0, "[ok]   every action is pinned by its commit"), p.stdout)


# The word AerieOS's own rule keeps to its XML files, spelled here in two
# halves so this file is not itself a finding of that rule.
WORD = "Un" + "raid"


class OwnRules(unittest.TestCase):
    """AerieOS's house rules are for AerieOS's own tree: aerie lint ran its
    Unraid-word, changelog-id and twice-defined checks on every space's
    project."""

    def test_a_spaces_project_is_not_held_to_them(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)

        def git(*argv):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *argv],
                           cwd=d, capture_output=True, check=True)
        git("init", "-q")
        with open(os.path.join(d, "README.md"), "w") as f:
            f.write("# An app\nIt runs on " + WORD + ".\n")
        with open(os.path.join(d, "CHANGELOG.md"), "w") as f:
            f.write("# Changelog\n- Fixed B12 and R7.\n")
        git("add", "-A")
        git("commit", "-qm", "one")
        aerie = os.path.normpath(os.path.join(LIB, "..", "aerie"))
        p = subprocess.run(["bash", aerie, "lint"], cwd=d, capture_output=True, text=True, check=False,
                           env={k: v for k, v in os.environ.items() if not k.startswith(("BB_", "AERIE_", "DASHBOARD_"))})
        said = p.stdout + p.stderr
        self.assertEqual(p.returncode, 0, said[-600:])
        for own in ("== " + WORD.lower(), "== changelog", "names defined twice", "agent version"):
            self.assertNotIn(own, said)
        self.assertIn("lint:", said)


if __name__ == "__main__":
    unittest.main()
