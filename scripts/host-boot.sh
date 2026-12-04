#!/usr/bin/env bash
#
# A controller installed bare metal starts here.
#
# What the container's entrypoint is under tini, this is under systemd: the
# unit nodes/install-controller.sh writes (aerieos-controller.service)
# runs it as root with the env file the installer wrote in place of
# compose's, and it takes the same steps in the same order (lib/boot.sh):
# the secrets stash, the state gate, the log, the home seed, the deploy-key
# agent, the image ledger, the hooks. Then it hands off to the supervisor as
# the controller's own account, for good.
#
# What it does not do, because the container's reasons for them do not hold
# on a machine of its own: no user is remapped (the installer made the
# account with the ids it keeps), the machine's timezone is the machine's
# (TZ still reaches every process the controller starts), and gosu is not
# needed (setpriv, from util-linux, drops privileges the same way).
#
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "host-boot.sh runs as root, from the aerieos-controller service" >&2; exit 1; }
# What the controller writes is its account's alone, wherever it writes it:
# its own folders are 0700 already, and a store moved from
# Settings to a folder of the machine's is made the same way rather than
# readable by the node's accounts beside it.
umask 077
# The environment the image's ENV gives the container, the release's stamp
# and the env file, before anything reads a path.
# shellcheck source=lib/host-env.sh
. /opt/aerieos/scripts/lib/host-env.sh
# shellcheck source=lib/common.sh
. /opt/aerieos/scripts/lib/common.sh

AERIE_ACCOUNT="${AERIE_ACCOUNT:-aerieos}"
# Exported with the ids below: a root hook (46-playwright.root.sh) is a
# process of its own, and drops to the account through common.sh with them.
AERIE_DROP=setpriv
export AERIE_DROP
AERIE_SECRETS_DIR="${AERIE_SECRETS_DIR:-/etc/aerieos-controller/secrets}"
export BOOT_WHAT="controller"
id -u "$AERIE_ACCOUNT" >/dev/null 2>&1 \
    || die "there is no account ${AERIE_ACCOUNT} on this machine: run nodes/install-controller.sh again"
PUID="$(id -u "$AERIE_ACCOUNT")"
PGID="$(id -g "$AERIE_ACCOUNT")"
export PUID PGID AERIE_ACCOUNT
# shellcheck source=lib/boot.sh
. /opt/aerieos/scripts/lib/boot.sh

# The folder the deploy-key agent's socket for the account lives in: the
# account's group may enter it and nobody else (the node's session and job
# accounts above all), where the container's sits in /run.
sock_dir() {
    local d
    d="$(dirname "${SSH_AUTH_SOCK:-/run/aerieos-controller/ssh-agent.sock}")"
    install -d -m 0750 -o root -g "$PGID" "$d"
}

main() {
    stash_secrets
    rm -f "$BOOT_READY_FILE" 2>/dev/null || true
    state_gate
    setup_logging
    banner
    seed_home
    sock_dir
    setup_ssh_agent
    record_image
    # Before the hooks, which start the dashboard.
    install_key_file
    load_deploy_keys
    run_hooks
    log "hooks done (+${SECONDS}s from start)"
    boot_ready

    local -a cmd=()
    mapfile -d '' -t cmd < <(resolve_command "$@")
    log "starting: ${cmd[*]} as ${AERIE_ACCOUNT}"
    unset "${SECRET_VARS[@]}"
    exec setpriv --reuid="$AERIE_ACCOUNT" --regid="$PGID" --init-groups \
        env HOME="$BUILDER_HOME" USER="$AERIE_ACCOUNT" LOGNAME="$AERIE_ACCOUNT" "${cmd[@]}"
}

main "$@"
