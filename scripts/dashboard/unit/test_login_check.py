"""aerie login --check (scripts/lib/login-check.py) says every coding
agent's sign-in on this machine to the controller by one path, from what
each agent's row says: the table's first is reported with no agent named,
as it was before any other had a sign-in; an agent whose row says its
program must be here is signed out where it is not; and a plan no file
carries is asked of the program's status verb only when the controller
holds none."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

# The coding agents' packs a child process is handed: none comes with AerieOS.
FIXTURES = {"AERIE_TEST_AGENT_PACKS": os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "test", "agent-packs"))}

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.realpath(os.path.join(HERE, "..", "..", "lib"))
sys.path.insert(0, LIB)
import agentids  # noqa: E402

FIRST = agentids.first()
STUB = '''import json, os
def call(path, body=None):
    with open(os.environ["STUB_OUT"], "a") as f:
        f.write(json.dumps([path, body]) + "\\n")
    return {"plan": os.environ.get("STUB_PLAN", "")}
'''
RUN = ("import sys, runpy; sys.path[:0] = [sys.argv[1], sys.argv[2]]; sys.argv = sys.argv[3:]; "
       "runpy.run_path(sys.argv[0], run_name='__main__')")


class Check(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.home, self.bin, self.stub = (os.path.join(self.d, k) for k in ("home", "bin", "stub"))
        for p in (self.home, self.bin, self.stub):
            os.makedirs(p)
        with open(os.path.join(self.stub, "bbapi.py"), "w") as f:
            f.write(STUB)
        self.row = agentids.row(FIRST)
        self.flow = self.row["signin"]["flow"]

    def program(self, out):
        path = os.path.join(self.bin, self.row.get("command") or FIRST)
        with open(path, "w") as f:
            f.write("#!/bin/sh\ncat <<'X'\n" + out + "\nX\n")
        os.chmod(path, 0o755)

    def sign_in(self, email):
        """The files a sign-in leaves: what it is kept in, and the one
        that says who, which may be the same."""
        who = self.flow["who"]
        doc = email
        for key in reversed(who["email"]):
            doc = {key: doc}
        for rel, text in ((self.flow["kept"], "{}"), (who.get("file") or self.flow["kept"], json.dumps(doc))):
            path = os.path.join(self.home, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                f.write(text)

    def check(self, *args, plan=""):
        out = os.path.join(self.d, "said")
        if os.path.exists(out):
            os.remove(out)
        env = {**FIXTURES, "HOME": self.home, "PATH": self.bin + ":/usr/bin:/bin", "STUB_OUT": out, "STUB_PLAN": plan, "AERIE_NODE": "box", "AERIE_NODE_ID": "n1"}
        r = subprocess.run([sys.executable, "-c", RUN, self.stub, LIB, os.path.join(LIB, "login-check.py"), *args],
                           env=env, capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        said = []
        if os.path.exists(out):
            with open(out) as f:
                said = [json.loads(line)[1] for line in f]
        return said, r.stdout

    def test_the_first_agent_is_said_with_no_agent_named_and_its_plan_asked_once(self):
        self.program(json.dumps({self.row["launch"]["signed_in"]["plan"]: "max"}))
        self.sign_in("pat@example.com")
        said, out = self.check("--loud")
        mine = [b for b in said if "agent" not in b]
        self.assertEqual([(b["signed_in"], b.get("email"), b.get("plan")) for b in mine],
                         [(True, "pat@example.com", ""), (True, "pat@example.com", "max")])
        self.assertIn(f"{self.row['name']} signed in on box as pat@example.com · max", out)
        # The controller holds a plan already: the program is not asked.
        self.program("not json")
        said, out = self.check("--loud", plan="pro")
        self.assertEqual([(b["signed_in"], b.get("plan")) for b in said if "agent" not in b], [(True, "")])
        self.assertIn("· pro", out)

    def test_with_its_program_gone_it_is_signed_out_here(self):
        self.sign_in("pat@example.com")
        said, out = self.check("--loud")
        self.assertEqual([b["signed_in"] for b in said if "agent" not in b], [False])
        self.assertIn(f"{self.row['name']} is not signed in on box", out)
        self.assertIn(f"{self.row['product']}'s row", out)

    def test_every_other_agent_that_signs_in_is_said_by_its_id(self):
        said, out = self.check()
        named = sorted(b["agent"] for b in said if "agent" in b)
        want = sorted(r for r in agentids.ids() if r != FIRST and ((agentids.row(r).get("signin") or {}).get("flow")))
        self.assertEqual(named, want)
        self.assertTrue(all(b["signed_in"] is False and b["node"] == "n1" for b in said))
        self.assertEqual(out, "", "quiet unless asked to be loud")

    def test_the_loud_lines_are_about_the_agent_named(self):
        other = next(r for r in agentids.ids() if r != FIRST and ((agentids.row(r).get("signin") or {}).get("flow")))
        said, out = self.check("--loud", other)
        self.assertIn(f"{agentids.row(other)['name']} is not signed in on box", out)
        self.assertNotIn(self.row["name"] + " is not", out)


if __name__ == "__main__":
    unittest.main()
