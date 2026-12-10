"""aerie devapp --instance NAME means the container that goes by NAME.

A space's own container is named after the space. Named by that name, a
rebuild was taken for a second instance called the same, put to a person,
and their Allow then refused it as two rows driving one set of containers.
The name is resolved to the instance the space has, and a rebuild that no
Allow could make is refused before anybody is asked."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import devactions  # noqa: E402
import devapp  # noqa: E402
import statefile  # noqa: E402


class NamedInstance(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        was = (devapp.FILE, devapp.write_json)
        self.addCleanup(lambda: (setattr(devapp, "FILE", was[0]), setattr(devapp, "write_json", was[1])))
        devapp.FILE, devapp.write_json = self.tmp / "devapps.json", statefile.write_json
        devapp.FILE.write_text(json.dumps({
            "aerieos-demo": {"main": {"rev": "abc", "name": "builderbot-demo"},
                             "builderbot-demo-public": {"rev": "def"}},
            "other": {"main": {"rev": "123"}}}))

    def test_a_key_is_itself_and_a_containers_name_is_its_instance(self):
        f = devapp.named_instance
        self.assertEqual(f("aerieos-demo", "main"), "main")
        self.assertEqual(f("aerieos-demo", "builderbot-demo-public"), "builderbot-demo-public")
        self.assertEqual(f("aerieos-demo", "builderbot-demo"), "main", "the name its own container goes by")
        self.assertEqual(f("aerieos-demo", "Builderbot-Demo-Public"), "builderbot-demo-public")
        self.assertEqual(f("other", "other"), "main", "a space's own container, named after the space")
        self.assertEqual(f("aerieos-demo", ""), "")

    def test_a_name_that_is_none_of_the_spaces_stays_as_typed(self):
        self.assertEqual(devapp.named_instance("aerieos-demo", "staging"), "staging")
        self.assertEqual(devapp.named_instance("nowhere", "x"), "x")

    def asked(self, instance, action="rebuild"):
        seen = []

        def ask(*a, **k):
            seen.append((a, k))
            return {"id": 7, "to": "the administrators"}
        users = mock.Mock()
        users.account_of.return_value = {"uid": "u_1", "name": "n"}
        users.is_admin.return_value = False
        with mock.patch.object(devactions, "ask_rebuild", ask, create=True), \
                mock.patch.object(devactions, "users", users, create=True), \
                mock.patch.object(devapp, "on_own_machine", lambda p, i=None: False), \
                mock.patch.object(devapp, "field", lambda req, k: str(req.get(k) or "")), \
                mock.patch.object(devapp, "is_file_source", lambda p, i=None: True):
            out, status = devactions.request("aerieos-demo", instance, action, {"why": "to try it"},
                                             me={"session": "aerieos-demo"}, principal="user:n", dial="ask")
        return out, status, seen

    def test_a_rebuild_named_by_the_containers_name_is_asked_for_that_container(self):
        out, status, seen = self.asked("builderbot-demo")
        self.assertEqual(status, 200, out)
        self.assertEqual(out["instance"], "main")
        self.assertEqual(seen[0][0][2:4], ("main", "builderbot-demo"), "asked for the instance it has, by its name")

    def test_a_rebuild_no_allow_could_make_is_refused_before_anybody_is_asked(self):
        # A name another space's container goes by, which this space has no
        # instance of: Allow would meet the clash, so it is said now.
        devapp.FILE.write_text(json.dumps({"aerieos-demo": {"main": {"rev": "abc"}},
                                           "other": {"main": {"rev": "123"}}}))
        out, status, seen = self.asked("other")
        self.assertEqual((status, seen), (400, []), out)
        self.assertIn("other is already other's own container", out["error"])


if __name__ == "__main__":
    unittest.main()
