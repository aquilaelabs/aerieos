"""tools/release-attach.sh: one release per tag, found among the drafts,
made once, every file uploaded to it by id (2 Nov: v0.9.0-dev.4797 got two
drafts, the apps on one and the OS image on the other)."""
import json
import os
import stat
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "..", "..", "..", "tools", "release-attach.sh")

# A gh that records its calls and answers the release list from a file the
# test writes: no release, then the one `release create` made.
FAKE_GH = r'''#!/usr/bin/env bash
echo "$*" >> "$GH_LOG"
# A call GitHub does not answer: one whose words match GH_FAIL, the first
# GH_FAIL_TIMES times it is made (every time, with none said).
if [ -n "${GH_FAIL:-}" ]; then
  # shellcheck disable=SC2254
  case "$*" in
    $GH_FAIL)
      n="$(cat "$GH_LOG.fails" 2>/dev/null || echo 0)"
      if [ "$n" -lt "${GH_FAIL_TIMES:-99}" ]; then
        echo $((n + 1)) > "$GH_LOG.fails"
        echo "gh: HTTP 502: Bad Gateway" >&2
        exit 1
      fi ;;
  esac
fi
case "$1 $2" in
  "api repos/*/releases?per_page=100"*|"api repos/"*"/releases?per_page=100")
    case "$*" in
      *startswith*)
        python3 -c '
import json,sys
rows=json.load(open(sys.argv[2])); tag=sys.argv[1]
for r in rows:
    if r.get("name")==tag and r["tag_name"].startswith("untagged-"): print(r["id"], r["tag_name"])' "$GH_TAG" "$GH_RELEASES" ;;
      *)
        python3 -c '
import json,sys
rows=json.load(open(sys.argv[2])); tag=sys.argv[1]
for r in rows:
    if r["tag_name"]==tag: print(r["id"])' "$GH_TAG" "$GH_RELEASES" ;;
    esac ;;
  "release create")
    python3 - "$GH_RELEASES" <<EOF
import json,sys
p=sys.argv[1]; rows=json.load(open(p)); rows.append({"id": 777, "tag_name": "$3", "draft": True}); json.dump(rows, open(p,"w"))
EOF
    ;;
  "api repos/"*"/assets?per_page=100")
    # Its files by name, where the test wrote some (--publish-when-whole asks).
    case "$*" in
      *".[].name"*) [ -f "$GH_ASSETS" ] && cat "$GH_ASSETS" ;;
      # Each file's id and name, where the test wrote them.
      *'(.id) \(.name)'*) [ -f "$GH_ASSETS.ids" ] && cat "$GH_ASSETS.ids" ;;
      # One file's id, size and the sha256 GitHub says of it, where the
      # test wrote rows of "NAME ID SIZE [DIGEST]".
      *".digest"*)
        name="$(printf '%s' "$*" | sed -n 's/.*select(.name == "\([^"]*\)").*/\1/p')"
        [ -f "$GH_ASSETS.rows" ] && grep "^$name " "$GH_ASSETS.rows" | cut -d' ' -f2- ;;
      *) echo "" ;;
    esac ;;
  "api -H")
    # A file's own bytes, by its id.
    cat "$GH_ASSETS.served/${4##*/}" ;;
  "api repos/"*"/releases/"[0-9]*)
    case "$*" in *".draft"*) cat "$GH_DRAFT" 2>/dev/null || echo true ;; esac ;;
  "api --method")
    ;;
esac
exit 0
'''


