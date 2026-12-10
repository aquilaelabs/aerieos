"""A maker's own icon on a pack this tree ships: a shipped toolchain's row
names a file under config/pack-icons, its pack carries a copy the export
holds to it, the controller serves it for the row's card, and what the
maker asks to be shown with it is a line of the pack's terms, kept whole by
both readings of a term."""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(HERE, ".."))
import catalogrows  # noqa: E402
import library  # noqa: E402
import toolchains  # noqa: E402
import toolpacks  # noqa: E402

ICONS = os.path.join(ROOT, "config", "pack-icons")
ANDROID = ("The Android robot is reproduced or modified from work created and shared by Google and used according to terms "
           "described in the Creative Commons 3.0 Attribution License.")
PYTHON = "\"Python\" and the Python logos are trademarks or registered trademarks of the Python Software Foundation."
# The rows that wear an icon, and the file each names.
WEARS = {"android-tools": "android.svg", "android:build-tools": "android.svg", "android:cmake": "android.svg",
         "android:emulator": "android.svg", "android:ndk": "android.svg", "android:platform-tools": "android.svg",
         "android:platforms": "android.svg", "python": "python.svg", "zig": "zig.svg"}


def table():
    with open(os.path.join(ROOT, "config", "toolchains.json"), encoding="utf-8") as f:
        return json.load(f)["toolchains"]


