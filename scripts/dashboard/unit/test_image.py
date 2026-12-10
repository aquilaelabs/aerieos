"""The appliance image: image/ holds one definition the
installed editions are made from, and its parts share their numbers through
image/partitions.sh. What can be held without building the image is held
here: the partition UUIDs agree across the build, the initramfs, fstab and
GRUB; the image carries every package the node's provisioner and the VM
host name for Debian; the slot tool reads the command line; the installer
has its stage and first-boot actions and the first-boot unit calls them
where they are laid out; the Debian family treats the image's packages as
fixed; the workflow pins the mkosi build.sh pins."""
import json
import os
import shlex
import re
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
IMG = os.path.join(ROOT, "image")
EXTRA = os.path.join(IMG, "mkosi.extra")


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def shell_vars(path):
    out = {}
    for line in read(path).splitlines():
        m = re.match(r"^([A-Z_]+)=([^#\s]+)", line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def sh(script, env=None):
    e = dict(os.environ, **(env or {}))
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=e, cwd=ROOT)

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))


class Partitions(unittest.TestCase):
    def setUp(self):
        self.p = shell_vars(os.path.join(IMG, "partitions.sh"))

    def test_the_initramfs_mounts_the_data_partition_named_here(self):
        script = read(EXTRA, "etc", "initramfs-tools", "scripts", "init-bottom", "aerieos-os")
        self.assertIn(f"by-partuuid/{self.p['AERIE_PART_DATA']}", script)

    def test_a_live_boot_waits_for_no_disk_of_ours(self):
        # The ISO boots the same initrd live, on a machine with no
        # AerieOS disk yet. The script leaves before it looks for the data
        # partition, and takes the installed disk's boot partition out of the
        # live root's fstab; run here as sh, with the boot's own names stood in.
        script = read(EXTRA, "etc", "initramfs-tools", "scripts", "init-bottom", "aerieos-os")
        self.assertLess(script.index("boot=live)"), script.index('while [ ! -b "$DATA" ]'))
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "root", "etc"))
            shutil.copy(os.path.join(EXTRA, "etc", "fstab"), os.path.join(d, "root", "etc", "fstab"))
            os.makedirs(os.path.join(d, "scripts"))
            with open(os.path.join(d, "scripts", "functions"), "w") as f:
                f.write('panic() { echo "PANIC: $*"; exit 3; }\n')
            for line, want in (("BOOT_IMAGE=/live/vmlinuz boot=live components bbinstaller=1 quiet", 0),
                               ("BOOT_IMAGE=/aerieos/a/vmlinuz root=PARTUUID=x ro quiet", 3)):
                with open(os.path.join(d, "cmdline"), "w") as f:
                    f.write(line + "\n")
                body = (script.replace(". /scripts/functions", f". {d}/scripts/functions")
                        .replace("/proc/cmdline", f"{d}/cmdline")
                        .replace("[ \"$i\" -lt 100 ]", "[ \"$i\" -lt 1 ]"))
                r = subprocess.run(["sh", "-c", body], env={**os.environ, "rootmnt": os.path.join(d, "root")},
                                   capture_output=True, text=True, timeout=30)
                self.assertEqual(r.returncode, want, (line, r.stdout, r.stderr))
                if want == 0:
                    left = open(os.path.join(d, "root", "etc", "fstab")).read()
                    self.assertNotIn("/boot/efi", left)
                    self.assertNotIn("PANIC", r.stdout)
                else:
                    self.assertIn("the data partition", r.stdout)

    def test_the_projects_under_srv_are_kept_on_the_data_partition(self):
        # The staged WORKSPACE is /srv/aerieos/projects, and the
        # root is a tmpfs overlay, so /srv is bound from /var.
        script = read(EXTRA, "etc", "initramfs-tools", "scripts", "init-bottom", "aerieos-os")
        self.assertIn('mount --bind "${rootmnt}/var/lib/aerieos-os/srv" "${rootmnt}/srv"', script)
        self.assertIn("WORKSPACE_DIR=/srv/aerieos/projects", read(ROOT, "nodes", "install-controller.sh"))

    def test_fstab_names_the_esp_here(self):
        self.assertIn(f"PARTUUID={self.p['AERIE_PART_ESP']}  /boot/efi", read(EXTRA, "etc", "fstab"))

    def test_grub_boots_each_slot_by_its_partition_and_finds_the_esp_by_its_serial(self):
        g = read(IMG, "grub.cfg")
        self.assertIn(f'set root_a="root=PARTUUID={self.p["AERIE_PART_ROOT_A"]}"', g)
        self.assertIn(f'set root_b="root=PARTUUID={self.p["AERIE_PART_ROOT_B"]}"', g)
        self.assertIn(f"--fs-uuid --set=root {self.p['AERIE_ESP_FSUUID']}", g)
        self.assertIn("aerieslot=a", g)
        self.assertIn("aerieslot=b", g)
        self.assertIn("overlayroot=tmpfs", g)

    def test_what_a_laid_disk_fixes_for_good_does_not_move(self):
        """Every installed disk has these: an update writes a slot where it
        is and never lays the disk again. A change here is an image no
        installed machine can take."""
        v = shell_vars(os.path.join(IMG, "partitions.sh"))
        self.assertEqual((v["AERIE_SIZE_ESP_MIB"], v["AERIE_SIZE_SLOT_MIB"]), ("512", "4096"))
        self.assertEqual((v["AERIE_PART_ESP"][-4:], v["AERIE_PART_ROOT_A"][-4:], v["AERIE_PART_ROOT_B"][-4:], v["AERIE_PART_DATA"][-4:]), ("0e01", "0e0a", "0e0b", "0e0d"))
        self.assertEqual((v["AERIE_ESP_FSUUID"], v["AERIE_ESP_LABEL"], v["AERIE_DATA_LABEL"]), ("BB00-B007", "AERIEBOOT", "aeriedata"))
        build = read(IMG, "build.sh")
        self.assertIn('[ "$SQ_MIB" -lt "$AERIE_SIZE_SLOT_MIB" ] || die', build, "an image that does not fit a slot is not built")
        self.assertIn("AERIE_SIZE_SLOT_MIB * 3 / 4", build, "and one nearing it is said while there is time")

    def test_the_menu_asks_nothing_of_grub_that_the_oldest_disk_s_grub_lacks(self):
        """GRUB's own program is the one a disk was laid with: an update
        brings a new menu (boot-menu) and never a new GRUB. So the menus
        use these commands and no other; one more is a menu the disks
        already out there stop at."""
        known = {"set", "if", "elif", "else", "fi", "}", "menuentry", "submenu", "linux", "initrd", "save_env", "load_env",
                 "source", "search", "serial", "terminal_input", "terminal_output"}
        used = {}
        for name in ("grub.cfg", "iso-grub.cfg"):
            for line in read(IMG, name).splitlines():
                word = line.split()[0] if line.strip() and not line.lstrip().startswith("#") else ""
                if word and word not in known:
                    used.setdefault(name, set()).add(word)
        self.assertEqual(used, {})
        # The Older versions menu the agent writes beside it is held the same
        # way where the agent is at hand (test_osimage.py).

    def test_the_disk_is_laid_out_by_these_names(self):
        lay = read(IMG, "lay-disk")
        for k in ("AERIE_PART_BIOS", "AERIE_PART_ESP", "AERIE_PART_ROOT_A", "AERIE_PART_ROOT_B", "AERIE_PART_DATA",
                  "AERIE_SIZE_ESP_MIB", "AERIE_SIZE_SLOT_MIB", "AERIE_SIZE_DATA_MIB", "AERIE_ESP_FSUUID", "AERIE_ESP_LABEL", "AERIE_DATA_LABEL"):
            self.assertIn(k, lay, k)
        b = read(IMG, "build.sh")
        for k in ("AERIE_SIZE_ESP_MIB", "AERIE_SIZE_SLOT_MIB", "AERIE_SIZE_DATA_MIB"):
            self.assertIn(k, b, k)


