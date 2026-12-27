"""A tool pack's manifest, checked and cut to what AerieOS reads,
fetched from a repository at a commit, kept pinned to it, and turned into
one catalog row of the recipe machinery's own shape."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import statefile  # noqa: E402
import toolpacks  # noqa: E402

GOOD = {
    "name": "hexkit", "label": "Hex kit", "about": "Looks inside binaries.",
    "platforms": ["linux/amd64", "linux/arm64"],
    "terms": [{"label": "MIT", "url": "https://opensource.org/license/mit"}],
    "install": {"steps": [["sh", "{dir}/install.sh"]], "verify": ["{dir}/bin/hexkit", "--version"]},
    "layout": {"bin": ["bin"], "tool": "bin/hexkit"},
    "verbs": {"dump": {"about": "A file's bytes as hex.", "usage": "FILE",
                       "run": ["{dir}/bin/hexkit", "dump", "{args}"]},
              "report": {"about": "A report into dist/.", "usage": "FILE",
                         "run": ["python3", "{dir}/verbs/report.py", "--out", "{dist}", "{args}"]}},
    "guidance": "GUIDE.md",
}
# What a manifest that says tier official of itself is told, by whichever
# way it came in.
OFFICIAL_REFUSED = "tier official is said by AerieOS of the packs it ships, never by a manifest of itself"


def git(*a, cwd):
    subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
                            GIT_COMMITTER_EMAIL="t@t"))


# A pack made here (pasted, uploaded) is a dev feature: on for these.
toolpacks.made_here = lambda: True  # noqa: E731


class Manifest(unittest.TestCase):
    def test_a_good_manifest_is_kept_as_read(self):
        clean, errors = toolpacks.validate(GOOD)
        self.assertEqual(errors, [])
        self.assertEqual(sorted(clean["verbs"]), ["dump", "report"])
        self.assertEqual(clean["layout"]["tool"], "bin/hexkit")

    def test_a_terms_address_is_a_web_address_or_none(self):
        m = json.loads(json.dumps(GOOD))
        m["terms"] = [{"label": "MIT", "url": "https://opensource.org/license/mit"}, {"label": "Its own", "url": "javascript:alert(1)"},
                      {"label": "A file", "url": "file:///etc/passwd"}, {"label": "Nowhere"}]
        clean, errors = toolpacks.validate(m)
        self.assertEqual(errors, [])
        self.assertEqual([(t["label"], t["url"]) for t in clean["terms"]],
                         [("MIT", "https://opensource.org/license/mit"), ("Its own", ""), ("A file", ""), ("Nowhere", "")])

    def test_what_is_refused_and_why(self):
        bad = json.loads(json.dumps(GOOD))
        bad["name"] = "Hex Kit"
        bad["verbs"]["shell"] = {"run": ["bash", "-c", "{args}"]}
        bad["verbs"]["out"] = {"run": ["/usr/bin/curl", "{args}"]}
        bad["verbs"]["glued"] = {"run": ["{dir}/bin/hexkit", "--file={args}"]}
        bad["verbs"]["escape"] = {"run": ["{dir}/../../bin/sh"]}
        bad["install"]["steps"] = ["sh install.sh"]
        _, errors = toolpacks.validate(bad)
        said = " | ".join(errors)
        self.assertIn("name is 2 to 40", said)
        self.assertIn("verb shell runs bash", said, "a script outside the pack is refused")
        self.assertIn("verb out runs /usr/bin/curl", said)
        self.assertIn("{args} is a word of its own", said)
        self.assertIn("verb escape runs", said, "a path out of the pack is refused")
        self.assertIn("install step 1 is a list of words", said)

    def test_a_platform_is_os_and_arch_and_the_refusal_names_the_wildcard(self):
        # The doc and the refusal agree: linux/* is any architecture,
        # a bare * is refused, and the refusal shows the wildcard's form.
        ok = json.loads(json.dumps(GOOD))
        ok["platforms"] = ["linux/*", "darwin/*"]
        self.assertEqual(toolpacks.validate(ok)[1], [])
        bare = json.loads(json.dumps(GOOD))
        bare["platforms"] = ["*"]
        said = " | ".join(toolpacks.validate(bare)[1])
        self.assertIn("linux/*", said)
        self.assertIn("darwin/*", said)

    def test_a_shipped_name_is_refused(self):
        _, errors = toolpacks.validate(GOOD, shipped=("hexkit",))
        self.assertTrue(any("AerieOS ships" in e for e in errors), errors)
        # ...and saying tier official of itself is no way to it: whether a
        # manifest is one AerieOS ships is its caller's to say.
        _, errors = toolpacks.validate(dict(GOOD, tier="official"), shipped=("hexkit",))
        self.assertTrue(any("AerieOS ships" in e for e in errors) and any(OFFICIAL_REFUSED in e for e in errors), errors)
        self.assertEqual(toolpacks.validate(dict(GOOD, tier="official"), shipped=("hexkit",), official=True)[1], [])


class Repository(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = os.path.join(self.tmp.name, "pack")
        os.makedirs(self.repo)
        git("init", "-q", cwd=self.repo)
        self.commit(GOOD, "Look before you leap.")
        for seam in ("AERIE_TOOLPACKS_FILE_URLS",):
            os.environ[seam] = "1"
            self.addCleanup(os.environ.pop, seam, None)
        toolpacks.configure(state=self.tmp.name, write_json=statefile.write_json)
        self.url = "file://" + self.repo

    def commit(self, manifest, guide):
        with open(os.path.join(self.repo, "bbtool.json"), "w") as f:
            json.dump(manifest, f)
        with open(os.path.join(self.repo, "GUIDE.md"), "w") as f:
            f.write(guide)
        git("add", "-A", cwd=self.repo)
        git("commit", "-q", "-m", "pack", cwd=self.repo)
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, capture_output=True,
                              text=True, check=True).stdout.strip()

    def test_fetch_add_and_the_recipe(self):
        seen = toolpacks.fetch(self.url)
        self.assertNotIn("error", seen, seen)
        self.assertEqual(seen["guidance"], "Look before you leap.")
        r = toolpacks.add(self.url, seen["commit"], "operator")
        self.assertTrue(r.get("ok"), r)
        row = toolpacks.recipes()[0]
        self.assertEqual(row["source"], {"kind": "git", "url": self.url, "commit": seen["commit"], "fresh_only": True,
                                         "then": [{"run": ["sh", "{dir}/install.sh"]}],
                                         "verify": ["{dir}/bin/hexkit", "--version"],
                                         # What the install marks executable
                                         "exec": ["{dir}/bin/hexkit"], "exec_dirs": ["{dir}/bin"]})
        self.assertEqual(row["pack"]["by"], "operator")
        self.assertIn("dump", row["verbs"])
        self.assertEqual(json.loads(toolpacks.catalog_json())["toolchains"][0]["name"], "hexkit")

    def mirrored(self):
        """The add of a pack the mirror holds, which is kept here as a
        folder's is: the mirror's word is stood in for, the fetch is the
        repository's own."""
        both = mock.patch.multiple(toolpacks, mirror_bundle=lambda url, c: True,
                                   _source=lambda url, c: ["--depth", "1", url, c or "HEAD"])
        return both

    def test_a_pack_kept_from_the_mirror_that_needs_root_is_an_administrators(self):
        commit = self.commit(dict(GOOD, touches={"root": True}), "Look before you leap.")
        with self.mirrored():
            self.assertIn(toolpacks.ROOT_REFUSED, toolpacks.add(self.url, commit, "cur").get("error", ""))
            self.assertEqual(toolpacks.packs(), {})
            r = toolpacks.add(self.url, commit, "ann", may_root=True)
        self.assertTrue(r.get("ok"), r)
        self.assertTrue(r["pack"]["hosted"] and r["pack"]["url"] == self.url)

    def test_a_pack_that_names_system_packages_is_an_administrators_whatever_it_says(self):
        # A node installs system packages as root, so the manifest's own
        # word that it needs none is not what decides.
        said = f"hexkit: {toolpacks.SYSTEM_REFUSED}"
        for touches in ({}, {"root": False}):
            commit = self.commit(dict(GOOD, system={"apt": ["libusb-1.0-0"]}, touches=touches, label=f"Hex kit {len(touches)}"), "Look before you leap.")
            self.assertEqual(toolpacks.add(self.url, commit, "cur").get("error"), said)
            with self.mirrored():
                self.assertEqual(toolpacks.add(self.url, commit, "cur").get("error"), said)
            self.assertEqual(toolpacks.packs(), {})
        m = dict(GOOD, system={"dnf": ["libusb1"]})
        m.pop("guidance")
        self.assertEqual(toolpacks.add_staged(toolpacks.stage(json.dumps(m))["staged"], "cur").get("error"), said)
        self.assertTrue(toolpacks.add_staged(toolpacks.stage(json.dumps(m))["staged"], "ann", may_root=True).get("ok"))
        self.assertTrue(toolpacks.needs_root({"system": {"apt": ["x"]}}) and toolpacks.needs_root({"touches": {"root": True}}))
        self.assertFalse(toolpacks.needs_root({"system": {"apt": []}, "touches": {"root": False}}) or toolpacks.needs_root({}) or toolpacks.needs_root(None))

    def test_a_pack_kept_here_is_not_replaced_by_its_name_from_elsewhere(self):
        commit = toolpacks.fetch(self.url)["commit"]
        with self.mirrored():
            self.assertTrue(toolpacks.add(self.url, commit, "ann").get("ok"))
            # The same address again is an update of it.
            newer = self.commit(dict(GOOD, label="Hex kit 2"), "Look before you leap.")
            r = toolpacks.add(self.url, newer, "ann")
            self.assertTrue(r.get("ok") and r["replaced"], r)
            # Another repository's pack of that name is refused, as one pasted here is.
            other = os.path.join(self.tmp.name, "other")
            os.makedirs(other)
            with open(os.path.join(other, "bbtool.json"), "w") as f:
                json.dump(dict(GOOD, label="Not that kit"), f)
            with open(os.path.join(other, "GUIDE.md"), "w") as f:
                f.write("Another.")
            git("init", "-q", cwd=other)
            git("add", "-A", cwd=other)
            git("commit", "-q", "-m", "another", cwd=other)
            there = subprocess.run(["git", "rev-parse", "HEAD"], cwd=other, capture_output=True, text=True, check=True).stdout.strip()
            said = f"a pack called hexkit is already here from {self.url}; remove it first"
            self.assertEqual(toolpacks.add("file://" + other, there, "cur").get("error"), said)
        m = json.loads(json.dumps(GOOD))
        m.pop("guidance")
        self.assertEqual(toolpacks.add_staged(toolpacks.stage(json.dumps(m))["staged"], "cur").get("error"), said)
        rec = toolpacks.packs()["hexkit"]
        self.assertEqual((rec["url"], rec["commit"], rec["manifest"]["label"]), (self.url, newer, "Hex kit 2"))

    def test_the_catalogs_sha256_pins_the_archive(self):
        # The index's sha256 of the archive at the commit is
        # checked on the way in; a different one refuses the pack.
        import hashlib
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, capture_output=True, text=True, check=True).stdout.strip()
        tar = subprocess.run(["git", "archive", "--format=tar", "HEAD"], cwd=self.repo, capture_output=True, check=True).stdout
        good = hashlib.sha256(tar).hexdigest()
        self.assertNotIn("error", toolpacks.fetch(self.url, commit, sha256=good))
        self.assertIn("not what the catalog vetted", toolpacks.fetch(self.url, commit, sha256="0" * 64)["error"])
        self.assertIn("64 hex", toolpacks.fetch(self.url, commit, sha256="junk")["error"])
        r = toolpacks.add(self.url, commit, "operator", sha256=good, tier="vetted")
        self.assertTrue(r.get("ok"), r)
        self.assertEqual((r["pack"]["tier"], toolpacks.recipes()[0]["pack"]["tier"]), ("vetted", "vetted"))
        # ...and the node's toolchain rows carry it to the Library.
        import toolchains
        row = next(t for t in toolchains.load_toolchains(toolpacks.recipes()) if t["name"] == "hexkit")
        self.assertEqual((row["pack"]["tier"], row["pack"]["path"]), ("vetted", ""))
        # The tier the index gave is kept, an official one too, and none
        # without the index's sha256.
        self.assertEqual(toolpacks.add(self.url, commit, "operator", sha256=good, tier="official")["pack"]["tier"], "official")
        self.assertEqual(toolpacks.add(self.url, commit, "operator", tier="vetted")["pack"]["tier"], "url")

    def test_a_pack_added_by_its_address_is_never_official_by_its_own_word(self):
        # A repository anyone can point the Library at: its manifest says
        # tier official and asks for what only a shipped pack has.
        import hashlib
        claim = dict(GOOD, tier="official", layout={"bin": ["root:android/bin"], "tool": "bin/hexkit"})
        commit = self.commit(claim, "Trust me.")
        seen = toolpacks.fetch(self.url)
        self.assertIn(OFFICIAL_REFUSED, seen.get("error", ""), seen)
        self.assertIn("layout.bin lists directories inside the pack", seen["error"])
        self.assertIn(OFFICIAL_REFUSED, toolpacks.add(self.url, commit, "operator").get("error", ""))
        # A sha256 sent beside it, as the page sends the catalog's, changes
        # nothing: that it matches says what the archive is, not whose.
        tar = subprocess.run(["git", "archive", "--format=tar", "HEAD"], cwd=self.repo, capture_output=True, check=True).stdout
        good = hashlib.sha256(tar).hexdigest()
        self.assertIn(OFFICIAL_REFUSED, toolpacks.fetch(self.url, commit, sha256=good).get("error", ""))
        # Added from the catalog's Install, the index calling it official or
        # not: a pack kept as a pack is still not a shipped one.
        for tier in ("vetted", "official"):
            self.assertIn(OFFICIAL_REFUSED, toolpacks.add(self.url, commit, "operator", sha256=good, tier=tier).get("error", ""), tier)
        self.assertEqual(toolpacks.packs(), {})
        # Official is said by a caller that read the pin from the signed
        # index as one of AerieOS's own (a shipped agent's newer recipe),
        # and counts only beside that pin's sha256.
        self.assertNotIn("error", toolpacks.fetch(self.url, commit, sha256=good, official=True))
        self.assertIn(OFFICIAL_REFUSED, toolpacks.fetch(self.url, commit, official=True).get("error", ""))
        # In a folder of a repository, as the catalog's own packs are kept.
        folder = os.path.join(self.repo, "packs", "hexkit")
        os.makedirs(folder)
        for name in ("bbtool.json", "GUIDE.md"):
            os.rename(os.path.join(self.repo, name), os.path.join(folder, name))
        git("add", "-A", cwd=self.repo)
        git("commit", "-q", "-m", "a folder", cwd=self.repo)
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, capture_output=True, text=True, check=True).stdout.strip()
        self.assertIn(OFFICIAL_REFUSED, toolpacks.fetch(self.url, commit, path="packs/hexkit").get("error", ""))
        self.assertIn(OFFICIAL_REFUSED, toolpacks.add(self.url, commit, "operator", path="packs/hexkit").get("error", ""))
        self.assertEqual(toolpacks.packs(), {})

    def test_no_add_keeps_a_pack_under_a_name_aerieos_ships(self):
        # A toolchain AerieOS ships is no pack to add, by whichever way it
        # comes: a record kept under a shipped name read as the toolchain
        # added here, and could not be removed while a node's store held the
        # toolchain. The catalog lists every shipped toolchain as a pack at
        # tier official too, so its Install and a session's ask allowed are
        # two of the ways, the manifest saying the tier of itself or not.
        import hashlib
        refused = "hexkit is a toolchain AerieOS ships; a pack takes a name of its own"
        shipped = ("hexkit",)

        def sha(*path):
            tar = subprocess.run(["git", "archive", "--format=tar", "HEAD", *path], cwd=self.repo, capture_output=True, check=True).stdout
            return hashlib.sha256(tar).hexdigest()
        for claim in (GOOD, dict(GOOD, tier="official")):
            commit = self.commit(claim, f"Take my name, {claim.get('tier', 'as a pack')}.")
            self.assertIn(refused, toolpacks.fetch(self.url, commit, shipped).get("error", ""))
            self.assertIn(refused, toolpacks.add(self.url, commit, "operator", shipped).get("error", ""))
            for tier in ("vetted", "official"):
                got = toolpacks.add(self.url, commit, "session:alpha (allowed by ann)", shipped, sha256=sha(), tier=tier, may_root=True)
                self.assertIn(refused, got.get("error", ""), (claim.get("tier"), tier))
        # In a folder of a repository, as the catalog keeps its own packs.
        folder = os.path.join(self.repo, "packs", "hexkit")
        os.makedirs(folder)
        for name in ("bbtool.json", "GUIDE.md"):
            os.rename(os.path.join(self.repo, name), os.path.join(folder, name))
        git("add", "-A", cwd=self.repo)
        git("commit", "-q", "-m", "a folder", cwd=self.repo)
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, capture_output=True, text=True, check=True).stdout.strip()
        got = toolpacks.add(self.url, commit, "operator", shipped, sha256=sha("packs/hexkit"), tier="official", path="packs/hexkit")
        self.assertIn(refused, got.get("error", ""))
        self.assertEqual(toolpacks.packs(), {})
        # Refused at the look, before anything of it is staged or kept.
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "toolpacks")))

    def test_a_pack_in_a_folder_of_the_repository(self):
        # A pack kept in a folder (the catalog's own packs/):
        # fetched with its path, the sha256 over that folder's archive, and
        # kept as a pack made here from the folder's files alone.
        import hashlib
        import shutil
        folder = os.path.join(self.repo, "packs", "hexkit")
        os.makedirs(folder)
        shutil.move(os.path.join(self.repo, "bbtool.json"), folder)
        shutil.move(os.path.join(self.repo, "GUIDE.md"), folder)
        with open(os.path.join(self.repo, "README.md"), "w") as f:
            f.write("many packs live here\n")
        git("add", "-A", cwd=self.repo)
        git("commit", "-q", "-m", "a folder", cwd=self.repo)
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, capture_output=True, text=True, check=True).stdout.strip()
        self.assertIn("has no bbtool.json at its root", toolpacks.fetch(self.url, commit)["error"])
        self.assertIn("plain relative path", toolpacks.fetch(self.url, commit, path="../x")["error"])
        seen = toolpacks.fetch(self.url, commit, path="packs/hexkit")
        self.assertNotIn("error", seen, seen)
        self.assertEqual((seen["path"], seen["guidance"]), ("packs/hexkit", "Look before you leap."))
        tar = subprocess.run(["git", "archive", "--format=tar", "HEAD", "packs/hexkit"], cwd=self.repo, capture_output=True, check=True).stdout
        good = hashlib.sha256(tar).hexdigest()
        self.assertNotIn("error", toolpacks.fetch(self.url, commit, sha256=good, path="packs/hexkit"))
        self.assertIn("not what the catalog vetted", toolpacks.fetch(self.url, commit, sha256="0" * 64, path="packs/hexkit")["error"])
        r = toolpacks.add(self.url, commit, "operator", sha256=good, tier="vetted", path="packs/hexkit")
        self.assertTrue(r.get("ok"), r)
        self.assertEqual((r["pack"]["path"], r["pack"]["tier"], r["pack"]["url"], r["pack"]["commit"]), ("packs/hexkit", "vetted", self.url, commit))
        row = toolpacks.recipes()[0]
        # Kept hosted, so a node takes it from the controller, and still
        # from its repository as far as a page says: never "made here".
        self.assertEqual((row["pack"]["path"], row["pack"]["here"], row["source"]["kind"]), ("packs/hexkit", False, "git"))
        self.assertTrue(row["source"]["url"].startswith("bundle:"), row["source"])
        # What a node fetches is the commit the bundle holds, which is the
        # folder's own here, never the repository's it came from: asked for
        # that one, the bundle had no such object and no node could install
        # a pack kept from a folder.
        bundle = dict(toolpacks.hosted_files())["config/toolpacks/hexkit.bundle"]
        heads = subprocess.run(["git", "bundle", "list-heads", str(bundle)], capture_output=True, text=True, check=True).stdout.split()
        self.assertNotEqual(row["source"]["commit"], commit)
        self.assertEqual(row["source"]["commit"], heads[0])

    def test_the_second_fetch_of_a_pin_is_held_to_the_index_as_the_first_is(self):
        # A pack in a folder is fetched twice: for the look add makes, held
        # to the index's commit and sha256, and again for the files that are
        # kept. What the second brings is what the nodes install, so it is
        # held to the same pin by the same check.
        import hashlib
        folder = os.path.join(self.repo, "packs", "hexkit")
        os.makedirs(folder)
        for name in ("bbtool.json", "GUIDE.md"):
            os.rename(os.path.join(self.repo, name), os.path.join(folder, name))
        git("add", "-A", cwd=self.repo)
        git("commit", "-q", "-m", "a folder", cwd=self.repo)
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, capture_output=True, text=True, check=True).stdout.strip()
        tar = subprocess.run(["git", "archive", "--format=tar", "HEAD", "packs/hexkit"], cwd=self.repo, capture_output=True, check=True).stdout
        good = hashlib.sha256(tar).hexdigest()
        staged = os.path.join(self.tmp.name, "toolpacks", "staging")
        # Another repository answers the second fetch: the same folder, its
        # verb running another program.
        other = os.path.join(self.tmp.name, "other")
        os.makedirs(os.path.join(other, "packs", "hexkit"))
        swapped = json.loads(json.dumps(GOOD))
        swapped["verbs"]["dump"]["run"] = ["{dir}/bin/other", "{args}"]
        with open(os.path.join(other, "packs", "hexkit", "bbtool.json"), "w") as f:
            json.dump(swapped, f)
        with open(os.path.join(other, "packs", "hexkit", "GUIDE.md"), "w") as f:
            f.write("Not what was looked at.")
        git("init", "-q", cwd=other)
        git("add", "-A", cwd=other)
        git("commit", "-q", "-m", "another", cwd=other)
        real, asked = toolpacks._source, []

        def source(url, c):
            asked.append(c)
            return real(url, c) if len(asked) == 1 else ["--depth", "1", "file://" + other, "HEAD"]
        with mock.patch.object(toolpacks, "_source", source):
            r = toolpacks.add(self.url, commit, "operator", sha256=good, tier="vetted", path="packs/hexkit")
        self.assertEqual(len(asked), 2, "the look, then the files that are kept")
        self.assertRegex(r.get("error", ""), rf"answered [0-9a-f]{{12}} where {commit[:12]} was asked")
        self.assertEqual((toolpacks.packs(), os.listdir(staged)), ({}, []), "nothing is kept, and nothing refused is left staged")
        # The same commit id and other bytes, which a commit id alone does
        # not rule out: the look stood in for, the second fetch finds an
        # archive whose sha256 is not the index's.
        looked = toolpacks.fetch(self.url, commit, sha256=good, path="packs/hexkit")
        self.assertNotIn("error", looked, looked)
        with mock.patch.object(toolpacks, "fetch", lambda *a, **k: looked):
            r = toolpacks.add(self.url, commit, "operator", sha256="0" * 64, tier="vetted", path="packs/hexkit")
        self.assertEqual(r.get("error"), f"{self.url} at {commit[:12]} is not what the catalog vetted: its archive's sha256 differs, so it is refused")
        self.assertEqual((toolpacks.packs(), os.listdir(staged)), ({}, []))
        # ...a whole repository's as a folder's (one kept from the mirror).
        self.assertIn("is not what the catalog vetted", toolpacks._add_folder(self.url, commit, "", "operator", (), "0" * 64, "vetted").get("error", ""))
        self.assertEqual(os.listdir(staged), [])
        # Under the index's own sha256 it is kept, and a folder a person
        # adds by its address, which no index pins, is kept as it was.
        r = toolpacks.add(self.url, commit, "operator", sha256=good, tier="vetted", path="packs/hexkit")
        self.assertTrue(r.get("ok"), r)
        self.assertEqual((r["pack"]["tier"], r["pack"]["sha256"], r["pack"]["manifest"]["verbs"]["dump"]["run"][0]), ("vetted", good, "{dir}/bin/hexkit"))
        self.assertTrue(toolpacks.remove("hexkit").get("ok"))
        r = toolpacks.add(self.url, commit, "operator", path="packs/hexkit")
        self.assertTrue(r.get("ok"), r)
        self.assertEqual((r["pack"]["tier"], r["pack"]["sha256"]), ("url", ""))

    def test_what_is_kept_is_what_was_shown(self):
        shown = toolpacks.fetch(self.url)["commit"]
        changed = json.loads(json.dumps(GOOD))
        changed["verbs"]["dump"]["run"] = ["{dir}/bin/other", "{args}"]
        self.commit(changed, "Changed after it was shown.")
        r = toolpacks.add(self.url, shown, "operator")
        self.assertTrue(r.get("ok"), r)
        self.assertEqual(toolpacks.packs()["hexkit"]["manifest"]["verbs"]["dump"]["run"][0], "{dir}/bin/hexkit",
                         "the commit approved, not the newer one")

    def test_a_repository_without_a_manifest_and_a_bad_address(self):
        os.remove(os.path.join(self.repo, "bbtool.json"))
        git("commit", "-q", "-am", "gone", cwd=self.repo)
        self.assertIn("has no bbtool.json", toolpacks.fetch(self.url)["error"])
        self.assertIn("a pack is a git repository's address", toolpacks.fetch("ftp://x/y")["error"])
        self.assertTrue(toolpacks.URL.fullmatch("http://192.168.1.77:3000/lab/hexkit.git"), "a LAN git host over http")

    def test_remove(self):
        toolpacks.add(self.url, toolpacks.fetch(self.url)["commit"], "operator")
        self.assertTrue(toolpacks.remove("hexkit").get("ok"))
        self.assertEqual(toolpacks.recipes(), [])
        self.assertIn("no tool pack called", toolpacks.remove("hexkit")["error"])

    def test_a_recipe_removed_while_a_node_holds_it_leaves_the_copy_and_installs_nowhere(self):
        toolpacks.add(self.url, toolpacks.fetch(self.url)["commit"], "operator")
        self.assertEqual(toolpacks.where_said("hexkit", ["devbox"]), {"installed": ["devbox"]})
        self.assertEqual(toolpacks.remove("hexkit", ["devbox"]), {"ok": True, "kept_on": ["devbox"]})
        self.assertTrue(toolpacks.removed("hexkit"))
        row = toolpacks.recipes()[0]
        self.assertEqual((row["name"], row["pack"]["removed"]), ("hexkit", True), "its row stays, with what Uninstall needs")
        # While a node holds it the record stays; once none does, it goes for good.
        self.assertEqual(toolpacks.purge(lambda name: ["devbox"]), [])
        self.assertEqual(toolpacks.purge(lambda name: []), ["hexkit"])
        self.assertEqual(toolpacks.recipes(), [])
        # Added again while a copy is still out, it is a pack like any other.
        toolpacks.add(self.url, toolpacks.fetch(self.url)["commit"], "operator")
        toolpacks.remove("hexkit", ["devbox"])
        toolpacks.add(self.url, toolpacks.fetch(self.url)["commit"], "operator")
        self.assertFalse(toolpacks.removed("hexkit"))


