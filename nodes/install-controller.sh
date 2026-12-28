#!/usr/bin/env bash
#
# Install AerieOS's controller on a machine of its own, without the
# container, and make that machine a node of itself.
#
# The container install is the image: compose or the Unraid template, tini
# and the entrypoint. This is the same controller laid out the way the image
# lays it out (/opt/aerieos, from the Dockerfile's own COPY lines), with
# systemd (or OpenRC, or runit) in place of tini and an env file in place of
# compose's; the dashboard, the state, the verbs and the updates are the
# same. It is built on the node provisioner, not beside it: it sources
# provision-linux.sh's core and the same family files (the package manager,
# docker, the init system's services, the pre-flight), so every system
# Enroll node vets is a system a controller installs on, and the node half
# is provision-linux.sh run as it is.
#
# From a checkout or an unpacked release, as root:
#
#   sudo bash nodes/install-controller.sh --check      can this machine take one
#   sudo bash nodes/install-controller.sh --install    the controller, and its own node
#   sudo bash /opt/aerieos/nodes/install-controller.sh --update     the newest release
#   sudo bash /opt/aerieos/nodes/install-controller.sh --remove     take it away
#
# What it lays down, and who owns it:
#
#   /opt/aerieos                  -> /opt/aerieos-releases/VERSION, root's
#   /etc/aerieos-controller/      root:aerieos 0750
#     controller.env                 the settings, root:aerieos 0640
#     secrets/                       *.env and ssh/, root's alone; the account passes through (0710) to install-key/, its own
#   /var/lib/aerieos-controller/  root:aerieos 0750
#     config/ home/ sdk/             the state, the home, the toolchain store: the account's, 0700
#   /srv/aerieos/projects         the projects (--workspace), the account's
#   aerieos-controller            the service: scripts/host-boot.sh, as root, which
#                                    drops to the account for good
#   /usr/local/bin/aerie                bb as the account, for anybody who may sudo
#   /etc/bb-session.wall             what a session on this machine's node never sees
#
# The controller's own node (--no-node leaves it out) is provision-linux.sh
# run with --beside-controller: its job account (bb) and its session
# account (builder) are other accounts, out of the docker group and out of
# everything above, and a session there runs behind the wall
# (docs/decisions.md, "A controller installed bare metal, and its own node").
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# The product's names, from the table of the release this runs from.
# shellcheck source=../scripts/lib/names
[ ! -r "$HERE/../scripts/lib/names" ] || . "$HERE/../scripts/lib/names"
TREE="$(cd "$HERE/.." && pwd)"

# Where everything goes. One prefix, empty on a real install, so the unit
# tests lay a release out under a scratch folder and read what landed.
P="${AERIE_INSTALL_ROOT:-}"
OPT="$P/opt/aerieos"
RELEASES="$P/opt/aerieos-releases"
ETC="$P/etc/aerieos-controller"
ENV_FILE="$ETC/controller.env"
VAR="$P/var/lib/aerieos-controller"
SHIM="$P/usr/local/lib/aerieos-controller/bin"
WALL_FILE="$P/etc/bb-session.wall"
SUDOERS="$P/etc/sudoers.d/aerieos-controller"
AERIE_BIN="$P/usr/local/bin/aerie"
SERVICE=aerieos-controller
REPO=aquilaelabs/aerieos
# The project's own site, asked first for the releases, a release's files
# and what attests to one, and sending each ask on to where it is kept;
# GitHub is asked by its own name when the site does not answer. Nothing is
# trusted for where it came from: the bundle is held to its sha256, its
# attestation and the release's signed list either way. The one list of
# these addresses is scripts/lib/addresses.py, and
# scripts/dashboard/unit/test_addresses.py holds these words to it.
SITE=https://aerieos.org/cgi-bin/at

# release_file TAG/FILE OUT: one file of a release into OUT, from the site's
# address for it and then from where the releases are kept. The http code of
# the last address asked is left in RELEASE_FILE_HTTP for who says why not.
release_file() {
    local rel="$1" out="$2"
    RELEASE_FILE_HTTP="$(curl -sSL --connect-timeout 10 -o "$out" -w '%{http_code}' "${SITE}/release/${rel}" 2>/dev/null || true)"
    [ "$RELEASE_FILE_HTTP" = 200 ] && return 0
    RELEASE_FILE_HTTP="$(curl -sSL -o "$out" -w '%{http_code}' "https://github.com/${REPO}/releases/download/${rel}" 2>/dev/null || true)"
    [ "$RELEASE_FILE_HTTP" = 200 ]
}

# update_follows: "CHANNEL LINE", what this install's updates follow, as its
# dashboard says them (releasecheck.py): the channel picked under Updates,
# dev or normal, from the state's settings.json, and the release line the
# env file or the environment names (AERIE_RELEASE_LINE, X.Y), nothing for
# every line. An install with no state yet follows the normal channel.
update_follows() {
    local state ch="" line=""
    state="$(state_dir 2>/dev/null || true)"
    if [ -n "$state" ] && [ -r "$state/settings.json" ]; then
        ch="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1])).get("release_channel") or "")' "$state/settings.json" 2>/dev/null || true)"
    fi
    line="$(env_get AERIE_RELEASE_LINE 2>/dev/null || true)"
    line="$(printf '%s' "${line:-${AERIE_RELEASE_LINE:-}}" | sed -n 's/^[[:space:]]*v\{0,1\}\([0-9][0-9]*\)\.\([0-9][0-9]*\)[[:space:]]*$/\1.\2/p')"
    [ "$ch" = dev ] || ch=normal
    printf '%s %s' "$ch" "$line"
}

# newest_release: the tag an update with no release named takes, from the
# site's list of releases, on the channel and the release line this install
# follows (update_follows). The normal channel: the newest stable release,
# or as the site's address for that one release says where a page of
# pre-releases hid it; with no stable release yet, the newest pre-release.
# The dev channel: the newest of both, a release above every dev build that
# led to it. A dash when the site answered and nothing is on the line
# followed. Nothing when the site does not answer, and GitHub is then asked
# its own way.
newest_release() {
    local rows one ch line
    rows="$(curl -fsSL --connect-timeout 10 -H 'Accept: application/json' "${SITE}/releases" 2>/dev/null || true)"
    [ -n "$rows" ] || return 0
    one="$(curl -fsSL --connect-timeout 10 -H 'Accept: application/json' "${SITE}/releases/latest" 2>/dev/null || true)"
    read -r ch line <<<"$(update_follows)"
    printf '%s\n%s\n' "$rows" "${one:-null}" | python3 -c '
import json, re, sys
channel, line = sys.argv[1], sys.argv[2]
text = sys.stdin.read()
try:
    rows, one = json.JSONDecoder().raw_decode(text)[0], None
    rest = text[json.JSONDecoder().raw_decode(text)[1]:].strip()
    one = json.loads(rest) if rest else None
except ValueError:
    raise SystemExit(0)
rows = [r for r in (rows or []) if isinstance(r, dict) and not r.get("draft")]
if isinstance(one, dict) and not one.get("draft"):
    rows.append(one)
STABLE = 10 ** 9
def rank(t):
    m = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)(?:-[a-z][a-z0-9]*\.(\d+))?", t)
    return (int(m[1]), int(m[2]), int(m[3]), int(m[4]) if m[4] else STABLE) if m else None
tags = [t for t in (str(r.get("tag_name") or "") for r in rows) if rank(t)]
on = sorted((t for t in tags if not line or "%d.%d" % rank(t)[:2] == line), key=rank, reverse=True)
stable = [t for t in on if rank(t)[3] == STABLE]
print(((on if channel == "dev" else stable or on) or ["-" if line and tags else ""])[0])' "$ch" "${line:-}" 2>/dev/null || true
}
# Who may sign a release: the copy in the tree this script is in,
# the release that runs here, so a key is trusted because this install
# already held it and never because a download names it. Another file only
# under the unit tests' prefix.
SIGNERS="$TREE/config/release-signers"
[ -z "$P" ] || SIGNERS="${AERIE_RELEASE_SIGNERS:-$SIGNERS}"
# Who may have built a bundle an update takes: the release workflow,
# build-image.yml, run on a version's tag, as the OS updater pins it
# (osimage.signer_identity). The repository alone passed any workflow on any
# branch that attested one.
SIGNER_IDENTITY="^https://github\\.com/${REPO}/\\.github/workflows/build-image\\.yml@refs/tags/v"
# How many releases are kept beside the one in use: the one before is what
# an update that does not come up goes back to by itself.
KEEP_RELEASES=3

ACCOUNT=aerieos
WORKSPACE_DIR=/srv/aerieos/projects
PORT=7680
JOBS_USER=bb
SESSION_USER=builder
# Whether a person named it: with no name asked for the provisioner is
# handed none, and takes a free one or the one this machine's node has.
SESSION_GIVEN=0
NODE=1
DOCKER_GROUP=0
ACTION=""
FROM=""
RELEASE=""
ASSUME_YES=""
PURGE=0
DEV=0

say()  { printf '\n== %s\n' "$*"; }
warn() { printf '\n!! %s\n' "$*" >&2; }
die()  { printf '\n!! %s\n' "$*" >&2; exit 1; }

