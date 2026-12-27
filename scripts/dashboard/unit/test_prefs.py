"""prefs.py's Also sees setting: which paths a project may be shown on its
node. test/reads.mjs proves the dialog; this proves the rule."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import prefs  # noqa: E402


class Sees(unittest.TestCase):
    def test_a_share_on_the_node_is_a_place(self):
        for p in ("/mnt/media", "/workspace-dev", "/srv/data_1"):
            self.assertEqual(prefs.sees_problem(p), "", p)

    def test_the_machine_and_aerieos_are_never(self):
        for p in ("/etc", "/home/x", "/root", "/workspace", "/proc/1", "/usr/local"):
            self.assertTrue(prefs.sees_problem(p), p)

    def test_a_path_that_is_not_a_plain_absolute_one_is_refused(self):
        for p in ("mnt/media", "/mnt/../etc", "/mnt/me dia", "/mnt/$(x)", ""):
            self.assertTrue(prefs.sees_problem(p), p)

    def test_stored_list_drops_bad_and_repeated_and_caps(self):
        many = [f"/mnt/d{i}" for i in range(prefs.SEES_MAX + 3)]
        got = prefs._sees_of({"sees": ["/mnt/a/", "/mnt/a", "/etc", *many]})
        self.assertEqual(got[0], "/mnt/a")
        self.assertNotIn("/etc", got)
        self.assertEqual(len(got), prefs.SEES_MAX)

    def test_a_record_without_the_setting_sees_nothing(self):
        self.assertEqual(prefs._sees_of({}), [])
        self.assertEqual(prefs._sees_of({"sees": "nope"}), [])


if __name__ == "__main__":
    unittest.main()


class Gpu(unittest.TestCase):
    """The project's GPU setting: on unless somebody said otherwise,
    and stored only when it is not the default."""

    def setUp(self):
        import statefile
        import tempfile
        self.state = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.state, True)
        ws = os.path.join(self.state, "ws")
        os.makedirs(os.path.join(ws, "alpha"))
        self.was = prefs.WORKSPACE if hasattr(prefs, "WORKSPACE") else None
        prefs.configure(write_json=statefile.write_json, state=self.state)

    def test_on_by_default_and_off_when_set(self):
        self.assertEqual((prefs.get("alpha") or {}).get("gpu", "on"), "on")
        r = prefs.set_prefs("alpha", gpu="off")
        self.assertNotIn("error", r or {})
        self.assertEqual(prefs.get("alpha")["gpu"], "off")
        prefs.set_prefs("alpha", gpu="on")
        self.assertEqual((prefs.get("alpha") or {}).get("gpu", "on"), "on")

    def test_anything_else_is_refused(self):
        self.assertIn("error", prefs.set_prefs("alpha", gpu="maybe"))

    def test_coding_agents_are_allowed_until_switched_off(self):
        # Every live agent may run until the project says otherwise, the
        # table's first as any other; one always stays on.
        self.assertEqual((prefs.get("alpha") or {}).get("agents_off", []), [])
        self.assertNotIn("error", prefs.set_prefs("alpha", agents_off="copilot,codex"))
        self.assertEqual(prefs.get("alpha")["agents_off"], ["codex", "copilot"])
        self.assertIn("error", prefs.set_prefs("alpha", agents_off=["nobody"]))
        first = prefs.agents.default().id
        self.assertNotIn("error", prefs.set_prefs("alpha", agents_off=[first]))
        self.assertEqual(prefs.get("alpha")["agents_off"], [first])
        self.assertNotEqual(prefs.get("alpha")["agent_default"], first, "Start opens the first agent left on")
        self.assertIn(prefs.get("alpha")["agent_default"], [a.id for a in prefs.agents.live()])
        every = [a.id for a in prefs.agents.live()]
        self.assertIn("stays on", prefs.set_prefs("alpha", agents_off=every)["error"])
        self.assertEqual(prefs.get("alpha")["agents_off"], [first], "a refused save changes nothing")
        # A record that names them all, however it came to, is read with one left on.
        self.assertEqual(prefs._agents_off({"agents_off": every}), every[1:])
        prefs.set_prefs("alpha", agents_off="")
        self.assertEqual((prefs.get("alpha") or {}).get("agents_off", []), [])

    def test_with_no_agent_installed_start_names_none_and_a_save_is_taken(self):
        # No coding agent comes with AerieOS: an install used without one
        # saves a space's settings as it is, and Start names no agent.
        from unittest import mock  # noqa: PLC0415
        with mock.patch.object(prefs.agents, "rows", lambda: ()):
            self.assertEqual(prefs._agent_default({}), "")
            self.assertEqual(prefs._agent_default({"agent_default": "claude"}), "", "one named that is not installed is not Start's")
            for r in (prefs.set_prefs("alpha", agents_off=[], agent_default=""), prefs.set_prefs("alpha", gpu="off", agent_default="")):
                self.assertNotIn("error", r or {}, r)
            self.assertIn("error", prefs.set_prefs("alpha", agent_default="kite"), "one that is not installed is not named")

    def test_start_opens_claude_unless_the_project_names_another_it_allows(self):
        # The default agent is Claude's and is never written.
        self.assertEqual(prefs.get("alpha")["agent_default"], "claude")
        self.assertNotIn("error", prefs.set_prefs("alpha", agent_default="codex"))
        self.assertEqual(prefs.get("alpha")["agent_default"], "codex")
        self.assertIn("error", prefs.set_prefs("alpha", agent_default="nobody"))
        self.assertNotIn("error", prefs.set_prefs("alpha", agent_default="open"), "Any model is a live agent (R144)")
        prefs.set_prefs("alpha", agent_default="codex")
        # Switching it off puts Start back on Claude.
        prefs.set_prefs("alpha", agents_off="codex")
        self.assertEqual(prefs.get("alpha")["agent_default"], "claude")
        self.assertIn("switched off", prefs.set_prefs("alpha", agent_default="codex")["error"])
        prefs.set_prefs("alpha", agents_off="", agent_default="claude")
        with open(prefs.FILE) as f:
            self.assertNotIn("agent_default", f.read(), "Claude is the default and is never written")

    def test_each_agent_keeps_its_own_model_and_effort_per_person(self):
        # Codex's and Copilot's picks beside Claude's, each from
        # its own list, and a word on no list read as unset.
        got = prefs.set_for_user("u_0000aaaa", "alpha", {"codex_model": "gpt-5.5", "codex_effort": "high",
                                                         "copilot_model": "opus"})
        self.assertEqual((got["codex_model"], got["codex_effort"], got["copilot_model"]), ("gpt-5.5", "high", ""))
        self.assertEqual(prefs.for_user("u_0000aaaa", "alpha")["codex_model"], "gpt-5.5")
        self.assertEqual(prefs.for_user("u_0000bbbb", "alpha")["codex_model"], "")

    def test_any_models_pick_is_saved_read_and_cleared_as_the_others_are(self):
        # Its model is a name as the router lists it, on no list here: it
        # was read and held to its shape, and the save passed it over.
        got = prefs.set_for_user("u_0000aaaa", "alpha", {"open_model": "qwen3-coder:30b", "codex_model": "gpt-5.5"})
        self.assertEqual((got["open_model"], got["codex_model"]), ("qwen3-coder:30b", "gpt-5.5"))
        self.assertEqual(prefs.for_user("u_0000aaaa", "alpha")["open_model"], "qwen3-coder:30b")
        with open(prefs.FILE) as f:
            self.assertIn('"open_model": "qwen3-coder:30b"', f.read())
        self.assertEqual(prefs.for_user("u_0000bbbb", "alpha")["open_model"], "", "one person's, not another's")
        # A save of something else leaves it, a name that is no model's shape unsets it, and "" clears it.
        self.assertEqual(prefs.set_for_user("u_0000aaaa", "alpha", {"reply": "minimal"})["open_model"], "qwen3-coder:30b")
        self.assertEqual(prefs.set_for_user("u_0000aaaa", "alpha", {"open_model": "a model; rm -rf /"})["open_model"], "")
        prefs.set_for_user("u_0000aaaa", "alpha", {"open_model": "llama3.3:70b"})
        self.assertEqual(prefs.set_for_user("u_0000aaaa", "alpha", {"open_model": ""})["open_model"], "")
        self.assertEqual(prefs.for_user("u_0000aaaa", "alpha")["open_model"], "")

    def test_a_setting_that_was_removed_is_not_taken_back(self):
        # The daily snapshot switch and a space's own terminal colors went
        # with state 22: 0 days kept is no snapshot, Profile's colors are
        # every space's. Neither is read, stored or served again.
        self.assertNotIn("snapshots_on", prefs.get("alpha"))
        with self.assertRaises(TypeError):
            prefs.set_prefs("alpha", snapshots_on="off")
        self.assertNotIn("term_scheme", prefs.set_for_user("u_0000aaaa", "alpha", {"term_scheme": "red", "reply": "minimal"}))
        self.assertNotIn("term_scheme", prefs.for_user("u_0000aaaa", "alpha"))
        self.assertNotIn("error", prefs.set_prefs("alpha", snapshot_days=9) or {})
        with open(prefs.FILE) as f:
            kept = f.read()
        self.assertNotIn("snapshots_on", kept)
        self.assertNotIn("term_scheme", kept)


class NodeChanged(unittest.TestCase):
    """The dialog sends every field on every save, so only a change
    to the node is a node change; and the primary counts on its own, not
    only the set (a move onto a node already in the set is a move, seen on
    the dev instance). The stored record is stubbed in the dev instance's
    exact shape: no primary, one node in the set."""
    def setUp(self):
        saved = prefs.get
        self.addCleanup(setattr, prefs, "get", saved)
        prefs.get = lambda project: {"node": "", "nodes": ["n1"]}

    def test_the_same_node_set_sent_back_is_not_a_change(self):
        self.assertFalse(prefs.node_changed("p", {"node": "", "nodes": ["n1"], "git_name": "x"}))
        self.assertFalse(prefs.node_changed("p", {"git_name": "x"}))

    def test_the_primary_moving_within_the_set_is_a_change(self):
        self.assertTrue(prefs.node_changed("p", {"node": "n1", "nodes": ["n1"]}))
        self.assertTrue(prefs.node_changed("p", {"node": "n2"}))
        self.assertTrue(prefs.node_changed("p", {"nodes": ["n1", "n2"]}))


class BuildLocal(unittest.TestCase):
    """Gradle builds on the node's disk unless the project says otherwise:
    on by default, and stored only when turned off."""

    def test_on_unless_turned_off(self):
        self.assertTrue(prefs._clean({})["build_local"])
        self.assertTrue(prefs._clean({"build_local": "yes"})["build_local"])
        self.assertFalse(prefs._clean({"build_local": False})["build_local"])


class Reaches(unittest.TestCase):
    """Also reaches: the addresses a project's sessions
    may still reach where their node filters, each on the nodes it names."""

    def test_an_address_or_an_address_and_port(self):
        for e in ("192.168.1.20", "10.0.0.5:8080", "172.16.3.4:1"):
            self.assertEqual(prefs.reaches_problem(e), "", e)

    def test_what_is_not_one_is_refused_with_why(self):
        for e, why in [("nas.lan", "not an address"), ("192.168.1.0/24", "not an address"),
                       ("300.1.1.1", "0 to 255"), ("127.0.0.1", "this machine"),
                       ("224.0.0.1", "multicast"), ("10.231.0.9", "sessions themselves"),
                       ("1.2.3.4:70000", "port is 1 to 65535")]:
            self.assertIn(why, prefs.reaches_problem(e), e)

    def test_a_bare_address_is_every_node_and_repeats_merge(self):
        got = prefs._reaches_of({"reaches": ["192.168.1.20",
                                             {"addr": "10.0.0.5:8080", "nodes": ["n2"]},
                                             {"addr": "10.0.0.5:8080", "nodes": ["n1"]},
                                             {"addr": "10.0.0.6", "nodes": ["n1"]},
                                             {"addr": "10.0.0.6", "nodes": []},
                                             "nope"]})
        self.assertEqual(got, [{"addr": "192.168.1.20", "nodes": []},
                               {"addr": "10.0.0.5:8080", "nodes": ["n1", "n2"]},
                               {"addr": "10.0.0.6", "nodes": []}])

    def test_each_node_gets_only_what_names_it(self):
        saved = prefs.get
        self.addCleanup(setattr, prefs, "get", saved)
        prefs.get = lambda p: {"reaches": [{"addr": "192.168.1.20", "nodes": []},
                                           {"addr": "10.0.0.5:8080", "nodes": ["n2"]}]}
        self.assertEqual(prefs.reaches_on("x", "n1"), ["192.168.1.20"])
        self.assertEqual(prefs.reaches_on("x", "n2"), ["192.168.1.20", "10.0.0.5:8080"])
