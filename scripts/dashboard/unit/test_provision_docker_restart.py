"""Enrolling a machine restarts its Docker once and says so: the log bounds are
written with the label and the fence, and a container that does not come back
by its own restart policy is started again.

bound_logs and docker_restart are run as the bash they are, daemon.json in a
scratch directory and `docker` a stand-in that keeps what is up in a file."""
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.join(HERE, "..", "..", "..", "nodes", "provision-linux.sh")

DOCKER = """#!/bin/bash
cd "$(dirname "$0")"
case "$1" in
    ps) cat up ;;
    info) exit 0 ;;
    inspect) grep -q "$4" gone && exit 1; grep -q "$4" up && echo "true /$4" || echo "false /$4" ;;
    start) grep -q "$2" stuck && exit 1; echo "$2" >> up; echo "$2" >> started ;;
esac
"""


@unittest.skipUnless(shutil.which("jq"), "jq merges daemon.json")
class DockerRestart(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        with open(CORE, encoding="utf-8") as f:
            src = f.read()
        self.fns = ""
        for name in ("have_jq", "bound_logs", "docker_restart"):
            a = src.index(f"\n{name}() {{") + 1
            one = src[a:src.index("\n", a) + 1]
            self.fns += one if one.rstrip().endswith("}") else src[a:src.index("\n}\n", a) + 3]
        self.fns = self.fns.replace("/etc/docker", self.d)
        for name, text in {"up": "", "gone": "", "stuck": "", "started": "", "after": ""}.items():
            self.put(name, text)
        self.put("docker", DOCKER)
        os.chmod(os.path.join(self.d, "docker"), stat.S_IRWXU)

    def put(self, name, text):
        with open(os.path.join(self.d, name), "w") as f:
            f.write(text)

    def read(self, name):
        with open(os.path.join(self.d, name)) as f:
            return f.read()

    def run_(self, call):
        r = subprocess.run(["bash", "-c", "set -euo pipefail\nsay() { echo \"== $*\"; }\nwarn() { echo \"!! $*\"; }\n"
                            f"svc_restart() {{ cp {self.d}/after {self.d}/up; echo restarted; }}\n" + self.fns + "\n" + call],
                           capture_output=True, text=True, check=False, env={**os.environ, "PATH": self.d + ":" + os.environ["PATH"]})
        self.assertEqual(r.stderr, "")
        return r.returncode, r.stdout.splitlines()

    def test_it_is_said_first_and_what_stayed_down_is_started(self):
        self.put("up", "aaa\nbbb\nccc\nddd\n")
        self.put("after", "aaa\n")
        self.put("gone", "ccc\n")
        self.put("stuck", "ddd\n")
        rc, out = self.run_("docker_restart")
        self.assertEqual(rc, 0)
        self.assertEqual(out, ["== Docker restarts to read its settings: what runs in it here (4 containers) stops for a moment and starts again",
                               "restarted", "   started bbb again: it has no restart policy of its own",
                               "!! ddd was running and did not start again: docker logs ddd says why"])
        self.assertEqual(self.read("started"), "bbb\n", "one that came back, or was made to go, is not touched")

    def test_with_nothing_running_nothing_is_said(self):
        self.assertEqual(self.run_("docker_restart"), (0, ["restarted"]))

    def test_the_logs_are_bounded_where_nobody_chose(self):
        for was, want in (({"labels": ["x"]}, {"max-size": "20m", "max-file": "3"}),
                          ({"log-opts": {"max-size": "1g"}}, {"max-size": "1g"}), ({"log-driver": "journald"}, None)):
            self.put("daemon.json", json.dumps(was))
            self.run_("bound_logs || true")
            got = json.loads(self.read("daemon.json"))
            self.assertEqual(got.get("log-opts"), want)
            self.assertEqual({k: v for k, v in got.items() if k != "log-opts"}, {k: v for k, v in was.items() if k != "log-opts"})

    def test_the_agent_finds_nothing_left_to_change(self):
        from agentpkg import load
        self.put("daemon.json", '{"labels": ["aerieos.sandbox=1"], "cgroup-parent": "aerieos.slice"}')
        self.run_("bound_logs")
        self.assertIsNone(load().base.daemon_json_with_ip(self.read("daemon.json"), False, False),
                          "so Docker is not restarted a second time")


if __name__ == "__main__":
    unittest.main()
