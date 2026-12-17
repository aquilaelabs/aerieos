"""The session account's name on a machine whose default is taken: a VM
AerieOS makes signs its person in as builder, and so does many a cloud
image, which is also the provisioner's default name for the account a
session runs as. Enrolled as a node, such a machine came up with no session
account, behind a warning in the middle of the script's words and an exit of
0, and could run no coding agent. The default gives way to the next free
name; a name a person asked for with --session-user is still refused, and a
machine already enrolled keeps what it has."""
import os
import subprocess
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "..", "..", "nodes", "provision-linux.sh")


def block():
    """The lines that choose the name, as the provisioner has them."""
    text = open(SCRIPT, encoding="utf-8").read()
    a = text.index('SESSION_WAS=""\n')
    b = text.index('say "session account ${SESSION_NAME}"', a)
    return text[a:b]


class Name(unittest.TestCase):
    def chosen(self, taken, given=0, name="builder", user="bb", enrolled=False):
        """(the name chosen, the name it gave way from, what was noted as kept)."""
        stub = (
            'id() { case " ' + " ".join(taken) + ' " in *" $2 "*) return 0 ;; esac; return 1; }\n'
            'keep_account() { KEPT="$1"; }\n'
            f'USER_NAME={user}; SESSION_NAME={name}; SESSION_GIVEN={given}; KEPT=""\n'
        )
        body = block()
        if not enrolled:
            # No node.json in the test's world: the check for one is answered as on a machine never enrolled.
            body = body.replace("[ ! -f /etc/aerieos/node.json ]", "true")
        else:
            body = body.replace("[ ! -f /etc/aerieos/node.json ]", "false")
        out = subprocess.run(["bash", "-c", stub + body + 'printf "%s|%s|%s" "$SESSION_NAME" "$SESSION_WAS" "$KEPT"'],
                             capture_output=True, text=True, check=True).stdout
        return tuple(out.split("|"))

    def test_the_default_gives_way_to_a_free_name(self):
        self.assertEqual(self.chosen([]), ("builder", "", ""), "free, it is the default")
        self.assertEqual(self.chosen(["builder"]), ("bbsession", "builder", "builder"), "taken by somebody's own, the next free one, and theirs is kept")
        self.assertEqual(self.chosen(["builder", "bbsession"]), ("bbsession2", "builder", "builder"))
        self.assertEqual(self.chosen(["builder"], user="bbsession"), ("bbsession2", "builder", "builder"), "never the job account's name")

    def test_a_name_asked_for_is_not_swapped(self):
        self.assertEqual(self.chosen(["builder"], given=1), ("builder", "", ""), "left for the refusal a person's choice gets")
        self.assertEqual(self.chosen(["dev"], given=1, name="dev"), ("dev", "", ""))
        self.assertEqual(self.chosen(["builder"], name="none"), ("none", "", ""))

    def test_a_machine_already_enrolled_keeps_what_it_has(self):
        self.assertEqual(self.chosen(["builder"], enrolled=True), ("builder", "", ""))

    def test_the_flag_says_it_was_asked_for(self):
        text = open(SCRIPT, encoding="utf-8").read()
        self.assertIn('--session-user) SESSION_NAME="$2"; SESSION_GIVEN=1; shift 2 ;;', text)


if __name__ == "__main__":
    unittest.main()