usage() {
    cat <<'EOF'
usage: sudo bash install-controller.sh ACTION [options]

Install AerieOS's controller on this machine, without the container, and
make the machine a node of itself. With no arguments this prints the help and
changes nothing.

Actions:
  --check        the pre-flight alone: this machine's family, its tools, its
                 init, its python, the ports; changes nothing. Exit 0 when
                 it can take a controller, 1 when not.
  --install      the controller, from the tree this script is in: the
                 packages (config/controller-packages.tsv), the account, the
                 release under /opt/aerieos, the env file, the service,
                 and then this machine as a node of itself. Safe to run
                 again: what is there is kept, an env file you edited above all.
  --update       the newest release on the channel and the release line this
                 install follows (or --release TAG, or --from DIR, a
                 checkout or an unpacked release), put in place the way an
                 image update is: checked against the state first, so a
                 release that would refuse it changes nothing, then switched
                 to and started; the one before is kept, and a new
                 release that does not answer goes back to it by itself,
                 the state copy it took first put back. There is no going
                 back by hand: a release moves forward only.
  --remove       stop the controller and take its release, service, aerie and
                 wall away, and this machine's node with them. The state,
                 the env file, the secrets, the account and the spaces
                 stay; --purge takes all but the spaces too. Says what
                 will go and asks; --yes does not ask.
  --stage        inside the appliance image's root as it is built
                 (image/mkosi.postinst): what --install does up to the
                 service, which is enabled and not started; the packages are
                 the image's. The node half waits for the first boot.
  --firstboot    the first boot of an appliance disk, from its unit: the
                 controller is up by its own service, the wall goes up, and
                 this machine enrolls as its node, once.
  --own-follow   a boot of an appliance disk, from its unit: where the
                 machine's address on its network moved, its own node is
                 pointed at the controller there. Nothing otherwise.

Options:
  --workspace PATH   the projects folder (default /srv/aerieos/projects);
                     never /workspace, which is this machine's node's synced copy
  --port N           the dashboard's port (default 7680)
  --account NAME     the account the controller runs as (default aerieos);
                     a name already taken, and not by this installer, is refused
  --docker           the account in the docker group, so containers can run on
                     this machine's daemon from the controller, as a container
                     install with the socket mounted does; docker is root here
  --no-node          the controller alone, without this machine as a node
  --jobs-user NAME   the node's job account (bb), as provision-linux.sh's --user
  --session-user NAME  the node's session account (builder, or the next free
                     name where somebody's account has it)
  --dev              go ahead on a family the provisioner has not run for real
  --release TAG      with --update: that release (v0.7.0)
  --from DIR         with --update: that tree
  --yes              with --remove: do not ask
  --purge            with --remove: the state, env file, secrets and account too
EOF
}

# ---- the provisioner's core -------------------------------------------------
# The family (pkg_refresh, pkg, pkg_names, docker_install), the init
# (svc_install, svc_enable, svc_stop, svc_restart, svc_active), the
# pre-flight and in_container, from the provisioner beside this script.
# Read, not run: nothing of it asks for options or installs anything.
load_core() {
    local prov="$HERE/provision-linux.sh"
    [ -r "$prov" ] || die "provision-linux.sh is not beside this script ($HERE): run it from a checkout or a release"
    AERIE_PROVISION_LIB=1
    # shellcheck source=nodes/provision-linux.sh
    . "$prov"
    unset AERIE_PROVISION_LIB
}

# ---- what this tree is ------------------------------------------------------
# tree_stamp TREE: "VERSION REV" the way CI stamps an image: a tag's own
# version, else VERSION-dev.N+SHORT from the checkout, else what a release's
# bundle says of itself (.release-version, .release-rev), else VERSION alone
# with the commit a release archive names in its header, else unstamped.
# The bundle's own word comes before the VERSION file because every dev
# build of a release carries that release's number there: two of them read
# as one version, and as the release they lead to.
tree_stamp() {
    local t="$1" target ordinal short tag rev=""
    target="$(head -1 "$t/VERSION" 2>/dev/null | tr -d '[:space:]')"
    if [ -d "$t/.git" ] || [ -f "$t/.git" ]; then
        ordinal="$(git -C "$t" rev-list --count HEAD 2>/dev/null || echo 0)"
        short="$(git -C "$t" rev-parse --short=7 HEAD 2>/dev/null || true)"
        rev="$(git -C "$t" rev-parse HEAD 2>/dev/null || true)"
        if tag="$(git -C "$t" describe --tags --exact-match HEAD 2>/dev/null)"; then
            printf '%s %s' "${tag#v}" "${rev:-unstamped}"
        else
            printf '%s %s' "${target:-0.0.0}-dev.${ordinal}+${short}" "${rev:-unstamped}"
        fi
        return 0
    fi
    [ -r "$t/.release-rev" ] && rev="$(tr -d '[:space:]' < "$t/.release-rev")"
    if [ -s "$t/.release-version" ]; then
        tag="$(tr -d '[:space:]' < "$t/.release-version")"
        case "${tag#v}" in ''|*[!A-Za-z0-9.+-]*) ;; *) target="${tag#v}" ;; esac
    fi
    printf '%s %s' "${target:-unstamped}" "${rev:-unstamped}"
}

# stamp_cannot_say CUR VER: whether the running release's stamp is one that
# cannot tell which build it is. An installer that read a bundle's VERSION
# file alone stamped every dev build of a release with that release's
# number, and wrote no AERIE_STAMP line; such a stamp sorts after each of those
# dev builds and names the folder the next would be laid out in. So a dev
# build of that same number is taken over it, where the order would refuse.
stamp_cannot_say() {
    local cur="$1" ver="$2"
    [ -z "$(sed -n 's/^[A-Z]*_STAMP=//p' "$OPT/build.env" 2>/dev/null)" ] || return 1
    case "$cur" in ''|*-*) return 1 ;; esac
    [ "$ver" != "$cur" ] && [ "${ver%%-*}" = "$cur" ]
}

# ---- the release, laid out as the image lays it out -------------------------
# copy_as_copy TREE SRC DEST: one Dockerfile COPY line, done here: a folder
# (SRC/) is its contents into DEST/, a glob each file into DEST/, a file to
# DEST (or into it, when DEST ends in /).
copy_as_copy() {
    local t="$1" src="$2" dest="$3" f
    case "$src" in
        */)
            install -d -m 0755 "$dest"
            cp -a "$t/$src." "$dest/" ;;
        *'*'*)
            install -d -m 0755 "$dest"
            for f in "$t"/$src; do
                [ -e "$f" ] && cp -a "$f" "$dest/"
            done ;;
        *)
            case "$dest" in
                */) install -d -m 0755 "$dest"; cp -a "$t/$src" "$dest" ;;
                *)  install -d -m 0755 "$(dirname "$dest")"; cp -a "$t/$src" "$dest" ;;
            esac ;;
    esac
}