class Packages(unittest.TestCase):
    def packages(self):
        conf = read(IMG, "mkosi.conf")
        body = conf.split("Packages=", 1)[1]
        return {line.strip() for line in body.splitlines() if line.strip() and not line.strip().startswith("#")}

    def test_the_image_carries_what_the_debian_node_provisioner_installs(self):
        r = sh(". nodes/families/deb.sh; for k in base python pycrypto session reel wg nft; do pkg_names $k; done")
        self.assertEqual(r.returncode, 0, r.stderr)
        want = set(r.stdout.split())
        self.assertTrue(want, "the family names nothing")
        self.assertEqual(want - self.packages(), set())

    def test_the_image_carries_every_tool_lay_disk_asks_for(self):
        # The installer runs the image's own lay-disk on the ISO, so each
        # tool it checks for has to come with a package the image lists.
        lay = read(IMG, "lay-disk")
        tools = set(re.search(r"for t in ([^;]+); do command -v", lay).group(1).split())
        carried = {"sfdisk": "fdisk", "mkfs.vfat": "dosfstools", "mkfs.ext4": "e2fsprogs",
                   "grub-install": "grub2-common", "grub-editenv": "grub-common", "partprobe": "parted"}
        self.assertEqual(tools - set(carried), set(), "a tool lay-disk asks for that this test does not map to its package")
        self.assertEqual({carried[t] for t in tools} - self.packages(), set())

    def test_the_image_carries_the_vm_host_feature(self):
        # vmhost_pkgs is past the provisioner's library return, so its deb
        # line is read as text.
        m = re.search(r'deb:x86_64\)\s+echo "([^"]+)"', read(ROOT, "nodes", "provision-linux.sh"))
        self.assertTrue(m, "vmhost_pkgs has no deb:x86_64 line")
        want = set(m.group(1).split())
        self.assertTrue(want)
        self.assertEqual(want - self.packages(), set())

    def test_the_controllers_own_list_reads_for_the_image(self):
        r = sh("bash scripts/lib/controller-packages.sh deb core tools host")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("python3", r.stdout.split())
        self.assertNotIn("@docker", r.stdout)

    def test_the_kernel_boots_the_slot(self):
        for p in ("linux-image-amd64", "initramfs-tools", "overlayroot", "grub-efi-amd64-bin", "grub-pc-bin", "squashfs-tools", "zfs-dkms"):
            self.assertIn(p, self.packages(), p)


class SlotTool(unittest.TestCase):
    TOOL = os.path.join(EXTRA, "usr", "lib", "aerieos-os", "slot")

    def run_tool(self, *args, cmdline="aerieslot=b quiet", esp=None):
        with tempfile.TemporaryDirectory() as d:
            c = os.path.join(d, "cmdline")
            with open(c, "w", encoding="utf-8") as f:
                f.write(cmdline + "\n")
            return sh(f"bash {self.TOOL} {' '.join(args)}", {"AERIE_CMDLINE": c, "AERIE_ESP": esp or os.path.join(d, "esp"),
                                                             "AERIE_OS_RELEASE": os.path.join(d, "none")})

    def test_the_slot_is_read_from_the_command_line(self):
        self.assertEqual(self.run_tool("current").stdout.strip(), "b")
        self.assertEqual(self.run_tool("other").stdout.strip(), "a")
        self.assertEqual(self.run_tool("current", cmdline="aerieslot=a").stdout.strip(), "a")

    def test_a_boot_that_names_no_slot_is_said(self):
        r = self.run_tool("current", cmdline="root=/dev/sda1 ro")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not an AerieOS boot", r.stderr)

    def test_next_is_slot_a_until_grub_says_otherwise_and_cannot_be_set_without_the_esp(self):
        self.assertEqual(self.run_tool("next").stdout.strip(), "a")
        r = self.run_tool("next", "b")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("is the ESP mounted", r.stderr)
        self.assertEqual(self.run_tool("next", "c").returncode, 2)


    def test_a_machines_own_kernel_arguments_are_set_by_name_and_the_images_refused(self):
        # What passthrough and CPU isolation need on the
        # kernel's line, kept in aerie_args, which every entry ends with.
        with tempfile.TemporaryDirectory() as d:
            esp = os.path.join(d, "esp")
            os.makedirs(os.path.join(esp, "grub"))
            ok = lambda *a: self.run_tool(*a, esp=esp)
            self.assertEqual(ok("args", "console=ttyS0,115200").returncode, 0)
            self.assertEqual(ok("args", "intel_iommu=on", "iommu=pt", "isolcpus=2-5").returncode, 0)
            self.assertEqual(ok("args").stdout.strip(), "console=ttyS0,115200 intel_iommu=on iommu=pt isolcpus=2-5")
            self.assertEqual(ok("args", "isolcpus=4-7").returncode, 0)
            self.assertEqual(ok("args").stdout.strip(), "console=ttyS0,115200 intel_iommu=on iommu=pt isolcpus=4-7")
            for bad in ("root=/dev/sda1", "aerieslot=a", "overlayroot=tmpfs", "a;true", "Init=x"):
                r = ok("args", shlex.quote(bad))
                self.assertEqual(r.returncode, 2, bad)
            self.assertEqual(ok("args-off", "intel_iommu", "iommu").returncode, 0)
            self.assertEqual(ok("args").stdout.strip(), "console=ttyS0,115200 isolcpus=4-7")
            self.assertIn("aerie_args", read(IMG, "grub.cfg"))


class Installer(unittest.TestCase):
    INST = os.path.join(ROOT, "nodes", "install-controller.sh")

    def test_stage_and_firstboot_are_actions_its_help_names(self):
        r = sh(f"bash {self.INST} --help")
        self.assertEqual(r.returncode, 0)
        self.assertIn("--stage", r.stdout)
        self.assertIn("--firstboot", r.stdout)
        r = sh(f"AERIE_CONTROLLER_LIB=1 . {self.INST}; declare -F cmd_stage cmd_firstboot")
        self.assertEqual(r.stdout.split(), ["cmd_stage", "cmd_firstboot"], r.stderr)

    def test_the_first_boot_unit_runs_the_installer_where_it_is_laid_out_and_once(self):
        unit = read(EXTRA, "usr", "lib", "systemd", "system", "aerieos-os-firstboot.service")
        self.assertIn("ExecStart=/opt/aerieos/nodes/install-controller.sh --firstboot", unit)
        self.assertIn("ConditionPathExists=|!/etc/aerieos-controller/own-node", unit)
        inst = read(self.INST)
        self.assertIn('OWN_MARK="$ETC/own-node"', inst)
        self.assertIn('ETC="$P/etc/aerieos-controller"', inst)
        # Enabled by the post-install script, not a link in the extra tree
        # (a symlink does not travel with the tree).
        post = read(IMG, "mkosi.postinst")
        self.assertIn("systemctl enable aerieos-os-firstboot.service aerieos-os-installer.service aerieos-os-health.service", post)
        self.assertFalse(os.path.exists(os.path.join(EXTRA, "etc", "systemd", "system", "multi-user.target.wants")))

    def test_every_boot_the_own_node_follows_the_machines_address(self):
        unit = read(EXTRA, "usr", "lib", "systemd", "system", "aerieos-os-own-node.service")
        self.assertIn("ExecStart=/opt/aerieos/nodes/install-controller.sh --own-follow", unit)
        self.assertIn("ConditionPathExists=/etc/aerieos-controller/own-node", unit, "only a machine that is its own node")
        self.assertIn("ConditionKernelCommandLine=!bbinstaller=1", unit)
        self.assertRegex(unit, r"After=.*aerieos-os-firstboot\.service", "a new machine enrolls first")
        self.assertIn("aerieos-os-own-node.service", read(IMG, "mkosi.postinst"))
        r = sh(f"AERIE_CONTROLLER_LIB=1 . {self.INST}; declare -F cmd_own_follow")
        self.assertEqual(r.stdout.split(), ["cmd_own_follow"], r.stderr)

    def test_the_postinst_stages_the_controller_from_the_checkout(self):
        post = read(IMG, "mkosi.postinst")
        self.assertIn("install-controller.sh\" --stage", post)
        self.assertIn("update-initramfs -u -k all", post)
        self.assertIn("dpkg-divert", post)

    def test_a_staged_service_is_enabled_and_not_started(self):
        prov = read(ROOT, "nodes", "provision-linux.sh")
        self.assertIn('AERIE_SVC_NO_START', prov)
        inst = read(self.INST)
        self.assertIn("AERIE_SVC_NO_START=1 service", inst)


