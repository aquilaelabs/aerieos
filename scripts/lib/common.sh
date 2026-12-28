#!/usr/bin/env bash
# Shared helpers for AerieOS startup scripts.
# shellcheck shell=bash

# The product's names, from the one table beside this file (lib/names):
# PRODUCT_NAME, PRODUCT_COMMAND, PRODUCT_SAY and the rest, and a variable
# set under a prefix the product had before taken over under today's
# (lib/takeover.sh). Nothing here or in what sources this spells a name.
# shellcheck source=lib/takeover.sh
. "${BASH_SOURCE[0]%/*}/takeover.sh"
PRODUCT_SAY="${PRODUCT_SAY:-${0##*/}}"

BUILDER_HOME="${BUILDER_HOME:-/home/builder}"
WORKSPACE="${WORKSPACE:-/workspace}"

# Boot's finish line, as a file rather than a log line.
#
# The dashboard is started BY a hook (15-dashboard.sh) and the hooks after it
# keep running. So anything the dashboard measures in that window is measuring
# a half-built container, and `aerie doctor`'s answer there is not just early, it
# is wrong, and it is cached for half an hour, so it stays wrong.
#
# In /run rather than the run folder (lib/boot.sh), which is 0700 root because it holds the
# redaction table; the marker is meant to be read by the builder user. Cleared
# at the top of every boot: neither /run nor /tmp is a mount of its own here,
# so both survive a `docker restart` and a marker left from last time would say
# "ready" before this boot had done anything. server.py names the same path.
# Under the product's slug, or the one a boot before this release wrote.
product_found /run '{slug}-ready'
BOOT_READY_FILE="${BOOT_READY_FILE:-$REPLY}"

# Which half of AerieOS this process is running on (roadmap #21, #24).
#
# `controller` is the management instance: the dashboard, the notebook, the
# queue and the record. `node` is a machine that enrolled with a controller
# and runs its jobs and, since roadmap #24, its SESSIONS: the same bb-tty
# starts Claude there, in the node's synced copy of the project, with this
# library answering for a machine that keeps no /config and has no owner.
#
# AERIE_ROLE is not a setting on this image: the AGENT sets it, in the
# environment every session it starts on a node inherits. This container is
# always a controller. Read here rather than only in the entrypoint because
# bb, bb-tty and the account helpers below all have a node answer that
# differs, and all three run on a node out of the bundle.
# Matched in the shell, in either case, with no process started: this is
# asked dozens of times in one aerie call.
bb_role() {
    case "${AERIE_ROLE:-controller}" in
        [Nn][Oo][Dd][Ee]|[Ww][Oo][Rr][Kk][Ee][Rr]|[Aa][Gg][Ee][Nn][Tt]) printf 'node' ;;
        *) printf 'controller' ;;
    esac
}

# on_node: true on a node. The four account helpers, bb's notebook verbs
# and bb-tty all branch on it, so it is one word rather than a case each.
on_node() {
    case "${AERIE_ROLE:-controller}" in
        [Nn][Oo][Dd][Ee]|[Ww][Oo][Rr][Kk][Ee][Rr]|[Aa][Gg][Ee][Nn][Tt]) return 0 ;;
    esac
    return 1
}

# bb_scope_dir PROJECT [ACCOUNT]: this account's AerieOS cache folder for
# one space on this machine, into _bb_scope: where bb-tty keeps a session's
# launcher, its scope and its token, and where aerie and the hooks read
# them back. The one place the shell builds the path, as scopedir.scope_dir
# is Python's, since a reader has to look where the writer wrote. The
# account is AERIE_ACCOUNT_UID unless one is named, and it is in the path on
# purpose: on a node every account's ~/.cache is a link to the base
# home's, so the id is all that separates two accounts' files. With no home
# to keep it under, a folder of this user's own in /tmp. Set rather than
# printed, so aerie's token read, made by every verb that signs in, starts
# no process for it.
bb_scope_dir() {
    local base="${XDG_CACHE_HOME:-${HOME:+$HOME/.cache}}" who="${2-${AERIE_ACCOUNT_UID:-}}"
    if [ -z "$base" ]; then
        # No home: a folder at a name anybody can guess, so held as this
        # user's own, and a path nothing is at where it is not.
        base="/tmp/bb-scope-${UID:-$(id -u)}"
        bb_own_dir "$base" || { warn "$base is not this user's own folder (a link, a file, or another user's): remove it"; base="/nonexistent/bb-scope-refused"; }
    fi
    # Under the slug this home keeps the accounts' folders by (today's on a
    # new one): found by u/ itself, since another of AerieOS's folders may be
    # under today's slug in the same cache already.
    product_found "$base" '{slug}/u'
    _bb_scope="$REPLY/${who:-_none}/project/$1"
}

# bb_own_dir DIR - DIR as a folder only this user writes, for what is kept
# at a path under the shared temporary folder that is known in advance: a
# name anybody can guess is a name anybody can put a link or a folder of
# their own at first. Made 0700 where it is not there; refused (1) where it
# is a link, not a folder, or another user's. In a sticky folder nobody
# else can swap a folder this user owns, so the check holds while it does.
# owndir.own_dir is Python's.
bb_own_dir() {
    local d="$1"
    [ -L "$d" ] && return 1
    [ -d "$d" ] || mkdir -m 700 "$d" 2>/dev/null || [ -d "$d" ] || return 1
    [ ! -L "$d" ] && [ -d "$d" ] && [ -O "$d" ] || return 1
    chmod 700 "$d" 2>/dev/null
}

# bb_keep_file - the kept test fixture's file into _bb_keep. The file is
# sourced by whoever attaches to the fixture, so it lives in a folder of
# this user's own (bb_own_dir); 1, with _bb_keep empty, where that folder
# is somebody else's.
bb_keep_file() {
    local d="${TMPDIR:-/tmp}/bb-suite-${UID:-$(id -u)}"
    _bb_keep=""
    bb_own_dir "$d" || return 1
    _bb_keep="$d/keep"
}



# What the command says of its own starts with the table's word in brackets.
log()  { printf '[%s] %s\n'        "$PRODUCT_SAY" "$*"; }
warn() { printf '[%s] WARN: %s\n'  "$PRODUCT_SAY" "$*" >&2; }
die()  { printf '[%s] ERROR: %s\n' "$PRODUCT_SAY" "$*" >&2; exit 1; }

