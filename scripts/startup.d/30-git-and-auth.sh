#!/usr/bin/env bash
#
# Git identity, credential helper and SSH known_hosts.
#
set -euo pipefail
. /opt/aerieos/scripts/lib/common.sh

# No global commit identity: it is a project's own setting (prefs.py), written
# into each repo's config by the settings dialog and by 40-projects.sh at boot.

# Sane defaults for a container that edits shares owned by another uid. The
# home is kept across starts, so the one line is written in place of any it
# has and never added beside them.
git config --global --replace-all safe.directory '*'
git config --global init.defaultBranch main
git config --global pull.rebase false
git config --global core.editor "${GIT_EDITOR:-nano}"

# Silence advice blocks that only *explain* a state git already reports, so the
# state itself is never hidden: detached HEAD still shows in status/checkout,
# and `git status` still lists every file. Advice that tells you how to resolve
# something (push rejections, merge conflicts) is deliberately left on.
git config --global advice.detachedHead false
git config --global advice.statusHints false
git config --global advice.waitingForEditor false

# A git token belongs to one project: typed into the clone dialog, stored at
# /config/gitcreds/<project> and named by that repo's own .git/config, so a
# token that opens one repository opens one repository. There is no
# container-wide GitHub token: a node's runner token is the node's, kept
# root-only through mint-runner-token, and gh is not signed in here.

# GitHub's SSH host keys, so `git clone git@github.com:...` does not stall
# on an interactive prompt inside a non-tty job: the keys GitHub publishes,
# carried in the image (config/github-known-hosts), in place of whatever
# the file says of github.com. Nothing is asked of the network, so a start
# with no internet has them, and no answer to a scan is ever trusted as
# GitHub. Every other host's lines are kept as they are.
mkdir -p "${HOME}/.ssh"
chmod 700 "${HOME}/.ssh"
github_keys=/opt/aerieos/config/github-known-hosts
known="${HOME}/.ssh/known_hosts"
if [ -s "$github_keys" ]; then
    [ -e "$known" ] || : > "$known"
    pinned="$(mktemp "${known}.XXXXXX")"
    { grep -v -E '^github\.com[ ,]' "$known" || true; grep -v -E '^(#|$)' "$github_keys"; } > "$pinned"
    if cmp -s "$pinned" "$known"; then
        rm -f "$pinned"
    else
        mv "$pinned" "$known"
        log "wrote GitHub's published host keys to known_hosts"
    fi
else
    warn "GitHub's host keys are not in this image ($github_keys): github.com is not in known_hosts"
fi
chmod 600 "$known" 2>/dev/null || true
