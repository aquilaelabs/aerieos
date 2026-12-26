#!/usr/bin/env bash
# shellcheck shell=bash
#
# The controller's boot, as steps.
#
# Two things start a controller: scripts/entrypoint.sh in the container, under
# tini, and scripts/host-boot.sh on a machine installed bare metal, under
# systemd. Both run as root, do the same steps in the same order, and then
# hand off to the supervisor as the controller's account. The steps are
# here, once; what only the container does (remapping `builder` to
# PUID/PGID, the timezone, gosu) stays in the entrypoint, and what only a
# bare-metal install does (its account, setpriv) in host-boot.sh.
#
# What a step takes from its caller, set before this is sourced:
#   AERIE_ACCOUNT    the controller's account (builder in the image)
#   PUID / PGID   that account's ids
#   AERIE_DROP       how a step runs something as that account: gosu (the
#                 image's) or setpriv (util-linux, on any distribution)
#   AERIE_SECRETS_DIR  the root-only folder of *.env files and ssh/ keys
#                 (/secrets, a mount, in the container)
# and the paths every script reads: BUILDER_HOME, WORKSPACE, DASHBOARD_STATE.
#
# Sourced after lib/common.sh, whose log, warn and die these use.

AERIE_ACCOUNT="${AERIE_ACCOUNT:-builder}"
AERIE_DROP="${AERIE_DROP:-gosu}"
AERIE_SECRETS_DIR="${AERIE_SECRETS_DIR:-/secrets}"
# Root's own: the stash, the redaction table, the agent that holds the keys.
# The same folder on both installs, since deploy-key names it; another one
# only for the unit tests, which run as nobody's root.
product_found /run '{slug}'
AERIE_RUN_DIR="${AERIE_RUN_DIR:-$REPLY}"

# Shield secrets from the builder user (and therefore from Claude sessions).
#
# Values arrive as $AERIE_SECRETS_DIR/*.env files (a root-owned mount), or as
# container variables someone set by hand. Either way they are turned into
# log-redaction rules and scrubbed from the environment every builder process
# inherits, always: there is no switch (SHIELD_SECRETS went with b218077).
# The publishing tokens a shell on the controller uses; a git token is a
# project's own, and a runner's is typed on the Nodes tab.
# INSTALL_KEY seals at rest what the install keeps that would open something
# (the signing keys first among them): handed to the dashboard as a
# file of its own in /run below, never kept in /config. SIGNING_SECRET, its
# name before 0.8.0, is read no more and refused by name, so an
# install still setting it alone is never handed a new key over its seals.
SECRET_VARS=(NPM_TOKEN UV_PUBLISH_TOKEN INSTALL_KEY INSTALL_KEY_PREVIOUS SIGNING_SECRET)
# ...named for the hooks, which run with them: the one that starts the
# dashboard starts it without them.
export AERIE_SHIELDED="${SECRET_VARS[*]}"

# The one secret the dashboard itself needs, the install key, as a file only
# the controller's account reads, in /run (never the state, so a copy of the
# state holds nothing that opens what is sealed there), written fresh each
# start. On a bare-metal install it is among what the wall covers.
# Where the install key's file and the one before it are, kept for root in
# its own run folder: the deploy-key helper seals the deploy keys under the
# same key, and is run through sudo, which hands it none of this
# environment. Two lines, the key's path and the previous key's; no file
# where the install seals nothing.
install_key_where() {
    mkdir -p "$AERIE_RUN_DIR" && chmod 700 "$AERIE_RUN_DIR" || return 0
    rm -f "$AERIE_RUN_DIR/install-key.where"
    [ -n "${1:-}" ] || return 0
    ( umask 077; printf '%s\n%s\n' "$1" "${2:-}" > "$AERIE_RUN_DIR/install-key.where" ) || true
}

install_key_file() {
    local f key="${INSTALL_KEY:-}"
    product_found /run '{slug}-key'
    f="$REPLY"
    rm -f "$f"
    install_key_where ""
    if [ -z "$key" ] && [ -n "${SIGNING_SECRET:-}" ]; then
        die "SIGNING_SECRET is set and INSTALL_KEY is not: the old name is read no more, so rename it INSTALL_KEY in your secrets folder and start again"
    fi
    if [ -z "$key" ]; then
        install_key_made
        return 0
    fi
    export AERIE_INSTALL_KEY_IN=env
    if [ "${#key}" -lt 16 ]; then
        warn "INSTALL_KEY is shorter than 16 characters, so nothing is sealed: openssl rand -hex 32 makes one"
        return 0
    fi
    ( umask 077; printf '%s' "$key" > "$f" )
    chown "$AERIE_ACCOUNT" "$f" 2>/dev/null || true
    # The key before it, while a rotation keeps it: the coding agents'
    # sign-ins sealed on the nodes under it are opened with it once more and
    # sealed again under the new one, after which it can go.
    rm -f "$f-previous"
    local prev="${INSTALL_KEY_PREVIOUS:-}"
    if [ "${#prev}" -ge 16 ]; then
        ( umask 077; printf '%s' "$prev" > "$f-previous" )
        chown "$AERIE_ACCOUNT" "$f-previous" 2>/dev/null || true
    fi
    install_key_where "$f" "$f-previous"
    install_key_adopt "$key" "$prev"
}

