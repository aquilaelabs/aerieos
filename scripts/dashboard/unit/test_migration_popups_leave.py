"""Migration 0060: a page's pop-ups leave every account's history, and an
answer, a job's end and each line the controller itself wrote stay, the
earlier upgrades' among them word for word as they wrote them."""
import importlib.util
import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path

HERE = Path(os.path.dirname(os.path.abspath(__file__)))
FOLDER = HERE.parent / "statemigrations"
_spec = importlib.util.spec_from_file_location("m0060", FOLDER / "0060_popups_leave_the_history.py")
m0060 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m0060)


class PopupsLeave(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.state, True)
        (self.state / "notices").mkdir()

    def put(self, uid, rows):
        (self.state / "notices" / f"{uid}.json").write_text(json.dumps(rows), encoding="utf-8")

    def got(self, uid):
        return [r["text"] for r in json.loads((self.state / "notices" / f"{uid}.json").read_text(encoding="utf-8"))]

    def test_popups_go_and_the_rest_stays_in_its_order(self):
        self.put("u_0000000a", [
            {"id": "n1", "kind": "said", "level": "info", "text": "Copied"},
            {"id": "n2", "kind": "job", "level": "bad", "text": "install rust on atlas: failed", "job": "j_1"},
            {"id": "n3", "kind": "said", "level": "bad", "text": "type the new name first"},
            {"id": "n4", "kind": "said", "level": "warn", "text": "sam took db's Console in web from you"},
            {"id": "n5", "kind": "ask", "level": "info", "text": "Approved: root on atlas"},
            {"id": "n6", "kind": "said", "level": "info", "text": "v1.2 of web is complete: every file it must carry is on it (4), and it is published"}])
        m0060.run({"state": str(self.state)})
        want = ["install rust on atlas: failed", "sam took db's Console in web from you", "Approved: root on atlas",
                "v1.2 of web is complete: every file it must carry is on it (4), and it is published"]
        self.assertEqual(self.got("u_0000000a"), want)
        m0060.run({"state": str(self.state)})
        self.assertEqual(self.got("u_0000000a"), want)

    def test_every_line_an_earlier_upgrade_wrote_is_known(self):
        """Read out of the migrations' own source, its strings joined as python joins them."""
        writers = [p for p in sorted(FOLDER.glob("00*.py")) if '"notices"' in p.read_text(encoding="utf-8") and p.name < "0060"]
        self.assertGreaterEqual(len(writers), 7)
        for p in writers:
            src = re.sub(r'"\s*\n?\s*f?"', "", p.read_text(encoding="utf-8")).replace('" + MAC_SAID + "', "A Mac is no longer a node").replace(
                '" + HELD_SAID + "', "from the copy an earlier release installed")
            self.assertTrue(any(w in src for w in m0060.OWN), p.name)

    def test_a_file_that_cannot_be_read_and_no_folder_at_all(self):
        f = self.state / "notices" / "u_0000000b.json"
        f.write_text("{half", encoding="utf-8")
        m0060.run({"state": str(self.state)})
        self.assertEqual(f.read_text(encoding="utf-8"), "{half")
        shutil.rmtree(self.state / "notices")
        m0060.run({"state": str(self.state)})


if __name__ == "__main__":
    unittest.main()
