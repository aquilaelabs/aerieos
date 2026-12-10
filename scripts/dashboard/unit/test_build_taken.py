"""Test on a node says whether the node takes what this controller ships.

Its round trip proves the channel. Whether the node would take this
controller's next agent and its bundle is another question, and the one a
person asks after pinning a key or adding a builder's at a console: answered
from what the node reports of its trust and the key this build is signed
under, in one phrase with no key in it.
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import nodes  # noqa: E402

REL, SPARE, MINE, OTHER = "2e" * 32, "59" * 32, "ab" * 32, "cd" * 32


def box(**rep):
    return {"id": "n_1", "name": "box", "kind": "agent", "reported": rep}


class Taken(unittest.TestCase):
    def said(self, signed_by, **rep):
        with mock.patch.object(nodes, "agent_sig_key", lambda: signed_by):
            return nodes.build_taken(box(**rep))

    def test_a_node_with_no_key_takes_whatever_comes(self):
        self.assertEqual(self.said(""), (True, "takes whatever this controller sends: no key is pinned there"))
        self.assertEqual(self.said(MINE)[0], True)

    def test_a_build_signed_by_a_key_the_node_trusts_is_taken_and_said_as_which(self):
        pinned = {"release_key": REL[:16], "release_spare": SPARE[:16], "release_also": [MINE[:16]], "unsigned_ok": False}
        self.assertEqual(self.said(REL, **pinned), (True, "takes this controller's builds, signed by the release key"))
        self.assertEqual(self.said(SPARE, **pinned), (True, "takes this controller's builds, signed by the release key's spare"))
        self.assertEqual(self.said(MINE, **pinned), (True, "takes this controller's builds, signed by a key added at its console"))

    def test_one_it_does_not_trust_is_refused_unless_its_console_allows_unsigned_builds(self):
        pinned = {"release_key": REL[:16], "release_spare": SPARE[:16], "release_also": []}
        self.assertEqual(self.said(OTHER, **pinned), (False, "will not take this controller's builds: they are signed by a key it does not trust"))
        self.assertEqual(self.said("", **pinned), (False, "will not take this controller's builds: they are unsigned"))
        self.assertEqual(self.said("", unsigned_ok=True, **pinned),
                         (True, "takes this controller's builds unchecked: its console allows unsigned builds"))
        # A key added at the console and no release key pinned is trust too.
        self.assertEqual(self.said("", release_also=[MINE[:16]])[0], False)

    def test_nothing_it_says_carries_a_key(self):
        for by in ("", REL, MINE, OTHER):
            for rep in ({}, {"release_key": REL[:16]}, {"release_key": REL[:16], "release_also": [MINE[:16]], "unsigned_ok": True}):
                words = self.said(by, **rep)[1]
                self.assertNotRegex(words, r"[0-9a-f]{8}")
                self.assertLess(len(words), 100)

    def test_the_key_a_build_is_signed_under_is_read_only_beside_a_signature_for_this_agent(self):
        with mock.patch.object(nodes, "agent_sig", lambda digest=None: ""):
            self.assertEqual(nodes.agent_sig_key(), "")


class Held(unittest.TestCase):
    """What keeps a node from the build, known before it is sent, and the
    way out: a signed build too, where the node trusts none of its keys."""

    def held(self, signed_by, names=(REL, SPARE), spare_said="", **rep):
        said = {"release_spare_sig": {"key": spare_said, "build": 1, "build_sig": "0" * 128}} if spare_said else {}
        with mock.patch.object(nodes, "agent_sig_key", lambda: signed_by), \
                mock.patch.object(nodes, "agent_sig", lambda digest=None: "ab" * 64 if signed_by else ""), \
                mock.patch.object(nodes, "agent_spare_said", lambda: said), \
                mock.patch.object(nodes.enrollscript, "release_keys", lambda: list(names)):
            return nodes.build_held(box(**rep)), nodes.build_refused(box(**rep)), nodes.held_said(box(**rep))

    def test_a_node_that_trusts_only_another_key_is_known_to_refuse_a_release_and_its_enroll_script_is_the_way(self):
        # A node of a controller somebody built, moved to a release's: the
        # key added at its console is the only one it trusts.
        got, why, said = self.held(REL, release_also=[MINE[:16]])
        self.assertEqual(got, (nodes.BUILD_OTHER_KEY, nodes.WAY_ENROLL))
        self.assertEqual(why, nodes.BUILD_OTHER_KEY)
        self.assertEqual(said, "it trusts a different key than the one this build is signed under; "
                               "its Enroll script, run again on that machine, pins this controller's key")
        # ...and one that pinned another release key, the same.
        self.assertEqual(self.held(REL, release_key=OTHER[:16], release_spare=MINE[:16])[0][1], nodes.WAY_ENROLL)

    def test_the_mirror_a_builders_key_the_build_does_not_name_is_the_consoles_to_trust(self):
        # It pinned the release key and this controller's build is signed
        # by its builder: the Enroll script would pin the same key again.
        got, _why, said = self.held(MINE, release_key=REL[:16], release_spare=SPARE[:16])
        self.assertEqual(got, (nodes.BUILD_OTHER_KEY, nodes.WAY_CONSOLE))
        self.assertNotIn("Enroll", said)
        # A builder whose build names its own key: the script pins it.
        self.assertEqual(self.held(MINE, names=(MINE,), release_key=REL[:16])[0][1], nodes.WAY_ENROLL)

    def test_a_node_that_takes_it_or_checks_nothing_is_not_held(self):
        for rep in ({}, {"release_key": REL[:16]}, {"release_also": [REL[:16]]},
                    {"release_key": OTHER[:16], "unsigned_ok": True}):
            self.assertEqual(self.held(REL, **rep)[0], ("", ""), rep)

    def test_an_unsigned_build_is_held_as_ever_with_no_way_said(self):
        self.assertEqual(self.held("", release_key=REL[:16])[0], ("the build is unsigned", ""))
        self.assertEqual(self.held("", release_key=REL[:16])[2], "the build is unsigned")
        self.assertEqual(self.held("", release_key=REL[:16], unsigned_ok=True)[0], ("", ""))

    def test_a_spare_the_build_states_under_the_release_key_is_not_a_known_refusal(self):
        # A node holding the release key and no spare pins the spare from
        # the statement during the update, and then takes the build.
        self.assertEqual(self.held(SPARE, spare_said=SPARE, release_key=REL[:16])[0], ("", ""))
        # With a spare of its own it keeps that one, and a statement of
        # another key than the signer's names nothing for this build.
        self.assertEqual(self.held(SPARE, spare_said=SPARE, release_key=REL[:16], release_spare=OTHER[:16])[1], nodes.BUILD_OTHER_KEY)
        self.assertEqual(self.held(MINE, spare_said=SPARE, release_key=REL[:16])[1], nodes.BUILD_OTHER_KEY)
        # A key added at the console signs for a build and never for this.
        self.assertEqual(self.held(SPARE, spare_said=SPARE, release_also=[MINE[:16]])[1], nodes.BUILD_OTHER_KEY)

    def test_a_signature_whose_key_the_build_does_not_name_is_the_nodes_to_judge(self):
        with mock.patch.object(nodes, "agent_sig_key", lambda: ""), mock.patch.object(nodes, "agent_sig", lambda digest=None: "ab" * 64):
            self.assertEqual(nodes.build_held(box(release_key=REL[:16])), ("", ""))

    def test_nothing_it_says_carries_a_key_or_a_command(self):
        for by, rep in ((REL, {"release_also": [MINE[:16]]}), (MINE, {"release_key": REL[:16]}), ("", {"release_key": REL[:16]})):
            said = self.held(by, **rep)[2]
            self.assertNotRegex(said, r"[0-9a-f]{8}|sudo|release-key|-agent\b")
            self.assertNotIn("—", said)
            self.assertLess(len(said.split()), 30)


if __name__ == "__main__":
    unittest.main()
