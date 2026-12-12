"""Whose software the Library installs and whose account a coding agent
runs on, each said once where a person reads it: a line at the foot of the
Library page, drawn under the shelves and under a list alike, and a
sentence of the coding agents' doc where it covers signing in."""
import re
import unittest
from pathlib import Path

DASH = Path(__file__).resolve().parent.parent
ROOT = DASH.parent.parent
NOTE = ("Entries install other makers' software from each maker's own source, "
        "and are not affiliated with or endorsed by those makers.")
SIGNIN = ("Each person signs in to a coding agent with their own account, "
          "since a vendor's subscription terms usually cover one person.")


class Said(unittest.TestCase):
    def test_the_library_says_once_whose_software_its_entries_are(self):
        page = (DASH / "tab-library.js").read_text(encoding="utf-8")
        self.assertEqual(page.count(NOTE), 1)
        self.assertIn(f'<div class="hint libmakers">{NOTE}</div>', page)
        # A line (the words rule): one sentence, about twenty-five words.
        self.assertLessEqual(len(NOTE.split()), 25)
        self.assertEqual(NOTE.count(". "), 0)
        # Drawn once, after whichever of the shelves, a list or its
        # placeholder the page shows, inside the band they share.
        self.assertEqual(page.count("libMakersNote()"), 2)
        self.assertRegex(page, r"libList\(may\) : libShelves\(may\)\}\$\{libMakersNote\(\)\}</div>")
        self.assertIn("'libMakersNote'", (DASH / "test" / "surface.mjs").read_text(encoding="utf-8"))

    def test_the_agents_doc_says_each_person_signs_in_with_their_own_account(self):
        doc = re.sub(r"\s+", " ", (ROOT / "docs" / "agents.md").read_text(encoding="utf-8"))
        self.assertEqual(doc.count(SIGNIN), 1)
        self.assertIn("**Your sign-in on that node.**", doc.split(SIGNIN)[0][-200:])


if __name__ == "__main__":
    unittest.main()