# lay_out TREE DIR VERSION REV: the release in DIR, from TREE, by the
# Dockerfile's COPY lines (every one that lands under /opt/aerieos), so
# what the image carries and what is laid out here cannot drift; then what
# the image's RUN lines add there (noVNC, the scripts made executable) and
# the stamp the image carries in its ENV (build.env).
lay_out() {
    local t="$1" dir="$2" ver="$3" rev="$4" src dest n=0 nv
    rm -rf "$dir.partial"
    install -d -m 0755 "$dir.partial"
    while read -r src dest; do
        case "$dest" in /opt/aerieos/*|/opt/aerieos) ;; *) continue ;; esac
        copy_as_copy "$t" "$src" "$dir.partial${dest#/opt/aerieos}"
        n=$((n + 1))
    done < <(sed -n 's/^COPY \([^ ]*\) \([^ ]*\)$/\1 \2/p' "$t/Dockerfile")
    [ "$n" -gt 5 ] || die "the Dockerfile in $t names nothing to lay out ($n COPY lines)"
    # ...and what a machine of its own needs that the image does not: the
    # installer itself (for --update and --remove from here), its
    # env file's template and the Dockerfile, whose COPY lines the next
    # layout is read from.
    install -m 0755 "$t/nodes/install-controller.sh" "$dir.partial/nodes/install-controller.sh"
    install -m 0644 "$t/config/controller.env" "$dir.partial/config/controller.env"
    install -m 0644 "$t/Dockerfile" "$dir.partial/Dockerfile"
    chmod -R a+rX "$dir.partial"
    chmod -R +x "$dir.partial/scripts"
    # The scripts' bytecode, as the image makes it: nothing at
    # run time writes any, so without it each start and each relayed verb
    # compiles again. Made here by this machine's python3, never carried
    # from the tree laid out, whose may be another python's or stale; a
    # machine with no python3 yet has nothing to run it.
    find "$dir.partial" -name __pycache__ -type d -prune -exec rm -rf {} +
    if command -v python3 >/dev/null 2>&1; then
        python3 -m compileall -q "$dir.partial/scripts" >/dev/null 2>&1 \
            || warn "the scripts did not all compile ahead of time: they run, and compile as they load"
    fi
    # noVNC: a VM's screen in the dock, the release the tree's
    # config/image-tools.json pins, held to the pinned sha256 (pin-fetch)
    # as the image takes it.
    if [ "${NO_FETCH:-0}" != 1 ]; then
        if nv="$(bash "$t/scripts/lib/pin-fetch" "$t/config/image-tools.json" novnc linux/amd64 "$dir.partial/novnc.tar.gz" 2>/dev/null)" \
                && [ -n "$nv" ]; then
            install -d -m 0755 "$dir.partial/novnc"
            tar xzf "$dir.partial/novnc.tar.gz" -C "$dir.partial/novnc" --strip-components=1 \
                "noVNC-${nv}/core" "noVNC-${nv}/vendor" "noVNC-${nv}/vnc_lite.html" "noVNC-${nv}/LICENSE.txt"
        else
            warn "noVNC did not download or was not its pinned file: a VM's screen will not draw until an update brings it"
        fi
        rm -f "$dir.partial/novnc.tar.gz"
    fi
    {
        printf '# Written by install-controller.sh: which build this release is, as the image says it in its ENV.\n'
        printf 'AERIE_VERSION=%s\nAERIE_IMAGE_REV=%s\nAERIE_IMAGE_BUILT=%s\n' "$ver" "$rev" "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
        # The stamp's own format: 2 is a version read from the tag, the
        # checkout or the bundle's own word, never from VERSION alone
        # (stamp_cannot_say).
        printf 'AERIE_STAMP=2\n'
        printf 'NODE_PATH=%s\n' "$( (npm root -g 2>/dev/null) || echo /usr/lib/node_modules)"
    } > "$dir.partial/build.env"
    chown -R 0:0 "$dir.partial" 2>/dev/null || true
    rm -rf "$dir"
    mv "$dir.partial" "$dir"
}

# release_name VERSION: the folder a release is laid out in.
release_name() { printf '%s' "$1" | tr -c 'A-Za-z0-9._+-' '_'; }

# flip DIR: /opt/aerieos is DIR from now, in one rename; the release it
# was is remembered as the one before.
flip() {
    local dir="$1" was=""
    [ -L "$OPT" ] && was="$(readlink "$OPT")"
    [ -e "$OPT" ] && [ ! -L "$OPT" ] && die "$OPT is there and is not this installer's: take it away first"
    ln -sfn "$dir" "$OPT.new"
    mv -T "$OPT.new" "$OPT"
    if [ -n "$was" ] && [ "$was" != "$dir" ]; then
        ln -sfn "$was" "$RELEASES/.previous"
    fi
}

# prune: the newest releases kept, the one in use and the one before always.
prune() {
    local cur prev d n=0
    cur="$(readlink "$OPT" 2>/dev/null || true)"
    prev="$(readlink "$RELEASES/.previous" 2>/dev/null || true)"
    while read -r d; do
        [ -n "$d" ] || continue
        n=$((n + 1))
        [ "$d" = "$cur" ] || [ "$d" = "$prev" ] || [ "$n" -le "$KEEP_RELEASES" ] || rm -rf "$d"
    done < <(find "$RELEASES" -mindepth 1 -maxdepth 1 -type d ! -name '*.partial' -printf '%T@ %p\n' 2>/dev/null \
             | sort -rn | cut -d' ' -f2-)
}

# ---- the packages -------------------------------------------------------------
# entry_install ENTRY: one cell's entry, "a|b" being the first that installs.
entry_install() {
    local alt
    for alt in ${1//|/ }; do
        pkg "$alt" >/dev/null 2>&1 && return 0
    done
    return 1
}

# packages: the list's rows for this family. Core and host rows must
# install, or nothing more happens; tools and vendor rows install where they
# can, and what did not is said once. Docker's rows are the node half's:
# provision-linux.sh brings the daemon and its CLI (docker_install).
packages() {
    local e missing=() soft=() reader="$TREE/scripts/lib/controller-packages.sh"
    say "packages: ${FAMILY_NAME:-$FAMILY}"
    pkg_refresh
    # A RHEL rebuild's tools are EPEL's (ripgrep, fzf, ShellCheck, gh).
    declare -F epel_here >/dev/null && epel_here
    while read -r e; do
        [ -n "$e" ] || continue
        entry_install "$e" || missing+=("$e")
    done < <(bash "$reader" "$FAMILY" core host)
    [ "${#missing[@]}" -eq 0 ] || die "these did not install, and the controller does not run without them: ${missing[*]}"
    while read -r e; do
        [ -n "$e" ] || continue
        case "$e" in @*) continue ;; esac
        entry_install "$e" || soft+=("$e")
    done < <(bash "$reader" "$FAMILY" tools vendor)
    [ "${#soft[@]}" -eq 0 ] || warn "not installed, which a shell on the controller will miss and the controller will not: ${soft[*]}"
    # The image's own touches: fd under its short name, git-lfs's hooks.
    if command -v fdfind >/dev/null 2>&1 && ! command -v fd >/dev/null 2>&1; then
        ln -sf "$(command -v fdfind)" /usr/local/bin/fd
    fi
    command -v git-lfs >/dev/null 2>&1 && git lfs install --system >/dev/null 2>&1 || true
}

# pick_python: the python the controller reads (3.12 or newer, what the
# image ships and ruff holds it to). Where the machine's python3 is older
# and a newer one is installed beside it (a RHEL 9 rebuild's python3.12), a
# python3 in the controller's own PATH folder points at that one.
PY_MIN=12
py_minor() { "$1" -c 'import sys; print(sys.version_info[1] if sys.version_info[0] == 3 else 0)' 2>/dev/null || echo 0; }
find_python() {
    local c
    for c in python3 python3.14 python3.13 python3.12; do
        command -v "$c" >/dev/null 2>&1 || continue
        if [ "$(py_minor "$c")" -ge "$PY_MIN" ]; then command -v "$c"; return 0; fi
    done
    return 1
}
pick_python() {
    local best
    best="$(find_python)" || return 1
    install -d -m 0755 "$SHIM"
    if [ "$(command -v python3 2>/dev/null)" = "$best" ]; then
        rm -f "$SHIM/python3"
    else
        ln -sfn "$best" "$SHIM/python3"
    fi
    printf '%s' "$best"
}

# npm_program TREE NAME: one of the image's npm programs (Playwright,
# web-ext) as the image installs it: by the lock the tree carries
# (config/image-npm/NAME, every package's tarball and integrity), with
# `npm ci --ignore-scripts`, so exactly the lock's set lands, each tarball
# held to its integrity, and nobody's install script runs as root. It goes
# into a prefix of its own and is linked into npm's global modules, where
# NODE_PATH finds it, and onto the PATH.
NPM_PREFIX="$P/usr/local/lib/aerieos-npm"
npm_program() {
    local t="$1" name="$2" src d root
    src="$t/config/image-npm/$name"
    d="$NPM_PREFIX/$name"
    [ -f "$src/package-lock.json" ] || return 1
    install -d -m 0755 "$d"
    install -m 0644 "$src/package.json" "$src/package-lock.json" "$d/"
    npm ci --ignore-scripts --no-audit --no-fund --prefix "$d" >/dev/null 2>&1 || return 1
    root="$(npm root -g 2>/dev/null)" || return 1
    install -d -m 0755 "$root" "$P/usr/local/bin"
    # A copy an earlier install put there by name, at whatever version was
    # newest that day, goes: the link would land inside its folder.
    if [ -e "$root/$name" ] && [ ! -L "$root/$name" ]; then
        npm uninstall -g "$name" >/dev/null 2>&1 || true
        rm -rf "${root:?}/$name"
    fi
    ln -sfn "$d/node_modules/$name" "$root/$name"
    ln -sfn "$d/node_modules/.bin/$name" "$P/usr/local/bin/$name"
}

# extras: what the image fetches from each vendor beside the packages, the
# same way and as best it can: the linters `aerie lint` runs, uv and mise,
# Playwright and web-ext by their locks, the home tunnel's cloudflared. Each
# one that does not land is said, and nothing waits on it. The terminals
# need none of them: each is a pty of the dashboard's own.
extras() {
    local arch miss=() bin
    arch="$(uname -m)"
    say "the image's other tools"
    # Each from its vendor's GitHub release as the image takes it: the
    # version config/image-tools.json pins, held to the pinned sha256
    # (pin-fetch), never taken on trust and never whatever is newest.
    local pf="$TREE/scripts/lib/pin-fetch" pins="$TREE/config/image-tools.json" plat t
    plat="linux/$([ "$arch" = x86_64 ] && echo amd64 || echo arm64)"
    t="$(mktemp -d)"
    if [ "$arch" = x86_64 ]; then
        bash "$pf" "$pins" hadolint "$plat" /usr/local/bin/hadolint >/dev/null \
            && chmod +x /usr/local/bin/hadolint || miss+=(hadolint)
        bash "$pf" "$pins" yq "$plat" /usr/local/bin/yq >/dev/null \
            && chmod +x /usr/local/bin/yq || miss+=(yq)
        { bash "$pf" "$pins" actionlint "$plat" "$t/actionlint.tar.gz" >/dev/null \
            && tar -xzf "$t/actionlint.tar.gz" -C /usr/local/bin actionlint; } || miss+=(actionlint)
        { bash "$pf" "$pins" ruff "$plat" "$t/ruff.tar.gz" >/dev/null \
            && tar -xzf "$t/ruff.tar.gz" -C /usr/local/bin --strip-components=1 ruff-x86_64-unknown-linux-gnu/ruff; } || miss+=(ruff)
    else
        miss+=(hadolint yq actionlint ruff)
    fi
    local uvarch
    uvarch="$([ "$arch" = x86_64 ] && echo x86_64 || echo aarch64)"
    command -v uv >/dev/null 2>&1 || { bash "$pf" "$pins" uv "$plat" "$t/uv.tar.gz" >/dev/null \
        && tar -xzf "$t/uv.tar.gz" -C /usr/local/bin --strip-components=1 "uv-${uvarch}-unknown-linux-gnu/uv" "uv-${uvarch}-unknown-linux-gnu/uvx"; } || true
    command -v uv >/dev/null 2>&1 || miss+=(uv)
    command -v mise >/dev/null 2>&1 || { bash "$pf" "$pins" mise "$plat" /usr/local/bin/mise >/dev/null \
        && chmod +x /usr/local/bin/mise; } || true
    command -v mise >/dev/null 2>&1 || miss+=(mise)
    if command -v npm >/dev/null 2>&1; then
        for bin in playwright web-ext; do
            npm_program "$TREE" "$bin" || miss+=("$bin")
        done
        command -v corepack >/dev/null 2>&1 && corepack enable >/dev/null 2>&1 || true
        # Playwright's system libraries are an apt list of its own; the
        # browsers themselves go on the toolchain store at the first start
        # (46-playwright.root.sh), as in the image.
        if command -v playwright >/dev/null 2>&1 && [ "$FAMILY" = deb ]; then
            playwright install-deps chromium firefox webkit >/dev/null 2>&1 || miss+=("playwright's libraries")
        fi
    else
        miss+=(playwright web-ext)
    fi
    case "$arch" in
        x86_64|aarch64)
            command -v cloudflared >/dev/null 2>&1 || {
                bash "$pf" "$pins" cloudflared "$plat" /usr/local/bin/cloudflared >/dev/null \
                    && chmod +x /usr/local/bin/cloudflared; } || miss+=(cloudflared) ;;
        *) miss+=(cloudflared) ;;
    esac
    rm -rf "$t"
    [ "${#miss[@]}" -eq 0 ] || warn "not here, which the image carries: ${miss[*]} (the dashboard runs without them; aerie lint says [skip] for a missing linter)"
}

# ---- the account and its folders ---------------------------------------------
# ours: the accounts this installer made, so --remove takes those and never
# one that was here before.
MADE="$ETC/made-accounts"
make_account() {
    say "account ${ACCOUNT}"
    if id -u "$ACCOUNT" >/dev/null 2>&1; then
        grep -qx "$ACCOUNT" "$MADE" 2>/dev/null \
            || die "${ACCOUNT} is already an account on this machine, and not one this installer made: run again with --account NAME, a name that is not taken"
        printf '   there already, made by an earlier run\n'
    else
        # The record's folder first and the record straight after the
        # account, with nothing between that can fail: an account made and
        # not recorded is one the next run refuses as somebody else's.
        install -d -m 0750 "$ETC"
        useradd --system --user-group --home-dir "$VAR/home" --no-create-home --shell /bin/bash "$ACCOUNT"
        grep -qx "$ACCOUNT" "$MADE" 2>/dev/null || echo "$ACCOUNT" >> "$MADE"
        install -d -m 0750 -o root -g "$ACCOUNT" "$ETC"
    fi
    passwd -l "$ACCOUNT" >/dev/null 2>&1 || true
    # The image's kvm dance, for the emulator a controller never runs now
    # but a shell on it may still ask for.
    getent group kvm >/dev/null 2>&1 && usermod -aG kvm "$ACCOUNT"
    if [ "$DOCKER_GROUP" = 1 ]; then
        getent group docker >/dev/null 2>&1 || groupadd docker
        usermod -aG docker "$ACCOUNT"
        printf '   in the docker group (--docker): containers can run on this machine'"'"'s daemon\n'
    elif id -nG "$ACCOUNT" | tr ' ' '\n' | grep -qx docker; then
        gpasswd -d "$ACCOUNT" docker >/dev/null 2>&1 || true
        printf '   taken out of the docker group (no --docker this run)\n'
    fi
}

# purge_state: what --purge ends with, the state and the settings gone and
# the account with them where this installer made it. The record of the
# accounts it made is kept, in a folder otherwise empty, for as long as one
# of them is still on the machine (an account whose processes still run is
# not removed), so the next --install knows the account as its own.
purge_state() {
    local made="" kept="" a
    grep -qx "$ACCOUNT" "$MADE" 2>/dev/null && made=1
    if [ -n "$made" ]; then
        userdel "$ACCOUNT" >/dev/null 2>&1 || warn "the account ${ACCOUNT} could not be removed: userdel ${ACCOUNT}"
    fi
    while IFS= read -r a; do
        if [ -n "$a" ] && id -u "$a" >/dev/null 2>&1; then kept="${kept}${a}"$'\n'; fi
    done < <(cat "$MADE" 2>/dev/null || true)
    rm -rf "$VAR" "$ETC"
    if [ -n "$kept" ]; then
        install -d -m 0750 "$ETC"
        printf '%s' "$kept" > "$MADE"
    fi
    if [ -n "$made" ] && ! id -u "$ACCOUNT" >/dev/null 2>&1; then
        printf '   the state, the env file, the secrets and %s are gone; the spaces stay\n' "$ACCOUNT"
    else
        printf '   the state, the env file and the secrets are gone; the account %s stays; the spaces stay\n' "$ACCOUNT"
    fi
}

# folders: each with its owner and mode; a workspace that is already there
# (a share) is left as it is and only checked.
folders() {
    local g
    g="$(id -gn "$ACCOUNT")"
    install -d -m 0750 -o root -g "$g" "$ETC" "$VAR"
    install -d -m 0700 -o root -g root "$ETC/secrets"
    install -d -m 0700 -o "$ACCOUNT" -g "$g" "$VAR/config" "$VAR/home" "$VAR/sdk"
    if [ -d "$P$WORKSPACE_DIR" ]; then
        setpriv --reuid="$ACCOUNT" --regid="$g" --init-groups test -w "$P$WORKSPACE_DIR" 2>/dev/null \
            || warn "$WORKSPACE_DIR is not writable by ${ACCOUNT}: new spaces cannot be made there until it is"
    else
        # The parent made if missing and never changed if it is there: install
        # -d sets a folder's mode and owner even when it exists, and the
        # parent of --workspace /projects is /.
        mkdir -p "$(dirname "$P$WORKSPACE_DIR")"
        install -d -m 0750 -o "$ACCOUNT" -g "$g" "$P$WORKSPACE_DIR"
    fi
}

# env_file: written once, from the release's template with this run's
# answers; an existing one is the operator's and is left as it is, but for
# a setting a newer template has that it lacks, which is added (commented
# out at its default) so it is there to find.
env_file() {
    local tmpl="$TREE/config/controller.env" k line
    if [ ! -f "$ENV_FILE" ]; then
        sed -e "s|^WORKSPACE=.*|WORKSPACE=${WORKSPACE_DIR}|" \
            -e "s|^DASHBOARD_PORT=.*|DASHBOARD_PORT=${PORT}|" \
            -e "s|^[A-Z]*_ACCOUNT=.*|AERIE_ACCOUNT=${ACCOUNT}|" \
            -e "s|^TZ=.*|TZ=$(host_tz)|" "$tmpl" > "$ENV_FILE.new"
        mv -f "$ENV_FILE.new" "$ENV_FILE"
        printf '   %s written; it is yours to edit\n' "$ENV_FILE"
    else
        while IFS= read -r line; do
            k="${line%%=*}"
            case "$line" in [A-Z]*=*) ;; *) continue ;; esac
            grep -Eq "^#?[[:space:]]*${k}=" "$ENV_FILE" || printf '# Added by an update, at its default:\n# %s\n' "$line" >> "$ENV_FILE"
        done < "$tmpl"
    fi
    chown "root:$(id -gn "$ACCOUNT")" "$ENV_FILE"
    chmod 0640 "$ENV_FILE"
}

# host_tz: the machine's own timezone, for the env file's TZ.
host_tz() {
    local z=""
    z="$(timedatectl show -p Timezone --value 2>/dev/null || true)"
    [ -n "$z" ] || z="$(cat /etc/timezone 2>/dev/null || true)"
    [ -n "$z" ] || z="$(readlink /etc/localtime 2>/dev/null | sed 's|.*/zoneinfo/||')"
    printf '%s' "${z:-Etc/UTC}"
}

