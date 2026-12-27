"""The Containers page asks git only about a project with a row on it: the
store holds every node's instances, and a status of every tree for a page
that lists none of them was time spent on nothing."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import devapp  # noqa: E402


class AsksGitForItsRows(unittest.TestCase):
    def test_a_project_on_another_node_is_not_asked_about(self):
        asked = []
        store = {"web": {"main": {}}, "api": {"main": {}, "next": {"ref": "next"}}}
        # No queue, said here: the page's one job line asks it, and a
        # stand-in another module left behind in this process was asked.
        with mock.patch.object(devapp, "queue", None), \
                mock.patch.object(devapp, "available_cached", lambda: {"on": True}), \
                mock.patch.object(devapp, "containers", lambda: {"error": "", "containers": []}), \
                mock.patch.object(devapp, "_load", lambda: store), \
                mock.patch.object(devapp, "lans", lambda n: set()), \
                mock.patch.object(devapp, "is_file_source", lambda p: False), \
                mock.patch.object(devapp, "_instance_node", lambda p, i: "elsewhere"), \
                mock.patch.object(devapp, "_head", lambda p, i=None: asked.append(("head", p)) or ""), \
                mock.patch.object(devapp, "_dirty", lambda p: asked.append(("dirty", p)) or False):
            got = devapp._overview_here("here")
        self.assertEqual(got["instances"], [])
        self.assertEqual(asked, [], "git was asked about a tree no row on this page is built from")


if __name__ == "__main__":
    unittest.main()
