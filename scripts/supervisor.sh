#!/usr/bin/env bash
#
# PID 1 payload (running as `builder`), or a bare-metal install's main
# process under systemd (running as its account): the same loop either
# way, since a `systemctl stop` is the SIGTERM a `docker stop` is.
#
# Keeps the container alive and owns the graceful shutdown below. Neither CI
# nor a Claude session runs here any more: every runner is on a node
# (docs/nodes.md phase 7) and so is every session, and the emulator left
# with them (ccce6ee). So what a stop has to be careful with is the terminals,
# and nothing here is slow.
#
set -euo pipefail

# shellcheck source=lib/common.sh
. /opt/aerieos/scripts/lib/common.sh
# shellcheck source=lib/supervise.sh
. /opt/aerieos/scripts/lib/supervise.sh

# ---------------------------------------------------------------------------
# Graceful shutdown
#
# `docker stop` gives us SIGTERM and then SIGKILL after a timeout. A NAS's Docker
# page always passes that timeout explicitly (its DockerClient.php stops a container with
# `/containers/<id>/stop?t=` DOCKER_TIMEOUT, default **10**), so the container's
# own --stop-timeout is ignored and ten seconds is all we get out of the box.
#
# Everything here is therefore ordered by value-per-second, not by tidiness:
# record state first because it costs milliseconds, signal everything next
# because signaling is instant, and only then wait. Whatever we are killed
# part-way through, the earlier steps already happened.
# ---------------------------------------------------------------------------

# Save the terminal sessions so the next boot can put them back.
#
# What is saved is the shell, not what was running in it: the directory it was
# in and what had been printed there. Processes go down with the container,
# which is what a restart is, and pretending otherwise by restarting them would
# be a different and much worse promise.
#
# Claude sessions are deliberately not saved. A conversation ended with the
# container; recreating its terminal would produce a new session wearing the old
# one's name, which is exactly the confusion the tab pruning already avoids.
SESSION_DIR="${DASHBOARD_STATE:-/config}/sessions"
# A constant, not a setting: nobody had a reason to change it,
# and a variable that nobody changes is five places to keep in step.
SESSION_LINES=2000

