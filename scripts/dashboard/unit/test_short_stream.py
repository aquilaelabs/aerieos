"""A reply that says a length and sends fewer bytes ends its connection: a
file that shrank while it was sent, a node's stream that stopped early. A
whole one keeps the connection as it was."""
import io
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import server  # noqa: E402


class Asker:
    def __init__(self):
        self.close_connection, self.wfile, self.sent, self.headers = False, io.BytesIO(), {}, {}

    def send_response(self, code):
        self.code = code

    def send_header(self, k, v):
        self.sent[k] = v

    def end_headers(self):
        pass

    def _q(self):
        return {"node": ["n_1"], "root": ["/srv"], "path": ["a.bin"], "dl": ["1"]}

    def _node_files_admin(self):
        return True


class Shrunk:
    """A path whose file is shorter by the time it is read than its size said."""
    def __init__(self, path, said):
        self.path, self.said = path, said

    def stat(self):
        return mock.Mock(st_size=self.said)

    def __fspath__(self):
        return str(self.path)


class SendFile(unittest.TestCase):
    def send(self, said):
        d = tempfile.mkdtemp()
        p = pathlib.Path(d, "f")
        p.write_bytes(b"x" * 10)
        a = Asker()
        server.Handler._send_file(a, {"ctype": "text/plain", "headers": {}, "path": Shrunk(p, said)})
        return a

    def test_a_whole_file_keeps_the_connection(self):
        a = self.send(10)
        self.assertEqual((a.sent["Content-Length"], len(a.wfile.getvalue())), ("10", 10))
        self.assertFalse(a.close_connection)

    def test_a_file_that_shrank_ends_it(self):
        a = self.send(25)
        self.assertEqual((a.sent["Content-Length"], len(a.wfile.getvalue())), ("25", 10))
        self.assertTrue(a.close_connection)


class Up:
    def __init__(self, chunks):
        self.chunks, self.closed = list(chunks), False

    def recv(self, n):
        return self.chunks.pop(0) if self.chunks else b""

    def close(self):
        self.closed = True


class NodeFile(unittest.TestCase):
    def read(self, chunks, rest=b"ab"):
        a, up = Asker(), Up(chunks)
        with mock.patch.object(server.fileexplorer, "_target", lambda *x: {"node": {"name": "one"}}), \
                mock.patch.object(server.fileexplorer, "open_request", lambda tg, req: up), \
                mock.patch.object(server.fileexplorer, "read_head", lambda u: (200, {"content-length": "8", "x-size": "8"}, rest)):
            server.Handler._get_node_files_read(a)
        return a, up

    def test_a_whole_stream_keeps_the_connection(self):
        a, up = self.read([b"cdef", b"gh"])
        self.assertEqual(a.wfile.getvalue(), b"abcdefgh")
        self.assertFalse(a.close_connection)
        self.assertTrue(up.closed)

    def test_a_stream_the_node_ends_short_ends_it(self):
        a, _ = self.read([b"cd"])
        self.assertEqual(a.wfile.getvalue(), b"abcd")
        self.assertTrue(a.close_connection)

    def test_a_stream_that_fails_part_way_ends_it(self):
        class Broken(Up):
            def recv(self, n):
                raise OSError("reset")
        a, up = Asker(), Broken([])
        with mock.patch.object(server.fileexplorer, "_target", lambda *x: {"node": {"name": "one"}}), \
                mock.patch.object(server.fileexplorer, "open_request", lambda tg, req: up), \
                mock.patch.object(server.fileexplorer, "read_head", lambda u: (200, {"content-length": "8", "x-size": "8"}, b"ab")):
            with self.assertRaises(OSError):
                server.Handler._get_node_files_read(a)
        self.assertTrue(a.close_connection)


if __name__ == "__main__":
    unittest.main()
