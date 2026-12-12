"""A space's own schedules: one of a table's named actions and never a
script, the limits a space is held to, the dials at the add and again at
each run, the ask a person allows, and a refused run as the run's result."""
import json
import os
import sys
import tempfile
import unittest
from contextlib import contextmanager

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

import schedules  # noqa: E402
import spaceschedules  # noqa: E402


def _write(path, data):
    with open(path, "w") as f:
        json.dump(data, f)


class Devapp:
    """A space with its own container, `main`, and a second, `docs`."""
    MAIN = "main"

    def __init__(self):
        self.own_machine = False
        self.risks = []
        self.beside = []

    def instance_key(self, project, name):
        return "main" if name == project else name

    def only_instance(self, project):
        return "main"

    def instances(self, project):
        return ["main", "docs"]

    def compose_file(self, project, inst="main"):
        return "/w/compose.yml"

    def pname(self, project, inst="main"):
        return project if inst == "main" else inst

    def instance_nodes(self, project):
        return {"main": "n1", "docs": "n1"}

    def node_name(self, nid):
        return "bench"

    def on_own_machine(self, project, inst="main"):
        return self.own_machine

    def unacked_risks(self, project, inst="main"):
        return self.risks

    def is_file_source(self, project, inst="main"):
        return False

    def beside_new(self, project, inst="main", cfg=None):
        return self.beside

    def _config(self, project, inst="main"):
        return {}


class Devactions:
    def __init__(self):
        self.built = []

    @contextmanager
    def acting_as(self, principal):
        self.as_ = principal
        yield

    def rebuild(self, project, inst, gate=True, approved=True):
        self.built.append((project, inst, gate, approved, self.as_))
        return {"job": f"j{len(self.built)}"}


class Kube:
    def env_of(self, space, name):
        return {"staging": {"name": "staging"}, "live": {"name": "live", "production": True}}.get(name)


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.dir, True)
        schedules.configure(state=self.dir, write_json=_write)
        self.prefs = {"schedules": "auto", "devbuild": "auto", "kube": "auto", "node": "n1"}
        self.devapp, self.devactions = Devapp(), Devactions()
        self.asked, self.deployed, self.audited = [], [], []

        def ask(why, project, held, to_uid, to_name, asker_name=""):
            if not why:
                return {"error": "say what the schedule is for"}
            self.asked.append((why, project, held, to_uid))
            return {"ok": True, "id": len(self.asked), "to": to_name}

        def deploy(project, env, ref, principal, uid, said):
            self.deployed.append((project, env, ref, principal, uid, said))
            return {"ok": True, "job": "d1"}
        spaceschedules.configure(prefs_get=lambda p: dict(self.prefs), devapp=self.devapp, devactions=self.devactions,
                                 kube=Kube(), key_of=lambda p: p, label=lambda p: p.title(), is_project=lambda p: p == "site",
                                 deploy=deploy, ask=ask, owner=lambda p: ("u_own", "Sam"),
                                 audit=lambda *a: self.audited.append(a))

    def add(self, name="nightly", cron="0 4 * * *", does="rebuild", args=(), why=""):
        return spaceschedules.add("site", {"name": name, "cron": cron, "does": does, "args": list(args), "why": why},
                                  uid="u_ann", asker="ann", principal="user:ann")

    def queue(self, s, argv, by):
        return spaceschedules.run(s)


class TheTable(Case):
    def test_an_action_is_one_of_the_table_and_never_a_script(self):
        for does in ("bash", "build", "test", "run", ""):
            r, status = self.add(does=does, args=["-c", "true"])
            self.assertEqual(status, 400, does)
            self.assertIn("never a script", r["error"])
        self.assertEqual(schedules.of_space("site"), [])

    def test_a_rebuild_names_a_container_the_space_has(self):
        r, status = self.add(args=["nope"])
        self.assertEqual(status, 400)
        self.assertIn("no container called nope", r["error"])
        r, status = self.add(args=["docs"])
        self.assertEqual((status, r["schedule"]["does"], r["schedule"]["node_name"]), (200, "rebuild docs", "bench"))
        self.assertEqual(self.add(name="main-too")[0]["schedule"]["does"], "rebuild site")

    def test_a_deploy_names_an_environment_and_never_production(self):
        self.assertIn("no environment called nope", self.add(does="deploy", args=["nope"])[0]["error"])
        self.assertIn("marked production", self.add(does="deploy", args=["live"])[0]["error"])
        self.assertIn("a branch, a tag or a commit", self.add(does="deploy", args=["staging", "a b"])[0]["error"])
        r, status = self.add(does="deploy", args=["staging", "main"])
        self.assertEqual((status, r["schedule"]["does"]), (200, "deploy main to staging"))

    def test_the_admins_door_never_turns_one_into_a_script(self):
        sid = self.add()[0]["schedule"]["id"]
        for req in ({"script": "true"}, {"system": {"apply": "storage-array", "config": {"array": "sync"}}}, {"as": "root"},
                    {"node": "n9"}, {"cron": "* * * * *"}, {"name": "x"}):
            self.assertIn("named action", schedules.save({"id": sid, **req}, "user:root")["error"], req)
        self.assertEqual(schedules.get(sid)["script"], "")
        self.assertFalse(schedules.save({"id": sid, "on": False}, "user:root")["schedule"]["on"])
        on = schedules.save({"id": sid, "on": True}, "user:root")["schedule"]
        self.assertEqual((on["on"], on["allowed_by"]), (True, "user:root"))


