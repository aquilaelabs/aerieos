"""A written container renamed while down: the node
carries its volumes and data directory under one job, the records, the
compose directory and the env follow when it has, and a rename is refused
while it is up, while a job runs on it, or under a name in use."""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import containers  # noqa: E402
import devactions  # noqa: E402
import devapp  # noqa: E402
import putback  # noqa: E402
import paths  # noqa: E402
import relocate  # noqa: E402
from test_devapp_ship import write_json  # noqa: E402
from test_relocate import Queue  # noqa: E402
import agentpkg  # noqa: E402

# The programs a node carries data by are the agent's own (carry.py).
CARRY = agentpkg.load("aerieos_agent_carry_rename").module("carry")


class Rename(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ws = Path(self.tmp) / "ws"
        self.ws.mkdir(parents=True)
        self.q = Queue()
        putback.configure(self, devapp, workspace=self.ws, state=self.tmp, write_json=write_json, queue=self.q,
                         project_nodes=lambda p: [], project_node=lambda p: "")
        putback.configure(self, paths, state=self.tmp, workspace=self.ws)
        write_json(devapp.FILE, {"radarr": {"main": {"node": "n1", "source": "file", "route": {"mode": "lan", "port": 7878}}}})
        d = devapp.containers_dir("radarr")
        d.mkdir(parents=True)
        (d / "docker-compose.yml").write_text("services:\n  web:\n    image: nginx\n")
        devapp.write_env("radarr", "PORT=7878\n", "main")
        self.up = []
        saved = {k: getattr(devapp, k) for k in ("containers", "dev_data_dir", "appdata_root")}
        self.addCleanup(lambda: [setattr(devapp, k, v) for k, v in saved.items()])
        devapp.containers = lambda: {"containers": list(self.up)}
        devapp.dev_data_dir = lambda p, i="main", make=True: f"/d/{p}"
        devapp.appdata_root = lambda node_id=None: "/d"
        real = devactions._active_job
        devactions._active_job = lambda p, i: None
        self.addCleanup(setattr, devactions, "_active_job", real)

    def test_the_scripts_never_spell_the_placeholder(self):
        self.assertNotIn("cdir", CARRY.RENAME)

    def test_renamed_while_down_the_node_carries_the_data_and_the_records_follow(self):
        r = containers.rename_container("radarr", "Plex Box")
        self.assertTrue(r.get("ok"), r)
        self.assertEqual(r["name"], "plex-box")
        job = self.q.jobs[r["job"]]
        spec = job["spec"]
        self.assertEqual(spec["rename"], {"to": "plex-box", "own": False})
        step = spec["plan"][0]
        self.assertEqual((step["carry"], step["args"]), ("rename", ["radarr", "plex-box", "/d/radarr", "/d/plex-box", relocate.HELPER]))
        self.assertEqual(devapp._read_rec("radarr", "main").get("renaming"), "plex-box")
        self.assertIn("renaming it to plex-box", relocate.view("radarr", "main")["line"], "the row says it is renaming")
        self.assertIn("already being renamed", containers.rename_container("radarr", "other")["error"])
        self.assertEqual(relocate.rename_done(job, "succeeded"), "")
        d = devapp._load()
        self.assertNotIn("radarr", d)
        self.assertEqual(d["plex-box"]["main"]["route"]["port"], 7878, "the record came whole, the route with it")
        self.assertNotIn("renaming", d["plex-box"]["main"])
        self.assertTrue((devapp.containers_dir("plex-box") / "docker-compose.yml").is_file(), "its compose file moved")
        self.assertFalse(devapp.containers_dir("radarr").exists())
        self.assertEqual(devapp.read_env("plex-box", "main"), "PORT=7878\n", "its env moved")

    def test_a_failed_job_leaves_it_as_it_was_and_says_why(self):
        r = containers.rename_container("radarr", "plex")
        job = self.q.jobs[r["job"]]
        self.q.jobs[job["id"]]["log"] = "carrying the volume radarr_config to plex_config\na volume called plex_config is already on this node: remove it first, or pick another name\n"
        said = relocate.rename_done(job, "failed")
        self.assertIn("renaming it failed: a volume called plex_config is already on this node", said)
        self.assertIn("radarr", devapp._load())
        self.assertNotIn("renaming", devapp._read_rec("radarr", "main"))

    def test_refused_while_up_or_under_a_name_in_use_or_for_a_projects_own(self):
        self.up = [{"name": "radarr-web-1", "project": "radarr", "ours": True}]
        self.assertIn("take it down first", containers.rename_container("radarr", "plex")["error"])
        self.up = []
        write_json(devapp.FILE, devapp._load() | {"plex": {"main": {"source": "file"}}})
        self.assertIn("already exists", containers.rename_container("radarr", "plex")["error"])
        self.assertTrue(containers.rename_container("radarr", "radarr").get("same"), "the same name is nothing to do")
        write_json(devapp.FILE, devapp._load() | {"alpha": {"main": {"node": "n1"}}})
        self.assertIn("not a container written here", containers.rename_container("alpha", "beta")["error"],
                      "a space's container is renamed with its instance named")

    def test_a_projects_container_takes_a_name_of_its_own(self):
        """A project's container is named whatever its
        owner wants, not after the project. The record carries the name, the
        instance keeps its key (its worktree, jobs and aerie devapp --instance
        stay), and the node carries the volumes and data under the new one."""
        write_json(devapp.FILE, devapp._load() | {"Lumenfield": {"main": {"node": "n1", "compose": "site/compose.yml"},
                                                                   "staging": {"node": "n1"}}})
        devapp.write_env("Lumenfield", "PORT=8080\n", "main")
        self.assertEqual(devapp._pname("Lumenfield", "main"), "lumenfield", "named for the space until named")
        self.assertIn("is already Lumenfield's container", containers.rename_container("Lumenfield", "staging", "main")["error"],
                      "not a name another container answers to")
        self.assertIn("radarr already exists", containers.rename_container("Lumenfield", "radarr", "main")["error"])
        r = containers.rename_container("Lumenfield", "Tundra Site", "main")
        self.assertTrue(r.get("ok"), r)
        job = self.q.jobs[r["job"]]
        self.assertEqual(job["spec"]["rename"], {"to": "tundra-site", "own": True})
        self.assertEqual(job["spec"]["plan"][0]["args"][:4], ["lumenfield", "tundra-site", "/d/Lumenfield", "/d/tundra-site"])
        self.assertEqual(relocate.rename_done(job, "succeeded"), "")
        rec = devapp._read_rec("Lumenfield", "main")
        self.assertEqual((rec.get("name"), rec.get("compose"), "renaming" in rec), ("tundra-site", "site/compose.yml", False))
        self.assertEqual(devapp._pname("Lumenfield", "main"), "tundra-site", "the compose name is its own now")
        self.assertEqual(devapp.row_named("tundra-site"), ("Lumenfield", "main"), "aerie devapp --container finds it by it")
        self.assertEqual(devapp.read_env("Lumenfield", "main"), "PORT=8080\n", "its env followed the name")
        self.assertEqual(devapp._pname("Lumenfield", "staging"), "staging", "the space's other container is untouched")
        # Named back to the project's own default: no name kept.
        r = containers.rename_container("Lumenfield", "Lumenfield", "main")
        relocate.rename_done(self.q.jobs[r["job"]], "succeeded")
        self.assertNotIn("name", devapp._read_rec("Lumenfield", "main"))
        self.assertEqual(devapp._pname("Lumenfield", "main"), "lumenfield")


class RenameScript(unittest.TestCase):
    """The rename program run for real against a stand-in docker: the data directory
    moves first, as the helper (root on a node), and goes back if carrying a
    volume fails, so a failed rename leaves the container as it was
    (11 Oct: the volume moved, the directory could not)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "bin").mkdir()
        self.log = self.tmp / "docker.log"
        stub = self.tmp / "bin" / "docker"
        stub.write_text("""#!/bin/sh
echo "$*" >> "$LOG"
if [ "$1 $2" = "volume ls" ]; then
  case "$*" in *filter*) printf '%s\\n' $VOLS ;; *) printf '%s\\n' $VOLS ;; esac; exit 0
