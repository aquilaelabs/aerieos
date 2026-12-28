"""design.py's rules as functions: the record's migration, what a save is
refused for, and the page text a session reads. The browser suite
(test/design.mjs) proves the view draws these; this proves the rules
themselves in milliseconds. Asserts outcomes, not wording: a refusal is
found by what it is about, never by its whole sentence."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import design  # noqa: E402


def clean(lang):
    """The language as a read stores it, problems collected, not raised."""
    design._collecting.found = []
    try:
        return design._clean_language(lang), list(design._collecting.found)
    finally:
        design._collecting.found = None


def block(kind="content", x=0, y=0, w=4, h=2, inside=0):
    b = {"kind": kind, "label": kind, "x": x, "y": y, "w": w, "h": h}
    if inside:
        b["in"] = inside
    return b


def page(blocks, **kw):
    return {"name": "a page", "platform": "web", "frame": "desktop", "template": "blank",
            "blocks": blocks, **kw}


class OtherHalf(unittest.TestCase):
    """A theme's other half: the same tokens for the opposite mode,
    kept with the theme, a bad hex dropped like any color's, and written
    out wherever the theme's colors are."""
    THEME = {"name": "Night", "mode": "dark",
             "colors": [{"name": "bg", "hex": "#101010", "means": "the page"},
                        {"name": "accent", "hex": "#3fb950", "means": "the one"}],
             "light": [{"name": "bg", "hex": "#f4f4f4", "means": "the page"},
                       {"name": "accent", "hex": "#1f7a3a", "means": "the one"},
                       {"name": "accent", "hex": "#000000", "means": "twice"},
                       {"name": "odd", "hex": "nope", "means": ""}]}

    def test_the_other_half_is_kept_and_cleaned(self):
        got, found = clean({"themes": [self.THEME]})
        light = got["themes"][0]["light"]
        self.assertEqual([c["name"] for c in light], ["bg", "accent", "odd"], "a name twice is dropped")
        self.assertEqual(light[0]["hex"], "#f4f4f4")
        self.assertEqual(light[2]["hex"], "#000000", "a hex that is not one reads as black, as a color's does")
        self.assertTrue(any("nope" in f for f in found))
        none, _ = clean({"themes": [{"name": "Plain", "mode": "dark", "colors": self.THEME["colors"]}]})
        self.assertEqual(none["themes"][0]["light"], [])

    def test_the_other_half_is_written_out_with_the_theme(self):
        got, _ = clean({"themes": [self.THEME, {"name": "Day", "mode": "light", "colors": self.THEME["light"][:2]}]})
        text = design.file_text({"language": got, "pages": []})
        self.assertIn("Its light half, the same tokens under the mode switch:", text)
        self.assertIn("| `--accent` | `#1f7a3a` |", text)
        self.assertNotIn("Its dark half", text, "Day has one palette")


class Published(unittest.TestCase):
    """The file a repository publishes names no item of the notebook: a
    rule may cite the roadmap item or the bug behind it, and the file is
    written without the citation, the words beside it kept."""

    def test_a_citation_is_left_out_and_its_sentence_stands(self):
        for said, written in (
                ("**What is live glows (R218 step 7).** A dot", "**What is live glows.** A dot"),
                ("lit and carry color (R321; the operator, 2 Dec: flat)", "lit and carry color (the operator, 2 Dec: flat)"),
                ("`--r-surface` (6px, R218 step 7) for boxes", "`--r-surface` (6px) for boxes"),
                ("one header (R177, R178, the operator, 28 Oct)", "one header (the operator, 28 Oct)"),
                ("bare metal (R90 step 8, R56 step 8; the operator)", "bare metal (the operator)"),
                ("pages as one, R170, the operator 28 Oct; Emulator", "pages as one, the operator 28 Oct; Emulator"),
                ("off its sub-nav: R264, the operator, 19 Nov, where", "off its sub-nav: the operator, 19 Nov, where"),
                ("the Containers group's, R181; CI runner", "the Containers group's; CI runner"),
                ("the browser's default (B711). Nothing", "the browser's default. Nothing"),
                ("its step (the operator, 26 Nov, R284 step 4: the step", "its step (the operator, 26 Nov: the step"),
                ("The nginx tab (roadmap R171) is a tab", "The nginx tab is a tab")):
            self.assertEqual(design.public_text(said), written)

    def test_what_is_no_citation_is_as_it_was_written(self):
        for said in ("a radius of 6px (the cards)", "RGB 255, 0, 0 (red)", "Until R218 step 3 lands, the strip stays",
                     "the B612 face", "an R2 bucket", ""):
            self.assertEqual(design.public_text(said), said)

    def test_the_file_is_written_without_them_and_the_record_keeps_them(self):
        rule = {"name": "glow", "text": "What is live glows (R218 step 7), a dot or a ring (B40, the operator).", "paths": [], "words": []}
        got, _ = clean({"themes": [{**OtherHalf.THEME, "rules": [rule]}]})
        self.assertIn("(R218 step 7)", got["themes"][0]["rules"][0]["text"])
        text = design.file_text({"language": got, "pages": []})
        self.assertIn("What is live glows, a dot or a ring (the operator).", text)
        self.assertNotRegex(text, r"\b[RB]\d+\b")


