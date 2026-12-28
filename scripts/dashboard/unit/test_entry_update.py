"""Update, for a container that runs an image by digest, means that its
entry names another (containers.entry_moved, repin): the app it was made
from, as the Library holds it now, or the service of AerieOS's it is. A
kept app takes the catalog's newer definition when the signed index pins
another commit of it (nasapps.refresh); the row then says the image with
the short digest it would move to, Update moves the compose file's image
lines and nothing else of it. A container made from an app is offered the
newer image its registry serves for the same tag too (containers.moves),
which its Update writes by digest and keeps on the container's own record.
A container somebody wrote by hand keeps the registry's check, and its
image held by a digest is not asked about."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import containers  # noqa: E402
import devapp  # noqa: E402
import imagecheck  # noqa: E402
import nasapps  # noqa: E402
import packformat  # noqa: E402
import router  # noqa: E402
import services  # noqa: E402

A, B, C = ("sha256:" + c * 64 for c in "abc")
MADE = f"""# made from the Library
services:
  web:
    image: ex/web:2@{A}   # the app
    ports:
      - "${{PORT}}:80"
  db:
    image: ex/db:16@{C}
"""
ENTRY = MADE.replace(A, B)
SNAP = {"id": "site", "name": "Site", "fields": [], "own": ["PORT"]}


class Moved(unittest.TestCase):
    def test_an_image_its_entry_names_by_another_digest_is_moved_to_it(self):
        moved = containers.images_moved
        self.assertEqual(moved([f"ex/web:2@{A}", f"ex/db:16@{C}"], [f"ex/web:2@{B}", f"ex/db:16@{C}"]), {f"ex/web:2@{A}": f"ex/web:2@{B}"})
        self.assertEqual(moved([f"ex/web:2@{A}"], [f"ex/web:2@{A}"]), {}, "the digest it runs: nothing to move")
        self.assertEqual(moved([f"ex/web:2@{A}"], [f"ex/web:3@{B}"]), {f"ex/web:2@{A}": f"ex/web:3@{B}"}, "a newer version is another tag and another digest")
        self.assertEqual(moved(["ex/web:2"], [f"ex/web:2@{B}"]), {"ex/web:2": f"ex/web:2@{B}"}, "one still run by its tag alone takes its entry's digest")
        self.assertEqual(moved([f"ex/web:2@{A}"], ["ex/web:3"]), {}, "an entry that names no digest moves nothing here")
        self.assertEqual(moved([f"ex/web:2@{A}"], [f"ex/other:2@{B}"]), {}, "an image the entry does not name is left alone")
        self.assertEqual(moved([f"ex/web:2@{A}"], [f"ex/web:2@{B}", f"ex/web:3@{C}"]), {}, "...and one it names twice")


class Row(unittest.TestCase):
    """What a container's row is offered, and what its Update writes."""

    def app(self, compose=ENTRY, made=MADE, snap=SNAP, served=None):
        """`served` is what the last check of the registry found: {an image
        reference of the file: the digest its tag serves now}."""
        checked = {"pinned": [{"image": ref, "to": to} for ref, to in (served or {}).items()]}
        for target, name, value in ((containers, "app_of", lambda name: snap), (containers, "_compose_of", lambda name: made),
                                    (devapp, "_pname", lambda p, i=devapp.MAIN: p), (imagecheck, "of", lambda name: checked),
                                    (nasapps, "_all", lambda: {"site": {"compose": compose}} if compose else {}),
                                    (devapp, "owner_of", lambda p, i: ""), (devapp, "is_file_source", lambda p: True)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_update_is_offered_when_the_entry_s_digest_moved_and_says_the_short_digest(self):
        self.app()
        moved = containers.entry_moved("site-1")
        self.assertEqual(moved, {f"ex/web:2@{A}": f"ex/web:2@{B}"})
        self.assertEqual([packformat.image_said(to) for to in moved.values()], ["ex/web:2"])

    def test_the_bell_s_row_names_a_container_behind_its_entry_by_name_and_tag(self):
        # One row a node, beside the containers a registry's check found
        # behind: the image said with no digest, which is the row's to show.
        self.app()
        for name, value in (("_load", lambda: {"site-1": {devapp.MAIN: {}}, "other": {"second": {}}}), ("_pname", lambda p, i=devapp.MAIN: p),
                            ("_instance_node", lambda p, i: "n1")):
            p = mock.patch.object(devapp, name, value)
            p.start()
            self.addCleanup(p.stop)
        rows = containers.entries_behind()
        self.assertEqual(rows, [("site-1", "n1", "site-1", ["ex/web:2"])])
        import imagecheck
        with mock.patch.object(imagecheck, "_load", lambda: {"radarr": {"node": "n1", "project": "radarr", "behind": [{"image": "lscr.io/radarr:latest"}]}}):
            got = imagecheck.attention(lambda nid: "vps", entries=rows)
            self.assertEqual([(a["kind"], a["node"], a["containers"]) for a in got],
                             [("image", "vps", [{"name": "radarr", "images": ["lscr.io/radarr:latest"]}, {"name": "site-1", "images": ["ex/web:2"]}])])
            self.assertEqual(imagecheck.attention(lambda nid: "vps", allowed=lambda p: False, entries=rows), [], "only for who may act on it")
            self.assertNotEqual(got[0]["digest"], imagecheck.attention(lambda nid: "vps")[0]["digest"], "a dismissal holds until what is behind changes")

    def test_nothing_is_offered_while_the_entry_names_what_it_runs_or_is_gone(self):
        self.app(compose=MADE)
        self.assertEqual(containers.entry_moved("site-1"), {})
        self.app(compose="")
        self.assertEqual(containers.entry_moved("site-1"), {}, "the app is not in the Library any more")

    def test_a_container_written_by_hand_has_no_entry_and_keeps_the_registry_s_check(self):
        self.app(snap=None, made="services:\n  web:\n    image: ex/web:2\n")
        self.assertEqual(containers.entry_images("mine"), [])
        with mock.patch.object(devapp, "is_file_source", lambda p: False):
            self.assertEqual(containers.entry_moved("a-space"), {}, "a space's own container came from no entry")
        self.assertEqual(containers.entry_moved("mine"), {})
        self.assertEqual(containers.repin("mine"), {})
        self.assertEqual(imagecheck.parse_ref("ex/web:2"), (imagecheck.imageregistry.DEFAULT_HOST, "ex/web", "2"), "its tag is still asked of its registry")

    def test_the_registry_is_not_asked_by_tag_about_an_image_held_by_its_digest(self):
        class Devapp:
            def _config(self, project, instance):
                return {}

            def _services(self, cfg):
                return {"web": {"image": f"ex/web:2@{A}"}, "db": {"image": "ex/db:16"}, "built": {"image": "ex/built:1", "build": {"context": "."}}}
        with mock.patch.object(imagecheck, "devapp", Devapp()):
            self.assertEqual(imagecheck.registry_images("site-1", "main"), [("db", "ex/db:16")],
                             "a newer build of a tag is no update for an image run by its digest")

    def test_update_moves_the_image_lines_and_nothing_else_of_the_file(self):
        self.app()
        wrote = []
        with mock.patch.object(containers, "update_container", lambda name, text, env: wrote.append((name, text, env)) or {"ok": True}), \
                mock.patch.object(devapp, "read_env", lambda name, inst: "PORT=8080\n"):
            self.assertEqual(containers.repin("site-1"), {}, "written: the pull is the row's update, still to run")
        self.assertEqual(wrote, [("site-1", MADE.replace(A, B), "PORT=8080\n")], "its comments, its other lines and its environment as they were")
        with mock.patch.object(containers, "update_container", lambda *a: {"error": "compose will not read that"}), \
                mock.patch.object(devapp, "read_env", lambda name, inst: ""):
            self.assertEqual(containers.repin("site-1"), {"error": "compose will not read that"})


class Registry(Row):
    """A container made from an app takes the newer image its registry
    serves for the tag it runs, with no wait for the catalog."""

    WEB = f"ex/web:2@{A}"

    def said(self, name="site-1"):
        return [containers.move_said(m) for m in containers.moves(name).values()]

    def test_the_registry_s_newer_image_is_offered_while_the_entry_names_what_it_runs(self):
        self.app(compose=MADE, served={self.WEB: C})
        self.assertEqual(containers.moves("site-1"), {self.WEB: {"to": f"ex/web:2@{C}", "from": "registry"}})
        self.assertEqual(self.said(), ["ex/web:2 (from its registry)"])
        self.app(compose=MADE)
        self.assertEqual(containers.moves("site-1"), {}, "the tag serves what it runs")

    def test_the_catalog_s_pin_is_said_where_it_is_what_would_be_taken(self):
        self.app()
        self.assertEqual(containers.moves("site-1"), {self.WEB: {"to": f"ex/web:2@{B}", "from": "catalog"}})
        self.assertEqual(self.said(), ["ex/web:2 (the catalog's pin)"])
        self.app(served={self.WEB: B})
        self.assertEqual(containers.moves("site-1")[self.WEB]["from"], "catalog", "the registry serves the digest the entry names")
        self.app(served={self.WEB: C})
        self.assertEqual(containers.moves("site-1"), {self.WEB: {"to": f"ex/web:2@{C}", "from": "registry"}},
                         "the tag serves a newer one than the entry was pinned at")
        self.app(compose=MADE.replace(f"ex/web:2@{A}", f"ex/web:3@{B}"), served={self.WEB: C})
        self.assertEqual(containers.moves("site-1"), {self.WEB: {"to": f"ex/web:3@{B}", "from": "catalog"}},
                         "another tag is the catalog's move to another version, whatever the old tag serves")

    def test_what_the_check_said_of_another_file_s_reference_moves_nothing(self):
        self.app(compose=MADE, served={f"ex/web:2@{B}": C, "ex/web:2": C})
        self.assertEqual(containers.moves("site-1"), {})
        with mock.patch.object(imagecheck, "of", lambda name: {"pinned": [{"image": self.WEB, "to": "sha256:short"}, "junk", {"image": 4}]}):
            self.assertEqual(containers.moves("site-1"), {}, "an answer that is no digest is not written")

    def test_a_service_and_a_written_container_are_not_offered_the_registry_s(self):
        self.app(compose=MADE, snap=None, served={self.WEB: C})
        self.assertEqual(containers.moves("mine"), {})
        self.app(compose=MADE, served={self.WEB: C})
        with mock.patch.object(devapp, "owner_of", lambda p, i: devapp.SYSTEM), mock.patch.object(containers, "entry_moved", lambda n, k=None: {}):
            self.assertEqual(containers.moves("site-1"), {})

    def update(self, name="site-1"):
        """Update's first half, with what it wrote: (answer, [compose], [app record])."""
        wrote, kept = [], []
        with mock.patch.object(containers, "update_container", lambda name, text, env: wrote.append(text) or {"ok": True}), \
                mock.patch.object(containers, "keep_app", lambda name, snap: kept.append(snap)), \
                mock.patch.object(devapp, "read_env", lambda name, inst: "PORT=8080\n"):
            return containers.repin(name), wrote, kept

    def test_update_writes_the_digest_the_registry_serves_and_keeps_it_on_the_container_s_record(self):
        self.app(compose=MADE, served={self.WEB: C})
        got, wrote, kept = self.update()
        self.assertEqual((got, wrote), ({}, [MADE.replace(f"ex/web:2@{A}", f"ex/web:2@{C}")]), "name:tag@sha256, the rest of the file as it was")
        self.assertEqual(kept, [SNAP | {"taken": {"ex/web": {"tag": "2", "digest": C}}}])

    def test_a_later_entry_move_does_not_put_an_older_digest_back(self):
        took = SNAP | {"taken": {"ex/web": {"tag": "2", "digest": C}}}
        runs = MADE.replace(f"ex/web:2@{A}", f"ex/web:2@{C}")
        self.app(compose=ENTRY, made=runs, snap=took)
        self.assertEqual(containers.entry_moved("site-1"), {f"ex/web:2@{C}": f"ex/web:2@{B}"}, "the entry names another digest")
        self.assertEqual(containers.moves("site-1"), {}, "which the registry served before the one it runs")
        self.assertEqual(self.update(), ({}, [], []))
        with mock.patch.object(devapp, "_load", lambda: {"site-1": {devapp.MAIN: {"source": "file"}}}), \
                mock.patch.object(devapp, "_instance_node", lambda p, i: "n1"), \
                mock.patch.object(containers, "_behind", {"key": None, "names": (), "nids": (), "rows": []}):
            self.assertEqual(containers.entries_behind(), [], "and the bell says nothing of it")
        # The registry serves the entry's digest now: it is the newer one.
        self.app(compose=ENTRY, made=runs, snap=took, served={f"ex/web:2@{C}": B})
        self.assertEqual(containers.moves("site-1"), {f"ex/web:2@{C}": {"to": f"ex/web:2@{B}", "from": "catalog"}})
        got, wrote, kept = self.update()
        self.assertEqual((wrote, kept), ([ENTRY], [SNAP]), "taken from its entry, its own record of the image is let go")
        # The entry moved to another version: the catalog's, as ever.
        self.app(compose=MADE.replace(f"ex/web:2@{A}", f"ex/web:3@{B}"), made=runs, snap=took)
        self.assertEqual(containers.moves("site-1")[f"ex/web:2@{C}"], {"to": f"ex/web:3@{B}", "from": "catalog"})
        # A record of another digest than the file runs holds nothing.
        self.app(compose=ENTRY, made=MADE, snap=took)
        self.assertEqual(containers.moves("site-1")[self.WEB]["from"], "catalog")

    def test_a_record_that_is_not_one_is_read_as_none(self):
        self.assertEqual(containers.taken_of({"taken": {"ex/web": {"tag": "2", "digest": "sha256:no"}, "x": 3, 4: {}, "y": {"tag": "", "digest": A}}}), {})
        self.assertEqual(containers.taken_of({"taken": ["ex/web"]}), {})
        self.assertEqual(containers.taken_of(SNAP), {}, "a record from before any was taken")
        self.assertEqual(containers.taken_of(None), {})

    def test_the_app_s_newer_definition_keeps_an_image_taken_from_the_registry(self):
        took = SNAP | {"taken": {"ex/web": {"tag": "2", "digest": C}}}
        runs = MADE.replace(f"ex/web:2@{A}", f"ex/web:2@{C}")
        newer = ENTRY + "    restart: always\n"
        self.app(made=runs, snap=took)
        self.assertEqual(containers.held_images("site-1", newer), (newer.replace(B, C), {"ex/web": {"tag": "2", "digest": C}}),
                         "the definition's other lines are taken, the image it runs is kept")
        self.app(made=runs, snap=took, served={f"ex/web:2@{C}": B})
        self.assertEqual(containers.held_images("site-1", newer), (newer, {}), "the registry serves the definition's digest now")
        self.app(made=runs, snap=took)
        other = newer.replace(f"ex/web:2@{B}", f"ex/web:3@{B}")
        self.assertEqual(containers.held_images("site-1", other), (other, {}), "another tag is another version")
        self.app(made=MADE, snap=SNAP)
        self.assertEqual(containers.held_images("site-1", newer), (newer, {}), "nothing was taken from the registry")


class Service(unittest.TestCase):
    """One of AerieOS's own with no pin of its own: its row's Update writes
    its file again from its entry."""

    def test_a_service_s_row_is_offered_the_images_its_entry_names_now(self):
        self.assertTrue(services.updates("router"))
        self.assertFalse(services.updates("nginx"), "nginx is pinned on its record and moved from its own page and row")
        refs = services.images("model-router")
        made = "services:\n  litellm:\n    image: " + refs["litellm"].replace(packformat.image_digest(refs["litellm"]), A) + "\n  db:\n    image: " + refs["db"] + "\n"
        ran = []
        with mock.patch.object(devapp, "owner_of", lambda p, i: devapp.SYSTEM), mock.patch.object(devapp, "_instance_node", lambda p, i: "n1"), \
                mock.patch.object(devapp, "is_file_source", lambda p: True), \
                mock.patch.object(services, "container_names", lambda nid: {"router-box": "router", "nginx-box": "nginx"}), \
                mock.patch.object(containers, "_compose_of", lambda name: made), \
                mock.patch.object(router, "service_update", lambda nid, by="": ran.append(nid) or {"ok": True, "job": "j1"}):
            self.assertEqual(list(containers.entry_moved("router-box").values()), [refs["litellm"]])
            self.assertEqual(containers.entry_moved("nginx-box"), {})
            self.assertEqual(containers.repin("router-box"), {"done": {"ok": True, "job": "j1"}}, "its own module writes and rebuilds it")
        self.assertEqual(ran, ["n1"])
        self.assertIn("j1", containers._update_jobs, "...and its rebuild is kept as an update's")
        containers._update_jobs.clear()


class Updating(unittest.TestCase):
    """A row whose Update was pressed has nothing behind any more (its file
    names the newer image from the press), so what keeps it among the ones
    with an update is its job, until that ends."""

    class Queue:
        def __init__(self, jobs):
            self.jobs = jobs

        def jobs_for(self, type=None, active=False, n=50):
            assert type == "compose" and active
            return list(self.jobs)

    def test_an_update_s_job_and_a_rebuild_an_update_started_are_at_work(self):
        q = self.Queue([{"id": "j1", "spec": {"project": "router-box", "action": "rebuild"}},
                        {"id": "j2", "spec": {"project": "site-1", "instance": "main", "action": "update"}},
                        {"id": "j3", "spec": {"project": "web", "instance": "pr-4", "action": "rebuild"}},
                        {"id": "j4", "spec": {}}])
        self.addCleanup(containers._update_jobs.clear)
        with mock.patch.object(devapp, "queue", q):
            self.assertEqual(containers.updating(), {("site-1", "main")}, "a rebuild is no update until one said it started it")
            containers.update_began("j1")
            containers.update_began(None)
            self.assertEqual(containers.updating(), {("site-1", "main"), ("router-box", "main")})
            # Ended: nothing is at work, and what was kept of it goes.
            q.jobs = []
            self.assertEqual(containers.updating(), set())
            self.assertEqual(containers._update_jobs, set())
        with mock.patch.object(devapp, "queue", None):
            self.assertEqual(containers.updating(), set(), "no queue, nothing at work")


class Kept(unittest.TestCase):
    """A kept app takes the catalog's newer definition: the signed index
    pins another commit of its folder."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        nasapps.configure(state=self.tmp, write_json=lambda p, d: Path(p).write_text(json.dumps(d)))
        nasapps._trying.clear()
        self.entry = {"name": "site", "kind": "app", "url": "https://example.com/catalog", "commit": "1" * 40, "sha256": "f" * 64,
                      "path": "packs/apps/site", "tier": "aerie", "format": 5}
        self.served = {"1" * 40: MADE, "2" * 40: ENTRY}
        self.asked = []

    def fetch(self, url, commit, sha256, path, names, cap=None):
        self.asked.append(commit)
        meta = {"name": "site", "label": "Site", "about": "A site.", "port": 8080, "format": 5, "framework": "5.2", "maker": "Example Labs"}
        return {"files": {"bbapp.json": json.dumps(meta).encode(), "compose.yml": self.served[commit].encode()}}

    def test_a_newer_pin_is_fetched_and_kept_and_who_kept_it_stays(self):
        self.assertEqual(nasapps.add_catalog(self.entry, by="ann", fetch=self.fetch).get("app"), "site")
        index = {"packs": [self.entry]}
        self.assertEqual(nasapps.wanted(index), [], "the pin it is kept at")
        newer = {**self.entry, "commit": "2" * 40}
        index = {"packs": [newer]}
        self.assertEqual([n for n, _ in nasapps.wanted(index)], ["site"])
        self.assertEqual(nasapps.refresh(index, self.fetch), [("site", "")])
        rec = nasapps._load()["site"]
        self.assertEqual((rec["compose"], rec["pin"]["commit"], rec["by"]), (ENTRY, "2" * 40, "ann"))
        self.assertEqual(nasapps.wanted(index), [])
        self.assertEqual(next(a for a in nasapps.catalog() if a["id"] == "site")["held"]["word"], "pinned")

    def test_only_its_own_folder_s_entry_is_taken_and_a_failure_waits_an_hour(self):
        nasapps.add_catalog(self.entry, by="ann", fetch=self.fetch)
        for other in ({"url": "https://example.com/other"}, {"path": "packs/apps/else"}, {"withdrawn": True}, {"kind": "pack"},
                      {"format": packformat.FORMAT + 1}):
            self.assertEqual(nasapps.wanted({"packs": [{**self.entry, "commit": "2" * 40, **other}]}), [], other)
        self.served["2" * 40] = MADE.replace(f"@{C}", "")
        index = {"packs": [{**self.entry, "commit": "2" * 40}]}
        said = nasapps.refresh(index, self.fetch)
        self.assertIn("names no digest", said[0][1], "a format 5 app that names an image by its tag alone is not taken")
        self.assertEqual(nasapps._load()["site"]["pin"]["commit"], "1" * 40, "and the one kept stays")
        asked = len(self.asked)
        self.assertEqual(nasapps.refresh(index, self.fetch), [], "asked again in an hour, not on every read")
        self.assertEqual(len(self.asked), asked)



class KeptAnswer(unittest.TestCase):
    """The bell's answer is kept while every file it was read from is as
    it was: a status read looks at each and parses none."""

    def setUp(self):
        import shutil
        import statefile
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        self.loads = 0
        real = devapp._load

        def counted():
            self.loads += 1
            return real()
        for target, name, value in ((devapp, "FILE", self.d / "devapps.json"), (devapp, "STATE", self.d), (devapp, "project_node", None),
                                    (devapp, "_load", counted), (nasapps, "FILE", self.d / "sideapps.json"),
                                    (statefile, "RACY_NS", 0), (containers, "_behind", {"key": None, "names": (), "nids": (), "rows": []}),
                                    (services, "container_names", lambda nid: {f"router-{nid}": "router"})):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.store({"site-1": {devapp.MAIN: {"source": "file", "node": "n1"}}, "a-space": {devapp.MAIN: {"node": "n1"}}})
        (self.d / "sideapps.json").write_text(json.dumps({"apps": {"site": {"compose": ENTRY}}}))
        self.made("site-1", MADE)

    def store(self, d):
        (self.d / "devapps.json").write_text(json.dumps(d))

    def made(self, name, compose):
        (self.d / "containers" / name).mkdir(parents=True, exist_ok=True)
        (self.d / "containers" / name / "docker-compose.yml").write_text(compose)
        (self.d / "containers" / name / "app.json").write_text(json.dumps(SNAP))

    def test_a_second_read_parses_nothing_and_a_changed_file_is_read_again(self):
        want = [("site-1", "n1", "site-1", ["ex/web:2"])]
        self.assertEqual(containers.entries_behind(), want)
        self.assertGreater(self.loads, 0)
        self.loads = 0
        with mock.patch.object(containers, "_compose_of", side_effect=AssertionError("read again")), \
                mock.patch.object(nasapps, "_all", side_effect=AssertionError("read again")):
            for _ in range(3):
                self.assertEqual(containers.entries_behind(), want)
        self.assertEqual(self.loads, 0, "the containers' store is not parsed for an answer that is kept")
        # Its compose file moved to the entry's image: nothing is behind.
        self.made("site-1", ENTRY)
        self.assertEqual(containers.entries_behind(), [])
        # The Library took a newer definition of the app.
        (self.d / "sideapps.json").write_text(json.dumps({"apps": {"site": {"compose": ENTRY.replace(B, C)}}}))
        self.assertEqual(containers.entries_behind(), want)
        # Another container written from it.
        self.store({"site-1": {devapp.MAIN: {"source": "file", "node": "n1"}}, "site-2": {devapp.MAIN: {"source": "file", "node": "n2"}}})
        self.made("site-2", MADE)
        self.assertEqual(containers.entries_behind(), want + [("site-2", "n2", "site-2", ["ex/web:2"])])
        # ...and removed, its record first.
        self.store({"site-2": {devapp.MAIN: {"source": "file", "node": "n2"}}})
        self.assertEqual(containers.entries_behind(), [("site-2", "n2", "site-2", ["ex/web:2"])])

    def test_an_answer_handed_out_is_the_caller_s_to_change(self):
        got = containers.entries_behind()
        got.clear()
        self.assertEqual(len(containers.entries_behind()), 1)


if __name__ == "__main__":
    unittest.main()
