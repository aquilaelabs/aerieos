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


class Remove(unittest.TestCase):
    """Removing the NVIDIA driver or the container toolkit takes its own
    packages and what they alone were holding on the machine, never every
    package nothing needs, and the driver's remove leaves the toolkit's."""
    APT = r'''
apt_idle() { :; }
ORPHANS="oldlib oldkernel"
apt-get() {
    case " $* " in
        *" -s autoremove "*) for o in $ORPHANS; do echo "Remv $o [1.0]"; done ;;
        *" purge "*) echo "ran: $*" >> "$LOG"; [ -z "${REFUSE:-}" ] || return 100; ORPHANS="$ORPHANS dkms libvdpau1" ;;
        *) echo "ran: $*" >> "$LOG" ;;
    esac
}
'''

    def purge(self, **env):
        import tempfile
        log = os.path.join(tempfile.mkdtemp(), "log")
        r = subprocess.run(["bash", "-c",
                            "set -euo pipefail\n" + self.APT + "apt_get() { apt-get \"$@\"; }\n" + fn("apt_orphans")
                            + fn("apt_purge_own") + "apt_purge_own nvidia-driver-570 libnvidia-gl-570 && echo ok || echo refused"],
                           capture_output=True, text=True, timeout=30, check=False, env={**os.environ, "LOG": log, **env})
        with open(log, encoding="utf-8") as f:
            return r.stdout.strip(), f.read().splitlines(), r.stderr

    def test_what_the_purge_orphaned_goes_and_what_was_orphaned_before_stays(self):
        said, ran, err = self.purge()
        self.assertEqual(said, "ok", err)
        self.assertEqual(ran, ["ran: purge -y -qq nvidia-driver-570 libnvidia-gl-570", "ran: remove -y -qq dkms libvdpau1"])

    def test_a_purge_apt_refuses_takes_nothing_else(self):
        said, ran, err = self.purge(REFUSE="1")
        self.assertEqual(said, "refused", err)
        self.assertEqual(len(ran), 1)

    def test_the_drivers_packages_are_not_the_toolkits(self):
        have = ["nvidia-driver-570 ii ", "libnvidia-gl-570 ii ", "linux-modules-nvidia-570-generic ii ", "nvidia-settings ii ",
                "xserver-xorg-video-nvidia-570 ii ", "nvidia-container-toolkit ii ", "nvidia-container-toolkit-base ii ",
                "libnvidia-container1 ii ", "libnvidia-container-tools ii ", "nvidia-docker2 ii ", "nvidia-prime rc ", "curl ii "]
        pre = "dpkg-query() { cat <<'EOF'\n" + "\n".join(have) + "\nEOF\n}\n"
        r = subprocess.run(["bash", "-c", "set -euo pipefail\n" + pre + fn("gpu_driver_pkgs") + "gpu_driver_pkgs"],
                           capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(r.stdout.split(), ["nvidia-driver-570", "libnvidia-gl-570", "linux-modules-nvidia-570-generic",
                                            "nvidia-settings", "xserver-xorg-video-nvidia-570"], r.stderr)

    def test_no_remove_asks_apt_for_every_orphan_on_the_machine(self):
        src = core()
        self.assertNotIn("apt_get autoremove", src)
        self.assertEqual(src.count("apt_purge_own $pkgs"), 2, "the driver's remove and the toolkit's")


if __name__ == "__main__":
    unittest.main()