class ReleaseAttach(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.gh = os.path.join(self.d, "gh")
        with open(self.gh, "w", encoding="utf-8") as f:
            f.write(FAKE_GH)
        os.chmod(self.gh, os.stat(self.gh).st_mode | stat.S_IEXEC)
        self.releases = os.path.join(self.d, "releases.json")
        self.log = os.path.join(self.d, "gh.log")
        self.env = dict(os.environ, PATH=self.d + os.pathsep + os.environ["PATH"], GITHUB_REPOSITORY="x/y",
                        GH_TOKEN="t", GH_RELEASES=self.releases, GH_LOG=self.log, GH_TAG="v1.2.3-dev.9",
                        GH_ASSETS=os.path.join(self.d, "assets.txt"), GH_DRAFT=os.path.join(self.d, "draft.txt"),
                        RELEASE_WAIT_S="0", RELEASE_POLL_S="0", RELEASE_RETRY_S="0")
        self.list = os.path.join(self.d, ".release-files")
        with open(self.list, "w", encoding="utf-8") as f:
            f.write("# what every release carries\naerieos-controller-@VER@.tar.gz\naerieos-os-@VER@.iso\naerieos-app-@VER@.apk\n\n")
        self.f = os.path.join(self.d, "aerieos-os-1.2.3-dev.9.iso")
        with open(self.f, "wb") as f:
            f.write(b"iso")

    def run_tool(self, *a, tag="v1.2.3-dev.9", **env):
        return subprocess.run(["bash", TOOL, tag, *a], env=dict(self.env, GH_TAG=tag, **env), capture_output=True, text=True,
                              timeout=60, check=False)

    def test_a_list_github_did_not_answer_is_never_read_as_no_release(self):
        # An empty id from a call that failed made a second draft, which is
        # what this script is there to prevent.
        with open(self.releases, "w", encoding="utf-8") as f:
            json.dump([{"id": 777, "tag_name": "v1.2.3-dev.9", "draft": True}], f)
        r = self.run_tool(self.f, GH_FAIL="api repos/x/y/releases[?]per_page=100*")
        self.assertEqual(r.returncode, 5, r.stdout + r.stderr)
        self.assertIn("GitHub did not answer repos/x/y/releases?per_page=100, so nothing more is done for v1.2.3-dev.9", r.stderr)
        self.assertEqual(len([c for c in self.calls() if c.startswith("api repos/x/y/releases?per_page=100")]), 4, "asked four times")
        self.assertFalse([c for c in self.calls() if c.startswith("release create") or "uploads.github.com" in c])
        # One that answers at the third asking finds the draft, and none is made.
        os.unlink(self.log)
        os.unlink(self.log + ".fails")
        r = self.run_tool(self.f, GH_FAIL="api repos/x/y/releases[?]per_page=100*", GH_FAIL_TIMES="2")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("release 777 is v1.2.3-dev.9's", r.stdout)
        self.assertFalse([c for c in self.calls() if c.startswith("release create")], "one draft, never two")
        self.assertTrue([c for c in self.calls() if "/releases/777/assets?name=aerieos-os-1.2.3-dev.9.iso" in c])

    def test_whether_it_is_published_is_github_s_own_word_or_nothing_is_changed(self):
        # A read that failed skipped the published guard, and the files
        # people downloaded were replaced.
        with open(self.releases, "w", encoding="utf-8") as f:
            json.dump([{"id": 777, "tag_name": "v1.2.3-dev.9", "draft": False}], f)
        with open(self.env["GH_DRAFT"], "w", encoding="utf-8") as f:
            f.write("false\n")
        r = self.run_tool(self.f, GH_FAIL="api repos/x/y/releases/777 --jq .draft")
        self.assertEqual(r.returncode, 5, r.stdout + r.stderr)
        self.assertFalse([c for c in self.calls() if "uploads.github.com" in c or "--method" in c], "nothing replaced")
        # ...and neither is an answer that is no yes or no.
        os.unlink(self.log)
        with open(self.env["GH_DRAFT"], "w", encoding="utf-8") as f:
            f.write("null\n")
        r = self.run_tool(self.f)
        self.assertEqual(r.returncode, 5, r.stdout + r.stderr)
        self.assertIn("did not say whether release 777 is a draft", r.stderr)
        self.assertFalse([c for c in self.calls() if "uploads.github.com" in c or "--method" in c])

    def test_a_draft_github_did_not_answer_for_is_not_said_published_already(self):
        # A failed read printed "was published already" and passed: a green
        # seal, the release still a draft, and nothing started after it.
        with open(self.releases, "w", encoding="utf-8") as f:
            json.dump([{"id": 777, "tag_name": "v1.2.3-dev.9", "draft": True}], f)
        self.has("aerieos-controller-1.2.3-dev.9.tar.gz", "aerieos-os-1.2.3-dev.9.iso", "aerieos-app-1.2.3-dev.9.apk")
        r = self.run_tool("--publish-when-whole", self.list, GH_FAIL="api repos/x/y/releases/777 --jq .draft")
        self.assertEqual(r.returncode, 5, r.stdout + r.stderr)
        self.assertNotIn("published", r.stdout)
        self.assertFalse([c for c in self.calls() if "PATCH" in c])
        # The list of its files that did not come is not a release with none.
        os.unlink(self.log)
        os.unlink(self.log + ".fails")
        r = self.run_tool("--publish-when-whole", self.list, GH_FAIL="api repos/x/y/releases/777/assets*")
        self.assertEqual(r.returncode, 5, r.stdout + r.stderr)
        self.assertNotIn("still missing", r.stderr)

    def test_an_upload_that_failed_is_sent_again(self):
        with open(self.releases, "w", encoding="utf-8") as f:
            json.dump([{"id": 777, "tag_name": "v1.2.3-dev.9", "draft": True}], f)
        r = self.run_tool(self.f, GH_FAIL="*uploads.github.com*", GH_FAIL_TIMES="2")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("did not upload (try 2 of 4): sending it again", r.stderr)
        self.assertEqual(len([c for c in self.calls() if "uploads.github.com" in c]), 3)
        self.assertIn("  aerieos-os-1.2.3-dev.9.iso", r.stdout)
        # One that never goes up is a failure, and the file is not said to be on the release.
        os.unlink(self.log)
        os.unlink(self.log + ".fails")
        r = self.run_tool(self.f, GH_FAIL="*uploads.github.com*")
        self.assertEqual(r.returncode, 5, r.stdout + r.stderr)
        self.assertNotIn("  aerieos-os-1.2.3-dev.9.iso", r.stdout)

    def has(self, *names):
        with open(self.env["GH_ASSETS"], "w", encoding="utf-8") as f:
            f.write("".join(n + "\n" for n in names))

    def test_a_published_release_s_files_are_not_changed(self):
        # What people downloaded stays as it was; a re-run's files
        # go on a release cut again.
        with open(self.releases, "w", encoding="utf-8") as f:
            json.dump([{"id": 777, "tag_name": "v1.2.3-dev.9", "draft": False}], f)
        with open(self.env["GH_DRAFT"], "w", encoding="utf-8") as f:
            f.write("false\n")
        r = self.run_tool(self.f)
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertIn("is published, and a published release's files are not changed", r.stderr)
        with open(self.log, encoding="utf-8") as f:
            self.assertNotIn("uploads.github.com", f.read())

    def test_a_published_release_s_very_files_handed_over_again_are_left_and_the_job_goes_on(self):
        # The seal run again for a release that is out makes the same list
        # and the same signature: it failed at the attach every time, so it
        # never reached the step that moves the image tags.
        import hashlib
        with open(self.releases, "w", encoding="utf-8") as f:
            json.dump([{"id": 777, "tag_name": "v1.2.3-dev.9", "draft": False}], f)
        with open(self.env["GH_DRAFT"], "w", encoding="utf-8") as f:
            f.write("false\n")
        sums, sig = os.path.join(self.d, "SHA256SUMS"), os.path.join(self.d, "SHA256SUMS.sig")
        for path, body in ((sums, b"aa  one\n"), (sig, b"-----BEGIN SSH SIGNATURE-----\n")):
            with open(path, "wb") as f:
                f.write(body)
        served = self.env["GH_ASSETS"] + ".served"
        os.makedirs(served)
        with open(os.path.join(served, "42"), "wb") as f:
            f.write(b"-----BEGIN SSH SIGNATURE-----\n")

        def rows(*lines):
            with open(self.env["GH_ASSETS"] + ".rows", "w", encoding="utf-8") as f:
                f.write("".join(ln + "\n" for ln in lines))
        # The list by the sha256 GitHub says of it, the signature (GitHub
        # says none of it) by its own bytes fetched.
        rows(f"SHA256SUMS 41 8 sha256:{hashlib.sha256(b'aa  one' + bytes([10])).hexdigest()}", "SHA256SUMS.sig 42 30")
        self.has("aerieos-controller-1.2.3-dev.9.tar.gz", "aerieos-os-1.2.3-dev.9.iso", "aerieos-app-1.2.3-dev.9.apk")
        r = self.run_tool(sums, sig, "--publish-when-whole", self.list)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("release 777 is published and carries 2 of these very files already: nothing of it is changed", r.stdout)
        self.assertIn("was published already, whole now", r.stdout)
        self.assertFalse([c for c in self.calls() if "uploads.github.com" in c or "--method" in c], "nothing sent, nothing taken off")
        # Another list, the same size or not, is refused as any other file is, and so is a file it does not carry.
        for lines in ((f"SHA256SUMS 41 8 sha256:{'0' * 64}", "SHA256SUMS.sig 42 30"),
                      (f"SHA256SUMS 41 9 sha256:{hashlib.sha256(b'aa  one' + bytes([10])).hexdigest()}", "SHA256SUMS.sig 42 30"),
                      ("SHA256SUMS.sig 42 30",)):
            os.unlink(self.log)
            rows(*lines)
            r = self.run_tool(sums, sig)
            self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
            self.assertIn("a published release's files are not changed: cut another (SHA256SUMS is not on it as this job made it)", r.stderr)
            self.assertFalse([c for c in self.calls() if "uploads.github.com" in c or "--method" in c])
        # ...and a signature whose bytes differ.
        os.unlink(self.log)
        rows(f"SHA256SUMS 41 8 sha256:{hashlib.sha256(b'aa  one' + bytes([10])).hexdigest()}", "SHA256SUMS.sig 42 30")
        with open(os.path.join(served, "42"), "wb") as f:
            f.write(b"-----BEGIN SSH SIGNATURE+++++\n")
        r = self.run_tool(sums, sig)
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn("(SHA256SUMS.sig is not on it as this job made it)", r.stderr)

    def test_a_draft_whose_file_changed_while_its_list_was_signed_is_not_published(self):
        # The seal hashes the files over minutes; a job of the tag's build
        # run again meanwhile replaced one, and the release went out with
        # bytes the list just signed does not name.
        with open(self.releases, "w", encoding="utf-8") as f:
            json.dump([{"id": 777, "tag_name": "v1.2.3-dev.9", "draft": True}], f)
        whole = ("aerieos-controller-1.2.3-dev.9.tar.gz", "aerieos-os-1.2.3-dev.9.iso", "aerieos-app-1.2.3-dev.9.apk")
        self.has(*whole)
        sealed = os.path.join(self.d, "sealed-assets")
        with open(sealed, "w", encoding="utf-8") as f:
            f.write("".join(f"{11 + i} {n}\n" for i, n in enumerate(whole)))

        def carries(*rows):
            with open(self.env["GH_ASSETS"] + ".ids", "w", encoding="utf-8") as f:
                f.write("".join(r + "\n" for r in rows))
        beside = ["90 SHA256SUMS", "91 SHA256SUMS.sig", "92 aerieos-os-1.2.3-dev.9.iso.sha256", "93 aerieos-os-1.2.3-dev.9.attestation.jsonl"]
        # As it was read, with the list attached since and what vouches for the files beside them: it goes out.
        carries(*[f"{11 + i} {n}" for i, n in enumerate(whole)], *beside)
        r = self.run_tool("--publish-when-whole", self.list, "--as-sealed", sealed)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("release 777 published: whole (3 files)", r.stdout)
        # One file replaced (another id under its name), one gone, one added: a draft still, each named.
        for rows, word in (([f"11 {whole[0]}", f"40 {whole[1]}", f"13 {whole[2]}"], f"{whole[1]} (replaced or gone)"),
                           ([f"11 {whole[0]}", f"13 {whole[2]}"], f"{whole[1]} (replaced or gone)"),
                           ([f"{11 + i} {n}" for i, n in enumerate(whole)] + ["50 aerieos-extra.bin"], "aerieos-extra.bin (added)")):
            os.unlink(self.log)
            carries(*rows, *beside)
            r = self.run_tool("--publish-when-whole", self.list, "--as-sealed", sealed)
            self.assertEqual(r.returncode, 6, r.stdout + r.stderr)
            self.assertIn(f"release 777 changed while its list was signed: {word}.", r.stderr)
            self.assertIn("so it stays a draft: run the seal again", r.stderr)
            self.assertNotIn("published", r.stdout)
            self.assertFalse([c for c in self.calls() if "PATCH" in c])
        # What the seal left that names nothing is no leave to publish.
        open(sealed, "w").close()
        r = self.run_tool("--publish-when-whole", self.list, "--as-sealed", sealed)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_a_dev_build_s_release_is_published_once_every_file_is_on_it(self):
        # Two dev builds were published from the git
        # host's page minutes after their tags, and one never got its image.
        with open(self.releases, "w", encoding="utf-8") as f:
            json.dump([{"id": 777, "tag_name": "v1.2.3-dev.9", "draft": True}], f)
        whole = ("aerieos-controller-1.2.3-dev.9.tar.gz", "aerieos-os-1.2.3-dev.9.iso", "aerieos-app-1.2.3-dev.9.apk")
        # Short of the image: named, left a draft, and the job fails.
        self.has(whole[0], whole[2], "something-else.txt")
        r = self.run_tool("--publish-when-whole", self.list)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("not whole: aerieos-os-1.2.3-dev.9.iso still missing, so it stays a draft", r.stderr)
        self.assertFalse([c for c in self.calls() if "PATCH" in c], "nothing is published short of a file")
        # Whole: published, a pre-release and never the latest, its tag sent with it.
        os.unlink(self.log)
        self.has(*whole)
        r = self.run_tool("--publish-when-whole", self.list)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("release 777 published: whole (3 files)", r.stdout)
        patch = [c for c in self.calls() if "--method PATCH" in c]
        self.assertEqual(len(patch), 1)
        for word in ("releases/777", "draft=false", "prerelease=true", "make_latest=false", "tag_name=v1.2.3-dev.9"):
            self.assertIn(word, patch[0])
        # One a person published already is left as it is, and said so.
        os.unlink(self.log)
        with open(self.env["GH_DRAFT"], "w", encoding="utf-8") as f:
            f.write("false\n")
        r = self.run_tool("--publish-when-whole", self.list)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("was published already, whole now", r.stdout)
        self.assertFalse([c for c in self.calls() if "PATCH" in c])

    def test_a_release_that_is_not_a_dev_build_s_stays_a_draft(self):
        for tag in ("v1.2.3", "v1.2.3-rc.1"):
            with open(self.releases, "w", encoding="utf-8") as f:
                json.dump([{"id": 778, "tag_name": tag, "draft": True}], f)
            self.has("aerieos-controller-1.2.3.tar.gz", "aerieos-os-1.2.3.iso", "aerieos-app-1.2.3.apk")
            r = self.run_tool("--publish-when-whole", self.list, tag=tag)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("stays a draft for its owner to read and publish", r.stdout)
        self.assertFalse([c for c in self.calls() if "PATCH" in c], "a stable release and a candidate are a person's to publish")

    def calls(self):
        with open(self.log, encoding="utf-8") as f:
            return f.read().splitlines()

    def test_the_first_job_makes_the_draft_and_the_next_finds_it(self):
        with open(self.releases, "w", encoding="utf-8") as f:
            json.dump([{"id": 1, "tag_name": "v1.0.0", "draft": False}], f)
        r = self.run_tool(self.f)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("release 777 made for v1.2.3-dev.9 (a draft)", r.stdout)
        made = [c for c in self.calls() if c.startswith("release create")]
        self.assertEqual(len(made), 1)
        self.assertIn("--draft", made[0])
        self.assertIn("--prerelease", made[0], "a dev tag is a pre-release")
        self.assertIn("--latest=false", made[0])
        up = [c for c in self.calls() if "uploads.github.com" in c]
        self.assertEqual(len(up), 1)
        self.assertIn("/releases/777/assets?name=aerieos-os-1.2.3-dev.9.iso", up[0])
        # The next job, with its own file: the draft found, none made.
        os.unlink(self.log)
        g = os.path.join(self.d, "aerieos-app-1.2.3-dev.9.apk")
        with open(g, "wb") as f:
            f.write(b"apk")
        r = self.run_tool(g)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("release 777 is v1.2.3-dev.9's", r.stdout)
        self.assertFalse([c for c in self.calls() if c.startswith("release create")], "one draft, never two")
        self.assertTrue([c for c in self.calls() if "/releases/777/assets?name=aerieos-app" in c])

    def test_a_release_published_under_an_untagged_name_gets_its_tag_back(self):
        # 2 Nov: the 4818 draft was published from GitHub's form with its tag
        # field lost, so it went out as untagged-ID with a git tag of that
        # name; the OS job would have made a second release.
        with open(self.releases, "w", encoding="utf-8") as f:
            json.dump([{"id": 55, "tag_name": "untagged-2a746c4a", "name": "v1.2.3-dev.9", "draft": False}], f)
        r = self.run_tool(self.f)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("release 55 is v1.2.3-dev.9's", r.stdout)
        self.assertIn("was published as untagged-2a746c4a: its tag set back to v1.2.3-dev.9", r.stderr)
        calls = self.calls()
        self.assertFalse([c for c in calls if c.startswith("release create")], "mended, not made again")
        self.assertTrue([c for c in calls if "--method PATCH repos/x/y/releases/55" in c and "tag_name=v1.2.3-dev.9" in c], calls)
        self.assertTrue([c for c in calls if "--method DELETE repos/x/y/git/refs/tags/untagged-2a746c4a" in c], calls)
        self.assertTrue([c for c in calls if "/releases/55/assets?name=aerieos-os-1.2.3-dev.9.iso" in c])

    def test_a_stable_tag_is_a_draft_and_no_pre_release(self):
        with open(self.releases, "w", encoding="utf-8") as f:
            json.dump([], f)
        self.env["GH_TAG"] = "v1.2.3"
        r = subprocess.run(["bash", TOOL, "v1.2.3", self.f], env=self.env, capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        made = [c for c in self.calls() if c.startswith("release create")][0]
        self.assertIn("--draft", made)
        self.assertNotIn("--prerelease", made)


if __name__ == "__main__":
    unittest.main()
