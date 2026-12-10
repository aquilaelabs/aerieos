"""The provisioner run again on an enrolled node, and the agent's verbs it asks.

A second run fetches the controller's agent with the node's own token: it
does so under what the node holds its controller to, as its record says
it, so a node that moved to https under a key's pin is fetched for and its
token goes to nobody else. What the script writes into the record on such a
run (the session account, the tunnel) is written by the agent's own verb,
under its lock and in one step, and by the script the same way where the
agent cannot be asked. What the node trusts is asked of the agent,
the keys added at its console among it. The agent's check-update refuses on
a record it cannot read as one, and enroll refuses a pin beside plain http.
A Mac's enrollment keeps the token off curl's command line."""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)
import agentpkg  # noqa: E402

LINUX = os.path.join(ROOT, "nodes", "provision-linux.sh")
MAC = os.path.join(ROOT, "nodes", "provision-macos.sh")
ENTRY = os.path.join(ROOT, "scripts", "agent", "main.py")
KEY = "sha256//" + "A" * 43 + "="
RECORD = {"node_id": "n_1", "token": "bbn_the-nodes-own", "controller": "https://controller.example:7680", "stores": {}}


def text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def function(script, name):
    """A function of the provisioner's, as it defines it."""
    m = re.search(rf"^{name}\(\) \{{\n.*?^\}}\n", script, re.M | re.S)
    assert m, name
    return m.group(0)


