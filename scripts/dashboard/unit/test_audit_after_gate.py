"""The audit's row for a post is written once its handler has answered, and
not for one that was refused: a path that is no route, a route the
dispatcher's gate refuses, and one its handler refuses leave nothing, so an
account that may not cannot fill the trail. What was done, what failed part
way and a handler that raised each have their row."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import server  # noqa: E402


class Asker:
    """What _post reads of a request that is signed in, with handlers of its own."""
    def __init__(self, path, req):
        self.path, self.req, self.headers = path, req, {}
        self._sent, self._held, self.said = None, None, []

    def _authed(self):
        return True

    def _post_cross_site(self):
        return ""

    def _two_factor_gate(self, path):
        return False

    def _read_json(self):
        return self.req

    def _feature_off(self, method, path, req=None):
        return False

    def _work_refused(self, route, project):
        return ""

    def _client_too_old(self, route):
        return None

    def _who(self):
        return {"name": "ann", "uid": "u_1"}

    def _principal(self):
        return "user:ann"

    def _json(self, payload, status=200, cookie=None):
        if self._held is not None:
            self._held.append((payload, status, cookie))
            return
        self._sent = {"code": status}
        self.said.append((payload, status))

    _audit_post = server.Handler._audit_post

    def _done(self, req):
        self._json({"ok": True})

    def _refuses(self, req):
        self._json({"error": "not yours"}, 403)

    def _unseen(self, req):
        self._json({"error": "no such space"}, 404)

    def _fails(self, req):
        self._json({"error": "it was made and would not start"}, 400)

    def _raises(self, req):
        raise RuntimeError("part way")

    def _gated(self, req):
        self._json({"ok": True})


ROUTES = (("exact", "/api/done", "_done"), ("exact", "/api/refuses", "_refuses"), ("exact", "/api/unseen", "_unseen"),
          ("exact", "/api/fails", "_fails"), ("exact", "/api/raises", "_raises"), ("exact", "/api/gated", "_gated"),
          ("exact", "/api/own", "_done"), ("exact", "/api/own-refused", "_refuses"))


class AuditAfterGate(unittest.TestCase):
    def post(self, path, req=None, quiet=None):
        rows = []
        a = Asker(path, {"action": "go", "project": "app"} if req is None else req)
        with mock.patch.object(server, "POST_ROUTES", ROUTES), \
                mock.patch.object(server, "STREAMED_DOORS", {}), \
                mock.patch.object(server, "OWN_WRITE_ROUTES", ("/api/own",)), \
                mock.patch.object(server, "QUIET_POSTS", quiet or {}), \
                mock.patch.object(server, "NODES_DOWN", False), \
                mock.patch.object(server.osinstall, "asked", lambda: False), \
                mock.patch.object(server.move, "moved_to", lambda: ""), \
                mock.patch.object(server, "route_gate", lambda name, who, action="": "an administrator's" if name == "_gated" else ""), \
                mock.patch.object(server, "db", mock.Mock(audit=lambda *row: rows.append(row[:3]))):
            try:
                server.Handler._post(a)
            except RuntimeError:
                pass
        return rows, a

    def test_what_was_done_has_its_row(self):
        rows, a = self.post("/api/done")
        self.assertEqual(rows, [("user:ann", "/api/done:go", "app")])
        self.assertEqual(a.said, [({"ok": True}, 200)])

    def test_a_refusal_by_the_handler_leaves_none(self):
        self.assertEqual(self.post("/api/refuses")[0], [])
        self.assertEqual(self.post("/api/unseen")[0], [])

    def test_a_refusal_by_the_dispatcher_s_gate_leaves_none(self):
        rows, a = self.post("/api/gated")
        self.assertEqual(rows, [])
        self.assertEqual(a.said[0][1], 403)

    def test_a_path_that_is_no_route_leaves_none(self):
        rows, a = self.post("/api/nothing")
        self.assertEqual(rows, [])
        self.assertEqual(a.said[0][1], 404)

    def test_what_failed_part_way_and_what_raised_have_theirs(self):
        self.assertEqual(self.post("/api/fails")[0], [("user:ann", "/api/fails:go", "app")])
        self.assertEqual(self.post("/api/raises")[0], [("user:ann", "/api/raises:go", "app")])

    def test_a_reply_held_for_the_sessions_is_read_the_same(self):
        rows, a = self.post("/api/own")
        self.assertEqual(rows, [("user:ann", "/api/own:go", "app")])
        self.assertEqual(a.said, [({"ok": True}, 200)])
        with mock.patch.object(server, "OWN_WRITE_ROUTES", ("/api/own",)):
            self.assertEqual(self.post("/api/own-refused")[0], [])

    def test_a_quiet_post_is_still_left_out(self):
        self.assertEqual(self.post("/api/done", quiet={"/api/done": None})[0], [])


if __name__ == "__main__":
    unittest.main()
