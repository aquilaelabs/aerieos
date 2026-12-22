"""The release channel is any install's to pick, and a boot may ask for the
dev channel (a stick's aerieos.env): taken once at the start, and found so
at the next."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import settings  # noqa: E402


class Channel(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        saved = (settings.FILE, settings.write_json)

        def back():
            settings.FILE, settings.write_json = saved
        self.addCleanup(back)
        settings.FILE, settings.write_json = self.tmp / "settings.json", lambda p, d: Path(p).write_text(json.dumps(d))

    def test_a_boot_that_asks_for_the_dev_channel_gets_it(self):
        # A stick's aerieos.env says AERIE_RELEASE_CHANNEL=dev.
        was = os.environ.get("AERIE_RELEASE_CHANNEL")
        self.addCleanup(lambda: os.environ.pop("AERIE_RELEASE_CHANNEL", None) if was is None else os.environ.__setitem__("AERIE_RELEASE_CHANNEL", was))
        os.environ["AERIE_RELEASE_CHANNEL"] = "dev"
        self.assertTrue(settings.boot_channel())
        self.assertEqual(settings.get("release_channel"), "dev")
        self.assertFalse(settings.boot_channel(), "the next start finds it so and writes nothing")

    def test_any_install_picks_the_channel_and_keeps_it(self):
        self.assertEqual(settings.channel_picked(), "")
        self.assertTrue(settings.set_many({"release_channel": "dev"}).get("ok"))
        self.assertEqual(settings.channel_picked(), "dev")

    def test_there_is_no_debug_or_dev_switch_to_set(self):
        for gone in ("debug_mode", "offer_unvetted", "release_token", "catalog_test_key"):
            self.assertIn("not a setting", settings.set_many({gone: True}).get("error", ""), gone)
            self.assertNotIn(gone, settings.effective())
        self.assertNotIn("debug_available", settings.payload())


if __name__ == "__main__":
    unittest.main()
