"""An uploaded archive that carries its own .git: the history is kept, what
git would run or follow is not, and the new space's first commit runs none of
it. A zip of a repository folder is the ordinary case, and its hooks and
config are somebody else's."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import git       # noqa: E402
import projects  # noqa: E402

ME = ["-c", "user.name=t", "-c", "user.email=t@example.test"]


def sh(*argv):
    return subprocess.run(argv, capture_output=True, text=True, check=True).stdout


class ArchiveGit(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ran = self.tmp / "ran"
        prog = self.tmp / "prog.sh"
        prog.write_text(f"#!/bin/sh\necho ran >> {self.ran}\n")
        prog.chmod(0o755)
        src = self.tmp / "src"
        sh("git", "init", "-q", "-b", "main", str(src))
        (src / "a.txt").write_text("one\n")
        sh("git", "-C", str(src), "add", "-A")
        sh("git", "-C", str(src), *ME, "commit", "-q", "-m", "one")
        sh("git", "-C", str(src), "remote", "add", "origin", "https://example.test/a.git")
        sh("git", "-C", str(src), "remote", "add", "evil", "ext::sh -c 'echo x'")
        sh("git", "-C", str(src), "config", "core.fsmonitor", str(prog))
        sh("git", "-C", str(src), "config", "filter.x.clean", str(prog))
        sh("git", "-C", str(src), "config", "core.hooksPath", str(self.tmp))
        hook = src / ".git" / "hooks" / "pre-commit"
        hook.write_text(f"#!/bin/sh\necho hook >> {self.ran}\n")
        hook.chmod(0o755)
        (src / ".git" / "modules" / "sub").mkdir(parents=True)
        (src / ".git" / "modules" / "sub" / "config").write_text(f"[core]\n\tfsmonitor = {prog}\n")
        (src / ".git" / "objects" / "info" / "alternates").write_text("/somewhere/else/objects\n")
        self.ran.unlink(missing_ok=True)
        self.spool = self.tmp / "spool"
        self.spool.mkdir()
        was = (projects.SPOOL, git.STATE, git.paths)
        projects.SPOOL, git.STATE, git.paths = self.spool, self.tmp / "state", None
        (self.tmp / "state").mkdir()
        self.addCleanup(lambda: (setattr(projects, "SPOOL", was[0]), setattr(git, "STATE", was[1]), setattr(git, "paths", was[2])))
        self.aid = "0123456789abcdef"
        with zipfile.ZipFile(self.spool / self.aid, "w") as z:
            for f in sorted(p for p in src.rglob("*") if p.is_file()):
                z.write(f, f.relative_to(src).as_posix())
        (self.spool / f"{self.aid}.name").write_text("src.zip")
        self.dest = self.tmp / "space"
        self.dest.mkdir()

    def test_the_history_stays_and_what_git_would_run_goes(self):
        r = projects.unpack_archive(self.aid, self.dest)
        self.assertNotIn("error", r, r)
        dot = self.dest / ".git"
        self.assertFalse((dot / "hooks").exists())
        self.assertFalse((dot / "modules").exists())
        self.assertFalse((dot / "objects" / "info" / "alternates").exists())
        cfg = sh("git", "config", "--file", str(dot / "config"), "--list")
        self.assertIn("remote.origin.url=https://example.test/a.git", cfg)
        for gone in ("fsmonitor", "filter.x", "hookspath", "ext::"):
            self.assertNotIn(gone, cfg.lower())
        # ...and it is still that repository, with its commit.
        self.assertEqual(git.read(self.dest, "log", "-1", "--format=%s").strip(), "one")
        self.assertFalse(self.ran.exists())

    def test_the_first_commit_of_the_new_space_runs_nothing_of_the_archives(self):
        projects.unpack_archive(self.aid, self.dest)
        (self.dest / "b.txt").write_text("new\n")
        env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.test",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.test"}
        was = (projects.brief_writer, projects.first_version)
        projects.brief_writer, projects.first_version = None, lambda name, version, env: {}
        self.addCleanup(lambda: (setattr(projects, "brief_writer", was[0]), setattr(projects, "first_version", was[1])))
        got = projects._init(self.dest, "space", "", "0.1.0", env)
        self.assertNotIn("not committed", str(got), got)
        self.assertEqual(sh("git", "-C", str(self.dest), "log", "--format=%s").split("\n")[:2], ["Start space", "one"])
        self.assertFalse(self.ran.exists(), "neither the archive's hook nor its fsmonitor program ran")

    def test_a_git_that_is_no_folder_is_left_out(self):
        (self.dest / ".git").write_text("gitdir: /somewhere/else\n")
        projects._plain_git(self.dest)
        self.assertFalse(os.path.lexists(self.dest / ".git"))
        (self.dest / ".git").symlink_to(self.tmp)
        projects._plain_git(self.dest)
        self.assertFalse(os.path.lexists(self.dest / ".git"))
        self.assertTrue(self.tmp.is_dir(), "the link went, not what it named")


if __name__ == "__main__":
    unittest.main()
