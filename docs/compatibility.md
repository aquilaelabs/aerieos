# What stays the same

Some of AerieOS is depended on by things outside the build that is
running: an install's own files from an older release, a node whose agent
is a version behind, an app on a phone, a script somebody wrote, a pack in
the catalog. This page lists each of those surfaces, who depends on it,
how it is versioned, and the test that holds it. `aerie lint` reads this
page: a surface listed here whose test is gone fails the build.

What is not on this page may change in any release: the dashboard's
layout, themes and wording, the notebook's views, the names of things
inside the image.

## What a release may do

- **A patch release** (1.0.1) changes nothing on this page. It adds no
  migration to what an install stores and moves neither number of the pack
  format.
- **A minor release** (1.1) may add: a setting, a route, a verb, a key in a
  manifest, a pack format, a migration. What was there keeps its meaning.
- **A major release** (2.0) is the only one that may take something away,
  and only what the minor releases before it marked as going.

Three rules follow from that and are held on their own:

- **Upgrades.** An install updates from any release to any later one in
  one step, from the oldest release the build still reads (the state
  floor, below). From 1.0 the floor does not rise within a major: any 1.x
  updates to any later 1.x, and a backup or a move bundle made by any 1.x
  opens in any later 1.x. Downgrades are not supported; the copy kept
  before an update is the way back.
- **Nodes.** A node whose agent is behind updates itself while it is idle
  and its sessions run on, inside the agent's compatibility window. Today
  the window is the minor (0.9); from 1.0 it is the major, so no 1.x
  release ends a node's sessions.
- **The catalog.** The vetted catalog serves the stable releases of the
  two newest minor lines and the newest dev build; an entry keeps a pin for
  each pack format those releases read.

## What an install stores

### The state of /config

- **Who depends on it**: every install that updates, and every backup.
- **Versioned by**: the state number stamped in `/config/state.json`, which
  is the newest file in `scripts/dashboard/statemigrations/`; the floor is
  `SUPPORTED_FROM` in `scripts/dashboard/stateversion.py`. A change to what
  is stored is the next numbered migration, and one a release shipped is
  never edited. A start refuses a `/config` newer than the build or older
  than the floor, and copies `/config` before it migrates.
- **Held by**: `scripts/dashboard/unit/test_state_version.py`,
  `scripts/dashboard/test/upgrade.mjs` (every later build starts on what
  each release left behind: a lived-in install under its own install key,
  with what it keeps sealed, an account with two-factor sign-in, a signing
  key, a design, a held change and a schedule),
  `scripts/dashboard/unit/test_snapshot_stores.py` (every store the code
  names is in that snapshot, is a kept answer, or is said absent with
  why), `scripts/dashboard/unit/test_upgrade_image.py`, and the `shipped`
  check of `scripts/lib/lint-checks.py`.

### A store that cannot be read

- **Who depends on it**: anyone whose state file was cut short or edited
  wrong.
- **Versioned by**: a rule, not a number. A file that is there and is not
  JSON is never written over; a copy is kept beside it and the Doctor
  names it.
- **Held by**: `scripts/dashboard/unit/test_statefile_guard.py`.

### Sealed values

- **Who depends on it**: every secret an install keeps (signing keys, git
  credentials, second factors, tokens), and a node's kept sign-ins.
- **Versioned by**: the mark a sealed value starts with (`BBSEAL2` on the
  controller, `BBTOK2` on a node). A new format is a new mark, and a value
  sealed in the format before it, by a release this one updates from, is
  opened and sealed again in the new one. Kept as text in a store, a seal
  is `sealed:1:KEYID:BASE64` (`scripts/dashboard/sealtext.py`): the
  wrapper's version, the name of the key it is under, the seal. The two
  spellings from before (`bbseal:` and `sealed:` with the seal alone) are
  read for good.
- **Held by**: `scripts/dashboard/unit/test_signing_sealed.py`,
  `scripts/dashboard/unit/test_tokenseal_formats.py`,
  `scripts/dashboard/unit/test_installkey.py`,
  `scripts/dashboard/unit/test_kept_bundles.py` (a value each release
  sealed, kept, and opened by every later build),
  `scripts/dashboard/unit/test_sealtext.py`.

### Backups and move bundles

- **Who depends on it**: every backup a person keeps, and a move between
  two controllers of different releases.
