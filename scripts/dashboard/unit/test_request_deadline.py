"""A request is read under a deadline: a connection that sends nothing, a
header sent a byte now and then, or a body promised and never finished gives
its thread back, while the handler's own work waits as long as it takes.
The real handler's reading, served on a loopback port with the limits
shortened."""
import json
import os
import socket
import sys
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import server  # noqa: E402


class H(server.Handler):
    seen = []

    def do_GET(self):
        H.seen.append(self.connection.gettimeout())
        self._json({"ok": True})

    def do_POST(self):
        body = self._read_body(int(self.headers.get("Content-Length", 0)))
        if body is None:
            return
        H.seen.append(self.connection.gettimeout())
        self._json({"got": body.decode()})


def closed_within(sock, seconds):
    """Whether the server ends the connection within `seconds`, and what
    it sent first."""
    sock.settimeout(seconds)
    got = b""
    try:
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                return True, got
            got += chunk
    except TimeoutError:
        return False, got


class Deadline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.patches = [mock.patch.object(server, "KEEP_IDLE_S", 0.4), mock.patch.object(server, "HEAD_S", 0.6),
                       mock.patch.object(server, "BODY_S", 0.5)]
        for p in cls.patches:
            p.start()
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        cls.httpd.daemon_threads = True
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        for p in cls.patches:
            p.stop()

    def dial(self):
        s = socket.create_connection(self.httpd.server_address, timeout=5)
        self.addCleanup(s.close)
        return s

    def reply(self, s):
        s.settimeout(5)
        got = b""
        while b"\r\n\r\n" not in got:
            got += s.recv(65536)
        head, _, body = got.partition(b"\r\n\r\n")
        n = int([ln.split(b":")[1] for ln in head.split(b"\r\n") if ln.lower().startswith(b"content-length")][0])
        while len(body) < n:
            body += s.recv(65536)
        return int(head.split()[1]), json.loads(body)

    def test_a_connection_that_sends_nothing_is_ended(self):
        ended, got = closed_within(self.dial(), 3)
        self.assertTrue(ended)
        self.assertEqual(got, b"")

    def test_a_header_sent_a_byte_now_and_then_is_ended(self):
        s = self.dial()
        stop = threading.Event()

        def drip():
            for ch in b"GET / HTTP/1.1\r\nX-Slow: " + b"a" * 200:
                if stop.is_set():
                    return
                try:
                    s.sendall(bytes([ch]))
                except OSError:
                    return
                time.sleep(0.1)
        threading.Thread(target=drip, daemon=True).start()
        t0 = time.monotonic()
        ended, _ = closed_within(s, 5)
        stop.set()
        self.assertTrue(ended, "each byte came inside the socket's own timeout, and the deadline is the whole header's")
        self.assertLess(time.monotonic() - t0, 3)

    def test_a_request_is_served_and_the_kept_connection_s_next(self):
        s = self.dial()
        H.seen.clear()
        for _ in range(2):
            s.sendall(b"GET /x HTTP/1.1\r\nHost: h\r\n\r\n")
            self.assertEqual(self.reply(s), (200, {"ok": True}))
        self.assertEqual(H.seen, [None, None], "the handler's own work is under no timeout")
        ended, _ = closed_within(s, 3)
        self.assertTrue(ended, "a kept connection that asks nothing more is ended")

    def test_a_body_that_comes_is_read(self):
        s = self.dial()
        H.seen.clear()
        s.sendall(b"POST /x HTTP/1.1\r\nHost: h\r\nContent-Length: 5\r\n\r\nhe")
        time.sleep(0.1)
        s.sendall(b"llo")
        self.assertEqual(self.reply(s), (200, {"got": "hello"}))
        self.assertEqual(H.seen, [None])

    def test_a_body_promised_and_not_sent_is_refused_and_ended(self):
        s = self.dial()
        s.sendall(b"POST /x HTTP/1.1\r\nHost: h\r\nContent-Length: 50\r\n\r\nhalf")
        ended, got = closed_within(s, 4)
        self.assertTrue(ended)
        self.assertTrue(got.startswith(b"HTTP/1.1 408 "), got[:40])
        self.assertIn(b"did not arrive in time", got)

    def test_a_body_ended_short_by_the_client_is_what_came(self):
        s = self.dial()
        s.sendall(b"POST /x HTTP/1.1\r\nHost: h\r\nContent-Length: 50\r\n\r\nhalf")
        s.shutdown(socket.SHUT_WR)
        self.assertEqual(self.reply(s), (200, {"got": "half"}))


class Lines(unittest.TestCase):
    def test_a_line_is_cut_at_its_limit_and_at_its_end(self):
        a, b = socket.socketpair()
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        b.sendall(b"GET / HTTP/1.1\r\nHost: h\r\n\r\nrest")
        r = server.HeadReader(a, a.makefile("rb"), 1, 1)
        self.assertEqual(r.readline(65537), b"GET / HTTP/1.1\r\n")
        self.assertEqual(r.readline(4), b"Host")
        self.assertEqual(r.readline(), b": h\r\n")
        self.assertEqual(r.readline(), b"\r\n")
        self.assertEqual(r.rfile.read(4), b"rest", "what follows the headers stays in the stream for the handler")


if __name__ == "__main__":
    unittest.main()
