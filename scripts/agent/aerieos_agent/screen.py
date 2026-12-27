"""The node's one port for the controller's sockets: AerieOS's own
terminals (term.py) at /term, the file explorer's requests
(files.py) at /files, and a VM's screen for the dock,
relaying one connection to one of this machine's VMs' VNC, which libvirt
listens for on the loopback alone.

The controller is the only caller: the port is opened to it alone (the
sessions' firewall check), and each request carries the
controller's signature over the VM and the minute, keyed with the hash of
this node's own token, which both ends hold and nothing else does. The
browser's noVNC speaks RFB over it; nothing here reads what passes.
"""
import base64
import contextlib
import hashlib
import hmac
import os
import select
import socket
import stat
import struct
import threading
import time
import urllib.parse

from . import files, relaytls, term, vmhw
from .base import RELAY, RELAY_KEYS, SCREEN_PORT, _run, log, log_once, open_dir, rm_at
from .names import VAR
from .vms import DOMAIN_RE, VIRSH

SKEW_S = 120
PREV_KEY_S = 300
PLAIN_REFUSED = "this node's relay takes TLS alone"
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def screen_key(token):
    """The signing key: an HMAC of this node's token, which the
    controller works out from the token as the node presents it and keeps in
    memory alone. The token's sha256, which the controller's database holds,
    signed it before, so a copy of that file could open this node's
    terminals; that is not taken here."""
    return hmac.new(str(token or "").encode(), b"aerieos node relay v1", hashlib.sha256).hexdigest() if token else ""


def sign(key, domain, when):
    return hmac.new(key.encode(), f"{domain}.{int(when)}".encode(), hashlib.sha256).hexdigest()


def signed(key, domain, when, sig, now=None):
    """Whether the signature is the controller's, for this VM, this minute.
    `key` may be several, the current and the one before a rotation."""
    try:
        when = int(when)
    except (TypeError, ValueError):
        return False
    now = time.time() if now is None else now
    keys = key if isinstance(key, list) else [key]
    return abs(now - when) <= SKEW_S and any(hmac.compare_digest(sign(k, domain, when), str(sig or "")) for k in keys)


def vnc_dial(domain):
    """A connection to the running VM's VNC: its unix socket, which libvirt
    made in the domain's own folder, or the loopback port of a VM started
    before its screen was moved there. None for a VM that is not running or
    has no screen; an OSError where it has one that does not answer."""
    at = vmhw.screen_at(_run(VIRSH + ["dumpxml", domain], timeout=10))
    if not at:
        return None
    if at[0] == "unix":
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(5)
        try:
            s.connect(at[1])
        except OSError:
            s.close()
            raise
        return s
    return socket.create_connection(("127.0.0.1", at[1]), timeout=5)


def _frame(payload, opcode=2):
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


class _Frames:
    """The client's messages as they arrive: (opcode, payload) once whole. A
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


def _refuse(conn, code, why):
    body = why.encode()
    conn.sendall(f"HTTP/1.1 {code} Refused\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body)


def _accept(conn, hdr):
    """The websocket handshake's answer."""
    # SHA-1 because RFC 6455 says so: the accept key is a handshake, not a secret.
    accept = base64.b64encode(hashlib.sha1((hdr.get("sec-websocket-key", "") + WS_GUID).encode()).digest()).decode()  # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1
    proto = "binary" if "binary" in hdr.get("sec-websocket-protocol", "") else ""
    conn.settimeout(None)
    conn.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                  f"Sec-WebSocket-Accept: {accept}\r\n"
                  + (f"Sec-WebSocket-Protocol: {proto}\r\n" if proto else "") + "\r\n").encode())


def serve_term(conn, key, hdr, q, kinds):
    """A terminal: checked as the controller signed it, then its
    kind's program in a pty, joined to the socket (term.relay)."""
    blob, nonce, sig = (q.get("a") or [""])[0], (q.get("n") or [""])[0], (q.get("s") or [""])[0]
    if not term.signed(key, relaytls.subject(blob, nonce), (q.get("t") or [""])[0], sig):
        return _refuse(conn, 403, "not signed by this node's controller")
    # A value of the controller's own on every request: without one a
    # signed request could be sent again for its two minutes, and every
    # controller this agent takes work from sends one.
    if not nonce:
        return _refuse(conn, 403, "this request carries no value of its own, so it could be a replay")
    if not relaytls.once(sig):
        return _refuse(conn, 403, "this request was used already")
    spec = term.unpack(blob)
    if spec is None:
        return _refuse(conn, 400, "not a terminal")
    ks = kinds() or {}
    how = ks.get(spec["kind"])
    if not how:
        return _refuse(conn, 409, "this node's terminals are not up")
    # The account's sealed sign-ins, opened for its session before the
    # program starts. One that cannot be opened leaves the terminal
    # to start as it is: its agent then says it is not signed in here.
    if spec.get("tk") and spec["kind"] in ("rw", "ro") and callable(ks.get("_open")):
        try:
            ks["_open"](spec["tk"])
        except Exception as e:                                       # noqa: BLE001
            log(f"term: could not open the account's sealed sign-ins: {type(e).__name__}: {e}")
    _accept(conn, hdr)
    term.relay(conn, _Frames(), _frame, spec, how)