class DebianOnTheImage(unittest.TestCase):
    def test_an_image_with_no_package_database_is_taken_at_its_word(self):
        # The image removes its database (CleanPackageMetadata), so asking it
        # called every package missing and no machine became its own node.
        with tempfile.TemporaryDirectory() as d:
            rel = os.path.join(d, "release")
            open(rel, "w", encoding="utf-8").close()
            r = sh(". nodes/families/deb.sh; pkg no-such-package-zz && echo took",
                   {"AERIE_OS_RELEASE": rel, "AERIE_DPKG_STATUS": os.path.join(d, "gone")})
        self.assertIn("took", r.stdout, r.stderr)
        self.assertNotIn("not in the AerieOS image", r.stderr)

    def test_a_package_the_image_has_passes_and_one_it_lacks_is_named(self):
        with tempfile.TemporaryDirectory() as d:
            rel = os.path.join(d, "release")
            open(rel, "w", encoding="utf-8").write("AERIE_OS_VERSION=test\n")
            env = {"AERIE_OS_RELEASE": rel}
            r = sh(". nodes/families/deb.sh; pkg_refresh && pkg bash 'no-such-package-zz|bash'", env)
            self.assertEqual(r.returncode, 0, r.stderr)
            r = sh(". nodes/families/deb.sh; pkg bash no-such-package-zz", env)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("not in the AerieOS image: no-such-package-zz", r.stderr)


def workflows():
    # The image is built and booted by os-image.yml, which build-image.yml
    # calls for a release and publishes after: the two read as one.
    return read(ROOT, ".github", "workflows", "build-image.yml") + read(ROOT, ".github", "workflows", "os-image.yml")


