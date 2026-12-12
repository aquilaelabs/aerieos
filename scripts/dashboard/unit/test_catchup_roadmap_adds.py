"""aerie catchup says a roadmap item that was added.

It left out a new item on the grounds that the whole open list is in a
session's prompt, which carries counts alone: an item another session added
was said nowhere. An item's details and rewording are still left out, being
a page each. The filter's own test is run here on the notebook's lines."""
import os
import re
import subprocess
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
AERIE = os.path.normpath(os.path.join(HERE, "..", "..", "aerie"))


def left_out(line):
    with open(AERIE, encoding="utf-8") as f:
        src = f.read()
    body = src[src.index("\ncmd_catchup() {"):]
    m = re.search(r"^ +if (\[\[ \"\$line\" =~ .*roadmap.* \]\]); then$", body, re.M)
    assert m, "catchup filters the notebook's roadmap lines"
    p = subprocess.run(["bash", "-c", f'line="$1"; {m.group(1)}', "bash", line], check=False, timeout=30)
    return p.returncode == 0


def line(tag, who, act, rest):
    """One line as aerie history prints it (lib/nb-history.py)."""
    return f"  19 Nov 14:51  {tag:>7}  {who:>6}  {act:<11}{rest}"

# An item's and a bug's number as the log writes them.
RID, BID = "R" + "300", "B" + "9"


class CatchupRoadmap(unittest.TestCase):
    def test_an_item_or_a_step_added_is_said(self):
        for who in ("claude", "you", "claude stencil"):
            self.assertFalse(left_out(line("roadmap", who, "add", f" {RID}  A new plan from another session")), who)
            self.assertFalse(left_out(line("roadmap", who, "add-step", f" step 2 of {RID}  one more thing")), who)

    def test_an_item_that_left_is_said(self):
        self.assertFalse(left_out(line("roadmap", "claude stencil", "done", f" {RID}  A plan")))
        self.assertFalse(left_out(line("roadmap", "you", "done-step", f" step 1 of {RID}  A step")))

    def test_details_and_rewording_are_left_out(self):
        for who in ("claude", "you", "claude stencil"):
            self.assertTrue(left_out(line("roadmap", who, "info", f" {RID}  a page of decisions")), who)
            self.assertTrue(left_out(line("roadmap", who, "info-step", f" step 6 of {RID}  a page")), who)
            self.assertTrue(left_out(line("roadmap", who, "edit", f" {RID}  the same plan, reworded")), who)

    def test_a_bugs_line_is_never_left_out(self):
        self.assertFalse(left_out(line("bugs", "claude", "info", f" {BID}  what it did")))


if __name__ == "__main__":
    unittest.main()