def serve_one(conn, key, kinds=None):
    """One browser's screen: the request read, checked and answered, then
    the bytes relayed both ways until either end closes."""
    conn.settimeout(10)
    head = b""
    while b"\r\n\r\n" not in head and len(head) < 8192:
        got = conn.recv(4096)
        if not got:
            return
        head += got
    # A head with no end to it (8 KiB and still no blank line) is nobody's
    # request: answered so, where reading on for its body raised in this
    # connection's thread and left a traceback in the node's log.
    top, sep, rest = head.partition(b"\r\n\r\n")
    if not sep:
        return _refuse(conn, 400, "a request's head ends in a blank line")
    lines = top.decode("latin-1").split("\r\n")
    path = lines[0].split(" ")[1] if len(lines[0].split(" ")) > 1 else ""
    hdr = {k.strip().lower(): v.strip() for k, _, v in (ln.partition(":") for ln in lines[1:])}
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query)
    if files.route_skill(path):
        # A pack's skill read for the Library: its own request, its own word.
        return files.serve_skill(conn, key, q)
    if files.route(path):
        # The file explorer's one request, the body's start with it.
        return files.serve(conn, key, hdr, q, rest)
    if urllib.parse.urlsplit(path).path == "/term":
        return serve_term(conn, key, hdr, q, kinds or (lambda: {}))
    domain = (q.get("vm") or [""])[0]
    if not DOMAIN_RE.fullmatch(domain):
        return _refuse(conn, 404, "no such VM")
    nonce, sig = (q.get("n") or [""])[0], (q.get("s") or [""])[0]
    if not signed(key, relaytls.subject(domain, nonce), (q.get("t") or [""])[0], sig):
        return _refuse(conn, 403, "not signed by this node's controller")
    # A value of the controller's own on every request: without one a
    # signed request could be sent again for its two minutes, and every
    # controller this agent takes work from sends one.
    if not nonce:
        return _refuse(conn, 403, "this request carries no value of its own, so it could be a replay")
    if not relaytls.once(sig):
        return _refuse(conn, 403, "this request was used already")
    try:
        vnc = vnc_dial(domain)
    except OSError:
        return _refuse(conn, 409, "the VM's screen did not answer")
    if vnc is None:
        return _refuse(conn, 409, "the VM is not running, or has no screen")
    vnc.settimeout(None)
    _accept(conn, hdr)
    frames = _Frames()
    try:
        while True:
            ready, _, _ = select.select([conn, vnc], [], [], 60)
            if conn in ready:
                got = conn.recv(65536)
                if not got:
                    return
                for op, data in frames.feed(got):
                    if op == 8:
                        return
                    if op == 9:
                        conn.sendall(_frame(data, 10))
                    elif op in (0, 1, 2):
                        vnc.sendall(data)
            if vnc in ready:
                got = vnc.recv(65536)
                if not got:
                    return
                conn.sendall(_frame(got))
    finally:
        vnc.close()


