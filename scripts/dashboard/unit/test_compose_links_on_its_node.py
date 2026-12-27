"""A path of a compose file that is a link only its node can follow is
followed there, before anything is built or started.

The controller judges a compose file's paths by their names and follows a
link where it has the path to look at. A session's link in its tree on a
node is never synced (a link out of the space is not), so ./data made a
link to the node's own system read on the controller as a folder that was
not there yet: nothing was listed, a build under auto ran with nobody
asked, and docker bound where the link led. The node follows each path by
the controller's own tests, which the job carries, stops at a link nobody
has acknowledged and says which; the controller lists it for a person, and
the next job carries their yes."""
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..")))
import agentpkg  # noqa: E402
import devapp  # noqa: E402
import devactions  # noqa: E402
import nodes  # noqa: E402
import statefile  # noqa: E402

AGENT = agentpkg.load("compose_links")
work = AGENT.module("work")
ME = os.getuid()
UP = {"name": "starting", "argv": ["docker", "compose", "up", "-d"], "env": {}}
STOP = {"name": "stopping", "argv": ["docker", "compose", "stop"], "env": {}}
BUILD = {"name": "building", "argv": ["docker", "compose", "build"], "env": {}}


class Places(unittest.TestCase):
    """A workspace with this space's tree and another's, a folder that
    stands for the node's own system, and a share that is neither."""
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ws, self.sys, self.share = (os.path.join(self.tmp, n) for n in ("workspace", "system", "share"))
        self.tree, self.theirs = os.path.join(self.ws, "web"), os.path.join(self.ws, "other")
        for d in (self.tree, self.theirs, os.path.join(self.sys, "zone"), os.path.join(self.share, "films")):
            os.makedirs(d)

    def link(self, name, to):
        at = os.path.join(self.tree, name)
        os.symlink(to, at)
        return at

    def watch(self, paths, ok=None):
        return {"paths": list(paths), "system": [self.sys], "marks": ["aerieos-system"], "workspace": self.ws,
                "own": [self.tree, os.path.join(self.ws, ".worktrees", "web")], "before": ["building", "starting"],
                "ok": ok or {}}


class Followed(Places):
    def test_a_path_is_followed_a_name_at_a_time_and_says_who_made_its_links(self):
        at = self.link("data", os.path.join(self.sys, "zone"))
        self.assertEqual(work.led(at, machine=()), (os.path.join(self.sys, "zone"), True))
        self.assertEqual(work.led(at, machine=(ME,)), (os.path.join(self.sys, "zone"), False), "the machine's own link")
        self.assertEqual(work.led(os.path.join(self.tree, "plain", "deep"), machine=()),
                         (os.path.join(self.tree, "plain", "deep"), False), "what is not there is taken as named")

    def test_a_link_under_a_link_and_one_that_climbs_are_followed_too(self):
        self.link("up", "..")
        self.assertEqual(work.led(os.path.join(self.tree, "up", "other", "x"), machine=())[0], os.path.join(self.theirs, "x"))
        self.link("a", "b")
        self.link("b", os.path.join(self.share, "films"))
        self.assertEqual(work.led(os.path.join(self.tree, "a", "one"), machine=())[0], os.path.join(self.share, "films", "one"))

    def test_a_loop_of_links_leads_nowhere_and_ends(self):
        self.link("round", "again")
        self.link("again", "round")
        real, made = work.led(os.path.join(self.tree, "round"), machine=(ME,))
        self.assertTrue(made, "nobody's arrangement")
        self.assertTrue(real.startswith(self.tree))


