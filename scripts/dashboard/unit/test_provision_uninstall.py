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


def fn_of(src, name):
    a = src.index(name + "() {")
    return src[a:src.index("\n}\n", a) + 3]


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


class Whose(unittest.TestCase):
    def test_every_account_it_made_is_asked_about_once(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        src = core()
        a = src.index("uninstall_accounts() {")
        fn = src[a:src.index("\n}\n", a) + 3].replace("/etc/aerieos", d)
        ask = lambda *names: subprocess.run(["bash", "-c", "set -euo pipefail\n" + fn + '\nuninstall_accounts "$@"', "x", *names],  # noqa: E731
                                            capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(ask("builder", "bb"), ["builder", "bb"], "a machine from before any list")
        with open(os.path.join(d, "made-accounts"), "w") as f:
            f.write("bb\nbbsession\n")
        self.assertEqual(ask("builder", "bb"), ["builder", "bb", "bbsession"], "the one an earlier enrollment made")
        self.assertEqual(ask("", "bb"), ["bb", "bbsession"], "a node with no session account")


class Uninstall(unittest.TestCase):
    def test_no_process_is_ended_before_the_account_is_known_to_go(self):
        # Pkill -u ran before the kept-accounts check, so the person's
        # own account, and the shell running the uninstall, could be killed.
        text = uninstall()
        for sig in ("account_kill TERM", "account_kill KILL"):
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


class ContainersAreNotTheAccounts(unittest.TestCase):
    """A container's processes that carry an account's number are not the
    account's: run as the bash it is, /proc and the account tools standing in."""
    ID = "e9538a9ee2250eef54110d356c7c84b27423a3361e4811db229a471950216f09"

    def sh(self, fn, call, tools):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        for pid, cg in {"11": "0::/aerieos.slice/aerieos-agent.service", "12": f"0::/aerieos.slice/docker-{self.ID}.scope",
                        "13": f"0::/docker/{self.ID}", "14": f"0::/user.slice/user-99.slice/user@99.service/libpod-{self.ID}.scope",
                        "15": f"0::/user.slice/user-1000.slice/user@1000.service/libpod-{self.ID}.scope"}.items():
            os.makedirs(os.path.join(d, pid))
            with open(os.path.join(d, pid, "cgroup"), "w") as f:
                f.write(cg + "\n")
        r = subprocess.run(["bash", "-c", "set -euo pipefail\n" + tools + fn_of(core(), fn).replace("/proc/", d + "/") + call],
                           capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return r.stdout.splitlines()

    def test_a_containers_processes_are_left_running(self):
        tools = 'id() { echo 99; }\npgrep() { printf "%s\\n" 11 12 13 14 15 16; }\nkill() { echo "$*"; }\n'
        self.assertEqual(self.sh("account_kill", "account_kill TERM bbsession", tools), ["-TERM 11", "-TERM 14"],
                         "the agent's and a container of its own; not Docker's, another account's, or one already gone")

    def test_the_account_goes_though_a_container_has_its_number(self):
        tools = ('getent() { echo "bbsession:x:99:99::/home/bbsession:/bin/bash"; }\nid() { echo 99; }\n'
                 'userdel() { echo "$*" >&3; [ "$1" = -f ]; }\nexec 3>&1\n')
        self.assertEqual(self.sh("account_del", "account_del bbsession", tools), ["-r bbsession", "-f -r bbsession"])

    def test_the_nginx_container_is_found_by_its_project(self):
        # -q has docker print ids alone whatever --format says, so no line named a project.
        text = uninstall()
        line = next(ln for ln in text.splitlines() if "/^nginx-/" in ln)
        self.assertIn("docker ps -a --filter", line)
        self.assertNotIn("q --filter", line)


class AccountUsers(unittest.TestCase):
    """The users the agent made for the accounts go with an uninstall, each
    with its Samba entry, and the group they shared after the last of them;
    no other account of the machine is touched. Run as the bash it is, with
    the machine's account tools standing in."""
    TOOLS = r'''
say() { echo "said: $*"; }
have() { [ "$1" != pdbedit ] || [ -z "${NO_SAMBA:-}" ]; }
getent() {
    case "$1" in
        passwd) if [ -n "${2:-}" ]; then grep "^$2:" "$D/passwd"; else cat "$D/passwd"; fi ;;
        group)  grep "^$2:" "$D/group" ;;
    esac
}
account_kill() { echo "account_kill $*" >> "$D/ran"; }
id() { grep -q "^$2:" "$D/passwd"; }
pdbedit() { echo "pdbedit $*" >> "$D/ran"; }
userdel() { echo "userdel $*" >> "$D/ran"; for a; do :; done; grep -v "^$a:" "$D/passwd" > "$D/p.new" || true; mv "$D/p.new" "$D/passwd"
            sed -i -E "s/([:,])$a(,|$)/\\1/; s/,$//" "$D/group"; }
groupdel() { echo "groupdel $*" >> "$D/ran"; }
'''
    PASSWD = ["root:x:0:0::/root:/bin/bash", "builder:x:1001:1001::/home/builder:/bin/bash",
              "bbu-0123abcd:x:990:990::/home/builder/users/u_0123abcd:/usr/sbin/nologin",
              "bbu-9999ffff:x:989:989::/srv/homes/u_9999ffff:/usr/sbin/nologin",
              "bbu-admin:x:1500:1500::/home/bbu-admin:/bin/bash", "bbuild:x:1501:1501::/home/bbuild:/bin/bash"]

    def go(self, passwd, group, **env):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        for name, lines in (("passwd", passwd), ("group", group), ("ran", [])):
            with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                f.write("".join(x + "\n" for x in lines))
        src = core()
        fn = fn_of(src, "account_del") + fn_of(src, "account_users_go")
        r = subprocess.run(["bash", "-c", "set -euo pipefail\n" + self.TOOLS + fn + "account_users_go"], capture_output=True, text=True,
                           timeout=30, check=False, env={**os.environ, "D": d, **env})
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(os.path.join(d, "ran"), encoding="utf-8") as f:
            return f.read().splitlines(), r.stdout

    def test_each_goes_with_its_samba_entry_and_the_group_after_the_last(self):
        ran, said = self.go(self.PASSWD, ["bbu:x:985:bbu-0123abcd,bbu-9999ffff", "kvm:x:104:builder,bbu-0123abcd"])
        self.assertEqual(ran, ["account_kill KILL bbu-0123abcd", "pdbedit -x -u bbu-0123abcd", "userdel -r bbu-0123abcd",
                               "account_kill KILL bbu-9999ffff", "pdbedit -x -u bbu-9999ffff", "userdel bbu-9999ffff",
                               "groupdel bbu"], "a home outside /home stays where it is, as the two accounts' does")
        self.assertIn("the accounts' own users are gone", said)

    def test_an_account_that_only_looks_like_one_is_never_touched(self):
        ran, said = self.go([x for x in self.PASSWD if not x.startswith(("bbu-0123", "bbu-9999"))], ["bbu:x:985:"])
        self.assertEqual((ran, said), ([], ""), "nothing of AerieOS's here: no account, and not even an empty group, goes")

    def test_a_group_somebody_else_is_in_stays_and_no_samba_is_not_asked(self):
        ran, _ = self.go(self.PASSWD, ["bbu:x:985:bbu-0123abcd,bbu-9999ffff,alice"], NO_SAMBA="1")
        self.assertNotIn("groupdel bbu", ran)
        self.assertFalse([x for x in ran if x.startswith("pdbedit")])
        self.assertEqual(len([x for x in ran if x.startswith("userdel")]), 2)

    def test_the_shares_it_served_are_no_longer_served_and_their_folders_stay(self):
        # Left behind, each named an account's user that went with the
        # uninstall, and a controller installed again read them as its own.
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        etc = os.path.join(d, "etc")
        for sub in ("samba/smb.conf.d", "exports.d"):
            os.makedirs(os.path.join(etc, sub))
        files = {"samba/smb.conf.d/aerieos.conf": "[Media]\n    path = /mnt/tank/media\n    valid users = bbu-0123abcd\n",
                 "exports.d/aerieos.exports": "/mnt/tank/media 10.0.0.5(rw,sync)\n",
                 "samba/aerieos-users.map": "bbu-0123abcd = \"ann\"\n",
                 "samba/smb.conf": "[global]\ninclude = /etc/samba/smb.conf.d/aerieos.conf\n"}
        for name, body in files.items():
            with open(os.path.join(etc, name), "w", encoding="utf-8") as f:
                f.write(body)
        src = core()
        a = src.index("shares_config_go() {")
        fn = src[a:src.index("\n}\n", a) + 3].replace("/etc/", etc + "/")
        tools = 'say() { echo "said: $*"; }\nhave() { true; }\nsmbcontrol() { echo "smbcontrol $*" >> "$D/ran"; }\nexportfs() { echo "exportfs $*" >> "$D/ran"; }\n'
        r = subprocess.run(["bash", "-c", "set -euo pipefail\nPRODUCT_SLUG=aerieos\nPRODUCT_EARLIER_SLUGS=\n" + tools + fn + "shares_config_go"],
                           capture_output=True, text=True, timeout=30, check=False, env={**os.environ, "D": d})
        self.assertEqual(r.returncode, 0, r.stderr)
        read = lambda n: open(os.path.join(etc, n), encoding="utf-8").read()  # noqa: E731
        self.assertEqual((read("samba/smb.conf.d/aerieos.conf"), read("exports.d/aerieos.exports")), ("", ""))
        self.assertFalse(os.path.exists(os.path.join(etc, "samba/aerieos-users.map")))
        self.assertIn("include = /etc/samba/smb.conf.d/aerieos.conf", read("samba/smb.conf"), "the include stays with the feature")
        self.assertEqual(open(os.path.join(d, "ran"), encoding="utf-8").read().split("\n")[:2], ["smbcontrol smbd reload-config", "exportfs -ra"])
        self.assertIn("their folders and what is in them stay", r.stdout)
        self.assertLess(uninstall().index("    shares_config_go\n"), uninstall().index("    account_users_go\n"))

    def test_the_uninstall_takes_them_and_what_the_agent_left_beside_its_unit(self):
        text = uninstall()
        self.assertEqual(text.count("    account_users_go\n"), 1)
        self.assertLess(text.index("account_kill KILL"), text.index("    account_users_go\n"), "after the two accounts' processes are ended")
        self.assertIn('rm -rf "/etc/systemd/system/$u.service.d"', text)
        self.assertIn('"/etc/needrestart/conf.d/$s.conf"', text)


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
