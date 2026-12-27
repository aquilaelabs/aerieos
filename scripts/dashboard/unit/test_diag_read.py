"""The diagnostics a person downloads carry the controller's own logs, and
`aerie diag read FILE` reads such a file with nothing asked of a controller."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import logs  # noqa: E402

LIB = os.path.normpath(os.path.join(HERE, "..", "..", "lib"))
REPORT = {"at": 1797000000, "controller": {"version": "0.9.0-dev.1", "built": "then", "uptime": "1", "agent_shipped": "0.9.1",
                                             "bundle": "b", "git": "g"}, "errors": ["dashboard: boom"], "reports": []}


class Download(unittest.TestCase):
    def setUp(self):
        for name, to in (("diag_report", lambda: dict(REPORT)), ("audit", lambda *row: None), ("conversation_text", lambda rid: ""),
                         ("diag_log", self.log)):
            was = getattr(logs, name)
            setattr(logs, name, to)
            self.addCleanup(setattr, logs, name, was)
        self.asked = []

    def log(self, lines=0, stream=""):
        self.asked.append((stream, lines))
        if stream == "docker":
            return {"error": "there is no docker.log: this start has written none"}
        return {"file": f"{stream}.log", "lines": [f"{stream} one", "token=<redacted>"]}

    def test_the_logs_ride_beside_the_report(self):
        (name, data, kind), st = logs.download("diag", "user:a")
        self.assertEqual((st, kind), (200, "application/zip"))
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertEqual(sorted(z.namelist()), ["diagnostics.json", "logs/boot.log", "logs/dashboard.log"])
            self.assertEqual(z.read("logs/dashboard.log").decode(), "dashboard one\ntoken=<redacted>\n")
            self.assertEqual(json.loads(z.read("diagnostics.json"))["format"], logs.DIAG_FORMAT)
        self.assertEqual(self.asked, [(s, logs.DIAG_LOG_LINES) for s in logs.DIAG_LOGS], "each as aerie diag log reads it, redacted there")

    def test_each_nodes_agent_log_rides_too(self):
        said = []
        for name, to in (("node_logs", lambda who: said.append(who) or [("node 1", "agent: hello\npassword=hunter22\n"),
                                                                       ("node-2", "not read: the node is offline")]),
                         ("redact", lambda t: t.replace("hunter22", "<redacted>"))):
            was = getattr(logs, name)
            setattr(logs, name, to)
            self.addCleanup(setattr, logs, name, was)
        (_, data, _), st = logs.download("diag", "user:a")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertEqual([n for n in sorted(z.namelist()) if "node" in n], ["logs/node-node-1.log", "logs/node-node-2.log"])
            self.assertEqual(z.read("logs/node-node-1.log").decode(), "agent: hello\npassword=<redacted>\n")
            self.assertEqual(z.read("logs/node-node-2.log").decode(), "not read: the node is offline\n", "the reason, where one was not read")
        self.assertEqual(said, ["user:a"], "read as the person who pressed, whose job it is on the node")



class Read(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.f = os.path.join(self.d, "d.zip")
        with zipfile.ZipFile(self.f, "w") as z:
            z.writestr("diagnostics.json", json.dumps({"format": 1, **REPORT}))
            z.writestr("logs/dashboard.log", "one\nTwo fault here\nthree\n")

    def run_it(self, *args, **env):
        return subprocess.run([sys.executable, os.path.join(LIB, "diag.py"), *args], capture_output=True, text=True, check=False,
                              env={**os.environ, "AERIE_DIAG_FILE": self.f, "AERIE_DIAG_JSON": "0", "AERIE_AUTH_HEADER": "", **env})

    def test_the_report_prints_as_the_live_one_does(self):
        r = self.run_it()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("== controller ==\n  0.9.0-dev.1 built then, up 1", r.stdout)
        self.assertIn("== errors ==\n  dashboard: boom", r.stdout)
        self.assertIn("the times below are as they were then", r.stdout)
        self.assertNotIn("== log ==", r.stdout, "the log is asked for by name, as live")

    def test_a_section_and_json(self):
        r = self.run_it("errors", AERIE_DIAG_JSON="1")
        got = json.loads(r.stdout)
        self.assertEqual((got["kind"], got["errors"], "controller" in got), ("diag", ["dashboard: boom"], False))

    def test_the_log_its_last_lines_and_the_ones_holding_words(self):
        r = self.run_it("log", AERIE_DIAG_LINES="2")
        self.assertTrue(r.stdout.rstrip().endswith("Two fault here\nthree"), r.stdout)
        r = self.run_it("log", AERIE_DIAG_GREP="FAULT")
        self.assertIn("the lines holding 'FAULT': 1 lines\nTwo fault here", r.stdout)

    def test_what_it_does_not_hold_is_said(self):
        for args, env, said in ((("nodes",), {}, "no section nodes"), (("log",), {"AERIE_DIAG_STREAM": "boot"}, "no log called boot"),
                                (("log",), {"AERIE_DIAG_BOOT": "1"}, "an earlier start's log is not in it")):
            r = self.run_it(*args, **env)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn(said, r.stderr)

    def test_a_file_that_is_no_download(self):
        open(self.f, "w").write("not a zip")
        r = self.run_it()
        self.assertIn("could not be read as a diagnostics download", r.stderr)
        with zipfile.ZipFile(self.f, "w") as z:
            z.writestr("other.txt", "x")
        self.assertIn("holds no diagnostics.json", self.run_it().stderr)
        with zipfile.ZipFile(self.f, "w") as z:
            z.writestr("diagnostics.json", json.dumps({"format": 2}))
        self.assertIn("a newer AerieOS wrote it", self.run_it().stderr)


if __name__ == "__main__":
    unittest.main()
