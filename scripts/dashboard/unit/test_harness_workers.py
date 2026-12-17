"""How many suites the browser harness runs at once, and how it runs the
ones that failed again (measured 14 Nov on sixteen cores, a
quiet machine: eight workers 9m16s with nothing failed, ten 14m21s with
three suites run again, sixteen 39m54s with ten).

AERIE_TEST_WORKERS is what a test run on a node may use at most, every core
unless the node says, and the harness took all of it: a suite is a server,
a browser and its node, so the box ran at twice its cores. It takes half
the cores at most now, and reruns three at a time, each on a port picked
for it. The harness is the test of itself; this holds its arithmetic and
the shape of its reruns."""
import os
import re
import subprocess
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
RUN = os.path.abspath(os.path.join(HERE, "..", "test", "run.sh"))
with open(RUN, encoding="utf-8") as f:
    SRC = f.read()


def workers(asked, cores, own=""):
    """What the harness's own lines make of AERIE_TEST_WORKERS=asked on a
    machine of `cores`, with AERIE_TEST_SUITES_AT_ONCE=own: (workers, said)."""
    start = SRC.index("    _half=$(( ($(nproc")
    block = SRC[start:SRC.index("    esac\n", start) + len("    esac\n")]
    script = (f"nproc() {{ echo {cores}; }}\nlog() {{ echo \"said: $*\"; }}\n_n={asked}\n"
              + (f"AERIE_TEST_SUITES_AT_ONCE={own}\n" if own else "") + block + 'echo "n=$_n"\n')
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True,
                       env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")})
    out = r.stdout.splitlines()
    return int(out[-1][2:]), " ".join(x for x in out if x.startswith("said: "))


class Workers(unittest.TestCase):
    def test_half_the_cores_at_most_and_it_says_so(self):
        n, said = workers(16, 16)
        self.assertEqual(n, 8)
        self.assertIn("workers: 8, half this machine's cores, of the 16 a test run here may use", said)
        self.assertIn("AERIE_TEST_SUITES_AT_ONCE", said)
        self.assertEqual(workers(10, 16)[0], 8)
        self.assertEqual(workers(4, 4)[0], 2)
        self.assertEqual(workers(3, 3)[0], 2, "half of three cores, rounded up")
        self.assertEqual(workers(2, 1)[0], 1)

    def test_fewer_than_half_is_left_as_asked_and_nothing_is_said(self):
        self.assertEqual(workers(3, 16), (3, ""))
        self.assertEqual(workers(8, 16), (8, ""))

    def test_the_harnesss_own_number_is_taken_as_it_is(self):
        self.assertEqual(workers(16, 16, own="12"), (12, ""))
        self.assertEqual(workers(4, 16, own="6"), (6, ""))
        # ...and one that is no number is no choice.
        self.assertEqual(workers(16, 16, own="lots")[0], 8)
        self.assertEqual(workers(16, 16, own="0")[0], 8)


class Reruns(unittest.TestCase):
    def test_they_run_three_at_a_time_each_on_a_port_picked_for_it(self):
        start = SRC.index("    # Once more for each suite that failed, in a world of its own, three at")
        block = SRC[start:SRC.index("    if [ \"${#flaky[@]}\" -gt 0 ]; then", start)]
        self.assertIn('at_once="${AERIE_TEST_RERUNS_AT_ONCE:-3}"', block)
        self.assertIn('mapfile -t rports < <(free_ports "${#failed[@]}")', block)
        self.assertIn('AERIE_TEST_WORKER=again AERIE_TEST_AGAIN=1 DASHBOARD_TEST_PORT="${rports[k]}"', block)
        self.assertIn("for ((j = 0; j < ${#failed[@]}; j += at_once)); do", block)
        # Each is waited for by its own pid, so one that fails again is a failure and never lost among the others.
        self.assertIn('if wait "${rpids[k]}"; then', block)
        self.assertIn("again_failed+=(", block)
        self.assertIn("rc=1", block)
        # One that failed beside the other reruns is run once more by itself before it is a failure.
        self.assertIn('beside+=("$t")', block)
        self.assertIn('for t in "${beside[@]}"; do', block)
        self.assertIn("once more, by itself", block)
        # ...and ended with the run if the run is.
        self.assertIn('WORKER_PIDS+=("$!")', block)


