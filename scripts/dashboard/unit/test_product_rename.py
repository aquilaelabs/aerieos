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


NEW = {"NAME": "KestrelOS", "SHORT": "Kestrel", "EDITION": "Kestrel Den", "COMMAND": "kes", "SLUG": "kestrelos", "PREFIX": "KESTREL"}


class ARename(unittest.TestCase):
    def setUp(self):
        self.m = tool()
        self.t = product.read()

    def renamed(self, text, **new):
        out, _ = self.m.rewrite(text, self.m.rules(self.t, new or NEW), self.m.kept(self.t))
        return out

    def test_the_edition_is_renamed_in_each_of_its_spellings_before_the_command(self):
        ed, folder, host = product.EDITION, product.EDITION_FOLDER, product.EDITION_HOST
        text = f"{ed} is the container edition.\ncontainer_name: {folder}\n  {host}:\nplatforms/unraid/{host}.xml\n"
        self.assertEqual(self.renamed(text),
                         "Kestrel Den is the container edition.\ncontainer_name: Kestrel-Den\n  kestrel-den:\nplatforms/unraid/kestrel-den.xml\n")

    def test_the_short_name_is_renamed_as_a_word(self):
        self.assertEqual(self.renamed(f"Packaged by {product.SHORT}, beside {product.NAME}."), "Packaged by Kestrel, beside KestrelOS.")

    def test_the_catalog_s_stored_tier_stays_as_every_release_reads_it(self):
        # The tier happens to be the first command's word; a rename of the
        # command must not take it, or no release reads a signed index again.
        for text in ('"tier": "aerie",', "tier: 'aerie',", "tier=\"aerie\"", 'TIERS = ("official", "aerie", "verified", "vetted")',
                     'enumerate(("aerie", "verified", "vetted"))', '{"official": "Packaged by Aerie", "aerie": "Packaged by Aerie"}'):
            self.assertIn("aerie", self.renamed(text).replace("Packaged by Kestrel", ""), text)
        # ...while the command, typed or run, is renamed.
        self.assertEqual(self.renamed('["aerie", "doctor"]'), '["kes", "doctor"]')

    def test_the_prefix_is_renamed_wherever_a_variable_s_name_is_made(self):
        p = product.PREFIX
        for was, now in ((f"{p}_TOKEN", "KESTREL_TOKEN"), (f"{p}_*) ;;", "KESTREL_*) ;;"), (f'f"{p}_{{aid}}_INSTALLER"', 'f"KESTREL_{aid}_INSTALLER"'),
                         (f'"{p}_" + x', '"KESTREL_" + x'), (f"{p}_${{k#*_}}", "KESTREL_${k#*_}"), (f"{p}_<ID>_LATEST_URL", "KESTREL_<ID>_LATEST_URL"),
                         (f'b"PATH=/bin\\0{p}_HOLD=1"', 'b"PATH=/bin\\0KESTREL_HOLD=1"')):
            self.assertEqual(self.renamed(was), now)

    def test_what_a_disk_or_a_repository_already_carries_stays(self):
        for text in ("bundle.aeriemove", ".aerie/after-release", "mkfs.xfs -L aerie-p1"):
            self.assertEqual(self.renamed(text), text)

    def test_the_table_takes_the_short_name_and_the_edition_with_no_earlier_list(self):
        with open(os.path.join(ROOT, "scripts", "lib", "names"), encoding="utf-8") as f:
            text = f.read()
        out = self.m.table_text(text, self.t, {"SHORT": "Kestrel", "EDITION": "Kestrel Den"})
        self.assertIn('PRODUCT_SHORT="Kestrel"', out)
        self.assertIn('PRODUCT_EDITION="Kestrel Den"', out)
        self.assertEqual(out.replace('PRODUCT_SHORT="Kestrel"', f'PRODUCT_SHORT="{product.SHORT}"')
                         .replace('PRODUCT_EDITION="Kestrel Den"', f'PRODUCT_EDITION="{product.EDITION}"'), text)


if __name__ == "__main__":
    unittest.main()