# env_get KEY: a value from the env file, as the controller will read it.
env_get() {
    # The operator's file, read as the service reads it: a variable it sets
    # under a prefix from before is taken over under today's (lib/takeover.sh
    # of this tree), so a file written then answers for today's name.
    # shellcheck disable=SC1090,SC1091
    (set -a; . "$ENV_FILE" >/dev/null 2>&1; set +a
     [ ! -r "$HERE/../scripts/lib/takeover.sh" ] || . "$HERE/../scripts/lib/takeover.sh"
     printf '%s' "${!1:-}")
}

# state_dir: the controller's state as the service finds it, with the same
# default host-env.sh gives when the env file names none; an empty answer
# had the update's gate and the rollback read the current directory.
state_dir() {
    local v; v="$(env_get DASHBOARD_STATE)"
    v="${v:-$VAR/config}"
    case "$v" in /?*) printf '%s' "$v" ;; *) die "DASHBOARD_STATE in ${ENV_FILE} is not a path from /: ${v}" ;; esac
}

# bb_wrapper: bb on the machine's PATH, as the controller's account, with
# the environment the service has (scripts/lib/host-env.sh). What `docker
# exec -it AerieOS bb` is on a container install.
bb_wrapper() {
    install -d -m 0755 "$(dirname "$AERIE_BIN")"
    cat > "$AERIE_BIN" <<EOF
#!/usr/bin/env bash
# Written by AerieOS's install-controller.sh: bb as the controller's
# account (${ACCOUNT}), with the controller's environment. Anybody who may
# sudo may run it; root runs it as the account.
set -euo pipefail
if [ "\$(id -un)" != "${ACCOUNT}" ]; then
    exec sudo -u "${ACCOUNT}" -- "\$0" "\$@"
fi
. /opt/aerieos/scripts/lib/host-env.sh
export HOME="\$BUILDER_HOME" USER="${ACCOUNT}"
exec /opt/aerieos/scripts/aerie "\$@"
EOF
    chmod 0755 "$AERIE_BIN"
}

# sudoers: the root helpers the account may run: the image's two, and on a
# machine of its own the one that carries the secrets folder across a move,
# which is root's here and the account can neither read nor write.
sudoers() {
    install -d -m 0750 "$(dirname "$SUDOERS")"
    printf '%s\n' "# Written by AerieOS's install-controller.sh: the image's two root helpers, and the secrets' carrier." \
        "${ACCOUNT} ALL=(root) NOPASSWD: /opt/aerieos/scripts/mint-runner-token" \
        "${ACCOUNT} ALL=(root) NOPASSWD: /opt/aerieos/scripts/deploy-key" \
        "${ACCOUNT} ALL=(root) NOPASSWD: /opt/aerieos/scripts/secrets-carry" > "$SUDOERS.new"
    chmod 0440 "$SUDOERS.new"
    if command -v visudo >/dev/null 2>&1 && ! visudo -cf "$SUDOERS.new" >/dev/null 2>&1; then
        rm -f "$SUDOERS.new"; die "the sudo rule did not check out (visudo -c), so it was not put in place"
    fi
    mv -f "$SUDOERS.new" "$SUDOERS"
}

# service: the controller under this machine's init, by the provisioner's
# own service writer. systemd's stop reaches the supervisor first and the
# rest after it is done (KillMode=mixed), which is the order `docker stop`
# gives the container: the terminals are saved before tmux goes.
service() {
    # On AerieOS the boot's own settings (aerieos-os-env.service)
    # are read beside the env file; elsewhere the file is simply not there.
    svc_install "$SERVICE" "AerieOS controller" "/opt/aerieos/scripts/host-boot.sh supervise" \
        "KillMode=mixed
TimeoutStopSec=30
EnvironmentFile=-/run/aerieos-os/env"
}

# wait_up: the dashboard answering on its port, or why not.
wait_up() {
    local i code
    for i in $(seq 1 60); do
        code="$(curl -s -o /dev/null -m 3 -w '%{http_code}' "http://127.0.0.1:${PORT}/" 2>/dev/null || true)"
        case "$code" in 000|"") sleep 2 ;; *) return 0 ;; esac
        [ "$i" -lt 60 ] || break
    done
    return 1
}

# lan_ip: this machine's address on its network, the one a remote node
# would reach the controller at: the one a route out leaves from, and on a
# network with no gateway, which has no route out and an address all the
# same, the first one a real interface holds (never a bridge or a tunnel
# this machine made itself). Nothing, and 1, where it has none.
lan_ip() {
    local a
    a="$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for (i = 1; i <= NF; i++) if ($i == "src") { print $(i + 1); exit }}' || true)"
    [ -n "$a" ] || a="$(ip -4 -o addr show scope global up 2>/dev/null \
        | awk '$2 !~ /^(lo$|docker|br-|virbr|veth|tailscale|wg|bb|lxc|cni|flannel)/ { split($4, p, "/"); print p[1]; exit }' || true)"
    [ -n "$a" ] || return 1
    printf '%s\n' "$a"
}