class InFlight(unittest.TestCase):
    def test_a_request_a_reload_cut_off_is_not_counted_for_good(self):
        with open(os.path.join(HERE, "..", "test", "lib.mjs"), encoding="utf-8") as f:
            lib = f.read()
        self.assertIn("if (own) open.clear();", lib)
        self.assertIn("r.isNavigationRequest() && r.frame() === page.mainFrame()", lib)
        self.assertIn("if (at >= cut) n++;", lib)
        self.assertNotIn("inFlight++", lib, "a count that goes up and down never comes back from a request with no end")

    def test_a_predicate_that_answers_with_a_promise_is_asked_until_it_is_true(self):
        # Playwright takes the Promise as the answer at its first look
        # (probed 14 Nov: one call, 23 ms, for a predicate that resolves
        # false), so a wait on the server's answer written with an async
        # function waited for nothing; the suites' wrapper asks it itself.
        with open(os.path.join(HERE, "..", "test", "lib.mjs"), encoding="utf-8") as f:
            lib = f.read()
        self.assertIn('args[0].constructor?.name === "AsyncFunction"', lib)
        self.assertIn("return await (promised ? asked() : real(...args));", lib)
        self.assertIn("if (await h.evaluate(v => !!v)) return h;", lib)
        self.assertIn('e.name = "TimeoutError";', lib)


class Layers(unittest.TestCase):
    """What absorbed a flake came off once the suites waited on what they
    check: a wait's two spare budgets, every wait doubled for a
    run with workers and in CI, the three seconds of console errors let
    through after a network change, and CI's second whole run. Measured
    first: a whole run with one budget and nothing doubled flaked no more
    than one with them."""

    def read(self, *rel):
        with open(os.path.join(HERE, "..", "..", "..", *rel), encoding="utf-8") as f:
            return f.read()

    def test_a_wait_has_one_budget(self):
        lib = self.read("scripts", "dashboard", "test", "lib.mjs")
        self.assertNotIn("waiting the same again", lib)
        self.assertNotIn("BUDGETS", lib)
        self.assertIn("return await (promised ? asked() : real(...args));", lib)

    def test_only_the_cut_itself_is_let_through_after_a_network_change(self):
        lib = self.read("scripts", "dashboard", "test", "lib.mjs")
        self.assertIn("const cutByNet = text => /ERR_NETWORK_CHANGED/.test(text);", lib)
        self.assertNotIn("netChanged", lib)

    def test_nothing_is_doubled_for_workers_or_in_ci_and_ci_runs_once(self):
        run = self.read("scripts", "dashboard", "test", "run.sh")
        # A counted page is a slower page: the one doubling with a reason of its own stays.
        self.assertEqual(run.count('export AERIE_TEST_SLOW="${AERIE_TEST_SLOW:-2}"'), 1)
        self.assertIn("A counted page is a slower page", run[:run.index('export AERIE_TEST_SLOW="${AERIE_TEST_SLOW:-2}"')][-300:])
        wf = self.read(".github", "workflows", "dashboard.yml")
        self.assertNotIn("AERIE_TEST_SLOW", wf.replace("AERIE_TEST_SLOW=2", "").replace("doubled", ""))
        self.assertEqual(wf.count("bash scripts/dashboard/test/run.sh"), 1)
        self.assertNotIn("first attempt failed", wf)


