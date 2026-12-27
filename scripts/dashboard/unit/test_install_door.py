"""The installer's door on the server: on a start the medium's Install entry
asked for, the card is the one page, an install is taken from the machine's
own screen alone and never from another site's page, and no first-run door
makes an account meanwhile."""
import ast
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import osinstall  # noqa: E402

SERVER = open(os.path.join(HERE, "..", "server.py"), encoding="utf-8").read()


def lifted():
    """_install_post, off server.py."""
    tree = ast.parse(SERVER)
    lines = SERVER.splitlines()
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Handler")
    meth = next(f for f in cls.body if isinstance(f, ast.FunctionDef) and f.name == "_install_post")
    ns = {}
    exec(compile("class Lifted:\n" + "\n".join(lines[meth.lineno - 1:meth.end_lineno]), "server.py", "exec"), ns)  # noqa: S102 (the repository's own source)
    return ns


class Install:
    """osinstall, as far as the door calls it."""
    at_screen = staticmethod(osinstall.at_screen)

    def __init__(self):
        self.calls = []

    def start(self, disk, sure, features):
        self.calls.append(("start", disk, sure, features))
        return ""

    def restart(self):
        self.calls.append(("restart",))
        return ""


class Door(unittest.TestCase):
    def post(self, path, form, peer="127.0.0.1", headers=None, cross=""):
        ns = lifted()
        inst = ns["osinstall"] = Install()

        class Stand(ns["Lifted"]):
            client_address = (peer, 40000)

            def __init__(self):
                self.path, self.headers, self.pages = path, headers or {}, []

            def _read_form(self):
                return form

            def _post_cross_site(self):
                return cross

            def _install_page(self, error=""):
                self.pages.append(error)
        s = Stand()
        s._install_post()
        return inst.calls, s.pages

    FORM = {"disk": ["/dev/sda"], "sure": ["1"], "feature": ["vmhost", "iommu"]}

    def test_the_machines_own_screen_starts_the_install_it_asked_for(self):
        calls, pages = self.post("/install", self.FORM)
        self.assertEqual(calls, [("start", "/dev/sda", True, ["vmhost", "iommu"])])
        self.assertEqual(pages, [""])
        calls, _ = self.post("/install", {"disk": ["/dev/sda"]})
        self.assertEqual(calls, [("start", "/dev/sda", False, [])], "the loss unticked is passed on as unticked")
        self.assertEqual(self.post("/install/restart", {})[0], [("restart",)])

    def test_a_browser_elsewhere_starts_nothing(self):
        for peer in ("192.168.1.20", "10.0.2.2", ""):
            for path in ("/install", "/install/restart"):
                calls, pages = self.post(path, self.FORM, peer=peer)
                self.assertEqual((calls, pages), ([], [""]), (peer, path))
        calls, _ = self.post("/install", self.FORM, headers={"X-Forwarded-For": "192.168.1.20"})
        self.assertEqual(calls, [], "nor one handed on by something in front of the dashboard")

    def test_another_sites_page_starts_nothing(self):
        calls, pages = self.post("/install", self.FORM, cross="asked for from another site's page")
        self.assertEqual((calls, pages), ([], [""]))

    def test_every_other_first_run_door_answers_with_the_card(self):
        for path in ("/setup", "/setup/move", "/setup/restore", "/setup/restore-pool", "/login", "/login/move", "/install/other"):
            calls, pages = self.post(path, {"username": ["me"], "password": ["a password"], "password2": ["a password"]})
            self.assertEqual((calls, pages), ([], [""]), path)

    def test_the_card_comes_before_any_door_that_makes_an_account(self):
        get = SERVER.index("        if osinstall.asked() and path not in (\"/favicon.ico\", \"/favicon.svg\"):")
        self.assertLess(SERVER.index('if path.startswith("/api/v1/agent/"):'), get, "the machine's own node still reaches its controller")
        self.assertLess(get, SERVER.index("        if not users.all_users() and path not in (\"/favicon.ico\", \"/favicon.svg\", \"/login/move\", \"/login/restore\"):"))
        post = SERVER.index('if osinstall.asked() and self.path.split("?")[0].startswith(("/install", "/setup", "/login")):')
        self.assertLess(post, SERVER.index('        if self.path.split("?")[0] == "/setup":\n            return self._setup_post()'))
        # ...and off the medium the door does not exist: its routes are reached only through that check.
        self.assertEqual(SERVER.count("self._install_post()"), 1)


if __name__ == "__main__":
    unittest.main()
