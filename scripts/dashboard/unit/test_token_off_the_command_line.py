"""A session's token reaches its terminal off every command line.

The controller sends a node terminal its session token as a word (tok:). The
agent ran sudo bb-session tty with that word, and sudo writes each command it
runs to the machine's log: every terminal opened left the whole token in the
node's journal and auth.log, which the dashboard's node log then showed. The
agent leaves it in a file only root reads and names the file in its place,
bb-session reads it once and removes it, and bb-tty is handed it in its
environment. Each side reads in the other's own text whether it takes the
token so, and one from before is given the word as it always was."""
import importlib.machinery
import importlib.util
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..", "..")
sys.path.insert(0, os.path.join(HERE, "..", "..", "agent"))
from aerieos_agent import term  # noqa: E402


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


bbs = load("bb_session_token", os.path.join(ROOT, "nodes", "bb-session"))
BBTTY = os.path.join(ROOT, "scripts", "dashboard", "bb-tty")
TOK = "bbs_" + "aGVsbG98MTc5ODMwMDAwMA" * 4
WORDS = ["u:u_0000abcd:claude:hello:b:1.2", f"tok:{TOK}", "name:ada"]


class Agent(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.dir = os.path.join(self.tmp, "tok")
        for name, was in (("TOKEN_DIR", term.TOKEN_DIR), ("_root", term._root)):
            self.addCleanup(setattr, term, name, was)
        term.TOKEN_DIR, term._root = self.dir, lambda: True
        term._read.clear()

    def program(self, name, text):
        p = os.path.join(self.tmp, name)
        with open(p, "w") as f:
            f.write(text)
        return p

    def test_through_the_helper_it_is_a_file_only_this_account_reads(self):
        helper = self.program("bb-session", "# reads tokf:NAME\n")
        for verb in ("tty", "tty-ro"):
            with self.subTest(verb=verb):
                words, env = term.handed({"argv": ["sudo", "-n", helper, verb]}, WORDS)
                self.assertEqual(env, {})
                self.assertEqual(words[:2], [WORDS[0], "name:ada"])
                self.assertTrue(re.fullmatch(r"tokf:[0-9a-f]{32}", words[2]), words)
                self.assertNotIn(TOK, " ".join(words), "the token is no word of the command")
                path = os.path.join(self.dir, words[2][5:])
                st = os.lstat(path)
                self.assertEqual((stat.S_IMODE(st.st_mode), stat.S_IMODE(os.lstat(self.dir).st_mode)), (0o600, 0o700))
                with open(path) as f:
                    self.assertEqual(f.read(), TOK)

    def test_a_helper_from_before_is_given_the_word(self):
        helper = self.program("bb-session", "# knows nothing of it\n")
        self.assertEqual(term.handed({"argv": ["sudo", "-n", helper, "tty"]}, WORDS), (WORDS, {}))
        self.assertFalse(os.path.exists(self.dir), "and nothing is left on disk")
        # ...as it is where the file cannot be written, or this is not root's to write.
        knows = self.program("bb-session-new", "tokf:")
        term._root = lambda: False
        self.assertEqual(term.handed({"argv": ["sudo", "-n", knows, "tty"]}, WORDS), (WORDS, {}))
        term._root = lambda: True
        os.makedirs(self.dir, mode=0o755)
        os.chmod(self.dir, 0o755)
        self.assertEqual(term.handed({"argv": ["sudo", "-n", knows, "tty"]}, WORDS), (WORDS, {}),
                         "a folder others read is not written to")

    def test_a_bb_tty_this_starts_itself_takes_it_in_its_environment(self):
        new = self.program("bb-tty", 'case "${AERIE_TTY_TOKEN:-}" in\n')
        self.assertEqual(term.handed({"argv": [new]}, WORDS), ([WORDS[0], "name:ada"], {"AERIE_TTY_TOKEN": TOK}))
        old = self.program("bb-tty-old", "url_tok=\n")
        self.assertEqual(term.handed({"argv": [old]}, WORDS), (WORDS, {}))
        # The real one says it.
        self.assertEqual(term.handed({"argv": [BBTTY]}, WORDS)[1], {"AERIE_TTY_TOKEN": TOK})

    def test_words_with_no_token_are_as_they_came(self):
        helper = self.program("bb-session", "tokf:")
        for words in (["sh:2:hello"], ["sh:2:hello", "tok:not-one"], ["sh:2:hello", "tok:bbs_bad!chars"], []):
            with self.subTest(words=words):
                self.assertEqual(term.handed({"argv": ["sudo", "-n", helper, "tty"]}, words), (words, {}))

    def test_a_program_refreshed_while_this_runs_is_read_again(self):
        helper = self.program("bb-session", "# from before\n")
        self.assertFalse(term.knows(helper, "tokf:"))
        self.program("bb-session", "# reads tokf:NAME, and is longer now\n")
        self.assertTrue(term.knows(helper, "tokf:"))
        self.assertFalse(term.knows(os.path.join(self.tmp, "none"), "tokf:"))

    def test_one_nothing_came_for_is_swept_by_the_next(self):
        first = term.token_file(TOK)
        old = time.time() - term.TOKEN_KEPT_S - 5
        os.utime(os.path.join(self.dir, first), (old, old))
        second = term.token_file(TOK)
        self.assertEqual(os.listdir(self.dir), [second])

    def test_the_program_is_started_with_what_was_handed(self):
        new = self.program("bb-tty", "AERIE_TTY_TOKEN")
        seen = {}

        class Ran:
            def __init__(self, argv, **kw):
                seen.update(argv=argv, env=kw["env"])
        with mock.patch.object(term.subprocess, "Popen", Ran):
            _p, fd = term.spawn({"argv": [new], "env": {"A": "1"}}, WORDS, 80, 24)
        os.close(fd)
        self.assertEqual(seen["argv"], ["setsid", "-c", new, WORDS[0], "name:ada"])
        self.assertEqual((seen["env"]["AERIE_TTY_TOKEN"], seen["env"]["A"]), (TOK, "1"))


class Helper(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(setattr, bbs, "TOKEN_DIR", bbs.TOKEN_DIR)
        bbs.TOKEN_DIR = self.tmp
        self.me = os.getuid()

    def left(self, text, mode=0o600, name="0123456789abcdef0123456789abcdef"):
        p = os.path.join(self.tmp, name)
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.chmod(p, mode)
        return name

    def test_the_file_is_read_once_and_removed(self):
        name = self.left(TOK + "\n")
        self.assertEqual(bbs._token(["sh:2:hello", f"tokf:{name}"], owner=self.me), TOK)
        self.assertEqual(os.listdir(self.tmp), [])
        self.assertEqual(bbs._token(["sh:2:hello", f"tokf:{name}"], owner=self.me), "")

    def test_a_file_that_is_not_the_agents_is_not_taken_and_is_removed(self):
        for case, mode, owner in (("anybody else reads it", 0o640, self.me), ("it is not root's own", 0o600, self.me + 1)):
            with self.subTest(case=case):
                name = self.left(TOK, mode=mode)
                self.assertEqual(bbs._token(["sh:2:hello", f"tokf:{name}"], owner=owner), "")
                self.assertEqual(os.listdir(self.tmp), [])
        name = self.left("not a token")
        self.assertEqual(bbs._token(["sh:2:hello", f"tokf:{name}"], owner=self.me), "")

    def test_a_link_at_the_name_is_not_followed_and_no_other_name_is_read(self):
        secret = os.path.join(self.tmp, "elsewhere")
        with open(secret, "w") as f:
            f.write(TOK)
        os.symlink(secret, os.path.join(self.tmp, "f" * 32))
        self.assertEqual(bbs._token(["sh:2:hello", "tokf:" + "f" * 32], owner=self.me), "")
        self.assertTrue(os.path.exists(secret), "what the link led to is untouched")
        for word in ("tokf:../elsewhere", "tokf:elsewhere", "tokf:" + "F" * 32, "tokf:"):
            with self.subTest(word=word):
                self.assertEqual(bbs._token(["sh:2:hello", word], owner=self.me), "")
        self.assertTrue(os.path.exists(secret))

    def test_an_agent_from_before_still_hands_the_word(self):
        self.assertEqual(bbs._token(["sh:2:hello", f"tok:{TOK}"]), TOK)
        self.assertEqual(bbs._token([f"tok:{TOK}"]), "", "never the first word, which is the terminal")

    def test_bb_tty_is_handed_it_in_its_environment_and_never_as_a_word(self):
        new, old = os.path.join(self.tmp, "new"), os.path.join(self.tmp, "old")
        with open(new, "w") as f:
            f.write("AERIE_TTY_TOKEN")
        with open(old, "w") as f:
            f.write("url_tok=")
        for argv in ([WORDS[0], f"tok:{TOK}", "name:ada"], [WORDS[0], "name:ada", "tokf:" + "0" * 32]):
            with self.subTest(argv=argv):
                env = {}
                self.assertEqual(bbs._tty_words(new, argv, TOK, env), [WORDS[0], "name:ada"])
                self.assertEqual(env, {"AERIE_TTY_TOKEN": TOK})
                env = {}
                self.assertEqual(bbs._tty_words(old, argv, TOK, env), [WORDS[0], "name:ada", f"tok:{TOK}"],
                                 "one from before is given the word, and never the file's name")
                self.assertEqual(env, {})

    def test_a_terminal_starts_with_the_token_off_its_words(self):
        bundle = os.path.join(self.tmp, "b")
        os.makedirs(os.path.join(bundle, "scripts", "dashboard"))
        shutil.copy(BBTTY, os.path.join(bundle, "scripts", "dashboard", "bb-tty"))
        c = {"ACCOUNT_USERS": "on", "HOME_ROOT": "/home/builder", "SESSION_USER": "builder", "BUNDLE": bundle}
        sa = mock.Mock(pw_name="builder", pw_uid=99, pw_gid=100, pw_dir="/home/builder")
        ran = {}

        def ends(path, argv, env):
            ran.update(argv=argv, env=env)
            raise SystemExit
        name = self.left(TOK)
        with mock.patch.object(bbs.os, "geteuid", return_value=0), \
                mock.patch.object(bbs, "_token", lambda argv: bbs_token(argv, owner=self.me)), \
                mock.patch.object(bbs, "_grant", return_value=(200, {"uid": "u_0000abcd"})), \
                mock.patch.object(bbs, "account_user", return_value=mock.Mock(pw_uid=1201)), \
                mock.patch.object(bbs.os, "lstat", return_value=mock.Mock(st_uid=99, st_mode=0o40700)), \
                mock.patch.object(bbs, "_root_owned", return_value=True), \
                mock.patch.object(bbs.pwd, "getpwnam", return_value=sa), \
                mock.patch.object(bbs.os, "initgroups"), mock.patch.object(bbs.os, "setgid"), \
                mock.patch.object(bbs.os, "setuid"), mock.patch.object(bbs.os, "chdir"), \
                mock.patch.object(bbs.os, "execve", ends):
            with self.assertRaises(SystemExit):
                bbs.tty(c, ["u:u_0000abcd:sh:2:hello", f"tokf:{name}", "name:ada"])
        self.assertEqual(ran["argv"][1:], ["u:u_0000abcd:sh:2:hello", "name:ada"])
        self.assertEqual(ran["env"]["AERIE_TTY_TOKEN"], TOK)
        self.assertNotIn(TOK, " ".join(ran["argv"]))


bbs_token = bbs._token


class Launcher(unittest.TestCase):
    """bb-tty's own lines that take the token, run as bash runs them."""
    def taken(self, env, *words):
        with open(BBTTY, encoding="utf-8") as f:
            text = f.read()
        part = text[text.index('url_tok=""\n'):]
        part = part[:part.index("\ndone\n") + len("\ndone\n")]
        script = ('set -u; account=u_0000abcd\n' + part
                  + 'printf "%s|%s|%s" "$url_tok" "${AERIE_TOKEN:-}" "${AERIE_TTY_TOKEN-gone}"\n')
        r = subprocess.run(["bash", "-c", script, "bb-tty", "sh:2:hello", *words], capture_output=True, text=True,
                           env={"PATH": os.environ["PATH"], **env}, check=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.split("|")

    def test_it_is_taken_from_the_environment_and_gone_from_it(self):
        self.assertEqual(self.taken({"AERIE_TTY_TOKEN": TOK}), [TOK, TOK, "gone"])

    def test_a_word_is_still_taken_from_one_before(self):
        self.assertEqual(self.taken({}, f"tok:{TOK}", "name:ada"), [TOK, TOK, "gone"])

    def test_only_the_tokens_own_shape_is_taken(self):
        for bad in ("bbs_has space", "bbs_semi;colon", "ghp_notours", "bbs_$(id)", ""):
            with self.subTest(bad=bad):
                self.assertEqual(self.taken({"AERIE_TTY_TOKEN": bad}), ["", "", "gone"])


if __name__ == "__main__":
    unittest.main()