class TheLimits(Case):
    def test_a_name_is_one_word_and_a_timetable_is_hourly_at_the_most(self):
        self.assertIn("one word", self.add(name="two words")[0]["error"])
        self.assertIn("five fields", self.add(cron="daily")[0]["error"])
        for often in ("* * * * *", "*/15 * * * *", "0,30 * * * *"):
            self.assertIn("hourly at the most", self.add(cron=often)[0]["error"], often)
        self.assertEqual(self.add(cron="15 * * * *")[1], 200)

    def test_a_space_keeps_a_handful_and_a_name_again_changes_that_one(self):
        for i in range(schedules.SPACE_MAX):
            self.assertEqual(self.add(name=f"s{i}")[1], 200)
        self.assertIn(f"{schedules.SPACE_MAX} schedules at most", self.add(name="one-more")[0]["error"])
        r, status = self.add(name="s0", cron="30 6 * * 1")
        self.assertEqual((status, r["schedule"]["words"]), (200, "Mondays at 6:30"))
        self.assertEqual(len(schedules.of_space("site")), schedules.SPACE_MAX)


class TheDials(Case):
    def test_deny_on_either_dial_refuses_the_add_naming_the_setting(self):
        self.prefs["schedules"] = "deny"
        r, status = self.add()
        self.assertEqual(status, 403)
        self.assertIn("Set schedules is deny", r["error"])
        self.prefs.update(schedules="auto", devbuild="deny")
        r, status = self.add()
        self.assertEqual(status, 403)
        self.assertIn("Run its container is deny", r["error"])

    def test_ask_on_either_dial_puts_it_to_a_person_and_their_allow_makes_it(self):
        for dials in ({"schedules": "ask"}, {"devbuild": "ask"}):
            self.prefs.update(schedules="auto", devbuild="auto")
            self.prefs.update(dials)
            self.asked.clear()
            self.assertIn("say what the schedule is for", self.add()[0]["error"])
            r, status = self.add(why="the site reads a number that moves daily")
            self.assertEqual((status, r["asked"], r["name"]), (200, True, "nightly"), dials)
            self.assertEqual(schedules.of_space("site"), [], "nothing is made until a person allows it")
            why, project, held, to = self.asked[0]
            self.assertEqual((to, held["words"], held["said"], held["node_name"], held["args"]),
                             ("admins", "daily at 4:00", "rebuild site", "bench", []))
            made = spaceschedules.allowed("site", held, "Sam")
            self.assertEqual((made["schedule"]["allowed_by"], made["schedule"]["by"]), ("Sam", "a session of ann"))
            schedules.space_remove("site", "nightly")

    def test_a_deploys_ask_goes_to_the_spaces_owner(self):
        self.prefs["kube"] = "ask"
        self.add(does="deploy", args=["staging"], why="the staging site follows main")
        self.assertEqual(self.asked[0][3], "u_own")

    def test_on_the_controllers_own_machine_a_rebuild_always_asks(self):
        self.devapp.own_machine = True
        self.assertTrue(self.add(why="daily")[0]["asked"])

    def test_a_sessions_resume_and_run_are_under_the_dials(self):
        self.add()
        ch = lambda act, **kw: spaceschedules.change("site", act, "nightly", session=True, by="a session of ann",  # noqa: E731
                                                     principal="user:ann", queue=self.queue, **kw)
        self.assertEqual(ch("pause")[1], 200)
        self.assertFalse(schedules.of_space("site")[0]["on"])
        self.prefs["devbuild"] = "ask"
        self.assertIn("asks a person here", ch("resume")[0]["error"])
        self.assertIn("waits for a person here", ch("run")[0]["error"])
        self.prefs["devbuild"] = "auto"
        self.assertEqual(ch("resume")[1], 200)
        r, status = ch("run")
        self.assertEqual((status, r["job"]), (200, "j1"))
        self.prefs["schedules"] = "deny"
        for act in ("pause", "resume", "run", "rm"):
            self.assertEqual(ch(act)[1], 403, act)
        self.assertEqual(spaceschedules.change("site", "rm", "nope", session=True)[1], 404)


