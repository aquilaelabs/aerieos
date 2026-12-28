"""The Library's one list: the toolchains and packs a node's
store reads, the coding agents, the apps, the catalog's offers not yet added
and the companions, each a row of one shape with its kind, its tier, where
it stands on the node and the one verb it takes."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import library  # noqa: E402

TC = {"name": "box", "live": True, "root": "/mnt/SDK", "free_mb": 2048, "platform": "linux/amd64",
      "job": {"running": True, "action": "install", "current": "jdk"},
      "items": [
          {"name": "jdk", "label": "JDK 21", "about": "Java", "installed": False, "state": "", "latest": "21.0.4", "platforms": ["linux/amd64"]},
          {"name": "node", "label": "Node", "about": "JavaScript", "installed": True, "version": "22.1", "latest": "22.2", "state": "update", "updatable": True,
           "tool": "node", "path": "/mnt/SDK/node", "system": {"manager": "apt", "names": ["libx"], "missing": []}, "needs": [], "needed_by": ["pnpm"],
           "verified": {"algo": "sha256", "where": "its release notes"}, "pinned_by": ["web"], "reopen": 1},
          {"name": "ghidra", "label": "Ghidra", "about": "a decompiler", "installed": True, "version": "11", "state": "current",
           "pack": {"url": "https://example.com/g", "commit": "a" * 40, "tier": "vetted", "by": "ann"}},
          {"name": "mine", "label": "Mine", "about": "my own", "installed": False, "pack": {"url": "", "commit": "b" * 40, "tier": "url", "here": True}},
          # A coding agent is a pack like any other, of kind agent: the
          # catalog's own, and one somebody packed.
          {"name": "claude", "label": "Claude", "about": "a coding agent", "installed": True, "version": "2.1", "state": "update", "maker": "Anthropic",
           "pack": {"url": "https://github.com/aquilaelabs/aerieos-catalog", "path": "packs/agents/claude", "commit": "c" * 40, "tier": "official", "kind": "agent", "agent": True, "version": "2.2"}},
          {"name": "kite", "label": "Kite", "about": "another", "installed": False, "state": "", "maker": "Kite Labs",
           "pack": {"url": "https://example.com/k", "commit": "d" * 40, "tier": "vetted", "kind": "agent", "agent": True, "version": "0.9"}},
      ]}
APPS = [{"id": "jellyfin", "name": "Jellyfin", "what": "media", "port": 8096, "media": True, "secrets": [],
         "compose": "services:\n  jellyfin:\n    image: jellyfin/jellyfin:10.9\n    ports: ['${PORT}:8096']\n    volumes: ['${DATA}:/config', '${MEDIA}:/media']\n"}]
INDEX = {"packs": [{"name": "ghidra", "url": "https://example.com/g", "commit": "a" * 40, "sha256": "c" * 64, "tier": "vetted", "about": "a decompiler"},
                   {"name": "radare", "url": "https://example.com/r", "commit": "d" * 40, "sha256": "e" * 64, "tier": "vetted", "about": "another", "platforms": ["linux/*"]},
                   {"name": "gone", "url": "https://example.com/x", "commit": "f" * 40, "sha256": "0" * 64, "tier": "vetted", "withdrawn": True}]}
COMP = {"apps": [{"name": "android", "title": "AerieOS for Android", "does": "the phone app", "offered": True, "version": "0.9.0",
                  "files": [{"file": "a.apk", "sha256": "1" * 64, "size": 1, "url": "/apps/a.apk"}]},
                 {"name": "desk", "title": "Desk app", "does": "an app not in this release", "offered": True, "version": "", "absent": "0.9.0", "files": []},
                 {"name": "other", "title": "Not offered", "does": "not offered here", "offered": False, "version": "", "files": []}]}


class RunningJob(unittest.TestCase):
    """A job running before its agent says which name it is on: the first
    is the one it works on and the rest wait, so a card pressed reads as
    pressed (Node.js kept its Software update while
    the Jobs page said it ran)."""
    def test_its_names_are_running_and_queued_before_the_agent_says(self):
        tc = dict(TC, job={"running": True, "action": "install", "current": "", "queue": ["node", "jdk"]})
        by = {r["name"]: r for r in library.rows(tc, [], {}, {"apps": []})}
        self.assertEqual((by["node"]["running"], by["node"]["queued"]), (True, False))
        self.assertEqual((by["jdk"]["running"], by["jdk"]["queued"]), (False, True))
        self.assertEqual(by["node"]["doing"], "install")

    def test_once_it_says_its_word_holds(self):
        tc = dict(TC, job={"running": True, "action": "install", "current": "jdk", "queue": ["node"]})
        by = {r["name"]: r for r in library.rows(tc, [], {}, {"apps": []})}
        self.assertEqual((by["jdk"]["running"], by["node"]["running"], by["node"]["queued"]), (True, False, True))

    def test_a_check_marks_nothing(self):
        tc = dict(TC, job={"running": True, "action": "check", "current": "", "queue": ["node"]})
        by = {r["name"]: r for r in library.rows(tc, [], {}, {"apps": []})}
        self.assertEqual((by["node"]["running"], by["node"]["queued"]), (False, False))
        self.assertFalse(by["node"]["updating"])

    def test_an_update_under_way_stands_with_the_updates_until_its_job_ends(self):
        """Taking a pack's newer pin is the press's first half: with it
        kept the row reads as up to date, and it left the Updates chip
        while its install still ran."""
        current = [dict(i, state="current") if i["name"] in ("ghidra", "claude") else i for i in TC["items"]]
        by = lambda job: {r["name"]: r for r in library.rows(dict(TC, items=current, job=job), [], {}, {"apps": []})}   # noqa: E731
        stands = library.STANDS["update"]
        idle = by({"running": False})
        self.assertEqual((idle["ghidra"]["update"], idle["ghidra"]["updating"], stands(idle["ghidra"])), (False, False, False))
        # Running on it, pressed behind another job, and still to come in its own.
        for job in ({"running": True, "action": "install", "current": "ghidra"},
                    {"running": True, "action": "install", "current": "jdk", "queue": ["ghidra"]},
                    {"running": True, "action": "remove", "current": "node", "waiting": [{"action": "install", "names": ["ghidra"]}]}):
            r = by(job)["ghidra"]
            self.assertEqual((r["update"], r["updating"], stands(r)), (False, True, True), job)
        # One being installed for the first time is no update, nor is a removal.
        r = by({"running": True, "action": "install", "current": "jdk"})["jdk"]
        self.assertEqual((r["updating"], stands(r)), (False, False))
        r = by({"running": True, "action": "remove", "current": "ghidra"})["ghidra"]
        self.assertEqual((r["updating"], stands(r)), (False, False))
        # Counted where the chip and the head read it.
        got = library.browse(library.rows(dict(TC, items=current, job={"running": True, "action": "install", "current": "ghidra"}), [], {}, {"apps": []}), kind="update")
        self.assertEqual((sorted(r["name"] for r in got["rows"]), got["counts"]["kind"]["update"], got["facts"]["updates"]), (["ghidra", "node"], 2, 2))


class Rows(unittest.TestCase):
    def setUp(self):
        self.rows = library.rows(TC, APPS, INDEX, COMP)
        self.by = {(r["kind"], r["name"]): r for r in self.rows}

    def test_a_card_names_who_the_tool_is_by_and_never_on_a_sideloaded_packs_own_word(self):
        """The tier says who stands behind the pack,
        the maker who the tool itself is by."""
        tc = {"nonode": False, "items": [
            {"name": "jdk", "label": "JDK 21", "about": "Java", "maker": "Eclipse Adoptium"},
            {"name": "lint-tools", "label": "Lint tools", "about": "linters", "maker": "AerieOS", "credits": [{"name": "ruff", "maker": "Astral"}]},
            {"name": "ghidra", "label": "Ghidra", "about": "a decompiler", "pack": {"url": "https://example.com/g", "commit": "a" * 40, "tier": "vetted"}},
            {"name": "mine", "label": "Mine", "about": "my own", "maker": "Google", "credits": [{"name": "x", "maker": "y"}],
             "pack": {"url": "https://example.com/m", "commit": "b" * 40, "tier": "url"}}]}
        index = {"packs": [{"name": "ghidra", "url": "https://example.com/g", "commit": "a" * 40, "sha256": "c" * 64, "tier": "vetted", "maker": "NSA"},
                           {"name": "radare", "url": "https://example.com/r", "commit": "d" * 40, "sha256": "e" * 64, "tier": "vetted", "maker": "the radare project"},
                           {"name": "whoami", "kind": "app", "url": "https://example.com/w", "commit": "d" * 40, "sha256": "e" * 64, "tier": "aerie", "maker": "Traefik Labs"}]}
        apps = [dict(APPS[0], maker="Jellyfin", tier="official"), {"id": "ownapp", "name": "Own", "what": "mine", "tier": "sideloaded", "maker": "Somebody", "compose": ""}]
        by = {r["name"]: r for r in library.rows({**tc, "items": tc["items"] + TC["items"][-2:]}, apps, index, COMP,
                                                 services=[{"manifest": {"name": "model-router", "label": "Model router", "maker": "AerieOS",
                                                                         "credits": [{"name": "LiteLLM", "maker": "BerriAI"}]}, "status": {}}])}
        self.assertEqual((by["jdk"]["maker"], by["jdk"]["credits"]), ("Eclipse Adoptium", []))
        self.assertEqual((by["lint-tools"]["maker"], by["lint-tools"]["credits"]), ("AerieOS", [{"name": "ruff", "maker": "Astral"}]))
        self.assertEqual(by["ghidra"]["maker"], "NSA", "a pack kept from the catalog, by its entry's word")
        self.assertEqual((by["mine"]["maker"], by["mine"]["credits"]), ("", []), "what nobody vetted does not say whose it is")
        self.assertEqual(by["radare"]["maker"], "the radare project", "an entry not yet added names its maker before it is fetched")
        self.assertEqual((by["whoami"]["maker"], by["jellyfin"]["maker"], by["ownapp"]["maker"]), ("Traefik Labs", "Jellyfin", ""))
        self.assertEqual((by["claude"]["maker"], by["kite"]["maker"]), ("Anthropic", "Kite Labs"), "a coding agent's, as its pack's row says")
        self.assertEqual((by["model-router"]["maker"], by["model-router"]["credits"]), ("AerieOS", [{"name": "LiteLLM", "maker": "BerriAI"}]))
        self.assertEqual(by["android"]["maker"], "AerieOS")

    def test_the_skills_aerieos_ships_are_one_row_nothing_installs(self):
        own = [{"name": "aerie-ask", "about": "Ask a person."}, {"name": "aerie-prove", "about": ""}]
        rows = library.rows(TC, APPS, None, [], own_skills=own)
        got = [r for r in rows if r["kind"] == "skills"]
        self.assertEqual([(r["name"], r["tier"], r["maker"], r["builtin"], r["installed"], r["verb"], r["pack"]) for r in got],
                         [(library.OWN_SKILLS, "official", "AerieOS", True, False, "", None)])
        self.assertEqual(got[0]["skills"], own)
        # None shipped, no row; and the name is the one a space switches by.
        self.assertFalse([r for r in library.rows(TC, APPS, None, []) if r["kind"] == "skills"])
        sys.path.append(os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
        import skillsshipped
        self.assertEqual(library.OWN_SKILLS, skillsshipped.SWITCH)

    def test_one_shape_in_the_pages_order(self):
        kinds = [r["kind"] for r in self.rows]
        self.assertEqual(kinds, ["toolchain", "toolchain", "pack", "pack", "agent", "agent", "app", "pack", "companion", "companion"])
        self.assertIn("service", library.KINDS)
        for r in self.rows:
            for k in ("kind", "tier", "name", "label", "about", "platforms", "installed", "version", "latest", "update", "running", "verb"):
                self.assertIn(k, r, (r["kind"], r["name"], k))
            self.assertIn(r["kind"], library.KINDS)
            self.assertIn(r["tier"], ("official", "vetted", "sideloaded"))

    def test_agents(self):
        # The catalog's own and one somebody packed, by the same
        # reading: each its pack's row, with no row of another kind beside it.
        c, x = self.by[("agent", "claude")], self.by[("agent", "kite")]
        self.assertEqual((c["installed"], c["version"], c["latest"], c["update"], c["verb"]), (True, "2.1", "2.2", True, "update"))
        self.assertEqual((x["installed"], x["verb"], x["tier"]), (False, "install", "vetted"))
        self.assertEqual((c["tier"], c["pack"]["url"], bool(x["pack"])), ("official", "https://github.com/aquilaelabs/aerieos-catalog", True))
        self.assertFalse(any("agent" in r for r in self.rows), "no row says it is an agent any way but its kind")

    def test_a_carried_agent_the_catalog_also_lists_is_one_row_with_no_node_read(self):
        # The controller's own read, with no node's agents in it: a coding
        # agent this release carries is a kept pack's item there too, so the
        # catalog's official entry of the same name is that row, never a
        # second one offered at a commit.
        index = {"packs": INDEX["packs"] + [
            {"name": "claude", "url": "https://example.com/c", "commit": "9" * 40, "sha256": "8" * 64, "tier": "official", "kind": "agent", "about": "a coding agent"}]}
        rows = library.rows({"items": TC["items"]}, [], index, {"apps": []})
        mine = [(r["kind"], r["verb"], bool(r.get("catalog"))) for r in rows if r["name"] == "claude"]
        self.assertEqual(mine, [("agent", "update", False)])

    def test_toolchains_carry_the_job_in_flight(self):
        jdk, node = self.by[("toolchain", "jdk")], self.by[("toolchain", "node")]
        self.assertTrue(jdk["running"])
        self.assertEqual(jdk["doing"], "install")
        self.assertEqual((jdk["tier"], jdk["verb"], jdk["latest"]), ("official", "install", "21.0.4"))
        self.assertEqual((node["update"], node["verb"], node["running"]), (True, "update", False))

    def test_packs_by_tier_and_the_catalogs_offers_not_yet_added(self):
        g, m = self.by[("pack", "ghidra")], self.by[("pack", "mine")]
        self.assertEqual((g["tier"], g["installed"], g["verb"], g["pack"]["by"]), ("vetted", True, "", "ann"))
        self.assertEqual((m["tier"], m["pack"]["here"], m["verb"]), ("sideloaded", True, "install"))
        offers = [r for r in self.rows if r["kind"] == "pack" and r.get("catalog")]
        self.assertEqual([r["name"] for r in offers], ["radare"], "ghidra is added already, gone is withdrawn")
        r = offers[0]
        self.assertEqual((r["tier"], r["verb"], r["catalog"]["sha256"], r["latest"]), ("vetted", "add", "e" * 64, "d" * 12))

    def test_a_pack_s_row_reads_its_tool_s_version_and_a_moved_pin_is_an_update(self):
        url, a, b = "https://example.com/kit", "a" * 40, "b" * 40
        pack = {"url": url, "commit": a, "path": "", "tier": "vetted", "kind": "pack", "version": "1.4.0"}
        index = {"packs": [{"name": "kit", "url": url, "commit": a, "sha256": "c" * 64, "tier": "vetted"}]}
        row = lambda item, idx=index: next(r for r in library.rows({"items": [item]}, [], idx, {}) if r["name"] == "kit")   # noqa: E731
        # Its copy on the node is the pack as kept: the tool's version, not the commit.
        r = row({"name": "kit", "installed": True, "version": "aaaaaaaa", "latest": "aaaaaaaa", "state": "current", "pack": pack})
        self.assertEqual((r["version"], r["update"], r["repin"], r["verb"]), ("1.4.0", False, None, ""))
        # Behind the pack as kept: what the update brings is said by its version.
        r = row({"name": "kit", "installed": True, "version": "99999999", "latest": "aaaaaaaa", "state": "update", "pack": pack})
        self.assertEqual((r["version"], r["latest"], r["update"], r["verb"]), ("99999999", "1.4.0", True, "update"))
        # The index pins a newer commit: an update like any other, counted once, on every page.
        moved = {"packs": [{**index["packs"][0], "commit": b}]}
        r = row({"name": "kit", "installed": True, "version": "aaaaaaaa", "latest": "aaaaaaaa", "state": "current", "pack": pack}, moved)
        self.assertEqual((r["update"], r["latest"], r["verb"], r["repin"]["commit"]), (True, "newer", "update", b))
        self.assertTrue(library.STANDS["update"](r))
        # Its update pressed: the newer pin is kept and the job runs. The version kept is not here yet.
        newer = {**pack, "commit": b, "version": "1.5.0"}
        item = {"name": "kit", "installed": True, "version": "aaaaaaaa", "latest": "aaaaaaaa", "state": "current", "pack": newer}
        r = next(r for r in library.rows({"items": [item], "job": {"running": True, "action": "install", "current": "kit"}}, [], moved, {}) if r["name"] == "kit")
        self.assertEqual((r["version"], r["update"], r["updating"], r["repin"]), ("", False, True, None))
        r = row(item, moved)
        self.assertEqual((r["version"], r["updating"]), ("1.5.0", False), "the job over, it is what is installed")
        # ...and one kept here but not on this node is installed, not updated.
        r = row({"name": "kit", "installed": False, "pack": pack}, moved)
        self.assertEqual((r["update"], r["verb"], bool(r["repin"]), library.STANDS["update"](r)), (False, "install", True, False))

    def test_the_open_rows_lines_ride_along(self):
        # Step 2: what a toolchain's open row says comes with the row.
        node = self.by[("toolchain", "node")]
        self.assertEqual((node["tool"], node["path"], node["needed_by"], node["pinned"], node["reopen"]), ("node", "/mnt/SDK/node", ["pnpm"], ["web"], 1))
        self.assertEqual(node["system"]["manager"], "apt")
        self.assertEqual(node["verified"]["algo"], "sha256")
        self.assertEqual(self.by[("toolchain", "jdk")]["system"], None)

    def test_apps_and_companions(self):
        j = self.by[("app", "jellyfin")]
        self.assertEqual((j["label"], j["port"], j["media"], j["verb"], j["installed"]), ("Jellyfin", 8096, True, "install", False))
        # ...and its compose with the blanks New container fills, sorted (step 2).
        self.assertIn("image: jellyfin/jellyfin:10.9", j["compose"])
        self.assertEqual(j["blanks"], ["DATA", "MEDIA", "PORT"])
        a, v = self.by[("companion", "android")], self.by[("companion", "desk")]
        self.assertEqual((a["verb"], a["download"]["url"], a["version"]), ("download", "/apps/a.apk", "0.9.0"))
        self.assertEqual((v["verb"], v["absent"], v["download"]), ("", "0.9.0", None))

    def test_a_service_is_a_row_with_its_configuration_as_the_page_sees_it(self):
        # The model router as a card, its values from its own status.
        fields = [{"name": "anthropic", "kind": "secret", "label": "Anthropic"}, {"name": "custom", "kind": "list", "label": "Other", "fields": [{"name": "name", "kind": "text"}, {"name": "base", "kind": "text"}, {"name": "key", "kind": "secret"}]},
                  {"name": "ollama", "kind": "switch", "label": "Ollama"}, {"name": "projects", "kind": "projects", "label": "Spaces"}]
        status = {"deployed": True, "url": "http://10.0.0.5:4000", "providers": {"anthropic": True, "openai": False},
                  "custom": [{"name": "groq", "base": "https://api.groq.com/v1", "key": True}], "ollama": {"on": True, "models": ["qwen"]},
                  "projects": ["web"], "models": [{"id": "x"}], "models_at": 5, "spend": {"web": 1.5}}
        rows = library.rows(TC, [], None, None, services=[{"manifest": {"name": "model-router", "label": "Model router", "about": "r", "platforms": ["linux/*"],
                                                                            "service": {"kind": "router"}, "config": fields}, "status": status, "ready": "", "all_projects": ["web", "app"]}])
        r = next(x for x in rows if x["kind"] == "service")
        self.assertEqual((r["name"], r["installed"], r["verb"], r["service"], r["all_projects"]), ("model-router", True, "", "router", ["web", "app"]))
        self.assertEqual(r["values"], {"anthropic": True, "custom": [{"name": "groq", "base": "https://api.groq.com/v1", "key": True}], "ollama": True, "projects": ["web"]})
        self.assertEqual((r["status"]["url"], r["status"]["spend"]), ("http://10.0.0.5:4000", {"web": 1.5}))
        # ...and a pack's answers ride its row, only where it asks for any.
        tc = {**TC, "items": [{**TC["items"][0], "config": [{"name": "k", "kind": "secret", "label": "K"}]}, TC["items"][1]]}
        rows = library.rows(tc, [], None, None, pack_values={"jdk": {"k": True}})
        self.assertEqual(next(x for x in rows if x["name"] == "jdk")["values"], {"k": True})
        self.assertIsNone(next(x for x in rows if x["name"] == "node")["values"])

    def test_nothing_read_is_nothing_listed(self):
        self.assertEqual(library.rows(None, None, None, None), [])
        self.assertEqual(library.rows({"nonode": True}, [], {"packs": []}, {"apps": []}), [])



    def test_a_card_not_for_the_node_is_marked(self):
        xcode = {"name": "xcode", "label": "Xcode", "about": "Apple's", "installed": False, "state": "", "latest": "", "platforms": ["darwin/arm64"],
                 "wrong_platform": "needs darwin/arm64"}
        tc = {**TC, "items": TC["items"] + [xcode]}
        index = {"packs": [{"name": "armonly", "url": "https://example.com/a", "commit": "c" * 40, "sha256": "d" * 64, "tier": "vetted", "about": "arm",
                            "platforms": ["linux/arm64"]},
                           {"name": "anylinux", "url": "https://example.com/b", "commit": "c" * 40, "sha256": "d" * 64, "tier": "vetted", "about": "any",
                            "platforms": ["linux/*"]}]}
        by = {r["name"]: r for r in library.rows(tc, [], index, None)}
        # The toolchain's own verdict stands, said as every other card's is
        # now a card for another system can be shown.
        self.assertEqual(by["xcode"]["wrong_platform"], "not for this node (linux/amd64): needs darwin/arm64", "the toolchain's own verdict stands")
        self.assertIn("not for this node (linux/amd64)", by["armonly"]["wrong_platform"])
        self.assertEqual((by["anylinux"]["wrong_platform"], by["jdk"]["wrong_platform"]), ("", ""))
        by = {r["name"]: r for r in library.rows({**tc, "platform": ""}, [], index, None)}
        self.assertEqual((by["armonly"]["wrong_platform"], by["xcode"]["wrong_platform"]), ("", "not for this node: needs darwin/arm64"),
                         "a node that has not said its platform is not judged")

class NoShippedApps(unittest.TestCase):
    """No app is shipped: the Apps are what the catalog's index
    lists and what is kept here, and nothing where there is neither."""
    INDEX = {"packs": [{"name": "whoami", "kind": "app", "url": "https://example.com/catalog", "commit": "c" * 40, "sha256": "d" * 64,
                        "path": "packs/apps/whoami", "tier": "aerie", "about": "A tiny web server.", "maker": "Traefik Labs"}]}
    KEPT = {"id": "site", "name": "Site", "what": "a site", "port": 8080, "tier": "aerie", "maker": "Example Labs", "compose": "",
            "held": {"word": "pinned", "why": "every image it runs is named by the digest its entry carries"}}

    def apps(self, apps, index):
        return [r for r in library.rows({"items": []}, apps, index, {}) if r["kind"] == "app"]

    def test_the_apps_are_the_index_s_and_the_kept_ones(self):
        got = self.apps([], self.INDEX)
        self.assertEqual([(r["name"], r["verb"], r["catalog"]["commit"]) for r in got], [("whoami", "install", "c" * 40)], "offered from the signed index")
        got = self.apps([self.KEPT], self.INDEX)
        self.assertEqual(sorted(r["name"] for r in got), ["site", "whoami"])
        self.assertEqual(next(r for r in got if r["name"] == "site")["held"]["word"], "pinned", "a kept one says what its images are held to")
        self.assertEqual(library.apps_note([self.KEPT], None), "", "one kept here is offered with no catalog")
        self.assertEqual(library.apps_note([], self.INDEX), "")

    def test_with_no_catalog_read_and_none_kept_they_say_so_in_a_line_and_offer_nothing(self):
        self.assertEqual(self.apps([], None), [])
        note = library.apps_note([], None)
        self.assertEqual(note, library.NO_APPS)
        self.assertLessEqual(len(note), 80, "one short sentence")
        self.assertNotIn("\n", note)

    def test_with_no_catalog_read_and_no_agent_installed_the_coding_agents_say_so(self):
        # No coding agent comes with AerieOS: with no index read and none
        # kept, the Library says none can be installed until it is.
        note = library.agents_note([], None)
        self.assertEqual(note, library.NO_AGENTS)
        self.assertLessEqual(len(note), 80, "one short sentence")
        self.assertEqual(library.agents_note([{"kind": "agent", "name": "kite", "pack": {"url": "x"}}], None), "", "one installed here is listed")
        self.assertEqual(library.agents_note([], self.INDEX), "", "the index offers the catalog's")


if __name__ == "__main__":
    unittest.main()
