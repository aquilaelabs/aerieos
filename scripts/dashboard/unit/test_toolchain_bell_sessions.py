"""The bell's row for a coding agent's update counts that agent's own
sessions running on the node, which the update ends, not the projects
bound to it (it said 5, 6 or 7 projects with 0 or 1 sessions running), on
the tool it is of; and a coding agent, which is a pack of kind agent
whoever packed it, is on the coding agents' row, never the toolchains'."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import agents  # noqa: E402
import toolchains  # noqa: E402

NODE = {"id": "n1", "name": "box", "kind": "agent", "state": "online", "live": True, "reported": {}}


def pack(name, label):
    return {"name": name, "label": label, "pack": {"kind": "agent"}}


UPDATE = {"status": "update", "installed": "2.0.1", "latest": "2.0.2"}


class Sessions(unittest.TestCase):
    def bell(self, rows, behind=("claude",), packs=(), check=None, toolchains_row=()):
        class Nodes:
            @staticmethod
            def node_list(**k):
                return [NODE]

            @staticmethod
            def node_sessions():
                return {"n1": ("box", rows)}

            def __getattr__(self, name):
                return lambda *a, **k: []

        # The agents this release carries, each its pack's row among the
        # toolchains, and whichever the test adds.
        carried = [pack(a.id, a.name) for a in agents.rows()]
        said = {**{a: UPDATE for a in behind}, **(check or {})}
        was = toolchains.nodes, toolchains.last_check, toolchains.TOOLCHAINS
        toolchains.nodes = Nodes()
        toolchains.last_check = lambda nid: (said, None)
        toolchains.TOOLCHAINS = [*was[2], *carried, *packs]
        try:
            bound = {"alpha": "n1", "beta": "n1", "ep.silon": "n1", "gamma": "n1", "far": "n2"}
            # The coding agents' own row, not the toolchains'.
            self.assertEqual([t["name"] for r in toolchains.attention(bound) if r["kind"] == "toolchain" for t in r["tools"]], list(toolchains_row))
            return [r for r in toolchains.agent_attention(bound) if r["kind"] == "agents"]
        finally:
            toolchains.nodes, toolchains.last_check, toolchains.TOOLCHAINS = was

    def test_no_session_running_counts_none(self):
        (row,) = self.bell([{"name": "shell-alpha"}])
        self.assertEqual([{k: t[k] for k in ("name", "from", "to")} for t in row["tools"]], [{"name": "claude", "from": "2.0.1", "to": "2.0.2"}])
        self.assertEqual(row["sessions"], 0)
        self.assertEqual(row["projects"], [])

    def test_each_running_session_is_counted_and_its_project_named(self):
        (row,) = self.bell([{"name": "claude-alpha"}, {"name": "u_0123abcd~claude-alpha"},
                            {"name": "claude-ep_silon"}, {"name": "shell-beta"}])
        self.assertEqual(row["sessions"], 3)
        self.assertEqual(row["projects"], ["alpha", "ep.silon"])
        # ...said on the tool whose update ends them, too.
        self.assertEqual((row["tools"][0]["sessions"], row["tools"][0]["projects"]), (3, ["alpha", "ep.silon"]))

    def test_each_agent_s_own_sessions_are_counted_on_its_own_tool(self):
        (row,) = self.bell([{"name": "claude-alpha"}, {"name": "codex-beta"}, {"name": "codex-gamma"}], behind=("claude", "codex"))
        by = {t["name"]: (t["sessions"], t["projects"]) for t in row["tools"]}
        self.assertEqual(by, {"claude": (1, ["alpha"]), "codex": (2, ["beta", "gamma"])})

    def test_an_agent_somebody_packed_is_on_the_same_row_and_a_tool_pack_is_not(self):
        kite = pack("kite", "Kite")
        hexkit = {"name": "hexkit", "label": "Hex kit", "pack": {"kind": "pack"}}
        check = {n: {"status": "update", "installed": "1.0", "latest": "1.1"} for n in ("kite", "hexkit")}
        (row,) = self.bell([], behind=(), check=check, packs=(kite, hexkit), toolchains_row=("hexkit",))
        self.assertEqual([(t["name"], t["from"], t["to"], t["sessions"]) for t in row["tools"]], [("kite", "1.0", "1.1", 0)])

    def test_none_behind_is_no_row(self):
        self.assertEqual(self.bell([{"name": "claude-alpha"}], behind=()), [])


if __name__ == "__main__":
    unittest.main()