# ---- the actions ------------------------------------------------------------
checks() {
    load_core
    if in_container; then
        die "this is a container, and install-controller.sh installs a controller on a machine of its own: the container install is the image (docs/install.md)"
    fi
    [ "${AERIE_INSTALL_ROOT:-}" = "" ] || die "AERIE_INSTALL_ROOT is for the unit tests"
    [ "$(id -u)" -eq 0 ] || die "run this as root: sudo bash $0 $ACTION"
    preflight
    say "checking this machine as a controller"
    local py fail=0
    case "$INIT" in systemd|openrc|runit) chk ok "a service manager the controller runs under: ${INIT}" ;; esac
    if py="$(find_python)"; then chk ok "python: $py (3.$(py_minor "$py"))"
    elif command -v python3 >/dev/null 2>&1; then
        chk warn "python3 here is 3.$(py_minor python3) and the controller reads 3.${PY_MIN} or newer: the packages step installs one where the family has it, and stops when it does not"
    else chk warn "no python3 yet: the packages step installs it"; fi
    case "$WORKSPACE_DIR" in
        /workspace|/workspace/*) chk fail "--workspace ${WORKSPACE_DIR}: /workspace is this machine's node's synced copy of the spaces"; fail=1 ;;
        /*) chk ok "spaces: ${WORKSPACE_DIR}" ;;
        *) chk fail "--workspace ${WORKSPACE_DIR} is not a path from /"; fail=1 ;;
    esac
    local who
    who="$(ss -ltnpH "sport = :$PORT" 2>/dev/null | head -1)"
    if [ -z "$who" ] || printf '%s' "$who" | grep -q python3; then chk ok "port $PORT is free, or the controller's own"
    else chk fail "port $PORT is taken: ${who}"; fail=1; fi
    if id -u "$ACCOUNT" >/dev/null 2>&1 && ! grep -qx "$ACCOUNT" "$MADE" 2>/dev/null; then
        chk fail "${ACCOUNT} is an account here already, and not one this installer made: --account NAME"; fail=1
    fi
    [ "$fail" = 0 ] || { warn "this machine cannot take a controller as asked; nothing was changed"; exit 1; }
}

cmd_check() {
    checks
    printf '\n   %s can take an AerieOS controller.\n' "${PRETTY_NAME:-$ID}"
}

cmd_install() {
    local stamp ver rev dir py
    checks
    packages
    py="$(pick_python)" || die "no python 3.${PY_MIN} or newer installed here, and the controller reads nothing older: install one (python3.${PY_MIN}) and run this again"
    printf '   python: %s\n' "$py"
    extras
    make_account
    folders
    read -r ver rev <<<"$(tree_stamp "$TREE")"
    dir="$RELEASES/$(release_name "$ver")"
    say "release ${ver}"
    install -d -m 0755 "$RELEASES"
    lay_out "$TREE" "$dir" "$ver" "$rev"
    flip "$dir"
    prune
    env_file
    bb_wrapper
    sudoers
    say "service: ${SERVICE}"
    service
    wait_up || die "the controller did not answer on port ${PORT}: journalctl -u ${SERVICE} (or the boot log in $(state_dir)/logs) says why"
    printf '   up: http://%s:%s\n' "$(lan_ip || echo localhost)" "$PORT"
    if [ "$NODE" = 1 ]; then
        # The wall before the node: its first hello asks bb-session whether
        # a session may start, and the answer has to be this one.
        wall_write
        own_node
    fi
    stamp="$(lan_ip || echo localhost)"
    cat <<EOF

== done

The controller is at http://${stamp}:${PORT}. Open it and make the owner
account: until somebody does, it serves that page and nothing else.

  sudo aerie status                  what it is running, as the container's aerie says it
  sudo systemctl status ${SERVICE}
  ${ENV_FILE}   its settings

Its state is $(state_dir), its projects $(env_get WORKSPACE).
EOF
}

# ---- the appliance image ----------------------------------------
# cmd_stage: inside the image's root while mkosi builds it: root, the
# packages in, no service manager running, the checkout at $TREE. What
# --install does up to the service, enabled for the first boot and not
# started; the version is the build's (AERIE_STAGE_VERSION and AERIE_STAGE_REV from
# image/build.sh), since the checkout's git is another user's in the chroot.
cmd_stage() {
    local ver rev dir py
    load_core
    [ "$(id -u)" -eq 0 ] || die "--stage runs as root inside the image's root"
    [ -d /usr/lib/aerieos-os ] || die "--stage is for the appliance image's tree (image/), which carries /usr/lib/aerieos-os"
    INIT=systemd
    py="$(pick_python)" || die "the image has no python 3.${PY_MIN} or newer: image/mkosi.conf"
    printf '   python: %s\n' "$py"
    extras
    make_account
    folders
    if [ -n "${AERIE_STAGE_VERSION:-}" ]; then ver="$AERIE_STAGE_VERSION"; rev="${AERIE_STAGE_REV:-unstamped}"
    else read -r ver rev <<<"$(tree_stamp "$TREE")"; fi
    dir="$RELEASES/$(release_name "$ver")"
    say "release ${ver}, staged"
    install -d -m 0755 "$RELEASES"
    lay_out "$TREE" "$dir" "$ver" "$rev"
    flip "$dir"
    env_file
    bb_wrapper
    sudoers
    say "service: ${SERVICE}, enabled for the first boot"
    AERIE_SVC_NO_START=1 service
}

# cmd_firstboot: the first boot of an appliance disk
# (aerieos-os-firstboot.service): the controller is up by its own
# service, so this is --install's last step, the wall and this machine as
# the controller's node. own_node writes the marker the unit's condition
# reads, so it runs once; a boot that fails it (no network yet) runs it
# again at the next.
cmd_firstboot() {
    load_core
    [ "$(id -u)" -eq 0 ] || die "--firstboot runs as root, from its unit"
    [ -f "$ENV_FILE" ] || die "no staged controller here ($ENV_FILE): --firstboot is the appliance image's"
    INIT=systemd
    say "first boot: waiting for the controller on port ${PORT}"
    if ! wait_up; then
        # The service's own last words on the console, beside the failure:
        # whoever stands at a new machine, and the image's boot test, which
        # reads nothing but the console, see why without a root shell.
        journalctl -u "$SERVICE" -n 30 --no-pager -o cat 2>/dev/null | sed 's/^/   /' || true
        die "the controller did not answer on port ${PORT}: its last lines are above, and journalctl -u ${SERVICE} has the rest"
    fi
    wall_write
    local f
    if [ -r "$OS_FEATURES_FILE" ]; then
        while read -r f; do
            case "$f" in vmhost|firewall|iommu) OS_FEATURES+=(--feature "$f") ;; "") ;; *) warn "not a feature the installer offers: $f (left out)" ;; esac
        done < "$OS_FEATURES_FILE"
        [ "${#OS_FEATURES[@]}" -eq 0 ] || printf '   features asked for at install: %s\n' "$(tr '\n' ' ' < "$OS_FEATURES_FILE")"
    fi
    # Tried again here, inside the unit: a network that comes up a minute
    # after the controller (an address still being asked for) is the usual
    # reason, and a machine nobody restarts would wait for ever otherwise.
    local try=1 tries="${AERIE_FIRSTBOOT_TRIES:-12}"
    until own_node; do
        [ "$try" -lt "$tries" ] || die "this machine did not become its controller's node in ${tries} tries (above): the unit runs again at the next boot"
        try=$((try + 1))
        warn "trying again in ${AERIE_FIRSTBOOT_WAIT:-30} seconds (${try} of ${tries})"
        sleep "${AERIE_FIRSTBOOT_WAIT:-30}"
    done
    # Said on the console as the failure is, so whatever watches a first
    # boot (the image's boot test) stops on it rather than waiting it out.
    say "first boot: this machine is its controller's node"
}

# cmd_own_follow: at a boot (aerieos-os-own-node.service), this machine's
# node pointed at the address the machine has now. Its node reaches its
# controller at this machine's own address on its network, written when it
# enrolled; a machine given another address since (a lease that moved, a
# cable into another network) kept a node that dialed the old one for ever.
# The agent's own verb moves the address in its record, and only to one
# this machine holds; then the provisioner's own run writes the session
# port's rule for it, as a reinstall does, and the agent starts on it.
# Nothing to do, and nothing said, where the address is the one it has.
cmd_own_follow() {
    load_core
    [ "$(id -u)" -eq 0 ] || [ -n "${AERIE_INSTALL_ROOT:-}" ] || die "--own-follow runs as root, from its unit"
    [ -f "$OWN_MARK" ] || return 0
    local ip said agent="${AERIE_AGENT_BIN:-/usr/local/sbin/aerieos-agent}" prov="$OPT/nodes/provision-linux.sh"
    local -a dev=() who=()
    [ "$DEV" = 1 ] && dev=(--dev)
    [ "$SESSION_GIVEN" = 1 ] && who=(--session-user "$SESSION_USER")
    [ -x "$agent" ] || return 0
    ip="$(lan_ip)" || { warn "this machine has no address on a network yet, so its node keeps the controller's address it has"; return 0; }
    said="$("$agent" record own-address "$ip" 2>&1)" || { warn "this machine's node was not pointed at ${ip}: ${said}"; return 0; }
    [ "$said" = changed ] || return 0
    say "this machine's address is ${ip} now: its node follows the controller there"
    printf 'http://%s:%s\n' "$ip" "$PORT" > "$OWN_MARK"
    bash "$prov" "${who[@]}" --user "$JOBS_USER" --beside-controller "${dev[@]}" \
        || warn "provisioning this machine's node again did not finish (above): its session port's rule may still name the old address"
    svc_restart aerieos-agent 2>/dev/null || true
}

# ---- updates: the release fetched and put in place as an image pull is -----
# release_signed TAG FILE NAME DIR: FILE, which the release TAG carries as
# NAME, is the file the release's signed list names: SHA256SUMS and
# its signature are fetched into DIR, the signature is verified against
# this install's signers, and FILE's own sha256 is the one the list gives
# NAME. The tag says who may have signed: the namespace a signer is named
# for is the channel, a pre-release (vX.Y.Z-dev.N, -rc.N, any name) takes a
# list signed in either, and a stable release (vX.Y.Z) takes aerieos-release
# alone, so the key the release build holds, which signs dev builds as they
# publish themselves, can never sign a stable release. A list that is
# unsigned, signed by nobody this install names or by somebody the tag may
# not have, or one that does not name the file, stops the update with the
# reason, and so does an install that names no signer at all: every tree
# ships config/release-signers, so one without it is not a tree a release
# made. The rule the OS updater (osimage.py), the stick maker
# (tools/aerieos-stick.py) and the Library's downloads (apps.py) follow;
# test_release_signing.py holds the four to one table of cases.
release_signed() {
    local tag="$1" file="$2" name="$3" d="$4" keys may ns="" want have rel who
    keys="$(grep -v '^[[:space:]]*#' "$SIGNERS" 2>/dev/null | grep -c . || true)"
    if [ "${keys:-0}" -eq 0 ]; then
        die "this install names no release signer (its config/release-signers is missing or empty), so ${tag}'s signature cannot be checked: not taken"
    fi
    if [[ "$tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
        may="aerieos-release"
    elif [[ "$tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+-[a-z][a-z0-9]*\.[0-9]+$ ]]; then
        may="aerieos-release aerieos-dev"
    else
        die "${tag} is not a release's tag (vX.Y.Z, or vX.Y.Z-dev.N for a pre-release), so who may sign it cannot be told: not taken"
    fi
    if [ "$may" = aerieos-release ] && ! grep -v '^[[:space:]]*#' "$SIGNERS" | grep -q '^[[:space:]]*aerieos-release[[:space:]]'; then
        die "${tag} is a stable release and no stable signer is named yet: this install names only the key dev builds are signed with, and a stable release is signed by its own key's holder; not taken"
    fi
    command -v ssh-keygen >/dev/null 2>&1 || die "ssh-keygen is not here to check the release's signature: not taken"
    if ! release_file "${tag}/SHA256SUMS" "$d/SHA256SUMS" || ! release_file "${tag}/SHA256SUMS.sig" "$d/SHA256SUMS.sig"; then
        die "${tag} carries no signed list of its files (SHA256SUMS and SHA256SUMS.sig): it was made before releases were signed, or its key's holder has not signed it yet; not taken"
    fi
    # Each signer is asked for in the one namespace it is named for.
    for want in aerieos-release aerieos-dev; do
        if ssh-keygen -Y verify -f "$SIGNERS" -I "$want" -n "$want" -s "$d/SHA256SUMS.sig" < "$d/SHA256SUMS" >/dev/null 2>&1; then
            ns="$want"; break
        fi
    done
    [ -n "$ns" ] || die "${tag}'s list of files is signed by no key this install names: not taken"
    case " $may " in
        *" $ns "*) ;;
        *) die "${tag} is a stable release and its list is signed by the key dev builds are signed with: a stable release takes its own key's signature alone; not taken" ;;
    esac
    # The file's own bytes against the list, whatever the sha256 beside it says.
    want="$(awk -v n="$name" 'NF == 2 { f = $2; sub(/^\*/, "", f); if (f == n) { print tolower($1); exit } }' "$d/SHA256SUMS")"
    [ -n "$want" ] || die "${name} is not in the list of files ${tag} signed: not taken"
    have="$(sha256sum "$file" | awk '{print $1}')"
    [ "$want" = "$have" ] || die "${name} is not the file ${tag} signed: its bytes are not the ones the signed list names; not taken"
    who="AerieOS's release key"
    [ "$ns" = aerieos-release ] || who="the key AerieOS's dev builds are signed with"
    printf '   %s is the file %s'"'"'s list names, signed by %s\n' "$name" "$tag" "$who" >&2
}

