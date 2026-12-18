"""A space's settings are kept when the one thing set is Make VMs, Deploy
to Kubernetes, Manage Discord or what its VMs may hold: the save dropped a
record whose only change was one of those, so the dial read as its default
again."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import prefs  # noqa: E402


def write_json(p, d, mode=0o644):
    Path(p).write_text(json.dumps(d))


class KeptAlone(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        prefs.configure(write_json=write_json, state=self.tmp)

    def test_each_is_kept_when_it_is_the_only_thing_set(self):
        for kw, field, want in ((dict(makevms="auto"), "makevms", "auto"), (dict(kube="ask"), "kube", "ask"),
                                (dict(discord="auto"), "discord", "auto"),
                                (dict(vm_caps={"count": 2}), "vm_caps", 2)):
            with self.subTest(field):
                name = f"p_{field}"
                self.assertFalse(prefs._set_prefs(name, **kw).get("error"))
                got = prefs.get(name)[field]
                self.assertEqual(got["count"] if field == "vm_caps" else got, want)


if __name__ == "__main__":
    unittest.main()
