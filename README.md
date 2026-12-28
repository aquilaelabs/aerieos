<p align="center">
  <img src="scripts/dashboard/static/mark.svg" width="112" alt="AerieOS's mark: a raptor with its wings swept back, which is also the letter A">
</p>

<h1 align="center">AerieOS</h1>

<p align="center">
  <b>Your own server: disks, shares, apps and VMs, with coding agents when you want them.</b>
</p>

<p align="center">
  <a href="https://aerieos.org">aerieos.org</a> ·
  <a href="docs/install.md">Install</a> ·
  <a href="docs/README.md">Docs</a> ·
  <a href="docs/features.md">Features</a> ·
  <a href="https://github.com/aquilaelabs/aerieos-catalog">Catalog</a>
</p>

<p align="center">
  <a href="https://github.com/aquilaelabs/aerieos/actions/workflows/build-image.yml"><img src="https://github.com/aquilaelabs/aerieos/actions/workflows/build-image.yml/badge.svg" alt="build image"></a>
  <a href="https://github.com/aquilaelabs/aerieos/actions/workflows/dashboard.yml"><img src="https://github.com/aquilaelabs/aerieos/actions/workflows/dashboard.yml/badge.svg" alt="dashboard tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue.svg" alt="Apache 2.0 license"></a>
</p>

<p align="center">
  <img src="docs/screenshots/dashboard.png" alt="AerieOS's Home: what runs, what needs you, the last jobs and your spaces">
</p>

AerieOS is a home server you run from any browser, at a desk or on your
phone: pools or an array with parity, shares, snapshots, backups, media apps
and VMs, in one dashboard. Add a coding agent from the Library (Claude Code,
Codex, Copilot, Gemini or Grok) and open a space: it starts on a machine you
own, already briefed with the space's house rules, roadmap and open bugs.
Close the tab and it keeps going.

- **A server first.** Pools or an array with parity, shares, snapshots,
  backups, media apps and VMs. Nothing about AI is installed until you add
  an agent.
- **Agents on your hardware.** Every session runs on a machine you enrolled,
  in a real terminal you can open from anywhere, not in someone else's cloud.
- **Every project in one place.** Each space has its roadmap, bug tracker, git,
  tests, containers, VMs and wiki, shared by you and every agent that works there.
- **You decide what agents may do.** Pushing, releasing, running containers:
  each is a dial set to allowed, asked of you on your phone, or refused. Agents
  never hold your git tokens.

<p align="center">
  <img src="docs/screenshots/notebook.png" width="64%" alt="A space's page, on its roadmap">
  <img src="docs/screenshots/phone-terminal.png" width="22%" alt="An agent's terminal on a phone">
</p>

## Try it

> [!WARNING]
> AerieOS is early software, and its agents edit, commit and push code. Try it
> on repositories made for testing, and check that the projects you use it on
> allow AI coding tools.

**As a container** on any host with Docker, the fastest way in:

<details>
<summary>The compose file</summary>

```yaml
services:
  aerie-workshop:
    image: ghcr.io/aquilaelabs/aerieos:dev   # no stable release yet
    container_name: Aerie-Workshop
    hostname: aerie-workshop
    restart: unless-stopped
    stdin_open: true
    tty: true
    ulimits:
      memlock: -1         # the dashboard keeps the keys it holds out of swap
      core: 0
    environment:
      PUID: 1000          # the owner of the folders below (id -u)
      PGID: 1000          # (id -g)
      TZ: Etc/UTC
      DASHBOARD_PORT: 7680
    volumes:
      - /srv/projects:/workspace          # your spaces: one folder each
      - /srv/aerieos/sdk:/sdk             # the controller's own toolchains
      - /srv/aerieos/home:/home/builder   # each account's home
      - /srv/aerieos/config:/config       # accounts, settings, notebooks, logs
      - runner-tokens:/config/runner-tokens
    ports:
      - "7680:7680"
    logging:
      driver: json-file
      options: {max-size: "20m", max-file: "3"}

volumes:
  runner-tokens:
```

</details>

```bash
mkdir -p /srv/projects /srv/aerieos/{home,config,sdk} && chown -R 1000:1000 /srv/projects /srv/aerieos
docker compose up -d     # with the compose file above saved as docker-compose.yml
```

**On a Linux machine of its own**, as the controller and its own node:

```bash
git clone https://github.com/aquilaelabs/aerieos.git && cd aerieos
sudo bash nodes/install-controller.sh --install
```

**As its own OS**, from a USB stick or installed on a disk, which is erased:
experimental, see [the image](docs/image.md).

Then open `http://YOUR-SERVER:7680` and make the owner account. The page is
open for 15 minutes after AerieOS starts, so nobody else on your network can
claim it first. The dashboard walks you through
the rest: your first node and your first space. No coding agent comes with
AerieOS: install one from the Library whenever you want one.
Every option is in [the install guide](docs/install.md).

## Build on it

What the Library offers is made of entries anyone can write: a tool pack, a
coding agent or a Docker app.

- [Write a tool pack](docs/tool-packs.md) and try it on your own install: the
  Library's **Add your own** reads it and shows what it would fetch and run
- [Submit it to the catalog](docs/submitting.md), with a worked example of each kind
- [The vetted catalog](https://github.com/aquilaelabs/aerieos-catalog): every entry pinned and signed

## Learn more

- [Everything it does](docs/features.md), one area at a time
- [Start here](docs/start-here.md), for someone given an account
- [How it works](docs/how-it-works.md), and [the rest of the docs](docs/README.md)
- [Data and privacy](docs/privacy.md): nothing is sent to us
- [Found a vulnerability?](SECURITY.md) Report it privately, on GitHub

[Apache License 2.0](LICENSE). Copyright 2026 aquilaeLabs; see [NOTICE](NOTICE).
