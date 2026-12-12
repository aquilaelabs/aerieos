"""The status read's settings: whole, with the tunnel's and the
certificate's state, for an account that reads the controller; for anybody
else only what every page draws from, as `paths` and `controller` beside it
are kept to who may read them."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import server  # noqa: E402

FULL = {"settings": {"offer_unvetted": {"value": True, "source": "file"}, "setup_done": {"value": True, "source": "default"},
                     "tunnel_host": {"value": "t.example", "source": "file"}, "smtp_host": {"value": "mail.example", "source": "file"},
                     "trusted_proxies": {"value": "10.0.0.1", "source": "file"}},
        "debug_available": True, "meta": {"smtp_host": {"applied": "now"}}}


class StatusSettings(unittest.TestCase):
    def read(self, reads, enrolls=False):
        with mock.patch.object(server.settings, "payload", lambda: dict(FULL)), \
                mock.patch.object(server.tunnel, "status", lambda: {"account": "cf-1", "log": ["line"]}), \
                mock.patch.object(server.tls, "status", lambda get: {"pin": "sha256:abc", "key_state": "ok"}), \
                mock.patch.object(server.users, "may", lambda who, action: "" if reads else "not yours to read"), \
                mock.patch.object(server.users, "may_instance", lambda who, action, inst="": "" if enrolls else "no"):
            return server._settings_for({"name": "ann", "uid": "u_1"})

    def test_a_reader_of_the_controller_gets_all_of_it(self):
        out = self.read(True)
        self.assertEqual(out["settings"], FULL["settings"])
        self.assertEqual(out["tunnel"]["account"], "cf-1")
        self.assertEqual(out["tls"]["pin"], "sha256:abc")
        self.assertEqual(out["meta"], FULL["meta"])

    def test_anybody_else_gets_what_the_page_draws_from(self):
        out = self.read(False)
        self.assertEqual(set(out["settings"]), set(server.PAGE_SETTINGS))
        self.assertTrue(out["debug_available"])
        self.assertNotIn("tunnel", out)
        self.assertNotIn("tls", out)
        self.assertEqual(out["meta"], {})

    def test_who_may_enroll_a_node_also_reads_the_tunnel_s_hostname(self):
        out = self.read(False, enrolls=True)
        self.assertEqual(set(out["settings"]), set(server.PAGE_SETTINGS) | {"tunnel_host"})

    def test_the_snapshot_asks_it(self):
        src = open(server.__file__, encoding="utf-8").read()
        self.assertIn('"settings": _tpart("status:settings", lambda: _settings_for(who))', src)


if __name__ == "__main__":
    unittest.main()
