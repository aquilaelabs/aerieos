"""The agent's half of shipping an image between two nodes: an
upload step sends a file of its job's compose directory to the controller's
image verb and removes it here; a fetch step brings one into that
directory; nothing outside the directory and no other verb is touched."""
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import agentpkg  # noqa: E402

AGENT = agentpkg.load("ship")
WorkMixin = AGENT.module("work").WorkMixin


class Ctl:
    def __init__(self):
        self.calls = []

    def upload(self, verb, src, timeout=0, offset=0, length=None):
        self.calls.append(("upload", verb, src.read()))
        return 200, {"ok": True}

    def upload_pieces(self, verb, src, piece, timeout=0, say=None):
        self.calls.append(("pieces", verb, src.read()))
        return 200, {"ok": True}

    def fetch(self, verb, dest, timeout=0):
        self.calls.append(("fetch", verb))
        with open(dest, "wb") as f:
            f.write(b"the image")
        return 200, ""


class Job:
    def __init__(self):
        self.said = []

    def say(self, s):
        self.said.append(s)


class Box(WorkMixin):
    def __init__(self):
        self.ctl = Ctl()
        self.state = {}

    def drop_privileges(self, env):
        return {}


class Ship(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cdir = os.path.join(self.tmp, "compose", "web")
        os.makedirs(self.cdir)
        self.box = Box()

    def test_upload_sends_and_removes(self):
        with open(os.path.join(self.cdir, "image.tar"), "wb") as f:
            f.write(b"layers")
        st, code = self.box.ship_step(Job(), {"upload": "{cdir}/image.tar", "to": "devimage-put?job=j_1"}, self.cdir)
        self.assertEqual((st, code), ("succeeded", 0))
        self.assertEqual(self.box.ctl.calls, [("upload", "devimage-put?job=j_1", b"layers")])
        self.assertFalse(os.path.exists(os.path.join(self.cdir, "image.tar")), "removed once sent")

    def test_what_is_sent_is_the_file_opened_and_never_what_a_link_at_its_name_leads_to(self):
        secret = os.path.join(self.tmp, "secret")
        with open(secret, "w") as f:
            f.write("the node's token")
        os.mkdir(os.path.join(self.tmp, "elsewhere"))
        os.symlink(secret, os.path.join(self.tmp, "elsewhere", "image.tar"))
        os.mkdir(os.path.join(self.cdir, "out"))
        with open(os.path.join(self.cdir, "out", "image.tar"), "wb") as f:
            f.write(b"layers")
        # The folder's account swaps the folder the file is in for one whose
        # file of that name is a link, after the path was checked and before
        # it is opened.
        was = os.path.realpath

        def swapped(path, *a, **k):
            real = was(path, *a, **k)
            if path.endswith("out/image.tar"):
                os.rename(os.path.join(self.cdir, "out"), os.path.join(self.cdir, "was"))
                os.symlink(os.path.join(self.tmp, "elsewhere"), os.path.join(self.cdir, "out"))
            return real
        os.path.realpath = swapped
        self.addCleanup(setattr, os.path, "realpath", was)
        job = Job()
        st, code = self.box.ship_step(job, {"upload": "{cdir}/out/image.tar", "to": "devimage-put?job=j_1"}, self.cdir)
        self.assertEqual((st, code), ("failed", 66), job.said)
        self.assertEqual(self.box.ctl.calls, [])
        with open(secret) as f:
            self.assertEqual(f.read(), "the node's token", "and it is not removed")

    def test_a_folder_or_a_pipe_at_the_name_is_not_sent(self):
        os.mkdir(os.path.join(self.cdir, "image.tar"))
        os.mkfifo(os.path.join(self.cdir, "data.tar"))
        for name in ("image.tar", "data.tar", "none.tar"):
            st, code = self.box.ship_step(Job(), {"upload": "{cdir}/" + name, "to": "devimage-put?job=j_1"}, self.cdir)
            self.assertEqual((st, code), ("failed", 66), name)
        self.assertEqual(self.box.ctl.calls, [])

    def test_through_a_public_hostname_an_instances_data_goes_in_pieces(self):
        with open(os.path.join(self.cdir, "data.tar"), "wb") as f:
            f.write(b"volumes")
        self.box.state = {"reach": "public"}
        st, _ = self.box.ship_step(Job(), {"upload": "{cdir}/data.tar", "to": "devdata-put?job=j_1"}, self.cdir)
        self.assertEqual(st, "succeeded")
        self.assertEqual(self.box.ctl.calls, [("pieces", "devdata-put?job=j_1", b"volumes")])

    def test_fetch_brings_it_into_the_directory(self):
        st, _ = self.box.ship_step(Job(), {"fetch": "devimage?job=j_2", "dest": "{cdir}/image.tar"}, self.cdir)
        self.assertEqual(st, "succeeded")
        with open(os.path.join(self.cdir, "image.tar"), "rb") as f:
            self.assertEqual(f.read(), b"the image")

    def test_nothing_outside_the_directory_or_another_verb(self):
        outside = os.path.join(self.tmp, "secret")
        with open(outside, "w") as f:
            f.write("x")
        for stp in ({"upload": outside, "to": "devimage-put?job=j"},
                    {"upload": "{cdir}/../../secret", "to": "devimage-put?job=j"},
                    {"fetch": "devimage?job=j", "dest": "/etc/passwd"},
                    {"upload": "{cdir}/x", "to": "sync-put?project=alpha&path=x"},
                    {"fetch": "file?job=j", "dest": "{cdir}/x"}):
            st, code = self.box.ship_step(Job(), stp, self.cdir)
            self.assertEqual((st, code), ("failed", 78), stp)
        self.assertEqual(self.box.ctl.calls, [])
        self.assertTrue(os.path.exists(outside))


class Conn:
    """An HTTP connection that keeps what it was sent."""

    def __init__(self):
        self.sent, self.headers = b"", {}

    def putrequest(self, *a):
        pass

    def putheader(self, k, v):
        self.headers[k] = v

    def endheaders(self):
        pass

    def send(self, chunk):
        self.sent += chunk

    def getresponse(self):
        return type("R", (), {"status": 200, "read": lambda self: b'{"ok": true}'})()

    def close(self):
        pass


class TheClient(unittest.TestCase):
    def setUp(self):
        self.c = AGENT.Controller("https://bb.example.com", "tok", AGENT.Controller.CA)
        self.conns = []
        self.c._conn = lambda timeout: self.conns.append(Conn()) or self.conns[-1]
        fd, self.path = tempfile.mkstemp()
        self.addCleanup(os.unlink, self.path)
        with os.fdopen(fd, "wb") as f:
            f.write(b"0123456789")

    def test_an_open_file_is_sent_as_a_path_is_and_left_open(self):
        with open(self.path, "rb") as f:
            self.assertEqual(self.c.upload("devimage-put?job=j", f), (200, {"ok": True}))
            self.assertFalse(f.closed)
            self.assertEqual(self.c.upload("devimage-put?job=j", f, offset=4, length=3), (200, {"ok": True}))
        self.assertEqual(self.c.upload("devimage-put?job=j", self.path), (200, {"ok": True}))
        self.assertEqual([c.sent for c in self.conns], [b"0123456789", b"456", b"0123456789"])
        self.assertEqual([c.headers["Content-Length"] for c in self.conns], ["10", "3", "10"])

    def test_in_pieces_an_open_file_is_measured_by_itself(self):
        with open(self.path, "rb") as f:
            os.unlink(self.path)
            self.addCleanup(lambda: open(self.path, "wb").close())
            code, _ = self.c.upload_pieces("devdata-put?job=j", f, 4)
        self.assertEqual(code, 200)
        self.assertEqual(self.conns[0].sent, b"0123", "the first piece, of a file whose name is gone")


if __name__ == "__main__":
    unittest.main()