# A key set in the environment copied into the key folder, so it can
# be taken out of the secrets folder and the install carries on with the
# very same key, changed from the page after that. Only into the secrets
# folder: a copy beside the state would sit with what it seals. Says what
# it did through AERIE_INSTALL_KEY_ADOPTED: "yes" (the folder holds this key),
# "other" (it holds another; the environment's is used), "no" (no secrets
# folder root may write).
install_key_adopt() {
    local key="$1" prev="$2" dir="$AERIE_SECRETS_DIR/install-key"
    export AERIE_INSTALL_KEY_ADOPTED=no
    if ! [ -d "$AERIE_SECRETS_DIR" ] || ! [ -w "$AERIE_SECRETS_DIR" ] || secrets_held; then
        return 0
    fi
    secrets_enterable
    mkdir -p "$dir" || return 0
    if [ ! -s "$dir/key" ]; then
        ( umask 077; printf '%s' "$key" > "$dir/key" ) || return 0
        if [ -n "$prev" ] && [ ! -s "$dir/key-previous" ]; then
            ( umask 077; printf '%s' "$prev" > "$dir/key-previous" )
        fi
        log "install key: INSTALL_KEY copied into ${dir}; take it out of the secrets folder and restart to change it from Controller, Keys"
    fi
    chown -R "$AERIE_ACCOUNT" "$dir" 2>/dev/null || true
    chmod 700 "$dir"; chmod 600 "$dir"/key* 2>/dev/null || true
    export AERIE_INSTALL_KEY_DIR="$dir"
    if [ "$(cat "$dir/key")" = "$key" ]; then
        export AERIE_INSTALL_KEY_ADOPTED=yes
    else
        export AERIE_INSTALL_KEY_ADOPTED=other
        warn "install key: ${dir} holds another key than INSTALL_KEY, which is the one used; Controller, Keys says which to keep"
    fi
}

# The key folder sits inside the secrets folder, which is root's: the
# controller's account may pass through it to its own key folder, and may not
# list it or open anything else there (the *.env files and ssh/ stay root's
# alone). With the folder 0700 the dashboard could not reach its key at all,
# so nothing was sealed and a landing could not take the key it carried.
secrets_enterable() {
    local g="${PGID:-}"
    [ -n "$g" ] || g="$(id -g "$AERIE_ACCOUNT" 2>/dev/null)" || return 0
    { chgrp "$g" "$AERIE_SECRETS_DIR" && chmod 0710 "$AERIE_SECRETS_DIR"; } 2>/dev/null \
        || warn "install key: ${AERIE_SECRETS_DIR} could not be opened to ${AERIE_ACCOUNT} for its key folder, so the dashboard may not reach the key"
}

# On a stick whose system pool is not mounted yet, the secrets folder is held
# empty and read only (usr/lib/aerieos-os/system-pool) until it is.
secrets_held() { [ -e "$AERIE_SECRETS_DIR/.aerieos-held" ]; }

# With no INSTALL_KEY set, the install makes its own and the page
# changes it: a key folder only the controller's account reads, in the
# secrets folder when root may write there, else beside the state, which
# the page warns of since a copy of /config then carries the key. One kept
# beside the state moves into the secrets folder once that can take it.
# The dashboard reads and writes the folder itself (AERIE_INSTALL_KEY_DIR).
install_key_made() {
    local state="${DASHBOARD_STATE:-/config}" dir in=secrets
    local spare="$state/.install-key"
    if secrets_held; then
        # Neither made nor looked for beside the state: one made now would
        # take the place of the key on the pool, and what is sealed under
        # that would stay shut once the pool is back.
        warn "install key: the secrets folder waits for the system pool, so nothing is sealed or opened until it mounts; the controller starts again then"
        return 0
    fi
    if [ -d "$AERIE_SECRETS_DIR" ] && [ -w "$AERIE_SECRETS_DIR" ]; then
        dir="$AERIE_SECRETS_DIR/install-key"
        secrets_enterable
    else
        dir="$spare" in=state
    fi
    mkdir -p "$dir" || { warn "install key: could not make ${dir}, so nothing is sealed"; return 0; }
    if [ "$in" = secrets ] && [ ! -s "$dir/key" ] && [ -s "$spare/key" ]; then
        mv -f "$spare"/key* "$dir"/ && rm -rf "$spare" && log "install key: moved into the secrets folder from beside the state"
    fi
    if [ ! -s "$dir/key" ]; then
        if ! ( umask 077; od -An -vtx1 -N32 /dev/urandom | tr -d ' \n' > "$dir/key.new" ) \
                || ! mv -f "$dir/key.new" "$dir/key"; then
            warn "install key: could not write one in ${dir}, so nothing is sealed"
            return 0
        fi
        log "install key: made one in ${dir}; Controller, Keys shows it to save"
    fi
    chown -R "$AERIE_ACCOUNT" "$dir" 2>/dev/null || true
    chmod 700 "$dir"; chmod 600 "$dir"/key* 2>/dev/null || true
    [ "$in" = state ] && warn "install key: kept beside the state in ${dir}, so a copy of it carries the key; a secrets folder root may write moves it there"
    # Read as the dashboard will read it: a key root alone can reach is no
    # key at all to the controller, which then seals nothing.
    if [ "$(id -u)" = 0 ] && [ "$AERIE_ACCOUNT" != root ] && ! as_account test -r "$dir/key" 2>/dev/null; then
        warn "install key: ${AERIE_ACCOUNT} cannot read ${dir}/key, so the controller seals and opens nothing: let it through the folders above it"
    fi
    export AERIE_INSTALL_KEY_DIR="$dir" AERIE_INSTALL_KEY_IN="$in"
    export AERIE_SIGNING_SECRET_FILE="$dir/key" AERIE_INSTALL_KEY_PREVIOUS_FILE="$dir/key-previous"
    install_key_where "$dir/key" "$dir/key-previous"
}

