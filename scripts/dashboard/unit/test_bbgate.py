"""bb-gate's liveness verdict: a controller that accepts the
connection and is slow to answer is busy, not down; only a connection nobody
accepts is a restart or an outage."""
import importlib.machinery
import importlib.util
import os
import socket
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


gate = load("bb_gate", os.path.join(HERE, "..", "bb-gate"))


class FakeConn:
    """An HTTPConnection as the gate uses it: connect, request, getresponse,
    close. `fail` names which step raises, and with what."""
    def __init__(self, fail=None):
        self.fail = fail or {}
        self.sock = None
        self.closed = False
        self.asked = []

    def connect(self):
        if "connect" in self.fail:
            raise self.fail["connect"]
        self.sock = object()

    def request(self, *a, **_k):
        self.asked.append(a)
        if "request" in self.fail:
            raise self.fail["request"]

    def getresponse(self):
        if "response" in self.fail:
            raise self.fail["response"]
        class R:
            status = 401
            def read(self):
                return b'{"error": "not signed in"}'
        return R()

    def close(self):
        self.closed = True


class Answers(unittest.TestCase):
    def ask(self, conn):
        was = gate.api()._conn
        gate.api()._conn = lambda timeout: (conn, "")
        try:
            return gate.controller_answers("p")
        finally:
            gate.api()._conn = was

    def test_a_refusal_is_an_answer(self):
        c = FakeConn()
        self.assertTrue(self.ask(c))
        self.assertTrue(c.closed)

    def test_it_asks_the_small_read_and_not_the_status(self):
        # That it answers is the whole question: the status read is seconds
        # of the controller's work, and was asked every twenty seconds by
        # every session, with a tool call waiting on it.
        c = FakeConn()
        self.ask(c)
        self.assertEqual(c.asked[0][:2], ("GET", "/api/meta"), c.asked)

    def test_the_client_is_loaded_only_to_ask(self):
        import subprocess
        import sys
        code = ("import importlib.util, importlib.machinery, sys; "
                "l = importlib.machinery.SourceFileLoader('g', sys.argv[1]); "
                "m = importlib.util.module_from_spec(importlib.util.spec_from_loader('g', l)); l.exec_module(m); "
                "print('http.client' in sys.modules, 'bbapi' in sys.modules)")
        out = subprocess.run([sys.executable, "-c", code, os.path.join(HERE, "..", "bb-gate")],
                             capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(out, ["False", "False"])

    def test_a_slow_answer_is_a_busy_controller_not_a_down_one(self):
        c = FakeConn(fail={"response": socket.timeout("timed out")})
        self.assertTrue(self.ask(c), "the connection was accepted, so something is listening")
        self.assertTrue(c.closed)

    def test_a_connection_nobody_accepts_is_down(self):
        self.assertFalse(self.ask(FakeConn(fail={"connect": ConnectionRefusedError()})))
        self.assertFalse(self.ask(FakeConn(fail={"connect": socket.timeout("timed out")})),
                         "a connect that times out is a host that is not there")

    def test_a_connection_dropped_mid_answer_is_down(self):
        self.assertFalse(self.ask(FakeConn(fail={"response": ConnectionResetError()})))

    def test_an_already_connected_helper_is_not_reconnected(self):
        # https connects inside _conn, for the certificate pin.
        c = FakeConn()
        c.sock = object()
        c.connect = lambda: (_ for _ in ()).throw(AssertionError("connected twice"))
        self.assertTrue(self.ask(c))


if __name__ == "__main__":
    unittest.main()


class HeldNotes(unittest.TestCase):
    """A session held by the gate may still keep its own notes, its
    memory and its scratchpad being files on its own machine; anything else
    is refused, with the sentence saying to write where it is and stop."""
    def run_gate(self, make_call):
        import io
        import json
        import sys
        import tempfile
        home = tempfile.mkdtemp()
        env, argv = dict(os.environ), sys.argv
        os.environ.update(HOME=home, AERIE_ACCOUNT_UID="u_1")
        os.environ.pop("XDG_CACHE_HOME", None)
        was_in, was_err, was_answers = sys.stdin, sys.stderr, gate.controller_answers
        sys.stdin, sys.stderr = io.StringIO(json.dumps(make_call(home))), io.StringIO()
        gate.controller_answers = lambda project: False
        sys.argv = ["bb-gate", "alpha", "s"]
        try:
            return gate.main(), sys.stderr.getvalue()
        finally:
            sys.stdin, sys.stderr, gate.controller_answers, sys.argv = was_in, was_err, was_answers, argv
            os.environ.clear()
            os.environ.update(env)

    def test_memory_and_the_scratchpad_are_allowed(self):
        code, _ = self.run_gate(lambda home: {"tool_name": "Write", "tool_input": {
            "file_path": home + "/.claude/projects/x/memory/where.md"}})
        self.assertEqual(code, 0, "its memory")
        code, _ = self.run_gate(lambda home: {"tool_name": "Edit", "tool_input": {
            "file_path": f"/tmp/claude-{os.getuid()}/x/scratchpad/n.md"}})
        self.assertEqual(code, 0, "its scratchpad")
        code, _ = self.run_gate(lambda home: {"tool_name": "TodoWrite", "tool_input": {}})
        self.assertEqual(code, 0, "its to-do list")
        # ...and Codex's and Copilot's own, which reach the gate as Edit
        # through bb-agent-hook.
        code, _ = self.run_gate(lambda home: {"tool_name": "Edit", "tool_input": {
            "file_path": home + "/.codex/notes.md"}})
        self.assertEqual(code, 0, "Codex's own folder")
        code, _ = self.run_gate(lambda home: {"tool_name": "update_plan", "tool_input": {}})
        self.assertEqual(code, 0, "Codex's plan")

    def test_a_memory_through_the_projects_link_is_a_note(self):
        # ~/.claude/projects is a link to the store's copy, so the
        # memory's resolved path is outside the home; it is still a note.
        import tempfile
        store = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, store, ignore_errors=True)

        def call(home):
            os.makedirs(home + "/.claude", exist_ok=True)
            if not os.path.lexists(home + "/.claude/projects"):
                os.symlink(store, home + "/.claude/projects")
            return {"tool_name": "Read", "tool_input": {"file_path": home + "/.claude/projects/x/memory/where.md"}}
        code, _ = self.run_gate(call)
        self.assertEqual(code, 0, "read through the link")

        def write(home):
            c = call(home)
            c["tool_name"] = "Write"
            return c
        code, _ = self.run_gate(write)
        self.assertEqual(code, 0, "written through the link")

    def test_a_hold_is_marked_and_cleared(self):
        # The mark its node's agent reports, for the bell's Resume.
        import json
        import tempfile
        home = tempfile.mkdtemp()
        hf = os.path.join(home, "gate-dir", "held")
        os.makedirs(os.path.dirname(hf))
        sf = os.path.join(home, "gate-dir", "gate")
        from unittest import mock
        self.enterContext(mock.patch.object(gate, "AGENT", ""))
        self.enterContext(mock.patch.object(gate, "SLOT", "1"))
        gate.held_mark(sf, "claude-alpha", True, 1000)
        gate.held_mark(sf, "claude-alpha", True, 2000)
        with open(hf) as f:
            self.assertEqual(json.load(f), {"session": "claude-alpha", "since": 1000, "agent": "", "slot": 1}, "kept from the first refusal")
        gate.held_mark(sf, "claude-alpha", False, 3000)
        self.assertFalse(os.path.exists(hf), "gone with the first call let through")

    def test_the_rest_is_held_with_what_to_do(self):
        code, said = self.run_gate(lambda home: {"tool_name": "Bash", "tool_input": {"command": "aerie status"}})
        self.assertEqual(code, 2)
        self.assertIn("write where you are and what is next", said)
        code, _ = self.run_gate(lambda home: {"tool_name": "Write", "tool_input": {"file_path": "/workspace/alpha/main.py"}})
        self.assertEqual(code, 2, "the space's own files are not notes")
        code, _ = self.run_gate(lambda home: {"tool_name": "Write", "tool_input": {
            "file_path": home + "/.claude/../elsewhere.txt"}})
        self.assertEqual(code, 2, "a path that only starts out in ~/.claude is resolved first")


