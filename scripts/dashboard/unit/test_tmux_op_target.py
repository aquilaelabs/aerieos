"""A key op the agent is sent names its target after `-t`. One whose argv
ends at the `-t` names none: it is passed over, and the ops after it in the
same poll are still typed, where it used to raise out of the whole turn."""
import unittest
import agentpkg  # noqa: E402

agent = agentpkg.load("tmux_op_target")


class Target(unittest.TestCase):
    def setUp(self):
        self.ran = []
        self.me = agent.Agent.__new__(agent.Agent)
        self.me._tmux = lambda argv: self.ran.append(list(argv)) or "0"

    def typed(self):
        return [a for a in self.ran if a[0] != "display-message"]

    def test_an_argv_that_ends_at_its_target_flag_is_passed_over(self):
        self.me.tmux_ops([{"session": "claude-a", "argv": ["send-keys", "-t"]},
                          {"session": "claude-a", "argv": ["send-keys", "-t", "x", "y", "Enter"]}])
        self.assertEqual(self.typed(), [["send-keys", "-t", "claude-a", "y", "Enter"]])

    def test_the_target_is_the_ops_own_session_whatever_the_argv_says(self):
        self.me.tmux_ops([{"session": "claude-a", "argv": ["copy-mode", "-t", "claude-other"]}])
        self.assertEqual(self.typed(), [["copy-mode", "-t", "claude-a"]])


if __name__ == "__main__":
    unittest.main()