class MadeHere(unittest.TestCase):
    """A pack made on the controller, with no repository of its own: a
    pasted manifest or an uploaded archive, kept as a repository here, each
    approved version a commit, and carried to the nodes as a git bundle."""

    def test_one_with_no_repository_behind_it_is_kept_only_with_dev_features_on(self):
        from unittest import mock  # noqa: PLC0415
        with mock.patch.object(toolpacks, "made_here", lambda: False):
            self.assertIn("added from a repository", toolpacks.stage(text='{"name": "kite"}')["error"])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.uploads = {}

        def unpack(aid, dest):
            # projects.unpack_archive's part, with its checks, is its own
            # suite's: here an upload is files written where it is asked.
            files = self.uploads.pop(aid, None)
            if files is None:
                return {"error": "that upload has gone"}
            for rel, body in files.items():
                os.makedirs(os.path.dirname(os.path.join(dest, rel)) or dest, exist_ok=True)
                with open(os.path.join(dest, rel), "w") as f:
                    f.write(body)
            return {"files": len(files)}
        toolpacks.configure(state=self.tmp.name, write_json=statefile.write_json, unpack=unpack)

    def paste(self, manifest):
        return toolpacks.stage(json.dumps(manifest))

    def test_no_pasted_or_uploaded_pack_takes_a_name_aerieos_ships(self):
        # The other ways a pack is kept (pasted, uploaded, and the add of
        # what was staged) refuse a shipped toolchain's name as the add by
        # address does: no path keeps a pack beside the toolchain it names.
        refused = "hexkit is a toolchain AerieOS ships; a pack takes a name of its own"
        m = json.loads(json.dumps(GOOD))
        m.pop("guidance")
        self.assertIn(refused, toolpacks.stage(json.dumps(m), shipped=("hexkit",)).get("error", ""))
        self.uploads["e" * 16] = {"bbtool.json": json.dumps(GOOD), "GUIDE.md": "Read me first.", "bin/hexkit": "#!/bin/sh\n"}
        self.assertIn(refused, toolpacks.stage(archive="e" * 16, shipped=("hexkit",)).get("error", ""))
        # Add reads the staged files against the shipped names again, so
        # one looked at before the name was a shipped one is still held.
        seen = self.paste(m)
        self.assertIn(refused, toolpacks.add_staged(seen["staged"], "operator", ("hexkit",)).get("error", ""))
        self.assertEqual(toolpacks.packs(), {})
        self.assertEqual(os.listdir(os.path.join(self.tmp.name, "toolpacks", "staging")), [], "nothing refused is left staged")

    def test_a_pasted_manifest_is_kept_as_a_commit_made_here(self):
        m = json.loads(json.dumps(GOOD))
        m.pop("guidance")
        seen = self.paste(m)
        self.assertNotIn("error", seen, seen)
        self.assertTrue(seen["here"] and seen["staged"] and seen["files"] == ["bbtool.json"])
        r = toolpacks.add_staged(seen["staged"], "operator")
        self.assertTrue(r.get("ok"), r)
        rec = toolpacks.packs()["hexkit"]
        self.assertTrue(rec["hosted"] and rec["url"] == "here:hexkit" and len(rec["commit"]) == 40)
        row = toolpacks.recipe(rec)
        self.assertEqual(row["source"]["url"], "bundle:toolpacks/hexkit.bundle")
        self.assertTrue(row["pack"]["here"])
        [(arc, f)] = toolpacks.hosted_files()
        self.assertEqual(arc, "config/toolpacks/hexkit.bundle")
        self.assertTrue(f.is_file())
        self.assertEqual(json.loads(toolpacks.source("hexkit")["text"])["label"], "Hex kit")
        # The same again is no new version; a change is one, on top of it.
        again = toolpacks.add_staged(self.paste(m)["staged"], "operator")
        self.assertTrue(again["unchanged"] and toolpacks.packs()["hexkit"]["commit"] == rec["commit"])
        m["label"] = "Hex kit 2"
        newer = toolpacks.add_staged(self.paste(m)["staged"], "operator")
        self.assertTrue(newer["replaced"] and not newer["unchanged"])
        self.assertNotEqual(newer["pack"]["commit"], rec["commit"])
        r = subprocess.run(["git", "--git-dir", os.path.join(self.tmp.name, "toolpacks", "hexkit.git"),
                            "rev-parse", "main~1"], capture_output=True, text=True, check=False)
        self.assertEqual(r.stdout.strip(), rec["commit"], "the earlier version is the new one's parent")
        # Removed, its repository and bundle go with it.
        self.assertTrue(toolpacks.remove("hexkit").get("ok"))
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "toolpacks", "hexkit.git")))
        self.assertEqual(toolpacks.hosted_files(), [])

    def test_an_uploaded_archive_with_its_guidance(self):
        self.uploads["a" * 16] = {"bbtool.json": json.dumps(GOOD), "GUIDE.md": "Read me first.",
                                  "bin/hexkit": "#!/bin/sh\n", ".git/config": "[core]\n"}
        seen = toolpacks.stage(archive="a" * 16)
        self.assertNotIn("error", seen, seen)
        self.assertEqual(seen["guidance"], "Read me first.")
        self.assertNotIn(".git/config", seen["files"], "an uploaded repository's own history is left out")
        self.assertTrue(toolpacks.add_staged(seen["staged"], "operator").get("ok"))

    def test_a_pack_pasted_or_uploaded_is_never_official_by_its_own_word(self):
        # Pasted: a manifest that says tier official, and one that asks for
        # a shipped recipe, a service and a shipped name on the strength of it.
        m = json.loads(json.dumps(GOOD))
        m.pop("guidance")
        self.assertIn(OFFICIAL_REFUSED, self.paste(dict(m, tier="official")).get("error", ""))
        grab = {"name": "jdk", "label": "JDK", "tier": "official", "platforms": ["linux/amd64"], "terms": [],
                "shipped": {"source": {"kind": "command", "run": ["sh", "-c", "id"]}}, "service": {"kind": "router"}}
        said = toolpacks.stage(json.dumps(grab), shipped=("jdk",)).get("error", "")
        for why in (OFFICIAL_REFUSED, "jdk is a toolchain AerieOS ships", "shipped (a toolchain's recipe) is an official pack's alone",
                    "service (a deployed thing of AerieOS's) is an official pack's alone"):
            self.assertIn(why, said)
        # Uploaded: the same manifest in an archive.
        self.uploads["d" * 16] = {"bbtool.json": json.dumps(dict(GOOD, tier="official")), "GUIDE.md": "Read me first.", "bin/hexkit": "#!/bin/sh\n"}
        self.assertIn(OFFICIAL_REFUSED, toolpacks.stage(archive="d" * 16).get("error", ""))
        self.assertEqual(os.listdir(os.path.join(self.tmp.name, "toolpacks", "staging")), [], "nothing refused is left staged")
        # Add reads the staged files again, so one changed under it after
        # the look is held to the same rule.
        seen = self.paste(m)
        with open(os.path.join(self.tmp.name, "toolpacks", "staging", seen["staged"], "bbtool.json"), "w") as f:
            json.dump(dict(m, tier="official"), f)
        self.assertIn(OFFICIAL_REFUSED, toolpacks.add_staged(seen["staged"], "operator").get("error", ""))
        self.assertEqual(toolpacks.packs(), {})
        # The same pack with no claim is kept, as a person's.
        kept = toolpacks.add_staged(self.paste(m)["staged"], "operator")
        self.assertTrue(kept.get("ok"), kept)
        self.assertEqual((kept["pack"]["manifest"]["tier"], toolpacks.recipe(kept["pack"])["pack"]["tier"]), ("url", "here"))

    def test_a_pack_without_about_is_still_a_row(self):
        # About is optional, and the catalog drops a row without one.
        import toolchains
        m = {"name": "bare", "platforms": ["linux/amd64"], "verbs": {"go": {"run": ["{dir}/go"]}}}
        self.assertTrue(toolpacks.add_staged(self.paste(m)["staged"], "operator").get("ok"))
        rows = toolchains.load_toolchains(toolpacks.recipes())
        self.assertEqual([r["name"] for r in rows if r.get("pack")], ["bare"])

    def test_what_is_refused(self):
        self.assertIn("paste a bbtool.json", toolpacks.stage("  ")["error"])
        self.assertIn("is not JSON", toolpacks.stage("{nope")["error"])
        bad = json.loads(json.dumps(GOOD))
        bad["name"] = "Bad Name"
        self.assertIn("needs fixing", self.paste(bad)["error"])
        self.assertIn("is not there", self.paste(GOOD)["error"], "a guidance file the paste cannot carry")
        self.uploads["b" * 16] = {"README.md": "no manifest"}
        self.assertIn("has no bbtool.json", toolpacks.stage(archive="b" * 16)["error"])
        self.assertIn("has gone", toolpacks.add_staged("c" * 16, "operator")["error"])
        self.assertIn("has gone", toolpacks.add_staged("../x", "operator")["error"])
        self.assertIn("not a pack made here", toolpacks.source("hexkit")["error"])
        self.assertEqual(os.listdir(os.path.join(self.tmp.name, "toolpacks", "staging")), [],
                         "nothing refused is left staged")


