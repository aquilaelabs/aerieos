# Submitting to the catalog

The vetted catalog is the list an install's Library offers beside what
AerieOS ships: tool packs, coding agents and Docker apps, each pinned to an
exact commit and signed by the maintainers. Anybody can submit an entry.
This page takes one from nothing to merged, for each of the three kinds.

Three things hold for every entry:

- **It is written in the catalog's framework**, the same one AerieOS's own
  toolchains and agents are written in ([tool-packs.md](tool-packs.md)). An
  entry is data: a manifest and, for a tool pack, the scripts its install
  runs. Adding one needs no release of AerieOS, and never a change to an
  entry already there.
- **It fetches the tool from its maker.** A pack's install steps download
  the program from where its authors publish it (their release page, their
  registry, their installer) and hold the download to a checksum or a
  signature where the maker gives one. A copy of somebody's program hosted
  somewhere else is not taken.
- **It names who the tool is by** (`maker`) and the terms it is under.

## What you need

- An AerieOS install to try it on, and an account there whose roles give
  **Curate** (an administrator's does).
- A git repository for the pack. A tool pack or a coding agent lives in a
  repository of your own, the `bbtool.json` at its root or in a folder; a
  Docker app is a folder of two small files, which can live in your
  repository or be proposed straight into the catalog's `packs/apps/`.
- To run the catalog's check before you open the pull request: `git`,
  Python 3 and `pip install cryptography`.

## A tool pack

A tool pack installs a tool on a node and gives sessions commands for it
(`aerie tool NAME VERB`). The whole of it is a `bbtool.json` beside the
scripts it runs:

```
hexkit/
  bbtool.json
  install.sh      unpacks the download the manifest declares
  GUIDE.md        tells a session when and how to use it
```

```json
{
  "name": "hexkit",
  "label": "Hex kit",
  "about": "Looks inside binaries: dumps, strings, headers.",
  "maker": "Hexkit Project",
  "format": 5,
  "framework": "5.2",
  "platforms": ["linux/amd64", "linux/arm64"],
  "terms": [{"label": "MIT", "url": "https://opensource.org/license/mit"}],
  "touches": {"hosts": ["github.com", "objects.githubusercontent.com"]},
  "install": {
    "fetch": [
      {"url": "https://github.com/hexkit/hexkit/releases/download/v1.4.2/hexkit-1.4.2-linux-amd64.tar.gz",
       "sha256": "3f1c0a9e5b7d2c4e6f8a1b3c5d7e9f0a2b4c6d8e0f1a3b5c7d9e1f2a4b6c8de9",
       "to": "dl/hexkit.tgz", "platform": "linux/amd64"},
      {"url": "https://github.com/hexkit/hexkit/releases/download/v1.4.2/hexkit-1.4.2-linux-arm64.tar.gz",
       "sha256": "a07b1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f904d",
       "to": "dl/hexkit.tgz", "platform": "linux/arm64"}
    ],
    "steps": [["sh", "{dir}/install.sh"]],
    "verify": ["{dir}/bin/hexkit", "--version"]
  },
  "layout": {"bin": ["bin"], "tool": "bin/hexkit"},
  "verbs": {
    "dump": {"about": "A file's bytes as hex.", "usage": "FILE",
             "run": ["{dir}/bin/hexkit", "dump", "{args}"]}
  },
  "guidance": "GUIDE.md"
}
```

The tool comes from its maker at a version you pin: each platform's file
is a row of `install.fetch`, held to the sha256 of what its address
answers. AerieOS fetches the one for the node's platform, checks it and
keeps it in the pack as `dl/hexkit.tgz` before any step runs, and the
steps then run with no network, so `install.sh` only unpacks it:

```sh
#!/bin/sh
set -eu
d="$(dirname "$0")"
mkdir -p "$d/bin" && tar -xzf "$d/dl/hexkit.tgz" -C "$d/bin" hexkit && rm "$d/dl/hexkit.tgz"
```

Every field is in [Writing one](tool-packs.md#writing-one); what a verb may
run is in [Verbs](tool-packs.md#verbs). A new version of the tool is a new
commit of your pack, and a new pin in the catalog, which the catalog takes
from your repository by itself ([After it is in](#after-it-is-in)).

**Every download is held.** A script that fetches for itself is held by
nothing AerieOS can see, and the pack's card says **open**. A manifest that
declares each file instead (`install.fetch`, pack format 5, as above: its
address, the sha256 of what the address answers or its publisher's
signature with the version it is, and where in the pack it is kept) has
each one fetched and checked, and its steps run with no network. The card of such a pack says
**pinned**. One whose pinned installer has to
download the rest from its vendor says so in one sentence
(`install.online`), and its card says **installer**, with the sentence.
The word is on the card before anybody adds the pack, and **Look** shows
it for yours. The catalog lists a pack that reads pinned or installer and
none that reads open, so aim for pinned:
[Declared downloads](tool-packs.md#declared-downloads) has each shape.

## A coding agent

A coding agent is a tool pack whose manifest also carries an `agent` block:
an adapter of data that says how AerieOS starts the agent, hands it the
briefing, holds it to the same guards as every other agent through its own
hooks, signs a person in, and finds its conversations. The agents AerieOS
ships are described the same way, in `packs/agents/` of the catalog, so
each of them is a worked example beside this one:

```json
{
  "name": "kite",
  "label": "Kite",
  "about": "Kite Labs' coding agent, as a session's agent.",
  "maker": "Kite Labs",
  "framework": "2.2",
  "platforms": ["linux/amd64", "linux/arm64"],
  "terms": [{"label": "Kite terms of service", "url": "https://kite.example/terms"}],
  "touches": {"hosts": ["downloads.kite.example"]},
  "install": {"steps": [["sh", "{dir}/install.sh"]], "verify": ["{dir}/bin/kite", "--version"]},
  "layout": {"bin": ["bin"], "tool": "bin/kite"},
  "agent": {
    "name": "Kite", "product": "Kite CLI", "provider": "Kite Labs",
    "command": "kite",
    "briefing": {"how": "flag-file", "flag": "--rules-file"},
    "hooks": {"file": ".kite/hooks/aerieos.json", "shape": "grouped", "payload": "snake",
              "events": {"pre": "PreToolUse", "prompt": "UserPromptSubmit", "stop": "Stop"},
              "tools": {"shell": ["run_command"], "edit": ["edit_file"]}},
    "env": {"KITE_DISABLE_AUTOUPDATER": "1"},
    "respawn": ["--continue"],
    "allow": {"how": "flag", "flag": "--allow", "rule": "shell({cmd}:*)"},
    "signin": {
      "login": ["kite", "login", "--device"],
      "flow": {
        "url": "https://auth.kite.example/device",
        "code_after": "enter this code",
        "ends": "exit",
        "kept": ".kite/auth.json",
        "logout": ["kite", "logout"],
        "who": {"email": ["account", "email"], "plan": ["account", "plan"]}
      }
    },
    "transcripts": {"dir": ".kite/sessions", "file": "{session}/log.jsonl", "session_key": "session_id"},
    "models": ["kite-1", "kite-1-mini"], "model_flag": "--model"
  }
}
```

What each part means, and what an agent needs to be taken at all:

- **The guards are not optional.** `hooks.events` must name the agent's own
  event before a tool (`pre`), on a prompt (`prompt`) and at the end of a
  turn (`stop`). An agent with no hooks to hold it by is refused, as one
  of AerieOS's own would be. An agent whose hooks are not one of the two named
  shapes describes its own protocol as data
  ([A protocol of its own](tool-packs.md#a-protocol-of-its-own)).
- **The sign-in is described, never scripted.** `signin.flow` says how the
  program's sign-in goes in plain words: how its link starts, the words a
  one-time code follows (or the words it waits at for a pasted code), how
  it ends, the file the sign-in is kept in, and where who is signed in is
  read. With it the Installed page signs a person in, on a phone too;
  without it the agent signs in in its session's terminal. Every key is in
  [A sign-in from the page](tool-packs.md#a-sign-in-from-the-page).
- **Its name is its sessions' name** (`kite-myspace`): 2 to 16 lowercase
  letters and digits, never the name of an agent AerieOS carries.
- `"framework"` says the newest thing the manifest uses
  ([The framework's version](tool-packs.md#the-frameworks-version)), and
  the check holds a manifest to the version it says: here 2.2, for a
  sign-in that ends by itself and says where who is signed in is read. An
  AerieOS from before a version takes the entry and leaves that part out.
  `"format": 2` is said only by an agent that describes a hook protocol of
  its own, which an older AerieOS could not run at all.

The full table of keys is under
[A coding agent of your own](tool-packs.md#a-coding-agent-of-your-own).

## A Docker app

An app is a folder with two files: `bbapp.json`, which says what it is and
what it asks for, and a `compose.yml` held to a few rules (every image
pinned to a tag that is not `latest`, nothing built, nothing privileged,
and every `${VARIABLE}` one the app declares or one of AerieOS's own).
A service uses only the keys that reach nothing of the machine past its
ports and volumes (`image`, `command`, `environment`, `ports`, `volumes`,
`restart`, `user`, `depends_on`, `healthcheck`, `networks` and their
kind), so no added capabilities, devices, the host's namespaces or
another container's, `extends`, `env_file` or `deploy`; `security_opt`
says `no-new-privileges` alone; and the file's top level is `services`
and the app's own named `volumes` and `networks`, never `include`, an
external one, or a host path by a driver's options.

From pack format 5 every image is named by its digest,
`name:tag@sha256:` and the digest's 64 hex digits: the digest of the
manifest list where the image is built for several platforms, so one
reference serves each of them. A node pulls and runs that digest, and the
tag beside it is what a person reads. An app that names an image by its
tag alone is refused at format 5, with the image named. An app whose every
image carries its digest reads **pinned** on its card; one held by tags
alone reads **open** ([Images by digest](tool-packs.md#images-by-digest)).

From pack format 4 an app declares its own `fields`, which New container
draws as the app's panel, in their order: each the variable it fills
(`var`), what the panel calls it (`label`), its `kind`, a `default`, an
`example` for a folder or a line of text, a line of `help`, and whether a
line of text is `required`. The kinds are `folder` (a path on the node, its
default a folder under the pool or share picked, as `apps/whoami`; always
asked for), `port` (a number, checked against what the node already
answers on), `text` (one line), `secret` (made for it when left empty,
once, and kept on every later edit), `choice` (`choices`, each a `value`
and a `label`), `switch` (true or false) and `router` (the model router
the app calls models through: `var` takes the router's address, with
`path` after it where the app's client wants one, as `/v1`, and the
variable `key` names takes a key of the container's own, made at the router
picked on the panel and deleted with the container). `${PUID}`, `${PGID}`, `${TZ}`
and `${PORT}` are AerieOS's own: never declared, asked for in the same
words for every app whose compose reads them, `${PORT}` the port it
answers on. An app that has to be on the machine's own network says
`"network": "host"`: every service says `network_mode: host` and publishes
no ports, and `port` is the one it answers on. One being replaced says so
in `going`, a line naming what to install in its place. A manifest written
before format 4 has no `fields`, and `${PORT}`, `${DATA}`, `${MEDIA}`,
`${PUID}`, `${PGID}` and `${TZ}` as its only blanks.

```json
{
  "name": "whoami",
  "label": "whoami",
  "about": "A tiny web server that answers with the hostname, the address and the headers of the request.",
  "maker": "Traefik Labs",
  "format": 5,
  "framework": "5.2",
  "license": {"label": "MIT (traefik/whoami)", "url": "https://github.com/traefik/whoami/blob/master/LICENSE"},
  "compose": "compose.yml",
  "port": 8089,
  "fields": [
    {"var": "WHOAMI_NAME", "kind": "text", "label": "Its name", "default": "whoami",
     "help": "the name it answers with, on its first line"}
  ],
  "platforms": ["linux/amd64", "linux/arm64"]
}
```

```yaml
services:
  whoami:
    image: traefik/whoami:v1.10.4@sha256:1699d99cb4b9acc17f74ca670b3d8d0b7ba27c948b3445f0593b58ebece92f04
    restart: unless-stopped
    command: ["--name", "${WHOAMI_NAME}"]
    ports:
      - "${PORT}:80"
```

The image is the maker's own, from the registry they publish to.

## Try it on your own install

Do this before anything else: what the form's **Look** shows is what a
maintainer will read.

**A tool pack.** On the **Library**, press **Add your own**, pick **A tool
pack**, and give it your repository (or paste the manifest, or upload the
folder). **Look** reads the manifest and shows what it would fetch and run,
every verb with the exact words it runs, its terms and what it touches, or
says in a sentence what is wrong with the manifest. It names, on a line of
its own, each key it does not read, wherever it is, by its dotted path
(Not read by this AerieOS: `agent.hooks.promt_fires`): a key AerieOS does
not know is passed over rather than refused, so a misspelled one would turn
its feature off in silence. Put each right, or start a note of your own
with `x-`. **Add** keeps it, as
Sideloaded. Install it on a node from its card, tick it in a space's
**Settings**, **Toolchains**, and run its verbs from a session there
(`aerie tool hexkit dump FILE`). [Adding one](tool-packs.md#adding-one) has
each step.

**A Docker app.** **Add your own**, **An app**: give it a name, an id, one
line of what it is, its port, and paste the compose file. **Look** holds
the compose to the rules above and **Add** offers it in New container. Make
a container of it and open it. An app added this way asks for the folders
of the six blanks its compose reads; its own `fields` are read from the
catalog's copy of its folder.

**A coding agent.** Add its pack the same way: **Look** reads the `agent`
block and names anything in it that is not said right. A pack you added
yourself does not offer its agent by itself, since an agent's adapter
decides what runs in every session of it and nobody has vetted yours: turn
on **Offer coding agents from packs added here** in Controller settings,
under Vetted catalog. The agent is then listed with the coding agents on
this install, as Sideloaded: install it on a node, sign in to it from its
page, start a session, and walk what the maintainers will walk (the
briefing in its conversation, a refused command refused, a turn's working
and waiting on the dock). Turn the setting off again when you are done.

## Run the catalog's check

The check is what the catalog's CI runs on a pull request, and it passes
exactly when an install would take the entry: it fetches the pack at the
commit you pin, checks the archive's sha256, and holds the manifest to
AerieOS's own validators as every supported release carries them.

1. Fork and clone <https://github.com/aquilaelabs/aerieos-catalog>.
2. Add your entry to `index.json`, at the end of `packs`:

   ```json
   {"name": "hexkit", "url": "https://github.com/you/hexkit-pack",
    "commit": "0123456789abcdef0123456789abcdef01234567",
    "sha256": "…", "tier": "vetted", "withdrawn": false,
    "about": "Looks inside binaries: dumps, strings, headers.",
    "platforms": ["linux/amd64", "linux/arm64"],
    "maker": "Hexkit Project", "format": 5, "framework": "5.2",
    "held": "pinned"}
   ```

   | Key | What it is |
   |---|---|
   | `name`, `about`, `platforms`, `maker`, `framework` | The manifest's own, repeated, so a card can show them before anything is fetched. |
   | `url`, `commit` | The pack's repository and the full 40-character commit, never a branch or a tag. |
   | `path` | The pack's folder in that repository, when it is not the root. |
   | `sha256` | Of the archive at that commit: `git archive --format=tar COMMIT \| sha256sum`, or `git archive --format=tar COMMIT PATH \| sha256sum` with a `path`. |
   | `tier` | `vetted`. A maintainer sets `verified` for a vendor `verified-vendors.json` lists. |
   | `format` | The manifest's `format`, when it is more than 1. |
   | `held` | What the manifest's downloads are held to, the word **Look** shows for your pack: `pinned` or `installer`. With `installer`, `online` repeats the manifest's sentence. The check works the word out from your manifest and refuses an entry that says another, says none, or reads `open`. |
   | `works_with` | The manifest's `works_with`, when it names any: an install on another release line does not list the entry. |
   | `kind` | `"app"` for a Docker app; left out for a pack. What your entry is ([What an entry is](tool-packs.md#what-an-entry-is)) is read from your manifest, and the catalog's own tool writes the word here for you. |
   | `agent`, `label` | `true` and the agent's name, for a pack that brings a coding agent. |
   | `withdrawn` | `false`. |

3. Run the check on your entry:

   ```sh
   pip install cryptography
   mapfile -t releases < <(tools/aerieos-checkouts.sh)
   python3 tools/catalog-check.py "${releases[@]}" --changed-from origin/main
   ```

   The first line fetches each AerieOS release the catalog supports
   (`aerieos-releases` lists them); the second holds your entry to every
   one that reads its format. It prints each problem in a sentence and
   ends `0 problems` when there are none. A key every release it asks
   leaves unread is one, and a key only some of them name (a release from
   before naming keys inside an object names the top alone) is said as a
   note: each by its dotted path, as **Look** names it. Where the first line says no
   release is listed yet, name AerieOS's branch for it to fetch instead:
   `tools/aerieos-checkouts.sh main`.

Do not sign anything: never change `index.sig`, which the maintainers' sign
workflow commits to the change's branch before it is merged.

## Open the pull request

One entry a pull request. It holds:

- the entry in `index.json`, and for an app proposed into the catalog its
  folder under `packs/apps/NAME`;
- in the description: what the tool is and who makes it, where the install
  fetches it from and how the download is checked, the terms it is under,
  what you tried it on (the AerieOS version, the node's system and
  architecture), and for a coding agent the version of the agent you wrote
  the adapter against and how you learned each fact in it (its docs, its
  own help, a run).

Your entry and nothing else. The check says whose each changed entry is and
refuses a pull request that reaches past its own: one that also moves
another owner's entry or one of AerieOS's own, or changes any file that was
already in the catalog. Nobody else's pull request moves yours either: your
entry changes only with a new commit of your repository, its address never
changes, and the two things the maintainers may change without one are its
tier and whether it is withdrawn.

The check runs on the pull request. A red check says why in its log.

## What the maintainers do

- **Read what it runs.** The install steps and every verb, at the pinned
  commit: where each download comes from, that it is the maker's own, that
  it is held to a checksum, what needs root (`touches.root`), and that the
  hosts it reaches are the ones `touches.hosts` names.
- **Install it** on each system the entry says it works on, and run its
  verbs. An agent is started, signed in to and walked: the briefing in its
  conversation, a refused command refused, a turn's working and waiting on
  the dock.
- **Run the scanners** over the pack.
- **Compare the receipts.** Every install leaves a receipt, the sha256 of
  every file that landed ([An install's receipt](tool-packs.md#an-installs-receipt)).
  Installed on two nodes, or twice, a pack whose downloads are pinned
  leaves the same receipt; one that fetches the latest of something does
  not, and its page says so. Declare what your install downloads
  ([Declared downloads](tool-packs.md#declared-downloads)): each file's
  address and sha256 in the manifest, so AerieOS fetches and checks it and
  your steps run with no network. Your steps write inside your pack's own
  folder and nowhere else: a node runs them in a view where the rest is
  read-only or out of sight ([Where its steps run](tool-packs.md#declared-downloads)).
- **Sign and merge.** A maintainer runs the catalog's `sign` workflow for
  the change's branch, whose key only a maintainer's approval releases;
  it commits the signed index there, and the pull request is merged. From then on every install lists the entry at its
  next look at the catalog.

Vetting says the pack does what its manifest says and fetches what it says
from whom it says. It is not a promise about the tool itself.

## After it is in

- **A pin is for good.** An entry stays at the commit it pins until a later
  signed index pins a newer one. So the commit must stay in your
  repository: never rewrite the branch it is on.
- **An update needs no pull request of yours.** The catalog looks at your
  repository's default branch every day. A newer commit that moves a pin
  and nothing else (a declared download's version and its sha256) is
  pinned and signed there by itself once it has waited a few days, where
  the maintainers marked your entry to be followed when they took it.
  Where they did not, or where the commit changes anything more (a step,
  an address, a file), the catalog's own job opens the pull request for
  the maintainers to read, saying what changed. To have your pack's own
  pins move without you as well, add the catalog's
  `templates/follow-pins.yml` to your repository: it runs AerieOS's pin
  tool there once a day, by what each download's `track` and `found` say,
  and commits what moved.
- **An install takes an update when a person says so.** One that holds the
  pack sees **Manifest update** on its card, with what the new pin changes
  marked verb by verb. Nothing updates on an install by itself.
- **What is there is never rewritten.** The framework only grows: a
  manifest valid today is valid on every later AerieOS, so no change to
  AerieOS or to the catalog will ask you to rewrite an entry.
- **A move to a newer format keeps the pin you had.** When an update's
  manifest needs a newer pack format than the entry said, the installs on
  releases that read only the earlier format are still offered your pack:
  the pin the entry had stays in the index beside the new one (`older`),
  written there by the maintainers' tools, and each install takes the
  newest pin it reads. The earlier commit must stay in your repository for
  as long as that pin is listed. It is dropped once every AerieOS release
  the catalog still lists reads the newer format
  ([An entry's older pins](tool-packs.md#an-entrys-older-pins)).
- **Say which AerieOS it works with only when you must.** A manifest with
  no `works_with` works with every release line. One that names lines is
  shown only on those, and on an install that upgrades past them a kept
  copy is switched off until you pin a version that names the new line.
- **A pack found wanting is withdrawn** (`withdrawn: true` in the next
  signed index): it is no longer offered, and every install that holds it
  says so on its bell.
