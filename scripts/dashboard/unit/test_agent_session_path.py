"""A session's PATH on a node: the bundle's scripts, what an older release
left pinned, the toolchain store (where every coding agent's pack is), then
the account's own bin folders, then the system's. The account's folders
came before the store, so a copy of an agent a session installed by hand
ran in every session on the node in its pack's place."""
import os
import tempfile
import types
import unittest

import agentpkg  # noqa: E402

agent = agentpkg.load("aerieos_agent_session_path")
agent.log = lambda *a, **k: None


class Order(unittest.TestCase):
    def test_the_store_comes_before_the_account_s_own_bins_and_after_the_pinned(self):
        store, home, into = tempfile.mkdtemp(), tempfile.mkdtemp(), tempfile.mkdtemp()
        saved = (agent.sdk_env, agent.tc_root, agent.legacy.path_dirs)
        self.addCleanup(lambda: (setattr(agent, "sdk_env", saved[0]), setattr(agent, "tc_root", saved[1]),
                                 setattr(agent.legacy, "path_dirs", saved[2])))
        agent.sdk_env = lambda state: {"PATH": f"{store}/claude/bin:{store}/node/bin:/usr/local/bin:/usr/bin",
                                       "HOME": home, "ANDROID_AVD_HOME": "/x"}
        agent.tc_root = lambda state: store
        agent.legacy.path_dirs = lambda: ["/usr/local/lib/old/claude"]
        me = types.SimpleNamespace(state={"pin": "", "name": "box", "node_id": "n1"},
                                   ctl=types.SimpleNamespace(url="https://ctl"),
                                   as_user=lambda env, acct: ("builder", 1000), session_account=lambda: "builder")
        env, _who = agent.Agent.session_env(me, into)
        path = env["PATH"].split(":")
        self.assertEqual(path, [os.path.join(into, "scripts"), "/usr/local/lib/old/claude",
                                f"{store}/claude/bin", f"{store}/node/bin",
                                os.path.join(home, ".local", "bin"), os.path.join(home, ".npm-global", "bin"),
                                "/usr/local/bin", "/usr/bin"])


if __name__ == "__main__":
    unittest.main()
