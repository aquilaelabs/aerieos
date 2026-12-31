"""The harness remembers its flakes, and the pre-push gate fails on one
(recorded and counted, a gate
fails on a flake in a suite it ran, a release's tag still counts it as
passed).

A suite that failed in a whole run and passed when run again was named in
the terminal and forgotten; tests-verdict dropped it from what went wrong
and the harness exited 0, so the same ten suites flaked for weeks with no
count of which or why."""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import product  # noqa: E402  (the names table's reader, in the library)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
LIB = os.path.join(ROOT, "scripts", "lib")
spec = importlib.util.spec_from_file_location("flakes_under_test", os.path.join(LIB, "flakes.py"))
flakes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(flakes)

WORKER = """[dashboard-test] == cards.mjs ==
PASS  the card draws
FAIL  the back of the card opens on a press (still the front after 20000ms)
FAIL  ...and closes again
3 passed, 2 failed
[dashboard-test] == nodes.mjs ==
PASS  a node enrolls
12 passed, 0 failed
[dashboard-test] == devapp.mjs ==
FAIL  the instance comes up (state: starting)
"""
AGAIN = """[dashboard-test] == cards.mjs again ==
FAIL  a different check, in the rerun's own log
PASS  the card draws
"""
RUN = """[dashboard-test] workers: 477 passed, 3 failed across 8 workers, 49 suites; failed in the run: cards devapp
[dashboard-test] WARN: flaky: cards.mjs devapp.mjs failed in the whole run and passed again alone
[dashboard-test] took: 14m21s wall
"""


