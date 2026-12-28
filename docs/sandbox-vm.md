# The sandbox VM

A machine whose job is to be worked on: sessions run there, builds and tests
run there, and a space's containers are built, started and thrown away there,
so that none of it reaches the machine that holds your record or the real
containers beside it. Most nodes are one of these. A separate physical
machine does as well as a virtual one: nothing below is about virtualization
except the section on making the VM.

The Nodes page is where a node is made, enrolled and run from, and
[machines.md](machines.md#the-nodes-page) walks that page. This doc is the
part before and beneath it: why the machine is a separate one, how to make
it, what the provisioner puts on it and how to change that later.

## Why a separate machine

A container runtime is root on the machine it runs on. Anyone who may start a
container there may bind-mount that machine's disk into it, and a session
that builds and runs a space's app has to be able to start containers. So the
daemon a session's work reaches belongs on a machine with nothing on it worth
protecting and no route to the containers you care about. Sharing a Docker
network with the real containers, or filtering the daemon's socket, narrows
that reach without closing it; a separate daemon on a separate machine closes
it.

What the machine holds follows from that:

- **A synced copy of each space it works on**, at `/workspace`, kept in step
  with the controller's over the agent's own connection. Nothing mounts the
  controller's disk on a node, and the provisioner and `bb-sandbox` both
  refuse a mount at `/workspace`.
- **The stores a node keeps on its own disk**: toolchains, the caches, the
  container data of the spaces' dev instances (the appdata store,
  `/var/lib/aerieos/appdata` unless the node names another place).
- **Its own Docker**, stamped as a sandbox's (below), and the accounts the
  work runs as.

What it never holds is the record: the notebook, the accounts, the settings
and the jobs' history stay with the controller. A node that is wrecked is
provisioned again and its spaces sync back.

The controller reaches into the node in no way of its own. **The node dials
out**: every job arrives down the connection its agent opened, no Docker port
is opened, and the controller holds no key that logs in anywhere. The one
port a node listens on is 7684, the agent's screen relay, which carries
terminals and VM screens and which the node's firewall admits from the
controller's address alone.

