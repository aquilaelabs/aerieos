"""The catalog's format number: a manifest says the format it needs,
an entry repeats it, an install too old for one says so and adds nothing,
and a manifest that was valid at a number stays valid at every later one.

unit/packformat/N/ keeps manifests written in format N, as a release that
reads N took them: format 1's are a tool pack, a wrapped tool, a pack's
agent with named hook shapes, a shipped toolchain, a shipped agent, a
service and a Docker app, the last four as v0.9.0-dev.5236 carried them.
Each must pass this build's validators for good; `aerie lint` holds the
files a release shipped unchanged."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import agentwords  # noqa: E402
import catalogindex  # noqa: E402
import library  # noqa: E402
import nasapps  # noqa: E402
import packformat  # noqa: E402
import toolpacks  # noqa: E402

KEPT = Path(__file__).parent / "packformat"
ENTRY = {"name": "jdk", "url": "https://example.com/jdk", "commit": "a" * 40, "sha256": "b" * 64, "tier": "vetted"}


def kept(n):
    return sorted(p for p in (KEPT / str(n)).glob("*.json") if not p.name.endswith(".bbapp.json"))


def apps(n):
    """The Docker apps kept at format n: bbapp.json beside its compose."""
    return sorted((KEPT / str(n)).glob("*.bbapp.json"))


class Kept(unittest.TestCase):
    def test_every_format_this_build_reads_has_manifests_kept(self):
        self.assertEqual(sorted(int(p.name) for p in KEPT.iterdir()), list(range(1, packformat.FORMAT + 1)))
        self.assertEqual(sorted(packformat.FORMATS), list(range(1, packformat.FORMAT + 1)), "and each says what it added")
        for n in range(1, packformat.FORMAT + 1):
            self.assertTrue(kept(n) or apps(n), n)

    # What a kept manifest says that no build takes any more, and the
    # refusal it meets: one of AerieOS's own coding agents as a release
    # before pack format 7 was handed it, with a recipe and install jobs of
    # its own in the place of a pack's install. Every agent is installed as
    # a pack now, so an install that meets one says so in a sentence and
    # goes on with the agent's pack it carries.
    EARLIER = "is one of AerieOS's own coding agents as an earlier release read it"
    REFUSED = {"1/grok.json": f"grok {EARLIER}", "5/merlin.json": f"merlin {EARLIER}", "6/shrike.json": f"shrike {EARLIER}"}

    def test_a_manifest_valid_at_a_number_is_valid_at_every_later_one(self):
        for n in range(1, packformat.FORMAT + 1):
            for p in kept(n):
                m = json.loads(p.read_text())
                # The kept manifests written as official are copies of packs
                # AerieOS shipped, which is this file's to say of them.
                got, errors = toolpacks.validate(m, official=m.get("tier") == "official")
                said = self.REFUSED.get(f"{p.parent.name}/{p.name}")
                if said:
                    self.assertEqual([e.startswith(said) for e in errors], [True], f"{p.parent.name}/{p.name}")
                    continue
                self.assertEqual(errors, [], f"{p.parent.name}/{p.name}")
                self.assertEqual(got["format"], n if n > 1 else packformat.of(m), p.name)
                self.assertEqual(packformat.of(m), n, f"{p.name} says the format its folder is")

    def test_a_docker_app_s_manifest_and_compose_are_held_the_same_way(self):
        for n in range(1, packformat.FORMAT + 1):
            for p in apps(n):
                meta = json.loads(p.read_text())
                self.assertEqual(packformat.of(meta), n, p.name)
                self.assertIsInstance(int(meta["port"]), int)
                self.assertEqual(packformat.needs(meta, packformat.uses_of(meta)), [], p.name)
                seen = nasapps.check_app(meta, p.with_name(p.name.replace(".bbapp.json", ".compose.yml")).read_text())
                self.assertFalse(seen.get("error"), (p.name, seen))


class Unread(unittest.TestCase):
    """A key at a manifest's top that this build does not read is passed
    over, which is how the second number grows, and named for whoever is
    looking, so a misspelt key is seen; a maker's own (x-...) is nobody's."""

    def test_no_kept_or_shipped_manifest_carries_a_key_nothing_reads(self):
        for n in range(1, packformat.FORMAT + 1):
            for p in kept(n):
                self.assertEqual(packformat.unread(json.loads(p.read_text())), [], p.name)
        for p in sorted((Path(__file__).resolve().parents[3] / "packs").glob("*/*/bbtool.json")):
            self.assertEqual(packformat.unread(json.loads(p.read_text())), [], str(p))

    def test_a_key_it_does_not_read_is_said_and_never_refused(self):
        m = json.loads(kept(packformat.FORMAT)[0].read_text())
        got, errors = toolpacks.validate({**m, "verbz": {}, "later_word": 1, "x-notes": "the maker's own"}, official=m.get("tier") == "official")
        self.assertEqual(errors, [])
        self.assertEqual(got["unread"], ["verbz", "later_word"])
        self.assertNotIn("unread", toolpacks.validate(m, official=m.get("tier") == "official")[0])
        self.assertEqual(packformat.unread("not a manifest"), [])

    # A slip of the hand inside an object is named as one at the top is, by
    # its dotted path, and the manifest is taken or refused as it was.
    SLIPS = {"agent.hooks.promt_fires": True, "agent.modles": True, "agent.signin.flow.code_aftr": True, "install.kering": True,
             "agent.launch.modl_args": False}

    def test_a_key_it_does_not_read_inside_an_object_is_named_by_its_path(self):
        m = json.loads((KEPT / "7" / "harrier.json").read_text())
        self.assertIn("flow", m["agent"]["signin"])
        for path, taken in self.SLIPS.items():
            doc = json.loads(json.dumps(m))
            at = doc
            for part in path.split(".")[:-1]:
                at = at[part]
            at[path.rsplit(".", 1)[1]] = "a slip"
            self.assertEqual(packformat.unread(doc), [path])
            got, errors = toolpacks.validate(doc, official=True)
            if taken:
                self.assertEqual(errors, [], path)
                self.assertEqual(got["unread"], [path])
            else:
                # agent.launch is read whole, so its validator refuses the key, as before.
                self.assertIsNone(got, path)
                self.assertTrue(any("modl_args, which this AerieOS does not read" in e for e in errors), errors)

    def test_a_list_s_item_is_named_by_its_place_and_a_maker_s_own_is_nobody_s_at_any_level(self):
        m = {"name": "hexkit", "install": {"fetch": [{"url": "u"}, {"url": "u", "shaa256": "s"}]}, "verbs": {"dump": {"abuot": ""}},
             "config": [{"name": "a", "kind": "list", "fields": [{"name": "b", "lable": ""}]}],
             "layout": {"env": {"HEXKIT_HOME": ""}}, "agent": {"hooks": {"x-mine": 1}, "x-notes": ""}, "x-top": 1}
        self.assertEqual(packformat.unread(m), ["install.fetch[2].shaa256", "verbs.dump.abuot", "config[1].fields[1].lable"])

    def test_a_validator_holds_an_object_to_the_keys_the_format_says(self):
        self.assertEqual(toolpacks.FLOW_KEYS, frozenset(packformat.keys_of("agent.signin.flow")))
        self.assertEqual(packformat.FETCH_KEYS, frozenset(packformat.keys_of("install.fetch")))
        self.assertEqual(packformat.TOP_KEYS, frozenset(packformat.KEYS))
        self.assertEqual(toolpacks.PACK_AGENT_EVENTS, packformat.keys_of("agent.hooks.events"))
        self.assertEqual(packformat.keys_of("agent.launch.resume.store")[:3], ("own", "at", "find"))
        self.assertEqual(packformat.keys_of("verbs"), (), "a verb's name is the manifest's own")
        # A key the format learns is one its validator takes and its report knows, at once.
        view = {"tmp": "tool-{uid}", "later": "x"}
        self.assertIsNone(agentwords._view(view, []))
        with mock.patch.dict(packformat.KEYS["agent"]["launch"]["view"], {"later": None}):
            self.assertEqual(agentwords._view(view, []), {"tmp": "tool-{uid}"})
            self.assertEqual(packformat.unread({"agent": {"launch": {"view": view}}}), [])
        self.assertEqual(packformat.unread({"agent": {"launch": {"view": view}}}), ["agent.launch.view.later"])


class Going(unittest.TestCase):
    """A key marked as going is still read, and said with what replaces
    it, for a release before any stops reading it: at a manifest's top or
    inside it, and named in the docs where it is marked."""
    MARKED = {"about": "say what it is in label", "agent.model_flag": "say how a model is picked in agent.launch.model_args"}

    def test_a_key_marked_as_going_is_said_and_the_manifest_taken_whole(self):
        m = json.loads((KEPT / "2" / "heron.json").read_text())
        self.assertEqual(packformat.deprecated(m), [], "none is going today")
        self.assertNotIn("going", toolpacks.validate(m)[0])
        with mock.patch.dict(packformat.DEPRECATED, self.MARKED):
            says = {**m, "agent": {**m["agent"], "model_flag": "--model"}}
            self.assertEqual(packformat.deprecated(says), list(self.MARKED.items()))
            self.assertEqual(packformat.deprecated(m), [("about", self.MARKED["about"])])
            self.assertEqual(packformat.deprecated({"agent": "not an object"}), [])
            self.assertEqual(packformat.deprecated("not a manifest"), [])
            got, errors = toolpacks.validate(m)
            self.assertEqual(errors, [])
            self.assertEqual(got["going"], [{"key": "about", "instead": self.MARKED["about"]}])
            self.assertEqual(got["about"], m["about"], "and it is read as ever")

    def test_every_key_marked_is_named_where_the_docs_say_how_one_is_retired(self):
        page = (Path(__file__).resolve().parents[3] / "docs" / "tool-packs.md").read_text()
        said = page.split("**Retiring a key.**", 1)[1].split("\n\n", 2)
        for key in packformat.DEPRECATED:
            self.assertIn(f"`{key}`", said[0] + said[1], key)
        self.assertIn("None is marked today" if not packformat.DEPRECATED else "Marked today", said[0] + said[1])


class Makers(unittest.TestCase):
    """Who a tool is by: a line a card draws, from a
    manifest, an index entry or a shipped row; said wrong it is nobody."""

    def test_a_maker_is_one_line_of_plain_words(self):
        self.assertEqual(packformat.maker_of({"maker": "  Eclipse   Adoptium "}), "Eclipse Adoptium")
        self.assertEqual(packformat.maker_of({"maker": "Kornel Lesi\u0144ski"}), "Kornel Lesi\u0144ski")
        for bad in ("", "x" * 61, "<b>Google</b>", "a\x1b[31m", 7, None, ["Google"], "{name}"):
            self.assertEqual(packformat.maker_of({"maker": bad}), "", repr(bad))
        self.assertEqual(packformat.maker_of("Google"), "")

    def test_credits_name_each_tool_and_who_it_is_by(self):
        got = packformat.credits_of({"credits": [{"name": "ruff", "maker": "Astral"}, {"name": "fd"}, {"maker": "nobody's tool"}, "x", {"name": "<i>"}]})
        self.assertEqual(got, [{"name": "ruff", "maker": "Astral"}, {"name": "fd", "maker": ""}])
        self.assertEqual(len(packformat.credits_of({"credits": [{"name": f"t{i}"} for i in range(40)]})), packformat.CREDITS_MAX)

    def test_a_manifest_and_an_index_entry_carry_them_and_a_wrong_one_is_said(self):
        m = json.loads((KEPT / "1" / "hexkit.json").read_text())
        got, errors = toolpacks.validate({**m, "framework": "2.1", "maker": "Example Labs", "credits": [{"name": "hexdump", "maker": "the util-linux project"}]})
        self.assertEqual((errors, got["maker"], got["credits"]), ([], "Example Labs", [{"name": "hexdump", "maker": "the util-linux project"}]))
        got, errors = toolpacks.validate(m)
        self.assertEqual((errors, got["maker"], got["credits"]), ([], "", []), "a manifest from before the key says nobody, and is as valid")
        self.assertTrue(any("maker is who the tool is by" in e for e in toolpacks.validate({**m, "framework": "2.1", "maker": "<b>x</b>"})[1]))
        self.assertTrue(any("credits lists" in e for e in toolpacks.validate({**m, "framework": "2.1", "credits": [{"maker": "no name"}]})[1]))
        idx, why = catalogindex.parse(json.dumps({"version": 1, "packs": [{**ENTRY, "maker": "Eclipse Adoptium"}, {**ENTRY, "name": "plain"}]}).encode())
        self.assertEqual((why, idx["packs"][0]["maker"], "maker" in idx["packs"][1]), ("", "Eclipse Adoptium", False))

    def test_every_shipped_row_and_agent_names_its_maker(self):
        root = Path(__file__).resolve().parents[3]
        rows = json.loads((root / "config" / "toolchains.json").read_text())["toolchains"]
        self.assertEqual([r["name"] for r in rows if not packformat.maker_of(r)], [])
        for r in rows:
            self.assertEqual(packformat.credits_of(r), r.get("credits") or [], r["name"])
            if r["maker"] == "AerieOS":
                self.assertGreater(len(r.get("credits") or []), 1, f"{r['name']}: a toolchain AerieOS put together credits each maker's tool in it")
        # A coding agent this release carries says who it is by in its
        # pack's manifest, as any entry does.
        import agents
        self.assertEqual([i for i in agents.fixture_ids() if not packformat.maker_of(agents.fixture_manifest(i))], [])


class Framework(unittest.TestCase):
    """The framework's version is two numbers: the
    format, which an install must read to run an entry, and a second for
    what was added that an earlier install leaves out; a manifest says the
    version it is written for, and what it uses is in that version."""

    def test_a_manifest_says_the_version_it_is_written_for_beside_its_format(self):
        self.assertEqual(packformat.framework_of({"format": 2, "framework": "2.1"}), (2, 1))
        self.assertEqual(packformat.framework_of({"format": 2}), (2, 0), "one that says none is its format's first")
        self.assertEqual(packformat.framework_of({}), (1, 0))
        self.assertEqual(packformat.framework_of({"framework": "2.1"}), (2, 1), "written for 2.1 and run by any install that reads format 1")
        for bad in (2.1, 2, "2", "2.x", "v2.1", "", "0.1", ["2.1"]):
            self.assertIsNone(packformat.framework_of({"framework": bad}), repr(bad))
        self.assertEqual(packformat.VERSION, f"{packformat.FORMAT}.{packformat.MINOR}")
        # The second number never resets: 2.2 is followed by 3.2 when the
        # format moves, and what brought it says so under the number it had.
        self.assertIn(packformat.MINOR, [y for _, y in packformat.ADDED], "each second number says what it added")

    def test_what_a_manifest_uses_is_in_the_version_it_says(self):
        m = json.loads((KEPT / "1" / "hexkit.json").read_text())
        _, errors = toolpacks.validate({**m, "maker": "Example Labs"})
        self.assertEqual(errors, ['maker is catalog framework 2.1\'s: the manifest says "framework": "2.1"'])
        self.assertEqual(toolpacks.validate({**m, "maker": "Example Labs", "framework": "2.1"})[1], [])
        self.assertEqual(toolpacks.validate({**m, "maker": "Example Labs", "framework": "3.4"})[1], [], "a later version holds what an earlier one brought")
        self.assertTrue(any("is before the format" in e for e in toolpacks.validate({**m, "format": 2, "framework": "1.0"})[1]))
        self.assertTrue(any('as "2.1"' in e for e in toolpacks.validate({**m, "framework": 2.1})[1]))
        heron = json.loads((KEPT / "2" / "heron.json").read_text())
        self.assertEqual(toolpacks.validate(heron)[1], [])
        del heron["framework"]
        self.assertTrue(any("signin.flow is catalog framework 2.1's" in e for e in toolpacks.validate(heron)[1]))

    def test_an_entry_written_for_a_later_second_number_is_taken_and_says_what_is_left_out(self):
        LATER = f"2.{packformat.MINOR + 1}"          # a second number this build has not reached
        idx, why = catalogindex.parse(json.dumps({"version": 1, "formats": {"2": "0.9.0", "2.1": "0.9.0-dev.5300", "x": "y"},
                                                  "packs": [{**ENTRY, "format": 2, "framework": LATER}, {**ENTRY, "name": "plain"}]}).encode())
        self.assertEqual(why, "")
        self.assertEqual((idx["packs"][0]["framework"], "framework" in idx["packs"][1]), (LATER, False))
        self.assertEqual(idx["formats"], {"2": "0.9.0", "2.1": "0.9.0-dev.5300"}, "the index says the first AerieOS that reads each version")
        self.assertEqual(catalogindex.too_new(idx["packs"][0], idx), "", "its format is one this build reads: it is taken")
        self.assertIn(f"written for catalog framework {LATER}", packformat.ahead(idx["packs"][0]))
        self.assertEqual(packformat.ahead({"framework": packformat.VERSION}), "")

    def test_a_tool_that_cannot_run_from_a_share_says_so_in_one_sentence(self):
        said = "its tools take a lock that a network share refuses"
        self.assertEqual(packformat.local_disk_checked("  its tools take a lock\n that a network share refuses "), (said, []))
        for bad in ("", "short", 7, True, "x" * 400, "a {brace} in the middle of the sentence"):
            self.assertTrue(packformat.local_disk_checked(bad)[1], bad)
        # A pack says it in its install, a shipped row in its source, that
        # row's pack under shipped: each is the framework's 5.3.
        for doc in ({"install": {"local_disk": said}}, {"source": {"local_disk": said}}, {"shipped": {"source": {"local_disk": said}}}):
            self.assertEqual(packformat.uses_of(doc), [((5, 3), "local_disk")], doc)
        self.assertEqual(packformat.uses_of({"install": {"steps": []}, "shipped": {"source": {"kind": "git"}}}), [])
        # A person's own pack: taken with the version that holds it, and
        # told which that is with an earlier one.
        root = Path(__file__).resolve().parent / "packformat" / "5"
        m = json.loads((root / "wren.json").read_text())
        m["install"]["local_disk"] = said
        clean, errors = toolpacks.validate(dict(m, framework="5.3"))
        self.assertEqual(errors, [])
        self.assertEqual(clean.get("local_disk"), said)
        clean, errors = toolpacks.validate(dict(m, framework="5.2"))
        self.assertTrue(any("local_disk is catalog framework 5.3's" in e for e in errors), errors)
        m["install"]["local_disk"] = "no"
        self.assertTrue(any("install.local_disk is one sentence" in e for e in toolpacks.validate(dict(m, framework="5.3"))[1]))

    def test_a_manifest_written_from_a_table_says_the_least_version_that_holds_what_it_uses(self):
        self.assertEqual(packformat.least({"maker": "Google"}), "2.1")
        self.assertEqual(packformat.least({"name": "plain"}), "")
        self.assertEqual(packformat.least({"format": 2}, [((2, 1), "signin.flow")]), "2.1")
        root = Path(__file__).resolve().parents[3]
        for f in sorted((root / "packs").glob("*/*/bbtool.json")):
            m = json.loads(f.read_text())
            # A shipped agent that says how it signs in says who is signed
            # in from a named file, which is 2.2's.
            want = "2.2" if (m.get("agent") or {}).get("signin") else "2.1"
            # ...and a shipped row whose entry holds its downloads is
            # written in pack format 5, which is its first number.
            if packformat.of(m) > 2:
                want = f"{packformat.of(m)}.{want[2:]}"
            # ...and one that cannot run from a network share says so, which
            # is 5.3's.
            if ((m.get("shipped") or {}).get("source") or {}).get("local_disk"):
                want = f"{packformat.of(m)}.3"
            # ...and an agent that says why it is told nothing about the
            # aerie verbs says it in a sentence, which is 5.4's.
            if ((m.get("agent") or {}).get("allow") or {}).get("says"):
                want = f"{packformat.of(m)}.4"
            # ...and one that says where its maker's notes for a version
            # are, or what it is in the one word, says so, which is 5.5's.
            if m.get("notes") or m.get("kind"):
                want = f"{max(packformat.of(m), 5)}.5"
            # ...and an agent whose shell tool says how it runs a command in
            # the background, or that names its own plan tools, says so,
            # which is 7.6's.
            if any(((m.get("agent") or {}).get("hooks") or {}).get(k) is not None for k in ("background", "plan")):
                want = f"{max(packformat.of(m), 7)}.6"
            # ...and one whose resume words name the session's tree says
            # so, which is 7.8's.
            if any("{tree}" in str(w) for w in (((m.get("agent") or {}).get("launch") or {}).get("resume") or {}).get("args") or []):
                want = f"{max(packformat.of(m), 7)}.8"
            # ...and one whose program goes on with a conversation only in
            # the tree it was recorded in says so, which is 7.9's.
            if (((m.get("agent") or {}).get("launch") or {}).get("resume") or {}).get("same_tree"):
                want = f"{max(packformat.of(m), 7)}.9"
            # ...and one that names the folder it reads agent skills from
            # says so, which is 7.11's.
            if (m.get("agent") or {}).get("skills"):
                want = f"{max(packformat.of(m), 7)}.11"
            self.assertEqual(m.get("framework"), want, f"{f.parent.name} names its maker, which is framework 2.1's")
            if want == "2.2":
                self.assertTrue(toolpacks.validate(dict(m, framework="2.1"))[1], f"{f.parent.name}: what it uses is held to the version it says")


class Number(unittest.TestCase):
    def test_a_manifest_past_this_build_is_refused_in_one_sentence(self):
        m = json.loads((KEPT / "1" / "hexkit.json").read_text())
        got, errors = toolpacks.validate(dict(m, format=packformat.FORMAT + 1, agent={"anything": "a later format invents"}))
        self.assertIsNone(got)
        self.assertEqual(len(errors), 1, "never a list of rules written before it")
        self.assertIn(f"written in pack format {packformat.FORMAT + 1}, and this AerieOS reads up to {packformat.FORMAT}", errors[0])
        for bad in (0, "2", True, 2.0, -1):
            self.assertIn("a whole number from 1", toolpacks.validate(dict(m, format=bad))[1][0], bad)

    def test_what_a_manifest_uses_is_the_format_it_says(self):
        m = json.loads((KEPT / "2" / "gemini.json").read_text())
        del m["format"]
        _, errors = toolpacks.validate(m)
        self.assertEqual(errors, ['what its agent says of its own hooks is pack format 2\'s: the manifest says "format": 2'])
        one = json.loads((KEPT / "1" / "kite.json").read_text())
        self.assertEqual(toolpacks.validate(dict(one, format=2))[1], [], "a later number than it needs is still a number this build reads")

    def test_the_sentence_names_the_first_aerieos_that_reads_it_where_the_index_says(self):
        n = packformat.FORMAT + 1
        self.assertEqual(packformat.too_new(packformat.FORMAT), "")
        self.assertEqual(packformat.too_new(n), f"needs a newer AerieOS than this one (it is written in pack format {n}, and this AerieOS reads up to {packformat.FORMAT})")
        self.assertTrue(packformat.too_new(n, "0.10.0").startswith("needs AerieOS 0.10.0 or newer ("))


class Tiers(unittest.TestCase):
    """Who stands behind an entry: Packaged by Aerie,
    Verified and Vetted are what a person reads; the stored words stay."""

    def test_the_index_s_words_are_kept_and_one_not_met_reads_as_vetted(self):
        idx, why = catalogindex.parse(json.dumps({"version": 1, "packs": [dict(ENTRY, name=f"p{i}", tier=t) for i, t in
                                                                           enumerate(("official", "aerie", "verified", "vetted", "platinum", None))]}).encode())
        self.assertEqual(why, "")
        self.assertEqual([p["tier"] for p in idx["packs"]], ["official", "aerie", "verified", "vetted", "vetted", "vetted"])

    def test_what_a_person_reads_for_each(self):
        self.assertEqual([packformat.TIER_WORDS[t] for t in packformat.TIERS], ["Packaged by Aerie", "Packaged by Aerie", "Verified", "Vetted"])
        rows = library.rows({"items": []}, [], {"packs": [dict(ENTRY, name=f"p{i}", tier=t) for i, t in enumerate(("aerie", "verified", "vetted"))]}, {})
        self.assertEqual([(r["tier"], library.TIER_WORDS[r["tier"]]) for r in rows],
                         [("official", "Packaged by Aerie"), ("verified", "Verified"), ("vetted", "Vetted")])

    def test_a_pack_s_agent_is_offered_from_any_signed_tier_and_never_from_an_address(self):
        m, errors = toolpacks.validate(json.loads((KEPT / "1" / "kite.json").read_text()))
        self.assertEqual(errors, [])
        for tier, offered in [(t, True) for t in packformat.TIERS] + [("url", False), ("here", False)]:
            self.assertEqual(bool(toolpacks.offers_agent({"manifest": m, "tier": tier})), offered, tier)


class Kind(unittest.TestCase):
    """What an entry is, in one word that every surface reads."""

    def test_what_a_manifest_carries_decides_and_the_rest_is_its_author_s_word(self):
        self.assertEqual(packformat.kind_of({"agent": {"command": "kite"}}), "agent")
        self.assertEqual(packformat.kind_of({"pack_agent": {"command": "kite"}}), "agent", "as toolpacks.validate keeps one")
        self.assertEqual(packformat.kind_of({"service": {"kind": "router"}}), "service")
        self.assertEqual(packformat.kind_of({"name": "whoami"}, app=True), "app")
        self.assertEqual(packformat.kind_of({"shipped": {"source": {}}}), "toolchain")
        self.assertEqual(packformat.kind_of({"install": {"steps": []}}), "pack")
        self.assertEqual(packformat.kind_of({"install": {"steps": []}, "kind": "toolchain"}), "toolchain")

    def test_an_index_entry_says_the_word_or_what_one_from_before_said(self):
        self.assertEqual([packformat.kind_of(e) for e in ({"kind": "app"}, {"kind": "service"}, {"agent": True}, {"install_rev": 3},
                                                           {"shipped_rev": 2}, {}, {"kind": "agent"}, {"kind": "toolchain"}, {"kind": "zebra"})],
                         ["app", "service", "agent", "agent", "toolchain", "pack", "agent", "toolchain", "pack"])
        self.assertEqual([packformat.packed({"kind": k}) for k in packformat.KINDS], [True, True, True, True, False, False])

    def test_a_word_that_is_not_what_the_manifest_carries_is_refused(self):
        self.assertEqual(packformat.kind_refused({"install": {}}), "")
        self.assertEqual(packformat.kind_refused({"kind": "toolchain"}), "")
        self.assertEqual(packformat.kind_refused({"kind": "agent", "agent": {}}), "")
        self.assertIn("one of agent, toolchain, pack, skills, service, app", packformat.kind_refused({"kind": "plugin"}))
        self.assertIn("carries a coding agent", packformat.kind_refused({"kind": "pack", "agent": {}}))
        self.assertIn("this one carries none", packformat.kind_refused({"kind": "agent"}))
        self.assertIn("carries a Docker app", packformat.kind_refused({"kind": "pack"}, app=True))

    def test_the_validators_hold_it_and_keep_it(self):
        pack = json.loads((KEPT / "5" / "quill.json").read_text())
        clean, errors = toolpacks.validate(pack)
        self.assertEqual((errors, clean["kind"]), ([], "pack"), "one that says none reads as it did")
        said = {**pack, "kind": "toolchain", "framework": f"{packformat.FORMAT}.5"}
        clean, errors = toolpacks.validate(said)
        self.assertEqual((errors, clean["kind"]), ([], "toolchain"))
        _, errors = toolpacks.validate({**pack, "kind": "toolchain"})
        self.assertTrue(any("kind is catalog framework 5.5's" in e for e in errors), errors)
        _, errors = toolpacks.validate({**said, "kind": "agent"})
        self.assertTrue(any("this one carries none" in e for e in errors), errors)
        self.assertIn("carries a Docker app", nasapps.check_app({"name": "x", "kind": "pack"}, "services: {}\n").get("error", ""))


class History(unittest.TestCase):
    """What each version an entry has served changed, kept beside its
    manifest and shown when a person updates."""
    ROWS = [{"on": "2026-12-02", "version": "6.4.3", "was": "6.4.2", "notes": "Three", "url": "https://x.example.org/6.4.3", "after": "b" * 40},
            {"on": "2026-11-20", "version": "6.4.2", "was": "6.4.1", "says": "Two", "after": "a" * 40},
            {"on": "2026-11-01", "version": "6.4.1", "moved": [{"what": "its download", "from": "", "to": "6.4.1"}]}]

    def test_a_history_is_read_cut_down_to_what_this_build_knows(self):
        raw = {"history": [{**self.ROWS[0], "notes": "Three\r\n\x07", "a key from later": 1}, *self.ROWS[1:]]}
        rows, errors = packformat.history_checked(raw)
        self.assertEqual((errors, rows), ([], self.ROWS))
        for bad, why in (({"history": {}}, "the newest entry first"), ({"history": [{"version": "1"}]}, "on is the day"),
                         ({"history": [{"on": "2026-12-02"}]}, "says a version, what moved"),
                         ({"history": [{"on": "2026-12-02", "version": "a b"}]}, "version is a version"),
                         ({"history": [{"on": "2026-12-02", "version": "1", "url": "http://x.example.org"}]}, "url is the https address"),
                         ({"history": [{"on": "2026-12-02", "version": "1", "notes": "x" * (packformat.NOTES_MAX + 1)}]}, "notes is plain text"),
                         ({"history": [{"on": "2026-12-02", "version": "1", "after": "abc"}]}, "after is the full commit"),
                         ({"history": [{"on": "2026-12-02", "version": str(i)} for i in range(packformat.HISTORY_MOST + 1)]}, "at most")):
            rows, errors = packformat.history_checked(bad)
            self.assertEqual(rows, [], "one that reads wrong shows nothing")
            self.assertTrue(any(why in e for e in errors), (why, errors))

    def test_a_history_is_only_added_to_at_its_top(self):
        self.assertEqual(packformat.history_grows(self.ROWS[1:], self.ROWS), "")
        self.assertEqual(packformat.history_grows(self.ROWS, self.ROWS), "")
        self.assertEqual(packformat.history_grows([], self.ROWS), "")
        for now in (self.ROWS[1:], [self.ROWS[0], self.ROWS[2]], [{**self.ROWS[0], "notes": "Otherwise"}, *self.ROWS[1:]], [*reversed(self.ROWS)]):
            self.assertIn("rewrites or drops", packformat.history_grows(self.ROWS, now))
        # The oldest go only past the most it holds.
        full = [{"on": "2026-12-02", "version": str(i)} for i in range(packformat.HISTORY_MOST, 0, -1)]
        self.assertEqual(packformat.history_grows(full, [{"on": "2026-12-03", "version": "99"}, *full[:-1]]), "")
        self.assertIn("rewrites or drops", packformat.history_grows(full, full[:-1]))

    def test_what_is_shown_is_between_what_is_installed_and_what_is_served(self):
        between = lambda **k: [e["version"] for e in packformat.history_between(self.ROWS, **k)]   # noqa: E731
        self.assertEqual(between(served="6.4.3", installed="6.4.1"), ["6.4.3", "6.4.2"])
        self.assertEqual(between(served="6.4.2", installed="6.4.1"), ["6.4.2"], "never an entry newer than what is served")
        self.assertEqual(between(served="6.4.4", installed="6.4.1"), [], "a version served that no entry names shows none")
        self.assertEqual(between(served="6.4.3", installed="6.0.0"), ["6.4.3", "6.4.2", "6.4.1"], "one installed from before it began sees all of it")
        self.assertEqual(between(served="6.4.3", installed="6.4.3"), [])
        # A pack pinned by its commit alone: down to the entry written on the commit kept.
        self.assertEqual(between(kept="a" * 40), ["6.4.3", "6.4.2"])
        self.assertEqual(between(kept="b" * 40), ["6.4.3"])

    def test_where_a_maker_s_notes_are_is_the_entry_s_own_word(self):
        rel = {"url": "https://github.com/kitworks/kit/releases/tag/v{version}", "from": "github-release"}
        self.assertEqual((packformat.notes_refused(rel), packformat.notes_url(rel, "1.5.0")), ("", "https://github.com/kitworks/kit/releases/tag/v1.5.0"))
        self.assertEqual(packformat.notes_url({"url": "https://kit.example.org/changes"}, "1.5.0"), "https://kit.example.org/changes")
        self.assertEqual(packformat.notes_url(rel, ""), "", "an address with a version in it is none without one")
        for bad, why in (("x", "notes is {url, from}"), ({"url": "ftp://x"}, "notes.url is the https address"), ({**rel, "from": "rss"}, "notes.from is one of"),
                         ({"url": "https://kit.example.org/{version}", "from": "github-release"}, "reads the release notes.url names"),
                         ({"url": "https://kit.example.org/changes", "from": "section"}, "notes.file is its https address")):
            self.assertIn(why, packformat.notes_refused(bad))
        pack = json.loads((KEPT / "5" / "quill.json").read_text())
        clean, errors = toolpacks.validate({**pack, "notes": rel, "framework": "5.5"})
        self.assertEqual((errors, clean["notes"]), ([], rel))
        self.assertTrue(any("notes is catalog framework 5.5's" in e for e in toolpacks.validate({**pack, "notes": rel})[1]))
        self.assertTrue(any("notes.from is one of" in e for e in toolpacks.validate({**pack, "notes": {**rel, "from": "rss"}, "framework": "5.5"})[1]))

    def test_notes_are_kept_as_plain_text_within_what_an_entry_holds(self):
        self.assertEqual(packformat.notes_plain("## Changes\r\n<!-- hidden -->\n- <b>Bold</b> thing  \n\n\n\n- Other\n"), "## Changes\n\n- Bold thing\n\n- Other")
        long = "\n".join(f"- line {i} of the notes" for i in range(400))
        cut = packformat.notes_plain(long)
        self.assertLessEqual(len(cut), packformat.NOTES_MAX)
        self.assertTrue(long.startswith(cut) and cut.endswith("of the notes"), "cut at a line's end")
        self.assertEqual(packformat.notes_plain(None), "")

    def test_the_version_an_entry_serves_is_read_wherever_its_kind_keeps_it(self):
        pin = {"source": {"checksum": {"from": "pin", "version": "go1.27.4"}}}
        self.assertEqual(packformat.version_of(pin), "go1.27.4")
        self.assertEqual(packformat.version_of({"shipped": pin}), "go1.27.4")
        self.assertEqual(packformat.version_of({"source": {"kind": "git", "commit": "a" * 40, "tag": "3.50.1"}}), "3.50.1")
        fetch = [{"to": "a", "version": "1.5.20"}, {"to": "b", "version": "1.5.20"}, {"to": "c"}]
        for doc in ({"install": {"fetch": fetch}}, {"fetch": fetch}, {"agent": {"install": {"fetch": fetch}}}):
            self.assertEqual(packformat.version_of(doc), "1.5.20", doc)
        self.assertEqual(packformat.version_of({"install": {"fetch": [*fetch, {"to": "d", "version": "9.0"}]}}), "", "several makers' tools name no one version")
        self.assertEqual(packformat.version_of({"images": {"nginx": "nginx:1.31@sha256:" + "c" * 64}}), "")


class Index(unittest.TestCase):
    def index(self, *packs, **top):
        idx, why = catalogindex.parse(json.dumps({"version": 1, "packs": list(packs), **top}).encode())
        self.assertEqual(why, "")
        return idx

    def test_an_entry_repeats_its_manifest_s_format(self):
        n = packformat.FORMAT + 1
        idx = self.index(ENTRY, dict(ENTRY, name="later", format=n), dict(ENTRY, name="odd", format="3"), formats={str(n): "0.10.0", "x": "y"})
        self.assertEqual([(p["name"], p.get("format")) for p in idx["packs"]], [("jdk", None), ("later", n)], "one whose format is no number is no entry")
        self.assertEqual(idx["formats"], {str(n): "0.10.0"})
        self.assertEqual(catalogindex.too_new(idx["packs"][0], idx), "")
        self.assertTrue(catalogindex.too_new(idx["packs"][1], idx).startswith("needs AerieOS 0.10.0 or newer"))

    def test_the_library_lists_one_past_this_build_with_nothing_to_press(self):
        n = packformat.FORMAT + 1
        idx = self.index(dict(ENTRY, name="now"), dict(ENTRY, name="later", format=n), dict(ENTRY, name="laterapp", kind="app", format=n),
                         formats={str(n): "0.10.0"})
        by = {r["name"]: r for r in library.rows({"items": []}, [], idx, {})}
        self.assertEqual((by["now"]["verb"], by["now"].get("too_new")), ("add", None))
        for name in ("later", "laterapp"):
            self.assertEqual(by[name]["verb"], "", name)
            self.assertTrue(by[name]["too_new"].startswith("needs AerieOS 0.10.0 or newer"), name)

    def test_a_kept_pack_is_not_offered_a_pin_past_this_build(self):
        n = packformat.FORMAT + 1
        node = {"items": [{"name": "otter", "label": "Otter", "installed": "1", "pack": {"tier": "vetted", "url": ENTRY["url"], "commit": "c" * 40}}]}
        row = lambda idx: next(r for r in library.rows(node, [], idx, {}) if r["name"] == "otter")  # noqa: E731
        self.assertTrue(row(self.index(dict(ENTRY, name="otter")))["repin"])
        self.assertIsNone(row(self.index(dict(ENTRY, name="otter", format=n)))["repin"])


class Images(unittest.TestCase):
    """An image a container runs is held as a download is, by the digest of
    what is pulled: name[:tag][@sha256:<64 hex>]."""
    D = "sha256:" + "4f" * 32

    def test_a_reference_is_its_name_its_tag_and_its_digest(self):
        self.assertEqual(packformat.image_parts("nginx:1.31-alpine"), {"name": "nginx", "tag": "1.31-alpine", "digest": ""})
        self.assertEqual(packformat.image_parts(f"ghcr.io/example/web:2@{self.D}"), {"name": "ghcr.io/example/web", "tag": "2", "digest": self.D})
        self.assertEqual(packformat.image_parts(f"web@{self.D}"), {"name": "web", "tag": "", "digest": self.D})
        for bad in ("", None, 7, "web:1@sha256:abc", f"web:1@{self.D}0", f"web:1@{self.D.upper()}", "web: 1", f"web:1@{self.D} x", "web:1:2"):
            self.assertIsNone(packformat.image_parts(bad), repr(bad))
        self.assertEqual(packformat.image_digest(f"web:2@{self.D}"), self.D)
        self.assertEqual(packformat.image_digest("web:2"), "")

    def test_one_with_no_digest_is_held_by_a_tag_that_is_not_latest(self):
        for ok in ("web:2", f"web:2@{self.D}", f"web@{self.D}", f"web:latest@{self.D}"):
            self.assertEqual(packformat.image_refused(ok), "", ok)
        self.assertIn("not pinned", packformat.image_refused("web"))
        self.assertIn("not pinned", packformat.image_refused("web:latest"))
        self.assertIn("no image reference", packformat.image_refused("web:1@sha256:abc"))

    def test_a_person_reads_the_name_and_tag_and_never_the_digest(self):
        self.assertEqual(packformat.image_said(f"ghcr.io/example/web:2@{self.D}"), "ghcr.io/example/web:2")
        self.assertEqual(packformat.image_said("web:2"), "web:2")

    def test_an_entry_s_images_are_each_a_tag_and_a_digest_under_a_plain_name(self):
        ok = {"web": f"ex/web:2@{self.D}", "db": f"postgres:16-alpine@{self.D}"}
        self.assertEqual(packformat.images_checked(ok), (ok, []))
        for bad in ({}, [], {"web": "ex/web:2"}, {"web": f"ex/web@{self.D}"}, {"Web": ok["web"]}, {"web": 7}, {f"k{i}": ok["web"] for i in range(13)}):
            self.assertTrue(packformat.images_checked(bad)[1], repr(bad)[:60])

    def test_the_word_is_pinned_only_when_every_image_has_its_digest(self):
        self.assertEqual(packformat.images_held([f"ex/web:2@{self.D}", f"ex/db:1@{self.D}"]), ("pinned", packformat.IMAGES_SAID))
        word, why = packformat.images_held([f"ex/web:2@{self.D}", "ex/db:1"])
        self.assertEqual(word, "open")
        self.assertIn("ex/db:1 is named by its tag alone", why)
        self.assertEqual(packformat.images_held([])[0], "open")
        service = {"tier": "official", "service": {"kind": "nginx"}, "images": {"nginx": f"nginx:1.31-alpine@{self.D}"}}
        self.assertEqual(packformat.held(service)[0], "pinned", "a deployed thing is held by the images its entry names")
        self.assertEqual(packformat.held({"tier": "official", "service": {"kind": "nginx"}})[0], "open")

    def test_a_compose_file_s_image_lines_are_read_and_written_as_text(self):
        text = (f"# held\nservices:\n  web:\n    image: ex/web:2@{self.D}   # the app\n    environment:\n      NOTE: 'image: ex/web:2'\n"
                f"  db:\n    image: \"ex/db:1\"\n  again:\n    image: ex/web:2@{self.D}\n")
        self.assertEqual(packformat.compose_images(text), [f"ex/web:2@{self.D}", "ex/db:1"], "each once, in the file's order")
        new = "sha256:" + "a0" * 32
        moved = packformat.compose_repinned(text, {f"ex/web:2@{self.D}": f"ex/web:2@{new}", "ex/db:1": f"ex/db:1@{new}"})
        self.assertEqual(moved, text.replace(f"ex/web:2@{self.D}", f"ex/web:2@{new}").replace('"ex/db:1"', f'"ex/db:1@{new}"'),
                         "its comments, its quotes and every other line as they were")
        self.assertIn("NOTE: 'image: ex/web:2'", moved)


class ShownWorking(unittest.TestCase):
    """A toolchain or a tool pack shows itself working (`use`, framework
    7.10): real uses of it, which the walk that proves an entry runs after
    the install, where its verify says only that the tool is there."""

    def setUp(self):
        self.m = json.loads((KEPT / "7" / "wagtail.json").read_text())

    def errors(self, **use):
        m = json.loads(json.dumps(self.m))
        m["use"] = [{**m["use"][0], **use}]
        return toolpacks.validate(m)[1]

    def test_the_kept_manifest_s_uses_are_on_what_validate_returns(self):
        got, errors = toolpacks.validate(self.m)
        self.assertEqual(errors, [])
        self.assertEqual([u["run"] for u in got["use"]],
                         [["wagtail", "run", "main.wt"], ["sh", "-e", "build.sh"], ["{dir}/bin/wagtail-fmt", "--check", "main.wt"]])
        self.assertEqual(got["use"][0], {"about": "Compiles a program and runs it.", "files": {"main.wt": "print(6 * 7)\n"},
                                         "run": ["wagtail", "run", "main.wt"], "expect": {"stdout": "42"}})
        self.assertEqual(got["use"][1]["files"]["src/lib.wt"], "export fn twice(n) { n * 2 }\n")
        self.assertNotIn("expect", got["use"][1])
        self.assertEqual(packformat.unread(self.m), [])

    def test_a_manifest_that_says_use_says_framework_7_10(self):
        self.assertEqual(toolpacks.validate(dict(self.m, framework="7.9"))[1], ['use is catalog framework 7.10\'s: the manifest says "framework": "7.10"'])
        self.assertEqual(packformat.least({"format": 7, "use": []}), "7.10")
        self.assertIn(((7, 10), "use"), packformat.uses_of(self.m))
        self.assertIn((7, 10), packformat.ADDED)
        self.assertEqual(packformat.VERSION, f"{packformat.FORMAT}.{packformat.MINOR}")
        self.assertGreaterEqual(packformat.MINOR, 10)

    def test_use_is_optional_and_a_pack_without_one_keeps_none(self):
        m = {k: v for k, v in self.m.items() if k != "use"}
        got, errors = toolpacks.validate(dict(m, framework="7.5"))
        self.assertEqual(errors, [])
        self.assertNotIn("use", got)

    def test_a_use_that_runs_the_verify_again_is_refused(self):
        said = self.errors(run=["{dir}/bin/wagtail", "--version"])
        self.assertEqual(said, ["use 1: run is the install's verify again: a use shows the tool working, which its verify does not"])
        self.assertEqual(self.errors(run=["{dir}/bin/wagtail", "--version", "--verbose"]), [], "other words are another command")

    def test_run_is_words_and_never_a_line(self):
        for bad in ("wagtail run main.wt", [], [""], ["wagtail", 7], ["w"] * (packformat.USE_WORDS + 1), ["x" * (packformat.USE_WORD_MAX + 1)],
                    ["wagtail", "\x1b[0m"]):
            self.assertTrue(any("run is the words of one command" in e for e in self.errors(run=bad)), repr(bad)[:40])
        self.assertTrue(any("names {dist}" in e for e in self.errors(run=["wagtail", "{dist}/x"])))
        self.assertEqual(self.errors(run=["sh", "-c", "wagtail run main.wt | grep -q 42"]), [], "a shell is a program like another, handed words")
        self.assertEqual(self.errors(run=["wagtail", "eval", "fn main() { print({a: 1}) }"]), [], "braces that are no name of ours")

    def test_files_are_small_and_inside_the_folder(self):
        for bad in ({"/etc/passwd": "x"}, {"../up": "x"}, {"a/../../b": "x"}, {"./a": "x"}, {"a b": "x"}, {"a": 7}, {"a": "\x00"}, ["a"],
                    {f"f{i}": "x" for i in range(packformat.USE_FILES_MOST + 1)}, {"a": "x", "a/b": "y"}):
            self.assertTrue(any("files" in e for e in self.errors(files=bad)), repr(bad)[:40])
        self.assertTrue(any("KB together" in e for e in self.errors(files={"a": "x" * (packformat.USE_FILES_MAX // 2 + 1), "b": "y" * (packformat.USE_FILES_MAX // 2)})))
        self.assertEqual(self.errors(files={".config/wagtail.toml": "[build]\n", "src/main.wt": "print(42)\n"}), [])
        m = json.loads(json.dumps(self.m))
        del m["use"][0]["files"]
        got, errors = toolpacks.validate(m)
        self.assertEqual((errors, got["use"][0]["files"]), ([], {}), "a use may start from nothing")

    def test_about_and_expect_are_held_to_their_shape(self):
        for bad in ("", None, "x" * (packformat.USE_ABOUT_MAX + 1), 7):
            self.assertTrue(any("about says what the use shows" in e for e in self.errors(about=bad)), repr(bad)[:20])
        for bad in ("42", {}, {"stdout": ""}, {"stdout": " 42\n"}, {"stdout": 42}, {"stdout": "x" * (packformat.USE_STDOUT_MAX + 1)}):
            self.assertTrue(any("expect is" in e for e in self.errors(expect=bad)), repr(bad)[:20])
        self.assertEqual(self.errors(expect={"stdout": "line one\nline two"}), [])

    def test_one_to_four_uses(self):
        one = self.m["use"][0]
        for bad in ([], {}, "wagtail run", [one] * (packformat.USE_MOST + 1), [one, "two"]):
            self.assertTrue(any(e.startswith("use lists 1 to 4 uses") for e in toolpacks.validate(dict(self.m, use=bad))[1]), repr(bad)[:30])
        self.assertEqual(toolpacks.validate(dict(self.m, use=[one] * packformat.USE_MOST))[1], [])

    def test_a_coding_agent_and_a_service_carry_none(self):
        agent = json.loads((KEPT / "7" / "linnet.json").read_text())
        said = toolpacks.validate(dict(agent, framework="7.10", use=self.m["use"]))[1]
        self.assertEqual(said, ["use (real uses of the tool, run after its install) is a toolchain's or a tool pack's: "
                                "a coding agent and a service are proven by walks of their own"])

    def test_no_manifest_kept_or_shipped_before_it_is_touched_by_it(self):
        root = Path(__file__).resolve().parents[3]
        for f in [*sorted((root / "packs").glob("*/*/bbtool.json")), *(p for n in range(1, packformat.FORMAT + 1) for p in kept(n))]:
            m = json.loads(f.read_text())
            if "use" not in m:
                self.assertNotIn(((7, 10), "use"), packformat.uses_of(m), str(f))

    def test_the_library_s_row_of_a_kept_pack_carries_its_uses(self):
        got, _ = toolpacks.validate(self.m)
        item = {"name": "wagtail", "label": "Wagtail", "about": "a compiler", "installed": True, "path": "/srv/tc/wagtail",
                "pack": {"url": "https://example.com/w", "commit": "a" * 40, "tier": "vetted", "kind": "toolchain"}}
        plain = dict(item, name="pipit")
        with mock.patch.object(toolpacks, "packs", lambda: {"wagtail": {"manifest": got}, "pipit": {"manifest": {"name": "pipit"}}}):
            rows = {r["name"]: r for r in library.rows({"items": [item, plain], "platform": "linux/amd64"}, [], {"packs": []}, {})}
            self.assertEqual(toolpacks.use_of("nonesuch"), [])
        self.assertEqual(rows["wagtail"]["use"], got["use"])
        self.assertEqual(rows["wagtail"]["path"], "/srv/tc/wagtail", "which a walk puts in {dir}'s place")
        self.assertNotIn("use", rows["pipit"], "a pack that says none has no key for it")


class AppCheck(unittest.TestCase):
    """A Docker app says how to tell it is working (`check`, framework
    7.10): asked by the walk that proves it, on a port that is the app's."""

    def setUp(self):
        self.meta = json.loads((KEPT / "7" / "sanderling.bbapp.json").read_text())
        self.compose = (KEPT / "7" / "sanderling.compose.yml").read_text()

    def seen(self, check, **more):
        return nasapps.check_app({**self.meta, "check": check, **more}, self.compose)

    def test_the_kept_app_s_check_is_kept_as_it_is_asked(self):
        seen = nasapps.check_app(self.meta, self.compose)
        self.assertEqual(seen["check"], {"how": "http", "port": 8047, "path": "/api/health", "status": [200, 401], "within": 90})
        self.assertEqual(self.seen({"how": "http", "port": 8047, "status": [200]})["check"],
                         {"how": "http", "port": 8047, "path": "/", "status": [200], "within": packformat.CHECK_WITHIN})
        self.assertEqual(self.seen({"how": "tcp", "port": 8048})["check"], {"how": "tcp", "port": 8048, "within": 120})
        self.assertEqual(self.seen({"how": "none", "says": "It answers  nothing: it only writes backups."})["check"],
                         {"how": "none", "says": "It answers nothing: it only writes backups."})

    def test_check_is_optional_and_said_in_the_framework_that_brought_it(self):
        plain = {k: v for k, v in self.meta.items() if k != "check"}
        self.assertNotIn("check", nasapps.check_app(dict(plain, framework="7.5"), self.compose))
        self.assertEqual(self.seen(self.meta["check"], framework="7.9"),
                         {"error": 'check is catalog framework 7.10\'s: the manifest says "framework": "7.10"'})
        for n in range(1, packformat.FORMAT + 1):
            for p in apps(n):
                if "check" not in json.loads(p.read_text()):
                    self.assertNotIn("check", nasapps.check_app(json.loads(p.read_text()), p.with_name(p.name.replace(".bbapp.json", ".compose.yml")).read_text()), p.name)

    def test_the_port_is_the_app_s_own_or_one_its_compose_publishes(self):
        self.assertEqual(nasapps.check_ports(self.meta, nasapps.check(self.compose, nasapps.fields_of(self.meta["fields"], []))["services"],
                                             nasapps.fields_of(self.meta["fields"], [])), [8047, 8048])
        self.assertEqual(self.seen({"how": "tcp", "port": 5432})["error"],
                         "check.port 5432 is not a port the app answers on: its own port or one its compose publishes (8047, 8048)")
        services = [{"ports": ["8443:443", "127.0.0.1:9000:9000/udp", "53", "${PORT}:80", "${OTHER}:81"]}]
        self.assertEqual(nasapps.check_ports({"port": 8080}, services), [8080, 8443, 9000])
        self.assertEqual(nasapps.check_ports({"port": 8080}, services, network="host"), [8080], "on the machine's own network it answers on its own port")
        self.assertEqual(nasapps.check_ports({}, []), [])

    def test_an_app_on_the_machine_s_own_network_is_asked_on_its_own_port(self):
        meta = json.loads((KEPT / "4" / "beacon.bbapp.json").read_text())
        compose = (KEPT / "4" / "beacon.compose.yml").read_text()
        self.assertEqual(meta.get("network"), "host")
        meta = dict(meta, framework="4.10")
        port = int(meta["port"])
        self.assertEqual(nasapps.check_app(dict(meta, check={"how": "http", "port": port, "status": [200]}), compose)["check"]["port"], port)
        self.assertIn("is not a port the app answers on", nasapps.check_app(dict(meta, check={"how": "tcp", "port": port + 1}), compose)["error"])

    def test_what_is_asked_is_held_to_its_shape(self):
        for bad, word in ((None, "check says how"), ("http", "check says how"), ({"how": "ping"}, "check says how"), ({"port": 8047}, "check says how"),
                          ({"how": "http", "port": 8047}, "check.status"), ({"how": "http", "port": 8047, "status": []}, "check.status"),
                          ({"how": "http", "port": 8047, "status": [99]}, "check.status"), ({"how": "http", "port": 8047, "status": [600]}, "check.status"),
                          ({"how": "http", "port": 8047, "status": ["200"]}, "check.status"), ({"how": "http", "port": 8047, "status": [200, 200]}, "check.status"),
                          ({"how": "http", "port": 8047, "status": [True]}, "check.status"),
                          ({"how": "http", "port": 8047, "status": [200], "path": "health"}, "check.path"),
                          ({"how": "http", "port": 8047, "status": [200], "path": "/a b"}, "check.path"),
                          ({"how": "http", "port": 8047, "status": [200], "path": "/a\tb"}, "check.path"),
                          ({"how": "http", "port": 8047, "status": [200], "path": "/" + "a" * 200}, "check.path"),
                          ({"how": "http", "port": "8047", "status": [200]}, "check.port"), ({"how": "tcp", "port": 0}, "check.port"),
                          ({"how": "tcp"}, "check.port"), ({"how": "tcp", "port": 8047, "within": 601}, "check.within"),
                          ({"how": "tcp", "port": 8047, "within": 0}, "check.within"), ({"how": "tcp", "port": 8047, "within": "90"}, "check.within"),
                          ({"how": "tcp", "port": 8047, "path": "/"}, "check.path is not a key of a check whose how is tcp"),
                          ({"how": "none", "says": "Nothing to ask.", "port": 8047}, "check.port is not a key of a check whose how is none"),
                          ({"how": "http", "port": 8047, "status": [200], "says": "x"}, "check.says is not a key"),
                          ({"how": "none"}, "check.says"), ({"how": "none", "says": ""}, "check.says"), ({"how": "none", "says": "x" * 201}, "check.says")):
            if bad is None:
                clean, errors = packformat.check_checked(bad, [8047])
                self.assertIsNone(clean)
            else:
                errors = [self.seen(bad).get("error", "")]
            self.assertTrue(errors and errors[0].startswith(word), (bad, errors))
        self.assertEqual(self.seen({"how": "tcp", "port": 8047, "within": 600})["check"]["within"], 600)
        self.assertEqual(self.seen({"how": "http", "port": 8047, "status": [200], "path": "/v1/models?limit=1"})["check"]["path"], "/v1/models?limit=1")

    def test_the_library_s_row_of_a_kept_app_carries_its_check(self):
        check = nasapps.check_app(self.meta, self.compose)["check"]
        rows = library.rows({"items": [], "platform": "linux/amd64"},
                            [{"id": "sanderling", "name": "Sanderling", "what": "x", "port": 8047, "tier": "vetted", "check": check},
                             {"id": "whoami", "name": "whoami", "what": "x", "port": 8089, "tier": "vetted"}], {"packs": []}, {})
        by = {r["name"]: r for r in rows}
        self.assertEqual(by["sanderling"]["check"], check)
        self.assertNotIn("check", by["whoami"])


