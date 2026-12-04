"""aerie settings show (scripts/lib/settings-verbs.py): every Agents may dial
is on the list a session reads, the signing ones included, each as
the project has it or at its default."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.join(HERE, "..")
LIB = os.path.join(HERE, "..", "..", "lib")


class Show(unittest.TestCase):
    def run_show(self, project_prefs, **env):
        state = tempfile.mkdtemp()
        with open(os.path.join(state, "claude-prefs.json"), "w") as f:
            json.dump({"projects": {"app": project_prefs}}, f)
        p = subprocess.run([sys.executable, os.path.join(LIB, "settings-verbs.py"), "show", DASH, "app"],
                           env=dict(os.environ, DASHBOARD_STATE=state, PYTHONPATH=LIB, **env),
                           capture_output=True, text=True, check=False)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def test_the_signing_dials_are_listed_at_their_defaults(self):
        out = self.run_show({})
        self.assertRegex(out, r"Agents may: Sign a build\s+ask")
        self.assertRegex(out, r"Agents may: Manage signing keys\s+ask")

    def test_and_as_a_project_sets_them(self):
        out = self.run_show({"sign": "auto", "keys": "deny"})
        self.assertRegex(out, r"Agents may: Sign a build\s+auto")
        self.assertRegex(out, r"Agents may: Manage signing keys\s+deny")


class AsData(unittest.TestCase):
    """aerie settings --json is a document with a format number and the
    fields the verb names, each of the type it says: never the stored record
    as it happens to stand."""

    KINDS = {str: "string", bool: "boolean", int: "number", float: "number", list: "array", dict: "object"}

    def fields(self):
        src = open(os.path.join(LIB, "settings-verbs.py"), encoding="utf-8").read()
        import ast
        tree = ast.parse(src)
        return next(ast.literal_eval(n.value) for n in tree.body
                    if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "JSON_FIELDS" for t in n.targets))

    def test_it_says_its_format_and_only_the_fields_named_each_as_typed(self):
        doc = json.loads(Show.run_show(self, {"sign": "auto", "build": "make", "nodes": ["n_1"]}, AERIE_SETTINGS_JSON="1"))
        self.assertEqual((list(doc)[:2], doc["format"], doc["kind"], doc["project"]), (["format", "kind"], 1, "settings", "app"))
        fields = self.fields()
        named = {k.rstrip("?"): t for k, t in fields.items()}
        self.assertEqual(sorted(k for k in set(doc) - set(named) - {"format", "kind"} if not k.endswith(("_model", "_effort"))), [],
                         "a field printed that the verb does not name")
        self.assertEqual(sorted(k for k in fields if not k.endswith("?") and k not in doc), [], "a field named that is not printed")
        for k, v in doc.items():
            if k in named:
                self.assertEqual(self.KINDS[type(v)], named[k], k)
        self.assertEqual((doc["sign"], doc["build"], doc["nodes"], doc["gate"]["roadmap"]), ("auto", "make", ["n_1"], "auto"))

    def test_every_setting_the_record_holds_is_named_or_left_out_on_purpose(self):
        sys.path.insert(0, DASH)
        import prefs
        state = tempfile.mkdtemp()
        prefs.configure(state=state, write_json=lambda *a, **k: None)
        stored = set(prefs.get("app"))
        self.assertEqual(sorted(stored - {k.rstrip("?") for k in self.fields()}), [],
                         "a setting the record holds that --json does not print: name it in JSON_FIELDS, with its type")

    def test_a_key_the_store_holds_and_nobody_named_is_not_printed(self):
        doc = json.loads(Show.run_show(self, {"sign": "ask", "somebodys_scratch": {"x": 1}}, AERIE_SETTINGS_JSON="1"))
        self.assertNotIn("somebodys_scratch", doc)


if __name__ == "__main__":
    unittest.main()
