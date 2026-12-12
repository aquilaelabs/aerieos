"""nodeagents.py: the coding agents on a node, for every agent by one
reading. Which a node holds is its store's to say (its pack's version
there), whether one is being installed is the toolchain job that names it,
and installing or removing one is that job. Held here for an agent this
release carries and for one somebody packed, with the same assertions:
nothing answers differently for how an agent was delivered."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import agents  # noqa: E402
import nodeagents  # noqa: E402

# A coding agent somebody packed, as toolpacks.validate keeps its adapter.
KITE = {"name": "Kite", "product": "Kite CLI", "command": "kitecli", "provider": "Kite Labs",
        "hooks": {"file": ".kite/hooks.json", "shape": "grouped", "payload": "snake",
                  "events": {"pre": "PreToolUse", "prompt": "UserPromptSubmit", "stop": "Stop"}},
        "briefing": {"how": "none"}, "env": {}, "respawn": [], "login": [], "first_prompt": {"how": "none"},
        "signin": {"file": "", "env": ""}, "transcripts": {"dir": "", "file": "", "session_key": ""}, "models": []}


def node(nid="n1", held=None, legacy=(), up=True, dirs=True, **config):
    rep = {"session": {"up": up}, "stores": {"toolchains": {"path": "/store"}}}
    if held is not None:
        rep["toolchain_versions"] = held
    if dirs:
        rep["store_dirs"] = {"top": sorted(held or {})}
    if legacy:
        rep["agents_legacy"] = list(legacy)
    return {"id": nid, "name": "box", "kind": "agent", "live": True, "reported": rep, "config": config}


class Nodes:
    """The node store, as far as this module asks it."""

    def __init__(self, nodes, jobs=()):
        self.nodes, self.jobs, self.killed = {n["id"]: n for n in nodes}, list(jobs), []

    def node(self, nid):
        return self.nodes.get(nid)

    def node_list(self):
        return list(self.nodes.values())

    def jobs_for(self, node_id=None, n=20, type=None, active=False):
        return [j for j in self.jobs if j["node"] == node_id and j["type"] == type]

    def session_kill(self, node_id, name):
        self.killed.append((node_id, name))
        return {"ok": True}


class Toolchains:
    def __init__(self, payload=None):
        self.payload, self.asked = payload or {}, []

    @staticmethod
    def store_known(n):
        rep = n.get("reported") or {}
        return bool(((rep.get("stores") or {}).get("toolchains") or {}).get("path")) and isinstance(rep.get("store_dirs"), dict)

    def payload_for_node(self, nid):
        return self.payload

    def verb(self, action, req, principal):
        self.asked.append((action, req, principal))
        return {"ok": True, "job": "j9", "queued": req["names"]}, 200


class Case(unittest.TestCase):
    # Each test runs for both: one the release carries, and the made-up one.
    def setUp(self):
        p = mock.patch.object(agents, "pack_source", lambda: (("kite", "Kite", KITE),))
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(lambda: agents._packs.update(key=None, rows=()))
        was = {k: getattr(nodeagents, k) for k in ("nodes", "node_sessions", "tmux_base", "toolchains", "audit")}
        self.addCleanup(lambda: [setattr(nodeagents, k, v) for k, v in was.items()])
        self.addCleanup(nodeagents._pressed.clear)
        self.both = (agents.default().id, "kite")
        self.assertIsNotNone(agents.get("kite"))

    def wire(self, nodes, jobs=(), sessions=(), payload=None):
        self.store, self.tc = Nodes(nodes, jobs), Toolchains(payload)
        nodeagents.configure(nodes_module=self.store, node_sessions=lambda: list(sessions),
                             tmux_base=lambda name: name.split("~", 1)[-1] if name.startswith("u_") else name,
                             toolchains_module=self.tc)


class Held(Case):
    def test_a_node_has_an_agent_where_its_store_holds_its_pack(self):
        for a in self.both:
            with self.subTest(agent=a):
                n = node(held={a: "1.2.3"})
                self.assertEqual((nodeagents.version(n, a), nodeagents.has(n, a)), ("1.2.3", True))
                self.assertEqual((nodeagents.version(node(held={}), a), nodeagents.has(node(held={}), a)), ("", False))
                self.assertEqual(nodeagents.version(node(held=["x"]), a), "", "a report that is no map")
                self.assertEqual(nodeagents.version({"reported": {"session": {a: "9.9"}}}, a), "", "a version said any other way is none of its pack's")
                self.assertEqual((nodeagents.version(None, a), nodeagents.has(None, a)), ("", False))

    def test_one_an_earlier_release_installed_is_there_until_it_has_moved(self):
        for a in self.both:
            with self.subTest(agent=a):
                n = node(held={}, legacy=[a])
                self.assertEqual((nodeagents.version(n, a), nodeagents.has(n, a)), ("", True))
                # ...and a node whose agent is still the earlier one says it
                # by its program's name among its session facts.
                older = {"reported": {"session": {"up": True, agents.get(a).command: "1.0 (as it printed it)"}}}
                self.assertEqual((nodeagents.version(older, a), nodeagents.has(older, a)), ("", True))
                self.assertFalse(nodeagents.has(node(held={}), "nobody"))

    def test_a_node_runs_sessions_or_does_not(self):
        self.assertTrue(nodeagents.runs_sessions(node()))
        self.assertFalse(nodeagents.runs_sessions(node(up=False)))
        self.assertFalse(nodeagents.runs_sessions(node(host_only=True)))
        self.assertFalse(nodeagents.runs_sessions({**node(), "kind": "local"}))
        self.assertFalse(nodeagents.runs_sessions(None))


class Updating(Case):
    def job(self, names, action="install", nid="n1"):
        return {"id": "j1", "node": nid, "type": "toolchain", "spec": {"action": action, "names": names}}

    def test_it_is_while_a_toolchain_job_names_it(self):
        for a in self.both:
            other = next(x for x in self.both if x != a)
            with self.subTest(agent=a):
                self.wire([node()], jobs=[self.job([a, "jdk"])])
                self.assertTrue(nodeagents.updating("n1", a))
                self.assertFalse(nodeagents.updating("n1", other), "another agent's job is not this one's")
                self.assertFalse(nodeagents.updating("n2", a), "nor a job on another node")
                self.wire([node()], jobs=[self.job([a], action="remove")])
                self.assertTrue(nodeagents.updating("n1", a))
                self.wire([node()], jobs=[self.job([a], action="check")])
                self.assertFalse(nodeagents.updating("n1", a), "a check moves nothing")
                self.wire([node()], jobs=[{"id": "j2", "node": "n1", "type": "agent-login", "spec": {"agent": a}}])
                self.assertFalse(nodeagents.updating("n1", a))

    def test_a_press_not_yet_queued_counts(self):
        self.wire([node()])
        nodeagents._pressed[("kite", "n1")] = nodeagents.time.time()
        self.assertTrue(nodeagents.updating("n1", "kite"))
        nodeagents._pressed[("kite", "n1")] = nodeagents.time.time() - 600
        self.assertFalse(nodeagents.updating("n1", "kite"))

    def test_a_start_is_held_while_it_is_installed_and_where_the_store_lacks_it(self):
        for a in self.both:
            ag = agents.get(a)
            with self.subTest(agent=a):
                self.wire([node(held={a: "1.0"})])
                self.assertEqual(nodeagents.start_hold("alpha", "n1", a), "")
                self.wire([node(held={a: "1.0"})], jobs=[self.job([a])])
                self.assertEqual(nodeagents.start_hold("alpha", "n1", a),
                                 f"{ag.product} is being installed on box: start {ag.name} on alpha again when its row on the Installed page comes back")
                self.wire([node(held={"jdk": "21"})])
                self.assertEqual(nodeagents.start_hold("alpha", "n1", a), f"{ag.product} is not installed on box: the Library installs it")
                # A node that has not said what its store holds is not evidence of absence.
                self.wire([node(held=None, dirs=False)])
                self.assertEqual(nodeagents.start_hold("alpha", "n1", a), "")
                self.wire([node(held={}, dirs=False)])
                self.assertEqual(nodeagents.start_hold("alpha", "n1", a), "")
                # ...and one that says it, with nothing in it, is.
                self.wire([node(held={})])
                self.assertIn("is not installed on box", nodeagents.start_hold("alpha", "n1", a))
                self.wire([node(held={}, legacy=[a])])
                self.assertEqual(nodeagents.start_hold("alpha", "n1", a), "", "an earlier release's copy still runs")
                self.assertEqual(nodeagents.start_hold("alpha", "nowhere", a), "")
        self.wire([node(held={})])
        self.assertEqual(nodeagents.start_hold("alpha", "n1", "nobody"), "")


class Missing(Case):
    def test_a_node_with_no_agent_at_all_holds_its_starts_and_says_where_one_comes_from(self):
        empty, full, quiet, host = node("n1", held={"jdk": "21"}), node("n2", held={"kite": "1.0"}), node("n3", held=None, dirs=False), \
            node("n4", held={}, host_only=True)
        self.wire([empty, full, quiet, host, {**node("n5", held={}), "kind": "local"}])
        self.assertEqual((nodeagents.missing(empty), nodeagents.missing(full), nodeagents.missing(quiet), nodeagents.missing(host)),
                         (True, False, False, False))
        self.assertEqual(nodeagents.missing_nodes(), {"n1"})
        self.assertEqual(nodeagents.holds(), {"n1": "No coding agent is installed on box: the Library installs one"})
        self.assertEqual(nodeagents.holds(reap=True), {}, "never a hold that ends a session already running")
        self.assertFalse(nodeagents.missing(node(held={}, legacy=[agents.default().id])))


class Sessions(Case):
    def test_only_that_agent_s_sessions_on_that_node_are_ended(self):
        for a in self.both:
            other = next(x for x in self.both if x != a)
            with self.subTest(agent=a):
                rows = [{"name": f"{a}-alpha", "node_id": "n1"}, {"name": f"u_0123abcd~{a}-beta~2", "node_id": "n1", "node_name": f"u_0123abcd~{a}-beta~2"},
                        {"name": f"{other}-alpha", "node_id": "n1"}, {"name": f"{a}-gamma", "node_id": "n2"}, {"name": "shell-alpha", "node_id": "n1"}]
                self.wire([node()], sessions=rows)
                ended = nodeagents.end_sessions("n1", agents.get(a))
                self.assertEqual(ended, [f"{a}-alpha", f"u_0123abcd~{a}-beta~2"])
                self.assertEqual(self.store.killed, [("n1", f"{a}-alpha"), ("n1", f"u_0123abcd~{a}-beta~2")])


class Rows(Case):
    def item(self, a, **more):
        return {"name": a, "label": agents.get(a).name, "installed": True, "version": "1.0", "state": "current",
                "held": {"word": "pinned", "why": "x"}, "downloads": [{"to": "dl/x"}],
                "pack": {"kind": "agent", "agent": True, "version": "1.0", "tier": "vetted"}, **more}

    def test_each_agent_s_row_is_its_pack_s_among_the_node_s_toolchains(self):
        for a in self.both:
            ag = agents.get(a)
            with self.subTest(agent=a):
                n = node(held={a: "1.0"})
                self.wire([n], payload={"items": [self.item(a), {"name": "jdk", "label": "JDK", "installed": True}], "job": {"running": False}})
                (r,) = nodeagents.rows(n)
                self.assertEqual({k: r[k] for k in ("name", "agent", "label", "for", "installed", "here", "latest", "state", "running", "error")},
                                 {"name": a, "agent": a, "label": ag.product, "for": ag.name, "installed": "1.0", "here": True, "latest": "1.0",
                                  "state": "current", "running": False, "error": ""})
                self.assertEqual((r["held"]["word"], r["downloads"]), ("pinned", [{"to": "dl/x"}]))
                # Behind the pack as kept: the version an install brings is the pack's.
                self.tc.payload = {"items": [self.item(a, state="update", pack={"kind": "agent", "version": "1.1"})], "job": {}}
                (r,) = nodeagents.rows(n)
                self.assertEqual((r["installed"], r["latest"], r["state"]), ("1.0", "1.1", "update"))
                # Not there, and its job running.
                self.tc.payload = {"items": [self.item(a, installed=False, version="")], "job": {"running": True, "action": "install", "current": a}}
                (r,) = nodeagents.rows(n)
                self.assertEqual((r["installed"], r["here"], r["state"], r["running"], r["action"]), ("", False, "absent", True, "install"))
                # Its job failed, with why.
                self.tc.payload = {"items": [self.item(a, installed=False)], "job": {"running": False, "action": "install", "failed": [a], "errors": {a: "no network"}}}
                self.assertEqual(nodeagents.rows(n)[0]["error"], "no network")

    def test_the_rows_are_in_the_agents_one_order_and_none_for_a_node_with_no_sessions(self):
        first = agents.default().id
        payload = {"items": [self.item("kite"), self.item(first), {"name": "hexkit", "installed": True, "pack": {"kind": "pack"}}], "job": {}}
        n = node(held={})
        self.wire([n], payload=payload)
        self.assertEqual([r["agent"] for r in nodeagents.rows(n)], [first, "kite"])
        self.assertEqual(nodeagents.rows(node(up=False)), [])
        self.assertEqual(nodeagents.rows(node(host_only=True)), [])


class Verb(Case):
    def test_install_and_remove_are_the_toolchain_job_its_pack_is_installed_by(self):
        for a in self.both:
            with self.subTest(agent=a):
                self.wire([node()])
                for said, action in (("install", "install"), ("update", "install"), ("remove", "remove")):
                    got = nodeagents.verb("user:pat", {"node": "n1", "agent": a, "action": said})
                    self.assertEqual(got, ({"ok": True, "job": "j9", "queued": [a]}, 200))
                    self.assertEqual(self.tc.asked[-1], (action, {"node": "n1", "names": [a]}, "user:pat"))
                self.assertEqual(nodeagents._pressed, {}, "the press is forgotten once the job is the fact")

    def test_what_is_no_press_is_refused_and_nothing_is_queued(self):
        first = agents.default()
        self.wire([node(), node("n2", up=False)])
        for req, why in (({"node": "n1", "agent": "nobody", "action": "install"}, "install or remove, for one of the coding agents"),
                         ({"node": "n1", "agent": "kite", "action": "check"}, "install or remove"),
                         ({"node": "nowhere", "agent": "kite", "action": "install"}, "no such node"),
                         ({"node": "n2", "agent": first.id, "action": "install"}, f"box runs no session account, so there is nowhere for {first.product} to run")):
            payload, status = nodeagents.verb("user:pat", req)
            self.assertEqual(status, 400, req)
            self.assertIn(why, payload["error"])
        self.assertEqual(self.tc.asked, [])


if __name__ == "__main__":
    unittest.main()