class Language(unittest.TestCase):
    def test_what_is_each_themes_own_is_refused_on_the_language_by_name(self):
        # Migration 0038 wrote older records with these on their themes; a
        # save that still sends them is told where they go, never dropped.
        _, found = clean({"scheme": "abyss", "colors": {"bg": "#000000"}, "font": "serif",
                          "rules": [{"name": "radii", "text": "6px"}]})
        self.assertEqual(found, ["colors, scheme, font, rules are each theme's own: put them in a theme under themes"])
        _, found = clean({"themes": [{"name": "A", "mode": "dark", "colors": [], "rules": "notes"}]})
        self.assertEqual(found, ["the rules of the theme A are a list of objects with a name and a text, not 'notes'"])

    def test_an_empty_language_is_a_language(self):
        got, found = clean({})
        self.assertEqual((got["themes"], found), ([], []))

    def test_lead_is_the_first_theme_or_an_empty_one(self):
        self.assertEqual(design.lead({"themes": [{"name": "A"}, {"name": "B"}]})["name"], "A")
        self.assertEqual(design.lead({"themes": []})["rules"], [])


class Refusals(unittest.TestCase):
    def test_every_problem_is_listed_in_one_pass(self):
        found = design.problems({"themes": [{"name": "A", "mode": "dark", "colors": []},
                                            {"name": "a", "mode": "dark", "colors": []}]},
                                [page([block()], key="k"), page([block()], key="k")])
        self.assertTrue(any("two themes" in f for f in found), found)
        self.assertTrue(any("two pages carry the key" in f for f in found), found)

    def test_a_record_says_its_format_and_a_later_one_is_refused_whole(self):
        self.assertEqual(design.RECORD_FORMAT, 1)
        self.assertEqual(design.format_refused({"language": {}, "pages": []}), "", "one from before it said any is read as the first")
        self.assertEqual(design.format_refused({"format": 1}), "")
        self.assertIn("written by a later AerieOS", design.format_refused({"format": design.RECORD_FORMAT + 1}))
        for bad in (0, -1, "1", True, 1.5):
            self.assertIn("whole number", design.format_refused({"format": bad}), repr(bad))
        got, status = design.save("alpha", {"format": design.RECORD_FORMAT + 1, "language": {}, "pages": []})
        self.assertEqual(status, 400, "refused before anything is read or written")
        self.assertIn("reads up to 1", got["error"])
        self.assertIn(f'"format": {design.RECORD_FORMAT},', design.schema_text())

    def test_too_many_themes(self):
        many = [{"name": f"T{i}", "mode": "dark", "colors": []} for i in range(design.THEMES_MAX + 1)]
        self.assertTrue(design.problems({"themes": many}, []))

    def test_a_clean_record_has_no_problems(self):
        self.assertEqual(design.problems({"themes": [{"name": "A", "mode": "dark", "colors": []}]},
                                         [page([block()])]), [])

    def test_a_block_off_the_frame_is_refused(self):
        self.assertTrue(design.problems({}, [page([block(x=-1)])]))
        self.assertTrue(design.problems({}, [page([block(x=10, w=4)])]))

    def test_a_child_must_stay_inside_its_parent(self):
        ok = [block(x=0, y=0, w=6, h=4), block(x=1, y=1, w=2, h=2, inside=1)]
        out = [block(x=0, y=0, w=6, h=4), block(x=5, y=1, w=3, h=2, inside=1)]
        self.assertEqual(design.problems({}, [page(ok)]), [])
        self.assertTrue(design.problems({}, [page(out)]))

    def test_a_child_comes_after_its_parent(self):
        self.assertTrue(design.problems({}, [page([block(x=1, y=1, w=2, h=2, inside=2),
                                                   block(x=0, y=0, w=6, h=4)])]))


class RuleLines(unittest.TestCase):
    def test_a_pages_rule_names_its_page_once_however_it_was_saved(self):
        import json
        import tempfile
        d = tempfile.mkdtemp()
        rule = lambda name, text: {"name": name, "text": text}  # noqa: E731
        with open(os.path.join(d, "designs.json"), "w", encoding="utf-8") as f:
            json.dump({"web": {"at": 1, "pages": [{"name": "the shop", "rules": [rule("plain", "One column."), rule("saved-back", "For the shop. One card.")]}]}}, f)
        got = {r["name"].split("/")[-1]: r["text"] for r in design.rules_for("web", d)}
        self.assertEqual(got, {"plain": "For the shop. One column.", "saved-back": "For the shop. One card."})


class PageText(unittest.TestCase):
    def test_blocks_are_numbered_in_drawing_order_and_children_name_parents(self):
        design._collecting.found = []
        try:
            p = design._clean_page(page([block("list", w=6, h=4), block("card", x=1, y=1, w=2, h=1, inside=1)]), 1)
        finally:
            design._collecting.found = None
        text = design.page_text(p)
        self.assertIn("  1. ", text)
        self.assertIn("  2. ", text)
        self.assertIn("inside block 1", text)


if __name__ == "__main__":
    unittest.main()