class Submission(unittest.TestCase):
    """What a new entry of somebody else's carries beyond what a validator
    takes: said for the catalog's check, and read by no install."""

    def test_terms_name_a_license_by_an_https_link(self):
        short = packformat.terms_short
        self.assertEqual(short({"terms": [{"label": "MIT", "url": "https://opensource.org/license/mit"}]}), "")
        self.assertEqual(short({"terms": [{"label": "Notice."}, {"label": "MIT", "url": "https://example.org"}]}, "vetted"), "", "one row with a link is enough")
        for bad in ({}, {"terms": []}, {"terms": [{"label": "MIT"}]}, {"terms": [{"label": "MIT", "url": ""}]}, {"terms": [{"label": "MIT", "url": "http://example.org/mit"}]},
                    {"terms": [{"label": "", "url": "https://example.org/mit"}]}, {"terms": [{"url": "https://example.org/mit"}]},
                    {"terms": [{"label": "MIT", "url": "https://exa mple.org/mit"}]}, {"terms": "MIT"}, "MIT", None):
            for tier in ("", "aerie", "verified", "vetted"):
                self.assertTrue(short(bad, tier).startswith("terms names nothing with an https link"), (bad, tier))
            self.assertEqual(short(bad, "official"), "", "one of AerieOS's own is not held to it")

    def test_a_docker_app_s_license_is_read_the_same_way(self):
        app = json.loads((KEPT / "7" / "sanderling.bbapp.json").read_text())
        self.assertEqual(packformat.terms_of(app), [app["license"]])
        self.assertEqual(packformat.terms_short(app, "vetted", app=True), "")
        self.assertTrue(packformat.terms_short({**app, "license": {"label": "MIT"}}, "vetted", app=True).startswith("license names nothing with an https link"))
        self.assertEqual(packformat.terms_short({"license": [{"label": "MIT", "url": "https://example.org/mit"}]}, app=True), "")

    def test_what_a_new_toolchain_or_tool_pack_must_carry(self):
        m = json.loads((KEPT / "7" / "wagtail.json").read_text())
        self.assertEqual(packformat.submission_gaps(m, "toolchain", "vetted"), [])
        self.assertEqual(packformat.submission_gaps(toolpacks.validate(m)[0], "toolchain", "vetted"), [], "as written or as validate keeps it")
        bare = {k: v for k, v in m.items() if k not in ("use", "terms")}
        bare["install"] = {k: v for k, v in m["install"].items() if k != "verify"}
        for kind in ("toolchain", "pack"):
            gaps = packformat.submission_gaps(bare, kind, "vetted")
            self.assertEqual([g.split(" ")[0] for g in gaps], ["install.verify", "use", "terms"], kind)
        self.assertEqual([g.split(" ")[0] for g in packformat.submission_gaps(bare, "pack", "official")], ["install.verify", "use"])
        self.assertEqual(toolpacks.validate(dict(bare, framework="7.5"))[1], [], "which the validator takes, as it takes every pack from before")

    def test_what_a_new_docker_app_must_carry(self):
        app = json.loads((KEPT / "7" / "sanderling.bbapp.json").read_text())
        self.assertEqual(packformat.submission_gaps(app, "app", "vetted"), [])
        gaps = packformat.submission_gaps({k: v for k, v in app.items() if k not in ("check", "license")}, "app", "vetted")
        self.assertEqual([g.split(" ")[0] for g in gaps], ["check", "license"])

    def test_a_coding_agent_and_a_service_are_held_to_their_terms_alone(self):
        agent = json.loads((KEPT / "7" / "linnet.json").read_text())
        self.assertEqual(packformat.submission_gaps(dict(agent, terms=[{"label": "MIT", "url": "https://example.org/mit"}]), "agent", "vetted"), [])
        self.assertEqual([g.split(" ")[0] for g in packformat.submission_gaps(dict(agent, terms=[]), "agent", "vetted")], ["terms"])
        self.assertEqual([g.split(" ")[0] for g in packformat.submission_gaps(None, "service")], ["terms"])


if __name__ == "__main__":
    unittest.main()
