#!/usr/bin/env bash
#
# Turn a fresh Linux machine into an AerieOS node: the Debian, RHEL, Arch and
# SUSE families, Alpine, Void and Gentoo; see "the machine's own tools" below.
#
# The sandbox exists so that a Claude session can build, run and destroy
# containers without any of that reaching the server's real ones. AerieOS
# itself stays the container it is (or a controller installed bare metal,
# nodes/install-controller.sh, which runs this script with --beside-controller
# to make its own machine a node); this box is only ever a Docker host, and
# keeping it only that is what makes it disposable.
#
# Run it inside the VM, once, as the Nodes page's Enroll node hands it: the
# one file that page gives carries this script whole, as the controller's
# own build ships it, with the controller's address, a token minted for
# this one enrollment, the pin of the controller's key and the release key
# the agent is held to, and runs it with them. Nothing is fetched from a
# branch: the script a node runs is the one its controller's release
# carries.
#
#   sudo bash THE-FILE-ENROLL-NODE-GAVE
#
# By hand, from a copy of this file out of a release, it sets a machine up
# as a Docker host alone (--key "ssh-ed25519 AAAA..."), and with
# --controller URL --token bbe_… (the Nodes tab mints the token) it also
# enrolls the machine as a node: the agent is fetched from the controller and
# left running under systemd, dialing out.
#
# It makes two accounts. `bb` (--user) runs Docker (the one jobs
# run as) with no sudo and no bb-sandbox, so the mounts this machine has
# stay a decision made by a person with root at a console. And `builder` is
# the one a Claude SESSION
# works as (roadmap #24): the agent's screen relay opens its terminals, and it is in no docker
# group, because docker is root on any machine with a daemon and the account
# a session edits files as is the one thing here to keep away from that.
#
# It is safe to run again: every step checks before it acts, and a mount whose
# source has CHANGED since last time is rewritten rather than left alone.
set -euo pipefail

# The product's words, as its table has them (scripts/lib/names). This script
# runs on a machine that holds none of the tree, so it carries them, once, and
# tools/names-carry.py writes them from it: today's word in a path or a unit
# and the ones before it, and the same for the prefix of a variable. A
# variable set under an earlier prefix is taken over under today's, which is
# what is read below.
# >>> the product's words, written from scripts/lib/names by tools/names-carry.py: edit the table, never this block
# shellcheck disable=SC2034  # the table's words, whole, whether this script reads each or not
{
PRODUCT_SLUG=aerieos
PRODUCT_ORIGIN=builderbot
PRODUCT_EARLIER_SLUGS="builderbot"
PRODUCT_PREFIX=AERIE
PRODUCT_EARLIER_PREFIXES="BUILDERBOT BB AERIEOS"
PRODUCT_RENAMED_VARIABLES="AERIEOS_SLOT=OS_SLOT AERIEOS_TAG=RELEASE_TAG AERIEOS_TREE=RELEASE_TREE BB_AERIEOS_SLOT=OS_SLOT_TOOL BUILDERBOT_NODE=NODE_ID BUILDERBOT_OS_RELEASE=ETC_OS_RELEASE BUILDERBOT_PROJECT=JOB_PROJECT BUILDERBOT_RUN_DIR=SDK_RUN_DIR BUILDERBOT_WORKSPACE=JOB_WORKSPACE"
PRODUCT_HANDED_VARIABLES="BUILDERBOT_ROLE BUILDERBOT_NODE BUILDERBOT_JOB BUILDERBOT_WORKSPACE BUILDERBOT_PROJECT BUILDERBOT_CACHE BB_TOKEN BB_PROJECT BB_CONTROLLER BB_CONTROLLER_PIN BB_NODE BB_ACCOUNT_UID BB_ACCOUNT_NAME BB_TREE BB_AGENT BB_SLOT BB_LIB BB_BUILD_REV BB_BUILD_AT BB_BUILD_VERSION BB_BUILD_TAG BB_DOCKER_GID BB_DEV_DATA BB_DEV_DATA_DIR"
}
# shellcheck disable=SC2329  # the readers, whole, whether this script calls each or not
{
# product_found DIR PATTERN: DIR/PATTERN with {slug} as the slug this machine
# has it under, today's where it has none. The answer is in REPLY.
product_found() {
    local s p first=""
    for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do
        p="$1/${2//\{slug\}/$s}"
        [ -n "$first" ] || first="$p"
        if [ -e "$p" ] || [ -L "$p" ]; then REPLY="$p"; return 0; fi
    done
    REPLY="$first"
}
# product_unit WORD: the name of the unit SLUG-WORD this machine has
# (systemd, OpenRC or runit), today's where it has none. In REPLY.
product_unit() {
    local s
    for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do
        if [ -e "/etc/systemd/system/$s-$1.service" ] || [ -e "/etc/init.d/$s-$1" ] \
           || [ -e "/etc/local.d/$s-$1.start" ] || [ -d "/etc/sv/$s-$1" ]; then REPLY="$s-$1"; return 0; fi
    done
    REPLY="$PRODUCT_SLUG-$1"
}
# nft_named FILE WORD: an nftables file written with NFT_TABLE and a line
# NFT_GONE in it, given its table's name (today's slug and WORD), with each
# name the table had before taken out first, so a machine set up before is
# left with one table and not two.
nft_named() {
    local tmp
    tmp="$(mktemp)"
    awk -v slug="$PRODUCT_SLUG" -v earlier="$PRODUCT_EARLIER_SLUGS" -v w="$2" '
        $0 == "NFT_GONE" { n = split(earlier, e, " "); for (i = 1; i <= n; i++) printf "table inet %s_%s\ndelete table inet %s_%s\n", e[i], w, e[i], w; next }
        { gsub(/NFT_TABLE/, slug "_" w); print }' "$1" > "$tmp" && cat "$tmp" > "$1"
    rm -f "$tmp"
}
}
# <<< the end of the product's words
for _p in $PRODUCT_EARLIER_PREFIXES; do
    eval 'for _v in "${!'"$_p"'_@}"; do
        _n="${_v#"$_p"_}"
        for _pair in $PRODUCT_RENAMED_VARIABLES; do [ "${_pair%%=*}" = "$_v" ] && _n="${_pair#*=}"; done
        _n="${PRODUCT_PREFIX}_$_n"
        [ -n "${!_n+x}" ] || export "$_n=${!_v}"
    done'
done
unset _p _v _n _pair

# Where a session's shell is given its environment on this machine, under
# the name it has it by (the agent finds it the same way).
product_found /etc/profile.d '{slug}-session.sh'; SESSION_PROFILE="$REPLY"

USER_NAME="bb"
# The session account (roadmap #24), with the uid:gid the CONTROLLER writes
# files as (Unraid's nobody:users, the container template's PUID:PGID
# defaults), so a file a session saves in its synced copy goes up to the
# controller owned exactly as one saved there is. A different uid here
# would leave the controller's tree with files the rest of the array does
# not expect, which is the one part of this that can spoil somebody's data. `none` makes no such account,
# and then this node runs no sessions.
SESSION_NAME="builder"
# Whether --session-user named it: the default gives way to a name that is
# free where somebody's own account has it, a name asked for never does.
SESSION_GIVEN=0
SESSION_UID=99
SESSION_GID=100
SSH_KEY=""
CONTROLLER=""
TOKEN=""
TOKEN_FILE=""
# AerieOS's release key, as the Enroll script carries it: pinned by the agent
# at enrollment, after which the node takes only agent updates signed by it.
RELEASE_KEY=""
# What the controller's https is held to, as the Enroll script carries it:
# the pin of the controller's own key (sha256// and base64, curl's
# --pinnedpubkey form), or `ca` for a hostname whose certificate the
# system's authorities vouch for. CTL_KEY is the first kind alone: every
# fetch from the controller below is made under it (-k leaves the
# authorities out, which a certificate the controller made itself would
# fail, and the pinned key is still held), and the agent pins the same.
CONTROLLER_PIN=""
CTL_KEY=""
# What the agent that arrives is held to before any of it runs, as the Enroll
# script carries them too: the digest of the agent the controller shipped
# when the script was made, and the release's signature over that digest
# where the controller's build has one (agent_proved, below).
AGENT_DIGEST=""; AGENT_SIG=""
# A release key, or the key and its spare after a comma: in a variable, since
# the bash a Mac ships reads a pattern with parentheses only from one.
RELEASE_KEYS_RE='^[0-9a-f]{64}(,[0-9a-f]{64})?$'
STORE_DATA=/var/lib/aerieos/data
STORE_TOOLCHAINS=/var/lib/aerieos/toolchains
STORE_CACHE=/var/lib/aerieos/cache
STORE_ARTIFACTS=/var/lib/aerieos/artifacts
# What a dev instance KEEPS on this node: its databases, its uploads, the
# caches its containers write. A store like the other four, so
# the node reports its headroom and the Storage section edits it here.
STORE_APPDATA=/var/lib/aerieos/appdata
# --remove and its --yes, off unless asked; read before the checks run.
REMOVE=0; YES=""
declare -a SHARES=() NFS=()
CHECK_ONLY=0
# --wg-conf FILE: the node reaches the controller through WireGuard,
# with the config the Nodes tab's enroll script carries.
WG_CONF=""
# --reach public: the controller is a hostname a tunnel from home publishes;
# the agent verifies it by the system's CAs.
REACH=""
# --door cloudflared|tailscale: a door in for SSH, switched on and
# off from the node's row: cloudflared publishing port 22 at --door-host
# with the tunnel token in --door-secret, or Tailscale joining a tailnet
# with the auth key in it and answering ssh there. --door-close22 drops
# public port 22 once the door is up.
DOOR=""; DOOR_HOST=""; DOOR_SECRET=""; DOOR_CLOSE22=0
# --firewall: a hosting-only box takes in 80 and 443 and nothing else,
# its containers' published ports included; port 22 as the door
# leaves it. --feature ID: one of bb-sandbox's features installed
# once the node is enrolled; --firewall is --feature firewall.
FIREWALL=0
declare -a FEATURES_WANT=()
# --machine HASH: the script was made for a node that enrolled from one
# machine, and runs on that one alone.
MACHINE=""
# --beside-controller: the controller is on this machine too.
BESIDE_CONTROLLER=0

usage() {
    cat <<'EOF'
usage: sudo bash provision-linux.sh [options]
       sudo bash provision-linux.sh --check

With no arguments this prints the help and changes nothing. With options it
provisions the machine (safe to run again: every step checks before it
acts); --check runs only the pre-flight.

The command to run is the one the dashboard's Nodes page gives you: Enroll
node mints a token and prints this line with the address and the token in
it, which is a paste rather than a questionnaire.

  --user NAME          the account jobs run as, in the docker group: bb by
                       default, made fresh: a name already taken on the machine
                       is refused, never taken over. Enroll node asks for it too, so the row says
                       the right one before this runs; the agent reports it
                       at enrollment either way. It gets NO sudo and cannot
                       run bb-sandbox: this is the account a session's JOBS
                       run as, and reconfiguring the machine's mounts is not
                       what it is for.
  --session-user NAME|none   the account a Claude SESSION works as on this
                       node (builder; a name already taken is refused), made with --session-uid/--session-gid
                       (99:100, the controller's PUID:PGID, so files it saves
                       are owned as the controller's are). In kvm for the emulator, in NO docker group. The
                       agent's screen relay opens its terminals, which the
                       dashboard's reach through the controller; Claude Code is installed into its home.
                       `none` makes no such account, and no sessions run here.
  --remove             take AerieOS off this machine: the agent, the
                       accounts, the mounts it used, its stores on this disk,
                       the firewall rule, bb-sandbox itself. Docker and the
                       packages stay, so does everything on the shares. It
                       says what will go and asks; --remove --yes does not.
  --guest              provision this machine as a GUEST node: somebody's own
                       machine rather than a sandbox built to be a node.
                       Everything AerieOS puts here is one directory in
                       your home and one systemd user unit, and the
                       controller changes nothing outside them: no accounts,
                       no docker, no fstab, no netplan, no firewall, and
                       Storage and Network are not offered for it. Run it as
                       yourself, with no sudo. --guest --remove takes exactly
                       that away and nothing else, because nothing else was
                       added.
  --check              only the pre-flight: say whether this machine is one
                       the script can provision (its family, its tools, its
                       init, a writable root) and change nothing. Exit 0 when
                       it is, 1 when it is not. The same checks run first on
                       every real run, before anything is installed.
  --dev                go ahead on a family this script has never been run
                       on for real (Arch, SUSE, Alpine, Void, Gentoo). Debian's
                       and RHEL's need no flag. Say how it went: a run that
                       works is what makes the next one need no flag.
  --key "ssh-ed25519 …"  a PUBLIC key, appended to this machine's
                       authorized_keys, for reaching it over ssh yourself.
                       Nothing here needs one: an enrolled node dials OUT and
                       every job arrives down that connection, so the
                       controller holds no key that logs in anywhere, and
                       nothing opens a Docker port.
  --share TAG:PATH[:ro]  a virtiofs/9p share the HYPERVISOR passes in, mounted
                       at PATH. Requires one: on bare metal there is nothing
                       to pass a share in, so use --nfs instead. Repeatable.
                       PATH MUST match the path AerieOS uses. `:ro` mounts
                       it read-only. Never /workspace: a node's spaces are
                       a synced copy there, not a share. Leave it off a share containers keep their
                       data on.
  --nfs HOST:EXPORT:PATH[:ro]   the same thing over NFS, when a share
                       cannot be passed directly. Repeatable, same `:ro`. EXPORT is the exported
                       share path (on a NAS host /mnt/user/<share>/...) and not
                       a pool path like /mnt/cache/...: that spelling is for
                       bind mounts and is not what the server offers, so the
                       mount fails, quietly, because of nofail.
  --token-file PATH    the token in a file only root reads, in place of
                       --token: a command line is there for every account
                       of the machine to read for as long as this runs. The
                       script Enroll node makes hands it over this way.
  --controller URL     AerieOS's dashboard, and --token the one-time
  --token bbe_…        enrollment token its Nodes page minted. Given together,
                       this machine also becomes a NODE: the agent is
                       downloaded from the controller, enrolled, and left
                       running under systemd, dialing out; nothing here is
                       opened for it. It runs jobs as the docker account
                       (--user, bb), never as root. Re-run with a fresh token to enroll again; a
                       re-run without either leaves the enrollment alone.
  --release-key KEY[,SPARE]   AerieOS's release key, and its spare after a
                       comma, 64 hex characters each: the node pins them as it
                       enrolls, and from then on takes only an agent update a
                       release signed, or as its own console allows.
  --agent-digest sha256:…   what the agent that arrives is held to before any
  --agent-sig HEX      of it runs: the digest of the agent the controller
                       shipped when the script or the command was made, and
                       the release's signature over it, checked under
                       --release-key. Enroll node puts all three in; without
                       them the agent is held to the digest the controller
                       sends with it, and this says what was not checked.
  --controller-pin PIN   what an https controller is held to: the pin of its
                       own key (sha256// and base64, as Enroll node gives
                       it), under which everything here is fetched from it
                       and which the node pins as it enrolls; or `ca`, for a
                       hostname whose certificate the system's authorities
                       vouch for.
  --wg-conf FILE       reach the controller through WireGuard: the config
                       (from the Nodes page's enroll script, which carries
                       it) goes in as wg-quick@bb before anything else, the
                       controller is checked through it, and the session
                       ports listen on the tunnel's address alone.
  --reach public       the controller is a hostname a tunnel publishes from
                       home (https://bb.example.com; Cloudflare Tunnel,
                       Tailscale Funnel or another): checked before
                       enrolling, and verified by the system's CAs on every
                       call rather than pinned. Such a node is hosting only,
                       with no sessions.
  --machine HASH       made for one machine (the Nodes page's Enroll script
                       on a node's row): runs there and nowhere else.
  --beside-controller  this machine is also the controller, installed bare
                       metal (install-controller.sh passes it, R90): the
                       docker account is kept OUT of the docker group and the
                       daemon is not stamped a sandbox, since docker is root
                       here and the controller's state is on this disk. The
                       node runs builds and sessions, not containers.
  --door cloudflared   a door in for SSH, switched on and off from the
  --door tailscale     node's row on the Nodes page. cloudflared publishes
                       this machine's port 22 at --door-host HOST (a
                       public hostname set on the tunnel in Zero Trust,
                       with the tunnel's token in --door-secret FILE);
                       Tailscale joins the tailnet with the auth key in
                       --door-secret FILE and answers ssh there (tailscale
                       ssh), with no public name. --door-close22 drops
                       port 22 from anywhere but the loopback afterwards:
                       off unless asked, since the person running this is
                       usually on that port. Either program is installed by
                       this machine's package manager from a source it
                       verifies (the vendor's signed repository, or the
                       distribution's own package), one already installed
                       is left as it is, and a system with no such source
                       is told so.
  --firewall           for a hosting-only node (--session-user none): drop
                       everything coming in but 80 and 443, a container's
                       published port included (Docker's ports pass the
                       host's input rules, so its forward path is held
                       too), and port 22 unless a door closed it. Going
                       out is left alone: the box pulls images, renews
                       certificates and dials the controller.
  --feature iommu      the IOMMU on the kernel's command line (intel_iommu=on
                       or amd_iommu=on with iommu=pt), for a PCI device or
                       a whole USB controller given to a VM; the machine
                       restarts for it, which is yours to do
  --feature vmhost     a VM host: KVM through libvirt, for the VMs page
  --feature storage    ZFS, mergerfs, SnapRAID and SMART, for the Storage page's pools and array (the controller's own machine)
  --feature shares     Samba and NFS, for the shares the Storage page makes (the controller's own machine)
  --feature ups        a UPS through NUT on USB, read on This machine and the bell, the machine shut down cleanly on a low battery (the controller's own machine)
                       (needs /dev/kvm; on a VM, its host passes
                       virtualization through). Each feature is bb-sandbox
                       feature install ID, run once the node has enrolled,
                       and its Features section on the Nodes page installs
                       and removes it later.
  --data PATH          the five stores, all defaulting under
  --toolchains PATH      /var/lib/aerieos/: a job's working tree and AVDs,
  --cache PATH         the toolchains installed on this node, the build
  --artifacts PATH     caches, this node's copy of what spaces built, and
  --appdata PATH       the data its containers keep (each per space
                       underneath, so one VM can be several spaces'
                       node). A store may be a mount (point it at
                       one of the --share paths), and its free space is what
                       the Nodes page reports for it. A system path is refused:
                       a store is a directory of its own, since the agent
                       creates, fills and (for the cache) empties it.

Path parity is not a style preference. A compose file's bind mounts are
resolved by whatever runs the container, so a share this VM mounts at the
path AerieOS uses means the same directory on both sides and nothing has
to translate between them. Mount it anywhere else and every compose file
naming it becomes wrong in a way that fails silently: docker creates the
missing directory and mounts it empty. The spaces themselves are not a
share: each node holds a synced copy at /workspace, as AerieOS does.
EOF
}

# --remove: the machine's own copy of bb-sandbox does the work, since it
# holds what was put here; a machine that never had one has nothing to take.
remove_if_asked() {
    [ "$REMOVE" = 1 ] || return 0
    [ "$(id -u)" -eq 0 ] || { echo "run this as root: sudo bash $0 --remove" >&2; exit 1; }
    if [ -x /usr/local/sbin/bb-sandbox ]; then
        # The copy this script carries goes in first: the machine's may
        # predate the uninstall verb (it did on the first node this was
        # tried on), and this script is the newer of the two by definition.
        tmp="$(mktemp)"
        sed -n "/^cat > \"\$BBSANDBOX_TMP\" <<'BBSANDBOX'\$/,/^BBSANDBOX\$/p" "$0" | sed '1d;$d' > "$tmp"
        if [ -s "$tmp" ] && head -1 "$tmp" | grep -q '^#!'; then
            install -m 0750 -o root -g root "$tmp" /usr/local/sbin/bb-sandbox
        fi
        rm -f "$tmp"
        exec /usr/local/sbin/bb-sandbox uninstall "$@"
    fi
    echo "nothing of AerieOS's is installed here (no /usr/local/sbin/bb-sandbox)"
    exit 0
}

# Sourced for its core (AERIE_PROVISION_LIB=1) by nodes/install-controller.sh:
# the family, the init, the services, the pre-flight and the package
# helpers are defined and the machine is read, and nothing is asked of the
# options, nothing is checked against root and nothing is installed; the
# installer does those itself. Run, it is the whole provisioner, as always.
if [ "${AERIE_PROVISION_LIB:-0}" != 1 ]; then
# No arguments: the help, and nothing changed. Provisioning a machine is
# what the options ask for, not what a bare invocation should do.
if [ $# -eq 0 ]; then
    usage
    exit 0
fi
while [ $# -gt 0 ]; do
    case "$1" in
        --user)  USER_NAME="$2"; shift 2 ;;
        --session-user) SESSION_NAME="$2"; SESSION_GIVEN=1; shift 2 ;;
        --session-uid) SESSION_UID="$2"; shift 2 ;;
        --session-gid) SESSION_GID="$2"; shift 2 ;;
        --key)   SSH_KEY="$2"; shift 2 ;;
        --share) SHARES+=("$2"); shift 2 ;;
        --nfs)   NFS+=("$2"); shift 2 ;;
        --controller) CONTROLLER="$2"; shift 2 ;;
        --token) TOKEN="$2"; shift 2 ;;
        --token-file) TOKEN_FILE="$2"; shift 2 ;;
        --release-key) RELEASE_KEY="$2"; shift 2 ;;
        --agent-digest) AGENT_DIGEST="$2"; shift 2 ;;
        --agent-sig) AGENT_SIG="$2"; shift 2 ;;
        --controller-pin) CONTROLLER_PIN="$2"; shift 2 ;;
        --wg-conf) WG_CONF="$2"; shift 2 ;;
        --reach) REACH="$2"; shift 2 ;;
        --door) DOOR="$2"; shift 2 ;;
        --door-host) DOOR_HOST="$2"; shift 2 ;;
        --door-secret) DOOR_SECRET="$2"; shift 2 ;;
        --door-close22) DOOR_CLOSE22=1; shift ;;
        --firewall) FIREWALL=1; FEATURES_WANT+=(firewall); shift ;;
        --feature) FEATURES_WANT+=("$2"); shift 2 ;;
        --machine) MACHINE="$2"; shift 2 ;;
        --beside-controller) BESIDE_CONTROLLER=1; shift ;;
        --data)  STORE_DATA="$2"; STORE_DATA_SET=1; shift 2 ;;
        --toolchains) STORE_TOOLCHAINS="$2"; STORE_TOOLCHAINS_SET=1; shift 2 ;;
        --cache) STORE_CACHE="$2"; STORE_CACHE_SET=1; shift 2 ;;
        --artifacts) STORE_ARTIFACTS="$2"; STORE_ARTIFACTS_SET=1; shift 2 ;;
        --appdata) STORE_APPDATA="$2"; STORE_APPDATA_SET=1; shift 2 ;;
        --guest) GUEST=1; shift ;;
        --check) CHECK_ONLY=1; shift ;;
        --remove) REMOVE=1; shift ;;
        --yes)   YES=1; shift ;;
        --dev)   DEV=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "unknown option: $1" >&2; usage >&2; exit 1 ;;
    esac
done
# ...but not a GUEST's: that footprint is one directory and one user unit in
# somebody's own home, taken away by guest_run below without root. The managed
# remove asks for root and would refuse here, which is what it did when this
# was walked.
[ "${GUEST:-0}" = 1 ] || remove_if_asked ${YES:+--yes}
# The token from its file: never a word of this script's command line, which
# every account on the machine can read for the whole of the run.
if [ -n "$TOKEN_FILE" ]; then
    [ -z "$TOKEN" ] || { echo "--token and --token-file hand over the same token: one or the other" >&2; exit 1; }
    [ -r "$TOKEN_FILE" ] || { echo "cannot read the token file ${TOKEN_FILE}" >&2; exit 1; }
    TOKEN="$(tr -d '\r\n' < "$TOKEN_FILE")"
    [ -n "$TOKEN" ] || { echo "the token file ${TOKEN_FILE} is empty" >&2; exit 1; }
fi
# One without the other is a typo, and the enrollment would fail an hour of
# apt later. Said now.
if { [ -n "$CONTROLLER" ] && [ -z "$TOKEN" ]; } || { [ -z "$CONTROLLER" ] && [ -n "$TOKEN" ]; }; then
    echo "--controller and --token go together" >&2; exit 1
fi
if [ -n "$WG_CONF" ]; then
    [ -n "$CONTROLLER" ] || { echo "--wg-conf is the tunnel an enrollment dials through: it goes with --controller and --token" >&2; exit 1; }
    [ "${GUEST:-0}" != 1 ] || { echo "--wg-conf needs root to bring a tunnel up, and a guest node runs without it" >&2; exit 1; }
    [ -r "$WG_CONF" ] || { echo "cannot read the WireGuard config ${WG_CONF}" >&2; exit 1; }
fi
if [ -n "$REACH" ]; then
    [ "$REACH" = public ] || { echo "--reach takes public" >&2; exit 1; }
    [ -z "$WG_CONF" ] || { echo "--reach public and --wg-conf are two ways to the controller: one or the other" >&2; exit 1; }
    [ -n "$CONTROLLER" ] || { echo "--reach goes with --controller and --token" >&2; exit 1; }
    case "$CONTROLLER" in https://*) ;; *) echo "through a public hostname the controller is an https hostname, not ${CONTROLLER}" >&2; exit 1 ;; esac
fi
for f in "${FEATURES_WANT[@]}"; do
    case "$f" in vmhost|firewall|iommu) ;; *) echo "--feature takes vmhost, firewall or iommu, not ${f}" >&2; exit 1 ;; esac
    [ "${GUEST:-0}" != 1 ] || { echo "--feature ${f} needs root, and a guest node runs without it" >&2; exit 1; }
done
if [ "$FIREWALL" = 1 ]; then
    [ "${GUEST:-0}" != 1 ] || { echo "--firewall needs root, and a guest node runs without it" >&2; exit 1; }
    [ "$SESSION_NAME" = none ] || { echo "--firewall is for a hosting-only node (--session-user none): it would shut the session port the controller reaches" >&2; exit 1; }
fi
if [ -n "$DOOR" ]; then
    case "$DOOR" in cloudflared|tailscale) ;; *) echo "--door takes cloudflared or tailscale" >&2; exit 1 ;; esac
    [ "${GUEST:-0}" != 1 ] || { echo "--door installs a service, which needs root, and a guest node runs without it" >&2; exit 1; }
    [ "$DOOR" != cloudflared ] || [ -n "$DOOR_HOST" ] || { echo "--door cloudflared needs --door-host HOST, the public hostname set on the tunnel" >&2; exit 1; }
fi
# The machine this script was made for: the same fingerprint the
# agent reports, so a script copied to another box stops here, before it
# changes anything there.
machine_id() {
    local v=""
    for f in /etc/machine-id /sys/class/dmi/id/product_uuid; do
        [ -r "$f" ] || continue
        v="$(tr -d ' \n\r\t' < "$f" 2>/dev/null || true)"
        [ -n "$v" ] && { printf '%s' "$v" | sha256sum | cut -c1-32; return 0; }
    done
    return 1
}
if [ -n "$MACHINE" ]; then
    here="$(machine_id || true)"
    if [ -z "$here" ]; then
        echo "this script was made for one machine and this one has no machine id to compare: make a new script on the Nodes page (Enroll node)" >&2; exit 1
    elif [ "$here" != "$MACHINE" ]; then
        echo "this script was made for another machine (the node that enrolled with it): it does nothing here. Enroll this machine with a script of its own from the Nodes page" >&2; exit 1
    fi
fi
case "$TOKEN" in
    ""|bbe_*) ;;
    *) echo "that is not an enrollment token (they start bbe_); mint one on the Nodes tab" >&2; exit 1 ;;
esac
# What the agent is held to, when given at all: a digest or a signature cut
# short by a paste is said now, not after an hour of packages.
if [ -n "$AGENT_DIGEST" ] && ! [[ "$AGENT_DIGEST" =~ ^sha256:[0-9a-f]{64}$ ]]; then
    echo "--agent-digest takes sha256: and 64 hex characters, as the Nodes page's Enroll node gives it" >&2; exit 1
fi
if [ -n "$AGENT_SIG" ] && ! [[ "$AGENT_SIG" =~ ^[0-9a-f]{128}$ ]]; then
    echo "--agent-sig takes 128 hex characters, as the Nodes page's Enroll node gives it" >&2; exit 1
fi
if [ -n "$RELEASE_KEY" ] && ! [[ "$RELEASE_KEY" =~ $RELEASE_KEYS_RE ]]; then
    echo "--release-key takes the release key as 64 hex characters, and its spare after a comma" >&2; exit 1
fi
# The controller's pin: a key's, or the word for the system's authorities;
# either way of an https controller, since plain http has nothing to hold.
if [ -n "$CONTROLLER_PIN" ]; then
    case "$CONTROLLER" in https://*) ;; *) echo "--controller-pin is what an https controller is held to, and --controller is ${CONTROLLER:-not given}" >&2; exit 1 ;; esac
    if [[ "$CONTROLLER_PIN" =~ ^sha256//[A-Za-z0-9+/]{43}=$ ]]; then CTL_KEY="$CONTROLLER_PIN"
    elif [ "$CONTROLLER_PIN" != ca ]; then
        echo "--controller-pin takes the controller's key as sha256// and 44 base64 characters, as the Nodes page's Enroll node gives it, or ca" >&2; exit 1
    fi
fi
fi   # the options, when run rather than sourced

say() { printf '\n== %s\n' "$*"; }
warn() { printf '\n!! %s\n' "$*" >&2; }

# token_handed: the enrollment token in a new file only this account reads,
# its path printed, for the agent's `enroll --token-file`: the agent's
# command line is as readable as this script's. The caller removes it.
token_handed() {
    local f
    f="$(umask 077; mktemp)"
    printf '%s\n' "$TOKEN" > "$f"
    printf '%s' "$f"
}

# ---- the agent, checked before it runs --------------------------------------
#
# The agent is fetched from the controller and, on a managed node, run as
# root. What it is held to comes with the Enroll script, which a person
# signed in to the dashboard made, and never from the answer that carries
# the agent: --agent-digest is the agent the controller shipped when the
# script was made, --agent-sig the release's signature over that digest, and
# --release-key the key the signature is checked under, which the node then
# pins. A digest read from the same answer as the file says only that the
# file arrived whole.
#
# The signature is Ed25519 over the line "aerieos agent v1" and the digest
# as sha256: and 64 hex characters (the agent's release.py, tools/
# sign-agent.py). It is checked with Python's cryptography library, which
# the agent's own check of its updates uses and a managed node has by the
# time the agent is fetched (pkg_names pycrypto, installed just before);
# else with OpenSSL 3's pkeyutl, for a guest whose Python lacks the
# library. A signature nothing here can check is a refusal, never a pass.
#
# All of it is in this file: the Enroll script carries this script alone.

# hex_bytes HEX: those bytes, on stdout. printf's own \xHH, since xxd is
# vim's and a fresh machine may not have it.
hex_bytes() {
    # shellcheck disable=SC2059
    printf "$(printf '%s' "$1" | sed 's/../\\x&/g')"
}

# The check with Python's library, as release.verify makes it: KEYS (one, or
# two after a comma), SIG and DIGEST are its arguments, and it prints ok and
# the key that signed, bad, or nolib where the library is not there.
RELEASE_VERIFY_PY='import sys
try:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
except ImportError:
    print("nolib")
    sys.exit(0)
keys, sig, digest = sys.argv[1:4]
for key in keys.split(","):
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(bytes.fromhex(sig), b"aerieos agent v1\n" + digest.encode())
    except (InvalidSignature, ValueError):
        continue
    print("ok " + key)
    break
else:
    print("bad")
'

# release_sig_ok KEYS SIG DIGEST: 0 when SIG is the signature of one of KEYS
# (the release key, its spare after a comma) over the agent whose digest is
# DIGEST, and SIG_SAID is the key that signed; 1 when it is not; 2 when
# nothing on this machine can check one, and SIG_SAID is why.
SIG_SAID=""
release_sig_ok() {
    local keys="$1" sig="$2" digest="$3" out="" key said d
    SIG_SAID=""
    [[ "$keys" =~ $RELEASE_KEYS_RE ]] \
        || { SIG_SAID="the release key is not 64 hex characters, with its spare after a comma"; return 2; }
    [[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]] || { SIG_SAID="there is no digest to check it over"; return 2; }
    [[ "$sig" =~ ^[0-9a-f]{128}$ ]] || return 1
    if command -v python3 >/dev/null 2>&1; then
        # From /, so that nothing in the folder this was run from is imported
        # in the library's place.
        out="$(cd / && python3 -c "$RELEASE_VERIFY_PY" "$keys" "$sig" "$digest" 2>/dev/null || true)"
        case "$out" in
            "ok "*) SIG_SAID="${out#ok }"; return 0 ;;
            bad) return 1 ;;
        esac
    fi
    if command -v openssl >/dev/null 2>&1 && command -v base64 >/dev/null 2>&1; then
        d="$(mktemp -d)"
        printf 'aerieos agent v1\n%s' "$digest" > "$d/msg"
        hex_bytes "$sig" > "$d/sig"
        out=""
        for key in ${keys//,/ }; do
            # The key as OpenSSL reads one: Ed25519's fixed twelve bytes of
            # SubjectPublicKeyInfo, then the key's own thirty-two.
            { printf -- '-----BEGIN PUBLIC KEY-----\n'
              hex_bytes "302a300506032b6570032100${key}" | base64
              printf -- '-----END PUBLIC KEY-----\n'; } > "$d/pub"
            said="$(openssl pkeyutl -verify -pubin -inkey "$d/pub" -rawin -in "$d/msg" -sigfile "$d/sig" 2>&1 || true)"
            case "$said" in
                *"Signature Verified Successfully"*) out="ok $key"; break ;;
                *"Signature Verification Failure"*) out=bad ;;
            esac
        done
        rm -rf "$d"
        case "$out" in
            "ok "*) SIG_SAID="${out#ok }"; return 0 ;;
            bad) return 1 ;;
        esac
    fi
    SIG_SAID="its python3 has no cryptography library, and it has no OpenSSL 3 to check one with either"
    return 2
}

