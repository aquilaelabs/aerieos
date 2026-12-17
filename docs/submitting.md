# Submitting to the catalog

The vetted catalog is the list an install's Library offers: toolchains,
tool packs, coding agents and Docker apps, each pinned to an exact commit
and signed by the maintainers. Anybody can submit an entry. This page
takes one from an empty folder to an entry every install lists.

The way there, in order:

1. [Write the pack](#a-tool-pack-or-a-toolchain): a manifest and the few
   scripts beside it, in a git repository of your own.
2. [Try it on your own install](#try-it-on-your-own-install), where the
   Library adds it straight from that repository.
3. [Submit it](#submit-it): fill in a form in the catalog's repository. A
   job reads your repository, writes the catalog's entry and opens the
   pull request. You compute nothing and edit no file of the catalog.
4. [The maintainers review it](#what-the-maintainers-do): they read what
   it runs, install and use it on a test install, and only then sign it
   in. From then on every install lists it.
5. [Release new versions](#after-it-is-in) by committing to your own
   repository. The catalog follows it.

The words these pages use (entry, pack, pin, held, proven and the rest)
are defined once, in [Words these pages use](tool-packs.md#words-these-pages-use).

## What every entry holds to

- **It is written in the framework**, the same one AerieOS's own
  toolchains and coding agents are written in ([tool-packs.md](tool-packs.md)).
  An entry is data: a manifest and, beside it, the scripts its install
  runs. Adding one needs no release of AerieOS, and never a change to an
  entry already there.
- **It fetches the tool from its maker.** The install downloads the
  program from where its authors publish it (their release page, their
  registry, their installer). A copy of somebody's program hosted
  somewhere else is not taken, and the program itself is never committed
  to the pack's repository.
- **Every download is held.** The manifest declares each file the install
  downloads, with the sha256 of that exact file or its publisher's
  signature, so AerieOS fetches and checks it and the install steps run
  with no network. Such a pack reads **pinned**. One whose pinned
  installer has to download the rest itself says so in one sentence and
  reads **installer**. A pack that downloads anything else reads **open**,
  and the catalog takes no open entry
  ([Declared downloads](tool-packs.md#declared-downloads)).
- **It names who the tool is by** (`maker`) and what it is under, with an
  `https` link to the license or the agreement itself (`terms`, or a
  Docker app's `license`).
- **It shows that it works.** A toolchain or a tool pack carries one
  command that says the tool is there (`install.verify`) and one to four
  real uses of it (`use`); a Docker app says how to tell it is working
  (`check`). The maintainers run exactly these when they try your entry,
  so an entry without them cannot be proven and is refused. A coding
  agent carries none: every coding agent is proven by the same walk.

Every entry names its maker. The `https` link and what shows it working
(`install.verify`, `use`, `check`) are asked of every new entry of a third
party's, which is any entry but Aerie's own; entries the catalog already
holds are not held to them yet.

## What you need

- An AerieOS install to try the pack on, and an account there whose roles
  give **Curate** (an administrator's does).
- A public git repository for the pack on github.com, gitlab.com or
  codeberg.org, with the manifest at its root or at the top of one folder.
  To try a pack on your own install any git host the controller reaches
  will do, and **Add your own** reads the `bbtool.json` at the
  repository's root; the catalog's form fetches from those three, and
  takes a folder too.
- A GitHub account, to open the form's issue in the catalog's repository.

## A tool pack or a toolchain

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
  "framework": "7.10",
  "platforms": ["linux/amd64", "linux/arm64"],
  "terms": [{"label": "MIT", "url": "https://opensource.org/license/mit"}],
  "touches": {"hosts": ["github.com", "objects.githubusercontent.com"]},
  "install": {
    "fetch": [
      {"url": "https://github.com/hexkit/hexkit/releases/download/v{version}/hexkit-{version}-linux-amd64.tar.gz",
       "version": "1.4.2",
       "sha256": "3f1c0a9e5b7d2c4e6f8a1b3c5d7e9f0a2b4c6d8e0f1a3b5c7d9e1f2a4b6c8de9",
       "to": "dl/hexkit.tgz", "platform": "linux/amd64"},
      {"url": "https://github.com/hexkit/hexkit/releases/download/v{version}/hexkit-{version}-linux-arm64.tar.gz",
       "version": "1.4.2",
       "sha256": "a07b1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f7a8b9c0d1e2f3a4b6c8de97a8b9c",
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
  "use": [
    {"about": "Dumps a small file as hex.",
     "files": {"hello.txt": "hello\n"},
     "run": ["hexkit", "dump", "hello.txt"],
     "expect": {"stdout": "68 65 6c 6c 6f 0a"}}
  ],
  "guidance": "GUIDE.md"
}
```

Reading it from the top:

- **`format` and `framework`** are two different numbers. `format` is the
  pack format an install must read to run the pack at all: here 5, since
  a download named for a `platform` is pack format 5's. `framework` is the
  framework version of the newest thing the manifest uses: here 7.10,
  which brought `use`. The check tells you when either is too low
  ([The framework's version](tool-packs.md#the-frameworks-version)).
- **`install.fetch`** is the tool, from its maker, at a version you pin.
  Each platform's file is a row: its address, with `{version}` where the
  version goes, the `version` itself, the sha256 of what that address
  answers (`sha256sum` over the file you downloaded), and the file inside
  the pack it is kept as. AerieOS fetches the row for the node's platform
  and checks it before any step runs.
- **`install.steps`** then run with no network, so `install.sh` only
  unpacks what was fetched:

  ```sh
  #!/bin/sh
  set -eu
  d="$(dirname "$0")"
  mkdir -p "$d/bin"
  tar -xzf "$d/dl/hexkit.tgz" -C "$d/bin" hexkit
  rm "$d/dl/hexkit.tgz"
  ```

- **`install.verify`** is one command that must succeed for the install
  to count. It says the tool is there.
- **`use`** says the tool works: each use is run in an empty folder of a
  session after the install, with the session's `PATH`, has to exit 0
  and, where it says `expect`, has to print exactly that
  ([Showing that it works](tool-packs.md#showing-that-it-works)).
- **`verbs`** are the commands a session calls, each a list of words and
  never a line a shell reads ([Verbs](tool-packs.md#verbs)).

Every field is in [Writing one](tool-packs.md#writing-one).

**A toolchain** (a compiler, an SDK, a runtime that sessions build with)
is the same manifest with `"kind": "toolchain"`. It may name no verb at
all, its programs on a session's `PATH` being all it adds; such a
manifest says `"format": 6`. On the form it is submitted as a tool pack.

## A coding agent

A coding agent is a pack whose manifest also carries an `agent` block: an
adapter of data that says how AerieOS starts the agent, hands it the
briefing, holds it to the same guards as every other agent through its own
hooks, signs a person in, and finds its conversations. The coding agents
AerieOS carries are written the same way, in `packs/agents/` of the
catalog, so each of them is a worked example beside this one:

```json example
{
  "name": "kite",
  "label": "Kite",
  "about": "Kite Labs' coding agent, as a session's agent.",
  "maker": "Kite Labs",
  "format": 5,
  "framework": "5.2",
  "platforms": ["linux/amd64", "linux/arm64"],
  "terms": [{"label": "Kite terms of service", "url": "https://kite.example/terms"}],
  "touches": {"hosts": ["downloads.kite.example"]},
  "install": {
    "fetch": [
      {"url": "https://downloads.kite.example/{version}/kite-linux-x64.tar.gz",
       "version": "0.31.0",
       "sha256": "9b74c9897bac770ffc029102a200c5de7c1b0e2d3f4a5b6c7d8e9f0a1b2c3d4e",
       "to": "dl/kite.tgz", "platform": "linux/amd64"},
      {"url": "https://downloads.kite.example/{version}/kite-linux-arm64.tar.gz",
       "version": "0.31.0",
       "sha256": "4e07408562bedb8b60ce05c1decfe3ad16b72230967de01f640b7e4729b49fce",
       "to": "dl/kite.tgz", "platform": "linux/arm64"}
    ],
    "steps": [["sh", "{dir}/install.sh"]],
    "verify": ["{dir}/bin/kite", "--version"]
  },
  "layout": {"bin": ["bin"], "tool": "bin/kite"},
  "agent": {
    "name": "Kite", "product": "Kite CLI", "provider": "Kite Labs",
    "command": "kite",
    "briefing": {"how": "flag-file", "flag": "--rules-file"},
    "hooks": {"file": ".kite/hooks/{slug}.json", "shape": "grouped", "payload": "snake",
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

- **Its program is installed like any pack's**: declared downloads, steps
  that unpack them, a verify, and `layout.bin` putting the program on a
  session's `PATH`. A manifest that leaves `install.fetch` out reads open
  and is refused.
- **The guards are not optional.** `hooks.events` must name the agent's own
  event before a tool (`pre`), on a prompt (`prompt`) and at the end of a
  turn (`stop`). An agent with no hooks to hold it by is refused, as one
  of AerieOS's own would be. An agent whose hooks are not one of the two
  named shapes describes its own protocol as data
  ([A protocol of its own](tool-packs.md#a-protocol-of-its-own)).
- **The hooks file is named with `{slug}`**, which AerieOS fills with its
  own word when it writes the file. Write `{slug}`, never a word of your
  own in its place.
- **The sign-in is described, never scripted.** `signin.flow` says how the
  program's sign-in goes in plain words: how its link starts, the words a
  one-time code follows (or the words it waits at for a pasted code), how
  it ends, the file the sign-in is kept in, and where who is signed in is
  read. With it the Installed page signs a person in, on a phone too;
  without it the agent signs in in its session's terminal. Every key is in
  [A sign-in from the page](tool-packs.md#a-sign-in-from-the-page).
- **Its name is its sessions' name** (`kite-myspace`): 2 to 16 lowercase
  letters and digits, never the name of an agent AerieOS carries.
- **`format` and `framework`**: 5 for a download named for a platform, and
  5.2 for a sign-in that ends by itself and says where who is signed in is
  read, which framework 2.2 brought (the second number is what counts, and
  it never resets). `"format": 2` is needed by an agent that describes a
  hook protocol of its own, and `"format": 6` by one that says `launch`.

The full table of keys is under
[A coding agent of your own](tool-packs.md#a-coding-agent-of-your-own).

## A Docker app

An app is a folder with two files: `bbapp.json`, which says what it is and
what it asks for, and a `compose.yml` held to a few rules (every image
named by its digest, nothing built, nothing privileged, and every
`${VARIABLE}` one the app declares or one of AerieOS's own).
A service uses only the keys that reach nothing of the machine past its
ports and volumes (`image`, `command`, `environment`, `ports`, `volumes`,
`restart`, `user`, `depends_on`, `healthcheck`, `networks` and their
kind), so no added capabilities, devices, the host's namespaces or
another container's, `extends`, `env_file` or `deploy`; `security_opt`
says `no-new-privileges` alone; and the file's top level is `services`
and the app's own named `volumes` and `networks`, never `include`, an
external one, or a host path by a driver's options.

```json example
{
  "name": "whoami",
  "label": "whoami",
  "about": "A tiny web server that answers with the hostname, the address and the headers of the request.",
  "maker": "Traefik Labs",
  "format": 5,
  "framework": "7.10",
  "license": {"label": "MIT (traefik/whoami)", "url": "https://github.com/traefik/whoami/blob/master/LICENSE"},
  "compose": "compose.yml",
  "port": 8089,
  "fields": [
    {"var": "WHOAMI_NAME", "kind": "text", "label": "Its name", "default": "whoami",
     "help": "the name it answers with, on its first line"}
  ],
  "check": {"how": "http", "port": 8089, "path": "/", "status": [200]},
  "platforms": ["linux/amd64", "linux/arm64"]
}
```

```yaml example
services:
  whoami:
    image: traefik/whoami:v1.10.4@sha256:1699d99cb4b9acc17f74ca670b3d8d0b7ba27c948b3445f0593b58ebece92f04
    restart: unless-stopped
    command: ["--name", "${WHOAMI_NAME}"]
    ports:
      - "${PORT}:80"
```

The image is the maker's own, from the registry they publish to.
`docker buildx imagetools inspect traefik/whoami:v1.10.4` prints the
digest to write after the tag.

**Every image by its digest.** From pack format 5 every image is named
`name:tag@sha256:` and the digest's 64 hex digits: the digest of the
manifest list where the image is built for several platforms, so one
reference serves each of them. A node pulls and runs that digest, and the
tag beside it is what a person reads. An app that names an image by its
tag alone is refused at format 5, with the image named. An app whose every
image carries its digest reads **pinned**
([Images by digest](tool-packs.md#images-by-digest)).

**Its fields.** From pack format 4 an app declares its own `fields`, which
New container draws as the app's panel, in their order: each the variable
it fills (`var`), what the panel calls it (`label`), its `kind`, a
`default`, an `example` for a folder or a line of text, a line of `help`,
and whether a line of text is `required`. The kinds are `folder` (a path on
the node, its default a folder under the pool or share picked, as
`apps/whoami`; always asked for), `port` (a number, checked against what
the node already answers on), `text` (one line), `secret` (made for it when
left empty, once, and kept on every later edit), `choice` (`choices`, each
a `value` and a `label`), `switch` (true or false) and `router` (the model
router the app calls models through: `var` takes the router's address, with
`path` after it where the app's client wants one, as `/v1`, and the
variable `key` names takes a key of the container's own, made at the router
picked on the panel and deleted with the container). `${PUID}`, `${PGID}`,
`${TZ}` and `${PORT}` are AerieOS's own: never declared, asked for in the
same words for every app whose compose reads them, `${PORT}` the port it
answers on. An app that has to be on the machine's own network says
`"network": "host"`: every service says `network_mode: host` and publishes
no ports, and `port` is the one it answers on.

**How to tell it is working.** `check` says what a working app answers:
here a GET of `/` on its port answers 200. An app that speaks no HTTP says
`{"how": "tcp", "port": N}`, and one that answers on no port says so in a
sentence. `check` is framework 7.10's, so the manifest says
`"framework": "7.10"`
([Docker apps in the catalog](tool-packs.md#docker-apps-in-the-catalog)
has every key).

## Try it on your own install

Do this before anything else: what **Look** shows on your install is what
the catalog's job and a maintainer will read.

**A tool pack or a toolchain.** Push the pack to a git repository with the
`bbtool.json` at its root. On the **Library**, press **Add your own**,
pick **A tool pack**, give it the repository's address and press **Look**.
It reads the manifest and shows what it would fetch and run, every verb
with the exact words it runs, its terms and what it touches, or says in a
sentence what is wrong with the manifest. Three things to read there:

- **What its downloads are held to.** It has to say pinned or installer.
- **Not read by this AerieOS**, where it appears: each key the manifest
  carries that AerieOS does not read, by its dotted path
  (`agent.hooks.promt_fires`). A key AerieOS does not know is passed over
  rather than refused, so a misspelled one would turn its feature off in
  silence. Put each right, or start a note of your own with `x-`.
- **The verbs**, each with the words it runs.

**Add** keeps the pack at the commit you looked at, as **Sideloaded**.
Install it on a node from its card, tick it in a space's **Settings**,
**Toolchains**, and run its verbs from a session there
(`aerie tool hexkit dump FILE`). Then run each of your `use` commands by
hand in an empty folder of that session: they are what the maintainers'
walk will run. After a change, push it, open the card's **Edit**, which
looks at the repository's newest commit, and press **Manifest update**;
where the pack is installed, uninstall it and install it again to take the
new version. [Adding one](tool-packs.md#adding-one) has each step.

**A coding agent.** Add its pack the same way: **Look** reads the `agent`
block and names anything in it that is not said right. A sideloaded pack
does not offer its agent by itself, since an agent's adapter decides what
runs in every session of it and nobody has vetted yours: turn on **Offer
coding agents from packs added here** in Controller settings, under Vetted
catalog. The agent is then listed with the coding agents on this install,
as Sideloaded: install it on a node, sign in to it from its page, start a
session, and walk what the maintainers will walk (the briefing in its
conversation, a refused command refused, a turn's working and waiting on
the dock, a conversation resumed). Turn the setting off again when you are
done.

**A Docker app.** Push the app's folder, `bbapp.json` and `compose.yml`,
to a git repository, at its root or in one folder. On the **Library**,
press **Add your own**, pick **A tool pack**, give it the repository's
address (and the folder, where there is one) and press **Look**: a folder
that holds a `bbapp.json` and no `bbtool.json` is read as the app it is.
The look holds the manifest and the compose to the rules above and shows
the app's name, what it is, its port and network, each image and what it
is held to, what New container will ask for (your `fields`), and how its
`check` says it is working, or says in a sentence what is wrong. **Add**
keeps it at the commit you looked at, as **Sideloaded**, and offers it in
New container: make a container of it, fill in its fields and open it.
After a change, push it, open the card's **Edit**, which looks at the
repository's newest commit, and press **Manifest update**.

**An app** in Add your own is the other way in, for a compose file with no
manifest: a name, an id, one line of what it is, its port, and the compose
pasted. New container asks such an app for the six blanks every one of
them shares (`${PORT}`, `${DATA}`, `${MEDIA}`, `${PUID}`, `${PGID}`,
`${TZ}`), so it does not try a `bbapp.json`.

## Submit it

Open an issue in the catalog's repository,
<https://github.com/aquilaelabs/aerieos-catalog>, with the form **Submit a
pack**. It asks for the pack's repository, the folder the manifest is in
(empty for the root), what it is (a tool pack, a coding agent or a Docker
app) and who makes the tool. The Library's pack builder can also hand you
one small pointer file to attach
([The builder and its pointer file](tool-packs.md#the-builder-and-its-pointer-file));
it is optional.

A job answers on the issue within a few minutes. It fetches your
repository at its default branch and runs nothing of it. It writes the
catalog's entry from your manifest, runs the catalog's check on it, and
then either says in a sentence what to change, or opens the pull request
for the maintainers and links it. After a change to your repository,
close the issue and reopen it to have it read again.
[Submitting a pack](https://github.com/aquilaelabs/aerieos-catalog/blob/main/docs/submitting.md),
in the catalog, has each field, every refusal and what to do about it.

The entry the job writes for the pack above pins your repository at one
commit and repeats what a card says before anything is fetched:

```json
{"name": "hexkit", "url": "https://github.com/you/hexkit-pack",
 "commit": "0123456789abcdef0123456789abcdef01234567",
 "sha256": "5e1f0c3a9b7d2e4f6a8c0b1d3f5e7a9c2b4d6f8e0a1c3b5d7f9e1a2c4b6d8f0e",
 "tier": "vetted", "withdrawn": false,
 "about": "Looks inside binaries: dumps, strings, headers.",
 "platforms": ["linux/amd64", "linux/arm64"],
 "format": 5, "label": "Hex kit", "maker": "Hexkit Project",
 "framework": "7.10", "held": "pinned"}
```

`commit` is the newest commit of your default branch when the job read
it, and `sha256` is of the archive of the pack's folder at that commit, as
every install makes it again before it keeps the pack. You never type any
of it ([An entry](https://github.com/aquilaelabs/aerieos-catalog/blob/main/docs/entries.md)
says what each key is).

A pack on another git host, or one you would rather propose by a pull
request of your own, goes
[the manual way](https://github.com/aquilaelabs/aerieos-catalog/blob/main/docs/submitting.md#the-manual-way).

## What the maintainers do

- **Read what it runs.** The install steps and every verb, at the pinned
  commit, in your repository: where each download comes from, that it is
  the maker's own, that it is held to a checksum or a signature, what
  needs root (`touches.root`), and that the hosts it reaches are the ones
  `touches.hosts` names.
- **Install it in a sandbox**, with the installer of every AerieOS release
  the catalog serves and no network beyond the downloads it declares.
- **Walk it on a test install.** A scripted walk installs the entry from
  the Library on a real node and reads the outcome back: for a toolchain
  or a tool pack, each `use` in your manifest run in a session; for a
  Docker app, a container made from its panel and its `check` asked; for a
  coding agent, a session started, its hooks heard during a turn, a
  conversation resumed, and each session ended.
- **Scan what it installs**, and read the findings.
- **Stamp the walk.** The walk's result is kept in the catalog beside the
  index, and the entry's pin is marked proven
  ([Proven before it is served](tool-packs.md#proven-before-it-is-served)).
- **Sign and merge.** The signed index is merged, and your issue closes
  with it.

**An entry is listed only once it is proven.** Until the walk is stamped
and the pull request is merged, no ordinary install lists your entry.
After the merge every install that reads its pack format lists it the
next time it reads the catalog.

Vetting says the pack does what its manifest says and fetches what it says
from whom it says. It is not a promise about the tool itself.

A submission the maintainers do not take is closed with the reason on the
issue. Fix your repository, close the issue and reopen it.

## After it is in

- **A pin is for good.** An entry stays at the commit it pins until a later
  signed index pins a newer one. So the commit must stay in your
  repository: never rewrite the history of your default branch. A branch
  that no longer holds the pinned commit is not followed.
- **To release a new version, commit to your default branch.** Change the
  download's `version` and its `sha256` in the manifest, and nothing else,
  and push. You open no pull request. The catalog reads your default
  branch every day, and what happens next depends on the maintainers
  having marked your entry to be followed, which they decide when they
  take it:
  - *Marked*: the newer commit waits a few days (three, in the catalog's
    `pin-waits.json`), is installed in a sandbox by every AerieOS release
    the catalog serves, and is then pinned and signed with nobody's
    approval.
  - *Not marked*: the catalog's own job opens the pull request, and a
    maintainer signs it.
- **A version alone keeps the proof.** A toolchain, a tool pack or a
  Docker app is walked when it is first added. A later pin that moves a
  version and what it is held to, and nothing else, keeps that proof: it
  is held by the checksum or the signature your manifest carries and by
  the wait. So the new version reaches ordinary installs as soon as it is
  signed.
- **A coding agent is walked at every pin.** Its newer version is listed
  only on an install with dev features on, marked unproven, until the
  maintainers' walk of that exact pin passes. Every other install stays on
  the last proven pin until then.
- **Editing the recipe is a review, not a release.** A change to anything
  but a version and its checksum (a step, a download's host, a script, the
  guidance, any other file in the pack's folder) is more than a moved pin.
  The catalog's job opens a pull request that says what changed, a
  maintainer reads it and walks the pack again, and installs stay on the
  pin they have until it is signed. So keep a new version and a changed
  recipe in separate commits when you can: the version alone moves in
  days, and the edit waits for a person.
- **Your pins can move without you.** Add the catalog's
  `templates/follow-pins.yml` to your repository: once a day it runs
  AerieOS's pin tool there, by what each download's `track` and `found`
  say ([Declared downloads](tool-packs.md#declared-downloads), under How
  a pin moves), and commits the new version and sha256 to your default
  branch.
- **An install takes an update when a person says so.** One that holds the
  pack sees **Software update** on its card, and the dialog it opens says
  what changed since the version installed. Nothing updates on an install
  by itself.
- **What is there is never rewritten.** The framework only grows: a
  manifest valid today is valid on every later AerieOS, so no change to
  AerieOS or to the catalog will ask you to rewrite an entry.
- **A move to a newer pack format keeps the pin you had.** When a newer
  manifest needs a newer pack format than the entry said, the installs on
  releases that read only the earlier format are still offered your pack:
  the pin the entry had stays in the index beside the new one (`older`),
  written there by the maintainers' tools, and each install takes the
  newest pin it reads. The earlier commit must stay in your repository for
  as long as that pin is listed
  ([An entry's older pins](tool-packs.md#an-entrys-older-pins)).
- **Say which AerieOS it works with only when you must.** A manifest with
  no `works_with` works with every release line. One that names lines is
  shown only on those, and on an install that upgrades past them a kept
  copy is switched off until you pin a version that names the new line.
- **A pack found wanting is withdrawn** (`withdrawn: true` in the next
  signed index): it is no longer offered, and every install that holds it
  says so on its bell.