class Bash(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.record = os.path.join(self.d, "node.json")
        self.src = text(LINUX)

    def write(self, state):
        with open(self.record, "w") as f:
            json.dump(state, f)
        os.chmod(self.record, 0o600)

    def read(self):
        """The record without the format the agent writes into the file,
        which is the file's own and never the record's."""
        with open(self.record) as f:
            got = json.load(f)
        self.assertIn(got.pop("format", 1), (1,))
        return got

    def bash(self, script, **env):
        r = subprocess.run(["bash", "-c", "set -euo pipefail\n" + script], capture_output=True, text=True, timeout=120, check=False,
                           env=dict(os.environ, **env), cwd=self.d)
        return r.returncode, r.stdout, r.stderr

    def an_agent(self):
        """This tree's agent as the file a node runs, on this test's record."""
        path = os.path.join(self.d, "aerieos-agent")
        with open(path, "w") as f:
            f.write(f'#!/bin/sh\nAERIE_NODE_JSON="{self.record}" exec "{sys.executable}" "{ENTRY}" "$@"\n')
        os.chmod(path, 0o755)
        return path


class TheFetch(Bash):
    def fetch(self, state):
        """The rerun's fetch as the script runs it, curl standing in: what curl was handed."""
        self.write(state)
        i = self.src.index('    ctl=""; tok=""; pin=""; held=""')
        j = self.src.index('        warn "/etc/aerieos/node.json carries no controller or token', i)
        piece = self.src[i:self.src.index("\n    fi\n", j) + len("\n    fi\n")]
        script = (f'NODE_RECORD="{self.record}"; AGENT="{self.d}/agent"\n'
                  'warn() { printf "!! %s\\n" "$*"; }\n'
                  'agent_sent() { :; }\nagent_swap() { echo swapped; }\n'
                  + function(self.src, "pinned_at")
                  + 'curl() { printf "%s\\n" "$@" > "$OUT"; for a in "$@"; do case "$a" in @*) cat "${a#@}" >> "$OUT.header" ;; esac; done; }\n'
                  + piece)
        out = os.path.join(self.d, "curl-words")
        for f in (out, out + ".header"):
            if os.path.exists(f):
                os.unlink(f)
        rc, said, err = self.bash(script, OUT=out)
        self.assertEqual(rc, 0, said + err)
        words = text(out).splitlines() if os.path.exists(out) else None
        header = text(out + ".header") if os.path.exists(out + ".header") else ""
        return words, header, said

    def test_a_node_under_a_key_s_pin_is_fetched_for_under_it(self):
        words, header, said = self.fetch(dict(RECORD, pin=KEY))
        self.assertIn("swapped", said)
        at = words.index("--pinnedpubkey")
        self.assertEqual(words[at - 1:at + 2], ["-k", "--pinnedpubkey", KEY])
        self.assertIn("https://controller.example:7680/api/v1/agent/download", words)
        self.assertEqual(header, "Authorization: Bearer bbn_the-nodes-own\n")
        self.assertNotIn("bbn_the-nodes-own", " ".join(words), "the token is on a descriptor, never among curl's words")

    def test_under_a_key_s_pin_the_controller_is_dialed_by_its_address(self):
        # Asked by its name, a controller with a public certificate for that
        # name answers with it, whose key is not the one pinned.
        if not subprocess.run(["getent", "ahosts", "localhost"], capture_output=True, check=False).stdout.startswith(b"127.0.0.1"):
            self.skipTest("localhost is not 127.0.0.1 first here")
        words, _header, said = self.fetch(dict(RECORD, pin=KEY, controller="https://localhost:7680"))
        self.assertIn("swapped", said)
        self.assertIn("https://127.0.0.1:7680/api/v1/agent/download", words)
        at = words.index("-H")
        self.assertEqual(words[at + 1], "Host: localhost:7680", "the name goes as the Host header, never as the server name")
        # With no key's pin it is fetched by its name, as it was.
        words, _header, _said = self.fetch(dict(RECORD, pin="ca", controller="https://localhost:7680"))
        self.assertIn("https://localhost:7680/api/v1/agent/download", words)
        self.assertNotIn("Host: localhost:7680", words)

    def test_a_public_hostname_and_plain_http_are_fetched_as_they_were(self):
        for state in (dict(RECORD, pin="ca"), dict(RECORD, controller="http://10.0.0.5:7680"), dict(RECORD, pin="")):
            words, _header, _said = self.fetch(state)
            self.assertNotIn("--pinnedpubkey", words, state)
            self.assertNotIn("-k", words, state)

    def test_a_pin_that_is_not_a_key_s_is_never_handed_to_curl(self):
        for pin in ("sha256//short=", "sha256//" + "A" * 43 + "=; id", "-o /etc/passwd"):
            words, _header, _said = self.fetch(dict(RECORD, pin=pin))
            self.assertNotIn(pin, words or [])
            self.assertNotIn("--pinnedpubkey", words or [])

    def test_a_node_that_pinned_a_certificate_sends_its_token_to_nobody(self):
        words, _header, said = self.fetch(dict(RECORD, pin="sha256:" + "ab" * 32))
        self.assertIsNone(words, "curl was not run")
        self.assertIn("holds its controller to a certificate", said)


class TheRecord(Bash):
    def set(self, agent, what, value):
        script = (f'NODE_RECORD="{self.record}"; AGENT="{agent}"\n' + function(self.src, "node_record_set")
                  + f'node_record_set {what} "{value}"\n')
        return self.bash(script)

    def test_the_agent_s_own_verb_writes_it_and_a_running_agent_keeps_it(self):
        self.write(RECORD)
        agent = self.an_agent()
        rc, said, err = self.set(agent, "session-user", "builder")
        self.assertEqual((rc, said.strip()), (0, "changed"), err)
        self.assertEqual(self.read(), dict(RECORD, session_user="builder"))
        self.assertEqual(stat.S_IMODE(os.stat(self.record).st_mode), 0o600)
        self.assertEqual(self.set(agent, "session-user", "builder")[1].strip(), "", "nothing changed, nothing said")
        rc, said, _ = self.set(agent, "tunnel", "10.44.0.7")
        self.assertEqual(self.read()["tunnel"], {"kind": "wireguard", "iface": "bb", "addr": "10.44.0.7"})
        # The running agent's own save, from the copy it read before the
        # provisioner wrote: the record's two keys are the file's.
        a = agentpkg.load("aerieos_agent_rerun")
        a.NODE_JSON = self.record
        a.module("stores").save_state(dict(RECORD, token="bbn_next", session_user="nobody-yet"))
        got = self.read()
        self.assertEqual((got["token"], got["session_user"], got["tunnel"]["addr"]), ("bbn_next", "builder", "10.44.0.7"))
        # No account any more: taken out.
        self.set(agent, "session-user", "")
        self.assertNotIn("session_user", self.read())

    def test_what_is_not_a_name_or_an_address_is_refused_by_the_verb(self):
        self.write(RECORD)
        agent = self.an_agent()
        for what, value in (("session-user", "a b"), ("session-user", "$(id)"), ("tunnel", "not-an-address"), ("token", "x")):
            r = subprocess.run([agent, "record", what, value], capture_output=True, text=True, timeout=60, check=False)
            self.assertNotEqual(r.returncode, 0, (what, value))
        self.assertEqual(self.read(), RECORD)

    def test_own_address_takes_the_controller_to_an_address_this_machine_holds(self):
        agent = self.an_agent()
        ask = lambda ip: subprocess.run([agent, "record", "own-address", ip], capture_output=True, text=True, timeout=60, check=False)  # noqa: E731
        for was, now in (("http://10.9.9.9:7680", "http://127.0.0.1:7680"), ("https://10.9.9.9:7443/", "https://127.0.0.1:7443"),
                         ("http://10.9.9.9", "http://127.0.0.1")):
            self.write(dict(RECORD, controller=was, pin="key:" + "a" * 64))
            r = ask("127.0.0.1")
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "changed"), r.stderr)
            self.assertEqual(self.read(), dict(RECORD, controller=now, pin="key:" + "a" * 64), "its scheme, its port and the rest as they were")
            self.assertEqual(stat.S_IMODE(os.stat(self.record).st_mode), 0o600)
            self.assertEqual(ask("127.0.0.1").stdout.strip(), "", "the address it has: nothing changed, nothing said")
        # An address that is another machine's is never written: a node
        # goes to another machine's controller by follow, with its proof.
        held = self.read()
        for bad in ("203.0.113.9", "bb.example.com", "127.0.0.1; reboot", ""):
            r = ask(bad)
            self.assertNotEqual(r.returncode, 0, bad)
            self.assertEqual(self.read(), held, bad)
        self.assertIn("not an address this machine holds", ask("203.0.113.9").stderr)
        # ...and a controller named by a hostname is not this machine's to move.
        self.write(dict(RECORD, controller="https://bb.example.com"))
        r = ask("127.0.0.1")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("by no address of a machine", r.stderr)
        self.assertEqual(self.read()["controller"], "https://bb.example.com")

    def test_where_the_agent_cannot_be_asked_the_script_writes_the_same_way(self):
        self.write(RECORD)
        old = os.path.join(self.d, "old-agent")
        with open(old, "w") as f:
            f.write('#!/bin/sh\necho "unknown command $1" >&2\nexit 64\n')
        os.chmod(old, 0o755)
        for agent in (old, os.path.join(self.d, "no-agent")):
            self.write(RECORD)
            rc, said, err = self.set(agent, "session-user", "builder")
            self.assertEqual((rc, said.strip()), (0, "changed"), err)
            self.assertEqual(self.read(), dict(RECORD, session_user="builder"))
            self.assertEqual(stat.S_IMODE(os.stat(self.record).st_mode), 0o600)
            self.assertEqual([n for n in os.listdir(self.d) if n.startswith(".node.json.") and n != ".node.json.lock"], [],
                             "written beside itself and renamed: nothing is left")
            self.assertEqual(self.set(agent, "session-user", "builder")[1].strip(), "")
        self.assertNotIn('json.dump(d, open(p, "w")', self.src, "the record is never truncated in place")