# pinned_at URL PIN: where a fetch from the controller dials. Held to its
# key (PIN), it sends no server name, as the node's agent does: a name the
# controller holds a public certificate for (Let's Encrypt) is answered with
# that certificate, whose key is not the one pinned. So the URL's host name
# is replaced by its address (PIN_URL) and said as the Host header instead
# (PIN_HOST, curl's words for it); with no pin, or a URL that names an
# address already, PIN_URL is URL and PIN_HOST is empty.
pinned_at() {
    local url="$1" pin="$2" scheme rest hostport host port path addr
    PIN_URL="$url"; PIN_HOST=()
    [ -n "$pin" ] || return 0
    scheme="${url%%://*}"; rest="${url#*://}"
    hostport="${rest%%/*}"; path="${rest#"$hostport"}"
    host="${hostport%:*}"; port="${hostport#"$host"}"
    [ "$host" != "$hostport" ] || port=""
    case "$host" in ""|\[*|*[!A-Za-z0-9.-]*) return 0 ;; esac
    [[ "$host" =~ ^[0-9.]+$ ]] && return 0
    addr="$(getent ahosts "$host" 2>/dev/null | awk 'NR == 1 { print $1 }')" || addr=""
    [ -n "$addr" ] || return 0
    case "$addr" in *:*) addr="[$addr]" ;; esac
    PIN_URL="${scheme}://${addr}${port}${path}"
    PIN_HOST=(-H "Host: ${hostport}")
}

# agent_sent HEADERS NAME: what the controller's answer says under NAME
# (x-agent-digest, x-agent-sig), from the headers curl kept; nothing for none.
agent_sent() {
    tr -d '\r' < "$1" | awk -v n="$2:" 'tolower($1) == n { v = $2 } END { print v }'
}

# agent_proved FILE SENT: whether the agent that arrived in FILE is the one
# to run, said either way. SENT is the digest the controller's answer names.
# Held to the digest the script carries where it carries one, and to SENT
# otherwise, with that said: an Enroll script from an older controller, and
# a command somebody saved, carry none. No digest at all, and nothing
# arriving, is a refusal: an empty file ran as an empty script, said
# nothing, exited 0, and the node never enrolled (11 Oct). Then the
# signature, where one came: under the release key, before any of the agent
# runs, and refused when it is not that key's or cannot be checked here.
agent_proved() {
    local file="$1" sent="$2" got want rc=0
    got="sha256:$(sha256sum "$file" | cut -d' ' -f1)"
    want="${AGENT_DIGEST:-$sent}"
    if [ -z "$want" ] || [ ! -s "$file" ]; then
        warn "what ${CONTROLLER} sent for the agent is not AerieOS's ($(stat -c %s "$file" 2>/dev/null || echo 0) bytes, ${want:-no digest}): the address does not reach the controller's agent API"
        return 1
    fi
    if [ "$got" != "$want" ] && [ -n "$AGENT_DIGEST" ]; then
        warn "the agent that arrived (${got}) is not the one this enrollment was made for (${AGENT_DIGEST}), so none of it was run. Either the controller was updated after the script or the command was made, or something other than the controller answered: make a new one on the Nodes page (Enroll node)"
        return 1
    elif [ "$got" != "$want" ]; then
        warn "the agent that arrived does not match the digest the controller sent (${got} vs ${want})"
        return 1
    fi
    if [ -n "$AGENT_SIG" ]; then
        if [ -z "$RELEASE_KEY" ]; then
            warn "a signature for the agent came (--agent-sig) with no release key to check it under (--release-key), so none of the agent was run: use the script or the command as the Nodes page gave it"
            return 1
        fi
        release_sig_ok "$RELEASE_KEY" "$AGENT_SIG" "$got" || rc=$?
        case "$rc" in
            0) printf '   the agent is %s, the one this enrollment was made for, signed by %s (%s…)\n' "${got:7:12}" \
                   "$([ "$SIG_SAID" = "${RELEASE_KEY%%,*}" ] && echo "AerieOS's release key" || echo "the spare of AerieOS's release key")" "${SIG_SAID:0:16}" ;;
            1) warn "the signature that came for the agent is not the release key's (${RELEASE_KEY:0:16}…), so none of the agent was run: nothing says an AerieOS release built it. Make a new script on the Nodes page (Enroll node)"
               return 1 ;;
            *) warn "a release signature came for the agent and this machine cannot check one (${SIG_SAID}), so none of the agent was run"
               return 1 ;;
        esac
    elif [ -n "$AGENT_DIGEST" ]; then
        printf '   the agent is %s, the one this enrollment was made for. No release signature came with it: the build this controller runs carries none (one made outside the release build, from a branch), so nothing says an AerieOS release built this agent.\n' "${got:7:12}"
        [ -z "$RELEASE_KEY" ] || printf '   The node pins the release key all the same: it takes a later agent update only when a release signed it, or when its own console allows unsigned ones (the agent, with: unsigned on).\n'
    else
        printf '   the agent is %s, by the digest the controller sent with it and nothing else: this script or command carries no digest and no signature for it (an older controller made it, or it was saved from one). A new one from the Nodes page carries both.\n' "${got:7:12}"
    fi
    [ -n "$RELEASE_KEY" ] || printf '   No release key came with this enrollment, so the node pins none it did not hold already, and takes agent updates on the word of its controller.\n'
    return 0
}

# The node's own record, which its agent keeps: what it enrolled as, and what
# it pinned at its console.
NODE_RECORD=/etc/aerieos/node.json

# agent_pinned: every key this node trusts, commas between: the release key
# it pinned, its spare, and the keys added at its console (the agent's
# release.trusted); "none" for a node that trusts none, and nothing at all
# where that cannot be read, which is not the same thing and is not taken
# for it. Asked of the installed agent, with the verb its console shows
# them by (release-key), and read from the record it keeps where no agent
# is left to ask: a node that trusts only a key added at its console is a
# node that pinned one.
agent_pinned() {
    local said keys
    if [ -x "$AGENT" ] && said="$("$AGENT" release-key 2>/dev/null)"; then
        keys="$(printf '%s\n' "$said" | sed -n -E 's/^(release key|spare key|added here):[[:space:]]+([0-9a-f]{64})$/\2/p' | paste -sd, -)"
        if [ -n "$keys" ]; then printf '%s\n' "$keys"; return 0; fi
        case "$said" in "release key: none pinned"*) printf 'none\n'; return 0 ;; esac
    fi
    python3 -c 'import json, re, sys
d = json.load(open(sys.argv[1]))
also = d.get("release_also") if isinstance(d.get("release_also"), list) else []
keys = [str(k or "").strip().lower() for k in [d.get("release_key"), d.get("release_spare"), *also]]
keys = list(dict.fromkeys(k for k in keys if re.fullmatch("[0-9a-f]{64}", k)))
print(",".join(keys) or "none")' "$NODE_RECORD" 2>/dev/null || true
}

# enrolled_with URL: this machine is a node of the controller at URL
# already, as its record names that address.
enrolled_with() {
    local have
    have="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1])).get("controller", ""))' "$NODE_RECORD" 2>/dev/null || true)"
    [ -n "$have" ] && [ "${have%/}" = "${1%/}" ]
}
# token_refused: the controller answers this run's enrollment token as one it
# does not take (used already, or run out), asked the way the agent's
# download asks.
token_refused() {
    local code
    pinned_at "$CONTROLLER" "${CTL_KEY:-}"
    code="$(curl -s -o /dev/null -m 15 ${CTL_KEY:+-k --pinnedpubkey "$CTL_KEY"} ${PIN_HOST[@]+"${PIN_HOST[@]}"} -H @<(printf 'Authorization: Bearer %s\n' "${TOKEN}") -w '%{http_code}' "${PIN_URL%/}/api/v1/agent/download" || true)"
    [ "$code" = 401 ] || [ "$code" = 403 ]
}
# The agents an enrollment stops, under today's name and each before it
# (never two agents on one node.json, each handing the controller the
# other's replaced token), and the ones that were running started again:
# what an enrollment that does not go through ends with, so a working node
# asked to enroll again is not left stopped.
AGENTS_STOPPED=()
agents_stop() {
    local s
    for s in "$PRODUCT_SLUG" $PRODUCT_EARLIER_SLUGS; do
        if svc_active "$s-agent" 2>/dev/null; then AGENTS_STOPPED+=("$s-agent"); fi
        svc_stop "$s-agent"
    done
}
agents_back() {
    local s
    for s in ${AGENTS_STOPPED[@]+"${AGENTS_STOPPED[@]}"}; do
        svc_restart "$s" >/dev/null 2>&1 || true
    done
}

# node_record_set KEY VALUE: one thing this script writes into an enrolled
# node's record on a later run, session-user NAME or tunnel ADDR, written
# the way the agent saves the record: by the agent's own verb (record),
# under its lock and in one step, and kept by a running agent's next save.
# A machine that kept its record and lost its agent has none to ask: the
# record is then written here under the same lock, beside itself and
# renamed. It prints "changed" when the record moved.
node_record_set() {
    if [ -x "$AGENT" ] && "$AGENT" record "$1" "$2" 2>/dev/null; then return 0; fi
    python3 - "$NODE_RECORD" "$1" "$2" <<'PY'
import fcntl, json, os, sys, tempfile
path, what, value = sys.argv[1:4]
key = {"session-user": "session_user", "tunnel": "tunnel"}[what]
want = ({"kind": "wireguard", "iface": "bb", "addr": value} if what == "tunnel" else value) or None
d = os.path.dirname(path)
with open(os.path.join(d, ".node.json.lock"), "a") as held:
    fcntl.flock(held.fileno(), fcntl.LOCK_EX)
    with open(path) as f:
        cur = json.load(f)
    if (cur.get(key) or None) != want:
        if want:
            cur[key] = want
        else:
            cur.pop(key, None)
        fd, tmp = tempfile.mkstemp(prefix=".node.json.", dir=d)
        with os.fdopen(fd, "w") as f:
            os.fchmod(f.fileno(), 0o600)
            json.dump(cur, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        print("changed")
PY
}

# agent_swap NEW SENT SIG: a newer agent, fetched on a run after the
# enrollment, put in the installed one's place or left out of it, and said
# either way. NEW is the file, SENT the digest and SIG the release's
# signature as the controller's answer named them.
#
# The node pinned its release key so that an update is not the controller's
# word, and this is an update: the installed agent is asked, with the verb
# it answers at the console (check-update FILE [SIG]: why, and 0 when this
# node may install it, 77 when it refuses, nothing changed either way), and
# on 77 the installed agent stays, with its words. Swapping the file in on
# the digest alone was a way around the pin for anyone the controller's
# answer could be made by.
#
# Any other answer is no answer: an agent that could not run says nothing
# of the kind, and a machine that lost its agent and kept its record has
# none to ask. Then the node's record says what it pinned. With no key pinned the agent goes in on the digest, as it always
# did. With one pinned, this script makes the check itself, the signature
# under the pinned key (release_sig_ok), and the agent goes in only when
# that passes: a node that pinned a key is never handed an agent nothing
# checked. What its console allows of unsigned builds is the agent's own to
# weigh, so here such a node keeps the agent it has and is told the two
# ways on: Update agent on its row, which the running agent decides, and
# Enroll script on its row where no agent is left.
agent_swap() {
    local new="$1" sent="$2" sig="$3" got have said="" rc=0 pinned="" why=""
    got="sha256:$(sha256sum "$new" | cut -d' ' -f1)"
    have="sha256:$( { sha256sum "$AGENT" 2>/dev/null || echo none; } | cut -d' ' -f1)"
    if [ -z "$sent" ] || [ ! -s "$new" ]; then
        warn "what the controller sent for the agent is not AerieOS's ($(stat -c %s "$new" 2>/dev/null || echo 0) bytes, no digest); leaving the installed one"
        rm -f "$new"; return 0
    elif [ "$sent" != "$got" ]; then
        warn "the agent that arrived does not match the digest the controller sent (${got} vs ${sent}); leaving the installed one"
        rm -f "$new"; return 0
    elif [ "$got" = "$have" ]; then
        say "agent: already current (${got:7:12})"
        rm -f "$new"; return 0
    fi
    [[ "$sig" =~ ^[0-9a-f]{128}$ ]] || sig=""
    if [ -x "$AGENT" ]; then
        said="$("$AGENT" check-update "$new" ${sig:+"$sig"} 2>&1)" || rc=$?
    else
        rc=127
    fi
    case "$rc" in
        0) ;;
        77) warn "agent: this node refuses the newer agent (${got:7:12}) and keeps the one it has (${have:7:12}). ${said}"
            rm -f "$new"; return 0 ;;
        *)  pinned="$(agent_pinned)"
            if [ "$pinned" = none ]; then
                said="no release key is pinned on this node, so it was taken on the digest the controller sent"
            else
                rc=0
                if [ -z "$pinned" ]; then
                    rc=2; SIG_SAID="${NODE_RECORD} could not be read for what this node pinned"
                else
                    release_sig_ok "$pinned" "$sig" "$got" || rc=$?
                fi
                case "$rc" in
                    0) said="signed by the release key this node pinned (${SIG_SAID:0:16}…); checked by this script, since the installed agent could not be asked" ;;
                    1) [ -n "$sig" ] && why="the signature the controller sent with it is not the pinned key's (${pinned:0:16}…)" \
                           || why="the controller sent no release signature with it (its build carries none)" ;;
                    *) why="this machine cannot check a signature: ${SIG_SAID}" ;;
                esac
                if [ -n "$why" ]; then
                    warn "agent: the newer agent (${got:7:12}) is left out, and the one installed (${have:7:12}) stays. The installed agent could not be asked whether this node takes it (it did not answer, or it is not there), and this node pinned a release key, so this script checked instead: ${why}. Update agent on the node's row asks the running agent, which decides as this machine's console allows; where no agent is left here, Enroll script on its row enrolls the machine again"
                    rm -f "$new"; return 0
                fi
            fi ;;
    esac
    chmod 755 "$new"; mv -f "$new" "$AGENT"
    svc_restart aerieos-agent 2>/dev/null || true
    say "agent: updated ${have:7:12} -> ${got:7:12} and restarted"
    [ -z "$said" ] || printf '   %s\n' "$said"
    return 0
}

# ---- a GUEST node: somebody's own machine ---------------------
#
# The managed shape below owns the box: it makes accounts, installs docker,
# writes fstab and netplan and a firewall rule, and the controller edits all
# of them afterwards through the config plane. That is right for a sandbox VM
# built to be one and wrong for a laptop somebody also works on.
#
# A guest is the other class. Everything AerieOS puts here lives in ONE
# directory and ONE service unit, both removable in a line, and the controller
# changes nothing outside them: Storage and Network refuse on a guest node and
# say why (the per-verb gate). No root is used or asked for, which is
# also what stops this reaching anything it should not.
#
# Deliberately the same footprint provision-macos.sh lays down, in systemd's
# words rather than launchd's, so "what is on my machine" has one answer
# whichever kind of machine it is.
# Under the names this home has them by, today's on a home that has none.
guest_foot() {
    if [ -n "${AERIE_HOME:-}" ]; then printf '%s' "$AERIE_HOME"; return; fi
    product_found "$HOME" '.{slug}'; printf '%s' "$REPLY"
}
# Read at load whatever the shape: a machine's first boot runs this from a
# system unit, which sets no HOME, and a managed shape never reads the name.
product_found "${HOME:-/nonexistent}/.config/systemd/user" '{slug}-agent.service'
GUEST_UNIT_NAME="${REPLY##*/}"

guest_unit() { printf '%s' "$HOME/.config/systemd/user/$GUEST_UNIT_NAME"; }

guest_remove() {
    local foot unit
    foot="$(guest_foot)"; unit="$(guest_unit)"
    # Only a folder this laid down: AERIE_HOME left set to a home or
    # to / would otherwise be deleted whole.
    case "${foot%/}" in ""|/|"${HOME%/}"|/home|/root) warn "AERIE_HOME is ${foot:-empty}, which is not the agent's own folder: nothing removed"; exit 1 ;; esac
    if [ -e "$foot" ] && [ ! -f "$foot/node.json" ] && [ ! -e "$foot/bin" ]; then
        warn "${foot} does not look like the agent's folder (no node.json or bin in it): nothing removed"; exit 1
    fi
    if [ -z "${YES:-}" ]; then
        printf 'This takes off %s (its stores included) and %s.\nNothing else was put on this machine. Continue? [y/N] ' \
               "$foot" "$unit"
        read -r a < /dev/tty || a=""
        case "$a" in y|Y|yes|YES) ;; *) echo "nothing changed"; exit 0 ;; esac
    fi
    systemctl --user disable --now "$GUEST_UNIT_NAME" 2>/dev/null || true
    rm -f "$unit"
    systemctl --user daemon-reload 2>/dev/null || true
    rm -rf "$foot"
    say "gone: $foot and $unit"
    echo "Nothing else was added, so nothing else has to be taken away."
    exit 0
}

guest_run() {
    local foot unit agent node_json toolchains py
    foot="$(guest_foot)"; unit="$(guest_unit)"
    [ "$(id -u)" != 0 ] || {
        warn "do not run --guest as root: the whole point is a footprint your own account owns, in your own home. Run it as yourself, with no sudo."
        exit 1; }
    [ "${REMOVE:-0}" = 1 ] && guest_remove

    say "checking this machine"
    local bad=0
    for t in python3 curl systemctl; do
        command -v "$t" >/dev/null 2>&1 || { warn "$t is not on PATH, and a guest node needs it"; bad=1; }
    done
    systemctl --user show-environment >/dev/null 2>&1 \
        || { warn "systemd --user is not running for this account, so there is nowhere to put the agent's unit. On a server, 'sudo loginctl enable-linger $(id -un)' and log in again."; bad=1; }
    [ "$bad" = 0 ] || exit 1
    [ "${CHECK_ONLY:-0}" = 0 ] || { say "this machine can be a guest node"; exit 0; }
    [ -n "$CONTROLLER" ] && [ -n "$TOKEN" ] \
        || { warn "--guest needs --controller and --token, from Enroll node on the Nodes page"; exit 1; }

    say "the footprint: $foot"
    mkdir -p "$foot/bin" "$foot/log" "$foot/runner"
    chmod 700 "$foot"
    # The four store paths default to /var/lib/aerieos for the MANAGED
    # shape, which a guest has no root to make and no business making. So a
    # guest keeps them in the footprint unless a flag actually named one,
    # which is what the _SET vars are for: `${STORE_X:-...}` never falls back
    # here, because the default is not empty. Found by running this for real,
    # where the agent said it could not create /var/lib/aerieos/artifacts.
    local s_data s_cache s_art s_app
    s_data="${STORE_DATA_SET:+$STORE_DATA}";           s_data="${s_data:-$foot/data}"
    s_cache="${STORE_CACHE_SET:+$STORE_CACHE}";        s_cache="${s_cache:-$foot/cache}"
    s_art="${STORE_ARTIFACTS_SET:+$STORE_ARTIFACTS}";  s_art="${s_art:-$foot/artifacts}"
    s_app="${STORE_APPDATA_SET:+$STORE_APPDATA}";      s_app="${s_app:-$foot/appdata}"
    toolchains="${STORE_TOOLCHAINS_SET:+$STORE_TOOLCHAINS}"; toolchains="${toolchains:-$foot/toolchains}"
    mkdir -p "$toolchains" "$s_data" "$s_cache" "$s_art" "$s_app"
    product_found "$foot/bin" '{slug}-agent'; agent="$REPLY"
    node_json="$foot/node.json"

    say "the agent, from ${CONTROLLER}"
    local hdr want
    hdr="$(mktemp)"
    # Tried again on a transient answer: a stick's first boot asks its own
    # dashboard the moment it answers at all, and once got a 500.
    pinned_at "$CONTROLLER" "${CTL_KEY:-}"
    curl -fsSL ${CTL_KEY:+-k --pinnedpubkey "$CTL_KEY"} ${PIN_HOST[@]+"${PIN_HOST[@]}"} --retry 6 --retry-delay 3 --retry-connrefused -D "$hdr" -H @<(printf 'Authorization: Bearer %s\n' "${TOKEN}") \
         "${PIN_URL%/}/api/v1/agent/download" -o "${agent}.new" \
        || { warn "could not download the agent from ${CONTROLLER}: is that the dashboard's address, and is the token unused?"
             rm -f "$hdr" "${agent}.new"; exit 1; }
    # Held to what the script carries before any of it runs (agent_proved);
    # an answer with no digest was taken as it came here, and is refused.
    want="$(agent_sent "$hdr" x-agent-digest)"
    rm -f "$hdr"
    agent_proved "${agent}.new" "$want" || { rm -f "${agent}.new"; exit 1; }
    chmod 755 "${agent}.new"; mv -f "${agent}.new" "$agent"

    # Enrolled as this account, with every store under the footprint unless a
    # flag pointed one somewhere else. The credential it keeps is this node's
    # own row and nothing more.
    say "enrolling as $(id -un)"
    systemctl --user stop "$GUEST_UNIT_NAME" 2>/dev/null || true
    tokf="$(token_handed)"
    AERIE_NODE_JSON="$node_json" python3 "$agent" enroll \
        --controller "$CONTROLLER" --token-file "$tokf" --user "$(id -un)" \
        ${RELEASE_KEY:+--release-key "$RELEASE_KEY"} ${CONTROLLER_PIN:+--pin "$CONTROLLER_PIN"} \
        --store "data=$s_data" --store "toolchains=$toolchains" \
        --store "cache=$s_cache" --store "artifacts=$s_art" \
        --store "appdata=$s_app" \
        || { rm -f "$tokf"; warn "enrolment failed: the token is good once and for a day, so mint a fresh one if this is a second try"; exit 1; }
    rm -f "$tokf"

    say "the user unit: $GUEST_UNIT_NAME"
    py="$(command -v python3)"
    mkdir -p "$(dirname "$unit")"
    cat > "$unit" <<EOF
[Unit]
Description=AerieOS node agent (guest footprint)
After=network-online.target

[Service]
ExecStart=${py} ${agent} run
Environment=AERIE_NODE_JSON=${node_json}
Environment=AERIE_RUNNER_DIR=${foot}/runner
Restart=always
RestartSec=5
LimitCORE=0
LimitMEMLOCK=infinity
StandardOutput=append:${foot}/log/agent.log
StandardError=append:${foot}/log/agent.log

[Install]
WantedBy=default.target
EOF
    systemctl --user daemon-reload
    systemctl --user enable --now "$GUEST_UNIT_NAME"
    # Without lingering the unit stops at logout, which on a machine somebody
    # uses is most of the time. Asked for, never forced: it wants root or a
    # polkit rule, and a guest run has neither by design.
    if ! loginctl show-user "$(id -un)" -p Linger 2>/dev/null | grep -q 'Linger=yes'; then
        loginctl enable-linger "$(id -un)" 2>/dev/null \
            || warn "this account does not linger, so the agent stops when you log out. 'sudo loginctl enable-linger $(id -un)' fixes that, and is the only root this ever wants."
    fi

    say "done"
    echo "The whole of it is $foot and $unit."
    echo "Take it away with: bash $0 --guest --remove"
    echo "Storage and Network are not offered for a guest node: this machine's"
    echo "mounts and addresses stay yours."
    exit 0
}

[ "${GUEST:-0}" = 1 ] && guest_run

# This is for a VM, and a container is not one. AerieOS's own base is
# Ubuntu and runs as root under `docker exec`, so both checks above pass there
# and the script would go on to install seven packages before failing on
# `systemctl enable --now docker`: a container has no systemd, and the error
# it gives ("unit docker.service does not exist") names the symptom rather
# than the mistake. Which is exactly how it went the first time somebody ran
# this in the wrong shell.
#
# So: refused at the top, before anything is installed. There is no --force,
# because provisioning a container as a Docker host has no working version to
# fall back to.
# in_container: the test, as a function, since install-controller.sh refuses
# a container by the same one.
in_container() {
    [ -f /.dockerenv ] || [ -f /run/.containerenv ] \
        || grep -qs -E '(docker|lxc|containerd)' /proc/1/cgroup 2>/dev/null
}
if [ "${AERIE_PROVISION_LIB:-0}" != 1 ] && in_container; then
    warn "this is a container, and this script provisions a VM."
    if [ -d /opt/aerieos ]; then
        printf '   You are inside AerieOS. It is the thing that TALKS to the\n'
        printf '   sandbox; the sandbox is the separate machine AerieOS lists as a node.\n'
        printf '   Run this in a console on that VM, not in here.\n\n'
        printf '   Nothing outside the volumes survives a restart here, so if a\n'
        printf '   run got further than this: restart the container and it is\n'
        printf '   gone. /etc, /usr and /var are all image layer.\n'
    else
        printf '   Run it in a console on the VM itself. It needs an init system,\n'
        printf '   which a container does not have, and it edits fstab.\n'
    fi
    exit 1
fi

[ "${AERIE_PROVISION_LIB:-0}" = 1 ] || [ "$(id -u)" -eq 0 ] || { echo "run this with sudo" >&2; exit 1; }
ID=""; ID_LIKE=""; PRETTY_NAME=""; VERSION_ID=""; VERSION_CODENAME=""; UBUNTU_CODENAME=""
[ -r /etc/os-release ] && . /etc/os-release
: "$VERSION_ID" "$VERSION_CODENAME" "$UBUNTU_CODENAME"   # the family file's to read
# --- the machine's own tools -------------------------------------------------
# One script, many distributions. Everything AerieOS's own (the accounts,
# the stores, fstab, the agent) is the same on all of them, because none of
# it is the distribution's. What differs is the package manager, where Docker
# comes from, who owns the firewall, and which init system runs a
# service. FAMILY and INIT decide those, through the small functions below;
# the rest of the script calls the functions and never a distribution's tool
# by name. The families are read from ID and ID_LIKE, so a derivative lands
# with its parent: Mint, Pop!_OS and Kali with Debian; Fedora, CentOS Stream,
# Rocky and Alma with RHEL; Manjaro, EndeavourOS and CachyOS with Arch; Leap
# and Tumbleweed with SUSE. Alpine, Void and Gentoo stand on their own.
#
# What has been RUN, and what has only been written: Ubuntu and Debian are
# what this grew up on. Rocky is written against the RHEL family's documented
# commands. The rest (Arch, SUSE, Alpine, Void, Gentoo) are best effort
# from their documentation, warn rather than abort where a package is not
# where it was expected, and want a first run to shake out. Say so in the
# repository when one is proven.
#
# Nothing here exits. A machine the script cannot take is reported by the
# pre-flight below, beside everything else it found, so one run says the
# whole of what is wrong rather than the first thing.
# The families this script has been run on for real: Debian's (Ubuntu
# 24.04 and 26.04, Debian 13), RHEL's (Rocky, Alma, CentOS Stream, Fedora),
# Arch's and openSUSE's. The others are
# written to each family's tools and never run (dev, in the dashboard's
# word), so they need --dev to proceed, and a run that works is what moves
# one onto this list.
VETTED_FAMILIES=" deb rhel arch suse "
DEV="${DEV:-0}"
FAMILY=""; FAMILY_WHY=""
_ids=" ${ID:-} ${ID_LIKE:-} "
case "$_ids" in
    *" debian "*|*" ubuntu "*|*" raspbian "*)          FAMILY=deb ;;
    *" rhel "*|*" fedora "*|*" centos "*|*" rocky "*|*" almalinux "*) FAMILY=rhel ;;
    *" arch "*|*" archlinux "*|*" manjaro "*)           FAMILY=arch ;;
    *" suse "*|*" opensuse "*|*" opensuse-leap "*|*" opensuse-tumbleweed "*|*" sles "*) FAMILY=suse ;;
    *" alpine "*)   FAMILY=alpine ;;
    *" void "*)     FAMILY=void ;;
    *" gentoo "*)   FAMILY=gentoo ;;
    *" nixos "*)
        FAMILY_WHY="NixOS is configured declaratively, and this script installs things imperatively: a docker daemon, accounts, fstab and a service dropped into /etc would not survive the next nixos-rebuild. The honest form is a NixOS module declaring the same machine, which is not written yet." ;;
    *" slackware "*)
        FAMILY_WHY="Slackware ships no Docker and no service manager this script can hand a unit to; a machine without Docker is a guest node (roadmap R23), which this does not build yet." ;;
    *)
        if [ -z "${ID:-}" ]; then
            FAMILY_WHY="/etc/os-release is missing or names no ID, so there is nothing to tell what this is."
        else
            FAMILY_WHY="${PRETTY_NAME:-$ID} is not a family this knows (ID=${ID} ID_LIKE=${ID_LIKE:-none}). It handles the Debian, RHEL, Arch and SUSE families, and Alpine, Void and Gentoo; a derivative of one of those is recognized by its ID_LIKE. A new family is a case in this script's 'the machine's own tools' block."
        fi ;;
esac
# The family's own file: the one beside this script, which the enroll script
# built from the dashboard puts there for the system picked there,
# else this repository's for the detected family, for a hand run from a
# checkout. A picked family that is not this machine's is refused by name:
# a script built for Ubuntu does nothing to a Rocky machine but say so.
_here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FAMILY_PICKED=""; FAMILY_NAME=""; FAMILY_IDS=""; FAMILY_NEED=""
# Root sources a family file only where no other account could have put it:
# the file and the folder it is in are root's or the owner's of this script
# itself, and nobody else may write either. A copy of this script run from
# /tmp or a shared folder would otherwise run, as root, whatever file an account
# of the machine left beside it under that name.
family_trusted() {
    local f="$1" uid="${2:-$(id -u)}" mine x own mode
    [ "$uid" -eq 0 ] || return 0
    mine="$(stat -Lc %u "${BASH_SOURCE[0]}" 2>/dev/null)" || return 1
    for x in "$f" "$(dirname "$f")"; do
        own="$(stat -Lc %u "$x" 2>/dev/null)" || return 1
        mode="$(stat -Lc %a "$x" 2>/dev/null)" || return 1
        [ "$own" = 0 ] || [ "$own" = "$mine" ] || return 1
        case "$mode" in *[2367]) return 1 ;; esac
    done
    return 0
}
_family_file=""
if [ -f "$_here/provision-family.sh" ]; then
    _family_file="$_here/provision-family.sh"
elif [ -n "$FAMILY" ] && [ -f "$_here/families/$FAMILY.sh" ]; then
    _family_file="$_here/families/$FAMILY.sh"
fi
_family_untrusted=0
if [ -n "$_family_file" ]; then
    if family_trusted "$_family_file"; then
        # shellcheck source=/dev/null
        . "$_family_file"
    else
        _family_untrusted=1
    fi
fi
# The family file says which os-release IDs it is for; the machine's ID and
# ID_LIKE must name one of them. A match makes it the family whatever the
# table above said (a derivative the table has not met); a miss is refused.
if [ -n "$FAMILY_PICKED" ]; then
    _mine=0
    for _i in ${ID:-} ${ID_LIKE:-}; do
        case " $FAMILY_IDS " in *" $_i "*) _mine=1 ;; esac
    done
    if [ "$_mine" = 1 ]; then
        FAMILY="$FAMILY_PICKED"; FAMILY_WHY=""
    else
        FAMILY_WHY="this script was built for ${FAMILY_NAME}, and this machine is ${PRETTY_NAME:-${ID:-unknown}}${FAMILY:+ (the ${FAMILY} family)}: build it again from Enroll node with the machine's system picked"
        FAMILY=""
    fi
elif [ "$_family_untrusted" = 1 ]; then
    FAMILY_WHY="the family file beside this script (${_family_file}) is in a folder another account can write, or is another account's, so it is not run as root: run this script from a folder only root or you can write"
    FAMILY=""
elif [ -n "$FAMILY" ]; then
    FAMILY_WHY="no family file for ${FAMILY} is beside this script (nodes/families/${FAMILY}.sh): a script built from Enroll node carries it"
    FAMILY=""
fi
INIT=""
if [ -d /run/systemd/system ]; then INIT=systemd
elif command -v rc-service >/dev/null 2>&1; then INIT=openrc
elif [ -d /etc/sv ] && command -v sv >/dev/null 2>&1; then INIT=runit
fi

is_vm() {
    if command -v systemd-detect-virt >/dev/null 2>&1; then systemd-detect-virt --quiet --vm
    else grep -qi hypervisor /proc/cpuinfo 2>/dev/null; fi
}
# The services, whichever init runs this machine: the core's, never a family
# file's, since every family has one of these three (the split into
# family files took them out and put them nowhere).
# svc_enable NAME: a service the DISTRIBUTION ships (docker, the guest
# agent), started now and at boot, whichever init runs this machine.
svc_enable() {
    case "$INIT" in
        systemd) systemctl enable --now "$1" ;;
        openrc)  rc-update add "$1" default >/dev/null 2>&1 || true; rc-service "$1" start >/dev/null 2>&1 || rc-service "$1" restart ;;
        runit)   [ -d "/etc/sv/$1" ] || { echo "no runit service /etc/sv/$1" >&2; return 1; }
                 ln -sfn "/etc/sv/$1" "/var/service/$1"
                 # runsvdir scans /var/service every five seconds; until it
                 # has, sv cannot reach the service and every verb fails.
                 for _ in 1 2 3 4 5 6 7 8 9 10 11 12; do
                     [ -e "/var/service/$1/supervise/ok" ] && break; sleep 1
                 done
                 sv start "$1" >/dev/null 2>&1 || true ;;
    esac
}
svc_restart() {
    case "$INIT" in
        systemd) systemctl restart "$1" ;;
        openrc)  rc-service "$1" restart ;;
        runit)   sv restart "$1" ;;
    esac
}
svc_stop() {
    case "$INIT" in
        systemd) systemctl stop "$1" 2>/dev/null || true ;;
        openrc)  rc-service "$1" stop 2>/dev/null || true ;;
        runit)   sv stop "$1" 2>/dev/null || true ;;
    esac
}
svc_active() {
    case "$INIT" in
        systemd) systemctl is-active --quiet "$1" ;;
        openrc)  rc-service "$1" status >/dev/null 2>&1 ;;
        runit)   sv status "$1" 2>/dev/null | grep -q '^run' ;;
    esac
}
# svc_install NAME DESCRIPTION COMMAND: a service of OUR OWN (the agent),
# written the way this init wants one: a unit, an OpenRC script under
# supervise-daemon, or a runit directory. Rewritten on every run, then
# enabled and (re)started. Ordered after the network mounts (remote-fs,
# netmount): a store on a share is there before the agent's first census.
# svc_install NAME DESC CMD [EXTRA]: the service, whichever init this is.
# EXTRA is extra [Service] lines for systemd, where a unit's settings decide
# what a stop reaches; the other inits take the command and nothing else.
svc_install() {
    local name="$1" desc="$2" cmd="$3" extra="${4:-}"
    case "$INIT" in
        systemd)
            cat > "/etc/systemd/system/${name}.service" <<EOF
[Unit]
Description=${desc}
After=network-online.target remote-fs.target docker.service
Wants=network-online.target

[Service]
ExecStart=${cmd}
Restart=always
RestartSec=5
LimitCORE=0
LimitMEMLOCK=infinity
${extra}

[Install]
WantedBy=multi-user.target
EOF
            # Staged into an image being built (install-controller.sh
            # --stage): no systemd runs there, so the unit is enabled for the
            # first boot and nothing is started.
            if [ "${AERIE_SVC_NO_START:-0}" = 1 ]; then
                systemctl enable "$name" >/dev/null 2>&1
            else
                systemctl daemon-reload
                systemctl enable "$name" >/dev/null 2>&1
                systemctl restart "$name"
            fi ;;
        openrc)
            cat > "/etc/init.d/${name}" <<EOF
