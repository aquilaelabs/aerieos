# How AerieOS works

AerieOS is one container, the **controller**, and the machines it enrolls,
the **nodes**. The controller serves the dashboard and keeps every space's
notebook and record; the nodes run the work: the agents' sessions, builds, tests,
CI, the emulator and containers. This page is the overview: what the image
carries, how it is kept safe and how it starts, and which doc explains each
part. The design decisions behind it, with their dates and reasons, are in
[decisions.md](decisions.md); the setup steps are in [install.md](install.md).

## Where each part is explained

The docs follow the rail, the column of pages down the dashboard's left
edge:

| On the rail | What it is | Explained in |
|---|---|---|
| Home, the top bar, the dock | The landing page, the bell, the search, the terminals and the chat | [dashboard.md](dashboard.md) |
| Spaces | Every space as a card; making, linking, archiving and deleting one | [projects.md](projects.md) |
| A space's page | Its notebook: Overview, Sessions, Permissions, Settings, Roadmap, Bugs, Git, Tests, Analysis, Artifacts, Docker, VMs, Kubernetes, Signing, Wiki, Design | [notebook.md](notebook.md) |
| Build | Library, Emulator and Phone | [toolchains.md](toolchains.md) |
| Build, Machines | The coding agents: installed from the Library, signed in to on the Installed page | [agents.md](agents.md) |
| Machines, a space's page | CI runner, builds, tests, the scanner's findings, signing and releases | [building.md](building.md) |
| Containers, Machines | The Docker manager and its System section; nginx, the Scanners and k3s, services installed from the Library | [containers.md](containers.md) |
| Containers | VMs | [vms.md](vms.md) |
| Containers | Kubernetes: the clusters spaces deploy to, and each space's environments on them | [kubernetes.md](kubernetes.md) |
| Controller, Machines, Jobs | This controller, Controller settings, Network, Nodes, Storage, Installed, Files and the job queue | [machines.md](machines.md) |
| Sessions | each agent's sessions: starting one, what it sees, what it is told | [sessions.md](sessions.md) |
| People, You | Users, Roles, and your Profile | [people.md](people.md) |
| Build > Library, Phone | The companion app for an Android phone | [companion-app.md](companion-app.md) |
| (a terminal) | The `aerie` command | [aerie-command.md](aerie-command.md) and [reference.md](reference.md) |

## What's in the image

