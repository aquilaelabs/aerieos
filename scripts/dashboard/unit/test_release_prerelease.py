"""Releases of any name and what they owe the changelog, in a scratch
repository: a pre-release (dev, rc, any word) takes Unreleased as its own
section in a commit of its own and is tagged on it; a stable release gathers
the pre-releases since the last stable one; and a release is refused while a
bug fixed since the last release, which that release carried, has no Fixed
line or answer."""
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
import releasegaps  # noqa: E402
import version  # noqa: E402

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}


class PreRelease(unittest.TestCase):
    def setUp(self):
        self.ws = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.ws, ignore_errors=True)
        # version._git pauses before asking a failed read again; here a
        # failed read (no such tag, no remote) is the answer every time.
        p = mock.patch.object(version.time, "sleep", lambda s: None)
        p.start()
        self.addCleanup(p.stop)
        st = self.ws / ".state"
        st.mkdir()
        bugs.configure(write_json=lambda p, d: Path(p).write_text(__import__("json").dumps(d)), state=st)
        version.configure(workspace=self.ws, state=st, write_json=lambda *_a, **_k: None,
                          bugs_mod=bugs, changelog_mod=changelog)
        releasegaps.configure(version_mod=version, bugs_mod=bugs, changelog_mod=changelog)
        self.app = self.ws / "app"
        self.app.mkdir()
        self.git("init", "-q", "-b", "main")
        (self.app / "VERSION").write_text("1.1.0\n")
        (self.app / "app.py").write_text("def total(xs):\n    return sum(xs) + 1  # off by one here\n")
        (self.app / "CHANGELOG.md").write_text("# Changelog\n\n## 1.0.0: 2025-12-01\n\n### Added\n\n- Old (0001111)\n")
        self.commit("start")
        self.git("tag", "-a", "v1.0.0", "-m", "1.0.0")

    def git(self, *a):
        r = subprocess.run(["git", "-C", str(self.app), *a], capture_output=True, text=True,
                           env={**os.environ, **GIT_ENV}, check=True)
        return r.stdout.strip()

    def commit(self, msg):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", msg)
        return self.git("rev-parse", "--short=7", "HEAD")

    def log(self, text, cat):
        changelog.add(self.app, text, sha=self.git("rev-parse", "--short=7", "HEAD"), cat=cat)
        self.commit("changelog")

    def release(self, **k):
        return version.release("app", env=GIT_ENV, push=False, **k)

    def test_dev_takes_unreleased_and_tags_the_commit_after(self):
        self.log("A new thing", "Added")
        n = int(self.git("rev-list", "--count", "HEAD"))
        plan = version.release_plan("app", dev=True)
        self.assertEqual(plan["tag"], f"v1.1.0-dev.{n + 1}")
        r = self.release(dev=True)
        self.assertEqual(r.get("tag"), f"v1.1.0-dev.{n + 1}", r)
        self.assertTrue(r.get("section"))
        text = (self.app / "CHANGELOG.md").read_text()
        self.assertIn(f"## 1.1.0-dev.{n + 1}: ", text)
        self.assertNotIn("## Unreleased", text)
        self.assertEqual(self.git("rev-list", "-n", "1", "--abbrev-commit", "--abbrev=7", r["tag"]), r["sha"])

    def test_a_lines_own_stamp_is_kept_and_heads_is_resolved(self):
        # The cut cited the commit that introduced every line, over
        # the change a line named by hand; HEAD's stamp is still resolved.
        change = self.commit_file("a.py", "a = 1\n", "the change")
        self.git("commit", "-q", "--allow-empty", "-m", "between")
        changelog.add(self.app, f"Named by hand ({change})", cat="Fixed")
        self.commit("changelog by hand")
        self.log("Stamped with HEAD", "Added")
        intro = self.git("rev-parse", "--short=7", "HEAD")
        r = self.release(dev=True)
        text = (self.app / "CHANGELOG.md").read_text()
        self.assertIn(f"- Named by hand ({change})", text, r)
        self.assertIn(f"- Stamped with HEAD ({intro})", text)

    def test_a_line_committed_after_its_change_keeps_naming_the_change(self):
        # The change, then its line in a commit of the changelog's
        # alone, stamped with the change: the cut kept naming the line's
        # commit, the one after.
        change = self.commit_file("b.py", "b = 1\n", "the change")
        self.log("Said after its change", "Fixed")
        # And a line that lands with its change still names that commit.
        (self.app / "c.py").write_text("c = 1\n")
        changelog.add(self.app, "Said with its change", sha=self.git("rev-parse", "--short=7", "HEAD"), cat="Added")
        together = self.commit("change and line")
        self.release(dev=True)
        text = (self.app / "CHANGELOG.md").read_text()
        self.assertIn(f"- Said after its change ({change})", text)
        self.assertIn(f"- Said with its change ({together})", text)

    def test_a_line_carried_by_the_next_change_keeps_naming_its_own(self):
        # The change, its line logged after it, then another change
        # that carried the changelog with it: the cut renamed the line to
        # that next change, taking it for the line's own.
        first = self.commit_file("d.py", "d = 1\n", "the change")
        changelog.add(self.app, "Said after its change, carried by the next", sha=first, cat="Fixed")
        (self.app / "e.py").write_text("e = 1\n")
        nxt = self.commit("another change, with the changelog")
        self.release(dev=True)
        text = (self.app / "CHANGELOG.md").read_text()
        self.assertIn(f"- Said after its change, carried by the next ({first})", text)
        self.assertNotIn(f"({nxt})", text)

    def commit_file(self, name, body, msg):
        (self.app / name).write_text(body)
        return self.commit(msg)

    def test_any_name_numbered_by_the_commit(self):
        self.log("First", "Added")
        n = int(self.git("rev-list", "--count", "HEAD"))
        self.assertEqual(self.release(pre="rc").get("tag"), f"v1.1.0-rc.{n + 1}")
        self.log("Second", "Added")
        self.assertEqual(self.release(pre="beta").get("tag"), f"v1.1.0-beta.{n + 3}")
        self.assertIn("error", self.release(pre="Not ok"))

    def test_a_withdrawn_release_s_lines_go_out_with_the_next_under_its_number(self):
        # Its section stayed closed under the number taken back, so the
        # next release, cut under another, published notes that left out
        # everything the withdrawn one held.
        self.log("A new thing", "Added")
        first = self.release(dev=True)
        self.assertIn(f"## {first['target']}: ", (self.app / "CHANGELOG.md").read_text())
        # Withdrawn: the release and its tag taken back, here too.
        self.git("tag", "-d", first["tag"])
        self.commit_file("fix.py", "ok = True\n", "the fix the withdrawal was for")
        self.log("What was wrong is put right", "Fixed")
        n = int(self.git("rev-list", "--count", "HEAD"))
        self.assertEqual(version.release_plan("app", dev=True)["tag"], f"v1.1.0-dev.{n + 1}")
        r = self.release(dev=True)
        self.assertEqual((r.get("tag"), r.get("folded")), (f"v1.1.0-dev.{n + 1}", first["target"]), r)
        text = (self.app / "CHANGELOG.md").read_text()
        self.assertNotIn(f"## {first['target']}", text, "no section under the number that was taken back")
        mine = text.split(f"## 1.1.0-dev.{n + 1}: ", 1)[1].split("\n## ", 1)[0]
        self.assertIn("- A new thing", mine)
        self.assertIn("- What was wrong is put right", mine)
        self.assertEqual(self.git("status", "--porcelain"), "", "one commit, nothing left in the tree")
        # ...and with nothing logged since, the withdrawn section alone is the next one's.
        self.git("tag", "-d", r["tag"])
        self.commit_file("more.py", "more = 1\n", "more work")
        n = int(self.git("rev-list", "--count", "HEAD"))
        self.assertEqual(version.release_plan("app", dev=True)["tag"], f"v1.1.0-dev.{n + 1}")
        r2 = self.release(dev=True)
        self.assertEqual((r2.get("tag"), r2.get("folded")), (f"v1.1.0-dev.{n + 1}", r["target"]), r2)
        text = (self.app / "CHANGELOG.md").read_text()
        self.assertIn("- A new thing", text.split(f"## 1.1.0-dev.{n + 1}: ", 1)[1].split("\n## ", 1)[0])
        self.assertEqual(text.count("- A new thing"), 1)

    def test_a_section_a_tag_carries_or_this_commit_s_own_is_left_as_it_is(self):
        self.log("A new thing", "Added")
        first = self.release(dev=True)
        # Released, and work after it: the next release leaves the first's section alone.
        self.log("Another", "Added")
        r = self.release(dev=True)
        self.assertNotIn("folded", r)
        text = (self.app / "CHANGELOG.md").read_text()
        self.assertIn(f"## {first['target']}: ", text)
        self.assertEqual(version._untagged_pre("app"), "")
        # A section written for this very commit and not tagged yet, as a
        # rehearsal leaves it: tagged here, never folded.
        self.git("tag", "-d", r["tag"])
        self.assertEqual(version._untagged_pre("app"), r["target"])
        again = self.release(dev=True)
        self.assertEqual((again.get("tag"), again.get("section"), again.get("folded")), (r["tag"], None, None), again)
        self.assertIn(f"## {r['target']}: ", (self.app / "CHANGELOG.md").read_text())

    def test_no_lines_no_section_commit(self):
        n = int(self.git("rev-list", "--count", "HEAD"))
        r = self.release(dev=True)
        self.assertEqual(r.get("tag"), f"v1.1.0-dev.{n}")
        self.assertFalse(r.get("section"))

    def test_stable_gathers_the_pre_releases(self):
        self.log("A new thing", "Added")
        self.release(pre="beta")
        self.log("Another", "Changed")
        r = self.release()
        self.assertEqual(r.get("tag"), "v1.1.0", r)
        text = (self.app / "CHANGELOG.md").read_text()
        self.assertIn("## 1.1.0: ", text)
        self.assertNotIn("1.1.0-beta.1", text)
        self.assertIn("- A new thing", text)
        self.assertIn("- Another", text)

    def file_bug(self, title):
        stamp = version.render("app").get("forms", {}).get("semver")
        b = bugs.add("app", title, by="you", severity="low", seen_in=stamp)["bug"]
        return b["id"]

    def test_a_carried_bug_is_owed_a_line(self):
        n = self.file_bug("The total is off by one")
        self.release(pre="rc")
        (self.app / "app.py").write_text("def total(xs):\n    return sum(xs)\n")
        sha = self.commit(f"The total is right (B{n})")
        bugs.set_status("app", n, "fixed", "fixed")
        g = releasegaps.gaps("app")
        self.assertTrue(g["since"].startswith("v1.1.0-rc."), g)
        self.assertEqual([r["id"] for r in g["owed"]], [n])
        self.assertIn("error", version.release_plan("app", pre="rc"))
        changelog.add(self.app, "The total was off by one", sha=sha, cat="Fixed")
        self.commit("changelog")
        self.assertEqual(releasegaps.gaps("app")["owed"], [])
        self.assertNotIn("error", version.release_plan("app", pre="rc"))

    def test_the_plan_asks_what_the_git_host_owes(self):
        """What the host owes a tag's workflows is asked by the plan, which
        aerie version rehearse and a person's Allow both stand on, not met
        only at the tag."""
        wf = self.app / ".github" / "workflows"
        wf.mkdir(parents=True)
        (wf / "build.yml").write_text("on:\n  push:\n    tags: ['v*']\njobs:\n  b:\n    runs-on: x\n")
        self.commit("a tag's build")
        owed = [{"state": "owed", "what": "tag rule", "why": "no rule holds v* tags"}]
        p = mock.patch.object(version, "owes", lambda project, wants: owed if wants["tags"] else [])
        p.start()
        self.addCleanup(p.stop)
        self.assertIn("no rule holds v* tags", version.release_plan("app", dev=True).get("error", ""))
        owed = []
        self.assertNotIn("error", version.release_plan("app", dev=True))

    def test_an_answer_or_a_test_only_fix_owes_nothing(self):
        n = self.file_bug("The total is off by one")
        self.release(pre="rc")
        (self.app / "app.py").write_text("def total(xs):\n    return sum(xs)\n")
        self.commit(f"The total is right (B{n})")
        bugs.set_status("app", n, "fixed", "fixed")
        bugs.edit("app", n, notes="[06 Nov] Changelog: no line: nobody could reach it")
        self.assertEqual(releasegaps.gaps("app")["owed"], [])
        m = self.file_bug("A test is flaky")
        (self.app / "test").mkdir()
        (self.app / "test" / "t.py").write_text("ok = True\n")
        self.commit(f"The flaky test waits (B{m})")
        bugs.set_status("app", m, "fixed", "fixed")
        self.assertEqual(releasegaps.gaps("app")["owed"], [])

    def test_a_stamp_on_no_branch_reads_by_its_date(self):
        # A commit a history rewrite left on no branch resolves and is
        # in no tag's history; the bug closed weeks before is not owed.
        self.git("checkout", "-q", "-b", "gone")
        (self.app / "x.py").write_text("x = 1\n")
        lost = self.commit("on a branch that goes")
        self.git("checkout", "-q", "main")
        self.git("branch", "-q", "-D", "gone")
        n = bugs.add("app", "An old one", by="you", severity="low", seen_in=f"1.0.0-dev.1+{lost}")["bug"]["id"]
        bugs.set_status("app", n, "fixed", "fixed")
        with bugs._lock:
            d = bugs.load()
            b = next(x for x in d["projects"]["app"] if x["id"] == n)
            b["fixed_in"], b["closed_at"] = f"1.0.0-dev.1+{lost}", 1000
            bugs.save(d)
        self.release(pre="rc")
        self.assertEqual(releasegaps.gaps("app")["owed"], [])

    def test_a_bug_born_after_the_release_owes_nothing(self):
        self.release(pre="rc")
        (self.app / "new.py").write_text("x = 1\n")
        self.commit("new code")
        n = self.file_bug("The new code is wrong")
        (self.app / "new.py").write_text("x = 2\n")
        self.commit(f"The new code is right (B{n})")
        bugs.set_status("app", n, "fixed", "fixed")
        self.assertEqual(releasegaps.gaps("app")["owed"], [])

    def test_a_long_tracker_asks_git_no_more(self):
        # Hundreds of bugs fixed before the release: the walk reads history
        # once, not once a bug (it ran for minutes on a slow tree).
        for i in range(40):
            n = self.file_bug(f"Old bug {i}")
            bugs.set_status("app", n, "fixed", "fixed")
        self.release(pre="rc")
        asked = []
        run = subprocess.run

        def counted(cmd, *a, **k):
            asked.append(cmd)
            return run(cmd, *a, **k)
        with mock.patch.object(subprocess, "run", counted):
            self.assertEqual(releasegaps.gaps("app")["owed"], [])
        self.assertLess(len(asked), 12, [c[3:5] for c in asked])

    def test_a_bug_another_s_number_starts_is_not_named_by_it(self):
        a = self.file_bug("The total is off by one")
        self.release(pre="rc")
        (self.app / "app.py").write_text("def total(xs):\n    return sum(xs)\n")
        sha = self.commit(f"Two lines\n\nThe total is right: B{a}\nand B{a}7 is another")
        bugs.set_status("app", a, "fixed", "fixed")
        b = next(x for x in bugs.load()["projects"]["app"] if x["id"] == a)
        self.assertEqual(releasegaps.fix_commits("app", b, releasegaps.last_release("app")), [sha])
        self.assertEqual(releasegaps.fix_commits("app", {**b, "id": int(f"{a}7"), "fixed_in": "", "commits": []},
                                                 releasegaps.last_release("app")), [sha])
        self.assertEqual(releasegaps.fix_commits("app", {**b, "id": int(f"{a}9"), "fixed_in": "", "commits": []},
                                                 releasegaps.last_release("app")), [])