class Judged(Places):
    def led(self, paths, ok=None, machine=()):
        return work.links_led(self.watch(paths, ok), machine=machine)

    def test_a_link_into_the_nodes_system_and_one_into_another_spaces_tree_are_refused(self):
        a = self.link("data", os.path.join(self.sys, "zone"))
        b = self.link("peek", self.theirs)
        c = self.link("all", self.ws)
        refused, held = self.led([a, b, c])
        self.assertEqual(refused, [[a, os.path.join(self.sys, "zone"), "system"], [b, self.theirs, "other"], [c, self.ws, "other"]])
        self.assertEqual(held, [])

    def test_a_link_that_stays_in_the_space_or_leads_to_a_share_is_nobodys_business(self):
        os.makedirs(os.path.join(self.tree, "real"))
        os.makedirs(os.path.join(self.ws, ".worktrees", "web", "u_1"))
        paths = [self.link("inside", "real"), self.link("mine", os.path.join(self.ws, ".worktrees", "web", "u_1")),
                 self.link("films", os.path.join(self.share, "films")), os.path.join(self.tree, "real"),
                 os.path.join(self.tree, "not-there-yet")]
        self.assertEqual(self.led(paths), ([], []))

    def test_one_a_person_acknowledged_is_held_while_it_leads_where_it_did(self):
        a = self.link("data", os.path.join(self.sys, "zone"))
        self.assertEqual(self.led([a], ok={a: os.path.join(self.sys, "zone")}), ([], [[a, os.path.join(self.sys, "zone"), "system"]]))
        self.assertEqual(self.led([a], ok={a: os.path.join(self.sys, "elsewhere")})[0], [[a, os.path.join(self.sys, "zone"), "system"]],
                         "acknowledged as it led then, not as it leads now")

    def test_a_path_named_for_what_it_is_is_the_controllers_to_list(self):
        # /etc/localtime is a link on most systems, and the controller lists
        # it by its name: asked about twice, every container that binds it
        # would stop at its first start after an update.
        os.symlink(os.path.join(self.sys, "zone"), os.path.join(self.sys, "localtime"))
        os.symlink(self.tree, os.path.join(self.theirs, "back"))
        self.assertEqual(self.led([os.path.join(self.sys, "localtime"), os.path.join(self.theirs, "back")]), ([], []))

    def test_a_link_only_the_machine_made_is_its_own_arrangement(self):
        a = self.link("data", os.path.join(self.sys, "zone"))
        self.assertEqual(self.led([a], machine=(ME,)), ([], []))

    def test_a_workspace_kept_behind_a_link_is_the_workspace(self):
        # The node keeps its workspace under a system folder, behind a link
        # root made: a path in the tree leads there and is still the tree's.
        kept = os.path.join(self.sys, "kept")
        os.rename(self.ws, kept)
        os.symlink(kept, self.ws)
        with mock.patch.object(work.os, "lstat", self.as_root_made(self.ws)):
            os.makedirs(os.path.join(self.tree, "real"))
            a = self.link("data", os.path.join(self.sys, "zone"))
            b = self.link("inside", "real")
            got = work.links_led(self.watch([a, b, os.path.join(self.tree, "real")]), machine=(0,))
        self.assertEqual(got, ([[a, os.path.join(self.sys, "zone"), "system"]], []))

    def as_root_made(self, path):
        real = os.lstat

        def lstat(p, *a, **k):
            s = real(p, *a, **k)
            if os.path.normpath(str(p)) != path:
                return s
            return os.stat_result((s.st_mode, s.st_ino, s.st_dev, s.st_nlink, 0, 0, s.st_size, s.st_atime, s.st_mtime, s.st_ctime))
        return lstat

    def test_a_link_into_one_of_the_nodes_own_stores_is_refused_wherever_the_node_keeps_them(self):
        # Its toolchains under a data share, as a node may keep them: no
        # system folder, and every session there runs what is in it.
        tools, appdata = os.path.join(self.share, "sdk"), os.path.join(self.share, "appdata")
        os.makedirs(os.path.join(tools, "n_1", "bin"))
        os.makedirs(os.path.join(appdata, "web"))
        os.makedirs(os.path.join(appdata, "theirs"))
        a = self.link("tools", os.path.join(tools, "n_1", "bin"))
        b = self.link("up", self.share)                       # a folder that holds a store
        c = self.link("mine", os.path.join(appdata, "web"))   # this instance's own data
        d = self.link("theirs", os.path.join(appdata, "theirs"))
        e = self.link("films", os.path.join(self.share, "films"))
        w = self.watch([a, b, c, d, e])
        w["own"] = w["own"] + [os.path.join(appdata, "web")]
        refused, held = work.links_led(w, machine=(), stores=[tools, appdata, "relative", ""])
        self.assertEqual(refused, [[a, os.path.join(tools, "n_1", "bin"), "store"], [b, self.share, "store"],
                                   [d, os.path.join(appdata, "theirs"), "store"]])
        self.assertEqual(held, [])
        self.assertEqual(work.links_led(w, machine=())[0], [], "a node with no store there judges none")

    def test_a_job_with_nothing_to_follow_says_nothing(self):
        self.assertEqual(work.links_led({}), ([], []))
        self.assertEqual(work.links_led(None), ([], []))
        self.assertEqual(work.links_led({"paths": ["relative/path", 7, ""], "workspace": "nowhere"}), ([], []))


class Job:
    canceled = False

    def __init__(self, during=None):
        self.execs, self.outputs, self.said, self.during = [], [], [], during

    def say(self, s):
        self.said.append(s)

    def step(self, s):
        pass

    def exec(self, spec, own=False):
        self.execs.append(spec)
        if self.during:
            self.during(len(self.execs))
        return "succeeded", 0