# fetch_tree [TAG]: the release's controller bundle, which the
# release workflow publishes as aerieos-controller-X.Y.Z.tar.gz with its
# sha256 beside it and a build attestation from GitHub: the archive checked
# against the sha256, against the attestation where gh is here to ask, and
# against the release's signed list of its files (release_signed). A release
# that carries no bundle is not taken: the oldest release an install can come
# from carries one (stateversion.SUPPORTED_FROM, and a release moves forward
# only), and a tag's source archive is signed by nobody. With no tag named,
# the newest on the channel and line this install follows as the site lists
# them (newest_release); where the site does not answer, the newest stable
# release read from the releases page's redirect the way the Dockerfile
# reads its tools' (no API budget), else the newest published release,
# whatever the channel. The tree's directory is printed.
fetch_tree() {
    local tag="${1:-}" d base ver sum
    if [ -z "$tag" ]; then
        tag="$(newest_release)"
        [ "$tag" != - ] || die "no published release is on the release line this install follows (AERIE_RELEASE_LINE): nothing fetched"
    fi
    if [ -z "$tag" ]; then
        tag="$(curl -fsSLI -o /dev/null -w '%{url_effective}' "https://github.com/${REPO}/releases/latest" 2>/dev/null || true)"
        tag="${tag##*/}"
        # No stable release yet: the newest published release, a dev build.
        case "$tag" in
            v[0-9]*) ;;
            *) tag="$(curl -fsSL "https://api.github.com/repos/${REPO}/releases?per_page=1" 2>/dev/null \
                      | python3 -c 'import json, sys; print(str((json.load(sys.stdin) or [{}])[0].get("tag_name") or ""))' 2>/dev/null || true)" ;;
        esac
        case "$tag" in v[0-9]*) ;; *) die "could not tell which release is the newest (https://github.com/${REPO}/releases/latest)" ;; esac
    fi
    d="$(mktemp -d /tmp/aerieos-release.XXXXXX)"
    ver="${tag#v}"
    base="https://github.com/${REPO}/releases/download/${tag}/aerieos-controller-${ver}.tar.gz"
    local http
    release_file "${tag}/aerieos-controller-${ver}.tar.gz" "$d/release.tar.gz" || true
    http="$RELEASE_FILE_HTTP"
    if [ "$http" = 200 ]; then
        release_file "${tag}/aerieos-controller-${ver}.tar.gz.sha256" "$d/release.tar.gz.sha256" || die "the bundle has no sha256 beside it at ${base}.sha256, so it is not taken"
        sum="$(awk '{print $1}' "$d/release.tar.gz.sha256")"
        echo "${sum}  $d/release.tar.gz" | sha256sum -c - >/dev/null 2>&1 \
            || die "the bundle does not match its sha256 (${base}): not taken"
        printf '   bundle %s, sha256 %s\n' "$(basename "$base")" "${sum:0:12}" >&2
        if command -v gh >/dev/null 2>&1; then
            # The attestation read from GitHub's public API and verified with
            # --bundle, which asks gh for no sign-in, where a root shell has
            # none and every update was refused; a gh too old for --bundle
            # asks GitHub itself, as before.
            local att=()
            if gh attestation verify --help 2>&1 | grep -q -- '--bundle' \
                    && { curl -fsSL --connect-timeout 10 -H 'Accept: application/vnd.github+json' -o "$d/att.json" \
                            "${SITE}/attestation/sha256:${sum}" 2>/dev/null \
                         || curl -fsSL -H 'Accept: application/vnd.github+json' -o "$d/att.json" \
                            "https://api.github.com/repos/${REPO}/attestations/sha256:${sum}" 2>/dev/null; } \
                    && python3 -c 'import json, sys; a = json.load(open(sys.argv[1])).get("attestations") or []; open(sys.argv[2], "w").write("".join(json.dumps(x["bundle"]) + "\n" for x in a if isinstance(x.get("bundle"), dict))); sys.exit(0 if a else 1)' \
                        "$d/att.json" "$d/att.jsonl" 2>/dev/null; then
                att=(--bundle "$d/att.jsonl")
            fi
            if gh attestation verify "$d/release.tar.gz" "${att[@]}" --repo "$REPO" \
                    --cert-identity-regex "$SIGNER_IDENTITY" >/dev/null 2>&1; then
                printf '   build attestation: verified by gh\n' >&2
            else
                die "gh attestation verify refused the bundle: not taken (a build not made by the release workflow, or a gh that wants a sign-in: gh auth login)"
            fi
        else
            printf '   build attestation: gh is not here to check it; the sha256 is what held\n' >&2
        fi
        # ...and the file the release's signed list names, by a key this
        # install already holds: who changes the repository can
        # build and attest a bundle and put a sha256 beside it, not sign
        # the list.
        release_signed "$tag" "$d/release.tar.gz" "aerieos-controller-${ver}.tar.gz" "$d"
    else
        # A bundle that cannot be fetched (a release that carries none, a
        # server error, an asset taken off) is refused, never replaced by
        # something unverified.
        die "the controller bundle could not be fetched (${base}: HTTP ${http:-no answer}): not taken"
    fi
    tar -xzf "$d/release.tar.gz" -C "$d"
    local top
    top="$(find "$d" -mindepth 1 -maxdepth 1 -type d | head -1)"
    [ -f "$top/Dockerfile" ] && [ -f "$top/nodes/install-controller.sh" ] || die "${tag}'s archive is not an AerieOS tree that installs bare metal"
    # The commit, from the header git writes on every archive.
    python3 -c 'import sys, tarfile; print(tarfile.open(sys.argv[1]).pax_headers.get("comment", ""))' \
        "$d/release.tar.gz" > "$top/.release-rev" 2>/dev/null || true
    # The version, from the tag whose signed list named this bundle, where
    # the bundle does not say its own.
    [ -s "$top/.release-version" ] || printf '%s\n' "$ver" > "$top/.release-version"
    printf '%s' "$top"
}

# gate TREE VERSION: whether that build would start on this state, asked of
# its own stateversion.py before anything is changed.
gate() {
    local t="$1" ver="$2" state
    state="$(state_dir)"
    [ -n "$state" ] || die "the controller's state folder could not be told: nothing changed"
    AERIE_VERSION="$ver" PATH="$SHIM:$PATH" python3 "$t/scripts/dashboard/stateversion.py" check "$state"
}

