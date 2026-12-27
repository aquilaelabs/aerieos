"""What an Update is, for the one dialog every Update press opens
(updates.plan): the version on the node and the version served, what it
interrupts there, and what changed between the two, read from the entry's
history at the pin the signed index names. The notes shown are never of a
version newer than the one served, and what a row is decides what its
update interrupts, never how it came."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import updates  # noqa: E402

A, B, C = "a" * 40, "b" * 40, "c" * 40
HISTORY = [{"on": "2026-12-03", "version": "1.6.0", "was": "1.5.0", "notes": "Six.", "url": "https://kit.example.org/notes/1.6.0", "after": B},
           {"on": "2026-12-02", "version": "1.5.0", "was": "1.4.0", "notes": "Five.", "url": "https://kit.example.org/notes/1.5.0", "after": A},
           {"on": "2026-11-01", "version": "1.4.0", "says": "The first."}]
NOTES = {"url": "https://kit.example.org/notes/{version}"}


class Case(unittest.TestCase):
    def setUp(self):
        self.asked, self.sessions, self.kept, self.entries = [], {}, {}, {}
        was = {k: getattr(updates, k) for k in ("history_at", "entry_of", "look", "kept", "notes_of", "running")}
        self.addCleanup(lambda: updates.configure(**was))
        updates.configure(history_at=self.history_at, entry_of=lambda name, official: self.entries.get((name, official)),
                          look=self.look, kept=lambda name: self.kept.get(name), notes_of=lambda row: row.get("_notes"),
                          running=lambda nid, agent: self.sessions.get((nid, agent), []))
        self.history, self.at_pin = list(HISTORY), {"manifest": {"name": "kit", "fetch": [{"to": "dl/kit", "version": "1.6.0"}], "notes": NOTES}}

    def history_at(self, url, commit, sha256, path):
        self.asked.append((url, commit, sha256, path))
        return self.history

    def look(self, url, commit, sha256, path):
        return dict(self.at_pin, commit=commit, icon_bytes=(b"x", "png"))

    def entry(self, name, official, commit=C):
        self.entries[(name, official)] = {"name": name, "url": "https://example.org/cat", "commit": commit, "sha256": "d" * 64, "path": f"packs/{name}"}


class Shipped(Case):
    def test_an_agent_this_release_carries_is_its_pack_and_says_its_sessions(self):
        # Kept here at B (1.5.0), one of AerieOS's own; the node's copy was
        # installed from A (1.4.0). Its history is its official entry's.
        self.kept["codex"] = {"name": "codex", "fetch": [{"to": "dl/codex", "version": "1.5.0"}], "notes": NOTES}
        self.entry("codex", True, commit=B)
        self.history = HISTORY[1:]
        self.sessions[("n1", "codex")] = ["alpha", "beta", "alpha"]
        row = {"kind": "agent", "name": "codex", "label": "ChatGPT", "version": "aaaaaaaa", "latest": "bbbbbbbb", "_notes": NOTES,
               "pack": {"url": "https://github.com/aquilaelabs/aerieos-catalog", "commit": B, "path": "packs/agents/codex", "tier": "official"}}
        p = updates.plan(row, "n1", "workshop-1")
        self.assertEqual((p["key"], p["from"], p["to"], p["node"]), ("agent:codex", "1.4.0", "1.5.0", "workshop-1"))
        self.assertEqual([c["version"] for c in p["changes"]], ["1.5.0"])
        self.assertEqual(p["interrupts"], {"sessions": 3, "projects": ["alpha", "beta"],
                                           "says": "ChatGPT's 3 sessions on workshop-1 end first, and start again from their spaces' rows."})
        self.assertEqual((p["link"], p["more"], p["repin"], p["seen"]), ("https://kit.example.org/notes/1.5.0", False, None, None))
        self.assertEqual(self.asked, [("https://example.org/cat", B, "d" * 64, "packs/codex")], "its official entry's folder, at the index's pin")
        # With none running, nothing is interrupted, and it says so.
        self.sessions.clear()
        self.assertEqual(updates.plan(row, "n1", "workshop-1")["interrupts"]["says"], "No ChatGPT session is running on workshop-1, so nothing is interrupted.")

    def test_nothing_newer_than_what_is_served_is_ever_read_out(self):
        # The catalog's history is ahead of what this node is offered.
        self.entry("go", True)
        row = {"kind": "toolchain", "name": "go", "label": "Go", "version": "1.4.0", "latest": "1.5.0", "_notes": NOTES}
        p = updates.plan(row, "n1", "workshop-1")
        self.assertEqual([c["version"] for c in p["changes"]], ["1.5.0"])
        self.assertEqual(p["link"], "https://kit.example.org/notes/1.5.0")
        # A version served that the history does not name shows the link alone.
        p = updates.plan({**row, "latest": "1.5.1"}, "n1", "workshop-1")
        self.assertEqual((p["changes"], p["link"]), ([], "https://kit.example.org/notes/1.5.1"))

    def test_a_shipped_toolchain_interrupts_nothing_and_a_pin_s_prefix_is_no_other_version(self):
        self.entry("go", True)
        self.history = [{"on": "2026-12-02", "version": "go1.27.4", "was": "go1.27.3", "notes": "Fixes."}, {"on": "2026-11-01", "version": "go1.27.3"}]
        row = {"kind": "toolchain", "name": "go", "label": "Go", "version": "1.27.3", "latest": "go1.27.4"}
        p = updates.plan(row, "n1", "workshop-1")
        self.assertEqual(([c["version"] for c in p["changes"]], p["from"], p["to"]), (["go1.27.4"], "1.27.3", "go1.27.4"))
        self.assertEqual(p["interrupts"], {"sessions": 0, "projects": [],
                                           "says": "Nothing is interrupted: workshop-1 refuses the update while a session or a build runs from its folder."})
        # One whose newer version is known only as newer has no notes to cut to it.
        p = updates.plan({**row, "name": "android:emulator", "latest": "newer"}, "n1", "workshop-1")
        self.assertEqual((p["to"], p["changes"], p["link"]), ("a newer version", [], ""))
        self.assertEqual(self.asked[-1][3], "packs/go", "asked once, for the row that names a version")

    def test_the_machine_s_own_say_what_they_do_to_it(self):
        drv = {"kind": "toolchain", "name": "nvidia-driver", "label": "NVIDIA driver", "version": "550", "latest": "560", "machine": {"managed": True}}
        self.assertIn("takes the card when the machine restarts", updates.plan(drv, "n1", "box")["interrupts"]["says"])
        self.assertEqual(updates.plan({**drv, "name": "nvidia-container-toolkit"}, "n1", "box")["interrupts"]["says"], "Running containers keep running.")
        self.assertEqual(self.asked, [], "no entry of the catalog is theirs")


class Packs(Case):
    ROW = {"kind": "agent", "name": "kit", "label": "Kit", "version": "aaaaaaaa", "latest": "bbbbbbbb",
           "pack": {"url": "https://example.org/cat", "commit": A, "path": "packs/kit", "tier": "vetted"},
           "repin": {"url": "https://example.org/cat", "commit": C, "sha256": "e" * 64, "path": "packs/kit", "tier": "vetted"}}

    def test_a_moved_pin_is_kept_first_and_its_notes_go_down_to_the_commit_kept(self):
        self.kept["kit"] = {"name": "kit", "fetch": [{"to": "dl/kit", "version": "1.4.0"}]}
        self.sessions[("n1", "kit")] = ["alpha"]
        p = updates.plan(self.ROW, "n1", "workshop-1", may_look=True)
        self.assertEqual((p["from"], p["to"]), ("1.4.0", "1.6.0"))
        self.assertEqual([c["version"] for c in p["changes"]], ["1.6.0", "1.5.0"], "down to the entry written on the commit kept here")
        self.assertEqual(p["repin"], {"url": "https://example.org/cat", "commit": C, "sha256": "e" * 64, "path": "packs/kit"})
        self.assertEqual((p["seen"]["commit"], "icon_bytes" in p["seen"]), (C, False))
        self.assertEqual(p["link"], "https://kit.example.org/notes/1.6.0", "where the newer manifest says its maker's notes are")
        self.assertEqual(self.asked, [("https://example.org/cat", C, "e" * 64, "packs/kit")], "the history of the very pin being kept")
        # A coding agent that came as a pack is a coding agent: its sessions are counted.
        self.assertEqual(p["interrupts"]["says"], "Kit's 1 session on workshop-1 ends first, and starts again from its space's row.")
        # What the pack is at the new pin is read out only to whoever may look.
        self.assertIsNone(updates.plan(self.ROW, "n1", "workshop-1")["seen"])

    def test_a_pack_that_names_no_version_is_said_by_its_commits(self):
        self.at_pin = {"manifest": {"name": "kit"}}
        self.history = [{"on": "2026-12-03", "says": "A step no longer needs curl.", "after": A}]
        p = updates.plan({**self.ROW, "kind": "pack"}, "n1", "workshop-1")
        self.assertEqual((p["from"], p["to"]), ("revision aaaaaaaa", "revision cccccccc"))
        self.assertEqual(p["changes"], [{"on": "2026-12-03", "says": "A step no longer needs curl."}])
        self.assertEqual((p["link"], p["interrupts"]["sessions"]), ("", 0))

    def test_a_node_s_copy_behind_the_pack_as_kept_is_said_from_the_history_s_own_chain(self):
        # Kept here at B (1.5.0); the node's copy was installed from A (1.4.0).
        self.kept["kit"] = {"name": "kit", "fetch": [{"to": "dl/kit", "version": "1.5.0"}], "notes": NOTES}
        self.entry("kit", False, commit=B)
        self.history = HISTORY[1:]
        row = {**{k: v for k, v in self.ROW.items() if k != "repin"}, "kind": "pack", "pack": {**self.ROW["pack"], "commit": B},
               "_notes": NOTES}
        p = updates.plan(row, "n1", "workshop-1")
        self.assertEqual((p["from"], p["to"], [c["version"] for c in p["changes"]]), ("1.4.0", "1.5.0", ["1.5.0"]))
        self.assertEqual((p["repin"], p["link"]), (None, "https://kit.example.org/notes/1.5.0"))
        # Kept from a pin the index no longer names: nothing of another pin's history is read.
        self.entry("kit", False, commit=C)
        p = updates.plan(row, "n1", "workshop-1")
        self.assertEqual((p["changes"], p["from"], p["to"]), ([], "revision aaaaaaaa", "1.5.0"))

    def test_a_long_history_is_cut_and_says_so(self):
        self.kept["kit"] = {"name": "kit"}
        self.history = [{"on": "2026-12-01", "version": f"2.{i}.0", "after": f"{i:040x}"} for i in range(20, 0, -1)]
        p = updates.plan(self.ROW, "n1", "workshop-1")
        self.assertEqual((len(p["changes"]), p["more"]), (updates.SHOWN_MOST, True))


class Rows(unittest.TestCase):
    def test_a_shipped_row_keeps_where_its_maker_s_notes_are_for_the_link(self):
        import packformat  # noqa: PLC0415
        import toolchains  # noqa: PLC0415
        rows = {r["name"]: r for r in toolchains.load_toolchains()}
        notes = rows["swift"].get("notes")
        self.assertEqual(packformat.notes_refused(notes), "")
        self.assertEqual(packformat.notes_url(notes, "6.4.3"), "https://github.com/swiftlang/swift/releases/tag/swift-6.4.3-RELEASE")
        self.assertNotIn("notes", rows["dotnet"], "one that names none carries none")


if __name__ == "__main__":
    unittest.main()
