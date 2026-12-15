"""A carried coding agent is proven by a walk of its own folder as it
stands: a result for another copy, an edited manifest or a walk that
missed a step proves nothing; one named as unproven is kept only where
dev features are on; and a release is refused while one is neither."""
import datetime
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import proofs  # noqa: E402
import server  # noqa: E402
import version  # noqa: E402


def result(name, digest, **more):
    out = {"walk": "agent-walk", "rev": 2, "agent": name, "at": "2026-12-14T22:00:00.000Z", "aerieos": "0.9.0-dev.7412+0994032",
           "ok": True, "steps": [{"name": "start", "ok": True}, {"name": "tree", "ok": True}],
           "pack": {"installed": True, "program": "1.0", "url": f"bundled:{name}", "commit": "a" * 40, "path": "", "bundled": digest}}
    out.update(more)
    return out


class Tree(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.packs, self.kept = self.tmp / "packs" / "agents", self.tmp / "config" / "proofs"
        self.kept.mkdir(parents=True)
        for name in ("harrier", "linnet"):
            (self.packs / name).mkdir(parents=True)
            (self.packs / name / "bbtool.json").write_text(json.dumps({"name": name}))
            (self.packs / name / "install.sh").write_text("true\n")
        self.say()

    def say(self, **unproven):
        (self.kept / "carried.json").write_text(json.dumps({"folder": "packs/agents", "unproven": unproven}))

    def keep(self, name, **more):
        (self.kept / f"{name}.json").write_text(json.dumps(result(name, proofs.folder_digest(self.packs / name), **more)))

    def standing(self):
        return {n: (state, words) for n, state, words in proofs.carried(self.packs, self.kept)}


class Carried(Tree):
    def test_a_walk_of_the_folder_as_it_stands_proves_it(self):
        self.keep("harrier")
        got = self.standing()
        self.assertEqual(got["harrier"], ("proven", "agent-walk/2 on 0.9.0-dev.7412+0994032"))
        self.assertEqual(got["linnet"], ("unproven", "no walk's result is kept for it"))

    def test_a_manifest_edited_after_its_walk_is_unproven_again(self):
        self.keep("harrier")
        (self.packs / "harrier" / "bbtool.json").write_text(json.dumps({"name": "harrier", "more": 1}))
        state, words = self.standing()["harrier"]
        self.assertEqual(state, "unproven")
        self.assertIn("another copy of the pack", words)

    def test_a_walk_that_missed_or_was_of_another_agent_proves_nothing(self):
        d = proofs.folder_digest(self.packs / "harrier")
        self.assertIn("tree", proofs.refused(result("harrier", d, ok=False, steps=[{"name": "tree", "ok": False}]), "harrier", d))
        self.assertIn("did not pass", proofs.refused(result("harrier", d, steps=[{"name": "tree", "ok": False}]), "harrier", d), "every step is read, not the verdict alone")
        self.assertIn("not of harrier", proofs.refused(result("linnet", d), "harrier", d))
        self.assertIn("walk it again", proofs.refused(result("harrier", d, rev=1), "harrier", d))
        self.assertEqual(proofs.refused(result("harrier", d), "harrier", d), "")

    def test_one_named_as_unproven_is_dev_only_with_its_reason(self):
        self.say(linnet="no account to walk it with yet")
        self.assertEqual(self.standing()["linnet"], ("dev-only", "no account to walk it with yet"))
        self.assertEqual(proofs.dev_only(self.kept), frozenset({"linnet"}))
        # ...and once it is walked, it is proven whatever the list says.
        self.keep("linnet")
        self.assertEqual(self.standing()["linnet"][0], "proven")

    def test_a_kept_proof_holds_the_verdicts_and_nothing_the_walk_saw(self):
        d = proofs.folder_digest(self.packs / "harrier")
        raw = result("harrier", d, space="hello", ended=[[1, {"ok": True}]])
        raw["steps"][1]["saw"] = {"said": "/workspace/.worktrees/hello/u_0a1b2c3d-harrier-2", "tail": ["ann@example.org"]}
        raw["pack"]["node"] = "somebody's-machine"
        kept = proofs.kept_form(raw)
        self.assertEqual(proofs.refused(kept, "harrier", d), "", "it proves what the whole result proved")
        text = json.dumps(kept)
        for private in ("u_0a1b2c3d", "ann@example.org", "somebody's-machine", "hello"):
            self.assertNotIn(private, text)
        self.assertEqual(kept["steps"], [{"name": "start", "ok": True}, {"name": "tree", "ok": True}])

    def test_the_digest_is_the_one_a_carried_pack_is_kept_under(self):
        import hashlib                                          # noqa: PLC0415
        seen = hashlib.sha256()
        for rel in ("bbtool.json", "install.sh"):
            seen.update(rel.encode() + b"\0" + (self.packs / "harrier" / rel).read_bytes() + b"\0")
        self.assertEqual(proofs.folder_digest(self.packs / "harrier"), seen.hexdigest())


class Release(Tree):
    def gate(self):
        with mock.patch.object(version, "root", lambda project: self.tmp), \
                mock.patch.object(version, "release_rule", lambda project, rule: "config/proofs" if rule == "proofs" else ""):
            return version.unproven_carried("app", "")

    def test_a_release_waits_for_each_carried_agent_to_be_proven_or_named(self):
        self.keep("harrier")
        why = self.gate()
        self.assertIn("linnet (no walk's result is kept for it)", why)
        self.assertNotIn("harrier", why)
        self.say(linnet="no account to walk it with yet")
        self.assertEqual(self.gate(), "")
        self.keep("linnet")
        self.say()
        self.assertEqual(self.gate(), "")

    def test_a_tree_that_names_no_such_rule_is_not_held_to_it(self):
        with mock.patch.object(version, "root", lambda project: self.tmp), mock.patch.object(version, "release_rule", lambda project, rule: ""):
            self.assertEqual(version.unproven_carried("app", ""), "")


class EachRelease(Tree):
    """A coding agent is walked again for each release; what else a tree
    carries is walked when it is added or changed, and not again."""

    def test_a_walk_made_before_the_last_release_does_not_prove_an_agent_for_the_next(self):
        self.keep("harrier")
        self.keep("linnet")
        (self.kept / "carried.json").write_text(json.dumps({"folders": ["packs/agents"], "each_release": ["packs/agents"], "unproven": {}}))
        at = json.loads((self.kept / "harrier.json").read_text())["at"]
        day = lambda n: (proofs._when(at) + datetime.timedelta(days=n)).isoformat()  # noqa: E731
        states = lambda since: {n: (st, w) for n, st, w in proofs.carried_all(self.tmp, self.kept, since, "v1.2.3")}  # noqa: E731
        self.assertEqual(states(day(-1))["harrier"][0], "proven")
        self.assertEqual(states("")["harrier"][0], "proven", "a tree with no release yet")
        late = states(day(1))["harrier"]
        self.assertEqual(late[0], "unproven")
        self.assertIn("before the last release (v1.2.3)", late[1])
        # A folder the list does not walk for each release is not held to the day.
        (self.kept / "carried.json").write_text(json.dumps({"folders": ["packs/agents"], "unproven": {}}))
        self.assertEqual(states(day(1))["harrier"][0], "proven")


class Start(unittest.TestCase):
    def kept_at_start(self, dev):
        kept = []
        with mock.patch.object(server.agents, "bundled_ids", lambda: ("harrier", "linnet")), \
                mock.patch.object(server.proofs, "dev_only", lambda: frozenset({"linnet"})), \
                mock.patch.object(server.settings, "get", lambda k: dev if k == "offer_unvetted" else None), \
                mock.patch.object(server.toolpacks, "keep_bundled", lambda folder: kept.append(Path(folder).name) or {"ok": True, "kept": False}):
            server._keep_bundled_agents()
        return kept

    def test_an_unproven_carried_agent_is_kept_only_with_dev_features_on(self):
        self.assertEqual(self.kept_at_start(False), ["harrier"])
        self.assertEqual(self.kept_at_start(True), ["harrier", "linnet"])


class Services(unittest.TestCase):
    """A service a release carries is held as a carried agent is: by the
    digest of its pack as the build says it, which is its folder's."""

    def test_a_service_s_digest_is_its_folder_s_in_the_tree(self):
        import services  # noqa: PLC0415
        root = Path(proofs.DIR).parents[1]
        for kind in services.KINDS:
            name = services.module(kind).pack()["name"]
            self.assertEqual(services.digest(kind), proofs.folder_digest(root / "packs" / "services" / name), name)

    def test_one_nobody_has_proven_is_offered_only_where_it_is_held_already(self):
        import services  # noqa: PLC0415
        name = services.module("k3s").pack()["name"]
        listed = lambda held, there: [r["manifest"]["name"] for r in self.rows(services, held, there)]  # noqa: E731
        self.assertIn(name, listed((), False))
        self.assertNotIn(name, listed((name,), False))
        self.assertIn(name, listed((name,), True), "a node that holds it still lists it, to manage and remove")

    def rows(self, services, held, there):
        with mock.patch.object(services, "deployed", lambda kind, nid: there), \
                mock.patch.object(services.module("k3s"), "service_row", lambda nid: {}, create=True), \
                mock.patch.object(services.module("router"), "service_row", lambda nid: {}, create=True):
            return services.rows("n_1", held=held)

    def test_a_service_s_walk_is_a_walk_that_proves_a_carried_pack(self):
        r = {"walk": "service-walk", "rev": 1, "agent": "kestrel", "at": "2026-12-15T02:00:00.000Z", "aerieos": "0.9.0-dev.7420", "ok": True,
             "steps": [{"name": "installed", "ok": True}, {"name": "use", "ok": True}], "pack": {"kind": "service", "installed": True, "bundled": "d" * 64}}
        self.assertEqual(proofs.refused(r, "kestrel", "d" * 64), "")
        self.assertIn("another copy", proofs.refused(r, "kestrel", "e" * 64))
        self.assertEqual(proofs.kept_form(r)["pack"], {"kind": "service", "installed": True, "bundled": "d" * 64})


class Recipes(Tree):
    """A toolchain recipe the tree carries is the catalog's pin it was
    taken from, and proven where that pin is."""

    def recipe(self, name, doc):
        d = self.tmp / "packs" / "official" / name
        d.mkdir(parents=True)
        (d / "bbtool.json").write_text(json.dumps(doc))
        return proofs.recipe_digest(doc)

    def took(self, **rows):
        (self.kept / "recipes.json").write_text(json.dumps({"recipes": rows}))

    def standing(self):
        return {n: (state, words) for n, state, words in proofs.recipes(self.tmp / "packs" / "official", self.kept)}

    def test_one_taken_from_a_proven_pin_is_proven_until_it_changes(self):
        d = self.recipe("kite", {"name": "kite", "shipped": {"rev": 2}})
        self.took(kite={"commit": "a" * 40, "sha256": d, "proof": {"walk": "pack-walk/1", "aerieos": "0.9.0-dev.7420"}})
        self.assertEqual(self.standing()["kite"], ("proven", "pack-walk/1 on 0.9.0-dev.7420"))
        self.recipe_again("kite", {"name": "kite", "shipped": {"rev": 3}})
        self.assertIn("changed since it was taken", self.standing()["kite"][1])

    def recipe_again(self, name, doc):
        (self.tmp / "packs" / "official" / name / "bbtool.json").write_text(json.dumps(doc))

    def test_one_from_an_unproven_pin_or_from_no_pin_is_unproven_or_named(self):
        d = self.recipe("kite", {"name": "kite"})
        self.recipe("tern", {"name": "tern"})
        self.took(kite={"commit": "a" * 40, "sha256": d})
        got = self.standing()
        self.assertEqual(got["kite"][0], "unproven")
        self.assertIn("is not proven", got["kite"][1])
        self.assertIn("not taken from a pin", got["tern"][1])
        (self.kept / "carried.json").write_text(json.dumps({"folders": [], "recipes": "packs/official", "unproven": {"tern": "it needs a machine nobody has"}}))
        self.assertEqual(self.standing()["tern"], ("dev-only", "it needs a machine nobody has"))
        self.assertEqual([n for n, state, _w in proofs.carried_all(self.tmp, self.kept) if state == "unproven"], ["kite"])

    def test_the_digest_is_of_the_words_not_the_layout(self):
        self.assertEqual(proofs.recipe_digest({"b": 1, "a": "é"}), proofs.recipe_digest(json.loads('{"a": "\\u00e9",\n "b": 1}')))


class Library(unittest.TestCase):
    def test_a_shipped_toolchain_nobody_has_proven_is_listed_only_where_it_is_installed(self):
        import library  # noqa: PLC0415
        item = lambda inst: {"items": [{"name": "kite:tail", "label": "Kite", "installed": inst}]}  # noqa: E731
        names = lambda tc, held: [r["name"] for r in library.rows(tc, [], None, None, held=held)]  # noqa: E731
        self.assertEqual(names(item(False), ()), ["kite:tail"])
        self.assertEqual(names(item(False), ("kite-tail",)), [])
        self.assertEqual(names(item(True), ("kite-tail",)), ["kite:tail"])


class ThisTree(unittest.TestCase):
    def test_the_tree_s_own_list_names_its_folders_and_reasons(self):
        said = proofs.said()
        self.assertEqual(said.get("folders"), ["packs/agents", "packs/services"])
        self.assertTrue(all(len(why) > 20 for why in said["unproven"].values()), said)

    def test_a_list_that_names_one_folder_is_read_as_that(self):
        import tempfile  # noqa: PLC0415
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "carried.json").write_text(json.dumps({"folder": "packs/agents", "unproven": {}}))
            self.assertEqual(proofs.said(d)["folders"], ["packs/agents"])


if __name__ == "__main__":
    unittest.main()
