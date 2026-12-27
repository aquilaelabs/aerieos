"""What a push is read for before it goes (pushscan): the lines that
look like a secret or something private, keyed so that approving one okays
that exact line in that file and nothing else."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pushscan  # noqa: E402


def write_json(path, d):
    import json
    with open(path, "w") as f:
        json.dump(d, f)


DIFF = """diff --git a/config.py b/config.py
--- a/config.py
+++ b/config.py
@@ -1,2 +1,6 @@
 import os
+GITHUB_TOKEN = "ghp_abcdefghijklmnopqrstuvwxyz0123456789ABCD"
+DB = "postgres://app:s3cretpass@db.internal:5432/app"
+ADMIN_EMAIL = "robin@example.com"
+password = os.environ["PASSWORD"]
+SECRET_KEY = "${SECRET_KEY}"
@@ -10,1 +14,3 @@
 x = 1
+HOME = "192.168.1.77"
+version = "1.2.3.4"
diff --git a/README.md b/README.md
--- a/README.md
+++ b/README.md
@@ -1,0 +1,2 @@
+Write to ops@acme-widgets.io for access.
+token = "changeme"
"""


class Classify(unittest.TestCase):
    def test_secrets_and_private_things_are_named(self):
        self.assertEqual(pushscan.classify('GITHUB_TOKEN = "ghp_abcdefghijklmnopqrstuvwxyz0123456789ABCD"'), "a GitHub token")
        self.assertEqual(pushscan.classify("-----BEGIN OPENSSH PRIVATE KEY-----"), "a private key")
        self.assertEqual(pushscan.classify("url: postgres://app:s3cretpass@db:5432/app"), "a password in an address")
        self.assertEqual(pushscan.classify("Authorization: Bearer abcdef0123456789abcdef"), "an Authorization header")
        self.assertEqual(pushscan.classify("api_key = 'q7Gh2kLp9sTz4wXv'"), "a password or secret")
        self.assertEqual(pushscan.classify("contact robin@acme-widgets.io"), "an email address")
        self.assertEqual(pushscan.classify("host = 192.168.1.77"), "an IP address")
        self.assertEqual(pushscan.classify("AWS_KEY=AKIAIOSFODNN7EXAMPLE"), "an AWS key")
        self.assertEqual(pushscan.classify("key: sk-ant-api03-abcdefghijklmnopqrstuvwxyz"), "an Anthropic key")
        # A GitHub App's installation token as it is now: a JWT, its first
        # part shorter than the old shape asked for before a dot.
        self.assertEqual(pushscan.classify('X = "ghs_eyJhbGciOiJFUzI1NiJ9.eyJpc3MiOiIxMjM0NSJ9.abcDEF-ghi_JKLmnoPQRstuVWX"'), "a GitHub token")

    def test_placeholders_and_documentation_addresses_are_not(self):
        for line in ('password = "${PASSWORD}"', "token = process.env.TOKEN", "secret: <your secret>",
                     'api_key = "changeme"', 'password = ""', "password = os.environ['PW']",
                     "token: example-token", "secret = mysecret", 'PASSWORD: "********"',
                     "contact: someone@example.com", "noreply@github.com", "bot@users.noreply.github.com",
                     "listen 127.0.0.1:8080", "bind 0.0.0.0", "doc 192.0.2.1", "version 1.2.3.4",
                     "release v2.0.1.4", "x = 1", ""):
            self.assertEqual(pushscan.classify(line), "", line)

    def test_a_long_line_is_skipped(self):
        self.assertEqual(pushscan.classify("ghp_" + "a" * 5000), "")


class Scan(unittest.TestCase):
    def test_the_added_lines_of_a_diff_with_their_file_and_line(self):
        got = pushscan.scan(DIFF)
        self.assertEqual([(f["path"], f["line"], f["kind"]) for f in got],
                         [("config.py", 2, "a GitHub token"), ("config.py", 3, "a password in an address"),
                          ("config.py", 15, "an IP address"), ("README.md", 1, "an email address")])
        self.assertEqual(got[0]["text"], 'GITHUB_TOKEN = "ghp_abcdefghijklmnopqrstuvwxyz0123456789ABCD"')
        self.assertEqual(got[0]["key"], pushscan.key_of("config.py", got[0]["text"]))

    def test_the_key_is_the_file_and_the_text(self):
        a = pushscan.key_of("a.py", "token = 'x'")
        self.assertEqual(a, pushscan.key_of("a.py", "  token = 'x'  "), "whitespace around it is not a change")
        self.assertNotEqual(a, pushscan.key_of("b.py", "token = 'x'"), "another file is another finding")
        self.assertNotEqual(a, pushscan.key_of("a.py", "token = 'y'"), "a changed line is another finding")

    def test_the_block_and_the_summary(self):
        got = pushscan.scan(DIFF)
        text = pushscan.block(got)
        self.assertIn("config.py:2  (a GitHub token)\n    GITHUB_TOKEN", text)
        self.assertIn("4 lines look sensitive", pushscan.summary(got))
        self.assertIn("a GitHub token", pushscan.summary(got))
        self.assertIn("1 line looks sensitive", pushscan.summary(got[:1]))
        self.assertIn("...and 1 more", pushscan.block(got, limit=3))

    def test_an_added_line_that_starts_like_a_header_is_content(self):
        diff = ("diff --git a/notes.txt b/notes.txt\n--- a/notes.txt\n+++ b/notes.txt\n@@ -3,0 +4,3 @@\n"
                '+++ token = "ghp_abcdefghijklmnopqrstuvwxyz0123456789ABCD"\n'
                "++ write to ops@acme-widgets.io\n"
                "+@@ -1 +1 @@ host = 192.168.1.77\n"
                "diff --git a/b.txt b/b.txt\n--- a/b.txt\n+++ b/b.txt\n@@ -0,0 +1 @@\n+contact robin@acme-widgets.io\n")
        got = pushscan.scan(diff)
        self.assertEqual([(f["path"], f["line"], f["kind"]) for f in got],
                         [("notes.txt", 4, "a GitHub token"), ("notes.txt", 5, "an email address"), ("notes.txt", 6, "an IP address"),
                          ("b.txt", 1, "an email address")])

    def test_the_most_that_is_read_is_said_and_counts_only_what_nobody_okayed(self):
        n = pushscan.MAX_FINDINGS + 5
        diff = ("diff --git a/a.txt b/a.txt\n--- a/a.txt\n+++ b/a.txt\n" + f"@@ -0,0 +1,{n + 1} @@\n"
                + "".join(f"+ops{i}@acme-widgets.io\n" for i in range(n)) + '+KEY = "ghp_abcdefghijklmnopqrstuvwxyz0123456789ABCD"\n')
        got = pushscan.scan(diff)
        self.assertEqual(len(got), pushscan.MAX_FINDINGS)
        self.assertTrue(pushscan.capped(got))
        self.assertIn(f"{pushscan.MAX_FINDINGS} or more lines look sensitive", pushscan.summary(got))
        self.assertFalse(pushscan.capped(got[:5]))
        # With those okayed, the lines behind them are the ones read next.
        rest = pushscan.scan(diff, {f["key"] for f in got})
        self.assertEqual(len(rest), 6)
        self.assertEqual(rest[-1]["kind"], "a GitHub token")


class Hold(unittest.TestCase):
    """The Git view's Push (git._push_hold): a yes okays the lines its
    question listed and nothing found since."""

    def setUp(self):
        import git  # noqa: PLC0415
        self.git = git
        self.okayed = []
        was = git.OKAY
        git.OKAY = lambda project, found, by: self.okayed.append((project, [f["key"] for f in found], by))
        self.addCleanup(setattr, git, "OKAY", was)
        git._asked.clear()

    def test_a_yes_okays_only_what_its_question_listed(self):
        got = pushscan.scan(DIFF)
        # A yes nobody was asked for is a question, not a push.
        q = self.git._push_hold("alpha", "ada", got[:2], True)
        self.assertIn("2 lines look sensitive", q["confirm"])
        self.assertEqual(self.okayed, [])
        # A line that came between the question and the yes is asked about; the two that were read are okayed.
        q = self.git._push_hold("alpha", "ada", got[:3], True)
        self.assertEqual(self.okayed, [("alpha", [got[0]["key"], got[1]["key"]], "ada")])
        self.assertIn("1 line looks sensitive", q["confirm"])
        self.assertIn("config.py:15", q["confirm"])
        # Another account's yes is not this one's, and neither is another space's.
        self.assertIsNotNone(self.git._push_hold("alpha", "bob", got[2:3], True))
        self.assertIsNotNone(self.git._push_hold("beta", "ada", got[2:3], True))
        self.assertIsNone(self.git._push_hold("alpha", "ada", got[2:3], True))
        self.assertEqual(self.okayed[-1], ("alpha", [got[2]["key"]], "ada"))

    def test_a_long_list_is_asked_about_in_parts(self):
        many = [{"path": "a.txt", "line": i, "text": f"ops{i}@acme.io", "kind": "an email address", "key": f"k{i}"} for i in range(pushscan.SHOWN + 10)]
        q = self.git._push_hold("alpha", "ada", many, False)
        self.assertIn(f"a.txt:{pushscan.SHOWN - 1} ", q["confirm"])
        self.assertNotIn(f"a.txt:{pushscan.SHOWN} ", q["confirm"])
        self.assertIn("and more, asked about after these", q["confirm"])
        q = self.git._push_hold("alpha", "ada", many, True)
        self.assertEqual(len(self.okayed[-1][1]), pushscan.SHOWN)
        self.assertIn("10 lines look sensitive", q["confirm"])
        self.assertIsNone(self.git._push_hold("alpha", "ada", many[pushscan.SHOWN:], True))


class Okayed(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        pushscan.configure(state=self.tmp, write_json=write_json)

    def test_approved_lines_pass_until_they_change(self):
        got = pushscan.scan(DIFF)
        self.assertEqual(len(pushscan.fresh("alpha", got)), 4)
        pushscan.okay("alpha", got[:2], "ada")
        left = pushscan.fresh("alpha", got)
        self.assertEqual([f["line"] for f in left], [15, 1])
        self.assertEqual(len(pushscan.fresh("beta", got)), 4, "another space's list is its own")
        changed = pushscan.scan(DIFF.replace("ghp_abcdefghijklmnopqrstuvwxyz0123456789ABCD", "ghp_zyxwvutsrqponmlkjihgfedcba9876543210DCBA"))
        self.assertEqual([f["line"] for f in pushscan.fresh("alpha", changed)], [2, 15, 1], "the changed token is asked about again")
        rec = pushscan._load()["alpha"][got[0]["key"]]
        self.assertEqual((rec["by"], rec["path"], rec["kind"]), ("ada", "config.py", "a GitHub token"))
        with open(os.path.join(self.tmp, "pushok.json")) as f:
            self.assertNotIn("ghp_", f.read(), "the approved line itself is not kept")

    def test_okaying_nothing_writes_nothing(self):
        pushscan.okay("alpha", [], "ada")
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "pushok.json")))


if __name__ == "__main__":
    unittest.main()