def export():
    spec = importlib.util.spec_from_file_location("packs_export", os.path.join(ROOT, "tools", "packs-export.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Files(unittest.TestCase):
    def test_the_rows_that_name_an_icon_are_the_ones_whose_maker_allows_it(self):
        self.assertEqual({r["name"]: r["icon"] for r in table() if r.get("icon")}, WEARS)
        self.assertEqual(sorted(f for f in os.listdir(ICONS) if not f.endswith(".md")), sorted(set(WEARS.values())))

    def test_each_file_is_an_icon_an_install_takes_and_scales_in_a_card(self):
        files = [os.path.join(ICONS, f) for f in set(WEARS.values())] + [os.path.join(ROOT, "packs", "agents", "open", "icon.svg")]
        for path in files:
            with open(path, "rb") as f:
                raw = f.read()
            self.assertEqual(toolpacks.icon_refused(raw, "svg"), "", path)
            self.assertIn(b"viewBox=", raw, path)

    def test_a_rows_icon_is_its_manifests_and_comes_back_as_the_rows(self):
        for r in table():
            m = catalogrows.manifest_of(r)
            self.assertEqual(m.get("icon"), WEARS.get(r["name"]), r["name"])
            self.assertEqual(catalogrows.row_of(m).get("icon"), WEARS.get(r["name"]), r["name"])
            self.assertEqual(toolpacks.validate(m, official=True)[0]["icon"], WEARS.get(r["name"], ""), r["name"])

    def test_the_agent_open_carries_its_icon_in_its_folder(self):
        folder = os.path.join(ROOT, "packs", "agents", "open")

        def read(rel, cap):
            try:
                with open(os.path.join(folder, rel), "rb") as f:
                    return f.read(cap + 1)
            except OSError:
                return None
        got = toolpacks._examine(read, (), "none", official=True)
        self.assertNotIn("error", got)
        self.assertEqual((got["manifest"]["icon"], got["icon_bytes"][1]), ("icon.svg", "svg"))


class Export(unittest.TestCase):
    def setUp(self):
        self.mod = export()
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        # A tree of its own: the packs, the table and the icons its rows name.
        shutil.copytree(os.path.join(ROOT, "packs"), os.path.join(self.d, "packs"))
        shutil.copytree(ICONS, os.path.join(self.d, "config", "pack-icons"))
        shutil.copyfile(os.path.join(ROOT, "config", "toolchains.json"), os.path.join(self.d, "config", "toolchains.json"))
        self.icons = os.path.join(self.d, "config", "pack-icons")
        import agents
        for p in (mock.patch.object(self.mod, "ROOT", self.d), mock.patch.object(self.mod, "PACKS", os.path.join(self.d, "packs")),
                  mock.patch.object(self.mod, "ICONS", self.icons), mock.patch.object(agents, "BUNDLED", os.path.join(self.d, "packs", "agents"))):
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def bytes(path):
        with open(path, "rb") as f:
            return f.read()

    def run_main(self, *argv):
        lines = []
        with mock.patch("builtins.print", lambda *a, **k: lines.append(" ".join(map(str, a)))):
            return self.mod.main(list(argv)), "\n".join(lines)

    def test_the_check_holds_each_packs_icon_to_the_file_its_row_names(self):
        self.assertEqual(self.run_main("--check")[0], 0)
        zig = os.path.join(self.d, "packs", "official", "zig")
        self.assertEqual(self.bytes(os.path.join(zig, "zig.svg")), self.bytes(os.path.join(ICONS, "zig.svg")))
        # Another file's bytes under its name, then none, then one no manifest names.
        shutil.copyfile(os.path.join(ICONS, "python.svg"), os.path.join(zig, "zig.svg"))
        code, said = self.run_main("--check")
        self.assertEqual(code, 1)
        self.assertIn("zig.svg is not config/pack-icons/zig.svg, the icon its row names", said.replace(os.sep, "/"))
        os.remove(os.path.join(zig, "zig.svg"))
        self.assertEqual(self.run_main("--check")[0], 1)
        shutil.copyfile(os.path.join(ICONS, "zig.svg"), os.path.join(self.d, "packs", "official", "jdk", "left.svg"))
        code, said = self.run_main("--check")
        self.assertEqual(code, 1)
        self.assertIn("left.svg is an icon its manifest does not name", said)
        # ...and a write puts each back and takes the stray away, the
        # agents' folders untouched.
        self.assertEqual(self.run_main("--write")[0], 0)
        self.assertEqual(self.run_main("--check")[0], 0)
        self.assertFalse(os.path.exists(os.path.join(self.d, "packs", "official", "jdk", "left.svg")))
        self.assertTrue(os.path.isfile(os.path.join(self.d, "packs", "agents", "open", "icon.svg")))

    def test_an_icon_that_is_not_the_image_its_name_says_fails_the_check(self):
        with open(os.path.join(self.icons, "zig.svg"), "w", encoding="utf-8") as f:
            f.write("plain text")
        code, said = self.run_main("--check")
        self.assertEqual(code, 1)
        self.assertIn("not an SVG image", said)
        os.remove(os.path.join(self.icons, "zig.svg"))
        code, said = self.run_main("--check")
        self.assertEqual(code, 1)
        self.assertIn("is named as an icon and is not there", said)
        # ...an agent's own, in its folder, the same.
        shutil.copyfile(os.path.join(ICONS, "zig.svg"), os.path.join(self.icons, "zig.svg"))
        self.assertEqual(self.run_main("--check")[0], 0)
        os.remove(os.path.join(self.d, "packs", "agents", "open", "icon.svg"))
        code, said = self.run_main("--check")
        self.assertEqual(code, 1)
        self.assertIn("is named as an icon and is not there", said)

    def test_the_catalogs_copy_of_a_pack_carries_its_icon(self):
        out = os.path.join(self.d, "catalog")
        os.makedirs(os.path.join(out, "packs"))
        with mock.patch("builtins.print", lambda *a, **k: None):
            self.mod.catalog_write(out, ("zig", "open"))
        self.assertEqual(self.bytes(os.path.join(out, "packs", "official", "zig", "zig.svg")), self.bytes(os.path.join(ICONS, "zig.svg")))
        self.assertEqual(self.bytes(os.path.join(out, "packs", "agents", "open", "icon.svg")),
                         self.bytes(os.path.join(ROOT, "packs", "agents", "open", "icon.svg")))


class Served(unittest.TestCase):
    def test_a_shipped_row_carries_its_icon_and_the_controller_serves_it(self):
        rows = {p["name"]: p for p in toolchains.load_toolchains()}
        for name, file in WEARS.items():
            self.assertEqual(rows[name]["icon"]["file"], file, name)
            self.assertRegex(rows[name]["icon"]["v"], r"^[0-9a-f]{12}$")
        self.assertNotIn("icon", rows["jdk"])
        with mock.patch.object(toolchains, "TOOLCHAINS", list(rows.values())):
            raw, ctype = toolchains.icon_of("android:ndk")
            with open(os.path.join(ICONS, "android.svg"), "rb") as f:
                self.assertEqual((raw, ctype), (f.read(), "image/svg+xml"))
            self.assertIsNone(toolchains.icon_of("jdk"))
            self.assertIsNone(toolchains.icon_of("nothing"))

    def test_a_row_naming_a_file_that_is_not_an_icon_here_wears_none(self):
        row = next(r for r in table() if r["name"] == "zig")
        for bad in ("../toolchains.json", "missing.svg", "README.md", "/etc/passwd", 7):
            with mock.patch.object(catalogrows, "merged", lambda rows, bad=bad: [dict(row, icon=bad)]):
                self.assertNotIn("icon", toolchains.load_toolchains()[0], bad)

    def test_the_librarys_row_gives_a_shipped_icon_its_address(self):
        tc = {"name": "box", "live": True, "platform": "linux/amd64",
              "items": [{"name": "android:ndk", "label": "NDK", "about": "a", "icon": "3a3d634ab31b"},
                        {"name": "jdk", "label": "JDK", "about": "j", "icon": ""},
                        {"name": "ghidra", "label": "Ghidra", "about": "g", "icon": "",
                         "pack": {"url": "https://example.com/g", "commit": "a" * 40, "tier": "vetted", "icon": True}}]}
        got = {r["name"]: r["icon"] for r in library.rows(tc, [], None, None)}
        self.assertEqual(got, {"android:ndk": "/api/pack-icon?name=android:ndk&v=3a3d634ab31b", "jdk": "",
                               "ghidra": "/api/pack-icon?name=ghidra&v=aaaaaaaaaaaa"})


class Said(unittest.TestCase):
    def test_what_each_maker_asks_to_be_shown_is_a_term_of_its_pack(self):
        rows = {p["name"]: p for p in toolchains.load_toolchains()}
        for name, file in WEARS.items():
            labels = {t["label"]: t["url"] for t in rows[name]["terms"]}
            if file == "android.svg":
                self.assertEqual(labels.get(ANDROID), "https://creativecommons.org/licenses/by/3.0/", name)
        self.assertEqual({t["label"]: t["url"] for t in rows["python"]["terms"]}.get(PYTHON), "https://www.python.org/psf/trademarks/")
        zig = [t for t in rows["zig"]["terms"] if "CC BY-SA 4.0" in t["label"]]
        self.assertEqual([t["url"] for t in zig], ["https://creativecommons.org/licenses/by-sa/4.0/"])
        with open(os.path.join(ROOT, "packs", "agents", "open", "bbtool.json"), encoding="utf-8") as f:
            terms = json.load(f)["terms"]
        self.assertIn({"label": "OpenCode and the OpenCode logo are trademarks of Anomaly.", "url": "https://opencode.ai/brand"}, terms)
        self.assertTrue(any("MIT" in t["label"] for t in terms))

    def test_a_term_is_kept_whole_to_240_characters_by_a_pack_and_by_a_row(self):
        self.assertGreater(len(ANDROID), 120)
        self.assertEqual((toolpacks.TERM_MAX, toolchains.TERM_MAX), (240, 240))
        row = next(r for r in table() if r["name"] == "android-tools")
        clean, errors = toolpacks.validate(catalogrows.manifest_of(row), official=True)
        self.assertEqual(errors, [])
        self.assertIn(ANDROID, [t["label"] for t in clean["terms"]])
        long = dict(catalogrows.manifest_of(row), terms=[{"label": "x" * 300, "url": "https://example.com/"}])
        self.assertEqual(len(toolpacks.validate(long, official=True)[0]["terms"][0]["label"]), 240)
        with mock.patch.object(catalogrows, "merged", lambda rows: [dict(row, terms=[{"label": "x" * 300, "url": "https://example.com/"}])]):
            self.assertEqual(len(toolchains.load_toolchains()[0]["terms"][0]["label"]), 240)

    def test_the_record_names_every_icon_with_its_source_and_its_terms(self):
        with open(os.path.join(ICONS, "README.md"), encoding="utf-8") as f:
            said = f.read()
        for head, source, terms in (
                ("## android.svg", "https://developer.android.com/static/images/brand/android-head_flat.svg", "https://developer.android.com/distribute/marketing-tools/brand-guidelines"),
                ("## python.svg", "pythondotorg-assets/media/files/python-logo-only.svg", "https://www.python.org/psf/trademarks/"),
                ("## zig.svg", "https://raw.githubusercontent.com/ziglang/logo/master/zig-mark.svg", "https://github.com/ziglang/logo/blob/master/README.md"),
                ("## packs/agents/open/icon.svg", "https://opencode.ai/brand/files/opencode-logo-light-square.svg", "https://opencode.ai/brand")):
            part = said.split(head + "\n", 1)[1].split("\n## ", 1)[0]
            self.assertIn(source, part, head)
            self.assertIn(terms, part, head)
            self.assertIn("Deciding passage:", part, head)


if __name__ == "__main__":
    unittest.main()
