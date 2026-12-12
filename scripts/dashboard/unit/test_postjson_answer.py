"""The page's postJSON answers the decoded JSON, never a Response.

A script that drives the page and called .json() on what postJSON gave back
threw "json is not a function" in the step that read the answer. No script
of the lab or the harness does, unless it declares a postJSON of its own."""
import os
import re
import unittest
from pathlib import Path

ROOT = Path(os.path.abspath(__file__)).parents[3]
ASKED = re.compile(r"\(\s*await\s+postJSON\([^\n]*?\)\s*\)\s*\.json\(\)")
OWN = re.compile(r"\b(?:const|let|var|function)\s+postJSON\b")


class PostJsonAnswer(unittest.TestCase):
    def test_the_page_s_own_answers_json(self):
        src = (ROOT / "scripts" / "dashboard" / "page-state.js").read_text(encoding="utf-8")
        self.assertIn("function postJSON(path, body, opts = {}){", src)

    def test_no_script_reads_its_answer_as_a_response(self):
        bad = []
        for f in sorted([*(ROOT / "lab").rglob("*.mjs"), *(ROOT / "scripts" / "dashboard" / "test").glob("*.mjs"),
                         *(ROOT / "tools").glob("*.mjs")]):
            text = f.read_text(encoding="utf-8", errors="replace")
            if OWN.search(text):
                continue
            bad += [f"{f.relative_to(ROOT)}:{i}" for i, line in enumerate(text.splitlines(), 1) if ASKED.search(line)]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
