"""A compose step on the controller's own machine is run by the root agent,
which runs docker and nothing else: the controller's stamp before the
command (devactions._stamped) is done by the agent itself, the commit read
from the tree's .git files with no program run, and only the docker command
it wraps runs."""
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import agentpkg  # noqa: E402
import devactions  # noqa: E402

work = agentpkg.load("aerieos_agent_stamp").module("work")
DOCKER = ["docker", "compose", "--project-name", "jellyfin", "-f", "{cdir}/docker-compose.yml", "build"]


def repo():
    d = tempfile.mkdtemp()
    run = lambda *a: subprocess.run(["git", "-C", d, *a], check=True, capture_output=True, text=True).stdout.strip()  # noqa: E731
    run("init", "-q", "-b", "main")
    run("-c", "user.name=t", "-c", "user.email=t@x", "commit", "-q", "--allow-empty", "-m", "one")
    return d, run("rev-parse", "HEAD"), run


class Stamp(unittest.TestCase):
    def test_a_builds_stamp_is_done_here_and_docker_alone_runs(self):
        d, head, _ = repo()
        argv = devactions._stamped(d, say=True, note="from the catalog's pin") + DOCKER
        got, env, said = work.unstamped(argv, {"AERIE_BUILD_VERSION": "1.2"})
        self.assertEqual(got, DOCKER)
        self.assertEqual(env["AERIE_BUILD_REV"], head)
        self.assertRegex(env["AERIE_BUILD_AT"], r"^\d{4}-\d\d-\d\dT\d\d:\d\dZ$")
        self.assertEqual(said, f"building commit {head}\nstamped as version 1.2\nfrom the catalog's pin\n")
        # The record of what was built reads the commit from that line.
        self.assertEqual(devactions._BUILT.findall(said), [head])

    def test_a_folder_with_no_repository_says_no_commit(self):
        # An app from the Library: its folder holds no repository.
        argv = devactions._stamped(tempfile.mkdtemp(), say=True) + DOCKER
        got, env, said = work.unstamped(argv, {})
        self.assertEqual((got, said), (DOCKER, ""))
        self.assertNotIn("AERIE_BUILD_REV", env)
        got, env, said = work.unstamped(devactions._stamped(tempfile.mkdtemp()) + DOCKER, {})
        self.assertEqual((got, said), (DOCKER, ""))

    def test_anything_else_is_left_for_the_guard(self):
        for argv in (["docker", "ps"], ["sh", "-c", "rm -rf /", "sh", "/x", "", "docker"], ["bash", "-c", "x"]):
            self.assertEqual(work.unstamped(argv, {})[0], argv)

    def test_head_is_read_through_a_branch_packed_refs_and_a_worktree(self):
        d, head, run = repo()
        self.assertEqual(work.head_of(d), head)
        run("pack-refs", "--all")
        self.assertEqual(work.head_of(d), head)
        wt = os.path.join(tempfile.mkdtemp(), "wt")
        run("worktree", "add", "-q", "-b", "side", wt)
        self.assertEqual(work.head_of(wt), head)
        run("checkout", "-q", "--detach")
        self.assertEqual(work.head_of(d), head)
        self.assertEqual(work.head_of(tempfile.mkdtemp()), "")


class RunsAs(unittest.TestCase):
    # A bind folder a compose step makes is the container's account's where
    # its env names one (an app's Runs as), not the job account's, which the
    # app could not write: Jellyfin on an own machine stopped at /config/log.
    def test_the_env_names_the_account(self):
        env = lambda s: {"files": {"instance.env": s}}  # noqa: E731
        self.assertEqual(work.runs_as(env("DATA=/x\nPUID=1000\nPGID=1000\nTZ=UTC\n")), (1000, 1000))
        self.assertEqual(work.runs_as(env("PUID='568'\n")), (568, 568))
        for s in ("", "TZ=UTC\n", "PUID=0\nPGID=0\n", "PUID=abc\n", "PUID=1000\nPGID=x\n", "PUID=99999999999\n"):
            self.assertIsNone(work.runs_as(env(s)), s)
        self.assertIsNone(work.runs_as({}))


if __name__ == "__main__":
    unittest.main()
