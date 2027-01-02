"""A node's agent behind this controller inside its window is updated by the
controller itself once the node is idle; one with a job in flight is
left until it is idle, one from another window is the operator's press, an
attempt is not repeated within AUTO_UPDATE_EVERY, and a node that will
refuse the build for want of a release's signature is not sent it unasked."""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import nodes  # noqa: E402


class World(unittest.TestCase):
    """One enrolled node and what this controller ships."""

    def setUp(self):
        nodes.configure(state=tempfile.mkdtemp())
        nodes._auto_tried.clear()
        # An unsigned build unless a test says otherwise, and never whatever
        # stands in the tree's own scripts/agent/agent.sig: another test of
        # this tier signs the tree's agent there for a moment
        # (test_agent_release_sig), under a key of its own, and a test here
        # that named a signature and no key read that key as the build's, a
        # key its node had not pinned, so nothing was sent (three tests
        # failing in a whole run and passing alone).
        for name, said in (("agent_sig", lambda digest=None: ""), ("agent_sig_key", lambda: ""), ("agent_spare_said", dict)):
            p = mock.patch.object(nodes, name, said)
            p.start()
            self.addCleanup(p.stop)
        mint = nodes.enroll_mint("user:test", "box")
        nodes.enroll(nodes.authenticate(mint["token"]), {"cpu": 2, "mem_mb": 4096, "arch": "x86_64",
                                                         "system": "linux", "session": {"up": True, "user": "b"}},
                     "box.lan", user="bb")
        self.nid = mint["id"]
        self.ours = nodes.agent_file()

    def runs(self, version):
        nodes._exec("UPDATE nodes SET agent = json_set(agent, '$.digest', ?, '$.version', ?) WHERE id = ?",
                    ("sha256:" + "0" * 64, version, self.nid))

    def queued(self):
        return [j for j in nodes.jobs_for(node_id=self.nid, n=10, active=True) if j.get("type") == "self-update"]

    def job(self, jid, type, state, spec="{}"):
        nodes._exec("INSERT INTO jobs (id, type, project, requested_by, placement, source, spec, outputs, "
                    "state, node, queued) VALUES (?, ?, '', 'test', '{}', '{}', ?, '[]', ?, ?, ?)",
                    (jid, type, spec, state, self.nid, int(time.time())))

    def pins(self, unsigned_ok=False):
        nodes._exec("UPDATE nodes SET reported = json_set(reported, '$.release_key', ?, '$.unsigned_ok', json(?)) WHERE id = ?",
                    ("2eb9add8c0659630", "true" if unsigned_ok else "false", self.nid))