cmd_update() {
    local t ver rev dir cur
    # An AerieOS image is updated whole, into its other slot. Its root is
    # the slot's, read-only under an overlay kept in memory: a release laid
    # out here would be gone at the next restart, with the state it migrated
    # left ahead of the controller the slot starts. Building the image
    # (--stage) and its boots (--firstboot, --own-follow) never come here.
    [ ! -d "$P/usr/lib/aerieos-os" ] || die "this machine runs the AerieOS image, which is updated whole and never by this installer: use Update under This controller's Updates on the dashboard"
    [ -L "$OPT" ] || die "no controller is installed here by this script (no $OPT link): --install first"
    load_core
    [ "$(id -u)" -eq 0 ] || die "run this as root: sudo bash $0 --update"
    if [ -n "$FROM" ]; then
        t="$(cd "$FROM" && pwd)"
    else
        say "fetching ${RELEASE:-the newest release}"
        t="$(fetch_tree "$RELEASE")"
    fi
    # The new release's own installer lays the new release out, the way the
    # new image's own entrypoint is what starts it.
    if [ "${AERIE_UPDATE_HANDOFF:-}" != 1 ] && [ "$(cd "$t/nodes" && pwd)" != "$HERE" ]; then
        [ -f "$t/nodes/install-controller.sh" ] || die "$t is not an AerieOS tree that installs bare metal"
        if [ "$DEV" = 1 ]; then
            AERIE_UPDATE_HANDOFF=1 exec bash "$t/nodes/install-controller.sh" --update --from "$t" --dev
        fi
        AERIE_UPDATE_HANDOFF=1 exec bash "$t/nodes/install-controller.sh" --update --from "$t"
    fi
    read -r ver rev <<<"$(tree_stamp "$t")"
    cur="$(sed -n 's/^[A-Z]*_VERSION=//p' "$OPT/build.env" 2>/dev/null | head -1 || true)"
    say "update: ${cur:-?} to ${ver}"
    # Never back to an older release (no roll
    # back): a signed older one still carries the holes later ones closed.
    # The way back after a failed update is back_to_previous, never this.
    if stamp_cannot_say "$cur" "$ver"; then
        printf '   %s was stamped here by its number alone, which says no build: %s is taken\n' "$cur" "$ver"
    elif [ -n "$cur" ] && [[ "$(ver_key "$ver")" < "$(ver_key "$cur")" ]]; then
        die "${ver} is older than ${cur}, which runs here: an update never moves back to an older release"
    fi
    if [ "$ver" = "$cur" ] && [ "$(sed -n 's/^[A-Z]*_IMAGE_REV=//p' "$OPT/build.env" | head -1)" = "$rev" ]; then
        printf '   already on it\n'; return 0
    fi
    # The state version gate, before anything moves: a release that would
    # refuse this state changes nothing here.
    gate "$t" "$ver" || die "${ver} will not start on this state (above), so nothing was changed"
    packages
    pick_python >/dev/null || die "no python 3.${PY_MIN} or newer here"
    dir="$RELEASES/$(release_name "$ver")"
    # The same version from another commit would be laid out over the
    # release that is running, and leave nothing to go back to.
    if [ "$(readlink -f "$OPT" 2>/dev/null)" = "$(readlink -f "$dir" 2>/dev/null)" ]; then
        die "${ver} is the release running here, from another commit (${rev:-unstamped}): its folder is not laid out again under it; move to a later version"
    fi
    lay_out "$t" "$dir" "$ver" "$rev"
    flip "$dir"
    prune
    # The env file keeps its values, and gains what the release's template
    # added; the service is written again, then restarted on the new release.
    TREE="$t" env_file
    bb_wrapper
    # The wall again, for the folders the env file may name now.
    if [ -f "$OWN_MARK" ]; then
        wall_write
    fi
    service
    if wait_up; then
        printf '   %s is up\n' "$ver"
    else
        # Not answering: back by itself, the state the newer
        # build may have moved on put back from the copy it took, so the
        # machine is never left on a build that does not come up.
        warn "${ver} did not answer on port ${PORT}: journalctl -u ${SERVICE} says why; going back to ${cur:-the one before} now"
        if [ -L "$RELEASES/.previous" ] && back_to_previous; then
            warn "back on ${cur:-the one before}; ${ver} is kept beside it for a look"
            # Written down for the controller it went back to, which counts
            # an update that did not come up (count.py) and was asked of no
            # page: root's file in root's folder, the release and when.
            if printf '%s %s\n' "${ver#v}" "$(date +%s)" > "$ETC/went-back" 2>/dev/null; then chmod 644 "$ETC/went-back"; fi
        else
            warn "going back did not go through either: journalctl -u ${SERVICE} says why"
        fi
        exit 1
    fi
}

# ver_key VERSION: a string that sorts as versions do: X.Y.Z, then a dev
# build (-dev.N) before the release it leads to, by its number; a
# checkout's +SHORT is not part of the order.
ver_key() {
    local v="${1#v}" base rel=1 n=0 a b c
    v="${v%%+*}"
    base="${v%%-*}"
    if [ "$v" != "$base" ]; then
        rel=0
        n="${v##*.}"
        case "$n" in ''|*[!0-9]*) n=0 ;; esac
    fi
    IFS=. read -r a b c <<<"$base"
    case "$a$b$c" in ''|*[!0-9]*) a=0 b=0 c=0 ;; esac
    printf '%06d%06d%06d%d%09d' "$((10#$a))" "$((10#$b))" "$((10#$c))" "$rel" "$((10#$n))"
}

# back_to_previous: the release before, put back by an update whose new
# release did not answer. Boot safety, not a downgrade: it is
# never a verb of its own (no roll back).
back_to_previous() {
    local prev newver oldver state
    [ -L "$RELEASES/.previous" ] || die "there is no release before this one to go back to"
    prev="$(readlink "$RELEASES/.previous")"
    [ -d "$prev" ] || die "the release before ($prev) is gone"
    newver="$(sed -n 's/^[A-Z]*_VERSION=//p' "$OPT/build.env" 2>/dev/null | head -1 || true)"
    oldver="$(sed -n 's/^[A-Z]*_VERSION=//p' "$prev/build.env" 2>/dev/null | head -1 || true)"
    state="$(state_dir)"
    [ -n "$state" ] || die "the controller's state folder could not be told: nothing changed"
    say "back: ${newver:-?} to ${oldver:-?}"
    svc_stop "$SERVICE"
    # Stopped, or nothing is put back: the restore moves its database aside,
    # which a controller still writing would go on writing into.
    if svc_active "$SERVICE"; then
        die "the controller did not stop, so its state is not put back: stop ${SERVICE}, then sudo bash $0 --update --from ${prev}"
    fi
    # The newer build may have moved the state on, which the older one
    # refuses; then the copy the newer one took before it migrated is put
    # back, and what the state held is kept beside it.
    # The restore is the newer release's own (an older one may predate it).
    if ! gate "$prev" "$oldver" 2>/dev/null; then
        # As the controller's account, whose folder it is, never as root:
        # root following a link the account could plant in its own state
        # would move files where the account chose.
        setpriv --reuid="$ACCOUNT" --regid="$(id -gn "$ACCOUNT")" --init-groups \
            env PATH="$SHIM:$PATH" python3 "$OPT/scripts/dashboard/stateversion.py" restore "$state" "$newver" \
            || { svc_restart "$SERVICE" || true; die "the state could not be put back to what ${oldver} reads, so ${newver} is started again"; }
    fi
    flip "$prev"
    service
    wait_up || die "${oldver} did not answer on port ${PORT}: journalctl -u ${SERVICE} says why"
    printf '   %s is up again\n' "$oldver"
}

# This machine is a node: its agent's file is here under today's name or an
# earlier one.
node_here() {
    local s
    for s in ${PRODUCT_SLUG:-aerieos} ${PRODUCT_EARLIER_SLUGS:-}; do
        [ ! -f "/etc/$s/node.json" ] || return 0
    done
    return 1
}