- **Versioned by**: the header (`BBBACKUP1`, `BBMOVE1`) and the `format` in
  the bundle's manifest, with the state number of the `/config` inside. A
  build reads every format on its list (`FORMATS` in
  `scripts/dashboard/move.py`), and a format is added there and never
  taken off. The manifest says how the bundle was sealed (`sealed_as`) and,
  for a backup, how its key is made from the password (`kdf`), so a later
  build reads what it was and derives the same key.
- **Held by**: `scripts/dashboard/unit/test_move.py`,
  `scripts/dashboard/unit/test_backup.py`,
  `scripts/dashboard/unit/test_kept_bundles.py` against the backup and the
  move bundle each release keeps (`tools/kept-bundles.py`), which the
  formats check of `aerie lint` holds unchanged.

### The toolchain store

- **Who depends on it**: every node's installed tools, read by the agent
  and by sessions of other releases.
- **Versioned by**: the first field of a tool's receipt (`.bb-receipt`),
  and the markers beside it.
- **Held by**: `scripts/dashboard/unit/test_receipt.py`,
  `scripts/dashboard/unit/test_toolchain_verified.py`,
  `scripts/dashboard/unit/test_install_interrupted.py`.

## Between machines

### The node agent's protocol

- **Who depends on it**: every enrolled node, whose agent may be a release
  behind the controller or ahead of it.
- **Versioned by**: `AGENT_VERSION` in
  `scripts/agent/aerieos_agent/__init__.py`, written WINDOW.BUILD. BUILD
  moves with every change to the agent; the window moves only for a break.
  The path an older agent takes to its own update (enroll, hello, work,
  the self-update job, the download) holds across every window:
  [nodes.md](nodes.md) lists it.
- **Held by**: `scripts/dashboard/unit/test_agent_version_check.py`,
  `scripts/dashboard/unit/test_auto_update.py`,
  `scripts/dashboard/unit/test_agent_older_refused.py`,
  `scripts/dashboard/unit/test_agent_applies.py`,
  `scripts/dashboard/test/agent.mjs` (a released agent, and the same one
  from the window before, enrolled, updated and given work).

### The device door

- **Who depends on it**: the Windows companion and anything else that
  signs in as a device.
- **Versioned by**: `DOOR` and `DOOR_MIN` in `scripts/dashboard/devices.py`.
  An app below the minimum is answered 426 with what to update.
- **Held by**: `scripts/dashboard/test/deviceapi.mjs` against
  `scripts/dashboard/test/device-api.json` (every endpoint and field an app
  reads), `scripts/dashboard/unit/test_app_compat.py`.

### The Files API

- **Who depends on it**: the editor extension, signed in as a device of
  its person's (a token of the kind editor from the device door, which
  opens a space's files, the status and an agent's session, and nothing
  else of the dashboard). An extension from before that kept the cookie a
  browser's sign-in gives, and is answered as it was.
- **Versioned by**: `API` and `API_MIN` in `scripts/dashboard/files.py`,
  refused the same way.
- **Held by**: `scripts/dashboard/test/deviceapi.mjs`,
  `scripts/dashboard/test/editor.mjs`,
  `scripts/dashboard/unit/test_app_compat.py`,
  `scripts/dashboard/unit/test_editor_token.py`.

### The phone app's API

- **Who depends on it**: the Android app, which a person updates on their
  own schedule.
- **Versioned by**: `APP_API` in `scripts/dashboard/server.py`, equal to
  `apps/android/api-surface.json`, and `APP_API_MIN`, the oldest the
  controller still answers: an app below it is answered 426 with what to
  update, on every route but the one that says where the newer app is. A
  field the app reads is added to, never retyped; one is removed only in
  the release after the app stopped reading it.
- **Held by**: `scripts/dashboard/test/appapi.mjs`,
  `scripts/dashboard/unit/test_app_compat.py`.

### A session's command

- **Who depends on it**: the `aerie` a session runs, which is the copy its
  node holds and may be a build older than the controller.
- **Versioned by**: `SESSION_API` and `SESSION_API_MIN` in
  `scripts/dashboard/server.py`, said by the command with every request
  (`CLI_API` in `scripts/lib/bbapi.py`). A command below the minimum is
  answered 426 with what brings it up to date. A route the command calls
  only ever gains fields.
- **Held by**: `scripts/dashboard/test/sessionapi.mjs` against
  `scripts/dashboard/test/session-api.json` (every call the command makes
  and every field it reads), `scripts/dashboard/test/reads.mjs`,
  `scripts/dashboard/unit/test_app_compat.py`.

### The contracts themselves

