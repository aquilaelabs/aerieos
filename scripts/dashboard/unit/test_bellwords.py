"""A bell row's words off the page (bellwords.py): every kind the page
draws has a title and a line of its own, an ask of every kind says what it
asks for, and a trouble is the same one whatever moment its key names."""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import bellwords  # noqa: E402

PAGE = open(os.path.join(HERE, "..", "page-bell.js"), encoding="utf-8").read()


def body(name):
    """A function of the page's, from its line to the next one's."""
    i = PAGE.index(f"function {name}(")
    return PAGE[i:PAGE.index("\nfunction ", i + 1)]


class BellWords(unittest.TestCase):
    def test_every_kind_the_page_draws_has_words(self):
        kinds = set(re.findall(r'a\.kind === "([a-z-]+)"', body("attRow")))
        self.assertGreater(len(kinds), 25)
        for k in sorted(kinds):
            title, _line = bellwords.row({"kind": k, "node": "atlas", "project": "web", "space": "web", "env": "staging", "name": "x",
                                          "tag": "v1", "version": "1.0", "to": "1.1", "host": "a.example"})
            self.assertNotEqual(title, k, f"{k} says its own kind for a title")
            self.assertRegex(title, r"[ ']", f"{k}: {title}")

    def test_every_ask_the_page_draws_says_what_it_asks(self):
        kinds = set(re.findall(r'a\.kind === "([a-z-]+)"', body("askTag")))
        self.assertGreater(len(kinds), 14)
        for k in sorted(kinds):
            said = bellwords.ask({"kind": k, "node_name": "atlas", "project": "web", "name": "db", "tag": "v1", "cmd": ["deploy", "staging"], "env": "staging"})
            self.assertNotEqual(said, "a session", k)
        self.assertEqual(bellwords.ask({"kind": "deploy", "cmd": ["deploy", "rollback"], "env": "staging", "project": "web"}), "roll back staging in web")
        self.assertEqual(bellwords.ask({"node_name": "atlas"}), "the phone on atlas", "an ask with no kind is the phone's")

    def test_a_node_short_of_room_says_what_is_short(self):
        title, line = bellwords.row({"kind": "room", "node": "atlas", "mem": 96,
                                     "short": [{"what": "its root filesystem", "free_gb": 2.1, "total_gb": 60},
                                               {"what": "the VM db's memory", "used_pct": 97}]})
        self.assertEqual(title, "atlas is running short of room")
        self.assertEqual(line, "its root filesystem has 2.1 GB free of 60 GB; the VM db's memory has been 97% used for ten minutes; "
                               "its memory has been 96% used for ten minutes")

    def test_a_row_names_its_space_as_a_person_reads_it(self):
        self.assertEqual(bellwords.row({"kind": "ci", "project": "p1", "text": "2 of 214"}, lambda p: "Web shop")[0], "CI failing in Web shop")

    def test_one_trouble_whatever_moment_its_key_names(self):
        def sched(at):
            return {"kind": "schedule", "id": "s1", "bad": True, "key": f"sched:s1@{at}"}
        self.assertEqual(bellwords.same(sched(1)), bellwords.same(sched(2)))
        hot = [{"kind": "disk", "what": "hot", "key": f"disk:hot:n1:SER:{t}"} for t in (55, 60)]
        self.assertEqual(*map(bellwords.same, hot))
        failing = [{"kind": "disk", "what": "failing", "key": f"disk:failing:n1:{d}"} for d in ("A", "B")]
        self.assertNotEqual(*map(bellwords.same, failing), "two disks are two troubles")
        read = [{"kind": "token-read", "id": "n1", "key": f"tokenread:n1@{t}"} for t in (1, 2)]
        self.assertNotEqual(*map(bellwords.same, read), "a sign-in read twice is two events")
        self.assertEqual(bellwords.same({"kind": "agent", "id": "n1", "window": True}), "agent:n1", "a row with no key has one")

    def test_an_update_that_waits_is_no_trouble(self):
        for k in ("toolchain", "agents", "image", "nginx", "release"):
            self.assertFalse(bellwords.trouble({"kind": k, "key": "x"}), k)
        self.assertTrue(bellwords.trouble({"kind": "room", "key": "x"}))
        self.assertTrue(bellwords.trouble({"kind": "ci", "active": True}))
        self.assertFalse(bellwords.trouble({"kind": "disk", "what": "parity", "bad": False, "key": "x"}), "a parity check that passed")


if __name__ == "__main__":
    unittest.main()
