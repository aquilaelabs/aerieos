"""The pack builder: its table of fields held to the pack format's own table
of keys, so a key the format gains fails here until the builder draws it or
names it as left to hand editing; what it writes (a zip python's zipfile
opens); and the server's side of it: the check a form asks as it is typed,
a pointer file read as data, where a pointer's copy of a manifest differs
from the repository's, a sideloaded pack's repository asked for its newest
commit, and a kept pack's own pointer."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import nasapps  # noqa: E402
import packformat  # noqa: E402
import statefile  # noqa: E402
import toolpacks  # noqa: E402

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "page-packbuilder.js"
CORE_TEST = HERE / "packbuilder-core.mjs"
NODE = shutil.which("node")


def table():
    """PB_TABLE as the page script writes it: the JSON between its marks."""
    text = SCRIPT.read_text(encoding="utf-8")
    body = text.split("// PB-TABLE-BEGIN", 1)[1].split("// PB-TABLE-END", 1)[0].strip()
    assert body.startswith("const PB_TABLE = ") and body.endswith(";"), body[:40]
    return json.loads(body[len("const PB_TABLE = "):-1])


def leaves(part, path=""):
    """Every key the format knows, as a path to a value: `.` into an
    object, `[]` into a list's items, `.*` for keys that are the manifest's own."""
    if part is None:
        return [path]
    if isinstance(part, list):
        return leaves(part[0], path + "[]")
    out = []
    for k, v in part.items():
        out += leaves(v, f"{path}.{k}" if path else k)
    return out


_seen = set()


def key_paths():
    """KEYS' leaves, a part that holds itself (a config field's own fields) walked once."""
    def walk(part, path):
        if part is None:
            return [path]
        if id(part) in _seen:
            return [path]
        if isinstance(part, list):
            return walk(part[0], path + "[]")
        _seen.add(id(part))
        try:
            out = []
            for k, v in part.items():
                out += walk(v, f"{path}.{k}" if path else k)
            return out
        finally:
            _seen.discard(id(part))
    return walk(packformat.KEYS, "")


def drawn(defs):
    """The paths a list of the table's fields draws, in key_paths' words."""
    out = []
    for d in defs:
        p, t = d["path"], d["type"]
        if t in ("map", "lists"):
            out.append(p + ".*")
        elif t in ("rows", "list", "named"):
            head = p + (".*" if t == "named" else "[]")
            out += [f"{head}.{s['key']}" + (".*" if s["type"] == "files" else "") for s in d["rows"] if s["key"] != "*"]
        else:
            out.append(p)
    return out


# What packformat.KEYS still knows of an agent AerieOS shipped before every
# agent was a pack (it says so beside them): words of a recipe and jobs no
# pack has, so no form draws these and nobody writes them by hand.
GONE = tuple("agent." + k for k in ("install", "update_job", "login_job", "logout_job", "latest_url", "reported", "state", "tool", "rev", "guards"))


def under(path, head):
    return path == head or path.startswith((head + ".", head + "[]"))


class Table(unittest.TestCase):
    def setUp(self):
        self.t = table()

    def test_every_key_of_the_format_is_a_field_or_left_to_hand_editing(self):
        keys, fields = [k for k in key_paths() if k not in GONE], drawn(self.t["tool"])
        self.assertEqual([k for k in GONE if k not in key_paths()], [], "GONE names a key the format no longer knows")
        hand = self.t["hand"] + self.t["auto"]
        lost = [k for k in keys if k not in fields and not any(under(k, h) for h in hand)]
        self.assertEqual(lost, [], "packformat.KEYS names keys the pack builder neither draws nor lists under hand: "
                         "add a field to PB_TABLE.tool in page-packbuilder.js, or the key to PB_TABLE.hand")
        both = [k for k in fields if any(under(k, h) for h in hand)]
        self.assertEqual(both, [], "a key is a field and left to hand editing at once")

    def test_every_field_is_a_key_of_the_format(self):
        keys = set(key_paths())
        self.assertEqual([f for f in drawn(self.t["tool"]) if f not in keys], [], "PB_TABLE.tool draws a key packformat.KEYS does not name")
        self.assertEqual([h for h in self.t["hand"] + self.t["auto"] if not any(under(k, h) for k in keys)], [],
                         "PB_TABLE.hand names a key packformat.KEYS does not have any more")

    def test_a_blank_form_is_written_for_this_build(self):
        # The newest format its kind can need, at this build's second
        # number: a skills pack says the format that first knew its kind,
        # and no other kind is written past what it uses.
        written = (packformat.WRITTEN_FORMAT, f"{packformat.WRITTEN_FORMAT}.{packformat.MINOR}")
        self.assertEqual((self.t["format"], self.t["framework"]), written)
        for doc in self.t["blank"].values():
            self.assertEqual((doc["format"], doc["framework"]), written)
        self.assertEqual((self.t["skillsSays"]["format"], self.t["skillsSays"]["framework"]),
                         (packformat.SKILLS_FORMAT, f"{packformat.SKILLS_FORMAT}.{packformat.MINOR}"))
        self.assertEqual(packformat.SKILLS_FORMAT, packformat.FORMAT)
        self.assertEqual((self.t["pointer"], self.t["pointer_max"]), (toolpacks.POINTER_FORMAT, toolpacks.POINTER_MAX))
        self.assertEqual([k for k, _ in self.t["kinds"]], ["toolchain", "pack", "skills", "agent", "app"])
        self.assertTrue(set(k for k, _ in self.t["kinds"]) <= set(packformat.KINDS))

    def test_a_choice_offers_what_its_validator_takes(self):
        tool = {d["path"]: d for d in self.t["tool"]}
        app = {d["path"]: d for d in self.t["app"]}
        self.assertEqual(tool["agent.briefing.how"]["choices"], list(toolpacks.PACK_AGENT_BRIEFING))
        self.assertEqual(tool["agent.hooks.shape"]["choices"], list(toolpacks.PACK_AGENT_SHAPES))
        self.assertEqual(tool["system"]["keys"], list(toolpacks.SYSTEM_NAMES))
        for p in tool["platforms"]["choices"] + app["platforms"]["choices"]:
            self.assertTrue(toolpacks.PLATFORM.fullmatch(p), p)
        self.assertEqual(app["check.how"]["choices"], list(packformat.CHECK_HOWS))
        self.assertEqual(sorted(p[len("check."):] for p in app if p.startswith("check.")),
                         sorted({k for keys in packformat.CHECK_KEYS.values() for k in keys}), "a check's keys, each a field")
        self.assertEqual(next(s for s in app["fields"]["rows"] if s["key"] == "kind")["choices"], list(nasapps.FIELD_KINDS))
        self.assertEqual([s["key"] for s in tool["use"]["rows"]], ["about", "run", "files", "expect.stdout"])
        self.assertEqual(sorted(s["key"].split(".")[0] for s in tool["use"]["rows"]), sorted(packformat.USE_KEYS))

    def test_the_address_rules_are_the_servers(self):
        # The form says when a pointer can be written by the rule the server
        # reads one by: the two patterns are the same text.
        text = SCRIPT.read_text(encoding="utf-8")
        js = lambda name: re.search(rf"const {name} = /(.*)/;", text).group(1).replace("\\/", "/")  # noqa: E731
        self.assertEqual(js("ADDRESS"), toolpacks.URL.pattern)
        self.assertEqual(js("FOLDER"), "^" + toolpacks.PATH_IN.pattern + "$")
        self.assertEqual(js("COMMIT"), "^[0-9a-f]{40}$")

    def test_the_page_carries_it(self):
        html = (HERE.parent / "index.html").read_text(encoding="utf-8")
        self.assertIn('<script src="page-packbuilder.js"></script>', html)
        self.assertLess(html.index("page-packbuilder.js"), html.index("page-boot.js"), "declared before anything runs")
        text = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('"use strict";', text)
        # Nothing of the dashboard's: the website serves the same file.
        for name in ("postJSON", "getJSON", "drawHTML", "tpForm", "state.", "notify(", "lib."):
            self.assertNotIn(name, text.split("// PB-TABLE-END", 1)[1], f"the builder reaches for the dashboard's {name}")


@unittest.skipUnless(NODE, "node is not on this machine")
class Core(unittest.TestCase):
    def test_the_cores_own_checks_pass(self):
        r = subprocess.run([NODE, str(CORE_TEST)], capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])
        self.assertNotIn("FAIL", r.stdout)

    def test_the_zip_is_one_zipfile_opens(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "pack.zip")
            subprocess.run([NODE, str(CORE_TEST), "--zip", out], check=True, timeout=120)
            with zipfile.ZipFile(out) as z:
                self.assertIsNone(z.testzip(), "every entry's CRC holds")
                self.assertEqual(z.namelist(), ["bbtool.json", "install.sh", "verbs/report.py"])
                self.assertTrue(all(i.compress_type == zipfile.ZIP_STORED for i in z.infolist()))
                m = json.loads(z.read("bbtool.json"))
                self.assertEqual((m["name"], m["install"]["verify"]), ("hexkit", ["{dir}/bin/hexkit", "--version"]))
                self.assertEqual(z.read("install.sh").decode("utf-8"), '#!/bin/sh\nset -eu\necho "café"\n')
                self.assertEqual(z.read("verbs/report.py"), b"")


GOOD = {
    "name": "hexkit", "label": "Hex kit", "about": "Looks inside binaries.",
    "platforms": ["linux/amd64", "linux/arm64"],
    "terms": [{"label": "MIT", "url": "https://opensource.org/license/mit"}],
    "install": {"steps": [["sh", "{dir}/install.sh"]], "verify": ["{dir}/bin/hexkit", "--version"]},
    "layout": {"bin": ["bin"], "tool": "bin/hexkit"},
    "verbs": {"dump": {"about": "A file's bytes as hex.", "usage": "FILE", "run": ["{dir}/bin/hexkit", "dump", "{args}"]}},
}
COMMIT = "0123456789abcdef0123456789abcdef01234567"
POINTER = {"aeriepack": 1, "repository": "https://github.com/you/hexkit-pack", "path": "packs/hexkit", "commit": COMMIT, "manifest": GOOD}


class Check(unittest.TestCase):
    """The form's check as it is typed: the validator's own errors, and what the catalog would still ask."""

    def test_a_good_manifest_and_what_the_catalog_still_asks(self):
        r = toolpacks.checked(json.dumps(GOOD))
        self.assertEqual((r["ok"], r["errors"]), (True, []))
        self.assertEqual(r["gaps"], packformat.submission_gaps(GOOD, "pack"))
        self.assertTrue(any(g.startswith("use is missing") for g in r["gaps"]))
        self.assertEqual(r["held"]["word"], packformat.held_of(toolpacks.validate(GOOD)[0])["word"])

    def test_the_errors_are_validates_own(self):
        bad = {**GOOD, "name": "Hex Kit", "platforms": [], "x-later": 1}
        r = toolpacks.checked(json.dumps(bad), shipped=("go",))
        self.assertFalse(r["ok"])
        self.assertEqual(r["errors"], toolpacks.validate(bad, ("go",))[1])
        self.assertEqual(toolpacks.checked(json.dumps({**GOOD, "name": "go"}), shipped=("go",))["errors"], toolpacks.validate({**GOOD, "name": "go"}, ("go",))[1])
        r = toolpacks.checked(json.dumps({**GOOD, "sparkle": "x"}))
        self.assertEqual((r["ok"], r["unread"]), (True, ["sparkle"]))

    def test_what_is_no_manifest(self):
        self.assertIn("not JSON", toolpacks.checked("{")["errors"][0])
        self.assertEqual(toolpacks.checked("[]")["errors"], ["bbtool.json is a JSON object"])
        self.assertIn("up to 64 KB", toolpacks.checked("x" * (toolpacks.MANIFEST_MAX + 1))["error"])
        self.assertIn("up to 64 KB", toolpacks.checked(None)["error"])

    def test_a_pack_for_another_release_line_is_said(self):
        was = toolpacks.running_version
        toolpacks.running_version = lambda: "0.9.0"
        self.addCleanup(setattr, toolpacks, "running_version", was)
        r = toolpacks.checked(json.dumps({**GOOD, "works_with": ["0.8"]}))
        self.assertFalse(r["ok"])
        self.assertIn("works with AerieOS 0.8", r["errors"][0])

    def test_a_docker_app(self):
        meta = {"name": "whoami", "label": "whoami", "about": "A tiny web server.", "maker": "Traefik Labs", "format": 5, "framework": "7.10",
                "license": {"label": "MIT", "url": "https://github.com/traefik/whoami/blob/master/LICENSE"}, "port": 8089,
                "check": {"how": "http", "port": 8089, "path": "/", "status": [200]}}
        compose = ("services:\n  whoami:\n    image: traefik/whoami:v1.10.4@sha256:" + "1" * 64 + "\n    ports:\n      - \"${PORT}:80\"\n")
        r = nasapps.checked(json.dumps(meta), compose)
        self.assertEqual((r["ok"], r["errors"], r["gaps"]), (True, [], []), r)
        self.assertEqual(r["held"]["word"], "pinned")
        r = nasapps.checked(json.dumps({k: v for k, v in meta.items() if k not in ("check", "license")}), compose)
        self.assertTrue(r["ok"])
        self.assertEqual(len(r["gaps"]), 2, "a check and a license are what the catalog still asks")
        loose = nasapps.checked(json.dumps(meta), compose.replace("@sha256:" + "1" * 64, ""))
        self.assertIn("names no digest", loose["errors"][0])
        self.assertEqual(loose["errors"], [nasapps.check_app(meta, compose.replace("@sha256:" + "1" * 64, ""))["error"]], "the sentence is check_app's own")
        said = " | ".join(nasapps.checked(json.dumps({**meta, "name": "Who Am I", "port": "x"}), compose)["errors"])
        self.assertIn("name is the app's id", said)
        self.assertIn("port is the port", said)
        self.assertIn("compose", " ".join(nasapps.checked(json.dumps(meta), "")["errors"]).lower() + "compose")
        self.assertFalse(nasapps.checked(json.dumps(meta), None)["ok"])
        self.assertIn("not JSON", nasapps.checked("{", compose)["errors"][0])
        self.assertIn("framework", nasapps.checked(json.dumps({**meta, "framework": "5.2"}), compose)["errors"][0])


class Pointer(unittest.TestCase):
    """A pointer file is data from anywhere: held to its shape, and nothing else is done with it."""

    def test_a_pointer_is_read(self):
        got = toolpacks.pointer_read(json.dumps(POINTER))
        self.assertEqual(got, {"repository": POINTER["repository"], "path": "packs/hexkit", "commit": COMMIT, "manifest": GOOD})
        said = toolpacks.pointer_said(json.dumps(POINTER))
        self.assertEqual(said, {"repository": POINTER["repository"], "path": "packs/hexkit", "commit": COMMIT, "copy": True})
        bare = {k: v for k, v in POINTER.items() if k not in ("path", "manifest")}
        self.assertEqual(toolpacks.pointer_said(json.dumps({**bare, "builder": {"kind": "pack"}, "anything": [1]})),
                         {"repository": POINTER["repository"], "path": "", "commit": COMMIT, "copy": False}, "any other key is passed over")
        self.assertEqual(toolpacks.pointer_read(json.dumps({**POINTER, "path": "/packs/hexkit/"}))["path"], "packs/hexkit")

    def test_what_is_refused_and_why(self):
        def why(doc):
            return toolpacks.pointer_read(doc if isinstance(doc, str) else json.dumps(doc)).get("error", "")
        self.assertIn("up to 256 KB", toolpacks.pointer_read(None)["error"])
        self.assertIn("up to 256 KB", why(json.dumps({**POINTER, "pad": "x" * toolpacks.POINTER_MAX})))
        self.assertIn("not JSON", why("{"))
        self.assertIn("not JSON", why('{"aeriepack": 1, "aeriepack": 1}'), "a key written twice")
        self.assertIn("not JSON", why('{"aeriepack": NaN}'))
        self.assertIn("not JSON", why("[" * 100000), "nested past reading")
        for doc in ([], "text", {**POINTER, "aeriepack": 2}, {**POINTER, "aeriepack": "1"}, {**POINTER, "aeriepack": True}, {**POINTER, "aeriepack": 1.0},
                    {k: v for k, v in POINTER.items() if k != "aeriepack"}):
            self.assertIn("not a pointer file", why(json.dumps(doc)), doc)
        # The repository passes the rule a typed address does, and no other.
        for repo in (None, 7, ["https://github.com/you/x"], "", "file:///etc", "ext::sh -c id", "-oProxyCommand=id", "https://github.com/you/x y",
                     " https://github.com/you/x", "https://github.com/you/x\n", "javascript:alert(1)"):
            self.assertIn("not an address a pack is fetched from", why({**POINTER, "repository": repo}), repo)
            if isinstance(repo, str) and repo == repo.strip():    # a typed address has the space around it taken off first
                self.assertIn("a pack is a git repository's address", toolpacks.fetch(repo)["error"], repo)
        for path in (3, ["a"]):
            self.assertIn("path is the folder", why({**POINTER, "path": path}))
        for path in ("../x", "a/../b", "a b", "-x", "a\nb"):
            self.assertIn("not a plain relative path", why({**POINTER, "path": path}), path)
        for commit in (None, 1, "abc", COMMIT.upper(), COMMIT + "0", "HEAD", "main", " " + COMMIT):
            self.assertIn("full 40-character", why({**POINTER, "commit": commit}), commit)
        for man in ("{}", [GOOD], 1, True):
            self.assertIn("manifest is the builder's copy", why({**POINTER, "manifest": man}))

    def test_the_route_has_room_for_a_whole_pointer(self):
        # The file's text is a string of the request's body, its quotes and
        # line ends written out: a route held to the usual 64 kB would
        # refuse a pointer inside its own limit.
        src = (HERE.parent / "server.py").read_text(encoding="utf-8")
        m = re.search(r'Route\("POST", "exact", "/api/toolpacks",[^\n]*\n[^\n]*max_body=([0-9* ]+)\)', src)
        self.assertTrue(m, "the toolpacks route names no max_body")
        self.assertGreaterEqual(eval(m.group(1), {"__builtins__": {}}), 2 * toolpacks.POINTER_MAX + 64 * 1024)  # noqa: S307

    def test_where_the_copy_differs(self):
        self.assertEqual(toolpacks.differs(GOOD, json.loads(json.dumps(GOOD))), [])
        self.assertEqual(toolpacks.differs(dict(reversed(list(GOOD.items()))), GOOD), [], "the order of the keys is nothing")
        theirs = {**GOOD, "about": "Another line.", "guidance": "GUIDE.md"}
        del theirs["terms"]
        self.assertEqual(toolpacks.differs(GOOD, theirs), ["about", "guidance", "terms"])
        self.assertEqual(toolpacks.differs({"a": 1}, {"a": True}), ["a"], "1 is not true")
        self.assertEqual(toolpacks.differs({"a": {"x": [1, 2]}}, {"a": {"x": [2, 1]}}), ["a"])
        # The copy's keys are whatever its file said: cut and made printable, and few.
        odd = toolpacks.differs({"k" * 200: 1, "a\x00b\n": 1, **{f"n{i:02d}": i for i in range(40)}}, {})
        self.assertEqual(len(odd), toolpacks.DIFFERS_MOST)
        self.assertTrue(all(len(k) <= 40 and k.isprintable() for k in odd), odd)
        self.assertEqual(toolpacks.differs(None, "x"), [])

    def test_the_copy_is_compared_only_at_the_address_it_names(self):
        text = json.dumps(POINTER)
        self.assertEqual(toolpacks.pointer_against(text, POINTER["repository"], COMMIT, "packs/hexkit"), GOOD)
        self.assertEqual(toolpacks.pointer_against(text, " " + POINTER["repository"] + " ", COMMIT, "/packs/hexkit/"), GOOD)
        for url, commit, path in ((POINTER["repository"] + "2", COMMIT, "packs/hexkit"), (POINTER["repository"], COMMIT[::-1], "packs/hexkit"),
                                  (POINTER["repository"], COMMIT, ""), (POINTER["repository"], "", "packs/hexkit")):
            self.assertIsNone(toolpacks.pointer_against(text, url, commit, path))
        for none in (None, "", 7, "{", json.dumps({k: v for k, v in POINTER.items() if k != "manifest"})):
            self.assertIsNone(toolpacks.pointer_against(none, POINTER["repository"], COMMIT, "packs/hexkit"))


def git(*a, cwd):
    return subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True,
                          env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
                                   GIT_COMMITTER_EMAIL="t@t")).stdout.strip()


class Repository(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = os.path.join(self.tmp.name, "pack")
        os.makedirs(self.repo)
        git("init", "-q", "-b", "main", cwd=self.repo)
        self.first = self.commit(GOOD)
        os.environ["AERIE_TOOLPACKS_FILE_URLS"] = "1"
        self.addCleanup(os.environ.pop, "AERIE_TOOLPACKS_FILE_URLS", None)
        toolpacks.configure(state=self.tmp.name, write_json=statefile.write_json)
        toolpacks._heads.clear()
        self.addCleanup(toolpacks._heads.clear)
        self.url = "file://" + self.repo

    def commit(self, manifest, name="bbtool.json", folder=""):
        d = os.path.join(self.repo, folder)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name), "w") as f:
            json.dump(manifest, f)
        git("add", "-A", cwd=self.repo)
        git("commit", "-q", "-m", "pack", cwd=self.repo)
        return git("rev-parse", "HEAD", cwd=self.repo)

    def pointer(self, **over):
        return json.dumps({"aeriepack": 1, "repository": self.url, "commit": self.first, "manifest": GOOD, **over})

    def test_a_look_through_a_pointer_says_where_its_copy_differs(self):
        text = self.pointer()
        same = toolpacks.fetch(self.url, self.first, against=toolpacks.pointer_against(text, self.url, self.first, ""))
        self.assertEqual((same.get("error"), same["differs"], same["commit"]), (None, [], self.first))
        stale = self.pointer(manifest={**GOOD, "about": "As typed, before the push.", "x-note": 1})
        seen = toolpacks.fetch(self.url, self.first, against=toolpacks.pointer_against(stale, self.url, self.first, ""))
        self.assertEqual(seen["differs"], ["about", "x-note"])
        self.assertEqual(seen["manifest"]["about"], GOOD["about"], "what is shown, and kept, is the repository's")
        # A look with no pointer, or one whose fields were typed over, compares nothing.
        self.assertNotIn("differs", toolpacks.fetch(self.url, self.first))
        self.assertNotIn("differs", toolpacks.fetch(self.url, self.first, against=toolpacks.pointer_against(text, self.url, "", "")))
        # Nothing of the copy is kept: Add fetches the repository again.
        r = toolpacks.add(self.url, self.first, "operator")
        self.assertTrue(r.get("ok"), r)
        self.assertEqual(toolpacks.packs()["hexkit"]["manifest"]["about"], GOOD["about"])
        self.assertNotIn("x-note", json.dumps(toolpacks.packs()["hexkit"]))

    def test_a_docker_apps_folder_is_said_to_be_one(self):
        app = os.path.join(self.tmp.name, "app")
        os.makedirs(app)
        git("init", "-q", "-b", "main", cwd=app)
        with open(os.path.join(app, "bbapp.json"), "w") as f:
            json.dump({"name": "whoami", "port": 80}, f)
        git("add", "-A", cwd=app)
        git("commit", "-q", "-m", "app", cwd=app)
        said = toolpacks.fetch("file://" + app)["error"]
        self.assertIn("has no bbtool.json at its root: what is there is a Docker app's bbapp.json", said)
        self.assertIn("has no bbtool.json at its packs", toolpacks.fetch(self.url, path="packs")["error"])

    def test_check_for_updates_reads_a_sideloaded_packs_repository_at_once(self):
        self.assertTrue(toolpacks.add(self.url, self.first, "operator").get("ok"))
        self.assertEqual(toolpacks.heads(), {"checked": 1, "newer": {}, "silent": []})
        self.assertEqual(toolpacks.newer_of("hexkit"), "")
        second = self.commit({**GOOD, "about": "A newer line."})
        self.assertEqual(toolpacks.newer_of("hexkit"), "", "nothing is known until it is asked")
        self.assertEqual(toolpacks.heads(), {"checked": 1, "newer": {"hexkit": second}, "silent": []})
        self.assertEqual(toolpacks.newer_of("hexkit"), second)
        # Offered, never taken: the pack is kept where it was until a person approves the commit.
        self.assertEqual(toolpacks.packs()["hexkit"]["commit"], self.first)
        self.assertTrue(toolpacks.add(self.url, second, "operator").get("ok"))
        self.assertEqual(toolpacks.newer_of("hexkit"), "", "kept at the newer commit, nothing is offered")
        self.assertEqual(toolpacks.heads()["newer"], {})
        # A repository that does not answer is said, and what was known stays.
        shutil.rmtree(self.repo)
        self.assertEqual(toolpacks.heads(), {"checked": 1, "newer": {}, "silent": ["hexkit"]})

    def test_only_a_sideloaded_pack_kept_by_address_is_asked(self):
        rec = {"url": self.url, "commit": self.first}
        self.assertTrue(toolpacks.by_address(rec))
        self.assertTrue(toolpacks.by_address({**rec, "tier": "url", "hosted": True, "path": "packs/x"}), "a folder of a repository")
        for other in ({**rec, "tier": "vetted"}, {**rec, "tier": "official"}, {**rec, "url": toolpacks.HERE + "hexkit"}, {**rec, "url": toolpacks.BUNDLED + "x"},
                      {**rec, "bundled": True}, {**rec, "removed": 1}, {**rec, "url": "ext::sh"}, {}, None):
            self.assertFalse(toolpacks.by_address(other), other)
        self.assertEqual(toolpacks.heads(), {"checked": 0, "newer": {}, "silent": []})
        self.assertEqual(toolpacks.head_of(self.url), git("rev-parse", "HEAD", cwd=self.repo))
        self.assertEqual(toolpacks.head_of("file://" + self.tmp.name + "/none"), "")

    def test_a_kept_packs_own_pointer(self):
        self.assertTrue(toolpacks.add(self.url, self.first, "operator").get("ok"))
        self.assertIn("not a pack kept from a public https repository", toolpacks.pointer_of("hexkit")["error"], "a repository on disk is no public one")
        self.assertIn("not a pack kept", toolpacks.pointer_of("none")["error"])
        # The same record at a public address.
        d = toolpacks._load()
        d["packs"]["hexkit"]["url"] = "https://github.com/you/hexkit-pack"
        statefile.write_json(toolpacks.FILE, d)
        self.assertEqual(toolpacks.pointer_of("hexkit"), {"pointer": {"aeriepack": 1, "repository": "https://github.com/you/hexkit-pack", "path": "", "commit": self.first}})
        self.assertEqual(toolpacks.pointer_said(json.dumps(toolpacks.pointer_of("hexkit")["pointer"]))["commit"], self.first, "its own pointer is one it reads")
        for private in ("https://user:token@github.com/you/x", "http://git.lan/you/x", "git@github.com:you/x", "ssh://git@host/you/x"):
            d["packs"]["hexkit"]["url"] = private
            statefile.write_json(toolpacks.FILE, d)
            self.assertIn("error", toolpacks.pointer_of("hexkit"), private)

    def test_a_pack_kept_as_a_folder_carries_its_manifest_in_its_pointer(self):
        commit = self.commit(GOOD, folder="packs/hexkit")
        r = toolpacks.add(self.url, commit, "operator", path="packs/hexkit")
        self.assertTrue(r.get("ok"), r)
        d = toolpacks._load()
        d["packs"]["hexkit"]["url"] = "https://codeberg.org/you/packs"
        statefile.write_json(toolpacks.FILE, d)
        got = toolpacks.pointer_of("hexkit")["pointer"]
        self.assertEqual(got, {"aeriepack": 1, "repository": "https://codeberg.org/you/packs", "path": "packs/hexkit", "commit": commit, "manifest": GOOD})


if __name__ == "__main__":
    unittest.main()
