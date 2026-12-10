"""Every route says who it is for. docs/api.md's Called by column is read
off the code that names each route's path (the page's scripts, the command
a session runs, the phone app's contract, the editor, the Windows
companion), with the route record's own word where none of them names it;
a route that is nobody's fails the page's check, which aerie lint runs."""
import importlib.util
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
TOOL = os.path.join(ROOT, "tools", "api-doc.py")
sys.path.insert(0, os.path.join(HERE, ".."))

spec = importlib.util.spec_from_file_location("api_doc_under_test", TOOL)
doc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(doc)

PAGE = {"the page": 'getJSON("/api/git?project=" + p); postJSON("/api/gitignore", {})', "a session's command": 'bbapi.call("/api/v1/bb", body)',
        "the editor": "request(this.base, '/api/status')", "the Windows companion": ""}


class Callers(unittest.TestCase):
    def test_a_path_is_found_where_it_stands_whole(self):
        self.assertEqual(doc.callers_of("/api/git", "prefix", (), PAGE, set()), ["the page"])
        self.assertEqual(doc.callers_of("/api/gitignore", "prefix", (), PAGE, set()), ["the page"])
        self.assertEqual(doc.callers_of("/api/gi", "prefix", (), PAGE, set()), [], "never the start of another path")
        self.assertEqual(doc.callers_of("/api/v1/bb", "exact", (), PAGE, set()), ["a session's command"])

    def test_the_phone_apps_contract_counts_and_the_routes_own_word_too(self):
        app = {"/api/status", "/api/phone/wait"}
        self.assertEqual(doc.callers_of("/api/status", "prefix", (), PAGE, app), ["the phone app", "the editor"])
        self.assertEqual(doc.callers_of("/api/phone", "prefix", (), PAGE, app), ["the phone app"], "a path under a prefix route")
        self.assertEqual(doc.callers_of("/api/phone", "exact", (), PAGE, app), [])
        self.assertEqual(doc.callers_of("/api/pack-icon", "prefix", ("page",), PAGE, set()), ["the page"])
        self.assertEqual(doc.callers_of("/api/of-nobodys", "prefix", ("public",), PAGE, set()), ["a person's own script"])
        self.assertEqual(doc.callers_of("/api/status", "prefix", ("public", "page"), PAGE, app),
                         ["the page", "the phone app", "the editor", "a person's own script"], "in the page's order")

    def test_a_route_nothing_calls_is_gone(self):
        """Every container on the daemon as one read, and the save of the
        operator's own command lists, had no caller in the page, the apps or
        the command, and the page offers neither: the routes and their
        handlers are gone, with the editor only that save reached."""
        with open(os.path.join(ROOT, "scripts", "dashboard", "server.py"), encoding="utf-8") as f:
            server = f.read()
        with open(os.path.join(ROOT, "scripts", "dashboard", "macros.py"), encoding="utf-8") as f:
            macros = f.read()
        text = doc.render()
        for path, handler in (("/api/containers", "_get_containers"), ("/api/custom", "_custom")):
            self.assertNotIn(f'"{path}"', server)
            self.assertNotIn(f"def {handler}(", server)
            self.assertNotIn(f"| `{path}` |", text)
        self.assertNotIn("def custom_edit(", macros)

    def test_no_route_of_this_tree_is_nobodys_and_a_sessions_route_is_one_its_command_names(self):
        text = doc.render()
        rows = [ln for ln in text.splitlines() if ln.startswith(("| GET |", "| POST |"))]
        self.assertGreater(len(rows), 150)
        self.assertEqual([r for r in rows if r.rstrip().endswith(f"| {doc.NOBODY} |")], [])
        import server
        said = {(r.method, r.path): r for r in server.ROUTES if r.how != "door"}
        for r in rows:
            cells = [c.strip() for c in r.split(" | ")]
            method, path = cells[0].lstrip("| "), cells[1].strip("`")
            who = cells[-1].rstrip(" |")
            if said[(method, path)].session:
                self.assertIn("a session's command", who, f"{method} {path} takes a session's token and no command names it")
        for r in server.ROUTES:
            self.assertTrue(set(r.callers) <= set(doc.SAID), r.path)

    def test_a_route_nothing_names_is_said_as_nobodys(self):
        src = "import collections\nRoute = collections.namedtuple('Route', 'method how path handler gate')\n" \
              "ROUTES = (\n    Route('GET', 'exact', '/api/orphan-nobody-calls', '_get_orphan', ('handler', 'seen')),\n)\n" \
              "class Handler:\n    def _get_orphan(self):\n        \"\"\"GET /api/orphan-nobody-calls.\"\"\"\n        return None\n"
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "server.py")
            with open(p, "w") as f:
                f.write(src)
            r = subprocess.run([sys.executable, "-c",
                                "import importlib.util, pathlib, sys\n"
                                "spec = importlib.util.spec_from_file_location('d', sys.argv[1]); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
                                "m.SRC = pathlib.Path(sys.argv[2]); m.OUT = pathlib.Path(sys.argv[2] + '.md'); m.OUT.write_text(m.render())\n"
                                "text = m.render()\n"
                                "print([ln for ln in text.splitlines() if ln.rstrip().endswith('| ' + m.NOBODY + ' |')][0])",
                                TOOL, p], capture_output=True, text=True, check=False)
            self.assertIn("/api/orphan-nobody-calls", r.stdout, r.stderr[-300:])
            self.assertTrue(r.stdout.strip().endswith("| nobody |"))


if __name__ == "__main__":
    unittest.main()
