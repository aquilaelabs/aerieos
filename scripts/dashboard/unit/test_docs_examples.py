"""The worked examples in docs/tool-packs.md and docs/submitting.md are
manifests a developer can copy: each passes the validator an install reads
it with, reads pinned or installer, and carries what the catalog asks of a
new entry of somebody else's (packformat.submission_gaps).

A worked example is a fenced block opened ```json example, and every
fenced JSON block that is a whole manifest whether it is marked or not
(docs/submitting.md's first is read by test_submitting_example.py by its
plain fence, so it stays unmarked). A Docker app's bbapp.json is followed
by its compose file, the next block opened ```yaml example."""
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import nasapps  # noqa: E402
import packformat  # noqa: E402
import toolpacks  # noqa: E402

DOCS = os.path.join(HERE, "..", "..", "..", "docs")
PAGES = ("tool-packs.md", "submitting.md")
FENCE = re.compile(r"^```(json|yaml)([^\n]*)\n(.*?)^```$", re.S | re.M)


def whole(doc):
    """Whether a block is a whole manifest: a pack's or a Docker app's,
    and not an index entry, which names a commit."""
    return isinstance(doc, dict) and "name" in doc and "commit" not in doc and any(k in doc for k in ("install", "agent", "compose"))


def examples(page):
    """[(line, manifest, compose text or None)] for a page's worked examples."""
    with open(os.path.join(DOCS, page), encoding="utf-8") as f:
        text = f.read()
    out, blocks = [], list(FENCE.finditer(text))
    for i, m in enumerate(blocks):
        lang, marked, body = m.group(1), m.group(2).strip() == "example", m.group(3)
        if lang != "json":
            continue
        try:
            doc = json.loads(body)
        except ValueError:
            doc = None      # a part of a manifest, shown out of its braces
        if not (marked or whole(doc)):
            continue
        compose = None
        if isinstance(doc, dict) and "compose" in doc:
            after = blocks[i + 1] if i + 1 < len(blocks) else None
            compose = after.group(3) if after and after.group(1) == "yaml" and after.group(2).strip() == "example" else ""
        out.append((text[:m.start()].count("\n") + 1, doc, compose))
    return out


class Examples(unittest.TestCase):
    def test_every_worked_example_is_a_manifest_the_catalog_would_take(self):
        seen = []
        for page in PAGES:
            for line, doc, compose in examples(page):
                at = f"docs/{page} line {line}"
                self.assertTrue(whole(doc), f"{at}: marked as an example and not a whole manifest")
                if compose is not None:
                    self.assertTrue(compose, f"{at}: a Docker app's example is followed by its compose file, opened ```yaml example")
                    got = nasapps.check_app(doc, compose)
                    self.assertIsNone(got.get("error"), at)
                    self.assertTrue(got.get("check"), f"{at}: check")
                    self.assertEqual(nasapps.held_of({"compose": compose})["word"], "pinned", at)
                    self.assertEqual(packformat.submission_gaps(doc, "app", "vetted"), [], at)
                else:
                    clean, errors = toolpacks.validate(doc)
                    self.assertEqual(errors, [], at)
                    self.assertFalse(clean.get("unread"), f"{at}: a key no reader takes")
                    self.assertIn(packformat.held(clean)[0], ("pinned", "installer"), at)
                    self.assertEqual(packformat.submission_gaps(doc, clean["kind"], "vetted"), [], at)
                seen.append((page, doc["name"]))
        # A tool pack, a coding agent and a Docker app in the guide, and
        # the two packs of the reference: none dropped without this saying so.
        for want in (("submitting.md", "hexkit"), ("submitting.md", "kite"), ("submitting.md", "whoami"),
                     ("tool-packs.md", "hexkit"), ("tool-packs.md", "ghidra")):
            self.assertIn(want, seen)


if __name__ == "__main__":
    unittest.main()