| | |
|---|---|
| **The coding agents** | Not in the image: a session runs on a node, and the node installs them (Claude Code, Codex CLI, Copilot CLI, Grok Build, OpenCode) |
| **Node** | 22.x (NodeSource) + npm, corepack (yarn/pnpm shims) |
| **Python** | 3.12, `uv`, `pipx`, venv |
| **Playwright** | CLI + the system deps; the browsers themselves install to the [toolchain store](toolchains.md#the-toolchain-store-lives-outside-the-image) and appear at `/opt/pw-browsers` |
| **Android, Java, Flutter, .NET…** | Not in the image. A node's, from its toolchain store: the JDK, the SDK and the emulator are cards on the Library page, installed with the node picked, and the system images the emulator boots are on the Emulator page |
| **Git** | git, git-lfs, `gh` CLI |
| **Docker** | CLI + compose/buildx plugins; no daemon and no host socket here, so containers run on a node |
| **Search** | ripgrep, fd, fzf, jq, yq |
| **Build** | build-essential, cmake, pkg-config |
| **Lint** | shellcheck, hadolint, actionlint, ruff, node --check: `aerie lint` runs the right ones over a repo |
| **Media** | ffmpeg, imagemagick |
| **Runner** | Not in the image: CI runners are a node's, added on the CI runner page under Machines |
| **Versioning** | `mise` for per-space tool pinning (gradle, go, rust, on demand) |

Slimmer builds: `--build-arg INSTALL_PLAYWRIGHT=false`, `INSTALL_ANDROID=false`.
The heavyweight toolchains (Flutter, .NET, Swift, extra Android packages)
are never in the image at all; `aerie toolchains install` puts them on a share that an
update cannot touch. See [the toolchain store lives outside the image](toolchains.md#the-toolchain-store-lives-outside-the-image).

## Security model, in short

- **Repo mounts** expose only those trees; writes land as `nobody:users`.
- **No Docker socket**: nothing mounts the host's, so reaching the host
  requires a kernel exploit.
- **Secrets shielding**: publishing tokens always scrubbed from session env +
  root-only sudo helper for runner tokens, whose store is a named volume of the daemon's
  rather than a directory under `/config`, so it stays root-owned even
  when appdata is a squashed NFS share; SSH keys usable via root-owned
  agent but not readable; logs redacted (patterns + literal values).
- **No passwords, no general sudo**: `root` and `builder` are locked
  accounts; brute-forcing has no target. Builder may sudo exactly two
  commands: `mint-runner-token`, which only emits 1-hour tokens, and
  `deploy-key`, which keeps a space's deploy key root-only and loads it
  into the agent.
- **Your root door** is host-side: `docker exec -it -u 0 Aerie-Workshop bash`.
- Don't attach the runner to public repos; treat container-produced commits
  and packages with normal review.

Full discussion: [unraid.md](unraid.md#notes-and-gotchas); the threat model, who is trusted for what and what each store protects, is [security.md](security.md).

## Without the container

The controller can also be installed on a machine of its own, bare metal
(`nodes/install-controller.sh`, [install.md](install.md#bare-metal)): the
same files under `/opt/aerieos`, laid out from the Dockerfile's own
`COPY` lines; the same packages, read from one list
(`config/controller-packages.tsv`) by both; the same boot, whose steps are
`scripts/lib/boot.sh` for the container's entrypoint and for
`scripts/host-boot.sh` alike; and the same state, with its version checked
before an update lays a release out. Its one difference is that the
machine can be a node of its own controller, an ordinary agent row on the
Nodes page marked as this machine, whose sessions are walled off from the
controller: out of its state, secrets and ports, in a network of their own,
and refused to start when any of that does not hold
([decisions.md](decisions.md#a-controller-installed-bare-metal-and-its-own-node)).

## Startup hooks

The entrypoint runs as root: stash/scrub secrets, remap `builder` to
`PUID:PGID`, seed the home volume (never overwriting), start the ssh-agent,
then executes hooks and drops privileges (on a bare-metal install,
`host-boot.sh` takes the same steps without the remap, under the service
manager, and drops to its own account):

| Hook | Does |
|---|---|
| `30-git-and-auth.sh` | git defaults and GitHub's host keys; no commit identity and no container-wide token |
| `35-publishing.sh` | npm publish auth, when an `NPM_TOKEN` is in the secrets folder |
| `40-projects.sh` | space report, optional per-space bootstrap |

Your own hooks go in `config/startup.d/` on the share: `*.disabled.sh` is
skipped, the rest run in filename order, a `*.root.sh` as root and any other
as the dashboard's account. Each runs only once an administrator has read
it and approved it as it is, under Controller settings, Startup hooks: the
dashboard's account can write that folder, and so can anything else that
shares it, so a new one, or one changed since its approval, waits there
until approved, root or not. What a start runs is a copy of the hook as it
was approved, read once into a folder only root writes, so a file changed
between the start's look at it and its run is not what runs; a hook that
finds other files by its own location names the folder instead
(`/config/startup.d`). (A container that is not started as root has
no approvals and no root hooks: its hooks run as they are.) All hooks are
idempotent: they check state before installing.

The dashboard starts early in the boot, before any space's own `setup.sh`
and the SDK/Playwright hooks, so the web UI is reachable in seconds rather
than after the whole start-up. For a few of those seconds it knows less than
it will: the toolchain store is listed as a space until the hook that marks
it runs, and the git facts on the cards are blank. All of that corrects itself on the next
poll. `aerie logs` times each
hook and prints how far into the boot it started, so "what is the wait" is a
question the log answers.
