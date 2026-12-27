"""A dial for something of the space's is one switch on the space: a
repository sets apart only what acts on it (its tree, git host, releases).
Migration 0048 takes off the overrides of the others, the space's value
standing, and says what went to each administrator once."""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import prefs  # noqa: E402
import registry  # noqa: E402
import repos  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "m0048", os.path.join(os.path.dirname(HERE), "statemigrations", "0048_space_dials_are_the_spaces.py"))
m0048 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m0048)


def write_json(path, doc, mode=0o644):
    Path(path).write_text(json.dumps(doc), encoding="utf-8")


class TheMigration(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.state, True)

    def put(self, name, doc):
        (self.state / name).write_text(json.dumps(doc), encoding="utf-8")

    def read(self, name):
        return json.loads((self.state / name).read_text(encoding="utf-8"))

    def test_an_override_of_a_space_dial_goes_and_one_of_a_repository_dial_stays(self):
        self.put("claude-prefs.json", {"projects": {
            "app": {"makevms": "deny", "gate": {"roadmap": "deny", "settings": "ask"}, "release": "deny",
                    "gitpol": {"main": "allow"},
                    "overrides": ["makevms", "gate.roadmap", "gate.settings", "release", "gitpol.main"]},
            "web": {"overrides": ["sign"], "sign": "auto"}}})
        self.put("projects.json", {"projects": {"app": {"name": "Shop app", "state": "live"}}})
        self.put("users.json", {"users": {"ann": {"uid": "u_0000000a", "role": "owner"},
                                          "bob": {"uid": "u_0000000b", "role": "user"}}})
        m0048.run({"state": str(self.state)})
        recs = self.read("claude-prefs.json")["projects"]
        self.assertEqual(recs["app"]["overrides"], ["gate.settings", "release", "gitpol.main"])
        self.assertEqual(recs["web"]["overrides"], ["sign"], "a repository's own dial is untouched")
        said = self.read("notices/u_0000000a.json")
        self.assertEqual(len(said), 1)
        self.assertIn("Shop app's Make VMs (deny)", said[0]["text"])
        self.assertIn("Shop app's Add to roadmap (deny)", said[0]["text"])
        self.assertNotIn("release", said[0]["text"].split("standing:")[1].lower().replace("releases", ""))
        self.assertFalse((self.state / "notices" / "u_0000000b.json").exists(), "only an administrator is told")
        # Run again: nothing more to take off, nothing said twice.
        m0048.run({"state": str(self.state)})
        self.assertEqual(len(self.read("notices/u_0000000a.json")), 1)

    def test_a_space_of_one_repository_keeps_what_it_set_as_the_spaces(self):
        self.put("claude-prefs.json", {"projects": {
            "solo": {"gate": {"roadmap": "ask"}, "makevms": "auto", "overrides": ["gate.roadmap", "makevms"]},
            "solo-2": {"gate": {"wiki": "deny"}},
            "app": {"makevms": "deny", "overrides": ["makevms"]}, "web": {}}})
        self.put("project-repos.json", {"projects": {"solo-2": {"members": ["solo"]},
                                                     "shop": {"members": ["app", "web"]}}})
        self.put("users.json", {"users": {"ann": {"uid": "u_0000000a", "role": "owner"}}})
        m0048.run({"state": str(self.state)})
        recs = self.read("claude-prefs.json")["projects"]
        self.assertEqual(recs["solo"]["overrides"], [])
        self.assertEqual(recs["solo-2"]["gate"], {"wiki": "deny", "roadmap": "ask"}, "lifted beside what the space had")
        self.assertEqual(recs["solo-2"]["makevms"], "auto")
        self.assertNotIn("shop", recs, "a space of several keeps its own value")
        said = self.read("notices/u_0000000a.json")[0]["text"]
        self.assertIn("app's Make VMs (deny)", said)
        self.assertNotIn("solo", said, "nothing the person chose changed, so nothing is said")

    def test_nothing_to_take_off_writes_nothing(self):
        self.put("claude-prefs.json", {"projects": {"app": {"overrides": ["kube"], "kube": "auto"}}})
        before = (self.state / "claude-prefs.json").read_text()
        m0048.run({"state": str(self.state)})
        self.assertEqual((self.state / "claude-prefs.json").read_text(), before)
        self.assertFalse((self.state / "notices").exists())
        m0048.run({"state": str(self.state / "nowhere")})

    def test_the_migration_keeps_what_prefs_lets_a_repository_set_apart(self):
        # Written out in the migration, as the module stood at state 48.
        now = set(prefs.OVERRIDABLE) | {p for p in prefs._dial_parts() if p.startswith("gate.")}
        self.assertEqual(now, m0048.KEPT)
        self.assertTrue(all(p.startswith(m0048.KEPT_DICTS) or p.startswith("gate.") for p in prefs._dial_parts()))


class TheSpaceSwitch(unittest.TestCase):
    """A repository's door: a space dial saved there is the space's, a
    repository dial its own override."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        ws = Path(self.tmp) / "ws"
        for n in ("app", "server"):
            (ws / n).mkdir(parents=True)
        registry.configure(state=self.tmp, workspace=ws, write_json=write_json)
        registry.sync()
        repos.configure(state=self.tmp, write_json=write_json, registry=registry)
        prefs.configure(write_json=write_json, state=self.tmp)
        prefs.configure_repos(project_of=repos.project_of, members=repos.members, is_repos=registry.is_repos)
        self.addCleanup(lambda: prefs.__dict__.update(_repos=None))
        got = repos.create("Shop")
        for d in ("app", "server"):
            self.assertTrue(repos.add(got["key"], d).get("ok"))

    def test_a_space_dial_from_a_repository_door_is_the_spaces(self):
        prefs.set_prefs("app", makevms="auto", gate={"roadmap": "deny"})
        for n in ("app", "server"):
            got = prefs.get(n)
            self.assertEqual((got["makevms"], got["gate"]["roadmap"]), ("auto", "deny"), n)
            self.assertNotIn("makevms", got["overrides"])
            self.assertNotIn("makevms", got["repo_dials"])

    def test_a_repository_dial_is_its_own(self):
        prefs.set_prefs("app", release="auto", gate={"settings": "deny"})
        self.assertEqual((prefs.get("app")["release"], prefs.get("app")["gate"]["settings"]), ("auto", "deny"))
        self.assertEqual((prefs.get("server")["release"], prefs.get("server")["gate"]["settings"]), ("ask", "auto"))
        self.assertIn("gate.settings", prefs.get("app")["repo_dials"])

    def test_a_space_dial_cannot_be_set_apart(self):
        r = prefs._set_prefs("app", overrides={"makevms": True})
        self.assertIn("not a dial a repository may set apart", r.get("error", ""))
        r = prefs._set_prefs("app", overrides={"gate.wiki": True})
        self.assertIn("not a dial a repository may set apart", r.get("error", ""))

    def test_an_override_left_from_before_is_not_read(self):
        prefs.set_prefs("app", scope="project", makevms="auto")
        d = json.loads(Path(prefs.FILE).read_text())
        d["projects"].setdefault("app", {}).update(makevms="deny", overrides=["makevms"])
        Path(prefs.FILE).write_text(json.dumps(d))
        self.assertEqual(prefs.get("app")["makevms"], "auto")


if __name__ == "__main__":
    unittest.main()
