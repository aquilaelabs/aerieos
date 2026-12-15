# syntax=docker/dockerfile:1
# check=skip=SecretsUsedInArgOrEnv
# The check= line sits directly under syntax= because parser directives are
# the unbroken run of comments at the very top: an ordinary comment between
# them ends the run, and a directive after it is read as a comment. That is
# why the skip above was in the file and the warning still printed on every
# build. It fires on ENV SSH_AUTH_SOCK, whose value is a socket PATH (the
# rule pattern-matches names containing AUTH/KEY/TOKEN/SECRET); the
# reasoning lives at that line.
# DS-0002 (image runs as root) suppressed: no USER on purpose. The entrypoint
# must start as root to load shielded secrets into a root-owned agent and set
# up the runner, and only then hands sessions to `builder`; a USER here would
# break exactly the privilege separation the finding is asking for.
#trivy:ignore:AVD-DS-0002

##############################################################################
# AerieOS: a Claude Code workstation and the controller for build nodes,
# the machines where builds, tests, CI and the Android emulator actually run.
##############################################################################
# The base image by its tag and the digest of its list, so an image built
# again starts from the same bytes until the digest moves (tools/pins.py
# check and move --file Dockerfile, with the other pins).
FROM ubuntu:24.04@sha256:9c7f200c07e3d4a03e7249d2c16bf66a51120fb876aa2242cf31451412543289

LABEL org.opencontainers.image.title="AerieOS" \
      org.opencontainers.image.description="Claude Code workstation and build-node controller" \
      org.opencontainers.image.source="https://github.com/aquilaelabs/aerieos" \
      org.opencontainers.image.licenses="Apache-2.0"

ARG DEBIAN_FRONTEND=noninteractive
ARG NODE_MAJOR=22
ARG TARGETARCH

# --- Playwright build knob -------------------------------------------------
# "false" for a slimmer image without the module and its libraries. There is
# no Android knob any more: the SDK is a node's, from its store (10c).
ARG INSTALL_PLAYWRIGHT=true

# Several steps below pipe curl into a shell or into gpg. Under the default
# /bin/sh the exit status of a pipeline is only its *last* command, so a failed
# download would be silently baked into the image. Fail on any stage instead.
SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# NPM_CONFIG_FUND / PIP_DISABLE_PIP_VERSION_CHECK drop banners that carry no
# information: the funding appeal and the "a new pip is available" nag. Set as
# container env rather than in the shell profile, because that profile is
# guarded on an interactive shell and a Claude session's commands are not one.
# Deliberately NOT disabling `npm audit`: that one is a real signal.
# PYTHONDONTWRITEBYTECODE: a session that runs `python3 -m py_compile` (or any
# script) in a mounted project should not leave __pycache__ litter in the
# repo. NODE_PATH: the image's global modules (Playwright above all, linked
# there from the prefix its lock installs it into) resolve from a
# `require()` in any directory, instead of every session symlinking them
# into a scratch node_modules first. (ESM `import` ignores NODE_PATH; use
# createRequire, as scripts/dashboard/test/lib.mjs does.)
ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    TZ=Etc/UTC \
    NPM_CONFIG_FUND=false \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    NODE_PATH=/usr/lib/node_modules \
    BUILDER_HOME=/home/builder \
    WORKSPACE=/workspace \
    PATH=/opt/aerieos/bin:/home/builder/.npm-global/bin:/home/builder/.local/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin

