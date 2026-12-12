"""A newer release for a bare-metal install (releasecheck.py):
the newest published release read, said as newer than the build running
only when it is, on the bell only on a bare-metal install, and nothing of
it on a container install."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import apps  # noqa: E402
import releasecheck  # noqa: E402


class ReleaseCheck(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.addCleanup(lambda: None)
        rows = [{"tag_name": "v0.9.1", "draft": True, "html_url": "x"},
                # A dev build's tag on a release marked stable: the tag is
                # what says which release it is, so no stable release.
                {"tag_name": "v1.0.0-dev.1", "prerelease": False},
                {"tag_name": "v0.9.0", "html_url": "https://example/v0.9.0"},
                {"tag_name": "v0.8.2"}, {"tag_name": "junk"},
                {"tag_name": "v0.9.1-dev.4500", "prerelease": True, "html_url": "https://example/dev4500"},
                {"tag_name": "v0.9.1-dev.4400", "prerelease": True},
                {"tag_name": "v0.9.2-dev.9", "draft": True, "prerelease": True}]
        path = os.path.join(d, "releases.json")
        with open(path, "w") as f:
            json.dump(rows, f)
        self.was = releasecheck.RELEASES_URL
        releasecheck.RELEASES_URL = "file://" + path
        self.addCleanup(setattr, releasecheck, "RELEASES_URL", self.was)
        # What the check keeps is the module's, shared with any test that ran
        # before in this process: set to nothing before, as after.
        clear = lambda: releasecheck._latest.update(version="", tag="", at=0, error="", url="",  # noqa: E731
                                                    dev={"version": "", "tag": "", "url": ""})
        clear()
        self.addCleanup(clear)

    def test_the_newest_published_release_and_whether_it_is_newer(self):
        releasecheck.configure(version=lambda: "0.8.2", bare_metal=lambda: True)
        got = releasecheck.check()
        self.assertEqual((got["version"], got["tag"], got["error"]), ("0.9.0", "v0.9.0", ""),
                         "a draft and a dev build's tag marked stable are passed over")
        self.assertEqual(releasecheck.newer(), "0.9.0")
        self.assertEqual(releasecheck.attention("n_own")[0]["key"], "release:0.9.0")
        self.assertEqual(releasecheck.status()["newer"], "0.9.0")
        # Up to date, or ahead (a dev build of the next version): nothing.
        releasecheck.configure(version=lambda: "0.9.0", bare_metal=lambda: True)
        self.assertEqual(releasecheck.newer(), "")
        self.assertEqual(releasecheck.attention("n_own"), [])
        releasecheck.configure(version=lambda: "0.9.1-dev.12+abc", bare_metal=lambda: True)
        self.assertEqual(releasecheck.newer(), "", "a dev build past the release is not behind it")
        # A dev build heading for the release stands below it on the
        # normal channel too, so one that picked Releases again moves to it.
        releasecheck.configure(version=lambda: "0.9.0-dev.4400+abc", bare_metal=lambda: True, channel=lambda: "normal")
        self.assertEqual(releasecheck.newer(), "0.9.0", "a dev build moves to the release it was heading for")
        # A container install: nothing drawn, whatever the release.
        releasecheck.configure(version=lambda: "0.8.2", bare_metal=lambda: False)
        self.assertEqual((releasecheck.status(), releasecheck.attention("n_own")), ({}, []))

    def test_a_stable_release_behind_a_page_of_dev_builds_is_still_found(self):
        d = tempfile.mkdtemp()
        rows = [{"tag_name": f"v1.1.0-dev.{9000 - n}", "prerelease": True} for n in range(releasecheck.PAGE)]
        with open(os.path.join(d, "releases.json"), "w") as f:
            json.dump(rows, f)
        with open(os.path.join(d, "latest.json"), "w") as f:
            json.dump({"tag_name": "v1.0.3", "html_url": "https://example/v1.0.3"}, f)
        releasecheck.RELEASES_URL = "file://" + os.path.join(d, "releases.json")
        releasecheck.configure(version=lambda: "1.0.0", bare_metal=lambda: True, channel=lambda: "normal")
        self.assertEqual(releasecheck.latest_asked(), (), "a stand-in is one file: nothing else is asked")
        self.assertIn("no published release", releasecheck.check()["error"])
        with mock.patch.object(releasecheck, "latest_asked", lambda direct=False: ("file://" + os.path.join(d, "latest.json"),)):
            got = releasecheck.check()
            self.assertEqual((got["version"], got["url"], got["error"]), ("1.0.3", "https://example/v1.0.3", ""))
            self.assertEqual(got["dev"]["version"], "1.1.0-dev.9000", "and the dev channel's newest is the page's, as before")
            # What answers there is read as any row: a pre-release's tag is no stable release.
            with open(os.path.join(d, "latest.json"), "w") as f:
                json.dump({"tag_name": "v1.1.0-rc.3"}, f)
            self.assertIn("no published release", releasecheck.check()["error"])
        # A page that is not full is the whole list: nothing more is asked.
        with open(os.path.join(d, "releases.json"), "w") as f:
            json.dump(rows[:5], f)
        with mock.patch.object(releasecheck, "latest_asked", lambda direct=False: (_ for _ in ()).throw(AssertionError("asked"))):
            self.assertIn("no published release", releasecheck.check()["error"])
        # On the default addresses it is the site's and then the far one, and the far one alone with a token.
        with mock.patch.object(releasecheck, "RELEASES_URL", releasecheck.RELEASES_FAR):
            self.assertEqual(releasecheck.latest_asked(), releasecheck.addresses.RELEASE_LATEST)
            self.assertEqual(releasecheck.latest_asked(direct=True), releasecheck.addresses.RELEASE_LATEST[1:])

    def test_a_registry_that_does_not_answer_is_said(self):
        releasecheck.RELEASES_URL = "file:///nonexistent/releases.json"
        releasecheck.configure(version=lambda: "0.8.2", bare_metal=lambda: True, channel=lambda: "normal", debug=lambda: False)
        got = releasecheck.check()
        # One plain sentence: the library's own reason is the log's.
        self.assertEqual(got["error"], "the releases did not answer")
        self.assertEqual(releasecheck.newer(), "")

    def test_the_status_names_the_page_of_the_release_on_offer(self):
        releasecheck.configure(version=lambda: "0.8.2", bare_metal=lambda: True, channel=lambda: "normal")
        releasecheck._latest.update(version="0.9.0", tag="v0.9.0", url="https://example/v0.9.0",
                                    dev={"version": "0.9.1-dev.4500", "tag": "v0.9.1-dev.4500", "url": "https://example/dev4500"})
        st = releasecheck.status()
        self.assertEqual((st["newer"], st["newer_url"]), ("0.9.0", "https://example/v0.9.0"))
        releasecheck.configure(version=lambda: "0.8.2", bare_metal=lambda: True, channel=lambda: "dev")
        st = releasecheck.status()
        self.assertEqual((st["newer"], st["newer_url"]), ("0.9.1-dev.4500", "https://example/dev4500"))
        # Nothing on offer, or an address that is no https page: no link.
        releasecheck.configure(version=lambda: "0.9.5", bare_metal=lambda: True, channel=lambda: "normal")
        self.assertEqual(releasecheck.status()["newer_url"], "")
        releasecheck.configure(version=lambda: "0.8.2", bare_metal=lambda: True, channel=lambda: "normal")
        releasecheck._latest.update(url="javascript:alert(1)")
        self.assertEqual(releasecheck.status()["newer_url"], "")

    def test_the_stable_channel_goes_by_the_tag_whatever_the_flag_beside_it_says(self):
        # The flag is the git host's, and whoever can edit a release flips
        # it: a dev build marked stable is no stable release, and a stable
        # release is one whether or not it is marked a pre-release. Who may
        # have signed its files follows the same reading of the tag.
        rows = [{"tag_name": "v1.1.0-dev.7", "prerelease": False, "html_url": "x"},
                {"tag_name": "v1.1.0-rc.8", "prerelease": False},
                {"tag_name": "v1.0.1", "prerelease": True, "html_url": "https://example/v1.0.1"},
                {"tag_name": "v1.0.0", "prerelease": False}]
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "releases.json"), "w") as f:
            json.dump(rows, f)
        releasecheck.RELEASES_URL = "file://" + os.path.join(d, "releases.json")
        releasecheck.configure(version=lambda: "1.0.0", bare_metal=lambda: True, channel=lambda: "normal")
        got = releasecheck.check()
        self.assertEqual((got["version"], got["tag"], got["url"]), ("1.0.1", "v1.0.1", "https://example/v1.0.1"))
        self.assertEqual(releasecheck.newer(), "1.0.1", "never 1.1.0-dev.7 or 1.1.0-rc.8, marked stable as they are")
        self.assertEqual(got["dev"]["version"], "", "the dev channel takes a pre-release's tag marked as one, as before")
        for tag, kind in (("v1.0.1", "stable"), ("v1.1.0-dev.7", "pre"), ("v1.1.0-rc.8", "pre"), ("1.0.1", ""), ("junk", "")):
            self.assertEqual(releasecheck.tag_kind(tag), kind, tag)

    def test_a_named_release_line_is_followed_on_both_channels(self):
        # A stick written with AERIE_RELEASE_LINE=0.9 is offered 0.9's releases
        # and dev builds alone, never 0.10's; no line, or none that reads as
        # one, follows every release.
        rows = [{"tag_name": "v0.10.0", "html_url": "https://example/v0.10.0"},
                {"tag_name": "v0.10.1-dev.20", "prerelease": True},
                {"tag_name": "v0.9.3", "html_url": "https://example/v0.9.3"},
                {"tag_name": "v0.9.4-dev.12", "prerelease": True}]
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "releases.json"), "w") as f:
            json.dump(rows, f)
        releasecheck.RELEASES_URL = "file://" + os.path.join(d, "releases.json")
        for named, stable, dev in (("0.9", "0.9.3", "0.9.4-dev.12"), ("v0.10", "0.10.0", "0.10.1-dev.20"),
                                   ("", "0.10.0", "0.10.1-dev.20"), ("junk", "0.10.0", "0.10.1-dev.20")):
            with mock.patch.dict(os.environ, {"AERIE_RELEASE_LINE": named}):
                releasecheck.configure(version=lambda: "0.9.2", bare_metal=lambda: True, channel=lambda: "normal")
                got = releasecheck.check()
                self.assertEqual((got["version"], got["dev"]["version"]), (stable, dev), named)
                self.assertEqual(releasecheck.newer(), stable, named)
                releasecheck.configure(version=lambda: "0.9.2", bare_metal=lambda: True, channel=lambda: "dev")
                self.assertEqual(releasecheck.newer(), dev, named)
        # A line is the environment's, the same for the life of the process:
        # the record is new as a start's.
        releasecheck._latest.update(version="", tag="", at=0, error="", url="", dev={"version": "", "tag": "", "url": ""})
        with mock.patch.dict(os.environ, {"AERIE_RELEASE_LINE": "0.8"}):
            releasecheck.configure(version=lambda: "0.9.2", bare_metal=lambda: True, channel=lambda: "normal")
            got = releasecheck.check()
            self.assertEqual(got["error"], "no published release on the 0.8 line")
            self.assertEqual(releasecheck.newer(), "")


    def test_the_dev_channel_takes_pre_releases_and_debug_mode_picks_any(self):
        # The normal channel passes a pre-release over; the dev
        # channel takes the newest dev build's and ranks it against the releases.
        releasecheck.configure(version=lambda: "0.9.0", bare_metal=lambda: True, channel=lambda: "dev")
        got = releasecheck.check()
        self.assertEqual((got["version"], got["dev"]["version"], got["dev"]["tag"]), ("0.9.0", "0.9.1-dev.4500", "v0.9.1-dev.4500"),
                         "the newest pre-release whose tag is a dev build's, never a draft")
        self.assertEqual(releasecheck.newer(), "0.9.1-dev.4500", "on the dev channel a release moves to the dev build past it")
        self.assertEqual(releasecheck.status()["channel"], "dev")
        releasecheck.configure(version=lambda: "0.9.1-dev.4450+abc1234", bare_metal=lambda: True, channel=lambda: "dev", debug=lambda: True)
        self.assertEqual(releasecheck.newer(), "0.9.1-dev.4500", "a dev build moves to a later dev build")
        releasecheck.configure(version=lambda: "0.9.1-dev.4600+abc1234", bare_metal=lambda: True, channel=lambda: "dev", debug=lambda: True)
        self.assertEqual(releasecheck.newer(), "", "...and not to an earlier one")
        releasecheck.configure(version=lambda: "0.9.1-dev.4600+abc1234", bare_metal=lambda: True, channel=lambda: "normal", debug=lambda: True)
        self.assertEqual(releasecheck.newer(), "", "the normal channel never offers a dev build")
        releasecheck.configure(version=lambda: "0.9.0", bare_metal=lambda: True, channel=lambda: "dev")
        self.assertEqual(releasecheck.status()["pick"], [], "only debug mode picks a version")
        releasecheck.configure(version=lambda: "0.9.0", bare_metal=lambda: True, channel=lambda: "dev", debug=lambda: True)
        tags = [v["tag"] for v in releasecheck.status()["pick"]]
        self.assertIn("v0.9.1-dev.4500", tags)
        self.assertEqual(tags, sorted(tags, key=lambda t: releasecheck.rank(t.lstrip("v")), reverse=True), "newest first")
        self.assertEqual(releasecheck.rank("0.9.0"), (0, 9, 0, 10 ** 9))
        self.assertEqual(releasecheck.rank("v0.9.0-dev.12+abcdef0"), (0, 9, 0, 12))
        # Any name is a pre-release on the dev channel, ordered by the
        # commit's ordinal it carries, whatever it is called.
        self.assertEqual(releasecheck.rank("v0.9.0-rc.14"), (0, 9, 0, 14))
        self.assertGreater(releasecheck.rank("0.9.0-rc.14"), releasecheck.rank("0.9.0-dev.13"))
        self.assertLess(releasecheck.rank("0.9.0-rc.14"), releasecheck.rank("0.9.0"))
        self.assertIsNone(releasecheck.rank("0.9.0-RC 1"))


@unittest.skipUnless(shutil.which("ssh-keygen"), "no ssh-keygen here")
class NoReleaseYet(unittest.TestCase):
    """A list with dev builds and no release: said on the normal channel, and
    no fault on the dev channel, which has its own newest to say."""

    def setUp(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "releases.json")
        with open(path, "w") as f:
            json.dump([{"tag_name": "v0.9.0-dev.6645", "prerelease": True}, {"tag_name": "v0.9.0-dev.6168", "prerelease": True}], f)
        was = (releasecheck.RELEASES_URL, dict(releasecheck._latest))
        releasecheck.RELEASES_URL = "file://" + path
        self.addCleanup(lambda: (setattr(releasecheck, "RELEASES_URL", was[0]), releasecheck._latest.update(was[1])))

    def test_the_dev_channel_names_its_newest_without_a_fault(self):
        releasecheck.configure(version=lambda: "0.9.0-dev.6168+5fac1b7", bare_metal=lambda: True, channel=lambda: "dev")
        releasecheck.check()
        st = releasecheck.status()
        self.assertEqual((st["newer"], st["dev_latest"], st["error"]), ("0.9.0-dev.6645", "0.9.0-dev.6645", ""))

    def test_the_normal_channel_says_there_is_no_release(self):
        releasecheck.configure(version=lambda: "0.9.0-dev.6168+5fac1b7", bare_metal=lambda: True, channel=lambda: "normal")
        releasecheck.check()
        st = releasecheck.status()
        self.assertEqual((st["newer"], st["error"]), ("", "no published release"))


class AsksAfterAStart(unittest.TestCase):
    """The loop asks on its cadence, and once after a start whatever the
    stamp says, since the answer is in memory alone; never while it is off."""

    def setUp(self):
        import checks
        self.checks = checks
        was = (checks.every, checks.stamped, dict(releasecheck._latest))
        self.addCleanup(lambda: (setattr(checks, "every", was[0]), setattr(checks, "stamped", was[1]),
                                 releasecheck._latest.update(was[2])))
        checks.stamped = lambda kind: int(time.time())      # checked a moment before the restart

    def test_a_start_asks_once_though_the_last_check_was_a_moment_ago(self):
        self.checks.every = lambda kind: 7 * 86400
        releasecheck._latest.update(at=0)
        self.assertTrue(releasecheck.wants_check())
        releasecheck._latest.update(at=int(time.time()))
        self.assertFalse(releasecheck.wants_check())

    def test_a_check_that_is_off_is_never_asked_by_itself(self):
        self.checks.every = lambda kind: None
        releasecheck._latest.update(at=0)
        self.assertFalse(releasecheck.wants_check())


class TheUpdateWindow(unittest.TestCase):
    """The window marks a release tried once its job is queued, never
    before: a try that was refused or raised is made again, twice a day at
    most, and a slot written and waiting for its restart is left alone."""
    def setUp(self):
        self.answers = []
        self.asked = []
        self.waiting = [False]
        releasecheck._latest.update(version="0.9.5", tag="v0.9.5")
        self.addCleanup(lambda: releasecheck._latest.update(version="", tag=""))
        self.addCleanup(lambda: releasecheck._applied.update(version="", day="", tries=0, queued=False))
        self.addCleanup(releasecheck.configure, version=lambda: "", bare_metal=lambda: False, window=lambda: ("", 4),
                        apply=lambda v: None, waiting=lambda: False)
        releasecheck._applied.update(version="", day="", tries=0, queued=False)

        def apply(v):
            self.asked.append(v)
            r = self.answers.pop(0) if self.answers else {"job": "j1"}
            if isinstance(r, Exception):
                raise r
            return r
        releasecheck.configure(version=lambda: "0.9.0", bare_metal=lambda: True, window=lambda: ("daily", 4), apply=apply,
                               waiting=lambda: self.waiting[0])
        self.at = time.mktime(time.localtime()[:3] + (4, 5, 0, 0, 0, -1))

    def test_a_refused_try_is_made_again_in_the_same_window(self):
        self.answers[:] = [{"error": "the node does not answer"}]
        self.assertEqual(releasecheck.window_pass(self.at), "", "refused: nothing was queued")
        self.assertEqual(releasecheck.window_pass(self.at + 600), "0.9.5", "the next look tries again")
        self.assertEqual(releasecheck.window_pass(self.at + 1200), "", "queued once")
        self.assertEqual(self.asked, ["0.9.5", "0.9.5"])

    def test_a_try_that_raised_counts_as_refused(self):
        self.answers[:] = [OSError("no route")]
        self.assertEqual(releasecheck.window_pass(self.at), "")
        self.assertEqual(releasecheck.window_pass(self.at + 600), "0.9.5")

    def test_a_lasting_refusal_is_asked_twice_a_day_and_again_the_next_day(self):
        self.answers[:] = [{"error": "no"}] * 5
        for n in range(5):
            self.assertEqual(releasecheck.window_pass(self.at + 600 * n), "")
        self.assertEqual(len(self.asked), releasecheck.TRIES)
        self.assertEqual(releasecheck.window_pass(self.at + 86400), "")
        self.assertEqual(len(self.asked), releasecheck.TRIES + 1, "the next window day tries again")

    def test_a_queued_release_still_not_running_is_tried_the_next_window_day(self):
        self.assertEqual(releasecheck.window_pass(self.at), "0.9.5")
        self.assertEqual(releasecheck.window_pass(self.at + 600), "")
        self.assertEqual(releasecheck.window_pass(self.at + 86400), "0.9.5", "its job did not bring it up")

    def test_a_slot_written_and_waiting_for_its_restart_is_not_written_again(self):
        self.waiting[0] = True
        self.assertEqual(releasecheck.window_pass(self.at), "")
        self.assertEqual(self.asked, [])
        self.waiting[0] = False
        self.assertEqual(releasecheck.window_pass(self.at + 600), "0.9.5")

    def test_what_counts_as_queued(self):
        self.assertTrue(releasecheck.queued({"job": "j"}))
        self.assertTrue(releasecheck.queued({"ok": True, "fetching": True}))
        self.assertTrue(releasecheck.queued(None))
        self.assertFalse(releasecheck.queued({"error": "x"}))
        self.assertFalse(releasecheck.queued(False))


class WentBack(unittest.TestCase):
    """An update this install took and went back from is said: one bell
    row and one line of the status, naming the release that did not come
    up and the build running, and the same release is not offered beside
    it, nor tried again by the window."""
    def setUp(self):
        self.went, self.fell, self.tried, self.version = ("", ""), "", "", "0.9.4"
        releasecheck._latest.update(version="0.9.5", tag="v0.9.5")
        self.addCleanup(lambda: releasecheck._latest.update(version="", tag=""))
        self.addCleanup(lambda: releasecheck._applied.update(version="", day="", tries=0, queued=False))
        self.addCleanup(releasecheck.configure, version=lambda: "", bare_metal=lambda: False, window=lambda: ("", 4),
                        apply=lambda v: None, went_back=lambda: ("", ""), fell_back=lambda: "", tried=lambda: "")
        releasecheck._applied.update(version="", day="", tries=0, queued=False)
        self.applied = []
        releasecheck.configure(version=lambda: self.version, bare_metal=lambda: True, window=lambda: ("daily", 4),
                               apply=self.applied.append, went_back=lambda: self.went, fell_back=lambda: self.fell,
                               tried=lambda: self.tried)

    def test_nothing_went_back(self):
        self.assertEqual(releasecheck.went_back(), {})
        self.assertEqual([r["kind"] for r in releasecheck.attention("n_own")], ["release"])
        st = releasecheck.status()
        self.assertEqual((st["went_back"], st["newer_went_back"]), ({}, False))

    def test_a_bare_metal_update_that_went_back(self):
        self.went = ("0.9.5", "0.9.5 1765400000")
        got = releasecheck.went_back()
        self.assertEqual(got["version"], "0.9.5")
        self.assertEqual(got["said"], "0.9.5 did not come up, so this install is back on 0.9.4")
        self.assertEqual(got["key"], "update-back:0.9.5@1765400000")
        self.assertNotIn(" ", got["key"], "a dismissal's keys are told apart by a space")
        rows = releasecheck.attention("n_own")
        self.assertEqual([r["kind"] for r in rows], ["update-back"], "the release it went back from is not offered beside it")
        self.assertEqual((rows[0]["version"], rows[0]["on"], rows[0]["id"]), ("0.9.5", "0.9.4", "n_own"))
        st = releasecheck.status()
        self.assertEqual(st["newer"], "0.9.5")
        self.assertTrue(st["newer_went_back"])
        self.assertEqual(st["went_back"], {"version": "0.9.5", "on": "0.9.4", "said": got["said"]})
        # The window leaves it to a person.
        at = time.mktime(time.localtime()[:3] + (4, 5, 0, 0, 0, -1))
        self.assertEqual(releasecheck.window_pass(at), "")
        self.assertEqual(self.applied, [])

    def test_a_later_release_is_offered_beside_the_one_that_went_back(self):
        self.went = ("0.9.5", "0.9.5 1765400000")
        releasecheck._latest.update(version="0.9.6", tag="v0.9.6")
        self.assertEqual([r["kind"] for r in releasecheck.attention("n_own")], ["update-back", "release"])
        self.assertFalse(releasecheck.status()["newer_went_back"])
        at = time.mktime(time.localtime()[:3] + (4, 5, 0, 0, 0, -1))
        self.assertEqual(releasecheck.window_pass(at), "0.9.6")

    def test_it_ends_when_a_build_at_or_past_that_release_runs(self):
        self.went = ("0.9.5", "0.9.5 1765400000")
        self.version = "0.9.5"
        self.assertEqual(releasecheck.went_back(), {})
        self.assertEqual(releasecheck.attention("n_own"), [])
        self.version = "0.9.6-dev.7100+abc1234"
        self.assertEqual(releasecheck.went_back(), {})

    def test_an_image_that_fell_back_names_the_release_its_update_asked_for(self):
        self.fell = "the slot written by the last update did not come up healthy twice, so this boot is back on slot a as it was"
        self.tried = "0.9.5"
        got = releasecheck.went_back()
        self.assertEqual((got["version"], got["said"]), ("0.9.5", "0.9.5 did not come up, so this install is back on 0.9.4"))
        self.assertEqual([r["kind"] for r in releasecheck.attention("n_own")], ["update-back"])
        # Nothing names the release (an update from a folder, a job long gone):
        # said without it, and whatever is on offer counts as tried.
        self.tried = ""
        got = releasecheck.went_back()
        self.assertEqual((got["version"], got["said"]), ("", "The last update did not come up, so this install is back on 0.9.4"))
        self.assertTrue(releasecheck.status()["newer_went_back"])
        self.tried = "0.9.3"
        self.assertEqual(releasecheck.went_back()["version"], "", "a release older than the build running is not the one")

    def test_a_container_install_says_nothing(self):
        self.went = ("0.9.5", "0.9.5 1765400000")
        releasecheck.configure(version=lambda: "0.9.4", bare_metal=lambda: False)
        self.assertEqual(releasecheck.went_back(), {})
        self.assertEqual(releasecheck.attention("n_own"), [])


class Checkable(unittest.TestCase):
    """An install is offered only a release it holds a signer for: where
    the newest is one it cannot check, the newest it can is offered in its
    place and the other is named beside it."""
    DEV = 'aerieos-dev namespaces="aerieos-dev" ssh-ed25519 AAAA'
    STABLE = 'aerieos-release namespaces="aerieos-release" ssh-ed25519 BBBB aerieos-release'

    def setUp(self):
        self.keys, self.channel, self.version = [self.DEV], "normal", "0.9.0-dev.7000+abc1234"
        releasecheck._latest.update(version="1.0.0", tag="v1.0.0", dev={"version": "1.0.0-dev.7100", "tag": "v1.0.0-dev.7100", "url": ""})
        self.addCleanup(lambda: releasecheck._latest.update(version="", tag="", dev={"version": "", "tag": "", "url": ""}))
        self.addCleanup(setattr, releasecheck, "_signers", lambda: None)
        self.addCleanup(releasecheck.configure, version=lambda: "", bare_metal=lambda: False)
        releasecheck.configure(version=lambda: self.version, bare_metal=lambda: True, channel=lambda: self.channel,
                               signers=lambda: self.keys)

    def test_which_releases_a_set_of_signers_can_check(self):
        self.assertTrue(releasecheck.checkable("1.0.0-dev.7100"))
        self.assertTrue(releasecheck.checkable("v1.0.0-rc.7200"))
        self.assertFalse(releasecheck.checkable("1.0.0"), "a stable release takes a stable signer alone")
        self.assertFalse(releasecheck.checkable("junk"))
        self.keys = [self.DEV, self.STABLE]
        self.assertTrue(releasecheck.checkable("1.0.0"))
        self.keys = [self.STABLE]
        self.assertTrue(releasecheck.checkable("1.0.0-dev.7100"), "a pre-release takes either")
        self.keys = []
        self.assertFalse(releasecheck.checkable("1.0.0-dev.7100"), "no signer, nothing to check with")
        releasecheck._signers = lambda: None
        self.assertTrue(releasecheck.checkable("1.0.0"), "nothing says which signers: nothing is held back")

    def test_a_stable_release_it_cannot_check_gives_way_to_the_newest_it_can(self):
        for self.channel in ("normal", "dev"):
            self.assertEqual(releasecheck.offer(), ("1.0.0-dev.7100", "1.0.0"), self.channel)
            self.assertEqual(releasecheck.newer(), "1.0.0-dev.7100")
            st = releasecheck.status()
            self.assertEqual((st["newer"], st["uncheckable"]), ("1.0.0-dev.7100", "1.0.0"))
            row = releasecheck.attention("n_own")[0]
            self.assertEqual((row["to"], row["then"], row["key"]), ("1.0.0-dev.7100", "1.0.0", "release:1.0.0-dev.7100"))

    def test_with_nothing_it_can_check_nothing_is_offered_and_the_release_is_named(self):
        self.version = "1.0.0-dev.7100"
        self.assertEqual(releasecheck.offer(), ("", "1.0.0"))
        self.assertEqual(releasecheck.attention("n_own"), [])
        st = releasecheck.status()
        self.assertEqual((st["newer"], st["uncheckable"]), ("", "1.0.0"))

    def test_an_install_that_holds_the_signer_is_offered_the_release(self):
        self.keys = [self.DEV, self.STABLE]
        self.assertEqual(releasecheck.offer(), ("1.0.0", ""))
        st = releasecheck.status()
        self.assertEqual((st["newer"], st["uncheckable"]), ("1.0.0", ""))
        self.assertNotIn("then", releasecheck.attention("n_own")[0])

    def test_the_window_takes_the_one_it_can_check(self):
        applied = []
        self.addCleanup(lambda: releasecheck._applied.update(version="", day="", tries=0, queued=False))
        self.addCleanup(releasecheck.configure, version=lambda: "", bare_metal=lambda: False, window=lambda: ("", 4),
                        apply=lambda v: None)
        releasecheck._applied.update(version="", day="", tries=0, queued=False)
        releasecheck.configure(version=lambda: self.version, bare_metal=lambda: True, window=lambda: ("daily", 4),
                               apply=applied.append, channel=lambda: self.channel, signers=lambda: self.keys)
        at = time.mktime(time.localtime()[:3] + (4, 5, 0, 0, 0, -1))
        self.assertEqual(releasecheck.window_pass(at), "1.0.0-dev.7100")
        self.assertEqual(applied, ["1.0.0-dev.7100"])

    def test_the_signers_named_are_the_updaters_own(self):
        import apps
        self.assertEqual((releasecheck.SIG_RELEASE, releasecheck.SIG_DEV), (apps.SIG_RELEASE, apps.SIG_DEV))
        self.assertTrue(apps.signers(), "this tree ships its signers")
        releasecheck._signers = apps.signers
        self.assertTrue(releasecheck.checkable("1.0.0-dev.7100"), "the shipped file names the dev builds' key")


class SignedImage(unittest.TestCase):
    """The container image a release names as its own: one line in
    the release, in its signed list of files, read from the newest release
    whose list this install takes. Real keys and ssh-keygen; the releases
    and their files are a folder's."""
    A, B = "sha256:" + "a" * 64, "sha256:" + "b" * 64
    OWN = "ghcr.io/aquilaelabs/aerieos"

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.key = os.path.join(self.d, "key")
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", self.key], check=True,
                       stdin=subprocess.DEVNULL, timeout=30)
        with open(self.key + ".pub") as f:
            pub = " ".join(f.read().split()[:2])
        signers = os.path.join(self.d, "release-signers")
        with open(signers, "w") as f:
            f.write(f'aerieos-dev namespaces="aerieos-dev" {pub}\n')
        for p in (mock.patch.object(apps, "SIGNERS", signers),
                  mock.patch.object(releasecheck, "RELEASES_URL", "file://" + os.path.join(self.d, "releases.json"))):
            p.start()
            self.addCleanup(p.stop)
        self.rows = []

    def release(self, tag, digest=None, sign=True, **row):
        """A published release: its image's line when `digest`, another
        file, and the list of both, signed for dev builds unless not."""
        folder = os.path.join(self.d, tag)
        os.makedirs(folder)
        ver = tag.lstrip("v")
        files = {f"aerieos-controller-{ver}.tar.gz": b"a bundle"}
        if digest:
            files[f"aerieos-image-{ver}.digest"] = f"{self.OWN}@{digest}\n".encode()
        files["SHA256SUMS"] = "".join(f"{hashlib.sha256(b).hexdigest()}  {n}\n" for n, b in files.items()).encode()
        for n, b in files.items():
            with open(os.path.join(folder, n), "wb") as f:
                f.write(b)
        names = list(files)
        if sign:
            subprocess.run(["ssh-keygen", "-q", "-Y", "sign", "-f", self.key, "-n", "aerieos-dev", os.path.join(folder, "SHA256SUMS")],
                           check=True, stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
            names.append("SHA256SUMS.sig")
        self.rows.append({"tag_name": tag, "prerelease": "-" in tag,
                          "assets": [{"name": n, "browser_download_url": "file://" + os.path.join(folder, n)} for n in names]} | row)
        with open(os.path.join(self.d, "releases.json"), "w") as f:
            json.dump(self.rows, f)
        return folder

    def test_the_newest_signed_release_names_its_image_by_digest(self):
        self.release("v0.9.1-dev.4400", self.A)
        self.release("v0.9.1-dev.4500", self.B)
        self.release("v0.9.1-dev.4600", self.A, draft=True)
        self.assertEqual(releasecheck.signed_image("dev"),
                         {"tag": "v0.9.1-dev.4500", "image": self.OWN, "digest": self.B, "ref": f"{self.OWN}@{self.B}",
                          "signed": "signed by the key AerieOS's dev builds are signed with"},
                         "the newest published, never a draft")
        # :latest follows the stable releases, and none is published.
        self.assertEqual(releasecheck.signed_image("latest"), {"why": "there is no published release"})

    def test_a_release_whose_list_is_not_taken_is_passed_over_for_the_one_before(self):
        self.release("v0.9.1-dev.4500", self.A)
        self.release("v0.9.1-dev.4600", self.B, sign=False)
        got = releasecheck.signed_image("dev")
        self.assertEqual((got["tag"], got["digest"]), ("v0.9.1-dev.4500", self.A), "an unsigned release's word is nobody's")
        # With none signed, why not is said and no image is named.
        self.rows.clear()
        self.release("v0.9.1-dev.4700", self.B, sign=False)
        got = releasecheck.signed_image("dev")
        self.assertNotIn("digest", got)
        self.assertIn("carries no signed list of its files", got["why"])

    def test_a_signed_release_that_names_no_image_ends_the_look(self):
        # Never the image of the release before it in its place: the tag
        # people follow serves the newest release's.
        self.release("v0.9.1-dev.4500", self.A)
        self.release("v0.9.1-dev.4600")
        got = releasecheck.signed_image("dev")
        self.assertEqual(got["tag"], "v0.9.1-dev.4600")
        self.assertNotIn("digest", got)
        self.assertIn("is signed and names no image", got["why"])

    def test_an_image_file_that_is_not_the_one_the_list_names_is_said(self):
        folder = self.release("v0.9.1-dev.4500", self.A)
        with open(os.path.join(folder, "aerieos-image-0.9.1-dev.4500.digest"), "w") as f:
            f.write(f"{self.OWN}@{self.B}\n")
        got = releasecheck.signed_image("dev")
        self.assertNotIn("digest", got)
        self.assertIn("is not the file its signed list names", got["why"])
        # ...and so is a line that is no image by digest, signed or not.
        self.rows.clear()
        folder = self.release("v0.9.1-dev.4800", "latest")
        self.assertIn("is not the file its signed list names", releasecheck.signed_image("dev")["why"])
        # The releases not answering is said too.
        with mock.patch.object(releasecheck, "RELEASES_URL", "file:///nonexistent/releases.json"):
            self.assertIn("the releases did not answer", releasecheck.signed_image("dev")["why"])


if __name__ == "__main__":
    unittest.main()
