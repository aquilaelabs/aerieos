"""A line of prose is a proseline wherever the page draws one.

The design's rule (a value that is one line of prose is a textarea.proseline,
never an input) is measured by the uniform suite on the forms it opens. Five
inputs over the length sat in forms it never opens, and one in a dialog: the
page's scripts are read here, so a form nobody opens is held to it too."""
import os
import re
import unittest

DASH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
MOST = 120


class Inputs(unittest.TestCase):
    def test_no_input_the_page_draws_takes_more_than_a_name(self):
        over = []
        for name in sorted(os.listdir(DASH)):
            if not name.endswith(".js") and name != "index.html":
                continue
            with open(os.path.join(DASH, name), encoding="utf-8") as f:
                text = f.read()
            for m in re.finditer(r"<input\b[^>]*\bmaxlength=\"(\d+)\"", text):
                if int(m.group(1)) > MOST:
                    over.append(f"{name}: {m.group(0)[:70]}")
        self.assertEqual(over, [], f"an input of more than {MOST} characters is a sentence: write it as a textarea.proseline")


if __name__ == "__main__":
    unittest.main()