A controller installed on bare metal can use its own machine as a node too
([install.md](install.md#bare-metal)). That is a choice about one machine and
does not change the argument: what a session can wreck there is that machine.

## Making the VM

**New VM** on the Nodes page writes the machine for whichever manager runs
it (a domain XML, a `qm create`, a `virt-install`, a `.vmx`, a PowerShell
script), with a uuid and a MAC address in the range that manager accepts, and
the steps from the manager's own "new VM" to an enrolled node. What it writes
is the same machine everywhere:

| | | why |
|---|---|---|
| memory | 16 GiB | a build, a test run and an emulator at once |
| cores | 6 | |
| disk | 200 GiB, sparse | it costs what is written to it; the image store and the toolchains grow |
| network | bridged, virtio | the controller must reach port 7684 on it, or it runs jobs and no session, and its row says so; and you will open its containers' pages from your own machine |
| installer | the distribution's server ISO | no desktop |

Use a disk format that takes snapshots (qcow2 where the manager is QEMU's):
a snapshot is worth a great deal on a machine whose purpose is being wrecked
and reset. A network that isolates the guest from the host's own address
(macvtap, on a controller running on that same host) leaves sessions and
terminals unable to open; bridge it.

### Installing the system

Install **Ubuntu Server 26.04 LTS** or **Debian 13**, headless. Those two are
what the provisioner has been run on most; the next section covers the rest.
Take the installer's defaults except these:

- **Storage: use the whole disk, without LVM.** Guided LVM tends to leave
  much of the volume group unallocated, so a large disk becomes a small root
  and you find out when Docker fills it. Check the root filesystem's size on
  the summary screen. No encryption: it wants a passphrase at every boot.
- **Do not pick Docker from the installer's own list** (Ubuntu's featured
  snaps). The provisioner installs Docker from Docker's repository, and two
  Dockers argue.
- **Pin the address**: static, or reserved on the router against the VM's
  MAC. Every page of a container you open points at it.
- **Do not name your own account `bb` or `builder`.** The provisioner makes
  both fresh and refuses a name that is already taken.

OpenSSH is yours to install or not. Nothing AerieOS does uses it.

## Enrolling it

**Enroll node** on the Nodes page asks the machine's name and its system and
answers with one script, the provisioner whole with a one-time token inside
(good for a day). Run it on the machine as root. It installs Docker, installs
the agent, enrolls, and leaves the agent running as a service; from then on
the node appears on the Nodes page and takes work.

**It checks the machine before it touches it.** The first thing a run prints
is a pre-flight: the family it read from `/etc/os-release`, whether that
family's package manager is there, whether this is an ordinary installed
system and not an image-based one, a writable root, an init it can hand a
service to, the architecture, cgroups, overlay, `/dev/kvm`, free space, and
whether Docker's repository and the controller answer. A FAIL stops the run
with nothing changed; a WARN is repeated at the end.
`sudo bash provision-linux.sh --check` runs only that, for asking whether it
will work on a machine you are not sure about.

It is safe to run again: every step checks before it acts, and a run without
a token leaves an existing enrollment alone.

### Other distributions

The provisioner reads `/etc/os-release` and takes the machine's own tools
from there. A derivative lands with its parent through `ID_LIKE`.

| family | members | packages | Docker from | init |
|---|---|---|---|---|
| Debian | Ubuntu, Debian, Mint, Pop!_OS, Kali, Raspberry Pi OS | apt | Docker's repository | systemd |
| RHEL | Rocky, AlmaLinux, CentOS Stream, Fedora, RHEL | dnf | Docker's repository | systemd |
| Arch | Arch, Manjaro, EndeavourOS, CachyOS | pacman | the distribution | systemd |
| SUSE | openSUSE Leap, Tumbleweed | zypper | the distribution | systemd |
| Alpine | | apk | the distribution | OpenRC |
| Void | | xbps | the distribution | runit |
| Gentoo | | emerge | the distribution | OpenRC or systemd |

Debian's, RHEL's, Arch's and SUSE's families need nothing more: each has
been run for real, end to end, on a machine of its own. The other three
(Alpine, Void and Gentoo) have been written against their documented
commands and never run, so the script asks for `--dev` before it goes ahead
on one, and says at the end what it could not do. NixOS and Slackware are
refused with the reason.

What differs by family:

- Docker's repository can lag a new Ubuntu or Debian release. The script
  asks the repository which suites exist and falls back to the newest that
  does, saying so.
- Where **firewalld** runs, the rule for port 7684 is a rich rule there;
  everywhere else it is an nftables file applied at boot.
- **SELinux stays enforcing.** The one boolean set is `virt_use_nfs`, so a
  container may read an NFS mount.
- The agent is a service of whatever init the machine has: a systemd unit,
  an OpenRC script or a runit directory.
- A toolchain's system packages are named per family in
  `config/toolchains.json`. One with no list for this node's family says so
  on its job, with the names it has for the others.

## What the provisioner leaves on it

**Two accounts, and no administrator.**

- **`bb`** (`--user NAME` for another) runs jobs: builds, tests, compose. It
  is in the `docker` group and has no sudo.
- **`builder`** (`--session-user NAME`, or `none` for a node that runs no
  sessions) is the account a session works as. Where the machine has an
  account of that name already, it is somebody's and left alone: sessions run
  as `bbsession`. Running the script again keeps the account the node has. It
  is made with uid and gid
  99:100, in `kvm` for the emulator and in **no docker group**: the account
  that edits your source is kept away from a group that is root. A session
  reaches Docker through the controller's own verbs, held to what its space
  allows.

Being in the `docker` group is root on this machine to anyone who wants it.
That is accepted: the machine exists to be wrecked. What the split buys is
that the machine's own configuration is not one command away from a job.

Each person signs in to a coding agent on each node they work on, from that
agent's row on the Installed page with the node picked. The sign-in stays in
that account's home on that machine, and nothing copies it to another.

**The sandbox stamp.** The provisioner labels the machine's Docker daemon
`aerieos.sandbox`, and the node reports the label and the daemon's id with
its census. A dev instance is built only on a daemon that carries the label,
so a node pointed at a daemon that was not made for this turns every Docker
control off with a sentence saying why. Run the provisioner again on a
machine whose label is missing: it adds only what is missing. When the
daemon's id changes (the VM was rebuilt), the build records of the old one
are cleared, since none of those containers exist any more.

**Docker's settings.** With the label the provisioner writes the memory fence
its containers run in and a size bound for their logs (three files of 20 MB,
where no log driver or options were chosen before) into
`/etc/docker/daemon.json`, and restarts Docker once for them. On a machine
that already runs containers those stop for a few seconds: the script says
so first, and starts again any that did not come back by a restart policy of
their own. What else the file holds is left as it is, an address of yours
for published ports among it.

**`bb-sandbox`**, installed root-only, is how the machine is changed from its
own console afterwards:

```bash
sudo bb-sandbox menu                      # a menu of everything below
sudo bb-sandbox list                      # what is mounted, and from where
sudo bb-sandbox add-nfs HOST:/export/media:/media
sudo bb-sandbox add-share TAG:/media:ro   # a share the hypervisor passes in
sudo bb-sandbox readonly /media           # ...and back with: readonly /media off
sudo bb-sandbox remove /media
sudo bb-sandbox appdata /srv/appdata      # where containers keep their data
sudo bb-sandbox check                     # is every mount really there
sudo bb-sandbox gpu                       # the driver, for a card passed through
sudo bb-sandbox uninstall                 # take AerieOS off the machine
```

The Nodes page changes the same things through the same verbs: its Storage
and Network sections apply them as jobs the agent runs as root, each one in
the audit log, and `bb-sandbox list --json` is what the node's census
reports. **Lock system changes**, on the node's page, keeps them at the
console alone ([machines.md](machines.md#the-nodes-page)).

## Shares

A node needs no share to do its work. Mount one when containers there should
read or keep data that lives elsewhere: a media library, a place for appdata
on a NAS.

- `--nfs HOST:EXPORT:PATH[:ro]` on the provisioner, or `bb-sandbox add-nfs`
  later, mounts an NFS export. `EXPORT` is the path the server exports, not
  the path of the disk behind it; the wrong one fails quietly, because the
  mount is made `nofail`.
- `--share TAG:PATH[:ro]`, or `bb-sandbox add-share`, mounts a share the
  hypervisor passes in (virtiofs or 9p). Bare metal has no hypervisor to
  pass one, so use NFS there.
- Never `/workspace`. That path holds the node's synced copy of its spaces.

**Mount a share at the same path everywhere it is mounted.** A compose file's
bind-mount source is resolved by the machine that runs the container, and
Docker does not fail on a source that is missing: it makes an empty directory
and mounts that, and the app comes up with no data. Where a node's path for a
share cannot match, the path mapping under Advanced on its Nodes page says
which path there stands for which path here, and **Check** beside it says
whether each one is really there. The spaces' own trees need no pair.

## On Unraid's VM manager

`nodes/unraid-vm.xml` is the domain XML New VM fills in for Unraid. What it
sets, and why:

| | value | why |
|---|---|---|
| machine | q35, UEFI | what a current guest expects |
| memory backing | memfd, shared | so a share can be passed in with virtiofs later |
| disk | qcow2 with `discard=unmap` | sparse, snapshots, and the file shrinks again when Docker prunes images |
| network | virtio on `br0` | a bridge the controller and your own machine both reach |
| rng | virtio | a fresh guest can sit at boot waiting for entropy |
| serial | pty | `virsh console` from the host's shell when the network is what broke |
| guest agent | channel present | the provisioner installs `qemu-guest-agent`, so the manager shows the address and shuts the guest down cleanly |
| GPU | a commented `hostdev` block | filled in with the card's address to pass one through; `bb-sandbox gpu` then installs the driver in the guest |

The disk lives where the manager keeps its domains. To grow it later, resize
the image on the host (`qemu-img resize FILE +32G`), then grow the partition
and the filesystem in the guest.

A share exported to the VM over NFS is exported by its share path
(`/mnt/user/NAME`), not by a pool's path.

## What is not on it

- **The record.** No notebook, no accounts, no settings: a node is rebuilt
  without losing any.
- **A way in for the controller.** No key of the controller's logs in here,
  and none is kept anywhere.
- **Your real containers**, or a route to their daemon.
