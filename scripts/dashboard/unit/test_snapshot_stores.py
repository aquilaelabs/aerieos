"""Every store the dashboard keeps under /config is in the release's
upgrade snapshot, which every later build is started on, or is a kept
answer that may be dropped (statefile.CACHES), or is said not to be there
with why (tools/upgrade-snapshot.py NOT_IN_SNAPSHOT). A store added to the
code and to none of the three fails here: it would ship with nothing
proving the next build can still read it."""
import ast
import importlib.util
import json
import re
import sys
import tarfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DASH = HERE.parent
ROOT = DASH.parent.parent
sys.path.insert(0, str(DASH))
import statefile  # noqa: E402

spec = importlib.util.spec_from_file_location("upgrade_snapshot_lists", ROOT / "tools" / "upgrade-snapshot.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

STORE = re.compile(r"[a-z][a-z0-9_-]*\.(json|db)")


def named():
    """{name: [modules]}: the files of that shape the dashboard's modules spell."""
    out = {}
    for f in sorted(DASH.glob("*.py")):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and STORE.fullmatch(n.value):
                out.setdefault(n.value, []).append(f.name)
    return out


def snapshot():
    """(the files of this version's snapshot, by name; its manifest)."""
    d = DASH / "test" / "upgrade" / (ROOT / "VERSION").read_text().strip()
    with tarfile.open(d / "config.tar.gz") as t:
        files = {Path(m.name).name for m in t.getmembers() if m.isfile() and m.name.startswith("config/")}
    return files, json.loads((d / "manifest.json").read_text())


class EveryStore(unittest.TestCase):
    def setUp(self):
        self.names = named()
        self.files, self.manifest = snapshot()
        self.caches = set(statefile.CACHES)
        self.absent = dict(tool.NOT_IN_SNAPSHOT)
        self.other = set(tool.NOT_STATE)

    def test_each_is_in_the_snapshot_a_kept_answer_or_said_absent(self):
        loose = sorted(n for n in self.names if n not in self.files and n not in self.caches
                       and n not in self.absent and n not in self.other)
        self.assertEqual(loose, [], "a store no update is proven to keep: have tools/upgrade-snapshot.py make one, "
                                    "or say in its NOT_IN_SNAPSHOT why it cannot")

    def test_the_lists_say_nothing_stale(self):
        self.assertEqual(sorted(n for n in self.absent if n in self.files), [], "said absent, and in the snapshot")
        self.assertEqual(sorted(n for n in (*self.absent, *self.other) if n not in self.names), [], "named by no module any more")
        self.assertEqual(sorted(set(self.absent) & self.other), [])
        self.assertEqual(sorted(n for n, why in self.absent.items() if not str(why).strip()), [], "each says why")

    def test_the_snapshot_is_a_lived_in_install_under_its_own_key(self):
        m = self.manifest
        self.assertEqual(m["install_key"]["where"], "state")
        self.assertIn(".install-key/key", {"/".join(Path(x).parts[-2:]) for x in self._paths()})
        kinds = {k for k, _name, _sealed in m["kept"]}
        self.assertTrue({"account", "forge", "git", "reach", "signing", "two-factor"} <= kinds, sorted(kinds))
        self.assertTrue(all(sealed for _k, _n, sealed in m["kept"]), "everything it keeps is sealed")
        for name in ("account-keys.json", "account-secrets.json", "two-factor.json", "reach.json", "designs.json", "pending.json",
                     "schedules.json", "map.json", "backup-lock.json"):
            self.assertIn(name, self.files)
        self.assertEqual(sorted(m["lived"]), ["design", "forge", "held", "schedule", "signing", "two_factor", "webhook"])
        self.assertNotIn("bbd_", json.dumps(m), "no device's token is written into a public repository")

    def _paths(self):
        d = DASH / "test" / "upgrade" / (ROOT / "VERSION").read_text().strip()
        with tarfile.open(d / "config.tar.gz") as t:
            return [m.name for m in t.getmembers() if m.isfile()]

    def test_the_owed_list_is_counted_so_it_only_shrinks(self):
        owed = sorted(n for n, why in self.absent.items() if why == "not yet made by the snapshot")
        self.assertLessEqual(len(owed), 33, "a store added to the owed list: make it in the snapshot instead")


if __name__ == "__main__":
    unittest.main()
