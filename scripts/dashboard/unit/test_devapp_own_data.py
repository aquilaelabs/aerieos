"""A container's own data folder, ${AERIE_DEV_DATA}: named to every compose
call on an agent node, one whose machine runs an SSH server among them,
where the folder was asked for over ssh with a key the controller does not
hold and the variable was left blank, so ${AERIE_DEV_DATA}/kept was bound as
/kept. An instance that ran that way has what it kept brought into its folder
by the node before it starts there."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", "agent"))
import devapp  # noqa: E402
from aerieos_agent import carry  # noqa: E402

COMPOSE = "services:\n  app:\n    image: alpine\n    volumes:\n      - ${AERIE_DEV_DATA}/kept:/data\n      - ./site:/site\n"


class Queue:
    def node(self, nid):
        return {"id": nid, "name": "box", "kind": "agent", "state": "online",
                "reported": {"docker": "29", "sshd": True, "stores": {"appdata": {"path": "/var/lib/node-store/appdata"}}}}


class Named(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        f = self.tmp / "docker-compose.yml"
        f.write_text(COMPOSE)
        self.enterContext(mock.patch.object(devapp, "FILE", self.tmp / "devapps.json"))
        self.enterContext(mock.patch.dict(devapp._named, {"at": None, "map": {}}))
        self.ran = []

        def run(argv, timeout=60, env_extra=None, **_k):
            self.ran.append(argv)
            if argv[1:2] != ["compose"]:
                return {"code": 1, "out": "ssh: exit status 255"}
            d = (env_extra or {}).get("AERIE_DEV_DATA", "")
            return {"code": 0, "out": json.dumps({"services": {"app": {"volumes": [
                {"type": "bind", "source": f"{d}/kept", "target": "/data"},
                {"type": "bind", "source": "/workspace/demo/site", "target": "/site"}]}}})}
        for k, v in {"_run": run, "queue": Queue(), "_instance_node": lambda *_a: "n_1", "node_addr": lambda _n: "ssh://bb@10.0.0.5",
                     "WORKSPACE": Path("/workspace"), "_compose": lambda *_a: ["docker", "compose", "config"], "compose_file": lambda *_a: f,
                     "override_file": lambda *_a: None, "node_reported": lambda nid: Queue().node(nid)["reported"]}.items():
            self.enterContext(mock.patch.object(devapp, k, v))

    def test_a_node_that_runs_an_ssh_server_is_asked_nothing_over_it(self):
        with devapp.on_node("n_1"):
            self.assertTrue(devapp.docker_host().startswith("ssh://"), "the case this is about")
            self.assertEqual(devapp._dev_data_env("demo", "main")["AERIE_DEV_DATA"], "/var/lib/node-store/appdata/" + devapp._pname("demo", "main"))
        self.assertEqual(self.ran, [], "no command was run for it")

    def test_the_file_is_read_with_it_so_a_row_names_the_folder_it_binds(self):
        cfg = devapp._config("demo", "main")
        own = "/var/lib/node-store/appdata/" + devapp._pname("demo", "main")
        self.assertEqual(devapp._binds(devapp._services(cfg)["app"], "demo")[0], own + "/kept")
        self.assertEqual(devapp.risks("demo", cfg, "main"), [], "its own folder is asked about by nobody, under /var as most nodes keep it")
        for out in ("/../other/kept", "/../../../secret", "beside/kept"):
            cfg["services"]["app"]["volumes"][0]["source"] = own + out
            self.assertEqual(len(devapp.risks("demo", cfg, "main")), 1, out)
        cfg = devapp._config("demo", "main")
        make, cannot = devapp.missing_dirs("demo", cfg, "main")
        self.assertNotIn(own + "/kept", [*make, *cannot])

    def test_what_the_folder_moves_is_told_to_the_node_and_nothing_else_is(self):
        cfg = devapp._config("demo", "main")
        self.assertEqual(devapp.data_strays("demo", "main", cfg),
                         [("/kept", "/var/lib/node-store/appdata/" + devapp._pname("demo", "main") + "/kept")])
        (self.tmp / "docker-compose.yml").write_text(COMPOSE.replace("${AERIE_DEV_DATA}/kept", "./kept"))
        n = len(self.ran)
        self.assertEqual(devapp.data_strays("demo", "main", cfg), [])
        self.assertEqual(len(self.ran), n, "a file that names no such folder is not read twice")


DOCKER = r"""#!/usr/bin/env python3
import json, os, shutil, sys
a, home = sys.argv[1:], os.environ["FAKE"]
open(home + "/ran", "a").write(json.dumps(a) + "\n")
if a[0] == "ps":
    print(open(home + "/ids").read())
