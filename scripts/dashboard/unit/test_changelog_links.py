"""Bugs, commits and changelog lines tied in the notebook: a bug keeps
the commits that fixed it and the words of the lines that answer it, never a
number in the public file; its row finds each line and the release that
carried it, a line reworded, merged or saved from the editor keeps its bugs,
and the release check counts a tie as an answer."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import bugs  # noqa: E402
import changelog  # noqa: E402
import roadmap  # noqa: E402


def write_json(p, d, mode=0o644):  # noqa: ARG001  (statefile's signature)
    Path(p).write_text(json.dumps(d))


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), *a], capture_output=True, text=True, check=True).stdout.strip()


class Links(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ws = Path(self.tmp) / "ws"
        self.d = self.ws / "p"
        self.d.mkdir(parents=True)
        git(self.d, "init", "-q")
        (self.d / "a.txt").write_text("one\n")
        git(self.d, "add", "-A")
        git(self.d, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "one")
        self.head = git(self.d, "rev-parse", "--short=7", "HEAD")
        bugs.configure(write_json=write_json, state=self.tmp, workspace=str(self.ws),
                       changelog_refs=lambda p, k, linked=None, commits=None: roadmap.changelog_refs(p, k, linked, commits),
                       changelog_lines=roadmap.unreleased_lines)
        # The stamp a close takes is version.py's, which keeps the folders it
        # was last given: each test's own, whichever test asks first.
        import version
        version.configure(workspace=self.ws, state=Path(self.tmp), write_json=write_json)
        self.env = mock.patch.dict(os.environ, {"WORKSPACE": str(self.ws)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.bug = bugs.add("p", "A move did not land")["bug"]["id"]
        self.other = bugs.add("p", "Something else")["bug"]["id"]
        self.was = changelog.relinked
        changelog.relinked = lambda _d, olds, new: bugs.relink_changelog("p", olds, new)
        self.addCleanup(setattr, changelog, "relinked", self.was)

    def row(self, n):
        return next(b for b in bugs.payload("p")["bugs"] if b["id"] == n)

    def test_a_line_is_tied_found_by_its_words_and_followed_through_an_edit(self):
        changelog.add(str(self.d), "A move lands on a stick", sha="1a2b3c4", cat="Fixed")
        self.assertTrue(bugs.link_changelog("p", self.bug, "A move lands on a stick").get("ok"))
        self.assertTrue(bugs.link_changelog("p", self.bug, "A move lands on a stick").get("ok"), "tied twice is tied once")
        self.assertEqual(self.row(self.bug)["changelog"], ["A move lands on a stick"])
        self.assertNotIn(f"B{self.bug}", (self.d / changelog.FILE).read_text(), "the public file names its commit alone")
        p = bugs.payload("p")
        self.assertEqual(p["changelog"].get(f"B{self.bug}"),
                         [{"in": "Unreleased", "text": "A move lands on a stick (1a2b3c4)",
                           "words": "A move lands on a stick", "tied": True}])
        self.assertNotIn(f"B{self.other}", p["changelog"])
        self.assertEqual(p["lines"], [{"words": "A move lands on a stick", "cat": "Fixed"}])
        n = changelog.numbered(str(self.d))[0][0]
        self.assertTrue(changelog.edit(str(self.d), n, "A move lands on a stick that keeps deploy keys", sha="5d6e7f8").get("ok"))
        self.assertEqual(self.row(self.bug)["changelog"], ["A move lands on a stick that keeps deploy keys"])
        self.assertTrue(bugs.unlink_changelog("p", self.bug, "A move lands on a stick that keeps deploy keys").get("ok"))
        self.assertNotIn("changelog", self.row(self.bug))

    def test_a_merge_ties_both_lines_bugs_to_the_one_line(self):
        changelog.add(str(self.d), "One half", sha="1111111", cat="Fixed")
        changelog.add(str(self.d), "The other half", sha="2222222", cat="Fixed")
        bugs.link_changelog("p", self.bug, "One half")
        bugs.link_changelog("p", self.other, "The other half")
        ns = [r[0] for r in changelog.numbered(str(self.d))]
        self.assertTrue(changelog.merge(str(self.d), ns, "Both halves").get("ok"))
        self.assertEqual((self.row(self.bug)["changelog"], self.row(self.other)["changelog"]), (["Both halves"], ["Both halves"]))

    def test_the_editors_save_carries_a_reworded_lines_ties(self):
        changelog.add(str(self.d), "Old words", sha="1111111", cat="Fixed")
        changelog.add(str(self.d), "Kept as it was", sha="2222222", cat="Fixed")
        bugs.link_changelog("p", self.bug, "Old words")
        gs = changelog.groups(str(self.d))
        gs[0]["entries"][0]["text"] = "New words for the same change"
        self.assertTrue(changelog.put(str(self.d), gs).get("ok"))
        self.assertEqual(self.row(self.bug)["changelog"], ["New words for the same change"])

    def test_the_refs_read_a_release_section_too(self):
        (self.d / changelog.FILE).write_text("# Changelog\n\n## Unreleased\n\n## 0.9.0-dev.6000 - 2026-11-19\n\n### Fixed\n\n"
                                             "- A move lands on a stick (1a2b3c4, 5d6e7f8)\n")
        got = roadmap.changelog_refs("p", "B", {"B9": ["A move lands on a stick"]})
        self.assertEqual(got, {"B9": [{"in": "0.9.0-dev.6000", "text": "A move lands on a stick (1a2b3c4, 5d6e7f8)",
                                       "words": "A move lands on a stick", "tied": True}]})

    def test_a_fix_records_its_commit_and_finds_the_lines_naming_it(self):
        r = bugs.set_status("p", self.bug, "fixed", note="it lands")
        self.assertEqual(r["bug"].get("commits"), [self.head], "closed on a clean tree: the commit it is on")
        changelog.add(str(self.d), "A move lands on a stick", sha=self.head, cat="Fixed")
        refs = bugs.payload("p")["changelog"]
        self.assertEqual(refs.get(f"B{self.bug}"), [{"in": "Unreleased", "text": f"A move lands on a stick ({self.head})",
                                                     "words": "A move lands on a stick", "by": "commit"}])
        self.assertEqual(bugs.set_status("p", self.bug, "open")["bug"].get("commits"), None, "reopened, it names none")

    def test_a_fix_names_the_commit_of_the_workspace_configured_last(self):
        # One process, two workspaces: the paths this module gave version.py
        # for the first are replaced when it is configured for the second,
        # and paths somebody else gave it are left as they are.
        import version
        self.addCleanup(setattr, version, "WORKSPACE", version.WORKSPACE)
        self.addCleanup(setattr, version, "STATE", version.STATE)
        self.addCleanup(setattr, bugs, "_stamped", bugs._stamped)
        version.WORKSPACE = version.STATE = bugs._stamped = None
        self.assertEqual(bugs.set_status("p", self.bug, "fixed")["bug"].get("commits"), [self.head])
        ws = Path(self.tmp) / "ws2"
        d = ws / "p"
        d.mkdir(parents=True)
        git(d, "init", "-q")
        (d / "b.txt").write_text("two\n")
        git(d, "add", "-A")
        git(d, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "two")
        bugs.configure(write_json=write_json, state=self.tmp, workspace=str(ws))
        self.assertEqual(bugs.set_status("p", self.other, "fixed")["bug"].get("commits"),
                         [git(d, "rev-parse", "--short=7", "HEAD")], "the second workspace's own commit")
        version.configure(workspace=str(self.ws), state=self.tmp, write_json=write_json)
        bugs._stamp("p")
        self.assertEqual(version.WORKSPACE, self.ws, "another's paths are not replaced")

    def test_a_file_nobody_added_does_not_lose_the_fixs_commit(self):
        # The stamp is dirty for a file git does not track, which changes
        # nothing the commit holds: the fix is still the commit the tree is on.
        (self.d / "VERSION").write_text("1.2.0\n")
        git(self.d, "add", "-A")
        git(self.d, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "a version")
        self.head = git(self.d, "rev-parse", "--short=7", "HEAD")
        (self.d / "left-here.log").write_text("x\n")
        r = bugs.set_status("p", self.bug, "fixed", note="it lands")
        self.assertTrue((r["bug"].get("fixed_in") or "").endswith("dirty"), r["bug"].get("fixed_in"))
        self.assertEqual(r["bug"].get("commits"), [self.head])

    def test_an_edit_not_committed_names_no_commit(self):
        (self.d / "a.txt").write_text("not committed\n")
        r = bugs.set_status("p", self.bug, "fixed", note="it lands")
        self.assertEqual(r["bug"].get("commits"), None)

    def test_a_line_added_for_a_bug_names_its_fix_not_the_newest_commit(self):
        # Two fixes committed, then logged one after the other: the first
        # line is about the first fix, whatever HEAD is when it is written.
        bugs.set_status("p", self.bug, "fixed", note="it lands", commits=[self.head])
        (self.d / "a.txt").write_text("two\n")
        git(self.d, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "two")
        here = Path(__file__).resolve().parents[2]
        out = subprocess.run([sys.executable, str(here / "lib" / "changelog-verbs.py"), str(here / "dashboard" / "version.py"),
                              "p", "add", "A move lands on a stick", "--cat", "Fixed", "--bug", f"B{self.bug}"],
                             capture_output=True, text=True, check=False,
                             env={**os.environ, "AERIE_WORKSPACE": str(self.ws), "DASHBOARD_STATE": self.tmp})
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn(f"- A move lands on a stick ({self.head})", (self.d / "CHANGELOG.md").read_text())
        tie = bugs.payload("p")["changelog"][f"B{self.bug}"][0]
        self.assertEqual((tie["words"], tie.get("tied")), ("A move lands on a stick", True), "and tied to it")

    def test_a_line_added_after_its_commit_names_the_commit_it_is_told(self):
        (self.d / "a.txt").write_text("two\n")
        git(self.d, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "two")
        here = Path(__file__).resolve().parents[2]

        def add(words, *more):
            return subprocess.run([sys.executable, str(here / "lib" / "changelog-verbs.py"), str(here / "dashboard" / "version.py"),
                                   "p", "add", words, "--cat", "Changed", *more], capture_output=True, text=True, check=False,
                                  env={**os.environ, "AERIE_WORKSPACE": str(self.ws), "DASHBOARD_STATE": self.tmp})
        out = add("A stick is read sooner", "--commit", self.head)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn(f"- A stick is read sooner ({self.head})", (self.d / "CHANGELOG.md").read_text(), "not the commit the tree is on")
        out = add("Another line", "--commit", "deadbee")
        self.assertEqual(out.returncode, 1)
        self.assertIn("no such commit", out.stderr)
        self.assertNotIn("Another line", (self.d / "CHANGELOG.md").read_text())

    def test_fixed_in_is_edited_and_only_takes_a_commit_the_repository_holds(self):
        r = bugs.set_status("p", self.bug, "fixed", note="by hand", commits=[self.head])
        self.assertEqual(r["bug"]["commits"], [self.head])
        self.assertIn("no commit", bugs.set_status("p", self.other, "fixed", commits=["deadbee"]).get("error", ""))
        self.assertIn("no commit", bugs.fixed_by("p", self.bug, add=["0000000"]).get("error", ""))
        self.assertNotIn("commits", bugs.fixed_by("p", self.bug, drop=[self.head])["bug"])
        self.assertEqual(bugs.fixed_by("p", self.bug, add=[self.head])["bug"]["commits"], [self.head])

    def test_no_line_is_kept_as_the_answer_and_wants_a_reason(self):
        self.assertIn("only a fixed bug", bugs.no_line("p", self.bug, "never released").get("error", ""))
        bugs.set_status("p", self.bug, "fixed")
        self.assertIn("say why", bugs.no_line("p", self.bug, "  ").get("error", ""))
        self.assertTrue(bugs.no_line("p", self.bug, "no release had it").get("ok"))
        self.assertRegex(self.row(self.bug)["notes"], r"Changelog: needs no line: no release had it$")


class Accounted(unittest.TestCase):
    """What the fixed bugs alone never say: a fix that went out with its bug
    still open, and, where the repository asks, a commit nothing speaks for."""
    def setUp(self):
        Links.setUp(self)
        import releasegaps
        import version
        self.rg = releasegaps
        releasegaps.configure(version_mod=version, bugs_mod=bugs, changelog_mod=changelog)
        self.commit("CHANGELOG.md", "# Changelog\n\n## Unreleased\n\n## 1.0.0: 2026-01-01\n\n- First\n", "the log")
        git(self.d, "tag", "v1.0.0")

    def commit(self, path, text, msg):
        f = self.d / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
        git(self.d, "add", "-A")
        git(self.d, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", msg)
        return git(self.d, "rev-parse", "--short=7", "HEAD")

    def ask(self):
        self.commit(".aerie/release.json", json.dumps({"accounted": ".aerie/no-changelog"}), "ask for it")

    def test_a_commit_nothing_speaks_for_is_named_until_a_line_a_bug_or_a_reason_does(self):
        self.commit("src/a.py", "1\n", "before it was asked for")
        self.assertEqual(self.rg.unaccounted("p"), [], "only where the repository asks")
        self.ask()
        line, bug, why = (self.commit(f"src/{n}.py", "1\n", f"change {n}") for n in ("line", "bug", "why"))
        self.commit("test/a.py", "1\n", "a test alone")
        self.commit("docs/a.md", "1\n", "prose alone")
        self.assertEqual([r[1] for r in self.rg.unaccounted("p")], ["before it was asked for", "change line", "change bug", "change why"])
        self.assertIn("4 commits", self.rg.unaccounted_refusal(self.rg.unaccounted("p")))
        log = (self.d / "CHANGELOG.md").read_text().replace("## Unreleased\n", f"## Unreleased\n\n- A line ({line})\n")
        self.commit("CHANGELOG.md", log, "its line")
        bugs.set_status("p", self.bug, "fixed", "done", commits=[bug])
        first = self.rg.unaccounted("p")[0][0]
        self.assertIn("error", self.rg.keep_reason("p", [why], " "))
        self.assertIn("error", self.rg.keep_reason("p", ["deadbee"], "gone"))
        self.assertEqual(self.rg.keep_reason("p", [why, first], "inside only")["kept"], [why, first])
        self.assertEqual(self.rg.unaccounted("p"), [])
        self.assertEqual(self.rg.unaccounted_refusal([]), "")

    def test_reasons_a_release_holds_are_let_go_with_the_next_one_kept(self):
        self.ask()
        old = self.commit("src/a.py", "1\n", "old")
        self.rg.keep_reason("p", [old], "inside only")
        git(self.d, "add", "-A")
        git(self.d, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "reasons")
        git(self.d, "tag", "v1.1.0")
        new = self.commit("src/b.py", "1\n", "new")
        self.rg.keep_reason("p", [new], "inside only")
        self.assertEqual(list(self.rg.reasons("p")), [new])

    def test_a_bug_closed_after_its_fix_went_out_is_late(self):
        fix = self.commit("src/a.py", "1\n", "a fix")
        git(self.d, "tag", "v1.1.0")
        b = {"id": 9, "status": "fixed", "title": "A thing", "commits": [fix], "closed_at": 2 ** 33}
        with mock.patch.object(bugs, "load", lambda: {"projects": {"p": [b]}}):
            self.assertEqual([r["id"] for r in self.rg.late("p")], [9])
            self.assertEqual(self.rg.gaps("p")["owed"], [], "what let it through")
            for said in ({"closed_at": 1}, {"notes": "Changelog: no line: nobody meets it"}, {"status": "open"}):
                with mock.patch.dict(b, said):
                    self.assertEqual(self.rg.late("p"), [], said)


class Gate(unittest.TestCase):
    """A repository's Releases setting: owed lines refuse, or go out said."""

    def test_warn_lets_it_go_with_the_owed_lines_said(self):
        import version
        with mock.patch.object(version, "_gaps_refusal", return_value="2 bug(s) ... have no Fixed line"):
            version.release_gate = None
            self.assertEqual(version._gaps_check("p"), ("2 bug(s) ... have no Fixed line", ""))
            version.release_gate = lambda p: "warn"
            why, owed = version._gaps_check("p")
            self.assertEqual(why, "")
            self.assertIn("have no Fixed line", owed)
            version.release_gate = lambda p: 1 / 0
            self.assertTrue(version._gaps_check("p")[0], "a setting that cannot be read refuses")
        version.release_gate = None

    def test_the_refusal_is_one_sentence_that_sends_to_the_changelog_editor(self):
        # Which bugs, and why each was carried, are the editor's list and
        # the changelog's missing verb's: the refusal names no bug and no command.
        import releasegaps
        owed = [{"id": n, "label": f"B{n}", "title": "t", "carried": "yes", "why": "w", "commits": []} for n in (4, 7)]
        self.assertEqual(releasegaps.refusal({"since": "v1.0.0", "owed": owed}),
                         "2 bugs fixed since v1.0.0 have no Fixed line: the changelog editor lists each, to give it one or say why it needs none")
        self.assertTrue(releasegaps.refusal({"since": "v1.0.0", "owed": owed[:1]}).startswith("1 bug fixed since v1.0.0 has no Fixed line"))
        self.assertEqual(releasegaps.refusal({"since": "v1.0.0", "owed": []}), "")


if __name__ == "__main__":
    unittest.main()
