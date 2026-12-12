"""Where an install asks the project for its releases and the catalog: the
project's own site first, and where each is kept by its own name behind it
(scripts/lib/addresses.py). The site's addresses are in every install for
good, so every copy of them is held to the one list here: the node agent's,
the stick maker's and the installer's, which cannot import it. And the
asking itself: the first address that answers is the answer, the second is
asked when the first does not, an ask that carries a token goes to the far
end alone, and a kept catalog index from the far address is still the
default's."""
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib"))
sys.path.insert(0, os.path.join(ROOT, "scripts", "agent"))
import addresses  # noqa: E402
import catalogindex  # noqa: E402
import releasecheck  # noqa: E402
from aerieos_agent import osimage  # noqa: E402

TAG, FILE, HEX = "v1.2.3", "aerieos-controller-1.2.3.tar.gz", "ab" * 32


def stick():
    spec = importlib.util.spec_from_file_location("aerieos_stick_addresses", os.path.join(ROOT, "tools", "aerieos-stick.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class TheList(unittest.TestCase):
    def test_the_sites_addresses_are_these_for_good(self):
        # In every released install: a change here cuts those installs off from the site.
        self.assertEqual(addresses.SITE, "https://aerieos.org/cgi-bin/at")
        self.assertEqual(addresses.RELEASES[0], "https://aerieos.org/cgi-bin/at/releases")
        self.assertEqual(addresses.RELEASE_LATEST[0], "https://aerieos.org/cgi-bin/at/releases/latest")
        self.assertEqual(addresses.release_file(TAG, FILE)[0], f"https://aerieos.org/cgi-bin/at/release/{TAG}/{FILE}")
        self.assertEqual(addresses.attestation(HEX)[0], f"https://aerieos.org/cgi-bin/at/attestation/sha256:{HEX}")
        self.assertEqual((addresses.CATALOG[0], addresses.CATALOG_FRESH[0]),
                         ("https://aerieos.org/cgi-bin/at/catalog/", "https://aerieos.org/cgi-bin/at/catalog-fresh/"))

    def test_the_node_agent_carries_the_same_words(self):
        self.assertEqual((osimage.RELEASE_SITE, osimage.RELEASE_URL), addresses.RELEASE_FILES)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AERIE_OS_RELEASE_URL", None)
            os.environ.pop("AERIE_OS_ATTEST_URL", None)
            self.assertEqual(osimage.release_bases(), addresses.RELEASE_FILES)
            self.assertEqual(osimage.attest_urls(osimage.REPO, HEX), addresses.attestation(HEX))
            self.assertEqual(osimage.attest_urls("somebody/fork", HEX), (f"https://api.github.com/repos/somebody/fork/attestations/sha256:{HEX}",),
                             "the site answers for the project's own repository alone")
        with mock.patch.dict(os.environ, {"AERIE_OS_RELEASE_URL": "file:///rel", "AERIE_OS_ATTEST_URL": "file:///att.json"}):
            self.assertEqual((osimage.release_bases(), osimage.attest_urls(osimage.REPO, HEX)), (("file:///rel",), ("file:///att.json",)), "a stand-in is asked alone")

    def test_the_stick_maker_carries_the_same_words(self):
        m = stick()
        self.assertEqual(m.SITE, addresses.SITE)
        self.assertEqual(tuple(m.asked(m.API + "?per_page=100")), addresses.RELEASES)
        self.assertEqual(tuple(m.asked(m.API + "/latest")), addresses.RELEASE_LATEST)
        self.assertEqual(tuple(m.asked(f"{m.RELEASES}/download/{TAG}/{FILE}")), addresses.release_file(TAG, FILE))
        self.assertEqual(tuple(m.asked(m.ATTEST.format(digest=HEX))), addresses.attestation(HEX))
        self.assertEqual(m.asked("https://example.org/x"), ["https://example.org/x"], "the site answers for nothing else")

    def test_the_installer_carries_the_same_words(self):
        with open(os.path.join(ROOT, "nodes", "install-controller.sh"), encoding="utf-8") as f:
            sh = f.read()
        repo = re.search(r"(?m)^REPO=(\S+)$", sh).group(1)
        self.assertIn(f"\nSITE={addresses.SITE}\n", sh)

        def said(text):
            return text.replace("${SITE}", addresses.SITE).replace("${REPO}", repo)
        self.assertIn(said('"${SITE}/releases"'), said(sh))
        self.assertIn(said('"${SITE}/releases/latest"'), said(sh))
        for rel, far in ((said("${SITE}/release/${rel}"), said("https://github.com/${REPO}/releases/download/${rel}")),
                         (said("${SITE}/attestation/sha256:${sum}"), said("https://api.github.com/repos/${REPO}/attestations/sha256:${sum}"))):
            self.assertIn(rel, said(sh))
            self.assertIn(far, said(sh))
        self.assertEqual((said("${SITE}/release/${rel}").replace("${rel}", f"{TAG}/{FILE}"), said("https://github.com/${REPO}/releases/download/${rel}").replace("${rel}", f"{TAG}/{FILE}")),
                         addresses.release_file(TAG, FILE))
        self.assertEqual((said("${SITE}/attestation/sha256:${sum}").replace("${sum}", HEX), said("https://api.github.com/repos/${REPO}/attestations/sha256:${sum}").replace("${sum}", HEX)),
                         addresses.attestation(HEX))


class Asking(unittest.TestCase):
    def test_the_first_that_answers_is_the_answer_and_the_site_is_not_waited_on_long(self):
        asked = []

        def get(url, wait):
            asked.append((url, wait))
            return "from " + url
        self.assertEqual(addresses.first(addresses.RELEASES, get), "from " + addresses.RELEASES[0])
        self.assertEqual(asked, [(addresses.RELEASES[0], addresses.SITE_WAIT_S)])

    def test_the_far_address_is_asked_when_the_site_does_not_answer(self):
        asked = []

        def get(url, wait):
            asked.append((url, wait))
            if url.startswith(addresses.SITE):
                raise urllib.error.URLError("the site is down")
            return "from the far end"
        self.assertEqual(addresses.first(addresses.release_file(TAG, FILE), get), "from the far end")
        self.assertEqual(asked, [(addresses.release_file(TAG, FILE)[0], addresses.SITE_WAIT_S), (addresses.release_file(TAG, FILE)[1], None)])

    def test_the_last_ones_reason_is_the_one_raised(self):
        def get(url, wait):
            raise OSError("no " + ("site" if url.startswith(addresses.SITE) else "far end"))
        with self.assertRaises(OSError) as cm:
            addresses.first(addresses.RELEASES, get)
        self.assertEqual(str(cm.exception), "no far end")
        with self.assertRaises(ValueError):
            addresses.first((), get)

    def test_the_releases_are_asked_at_both_and_with_a_token_at_the_far_end_alone(self):
        with mock.patch.object(releasecheck, "RELEASES_URL", releasecheck.RELEASES_FAR):
            self.assertEqual(releasecheck.asked(), addresses.RELEASES)
            self.assertEqual(releasecheck.asked(direct=True), (addresses.RELEASES[1],), "a token is GitHub's and goes nowhere else")
        self.assertEqual(releasecheck.asked("file:///tmp/releases.json"), ("file:///tmp/releases.json",), "a stand-in is asked alone, as it is")
        self.assertEqual(releasecheck.asked("https://api.github.com/repos/o/r/releases"), ("https://api.github.com/repos/o/r/releases?per_page=100",))


class ThePath(unittest.TestCase):
    def test_the_library_folder_never_goes_before_the_dashboards_own_modules(self):
        # The two folders share a name (diag.py): put first on the path, the
        # library's would be the one the server imports, and it is a command
        # that ends the process it runs in.
        for mod in (catalogindex, releasecheck):
            with open(mod.__file__, encoding="utf-8") as f:
                text = f.read()
            self.assertNotRegex(text, r"sys\.path\.insert\(0,[^\n]*\"lib\"", os.path.basename(mod.__file__))
            self.assertRegex(text, r"sys\.path\.append\([^\n]*\"lib\"", os.path.basename(mod.__file__))
        import subprocess
        r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import catalogindex, releasecheck, diag; print(diag.__file__)",
                            os.path.join(HERE, "..")], capture_output=True, text=True, check=False)
        self.assertEqual((r.returncode, os.path.realpath(r.stdout.strip())), (0, os.path.realpath(os.path.join(HERE, "..", "diag.py"))), r.stderr[-300:])


