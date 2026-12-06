"""tools/product-rename.py: what a rename rewrites in a tree, and what it
leaves as it is because something already made reads it."""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.append(os.path.join(ROOT, "scripts", "lib"))
import product  # noqa: E402


def tool():
    spec = importlib.util.spec_from_file_location("product_rename", os.path.join(ROOT, "tools", "product-rename.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# A name no table has, so the rules always have something to do.
NEW = {"NAME": "WrenfoldOS", "SHORT": "Wrenfold", "EDITION": "Wrenfold Den", "COMMAND": "wrf", "SLUG": "wrenfoldos", "PREFIX": "WRENFOLD"}


class ARename(unittest.TestCase):
    def setUp(self):
        self.m = tool()
        self.t = product.read()

    def renamed(self, text, **new):
        out, _ = self.m.rewrite(text, self.m.rules(self.t, new or NEW), self.m.kept(self.t))
        return out

    def test_the_edition_is_renamed_in_each_of_its_spellings_before_the_command(self):
        ed, folder, host = product.EDITION, product.EDITION_FOLDER, product.EDITION_HOST
        text = f"{ed} is the container edition.\ncontainer_name: {folder}\n  {host}:\ntemplates/{host}.xml\n"
        self.assertEqual(self.renamed(text),
                         "Wrenfold Den is the container edition.\ncontainer_name: Wrenfold-Den\n  wrenfold-den:\ntemplates/wrenfold-den.xml\n")

    def test_the_short_name_is_renamed_as_a_word(self):
        self.assertEqual(self.renamed(f"Packaged by {product.SHORT}, beside {product.NAME}."), "Packaged by Wrenfold, beside WrenfoldOS.")

    def test_the_catalog_s_stored_tier_stays_as_every_release_reads_it(self):
        # The tier happens to be the first command's word; a rename of the
        # command must not take it, or no release reads a signed index again.
        for text in ('"tier": "aerie",', "tier: 'aerie',", "tier=\"aerie\"", 'TIERS = ("official", "aerie", "verified", "vetted")',
                     'enumerate(("aerie", "verified", "vetted"))', '{"official": "Packaged by Aerie", "aerie": "Packaged by Aerie"}'):
            # Each text whole, so this file's own spelling of the word is
            # never what is checked (a rename of this tree rewrites it too).
            self.assertEqual(self.renamed(text), text.replace(f"Packaged by {product.SHORT}", "Packaged by Wrenfold"), text)
        # ...and the catalog's folder for those packs, a path its index stores.
        self.assertEqual(self.renamed("packs/aerie/gemini"), "packs/aerie/gemini")
        # ...while the command, typed or run, is renamed, after the word tier too.
        self.assertEqual(self.renamed(f'["{product.COMMAND}", "doctor"]'), '["wrf", "doctor"]')
        self.assertEqual(self.renamed(f"The unit tier ({product.COMMAND} tests unit), roottier`, `{product.COMMAND} tests root`"),
                         "The unit tier (wrf tests unit), roottier`, `wrf tests root`")

    def test_the_slug_in_capitals_and_a_heading_s_possessive_are_renamed(self):
        s, n = product.SLUG.upper(), product.NAME.lower()
        self.assertEqual(self.renamed(f"as `{s}-BRIEF.md`, beside {s}_SLOT"), "as `WRENFOLDOS-BRIEF.md`, beside " + s + "_SLOT")
        self.assertEqual(self.renamed(f"(tool-packs.md#what-stays-{n}s-own)"), "(tool-packs.md#what-stays-wrenfoldoss-own)")

    def test_the_prefix_is_renamed_wherever_a_variable_s_name_is_made(self):
        p = product.PREFIX
        for was, now in ((f"{p}_TOKEN", "WRENFOLD_TOKEN"), (f"{p}_*) ;;", "WRENFOLD_*) ;;"), (f'f"{p}_{{aid}}_INSTALLER"', 'f"WRENFOLD_{aid}_INSTALLER"'),
                         (f'"{p}_" + x', '"WRENFOLD_" + x'), (f"{p}_${{k#*_}}", "WRENFOLD_${k#*_}"), (f"{p}_<ID>_LATEST_URL", "WRENFOLD_<ID>_LATEST_URL"),
                         (f'b"PATH=/bin\\0{p}_HOLD=1"', 'b"PATH=/bin\\0WRENFOLD_HOLD=1"')):
            self.assertEqual(self.renamed(was), now)

    def test_what_a_disk_or_a_repository_already_carries_stays(self):
        c = product.COMMAND
        for text in ("bundle.aeriemove", ".aerie/after-release", f"mkfs.xfs -L {c}-p1", f"root|init|{c}*|systemd.unit"):
            self.assertEqual(self.renamed(text), text)

    def test_the_table_takes_the_short_name_and_the_edition_with_no_earlier_list(self):
        with open(os.path.join(ROOT, "scripts", "lib", "names"), encoding="utf-8") as f:
            text = f.read()
        out = self.m.table_text(text, self.t, {"SHORT": "Wrenfold", "EDITION": "Wrenfold Den"})
        self.assertIn('PRODUCT_SHORT="Wrenfold"', out)
        self.assertIn('PRODUCT_EDITION="Wrenfold Den"', out)
        self.assertEqual(out.replace('PRODUCT_SHORT="Wrenfold"', f'PRODUCT_SHORT="{product.SHORT}"')
                         .replace('PRODUCT_EDITION="Wrenfold Den"', f'PRODUCT_EDITION="{product.EDITION}"'), text)


if __name__ == "__main__":
    unittest.main()