class Box(work.WorkMixin):
    def __init__(self, tmp):
        self.state = {"stores": {"data": os.path.join(tmp, "store")}}

    def docker_by_root(self):
        return True

    def drop_privileges(self, env):
        return {"user": 1234, "group": 1234}


class OnTheNode(Places):
    def setUp(self):
        super().setUp()
        for target, value in ((work, ("OWN_COMPOSE", os.path.join(self.tmp, "compose"))),
                              (work.shutil, ("which", lambda name: "/usr/bin/docker")),
                              (work, ("sdk_env", lambda state: {}))):
            p = mock.patch.object(target, *value)
            p.start()
            self.addCleanup(p.stop)

    def run_it(self, plan, paths, ok=None, dirs=(), during=None):
        job = Job(during)
        spec = {"name": "web", "files": {"docker-compose.yml": "services: {}\n"}, "dirs": list(dirs),
                "links": self.watch(paths, ok), "plan": plan}
        return Box(self.tmp).compose(job, spec), job

    def test_nothing_is_built_or_started_through_a_link_nobody_acknowledged(self):
        a = self.link("data", os.path.join(self.sys, "zone"))
        for plan in ([UP], [BUILD, STOP, UP]):
            got, job = self.run_it(plan, [a])
            self.assertEqual(got, ("failed", 77))
            self.assertEqual(job.execs, [], "no step ran")
            self.assertEqual(job.outputs[-1], {"kind": "compose", "steps_done": 0, "failed_at": "links",
                                               "links": [[a, os.path.join(self.sys, "zone"), "system"]]})
            self.assertEqual(job.said[-1], f"{a} is a link to {os.path.join(self.sys, 'zone')} on this node "
                                           "(the node's own system), and nobody has acknowledged it\n")

    def test_one_acknowledged_as_it_leads_is_gone_through_and_said(self):
        a = self.link("data", os.path.join(self.sys, "zone"))
        got, job = self.run_it([UP], [a], ok={a: os.path.join(self.sys, "zone")})
        self.assertEqual((got, len(job.execs)), (("succeeded", 0), 1))
        self.assertEqual(job.outputs[-1], {"kind": "compose", "steps_done": 1, "links": [[a, os.path.join(self.sys, "zone"), "system"]]})

    def test_a_tree_with_no_link_says_so_which_takes_one_off_the_record(self):
        os.makedirs(os.path.join(self.tree, "data"))
        got, job = self.run_it([UP], [os.path.join(self.tree, "data")])
        self.assertEqual(got, ("succeeded", 0))
        self.assertEqual(job.outputs[-1], {"kind": "compose", "steps_done": 1, "links": []})

    def test_a_stop_is_never_held_by_a_link_and_no_folder_is_made_where_one_leads(self):
        a = self.link("made", os.path.join(self.sys, "new"))
        got, job = self.run_it([STOP], [a], dirs=[a])
        self.assertEqual((got, len(job.execs)), (("succeeded", 0), 1), "a container can always be stopped")
        self.assertFalse(os.path.exists(os.path.join(self.sys, "new")), "nothing made through the link")
        self.assertIn(f"bind directory {a} is a link out of the space nobody has acknowledged: left as it is\n", job.said)
        self.assertEqual(job.outputs[-1]["links"], [[a, os.path.join(self.sys, "new"), "system"]], "and it is said, to be listed")

    def test_a_link_made_while_the_job_runs_stops_it_before_the_start(self):
        at = os.path.join(self.tree, "data")

        def during(n):
            if n == 2:
                os.symlink(os.path.join(self.sys, "zone"), at)
        got, job = self.run_it([BUILD, STOP, UP], [at], during=during)
        self.assertEqual((got, len(job.execs)), (("failed", 77), 2), "built and stopped, never started")
        self.assertEqual((job.outputs[-1]["failed_at"], job.outputs[-1]["steps_done"]), ("links", 2))

    def test_a_missing_folder_is_made_and_given_by_the_folder_itself(self):
        d = os.path.join(self.tree, "a", "b")
        given = []
        with mock.patch.object(work.os, "chown", lambda name, u, g, **k: given.append((name, u, g, k["follow_symlinks"], os.stat(name, dir_fd=k["dir_fd"]).st_ino))):
            got, job = self.run_it([UP], [d], dirs=[d])
            self.assertEqual(got, ("succeeded", 0))
            self.assertEqual(given, [("b", 1234, 1234, False, os.stat(d).st_ino)], "the last one alone, through no link")
            self.assertIn(f"bind directory {d}\n", job.said)
            # One that is there is left as it is.
            self.assertIn(f"bind directory {d} (already there, left as it is)\n", self.run_it([UP], [d], dirs=[d])[1].said)
            self.assertEqual(len(given), 1)

    def test_a_folder_swapped_for_a_link_after_it_was_judged_is_not_followed(self):
        # Between the look at the compose's paths and the making of one: a
        # session's account may write in its tree at any moment.
        d, new = os.path.join(self.tree, "late"), os.path.join(self.sys, "new")
        look = work.links_led

        def then_swap(watch, **k):
            got = look(watch, **k)
            if not os.path.islink(d):
                os.symlink(new, d)
            return got
        with mock.patch.object(work, "links_led", then_swap):
            got, job = self.run_it([STOP], [d], dirs=[d])
        self.assertEqual(got, ("succeeded", 0))
        self.assertFalse(os.path.exists(new), "nothing made where it leads")
        self.assertIn(f"bind directory {d} is a link out of the space nobody has acknowledged: left as it is\n", job.said)
        # ...and one swapped later still, once its place was settled, is met as a link and gone no further.
        place = os.path.join(self.tree, "x", "y")
        os.makedirs(os.path.join(self.sys, "z"))
        os.symlink(os.path.join(self.sys, "z"), os.path.join(self.tree, "x"))
        with self.assertRaises(OSError), work.bind_folder(place):
            pass
        self.assertEqual(os.listdir(os.path.join(self.sys, "z")), [])

    def test_a_file_where_a_folder_should_be_is_said_so(self):
        d = os.path.join(self.tree, "notes.txt")
        with open(d, "w") as f:
            f.write("x")
        got, job = self.run_it([UP], [d], dirs=[d])
        self.assertEqual(got, ("failed", 73))
        self.assertIn("something that is no folder is at that path", job.said[-1])

    def test_a_job_that_carries_nothing_to_follow_runs_as_it_did(self):
        job = Job()
        got = Box(self.tmp).compose(job, {"name": "web", "files": {}, "plan": [UP]})
        self.assertEqual(got, ("succeeded", 0))
        self.assertEqual(job.outputs[-1], {"kind": "compose", "steps_done": 1})


