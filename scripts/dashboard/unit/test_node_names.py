"""A node's folders and service under AerieOS's own name: the agent
answers with whichever is really there and only ever adds a link under a
running machine, and the Enroll script is what moves a folder, leaving the
old name a link to it, or leaving the folder where a move would break what
holds it by its path."""
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "agent"))
from aerieos_agent import names  # noqa: E402
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import product  # noqa: E402  (the product's names)
OLD = product.EARLIER_SLUGS[0]  # the name a machine set up before has its files under

PROV = os.path.join(HERE, "..", "..", "..", "nodes", "provision-linux.sh")


class Which(unittest.TestCase):
    def test_the_new_name_where_it_is_the_old_where_only_that_is(self):
        d = tempfile.mkdtemp()
        new, old = os.path.join(d, "aerieos"), os.path.join(d, OLD)
        self.assertEqual(names._home(new, old), new, "a machine with neither starts on the new name")
        os.mkdir(old)
        self.assertEqual(names._home(new, old), old, "one not yet met by the Enroll script keeps the old")
        os.symlink(old, new)
        self.assertEqual(names._home(new, old), new, "a link under the new name answers as the folder does")


class Tool(unittest.TestCase):
    def test_the_tool_is_one_file_and_the_new_name_runs_it(self):
        # Met on the dev node, 10 Nov: the agent refreshes the file this
        # answers, and answering aerie-sandbox left bb-sandbox, which every
        # unit runs, to go stale.
        self.assertEqual(names.sandbox_bin(), names.OLD_SANDBOX)
        d = tempfile.mkdtemp()
        was = (names.OLD_SANDBOX, names.NEW_SANDBOX, names.OLD_ETC, names.NEW_ETC, names.OLD_VAR, names.NEW_VAR, os.geteuid)
        self.addCleanup(lambda: (setattr(names, "OLD_SANDBOX", was[0]), setattr(names, "NEW_SANDBOX", was[1]), setattr(names, "OLD_ETC", was[2]),
                                 setattr(names, "NEW_ETC", was[3]), setattr(names, "OLD_VAR", was[4]), setattr(names, "NEW_VAR", was[5]),
                                 setattr(os, "geteuid", was[6])))
        names.OLD_SANDBOX, names.NEW_SANDBOX = f"{d}/bb-sandbox", f"{d}/aerie-sandbox"
        names.OLD_ETC, names.NEW_ETC, names.OLD_VAR, names.NEW_VAR = f"{d}/e-old", f"{d}/e-new", f"{d}/v-old", f"{d}/v-new"
        os.geteuid = lambda: 0
        open(names.OLD_SANDBOX, "w").write("#!/bin/sh\n# the tool\n")
        open(names.NEW_SANDBOX, "w").write("#!/usr/bin/env bash\n# a whole copy an agent wrote here\n" + "x" * 2000)
        names.ensure("")
        text = open(names.NEW_SANDBOX).read()
        self.assertIn(f"exec {d}/bb-sandbox", text, "a copy becomes the forward again")
        self.assertLess(len(text), 300)


def move_fn():
    """names_move out of the provisioner, its folders pointed at a scratch one."""
    text = open(PROV).read()
    body = re.search(r"^names_move\(\) \{\n.*?^\}\n", text, re.S | re.M).group(0)
    return body


class Move(unittest.TestCase):
    def run_move(self, d):
        body = move_fn().replace('"/etc/$PRODUCT_SLUG:/etc/$s" "/var/lib/$PRODUCT_SLUG:/var/lib/$s"',
                                 f'"{d}/etc/$PRODUCT_SLUG:{d}/etc/$s" "{d}/var/lib/$PRODUCT_SLUG:{d}/var/lib/$s"') \
                        .replace('"${old#/var/lib/}"', f'"${{old#{d}/var/lib/}}"')
        # The table's words as the provisioner carries them (names.py holds the same).
        script = (f'PRODUCT_SLUG={names.SLUG}; PRODUCT_EARLIER_SLUGS="{" ".join(names.EARLIER_SLUGS)}"\n'
                  'say() { echo "say: $*"; }; warn() { echo "warn: $*"; }\n' + body + "\nnames_move\n")
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30, check=False)

    def test_each_folder_is_renamed_and_the_old_name_left_a_link(self):
        d = tempfile.mkdtemp()
        os.makedirs(f"{d}/etc/{OLD}"); os.makedirs(f"{d}/var/lib/{OLD}/data")
        open(f"{d}/etc/{OLD}/node.json", "w").write('{"node_id": "n_1"}')
        os.symlink(f"{d}/etc/{OLD}", f"{d}/etc/aerieos")          # the link an agent added first
        r = self.run_move(d)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.isdir(f"{d}/etc/aerieos") and not os.path.islink(f"{d}/etc/aerieos"))
        self.assertTrue(os.path.islink(f"{d}/etc/{OLD}"))
        self.assertEqual(open(f"{d}/etc/{OLD}/node.json").read(), '{"node_id": "n_1"}', "the old path still reads it")
        self.assertTrue(os.path.isdir(f"{d}/var/lib/aerieos/data") and os.path.islink(f"{d}/var/lib/{OLD}"))
        again = self.run_move(d)
        self.assertEqual((again.returncode, again.stdout), (0, ""), "run again, there is nothing to do")

    def test_where_vms_keep_their_disks_the_folder_stays(self):
        d = tempfile.mkdtemp()
        os.makedirs(f"{d}/etc/{OLD}"); os.makedirs(f"{d}/var/lib/{OLD}/vms/disks")
        open(f"{d}/var/lib/{OLD}/vms/disks/a.qcow2", "w").write("x")
        r = self.run_move(d)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.isdir(f"{d}/var/lib/{OLD}") and not os.path.islink(f"{d}/var/lib/{OLD}"))
        self.assertTrue(os.path.islink(f"{d}/var/lib/aerieos"))
        self.assertTrue(os.path.exists(f"{d}/var/lib/aerieos/vms/disks/a.qcow2"), "and the new name answers")

    def test_a_fresh_machine_is_left_alone(self):
        d = tempfile.mkdtemp()
        self.assertEqual(self.run_move(d).stdout, "")
        self.assertFalse(os.path.exists(f"{d}/etc"))


if __name__ == "__main__":
    unittest.main()
