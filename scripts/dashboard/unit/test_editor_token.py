"""An editor's own sign-in (a device token of the kind editor) is its person
for what an editor does: a space's files, the status Open Agent Session
reads, an agent's session in a terminal. The dispatcher refuses it every
other route in one sentence, and a password change ends it as it ends a
browser's sign-in."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import devices  # noqa: E402
import server  # noqa: E402


class TheEditorsToken(unittest.TestCase):
    def test_it_reaches_what_an_editor_does_and_nothing_else(self):
        handlers = {r.handler for r in server.ROUTES}
        self.assertTrue(server.EDITOR_ROUTES <= handlers, "each is a route of the record")
        me = {"name": "ed", "uid": "u_0000abcd", "editor": True, "device": "d_1"}
        for name in server.EDITOR_ROUTES:
            self.assertEqual(server.route_gate(name, me), "", name)
        refused = [h for h in sorted(handlers - server.EDITOR_ROUTES) if server.route_gate(h, me) != server.EDITOR_REFUSED]
        self.assertEqual(refused, [], "every other route is refused in the editor's own sentence")
        self.assertEqual(server.EDITOR_REFUSED.count(". "), 0, "one sentence")

    def test_an_administrators_editor_is_no_administrator_of_the_dashboard(self):
        owner = {"name": "root", "uid": "u_0000aaaa", "owner": True, "admin": True, "editor": True}
        for r in server.ROUTES:
            if r.handler not in server.EDITOR_ROUTES and r.how != "door":
                self.assertEqual(server.route_gate(r.handler, owner, "any"), server.EDITOR_REFUSED, r.path)

    def test_a_person_and_a_session_are_gated_as_before(self):
        person = {"name": "ed", "uid": "u_0000abcd"}
        self.assertEqual(server.route_gate("_files", person), "")
        self.assertIn("a session's token does not reach this", server.route_gate("_files", {"session": "alpha", "name": "ed"}))

    def test_a_password_change_ends_an_editors_sign_in_and_not_a_pcs(self):
        account = {"password_at": 200}
        self.assertTrue(devices._cut(account, {"kind": "editor", "created": 100}))
        self.assertTrue(devices._cut(account, {"kind": "phone", "created": 100}))
        self.assertFalse(devices._cut(account, {"kind": "pc", "created": 100}))
        self.assertFalse(devices._cut(account, {"kind": "editor", "created": 200}), "signed in again in the second of the change")


if __name__ == "__main__":
    unittest.main()
