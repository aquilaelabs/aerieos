"""AerieOS's own terminal, the controller's half: the page's
websocket at /termws, answered here.

server.py decides everything first: whose terminal it is, whether this
account may open it, where it runs, and bb-tty's words (the account, and
for a node the session token, the name and the owner mark). This module only carries it:

  * a terminal on this controller runs bb-tty with those words in a pty of
    its own, through the node agent's own term.py (loaded by path, so the
    two ends are one implementation);
  * a terminal on a node is a websocket to that node's screen relay at
    /term, signed with the node's screen key over the terminal it is (the
    kind and the words) and the minute, then spliced byte for byte.

The wire is the same at every hop: binary frames, the browser's a type
byte (0 keys, 1 a resize as JSON, and to a log followed here 2 and 3, its
tab off the screen and back) and its body, the terminal's the pty's bytes;
the close says why it ended. `alive`, asked every few seconds,
ends a terminal whose grant was taken away while it was open (step 9).
"""
import base64
import hashlib
import importlib.util
import os
import selectors
import struct
import time
import urllib.parse

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
CHECK_S = 5
AGENT_DIR = ""      # the node agent's directory, set by configure()
_term = {}


def configure(*, agent_dir):
    global AGENT_DIR
    AGENT_DIR = agent_dir
    _term.clear()


