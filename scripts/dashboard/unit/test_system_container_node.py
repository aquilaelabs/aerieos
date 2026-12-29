"""One of AerieOS's own containers is a service of the node it is on: every
gate on it asks Configure on that node, as starting and stopping it do. Its
log, its shell and its Rebuild, Update, Edit and Remove asked Configure on
every node, so a person who held it on the one node could start a service
there and not read what it logged."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import devapp  # noqa: E402
import server  # noqa: E402


class Users:
    @staticmethod
    def may_node(u, action, nid=""):
        return "" if (action, nid) == ("configure", "n_1") else f"no {action} on {nid}"

    @staticmethod
    def may_instance(u, action, instance="", name=""):
        return f"no {action} on every node"

    @staticmethod
    def may(u, action, project=""):
        return "not asked here"


class OnItsNode(unittest.TestCase):
    def setUp(self):
        self.h = server.Handler.__new__(server.Handler)
        for target, name, value in ((server, "users", Users),
                                    (devapp, "owner_of", lambda name, inst: devapp.SYSTEM),
                                    (devapp, "only_instance", lambda name: "main"),
                                    (devapp, "instance_node", lambda name, inst: "n_1" if name == "nginx" else "")):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.asked = []
        self.h._refused_on_node = lambda action, nid: self.asked.append((action, nid)) or False

    def test_a_log_and_a_shell_ask_the_node_the_service_is_on(self):
        self.assertEqual(self.h._ctr_may({}, "docker-read", devapp.SYSTEM, "n_1"), "")
        self.assertEqual(self.h._ctr_may({}, "terminal", devapp.SYSTEM, "n_2"), "no configure on n_2")
        self.assertEqual(self.h._ctr_may({}, "docker-read", devapp.SYSTEM), "no configure on every node")

    def test_changing_one_asks_its_node_and_making_one_asks_every_node(self):
        self.assertFalse(self.h._devapp_refused({}, "nginx", "rebuild", {}))
        self.assertFalse(self.h._devapp_refused({}, "elsewhere", "update", {}))
        self.assertFalse(self.h._devapp_refused({}, "nginx", "new", {"owner": devapp.SYSTEM}))
        self.assertFalse(self.h._devapp_refused({}, "nginx", "state", {}))
        self.assertEqual(self.asked, [("configure", "n_1"), ("configure", ""), ("configure", "")])


if __name__ == "__main__":
    unittest.main()
