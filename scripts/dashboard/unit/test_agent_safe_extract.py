"""The one way the agent unpacks a tar (base.safe_extract): everything lands
under the folder named and nowhere else, with tarfile's own filter and, where
a node's Python has none, by the agent's own check of each member; the
store's unpack script carries the same text, and the agent's zip still loads
with it."""
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import agentpkg  # noqa: E402

AGENT = agentpkg.load("safe_extract")
base = AGENT.module("base")


def tar_of(*members):
    """A tar's bytes: (name, kind, what) each, kind f (a file of `what`), d,
    s (a link to `what`), h (a hard link to `what`) or p (a pipe)."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name, kind, what in members:
            m = tarfile.TarInfo(name)
            m.uid, m.gid, m.uname, m.gname = 4242, 4242, "nobody-here", "nobody-here"
            if kind == "f":
                m.size, m.mode = len(what), 0o6777
                tar.addfile(m, io.BytesIO(what))
                continue
            m.type = {"d": tarfile.DIRTYPE, "s": tarfile.SYMTYPE, "h": tarfile.LNKTYPE, "p": tarfile.FIFOTYPE}[kind]
            m.mode = 0o755
            if kind in "sh":
                m.linkname = what
            tar.addfile(m)
    return buf.getvalue()


GOOD = (("app", "d", ""), ("app/run", "f", b"#!/bin/sh\n"), ("app/sub", "d", ""), ("app/sub/up", "s", "../run"),
        ("app/same", "h", "app/run"))
BAD = {"a name with ..": (("app", "d", ""), ("app/../../out", "f", b"x")),
       "a name from the root": (("/etc/out", "f", b"x"),),
       "a link from the root": (("l", "s", "/etc"),),
       "a link above the folder": (("l", "s", "../outside"),),
       "a link that leaves by a link": (("a", "d", ""), ("a/b", "s", "."), ("m", "s", "a/b/../..")),
       "a file through a link out": (("l", "s", ".."), ("l/out", "f", b"x")),
       "a hard link out": (("h", "h", "../outside"),),
       "a pipe": (("p", "p", ""),)}


class Both:
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.into = os.path.join(self.tmp, "into")
        os.mkdir(self.into)
        with open(os.path.join(self.tmp, "outside"), "w") as f:
            f.write("as it was")

    def unpack(self, data, stream=False):
        with tarfile.open(fileobj=io.BytesIO(data), mode="r|" if stream else "r") as tar:
            base.safe_extract(tar, self.into)

    def test_a_plain_tar_lands_whole_as_a_file_and_as_a_stream(self):
        for stream in (False, True):
            shutil.rmtree(self.into)
            os.mkdir(self.into)
            self.unpack(tar_of(*GOOD), stream)
            with open(os.path.join(self.into, "app", "sub", "up"), "rb") as f:
                self.assertEqual(f.read(), b"#!/bin/sh\n", "a link that stays inside is kept")
            st = os.stat(os.path.join(self.into, "app", "run"))
            self.assertEqual(st.st_mode & 0o7022, 0, "no setuid bit and nobody else's to write")
            self.assertEqual(st.st_uid, os.getuid())
            self.assertEqual(st.st_nlink, 2)

    def test_nothing_lands_outside_the_folder(self):
        for why, members in BAD.items():
            shutil.rmtree(self.into)
            os.mkdir(self.into)
            # Refused; or, by tarfile's own filter, kept inside (a name
            # without its slash, a link's target made plain).
            try:
                self.unpack(tar_of(*members))
            except tarfile.TarError:
                pass
            top = os.path.realpath(self.into)
            for d, dirs, files in os.walk(self.into):
                for x in dirs + files:
                    self.assertTrue((os.path.realpath(os.path.join(d, x)) + "/").startswith(top + "/"), f"{why}: {x}")
            self.assertEqual(sorted(os.listdir(self.tmp)), ["into", "outside"], why)
            with open(os.path.join(self.tmp, "outside")) as f:
                self.assertEqual(f.read(), "as it was", why)


class WithTheFilter(Both, unittest.TestCase):
    pass


@unittest.skipUnless(hasattr(tarfile, "data_filter"), "this Python has no filter to leave out")
class WithNone(Both, unittest.TestCase):
    """A node's older Python: the agent's own check is all there is."""

    def setUp(self):
        super().setUp()
        seen = types.SimpleNamespace(TarError=tarfile.TarError)
        patch = mock.patch.object(base, "tarfile", seen)
        patch.start()
        self.addCleanup(patch.stop)

    def test_it_is_the_agents_own_check_that_refuses(self):
        for why, members in BAD.items():
            with self.assertRaises(tarfile.TarError, msg=why) as got:
                self.unpack(tar_of(*members))
            self.assertRegex(str(got.exception), "leaves the folder|neither a file", why)


class TheStoresScript(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.script = AGENT.module("workspace")._STORE_UNPACK

    def run_it(self, data, name):
        return subprocess.run([sys.executable, "-I", "-c", self.script, self.tmp, name], input=data,
                              capture_output=True, check=False)

    def test_it_unpacks_a_bundle_with_the_same_function(self):
        self.assertIn("def safe_extract(tar, into):", self.script)
        r = self.run_it(tar_of(("scripts", "d", ""), ("scripts/aerie", "f", b"#!/bin/sh\n")), "b1")
        self.assertEqual((r.returncode, r.stdout.split()[:1]), (0, [b"unpacked"]), r.stderr)
        self.assertTrue(os.access(os.path.join(self.tmp, "b1", "scripts", "aerie"), os.X_OK))

    def test_and_keeps_nothing_of_one_that_reaches_out(self):
        r = self.run_it(tar_of(("scripts", "d", ""), ("scripts/../../out", "f", b"x")), "b2")
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "b2")))
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.tmp), "out")))


class TheZip(unittest.TestCase):
    def test_the_agent_as_a_node_runs_it_still_carries_the_script(self):
        # The script's text is read from the function's source, which a
        # package inside a zip has to give as a folder of files does.
        bundle = AGENT.module("bundle")
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        z = os.path.join(d, "agent")
        with open(z, "wb") as f:
            f.write(bundle.build(os.path.dirname(agentpkg.PKG)))
        ask = ("import sys; sys.path.insert(0, sys.argv[1]); from aerieos_agent import workspace; "
               "print('def safe_extract(tar, into):' in workspace._STORE_UNPACK)")
        r = subprocess.run([sys.executable, "-c", ask, z], capture_output=True, text=True, check=False, cwd=d)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "True"), r.stderr)


if __name__ == "__main__":
    unittest.main()
