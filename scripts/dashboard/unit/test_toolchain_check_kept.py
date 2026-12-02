"""When the versions were last checked survives a restart on an install
that keeps a pack or has taken a row from the vetted catalog. The stored
check is dated only where the catalog it answered is the one loaded, and at
start it was read while the table held only what AerieOS ships: with one
pack kept, the catalog it answered was never that one, so every restart
forgot the date and checked again. It is read once more when the kept rows
are in (reload_versions, after the server's first refresh_packs)."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import toolchains  # noqa: E402

PACK = {"name": "kit", "label": "Kit", "probe": "kit", "about": "A kit.", "platforms": ["linux/amd64"],
        "layout": {"bin": ["bin"], "tool": "bin/kit"}, "source": {"kind": "git", "url": "here:kit", "commit": "a" * 40},
        "terms": [], "verbs": {}, "pack": {"url": "here:kit", "commit": "a" * 40, "tier": "here", "kind": "pack"}}


class Restart(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        was = {k: getattr(toolchains, k, None) for k in ("run", "write_json", "STATE", "project_nodes", "WORKSPACE", "VERSIONS_FILE", "packs_rows",
                                                         "_tc_versions", "_tc_checked", "_tc_remembered", "_tc_local", "CATALOG_DIGEST")}
        rows = list(toolchains.TOOLCHAINS)

        def back():
            toolchains.TOOLCHAINS[:] = rows
            for k, v in was.items():
                setattr(toolchains, k, v)
        self.addCleanup(back)

    def start(self, packs):
        """A start, as wire() makes one: the stored check read while the
        table is the shipped one, then the kept rows put in."""
        toolchains.TOOLCHAINS[:] = toolchains.load_toolchains()
        toolchains.CATALOG_DIGEST = toolchains._digest()
        toolchains.configure(run=lambda *a, **k: {"code": 1, "out": ""}, state=self.d,
                             write_json=lambda p, d: open(p, "w").write(json.dumps(d)))
        toolchains.packs_rows = lambda: packs
        toolchains.refresh_packs()

    def test_the_date_is_kept_once_the_kept_rows_are_in(self):
        self.start([PACK])
        self.assertIn("kit", [p["name"] for p in toolchains.TOOLCHAINS])
        toolchains._tc_checked = 1796000000
        toolchains.save_versions()
        # The next start: read against the shipped table alone, the date is
        # not this catalog's and reads as never checked...
        self.start([PACK])
        self.assertEqual(toolchains._tc_checked, 0)
        # ...and read again with the pack's row in, it is the date kept.
        toolchains.reload_versions()
        self.assertEqual(toolchains._tc_checked, 1796000000)

    def test_a_catalog_that_changed_since_still_resets_it(self):
        self.start([PACK])
        toolchains._tc_checked = 1796000000
        toolchains.save_versions()
        self.start([{**PACK, "source": {**PACK["source"], "commit": "b" * 40}, "pack": {**PACK["pack"], "commit": "b" * 40}}])
        toolchains.reload_versions()
        self.assertEqual(toolchains._tc_checked, 0, "the answers were about another recipe")


if __name__ == "__main__":
    unittest.main()
