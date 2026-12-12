"""The appliance image's scripts describe the image in its own words.

Their comments compared the stick's design to another product by name,
which the tree does only where that product's own template is concerned.
No text file under image/ names it."""
import os
import unittest
from pathlib import Path

ROOT = Path(os.path.abspath(__file__)).parents[3]


class ImageSaysItsOwn(unittest.TestCase):
    def test_no_file_of_the_image_names_another_product(self):
        named = []
        for f in sorted((ROOT / "image").rglob("*")):
            if not f.is_file() or f.is_symlink():
                continue
            try:
                text = f.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            named += [f"{f.relative_to(ROOT)}:{i}" for i, line in enumerate(text.splitlines(), 1)
                      if "unraid" in line.lower()]
        self.assertEqual(named, [])


if __name__ == "__main__":
    unittest.main()
