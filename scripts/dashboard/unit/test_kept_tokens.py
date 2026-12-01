"""A token a person already keeps is offered for a repository in place of
typing one again: which of their own entries for the host reach it, by the
host's answer and never showing a token; a pick is opened for that one use,
only from the asker's own store, and a typed token wins over it. And a space
cloned without push rights is given them only by a credential that was tried
for write first. Every token here is made up."""
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import forges  # noqa: E402
import git as guard  # noqa: E402
import gitcreds  # noqa: E402
import projects  # noqa: E402

ADA = "u_0000000a"
ORG = "https://ada-org:ghp_orgorgorgorgorgorg1@github.com"
OWN = "https://ada:ghp_ownownownownownown2@github.com"
OLD = "https://ada-old:ghp_oldoldoldoldoldold3@github.com"
LINES = {"f_org": ORG, "f_own": OWN, "f_old": OLD}
KEPT = [{"id": "f_own", "host": "github.com", "login": "ada", "scheme": "https", "at": 30},
        {"id": "f_org", "host": "github.com", "login": "ada-org", "scheme": "https", "at": 20},
        {"id": "f_old", "host": "github.com", "login": "ada-old", "scheme": "https", "at": 10}]


def access(entry, host, token, path, scheme="https"):
    """The host's answer, as forges.token_access gives it."""
    if "old" in token:
        return {"missing": ["a token the host accepts: it was refused"], "notes": []}
    if "own" in token:
        return {"missing": [f"access to {path}: GitHub says this token cannot see it"], "notes": []}
    return {"missing": [], "notes": []}


def run(cmd, cwd=None, timeout=120, env=None, split_err=False, register=None):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env=env, timeout=timeout, check=False, stdin=subprocess.DEVNULL)
    out, err = p.stdout or "", p.stderr or ""
    if not split_err:
        out, err = out + err, ""
    return {"cmd": shlex.join(cmd), "code": p.returncode, "out": out, "err": err}


def git(*a, cwd=None):
    subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, stdin=subprocess.DEVNULL,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.test",
                            GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.test"))