- **Who depends on it**: every released app, extension and command: each
  reads the controller by the contract its release carried.
- **Versioned by**: the newest release's copies of
  `apps/android/api-surface.json`, `scripts/dashboard/test/device-api.json`
  and `scripts/dashboard/test/session-api.json`. The tree's only add to
  them; what a released client had stopped reading is taken out by naming
  it in the contract's `dropped` list.
- **Held by**: the contracts check of `aerie lint`
  (`scripts/lib/lint-checks.py`),
  `scripts/dashboard/unit/test_contracts_additive.py`.

### The dashboard's routes

- **Who depends on it**: the page, a session's `aerie` command on a node,
  and the apps above.
- **Versioned by**: the route record in `scripts/dashboard/server.py`,
  printed as [api.md](api.md). Each route names what it asks of its caller
  and who calls it, read off the callers' own code: a route only the page
  calls may change with the page, in the same release, and one a command
  or an app calls is held by that client's contract above.
- **Held by**: `scripts/dashboard/unit/test_route_record.py`,
  `scripts/dashboard/unit/test_session_routes.py`,
  `scripts/dashboard/unit/test_route_gates.py`,
  `scripts/dashboard/unit/test_api_callers.py`, and `tools/api-doc.py`.

### Sign-in

- **Who depends on it**: every signed-in browser, device, node and session.
- **Versioned by**: the cookie's name and the prefix each kind of token
  starts with. A session's token says its space first, which the command
  on a node reads; a token laid out another way takes another prefix.
- **Held by**: `scripts/dashboard/test/auth.mjs`,
  `scripts/dashboard/unit/test_cookie_secret.py`,
  `scripts/dashboard/unit/test_enroll_agent_checked.py`,
  `scripts/dashboard/unit/test_session_token_ends.py`.

### What a node keeps

- **Who depends on it**: the agent on every node, which may be put back to
  the build before it when an update does not come up.
- **Versioned by**: `NODE_FORMAT` in
  `scripts/agent/aerieos_agent/stores.py`, written into `node.json`. Keys
  are added and none changes its meaning, so every agent starts on the file
  whichever agent wrote it; the notes an update leaves say theirs too.
- **Held by**: `scripts/dashboard/unit/test_agent_state_save.py`,
  `scripts/dashboard/unit/test_agent_way_back.py`.

## What people type and scripts read

### The aerie command

- **Who depends on it**: people, sessions, and scripts in a space's
  repository.
