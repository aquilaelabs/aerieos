"""aerie tests on a space's test node, the command's half (run-job.py): from a
session it asks, sending the suites' names and no command, and follows the
job the Allow queued; a person's own run is queued as it was."""
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.normpath(os.path.join(HERE, "..", "..", "lib"))
RUN = ["", "web", "test", "n1", "7200", "env", "AERIE_TEST_WORKERS=4", "AERIE_TEST_TIMING=1", "bash",
       "scripts/dashboard/test/run.sh", "--engine", "firefox", "cards"]
STAND = """
    import json, sys
    def request(path, body=None, auth=""):
        return 200, call(path, body, auth=auth)
    def call(path, body=None, auth=""):
        if body: print("SENT", json.dumps(body))
        if path == "/api/v1/nodes": return {"nodes": [{"id": "n1", "name": "big"}]}
        if path == "/api/phone": return ANSWER
        if path.startswith("/api/v1/jobs?id="): return {"state": "succeeded", "log": "ran\\n"}
        if path.startswith("/api/v1/jobs?"): return {"jobs": []}
        if body["action"] == "tests": return {"ok": True, "id": 5, "to": "Ana", "node": "big"}
        return {"job": "j1", "node": "n1", "snapshot": "sha256:" + "a" * 64, "files": 3}
"""


class TheCommand(unittest.TestCase):
    def go(self, session=True, answer='{"state": "done", "out": "j7", "code": 0}'):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "bbapi.py"), "w", encoding="utf-8") as f:
                f.write(textwrap.dedent(STAND).replace("ANSWER", answer))
            # run-job.py's own folder is first on its path, so it is run from here.
            code = (f"import sys, runpy; sys.path.insert(0, {LIB!r}); sys.path.insert(0, {d!r}); import syncwait; "
                    f"syncwait.up = lambda *a: True; sys.argv = ['run-job.py'] + {RUN!r}; "
                    f"exec(compile(open({os.path.join(LIB, 'run-job.py')!r}).read(), 'run-job.py', 'exec'), {{'__name__': '__main__'}})")
            env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "AERIE_AGENT")}
            env |= {"AERIE_RUN_SUITES": "1"} | ({"AERIE_AGENT": "claude"} if session else {})
            return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=30)

    def test_a_session_asks_with_the_suites_names_and_follows_the_job_allowed(self):
        r = self.go()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('"action": "tests", "project": "web", "suites": ["cards"], "engines": ["firefox"], "workers": 4, "coverage": false', r.stdout)
        self.assertNotIn("argv", r.stdout)
        self.assertIn("ask #5 is with Ana", r.stdout)
        self.assertIn("j7 succeeded", r.stdout)

    def test_a_no_and_a_run_that_would_not_start_end_it_with_why(self):
        r = self.go(answer='{"state": "denied"}')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("was not allowed", r.stdout + r.stderr)
        r = self.go(answer='{"state": "done", "out": "no room there", "code": 1}')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no room there", r.stderr)

    def test_a_persons_own_run_is_queued_as_it_was(self):
        r = self.go(session=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('"action": "run"', r.stdout)
        self.assertIn("j1 queued on big: snapshot aaaaaaaaaaaa, 3 files", r.stdout)


if __name__ == "__main__":
    unittest.main()
