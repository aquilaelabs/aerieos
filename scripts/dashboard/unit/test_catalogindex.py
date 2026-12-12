"""The vetted catalog's index: signed by the maintainers'
key, verified against the public half the install ships before an entry
is read, a tampered or re-signed index refused with the one before kept,
each entry held to its shape, and a withdrawn pack the install holds put
on the bell."""
import json
import os
import time
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import catalogindex  # noqa: E402

try:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519
    HAVE = True
except ImportError:
    HAVE = False

ENTRY = {"name": "ghidra", "url": "https://example.com/packs/ghidra", "commit": "a" * 40, "sha256": "b" * 64, "tier": "vetted", "withdrawn": False,
         "about": "a decompiler", "platforms": ["linux/amd64"]}


@unittest.skipUnless(HAVE, "the cryptography library signs the test's index")
class Index(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        # What a test here points at its own folder goes back as it was: the
        # modules of a bucket share a process, and the next to read the
        # catalog's key would be reading a file that is gone.
        was = {k: getattr(catalogindex, k) for k in ("PUB_FILE", "FRESH_PUB_FILE", "STATE", "mirror_index")}
        self.addCleanup(lambda: [setattr(catalogindex, k, v) for k, v in was.items()])
        self.addCleanup(lambda: catalogindex._cache.update(at=0.0, index=None, error="", missed={}))
        # A catalog asked behind a read lands before the folder goes.
        self.addCleanup(catalogindex.settle)
        catalogindex.configure(state=self.d)
        catalogindex._cache.update(at=0.0, index=None, error="")
        self.priv = ed25519.Ed25519PrivateKey.generate()
        self.pub = self.priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        pubfile = os.path.join(self.d, "catalog.pub")
        open(pubfile, "w").write(f"{catalogindex.product.ORIGIN}-catalog-ed25519 " + self.pub.hex() + "\n")
        catalogindex.PUB_FILE = pubfile

    def signed(self, packs, generated="2026-10-28T00:00:00Z"):
        """index.json and index.sig over it; `generated` None leaves the date out."""
        data = json.dumps({"version": 1, **({} if generated is None else {"generated": generated}), "packs": packs}).encode()
        sig = f"{catalogindex.product.ORIGIN}-catalog-ed25519-signature " + self.priv.sign(data).hex() + "\n"
        return data, sig

    def served(self, packs, generated="2026-10-28T00:00:00Z"):
        """What stands in for the network: the catalog answering this index, signed."""
        data, sig = self.signed(packs, generated)
        files = {"index.json": data, "index.sig": sig.encode()}
        return lambda u: files[u.rsplit("/", 1)[1]]

    def on_disk(self):
        with open(os.path.join(self.d, "catalog-index.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_an_index_is_current_as_long_as_its_freshness_statement_says(self):
        # A frozen index (one a mirror keeps answering after it
        # was replaced) is said on the Doctor once it is no longer current.
        import calendar
        import hashlib
        import time
        fresh = ed25519.Ed25519PrivateKey.generate()
        fpub = fresh.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        data, sig = self.signed([ENTRY], generated="2026-11-01T00:00:00Z")
        made = calendar.timegm(time.strptime("2026-11-01T00:00:00Z", "%Y-%m-%dT%H:%M:%SZ"))

        def stmt(sha, expires="2026-12-01T00:00:00Z", key=fresh):
            body = json.dumps({"version": 1, "index_sha256": sha, "made": "2026-11-17T00:00:00Z", "expires": expires}).encode()
            return body, f"{catalogindex.product.ORIGIN}-catalog-fresh-ed25519-signature " + key.sign(body).hex() + "\n"
        sha = hashlib.sha256(data).hexdigest()
        until = calendar.timegm(time.strptime("2026-12-01T00:00:00Z", "%Y-%m-%dT%H:%M:%SZ"))
        now = made + 20 * 86400
        self.assertEqual(catalogindex.fresh_until(data, made, *stmt(sha), keys=[fpub], now=now), until)
        self.assertEqual(catalogindex.fresh_until(data, made, *stmt("0" * 64), keys=[fpub], now=now), made + catalogindex.FRESH_GRACE_S,
                         "a statement about another index says nothing of this one")
        self.assertEqual(catalogindex.fresh_until(data, made, *stmt(sha, key=self.priv), keys=[fpub], now=now),
                         made + catalogindex.FRESH_GRACE_S, "the index's own key does not say it is current")
        self.assertEqual(catalogindex.fresh_until(data, made, None, None, keys=[fpub], now=now), made + catalogindex.FRESH_GRACE_S)
        self.assertEqual(catalogindex.fresh_until(data, made, *stmt(sha, "2030-01-01T00:00:00Z"), keys=[fpub], now=now),
                         now + catalogindex.FRESH_MOST_S, "never more than sixty days on")
        # Fetched with the statement beside it, and the Doctor's word on it.
        fpubfile = os.path.join(self.d, "catalog-fresh.pub")
        open(fpubfile, "w").write(f"{catalogindex.product.ORIGIN}-catalog-fresh-ed25519 " + fpub.hex() + "\n")
        was = catalogindex.FRESH_PUB_FILE
        catalogindex.FRESH_PUB_FILE = fpubfile
        self.addCleanup(setattr, catalogindex, "FRESH_PUB_FILE", was)
        fb, fs = stmt(sha)
        files = {"index.json": data, "index.sig": sig.encode(), "fresh.json": fb, "fresh.sig": fs.encode()}
        got = catalogindex.fetch("https://mirror.example/", opener=lambda u: files[u.rsplit("/", 1)[1]])
        self.assertEqual(got["index"]["fresh_until"], until)
        self.assertEqual(catalogindex.doctor_lines("https://mirror.example/", now=until - 60), [])
        lines = catalogindex.doctor_lines("https://mirror.example/", now=until + 60)
        self.assertEqual([ln["level"] for ln in lines], ["warn"])
        self.assertIn("has not said its index is current since 01 Dec", lines[0]["text"])
        catalogindex.FRESH_PUB_FILE = os.path.join(self.d, "none.pub")
        self.assertEqual(catalogindex.doctor_lines("https://mirror.example/", now=until + 60), [], "an install shipping no freshness key asks for none")

    def test_the_doctor_says_a_catalog_that_could_not_be_taken(self):
        # No answer, or a signature that does not hold: the Library shows
        # what was kept, or nothing, so the Doctor is where the why is said.
        was = dict(catalogindex._cache)
        self.addCleanup(lambda: (catalogindex._cache.clear(), catalogindex._cache.update(was)))
        catalogindex._cache.update(at=0.0, index=None, error="", missed={})
        self.assertEqual(catalogindex.doctor_lines("https://down.example/"), [])

        def nothing(u):
            raise OSError("no route to host")
        got = catalogindex.index("https://down.example/", fresh=True, opener=nothing)
        self.assertIn("did not answer", got["error"])
        lines = catalogindex.doctor_lines("https://down.example/")
        self.assertEqual([ln["level"] for ln in lines], ["warn"])
        self.assertIn("the vetted catalog could not be taken: the catalog did not answer", lines[0]["text"])
        self.assertEqual(catalogindex.doctor_lines("https://other.example/"), [], "another address's trouble is not this one's")

    def test_an_older_signed_index_is_refused_and_the_kept_one_still_answers(self):
        # Whoever can answer at the catalog's address can serve an index the
        # maintainers signed once and have replaced since: its signature is
        # good, and what the catalog withdrew since would come back.
        url = "https://catalog.example/"
        now = catalogindex.fetch(url, opener=self.served([dict(ENTRY, withdrawn=True)], "2026-10-29T00:00:00Z"))
        self.assertNotIn("error", now, now)
        replay = self.served([ENTRY], "2026-10-28T23:59:59Z")
        r = catalogindex.fetch(url, opener=replay)
        self.assertEqual(r.get("error"), "the index the catalog answered is refused: it was made 2026-10-28T23:59:59Z, "
                                         "before the index kept here (2026-10-29T00:00:00Z); the one kept stays in use")
        self.assertEqual(r["index"]["generated"], "2026-10-29T00:00:00Z", "the one kept answers beside the reason")
        self.assertTrue(r["index"]["packs"][0]["withdrawn"])
        self.assertEqual(self.on_disk()["generated"], "2026-10-29T00:00:00Z", "and is what stays under the state")
        self.assertEqual(catalogindex.withdrawn(["ghidra"]), ["ghidra"], "what the catalog withdrew stays withdrawn")
        # As the Library reads it (server.py's catalog_error): the kept index
        # and the reason, on a press of Refresh and on the reads after it,
        # which do not ask again for five minutes.
        seen = catalogindex.index(url, fresh=True, opener=replay)
        self.assertIn("before the index kept here", seen["error"])
        self.assertEqual(seen["index"]["generated"], "2026-10-29T00:00:00Z")
        kept = self.on_disk()
        kept["fetched_at"] = 0
        with open(os.path.join(self.d, "catalog-index.json"), "w", encoding="utf-8") as f:
            json.dump(kept, f)
        catalogindex._cache.update(at=0.0, index=None)
        again = catalogindex.index(url, opener=down_fail)
        self.assertEqual((again["error"], again["index"]["generated"]), (seen["error"], "2026-10-29T00:00:00Z"))
        # After a restart the rule reads the copy under the state.
        catalogindex._cache.update(at=0.0, index=None, missed={})
        self.assertIn("before the index kept here", catalogindex.fetch(url, opener=replay)["error"])
        self.assertEqual(self.on_disk()["generated"], "2026-10-29T00:00:00Z")

    def test_a_newer_index_is_taken_and_one_of_the_same_moment_too(self):
        url = "https://catalog.example/"
        catalogindex.fetch(url, opener=self.served([ENTRY], "2026-10-29T00:00:00Z"))
        r = catalogindex.fetch(url, opener=self.served([ENTRY, dict(ENTRY, name="newer")], "2026-10-29T00:00:01Z"))
        self.assertNotIn("error", r, r)
        self.assertEqual((self.on_disk()["generated"], len(self.on_disk()["packs"])), ("2026-10-29T00:00:01Z", 2))
        # The same moment and other bytes: taken. The catalog's signing does
        # not stamp the index yet, so two indexes can carry one date, and an
        # install is not kept from the catalog's newest over that.
        same = catalogindex.fetch(url, opener=self.served([dict(ENTRY, name="other")], "2026-10-29T00:00:01Z"))
        self.assertNotIn("error", same, same)
        self.assertEqual([p["name"] for p in self.on_disk()["packs"]], ["other"])
        # ...and the same index read again is simply read again.
        self.assertNotIn("error", catalogindex.fetch(url, opener=self.served([dict(ENTRY, name="other")], "2026-10-29T00:00:01Z")))

    def test_an_index_that_does_not_say_when_it_was_made_is_no_way_round(self):
        url = "https://catalog.example/"
        catalogindex.fetch(url, opener=self.served([dict(ENTRY, withdrawn=True)], "2026-10-29T00:00:00Z"))
        # No date, an empty one, a word (which sorts after every date as
        # text), a day alone, a date that is none, a number, another zone,
        # a stamp with something after it.
        for odd in (None, "", "x", "zzzz", "2026-10-30", "2026-13-40T00:00:00Z", 20261030000000, "2026-10-30T00:00:00+00:00", "2026-10-30T00:00:00Z "):
            r = catalogindex.fetch(url, opener=self.served([ENTRY], odd))
            self.assertEqual(r.get("error"), "the index the catalog answered is refused: it does not say when it was made, "
                                             "and the index kept here was made 2026-10-29T00:00:00Z; the one kept stays in use", repr(odd))
            self.assertEqual(r["index"]["generated"], "2026-10-29T00:00:00Z", repr(odd))
            self.assertEqual(self.on_disk()["generated"], "2026-10-29T00:00:00Z", repr(odd))

    def test_with_nothing_dated_kept_there_is_nothing_to_be_older_than(self):
        # A first read takes what is signed, dated or not, and a kept index
        # with no date of its own gives way to any signed one: no install is
        # locked out of the catalog by what it holds.
        url = "https://catalog.example/"
        first = catalogindex.fetch(url, opener=self.served([ENTRY], None))
        self.assertNotIn("error", first, first)
        self.assertEqual(self.on_disk()["generated"], "")
        self.assertNotIn("error", catalogindex.fetch(url, opener=self.served([ENTRY], "x")))
        self.assertNotIn("error", catalogindex.fetch(url, opener=self.served([ENTRY], "2026-10-29T00:00:00Z")))
        # Once a dated one is kept, one with no date is refused again.
        self.assertIn("does not say when it was made", catalogindex.fetch(url, opener=self.served([ENTRY], None))["error"])
        # The index kept is one address's: another catalog's first
        # answer is not measured against it.
        other = catalogindex.fetch("https://other.example/", opener=self.served([ENTRY], "2026-10-01T00:00:00Z"))
        self.assertNotIn("error", other, other)

    def test_the_mirror_answers_for_a_silent_catalog_only_when_it_is_not_the_older(self):
        # The one comparison (older) picks between the kept index and the
        # imported mirror's too.
        url = "https://catalog.example/"
        catalogindex.fetch(url, opener=self.served([ENTRY], "2026-10-29T00:00:00Z"))
        self.addCleanup(setattr, catalogindex, "mirror_index", None)

        def down(u):
            raise OSError("no route")
        for mirror_made, answers in (("2026-10-28T00:00:00Z", False), ("2026-10-29T00:00:00Z", True), ("2026-11-01T00:00:00Z", True), ("x", False), ("", False)):
            catalogindex.mirror_index = lambda g=mirror_made: {"generated": g, "packs": [], "mirror": True}
            got = catalogindex.fetch(url, opener=down)["index"]
            self.assertEqual(bool(got.get("mirror")), answers, mirror_made)

    def test_a_kept_index_from_before_a_new_floor_never_hands_the_read_to_an_older_mirror(self):
        # A release's floor that moved past the kept index made every mirror
        # answer in its place, one older than the kept index too (review of
        # 22 Nov): the choice compares the two moments alone.
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        was = catalogindex.PUB_FILE
        catalogindex.PUB_FILE = os.path.join(d, "catalog.pub")
        self.addCleanup(setattr, catalogindex, "PUB_FILE", was)
        with open(os.path.join(d, "catalog-floor"), "w") as f:
            f.write("2026-11-20T00:00:00Z\n")
        self.addCleanup(setattr, catalogindex, "mirror_index", None)
        kept = {"generated": "2026-11-10T00:00:00Z", "packs": []}
        for mirror_made, answers in (("2026-11-01T00:00:00Z", False), ("2026-11-10T00:00:00Z", False),
                                     ("2026-11-15T00:00:00Z", True), ("soon", False)):
            catalogindex.mirror_index = lambda g=mirror_made: {"generated": g, "packs": [], "mirror": True}
            self.assertEqual(bool(catalogindex._newest(kept).get("mirror")), answers, mirror_made)
        # A kept index that says no moment yields to a mirror that does.
        catalogindex.mirror_index = lambda: {"generated": "2026-11-01T00:00:00Z", "packs": [], "mirror": True}
        self.assertTrue(catalogindex._newest({"packs": []}).get("mirror"))

    def test_an_imported_mirror_is_a_floor_under_what_the_catalog_answers(self):
        # Two signed indexes and no word in either on which is the newest:
        # a mirror a person imported after the catalog's own was made
        # answers in its place, on the read that fetched, the reads after it
        # and the one a press makes without asking; what is kept for the
        # address stays the catalog's own, and a catalog that moves past the
        # mirror answers again.
        url = "https://catalog.example/"
        self.addCleanup(setattr, catalogindex, "mirror_index", None)
        catalogindex.mirror_index = lambda: {"generated": "2026-11-01T00:00:00Z", "packs": [], "mirror": True}
        got = catalogindex.fetch(url, self.served([ENTRY], "2026-10-28T00:00:00Z"))
        self.assertTrue(got["index"].get("mirror"), got)
        self.assertEqual(self.on_disk()["generated"], "2026-10-28T00:00:00Z")
        self.assertTrue(catalogindex.index(url)["index"].get("mirror"))
        self.assertTrue(catalogindex.known(url).get("mirror"))
        # ...and from the copy kept on disk, after a restart.
        catalogindex._cache.update(at=0.0, index=None, error="")
        self.assertTrue(catalogindex.index(url)["index"].get("mirror"))
        # The catalog's own, once it is the newer; one of the same moment as
        # the mirror is the catalog's too.
        for made in ("2026-11-01T00:00:00Z", "2026-11-02T00:00:00Z"):
            got = catalogindex.fetch(url, self.served([ENTRY], made))
            self.assertFalse(got["index"].get("mirror"), made)
            self.assertEqual(got["index"]["generated"], made)
        self.assertFalse(catalogindex.known(url).get("mirror"))
        # A mirror that says no date, or none imported, is no floor.
        catalogindex.mirror_index = lambda: {"packs": [], "mirror": True}
        self.assertFalse(catalogindex.index(url)["index"].get("mirror"))
        catalogindex.mirror_index = lambda: None
        self.assertFalse(catalogindex.index(url)["index"].get("mirror"))

    def test_a_signed_index_is_read_and_a_tampered_one_refused_with_the_last_kept(self):
        data, sig = self.signed([ENTRY, {"name": "Bad Name", "url": "https://x", "commit": "c" * 40, "sha256": "d" * 64}])
        files = {"index.json": data, "index.sig": sig.encode()}
        r = catalogindex.fetch("https://catalog.example/", opener=lambda u: files[u.rsplit("/", 1)[1]])
        self.assertNotIn("error", r, r)
        self.assertEqual([p["name"] for p in r["index"]["packs"]], ["ghidra"], "an entry out of shape is left out")
        self.assertEqual(r["index"]["packs"][0]["tier"], "vetted")
        self.assertTrue(os.path.exists(os.path.join(self.d, "catalog-index.json")))
        # Changed on the way: refused, the one before answered beside the reason.
        tampered = data.replace(b'"withdrawn": false', b'"withdrawn": true')
        files2 = {"index.json": tampered, "index.sig": sig.encode()}
        r2 = catalogindex.fetch("https://catalog.example/", opener=lambda u: files2[u.rsplit("/", 1)[1]])
        self.assertIn("does not match", r2["error"])
        self.assertEqual([p["name"] for p in r2["index"]["packs"]], ["ghidra"], "the index kept before stands")
        # Signed by another key: the same refusal.
        other = ed25519.Ed25519PrivateKey.generate()
        files3 = {"index.json": data, "index.sig": (f"{catalogindex.product.ORIGIN}-catalog-ed25519-signature " + other.sign(data).hex()).encode()}
        self.assertIn("does not match", catalogindex.fetch("https://catalog.example/", opener=lambda u: files3[u.rsplit("/", 1)[1]])["error"])
        # The network gone: the one before, with the reason.
        def down(u):
            raise OSError("no route")
        r4 = catalogindex.fetch("https://catalog.example/", opener=down)
        self.assertIn("did not answer", r4["error"])
        self.assertEqual(len(r4["index"]["packs"]), 1)
        # Another address under Controller settings: neither the cache nor
        # the kept index is the old catalog's answer.
        r5 = catalogindex.index("https://other.example/", opener=down)
        self.assertIn("did not answer", r5["error"])
        self.assertIsNone(r5["index"])
        self.assertEqual(len(catalogindex.index("https://catalog.example/", opener=down)["index"]["packs"]), 1)

    def test_a_test_world_asks_no_catalog_but_one_on_its_own_machine(self):
        kept = {"packs": [dict(ENTRY)], "fetched_at": 0}
        json.dump(kept, open(os.path.join(self.d, "catalog-index.json"), "w"))
        asked = []

        def urlopen(u, timeout=0):
            asked.append(u)
            raise OSError("nobody home")
        with mock.patch.object(catalogindex.urllib.request, "urlopen", urlopen):
            with mock.patch.dict(os.environ, {"AERIE_CATALOG_OFFLINE": "1"}):
                for url in (None, "https://example.com/catalog/", "http://192.0.2.1/c/"):
                    got = catalogindex.fetch(url)
                    self.assertEqual((got["error"], got["index"]["packs"][0]["name"]), ("the catalog did not answer: " + catalogindex.OFFLINE, "ghidra"), url)
                self.assertEqual(asked, [], "nothing went out")
                # One a suite serves itself is asked as ever, and so is a reader handed in.
                self.assertIn("nobody home", catalogindex.fetch("http://127.0.0.1:9/")["error"])
                self.assertEqual(asked, ["http://127.0.0.1:9/index.json"])
                self.assertIn("handed", catalogindex.fetch("https://example.com/catalog/", lambda u: (_ for _ in ()).throw(OSError("handed")))["error"])
            # Without the seam the catalog is asked.
            os.environ.pop("AERIE_CATALOG_OFFLINE", None)
            self.assertIn("nobody home", catalogindex.fetch("https://example.com/catalog/")["error"])
            self.assertEqual(len(asked), 2)

    def test_the_index_as_last_read_is_answered_without_asking(self):
        # What a press on Update reads: never the network.
        self.assertIsNone(catalogindex.known("https://catalog.example/"))
        data, sig = self.signed([ENTRY])
        catalogindex.fetch("https://catalog.example/", opener=lambda u: data if u.endswith("index.json") else sig.encode())
        asked = []
        real = catalogindex.urllib.request.urlopen
        catalogindex.urllib.request.urlopen = lambda *a, **k: asked.append(a) or (_ for _ in ()).throw(OSError("asked"))
        self.addCleanup(setattr, catalogindex.urllib.request, "urlopen", real)
        self.assertEqual([p["name"] for p in catalogindex.known("https://catalog.example/")["packs"]], ["ghidra"])
        catalogindex._cache.update(at=0.0, index=None, error="")
        self.assertEqual([p["name"] for p in catalogindex.known("https://catalog.example/")["packs"]], ["ghidra"], "from the copy kept under the state")
        self.assertIsNone(catalogindex.known("https://other.example/"))
        self.assertEqual(asked, [])

    def test_when_the_index_in_use_was_made_is_said_where_a_person_sees_it(self):
        # An address that keeps answering one signed index never brings a
        # newer one, and nothing expires it: Controller settings' Vetted
        # catalog group says when the index in use was made, with when it
        # was read, from what is kept and never from the network.
        self.assertIsNone(catalogindex.said("https://catalog.example/"), "none read yet")
        before = int(time.time())
        catalogindex.fetch("https://catalog.example/", opener=self.served([ENTRY], "2026-10-28T00:00:00Z"))
        asked = []
        real = catalogindex.urllib.request.urlopen
        catalogindex.urllib.request.urlopen = lambda *a, **k: asked.append(a) or (_ for _ in ()).throw(OSError("asked"))
        self.addCleanup(setattr, catalogindex.urllib.request, "urlopen", real)
        got = catalogindex.said("https://catalog.example/")
        self.assertEqual(got["made"], "2026-10-28T00:00:00Z")
        self.assertGreaterEqual(got["read"], before)
        # The same index answered again weeks later is still the one made then.
        catalogindex._cache.update(at=0.0, index=None, error="")
        self.assertEqual(catalogindex.said("https://catalog.example/")["made"], "2026-10-28T00:00:00Z", "from the copy kept under the state")
        self.assertEqual(asked, [])
        # One that does not say when it was made says so as nothing, never as a word that reads like a date.
        with mock.patch.object(catalogindex, "known", lambda url=None: {"generated": "soon", "packs": []}):
            self.assertEqual(catalogindex.said(), {"made": "", "read": 0})
        # The page draws it in the group's own words, and the status hands it to an administrator alone.
        dash = os.path.join(os.path.dirname(__file__), "..")
        with open(os.path.join(dash, "tab-settings.js"), encoding="utf-8") as f:
            page = f.read()
        self.assertIn('`The index in use was made ${esc(i.made || "at an unknown time")}${i.read ? `, read ${esc(ago(i.read))}` : ""}.`', page)
        with open(os.path.join(dash, "server.py"), encoding="utf-8") as f:
            self.assertIn('"catalog_index": catalogindex.said(settings.get("catalog_url") or None) if users.is_admin(who) else None,', f.read())

    def test_an_index_signed_by_the_spare_is_read_as_one_signed_by_the_key(self):
        # The install ships the key and its spare; an index signed by
        # either is read, and a third key's is still refused.
        data, sig = self.signed([ENTRY])
        spare = ed25519.Ed25519PrivateKey.generate()
        spare_pub = spare.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        other = ed25519.Ed25519PrivateKey.generate()
        open(catalogindex.PUB_FILE, "a").write(f"{catalogindex.product.ORIGIN}-catalog-ed25519 " + spare_pub.hex() + "\n")
        self.assertEqual(catalogindex._pubkeys(), [self.pub, spare_pub])
        self.assertEqual(catalogindex.verify(data, sig), "")
        self.assertEqual(catalogindex.verify(data, f"{catalogindex.product.ORIGIN}-catalog-ed25519-signature " + spare.sign(data).hex()), "")
        self.assertIn("does not match", catalogindex.verify(data, f"{catalogindex.product.ORIGIN}-catalog-ed25519-signature " + other.sign(data).hex()))
        # A file of three keys, or one with a line that is not a key, is no key at all.
        open(catalogindex.PUB_FILE, "a").write(f"{catalogindex.product.ORIGIN}-catalog-ed25519 " + spare_pub.hex() + "\n")
        self.assertEqual(catalogindex._pubkeys(), [])
        self.assertIn("ships no catalog key", catalogindex.verify(data, sig))

    def test_without_a_shipped_key_nothing_is_trusted(self):
        catalogindex.PUB_FILE = os.path.join(self.d, "none.pub")
        data, sig = self.signed([ENTRY])
        self.assertIn("ships no catalog key", catalogindex.verify(data, sig))

    def test_a_withdrawn_pack_the_install_holds_is_on_the_bell(self):
        data, sig = self.signed([dict(ENTRY, withdrawn=True), dict(ENTRY, name="fine")])
        files = {"index.json": data, "index.sig": sig.encode()}
        catalogindex.fetch("https://catalog.example/", opener=lambda u: files[u.rsplit("/", 1)[1]])
        self.assertEqual(catalogindex.withdrawn(["ghidra", "fine", "other"]), ["ghidra"])
        rows = catalogindex.attention(["ghidra", "fine"])
        self.assertEqual((rows[0]["kind"], rows[0]["name"], rows[0]["key"]), ("pack", "ghidra", "pack:withdrawn:ghidra"))
        self.assertIn("remove it", rows[0]["said"])
        # Within the hour the kept copy answers without the network.
        self.assertEqual(len(catalogindex.index("https://catalog.example/", opener=down_fail)["index"]["packs"]), 2)

    def test_an_index_kept_past_its_hour_answers_at_once_and_the_catalog_is_asked_behind_it(self):
        # The read waited on the network, two fetches of 20 seconds
        # each with the host down, and the Library stalled every few minutes.
        url = "https://catalog.example/"
        catalogindex.fetch(url, opener=self.served([ENTRY], "2026-10-29T00:00:00Z"))
        kept = self.on_disk()
        kept["fetched_at"] = 0
        with open(os.path.join(self.d, "catalog-index.json"), "w", encoding="utf-8") as f:
            json.dump(kept, f)
        catalogindex._cache.update(at=0.0, index=None, missed={})
        import threading
        asked, gate = [], threading.Event()
        newer = self.served([ENTRY, dict(ENTRY, name="newer")], "2026-10-29T00:00:01Z")

        def slow(u):
            asked.append(u)
            gate.wait(5)
            return newer(u)
        got = catalogindex.index(url, opener=slow)
        self.assertEqual((got["error"], len(got["index"]["packs"])), ("", 1), "the kept index, at once")
        again = catalogindex.index(url, opener=slow)
        self.assertEqual(len(again["index"]["packs"]), 1)
        gate.set()
        catalogindex.settle()
        self.assertEqual(len([u for u in asked if u.endswith("index.json")]), 1, "asked once behind both reads")
        self.assertEqual(len(catalogindex.index(url, opener=down_fail)["index"]["packs"]), 2, "and what it brought is read next")


def down_fail(u):
    raise AssertionError("the kept index should have answered")


class Made(unittest.TestCase):
    def setUp(self):
        # No floor but one a test writes: the shipped one moves at every
        # release, past the moments compared here.
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        self.addCleanup(setattr, catalogindex, "PUB_FILE", catalogindex.PUB_FILE)
        catalogindex.PUB_FILE = os.path.join(d, "catalog.pub")

    def test_an_index_s_date_is_read_as_a_time_and_compared_one_way(self):
        made, older = catalogindex.made, catalogindex.older
        self.assertEqual(made({"generated": "1970-01-01T00:00:10Z"}), 10)
        self.assertLess(made({"generated": "2026-10-28T23:59:59Z"}), made({"generated": "2026-10-29T00:00:00Z"}))
        for odd in (None, {}, {"generated": None}, {"generated": ""}, {"generated": "x"}, {"generated": 7}, {"generated": "2026-02-30T00:00:00Z"},
                    {"generated": "2026-10-29 00:00:00Z"}, {"generated": "2026-10-29T00:00:00"}, {"generated": "2026-10-29T00:00:00Z\n"}):
            self.assertIsNone(made(odd), odd)
        new, old = {"generated": "2026-10-29T00:00:00Z"}, {"generated": "2026-10-28T00:00:00Z"}
        self.assertEqual(older(new, old), "")
        self.assertEqual(older(new, dict(new, packs=[1])), "", "the same moment is not older")
        self.assertEqual(older(old, new), "it was made 2026-10-28T00:00:00Z, before the index kept here (2026-10-29T00:00:00Z)")
        self.assertEqual(older(old, new, "the mirror held here"), "it was made 2026-10-28T00:00:00Z, before the mirror held here (2026-10-29T00:00:00Z)")
        self.assertEqual(older({"generated": "zzzz"}, new), "it does not say when it was made, and the index kept here was made 2026-10-29T00:00:00Z")
        self.assertEqual(older(old, None), "")
        self.assertEqual(older(old, {"generated": "zzzz"}), "", "a kept index with no date refuses nothing")
        self.assertEqual(older({}, {}), "")

    def test_a_release_says_the_oldest_index_it_takes(self):
        # An install that holds none yet has nothing to be older than: the
        # file beside the maintainers' key says the oldest it takes.
        older, floor = catalogindex.older, catalogindex.floor
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        was = catalogindex.PUB_FILE
        catalogindex.PUB_FILE = os.path.join(d, "catalog.pub")
        self.addCleanup(setattr, catalogindex, "PUB_FILE", was)
        self.assertEqual(floor(), (None, ""), "no file: no floor")
        self.assertEqual(older({"generated": "2020-01-01T00:00:00Z"}, None), "")
        with open(os.path.join(d, "catalog-floor"), "w") as f:
            f.write("# the oldest taken\n2026-10-29T00:00:00Z\n")
        self.assertEqual(floor()[1], "2026-10-29T00:00:00Z")
        self.assertEqual(older({"generated": "2026-10-28T23:59:59Z"}, None),
                         "it was made 2026-10-28T23:59:59Z, before the oldest this AerieOS takes (2026-10-29T00:00:00Z)")
        self.assertIn("does not say when it was made", older({"packs": []}, None))
        self.assertEqual(older({"generated": "2026-10-29T00:00:00Z"}, None), "", "the floor's own moment is taken")
        self.assertEqual(older({"generated": "2026-10-30T00:00:00Z"}, {"generated": "2026-10-29T12:00:00Z"}), "")
        for junk in ("", "soon\n", "2026-10-29T00:00:00Z\n2026-10-30T00:00:00Z\n", "2026-13-45T00:00:00Z\n"):
            with open(os.path.join(d, "catalog-floor"), "w") as f:
                f.write(junk)
            self.assertEqual(floor(), (None, ""), junk)

    def test_the_floor_this_tree_ships_is_a_moment_and_not_ahead_of_today(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
        was = catalogindex.PUB_FILE
        catalogindex.PUB_FILE = os.path.join(root, "config", "catalog.pub")
        self.addCleanup(setattr, catalogindex, "PUB_FILE", was)
        when, said = catalogindex.floor()
        self.assertIsNotNone(when, "config/catalog-floor is one line, a moment as an index says its own")
        self.assertLess(when, time.time())
        self.assertIn("COPY config/catalog-floor /opt/aerieos/config/catalog-floor\n", open(os.path.join(root, "Dockerfile")).read())

    def test_a_release_carrying_a_floor_older_than_the_catalog_s_newest_index_is_refused(self):
        # The floor is moved by hand: a release says so, before its tag,
        # when the catalog has signed an index since the one it names.
        import version
        from pathlib import Path
        tree = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tree, True)
        newest = {"at": "2026-11-20T08:00:00Z"}
        with mock.patch.object(version, "root", lambda _p: tree), mock.patch.object(version, "catalog_made", lambda: newest["at"]):
            self.assertEqual(version.floor_behind("p"), "", "a tree that ships no floor")
            (tree / "config").mkdir()
            (tree / "config" / "catalog-floor").write_text("# the oldest taken\n2026-11-12T21:34:58Z\n")
            # A file of that name holds a release to nothing: the
            # repository says it ships a floor, and where (.aerie/release.json).
            self.assertEqual(version.floor_behind("p"), "", "a file of the same name asks for nothing")
            (tree / ".aerie").mkdir()
            (tree / ".aerie" / "release.json").write_text('{"catalog_floor": "config/catalog-floor"}')
            said = version.floor_behind("p")
            self.assertEqual(said, "config/catalog-floor says 2026-11-12T21:34:58Z and the catalog's newest signed index was made at "
                                   "2026-11-20T08:00:00Z: move the floor to it, commit, then release")
            self.assertEqual(version.floor_behind("p", "android"), "", "a component is its own")
            (tree / "config" / "catalog-floor").write_text("2026-11-20T08:00:00Z\n")
            self.assertEqual(version.floor_behind("p"), "", "at the newest index's moment")
            for unknown in ("", "soon"):
                newest["at"] = unknown
                self.assertIn("could not be read", version.floor_behind("p"), "no index known: not released unseen")
            newest["at"] = "2026-11-21T00:00:00Z"
            (tree / "config" / "catalog-floor").write_text("not a moment\n")
            self.assertIn("says no moment", version.floor_behind("p"))
        with mock.patch.object(version, "catalog_made", None):
            self.assertEqual(version.floor_behind("p"), "", "outside the server nothing is known")
        # Asked by the plan and by the release, every kind; the server hands it the index it holds.
        src = open(version.__file__, encoding="utf-8").read()
        self.assertEqual(src.count("if why := floor_behind(project, comp):"), 2)
        server = open(os.path.join(os.path.dirname(version.__file__), "server.py"), encoding="utf-8").read()
        self.assertRegex(server, r"give\(version,\n(?:.*\n){0,12}?\s+catalog_made=lambda: str\(\(catalogindex\.index\(settings\.get\(\"catalog_url\"\) or None\)")


class Folders(unittest.TestCase):
    def test_an_entry_in_a_folder_keeps_its_path_and_a_bad_one_is_dropped(self):
        # The catalog's own packs live in folders of its repository.
        good = {**ENTRY, "name": "jdk", "path": "packs/official/jdk", "kind": "app"}
        bad = {**ENTRY, "name": "evil", "path": "../etc"}
        plain = {**ENTRY, "name": "plain"}
        idx, why = catalogindex.parse(json.dumps({"version": 1, "generated": "x", "packs": [good, bad, plain]}).encode())
        self.assertEqual(why, "")
        self.assertEqual([(p["name"], p["path"], p["kind"]) for p in idx["packs"]], [("jdk", "packs/official/jdk", "app"), ("plain", "", "pack")])


class Kinds(unittest.TestCase):
    def test_an_entrys_kind_and_folder_are_kept(self):
        # A pack, a Docker app or a service, in a folder of its repository.
        rows = [{**ENTRY, "name": "jdk", "path": "packs/official/jdk"}, {**ENTRY, "name": "whoami", "kind": "app", "path": "packs/apps/whoami"},
                {**ENTRY, "name": "model-router", "kind": "service"}, {**ENTRY, "name": "evil", "path": "../etc"}, {**ENTRY, "name": "odd", "kind": "thing"}]
        idx, why = catalogindex.parse(json.dumps({"version": 1, "generated": "x", "packs": rows}).encode())
        self.assertEqual(why, "")
        self.assertEqual([(p["name"], p["kind"], p["path"]) for p in idx["packs"]],
                         [("jdk", "pack", "packs/official/jdk"), ("whoami", "app", "packs/apps/whoami"), ("model-router", "service", ""), ("odd", "pack", "")])



class Shipped(unittest.TestCase):
    def test_a_coding_agent_s_entry_says_its_recipe_s_rev(self):
        # An install fetches an agent's pack only when the
        # index says its install recipe is newer than the release's.
        packs = [dict(ENTRY, name="open", tier="official", path="packs/agents/open", install_rev=3),
                 dict(ENTRY, name="grok", tier="official", path="packs/agents/grok", install_rev="3"),
                 dict(ENTRY, name="codex", tier="official", path="packs/agents/codex", install_rev=True),
                 ENTRY]
        idx, why = catalogindex.parse(json.dumps({"version": 1, "packs": packs}).encode())
        self.assertEqual(why, "")
        self.assertEqual([p.get("install_rev") for p in idx["packs"]], [3, None, None, None])

    def test_a_pack_that_brings_a_coding_agent_keeps_its_mark(self):
        # The Library files its card with the agents before it is installed.
        packs = [dict(ENTRY, name="gemini", agent=True), dict(ENTRY, name="otter", agent="yes"), ENTRY]
        idx, why = catalogindex.parse(json.dumps({"version": 1, "packs": packs}).encode())
        self.assertEqual(why, "")
        self.assertEqual([p.get("agent") for p in idx["packs"]], [True, None, None])

    def test_an_entry_s_label_is_what_its_card_is_called_before_it_is_kept(self):
        import library
        idx, why = catalogindex.parse(json.dumps({"version": 1, "packs": [dict(ENTRY, name="gemini", label=" Gemini "), dict(ENTRY, name="otter", label=7)]}).encode())
        self.assertEqual(why, "")
        self.assertEqual([p.get("label") for p in idx["packs"]], ["Gemini", None])
        by = {r["name"]: r["label"] for r in library.rows({"items": []}, [], idx, {})}
        self.assertEqual(by, {"gemini": "Gemini", "otter": "otter"})

    def test_the_image_carries_the_key_the_index_is_checked_against(self):
        # Left out, every released install said it ships no catalog key and
        # trusted no index; a bare-metal install lays out by the same lines.
        root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
        with open(os.path.join(root, "Dockerfile"), encoding="utf-8") as f:
            self.assertIn("COPY config/catalog.pub /opt/aerieos/config/catalog.pub", f.read())
        # ...the key and its spare on the second line, a key of its own.
        keys = catalogindex._pubkeys(os.path.join(root, "config", "catalog.pub"))
        self.assertEqual(len(set(keys)), 2, "the repository names the catalog's key and a spare for it")


if __name__ == "__main__":
    unittest.main()