class Kept(unittest.TestCase):
    """The controller's store with one instance of the space web in it."""
    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ws = self.tmp / "workspace"
        (self.ws / "web").mkdir(parents=True)
        for name, value in (("FILE", self.tmp / "devapps.json"), ("write_json", statefile.write_json), ("WORKSPACE", self.ws),
                            ("siblings", lambda p: ["site"]), ("instances", lambda p: ["main", "next"]),
                            ("STATE", self.tmp), ("ENVDIR", self.tmp / "env")):
            p = mock.patch.object(devapp, name, value)
            p.start()
            self.addCleanup(p.stop)
        devapp.FILE.write_text(json.dumps({"web": {"main": {"rev": "abc"}}}))
        self.data = f"{self.ws}/web/data"
        self.cfg = {"services": {"app": {"volumes": [{"type": "bind", "source": self.data, "target": "/data"}]}}}

    def kept(self):
        return json.loads(devapp.FILE.read_text())["web"]["main"]


class OnTheController(Kept):
    def test_what_the_node_said_of_a_link_is_listed_for_its_instance(self):
        self.assertEqual(devapp.risks("web", self.cfg, "main"), [])
        self.assertTrue(devapp.links_said("web", "main", [[self.data, "/usr/share/zoneinfo", "system"]]))
        self.assertEqual(devapp.risks("web", self.cfg, "main"),
                         [f"app mounts {self.data}, a link to /usr/share/zoneinfo of the host: the node's own system, not a share"])
        self.assertEqual(devapp.risks("web", self.cfg), [], "a compose file read for no instance has no node's word")
        devapp.links_said("web", "main", [[self.data, f"{self.ws}/other", "other"]])
        self.assertEqual(devapp.risks("web", self.cfg, "main"),
                         [f"app mounts {self.data}, a link to {self.ws}/other: files of another space, not this one's"])

    def test_the_same_of_what_compose_reads_a_volume_and_a_secret(self):
        cfg = {"services": {"app": {"build": {"context": f"{self.ws}/web/ctx"}, "env_file": [f"{self.ws}/web/app.env"]}},
               "volumes": {"v": {"driver_opts": {"type": "none", "o": "bind", "device": f"{self.ws}/web/vol"}}},
               "secrets": {"key": {"file": f"{self.ws}/web/key"}}}
        devapp.links_said("web", "main", [[f"{self.ws}/web/{n}", "/etc", "system"] for n in ("ctx", "app.env", "vol", "key")])
        self.assertEqual(devapp.risks("web", cfg, "main"), [
            f"app reads {self.ws}/web/app.env, a link to /etc of the host, into itself: the node's own system, not a share",
            f"app reads {self.ws}/web/ctx, a link to /etc of the host, into itself: the node's own system, not a share",
            f"the volume v is {self.ws}/web/vol by another name, a link to /etc of the host: the node's own system, not a share",
            f"key (secret) is read from {self.ws}/web/key, a link to /etc of the host: the node's own system, not a share"])

    def test_a_link_this_side_can_see_among_what_compose_reads_is_followed_here(self):
        os.symlink("/etc", f"{self.ws}/web/ctx")
        got = devapp.risks("web", {"services": {"app": {"build": {"context": f"{self.ws}/web/ctx"}}}})
        self.assertEqual(got, [f"app reads {self.ws}/web/ctx, a link to /etc of the host, into itself: the node's own system, not a share"])

    def test_the_nodes_word_is_the_whole_of_what_it_met(self):
        row = [self.data, "/etc", "system"]
        self.assertTrue(devapp.links_said("web", "main", [row]))
        self.assertFalse(devapp.links_said("web", "main", [row]), "said again, nothing is written")
        self.assertEqual(self.kept()["node_links"], {"run": {self.data: ["/etc", "system"]}})
        self.assertTrue(devapp.links_said("web", "main", []))
        self.assertNotIn("node_links", self.kept(), "a link that is gone is off the record")
        self.assertFalse(devapp.links_said("web", "gone", [row]), "a record Remove forgot is not made again")
        for bad in ([["relative", "/etc", "system"]], [[self.data, "/etc", "worse"]], [[self.data, "/etc"]], "words", None):
            self.assertFalse(devapp.links_said("web", "main", bad), bad)

    def test_an_instance_built_on_one_node_and_run_on_another_keeps_both_words(self):
        devapp.links_said("web", "main", [[f"{self.ws}/web/ctx", "/etc", "system"]], half="build", alone=False)
        devapp.links_said("web", "main", [], half="run", alone=False)
        self.assertEqual(devapp.node_links("web", "main"), {f"{self.ws}/web/ctx": ["/etc", "system"]}, "the run half takes nothing of the build's")
        devapp.links_said("web", "main", [[self.data, "/home", "system"]], half="run", alone=False)
        self.assertEqual(sorted(devapp.node_links("web", "main")), [f"{self.ws}/web/ctx", self.data])
        devapp.links_said("web", "main", [[self.data, "/home", "system"]])
        self.assertEqual(self.kept()["node_links"], {"run": {self.data: ["/home", "system"]}}, "one node doing both keeps its own alone")

    def test_the_job_carries_the_tests_and_a_yes_only_once_a_person_gave_it(self):
        cfg = {"services": {"app": {"volumes": [{"type": "bind", "source": self.data, "target": "/data"}, "named:/x",
                                                {"type": "bind", "source": "/mnt/films", "target": "/films"}],
                                    "build": {"context": f"{self.ws}/web"}, "env_file": [f"{self.ws}/web/app.env"]}},
               "volumes": {"named": {}, "v": {"driver_opts": {"type": "none", "o": "bind", "device": "/srv/v"}}},
               "secrets": {"key": {"file": f"{self.ws}/web/key"}}}
        w = devapp.link_watch("web", cfg, "main")
        self.assertEqual(w["paths"], sorted(["/mnt/films", "/srv/v", self.data, f"{self.ws}/web", f"{self.ws}/web/app.env",
                                             f"{self.ws}/web/key"]))
        self.assertEqual((w["workspace"], w["before"], w["ok"]), (str(self.ws), ["building", "starting"], {}))
        self.assertEqual(w["own"], sorted(f"{self.ws}/{n}" for n in ("web", "site", ".worktrees/web", ".worktrees/site",
                                                                       "web-main-build", "web-next-build")))
        self.assertIn("/etc", w["system"])
        devapp.links_said("web", "main", [[self.data, "/etc", "system"]])
        self.assertEqual(devapp.link_watch("web", cfg, "main")["ok"], {}, "listed, and nobody has said yes")
        devapp.set_field("web", "main", "risks_ack", devapp.risk_digest(devapp.risks("web", cfg, "main")))
        self.assertEqual(devapp.link_watch("web", cfg, "main")["ok"], {self.data: "/etc"})
        devapp.links_said("web", "main", [[self.data, "/root", "system"]])
        self.assertEqual(devapp.link_watch("web", cfg, "main")["ok"], {}, "it leads elsewhere now: the yes was to where it led")
        self.assertEqual(devapp.link_watch("web", None, "main"), {})

    def test_the_tests_the_node_is_sent_are_the_ones_made_here(self):
        # The node's judgment from what the job carries, beside this side's
        # own, on the same paths.
        w = devapp.link_watch("web", self.cfg, "main")
        ws = str(self.ws)
        for path in ("/", "/etc", "/etc/ssh", "/usr/share/zoneinfo", "/home/sam", "/mnt/films", "/srv/x", "/media",
                     "/pool/aerieos-system/config", ws, f"{ws}/web", f"{ws}/web/data", f"{ws}/site/x", f"{ws}/other",
                     f"{ws}/.worktrees", f"{ws}/.worktrees/web/u_1", f"{ws}/.worktrees/other/u_1", f"{ws}/web-next-build/x",
                     f"{ws}/web-gone-build", str(self.tmp)):
            here = "system" if devapp._system_path(path) else "other" if devapp._others_tree(path, "web") else ""
            at = os.path.join(str(self.tmp), "probe")
            with mock.patch.object(work, "led", lambda p, machine=(0,), hops=64, path=path, at=at: (path, True) if p == at else (p, False)):
                refused, _held = work.links_led({**w, "paths": [at]})
            self.assertEqual(refused[0][2] if refused else "", here, path)