#!/sbin/openrc-run
# ${desc}
description="${desc}"
supervisor=supervise-daemon
command="${cmd%% *}"
command_args="${cmd#* }"
# Kept, where OpenRC has no journal: supervise-daemon sent it to /dev/null.
# The agent keeps the file to its size (cap_logs) and aerie logs --node reads it.
output_log="/var/log/${name}.log"
error_log="/var/log/${name}.log"
respawn_delay=5
depend() { need net; use netmount; after docker; }
EOF
            chmod 0755 "/etc/init.d/${name}"
            rc-update add "$name" default >/dev/null 2>&1 || true
            rc-service "$name" restart >/dev/null 2>&1 || rc-service "$name" start ;;
        runit)
            install -d -m 0755 "/etc/sv/${name}"
            cat > "/etc/sv/${name}/run" <<EOF
#!/bin/sh
# ${desc}
# Kept, where runit has no journal and no log service here: it went to
# runsvdir and nowhere. The agent keeps the file to its size (cap_logs).
exec ${cmd} >> "/var/log/${name}.log" 2>&1
EOF
            chmod 0755 "/etc/sv/${name}/run"
            ln -sfn "/etc/sv/${name}" "/var/service/${name}"
            sv restart "$name" >/dev/null 2>&1 || sv start "$name" >/dev/null 2>&1 || true ;;
    esac
}

# --- AerieOS's own names on a machine provisioned before it had them --
# /etc, /var/lib and the agent's service under an earlier name (the
# table's earlier slugs) take today's here, by a person
# running this script on the machine, and nowhere else: an agent whose
# node.json moved from under it cannot be reached to be told where it went,
# so nothing moves on an agent's own update (its names.py only adds links).
#
# Each folder is renamed in place and the old name left as a link to it, so
# every path a record still holds under the old name (a store in node.json,
# a container's bind, a session's environment) goes on resolving, and what
# is running keeps the files it has open. A folder that will not move (a
# mount of its own, something mounted inside it) stays, with the new name a
# link to it: both names answer either way, and the run goes on.
names_move() {
    local new old pair s
    for pair in $(for s in $PRODUCT_EARLIER_SLUGS; do printf '%s ' "/etc/$PRODUCT_SLUG:/etc/$s" "/var/lib/$PRODUCT_SLUG:/var/lib/$s"; done); do
        new="${pair%%:*}" old="${pair##*:}"
        [ -d "$old" ] && [ ! -L "$old" ] || continue
        # The link an agent or the tool added so the new name answers.
        if [ -L "$new" ]; then rm -f "$new"; fi
        if [ -e "$new" ]; then
            warn "$new and $old are both here: left as they are, $new is used"
            continue
        fi
        # Where VMs keep their disks under it, the folder stays: libvirt and
        # its confinement hold each disk by the path it was defined with.
        if [ "${old#/var/lib/}" != "$old" ] && [ -n "$(ls -A "$old/vms/disks" 2>/dev/null)" ]; then
            ln -s "$old" "$new"
            say "$old holds VMs' disks, defined by that path, so it stays; $new is a link to it"
            continue
        fi
        if mv -T "$old" "$new" 2>/dev/null; then
            ln -s "$new" "$old"
            say "$old is $new now (the old name is a link to it)"
        else
            ln -s "$old" "$new"
            warn "$old could not be renamed (a mount of its own, or one inside it): it stays, and $new is a link to it"
        fi
    done
}

# The service and the command under the old name, once the new ones are in
# place: the old unit stopped and taken off, what was dropped in beside it
# carried over, and the old command left as one that runs the agent. Each
# earlier slug in the table, in turn.
names_old_service() {
    local s
    for s in $PRODUCT_EARLIER_SLUGS; do names_old_service_of "$s"; done
}
names_old_service_of() {
    local old="$1-agent" ports="$1-session-ports" new="$PRODUCT_SLUG-agent" u
    [ -e "/etc/systemd/system/${old}.service" ] || [ -e "/etc/init.d/${old}" ] || [ -d "/etc/sv/${old}" ] \
        || [ -e "/etc/systemd/system/${ports}.service" ] || [ -e "/etc/local.d/${ports}.start" ] \
        || [ -e "/usr/local/sbin/${old}" ] || return 0
    case "$INIT" in
        systemd)
            if [ -d "/etc/systemd/system/${old}.service.d" ] && [ ! -e "/etc/systemd/system/${new}.service.d" ]; then
                mv "/etc/systemd/system/${old}.service.d" "/etc/systemd/system/${new}.service.d"
            fi
            for u in "$old" "$ports"; do
                [ -e "/etc/systemd/system/${u}.service" ] || continue
                systemctl disable --now "$u" >/dev/null 2>&1 || true
                rm -f "/etc/systemd/system/${u}.service"
            done
            systemctl daemon-reload ;;
        openrc)
            rc-service "$old" stop >/dev/null 2>&1 || true
            rc-update del "$old" default >/dev/null 2>&1 || true
            [ -e "/etc/conf.d/${old}" ] && [ ! -e "/etc/conf.d/${new}" ] && mv "/etc/conf.d/${old}" "/etc/conf.d/${new}"
            rm -f "/etc/init.d/${old}" "/etc/local.d/${ports}.start" ;;
        runit)
            sv stop "$old" >/dev/null 2>&1 || true
            rm -f "/var/service/${old}"; rm -rf "/etc/sv/${old}" ;;
    esac
    # The old command, for whoever types it and for what still names it.
    if [ -e "/usr/local/sbin/${new}" ] && { [ ! -e "/usr/local/sbin/${old}" ] || ! grep -q "exec /usr/local/sbin/${new}" "/usr/local/sbin/${old}" 2>/dev/null; }; then
        printf '#!/bin/sh\n# The agent under the name it had before: %s, as installed.\nexec /usr/local/sbin/%s "$@"\n' "$new" "$new" > "/usr/local/sbin/${old}"
        chmod 0755 "/usr/local/sbin/${old}"
    fi
}

# pkg_refresh, pkg and pkg_names are the family's (nodes/families/*.sh),
# sourced below once the machine's family is known.

# --- pre-flight: is this machine one this script can provision? -------------
# Before a single package lands. The family says what the machine CLAIMS to
# be; these check what it actually has, because the variants that go wrong
# are the ones whose os-release looks fine: an immutable Fedora whose dnf
# refuses, a MicroOS whose /usr is read-only, an Ubuntu Core with snaps and
# no apt, a Debian that dropped systemd, a live image running from RAM. A
# FAIL stops the run here with every finding printed, so one run says the
# whole of what is wrong; a WARN is something the run can survive but the
# operator should know, and is repeated at the end.
# preflight: every check, said whole, and an exit when the machine cannot be
# provisioned (or is of a family not run for real, without --dev). The
# controller's installer runs the same one first.
CHECK_FAILED=0
WARNINGS=()
preflight() {
say "checking this machine"
CHECK_FAILED=0
WARNINGS=()
chk() {
    case "$1" in
        ok)   printf '   ok    %s\n' "$2" ;;
        warn) printf '   WARN  %s\n' "$2"; WARNINGS+=("$2") ;;
        fail) printf '   FAIL  %s\n' "$2"; CHECK_FAILED=1 ;;
    esac
}
# 1. what it is, and whether that is a family this handles
if [ -n "$FAMILY" ]; then chk ok "${PRETTY_NAME:-$ID}: the ${FAMILY} family"
else chk fail "$FAMILY_WHY"; fi
# 2. the tools the family implies are really here: a derivative can claim a
#    parent whose package manager it replaced (Ubuntu Core has no apt;
#    Silverblue's dnf is a stub that refuses)
if [ -n "$FAMILY" ]; then
    need="$FAMILY_NEED"
    missing=""
    for t in $need; do command -v "$t" >/dev/null 2>&1 || missing="${missing} ${t}"; done
    if [ -z "$missing" ]; then chk ok "package manager: ${need%% *}"
    else chk fail "the ${FAMILY} family's package manager is not here (missing:${missing}): a variant that replaced it, which this script cannot install onto"; fi
fi
# 3. the immutable and image-based variants, by the marks they leave: these
#    have a package manager on PATH and still cannot be installed onto
if [ -f /run/ostree-booted ]; then
    chk fail "this is an OSTree (image-based) system, such as Fedora Silverblue/Kinoite/CoreOS/IoT or RHEL image mode: packages are layered by rpm-ostree and a reboot, not installed; use the ordinary Server/Minimal image instead"
elif command -v transactional-update >/dev/null 2>&1 && ! touch /usr/.bb-probe 2>/dev/null; then
    chk fail "this is a transactional system (openSUSE MicroOS/Aeon, SLE Micro): /usr is read-only and changes want transactional-update and a reboot; use Leap or Tumbleweed instead"
elif [ -d /snap/core ] && ! command -v apt-get >/dev/null 2>&1; then
    chk fail "this is Ubuntu Core: snaps only, no apt, no ordinary accounts; use Ubuntu Server instead"
elif [ "$FAMILY" = alpine ] && [ "$(awk '$2=="/"{print $3}' /proc/mounts 2>/dev/null)" = tmpfs ]; then
    chk fail "this Alpine runs from RAM (diskless mode: / is a tmpfs): nothing installed survives a reboot; run setup-alpine with the sys disk mode first"
else
    rm -f /usr/.bb-probe
    chk ok "an ordinary installed system, not an image-based one"
fi
# 4. a writable root: /etc and /usr/local take files, /var takes the stores
for d in /etc /usr/local /var/lib; do
    if [ -d "$d" ] && touch "$d/.bb-probe" 2>/dev/null; then rm -f "$d/.bb-probe"
    else chk fail "$d is not writable: a read-only root, a live image, or a mount this cannot change"; fi
done
# 5. an init this can hand a service to, and one that is actually running
#    (systemd's directory exists in a chroot too, where systemctl does not work)
case "$INIT" in
    systemd)
        st="$(systemctl is-system-running 2>/dev/null || true)"
        case "$st" in
            running|degraded|starting|maintenance) chk ok "init: systemd (${st})" ;;
            *) chk fail "systemd is on the disk but not running this machine (is-system-running says '${st:-nothing}'): a chroot, a container, or a rescue shell" ;;
        esac ;;
    openrc) chk ok "init: OpenRC" ;;
    runit)  if [ -d /var/service ] || [ -d /run/runit ]; then chk ok "init: runit"
            else chk fail "runit is installed but no service directory is live (/var/service)"; fi ;;
    *)      chk fail "no init this knows: not systemd, OpenRC or runit. It writes a service for the agent and would have nothing to run it" ;;
esac
# 6. the architecture: what Docker, the agent and the Actions runner build for
case "$(uname -m)" in
    x86_64|aarch64) chk ok "architecture: $(uname -m)" ;;
    armv7l) chk warn "architecture armv7l (32-bit ARM): Docker has builds; the Actions runner, the JDK and the emulator do not, so this can be a Docker node and little else" ;;
    *) chk fail "architecture $(uname -m): nothing this installs is built for it" ;;
esac
# 7. what Docker needs from the kernel: cgroups, and the overlay filesystem
if [ -f /sys/fs/cgroup/cgroup.controllers ]; then chk ok "cgroups v2"
elif [ -d /sys/fs/cgroup/memory ]; then chk warn "cgroups v1: Docker still runs, but current distributions and the emulator's memory accounting expect v2"
# OpenRC mounts them with its cgroups service, which Alpine's cloud image
# leaves off until something asks: started below, before Docker.
elif [ "$INIT" = openrc ] && [ -x /etc/init.d/cgroups ]; then chk warn "cgroups are not mounted yet: OpenRC's cgroups service mounts them, and it is started below"
else chk fail "no cgroup filesystem is mounted, so Docker cannot start containers here"; fi
if grep -qw overlay /proc/filesystems 2>/dev/null || modprobe -n overlay 2>/dev/null; then chk ok "overlay filesystem"
else chk warn "the overlay filesystem is not available, so Docker will fall back to a slower storage driver"; fi
if [ -e /dev/kvm ]; then chk ok "/dev/kvm: the emulator can be accelerated"
else chk warn "no /dev/kvm: the Android emulator would run unaccelerated (a VM needs nested virtualization on its host)"; fi
# 8. room: Docker images, the toolchain store and a build all land on / by default
avail_mb="$(df -Pm / 2>/dev/null | awk 'NR==2{print $4}')"
if [ -n "$avail_mb" ] && [ "$avail_mb" -lt 10240 ]; then chk warn "only $((avail_mb / 1024))G free on /: the toolchain store alone wants tens of gigabytes; point the stores at a share, or grow the disk"
elif [ -n "$avail_mb" ]; then chk ok "$((avail_mb / 1024))G free on /"; fi
# 9. the network: Docker's repository and the controller, if one was named.
#    Warnings, not failures: an offline node is still a node, but every
#    install below will fail and it is better said once here.
if command -v curl >/dev/null 2>&1; then
    if curl -fsI --max-time 10 https://download.docker.com/ >/dev/null 2>&1; then chk ok "internet: download.docker.com answers"
    else chk warn "download.docker.com does not answer: no package will download; an offline node needs its packages brought in by hand"; fi
    if [ -n "$CONTROLLER" ]; then
        # A failure, not a warning (11 Oct): a run that went on past this
        # closed port 22 for a door and then could not enroll, and the
        # person came back in through the KVM. Nothing below is worth doing
        # when the controller cannot be reached.
        pinned_at "$CONTROLLER" "${CTL_KEY:-}"
        if curl -fsk ${CTL_KEY:+--pinnedpubkey "$CTL_KEY"} ${PIN_HOST[@]+"${PIN_HOST[@]}"} --max-time 10 -o /dev/null "${PIN_URL%/}/api/v1/agent/download" 2>/dev/null \
           || curl -sk ${CTL_KEY:+--pinnedpubkey "$CTL_KEY"} ${PIN_HOST[@]+"${PIN_HOST[@]}"} --max-time 10 -o /dev/null -w '%{http_code}' "${PIN_URL%/}/" 2>/dev/null | grep -q '^[234]'; then
            chk ok "controller: ${CONTROLLER} answers"
        else chk fail "controller ${CONTROLLER} does not answer from here${CTL_KEY:+ under the key this enrollment carries}, so enrollment would fail: check the address and that the dashboard is up"; fi
    fi
else
    chk warn "no curl yet; it is installed below, and the network is untested until then"
fi
# 10. the accounts: what the script uses to make them
if command -v useradd >/dev/null 2>&1 && command -v groupadd >/dev/null 2>&1; then chk ok "useradd/groupadd"
elif [ "$FAMILY" = alpine ]; then chk ok "useradd: from the shadow package, installed below"
else chk warn "no useradd/groupadd: the shadow tools are missing and the accounts step will fail"; fi
if [ "$CHECK_FAILED" = 1 ]; then
    printf '\n'
    warn "this machine is not one this script can provision; nothing was changed"
    exit 1
fi
case "$VETTED_FAMILIES" in
    *" $FAMILY "*) ;;
    *)  if [ "$DEV" = 1 ]; then
            chk warn "the $FAMILY family has not been provisioned for real before: --dev given, so trying it"
        else
            printf '\n'
            warn "the $FAMILY family has not been provisioned for real before; run again with --dev to try it, and say how it went; nothing was changed"
            exit 1
        fi ;;
esac
}

# docker_key KIND: the key Docker signs its packages with, armored, as this
# file carries it: `deb` for its apt repositories (Debian's and Ubuntu's are
# signed with one key), `rpm` for its rpm ones (CentOS's, Fedora's and RHEL's
# with another). A family that adds Docker's own source (docker_install, in
# the family's file) hands the package manager this copy and never one
# fetched while installing: a key that arrives with the packages it is to
# check holds them to nothing. Docker changing a key is a change to this
# file. Each as Docker served it over https on 20 Nov 2026, at the address
# its install instructions name, with the fingerprint those instructions
# state:
#   deb  Docker Release (CE deb) <docker@docker.com>
#        9DC8 5822 9FC7 DD38 854A  E2D8 8D81 803C 0EBF CD88
#        https://download.docker.com/linux/ubuntu/gpg, the same bytes as
#        https://download.docker.com/linux/debian/gpg
#   rpm  Docker Release (CE rpm) <docker@docker.com>
#        060A 61C5 1B55 8A7F 742B  77AA C52F EB6B 621E 9F35
#        https://download.docker.com/linux/centos/gpg, the same bytes as
#        the fedora and rhel ones
docker_key() {
    case "$1" in
        deb) cat <<'DOCKERKEY'
-----BEGIN PGP PUBLIC KEY BLOCK-----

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
YT90qFF93M3v01BbxP+EIY2/9tiIPbrd
=0YYh
-----END PGP PUBLIC KEY BLOCK-----
DOCKERKEY
            ;;
        rpm) cat <<'DOCKERKEY'
-----BEGIN PGP PUBLIC KEY BLOCK-----

mQINBFit5IEBEADDt86QpYKz5flnCsOyZ/fk3WwBKxfDjwHf/GIflo+4GWAXS7wJ
1PSzPsvSDATV10J44i5WQzh99q+lZvFCVRFiNhRmlmcXG+rk1QmDh3fsCCj9Q/yP
w8jn3Hx0zDtz8PIB/18ReftYJzUo34COLiHn8WiY20uGCF2pjdPgfxE+K454c4G7
gKFqVUFYgPug2CS0quaBB5b0rpFUdzTeI5RCStd27nHCpuSDCvRYAfdv+4Y1yiVh
KKdoe3Smj+RnXeVMgDxtH9FJibZ3DK7WnMN2yeob6VqXox+FvKYJCCLkbQgQmE50
uVK0uN71A1mQDcTRKQ2q3fFGlMTqJbbzr3LwnCBE6hV0a36t+DABtZTmz5O69xdJ
WGdBeePCnWVqtDb/BdEYz7hPKskcZBarygCCe2Xi7sZieoFZuq6ltPoCsdfEdfbO
+VBVKJnExqNZCcFUTEnbH4CldWROOzMS8BGUlkGpa59Sl1t0QcmWlw1EbkeMQNrN
spdR8lobcdNS9bpAJQqSHRZh3cAM9mA3Yq/bssUS/P2quRXLjJ9mIv3dky9C3udM
+q2unvnbNpPtIUly76FJ3s8g8sHeOnmYcKqNGqHq2Q3kMdA2eIbI0MqfOIo2+Xk0
rNt3ctq3g+cQiorcN3rdHPsTRSAcp+NCz1QF9TwXYtH1XV24A6QMO0+CZwARAQAB
tCtEb2NrZXIgUmVsZWFzZSAoQ0UgcnBtKSA8ZG9ja2VyQGRvY2tlci5jb20+iQI3
BBMBCgAhBQJYrep4AhsvBQsJCAcDBRUKCQgLBRYCAwEAAh4BAheAAAoJEMUv62ti
Hp816C0P/iP+1uhSa6Qq3TIc5sIFE5JHxOO6y0R97cUdAmCbEqBiJHUPNQDQaaRG
VYBm0K013Q1gcJeUJvS32gthmIvhkstw7KTodwOM8Kl11CCqZ07NPFef1b2SaJ7l
TYpyUsT9+e343ph+O4C1oUQw6flaAJe+8ATCmI/4KxfhIjD2a/Q1voR5tUIxfexC
/LZTx05gyf2mAgEWlRm/cGTStNfqDN1uoKMlV+WFuB1j2oTUuO1/dr8mL+FgZAM3
ntWFo9gQCllNV9ahYOON2gkoZoNuPUnHsf4Bj6BQJnIXbAhMk9H2sZzwUi9bgObZ
XO8+OrP4D4B9kCAKqqaQqA+O46LzO2vhN74lm/Fy6PumHuviqDBdN+HgtRPMUuao
xnuVJSvBu9sPdgT/pR1N9u/KnfAnnLtR6g+fx4mWz+ts/riB/KRHzXd+44jGKZra
IhTMfniguMJNsyEOO0AN8Tqcl0eRBxcOArcri7xu8HFvvl+e+ILymu4buusbYEVL
GBkYP5YMmScfKn+jnDVN4mWoN1Bq2yMhMGx6PA3hOvzPNsUoYy2BwDxNZyflzuAi
g59mgJm2NXtzNbSRJbMamKpQ69mzLWGdFNsRd4aH7PT7uPAURaf7B5BVp3UyjERW
5alSGnBqsZmvlRnVH5BDUhYsWZMPRQS9rRr4iGW0l+TH+O2VJ8aQ
=0Zqq
-----END PGP PUBLIC KEY BLOCK-----
DOCKERKEY
            ;;
        *) return 2 ;;
    esac
}

# docker_suite: which suite of Docker's repository to ask for. Normally this
# release's own codename, but Docker's repository can lag a brand-new Ubuntu
# or Debian by weeks, and the symptom is an apt 404 that names a URL and not
# a reason. So the suite is checked before it is committed to, and falls back
# to the newest stable one that exists: the packages are the same build, only
# the suite name differs.
docker_suite() {
    local try
    for try in "$@"; do
        [ -n "$try" ] || continue
        # -fs and not -fsS: a miss here is the normal path into the fallback,
        # and curl announcing its own 404 first would read as the failure.
        if curl -fs -o /dev/null --max-time 15 \
            "https://download.docker.com/linux/${DOCKER_DEB}/dists/${try}/Release"; then
            printf '%s' "$try"
            return 0
        fi
    done
    return 1
}

# Sourced for the core: everything above is defined and read, and nothing
# below runs.
if [ "${AERIE_PROVISION_LIB:-0}" = 1 ]; then
    return 0
fi

preflight
if [ "$CHECK_ONLY" != 1 ] && [ "$(id -u)" = 0 ]; then
    names_move
fi
if [ "$CHECK_ONLY" = 1 ]; then
    printf '\n   %s can be provisioned by this script' "${PRETTY_NAME:-$ID}"
    [ "${#WARNINGS[@]}" -eq 0 ] && printf '.\n' || printf ', with %d warning(s) above.\n' "${#WARNINGS[@]}"
    exit 0
fi

say "packages"
pkg_refresh
# Only what the agent, Docker and the mounts need. The NFS client matters if
# --nfs is used and costs nothing if not. What a TOOLCHAIN needs from the
# machine (Chromium's forty libraries, say) is that toolchain's business:
# its recipe in config/toolchains.json names them under `system`, per family,
# and the agent installs them when the toolchain is.
# shellcheck disable=SC2046  # the names are meant to split
pkg $(pkg_names base)
command -v curl >/dev/null 2>&1 || pkg curl >/dev/null 2>&1 || warn "curl did not install, so every download below will fail"
# ...and the guest agent only where there is a host to talk to, so the host can
# shut the machine down cleanly rather than pulling the plug. Nothing here is
# otherwise particular to a VM: this runs on bare metal just as well, and an
# emulator is happier there, with /dev/kvm native instead of nested.
if is_vm; then
    # shellcheck disable=SC2046
    pkg $(pkg_names guest) 2>/dev/null && svc_enable "$(pkg_names guestsvc)" >/dev/null 2>&1 \
        || warn "the qemu guest agent did not install, so the host will pull the plug instead of shutting this VM down"
fi

# --- the tunnel to the controller ------------------------------------
# Before anything that has to reach the controller, and before an hour of
# Docker: a tunnel that does not come up is said now. The config is the one
# the person's router made, narrowed by the Nodes tab to route the
# controller's address alone, so this machine's own traffic is untouched.
# The home end (the router) is what keeps it one-way; nothing done here
# could, since root here could undo it.
WG_ADDR=""
if [ -n "$WG_CONF" ]; then
    say "tunnel: WireGuard to the controller"
    [ "$INIT" = systemd ] || { warn "the tunnel is brought up by wg-quick@ under systemd, and this machine runs ${INIT:-no init this knows}"; exit 1; }
    # shellcheck disable=SC2046
    command -v wg-quick >/dev/null 2>&1 || pkg $(pkg_names wg) \
        || { warn "wireguard-tools did not install, so there is no tunnel to enroll through"; exit 1; }
    install -d -m 0700 /etc/wireguard
    install -m 0600 "$WG_CONF" /etc/wireguard/bb.conf
    WG_ADDR="$(awk -F= 'tolower($1) ~ /^ *address *$/ {gsub(/ /, "", $2); n = split($2, a, ","); for (i = 1; i <= n; i++) if (a[i] !~ /:/) { sub(/\/.*/, "", a[i]); print a[i]; exit }}' /etc/wireguard/bb.conf)"
    systemctl enable wg-quick@bb >/dev/null 2>&1 || true
    systemctl restart wg-quick@bb || { warn "wg-quick@bb did not start: journalctl -u wg-quick@bb says why"; exit 1; }
    # Through the tunnel or not at all: any HTTP answer is the controller
    # answering. A handshake can take a few seconds after the interface.
    reached=""
    pinned_at "$CONTROLLER" "${CTL_KEY:-}"
    for _ in $(seq 1 15); do
        code="$(curl -s ${CTL_KEY:+-k --pinnedpubkey "$CTL_KEY"} ${PIN_HOST[@]+"${PIN_HOST[@]}"} -o /dev/null -m 4 -w '%{http_code}' "${PIN_URL%/}/api/v1/agent/download" || true)"
        case "$code" in 000|"") sleep 2 ;; *) reached=1; break ;; esac
    done
    if [ -z "$reached" ]; then
        warn "the tunnel is up (${WG_ADDR}) but ${CONTROLLER} does not answer through it. On the router: is this peer enabled, does it route the tunnel to the LAN, and is TCP to the controller's port allowed from ${WG_ADDR}? \`wg show bb\` says whether a handshake happened"
        exit 1
    fi
    printf '   up as %s; %s answers through it\n' "$WG_ADDR" "$CONTROLLER"
fi
# Through a public hostname: nothing to bring up here, since the
# tunnel is at home; that the hostname answers, with a certificate the
# system trusts, is checked now rather than after an hour of Docker.
if [ "$REACH" = public ]; then
    say "reach: ${CONTROLLER} through its public hostname"
    # The agent's own download with the enrollment token, which is what
    # the enrollment below will do: only a 200 means the way is open. A
    # tunnel that answers something else is said by what it said (a 502
    # was taken as an answer once, and the run went on to close port 22
    # and fail to enroll, 11 Oct).
    # The headers too: a 200 is the controller only when it carries the
    # agent's digest. A hostname whose path rule pointed somewhere else
    # answered 200 with nothing in it, the run installed an empty agent,
    # and the enrollment "succeeded" without reaching home (11 Oct).
    rhdr="$(mktemp)"
    code="$(curl -s -o /dev/null -D "$rhdr" -m 15 -H @<(printf 'Authorization: Bearer %s\n' "${TOKEN}") -w '%{http_code}' "${CONTROLLER%/}/api/v1/agent/download" || true)"
    rdig="$(tr -d '\r' < "$rhdr" | awk 'tolower($1)=="x-agent-digest:"{print $2}')"
    rm -f "$rhdr"
    if [ "$code" = 200 ] && [ -z "$rdig" ]; then
        warn "${CONTROLLER} answers 200 on the agent's API, but not as AerieOS does (no X-Agent-Digest, nothing in the body): the hostname's rule for /api/v1/agent/ goes somewhere other than the controller. In Zero Trust its service is http://localhost:7680 when the controller runs the tunnel itself, or the controller's LAN address and port (http://ADDRESS:7680) when cloudflared runs elsewhere at home; curl -sI ${CONTROLLER%/}/api/v1/agent/nosuch should answer 404"
        exit 1
    fi
    case "$code" in
        200) ;;
        000|"") warn "${CONTROLLER} does not answer with a certificate this machine trusts. Is the tunnel at home up (the Settings page's Public hostname line says connected), and does the hostname resolve here? curl -v ${CONTROLLER%/}/api/v1/agent/download says more"; exit 1 ;;
        404) warn "${CONTROLLER} answers 404 on the agent's API: the tunnel at home does not forward /api/v1/agent/ to the controller yet (Apply on Controller settings with an API token writes the rule, or add the public hostname in Zero Trust)"; exit 1 ;;
        502|530) warn "${CONTROLLER} answers ${code}: the tunnel at home is up but what it forwards to does not answer. The hostname's service must be http://localhost:7680 when the controller runs the tunnel itself (Controller settings), or the controller's LAN address and port when cloudflared runs elsewhere at home"; exit 1 ;;
        401|403)
            # A token this machine already enrolled with is refused the same
            # way: the run goes on as the node it is (below).
            enrolled_with "$CONTROLLER" \
                || { warn "${CONTROLLER} refused the enrollment token (${code}): it was used already or has run out; make a new script on the Nodes page"; exit 1; } ;;
        *) warn "${CONTROLLER} answers ${code} on the agent's API, not 200: enrollment would fail; curl -v ${CONTROLLER%/}/api/v1/agent/download says more"; exit 1 ;;
    esac
    printf '   %s answers\n' "$CONTROLLER"
fi

# --- a door in for SSH ------------------------------------------------
# A tunnel client of the operator's choice, installed and started here, and
# from then on the node's row switches it on and off (the agent's door
# system job). The secret goes into the service's own files, root's, and
# never into node.json; a re-run without the secret file leaves a door that
# is already installed as it is.
door_secret() { [ -n "$DOOR_SECRET" ] && [ -r "$DOOR_SECRET" ] && tr -d '\r\n' < "$DOOR_SECRET"; }
# door_key NAME: the key a door's vendor signs its packages with, armored, as
# this file carries it. A family that installs a door from its vendor's own
# repository (door_install, in the family's file) hands the package manager
# this copy and never one fetched while installing: a key that arrives with
# the packages it is to check holds them to nothing. A vendor that changes
# its key is a change to this file. Each as its vendor served it over https
# on 20 Nov 2026:
#   cloudflared  CloudFlare Software Packaging 2025 <help@cloudflare.com>
#                CC94 B39C 77AE 7342 A68B  8962 8A68 2D30 8D4E 5E73
#                https://pkg.cloudflare.com/cloudflare-ascii-pubkey.gpg, the
#                armored form of the cloudflare-public-v2.gpg its apt
#                instructions name
#   tailscale    Tailscale Inc. (Package repository signing key) <info@tailscale.com>
#                2596 A99E AAB3 3821 893C  0A79 458C A832 957F 5868
#                https://pkgs.tailscale.com/stable/fedora/repo.gpg, the file
#                its repositories for every distribution name
door_key() {
    case "$1" in
        cloudflared) cat <<'DOORKEY'
-----BEGIN PGP PUBLIC KEY BLOCK-----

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
K7vjJOTAR+ty9S7V8cnajnIWAlcTDg4=
=Gm8h
-----END PGP PUBLIC KEY BLOCK-----
DOORKEY
            ;;
        tailscale) cat <<'DOORKEY'
-----BEGIN PGP PUBLIC KEY BLOCK-----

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
=AIVM
-----END PGP PUBLIC KEY BLOCK-----
DOORKEY
            ;;
        *) return 1 ;;
    esac
}
# door_fetch NAME: a door's program, from a source this machine's package
# manager verifies. Which source is the family's to say (door_install, in
# its file): the vendor's own repository held to door_key, or the
# distribution's own package. A system with neither is told so and nothing
# is downloaded: there is no unchecked copy to fall back to, and a door a
# person installed themselves is left as it is by the callers below.
door_fetch() {
    local rc=0
    DOOR_WHY=""
    door_install "$1" || rc=$?
    [ "$rc" != 0 ] || return 0
    if [ "$rc" = 2 ]; then
        warn "this system has no verified source for ${1}${DOOR_WHY:+ (${DOOR_WHY})}: install ${1} yourself and run this script again, which leaves an installed door as it is"
    else
        warn "${1} did not install from the package source this system verifies it by; what the package manager said is above"
    fi
    exit 1
}
if [ "$DOOR" = cloudflared ]; then
    say "door: cloudflared, publishing port 22 at ${DOOR_HOST}"
    [ "$INIT" = systemd ] || { warn "cloudflared's service is systemd's, and this machine runs ${INIT:-no init this knows}"; exit 1; }
    # Installed by the package manager, which is what moves it from here on,
    # when the machine's packages are updated: the client's own update is
    # off (--no-autoupdate, below), so no copy sits where nothing moves it.
    if ! command -v cloudflared >/dev/null 2>&1 && [ ! -x /usr/local/bin/cloudflared ]; then
        door_fetch cloudflared
    fi
    cfbin="$(command -v cloudflared || echo /usr/local/bin/cloudflared)"
    install -d -m 0700 /etc/cloudflared
    if [ -n "$(door_secret)" ]; then
        # The token in a root-only env file the unit reads, never on the
        # unit's own command line, which any account here could read.
        umask 077; printf 'TUNNEL_TOKEN=%s\n' "$(door_secret)" > /etc/cloudflared/env; umask 022
    elif [ ! -s /etc/cloudflared/env ]; then
        warn "no tunnel token: the door's secret left the enroll script once it ran; make a new script on the Nodes page"; exit 1
    fi
    # A run again with no new token: the door is up on the token it
    # has, and the session running this may be riding it, so it is left
    # running; restarted, it took the session and this script with it.
    if [ -z "$(door_secret)" ] && [ -f /etc/systemd/system/cloudflared.service ] && systemctl is-active --quiet cloudflared; then
        printf '   already up at %s on its token, left running\n' "$DOOR_HOST"
    else
        [ -n "${SSH_CONNECTION:-}" ] && printf '   the door restarts now: a session connected through it drops (start the script with nohup to let it finish)\n'
        svc_install cloudflared "AerieOS: the door in for SSH (cloudflared)" "${cfbin} --no-autoupdate tunnel run" "EnvironmentFile=/etc/cloudflared/env"
        printf '   up; in Zero Trust the tunnel'"'"'s public hostname %s goes to ssh://localhost:22, and Cloudflare Access decides who reaches it\n' "$DOOR_HOST"
    fi
elif [ "$DOOR" = tailscale ]; then
    say "door: Tailscale, this machine on your tailnet with ssh"
    if ! command -v tailscale >/dev/null 2>&1; then
        door_fetch tailscale
    fi
    if [ -n "$(door_secret)" ]; then
        # The key by its file, which tailscale reads itself: on the command
        # line it is there for every account of the machine to read.
        tailscale up --ssh --auth-key="file:${DOOR_SECRET}" || { warn "tailscale up did not join the tailnet: is the auth key still valid?"; exit 1; }
    else
        tailscale status >/dev/null 2>&1 || { warn "no auth key: the door's secret left the enroll script once it ran; make a new script on the Nodes page"; exit 1; }
    fi
    printf '   up; ssh reaches this machine on the tailnet, and its ACLs decide who\n'
fi

say "docker"
# Docker's own repository rather than the distribution's: the compose plugin
# and a current engine are the entire point of this machine, and Debian's
# docker.io lags both. Which suite: docker_suite, above.

if ! command -v docker >/dev/null 2>&1; then
    docker_install