save_sessions() {
    local name dir first=1 out="$SESSION_DIR/index.json"
    mkdir -p "$SESSION_DIR" 2>/dev/null || return 0
    # Anything from a previous boot that is not saved again below is stale.
    rm -f "$SESSION_DIR"/*.hist 2>/dev/null || true
    {
        printf '['
        while read -r name dir; do
            [ -n "$name" ] || continue
            # The names bb-tty makes are all of this shape; anything else is not
            # ours to write into a filename.
            case "$name" in *[!A-Za-z0-9._-]*) continue ;; esac
            [ -d "$dir" ] || dir="$WORKSPACE"
            # -e keeps the colors, so a restored terminal looks like the one
            # that was there rather than a flat transcript of it.
            tmux capture-pane -p -e -S "-${SESSION_LINES}" -t "$name" \
                > "$SESSION_DIR/${name}.hist" 2>/dev/null || true
            [ "$first" -eq 1 ] || printf ','
            first=0
            printf '\n  {"name": "%s", "cwd": "%s"}' "$name" "$(json_str "$dir")"
        done < <(tmux list-panes -a -F '#{session_name} #{pane_current_path}' 2>/dev/null \
                 | sort -u -k1,1 || true)
        [ "$first" -eq 1 ] || printf '\n'
        printf ']\n'
    } > "$out.tmp" 2>/dev/null && mv -f "$out.tmp" "$out" 2>/dev/null || true
    log "shutdown: saved $(grep -c '"name"' "$out" 2>/dev/null || echo 0) terminal sessions"
}

shutdown() {
    trap '' TERM INT                 # a second stop must not re-enter this
    # A few seconds, and only for the dashboard: it writes its state on the
    # way out. There is nothing else slow here. This used to wait up to 90s
    # for an emulator to power off, and the emulator left the controller in
    # ccce6ee, so the wait was for a process that cannot be running.
    local t0 waited grace=5
    t0=$(date +%s)
    log "shutdown: stopping cleanly"

    # --- instant work, before anything can time us out ---------------------
    save_sessions
    local dash
    dash="$(dashboard_pid || true)"
    [ -z "$dash" ] || kill -TERM "$dash" 2>/dev/null || true

    # --- and give the dashboard its moment to finish that write ------------
    while dashboard_pid >/dev/null 2>&1; do
        waited=$(( $(date +%s) - t0 ))
        if [ "$waited" -ge "$grace" ]; then
            warn "shutdown: the dashboard is still going after ${grace}s; forcing the rest"
            break
        fi
        sleep 1
    done

    # Last, because it takes the terminals with it, including any this ran in.
    tmux kill-server 2>/dev/null || true
    log "bye"
    exit 0
}
trap shutdown TERM INT

# The container NAME is what `docker exec` needs, and it is not the hostname:
# A NAS host may name the container AerieOS while its hostname is another word,
# and docker matches names case-sensitively. Such a host exports HOST_CONTAINERNAME;
# fall back to the hostname elsewhere.
CONTAINER_NAME="${HOST_CONTAINERNAME:-${HOSTNAME:-}}"
# ...and on a controller installed bare metal there is no container to
# exec into: the installer's bb on the PATH runs as the controller's account,
# with its env file, for anybody who may sudo.
if [ "${AERIE_INSTALL:-}" = bare-metal ]; then
    SHELL_HOW="sudo aerie shell"
    SHELL_WHO="the controller's account (${USER:-${AERIE_ACCOUNT:-its own}})"
else
    SHELL_HOW="docker exec -it ${CONTAINER_NAME} aerie shell"
    SHELL_WHO="the builder user"
fi

cat <<EOF
[$PRODUCT_SAY] ready.

  A Claude session runs on its project's node, opened from the dashboard.
  A shell as ${SHELL_WHO}:
      ${SHELL_HOW}

  Projects are mounted under ${WORKSPACE}:
$(find "$WORKSPACE" -maxdepth 1 -mindepth 1 -type d -printf '      %p\n' 2>/dev/null || true)
EOF

# Stay in the foreground and watch the dashboard: nothing restarted it when it
# died, and the container read healthy as long as this loop ran. It is
# started again through its own hook, which starts only what is not listening,
# at most five times an hour: a server that cannot start is said once in the
# log rather than retried forever. The sleep is a background job waited on, so
# a TERM arriving mid-sleep is handled at once rather than at the end of the
# second.
restarts=0; window_start=$(date +%s)
while :; do
    sleep 5 &
    wait $! 2>/dev/null || true
    if ! dashboard_pid >/dev/null 2>&1; then
        # A dashboard that ended because this build may not start on /config
        # (an update whose migration failed and was put back, a state it
        # does not read) is not started again. In the container the
        # sentence is served on the dashboard's port in this loop's place,
        # as it would have been at boot, the terminals saved and ended
        # first as a stop does; a bare-metal install's service ends with
        # the sentence. What starts next is the person's choice.
        if ! why="$(python3 /opt/aerieos/scripts/dashboard/stateversion.py check "${DASHBOARD_STATE:-/config}" 2>&1)"; then
            printf '%s\n' "$why" >&2
            if holds_refused; then
                warn "${DASHBOARD_STATE:-/config} is not one this build may start on"
                save_sessions
                tmux kill-server 2>/dev/null || true
                hold_refused
            fi
            die "${DASHBOARD_STATE:-/config} is not one this build may start on; the service stops"
        fi
        now=$(date +%s)
        if [ $((now - window_start)) -ge 3600 ]; then restarts=0; window_start=$now; fi
        if [ "$restarts" -lt 5 ]; then
            restarts=$((restarts + 1))
            warn "the dashboard is not running; starting it again (${restarts}/5 this hour)"
            # In the background and waited on, its output this script's
            # own: through a pipe, the server the hook starts kept the pipe
            # open for as long as it lived, so this line never ended, and a
            # stop asked of this script after its first restart was not
            # heard until it was killed (the sessions unsaved, the dashboard
            # never asked to finish).
            bash /opt/aerieos/scripts/startup.d/15-dashboard.sh 2>&1 &
            wait $! 2>/dev/null || true
        elif [ "$restarts" -eq 5 ]; then
            restarts=6
            warn "the dashboard died five times in an hour and is left down: read $(bb_log_dir)/dashboard.log"
        fi
    fi
done