class WhatItTrusts(Bash):
    def pinned(self, agent):
        script = f'NODE_RECORD="{self.record}"; AGENT="{agent}"\n' + function(self.src, "agent_pinned") + "agent_pinned\n"
        rc, said, err = self.bash(script)
        self.assertEqual(rc, 0, err)
        return said.strip()

    def test_a_key_added_at_the_console_is_a_key_the_node_pinned(self):
        a, b, c = "a1" * 32, "b2" * 32, "c3" * 32
        for state, want in ((dict(RECORD, release_also=[c]), c),
                            (dict(RECORD, release_key=a, release_spare=b, release_also=[c]), f"{a},{b},{c}"),
                            (dict(RECORD, release_key=a), a),
                            (dict(RECORD), "none"),
                            (dict(RECORD, release_unpinned=True), "none")):
            self.write(state)
            # Asked of the agent, and read from the record where none is left.
            self.assertEqual(self.pinned(self.an_agent()), want, state)
            self.assertEqual(self.pinned(os.path.join(self.d, "no-agent")), want, state)

    def test_a_record_that_cannot_be_read_says_nothing_and_not_none(self):
        with open(self.record, "w") as f:
            f.write("not json")
        self.assertEqual(self.pinned(os.path.join(self.d, "no-agent")), "")