fi
# Docker's cgroups on OpenRC, mounted by its own service, at boot from now on.
if [ "$INIT" = openrc ] && [ ! -f /sys/fs/cgroup/cgroup.controllers ] && [ -x /etc/init.d/cgroups ]; then
    rc-update add cgroups boot >/dev/null 2>&1 || true
    rc-service cgroups start >/dev/null 2>&1 || warn "OpenRC's cgroups service did not start, so Docker may not start containers here"
fi
command -v docker >/dev/null 2>&1 && svc_enable docker

# --- the stamp ----------------------------------------------------------
# A label on the daemon saying this machine is AerieOS's sandbox.
#
# It is what AerieOS checks before it will talk to a daemon at all, and the
# reason it checks: everything the manager does beyond compose runs a container
# as root on the far side, which is fine on a box whose whole job is being
# wrecked and reset, and is a different act entirely against a NAS, a
# workstation or the server itself. An ssh address only proves somebody typed
# one, and a machine can answer Docker without being this one. So the provisioner
# says so, on the machine, and nothing else can.
#
# Written into daemon.json rather than kept beside it, because `docker info`
# reports it: AerieOS reads the stamp over the connection it already has,
# with no second channel and nothing else on this box to keep in step.
stamp_daemon() {
    local f=/etc/docker/daemon.json label="$PRODUCT_SLUG.sandbox=1" tmp s
    install -d -m 0755 /etc/docker
    # Under any of the table's slugs: the dashboard reads each (devapp.py).
    for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do
        if [ -s "$f" ] && grep -q "\"$s.sandbox=1\"" "$f"; then
            return 1                  # already stamped: nothing to restart for
        fi
    done
    if [ ! -s "$f" ]; then
        printf '{\n  "labels": ["%s"]\n}\n' "$label" > "$f"
        return 0
    fi
    # An existing file is merged rather than replaced: it may carry storage
    # or logging settings this script knows nothing about, and a sandbox that
    # came up with different storage would be a surprising way to find out.
    have_jq || pkg jq >/dev/null 2>&1 || true
    if ! have_jq; then
        warn "/etc/docker/daemon.json exists and jq is not available to merge"
        warn "add \"labels\": [\"${label}\"] to it by hand, then restart docker"
        return 1
    fi
    tmp="$(mktemp)"
    jq --arg l "$label" '.labels = ((.labels // []) - [$l] + [$l])' "$f" > "$tmp" \
        && install -m 0644 "$tmp" "$f"
    rm -f "$tmp"
    return 0
}
have_jq() { command -v jq >/dev/null 2>&1; }

# The fence: everything AerieOS runs here (its containers,
# and the agent with the sessions and jobs it starts) inside one cgroup
# whose memory stops short of the machine's, so a runaway build or app is
# killed inside it and the system itself keeps running. The reserve left
# outside is a tenth of the memory or 2 GB, whichever is more (the 2 GB a
# VM create already keeps for the node). On systemd, a slice named for the
# product; on OpenRC, a cgroup of the same name made at boot; runit has no
# cgroups of its own and is said to be unfenced. Under the slug this machine
# made it with, today's on one that has none (the agent finds it the same way).
FENCE="$PRODUCT_SLUG.slice"
for _s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do
    if [ -e "/etc/systemd/system/$_s.slice" ] || [ -e "/etc/local.d/$_s.slice.start" ] || [ -d "/sys/fs/cgroup/$_s.slice" ]; then
        FENCE="$_s.slice"; break
    fi
done
unset _s
fence_bytes() {
    local kb keep
    kb="$(awk '/^MemTotal:/ {print $2}' /proc/meminfo 2>/dev/null)"
    [ -n "$kb" ] || return 1
    keep=$(( kb / 10 > 2097152 ? kb / 10 : 2097152 ))
    [ "$kb" -gt "$keep" ] || return 1
    printf '%s' $(( (kb - keep) * 1024 ))
}
write_fence() {
    local max
    max="$(fence_bytes)" || { warn "could not read this machine's memory: AerieOS's work is not fenced"; return 1; }
    case "$INIT" in
        systemd)
            cat > "/etc/systemd/system/${FENCE}" <<UNIT
[Unit]
Description=AerieOS: its containers, sessions and jobs, kept short of the whole machine's memory

[Slice]
MemoryAccounting=yes
MemoryMax=${max}
UNIT
            systemctl daemon-reload ;;
        openrc)
            [ -f /sys/fs/cgroup/cgroup.controllers ] || { warn "cgroups v2 is not mounted: AerieOS's work is not fenced"; return 1; }
            install -d -m 0755 /etc/local.d
            cat > "/etc/local.d/${FENCE}.start" <<START
#!/bin/sh
# AerieOS's fence: its containers' cgroup, kept short of the machine.
mkdir -p /sys/fs/cgroup/${FENCE}
echo "+memory +pids" > /sys/fs/cgroup/cgroup.subtree_control 2>/dev/null
echo ${max} > /sys/fs/cgroup/${FENCE}/memory.max
echo "+memory +pids" > /sys/fs/cgroup/${FENCE}/cgroup.subtree_control 2>/dev/null
exit 0
START
            chmod 0755 "/etc/local.d/${FENCE}.start"
            rc-update add local default >/dev/null 2>&1 || true
            "/etc/local.d/${FENCE}.start"
            # The agent's own cgroup, held to the same number by OpenRC.
            install -d -m 0755 /etc/conf.d
            printf 'rc_cgroup_settings="memory.max %s"\n' "$max" > /etc/conf.d/aerieos-agent ;;
        *)
            warn "${INIT} has no cgroups of its own: AerieOS's work is not fenced from the system's memory here"
            return 1 ;;
    esac
    say "AerieOS's work is fenced at $(( max >> 30 )) GB of memory"
}
# Docker puts its containers in the fence: by the slice's name where it
# drives cgroups through systemd, by its path where it writes them itself.
# Merged into daemon.json as the label is; a container made before this
# keeps its cgroup until it is next recreated (a rebuild).
fence_daemon() {
    local f=/etc/docker/daemon.json parent tmp
    case "$INIT" in systemd) parent="$FENCE" ;; openrc) parent="/$FENCE" ;; *) return 1 ;; esac
    [ -s "$f" ] && grep -q "\"cgroup-parent\": *\"$parent\"" "$f" && return 1
    have_jq || pkg jq >/dev/null 2>&1 || true
    have_jq || { warn "jq is not available to add cgroup-parent to $f: containers are not fenced"; return 1; }
    tmp="$(mktemp)"
    { if [ -s "$f" ]; then cat "$f"; else echo '{}'; fi; } | jq --arg p "$parent" '."cgroup-parent" = $p' > "$tmp" \
        && install -m 0644 "$tmp" "$f"
    rm -f "$tmp"
}

fenced=""
write_fence && fenced=1
stamped=""
if [ "$BESIDE_CONTROLLER" = 1 ]; then
    # The controller's own machine is not a box to be wrecked, and the
    # manager's root-on-the-far-side actions are not for it: the
    # fence, yes; the sandbox's label, no.
    printf '   not stamped as a sandbox: the controller is on this machine\n'
elif stamp_daemon; then
    stamped=1
fi
if [ -n "$fenced" ] && fence_daemon; then stamped=1; fi
if [ -n "$stamped" ]; then
    # Only when it moved: a restart bounces every container on this machine,
    # and doing that on a re-run that changed nothing would be rude.
    svc_restart docker || warn "docker did not restart; restart it by hand so its settings are read"
    if [ "$BESIDE_CONTROLLER" = 1 ]; then say "this daemon's containers are fenced"
    else say "stamped this daemon as AerieOS's sandbox"; fi
fi

# The journal kept across boots: a fresh VPS keeps it in memory only,
# so after a crash `aerie logs --node NAME --crash` met "No journal boot entry
# found for the specified boot (-1)" on a hosting node. A drop-in rather
# than an edit of journald.conf, so the distribution's own file is left as it
# was; journald restarted only when the drop-in is new.
keep_journal() {
    local f
    product_found /etc/systemd/journald.conf.d '50-{slug}.conf'; f="$REPLY"
    command -v journalctl >/dev/null 2>&1 || return 1
    # The same bytes as the agent's JOURNAL_DROPIN (configplane.py), and at
    # most 1G of journal: an older drop-in without the ceiling is replaced.
    local want='# Written by AerieOS (R185): keep the journal across boots, and at most 1G of it.
[Journal]
Storage=persistent
SystemMaxUse=1G'
    [ -f "$f" ] && [ "$(cat "$f")" = "$want" ] && return 1
    install -d -m 0755 /etc/systemd/journald.conf.d /var/log/journal
    printf '%s\n' "$want" > "$f"
    command -v systemd-tmpfiles >/dev/null 2>&1 && systemd-tmpfiles --create --prefix /var/log/journal >/dev/null 2>&1
    return 0
}
if keep_journal; then
    systemctl restart systemd-journald >/dev/null 2>&1 || warn "journald did not restart; the journal is kept from the next boot"
    say "the system journal is kept across boots from now"
fi

# One implementation of "let this account in", used for both. The validation
# is the point: a key that does not parse leaves a VM nothing can ssh into,
# found from the console after the fact.
authorize() {
    local who="$1" key="$2" home
    case "$key" in
        *"-----BEGIN"*)
            echo "that is a PRIVATE key. It wants the .pub half; the private" >&2
            echo "one stays where it was made and this machine never holds it." >&2
            exit 1 ;;
    esac
    printf '%s\n' "$key" | ssh-keygen -l -f - >/dev/null 2>&1 || {
        echo "a key for ${who} does not parse as a public key. It is one line," >&2
        echo "starting ssh-ed25519 or ssh-rsa, from the .pub file." >&2
        exit 1
    }
    home="$(getent passwd "$who" | cut -d: -f6)"
    # Root writes here, in a home the account writes: a link in its place
    # would take root's append and chown wherever it points.
    if [ -L "$home/.ssh" ] || [ -L "$home/.ssh/authorized_keys" ]; then
        echo "${home}/.ssh or its authorized_keys is a symbolic link: the key is not added; make them plain and run this again" >&2
        exit 1
    fi
    install -d -m 0700 -o "$who" -g "$who" "$home/.ssh"
    touch "$home/.ssh/authorized_keys"
    grep -qxF "$key" "$home/.ssh/authorized_keys" \
        || echo "$key" >> "$home/.ssh/authorized_keys"
    chown -h "$who:$who" "$home/.ssh/authorized_keys"
    chmod 0600 "$home/.ssh/authorized_keys"
}

say "user ${USER_NAME}"
# An account here before AerieOS is somebody's own: noted, so Uninstall
# leaves it and its home where it found them.
KEPT_ACCOUNTS=/etc/aerieos/kept-accounts
keep_account() {
    install -d -m 0755 /etc/aerieos
    grep -qx "$1" "$KEPT_ACCOUNTS" 2>/dev/null || echo "$1" >> "$KEPT_ACCOUNTS"
}
# ...and each one this script makes, the moment it makes it: what Uninstall
# deletes is this list, never a name it guessed.
MADE_ACCOUNTS=/etc/aerieos/made-accounts
made_account() {
    install -d -m 0755 /etc/aerieos
    grep -qx "$1" "$MADE_ACCOUNTS" 2>/dev/null || echo "$1" >> "$MADE_ACCOUNTS"
}
# Never one that is already here and not AerieOS's: an account is
# somebody's, and taking it over (or deleting it at Uninstall) is never
# ours to do, whatever it is called. A machine already enrolled has made its
# own, which a run again keeps using.
if id -u "$USER_NAME" >/dev/null 2>&1; then
    if [ ! -f /etc/aerieos/node.json ]; then
        keep_account "$USER_NAME"
        warn "${USER_NAME} is already an account on this machine, and not one AerieOS made: run again with --user NAME, a name that is not taken (bbjobs, say)"; exit 1
    fi
else
    useradd -m -s /bin/bash "$USER_NAME"
    made_account "$USER_NAME"
fi
if [ "$BESIDE_CONTROLLER" = 1 ]; then
    # Docker is root on this machine, and root here holds the controller's
    # state: the job account stays out, as the session account does
    # everywhere (the wall). Taken out if a run before put it in.
    if id -nG "$USER_NAME" | tr ' ' '\n' | grep -qx docker; then
        gpasswd -d "$USER_NAME" docker >/dev/null 2>&1 || true
    fi
    printf '   %s is in no docker group: the controller is on this machine\n' "$USER_NAME"
else
    usermod -aG docker "$USER_NAME"
fi
# ...and kvm, where the host exposes it. Without this the Android emulator on
# this node runs with no hardware acceleration and is unusably slow, measured
# on bb-sandbox, where /dev/kvm is present and root:kvm 0660, and a job as the
# enrolled account got EACCES opening it. `aerie emu start` warns and carries on,
# so the symptom is a boot that never finishes rather than an error naming the
# group. Absent on a host without KVM, which is why it is conditional.
getent group kvm >/dev/null 2>&1 && usermod -aG kvm "$USER_NAME"
if [ -n "$SSH_KEY" ]; then
    # Checked before it is installed, because both ways this goes wrong are
    # expensive and neither says anything at the time. A key that does not
    # parse leaves a VM nothing can ssh into, found from the console after
    # provisioning has finished and you have walked away. And a PRIVATE key
    # pasted here is a secret written onto the machine whose whole premise is
    # that it holds nothing: authorized_keys wants the .pub half, and the
    # private one never leaves AerieOS's shielded agent.
    authorize "$USER_NAME" "$SSH_KEY"
fi

# WHO ADMINISTERS THIS MACHINE, which is never the account a session reaches.
# bb runs Docker and answers ssh and has no sudo; bb-sandbox runs as root and
# for nobody else. So the mounts, which share holds appdata, and what this VM
# is called on the network are decisions made by somebody with root at a
# console, not side effects available to whatever is building a container this
# afternoon.
#
# BE CLEAR ABOUT WHAT THIS DOES NOT DO. bb is in the docker group, and the
# docker group is root on this machine to anyone who wants it: one
# `docker run -v /:/host --privileged` and the separation is over. That is not
# a hole to plug, it is the whole point of the VM: it exists to be wrecked, and
# AerieOS needs the daemon to do its job. What the split buys is that the
# machine's OWN configuration is not one command away from a session that
# wandered: the fstab that decides what this machine mounts, and read-only,
# needs root, which neither account here has.
#
# NO ADMINISTRATOR ACCOUNT IS MADE, and none is needed: the agent runs as
# root under systemd and drops to --user for every job, bb-sandbox refuses to
# run as anyone but root whoever invokes it, and the controller never names
# an administrator. Whatever account already has root here (yours, a cloud
# image's ubuntu or ec2-user, or root itself) administers this machine,
# which is the operator's business and not this script's. What is enforced
# below: the DOCKER account has no sudo, and the SESSION account is in
# neither docker nor sudo.

# --- the session account (roadmap #24) ------------------------------------
# The second account, and the one the design turns on: a Claude session on
# this node's projects runs HERE, as this account, in a tmux a terminal of
# the agent's screen relay starts, with this machine's toolchains and its synced copy of the
# projects. Not bb, on purpose: bb is in the docker group, which is
# root on any machine running a daemon, and a session is exactly the thing
# to keep away from that. So: no docker, no sudo, kvm
# for the emulator, a home of its own for the Claude login and the
# transcripts, and the same uid:gid the controller writes the share as.
# The default name is somebody's own account on some machines (a cloud
# image's, and a VM AerieOS itself makes signs its person in as builder).
# Taking it over is never ours to do, and leaving the node with no session
# account because nobody named another made a node that enrolled, read as
# healthy and could run no coding agent. So where the name was not asked
# for, the next free one is taken and said; a name asked for with
# --session-user is still refused below, since a person chose it.
SESSION_WAS=""
if [ "$SESSION_GIVEN" != 1 ] && [ -n "$SESSION_NAME" ] && [ "$SESSION_NAME" != none ] && [ "$SESSION_NAME" != "$USER_NAME" ] \
        && id -u "$SESSION_NAME" >/dev/null 2>&1 && [ ! -f /etc/aerieos/node.json ]; then
    keep_account "$SESSION_NAME"
    SESSION_WAS="$SESSION_NAME"
    SESSION_NAME="bbsession"; session_n=2
    while id -u "$SESSION_NAME" >/dev/null 2>&1 || [ "$SESSION_NAME" = "$USER_NAME" ]; do
        SESSION_NAME="bbsession${session_n}"; session_n=$((session_n + 1))
    done
fi
say "session account ${SESSION_NAME}"
[ -z "$SESSION_WAS" ] || printf '   %s is already an account on this machine, and not one AerieOS made: sessions here run as %s\n' "$SESSION_WAS" "$SESSION_NAME"
if [ "$SESSION_NAME" = none ] || [ -z "$SESSION_NAME" ]; then
    printf '   none asked for; this node runs jobs and no sessions\n'
    SESSION_NAME=""
elif [ "$SESSION_NAME" = "$USER_NAME" ]; then
    warn "--session-user ${SESSION_NAME} is the docker account: a session must not be it"
    printf '   pick a different --session-user, or none\n'
    SESSION_NAME=""
elif id -u "$SESSION_NAME" >/dev/null 2>&1 && [ ! -f /etc/aerieos/node.json ]; then
    # Already an account here, and not one AerieOS made: somebody's, and
    # maybe one that can sudo, which a session never may (a cloud image's own
    # account). Left as it is; sessions wait for another name.
    keep_account "$SESSION_NAME"
    warn "${SESSION_NAME} is already an account on this machine, and not one AerieOS made"
    printf '   run again with --session-user NAME, a name that is not taken (bbsession, say), or none\n'
    SESSION_NAME=""
else
    if id -u "$SESSION_NAME" >/dev/null 2>&1; then
        :
    else
        getent group "$SESSION_GID" >/dev/null 2>&1 \
            || groupadd -g "$SESSION_GID" "$SESSION_NAME" 2>/dev/null \
            || groupadd -g "$SESSION_GID" "bbusers"
        if getent passwd "$SESSION_UID" >/dev/null 2>&1; then
            # The uid is somebody else's here. The account is still made
            # (a node without sessions is worse), but every file it saves on
            # the share will be owned by whatever uid it got, and that is
            # worth a line at provision time rather than a surprise later.
            warn "uid ${SESSION_UID} is already $(getent passwd "$SESSION_UID" | cut -d: -f1) on this machine"
            printf '   %s is made with the next free uid; files it saves for the controller\n' "$SESSION_NAME"
            printf '   will be owned by that uid rather than the controller'"'"'s %s\n' "$SESSION_UID"
            useradd -m -g "$SESSION_GID" -s /bin/bash "$SESSION_NAME"
        else
            # Below the distribution's range for people on purpose: the uid
            # is the controller's, so a file this account saves on the share
            # is owned as one saved from the controller is. useradd says so
            # in a warning that reads as a fault; the reason goes first.
            printf '   %s takes uid %s, the controller'"'"'s, so files on the shares match\n' "$SESSION_NAME" "$SESSION_UID"
            useradd -m -u "$SESSION_UID" -g "$SESSION_GID" -s /bin/bash "$SESSION_NAME" 2>/dev/null \
                || useradd -m -u "$SESSION_UID" -g "$SESSION_GID" -s /bin/bash "$SESSION_NAME"
        fi
        made_account "$SESSION_NAME"
    fi
    getent group kvm >/dev/null 2>&1 && usermod -aG kvm "$SESSION_NAME"
    # Belt and braces: an account that was in docker before this ran is
    # taken out, because being out is the whole reason it exists.
    if id -nG "$SESSION_NAME" | tr ' ' '\n' | grep -qx docker; then
        gpasswd -d "$SESSION_NAME" docker >/dev/null 2>&1 || true
        printf '   %s taken out of the docker group\n' "$SESSION_NAME"
    fi
    [ -n "$SSH_KEY" ] && authorize "$SESSION_NAME" "$SSH_KEY"
    # What a session needs on the box: tmux keeps it alive across a dropped
    # browser, and jq and git are what bb-tty and bb reach for, all from the
    # distribution. The terminal itself is the agent's: its screen relay
    # opens a pty for each one, so nothing else is installed for it.
    # shellcheck disable=SC2046
    pkg $(pkg_names session) >/dev/null 2>&1 \
        || warn "tmux, jq or git did not install; sessions will not start until they do"
    # A display for aerie capture reel: not fatal, since a node without one still
    # builds and tests; aerie capture reel --display says what is missing.
    # shellcheck disable=SC2046
    pkg $(pkg_names reel) >/dev/null 2>&1 \
        || warn "Xvfb, xdotool or xdpyinfo did not install; aerie capture reel --display needs them"
    # Claude Code is not installed here: the Library does it on
    # purpose, so whoever enrolls a node sees what is put on it, and a
    # session refuses to start until it is there.
    # A login shell as this account gets what a dashboard session gets: the
    # role, the controller's address, and bb from the bundle the agent keeps
    # current under the toolchain store. That is what makes proving the node
    # by hand (ssh in, run bb-tty, run aerie roadmap) the same path the
    # dashboard takes, rather than a second one.
    # A login shell reads the file, so each value goes into it as one word in
    # single quotes, and only in its plain shape: an address that is
    # http(s)://host[:port] alone, a store's path of letters, digits and
    # . _ / + @ - with no .. part. One of another shape is left out.
    prof_ctl="${CONTROLLER%/}"; prof_store="$STORE_TOOLCHAINS"
    [[ "$prof_ctl" =~ ^https?://(\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9][A-Za-z0-9.-]*)(:[0-9]{1,5})?$ ]] || prof_ctl=""
    [[ "$prof_store" =~ ^/[A-Za-z0-9._/+@-]+$ && "/$prof_store/" != */../* ]] || prof_store=""
    if [[ "$SESSION_NAME" =~ ^[A-Za-z_][A-Za-z0-9_.-]*$ ]]; then
        # shellcheck disable=SC2016
        {
            printf '%s\n' "# Written by AerieOS's provision-linux.sh. A session on this node, at a console." \
                'case "$(id -un)" in' "    ${SESSION_NAME})" \
                "        export ${PRODUCT_PREFIX}_ROLE=node$(printf ' %s_ROLE=node' $PRODUCT_EARLIER_PREFIXES) WORKSPACE=/workspace" \
                '        export AERIE_NODE="$(hostname)"'
            [ -z "$prof_ctl" ] || printf "        export AERIE_CONTROLLER='%s'\n" "$prof_ctl"
            [ -z "$prof_ctl" ] || [ -z "$CTL_KEY" ] || printf "        export AERIE_CONTROLLER_PIN='%s'\n" "$CTL_KEY"
            [ -z "$prof_store" ] || printf '        [ -d '\''%s/.bb/current/scripts'\'' ] \\\n            && PATH='\''%s/.bb/current/scripts'\'':"$PATH"\n' "$prof_store" "$prof_store"
            printf '%s\n' '        PATH="$HOME/.local/bin:$PATH"' '        ;;' 'esac'
        } > "$SESSION_PROFILE"
    fi
fi

say "bb-sandbox"
# The tool that configures this machine after today: mounts, which one holds
# container appdata, and the path mapping for this machine's row. Installed here and
# then USED below, so the fstab logic has one implementation rather than a copy
# in each entry point; its comments were paid for one silent failure at a time
# and are not worth writing twice.
#
# Embedded rather than fetched: provision-linux.sh is one file you curl onto a fresh
# VM, and a second download is a second thing that can be unreachable at the
# moment you are standing in front of a machine with no shares.
#
# Root-only, and deliberately not reachable from AerieOS. The point of this
# VM is that a session can build and destroy containers without touching
# anything that matters, and a path from the container into the VM's own
# configuration would hand back exactly what the arrangement buys.
# Written to a temp file and installed from it, rather than
# `install /dev/stdin` reading the heredoc directly. That form depends on
# /dev/stdin being openable BY PATH, and whether it is depends on what bash
# did with the here-document: a pipe reopens fine, a temp file that bash
# unlinked does not, and opening it then fails with exactly the message this
# produced on a real VM: "install: No such file or directory", naming
# nothing. Which of the two bash picks is a size and version question, so the
# form worked everywhere it was tried and failed on the machine it was for.
# cat reads the descriptor it was given and asks no such question.
BBSANDBOX_TMP="$(mktemp)"
cat > "$BBSANDBOX_TMP" <<'BBSANDBOX'
#!/usr/bin/env bash
#
# bb-sandbox: configure this Docker sandbox after it has been provisioned.
#
# Installed by provision-linux.sh, which also uses it for its own mounts: this is the
# only copy of the fstab logic, so the wizard and the first run cannot drift.
#
# Root, on this machine. Run by a person at the console, and (since phase 5
# of docs/nodes.md) by the node agent, which applies the Nodes tab's desired
# mounts and stores through these same verbs as audited `system` jobs, so the
# GUI and this menu can never disagree about what the machine is configured
# to be. `sdk` is the exception to all of that: it reads the toolchain store
# through the controller's own bb and needs no privilege. Still deliberately NOT reachable by a session: the agent is offered
# system jobs only because it enrolled as a sandbox, and `list --json` is the
# whole of what it reads back. The docker account cannot run this at all.
# `gpu` installs the NVIDIA driver and a headless X server on the card, so
# an emulator here renders on it; `gpu-display` is that server's unit.
set -euo pipefail

# The product's words, as its table has them (scripts/lib/names): this tool
# is written onto a machine as one file, so it carries them as the script
# around it does, in a block tools/names-carry.py writes.
# >>> the product's words, written from scripts/lib/names by tools/names-carry.py: edit the table, never this block
# shellcheck disable=SC2034  # the table's words, whole, whether this script reads each or not
{
PRODUCT_SLUG=aerieos
PRODUCT_ORIGIN=builderbot
PRODUCT_EARLIER_SLUGS="builderbot"
PRODUCT_PREFIX=AERIE
PRODUCT_EARLIER_PREFIXES="BUILDERBOT BB AERIEOS"
PRODUCT_RENAMED_VARIABLES="AERIEOS_SLOT=OS_SLOT AERIEOS_TAG=RELEASE_TAG AERIEOS_TREE=RELEASE_TREE BB_AERIEOS_SLOT=OS_SLOT_TOOL BUILDERBOT_NODE=NODE_ID BUILDERBOT_OS_RELEASE=ETC_OS_RELEASE BUILDERBOT_PROJECT=JOB_PROJECT BUILDERBOT_RUN_DIR=SDK_RUN_DIR BUILDERBOT_WORKSPACE=JOB_WORKSPACE"
PRODUCT_HANDED_VARIABLES="BUILDERBOT_ROLE BUILDERBOT_NODE BUILDERBOT_JOB BUILDERBOT_WORKSPACE BUILDERBOT_PROJECT BUILDERBOT_CACHE BB_TOKEN BB_PROJECT BB_CONTROLLER BB_CONTROLLER_PIN BB_NODE BB_ACCOUNT_UID BB_ACCOUNT_NAME BB_TREE BB_AGENT BB_SLOT BB_LIB BB_BUILD_REV BB_BUILD_AT BB_BUILD_VERSION BB_BUILD_TAG BB_DOCKER_GID BB_DEV_DATA BB_DEV_DATA_DIR"
}
# shellcheck disable=SC2329  # the readers, whole, whether this script calls each or not
{
# product_found DIR PATTERN: DIR/PATTERN with {slug} as the slug this machine
# has it under, today's where it has none. The answer is in REPLY.
product_found() {
    local s p first=""
    for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do
        p="$1/${2//\{slug\}/$s}"
        [ -n "$first" ] || first="$p"
        if [ -e "$p" ] || [ -L "$p" ]; then REPLY="$p"; return 0; fi
    done
    REPLY="$first"
}
# product_unit WORD: the name of the unit SLUG-WORD this machine has
# (systemd, OpenRC or runit), today's where it has none. In REPLY.
product_unit() {
    local s
    for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do
        if [ -e "/etc/systemd/system/$s-$1.service" ] || [ -e "/etc/init.d/$s-$1" ] \
           || [ -e "/etc/local.d/$s-$1.start" ] || [ -d "/etc/sv/$s-$1" ]; then REPLY="$s-$1"; return 0; fi
    done
    REPLY="$PRODUCT_SLUG-$1"
}
# nft_named FILE WORD: an nftables file written with NFT_TABLE and a line
# NFT_GONE in it, given its table's name (today's slug and WORD), with each
# name the table had before taken out first, so a machine set up before is
# left with one table and not two.
nft_named() {
    local tmp
    tmp="$(mktemp)"
    awk -v slug="$PRODUCT_SLUG" -v earlier="$PRODUCT_EARLIER_SLUGS" -v w="$2" '
        $0 == "NFT_GONE" { n = split(earlier, e, " "); for (i = 1; i <= n; i++) printf "table inet %s_%s\ndelete table inet %s_%s\n", e[i], w, e[i], w; next }
        { gsub(/NFT_TABLE/, slug "_" w); print }' "$1" > "$tmp" && cat "$tmp" > "$1"
    rm -f "$tmp"
}
}
# <<< the end of the product's words

# AerieOS's own names, made to answer on a machine that still has the
# folders under a name before: a link for each, added, nothing moved (the
# Enroll script is what makes them the folders themselves).
for pair in $(for s in $PRODUCT_EARLIER_SLUGS; do printf '%s ' "/etc/$PRODUCT_SLUG:/etc/$s" "/var/lib/$PRODUCT_SLUG:/var/lib/$s"; done); do
    new="${pair%%:*}" old="${pair##*:}"
    if [ "$(id -u)" = 0 ] && [ -d "$old" ] && [ ! -L "$old" ] && [ ! -e "$new" ] && [ ! -L "$new" ]; then
        ln -s "$old" "$new" 2>/dev/null || true
    fi
done

CONF=/etc/bb-sandbox.conf
# shellcheck source=/dev/null
[ -f "$CONF" ] && . "$CONF"
APPDATA="${APPDATA:-}"
# The account jobs run as, recorded by provision-linux.sh because this is
# the one thing here it knows and the tool cannot work out. `logname` was the
# guess before, and it answers with whoever ran sudo: a different name the
# moment the operator administers this box from an account of their own, and
# an empty one where there is no controlling terminal at all.
DOCKER_USER="${DOCKER_USER:-bb}"

say()  { printf '\n== %s\n' "$*"; }
warn() { printf '\n!! %s\n' "$*" >&2; }
die()  { warn "$*"; exit 1; }
# Everything here writes to the machine (fstab, netplan, /etc) except `sdk`,
# which only reads the toolchain store and needs no privilege to do it.
case "${1-}" in
    sdk) ;;
    *) [ "$(id -u)" -eq 0 ] || die "run this as root: sudo bb-sandbox" ;;
esac

# Every mount this tool manages, by mountpoint. Read from fstab rather than
# kept in a list of our own: fstab is what the machine actually boots from, and
# a second list would be a claim about it rather than a reading of it. Which
# means the type list has to hold every type a share is really mounted with,
# not only the two this tool writes: a share mounted by hand with nfs4 is
# invisible to a filter that knows only nfs, and `settings` then lists
# this machine's mounts with it missing.
ours() {
    awk '$1 !~ /^#/ && $3 ~ /^(virtiofs|9p|nfs|nfs4|cifs)$/ {print $2}' \
        /etc/fstab 2>/dev/null | sort -u
}

# The fstab line for a mountpoint, as "N:the whole line", or empty if there
# is none. On field TWO, and skipping comments, because every caller below either
# rewrites or deletes what this finds: matching ` $path ` anywhere on the line
# also hits a comment that mentions the path, and `# /workspace comes from the
# NAS` has it in field two of a line that is not a mount. Measured: add-nfs
# against exactly that comment overwrote the comment and left fstab with TWO
# entries for /workspace, and remove deleted the comment along with the mount.
fstab_line() {
    awk -v p="$1" '$1 !~ /^#/ && $2 == p {print NR": "$0; exit}' \
        /etc/fstab 2>/dev/null || true
}

# --- the stores, read from the file the AGENT writes ---------------------
#
# One invariant, enforced from both ends: a store's path and the mount it
# sits on must agree. The agent holds the other end: it refuses to POINT a
# store at a share that is configured and not mounted, because mkdir would
# make an ordinary directory there and everything would land on this
# machine's own disk looking healthy. This end is the same failure reached
# from the console: unmounting a share a store is inside.
#
# The anti-drift is structural rather than a matching rule: there is ONE
# list of where the stores are (the agent's node.json), and this reads it
# rather than keeping a copy. A store repointed from the dashboard is
# visible here on the next command, with nothing to keep in step.
NODE_JSON=/etc/aerieos/node.json
stores_under() {
    [ -r "$NODE_JSON" ] || return 0
    python3 - "$NODE_JSON" "$1" <<'PY' 2>/dev/null || true
import json, sys
try:
    stores = json.load(open(sys.argv[1])).get("stores") or {}
except Exception:
    raise SystemExit(0) from None
under = sys.argv[2].rstrip("/")
for role, where in sorted(stores.items()):
    w = str(where or "").rstrip("/")
    if under and (w == under or w.startswith(under + "/")):
        print(f"{role} ({where})")
PY
}

# --- the one copy of the fstab logic ------------------------------------
add_fstab() {
    local line="$1" path="$2" hit lineno old tmp
    # A mountpoint whose export has gone away answers every syscall with
    # ESTALE, including the stat that `mkdir -p` begins with.
    if ! mkdir -p "$path" 2>/dev/null; then
        if findmnt -rno TARGET -- "$path" >/dev/null 2>&1; then
            warn "$path is mounted but unreadable: a stale handle, left by a share that moved or stopped being exported."
            printf '   Clear it and try again:\n     umount -l %s\n' "$path"
        else
            warn "could not create the mountpoint $path"
        fi
        return 1
    fi
    # Matched on the MOUNTPOINT and then compared in full, so re-adding one
    # whose SOURCE has changed rewrites it rather than silently doing nothing.
    hit="$(fstab_line "$path")"
    if [ -z "$hit" ]; then
        echo "$line" >> /etc/fstab
        return 0
    fi
    lineno="${hit%%:*}"
    # `#*: ` with the space, because fstab_line emits "N: LINE". Stripping only
    # "*:" left a leading space on every comparison, so an unchanged entry
    # never matched and was rewritten on every run, and "it was" printed
    # nothing, the first word of " x y" being empty.
    old="${hit#*: }"
    [ "$old" = "$line" ] && return 0
    # Only a share's line is rewritten: one of the machine's own disks
    # (/, /home, /boot) at that path would stop mounting at boot.
    ours | grep -qxF -- "$path" || { warn "$path is one of this machine's own mounts, not a share: it is not replaced"; return 1; }
    tmp="$(mktemp)"
    awk -v n="$lineno" -v repl="$line" 'NR==n {print repl; next} {print}' \
        /etc/fstab > "$tmp"
    # cat rather than mv, so /etc/fstab keeps its own inode and permissions.
    cat "$tmp" > /etc/fstab
    rm -f "$tmp"
    # Say which half moved. A changed SOURCE is the one worth staring at (it
    # means this mountpoint now points somewhere else), and reporting an
    # options-only edit in the same words made `readonly` read as if it had
    # repointed the share.
    if [ "${old%% *}" != "${line%% *}" ]; then
        say "fstab: $path now comes from ${line%% *}"
        printf '   it was %s\n' "${old%% *}"
    else
        say "fstab: $path options are now $(awk '{print $4}' <<<"$line")"
        printf '   they were %s\n' "$(awk '{print $4}' <<<"$old")"
    fi
    # fstab changed under systemd, which caches it. Without this every later
    # mount prints "your fstab has been modified... use systemctl daemon-reload".
    have systemctl && systemctl daemon-reload 2>/dev/null || true
}

# mount_one PATH: mount it and say plainly whether it worked.
#
# `nofail` is right at boot and wrong here: it means a share that cannot mount
# does so quietly and `mount -a` still succeeds. So the SOURCE is checked, not
# merely that something is mounted: `mount -a` skips a busy mountpoint, so a
# path whose entry was just rewritten stays on the old share and looks fine.
mount_one() {
    local path="$1" want got held n
    want="$(fstab_line "$path")"; want="${want#*: }"; want="${want%% *}"
    # ONLY WHEN NOTHING IS THERE. `mount /path` does not refuse a path that
    # already has something on it (for NFS it stacks another mount on top),
    # so the unconditional `mount` this used to open with added a layer every
    # time storage was applied. Two applies were enough: findmnt then printed
    # two sources, the equality test below failed on a healthy mount, and the
    # job reported a mismatch between a source and itself.
    # This path only. `mount -a` mounted every entry in fstab, so one export
    # the server refuses printed its refusal on every check of every OTHER
    # mount: three copies of one unrelated failure, above the answers.
    # findmnt exits 1 for a path that is not mounted, and under pipefail
    # that ended this function on its first line for every FIRST mount,
    # silently, before mount ran: a fresh node's Storage apply always
    # "failed" and the mounts came up later through fstab (found on the
    # second onboarding walk, 16 Sep). Its exit is not an answer here; its
    # line count is.
    n="$({ findmnt -rno SOURCE -- "$path" 2>/dev/null || true; } | wc -l)"
    # mount's own words are kept for the refusal below: swallowed, a mount
    # the server would not allow this host read the same as a client that
    # was not there, and a RedHat node's first Storage apply said only
    # that nothing mounted.
    said=""
    if [ "$n" -eq 0 ]; then
        said="$(mount "$path" 2>&1 >/dev/null || true)"
        n="$({ findmnt -rno SOURCE -- "$path" 2>/dev/null || true; } | wc -l)"
    fi
    # One line PER mount at this path. The last is the one on top, and the
    # only one anything opening a file there actually reaches.
    got="$(findmnt -rno SOURCE -- "$path" 2>/dev/null | tail -1 || true)"
    if [ "$n" -gt 1 ]; then
        warn "$path is mounted ${n} times, stacked; only the top one is visible."
        printf '   Take the layers off, and this will put it back:\n'
        printf '     while mountpoint -q %s; do umount -l %s; done; mount %s\n' \
            "$path" "$path" "$path"
        return 1
    fi
    if [ -n "$got" ] && [ "$got" = "$want" ]; then
        say "$path is mounted from $got"
        return 0
    fi
    if [ -n "$got" ]; then
        warn "$path is mounted from $got, but fstab now says $want."
        printf '   It was already mounted, so mount -a left it alone:\n'
        printf '     umount -l %s && mount -a\n' "$path"
        return 1
    fi
    warn "$path did NOT mount, and nofail means nothing said so."
    [ -n "$said" ] && printf '   mount said: %s\n' "$(printf '%s' "$said" | tail -3 | tr '\n' ' ')"
    held="$(stores_under "$path")"
    [ -n "$held" ] && printf '   %s sits inside it, so that store is on the root disk until it mounts.\n' \
        "$(printf '%s' "$held" | tr '\n' ' ')"
    printf '   On a NAS host an export is a SHARE (/mnt/user/<share>), never a\n'
    printf '   pool path like /mnt/cache/<share>, which is right for a bind\n'
    printf '   mount and is not exported. Check it allows this host:\n'
    printf '     showmount -e <server>\n'
    return 1
}

# --- commands -----------------------------------------------------------
cmd_add_share() {
    local spec="${1:?usage: bb-sandbox add-share TAG:PATH[:ro]}" tag path opts=defaults
    # `:ro` mounts it read-only: a share containers only read from.
    case "$spec" in *:ro) opts=defaults,ro; spec="${spec%:ro}" ;; esac
    tag="${spec%%:*}"; path="${spec#*:}"
    [ "$tag" != "$spec" ] || die "add-share wants TAG:PATH, got '$spec'"
    case "$path" in /*) ;; *) die "the mountpoint must be absolute, got '$path'" ;; esac
    case "${path%/}" in /workspace|/workspace/*)
        die "/workspace holds this node's synced copy of its spaces; nothing is mounted there" ;; esac
    add_fstab "$tag $path virtiofs $opts,nofail 0 0" "$path" && mount_one "$path"
}

# This machine's own address, for the settings line. hostname -I is a GNU
# extension busybox lacks; the route table is the fallback, and neither
# failing is an error: an offline box prints a placeholder.
my_ip() {
    hostname -I 2>/dev/null | awk '{print $1}' | grep . \
        || ip -4 route get 1.1.1.1 2>/dev/null | awk '{for (i=1;i<=NF;i++) if ($i=="src") print $(i+1)}' | head -1 \
        || true
}

cmd_add_nfs() {
    local spec="${1:?usage: bb-sandbox add-nfs HOST:EXPORT:PATH[:ro]}" host rest exp path opts=defaults
    case "$spec" in *:ro) opts=defaults,ro; spec="${spec%:ro}" ;; esac
    # An IPv6 server is written in brackets, as mount.nfs takes it, and its
    # own colons are not the fields': [2001:db8::1]:/export:/mnt/x.
    case "$spec" in
        \[*\]:*) host="${spec%%\]*}]"; rest="${spec#*\]:}" ;;
        *)       host="${spec%%:*}"; rest="${spec#*:}" ;;
    esac
    exp="${rest%%:*}"; path="${rest#*:}"
    # Three fields, and getting two produces nonsense rather than an error:
    # the export and the mountpoint both come out as the export.
    case "$rest" in *:*) ;; *) die "add-nfs wants HOST:EXPORT:PATH; '$spec' has no mountpoint" ;; esac
    case "$path" in /*) ;; *) die "the mountpoint must be absolute, got '$path'" ;; esac
    case "${path%/}" in /workspace|/workspace/*)
        die "/workspace holds this node's synced copy of its spaces; nothing is mounted there" ;; esac
    add_fstab "$host:$exp $path nfs $opts,nofail,_netdev 0 0" "$path" && mount_one "$path"
}

# readonly PATH [on|off]: flip an existing mount between ro and rw.
#
# The :ro suffix on add-share/add-nfs decides it when a mount is made; this
# decides it afterwards, which is what somebody actually has, and without it
# the only way to make a share read-only was to retype its whole spec.
cmd_readonly() {
    local path="${1:?usage: bb-sandbox readonly PATH [on|off]}" want="${2:-on}"
    local hit line src mp fstype opts dump pass o new_opts=""
    ours | grep -qxF -- "$path" || die "$path is not a share this machine mounts (bb-sandbox list says which are)"
    hit="$(fstab_line "$path")"
    [ -n "$hit" ] || die "$path is not one of this machine's mounts"
    line="${hit#*:}"
    # shellcheck disable=SC2034  # mp is the field being skipped over
    read -r src mp fstype opts dump pass <<<"$line"
    # Drop whichever of ro/rw is in there and put back the one asked for, so
    # this is idempotent and cannot end up with both.
    while IFS= read -r o; do
        [ -n "$o" ] || continue
        case "$o" in ro|rw) continue ;; esac
        new_opts="${new_opts:+$new_opts,}$o"
    done < <(printf '%s\n' "${opts//,/$'\n'}")
    case "$want" in
        on)  new_opts="${new_opts:+$new_opts,}ro" ;;
        off) new_opts="${new_opts:+$new_opts,}rw" ;;
        *)   die "readonly wants on or off, got '$want'" ;;
    esac
    add_fstab "$src $path $fstype $new_opts ${dump:-0} ${pass:-0}" "$path"
    # remount first, and a full cycle only if the kernel will not take it: a
    # busy mountpoint refuses umount, and refusing to change is better than
    # leaving the share unmounted because something had a file open.
    mount -o "remount,$want" "$path" 2>/dev/null \
        || mount -o remount "$path" 2>/dev/null \
        || { umount "$path" 2>/dev/null && mount "$path" 2>/dev/null; } \
        || warn "fstab says $want, but $path could not be remounted now; it will be at the next boot"
    if [ "$want" = on ] && [ -w "$path" ]; then
        warn "$path is still writable: the export itself may be rw-only"
    else
        say "$path is now mounted ${want/on/read-only}"
        [ "$want" = off ] && say "$path is writable again"
    fi
}

cmd_remove() {
    local path="${1:?usage: bb-sandbox remove PATH [--force]}" tmp held
    # A share this tool mounts, never one of the machine's own disks: any
    # fstab line matched here, so remove / and remove /home went through.
    ours | grep -qxF -- "$path" || die "$path is not a share this machine mounts (bb-sandbox list says which are)"
    # A store inside this share becomes a directory on the root disk the
    # moment the share goes, and the agent would then report it with the
    # root disk's free space and nothing would say the toolchains or the
    # built artifacts had stopped being reachable. So this is refused,
    # loudly, rather than warned about after the fact.
    held="$(stores_under "$path")"
    if [ -n "$held" ] && [ "${2:-}" != --force ]; then
        warn "$path holds $(printf '%s' "$held" | tr '\n' ' ')"
        printf "   Unmounting it would leave those on this machine's own disk,\n"
        printf '   where the agent would report them as healthy stores with the\n'
        printf '   root filesystem free space. Move them first (the Nodes page\n'
        printf '   copies a store when you repoint it), or, if you mean it:\n'
        printf '     bb-sandbox remove %s --force\n' "$path"
        return 1
    fi
    [ -n "$held" ] && warn "removing it anyway; $(printf '%s' "$held" | tr '\n' ' ') will be on the root disk"
    umount -l "$path" 2>/dev/null || true
    tmp="$(mktemp)"
    awk -v p="$path" '$1 ~ /^#/ || $2 != p' /etc/fstab > "$tmp" || true
    cat "$tmp" > /etc/fstab
    rm -f "$tmp"
    # The mountpoint itself stays. It is empty now, and removing a directory
    # that a share was mounted over is how you delete the thing you meant to
    # detach if the umount above did not take.
    say "$path is no longer mounted at boot; the empty directory is left behind"
    # And it cannot still be where containers keep their data. Left set, `list`
    # marks a mount that is gone and `settings` names a share this machine
    # no longer has.
    if [ "$APPDATA" = "$path" ]; then
        write_conf ""
        say "it was the container appdata mount, so that is unset too"
    fi
}

# bb-sandbox sdk [...]: the controller's own bb, for the questions that make
# sense on this machine.
#
# Not a second copy of anything. The agent unpacks the controller's bb into
# the toolchain store to run jobs with, and it has been sitting there
# unreachable: a person at this console could not ask what toolchains the
# store holds, though the tool that answers was already on the disk. This
# hands it over, with the same environment a job gets.
#
# READ-ONLY verbs only. Installing from here would go around the arbitration
# the controller keeps across every machine that shares this store (one
# install at a time, or two unpackings land in one directory), so those are
# refused with the place that does it properly.
AERIE_READONLY_VERBS="status root list versions images flavors env plan"

cmd_sdk() {
    local verb="${1:-status}" store user bb newest
    case " $AERIE_READONLY_VERBS " in
        *" $verb "*) ;;
        *) die "bb-sandbox sdk reads; it does not install. '$verb' changes the store, and
   doing it from here would go around the one-install-at-a-time rule the
   controller keeps across every machine sharing it. Use the dashboard's
   Library, with this node picked. Readable: $AERIE_READONLY_VERBS" ;;
    esac
    [ -r "$NODE_JSON" ] || die "this machine is not enrolled ($NODE_JSON is not readable): there is no store to read"
    store="$(python3 -c 'import json,sys
print(((json.load(open(sys.argv[1])).get("stores") or {}).get("toolchains")) or "")' "$NODE_JSON" 2>/dev/null)"
    user="$(python3 -c 'import json,sys
print(json.load(open(sys.argv[1])).get("user") or "")' "$NODE_JSON" 2>/dev/null)"
    [ -n "$store" ] || die "this node has no toolchain store"
    # The newest bundle the agent has unpacked. It appears the first time a
    # toolchain job runs here, so before that there is honestly nothing to run.
    newest="$(ls -1dt "$store"/.bb/*/scripts/aerie 2>/dev/null | head -1 || true)"
    [ -n "$newest" ] || die "no aerie on this machine yet: the controller unpacks one into
   ${store}/.bb the first time a toolchain job runs on this node. Install
   something from the dashboard's Library and it will be here."
    bb="$newest"
    local -a env=(env
        "SDK_ROOT=$store" "BUILDER_HOME=$store" "AERIE_NODE_TOOLCHAINS=1"
        "ANDROID_HOME=$store/android" "ANDROID_SDK_ROOT=$store/android"
        "JAVA_HOME=$store/jdk"
        "PATH=$store/jdk/bin:$store/android/cmdline-tools/latest/bin:$store/android/platform-tools:$store/android/emulator:$PATH")
    # As the enrolled account when we are root, so what this reads is what a
    # job would read rather than whatever root can see.
    if [ "$(id -u)" -eq 0 ] && [ -n "$user" ] && id -u "$user" >/dev/null 2>&1; then
        exec setpriv --reuid "$user" --regid "$user" --init-groups \
            "${env[@]}" bash "$bb" sdk "$@"
    fi
    exec "${env[@]}" bash "$bb" sdk "$@"
}

cmd_list() {
    local path src state real held
    printf '\n%-24s %-34s %s\n' MOUNTPOINT SOURCE STATE
    while read -r path; do
        [ -n "$path" ] || continue
        src="$(fstab_line "$path")"; src="${src#*: }"; src="${src%% *}"
        # tail -1: one line per mount at this path, and the top one is what
        # anything opening a file there gets. See mount_one on stacking.
        real="$(findmnt -rno SOURCE -- "$path" 2>/dev/null | tail -1 || true)"
        if [ -z "$real" ]; then state="NOT MOUNTED"
        elif [ ! -w "$path" ]; then state="mounted, read-only"
        else state="mounted"; fi
        [ "$APPDATA" = "$path" ] && state="$state · container appdata"
        held="$(stores_under "$path")"
        [ -n "$held" ] && state="$state · holds $(printf '%s' "$held" | tr '\n' ' ')"
        # Where it is REALLY mounted from, not what fstab claims. Those two
        # disagree exactly when something needs attention (an entry rewritten
        # under a mount that was busy at the time), and printing fstab's
        # version called that healthy.
        if [ -n "$real" ] && [ "$real" != "$src" ]; then
            state="$state · fstab says $src"
            src="$real"
        fi
        printf '%-24s %-34s %s\n' "$path" "$src" "$state"
    done < <(ours)
    [ -n "$(ours)" ] || printf '(none yet)\n'
}

# list --json prints the same facts as a machine reads them: the agent's census
# carries this, and the Nodes tab draws the operator's desired mounts against
# it. Escaped by hand, since jq may not be here.
# Newlines stripped as well as quotes escaped. A raw newline inside a JSON
# string is not JSON, and the whole document is then unparseable, which is
# how one stacked mount (findmnt printing a source per layer) took EVERY
# mount off the Nodes tab at once: the controller read the census, could not
# parse it, and drew a node with no mounts at all, so all four read "not
# applied yet". A value that arrives with a line break in it is worth
# flattening rather than trusting.
json_str() { printf '%s' "$1" | tr '\n\r' '  ' | sed 's/\\/\\\\/g; s/"/\\"/g'; }
cmd_list_json() {
    local path line src type opts real ro mounted first=1
    printf '['
    while read -r path; do
        [ -n "$path" ] || continue
        line="$(fstab_line "$path")"; line="${line#*: }"
        src="$(awk '{print $1}' <<<"$line")"; type="$(awk '{print $3}' <<<"$line")"
        opts="$(awk '{print $4}' <<<"$line")"
        # tail -1: one line per mount at this path, and the top one is what
        # anything opening a file there gets. See mount_one on stacking.
        real="$(findmnt -rno SOURCE -- "$path" 2>/dev/null | tail -1 || true)"
        case ",$opts," in *,ro,*) ro=true ;; *) ro=false ;; esac
        if [ -n "$real" ]; then mounted=true; else mounted=false; fi
        [ "$first" = 1 ] || printf ','
        first=0
        printf '{"path":"%s","source":"%s","type":"%s","opts":"%s","ro":%s,"mounted":%s,"real":"%s","appdata":%s}' \
            "$(json_str "$path")" "$(json_str "$src")" "$(json_str "$type")" \
            "$(json_str "$opts")" "$ro" "$mounted" "$(json_str "$real")" \
            "$([ "$APPDATA" = "$path" ] && echo true || echo false)"
    done < <(ours)
    printf ']\n'
}

