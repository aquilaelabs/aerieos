"""A controller moved onto a machine that already has its own node and a
stick's plan (move.carry_here): the machine's own node
and its tokens come across into the state put in place, the old home's own
node is retired there, the stick's plan is kept, and nothing the moved state
had of its own is replaced."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import move  # noqa: E402

MIGRATIONS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "migrations")
SCHEMA = open(os.path.join(MIGRATIONS, "0001_init.sql")).read()
TOKEN_STATE = open(os.path.join(MIGRATIONS, "0008_token_state.sql")).read()


def db(path, nodes, tokens, now=False):
    """A store as 0001 laid it out, or `now` with a token's state in a column
    of its own (0008)."""
    c = sqlite3.connect(path)
    c.executescript(SCHEMA)
    for nid, name, own, state in nodes:
        c.execute("INSERT INTO nodes (id, name, kind, pool, created, state, concurrency, ssh_addr, capabilities, services, labels, agent, reported, routing, config) "
                  "VALUES (?, ?, 'agent', '', 1, ?, 1, '', '{}', '{}', '{}', '{}', '{}', '{}', ?)", (nid, name, state, json.dumps({"own": True} if own else {})))
    for tid, nid, *revoked in tokens:
        c.execute("INSERT INTO tokens (id, kind, node_id, secret_hash, created, expires, revoked, uses) VALUES (?, 'node', ?, 'h', 1, NULL, ?, 0)",
                  (tid, nid, revoked[0] if revoked else 0))
    if now:
        c.executescript(TOKEN_STATE)
    c.commit()
    c.close()


class Carry(unittest.TestCase):
    def test_the_own_node_and_the_plan_come_across(self):
        d = tempfile.mkdtemp()
        aside, state = os.path.join(d, "aside"), os.path.join(d, "state")
        os.makedirs(aside)
        os.makedirs(state)
        db(os.path.join(aside, "aerieos.db"), [("n_here", "tower", True, "online")], [("t_here", "n_here")])
        db(os.path.join(state, "aerieos.db"), [("n_old", "oldbox", True, "online"), ("n_far", "draconis", False, "online")],
           [("t_far", "n_far")])
        open(os.path.join(aside, "firstboot.json"), "w").write('{"config": {"pools": []}}')
        said = move.carry_here(aside, state)
        c = sqlite3.connect(os.path.join(state, "aerieos.db"))
        rows = dict(c.execute("SELECT id, state FROM nodes").fetchall())
        toks = [r[0] for r in c.execute("SELECT id FROM tokens")]
        self.assertEqual(rows, {"n_here": "online", "n_old": "retired", "n_far": "online"})
        self.assertEqual(sorted(toks), ["t_far", "t_here"])
        self.assertTrue(os.path.isfile(os.path.join(state, "firstboot.json")))
        self.assertEqual(len(said), 2, said)

    def test_a_token_keeps_its_state_across_a_move(self):
        # A token's state has a column of its own since the
        # database's migration 0008, which every supported store has run
        # (the conversion for a store from before it is gone).
        for old_aside, old_state in ((False, False),):
            d = tempfile.mkdtemp()
            aside, state = os.path.join(d, "aside"), os.path.join(d, "state")
            os.makedirs(aside)
            os.makedirs(state)
            db(os.path.join(aside, "aerieos.db"), [("n_here", "tower", True, "online")],
               [("t_live", "n_here", 0), ("t_pending", "n_here", 2), ("t_retired", "n_here", 3), ("t_gone", "n_here", 1)], now=not old_aside)
            db(os.path.join(state, "aerieos.db"), [("n_far", "draconis", False, "online")], [], now=not old_state)
            move.carry_here(aside, state)
            c = sqlite3.connect(os.path.join(state, "aerieos.db"))
            col = "revoked" if old_state else "state"
            got = dict(c.execute(f"SELECT id, {col} FROM tokens"))
            want = ({"t_live": 0, "t_pending": 2, "t_retired": 3, "t_gone": 1} if old_state
                    else {"t_live": "live", "t_pending": "pending", "t_retired": "retired", "t_gone": "revoked"})
            self.assertEqual(got, want, f"aside {'old' if old_aside else 'new'}, moved in {'old' if old_state else 'new'}")

    def test_the_projects_on_the_old_machine_run_on_this_one(self):
        d = tempfile.mkdtemp()
        aside, state = os.path.join(d, "aside"), os.path.join(d, "state")
        os.makedirs(aside)
        os.makedirs(state)
        db(os.path.join(aside, "aerieos.db"), [("n_here", "tower", True, "online")], [("t_here", "n_here")])
        db(os.path.join(state, "aerieos.db"), [("n_old", "oldbox", True, "online"), ("n_far", "draconis", False, "online")], [])
        with open(os.path.join(state, "claude-prefs.json"), "w") as f:
            json.dump({"projects": {"web": {"node": "n_old", "nodes": ["n_old", "n_far"]}, "api": {"node": "n_far", "nodes": ["n_far"]}}, "users": {}}, f)
        with open(os.path.join(state, "move.json"), "w") as f:
            json.dump({"nodes": ["n_old", "n_far"], "here_bare_metal": True}, f)
        said = move.carry_here(aside, state)
        p = json.load(open(os.path.join(state, "claude-prefs.json")))["projects"]
        self.assertEqual(p["web"], {"node": "n_here", "nodes": ["n_here", "n_far"]})
        self.assertEqual(p["api"], {"node": "n_far", "nodes": ["n_far"]})
        self.assertEqual(json.load(open(os.path.join(state, "move.json")))["nodes"], ["n_far"], "the old machine is not waited for")
        self.assertTrue(any("1 space that ran" in x for x in said), said)

    def test_a_container_install_has_no_machine_to_hand_on(self):
        # The old home ran in a container: a node it marked as its own is a
        # node like any other, never retired here, its spaces kept on it.
        d = tempfile.mkdtemp()
        aside, state = os.path.join(d, "aside"), os.path.join(d, "state")
        os.makedirs(aside)
        os.makedirs(state)
        db(os.path.join(aside, "aerieos.db"), [("n_here", "tower", True, "online")], [("t_here", "n_here")])
        db(os.path.join(state, "aerieos.db"), [("n_vm", "sandbox", True, "online")], [])
        with open(os.path.join(state, "claude-prefs.json"), "w") as f:
            json.dump({"projects": {"demo": {"node": "n_vm", "nodes": ["n_vm"]}}, "users": {}}, f)
        said = move.carry_here(aside, state, source_bare_metal=False)
        c = sqlite3.connect(os.path.join(state, "aerieos.db"))
        self.assertEqual(dict(c.execute("SELECT id, state FROM nodes").fetchall()), {"n_here": "online", "n_vm": "online"})
        self.assertEqual(json.load(open(os.path.join(state, "claude-prefs.json")))["projects"]["demo"]["node"], "n_vm")
        self.assertFalse(any("space" in x for x in said), said)

    def test_a_configuration_restored_onto_the_machine_it_came_from_takes_its_record_back(self):
        # The same machine (its fingerprint of /etc/machine-id): its record in
        # the restored state is this machine, with what is keyed to it. The
        # fresh agent's tokens point there; no second record is made; the
        # shares it served are kept to be served again at its first hello.
        d = tempfile.mkdtemp()
        aside, state = os.path.join(d, "aside"), os.path.join(d, "state")
        os.makedirs(aside)
        os.makedirs(state)
        db(os.path.join(aside, "aerieos.db"), [("n_fresh", "nas", True, "online")], [("t_fresh", "n_fresh")])
        db(os.path.join(state, "aerieos.db"), [("n_was", "nas", True, "online"), ("n_twice", "nas", True, "online"), ("n_far", "draconis", False, "online")],
           [("t_far", "n_far")])
        share = {"name": "Media", "path": "/mnt/tank/Media", "smb": {"on": True, "users": ["bbu-0a1b2c3d"]}, "nfs": {"on": True, "clients": ["10.0.0.5"]}}
        for path, nid, rep in ((os.path.join(aside, "aerieos.db"), "n_fresh", {"machine": "abc123"}),
                               (os.path.join(state, "aerieos.db"), "n_twice", {"machine": "abc123"}),
                               (os.path.join(state, "aerieos.db"), "n_was", {"machine": "abc123", "shares": [share]})):
            c = sqlite3.connect(path)
            c.execute("UPDATE nodes SET reported = ? WHERE id = ?", (json.dumps(rep), nid))
            c.commit()
            c.close()
        said = move.carry_here(aside, state, source_bare_metal=True)
        c = sqlite3.connect(os.path.join(state, "aerieos.db"))
        # A second record of the machine (an earlier restore's) is retired; the one with its shares is kept.
        self.assertEqual(dict(c.execute("SELECT id, state FROM nodes").fetchall()), {"n_was": "online", "n_twice": "retired", "n_far": "online"})
        self.assertEqual(dict(c.execute("SELECT id, node_id FROM tokens").fetchall()), {"t_far": "n_far", "t_fresh": "n_was"})
        kept = json.load(open(os.path.join(state, move.RESHARE)))
        self.assertEqual((kept["node"], [s["name"] for s in kept["shares"]]), ("n_was", ["Media"]))
        self.assertTrue(any("is the restored one again" in x and "1 share" in x for x in said), said)

    def test_another_machine_is_not_taken_for_this_one(self):
        # A fingerprint that differs, or none: the restored record is
        # another machine's, retired as a moved-from machine is.
        d = tempfile.mkdtemp()
        aside, state = os.path.join(d, "aside"), os.path.join(d, "state")
        os.makedirs(aside)
        os.makedirs(state)
        db(os.path.join(aside, "aerieos.db"), [("n_fresh", "nas", True, "online")], [("t_fresh", "n_fresh")])
        db(os.path.join(state, "aerieos.db"), [("n_was", "oldbox", True, "online")], [])
        for path, nid, m in ((os.path.join(aside, "aerieos.db"), "n_fresh", "abc"), (os.path.join(state, "aerieos.db"), "n_was", "xyz")):
            c = sqlite3.connect(path)
            c.execute("UPDATE nodes SET reported = ? WHERE id = ?", (json.dumps({"machine": m}), nid))
            c.commit()
            c.close()
        move.carry_here(aside, state, source_bare_metal=True)
        c = sqlite3.connect(os.path.join(state, "aerieos.db"))
        self.assertEqual(dict(c.execute("SELECT id, state FROM nodes").fetchall()), {"n_fresh": "online", "n_was": "retired"})
        self.assertFalse(os.path.exists(os.path.join(state, move.RESHARE)))

    def test_nothing_the_moved_state_has_is_replaced(self):
        d = tempfile.mkdtemp()
        aside, state = os.path.join(d, "aside"), os.path.join(d, "state")
        os.makedirs(aside)
        os.makedirs(state)
        db(os.path.join(aside, "aerieos.db"), [("n_same", "tower", True, "online")], [])
        db(os.path.join(state, "aerieos.db"), [("n_same", "tower-moved", False, "online")], [])
        open(os.path.join(state, "firstboot.json"), "w").write("kept")
        open(os.path.join(aside, "firstboot.json"), "w").write("other")
        move.carry_here(aside, state)
        c = sqlite3.connect(os.path.join(state, "aerieos.db"))
        self.assertEqual(c.execute("SELECT name FROM nodes WHERE id = 'n_same'").fetchone()[0], "tower-moved")
        self.assertEqual(open(os.path.join(state, "firstboot.json")).read(), "kept")


if __name__ == "__main__":
    unittest.main()
