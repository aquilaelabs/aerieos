"""Every compose file in a project, each sent to Docker on its own:
which files are found, the folder each one's compose
calls run in, and the name Send offers, named for what the project is called
now rather than its folder."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import devapp  # noqa: E402


def write_json(path, d):
    with open(path, "w") as f:
        json.dump(d, f)


class ComposeFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="composefiles-"))
        self.was = {k: getattr(devapp, k, None) for k in
                    ("WORKSPACE", "STATE", "FILE", "OWNERS", "ENVDIR", "write_json", "label_of")}
        ws, st = self.tmp / "ws", self.tmp / "state"
        st.mkdir()
        devapp.configure(workspace=ws, state=st, write_json=write_json)
        p = ws / "Clatter-Detector"
        for rel in ("docker-compose.yml", "docker-compose.prod.yml", "docker-compose.override.yml",
                    "site/compose.yaml", "api/v2/compose.yml", "node_modules/x/compose.yml",
                    "a/b/c/d/compose.yml", ".hidden/compose.yml", "notes.yml",
                    "deploy/containers/admin.compose.yml", "deploy/containers/admin.env.example"):
            (p / rel).parent.mkdir(parents=True, exist_ok=True)
            (p / rel).write_text("services: {}\n")
        (p / "site" / ".env.example").write_text("SITE=1\n")
        (p / ".env.example").write_text("ROOT=1\n")
        os.symlink(p / "site" / "compose.yaml", p / "linked-compose.yml")
        self.p = p

    def tearDown(self):
        for k, v in self.was.items():
            setattr(devapp, k, v)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_every_compose_file_is_found_the_roots_own_first(self):
        self.assertEqual(devapp.compose_files("Clatter-Detector"),
                         ["docker-compose.yml", "docker-compose.prod.yml", "api/v2/compose.yml",
                          "deploy/containers/admin.compose.yml", "site/compose.yaml"])

    def test_an_override_a_link_a_skipped_folder_and_too_deep_are_not(self):
        got = devapp.compose_files("Clatter-Detector")
        for no in ("docker-compose.override.yml", "linked-compose.yml", "node_modules/x/compose.yml",
                   "a/b/c/d/compose.yml", ".hidden/compose.yml", "notes.yml"):
            self.assertNotIn(no, got)

    def test_a_container_made_from_a_file_in_a_folder_runs_compose_there(self):
        r = devapp.create_instance("Clatter-Detector", "site", compose="site/compose.yaml")
        self.assertTrue(r.get("ok"), r)
        self.assertEqual(devapp.compose_file("Clatter-Detector", "site"), self.p / "site" / "compose.yaml")
        argv = devapp._compose("Clatter-Detector", "site", "config")
        self.assertEqual(argv[argv.index("--project-directory") + 1], str(self.p / "site"))
        self.assertEqual(devapp.example_file("Clatter-Detector", "site"), self.p / "site" / ".env.example")
        r = devapp.create_instance("Clatter-Detector", "api", compose="api/v2/compose.yml")
        self.assertTrue(r.get("ok"), r)
        self.assertFalse(devapp.example_file("Clatter-Detector", "api").is_file(),
                         "a folder with no example of its own does not take the root's")
        self.assertEqual(devapp.missing_env("Clatter-Detector", "api"), [])
        # ...and the project's own container stays on the root's file.
        argv = devapp._compose("Clatter-Detector", devapp.MAIN, "config")
        self.assertEqual(argv[argv.index("--project-directory") + 1], str(self.p))
        self.assertEqual(devapp.compose_file("Clatter-Detector"), self.p / "docker-compose.yml")

    def test_a_file_that_is_not_one_of_its_compose_files_is_refused(self):
        for bad in ("../other/compose.yml", "notes.yml", "linked-compose.yml"):
            r = devapp.create_instance("Clatter-Detector", "x", compose=bad)
            self.assertIn("has no compose file", r.get("error", ""), bad)

    def test_send_offers_the_shown_name_with_the_files_folder_or_variant(self):
        devapp.label_of = lambda p: "Tundra Lens" if p == "Clatter-Detector" else p
        self.assertEqual(devapp.send_name("Clatter-Detector"), "tundra-lens")
        self.assertEqual(devapp.send_name("Clatter-Detector", "site/compose.yaml"), "tundra-lens-site")
        self.assertEqual(devapp.send_name("Clatter-Detector", "docker-compose.prod.yml"), "tundra-lens-prod")
        self.assertEqual(devapp.send_name("Clatter-Detector", "deploy/containers/admin.compose.yml"), "tundra-lens-admin",
                         "a file named for its service is named by that alone")
        devapp.create_instance("Clatter-Detector", "tundra-lens-site", compose="site/compose.yaml")
        self.assertEqual(devapp.send_name("Clatter-Detector", "site/compose.yaml"), "tundra-lens-site-2")

    def test_a_project_never_renamed_is_offered_its_own_container_first(self):
        devapp.label_of = lambda p: p
        self.assertEqual(devapp.send_name("Clatter-Detector"), "Clatter-Detector")


    def test_a_file_compose_cannot_read_says_what_compose_said(self):
        """The Artifacts row carried "compose cannot read it" and nothing of
        why: compose's own last lines go with it."""
        was = devapp._run
        devapp._run = lambda *a, **k: {"code": 15, "out": "noise\nservice \"web\" refers to undefined network front: invalid compose space"}
        try:
            self.assertIsNone(devapp._config("Clatter-Detector"))
            self.assertIn("undefined network front", devapp.config_error())
            devapp._run = lambda *a, **k: {"code": 0, "out": "{}"}
            self.assertEqual(devapp._config("Clatter-Detector"), {})
            self.assertEqual(devapp.config_error(), "", "a read that worked clears it")
        finally:
            devapp._run = was

    def test_a_variable_the_file_requires_is_a_need_not_a_fault(self):
        """${ADMIN_TOKEN:?...} stops compose before Send has made an env
        (a file under deploy/ that asks for a secret): named as needed, once each."""
        f = self.p / "deploy" / "vps" / "compose.yml"
        f.parent.mkdir(parents=True)
        f.write_text("services:\n  r:\n    environment:\n      A: ${ADMIN_TOKEN:?set it}\n"
                     "      B: ${UI_PASSWORD?set}\n      C: ${ADMIN_TOKEN:?again}\n      D: ${OPTIONAL:-x}\n")
        with devapp.composing("deploy/vps/compose.yml"):
            self.assertEqual(devapp.insisted_vars("Clatter-Detector"), ["ADMIN_TOKEN", "UI_PASSWORD"])

    # What compose prints for a file that mounts from plain variables nothing
    # has set: a warning each, then what the blank broke.
    UNSET = ('time="2026-12-01T08:38:23Z" level=warning msg="The \\"PLEX_LIBRARY_PATH\\" variable is not set. Defaulting to a blank string."\n'
             'time="2026-12-01T08:38:23Z" level=warning msg="The \\"TAUTULLI_APPDATA\\" variable is not set. Defaulting to a blank string."\n'
             'time="2026-12-01T08:38:23Z" level=warning msg="The \\"TAUTULLI_APPDATA\\" variable is not set. Defaulting to a blank string."\n'
             "invalid spec: :/library:rw: empty section between colons\n")

    def test_what_compose_said_is_a_sentence_and_the_unset_variables_are_named_apart(self):
        """A row carried compose's warnings whole, timestamps and levels
        and all, after the words "a mistake in it"."""
        said, unset = devapp._compose_said(self.UNSET)
        self.assertEqual(said, "invalid spec: :/library:rw: empty section between colons")
        self.assertEqual(unset, ["PLEX_LIBRARY_PATH", "TAUTULLI_APPDATA"], "in compose's order, once each")
        said, unset = devapp._compose_said('time="2026-12-01T08:38:23Z" level=error msg="no such \\"thing\\" here"\n')
        self.assertEqual((said, unset), ('no such "thing" here', []), "a log line is read without its time and level")
        was = devapp._run
        devapp._run = lambda *a, **k: {"code": 15, "out": self.UNSET}
        try:
            self.assertIsNone(devapp._config("Clatter-Detector"))
            self.assertEqual(devapp.config_unset(), ["PLEX_LIBRARY_PATH", "TAUTULLI_APPDATA"])
            self.assertNotIn("time=", devapp.config_error())
            devapp._run = lambda *a, **k: {"code": 0, "out": "{}"}
            devapp._config("Clatter-Detector")
            self.assertEqual(devapp.config_unset(), [], "a read that worked clears them")
        finally:
            devapp._run = was

    def test_a_file_compose_read_with_a_warning_after_it_is_read(self):
        """Compose's answer and its warnings come back as one text: a blank
        that broke nothing is no reason to call the file unreadable."""
        was = devapp._run
        devapp._run = lambda *a, **k: {"code": 0, "out": '{"services": {"web": {}}}\n' + self.UNSET.splitlines()[0] + "\n"}
        try:
            self.assertEqual(devapp._config("Clatter-Detector"), {"services": {"web": {}}})
        finally:
            devapp._run = was

    def test_a_variable_a_mount_starts_from_is_stood_in_for_by_a_path(self):
        """A bare word on the host side of a mount is a named volume nobody
        declared, so compose refuses the stand-in itself."""
        (self.p / "docker-compose.yml").write_text(
            "services:\n  m:\n    ports:\n      - \"${WEBUI_PORT}:7474\"\n    volumes:\n"
            "      - ${PLEX_LIBRARY_PATH}:/library:rw\n      - \"$MUSIC/Albums:/library/Music:ro\"\n"
            "      - ${KEPT:?name the folder}:/data\n      - type: bind\n        source: ${SRC}\n        target: /src\n"
            "    environment:\n      TOKEN: ${TOKEN}\n")
        got = devapp.stand_ins("Clatter-Detector", ["WEBUI_PORT", "PLEX_LIBRARY_PATH", "MUSIC", "KEPT", "SRC", "TOKEN"])
        self.assertEqual({k for k, v in got.items() if v == devapp.STAND_IN_PATH}, {"PLEX_LIBRARY_PATH", "MUSIC", "KEPT", "SRC"})
        self.assertEqual({k for k, v in got.items() if v == devapp.STAND_IN}, {"WEBUI_PORT", "TOKEN"})
        self.assertEqual(devapp.not_stood_in(["m mounts /aerieos-set-later of the host: the node's own system, not a share",
                                              "m mounts / of the host: the node's own system, not a share"]),
                         ["m mounts / of the host: the node's own system, not a share"],
                         "a line about the stand-in is about nothing the file says")