class Queue:
    def __init__(self, tail):
        self.tail = tail

    def node(self, nid):
        return {"id": nid, "name": "box", "kind": "agent"}

    def agent_stale(self, n):
        return ""

    def job_tail(self, jid, n):
        return self.tail


class TheResult(Kept):
    def done(self, state, outputs, ship=""):
        p = mock.patch.object(devapp, "queue", Queue("compose for web in /srv/compose/web\n"
                                                     f"{self.data} is a link to /etc on this node (the node's own system), "
                                                     "and nobody has acknowledged it\n"))
        p.start()
        self.addCleanup(p.stop)
        job = {"id": "j1", "node": "n1", "state": state, "outputs": outputs,
               "spec": {"project": "web", "instance": "main", "action": "rebuild", "plan": [{}], **({"ship": ship} if ship else {})}}
        return devactions._compose_done(job, state)

    def test_a_job_stopped_at_a_link_is_kept_and_the_row_says_why(self):
        got = self.done("failed", [{"kind": "compose", "steps_done": 0, "failed_at": "links", "links": [[self.data, "/etc", "system"]]}])
        self.assertEqual(got, f"nothing was run: {self.data} is a link to /etc on this node (the node's own system), and nobody has acknowledged it")
        self.assertEqual(self.kept()["node_links"], {"run": {self.data: ["/etc", "system"]}})
        self.assertEqual(devapp.risks("web", self.cfg, "main"),
                         [f"app mounts {self.data}, a link to /etc of the host: the node's own system, not a share"])

    def test_one_met_after_a_step_ran_is_said_as_a_job_stopped_part_way(self):
        # A build and a stop ran, and the link was made before the start:
        # what the job did is not "nothing".
        got = self.done("failed", [{"kind": "compose", "steps_done": 2, "failed_at": "links", "links": [[self.data, "/etc", "system"]]}])
        self.assertTrue(got.startswith("stopped part way: "), got)

    def test_a_result_from_an_agent_that_follows_nothing_changes_no_record(self):
        devapp.links_said("web", "main", [[self.data, "/etc", "system"]])
        self.done("failed", [{"kind": "compose", "steps_done": 0, "failed_at": "preparing"}])
        self.assertEqual(self.kept()["node_links"], {"run": {self.data: ["/etc", "system"]}})


