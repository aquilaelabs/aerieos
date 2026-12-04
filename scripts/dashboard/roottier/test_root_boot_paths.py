"""The boot's root half follows nothing the controller's account can turn
into a link, checked as root for real.

Where the logs go is the account's to say and the home is the account's own,
so a name in either is one it can point anywhere. The boot made, renamed,
appended to and gave away those names as root; it does each as the account
now, which reaches only what the account already could."""
import json
import os
import subprocess
import time
import unittest

import world

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.abspath(os.path.join(HERE, "..", ".."))
NAME, UID, GID = world.account()
WHO = (UID, GID)
DROP = "setpriv" if subprocess.run(["sh", "-c", "command -v setpriv"], capture_output=True).returncode == 0 else "gosu"


class Boot(unittest.TestCase):
    def setUp(self):
        self.w = world.World(self)
        self.state = self.w.folder("config", WHO, 0o755)
        self.home = self.w.folder("home", WHO, 0o755)
        self.ws = self.w.folder("workspace", WHO, 0o755)
        self.run = self.w.folder("run")

    def boot(self, body):
        env = dict(os.environ, AERIE_ACCOUNT=NAME, PUID=str(UID), PGID=str(GID), AERIE_DROP=DROP,
                   BUILDER_HOME=self.home, DASHBOARD_STATE=self.state, WORKSPACE=self.ws, AERIE_RUN_DIR=self.run)
        env.pop("AERIE_LOG_DIR", None)
        pre = f'set -uo pipefail\n. "{SCRIPTS}/lib/common.sh"\n. "{SCRIPTS}/lib/boot.sh"\n'
        r = subprocess.run(["bash", "-c", pre + body], capture_output=True, text=True, timeout=120, check=False, env=env)
        time.sleep(0.5)          # the log's own writer drains
        return r

    def as_account(self, *argv):
        subprocess.run([DROP, *(["--reuid", NAME, "--regid", str(GID), "--init-groups"] if DROP == "setpriv" else [NAME]), *argv],
                       check=True)

    def test_a_logs_path_that_names_roots_folder_gets_nothing(self):
        with open(os.path.join(self.state, "paths.json"), "w") as f:
            json.dump({"logs": self.w.vault}, f)
        os.chown(os.path.join(self.state, "paths.json"), *WHO)
        r = self.boot('( setup_logging; echo "said after" )')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.w.intact(), "", "root's folder was not written, renamed in or given away")

    def test_a_log_file_that_is_a_link_is_not_appended_to_as_root(self):
        logs = os.path.join(self.state, "logs")
        self.as_account("mkdir", "-p", logs)
        self.as_account("ln", "-s", self.w.secret, os.path.join(logs, "builderbot.log"))
        self.as_account("ln", "-s", self.w.vault, os.path.join(logs, "dashboard.log.1"))
        self.as_account("sh", "-c", f'echo old > "{logs}/dashboard.log"')
        r = self.boot('( setup_logging; echo "said after" )')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.w.intact(), "")
        # ...and the log is still kept, by the account, in a file of its own.
        new = os.path.join(logs, "builderbot.log")
        self.assertTrue(os.path.isfile(new) and not os.path.islink(new))
        self.assertEqual(os.stat(new).st_uid, UID)
        self.assertIn("said after", open(new).read())

    def test_the_homes_names_are_not_followed(self):
        self.as_account("ln", "-s", self.w.vault, os.path.join(self.home, ".ssh"))
        self.as_account("ln", "-s", self.w.secret, os.path.join(self.home, ".bashrc"))
        self.as_account("ln", "-s", self.w.vault, os.path.join(self.home, ".cache"))
        r = self.boot("seed_home")
        self.assertEqual(self.w.intact(), "", r.stderr)
        st = os.stat(self.w.vault)
        self.assertEqual((st.st_uid, st.st_mode & 0o777), (0, 0o755), "neither given away nor closed to everybody")
        # The folders a start expects are there, the account's own.
        for name in (".claude", ".npm-global", ".local/bin"):
            d = os.path.join(self.home, name)
            self.assertTrue(os.path.isdir(d), name)
            self.assertEqual(os.stat(d).st_uid, UID, name)

    def test_a_first_start_still_ends_with_a_home_the_account_can_use(self):
        os.chown(self.home, 0, 0)
        r = self.boot("seed_home")
        self.assertEqual(os.stat(self.home).st_uid, UID, r.stderr)
        ssh = os.path.join(self.home, ".ssh")
        self.assertEqual((os.stat(ssh).st_uid, os.stat(ssh).st_mode & 0o777), (UID, 0o700))


if __name__ == "__main__":
    unittest.main()
