"""A released client's contract only ever gains: what the newest release's
copy named (a call, a field, an action, a type, a number) is still named,
or is said dropped in so many words (scripts/lib/lint-checks.py contracts)."""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.abspath(os.path.join(HERE, "..", "..", "lib"))
if LIB not in sys.path:
    sys.path.append(LIB)
_argv = sys.argv
sys.argv = ["lint-checks.py", "contracts"]
try:
    spec = importlib.util.spec_from_file_location("lint_checks_contracts", os.path.join(LIB, "lint-checks.py"))
    lint = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lint)
finally:
    sys.argv = _argv

THEN = {"_": ["what this file is"], "api": 4, "endpoints": [
    {"method": "GET", "path": "/api/status", "fields": ["me", "can"], "projects": ["name", "label"]},
    {"method": "POST", "path": "/api/v1/files", "sends": {"action": "stat", "path": "string"}, "reads": {"size": "number", "mtime": "number|null", "rows[]": ["string", "number"]}},
    {"method": "POST", "path": "/api/v1/files", "sends": {"action": "list"}, "reads": {"entries": "array"}},
    {"method": "POST", "path": "/api/vms", "actions": ["start", "stop"]}],
    "types": {"/api/status": {"me": "object", "note": "any"}}}


def now(change):
    import copy
    doc = copy.deepcopy(THEN)
    change(doc)
    return doc


class Additive(unittest.TestCase):
    def gone(self, change):
        return lint.contract_gone(THEN, now(change))

    def test_the_same_and_more_is_fine(self):
        self.assertEqual(self.gone(lambda d: None), [])

        def more(d):
            d["api"] = 5
            d["_"] = ["reworded"]
            d["endpoints"][0]["fields"].append("image")
            d["endpoints"][0]["projects"].insert(0, "git")
            d["endpoints"][1]["reads"]["ctime"] = "number"
            d["endpoints"][1]["reads"]["rows[]"].append("boolean")
            d["endpoints"][3]["actions"].append("pause")
            d["endpoints"].insert(0, {"method": "GET", "path": "/api/new", "fields": ["x"]})
            d["types"]["/api/status"]["can"] = "object"
            d["types"]["/api/status"]["note"] = "string"
            d["endpoints"][2]["reads"]["mtime"] = "number"
        self.assertEqual(self.gone(more), [], "a call, a field, an action, a column more; a type that is one of those it was")

    def test_what_a_released_client_reads_is_missed_by_name(self):
        self.assertEqual(self.gone(lambda d: d["endpoints"].pop(0)), ["endpoints: GET /api/status is gone"])
        self.assertEqual(self.gone(lambda d: d["endpoints"][0]["fields"].remove("can")), ["endpoints: GET /api/status.fields: can is gone"])
        self.assertEqual(self.gone(lambda d: d["endpoints"][0]["projects"].remove("label")), ["endpoints: GET /api/status.projects: label is gone"])
        self.assertEqual(self.gone(lambda d: d["endpoints"].pop(2)), ["endpoints: POST /api/v1/files list is gone"], "two calls of one path are told apart by the action")
        self.assertEqual(self.gone(lambda d: d["endpoints"][1]["reads"].pop("size")), ["endpoints: POST /api/v1/files stat.reads.size is gone"])
        self.assertEqual(self.gone(lambda d: d["endpoints"][3]["actions"].remove("stop")), ["endpoints: POST /api/vms.actions: stop is gone"])
        self.assertEqual(self.gone(lambda d: d["types"].pop("/api/status")), ["types./api/status is gone"])

    def test_a_type_may_narrow_and_never_change_or_widen(self):
        self.assertEqual(self.gone(lambda d: d["endpoints"][1]["reads"].update(size="string")), ["endpoints: POST /api/v1/files stat.reads.size was number and is string"])
        self.assertEqual(self.gone(lambda d: d["endpoints"][1]["reads"].update(size="number|null")),
                         ["endpoints: POST /api/v1/files stat.reads.size was number and is number|null"], "a client that read a number meets a null")
        self.assertEqual(self.gone(lambda d: d["endpoints"][1]["reads"].update({"rows[]": ["number", "number"]})),
                         ["endpoints: POST /api/v1/files stat.reads.rows[] changed its columns"])
        self.assertEqual(self.gone(lambda d: d.update(api=3)), ["api went back from 4"])

    def test_this_trees_contracts_hold_the_newest_releases(self):
        import contextlib
        import io
        was = os.getcwd()
        os.chdir(os.path.abspath(os.path.join(HERE, "..", "..", "..")))
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = lint.contracts()
        finally:
            os.chdir(was)
        self.assertEqual(rc, 0, out.getvalue())
        self.assertIn("[ok]", out.getvalue())


if __name__ == "__main__":
    unittest.main()
