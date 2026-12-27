"""A websocket's frames as the controller and a node's agent read them.

A message sent in several frames is one message: each part was read as a
message of its own and every part after the first dropped, so a paste a
browser split lost its rest. And a frame is of a bounded length: its head
may say 2^63 bytes, and this end waited for them all, growing as they came,
for any account that could open a terminal, a log or a screen."""
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import termws  # noqa: E402

import agentpkg  # noqa: E402
agent = agentpkg.load("aerieos_agent_ws_frames")
screen = agent.module("screen")

MASK = b"\x1f\x2e\x3d\x4c"


def sent(payload, opcode=1, fin=True, mask=MASK, says=None):
    """One frame as a client sends it (masked), or as a server does
    (mask=None). `says` is the length its head claims, where that is not
    the payload's own."""
    n = len(payload) if says is None else says
    bit = 0x80 if mask else 0
    head = bytes([(0x80 if fin else 0) | opcode])
    if n < 126:
        head += bytes([bit | n])
    elif n < 65536:
        head += bytes([bit | 126]) + struct.pack(">H", n)
    else:
        head += bytes([bit | 127]) + struct.pack(">Q", n)
    if not mask:
        return head + payload
    return head + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(payload))


class Readers(unittest.TestCase):
    """The two readers are one reading: the controller's and the agent's."""

    def each(self):
        for name, make, most in (("controller", termws.Frames, termws.FRAME_MOST), ("agent", screen._Frames, screen.FRAME_MOST)):
            with self.subTest(reader=name):
                yield make, most

    def test_a_frame_whole_in_pieces_and_from_either_end(self):
        for make, _most in self.each():
            self.assertEqual(make().feed(sent(b"hello")), [(1, b"hello")])
            self.assertEqual(make().feed(sent(b"hello", mask=None, opcode=2)), [(2, b"hello")], "a server's, unmasked")
            self.assertEqual(make().feed(sent(b"")), [(1, b"")])
            f, got = make(), []
            for c in sent(b"one byte at a time"):
                got += f.feed(bytes([c]))
            self.assertEqual(got, [(1, b"one byte at a time")])
            big = bytes(range(256)) * 300                       # the eight-byte length
            self.assertEqual(make().feed(sent(big, opcode=2)), [(2, big)])
            mid = b"x" * 300                                    # the two-byte length
            self.assertEqual(make().feed(sent(mid) + sent(b"next")), [(1, mid), (1, b"next")])

    def test_a_message_in_several_frames_is_one_message(self):
        for make, _most in self.each():
            f = make()
            self.assertEqual(f.feed(sent(b"a long ", fin=False)), [], "nothing until it is whole")
            self.assertEqual(f.feed(sent(b"paste, ", opcode=0, fin=False)), [])
            self.assertEqual(f.feed(sent(b"split", opcode=0)), [(1, b"a long paste, split")])
            # A ping between its parts is answered when it comes, and the message is still one.
            f = make()
            got = f.feed(sent(b"\x000first", opcode=2, fin=False) + sent(b"p", opcode=9) + sent(b" second", opcode=0))
            self.assertEqual(got, [(9, b"p"), (2, b"\x000first second")])
            # A part of no message is nothing, and the next message is read as it is.
            self.assertEqual(make().feed(sent(b"stray", opcode=0) + sent(b"ok")), [(1, b"ok")])

    def test_a_frame_past_the_most_ends_the_connection_before_its_body_comes(self):
        for make, most in self.each():
            f = make()
            head = sent(b"", says=most + 1)[:14]                # its head and mask, no body yet
            self.assertEqual(f.feed(head), [(8, b"")], "said at the head: nothing is waited for")
            self.assertEqual(len(f.buf), 0)
            self.assertEqual(f.feed(b"x" * 4096), [(8, b"")], "and nothing after it is read")
            self.assertEqual(len(f.buf), 0)
            self.assertEqual(make().feed(sent(b"", says=1 << 62)[:14]), [(8, b"")])
            # What came whole before it is still handed back, in order.
            self.assertEqual(make().feed(sent(b"fine") + sent(b"", says=most + 1)[:14]), [(1, b"fine"), (8, b"")])

    def test_a_message_of_many_parts_is_held_to_the_same_most(self):
        for make, most in self.each():
            f = make()
            part = b"z" * (1 << 20)
            got = []
            for _ in range(most // len(part)):
                got += f.feed(sent(part, opcode=0 if f.part is not None else 2, fin=False, mask=None))
            self.assertEqual(got, [], "inside the most, still arriving")
            self.assertEqual(f.feed(sent(b"one more", opcode=0, mask=None)), [(8, b"")])
            self.assertIsNone(f.part)

    def test_the_most_is_far_past_a_paste(self):
        for _make, most in self.each():
            self.assertGreaterEqual(most, 4 << 20)
            self.assertLessEqual(most, 64 << 20)


class Heads(unittest.TestCase):
    def test_a_request_whose_head_never_ends_is_answered_not_raised(self):
        # 8 KiB and no blank line, for the file explorer's path: reading on
        # for its body raised in the connection's own thread.
        import socket
        import threading
        ours, theirs = socket.socketpair()
        self.addCleanup(ours.close)
        self.addCleanup(theirs.close)
        raised = []

        def serve():
            try:
                screen.serve_one(theirs, b"k" * 32)
            except Exception as e:  # noqa: BLE001 (the test is that there is none)
                raised.append(e)
        t = threading.Thread(target=serve, daemon=True)
        t.start()
        ours.sendall(b"GET /files?op=list HTTP/1.1\r\nX-Long: " + b"a" * 9000)
        ours.settimeout(5)
        got = ours.recv(200)
        t.join(5)
        self.assertEqual(raised, [])
        self.assertTrue(got.startswith(b"HTTP/1.1 400 "), got[:60])
        self.assertIn(b"ends in a blank line", got)


if __name__ == "__main__":
    unittest.main()
