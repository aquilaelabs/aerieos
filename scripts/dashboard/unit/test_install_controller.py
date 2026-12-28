"""A controller installed bare metal: nodes/install-controller.sh
is built on the provisioner's core (sourced, not copied), lays a release out
by the Dockerfile's own COPY lines so the image and the install cannot
drift, gives every process the environment the image's ENV gives the
container, writes the env file from a template that carries every setting
compose passes, and updates the way an image pull does: the new release's
own state gate asked first, the one before kept, and a new release that
does not come up going back to it by itself, the copy the newer build took
before it migrated put back; never a roll back by hand."""
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import product  # noqa: E402  (the product's names)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
INSTALLER = os.path.join(ROOT, "nodes", "install-controller.sh")
DASH = os.path.join(ROOT, "scripts", "dashboard")
SNAPS = os.path.join(DASH, "test", "upgrade")


def sh(body, env=None, root=""):
    """bash with the installer sourced for its functions, under a scratch
    prefix; nothing is root, and nothing outside the prefix is written."""
    pre = f'set -euo pipefail\nAERIE_CONTROLLER_LIB=1 . "{INSTALLER}"\n'
    e = {**os.environ, "AERIE_INSTALL_ROOT": root, "NO_FETCH": "1", **(env or {})}
    return subprocess.run(["bash", "-c", pre + body], capture_output=True, text=True, timeout=120,
                          check=False, env=e)


def dockerfile():
    return open(os.path.join(ROOT, "Dockerfile"), encoding="utf-8").read()