# holds_refused: whether a start the state gate refuses is held on the
# dashboard's port with the page that says why (dashboard/holding.py). The
# container edition's alone, which its entrypoint says: a bare-metal
# install goes back by itself when a new release does not answer, and tells
# by whether anything answers on that port.
holds_refused() {
    [ "${AERIE_HOLD_REFUSED:-}" = 1 ] && [ "${AERIE_INSTALL:-}" != bare-metal ] \
        && [ -f /opt/aerieos/scripts/dashboard/holding.py ] && command -v python3 >/dev/null 2>&1
}

# hold_refused [STATE]: that page, in this process's place, until STATE is
# one this build starts on; a return where no page is held (holds_refused).
# Root hands it to the ids the container's account runs under, by number:
# the boot asks before it has remapped the account, and those ids are the
# ones the state folder is readable to.
hold_refused() {
    local state="${1:-${DASHBOARD_STATE:-/config}}"
    holds_refused || return 0
    warn "the reason is served on port ${DASHBOARD_PORT:-7680} until ${state} is one this build starts on"
    if [ "$(id -u)" -eq 0 ] && command -v gosu >/dev/null 2>&1; then
        exec gosu "${PUID:-99}:${PGID:-100}" python3 -u /opt/aerieos/scripts/dashboard/holding.py "$state"
    fi
    exec python3 -u /opt/aerieos/scripts/dashboard/holding.py "$state"
}

# heavy_first: this process, and all it starts from here on, the kernel's
# to take before the session that ran it when the machine's memory runs out
# (on 22 Nov a Gradle build, its emulator and a CI run filled a node,
# every process at the agent's 200, and the sessions dropped with them).
# A build, a test run, a command run through aerie and the emulator call it
# first; a Gradle daemon, a suite's browsers and the emulator's qemu inherit
# it. Any process may raise its own score, never lower it, so one already
# higher (a CI job's, GitHub's runner sets 500) is left as it is.
HEAVY_OOM_SCORE=500
heavy_first() {
    local now
    now="$(cat /proc/self/oom_score_adj 2>/dev/null)" || return 0
    [ "${now:-0}" -lt "$HEAVY_OOM_SCORE" ] 2>/dev/null || return 0
    { echo "$HEAVY_OOM_SCORE" > /proc/self/oom_score_adj; } 2>/dev/null || true
}

