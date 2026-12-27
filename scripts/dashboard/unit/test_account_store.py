"""An account's own key store: a token it gives a repository is kept
sealed under its own key, any number for one host, and sealed again when
that key changes; its own git work asks it before the project's, the entry
its project is linked to first; git's helper answers from it; a token kept
as a project's own from before goes to the project owner's store (0011);
purging it, or removing the account, unlinks those projects, each saying
so until it is given access again."""
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import accountkeys  # noqa: E402
import gitcreds     # noqa: E402
import logins       # noqa: E402
import signing      # noqa: E402

UID = "u_0000000a"
LINE = "https://octo:ghp_abcdefghijklmnop0123@github.com"
KEY = b"k" * 64


class Store(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.was = signing.MASTER, signing.PREVIOUS
        signing.MASTER, signing.PREVIOUS = KEY, None
        accountkeys.configure(state=self.d)
        gitcreds.configure(state=self.d, seal_fn=signing.seal, unseal_fn=signing.unseal,
                           sealing_fn=lambda: signing.MASTER is not None)
        # A token is used only while its person is signed in: this
        # account is, in a browser.
        logins.configure(state=self.d, devices_of=lambda uid: [])
        logins.mint(UID, "a browser")
        got = accountkeys.link_forge(UID, "github.com", LINE, "octo")
        self.assertEqual(got[1], 200)
        self.fid = got[0]["id"]

    def tearDown(self):
        signing.MASTER, signing.PREVIOUS = self.was

    def test_kept_sealed_under_the_accounts_own_key(self):
        raw = (self.d / "account-secrets.json").read_text()
        self.assertNotIn("ghp_abcdefghijklmnop0123", raw)
        self.assertEqual(accountkeys.forge_line(UID, host="GitHub.com"), LINE)
        self.assertEqual(accountkeys.forge_line(UID, self.fid), LINE)
        self.assertEqual(accountkeys.forges_of(UID)[0]["login"], "octo")
        self.assertEqual(accountkeys.forge_line("u_0000000b", host="github.com"), "")
        # The same token again is the same entry; a new one for that account
        # on the host replaces it in place (no record
        # of the tokens before); another account on the host is its own.
        self.assertEqual(accountkeys.link_forge(UID, "github.com", LINE, "octo")[0]["id"], self.fid)
        new = LINE.replace("ghp_abcdef", "ghp_zzzzzz")
        self.assertEqual(accountkeys.link_forge(UID, "github.com", new, "octo")[0]["id"], self.fid)
        self.assertEqual(len(accountkeys.forges_of(UID)), 1)
        self.assertEqual(accountkeys.forge_line(UID, self.fid), new)
        other = accountkeys.link_forge(UID, "github.com", new.replace("octo", "octo2"), "octo2")[0]["id"]
        self.assertNotEqual(other, self.fid)
        self.assertEqual(len(accountkeys.forges_of(UID)), 2)

    def test_a_port_reads_as_its_remote_names_it(self):
        # git's credential line writes a port's colon as %3a: kept from one,
        # the entry is found by the host a remote names, and reads that way.
        line = "http://octo:tok@192.168.1.77%3a3000"
        got = accountkeys.link_forge(UID, "192.168.1.77%3a3000", line, "octo")[0]
        self.assertEqual(got["host"], "192.168.1.77:3000")
        self.assertEqual(accountkeys.forge_of(UID, got["id"])["host"], "192.168.1.77:3000")
        self.assertEqual(accountkeys.forge_line(UID, host="192.168.1.77:3000"), line)
        self.assertIn("192.168.1.77:3000", [f["host"] for f in accountkeys.forges_of(UID)])
        self.assertEqual(accountkeys.link_forge(UID, "192.168.1.77:3000", line, "octo")[0]["id"], got["id"])

    def test_a_key_that_does_not_open_is_kept_not_made_anew(self):
        # Started with another install key, the account's key does not
        # open; it is kept as it was (and nothing is opened), and with the
        # right install key back, the token sealed under it opens again.
        was = (self.d / "account-keys.json").read_text()
        right = signing.MASTER
        signing.MASTER = b"w" * 32
        self.assertIsNone(accountkeys.key_of(UID))
        self.assertEqual((self.d / "account-keys.json").read_text(), was, "the record untouched")
        signing.MASTER = right
        self.assertEqual(accountkeys.forge_line(UID, self.fid), LINE)

    def test_a_key_change_seals_the_store_again(self):
        before = (self.d / "account-secrets.json").read_text()
        self.assertEqual(accountkeys.change(UID)[1], 200)
        self.assertNotEqual((self.d / "account-secrets.json").read_text(), before)
        self.assertEqual(accountkeys.forge_line(UID, self.fid), LINE)

    def test_the_key_before_stays_while_a_token_is_under_it_alone(self):
        # A token the change could not seal again stayed under the key
        # before, which was dropped at once, and never opened again.
        old = accountkeys.key_of(UID)
        real = signing.seal
        def failing(data, key=None):
            if key is not None and key != old:
                raise ValueError("busy")
            return real(data, key) if key is not None else real(data)
        with mock.patch.object(accountkeys.signing, "seal", side_effect=failing):
            self.assertEqual(accountkeys.change(UID)[1], 200)
        self.assertIsNotNone(accountkeys.previous_of(UID), "kept: a token is under it alone")
        self.assertEqual(accountkeys.forge_line(UID, self.fid), LINE)
        # The next look (Profile's status) seals it again and lets the key go.
        accountkeys.status(UID)
        self.assertIsNone(accountkeys.previous_of(UID))
        self.assertEqual(accountkeys.forge_line(UID, self.fid), LINE)

    def test_git_c_hands_any_command_the_credential(self):
        gitcreds.write_line("web", "https://x:projtoken123@github.com")
        c = gitcreds.git_c("web", UID)
        self.assertEqual(c[:2], ["-c", "credential.helper="], "the tree's own helpers are reset first")
        self.assertEqual(len([x for x in c if x.startswith("credential.helper=!")]), 1, "the space's own line")
        gitcreds.link_account("web", UID, self.fid)
        c = gitcreds.git_c("web", UID)
        self.assertEqual(len([x for x in c if x.startswith("credential.helper=!")]), 2, "their handout, then the space's")
        self.assertEqual(gitcreds.git_c("nothing-here"), [])

    def test_their_own_work_is_handed_their_token_opened_per_use(self):
        # Their token, given to the project, reaches git as a handout file:
        # one line, theirs, for the window; the helper
        # opens nothing itself, and the use is on their Profile.
        gitcreds.link_account("web", UID, self.fid)
        hs = gitcreds.helpers("web", UID, why="push")
        self.assertEqual(len(hs), 1)
        handout = hs[0].split(" ", 1)[1].strip("'")
        self.assertTrue(handout.endswith("/web"), handout)
        self.assertEqual(Path(handout).read_text().strip(), LINE)
        self.assertEqual(oct(Path(handout).stat().st_mode & 0o777), "0o600")
        self.assertIn("password=ghp_abcdefghijklmnop0123", self.helper([handout, "get"]))
        import unlocks
        use = unlocks.uses(UID)[0]
        self.assertEqual((use["why"], use["project"], use["host"]), ("push", "web", "github.com"))
        # Locked, nothing is handed out, and what was is shredded.
        unlocks.lock(UID)
        self.assertFalse(Path(handout).exists())
        # Somebody who gave nothing is handed nobody's (the operator, 23
        # Nov); work that is nobody's takes a signed-in giver's, handed out
        # the same way and logged for them.
        self.assertEqual(gitcreds.helpers("web", "u_0000000b"), [])
        self.assertEqual(len(gitcreds.helpers("web", "")), 1)
        self.assertEqual(unlocks.uses(UID)[0]["by"], "")

    def helper(self, argv, host="github.com"):
        env = {**os.environ, "AERIE_SIGNING_SECRET_FILE": str(self.d / "key")}
        (self.d / "key").write_bytes(KEY)
        r = subprocess.run([sys.executable, str(HERE.parent / "git-credential-bb"), *argv],
                           input=f"protocol=https\nhost={host}\n", capture_output=True, text=True, env=env, timeout=30)
        return r.stdout

    def test_the_helper_opens_no_store_itself(self):
        # The form from before, which opened the account's store in the
        # helper's own process, answers nothing: a handout is the way in.
        self.assertEqual(self.helper(["--account", str(self.d), UID, "web", "get"]), "")

    def test_a_project_linked_to_the_account(self):
        gitcreds.link_account("web", UID, self.fid)
        self.assertEqual(gitcreds.linked_to("web"), (UID, self.fid))
        self.assertEqual(gitcreds.read_line("web"), LINE)
        self.assertEqual(gitcreds.linked_projects(UID), ["web"])
        # The space's helper answers with the space's own line and never
        # a giver's: a person's token reaches git as a handout alone.
        self.assertEqual(self.helper([str(self.d / "gitcreds" / "web"), "get"]), "")
        gitcreds.keep_as_own("web", "https://x:projtoken123@github.com")
        self.assertEqual(gitcreds.givers("web"), [(UID, self.fid)])
        self.assertEqual(self.helper([str(self.d / "gitcreds" / "web"), "get"]), "username=x\npassword=projtoken123\n",
                         "another person's work, handed the space's helper, gets the space's line and not the giver's")
        gitcreds._write_givers("web", [(UID, self.fid)], keep_own=False)
        # Sealing the install's own leaves a link as it is.
        gitcreds.seal_all(again=True)
        self.assertEqual(gitcreds.linked_to("web"), (UID, self.fid))

    def test_a_token_given_is_the_givers(self):
        got = gitcreds.keep_for("web", UID, "https://x:given123@github.com", "x")
        self.assertTrue(got)
        # What it hands back is what git asks for the work that follows (a link's first read and its push):
        # the giver's own token, which the space's helper alone never answers with.
        import shlex
        self.assertEqual(self.helper([*shlex.split(got.lstrip("!"))[1:], "get"]), "username=x\npassword=given123\n",
                         "git handed this helper has the token just given")
        self.assertEqual(self.helper([str(self.d / "gitcreds" / "web"), "get"]), "", "the space's own helper still answers with no giver's token")
        uid, fid = gitcreds.linked_to("web")
        self.assertEqual(uid, UID)
        self.assertEqual(gitcreds.read_line("web"), "https://x:given123@github.com")
        self.assertEqual(gitcreds.linked_projects(UID, fid), ["web"])

    def test_the_store_gone_unlinks_its_projects(self):
        gitcreds.link_account("web", UID, self.fid)
        self.assertEqual(gitcreds.unlink_account(UID, "ada"), ["web"])
        accountkeys.forget(UID)
        self.assertEqual(gitcreds.read_line("web"), "")
        self.assertEqual(accountkeys.forges_of(UID), [])
        rows = gitcreds.gone_rows(["web"])
        self.assertEqual((rows[0]["kind"], rows[0]["name"]), ("git-unlinked", "ada"))
        gitcreds.write_line("web", "https://x:projtoken123@github.com")
        self.assertEqual(gitcreds.gone_rows(["web"]), [])


if __name__ == "__main__":
    unittest.main()
