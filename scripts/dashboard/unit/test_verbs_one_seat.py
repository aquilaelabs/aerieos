"""aerie bug and aerie roadmap name the account behind a change the same
way in both trackers: a batch one opens is the other's too, and a change
made under the other verb is folded into it, never taken for somebody else's."""
import os
import re
import unittest

LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib")


class OneSeat(unittest.TestCase):
    def test_each_verb_configures_both_trackers_with_the_account(self):
        for name in ("bug-verbs.py", "roadmap-verbs.py"):
            with open(os.path.join(LIB, name), encoding="utf-8") as f:
                src = f.read()
            made = re.findall(r"^(_?\w+)\.configure\(write_json=write_json, state=_state(.*)\)$", src, re.M)
            self.assertEqual(sorted(m[0].lstrip("_") for m in made), ["bugs", "roadmap"], name)
            for mod, rest in made:
                self.assertIn("actor=lambda: dash.account_name(_state)", rest, f"{name}: {mod}")


if __name__ == "__main__":
    unittest.main()