elif a[0] == "inspect":
    print(open(home + "/bound").read())
elif a[0] == "run":
    if os.path.exists(home + "/fails"):
        sys.exit(1)
    was, now = a[3].rsplit(":", 2)[0], a[5].rsplit(":", 1)[0]
    shutil.copytree(was, now, dirs_exist_ok=True)
"""


class Brought(unittest.TestCase):
    """The node's own program, with a docker that copies."""
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir="/var/tmp"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "bin").mkdir()
        (self.tmp / "bin" / "docker").write_text(DOCKER)
        (self.tmp / "bin" / "docker").chmod(0o755)
        self.was, self.now = self.tmp / "kept", self.tmp / "store" / "kept"
        self.was.mkdir()
        (self.was / "a.txt").write_text("mine")
        (self.tmp / "ids").write_text("c1\nc2\n")
        (self.tmp / "bound").write_text(f"{self.was}\n/workspace/demo/site\n")

    def run_it(self, machine="nothing"):
        # The test's folders are under the machine's /var, which the program refuses: its list is swapped for another.
        prog = carry.PROGRAMS["bring"].replace('MACHINE = {"bin"', 'MACHINE = {"%s"} or {"bin"' % machine)
        p = subprocess.run([sys.executable, "-c", prog, "demo", "busybox:1.36", str(self.was), str(self.now)], capture_output=True, text=True,
                           env={**os.environ, "PATH": f"{self.tmp}/bin:{os.environ['PATH']}", "FAKE": str(self.tmp)}, check=False)
        ran = self.tmp / "ran"
        return p.returncode, p.stdout + p.stderr, [json.loads(x)[0] for x in ran.read_text().splitlines()] if ran.exists() else []

    def test_what_it_kept_is_copied_once_and_the_first_is_left(self):
        code, said, ran = self.run_it()
        self.assertEqual((code, ran), (0, ["ps", "inspect", "stop", "run"]), said)
        self.assertEqual((self.now / "a.txt").read_text(), "mine")
        self.assertEqual((self.was / "a.txt").read_text(), "mine")
        self.assertIn(f"{self.was} is left as it was", said)
        (self.now / "a.txt").write_text("newer")
        code, said, ran = self.run_it()
        self.assertEqual((code, ran[4:]), (0, ["ps", "inspect"]), "nothing is stopped or copied over what it has since")
        self.assertEqual((self.now / "a.txt").read_text(), "newer")

    def test_a_folder_no_container_of_its_own_has_bound_is_not_touched(self):
        (self.tmp / "bound").write_text("/workspace/demo/site\n")
        self.assertEqual(self.run_it()[::2], (0, ["ps", "inspect"]))
        (self.tmp / "ids").write_text("")
        self.assertEqual(self.run_it()[0], 0)
        self.assertFalse(self.now.exists())

    def test_a_folder_of_the_machines_own_stops_the_job_with_what_to_do(self):
        code, said, ran = self.run_it(machine="var")
        self.assertEqual((code, ran), (1, ["ps", "inspect"]))
        self.assertIn("copy what is its own to the second, then try again", said)
        self.assertIn(str(self.now), said)
        self.now.mkdir(parents=True)
        (self.now / "a.txt").write_text("copied by hand")
        self.assertEqual(self.run_it(machine="var")[0], 0, "...and once there is something there it goes on")

    def test_a_copy_that_failed_starts_it_again_as_it_was(self):
        (self.tmp / "fails").write_text("")
        code, said, ran = self.run_it()
        self.assertEqual((code, ran[-1]), (1, "start"), said)
        self.assertIn("nothing was changed", said)


if __name__ == "__main__":
    unittest.main()