cmd_check() {
    local bad=0 path
    while read -r path; do
        [ -n "$path" ] || continue
        mount_one "$path" || bad=1
    done < <(ours)
    [ "$bad" -eq 0 ] && say "every configured mount is present and comes from where fstab says"
    return "$bad"
}

# The only writer of $CONF. Quoted, because a mountpoint with a space in it
# would otherwise be sourced back as a value and a command.
write_conf() {
    APPDATA="$1"
    { printf '# written by bb-sandbox\n'
      printf 'APPDATA=%q\n' "$APPDATA"
      printf 'DOCKER_USER=%q\n' "$DOCKER_USER"; } > "$CONF"
}

cmd_appdata() {
    local path="${1-}"
    if [ -z "$path" ]; then
        printf '%s\n' "${APPDATA:-(not set)}"
        return 0
    fi
    ours | grep -qxF "$path" || die "$path is not one of this machine's mounts; add it first"
    write_conf "$path"
    say "$path is where containers keep their data"
}

# What this machine mounts, as the path mapping on its Nodes page wants it
# known: the mapping is set there, on the controller, so this prints what it
# would be made from and sets nothing. Read from what is mounted here now.
cmd_settings() {
    local ip paths="" path
    ip="$(my_ip || true)"
    while read -r path; do
        [ -n "$path" ] || continue
        paths="${paths:+$paths, }$path"
    done < <(ours)
    cat <<EOF

This machine (${ip:-its address unknown}) mounts: ${paths:-nothing yet}

A share mounted at the same path here and on the controller's machine needs
nothing more. One that sits at a different path there is named under
Advanced on this machine's Nodes page, as the path mapping: the path there,
then the path here. A share that is this machine's alone needs no pair.
${APPDATA:+
Container appdata is kept at ${APPDATA}.}
EOF
}

# --- the menu -----------------------------------------------------------
# whiptail where the distro has it, plain prompts where it does not. Both ask
# the same questions in the same order, so a screenshot of one explains the
# other.
menu_whiptail() {
    local choice
    while :; do
        choice="$(whiptail --title "AerieOS sandbox" --menu \
            "This VM's Docker sandbox" 18 68 8 \
            list     "what is mounted, and from where" \
            nfs      "add an NFS mount" \
            share    "add a virtiofs share" \
            remove   "take a mount out of fstab (refused if a store is in it)" \
            appdata  "choose which mount holds container appdata" \
            readonly "make a mount read-only" \
            check    "verify every mount is really there" \
            settings "what is mounted here, for this machine's path mapping" \
            quit     "" 3>&1 1>&2 2>&3)" || return 0
        case "$choice" in
            list)  cmd_list; pause ;;
            nfs)   ask "HOST:EXPORT:PATH" "nas.lan:/mnt/user/media:/auxiliary" \
                       && cmd_add_nfs "$REPLY"; pause ;;
            share) ask "TAG:PATH" "" \
                       && cmd_add_share "$REPLY"; pause ;;
            remove) ask "which mountpoint" "" && cmd_remove "$REPLY"; pause ;;
            appdata) ask "which mountpoint holds container appdata" "${APPDATA:-/devdata}" \
                       && cmd_appdata "$REPLY"; pause ;;
            readonly) ask "which mountpoint to make read-only" "" \
                       && cmd_readonly "$REPLY" on; pause ;;
            check) cmd_check || true; pause ;;
            settings) cmd_settings; pause ;;
            quit|"") return 0 ;;
        esac
    done
}

ask() {
    local prompt="$1" default="${2-}"
    if have whiptail; then
        REPLY="$(whiptail --inputbox "$prompt" 10 68 "$default" 3>&1 1>&2 2>&3)" || return 1
    else
        read -r -p "$prompt [${default}]: " REPLY || return 1
        REPLY="${REPLY:-$default}"
    fi
    [ -n "$REPLY" ]
}
pause() { printf '\n'; read -r -p "press enter " _ || true; }
have() { command -v "$1" >/dev/null 2>&1; }
# The session port's firewalld rules, taken out: the rich rules this script
# writes, by their exact shape (one address accepted on one tcp port from
# 7681 to 7689, the ports the relay has had), and no other rule that names
# such a port. The dashboard's 7680 is not among them, so a rule a person
# wrote for it stays.
session_rich_rules_gone() {
    local r
    { firewall-cmd --permanent --list-rich-rules 2>/dev/null \
        | grep -E '^rule family="ipv[46]" source address="[0-9A-Fa-f:.]+" port port="768[1-9]" protocol="tcp" accept$' \
        | while IFS= read -r r; do
            firewall-cmd --permanent --remove-rich-rule="$r" >/dev/null 2>&1 || true
        done; } || true
}

menu_plain() {
    local n
    while :; do
        cat <<'EOF'

  1) list what is mounted        5) choose the container appdata mount
  2) add an NFS mount            6) make a mount read-only
  3) add a virtiofs share        7) check every mount
  4) remove a mount              8) what is mounted here, for its mapping
                                 q) quit
EOF
        read -r -p "> " n || return 0
        case "$n" in
            1) cmd_list ;;
            2) ask "HOST:EXPORT:PATH" "" && cmd_add_nfs "$REPLY" ;;
            3) ask "TAG:PATH" "" && cmd_add_share "$REPLY" ;;
            4) ask "which mountpoint" "" && cmd_remove "$REPLY" ;;
            5) ask "which mountpoint holds container appdata" "${APPDATA:-}" && cmd_appdata "$REPLY" ;;
            6) ask "which mountpoint to make read-only" "" && cmd_readonly "$REPLY" on ;;
            7) cmd_check || true ;;
            8) cmd_settings ;;
            q|Q) return 0 ;;
        esac
    done
}


# account_goes USER [say]: whether the uninstall ends and removes an account:
# one there, not root, not one that was here before AerieOS (somebody's own,
# home and all: it took the session account's name on a cloud image), and
# one this script made where it has kept that list (a node provisioned
# before the list keeps the old reading). With say, a kept one is said.
account_goes() {
    id -u "$1" >/dev/null 2>&1 || return 1
    [ "$(id -u "$1")" != 0 ] || return 1
    if grep -qx "$1" /etc/aerieos/kept-accounts 2>/dev/null; then
        [ -z "${2:-}" ] || say "kept ${1}: it was an account here before AerieOS"
        return 1
    fi
    if [ -f /etc/aerieos/made-accounts ] && ! grep -qx "$1" /etc/aerieos/made-accounts; then
        [ -z "${2:-}" ] || say "kept ${1}: AerieOS did not make it"
        return 1
    fi
    return 0
}