class Node:
    """A queue that knows one node, its stores where a node may keep them."""
    def __init__(self, stores):
        self.stores = stores

    def node(self, nid):
        return {"id": nid, "reported": {"stores": {role: {"path": path, "free_mb": 1} for role, path in self.stores.items()}}}


class ItsNodesStores(Kept):
    """A bind of one of AerieOS's own stores on the node is listed for a
    person: under a data share it read as a share like any other, and a
    container a session built on auto wrote the tools every session there
    runs, or read another container's data, with nobody asked."""
    STORES = {"toolchains": "/mnt/SDK", "cache": "/mnt/cache/aerie", "artifacts": "/mnt/artifacts", "data": "/mnt/pool/aerie-data",
              "appdata": "/mnt/appdata"}

    def setUp(self):
        super().setUp()
        for name, value in (("queue", Node(self.STORES)), ("_instance_node", lambda p, i: "n1")):
            p = mock.patch.object(devapp, name, value)
            p.start()
            self.addCleanup(p.stop)

    def said(self, *binds, instance="main", **top):
        return devapp.risks("web", {"services": {"app": {"volumes": [f"{b}:/x" for b in binds]}}, **top}, instance)

    def test_each_store_is_named_by_what_it_holds(self):
        self.assertEqual(self.said("/mnt/SDK/n_1/gemini/bin"),
                         ["app mounts /mnt/SDK/n_1/gemini/bin of the host: AerieOS's own store on its node (the tools every session there runs), not a share"])
        got = self.said("/mnt/cache/aerie", "/mnt/artifacts/web", "/mnt/pool/aerie-data/home", "/mnt/appdata/other")
        for what in ("every space's caches", "what its jobs delivered", "the node agent's own files", "its containers' data"):
            self.assertEqual(sum(what in line for line in got), 1, (what, got))

    def test_a_folder_that_holds_a_store_is_one_and_a_share_beside_them_is_not(self):
        self.assertEqual(len(self.said("/mnt/pool", "/mnt/cache")), 2, "each holds a store")
        self.assertEqual(self.said("/mnt/media/films", "/mnt/SDK-other", "/srv/films", f"{self.ws}/web/data"), [])

    def test_the_instances_own_data_folder_is_its_own(self):
        self.assertEqual(self.said("/mnt/appdata/web", "/mnt/appdata/web/db"), [], "web's own instance is called web")
        self.assertEqual(len(self.said("/mnt/appdata/web-next", "/mnt/appdata")), 2, "another instance's, and every container's")

    def test_what_compose_reads_out_of_a_store_is_named_too(self):
        own = "/mnt/SDK/aerie/compose/web/instance.env"
        with mock.patch.object(devapp, "_node_stores", lambda p, i: ({"data": "/mnt/SDK/aerie", "toolchains": "/mnt/SDK/n_1"}, ())):
            said = lambda sv, **top: " | ".join(devapp.risks("web", {"services": {"app": sv}, **top}, "main"))   # noqa: E731
            self.assertIn("app reads /mnt/SDK/aerie/node.json of the host into itself: AerieOS's own store on its node (the node agent's own files)",
                          said({"env_file": ["/mnt/SDK/aerie/node.json"]}))
            self.assertIn("app reads /mnt/SDK/aerie/compose/api/instance.env", said({"env_file": "/mnt/SDK/aerie/compose/api/instance.env"}))
            self.assertIn("app reads /mnt/SDK/n_1 of the host", said({"build": {"context": "/mnt/SDK/n_1"}}))
            self.assertIn("k (secret) is read from /mnt/SDK/aerie/node.json of the host: AerieOS's own store",
                          said({}, secrets={"k": {"file": "/mnt/SDK/aerie/node.json"}}))
            self.assertIn("c (config) is read from /mnt/SDK/n_1/x of the host: AerieOS's own store",
                          said({}, configs={"c": {"file": "/mnt/SDK/n_1/x"}}))
            self.assertEqual(said({"env_file": [own]}), "", "this instance's own settings are its own")

    def test_a_volume_that_is_a_store_by_another_name(self):
        got = self.said(volumes={"v": {"driver_opts": {"type": "none", "o": "bind", "device": "/mnt/SDK"}}})
        self.assertEqual(got, ["the volume v is /mnt/SDK of the host by another name: AerieOS's own store on its node "
                               "(the tools every session there runs), not a share"])

    def test_a_compose_file_read_for_no_instance_has_no_node_to_ask(self):
        self.assertEqual(self.said("/mnt/SDK", instance=None), [])

    def test_a_link_the_node_said_leads_into_a_store_is_listed_and_the_job_carries_its_own_folder(self):
        devapp.links_said("web", "main", [[self.data, "/mnt/SDK/n_1", "store"]])
        self.assertEqual(devapp.risks("web", self.cfg, "main"),
                         [f"app mounts {self.data}, a link to /mnt/SDK/n_1 of the host: AerieOS's own store on its node, not a share"])
        self.assertIn("/mnt/appdata/web", devapp.link_watch("web", self.cfg, "main")["own"])

    def test_the_longest_store_a_path_is_in_is_the_one_said(self):
        self.assertEqual(devapp._in_store("/mnt/pool/aerie-data/x", {"data": "/mnt/pool/aerie-data", "cache": "/mnt/pool"}), "data")
        self.assertEqual(devapp._in_store("/mnt/pool/y", {"data": "/mnt/pool/aerie-data", "cache": "/mnt/pool"}), "cache")
        self.assertEqual(devapp._in_store("relative", {"data": "/mnt/pool"}), "")
        self.assertEqual(devapp._in_store("/", {"data": "/mnt/pool"}), "data", "the root holds every store (and is named as the system first)")