class TheRun(Case):
    def fire(self):
        s = schedules.of_space("site")[0]
        return schedules.fire(s, "schedule", self.queue)

    def test_a_run_is_the_actions_own_call_and_says_yes_to_nothing(self):
        self.add()
        self.assertEqual(self.fire(), {"job": "j1"})
        project, inst, gate, approved, principal = self.devactions.built[0]
        self.assertEqual((project, inst, gate, approved, principal), ("site", "main", False, False, "space-schedule:nightly"))
        self.assertEqual(schedules.of_space("site")[0]["last"]["job"], "j1")

    def test_a_deploy_runs_as_the_account_whose_session_set_it(self):
        self.add(does="deploy", args=["staging", "main"])
        self.assertEqual(self.fire(), {"job": "d1"})
        self.assertEqual(self.deployed[0][:5], ("site", "staging", "main", "space-schedule:nightly", "u_ann"))

    def test_deny_on_either_dial_at_that_minute_refuses_the_run_and_the_schedule_stays(self):
        self.add()
        for dial, named in (("schedules", "Set schedules"), ("devbuild", "Run its container")):
            self.prefs.update(schedules="auto", devbuild="auto")
            self.prefs[dial] = "deny"
            r = self.fire()
            self.assertIn(f"{named} is deny", r["error"])
        self.assertEqual(self.devactions.built, [])
        s = schedules.of_space("site")[0]
        self.assertTrue(s["on"])
        self.assertIn("is deny", s["last"]["error"])
        rows = schedules.attention(lambda j: "", shown=lambda x: bool(x.get("space")))
        self.assertEqual([(r["bad"], r["project"]) for r in rows], [(True, "site")])

    def test_where_the_action_asks_a_run_needs_a_person_to_have_allowed_the_schedule(self):
        self.add()
        self.prefs["devbuild"] = "ask"
        self.assertIn("nobody allowed this schedule", self.fire()["error"])
        schedules.space_set("site", "nightly", True, by="Sam", allowed_by="Sam")
        self.assertEqual(self.fire(), {"job": "j1"})

    def test_a_compose_file_that_reaches_past_its_folder_is_refused_not_acknowledged(self):
        self.add()
        self.devapp.risks = ["mounts /var/run/docker.sock"]
        self.assertIn("more than its own folder", self.fire()["error"])
        self.devapp.risks, self.devapp.beside = [], ["db"]
        self.assertIn("runs db beside the app", self.fire()["error"])
        self.assertEqual(self.devactions.built, [])

    def test_a_persons_run_now_is_under_no_dial(self):
        self.add()
        self.prefs.update(schedules="deny", devbuild="deny")
        r, status = spaceschedules.change("site", "run", "nightly", session=False, by="Sam", principal="user:Sam", queue=self.queue)
        self.assertEqual((status, r["job"]), (200, "j1"))
        self.assertEqual(self.devactions.built[0][4], "user:Sam")

    def test_the_timer_fires_a_spaces_schedule_when_it_is_due(self):
        self.add()
        s = schedules.of_space("site")[0]
        fired = schedules.tick(self.queue, lambda j: "succeeded", now=s["next_at"] + 5)
        self.assertEqual(fired, [s["id"]])
        self.assertEqual(len(self.devactions.built), 1)

    def test_the_token_moves_when_a_schedule_is_written(self):
        was = schedules.rev()
        self.add()
        made = schedules.rev()
        self.assertNotEqual(made, was)
        self.prefs["devbuild"] = "deny"
        self.fire()
        self.assertNotEqual(schedules.rev(), made, "a refused run is a change a page must hear of")

    def test_a_space_that_is_gone_takes_its_schedules_with_it(self):
        self.add()
        self.add(name="weekly", cron="0 5 * * 0")
        self.assertEqual(schedules.space_forget("site"), 2)
        self.assertEqual(schedules.of_space("site"), [])


if __name__ == "__main__":
    unittest.main()