# The users the agent made for the accounts (bbu- and an account's eight hex
# digits, a name nothing else gives a user), each with its processes, its
# Samba entry and, under /home, its home, and then the group they shared
# once nobody is left in it: AerieOS's own, so they go with it.
account_users_go() {
    local u home any=0
    for u in $(getent passwd | cut -d: -f1 | grep -E '^bbu-[0-9a-f]{8}$' || true); do
        any=1
        pkill -KILL -u "$u" 2>/dev/null || true
        if have pdbedit; then pdbedit -x -u "$u" >/dev/null 2>&1 || true; fi
        home="$(getent passwd "$u" | cut -d: -f6)"
        case "$home" in
            /home/*) userdel -r "$u" >/dev/null 2>&1 || userdel "$u" >/dev/null 2>&1 || true ;;
            *) userdel "$u" >/dev/null 2>&1 || true ;;
        esac
    done
    [ "$any" = 1 ] || return 0
    if getent group bbu >/dev/null 2>&1 && [ -z "$(getent group bbu | cut -d: -f4)" ]; then
        groupdel bbu >/dev/null 2>&1 || true
    fi
    say "the accounts' own users are gone"
}

# The shares AerieOS served, no longer served: each named the accounts'
# users, which go with it (account_users_go), so a share left behind was a
# door nobody could open, and a controller installed here again read it as
# its own, done, under an account that no longer exists. Its files are
# emptied, not removed, so the Samba include and the feature stay as they
# were; the folders and everything in them stay.
shares_config_go() {
    local s f any=0
    for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do
        for f in "/etc/samba/smb.conf.d/$s.conf" "/etc/exports.d/$s.exports"; do
            [ -s "$f" ] || continue
            : > "$f"; any=1
        done
        rm -f "/etc/samba/$s-users.map"
    done
    [ "$any" = 1 ] || return 0
    if have smbcontrol; then smbcontrol smbd reload-config >/dev/null 2>&1 || true; fi
    if have exportfs; then exportfs -ra >/dev/null 2>&1 || true; fi
    say "the shares are no longer served; their folders and what is in them stay"
}

# uninstall: take AerieOS's software off this machine and leave the rest.
# What goes is what provision-linux.sh put here for AerieOS alone: the
# agent and its unit, the session-ports rule, the two accounts and their
# homes (Claude Code, the runners' directories, caches), the mounts
# AerieOS used (whatever a store sits on, and a /workspace share left from
# before every node held a synced copy), the stores on
# this disk, this tool. What stays is shared with the rest of the machine:
# docker and the packages the provisioner installed (nfs-common, python3,
# tmux, jq, curl), the empty mountpoint directories,
# and everything on the shares, which other nodes may be using. Runners are
# not deregistered on their forge here: the Nodes tab's Uninstall does that
# first, while the agent can still ask the controller for the tokens.
# What goes is in three rings, the first always and
# the other two asked for: --stores takes the stores on this disk (the
# toolchains, the caches, the artifacts, a dev instance's data, the synced
# project copies) and /var/lib/aerieos; --configured undoes what was set
# up from the dashboard after enrolling (the mounts and their fstab lines,
# the runners' units, the GPU display); --doors shuts what a hosting node
# was given (cloudflared and its token, Tailscale's login, the port 22
# rule, the nginx container written for it). Without them a node can be
# enrolled again, here or on another controller, with its stores and its
# mounts as they were.
cmd_uninstall() {
    local yes=0 stores=0 configured=0 doors=0 a p u f mounts="" session_user="" store_dirs=""
    for a in "$@"; do
        case "$a" in
            --yes) yes=1 ;;
            --stores) stores=1 ;;
            --configured) configured=1 ;;
            --doors) doors=1 ;;
            "") ;;
            *) die "uninstall takes --yes, --stores, --configured and --doors" ;;
        esac
    done
    # The session account node.json names; an older node.json that names
    # none had builder, while one enrolled with --session-user none has
    # none at all, and its machine's own builder is not ours.
    session_user="$(python3 -c 'import json; d = json.load(open("/etc/aerieos/node.json")); print(d["session_user"] if "session_user" in d else "builder")' 2>/dev/null || true)"
    store_dirs="$(python3 -c 'import json; print(" ".join(sorted(set(str(v) for v in (json.load(open("/etc/aerieos/node.json")).get("stores") or {}).values() if str(v).startswith("/")))))' 2>/dev/null || true)"
    for p in $(ours); do
        case "$p" in
            /workspace) mounts="$mounts $p" ;;
            *) [ -n "$(stores_under "$p")" ] && mounts="$mounts $p" ;;
        esac
    done
    say "uninstall AerieOS from this machine"
    printf '   goes:  the agent and its unit, the session firewall rules and the sessions'"'"' own networks,\n'
    printf '          the account%s %s with their homes (those AerieOS made), each person'"'"'s own user, /etc/aerieos, and this tool,\n' \
        "${session_user:+s}" "${DOCKER_USER}${session_user:+ and ${session_user}}"
    printf '          and the serving of the shares AerieOS made (their folders stay)\n'
    [ "$stores" = 1 ] && printf '   also:  the stores on this disk (%s), /workspace, /var/lib/aerieos\n' "${store_dirs:- none}"
    [ "$configured" = 1 ] && printf '   also:  the mounts AerieOS used (%s), the runners, the GPU display\n' "${mounts:- none}"
    [ "$doors" = 1 ] && printf '   also:  cloudflared and its token, Tailscale'"'"'s login, the port 22 rule, the hosting firewall, the nginx container\n'
    printf '   stays: docker, nfs-common, python3, tmux, jq, curl, the empty mountpoints,\n'
    printf '          everything on the shares (other nodes may use them)%s\n' "$([ "$stores" = 1 ] || printf ', the stores')"
    printf '   note:  a runner registered from here stays listed on its forge;\n'
    printf '          the Nodes page'"'"'s Un-enroll deregisters it first, this cannot\n'
    if [ "$yes" != 1 ]; then
        printf '\nType uninstall to go on: '
        read -r a
        [ "$a" = uninstall ] || die "left as it was"
    fi
    say "stopping the agent and the session port's rule"
    # The GPU display's unit too: left enabled, a machine AerieOS
    # had left still started an Xorg on the card at every boot.
    # Under every name: a node not yet met by the Enroll script since
    # a rename still runs the ones before.
    local units="" s
    for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do
        units="$units $s-agent $s-session-ports"
        [ "$configured" = 1 ] && units="$units $s-gpu-display $s-gpu-nodes"
    done
    for u in $units; do
        if have systemctl; then
            systemctl disable --now "$u" >/dev/null 2>&1 || true
            rm -f "/etc/systemd/system/$u.service"
            # ...and what the agent set beside its own unit: a drop-in
            # folder for a unit that is gone.
            rm -rf "/etc/systemd/system/$u.service.d"
        fi
        if have rc-update; then rc-service "$u" stop >/dev/null 2>&1 || true; rc-update del "$u" default >/dev/null 2>&1 || true; rm -f "/etc/init.d/$u"; fi
        [ -d "/etc/sv/$u" ] && { rm -f "/var/service/$u"; rm -rf "/etc/sv/$u"; }
    done
    if [ "$configured" = 1 ]; then
        for f in /var/lib/aerieos/runner/*/.service /var/lib/aerieos/runner/.service; do
            [ -f "$f" ] || continue
            u="$(cat "$f")"
            have systemctl && { systemctl disable --now "$u" >/dev/null 2>&1 || true; rm -f "/etc/systemd/system/$u"; }
        done
    fi
    have systemctl && systemctl daemon-reload >/dev/null 2>&1 || true
    # The toolchains the agent kept on this disk and mounted at their places
    # in the store (one whose lock a share refuses): the mounts come off
    # with the agent that made them, and their folders go with the stores.
    awk '$4 ~ /\/toolchains-own\/[^\/]+$/ { print $5 }' /proc/self/mountinfo 2>/dev/null | while read -r p; do
        umount "$p" >/dev/null 2>&1 || true
    done
    # The sessions' firewall and their own networks: every one of them,
    # whatever ran here, so nothing of the isolation outlives the agent.
    for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do
        have nft && nft delete table inet "${s}_session" >/dev/null 2>&1 || true
        have nft && nft delete table inet "${s}_sessnet" >/dev/null 2>&1 || true
        have nft && nft delete table inet "${s}_ctrnet" >/dev/null 2>&1 || true
        have nft && nft delete table inet "${s}_vmnet" >/dev/null 2>&1 || true
    done
    if have ip; then
        for a in $(ip netns list 2>/dev/null | awk '/^bbsess/ {print $1}'); do ip netns delete "$a" >/dev/null 2>&1 || true; done
        for a in $(ip -o link show 2>/dev/null | awk -F': ' '$2 ~ /^bbs/ {print $2}' | cut -d@ -f1); do ip link delete "$a" >/dev/null 2>&1 || true; done
    fi
    if [ "$doors" = 1 ]; then
        say "shutting the doors and the proxy"
        have systemctl && { systemctl disable --now cloudflared >/dev/null 2>&1 || true; rm -f /etc/systemd/system/cloudflared.service; }
        rm -rf /etc/cloudflared
        # The copy a build before the doors came from packages downloaded
        # there. A package's cloudflared stays the package manager's, as
        # Tailscale's does: a link at that path is the package's own.
        [ -f /usr/local/bin/cloudflared ] && [ ! -L /usr/local/bin/cloudflared ] && rm -f /usr/local/bin/cloudflared
        have tailscale && tailscale logout >/dev/null 2>&1 || true
        for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do
            have systemctl && { systemctl disable --now "$s-door-22" >/dev/null 2>&1 || true; rm -f "/etc/systemd/system/$s-door-22.service"; }
            have nft && nft delete table inet "${s}_door" >/dev/null 2>&1 || true
            have systemctl && { systemctl disable --now "$s-hosting-fw" >/dev/null 2>&1 || true; rm -f "/etc/systemd/system/$s-hosting-fw.service"; }
            have nft && nft delete table inet "${s}_hosting" >/dev/null 2>&1 || true
        done
        rm -f /etc/aerieos/door-22.nft
        rm -f /etc/aerieos/hosting-fw.nft
        if have docker; then
            for a in $(docker ps -aq --filter "label=com.docker.compose.project" --format '{{.ID}} {{.Label "com.docker.compose.project"}}' 2>/dev/null | awk '$2 ~ /^nginx-/ {print $1}'); do
                docker rm -f "$a" >/dev/null 2>&1 || true
            done
        fi
        have systemctl && systemctl daemon-reload >/dev/null 2>&1 || true
    fi
    if have firewall-cmd && systemctl is-active --quiet firewalld 2>/dev/null; then
        session_rich_rules_gone
        firewall-cmd --reload >/dev/null 2>&1 || true
    fi
    # Only the accounts that go below have their processes ended: one that
    # was here before AerieOS is somebody's own, and may be the very shell
    # running this uninstall.
    say "ending the accounts' processes"
    for u in "$session_user" "$DOCKER_USER"; do
        account_goes "$u" || continue
        pkill -TERM -u "$u" 2>/dev/null || true
    done
    sleep 2
    for u in "$session_user" "$DOCKER_USER"; do
        account_goes "$u" && pkill -KILL -u "$u" 2>/dev/null || true
    done
    if [ "$configured" = 1 ]; then
        for p in $mounts; do
            say "$p is no longer mounted"
            umount -l "$p" 2>/dev/null || true
            f="$(mktemp)"
            awk -v p="$p" '$1 ~ /^#/ || $2 != p' /etc/fstab > "$f" || true
            cat "$f" > /etc/fstab
            rm -f "$f"
        done
    fi
    have systemctl && systemctl daemon-reload >/dev/null 2>&1 || true
    if [ -f /etc/docker/daemon.json ] && have jq && grep -q '\.sandbox=1' /etc/docker/daemon.json; then
        f="$(mktemp)"
        if jq --arg s "$PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS" '($s | split(" ") | map(. + ".sandbox=1")) as $mine | if .labels then .labels |= map(select(. as $l | $mine | index($l) | not)) else . end' /etc/docker/daemon.json > "$f" 2>/dev/null; then
            cat "$f" > /etc/docker/daemon.json
            say "the sandbox label is out of /etc/docker/daemon.json (docker keeps running; it takes at its next restart)"
        fi
        rm -f "$f"
    fi
    # The fence: Docker's parent for it out of daemon.json,
    # then the slice or the boot script and the agent's OpenRC limit.
    if [ -f /etc/docker/daemon.json ] && have jq && grep -qE "\"cgroup-parent\": *\"/?($(printf '%s|' $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS | sed 's/|$//'))\\.slice\"" /etc/docker/daemon.json; then
        f="$(mktemp)"
        if jq 'del(."cgroup-parent")' /etc/docker/daemon.json > "$f" 2>/dev/null; then
            cat "$f" > /etc/docker/daemon.json
            say "AerieOS's fence is out of /etc/docker/daemon.json (it takes at docker's next restart)"
        fi
        rm -f "$f"
    fi
    for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do
        rm -f "/etc/systemd/system/$s.slice" "/etc/local.d/$s.slice.start" "/etc/conf.d/$s-agent"
    done
    have systemctl && systemctl daemon-reload >/dev/null 2>&1 || true
    say "removing the accounts and their homes"
    shares_config_go
    account_users_go
    for u in "$session_user" "$DOCKER_USER"; do
        account_goes "$u" say || continue
        case "$(getent passwd "$u" | cut -d: -f6)" in
            /home/*) userdel -r "$u" >/dev/null 2>&1 || userdel "$u" >/dev/null 2>&1 || true ;;
            *) userdel "$u" >/dev/null 2>&1 || true ;;
        esac
    done
    say "removing AerieOS's files"
    # The session account's sudo rule first: it is the one grant here that
    # reaches root, and it must not outlive the helper it names.
    for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do rm -f "/etc/sudoers.d/$s-session"; done
    rm -f /etc/bb-session.conf /usr/local/sbin/bb-session
    # ...and the job account's, for a tool pack's install steps.
    for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do rm -f "/etc/sudoers.d/$s-netcut"; done
    rm -f /usr/local/sbin/bb-netcut
    if [ "$configured" = 1 ]; then
        for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do rm -f "/etc/X11/$s-gpu.conf" "/run/$s-gpu-display"; done
    fi
    if [ "$stores" = 1 ]; then
        say "removing the stores on this disk"
        for p in $store_dirs /workspace; do
            [ -d "$p" ] || continue
            # A mountpoint is a share's, never emptied from here...
            mountpoint -q "$p" 2>/dev/null && continue
            # ...nor a store inside a share, which other nodes may use; and
            # nothing is followed into a mount below it.
            case "$(findmnt -no FSTYPE -T "$p" 2>/dev/null)" in
                nfs|nfs4|cifs|smb3|virtiofs|9p|fuse.sshfs|fuse.rclone)
                    warn "$p is on a share and stays: remove it there if no other node uses it"; continue ;;
            esac
            rm -rf --one-file-system "$p"
        done
        # The folder itself, whichever name is the link to it, then both names.
        rm -rf --one-file-system "$(readlink -f /var/lib/aerieos 2>/dev/null || echo /var/lib/aerieos)"
        for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do rm -rf --one-file-system "/var/lib/${s:?}"; done
    else
        rm -rf /var/lib/aerieos/agent /var/lib/aerieos/runner
    fi
    # Without --doors the port 22 rule and the hosting firewall stay, and
    # their units read their rules from this folder at every boot: those
    # two files stay with them, and the rest of the folder goes.
    local keep_door=() f
    if [ "$doors" != 1 ]; then
        for f in door-22.nft hosting-fw.nft; do [ -f "/etc/aerieos/$f" ] && keep_door+=(! -name "$f"); done
    fi
    if [ "${#keep_door[@]}" -gt 0 ]; then
        find "$(readlink -f /etc/aerieos)" -mindepth 1 -maxdepth 1 "${keep_door[@]}" -exec rm -rf {} +
        say "kept the port 22 rule and the hosting firewall in /etc/aerieos: they stay without --doors"
    else
        rm -rf "$(readlink -f /etc/aerieos 2>/dev/null || echo /etc/aerieos)" /etc/aerieos
    fi
    for s in $PRODUCT_EARLIER_SLUGS; do rm -rf "/etc/${s:?}"; done
    for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do rm -rf "/etc/profile.d/$s-session.sh" "/usr/local/sbin/$s-agent" "/etc/needrestart/conf.d/$s.conf"; done
    rm -rf /etc/bb-sandbox.conf /usr/local/sbin/aerie-sandbox
    # A ttyd binary an earlier provisioner fetched into /usr/local/bin, on a
    # node provisioned before the agent opened its own terminals; a package's
    # copy is the distribution's and stays.
    if [ -x /usr/local/bin/ttyd ]; then
        if ! { have dpkg && dpkg -S /usr/local/bin/ttyd >/dev/null 2>&1; } \
           && ! { have rpm && rpm -qf /usr/local/bin/ttyd >/dev/null 2>&1; }; then
            rm -f /usr/local/bin/ttyd
        fi
    fi
    # The tunnel to the controller last: an uninstall pressed on the
    # Nodes tab arrived through it, and the job reports back through it.
    if [ -f /etc/wireguard/bb.conf ]; then
        say "taking down the WireGuard tunnel to the controller"
        have systemctl && systemctl disable --now wg-quick@bb >/dev/null 2>&1 || true
        rm -f /etc/wireguard/bb.conf
    fi
    say "AerieOS is off this machine; docker, the packages, the empty mountpoints and the shares' contents are as they were$([ "$stores" = 1 ] || printf ', and so are the stores')"
    rm -f /usr/local/sbin/bb-sandbox
    exit 0
}

# --- the GPU display -------------------------------------------------
# The emulator's -gpu host needs GLES from the host driver, and NVIDIA's EGL
# will not hand out a display without an X server carrying its own GLX
# module: Xvfb has none and falls through to Mesa's llvmpipe, software by a
# slower road than the emulator's own SwiftShader. So: the distribution's
# NVIDIA driver, a real Xorg on it with no monitor, as a unit of this
# machine's own, and one line in $GPU_STATE saying what it found, which
# `aerie emu gpu`, `aerie doctor` and the Nodes tab read. The driver takes the card
# only after a reboot (nouveau holds it until then), so `gpu` says when one
# is needed rather than pretending; Reboot on the node's row is that press.
# Each under the name this machine has it by, today's on one that has none.
product_found /run '{slug}-gpu-display'; GPU_STATE="$REPLY"
product_found /etc/X11 '{slug}-gpu.conf'; GPU_CONF="$REPLY"
product_unit gpu-display; GPU_UNIT="$REPLY"
product_found /var/log 'xorg-{slug}.log'; GPU_LOG="$REPLY"
gpu_state() {
    printf '%s\n' "$1" > "$GPU_STATE" 2>/dev/null || return 0
    chmod 0644 "$GPU_STATE" 2>/dev/null || true
}
gpu_card() {
    local card dev
    card="$(lspci -nn 2>/dev/null | grep -i 'nvidia' | grep -iE 'vga compatible|3d controller' | head -1 | sed 's/^[^:]*: //')"
    [ -n "$card" ] && { printf '%s\n' "$card"; return 0; }
    # No pciutils: sysfs says the same without the name, a display-class
    # device (0x03) of NVIDIA's vendor id (0x10de).
    for dev in /sys/bus/pci/devices/*; do
        [ "$(cat "$dev/vendor" 2>/dev/null)" = "0x10de" ] || continue
        case "$(cat "$dev/class" 2>/dev/null)" in 0x03*) printf 'NVIDIA device [10de:%s] at %s\n' "$(cut -c3- "$dev/device")" "$(basename "$dev")"; return 0 ;; esac
    done
    return 0
}
# apt, waiting for its lock: the machine's own apt (the daily update, an
# unattended upgrade, a toolchain's system packages) may hold it at the
# moment a press arrives, and a removal failed on exactly that on the dev
# node. Up to five minutes for the holder to finish, and apt-get
# itself told to wait as long for the lock. An unattended upgrade is found
# by its command line, not its name: Ubuntu keeps a helper of nearly the
# same name (unattended-upgrade-shutdown) running from boot to shutdown,
# whose fifteen-character name is the upgrade's own, and waiting on that
# made every apt call here five minutes long.
apt_idle() {
    local i
    for i in $(seq 1 100); do
        pgrep -x apt-get >/dev/null 2>&1 || pgrep -x dpkg >/dev/null 2>&1 \
            || pgrep -f '(^|/)unattended-upgrade( |$)' >/dev/null 2>&1 || return 0
        [ "$i" = 1 ] && say "waiting for the machine's own apt to finish"
        sleep 3
    done
    return 0
}
apt_get() { apt_idle; apt-get -o DPkg::Lock::Timeout=300 "$@"; }
# The packages apt would take off as needed by nothing, one a line.
apt_orphans() {
    apt-get -s autoremove 2>/dev/null | awk '$1 == "Remv" {print $2}' | LC_ALL=C sort -u || true
}
# apt_purge_own PACKAGE...: purge them, then take off what that left needed
# by nothing, and only that: a package nothing needed before is the
# machine's own business, and a plain autoremove would take every one of them.
apt_purge_own() {
    local was left
    was="$(apt_orphans)"
    apt_get purge -y -qq "$@" || return 1
    left="$(LC_ALL=C comm -13 <(printf '%s\n' "$was") <(apt_orphans) | tr '\n' ' ')"
    # shellcheck disable=SC2086
    [ -z "${left// /}" ] || apt_get remove -y -qq $left >/dev/null 2>&1 || true
}
# Every NVIDIA driver package on the machine, by name, whichever of the
# distributions' layouts put it there: the kernel module's (dkms or Ubuntu's
# prebuilt modules), the libraries, the X module. Not the container
# toolkit's, which share the prefix and are a card of their own.
gpu_driver_pkgs() {
    # shellcheck disable=SC2016
    dpkg-query -W -f='${Package} ${db:Status-Abbrev}\n' 2>/dev/null \
        | awk '$2 ~ /^ii/ && $1 !~ /^(nvidia-container-|libnvidia-container|nvidia-docker)/ && $1 ~ /^(nvidia-|libnvidia-|linux-(modules|objects|signatures)-nvidia-|xserver-xorg-video-nvidia|libcuda1|libnvcuvid1|libegl-nvidia|libgl1-nvidia|libgles-nvidia|libglx-nvidia|glx-alternative-nvidia|firmware-nvidia-)/ {print $1}' \
        | tr '\n' ' ' || true
}
# The distribution's NVIDIA driver, from apt: its card in the Library,
# and nothing else installs it.
gpu_install_driver() {
    # GPU_DRIVER_PKG, where the caller set one, is the metapackage of the
    # branch to install (nvidia-driver-610-open) rather than the one the
    # distribution recommends: ubuntu-drivers takes it as nvidia:610-open,
    # which brings the kernel's prebuilt modules with it.
    local want="${GPU_DRIVER_PKG:-}"
    # shellcheck source=/dev/null
    [ -r /etc/os-release ] && . /etc/os-release
    case " ${ID:-} ${ID_LIKE:-} " in
        *" ubuntu "*)
            say "installing the NVIDIA driver${want:+ ($want)} with apt; this takes minutes"
            export DEBIAN_FRONTEND=noninteractive
            apt_get update -qq
            apt_get install -y -qq ubuntu-drivers-common pciutils
            apt_idle
            if [ -n "$want" ]; then
                # By branch through ubuntu-drivers, which brings this kernel's
                # prebuilt modules; by package name where it will not take
                # the branch, which builds them with dkms.
                ubuntu-drivers install "nvidia:${want#nvidia-driver-}" \
                    || apt_get install -y -qq "$want"
            else
                ubuntu-drivers install
            fi ;;
        *" debian "*)
            say "installing the NVIDIA driver with apt (non-free); this takes minutes"
            export DEBIAN_FRONTEND=noninteractive
            apt_get update -qq
            apt_get install -y -qq nvidia-driver firmware-misc-nonfree pciutils \
                || die "apt could not install nvidia-driver: Debian keeps it in non-free, so add 'contrib non-free non-free-firmware' to the sources on this machine first, then try again" ;;
        *)
            die "the NVIDIA driver is not installed from here on ${ID:-this family} yet: install it from NVIDIA's repository for it, then try again" ;;
    esac
}
cmd_gpu() {
    local card
    card="$(gpu_card)"
    if [ -z "$card" ]; then
        gpu_state "none: no NVIDIA card on this machine"
        say "no NVIDIA card on this machine (lspci); nothing to set up"
        return 0
    fi
    say "card: $card"
    # The display runs on NVIDIA's driver and does not install it:
    # the driver is the Library's card, the one
    # place it is installed, so a machine has it because somebody chose to.
    if [ -z "$(gpu_driver_version)" ]; then
        gpu_state "needs the driver: install the NVIDIA driver from the Library with this node picked first"
        die "the NVIDIA driver is not installed on this machine: install it from the Library with this node picked, then set the display up"
    fi
    if ! command -v Xorg >/dev/null 2>&1; then
        have apt-get || die "no Xorg on this machine, and it is not installed from here on this family: install an X server, then set the display up again"
        say "installing a headless X server with apt"
        export DEBIAN_FRONTEND=noninteractive
        apt_get update -qq
        apt_get install -y -qq xserver-xorg-core pciutils
    fi
    gpu_nodes_unit
    command -v Xorg >/dev/null 2>&1 || die "no Xorg on this machine after the install; the display half needs one"
    cat > "/etc/systemd/system/$GPU_UNIT.service" <<EOF
# Written by bb-sandbox gpu. A headless X server on the NVIDIA card, for the
# Android emulator's -gpu host; bounded restarts, so a card the host has
# taken back is said in $GPU_STATE rather than retried forever.
[Unit]
Description=AerieOS GPU display: a headless X server on the NVIDIA card
After=multi-user.target
StartLimitIntervalSec=900
StartLimitBurst=3

[Service]
Type=simple
ExecStart=/usr/local/sbin/bb-sandbox gpu-display
Restart=on-failure
RestartSec=20

[Install]
WantedBy=multi-user.target
EOF
    systemctl daemon-reload
    systemctl enable "$GPU_UNIT" >/dev/null 2>&1 || true
    if nvidia-smi -L >/dev/null 2>&1; then
        systemctl restart "$GPU_UNIT" || true
        sleep 4
        say "$(head -1 "$GPU_STATE" 2>/dev/null || echo 'the display unit has not said yet')"
    else
        gpu_state "reboot: the NVIDIA driver is installed and takes the card at the next boot; Reboot on this node's row"
        say "the driver is installed and takes the card at the next boot (nouveau holds it now): Reboot on this node's row, and the display comes up on its own"
    fi
}
# The emulator off the card: the display's unit stopped and
# disabled, the driver and the device nodes left as they are, so sessions
# may still compute on the card. Its state line says it was switched off,
# which is not the same as down.
cmd_gpu_off() {
    if have systemctl; then
        systemctl disable --now "$GPU_UNIT" >/dev/null 2>&1 || true
    fi
    gpu_state "off: switched off on the Nodes page; an emulator here renders in software"
    say "the GPU display is off: an emulator here renders in software from its next start"
}
cmd_gpu_display() {
    local bus b d f busid pid reason=""
    # Asked before nvidia-smi, which tries to load the driver for a card that
    # is not there.
    if [ -z "$(gpu_card)" ]; then
        gpu_state "down: no NVIDIA card on this machine; the driver is installed for one that is gone (remove it on the Installed page)"
        return 1
    fi
    if ! nvidia-smi -L >/dev/null 2>&1; then
        gpu_state "down: the card does not answer nvidia-smi (the driver is not loaded: a reboot after the install, or the host took the card back)"
        return 1
    fi
    # Xorg wants the PCI address in its own notation: nvidia-smi gives
    # domain:bus:device.function (00000000:04:00.0), the config PCI:4:0:0.
    bus="$(nvidia-smi --query-gpu=pci.bus_id --format=csv,noheader 2>/dev/null | head -1 || true)"
    IFS=':.' read -r _ b d f <<< "$bus"
    if [ -z "${f:-}" ]; then
        gpu_state "down: could not read the card's PCI address from nvidia-smi ('${bus}')"
        return 1
    fi
    busid="PCI:$((16#${b})):$((16#${d})):$((16#${f}))"
    mkdir -p /etc/X11
    cat > "$GPU_CONF" <<EOF
# Written by bb-sandbox gpu-display. Headless by design: no monitor is
# attached, and the only client is the Android emulator asking EGL for a
# display it can render into.
Section "ServerFlags"
    Option "AutoAddDevices" "false"
    Option "AutoAddGPU"     "false"
EndSection

Section "Device"
    Identifier "nvidia"
    Driver     "nvidia"
    BusID      "${busid}"
    Option     "AllowEmptyInitialConfiguration" "true"
    Option     "UseDisplayDevice" "none"
EndSection

Section "Screen"
    Identifier "screen"
    Device     "nvidia"
    DefaultDepth 24
    SubSection "Display"
        Depth 24
        Virtual 1920 1080
    EndSubSection
EndSection
EOF
    # A dead server's socket and lock survive it, and Xorg refuses a display
    # whose lock is present.
    rm -f /tmp/.X11-unix/X0 /tmp/.X0-lock
    gpu_state "starting"
    Xorg :0 -config "$GPU_CONF" -noreset -nolisten tcp -logfile "$GPU_LOG" >/dev/null 2>&1 &
    pid=$!
    for _ in $(seq 1 40); do
        [ -S /tmp/.X11-unix/X0 ] && break
        sleep 0.5
    done
    if [ -S /tmp/.X11-unix/X0 ]; then
        # World-enterable, so a session's account can connect; the socket is
        # bound into each session's own /tmp by bb-session.
        chmod 1777 /tmp/.X11-unix 2>/dev/null || true
        gpu_state "up"
        wait "$pid" || true
        gpu_state "down: Xorg exited; see $GPU_LOG"
        return 1
    fi
    kill "$pid" 2>/dev/null || true
    if grep -qiE "module ABI major version.*does not match|ABI.*mismatch" "$GPU_LOG" 2>/dev/null; then
        reason="the nvidia X module and this Xorg disagree about the server ABI"
    elif grep -qiE "no devices detected|no screens found" "$GPU_LOG" 2>/dev/null; then
        reason="Xorg found no device at ${busid}"
    fi
    gpu_state "down: ${reason:-Xorg did not start}; see $GPU_LOG"
    return 1
}

# --- the NVIDIA driver as a card in the Library ------------------------
# The driver alone, installed from the Library and removed on the
# Installed page, apart from the emulator's display. It is the machine's and not the toolchain store's: its
# kernel module is built for this machine's kernel and its libraries must
# match that module exactly, so there is one per machine, installed as root,
# and it takes the card only at the next boot, since nouveau holds it until
# then. A session runs with no-new-privileges, so the setuid nvidia-modprobe
# cannot make /dev/nvidia-uvm on a CUDA program's first use: a unit of this
# machine's own makes the device nodes as root at every boot (gpu-nodes).
product_unit gpu-nodes; GPU_NODES_UNIT="$REPLY"
gpu_driver_version() {
    local m v k newest
    for m in modinfo /sbin/modinfo /usr/sbin/modinfo; do
        command -v "$m" >/dev/null 2>&1 || continue
        v="$("$m" -F version nvidia 2>/dev/null | head -1 || true)"
        if [ -z "$v" ]; then
            # An update Ubuntu built for the newest kernel alone, with the
            # old version's module gone from the running one: the restart
            # boots the newest, so that is where the driver is (8 Oct).
            newest="$(for k in "${GPU_MODULES:-/lib/modules}"/*; do basename "$k"; done 2>/dev/null \
                | grep -E '^[0-9]' | sort -V | tail -1 || true)"
            if [ -n "$newest" ] && [ "$newest" != "$(uname -r)" ] \
               && [ "$(printf '%s\n%s\n' "$(uname -r)" "$newest" | sort -V | tail -1)" = "$newest" ]; then
                v="$("$m" -k "$newest" -F version nvidia 2>/dev/null | head -1 || true)"
            fi
        fi
        printf '%s\n' "$v" | sed '/^$/d'
        return 0
    done
}
gpu_nodes_unit() {
    have systemctl || return 0
    cat > "/etc/systemd/system/$GPU_NODES_UNIT.service" <<EOF
# Written by bb-sandbox. The NVIDIA device nodes a CUDA program opens, made
# at boot as root: a session runs with no-new-privileges, so the setuid
# nvidia-modprobe cannot make them on a program's first use.
[Unit]
Description=AerieOS GPU nodes: the NVIDIA device nodes for sessions
After=systemd-modules-load.service

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/bb-sandbox gpu-nodes
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
EOF
    systemctl daemon-reload
    systemctl enable "$GPU_NODES_UNIT" >/dev/null 2>&1 || true
}
cmd_gpu_nodes() {
    # As NVIDIA's own install guide makes them on a machine with no X
    # server: a node per card and the control node (major 195), then the
    # unified-memory module and its two nodes. Quiet where the driver does
    # not have the card yet, which is every boot until the one after the
    # install.
    local dev n=0 i=0 major
    # No card, no module to load: every try at it writes "No NVIDIA GPU
    # found" to the console, which a machine whose card went elsewhere
    # showed at every boot.
    if [ -z "$(gpu_card)" ]; then
        say "no NVIDIA card on this machine; no device nodes to make"
        return 0
    fi
    if ! modprobe nvidia 2>/dev/null; then
        say "the nvidia module is not loaded (nouveau has the card until a reboot); no device nodes to make"
        return 0
    fi
    for dev in /sys/bus/pci/devices/*; do
        [ "$(cat "$dev/vendor" 2>/dev/null)" = 0x10de ] || continue
        case "$(cat "$dev/class" 2>/dev/null)" in 0x03*) n=$((n + 1)) ;; esac
    done
    while [ "$i" -lt "$n" ]; do
        [ -e "/dev/nvidia$i" ] || mknod -m 666 "/dev/nvidia$i" c 195 "$i"
        i=$((i + 1))
    done
    [ -e /dev/nvidiactl ] || mknod -m 666 /dev/nvidiactl c 195 255
    if modprobe nvidia-uvm 2>/dev/null; then
        major="$(awk '$2 == "nvidia-uvm" {print $1}' /proc/devices)"
        if [ -n "$major" ]; then
            [ -e /dev/nvidia-uvm ] || mknod -m 666 /dev/nvidia-uvm c "$major" 0
            [ -e /dev/nvidia-uvm-tools ] || mknod -m 666 /dev/nvidia-uvm-tools c "$major" 1
        fi
    fi
    chmod 0666 /dev/nvidia[0-9]* /dev/nvidiactl /dev/nvidia-uvm /dev/nvidia-uvm-tools 2>/dev/null || true
    say "device nodes: $(printf '%s ' /dev/nvidia*)"
}
cmd_gpu_driver() {
    local card ver pkgs u want="${2-}" held
    card="$(gpu_card)"
    case "${1-}" in
        refresh)
            # apt's lists brought current, so the row's pulldown and its
            # update line say what is on offer now: Check for updates.
            have apt-get || return 0
            say "reading the package lists again"
            apt_get update -qq || warn "apt-get update did not finish; the lists are as they were" ;;
        install)
            if [ -z "$card" ]; then
                say "no NVIDIA card on this machine (lspci); nothing to install"
                return 0
            fi
            say "card: $card"
            if [ -n "$want" ] && ! printf '%s' "$want" | grep -qE '^nvidia-driver(-[0-9]{3})?(-open)?$'; then
                die "$want is not a driver package: nvidia-driver-NNN or nvidia-driver-NNN-open"
            fi
            ver="$(gpu_driver_version)"
            # The metapackage on the machine now, if any: the highest branch
            # dpkg holds installed.
            held=""
            if command -v dpkg-query >/dev/null 2>&1; then
                # shellcheck disable=SC2016
                # dpkg-query exits 1 when nothing matches, which under this
                # script's set -e and pipefail ended it without a word on a
                # machine with no driver (found on the dev node, 30 Sep).
                held="$(dpkg-query -W -f='${Package} ${db:Status-Abbrev}\n' 'nvidia-driver*' 2>/dev/null | awk '$2 ~ /^ii/ {print $1}' | sort -V | tail -1 || true)"
            fi
            if [ -n "$ver" ] && [ -n "$want" ] && [ -n "$held" ] && [ "$want" != "$held" ]; then
                die "$held is installed: remove it first, then install $want. One branch at a time, since their libraries do not mix"
            fi
            if [ -n "$ver" ] && command -v nvidia-smi >/dev/null 2>&1; then
                # Installed already: brought up to what apt has for its branch,
                # through its metapackages (the driver's, and the kernel
                # flavor's module one Ubuntu ships), which pull the rest.
                # Not every NVIDIA package by name with --only-upgrade: that
                # held the running kernel's prebuilt module, pinned to the old
                # version with no newer build for that kernel, and refused a
                # firmware package the new version names afresh, so apt
                # solved nothing and the row kept offering the update (bb-sandbox,
                # 8 Oct). Apt drops that kernel's module itself; the newest
                # kernel's is the one the restart boots.
                say "the NVIDIA driver $ver is installed; bringing it up to date"
                export DEBIAN_FRONTEND=noninteractive
                apt_get update -qq
                # shellcheck disable=SC2016
                pkgs="$(dpkg-query -W -f='${Package} ${db:Status-Abbrev}\n' 2>/dev/null \
                    | awk '$2 ~ /^ii/ && $1 ~ /^(nvidia-driver(-[0-9]+)?(-open)?|linux-(modules|objects|signatures)-nvidia-[0-9]+(-open)?-[a-z][a-z0-9-]*)$/ {print $1}' \
                    | tr '\n' ' ' || true)"
                [ -n "${pkgs// /}" ] || pkgs="$held"
                [ -n "${pkgs// /}" ] || die "no NVIDIA driver package is installed through apt here, so there is nothing for apt to update"
                # shellcheck disable=SC2086
                apt_get install -y -qq $pkgs \
                    || die "apt could not update it; its output above says why"
                say "the NVIDIA driver is $(gpu_driver_version) now"
            else
                GPU_DRIVER_PKG="$want" gpu_install_driver
                ver="$(gpu_driver_version)"
                [ -n "$ver" ] || die "the install ran, but no nvidia kernel module is there for this kernel ($(uname -r)); the apt output above says why"
                say "installed the NVIDIA driver $ver"
            fi
            gpu_nodes_unit
            if [ -d /sys/module/nvidia ] && nvidia-smi -L >/dev/null 2>&1; then
                cmd_gpu_nodes
                say "the driver has the card: $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null | head -1)"
            else
                say "it takes the card at the next boot, since nouveau holds it now: Reboot on this node's row in the Nodes page, which ends every session on it"
            fi ;;
        remove)
            have dpkg-query || die "the driver was not installed from here on this family: remove it the way it was installed"
            pkgs="$(gpu_driver_pkgs)"
            if [ -z "${pkgs// /}" ]; then
                say "no NVIDIA driver packages are installed here"
            else
                say "removing: $pkgs"
                export DEBIAN_FRONTEND=noninteractive
                # shellcheck disable=SC2086
                apt_purge_own $pkgs || die "apt could not remove them; its output above says why"
            fi
            # The packages first and these after (30 Sep): a removal apt
            # refused used to leave the machine with its driver and without
            # its display. The display runs on the driver, so it goes with
            # it, and the device nodes' unit too.
            if have systemctl; then
                for u in "$GPU_UNIT" "$GPU_NODES_UNIT"; do
                    systemctl disable --now "$u" >/dev/null 2>&1 || true
                    rm -f "/etc/systemd/system/$u.service"
                done
                systemctl daemon-reload >/dev/null 2>&1 || true
            fi
            rm -f "$GPU_CONF"
            gpu_state "none: the NVIDIA driver was removed"
            # A blacklist an earlier hand install left keeps nouveau off the
            # card for good; the packages' own go with them.
            rm -f /etc/modprobe.d/blacklist-nvidia-nouveau.conf
            if have update-initramfs; then update-initramfs -u >/dev/null 2>&1 || true; fi
            if [ -d /sys/module/nvidia ]; then
                say "removed; the loaded driver keeps the card until the next boot, when nouveau takes it back: Reboot on this node's row in the Nodes page"
            elif [ -z "$card" ]; then
                say "removed; there is no NVIDIA card here, and nothing tries for one at boot now"
            else
                say "removed; nouveau has the card"
            fi ;;
        *) die "usage: bb-sandbox gpu-driver install [PACKAGE]|remove|refresh" ;;
    esac
}

# --- the NVIDIA container toolkit as a card in the Library -------------
# What lets a container on this machine use the card: NVIDIA's runtime hook,
# which hands the driver's libraries and the device nodes to a container
# that asks for a GPU. Ubuntu and Debian do not carry it, so it comes from
# NVIDIA's own package source, added here with its signing key and taken
# away again on removal; Docker is told about the runtime and reloads its
# configuration, which it takes a runtime from without stopping a container.
# A restart would stop every one, and those with no restart policy stay
# down after it (the dev node's own), so it is the fallback only
# where a reload did not take. The machine's own, like the driver it needs.
NVCT_LIST=/etc/apt/sources.list.d/nvidia-container-toolkit.list
# The key as NVIDIA publishes it, armored: apt reads an .asc named by
# signed-by as it is, so nothing here needs gpg, which a minimal Ubuntu
# does not carry (the dev node, 30 Sep).
NVCT_KEY=/usr/share/keyrings/nvidia-container-toolkit-keyring.asc
NVCT_URL=https://nvidia.github.io/libnvidia-container
# nvct_key: that key, as this file carries it, and never one fetched while
# installing: a key that arrives with the packages it is to check holds
# them to nothing. NVIDIA changing its key is a change to this file.
#   NVIDIA CORPORATION (Open Source Projects) <cudatools@nvidia.com>
#   C95B 321B 61E8 8C18 09C4  F759 DDCA E044 F796 ECB0
#   as https://nvidia.github.io/libnvidia-container/gpgkey served it over
#   https on 20 Nov 2026, and the same bytes the AerieOS image's build
#   holds that source to (image/mkosi.sandbox/etc/apt/keyrings)
nvct_key() {
    cat <<'NVCTKEY'
-----BEGIN PGP PUBLIC KEY BLOCK-----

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
X7sqI6cXUDG4BjpS70ZRWF2x51ZTiq7DLTV/gGw2okfVjoWjzQY0ebrLd4IoNs80
lIHmXxa+JdwB6WupCUzKCKLcPsX/yPAmswPNGAuIMAv+PWhUUSMVtzOZldnlogGM
hbJ9UD2txFGGh9WoYc2vgX9KAaKryXcC6QMabv7JJU24HEJJDgbJEvtFM5PS8QMF
bXIZsYgICWpQXVChBbduXo9sD2TUDWYAniNaaw4LKxPRG+Ix4HAqkh1oNOLojO30
DO3r1/62FKE5/ykg3iSMTDR0iOES/leXCCIO9fRJT8+eucxyOQoY5ti7tjt1wm3H
nTB+Rz3E/E2qeLs2PN82aseccm1G06pmsMCUiWtmSV6HjdO2XufYprrGLSu0RrT3
sz5WHGUOY2iO40xHhSiXg3TcLZRpv30DQzxoUrx9Ff//rXLFznh+MksuvVD2roUR
BGz/en31FxAcBoex9nNraeOekbFen5b7Xrq9wnzM5xZvJN2QYB3vS0khz/ZgFyy5
444ALa9gwb29FZCfA4m59S2QoB8uPQGM+8gnusE6J8y4fvI59ugafidIkt86dZ3m
FsEME5XNmBGdNEo2flRVFfpG1IWds2Ba3IsdbYd9nzmbBW7/n0InVRDrIg==
=9QWY
-----END PGP PUBLIC KEY BLOCK-----
NVCTKEY
}
NVCT_DOCKER=/etc/docker/daemon.json
# Docker's note of the nvidia runtime, taken out of its configuration here
# rather than by the toolkit's own tool: `nvidia-ctk runtime configure
# --unset` left the entry in place on the dev node (30 Sep), naming a
# runtime whose binary the purge had just removed. Everything else in the
# file is kept as it is.
docker_forget_nvidia() {
    [ -s "$NVCT_DOCKER" ] || return 0
    python3 - "$NVCT_DOCKER" <<'NVCTPY'
import json
import os
import sys

f = sys.argv[1]
try:
    with open(f) as h:
        d = json.load(h)
except (OSError, ValueError):
    sys.exit(1)
rt = d.get("runtimes") if isinstance(d.get("runtimes"), dict) else {}
if "nvidia" not in rt and d.get("default-runtime") != "nvidia":
    sys.exit(0)
rt.pop("nvidia", None)
if rt:
    d["runtimes"] = rt
else:
    d.pop("runtimes", None)
if d.get("default-runtime") == "nvidia":
    d.pop("default-runtime")
with open(f + ".bb-new", "w") as h:
    json.dump(d, h, indent=4)
    h.write("\n")
os.replace(f + ".bb-new", f)
NVCTPY
}
cmd_gpu_container() {
    local pkgs
    case "${1-}" in
        install)
            have apt-get || die "the container toolkit is installed from here on Debian and Ubuntu only: on this family, from NVIDIA's repository for it"
            have docker || die "no docker on this machine, so there is no container to hand the card to"
            [ -n "$(gpu_driver_version)" ] || die "the NVIDIA driver is not installed on this machine: install it from the Library with this node picked first; the toolkit hands its libraries to a container"
            say "adding NVIDIA's package source for the container toolkit"
            # The key this file carries and the one line NVIDIA's own list
            # holds for its stable packages (apt fills in the architecture):
            # nothing is fetched until apt reads the source, and what it
            # reads there it holds to the key.
            nvct_key > "$NVCT_KEY" || { rm -f "$NVCT_KEY"; die "could not write the package source's signing key to $NVCT_KEY"; }
            chmod 0644 "$NVCT_KEY"
            # shellcheck disable=SC2016  # $(ARCH) is apt's to fill in
            printf 'deb [signed-by=%s] %s/stable/deb/$(ARCH) /\n' "$NVCT_KEY" "$NVCT_URL" > "$NVCT_LIST" \
                || { rm -f "$NVCT_LIST" "$NVCT_KEY"; die "could not write the package source's list to $NVCT_LIST"; }
            export DEBIAN_FRONTEND=noninteractive
            apt_get update -qq
            say "installing the NVIDIA container toolkit with apt"
            apt_get install -y -qq nvidia-container-toolkit || die "apt could not install it; its output above says why"
            say "telling Docker about the runtime; it reloads its configuration and running containers keep running"
            nvidia-ctk runtime configure --runtime=docker >/dev/null || die "nvidia-ctk could not write Docker's configuration"
            if have systemctl; then
                systemctl reload docker 2>/dev/null || true
                if ! docker info --format '{{json .Runtimes}}' 2>/dev/null | grep -q '"nvidia"'; then
                    say "Docker did not take the runtime on a reload, so it is restarted: a container with no restart policy stays down until it is started again"
                    systemctl restart docker || die "Docker did not come back after the restart: journalctl -u docker says why"
                fi
            fi
            say "installed: a compose file reserves the card with deploy.resources.reservations.devices (driver: nvidia)" ;;
        remove)
            have dpkg-query || die "the toolkit was not installed from here on this family: remove it the way it was installed"
            # shellcheck disable=SC2016
            pkgs="$(dpkg-query -W -f='${Package} ${db:Status-Abbrev}\n' 2>/dev/null \
                | awk '$2 ~ /^ii/ && $1 ~ /^(nvidia-container-toolkit|nvidia-container-toolkit-base|libnvidia-container1|libnvidia-container-tools)$/ {print $1}' \
                | tr '\n' ' ' || true)"
            if [ -n "${pkgs// /}" ]; then
                say "removing: $pkgs"
                export DEBIAN_FRONTEND=noninteractive
                # shellcheck disable=SC2086
                apt_purge_own $pkgs || die "apt could not remove them; its output above says why"
            else
                say "the NVIDIA container toolkit is not installed here"
            fi
            rm -f "$NVCT_LIST" "$NVCT_KEY"
            docker_forget_nvidia || warn "could not take the nvidia runtime out of $NVCT_DOCKER: it names a runtime that is no longer installed"
            if have systemctl && have docker; then
                systemctl reload docker 2>/dev/null || warn "Docker did not reload its configuration"
                # A reload takes a runtime on and does not take one off (the
                # dev node, 30 Sep): said, since docker info goes on naming it.
                if docker info --format '{{json .Runtimes}}' 2>/dev/null | grep -q '"nvidia"'; then
                    say "Docker goes on listing the nvidia runtime until it next restarts; nothing is behind it, and its configuration no longer names it"
                fi
            fi
            say "removed, with NVIDIA's package source" ;;
        *) die "usage: bb-sandbox gpu-container install|remove" ;;
    esac
}

# --- features ---------------------------------------------------------
# What a node has beyond the base, each an install and a remove, run by the
# provisioner's flag at enrollment and by the agent's `feature` system job
# from the Nodes page: one copy, so the two ways cannot drift. A marker
# under /etc/aerieos/features says AerieOS put it there, and lists the
# packages it added, so a remove takes those and leaves what the machine
# had before.
FEATURES_DIR=/etc/aerieos/features
os_family() {
    local ids
    ids="$(. /etc/os-release 2>/dev/null; printf ' %s %s ' "${ID:-}" "${ID_LIKE:-}")"
    case "$ids" in
        *" debian "*|*" ubuntu "*) echo deb ;;
        *" rhel "*|*" fedora "*|*" centos "*|*" rocky "*|*" almalinux "*) echo rhel ;;
        *" arch "*|*" archlinux "*) echo arch ;;
        *" suse "*|*" opensuse "*|*" opensuse-leap "*|*" opensuse-tumbleweed "*) echo suse ;;
        *" alpine "*) echo alpine ;;
        *) echo "" ;;
    esac
}
# The packages a feature needs here that are not installed yet, by family.
pkgs_missing() {
    local fam="$1"; shift
    local p
    for p in "$@"; do
        case "$fam" in
            deb) dpkg-query -W -f='${db:Status-Abbrev}' "$p" 2>/dev/null | grep -q '^ii' || printf '%s ' "$p" ;;
            rhel|suse) rpm -q "$p" >/dev/null 2>&1 || printf '%s ' "$p" ;;
            arch) pacman -Q "$p" >/dev/null 2>&1 || printf '%s ' "$p" ;;
            alpine) apk info -e "$p" >/dev/null 2>&1 || printf '%s ' "$p" ;;
        esac
    done
}
pkgs_add() {
    local fam="$1"; shift
    [ $# -gt 0 ] || return 0
    case "$fam" in
        deb) export DEBIAN_FRONTEND=noninteractive; apt_get update -qq; apt_get install -y -qq --no-install-recommends "$@" ;;
        rhel) dnf install -y -q "$@" ;;
        arch) pacman -S --noconfirm --needed --quiet "$@" ;;
        suse) zypper -n -q install --no-recommends "$@" ;;
        alpine) apk add -q "$@" ;;
    esac
}
# Exactly what is installed, one package a line: taken before and after an
# install, the difference is every package it added, dependencies included,
# so a remove takes those and no package that was orphaned before it.
pkgs_all() {
    case "$1" in
        deb) dpkg-query -W -f='${db:Status-Abbrev} ${Package}\n' 2>/dev/null | awk '$1 ~ /^ii/ {print $2}' | LC_ALL=C sort -u ;;
        rhel|suse) rpm -qa --qf '%{NAME}\n' 2>/dev/null | LC_ALL=C sort -u ;;
        arch) pacman -Qq 2>/dev/null | LC_ALL=C sort -u ;;
        alpine) apk info 2>/dev/null | LC_ALL=C sort -u ;;
    esac
}
# What is installed before a feature's packages go on, taken once the
# machine's own apt is done: an unattended upgrade under way when the list
# was read would finish while the install waits for it, and the kernel it
# brought be counted as the feature's and go with it at its remove.
pkgs_before() {
    [ "$1" != deb ] || apt_idle
    pkgs_all "$1"
}
pkgs_drop() {
    local fam="$1"; shift
    [ $# -gt 0 ] || return 0
    case "$fam" in
        deb) export DEBIAN_FRONTEND=noninteractive; apt_get purge -y -qq "$@" ;;
        rhel) dnf remove -y -q --noautoremove "$@" ;;
        arch) pacman -R --noconfirm "$@" ;;
        suse) zypper -n -q remove --clean-deps "$@" ;;
        alpine) apk del -q "$@" ;;
    esac
}
# swtpm gives a VM a TPM 2.0 (Windows 11 needs one); Alpine's is left out,
# so a TPM is refused by name there.
vmhost_pkgs() {
    case "$1:$(uname -m)" in
        deb:x86_64)  echo "qemu-system-x86 qemu-utils libvirt-daemon-system libvirt-clients cloud-image-utils ovmf virtiofsd swtpm swtpm-tools" ;;
        deb:aarch64) echo "qemu-system-arm qemu-efi-aarch64 qemu-utils libvirt-daemon-system libvirt-clients cloud-image-utils virtiofsd swtpm swtpm-tools" ;;
        rhel:*)      echo "qemu-kvm qemu-img libvirt-daemon-kvm libvirt-client edk2-ovmf xorriso virtiofsd swtpm swtpm-tools" ;;
        arch:x86_64) echo "qemu-base libvirt dnsmasq edk2-ovmf libisoburn virtiofsd swtpm" ;;
        suse:x86_64) echo "qemu-kvm libvirt-daemon-qemu libvirt-client qemu-ovmf-x86_64 xorriso virtiofsd swtpm" ;;
        alpine:x86_64) echo "qemu-system-x86_64 qemu-img libvirt-daemon libvirt-qemu ovmf xorriso dnsmasq virtiofsd" ;;
    esac
}
# A VM's shared folder through virtiofsd, which libvirt runs as root
# and which hands the guest's uids straight through: a file root wrote in
# the VM was root's in the project, and the VM's own account could write
# nothing. libvirt starts this in its place: every uid in the VM writes as
# the folder's owner here, and the folder's files are the VM's account's
# (uid 2000, which the agent's cloud-init gives it) inside.
product_found /usr/local/libexec '{slug}-virtiofsd'; VIRTIOFSD_WRAP="$REPLY"
vmhost_virtiofsd() {
    install -d -m 0755 /usr/local/libexec
    cat > "$VIRTIOFSD_WRAP" <<'WRAP'
#!/bin/sh
# AerieOS's virtiofsd for a VM's shared folder: see vmhost_virtiofsd in
# provision-linux.sh. libvirt passes --shared-dir; the rest goes through.
real=$(command -v virtiofsd || ls /usr/libexec/virtiofsd /usr/lib/qemu/virtiofsd 2>/dev/null | head -n 1)
dir="" prev=""
for a in "$@"; do
    [ "$prev" = "--shared-dir" ] && dir="$a"
    case "$a" in --shared-dir=*) dir="${a#*=}" ;; esac
    prev="$a"
done
[ -n "$dir" ] || exec "$real" "$@"
# Checked at every start, not only when the folder was picked: the agent
# gave the domain the folder's real path, so a link put anywhere along it
# since (the space's tree is its account's) would have virtiofsd serve where
# it leads, / included. And never a folder of root's, whose files the guest
# would write as root.
here=$(realpath -e -- "$dir" 2>/dev/null) || { echo "${0##*/}: $dir is not there" >&2; exit 1; }
[ "$here" = "$dir" ] || { echo "${0##*/}: $dir now leads to $here: not shared" >&2; exit 1; }
u=$(stat -c %u -- "$dir") g=$(stat -c %g -- "$dir")
[ "$u" != 0 ] || { echo "${0##*/}: $dir is root's: not shared" >&2; exit 1; }
# Without the capabilities that let a guest chmod or set the setuid bit on a
# file it does not own, or make a device node: a root-owned file left in the
# folder would otherwise become a setuid program here.
exec "$real" "$@" --modcaps=-fowner:-fsetid:-setfcap:-mknod \
    --translate-uid "squash-guest:0:$u:4294967295" --translate-gid "squash-guest:0:$g:4294967295" \
    --translate-uid "squash-host:0:2000:4294967295" --translate-gid "squash-host:0:2000:4294967295"
