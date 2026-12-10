"""What a feature's install added is the difference between two lists of
the machine's packages, and its remove takes exactly those. The first list
is read only once the machine's own apt is done, so an unattended upgrade
under way is never counted as the feature's: run as the bash it is, with
dpkg and apt standing in."""
import os
import subprocess
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.join(HERE, "..", "..", "..", "nodes", "provision-linux.sh")


def core():
    with open(CORE, encoding="utf-8") as f:
        return f.read()


def fn(name):
    src = core()
    a = src.index(f"\n{name}() {{") + 1
    return src[a:src.index("\n}\n", a) + 3]


class Before(unittest.TestCase):
    def test_the_first_list_waits_for_the_machines_own_apt(self):
        # An unattended upgrade is installing a kernel: it is done by the
        # time apt_idle returns, and the list read then holds the kernel.
        pre = ('INSTALLED="base"\napt_idle() { INSTALLED="base linux-image-new"; }\n'
               'pkgs_all() { printf \'%s\\n\' $INSTALLED; }\n')
        r = subprocess.run(["bash", "-c", "set -euo pipefail\n" + pre + fn("pkgs_before")
                            + 'before="$(pkgs_before deb)"; INSTALLED="base linux-image-new samba"\n'
                            'LC_ALL=C comm -13 <(printf \'%s\\n\' "$before") <(pkgs_all deb) | tr \'\\n\' \' \''],
                           capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "samba"), r.stderr)

    def test_a_family_without_apt_waits_for_nothing(self):
        pre = 'apt_idle() { echo waited; }\npkgs_all() { echo base; }\n'
        r = subprocess.run(["bash", "-c", "set -euo pipefail\n" + pre + fn("pkgs_before") + "pkgs_before rhel"],
                           capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(r.stdout.split(), ["base"], r.stderr)

    def test_every_install_that_records_its_packages_reads_the_first_list_that_way(self):
        src = core()
        self.assertEqual(src.count('before="$(pkgs_before "$fam")"'), 2, "the VM host's and every package feature's")
        self.assertNotIn('before="$(pkgs_all', src)
        self.assertEqual(src.count("comm -13 <(printf '%s\\n' \"$before\") <(pkgs_all \"$fam\")"), 2)


if __name__ == "__main__":
    unittest.main()
