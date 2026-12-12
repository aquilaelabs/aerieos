"""The terminal door holds to one argument, read one way: it checked the
first `arg` and stamped and sent every one, and it found a node suffix
anywhere in an argument, so the space it checked was not always the space
it sent."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import server  # noqa: E402


class OneArgument(unittest.TestCase):
    def test_more_than_one_is_refused(self):
        self.assertTrue(server.term_args_refused(["claude:mine", "claude:victim"]))
        self.assertEqual(server.term_args_refused(["claude:mine"]), "")
        self.assertEqual(server.term_args_refused([]), "")

    def test_a_node_is_a_suffix_of_the_argument(self):
        self.assertEqual(server._arg_node("claude:web:n:n_1"), "n_1")
        self.assertEqual(server._arg_node("claude:web:n:n_1:r:abc"), "n_1")
        self.assertEqual(server._arg_node("claude:n:x:victim"), "", "the space n, not a node x")
        self.assertEqual(server._ARG_NODE.sub("", "claude:n:x:victim"), "claude:n:x:victim")
        self.assertEqual(server._ARG_NODE.sub("", "claude:web:n:n_1:r:abc"), "claude:web:r:abc")

    def test_the_space_checked_is_the_space_sent(self):
        for arg in ("claude:web", "claude:web:n:n_1", "claude:web~2:n:n_1:r:abc", "shell:web", "u:u_0000000a:claude:web:n:n_1"):
            self.assertEqual(server.term_args_refused([arg]), "", arg)
        # Read with its node on, this names the space n; sent with it off, none.
        self.assertTrue(server.term_args_refused(["claude:n:x"]))


if __name__ == "__main__":
    unittest.main()