WRAP
    chmod 0755 "$VIRTIOFSD_WRAP"
    # AppArmor (Ubuntu, openSUSE) lets libvirt run virtiofsd by its own paths
    # alone: the wrapper is let in through the profile's local include, run
    # under libvirt's own profile, which hands virtiofsd its own as before.
    local prof
    for prof in usr.sbin.libvirtd usr.sbin.virtqemud; do
        [ -f "/etc/apparmor.d/$prof" ] && [ -d /etc/apparmor.d/local ] || continue
        grep -qs "$VIRTIOFSD_WRAP" "/etc/apparmor.d/local/$prof" \
            || printf '%s rix,\n' "$VIRTIOFSD_WRAP" >> "/etc/apparmor.d/local/$prof"
        have apparmor_parser && { apparmor_parser -r "/etc/apparmor.d/$prof" >/dev/null 2>&1 || warn "AppArmor did not reload $prof: a VM's shared folder may not start until the machine restarts"; }
    done
}
feature_vmhost() {
    local fam pkgs added n
    fam="$(os_family)"
    case "$1" in
        state) [ -f "$FEATURES_DIR/vmhost" ] && echo installed || echo absent ;;
        install)
            # Beside the controller the VMs run through the
            # root agent: the job account stays out of libvirt's group, which
            # is root on that machine, below.
            # No /dev/kvm is a machine that cannot run a VM at speed: a VM
            # whose host does not pass virtualization through, or a box with
            # it off in the firmware. Said, not emulated (tens of times slower).
            [ -e /dev/kvm ] || die "no /dev/kvm here, so VMs would run in software, tens of times slower. On a VM, its host must pass virtualization through: CPU mode host-passthrough (a NAS host: CPU Mode Host Passthrough; Proxmox: CPU type host) and nested KVM on in the host's kvm_intel or kvm_amd. On a machine of its own, turn VT-x or AMD-V on in its firmware"
            [ -n "$fam" ] || die "VM host is installed on the Debian, RHEL, Arch, openSUSE and Alpine families; this machine is none of them"
            pkgs="$(vmhost_pkgs "$fam")"
            [ -n "$pkgs" ] || die "no VM host packages for $(uname -m) on this family"
            # shellcheck disable=SC2086
            added="$(pkgs_missing "$fam" $pkgs)"
            say "VM host: KVM through libvirt"
            local before
            before="$(pkgs_before "$fam")"
            # The marker first, naming what it sets out to add, so a run that
            # fails part way still leaves what it may have put here on record.
            install -d -m 0755 "$FEATURES_DIR"
            printf 'packages=%s\n' "$added" > "$FEATURES_DIR/vmhost.partial"
            # shellcheck disable=SC2086
            pkgs_add "$fam" $added || die "the packages did not install; the output above says why ($FEATURES_DIR/vmhost.partial names what it set out to add)"
            added="$(LC_ALL=C comm -13 <(printf '%s\n' "$before") <(pkgs_all "$fam") | tr '\n' ' ')"
            have systemctl && { systemctl enable --now libvirtd >/dev/null 2>&1 || systemctl enable --now virtqemud.socket >/dev/null 2>&1 || true; }
            # Alpine's OpenRC, which has no systemctl.
            have rc-update && { rc-update add libvirtd default >/dev/null 2>&1; rc-service libvirtd start >/dev/null 2>&1 || true; }
            if [ "$BESIDE_CONTROLLER" = 1 ] || [ -s /etc/bb-session.wall ]; then
                getent group libvirt >/dev/null 2>&1 && gpasswd -d "$DOCKER_USER" libvirt >/dev/null 2>&1 || true
                say "the VMs here run through the root agent: ${DOCKER_USER} stays out of libvirt's group, which is root on the controller's own machine"
            else
                getent group libvirt >/dev/null 2>&1 && id -u "$DOCKER_USER" >/dev/null 2>&1 && usermod -aG libvirt "$DOCKER_USER"
            fi
            # The cached cloud images and each VM's disk, the jobs account's;
            # 0755 so libvirt's own account reaches the disks it is handed.
            # On the controller's own machine the root agent writes them, so
            # they are root's: the jobs account's, a link it left there had
            # root write over the file it named.
            vmown="$DOCKER_USER"
            { [ "$BESIDE_CONTROLLER" = 1 ] || [ -s /etc/bb-session.wall ]; } && vmown=root
            install -d -m 0755 -o "$vmown" /var/lib/aerieos/vms /var/lib/aerieos/vms/images /var/lib/aerieos/vms/disks
            vmhost_virtiofsd
            # Run again on a machine that has it (a package the feature has
            # gained since, UEFI's firmware), what it added before is kept.
            [ -f "$FEATURES_DIR/vmhost" ] && added="$(sed -n 's/^packages=//p' "$FEATURES_DIR/vmhost") $added"
            printf 'packages=%s\n' "$(printf '%s\n' $added | LC_ALL=C sort -u | tr '\n' ' ')" > "$FEATURES_DIR/vmhost"
            rm -f "$FEATURES_DIR/vmhost.partial"
            say "VM host installed${added:+ ($(printf '%s' "$added" | wc -w) packages added)}; ${DOCKER_USER} runs the VMs, and no session can" ;;
        remove)
            [ -f "$FEATURES_DIR/vmhost.partial" ] && [ ! -f "$FEATURES_DIR/vmhost" ] && mv "$FEATURES_DIR/vmhost.partial" "$FEATURES_DIR/vmhost"
            [ -f "$FEATURES_DIR/vmhost" ] || { say "VM host was not installed by AerieOS here; nothing to remove"; return 0; }
            if have virsh; then
                n="$(virsh -c qemu:///system list --all --name 2>/dev/null | grep -c . || true)"
                [ "${n:-0}" -eq 0 ] || die "${n} VM(s) are on this machine: remove them first, then VM host"
            elif [ -n "$(ls -A /var/lib/aerieos/vms/disks 2>/dev/null)" ]; then
                # No virsh to ask: disks still here are VMs' until shown otherwise.
                die "virsh is not here to say which VMs are defined, and /var/lib/aerieos/vms/disks holds disks: nothing removed"
            fi
            say "taking VM host off"
            rm -f "$VIRTIOFSD_WRAP"
            local prof
            for prof in usr.sbin.libvirtd usr.sbin.virtqemud; do
                [ -f "/etc/apparmor.d/local/$prof" ] && sed -i "\#$VIRTIOFSD_WRAP#d" "/etc/apparmor.d/local/$prof"
            done
            getent group libvirt >/dev/null 2>&1 && gpasswd -d "$DOCKER_USER" libvirt >/dev/null 2>&1 || true
            rm -rf /var/lib/aerieos/vms
            added="$(sed -n 's/^packages=//p' "$FEATURES_DIR/vmhost")"
            # shellcheck disable=SC2086
            [ -z "${added// /}" ] || pkgs_drop "$fam" $added || warn "the packages did not all come off; the output above says why"
            rm -f "$FEATURES_DIR/vmhost"
            say "VM host removed${added:+ ($(printf '%s' "$added" | wc -w) packages it had added)}; what was here before it stays" ;;
    esac
}
# The hosting-only box closed on itself: 80 and 443 in, and port 22
# as the door left it. Docker's published ports are DNAT'd in prerouting
# and never reach the input hook, so a compose that publishes 0.0.0.0:5432
# was open to the world whatever the input rules said: the forward chain
# drops any DNAT'd connection from outside the box's own bridges but on 80
# and 443. Its own table, as the door's is, re-applied at boot.
# What else comes in is what the machine is reached by: SSH on the ports its
# sshd listens on, which is not 22 on every machine, and the agent's screen
# relay from the controller's address alone, whichever interface that
# arrives on (the LAN or the tunnel).
#
# The ports sshd listens on here, as nft writes a set's members: from sshd's
# own reading of its configuration and from its listening sockets, 22 where
# neither says.
sshd_ports() {
    local ports
    ports="$( { sshd -T 2>/dev/null | awk '$1 == "port" {print $2}'
                ss -ltnpH 2>/dev/null | awk '/"sshd"/ {n = split($4, a, ":"); print a[n]}'; } \
              | grep -E '^[0-9]{1,5}$' | sort -un | tr '\n' ' ' || true)"
    ports="${ports% }"
    printf '%s' "${ports:-22}" | sed 's/ /, /g'
}
# The address this node knows its controller by, resolved; nothing where it
# has none or it does not resolve.
controller_ip() {
    local ctl ip
    ctl="$(python3 -c 'import json; print(json.load(open("/etc/aerieos/node.json")).get("controller", ""))' 2>/dev/null || true)"
    ctl="${ctl#*://}"; ctl="${ctl%%/*}"
    case "$ctl" in \[*) ctl="${ctl#\[}"; ctl="${ctl%%\]*}" ;; *) ctl="${ctl%%:*}" ;; esac
    [ -n "$ctl" ] || return 0
    ip="$(getent ahosts "$ctl" 2>/dev/null | awk 'NR==1 {print $1}' || true)"
    printf '%s' "$ip" | grep -E '^[0-9A-Fa-f:.]+$' || true
}
feature_firewall() {
    local ssh_rule su ssh_ports ctl_ip relay_rule=""
    case "$1" in
        state) [ -f /etc/aerieos/hosting-fw.nft ] && echo installed || echo absent ;;
        install)
            su="$(python3 -c 'import json; print(json.load(open("/etc/aerieos/node.json")).get("session_user", ""))' 2>/dev/null || true)"
            [ -z "$su" ] || die "the firewall is for a hosting-only node: it would shut the session port the controller reaches ${su}'s sessions on"
            have nft || pkgs_add "$(os_family)" nftables || true
            have nft || die "nft is not here and could not be installed"
            say "firewall: only 80 and 443 come in"
            ssh_ports="$(sshd_ports)"
            ssh_rule="tcp dport { ${ssh_ports} } accept"
            if for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do nft list table inet "${s}_door" >/dev/null 2>&1 && break; false; done; then
                ssh_rule="tcp dport { ${ssh_ports} } ip saddr 100.64.0.0/10 accept"
                printf '   SSH (port %s): through the door only, as it was closed\n' "$ssh_ports"
            else
                printf '   SSH (port %s): open, as no door closed it\n' "$ssh_ports"
            fi
            ctl_ip="$(controller_ip)"
            case "$ctl_ip" in
                "")  printf '   the screen relay (7684): closed, as the controller'"'"'s address is not known here\n' ;;
                *:*) relay_rule="tcp dport 7684 ip6 saddr ${ctl_ip} accept" ;;
                *)   relay_rule="tcp dport 7684 ip saddr ${ctl_ip} accept" ;;
            esac
            [ -z "$relay_rule" ] || printf '   the screen relay (7684): from the controller (%s) only\n' "$ctl_ip"
            install -d -m 0755 /etc/aerieos
            cat > /etc/aerieos/hosting-fw.nft <<NFT
# Written by bb-sandbox feature install firewall: 80 and 443 in, SSH as the door left it, the screen relay from the controller.
NFT_GONE
table inet NFT_TABLE
delete table inet NFT_TABLE
table inet NFT_TABLE {
    chain input {
        type filter hook input priority -5; policy drop;
        iifname "lo" accept
        ct state established,related accept
        ct state invalid drop
        meta l4proto { icmp, ipv6-icmp } accept
        udp sport 67 udp dport 68 accept
        udp sport 547 udp dport 546 accept
        iifname "docker0" accept
        iifname "br-*" accept
        iifname "tailscale0" accept
        udp dport 41641 accept
        tcp dport { 80, 443 } accept
        udp dport 443 accept
        ${ssh_rule}
        ${relay_rule}
    }
    chain forward {
        type filter hook forward priority -5; policy accept;
        ct state established,related accept
        iifname { "lo", "docker0" } accept
        iifname "br-*" accept
        ct status dnat meta l4proto tcp ct original proto-dst { 80, 443 } accept
        ct status dnat meta l4proto udp ct original proto-dst 443 accept
        ct status dnat drop
    }
}
NFT
            nft_named /etc/aerieos/hosting-fw.nft hosting
            nft -f /etc/aerieos/hosting-fw.nft || { rm -f /etc/aerieos/hosting-fw.nft; die "nft could not apply the firewall, so this box takes in what it did before"; }
            if have systemctl; then
                product_unit hosting-fw; fw_unit="$REPLY"
                cat > "/etc/systemd/system/$fw_unit.service" <<UNIT