# ---------------------------------------------------------------------------
# Base system + build toolchain
#
# The packages are config/controller-packages.tsv's deb column, read by the
# one reader a bare-metal install reads it with too (R90 step 2), so the
# image and nodes/install-controller.sh install the same list. Copied alone
# and first, so only an edit of the list itself rebuilds this layer. The
# count is checked: a reader that printed nothing would otherwise install
# nothing and pass.
#
# Every apt in the build, and in the image after it, tries a download that
# failed five times before it gives up (the file written first below), and
# each `apt-get update` of the build fails when any index could not be
# fetched (Error-Mode=any). By itself an update exits 0 with every index
# missing, so an archive that did not answer for a few seconds ended the
# build in the install after it, as fifty packages it could not locate.
# ---------------------------------------------------------------------------
COPY config/controller-packages.tsv /opt/aerieos/config/controller-packages.tsv
COPY scripts/lib/controller-packages.sh /opt/aerieos/scripts/lib/controller-packages.sh
# hadolint ignore=SC2046
RUN set -eux; \
    pkgs="$(bash /opt/aerieos/scripts/lib/controller-packages.sh deb core tools image)"; \
    [ "$(printf '%s\n' "$pkgs" | wc -l)" -ge 50 ]; \
    printf 'Acquire::Retries "5";\n' > /etc/apt/apt.conf.d/80-aerieos-retries; \
    apt-get -o APT::Update::Error-Mode=any update; \
    apt-get install -y --no-install-recommends $(printf '%s\n' "$pkgs"); \
    ln -sf /usr/bin/fdfind /usr/local/bin/fd; \
    git lfs install --system; \
    rm -rf /var/lib/apt/lists/*

# ---------------------------------------------------------------------------
# Node.js (NodeSource), GitHub CLI, Docker CLI + compose plugin
#   The Docker CLI talks to the host daemon through a mounted
#   /var/run/docker.sock; no daemon runs inside this container. Which
#   packages: the list's vendor and docker rows (config/controller-packages.tsv).
#
#   Each of the three package sources is held to its publisher's key as the
#   tree carries it (config/apt-keys), never to a key fetched as the image
#   is built: apt then takes only packages signed under it. A publisher that
#   replaces its key fails the build here until the carried one is replaced.
# ---------------------------------------------------------------------------
COPY config/apt-keys/ /tmp/apt-keys/
# hadolint ignore=SC2046
RUN set -eux; \
    pkgs="$(bash /opt/aerieos/scripts/lib/controller-packages.sh deb vendor docker)"; \
    [ "$(printf '%s\n' "$pkgs" | wc -l)" -ge 5 ]; \
    install -m 0755 -d /etc/apt/keyrings; \
    gpg --dearmor -o /etc/apt/keyrings/nodesource.gpg < /tmp/apt-keys/nodesource.asc; \
    echo "deb [signed-by=/etc/apt/keyrings/nodesource.gpg] https://deb.nodesource.com/node_${NODE_MAJOR}.x nodistro main" \
        > /etc/apt/sources.list.d/nodesource.list; \
    gpg --dearmor -o /etc/apt/keyrings/githubcli.gpg < /tmp/apt-keys/github-cli.asc; \
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli.gpg] https://cli.github.com/packages stable main" \
        > /etc/apt/sources.list.d/github-cli.list; \
    gpg --dearmor -o /etc/apt/keyrings/docker.gpg < /tmp/apt-keys/docker.asc; \
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
        > /etc/apt/sources.list.d/docker.list; \
    chmod 0644 /etc/apt/keyrings/nodesource.gpg /etc/apt/keyrings/githubcli.gpg /etc/apt/keyrings/docker.gpg; \
    rm -rf /tmp/apt-keys; \
    apt-get -o APT::Update::Error-Mode=any update; \
    apt-get install -y --no-install-recommends $(printf '%s\n' "$pkgs"); \
    rm -rf /var/lib/apt/lists/*

# ---------------------------------------------------------------------------
# Linters for the file types every project here carries: Dockerfiles, GitHub
# workflows, YAML, Python. shellcheck came from apt above; these three are
# static single binaries with no Ubuntu package worth having, and so is
# `ruff`, taken as its own release's binary so it needs neither the system
# Python nor a project venv.
#
# Each of the four is the release its row in config/image-tools.json pins:
# a version, and the sha256 of the exact file, which scripts/lib/pin-fetch
# holds the download to before it is kept. Nothing is asked what is newest,
# so an image built again holds the same files until a pin moves, and
# tools/pins.py moves one (check, move, verify, with the other tables).
#
# The point of having them *in the image* rather than only in CI: a session
# (or a person) can run the same checks CI will run, before the push. That
# is what `aerie lint` does.
# ---------------------------------------------------------------------------
COPY scripts/lib/pin-fetch /usr/local/bin/bb-pin-fetch
COPY config/image-tools.json /opt/aerieos/config/image-tools.json
RUN set -eux; \
    pins=/opt/aerieos/config/image-tools.json; \
    bb-pin-fetch "$pins" hadolint linux/amd64 /usr/local/bin/hadolint; \
    bb-pin-fetch "$pins" yq linux/amd64 /usr/local/bin/yq; \
    chmod +x /usr/local/bin/hadolint /usr/local/bin/yq; \
    bb-pin-fetch "$pins" actionlint linux/amd64 /tmp/actionlint.tar.gz; \
    tar -xzf /tmp/actionlint.tar.gz -C /usr/local/bin actionlint; \
    rm -f /tmp/actionlint.tar.gz; \
    bb-pin-fetch "$pins" ruff linux/amd64 /tmp/ruff.tar.gz; \
    tar -xzf /tmp/ruff.tar.gz -C /usr/local/bin --strip-components=1 ruff-x86_64-unknown-linux-gnu/ruff; \
    rm -f /tmp/ruff.tar.gz; \
    hadolint --version; \
    actionlint --version >/dev/null; \
    yq --version; \
    ruff --version

# ---------------------------------------------------------------------------
# Language/version tooling that lives outside apt: uv (Python) and mise.
#
# Each vendor's release asset as config/image-tools.json pins it, held to
# the pinned sha256 (scripts/lib/pin-fetch), where a vendor's install script
# piped into sh was taken on trust. The final `--version` calls make a
# silently-missing tool a build failure rather than a runtime surprise.
# ---------------------------------------------------------------------------
RUN set -eux; \
    pins=/opt/aerieos/config/image-tools.json; \
    bb-pin-fetch "$pins" uv linux/amd64 /tmp/uv.tar.gz; \
    tar -xzf /tmp/uv.tar.gz -C /usr/local/bin --strip-components=1 uv-x86_64-unknown-linux-gnu/uv uv-x86_64-unknown-linux-gnu/uvx; \
    rm -f /tmp/uv.tar.gz; \
    bb-pin-fetch "$pins" mise linux/amd64 /usr/local/bin/mise; \
    chmod +x /usr/local/bin/uv /usr/local/bin/uvx /usr/local/bin/mise; \
    uv --version; \
    mise --version

# ---------------------------------------------------------------------------
# Playwright: the module and the system libraries here, the browsers on the
# toolchain store.
#
# The three browsers are 1.3GB of pure download, the largest thing left that
# /opt would throw away on every image update, so `install-deps` (apt
# packages, which have to be in the image because they integrate with the
# system) is split from `install` (the browser bundles, which do not). The
# startup hook fetches those into the share on first boot and symlinks
# PLAYWRIGHT_BROWSERS_PATH at them, so every path the image has always
# promised (/opt/pw-browsers/chromium above all) still resolves.
#
# The env var keeps its value for the same reason: every project's playwright,
# the dashboard's tests and `bb shot` name that directory, and it is now a
# link rather than a directory.
#
# The module is installed by its lock (config/image-npm/playwright: the one
# version its package.json names, and package-lock.json with every package's
# tarball and integrity): `npm ci` installs exactly the lock's set, holds
# each tarball to its integrity, and with --ignore-scripts runs nobody's
# install script, as root or otherwise. It lands in a prefix of its own and
# is linked into the global modules and onto the PATH, so NODE_PATH and the
# `playwright` command are where they were. tools/pins.py moves the lock
# (check, move --file config/image-npm). The browsers themselves are not
# npm's: Playwright fetches, for each, the build its own version names.
# ---------------------------------------------------------------------------
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers
# A project's own Playwright installing its browsers here (or into the store
# the path is moved to) adds them without sweeping the ones it did not ask
# for, which took the store's own browsers on 7 Oct (B548).
ENV PLAYWRIGHT_SKIP_BROWSER_GC=1

# DS-0017 suppressed: the apt-get update below feeds `playwright
# install-deps`, which runs apt-get install itself in this same layer; the
# scanner only recognizes a literal install and reports the update as alone.
#trivy:ignore:AVD-DS-0017
COPY config/image-npm /usr/local/lib/aerieos-npm
RUN set -eux; \
    if [ "${INSTALL_PLAYWRIGHT}" != "true" ]; then echo "skipping Playwright"; exit 0; fi; \
    npm ci --ignore-scripts --no-audit --prefix /usr/local/lib/aerieos-npm/playwright; \
    ln -s /usr/local/lib/aerieos-npm/playwright/node_modules/playwright "$(npm root -g)/playwright"; \
    ln -s /usr/local/lib/aerieos-npm/playwright/node_modules/.bin/playwright /usr/local/bin/playwright; \
    apt-get -o APT::Update::Error-Mode=any update; \
    playwright install-deps chromium firefox webkit; \
    npm cache clean --force; \
    rm -rf /var/lib/apt/lists/*; \
    playwright --version

# ---------------------------------------------------------------------------
# Unprivileged user. UID/GID are remapped at startup from PUID/PGID, so the
# build-time numbers here are only a placeholder. Ubuntu 24.04 ships a stock
# "ubuntu" user on 1000, dropped here so 1000 is free.
# ---------------------------------------------------------------------------
RUN set -eux; \
    userdel -r ubuntu 2>/dev/null || true; \
    groupadd -g 1000 builder; \
    useradd -m -u 1000 -g 1000 -s /bin/bash builder; \
    # No general sudo: with blanket root access, shielding secrets from the
    # builder user (i.e. from Claude sessions) would be theater. The one
    # sanctioned privileges are minting short-lived runner tokens from the
    # root-only secret stash, and the deploy keys below. System packages install via EXTRA_APT_PACKAGES,
    # which runs as root during startup.
    # ...and keeping the deploy keys made or pasted in a project's settings,
    # whose private halves the builder user never reads (deploy-key), and the
    # root startup hooks an administrator approved (root-hook, B1166).
    printf '%s\n' 'builder ALL=(root) NOPASSWD: /opt/aerieos/scripts/mint-runner-token' \
        'builder ALL=(root) NOPASSWD: /opt/aerieos/scripts/deploy-key' \
        'builder ALL=(root) NOPASSWD: /opt/aerieos/scripts/root-hook' > /etc/sudoers.d/builder; \
    chmod 0440 /etc/sudoers.d/builder; \
    # Explicitly lock both accounts' passwords: password auth must never be a
    # path to privilege in this container, and there is nothing to brute-force,
    # which is stronger than any lockout policy. (They are created locked;
    # this pins the guarantee against future drift.)
    passwd -l root; \
    passwd -l builder; \
    mkdir -p "${WORKSPACE}" /opt/aerieos; \
    chown -R builder:builder "${WORKSPACE}"

# ---------------------------------------------------------------------------
# Claude Code is NOT in this image, and is not installed at boot either: this
# container runs no session. A session runs on the node its project is bound
# to, which is where Claude Code is installed and where the login it uses
# lives (R47). Two reasons, and either would do. It is Anthropic's
# proprietary binary ("all rights reserved") and this image is published, so
# baking it in would be redistributing it; and a controller that cannot start
# a conversation cannot start one on the wrong machine.
#
# web-ext (MPL) is here: the controller carries what it needs in the image,
# and there is no package list at boot (R29, then the operator's call:
# everything else is a toolchain installed on a node). Installed by its
# lock as Playwright is (config/image-npm/web-ext), every package of its
# tree at the version and the integrity the lock names.
# ---------------------------------------------------------------------------
RUN set -eux; \
    npm ci --ignore-scripts --no-audit --prefix /usr/local/lib/aerieos-npm/web-ext; \
    ln -s /usr/local/lib/aerieos-npm/web-ext/node_modules/web-ext "$(npm root -g)/web-ext"; \
    ln -s /usr/local/lib/aerieos-npm/web-ext/node_modules/.bin/web-ext /usr/local/bin/web-ext; \
    web-ext --version; \
    corepack enable; \
    npm cache clean --force

# ---------------------------------------------------------------------------
# AerieOS scripts + home skeleton
# ---------------------------------------------------------------------------
# noVNC: the browser's half of a VM's screen (R99), the page and the RFB
# client it imports, served by the dashboard under /novnc/. MPL-2.0, its
# license kept beside it. Its release's source as config/image-tools.json
# pins it, held to the pinned sha256 (scripts/lib/pin-fetch) like every
# other tool the image takes.
RUN set -eux; \
    v="$(bb-pin-fetch /opt/aerieos/config/image-tools.json novnc linux/amd64 /tmp/novnc.tar.gz)"; \
    mkdir -p /opt/aerieos/novnc; \
    tar xzf /tmp/novnc.tar.gz -C /opt/aerieos/novnc --strip-components=1 \
        "noVNC-${v}/core" "noVNC-${v}/vendor" \
        "noVNC-${v}/vnc_lite.html" "noVNC-${v}/LICENSE.txt"; \
    rm -f /tmp/novnc.tar.gz; \
    test -f /opt/aerieos/novnc/core/rfb.js

# cloudflared: the home tunnel the controller can run itself (R176), from
# Cloudflare's release for this architecture, the one config/image-tools.json
# pins, held to the pinned sha256 (scripts/lib/pin-fetch): the client moves
# when its pin does (tools/pins.py), where the newest release of the day of
# the build was taken. Absent on an architecture it is not built for, and the
# Settings tab then says the tunnel cannot run from here.
RUN set -eux; \
    arch="$(dpkg --print-architecture)"; \
    case "$arch" in \
        amd64|arm64) ;; \
        *) echo "no cloudflared build for ${arch}; the home tunnel is not run from here"; exit 0 ;; \
    esac; \
    bb-pin-fetch /opt/aerieos/config/image-tools.json cloudflared "linux/${arch}" /usr/local/bin/cloudflared; \
    chmod +x /usr/local/bin/cloudflared; \
    cloudflared --version

# A plain COPY, with the chmod in the step below: the installer on a machine
# of its own lays a release out from these lines, read as "COPY SRC DEST"
# (install-controller.sh lay_out), and one with a flag in it is not read.
COPY scripts/ /opt/aerieos/scripts/
COPY config/skel/ /opt/aerieos/skel/
COPY config/templates/ /opt/aerieos/templates/
# The toolchain catalog the Toolchains tab renders and `aerie toolchains` walks.
# Under config/ so that the path relative to both bb and server.py is the same
# here as it is in a checkout, which is what lets `aerie dashboard dev` and the
# tests read it.
COPY config/toolchains.json /opt/aerieos/config/toolchains.json
# ...and the makers' own icons its rows name, served on their Library cards.
COPY config/pack-icons/ /opt/aerieos/config/pack-icons/
# ...and the coding agents this release carries, a pack's folder each: the
# same manifests the catalog serves, kept as packs when the controller
# starts, so an install with no network has them to install.
COPY packs/agents/ /opt/aerieos/packs/agents/
# ...and the agent skills AerieOS ships, which every node is sent with the
# bundle and a session's launcher places among its agent's own.
COPY config/skills/ /opt/aerieos/config/skills/
# ...and the publishers' release keys a download is checked against (R137).
COPY config/release-keys/ /opt/aerieos/config/release-keys/
# ...and the vetted catalog maintainers' key its signed index is checked against (R169).
COPY config/catalog.pub /opt/aerieos/config/catalog.pub
# ...and GitHub's published SSH host keys, which a start writes into the
# account's known_hosts in place of scanning whatever answers.
COPY config/github-known-hosts /opt/aerieos/config/github-known-hosts
# ...and the oldest index this release takes, so an install that holds none
# yet is not handed one from before it (catalogindex.floor).
COPY config/catalog-floor /opt/aerieos/config/catalog-floor
# ...and the proofs of the coding agents it carries: the walks' results,
# and the ones nobody has proven, which an install keeps only with its dev
# features on (scripts/dashboard/proofs.py).
COPY config/proofs/ /opt/aerieos/config/proofs/
# ...and AerieOS's own release key, public half, which the Enroll script hands
# a node to pin (R227): without it here no script carried one.
COPY config/aerieos-release.pub /opt/aerieos/config/aerieos-release.pub
# ...and who may sign a release (R199), which the updates of a machine that
# runs this image, a bare-metal install laid out by these lines, and the
# Library's downloads check a release's file list against: read from here,
# so a key is trusted because the install held it, never because a release
# names it.
COPY config/release-signers /opt/aerieos/config/release-signers
# The operating systems a VM is made from (R91), read by vms.py the same way.
COPY config/vm-images.json /opt/aerieos/config/vm-images.json
# What a sandbox VM is made from, one per hypervisor, which the Nodes tab
# renders with an identity per VM (vmtemplate.py). Two levels above
# server.py, where a checkout keeps them too.
COPY nodes/unraid-vm.xml /opt/aerieos/nodes/unraid-vm.xml
# In the bundle a node fetches, so the agent can refresh the machine's
# bb-sandbox (embedded in it) when a system job needs a newer verb.
COPY nodes/provision-linux.sh /opt/aerieos/nodes/provision-linux.sh
COPY nodes/families/ /opt/aerieos/nodes/families/
# ...and the Mac's, which the Enroll dialog fetches from here the same way.
COPY nodes/provision-macos.sh /opt/aerieos/nodes/provision-macos.sh
# The root helper that builds a session's view, in the bundle a node fetches;
# its agent installs it (R35).
COPY nodes/bb-session /opt/aerieos/nodes/bb-session
# ...and the one that cuts the network for a declared pack's install steps
# where a node's job account cannot make a network namespace itself (R234).
COPY nodes/bb-netcut /opt/aerieos/nodes/bb-netcut
COPY nodes/vm/ /opt/aerieos/nodes/vm/
# AerieOS's own docs, for the Help page (helpdocs.py, R258): the Markdown
# alone, two levels above server.py as in a checkout; the screenshots stay
# out of the image.
COPY docs/*.md /opt/aerieos/docs/
# The changelog, for the welcome panel: shown once per image update, so it
# has to travel with the image it describes. Two levels above server.py,
# where a checkout keeps it too.
COPY CHANGELOG.md /opt/aerieos/CHANGELOG.md
# The static analysis scan, which the Schedules page runs on a node as its
# built-in schedule (R117): two levels above server.py, as in a checkout.
# Carried in the image so the container can seed Unraid's icon cache itself
# rather than depending on a URL Unraid can reach. See
# scripts/startup.d/05-unraid-icon.root.sh.
COPY config/icon.png /opt/aerieos/icon.png

# The scripts' bytecode, made here (R228 step 8): PYTHONDONTWRITEBYTECODE
# above keeps a session's tree clean, and with it nothing ever wrote any, so
# every relayed verb's python compiled its modules again (200 ms where 30
# would do) and the dashboard compiled itself at each start. A node's agent
# is unaffected: its bundle takes only the .py files (bundle.sources). So is
# the bundle of aerie a node fetches, which leaves the bytecode out
# (scripts/lib/bundleparts.py): a release signs the list of that bundle's
# files from the tree, so nothing here may write or rewrite any other file
# under the parts it names, or every node that pinned the release key
# refuses the image's bundle.
RUN set -eux; \
    chmod -R +x /opt/aerieos/scripts; \
    python3 -m compileall -q -j 0 /opt/aerieos/scripts; \
    ln -sf /opt/aerieos/scripts/aerie /usr/local/bin/aerie; \
    # /opt/aerieos/bin sits first on PATH and holds privilege-dropping
    # wrappers, so `docker exec -it Aerie-Workshop aerie` runs as `builder`
    # (correct HOME, correct file ownership) instead of as root.
    mkdir -p /opt/aerieos/bin; \
    # An existing checkout's .git/config names its credential helper by the
    # path the image had under an earlier name: each of the table's earlier
    # slugs answers too.
    . /opt/aerieos/scripts/lib/names; \
    for s in $PRODUCT_EARLIER_SLUGS; do ln -s /opt/aerieos "/opt/$s"; done; \
    ln -sf /opt/aerieos/scripts/as-builder /opt/aerieos/bin/aerie; \
    chown -R builder:builder /opt/aerieos/skel

# Baked in so `docker exec` sessions also see it: when the entrypoint has
# loaded shielded keys from /secrets/ssh into the root-owned agent, every
# session's ssh/git picks them up through this socket. Harmless when no
# agent is running: ssh falls back to ~/.ssh key files.
# Two scanners flag this and both are wrong in the same way: the value is a
# PATH, and the rules pattern-match names containing AUTH/KEY/TOKEN/SECRET.
# Nothing sensitive is in the image (`docker history` shows a string) and
# the keys it leads to are root-owned in /secrets, mounted at runtime and
# unreadable to sessions by design. The socket being public is the point:
# everyone needs to reach an agent nobody can extract from.
# trivy: AVD-DS-0031. buildkit: SecretsUsedInArgOrEnv.
#trivy:ignore:AVD-DS-0031
ENV SSH_AUTH_SOCK=/run/ssh-agent.sock

# Where the toolchain store is. Runtime-only, so it lives down here: an ENV in the
# top block invalidates every layer below it, and the host then re-pulls the lot.
ENV SDK_ROOT=/sdk

ENV PUID=99 \
    PGID=100

# Which build of the image this is, readable from inside it.
#
# "Does this container have that fix yet?" had no answer from the running
# system: /opt is the image's, an Unraid container keeps serving whatever it
# last pulled, and the only clue was the uptime, which is how three rounds of
# one bug went by with the fix already published and the box still on the build
# before it. CI passes the commit and the time it built; an image built any
# other way carries neither, and the dashboard says `unstamped` rather than
# inventing something.
#
# Last, deliberately. These change on every single build, and an ARG or ENV
# invalidates every layer below it; down here that is nothing but metadata, so
# the host's pull is unaffected. In the top block this would re-download the
# whole toolchain for every commit.
# Named apart from the ENVs they fill, the way the Android baseline above is:
# `ENV X=${X}` is the same variable on both sides of one statement, which is a
# thing linters have opinions about and this file has no need to argue with.
ARG IMAGE_REV
ARG IMAGE_BUILT
ARG IMAGE_VERSION
ENV AERIE_IMAGE_REV=${IMAGE_REV} \
    AERIE_IMAGE_BUILT=${IMAGE_BUILT} \
    AERIE_VERSION=${IMAGE_VERSION}

WORKDIR /workspace

HEALTHCHECK --interval=60s --timeout=10s --start-period=90s --retries=3 \
    CMD ["/opt/aerieos/scripts/healthcheck.sh"]

ENTRYPOINT ["/usr/bin/tini", "--", "/opt/aerieos/scripts/entrypoint.sh"]
CMD ["supervise"]
