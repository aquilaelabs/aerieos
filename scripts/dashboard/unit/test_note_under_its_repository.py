"""A session's note of a file in another repository of its space is kept
among that repository's notes.

A session of a space of several repositories works in each of them, and its
hook names the repository a file is in. The rules were judged by that
repository, and the note was still kept under the session's own, by the
file's path in the other: `aerie work` listed it as the session's own
repository's file, the file of that name there read as open in two sessions,
and a session started on the other repository was told of nobody."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import hooks  # noqa: E402
import overlap  # noqa: E402

ADA, BO = "u_0000000a", "u_0000000b"


def write_json(p, d):
    with open(p, "w") as f:
        json.dump(d, f)


class Users:
    @staticmethod
    def load():
        return {"users": {"ada": {"uid": ADA}, "bo": {"uid": BO}}}


class Rules:
    """One rule a repository, on its README alone, named for the repository."""
    @staticmethod
    def matching(project, path=""):
        return [{"name": f"{project}-readme"}] if path == "README.md" else []

    @staticmethod
    def said(hit, path=""):
        return " ".join(r["name"] for r in hit)


class Repos:
    """The space Shop holds app and site; docs is a space of its own."""
    @staticmethod
    def key_of(project):
        return "shop" if project in ("app", "site") else ""

    @staticmethod
    def members(key):
        return ["app", "site"] if key == "shop" else []


class Note(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        was = {k: getattr(overlap, k) for k in ("STATE", "WORKSPACE", "write_json")}
        self.addCleanup(lambda: [setattr(overlap, k, v) for k, v in was.items()])
        overlap.configure(state=self.tmp.name, workspace=self.tmp.name, write_json=write_json)
        names = ("users", "rules", "overlap", "repos", "heard_from", "asking_clear")
        had = {k: getattr(hooks, k) for k in names}
        self.addCleanup(lambda: hooks.configure(**had))
        hooks.configure(users=Users, rules=Rules, overlap=overlap, repos=Repos, heard_from=None, asking_clear=None)

    def note(self, uid, project, path, repo="", agent="claude"):
        got, status = hooks.verb("note", {"path": path, "repo": repo, "agent": agent}, {}, uid, project)
        self.assertEqual(status, 200, got)
        return got

    def test_it_is_kept_among_the_notes_of_the_repository_the_file_is_in(self):
        got = self.note(ADA, "app", "README.md", repo="site")
        self.assertEqual((got["under"], got["others"], got["names"]), ("site", [], ["site-readme"]))
        self.assertEqual(list(overlap.notes("site")), [f"{ADA}@app"], "by the session that is on app")
        self.assertEqual(overlap.notes("app"), {}, "nothing of it among its own repository's")

    def test_the_file_of_that_name_in_its_own_repository_is_another_file(self):
        self.note(ADA, "app", "README.md", repo="site")
        got = self.note(BO, "app", "README.md")
        self.assertEqual((got["under"], got["others"], got["names"]), ("app", [], ["app-readme"]),
                         "bo's file is app's README, which nobody else has open")

    def test_a_session_of_the_other_repository_and_one_of_the_space_meet_on_it(self):
        self.note(ADA, "app", "src/page.astro", repo="site")
        # One started on site itself, and another session of the space in its own tree of site.
        self.assertEqual(self.note(BO, "site", "src/page.astro")["others"], ["ada (Claude Code, on app)"])
        self.assertEqual(self.note(ADA, "app", "src/page.astro", repo="site", agent="codex")["others"],
                         ["ada (Claude Code, on app)", "bo (Claude Code)"])

    def test_one_persons_sessions_on_the_two_repositories_are_two_sessions(self):
        # The same account, agent and slot on app and on site: told apart by
        # the repository each is on, or neither would hear of the other.
        self.note(ADA, "app", "src/page.astro", repo="site")
        self.assertEqual(self.note(ADA, "site", "src/page.astro")["others"], ["ada (Claude Code, on app)"])
        self.assertEqual(self.note(ADA, "app", "src/page.astro", repo="site")["others"], ["ada (Claude Code)"])
        self.assertEqual(sorted(overlap.notes("site")), [ADA, f"{ADA}@app"])

    def test_a_name_outside_the_space_is_not_taken(self):
        for repo in ("docs", "nowhere", "../etc", "app"):
            with self.subTest(repo=repo):
                got = self.note(ADA, "app", f"{repo}-file.md", repo=repo)
                self.assertEqual(got["under"], "app")
        self.assertEqual(overlap.notes("docs"), {})
        self.assertEqual(sorted(overlap.notes("app")[ADA]["files"]), ["../etc-file.md", "app-file.md", "docs-file.md", "nowhere-file.md"])

    def test_the_key_says_the_repository_and_reads_back(self):
        self.assertEqual(overlap.key(ADA, "claude", 2, home="app"), f"{ADA}#2@app")
        self.assertEqual(overlap.key(ADA, "codex", 1, home="app"), f"{ADA}/codex@app")
        self.assertEqual(overlap.key(ADA, "codex", 1), f"{ADA}/codex", "as it was with no other repository")
        names = {ADA: "ada"}
        self.assertEqual(overlap.said(f"{ADA}#2@app", names), "ada (Claude Code 2, on app)")
        self.assertEqual(overlap.said(f"{ADA}/codex@app", names), "ada (Codex CLI, on app)")
        self.assertEqual(overlap.said(f"{ADA}#2", names), "ada (Claude Code 2)")


if __name__ == "__main__":
    unittest.main()
