"""A container written on the Containers page is refused a name that is a
space's, whether or not its maker sees that space: the store keys both
alike. One the maker does not see is said to be taken and nothing more."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import server  # noqa: E402

ANN = {"name": "ann", "uid": "u_1"}


class Asker:
    said = None

    def _who(self):
        return ANN

    def _refused(self, action, project=None):
        return False

    def _refused_on_node(self, action, nid):
        return False

    def _json(self, payload, status=200):
        self.said = (payload, status)


class ContainerName(unittest.TestCase):
    def make(self, name, action="create"):
        a, reached = Asker(), []

        def tab_verb(act, nm, req, seen):
            reached.append((act, nm, seen()))
            return {"ok": True}, 200
        with mock.patch.object(server, "project_names", lambda me: ["Alpha", "Hidden-One"] if me is server.users.ALL else ["Alpha"]), \
                mock.patch.object(server.registry, "is_project", lambda p: p in ("Alpha", "Hidden-One")), \
                mock.patch.object(server.devapp, "owner_of", lambda name, inst: ""), \
                mock.patch.object(server.containers, "tab_verb", tab_verb):
            server.Handler._container(a, {"action": action, "name": name})
        return a.said, reached

    def test_a_hidden_space_s_name_is_taken_and_not_named(self):
        for name in ("hidden-one", "Hidden One", "HIDDEN_ONE"):
            said, reached = self.make(name)
            self.assertEqual(said, ({"error": "hidden-one is taken: a container written here needs a name of its own"}, 400))
            self.assertEqual(reached, [])
            self.assertNotIn("space", said[0]["error"])

    def test_a_free_name_and_a_seen_space_s_go_on_to_the_module(self):
        self.assertEqual(self.make("cache"), (({"ok": True}, 200), [("create", "cache", ["Alpha"])]))
        self.assertEqual(self.make("alpha")[1], [("create", "alpha", ["Alpha"])], "the module names a space the account sees")

    def test_only_a_new_one_is_asked(self):
        self.assertEqual(self.make("hidden-one", action="read")[1], [("read", "hidden-one", ["Alpha"])])


if __name__ == "__main__":
    unittest.main()