cmd_remove() {
    local what
    load_core
    [ "$(id -u)" -eq 0 ] || die "run this as root: sudo bash $0 --remove"
    what="the ${SERVICE} service, ${OPT} and ${RELEASES}, ${AERIE_BIN}, the sudo rule and the wall"
    node_here && [ -f "$ETC/own-node" ] && what="${what}, and this machine's node (provision-linux.sh --remove)"
    if [ "$PURGE" = 1 ]; then
        # What --purge removes is the installer's own folders; a state the env
        # file moved elsewhere is named as staying, not as gone.
        local st; st="$(state_dir)"
        case "$st" in "$VAR"/*) st="" ;; esac
        what="${what}; and with --purge: ${VAR}, ${ETC} and the account ${ACCOUNT} where this installer made it. The projects in $(env_get WORKSPACE 2>/dev/null || echo "$WORKSPACE_DIR")${st:+ and the state at ${st}} stay"
    fi
    printf 'This takes away: %s.\n' "$what"
    if [ -z "$ASSUME_YES" ]; then
        read -r -p "Go ahead? [y/N] " ans
        case "$ans" in y|Y|yes) ;; *) echo "nothing was changed"; exit 0 ;; esac
    fi
    if node_here && [ -f "$ETC/own-node" ]; then
        say "this machine's node"
        bash "$OPT/nodes/provision-linux.sh" --remove --yes || warn "the node's own uninstall did not finish: sudo bb-sandbox uninstall"
    fi
    say "the controller"
    svc_stop "$SERVICE"
    case "$INIT" in
        systemd) systemctl disable "$SERVICE" >/dev/null 2>&1 || true
                 rm -f "/etc/systemd/system/${SERVICE}.service"; systemctl daemon-reload ;;
        openrc)  rc-update del "$SERVICE" default >/dev/null 2>&1 || true; rm -f "/etc/init.d/${SERVICE}" ;;
        runit)   rm -f "/var/service/${SERVICE}"; rm -rf "/etc/sv/${SERVICE}" ;;
    esac
    wall_remove
    rm -f "$AERIE_BIN" "$SUDOERS"
    rm -rf "$RELEASES" "$SHIM"
    rm -f "$OPT"
    if [ "$PURGE" = 1 ]; then
        purge_state
    else
        printf '   the state (%s), the env file, the secrets and %s stay: --install puts the controller back on them\n' \
            "$VAR/config" "$ACCOUNT"
    fi
}

# ---- the controller's own node --------------------------------------------------
# own_node: this machine as an ordinary agent node of its own controller,
# made the way any node is: a token minted from a shell on the controller
# (aerie nodes enroll-token --own), then provision-linux.sh run as it is, from
# the release, with --beside-controller, and with what an Enroll script
# carries (--pins): the release key, which this node pins as any other does
# and then takes its agent updates only signed, and the digest and the
# signature the agent it fetches is held to. It dials the controller at the
# address a remote node would (this machine's own on its network), so a
# session there reaches it by that address and port and by nothing else.
# A machine that is a node already is left as it is: of this controller,
# provisioned again for a newer agent and bb-session; of another, said.
OWN_MARK="$ETC/own-node"
# The features the installer on the ISO was asked for, turned
# on with the node at the first boot: one id per line, on the data partition.
OS_FEATURES_FILE="$P/var/lib/aerieos-os/features"
declare -a OS_FEATURES=()
own_node() {
    local ip name tok minted ctl prov="$OPT/nodes/provision-linux.sh"
    local -a dev=() pins=() who=()
    [ "$DEV" = 1 ] && dev=(--dev)
    [ "$SESSION_GIVEN" = 1 ] && who=(--session-user "$SESSION_USER")
    say "this machine as a node of its own controller"
    ip="$(lan_ip)" || true
    [ -n "$ip" ] || { warn "this machine has no address on a network, so it cannot be a node of itself: --install again once it has one"; return 1; }
    ctl="http://${ip}:${PORT}"
    if node_here; then
        if [ -f "$OWN_MARK" ]; then
            bash "$prov" "${who[@]}" --user "$JOBS_USER" --beside-controller "${dev[@]}" \
                || warn "provisioning this machine's node again did not finish (above)"
        else
            warn "this machine is a node already, enrolled by another run or another controller: left as it is (provision-linux.sh --remove takes it away, and --install then makes it this controller's)"
        fi
        return 0
    fi
    name="$(hostname -s 2>/dev/null || hostname)"
    minted="$("$AERIE_BIN" nodes enroll-token "$name" --user "$JOBS_USER" --own --pins)" \
        || { warn "the controller would not mint this machine a token (above)"; return 1; }
    # The token on the first line, then the provisioner's words a line each.
    tok="${minted%%$'\n'*}"
    mapfile -t pins < <(printf '%s\n' "$minted" | sed 1d)
    case " ${pins[*]} " in
        *" --release-key "*) ;;
        *) warn "the controller named no release key for this machine to pin (its config/aerieos-release.pub): this machine's node takes agent updates on the controller's word" ;;
    esac
    # The token by a file only root reads, never on the provisioner's
    # command line, which every account here can read while it runs.
    local tokf
    tokf="$(umask 077; mktemp)"
    printf '%s\n' "$tok" > "$tokf"
    bash "$prov" --controller "$ctl" --token-file "$tokf" --user "$JOBS_USER" "${who[@]}" \
        "${pins[@]}" --beside-controller "${dev[@]}" "${OS_FEATURES[@]}" || { rm -f "$tokf"; warn "this machine did not enroll as a node (above); --install again tries again"; return 1; }
    rm -f "$tokf"
    printf '%s\n' "$ctl" > "$OWN_MARK"
    printf '   enrolled as %s, at %s\n' "$name" "$ctl"
    printf '   Give this machine a fixed address: the node reaches its controller at %s.\n' "$ip"
}

# ---- the wall ---------------------------------------------------------------------
# What a session on this machine's node never reaches (docs/decisions.md, "A
# controller installed bare metal, and its own node"): /etc/bb-session.wall
# names the controller's folders, which bb-session covers in every view and
# holds to their owners and modes before it starts a session. The
# controller keeps no port on the loopback that answers without a sign-in
# (its terminals are the dashboard's own), so the wall names none, and
# the port table an earlier install wrote is taken away.
# wall_tables_remove: the wall's table and its boot one-shot, as an install
# from before made them, taken away under every slug they had.
wall_tables_remove() {
    local s
    for s in ${PRODUCT_SLUG:-} ${PRODUCT_EARLIER_SLUGS:-}; do
        command -v nft >/dev/null 2>&1 && nft delete table inet "${s}_wall" >/dev/null 2>&1 || true
        boot_oneshot_remove "$s-wall" wall.nft
    done
}
WALL_NFT="$P/etc/aerieos-controller/wall.nft"

# wall_cover: the folders, from the env file as the controller reads it,
# each once and none inside another.
wall_cover() {
    local p s out=() kept=() runs=()
    # The run folder and the key file under every name a boot has made them by.
    for s in ${PRODUCT_SLUG:-} ${PRODUCT_EARLIER_SLUGS:-}; do runs+=("/run/$s" "/run/$s-key"); done
    for p in "$VAR" "$ETC" ${runs[@]+"${runs[@]}"} "$(dirname "$(env_get SSH_AUTH_SOCK)")" \
             "$(env_get DASHBOARD_STATE)" "$(env_get BUILDER_HOME)" "$(env_get SDK_ROOT)" \
             "$(env_get WORKSPACE)" "$(env_get AERIE_SECRETS_DIR)"; do
        case "$p" in /?*) out+=("${p%/}") ;; esac
    done
    while read -r p; do
        local inside=0 k
        for k in "${kept[@]}"; do
            case "$p" in "$k"|"$k"/*) inside=1 ;; esac
        done
        [ "$inside" = 1 ] || kept+=("$p")
    done < <(printf '%s\n' "${out[@]}" | awk '{print length, $0}' | sort -n | cut -d' ' -f2- | awk '!seen[$0]++')
    (IFS=:; printf '%s' "${kept[*]}")
}

wall_write() {
    say "the wall: what a session on this machine never reaches"
    {
        printf '# Written by AerieOS'"'"'s install-controller.sh (R90): this machine is an AerieOS\n'
        printf '# controller, and a session on its node is kept out of what follows. bb-session\n'
        printf '# covers every folder in COVER in a session'"'"'s view and starts none unless the\n'
        printf '# session and job accounts reach none of it.\n'
        printf 'ACCOUNT=%s\nJOBS_USER=%s\nCOVER=%s\nPORTS=\n' "$ACCOUNT" "$JOBS_USER" "$(wall_cover)"
    } > "$WALL_FILE.new"
    chmod 0644 "$WALL_FILE.new"
    mv -f "$WALL_FILE.new" "$WALL_FILE"
    rm -f "$WALL_NFT"
    if [ -z "$P" ]; then
        wall_tables_remove
    fi
    printf '   %s: %s\n' "$WALL_FILE" "$(wall_cover)"
}

# boot_oneshot NAME DESC CMD: run once now and at every boot, the way this
# init runs a one-shot (the provisioner's session ports, the same three).
boot_oneshot() {
    local name="$1" desc="$2" cmd="$3" agents="" s
    for s in ${PRODUCT_SLUG:-aerieos} ${PRODUCT_EARLIER_SLUGS:-}; do agents="${agents} ${s}-agent.service"; done
    case "$INIT" in
        systemd)
            cat > "/etc/systemd/system/${name}.service" <<EOF
[Unit]
Description=${desc}
After=network-pre.target
Wants=network-pre.target
Before=network.target ${SERVICE}.service${agents}

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=${cmd}

[Install]
WantedBy=multi-user.target
EOF
            systemctl daemon-reload
            systemctl enable "$name" >/dev/null 2>&1 || true ;;
        openrc)
            install -d -m 0755 /etc/local.d
            printf '#!/bin/sh\n# %s\n%s\n' "$desc" "$cmd" > "/etc/local.d/${name}.start"
            chmod 0755 "/etc/local.d/${name}.start"
            rc-update add local default >/dev/null 2>&1 || true ;;
        runit)
            touch /etc/rc.local; chmod 0755 /etc/rc.local
            grep -qF "$cmd" /etc/rc.local || printf '%s\n' "$cmd" >> /etc/rc.local ;;
    esac
}

# boot_oneshot_remove NAME MATCH: a one-shot boot_oneshot made, taken away
# (MATCH: what its line in rc.local names).
boot_oneshot_remove() {
    case "$INIT" in
        systemd) systemctl disable "$1" >/dev/null 2>&1 || true
                 rm -f "/etc/systemd/system/$1.service" ;;
        openrc)  rm -f "/etc/local.d/$1.start" ;;
        # No rc.local is nothing to remove, not a failure: under set -e the
        # test's 1 ended an update after its flip and a --remove halfway.
        runit)   [ ! -f /etc/rc.local ] || sed -i "\\|$2|d" /etc/rc.local ;;
    esac
}

wall_remove() {
    rm -f "$WALL_FILE" "$WALL_NFT"
    wall_tables_remove
}

main() {
    [ $# -gt 0 ] || { usage; exit 0; }
    while [ $# -gt 0 ]; do
        case "$1" in
            --check|--install|--update|--remove|--stage|--firstboot|--own-follow)
                [ -z "$ACTION" ] || die "one action at a time: ${ACTION} and $1"
                ACTION="$1"; shift ;;
            --workspace) WORKSPACE_DIR="${2:?--workspace needs a path}"; shift 2 ;;
            --port) PORT="${2:?--port needs a number}"; shift 2 ;;
            --account) ACCOUNT="${2:?--account needs a name}"; shift 2 ;;
            --jobs-user) JOBS_USER="${2:?}"; shift 2 ;;
            --session-user) SESSION_USER="${2:?}"; SESSION_GIVEN=1; shift 2 ;;
            --docker) DOCKER_GROUP=1; shift ;;
            --no-node) NODE=0; shift ;;
            --dev) DEV=1; shift ;;
            --release) RELEASE="${2:?--release needs a tag}"; shift 2 ;;
            --from) FROM="${2:?--from needs a folder}"; shift 2 ;;
            --yes) ASSUME_YES=1; shift ;;
            --purge) PURGE=1; shift ;;
            -h|--help) usage; exit 0 ;;
            *) echo "unknown option: $1" >&2; usage >&2; exit 1 ;;
        esac
    done
    case "$PORT" in ''|*[!0-9]*) die "--port takes a number" ;; esac
    case "$ACCOUNT" in [a-z_][a-z0-9_-]*) ;; *) die "--account takes an account name" ;; esac
    # An install that is here already keeps its own answers.
    if [ -f "$ENV_FILE" ]; then
        ACCOUNT="$(env_get AERIE_ACCOUNT)"; ACCOUNT="${ACCOUNT:-aerieos}"
        PORT="$(env_get DASHBOARD_PORT)"; PORT="${PORT:-7680}"
    fi
    case "$ACTION" in
        --check) cmd_check ;;
        --install) cmd_install ;;
        --update) cmd_update ;;
        --remove) cmd_remove ;;
        --stage) cmd_stage ;;
        --firstboot) cmd_firstboot ;;
        --own-follow) cmd_own_follow ;;
        *) usage; exit 1 ;;
    esac
}

# Sourced by the unit tests for its functions: nothing runs.
[ "${AERIE_CONTROLLER_LIB:-0}" = 1 ] && return 0
main "$@"