def term():
    """The node agent's term.py, loaded once by path: stdlib alone."""
    if "mod" not in _term:
        spec = importlib.util.spec_from_file_location(
            "bb_agent_term", os.path.join(str(AGENT_DIR), "aerieos_agent", "term.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _term["mod"] = mod
    return _term["mod"]


def relaytls():
    """The node agent's relaytls.py, loaded once by path as term.py is: the
    TLS the relay's port is spoken to with, and the pin."""
    if "tls" not in _term:
        spec = importlib.util.spec_from_file_location(
            "bb_agent_relaytls", os.path.join(str(AGENT_DIR), "aerieos_agent", "relaytls.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _term["tls"] = mod
    return _term["tls"]


def frame(payload, opcode=2):
    """A frame from this end: never masked."""
    n = len(payload)
    head = bytes([0x80 | opcode])
    if n < 126:
        head += bytes([n])
    elif n < 65536:
        head += bytes([126]) + struct.pack(">H", n)
    else:
        head += bytes([127]) + struct.pack(">Q", n)
    return head + payload


# The most one frame, or one message of several, may be: far past a paste
# or a screen's update, and a bound on what one connection can make this end
# hold. A frame's head may say 2^63 bytes, and this end waited for them all,
# growing as they came.
FRAME_MOST = 16 << 20


class Frames:
    """The browser's messages as they arrive: (opcode, payload) once whole. A
    message sent in several frames is handed back as one, under its first
    frame's opcode: each part was read as a message of its own, and every
    part after the first dropped. A frame or a message past FRAME_MOST ends
    the connection: a close is handed back, then and for whatever follows."""
    def __init__(self):
        self.buf = bytearray()
        self.part = None        # (opcode, what has come) of a message still arriving
        self.over = False

    def feed(self, data):
        if self.over:
            return [(8, b"")]
        self.buf += data
        out = []
        while True:
            b = self.buf
            if len(b) < 2:
                return out
            fin, op, n, i = b[0] & 0x80, b[0] & 0x0F, b[1] & 0x7F, 2
            if n == 126:
                if len(b) < 4:
                    return out
                n, i = struct.unpack(">H", b[2:4])[0], 4
            elif n == 127:
                if len(b) < 10:
                    return out
                n, i = struct.unpack(">Q", b[2:10])[0], 10
            if n > FRAME_MOST or (self.part is not None and len(self.part[1]) + n > FRAME_MOST):
                self.over, self.buf, self.part = True, bytearray(), None
                out.append((8, b""))
                return out
            masked = b[1] & 0x80
            if len(b) < i + (4 if masked else 0) + n:
                return out
            mask = bytes(b[i:i + 4]) if masked else b""
            i += 4 if masked else 0
            # Unmasked whole: the mask repeated over the payload, one XOR of
            # two integers, rather than a byte at a time.
            body = bytes(b[i:i + n])
            if masked and n:
                key = (mask * (n // 4 + 1))[:n]
                body = (int.from_bytes(body, "big") ^ int.from_bytes(key, "big")).to_bytes(n, "big")
            del self.buf[:i + n]
            if op >= 8:
                # A close, a ping or a pong: whole by itself, between a message's parts too.
                out.append((op, body))
            elif op == 0:
                if self.part is None:
                    continue            # a part of no message
                self.part[1].extend(body)
                if fin:
                    out.append((self.part[0], bytes(self.part[1])))
                    self.part = None
            elif fin:
                out.append((op, body))
            else:
                self.part = (op, bytearray(body))


def accept_key(client_key):
    # SHA-1 because RFC 6455 says so: the accept key is a handshake, not a secret.
    return base64.b64encode(hashlib.sha1((client_key + WS_GUID).encode()).digest()).decode()  # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1


def upgrade(handler):
    """Answer the browser's handshake on the handler's own connection, or
    "" for a request that is not one."""
    key = handler.headers.get("Sec-WebSocket-Key", "")
    if "websocket" not in handler.headers.get("Upgrade", "").lower() or not key:
        return ""
    handler.close_connection = True
    handler.wfile.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                         f"Sec-WebSocket-Accept: {accept_key(key)}\r\n\r\n").encode())
    handler.wfile.flush()
    return "ok"


def close(conn, why, code=1000):
    """End the browser's socket saying why, for its tab."""
    try:
        conn.sendall(frame(struct.pack(">H", code) + str(why).encode()[:120], 8))
    except OSError:
        pass


def local(conn, words, *, bbtty, env, cwd, ro, cols, rows, alive):
    """A terminal on this controller: bb-tty with its words in a pty."""
    t = term()
    spec = {"kind": "ro" if ro else "rw", "argv": list(words), "cols": cols, "rows": rows}
    how = {"argv": [bbtty], "env": dict(env, **({"AERIE_TTY_RO": "1"} if ro else {})), "who": {}, "cwd": cwd}
    try:
        t.relay(conn, Frames(), frame, spec, how, alive=alive)
    except OSError as e:
        close(conn, f"the terminal could not start here: {e}")


def node(conn, *, host, port, key, kind, words, cols, rows, alive, extra=None, pin="", once=False):
    """A terminal on a node: its screen relay's /term, signed, then the
    two sockets spliced until either closes or `alive` says no more.
    `extra`: more fields for the signed open (the sealed sign-ins' keys).
    `pin`: the relay's certificate as the node reported it, so the
    stream is TLS to that certificate and no other; `once`: the node takes
    a request once, so a value made here is signed with it."""
    t, rt = term(), relaytls()
    blob = t.pack({**(extra or {}), "kind": kind, "argv": list(words), "cols": cols, "rows": rows})
    when = int(time.time())
    nonce = os.urandom(12).hex() if once else ""
    q = urllib.parse.urlencode({"a": blob, "t": when, "s": t.sign(key, rt.subject(blob, nonce), when), **({"n": nonce} if nonce else {})})
    try:
        up = rt.connect(host, port, pin, timeout=5)
    except rt.Refused as e:
        return close(conn, str(e)[:120])
    except OSError:
        return close(conn, f"the node did not answer on {host}:{port}")
    try:
        ckey = base64.b64encode(os.urandom(16)).decode()
        up.sendall((f"GET /term?{q} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
                    f"Connection: Upgrade\r\nSec-WebSocket-Key: {ckey}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        up.settimeout(15)
        while b"\r\n\r\n" not in head and len(head) < 8192:
            got = up.recv(4096)
            if not got:
                break
            head += got
        line, _, rest = head.partition(b"\r\n\r\n")
        if b" 101 " not in line.split(b"\r\n")[0]:
            said = rest.decode("utf-8", "replace").strip() or line.split(b"\r\n")[0].decode("latin-1")
            return close(conn, f"the node refused the terminal: {said}"[:120])
        up.settimeout(None)
        if rest:
            conn.sendall(rest)
        sel = selectors.DefaultSelector()
        sel.register(up, selectors.EVENT_READ, conn)
        sel.register(conn, selectors.EVENT_READ, up)
        check = time.monotonic() + CHECK_S
        try:
            while True:
                for k, _ in sel.select(timeout=CHECK_S):
                    data = k.fileobj.recv(65536)
                    if not data:
                        return None
                    k.data.sendall(data)
                if time.monotonic() >= check:
                    check = time.monotonic() + CHECK_S
                    why = alive() if alive else ""
                    if why:
                        return close(conn, why)
        finally:
            sel.close()
    except OSError:
        return None
    finally:
        up.close()


# ---- a log, followed ---------------------------------------
# A log read in the dock: no program and no pty, the controller reading the
# log itself once a second and sending what is new, read-only, until the
# thing it is the log of ends or the reader's grant goes. `read` answers
# (text, ended): the whole log as it is now, and why it will not grow again
# ("" while it may). A log that is not the same text grown is drawn again.
FOLLOW_S = 1.0
# A followed log's tab leaving the screen and coming back, a message's first
# byte beside a terminal's 0 (input) and 1 (its size).
PAUSE, RESUME = b"\x02", b"\x03"


def _crlf(text):
    return text.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8", "replace")


def term_follow(conn, read, alive=None):
    sent, frames, paused = "", Frames(), False
    check = time.monotonic() + CHECK_S
    conn.settimeout(FOLLOW_S)
    try:
        while True:
            # Paused while its tab is not on screen: what was sent stays and
            # nothing is read. A machine's log is a job there for every read,
            # and one tab left behind another queued one every ten seconds
            # for days.
            try:
                text, ended = (sent, "") if paused else read()
            except Exception as e:                                  # noqa: BLE001
                return close(conn, f"the log could not be read: {e}"[:120])
            text = str(text or "")
            if not text.startswith(sent):
                conn.sendall(frame(b"\x1b[2J\x1b[H" + _crlf(text)))
            elif len(text) > len(sent):
                conn.sendall(frame(_crlf(text[len(sent):])))
            sent = text
            if ended:
                conn.sendall(frame(_crlf(f"\n[{ended}]\n")))
                return close(conn, ended)
            if alive and time.monotonic() >= check:
                check = time.monotonic() + CHECK_S
                why = alive()
                if why:
                    return close(conn, why)
            # The browser's side: a close, a ping, or nothing for a second.
            try:
                got = conn.recv(4096)
            except (TimeoutError, OSError) as e:
                if isinstance(e, TimeoutError) or "timed out" in str(e):
                    continue
                return None
            if not got:
                return None
            for op, data in frames.feed(got):
                if op == 8:
                    return None
                if op == 9:
                    conn.sendall(frame(data, 10))
                if op in (1, 2) and data[:1] in (PAUSE, RESUME):
                    paused = data[:1] == PAUSE
    except OSError:
        return None
