"""Nothing reaches an ordinary install from the catalog until it is
proven: a pin with no recorded proof is listed only where
dev features are on, marked; every other install takes the entry at its
last proven pin, and an entry with none is not listed. An index that says
nothing of proofs is read as it was."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import packformat  # noqa: E402

NEW, WAS, OLD = "6" * 40, "5" * 40, "4" * 40
PROOF = {"walk": "agent-walk 1", "aerieos": "0.9.0-dev.7400", "at": "2026-12-15"}


def entry(name, commit=NEW, **more):
    return {"name": name, "url": "https://example.org/x", "path": "packs/" + name, "tier": "official",
            "format": packformat.FORMAT, "commit": commit, "sha256": "a" * 64, **more}


def index(*entries, proofs=1):
    return {"version": 1, **({"proofs": proofs} if proofs else {}), "packs": list(entries)}


def pin(commit, fmt=None, **more):
    return {"format": packformat.FORMAT if fmt is None else fmt, "commit": commit, "sha256": "b" * 64, **more}


class Proofs(unittest.TestCase):
    def take(self, idx, dev):
        with mock.patch.object(packformat, "unproven_ok", lambda: dev):
            return {e["name"]: e for e in packformat.taken(idx)}

    def test_an_ordinary_install_lists_what_is_proven_and_nothing_else(self):
        idx = index(entry("proven", proof=PROOF), entry("never"), entry("moved", proven=pin(WAS, proof=PROOF)),
                    entry("older", older=[pin(OLD, packformat.FORMAT - 1, proof=PROOF)]))
        got = self.take(idx, dev=False)
        self.assertEqual(sorted(got), ["moved", "older", "proven"])
        self.assertEqual((got["proven"]["commit"], got["moved"]["commit"], got["older"]["commit"]), (NEW, WAS, OLD))
        self.assertEqual(got["moved"]["sha256"], "b" * 64)
        self.assertEqual(got["moved"]["proof"], PROOF)
        self.assertTrue(all("unproven" not in e and "proven" not in e and "older" not in e for e in got.values()))

    def test_dev_features_list_the_newest_pin_and_say_which_is_not_proven(self):
        idx = index(entry("proven", proof=PROOF), entry("never"), entry("moved", proven=pin(WAS, proof=PROOF)))
        got = self.take(idx, dev=True)
        self.assertEqual({n: e["commit"] for n, e in got.items()}, {"proven": NEW, "never": NEW, "moved": NEW})
        self.assertEqual({n: bool(e.get("unproven")) for n, e in got.items()}, {"proven": False, "never": True, "moved": True})
        self.assertTrue(all("proven" not in e for e in got.values()))

    def test_an_index_that_says_nothing_of_proofs_is_read_as_it_was(self):
        got = self.take(index(entry("never"), entry("moved", proven=pin(WAS, proof=PROOF)), proofs=0), dev=False)
        self.assertEqual({n: (e["commit"], "unproven" in e) for n, e in got.items()}, {"never": (NEW, False), "moved": (NEW, False)})

    def test_a_proof_is_whole_or_it_is_none(self):
        for bad in (None, {}, "yes", {**PROOF, "at": ""}, {k: v for k, v in PROOF.items() if k != "walk"}, {**PROOF, "aerieos": 7400}):
            self.assertFalse(packformat.is_proven(entry("x", proof=bad)), bad)
        self.assertTrue(packformat.is_proven(entry("x", proof=PROOF)))
        # ...and a last proven pin that is not proven, or past the build, is no pin to fall back on.
        self.assertIsNone(packformat.proven_pin(entry("x", proven=pin(WAS))))
        self.assertIsNone(packformat.proven_pin(entry("x", proven=pin(WAS, packformat.FORMAT + 1, proof=PROOF))))
        self.assertEqual(packformat.proven_pin(entry("x", proven=pin(WAS, proof=PROOF)), reads=packformat.FORMAT)["commit"], WAS)

    def test_a_tool_that_reads_an_index_reads_all_of_it(self):
        self.assertTrue(packformat.unproven_ok())


class Moved(unittest.TestCase):
    """A coding agent's proof is of the pin that was walked: the entry
    writer takes it off a pin that moves and leaves the proven pin. Anything
    else was walked when it was added, and its proof goes with its pin."""

    def write(self, was, commit, fmt=None, agent=True, moved_pin=True):
        import catalogentry                                     # noqa: PLC0415
        new = {"format": packformat.FORMAT if fmt is None else fmt, "commit": commit, "sha256": "c" * 64}
        own = {"name": was["name"], **({"agent": True} if agent else {})}
        return catalogentry.entry_with(was, new, own, "official", was["url"], was["path"], moved_pin=moved_pin)[0]

    def test_a_coding_agent_s_moved_pin_says_no_proof_and_the_proven_pin_stands(self):
        was = entry("x", commit=WAS, proof=PROOF, proven=pin(WAS, proof=PROOF))
        got = self.write(was, NEW)
        self.assertNotIn("proof", got)
        self.assertEqual(got["proven"], pin(WAS, proof=PROOF))
        self.assertEqual(got["commit"], NEW)

    def test_a_toolchain_s_moved_pin_takes_its_proof_and_is_the_proven_pin(self):
        was = entry("x", commit=WAS, proof=PROOF, proven=pin(WAS, proof=PROOF))
        got = self.write(was, NEW, agent=False)
        self.assertEqual(got["proof"], {**PROOF, "of": WAS})
        self.assertEqual((got["proven"]["commit"], got["proven"]["proof"]), (NEW, got["proof"]))
        self.assertTrue(packformat.is_proven(got))
        # A recipe a person edited is walked: its proof does not go with it.
        edited = self.write(was, NEW, agent=False, moved_pin=False)
        self.assertNotIn("proof", edited)
        self.assertEqual(edited["proven"], pin(WAS, proof=PROOF))
        # A later move still names the commit that was walked.
        self.assertEqual(self.write(got, "d" * 40, agent=False)["proof"]["of"], WAS)

    def test_an_entry_written_again_at_its_own_pin_keeps_its_proof(self):
        was = entry("x", commit=WAS, proof=PROOF, proven=pin(WAS, proof=PROOF))
        self.assertEqual(self.write(was, WAS)["proof"], PROOF)

    def test_a_pin_kept_as_an_older_one_keeps_its_proof(self):
        was = entry("x", commit=WAS, proof=PROOF)
        was["format"] = packformat.FORMAT - 1
        got = self.write(was, NEW, agent=False)
        self.assertNotIn("proof", got, "a pin in another pack format is walked, whatever it is")
        self.assertEqual(got["older"][0]["proof"], PROOF)
        self.assertTrue(packformat.is_proven(got["older"][0]))


if __name__ == "__main__":
    unittest.main()