class TheRowOfAFileThatWaitsForItsEnv(unittest.TestCase):
    """The Artifacts view's Docker row for a compose file shipped with an
    .env.example: what its env must set is said as needed, never as a mistake."""

    def setUp(self):
        import contextlib
        import devactions
        self.devactions = devactions
        self.was = {k: getattr(devapp, k) for k in
                    ("available", "compose_files", "composing", "_config", "config_error", "config_unset", "insisted_vars",
                     "stand_ins", "risks", "problems", "host_map", "gpu_gate", "taken_ports", "wiring", "send_name")}
        self.asked = []
        devapp.available = lambda: {"on": True, "why": ""}
        devapp.compose_files = lambda p: ["docker-compose.yml"]
        devapp.composing = lambda rel: contextlib.nullcontext()
        devapp.insisted_vars = lambda p, i=devapp.MAIN: ["ADMIN_TOKEN"]
        devapp.stand_ins = lambda p, names, i=devapp.MAIN: {n: devapp.STAND_IN_PATH for n in names}
        devapp.risks = lambda p, cfg: ["m mounts /aerieos-set-later of the host: the node's own system, not a share",
                                       "m is privileged"]
        devapp.problems = lambda p, cfg: []
        devapp.host_map = lambda: ({}, [])
        devapp.gpu_gate = lambda p, i, cfg: ""
        devapp.taken_ports = lambda p, i, ports: []
        devapp.wiring = lambda cfg: {"ports": []}
        devapp.send_name = lambda p, rel: p

    def tearDown(self):
        for k, v in self.was.items():
            setattr(devapp, k, v)

    def answers(self, steps):
        """compose's answers in turn: (cfg, said, unset) per _config call."""
        state = {"said": "", "unset": []}

        def config(project, instance=devapp.MAIN, env_extra=None):
            self.asked.append(dict(env_extra or {}))
            cfg, state["said"], state["unset"] = steps[min(len(self.asked), len(steps)) - 1]
            return cfg
        devapp._config = config
        devapp.config_error = lambda: state["said"]
        devapp.config_unset = lambda: list(state["unset"])

    def test_plain_variables_nothing_set_are_needs_and_the_rest_is_judged(self):
        self.answers([(None, "invalid spec: :/library:rw: empty section between colons", ["PLEX_LIBRARY_PATH", "RADARR_APPDATA"]),
                      ({"services": {"m": {}}}, "", [])])
        row = self.devactions._file_rows("MediaShelf")["files"][0]
        self.assertEqual(row["needs"], ["PLEX_LIBRARY_PATH", "RADARR_APPDATA"])
        self.assertEqual(row["problems"], [], "nothing is called a mistake")
        self.assertEqual(row["risks"], ["m is privileged"], "the stand-in's own path is no risk of the file's")
        self.assertEqual(self.asked[1], {"PLEX_LIBRARY_PATH": devapp.STAND_IN_PATH, "RADARR_APPDATA": devapp.STAND_IN_PATH})

    def test_the_insisted_ones_are_answered_first_and_the_plain_ones_after(self):
        self.answers([(None, "required variable ADMIN_TOKEN is missing a value: set it", []),
                      (None, "invalid spec: :/library:rw: empty section between colons", ["PLEX_LIBRARY_PATH"]),
                      ({"services": {}}, "", [])])
        row = self.devactions._file_rows("MediaShelf")["files"][0]
        self.assertEqual(row["needs"], ["ADMIN_TOKEN", "PLEX_LIBRARY_PATH"])
        self.assertEqual(len(self.asked), 3)

    def test_a_file_still_unread_says_one_sentence_and_what_was_not_set(self):
        self.answers([(None, "services.m.ports array items[0] must be a valid port", ["WEBUI_PORT"])])
        row = self.devactions._file_rows("MediaShelf")["files"][0]
        self.assertEqual(row["needs"], [])
        self.assertEqual(len(row["problems"]), 1)
        self.assertIn("must be a valid port (not set: WEBUI_PORT)", row["problems"][0])
        self.assertEqual(len(self.asked), 2, "asked once more with the stand-in, and no further once compose names nothing new")

    def test_a_file_that_reads_as_written_needs_nothing(self):
        self.answers([({"services": {}}, "", [])])
        row = self.devactions._file_rows("MediaShelf")["files"][0]
        self.assertEqual((row["needs"], row["problems"], len(self.asked)), ([], [], 1))


if __name__ == "__main__":
    unittest.main()
