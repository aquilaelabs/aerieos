"""An ended session's token ends with it, when it was the account's last on
its space: a token is an account's on a space and one file holds it for
every session of that account there (each slot, each shell, each repository
of the space), so ending one of several leaves it, and ending the last one,
here or on a node, cuts it for every repository of the space."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import server  # noqa: E402

ADA, BOB = "u_0000000a", "u_0000000b"


class Cut(unittest.TestCase):
    def setUp(self):
        self.here, self.there, self.cut, self.killed = [], [], [], []
        claude = type("A", (), {"session": "claude-", "id": "claude", "name": "Claude"})()

        def of_session(base):
            if base.startswith("claude-") and len(base) > 7:
                return claude, base[7:].split("~")[0]
            return None, ""
        space = {"web": "shop", "api": "shop"}
        for target, name, value in (
                (server, "tmux_sessions", lambda: [{"name": n} for n in self.here]),
                (server, "node_tmux_sessions", lambda: [{"name": n, "node_id": "n_1", "node_name": n, "node": "box"} for n in self.there]),
                (server, "project_names", lambda who: ["web", "api", "solo", "ex.ample"]),
                (server, "tmux_forget", lambda: None),
                (server, "run", self.tmux),
                (server.agents, "of_session", of_session),
                (server.repos, "project_of", lambda p: space.get(p, "")),
                (server.repos, "members", lambda key: [p for p, k in space.items() if k == key]),
                (server.users, "cut_session_tokens", lambda pairs: self.cut.append(sorted(pairs))),
                # No owner, said here: a bare session name is the owner's,
                # and the accounts another module of this process left
                # behind had one, whose token this then cut.
                (server.users, "owner_uid", lambda: ""),
                (server.nodes, "node", lambda nid: {"id": nid, "name": "box", "kind": "agent"} if nid == "n_1" else None),
                (server.nodes, "session_kill", lambda nid, name: self.gone(self.there, name)),
                (server.nodes, "session_kill_wait", lambda nid, name: self.gone(self.there, name))):
            p = mock.patch.object(target, name, value, create=True)
            p.start()
            self.addCleanup(p.stop)

    def gone(self, where, name):
        where.remove(name)
        self.killed.append(name)
        return {"ok": True}

    def tmux(self, argv, timeout=10, **_):
        name = argv[-1].lstrip("=")
        if name in self.here:
            self.gone(self.here, name)
            return {"code": 0, "out": "", "err": ""}
        return {"code": 1, "out": "no such session", "err": ""}

    def test_a_sessions_name_is_read_back_to_its_space(self):
        for name, space in ((f"{ADA}~claude-web", "web"), (f"{ADA}~claude-web~2", "web"), (f"{ADA}~shell-api-3", "api"),
                            (f"{ADA}~claude-ex_ample", "ex.ample"), (f"{ADA}~claude-nothing", ""), (f"{ADA}~signin-claude", ""), ("claude-solo", "solo")):
            self.assertEqual(server.session_space(name), space, name)

    def test_the_last_session_of_an_account_on_a_space_takes_the_token_with_it(self):
        self.here = [f"{ADA}~claude-solo", f"{BOB}~claude-solo"]
        server.end_session(f"{ADA}~claude-solo")
        self.assertEqual(self.cut, [[("solo", ADA)]], "theirs, and not the other account's on the same space")

    def test_one_of_several_leaves_the_token_they_share(self):
        self.here = [f"{ADA}~claude-web", f"{ADA}~claude-web~2", f"{ADA}~shell-web-1"]
        server.end_session(f"{ADA}~claude-web")
        server.end_session(f"{ADA}~claude-web~2")
        self.assertEqual(self.cut, [], "a slot and a shell still hold it")
        server.end_session(f"{ADA}~shell-web-1")
        self.assertEqual(self.cut, [[("api", ADA), ("web", ADA)]], "the last one cuts it for every repository of the space")

    def test_a_session_on_another_repository_of_the_space_or_on_a_node_still_holds_it(self):
        self.here, self.there = [f"{ADA}~claude-web"], [f"{ADA}~claude-api"]
        server.end_session(f"{ADA}~claude-web")
        self.assertEqual(self.cut, [])
        server.end_session(f"{ADA}~claude-api", "n_1")
        self.assertEqual(self.cut, [[("api", ADA), ("web", ADA)]])

    def test_the_same_name_here_and_on_a_node_is_two_sessions(self):
        self.here, self.there = [f"{ADA}~claude-solo"], [f"{ADA}~claude-solo"]
        server.end_session(f"{ADA}~claude-solo", "n_1", wait=True)
        self.assertEqual((self.killed, self.cut), ([f"{ADA}~claude-solo"], []), "the one here goes on")
        server.end_session(f"{ADA}~claude-solo")
        self.assertEqual(self.cut, [[("solo", ADA)]])

    def test_nothing_is_cut_for_a_session_that_was_not_there_or_did_not_end(self):
        self.assertEqual(server.end_session(f"{ADA}~claude-solo").get("gone"), True)
        self.here = [f"{ADA}~claude-solo"]
        with mock.patch.object(server, "run", lambda *a, **k: {"code": 1, "out": "tmux refused", "err": ""}):
            server.end_session(f"{ADA}~claude-solo")
        with mock.patch.object(server.nodes, "session_kill", lambda nid, name: {"error": "the node is away"}):
            self.there = [f"{ADA}~claude-web"]
            server.end_session(f"{ADA}~claude-web", "n_1")
        self.assertEqual(self.cut, [])
        # A session with no account in its name is nobody's token where
        # there is no owner, and the owner's where there is one.
        self.here = ["claude-solo"]
        server.end_session("claude-solo")
        self.assertEqual(self.cut, [])
        self.here = ["claude-solo"]
        with mock.patch.object(server.users, "owner_uid", lambda: BOB):
            server.end_session("claude-solo")
        self.assertEqual(self.cut, [[("solo", BOB)]])

    def test_a_setting_saved_ends_a_session_the_same_way(self):
        self.here = [f"{ADA}~claude-solo"]
        self.assertEqual(server._end_agent(f"{ADA}~claude-solo"), {"ended": True})
        self.there = [f"{ADA}~claude-web"]
        self.assertTrue(server._end_agent(f"{ADA}~claude-web")["ended"])
        self.assertEqual(self.cut, [[("solo", ADA)], [("api", ADA), ("web", ADA)]])


if __name__ == "__main__":
    unittest.main()
