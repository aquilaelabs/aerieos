"""The Library carries no Remove for the store (B1488): a retired node's
folder goes with its retirement, and a folder named for a node never
enrolled here is said on the Installed page's head with a Remove in the
danger tone, for somebody who may install on the node, its question naming
each folder and that another AerieOS sharing the store may still use it."""
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.normpath(os.path.join(HERE, ".."))


def text(name):
    with open(os.path.join(DASH, name), encoding="utf-8") as f:
        return f.read()


def between(src, start, end):
    i = src.index(start)
    return src[i:src.index(end, i + len(start))]


class StraysSaid(unittest.TestCase):
    def test_the_library_has_no_remove_for_the_store(self):
        page = text("tab-library.js")
        self.assertNotIn("data-libclean", page)
        self.assertNotIn("cleanable", page)

    def test_the_installed_head_says_the_unknown_ones_alone(self):
        page = text("tab-installed.js")
        strays = between(page, "function instStrays(){", "\n}")
        self.assertIn('c.why === "unknown"', strays, "a retired node's is never offered: it goes by itself")
        draw = between(page, "function renderInstalledInto(i){", "\nfunction ")
        self.assertIn("on the store from a node not enrolled here", draw)
        self.assertIn('class="danger" data-instclean', draw)
        self.assertRegex(draw, r"strays\.length && may\.install && !ro \?", "drawn only for who may install, on a writable store")

    def test_its_question_names_each_folder_and_the_other_aerieos(self):
        wire = between(text("tab-installed.js"), "function wireInstalled(root){", "\nfunction ")
        ask = between(wire, "askYes(", "{verb:")
        self.assertIn('dirs.join(", ")', ask)
        self.assertIn("Another AerieOS sharing this store may still use", ask)
        self.assertIn("danger: true", wire)


if __name__ == "__main__":
    unittest.main()
