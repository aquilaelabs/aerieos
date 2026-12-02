"""The bell's row for a coding agent's update counts that agent's own
sessions running on the node, which the update ends, not the projects
bound to it (it said 5, 6 or 7 projects with 0 or 1 sessions running), on
the tool it is of; and a coding agent that comes as a pack is on the
coding agents' row, never the toolchains'."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import agents  # noqa: E402
import toolchains  # noqa: E402

NODE = {"id": "n1", "name": "box", "kind": "agent", "state": "online", "live": True, "reported": {}}


class Sessions(unittest.TestCase):
    def bell(self, rows, tracked=("claude",), check=None, packs=(), toolchains_row=()):
        class Nodes:
            @staticmethod
            def node_list(**k):
                return [NODE]

            @staticmethod
            def node_sessions():
                return {"n1": ("box", rows)}

            def __getattr__(self, name):
                return lambda *a, **k: []

        class Claude:
            tracked = staticmethod(lambda: tuple(agents.get(a) for a in tracked))
            behind = staticmethod(lambda n, aid: True)
            updating = staticmethod(lambda nid, aid: False)
            installed = staticmethod(lambda n, aid: "2.0.1")
            latest = staticmethod(lambda aid: {"version": "2.0.2"})
            # What an install brings: the newest, for a recipe that pins no program.
            offered = staticmethod(lambda aid: "2.0.2")

        was = toolchains.nodes, toolchains.last_check, toolchains.agentcode, toolchains.TOOLCHAINS
        toolchains.nodes, toolchains.agentcode = Nodes(), Claude()
        toolchains.last_check = lambda nid: (check or {}, None)
        toolchains.TOOLCHAINS = [*was[3], *packs]
        try:
            bound = {"alpha": "n1", "beta": "n1", "ep.silon": "n1", "gamma": "n1", "far": "n2"}
            # The coding agents' own row (the coding agents'), not the
            # toolchains'.
            self.assertEqual([t["name"] for r in toolchains.attention(bound) if r["kind"] == "toolchain" for t in r["tools"]], list(toolchains_row))
            got = [r for r in toolchains.agent_attention(bound) if r["kind"] == "agents"]
            self.assertEqual([{k: t[k] for k in ("name", "label", "from", "to")} for t in got[0]["tools"]][:1],
                             [{"name": "claude-code", "label": "Claude Code", "from": "2.0.1", "to": "2.0.2"}])
            return got
        finally:
            toolchains.nodes, toolchains.last_check, toolchains.agentcode, toolchains.TOOLCHAINS = was

    def test_no_session_running_counts_none(self):
        (row,) = self.bell([{"name": "shell-alpha"}])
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
        (row,) = self.bell([{"name": "claude-alpha"}, {"name": "codex-beta"}, {"name": "codex-gamma"}], tracked=("claude", "codex"))
        by = {t["name"]: (t["sessions"], t["projects"]) for t in row["tools"]}
        self.assertEqual(by, {"claude-code": (1, ["alpha"]), agents.get("codex").tool: (2, ["beta", "gamma"])})

    def test_a_pack_s_coding_agent_is_on_the_agents_row(self):
        kite = {"name": "kite", "label": "Kite", "pack": {"kind": "agent"}}
        hexkit = {"name": "hexkit", "label": "Hex kit", "pack": {"kind": "pack"}}
        check = {n: {"status": "update", "installed": "1.0", "latest": "1.1"} for n in ("kite", "hexkit")}
        (row,) = self.bell([], check=check, packs=(kite, hexkit), toolchains_row=("hexkit",))
        self.assertEqual([(t["name"], t["from"], t["to"], t["sessions"]) for t in row["tools"]][1:], [("kite", "1.0", "1.1", 0)])


if __name__ == "__main__":
    unittest.main()