class AskedAgain(Kept):
    """Before a session's build waits for a person over a link its node
    told of, the node is asked again: the session may have taken the link
    out of its tree since, and nobody is asked about one that is not there."""
    class Queue:
        def __init__(self, answer):
            self.answer, self.asked = answer, []

        def node(self, nid):
            return {"id": nid, "reported": {}}

        def compose_read(self, principal, nid, spec, timeout=15):
            self.asked.append((principal, nid, spec))
            return self.answer

    def fresh(self, answer, node="n1"):
        q = self.Queue(answer)
        for name, value in (("queue", q), ("_instance_node", lambda p, i: node), ("_config", lambda p, i=None, env_extra=None: self.cfg),
                            ("_bump", lambda: None)):
            p = mock.patch.object(devapp, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(devactions, "shipped", lambda project, instance: False)
        p.start()
        self.addCleanup(p.stop)
        return devactions.links_fresh("web", "main", "session:s1"), q

    def test_a_link_taken_out_since_is_off_the_list_before_anybody_is_asked(self):
        devapp.links_said("web", "main", [[self.data, "/etc", "system"]])
        self.assertEqual(len(devapp.risks("web", self.cfg, "main")), 1)
        got, q = self.fresh({"state": "succeeded", "outputs": [{"kind": "compose", "steps_done": 0, "links": []}]})
        self.assertTrue(got)
        self.assertEqual(devapp.risks("web", self.cfg, "main"), [], "nothing left to ask a person about")
        principal, nid, spec = q.asked[0]
        self.assertEqual((principal, nid, spec["files"], spec["dirs"]), ("session:s1", "n1", {}, []), "a read: nothing written, nothing made")
        self.assertEqual(spec["links"]["paths"], [self.data])

    def test_one_still_there_is_kept_as_the_node_says_it_leads_now(self):
        devapp.links_said("web", "main", [[self.data, "/etc", "system"]])
        got, _q = self.fresh({"state": "succeeded", "outputs": [{"kind": "compose", "steps_done": 0, "links": [[self.data, "/root", "system"]]}]})
        self.assertTrue(got)
        self.assertEqual(devapp.node_links("web", "main"), {self.data: ["/root", "system"]})

    def test_a_node_that_does_not_answer_leaves_the_list_as_it_was(self):
        devapp.links_said("web", "main", [[self.data, "/etc", "system"]])
        for answer in ({"error": "box is not answering"}, {"state": "failed", "outputs": []}, {"state": "succeeded", "outputs": [{"kind": "compose"}]}):
            got, _q = self.fresh(answer)
            self.assertFalse(got, answer)
            self.assertEqual(devapp.node_links("web", "main"), {self.data: ["/etc", "system"]})

    def test_a_node_that_told_of_none_is_not_asked(self):
        got, q = self.fresh({"state": "succeeded", "outputs": []})
        self.assertEqual((got, q.asked), (False, []))


class ARead(unittest.TestCase):
    """nodes.compose_read: a compose job with nothing to run, waited for,
    its record dropped once its answer is in hand."""
    def setUp(self):
        nodes.configure(state=tempfile.mkdtemp())
        mint = nodes.enroll_mint("user:test", "box")
        nodes.enroll(nodes.authenticate(mint["token"]), {"cpu": 2, "mem_mb": 4096, "arch": "x86_64", "system": "linux",
                                                         "session": {"up": True, "user": "b"}}, "10.0.0.5", user="bb")
        self.nid = mint["id"]

    def test_the_node_is_handed_a_plan_of_nothing_and_its_word_comes_back(self):
        seen = {}

        def node():
            j = nodes.job_next(self.nid, 10)
            seen.update(type=j.get("type"), spec=j.get("spec"), id=j.get("id"))
            nodes.job_result(self.nid, j["id"], "succeeded", 0, "", [{"kind": "compose", "steps_done": 0, "links": [["/w/data", "/etc", "system"]]}])
        t = threading.Thread(target=node)
        t.start()
        got = nodes.compose_read("user:test", self.nid, {"name": "web", "files": {}, "dirs": [], "links": {"paths": ["/w/data"]},
                                                         "plan": [{"name": "starting", "argv": ["docker", "compose", "up"]}]})
        t.join(10)
        self.assertEqual(got, {"state": "succeeded", "outputs": [{"kind": "compose", "steps_done": 0, "links": [["/w/data", "/etc", "system"]]}]})
        self.assertEqual((seen["type"], seen["spec"]["plan"], seen["spec"]["links"]), ("compose", [], {"paths": ["/w/data"]}),
                         "whatever plan it was handed, the job has none: a read starts nothing")
        self.assertIsNone(nodes.job(seen["id"]), "a read nobody asked to see leaves no record")

    def test_a_node_that_does_not_take_it_is_said_and_the_job_taken_back(self):
        got = nodes.compose_read("user:test", self.nid, {"name": "web", "files": {}, "dirs": []}, timeout=1)
        self.assertIn("error", got)
        states = [r["state"] for r in nodes._rows("SELECT state FROM jobs", ())]
        self.assertNotIn("queued", states, "nothing left in the queue for the node to run later")


if __name__ == "__main__":
    unittest.main()