fi
if [ "$1 $2" = "volume create" ]; then exit 0; fi
if [ "$1 $2" = "volume rm" ]; then exit 0; fi
if [ "$1" = run ]; then
  for a in "$@"; do case "$a" in *:/r) root="${a%:/r}" ;; *:/v:ro) [ -n "$FAILVOL" ] && exit 1; [ "$a" = "$FAILON:/v:ro" ] && exit 1 ;; esac; done
  [ -n "$root" ] || exit 0
  shift; while [ "$1" != sh ]; do shift; done; shift; shift
  cmd="$1"; shift
  sh -c "$(printf '%s' "$cmd" | sed "s#/r/#$root/#g")" "$@"; exit $?
fi
exit 0
""")
        stub.chmod(0o755)
        self.root = self.tmp / "appdata"
        (self.root / "lumenfield").mkdir(parents=True)
        (self.root / "lumenfield" / "site.db").write_text("x")

    def run_script(self, **env):
        import subprocess
        return subprocess.run([sys.executable, "-c", CARRY.RENAME, "lumenfield", "lumenfield-dev",
                               str(self.root / "lumenfield"), str(self.root / "lumenfield-dev"), "busybox"],
                              env={**os.environ, "PATH": f"{self.tmp}/bin:" + os.environ["PATH"], "LOG": str(self.log),
                                   "VOLS": "lumenfield_db_data", **env}, capture_output=True, text=True)

    def test_the_directory_moves_first_and_the_volumes_after(self):
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.root / "lumenfield-dev" / "site.db").is_file())
        self.assertFalse((self.root / "lumenfield").exists())
        said = self.log.read_text()
        self.assertLess(said.index(":/r"), said.index("volume create"), "the directory before any volume")

    def test_a_volume_that_fails_puts_the_directory_back(self):
        r = self.run_script(FAILVOL="1")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("putting the data directory back", r.stdout)
        self.assertTrue((self.root / "lumenfield" / "site.db").is_file(), "where it was")
        self.assertFalse((self.root / "lumenfield-dev").exists())

    def test_a_failure_on_one_volume_removes_no_old_one(self):
        # One at a time, a failure on b left a copied and removed, the
        # instance coming back on an empty a.
        r = self.run_script(VOLS="lumenfield_a lumenfield_b", FAILON="lumenfield_b")
        self.assertNotEqual(r.returncode, 0)
        said = self.log.read_text()
        self.assertNotIn("volume rm lumenfield_a", said)
        self.assertNotIn("volume rm lumenfield_b", said)
        self.assertIn("volume rm lumenfield-dev_a", said, "the copy made is taken back off")
        self.assertTrue((self.root / "lumenfield" / "site.db").is_file())

    def test_a_target_with_files_is_refused_before_anything_moves(self):
        (self.root / "lumenfield-dev").mkdir()
        (self.root / "lumenfield-dev" / "other").write_text("y")
        r = self.run_script()
        self.assertIn("already there with files in it", r.stderr + r.stdout)
        self.assertNotIn("volume create", self.log.read_text())
        self.assertTrue((self.root / "lumenfield" / "site.db").is_file())


if __name__ == "__main__":
    unittest.main()
