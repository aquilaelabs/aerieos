"""A project's git token kept sealed under the install key: written as
ciphertext where there is a key, open lines sealed at start, read plain by
the dashboard, and handed to git by git-credential-bb only for the scheme
and host it was written for; another key, or none, opens nothing."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import gitcreds  # noqa: E402
import signing  # noqa: E402
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import product  # noqa: E402  (the product's names)
OLD = product.EARLIER_SLUGS[0]  # the name a machine set up before has its files under


class Sealed(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.key = self.tmp / "key"
        self.addCleanup(signing.load_master, str(self.tmp / "none"))
        gitcreds.configure(state=self.tmp, seal_fn=signing.seal, unseal_fn=signing.unseal,
                           sealing_fn=lambda: signing.MASTER is not None)

    def keyed(self, k):
        self.key.write_text(k)
        signing.load_master(str(self.key))

    def ask(self, host, protocol="https"):
        env = {**os.environ, "AERIE_SIGNING_SECRET_FILE": str(self.key)}
        r = subprocess.run([gitcreds.HELPER, str(gitcreds.path("web")), "get"], input=f"protocol={protocol}\nhost={host}\n\n",
                           capture_output=True, text=True, env=env, timeout=30)
        return r.stdout

    def test_sealed_with_a_key_and_handed_to_git_for_its_host_alone(self):
        self.keyed("k" * 32)
        gitcreds.write_line("web", "https://oauth2:ghp_abc%2F123@github.com")
        self.assertNotIn("ghp_abc", gitcreds.path("web").read_text())
        self.assertEqual(gitcreds.read_line("web"), "https://oauth2:ghp_abc%2F123@github.com")
        self.assertEqual(self.ask("github.com"), "username=oauth2\npassword=ghp_abc/123\n")
        self.assertEqual(self.ask("gitlab.com"), "", "another host is told nothing")
        self.assertEqual(self.ask("github.com", "http"), "", "nor another scheme")
        self.keyed("j" * 32)
        self.assertEqual(self.ask("github.com"), "", "another key opens nothing")
        self.assertEqual(gitcreds.read_line("web"), "")

    def test_a_write_cut_short_leaves_the_token_that_was_there(self):
        # Opened in place and cut to nothing before the write, a restart
        # between the two left an empty file and the space without git.
        from unittest import mock
        signing.load_master(str(self.tmp / "none"))
        gitcreds.write_line("web", "http://oauth2:first@gitea.lan:3000")
        with mock.patch("os.replace", side_effect=OSError("the machine went down here")):
            with self.assertRaises(OSError):
                gitcreds.write_line("web", "http://oauth2:second@gitea.lan:3000")
        self.assertEqual(gitcreds.read_line("web"), "http://oauth2:first@gitea.lan:3000")
        folder = gitcreds.path("web").parent
        self.assertEqual(sorted(f.name for f in folder.iterdir()), ["web"], "and nothing is left beside it")
        gitcreds.write_line("web", "http://oauth2:second@gitea.lan:3000")
        self.assertEqual(gitcreds.read_line("web"), "http://oauth2:second@gitea.lan:3000")
        self.assertEqual(gitcreds.path("web").stat().st_mode & 0o777, 0o600)

    def test_what_a_cut_write_left_beside_a_file_is_no_space(self):
        signing.load_master(str(self.tmp / "none"))
        gitcreds._write_givers("web", [("u_0000000a", "f1")], keep_own=False)
        (gitcreds.path("web").parent / ".web.x1y2z3.tmp").write_text(f"{gitcreds.LINKED}u_0000000a:f1\n")
        self.assertEqual(gitcreds.linked_projects("u_0000000a"), ["web"])

    def test_open_before_a_key_and_sealed_at_start(self):
        signing.load_master(str(self.tmp / "none"))
        gitcreds.write_line("web", "http://oauth2:tok@gitea.lan:3000")
        self.assertIn("tok@gitea.lan", gitcreds.path("web").read_text())
        self.assertEqual(self.ask("gitea.lan:3000", "http"), "username=oauth2\npassword=tok\n", "an open line works too")
        self.keyed("k" * 32)
        self.assertEqual(gitcreds.seal_all(), 1)
        self.assertNotIn("tok@", gitcreds.path("web").read_text())
        self.assertEqual(self.ask("gitea.lan:3000", "http"), "username=oauth2\npassword=tok\n")
        self.assertEqual(gitcreds.seal_all(), 0)

    def test_a_reseal_keeps_the_people_who_gave_a_token(self):
        # A project's own line beside its givers' account: lines;
        # sealed again (at start, or after the install key changed) it kept
        # the one line and every giver was gone.
        signing.load_master(str(self.tmp / "none"))
        gitcreds.keep_as_own("web", "https://oauth2:tok@github.com")
        gitcreds._write_givers("web", [("u_0000000a", "f1"), ("u_0000000b", "f2")])
        self.keyed("k" * 32)
        self.assertEqual(gitcreds.seal_all(), 1)
        self.assertEqual(gitcreds.givers("web"), [("u_0000000a", "f1"), ("u_0000000b", "f2")])
        self.assertEqual(gitcreds.read_line("web"), "https://oauth2:tok@github.com")

    def test_people_giving_a_project_a_token_at_once_are_all_kept(self):
        # Each read the givers and rewrote them, and one lost another.
        import threading
        signing.load_master(str(self.tmp / "none"))
        gitcreds.keep_as_own("web", "https://oauth2:tok@github.com")
        uids = [f"u_{i:08x}" for i in range(20)]
        ts = [threading.Thread(target=gitcreds.link_account, args=("web", u, "f")) for u in uids]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(sorted(u for u, _f in gitcreds.givers("web")), uids)

    def test_a_repository_is_scoped_to_aerieos_helper_on_its_own_token_file(self):
        # The one form a checkout's credential.helper takes (the lab's forge
        # suite reads it back): git's own store on a space's token file reads
        # no sealed token and none in a person's store, so it is no form of a
        # space's helper.
        gitcreds.write_line("web", "https://oauth2:tok@github.com")
        self.assertEqual(gitcreds.helper("web"), f"!{gitcreds.HELPER} {gitcreds.path('web')}")
        with open(os.path.join(HERE, "..", "gitcreds.py"), encoding="utf-8") as f:
            self.assertNotIn("store --file", f.read())
        # ...which is the form projects.scoped_to_token asks a checkout's
        # helper to be: this space's file, and no other space's.
        self.assertTrue(gitcreds.names_helper(gitcreds.helper("web"), "web"))
        self.assertFalse(gitcreds.names_helper(gitcreds.helper("web"), "shop"))
        self.assertFalse(gitcreds.names_helper(f"store --file={gitcreds.path('web')}", "web"))
        # ...known by its name, wherever it was written from: one linked
        # before the install moved to /opt/aerieos names /opt/an earlier name,
        # a link to the same file, and the old helper line beside
        # another is found among them.
        old = f"!/opt/{OLD}/scripts/dashboard/git-credential-bb {gitcreds.path('web')}"
        self.assertTrue(gitcreds.names_helper(old, "web"))
        self.assertTrue(gitcreds.names_helper("\n" + old + "\n", "web"))
        self.assertFalse(gitcreds.names_helper(old, "shop"))
        self.assertFalse(gitcreds.names_helper(f"!/opt/{OLD}/scripts/dashboard/other-helper {gitcreds.path('web')}", "web"))
        self.assertFalse(gitcreds.names_helper("!'unbalanced", "web"))

    def test_a_givers_handout_for_the_project_is_its_helper_too(self):
        # What a link by a person's token left in a repository: read as no
        # credential, its Authentication said Off and its pushes were refused.
        run = str(gitcreds.unlocks.RUN_DIR).rstrip("/")
        mine = f"!/opt/aerieos/scripts/dashboard/{gitcreds.HELPER.name} {run}/u_0123abcd/web"
        self.assertTrue(gitcreds.names_helper(mine, "web"))
        self.assertFalse(gitcreds.names_helper(mine, "shop"), "another project's handout")
        if gitcreds.unlocks.STATE:
            kept = f"!/opt/aerieos/scripts/dashboard/{gitcreds.HELPER.name} {gitcreds.unlocks.STATE}/handouts/u_0123abcd/web"
            self.assertTrue(gitcreds.names_helper(kept, "web"), "where a handout is kept when /run is not there")
        self.assertFalse(gitcreds.names_helper(f"!/opt/aerieos/scripts/dashboard/{gitcreds.HELPER.name} /elsewhere/u_0123abcd/web", "web"))
        self.assertFalse(gitcreds.names_helper(f"!/opt/aerieos/scripts/dashboard/{gitcreds.HELPER.name} {run}/a/b/web", "web"))


if __name__ == "__main__":
    unittest.main()