class AutoUpdate(World):
    def test_an_idle_node_behind_inside_the_window_is_updated(self):
        self.runs(self.ours["version"])
        self.assertTrue(nodes.agent_stale(nodes.node(self.nid)), "the same number, another file: behind")
        self.assertTrue(nodes.auto_update(self.nid))
        self.assertEqual(len(self.queued()), 1)
        self.assertIsNone(nodes.auto_update(self.nid), "not asked again while one is queued, nor within the wait")

    def test_a_busy_node_waits_and_another_window_is_the_operators(self):
        self.runs(self.ours["version"])
        for state in ("running", "assigned"):
            self.job("j_busy", "exec", state)
            self.assertIsNone(nodes.auto_update(self.nid), f"a job {state}: left until the node is idle")
            nodes._exec("DELETE FROM jobs WHERE id = 'j_busy'")
            nodes._auto_tried.clear()
        self.runs("0.1.1")
        with mock.patch.object(nodes, "agent_stale", lambda n: "behind"):
            self.assertIsNone(nodes.auto_update(self.nid), "another window ends sessions: the operator presses it")
        self.runs("harness")
        self.assertIsNone(nodes.auto_update(self.nid), "a version with no window is no proof of the same one")
        self.assertEqual(self.queued(), [])

    def test_a_job_left_queued_does_not_keep_the_update_back_and_goes_after_it(self):
        # A toolchain job queued for the node when the controller was
        # updated: the agent behind is handed nothing but its update, so
        # the update is queued past the job, handed over first, and the job
        # follows once the node runs this controller's agent.
        self.runs(self.ours["version"])
        self.job("j_tool", "toolchain", "queued", spec='{"action": "install", "names": ["go"]}')
        self.assertTrue(nodes.agent_stale(nodes.node(self.nid)))
        self.assertIsNone(nodes.job_next(self.nid, 0), "the job is not handed to an agent behind")
        self.assertTrue(nodes.auto_update(self.nid), "a job only queued does not keep the update back")
        self.assertEqual(len(self.queued()), 1)
        got = nodes.job_next(self.nid, 0)
        self.assertEqual((got or {}).get("type"), "self-update", "the update is handed over first")
        self.assertEqual(nodes._rows("SELECT state FROM jobs WHERE id = 'j_tool'")[0]["state"], "queued")
        self.assertIsNone(nodes.job_next(self.nid, 0), "and the job waits behind it while it runs")
        # The node says hello on the build this controller ships.
        nodes.job_result(self.nid, got["id"], "succeeded", 0, "")
        nodes._exec("UPDATE nodes SET agent = json_set(agent, '$.digest', ?) WHERE id = ?", (self.ours["digest"], self.nid))
        self.assertEqual((nodes.job_next(self.nid, 0) or {}).get("id"), "j_tool", "the job left queued runs after the update")

    def test_an_update_that_installed_its_file_dates_the_agent_it_installed(self):
        # The end of the update writes the new digest before the new agent's
        # hello does, so the date is written with it: left to the hello,
        # which finds the digest already there, an older agent's date stood.
        self.runs(self.ours["version"])
        nodes._exec("UPDATE nodes SET agent = json_set(agent, '$.built', '2026-11-08T03:00Z') WHERE id = ?", (self.nid,))
        self.assertTrue(nodes.auto_update(self.nid))
        got = nodes.job_next(self.nid, 0)
        with mock.patch.dict(os.environ, {"AERIE_IMAGE_BUILT": "2026-12-10T14:51Z"}):
            nodes.job_result(self.nid, got["id"], "succeeded", 0, "")
            ag = nodes._node(self.nid)["agent"]
            self.assertEqual((ag["digest"], ag["built"]), (self.ours["digest"], "2026-12-10T14:51Z"))
            # ...and the hello after it keeps that date.
            nodes.agent_built(ag, self.ours["digest"], self.ours["digest"], "2026-12-11T00:00Z")
            self.assertEqual(ag["built"], "2026-12-10T14:51Z")
        # An update to an agent this controller does not ship (its sources
        # moved since) leaves no date rather than the old one.
        nodes._exec("UPDATE nodes SET agent = json_set(agent, '$.digest', 'sha256:old') WHERE id = ?", (self.nid,))
        nodes._exec("UPDATE jobs SET state = 'running', spec = json_set(spec, '$.digest', 'sha256:other') WHERE id = ?", (got["id"],))
        nodes.job_result(self.nid, got["id"], "succeeded", 0, "")
        self.assertNotIn("built", nodes._node(self.nid)["agent"])

    def test_a_refusal_for_an_agent_behind_says_press_only_where_a_press_is_what_sends_it(self):
        # Inside the window the controller sends the update by itself: the
        # line a refused job carries says to try again, not to press.
        self.runs(self.ours["version"])
        n = nodes.node(self.nid)
        self.assertTrue(nodes.auto_due(n))
        self.assertEqual(nodes.agent_stale(n), f"box runs an older build of agent {self.ours['version']}: "
                                               "it updates itself once it is idle, so try again shortly")
        major, minor, build = (int(x) for x in self.ours["version"].split("."))
        self.runs(f"{major}.{minor}.{max(0, build - 1)}")
        self.assertRegex(nodes.agent_stale(nodes.node(self.nid)), r"this controller ships \S+: it updates itself once it is idle, so try again shortly$")
        # A build it went back from is a person's press, and so is a
        # version that names no window.
        with mock.patch.object(nodes, "went_back", lambda n: "it did not start there"):
            self.assertFalse(nodes.auto_due(nodes.node(self.nid)))
            self.assertRegex(nodes.agent_stale(nodes.node(self.nid)), r": press Update agent on its row first$")
        self.runs("harness")
        self.assertRegex(nodes.agent_stale(nodes.node(self.nid)), r": press Update agent on its row first$")

    def test_kept_for_a_press_nothing_is_sent_unasked_and_the_press_still_sends_it(self):
        # Controller settings, Node agents: When I press. The line a refused
        # job carries says to press, a busy refusal is not promised another
        # try, and a person's press sends the update as it always did.
        self.runs(self.ours["version"])
        with mock.patch.object(nodes, "agent_updates", lambda: "press"):
            n = nodes.node(self.nid)
            self.assertEqual(nodes.update_way_of(n), "press")
            self.assertFalse(nodes.auto_due(n))
            self.assertIsNone(nodes.auto_update(self.nid))
            self.assertEqual(self.queued(), [])
            self.assertRegex(nodes.agent_stale(n), r": press Update agent on its row first$")
            self.assertEqual(nodes._update_again(self.nid), "not retried; press Update agent again when they finish")
            self.assertTrue(nodes.node_update_agent("user:test", self.nid).get("ok"))
            self.assertEqual(len(self.queued()), 1)

    def test_a_nodes_own_choice_holds_over_the_installs_either_way(self):
        self.runs(self.ours["version"])
        # Every node by itself, this one at a press.
        self.assertEqual(nodes.node_agent_updates("user:test", self.nid, "press").get("in_force"), "press")
        self.assertFalse(nodes.auto_due(nodes.node(self.nid)))
        self.assertIsNone(nodes.auto_update(self.nid))
        # Every node at a press, this one by itself.
        with mock.patch.object(nodes, "agent_updates", lambda: "press"):
            self.assertEqual(nodes.node_agent_updates("user:test", self.nid, "auto").get("in_force"), "auto")
            self.assertTrue(nodes.auto_due(nodes.node(self.nid)))
            self.assertTrue(nodes.auto_update(self.nid))
            self.assertEqual(len(self.queued()), 1)
            # Nothing of its own again: the install's.
            r = nodes.node_agent_updates("user:test", self.nid, "")
            self.assertEqual((r.get("way"), r.get("in_force")), ("", "press"))
            self.assertNotIn("agent_updates", nodes.node(self.nid).get("config") or {})

    def test_a_choice_that_is_no_choice_is_refused_and_changes_nothing(self):
        for odd in ("never", "AUTO", "1", "auto press"):
            self.assertIn("auto (by itself when idle), press", nodes.node_agent_updates("user:test", self.nid, odd).get("error", ""), odd)
        self.assertNotIn("agent_updates", nodes.node(self.nid).get("config") or {})
        self.assertEqual(nodes.node_agent_updates("user:test", "n_none", "press"), {"error": "no such node"})
        # A setting that reads as neither (a file written by hand) is the default.
        with mock.patch.object(nodes, "agent_updates", lambda: "sometimes"):
            self.assertEqual(nodes.update_way_of(nodes.node(self.nid)), "auto")

    def test_a_paused_node_is_promised_no_update(self):
        # It is handed nothing, its own update included: none is queued,
        # and its bell row does not say it updates itself.
        self.runs(self.ours["version"])
        for state in ("draining",):
            nodes._exec("UPDATE nodes SET state = ? WHERE id = ?", (state, self.nid))
            self.assertFalse(nodes.auto_due(nodes.node(self.nid)), state)
            self.assertIsNone(nodes.auto_update(self.nid), state)
            self.assertEqual(self.queued(), [])
            self.assertEqual(nodes._auto_tried, {}, "and no try is counted against it")
            with mock.patch.object(nodes, "node_list", lambda: [{**nodes.node(self.nid), "live": True}]):
                row = next(a for a in nodes.attention({}) if a.get("id") == self.nid)
            self.assertEqual((row["auto"], row["paused"]), (False, "paused"))
        nodes._exec("UPDATE nodes SET state = 'online' WHERE id = ?", (self.nid,))
        with mock.patch.object(nodes, "node_list", lambda: [{**nodes.node(self.nid), "live": True}]):
            row = next(a for a in nodes.attention({}) if a.get("id") == self.nid)
        self.assertEqual((row["auto"], row["paused"]), (True, ""))
        self.assertTrue(nodes.auto_update(self.nid))

    def test_a_node_taking_only_signed_updates_is_not_sent_an_unsigned_build_by_itself(self):
        # It refuses it, and asked again it refuses it again: a failed job
        # every two minutes on a controller built from a branch.
        self.runs(self.ours["version"])
        self.pins()
        with mock.patch.object(nodes, "agent_sig", lambda digest=None: ""):
            self.assertIn("signed", nodes.unsigned_refused(nodes.node(self.nid)))
            self.assertIsNone(nodes.auto_update(self.nid))
            self.assertEqual(self.queued(), [], "nothing queued for a node that will refuse it")
            row = next(a for a in nodes.attention({}) if a.get("id") == self.nid) if nodes.node(self.nid).get("live") else None
            if row:
                self.assertFalse(row["auto"])
                self.assertIn("signed", row["held"])
            # Nor on a person's press: the job could only fail
            # there, and what keeps it is said where the press was, and in
            # every line that says the node is behind.
            said = nodes.node_update_agent("user:test", self.nid)
            self.assertFalse(said.get("job"))
            self.assertEqual(said.get("error"), "box refuses this controller's agent: the build is unsigned")
            self.assertEqual(nodes.agent_stale(nodes.node(self.nid)),
                             f"box runs agent {self.ours['version']} and refuses this controller's build of "
                             f"{self.ours['version']}: the build is unsigned")
            self.assertNotIn("Update agent", nodes.agent_stale(nodes.node(self.nid)))
            with mock.patch.object(nodes, "turns_of", lambda n: []):
                row = nodes.tab_view([nodes.node(self.nid)], True)["nodes"][0]
            self.assertEqual(row.get("update_held"), "the build is unsigned")
            self.assertEqual(self.queued(), [])

    def test_a_session_s_job_on_a_node_that_refuses_the_build_does_not_wait_for_it(self):
        # bb waits up to 150 s for an update the controller sends by itself
        # where agent_behind is true (bbapi._agent_wait): none comes here.
        self.runs(self.ours["version"])
        self.pins()
        with mock.patch.object(nodes, "agent_sig", lambda digest=None: ""):
            got = nodes.job_add("user:test", {"node": self.nid}, "exec", {"cmd": ["true"]})
        self.assertFalse(got.get("agent_behind"), got)
        self.assertIn("refuses this controller's build", got.get("error", ""))
        with mock.patch.object(nodes, "agent_sig", lambda digest=None: "ab" * 64):
            got = nodes.job_add("user:test", {"node": self.nid}, "exec", {"cmd": ["true"]})
        self.assertTrue(got.get("agent_behind"), "a build it takes is worth the wait")

    def test_a_node_that_trusts_another_key_than_the_build_s_is_known_and_said_everywhere(self):
        # A signed build the node trusts none of the keys of: nothing is
        # sent by itself or on a press, no session waits for an update,
        # and every line says what keeps it and the way out.
        self.runs(self.ours["version"])
        self.pins()
        rel = "ab" * 32
        with mock.patch.object(nodes, "agent_sig", lambda digest=None: "ab" * 64), \
                mock.patch.object(nodes, "agent_sig_key", lambda: rel), \
                mock.patch.object(nodes.enrollscript, "release_keys", lambda: [rel]):
            n = nodes.node(self.nid)
            self.assertEqual(nodes.build_refused(n), nodes.BUILD_OTHER_KEY)
            self.assertIsNone(nodes.auto_update(self.nid))
            self.assertEqual(self.queued(), [], "nothing queued for a node that will refuse it")
            said = nodes.node_update_agent("user:test", self.nid)
            self.assertFalse(said.get("job"))
            way = "it trusts a different key than the one this build is signed under; " \
                  "its Enroll script, run again on that machine, pins this controller's key"
            self.assertEqual(said.get("error"), f"box refuses this controller's agent: {way}")
            self.assertEqual(nodes.agent_stale(n), f"box runs agent {self.ours['version']} and refuses this controller's build of "
                                                   f"{self.ours['version']}: {way}")
            self.assertNotIn("Update agent", nodes.agent_stale(n))
            got = nodes.job_add("user:test", {"node": self.nid}, "exec", {"cmd": ["true"]})
            self.assertFalse(got.get("agent_behind"), "no wait for an update that is never sent")
            self.assertIn("Enroll script", got.get("error", ""))
            with mock.patch.object(nodes, "turns_of", lambda n: []):
                row = nodes.tab_view([nodes.node(self.nid)], True)["nodes"][0]
            self.assertEqual((row.get("update_held"), row.get("update_way")), (nodes.BUILD_OTHER_KEY, nodes.WAY_ENROLL))
            with mock.patch.object(nodes, "node_list", lambda: [{**nodes.node(self.nid), "live": True}]):
                bell = next(a for a in nodes.attention({}) if a.get("id") == self.nid)
            self.assertEqual((bell["auto"], bell["held"], bell["way"]), (False, nodes.BUILD_OTHER_KEY, nodes.WAY_ENROLL))
            self.assertEqual(self.queued(), [])
            # Signed under the key it pinned, it is sent as ever.
            with mock.patch.object(nodes, "agent_sig_key", lambda: "2eb9add8c0659630" + "0" * 48):
                with mock.patch.object(nodes, "node_list", lambda: [{**nodes.node(self.nid), "live": True}]):
                    bell = next(a for a in nodes.attention({}) if a.get("id") == self.nid)
                self.assertEqual((bell["auto"], bell["held"], bell["way"]), (True, "", ""))
                self.assertTrue(nodes.auto_update(self.nid))

    def test_with_a_signature_or_unsigned_builds_allowed_it_is_sent(self):
        self.runs(self.ours["version"])
        self.pins()
        with mock.patch.object(nodes, "agent_sig", lambda digest=None: "ab" * 64):
            self.assertEqual(nodes.unsigned_refused(nodes.node(self.nid)), "")
            self.assertTrue(nodes.auto_update(self.nid), "a signed build is sent to a node that pinned the key")
        nodes._auto_tried.clear()
        for j in self.queued():
            nodes.job_result(self.nid, j["id"], "failed", 75, "busy")
        self.pins(unsigned_ok=True)
        with mock.patch.object(nodes, "agent_sig", lambda digest=None: ""):
            self.assertEqual(nodes.unsigned_refused(nodes.node(self.nid)), "")
            self.assertTrue(nodes.auto_update(self.nid), "its console allows unsigned builds")

    def test_a_signature_the_node_refused_is_not_sent_again_until_the_build_moves(self):
        self.runs(self.ours["version"])
        job = nodes.auto_update(self.nid)
        self.assertTrue(job)
        nodes.job_result(self.nid, self.queued()[0]["id"], "failed", 77,
                         "refused: the signature is not the release key's. This node takes only updates signed by it")
        nodes._auto_tried.clear()
        self.assertEqual(nodes.unsigned_refused(nodes.node(self.nid)), "the signature is not the release key's",
                         "one phrase of what it said, for the row")
        self.assertIsNone(nodes.auto_update(self.nid), "the same build, the same answer: not asked again")
        self.assertEqual(self.queued(), [])
        # Another build is another question.
        other = dict(self.ours, digest="sha256:" + "1" * 64)
        with mock.patch.object(nodes, "agent_file", lambda: other):
            self.assertEqual(nodes.unsigned_refused(nodes.node(self.nid)), "")


