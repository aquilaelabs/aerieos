"""roles.py: a role is a scope (Global, or
the user's projects) and, per area, Read or Write; owner and admin are
built in with everything; the old user role is an ordinary role seeded with
what it allowed; roles given on one project hold there alone; a role from
an older build is read as one of these."""
import contextlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import roles  # noqa: E402

OWNER = {"name": "boss", "role": "owner", "projects": ["alpha"]}
ADMIN = {"name": "adm", "role": "admin", "projects": ["alpha"]}
USER = {"name": "u", "role": "user", "projects": ["alpha"]}


def on_project(u, name):
    return name in (u.get("projects") or [])


class Model(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        roles.configure(state=self.tmp, write_json=lambda p, d: open(p, "w").write(json.dumps(d)))

    def g(self, u, action, project=None):
        return roles.granted(u, action, project, on_project)

    def test_the_owner_and_an_admin_may_do_everything(self):
        for u in (OWNER, ADMIN):
            for cap in roles.CAP_AREA:
                self.assertTrue(self.g(u, cap), (u["role"], cap))
                self.assertTrue(self.g(u, cap, "beta"), (u["role"], cap))
        self.assertIn("error", roles.set_role("admin", "global", {}), "built in")
        self.assertIn("error", roles.remove("owner"))

    def test_there_is_no_user_role(self):
        # An account on `user` holds nothing until given a role.
        self.assertIsNone(roles.get("user"))
        for cap in ("read", "work", "roadmap", "terminal"):
            self.assertFalse(self.g(USER, cap, "alpha"), cap)

    def test_each_action_follows_its_own_area(self):
        # What sat behind accounts write
        # follows the area it concerns, and accounts write alone gives none of it.
        roles.set_role("ops", scope="global", perms={"controller": "write", "nodes": "write"})
        roles.set_role("rel", scope="projects", perms={"projects": "read", "releases": "write", "settings": "write"})
        roles.set_role("hr", scope="global", perms={"accounts": "write"})
        ops = {"name": "o", "role": "user", "roles": ["ops"], "projects": []}
        rel = {"name": "r", "role": "user", "roles": [], "projects": ["alpha"], "project_roles": {"alpha": ["rel"]}}
        hr = {"name": "h", "role": "user", "roles": ["hr"], "projects": []}
        self.assertTrue(self.g(ops, "controller") and self.g(ops, "controller-read") and self.g(ops, "nodes-write"))
        self.assertFalse(self.g(ops, "admin"), "controller write is not accounts write")
        self.assertTrue(self.g(rel, "signing", "alpha") and self.g(rel, "settings", "alpha"))
        self.assertFalse(self.g(rel, "signing", "beta"))
        self.assertTrue(self.g(hr, "admin"))
        self.assertFalse(self.g(hr, "controller") or self.g(hr, "nodes-write") or self.g(hr, "signing", "alpha"))
        # Every project's containers at once is an Everywhere role's, not a
        # role held on one project.
        roles.set_role("box", scope="projects", perms={"projects": "read", "containers": "read"})
        boxer = {"name": "b", "role": "user", "roles": [], "projects": ["alpha"], "project_roles": {"alpha": ["box"]}}
        self.assertFalse(self.g(boxer, "containers-read"))
        roles.set_role("seer", scope="global", perms={"containers": "read"})
        self.assertTrue(self.g({"name": "s", "role": "user", "roles": ["seer"], "projects": []}, "containers-read"))

    def test_roles_are_named_for_a_person(self):
        # AerieOS's owner, an administrator, and the Owner of
        # a project told apart by name, not by their keys.
        roles.ensure_owner_role("alpha")
        self.assertEqual(roles.label("owner"), "AerieOS's owner")
        self.assertEqual(roles.label("admin"), "Administrator")
        self.assertEqual(roles.label("alpha_owner"), "Owner of alpha")
        self.assertEqual(roles.label("nosuch"), "nosuch")

    def test_what_an_account_may_do_said_once(self):
        # Its roles by name and where they hold, and the areas
        # they add up to, in the Roles tab's order.
        import users
        name = roles.ensure_owner_role("alpha")
        u = {"name": "o", "role": "user", "roles": [], "projects": ["alpha"], "project_roles": {"alpha": [name]}}
        import registry
        with mock.patch.object(users, "get", lambda n: u), mock.patch.object(registry, "FILE", None):
            got = users.what_may("o")
        self.assertEqual(got["roles"], ["Owner of alpha"])
        self.assertIn(["Spaces", "Write"], got["may"])
        self.assertNotIn("Nodes", [a for a, _ in got["may"]])

    def test_a_project_gone_is_not_said(self):
        # Owner of a project in the bin, or purged, is neither listed
        # nor counted toward what the account may do; the grant is kept.
        import registry
        import users
        live, gone, binned = (roles.ensure_owner_role(p) for p in ("alpha", "beta", "gamma"))
        roles.set_role("peek", scope="projects", perms={"projects": "read", "containers": "write"})
        u = {"name": "o", "role": "user", "roles": [], "projects": ["alpha", "beta", "gamma"],
             "project_roles": {"alpha": [live], "beta": [gone, "peek"], "gamma": [binned]}}
        with mock.patch.object(users, "get", lambda n: u), mock.patch.object(registry, "FILE", "x"), \
                mock.patch.object(registry, "is_project", lambda p: p == "alpha"), \
                mock.patch.object(registry, "label", str):
            got = users.what_may("o")
        self.assertEqual(got["roles"], ["Owner of alpha"])
        self.assertEqual(sorted(u["project_roles"]), ["alpha", "beta", "gamma"], "the grants are kept")
        roles.set_role("alpha_owner", scope="projects", perms={"projects": "read"})
        with mock.patch.object(users, "get", lambda n: u), mock.patch.object(registry, "FILE", "x"), \
                mock.patch.object(registry, "is_project", lambda p: p == "alpha"), \
                mock.patch.object(registry, "label", str):
            got = users.what_may("o")
        self.assertEqual(got["may"], [["Spaces", "Read"]], "a gone space's grant adds nothing")

    def test_an_owner_role_is_named_by_the_project_s_shown_name(self):
        # A project whose folder is not its name (syncwalk-mv1bm36p,
        # shown as syncwalk) is owned, and held on, by the name shown.
        import registry
        import users
        name = roles.ensure_owner_role("syncwalk-mv1bm36p")
        roles.set_role("peek", scope="projects", perms={"projects": "read"})
        u = {"name": "o", "role": "user", "roles": [], "projects": ["syncwalk-mv1bm36p"],
             "project_roles": {"syncwalk-mv1bm36p": [name, "peek"]}}
        with mock.patch.object(users, "get", lambda n: u), mock.patch.object(registry, "FILE", "x"), \
                mock.patch.object(registry, "is_project", lambda p: True), \
                mock.patch.object(registry, "label", lambda p: {"syncwalk-mv1bm36p": "syncwalk"}.get(p, p)):
            self.assertEqual(roles.label(name), "Owner of syncwalk")
            got = users.what_may("o")
        self.assertEqual(got["roles"], ["peek on syncwalk", "Owner of syncwalk"])

    def test_an_owner_role_is_every_project_area_and_can_be_cut_back(self):
        name = roles.ensure_owner_role("alpha")
        self.assertEqual(name, "alpha_owner")
        r = roles.get(name)
        self.assertEqual((r["scope"], set(r["perms"])), ("projects", set(roles.PROJECT_AREAS)))
        u = {"name": "o", "role": "user", "roles": [], "projects": ["alpha"], "project_roles": {"alpha": [name]}}
        self.assertTrue(self.g(u, "trash", "alpha"))
        self.assertFalse(self.g(u, "work", "beta"))
        self.assertFalse(self.g(u, "node"), "no global area")
        # Cut back by hand (the operator: FTP taken off an owner role), and
        # not put back by the next ensure.
        perms = dict(r["perms"])
        perms.pop("files")
        roles.set_role(name, "projects", perms, r["note"])
        roles.ensure_owner_role("alpha")
        self.assertNotIn("files", roles.get(name)["perms"])
        self.assertEqual(roles.owner_role_name("2048 game"), "p2048 game_owner")

    def test_a_role_is_a_scope_and_areas(self):
        r = roles.set_role("tester", "projects", {"projects": "write", "containers": "write", "bogus": "write",
                                                  "terminal": "x"})
        self.assertEqual(r["perms"], {"projects": "write", "containers": "write"}, "unknown areas and levels dropped")
        self.assertIn("space areas only", roles.set_role("bad", "projects", {"nodes": "read"})["error"])
        # Given on a project, held there; through the account's own
        # list a role on a project holds nowhere.
        t = {"name": "t", "role": "user", "roles": [], "projects": ["alpha"],
             "project_roles": {"alpha": ["tester"]}}
        self.assertTrue(self.g(t, "docker-write", "alpha"))
        self.assertFalse(self.g(t, "trash", "alpha"), "nothing it did not say")
        self.assertFalse(self.g(t, "docker-write", "beta"), "the space it is given on only")
        listed = {"name": "l", "role": "user", "roles": ["tester"], "projects": ["alpha"]}
        self.assertFalse(self.g(listed, "docker-write", "alpha"), "a space role on the account's list holds nowhere")
        roles.set_role("ops", "global", {"nodes": "write", "jobs": "read"})
        o = {"name": "o", "role": "user", "roles": ["ops"], "projects": []}
        self.assertTrue(self.g(o, "node"))
        self.assertFalse(self.g(o, "jobs"), "read is not write")
        self.assertEqual(roles.summary(o), {"nodes": "write", "jobs": "read"})

    def test_a_global_role_may_hold_its_node_areas_on_named_nodes(self):
        # Making projects on one node.
        r = roles.set_role("creator", "global", {"newprojects": "write", "install": "write", "controller": "read"},
                           only={"newprojects": {"n1": "write"}, "install": {"n1": "write"}})
        self.assertEqual(r["only"], {"newprojects": {"n1": "write"}, "install": {"n1": "write"}})
        c = {"name": "c", "role": "user", "roles": ["creator"], "projects": []}
        self.assertTrue(roles.granted(c, "create", node="n1"))
        self.assertFalse(roles.granted(c, "create", node="n2"), "not a node it names")
        self.assertTrue(roles.granted(c, "create"), "at all: somewhere")
        self.assertTrue(roles.granted(c, "toolchains-write", node="n1"))
        self.assertFalse(roles.granted(c, "toolchains-write", node="n2"))
        self.assertEqual(roles.nodes_for(c, "newprojects"), ["n1"])
        self.assertIsNone(roles.nodes_for(ADMIN, "newprojects"), "admin: every node")
        self.assertEqual(roles.CAP_AREA["create"], ("newprojects", "write"), "its own area, not Controller's")
        self.assertEqual(roles.set_role("p", "projects", {"projects": "read"}, only={"nodes": {"n1": "read"}})["only"], {},
                         "only a Global role names nodes")

    def test_install_configure_and_curate_are_three_areas(self):
        # Install and Configure node by node,
        # Curate the catalog's, which every node shares.
        self.assertEqual(roles.CAP_AREA["toolchains-write"], ("install", "write"))
        self.assertIn("configure", roles.NODE_AREAS)
        self.assertNotIn("curate", roles.NODE_AREAS)
        roles.set_role("tinker", "global", {"install": "write", "configure": "write"}, only={"configure": {"n1": "write"}})
        t = {"name": "t", "role": "user", "roles": ["tinker"], "projects": []}
        self.assertTrue(roles.granted(t, "configure", node="n1"))
        self.assertFalse(roles.granted(t, "configure", node="n2"))
        self.assertTrue(roles.granted(t, "toolchains-write", node="n2"))
        self.assertFalse(roles.granted(t, "curate"))
        self.assertTrue(roles.granted(ADMIN, "curate"), "the built-in administrator holds every area")

    def test_an_area_held_instance_by_instance(self):
        # An area's row opens on its nodes or runners,
        # Read or Write on each.
        r = roles.set_role("ops", "global", {"nodes": "read", "runner": "read", "controller": "read"},
                           only={"nodes": {"n1": "write", "n2": "read"}, "runner": {"n1/a": "read"},
                                 "storage": {}, "controller": {"x": "write"}})
        self.assertEqual(r["only"], {"nodes": {"n1": "write", "n2": "read"}, "runner": {"n1/a": "read"}},
                         "instance areas alone, an empty map dropped")
        self.assertEqual(r["perms"]["nodes"], "write", "the area at the best of its instances")
        o = {"name": "o", "role": "user", "roles": ["ops"], "projects": []}
        self.assertEqual(roles.level_of(o, "nodes", node="n1"), "write")
        self.assertEqual(roles.level_of(o, "nodes", node="n2"), "read")
        self.assertEqual(roles.level_of(o, "nodes", node="n3"), "", "a node it does not name")
        self.assertEqual(roles.level_of(o, "nodes"), "write", "anywhere: the best")
        self.assertTrue(roles.granted(o, "nodes-write", node="n1"))
        self.assertFalse(roles.granted(o, "nodes-write", node="n2"), "read on n2, not write")
        self.assertEqual(roles.level_of(o, "runner", instance="n1/a"), "read")
        self.assertEqual(roles.level_of(o, "runner", instance="n2/a"), "")
        self.assertEqual(roles.nodes_for(o, "nodes"), ["n1", "n2"])
        self.assertEqual(roles.nodes_for(o, "nodes", "write"), ["n1"])
        self.assertEqual(roles.nodes_for(o, "runner"), ["n1/a"])
        roles.set_role("all", "global", {"nodes": "read"})
        o["roles"].append("all")
        self.assertIsNone(roles.nodes_for(o, "nodes"), "a role holding it on every node: every node")
        self.assertEqual(roles.level_of(o, "nodes", node="n3"), "read")

    def test_clusters_held_cluster_by_cluster(self):
        # Clusters asked of each cluster, as Nodes is of each node.
        r = roles.set_role("kube", "global", {"clusters": "read"}, only={"clusters": {"k_a": "write", "k_b": "read"}})
        self.assertEqual(r["only"], {"clusters": {"k_a": "write", "k_b": "read"}})
        k = {"name": "k", "role": "user", "roles": ["kube"], "projects": []}
        self.assertTrue(roles.granted(k, "clusters", instance="k_a"))
        self.assertFalse(roles.granted(k, "clusters", instance="k_b"), "read on k_b, not write")
        self.assertTrue(roles.granted(k, "clusters-read", instance="k_b"))
        self.assertFalse(roles.granted(k, "clusters-read", instance="k_c"), "a cluster it does not name")
        self.assertEqual(roles.nodes_for(k, "clusters", "write"), ["k_a"])

    def test_a_role_given_on_one_project_holds_there_alone(self):
        roles.set_role("releaser", "projects", {"projects": "read", "releases": "write"})
        u = {"name": "r", "role": "user", "roles": [], "projects": ["alpha", "beta"],
             "project_roles": {"beta": ["releaser"]}}
        self.assertTrue(self.g(u, "version", "beta"))
        self.assertFalse(self.g(u, "version", "alpha"), "given on beta, not alpha")
        self.assertTrue(self.g(u, "version"), "at all")

    def test_an_unknown_role_on_an_account_grants_nothing(self):
        ghost = {"name": "g", "role": "gone", "roles": ["gone"], "projects": ["alpha"]}
        self.assertFalse(self.g(ghost, "work", "alpha"))


if __name__ == "__main__":
    unittest.main()


def write_json(p, d, mode=0o644):
    with open(p, "w") as f:
        json.dump(d, f)


class R155(unittest.TestCase):
    """A role on a project given on the project alone, and being on one is
    holding a role there."""
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        roles.configure(state=self.tmp, write_json=write_json)
        import users
        users.configure(state=self.tmp, write_json=write_json)
        self.users = users
        roles.set_role("dev", "projects", {"projects": "write"})
        roles.set_role("ops", "global", {"nodes": "read"})
        with users._lock:
            d = users.load()
            d["users"] = {
                "boss": {"uid": "u_1", "role": "owner", "projects": ["*"]},
                "ann": {"uid": "u_2", "role": "user", "projects": ["alpha", "beta", "gamma"],
                        "roles": ["dev", "ops"], "project_roles": {"gamma": ["dev"]}},
            }
            users._save(d)

    def test_assign_follows_the_roles_and_keeps_kinds_apart(self):
        boss = self.users.get("boss")
        r, st = self.users.assign(boss, "ann", ["ops", "dev"], None)
        self.assertEqual(st, 400)
        self.assertIn("on a space", r["error"])
        r, st = self.users.assign(boss, "ann", None, {"alpha": ["ops"]})
        self.assertEqual(st, 400)
        self.assertIn("holds everywhere", r["error"])
        r, st = self.users.assign(boss, "ann", ["ops"], {"alpha": ["dev"], "beta": [], "gamma": []})
        self.assertEqual(st, 200, r)
        self.assertEqual(self.users.get("ann")["projects"], ["alpha"], "on a space is holding a role there")

    def test_accounts_write_through_a_role_gives_roles_but_not_admin(self):
        # Accounts and roles Write held through a role of one's own
        # gives roles as the administrator does; the built-in admin stays
        # an administrator's.
        roles.set_role("hr", "global", {"accounts": "write"})
        with self.users._lock:
            d = self.users.load()
            d["users"]["hal"] = {"uid": "u_5", "role": "user", "projects": [], "roles": ["hr"]}
            d["users"]["adm"] = {"uid": "u_6", "role": "admin", "projects": []}
            self.users._save(d)
        hal = self.users.get("hal")
        self.assertTrue(self.users.assignable(hal)["admin"])
        # What an account holds already stays through hal's change of it...
        r, st = self.users.assign(hal, "ann", ["ops"], {"gamma": ["dev"]})
        self.assertEqual(st, 200, r)
        # ...and a role on a space is given by somebody who holds its areas there.
        r, st = self.users.assign(hal, "ann", ["ops"], {"alpha": ["dev"]})
        self.assertEqual(st, 403, r)
        self.assertIn("dev holds Spaces on alpha, which you do not hold there", r["error"])
        r, st = self.users.assign(hal, "ann", ["admin"], None)
        self.assertEqual(st, 403, r)
        r, st = self.users.assign(hal, "adm", [], None)
        self.assertEqual(st, 403, r)
        self.assertEqual(self.users.get("adm")["role"], "admin")


    def test_nobody_gives_or_writes_what_they_do_not_hold(self):
        # Accounts and roles Write through a role of one's own was every
        # other area's too: its holder wrote them into a role, or gave
        # themselves a role that held them.
        roles.set_role("hr", "global", {"accounts": "write"})
        with self.users._lock:
            d = self.users.load()
            d["users"]["hal"] = {"uid": "u_5", "role": "user", "projects": [], "roles": ["hr"]}
            d["users"]["bea"] = {"uid": "u_7", "role": "user", "projects": [], "roles": []}
            self.users._save(d)
        hal, boss = self.users.get("hal"), self.users.get("boss")
        # What a role would hold past its maker, by area.
        self.assertEqual(roles.beyond(hal, {"scope": "global", "perms": {"accounts": "write"}}), [])
        self.assertEqual(roles.beyond(hal, {"scope": "global", "perms": {"accounts": "read", "nodes": "read"}}), ["nodes"])
        self.assertEqual(roles.beyond(hal, {"scope": "global", "perms": {}, "only": {"nodes": {"n_1": "write"}}}), ["nodes"])
        self.assertEqual(roles.beyond(hal, "ops"), ["nodes"])
        self.assertEqual(roles.beyond(boss, {"scope": "global", "perms": {"nodes": "write", "accounts": "write"}}), [])
        # Giving: ops to somebody who does not hold it, and to oneself.
        r, st = self.users.assign(hal, "bea", ["ops"], None)
        self.assertEqual(st, 403, r)
        self.assertIn("ops holds Nodes, which you do not hold at that level", r["error"])
        r, st = self.users.assign(hal, "hal", ["hr", "ops"], None)
        self.assertEqual(st, 403, r)
        self.assertEqual(self.users.get("hal")["roles"], ["hr"])
        # What they hold, they give; and an administrator gives anything.
        r, st = self.users.assign(hal, "bea", ["hr"], None)
        self.assertEqual(st, 200, r)
        r, st = self.users.assign(boss, "bea", ["hr", "ops"], None)
        self.assertEqual(st, 200, r)
        # Somebody who holds ops already keeps it through an edit by hal.
        r, st = self.users.assign(hal, "bea", ["hr", "ops"], None)
        self.assertEqual(st, 200, r)


@contextlib.contextmanager
def users_of(users):
    """The accounts as they are kept, to change and write back."""
    with users._lock:
        d = users.load()
        yield d["users"]
        users._save(d)


class WhatAnAccountManagerMayNot(unittest.TestCase):
    """Accounts and roles Write through a role of one's own is not every
    other area with it: its holder gives, takes and changes only what it
    holds itself, on a space as everywhere, one machine or all."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        roles.configure(state=self.tmp, write_json=write_json)
        import users
        users.configure(state=self.tmp, write_json=write_json)
        self.users = users
        roles.set_role("hr", "global", {"accounts": "write"})
        roles.set_role("ops", "global", {"jobs": "write", "controller": "write"})
        roles.set_role("lead", "global", {"accounts": "write", "jobs": "write", "nodes": "read"},
                       only={"jobs": {"n_1": "write"}, "nodes": {"n_1": "write", "n_2": "read"}})
        roles.set_role("reader", "projects", {"projects": "read"})
        roles.set_role("alpha_owner", "projects", dict(roles.OWNER_PERMS))
        with users._lock:
            d = users.load()
            d["users"] = {
                "boss": {"uid": "u_1", "role": "owner", "projects": ["*"]},
                "hal": {"uid": "u_5", "role": "user", "projects": ["alpha"], "roles": ["hr"], "project_roles": {"alpha": ["reader"]}},
                "lee": {"uid": "u_6", "role": "user", "projects": [], "roles": ["lead"]},
                "own": {"uid": "u_8", "role": "user", "projects": ["alpha"], "roles": [], "project_roles": {"alpha": ["alpha_owner"]}},
                "opp": {"uid": "u_9", "role": "user", "projects": [], "roles": ["ops"]},
                "ann": {"uid": "u_2", "role": "user", "projects": ["alpha"], "roles": [], "project_roles": {"alpha": ["reader"]}},
            }
            users._save(d)
        self.hal, self.lee, self.own, self.boss = (users.get(n) for n in ("hal", "lee", "own", "boss"))

    def test_a_role_on_a_space_is_given_by_somebody_who_holds_its_areas_there(self):
        # On alpha with a reader's role, hal gave himself the owner's.
        r, st = self.users.assign(self.hal, "hal", None, {"alpha": ["alpha_owner"]})
        self.assertEqual(st, 403, r)
        self.assertIn("on alpha, which you do not hold there", r["error"])
        self.assertEqual(self.users.get("hal")["project_roles"], {"alpha": ["reader"]})
        r, st = self.users.assign(self.hal, "ann", None, {"alpha": ["alpha_owner"]})
        self.assertEqual(st, 403, r)
        # What he holds there he gives, and what an account holds already stays.
        self.assertEqual(self.users.assign(self.hal, "ann", None, {"alpha": ["reader"]})[1], 200)
        self.assertEqual(roles.beyond(self.hal, "reader", project="alpha"), [])
        self.assertEqual(roles.beyond(self.own, "alpha_owner", project="alpha"), [], "the space's owner gives any role on it")
        self.assertEqual(self.users.assign(self.boss, "ann", None, {"alpha": ["alpha_owner"]})[1], 200)
        self.assertEqual(self.users.assign(self.hal, "ann", None, {"alpha": ["alpha_owner", "reader"]})[1], 200, "kept, not given")

    def test_what_is_not_theirs_to_give_is_named_before_the_press(self):
        # The Roles page's boxes: the ones a Save would refuse are known
        # with their reason before anybody presses.
        known = roles.all_roles()
        got = self.users.not_to_give(self.hal, known, ["alpha"])
        self.assertIn("ops", got["roles"])
        self.assertIn("lead", got["roles"])
        # The built-in Administrator too, its twenty areas said as a count.
        self.assertRegex(got["roles"]["admin"], r"^\d+ areas$")
        self.assertNotIn("user", got["roles"])
        self.assertNotIn("owner", got["roles"])
        self.assertNotIn("hr", got["roles"], "what he holds he gives")
        self.assertRegex(got["roles"]["ops"], "Jobs")
        self.assertEqual(sorted(got["projects"]), ["alpha"])
        self.assertIn("alpha_owner", got["projects"]["alpha"])
        self.assertNotIn("reader", got["projects"]["alpha"])
        # Each is what assign answers for it, newly given.
        for name in got["roles"]:
            self.assertEqual(self.users.assign(self.hal, "ann", [name], None)[1], 403, name)
        self.assertEqual(self.users.assign(self.hal, "ann", ["hr"], None)[1], 200)
        # An administrator, the owner and a space's own owner there are refused nothing; a session is told nothing.
        nothing = {"roles": {}, "projects": {}}
        self.assertEqual(self.users.not_to_give(self.boss, known, ["alpha"]), nothing)
        self.assertEqual(self.users.not_to_give(self.own, known, ["alpha"])["projects"], {})
        self.assertEqual(self.users.not_to_give(None, known, ["alpha"]), nothing)
        self.assertEqual(self.users.not_to_give({"session": "alpha", "name": "hal"}, known, ["alpha"]), nothing)

    def test_an_area_held_on_named_machines_is_not_held_on_every_one(self):
        lee = self.lee
        # Write on one machine made a role with write on all, by one request.
        self.assertEqual(roles.beyond(lee, {"scope": "global", "perms": {"jobs": "write"}}), ["jobs"])
        self.assertEqual(roles.beyond(lee, {"scope": "global", "perms": {"jobs": "read"}}), ["jobs"])
        self.assertEqual(roles.beyond(lee, {"scope": "global", "perms": {"nodes": "read"}}), ["nodes"])
        self.assertEqual(roles.beyond(lee, {"scope": "global", "perms": {"accounts": "write", "jobs": "write", "nodes": "read"}}),
                         ["jobs", "nodes"], "its own role with the machines left out")
        # What it holds machine by machine it gives machine by machine.
        self.assertEqual(roles.beyond(lee, {"scope": "global", "perms": {}, "only": {"jobs": {"n_1": "write"}}}), [])
        self.assertEqual(roles.beyond(lee, {"scope": "global", "perms": {}, "only": {"nodes": {"n_1": "write", "n_2": "read"}}}), [])
        self.assertEqual(roles.beyond(lee, "lead"), [])
        self.assertEqual(roles.beyond(lee, {"scope": "global", "perms": {}, "only": {"nodes": {"n_2": "write"}}}), ["nodes"])
        self.assertEqual(roles.beyond(lee, {"scope": "global", "perms": {}, "only": {"jobs": {"n_2": "write"}}}), ["jobs"])
        self.assertEqual(roles.beyond(lee, {"scope": "global", "perms": {"accounts": "write"}}), [])
        # ...and an administrator holds every one.
        self.assertEqual(roles.beyond(self.boss, {"scope": "global", "perms": {"jobs": "write", "nodes": "write"}}), [])

    def test_an_account_that_holds_more_is_not_changed_removed_or_signed_out(self):
        seen = lambda: set()                                                     # noqa: E731
        for act, req in (("edit", {"name": "opp", "password": "a new password of mine 1"}),
                         ("edit", {"name": "opp", "to": "mine"}), ("edit", {"name": "opp", "profile": {"email": "x@example.invalid"}}),
                         ("remove", {"name": "opp"})):
            with self.subTest(act=act, req=req):
                r = self.users.verb(act, req, seen, me=self.hal)
                self.assertIn("opp holds Controller, Jobs, which you do not hold at that level", r.get("error", ""), r)
        self.assertIn("opp holds", self.users._verb_refused("device-signout", {"name": "opp"}, self.hal))
        self.assertTrue(self.users.get("opp"), "still there")
        # An account that holds no more than he does is his to change, and every one is an administrator's.
        self.assertEqual(self.users._verb_refused("edit", {"name": "ann"}, self.hal), "")
        self.assertEqual(self.users._verb_refused("remove", {"name": "ann"}, self.hal), "")
        self.assertEqual(self.users._verb_refused("edit", {"name": "opp"}, self.boss), "")

    def test_a_spaces_owner_and_whoever_holds_more_on_one_space_is_not_changed(self):
        import membership
        membership.configure(state=self.tmp, write_json=write_json)
        no = lambda name, act="edit": self.users._verb_refused(act, {"name": name, "password": "a new password of mine 1"}, self.hal)   # noqa: E731
        for act in ("edit", "remove", "device-signout"):
            with self.subTest(act=act):
                self.assertRegex(no("own", act), r"^own holds .* on alpha, which you do not hold there at that level: an administrator")
        self.assertEqual(no("ann"), "", "ann holds on alpha what hal holds there")
        # A role on a space hal is not on at all.
        with users_of(self.users) as d:
            d["ann"]["project_roles"] = {"beta": ["reader"]}
        self.assertIn("ann holds Spaces on beta", no("ann"))
        # One that owns a space, or is on an invite-only one hal is not on, whatever its roles say.
        with users_of(self.users) as d:
            d["ann"]["project_roles"] = {}
        write_json(os.path.join(self.tmp, "project-owners.json"), {"projects": {"gamma": {"owner": "u_2"}}})
        self.assertIn("ann is on gamma, which is not yours to give", no("ann"))
        write_json(os.path.join(self.tmp, "project-owners.json"), {"projects": {"delta": {"owner": "u_1", "invite_only": True}}})
        self.assertEqual(no("ann"), "")
        with users_of(self.users) as d:
            d["ann"]["projects"] = ["alpha", "delta"]
        self.assertIn("ann is on delta", no("ann"))
        # Their own account is theirs, and an administrator changes any of them.
        self.assertEqual(self.users._verb_refused("edit", {"name": "own"}, self.own), "")
        self.assertEqual(self.users._verb_refused("edit", {"name": "ann"}, self.boss), "")

    def test_the_owner_and_an_administrator_are_not_signed_out_by_an_account_manager(self):
        with users_of(self.users) as d:
            d["adm"] = {"uid": "u_7", "role": "admin", "projects": ["*"]}
        adm = self.users.get("adm")
        self.assertIn("the owner's alone", self.users._verb_refused("device-signout", {"name": "boss"}, self.hal))
        self.assertIn("the owner's alone", self.users._verb_refused("device-signout", {"name": "boss"}, adm))
        self.assertIn("an administrator's to change", self.users._verb_refused("device-signout", {"name": "adm"}, self.hal))
        self.assertEqual(self.users._verb_refused("device-signout", {"name": "adm"}, self.boss), "")
        self.assertEqual(self.users._verb_refused("device-signout", {"name": "ann"}, self.hal), "")

    def test_the_other_door_to_an_accounts_roles_is_shut(self):
        # The account dialog's Save took a list of roles and set it, nothing asked.
        r = self.users.verb("edit", {"name": "hal", "roles": ["user", "hr", "ops"]}, lambda: set(), me=self.hal)
        self.assertIn("given on the Roles page", r.get("error", ""), r)
        self.assertEqual(self.users.get("hal")["roles"], ["hr"])
        self.assertFalse(hasattr(self.users, "set_roles"))
        r = self.users.verb("edit", {"name": "ann", "roles": []}, lambda: set(), me=self.boss)
        self.assertIn("given on the Roles page", r.get("error", ""), "for an administrator too: one door")

    def test_a_role_that_holds_more_is_not_changed_removed_or_loosened(self):
        hal = self.hal
        for name, said in (("admin", "built in"), ("owner", "built in"), ("ops", "ops holds Controller, Jobs"),
                           ("alpha_owner", "alpha_owner holds")):
            with self.subTest(role=name):
                self.assertIn(said, self.users.role_refused(hal, name))
        self.assertEqual(self.users.role_refused(hal, "hr"), "", "one that holds what he holds")
        self.assertEqual(self.users.role_refused(hal, "not-a-role"), "", "a new one is judged by what it would hold")
        for name in ("admin", "ops", "hr"):
            self.assertEqual(self.users.role_refused(self.boss, name), "")
        self.assertEqual(self.users.role_refused(None, "ops"), "", "the shell at the console")
        # ...and the server asks it before each of the three.
        import inspect
        import server
        body = inspect.getsource(server.Handler._roles)
        self.assertEqual(body.count("users.role_refused("), 2)
        self.assertIn('act in ("two-factor", "remove")', body)
        self.assertIn('users._verb_refused("device-signout", req, me)', inspect.getsource(server.Handler._users))


class SessionAndAccount(unittest.TestCase):
    """A session does no more than the account behind it:
    its own rules, and its account's roles on the project."""

    def setUp(self):
        import users
        self.users = users
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        wj = lambda p, d, mode=0o644: open(p, "w").write(json.dumps(d))  # noqa: E731
        roles.configure(state=self.tmp, write_json=wj)
        users.configure(state=self.tmp, write_json=wj)
        roles.set_role("reader", "projects", {"projects": "read"})
        roles.set_role("worker", "projects", {"projects": "write"})
        with users._lock:
            d = users.load()
            d["users"] = {"boss": {"uid": "u_1", "role": "owner", "projects": ["alpha"]},
                          "ann": {"uid": "u_3", "role": "user", "projects": ["alpha", "beta"], "roles": [],
                                  "project_roles": {"alpha": ["reader"], "beta": ["worker"]}},
                          "nobody": {"uid": "u_4", "role": "user", "projects": ["alpha"], "roles": []}}
            users._save(d)

    def sess(self, uid, project, reads=()):
        return {"name": f"session:{project}", "kind": "session", "role": "session", "projects": [project, *reads],
                "session": project, "seat": uid, "reads": list(reads)}

    def test_a_session_is_held_to_its_accounts_roles(self):
        may = self.users.may
        self.assertEqual(may(self.sess("u_3", "beta"), "work", "beta"), "", "the account works on beta")
        why = may(self.sess("u_3", "alpha"), "work", "alpha")
        self.assertIn("ann's roles give no Spaces Write on alpha", why)
        self.assertIn("a session does no more than its account", why)
        self.assertEqual(may(self.sess("u_3", "alpha"), "read", "alpha"), "", "...though it reads there")
        self.assertEqual(may(self.sess("u_1", "alpha"), "work", "alpha"), "", "the owner's session as ever")

    def test_what_was_the_administrators_is_never_a_sessions(self):
        # These are roles' to give; the owner's own session still
        # reaches none of them.
        for action, project in (("settings", "alpha"), ("signing", "alpha"), ("controller", None),
                                ("controller-read", None), ("nodes-write", None), ("containers-read", None)):
            why = self.users.may(self.sess("u_1", "alpha"), action, project)
            self.assertIn("a person's, not a session's", why, action)
        self.assertEqual(self.users.may(self.users.get("boss"), "settings", "alpha"), "", "...while the person does")

    def test_a_project_it_reads_needs_the_account_to_read_it(self):
        may = self.users.may
        self.assertEqual(may(self.sess("u_3", "beta", reads=("alpha",)), "read", "alpha"), "")
        self.assertIn("nobody's roles give no Spaces Read on alpha",
                      may(self.sess("u_4", "alpha"), "read", "alpha"))

    def test_a_person_without_a_role_may_do_nothing(self):
        self.assertIn("your roles give no Spaces Write on alpha",
                      self.users.may(self.users.get("nobody"), "work", "alpha"))
