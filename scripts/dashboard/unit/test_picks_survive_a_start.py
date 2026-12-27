"""A person's kept model and effort are read after a start as they were saved.

The lists a pick is held to (prefs.MODELS, EFFORTS, USER_CHOICES, YOURS) are
read off the coding agents' rows, and on an install the rows come from the
packs it keeps, which are handed to agents.py part way through wire(). Built
before that, the lists are empty: every kept pick then reads as unset, a
session starts on the default model, and the next save of that person's
settings writes the record back without the picks. No agent ships with
AerieOS, so nothing fills the lists at import any more.

Two things are held: the lists follow the rows once prefs.retable() runs
with the packs readable (in a process of its own, as an install is: the
test runner is handed agent packs at import, an install is not), and wire()
calls it after the packs are handed over."""
import ast
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.normpath(os.path.join(HERE, ".."))
PACKS = os.path.normpath(os.path.join(DASH, "..", "..", "test", "agent-packs"))

AS_AN_INSTALL = r"""
import json, sys
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
import agents, prefs, toolpacks
out = {"at_import": [a.id for a in agents.rows()]}
prefs.retable()                      # as wire() did first: no pack readable yet
def kept():
    rows = []
    for i in ("claude", "codex"):
        with open(f"{sys.argv[2]}/{i}/bbtool.json", encoding="utf-8") as f:
            clean, _ = toolpacks.validate(json.load(f), official=True)
        rows.append((i, i, clean["pack_agent"]))
    return tuple(rows)
agents.pack_source = kept            # give(agents, pack_source=...)
pick = {"model": agents.SPACE_MODELS[0], "effort": agents.SPACE_EFFORTS[0], "codex_model": agents.MODELS["codex"][0]}
out["pick"] = pick
out["before"] = {k: prefs._clean_user(pick).get(k, "") for k in pick}
prefs.retable()
out["after"] = {k: prefs._clean_user(pick).get(k, "") for k in pick}
out["yours"] = sorted(prefs.YOURS)
print(json.dumps(out))
"""


class Picks(unittest.TestCase):
    def test_the_lists_follow_the_packs_once_read_again(self):
        env = {k: v for k, v in os.environ.items() if k != "AERIE_TEST_AGENT_PACKS"}
        p = subprocess.run([sys.executable, "-I", "-c", AS_AN_INSTALL, DASH, PACKS], env=env, capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(p.returncode, 0, p.stderr[-800:])
        got = json.loads(p.stdout.strip().splitlines()[-1])
        self.assertEqual(got["at_import"], [], "an install has no agent's row at import: none ships")
        self.assertEqual(set(got["before"].values()), {""}, "built before the packs are readable, every pick reads as unset (the fault this holds)")
        self.assertEqual(got["after"], got["pick"], "read again with the packs readable, each pick is kept as saved")
        self.assertIn("codex_model", got["yours"], "and another agent's pick is the person's own, not the space's")

    def test_wire_reads_them_again_after_the_packs_are_handed_over(self):
        with open(os.path.join(DASH, "server.py"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        wire = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "wire")
        handed, read_again = 0, []
        for n in ast.walk(wire):
            if not isinstance(n, ast.Call):
                continue
            if isinstance(n.func, ast.Name) and n.func.id == "give" and n.args and isinstance(n.args[0], ast.Name) \
                    and n.args[0].id == "agents" and any(k.arg == "pack_source" for k in n.keywords):
                handed = n.lineno
            if isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) \
                    and (n.func.value.id, n.func.attr) == ("prefs", "retable"):
                read_again.append(n.lineno)
        self.assertTrue(handed, "wire() hands the kept packs' agents to agents.py")
        self.assertTrue(any(line > handed for line in read_again),
                        f"prefs.retable() is called after the packs are handed over (handed at line {handed}, read again at {read_again})")


if __name__ == "__main__":
    unittest.main()