class Record(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.file = os.path.join(self.d, ".bb-map", "flakes.tsv")
        self.logs = []
        for name, body in (("worker-1.log", WORKER), ("again-1.log", AGAIN)):
            p = os.path.join(self.d, name)
            with open(p, "w") as f:
                f.write(body)
            self.logs.append(p)

    def test_a_suite_run_in_each_engine_is_read_by_its_name(self):
        # Each engine's part under a banner of its own: the check that
        # failed is found under the suite's name, the engine named in it.
        p = os.path.join(self.d, "engines.log")
        with open(p, "w") as f:
            f.write("[dashboard-test] == usb.mjs [chromium] ==\nPASS  Give to a VM queues it\n"
                    "[dashboard-test] == usb.mjs [firefox] ==\nFAIL  [firefox] Give to a VM queues it (undefined)\n"
                    f"{product.said} == usb.mjs [webkit] again ==\nFAIL  a rerun's own\n")
        self.assertEqual(flakes.first_fails([p]), {"usb": "[firefox] Give to a VM queues it (undefined)"})

    def test_a_flake_is_a_line_with_the_first_check_that_failed_in_the_run(self):
        rows = flakes.record(self.file, ["cards.mjs", "devapp.mjs"], 8, "14.6", self.logs, now=1794700000)
        self.assertEqual(len(rows), 2)
        got = flakes.read(self.file)
        self.assertEqual(got[0], (1794700000, "cards", "8", "14.6",
                                  "the back of the card opens on a press (still the front after 20000ms)"))
        # The run's failure, never the rerun's: the rerun passed, or it would not be a flake.
        self.assertNotIn("different check", got[0][4])
        self.assertEqual(got[1][1:], ("devapp", "8", "14.6", "the instance comes up (state: starting)"))

    def test_what_it_waited_for_is_kept_and_said_on_its_bug(self):
        # The [wait] line under the first FAIL, or the error a
        # suite stopped on, kept with the line; the bug that names the suite
        # found; and the note said from the last sighting.
        p = os.path.join(self.d, "worker-2.log")
        with open(p, "w") as f:
            f.write("[dashboard-test] == uniform-b.mjs ==\nFAIL  every view's first band starts at one height\n"
                    "[wait] timed out; the page at that moment: {\"tabs\":[]}\nPASS  next\n"
                    "[dashboard-test] == nodes.mjs ==\nPASS  a node enrolls\nnode:internal/process/promises:324\n"
                    "route.fulfill: Route is already handled!\n    at busyList (nodes.mjs:2708:17)\n")
        flakes.record(self.file, ["uniform-b.mjs", "nodes.mjs"], 8, "9.1", [p], now=1794700000)
        rows = flakes.read_causes(self.file)
        self.assertEqual(rows[0][4:], ("every view's first band starts at one height",
                                       '[wait] timed out; the page at that moment: {"tabs":[]}'))
        self.assertEqual(rows[1][4:], ("", "route.fulfill: Route is already handled! "
                                           "(after 1 checks passed, the last 'a node enrolls')"))
        self.assertEqual(flakes.read(self.file)[1], (1794700000, "nodes", "8", "9.1", ""), "read keeps its five")
        bugs = ["  [ ] B927  (low)  uniform-b's 'every view's first band starts at one height' finds ...",
                "  [ ] B924  (low)  test/nodes.mjs stops in busyList with 'route.fulfill ...",
                "  [ ] B930  (low)  uniform-bar.mjs is another suite",
                "  [x] B931  (low)  test/nodes.mjs, a closed one",
                "  [ ] B914  (low)  A stale mount's reason ends mid-word: the agent's message is longer",
                "  [ ] B905  (low)  aerie map suites lists agent.mjs, design.mjs and three unit tests"]
        self.assertEqual(flakes.bug_for("uniform-b", bugs), "B927")
        self.assertEqual(flakes.bug_for("nodes.mjs", bugs), "B924")
        self.assertEqual(flakes.bug_for("uniform", bugs), "", "a name inside another suite's is not it")
        self.assertEqual(flakes.bug_for("agent", bugs), "", "a common word in a sentence is not the suite")
        said = flakes.said(rows, "nodes", "35117c1")
        self.assertIn("flaked again in a gate at 35117c1 (8 workers, load 9.1), 1 sightings on record", said)
        self.assertIn("it stopped with no check failed: route.fulfill: Route is already handled! "
                      "(after 1 checks passed, the last 'a node enrolls'); passed when run again alone", said)
        self.assertIn("it failed 'every view's first band starts at one height', having waited: [wait] timed out",
                      flakes.said(rows, "uniform-b"))
        self.assertEqual(flakes.said(rows, "cards"), "")

    def test_no_flake_is_on_record_with_nothing_of_how_it_failed(self):
        # A part with no FAIL line and no error the reader knows by shape
        # says the last line it printed; a part that ended with every check
        # passed (an engine before the one that failed) says nothing.
        p = os.path.join(self.d, "worker-3.log")
        with open(p, "w") as f:
            f.write("[dashboard-test] == keys.mjs [chromium] ==\nPASS  a key is listed\n1 passed, 0 failed\n"
                    "[dashboard-test] == keys.mjs [firefox] ==\nPASS  a key is listed\n"
                    "the browser went away with nothing said\n\n"
                    "[dashboard-test] == veil.mjs ==\nelementHandle.click: Target closed\n"
                    "[dashboard-test] == sessions.mjs ==\nPASS  one\n"
                    f"{product.said} ERROR: sessions.mjs took longer than its limit and was ended\n"
                    "[dashboard-test] == home.mjs ==\nPASS  one\n1 passed, 0 failed\n")
        got = flakes.fails_and_causes([p])
        self.assertEqual(got["keys"], ("", "its last line: the browser went away with nothing said"))
        self.assertEqual(got["veil"], ("", "elementHandle.click: Target closed (before its first check)"))
        self.assertIn("ERROR: sessions.mjs took longer than its limit", got["sessions"][1])
        self.assertIn("(after 1 checks passed, the last 'one')", got["sessions"][1])
        self.assertNotIn("home", got)
        flakes.record(self.file, ["keys.mjs"], 8, "9.1", [p], now=1794700000)
        self.assertIn("it stopped with no check failed: its last line: the browser went away",
                      flakes.said(flakes.read_causes(self.file), "keys"))
        self.assertIn("the run's log kept nothing of how it failed",
                      flakes.said([(1794700000, "x", "8", "1", "", "")], "x"))

    def test_an_error_line_checks_went_on_passing_after_is_not_the_stop(self):
        # A suite that checks a refusal prints the refused verb's own ERROR
        # line in every run. From the first engine's clean part it was on
        # record as the stop of a suite that failed in another engine, with
        # that part's count of checks (wiki: "no page called 'Faq'", 21 times).
        p = os.path.join(self.d, "worker-4.log")
        said = f"{product.said} ERROR: no page called 'Faq' in alpha's wiki\n"
        with open(p, "w") as f:
            f.write("[dashboard-test] == wiki.mjs [chromium] ==\nPASS  one\n" + said + "PASS  held, not written\n2 passed, 0 failed\n"
                    "[dashboard-test] == wiki.mjs [firefox] ==\nPASS  [firefox] one\n" + said + "PASS  [firefox] held, not written\n"
                    "page.click: Timeout 30000ms exceeded.\n"
                    "[dashboard-test] == pending.mjs ==\nPASS  one\n" + said + "PASS  two\n2 passed, 0 failed\n"
                    "[dashboard-test] == slow.mjs ==\nPASS  one\n1 passed, 0 failed\n"
                    f"{product.said} ERROR: slow.mjs took longer than its limit and was ended\n"
                    "[dashboard-test] == verb.mjs ==\nPASS  one\n" + said)
        got = flakes.fails_and_causes([p])
        self.assertEqual(got["wiki"], ("", "page.click: Timeout 30000ms exceeded. "
                                           "(after 2 checks passed, the last '[firefox] held, not written')"))
        self.assertNotIn("pending", got, "every check passed: it stopped on nothing")
        self.assertIn("took longer than its limit", got["slow"][1], "a stop after the total is a stop still")
        self.assertIn("no page called 'Faq'", got["verb"][1], "the last thing a part said, with no check after it, is its stop")
        self.assertIn("(after 1 checks passed, the last 'one')", got["verb"][1])

    def test_the_load_on_record_is_the_one_the_workers_ran_under(self):
        # Measured as the workers end, before the reruns, and handed to the
        # record: read at the end of the run it was the load of a machine
        # the run had left.
        with open(os.path.join(ROOT, "scripts", "dashboard", "test", "run.sh"), encoding="utf-8") as f:
            src = f.read()
        measured = src.index('run_load="$(awk')
        reruns = src.index("local again_failed=()")
        recorded = src.index('FLAKE_LOAD="$run_load" flakes_record "$n" "${logs[*]}" "${flaky[@]}"')
        self.assertLess(measured, reruns)
        self.assertLess(reruns, recorded)
        self.assertIn('--load "${FLAKE_LOAD:-$(cut', src)
        with open(os.path.join(self.d, "load.samples"), "w") as f:
            f.write("14.0\n16.5\n15.1\n")
        awk = src[measured:].split("$(", 1)[1].split(' "$S/load.samples"', 1)[0]
        out = subprocess.run(["bash", "-c", f'{awk} "$1"', "bash", os.path.join(self.d, "load.samples")],
                             capture_output=True, text=True, check=True).stdout
        self.assertEqual(out, "15.20")

    def test_one_with_no_log_to_read_is_still_recorded_and_a_name_that_is_not_one_is_not(self):
        flakes.record(self.file, ["sessions.mjs", "../../etc/passwd\tx"], 1, "0.4", [], now=1794700000)
        self.assertEqual(flakes.read(self.file), [(1794700000, "sessions", "1", "0.4", "")])
        self.assertEqual(flakes.record(self.file, [], 8, "1", self.logs), [])

    def test_they_are_counted_over_the_days_asked_the_most_often_first(self):
        day = 86400
        now = 1794700000
        flakes.record(self.file, ["cards.mjs"], 16, "40", self.logs, now=now - 40 * day)
        flakes.record(self.file, ["cards.mjs", "devapp.mjs"], 16, "45", self.logs, now=now - 3 * day)
        flakes.record(self.file, ["devapp.mjs"], 10, "14", [], now=now - 1 * day)
        flakes.record(self.file, ["devapp.mjs"], 10, "14", self.logs, now=now)
        got = flakes.counted(flakes.read(self.file), days=30, now=now)
        self.assertEqual([(s, n) for s, n, _at, _said in got], [("devapp", 3), ("cards", 1)])
        self.assertEqual(got[0][2:], (now, "the instance comes up (state: starting)"))
        self.assertEqual([(s, n) for s, n, _a, _c in flakes.counted(flakes.read(self.file), days=60, now=now)],
                         [("devapp", 3), ("cards", 2)])
        self.assertEqual(flakes.counted(flakes.read(os.path.join(self.d, "none.tsv")), now=now), [])

    def test_a_runs_log_says_which_were_flaky(self):
        self.assertEqual(flakes.of_log(RUN), ["cards", "devapp"])
        self.assertEqual(flakes.of_log("all 49 suites passed\n"), [])
        # The gate's own sentence about a flake is not read back as another.
        self.assertEqual(flakes.of_log("  FAIL  flaky in this gate: cards. Each failed in the run and passed when run again\n"), [])

    def test_the_verbs(self):
        run = lambda *a: subprocess.run([sys.executable, os.path.join(LIB, "flakes.py"), *a], capture_output=True, text=True, check=False)
        r = run("record", "--file", self.file, "--workers", "8", "--load", "12.5", "--logs", *self.logs, "--suites", "cards.mjs", "devapp.mjs")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run("list", "--file", self.file)
        self.assertIn("cards", r.stdout)
        self.assertIn("1x", r.stdout)
        self.assertIn("the back of the card opens", r.stdout)
        self.assertIn("no suite has been flaky", run("list", "--file", os.path.join(self.d, "none.tsv")).stdout)
        log = os.path.join(self.d, "run.log")
        with open(log, "w") as f:
            f.write(RUN)
        self.assertEqual(run("of-log", log).stdout.strip(), "cards devapp")


class Wired(unittest.TestCase):
    def read(self, *rel):
        with open(os.path.join(ROOT, *rel), encoding="utf-8") as f:
            return f.read()

    def test_the_harness_records_each_flake_it_names_on_both_its_paths(self):
        src = self.read("scripts", "dashboard", "test", "run.sh")
        self.assertEqual(src.count('warn "flaky: ${flaky[*]} failed in the whole run and passed again alone"'), 2)
        self.assertIn('flakes_record "$n" "${logs[*]}" "${flaky[@]}"', src)
        self.assertIn('flakes_record 1 "" "${flaky[@]}"', src)
        self.assertIn('--file "$(dirname "$SUITE_TIMES")/flakes.tsv"', src)
        # What the harness prints is what of_log reads.
        self.assertEqual(flakes.of_log("[dashboard-test] WARN: flaky: a.mjs failed in the whole run and passed again alone"), ["a"])

    def test_the_gate_fails_on_one_and_the_tags_gate_does_not_read_them(self):
        pre = self.read("scripts", "lib", "preflight.sh")
        at = pre.index('flk="$(python3 "$AERIE_LIB/flakes.py" of-log "$rl"')
        gate = pre[at:pre.index("    local c\n", at)]
        self.assertIn("rc=1", gate)
        self.assertIn("flaky in this gate", gate)
        for wf in ("dashboard.yml", "build-image.yml", "lint.yml"):
            self.assertNotIn("flakes.py", self.read(".github", "workflows", wf), wf)
        self.assertIn('python3 "$AERIE_LIB/flakes.py" list --file "${AERIE_REPO:-$PWD}/.bb-map/flakes.tsv"', self.read("scripts", "aerie"))

    def test_a_harness_change_fails_only_on_a_flake_the_change_itself_touches(self):
        # When every suite runs only because lib.mjs
        # or run.sh changed, a flake in a suite the change does not touch by
        # itself is recorded and named, and does not fail the gate.
        pre = self.read("scripts", "lib", "preflight.sh")
        self.assertIn("scripts/dashboard/test/lib.mjs|scripts/dashboard/test/run.sh) all_dash=1; harness=1 ;;", pre)
        self.assertIn('touched=("${suites[@]}")', pre)
        self.assertIn("harness_only=1", pre)
        at = pre.index('if [ -n "$flk" ] && [ -n "$harness_only" ]; then')
        block = pre[at:pre.index("    local c\n", at)]
        self.assertIn('case " ${touched[*]:-} " in *" $x "*) fk="$fk $x" ;; *) fo="$fo $x" ;; esac', block)
        self.assertIn("NOTE  flaky, recorded and not failed", block)
        self.assertIn('flk="${fk# }"', block)
        # server.py with nothing to place it by reaches every suite itself: strict.
        self.assertIn("|| { all_dash=1; whole=1; } ;;", pre)
        self.assertIn('if [ -n "$whole" ] || { [ -n "$all_dash" ] && [ -z "$harness" ]; }; then', pre)

    def test_the_count_is_read_on_the_machine_the_runs_were_on(self):
        # A session's verbs go to the controller unless they are named as
        # this machine's own; the record is beside the tree the harness ran
        # from, and the controller answered "unknown: aerie tests flakes".
        # ...and aerie tests bisect, which runs the harness here at each commit.
        line = next(x for x in self.read("scripts", "aerie").splitlines() if '"tests run"|' in x and '"tests flakes"' in x)
        for verb in ("tests flakes", "tests bisect", "tests root"):
            self.assertIn(f'"{verb}"', line, f"aerie {verb} runs here")


if __name__ == "__main__":
    unittest.main()