class TheCatalog(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.addCleanup(catalogindex.settle)
        was = (catalogindex.STATE, dict(catalogindex._cache))
        self.addCleanup(lambda: (catalogindex.configure(state=was[0]), catalogindex._cache.update(was[1])))
        catalogindex.configure(state=self.d)
        catalogindex._cache.update(at=0.0, index=None, error="")

    def test_the_default_is_the_site_and_the_far_address_named_outright_is_the_default_too(self):
        self.assertEqual((catalogindex.DEFAULT_URL, catalogindex.FAR_URL), addresses.CATALOG)
        self.assertEqual((catalogindex.FRESH_URL, catalogindex.FRESH_FAR_URL), addresses.CATALOG_FRESH)
        self.assertEqual(catalogindex._base(None), addresses.CATALOG[0])
        self.assertEqual(catalogindex._base(addresses.CATALOG[1]), addresses.CATALOG[0])
        self.assertEqual(catalogindex._base(addresses.CATALOG[1].rstrip("/")), addresses.CATALOG[0])
        self.assertEqual(catalogindex._base("https://example.org/mine"), "https://example.org/mine/")

    def test_an_index_kept_from_the_far_address_is_still_the_defaults(self):
        # What every install kept before the site answered for the catalog.
        with open(os.path.join(self.d, "catalog-index.json"), "w") as f:
            json.dump({"url": addresses.CATALOG[1], "fetched_at": 0, "packs": [{"name": "kept"}]}, f)
        self.assertEqual(catalogindex._kept(catalogindex._base(None))["packs"][0]["name"], "kept")
        self.assertIsNone(catalogindex._kept("https://example.org/mine/"), "and nobody else's")

    def test_the_defaults_files_are_asked_at_the_site_and_then_the_far_address(self):
        asked = []

        def urlopen(req, timeout=0):
            url = req.full_url if hasattr(req, "full_url") else req
            asked.append(url)
            raise urllib.error.URLError("nobody home")
        with mock.patch.object(addresses.urllib.request, "urlopen", urlopen), mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AERIE_CATALOG_OFFLINE", None)
            got = catalogindex.fetch()
            self.assertIn("the catalog did not answer", got["error"])
            self.assertEqual(asked, [addresses.CATALOG[0] + "index.json", addresses.CATALOG[1] + "index.json"])
            del asked[:]
            catalogindex.fetch("https://example.org/mine/")
            self.assertEqual(asked, ["https://example.org/mine/index.json"], "another catalog is asked where it is, alone")


if __name__ == "__main__":
    unittest.main()