class NodeHold(unittest.TestCase):
    """A node moving its storage holds every session on it, at
    once and without the network, from the file its agent keeps beside the
    bundle; notes still go, and a hold its agent stopped saying holds nobody."""

    def setUp(self):
        import json
        import tempfile
        import time
        self.hold = os.path.join(tempfile.mkdtemp(), "hold.json")
        was = gate.HOLD
        self.addCleanup(setattr, gate, "HOLD", was)
        gate.HOLD = self.hold
        now = int(time.time())
        with open(self.hold, "w") as f:
            json.dump({"what": "storage", "node": "shed", "said": "moving its toolchains store to /mnt/t: 40% copied",
                       "since": now - 180, "updated": now}, f)

    def run_gate(self, make_call):
        """HeldNotes' harness with the controller answering: what holds the
        call is the node, not an outage."""
        import io
        import json
        import sys
        import tempfile
        home = tempfile.mkdtemp()
        env, argv = dict(os.environ), sys.argv
        os.environ.update(HOME=home, AERIE_ACCOUNT_UID="u_1")
        os.environ.pop("XDG_CACHE_HOME", None)
        was_in, was_err, was_answers = sys.stdin, sys.stderr, gate.controller_answers
        sys.stdin, sys.stderr = io.StringIO(json.dumps(make_call(home))), io.StringIO()
        gate.controller_answers = lambda project: True
        sys.argv = ["bb-gate", "alpha", "s"]
        try:
            return gate.main(), sys.stderr.getvalue()
        finally:
            sys.stdin, sys.stderr, gate.controller_answers, sys.argv = was_in, was_err, was_answers, argv
            os.environ.clear()
            os.environ.update(env)

    def test_a_tool_call_is_held_saying_what_and_how_far(self):
        code, said = self.run_gate(lambda home: {"tool_name": "Bash", "tool_input": {"command": "make"}})
        self.assertEqual(code, 2)
        self.assertIn("shed is moving its toolchains store to /mnt/t: 40% copied", said)
        self.assertIn("started 3 min ago", said)
        self.assertIn("session is kept", said)

    def test_notes_still_go(self):
        code, _ = self.run_gate(lambda home: {"tool_name": "Write", "tool_input": {
            "file_path": home + "/.claude/projects/x/memory/where.md"}})
        self.assertEqual(code, 0)

    def test_a_stale_hold_holds_nobody(self):
        import json
        with open(self.hold, "w") as f:
            json.dump({"node": "shed", "said": "moving", "since": 1, "updated": 1}, f)
        code, _ = self.run_gate(lambda home: {"tool_name": "Bash", "tool_input": {"command": "make"}})
        self.assertEqual(code, 0)

    def test_no_hold_holds_nobody(self):
        os.remove(self.hold)
        code, _ = self.run_gate(lambda home: {"tool_name": "Bash", "tool_input": {"command": "make"}})
        self.assertEqual(code, 0)
