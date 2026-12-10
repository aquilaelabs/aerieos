"""The node's uninstall ends and removes only the accounts AerieOS made, and
leaves the doors' rules where their units read them when the doors stay.

account_goes is run as the bash it is, its /etc/aerieos pointed at a
scratch directory; the uninstall's order and the folder's removal are read
as text, since they run as root on a real node."""
import getpass
import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.join(HERE, "..", "..", "..", "nodes", "provision-linux.sh")


def core():
    with open(CORE, encoding="utf-8") as f:
        return f.read()


def uninstall():
    src = core()
    a = src.index("cmd_uninstall() {")
    return src[a:src.index("\n}\n", a)]


class AccountGoes(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        src = core()
        a = src.index("account_goes() {")
        self.fn = src[a:src.index("\n}\n", a) + 3].replace("/etc/aerieos", self.d)
        self.me = getpass.getuser()

    def goes(self, user, *, kept=None, made=None):
        for name, names in (("kept-accounts", kept), ("made-accounts", made)):
            p = os.path.join(self.d, name)
            if names is None:
                if os.path.exists(p):
                    os.remove(p)
            else:
                with open(p, "w") as f:
                    f.write("".join(n + "\n" for n in names))
        r = subprocess.run(["bash", "-c", 'say() { echo "$*"; }\n' + self.fn + '\naccount_goes "$1" say', "x", user],
                           capture_output=True, text=True, check=False)
        return r.returncode == 0, r.stdout.strip()

    def test_one_it_made_goes(self):
        self.assertEqual(self.goes(self.me, made=[self.me]), (True, ""))

    def test_one_from_before_any_list_goes_as_it_did(self):
        self.assertEqual(self.goes(self.me), (True, ""))

    def test_one_that_was_here_before_stays_and_is_said(self):
        self.assertEqual(self.goes(self.me, kept=[self.me], made=[self.me]),
                         (False, f"kept {self.me}: it was an account here before AerieOS"))

    def test_one_it_did_not_make_stays_and_is_said(self):
        self.assertEqual(self.goes(self.me, made=["bbu-other"]), (False, f"kept {self.me}: AerieOS did not make it"))

    def test_root_and_nobody_there_never_go(self):
        self.assertFalse(self.goes("root")[0])
        self.assertFalse(self.goes("no-such-account-here")[0])


class Uninstall(unittest.TestCase):
    def test_no_process_is_ended_before_the_account_is_known_to_go(self):
        # Pkill -u ran before the kept-accounts check, so the person's
        # own account, and the shell running the uninstall, could be killed.
        text = uninstall()
        for sig in ("pkill -TERM -u", "pkill -KILL -u"):
            at = text.index(sig)
            loop = text.rfind("for u in", 0, at)
            self.assertIn("account_goes", text[loop:at], sig)
        self.assertEqual(text.count("account_goes"), 3)

    def test_the_doors_rules_stay_when_the_doors_do(self):
        # Without --doors the door-22 and hosting-fw units stay and
        # read their rules from /etc/aerieos at boot, which went whole.
        text = uninstall()
        a = text.index("keep_door=()")
        block = text[a:text.index("/usr/local/sbin/aerie-sandbox", a)]
        self.assertIn('if [ "$doors" != 1 ]', block)
        self.assertIn("door-22.nft hosting-fw.nft", block)
        self.assertIn('"${keep_door[@]}"', block)
        self.assertNotIn("rm -rf /etc/aerieos /etc/aerieos", text)


class RichRules(unittest.TestCase):
    """On a machine firewalld filters, a provision and an uninstall take out
    the session port's rules this script wrote and no other rich rule that
    names a port beginning 768: run as the bash it is, against a stand-in
    firewall-cmd that lists rules and records what it is told to remove."""
    OURS = ['rule family="ipv4" source address="192.168.1.5" port port="7684" protocol="tcp" accept',
            'rule family="ipv6" source address="fd00::5" port port="7681" protocol="tcp" accept']
    THEIRS = ['rule family="ipv4" source address="10.0.0.0/8" port port="7680" protocol="tcp" accept',
              'rule family="ipv4" source address="192.168.1.9" port port="7680" protocol="tcp" accept',
              'rule family="ipv4" port port="7684" protocol="tcp" accept',
              'rule family="ipv4" source address="192.168.1.5" port port="7684" protocol="udp" accept',
              'rule family="ipv4" source address="192.168.1.5" port port="7684" protocol="tcp" log prefix="x" accept',
              'rule family="ipv4" source address="192.168.1.5" port port="17684" protocol="tcp" accept',
              'rule family="ipv4" source address="192.168.1.5" forward-port port="7684" protocol="tcp" to-port="22"']

    def copies(self):
        src = core()
        out, at = [], 0
        while True:
            a = src.find("session_rich_rules_gone() {", at)
            if a < 0:
                return out
            at = src.index("\n}\n", a) + 3
            out.append(src[a:at])

    def test_only_the_rules_this_script_wrote_go(self):
        fns = self.copies()
        self.assertEqual(len(fns), 2, "the provisioner's and bb-sandbox's, which is a file of its own on a node")
        self.assertEqual(fns[0], fns[1])
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        with open(os.path.join(d, "rules"), "w", encoding="utf-8") as f:
            f.write("\n".join(self.THEIRS[:3] + self.OURS + self.THEIRS[3:]) + "\n")
        fake = os.path.join(d, "firewall-cmd")
        with open(fake, "w", encoding="utf-8") as f:
            f.write('#!/bin/sh\ncase "$*" in *--list-rich-rules*) cat "$D/rules" ;; '
                    '*) printf \'%s\\n\' "$*" >> "$D/asked" ;; esac\n')
        os.chmod(fake, 0o755)
        r = subprocess.run(["bash", "-c", "set -euo pipefail\n" + fns[0] + "session_rich_rules_gone; echo done"],
                           capture_output=True, text=True, timeout=30, check=False,
                           env={**os.environ, "PATH": d + os.pathsep + os.environ.get("PATH", ""), "D": d})
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "done"), r.stderr)
        with open(os.path.join(d, "asked"), encoding="utf-8") as f:
            asked = f.read().splitlines()
        self.assertEqual(asked, [f"--permanent --remove-rich-rule={x}" for x in self.OURS])

    def test_a_machine_with_none_of_them_is_left_as_it_is(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        fake = os.path.join(d, "firewall-cmd")
        with open(fake, "w", encoding="utf-8") as f:
            f.write('#!/bin/sh\ncase "$*" in *--list-rich-rules*) exit 0 ;; *) touch "$D/asked" ;; esac\n')
        os.chmod(fake, 0o755)
        r = subprocess.run(["bash", "-c", "set -euo pipefail\n" + self.copies()[0] + "session_rich_rules_gone; echo done"],
                           capture_output=True, text=True, timeout=30, check=False,
                           env={**os.environ, "PATH": d + os.pathsep + os.environ.get("PATH", ""), "D": d})
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "done"), "no rule to take out is not a failure under set -e")
        self.assertFalse(os.path.exists(os.path.join(d, "asked")))

    def test_both_branches_call_it_and_none_matches_by_the_port_alone(self):
        src = core()
        self.assertNotIn("grep -F 'port=\"768'", src)
        self.assertEqual(src.count("        session_rich_rules_gone\n"), 2)
        self.assertIn("session_rich_rules_gone", uninstall())


if __name__ == "__main__":
    unittest.main()