class AgentDir(unittest.TestCase):
    def test_the_agent_shipped_is_another_folder_only_in_the_source_tree(self):
        # Every node runs what this controller ships as root: a folder an
        # install's environment names is never it.
        import importlib
        import seams
        tree = os.path.normpath(os.path.join(HERE, "..", "..", "agent"))
        try:
            with mock.patch.dict(os.environ, {"AERIE_AGENT_DIR": "/tmp/planted-agent"}):
                with mock.patch.object(seams, "IN_TREE", False):
                    importlib.reload(nodes)
                    self.assertEqual(os.path.normpath(str(nodes.AGENT_DIR)), tree)
                with mock.patch.object(seams, "IN_TREE", True):
                    importlib.reload(nodes)
                    self.assertEqual(str(nodes.AGENT_DIR), "/tmp/planted-agent", "a test world's own copy, in the tree")
        finally:
            importlib.reload(nodes)


class Newer(World):
    """A controller gone back to an older image (a backup restored under
    one), its nodes still on the signed agents the newer one sent them: a
    node that pinned a release key refuses an older agent, so one sent was
    a failed job, and the node was held for good, its spaces waiting."""

    def ahead(self, window=False):
        major, minor, build = (int(x) for x in self.ours["version"].split("."))
        return f"{major}.{minor + 1}.0" if window else f"{major}.{minor}.{build + 3}"

    def row(self):
        with mock.patch.object(nodes, "node_list", lambda: [{**nodes.node(self.nid), "live": True}]):
            return next((r for r in nodes.attention({}) if r.get("id") == self.nid), None)

    def test_a_newer_build_in_the_window_is_current(self):
        self.runs(self.ahead())
        self.pins()
        n = nodes.node(self.nid)
        self.assertEqual(nodes.agent_newer(n), "build")
        self.assertEqual(nodes.agent_stale(n), "", "nothing is removed inside a window: it works with this controller")
        self.assertIsNone(nodes.auto_update(self.nid))
        self.assertEqual(self.queued(), [], "the older build is not sent to be refused")
        self.assertIsNone(self.row(), "and the bell says nothing of it")
        r = nodes.job_add("user:test", {"node": self.nid}, "toolchain", {"action": "install", "names": ["go"]})
        self.assertTrue(r.get("ok"), r)

    def test_its_refusal_of_the_older_bundle_is_no_bell_row(self):
        # Gone back, a node on a newer agent refuses the older bundle and
        # keeps the newer one it has: no news. Refused for anything else, or
        # by a node that is not ahead, the row stands.
        self.runs(self.ahead())
        serving = "sha256:" + "a" * 64
        # As an agent reports it: the refusal's cause alone (its release.BUNDLE_OLDER).
        said = f"its files are {nodes.AGENT_OLDER}"
        rec = nodes.node(self.nid)
        rec.setdefault("reported", {})["bundle_refused"] = {"digest": serving, "why": said}
        with mock.patch.object(nodes, "node_list", lambda: [{**rec, "live": True}]), \
                mock.patch.object(nodes, "bundle_digest", lambda: serving), mock.patch.object(nodes, "node", lambda nid: rec):
            self.assertEqual(nodes.bundle_attention(), [])
            rec["reported"]["bundle_refused"]["why"] = "it is not signed by a key this node trusts"
            self.assertEqual([r["kind"] for r in nodes.bundle_attention()], ["bundle-refused"])
            rec["reported"]["bundle_refused"]["why"] = said
            rec["agent"] = {**(rec.get("agent") or {}), "version": self.ours["version"]}
            self.assertEqual([r["kind"] for r in nodes.bundle_attention()], ["bundle-refused"], "a node not ahead still says it")

    def test_one_from_a_newer_window_is_held_and_said_as_newer(self):
        self.runs(self.ahead(window=True))
        n = nodes.node(self.nid)
        self.assertEqual(nodes.agent_newer(n), "window")
        why = nodes.agent_stale(n)
        self.assertIn("newer than this controller works with", why)
        self.assertNotIn("too old", why)
        self.assertIsNone(nodes.auto_update(self.nid))
        row = self.row()
        self.assertTrue(row["window"] and row["newer"], row)

    def test_an_older_window_and_build_are_behind_as_ever(self):
        major, minor, build = (int(x) for x in self.ours["version"].split("."))
        for v, gap in ((f"{major}.{minor}.{max(0, build - 1)}", False), (f"{major}.{max(0, minor - 1)}.{build + 50}", True)):
            self.runs(v)
            n = nodes.node(self.nid)
            self.assertEqual(nodes.agent_newer(n), "", v)
            self.assertTrue(nodes.agent_stale(n), v)
            self.assertEqual(nodes.agent_gap(n), gap, v)
        self.runs("harness")
        self.assertEqual(nodes.agent_newer(nodes.node(self.nid)), "", "a version with no window is neither")

    def test_from_1_0_the_window_is_the_major_so_no_minor_ends_a_nodes_sessions(self):
        self.assertEqual([nodes.agent_window(v) for v in ("0.9.570", "0.10.600", "1.0.700", "1.3.812", "2.0.900", "harness", "")],
                         ["0.9", "0.10", "1", "1", "2", "", ""])
        self.assertEqual((nodes.window_moves("0.9.570"), nodes.window_moves("1.0.700"), nodes.window_moves("harness")),
                         (("minor", "major"), ("major",), ("minor", "major")))
        with mock.patch.object(nodes, "agent_file", lambda: {**self.ours, "version": "1.2.900"}):
            for v, gap, newer in (("1.0.850", False, ""), ("1.2.899", False, ""), ("1.4.950", False, "build"),
                                  ("0.9.570", True, ""), ("2.0.1000", True, "window")):
                self.runs(v)
                n = nodes.node(self.nid)
                self.assertEqual((nodes.agent_gap(n), nodes.agent_newer(n)), (gap, newer), v)

    def test_a_refusal_for_its_age_says_so_on_the_bell(self):
        self.runs(self.ours["version"])
        self.pins()
        with mock.patch.object(nodes, "agent_sig", lambda digest=None: "ab" * 64):
            self.assertTrue(nodes.auto_update(self.nid))
            nodes.job_result(self.nid, self.queued()[0]["id"], "failed", 77, nodes.AGENT_OLDER)
            row = self.row()
        self.assertTrue(row["older"], row)
        self.assertFalse(row["auto"])

    def test_the_age_phrase_is_the_agents(self):
        import agentpkg  # noqa: PLC0415
        self.assertEqual(nodes.AGENT_OLDER, agentpkg.load("auto_update_older").module("release").OLDER)


