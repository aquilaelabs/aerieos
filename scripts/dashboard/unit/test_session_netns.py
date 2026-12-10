"""bb-session's network for a session: the veth's far end is put
in the session's namespace by the namespace's file, never by the init's
pid, which the ip that bb-session runs (inside the PID namespace it
unshared) cannot see."""
import importlib.machinery
import importlib.util
import os
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


session = load("bb_session_netns", os.path.join(ROOT, "nodes", "bb-session"))


class Netns(unittest.TestCase):
    def test_the_far_end_goes_in_by_the_namespace_file(self):
        d = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(d, True))
        dfd = os.open(d, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, dfd)
        calls = []
        with mock.patch.object(session, "_ip", lambda *a: calls.append(a)), \
                mock.patch.object(session, "_sysctl", lambda *a: None), \
                mock.patch.object(session.os.path, "exists", lambda p: False):
            session.net_attach({"slots": 4, "base": (10 << 24) | (231 << 16)}, 4242, "proj", dfd)
        add = next(c for c in calls if c[:2] == ("link", "add"))
        self.assertEqual(add[-2:], ("netns", "/proc/4242/ns/net"))


class Ready(unittest.TestCase):
    """A session is given a network of its own only while the table that
    keeps it there is in the ruleset: the agent's mark alone is not taken."""

    def ready(self, tables_there):
        d = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(d, True))
        for name in ("resolv.conf", "ready"):
            open(os.path.join(d, name), "w").close()
        real = os.lstat

        def roots(path):
            st = real(path)
            return os.stat_result((st.st_mode & ~0o022, *st[1:4], 0, 0, *st[6:]))
        asked = []

        def nft(argv, **kw):
            asked.append(argv[1:])
            return mock.Mock(returncode=0 if argv[-1] in tables_there else 1)
        with mock.patch.object(session, "NET_DIR", d), mock.patch.object(session.os, "lstat", roots), \
                mock.patch.object(session.os, "access", lambda p, m: p == "/usr/sbin/nft"), \
                mock.patch.object(session.subprocess, "run", nft):
            try:
                os.close(session.net_ready())
                return "", asked
            except session.Refused as e:
                return str(e), asked

    def test_the_mark_with_its_table_starts_a_session(self):
        said, asked = self.ready({session.NET_TABLES[0]})
        self.assertEqual(said, "")
        self.assertEqual(asked, [["list", "table", "inet", session.NET_TABLES[0]]])

    def test_the_mark_over_a_flushed_ruleset_starts_none(self):
        said, asked = self.ready(set())
        self.assertIn("its firewall table is not in place", said)
        self.assertEqual([a[-1] for a in asked], list(session.NET_TABLES), "every name the table has had is looked for")

    def test_the_wall_s_table_is_not_taken_for_it(self):
        said, _ = self.ready(set(session.WALL_TABLES))
        self.assertIn("its firewall table is not in place", said)


if __name__ == "__main__":
    unittest.main()