class TheAgent(unittest.TestCase):
    def test_a_pin_beside_plain_http_enrolls_nothing(self):
        a = agentpkg.load("aerieos_agent_rerun_enroll")
        cli = a.module("cli")
        sent = []

        class Ctl:
            CA = "ca"

            def __init__(self, url, token, pin=""):
                self.url, self.scheme, self.host = url, url.split(":", 1)[0], "h"

            def call(self, *args, **kw):
                sent.append(args)
                return 200, {}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(cli, "Controller", Ctl), \
                mock.patch.object(cli, "make_store", lambda p: {}), mock.patch.object(cli, "store_path_ok", lambda p, **kw: ""), \
                mock.patch.object(cli, "NODE_JSON", os.path.join(d, "node.json")):
            for pin in (KEY, "sha256:" + "ab" * 32):
                with self.assertRaises(SystemExit) as no:
                    cli.cmd_enroll(["--controller", "http://10.0.0.5:7680", "--token", "bbe_once", "--pin", pin])
                self.assertIn("--pin is what an https controller is held to", str(no.exception))
        self.assertEqual(sent, [], "the token went nowhere")


class TheWords(unittest.TestCase):
    def test_a_mac_s_token_is_not_among_curl_s_words(self):
        mac = text(MAC)
        self.assertNotIn('-H "Authorization: Bearer ${TOKEN}"', mac)
        self.assertIn("-H @<(printf 'Authorization: Bearer %s\\n' \"${TOKEN}\")", mac)
        self.assertNotIn('-H "Authorization: Bearer', text(LINUX))

    def test_the_header_says_how_the_script_reaches_a_machine(self):
        head = text(LINUX).split("set -euo pipefail", 1)[0]
        self.assertNotIn("raw.githubusercontent.com", head)
        self.assertNotIn("/main/", head)
        self.assertIn("Enroll node", head)

    def test_the_agent_says_what_its_capability_check_is(self):
        said = text(os.path.join(agentpkg.PKG, "__init__.py"))
        self.assertNotIn("refused HERE", said)
        self.assertIn("a field the controller writes", said)


