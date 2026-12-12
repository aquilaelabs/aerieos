"""What AerieOS reads from a space's repository is in one list
(scripts/lib/repofiles.py), each file under .aerie/ with the place it was
read from before still read after it, and a release rule is held only
where the repository asks for it."""
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.abspath(os.path.join(HERE, "..", "..", "lib"))
if LIB not in sys.path:
    sys.path.append(LIB)
import repofiles  # noqa: E402

ROOT = Path(HERE).resolve().parents[2]


class Places(unittest.TestCase):
    def tree(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, d, True)
        return d

    def test_each_is_under_the_one_folder_first(self):
        for name, places in repofiles.FILES.items():
            self.assertTrue(places[0].startswith(repofiles.HOME + "/"), name)
            self.assertEqual(len(places), len(set(places)), name)

    def test_the_new_place_is_read_first_and_the_old_one_still(self):
        d = self.tree()
        self.assertIsNone(repofiles.find(d, "version-stamp"))
        self.assertEqual(repofiles.rel(d, "discord"), ".aerie/discord.yml", "where a new one is written")
        (d / "tools").mkdir()
        (d / "tools" / "version-stamp").write_text("#!/bin/sh\n")
        (d / "deploy").mkdir()
        (d / "deploy" / "discord.yml").write_text("roles: []\n")
        (d / ".release-files").write_text("a.zip\n")
        self.assertEqual((repofiles.rel(d, "version-stamp"), repofiles.rel(d, "discord"), repofiles.rel(d, "release-files")),
                         ("tools/version-stamp", "deploy/discord.yml", ".release-files"), "a repository that has not moved its files is read where they are")
        (d / ".aerie").mkdir()
        (d / ".aerie" / "version-stamp").write_text("#!/bin/sh\n")
        self.assertEqual(repofiles.rel(d, "version-stamp"), ".aerie/version-stamp", "and once it has, the new place wins")

    def test_a_release_rule_is_asked_for_by_name_with_its_path(self):
        d = self.tree()
        self.assertEqual(repofiles.release_rules(d), {})
        (d / ".aerie").mkdir()
        (d / ".aerie" / "release.json").write_text('{"upgrade_snapshots": "kept/snaps/", "rehearsal": ".github/workflows/dry.yml", '
                                                   '"catalog_floor": "/etc/passwd", "something_else": "x", "note": 3}')
        self.assertEqual(repofiles.release_rules(d), {"upgrade_snapshots": "kept/snaps", "rehearsal": ".github/workflows/dry.yml"},
                         "the rules it names, a path inside the repository each; nothing else is read")
        for bad in ("not json", "[]", '{"rehearsal": "../outside.yml"}', '{"rehearsal": "a/../../b.yml"}'):
            (d / ".aerie" / "release.json").write_text(bad)
            self.assertEqual(repofiles.release_rules(d), {}, bad)

    def test_aerieos_own_tree_asks_for_its_three_and_each_path_is_there(self):
        rules = repofiles.release_rules(ROOT)
        self.assertEqual(sorted(rules), sorted(repofiles.RULES))
        for rule, path in rules.items():
            self.assertTrue((ROOT / path).exists(), f"{rule}: {path}")

    def test_no_other_module_spells_a_place_of_its_own(self):
        """A reader takes a file's place from the list: the old places are
        named in the list, in the reader of a tag (git show, which cannot
        look in a tree) and nowhere else in the dashboard's or the
        command's code."""
        old = {"tools/version-stamp": ("version.py",), ".release-files": ("releasefiles.py",), "deploy/discord.yml": ()}
        found = {}
        for folder in (ROOT / "scripts" / "dashboard", ROOT / "scripts" / "lib"):
            for f in sorted(folder.glob("*.py")):
                if f.name == "repofiles.py":
                    continue
                code = "\n".join(ln for ln in f.read_text(encoding="utf-8").splitlines() if not ln.lstrip().startswith("#"))
                for place, allowed in old.items():
                    if re.search(r"""["'/]""" + re.escape(place) + r"""["']""", code) and f.name not in allowed:
                        found.setdefault(place, []).append(f.name)
        self.assertEqual(found, {})


if __name__ == "__main__":
    unittest.main()
