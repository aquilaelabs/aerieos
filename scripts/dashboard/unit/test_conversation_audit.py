"""A conversation deleted or shared is audited under the account as every
other row is (user:NAME), which is what the Audit page's person filter
asks the trail for."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import server  # noqa: E402

ANN = {"name": "ann", "uid": "u_1"}


class Asker:
    said = None

    def _who(self):
        return ANN

    def _account(self, behind=False):
        return ANN, "u_1"

    def _project_asked(self, req=None):
        return "app"

    def _json(self, payload, status=200):
        self.said = (payload, status)

    _principal = server.Handler._principal


class ConversationAudit(unittest.TestCase):
    def act(self, action, status=200):
        rows = []
        with mock.patch.object(server.transcripts, "delete", lambda uid, name, sid: ({"ok": True}, status)), \
                mock.patch.object(server.transcripts, "set_shared", lambda uid, name, sid, on: ({"ok": True}, status)), \
                mock.patch.object(server.transcripts, "annotate", lambda uid, name, sid, **kw: ({"ok": True}, status)), \
                mock.patch.object(server, "db", mock.Mock(audit=lambda *row: rows.append(row))):
            server.Handler._transcripts(Asker(), {"id": "s1", "action": action, "text": "x"})
        return rows

    def test_the_row_is_the_account_s_as_the_filter_asks_for_it(self):
        for action in ("delete", "share", "unshare", "keep"):
            self.assertEqual(self.act(action), [("user:ann", f"conversation-{action}", "app", {"id": "s1"})])

    def test_the_filter_asks_for_that_form(self):
        src = open(server.__file__, encoding="utf-8").read()
        self.assertIn('db.audit_page(n, before, f"user:{person}" if person else "", machine)', src)

    def test_nothing_is_written_for_a_refusal_or_a_label(self):
        self.assertEqual(self.act("delete", status=404), [])
        self.assertEqual(self.act("label"), [])


if __name__ == "__main__":
    unittest.main()
