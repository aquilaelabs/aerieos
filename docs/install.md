# Installing AerieOS

The Unraid-specific detail for every step lives in
**[unraid.md](unraid.md)**; this is the complete checklist with the
decisions you need to make.

The image, `ghcr.io/aquilaelabs/aerieos`, is public: pulling it needs no
login.

AerieOS comes in four editions, one controller in four shapes. This
checklist is **Aerie Workshop**, the container edition, on any host with
Docker. The **bare-metal install** puts the same controller on a Linux machine
of its own, which is also its own node ([Bare metal](#bare-metal)). **AerieOS**
is that install as an appliance, and the
**USB edition** runs it from a stick ([image.md](image.md)); those two are
new in 0.9 and experimental. A controller moves between any of them
([Moving a controller](#moving-a-controller)).

### 0. Know the credentials (they are NOT interchangeable)

Separate credentials for separate jobs: a **runner token** for the nodes' CI
runners, and **git SSH keys** or a per-space token for your spaces.
Which of them your setup needs, what each is exactly, and the three things
that trip people up are in
[unraid.md, shared step 1](unraid.md#shared-step-1-credentials); decide
there before going on.

### 1. Create the state directories

```bash
mkdir -p /mnt/user/appdata/Aerie-Workshop/{home,config/startup.d}
chown -R 99:100 /mnt/user/appdata/Aerie-Workshop
```

| Dir | Holds |
|---|---|
| `home/` | each account's home on the controller (shell history, npm globals, which agent logins each node reported for it); survives image updates |
| `config/` | your custom startup hooks (`config/startup.d/*.sh`; each waits for an administrator's approval under Controller settings, Startup hooks) + persistent logs (`config/logs/`) |

Keep `home/` on a cache/SSD-backed share: it does heavy small-file IO.
(Logs can be relocated to the array; see step 5.)

### 2. Create the secrets folder (recommended)

Root-owned, so its contents are **never readable by sessions**:

```bash
mkdir -p /mnt/user/system/aerie-workshop/secrets/ssh

cp /path/to/git-key /mnt/user/system/aerie-workshop/secrets/ssh/id_ed25519

# any publishing token a controller shell should use: any *.env file here
# is loaded the same way, as NAME=value lines read as words and never run.
# The install key is made here by the first start.
cat > /mnt/user/system/aerie-workshop/secrets/aerie.env <<'EOF'
NPM_TOKEN=npm_xxxxxxxxxxxxxxxx
EOF

chown -R root:root /mnt/user/system/aerie-workshop/secrets
chmod -R go-rwx    /mnt/user/system/aerie-workshop/secrets
```

The install key seals the settings' tokens, the signing keys and the git
credentials at rest. The first start makes it in this folder; save a copy
from **Controller, Keys** ([reference.md, The install key](reference.md#the-install-key)).
What this buys you: SSH keys are served by a root-owned `ssh-agent`
(sessions can push with them, never read them), a token in a `*.env` file
here never enters a session's environment, and all logs are redacted of
token patterns *and* the literal secret values. A node's runner token is
not a file here: it is typed on the CI runner page (under Machines) and kept
root-only by the controller. Details and threat model: [docs/unraid.md, Shielding
secrets](unraid.md#shielding-secrets-pat--ssh-keys-from-sessions).

Skippable: a space's settings can make an SSH deploy key for it or hold
its git access token instead, one space at a time. Or, if you don't care
about shielding, put keys in `home/.ssh/`; everything works, a session can
just see them.

### 3. Install the container

**Docker template (recommended)**: get
[`platforms/unraid/aerie-workshop.xml`](../platforms/unraid/aerie-workshop.xml) into
`/boot/config/plugins/dockerMan/templates-user/`, then **Docker → Add
Container →** pick *Aerie-Workshop*. From the host's terminal that is one
`curl` of the raw file, in [docs/unraid.md](unraid.md#install).

**Compose Manager**: copy `docker-compose.yml` + `.env.example`→`.env` into
a compose stack. Same container either way; don't run both.

### 4. Fill in the fields

Required / usually touched:

| Field | Set it to |
|---|---|
| Spaces folder | One mapping for all of them: `/mnt/user/projects` → `/workspace`. Every folder inside it is a space |
| State paths | Pre-wired to `/mnt/user/appdata/Aerie-Workshop/{home,config}` |
| **Secrets directory** | The folder from step 2: the field comes filled with `/mnt/user/system/aerie-workshop/secrets` |

Everything else has sane defaults: full reference in [reference.md](reference.md#configuration-reference).

### 5. Optional features

| Want | Do |
|---|---|
| Android emulator, builds, CI | Enroll a node from the dashboard's Nodes page. This container compiles nothing and renders nothing: the toolchains, the card and `/dev/kvm` are that machine's |
| Web dashboard | Always on (it is the controller). Map port 7680 and open it: the first page is the setup, see step 6 and [the dashboard](dashboard.md) |
| Logs on the array | Set the **Logs directory** path field (template) / uncomment the `/logs` volume (compose) |
| Static analysis reports | Point the **Scanner reports** path at your scanner's output dir: read-only; see [Static analysis reports](building.md#static-analysis-reports) |
| Docker builds (CI jobs, a space's containers) | On a node, never in this container: a node's own Docker, or the Docker sandbox VM ([sandbox-vm.md](sandbox-vm.md)). The template has no Docker socket field |
| Extra tools | the Library, per node; the controller carries what it needs in the image |
| Virtual machines | **VM host** in a node's Features section on the Nodes page (or ticked on Enroll node), on a machine with `/dev/kvm`; then the VMs page, see [vms.md](vms.md) |
| A box on the internet that only serves | Enroll it hosting-only and tick the hosting firewall: it takes in 80 and 443 alone, and its page's **Lock down** stops and revokes it in one press |

### 6. First boot

```bash
docker logs -f Aerie-Workshop          # banner → hooks → ready
docker exec -it Aerie-Workshop aerie doctor
```

Then open the dashboard. The first page makes the owner account. It is open
for 15 minutes after AerieOS starts, so somebody else on the network cannot
claim the controller before you do; past that, restart AerieOS to open it
again. The setup
page after it asks for one thing, in a card with its own button: your first
node (**Enroll node** for a machine you already have, **New VM**
for a new VM). It cannot be skipped: nothing runs without one, so **Finish**
opens only once one is enrolled and answering, and it has to be one that
runs sessions, not a hosting-only one. Everything else is done from the
dashboard afterwards: your name and email on your Profile, a coding agent
from the Library (none comes with AerieOS: you add the ones you use, and
each installs on a node), and a first space from the Spaces page. Storage
and the idle timeout are not asked; their defaults are under Controller
settings. After Finish, each page
gives a short tour the first time an account opens it; **Skip tour** with its
box skips them all, and About or your Profile brings them back.

Every `aerie doctor` line should be `[ok]` or an expected `[skip]`. On the
controller it verifies: the workspace and home are writable, git is new
enough, each account has a commit identity, GitHub is reachable, a node can
take a session, the **Docker daemon** on each node that has one
actually answers, a passed-through GPU's **graphics stack** is usable (not
only CUDA), each stored **runner token** is still accepted by its host, and
**SSH auth against GitHub** works (agent key or file key). The coding agents
(each one installed, and which account each is signed in as) are checked
on a node, where sessions run.

No coding agent comes with AerieOS: an administrator installs the ones
wanted from the Library's coding agents, on the nodes where sessions run.
Each person signs in to the agent they use on each node they work on,
from that agent's row of the Installed page
(under Machines): **Sign in**, which a space's **Start agent** offers the
first time. The flow runs on that node, the machine the agent is installed
on: Claude's code is pasted back in the section, and ChatGPT's and
Copilot's device codes are entered at OpenAI or GitHub. Each node keeps the
login it alone refreshes; the controller holds no credential, only which
account each node reported for you.

**CI runs on a node, not in this container.** Take the node the setup
enrolled, or enroll another (**Enroll node** on the Nodes page gives the
command to run on the machine; [nodes.md](nodes.md) walks it), open the CI runner page (under Machines) with that node picked, add a runner
for your git host and press **Install runner** on it. It registers under the node's own name,
which is the label a workflow uses:

```yaml
jobs:
  build:
    runs-on: [self-hosted, bb-sandbox]
```

**Every label in `runs-on` must be one some runner carries.** A job asking for
a label nothing has sits in *Waiting for a runner* forever while the runners
show *Idle*: the job is simply not addressed to any of them, and neither
screen mentions the other. `aerie ci-labels` lists every label the registry
knows, `aerie lint` refuses a `runs-on` naming one that nothing carries, and
stale **Offline** runners carrying a label a job wants are worth deleting for
the same reason; they make a job look routable when nothing will pick it up.

### 7. Daily use and updating

A session is opened from the dashboard, with **Start agent** on the
space's card or page, and runs on that space's node. There is no
`claude`, `codex` or `copilot` in this container to exec into.

```bash
docker exec -it Aerie-Workshop aerie shell                        # shell as builder
docker exec -it Aerie-Workshop aerie status                       # what this box is
```

**Adding a space**: **New space** on the Spaces page makes one, as a
fresh repository, a clone of one on a git host, or from an archive you already
have. Only AerieOS makes a space: a folder made by hand on the spaces
share is not listed. A space with a problem says so on its card: no git
repository or the wrong ownership in red.

**The apps for your machines**: the Android app is a card on the
**Library**, under Build, in its For you section, with Download, fetched
by the controller from its own release and kept current there. The devices signed in as you are the last
section of your **Profile**, under You, each with Disconnect. Which are offered is the **Apps** section of
the Controller settings page, or `/config/seed.json` before the first start
([reference.md](reference.md#the-seed-file)).

**Updating**: `:dev` is the newest dev build; once there is a stable release, `:latest` is the newest of those, moved when its owner
publishes it ([versions.md](versions.md#drafts)); `:main` follows each push to
`main` that touches the image's inputs (Dockerfile, `scripts/`, `config/`) and
a weekly freshness rebuild. The host's app page's *Check for Updates* flips the
container to **update ready**, so click it. Builds seed their layer cache from
`:main`, so a scripts-only change is a small pull; the Monday rebuild is
uncached on purpose and is always the big one. *Run workflow* takes a **Rebuild every layer** box
for the same effect on demand: leave it off and a manual run is a cheap retry,
tick it to force a fresh pull of everything. To upgrade between releases, and roll
back, see [Upgrading](#upgrading). Compose: `docker compose pull && docker compose up -d`.

## Upgrading

**`:dev` for now.** AerieOS has no stable release yet, so `:dev` is the tag
there is: every dev build and release as it is published, so an install on it
takes builds that may not come up ([versions.md](versions.md#two-channels)).
Once there is a stable release, `:latest` moves to each one as it is published,
and each publishes its own image, `ghcr.io/aquilaelabs/aerieos:X.Y.Z`, and `:X.Y`
for the newest of that line; pin one of those in your compose file or template
and move it on when you choose to upgrade.

**What is supported:**

- From any release to any later release, in one step, from
  `0.9.0-dev.6645` on.
- **Nothing from before `0.9.0-dev.6645`.** No release updates from one of
  those: install fresh, with a new `/config`, and add your spaces again from
  their repositories. A controller started on such a `/config` does not
  start, and says so on its port.
- **No downgrades.** Going back is restoring the backup the upgrade made,
  below, with the older image. A node that holds the release key takes no
  older agent than it runs, so going back across an agent's window holds
  it until `sudo aerieos-agent older on` at its console
  ([versions.md](versions.md#what-a-release-upgrades-from)).

**What the controller does for you.** `/config` carries the version of its
state. On start, a controller moves older state forward, one numbered step
at a time, after copying `/config` to `/config/backups/before-VERSION` (the
last three are kept). It refuses to start on state older than it can move
forward, and it refuses state from
a newer release rather than reading what it does not understand. A step
that fails is undone: `/config` is put back from that copy, the dashboard
does not start, and the release you came from starts on `/config` as it
left it ([machines.md](machines.md#upgrades-and-config) has the whole of
it).

**A start that is refused is said in the browser.** The container stays up
and answers on the dashboard's port with one plain page: the sentence
saying why this image does not start on this `/config`, and the way back.
The same sentence is in `docker logs`. Nothing in `/config` was changed.
Once `/config` is one the image starts on, the page ends and the container
restarts into the dashboard (start it yourself where it has no restart
policy).

**Nodes and apps follow.** After the controller, update each node's agent
from its page when the dashboard asks; a node on an agent from before a
breaking change is held until it is updated, and says so. The Android app
tells you when it and the controller are too far apart.

**Read the release notes first.** A release that needs anything from you
(a setting that moved, a node to update) says so in its notes, on a line
that begins **Upgrading**. Nothing is marked deprecated a release ahead of
its removal: the next release is a clean break, which takes out what
earlier builds kept for the ones before them, and its notes' Upgrading line
says what that asks of you.

**Rolling back.** Stop the container, put the image back to the release you
came from, and put the copy back with the command that does the swap, run
from that older image while the container is stopped:

```bash
docker compose run --rm --no-deps --entrypoint python3 aerie-workshop \
    /opt/aerieos/scripts/dashboard/stateversion.py back
```

Then start the container. Where the older image is already up and serving
its page that it does not start, the same thing is `docker exec
Aerie-Workshop python3 /opt/aerieos/scripts/dashboard/stateversion.py back`,
and the dashboard follows by itself. Without compose it is the same command under
`docker run --rm --entrypoint python3` with your `/config` mounted as the
container has it. It picks the copy
that holds the state the older image reads, moves what `/config` holds now
into `/config/backups/rolled-back-TIME` (nothing is deleted), and puts the
copy's files in its place. It refuses while a controller runs on that
`/config`.

Do not copy `/config/backups/before-VERSION` over `/config` by hand, and do
not empty `/config` first. A copy holds the records, the database, the
signing keys, the git credentials and the wikis. It does not hold the
install key (`/config/.install-key`, where you mount no `/secrets` folder),
the logs, the snapshots or the earlier copies: the key opens every sealed
secret the copy holds, so it is never written into a copy, and a `/config`
replaced by one has secrets nothing can open. The command leaves all of
those where they are.

## Bare metal

The same controller can be installed on a Linux machine of its own, without
the container: the same dashboard, state, `aerie` and updates, laid out under
`/opt/aerieos` the way the image lays it out, run by the machine's own
service manager (systemd, OpenRC or runit) with an env file in place of
compose's. It is for a machine that is only AerieOS, a small server or
a NAS, and it can use that machine as one of its own nodes, so one box runs
the dashboard and the builds and sessions with it.

**What it runs on.** Every system Enroll node offers for a node is one a
controller installs on, with the same `dev` tag for the ones not walked yet
(the installer is built on the node provisioner, and runs its pre-flight).
It needs Python 3.12 or newer; on a RHEL 9 rebuild it installs `python3.12`
beside the system's 3.9.

**Install**, from a checkout or an unpacked release, as root:

```bash
git clone https://github.com/aquilaelabs/aerieos.git && cd aerieos
sudo bash nodes/install-controller.sh --check        # changes nothing
sudo bash nodes/install-controller.sh --install
```

It installs the packages the image carries (`config/controller-packages.tsv`,
one list for both), makes an account for the controller (`aerieos`, no
password, no sudo but the image's two root helpers), lays the release out,
writes `/etc/aerieos-controller/controller.env` (yours to edit; every
setting is in [reference.md](reference.md#a-controller-installed-bare-metal-its-env-file)),
starts `aerieos-controller`, and then makes this machine a node of
itself. Open `http://ADDRESS:7680` and make the owner account, as on a
container install (the page is open for 15 minutes after a start, as there). The setup page's first step is then **This machine**,
the node the installer set up, with where it stands, and Finish waits for
it to answer rather than for a node you enroll; Enroll another machine is
there for more, and none is needed. `sudo aerie ...` is the container's `docker exec -it
Aerie-Workshop aerie ...`.

Options worth knowing: `--workspace PATH` (the spaces folder, by default
`/srv/aerieos/projects`), `--port N`, `--no-node` (the controller alone),
`--docker` (the controller's account in the docker group, the bare-metal
form of mounting the docker socket into the container: containers can then
run on this machine's daemon from the controller; docker is root here).
Give the machine a fixed address: its own node reaches the controller at
it.

**Its own node, and the wall.** The node half is `provision-linux.sh` run
as it is, with `--beside-controller`: a job account (`bb`) and a session
account (`builder`), neither of which can read the controller's state, env
file or secrets, reach its loopback ports or use docker. A session there is
covered from all of it and runs in a network of its own, and none starts
when any of that does not hold: the Doctor and the node's row say why. The
node builds and runs sessions and its containers; a session's build there
waits for a person, since docker is root on the machine that holds the
controller and its job account stays out of the docker group. The reasons and the threat model are in
[decisions.md](decisions.md#a-controller-installed-bare-metal-and-its-own-node).

**Updating** is the image pull's equivalent:

```bash
sudo bash /opt/aerieos/nodes/install-controller.sh --update                 # the newest release
sudo bash /opt/aerieos/nodes/install-controller.sh --update --release vX.Y.Z   # a release named by its tag
```

An update fetches the release's controller bundle
(`aerieos-controller-X.Y.Z.tar.gz`, published by the release workflow
with its sha256 beside it and a build attestation), checks the archive
against the sha256, where `gh` is installed against the attestation (held
to the release workflow on a version's tag), and against the release's
signed list of its files: `SHA256SUMS`, whose signature must verify
against the install's own `config/release-signers`, in `aerieos-dev` or
`aerieos-release` for a pre-release and in `aerieos-release` alone for a
stable release, which so waits for its key holder's signature
([image.md](image.md), The release keys). A release with no bundle or no
signed list, every one made before releases were signed among them, is
not taken, and the reason is said. It then asks its own state check whether it would start on this
install's state (and changes nothing when it would not), lays it out beside
the one in use, switches to it and restarts; the release before is kept.
A new release that does not answer on its port within two minutes is
gone back from by itself, the state copy put back, so the machine is never
left on a build that does not come up. The controller moves the state
forward as it does in the container, with the same copy first. There is
no going back by hand: a release moves forward only, and the
[Upgrading](#upgrading) policy is the same.

The page does the same without a shell: a newer release is a line on the
bell and the **Updates** section on This controller says which
release this install runs and which is newest (checked weekly unless
Update checks says otherwise, **Check for updates** sooner); **Update** runs the installer through this machine's own
node, whose root agent is the only account that runs it, and the page comes
back on the new release.

**Taking it away.** `--remove` stops the controller and takes away its
release, service, `aerie` and wall, and this machine's node; the state, the
env file, the secrets, the account and the spaces stay, and `--install`
puts it back on them. `--remove --purge` takes all but the spaces.

**The appliance image.** A machine that is only AerieOS can run the
installed edition from the appliance image instead: Debian pinned to a
snapshot with the controller staged in, a read-only root in two slots so an
update is a whole image and a bad one falls back, and the machine its own
node at its first boot. Each release carries it as a USB stick's image, which a machine runs
from, and as an ISO, which installs it onto a disk of the machine from a page on the machine's
own screen and is what a machine already running it updates from; [image.md](image.md) says
what it is, how the stick is written, how the ISO installs and how it is built.

## Checking a download yourself

Every file a release carries is in its `SHA256SUMS`, and that list is signed
by a key `config/release-signers` names: `aerieos-dev` for a pre-release
(vX.Y.Z-dev.N and the like), `aerieos-release` alone for a stable one.
Anybody can check a file with nothing but OpenSSH and the release's page:

```bash
TAG=v0.9.0-dev.6665                       # the release you downloaded from
REL=https://github.com/aquilaelabs/aerieos/releases/download/$TAG
curl -fLO "$REL/SHA256SUMS" -fLO "$REL/SHA256SUMS.sig"
curl -fL "https://raw.githubusercontent.com/aquilaelabs/aerieos/$TAG/config/release-signers" -o release-signers
ssh-keygen -lf <(grep -v '^#' release-signers | cut -d' ' -f3-4)   # compare with aerieos.org's
ssh-keygen -Y verify -f release-signers -I aerieos-dev -n aerieos-dev -s SHA256SUMS.sig < SHA256SUMS
sha256sum --ignore-missing -c SHA256SUMS  # each file you have, against the signed list
```

For a stable release, `-I aerieos-release -n aerieos-release` in place of
the two `aerieos-dev`. The keys' fingerprints are also printed on
aerieos.org, so the signers file is not taken on the repository's word
alone.

The container image is named by its digest in the release's own
`aerieos-image-X.Y.Z.digest`, a file the signed list holds, so the image a
release ships is the one with that digest, whatever a tag on the registry
says now:

```bash
curl -fLO "$REL/aerieos-image-${TAG#v}.digest" && sha256sum --ignore-missing -c SHA256SUMS
docker pull "$(cat aerieos-image-${TAG#v}.digest)"   # by digest, never by tag
```

The container edition makes this check itself once a day: it reads its own
version's signed list, and where the registry serves another image under
that version's tag than the list names, the bell says so.

The image is also signed keylessly with cosign by the tag's own build, and
the signature is in the public transparency log, so with
[cosign](https://docs.sigstore.dev/cosign/system_config/installation/):

```bash
cosign verify "$(cat aerieos-image-${TAG#v}.digest)" \
  --certificate-identity "https://github.com/aquilaelabs/aerieos/.github/workflows/build-image.yml@refs/tags/$TAG" \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

The controller bundle, the OS image, the stick and the USB Maker also
carry a build attestation, which says which workflow built them from which
commit; with the GitHub CLI:

```bash
gh attestation verify aerieos-controller-0.9.0-dev.6665.tar.gz --repo aquilaelabs/aerieos \
  --signer-workflow aquilaelabs/aerieos/.github/workflows/build-image.yml --source-ref "refs/tags/$TAG"
```

The USB Maker's is `.github/workflows/companion-app.yml`'s. Each was built on
GitHub's hosted runners; an attestation from any other workflow or ref is
not a release's.

## Building locally instead of pulling

```bash
git clone https://github.com/aquilaelabs/aerieos.git && cd aerieos
cp .env.example .env && nano .env
docker compose build && docker compose up -d
```

## Moving a controller

A controller moves to another home without losing its nodes: from a container to another container on another host, from a
container to a machine of its own, and back.

1. On the old controller, Controller settings, **Move this controller**:
   name the new home's address (where its page will be reached), tick what
   the bundle carries beyond the state and the deploy key (each store kept
   outside the state, with its size; the repositories, unless the new home
   reaches the same folder, a share both mount or the disks the new machine
   adopts, where the Nodes page names it as the spaces folder (see
   [image.md](image.md)); the install key, when the new home should not ask
   for it), and press **Prepare to move**. That arms the move: it
   shows the **move token** once (write it down) and from its next hello
   every node hears the new address and a challenge of its own, which it
   keeps. A node knocks there once the old controller goes quiet, so the new
   address must be one each node reaches. A node enrolled at the public
   hostname of **Reach from outside** (the home tunnel, on the Network
   page) is told that hostname instead and keeps it: the tunnel's settings
   move with the state, so once the new home has landed and holds the
   install key, the hostname reaches it there. Any other node that dials in
   from outside the local network cannot reach a local address, and the
   section names it while the move is armed: prepare the move with an
   address it reaches, or enroll it again at the public hostname first. The move stays armed until it lands or you press **Forget it**,
   so a controller can be prepared days ahead, and the section says how
   many nodes have heard it.
2. Install the new home (the image, an AerieOS stick or disk, or bare metal)
   and open its page, within 15 minutes of its start: past that the first
   page takes nothing until the new home is restarted. It asks whether you are moving a controller here: say yes
   and give the move token, with no account to make, and the next page, **Moving here**, walks through
   what the move takes, in order and on that page: on a stick its disks and where
   the spaces go, then the bundle, or the old controller's address while it
   still runs (the new home pulls the bundle from it, packed at that moment,
   under a proof derived from the token that is good once and for five
   minutes by the old controller's clock, so the two clocks have to agree to
   within that; the old controller says in turn which pack it handed over,
   so an older pack of the same move cannot stand in for it, and one on a
   build from before that is updated first). The token given on the first page
   is kept for the landing, sealed, so it is not asked for again; where the
   old controller ran on the same machine the step asks for the bundle alone.
   Until the move lands, signing in from
   another browser is the name `setup` with the move token; that account goes
   when it lands. Anywhere but a stick, the first page also lands it at once with no
   account. If the old controller ran on the same machine it is off by then, so
   have the bundle with you before you shut it down. An old home that is already off is moved from
   a bundle instead: **Download the bundle** on the old controller (packed
   fresh each time it is pressed, with what was ticked) and give the file
   with the token. Either way the bundle is held to the version gate (a
   move never lands on a build older than the state it carries: write the
   stick again from that release or newer, or update the new home first), its
   state put in place of the fresh one (which is moved aside, not deleted),
   and the dashboard restarts on it. The landing's confirmation says when the
   bundle was packed: what changed on the old controller after that does not
   come, so download it last, right before you shut the old one down. What it
   could not bring is said when it lands: a space whose folder is not here,
   and the old install's key when it was not ticked. The old controller's own
   startup hooks land set aside, as `startup.d.carried` in the config folder,
   and run again only once you have read them and put them back in
   `startup.d` by hand. The state's own copies
   (those taken before each update, and a stick's configuration copies) never
   travel. Sign in with an
   account it had. A move lands only while the new home is first being set
   up, before its Finish: it replaces what is there, and is never merged into
   a controller already in use. On a stick, the accounts it made from the old
   system's share users (with their SMB passwords) stay accounts after the
   landing, so the shares already served to them keep their people; one whose
   name the moved controller already has is that controller's account, and
   the landing says which. A bundle changed after it was made (its kind, where
   it came from, its versions) is refused before anything here changes. On a
   machine of its own the secrets folder is root's, which the dashboard's
   account can neither read nor write: AerieOS's root helper
   (`scripts/secrets-carry`) packs its `*.env` files and `ssh/` keys into the
   bundle there, and on a new home of that kind places them, saying what it
   placed. What it places is held to plain words, since the controller's
   start reads those files as root: a line is kept only as a secret the start
   knows by name with a value that has no shell in it, and anything else is
   left out and named, for you to copy by hand. A file already there of the
   same name is kept beside the new one. The controller reads them at its
   next start. **Download a backup**, beside Prepare to
   move, packs the same bundle under a token of its own without arming a
   move: no node hears of it and the controller it came from is never told
   when it lands. Neither the token nor the file expires, and the token is
   shown once, so record it; whoever holds both holds the controller's data.
   It lands the way a move does, on a new controller's first setup, and the
   nodes still there follow by the line its Nodes page gives each.
3. The landing is told both ways, each under the move key and never the
   token: the new controller tells the old one, and the old one asks the
   new address while it waits, so whichever is up learns it. The old
   controller then marks itself moved (or press **Mark as moved**, or just
   stop it): from then on it is read-only, saying where it went, and tells
   each node that comes to it that it moved, with that node's challenge in
   the same answer and the key the new home answers under (its own, which
   went with the state), so a node that was off while the move was armed
   hears it then and knocks under that key. **If the new home fails before you trust it:** the old
   controller is read-only but still serves, so nothing of yours is gone,
   and **Download the bundle** still works there; land that bundle on a fresh
   install (or the same machine installed again) and the move finishes
   there instead. The old controller stays marked moved: a controller never
   goes back to taking changes once its state has gone on, so the way back
   is a new home, not the old one.
4. Each node whose controller goes quiet, or is told so, knocks on the new
   address with its own credential, checks the answer against the challenge
   it holds (only a holder of the move key gives it), takes the new address
   and TLS pin, and goes on; its containers kept running and its synced
   copies kept meanwhile. The new controller's Nodes page lists the nodes
   not yet here since the move, each with one line to run on it as root
   (`aerieos-agent follow ADDRESS CHALLENGE`, the address its public
   hostname for a node enrolled at one) for a node that outlived
   the old controller and so was never told: it knocks there at once, and
   nothing is enrolled again (the node keeps its id, its token, its
   containers and its synced copies). The list empties as each says hello.
5. A bare-metal source's own machine is not a node of the new home (its
   row is retired there). A bare-metal destination keeps the node its own
   machine already is: AerieOS enrolls it at the first boot, and the
   landing carries that node and its credential into the moved state, so
   its agent goes on without enrolling again, and the spaces that ran on
   the source's own machine run on this one; a stick's prepared plan of
   disks to adopt is kept the same way. A bare-metal install whose machine
   is not a node yet enrolls it afresh with the installer. A same-address move (the new home takes over
   the old hostname) needs no knock: the certificate travels in the
   bundle's secrets, so the pin holds.

What the two controllers say to each other travels over TLS that neither
verifies (neither knows the other's certificate): each message is an HMAC
under the move key over what it is for, which a listener can neither forge
nor reuse for anything else, and the bundle is sealed under the key the
token derives.