class Workflow(unittest.TestCase):
    def test_the_workflow_builds_with_the_mkosi_build_sh_pins(self):
        wf = workflows()
        self.assertIn("appliance:", wf)
        self.assertIn("MKOSI_PIN:-", wf)
        b = read(IMG, "build.sh")
        self.assertRegex(b, r'(?m)^MKOSI_PIN="\$\{MKOSI_PIN:-\d+(\.\d+)?\}"$')
        snap = read(IMG, "SNAPSHOT").strip()
        self.assertRegex(snap, r"^\d{8}T\d{6}Z$")

    def test_the_vm_disks_are_the_same_disk_converted(self):
        # qcow2 and an OVA from the raw disk, never a fourth
        # layout; the descriptor's marks are the ones the build fills, and
        # the workflow installs what converts them.
        b = read(IMG, "build.sh")
        self.assertIn("qemu-img convert -O qcow2", b)
        self.assertIn("subformat=streamOptimized", b)
        ovf = read(IMG, "ovf.xml")
        for mark in ("@NAME@", "@VMDK@", "@VMDK_SIZE@", "@CAPACITY@"):
            self.assertIn(mark, ovf)
            self.assertIn(f"s|{mark}|", b)
        import xml.dom.minidom
        xml.dom.minidom.parseString(ovf)
        self.assertIn("qemu-utils", workflows())

    def test_the_disk_is_laid_out_by_one_script_the_image_carries(self):
        # build.sh lays the image's disk out with lay-disk and
        # puts lay-disk, the numbers and GRUB's menu into the image, where
        # the installer runs the same script on a person's disk.
        b = read(IMG, "build.sh")
        self.assertIn('bash "$HERE/lay-disk" "$LOOP"', b)
        self.assertNotIn("sfdisk --quiet", b, "the layout lives in lay-disk alone")
        for f in ("lay-disk", "partitions.sh", "grub.cfg"):
            self.assertIn(f'"$TREE/usr/lib/aerieos-os/{f}"', b)
        lay = read(IMG, "lay-disk")
        self.assertIn('. "$HERE/partitions.sh"', lay)
        self.assertIn("--grow", lay)
        inst = read(EXTRA, "usr", "lib", "aerieos-os", "installer")
        self.assertIn('bash "$LIB/lay-disk" "$pick"', inst)
        self.assertIn("--grow", inst)
        self.assertIn("lib/aerieos-os/features", inst)
        unit = read(EXTRA, "usr", "lib", "systemd", "system", "aerieos-os-installer.service")
        self.assertIn("ConditionKernelCommandLine=bbinstaller=1", unit)
        self.assertIn("TTYPath=/dev/tty1", unit)

    def test_the_installer_asks_nothing_only_where_the_line_names_the_disk(self):
        # The build installs its own ISO onto a blank disk and boots the
        # result. The word is the kernel line's alone, never the menu's, and
        # the disk named must still be one the installer would offer.
        inst = read(EXTRA, "usr", "lib", "aerieos-os", "installer")
        self.assertIn("aerie_install_to=/dev/*)", inst)
        self.assertIn('disk_rows | cut -f1 | grep -qx "$AUTO"', inst)
        self.assertNotIn("aerie_install_to", read(IMG, "iso-grub.cfg"))
        flow = read(ROOT, ".github", "workflows", "os-image.yml")
        self.assertIn("aerie_install_to=/dev/vda", flow)
        self.assertIn('grep -aq "aerieos-installer: AerieOS .* is on /dev/vda"', flow)
        self.assertIn("serial-iso-installed.log", flow)

    def test_the_iso_boots_the_same_root_live_with_the_installer(self):
        b = read(IMG, "build.sh")
        self.assertIn("grub-mkrescue -o", b)
        self.assertIn("live/filesystem.squashfs", b)
        g = read(IMG, "iso-grub.cfg")
        self.assertIn("boot=live components", g)
        self.assertIn("/live/vmlinuz", g)
        # The ISO installs from the machine's own screen: its first entry,
        # which starts by itself after a count, carries the word the page
        # and the screen are held to, and no entry starts the console
        # installer, which stays in the image for a machine with no screen
        # and the build's check (bbinstaller=1 on the kernel's line).
        code = "".join(ln for ln in g.splitlines(True) if not ln.lstrip().startswith("#"))
        self.assertNotIn("bbinstaller", code)
        self.assertNotIn("aerie_install_to", code)
        entries = re.findall(r'menuentry "([^"]+)" \{\n\s+linux ([^\n]+)', code)
        self.assertEqual([e[0] for e in entries], ["Install AerieOS on this machine",
                                                  "Run AerieOS from this medium: nothing is installed, nothing is kept"])
        self.assertIn(" aerie_install=1", entries[0][1])
        self.assertNotIn("aerie_install", entries[1][1], "a look at AerieOS from the medium installs nothing")
        self.assertIn("set timeout=10", code)
        self.assertIn("set default=0", code)
        self.assertIn("The installer:", read(ROOT, "docs", "release-notes", "downloads.md"))
        conf = read(IMG, "mkosi.conf")
        for p in ("live-boot", "live-boot-initramfs-tools", "whiptail"):
            self.assertIn(p, conf, p)
        wf = workflows()
        self.assertIn("xorriso mtools", wf)
        self.assertIn("out/aerieos-os-*.iso", wf)

    def test_the_page_on_the_machines_screen_starts_only_for_the_install_entry_with_a_screen(self):
        unit = read(EXTRA, "usr", "lib", "systemd", "system", "aerieos-os-kiosk.service")
        self.assertIn("ConditionKernelCommandLine=aerie_install=1", unit)
        # The check for a screen and the terminal brought to the front are root's and open no session of their own:
        # the one session on that terminal is the browser's, and it starts on the terminal in front.
        self.assertIn("ExecCondition=+/usr/lib/aerieos-os/kiosk display", unit)
        self.assertIn("ExecStartPre=+/usr/lib/aerieos-os/kiosk ready 7", unit)
        self.assertIn("ExecStart=/usr/lib/aerieos-os/kiosk run", unit)
        self.assertIn("ExecStopPost=+/usr/lib/aerieos-os/kiosk console", unit)
        # Never as root, on a terminal of its own, and the console's login is not taken from the first.
        self.assertIn("User=aerieos-kiosk", unit)
        self.assertIn("PAMName=aerieos-kiosk", unit)
        self.assertIn("TTYPath=/dev/tty7", unit)
        self.assertNotIn("Conflicts=", unit)
        self.assertNotIn("tty1", unit)
        self.assertIn("pam_systemd.so", read(EXTRA, "etc", "pam.d", "aerieos-kiosk"))
        post = read(IMG, "mkosi.postinst")
        self.assertIn("useradd --system --no-create-home --home-dir /run/aerieos-kiosk --shell /usr/sbin/nologin aerieos-kiosk", post)
        self.assertIn("systemctl enable aerieos-os-kiosk.service", post)
        conf = read(IMG, "mkosi.conf")
        for p in ("cage", "cog", "libgl1-mesa-dri", "libpam-systemd", "fonts-dejavu-core"):
            self.assertRegex(conf, rf"(?m)^\s+{re.escape(p)}$", p)
        # The page it opens is this machine's own, and nothing else's.
        kiosk = read(EXTRA, "usr", "lib", "aerieos-os", "kiosk")
        self.assertIn('echo "http://127.0.0.1:${port:-7680}/"', kiosk)
        self.assertIn('exec cage -s -- cog --platform=wl "$url"', kiosk)
        with tempfile.TemporaryDirectory() as d:
            run = lambda: subprocess.run(["bash", os.path.join(EXTRA, "usr", "lib", "aerieos-os", "kiosk"), "display"],  # noqa: E731
                                         env={**os.environ, "AERIE_DRM_DIR": d}, capture_output=True, check=False).returncode
            self.assertEqual(run(), 1, "no screen, nothing starts")
            os.makedirs(os.path.join(d, "card0-HDMI-A-1"))
            with open(os.path.join(d, "card0-HDMI-A-1", "status"), "w") as f:
                f.write("disconnected\n")
            self.assertEqual(run(), 1, "a connector with nothing on it is no screen")
            os.makedirs(os.path.join(d, "card0-Virtual-1"))
            with open(os.path.join(d, "card0-Virtual-1", "status"), "w") as f:
                f.write("connected\n")
            self.assertEqual(run(), 0)

    def test_the_first_boot_turns_on_the_features_the_installer_was_asked_for(self):
        inst = read(ROOT, "nodes", "install-controller.sh")
        self.assertIn('OS_FEATURES_FILE="$P/var/lib/aerieos-os/features"', inst)
        self.assertIn('"${OS_FEATURES[@]}"', inst)
        self.assertIn("vmhost|firewall|iommu) OS_FEATURES+=(--feature", inst)

    def test_nothing_is_published_before_the_image_boots(self):
        # The publish job waits on the boot job, which waits
        # on the build; step 6: the weekly schedule builds with the day's
        # snapshot and keeps the package diff.
        wf = workflows()
        self.assertRegex(wf, r"appliance-boot:\n    needs: appliance\n")
        # ...and, with the boot, on the checks a tag is held to.
        # The run's last job, which makes the release with every file, needs
        # all of them.
        self.assertRegex(wf, r"\n  release:\n(    #[^\n]*\n)*    needs: \[place, lint, suites, signature, build, upgrade, sign-image, bundle, apps, android, appliance\]\n")
        self.assertIn("uses: ./.github/workflows/os-image.yml", wf)
        self.assertIn("hostfwd=tcp:127.0.0.1:7680-:7680", wf)
        self.assertIn("github.event_name == 'schedule'", wf)
        self.assertIn("aerieos-os-*.packages", wf)
        self.assertIn('"$OUT/$NAME.packages"', read(IMG, "build.sh"))

    def test_a_stick_loads_the_slot_into_memory_when_grub_says_so(self):
        # aerie_toram=1 in grubenv turns root= into the copy in
        # memory and names the slot's partition; the initramfs script and
        # hook do the copy, and the slot tool reads and sets the switch.
        p = shell_vars(os.path.join(IMG, "partitions.sh"))
        g = read(IMG, "grub.cfg")
        self.assertIn('if [ "$aerie_toram" = 1 ]', g)
        self.assertIn(f'root=/dev/loop0 bbslotdev=PARTUUID={p["AERIE_PART_ROOT_A"]} aerietoram=1', g)
        self.assertIn(f'root=/dev/loop0 bbslotdev=PARTUUID={p["AERIE_PART_ROOT_B"]} aerietoram=1', g)
        self.assertIn("$root_a rootfstype=squashfs", g)
        top = read(EXTRA, "etc", "initramfs-tools", "scripts", "local-top", "aerieos-os-toram")
        self.assertIn("od -An -t u8 -j 40 -N 8", top)
        self.assertIn("losetup /dev/loop0 /run/bbroot/root.squashfs", top)
        hook = read(EXTRA, "etc", "initramfs-tools", "hooks", "aerieos-os")
        self.assertIn("copy_exec /sbin/losetup", hook)
        self.assertIn("loop", read(EXTRA, "etc", "initramfs-tools", "modules").split())
        tool = os.path.join(EXTRA, "usr", "lib", "aerieos-os", "slot")
        with tempfile.TemporaryDirectory() as d:
            c = os.path.join(d, "cmdline")
            open(c, "w").write("root=/dev/loop0 bbslotdev=PARTUUID=x aerietoram=1 aerieslot=a\n")
            r = sh(f"bash {tool} status", {"AERIE_CMDLINE": c, "AERIE_ESP": os.path.join(d, "esp"), "AERIE_OS_RELEASE": os.path.join(d, "none")})
            self.assertIn("root in memory: yes", r.stdout)
            self.assertEqual(sh(f"bash {tool} ram", {"AERIE_CMDLINE": c, "AERIE_ESP": os.path.join(d, "esp")}).stdout.strip(), "off")

    def test_a_trial_slot_is_counted_by_grub_and_marked_good_by_the_health_check(self):
        # GRUB counts the boots of a slot on trial and goes
        # back after two without the health check's word; Safe mode boots
        # the slot held; the slot tool sets and ends a trial in GRUB's
        # environment, which grub-editenv reads back.
        g = read(IMG, "grub.cfg")
        self.assertIn('if [ "$aerie_trial" = 1 ]', g)
        self.assertIn('set aerie_slot="$aerie_prev"', g)
        self.assertIn("save_env aerie_slot aerie_trial aerie_tries aerie_fell_back", g)
        self.assertIn('menuentry "Safe mode', g)
        self.assertIn("aeriesafe=1", g)
        unit = read(EXTRA, "usr", "lib", "systemd", "system", "aerieos-os-health.service")
        self.assertIn("ConditionKernelCommandLine=aerieslot", unit)
        self.assertIn("ExecStart=/usr/lib/aerieos-os/health", unit)
        self.assertIn('bash "$SLOT" good', read(EXTRA, "usr", "lib", "aerieos-os", "health"))
        # A slot that panics or never gets healthy comes back by itself.
        self.assertEqual(g.count("panic=15 console="), 4)
        # Rescue, a root shell at the screen with nothing started.
        self.assertIn('menuentry "Rescue', g)
        self.assertIn("systemd.unit=rescue.target systemd.setenv=SYSTEMD_SULOGIN_FORCE=1", g)
        self.assertIn('set fallback="slot-${aerie_prev}"', g)
        health = read(EXTRA, "usr", "lib", "aerieos-os", "health")
        self.assertIn("systemctl reboot", health)
        self.assertNotIn('"$code" != "000"', health)
        # A boot that is not healthy says where to look and the way in.
        self.assertIn("journalctl -u aerieos-controller", health)
        self.assertIn("Rescue entry", health)
        if not shutil.which("grub-editenv"):
            self.skipTest("no grub-editenv here")
        tool = os.path.join(EXTRA, "usr", "lib", "aerieos-os", "slot")
        with tempfile.TemporaryDirectory() as d:
            esp = os.path.join(d, "esp"); os.makedirs(os.path.join(esp, "grub"))
            c = os.path.join(d, "cmdline"); open(c, "w").write("aerieslot=a\n")
            env = {"AERIE_CMDLINE": c, "AERIE_ESP": esp, "AERIE_OS_RELEASE": os.path.join(d, "none")}
            self.assertEqual(sh(f"bash {tool} next b", env).returncode, 0)
            r = sh(f"bash {tool} trial a 0.9.1", env)
            self.assertEqual(r.returncode, 0, r.stderr)
            got = sh(f"grub-editenv {esp}/grub/grubenv list", env).stdout
            for want in ("aerie_slot=b", "aerie_trial=1", "aerie_tries=0", "aerie_prev=a", "aerie_ver_b=0.9.1"):
                self.assertIn(want, got, got)
            st = sh(f"bash {tool} status", env).stdout
            self.assertIn("trial: slot b, 0 boot(s) so far, back to slot a", st)
            envf = f"{esp}/grub/grubenv"
            # The slot running now is healthy while b waits to boot for
            # the first time: b's trial stands.
            self.assertEqual(sh(f"bash {tool} good", env).returncode, 0)
            self.assertIn("aerie_trial=1", sh(f"grub-editenv {envf} list", env).stdout)
            # ...b booted once and a was picked from the menu: back on a.
            sh(f"grub-editenv {envf} set aerie_tries=1", env)
            sh(f"bash {tool} good", env)
            got = sh(f"grub-editenv {envf} list", env).stdout
            self.assertIn("aerie_slot=a", got)
            self.assertIn("aerie_trial=0", got)
            # ...and b healthy on its own boot ends its trial on b.
            self.assertEqual(sh(f"bash {tool} switch b a 0.9.2", env).returncode, 0)
            got = sh(f"grub-editenv {envf} list", env).stdout
            for want in ("aerie_slot=b", "aerie_trial=1", "aerie_tries=0", "aerie_prev=a", "aerie_ver_b=0.9.2"):
                self.assertIn(want, got, got)
            open(c, "w").write("aerieslot=b\n")
            sh(f"grub-editenv {envf} set aerie_tries=1", env)
            sh(f"bash {tool} good", env)
            got = sh(f"grub-editenv {envf} list", env).stdout
            self.assertIn("aerie_slot=b", got)
            self.assertIn("aerie_trial=0", got)
            # Hold points the next boot back at the running slot.
            self.assertEqual(sh(f"bash {tool} hold", env).returncode, 0)
            self.assertIn("aerie_slot=b", sh(f"grub-editenv {envf} list", env).stdout)
            # A healthy boot with nothing to change leaves GRUB's file alone.
            before = os.stat(envf).st_mtime_ns
            sh(f"bash {tool} good", env)
            self.assertEqual(os.stat(envf).st_mtime_ns, before)
            self.assertEqual(sh(f"bash {tool} fell-back", env).stdout.strip(), "no")
            sh(f"grub-editenv {esp}/grub/grubenv set aerie_fell_back=1", env)
            self.assertEqual(sh(f"bash {tool} fell-back", env).stdout.strip(), "yes")
            self.assertEqual(sh(f"bash {tool} fell-back", env).stdout.strip(), "no", "read once, then cleared")

    def test_a_slot_fallen_back_to_gets_the_configuration_it_reads(self):
        # The newer slot migrated the configuration and failed; the
        # slot before refuses it, so the copy the update took is put back,
        # what it held moved aside with the logs kept.
        import tarfile
        tool = os.path.join(EXTRA, "usr", "lib", "aerieos-os", "restore-before")
        unit = read(EXTRA, "usr", "lib", "systemd", "system", "aerieos-os-restore.service")
        self.assertIn("Before=aerieos-controller.service", unit)
        self.assertIn("aerieos-os-restore.service", read(IMG, "mkosi.postinst"))
        with tempfile.TemporaryDirectory() as d:
            slot = os.path.join(d, "slot")
            open(slot, "w").write('#!/bin/sh\n[ "$1 $2" = "fell-back keep" ] && cat "$(dirname "$0")/fb"\n')
            open(os.path.join(d, "fb"), "w").write("yes\n")
            opt = os.path.join(d, "opt")
            os.makedirs(os.path.join(opt, "scripts", "dashboard"))
            gate = os.path.join(opt, "scripts", "dashboard", "stateversion.py")
            open(gate, "w").write("import sys, os\nsys.exit(int(os.environ.get('GATE', '78')))\n")
            rel = os.path.join(d, "release"); open(rel, "w").write("AERIE_OS_VERSION=0.9.0\n")
            state = os.path.join(d, "var", "config"); os.makedirs(os.path.join(state, "logs"))
            open(os.path.join(state, "state.json"), "w").write('{"v": "newer"}')
            open(os.path.join(state, "logs", "today.log"), "w").write("kept")
            os.makedirs(os.path.join(d, "old", "config"))
            open(os.path.join(d, "old", "config", "state.json"), "w").write('{"v": "older"}')
            os.makedirs(os.path.join(d, "work", "before"))
            with tarfile.open(os.path.join(d, "work", "before", "0.9.0.tar.gz"), "w:gz") as t:
                t.add(os.path.join(d, "old", "config"), arcname="config")
            env = {"AERIE_OS_SLOT": slot, "AERIE_OS_WORK": os.path.join(d, "work"), "AERIE_OS_STATE": state, "AERIE_OS_OPT": opt,
                   "AERIE_OS_RELEASE": rel}
            r = sh(f"GATE=0 bash {tool}", env)
            self.assertIn("nothing put back", r.stdout, r.stderr)
            self.assertIn("newer", open(os.path.join(state, "state.json")).read())
            r = sh(f"bash {tool}", env)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("older", open(os.path.join(state, "state.json")).read(), r.stdout + r.stderr)
            self.assertEqual(open(os.path.join(state, "logs", "today.log")).read(), "kept")
            aside = [x for x in os.listdir(os.path.join(d, "work")) if x.startswith("rolled-back-")]
            self.assertEqual(len(aside), 1)
            self.assertIn("newer", open(os.path.join(d, "work", aside[0], "config", "state.json")).read())
            open(os.path.join(d, "fb"), "w").write("no\n")
            self.assertEqual(sh(f"bash {tool}", env).stdout, "", "a boot that did not fall back says nothing")

    def test_a_fallback_takes_the_copy_the_newer_build_took_at_its_first_start(self):
        # The slot waited days for its restart: the copy from when it was
        # written is stale, and the one the newer build took itself as it
        # first started, just before migrating, is what goes back, with the
        # real state gate. The older copy stays for when there is no other.
        import sys
        import tarfile
        dash = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
        sys.path.insert(0, dash)
        import stateversion as sv
        tool = os.path.join(EXTRA, "usr", "lib", "aerieos-os", "restore-before")
        cur = sv.current()

        def put(folder, n, by, who):
            with open(os.path.join(folder, "state.json"), "w") as f:
                json.dump({"state": n, "by": by}, f)
            with open(os.path.join(folder, "users.json"), "w") as f:
                json.dump({"from": who}, f)

        def who(folder):
            with open(os.path.join(folder, "users.json")) as f:
                return json.load(f)["from"]
        with tempfile.TemporaryDirectory() as d:
            slot = os.path.join(d, "slot")
            open(slot, "w").write('#!/bin/sh\n[ "$1 $2" = "fell-back keep" ] && echo yes\n')
            # The tree's own scripts as the slot's, copied: the gate is the real one.
            opt = os.path.join(d, "opt")
            shutil.copytree(os.path.join(dash, "..", "lib"), os.path.join(opt, "scripts", "lib"))
            os.makedirs(os.path.join(opt, "scripts", "dashboard"))
            for name in ("stateversion.py", "statefile.py"):
                shutil.copy(os.path.join(dash, name), os.path.join(opt, "scripts", "dashboard", name))
            shutil.copytree(os.path.join(dash, "statemigrations"), os.path.join(opt, "scripts", "dashboard", "statemigrations"))
            open(os.path.join(opt, "build.env"), "w").write("AERIE_VERSION=0.9.0\n")
            rel = os.path.join(d, "release"); open(rel, "w").write("AERIE_OS_VERSION=0.9.0\n")
            state = os.path.join(d, "var", "config"); os.makedirs(os.path.join(state, "logs"))
            put(state, cur + 1, "0.9.1", "the newer build")
            open(os.path.join(state, "logs", "today.log"), "w").write("kept")
            open(os.path.join(state, ".install-key"), "w").write("the key")
            fresh = os.path.join(state, "backups", "before-0.9.1"); os.makedirs(fresh)
            put(fresh, cur, "0.9.0", "the restart")
            os.makedirs(os.path.join(d, "old", "config"))
            put(os.path.join(d, "old", "config"), cur, "0.9.0", "the day the slot was written")
            os.makedirs(os.path.join(d, "work", "before"))
            with tarfile.open(os.path.join(d, "work", "before", "0.9.0.tar.gz"), "w:gz") as t:
                t.add(os.path.join(d, "old", "config"), arcname="config")
            env = {"AERIE_OS_SLOT": slot, "AERIE_OS_WORK": os.path.join(d, "work"), "AERIE_OS_STATE": state, "AERIE_OS_OPT": opt,
                   "AERIE_OS_RELEASE": rel}
            r = sh(f"bash {tool}", env)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("is back to before-0.9.1", r.stdout, r.stdout + r.stderr)
            self.assertEqual(who(state), "the restart")
            self.assertEqual(open(os.path.join(state, "logs", "today.log")).read(), "kept")
            self.assertEqual(open(os.path.join(state, ".install-key")).read(), "the key")
            aside = [x for x in os.listdir(os.path.join(state, "backups")) if x.startswith("rolled-back-")]
            self.assertEqual(len(aside), 1)
            self.assertEqual(who(os.path.join(state, "backups", aside[0])), "the newer build")
            self.assertEqual([x for x in os.listdir(os.path.join(d, "work")) if x.startswith("rolled-back-")], [],
                             "the older copy was not needed")
            # This slot reads it now: a second boot puts nothing back.
            self.assertIn("nothing put back", sh(f"bash {tool}", env).stdout)
            # With no copy of the newer build's own, the one from before the slot was written goes back.
            put(state, cur + 1, "0.9.1", "the newer build again")
            r = sh(f"bash {tool}", env)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(who(state), "the day the slot was written")
            self.assertEqual(len([x for x in os.listdir(os.path.join(d, "work")) if x.startswith("rolled-back-")]), 1)

    def test_the_boots_own_settings_reach_the_controller_from_the_esp_and_the_command_line(self):
        # aerieos.env on the ESP and aerieos.debug=1 on
        # the command line land in /run/aerieos-os/env, a short list of
        # names only, which the controller's unit reads if it is there.
        tool = os.path.join(EXTRA, "usr", "lib", "aerieos-os", "env")
        with tempfile.TemporaryDirectory() as d:
            esp = os.path.join(d, "esp"); os.makedirs(esp)
            open(os.path.join(esp, "aerieos.env"), "w").write("# the stick's own\r\nDEBUG_MODE=1\r\nTZ=Europe/Paris\nPATH=/evil\nAERIE_RELEASE_LINE=0.9\nAERIE_RELEASE_CHANNEL=dev\n" + " " * 3000 + "\n")
            c = os.path.join(d, "cmdline"); open(c, "w").write("aerieslot=a quiet\n")
            run = os.path.join(d, "run")
            r = sh(f"bash {tool}", {"AERIE_ESP": esp, "AERIE_OS_RUN": run, "AERIE_CMDLINE": c})
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(open(os.path.join(run, "env")).read().splitlines(), ["TZ=Europe/Paris", "AERIE_RELEASE_LINE=0.9", "AERIE_RELEASE_CHANNEL=dev"],
                             "the file's own DEBUG_MODE is never taken: whoever holds the stick can write it")
            self.assertEqual(open(os.path.join(run, "net")).read(), "", "a stick that names no network settings")
            with open(os.path.join(esp, "aerieos.env"), "a") as f:
                f.write("AERIE_HOSTNAME=tower\nAERIE_NET_ADDRESS=192.0.2.20\nAERIE_NET_DNS=1.1.1.1,9.9.9.9;x\n")
            sh(f"bash {tool}", {"AERIE_ESP": esp, "AERIE_OS_RUN": run, "AERIE_CMDLINE": c})
            self.assertNotIn("AERIE_NET_ADDRESS", open(os.path.join(run, "env")).read(), "the network's keys are not the controller's")
            self.assertEqual(open(os.path.join(run, "net")).read().splitlines(), ["AERIE_HOSTNAME=tower", "AERIE_NET_ADDRESS=192.0.2.20", "AERIE_NET_DNS=1.1.1.1,9.9.9.9x"])
            os.unlink(os.path.join(esp, "aerieos.env"))
            open(c, "w").write("aerieslot=a aerieos.debug=1\n")
            sh(f"bash {tool}", {"AERIE_ESP": esp, "AERIE_OS_RUN": run, "AERIE_CMDLINE": c})
            self.assertEqual(open(os.path.join(run, "env")).read().splitlines(), ["DEBUG_MODE=1"])
            open(c, "w").write("aerieslot=a\n")
            sh(f"bash {tool}", {"AERIE_ESP": esp, "AERIE_OS_RUN": run, "AERIE_CMDLINE": c})
            self.assertEqual(open(os.path.join(run, "env")).read(), "", "off at a start that did not ask")
        # ...and the stick is laid with the file at its fixed 4 KiB behind
        # the marker the stick maker writes --set into.
        lay = read(IMG, "lay-disk")
        self.assertIn('"$MNT/aerieos.env"', lay)
        self.assertIn("# aerieos.env AERIE-STICK-ENV-1", lay)
        # ...and the prepared configuration's 64 KiB, taken off
        # the stick by a root step before the controller starts.
        self.assertIn('"$MNT/aerieos/firstboot.json"', lay)
        self.assertIn("AERIE-FIRSTBOOT-1", lay)
        # ...and the catalog's mirror's 64 MiB.
        self.assertIn('"$MNT/aerieos/catalog-mirror.bin"', lay)
        self.assertIn("BB-MIRROR-1", lay)
        self.assertIn("ExecStart=-/usr/lib/aerieos-os/firstboot-take",
                      read(EXTRA, "usr", "lib", "systemd", "system", "aerieos-os-env.service"))
        self.assertTrue(os.access(os.path.join(EXTRA, "usr", "lib", "aerieos-os", "firstboot-take"), os.X_OK))
        unit = read(EXTRA, "usr", "lib", "systemd", "system", "aerieos-os-env.service")
        self.assertIn("Before=aerieos-controller.service systemd-networkd.service", unit)
        self.assertIn("ExecStart=-/usr/lib/aerieos-os/net", unit)
        self.assertIn("aerieos-os-env.service", read(IMG, "mkosi.postinst"))
        self.assertIn("EnvironmentFile=-/run/aerieos-os/env", read(ROOT, "nodes", "install-controller.sh"))

    def test_the_sticks_network_settings_write_a_network_file_before_dhcps(self):
        # AERIE_NET_ADDRESS and its mask, gateway and DNS become a
        # runtime .network file that sorts before the image's 80-dhcp one;
        # anything that is not an address leaves DHCP standing.
        tool = os.path.join(EXTRA, "usr", "lib", "aerieos-os", "net")
        self.assertTrue(os.access(tool, os.X_OK))
        self.assertIn("80-dhcp.network", read(IMG, "mkosi.postinst"))
        with tempfile.TemporaryDirectory() as d:
            run, nd = os.path.join(d, "run"), os.path.join(d, "network")
            os.makedirs(run)
            env = {"AERIE_OS_RUN": run, "AERIE_NETWORK_DIR": nd, "AERIE_NET_NO_APPLY": "1"}
            out = os.path.join(nd, "10-aerieos-stick.network")

            def boot(lines):
                open(os.path.join(run, "net"), "w").write("".join(x + "\n" for x in lines))
                return sh(f"bash {tool}", env)
            r = boot(["AERIE_HOSTNAME=tower", "AERIE_NET_ADDRESS=192.0.2.20", "AERIE_NET_MASK=255.255.255.0", "AERIE_NET_GATEWAY=192.0.2.1", "AERIE_NET_DNS=1.1.1.1,9.9.9.9"])
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("the hostname is tower", r.stdout)
            self.assertEqual(open(out).read(), "[Match]\nName=en* eth*\n\n[Network]\nAddress=192.0.2.20/24\nGateway=192.0.2.1\nDNS=1.1.1.1\nDNS=9.9.9.9\n")
            boot(["AERIE_NET_ADDRESS=10.0.0.5", "AERIE_NET_MASK=16"])
            self.assertEqual(open(out).read(), "[Match]\nName=en* eth*\n\n[Network]\nAddress=10.0.0.5/16\n", "a mask as its length, no gateway or DNS")
            boot(["AERIE_NET_ADDRESS=10.0.0.5"])
            self.assertIn("Address=10.0.0.5/24", open(out).read(), "24 when the mask is left out")
            for bad in (["AERIE_NET_ADDRESS=10.0.0.300"], ["AERIE_NET_ADDRESS=10.0.0.5", "AERIE_NET_MASK=255.0.255.0"],
                        ["AERIE_NET_ADDRESS=10.0.0.5", "AERIE_NET_MASK=33"], ["AERIE_NET_ADDRESS=10.0.0.5", "AERIE_NET_GATEWAY=router"]):
                boot(["AERIE_NET_ADDRESS=10.0.0.5"])
                r = boot(bad)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertFalse(os.path.exists(out), bad)
                self.assertIn("DHCP stands", r.stderr)
            r = boot(["AERIE_NET_ADDRESS=10.0.0.5", "AERIE_NET_DNS=1.1.1.1,dns.example"])
            self.assertEqual(open(out).read().count("DNS="), 1)
            self.assertIn("dns.example in AERIE_NET_DNS is not an IPv4 address", r.stderr)
            r = boot(["AERIE_HOSTNAME=Not_A_Host"])
            self.assertFalse(os.path.exists(out), "no address, DHCP")
            self.assertIn("is not a hostname", r.stderr)

    @unittest.skipUnless(shutil.which("sfdisk"), "sfdisk is not here")
    def test_the_data_partition_is_found_under_the_initramfs_path_it_was_mounted_by(self):
        # A stick's /var is named /root/dev/sda5 in the mount table, which is
        # no device here: the script gave up on it at every boot and a stick
        # of any size kept its 2 GB. Its own device is what it must test.
        tool = read(EXTRA, "usr", "lib", "aerieos-os", "grow")
        self.assertIn('case "$part" in /root/dev/*) part="${part#/root}"; lead=1 ;; esac', tool)
        self.assertLess(tool.index("ln -s /dev /root/dev"), tool.index('resize2fs "$part"'), "resize2fs needs that path to lead to the device")
        self.assertLess(tool.index('part="${part#/root}"'), tool.index('[ -b "$part" ]'))

    def test_the_data_partition_grows_to_its_disk_up_to_the_cap(self):
        # A stick bigger than the image has its data partition,
        # the last, grown to the disk's end at boot, no further than
        # AERIE_DATA_MAX, and never shrunk; a last partition that is not the
        # data partition is left as it is.
        tool = os.path.join(EXTRA, "usr", "lib", "aerieos-os", "grow")
        self.assertIn("ExecStart=-/usr/lib/aerieos-os/grow", read(EXTRA, "usr", "lib", "systemd", "system", "aerieos-os-env.service"))
        v = shell_vars(os.path.join(IMG, "partitions.sh"))
        with tempfile.TemporaryDirectory() as d:
            run = os.path.join(d, "run"); os.makedirs(run)
            disk = os.path.join(d, "disk.img")

            def lay(mib, data_uuid=v["AERIE_PART_DATA"]):
                with open(disk, "wb") as f:
                    f.truncate(64 << 20)
                table = ("label: gpt\nstart=2048, size=2048, name=bios\nsize=4MiB, name=esp\nsize=4MiB, name=a\nsize=4MiB, name=b\n"
                         f"size=16MiB, uuid={data_uuid}, name=aeriedata\n")
                r = subprocess.run(["sfdisk", "--quiet", disk], input=table, capture_output=True, text=True, check=False)
                self.assertEqual(r.returncode, 0, r.stderr)
                with open(disk, "r+b") as f:
                    f.truncate(mib << 20)       # the image written to a bigger stick

            def grow(cap=""):
                open(os.path.join(run, "env"), "w").write(f"AERIE_DATA_MAX={cap}\n" if cap else "")
                r = sh(f"bash {tool}", {"AERIE_GROW_DISK": disk, "AERIE_OS_RUN": run, "AERIE_PARTITIONS": os.path.join(IMG, "partitions.sh")})
                self.assertEqual(r.returncode, 0, r.stderr)
                t = json.loads(subprocess.run(["sfdisk", "--json", disk], capture_output=True, text=True, check=True).stdout)["partitiontable"]
                return r.stdout, t["partitions"][-1]["size"] // 2048, t["lastlba"]
            lay(256)
            out, mib, last = grow()
            self.assertIn("the data partition is", out)
            self.assertGreater(mib, 200)
            self.assertEqual(last, (256 << 11) - 34, "the backup GPT moved to the disk's end")
            self.assertEqual(grow()[0], "", "nothing to say once it is grown")
            lay(256)
            self.assertEqual(grow("64M")[1], 64)
            self.assertEqual(grow("32M")[1], 64, "never shrunk")
            lay(256)
            out, mib, _ = grow("lots")
            self.assertIn("is not a size", out)
            self.assertGreater(mib, 200, "a cap that is not a size is no cap")
            lay(256, data_uuid="00000000-0000-4000-8000-000000000001")
            out, mib, _ = grow()
            self.assertIn("not the data partition", out)
            self.assertEqual(mib, 16)

    def test_the_console_welcomes_with_the_logo_the_release_and_the_address(self):
        # AerieOS's logo, plain characters a serial console draws and
        # no backslash (an escape in an issue file), opens the installer and
        # sits over every boot's login prompt with the release, the slot and
        # the dashboard's address, the getty's own \\4 standing for this
        # machine's IPv4 address; Debian's own line is blanked.
        lib = os.path.join(EXTRA, "usr", "lib", "aerieos-os")
        logo = read(lib, "logo")
        self.assertTrue(logo.strip())
        self.assertTrue(all(32 <= ord(c) < 127 for c in logo.replace("\n", "")), "plain printable ASCII")
        self.assertNotIn("\\", logo)
        self.assertLessEqual(max(len(x) for x in logo.splitlines()), 72, "inside the installer's box")
        self.assertIn('LOGO="$(cat "$LIB/logo"', read(lib, "installer"))
        self.assertIn("ExecStart=-/usr/lib/aerieos-os/welcome", read(EXTRA, "usr", "lib", "systemd", "system", "aerieos-os-env.service"))
        self.assertEqual(read(EXTRA, "etc", "issue").strip(), "", "Debian's own line goes")
        with tempfile.TemporaryDirectory() as d:
            fake = os.path.join(d, "lib"); os.makedirs(fake)
            shutil.copy(os.path.join(lib, "logo"), fake)
            open(os.path.join(fake, "release"), "w").write("AERIE_OS_VERSION=0.9.0\n")
            open(os.path.join(fake, "slot"), "w").write("#!/bin/sh\necho a\n")
            os.chmod(os.path.join(fake, "slot"), 0o755)
            env_file = os.path.join(d, "controller.env")
            open(env_file, "w").write("DASHBOARD_PORT=8443\n")
            out = os.path.join(d, "issue.d")
            r = sh(f"bash {os.path.join(lib, 'welcome')}", {"AERIE_OS_LIB": fake, "AERIE_ISSUE_DIR": out, "AERIE_CONTROLLER_ENV": env_file})
            self.assertEqual(r.returncode, 0, r.stderr)
            issue = open(os.path.join(out, "10-aerieos.issue")).read()
            self.assertIn("A E R I E O S", issue)
            self.assertIn("AerieOS 0.9.0, slot a", issue)
            self.assertIn("Open http://\\4:8443/ in a browser on this network.", issue)
            # The way in when the dashboard is what does not answer, on
            # the screen itself (the console password needs the dashboard).
            self.assertIn("set a console password on the Nodes page", issue)
            marked = os.path.join(d, "open"); open(marked, "w").close()
            sh(f"bash {os.path.join(lib, 'welcome')}", {"AERIE_OS_LIB": fake, "AERIE_ISSUE_DIR": out, "AERIE_CONTROLLER_ENV": env_file, "AERIE_CONSOLE_OPEN": marked})
            self.assertIn("Until setup is finished, log in here as admin with no password.", open(os.path.join(out, "10-aerieos.issue")).read())
            os.unlink(marked)
            self.assertIn("pick Rescue on the boot menu", issue)
            self.assertIn("journalctl -u aerieos-controller", issue)
            self.assertNotIn("\\", issue.replace("\\4", "").replace("\\\\", ""), "no stray escape in an issue file")
            os.unlink(env_file)
            sh(f"bash {os.path.join(lib, 'welcome')}", {"AERIE_OS_LIB": fake, "AERIE_ISSUE_DIR": out, "AERIE_CONTROLLER_ENV": env_file})
            self.assertIn("http://\\4:7680/", open(os.path.join(out, "10-aerieos.issue")).read(), "the default port without an env file")

    def test_the_disk_is_xz_and_the_stick_variant_runs_from_memory(self):
        # Xz, which the stick maker opens with Python's own
        # library; the stick's disk is the same with aerie_toram=1 set.
        b = read(IMG, "build.sh")
        self.assertIn('xz -q -T0 -6 "$RAW"', b)
        self.assertIn('grub-editenv "$MNT/grub/grubenv" set aerie_toram=1', b)
        self.assertIn("stick.raw.xz", workflows())
        self.assertTrue(os.access(os.path.join(ROOT, "tools", "aerieos-stick.py"), os.X_OK))

    def test_build_sh_says_how_without_root(self):
        r = sh("bash image/build.sh --help")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--tree-only", r.stdout)


