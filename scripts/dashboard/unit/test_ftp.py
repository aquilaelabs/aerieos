"""A project's file access over FTP (ftp.py): the settings' checks,
what a node is told to run, the login the node relays, and who may set it
(the ftp grant, named only)."""
import json
import os
import shutil
import socket
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import ftp  # noqa: E402
import roles  # noqa: E402
import users  # noqa: E402


def write_json(p, d, mode=0o644):
    Path(p).write_text(json.dumps(d))


class Ftp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        ws = Path(self.tmp) / "ws"
        for p in ("alpha", "beta", "gamma"):
            (ws / p).mkdir(parents=True)
        users.configure(state=self.tmp, write_json=write_json)
        roles.configure(state=self.tmp, write_json=write_json)
        pw = users.hash_password("password1", iterations=1000)
        with users._lock:
            d = users.load()
            d["users"] = {
                "boss": {"uid": "u_1", "role": "owner", "projects": ["alpha", "beta", "gamma"], "password": pw},
                "adm": {"uid": "u_2", "role": "admin", "projects": ["alpha"], "password": pw},
                "ann": {"uid": "u_3", "role": "user", "projects": ["alpha"], "password": pw, "roles": [],
                        "project_roles": {"alpha": ["member"]}},
                "bob": {"uid": "u_4", "role": "user", "projects": ["beta"], "password": pw},
            }
            users._save(d)
        # An account holds what its roles give, and a
        # role on a project is given on it: ann's on alpha lets her in.
        roles.set_role("member", "projects", {"projects": "write", "files": "write"})
        self.nodes = {"alpha": "n1", "beta": "n1", "gamma": "n2"}
        self.audited = []
        self.hellos = []
        ftp.configure(state=self.tmp, workspace=ws, write_json=write_json, users=users,
                      audit=lambda *a: self.audited.append(a), project_node=lambda p: self.nodes.get(p, ""),
                      ask_hello=self.hellos.append)
        ftp._fails.clear()
        ftp._status.clear()

    def test_turning_it_on_offers_a_free_port_and_tells_the_node(self):
        v, code = ftp.save("alpha", {"on": True}, "boss")
        self.assertEqual(code, 200)
        self.assertEqual((v["on"], v["port"]), (True, 2121))
        self.assertEqual(self.hellos, ["n1"])
        self.assertEqual(ftp.for_node("n1"), [{"project": "alpha", "port": 2121, "root": "/workspace/alpha"}])
        self.assertEqual(ftp.for_node("n2"), [])
        # beta on the same node is offered the next free block, gamma on
        # another node the same port as alpha.
        self.assertEqual(ftp.save("beta", {"on": True}, "boss")[0]["port"], 2131)
        self.assertEqual(ftp.save("gamma", {"on": True}, "boss")[0]["port"], 2121)

    def test_kept_on_for_a_while_then_off_by_itself(self):
        # On for an hour, then off, said in the
        # audit and told to the node so its server stops.
        import time
        v, code = ftp.save("alpha", {"on": True, "for": 3600}, "boss")
        self.assertEqual(code, 200)
        self.assertTrue(abs(v["until"] - (int(time.time()) + 3600)) <= 2)
        self.assertEqual(ftp.expire(int(time.time()) + 60), [], "not before its time")
        self.hellos.clear()
        self.assertEqual(ftp.expire(v["until"] + 1), ["alpha"])
        self.assertEqual(ftp.get("alpha")["on"], False)
        self.assertEqual(ftp.get("alpha")["until"], 0)
        self.assertEqual(self.hellos, ["n1"])
        self.assertEqual(ftp.for_node("n1"), [])
        self.assertTrue(any(a[0] == "system:ftp-timer" for a in self.audited))

    def test_how_long_is_one_of_the_choices_and_off_clears_it(self):
        self.assertEqual(ftp.save("alpha", {"on": True, "for": 5}, "boss")[1], 400)
        ftp.save("alpha", {"on": True, "for": 86400}, "boss")
        self.assertTrue(ftp.get("alpha")["until"])
        ftp.save("alpha", {"on": False}, "boss")
        self.assertEqual(ftp.get("alpha")["until"], 0)
        ftp.save("alpha", {"on": True, "for": 0}, "boss")
        self.assertEqual(ftp.get("alpha")["until"], 0, "until turned off")

    def test_ports_are_checked(self):
        ftp.save("alpha", {"on": True, "port": 3000}, "boss")
        for port, said in [(80, "a port from 1024"), (65530, "a port from 1024"),
                           (7680, "terminals and VMs' screens"), (3005, "alpha uses 3000 to 3009")]:
            j, code = ftp.save("beta", {"on": True, "port": port}, "boss")
            self.assertEqual(code, 400, port)
            self.assertIn(said, j["error"])
        self.assertEqual(ftp.save("beta", {"on": True, "port": 3010}, "boss")[1], 200)
        self.assertEqual(ftp.save("gamma", {"on": True, "port": 3005}, "boss")[1], 200, "another node")

    def test_a_project_with_no_node_cannot_be_turned_on(self):
        self.nodes["alpha"] = ""
        j, code = ftp.save("alpha", {"on": True}, "boss")
        self.assertEqual(code, 400)
        self.assertIn("no node", j["error"])

    def test_access_is_kept_per_account_and_an_unknown_one_is_dropped(self):
        ftp.save("alpha", {"on": True, "access": {"u_3": "r", "u_2": "rw", "u_9": "rw", "u_1": "x"}}, "boss")
        self.assertEqual(ftp.get("alpha")["access"], {"u_3": "r", "u_2": "rw"})
        ftp.save("alpha", {"access": {"u_3": ""}}, "boss")
        self.assertEqual(ftp.get("alpha")["access"], {"u_2": "rw"})
        names = [p["name"] for p in ftp.view("alpha", True)["people"]]
        self.assertEqual(names, ["adm", "ann", "boss"], "the accounts that see alpha; bob does not")

    def test_a_login_answers_the_access_and_nothing_else(self):
        ftp.save("alpha", {"on": True, "access": {"u_3": "r", "u_2": "rw"}}, "boss")
        self.assertEqual(ftp.login("n1", "alpha", "ann", "password1", "10.0.0.5"), {"access": "r"})
        self.assertEqual(ftp.login("n1", "alpha", "adm", "password1", "10.0.0.5"), {"access": "rw"})
        self.assertEqual(ftp.login("n1", "alpha", "ann", "wrong", "10.0.0.5")["access"], "")
        self.assertIn("no file access", ftp.login("n1", "alpha", "boss", "password1", "10.0.0.5")["why"])
        # Asked by a node that is not alpha's, or with it turned off: refused.
        self.assertEqual(ftp.login("n2", "alpha", "ann", "password1", "10.0.0.5")["access"], "")
        ftp.save("alpha", {"on": False}, "boss")
        self.assertEqual(ftp.login("n1", "alpha", "ann", "password1", "10.0.0.5")["access"], "")
        self.assertTrue(any(a[1] == "ftp-login" for a in self.audited))
        self.assertTrue(any(a[1] == "ftp-login-failed" for a in self.audited))

    def test_an_account_taken_off_the_project_loses_its_access(self):
        ftp.save("alpha", {"on": True, "access": {"u_3": "rw"}}, "boss")
        with users._lock:
            d = users.load()
            d["users"]["ann"]["projects"] = []
            users._save(d)
        self.assertEqual(ftp.login("n1", "alpha", "ann", "password1", "a")["access"], "")

    def test_an_account_with_two_factor_gives_its_code_after_its_password(self):
        # Its password alone opened its files over FTP.
        class Mfa:
            used = []

            @staticmethod
            def enabled(uid):
                return uid == "u_3"

            @classmethod
            def totp_check(cls, uid, code):
                cls.used.append((uid, code))
                return code == "123456"

            # The account's hold on wrong codes, the web sign-in's.
            missed_by = []

            @classmethod
            def held(cls, *keys):
                return 60 if cls.missed_by.count(keys) >= 3 else 0

            @classmethod
            def missed(cls, *keys):
                cls.missed_by.append(keys)
                return 0
        saved = ftp.mfa
        self.addCleanup(setattr, ftp, "mfa", saved)
        ftp.mfa = Mfa
        ftp.save("alpha", {"on": True, "access": {"u_3": "r", "u_2": "rw"}}, "boss")
        got = ftp.login("n1", "alpha", "ann", "password1", "10.0.0.5")
        self.assertEqual(got["access"], "")
        self.assertIn("six-digit code right after it", got["why"])
        self.assertEqual(ftp.login("n1", "alpha", "ann", "password1000000", "10.0.0.5")["access"], "", "a code that is not the one")
        self.assertEqual(ftp.login("n1", "alpha", "ann", "password1123456", "10.0.0.5"), {"access": "r"})
        # A right sign-in is no wrong password: a client that opens many
        # connections neither slows its account nor has its node held.
        with mock.patch.object(users, "pw_missed", side_effect=AssertionError("counted as a wrong password")):
            for _ in range(8):
                self.assertEqual(ftp.login("n1", "alpha", "ann", "password1123456", "10.0.0.5"), {"access": "r"})
        self.assertEqual(ftp.login("n1", "alpha", "ann", "wrong123456", "10.0.0.5")["access"], "")
        # An account with none signs in as before, whatever its password ends in.
        self.assertEqual(ftp.login("n1", "alpha", "adm", "password1", "10.0.0.5"), {"access": "rw"})
        self.assertEqual(ftp.login("n1", "alpha", "adm", "password1123456", "10.0.0.5")["access"], "")
        self.assertNotIn(("u_2", "123456"), Mfa.used, "a code is asked of an account that has a second factor, and no other")
        # A wrong code counts against the account's hold, and a held account
        # is refused before its code is read.
        self.assertEqual(Mfa.missed_by, [("acct:u_3",)])
        for _ in range(2):
            ftp.login("n1", "alpha", "ann", "password1000000", "10.0.0.6")
        n = len(Mfa.used)
        got = ftp.login("n1", "alpha", "ann", "password1123456", "10.0.0.7")
        self.assertIn("Too many wrong codes", got["why"])
        self.assertEqual(len(Mfa.used), n, "its code is not read while it is held")

    def test_the_view_says_whether_the_asker_types_a_code_after_the_password(self):
        class Mfa:
            @staticmethod
            def enabled(uid):
                return uid == "u_3"
        self.addCleanup(setattr, ftp, "mfa", ftp.mfa)
        ftp.mfa = Mfa
        self.assertTrue(ftp.view("alpha", True, "u_3")["two_factor"])
        self.assertFalse(ftp.view("alpha", True, "u_1")["two_factor"])
        self.assertFalse(ftp.view("alpha", True)["two_factor"])
        ftp.mfa = None
        self.assertFalse(ftp.view("alpha", True, "u_3")["two_factor"])

    def test_failed_logins_are_throttled_per_address(self):
        ftp.save("alpha", {"on": True, "access": {"u_3": "r"}}, "boss")
        for _ in range(ftp.FAIL_LIMIT):
            ftp.login("n1", "alpha", "ann", "nope", "10.0.0.9")
        got = ftp.login("n1", "alpha", "ann", "password1", "10.0.0.9")
        self.assertEqual(got["access"], "")
        self.assertIn("Too many", got["why"])
        self.assertEqual(ftp.login("n1", "alpha", "ann", "password1", "10.0.0.8"), {"access": "r"})

    def test_what_the_node_says_is_shown(self):
        ftp.save("alpha", {"on": True}, "boss")
        ftp.report("n1", [{"project": "alpha", "up": False, "why": "the ftp toolchain is not installed", "port": 2121}])
        self.assertIn("not installed", ftp.view("alpha", True)["status"]["why"])

    def test_a_node_that_has_not_said_is_waited_on(self):
        ftp.save("alpha", {"on": True}, "boss")
        self.assertEqual(ftp.view("alpha", True)["status"], {})

    def test_a_node_without_the_toolchain_says_so_before_anything_is_tried(self):
        ftp.node_info = lambda nid: {"name": "box", "addr": "", "has_ftp": False}
        self.addCleanup(setattr, ftp, "node_info", None)
        v = ftp.view("alpha", True)
        self.assertIn("box does not have the ftp toolchain", v["missing"])
        ftp.save("alpha", {"on": True}, "boss")
        self.assertIn("ftp toolchain", ftp.view("alpha", True)["status"]["why"])
        ftp.node_info = lambda nid: {"name": "box", "addr": "", "has_ftp": None}
        self.assertEqual(ftp.view("alpha", True)["missing"], "", "a store not reported yet is not missing")

    def test_a_port_something_else_holds_is_refused_at_save(self):
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen()
        self.addCleanup(srv.close)
        held = srv.getsockname()[1]
        if not ftp.PORT_MIN <= held - 3 <= ftp.PORT_MAX - ftp.SPAN:
            self.skipTest("the port the system gave is out of range")
        ftp.node_info = lambda nid: {"name": "box", "addr": "127.0.0.1", "has_ftp": True}
        self.addCleanup(setattr, ftp, "node_info", None)
        # Only the ports this test holds are asked for real: in a whole unit
        # run, another module's server listening in the same ten read as
        # this one's, and the save named it or was refused where it should
        # pass.
        real = ftp._answers
        mine = {held, held - 3}
        self.addCleanup(setattr, ftp, "_answers", real)
        ftp._answers = lambda addr, p: p in mine and real(addr, p)
        j, code = ftp.save("alpha", {"on": True, "port": held - 3}, "boss")
        self.assertEqual(code, 400)
        self.assertIn(f"port {held} is already in use on box", j["error"])
        self.assertFalse(ftp.get("alpha")["on"], "nothing was saved")
        # The project's own server on its port is not something else.
        srv.close()
        free = held - 3
        self.assertEqual(ftp.save("alpha", {"on": True, "port": free}, "boss")[1], 200)
        own = socket.socket()
        own.bind(("127.0.0.1", free))
        own.listen()
        self.addCleanup(own.close)
        ftp.report("n1", [{"project": "alpha", "up": True, "port": free, "addr": "127.0.0.1"}])
        self.assertEqual(ftp.save("alpha", {"on": True, "port": free, "access": {"u_3": "r"}}, "boss")[1], 200)

    def test_setting_it_up_is_file_access_write_and_never_a_sessions(self):
        self.assertEqual(users.may(users.get("boss"), "ftp", "alpha"), "", "the space's owner")
        self.assertEqual(users.may(users.get("adm"), "ftp", "alpha"), "", "an administrator")
        self.assertEqual(users.may(users.get("ann"), "ftp", "alpha"), "", "a role giving File access Write")
        roles.set_role("reader", "projects", {"projects": "write", "files": "read"})
        with users._lock:
            d = users.load()
            d["users"]["ann"]["project_roles"] = {"alpha": ["reader"]}
            users._save(d)
        self.assertIn("File access", users.may(users.get("ann"), "ftp", "alpha"),
                      "File access Read alone does not set it up, and the refusal names the area")
        sess = {"name": "session:alpha", "role": "owner", "projects": ["alpha"], "session": "alpha", "seat": "u_1"}
        self.assertIn("session", users.may(sess, "ftp", "alpha"))

    def test_a_login_is_no_more_than_the_accounts_roles_give(self):
        ftp.save("alpha", {"on": True, "access": {"u_3": "rw"}}, "boss")
        roles.set_role("viewer", "projects", {"projects": "read", "files": "read"})
        roles.set_role("nofiles", "projects", {"projects": "write"})
        with users._lock:
            d = users.load()
            d["users"]["ann"]["project_roles"] = {"alpha": ["viewer"]}
            users._save(d)
        self.assertEqual(ftp.login("n1", "alpha", "ann", "password1", "a"), {"access": "r"},
                         "rw on the list, read on the role: read")
        with users._lock:
            d = users.load()
            d["users"]["ann"]["project_roles"] = {"alpha": ["nofiles"]}
            users._save(d)
        self.assertIn("roles give no file access", ftp.login("n1", "alpha", "ann", "password1", "a")["why"])

if __name__ == "__main__":
    unittest.main()