class EnrolledAlready(unittest.TestCase):
    """An Enroll script run again on the machine it enrolled goes on as the
    node that machine is, where its token is spent; and an enrollment that
    does not go through leaves a node that was running, running. The
    functions are run as the bash they are, with the machine's tools
    standing in; where they sit in the run is read from the script."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.d, True))
        with open(LINUX, encoding="utf-8") as f:
            self.src = f.read()

    def fn(self, name):
        a = self.src.index(f"\n{name}() {{") + 1
        return self.src[a:self.src.index("\n}\n", a) + 3]

    def sh(self, body):
        r = subprocess.run(["bash", "-c", "set -euo pipefail\n" + body], capture_output=True, text=True, timeout=30, check=False)
        return r.returncode, r.stdout.strip(), r.stderr

    def test_a_machine_is_a_controllers_node_by_its_own_record(self):
        rec = os.path.join(self.d, "node.json")
        pre = f"NODE_RECORD={rec!r}\n" + self.fn("enrolled_with")
        ask = 'enrolled_with "$1" && echo yes || echo no'
        self.assertEqual(self.sh(pre + ask.replace("$1", "http://10.0.0.5:7680"))[1], "no", "no record: not a node")
        with open(rec, "w") as f:
            f.write('{"controller": "http://10.0.0.5:7680", "token": "bbn_x"}')
        for url, want in (("http://10.0.0.5:7680", "yes"), ("http://10.0.0.5:7680/", "yes"),
                          ("http://10.0.0.6:7680", "no"), ("https://10.0.0.5:7680", "no"), ("", "no")):
            self.assertEqual(self.sh(pre + ask.replace("$1", url))[1], want, url)
        with open(rec, "w") as f:
            f.write("{not a record")
        self.assertEqual(self.sh(pre + ask.replace("$1", "http://10.0.0.5:7680"))[1], "no")

    def test_a_token_is_refused_only_on_the_controllers_own_no(self):
        for code, want in (("401", "refused"), ("403", "refused"), ("200", "taken"), ("000", "taken"), ("502", "taken"), ("", "taken")):
            pre = ("CONTROLLER=http://c; TOKEN=bbe_x; PIN_URL=http://c\npinned_at() { :; }\n"
                   f"curl() {{ cat \"${{@: -3:1}}\" > {self.d}/headers 2>/dev/null || true; printf '%s' '{code}'; }}\n" + self.fn("token_refused"))
            self.assertEqual(self.sh(pre + "token_refused && echo refused || echo taken")[1], want, code)

    def test_the_agents_that_ran_are_the_ones_started_again(self):
        log = os.path.join(self.d, "log")
        pre = ("PRODUCT_SLUG=aerieos; PRODUCT_EARLIER_SLUGS='before older'\n"
               f"svc_active() {{ [ \"$1\" = \"$UP\" ]; }}\nsvc_stop() {{ echo \"stop $1\" >> {log}; }}\n"
               f"svc_restart() {{ echo \"start $1\" >> {log}; }}\n"
               "AGENTS_STOPPED=()\n" + self.fn("agents_stop") + self.fn("agents_back")
               + f": > {log}; agents_stop; agents_back; cat {log}\n")
        self.assertEqual(self.sh("UP=aerieos-agent\n" + pre)[1].split("\n"),
                         ["stop aerieos-agent", "stop before-agent", "stop older-agent", "start aerieos-agent"])
        self.assertEqual(self.sh("UP=before-agent\n" + pre)[1].split("\n")[-1], "start before-agent")
        self.assertEqual(self.sh("UP=none\n" + pre)[1].split("\n"),
                         ["stop aerieos-agent", "stop before-agent", "stop older-agent"], "a first enrollment starts nothing")

    def test_a_spent_token_on_its_own_node_goes_on_to_the_rest_of_the_run(self):
        src = self.src
        gate = src.index('if [ -n "$enroll_now" ] && enrolled_with "$CONTROLLER" && token_refused; then')
        branch = src.index('\nif [ -n "$enroll_now" ]; then\n')
        again = src.index("\nelif [ -f /etc/aerieos/node.json ]; then\n", branch)
        self.assertLess(gate, branch)
        self.assertIn('enroll_now=""', src[gate:branch])
        self.assertNotIn("exit 1", src[gate:branch], "nothing ends the run there")
        self.assertNotIn('\nif [ -n "$CONTROLLER" ]; then\n    say "agent: enrolling', src)
        # The enrollment itself is inside the branch a spent token skips, and
        # what the first run never reached comes after both branches.
        self.assertLess(branch, src.index('"$AGENT" enroll --controller'))
        self.assertLess(src.index('"$AGENT" enroll --controller'), again)
        done = src.index("\nfi\n", again)
        for later in ('door_close="$DOOR_CLOSE22"', 'say "port 22: closed to the internet', "# --- the features asked for",
                      "# --- the session port, to the controller only"):
            self.assertGreater(src.index(later), done, later)
        # Port 22 is closed behind the door only on a run that names a controller, as before.
        self.assertIn('door_close="$DOOR_CLOSE22"\n[ -n "$CONTROLLER" ] || door_close=0\n', src)
        self.assertNotIn('[ "$DOOR_CLOSE22" = 1 ] && [ -n "$door_up" ]', src)
        # The reach check before any package lets the same run through.
        early = src[src.index('        401|403)\n'):]
        self.assertIn('enrolled_with "$CONTROLLER" \\\n                || { warn', early[:600])

    def test_an_enrollment_that_fails_starts_the_node_it_stopped(self):
        src = self.src
        a = src.index('    agents_stop\n    tokf="$(token_handed)"\n    "$AGENT" enroll')
        b = src.index('    rm -f "$tokf"\n', a)
        fail = src[a:b]
        self.assertIn('|| { rm -f "$tokf"; agents_back\n', fail)
        self.assertLess(fail.index("agents_back"), fail.index("exit 1"))
        self.assertNotIn("svc_stop aerieos-agent\n    # ...and under each name", src)


if __name__ == "__main__":
    unittest.main()