class Engines(unittest.TestCase):
    """A suite that opens no browser says so and runs once: three runs of it
    ask the same question of the same code three times over."""
    OPENS = re.compile(r"\blaunch\(|\bnewPage\(")
    SAYS = re.compile(r"^// engines: chromium: it opens no browser", re.M)
    CARRIES = re.compile(r"""(?:from|import)\s*\(?\s*['"]\./([\w-]+\.mjs)['"]""")

    def text(self, name):
        with open(os.path.join(HERE, "..", "test", name), encoding="utf-8") as f:
            return f.read()

    def test_a_suite_is_run_again_in_the_engines_it_failed_in_and_no_other(self):
        helpers = SRC[SRC.index("failed_engines_file() {"):SRC.index("run_workers() {")]
        helpers = helpers[:helpers.rindex("}\n") + 2]
        run_file = SRC[SRC.index("run_file() {"):SRC.index("run_engine() {")]
        run_file = run_file[:run_file.rindex("\n}\n") + 3]
        script = ('S=$(mktemp -d); ENGINES="chromium firefox webkit "; log() { :; }; suite_takes() { return 0; }\n'
                  'run_engine() { echo "$(basename "$1") $2 $3"; [ "$2" != webkit ] || [ -n "$FIXED" ]; }\n'
                  + helpers + run_file +
                  'run_file /x/uniform.mjs; echo "rc=$?"\nFIXED=1 run_file /x/uniform.mjs again; echo "rc=$?"\n'
                  'run_file /x/never.mjs again\nAERIE_TEST_RERUN_ENGINES="firefox " run_file /x/never.mjs again\n')
        out = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True).stdout.splitlines()
        self.assertEqual(out, ["uniform.mjs chromium ", "uniform.mjs firefox ", "uniform.mjs webkit ", "rc=1",
                               "uniform.mjs webkit again", "rc=0",
                               # none on record: every engine, as a suite that never finished takes
                               "never.mjs chromium again", "never.mjs firefox again", "never.mjs webkit again",
                               # a worker's rerun is told its engines by the run that saw it fail
                               "never.mjs firefox again"])
        self.assertEqual(SRC.count('AERIE_TEST_RERUN_ENGINES="$(AERIE_TEST_QUEUE="$S/queue" failed_engines'), 2)

    def test_a_suite_runs_in_every_engine_unless_it_opens_none(self):
        for name in sorted(os.listdir(os.path.join(HERE, "..", "test"))):
            if not name.endswith(".mjs") or name == "lib.mjs" or name.startswith("lab-"):
                continue
            mine = self.text(name)
            # A suite that only carries another on (uniform's parts) is read with it.
            whole = mine + "".join(self.text(m) for m in self.CARRIES.findall(mine) if m != "lib.mjs")
            said = bool(self.SAYS.search("\n".join(mine.splitlines()[:40])))
            opens = bool(self.OPENS.search(whole))
            self.assertNotEqual(said, opens, f"{name}: " + ("says it opens no browser, and opens one" if said else "opens no browser: say so at its head"))


class Sections(unittest.TestCase):
    """A suite is a run of parts, and one that throws is one failure, not
    the end of the file: a wait that ran out ended the suite
    there with no total, and everything after it went unrun and unsaid."""

    TESTS = os.path.join(HERE, "..", "test")

    def test_the_helper_says_the_part_and_where_and_counts_one_failure(self):
        with open(os.path.join(self.TESTS, "lib.mjs"), encoding="utf-8") as f:
            lib = f.read()
        at = lib.index("export const section = async (name, fn) => {")
        body = lib[at:lib.index("\n};\n", at)]
        self.assertIn("try { await fn(); }", body)
        self.assertIn("console.log(`FAIL  ${name}: this part stopped", body)
        self.assertIn("fail++;", body)
        self.assertNotIn("throw", body, "it carries on: the next part still runs")

    def test_no_suite_keeps_a_bare_block_a_throw_would_end_the_file_in(self):
        left = []
        for name in sorted(os.listdir(self.TESTS)):
            # The lab's suites run against real services and are not in a
            # gate; templates is as it was; codemap-parsers holds other
            # languages' source in its strings, a brace at a line's start
            # among it (a C function's body was wrapped as a part once).
            if not name.endswith(".mjs") or name.startswith(("lab-", "_")) \
                    or name in ("lib.mjs", "surface.mjs", "templates.mjs", "codemap-parsers.mjs"):
                continue
            with open(os.path.join(self.TESTS, name), encoding="utf-8") as f:
                lines = f.read().split("\n")
            if any(line == "{" for line in lines):
                left.append(name)
            wrapped = sum(1 for line in lines if line.startswith("await section("))
            closed = sum(1 for line in lines if line == "});")
            self.assertGreaterEqual(closed, wrapped, name)
            if wrapped:
                self.assertRegex("\n".join(lines), r"import \{[^}]*\bsection\b[^}]*\} from './lib.mjs';", name)
        self.assertEqual(left, [])


if __name__ == "__main__":
    unittest.main()