# mem_room_mb: the memory, in MB, this process may still take before the
# machine or its share of it runs short. The machine's MemAvailable,
# or less where the cgroup it runs in, or one above it, is held to less: a
# CI runner's share of the machine, the fence a node keeps its sessions and
# jobs in. A cgroup's room is its ceiling (the lower of where it is slowed
# and where it is killed) less what it holds, its pages cached from disk
# left out (all but shared memory, which only swap could free), as
# MemAvailable leaves them out. On 22 Nov a CI run on a node counted the
# machine's memory alone, beside a session's Gradle build and emulator, and
# the node ran out with both sessions on it.
# mem_ceiling_mb: the most this process could ever hold, in MB: the
# machine's memory, or the lowest of those ceilings. What a wait for room
# asks for is a share of it (heavy_room_wait): on a 4 GB node the fence is
# 2 GB whole, sessions and agent in it, and 2 GB free there never came.
mem_room_mb() { mem_read; printf '%s\n' "$MEM_ROOM"; }
mem_ceiling_mb() { mem_read; printf '%s\n' "$MEM_CEIL"; }
mem_read() {
    local cg dir lim hi cur cold left
    MEM_ROOM="$(awk '/^MemAvailable:/ { print int($2 / 1024) }' /proc/meminfo 2>/dev/null)"
    MEM_ROOM="${MEM_ROOM:-99999}"
    MEM_CEIL="$(awk '/^MemTotal:/ { print int($2 / 1024) }' /proc/meminfo 2>/dev/null)"
    MEM_CEIL="${MEM_CEIL:-99999}"
    cg="$(sed -n 's/^0:://p' /proc/self/cgroup 2>/dev/null)"
    dir="/sys/fs/cgroup${cg%/}"
    # Every cgroup from this process's up to the root this process sees, the
    # root included: in a container with a cgroup namespace of its own the
    # process's cgroup reads as / and the container's ceiling is that root's
    # (a host's own root has none to read).
    while [ -n "$cg" ]; do
        case "$dir" in /sys/fs/cgroup|/sys/fs/cgroup/*) ;; *) break ;; esac
        lim="$(cat "$dir/memory.max" 2>/dev/null)"; hi="$(cat "$dir/memory.high" 2>/dev/null)"
        case "$hi" in ''|max) ;; *) case "$lim" in ''|max) lim="$hi" ;; *) [ "$hi" -lt "$lim" ] && lim="$hi" ;; esac ;; esac
        cur="$(cat "$dir/memory.current" 2>/dev/null)"
        case "$lim" in ''|max) ;; *)
            [ $(( lim / 1048576 )) -lt "$MEM_CEIL" ] && MEM_CEIL=$(( lim / 1048576 ))
            if [ -n "$cur" ]; then
                cold="$(awk '$1 == "file" { f = $2 } $1 == "shmem" { m = $2 } END { print f - m }' "$dir/memory.stat" 2>/dev/null)"
                left=$(( (lim - cur + ${cold:-0}) / 1048576 ))
                [ "$left" -ge 0 ] || left=0
                [ "$left" -lt "$MEM_ROOM" ] && MEM_ROOM="$left"
            fi ;;
        esac
        [ "$dir" = /sys/fs/cgroup ] && break
        dir="${dir%/*}"
    done
    return 0
}

# is_true VALUE: accepts true/1/yes/on in any case.
# bb_setting KEY [DEFAULT]: a Settings-tab value out of
# /config/settings.json, else the default. Booleans come out as the words
# true/false, so is_true reads them. jq is in the image; without it, or without
# the file, the answer is the default, never a crash at boot.
bb_setting() {
    local f="${DASHBOARD_STATE:-/config}/settings.json" v=""
    if [ -r "$f" ] && command -v jq >/dev/null 2>&1; then
        v="$(jq -r --arg k "$1" \
              'if has($k) and .[$k] != null then (.[$k] | tostring) else empty end' \
              "$f" 2>/dev/null || true)"
    fi
    printf '%s' "${v:-${2:-}}"
}

is_true() {
    case "$(printf '%s' "${1:-}" | tr '[:upper:]' '[:lower:]')" in
        true|1|yes|y|on) return 0 ;;
        *) return 1 ;;
    esac
}

# is_mountpoint PATH: is this path a bind mount from the host?
#
# Used to tell a directory this container owns from one that belongs to the
# server: the projects folder is mounted whole now, so /workspace is somebody's
# share rather than a scratch directory we made, and changing its ownership is
# not ours to do.
is_mountpoint() {
    local p="${1%/}"
    [ -n "$p" ] || return 1
    awk -v p="$p" '$5 == p { found = 1 } END { exit !found }' /proc/self/mountinfo
}

# sdk_root: where downloadable SDKs live.
#
# The image is the wrong home for them: /opt is discarded on every update, so
# anything installed there is downloaded again on a weekly schedule, and the
# toolchains are large enough (a system image is a couple of GB, the emulator
# 800MB) for that to be the dominant cost of an update. A mounted share keeps
# them outside the image entirely: installed once, kept forever, shared by
# every toolchain that can be told where to unpack.
#
# SDK_ROOT is that share, /sdk by default. Without one (nobody mapped it),
# this falls back to the home volume, which also persists but is the
# operator's own directory rather than a place to put 30GB.
# sdk_store_root: the toolchain store as the operator mapped it (the share,
# or the home volume's .sdk). What the marker and the settings name.
sdk_store_root() {
    local root="${SDK_ROOT:-/sdk}"
    # ...and the one place the name means something else. The agent on a node
    # exports SDK_ROOT as the SCOPE directory (<store>/linux-x86_64), because
    # that is also what it sets BUILDER_HOME and ANDROID_HOME from, and a CI
    # runner's .env carries the same (agent.mjs asserts it). Here SDK_ROOT is
    # the store, which sdk_root then scopes, so taking the agent's at its word
    # scoped it twice: /mnt/SDK/linux-x86_64/linux-x86_64, a directory that
    # does not exist, and every toolchain on the node read as not installed
    # while it sat there. One name, two meanings; this is where they
    # meet, so this is where it is settled. Guarded on the scope directory NOT
    # containing another of the same name, so a store somebody really did call
    # linux-x86_64 is still taken at its word.
    if [ "$(basename "$root")" = "$(sdk_scope)" ] && [ ! -d "$root/$(sdk_scope)" ]; then
        root="$(dirname "$root")"
    fi
    # A node's store is the one its agent names, whoever writes it: read as
    # unwritable, it gave way to the account's own home, where an install
    # typed at that machine landed and nothing there looked for it.
    if on_node && [ -n "${SDK_ROOT:-}" ] && [ -d "$root" ]; then
        printf '%s' "$root"
        return 0
    fi
    # The store itself, or this machine's own directory in it: on a node the
    # store is the agent's (root's) and the jobs account writes only its
    # node's directory, so judged on the store alone a local store read as
    # unwritable and every install went under BUILDER_HOME/.sdk, scoped
    # again, where nothing looked (Rocky Linux on a test install).
    if [ -d "$root" ] && { [ -w "$root" ] || [ -w "$root/$(sdk_scope)" ]; }; then
        # /sdk is the image's own default and exists in the image whether or
        # not anybody mapped a share there, so it has to prove it is a mount
        # before anything large is written to it. Any other path is one the
        # operator chose (a subdirectory of another share, say) and is
        # taken at its word; silently ignoring it and using the home volume
        # instead is the behavior this branch exists to avoid.
        if [ "$root" != /sdk ] || is_mountpoint "$root"; then
            printf '%s' "$root"
            return 0
        fi
    fi
    printf '%s' "${BUILDER_HOME:-${HOME:-/home/builder}}/.sdk"
}

# sdk_scope: this machine's directory in the store, so machines sharing one
# never land binaries on top of each other. On a node the agent names it
# (AERIE_SDK_SCOPE), its node id; this container, which has no node id,
# keeps its own under <os>-<arch> as uname spells them (linux-x86_64).
sdk_scope() {
    if [ -n "${AERIE_SDK_SCOPE:-}" ]; then printf '%s' "$AERIE_SDK_SCOPE"; return; fi
    printf '%s-%s' "$(uname -s | tr '[:upper:]' '[:lower:]')" "$(uname -m)"
}

# sdk_root: where THIS machine's toolchains are, the store's scope directory.
# Every install, probe and PATH entry is relative to this.
sdk_root() { printf '%s/%s' "$(sdk_store_root)" "$(sdk_scope)"; }

# sdk_share_images [STORE] applies the layout's standing rule: the Android
# system images live once under <store>/shared/android/system-images, and
# this scope's android/system-images is a link to them. A real directory that
# grew there (a first install on a fresh store) is moved under shared and
# linked. Run at boot (45-sdk.sh). (The one-time move of a flat store into
# its scope ran on 9 Sep 2026 and was taken out again.)
sdk_share_images() {
    local store="${1:-$(sdk_store_root)}" scoped e
    [ -d "$store" ] || return 0
    scoped="$store/$(sdk_scope)"
    # The system images, shared.
    local mine="$scoped/android/system-images" shared="$store/shared/android/system-images"
    if [ -d "$mine" ] && [ ! -L "$mine" ]; then
        if [ ! -d "$shared" ]; then
            mkdir -p "$(dirname "$shared")" && mv "$mine" "$shared" \
                && log "toolchain store: the android system images are shared across platforms"
        else
            for e in "$mine"/*; do
                [ -e "$e" ] || continue
                [ -e "$shared/$(basename "$e")" ] || mv "$e" "$shared/"
            done
            rmdir "$mine" 2>/dev/null || log "toolchain store: $mine still holds images the shared copy also has; remove it by hand"
        fi
    fi
    if [ -d "$shared" ] && [ -d "$scoped/android" ] && [ ! -e "$mine" ] && [ ! -L "$mine" ]; then
        ln -s "../../shared/android/system-images" "$mine" 2>/dev/null || true
    fi
    return 0
}

# sdk_have ROOT NAME: is a toolchain installed under the toolchain store root?
sdk_have() {
    [ -d "$1/$2" ] && [ -n "$(ls -A "$1/$2" 2>/dev/null)" ]
}

# sdk_find NAME: where a toolchain actually is, the share if it holds it,
# otherwise the home volume's root, otherwise nothing.
#
# The two can both be real. Anything installed before a share was mapped sits
# on the home volume, and mapping one must not make it vanish, which it did:
# PATH lost three toolchains and the dashboard called them uninstalled while
# 8GB of them sat on disk. Same rule the Android package directories follow,
# for the same reason: a thing that exists is never hidden behind an empty
# directory somewhere else. Installs still go to the share; this is only
# about finding what is already there.
# A toolchain the operator deliberately removed.
#
# Two startup hooks fetch things on a fresh share (the browsers, the
# emulator) because a container that comes up "ready" with `aerie capture shot` broken
# is worse than a slow first boot. But a fresh share and a share somebody just
# cleared look identical, so an uninstall used to last until the next restart
# and no further. This is how the intent outlives it: `aerie toolchains remove` leaves a
# marker, `aerie toolchains install` clears it, and a hook that finds one keeps its
# hands off. On the share, because an image update must not forget it.
sdk_removed_marker() {
    printf '%s/.removed/%s' "$(sdk_root)" "$(printf '%s' "$1" | tr ':/' '--')"
}

# sdk_off NAME: whether this project's settings switch the toolchain off for
# its sessions: bb-tty exports the list, and to bb it is not there.
sdk_off() {
    case " ${AERIE_TOOLCHAINS_OFF:-} " in *" $1 "*) return 0 ;; esac
    return 1
}

sdk_find() {
    local name="$1" root fallback
    ! sdk_off "$name" || return 1
    root="$(sdk_root)"
    fallback="${BUILDER_HOME:-${HOME:-/home/builder}}/.sdk"
    if sdk_have "$root" "$name"; then printf '%s/%s' "$root" "$name"; return 0; fi
    if [ "$fallback" != "$root" ] && sdk_have "$fallback" "$name"; then
        printf '%s/%s' "$fallback" "$name"; return 0
    fi
    return 1
}

# run_as_builder CMD...: drop privileges when we happen to be root, to the
# controller's account: the image's builder through gosu, or the account a
# bare-metal install made through setpriv (AERIE_ACCOUNT and AERIE_DROP, set by
# lib/boot.sh's caller).
run_as_builder() {
    if [ "$(id -u)" -ne 0 ]; then
        "$@"
    elif [ "${AERIE_DROP:-gosu}" = setpriv ]; then
        setpriv --reuid="${AERIE_ACCOUNT:-builder}" --regid="${PGID:-$(id -g "${AERIE_ACCOUNT:-builder}")}" \
            --init-groups "$@"
    else
        gosu "${AERIE_ACCOUNT:-builder}" "$@"
    fi
}

# bb_log_dir: where the persistent log lives. Priority: explicit AERIE_LOG_DIR
# env, then a mounted /logs volume (the optional template/compose mapping),
# then the Settings tab's Storage path for logs (paths.json, which
# logs.log_dir reads too), then the default inside /config. The two readers
# disagreed once the path was moved: the boot wrote one directory and the
# sweep, Clear and the downloads read the other.
bb_log_dir() {
    local moved=""
    if [ -n "${AERIE_LOG_DIR:-}" ]; then
        printf '%s' "$AERIE_LOG_DIR"
    elif [ -d /logs ]; then
        printf '%s' /logs
    else
        [ -r "${DASHBOARD_STATE:-/config}/paths.json" ] && moved="$(python3 -c \
            'import json,sys; print(json.load(open(sys.argv[1])).get("logs") or "")' \
            "${DASHBOARD_STATE:-/config}/paths.json" 2>/dev/null || true)"
        printf '%s' "${moved:-${DASHBOARD_STATE:-/config}/logs}"
    fi
}

# bb_image_log: the ledger of images this container has actually run.
#
# The one fact nothing else here keeps. The container is recreated on every
# image update, so its own stamp answers only "what is running now"; the boot
# log rotates away after a few starts; and with no PAT there is no registry to
# ask. That leaves "which build was the box on when I saw that?", the first
# question whenever a fix appears not to have landed, with nothing to read.
#
# /config, because the file has to survive the update it exists to record.
bb_image_log() {
    printf '%s' "${AERIE_IMAGE_LOG:-${DASHBOARD_STATE:-/config}/image-log.tsv}"
}

# bb_root_state: the state folder as a root helper reached through sudo
# (deploy-key, mint-runner-token) may believe it. sudo hands it no
# environment worth trusting, so a bare-metal install's is read from its env
# file, and only when that file is root's and nobody else may write it;
# anywhere else it is the container's /config.
AERIE_CONTROLLER_ENV="${AERIE_CONTROLLER_ENV:-/etc/aerieos-controller/controller.env}"
bb_root_state() {
    local f="$AERIE_CONTROLLER_ENV" v="" mode
    if [ -f "$f" ] && [ "$(stat -c %u "$f" 2>/dev/null)" = 0 ]; then
        mode="$(stat -c %a "$f" 2>/dev/null || echo 777)"
        if [ $(( 8#$mode & 8#022 )) -eq 0 ]; then
            v="$(sed -n 's/^DASHBOARD_STATE=//p' "$f" | tail -1)"
            v="${v//\"/}"
        fi
    fi
    case "$v" in
        /*) printf '%s' "$v" ;;
        *)  printf '/config' ;;
    esac
}

# git_branch DIR: current branch name, or '?'. Handles a freshly-init'd repo
# with no commits, where `rev-parse --abbrev-ref HEAD` both prints and fails.
git_branch() {
    git -C "$1" symbolic-ref --short -q HEAD 2>/dev/null \
        || git -C "$1" rev-parse --short HEAD 2>/dev/null \
        || echo '?'
}

# scope_path KIND: API path for runner registration/removal tokens, derived
# from RUNNER_URL (repo URL vs org URL).
scope_path() {
    local kind="$1" path
    path="${RUNNER_URL#*://}"      # strip scheme
    path="${path#*/}"              # strip host
    path="${path%/}"
    path="${path%.git}"
    case "$path" in
        */*) printf '/repos/%s/actions/runners/%s-token' "$path" "$kind" ;;
        "")  die "could not parse RUNNER_URL='${RUNNER_URL}'" ;;
        *)   printf '/orgs/%s/actions/runners/%s-token' "$path" "$kind" ;;
    esac
}

# github_api METHOD PATH: authenticated call against the GitHub REST API.
# Requires RUNNER_TOKEN. Prints the response body on success; on failure it
# explains what the status code means for *this* call rather than leaving a
# bare "curl: (22) ... error: 403" in the log.
github_api() {
    local method="$1" path="$2" resp code body scope_hint
    [ -n "${RUNNER_TOKEN:-}" ] || die "RUNNER_TOKEN is required for '$path'"

    case "$path" in
        /orgs/*) scope_hint="an ORG-level call: the token needs Organization permissions -> 'Self-hosted runners': Read and write (fine-grained), or the admin:org scope (classic), and its resource owner must be the organization" ;;
        *)       scope_hint="a REPO-level call: the token needs Repository permissions -> 'Administration': Read and write on that repository" ;;
    esac

    resp="$(curl -sS -w $'\n%{http_code}' -X "$method" \
        -H "Accept: application/vnd.github+json" \
        -H "Authorization: Bearer ${RUNNER_TOKEN}" \
        -H "X-GitHub-Api-Version: 2022-11-28" \
        "${GITHUB_API_URL:-https://api.github.com}${path}" 2>&1)" \
        || die "could not reach the GitHub API for ${path} (network/DNS?)"

    code="${resp##*$'\n'}"
    body="${resp%$'\n'*}"

    case "$code" in
        2*) printf '%s' "$body" ;;
        401) die "GitHub rejected the token (401) on ${path}: it is invalid, revoked, or expired." ;;
        403) die "GitHub denied the request (403) on ${path}. This is ${scope_hint}." ;;
        404) die "GitHub returned 404 on ${path}. Either RUNNER_URL points somewhere that does not exist, or the token cannot see it: GitHub answers 404 rather than 403 for resources a token has no access to. This is ${scope_hint}." ;;
        *)   die "GitHub API returned ${code} on ${path}: $(printf '%s' "$body" | tr -d '\n' | head -c 200)" ;;
    esac
}

# Is anything actually listening on :0?
#
# The socket FILE outliving the server is the case this exists for. Xorg leaves
# /tmp/.X11-unix/X0 behind when it dies, so `[ -S ... ]` answers yes for a
# display nothing is behind, and every check downstream then blames EGL for a
# missing X server. Observed on 27 Aug: the doctor said "nvidia EGL is
# installed but gave no vendor driver on the X display" while the truth was
# that Xorg had exited hours before, which cost a diagnosis working outwards
# from the driver rather than inwards from the process.
#
# So connect to it rather than stat it. Python because it is guaranteed here
# and bash cannot open a unix socket.
#
# Here rather than in `aerie` because the GPU startup hook asks the same question
# before deciding whether to start a server, and two spellings of "is X up"
# that can disagree is exactly how a dead display kept looking like a live one.
# Where the GPU display hook records what happened to its server: `up`,
# `restarted N times`, or `down: <why>`. In /run, so it describes THIS boot and
# nothing else: a state file that outlived its server would be the same kind
# of lie as the stale socket that made this bug expensive.
#
# Read by `aerie emu gpu` and `aerie doctor`. Named here because the hook writes it
# and both of those read it, which is three files that must agree on one path.
# A SIBLING of the run folder, not a file inside it: the same shape
# BOOT_READY_FILE above uses, and for the same reason. That directory is
# 0700 root because it holds the secrets stash, so a state file inside it is
# unreadable by the builder account, which is what `aerie emu gpu` and
# `aerie doctor` run as: gpu_display_note() returned empty for everyone but
# root, and the whole point of writing the state was that the drop to
# software should be STATED rather than silent. Measured on the box 3 Sep:
# the supervisor was running and had written 'up', and both commands printed
# nothing.
# Written by the node's own display service, which the provisioner installs
# and a release does not rewrite: under whichever name it writes.
product_found /run '{slug}-gpu-display'
GPU_DISPLAY_STATE="${GPU_DISPLAY_STATE:-$REPLY}"

# What the hook last said about the display, or "" when it has said nothing.
gpu_display_note() {
    [ -r "$GPU_DISPLAY_STATE" ] || return 0
    head -1 "$GPU_DISPLAY_STATE" 2>/dev/null
}

x_display_up() {
    [ -S /tmp/.X11-unix/X0 ] || return 1
    python3 - <<'XPY' 2>/dev/null
import socket, sys
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.settimeout(2)
try:
    s.connect("/tmp/.X11-unix/X0")
except OSError:
    sys.exit(1)
XPY
}

# ---- per-account homes (roadmap #26) ---------------------------------------
#
# The dashboard has accounts, and each of them gets a home: own shell history,
# own Claude login, own memories. What it is NOT is a second OS user: every
# session still runs as `builder`, so everything written to the projects
# stays PUID:PGID exactly as it always has. A second uid would write files the
# rest of the array does not expect, which is the one part of this that can
# spoil somebody's data, and the operator ruled it out.
#
# What that buys and what it does not:
#   * own history, own Claude login, own memories, and a tab strip nobody else
#     is offered;
#   * NOT kernel isolation. One uid means one tmux server and one filesystem
#     view, so a member with a shell can still reach another's home if they go
#     looking. Same bargain as the sibling-project deny list. The Users tab
#     says so rather than implying more.
#
# THE OWNER KEEPS /home/builder. Not asymmetry for its own sake: that
# directory already holds a working Claude login and every transcript this box
# has ever produced, and the safe way to hand it to somebody is not to move
# it. The owner is undeletable and there is exactly one, so the mapping is
# stable. Everybody else gets a directory of their own beside it.
BUILDER_USERS="${BUILDER_USERS:-${BUILDER_HOME}/users}"

# What belongs to the BOX rather than to the person, and is therefore shared by
# every home rather than copied into it. Getting this list wrong is the
# expensive mistake in either direction: copy .gradle and each account
# re-downloads gigabytes; copy .android and the phone pairing key and the AVDs
# are duplicated, or worse, diverge. Copy .ssh and the shielded keys stop being
# shielded.
AERIE_SHARED_DOTFILES="
.android .gradle .npm .m2 .nuget .pub-cache .cache .dotnet .docker .nv
.npm-global .local .config .ssh .gnupg .npmrc .dart-tool .templateengine
.tmux.conf .emulator_console_auth_token
"
# ...and AerieOS's tmux settings under every name a home has them by.
for _s in ${PRODUCT_SLUG:-} ${PRODUCT_EARLIER_SLUGS:-}; do AERIE_SHARED_DOTFILES+=" .tmux.$_s.conf"; done
unset _s

# The account that keeps /home/builder, read from the store rather than passed
# in: every caller of user_home would otherwise have to know it, and one that
# forgot would quietly give the owner a second home and an empty Claude login.
owner_uid() {
    # NO OWNER ON A NODE (roadmap #24). The owner keeps /home/builder and the
    # bare names because that directory is the controller's precious
    # original: the login, every transcript. Nothing on a node is anyone's
    # original, so every account there is prefixed and homed under users/,
    # the owner included; a node's users.json would not be readable anyway.
    on_node && return 0
    local f="${DASHBOARD_STATE:-/config}/users.json"
    [ -r "$f" ] || return 0
    jq -r 'first((.users // {}) | to_entries[] | select(.value.role == "owner")
                 | .value.uid) // ""' "$f" 2>/dev/null
}

# tmux_prefix UID: what that account's shell sessions are named with.
#
# Empty for the owner and for no account at all. The rule is the same one
# user_home applies and users.tmux_prefix mirrors on the server: the owner
# keeps the bare names, because a box with one operator is every box until
# somebody adds a second account.
tmux_prefix() {
    local uid="${1:-}"
    case "$uid" in
        u_[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]) ;;
        *) return 0 ;;
    esac
    [ "$uid" = "${AERIE_OWNER_UID:-$(owner_uid)}" ] && return 0
    printf '%s~' "$uid"
}

# unshare_dotfiles HOME: an account's links into the base home, taken down on
# a node (see user_home). The base home's own launchers first: one that
# reached its target THROUGH this home's .local link (a claude installed while
# this account's HOME was set) is pointed at
# the base home's own copy, or every account's claude would break the moment
# this link goes. Only links that point exactly at the base home's copy are
# removed; anything else in the home is the account's.
unshare_dotfiles() {
    local home="$1" d f t
    for f in "$BUILDER_HOME"/.local/bin/*; do
        [ -L "$f" ] || continue
        t="$(readlink "$f")"
        case "$t" in
            "$home/.local/"*)
                [ -e "$BUILDER_HOME/.local/${t#"$home"/.local/}" ] \
                    && ln -sfn "$BUILDER_HOME/.local/${t#"$home"/.local/}" "$f" 2>/dev/null ;;
        esac
    done
    for d in $AERIE_SHARED_DOTFILES; do
        [ -L "$home/$d" ] && [ "$(readlink "$home/$d")" = "$BUILDER_HOME/$d" ] \
            && rm -f "$home/$d"
    done
    return 0
}

# user_home UID: where that account's home is, made if it is missing.
#
# Prints the path and nothing else, so a caller can use it directly. An empty
# or unrecognizable id answers the box's own home, which is what every path
# that has no account behind it (a boot hook, `aerie` on the command line) should
# get.
user_home() {
    local uid="${1:-}" home d target
    case "$uid" in
        u_[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]) ;;
        *) printf '%s' "$BUILDER_HOME"; return 0 ;;
    esac
    if [ "$uid" = "${AERIE_OWNER_UID:-$(owner_uid)}" ]; then
        claude_projects_link "$BUILDER_HOME" "$uid"
        printf '%s' "$BUILDER_HOME"; return 0
    fi
    home="$BUILDER_USERS/$uid"
    if [ ! -d "$home" ]; then
        mkdir -p "$home" || { printf '%s' "$BUILDER_HOME"; return 0; }
        # 0700 stops an accident, not a determined look: one uid owns them all
        # and can chmod any of them back. It is worth doing anyway: a Claude
        # credential should not be world-readable inside the container even to
        # something that could take it a harder way.
        chmod 700 "$home" 2>/dev/null || true
        for d in /opt/aerieos/skel/. "$BUILDER_HOME/.bashrc" "$BUILDER_HOME/.profile"; do
            if [ -e "${d%/.}" ]; then
                cp -rn "$d" "$home/" 2>/dev/null || true
            fi
        done
    fi
    # Linked every time rather than only at creation: the list grows as the
    # image does, and an account made before a name was added to it would
    # otherwise never get the link.
    #
    # NOT ON A NODE. There every account's session runs in a view and
    # the base home is read-only in it, so a shared dotfile was either
    # unwritable (a build cache) or a way into the next account's session (a
    # .gradle distribution or jar its build runs, a .local/bin on PATH, a
    # .config or .tmux.conf that runs commands). Each account keeps its own
    # there, and a link made before this is taken down so the tool makes the
    # account's own directory on its next run. The operator chose the cost,
    # 18 Sep: each person's first build on a node downloads its own
    # dependencies.
    if on_node; then
        unshare_dotfiles "$home"
    else
        for d in $AERIE_SHARED_DOTFILES; do
            target="$BUILDER_HOME/$d"
            [ -e "$target" ] || continue
            [ -e "$home/$d" ] || [ -L "$home/$d" ] || ln -s "$target" "$home/$d" 2>/dev/null || true
        done
    fi
    claude_projects_link "$home" "$uid"
    printf '%s' "$home"
}

# ---- one place for an account's transcripts and memories (roadmap #24) ------
#
# Claude Code keeps everything about a conversation under
# ~/.claude/projects/<slug>/: the transcript, the resume chooser's list, the
# auto-memory files the notebook's Memory tab reads. A home is per MACHINE
# (the login in it must be), so a project bound to a node would leave its
# conversations on whichever box ran them, and unbinding it would strand the
# node's. This is what keeps them one: the projects directory of every
# account's home, on every machine, is a link to one directory at the same
# path: the controller's own under /workspace/.claude, and on a node the
# node's own there, which its agent mirrors with the controller's.
# The slug is the working directory with `/` turned into `-`, and path parity
# (/workspace/<project> on both sides, worktrees included) makes it the same
# string wherever the session ran, so the controller's Memory tab and
# resume chooser read a node's sessions without knowing they were there.
#
# NOT the login: ~/.claude/.credentials.json stays in the home. A share is
# the wrong place for a credential; the login follows the account another
# way (aerie login on a node fetches it with the session's token).
#
# The directory is the account's: /workspace/.claude/<uid>/projects, 0700.
# Other accounts' are walled off in a session by bb-tty exactly as sibling
# projects are, and the tree carries a .bbignore so it is never a project.
AERIE_CLAUDE_SHARE="${AERIE_CLAUDE_SHARE:-${WORKSPACE:-/workspace}/.claude}"

# claude_projects_link HOME UID: point HOME/.claude/projects at the account's
# directory on the share, making it if it is missing.
#
# A real directory already there is MOVED across: a copy into the shared
# directory (merging with whatever a session on the other machine left), the
# original renamed beside it rather than deleted. That is somebody's
# conversation history, and the one time this runs on the operator's own
# home it is every transcript this box ever produced. Nothing is removed by
# this function; the renamed original is the operator's to delete once they
# have seen the link work. Quietly does nothing when the share is not there
# to link to (a node whose mount is missing): the home then keeps its own
# directory, which is the state it was in before.
claude_projects_link() {
    local home="$1" uid="$2" share="$AERIE_CLAUDE_SHARE" target link keep
    [ -n "$home" ] && [ -n "$uid" ] && [ -d "$home" ] || return 0
    target="$share/$uid/projects"
    link="$home/.claude/projects"
    # A node holding its projects as a synced copy has no share: its agent
    # makes $share on the node's own /workspace, the session account's,
    # and mirrors it with the controller's (claudesync.py). /workspace
    # itself is root's there, so the share being writable is enough.
    if ! { [ -d "$share" ] && [ -w "$share" ]; } \
            && ! { [ -d "${share%/*}" ] && [ -w "${share%/*}" ]; }; then
        # Nowhere to link to. A link left from when there was points at
        # nothing, and Claude Code then saves no conversation at all: taken
        # down, so the home keeps its own folder until the share is there again.
        if [ -L "$link" ] && [ ! -e "$link" ]; then
            rm -f "$link"
        fi
        return 0
    fi
    if [ -L "$link" ]; then
        if [ "$(readlink "$link")" = "$target" ]; then
            # The folder it names may be gone though the link is right: a
            # node's /workspace made new when it moved to a synced copy.
            [ -d "$target" ] || { mkdir -p "$target" && chmod 700 "$share/$uid"; } 2>/dev/null || true
            return 0
        fi
        rm -f "$link"
    fi
    if [ ! -d "$share" ]; then
        mkdir -p "$share" 2>/dev/null || return 0
        printf 'AerieOS: each account'"'"'s Claude transcripts and memories, shared by the controller and its nodes. Not a space.\n' \
            > "$share/.bbignore" 2>/dev/null || true
    fi
    mkdir -p "$target" 2>/dev/null || return 0
    chmod 700 "$share/$uid" 2>/dev/null || true
    mkdir -p "$home/.claude" 2>/dev/null || return 0
    if [ -d "$link" ]; then
        if [ -n "$(ls -A "$link" 2>/dev/null)" ]; then
            # Copy first, and only rename the original once the copy is
            # whole: a failure part-way leaves the home exactly as it was.
            cp -a "$link/." "$target/" 2>/dev/null || return 0
            keep="$link.moved-$(date +%Y%m%d-%H%M%S)"
            mv "$link" "$keep" 2>/dev/null || return 0
            # Nothing is printed: user_home's callers capture its output as
            # the home path (the server's home_for reads stdout and stderr
            # together), and a line here became part of the path: the login
            # could not be found in "…/home\n[word] claude: …". The
            # renamed original beside the link is the record, and the docs
            # say what it is.
        else
            rmdir "$link" 2>/dev/null || return 0
        fi
    fi
    ln -s "$target" "$link" 2>/dev/null || true
}

# ---- a working tree per session (roadmap #24) -------------------------------
#
# Two Claude sessions in ONE directory is the thing this avoids, and file-level
# coordination cannot: /workspace/<project> is one working tree, so `git add -A
# && git commit` commits the other session's half-finished work, checkout and
# stash delete it, and both share one dist/ and one dev instance. Those are the
# failures that lose work. A worktree each makes them impossible (separate
# files, separate commits, separate builds) and puts the conflicts where git
# is actually good at them, which is the merge.
#
# THE OWNER KEEPS THE PROJECT DIRECTORY. Same rule as their home and their
# session names, and for the same reason: a box with one operator is every box
# until somebody adds a second account, and it should be untouched by this.
# It also makes the answer STATIC: a session's directory never depends on who
# happened to start first, which a first-come rule would have made a race.
#
# What a worktree session does not get, and the UI says so: its dist/ is its
# own, so the Artifacts tab (which reads the project directory) does not show
# its builds, and the dev instance belongs to the project rather than to it.
AERIE_WORKTREES="${AERIE_WORKTREES:-${WORKSPACE:-/workspace}/.worktrees}"

# A dot directory on purpose: project_list and both its siblings skip those, so
# a worktree can never be mistaken for a project, land on the sibling deny list
# or appear in the picker.

# first_agent: the coding agent a session that names none is, by its id: the
# stored word for it (lib/agentids.py first reads it), whether or not that
# agent is installed here. Its sessions keep the owner's own tree and the
# worktree with no agent's name, so nothing here names one, and no other
# agent stands in for it where it is absent: a tree named by whichever
# agent was installed first moved to another agent the day the stored
# word's was added. AERIE_FIRST_AGENT holds it once it is known.
first_agent() {
    [ -n "${AERIE_FIRST_AGENT:-}" ] || AERIE_FIRST_AGENT="$(python3 -I "${BASH_SOURCE[0]%/*}/agentids.py" --first 2>/dev/null)"
    printf '%s' "$AERIE_FIRST_AGENT"
}

# pick_agent: the coding agent a command that names none is about, for the
# person typing it: the stored word's where it is installed here, else the
# first of those that are (lib/agentids.py pick), "" with none.
pick_agent() {
    python3 -I "${BASH_SOURCE[0]%/*}/agentids.py" --pick 2>/dev/null
}

# session_dir PROJECT UID [AGENT]: where that account's session of that coding
# agent on that project works.
#
# Prints the path. The project's own directory for the owner's Claude and for
# no account at all; a worktree for anybody else, made on first use and reused
# after, so somebody coming back to a project finds the branch they left.
#
# EACH AGENT ITS OWN TREE. One person may run a
# Claude session and a Codex session on one project at once, and in one tree
# they would trample each other exactly as two people would. So an agent
# other than Claude works in a worktree of its own on a branch of its own,
# <agent>/<name>, the owner's included; Claude keeps claude/<name> and the
# owner's project directory, so nothing that exists moves. Their work meets
# through git, as two people's do.
#
# EACH SLOT ITS OWN TREE TOO: a person's second session of one agent
# on a project works in a worktree of its own on <agent>/<name>-N, the
# owner's included, so the first slot is where it always was.
session_dir() {
    local proj="${1:-}" uid="${2:-}" agent="${3:-}" slot="${4:-1}" src="${WORKSPACE:-/workspace}/$1" wt branch first
    [ -d "$src" ] || { printf '%s' "$src"; return 0; }
    case "$uid" in
        u_[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]) ;;
        *) printf '%s' "$src"; return 0 ;;
    esac
    first="$(first_agent)"
    case "$agent" in
        '') agent="$first" ;;
        # An agent's id (lib/agentids.py AGENT): letters and digits, a letter
        # first. Anything else is no agent's, and gets no tree.
        [!a-z]*|*[!a-z0-9]*) printf '%s' "$src"; return 0 ;;
    esac
    case "$slot" in [1-9]) ;; *) slot=1 ;; esac
    # THE TREE RULE IS THE SAME ON BOTH MACHINES, unlike the home and the
    # session names: the project directory is on the share, so the owner
    # working in it from the node is the owner working in it, and, since a
    # bound project's sessions run on one machine at a time, nobody is in
    # it from the other. It has to be the same, or the transcript slug (the
    # directory's path) would differ per machine and roadmap #24's shared
    # transcripts would not line up. A node has no users.json to say who the
    # owner is, so the controller says it in the terminal's URL (owner:1)
    # and bb-tty exports AERIE_TREE_OWNER.
    if [ "$agent" = "$first" ] && [ "$slot" = 1 ] && { [ "$uid" = "${AERIE_OWNER_UID:-$(owner_uid)}" ] \
       || { on_node && [ "${AERIE_TREE_OWNER:-}" = 1 ] && [ "${AERIE_ACCOUNT_UID:-}" = "$uid" ]; }; }; then
        printf '%s' "$src"; return 0
    fi
    # Not a git repo: there is no worktree to make, and refusing would be worse
    # than sharing: a directory nobody can branch is one nobody can conflict
    # in through git either.
    # (safe.directory: an account that is its own user reads a tree
    # that is another's, which git otherwise refuses as dubious.)
    git -c safe.directory='*' -C "$src" rev-parse --git-dir >/dev/null 2>&1 || { printf '%s' "$src"; return 0; }
    wt="$AERIE_WORKTREES/$proj/$uid"
    [ "$agent" = "$first" ] || wt="$wt-$agent"
    [ "$slot" = 1 ] || wt="$wt-$slot"
    if [ -d "$wt" ] && ! worktree_left "$wt"; then printf '%s' "$wt"; return 0; fi
    branch="$agent/$(account_name "$uid" || printf '%s' "$uid")"
    [ "$slot" = 1 ] || branch="$branch-$slot"
    # An account that is its own user cannot make a folder beside the
    # tree or run git in it as the tree's owner: bb-session makes it, as that
    # owner, at this place and on this branch. Where it does
    # not (no helper here, as under the test harness, whose every account
    # is the one user running it), the account makes it itself if it may,
    # and the project directory is shared only when it may not.
    case "$(id -un 2>/dev/null)" in
        bbu-*)
            local made
            made="$(sudo -n "${AERIE_SESSION_BIN:-/usr/local/sbin/bb-session}" worktree "$proj" "$agent" "$slot" "$branch" 2>/dev/null)" || made=""
            if [ "$made" = "$wt" ] && [ -d "$wt" ]; then printf '%s' "$wt"; return 0; fi ;;
    esac
    # What a removed worktree left is taken away before git makes it again.
    if worktree_left "$wt"; then rm -rf -- "$wt" 2>/dev/null || { printf '%s' "$wt"; return 0; }; fi
    mkdir -p "$(dirname "$wt")" 2>/dev/null || { printf '%s' "$src"; return 0; }
    # An existing branch is checked out rather than recreated: this is somebody
    # returning to work they left, and -b on a branch that exists fails.
    if git -C "$src" show-ref --verify --quiet "refs/heads/$branch"; then
        git -C "$src" worktree add "$wt" "$branch" >/dev/null 2>&1 \
            || { printf '%s' "$src"; return 0; }
    else
        git -C "$src" worktree add -b "$branch" "$wt" >/dev/null 2>&1 \
            || { printf '%s' "$src"; return 0; }
    fi
    printf '%s' "$wt"
}

# worktree_left DIR: whether DIR is what a removed worktree left behind: a
# real folder whose .git file names a folder git no longer keeps, holding
# nothing else but what the machine itself writes into a tree (.bb-map, the
# sync's own file). A session started in one was told its tree is broken.
# Anything of a person's in it and it is never this (bb-session's
# worktree_left is the same test, for an account that is its own user).
worktree_left() {
    local d="$1" admin n
    [ -d "$d" ] && [ ! -L "$d" ] && [ -f "$d/.git" ] && [ ! -L "$d/.git" ] || return 1
    for n in "$d"/* "$d"/.[!.]* "$d"/..?*; do
        [ -e "$n" ] || [ -L "$n" ] || continue
        case "${n##*/}" in .git|.bb-map|.bbsync-state) ;; *) return 1 ;; esac
    done
    IFS= read -r admin < "$d/.git" 2>/dev/null || [ -n "$admin" ] || return 1
    case "$admin" in "gitdir: "*) admin="${admin#gitdir: }" ;; *) return 1 ;; esac
    case "$admin" in /*) ;; *) admin="$d/$admin" ;; esac
    [ ! -e "$admin" ] && [ ! -L "$admin" ]
}

# account_name UID: the account's name, for a branch a person has to read.
account_name() {
    # On a node there is no store to ask, so bb-tty exports the name the
    # controller stamped into the terminal's argument beside the id
    # (AERIE_ACCOUNT_NAME), and that is the answer for that one account. Any
    # other id (there should be none) falls back to the id itself.
    if [ -n "${AERIE_ACCOUNT_NAME:-}" ] && [ "${AERIE_ACCOUNT_UID:-}" = "$1" ]; then
        printf '%s' "$AERIE_ACCOUNT_NAME"; return 0
    fi
    local f="${DASHBOARD_STATE:-/config}/users.json"
    [ -r "$f" ] || return 1
    jq -er --arg u "$1" 'first((.users // {}) | to_entries[]
                         | select(.value.uid == $u) | .key)' "$f" 2>/dev/null
}
