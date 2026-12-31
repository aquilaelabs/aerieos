"""A container compose is replacing is not a part of its instance: while a
service's container is made again the old one stands for a second beside
the new, stopped and renamed to its own id before its name, and a list read
in that second said the row was partly up, 1 of 2."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import devapp  # noqa: E402


def c(name, state):
    return {"name": name, "state": state, "service": "web"}


class Replaced(unittest.TestCase):
    def names(self, cs):
        return [x["name"] for x in devapp._not_replaced(cs)]

    def test_the_old_container_of_a_recreate_is_left_out(self):
        self.assertEqual(self.names([c("0a1b2c3d4e5f_app-web-1", "exited"), c("app-web-1", "running")]), ["app-web-1"])
        self.assertEqual(self.names([c("0a1b2c3d4e5f_app-web-1", "removing"), c("app-web-1", "created")]), ["app-web-1"],
                         "the new one not up yet: the old is still not a part")

    def test_a_part_that_is_down_is_still_a_part(self):
        self.assertEqual(self.names([c("app-web-1", "exited"), c("app-db-1", "running")]), ["app-web-1", "app-db-1"])

    def test_a_name_that_only_looks_like_one_is_kept(self):
        # No container of that name beside it, or it runs: it is itself.
        self.assertEqual(self.names([c("0a1b2c3d4e5f_app-web-1", "exited")]), ["0a1b2c3d4e5f_app-web-1"])
        self.assertEqual(self.names([c("0a1b2c3d4e5f_app-web-1", "running"), c("app-web-1", "running")]),
                         ["0a1b2c3d4e5f_app-web-1", "app-web-1"])


if __name__ == "__main__":
    unittest.main()