class WhatAMachineKeeps(unittest.TestCase):
    """A real first boot and reboot in a VM found these:
    what makes the machine its own node has to last, and the way in at the
    screen has to exist. CI boots an image once, so only this holds them."""

    def read(self, rel):
        with open(os.path.join(REPO, rel), encoding="utf-8") as f:
            return f.read()

    def test_what_first_boot_installs_lasts_a_reboot(self):
        s = self.read("image/mkosi.extra/etc/initramfs-tools/scripts/init-bottom/aerieos-os")
        self.assertIn('"${rootmnt}/usr/local"', s, "the agent, bb-sandbox and bb-session live there (B669)")
        self.assertRegex(s, r"for place in home workspace", "the accounts' homes and the node's workspace")

    def test_a_machine_that_lost_its_agent_takes_it_back(self):
        s = self.read("image/mkosi.extra/usr/lib/systemd/system/aerieos-os-firstboot.service")
        self.assertIn("ConditionPathExists=|!/usr/local/sbin/aerieos-agent", s)
        self.assertIn("ConditionPathExists=|!/etc/aerieos-controller/own-node", s)
        p = self.read("nodes/provision-linux.sh")
        self.assertIn('elif [ -f /etc/aerieos/node.json ]; then', p, "not only where the agent is still there")

    def door(self, d, verb, **env):
        """console-door in a scratch tree, each account tool a stub that logs
        its arguments: the account as the boot leaves it, without being root."""
        lib = os.path.join(REPO, "image/mkosi.extra/usr/lib/aerieos-os")
        bin_ = os.path.join(d, "bin"); os.makedirs(bin_, exist_ok=True)
        for t in ("useradd", "passwd", "usermod", "agetty"):
            with open(os.path.join(bin_, t), "w") as f:
                f.write(f'#!/bin/sh\necho {t} "$@" >> {d}/calls\n')
            os.chmod(os.path.join(bin_, t), 0o755)
        with open(os.path.join(bin_, "getent"), "w") as f:
            f.write(f'#!/bin/sh\ntest -e {d}/have\n')
        os.chmod(os.path.join(bin_, "getent"), 0o755)
        fake = os.path.join(d, "lib"); os.makedirs(fake, exist_ok=True)
        with open(os.path.join(fake, "welcome"), "w") as f:
            f.write(f'#!/bin/sh\necho welcome >> {d}/calls\n')
        os.chmod(os.path.join(fake, "welcome"), 0o755)
        if not os.path.exists(os.path.join(d, "cmdline")):
            open(os.path.join(d, "cmdline"), "w").write("quiet aerieslot=a\n")
        full = {"PATH": f"{bin_}:{os.environ['PATH']}", "AERIE_OS_LIB": fake, "AERIE_CONSOLE_OPEN": f"{d}/open", "AERIE_CONSOLE_HASH": f"{d}/hash",
                "AERIE_OWN_NODE": f"{d}/own", "AERIE_CONSOLE_SUDOERS": f"{d}/sudoers.d/open", "AERIE_CMDLINE": f"{d}/cmdline", **env}
        r = subprocess.run(["bash", os.path.join(lib, "console-door"), verb], env={**os.environ, **full}, capture_output=True, text=True, check=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        p = os.path.join(d, "calls")
        return open(p).read() if os.path.exists(p) else ""

    def test_a_first_boot_opens_the_screen_with_sudo(self):
        with tempfile.TemporaryDirectory() as d:
            calls = self.door(d, "boot")
            self.assertTrue(os.path.exists(f"{d}/open"))
            self.assertIn("useradd -m -s /bin/bash -G sudo admin", calls)
            self.assertIn("passwd -d admin", calls)
            self.assertEqual(open(f"{d}/sudoers.d/open").read(), "admin ALL=(ALL:ALL) NOPASSWD:ALL\n")

    def test_it_stays_open_across_a_reboot_of_a_first_setup(self):
        with tempfile.TemporaryDirectory() as d:
            self.door(d, "boot")
            open(f"{d}/own", "w").close()           # the first boot enrolled it
            open(f"{d}/have", "w").close()
            os.unlink(f"{d}/calls")
            calls = self.door(d, "boot")
            self.assertTrue(os.path.exists(f"{d}/open"))
            self.assertNotIn("useradd", calls)
            self.assertIn("passwd -d admin", calls)

    def test_an_install_already_set_up_never_opens_by_an_update(self):
        with tempfile.TemporaryDirectory() as d:
            open(f"{d}/own", "w").close()
            open(f"{d}/have", "w").close()
            self.assertEqual(self.door(d, "boot"), "")
            self.assertFalse(os.path.exists(f"{d}/open"))
            self.assertFalse(os.path.exists(f"{d}/sudoers.d/open"))

    def test_a_kept_password_means_it_is_shut(self):
        with tempfile.TemporaryDirectory() as d:
            open(f"{d}/hash", "w").write("$6$x\n")
            open(f"{d}/open", "w").close()
            self.assertEqual(self.door(d, "boot"), "")
            self.assertFalse(os.path.exists(f"{d}/open"))

    def test_the_iso_installer_does_not_open_it(self):
        with tempfile.TemporaryDirectory() as d:
            open(f"{d}/cmdline", "w").write("quiet bbinstaller=1\n")
            self.assertEqual(self.door(d, "boot"), "")
            self.assertFalse(os.path.exists(f"{d}/open"))

    def test_closing_locks_admin_takes_sudo_away_and_redraws(self):
        with tempfile.TemporaryDirectory() as d:
            self.door(d, "boot")
            open(f"{d}/have", "w").close()
            calls = self.door(d, "close")
            self.assertFalse(os.path.exists(f"{d}/open"))
            self.assertFalse(os.path.exists(f"{d}/sudoers.d/open"))
            self.assertIn("usermod -L admin", calls)
            self.assertIn("welcome", calls)
            self.assertIn("agetty --reload", calls)

    def test_closing_for_a_password_does_not_lock_it(self):
        with tempfile.TemporaryDirectory() as d:
            open(f"{d}/open", "w").close()
            open(f"{d}/hash", "w").write("$6$x\n")
            open(f"{d}/have", "w").close()
            self.assertNotIn("usermod", self.door(d, "close"))

    def test_the_boot_opens_it_before_the_welcome_and_the_image_has_no_ssh_server(self):
        s = self.read("image/mkosi.extra/usr/lib/systemd/system/aerieos-os-env.service")
        self.assertLess(s.index("console-door boot"), s.index("aerieos-os/welcome"))
        self.assertNotIn("openssh-server", self.read("image/mkosi.conf"))

    def test_the_console_can_log_in(self):
        self.assertRegex(self.read("image/mkosi.conf"), r"(?m)^\s+login$", "agetty has nothing to run without it (B668)")

    def test_libvirt_has_no_socket_that_needs_certificates(self):
        self.assertIn("mask libvirtd-tls.socket libvirtd-tcp.socket", self.read("image/mkosi.postinst"), "B674")


if __name__ == "__main__":
    unittest.main()