class OneNodeFirst(World):
    """Controller settings, Node agents, One node first: an update sent
    unasked goes to one node, and to the rest once that node has been heard
    on the new agent for ten minutes."""

    def setUp(self):
        super().setUp()
        mint = nodes.enroll_mint("user:test", "shed")
        nodes.enroll(nodes.authenticate(mint["token"]), {"cpu": 2, "mem_mb": 4096, "arch": "x86_64",
                                                         "system": "linux", "session": {"up": True, "user": "b"}},
                     "shed.lan", user="bb")
        self.two = mint["id"]
        self.pick = ""
        p = mock.patch.object(nodes, "agent_first", lambda: (True, self.pick))
        p.start()
        self.addCleanup(p.stop)
        for nid in (self.nid, self.two):
            self.behind(nid)

    def behind(self, nid):
        nodes._exec("UPDATE nodes SET agent = json_set(agent, '$.digest', ?, '$.version', ?) WHERE id = ?",
                    ("sha256:" + "0" * 64, self.ours["version"], nid))

    def on_it(self, nid, since, seen=0):
        """This node on the agent shipped, first heard `since` seconds ago and last heard `seen` ago."""
        now = int(time.time())
        nodes._exec("UPDATE nodes SET agent = json_set(agent, '$.digest', ?, '$.since', ?, '$.last_seen', ?) WHERE id = ?",
                    (self.ours["digest"], now - since, now - seen, nid))
        nodes._exec("UPDATE jobs SET state = 'succeeded' WHERE node = ? AND type = 'self-update'", (nid,))

    def sent(self, nid):
        return [j for j in nodes.jobs_for(node_id=nid, n=10, active=True) if j.get("type") == "self-update"]

    def wait(self, nid):
        return nodes.first_wait(nodes._node(nid))

    def test_the_node_that_went_first_says_what_waits_for_it(self):
        self.assertEqual(nodes.first_leads(nodes._node(self.nid)), "", "behind itself, it leads nothing")
        self.on_it(self.nid, since=240)
        self.assertEqual(nodes.first_leads(nodes._node(self.nid)),
                         "first on this agent: 1 more node is sent it once this one has run it 6 more minutes")
        self.assertEqual(nodes.first_leads(nodes._node(self.two)), "", "the waiting node says its own wait, not this")
        # A node kept for a press waits for nobody, so nothing hangs on the first.
        nodes.node_agent_updates("user:test", self.two, "press")
        self.assertEqual(nodes.first_leads(nodes._node(self.nid)), "")
        nodes.node_agent_updates("user:test", self.two, "")
        # Its ten minutes over, or the setting off: nothing to say.
        self.on_it(self.nid, since=nodes.FIRST_SETTLE_S + 5)
        self.assertEqual(nodes.first_leads(nodes._node(self.nid)), "")
        self.on_it(self.nid, since=240)
        with mock.patch.object(nodes, "agent_first", lambda: (False, "")):
            self.assertEqual(nodes.first_leads(nodes._node(self.nid)), "")
        # The rest sent it after the first one's ten minutes are first of nothing:
        # every node is on it, and a node on it waits for nobody.
        self.on_it(self.nid, since=nodes.FIRST_SETTLE_S + 60)
        self.on_it(self.two, since=120)
        self.assertEqual((nodes.first_leads(nodes._node(self.two)), nodes.first_leads(nodes._node(self.nid))), ("", ""))

    def test_off_every_idle_node_is_sent_it_as_before(self):
        with mock.patch.object(nodes, "agent_first", lambda: (False, "")):
            self.assertTrue(nodes.auto_update(self.nid))
            self.assertTrue(nodes.auto_update(self.two))
            self.assertEqual((self.wait(self.nid), self.wait(self.two)), ("", ""))

    def test_the_first_idle_node_takes_it_and_the_rest_wait_ten_minutes_of_it(self):
        self.assertTrue(nodes.auto_update(self.nid), "nobody has it: the node that asks first goes first")
        self.assertIsNone(nodes.auto_update(self.two))
        self.assertEqual(self.sent(self.two), [])
        self.assertEqual(self.wait(self.two), "box has taken it first and run it 10 minutes")
        self.assertRegex(nodes.agent_stale(nodes._node(self.two)),
                         r": it updates itself once box has taken it first and run it 10 minutes, or press Update agent on its row$")
        # It is back on the new agent: its ten minutes run from when it was first heard there.
        self.on_it(self.nid, since=30)
        nodes._auto_tried.clear()
        self.assertEqual(self.wait(self.two), "box has run the new agent 10 minutes (10 to go)")
        self.assertIsNone(nodes.auto_update(self.two))
        self.on_it(self.nid, since=nodes.FIRST_SETTLE_S - 61)
        self.assertEqual(self.wait(self.two), "box has run the new agent 10 minutes (2 to go)")
        self.on_it(self.nid, since=nodes.FIRST_SETTLE_S + 1)
        self.assertEqual(self.wait(self.two), "")
        self.assertTrue(nodes.auto_update(self.two), "the first has run it ten minutes: the rest are sent it")

    def test_a_first_node_gone_quiet_after_taking_it_holds_the_rest(self):
        # What one node first is for: the build that stops a machine answering.
        self.on_it(self.nid, since=300, seen=200)
        self.assertFalse(nodes._node(self.nid).get("live"))
        self.assertEqual(self.wait(self.two), "box answers again and has run the new agent 10 minutes: it went quiet after taking it")
        self.assertIsNone(nodes.auto_update(self.two))
        # One that ran it its ten minutes and was switched off later holds nobody.
        self.on_it(self.nid, since=5000, seen=4000)
        self.assertEqual(self.wait(self.two), "")

    def test_a_node_that_went_back_stops_the_rest_and_a_press_still_sends_it(self):
        nodes._exec("UPDATE nodes SET agent = json_set(agent, '$.back', json(?)) WHERE id = ?",
                    ('{"digest": "%s", "why": "it did not start there"}' % self.ours["digest"], self.nid))
        self.assertEqual(self.wait(self.two), "stopped: box went back from this build, so no node is sent it unasked")
        self.assertRegex(nodes.agent_stale(nodes._node(self.two)),
                         r": press Update agent on its row \(box went back from this build, so no node is sent it unasked\)$")
        self.assertIsNone(nodes.auto_update(self.two))
        self.assertTrue(nodes.node_update_agent("user:test", self.two).get("ok"), "a person's press is sent at once")
        self.assertEqual(len(self.sent(self.two)), 1)

    def test_the_node_picked_goes_first_whoever_is_idle_first(self):
        self.pick = self.two
        self.assertEqual(self.wait(self.nid), "shed has taken it first")
        self.assertIsNone(nodes.auto_update(self.nid))
        self.assertEqual(self.wait(self.two), "")
        nodes._exec("UPDATE nodes SET state = 'draining' WHERE id = ?", (self.two,))
        self.assertEqual(self.wait(self.nid), "shed has taken it first, which is paused")
        nodes._exec("UPDATE nodes SET state = 'online' WHERE id = ?", (self.two,))
        self.assertTrue(nodes.auto_update(self.two))
        self.assertIsNone(nodes.auto_update(self.nid), "and the rest wait for it")
        # One picked that is no node here any more picks nobody.
        nodes._exec("DELETE FROM jobs")
        nodes._auto_tried.clear()
        self.pick = "n_gone"
        self.assertEqual(self.wait(self.nid), "")
        self.assertTrue(nodes.auto_update(self.nid))

    def test_a_node_updated_through_its_job_starts_its_ten_minutes_then(self):
        # A node that ran the agent before this one for hours, as every node
        # has by its second update: the time it was first heard on that one
        # is not the time it has run the new one.
        now = int(time.time())
        nodes._exec("UPDATE nodes SET agent = json_set(agent, '$.since', ?, '$.built', 'an older build') WHERE id = ?",
                    (now - 7200, self.nid))
        self.assertTrue(nodes.auto_update(self.nid))
        got = nodes.job_next(self.nid, 0)
        self.assertEqual(got["type"], "self-update")
        nodes.job_result(self.nid, got["id"], "succeeded", 0, "")
        ag = nodes._node(self.nid)["agent"]
        self.assertEqual(ag["digest"], self.ours["digest"])
        self.assertLess(abs(ag["since"] - now), 5, "counted from the update, not from the agent before it")
        self.assertNotEqual(ag.get("built"), "an older build")
        # The hello that follows finds the digest already there and keeps that time.
        nodes.agent_built(ag, self.ours["digest"], self.ours["digest"], "")
        self.assertLess(abs(ag["since"] - now), 5)
        nodes._exec("UPDATE nodes SET agent = json_set(agent, '$.last_seen', ?) WHERE id = ?", (now, self.nid))
        nodes._auto_tried.clear()
        self.assertEqual(self.wait(self.two), "box has run the new agent 10 minutes (10 to go)")
        self.assertIsNone(nodes.auto_update(self.two))
        self.assertEqual(self.sent(self.two), [])

    def test_a_node_already_on_it_from_before_has_had_its_time(self):
        # An install that switches this on with its nodes current, and a
        # record from before a node's first hearing was written down.
        now = int(time.time())
        nodes._exec("UPDATE nodes SET agent = json_remove(json_set(agent, '$.digest', ?, '$.last_seen', ?), '$.since') WHERE id = ?",
                    (self.ours["digest"], now, self.nid))
        self.assertEqual(self.wait(self.two), "")
        self.assertTrue(nodes.auto_update(self.two))

    def test_a_nodes_first_hearing_on_the_agent_shipped_is_written_once_and_goes_with_it(self):
        ag = {"digest": "sha256:old"}
        nodes.agent_built(ag, self.ours["digest"], self.ours["digest"], "")
        first = ag.get("since")
        self.assertTrue(first and abs(first - time.time()) < 5)
        ag["digest"] = self.ours["digest"]
        ag["since"] = first - 500
        nodes.agent_built(ag, self.ours["digest"], self.ours["digest"], "")
        self.assertEqual(ag["since"], first - 500, "kept while it runs that agent")
        nodes.agent_built(ag, "sha256:other", self.ours["digest"], "")
        self.assertNotIn("since", ag, "gone with an agent it was not written for")


if __name__ == "__main__":
    unittest.main()
