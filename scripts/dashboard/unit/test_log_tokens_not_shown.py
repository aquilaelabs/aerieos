"""One of the product's own tokens in a log is said, never shown.

A node's journal held a session's whole token for every terminal opened on
it (sudo writes the command that carried one), and the node's log is read
from its row in the dashboard and kept as a job's log on the Jobs page. The
lines written before the token left the command line stay in the journal,
so what a reader is shown of a node's log, or of any job's, has each token
replaced by words that say one was there."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import nodes  # noqa: E402

TOK = "bbs_" + "aGVsbG98MTc5ODMwMDAwMA" * 5
LINE = (f"Dec 26 03:53:18 box sudo[31202]: builder : TTY=pts/0 ; PWD=/home/builder ; USER=root ; "
        f"COMMAND=/usr/local/sbin/bb-session tty u:u_0000abcd:claude:hello:b:1.2 tok:{TOK} name:ada\n")
NODE = {"id": "n_1", "name": "orion", "kind": "agent", "reported": {"stores": {"data": {"path": "/srv/data"}}}}


class Shown(unittest.TestCase):
    def test_what_a_token_looks_like_and_what_does_not(self):
        said = "<a token, not shown>"
        for text, want in (
                (LINE, LINE.replace(TOK, said)),
                ("bbn_" + "Z" * 43, said),
                (f"two: bbe_{'e' * 30} and bbs_{'s' * 90}.", f"two: {said} and {said}."),
                # A name in somebody's build output, and a word that only ends like one.
                ("call bbs_initialize_all() from libbbq_sauce", "call bbs_initialize_all() from libbbq_sauce"),
                ("pubbs_" + "a" * 40, "pubbs_" + "a" * 40),
                ("", "")):
            with self.subTest(text=text[:40]):
                self.assertEqual(nodes.tokens_out(text), want)
        self.assertIsNone(nodes.tokens_out(None))

    def test_a_nodes_log_is_read_without_them(self):
        def root_wait(principal, node_id, argv, why="", timeout=600, light=False):
            return {"code": 0, "out": "agent: hello\n" + LINE, "job": "j_1", "state": "succeeded"}
        with mock.patch.object(nodes, "node", lambda nid: NODE if nid == "n_1" else None), \
                mock.patch.object(nodes, "node_list", lambda: [NODE]), \
                mock.patch.object(nodes, "root_wait", root_wait), \
                mock.patch.object(nodes, "runners_reported", lambda n: []):
            (name, out), = nodes.logs_for_download("user:ada")
        self.assertEqual(name, "orion")
        self.assertNotIn(TOK, out)
        self.assertIn("tok:<a token, not shown> name:ada", out)
        self.assertIn("agent: hello", out)

    def test_a_jobs_log_on_the_jobs_page_is_read_without_them(self):
        j = {"id": "j_1", "node": "n_1", "type": "system", "state": "succeeded", "project": "", "spec": {},
             "log": "reading the log\n" + LINE}
        with mock.patch.object(nodes, "job", lambda jid, with_log=True: dict(j) if with_log else {k: v for k, v in j.items() if k != "log"}), \
                mock.patch.object(nodes, "job_tail", lambda jid, tail, chunks=400: j["log"][-tail:]), \
                mock.patch.object(nodes, "job_read", lambda x: x):
            whole, status = nodes.jobs_view("j_1", {}, None)
            tail, _ = nodes.jobs_view("j_1", {"tail": ["4000"]}, None)
        self.assertEqual(status, 200)
        for got in (whole, tail):
            self.assertNotIn(TOK, got["log"])
            self.assertIn("tok:<a token, not shown>", got["log"])
        self.assertTrue(tail["tail"])


if __name__ == "__main__":
    unittest.main()