[Unit]
Description=AerieOS: a hosting-only box takes in 80 and 443
After=network-pre.target
Before=docker.service
[Service]
Type=oneshot
ExecStart=$(command -v nft) -f /etc/aerieos/hosting-fw.nft
RemainAfterExit=yes
[Install]
WantedBy=multi-user.target
UNIT
                systemctl daemon-reload >/dev/null 2>&1 || true
                systemctl enable "$fw_unit" >/dev/null 2>&1 || true
            fi
            say "firewall on: a container that publishes another port is not reached from outside; nginx in front of it is the way" ;;
        remove)
            for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do
                have systemctl && { systemctl disable --now "$s-hosting-fw" >/dev/null 2>&1 || true; rm -f "/etc/systemd/system/$s-hosting-fw.service"; }
                have nft && nft delete table inet "${s}_hosting" >/dev/null 2>&1 || true
            done
            have systemctl && systemctl daemon-reload >/dev/null 2>&1 || true
            rm -f /etc/aerieos/hosting-fw.nft
            say "firewall off: this box takes in what its other rules allow" ;;
    esac
}
# The IOMMU on the kernel's command line: what passing a PCI
# device or a whole USB controller to a VM needs. One marked block in the
# bootloader's defaults, written by whichever of grubby, GRUB's defaults,
# extlinux or systemd-boot the machine boots by, and taken out the same way;
# the marker names the way so a remove undoes exactly that. The kernel
# reads it at the next boot, which is the person's to ask for.
AERIE_OS_SLOT="${AERIE_OS_SLOT_TOOL:-/usr/lib/aerieos-os/slot}"
# GRUB's block of the kernel's arguments, under every slug it was written with.
iommu_block_off() {
    local s
    for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do
        sed -i "/^# $s-iommu-begin\$/,/^# $s-iommu-end\$/d" /etc/default/grub
    done
}
feature_iommu() {
    local vendor args marker="$FEATURES_DIR/iommu" way="" f
    case "$1" in
        state) [ -f "$marker" ] && echo installed || echo absent ;;
        install)
            vendor="$(awk -F: '/^vendor_id/{gsub(/ /,"",$2); print $2; exit}' /proc/cpuinfo 2>/dev/null)"
            case "$vendor" in
                GenuineIntel) args="intel_iommu=on iommu=pt" ;;
                AuthenticAMD) args="amd_iommu=on iommu=pt" ;;
                *) die "the IOMMU switch is for an Intel or AMD machine; this one's CPU says ${vendor:-nothing}" ;;
            esac
            say "IOMMU: $args on the kernel's command line"
            install -d -m 0755 "$FEATURES_DIR"
            # AerieOS's GRUB ends every entry with aerie_args from its
            # environment block, which its slot tool sets.
            if [ -x "$AERIE_OS_SLOT" ] && bash "$AERIE_OS_SLOT" current >/dev/null 2>&1; then
                # shellcheck disable=SC2086 # the arguments, one word each
                bash "$AERIE_OS_SLOT" args $args || die "the boot's arguments could not be written to GRUB's environment"
                way=aerieos
            elif have grubby; then
                grubby --update-kernel=ALL --args="$args" || die "grubby did not take the arguments"
                way=grubby
            elif [ -f /etc/default/grub ]; then
                iommu_block_off
                printf '# %s-iommu-begin\nGRUB_CMDLINE_LINUX_DEFAULT="$GRUB_CMDLINE_LINUX_DEFAULT %s"\n# %s-iommu-end\n' "$PRODUCT_SLUG" "$args" "$PRODUCT_SLUG" >> /etc/default/grub
                grub_regen || die "GRUB's configuration did not regenerate; the block is in /etc/default/grub"
                way=grub
            elif [ -f /etc/update-extlinux.conf ]; then
                sed -i "s/^default_kernel_opts=\"\(.*\)\"/default_kernel_opts=\"\1 $args\"/" /etc/update-extlinux.conf
                update-extlinux >/dev/null 2>&1 || die "update-extlinux did not take it"
                way=extlinux
            elif [ -d /boot/loader/entries ]; then
                for f in /boot/loader/entries/*.conf; do
                    [ -f "$f" ] && sed -i "/^options /{/$args/!s/\$/ $args/}" "$f"
                done
                way=sdboot
            else
                die "no bootloader here that this knows (grubby, GRUB, extlinux, systemd-boot): add $args to the kernel's command line by hand"
            fi
            printf 'way=%s\nargs=%s\n' "$way" "$args" > "$marker"
            say "IOMMU on at the next restart ($args, by $way); restart the machine, and if its groups stay empty turn VT-d or AMD-Vi on in the firmware" ;;
        remove)
            [ -f "$marker" ] || { say "the IOMMU line was not put there by AerieOS; nothing to remove"; return 0; }
            way="$(sed -n 's/^way=//p' "$marker")"; args="$(sed -n 's/^args=//p' "$marker")"
            say "taking $args off the kernel's command line (by $way)"
            case "$way" in
                aerieos)
                    # shellcheck disable=SC2046,SC2086 # the names, one word each
                    bash "$AERIE_OS_SLOT" args-off $(printf '%s\n' $args | sed 's/=.*//') || warn "GRUB's environment did not take them off" ;;
                grubby) grubby --update-kernel=ALL --remove-args="$args" || warn "grubby did not take them off" ;;
                grub) iommu_block_off; grub_regen || warn "GRUB's configuration did not regenerate" ;;
                extlinux) sed -i "s/ $args//" /etc/update-extlinux.conf; update-extlinux >/dev/null 2>&1 || warn "update-extlinux did not take it" ;;
                sdboot) for f in /boot/loader/entries/*.conf; do [ -f "$f" ] && sed -i "s/ $args//" "$f"; done ;;
            esac
            rm -f "$marker"
            say "IOMMU off at the next restart" ;;
    esac
}
# The NVIDIA card to a VM: bound to vfio-pci from boot by its
# ids, so the host's driver never takes it and a VM's start finds it free;
# every function of the card (its sound beside it) goes with it. A file in
# modprobe.d, which AerieOS's /etc overlay keeps across boots; nvidia and
# nouveau wait on vfio-pci (softdep), so load order never decides. The
# drivers a system loads from its initramfs read the copy of modprobe.d in
# there, so that is built again with the file, and again without it. Takes
# a restart either way, said so; and where no other display card is here,
# that the machine's own screen goes with the card.
feature_gpuvm() {
    local marker="$FEATURES_DIR/gpuvm" sys="${AERIE_PCI_DEVICES:-/sys/bus/pci/devices}" etc="${AERIE_MODPROBE_DIR:-/etc/modprobe.d}"
    local conf ids="" dev vendor did other="" screen=""
    conf="$etc/aerieos-gpu-vm.conf"
    case "$1" in
        state) [ -f "$marker" ] && echo installed || echo absent ;;
        install)
            for dev in "$sys"/*; do
                vendor="$(cat "$dev/vendor" 2>/dev/null)"
                if [ "$vendor" != "0x10de" ]; then
                    case "$(cat "$dev/class" 2>/dev/null)" in 0x03*) other=1 ;; esac
                    continue
                fi
                did="$(cut -c3- "$dev/device" 2>/dev/null)"; [ -n "$did" ] || continue
                case ",$ids," in *",10de:$did,"*) ;; *) ids="${ids:+$ids,}10de:$did" ;; esac
            done
            [ -n "$ids" ] || die "no NVIDIA device on this machine (no PCI device of vendor 10de), so there is no card to give a VM"
            install -d -m 0755 "$FEATURES_DIR" "$etc"
            printf '# Written by AerieOS (the NVIDIA card to a VM): vfio-pci takes these before nvidia or nouveau can.\noptions vfio-pci ids=%s\nsoftdep nvidia pre: vfio-pci\nsoftdep nouveau pre: vfio-pci\n' "$ids" > "$conf"
            printf 'ids=%s\n' "$ids" > "$marker"
            initramfs_regen || warn "the boot image did not build again, so this machine's own driver may still take the card at the next restart"
            [ -n "$other" ] || screen="; it is this machine's only display card, so its own screen shows nothing from then on"
            say "the NVIDIA card ($ids) is vfio-pci's from the next restart: this machine and its containers will do without it, and one VM may take it$screen" ;;
        remove)
            rm -f "$conf" "$marker"
            initramfs_regen || warn "the boot image did not build again, so vfio-pci may still hold the card at the next restart"
            say "the NVIDIA card is this machine's again from the next restart" ;;
    esac
}
# The initramfs built again by whichever tool this family has, so it carries
# modprobe.d as it is now; nothing to do, and no failure, on a system that
# builds none of its own.
initramfs_regen() {
    if have update-initramfs; then update-initramfs -u >/dev/null 2>&1
    elif have dracut; then dracut --force --regenerate-all >/dev/null 2>&1
    elif have mkinitcpio; then mkinitcpio -P >/dev/null 2>&1
    fi
}
# GRUB's configuration written again from its defaults, by whichever
# command and path this family has.
grub_regen() {
    if have update-grub; then update-grub >/dev/null 2>&1
    elif have grub2-mkconfig; then grub2-mkconfig -o /boot/grub2/grub.cfg >/dev/null 2>&1
    elif have grub-mkconfig; then grub-mkconfig -o /boot/grub/grub.cfg >/dev/null 2>&1
    else return 1; fi
}
# The installed edition's parts as the own node's features:
# storage (ZFS, mergerfs, SnapRAID and SMART for the Storage page's pools and
# array) and shares (Samba and NFS), each installed with exactly its
# packages and removed with them, their services the machine's own, run by
# the root agent and never by the controller's account. On an AerieOS
# disk the packages are the image's (pkg says so when one is missing).
storage_pkgs() {
    case "$1" in
        deb) echo "zfsutils-linux mergerfs snapraid smartmontools$([ "${ID:-}" = debian ] && echo ' zfs-dkms')" ;;
        *) echo "" ;;
    esac
}
ups_pkgs() {
    case "$1" in
        deb) echo "nut" ;;
        *) echo "" ;;
    esac
}
shares_pkgs() {
    case "$1" in
        deb) echo "samba nfs-kernel-server" ;;
        *) echo "" ;;
    esac
}
# feature_pkgs ID OP PKGS WHAT: the install and remove every package feature
# shares: the marker naming what it set out to add, the packages added,
# the marker kept on a second run, exactly the added ones dropped.
feature_pkgs() {
    local id="${1:?}" op="$2" pkgs="$3" what="$4" fam added before
    fam="$(os_family)"
    case "$op" in
        state) [ -f "$FEATURES_DIR/$id" ] && echo installed || echo absent ;;
        install)
            [ "$fam" = deb ] || die "$what is installed on the Debian family for now; this machine is $(os_family || echo 'none of them')"
            [ -n "$pkgs" ] || die "no $what packages for this family"
            # shellcheck disable=SC2086
            added="$(pkgs_missing "$fam" $pkgs)"
            say "$what"
            before="$(pkgs_before "$fam")"
            install -d -m 0755 "$FEATURES_DIR"
            printf 'packages=%s\n' "$added" > "$FEATURES_DIR/$id.partial"
            # shellcheck disable=SC2086
            pkgs_add "$fam" $added || die "the packages did not install; the output above says why ($FEATURES_DIR/$id.partial names what it set out to add)"
            added="$(LC_ALL=C comm -13 <(printf '%s\n' "$before") <(pkgs_all "$fam") | tr '\n' ' ')"
            [ -f "$FEATURES_DIR/$id" ] && added="$(sed -n 's/^packages=//p' "$FEATURES_DIR/$id") $added"
            printf 'packages=%s\n' "$(printf '%s\n' $added | LC_ALL=C sort -u | tr '\n' ' ')" > "$FEATURES_DIR/$id"
            rm -f "${FEATURES_DIR:?}/${id:?}.partial" ;;
        remove)
            [ -f "$FEATURES_DIR/$id.partial" ] && [ ! -f "$FEATURES_DIR/$id" ] && mv "$FEATURES_DIR/$id.partial" "$FEATURES_DIR/$id"
            [ -f "$FEATURES_DIR/$id" ] || { say "$what was not installed by AerieOS here; nothing to remove"; return 0; }
            added="$(sed -n 's/^packages=//p' "$FEATURES_DIR/$id")"
            # shellcheck disable=SC2086
            [ -z "${added// /}" ] || pkgs_drop "$fam" $added || warn "the packages did not all come off; the output above says why"
            rm -f "${FEATURES_DIR:?}/${id:?}"
            say "$what removed${added:+ ($(printf '%s' "$added" | wc -w) packages it had added)}; what was here before it stays" ;;
    esac
}
feature_storage() {
    case "$1" in
        state) feature_pkgs storage state "" "" ;;
        install)
            feature_pkgs storage install "$(storage_pkgs "$(os_family)")" "storage: ZFS, mergerfs, SnapRAID and SMART"
            # The pools found at boot and their datasets mounted, and the
            # disks' SMART watched; nothing is made here, the Storage page does.
            have systemctl && { systemctl enable --now zfs-import-cache.service zfs-mount.service zfs-zed.service >/dev/null 2>&1 || true
                                systemctl enable --now smartmontools.service smartd.service >/dev/null 2>&1 || true; }
            say "storage installed: pools, an array and the disks' health are the Storage page's" ;;
        remove)
            if have zpool && [ -n "$(zpool list -H -o name 2>/dev/null)" ]; then
                die "a ZFS pool is on this machine ($(zpool list -H -o name 2>/dev/null | tr '\n' ' ')): export or destroy it on the Storage page first, then remove storage"
            fi
            have systemctl && systemctl disable --now smartd.service smartmontools.service >/dev/null 2>&1 || true
            feature_pkgs storage remove "" "storage" ;;
    esac
}
feature_shares() {
    case "$1" in
        state) feature_pkgs shares state "" "" ;;
        install)
            feature_pkgs shares install "$(shares_pkgs "$(os_family)")" "shares: Samba and NFS"
            # Served the moment a share is made (the Storage page writes
            # each), the daemons the machine's own units, never the controller's.
            install -d -m 0755 /etc/samba/smb.conf.d /etc/exports.d
            # Under the name the agent writes its shares by (shares.py), today's
            # on a machine that has none.
            product_found /etc/samba/smb.conf.d '{slug}.conf'
            grep -qF "include = $REPLY" /etc/samba/smb.conf 2>/dev/null \
                || printf '\n# AerieOS: the shares the Storage page makes.\ninclude = %s\n' "$REPLY" >> /etc/samba/smb.conf
            [ -f "$REPLY" ] || : > "$REPLY"
            have systemctl && { systemctl enable --now smbd.service nmbd.service nfs-server.service >/dev/null 2>&1 || true; }
            say "shares installed: each share is made on the Storage page, given to accounts there" ;;
        remove)
            if for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do [ -s "/etc/samba/smb.conf.d/$s.conf" ] || [ -s "/etc/exports.d/$s.exports" ] && break; false; done; then
                die "shares are served from this machine: remove them on the Storage page first, then shares"
            fi
            have systemctl && systemctl disable --now smbd.service nmbd.service nfs-server.service >/dev/null 2>&1 || true
            for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do
                sed -i "\\#^include = /etc/samba/smb.conf.d/$s.conf\$#d" /etc/samba/smb.conf 2>/dev/null || true
            done
            sed -i '/^# AerieOS: the shares the Storage page makes.$/d' /etc/samba/smb.conf 2>/dev/null || true
            feature_pkgs shares remove "" "shares" ;;
    esac
}
# ups: NUT in standalone mode on a USB UPS (usbhid-ups, the
# driver nearly every one answers), its monitor shutting the machine down
# cleanly on a low battery; the Power section reads it. The files are
# written once, ours, and left alone where a person changed them.
feature_ups() {
    local f pw
    case "$1" in
        state) feature_pkgs ups state "" "" ;;
        install)
            feature_pkgs ups install "$(ups_pkgs "$(os_family)")" "ups: NUT"
            install -d -m 0755 /etc/nut
            if ! grep -qs '^# AerieOS' /etc/nut/ups.conf; then
                printf '# AerieOS (the Features section): a USB UPS, standalone. Edit if yours needs another driver.\n[ups]\n    driver = usbhid-ups\n    port = auto\n    desc = "UPS"\n' > /etc/nut/ups.conf
            fi
            if ! grep -qs '^# AerieOS' /etc/nut/upsd.users; then
                pw="$(head -c 24 /dev/urandom | base64 | tr -d '/+=' | head -c 20)"
                printf '# AerieOS (the Features section)\n[monuser]\n    password = %s\n    upsmon primary\n' "$pw" > /etc/nut/upsd.users
                printf '# AerieOS (the Features section): the machine shuts down cleanly when the UPS says low battery.\nMONITOR ups@localhost 1 monuser %s primary\nSHUTDOWNCMD "/sbin/shutdown -h +0"\nMINSUPPLIES 1\nPOLLFREQ 5\nPOLLFREQALERT 5\nHOSTSYNC 15\nDEADTIME 15\nPOWERDOWNFLAG /etc/killpower\nRBWARNTIME 43200\nNOCOMMWARNTIME 300\nFINALDELAY 5\n' "$pw" > /etc/nut/upsmon.conf
                chmod 0640 /etc/nut/upsd.users /etc/nut/upsmon.conf
                chgrp nut /etc/nut/upsd.users /etc/nut/upsmon.conf 2>/dev/null || true
            fi
            printf '# AerieOS (the Features section)\nMODE=standalone\n' > /etc/nut/nut.conf
            have systemctl && { systemctl enable --now nut-driver-enumerator.service nut-server.service nut-monitor.service >/dev/null 2>&1 || true; }
            say "ups installed: a USB UPS answers on This machine's Power section; the machine shuts down cleanly on a low battery" ;;
        remove)
            have systemctl && systemctl disable --now nut-monitor.service nut-server.service >/dev/null 2>&1 || true
            for f in /etc/nut/ups.conf /etc/nut/upsd.users /etc/nut/upsmon.conf /etc/nut/nut.conf; do
                grep -qs '^# AerieOS' "$f" && rm -f "$f"
            done
            feature_pkgs ups remove "" "ups" ;;
    esac
}
FEATURE_IDS="vmhost firewall iommu storage shares ups gpuvm"
cmd_feature() {
    local op="${1-}" id="${2-}"
    case "$op" in install|remove|state) ;; *) die "usage: bb-sandbox feature install|remove|state ID (one of: ${FEATURE_IDS})" ;; esac
    case " $FEATURE_IDS " in *" $id "*) ;; *) die "no such feature: ${id:-none named}; one of: ${FEATURE_IDS}" ;; esac
    "feature_${id}" "$op"
}

case "${1-}" in
    # The menu only when asked for by name, and only at a terminal:
    # a bare bb-sandbox reached from a run of the enroll
    # script opened it on a VPS's console, where its keys did not work and
    # the run could not go on. The enroll script and the Nodes tab are the
    # way to configure a node; this is the by-hand fallback.
    menu)        [ -t 0 ] && [ -t 1 ] || die "the menu needs a terminal: run sudo bb-sandbox menu from a shell"
                 if have whiptail; then menu_whiptail; else menu_plain; fi ;;
    "")          sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'
                 printf '\nCommands: list, check, settings, add-nfs, add-share, remove, appdata, readonly, uninstall; menu for the interactive one.\n' ;;
    uninstall)   shift; cmd_uninstall "$@" ;;
    gpu)         cmd_gpu ;;
    gpu-display) cmd_gpu_display ;;
    gpu-off)     cmd_gpu_off ;;
    gpu-driver)  shift; cmd_gpu_driver "${1-}" "${2-}" ;;
    gpu-nodes)   cmd_gpu_nodes ;;
    gpu-container) shift; cmd_gpu_container "${1-}" ;;
    list)        shift; if [ "${1-}" = "--json" ]; then cmd_list_json; else cmd_list; fi ;;
    add-nfs)     shift; cmd_add_nfs "${1-}" ;;
    add-share)   shift; cmd_add_share "${1-}" ;;
    remove)      shift; cmd_remove "${1-}" ;;
    check)       cmd_check ;;
    appdata)     shift; cmd_appdata "${1-}" ;;
    readonly)    shift; cmd_readonly "${1-}" "${2-on}" ;;
    settings)    cmd_settings ;;
    sdk)         shift; cmd_sdk "$@" ;;
    feature)     shift; cmd_feature "${1-}" "${2-}" ;;
    -h|--help|help)
        sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//' ;;
    *) die "unknown command: $1. Try: bb-sandbox --help" ;;
esac
BBSANDBOX
# Alpine's cloud image has no /usr/local/sbin until something makes it.
install -d -m 0755 /usr/local/sbin
install -m 0750 "$BBSANDBOX_TMP" /usr/local/sbin/bb-sandbox
rm -f "$BBSANDBOX_TMP"
# ...and under AerieOS's own name: aerie-sandbox runs it, with the
# same arguments. The file stays where the units and the agent look for it.
printf '#!/bin/sh\n# AerieOS'"'"'s tool for this machine, under its own name: bb-sandbox, as installed.\nexec /usr/local/sbin/bb-sandbox "$@"\n' > /usr/local/sbin/aerie-sandbox
chmod 0750 /usr/local/sbin/aerie-sandbox
# Root's, and nobody else's: 0750 root:root. Anyone the operator has given
# sudo reaches it as `sudo bb-sandbox`, which is how it is meant to be run;
# it refuses to run as anyone but root anyway. The docker account cannot read
# it, let alone run it, which is most of what "bb cannot reconfigure this
# machine" means in practice.
chown root:root /usr/local/sbin/bb-sandbox 2>/dev/null || true
# Checked rather than assumed: this is the step that failed silently enough to
# leave an old copy in place and a new one nowhere.
[ -s /usr/local/sbin/bb-sandbox ] \
    || { warn "bb-sandbox did not install"; exit 1; }

# The account jobs run as. Recorded now because it is decided here and
# nowhere else: bb-sandbox reads it for the accounts it sets up, and guessing
# it from whoever ran sudo is wrong the moment this box is administered from
# an account of its own.
if [ -f /etc/bb-sandbox.conf ] \
   && grep -q '^DOCKER_USER=' /etc/bb-sandbox.conf 2>/dev/null; then
    sed -i "s|^DOCKER_USER=.*|DOCKER_USER=${USER_NAME}|" /etc/bb-sandbox.conf
else
    printf 'DOCKER_USER=%s\n' "$USER_NAME" >> /etc/bb-sandbox.conf
fi
printf '   /usr/local/sbin/bb-sandbox: run it as root to add mounts later\n'

say "shares"
# Written to fstab rather than mounted once, because a sandbox that comes back
# from a reboot without a share it builds from is a sandbox that builds the
# wrong thing rather than failing. bb-sandbox does the writing, and keeps doing it
# every time a share is added after today: one implementation, not a copy per
# entry point.
declare -a MOUNTED=()
# A share that will not mount is reported, not fatal. set -e would otherwise
# abandon the rest of provisioning (the tcp option, the closing summary) over
# an NFS export that is not ready yet, which is the most ordinary way for this
# to fail and the one the check below exists to report.
for spec in "${SHARES[@]:-}"; do
    [ -n "$spec" ] || continue
    /usr/local/sbin/bb-sandbox add-share "$spec" || warn "$spec did not mount; see the check below"
    p="${spec%:ro}"; MOUNTED+=("${p#*:}")
done
for spec in "${NFS[@]:-}"; do
    [ -n "$spec" ] || continue
    /usr/local/sbin/bb-sandbox add-nfs "$spec" || warn "$spec did not mount; see the check below"
    p="${spec%:ro}"; MOUNTED+=("${p##*:}")
done
# SELinux stays enforcing on the RHEL family (nothing here needs it off),
# but by default it stops a container from reading an NFS mount, which is
# exactly what a dev instance's bind of a share is. One boolean,
# persistent, says containers may; the mounts themselves are unaffected.
# Set whenever SELinux enforces, not only when --nfs was given on this
# run: a share added later through the Nodes tab goes through bb-sandbox,
# which does not know this, and the boolean costs nothing with no NFS.
if command -v getenforce >/dev/null 2>&1 && [ "$(getenforce 2>/dev/null)" = Enforcing ]; then
    setsebool -P virt_use_nfs 1 2>/dev/null \
        || warn "could not set virt_use_nfs, so containers will be refused the NFS shares until it is on"
fi
# Checked rather than assumed, which is the difference between finding out now
# and finding out from an app that came up with no data. bb-sandbox owns the
# check for the same reason it owns the writing (one implementation), and the
# operator can run it again any day with `bb-sandbox check`.
if [ "${#MOUNTED[@]}" -gt 0 ]; then
    /usr/local/sbin/bb-sandbox check || true
fi

# Docker listens on its socket and nothing else. An open 2375 is root on this
# machine to anyone who can reach it, and AerieOS will not talk to one
# anyway: ssh is the only way in, which is why no port has to be opened here.
if [ -f /etc/systemd/system/docker.service.d/tcp.conf ]; then
    say "closing tcp/2375, which an earlier run opened"
    rm -f /etc/systemd/system/docker.service.d/tcp.conf
    systemctl daemon-reload
    systemctl restart docker
fi

# --- the agent ------------------------------------------------------------
# With --controller and --token this machine also becomes a node: it dials
# the controller, takes jobs, and reports what it has. The agent is one
# Python file the controller itself serves, fetched with the enroll token,
# so nothing else has to be published or kept in step, and it runs under
# systemd as root ONLY so that it can drop to ${USER_NAME} for every job it
# runs, and so that phase 5's system jobs (mounts, network) have somewhere to
# run. The credential it ends up holding (/etc/aerieos/node.json, 0600)
# opens that node's own row and nothing else.
AGENT=/usr/local/sbin/aerieos-agent
# THE SESSIONS ARE NOT THIS UNIT'S TO KILL. systemd's default KillMode is
# control-group: a stop takes every process in the cgroup with it, and the
# agent's cgroup holds the terminals it opens, the tmux servers under them and
# the Claude sessions inside those. So pressing Update agent ended every
# conversation on the machine, mid-work, with nothing said. The
# agent's own shutdown already stops what is its to stop: its terminals, and now
# its jobs. KillMode=process makes systemd's half match that.
AGENT_KILLMODE='KillMode=process'
# ...and a build the kernel kills for memory is the build's end, not the
# agent's: systemd's default OOMPolicy stops the whole unit, and every
# session's builds, suites and emulator are in it.
[ "$INIT" = systemd ] && AGENT_KILLMODE="${AGENT_KILLMODE}
OOMPolicy=continue"
# The agent in the fence with the sessions and jobs it starts,
# and first for the kernel to take if the machine itself runs out: it comes
# back by Restart=always, where the system's own services may not.
if [ "$INIT" = systemd ] && [ -n "${fenced:-}" ]; then
    AGENT_KILLMODE="${AGENT_KILLMODE}
Slice=${FENCE}
OOMScoreAdjust=200"
fi

AGENT_DESC="AerieOS node agent - dials in to the controller and runs its jobs"
# A script run again after its token was spent, on the machine it enrolled:
# a run that stops past the enrollment (a unit that will not start, a
# firewall that refuses a rule) has enrolled the node and used the token,
# and the same file would stop at the download with the rest undone. It
# goes on as the node this machine already is: nothing is enrolled, and the
# session port, the features and the door's port 22 follow.
enroll_now=""
[ -z "$CONTROLLER" ] || enroll_now=1
if [ -n "$enroll_now" ] && enrolled_with "$CONTROLLER" && token_refused; then
    say "agent: this machine is ${CONTROLLER}'s node already and the token was used; going on as the node it is"
    enroll_now=""
fi
if [ -n "$enroll_now" ]; then
    say "agent: enrolling with ${CONTROLLER}"
    # shellcheck disable=SC2046
    pkg $(pkg_names python)
    # The sealed sign-ins' cryptography: X25519 and
    # ChaCha20-Poly1305 from the family's package of the cryptography library.
    # shellcheck disable=SC2046
    pkg $(pkg_names pycrypto)
    hdr="$(mktemp)"
    # Tried again on a transient answer, as the own node's download is.
    pinned_at "$CONTROLLER" "${CTL_KEY:-}"
    curl -fsSL ${CTL_KEY:+-k --pinnedpubkey "$CTL_KEY"} ${PIN_HOST[@]+"${PIN_HOST[@]}"} --retry 6 --retry-delay 3 --retry-connrefused -D "$hdr" -H @<(printf 'Authorization: Bearer %s\n' "${TOKEN}") \
         "${PIN_URL%/}/api/v1/agent/download" -o "${AGENT}.new" \
        || { warn "could not download the agent from ${CONTROLLER}. Is that the dashboard's address, and is the token unused?"; rm -f "$hdr" "${AGENT}.new"; exit 1; }
    # Held to what the Enroll script carries, before any of it runs as root
    # (agent_proved): the script's digest, and the release's signature under
    # the release key, checked with the cryptography library installed just
    # above. The digest the controller sends with the file stands in only
    # for a script that carries none.
    want="$(agent_sent "$hdr" x-agent-digest)"
    rm -f "$hdr"
    agent_proved "${AGENT}.new" "$want" || { rm -f "${AGENT}.new"; exit 1; }
    chmod 755 "${AGENT}.new"; mv -f "${AGENT}.new" "$AGENT"
    agents_stop
    tokf="$(token_handed)"
    "$AGENT" enroll --controller "$CONTROLLER" --token-file "$tokf" --user "$USER_NAME" \
        ${SESSION_NAME:+--session-user "$SESSION_NAME"} ${REACH:+--reach "$REACH"} \
        ${DOOR:+--door "$DOOR"} ${DOOR_HOST:+--door-host "$DOOR_HOST"} \
        ${RELEASE_KEY:+--release-key "$RELEASE_KEY"} ${CONTROLLER_PIN:+--pin "$CONTROLLER_PIN"} \
        --store "data=${STORE_DATA}" --store "toolchains=${STORE_TOOLCHAINS}" \
        --store "cache=${STORE_CACHE}" --store "artifacts=${STORE_ARTIFACTS}" \
        --store "appdata=${STORE_APPDATA}" \
        || { rm -f "$tokf"; agents_back
             [ "${#AGENTS_STOPPED[@]}" = 0 ] || warn "the enrollment did not go through; the agent this machine was running is started again, as the node it was"
             exit 1; }
    rm -f "$tokf"
    # The tunnel into the node's own record: the agent binds the
    # screen relay to its address there, and reports it.
    if [ -n "$WG_ADDR" ]; then
        node_record_set tunnel "$WG_ADDR" >/dev/null
    fi
    svc_install aerieos-agent "$AGENT_DESC" "${AGENT} run" "$AGENT_KILLMODE"
    names_old_service
elif [ -f /etc/aerieos/node.json ]; then
    # Enrolled on an earlier run. A machine that lost the agent itself keeps its
    # identity and takes it back here, as an AerieOS root from before /usr/local
    # lasted did at every boot. The agent does NOT keep itself current
    # (the dashboard's Update button queues that as a job, and nothing runs
    # it unasked), so a re-run here is the console path to the same thing:
    # fetch what the controller ships with this node's own token, and the
    # release's signature beside it, and put it in only where the node would
    # take it as an update: the installed agent is asked (agent_swap). The
    # token never leaves this shell.
    # The accounts' homes too: a machine that lost them with the old root keeps
    # the accounts in /etc, and a session or an install has nowhere to write.
    for who in "${USER_NAME:-}" "${SESSION_NAME:-}"; do
        [ -n "$who" ] || continue
        home="$(getent passwd "$who" | cut -d: -f6)"
        case "$home" in
            /home/*) if [ ! -d "$home" ]; then
                         install -d -m 0700 -o "$who" -g "$(id -gn "$who")" "$home"
                         cp -a /etc/skel/. "$home/" 2>/dev/null || true
                         chown -R "$who:$(id -gn "$who")" "$home"
                         say "agent: $home made again for $who"
                     fi ;;
        esac
    done
    say "agent: already enrolled; checking the controller for a newer agent"
    # ...and under what the node holds its controller to, as its record
    # says it: the controller's key (curl's --pinnedpubkey, with -k leaving
    # the authorities out, as the first enrollment fetches), the system's
    # authorities for a public hostname, or nothing on plain http. A node
    # that pinned a certificate from before keys were pinned has no form
    # curl takes: its token is sent to nobody, and Update agent on its row
    # is the way on.
    ctl=""; tok=""; pin=""; held=""
    read -r ctl tok pin < <(python3 -c 'import json, sys; d = json.load(open(sys.argv[1])); print(d.get("controller", ""), d.get("token", ""), d.get("pin") or "-")' "$NODE_RECORD" 2>/dev/null || true)
    if [[ "$pin" =~ ^sha256//[A-Za-z0-9+/]{43}=$ ]]; then held="$pin"; fi
    if [ -n "$ctl" ] && [ -n "$tok" ] && [[ "$pin" == sha256:* ]]; then
        warn "this node holds its controller to a certificate, which this script cannot check a fetch against: the installed agent is left as it is. Update agent on the node's row updates it"
    elif [ -n "$ctl" ] && [ -n "$tok" ]; then
        hdr="$(mktemp)"
        pinned_at "$ctl" "$held"
        if curl -fsSL ${held:+-k --pinnedpubkey "$held"} ${PIN_HOST[@]+"${PIN_HOST[@]}"} -D "$hdr" -H @<(printf 'Authorization: Bearer %s\n' "${tok}") \
                "${PIN_URL%/}/api/v1/agent/download" -o "${AGENT}.new" 2>/dev/null; then
            agent_swap "${AGENT}.new" "$(agent_sent "$hdr" x-agent-digest)" "$(agent_sent "$hdr" x-agent-sig)"
        else
            warn "could not fetch the agent from ${ctl}. Is the controller up? The installed agent is left as it is"
            rm -f "${AGENT}.new"
        fi
        rm -f "$hdr"
    else
        warn "/etc/aerieos/node.json carries no controller or token; re-enroll with a fresh token to update"
    fi
    # The session account is part of the enrollment record, and a node
    # enrolled before there was one carries none, so a re-run that made
    # the account has to say so in the record too, or the agent keeps
    # reporting "no session account" and the dashboard keeps the button
    # dead. Written here rather than by re-enrolling: a re-enrollment is a
    # NEW node row, and every project bound to the old one would lose it.
    if [ -n "$(node_record_set session-user "${SESSION_NAME:-}")" ]; then
        say "agent: sessions now run as ${SESSION_NAME:-nobody}; restarting the agent"
        svc_restart aerieos-agent 2>/dev/null || true
    fi
    # A node still running under a name before, met by a re-run
    # with no token: the same agent, the same record, under the new service.
    # The old one is stopped first; where the controller could not be asked
    # for the agent just now, the one installed is what the new name runs.
    for _s in $PRODUCT_EARLIER_SLUGS; do
        if [ -e "/usr/local/sbin/$_s-agent" ] && ! grep -q "exec $AGENT" "/usr/local/sbin/$_s-agent" 2>/dev/null; then
            svc_stop "$_s-agent"
            [ -s "$AGENT" ] || cp -p "/usr/local/sbin/$_s-agent" "$AGENT"
        fi
    done
    svc_active aerieos-agent || svc_install aerieos-agent "$AGENT_DESC" "${AGENT} run" "$AGENT_KILLMODE"
    names_old_service
fi

# Public port 22 shut only now, with the node enrolled and the door's client
# up: a run that closed it first and then could not enroll left the person
# coming back in through the KVM (11 Oct). The loopback (cloudflared's
# path) and a tailnet address are left alone; its own table, re-applied at
# boot by a unit where this machine has systemd. After both ways a run with
# a controller ends up enrolled (enrolled now, or already this controller's
# node with its token spent), and never on a run that names no controller.
door_close="$DOOR_CLOSE22"
[ -n "$CONTROLLER" ] || door_close=0
door_up=""
case "$DOOR" in
    cloudflared) systemctl is-active --quiet cloudflared 2>/dev/null && door_up=1 ;;
    tailscale)   tailscale status >/dev/null 2>&1 && door_up=1 ;;
esac
if [ -n "$DOOR" ] && [ "$door_close" = 1 ] && [ -z "$door_up" ]; then
    warn "port 22 stays open: the door (${DOOR}) is not up yet, and closing 22 without it would lock this machine"
fi
if [ -n "$DOOR" ] && [ "$door_close" = 1 ] && [ -n "$door_up" ]; then
    say "port 22: closed to the internet (the door is the way in)"
    printf '   a connection already open on it, this one included, stays up; a new one comes through the door\n'
    # shellcheck disable=SC2046
    command -v nft >/dev/null 2>&1 || pkg $(pkg_names nft) >/dev/null 2>&1 || true
    install -d -m 0755 /etc/aerieos
    cat > /etc/aerieos/door-22.nft <<'NFT'
# Written by AerieOS's provision-linux.sh: port 22 from the loopback and the tailnet only.
NFT_GONE
table inet NFT_TABLE
delete table inet NFT_TABLE
table inet NFT_TABLE {
    chain input {
        type filter hook input priority -10; policy accept;
        tcp dport 22 iifname "lo" accept
        tcp dport 22 ip saddr 100.64.0.0/10 accept
        tcp dport 22 ct state established,related accept
        tcp dport 22 drop
    }
}
NFT
    nft_named /etc/aerieos/door-22.nft door
    if nft -f /etc/aerieos/door-22.nft 2>/dev/null; then
        if [ "$INIT" = systemd ]; then
            product_unit door-22; door_unit="$REPLY"
            cat > "/etc/systemd/system/$door_unit.service" <<UNIT
[Unit]
Description=AerieOS: port 22 reachable through the door only
After=network-pre.target
[Service]
Type=oneshot
ExecStart=$(command -v nft) -f /etc/aerieos/door-22.nft
RemainAfterExit=yes
[Install]
WantedBy=multi-user.target
UNIT
            systemctl enable "$door_unit" >/dev/null 2>&1 || true
        fi
    else
        warn "nft could not apply the port 22 rule, so port 22 stays as it was"
    fi
fi

# --- the features asked for -------------------------------------------
# Each through bb-sandbox's own install, the one the Nodes page's Features
# section runs later: after the enrollment, so a run that cannot enroll
# leaves the machine as it found it, and a feature that cannot go on here
# (no /dev/kvm for a VM host) is said without failing the enrollment.
for f in "${FEATURES_WANT[@]}"; do
    /usr/local/sbin/bb-sandbox feature install "$f" \
        || warn "${f} did not install; the node is enrolled without it, and its Features section on the Nodes page can try again"
done

# The session port's firewalld rules, taken out: the rich rules this script
# writes, by their exact shape (one address accepted on one tcp port from
# 7681 to 7689, the ports the relay has had), and no other rule that names
# such a port. The dashboard's 7680 is not among them, so a rule a person
# wrote for it stays.
session_rich_rules_gone() {
    local r
    { firewall-cmd --permanent --list-rich-rules 2>/dev/null \
        | grep -E '^rule family="ipv[46]" source address="[0-9A-Fa-f:.]+" port port="768[1-9]" protocol="tcp" accept$' \
        | while IFS= read -r r; do
            firewall-cmd --permanent --remove-rich-rule="$r" >/dev/null 2>&1 || true
        done; } || true
}

# --- the session port, to the controller only (roadmap #24, phase 10b) -----
# The agent's screen relay listens on this machine's LAN address, port 7684,
# so the controller can carry a terminal or a VM's screen to it, signed. Every
# terminal kind comes in on that one port: a session's, its read-only twin,
# and a container's shell as the docker account. The relay checks the
# controller's signature, and the port is still opened to the controller's
# address and nothing else, with nftables,
# in a table of this script's own that leaves whatever else the machine
# filters alone. Re-applied at boot by a unit, and rewritten here on every
# run, so a controller that moved is one re-run away.
ctl_url="$CONTROLLER"
[ -n "$ctl_url" ] || ctl_url="$(python3 -c 'import json; print(json.load(open("/etc/aerieos/node.json")).get("controller", ""))' 2>/dev/null || true)"
if [ -n "$SESSION_NAME" ] && [ -n "$ctl_url" ]; then
    say "session port: 7684 (the screen relay: terminals and VMs' screens) open to the controller only"
    ctl_host="${ctl_url#*://}"; ctl_host="${ctl_host%%/*}"; ctl_host="${ctl_host%%:*}"
    ctl_host="${ctl_host#\[}"; ctl_host="${ctl_host%\]}"
    ctl_ip="$(getent ahosts "$ctl_host" 2>/dev/null | awk 'NR==1{print $1}' || true)"
    if [ -z "$ctl_ip" ]; then
        warn "could not resolve the controller's host ${ctl_host}, so the session port is NOT filtered"
    elif systemctl is-active --quiet firewalld 2>/dev/null; then
        # firewalld owns nftables here (the RHEL family, or a Debian that
        # chose it): a table of our own beside it would be flushed on its
        # next reload. Its rich rule says the same thing (the port to the
        # controller and to nobody else), and the default zone already drops
        # what no rule allows. Rewritten on every run, like the table, and
        # the rules an earlier run wrote taken out first.
        case "$ctl_ip" in *:*) fam=ipv6 ;; *) fam=ipv4 ;; esac
        session_rich_rules_gone
        firewall-cmd --permanent --add-rich-rule="rule family=\"${fam}\" source address=\"${ctl_ip}\" port port=\"7684\" protocol=\"tcp\" accept" >/dev/null
        firewall-cmd --reload >/dev/null
        printf '   firewalld: from %s (%s); everything else dropped\n' "$ctl_host" "$ctl_ip"
    else
        # shellcheck disable=SC2046
        command -v nft >/dev/null 2>&1 || pkg $(pkg_names nft) >/dev/null 2>&1 || true
        case "$ctl_ip" in *:*) fam=ip6 ;; *) fam=ip ;; esac
        install -d -m 0755 /etc/aerieos
        cat > /etc/aerieos/session-ports.nft <<EOF
# Written by AerieOS's provision-linux.sh: the agent's screen relay, reachable from the
# controller (${ctl_host}) and the loopback, and from nowhere else.
NFT_GONE
table inet NFT_TABLE
delete table inet NFT_TABLE
table inet NFT_TABLE {
    chain input {
        type filter hook input priority -10; policy accept;
        tcp dport { 7684 } iifname "lo" accept
        tcp dport { 7684 } ${fam} saddr ${ctl_ip} accept
        tcp dport { 7684 } drop
    }
}
EOF
        nft_named /etc/aerieos/session-ports.nft session
        if nft -f /etc/aerieos/session-ports.nft 2>/dev/null; then
            # ...and again at every boot, the way this init runs a one-shot:
            # a unit, an OpenRC local.d script, or a line in rc.local.
            nft_cmd="$(command -v nft) -f /etc/aerieos/session-ports.nft"
            case "$INIT" in
                systemd)
                    cat > /etc/systemd/system/aerieos-session-ports.service <<EOF
[Unit]
Description=AerieOS: the session port open to the controller only
After=network-pre.target
Wants=network-pre.target
Before=network.target aerieos-agent.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=${nft_cmd}

[Install]
WantedBy=multi-user.target
EOF
                    systemctl daemon-reload
                    systemctl enable aerieos-session-ports >/dev/null 2>&1 || true ;;
                openrc)
                    install -d -m 0755 /etc/local.d
                    printf '#!/bin/sh\n# AerieOS: the session port open to the controller only\n%s\n' "$nft_cmd" \
                        > /etc/local.d/aerieos-session-ports.start
                    chmod 0755 /etc/local.d/aerieos-session-ports.start
                    rc-update add local default >/dev/null 2>&1 || true ;;
                runit)
                    touch /etc/rc.local; chmod 0755 /etc/rc.local
                    grep -qF "$nft_cmd" /etc/rc.local || printf '%s\n' "$nft_cmd" >> /etc/rc.local ;;
            esac
            printf '   from %s (%s); everything else dropped\n' "$ctl_host" "$ctl_ip"
        else
            warn "nft could not apply the rule, so the session port is NOT filtered"
        fi
    fi
fi

# This machine's own address for the closing lines, as the tool above finds
# its own (that copy is the tool's, written into another file).
my_ip() {
    hostname -I 2>/dev/null | awk '{print $1}' | grep . \
        || ip -4 route get 1.1.1.1 2>/dev/null | awk '{for (i=1;i<=NF;i++) if ($i=="src") print $(i+1)}' | head -1 \
        || true
}
ip="$(my_ip || true)"
if [ "${#WARNINGS[@]}" -gt 0 ]; then
    say "the pre-flight warned about ${#WARNINGS[@]} thing(s), still true:"
    for w in "${WARNINGS[@]}"; do printf '   - %s\n' "$w"; done
fi
# Where the machine is, which is all anybody needs from here: an enrolled
# node dials OUT, so the controller is told the address by the agent rather
# than given one.
cat <<EOF

== done

This machine is at ${ip:-<this-vm>}. A web UI a container here publishes is
reachable at http://${ip:-<this-vm>}:<port> directly, because this VM has its
own address on your network.

What this machine mounts:
EOF

# Asked of bb-sandbox rather than echoed back from the arguments. Re-running
# with no --share and no --nfs is the ordinary way to pick up a newer
# bb-sandbox, and the old summary then printed a heading with nothing under it
# on a machine with three mounts, which reads as "none", on the exact question
# this whole design turns on.
/usr/local/sbin/bb-sandbox list || true

if [ -f /etc/aerieos/node.json ]; then
    cat <<EOF

As a node: the agent is running ($(case "$INIT" in systemd) echo "systemctl status aerieos-agent" ;; openrc) echo "rc-service aerieos-agent status" ;; runit) echo "sv status aerieos-agent" ;; esac)) and the
Nodes page should show this machine live within a minute. It dials out, so
nothing was opened here for it. Jobs run as ${USER_NAME}.

  sudo aerieos-agent status    what this node is, and does the controller answer
EOF
    if [ -n "$SESSION_NAME" ]; then
        cat <<EOF

Sessions run here too, as ${SESSION_NAME}: the agent's screen relay listens on
this machine's LAN address (port 7684) and opens a terminal for each one the
controller carries to it (a session's, its read-only twin, or a container's
shell as the docker account), running bb-tty from the bb the controller ships, so a session of any agent (Claude, ChatGPT, Copilot) on
a space bound to this node lives on this machine, in its synced copy of
the space at /workspace, which the agent makes and keeps in step with the
controller's. Each person signs in to each agent on this node from its
row on the dashboard's Installed page (Machines, Installed), once per account.

bb itself is not on this account's PATH: it is the controller's, fetched
into the toolchain store by the agent (<store>/<scope>/.bb/current/scripts/aerie)
and put on PATH for ${USER_NAME} and ${SESSION_NAME} by
${SESSION_PROFILE}. A shell as either account has it;
this one does not, and needs none.
EOF
    fi
fi

cat <<EOF

Those paths have to be the ones AerieOS uses. A compose file resolves a
relative bind against whoever runs the container, so a path that means
something different on each side is an app that comes up with no data.

Two accounts, and the split is deliberate:

  ${USER_NAME}   runs Docker and answers ssh. This is the one jobs run as.
        No sudo, and it cannot run bb-sandbox: reconfiguring this machine
        is not what it is for.
  ${SESSION_NAME:-(none)}  is the one a Claude SESSION works as. In kvm for
        the emulator and in NO docker group: docker is root on a machine
        with a daemon, and this is the account that edits your source.

This script makes no administrator account. Whatever already has root here
(your own account, a cloud image's ubuntu or ec2-user, or root) runs
sudo bb-sandbox menu to change what this machine mounts (or the verbs below).

Worth knowing rather than discovering: ${USER_NAME} is in the docker group, and
that group is root on this machine to anyone who wants it. This VM exists to be
wrecked, so that is the arrangement and not a hole in it. What the split buys
is that the machine's own configuration (the fstab deciding what it mounts,
and read-only) is not one command away from a session that wandered.

  sudo bb-sandbox settings     what is mounted here, for its path mapping
  sudo bb-sandbox check        is every mount really there
EOF
