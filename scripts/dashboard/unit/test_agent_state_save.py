"""node.json saved from many threads at once is always whole JSON, holds the
last save, and leaves no temporary file beside it: two saves through one
fixed .tmp could interleave into a file no start reads, and the node had to
be enrolled again at its console."""
import json
import os
import tempfile
import threading
import unittest
import agentpkg  # noqa: E402

agent = agentpkg.load("aerieos_agent")
stores = agent.module("stores")


class Saves(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.path = os.path.join(self.d, "node.json")
        self.was = stores.NODE_JSON
        stores.NODE_JSON = self.path

    def tearDown(self):
        stores.NODE_JSON = self.was

    def test_many_threads_saving_at_once_leave_one_whole_file(self):
        state = stores.State({"node_id": "n_1", "token": "bbn_0", "jobs": {}})
        bad = []

        def saver(i):
            for k in range(40):
                state["token"] = f"bbn_{i}_{k}"
                # Changed while another walks it: a value inside the record
                # changed in place takes the record's lock as its own do.
                with stores.STATE_LOCK:
                    state["jobs"][f"{i}-{k}"] = k
                try:
                    stores.save_state(state)
                except Exception as e:                  # noqa: BLE001
                    bad.append(repr(e))
        ts = [threading.Thread(target=saver, args=(i,)) for i in range(8)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(bad, [])
        with open(self.path) as f:
            got = json.load(f)
        self.assertEqual(got["node_id"], "n_1")
        self.assertEqual(len(got["jobs"]), 8 * 40)
        self.assertEqual(sorted(n for n in os.listdir(self.d) if n != ".node.json.lock"), ["node.json", "node.json.kept"],
                         "no temporary file is left beside it and its kept copy")
        self.assertEqual(oct(os.stat(self.path).st_mode & 0o777), "0o600")

    def test_the_file_says_its_format_and_the_copy_beside_it_is_the_same_file(self):
        state = stores.State({"node_id": "n_1", "token": "bbn_a"})
        stores.save_state(state)
        with open(self.path) as f:
            text = f.read()
        self.assertEqual(json.loads(text)["format"], stores.NODE_FORMAT)
        self.assertNotIn("format", state, "written into the file, not into the agent's own record")
        with open(self.path + stores.KEPT) as f:
            self.assertEqual(f.read(), text, "the same text, so never a token older than the file's")
        self.assertEqual(oct(os.stat(self.path + stores.KEPT).st_mode & 0o777), "0o600")
        # A file some later agent wrote, with a format this one does not know and a key it does not read: it starts.
        with open(self.path, "w") as f:
            json.dump({"node_id": "n_1", "token": "bbn_b", "format": 9, "later": {"x": 1}}, f)
        got = stores.load_state()
        self.assertEqual((got["token"], got["later"]), ("bbn_b", {"x": 1}))

    def test_a_node_json_that_is_no_longer_json_is_answered_by_the_copy_kept_beside_it(self):
        import contextlib
        import io
        stores.save_state(stores.State({"node_id": "n_1", "token": "bbn_newest"}))
        with open(self.path, "w") as f:
            f.write('{"node_id": "n_1", "token": "bbn_ne')
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            got = stores.load_state()
        self.assertEqual((got["node_id"], got["token"]), ("n_1", "bbn_newest"))
        self.assertIn("the copy kept beside it is in its place", err.getvalue())
        with open(self.path) as f:
            self.assertEqual(json.load(f)["token"], "bbn_newest", "node.json is whole again")
        aside = [n for n in os.listdir(self.d) if n.startswith("node.json.unreadable-")]
        self.assertEqual(len(aside), 1, "and the file as it was is set aside, not lost")
        # With no copy to read, or one that is no better, it is said as before.
        os.unlink(self.path + stores.KEPT)
        with open(self.path, "w") as f:
            f.write("{nope")
        with self.assertRaises(SystemExit) as cm:
            stores.load_state()
        self.assertIn("is not JSON", str(cm.exception))

    def test_a_save_that_fails_leaves_the_file_as_it_was_and_no_temporary(self):
        stores.save_state({"node_id": "n_1", "token": "bbn_a"})

        class Odd:
            pass
        with self.assertRaises(TypeError):
            stores.save_state({"node_id": "n_1", "token": Odd()})
        with open(self.path) as f:
            self.assertEqual(json.load(f)["token"], "bbn_a")
        with open(self.path + stores.KEPT) as f:
            self.assertEqual(json.load(f)["token"], "bbn_a", "and so is its kept copy")
        self.assertEqual(sorted(n for n in os.listdir(self.d) if n != ".node.json.lock"), ["node.json", "node.json.kept"])


if __name__ == "__main__":
    unittest.main()
