"""The Agents may dials are written once, in prefs.DIALS: the briefing's
line, `aerie settings`, the refusals' words, the space's dialog and the
Permissions view all say a dial by the name that table gives it. Three
hand-kept lists used to say them, and a dial added to one was missing from
what a session was told."""
import ast
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.join(HERE, "..")
sys.path.insert(0, DASH)
import prefs  # noqa: E402
import preamble  # noqa: E402


def read(*rel):
    with open(os.path.join(DASH, *rel), encoding="utf-8") as f:
        return f.read()


class TheDialsOnce(unittest.TestCase):
    def test_the_table_is_whole(self):
        keys = [k for k, _l, _d, _v in prefs.DIALS]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual([k[5:] for k in keys if k.startswith("gate.")], list(prefs.GATE_KINDS), "every notebook gate, in its order")
        labels = [label for _k, label, _d, _v in prefs.DIALS]
        self.assertEqual(len(labels), len(set(labels)))
        for key, _label, dflt, verb in prefs.DIALS:
            self.assertIn(dflt, prefs.GATE_MODES, key)
            self.assertTrue(verb.startswith("aerie "), key)
        self.assertTrue(set(prefs.WORK_DIALS) <= set(keys))

    def test_a_record_reads_as_each_dial_stands(self):
        rec = {"gate": {"roadmap": "ask", "wiki": "hidden"}, "devbuild": "auto", "makevms": ""}
        got = {key: value for _label, value, key in prefs.dials_of(rec)}
        self.assertEqual((got["gate.roadmap"], got["gate.wiki"], got["gate.bugs"], got["devbuild"], got["makevms"], got["release"]),
                         ("ask", "hidden", "auto", "auto", "deny", "ask"))
        self.assertEqual([key for _l, _v, key in prefs.dials_of(rec, work=True)], [k for k, *_ in prefs.DIALS if k in prefs.WORK_DIALS])
        self.assertEqual(len(prefs.dials_of(None)), len(prefs.DIALS))

    def test_the_briefing_says_every_dial_by_the_tables_name(self):
        class Prefs:
            DIALS, WORK_DIALS, dials_of = prefs.DIALS, prefs.WORK_DIALS, staticmethod(prefs.dials_of)

            @staticmethod
            def get(_project):
                return {"gate": {"design": "ask"}, "kube": "auto"}
        was = preamble.prefs_mod, preamble.version_policy, preamble.is_work
        preamble.prefs_mod, preamble.version_policy, preamble.is_work = Prefs, None, lambda _p: False
        try:
            line = preamble.dials_line("alpha")
        finally:
            preamble.prefs_mod, preamble.version_policy, preamble.is_work = was
        for key, label, dflt, _verb in prefs.DIALS:
            want = {"gate.design": "ask", "kube": "auto"}.get(key, dflt)
            self.assertIn(f"{label} {want}", line, key)
        self.assertFalse(hasattr(preamble, "DIALS"), "the briefing keeps no list of its own")

    def test_aerie_settings_keeps_no_list_of_its_own(self):
        with open(os.path.join(DASH, "..", "lib", "settings-verbs.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn("prefs.dials_of(rec)", src)
        for _key, label, _d, _v in prefs.DIALS:
            self.assertNotIn(f'"{label}"', src, label)

    def test_the_refusals_table_names_each_dial_as_the_table_does(self):
        tree = ast.parse(read("server.py"))
        said = next(ast.literal_eval(n.value) for n in tree.body
                    if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "DIALS" for t in n.targets))
        for key, (_does, named) in said.items():
            self.assertEqual(named, prefs.dial_label(key), key)

    def test_the_spaces_dialog_and_the_permissions_view_use_the_same_names(self):
        page = read("page-projsettings.js") + read("nb-permissions.js")
        missing = [label for _k, label, _d, _v in prefs.DIALS if f'"{label}"' not in page]
        self.assertEqual(missing, [], "a dial the page does not draw by the table's name")
        # ...and the dialog's rows name no dial the table does not have.
        drawn = set(re.findall(r'rnGate\("rnGate\w+", "([^"]+)"', read("page-projsettings.js")))
        self.assertGreater(len(drawn), 10)
        # Who may move the version is the version module's policy, drawn with them.
        self.assertEqual(sorted(drawn - {label for _k, label, _d, _v in prefs.DIALS}), ["Move the version"])


if __name__ == "__main__":
    unittest.main()
