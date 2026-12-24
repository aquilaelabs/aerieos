"""A section folded back into Unreleased keeps the categories' order: its
own categories that Unreleased lacked went after the ones logged since."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import changelog  # noqa: E402

TEXT = """# Changelog

## Unreleased

### Changed

- A later change

### Fixed

- A later fix

## 1.2.3: 2026-01-01

### Added

- A thing

### Removed

- A thing gone

### Fixed

- An early fix

### Upgrading

- Do this
"""


class Order(unittest.TestCase):
    def test_a_folded_section_reads_in_the_categories_order(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "CHANGELOG.md"), "w") as f:
                f.write(TEXT)
            self.assertTrue(changelog.unroll(d, "1.2.3"))
            gs = changelog.groups(d)
            self.assertEqual([g["name"] for g in gs], ["Added", "Changed", "Removed", "Fixed", "Upgrading"])
            fixed = next(g for g in gs if g["name"] == "Fixed")
            self.assertEqual([e["text"].strip() for e in fixed["entries"]], ["An early fix", "A later fix"])


if __name__ == "__main__":
    unittest.main()