class Rehearsed(unittest.TestCase):
    """A rehearsal is of the commit the release tags: the
    changelog's section is rolled before it, in a commit of its own, and the
    release then tags that commit with nothing left to roll. PreRelease's
    scratch repository, without its tests."""
    setUp = PreRelease.setUp
    git, commit, log, release, commit_file = PreRelease.git, PreRelease.commit, PreRelease.log, PreRelease.release, PreRelease.commit_file

    def test_the_section_is_rolled_before_and_the_release_tags_the_commit_rehearsed(self):
        self.log("A new thing", "Added")
        n = int(self.git("rev-list", "--count", "HEAD"))
        r = version.rehearsal_section("app", env=GIT_ENV)
        self.assertEqual(r.get("rolled"), f"1.1.0-dev.{n + 1}", r)
        rehearsed = self.git("rev-parse", "--short=7", "HEAD")
        self.assertEqual(r["commit"], rehearsed)
        self.assertIn(f"## 1.1.0-dev.{n + 1}: ", (self.app / "CHANGELOG.md").read_text())
        # Asked again on that commit: nothing to roll.
        self.assertEqual(version.rehearsal_section("app", env=GIT_ENV), {})
        rel = self.release(dev=True)
        self.assertEqual((rel.get("tag"), rel.get("sha"), rel.get("section")), (f"v1.1.0-dev.{n + 1}", rehearsed, None), rel)
        # Released: the next rehearsal with nothing new rolls nothing.
        self.assertEqual(version.rehearsal_section("app", env=GIT_ENV), {})

    def test_a_section_no_tag_carries_is_folded_into_the_next(self):
        # A rehearsal that went red, a fix and its line after it: the next
        # rehearsal's section says both, under the commit it is cut from.
        self.log("A new thing", "Added")
        first = version.rehearsal_section("app", env=GIT_ENV)["rolled"]
        self.commit_file("fix.py", "x = 1\n", "the fix")
        self.log("The fix", "Fixed")
        r = version.rehearsal_section("app", env=GIT_ENV)
        n = int(self.git("rev-list", "--count", "HEAD"))
        self.assertEqual((r.get("rolled"), r.get("folded")), (f"1.1.0-dev.{n}", first), r)
        text = (self.app / "CHANGELOG.md").read_text()
        self.assertNotIn(f"## {first}:", text)
        self.assertIn("- A new thing", text.split(f"## 1.1.0-dev.{n}: ")[1])
        self.assertIn("- The fix", text.split(f"## 1.1.0-dev.{n}: ")[1])
        self.assertNotIn("## Unreleased", text)
        # ...and commits with no line after a roll move the section to the newest commit too.
        self.git("commit", "-q", "--allow-empty", "-m", "nothing to say")
        r = version.rehearsal_section("app", env=GIT_ENV)
        self.assertEqual(r.get("rolled"), f"1.1.0-dev.{n + 2}", r)

    def test_a_fixed_line_owed_is_refused_before_anything_is_rolled(self):
        self.log("A new thing", "Added")
        with mock.patch.object(version, "_gaps_check", lambda project, comp="": ("v1.0.0 carried a bug fixed since, with no Fixed line", "")):
            r = version.rehearsal_section("app", env=GIT_ENV)
        self.assertIn("no Fixed line", r.get("error", ""))
        self.assertIn("## Unreleased", (self.app / "CHANGELOG.md").read_text())

    def test_a_tree_that_rehearses_tags_only_a_commit_a_rehearsal_passed_on(self):
        # The release asks the forge whether a run of the
        # rehearsal passed on the very commit it would tag.
        (self.app / ".github" / "workflows").mkdir(parents=True)
        self.commit_file(".github/workflows/release-rehearsal.yml", "name: release rehearsal\n", "the rehearsal")
        self.log("A new thing", "Added")
        asked = []
        # A workflow by that name holds nothing by itself: the repository
        # says it rehearses, and with which (.aerie/release.json).
        with mock.patch.object(version, "rehearsed", lambda project, sha, wf="": asked.append(sha) or False):
            self.assertEqual(version.unrehearsed("app", "", "abc1234", False), "")
            self.assertEqual(asked, [])
        (self.app / ".aerie").mkdir(exist_ok=True)
        self.commit_file(".aerie/release.json", '{"rehearsal": ".github/workflows/release-rehearsal.yml"}\n', "it rehearses its releases")
        with mock.patch.object(version, "rehearsed", lambda project, sha, wf="": asked.append(sha) or (wf != "release-rehearsal.yml" and "asked of another workflow") or False):
            # Lines no section holds: the release would tag a commit of its own, which nobody rehearsed.
            r = self.release(dev=True)
            self.assertIn("no section holds yet", r.get("error", ""), r)
            self.assertEqual(asked, [])
            version.rehearsal_section("app", env=GIT_ENV)
            here = self.git("rev-parse", "HEAD")
            r = self.release(dev=True)
            self.assertIn(f"no release rehearsal has passed on {here[:7]}", r.get("error", ""), r)
            self.assertEqual(asked, [here])
        with mock.patch.object(version, "rehearsed", lambda project, sha, wf="": "the host answered 502 to the rehearsal's runs"):
            self.assertIn("could not be read (the host answered 502", self.release(dev=True).get("error", ""))
        with mock.patch.object(version, "rehearsed", lambda project, sha, wf="": True):
            r = self.release(dev=True)
        self.assertTrue(r.get("ok") and r.get("sha") == here[:7], r)

    def test_a_tree_with_no_rehearsal_is_not_asked(self):
        self.log("A new thing", "Added")
        with mock.patch.object(version, "rehearsed", lambda project, sha, wf="": self.fail("asked")):
            self.assertTrue(self.release(dev=True).get("ok"))


if __name__ == "__main__":
    unittest.main()
