# Tool packs

A pack is how anything gets into the Library: a small folder of data that
says where a tool comes from, how it is installed and checked, and what a
session may do with it. Everything the Library offers is written this way,
AerieOS's own toolchains and coding agents included, and most of it comes
from the [vetted catalog](#the-vetted-catalog), a signed list of packs the
maintainers have reviewed.

This page is for a pack of your own. You write it, keep it in a git
repository, and add it to your install from there: it then installs onto a
node like anything else in the Library, and gives sessions commands of its
own through `aerie tool`. Nothing has to be submitted to use it yourself.
To offer it to everyone, see [Submitting to the catalog](submitting.md).

Use one for a tool the catalog does not carry: a decompiler, a protocol
analyzer, a game engine's headless editor, your company's internal CLI.

Where to start:

- [Writing one](#writing-one): a complete manifest and every field.
- [Adding one](#adding-one): trying it on your own install.
- [Declared downloads](#declared-downloads): how what an install fetches
  is pinned, which the catalog asks of every entry.
- [A coding agent of your own](#a-coding-agent-of-your-own) and
  [Docker apps in the catalog](#docker-apps-in-the-catalog), for the other
  two things a person can submit.
- [The framework's version](#the-frameworks-version): which numbers a
  manifest says, and what each release reads.

## Words these pages use

One word for each thing, here and in the catalog's own docs:

| Word | What it means |
|---|---|
| **Library** | The page of an install that lists everything that can be installed, and installs it. |
| **node** | A machine AerieOS installs onto and runs sessions on. The controller can be one. |
| **store** | A node's toolchain store: the folder, often a network share, that everything installed from the Library lands in, each pack in a directory of its own. |
| **space** | What a person works in: its repositories, its sessions and its settings. |
| **catalog** | The vetted catalog: the signed list the Library reads, kept in the `aerieos-catalog` repository. |
| **entry** | One thing the catalog lists. It is a line of the catalog's index that pins one pack at one commit. |
| **pack** | The folder an entry is written as: a manifest and the files beside it. A pack you add yourself, with no entry, is still a pack. |
| **manifest** | The file that describes a pack: `bbtool.json`, or `bbapp.json` with its `compose.yml` for a Docker app. |
| **kind** | What an entry is, one of five: a **toolchain** (a compiler, an SDK or a runtime that sessions build with), a **tool pack** (tools and `aerie tool` verbs for sessions), a **coding agent**, a **Docker app**, or a **service** (something AerieOS runs for the spaces, AerieOS's own alone). A space's Settings list toolchains and tool packs together, under Toolchains. |
| **framework** | The rules every manifest is written in: this page. |
| **pack format** | The whole number a manifest says in `format`: the least an AerieOS must read to run the pack at all. |
| **framework version** | The two numbers a manifest says in `framework`, as `"7.10"`: the newest thing it uses. The first is a pack format; the second moves whenever anything is added ([The framework's version](#the-frameworks-version)). |
| **pin** | The exact thing something is fixed at: an entry pins a pack's repository at a commit and the sha256 of its archive; a manifest pins a download at the sha256 of its file. A pin *moves* when a newer one takes its place. |
| **held** | A download is held to what it is checked against before anything runs: a sha256, its publisher's signature, or a commit. What a pack's downloads are held to comes down to one word: **pinned**, **installer** or **open** ([Declared downloads](#declared-downloads)). |
| **Look** | The button that reads a pack before anything is kept, and shows what it would fetch and run. |
| **Aerie's own**, **a third party's** | An entry is Aerie's own when its tier is `official` (something AerieOS ships) or `aerie` (a pack its maintainers wrote); a card says Packaged by Aerie for both. Every other entry is a third party's, kept in its author's repository at tier `vetted` or `verified`. |
| **Sideloaded** | What the Library calls a pack or an app a person added themselves, which no catalog entry pins. |
| **proven** | An entry's pin is proven when a scripted walk of it on a running AerieOS passed and the catalog keeps the result. An ordinary install lists only what is proven ([Proven before it is served](#proven-before-it-is-served)). |
| **Software update** | The button on a Library card or an Installed row when something newer can be installed on that node. It opens a dialog that says what changes, and that dialog's **Update** runs it. |
| **Manifest update** | The button in a pack's own dialog that keeps a newer manifest of it here. It installs nothing. |

## Adding one

A pack is a `bbtool.json` (Writing one, below, says what goes in it) and
whatever scripts it runs, in a git repository with the `bbtool.json` at
its root. It does not have to come from the tool's own authors: you can
write one for any tool, as Wrapping someone else's tool, at the end,
shows.

1. On the **Library**, press **Add your own** and pick **A tool pack**.
   Only an account whose roles give Curate can.
2. Give it the repository's address: `https://`, ssh, or `http://` for a
   git host on your network. Any git host the controller reaches will do.
   **Folder** names the folder that holds the `bbtool.json` where it is not
   at the repository's root, and **Commit** takes a commit's full 40
   characters; left empty, the newest on the default branch is read. A
   pointer file from the builder fills all three
   ([The builder and its pointer file](#the-builder-and-its-pointer-file)).
   A folder that holds a Docker app's `bbapp.json` and `compose.yml`, and
   no `bbtool.json`, is looked at and kept as that app
   ([Docker apps in the catalog](#docker-apps-in-the-catalog)).
3. Press **Look**. AerieOS shows what it would do: what it fetches and
   runs to install, what its downloads are held to, each command a session
   would get and the exact words it runs, its license, and whether it
   comes with guidance.
4. Press **Add**. The pack is kept at the commit you looked at, as
   Sideloaded, and a later commit to it changes nothing here until
   somebody approves it.
5. Install it on a node from its card on the Library.
6. In each space that should use it, open **Settings**, then
   **Toolchains**, and tick it. A pack starts off in every space, so
   adding one hands it to nobody by itself.

**A pack is added from a repository.** A manifest pasted or a folder
uploaded, with no repository behind it, is refused.

**A coding agent you sideload is not offered by itself.** A pack that
carries an `agent` block installs its program like any pack, but Start
offers its agent only while **Offer coding agents from packs added here**
is on, in Controller settings under Vetted catalog
([A coding agent of your own](#a-coding-agent-of-your-own)).

To update a pack you added yourself, open its card's **Edit**. For a
repository's pack it looks at the repository's head as it opens; for a
pack made here it opens on its `bbtool.json`, to change in place, or takes
an upload of a new version, and **Look** reads what you gave. Either way
the form marks every command the new version adds, changes (with what it
was) or removes, and **Manifest update** keeps it. Where the pack is
installed, uninstall it and install it again to take the new version.
**Remove** takes it out of the Library. Where a node's store still holds
the pack, the question says which: its recipe goes, so nothing installs or
updates it and it is no longer among what was sideloaded, and each copy
stays installed and goes on working, a row under Installed on its node
with Remove and nothing else. Once no node holds it, it is gone for
good; adding the pack again before then makes it a pack like any other.

### The builder and its pointer file

**Build a pack**, in Add your own, is a form that writes a pack: a
toolchain, a tool pack, a coding agent or a Docker app. Its fields are the
manifest's keys, and what you type is checked as you type it by the
validator an Add runs, with what the catalog would still ask of a new
entry said beside it. What a field cannot say (a sign-in's flow, an
agent's launch words, a signed download) is edited in **Advanced: edit the
manifest as text**, which is the same manifest: a key the form does not
draw is kept exactly as written.

The builder installs nothing. It hands you two things:

1. **Download the pack's files**: a zip of `bbtool.json` (or `bbapp.json`
   and `compose.yml`) and the scripts typed into the form. Unpack it into
   a repository of your own, at its root or in one folder, and push.
2. **Download the pointer**, once you have typed the repository, the
   folder and the commit you pushed: one small JSON file that says where
   the pack is.

```json
{"aeriepack": 1,
 "repository": "https://github.com/you/hexkit-pack",
 "path": "",
 "commit": "0123456789abcdef0123456789abcdef01234567",
 "manifest": {"name": "hexkit", "label": "Hex kit"},
 "builder": {"kind": "pack", "files": {"install.sh": "#!/bin/sh\n"}}}
```

`manifest` is the builder's copy of what was typed, and `builder` its own
state (what the pack is, and the scripts), so **Open a file** in the
builder, or the file dropped on it, opens the form as it was. A
`bbtool.json` or a `bbapp.json` opens there the same way. The file is at
most 256 KB.

**Add your own** takes the pointer beside the repository field (**Choose a
pointer file**). It fills the repository, the folder and the commit, and
the look is the one a typed address gets, at that commit. The file is read
as data: its repository passes the rule a typed address does, and nothing
in it is kept, installed or run. Where its copy of the manifest is not the
repository's at that commit, the dialog says which keys differ before
**Add**, and what Add keeps is the repository's.

A sideloaded pack kept from a public `https` repository has, in its
card's **Details**, **Submit to the catalog**, which opens the catalog's
submission form with its repository and folder filled in, and **Download
the pointer**, the file that form takes as an attachment
([Submitting to the catalog](submitting.md)). A sideloaded Docker app kept
by its address has the same two.

### An install's receipt

A pack is kept at a commit, and that pins the pack's own files: its
manifest, its install script, its verbs. What the install script then
downloads comes from wherever it says, and the commit says nothing about
it. So every install of a pack on a node leaves a receipt: the manifest
commit it was installed from, when, and the sha256 of every file that
landed, with one hash over them all. The pack's page on **Installed** says
it (`Installed 13 Nov from manifest 1a2b3c4d5e6f: 214 files, 48.0 MB,
receipt 9f8e7d6c5b4a`), the whole list is beside the pack on the node
(`.bb-receipt` in its directory), and the node's store keeps a line for
every install it has made (`.bb-receipts`), which a remove and a reinstall
leave alone. A toolchain AerieOS ships leaves one too when its row
[declares its downloads](#declared-downloads), under the sha256 its own
download was held to in the commit's place.

The page says three more things when the receipt shows them:

- **The copy is from an earlier manifest** than the one kept now: a
  Manifest update was taken and this node still holds what the earlier one
  installed. Remove it there and install it again.
- **The same manifest left other files there the time before**: something
  its install fetches has changed since.
- **The same manifest left other files on another node**: something its
  install fetches is not pinned, the latest of something being the usual
  reason.

A receipt leaves out git's own directory, AerieOS's marks and compiled
python, which carries the moment it was compiled. It records what landed;
it does not stop an install. A pack installed before receipts were kept
has none until it is installed again.

### Declared downloads

A receipt says what landed. An entry can also say beforehand what it will
download, and then nothing else can arrive. One rule covers everything
AerieOS installs from somewhere else, a toolchain it ships and anybody's
pack alike:

**Whatever an entry fetches is held to something the entry itself
carries.** The entry is held in turn by the commit it is kept at, the
catalog's signed index or the signed release, so what holds a download is
never the word of the place it comes from on the day of the install. It is
one of three things: the sha256 of the exact file, its publisher's
signature under a key the entry carries, or, for a repository, a commit.
Nothing in AerieOS knows a vendor by name; a download that moves is moved
in the entry.

In a manifest each download is a row of `install.fetch`: the address it
comes from, the file inside the pack it is kept as, and what holds it.

A download lands inside the pack's own directory, on the node's toolchain
store. A step that puts one in its place moves it (`mv`) or unpacks it; it
does not copy it (`cp`) to another place in the same directory. A store is
often a network share, and on some of them a copy made from one file of the
share to another leaves both held open on the file server for a while, so
the step's own clean-up, or a later removal, ends on a directory that is
not empty.

**A pinned download, one per platform.** The sha256 of what the address
answers, and the platform the file is for:

```json
"format": 5,
"install": {
  "fetch": [
    {"url": "https://github.com/quill-prose/quill/releases/download/v3.1.0/quill-3.1.0-linux-x64.tar.gz",
     "sha256": "2c26b46b68ffc68ff99b453c1d30413413422d706483bfa0f98a5e886266e7ae",
     "to": "dl/quill.tar.gz",
     "platform": "linux/amd64"},
    {"url": "https://github.com/quill-prose/quill/releases/download/v3.1.0/quill-3.1.0-linux-arm64.tar.gz",
     "sha256": "fcde2b2edba56bf408601fb721fe9b5c338d10ee429ea04fae5511b68fbf8fb9",
     "to": "dl/quill.tar.gz",
     "platform": "linux/arm64"}
  ],
  "steps": [["sh", "{dir}/install.sh"]]
}
```

A download that names a `platform` is fetched on that platform alone:
`linux/amd64`, `linux/arm64`, `darwin/amd64`, `darwin/arm64`, or `linux/*`
or `darwin/*` for any architecture of a system. A download built against
musl and not glibc says `linux-musl/amd64`, `linux-musl/arm64` or
`linux-musl/*`, which a download's `platform` takes and a manifest's
`platforms` does not: a pack says where it works by system and
architecture, and each of its downloads may say which build it is. One
that names none is for every platform. Two
whose platforms can never be the same machine may be kept under one name,
as above, so the install script reads one path. A download with a `sha256`
and no `platform` is all pack format 3 asks for; `platform` is format 5's.

**A download held by its publisher's signature.** Where a publisher signs
its releases, the signature holds the file in the sha256's place, and the
pack carries the key:

```json
"format": 5,
"install": {
  "fetch": [
    {"url": "https://downloads.tern.example.org/{version}/tern-{version}-linux.tar.xz",
     "version": "2.4.0",
     "to": "dl/tern.tar.xz",
     "signed": {"sig": "https://downloads.tern.example.org/{version}/tern-{version}-linux.tar.xz.sig", "keys": "tern.asc"}}
  ],
  "keyring": {
    "tern.asc": "-----BEGIN PGP PUBLIC KEY BLOCK-----\n\nmDMEaw...\n-----END PGP PUBLIC KEY BLOCK-----\n"
  },
  "steps": [["sh", "{dir}/install.sh"]]
}
```

A row says exactly one of `sha256` and `signed`. `sig` is the address of
the detached signature and `keys` a plain file name in `install.keyring`,
which maps up to four names to an armored public key of at most 32 KB
each. AerieOS checks the file with `gpgv` against that key and no other,
never a keyring of the machine's. A publisher's key that changes is a new
commit of the pack, and no release of AerieOS.

A signature says who published a file, never which release it is: every
build that publisher ever signed passes it, an older one included. So a
signed download names the version it is in `version`, filled into
`{version}` in its address and its signature's, and one at an address
that does not take a version reads `open`: what arrives is whatever the
publisher serves that day. A version moves the way a pin does, in a new
commit of the pack.

**An installer that keeps the network.** Some installers download the rest
by themselves: a language's own installer fetching its compiler, a package
manager fetching packages. The installer is pinned like any download, and
the pack says in one sentence what it then downloads and from where:

```json
"format": 5,
"install": {
  "fetch": [
    {"url": "https://get.kestrel.example.org/1.8.0/kestrel-up.sh",
     "sha256": "60303ae22b998861bce3b28f33eec1be758a213c86c93c076dbe9f558c11c752",
     "to": "dl/kestrel-up.sh"}
  ],
  "online": "Its installer, kestrel-up, downloads the compiler and the standard library for this machine from releases.kestrel.example.org.",
  "steps": [["sh", "{dir}/dl/kestrel-up.sh", "--prefix", "{dir}", "--version", "1.8.0"]]
}
```

With `online`, what the pack declares is still fetched and checked first,
and its steps then keep the network; the job, the receipt (`.bb-receipt`,
and `.bb-net` beside it) and the pack's entry say so in the pack's own
sentence. Without it, a pack that declares its downloads runs its steps
with no network. `online` is the one way to keep it. A node tells the
controller that an install kept the network, with the sentence.

**A pack that downloads nothing.** A pack whose steps only build from what
its repository carries says so with an empty list, and its steps and its
verify then run with no network like any other declared pack's:

```json
"format": 5,
"install": {
  "fetch": [],
  "steps": [["sh", "{dir}/build.sh"]]
}
```

That is pack format 5's. Before it an empty list declared nothing, and a
manifest of an earlier format that has one means what it meant: its steps
run with the network. A pack that leaves `fetch` out says nothing of what
its steps download.

**What a package manager installs.** A step that runs `pip install` or
`npm install` downloads whatever the manager resolves that day, which is
held to nothing. So the files it would install are declared like any
other download, and the step installs from where they landed, with no
index and no network. Two things make that practical. The manifest says
what it asks the manager for, as data (`install.lock`), so the set can be
found again when it moves; and the downloads of that set are kept under a
directory of the lock's own (`to`), so they are replaced whole and the
pack's other downloads are left alone.

For pip, resolve once for each platform, with hashes, and for wheels
alone: a source distribution runs its own code at install, so a package
with no wheel for a platform is one to leave out or to build yourself.
`uv` does it without downloading anything, since the index states each
file's sha256:

```bash
uv pip compile requirements.in --python-version 3.12 \
   --python-platform x86_64-manylinux_2_28 --no-build --generate-hashes \
   -o requirements.txt
```

Commit `requirements.txt` to the pack's repository: it names each package
at its version, with the sha256 of that version's files. Declare the wheel
of each package for each platform you name, under the wheel's own file
name, which is how pip finds it:

```json
"format": 5,
"install": {
  "lock": [
    {"kind": "pip", "to": "dl/pip", "requirements": ["plover-tables[xlsx]"], "python": "3.12",
     "for": {"linux/amd64": "x86_64-manylinux_2_28", "linux/arm64": "aarch64-manylinux_2_28"}}
  ],
  "fetch": [
    {"url": "https://files.pythonhosted.org/packages/3a/7c/5d1f...3f2e/plover_tables-2.3.0-py3-none-any.whl",
     "sha256": "0b918943df0962bc7a1824c0555a389347b4febdc7cf9d1254406d80ce44e3f9",
     "to": "dl/pip/plover_tables-2.3.0-py3-none-any.whl"},
    {"url": "https://files.pythonhosted.org/packages/c4/58/8f1e...4b6d/fastcsv-1.9.2-cp312-cp312-manylinux_2_28_x86_64.whl",
     "sha256": "3d914f9348c9cc0ff8a79716700b9fcd4d2f3e711608004eb8f138bcba7f14d9",
     "to": "dl/pip/fastcsv-1.9.2-cp312-cp312-manylinux_2_28_x86_64.whl",
     "platform": "linux/amd64"},
    {"url": "https://files.pythonhosted.org/packages/6e/2a/0c9b...2f1a/fastcsv-1.9.2-cp312-cp312-manylinux_2_28_aarch64.whl",
     "sha256": "73475cb40a568e8da8a045ced110137e159f890ac4da883b6b17dc651b3a8049",
     "to": "dl/pip/fastcsv-1.9.2-cp312-cp312-manylinux_2_28_aarch64.whl",
     "platform": "linux/arm64"}
  ],
  "steps": [["sh", "{dir}/install.sh"]]
}
```

and `install.sh` installs from that directory alone, with the hashes
required:

```sh
python3 -m venv "$here/venv"
"$here/venv/bin/pip" install --no-index --find-links "$here/dl/pip" \
    --require-hashes -r "$here/requirements.txt"
```

A pure wheel (`py3-none-any`) is one download for every platform; a built
one is a download a platform, each under its own name. `lock` names the
manager (`kind`), the directory its downloads are kept in (`to`), what the
manager is asked for (`requirements`, each one line that starts with a
name) and, for pip, the Python it installs for (`python`) and the platforms
it is resolved for (`for`: each platform with the resolver's own name for
it). An entry may have up to four locks, none inside another's directory.
An install reads none of it: it fetches what `fetch` says. The lock is for
whoever moves the pins, and for a reviewer to see what the files are the
resolution of.

For npm the shape is the same. `npm install --package-lock-only` writes
`package-lock.json`, which names every package's tarball and its
integrity; commit it with `package.json`, declare each tarball under the
lock's directory (the registry states a sha512, so hash each file for its
sha256), name a package for one system or processor (`os`, `cpu` in the
lock) with its `platform`, and have the step install from them with
npm's own word that it is offline:

```json
"lock": [{"kind": "npm", "to": "dl/npm", "requirements": ["gannet"]}]
```

```sh
cache="$(mktemp -d)"
npm cache add --cache "$cache" "$here"/dl/npm/*.tgz
npm ci --offline --cache "$cache" --ignore-scripts --prefix "$here"
```

`npm ci` installs exactly the lock's tree and holds each tarball to the
lock's integrity again; `--ignore-scripts` keeps a package's own install
script from running. Anything a package's script would have downloaded (a
browser, a prebuilt binary) is a declared download of its own, or the
pack's `online` sentence.

A toolchain AerieOS ships says the same in its row (`source.lock`), and
`tools/pins.py` writes the lock's downloads for it: it asks `uv` or `npm`
what the requirements resolve to for each platform the row names, writes
each file as a declared download, and writes the requirements or the lock
the step reads into the row itself (`source.files`: up to eight small text
files, 96 KB together, which AerieOS writes into the row's directory before
its steps; a row has no repository to keep them in, which is why a pack has
no such key). An entry may declare up to 256 downloads, and a shipped row's
recipe may be 192 KB: what a tool with a couple of hundred packages under
it asks for.

**What a node does with them.** AerieOS fetches each download itself, over
`https` alone, before anything of the pack runs, and holds it to its sha256
or its signature; one that answers another file stops the install, naming
what it expected and what it got, and leaves nothing installed. The files
are then where `to` says, inside the pack, and the install steps and the
verify command run with no network where the node can cut it (below): a step that tries to fetch anything
else fails, and the job says it ran with no network. So a pinned commit
pins everything the install brings, and a newer version of the tool is a
new commit of the pack with a new address and a new sha256, which a
Manifest update shows.

**Look** lists what a pack declares before it is added, or says that it
declares none.

**Where its steps run.** A pack's install steps and its verify command run
as the account a node's jobs run as, which is the account the whole
toolchain store belongs to. On a node the provisioner set up (its agent
root, its jobs an account of their own) they are given a view of the
machine of their own: the pack's own folder is the one place
they write, every other tool in the store and the rest of the disk is
read-only to them, that account's home, the workspace and AerieOS's own
state are empty folders, `/tmp` is a fresh one, and they see no process but
their own. So a step cannot change another tool, read a sign-in, or leave
something running. The view is the same whether or not the steps keep the
network. What a step may still do there is read what any account on the
machine can read. A node says which it does before anything is installed,
and **Look** repeats it for the node the page is on: that the pack's steps
run in a view of their own there, or that the node gives them none, with
the Docker access its job account has where it has any. The job says which it was, and the pack's receipt in the
Library keeps it: **its steps ran in a view of their own**, or, on a node
that makes none (an agent that is not root, a controller's own
container, or a machine that refuses the namespaces), that they ran **as the node's job account, with its files
in reach**. A step that needs to write outside its own folder fails in the
view: a pack installs into its folder and nowhere else.

**The three words.** What an entry's downloads are held to comes down to
one word, worked out from the entry alone, the same way for a shipped
toolchain, an official pack, a vetted one and one you sideload:

- **pinned**: every download it makes is a pin, a publisher's signature
  under a key it carries for the version it names, or a commit, and its
  steps run with no network.
- **installer**: the same for everything it declares, and it says `online`:
  its pinned installer downloads the rest from its vendor. The word comes
  with the entry's sentence.
- **open**: anything else, with the part that is held to nothing: a
  download checked only against what its own origin says that day or not
  checked at all, a repository at a branch with no commit, or steps that
  run with the network and no declared reason (a pack with install steps
  that leaves `install.fetch` out).

`/api/toolchains` answers it for every row as `held` (`word` and `why`),
the Library's rows pass it on, and **Look** answers it for a pack before it
is added. An entry of the catalog's index says the word too (`held`, and
with `installer` the manifest's sentence as `online`), so the card of a
pack or an app not kept here yet says it before anything is fetched: its
row carries `held` the same way, the `why` an installer's own sentence,
and for `open` one sentence that says something is held to nothing, with
the part named once the pack is looked at. Beside it each answers the entry's declared downloads as
`downloads`, a row a download: the file it is kept as (`to`), its address
(`url`), how it is held (`held`: `sha256` with the digest in `sha256`, or
`signed` with the keys' name in `keys` and the signature's address in
`sig`) and the `platform` it is for, empty for every one. An installed
row's receipt lists the ones its node fetched, and what its steps ran with
(`net`: `cut`, `open`, or `online` with the entry's sentence as `why`). A
coding agent's row answers `held` and `downloads` the same way, from its
recipe, and beside them `pinned`: the version the recipe installs where its
program is one of its downloads, empty otherwise. Its `latest` is then that
version, since it is what an install brings, and `vendor_latest` the newest
its vendor names.

**A toolchain AerieOS ships** says the same things in its row's `source`
(`config/toolchains.json`), whatever its kind: `fetch`, `keyring` and
`online` as above, and for its own download a checksum of kind `pin`:

```json
"source": {
  "kind": "tarball",
  "url": {"linux/amd64": "https://github.com/osprey-build/osprey/releases/download/{version}/osprey-{version}-linux-x64.tar.gz",
          "linux/arm64": "https://github.com/osprey-build/osprey/releases/download/{version}/osprey-{version}-linux-arm64.tar.gz"},
  "version": {"resolver": "github-release", "repo": "osprey-build/osprey"},
  "checksum": {"from": "pin", "version": "v4.2.0",
               "sha256": {"linux/amd64": "2c624232cdd221771294dfbb310aca000a0df6ac8b66b696d90ef06fdefb64a3",
                          "linux/arm64": "19581e27de7ced00ff1ce50b2047e7a567c76b1cbaebabe5ef03f7c3017bb5b7"}},
  "strip": 1,
  "verify": ["{dir}/bin/osprey", "--version"]
}
```

A row whose own download is held to something it carries, a pin as here or
its publisher's signature (the `signature` checksum kind, or `file` with
`signed`) for the version its `checksum.version` names and its `url` takes
as `{version}`, has said by that alone what arrives: everything it runs after
its download, its installer's run, its follow-up steps, a warm-up and its
verify, runs with no network, and `online` is the one way to keep it. It
need not say `offline: true`; a row that does, or a command or a
repository that downloads nothing more and says it, is cut the same way. A
row whose download is checked only against what its own origin says that
day, or not at all, is installed as it always was, and reads `open`.

A pinned row installs the pinned version from the address made from it and
asks nobody what is newest: `version` stays in the row as how a newer one
is found, and is not read by an install. The digest is one per platform,
keyed as `url` is, or a single string where one file serves every
platform; a machine the pin names no digest for is told the row offers no
pinned download for it. `aerie toolchains check` offers the pinned version
for such a row, and an update is the pin moving in the row. A row's keys
are read from its own `keyring` first and from `config/release-keys/`
otherwise, for a declared download's `signed` and for the `signature` and
`file` checksum kinds alike. What a row declares is fetched before anything
of the row runs: after a tarball is checked and unpacked, after a script's
installer is checked and before it runs, after a repository's checkout,
and before a command; the installer, the follow-up steps, a warm-up and
the verify then run with no network, or with it where the row says
`online`.

**A coding agent's pack** says its install the same way, one of AerieOS's
own included: its downloads under `install.fetch`, its `steps` and its
`verify`, with its program put on a session's `PATH` by `layout.bin`. A
pack whose program is the download itself (a release's file or archive for
each platform, unpacked into place by a script the pack carries) needs no
vendor's installer at all: it says no `online`, its steps run with no
network, and it reads `pinned`. The five AerieOS carries are written this
way ([agents.md](agents.md#how-an-agent-is-installed)).

**How a pin moves.** An install never asks a vendor what is newest: it
takes the pin. A newer version arrives as a change to the entry, proposed
by a tool (`tools/pins.py` for the rows AerieOS ships:
[Moving a pin](toolchains.md#moving-a-pin)) and reviewed like any other
change. How the tool finds the newer version is the entry's own data too,
so nothing in the tool knows a vendor. It is read by the tool and by no
install:

- A pin may say `found`: how the new file's digest is learned from its
  publisher's own statement without downloading it, written as a checksum
  that asks the origin is (`{"from": "go-json"}`, `{"from": "file", "url":
  "{url}.sha256"}`, `{"from": "github-asset"}`). Where the publisher states
  no sha256 (a sha1, a sha512, or nothing), the tool downloads the file and
  hashes it itself, holding it to what the publisher does state. The row's
  `version` resolver says how the newest version is found.
- A declared download may say the `version` it is, which fills `{version}`
  in its `url` and in its signature's address, with nobody asked. The name
  it is kept as (`to`) takes no version: the steps read one path whatever
  the version is, so a pin that moves changes a version and a digest and
  nothing else. Beside it, `track` says how a newer version is found, in the
  shape of a row's `version`, and `found` how its digest is learned.
  Downloads that say the same `track` (one tool's file for each platform)
  move together to one version:

  ```json
  {"url": "https://github.com/heron-schema/heron/releases/download/v{version}/heron-{version}-linux-x64.tar.gz",
   "version": "2.7.1",
   "sha256": "4b227777d4dd1fc61c6f884f48641d02b4d121d3fd328cb08b5531fcacdabf8a",
   "to": "dl/heron.tar.gz",
   "platform": "linux/amd64",
   "track": {"resolver": "github-release", "repo": "heron-schema/heron", "trim_prefix": "v"},
   "found": {"from": "github-asset"}}
  ```

- A download with no version in its address, a vendor's one moving file,
  has nothing to track. It is pinned by its digest and refused on the day
  the vendor changes it; the tool says that the bytes moved, and re-pins
  them.
- A repository a row is cloned from is pinned by `source.commit`, and
  `source.track` says how the commit to pin is found: `{"resolver":
  "git-tag", "match": "^\\d+\\.\\d+\\.\\d+$"}` for the newest tag the
  pattern matches, by version order, or `{"resolver": "git-branch",
  "branch": "stable"}` for a branch's head. The checkout is fetched by the
  commit's hash. A tool that reads its own version off its tag finds none in
  such a checkout, so the row may name the tag (`source.tag`), fetched by
  name and kept only where it is at the pinned commit; one that has moved
  off it installs nothing. With `source.branch` the checkout is called that
  branch and follows the address it came from.

The resolvers that find a version: `text` (a file whose first line is the
version), `match` (a document and a pattern whose first group is the
version), `github-release` (the release GitHub calls latest, or, with
`tag`, `settled` and `asset`, the newest whose tag matches, that has been
out that many days, and the file in it whose name matches, one pattern per
platform; with `asset` alone, the file in the latest release whose name
matches), `node-index`, `zig-index`, `git-tag` and `git-branch`. A
resolver that supplies the file's address itself (`zig-index`, a
`github-release` with `asset`) has the tool write that address into the row
beside the digest.

The cut is a network namespace of the step's own, and a mount namespace
with an empty folder over `/run`: a network namespace alone leaves every
socket on the disk in reach, and the system bus's and systemd-resolved's
there, which any account may write, look names up past it. The account a
node's jobs run as makes both itself where the machine lets an account do
that. Where it does not (a distribution that keeps user namespaces from
unprivileged accounts), a managed node's agent makes them: it installs a
small root helper, `bb-netcut`, with one sudo rule that lets the job account
run it, and the helper makes the namespaces and runs the step as that
account again, never as root, with none of its other groups. Where `/run`
cannot be covered, the step still runs with no network of its own, and
counts as run with the network: the job and the pack's page on Installed
say so. A node that can do neither (its agent is not root, or it runs in a
container that forbids namespaces) still installs the pack: its downloads
are fetched and checked the same way, its steps run with the network, and
the job and the pack's page on Installed say so. Sockets outside `/run`
(an X server's under `/tmp`, an account database daemon's under
`/var/lib`) stay in a step's reach.

A coding agent's install is cut the same way, since it is a pack's install
like any other.

The cut stops an install step from fetching what the manifest does not
name. It is not a sandbox: a step still runs as the job account (a coding
agent's as the session account), with that account's files.

### Images by digest

A container image is held as a download is: by the digest of what is
pulled. An image reference may carry it, `name:tag@sha256:` and the 64 hex
digits of the manifest's digest. A node then pulls and runs that manifest,
whatever the registry serves under the tag later; the tag beside it is what
a person reads. For an image built for several platforms the digest is the
manifest list's, which covers every platform the list names, so one
reference serves an amd64 node and an arm64 one.

From pack format 5 a Docker app names every image in its `compose.yml`
this way, and one that does not is refused with the image named. An app
written in an earlier format means what it meant: each image pinned to a
tag that is not `latest`. A compose file of your own is held to the same
two: a digest, or a tag that is not `latest`. An app whose every image has
its digest reads **pinned**, as a tool whose every download is held does,
and its entry in the index says so, so its card does before it is kept.

AerieOS's own services are held the same way: the model router, nginx, the
Scanners and k3s each name every image they run in their entry's `images`, a
name of the service's own for each and the image as `name:tag@sha256:...`,
written from the one file that holds them
(`scripts/dashboard/service-images.json`). `images` is an official service
pack's alone. `tools/pins.py` proposes a moved digest for a service's
images and for a compose file's, asking the registry each image names
([Moving a pin](toolchains.md#moving-a-pin)).

## Official packs and agent packs

Everything AerieOS ships is a pack in this same format too: under
`packs/official/` one `bbtool.json` per shipped toolchain, carrying the
recipe `config/toolchains.json` has for it under `shipped` (where it is
fetched from, how it is verified, the system packages it needs), under
`packs/services/` one per service AerieOS deploys (the model router, nginx,
the scanners). No coding agent comes with AerieOS: each is a whole pack
of the catalog's, with its install, its layout and its `agent`, written by
hand in the catalog's `packs/agents/`. All carry `"tier": "official"`; a pack
you add is `url`, and a pack from the vetted catalog takes the tier its
index entry says (the Library reads official and `aerie` as Packaged by Aerie).
The word in the manifest is not what makes a pack official: AerieOS reads
one as official only where it holds the manifest as its own (written from
its tables, carried in its own image, or at the pin the signed index names
official). A pack you add by its address, paste or upload that says
`"tier": "official"` is refused with that said; leave `tier` out.
An agent whose manifest cannot name how it takes the guards is
not a pack and is not listed. The toolchains' and the services' files are
written from the tables by `tools/packs-export.py --write`, and `aerie
lint` fails when they drift, so the format is one.

A coding agent's official pack is no different from anybody's
([A coding agent of your own](#a-coding-agent-of-your-own)): an install
keeps it from the catalog when a person installs it from the Library, and
a later pin by Software update
([agents.md](agents.md#where-an-agent-comes-from)). The official folders
live in the catalog repository (`packs/official/NAME` and `packs/services/NAME`
written there by `tools/packs-export.py --catalog DIR`, `packs/agents/NAME`
kept there by hand), and its index
pins every one of them at tier official to the catalog's own commit
(`--catalog DIR --index`, then the maintainer signs), so the catalog is the
one list of everything official and an install's Library shows each once.

### A coding agent of your own

A coding agent is a pack: the catalog's and one you write are the same
manifest, read by the same code. Its `agent` block is an adapter
of data, never code: it says how AerieOS starts the agent, hands it the
briefing and holds it to the guards. The pack installs the agent's program
like any pack (its `install` steps, its `layout.bin` on `PATH`), and a
catalog update updates it. What that install downloads is held as every
pack's is ([Declared downloads](#declared-downloads)). The block below is
the `agent` part alone; a whole manifest, with its install, is the worked
example in [Submitting to the catalog](submitting.md#a-coding-agent).

```json
"agent": {
  "name": "Kite", "product": "Kite CLI", "provider": "Kite Labs",
  "command": "kite",
  "briefing": {"how": "flag-text", "flag": "--rules"},
  "hooks": {"file": ".kite/hooks/{slug}.json", "shape": "grouped", "payload": "camel",
            "events": {"pre": "PreToolUse", "prompt": "UserPromptSubmit", "stop": "Stop",
                       "recall": "PostCompact", "asking": "PermissionRequest"},
            "tools": {"shell": ["run_command"], "edit": ["edit_file"]}},
  "env": {"KITE_DISABLE_AUTOUPDATER": "1"},
  "respawn": ["-c"],
  "first_prompt": {"how": "after-dashdash"},
  "signin": {"file": ".kite/auth.json", "env": "KITE_API_KEY", "login": ["kite", "login"]},
  "transcripts": {"dir": ".kite/sessions", "file": "{session}/log.jsonl", "session_key": "sessionId"},
  "models": ["kite-1", "kite-1-mini"], "model_flag": "--model"
}
```

**Every path an agent names under the account's home is inside its own
folder there.** The folder is the one its `hooks.home` or its
`transcripts.dir` is in (`.kite` of `.kite/sessions`, `.config/kite` under a
folder programs share), or the one its hooks file is inside. Its rules
file, its sign-in, its MCP file, its plugins and a view's own folder are
each in it; the one exception is a file a program keeps beside its folder
under its name (`.kite.json` beside `.kite`). A manifest that names a file
anywhere else (`.ssh/config`, `.bashrc`, another program's folder), or
writes a path read under `hooks.home` with that home in front, is refused
at install with the path named.

| Key | What it says |
|---|---|
| `name`, `product`, `provider` | What the page calls it (Start, the dock, the Library card). |
| `command` | The program a session runs, on `PATH` from the pack's own `layout.bin`. |
| `briefing` | How it takes AerieOS's briefing: `flag-text` (the text after `flag`), `flag-file` (the file's path after `flag`), `env-file` (a variable naming the file), `hook` (handed to the model by its own hooks, at its `start` event and again on the first prompt after a restart changed it; its `hooks.answers` says how, below) or `none`. |
| `hooks` | Its hooks file under the account's home, written by AerieOS at each start; `{slug}` in its name is AerieOS's own word (`aerieos`), where a home that has the file under an earlier word keeps it. `shape` is `grouped` (`{hooks: {EVENT: [{hooks: [{type, command, timeout}]}]}}`, as Claude Code, Codex CLI and Grok Build read) or `flat` (`{version: 1, hooks: {EVENT: [{type, bash, timeoutSec}]}}`, as Copilot CLI reads). `payload` is the fields its hooks send: `snake` (`tool_name`, `tool_input`, `session_id`) or `camel` (`toolName`, `toolInput`, `sessionId`). `events` names its own event for AerieOS's `pre` (before a tool), `prompt`, `stop`, and optionally `recall` (after a summary), `asking` (its permission prompt) and `start` (a conversation's start, for a briefing handed over by `hook`). `tools` adds its own names for a shell, an edit and a search where they are not the usual ones. `plan` lists its own tools that keep its list of what it is doing (framework 7.6, Claude Code's `TodoWrite`, Codex CLI's `update_plan`): while AerieOS is away a session may still use them, and still write under its own folders (its `home`, else the top folder of its `transcripts.dir`; that folder itself; and its `launch.view.tmp` under `/tmp`). An agent whose hooks are neither shape says its own as data: [A protocol of its own](#a-protocol-of-its-own). |
| `env` | Up to eight fixed words its sessions start with (an updater or telemetry off). Never a path, and each name held to [the one rule for a variable an entry sets](#a-variable-an-entry-sets). |
| `respawn` | The arguments that resume its newest conversation, when a session comes back. |
| `first_prompt` | How a new space's brief is handed over: after `--`, after a `flag`, or not at all. |
| `signin` | Where its sign-in is kept (`file`, under the account's home, or `env`, a variable such as an API key): with either, a session does not start until one is there. `login` is the command that starts its sign-in, and `flow` says how that sign-in goes, so the page can run it: [A sign-in from the page](#a-sign-in-from-the-page). |
| `transcripts` | Where its conversations are kept, so `aerie transcripts` and the Sessions view read them, and which payload field carries a session's id. |
| `models`, `model_flag` | What Start's model step offers, and the option a pick is handed over with. |
| `allow` | How it is told that a command needs no asking: `how` is `settings` (a rule in the settings file its session starts with, as Claude Code reads), `flag` (the option `flag` repeated with one rule each, as Grok Build's `--allow`), `rules-file` (a `file` under the account's home with one rule a line, as Codex CLI's execpolicy), `hook` (its own hook's answer before a tool approves each such verb typed alone, with no `rule`, where an agent's rules are in a settings file that is the person's own; its `hooks.answers.pre` gives the `approve`, or its hooks file is the `flat` shape, whose decision before a tool says it; 0.9.0-dev.7247 and earlier take `hook` only with the `approve`) or `none`, which may carry `says` (framework 5.4): one plain sentence a person reads on the agent's Installed page, why it is told nothing. `rule` is the agent's own rule for one command, with `{cmd}` (`aerie version`) or `{argv}` (`["aerie", "version"]`) where the command goes. AerieOS fills it once for each `aerie` verb its controller decides ([agents.md](agents.md#what-an-agent-need-not-ask-about)). Left out, the agent asks by its own judgment. |

`pre`, `prompt` and `stop` are required: an agent that cannot take the
guards is refused.

The pack's `name` is the one thing an agent's names are made from: its
sessions (`kite-myproject`, and `kite-myproject~2` for a second one), its
launcher, its branches and worktrees (`kite/ana`), the folder its
conversations are kept in and the record of what a session has been told.
So that no two agents can ever write over each other, whoever adds them:

- it is 2 to 16 lowercase letters and digits, with no dash, so the first
  dash of a session's name always ends the agent's;
- it is never the name of an agent AerieOS carries, nor a word AerieOS
  begins its own sessions with (`shell`, `ctr`, `node`, `owner`, `aerie`);
- an install holds one pack of a name, whichever address it came from;
- the files AerieOS writes for it under a person's home (`hooks.file`,
  `allow.file`) are its own: a pack that names one another agent here
  already uses is refused, with both named.

Its shell tool may also say how it runs a command in the background
(`hooks.background`, framework 7.6), since AerieOS refuses a build or a test
run that holds the session: `{"arg": "is_background"}` for an argument set to
true, `{"arg": "mode", "is": "async"}` for a word, `{"arg": "WaitMs", "most":
1000}` for a number at or under it, or `"always"`. Claude Code's says
`{"arg": "run_in_background"}`, and its guard, called from its own settings,
reads that the same way. An agent that does not say
is told the rule and its command runs: AerieOS never refuses an agent for
want of something it does not know it can do.

To try an agent of your own before
submitting it, turn on **Offer coding agents from packs added here** in
Controller settings, under Vetted catalog: a pack you added yourself then
offers its agent as a catalog pack's is offered, on this install alone.
With that off, as it starts, an agent is offered only from a pack the
vetted catalog pinned (or one of AerieOS's own): a pack added by its address
installs its program but never offers its agent, since the adapter decides
what runs in every session of it.

### Everything an agent's manifest can say

The block above is enough for an agent that takes a flag for its model and
resumes with one word. From pack format 6 an agent's manifest can say
everything one of AerieOS's own agents says, in the same words: every
agent's row is made from its manifest by one function, one writer turns
any row into a session's launcher, and nothing in AerieOS's code names an
agent. A manifest
says `launch`, or the older words it replaces (`env`, `briefing`,
`model_flag`, `respawn`, `first_prompt`), never both; the older words keep
meaning what they meant.

```json
"agent": {
  "name": "Dunlin", "product": "Dunlin CLI", "provider": "Dunlin Works", "command": "dunlin",
  "models": ["dunlin-2", "dunlin-2-mini"], "efforts": ["low", "high"],
  "hooks": {"file": "hooks/aerieos.json", "shape": "grouped", "payload": "snake",
            "home_env": "DUNLIN_HOME", "home": ".dunlin", "keep": "others",
            "events": {"pre": "PreToolUse", "prompt": "UserPromptSubmit", "stop": "Stop"},
            "log": {"from": "payload", "else": "sessions/{session}/log.jsonl"}},
  "launch": {
    "base": ["--no-update-check"],
    "model_args": ["--model", "{model}"],
    "effort_args": ["--set", "effort=\"{effort}\""],
    "env": {"DUNLIN_TELEMETRY": "off"},
    "briefing": {"how": "arg-json", "args": ["--set", "instructions={json}"]},
    "respawn": {"newest": "dunlin", "flag": "--resume", "else": ["--continue"]},
    "first_prompt": {"how": "flag", "flag": "-i"},
    "signed_in": {"env": ["DUNLIN_API_KEY"], "file": "auth.json", "field": ["account", "email"]},
    "resume": {"args": ["--resume", "{id}"],
               "store": {"find": "sessions", "path": "*/{id}/log.jsonl", "put": "sessions/{date}/{id}/log.jsonl"}},
    "trust": {"how": "toml-table", "file": "config.toml", "table": "folders", "line": "trusted = true"},
    "more_dirs": ["--add-dir", "{dir}"]
  }
}
```

| Key of `launch` | What it says |
|---|---|
| `base` | The words after its program on every start. `{project}` is the space's name. |
| `model_args`, `effort_args` | The words a picked model and effort are handed over with, `{model}` and `{effort}` where the pick goes. A pick is always one of the agent's own `models` or `efforts`. |
| `model_env` | For a program whose command line takes no model: the one variable of its own the pick is handed over in, its value with `{model}` once where the pick goes (`{"TOOL_CONFIG_CONTENT": "{\"model\":\"router/{model}\"}"}`). Set only for a pick of plain characters. |
| `env` | Up to eight fixed words its sessions start with, as `env` above. |
| `env_from` | Variables of its own filled from this start: `{dir}` (the session's own cache folder), `{tdir}` (where its conversations are kept for the tree), `{id}` (its id), and `{router_key}` for an agent whose models are the space's router's. |
| `own_server` | An option that keeps it from a background server shared between sessions, added where its `--help` lists it. |
| `briefing` | How it takes the briefing: `flag-file`, `flag-text`, `env-file` and `hook` as above; `arg-json` (the text as a JSON string inside one of `args`, at `{json}`); `dir-env` (a folder of its own named in `env`, the briefing a file there called `file`); or `none`. |
| `respawn` | How a session that comes back goes on: words (`["--continue"]`), or the newest conversation kept for the tree by its id after `flag` (`newest` is the folder under the tree's they are kept in, `else` the words when there is none). |
| `first_prompt` | As above. |
| `signed_in` | How it is known an account is signed in, refused positively only: `status` (its own command's status verb, with `out_squeezed` or `out_starts` for how its answer reads signed out), or `env` (variables any of which signs it in) and `file` under its home (with `field`, the keys down to what says who). |
| `resume` | How a conversation picked by its id is resumed: `args` with `{id}` and, where its program asks which directory a conversation recorded elsewhere goes on in, `{tree}` for the session's tree (framework 7.8, Codex CLI's `-C`); `same_tree` (true, framework 7.9) for a program that goes on with a conversation only in the tree it was recorded in whatever directory it is started in, so Resume opens it in the session of that tree and says which session to end when that one is running; and `store`, how its log is put back where its program looks when this machine has not got it: `at` (a path under its home), `find` (a folder searched for `name` or `path`, the log `put` there when missing, or `only_here` for one that resumes only where it ran), or `has` and `bring` (its own program asked, then told to import `{file}`). Without `resume` a session goes on with its newest only. |
| `trust` | How its trust-this-folder question is answered for a session's tree: `toml-table` (a table of `table` in `file`, holding `line`) or `json-list` (the list `key` in `file`). Added, never replacing what is there. |
| `more_dirs` | The option another folder to work in goes after, for a space of several repositories. |
| `view` | What a session's view keeps for it (pack format 7): `tmp`, the name of a folder of its own under `/tmp` that it keeps between the turns of one conversation, `{uid}` where the account's number goes, which a session started again finds where it was; and `own`, a folder inside its own folder under the account's home whose files it names by its process's number, which each session's view has for itself. |

Beside `launch`: `efforts` (what Start's effort step offers), `model_from`
(`list`, its own `models`, or `router`, the space's model router's),
`state_from` (`hooks`, beside which the node looks whether its screen goes on
changing, or `title` for a program that says working and waiting in its
pane's title), `title` (framework 7.6: the marks that program
sets at the head of its title, `working` the frames of its working mark and
`waiting` its waiting mark, each up to 8 single characters, and `fresh` the
words its title says before it has a task, which are no task: Claude Code's
`{"working": ["◐", "◓", "◑", "◒"], "waiting": ["✳"], "fresh": "Claude Code"}`),
`asking` (framework 8.13, for a program whose hooks have no `asking` event:
`title`, the marks its title starts with while it waits for its person's
answer, up to 8 single characters, `{"title": ["?"]}`, which AerieOS reads as
the session asking and says on the bell),
`pasted` (framework 7.6: how its input box starts the placeholder it shows
for a long line typed into it, which counts as that line's echo when AerieOS
types one in, Claude Code's `[Pasted text`), `log` (the shape of the conversation log its
program writes, which is how its conversations are read back: `messages`,
`rollout`, `events`, `acp`, `export` or `steps`, one row a step with each
tool call's result after it, from catalog framework 7.7), `page` (`guards` and `extras`, a
sentence each for its page on Installed), `mcp` (where it keeps an
account's MCP servers, read by name only) and `skills` (framework 7.11:
`dir`, the folder under the account's home its program reads agent skills
from, one inside its own folder or `.agents/skills`, the folder agents
share; a space's skills are bound there for its sessions,
[Agent skills](#agent-skills)) and `elsewhere` (framework 8.12, for a
program given its own tree alone: a setting of its own that lets it work
past it, which a session of a space of several repositories starts with.
`flag` is the option its settings go after and `json` up to 8 of them by
name, each true, false, a number or a plain word:
`{"flag": "--settings", "json": {"allowOutside": true}}`. AerieOS's own
walls still hold: its edits stay in the space's trees that are its own).
In `hooks`: `home_env` and
`home` (its own home, which `file`, `signed_in.file`, `resume.store` and
`trust.file` are then under: the folder the variable names when it is set,
else `home` under the account's), `keep` (`others` for a file a person's
own hooks stay in beside AerieOS's) and `log` (where a conversation's log
is: named by its hook's payload, `else` at a path under its home, or
searched for `under` a folder).

Every word is held to plain characters when the manifest is read and quoted
again where it is written: nothing a manifest says is ever a line of shell.
A key of `launch` AerieOS does not know is refused by name, since half of it
read would start an agent wrong. One beside it is passed over and named where
the manifest is checked, so a word a later release brings leaves the pack to
the releases before it.

### What only AerieOS's own may say

A few words name a part of AerieOS itself, and are held to an entry of
AerieOS's own tier, which the signed index says of a pin and a manifest
never says of itself: hooks carried in the agent's settings or in a plugin
of AerieOS's (`hooks.shape` `settings` and `plugin`, with
`hooks.matchers`), AerieOS's own script that answers a hooks' trust
(`launch.hook_trust`), a briefing written into a config AerieOS makes
(`launch.briefing.how` `config`), the space's own model setting
(`model_from` `space`), and a transcripts folder that is the agent's own
(`launch.resume.store.own`, `launch.trust.how` `own`, `hooks.log.from`
`own`). Everything else in this page is open to anybody's pack.

### A protocol of its own

`grouped`, `flat`, `snake` and `camel` are names for descriptions AerieOS
keeps. An agent whose hooks file, payload or answers are none of them
writes the description out, and nothing in AerieOS has to know the agent:
the next one with words of its own is a manifest in the catalog and no
release.

```json
"hooks": {
  "file": ".otter/settings.json",
  "document": {"under": ["agent", "hooks"], "keep": true, "with": {"schema": 3},
               "handler": {"run": "{command}", "limit": "{seconds}"},
               "entry": ["{handler}"],
               "entries": {"pre": [{"matcher": "*", "hooks": ["{handler}"]}]}},
  "payload": {"session": "ctx.id", "cwd": "ctx.dir", "tool": "call.tool", "input": "call.params",
              "prompt": "message", "stop_active": "again",
              "args": {"command": "script", "file": "target"}},
  "answers": {"pre":    {"refuse": {"ok": false, "why": "{reason}"}, "pass": {"ok": true}},
              "prompt": {"refuse": {"block": true, "message": "{reason}"}, "say": {"context": "{text}"}},
              "stop":   {"refuse": {"again": true, "because": "{reason}"}}},
  "events": {"pre": "before_tool", "prompt": "on_message", "stop": "on_done"},
  "tools": {"shell": ["terminal"], "edit": ["patch_file"]}
}
```

| Key | What it says |
|---|---|
| `document` | How its hooks file is laid out, in place of `shape`. `under` is the keys down to the object that maps an event to its hooks. `handler` is one hook, with `{command}` where AerieOS's call goes and `{seconds}` for the time it is given. `entry` is an event's value, with `{handler}` where the hook goes, and `entries` gives one of AerieOS's events (`pre`, `prompt`, ...) an entry of its own. `with` is keys the file carries at its top. `keep` is true where the file is not AerieOS's alone (the agent's settings, a hooks file a person's own hooks are in): everything else in it is kept and only what `under` names is replaced. |
| `payload` | Where its hooks' payload keeps each thing, in place of a named shape: `session`, `tool` and `input` (the tool's arguments) at least, and `cwd`, `prompt`, `stop_active` (a stop a hook already refused), `transcript` and `call` (the number of the call to its model, 0 opening a turn) where it has them. Each is a dotted path, or up to four tried in order. `args` adds its own names for a command, a file and a search pattern inside the tool's arguments. |
| `answers` | What it reads back, as JSON on stdout, for each event: `refuse` when a guard said no (`{reason}` is why), `pass` when the call goes on (`{}` when left out), `say` for words meant for the model (`{text}`: a rule's text, a note, the briefing) and, before a tool, `approve` for an `aerie` verb the controller decides. `pre`, `prompt` and `stop` each need a `refuse`: an agent that cannot be refused cannot take the guards. Without `answers` it is answered as its shape's agents are. |
| `prompt_fires` | `each-call` for an agent whose `prompt` event is raised before every call to its model rather than once for each thing a person sends: the hooks of a prompt then run on the first call of a turn alone. |

A template is JSON the agent reads, so what it may hold is narrow: keys
that are names, numbers, true and false, and strings that are one
placeholder, whole, or one plain word (`command`, `allow`, `*`). No string
in one can be a command line, a path or an address: the only command a
hooks file runs is AerieOS's own, in `{command}`'s place.

A manifest written with a named shape stays valid: the names are kept for
good, and mean what they meant. Describing a protocol this way is pack
format 2, so such a manifest says `"format": 2`.

### A sign-in from the page

An agent that signs in on a screen of its own (a menu, a link, a field for
a code) can only be signed in at a keyboard, in its session's terminal,
unless its pack says how the sign-in goes. With `signin.flow`, Sign in on
the agent's page of the Installed page runs it on the node and shows a
person the link and a field for the code, which is what a phone can use:

```json
"signin": {
  "login": ["kite"],
  "flow": {
    "answers": [{"when": "Select login method", "send": ""}],
    "url": "https://auth.example.com/oauth/",
    "prompt": "paste the authorization code",
    "refused": "Got an error",
    "kept": ".kite/oauth-token"
  }
}
```

| Key | What it says |
|---|---|
| `answers` | Up to four things its screen asks before the link: `when` is the plain words it shows, `send` the key or short word typed there (letters and digits, eight at most; empty for Enter alone). Enter follows each. |
| `url` | How the link it prints starts: `https`, its host, and as much of the path as never changes. The link is read whole however the program wraps it. A program that signs in at one of several hosts gives up to four, as a list (framework 2.2). |
| `prompt` | The words it waits at for the code the provider's page hands back. The page draws a field, and what a person pastes there is typed into the program. |
| `code_after` | In `prompt`'s place, for a flow where a person types a code on the provider's page: the words that code follows on its screen. The page shows the code, and nothing is typed back. |
| `refused` | The words it shows when it does not take the code. The flow ends then and the page says why in the program's own words; without it, a code that was not taken is noticed after two minutes. |
| `kept` | The file under the account's home its sign-in is kept in. Its arrival ends the flow, signed in; it is what says who is signed in on a node, it is sealed where a node seals sign-ins, and a sign-out removes it. |
| `logout` | Its own sign-out command, where it has one (`["kite", "logout"]`); the kept file is removed after it. |
| `forget` | In `logout`'s place, for a program with no sign-out command whose sign-in sits in a file of its settings: `{"keys": ["user"], "like": "token"}` takes those top-level keys, and any key that carries the word, out of the kept file (or the JSON file `file` names) and leaves the rest; the kept file is not removed (framework 2.2). |
| `who` | Where who is signed in is read, for the row that names them: `email` and `plan` are each the keys to follow in the kept file (`["account", "email"]`), a token met on the way opened to what it says of its holder; `file` names another JSON file under the home that says it, beside the kept one; `key` the keys to an API key, and `key_named` what the account is called then; `named` what it is called when the file names nobody. Left out, the address a token in the kept file names, else the provider's account (framework 2.2). |
| `ends` | `exit` for a program that ends itself once signed in (`kite login` that returns): the flow waits for it, and it is signed in when it exits clean. Left out, the flow ends when the kept file arrives and the program is ended then, which is for one that stays up on its own screens (framework 2.2). |

A program that keeps the same sign-in in other files as well names them
beside the flow, in `signin.also` (framework 8.12): up to four, under the
account's home and in the agent's own folder. Each is removed once `kept` is
sealed, as often as the program writes it, and on a sign-out.

A program that reads the sign-in it keeps only where another file of its own
stands beside it names that file in `signin.present` (framework 8.14): up to
four, under the account's home and in the agent's own folder, none of them
`kept` or one of `signin.also`. Each is made empty, the account's own, before
the program is asked whether it is signed in, before it signs in and before a
session runs it, and is left as it is where it stands already. It is for a
marker a program once wrote at sign-in and now only looks for: without it, an
account signed in under the earlier version reads as signed out after an
update, with its sign-in there.

Every agent signs in this way: one pair of node jobs (`agent-login`,
`agent-logout`) is told which agent, and one driver on the node runs that
agent's sign-in from its manifest's flow. An agent that describes no flow
signs in in its own session's terminal.

Nothing in a flow is a pattern or a command line: the words are plain ones,
compared without their spaces or case, and the only program run is the
agent's own. The program is started in an empty folder of the account's,
on a terminal wide enough that a link stays on one row, and is ended once
its sign-in is kept: whatever it asks after that (a color scheme, its
terms, whether a folder is trusted) is the person's own to answer, in
their first session. The code a person pastes is typed into the program
and never written to the job's log.

`flow` is framework 2.1's ([the framework's version](#the-frameworks-version)),
so a manifest that describes one says `"framework": "2.1"`. An AerieOS from
before it leaves the flow out, and the agent signs in in its terminal there
as it did.

## The format, and what it promises

Everything a catalog entry can be is written in one format: a tool pack's
`bbtool.json`, a Docker app's `bbapp.json` and `compose.yml`, a coding
agent's adapter. The format has a number, and the number keeps a promise to
whoever writes a pack:

- **The format only grows.** A manifest that is valid at one number is
  valid at every later one, and means what it meant. Nothing already in the
  catalog is rewritten because something was added beside it, and you never
  have to follow AerieOS's releases to keep a pack working.
- **A manifest says the number it needs** (`format`), and its entry in the
  catalog's signed index repeats it. An AerieOS that reads that number takes
  the pack; one too old for it lists the card with what it needs (Needs
  AerieOS 0.10.0 or newer) and fetches nothing. It never guesses at a
  format it has not met.
- **Adding something to the catalog needs no release of AerieOS** as long
  as it is written in a format installs already read: a tool, a Docker app,
  a coding agent with words of its own are each a signed commit to the
  catalog.
- **A pack that moves to a newer format keeps serving the installs that
  read the one before.** Its entry keeps the pin of the manifest written in
  the earlier format beside the new one, and each install is offered the
  newest it reads ([An entry's older pins](#an-entrys-older-pins)).

### The framework's version

The framework has a version of its own, apart from AerieOS's, and it moves
whenever the framework changes. It is two numbers, written `X.Y`:

- **X is the format.** It moves when an AerieOS that does not read it could
  not run the entry at all. Such an install lists the card with what it
  needs and fetches nothing.
- **Y moves when something is added** that an AerieOS from before it simply
  leaves out, the rest meaning what it meant. An entry that uses it is still
  taken by every install that took it before, minus the new part. Y never
  goes back: after 2.1 comes 2.2, or 3.2 if X moves first.

A manifest says both, in two keys:

```json
"format": 2,
"framework": "2.1"
```

`format` is the least X an install must read to run the pack, a whole
number (left out, it is 1). `framework` is the version the manifest is
written for; left out, it is the format's first, `X.0`. What a manifest
uses has to be in the version it says: a manifest that names a `maker`
says `"framework": "2.1"` or later, and the check tells you so when it does
not. So the number on a manifest is what an AerieOS has to know to do all
of it, and a card written for a later version than an install reads says
on its Details what that install leaves out.

**Which numbers to say.** Say in `format` the highest pack format of
anything the manifest uses, and in `framework` the version of the newest
thing it uses, from the table below. The check names the number when
either is too low. Of `framework` only the second number is compared, and
it never resets, so what 2.1 brought is in 5.1 and in 7.11 alike. That is
why a manifest may say a pair the table has no row for: the packs AerieOS
writes from its own tables say `"framework": "5.1"`, which is pack format 5
with nothing newer than 2.1's `maker`. A first number below the manifest's
own `format` is refused. Where you are unsure, say the version of the
AerieOS you tried the pack on: a version higher than what the manifest
uses is never wrong.

| Version | What it added | An AerieOS from before it | First read by |
|---|---|---|---|
| 1.0 | Tool packs (install steps, layout, verbs, config, system packages), Docker apps, and a coding agent whose hooks are a named shape (`grouped` or `flat`, `snake` or `camel`). | | 0.9.0's first releases |
| 2.0 | A coding agent that describes its own hook protocol (`hooks.document`, `hooks.payload` as paths, `hooks.answers`), `prompt_fires`, the `start` event, and the briefing and the allow list handed over by `hook`. | Hides the entry: needs AerieOS 0.9.0 or newer. | 0.9.0 |
| 2.1 | A coding agent's sign-in as data (`signin.flow`), so its page runs it; who a tool is by (`maker`) and each maker's tool where a pack carries several (`credits`). | Takes the entry: the agent signs in in its session's terminal, and the card names nobody as the maker. | the releases after 0.9.0-dev.5284 |
| 2.2 | A sign-in whose program ends itself once signed in (`signin.flow.ends`), whose link may start in more than one way (`signin.flow.url` as a list), that says where who is signed in is read (`signin.flow.who`), and whose sign-out takes keys out of a settings file (`signin.flow.forget`). | Takes the entry and leaves such a flow out: the agent signs in in its session's terminal. | the releases after 0.9.0-dev.5284 |
| 3.2 | Declared downloads (`install.fetch`): every file an install takes from somewhere else, with its address and its sha256, fetched and checked by AerieOS before the install steps run, which then run with no network. | Hides the entry: needs the first AerieOS that reads pack format 3. | the releases after 0.9.0-dev.5341 |
| 4.2 | A Docker app that declares its own fields (`fields`: each the variable it fills, its label, its kind, a default, a line of help and whether it is required), drawn by New container as the app's panel; one on the machine's own network (`network`); one being replaced, with what to install in its place (`going`). | Hides the entry: needs the first AerieOS that reads pack format 4. | the releases after 0.9.0-dev.5341 |
| 5.2 | Every download held to something its entry carries ([Declared downloads](#declared-downloads)): a shipped toolchain's download pinned to the version and the sha256 of the exact file (`checksum` kind `pin`); declared downloads for every kind of source; one named for a platform (`platform`) or held by its publisher's signature (`signed`) under a key the entry carries (`keyring`); an installer that keeps the network, with the sentence that says what it downloads by itself (`online`); a pack's word that it downloads nothing (an empty `install.fetch`), which cuts its steps from the network; and how a newer pin is found, read by the tool that proposes one and by no install: a pin's `found`, a declared download's `version`, `track` and `found`, a repository's `track` and the `tag` its commit is fetched under, and the resolvers `match`, `git-tag` and `git-branch`; and what a package manager installs held the same way: what the entry asks pip or npm for (`lock`), each file of the set a declared download under the lock's directory, up to 256 downloads an entry, and the small files an install of them reads carried by a shipped row itself (`files`). | Hides the entry: needs the first AerieOS that reads pack format 5. A shipped toolchain's newer row that uses them is refused there, and its own row stays. | the releases after 0.9.0-dev.5641 |
| 5.3 | A tool that cannot run from a network share saying so in a sentence (`install.local_disk`, a shipped row's `source.local_disk`): a node whose toolchain store is a share keeps it on its own disk, mounted at its place in the store. | Takes the entry and leaves the sentence out: the tool installs into the store, share or not. | the releases after 0.9.0-dev.6168 |
| 5.4 | A coding agent that cannot be told which `aerie` verbs need no asking saying why in a sentence (`agent.allow.says` beside `how` `none`): its page on Installed shows the sentence, so an agent left asking is explained there and not in AerieOS's own code. | Takes the entry and leaves the sentence out: the agent asks, with no word of why. | the releases after 0.9.0-dev.6752 |
| 5.5 | What an entry is said in one word (`kind`: `agent`, `toolchain`, `pack`, `service` or `app`), which the Library's shelves, Update, the bell and Installed read in place of working it out from how the entry was delivered. What each version an entry has served changed, kept beside its manifest (`history.json`) and shown when a person updates, with where its maker's notes for a version are (`notes`). | Takes the entry and leaves these out: a pack that says `toolchain` is filed with the tool packs, and an update shows no notes. | the releases after 0.9.0-dev.6752 |
| 6.5 | A coding agent that says how it is launched in the words AerieOS's own agents are said in ([Everything an agent's manifest can say](#everything-an-agents-manifest-can-say): `agent.launch`, with `efforts`, `model_from`, `state_from`, `log`, `page`, `mcp` and where its hooks file lives, its name carrying the product's word as `{slug}`), and a toolchain somebody packs (`"kind": "toolchain"`) that names no verb. | Hides the entry: needs the AerieOS that reads format 6. An official agent's entry keeps its format 5 pin for the releases that read only that. | the releases after 0.9.0-dev.6752 |
| 7.5 | One of AerieOS's own coding agents written as anybody's is: a whole pack, installed by its own declared downloads and steps into a node's toolchain store (`install` and `layout` at its top), its `agent` in the words every pack's is, with the folder its conversations are kept in (`transcripts.dir`) standing alone where its log is found another way; and, for any coding agent, what a session's view keeps for it (`agent.launch.view`). | Hides the entry at this pin: an official agent's entry keeps its earlier pin for the releases that read only that, and an AerieOS that reads format 7 passes the earlier pin over and uses the pack it carries. | the release that follows 0.9.0-dev.6940 |
| 7.6 | A coding agent that says how its shell tool runs a command in the background (`agent.hooks.background`), so the rule that a build or a test run goes there is held for it; and its own tools that keep its list of what it is doing (`agent.hooks.plan`), which a session held while AerieOS is away may still use; and what its pane's title and its input box show (`agent.title`, `agent.pasted`), read for it where they were read for Claude Code alone. | Takes the entry and leaves these out: it refuses that agent's builds and tests as a run in the foreground, and a held session's plan is held by the list that release carries. | the release after 0.9.0-dev.7247 |
| 7.7 | A coding agent whose conversation log is written one row a step (`agent.log` `steps`: a person's input, the model's reply with its tool calls, and each call's result after it, as Gemini's Antigravity writes them), so its conversations are listed and resumed. | Takes the entry and leaves the log out: that agent's conversations are not listed or resumed there. | 0.9.0-dev.7369 |
| 7.8 | A coding agent whose resume words name the session's tree (`{tree}` in `agent.launch.resume.args`), for a program that otherwise asks at the keyboard which directory a conversation recorded in another goes on in, as Codex CLI does when a conversation moves between a person's sessions (`-C`). | Refuses that agent's manifest where `{tree}` stands, so the entry's earlier pin is the one it installs. | the release after 0.9.0-dev.7369 |
| 7.9 | A coding agent whose program goes on with a conversation only in the tree it was recorded in (`agent.launch.resume.same_tree`), as Grok's does: Resume opens such a conversation in the session whose tree it was recorded in, and a resume asked for in another is refused in a sentence. And an index whose pins carry their proofs (`proofs`, a pin's `proof`, an entry's `proven` pin): a pin nobody has proven is not listed, and an install stays on the entry's proven pin. | Refuses that agent's manifest where `same_tree` stands, so the entry's earlier pin is the one it installs; reads every pin as it did, proven or not. | the release after 0.9.0-dev.7385 |
| 7.10 | A toolchain or a tool pack that shows itself working (`use`: up to four real uses of it, each the files it starts from, the words it runs and what it prints, [Showing that it works](#showing-that-it-works)), run in an empty folder of a session after the install by the walk that proves an entry, where its `verify` says only that the tool is there. And a Docker app that says how to tell it is working (`check`: the port, the path and the statuses that mean it answers, a port that takes a connection, or a sentence for an app that answers nothing, [Docker apps in the catalog](#docker-apps-in-the-catalog)). | Takes the entry and leaves both out: nothing of an install reads either. | the release after 0.9.0-dev.7385 |
| 7.11 | Agent skills (`skills`: the folders a pack carries that each hold a `SKILL.md`, by name, [Agent skills](#agent-skills)), which a session of any coding agent finds among its own skills on a space with the pack switched on; and where a coding agent reads skills from (`agent.skills.dir`). | Takes the entry and leaves the skills out: its sessions are given none. | the release after 0.9.0-dev.7467 |
| 8.11 | A pack that is its agent skills alone (`"kind": "skills"`): it names no verb and installs nothing but its own files. A toolchain or a tool pack that carries skills beside its tools stays in the format it was written in. | Says the pack needs a later AerieOS, and adds nothing. | the release after 0.9.0-dev.7467 |
| 8.12 | A coding agent whose program is given its own tree alone and has a setting that lets it work past it (`agent.elsewhere`), which a session of a space of several repositories starts with, as Gemini's does. And one that keeps the same sign-in in a second file as well (`agent.signin.also`), which is removed once the first is sealed and on a sign-out. | Takes the entry and leaves both out: that agent asks its person before it opens a file of the space's other repositories, and the second file stays beside the sealed one. | the release after 0.9.0-dev.7955 |
| 8.13 | A coding agent whose hooks have no word for its own question and whose pane's title does (`agent.asking`: the marks its title starts with while it waits for an answer), as Gemini's does, so its session reads as asking and the bell says so. | Takes the entry and leaves the word out: a session of that agent that sits on its own question reads as working there. | the release after 0.9.0-dev.8042 |
| 8.14 | A coding agent whose program reads its kept sign-in only where a file of its own stands beside it (`agent.signin.present`: the files it wants there), each made empty before the program is asked whether it is signed in, signs in or is run, as Gemini's wants the marker of its unified sign-in. | Takes the entry and leaves the word out: an account whose sign-in is from before the program wrote that file reads as signed out there until the file stands. | the release after 0.9.0-dev.8042 |

### What an entry is

Every entry is one of six kinds, and its kind is said once, in its
manifest, for every page to read:

| Kind | What it is | How a manifest says it |
|---|---|---|
| `agent` | A coding agent a session runs. | It carries an `agent` block. |
| `toolchain` | A compiler, an SDK or a runtime that sessions build with. | `"kind": "toolchain"`. |
| `pack` | A tool pack: tools and verbs for sessions. | `"kind": "pack"`, or no `kind` at all. |
| `skills` | A skills pack: agent skills for sessions, and nothing else. | `"kind": "skills"`, with a `skills` list, in a manifest that says `"format": 8` (framework 8.11). |
| `service` | Something AerieOS runs for the spaces. | It carries a `service` block (AerieOS's own packs). |
| `app` | A Docker app. | It is a `bbapp.json` with its `compose.yml`. |

What a manifest carries decides three of them, and a `kind` that disagrees
is refused when the manifest is checked. Between `toolchain` and `pack` the
author chooses, and nothing else differs between the two: both install into
the node's toolchain store and both may give sessions verbs. Either may
carry agent skills beside its tool; `skills` is the word for a pack that
carries nothing but them, which names no verb. That kind is pack format
8's: an AerieOS from before it knows no such kind, so the manifest says
`"format": 8` and that AerieOS says the pack needs a later one.

The kind is what an entry is, never how it reached the install. A coding
agent that comes as a pack is on the Coding agents shelf, is counted with
the coding agents on the bell and on Installed, and its Update says what it
does to that agent's sessions, exactly as one AerieOS ships. Its entry in
the signed index says what it is too, so a card is filed before anything
is fetched: today with `"agent": true` for a coding agent, `"kind": "app"`
for a Docker app and `"kind": "service"` for a service, which every
release reads, and with neither for a toolchain or a tool pack.

### What an update changed

An entry keeps a history of the versions it has served in `history.json`,
in its folder beside its `bbtool.json` or `bbapp.json`. It is the same file
for every kind of entry, the newest entry first:

```json
{"history": [
  {"on": "2026-12-02", "version": "1.5.0", "was": "1.4.0",
   "moved": [{"what": "dl/kit.tgz", "from": "1.4.0 0a1b2c3d4e5f", "to": "1.5.0 6f7a8b9c0d1e"}],
   "says": "The new release, and the installer no longer needs curl.",
   "notes": "## What changed\n\n- Faster kits\n- Fewer bugs",
   "url": "https://github.com/kitworks/kit/releases/tag/v1.5.0",
   "after": "0123456789abcdef0123456789abcdef01234567"}
]}
```

| Key | What it is |
|---|---|
| `on` | The day the pin moved, as `2026-12-02`. Every entry says it. |
| `version`, `was` | The version the entry serves from this pin on, and the one before, where the entry names a version. |
| `moved` | Each part that moved, up to 40: `what` it is and what it went `from` and `to`, in a few words. |
| `says` | What whoever moved the pin says of the change, in up to 400 characters of plain text. |
| `notes` | The maker's own notes for that version, as plain text of up to 4000 characters. |
| `url` | Where that version's notes are at its maker, an `https` address. |
| `after` | The full commit the catalog's index pinned before this one. |

An entry says the day and at least one of `version`, `moved` and `says`. The
file holds at most 30 entries, the oldest going when a new one is written,
and nothing in it is ever rewritten: the catalog's check holds each pull
request's history to the one before it, entry for entry. A key an AerieOS
does not know is passed over.

A person meets it on **Update**. Whatever is being updated, the dialog says
the version installed and the version the Library serves, what the update
interrupts on that machine, and what changed in between: each entry from the
one for the version served down to the one installed, with the maker's
notes where the entry has them and the link to them where it has only that.
The file is read from the entry's folder at the very commit the signed
index pins, and an entry newer than the version served is never shown, so
the notes a person reads are never for something newer than what they are
about to get.

You do not write the file by hand when a tool moves your pin. The catalog's
own tool does it as part of the move, and reads your maker's notes for
exactly the version it pins from where your manifest says they are:

```json
"notes": {"url": "https://github.com/kitworks/kit/releases/tag/v{version}", "from": "github-release"}
```

| Key | What it is |
|---|---|
| `url` | That version's notes as a person opens them, `{version}` standing for the version. It is the link the dialog gives, beside the text or in its place. |
| `from` | How the text is read: `github-release` (the body of the release `url` names), `section` (the part of a changelog under the heading that names the version), or `none`, the link alone. Left out, it is `none`. |
| `file` | With `section`: the changelog's own `https` address as plain text. |

`notes` is said at the top of the manifest, whatever kind of entry it is,
and only the tool that moves pins reads the text: an install never asks a
maker anything when a person presses Update. A maker that publishes no
notes for a version leaves the entry with the link alone, and the pin moves
all the same. Moving a pin by hand, add the entry yourself, or run the tool
in a checkout of your repository laid out as the catalog is.

### What stays AerieOS's own

A manifest describes; it never brings code that AerieOS runs as itself. So
a few things are words a manifest can only name, each with a meaning
AerieOS carries. These are the format's primitives:

| Primitive | The words |
|---|---|
| What a command's words may hold | `{dir}`, `{dist}`, `{project}`, `{args}` |
| A node's package managers (`system`) | `apt`, `dnf`, `pacman`, `zypper`, `apk` |
| A config field's kind | `secret`, `text`, `choice`, `list`, `switch`, `projects` |
| A Docker app's blanks before format 4 | `${PORT}`, `${DATA}`, `${MEDIA}`, `${PUID}`, `${PGID}`, `${TZ}` |
| AerieOS's own fields of a Docker app, and the kinds of its own | `${PUID}`, `${PGID}`, `${TZ}`, `${PORT}`; `folder`, `port`, `text`, `secret`, `choice`, `switch`, `router` |
| The network a Docker app runs on | `host` |
| How an agent takes the briefing | `flag-text`, `flag-file`, `env-file`, `hook`, `none`; in `launch` also `arg-json`, `dir-env` |
| What a `launch` word may hold | `{project}`, `{model}`, `{effort}`, `{json}`, `{id}`, `{file}`, `{dir}`, `{tdir}`, `{tree}`, `{router_key}`, `{date}`, `{stamp}`, `{session}` |
| Where an agent's models are read, and its state | `list`, `router`; `hooks`, `title` |
| The shape of an agent's conversation log | `messages`, `rollout`, `events`, `acp`, `export`, `steps` |
| How an agent's trust-this-folder question is answered | `toml-table`, `json-list` |
| A named hooks file shape and payload | `grouped`, `flat`; `snake`, `camel` |
| AerieOS's events an agent's own are named for | `pre`, `prompt`, `stop`, `recall`, `asking`, `start` |
| What an agent is answered | `refuse`, `pass`, `say`, `approve` |
| A template's placeholders | `{command}`, `{seconds}`, `{handler}`, `{reason}`, `{text}` |
| When its prompt event is raised | `once`, `each-call` |
| How a first prompt is handed over | `after-dashdash`, `flag`, `none` |
| How it is told what needs no asking | `settings`, `flag`, `rules-file`, `hook`, `none` |
| An official toolchain's source, its version resolver and how its download is checked | `tarball`, `script`, `git`, `command`, `sdkmanager`; `approximate`, `android-repo`, `command-urls`, `zig-index`, `url-matches`, `text`, `node-index`, `github-release`, `match`, `git-tag`, `git-branch`; `json`, `go-json`, `none`, `file`, `github-asset`, `zsync`, `zig-index`, `android-repo`, `signature`, `pin` |
| A package manager a lock is resolved by | `pip`, `npm` |
| An official service's kind | `router`, `nginx`, `scanners`, `k3s` |

A new primitive is a new format number, never a change to an old one: the
words above mean what they mean for good. When something cannot be said
with them, the answer is a new word in the next number, and every manifest
already written stays as it is.

### What is fixed, and how the format grows

What a manifest already says keeps its meaning. These do not change at any
later number:

- **A key's name and what it means**, at the top of a manifest and inside
  every object this page describes, and each primitive's words above.
- **The five kinds** an entry is one of.
- **The two numbers** and what moves each.
- **The files' names and the index's shape**: a pack's manifest, a Docker
  app's manifest with its compose file, an entry's history beside it; the
  index's `version`, `generated`, `formats` and `packs`, an entry's own
  keys, and its `older` pins.
- **The signature**: Ed25519 over the index's bytes, in `index.sig`, checked
  against the key an AerieOS release ships. A release ships two lines at
  most, the key and its spare, so a key is replaced by a release that ships
  the new one beside the old, and no install is cut off between them.

It grows in three ways, each chosen so that nothing already written has to
change:

| What is added | The number that moves | An AerieOS from before it |
|---|---|---|
| A key at the top of a manifest, or in an object that takes keys freely | The second (framework) | Passes the key over and takes the entry. |
| A key inside an object read whole: a download, a pin, a lock, an agent's `install`, a sign-in's `flow`, an agent's `launch` and the objects in it | The first (format) | Hides the entry and says which AerieOS it needs. |
| A primitive: a new word in one of the lists above | The first (format) | Hides the entry and says which AerieOS it needs. |

The second row is why some objects refuse a key they do not know while the
top of a manifest passes one over: half a download's hold, half a sign-in
or half a launch read would do the wrong thing in silence, so those are
read whole or not at all.

A key that an AerieOS does not read, at the top or inside any object this
page describes, is named whether it is passed over or refused: **Look**
says each on a line of its own before the pack is added (Not read by this
AerieOS), by its dotted path, a list's item by its place from 1
(`agent.hooks.promt_fires`, `install.fetch[2].sha265`), so a misspelled key
is seen and not lost, and the catalog's check names it the same way. One
AerieOS's list of the keys there are is one table in its code, which its
validators read too, so what it checks and what it names never differ.
What is the tool's or the agent's own is not a key of the format and is
never named: a verb's name, a variable under `env`, a package manager under
`system`, a hook's answer and its file's `handler`, `entry` and `with`, and
how a newer pin is found (`track`, `found`), whose words are each
resolver's. A key that starts with `x-` is the maker's own, at any level:
it is never read, never named, and no later format will give it a meaning,
so notes for your own tools can live in a manifest for good. Releases up
to 0.9.0-dev.7247 name the keys at the top alone.

**What a release may do.** A patch release of AerieOS (1.0.x) moves
neither number. A minor release (1.x) may add keys an older AerieOS passes
over and may bring a new pack format, and it still reads every older one.
A key stops being read only at a major release (2.0), and only one that
was marked as going first. The catalog serves the stable releases of the
two newest minor lines and the newest dev build, so an install has the
whole life of the next minor line to upgrade before the catalog stops
promising it anything.

**Retiring a key.** A key is marked as going in this page, by **Look**
(Marked as going, with what to write in its place) and by the catalog's
check for at least one minor release before the major release that stops
reading it, and it is read as ever meanwhile. A manifest already in the catalog is
not touched for it: its entry keeps the pin of the manifest as it was for
every release that still reads it
([An entry's older pins](#an-entrys-older-pins)), and moves when its maker
writes the newer form. None is marked today.

**How the catalog holds it.** The catalog's own check reads every entry
with the readers of each AerieOS release it serves, and asks each which
keys of an entry's newest manifest it left unread, at every level where
the release names them there. A key that every release asked leaves unread
was checked by nobody, and the entry is refused until the key is put right,
starts with `x-`, or the AerieOS that reads it is named; a key only some
releases name (one inside an object, while a release that names the top
alone is still served, or one only the older releases pass over) is said as
a note, and so is one marked as going. Each release also reads the manifests every other
release keeps (below) as far as its own format goes, so a manifest written
in a format that one release reads and another refuses fails there, before
an entry like it could reach an install.

A toolchain AerieOS ships is a row of its own table and an official pack
in the catalog, written from that row. Most of a row is other people's
facts: where a release is downloaded, how its version is found, which
system packages it needs. So a row has a `rev`, and its entry in the signed
index repeats it: when the catalog's is higher than an install's own, the
install fetches that pack at its pin, checks its sha256, holds the row to
the primitives above and uses it in the shipped row's place, on the
controller and in what every node installs from. A recipe that moved
upstream is then a catalog commit and no release. A higher `rev` never
buys a weaker hold: the catalog's row is taken only where its downloads
are held to as much as the shipped row's are (`pinned` above `installer`
above `open`), so an installer that keeps the network does not replace a
pinned row, and a row held to nothing replaces none. Each row taken is a line in the
audit, by `catalog`, with the revs it moved between, and one refused as
weaker is a line there too. The image's own row is
what runs with no network and whenever the catalog's is no newer; a row
that names a primitive an install does not carry is refused there and its
shipped row stays. A toolchain nobody ships yet is not a row at all: it is
a pack with its own install steps.

How the promise is held: AerieOS keeps manifests of every format it has
read (`scripts/dashboard/unit/packformat/`), each of which must pass its
validators in every later build, and its lint refuses a change to one a
release shipped. One shape a manifest before format 7 could have is
refused by name: one of AerieOS's own coding agents with a recipe and
install jobs of its own in the place of a pack's install
(`agent.install`). Every agent is installed as a pack, so an install that
meets one says so in a sentence and uses the agent's pack it carries. The catalog's own check holds every entry to each AerieOS
release still supported, so an entry is signed only when the oldest install
that reads its format takes it as the newest does.

### A variable an entry sets

An entry sets variables in a few places: a pack's or a shipped row's
`layout.env`, which every job on a node that holds that toolchain runs
with, and no other row's installer, steps or check; a shipped row's
`source.env`, which an
installer runs with; an agent's `env` and `launch.env`, and a config
field's `env`. One rule holds every one of them, in one function
(`packformat.env_name_ok`): a name of capitals, digits and underscores, and never one a loader, a shell, an interpreter, git, ssh, curl, tar, OpenSSL, gpg or AerieOS reads at its start to find code to run, the files it trusts or where it connects through, since a variable one entry sets reaches the tools another's install is checked with: `PATH`, `HOME`, `USER`, `LOGNAME`, `SHELL`, `TMPDIR`, `IFS`, `ENV`, `BASH_ENV`, `PROMPT_COMMAND`, `SHELLOPTS`, `BASHOPTS`, `PS4`, `PYTHONSTARTUP`, `PYTHONPATH`, `PYTHONHOME`, `PYTHONUSERBASE`, `PYTHONPLATLIBDIR`, `PERL5OPT`, `PERL5LIB`, `PERLLIB`, `RUBYOPT`, `RUBYLIB`, `NODE_OPTIONS`, `JAVA_TOOL_OPTIONS`, `JDK_JAVA_OPTIONS`, `GCONV_PATH`, `LOCPATH`, `OPENSSL_CONF`, `OPENSSL_MODULES`, `OPENSSL_ENGINES`, `GIT_EXEC_PATH`, `GIT_TEMPLATE_DIR`, `GIT_ASKPASS`, `GIT_PROXY_COMMAND`, `GIT_EXTERNAL_DIFF`, `GIT_EDITOR`, `GIT_PAGER`, `GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE`, `GIT_OBJECT_DIRECTORY`, `GIT_ALTERNATE_OBJECT_DIRECTORIES`, `TAR_OPTIONS`, `CURL_HOME`, `WGETRC`, `GNUPGHOME`, `CURL_CA_BUNDLE`, `SSL_CERT_FILE`, `SSL_CERT_DIR`, `REQUESTS_CA_BUNDLE`, `NODE_EXTRA_CA_CERTS`, `HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY`, or any name that begins `LD_`, `DYLD_`, `GIT_SSH`, `GIT_CONFIG`, `SSH_`, `XDG_`, `AERIE_` or a prefix AerieOS's own variables had before (`BB_` among them). A manifest
or a catalog's row that sets one is refused.

### An entry's older pins

An entry of the index pins one manifest: the commit it is at, the sha256
of its archive, and what the entry repeats of that manifest so a card can
say it before anything is fetched. The entry's own keys are its newest
pin. When a pack moves to a newer pack format, the installs on releases
that read only the earlier one would be left with a card that says what it
needs and nothing to add. So the entry keeps the pin it had, under
`older`, newest first. The earlier manifest is still in the pack's
repository at its earlier commit, so nothing is copied:

```json
{"name": "hexkit", "url": "https://github.com/you/hexkit-pack", "tier": "vetted", "maker": "Hexkit Project",
 "about": "Looks inside binaries: dumps, strings, headers.", "withdrawn": false,
 "format": 6, "framework": "6.0", "commit": "89ab...", "sha256": "5e1f...", "platforms": ["linux/amd64", "linux/arm64"], "held": "pinned",
 "older": [
   {"format": 5, "framework": "5.2", "commit": "0123...", "sha256": "9c4d...", "platforms": ["linux/amd64"], "held": "installer",
    "online": "Its installer downloads the build for this machine from the project's releases."}
 ]}
```

What moves with a pin is what is the pinned manifest's: `format`,
`framework`, `commit`, `sha256`, `platforms`, `label`, `works_with`,
`held` with `online`, and a shipped toolchain's recipe's rev
(`shipped_rev`). A pin is whole: an older one says each of those its
manifest gave the entry, and takes nothing from the pin beside it. What is
the entry's own is said once: its name, where it is kept (`url`, `path`),
its `kind`, its `tier`, its `maker`, what it is `about`, its `topics`, the
day it was `added` and whether it is `withdrawn`. `older` lists up to
eight pins, each with its `format`, `commit` and `sha256`, the formats
going down from below the entry's own with none twice.

An install takes the newest pin whose format it reads, and everything it
does with the entry is done with that pin: the card and its Install, a
Manifest update of a pack kept from it, a kept app's newer definition, a
shipped toolchain's or a coding agent's newer recipe, a mirror's import.
It says nothing of a newer pin it cannot use, and a pack kept from an older
pin is offered the newer one by the first AerieOS that reads it. An entry
with no pin an install reads is not listed there, as before. An `older`
that is not written as above is left out whole by an install and the
entry kept: its newest pin is as good as it was, an install too old for
that pin is left with nothing to add, and what the entry says of itself,
that it is withdrawn above all, is never lost with it.

**When an older pin goes.** Every listed release takes the newest pin
whose format it reads, so an older pin is still needed while some release
the catalog lists (`aerieos-releases`) is answered that pin. It goes once
every listed release reads the format of the pin after it, which is when
the last release that read only the older format is taken off the list.
The catalog serves the releases from the first that reads `older`
forward: a release from before it reads an entry's own keys alone.

Nobody writes any of this by hand. `tools/packs-export.py --catalog DIR
--entry FOLDER` writes the entry of any folder under the catalog's
`packs/` from that folder's own manifest at a commit, read as an install
reads it, with the sha256 an install holds the folder to, and keeps what
is the entry's own; `--index` does the same for every official pack. A pin
is placed by its format: one past the entry's newest becomes the newest
and the pin that was there is kept under `older`, one in the newest's
format takes its place, and one in an earlier format (`--commit REF`, a
commit where the folder holds the earlier manifest) takes that format's
older pin. An older pin is dropped only by `--drop-older N`, which names
the format. The pins inside the catalog's packs are moved by
`tools/pins.py --catalog DIR`, the four verbs of
[Moving a pin](toolchains.md#moving-a-pin) over every folder: a pack's
declared downloads and what it asks a package manager for, a shipped
toolchain's recipe, a coding agent's install recipe, a service's images
and the images a Docker app's compose names.

## The vetted catalog

To put a pack, a coding agent or an app of yours into it, see
[Submitting to the catalog](submitting.md).

The public catalog (the `aerieos-catalog` repository) is an index
of packs reviewed by AerieOS's maintainers, each entry pinning a pack's
repository to an exact commit and the sha256 of its archive at that
commit, never a branch or latest. The index is signed with the
maintainers' Ed25519 key; the public half ships with AerieOS
(`config/catalog.pub`), and an install reads an entry only after the
signature checks: an index changed on the way, or signed by another key,
is refused and the one read before stands, with the reason said. So is an
index made before the one the install holds, signed as it is: a signature
says who made an index, never that it is the newest, and an old one served
again would bring back what the catalog withdrew since. When an index was
made is its `generated`, the stamp the catalog's tools write
(`2026-11-12T21:34:58Z`): one of the same moment is taken, and one that
says none, or says it another way, is refused once a dated one is held. An
install that holds none yet has nothing to compare with, so each release
says the oldest index it takes (`config/catalog-floor`, the moment of the
index it was prepared against) and one made before that is refused too. A
release carrying a floor older than the newest index the catalog has signed
is refused before its tag, until the floor moves to it. `config/catalog.pub`
may name a spare key on a second line, and an index signed by either is
read ([security.md](security.md#the-signing-keys-and-replacing-one)).
A signature never says an index is still the newest, so the catalog also
says, every week, which signed index is current (`fresh.json` on its branch
`fresh`, signed by a key of its own that can say nothing else), and an
install that ships that key (`config/catalog-fresh.pub`) takes an index as
current for fourteen days from when it was made, or until the newest
statement naming it says. One past that is said on the Doctor: a mirror,
or something between the install and the catalog, may be holding a newer
index, and a withdrawal in it, back. A mirror at another address keeps the
two files beside its index. Where it
is read from is the **Address** in Controller settings' Vetted catalog group. A pack the
catalog withdraws (`withdrawn: true` in the next signed index) is a line on
the bell for every install that holds it, saying to remove it. The Library
is what reads it. An entry may name a `path`, the folder of its repository
the pack lives in (the catalog's own packs do; a repository of several
packs may): its sha256 is then of that folder's archive at the commit,
Look reads the manifest there, and an install keeps the folder's files as
a pack made here, so a node fetches the folder and nothing else. The files
kept are fetched again after the look, and that fetch is held to the same
commit and the same sha256 before anything is kept.

### Installing from the catalog

The Library's **Tool packs** cards are the index's packs not yet added,
each with who stands behind it, what it is and the platforms it works on:

| On the card | What it means | The index's word |
|---|---|---|
| **Packaged by Aerie** | The pack is AerieOS's own work: how the tool is fetched, checked and installed, for a toolchain, agent or app it ships or a pack its maintainers wrote. The tool itself is usually somebody else's, named beside the pill. | `official` (a shipped row), `aerie` |
| **Verified** | The vendor's own pack, from a vendor the maintainers have verified: a shorter list than Vetted. | `verified` |
| **Vetted** | Anybody's pack, reviewed by the maintainers. | `vetted` |
| **Sideloaded** | Added here by its address, or made here: no index pins it. | none |

To the left of that pill a card names who the tool itself is by: the
organization or the person that makes it, which an entry says in `maker`
(`"maker": "Google"`), in its manifest and again in its index entry so the
card can say it before the pack is fetched. A pack that puts several
makers' tools together says `"maker": "AerieOS"` (or whoever put it
together) and lists each under `credits`, which its Details page reads
out:

```json
"maker": "AerieOS",
"credits": [{"name": "shellcheck", "maker": "Vidar Holen"}, {"name": "ruff", "maker": "Astral"}]
```

Every entry in the vetted catalog names its maker; its check refuses one
that does not. A sideloaded pack's card names none, whatever its manifest
says: what nobody vetted does not get to say whose it is. Both keys are
framework 2.1's ([the framework's version](#the-frameworks-version)).

The words on the card are a person's; a manifest and the index keep their
own, and an AerieOS from before `aerie` and `verified` reads both as
vetted. **Install** opens
the same dialog as Add your own on the commit the index pins, with the
archive's sha256 checked on the way in: Look (on the card, or in the
dialog) shows what it fetches and runs, and Add keeps exactly that. A pack
the catalog withdrew is not offered, one already added is its own card,
and an official entry is the shipped row it names. The catalog's trouble,
when it cannot be read, is said over the cards.

A pack kept from the catalog stays at the commit it was kept at. When a
later index pins a newer commit of it (the same repository and folder),
its card offers **Software update**, the same press that puts a newer
program on a node. It opens the Update dialog, which says the version
installed, the version the Library serves and what changed in between
([What an update changed](#what-an-update-changed)); **Update** keeps the
pack at the new pin, with the index's sha256 checked and its tier kept,
and installs it again on that node. A pack kept from the catalog has no
Edit on its card: its kept copy is reached from its Details page, where
the line that says where it came from carries **Look for a newer pin, or
remove it**. That opens the pack's own dialog on the index's pin, never on
the repository's head, with what the new pin changes marked verb by verb,
as Edit does for a sideloaded pack, and **Manifest update** there keeps
the new pin and installs nothing. A pack that brings a coding agent sits
with the coding agents, on the Library and on the Installed page. A pack
is kept at the index's tier only at a commit and sha256 the signed index
pins; anything else is a pack by address, Sideloaded.

### Proven before it is served

Nothing reaches an ordinary install until somebody has watched it work. A
pin of the catalog is proven when a scripted walk of it on a running
AerieOS passed and the catalog keeps the walk's result beside its index;
the pin then says `proof`, and the entry keeps its last proven pin under
`proven`
([Its proof](https://github.com/aquilaelabs/aerieos-catalog/blob/main/docs/entries.md#its-proof)).
Once the index records proofs, the Library lists an entry at its newest
pin only where that pin is proven. A newer pin nobody has walked is passed
over for the proven one, so Software update does not offer it, and an
entry that was never proven is not listed. A sideloaded pack is untouched:
it is yours to judge.

What is walked, and when, differs by what an entry is:

- **A coding agent is walked at every pin, and again for every AerieOS
  release.** Its maker changes it often and AerieOS drives it through its
  own screens, so a pin of it that moves is unproven until that exact pin
  is walked. Until then an install stays on the last proven pin.
- **Everything else is walked once**: a toolchain, a tool pack, a service
  or a Docker app is walked when it is first added, and again only when a
  person edits its recipe or it is written for another pack format or
  framework version. A later pin that the catalog's daily job moves is a
  newer version of the same recipe and nothing else, and it keeps the
  proof, which then names the commit that was walked. What holds such a
  move in the walk's place: the publisher's checksum or signature the
  entry carries, a waiting period (the catalog's `pin-waits.json`: a newer
  version has to have been its maker's newest for some days), and, for the
  catalog's own packs, a scan of what the move brings against what it
  replaces (an image by `tools/image-scan.py`, a download by
  `tools/download-scan.py`, both the catalog's).

The walks are the maintainers' scripts, each run against a running
install of the release. Every step reads the outcome back, never the
absence of a symptom, and the result file names the pack that was walked
(its commit, or the digest of the folder of a service a release carries).

| Walk | For | What it does |
|---|---|---|
| `agent-walk` | A coding agent | A session starts, a hook of it is heard during a turn, the turn is let end, the conversation is resumed beside a running session and the resumed agent is asked which directory it is in, and each session ends. The result names the program's version. |
| `pack-walk` | A toolchain or a tool pack | The Library's own job installs it (after a removal, or its Software update), its row says how its download was checked, and each `use` its own manifest carries runs in an empty folder of a session on that node ([Showing that it works](#showing-that-it-works)). For one of AerieOS's own whose manifest carries none, the one use `config/proofs/uses.json` names for it runs. |
| `app-walk` | A Docker app | The Library keeps it at its pin, New container makes a container from its panel as it stands, its Build brings it up, the app is asked as its own `check` says (one with no `check` is asked for `/` on its ports), and Remove takes it off again. |
| `service-walk` | A service | The Library's own Install deploys it where it is not there, its container runs, and one real use of it passes (nginx and k3s answer on their ports, the model router says it is alive, the scanners finish a run asked for now). |

So a pack of yours is proven by what its own manifest says: a toolchain's
or a tool pack's `use`, a Docker app's `check`. That is why the catalog
asks every new entry for them.

The services a release carries itself (`packs/services`) are held the
same way.
`config/proofs/NAME.json` is the walk's result for the folder as it
stands, by its digest, so a manifest edited after its walk is unproven
again; `tools/proof/carried.py` lists each one's standing and `stamp NAME
RESULT.json` keeps a result. One nobody can walk yet is named in
`config/proofs/carried.json` with the reason, and an install does not
offer it (a service a node already holds stays listed there). A release is refused while a carried pack is neither proven nor
named (the release rule `proofs`). No coding agent comes with AerieOS:
each is proven in the catalog, by a walk of each pin, before an install
takes it.

The toolchains a release ships (`config/toolchains.json`, written out as
`packs/official`) are held to the catalog's proofs. `tools/packs-export.py
--catalog DIR --take` writes each row from the recipe the catalog's index
pins and records the pin, the recipe's digest and the pin's proof in
`config/proofs/recipes.json`, so an install that cannot reach the catalog
installs the recipe that was walked. A recipe edited since it was taken,
or taken from a pin nobody walked, is unproven: it is pinned and walked in
the catalog and taken again, or named in `carried.json`, and one named
there is neither listed nor installed (a node that holds it keeps its
row).

### What is not for this AerieOS

The Library shows what this install can take, and nothing else. A catalog
entry with no pin in a pack format this AerieOS reads
([An entry's older pins](#an-entrys-older-pins)), or one
whose `works_with` names other release lines than this one, is not listed;
the page's head counts them (**Not for this AerieOS**), so a person knows a
newer AerieOS would show more. A newer pin of a pack already kept is
offered only when it fits.

A pack kept here whose `works_with` stops naming the running line after an
upgrade is **switched off**: it stays where it is installed, and until a
version that fits is kept it is in no session's `PATH`, view or `aerie
tool` verbs, in whichever space it was ticked, and a coding agent it brings
is not offered. Its card and its Installed row say so, the bell says it
once, and when the catalog pins a commit that names this line its card
offers **Software update**, which keeps that pin and switches it back on. Nothing is removed,
and nothing has to be set again.

### Without the network

A controller that cannot reach the catalog installs from a mirror of it.
`tools/catalog-mirror.py catalog-mirror.tar.gz`, run on a machine with the
network (from a checkout of AerieOS), reads the catalog's index, checks
its signature, and fetches every repository the index pins at each commit it
pins, an entry's older pins among them, into one archive: the index as
signed and a git bundle per repository. An import holds the mirror to the
pin the importing AerieOS takes of each entry.
`--from-dir` reads the index from a checkout of the catalog instead.

Controller settings' **Vetted catalog** imports it with **Import a mirror**.
The import is refused when the index is not the maintainers', when a pinned
repository is missing, or when the mirror was made before the one held.
Once imported, the Library reads the mirror's index whenever the catalog
does not answer, and whenever the catalog answers an index made before the
mirror's: both are signed, a signature does not say which is the newest,
and what the mirror's had withdrawn does not come back. A pack or app the
mirror holds is fetched from its bundle with nothing going to the network. A pack kept this way is kept as a
pack made here, so the nodes take it from the controller too. **Forget**
drops the mirror; what was kept from it stays. The same group holds the
catalog's address. A USB stick can carry one from the start: the stick
maker's `--mirror FILE` writes it onto the stick, and the controller imports
it as it starts (docs/image.md).

### Docker apps in the catalog

An entry of `"kind": "app"` is a Docker app: its folder holds `bbapp.json`
(`name`, `label`, `about`, `port`, `maker`, `platforms`, `license`,
`compose`, an optional `icon`, a PNG, WebP or SVG file in the folder held
to a pack's rules, from pack format 4 its own `fields`, `network` and
`going`, and from framework 7.10 its `check`,
[A Docker app](submitting.md#a-docker-app)) and `compose.yml` beside it,
the compose held to what an app of your own is held to (every image held
by its digest or pinned to a tag that is not latest, never built, only the
keys that reach nothing of the machine past its ports and volumes, and
every blank one it declares or one of AerieOS's own), and
from pack format 5 every image named by its digest
([Images by digest](#images-by-digest)). The Library lists it as an **Apps**
card with its tier and what it asks for. **Install** fetches the folder at
the commit the signed index pins, checks its archive's sha256, keeps the
app and opens New container on its panel, on the Library's node when that
node runs Docker (the card says when it does not); from then on New
container offers it to everyone, and each Create makes another container
of it, which keeps beside its compose file which app it was made from.

An app's author tries that folder from a repository of their own before it
is an entry: **Add your own** takes its address (or the builder's pointer
file) as it takes a pack's, **Look** shows the app's name, what it is, its
port, its images and what they are held to, its fields, its network and
its check, and **Add** keeps it at the commit shown, as Sideloaded. Check
for updates then asks its repository for a newer commit, which its card's
**Manifest update** shows before it is kept; a container already made from
it is offered the images the kept app names now, on its own row.

`license` is what the app is under, `{"label", "url"}`: its license's name
and an `https` link to its text. `compose` names the compose file,
`"compose.yml"`: the file is read by that name from the app's folder
whatever the key says, so it says that name.

**How to tell it is working.** A container that started says nothing of
whether the app in it answers. From framework 7.10 an app says how to
tell, in `check`, which the walk that proves an entry asks once its
container runs:

```json
"framework": "7.10",
"port": 8096,
"check": {"how": "http", "port": 8096, "path": "/health", "status": [200], "within": 180}
```

| `how` | What is asked | Its keys |
|---|---|---|
| `http` | A GET of `path` on `port` answers one of the statuses in `status`. | `port`; `status`, 1 to 8 whole numbers from 100 to 599, each once; `path`, starting with `/`, with no spaces, up to 200 characters (`/` when left out); `within` |
| `tcp` | `port` takes a connection: for an app that speaks no HTTP, a database or a broker. | `port`; `within` |
| `none` | Nothing: the app answers on no port. | `says`, one sentence of up to 200 characters saying so |

`port` is the app's own `port`, or one its compose publishes: a number
written there, or the default of the `port` field that fills it. The app's
own `port` stands for whichever port New container gives the container, so
a check written against 8096 is asked on the port a person picked. An app
on the machine's own network (`"network": "host"`) is asked on its own
`port` alone. `within` is the seconds the app may take to answer once its
container runs, 1 to 600, and 120 when left out; say more for an app that
builds a database on its first start. A status of 401 or 302 belongs in
`status` where that is what a working app answers a stranger with:

```json
"check": {"how": "http", "port": 8080, "path": "/", "status": [200, 302, 401]}
```

A key of another `how` is refused (a `path` beside `tcp`), and so is a
`check` in a manifest that says an earlier framework than 7.10. No install
reads `check`: an app with none is installed as ever, and the walk asks it
for `/` on its ports and takes any answer but a server's own error. The
catalog asks it of every new app of a third party's, beside a
`license` whose `url` is an `https` link.

Every Docker app comes this way: AerieOS ships none of its own. An install
that has read no index of the catalog (it cannot reach it and holds no
mirror) and has kept no app says so in one line where the Library's Apps
would be, and offers none; an app kept earlier stays offered with no
network. A container made from an app keeps what it needs of that app
beside its own compose file, so it runs and opens its Configure whatever
the Library holds later, an app AerieOS used to ship among them.

An app is fixed or re-pinned by a commit to the catalog. When the signed
index pins another commit of an app kept here, the Library takes that
definition the next time it reads the index, fetched and checked as the
first was. A container already made from the app keeps running what it
has: its Configure offers the newer definition, and where that names
another image its row offers Update, which moves the image and nothing
else ([containers.md](containers.md#image-updates)).

### A session asking for one

A session looks through the catalog with `aerie tool search WORDS`: each
entry's name, kind, tier and what it is, and whether it is added here, never
its address or commit. `aerie tool install NAME --why "what it is for"` asks for
a tool on the node that session runs on: a toolchain AerieOS ships, by its
own name, or a tool pack of the catalog. The space's **Install a tool pack**
setting, under Agents may, says what happens: **deny** refuses; **ask** (the
default) puts it on the bell, naming the tool and the node, for a person who
may curate the catalog, and their Allow installs it there as the Library's
Install does, in their name with the session named beside it; **auto** does
the same at once, as the session's own. A pack not yet added is added first,
at the commit the signed index pins, its sha256 checked. The verb waits for
the answer and names the job that installs it, and the person who allowed it
gets that job's notice.

A tool the node already holds is said at once and nobody is asked. A folder
an install left with no tool in it is not a tool held: the ask goes ahead,
and the install clears the folder. A toolchain whose install accepts an
agreement (Google's Android SDK terms, NVIDIA's CUDA license) is never
accepted for anybody: nothing is asked, and the verb says that a person
installs it from the Library, where they accept it. A pack that needs root,
or that names system packages (a node installs those as root), stays an
administrator's: refused at auto, and kept or installed only on an
administrator's Allow. A name AerieOS ships is always the toolchain and is
never kept as a pack. A space that works on several nodes is asked for on the
node the session runs on; where that cannot be told the verb says so and
nobody is asked. A session never installs a pack on a node itself: the job
is the controller's, queued in the name of whoever allowed it. A pack stays
off for a space until a person switches it on under the space's Toolchains
settings (below). The briefing names the two verbs and the setting's value.

## What a space's sessions can use

Each space's **Settings → Toolchains and skills** lists every toolchain
installed on its node, the ones AerieOS packages and added packs alike. A
new node has none: the Library installs them. One AerieOS packages is on
for a space once it is installed; an added pack is off until the space
ticks it. A coding agent's pack is not in that list: it is switched under the
space's **Coding agents**, and is in a session's view unless the space
left that agent unticked. A toolchain left off is:

- not on a session's `PATH` or in its environment,
- hidden from the session's view of the toolchain store, and
- refused by `aerie`, which names this setting as the reason.

A session started after you save takes the change.

A pack that carries **agent skills** hands them to the space's sessions
by the same switch (one that is its skills alone is a row of the second
list there, **Agent skills they are given**): on, each skill is among the session's agent's own
skills, where its program reads them; off, none is. They are placed in
the session's own view of the account's home, never in the space's tree,
so nothing of them is committed and another space's sessions do not see
them ([Agent skills](#agent-skills)).

## Writing one

A pack is a `bbtool.json` at the root of a git repository, beside the
scripts it runs. (A catalog entry may instead name one folder of a
repository, for a repository that holds several packs; **Add your own**
reads the root.) This one is complete: an install takes it as it stands,
and so does the catalog.

```json example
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
  "system": {"apt": ["libmagic1"], "dnf": ["file-libs"], "pacman": ["file"]},
  "verbs": {
    "dump": {"about": "A file's bytes as hex.", "usage": "FILE",
             "run": ["{dir}/bin/hexkit", "dump", "{args}"]},
    "report": {"about": "A report on a binary, into dist/.", "usage": "FILE",
               "run": ["python3", "{dir}/verbs/report.py", "--out", "{dist}", "{args}"]}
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

The repository holds the manifest, `install.sh`, `verbs/report.py` and
`GUIDE.md`, and nothing of the tool itself: the tool is the download
`install.fetch` declares, which AerieOS fetches and checks before
`install.sh` unpacks it with no network
([Declared downloads](#declared-downloads)).

| Field | What it is |
|---|---|
| `name` | The pack's name, 2 to 40 of `a-z`, `0-9` and `-`, starting with a letter. It is the toolchain's name and the word after `aerie tool`, so it cannot be a shipped toolchain's, nor one of the words `aerie tool` keeps for itself: `graphics`, `diagrams`, `docs`, `office`, `sound`, `search` and `install`. |
| `label`, `about` | What the Library and the Installed page show. |
| `maker` | Optional in a pack you sideload, asked of every catalog entry; framework 2.1. Who the tool itself is by, an organization or a person, in one line of up to 60 characters: not who wrote the pack. `credits` lists each tool and its maker where a pack carries several ([Installing from the catalog](#installing-from-the-catalog)). |
| `notes` | Optional, framework 5.5. Where your tool's maker publishes its notes for a version, so an update can show what changed ([What an update changed](#what-an-update-changed)). |
| `kind` | Optional, framework 5.5. What the entry is, in one word every page reads: `toolchain` (a compiler, an SDK or a runtime that sessions build with) or `pack` (tools and verbs for sessions), your choice between the two; left out, it is `pack`. A manifest with an `agent` block is `agent`, a Docker app's `bbapp.json` is `app`, and a word that is not what the manifest carries is refused ([What an entry is](#what-an-entry-is)). |
| `format` | The pack format the manifest needs, a whole number; left out, it is 1. Say the number of the newest thing you use that an older AerieOS could not run ([The format, and what it promises](#the-format-and-what-it-promises)). |
| `framework` | The framework's version the manifest is written for, as `"2.1"`: the newest thing it uses, whichever number brought it ([The framework's version](#the-frameworks-version)). |
| `platforms` | Where it works, each one of `linux/amd64`, `linux/arm64`, `darwin/amd64` and `darwin/arm64`, or `linux/*` or `darwin/*` for any architecture of that system. A bare `*` is refused, and so is `linux-musl/...`, which only a download's own `platform` says ([Declared downloads](#declared-downloads)). |
| `terms` | The licenses or agreements it is under, each `{"label", "url"}`: a label of up to 240 characters and a link, shown on its page in the Library. A label that is a sentence of its own, ending in its period (an attribution its maker asks to be shown as written, as for a logo), is said whole after the others. A longer label is cut, never refused. An install takes a pack that names none; the catalog asks every new entry for at least one whose `url` is an `https` link to the license or the agreement itself. A row may also say `"accept": true`, which is read on a toolchain AerieOS ships: its Install asks the person to accept that agreement, by name, before anything is fetched. On anybody else's pack the key is known and does nothing: its terms are shown, never asked. |
| `install.fetch` | Pack format 3. The downloads the install takes from somewhere else, up to 256, each `{"url", "sha256", "to"}`: an `https` address, the sha256 of what it answers, and the file inside the pack it is kept as. AerieOS fetches each and holds it to its sha256 before any step runs, and a download that answers anything else installs nothing. From pack format 5 a row may name its `platform` and the `version` its address takes as `{version}`, and may be held by its publisher's signature (`signed`) in the sha256's place. A pack that leaves `install.fetch` out reads open, which the catalog refuses; one that downloads nothing says `"fetch": []` ([Declared downloads](#declared-downloads)). |
| `install.keyring`, `install.online` | Pack format 5. The public keys a signed download is checked with, and the one sentence that lets a pinned installer keep the network ([Declared downloads](#declared-downloads)). |
| `install.lock` | Pack format 5. What the install asks a package manager for, up to four, each `{"kind", "to", "requirements"}`: `pip` or `npm`, the directory inside the pack the manager's files are kept in, and what it is asked for; pip adds `python` and `for`. The files themselves are rows of `install.fetch` under that directory, and no install reads the lock ([Declared downloads](#declared-downloads)). |
| `install.steps` | What runs after the repository is fetched into the store, each a list of words; `{dir}` is the pack's directory. A pack that declares no downloads fetches its binaries here; one that declares them (`install.fetch`) unpacks and builds here, with no network. |
| `install.verify` | One command that must succeed for the install to count, a list of words like a step; `{dir}` is the pack's directory. It says the tool is there, which is not that it can be used: that is `use`'s to show. Optional to an install, and asked of every new catalog entry that is a toolchain or a tool pack. |
| `use` | Framework 7.10, a toolchain's or a tool pack's. One to four real uses of the tool, each `{"about", "files", "run", "expect"}`, run in an empty folder of a session after the install by the walk that proves an entry. Optional to an install, and asked of every new catalog entry that is a toolchain or a tool pack ([Showing that it works](#showing-that-it-works)). |
| `install.local_disk` | Optional, framework 5.3. One sentence saying why the tool cannot run from a network share (a lock a share refuses, a database it keeps in its own folder). Most tools never need it. Where a node's toolchain store is a share, a tool that says this is kept on the node's own disk instead, mounted at its place in the store, so nothing else about the pack changes; where the store is a disk of the node's own it goes in the store like any other. An install that ran out its time on a store that is a share says so, and names this field. |
| `layout` | `bin`: directories inside the pack to put on `PATH`. `env`: variables to set, each a path inside the pack or `=VALUE`, each name held to [the one rule for a variable an entry sets](#a-variable-an-entry-sets). `tool`: a file whose presence means it is installed. |
| `system.apt`, `system.dnf`, `system.pacman`, `system.zypper`, `system.apk` | The system packages the node needs, in each package manager's own names, installed first where the node lets AerieOS administer it. A name is a package's name and nothing a package manager reads as more: letters, digits and `.` `+` `:` `_` `-`, starting with a letter or a digit and never ending in `-`, which to apt asks to remove it (`g++` and `gcc-c++` are names); alternatives are written `NAME|NAME`, and the node installs the first its release carries. A node's family installs its own manager's list; a pack that names lists, but none for a node's manager, is not offered on that node, its card and an Install there saying which managers it names. A pack with no system packages fits every family. |
| `verbs` | The commands a session calls as `aerie tool NAME VERB`. A pack of kind `skills` names none. |
| `skills` | Framework 7.11. The agent skills the pack carries, each `{"name", "path", "about", "note"}`: a folder inside the pack that holds a `SKILL.md`, which a session on a space with the pack switched on finds among its agent's own skills ([Agent skills](#agent-skills)). Any pack's but a coding agent's or a service's. |
| `works_with` | The AerieOS release lines it works with, e.g. `["0.9", "0.10"]`; none named is every one. A pack that does not name this install's line is not added, and a catalog entry that repeats the list is not shown on such an install at all. One held that stops fitting after an upgrade is switched off until a version that names the new line is kept ([What is not for this AerieOS](#what-is-not-for-this-aerieos)). |
| `touches` | What it touches: `hosts`, up to 16 host names its install fetches from, and `root`, true when it needs root on the node to install. Look shows both before it is added, and a pack that needs root is added by an administrator alone, as is one that names `system` packages whatever it says here. |
| `config` | What it asks for on each node: a list of fields, each `{name, label, kind, help, required, env, scope}`, the kind one of `secret`, `text`, `choice` (with `choices`), `list` (with `fields`, rows of them), `switch` or `projects`. The Installed page draws them as Configure on the pack's row for the node picked; the answers are kept on the controller, a secret sealed and never shown again, and handed to the node, where a field with `env` reaches the pack's verbs as that environment variable (a switch as `1` or empty, a list as JSON). `scope` is `node` (the default: one answer for everybody on that node, set by whoever may Configure there) or `person`: each person's own, set under **Yours** on the same row by anyone who works on that node's spaces, a secret sealed under their own key, written into their home on the node and read by their sessions' verbs over the node's answer. |
| `credits` | Optional, framework 2.1. For a pack that puts several makers' tools together: up to 24 rows, each `{"name", "maker"}`, a tool it carries and who that tool is by. |
| `guidance` | A Markdown file in the repository telling a session, whichever coding agent runs it, when and how to use the pack. It reads it with `aerie help tool-NAME`. |
| `icon` | Optional: a PNG, WebP or SVG file in the repository, at most 64 KB, which its Library card shows in place of its kind's glyph. It is read at the commit the pack is kept at, and refused with the pack when it is not the image its name says. It is shown as an image and nothing else, so an SVG's scripts never run. A pack without one keeps its kind's glyph. |

### Showing that it works

`install.verify` passes when the tool is there. A compiler can answer
`--version` and still build nothing, for want of a linker or a standard
library the install never unpacked. So a toolchain or a tool pack says how
it is used, in `use` at the top of its manifest (framework 7.10), and the
walk that proves an entry on a real node runs each use after the install:

```json
"framework": "7.10",
"use": [
  {"about": "Compiles a program and runs it.",
   "files": {"main.go": "package main\n\nimport \"fmt\"\n\nfunc main() { fmt.Println(6 * 7) }\n"},
   "run": ["go", "run", "main.go"],
   "expect": {"stdout": "42"}},
  {"about": "Builds a module that has a test, and runs the test.",
   "files": {"go.mod": "module example.com/use\n\ngo 1.22\n",
             "twice.go": "package use\n\nfunc Twice(n int) int { return n * 2 }\n",
             "twice_test.go": "package use\n\nimport \"testing\"\n\nfunc TestTwice(t *testing.T) {\n\tif Twice(21) != 42 {\n\t\tt.Fatal(Twice(21))\n\t}\n}\n"},
   "run": ["go", "test", "./..."]}
]
```

| Key | What it is |
|---|---|
| `about` | One sentence saying what the use shows, up to 200 characters. |
| `files` | Optional. The files the use starts from, up to 8, each a name inside the use's folder and its text. A name is a path of letters, digits, `.`, `_`, `-` and `/`, with no `/` in front and no `..`; the files of all a manifest's uses are 16 KB together at most. |
| `run` | The words of one command, up to 32, never a line a shell reads. `{dir}` is the pack's directory, as in `install.verify`, and the one name its words take. |
| `expect` | Optional: `{"stdout": text}`. What the command prints on its standard output has to equal it, once the blank space around both is taken off, so `text` is written with none around it. |

Each use is run in an empty folder of its own, in a session on the node
the tool was installed on, with that session's `PATH` and the variables
the pack's `layout.env` sets: a use finds the tool the way a session does,
which is the point. It has to exit 0, and where it says `expect`, print
what it expects. Nothing is kept between one use and the next.

A use is a real use, so one whose `run` is the manifest's `install.verify`
again is refused. A use that takes more than one command carries a script
among its `files` and runs that, the words still handed over one by one:

```json
{"about": "Converts a page to PDF.",
 "files": {"page.html": "<h1>Title</h1>\n",
           "use.sh": "hexkit-pdf page.html -o page.pdf\ntest -s page.pdf\n"},
 "run": ["sh", "-e", "use.sh"]}
```

No install reads `use`: a pack that says it is installed exactly as one
that does not, and a pack you sideload may leave it out. The catalog asks
it of every new toolchain and tool pack of a third party's, since
it is what the walk that proves the entry runs. A coding agent's manifest
and a service's carry none, and one that says it is refused, each being
proven by a walk of its own. A manifest that says `use` says
`"framework": "7.10"` or a later second number.

Write uses that would fail if the install were broken: compile and run
something, convert a file and test that the result is there, ask a real
question and say the answer in `expect`. Before you submit, run each one
by hand in an empty folder of a session on a node the pack is installed
on.

### Agent skills

A skill is a folder holding a `SKILL.md`: a written procedure, with any
files it refers to, that a coding agent loads when a task calls for it.
The catalog's coding agents all read them, each from a folder of its own.
A pack lists the skills it carries under `skills` (framework 7.11), and a
session on a space with the pack switched on finds each among its agent's
own, whichever agent it is:

```json
"format": 8,
"framework": "8.11",
"kind": "skills",
"skills": [
  {"name": "reading-a-review", "path": "skills/reading-a-review",
   "about": "Sort a review's comments into must, should and may before touching code."}
]
```

| Key | What it says |
|---|---|
| `name` | The skill's own name: lowercase letters, digits and single hyphens, up to 64 characters. It is the name a session calls it by and the name of its folder where the agent reads it, so it is the last part of `path`, and what the `SKILL.md` itself says as its `name`. |
| `path` | The skill's folder inside the pack as it is installed: the one that holds its `SKILL.md`. Plain names, up to six deep. |
| `about` | Optional. One line, up to 200 characters, a person reads on the pack's page. |
| `note` | Optional. One paragraph, up to 600 characters, on using the skill on AerieOS: which `aerie` verb stands where the skill names a tool a space does not have. It is put at the head of the copy a session reads, under the skill's front matter, marked as the packager's and not the author's words; the pack's page shows it. |

Up to 64 skills a pack. They are listed, never discovered: what the
manifest names is what a session is given, so what a maintainer read is
what runs. A skill's folder is at most 8 MB, and a link inside it is left
out of the copy a session reads.

**A pack of someone else's skills** fetches their repository as any pack
fetches a download: its archive at one commit under `install.fetch`, held
to its sha256, and a step that unpacks it into the pack. The skills' own
repository needs nothing added to it.

**The ones AerieOS ships.** AerieOS carries a few skills of its own
(`config/skills`: diagnosing a bug, planning a roadmap item, asking a
decision, proving a change, handing work on), written for any coding agent
and naming the `aerie` verbs. They are sent to every node with what a
session runs from, so nothing installs them, and they are **on for every
space**: a space leaves **AerieOS's own** unticked under **Settings →
Toolchains and skills**, in the list of agent skills its sessions are
given, to go without them. The Library's Skills shelf has a card for
them, **Built-in skills**, where **Read** beside a skill shows its
`SKILL.md` whole, as a session's agent reads it. A pack added from the
Library is the other way round, off until a space switches it on.

**One skill at a time.** In that list each pack's skills sit under its row,
AerieOS's own included, each with what it is for and a tick. A skill left
unticked is not given to the space's sessions and not named in their
briefing; the rest of its pack is. The tick answers while its pack's own
tick is on and is kept while it is off. A skill a later version of a pack
adds arrives ticked, as the rest of the pack did. **Read** beside a skill
shows its `SKILL.md` there too: one of AerieOS's own from the controller,
a pack's from the space's node once the pack is installed there, where its
files are. The pack's card in the Library reads them the same way. A
session finds a change when it next starts.

**What a session is told.** The briefing names the skills its sessions are
given, AerieOS's own and each pack's, and says a skill is a method and
never a rule: the briefing and the house rules hold over any skill. A
skill is instructions an agent follows: read one as you would read an
install step before adding its pack. AerieOS's own skills say how to do a
thing and leave whether to do it to the house rules, so a rule a space
switched off is not brought back by a skill.

**A skill written for somewhere else.** A skill is text, so it cannot do
what a session may not: the same guards hold whatever it says. What it can
do is point an agent at a habit that is not this install's, such as filing
work in an issue tracker where a space keeps a roadmap. The briefing says
the general answer once, to every session given a pack's skills: use the
space's own record and verbs where a skill names a tracker, a ticket or a
pull request. A skill's `note` is for what only that skill needs said, and
most need none. A session's copy of the skill opens with it, in a block
that says it is a note from whoever packaged the skill; the skill as its
author wrote it follows, unchanged, and the pack's own files are never
written to.

**Where they land.** A coding agent's manifest names the folder its
program reads skills from (`agent.skills.dir`, under the account's home).
At the start of a session each skill, AerieOS's own and each of the
space's packs', is copied into the session's own folder and bound over
that name in the agent's skills folder, in the session's view alone. A
skill the account keeps there itself stays beside them; one of the same
name is covered while the session runs. An agent whose manifest names no
folder is given none.

- **One skill to a name.** A pack's skill may not take a name that starts
  `aerie-`, which is AerieOS's own. Where two packs switched on for a space
  carry a skill of one name, the session is given the first by the packs'
  names in order, and not the other.
- **What stays in the home.** The folder each skill is bound on is made in
  the account's skills folder and left there, empty, between sessions.
- **A skills folder that is a link.** An account that keeps its agent's
  skills folder as a link to somewhere else is given no skills by AerieOS
  for that agent: its own, through the link, are untouched.
- **What is skipped.** A skill whose folder is over 8 MB, or whose pack is
  not installed on the session's node, is not placed; the session starts
  without it.

### Verbs

Each verb's `run` is a list of words, never a line a shell reads. Its first
word is a file inside the pack (`{dir}/...`), or `sh`, `bash` or `python3`
followed by a script inside the pack. These may appear in the words:

- `{dir}`: the pack's directory in the store.
- `{dist}`: the space's `dist/`, made if it is missing, where results the
  Artifacts view lists belong.
- `{project}`: the space's name.
- `{args}`: a word on its own, replaced by whatever the caller typed after
  the verb, each word passed as one word.

So `aerie tool hexkit dump "a b" '$(id)'` runs `{dir}/bin/hexkit` with
exactly the arguments `dump`, `a b` and `$(id)`. Nothing is expanded.

A pack names at least one verb, with one exception from pack format 6: a
toolchain somebody packs (a manifest that says `"kind": "toolchain"`: a
compiler, an SDK) may name none. Its programs are on a session's `PATH`
from its `layout.bin`, which is all a compiler needs, and it adds no
command under `aerie tool`. An earlier AerieOS refuses a pack with no verb,
so such a manifest says `"format": 6`.

The install marks executable every file a verb, an install step or
`verify` runs by its path, the layout's `tool`, and the files in its `bin`
directories. A file committed without its executable bit, as a git host's web
editor commits one, still runs.

### What a pack can and cannot do

- Its verbs run as the node's job account, inside the session's view
  and network, like everything else a session runs. It gets no access a
  session does not already have.
- Its install steps write its own folder and nothing else, where the node
  gives them a view of their own ([Declared downloads](#declared-downloads),
  Where its steps run), and its receipt says whether it did.
- Its files are read-only to sessions, so a session cannot change what a
  verb runs.
- It runs only what its manifest says, at the commit an administrator
  approved.

## Wrapping someone else's tool

A tool's authors need never have heard of AerieOS. To give a session a
decompiler, say, write the pack yourself: a `bbtool.json` that declares
the tool's own release as its download, an `install.sh` that unpacks it,
and verbs that run it.

```json example
{
  "name": "ghidra",
  "label": "Ghidra",
  "about": "The NSA's reverse-engineering suite, run headless.",
  "maker": "National Security Agency",
  "format": 5,
  "framework": "7.10",
  "platforms": ["linux/amd64"],
  "terms": [{"label": "Apache-2.0", "url": "https://github.com/NationalSecurityAgency/ghidra/blob/master/LICENSE"}],
  "touches": {"hosts": ["github.com", "objects.githubusercontent.com"]},
  "install": {
    "fetch": [
      {"url": "https://github.com/NationalSecurityAgency/ghidra/releases/download/Ghidra_11.2.1_build/ghidra_11.2.1_PUBLIC_20241105.zip",
       "sha256": "0000000000000000000000000000000000000000000000000000000000000000",
       "to": "dl/ghidra.zip"}
    ],
    "steps": [["sh", "{dir}/install.sh"]],
    "verify": ["{dir}/ghidra/support/analyzeHeadless", "-help"]
  },
  "layout": {"tool": "ghidra/support/analyzeHeadless"},
  "verbs": {
    "analyze": {"about": "Decompile a binary headless, the results into dist/.", "usage": "FILE",
                "run": ["{dir}/ghidra/support/analyzeHeadless", "{dist}", "proj", "-import", "{args}"]}
  },
  "use": [
    {"about": "Imports a small file into a new project.",
     "files": {"blob.txt": "not much of a binary\n"},
     "run": ["{dir}/ghidra/support/analyzeHeadless", ".", "proj", "-import", "blob.txt",
             "-loader", "BinaryLoader", "-processor", "x86:LE:64:default", "-noanalysis"]}
  ]
}
```

The sha256 above is a stand-in, sixty-four zeros: put in its place what
`sha256sum` prints for the file you downloaded from the maker's release
page, and an install that is answered any other file stops there. The
address, the version in it and the tool's own options are the maker's to
change, so check them against the release you pin. `install.sh` beside
the manifest unpacks what was fetched, with no network:

```sh
#!/bin/sh
set -eu
d="$(dirname "$0")"
unzip -q "$d/dl/ghidra.zip" -d "$d"
mv "$d"/ghidra_*_PUBLIC "$d/ghidra"
rm "$d/dl/ghidra.zip"
```

Keep the two files in a git repository of your own and add it with **Add
your own**. A session then has `aerie tool ghidra analyze FILE`, and
nothing else of the tool's. A tool that needs something else on the node
to run (here a Java runtime) says so in its guidance, or names the system
packages that bring it under `system`.