class ScreenRelay:
    """The listener, on the session address; a connection each in its own
    thread: a terminal, or a VM's screen. Up whether or not the agent
    is root: a terminal as the agent's own account needs nothing more."""
    def __init__(self, agent):
        self.agent = agent
        self.srv = None
        self.tls = None
        self.securing = threading.Lock()

    def secure(self):
        """The relay's own certificate, made once beside the agent's data,
        and its sha256 said in the hello so the controller pins it.
        A node with neither the cryptography library nor openssl has none:
        the controller opens nothing on its relay, and the node's page says
        why. Asked again at each hello until there is one, so a library put
        on the machine later is taken up without a restart."""
        with self.securing:
            if self.tls is not None:
                return
            try:
                crt, key, fp = relaytls.cert(self.keys_folder())
            except OSError as e:
                RELAY["tls"] = ""
                log_once("relay-tls", f"screen: the folder the relay's key is kept in could not be used ({e}), so the controller opens nothing here")
                return
            if not fp:
                RELAY["tls"] = ""
                log_once("relay-tls", "screen: no certificate could be made (neither python's cryptography library nor "
                                      "openssl is on this machine), so the controller opens no terminal, file or VM screen here")
                return
            try:
                self.tls = relaytls.server_context(crt, key)
            except (OSError, ValueError) as e:
                RELAY["tls"] = ""
                log_once("relay-tls", f"screen: the relay's certificate could not be loaded ({e}), so the controller opens nothing here")
                return
            RELAY["tls"] = fp

    def keys_folder(self):
        """Where the relay's certificate and key are kept: a folder of
        root's own under the agent's, closed to everybody else, where the
        agent is root. The data store is the job account's, and on a share
        that maps every account to one the session account's too, so a pair
        kept there was theirs to read or replace: one found there is removed,
        never carried over, and the controller takes the new certificate's
        fingerprint from the next hello. An agent that is not root keeps the
        pair in its own data store, which is its account's as it is."""
        data = ((self.agent.state.get("stores") or {}).get("data")) or VAR + "/data"
        if not hasattr(os, "geteuid") or os.geteuid() != 0:
            return os.path.join(data, "relay")
        mine = RELAY_KEYS
        os.makedirs(mine, mode=0o700, exist_ok=True)
        st = os.lstat(mine)
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != 0:
            raise OSError(f"{mine} is not a folder of root's own")
        os.chmod(mine, 0o700)
        with contextlib.suppress(OSError):
            store = open_dir(data)
            try:
                rm_at(store, "relay")
            finally:
                os.close(store)
        return mine

    def again(self):
        """The certificate asked for again where the listener is up with none."""
        if self.tls is None and self.srv is not None:
            self.secure()

    def start(self):
        threading.Thread(target=self.run, name="screen", daemon=True).start()

    def rebind(self):
        """The node's address moved: the listener closed, so the loop binds
        the new one."""
        srv, self.srv = self.srv, None
        if srv:
            # shutdown wakes the accept blocked on it; close alone does not.
            for f in (lambda: srv.shutdown(socket.SHUT_RDWR), srv.close):
                try:
                    f()
                except OSError:
                    pass

    def run(self):
        while True:
            srv = None
            try:
                srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                bound = self.agent.session_bind()
                srv.bind((bound, SCREEN_PORT))
                srv.listen(8)
                self.srv = srv
                if self.tls is None:
                    self.secure()
                log(f"screen: terminals and VMs' screens on {bound}:{SCREEN_PORT}, to the controller alone"
                    + (", over TLS" if self.tls else ""))
                while True:
                    conn, _ = srv.accept()
                    key = self._keys()
                    threading.Thread(target=self._one, args=(conn, key, self._kinds, self.tls), daemon=True,
                                     name="screen-one").start()
            except OSError as e:
                if self.srv is None and srv is not None and srv.fileno() == -1:
                    continue                    # closed by rebind: bind the new address now
                log_once("screen-bind", f"screen: cannot listen on {SCREEN_PORT}: {e}")
                time.sleep(60)

    def _keys(self):
        """The keys a request may be signed with: this node's token's, and
        for a few minutes after a rotation the one before's,
        which the controller signs with until it has seen the new one used."""
        keys = [screen_key(self.agent.state.get("token"))]
        prev, at = getattr(self.agent, "prev_token", None) or ("", 0)
        if prev and time.monotonic() - at < PREV_KEY_S:
            keys.append(screen_key(prev))
        return keys

    def _kinds(self):
        """The terminals' programs as the session half last recorded them,
        and what opens an account's sealed sign-ins for one."""
        ks = dict(getattr(self.agent, "term_kinds", None) or {})
        if callable(getattr(self.agent, "token_open", None)):
            ks["_open"] = self.agent.token_open
        return ks

    @staticmethod
    def _one(conn, key, kinds, tls=None):
        # Over TLS alone once this node has a certificate, which it says in
        # its hello so the controller opens TLS to it and to nothing else:
        # a plain request, told by its first byte, is answered with why and
        # served nothing.
        plain = conn
        try:
            if tls is not None:
                if not relaytls.looks_tls(conn):
                    _refuse(conn, 426, PLAIN_REFUSED)
                    return
                plain = relaytls.accept(conn, tls)
            serve_one(plain, key, kinds)
        except OSError:
            pass
        finally:
            for s in {plain, conn}:
                try:
                    s.close()
                except OSError:
                    pass