- **Versioned by**: its help, which is [reference.md](reference.md) word
  for word, and whose last block says who each verb is for (public, a
  session's, or internal: `scripts/lib/verb-audience`) and how a verb ends
  by its exit code (done, failed, held, denied, unanswered). A public
  verb's name, flags and exit codes stay within a major release. Listing,
  removing and making are `list`, `remove` and `add` on every verb, and a
  spelling a verb had before keeps working (`scripts/lib/verb-words`).
- **Held by**: `scripts/dashboard/unit/test_cli_verbs.py` (every verb is
  said once, and every verb the briefing, the shipped rules, an agent's
  allow rules and the docs name exists),
  `scripts/dashboard/unit/test_exit_codes.py`, and the help check of
  `aerie lint` (`tools/bb-ref.sh`).

### What a verb prints as data

- **Who depends on it**: a script that reads a verb's `--json`, and the
  command's own parts on a node, which read `aerie settings --json` from a
  controller that may be a build newer.
- **Versioned by**: the `format` each document says first, with its
  `kind`. Within a format a document only gains fields. `aerie settings
  --json` prints the fields its verb names (`JSON_FIELDS` in
  `scripts/lib/settings-verbs.py`), never the stored record as it stands.
- **Held by**: `scripts/dashboard/unit/test_settings_show.py`,
  `scripts/dashboard/unit/test_records.py`,
  `scripts/dashboard/test/reads.mjs` (the rules' document, and the plain
  list an older command is still answered).

### The Agents may dials

- **Who depends on it**: every space's stored settings, the briefing a
  session reads them in, and `aerie settings`.
- **Versioned by**: `DIALS` in `scripts/dashboard/prefs.py`: each dial's
  key, the name it is shown by, and what it is when nothing is set. A key
  is not renamed; a dial is added at the end.
- **Held by**: `scripts/dashboard/unit/test_dials_once.py`,
  `scripts/dashboard/unit/test_dials_line.py`.

### Records as data

- **Who depends on it**: a script that reads `aerie roadmap`, `bug`,
  `rules`, `wiki`, `design` or `map` with `--format json`.
- **Versioned by**: `FORMAT` in `scripts/dashboard/records.py`, the
  `format` of the document. A reader refuses a format newer than its own.
- **Held by**: `scripts/dashboard/unit/test_records.py`.

### A space's design as a record

- **Who depends on it**: a record somebody kept from `aerie design json`,
  saved back later or on another install.
- **Versioned by**: `RECORD_FORMAT` in `scripts/dashboard/design.py`, the
  record's `format`. One that says none is read as the first; a later one
  than a build reads is refused whole.
- **Held by**: `scripts/dashboard/unit/test_design.py`.

### A change held for a person

- **Who depends on it**: a session's change that waits for its person's
  answer, sometimes across an update.
- **Versioned by**: `RECORD_V` in `scripts/dashboard/pending.py`. Its
  stored arguments are handed to the function as it is now, by name.
- **Held by**: `scripts/dashboard/unit/test_pending_fit.py`.

### Settings in the environment

- **Who depends on it**: every compose file, template and
  `controller.env` people keep.
- **Versioned by**: the table in [reference.md](reference.md). A setting
  that is going is marked deprecated there for a release first.
- **Held by**: the `settings` check of `scripts/lib/lint-checks.py`,
  `scripts/dashboard/unit/test_features_off.py`.

### What a session is handed

- **Who depends on it**: every coding agent's session, on a node whose
  bundle may be another build's.
- **Versioned by**: the briefing's topics and the house rules' format.
- **Held by**: `scripts/dashboard/unit/test_preamble_topics.py`,
  `scripts/dashboard/unit/test_rule_hooks.py`,
  `scripts/dashboard/unit/test_dials_line.py`.

### What a space's repository carries

- **Who depends on it**: every repository AerieOS versions, builds or
  releases.
- **Versioned by**: the conventions themselves: `VERSION`, the changelog's
  headings, the tags' shapes, the names of builds in `dist/`, the lines a
  test run prints, and the files under `.aerie/` (`version-stamp`,
  `release-files`, `after-release`, `discord.yml`, and `release.json`, where
  a repository asks for a release rule by name). The one list of them is
  `scripts/lib/repofiles.py`; a place a file was read from before is still
  read, after the one under `.aerie/`.
- **Held by**: `scripts/dashboard/unit/test_version_read.py`,
  `scripts/dashboard/unit/test_changelog_prerelease.py`,
  `scripts/dashboard/unit/test_version_on_a_tag.py`,
  `scripts/dashboard/unit/test_version_follow.py`,
  `scripts/dashboard/unit/test_dev_builds.py`,
  `scripts/dashboard/unit/test_testreg.py`,
  `scripts/dashboard/unit/test_repofiles.py`.

### The code map

- **Who depends on it**: `aerie map` on a tree another build indexed.
- **Versioned by**: `FORMAT` in `scripts/lib/codemap.py`, in the file's
  name (`.bb-map/map5.json`); an index of another format is rebuilt.
- **Held by**: `scripts/dashboard/test/codemap.mjs`,
  `scripts/dashboard/unit/test_codemap_split.py`.

## Addresses

### The page's addresses

- **Who depends on it**: bookmarks and links people keep.
- **Versioned by**: a rule: an address that moved keeps opening the page it
  named.
- **Held by**: `scripts/dashboard/test/repos.mjs`,
  `scripts/dashboard/test/perms.mjs`.

### Health and metrics

- **Who depends on it**: a monitor somebody pointed at the controller.
- **Versioned by**: the names of the metrics and the keys of the health
  answer.
- **Held by**: `scripts/dashboard/test/jobs.mjs`.

### What an install asks of the project's site

- **Who depends on it**: the site, which must answer every released
  build's question.
- **Versioned by**: the query's keys.
- **Held by**: `scripts/dashboard/unit/test_count.py`.

### A webhook's body

- **Who depends on it**: whatever a person pointed a notification at.
- **Versioned by**: the body's `format` (`WEBHOOK_FORMAT` in
  `scripts/dashboard/reach.py`). A key is only ever added; each row carries
  its kind and a key that stays the same while the row stands.
- **Held by**: `scripts/dashboard/unit/test_reach.py`.

## Releases

### A release's files and its signature

- **Who depends on it**: every installed updater, the USB maker, and
  anybody who checks a download.
- **Versioned by**: `.release-files` at the tag, and the signature's
  namespace by the tag's shape (`config/release-signers`). A signer is
  taken away only by a release another key signed, and a key once revoked
  (`config/release-revoked`) is never a signer again.
