"""This install counted (count.py): what is asked of the site and when, that
nothing which names an install rides an ask, that off asks nothing, and
that the source tree counts nowhere unless a test says where."""
import http.server
import json
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import count  # noqa: E402

DAY = 86400


class Site(http.server.BaseHTTPRequestHandler):
    """A stand-in for the site: every ask kept, answered 204 or as told."""
    asks = []
    answer = 204

    def do_GET(self):   # noqa: N802 (the handler's name)
        Site.asks.append((self.path, dict(self.headers)))
        self.send_response(Site.answer)
        self.end_headers()

    def log_message(self, *a):
        pass


class Counted(unittest.TestCase):
    def setUp(self):
        Site.asks, Site.answer = [], 204
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.state = tempfile.mkdtemp()
        self.was = os.environ.get("AERIE_COUNT_URL")
        os.environ["AERIE_COUNT_URL"] = f"http://127.0.0.1:{self.srv.server_address[1]}/cgi-bin/here"
        self.addCleanup(lambda: os.environ.pop("AERIE_COUNT_URL", None) if self.was is None else os.environ.__setitem__("AERIE_COUNT_URL", self.was))
        self.on, self.fell, self.version = True, False, "0.9.0-dev.6700+abc1234"
        count.configure(state=self.state, version=lambda: self.version, edition=lambda: "os",
                        on=lambda: self.on, fell_back=lambda: self.fell)

    def begin(self, at=1000 - DAY):
        """The install's first pass: its day of grace starts, and nothing is asked."""
        self.assertEqual(count.pass_(now=at), [])
        self.assertEqual(Site.asks, [])

    def asked(self):
        return [dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(p).query)) for p, _ in Site.asks]

    def test_an_installs_first_ask_waits_a_day(self):
        self.begin(at=1000)
        self.assertEqual(count.pass_(now=1000 + DAY - 1), [])
        self.assertEqual(Site.asks, [], "a day to read that it is counted, and switch it off")
        self.assertEqual(count.pass_(now=1000 + DAY), [("arrived", "0.9.0-dev.6700")])
        # ...and an update after that is said at once: the install has been counted before.
        self.version = "0.9.0-dev.6800+def5678"
        self.assertEqual(count.pass_(now=1000 + DAY + 60), [("arrived", "0.9.0-dev.6800")])

    def test_the_week_between_check_ins_is_drawn_anew_half_a_day_either_way(self):
        # At a fixed week from the first, an install's asks fell on the same
        # second every week, which strings its lines together on the site.
        self.begin()
        draws = iter([0, count.JITTER_S - 1, count.JITTER_S // 2])
        with mock.patch.object(count.secrets, "randbelow", lambda n: next(draws)):
            self.assertEqual(count.pass_(now=1000), [("arrived", "0.9.0-dev.6700")])
            early = 1000 + count.WEEK_S - count.JITTER_S // 2
            self.assertEqual(count.pass_(now=early - 1), [])
            self.assertEqual(count.pass_(now=early), [("here", "0.9.0-dev.6700")], "half a day under the week at the least")
            late = early + count.WEEK_S + count.JITTER_S // 2 - 1
            self.assertEqual(count.pass_(now=late - 1), [])
            self.assertEqual(count.pass_(now=late), [("here", "0.9.0-dev.6700")], "and half a day over at the most")

    def test_a_first_start_arrives_and_then_checks_in_weekly(self):
        held = mock.patch.object(count.secrets, "randbelow", lambda n: n // 2)     # a week exactly
        held.start()
        self.addCleanup(held.stop)
        self.begin()
        self.assertEqual(count.pass_(now=1000), [("arrived", "0.9.0-dev.6700")])
        self.assertEqual(self.asked(), [{"what": "arrived", "v": "0.9.0-dev.6700", "e": "os"}])
        # The arrival stands for that week: nothing more is said for seven days, a restart or not.
        self.assertEqual(count.pass_(now=1000 + 6 * DAY), [])
        self.assertEqual(count.pass_(now=1000 + 7 * DAY), [("here", "0.9.0-dev.6700")])
        self.assertEqual(count.pass_(now=1000 + 8 * DAY), [])
        self.assertEqual(self.asked()[-1], {"what": "here", "v": "0.9.0-dev.6700", "e": "os"})
        self.assertEqual(len(Site.asks), 2)

    def test_an_update_arrives_with_the_release_it_came_from(self):
        self.begin()
        count.pass_(now=1000)
        count.update_asked("v0.9.0-dev.6800")
        self.version = "0.9.0-dev.6800+def5678"
        self.assertEqual(count.pass_(now=2000), [("arrived", "0.9.0-dev.6800")])
        self.assertEqual(self.asked()[-1], {"what": "arrived", "v": "0.9.0-dev.6800", "e": "os", "from": "0.9.0-dev.6700"})
        with open(os.path.join(self.state, "count.json")) as f:
            self.assertNotIn("asked", json.load(f))

    def test_an_update_that_went_back_is_said_once_for_the_release_that_did_not_come_up(self):
        self.begin()
        count.pass_(now=1000)
        count.update_asked("v0.9.0-dev.6800")
        # Asked for and not yet restarted into: nothing to say.
        self.assertEqual(count.pass_(now=1500), [])
        self.fell = True
        self.assertEqual(count.pass_(now=2000), [("fell-back", "0.9.0-dev.6800")])
        self.assertEqual(self.asked()[-1], {"what": "fell-back", "v": "0.9.0-dev.6800", "e": "os", "from": "0.9.0-dev.6700"})
        self.assertEqual(count.pass_(now=3000), [])

    def test_a_bare_metal_update_that_went_back_is_said_once_from_the_installers_line(self):
        # Run at the console, it was asked of no page: the installer's own
        # line is all that says there was one.
        count.configure(state=self.state, version=lambda: self.version, edition=lambda: "bare",
                        on=lambda: self.on, fell_back=lambda: False)
        line = os.path.join(self.state, "went-back")
        was = os.environ.get("AERIE_WENT_BACK")
        os.environ["AERIE_WENT_BACK"] = line
        self.addCleanup(lambda: os.environ.pop("AERIE_WENT_BACK", None) if was is None else os.environ.__setitem__("AERIE_WENT_BACK", was))
        self.begin()
        count.pass_(now=1000)
        self.assertEqual(count.pass_(now=1500), [], "no line, nothing to say")
        with open(line, "w") as f:
            f.write("v0.9.0-dev.6800 1700\n")
        self.assertEqual(count.pass_(now=2000), [("fell-back", "0.9.0-dev.6800")])
        self.assertEqual(self.asked()[-1], {"what": "fell-back", "v": "0.9.0-dev.6800", "e": "bare", "from": "0.9.0-dev.6700"})
        self.assertEqual(count.pass_(now=3000), [], "once for that going back")
        with open(line, "w") as f:
            f.write("0.9.0-dev.6800 5000\n")
        self.assertEqual(count.pass_(now=6000), [("fell-back", "0.9.0-dev.6800")], "and once for the next")
        for bad in ("", "not a release 5\n", "0.9.0-dev.6800\n", "0.9.0-dev.6800 soon\n", "0.9.0-dev.6700 9000\n"):
            with open(line, "w") as f:
                f.write(bad)
            self.assertEqual(count.pass_(now=9500), [], repr(bad))
        # The appliance's own going back is its slot's to say, never this file's.
        count.configure(state=self.state, version=lambda: self.version, edition=lambda: "os", on=lambda: self.on, fell_back=lambda: False)
        with open(line, "w") as f:
            f.write("0.9.0-dev.6900 9900\n")
        self.assertEqual(count.pass_(now=9950), [])

    def test_the_installer_writes_that_line_only_when_it_went_back(self):
        root = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
        with open(os.path.join(root, "nodes", "install-controller.sh"), encoding="utf-8") as f:
            src = f.read()
        at = src.index('"$ETC/went-back"')
        self.assertIn("back_to_previous; then", src[at - 700:at])
        self.assertEqual(src.count('> "$ETC/went-back"'), 1)
        self.assertEqual(count.WENT_BACK, "/etc/aerieos-controller/went-back")

    def test_nothing_that_names_an_install_rides_an_ask(self):
        self.begin()
        count.pass_(now=1000)
        path, headers = Site.asks[0]
        self.assertEqual(sorted(dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(path).query))), ["e", "v", "what"])
        self.assertEqual(headers.get("User-Agent"), "aerieos-count")
        self.assertFalse({k.lower() for k in headers} & {"cookie", "authorization", "referer", "x-forwarded-for"})
        # ...and the commit a build is of is not part of its release.
        self.assertNotIn("abc1234", path)

    def test_off_asks_nothing_and_keeps_nothing(self):
        self.on = False
        count.update_asked("v0.9.0-dev.6800")
        self.assertEqual(count.pass_(now=1000), [])
        self.assertEqual(Site.asks, [])
        self.assertFalse(os.path.exists(os.path.join(self.state, "count.json")))

    def test_an_ask_that_does_not_get_through_is_made_again(self):
        self.begin()
        Site.answer = 503
        self.assertEqual(count.pass_(now=1000), [])
        Site.answer = 204
        self.assertEqual(count.pass_(now=1100), [("arrived", "0.9.0-dev.6700")])

    def test_a_build_that_names_no_release_and_the_tree_without_a_seam_count_nowhere(self):
        self.version = "an unstamped build"
        self.assertEqual(count.pass_(now=1000), [])
        self.version = "0.9.0-dev.6700+abc1234"
        os.environ.pop("AERIE_COUNT_URL")
        self.assertEqual(count.pass_(now=1000), [])
        self.assertEqual(Site.asks, [])

    def test_the_view_says_on_and_when_it_last_checked_in(self):
        self.begin()
        count.pass_(now=1000)
        self.assertEqual(count.view(), {"on": True, "release": "0.9.0-dev.6700", "at": 1000})


if __name__ == "__main__":
    unittest.main()