class BuiltOnTheProvisioner(unittest.TestCase):
    def test_its_core_is_sourced_and_nothing_runs(self):
        r = sh('load_core; echo "fam=$FAMILY init=$INIT"; '
               'for f in pkg_refresh pkg pkg_names docker_install svc_install svc_stop svc_restart '
               'preflight in_container docker_suite; do declare -F "$f" >/dev/null || echo "missing $f"; done')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("missing", r.stdout)
        self.assertRegex(r.stdout, r"fam=[a-z]+ init=")
        # Sourced, the provisioner asks nothing and checks nothing: no help
        # printed, no "run this with sudo", no "checking this machine".
        self.assertNotIn("usage:", r.stdout + r.stderr)
        self.assertNotIn("sudo", r.stderr)
        self.assertNotIn("checking this machine", r.stdout)

    def test_the_provisioner_run_is_as_it_was(self):
        r = subprocess.run(["bash", os.path.join(ROOT, "nodes", "provision-linux.sh")], capture_output=True,
                           text=True, timeout=30, check=False)
        self.assertEqual(r.returncode, 0)
        self.assertIn("usage: sudo bash provision-linux.sh", r.stdout)

    def test_the_container_refusal_is_the_provisioners_test(self):
        text = open(INSTALLER, encoding="utf-8").read()
        self.assertIn("if in_container; then", text)
        self.assertIn("in_container() {", open(os.path.join(ROOT, "nodes", "provision-linux.sh"), encoding="utf-8").read())

    def test_with_no_arguments_it_says_how_and_changes_nothing(self):
        r = subprocess.run(["bash", INSTALLER], capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(r.returncode, 0)
        self.assertIn("usage: sudo bash install-controller.sh ACTION", r.stdout)

    def test_alternatives_take_the_first_that_installs(self):
        r = sh('pkg() { echo "try $1" >&3; [ "$1" = python3 ]; }; entry_install "python3.12|python3" 3>&1 && echo got')
        self.assertEqual(r.stdout.split(), ["try", "python3.12", "try", "python3", "got"])
        r = sh('pkg() { return 1; }; entry_install "a|b" || echo none')
        self.assertEqual(r.stdout.strip(), "none")


class LaidOutAsTheImage(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)

    def test_every_copy_line_lands_where_the_image_puts_it(self):
        rel = os.path.join(self.root, "opt", "aerieos-releases", "1.2.3")
        os.makedirs(os.path.dirname(rel))
        began = time.time() - 1
        r = sh(f'lay_out "{ROOT}" "{rel}" 1.2.3 abc123', root=self.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        copies = re.findall(r"^COPY (\S+) (/opt/aerieos\S*)$", dockerfile(), re.M)
        self.assertGreater(len(copies), 10)
        for src, dest in copies:
            where = rel + dest[len("/opt/aerieos"):]
            if src.endswith("/"):
                for name in os.listdir(os.path.join(ROOT, src)):
                    self.assertTrue(os.path.lexists(os.path.join(where, name)), (src, name))
            elif "*" in src:
                self.assertTrue(os.listdir(where), src)
            else:
                self.assertTrue(os.path.isfile(where), (src, dest))
        self.assertTrue(os.access(os.path.join(rel, "scripts", "host-boot.sh"), os.X_OK))
        self.assertTrue(os.access(os.path.join(rel, "scripts", "aerie"), os.X_OK))
        for f in ("nodes/install-controller.sh", "config/controller.env", "Dockerfile"):
            self.assertTrue(os.path.isfile(os.path.join(rel, f)), f)
        env = open(os.path.join(rel, "build.env"), encoding="utf-8").read()
        self.assertIn("AERIE_VERSION=1.2.3\n", env)
        self.assertIn("AERIE_IMAGE_REV=abc123\n", env)
        self.assertFalse(os.path.exists(rel + ".partial"))
        # ...with the scripts' bytecode made here, as the image makes it,
        # and not copied from the tree's (cp -a keeps its old time).
        cache = os.path.join(rel, "scripts", "dashboard", "__pycache__")
        made = [n for n in os.listdir(cache) if n.startswith("server.") and n.endswith(".pyc")]
        self.assertTrue(made)
        self.assertGreaterEqual(os.path.getmtime(os.path.join(cache, made[0])), began)

    def test_flip_keeps_the_one_before(self):
        rels = os.path.join(self.root, "opt", "aerieos-releases")
        for v in ("1.0", "1.1", "1.2", "1.3", "1.4"):
            os.makedirs(os.path.join(rels, v))
        r = sh(f'for v in 1.0 1.1 1.2 1.3 1.4; do flip "{rels}/$v"; touch -d "@$((1700000000 + ${{v#1.}}))" "{rels}/$v"; done; '
               f'flip "{rels}/1.0"; prune; readlink "$OPT"; readlink "$RELEASES/.previous"; ls "$RELEASES"',
               root=self.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout.split()
        self.assertEqual(out[0], f"{rels}/1.0")
        self.assertEqual(out[1], f"{rels}/1.4")
        # The one in use and the one before, and the newest three, are kept.
        self.assertEqual(sorted(out[2:]), ["1.0", "1.2", "1.3", "1.4"])

    def test_a_checkout_is_stamped_as_ci_stamps_an_image(self):
        r = sh(f'tree_stamp "{ROOT}"')
        ver, rev = r.stdout.split()
        target = open(os.path.join(ROOT, "VERSION"), encoding="utf-8").read().strip()
        # A commit with a dev tag on it is stamped as the tag, with no commit.
        self.assertTrue(ver == target or re.fullmatch(re.escape(target) + r"-dev\.\d+(\+[0-9a-f]{7})?", ver), ver)
        self.assertRegex(rev, r"^[0-9a-f]{40}$")

    def test_a_release_archive_is_stamped_by_its_version_and_header(self):
        t = os.path.join(self.root, "tree")
        os.makedirs(t)
        with open(os.path.join(t, "VERSION"), "w") as f:
            f.write("0.9.0\n")
        with open(os.path.join(t, ".release-rev"), "w") as f:
            f.write("f" * 40 + "\n")
        r = sh(f'tree_stamp "{t}"')
        self.assertEqual(r.stdout.split(), ["0.9.0", "f" * 40])

    def test_a_bundle_that_says_its_own_version_is_stamped_with_it(self):
        # Two dev builds of one release carry the same VERSION file; what
        # tells them apart is the bundle's own word.
        stamps = []
        for n, build in enumerate(("0.9.0-dev.6645", "v0.9.0-dev.6665")):
            t = os.path.join(self.root, f"bundle{n}")
            os.makedirs(t)
            for name, text in (("VERSION", "0.9.0"), (".release-rev", str(n) * 40), (".release-version", build)):
                with open(os.path.join(t, name), "w") as f:
                    f.write(text + "\n")
            stamps.append(sh(f'tree_stamp "{t}"').stdout.split())
        self.assertEqual(stamps, [["0.9.0-dev.6645", "0" * 40], ["0.9.0-dev.6665", "1" * 40]])
        # ...and a word that is no version is not taken for one.
        with open(os.path.join(t, ".release-version"), "w") as f:
            f.write("0.9.0; rm -rf /\n")
        self.assertEqual(sh(f'tree_stamp "{t}"').stdout.split()[0], "0.9.0")

    def test_a_stamp_that_says_no_build_gives_way_to_a_dev_build_of_its_number(self):
        opt = os.path.join(self.root, "opt", "aerieos")
        os.makedirs(opt, exist_ok=True)
        env = os.path.join(opt, "build.env")

        def says(cur, ver, stamp=""):
            with open(env, "w") as f:
                f.write(f"AERIE_VERSION={cur}\n{stamp}")
            return sh(f'stamp_cannot_say "{cur}" "{ver}"', root=self.root).returncode == 0

        # Laid out by an installer that read VERSION alone: no AERIE_STAMP line.
        self.assertTrue(says("0.9.0", "0.9.0-dev.6700"))
        # The same number from another commit is still not laid out over itself,
        self.assertFalse(says("0.9.0", "0.9.0"))
        # a dev build of another release is held to the order,
        self.assertFalse(says("0.9.0", "0.8.2-dev.5"))
        self.assertFalse(says("0.9.0", "0.9.1-dev.3"))
        # a stamp that names its build is believed,
        self.assertFalse(says("0.9.0-dev.6665", "0.9.0-dev.6700"))
        # and so is one this installer wrote: 0.9.0 itself never moves back to its dev builds.
        self.assertFalse(says("0.9.0", "0.9.0-dev.6700", "AERIE_STAMP=2\n"))

    def test_the_stamp_written_here_says_its_format(self):
        src = open(INSTALLER, encoding="utf-8").read()
        self.assertIn("printf 'AERIE_STAMP=2\\n'", src)
        self.assertIn('if stamp_cannot_say "$cur" "$ver"; then', src)

    def test_novnc_is_laid_out_from_the_file_the_trees_table_pins(self):
        # lay_out with the tree's pin-fetch stood in: what it is asked for
        # is noVNC's row of the tree's own table, the version it prints
        # names the folders taken out of the archive, and a file that is
        # not the pinned one leaves no noVNC and says so.
        tree = os.path.join(self.root, "tree")
        for d in ("scripts/lib", "config", "nodes"):
            os.makedirs(os.path.join(tree, d))
        names = [*(f"config/f{i}" for i in range(6)), "nodes/provision-linux.sh"]
        for name in (*names, "config/controller.env", "config/image-tools.json", "nodes/install-controller.sh"):
            with open(os.path.join(tree, name), "w") as f:
                f.write("x\n")
        with open(os.path.join(tree, "Dockerfile"), "w") as f:
            f.write("FROM x\nCOPY scripts/ /opt/aerieos/scripts/\n" + "".join(f"COPY {n} /opt/aerieos/{n}\n" for n in names))
        src = os.path.join(self.root, "noVNC-9.9.9")
        for part in ("core", "vendor"):
            os.makedirs(os.path.join(src, part))
        for name in ("core/rfb.js", "vendor/x.js", "vnc_lite.html", "LICENSE.txt", "README.md"):
            with open(os.path.join(src, name), "w") as f:
                f.write("x\n")
        subprocess.run(["tar", "czf", os.path.join(self.root, "novnc.tgz"), "-C", self.root, "noVNC-9.9.9"], check=True)
        fake = os.path.join(tree, "scripts", "lib", "pin-fetch")
        with open(fake, "w") as f:
            f.write(f'#!/bin/bash\necho "$*" >> "{self.root}/asked"\n[ -z "${{REFUSE:-}}" ] || {{ echo "pin-fetch: not the pinned file" >&2; exit 1; }}\ncp "{self.root}/novnc.tgz" "$4"\necho 9.9.9\n')
        rel = os.path.join(self.root, "opt", "aerieos-releases", "1.2.3")
        os.makedirs(os.path.dirname(rel))
        r = sh(f'lay_out "{tree}" "{rel}" 1.2.3 abc123', env={"NO_FETCH": "0"}, root=self.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(open(os.path.join(self.root, "asked")).read().split()[:3], [os.path.join(tree, "config", "image-tools.json"), "novnc", "linux/amd64"])
        self.assertEqual(sorted(os.listdir(os.path.join(rel, "novnc"))), ["LICENSE.txt", "core", "vendor", "vnc_lite.html"])
        self.assertFalse(os.path.exists(os.path.join(rel, "novnc.tar.gz")))
        r = sh(f'lay_out "{tree}" "{rel}" 1.2.3 abc123', env={"NO_FETCH": "0", "REFUSE": "1"}, root=self.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(os.path.join(rel, "novnc")))
        self.assertIn("noVNC did not download or was not its pinned file", r.stderr + r.stdout)


class TheEnvironment(unittest.TestCase):
    # What the image's ENV sets that a machine of its own has no use for:
    # apt's, the container's ids, and the docker-exec wrappers' folder.
    CONTAINER_ALONE = {"DEBIAN_FRONTEND", "PUID", "PGID"}
    # Written per release into build.env, as the image stamps them.
    STAMPED = {"AERIE_IMAGE_REV", "AERIE_IMAGE_BUILT", "AERIE_VERSION"}

    def test_every_env_the_image_sets_is_set_here(self):
        names = set(re.findall(r"(?:^ENV |^\s+)([A-Z_][A-Z0-9_]*)=", dockerfile(), re.M))
        names -= {"PIPX_HOME", "PIPX_BIN_DIR"}           # a RUN line's own, not an ENV
        host = open(os.path.join(ROOT, "scripts", "lib", "host-env.sh"), encoding="utf-8").read()
        exported = set(re.findall(r"\b([A-Z_][A-Z0-9_]*)=", host.split("set +a", 1)[1]))
        missing = names - exported - self.CONTAINER_ALONE - self.STAMPED
        self.assertEqual(missing, set())

    def test_the_settings_reach_every_process(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "controller.env")
            with open(p, "w") as f:
                f.write('DASHBOARD_STATE=/x/config\nDASHBOARD_PORT=7700\nBANNER_TEXT="Back at six"\nAERIE_INSTALL=bare-metal\n')
            r = subprocess.run(["bash", "-c", f'. "{ROOT}/scripts/lib/host-env.sh"; '
                                'echo "$DASHBOARD_STATE|$DASHBOARD_PORT|$BANNER_TEXT|$AERIE_INSTALL|$WORKSPACE|$PATH"'],
                               capture_output=True, text=True, timeout=30, check=False,
                               env={"AERIE_CONTROLLER_ENV": p, "PATH": "/usr/bin:/bin"})
            state, port, banner, kind, ws, path = r.stdout.strip().split("|")
            self.assertEqual((state, port, banner, kind, ws),
                             ("/x/config", "7700", "Back at six", "bare-metal", "/srv/aerieos/projects"))
            self.assertTrue(path.startswith("/usr/local/lib/aerieos-controller/bin:"))

    def test_the_template_carries_every_setting_compose_passes(self):
        compose = open(os.path.join(ROOT, "docker-compose.yml"), encoding="utf-8").read()
        svc = compose.split("\n  aerie-workshop:", 1)[1]
        passed = {a for a, b in re.findall(r"^\s+([A-Z][A-Z0-9_]+):\s*\$\{([A-Z][A-Z0-9_]+)", svc, re.M) if a == b}
        tmpl = open(os.path.join(ROOT, "config", "controller.env"), encoding="utf-8").read()
        have = set(re.findall(r"^([A-Z][A-Z0-9_]+)=", tmpl, re.M))
        alone = set(re.search(r"Not here, the container's alone: ([A-Z_ ]+)", tmpl).group(1).split())
        self.assertEqual(passed - have - alone, set())
        self.assertEqual(alone & have, set())

    def test_the_env_file_is_written_once_and_kept(self):
        with tempfile.TemporaryDirectory() as d:
            stubs = 'chown() { :; }; id() { echo root; }; '
            r = sh(stubs + 'install -d "$ETC"; WORKSPACE_DIR=/data/projects; PORT=7700; env_file; '
                   'echo "BANNER_TEXT=\\"mine\\"" >> "$ENV_FILE"; env_file; cat "$ENV_FILE"', root=d)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("WORKSPACE=/data/projects\n", r.stdout)
            self.assertIn("DASHBOARD_PORT=7700\n", r.stdout)
            self.assertIn('BANNER_TEXT="mine"\n', r.stdout)
            self.assertNotIn("Added by an update", r.stdout)

    def test_an_update_adds_what_a_newer_template_has(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "etc", "aerieos-controller"))
            with open(os.path.join(d, "etc", "aerieos-controller", "controller.env"), "w") as f:
                f.write("TZ=Europe/Paris\n")
            r = sh('chown() { :; }; id() { echo root; }; env_file; cat "$ENV_FILE"', root=d)
            self.assertIn("TZ=Europe/Paris\n", r.stdout)
            self.assertIn("# Added by an update, at its default:\n# DASHBOARD_PORT=7680\n", r.stdout)


class TheWall(unittest.TestCase):
    """What the installer writes for bb-session: every folder of
    the controller's the env file names, each once and none inside another,
    and no loopback port: the controller keeps none that answers without a
    sign-in, so the table an earlier install wrote is not written again."""

    def test_written_from_the_env_file(self):
        with tempfile.TemporaryDirectory() as d:
            etc = os.path.join(d, "etc", "aerieos-controller")
            os.makedirs(etc)
            with open(os.path.join(etc, "controller.env"), "w") as f:
                f.write(f"DASHBOARD_STATE={d}/var/lib/aerieos-controller/config\n"
                        f"BUILDER_HOME={d}/var/lib/aerieos-controller/home\n"
                        "SDK_ROOT=/mnt/sdk/\nWORKSPACE=/srv/aerieos/projects\n"
                        f"AERIE_SECRETS_DIR={d}/etc/aerieos-controller/secrets\n"
                        "SSH_AUTH_SOCK=/run/aerieos-controller/ssh-agent.sock\n")
            r = sh('JOBS_USER=bb; echo old > "$WALL_NFT"; wall_write; cat "$WALL_FILE"; [ -e "$WALL_NFT" ] || echo "no nft"', root=d)
            self.assertEqual(r.returncode, 0, r.stderr)
            cover = re.search(r"^COVER=(.*)$", r.stdout, re.M).group(1).split(":")
            self.assertEqual(sorted(cover), sorted([
                f"{d}/var/lib/aerieos-controller", f"{d}/etc/aerieos-controller",
                # The run folder and the key file under every name a boot has made them by.
                *(f"/run/{s}{end}" for s in (product.SLUG, *product.EARLIER_SLUGS) for end in ("", "-key")),
                "/run/aerieos-controller", "/mnt/sdk", "/srv/aerieos/projects"]))
            self.assertIn("ACCOUNT=aerieos\nJOBS_USER=bb\n", r.stdout)
            self.assertIn("PORTS=\n", r.stdout)
            self.assertIn("no nft", r.stdout)

    def test_the_table_is_the_one_bb_session_asks_for(self):
        text = open(os.path.join(ROOT, "nodes", "bb-session"), encoding="utf-8").read()
        # Both name the table by the slug it was made with, from the table's words.
        self.assertIn('WALL_TABLES = tuple(f"{s}_wall" for s in (SLUG, *EARLIER_SLUGS))', text)
        self.assertIn('WALL = "/etc/bb-session.wall"', text)
        inst = open(INSTALLER, encoding="utf-8").read()
        self.assertIn('nft delete table inet "${s}_wall"', inst)
        self.assertIn('WALL_FILE="$P/etc/bb-session.wall"', inst)

    def test_the_wall_is_up_before_the_node_enrolls(self):
        text = open(INSTALLER, encoding="utf-8").read()
        body = text[text.index("cmd_install() {"):]
        body = body[:body.index("\n}\n")]
        self.assertLess(body.index("wall_write"), body.index("own_node"))


class TheMachinesAddress(unittest.TestCase):
    """The address its own node reaches the controller at: found on a
    network with no way out, asked for again at the first boot, and
    followed at a later boot when it moved."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.bin = os.path.join(self.root, "bin")
        os.makedirs(self.bin)

    def tool(self, name, body):
        path = os.path.join(self.bin, name)
        with open(path, "w") as f:
            f.write("#!/bin/bash\n" + body)
        os.chmod(path, 0o755)
        return path

    def run_sh(self, body, **env):
        return sh(body, {"PATH": self.bin + os.pathsep + os.environ["PATH"], **env}, self.root)

    ADDRS = ("1: lo    inet 127.0.0.1/8 scope host lo\\n"
             "3: docker0    inet 172.17.0.1/16 brd 172.17.255.255 scope global docker0\\n"
             "4: br-0a1b2c    inet 172.18.0.1/16 scope global br-0a1b2c\\n"
             "2: enp3s0    inet 10.20.0.7/24 brd 10.20.0.255 scope global dynamic enp3s0\\n")

    def test_the_address_a_route_out_leaves_from(self):
        self.tool("ip", 'case "$*" in *"route get"*) echo "1.1.1.1 via 192.168.1.1 dev eth0 src 192.168.1.20 uid 0";; esac\n')
        r = self.run_sh("lan_ip")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "192.168.1.20"), r.stderr)

    def test_a_network_with_no_gateway_still_has_an_address(self):
        self.tool("ip", f'case "$*" in *"route get"*) echo "RTNETLINK answers: Network is unreachable" >&2; exit 2;; '
                        f'*"addr show"*) printf "{self.ADDRS}";; esac\n')
        r = self.run_sh("lan_ip")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "10.20.0.7"), "the interface's own, never a bridge this machine made")

    def test_no_address_is_said_as_none(self):
        self.tool("ip", "exit 2\n")
        r = self.run_sh('lan_ip || echo "rc=$?"; echo "at $(lan_ip || echo localhost)"')
        self.assertEqual(r.stdout.split("\n")[:2], ["rc=1", "at localhost"])

    def test_the_first_boot_asks_again_inside_its_unit(self):
        body = ('n=0; own_node() { n=$((n + 1)); echo "try $n"; [ "$n" -ge 3 ]; }; wait_up() { return 0; }; wall_write() { :; }; '
                'load_core() { :; }; id() { echo 0; }; ENV_FILE="$AERIE_INSTALL_ROOT/env"; : > "$ENV_FILE"; cmd_firstboot')
        r = self.run_sh(body, AERIE_FIRSTBOOT_WAIT="0", AERIE_FIRSTBOOT_TRIES="5")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([ln for ln in r.stdout.splitlines() if ln.startswith("try ")], ["try 1", "try 2", "try 3"])
        self.assertIn("this machine is its controller's node", r.stdout)
        r = self.run_sh(body, AERIE_FIRSTBOOT_WAIT="0", AERIE_FIRSTBOOT_TRIES="2")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("in 2 tries", r.stderr)
        self.assertIn("runs again at the next boot", r.stderr)

    def follow(self, agent_body, ip="10.20.0.9"):
        self.tool("ip", f'case "$*" in *"route get"*) echo "1.1.1.1 via 10.20.0.1 dev eth0 src {ip}";; esac\n')
        agent = self.tool("agent", f'echo "$@" >> "{self.root}/asked"\n{agent_body}\n')
        prov = os.path.join(self.root, "opt", "aerieos", "nodes")
        os.makedirs(prov, exist_ok=True)
        with open(os.path.join(prov, "provision-linux.sh"), "w") as f:
            f.write(f'echo "provisioned $*" >> "{self.root}/asked"\n')
        return self.run_sh('load_core() { :; }; svc_restart() { echo "restarted $1" >> "$AERIE_INSTALL_ROOT/asked"; }; '
                           'mkdir -p "$(dirname "$OWN_MARK")"; [ -z "${MARK:-}" ] || echo "$MARK" > "$OWN_MARK"; '
                           'cmd_own_follow; echo "rc=$? mark=$(cat "$OWN_MARK" 2>/dev/null)"', AERIE_AGENT_BIN=agent, **self.env)

    env = {}

    def asked(self):
        try:
            with open(os.path.join(self.root, "asked")) as f:
                return f.read().splitlines()
        except OSError:
            return []

    def test_a_machine_whose_address_moved_takes_its_node_with_it(self):
        self.env = {"MARK": "http://10.20.0.7:7680"}
        r = self.follow("echo changed")
        self.assertIn("rc=0 mark=http://10.20.0.9:7680", r.stdout, r.stderr)
        got = self.asked()
        self.assertEqual(got[0], "record own-address 10.20.0.9")
        self.assertRegex(got[1], r"^provisioned --user \S+ --beside-controller", "the session port's rule is written for the new address, and the "
                                                                                  "provisioner handed no session account nobody named: it goes on with the node's own")
        self.assertEqual(got[2], "restarted aerieos-agent")

    def test_the_same_address_changes_nothing_and_says_nothing(self):
        self.env = {"MARK": "http://10.20.0.9:7680"}
        r = self.follow("exit 0")
        self.assertEqual(r.stdout.strip(), "rc=0 mark=http://10.20.0.9:7680")
        self.assertEqual(self.asked(), ["record own-address 10.20.0.9"])

    def test_a_refusal_by_the_agent_leaves_the_node_where_it_was(self):
        self.env = {"MARK": "http://10.20.0.7:7680"}
        r = self.follow('echo "10.20.0.9 is not an address this machine holds" >&2; exit 1')
        self.assertIn("rc=0 mark=http://10.20.0.7:7680", r.stdout)
        self.assertIn("was not pointed at 10.20.0.9", r.stderr)
        self.assertEqual(len(self.asked()), 1)

    def test_a_machine_that_is_not_its_own_node_is_never_asked(self):
        r = self.follow("echo changed")
        self.assertIn("rc=0 mark=", r.stdout)
        self.assertEqual(self.asked(), [])


class TheImagesOtherTools(unittest.TestCase):
    def test_everything_the_image_fetches_is_fetched_here_too(self):
        text = open(INSTALLER, encoding="utf-8").read()
        body = text[text.index("extras() {"):text.index("\n}\n", text.index("extras() {"))]
        for tool in ("hadolint", "yq", "actionlint", "ruff", "uv", "mise", "playwright", "web-ext", "cloudflared"):
            self.assertIn(tool, dockerfile(), tool)
            self.assertIn(tool, body, tool)
        self.assertNotIn("ttyd", text)
        self.assertIn("novnc", dockerfile())
        self.assertIn(" novnc linux/amd64 ", text)


class Updates(unittest.TestCase):
    """The update's gate is the new release's own stateversion.py, asked of
    every release's /config snapshot the upgrade suite starts on."""

    def unpack(self, ver, d):
        with tarfile.open(os.path.join(SNAPS, ver, "config.tar.gz")) as t:
            t.extractall(d, filter="data")
        return os.path.join(d, "config")

    def gate(self, state, d, ver="9.9.9"):
        envf = os.path.join(d, "controller.env")
        with open(envf, "w") as f:
            f.write(f"DASHBOARD_STATE={state}\n")
        return sh(f'ENV_FILE="{envf}"; gate "{ROOT}" {ver}')

    def test_the_state_is_the_services_own_when_the_env_file_names_none(self):
        # An empty answer had the gate read the current directory.
        with tempfile.TemporaryDirectory() as d:
            envf = os.path.join(d, "controller.env")
            open(envf, "w").write("PORT=7680\n")
            r = sh(f'ENV_FILE="{envf}"; state_dir', root=d)
            self.assertEqual(r.stdout, os.path.join(d, "var/lib/aerieos-controller/config"), r.stderr)
            open(envf, "w").write("DASHBOARD_STATE=relative/x\n")
            r = sh(f'ENV_FILE="{envf}"; state_dir', root=d)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("not a path from /", r.stderr)

    def test_every_supported_release_is_one_an_update_starts_on(self):
        vers = sorted(os.listdir(SNAPS))
        self.assertGreaterEqual(len(vers), 1)
        floor = int(re.search(r"^SUPPORTED_FROM = (\d+)$", open(os.path.join(DASH, "stateversion.py"), encoding="utf-8").read(), re.M).group(1))
        for ver in vers:
            with open(os.path.join(SNAPS, ver, "manifest.json"), encoding="utf-8") as f:
                state = json.load(f)["state"]
            with tempfile.TemporaryDirectory() as d:
                r = self.gate(self.unpack(ver, d), d)
                if state < floor:
                    self.assertEqual(r.returncode, 78, (ver, r.stderr))
                    self.assertIn("install fresh", r.stderr)
                else:
                    self.assertEqual(r.returncode, 0, (ver, r.stderr))

    def test_a_state_newer_than_the_release_changes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            state = self.unpack(sorted(os.listdir(SNAPS))[-1], d)
            with open(os.path.join(state, "state.json"), "w") as f:
                json.dump({"state": 9999, "by": "99.0.0"}, f)
            r = self.gate(state, d)
            self.assertEqual(r.returncode, 78)
            self.assertIn("Downgrades are not supported", r.stderr)

    def test_the_update_asks_the_gate_before_anything_moves(self):
        text = open(INSTALLER, encoding="utf-8").read()
        body = text[text.index("cmd_update() {"):]
        body = body[:body.index("\n}\n")]
        self.assertLess(body.index('gate "$t" "$ver"'), body.index("lay_out "))
        self.assertLess(body.index("lay_out "), body.index("flip "))


class NeverOnTheImage(unittest.TestCase):
    """An AerieOS image takes its updates whole, into the other slot: the
    installer's own update is refused there before anything is read."""

    def test_an_update_is_refused_on_a_machine_that_runs_the_image(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, "usr", "lib", "aerieos-os"))
        r = sh("RELEASE=v9.9.9; cmd_update", root=d)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("runs the AerieOS image, which is updated whole", r.stderr)
        self.assertNotIn("fetching", r.stdout)

    def test_staging_the_image_and_its_boots_never_ask_for_an_update(self):
        # What builds the image and what its boots run are other verbs.
        with open(INSTALLER, encoding="utf-8") as f:
            src = f.read()
        for fn in ("cmd_stage", "cmd_firstboot", "cmd_own_follow"):
            body = re.search(rf"^{fn}\(\) \{{\n.*?^\}}\n", src, re.S | re.M).group(0)
            self.assertNotIn("cmd_update", body, fn)
        units = os.path.join("mkosi.extra", "usr", "lib", "systemd", "system")
        for part in ("mkosi.postinst", os.path.join(units, "aerieos-os-firstboot.service"), os.path.join(units, "aerieos-os-own-node.service")):
            with open(os.path.join(ROOT, "image", part), encoding="utf-8") as f:
                self.assertNotIn("--update", f.read(), part)


class Rollback(unittest.TestCase):
    def run_sv(self, *argv):
        return subprocess.run(["python3", os.path.join(DASH, "stateversion.py"), *argv], capture_output=True,
                              text=True, timeout=60, check=False)

    def test_the_copy_before_the_migration_is_put_back(self):
        with tempfile.TemporaryDirectory() as state:
            # What a newer build left: the state moved on, a record it added,
            # a log, and the copy it took before it migrated.
            for name, text in (("state.json", '{"state": 7, "by": "2.0.0"}'), ("users.json", "new"),
                               ("added-by-2.json", "x"), ("logs/aerieos.log", "log")):
                os.makedirs(os.path.dirname(os.path.join(state, name)), exist_ok=True)
                with open(os.path.join(state, name), "w") as f:
                    f.write(text)
            before = os.path.join(state, "backups", "before-2.0.0")
            os.makedirs(os.path.join(before, "signing"))
            for name, text in (("state.json", '{"state": 3, "by": "1.0.0"}'), ("users.json", "old")):
                with open(os.path.join(before, name), "w") as f:
                    f.write(text)
            with open(os.path.join(before, "NOT-COPIED.txt"), "w") as f:
                f.write("Left out of this copy, unreadable to the dashboard's account:\n  signing/key.jks\n")
            os.makedirs(os.path.join(state, "signing"))
            with open(os.path.join(state, "signing", "key.jks"), "w") as f:
                f.write("root's")
            r = self.run_sv("restore", state, "2.0.0")
            self.assertEqual(r.returncode, 0, r.stderr)
            read = lambda *p: open(os.path.join(state, *p), encoding="utf-8").read()  # noqa: E731
            self.assertEqual(read("users.json"), "old")
            self.assertIn('"state": 3', read("state.json"))
            self.assertFalse(os.path.exists(os.path.join(state, "added-by-2.json")))
            self.assertEqual(read("logs", "aerieos.log"), "log")           # left out on purpose, left
            self.assertEqual(read("signing", "key.jks"), "root's")           # unreadable to the copy, kept
            aside = [d for d in os.listdir(os.path.join(state, "backups")) if d.startswith("rolled-back-")]
            self.assertEqual(len(aside), 1)
            self.assertTrue(os.path.isfile(os.path.join(state, "backups", aside[0], "added-by-2.json")))
            self.assertFalse(os.path.exists(os.path.join(state, "NOT-COPIED.txt")))

    def test_no_copy_moves_nothing(self):
        with tempfile.TemporaryDirectory() as state:
            with open(os.path.join(state, "users.json"), "w") as f:
                f.write("now")
            r = self.run_sv("restore", state, "2.0.0")
            self.assertEqual(r.returncode, 1)
            self.assertIn("no copy", r.stderr)
            self.assertEqual(os.listdir(state), ["users.json"])

    def test_going_back_restores_only_when_the_older_build_refuses(self):
        text = open(INSTALLER, encoding="utf-8").read()
        body = text[text.index("back_to_previous() {"):]
        body = body[:body.index("\n}\n")]
        self.assertIn('if ! gate "$prev" "$oldver"', body)
        self.assertLess(body.index("svc_stop"), body.index("restore"))
        self.assertLess(body.index("restore"), body.index('flip "$prev"'))

    def test_there_is_no_roll_back_by_hand(self):
        # A release moves forward only.
        text = open(INSTALLER, encoding="utf-8").read()
        self.assertNotIn("--rollback", text)
        r = subprocess.run(["bash", INSTALLER, "--rollback"], capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("unknown option: --rollback", r.stderr)


class TheAccountIsKnownAsItsOwn(unittest.TestCase):
    """The record of the accounts the installer made is what lets a second
    --install take its own account: it is written the moment the account is
    made, and it outlives a --purge whose account could not be removed.
    Run as the bash it is under a scratch prefix, with the system's account
    tools standing in: `accounts` is the machine's passwd, one name a line."""
    TOOLS = r'''
ACC="$AERIE_INSTALL_ROOT/accounts"; touch "$ACC"
id() { if [ "$1" = -u ] && [ -n "${2:-}" ]; then grep -qx "$2" "$ACC"; elif [ "$1" = -nG ]; then echo; else command id "$@"; fi; }
useradd() { for a; do :; done; echo "$a" >> "$ACC"; }
userdel() { [ -z "${BUSY:-}" ] || return 8; grep -vx "$1" "$ACC" > "$ACC.new" || true; mv "$ACC.new" "$ACC"; }
passwd() { :; }; getent() { return 2; }; usermod() { :; }; gpasswd() { :; }
install() { case " $* " in *" -g "*) [ -z "${NO_GROUP:-}" ] || return 1 ;; esac; for a; do :; done; mkdir -p "$a"; }
ACCOUNT=aerie; DOCKER_GROUP=0
'''

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.made = os.path.join(self.root, "etc", "aerieos-controller", "made-accounts")

    def run_(self, body, **env):
        return sh(self.TOOLS + body, env=env, root=self.root)

    def record(self):
        try:
            with open(self.made, encoding="utf-8") as f:
                return f.read().split()
        except OSError:
            return None

    def test_an_account_made_is_recorded_before_anything_else_can_fail(self):
        r = self.run_("make_account", NO_GROUP="1")
        self.assertNotEqual(r.returncode, 0, "the folder's group could not be set, and the run stopped")
        self.assertEqual(self.record(), ["aerie"])
        r = self.run_("make_account")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("made by an earlier run", r.stdout)
        self.assertEqual(self.record(), ["aerie"], "named once")

    def test_a_purge_that_cannot_remove_the_account_keeps_its_record(self):
        self.assertEqual(self.run_("make_account").returncode, 0)
        os.makedirs(os.path.join(self.root, "etc", "aerieos-controller", "secrets"))
        os.makedirs(os.path.join(self.root, "var", "lib", "aerieos-controller", "config"))
        r = self.run_("purge_state", BUSY="1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("could not be removed", r.stderr)
        self.assertIn("the account aerie stays", r.stdout)
        self.assertEqual(self.record(), ["aerie"])
        self.assertEqual(os.listdir(os.path.dirname(self.made)), ["made-accounts"], "the settings and the secrets went")
        self.assertFalse(os.path.exists(os.path.join(self.root, "var", "lib", "aerieos-controller")))
        r = self.run_("make_account")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("made by an earlier run", r.stdout)

    def test_a_purge_that_removes_it_leaves_nothing(self):
        self.assertEqual(self.run_("make_account").returncode, 0)
        r = self.run_("purge_state")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("and aerie are gone", r.stdout)
        self.assertFalse(os.path.exists(os.path.dirname(self.made)))

    def test_an_account_that_was_here_before_is_never_taken_or_removed(self):
        with open(os.path.join(self.root, "accounts"), "w", encoding="utf-8") as f:
            f.write("aerie\n")
        r = self.run_("make_account")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not one this installer made", r.stderr)
        r = self.run_("purge_state")
        self.assertIn("the account aerie stays", r.stdout)
        with open(os.path.join(self.root, "accounts"), encoding="utf-8") as f:
            self.assertEqual(f.read().split(), ["aerie"])
        self.assertFalse(os.path.exists(os.path.dirname(self.made)), "no record is made of an account it did not make")


if __name__ == "__main__":
    unittest.main()


class TheUpdatesFetch(unittest.TestCase):
    """fetch_tree with curl and gh stood in on the PATH: the bundle verified
    by its attestation read from GitHub's public API with --bundle (no
    sign-in) and held to the release workflow's identity, and a release that
    carries no bundle not taken, whatever its version. The install here
    names no signer, so a bundle that passed everything before the signed
    list stops there, unpacked nowhere; the signed list's rules are
    test_release_signing.py's."""

    def world(self, code, gh_ok=True, site="", latest=""):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        tree = os.path.join(d, "t", "aerieos-9")
        os.makedirs(os.path.join(tree, "nodes"))
        open(os.path.join(tree, "Dockerfile"), "w").write("FROM x\n")
        open(os.path.join(tree, "nodes", "install-controller.sh"), "w").write("#!/bin/sh\n")
        tgz = os.path.join(d, "b.tar.gz")
        with tarfile.open(tgz, "w:gz") as t:
            t.add(tree, arcname="aerieos-9")
        dig = subprocess.run(["sha256sum", tgz], capture_output=True, text=True).stdout.split()[0]
        bin_ = os.path.join(d, "bin")
        os.makedirs(bin_)
        with open(os.path.join(bin_, "curl"), "w") as f:
            f.write(f"""#!/bin/bash
out=""; url=""; w=""
while [ $# -gt 0 ]; do case "$1" in -o) out="$2"; shift 2;; -w) w="$2"; shift 2;; -H) shift 2;; -*) shift;; *) url="$1"; shift;; esac; done
case "$url" in
  *aerieos.org/cgi-bin/at/attestation/*) exit 22 ;;   # the site does not answer for it: GitHub is asked by its own name
  *attestations/sha256:*) echo '{{"attestations":[{{"bundle":{{"x":1}}}}]}}' > "$out" ;;
  *aerieos.org/cgi-bin/at/releases/latest) [ -z '{latest}' ] && exit 22; echo '{latest}' ;;
  *aerieos.org/cgi-bin/at/releases) [ -z '{site}' ] && exit 22; echo '{site}' ;;
  *releases/latest*) ;;
  *api.github.com/repos/*/releases?per_page=1) echo '[{{"tag_name":"v0.9.0-dev.5700","assets":[{{"name":"aerieos-controller-0.9.0-dev.5700.tar.gz"}}]}}]' ;;
  *.tar.gz.sha256) echo "{dig}  b.tar.gz" > "$out"; [ -n "$w" ] && printf 200 ;;
  *archive/refs/tags/*) cp "{tgz}" "$out" ;;
  *.tar.gz) [ "{code}" = 200 ] && cp "{tgz}" "$out"; [ -n "$w" ] && printf '%s' "{code}" ;;
esac
[ "{code}" = 200 ] || case "$url" in *controller-*.tar.gz) exit 22;; esac
exit 0
""")
        with open(os.path.join(bin_, "gh"), "w") as f:
            f.write(f"""#!/bin/bash
[ "$3" = --help ] && {{ echo "  -b, --bundle string"; exit 0; }}
echo "$*" >> "{d}/gh.log"
case " $* " in *" --bundle "*) exit {0 if gh_ok else 1};; *) exit 1;; esac
""")
        for n in ("curl", "gh"):
            os.chmod(os.path.join(bin_, n), 0o755)
        return d, bin_

    def fetch(self, tag, code, gh_ok=True, site="", latest="", channel="", line=""):
        d, bin_ = self.world(code, gh_ok, site, latest)
        with open(os.path.join(d, "release-signers"), "w") as f:
            f.write("# no key\n")
        # The channel as the dashboard keeps it, in the state's settings.
        if channel:
            state = os.path.join(d, "var", "lib", "aerieos-controller", "config")
            os.makedirs(state)
            with open(os.path.join(state, "settings.json"), "w") as f:
                json.dump({"release_channel": channel}, f)
        r = sh(f'fetch_tree {tag}', env={"PATH": bin_ + ":" + os.environ["PATH"], "AERIE_RELEASE_LINE": line,
                                         "AERIE_RELEASE_SIGNERS": os.path.join(d, "release-signers")}, root=d)
        log = open(os.path.join(d, "gh.log")).read() if os.path.exists(os.path.join(d, "gh.log")) else ""
        return r, log

    def test_a_bundle_is_verified_by_its_attestation_with_no_sign_in(self):
        r, log = self.fetch("v0.9.1", 200)
        self.assertIn("verified by gh", r.stderr)
        self.assertIn("--bundle", log)
        # ...held to the release workflow on a version's tag, as the OS
        # updater holds an image: the repository alone passed any workflow.
        self.assertIn(r"--cert-identity-regex ^https://github\.com/aquilaelabs/aerieos/\.github/workflows/build-image\.yml@refs/tags/v", log)
        # ...and with no signer named the release is not taken, in one sentence.
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("this install names no release signer (its config/release-signers is missing or empty), "
                      "so v0.9.1's signature cannot be checked: not taken", r.stderr)
        self.assertEqual(r.stdout.strip(), "", "no tree is named")

    def test_no_tag_takes_the_newest_published_release(self):
        # No stable release: the newest published one, a dev build, asked
        # for alone; every release there is carries the controller bundle.
        r, _ = self.fetch("", 200)
        self.assertIn("bundle aerieos-controller-0.9.0-dev.5700.tar.gz", r.stderr)
        self.assertIn("so v0.9.0-dev.5700's signature cannot be checked", r.stderr)

    def test_the_site_is_asked_first_which_release_is_the_newest(self):
        # The project's own site says where the releases are: the newest
        # stable one of its list, whatever order it lists them in, and a
        # draft never; with no stable one yet, the newest pre-release.
        rows = [{"tag_name": "v1.0.1-dev.7100", "prerelease": True}, {"tag_name": "v1.1.0", "draft": True}, {"tag_name": "v0.9.9"},
                {"tag_name": "v1.0.0"}, {"tag_name": "nightly"}]
        r, _ = self.fetch("", 200, site=json.dumps(rows))
        self.assertIn("bundle aerieos-controller-1.0.0.tar.gz", r.stderr)
        r, _ = self.fetch("", 200, site=json.dumps([{"tag_name": "v1.0.1-dev.7100"}, {"tag_name": "v1.0.1-dev.7000"}]))
        self.assertIn("bundle aerieos-controller-1.0.1-dev.7100.tar.gz", r.stderr)
        # A page of pre-releases with the stable release behind it: the
        # site's address for the newest stable one says which it is.
        devs = [{"tag_name": f"v1.1.0-dev.{8000 - n}", "prerelease": True} for n in range(100)]
        r, _ = self.fetch("", 200, site=json.dumps(devs), latest=json.dumps({"tag_name": "v1.0.3"}))
        self.assertIn("bundle aerieos-controller-1.0.3.tar.gz", r.stderr)
        r, _ = self.fetch("", 200, site=json.dumps(devs), latest=json.dumps({"tag_name": "v1.0.4", "draft": True}))
        self.assertIn("bundle aerieos-controller-1.1.0-dev.8000.tar.gz", r.stderr, "a draft is nobody's newest")

    def test_no_tag_takes_the_newest_on_the_channel_and_line_the_install_follows(self):
        # What the dashboard would offer: on the dev channel a dev build past
        # the newest release, and the release once it is out; on the normal
        # channel the release whatever dev builds came after it.
        rows = [{"tag_name": "v1.0.0"}, {"tag_name": "v1.0.1-dev.7100", "prerelease": True},
                {"tag_name": "v1.1.0-dev.7200", "prerelease": True}, {"tag_name": "v0.9.4"}, {"tag_name": "v0.9.5-dev.6900", "prerelease": True}]
        site = json.dumps(rows)
        r, _ = self.fetch("", 200, site=site, channel="dev")
        self.assertIn("bundle aerieos-controller-1.1.0-dev.7200.tar.gz", r.stderr)
        r, _ = self.fetch("", 200, site=site, channel="normal")
        self.assertIn("bundle aerieos-controller-1.0.0.tar.gz", r.stderr)
        r, _ = self.fetch("", 200, site=json.dumps(rows + [{"tag_name": "v1.1.0"}]), channel="dev")
        self.assertIn("bundle aerieos-controller-1.1.0.tar.gz", r.stderr, "a release stands above the dev builds that led to it")
        # The release line the install names keeps both channels to it.
        r, _ = self.fetch("", 200, site=site, line="0.9")
        self.assertIn("bundle aerieos-controller-0.9.4.tar.gz", r.stderr)
        r, _ = self.fetch("", 200, site=site, channel="dev", line="v0.9")
        self.assertIn("bundle aerieos-controller-0.9.5-dev.6900.tar.gz", r.stderr)
        r, _ = self.fetch("", 200, site=site, line="the newest")
        self.assertIn("bundle aerieos-controller-1.0.0.tar.gz", r.stderr, "anything else named there is no line")
        # Nothing on the line is said, never another line's release.
        r, _ = self.fetch("", 200, site=site, line="2.0")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no published release is on the release line this install follows", r.stderr)
        self.assertNotIn("bundle", r.stderr)

    def test_a_bundle_that_does_not_verify_is_not_taken(self):
        r, _ = self.fetch("v0.9.1", 200, gh_ok=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("refused the bundle", r.stderr)

    def test_a_bundle_that_cannot_be_fetched_is_not_taken_unverified(self):
        for tag, code in (("v0.9.1", "500"), ("v0.9.1", "404")):
            r, _ = self.fetch(tag, code)
            self.assertNotEqual(r.returncode, 0, (tag, code))
            self.assertIn("could not be fetched", r.stderr)

    def test_a_release_from_before_the_bundle_is_not_taken_from_its_source(self):
        # It fell back to the tag's source archive, said as unverified:
        # nothing an install can come from is that old (the state floor),
        # and a source archive is in no signed list.
        r, _ = self.fetch("v0.8.2", "404")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("could not be fetched", r.stderr)
        self.assertNotIn("source archive", r.stderr)
        with open(INSTALLER, encoding="utf-8") as f:
            self.assertFalse("${REPO}/archive/" in f.read(), "the installer names a source archive of AerieOS's own")
