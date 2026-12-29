"""Signing in to the other coding agents on a node: what the
node reads back about each account (login-list.py), the record the
controller keeps per agent (claudegrant.py), and the device flows' links
and codes as the job's log carries them (signin.py). Against files and logs
shaped as Codex CLI 0.163.0 and Copilot CLI 1.0.102 leave them; never a
real account."""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

# The coding agents' packs a child process is handed: none comes with AerieOS.
FIXTURES = {"AERIE_TEST_AGENT_PACKS": os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "test", "agent-packs"))}

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import claudegrant  # noqa: E402
import signin  # noqa: E402

LIST = os.path.join(HERE, "..", "..", "lib", "login-list.py")
FLOW = os.path.join(HERE, "..", "..", "lib", "login-flow.py")
PROBES = os.path.join(HERE, "..", "..", "lib", "doctor-probes.py")


def jwt(claims):
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")  # noqa: E731
    return f"{enc({'alg': 'none'})}.{enc(claims)}.sig"


class Listed(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.home = os.path.join(self.root, "u_0123abcd")
        os.makedirs(self.home)

    def put(self, rel, d):
        p = os.path.join(self.home, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            json.dump(d, f)

    def listed(self):
        p = subprocess.run([sys.executable, "-I", LIST], env={"AERIE_USERS_DIR": self.root, "PATH": os.environ["PATH"], **FIXTURES},
                           capture_output=True, text=True, check=True)
        return json.loads(p.stdout)[0]

    def sign_out(self, agent):
        """The sign-out as `aerie login --out --agent` runs it: the one
        driver, from what the agent's row says."""
        p = subprocess.run([sys.executable, FLOW, "out", agent], env={"HOME": self.home, "PATH": os.environ["PATH"], "AERIE_NODE": "node one", **FIXTURES},
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return p.stdout

    def test_nobody_signed_in_lists_no_agent(self):
        self.assertEqual(self.listed()["agents"], {})

    def test_codex_names_the_chatgpt_account_and_plan_from_the_id_token(self):
        self.put(".codex/auth.json", {"tokens": {"id_token": jwt({
            "email": "me@example.invalid", "https://api.openai.com/auth": {"chatgpt_plan_type": "plus"}}),
            "access_token": "never-read"}})
        self.assertEqual(self.listed()["agents"]["codex"], {"email": "me@example.invalid", "plan": "plus"})

    def test_codex_with_an_api_key_says_so_and_not_the_key(self):
        self.put(".codex/auth.json", {"OPENAI_API_KEY": "sk-not-real"})
        got = self.listed()["agents"]["codex"]
        self.assertEqual(got, {"email": "an OpenAI API key", "plan": "API"})
        self.assertNotIn("sk-", json.dumps(got))

    def test_copilot_names_the_github_login(self):
        self.put(".copilot/config.json", {"lastLoggedInUser": {"host": "https://github.com", "login": "octo"}})
        self.assertEqual(self.listed()["agents"]["copilot"], {"email": "octo", "plan": ""})

    def test_grok_names_the_email_its_token_carries_and_never_the_token(self):
        claims = base64.urlsafe_b64encode(json.dumps({"email": "me@example.invalid"}).encode()).decode().rstrip("=")
        self.put(".grok/auth.json", {"session": {"access_token": f"eyJhbGciOiJub25lIn0.{claims}.sig"}})
        got = self.listed()["agents"]["grok"]
        self.assertEqual(got, {"email": "me@example.invalid", "plan": ""})
        self.assertNotIn("eyJ", json.dumps(got))

    def test_grok_signed_in_with_no_email_in_reach_says_its_account(self):
        self.put(".grok/auth.json", {"token": "opaque"})
        self.assertEqual(self.listed()["agents"]["grok"], {"email": "an xAI account", "plan": ""})

    def test_the_first_agent_is_listed_as_every_agent_is_and_its_address_stays_beside(self):
        # Under agents like the rest, and the row's own address as well, which
        # a controller from before it was one of them reads.
        self.put(".claude.json", {"oauthAccount": {"emailAddress": "me@example.invalid"}})
        self.assertEqual(self.listed()["email"], "", "a name left behind by a sign-out is not a sign-in")
        self.put(".claude/.credentials.json", {"claudeAiOauth": {"accessToken": "never-read"}})
        got = self.listed()
        self.assertEqual((got["email"], got["agents"]), ("me@example.invalid", {"claude": {"email": "me@example.invalid", "plan": ""}}))

    def test_a_file_that_does_not_read_is_unread_never_a_sign_out(self):
        for agent, rel in (("codex", ".codex/auth.json"), ("claude", ".claude.json")):
            p = os.path.join(self.home, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as f:
                f.write("{half a file")
            if agent == "claude":
                self.put(".claude/.credentials.json", {"claudeAiOauth": {"accessToken": "never-read"}})
            got = self.listed()["agents"]
            self.assertIn("error", got.get(agent, {}), agent)

    def test_copilot_s_managed_header_is_read_past_and_kept(self):
        # 1.0.103 opens its config with comment lines.
        head = "// User settings belong in settings.json.\n// This file is managed automatically.\n"
        p = os.path.join(self.home, ".copilot", "config.json")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(head + json.dumps({"lastLoggedInUser": {"login": "octo"}, "theme": "dark"}))
        self.assertEqual(self.listed()["agents"]["copilot"], {"email": "octo", "plan": ""})
        self.sign_out("copilot")
        with open(p) as f:
            got = f.read()
        self.assertTrue(got.startswith(head))
        self.assertEqual(json.loads(got[len(head):]), {"theme": "dark"})

    def test_forgetting_copilot_keeps_the_rest_of_its_config(self):
        self.put(".copilot/config.json", {"lastLoggedInUser": {"login": "octo"}, "loggedInUsers": [{"login": "octo"}],
                                          "copilotTokens": {"x": "y"}, "theme": "dark"})
        self.sign_out("copilot")
        with open(os.path.join(self.home, ".copilot", "config.json")) as f:
            self.assertEqual(json.load(f), {"theme": "dark"})
        self.assertNotIn("copilot", self.listed()["agents"])


    def test_forgetting_copilot_behind_a_seal_that_is_not_open_takes_the_link(self):
        """Where sign-ins are sealed its config is a link to the opened copy,
        and with none open there is nothing to take the sign-in out of: the
        link stayed, read as a sign-in waiting to be opened, and the page
        went on saying signed in after a sign-out that said it had worked."""
        link = os.path.join(self.home, ".copilot", "config.json")
        os.makedirs(os.path.dirname(link), exist_ok=True)
        os.symlink("/run/bb-tokens/u_0123abcd/copilot.json.not-open-here", link)
        self.assertIn("signed out of", self.sign_out("copilot"))
        self.assertFalse(os.path.lexists(link))
        # A link of the person's own to somewhere else is not ours to take.
        os.symlink(os.path.join(self.home, "nowhere.json"), link)
        self.sign_out("copilot")
        self.assertTrue(os.path.islink(link))


class Doctor(unittest.TestCase):
    """aerie doctor's line for each other agent reads the same files the list
    does, so it and the Installed page never disagree."""
    setUp, put = Listed.setUp, Listed.put

    def signed(self, agent):
        return subprocess.run([sys.executable, PROBES, "signed", agent],
                              env={"HOME": self.home, "PATH": os.environ["PATH"], **FIXTURES}, capture_output=True, text=True)

    def test_doctor_names_each_agent_s_account(self):
        self.put(".codex/auth.json", {"tokens": {"id_token": jwt({"email": "me@example.invalid"})}})
        self.put(".copilot/config.json", {"lastLoggedInUser": {"login": "octo"}})
        self.assertEqual((self.signed("codex").returncode, self.signed("codex").stdout), (0, " (me@example.invalid)"))
        self.assertEqual((self.signed("copilot").returncode, self.signed("copilot").stdout), (0, " (octo)"))

    def test_doctor_says_none_when_an_agent_is_not_signed_in(self):
        self.assertEqual(self.signed("codex").returncode, 1)
        self.assertEqual(self.signed("copilot").returncode, 1)


class Record(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)

    def test_each_agent_s_sign_in_is_its_own_record(self):
        claudegrant.report(self.home, "n1", "me@anthropic.invalid", "max")
        claudegrant.report(self.home, "n1", "me@openai.invalid", "plus", agent="codex")
        self.assertEqual(claudegrant.on(self.home, "n1")["email"], "me@anthropic.invalid")
        self.assertEqual(claudegrant.on(self.home, "n1", "codex")["email"], "me@openai.invalid")
        self.assertEqual(claudegrant.on(self.home, "n1", "copilot"), {})
        claudegrant.report(self.home, "n1", "", signed_in=False, agent="codex")
        self.assertEqual(claudegrant.on(self.home, "n1", "codex"), {})
        self.assertEqual(claudegrant.on(self.home, "n1")["email"], "me@anthropic.invalid")

    def test_every_agent_s_accounts_are_named_for_people_and_profile(self):
        # People and Profile read each agent's, not Claude's alone.
        self.assertEqual(claudegrant.emails_of(self.home), {})
        claudegrant.report(self.home, "n1", "me@openai.invalid", "plus", agent="codex")
        claudegrant.report(self.home, "n2", "octo", "", agent="copilot")
        self.assertEqual(claudegrant.emails_of(self.home), {"codex": "me@openai.invalid", "copilot": "octo"})
        claudegrant.report(self.home, "n1", "me@anthropic.invalid", "max")
        self.assertEqual(claudegrant.emails_of(self.home)["claude"], "me@anthropic.invalid")

    def test_claude_s_record_is_where_it_always_was(self):
        claudegrant.report(self.home, "n1", "me@anthropic.invalid")
        self.assertTrue(os.path.exists(os.path.join(self.home, ".claude", ".bb-grant.json")))


class Flows(unittest.TestCase):
    class Nodes:
        def __init__(self, log, state="running"):
            self.j = {"log": log, "state": state}

        def job(self, jid):
            return self.j

    def flow(self, agent, log, state="running"):
        return signin.NodeFlow(self.Nodes(log, state), "n1", "j_1", "box", uid="u_0123abcd", agent=agent).state()

    def test_a_flow_that_ended_signed_in_is_its_rows_for_a_moment_and_no_longer(self):
        """Kept for good, it held the row on 'reading the account' with no
        button for a sign-in the program then refused, or one taken off in a
        terminal, until the controller was restarted."""
        nodes = self.Nodes("signed in\n", "succeeded")
        nodes.j["ended"] = int(signin.time.time()) - 5
        f = signin.NodeFlow(nodes, "n1", "j_1", "box", uid="u_0123abcd", agent="codex")
        with signin._lock:
            signin._flows["u_0123abcd"] = f
        self.addCleanup(signin._flows.pop, "u_0123abcd", None)
        st = signin.state("u_0123abcd")
        self.assertTrue(st["done"] and st["ok"] and st["node"] == "n1", st)
        f.seen_done -= signin.READING_S
        self.assertEqual(signin.state("u_0123abcd"), {"running": False})
        self.assertNotIn("u_0123abcd", signin._flows)
        # One that failed stays, with why and Try again.
        bad = self.Nodes("it did not take\n", "failed")
        bad.j["ended"] = 1
        with signin._lock:
            signin._flows["u_0123abcd"] = signin.NodeFlow(bad, "n1", "j_2", "box", uid="u_0123abcd", agent="codex")
        self.assertEqual(signin.state("u_0123abcd")["error"], "it did not take")

    def test_a_device_flow_shows_its_link_and_code_from_the_drivers_lines(self):
        for agent, url in (("codex", "https://auth.openai.com/codex/device"), ("copilot", "https://github.com/login/device")):
            st = self.flow(agent, f"[aerieos] open this link to sign in: {url}\r\n[aerieos] then enter this code there: ABCD-1234\r\n")
            self.assertEqual((st["url"], st["code"], st["waiting"], st["agent"]), (url, "ABCD-1234", False, agent))

    def test_claude_s_flow_still_waits_for_a_pasted_code(self):
        st = self.flow("claude", "[aerieos] open this link to sign in: https://claude.com/cai/oauth/authorize?code=true&state=abc\n"
                                 "[aerieos] Paste code: the one that page gives you once you have signed in there\n")
        self.assertTrue(st["waiting"])
        self.assertEqual(st["code"], "")

    URL = ("https://claude.com/cai/oauth/authorize?code=true&client_id=9d1c250a&response_type=code"
           "&redirect_uri=https%3A%2F%2Fplatform.claude.com%2Foauth%2Fcode%2Fcallback&scope=org%3Acreate_api_key"
           "+user%3Aprofile&code_challenge=1Hwngyh1Ihh80Q&code_challenge_method=S256&state=XPQEcWJxK6HQ")

    def test_the_link_is_the_drivers_line_and_never_the_programs_screen(self):
        # The driver on the node reads the program's screen and says the
        # link whole on one line; a screen in the log is not taken as one.
        st = self.flow("claude", "[aerieos] open this link to sign in: " + self.URL + "\r\n")
        self.assertEqual(st["url"], self.URL)
        st = self.flow("claude", "Use the url below to sign in\n\n" + self.URL + "\n\nPaste code here if prompted > ")
        self.assertEqual(st["url"], "")

    def test_a_failed_claude_flow_never_gives_its_link_as_why(self):
        st = self.flow("claude", "[aerieos] open this link to sign in: " + self.URL + "\n", "failed")
        self.assertNotIn("state=", st["error"])
        self.assertEqual(st["error"], "the sign-in did not finish")

    def test_a_failed_device_flow_says_why_in_its_own_words(self):
        st = self.flow("codex", "https://auth.openai.com/codex/device\nError: device auth timed out after 15 minutes\n", "failed")
        self.assertEqual(st["error"], "Error: device auth timed out after 15 minutes")


if __name__ == "__main__":
    unittest.main()
