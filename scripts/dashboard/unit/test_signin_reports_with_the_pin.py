"""A coding agent's sign-in, run as a job on a node, reports to the
controller with the pin the node holds for it: without the pin the report
checked the controller's own certificate against the system's CAs and was
lost, and the row waited for the heartbeat that reads sign-ins."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import agentpkg  # noqa: E402

agent = agentpkg.load("aerieos_agent_signin_pin")


class Node:
    def __init__(self, state):
        self.state = state


class ReportEnv(unittest.TestCase):
    def job(self, state):
        j = agent.Job.__new__(agent.Job)
        j.agent = Node(state)
        return j

    def test_the_address_goes_with_its_pin_the_token_and_the_node(self):
        env = self.job({"controller": "https://10.0.0.5:7681", "pin": "key:sha256:" + "a" * 64, "name": "den"}).report_env(
            {"PATH": "/usr/bin"}, {"token": "t0k"})
        self.assertEqual(env["AERIE_CONTROLLER"], "https://10.0.0.5:7681")
        self.assertEqual(env["AERIE_CONTROLLER_PIN"], "key:sha256:" + "a" * 64)
        self.assertEqual((env["AERIE_TOKEN"], env["AERIE_NODE"], env["AERIE_ROLE"]), ("t0k", "den", "node"))

    def test_a_node_on_plain_http_hands_an_empty_pin_and_what_was_set_stands(self):
        env = self.job({"controller": "http://10.0.0.5:7680"}).report_env({"AERIE_CONTROLLER": "http://other:1"}, {})
        self.assertEqual((env["AERIE_CONTROLLER"], env["AERIE_CONTROLLER_PIN"]), ("http://other:1", ""))
        self.assertNotIn("AERIE_TOKEN", env)


if __name__ == "__main__":
    unittest.main()