# as_account CMD...: CMD as the controller's account, with its groups. gosu
# where the image has it; setpriv, which every distribution's util-linux
# carries, on a machine installed bare metal.
as_account() {
    if [ "$AERIE_DROP" = setpriv ]; then
        setpriv --reuid="$AERIE_ACCOUNT" --regid="$PGID" --init-groups "$@"
    else
        gosu "$AERIE_ACCOUNT" "$@"
    fi
}

# One *.env file of the secrets folder read as words, never run. This start
# is root, and the file used to be sourced whole: a line that set PATH left
# the controller in a restart loop ('chmod: command not found'), and any
# command in one ran as root. A line is NAME=value, with or without
# export, the value bare, in single quotes, or in double quotes with nothing
# in it that a shell would expand; it is exported as it stands. Anything else
# is said and left out, and so is a name the start itself runs by.
secrets_env_read() {
    local f="$1" shown line name val n=0
    shown="$(basename "$f")"
    while IFS= read -r line || [ -n "$line" ]; do
        n=$((n + 1))
        line="${line%$'\r'}"
        [[ "$line" =~ ^[[:space:]]*(#.*)?$ ]] && continue
        if [[ "$line" =~ ^[[:space:]]*(export[[:space:]]+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]]; then
            name="${BASH_REMATCH[2]}"; val="${BASH_REMATCH[3]}"
            case "$name" in
                PATH|IFS|ENV|BASH_ENV|SHELLOPTS|BASHOPTS|PS4|HOME|USER|LOGNAME|SHELL|LD_*)
                    warn "secrets: ${shown} line ${n} sets ${name}, which a secrets file does not set: left out"
                    continue ;;
            esac
            if [[ "$val" =~ ^\'([^\']*)\'[[:space:]]*(#.*)?$ ]]; then
                val="${BASH_REMATCH[1]}"
            elif [[ "$val" =~ ^\"([^\"\$\`\\]*)\"[[:space:]]*(#.*)?$ ]]; then
                val="${BASH_REMATCH[1]}"
            elif [[ "$val" =~ ^([^][:space:]\$\`\\\"\'\;\&\|\<\>\(\)]*)([[:space:]]+#.*)?[[:space:]]*$ ]]; then
                val="${BASH_REMATCH[1]}"
            else
                warn "secrets: ${shown} line ${n} (${name}) is not a plain value, so it was not read: a secrets file is read as words and never run; write the value out in full, in single quotes"
                continue
            fi
            export "${name}=${val}"
        else
            warn "secrets: ${shown} line ${n} is not a NAME=value line, so it was not read: a secrets file is read as words and never run"
        fi
    done < "$f"
}

stash_secrets() {
    mkdir -p "$AERIE_RUN_DIR"
    chmod 700 "$AERIE_RUN_DIR"

    # $AERIE_SECRETS_DIR/*.env can define or override any secret var.
    if [ -d "$AERIE_SECRETS_DIR" ]; then
        local f
        for f in "$AERIE_SECRETS_DIR"/*.env; do
            [ -f "$f" ] || continue
            secrets_env_read "$f"
        done
    fi

    # The values themselves are kept nowhere: what is made of them is the
    # rules that take them out of the log. (They were once written to a file
    # here that nothing read.)
    local redact="$AERIE_RUN_DIR/redact.sed"
    rm -f "$AERIE_RUN_DIR/secrets.env"
    : > "$redact"; chmod 600 "$redact"

    # Pattern rules: catch well-known token shapes wherever they appear. A
    # GitHub token takes dots, dashes and underscores: an installation token
    # is a JWT now (ghs_ and two dots), whose rest the eyJ rule never reached.
    cat >> "$redact" <<'SED'
s/gh[pousr]_[A-Za-z0-9._-]\{8,\}/[REDACTED]/g
s/github_pat_[A-Za-z0-9_]\{20,\}/[REDACTED]/g
s/sk-ant-[A-Za-z0-9_-]\{8,\}/[REDACTED]/g
s/npm_[A-Za-z0-9]\{16,\}/[REDACTED]/g
s/eyJ[A-Za-z0-9_-]\{20,\}\.[A-Za-z0-9._-]\{10,\}/[REDACTED]/g
SED

    local var val esc found=0 names=""
    for var in "${SECRET_VARS[@]}"; do
        val="${!var:-}"
        [ -n "$val" ] || continue
        # Literal-value redaction rule (skip short strings).
        if [ "${#val}" -ge 8 ]; then
            found=$((found + 1))
            names="${names:+$names,}${var}"
            esc="$(printf '%s' "$val" | sed -e 's/[&/\]/\\&/g' -e 's/[][^$.*]/\\&/g')"
            printf 's/%s/[REDACTED]/g\n' "$esc" >> "$redact"
        fi
    done

    # Say plainly what was and wasn't found: a missing /secrets mount or a
    # misnamed file used to fail silently, leaving "no runner credential" in
    # aerie doctor with nothing in the log to explain it.
    if [ "$found" -gt 0 ]; then
        log "secrets: loaded ${found} value(s) [${names}]"
    elif [ -d "$AERIE_SECRETS_DIR" ]; then
        warn "secrets: ${AERIE_SECRETS_DIR} is there but no values loaded: expected files named *.env containing e.g. NPM_TOKEN=..."
    else
        log "secrets: no ${AERIE_SECRETS_DIR} and no secret variables set"
    fi
}

# Shielded SSH keys: private keys dropped in $AERIE_SECRETS_DIR/ssh (root-only),
# and the deploy keys made or pasted in a project's settings (deploy-key,
# under the state's deploy-keys), are loaded into a root-owned ssh-agent.
# Builder processes get only the agent socket (SSH_AUTH_SOCK, baked into the
# image's env and set by a bare-metal install's env file), so git/ssh can
# *use* the keys (the agent signs on their behalf), but no session can ever
# read the private key material itself.
setup_ssh_agent() {
    local keydir="$AERIE_SECRETS_DIR/ssh"
    local user_sock="${SSH_AUTH_SOCK:-/run/ssh-agent.sock}"
    local root_sock="$AERIE_RUN_DIR/ssh-agent.sock"
    local k added=0

    # Started whether or not the ssh folder is there: a deploy key made in a
    # project's settings needs the agent running to be loaded into.
    command -v ssh-agent >/dev/null 2>&1 || { warn "ssh-agent not available"; return 0; }

    mkdir -p "$AERIE_RUN_DIR"
    chmod 700 "$AERIE_RUN_DIR"
    rm -f "$root_sock" "$user_sock"

    # The agent itself lives in the root-only directory and holds the keys.
    ssh-agent -a "$root_sock" >/dev/null

    for k in "$keydir"/*; do
        [ -d "$keydir" ] || break
        [ -f "$k" ] || continue
        grep -q 'PRIVATE KEY' "$k" 2>/dev/null || continue
        # ssh-add refuses group/world-readable keys; the mount is root-only
        # but a sloppy chmod on the host shouldn't break startup silently.
        if SSH_AUTH_SOCK="$root_sock" ssh-add "$k" >/dev/null 2>&1; then
            added=$((added + 1))
        else
            warn "could not load ssh key $(basename "$k") (bad perms or passphrase-protected?)"
        fi
    done

    # The deploy keys are loaded by load_deploy_keys, after install_key_file:
    # they are sealed under the install key, whose place is not settled yet.

    # ssh-agent rejects any client whose uid differs from its own (root is the
    # sole exception), so the builder user cannot talk to it directly no matter
    # how the socket is chowned; sessions would see an empty agent while the
    # keys sat loaded and usable only by root.
    #
    # Bridge it with a root-owned socat proxy. The agent sees root as the peer
    # and accepts; the builder-facing socket carries only agent-protocol
    # requests, which can sign but by design can never export a private key.
    # Because the proxy runs as root, the builder user cannot ptrace it to read
    # key material out of memory either.
    if ! command -v socat >/dev/null 2>&1; then
        warn "socat is missing: sessions cannot reach the root-owned agent, so"
        warn "the shielded keys will be unusable. Use ~/.ssh, or give the"
        warn "space a token in the dashboard's clone dialog instead."
        return 0
    fi

    socat "UNIX-LISTEN:${user_sock},fork,unlink-early,mode=0600,user=${PUID},group=${PGID}" \
          "UNIX-CONNECT:${root_sock}" >/dev/null 2>&1 &

    # Give socat a moment to create the socket so the first hook that uses git
    # does not race it.
    local waited=0
    while [ ! -S "$user_sock" ] && [ "$waited" -lt 50 ]; do
        sleep 0.1
        waited=$((waited + 1))
    done

    if [ -S "$user_sock" ]; then
        log "ssh-agent: ${added} shielded key(s) loaded; sessions can use them, not read them; a space's settings can add a deploy key"
    else
        warn "ssh-agent proxy failed to start; shielded keys will be unusable"
    fi
}

# Mirror everything this boot prints into a persistent file in the state's
# logs, so startup output survives container recreation (which happens on
# every image update, exactly when you want yesterday's log). Docker's own
# `docker logs`, and the journal on a bare-metal install, keep working: tee
# passes output through.
# rotate_log FILE: shift generations down and leave FILE free for a new one.
# Rotating per start rather than per size means one file equals one container
# lifetime, so "what happened on that boot" is answerable by opening a file
# instead of hunting for the boundary in an appended stream. The cost is that a
# crash loop burns through generations quickly, which is what the ceiling of
# 60 is for (logs.MAX_GENERATIONS, the same number): not the policy. How long logs are actually kept is a
# number of DAYS, set in the dashboard's settings menu and applied by
# dashboard/logs.py: a count is the wrong unit for "was that this week?", and
# five generations of a crash loop is five minutes.
rotate_log() {
    local logfile="$1" keep=60 i             # a ceiling, constant since R29
    case "$keep" in
        ''|*[!0-9]*) keep=5 ;;
    esac
    if [ "$keep" -lt 1 ]; then
        keep=1
    fi
    [ -f "$logfile" ] || return 0

    rm -f "${logfile}.${keep}"
    i=$((keep - 1))
    while [ "$i" -ge 1 ]; do
        if [ -f "${logfile}.${i}" ]; then
            mv -f "${logfile}.${i}" "${logfile}.$((i + 1))"
        fi
        i=$((i - 1))
    done
    mv -f "$logfile" "${logfile}.1"
}

setup_logging() {
    local logdir logfile f
    logdir="$(bb_log_dir)"
    # The boot log under the name this install first made it with (today's
    # slug on a new one), the table's.
    product_found "$logdir" '{slug}.log'
    logfile="$REPLY"
    # Made, rotated and written as the account, never by root. Where the
    # logs go is the account's to say (paths.json, the state folder), and a
    # folder or a file it can name is one it can make a link: root's mkdir,
    # its rename and its append each followed one, to wherever it led. As
    # the account they reach only what the account already could. A folder
    # the account cannot write gets no file, and the start goes on with its
    # lines on the console alone.
    run_as_builder mkdir -p "$logdir" 2>/dev/null || return 0
    run_as_builder test -w "$logdir" 2>/dev/null || return 0
    # All three, so one file means one container lifetime for every stream
    # rather than only for this one. The other two used to be appended to
    # forever, which made "what did docker do on that boot" unanswerable and
    # left dashboard.log growing without limit.
    for f in "${logfile##*/}" dashboard.log docker.log; do
        # shellcheck disable=SC2016  # the inner shell's own $1, on purpose
        run_as_builder bash -c "$(declare -f rotate_log)"'; rotate_log "$1"' _ "$logdir/$f" 2>/dev/null || true
    done
    # All output (the persistent file AND the docker-logs passthrough)
    # flows through the redaction rules built by stash_secrets.
    if [ -s "$AERIE_RUN_DIR/redact.sed" ]; then
        exec > >(sed -u -f "$AERIE_RUN_DIR/redact.sed" | run_as_builder tee -a "$logfile") 2>&1
    else
        exec > >(run_as_builder tee -a "$logfile") 2>&1
    fi
    log "===== ${BOOT_WHAT:-container} start $(date -Is), logging to ${logfile} ====="
}

# Append this build to the ledger, unless it is already the last line.
#
# Deduplicated on the stamp rather than written per boot: a restart is not
# news, a different image is. A rollback appends too, which is the point: the
# question this answers is "what was the box running on Tuesday", and pointing
# the Repository field back at an older tag is one of the ways the answer
# stops being obvious.
#
# Best-effort throughout: a container started without a /config volume should
# lose the ledger, not the boot.
record_image() {
    local f rev ver built line last
    f="$(bb_image_log)"
    rev="${AERIE_IMAGE_REV:-unstamped}"
    ver="${AERIE_VERSION:-unstamped}"
    built="${AERIE_IMAGE_BUILT:--}"
    mkdir -p "$(dirname "$f")" 2>/dev/null || return 0
    line="$(date -Is)"$'\t'"$rev"$'\t'"$ver"$'\t'"$built"
    if [ -s "$f" ]; then
        # Fields 2-4 only: field 1 is when this image was FIRST seen, and
        # comparing it would append a line on every boot.
        last="$(tail -1 "$f" 2>/dev/null || true)"
        [ "$(printf '%s' "$last" | cut -f2-4)" = "$(printf '%s' "$line" | cut -f2-4)" ] \
            && return 0
    else
        printf '# first-seen\trev\tversion\tbuilt\n' > "$f" 2>/dev/null || return 0
    fi
    printf '%s\n' "$line" >> "$f" 2>/dev/null || return 0
    # The newest 500 images, which is years of updates: it was never trimmed.
    if [ "$(wc -l < "$f")" -gt 501 ]; then
        { head -1 "$f"; tail -n 500 "$f"; } > "$f.tmp" 2>/dev/null && mv -f "$f.tmp" "$f"
    fi
    # Everything else in /config belongs to the builder; keep this the same so
    # a later reader is not the one to find out it is root's.
    chown "${PUID:-99}:${PGID:-100}" "$f" 2>/dev/null || true
    log "image changed: ${rev:0:7} (${ver}), recorded in ${f}"
}

banner() {
    printf '%s\n' "AerieOS: the controller, whose dashboard every node and session answers to"
}

seed_home() {
    mkdir -p "$BUILDER_HOME"
    # Copy skeleton entries the (usually volume-mounted) home is missing.
    # -n means existing files are never clobbered, so your Claude Code
    # credentials and settings survive an image upgrade.
    if [ -d /opt/aerieos/skel ]; then
        cp -rn /opt/aerieos/skel/. "$BUILDER_HOME"/ 2>/dev/null || true
    fi

    mkdir -p "$WORKSPACE"

    # Recursed only when the top of the tree is not already the account's:
    # a home of gigabytes was walked on every start. That check is
    # the whole switch; the CHOWN_HOME variable that also skipped it is gone.
    # A share that will not let root change owners (NFS squashing root, some
    # NAS shares) is said and survived: under set -e this chown restarted
    # the container forever with nothing in the log saying why.
    if [ "$(stat -c %u:%g "$BUILDER_HOME" 2>/dev/null)" != "$PUID:$PGID" ]; then
        chown -R -h "$PUID:$PGID" "$BUILDER_HOME" 2>/dev/null \
            || warn "$BUILDER_HOME could not be made ${PUID}:${PGID}: chown the folder mounted there on the host"
    fi
    # The folders every start expects, made by the account in its own home
    # and never by root: root made them and then gave them away, and a name
    # in a home is one its owner can make a link (~/.ssh to /etc), which the
    # chmod and the chown that followed each went through.
    run_as_builder mkdir -p \
        "$BUILDER_HOME/.claude" \
        "$BUILDER_HOME/.npm-global" \
        "$BUILDER_HOME/.local/bin" \
        "$BUILDER_HOME/.ssh" \
        "$BUILDER_HOME/.cache" 2>/dev/null \
        || warn "$BUILDER_HOME is not writable by ${PUID}:${PGID}: its folders could not be made (chown the folder mounted there on the host)"
    run_as_builder chmod 700 "$BUILDER_HOME/.ssh" 2>/dev/null || true
    for f in "$BUILDER_HOME"/.bashrc "$BUILDER_HOME"/.profile; do
        [ "$(stat -c %u "$f" 2>/dev/null)" = 0 ] && { chown -h "$PUID:$PGID" "$f" 2>/dev/null || true; }
    done
    # /config is AerieOS's own state, never a share: one Docker made for a
    # missing host path, or a new named volume, is root's, and the dashboard,
    # which runs as the account, could keep nothing in it. Only its
    # top: what root keeps in it on purpose (runner tokens, signing keys,
    # git credentials) stays root's.
    local state="${DASHBOARD_STATE:-/config}"
    [ "$(stat -c %u:%g "$state" 2>/dev/null)" = "$PUID:$PGID" ] \
        || chown "$PUID:$PGID" "$state" 2>/dev/null || true
    run_as_builder test -w "$state" \
        || warn "$state is not writable by ${PUID}:${PGID}: nothing can be saved, not even the first account, until the folder mounted there is chowned ${PUID}:${PGID} on the host"
    # The persistent log needs nothing here: its folder and its files are
    # made by the account (setup_logging), so they are its own already.
    # The workspace root is only ours to chown when it is a directory this
    # container made. Mounted, it is the host's projects share, and quietly
    # changing the ownership of somebody's share because a container started is
    # not a repair; it is a surprise. The Projects card reports it instead.
    if is_mountpoint "$WORKSPACE"; then
        run_as_builder test -w "$WORKSPACE" \
            || warn "$WORKSPACE is not writable by ${PUID}:${PGID}: new spaces cannot be created there (chown it on the host)"
    else
        chown "$PUID:$PGID" "$WORKSPACE" 2>/dev/null || true
    fi
    # Project folders are left alone: a recursive chown across a share is
    # slow and hard to undo, and the Projects card names a folder whose
    # ownership is wrong. (CHOWN_PROJECTS, which did it on every boot, is gone.)
}

# The Android SDK lives in the image at /opt, so anything sdkmanager installs
# at runtime is thrown away by the next image update, and with a weekly
# rebuild that means re-downloading gigabytes on a schedule. Every directory
# that is purely downloaded content moves out to a store that persists and is
# symlinked back into place, so sdkmanager, Gradle and Android Studio all
# install to the store without knowing it.
#
# Which store: the toolchain store when one is mapped, the home volume otherwise.
# The choice is made per directory, and deliberately conservative: a
# directory that already holds gigabytes on the home volume keeps pointing
# there, because silently retargeting the link would make an existing 30GB
# library vanish from every tool that uses it. New directories, and empty
# ones, go straight to the share. Consolidating the two is a host-side move
# of the folder, which needs no cooperation from in here.
persist_android_downloads() {
    local sdk="${ANDROID_HOME:-/opt/android-sdk}"
    local home_root="$BUILDER_HOME/.sdk"
    local share; share="$(sdk_root)/android"
    local sub store cand dir name adopted=0 nudge=0

    [ -d "$sdk" ] || return 0
    mkdir -p "$share" 2>/dev/null || true

    # build-tools and the emulator join the list the moment they stop being
    # baked into the image: they are downloads like any other, and the
    # emulator alone is 800MB of every pull.
    for sub in system-images platforms build-tools emulator ndk cmake \
               extras add-ons sources skins; do
        # The share first, then the home volume's own toolchain store root (where packages
        # land when no share is mapped). Whichever actually holds packages
        # wins, so a library that exists is never hidden behind an empty
        # directory somewhere else, the one failure mode that matters here,
        # because "hidden" looks exactly like "gone" to Gradle.
        store=""
        for cand in "$share/$sub" "$home_root/android/$sub"; do
            if [ -d "$cand" ] && [ -n "$(ls -A "$cand" 2>/dev/null)" ]; then
                store="$cand"; break
            fi
        done
        [ -n "$store" ] || store="$share/$sub"   # nothing anywhere yet
        [ "$store" = "$share/$sub" ] || nudge=1
        mkdir -p "$store"

        # Adopt whatever the image shipped before replacing the directory, or
        # the baked-in system image disappears the moment the symlink lands.
        # -e rather than a copy each time: these are immutable once downloaded.
        if [ -d "$sdk/$sub" ] && [ ! -L "$sdk/$sub" ]; then
            for dir in "$sdk/$sub"/*/; do
                [ -d "$dir" ] || continue
                name="$(basename "$dir")"
                if [ -e "$store/$name" ]; then
                    continue
                fi
                # Gigabytes, on the first start after an image ships a new one.
                # Announce it rather than looking hung.
                log "adopting ${sub}/${name} onto the home volume"
                cp -a "$dir" "$store/$name"
                adopted=1
            done
            rm -rf "${sdk:?}/$sub"
        fi

        if ! ln -sfn "$store" "$sdk/$sub"; then
            warn "could not link ${sdk}/${sub} to ${store}"
            warn "runtime sdkmanager installs will not survive the next image update"
        fi
    done

    if [ "$adopted" -eq 1 ]; then
        log "android sdk downloads persist outside the image"
    fi
    if [ "$nudge" -eq 1 ]; then
        # Nothing is broken (the links point at the packages wherever they
        # are), so this is information, not an instruction. Moving them is a
        # host-side `mv` into the toolchain store and a restart; the container has
        # no better way to do it than the operator does, and doing tens of GB
        # of copying from in here without being asked would be worse.
        log "some SDK packages still live on the home volume rather than the share."
        log "They work as they are. To consolidate: stop the container, move"
        log "them into the toolchain store on the host, and start it again."
    fi

    chown -R "$PUID:$PGID" "$share" 2>/dev/null || true
    return 0
}

# How long each hook took, and how far into the boot it started.
#
# The dashboard is a hook like any other, so everything before it is time the
# operator spends looking at a browser that will not connect, and until this,
# the log said which hooks ran and nothing about which one was the wait. A
# guess about that is worth nothing; nine hooks run before the web UI and any
# of them could be the one.
#
# SECONDS is bash's own counter, reset at the top of the boot, so both numbers
# come free.
# The shielded secrets belong to the one hook that sets a publishing
# credential up from them. Every other hook runs without them: a downloader
# has no use for the install key, and a hook in the state's own folder is a
# file the account wrote, or something that writes where the account does.
HOOKS_WITH_SECRETS=(35-publishing.sh)

# The scripts this library is one of, where the helper it asks is: in the
# image /opt/aerieos/scripts, root's own as this file is.
BOOT_SCRIPTS="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# hook_approved DIR NAME: whether the hook NAME of the folder DIR may run at
# this start: the image's own always, the state's as an administrator
# approved it (root-hook check), and any at a start that is not root.
hook_approved() {
    [ "$(id -u)" -ne 0 ] && return 0
    [ "$1" = /opt/aerieos/scripts/startup.d ] && return 0
    bash "$BOOT_SCRIPTS/root-hook" check "$2" >/dev/null 2>&1
}

run_hooks() {
    local dir script started took name v run st
    local -a bare=() shed=()
    for v in "${SECRET_VARS[@]}"; do shed+=(-u "$v"); done
    for dir in /opt/aerieos/scripts/startup.d "${DASHBOARD_STATE:-/config}/startup.d"; do
        [ -d "$dir" ] || continue
        for script in "$dir"/*.sh; do
            [ -e "$script" ] || continue
            name="$(basename "$script")"
            case "$script" in
                *.disabled.sh)
                    log "skipping $name (disabled)"
                    continue
                    ;;
            esac
            # A root hook needs root: started as another user they ran
            # anyway and failed, while the start said root hooks were
            # skipped (diag report #120). Now skipped, as said.
            if [ "$(id -u)" -ne 0 ] && [[ "$script" == *.root.sh ]]; then
                log "skipping $name (needs root, and this container is not)"
                continue
            fi
            # A hook in the state's own folder runs only as an
            # administrator approved it, root or not: the dashboard's
            # account can write that folder, and anything else that writes
            # there (another container sharing the user id, a network share)
            # could otherwise put a script here for the next start to run. One
            # that ran unapproved as the account could ask for a root hook's
            # approval itself, so the ordinary ones wait too. The image's own
            # hooks are root's already. A start that is not root has no
            # approvals to read and no root hook to guard: its hooks run as
            # the account that could write them anyway.
            if ! hook_approved "$dir" "$name"; then
                log "skipping $name (a hook not approved as it is now: approve it under Controller settings, Startup hooks)"
                continue
            fi
            # ...and what runs is the copy root-hook makes of it as it was
            # approved, in a folder only root writes: asked whether it may
            # run and then run by its name, the file could be changed
            # between the two by whoever else writes this folder. Where no
            # such copy can be kept (a root file system that takes no
            # write, a folder nothing runs from), it runs from its own
            # folder as it did, and the start says so.
            run="$script"
            if [ "$(id -u)" -eq 0 ] && [ "$dir" != /opt/aerieos/scripts/startup.d ]; then
                st=0
                run="$(bash "$BOOT_SCRIPTS/root-hook" stage "$name" 2>/dev/null)" || st=$?
                if [ "$st" -eq 3 ]; then
                    warn "hook $name could not be copied where only root writes: run from its own folder"
                    run="$script"
                    chmod +x "$script" 2>/dev/null || true
                elif [ "$st" -ne 0 ] || [ -z "$run" ]; then
                    log "skipping $name (a hook changed as the start read it: approve it under Controller settings, Startup hooks)"
                    continue
                fi
            else
                chmod +x "$script" 2>/dev/null || true
            fi
            started=$SECONDS
            # With the secrets, for the image's own hooks named above; without
            # them for every other.
            bare=(env "${shed[@]}")
            if [ "$dir" = /opt/aerieos/scripts/startup.d ] && [[ " ${HOOKS_WITH_SECRETS[*]} " == *" $name "* ]]; then
                bare=(env)
            fi
            if [ "$(id -u)" -ne 0 ]; then
                log "hook: $name (+${started}s)"
                "${bare[@]}" "$run" || warn "hook $name exited $?"
            elif [[ "$script" == *.root.sh ]]; then
                log "hook (root): $name (+${started}s)"
                "${bare[@]}" "$run" || warn "hook $name exited $?"
            else
                log "hook: $name (+${started}s)"
                as_account "${bare[@]}" HOME="$BUILDER_HOME" "$run" \
                    || warn "hook $name exited $?"
            fi
            took=$(( SECONDS - started ))
            # Only when it is worth reading. A hook that finishes inside a
            # second is not the one anybody is waiting for, and a line per
            # hook saying "0s" is noise over the ones that matter.
            if [ "$took" -ge 1 ]; then
                log "  ...$name took ${took}s"
            fi
        done
    done
}

# The finish line, for anything a hook started that is now measuring a
# controller it was itself part of building, the dashboard's doctor above
# all. World-readable: it is read by the builder user.
# Braced: bash performs the redirections left to right and reports a failed
# one itself, so `: > file 2>/dev/null` still prints "Permission denied".
boot_ready() {
    if { : > "$BOOT_READY_FILE"; } 2>/dev/null; then
        chmod 644 "$BOOT_READY_FILE" 2>/dev/null || true
    fi
}

# The state's version, before anything writes to it: a state a newer
# build wrote, or one older than this build migrates from, stops the boot
# here with the one sentence saying what to do, and the logs it would rotate
# are left as they are. The dashboard asks again. In the container the
# sentence is then served on the dashboard's port in the boot's place
# (hold_refused), so a browser meets the reason and not a dead port; a
# bare-metal boot ends here.
state_gate() {
    local state="${DASHBOARD_STATE:-/config}"
    python3 /opt/aerieos/scripts/dashboard/stateversion.py check "$state" && return 0
    if holds_refused; then
        warn "${state} is not one this build may start on; nothing was changed"
        hold_refused "$state"
    fi
    die "${state} is not one this build may start on; nothing was changed"
}

# The deploy keys made or pasted in a space's settings, into the agent
# setup_ssh_agent started: after install_key_file, since they are sealed
# under the install key and the helper is told where that is by
# install_key_file. Loaded from setup_ssh_agent, which runs first, a new
# container found no key to open them with and loaded none: seen on the dev
# instance the first time the helper's words reached the log. What the
# helper says of a key goes to that log: a plain one it sealed at this
# start, one it could not load.
load_deploy_keys() {
    local n
    [ "$(id -u)" -eq 0 ] && [ -S "$AERIE_RUN_DIR/ssh-agent.sock" ] || return 0
    n="$(/opt/aerieos/scripts/deploy-key --load || echo 0)"
    case "$n" in ''|*[!0-9]*|0) ;; *) log "ssh-agent: ${n} deploy key(s) loaded" ;; esac
}

# Build the command the boot will exec, honoring the container CMD.
resolve_command() {
    case "${1:-supervise}" in
        supervise) printf '%s\0' /opt/aerieos/scripts/supervisor.sh ;;
        shell|bash)
            # Bare `bash`/`shell` means "give me a login shell"; anything with
            # arguments (e.g. `bash -c '...'`) must run verbatim.
            if [ "$#" -le 1 ]; then
                printf '%s\0' bash -l
            else
                printf '%s\0' "$@"
            fi
            ;;
        *) printf '%s\0' "$@" ;;
    esac
}