class World(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ws, state = self.tmp / "ws", self.tmp / "state"
        self.ws.mkdir()
        state.mkdir()
        projects.configure(run=run, workspace=self.ws, agent_keys=lambda: [], gh_authed=lambda: False,
                           ensure_deploy_alias=lambda *a: "", project_name=re.compile(r"[A-Za-z0-9._-]+"),
                           state=state, home=self.tmp, write_json=lambda p, d: Path(p).write_text(json.dumps(d)))
        was = (guard.STATE, guard.paths)
        guard.STATE, guard.paths = state, None
        self.addCleanup(lambda: setattr(guard, "STATE", was[0]) or setattr(guard, "paths", was[1]))
        self.opened = []
        for p in (mock.patch.object(gitcreds, "kept", lambda uid, host: [dict(f) for f in KEPT] if uid == ADA and host == "github.com" else []),
                  mock.patch.object(gitcreds, "kept_line", self.line),
                  mock.patch.object(forges, "token_access", access)):
            p.start()
            self.addCleanup(p.stop)

    def line(self, uid, fid, why="", project=""):
        self.opened.append((uid, fid, why, project))
        return LINES.get(fid, "") if uid == ADA else ""


class Offer(World):
    def test_the_tokens_that_reach_it_come_first_and_none_is_shown(self):
        got, code = projects.kept_tokens(ADA, "https://github.com/Org/app")
        self.assertEqual(code, 200)
        self.assertEqual(got["host"], "github.com")
        self.assertEqual([(t["id"], t["reaches"]) for t in got["tokens"]], [("f_org", True), ("f_own", None), ("f_old", False)])
        org, own, old = got["tokens"]
        self.assertEqual(org["said"], "reaches this repository")
        self.assertIn("GitHub shows it no repository at Org/app", own["said"])
        self.assertIn("no longer accepts it", old["said"])
        self.assertNotIn("ghp_", json.dumps(got), "a row is offered to be used, never read")
        self.assertTrue(all("which of their tokens reaches Org/app" in o[2] for o in self.opened), "each look is logged as what it was")

    def test_another_persons_store_and_another_host_offer_nothing(self):
        self.assertEqual(projects.kept_tokens("u_0000000b", "https://github.com/Org/app")[0]["tokens"], [])
        self.assertEqual(projects.kept_tokens(ADA, "https://gitlab.com/Org/app")[0]["tokens"], [])
        self.assertEqual(projects.kept_tokens(ADA, "not an address")[0], {"tokens": [], "host": ""})
        self.assertEqual(projects.kept_tokens("", "https://github.com/Org/app")[0]["tokens"], [])

    def test_a_locked_store_says_so_on_the_row(self):
        with mock.patch.object(gitcreds, "kept_line", lambda *a, **k: ""):
            rows = projects.kept_tokens(ADA, "https://github.com/Org/app")[0]["tokens"]
        self.assertTrue(all(r["locked"] and r["reaches"] is None and "locked" in r["said"] for r in rows))

    def test_a_token_that_reads_and_cannot_push_does_not_count_as_reaching(self):
        short = lambda *a, **k: {"missing": ["write access to Org/app: GitHub says this token can read it and not push"], "notes": []}  # noqa: E731
        with mock.patch.object(forges, "token_access", short):
            row = projects.kept_tokens(ADA, "https://github.com/Org/app")[0]["tokens"][0]
        self.assertIsNone(row["reaches"])
        self.assertIn("cannot push to it", row["said"])
        narrow = lambda *a, **k: {"missing": ["the workflow scope: without it a push that changes anything under .github/workflows is refused"], "notes": []}  # noqa: E731
        with mock.patch.object(forges, "token_access", narrow):
            row = projects.kept_tokens(ADA, "https://github.com/Org/app")[0]["tokens"][0]
        self.assertTrue(row["reaches"])
        self.assertIn("without the workflow scope", row["said"])


class Pick(World):
    def test_a_pick_is_the_askers_own_entry_for_that_host_opened_for_the_use(self):
        tok, user, why = projects._kept_token({"account": "f_org", "_uid": ADA}, "github.com", "linked app", "app")
        self.assertEqual((tok, user, why), ("ghp_orgorgorgorgorgorg1", "ada-org", ""))
        self.assertEqual(self.opened[-1], (ADA, "f_org", "linked app", "app"))
        self.assertEqual(projects._kept_token({"_uid": ADA}, "github.com", "x"), ("", "", ""), "no pick, nothing opened")
        for req, host in (({"account": "f_org", "_uid": "u_0000000b"}, "github.com"), ({"account": "f_org"}, "github.com"),
                          ({"account": "f_nope", "_uid": ADA}, "github.com"), ({"account": "f_org", "_uid": ADA}, "gitlab.com")):
            tok, user, why = projects._kept_token(req, host, "x")
            self.assertEqual(tok, "")
            self.assertIn("not a token you keep for", why)

    def test_a_locked_store_is_said_with_what_to_do(self):
        with mock.patch.object(gitcreds, "kept_line", lambda *a, **k: ""):
            tok, _user, why = projects._kept_token({"account": "f_org", "_uid": ADA}, "github.com", "x")
        self.assertEqual(tok, "")
        self.assertIn("unlock it under You, or type a token here", why)

    def link_with(self, req):
        dest = self.ws / "app"
        dest.mkdir(exist_ok=True)
        if not (dest / ".git").exists():
            git("init", "-q", "-b", "main", cwd=dest)
        seen = {}
        with mock.patch.object(forges, "whoami", lambda *a, **k: "someone"), \
                mock.patch.object(projects, "write_token", lambda name, token, host, scheme="https", user="", uid="": seen.update(token=token, user=user, uid=uid) or "helper"), \
                mock.patch.object(projects, "_start", lambda *a, **k: None):
            got, code = projects.link({"name": "app", "url": "https://github.com/Org/app", "_uid": ADA, **req})
        return got, code, seen

    def test_link_takes_the_pick_in_place_of_a_typed_token_and_keeps_it_as_itself(self):
        got, code, seen = self.link_with({"account": "f_org"})
        self.assertEqual(code, 200, got)
        self.assertEqual(seen, {"token": "ghp_orgorgorgorgorgorg1", "user": "ada-org", "uid": ADA},
                         "the entry's own user spells the line, so the entry kept is the one picked")

    def test_a_typed_token_wins_over_a_pick(self):
        typed = "ghp_typedtypedtypedtypedtyped4"
        got, code, seen = self.link_with({"account": "f_org", "token": typed})
        self.assertEqual(code, 200, got)
        self.assertEqual((seen["token"], seen["user"]), (typed, "someone"))
        self.assertFalse(any(o[1] == "f_org" and "linked" in o[2] for o in self.opened), "and the pick was not opened")

    def test_a_pick_that_is_not_theirs_links_nothing(self):
        got, code, seen = self.link_with({"account": "f_nope"})
        self.assertEqual(code, 400)
        self.assertIn("not a token you keep for github.com", got["error"])
        self.assertEqual(seen, {})


class Allow(World):
    URL = "https://github.com/Org/app.git"

    def clone(self, name="app"):
        dest = self.ws / name
        dest.mkdir()
        git("init", "-q", "-b", "main", cwd=dest)
        (dest / "f").write_text("x")
        git("add", "f", cwd=dest)
        git("commit", "-qm", "one", cwd=dest)
        git("remote", "add", "origin", self.URL, cwd=dest)
        projects.set_push_hook(dest, False)
        return dest

    def allow(self, req, test):
        kept = {}
        with mock.patch.object(projects, "auth_test", test), mock.patch.object(forges, "whoami", lambda *a, **k: "someone"), \
                mock.patch.object(projects, "write_token", lambda name, token, host, scheme="https", user="", uid="": kept.update(token=token, user=user, uid=uid) or ""):
            got, code = projects.allow_push({"name": "app", "_uid": ADA, **req})
        return got, code, kept

    def test_a_token_that_pushes_gives_the_space_its_rights_and_takes_the_hook_off(self):
        dest = self.clone()
        hook = dest / ".git" / "hooks" / "pre-push"
        self.assertTrue(hook.exists(), "a clone without push rights refuses at its hook")
        tried = []
        ok = lambda name, typed="", uid=None: (tried.append(typed), ({"read": True, "push": True, "missing": [], "notes": []}, 200))[1]  # noqa: E731
        got, code, kept = self.allow({"account": "f_org"}, ok)
        self.assertEqual(code, 200, got)
        self.assertEqual(tried, ["ghp_orgorgorgorgorgorg1"], "tried for write before anything was recorded")
        self.assertEqual(kept, {"token": "ghp_orgorgorgorgorgorg1", "user": "ada-org", "uid": ADA})
        self.assertTrue(projects.may_push("app"))
        self.assertEqual(projects.push_how("app"), "token")
        self.assertFalse(hook.exists())
        self.assertIn("may push to github.com/Org/app now", got["said"])
        self.assertIn("may push already", self.allow({"account": "f_org"}, ok)[0]["error"])

    def test_a_token_that_cannot_push_changes_nothing_and_says_what_it_lacks(self):
        dest = self.clone()
        no = lambda name, typed="", uid=None: ({"read": True, "push": False, "missing": ["write access: the host refused"], "notes": []}, 200)  # noqa: E731
        got, code, kept = self.allow({"token": "ghp_typedtypedtypedtypedtyped4"}, no)
        self.assertEqual(code, 400)
        self.assertEqual(got["error"], "GitHub refused a push to github.com/Org/app with that token, so nothing was changed")
        self.assertEqual(got["missing"], ["write access: the host refused"], "what git said stays in the answer, off the row")
        self.assertEqual(kept, {}, "a token that cannot push is not kept")
        blind = lambda name, typed="", uid=None: ({"read": False, "push": None, "missing": ["read access: fatal: unable to access"], "notes": []}, 200)  # noqa: E731
        got, code, kept = self.allow({"token": "ghp_typedtypedtypedtypedtyped4"}, blind)
        self.assertEqual((code, got["error"]), (400, "that token could not read github.com/Org/app, so nothing was changed"))
        self.assertFalse(projects.may_push("app"))
        self.assertTrue((dest / ".git" / "hooks" / "pre-push").exists())

    def test_it_needs_a_credential_a_remote_and_a_repository_nobody_else_pushes_to(self):
        self.clone()
        boom = lambda *a, **k: self.fail("nothing is tried")  # noqa: E731
        self.assertIn("needs an access token or a deploy key", self.allow({}, boom)[0]["error"])
        self.assertIn("no key named", self.allow({"key": "nope"}, boom)[0]["error"])
        projects.grant_push("other", "github.com", "org/app", "token")
        self.assertIn("other already pushes to github.com/Org/app", self.allow({"account": "f_org"}, boom)[0]["error"])
        bare = self.ws / "bare"
        bare.mkdir()
        git("init", "-q", cwd=bare)
        self.assertIn("has no remote", projects.allow_push({"name": "bare", "_uid": ADA, "account": "f_org"})[0]["error"])
        self.assertEqual(projects.allow_push({"name": "nope"})[1], 400)


if __name__ == "__main__":
    unittest.main()
