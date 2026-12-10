"""A new install set up from a shell on the controller: the owner
claimed, a node's enrollment token minted, a folder put in place after the
first run made a project, and its node set, each as the dashboard does it."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.normpath(os.path.join(HERE, ".."))
LIB = os.path.normpath(os.path.join(HERE, "..", "..", "lib"))


class ScriptedSetup(unittest.TestCase):
    def setUp(self):
        self.state, self.ws = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.env = dict(os.environ, DASHBOARD_STATE=self.state, WORKSPACE=self.ws)

    def run_lib(self, script, *args, **env):
        return subprocess.run([sys.executable, os.path.join(LIB, script), *args],
                              env=dict(self.env, **env), capture_output=True, text=True, timeout=60)

    def test_the_owner_is_claimed_once(self):
        a = self.run_lib("users-verbs.py", "claim", os.path.join(DASH, "users.py"), "boss", AERIE_USERS_PW="longenough1")
        self.assertEqual(a.returncode, 0, a.stderr)
        rec = json.load(open(os.path.join(self.state, "users.json")))["users"]["boss"]
        self.assertEqual(rec["role"], "owner")
        self.assertRegex(rec["uid"], r"^u_[0-9a-f]{8}$")
        b = self.run_lib("users-verbs.py", "claim", os.path.join(DASH, "users.py"), "second", AERIE_USERS_PW="longenough1")
        self.assertNotEqual(b.returncode, 0)

    def stamped_as_a_first_start_would(self, what):
        sys.path.insert(0, DASH)
        import stateversion
        self.assertEqual(stateversion.read(self.state)[0], stateversion.current(), what)
        self.assertEqual(stateversion.refusal(self.state, "0.9.0"), "", f"{what}: the first start takes the folder")

    def test_a_token_minted_before_the_first_start_leaves_a_stamped_store(self):
        t = self.run_lib("nodes-verbs.py", "enroll-token", os.path.join(DASH, "nodes.py"), "box1")
        self.assertEqual(t.returncode, 0, t.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.state, "aerieos.db")))
        self.stamped_as_a_first_start_would("a node's enrollment token")

    def test_a_folder_adopted_before_the_first_start_leaves_a_stamped_store(self):
        os.makedirs(os.path.join(self.ws, "seeded"))
        a = self.run_lib("projects-adopt.py", DASH, AERIE_ADOPT_DIR="seeded")
        self.assertEqual(a.returncode, 0, a.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.state, "projects.json")))
        self.stamped_as_a_first_start_would("an adopted folder")
        # One refused writes nothing, and stamps nothing.
        other = tempfile.mkdtemp()
        b = self.run_lib("projects-adopt.py", DASH, AERIE_ADOPT_DIR="not-there", DASHBOARD_STATE=other)
        self.assertNotEqual(b.returncode, 0)
        self.assertEqual(os.listdir(other), [])

    def test_a_session_token_minted_before_the_first_start_leaves_a_stamped_store(self):
        t = self.run_lib("users-verbs.py", "token", os.path.join(DASH, "users.py"), "alpha", "")
        self.assertEqual(t.returncode, 0, t.stderr)
        self.stamped_as_a_first_start_would("a session token")

    def test_a_verb_on_a_store_that_has_started_leaves_its_stamp_alone(self):
        with open(os.path.join(self.state, "state.json"), "w") as f:
            f.write('{"state": 3, "by": "an older build"}')
        with open(os.path.join(self.state, "users.json"), "w") as f:
            f.write('{"users": {}}')
        os.makedirs(os.path.join(self.ws, "seeded"))
        self.assertEqual(self.run_lib("projects-adopt.py", DASH, AERIE_ADOPT_DIR="seeded").returncode, 0)
        self.assertEqual(json.load(open(os.path.join(self.state, "state.json")))["state"], 3)

    def test_a_password_changed_from_the_shell_drops_the_accounts_sign_ins(self):
        users_py = os.path.join(DASH, "users.py")
        self.assertEqual(self.run_lib("users-verbs.py", "claim", users_py, "boss", AERIE_USERS_PW="longenough1").returncode, 0)
        sys.path.insert(0, DASH)
        import logins
        uid = json.load(open(os.path.join(self.state, "users.json")))["users"]["boss"]["uid"]
        was = logins.STATE
        self.addCleanup(lambda: setattr(logins, "STATE", was))
        logins.configure(state=self.state)
        logins.mint(uid, "a browser")
        self.assertTrue(logins.live(uid))
        p = self.run_lib("users-verbs.py", "passwd", users_py, "boss", AERIE_USERS_PW="another-long-1")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertFalse(logins.live(uid), "the sign-ins made under the old password are gone")

    def test_a_node_asked_for_before_any_has_enrolled_is_refused_in_words(self):
        n = self.run_lib("settings-verbs.py", "node", DASH, "seeded", AERIE_SET_VALUE="box1")
        self.assertNotEqual(n.returncode, 0)
        self.assertIn("no node called box1", n.stderr)
        self.assertNotIn("Traceback", n.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.state, "aerieos.db")))

    def test_a_token_a_project_and_its_node(self):
        t = self.run_lib("nodes-verbs.py", "enroll-token", os.path.join(DASH, "nodes.py"), "box1", "--user", "builder")
        self.assertEqual(t.returncode, 0, t.stderr)
        self.assertTrue(t.stdout.strip().startswith("bbe_"))
        self.assertNotEqual(self.run_lib("nodes-verbs.py", "enroll-token", os.path.join(DASH, "nodes.py"), "box1").returncode, 0)

        os.makedirs(os.path.join(self.ws, "first"))
        sys.path.insert(0, DASH)
        import registry
        registry.configure(state=self.state, workspace=self.ws,
                           write_json=lambda p, d: open(p, "w").write(json.dumps(d)))
        registry.sync()
        os.makedirs(os.path.join(self.ws, "seeded"))
        a = self.run_lib("projects-adopt.py", DASH, AERIE_ADOPT_DIR="seeded", AERIE_ADOPT_NAME="Seeded App")
        self.assertEqual(a.returncode, 0, a.stderr)
        self.assertIn("shown as Seeded-App", a.stdout)
        self.assertNotEqual(self.run_lib("projects-adopt.py", DASH, AERIE_ADOPT_DIR="seeded").returncode, 0)

        n = self.run_lib("settings-verbs.py", "node", DASH, "seeded", AERIE_SET_VALUE="box1")
        self.assertEqual(n.returncode, 0, n.stderr)
        prefs = json.load(open(os.path.join(self.state, "claude-prefs.json")))
        self.assertTrue(prefs["projects"]["seeded"]["node"].startswith("n_"))
        self.assertNotEqual(self.run_lib("settings-verbs.py", "node", DASH, "seeded", AERIE_SET_VALUE="nope").returncode, 0)


if __name__ == "__main__":
    unittest.main()