- **Held by**: `scripts/dashboard/unit/test_release_files.py`,
  `scripts/dashboard/unit/test_release_signing.py`,
  `scripts/dashboard/unit/test_release_sign_tool.py`,
  `scripts/dashboard/unit/test_release_signers_file.py`,
  `scripts/dashboard/unit/test_release_key_file.py`,
  `scripts/dashboard/unit/test_release_attach.py`.

### Finding a newer release

- **Who depends on it**: every install's update check.
- **Versioned by**: the channel (stable or dev) and the release line a
  machine follows.
- **Held by**: `scripts/dashboard/unit/test_releasecheck.py`,
  `scripts/dashboard/unit/test_release_channel.py`.

### The installed system's disk

- **Who depends on it**: every machine installed from the USB edition,
  whose disk was laid out once.
- **Versioned by**: `image/partitions.sh`, and the marks of the regions the
  USB maker fills. What a laid disk fixes for good (the sizes of the ESP
  and a slot, the partitions' order and UUIDs, GRUB itself, the words on
  the kernel's line, the regions' sizes) is listed in
  [image.md](image.md); everything else of the disk follows the image. A
  parity disk's partition label (`aerie-p1` and on) is fixed the same way.
- **Held by**: `scripts/dashboard/unit/test_image.py`,
  `scripts/dashboard/unit/test_osimage.py`,
  `scripts/dashboard/unit/test_stick.py`,
  `scripts/dashboard/unit/test_firstboot.py`.

## The catalog

### The pack format

- **Who depends on it**: every pack in the catalog and every pack somebody
  wrote for themselves.
- **Versioned by**: `FORMAT` and `MINOR` in
  `scripts/dashboard/packformat.py`. [tool-packs.md](tool-packs.md) says
  what is fixed and how it grows.
- **Held by**: `scripts/dashboard/unit/test_packformat.py`,
  `scripts/dashboard/unit/test_corpus_runs.py` (manifests kept from every
  format, each read and installed by every later build), and the `formats`
  check of `scripts/lib/lint-checks.py`.

### The signed index

- **Who depends on it**: every install's Library.
- **Versioned by**: the index's `version`, the moment it was made (never
  an older one after a newer), and the key in `config/catalog.pub`.
- **Held by**: `scripts/dashboard/unit/test_catalogindex.py`,
  `scripts/dashboard/unit/test_catalog_test_key.py`.

### Labels made under the first name

- **Who depends on it**: everything already made with one of them: the
  catalog's keys and signatures (`config/catalog.pub`), the install key's
  and an account key's fingerprints, a sealed value, a move bundle and its
  token, the sign-in cookies' key, a VM's metadata namespace.
- **Versioned by**: nothing: they are made from `PRODUCT_ORIGIN` in
  `scripts/lib/names`, the word the product was first called by, which a
  rename leaves as it is, so they are permanent.
- **Held by**: `scripts/dashboard/unit/test_product_names.py`,
  `scripts/dashboard/unit/test_catalogindex.py`.

### Short tags

- **Who depends on it**: what reads a token, a cookie, a header, a pack or
  a mark already made: every install, node, app and catalog pack.
- **Versioned by**: nothing: they are short tags, not the product's name,
  and fixed for good. The token prefixes `bbe_`, `bbn_`, `bbd_` and `bbs_`;
  the `bb_session` cookie and the `X-BB-` headers; a pack's `bbtool.json`
  and an app's `bbapp.json`; the marks `BBSEAL2`, `BBMOVE1`, `BBBACKUP1`
  and `BB-MIRROR-1`; the node's `bb` and `bbu-` accounts; the `.bb-`
  marker files; the `bb-` names of the snapshots AerieOS takes (by which
  it knows its own from a person's and prunes them); and a backup copy's
  `.bbbackup` suffix, by which a restore finds the copies on a pool. With them, the words made under today's name that are
  already stored or on a disk: a space repository's `.aerie/` folder, a
  bundle's `.aeriemove` suffix, the marker files `.aerie-project`,
  `.aerie-snapraid` and `.aerie-modes`, the catalog's tier `aerie` and its
  folder `packs/aerie/`, and the editor extension's `aerieosApi` key. A
  rename of the product touches none of them.
- **Held by**: `scripts/dashboard/unit/test_session_token_ends.py`,
  `scripts/dashboard/unit/test_packformat.py`.