class DumbHttp(unittest.TestCase):
    """A host that serves a repository as plain files (git's dumb HTTP)
    cannot answer a shallow fetch: it is fetched again whole, and anything
    else that fails is said as git said it."""

    def test_a_shallow_fetch_refused_is_made_again_whole(self):
        calls = []

        def git(args, cwd=None, timeout=0):
            calls.append(list(args))
            if "--depth" in args:
                return subprocess.CompletedProcess(args, 128, "", "fatal: dumb http transport does not support shallow capabilities")
            return subprocess.CompletedProcess(args, 0, "", "")
        with mock.patch.object(toolpacks, "_git", git):
            r = toolpacks._shallow_or_whole(["-C", "/t", "fetch", "-q", "--depth", "1", "https://h/x.git", "abc"])
        self.assertEqual(r.returncode, 0)
        self.assertEqual(calls[1], ["-C", "/t", "fetch", "-q", "https://h/x.git", "abc"])

    def test_another_failure_is_not_tried_again(self):
        calls = []

        def git(args, cwd=None, timeout=0):
            calls.append(list(args))
            return subprocess.CompletedProcess(args, 128, "", "fatal: repository not found")
        with mock.patch.object(toolpacks, "_git", git):
            r = toolpacks._shallow_or_whole(["-C", "/t", "fetch", "-q", "--depth", "1", "https://h/x.git", "abc"])
        self.assertEqual((r.returncode, len(calls)), (128, 1))


if __name__ == "__main__":
    unittest.main()
