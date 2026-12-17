# Layout

```
README.md                        the front page: what it is, why to try it, how to start, and the way into docs/
CLAUDE.md                        working inside this repository: what a session here is told
CONTRIBUTING.md                  a person's way in: a checkout, seeing a change, proving it, the house rules, landing it
SECURITY.md                      how to report a vulnerability privately, and what happens next
CHANGELOG.md                     the user-facing record, by release and category; aerie changelog writes it
VERSION                          this repository's own version, moved per commit by tools/version-stamp
LICENSE                          the Apache License 2.0
NOTICE                           the copyright line the license's notice section asks a redistribution to keep
.gitignore                       what the tree leaves out of git; .dockerignore what the image build leaves out of its context
.dockerignore                    (see .gitignore)
ruff.toml                        the python linter's settings for the controller; scripts/agent/ruff.toml pins the agent's to a Rocky node's python
Dockerfile                       image definition
docker-compose.yml               compose variant of the stack
.env.example                     annotated compose configuration
lab/compose.yml                  the lab's Gitea and Forgejo for aerie tests lab, a stack of its own beside the dev instance
lab/.env.example                 the lab's one setting: the address other machines reach it at
lab/stick-walk/.gitignore        what a walk leaves in its own folder
lab/stick-walk/README.md         a first run walked on a real stick image in QEMU, blank disks and a reboot included
lab/stick-walk/go.sh             the whole walk from a blank machine
lab/stick-walk/iso.py            the installer ISO in a VM as a person installs it: boot, the console's keys and screen, the installed disk after
lab/stick-walk/person.mjs        one browser step of it, its sign-in kept
lab/stick-walk/rehearse.py       the move off another NAS rehearsed on the walked stick: the branch's agent handed in and run, its checks read back
lab/stick-walk/rehearse-inside.py  that rehearsal, run as root on the stick: the old system's disks laid out, adopted, its VM defined and cloned, the array taken over and checked, every checksum compared
lab/stick-walk/rescue.py         the boot menu's Rescue picked over serial
lab/stick-walk/steps.mjs         the steps a person takes
lab/stick-walk/walk.py           the VM: its stick and disks, boot, stop, and root on its second serial port
platforms/                       each place the container edition installs, its template and generated files; the installed
                                 edition's own parts (host/, modules/, installer/, image/) land beside it as they are built
  unraid/aerie-workshop.xml          Unraid Docker template (one-click updates)
image/                           AerieOS, the appliance image the installed editions are made from: Debian stable by mkosi, pinned to the snapshot in SNAPSHOT, the controller staged in, sealed as a squashfs and laid into a disk with two root slots by build.sh; docs/image.md says what persists and how it boots
  SNAPSHOT                       the snapshot.debian.org timestamp every package is pinned to
  mkosi.conf                     the tree: Debian trixie, its packages (the controller's own come from config/controller-packages.tsv)
  mkosi.postinst                 inside the tree once its packages are in: install-controller.sh --stage, apt diverted, the services enabled
  mkosi.sandbox/                 apt's settings for a dated snapshot (its Release files are past their date by design), and NVIDIA's container toolkit source with its key
  mkosi.extra/                   what is laid into the tree: the initramfs script that mounts /var and /etc's overlay, fstab, the slot tool, the apt stub, the first-boot unit, the boot's own settings and the stick's network file, the data partition grown to its disk, the screen's login during a first setup, the installer and its unit, nouveau kept off an NVIDIA card (etc/modprobe.d)
  partitions.sh                  the disk's fixed partition UUIDs, sizes and labels, one place for build.sh, the initramfs, fstab and GRUB
  grub.cfg                       GRUB's menu on the ESP: the two slots, bb_slot from grubenv naming the one to boot
  iso-grub.cfg                   the ISO's menu: the same root run live from the medium, and where a new machine starts; it offers no installer
  lay-disk                       one disk laid out as AerieOS: the partitions, GRUB for both firmwares, slot A and the data partition; build.sh runs it on a loop device, the installer on a person's disk
  seal-root                      a root slot sealed: its dm-verity tree written after the squashfs in the same file, the tree's root hash put on the end of the initrd that boots it; build.sh runs it, and it needs no root
  ovf.xml                        the OVA's descriptor (the VM disk for VMware and VirtualBox), its marks filled by build.sh
  build.sh                       the build: mkosi, the squashfs, the disk on a loop device with GRUB for UEFI and BIOS, the stamps
scripts/
  entrypoint.sh                  the container's boot: uid remap, the timezone, then lib/boot.sh's steps and gosu
  host-boot.sh                   a bare-metal install's boot under systemd: lib/boot.sh's steps, then setpriv to its account
  supervisor.sh                  keeps the box alive; the graceful shutdown
  mint-runner-token              root-only token helper (one of the two sudo commands)
  deploy-key                     root-only deploy key helper: make, keep, forget, load; each key sealed under the install key and opened only into the ssh agent (the other)
  root-hook                      root-only helper keeping the root startup hooks an administrator approved (list, approve, revoke, check); a start runs one only as approved
  secrets-carry                  root-only carrier of the secrets folder across a move on a machine of its own: pack, land (a third sudo command there)
  healthcheck.sh                 docker healthcheck
  aerie                          in-container helper CLI
  bb                             what an older agent calls in the bundle until it updates; no PATH carries it
  as-builder                     privilege-dropping wrapper for docker exec
  lib/common.sh                  shared shell helpers
  lib/host-env.sh                the image's ENV, the release's stamp and the env file, for a bare-metal install's service and its aerie
  lib/boot.sh                    the boot's steps both installs take: secrets shield, ssh-agent, home seed, hooks, state gate
  lib/controller-packages.sh     the controller's package list read one way, for the Dockerfile and a bare-metal install
  lib/relay-verbs                the aerie verbs a node relays to the controller (aerie and bbrelay.py both read it)
  lib/verb-audience              who each verb of the command is for (public, session, internal), read by aerie help for its last block
  lib/verb-words                 one word each for listing, removing and making (list, remove, add): where the word shown is turned into the word a verb was written with, before the verb or the relay reads it
  lib/repofiles.py               what AerieOS reads from a space's repository, the one list: each file under .aerie/ with the place it was read from before, and the release rules a repository asks for by name
  lib/sdk.sh                     the toolchain manager: `aerie toolchains`, sourced by aerie
  lib/preflight.sh               `aerie tests preflight`, sourced by aerie
  lib/bbapi.py                   the controller's API from aerie: one client, the loopback or AERIE_CONTROLLER, pinned https
  lib/say.py                     the command's own `ERROR:` line a helper ends on with exit code 1, and the check of an answer for one
  lib/names                      the product's names, said once: the name shown, the command, the word its own lines start with, the variables' prefix, the slug of paths and units, the addresses, and the earlier names still answered to; a shell sources it (lib/common.sh), lib/product.py reads it
  lib/product.py                 the names table's reader for python: NAME, COMMAND, said and the rest, and env(), a variable under today's prefix or an earlier one
  lib/takeover.sh                a shell's half of the names: the table read, a variable set under an earlier prefix taken over under today's, and product_unset, product_mirror, product_today and product_forget; sourced by lib/common.sh and lib/host-env.sh
  lib/cmdreads.py                whether a shell line only reads, which no coding agent need ask its person about: the one list of commands and the options that take one off it
  lib/cmdmatch.py                which commands a shell line runs, read as a shell splits it, for a rule that refuses
  lib/rulehook.py                what a session's hooks keep about the house rules: what fired, the guard list, a refusal's words; and what the hooks share, the node test, the word to the controller's hook endpoint and the stores' writer
  lib/owndir.py                  a folder of the user's own at a path known in advance: made 0700, refused where the name is a link, a file or another user's (bb_own_dir in common.sh is the shell's)
  lib/scopedir.py                where an account keeps what it has for one space on this machine: the one builder of that path in Python, for bbapi and the hooks (bb_scope_dir in common.sh is the shell's)
  lib/sealfile.py                what a root helper in shell keeps, sealed and opened under the install key by the controller's own seal (the deploy keys)
  lib/syncwait.py                a session's aerie on a synced node waits for its copy to be in step with the controller's
  lib/codemap.py                 the code map aerie map answers from: an index over the tree, rebuilt when a source is newer
  lib/trace-verbs.py             aerie dashboard trace: what the server was asked over a window, by endpoint and asker
  lib/pin-fetch                  one file a table pins (config/image-tools.json), kept only when it is the pinned bytes: the image and the bare-metal installer fetch their own tools with it
  lib/sdkmeta.py                 reads config/toolchains.json for aerie (on a node, the catalog's newer rows beside it where the bundle carries them), with the tool packs beside it: fields, argv, versions, what a download is held to (its publisher's word, a pin, a signature), the files a row carries into its directory and an install's receipt
  lib/toolpack-run.py            `aerie tool PACK VERB`: a tool pack's verb from its manifest, the caller's words in place of {args}
  lib/docker-probe.py            which daemon is live, for `aerie doctor` and the boot log
  lib/log-split.sh               splits a long-running process's output: all of it to its own file, warnings to the boot log
  lib/supervise.sh               what the supervisor asks of the dashboard: its pid by the file it leaves, and a JSON string for the saved sessions
  lib/embedded.py                pulls scripts and python out of quoted heredocs so `aerie lint` sees them
  lib/waits.py                   the wait for a person's Allow and the job-log stream, shared by the verbs below
  lib/devapp-verbs.py            `aerie devapp`: status, rebuild, test, new, env, remove, ls, log, start, stop, restart
  lib/capture.py                 `aerie capture`: the sources anything that draws gives (a page, the emulator, an X display) and a shot at rest
  lib/reel.py                    `aerie capture reel`: the frames of a recording that changed, stamped and tiled
  lib/pagecap.mjs                a page opened for a shot or a reel: the browsers installed, a device or a size, and the credential to the trusted origins alone
  lib/touch.py                   `aerie emu touch` and a drive script's $AERIE_TOUCH: a tap, hold or glide with its timing kept, through sendevent
  lib/hand.py                    a finger's path through points for a glide (curved, eased, overshooting, wobbling, by seed), played by `aerie emu touch` and `aerie phone touch`
  lib/sound.py                   `aerie tool sound`: sound effects from sfxr's presets and plain tones, into dist/sound/ as OGG with a waveform and a spectrogram (ffmpeg)
  lib/cilog-hosted.py            `aerie ci-log` for a project on GitHub's own runners: the runs and a run's failed jobs, from the controller
  lib/docs.py                    `aerie tool docs`: a document as Markdown (markitdown) or its pages as pictures (PyMuPDF), run with the documents toolchain's Python
  lib/poppler.py                 the pdftoppm and pdfinfo Claude Code's PDF reader asks for, drawn with PyMuPDF; the documents toolchain installs them
  lib/bbftp.py                   bb-ftpd: one project's tree over FTPS, each login asked of the controller through the agent; the ftp toolchain installs it
  lib/gradle-local-build.gradle  the Gradle init script bb-tty puts in a project's Gradle home: its build folders on the node's disk, linked from app/build
  lib/tmux.conf                  AerieOS's tmux settings: the controller copies them to ~/.tmux.SLUG.conf (the product's slug, or the one the home has it by), bb-tty applies them to a node's tmux server
  lib/tmux-keys.conf             the keys the dashboard's terminal sends down its socket (a line of history up or down, leaving copy mode before what is typed), which bb-tty gives every tmux server before each attach
  lib/gpu.py                     `aerie gpu`: the node's NVIDIA card from where a session stands, and a turn on it for a heavy job
  lib/tidy.py                    `aerie tidy`: what a task left holding (its emulator, the card, build daemons, browsers, /tmp) given back
  lib/unitpar.py                 `aerie tests unit` across the cores: the modules dealt by their last measured seconds, one unittest process per core, a module that failed run once more alone and said as flaky when it passes then
  lib/flakes.py                  the harness's flakes on record: a line for each suite that failed in a whole run and passed run again, with the first check that failed; `aerie tests flakes` counts them and preflight fails on one it ran
  lib/bisect-suite.py            `aerie tests bisect`: the first commit between two where a suite fails, by halving and running it --at each; a suite that has flaked is run three times a commit
  lib/roottier.py                `aerie tests root`: the root tier's runner, as root in a container alone, a skip failing it (tools/root-tier.sh, `aerie devapp test root-tier`)
  lib/bottleneck.py              what bounded a run of the dashboard suites, from its own numbers: the floor, the machine, the reruns
  lib/browser.mjs                `aerie browser`: Chrome or Firefox with an unpacked extension loaded, on its own port and profile, driven and stopped by one verb
  lib/proc-verbs.py              `aerie proc`: this account's processes by a word of their command line, listed, ended or waited for, never the call's own shell
  lib/container-verbs.py         `aerie container`: status and new
  lib/discord-verbs.py           `aerie discord`: a space's Discord server from a session through /api/discord, its status, pull into .aerie/discord.yml, plan and apply, an ask followed to its answer
  lib/k8s-verbs.py               `aerie k8s`: a space's Kubernetes environments from a session through /api/k8s, status, a pod's log, deploy and rollback, an ask followed to its answer and a job to its end
  lib/pack-verbs.py              `aerie tool search` and `aerie tool install`: the vetted catalog looked through, a shipped toolchain or a pack asked for on the session's node as the space's Install a tool pack setting says
  lib/schedule-verbs.py          `aerie schedule`: a space's own schedules from a session through /api/space-schedules, add with its ask followed to its answer, ls, pause, resume, run and rm
  lib/vm-verbs.py                `aerie vm`: a project's VMs listed, made, started, stopped, snapshotted and removed
  lib/phone-verbs.py             `aerie phone`: status and run
  lib/root-verbs.py              `aerie root`: status and run
  lib/report.py                  `aerie report`, and file/close from AerieOS's side
  lib/pc.py                      `aerie pc`: a person's Windows PC lent to the project, its verbs asked and their results read
  lib/diag.py                    `aerie diag`
  lib/node-log.py                `aerie logs --node`
  lib/login-check.py             `aerie login --check`: who this account is signed in to each agent as on this machine, told to the controller
  lib/login-flow.py              `aerie login --flow` and `--out` for every coding agent, shipped or a pack's: its sign-in's own screens worked from what its row or its pack says of them, the link sent up and the code typed in
  lib/emu-job.py                 `aerie emu` as a job on the project's node
  lib/run-job.py                 `aerie run`: the snapshot, the job, the log back
  lib/build-or-test.py           the command, place and outputs `aerie build` and `aerie test` read from the settings
  lib/git-policy.py              `aerie git policy`
  lib/relay.py                   a notebook verb relayed from a node to the controller
  lib/release-edit.py            `aerie version release --edit`: the notes and files read where it is typed, the edit asked over the API
  lib/forge-verbs.py             `aerie forge`: a verb and its arguments asked of the controller, which works the git host with the project's token
  lib/controller-stamp.py        the controller's build, for `aerie status` and `aerie catchup`
  lib/dash.py                    the dashboard's modules loaded by path for the notebook verbs, and the account name and "who wrote it" they share
  lib/markup.py                  YAML's subset, JSON, TOML, XML and Markdown's headings read in the standard library, for the records and the code map
  lib/roadmap-verbs.py           `aerie roadmap`
  lib/bug-verbs.py               `aerie bug`
  lib/brief-verbs.py             `aerie brief`: a new project's brief, and bb-tty's take of it for a first session
  lib/design-verbs.py            `aerie design`: a project's design language and pages, as the notebook's Design view keeps them
  lib/wiki-verbs.py              `aerie wiki`: a project's wiki pages, listed, shown, saved and removed under Agents may: Write the wiki
  lib/transcripts-verbs.py       `aerie transcripts`: the account's own conversations with each agent on a project, listed and printed
  lib/memory-verbs.py            `aerie memory`: the account's memories on a repository, kept for every coding agent, listed, read, added and forgotten
  lib/undo-verbs.py              `aerie undo`: one change to the notebook taken back by its id
  lib/nb-history.py              `aerie history`: the notebook's logs merged
  lib/histflags.py               the flags every notebook history verb takes (-n, --all, --since, --find), read one way
  lib/rules-verbs.py             `aerie rules`, except check
  lib/rules-check.py             `aerie rules check`: a rule's check command, run in this tree
  lib/tests-verbs.py             `aerie tests`: the registry verbs
  lib/tests-verdict.py           what went wrong, from a run's log (aerie tests last, the end of a run)
  lib/tests-away.py              which node a project's suites go to: the test node its settings name, its workers from its cores and memory, its queue
  lib/preamble-verbs.py          `aerie preamble`
  lib/router-key.py              `aerie router-key`: the model router's address, this project's own key and its models
  lib/findings-verbs.py          `aerie findings history` and `aerie findings sample`
  lib/settings-verbs.py          `aerie settings`: show, set for build, test and outputs, and node from a controller shell
  lib/projects-adopt.py          `aerie projects adopt`: a folder already under the share made a project
  lib/sign-verbs.py              `aerie sign`: a build signed on the node with one of the project's keys, and its keys and mapping
  lib/busy-verbs.py              `aerie node busy` and `aerie node wait-quiet`: how busy this node is before a measurement
  lib/users-verbs.py             `aerie users`: list, claim, passwd, add, token
  lib/nodes-verbs.py             `aerie nodes` (and enroll-token) and `aerie ci-labels`
  lib/jobs-verbs.py              `aerie jobs`
  lib/work-verbs.py              `aerie work`
  lib/version-verbs.py           `aerie version`
  lib/changelog-verbs.py         `aerie changelog`
  lib/token-verbs.py             `aerie token keep`
  lib/agentids.py                the coding agents this place runs, as rows, for the programs that cannot import the dashboard: the bundle's config/agents.json (every agent's pack as the controller read it), which bb-agent-hook, bb-tty, login-list.py and login-flow.py read an agent from, and the two stored words that are no agent's own
  lib/login-list.py              `aerie login --list`: every account this machine is signed in as, each agent's read from what its sign-in data says (who_of), and the sign-out that forgets keys
  lib/doctor-probes.py           egl, project node, commit identity, session-capable node, signed-in account
  lib/lint-checks.py             aerie lint's own checks: runner label pinning, XML well-formedness, settings agreement
  lib/routegates.py              what each handler of the dashboard's API asks of its caller, read off its own checks: the names the route record carries, which a unit test holds to this and docs/api.md prints
  lib/addresses.py               where an install asks the project for its releases, a release's files and the catalog: the site first and where each is kept behind it; the one list the agent's, the stick maker's and the installer's copies are held to
  lib/releasepub.py              config/aerieos-release.pub read one way, for the Enroll script, the build's signer and aerie lint: the key and its spare, or none and why
  lib/bundleparts.py             what a release ships in the bundle a node fetches, and the list of those files a release signs: the parts, their files without Python's bytecode, and one line a file with its sha256; read by the controller's bundle and tools/sign-agent.py
  lib/skillsshipped.py           the agent skills AerieOS ships (config/skills), by name, and the one name a space's settings switch them off by: read the same on the controller and from a node's bundle
  startup.d/*.sh                 startup hooks
  dashboard/                     web dashboard: server.py (the routes, the transport and the gates, each handler one call
                                 into a module beside it); index.html (the markup); page-*.css (the stylesheet, a cascade layer a file);
                                 one tab-*.js per document tab, one nb-*.js per notebook view (nb-core.js is the
                                 notebook itself), one page-*.js per part of the page that is neither, all strict,
                                 all pure declarations, served by name from the page's own script tags
    server.py                    the routes, the transport and the gates; each handler one call into a module beside it; wire() joins the modules when the server starts, and importing the file runs nothing
    index.html                   the markup, and the head's script that reads the theme before the first paint
    page-*.css                   the stylesheet, a cascade layer a file: page-skin.css (the tokens, the schemes, bare elements), page-components.css, page-surfaces.css, page-overrides.css
    terminal.html                one terminal on a page of its own: a tab popped out of the dock, and the Android app's session screen
    tab-*.js                     one per document tab (Docker, Nodes, Clusters, Jobs, Schedules, nginx, Scanners, Storage, Library, a Library entry's own page, Installed, an installed thing's own page, Files, Toolchains, Agents, Emulator, Phone, Apps, Settings, Keys, Audit, Users, Profile, Findings, Projects)
    nb-*.js                      one per notebook view; nb-core.js is the notebook itself
    page-*.js                    one per part of the page that is neither: the state, the tabs, the panes and the dock, a project's rows, the polls, the bell, the doctor and the rest
    page-packbuilder.js          the pack builder: its table of fields (held to packformat.KEYS by unit/test_packbuilder.py), its core (plain data in and out: the form's state, the pack's files, their zip, the pointer file) and its form, drawn with the page's own form parts; nothing of the dashboard is in it, since the website serves the same file, and unit/packbuilder-core.mjs runs it with node alone
    page-boot.js                 what runs as the page loads, a function a part, called in order by boot(), which index.html runs once every script is in
    static/                      the favicon set and the SVG marks the page draws
    vendor/                      xterm.js 5.5.0 and its fit addon 0.10.0 as npm publishes them, with xterm's MIT license, served by name under /vendor/
    bb-tty                       what a terminal runs: which tmux session it is, and whose
    bb-agent-hook                AerieOS's guards held for every coding agent through its own hooks: the agent's payload said in the one shape the guards read, the same guards run, and the answer written the agent's own way, all from its row
    bb-codex-trust               AerieOS's own Codex hooks trusted for one launch, by the hashes that Codex reports for them
    bb-check-relay               the relay's own check, run by aerie tests preflight
    bb-gate                      the hook every tool call asks before it runs, on a node
    bb-prompt-relay              a node session's prompts and answers, back to the controller
    bb-work-note                 what a session is changing, for the overlap warning, and the named rules its file raises
    bb-rule-hook                 refuses a shell call a rule refuses, hands a definition grep the map's answer, and says the named rules again after a summary
    users.py                     who may sign in, and what they are allowed to see (docs/users.md)
    roles.py                     roles and permissions: a grant is a capability on a scope, a role a named set of them, in roles.json; the gate (users.may) reads them
    prefs.py                     which model and effort a project's sessions run on, per agent
    settings.py                  controller settings, the things that used to be environment variables; switches, a text and two secrets never shown back
    storage.py                   the Storage page's answer: the nodes an account holds the area on, each project's folders where it may see the project, the rest as one line
    history.py                   reporting for the controller's own machine: the heartbeat's samples kept for weeks at falling resolution, one file per node under the state, read by /api/history
    extmounts.py                 the other disks and shares the controller's own machine mounts: the record, a share's password sealed, what the hello hands the agent
    storebackups.py              the backups the controller's own machine copies: the record, what the hello hands the agent, the summary Home and the bell read
    roothooks.py                 the root startup hooks for Controller settings, read and approved through the root-hook helper
    connections.py               Connected services: every credential the install holds for an outside service but a person's own, each kind's lister and Forget, and the ledger of who added each, its last use and its expiry
    clusters.py                  the Kubernetes clusters: a kubeconfig's current context read and refused where it signs in through a cloud CLI, its credential sealed, each cluster's facts and namespaces as its API says
    kubeclient.py                a Kubernetes API server asked over HTTPS with the standard library alone, by token or client certificate
    k3s.py                       k3s on a node: a one-node Kubernetes cluster as a System container from the Library, Traefik left off where nginx is the node's front door, the controller's bootstrap token made here and sealed, and Add k3s on NODE on the Clusters page
    kube.py                      a space's Kubernetes environments: each a cluster, a namespace this install makes ready there with a deployer confined to it, a registry and when it deploys; a namespace anybody else made refused, never taken over
    deploys.py                   a repository's deploy to one of its space's environments: the commit's tree, the image built and pushed or imported into a k3s of this install, the chart or manifests applied with a token made for that deploy alone, each deploy kept on its environment, and Roll back
    chartdraft.py                Draft from the compose: a Helm chart written from a repository's compose file into its tree, uncommitted
    discord.py                   a space's Discord server: its bot's token sealed, Discord's REST API asked with the standard library, the server read into a layout's shape and .aerie/discord.yml's text, a plan of what applying it changes with what asks a person marked, and apply
    kubeview.py                  what runs in a space's Kubernetes environment: each workload's ready of desired, version, pods and address, Restart, Scale and a pod's log, always through the environment's own deployer
    kubeexec.py                  a shell in a pod in the dock: the dock's terminal frames spliced to the API's exec channels, the controller the cluster's client as the environment's deployer
    poolkeys.py                  the passphrases of the own machine's encrypted pools: kept sealed, or asked after every boot and offered once; what the hello hands the agent, nothing in Safe mode
    nasapps.py                   the Docker apps New container offers: none shipped, each kept from the vetted catalog at the commit its signed index pins or added by a person; a compose file with every image held by its digest (pack format 5) or pinned to a tag, the fields its panel asks for filled into its environment by render_with, and a kept app's newer definition taken when the index pins another commit
    schedules.py                 the Schedules page's scripts: an administrator's cron in the state, its timetable in words and its timer
    spaceschedules.py            a space's own schedules: one of its named actions on a timetable, set by its agents under Set schedules, each run held to that dial and the action's own
    tunnel.py                    the home tunnel the controller runs itself: cloudflared as its child from the settings, and the hostname's record and rules through Cloudflare's API
    statefile.py                 writing a state file, and holding it while you read-modify-write one
    beneath.py                   a write held inside a folder its caller names: the path walked a name at a time from the folder's own descriptor, a link that stays inside followed and one that leads out refused, the file made and renamed there; a snapshot's restore, a job's upload into dist and the editor's save write through it
    holding.py                   the plain page a container serves on the dashboard's port when its build may not start on /config: the refusal's sentence and the way back, 503 on every path
    stateversion.py              /config's state version: the start's refusal of a newer or too old one, the copy before a migration, the JSON stores' migrations run, and /config put back with the start stopped when one fails, and `back`, the way back to the copy an older build reads
    statemigrations/             numbered migrations for the JSON stores (NNNN_name.py, run(ctx)), each run once as the state moves, never edited once shipped
    toolchains.py                everything behind the toolchains in the Library and the Installed page: catalog, sizes, the job worker
    toolpacks.py                 the tool packs a person adds (docs/tool-packs.md): a repository's bbtool.json, pinned to a commit, as catalog rows
    packconfig.py                what each added pack is configured with per node: the answers to its config block, secrets sealed, handed in the hello
    library.py                   the Library's one list: the toolchains, the coding agents and the tool packs with what a node's store holds, the apps, the catalog's offers and the companions as rows of one shape
    catalogindex.py              the vetted catalog's index: fetched from the catalog's address, its signature checked against config/catalog.pub before an entry is read, a withdrawn pack on the bell; each entry's older pins kept, and one entry read out of it at the pin this build takes
    catalogentry.py              an index entry written from the folder it pins: what a folder's own manifest says at a commit, read as an install reads it; the entry with that pin placed by its pack format, the pin it had kept as an older one; what an entry says that its folder does not, for the catalog's check; used by tools/packs-export.py
    agentwords.py                what an agent's adapter says of how it is launched, held to its shape: the one reading of launch, the words beside it and where its hooks file lives, for every agent's manifest
    catalogrows.py               a shipped toolchain's recipe from the catalog when the catalog's is newer: its row from its official pack's manifest, held to the primitives this build carries, kept under the state and carried by the table in the shipped row's place and by the nodes' bundle as config/toolchains.catalog.json beside the shipped file
    packformat.py                the catalog's format number: the number this build reads, what each added, and the sentence an entry past it is refused with; what an entry's downloads are held to (a pin, a declared download, the keys it carries, an installer that keeps the network, what it asks a package manager for and the files a row carries) and the word for it, pinned, installer or open; an image reference with the digest it is pulled by, and a compose file's image lines read and written as text; the pins an index entry carries, its newest and the older ones it keeps for earlier formats, the entry as a build takes it, and the word an entry says of its downloads; unit/packformat/N keeps manifests of each
    proofs.py                    the carried coding agents' proofs: a walk's result held to the pack's folder by its digest, which names are dev-only, and each carried agent's standing for the release gate (the release rule proofs)
    updates.py                   what an Update is, for the one dialog every Update press opens: the version on the node and the one served, what it interrupts there, and the entry's own history between the two, read at the pin the signed index names
    catalogmirror.py             the vetted catalog's mirror: an archive tools/catalog-mirror.py made, imported under Controller settings once its index is the maintainers', answering when the catalog does not and holding each pinned repository as a git bundle
    emulator.py                  everything behind the Emulator page: a node's Android system images
    enrollscript.py              Enroll node as one script: the answers, the token, what the controller's https is held to and a WireGuard tunnel inside the provisioner
    memory.py                    everything behind the memory book: what Claude remembers per project
    rules.py                     house rules: what has been decided about working on a project
    preamble.py                  what every session on a project starts with, assembled once
    brief.py                     a new project's brief: kept out of CLAUDE.md, handed to its first session through a dialog
    design.py                    the notebook's Design view: a project's design language and pages, the prompts a session is pointed at, and docs/design-language.md written from them
    cilogs.py                    a project's CI on GitHub's own runners: its runs and the end of a failed job's log, read with the controller's token for `aerie ci-log`
    BbGlide.java                 a lent phone's glide as one held stroke: built on the node with javac and d8, run with app_process
    forgerelease.py              Release's forge half: the GitHub, Gitea or GitLab release beside a pushed tag, its notes the changelog's section and its builds attached
    ciwatch.py                   a project's CI watched once a day and at link: a moving runner label, an action a major behind, a red main branch and GitHub's notices on it, for the Git view, aerie catchup and the bell
    wiki.py                      the notebook's Wiki view: a project's wiki kept as a forge-shaped git repository of its own, exported as a zip and pushed to or pulled from the repository's wiki
    names.py                     what things are called: a project, a tmux session, a project's agent sessions
    agents.py                    the coding agents a session may run, each a row made from its pack's manifest by one function (row_of): how each signs in, is launched, briefed, guarded and read; the page is sent them (page_table) and keeps no copy, and a node is handed them in its bundle (rows_json)
    agent-words.json             the two words a released install's records hold that are no agent's own facts: what a record stores for a session's change, and the agent a record that names none is read as
    projects.py                  new project / link and unlink a remote, the worker that clones and pushes, the locks and the pins Home shows
    forges.py                    which git host a remote is on, and the two things a host can be asked that git cannot
    forgeaccess.py               what an agent may do on a project's git host: the abilities, the token measured without changing anything, the project's Allow or Deny, and aerie forge's verbs on GitHub, GitLab and Gitea
    systems.py                   the systems a node can be: what Enroll node's pulldown offers, each with its provisioner family and its vetting
    ftp.py                       a project's file access over FTP and in an editor: the switches, the port, each account's access, and access_for, the one answer both doors give
    wssync.py                    a node's projects as a synced copy: the index, state, since, get and put for its agent, and conflicts
    devices.py                   a person's devices: the token an app signs in for, the Devices list and Disconnect, and the device door an app syncs a project through as a node does
    pcwork.py                    a person's PC lent to a project: what the companion lends, a session's asks under Use a lent PC, the PC's long poll and its results
    apps.py                      the apps a person installs: fetched from the release matching this controller, checked against their sha256, kept under /config/apps and served at /apps; the seed file read once
    snapshots.py                 each project's tree as it was each day, stored once by content, pruned to the project's days, and restored whole or a file at a time
    paths.py                     where the controller keeps what grows (snapshots, the git relay, logs), as the Settings page's Storage section sets it, and the move between two
    claudesync.py                a synced node's agents' conversations: the listing, get and put (whole, a tail, gone) for its agent's mirror
    fileexplorer.py              the Files page: a machine's roots from its census, and each list, read, upload and change sent to its agent signed for that request
    files.py                     a project's files for a person's editor: stat, list, read, write, rename, delete, search and changes, inside the project and never .git
    git.py                       the notebook's Git view: the repository read out, and its writes
    codebase.py                  the code base counted, by language, for the notebook's Overview
    logs.py                      what is kept, for how long, and the downloads behind the gear menu
    roadmap.py                   the roadmap; `aerie roadmap` drives the same file
    records.py                   the notebook's records whole as JSON, YAML or Markdown, and read back in
    bugs.py                      the bug tracker; `aerie bug` drives the same file
    notebook.py                  one batch over both of those, so half of one cannot exist
    tracker.py                   what the roadmap and the bug tracker keep the same way: the file read, the log and its trim, a batch begun, committed or reverted, the numbers handed out, and the undo of one change by its id
    nbundo.py                    the one undo for a notebook part whose records are named (the rules, the design): an event's id, op and record as it stood, and putting it back
    undo.py                      one undo across the notebook: a change found by its id (R-, B-, U-, D-, M-, W-) and taken back by its part, a session's under the space's dial
    pending.py                   what a session wants to add to the notebook, held for the operator
    ids.py                       one letter per notebook tab, so a number says which list it came from
    presence.py                  who else has a notebook open, in memory only
    overlap.py                   what each session is changing, and where two of them collide
    chat.py                      messages between accounts, and what each project's people are doing
    version.py                   one version identity per project, rendered for whatever is asking
    vers.py                      a dotted version as a tuple that sorts, for any module to import
    changelog.py                 the user-facing record beside it: categories, and the editor's writes
    artifacts.py                 what a project built: dist/, and what a row may offer
    signing.py                   a project's Android signing keys, kept by the controller, never a session's, and the sign-key jobs that work on them on the project's node
    releasesign.py               a release's unsigned APK from CI, signed on the project's node with its sideload key and attached, from a run that passed or one still going once its release exists
    releasefiles.py              a release checked against the files its project lists in .release-files as its CI ends, a short one said on the bell and a complete one said once
    membership.py                a project's owner, whether it is invite only, and the invitations to it
    refusals.py                  the refusals every module says alike: not a space, not an account, each written once and held there by unit/test_refusals.py
    sessionsasked.py             which account's terminals the controller opened on each node, for which space: a node's heartbeat is handed a fresh session token only for a pair it was given, in sessions-asked.json
    registry.py                  projects by id: each directory's permanent number and the name it is shown under, in projects.json; a directory is never handed out twice
    repos.py                     projects and their repositories: which project each repository is in, in project-repos.json; create, add, move, detach for the trash, delete an empty one, and place one in no project
    busy.py                      whether a node is quiet enough to time anything on, and why not
    devapp.py                    a project's dev instance: built here, run here, driven from Artifacts
    devactions.py                the layer that runs and reports an instance: up, down, rebuild, test, remove, state and act, the compose plan and job runners, on the base devapp.py keeps
    relocate.py                  copying or moving a dev instance to another node, its volumes and data directory with it: three jobs, packed on the old node, unpacked on the new, then its rebuild
    containers.py                containers AerieOS did not build: the daemon's list and controls, ones written from a compose file, and whose each is; the Docker manager's view and verbs
    imagecheck.py                every container's registry images against what their registries serve: a weekly check, Check for updates on the Containers page, Update on a row; an image named by its digest is not asked about, and moves when its entry names another
    imageregistry.py             a container registry asked what it serves, one client for the protocol whatever the host: the digest a tag serves now, a manifest held to its digest and the platforms a list names, with the anonymous token a host's challenge names; read by imagecheck.py and tools/pins.py
    vms.py                       the VM manager: each project's VMs on the nodes with VM host, the OS catalog matched by name, the limits, and the vm jobs
    gitcreds.py                  who gave a project a token, a line per person in /config/gitcreds naming their key store's entry, and the credential git work is handed: theirs while they are signed in
    logins.py                    who is signed in now: a row per browser sign-in the cookie names, and a device signed in as the account, in /config/logins.json
    git-credential-bb            git's credential helper for that token: opened for the scheme and host it was written for, and nothing kept
    termws.py                    AerieOS's own terminal, the controller's half: /termws in a pty here, or carried signed to a node's /term
    tokenkeys.py                 the controller's half of the sealed sign-ins: each account's public key per node, made from the account's own key, and the keys a person's own terminal carries, each seal's by the key it names
    installkey.py                the install key the install made itself: where it is kept, its fingerprint, shown to save, changed with everything kept under it sealed again
    accountkeys.py               each account's own key for its sign-ins on the nodes, in account-keys.json sealed under the install key, changed from Profile
    router.py                    a model router on a node: LiteLLM with the provider keys and Ollama as a written container, a key per allowed project, the models and the spend read at the router
    reach.py                     the bell's rows sent elsewhere per person: email over SMTP, a webhook and its presets, each destination's kinds and quiet window, the minute loop holding a repeat while unchanged
    releasecheck.py              a newer AerieOS release for a bare-metal install: asked of GitHub daily, said on the bell and under Controller settings, applied through the own node
    releasegaps.py               what a release owes the changelog: the bugs fixed since the last release that it carried, with no Fixed line or answer
    count.py                     this install counted on AerieOS's site: the release it runs, weekly, its first start on a release and an update that went back, nothing that names it; Count this install switches it off
    checks.py                    update checks on one clock: each check's cadence a setting under Controller settings, when it last ran, Check for updates
    firstboot.py                 a stick's prepared configuration at its first boot: the owner and the people made, the setup page skipped where asked, the rest kept waiting, said on This machine
    osinstall.py                 the installer on the machine's own screen: on a start the medium's Install entry asked for, the one page served, to that screen alone: the disk AerieOS goes on, the job that lays it out (the own node's os-install), the restart
    adoptapps.py                 the containers another system ran, as compose files to import: each written from the settings the read handed over (oldapps-put), its image, environment, ports, paths and network of fixed addresses, restarting with the machine where it did, what it will not do as written said at its top; a zip of them for an administrator, kept settings readable by the controller alone
    held.py                      a held start on a bare-metal install: held after an unclean stop or when armed for the next restart, lifted by Start on This controller
    move.py                      moving this controller to another home: the sealed bundle and its token, the nodes' challenges, the restore under the version gate, the old home marked moved
    backup.py                    the configuration backed up: the move's bundle under a password's key, written onto the pools after every change, found and restored at a first run
    scanners.py                  AerieOS's own scanners on each node: the compose project of Semgrep, Trivy and mobsfscan, each the image its entry names by digest, deployed and updated per node, one schedule for every node's runs, the SARIF each sends up, and the bell's rows
    nginxproxy.py                one nginx per node, AerieOS's own: the routes and certificate kept here, the compose file generated from them with the image its entry names by digest, deployed and rebuilt through containers.py
    seams.py                     the seams into the controller a test or a tool of the tree's own needs (a pack from a repository on disk, the release signers, the services' images or the registry's digests from a file, a stub in docker's or cloudflared's place), each named with what it stands in for and read in one place, only where the file is the source tree's (the Dockerfile and tools/ beside it)
    sealtext.py                  a sealed value kept as text, written one way: sealed:1:KEYID:BASE64, with the two spellings from before read for good; every store wraps and unwraps through it
    services.py                  AerieOS's own services as one table: the model router, nginx, the Scanners and k3s by kind, each one's module and grant, and the images each runs as its entry names them by digest, read by every list of them and by the Library's rows, Install and Remove
    syscontainer.py              a System container on a node, what nginx and the model router share: its name, whether it is deployed, and deploy, apply and remove of one generated compose file through containers.py, each handed what differs
    acme.py                      an ACME client on the cryptography library: Let's Encrypt certificates for the nginx page by HTTP-01 or DNS-01, renewed
    unlocks.py                   a person's tokens opened per use for the window they pick and logged, git's handout of an opened one, and a store under a key of the person's own opened only while unlocked
    hardening.py                 the dashboard's process kept from core files and swap, not dumpable, and wipe() for a key let go
    csp.py                       the page's Content-Security-Policy, its inline blocks allowed by hash and its scripts by integrity, and what a browser refused under it, kept for the Doctor
    leanpage.py                  the page as it is served, without its comments: a tokenizer for its scripts, stylesheets and page, which keep theirs in the tree
    tls.py                       the dashboard's own TLS: one port serving https and http by the first byte, the install's own certificate in every mode (its key kept through each remake, which is what a node pins) and Let's Encrypt's for a name, each key sealed under the install key
    phone.py                     a paired handset on a node: install, push, and the asking
    phonelease.py                a phone lent to a project: the lease, and what its sessions may do on the phone without asking
    db.py                        the controller's store: the SQLite connection, the migrations, ids and the audit trail
    nodes.py                     the node registry, the job queue and the agent's channel (docs/nodes.md); the Nodes page's verbs; a build job from the controller
    nodeset.py                   which rows of the node list are agent nodes work can go to, enrolled and not retired, for the modules handed the list
    channel.py                   the node agent's verbs behind /api/v1/agent/: enroll, hello, work, a job's files, log and result
    nodeagents.py                the coding agents on each node, whoever packed them: which a node's toolchain store holds and at what version, the hold on a start while one is being installed or where it is not there, an agent's sessions ended before its program moves, and the agents' rows and presses for one node, each the toolchain job any pack is installed by
    claudegrant.py               which nodes each account is signed in to each agent on, as each node reported it
    mapping.py                   a new project's code map built in the background as it is created
    plugins.py                   the Claude Code plugins a project carries, listed and installed
    turns.py                     how many prompts a node lets run at once, and the queue when more ask
    workspace.py                 snapshots, the node bundle, and the artifact store
    jobs.py                      the controller's own job runner (exec here or over ssh) plus /healthz and /metrics
    vmtemplate.py                what a new sandbox VM is made from, with this one's identity in it
    idle.py                      ending sessions nobody has used for a while
    home.py                      Home's numbers across the install: nodes online, containers running, jobs running, failed today and the last ten
    notices.py                   what the page said to each account, kept per account (<state>/notices/UID.json, the newest 300): the Notifications page's history
    helpdocs.py                  AerieOS's own docs for the Help page: the docs README lists, one read by name, and a search across them
    projsessions.py              every account's sessions on a project, and an administrator ending one
    reports.py                   problems with AerieOS reported by any project's session (aerie report)
    diag.py                      the Diagnostics section of Controller settings: reports, images, errors, the audit trail, and the download
    featuresoff.py               the features an install switches off from its environment (FEATURES_OFF): the list, the sentence, and what the page and the routes read of it
    doctor.py                    `aerie doctor` run on a timer and cached, for the Doctor card
    runners.py                   a node's CI runners: the root-only token helper, the Runner card's list, and the pin each runner's download is held to, as a node is handed it
    service-images.json          the images AerieOS's own services run (the model router's, nginx's, the scanners', k3s's), a row for each service: every image by its tag and the digest of what is pulled; the one copy, read by services.py, carried by each service's entry and so by packs/services, moved by tools/pins.py --file
    runner-pins.json             the CI runners a node installs, a row for each kind of git host: the version and the sha256 of the file for every platform, written as a toolchain's pinned source is; the one copy, read by runners.py, handed to a node with a runner's install, moved by tools/pins.py --file
    findings.py                  the scanner's reports read and attributed, and what they used to say
    gitrelay.py                  a node session's push, fetch and pull, done in a repository of the controller's own
    pushscan.py                  what a push would send, read for secrets and private things before it goes, and the lines a person okayed
    bbrelay.py                   an aerie verb from a node's session, run here: which verbs travel, and what a session may push
    hooks.py                     what a node session's hooks post: overlap notes, the chat feed, the catch-up, the turn queue
    macros.py                    what the page may type into a terminal: the command and key tables, the pins, custom lists
    profiletab.py                an account's own settings, the Profile page
    mfa.py                       two-factor sign-in: an authenticator app's codes, passkeys (WebAuthn, its CBOR and P-256 check), recovery codes, remembered browsers and wrong codes held, in two-factor.json
    qr.py                        a QR code as an SVG, for an authenticator app to scan
    transcripts.py               an account's conversations with each agent as a text to download, from a notebook's Sessions view
    fields.py                    one field out of a request body, read one way by the server and the modules it calls
    libpath.py                   the command's library (scripts/lib) on the import path for server.py, after the dashboard's own modules
    timing.py                    where a request's time went: named parts and its own CPU, for aerie dashboard trace
    share.py                     a part's share of what a session is sent: the rules, the roadmap and the bugs say less per row before they leave one out
    layout.py                    what the page keeps here: each account's tabs and panes, the dock's terminals among them
    lastread.py                  what an account was last answered by a read that takes seconds (a node's daemon, git over a space's tree), handed to a page that has read nothing yet beside the read itself
    bellseen.py                  what each account has dismissed from its bell: an update to one version, until a newer one is out
    migrations/                  numbered schema files for /config's database, applied at boot
    labrecord.py                 the lab's own record: what each lab suite walked, on what and when, written by `aerie tests lab` into lab-record.json beside it, which a system's vetted line is read from
    lab-record.json              that record: the newest walks of each suite and subject, dated, with the build each ran against
    testreg.py                   the test registry: what each test protects, and
                                 what a run measured it costing
    notify.py                    getting a line into a running session, and knowing it landed
    signin.py                    each agent's sign-in and sign-out on one node, as jobs there
    test/                        its Playwright suite: `aerie dashboard test`, isolated; catalog-apps.json in it is the two Docker apps its world offers, kept as from a made-up catalog since none is shipped; device-api.json in it pins what the released companion and VS Code extension read from the controller, each field's type, and deviceapi.mjs drives it; forms-baseline.json in it counts, per page file, the fields written outside formField, a number `aerie lint` lets fall and never rise
    unit/                        its python unit tier: `aerie tests unit`, the modules' rules without a server or a browser, run first by preflight (agentpkg.py loads the node agent for it; sdkstore.py is a store and a catalog of made-up rows for the installer's)
    roottier/                    the root tier: what the root agent and the root helpers do in a folder an account controls, with a link planted where root works, seen as root (world.py is what its modules stand on)
  agent/main.py                  the node agent's entry: runs the package beside it, and is the __main__.py of the zip a node runs
  agent/aerieos_agent/        the node agent, stdlib only, shipped to nodes by the dashboard as one zip
    __init__.py                  what the agent is and how it runs, and AGENT_VERSION
    base.py                      the constants naming the node's paths and tools, the log, own_path and own_digest, a small file written or read whole (write_atomic, write_json, read_json), and env_or and run_out
    legacy.py                    what a node still holds of the coding agents as a release from before every agent was a pack installed them: kept on a session's PATH until the store holds that agent's pack, then taken away
    legacy-agents.json           where such a release left each agent on a node, by the agent's id: read by legacy.py and added to by nobody
    bundle.py                    the zip a node runs, built the same on the controller and the node, so the digests agree
    controller.py                the connection to the controller, verified by pin
    stores.py                    the node's stores, a store's path rules, and node.json
    storage.py                   what the disks hold, by filesystem, store and project: an hourly walk on its own thread, for the Storage page
    backends.py                  the machine's package manager and network configuration backends
    vms.py                       the VMs a node runs: the vm job's fixed table of virsh and qemu-img commands, cloud-init, the census of them, and their network's firewall
    vmhw.py                      a VM's hardware beyond size: the host's CPUs and devices, pinning, the balloon, the network, a virtiofs folder, passthrough, the vBIOS dump
    lanbridge.py                 the wired LAN card in a bridge, br0, on AerieOS, so a VM on it reaches its own host; once at a boot, put back without an address
    screen.py                    the node's one port for the controller's sockets, 7684, signed by the controller: the terminals (term.py) and a VM's screen for the dock, relayed to its VNC on the socket libvirt made for it
    relaytls.py                  the relay port's TLS, loaded by both ends: the node's own certificate, the controller's pin on it, the pump between a TLS socket and the plain one each side's code keeps, and a signed request taken once
    term.py                      AerieOS's own terminal: a pty per tab on the screen relay's port, running what its kind runs (rw, ro, ctr), signed by the controller
    toolchains.py                the toolchain store: what is installed, who uses it, a session's environment
    gpu.py                       the NVIDIA card: its sample, its memory's holders, the driver and container toolkit
    sessnet.py                   each session kept to its own project's network
    scan.py                      the scan job: each scanner run as compose with the node's project copies mounted read-only, its SARIF sent up as scan-put
    accounts.py                  each account a Unix user of its own on the node: its user made, its home moved to it and back, the terminal's environment for bb-session tty
    tokenwatch.py                who opens an account's coding-agent token on the node: the files held at 600, a reader that is neither the account nor the agent said on the next hello
    tokens.py                    the coding agents' sign-ins sealed on the node: sealed where a login wrote them, opened into a tmpfs for a person's terminal, wiped after the last session
    tokenseal.py                 the sealing both ends load: an account's key pair per node, the seal, and the wrap a seal's key travels in to the agent
    names.py                     where a node keeps what is AerieOS's under its own name: /etc/aerieos, /var/lib/aerieos and aerieos-agent where they are there, the names before where only those are, and the links and the command a starting agent adds so the new names answer before the Enroll script moves anything
    release.py                   whether an agent update is AerieOS's own release: the Ed25519 release key a node pins at enrollment or at its console, the signature over the update's digest it then requires, and the console's word that unsigned builds are taken
    runners.py                   the CI runners: their slots and state, Agent's runner verbs, and the download held to the pin the controller hands
    census.py                    the census and the sample every hello carries
    jobs.py                      Job: one piece of the controller's work, on its own thread
    ftp.py                       the file-access servers a project's settings open
    wssync.py                    keeps a node's synced copy of its projects in step with the controller's
    claudesync.py                keeps a synced node's agents' conversations and memories in step with the controller's
    sessions.py                  the session half (#24): what each terminal kind runs, tokens, firewall and upkeep, as Agent's methods
    workspace.py                 a job's source on disk, its artifacts, and the bundle of aerie
    work.py                      compose, toolchains, signing, images and system packages, as Agent's methods
    keyops.py                    the controller's signing key work on this node: a keystore checked, a key made or wrapped, a rotation's proof, a release's APK signed
    configplane.py               the configuration plane: the node's system, storage and network, as root
    osimage.py                   AerieOS on the machine: the image, its slot and the next boot's for the census, and the os-update job that writes the other slot
    disks.py                     the machine's disks for the census: lsblk's JSON and smartctl's, each whole disk with what its partitions hold
    shares.py                    the machine's SMB and NFS shares for the census and the storage-share job: AerieOS's own two files, read and written whole
    pools.py                     the machine's ZFS pools for the census and the storage-pool job: made, grown, scrubbed, a member replaced, exported, destroyed, each disk held to the census
    array.py                     the machine's array of mixed disks for the census and the storage-array job: the record, snapraid.conf and the fstab lines rendered from it, made, a disk added or replaced, synced, scrubbed, checked, destroyed
    adopt.py                     another NAS's array and pools taken as they are for the census and the storage-adopt job: each data disk found by its serial and mounted with the filesystem it holds, read-only unless writable is asked, parity left alone, the pools writable, the old paths and merged trees kept; never formatted or partitioned
    http80.py                    plain http://THE-MACHINE/ on a controller's own machine: a redirect to the dashboard on port 80, letting go for nginx and for a compose job
    console.py                   a way in at AerieOS's screen: the admin account made with sudo from the console password's hash kept on the data partition, at every start, and the console job that sets or takes it
    power.py                     the machine's UPS through NUT and its own packages' updates for the census, and the host-update job
    files.py                     the Files page's requests on the screen relay's port: list, read, write, mkdir, rename and delete into the trash, held inside a root that is never the system's own
    extmounts.py                 the other disks and shares the hello names: each mounted at /mnt/other/NAME or unmounted as the record says, an SMB share's credentials root's alone, the census's rows
    packconfig.py                what each added pack is configured with here: the hello's rows written as one env file per pack under the store's .bb/config, the session account's alone, which aerie tool reads into a verb's environment
    backups.py                   the storage-backup job: rsync of a folder to another place, each run hard-linked to the one before, the oldest pruned, the last run for the census
    agent.py                     Agent: hello, the loop and self-update, made of the parts above
    cli.py                       enroll, run, status, sample
    coverage.py                  function coverage under aerie tests coverage only
  agent/ruff.toml                the linter's settings for the agent, pinned to the python a Rocky node carries
packs/                           the official packs: every shipped toolchain and service (packs/official, packs/services) as a pack in bbtool.json's format, written by tools/packs-export.py from the tables and held to them by aerie lint, and every coding agent this release carries (packs/agents), a whole pack's folder each (its manifest, install.sh and verify.sh, its icon where it has one), kept by hand as the source and carried in the image; the vetted catalog carries them all (packs-export.py --catalog), and its mirror is how an install with no network takes the rest
tools/catalog-mirror.py          makes the vetted catalog's mirror on a machine with the network: the signed index and a git bundle per repository at every commit it pins, for a controller that cannot reach the catalog
    official/                    one folder per shipped toolchain (a colon in its name a hyphen), its bbtool.json carrying the recipe config/toolchains.json has under shipped, and the icon its row names where it names one (a copy of the file under config/pack-icons)
    agents/                      one folder per coding agent, its bbtool.json carrying the adapter agents.py's table has under agent, and its maker's icon where the manifest names one (config/pack-icons/README.md keeps its record)
    services/                    one folder per deployed thing of AerieOS's that is a pack: the model router, its service block and its config block, what its Installed row asks for per node
apps/                            the companions a person installs: the phone app, the editor extension and the
                                 Windows companion, each released by its own workflow and offered as a card in the Library
  android/                         the companion app: api-surface.json is its contract with the dashboard, each field's type pinned, app/ the Kotlin, gradle/verification-metadata.xml the sha256 of every file its release build resolves
  vscode/                          AerieOS for VS Code: plain JavaScript, no build step and no dependencies
    package.json                   the extension's manifest: its commands, its settings, and aerieosApi, the Files API it speaks
    extension.js                   the editor's file system, the sign-in, open project, search and the session's terminal
    lib/client.js                  the controller as the extension speaks to it: sign-in as a device of the person's, the Files API, /term
    lib/ws.js                      a websocket client in Node's own modules, for the terminal
    lib/term.js                    AerieOS's own terminal on /termws, from VS Code: the frames the dashboard's dock speaks
    README.md                      what VS Code shows on the extension's page: setting it up, installing and using it
  windows/                         the Windows companion app: a person's machine keeping a project's folder in step through the device door
    README.md                      what it does, signing in, picking a project and a folder, building it
    bbcompanion/__init__.py        the package: what the app is
    bbcompanion/__main__.py        its command line (sign in, add, remove, run, sign out) and the packaged app's start
    bbcompanion/core.py            the node agent's own sync on the device door: the projects picked, a long poll per project, what Windows cannot hold left out
    bbcompanion/names.py           Windows' rules for a file's name: device names, a trailing dot or space, the refused characters, two names one by case
    bbcompanion/creds.py           the device token in Windows' credential store, or a file only its owner reads elsewhere
    bbcompanion/settings.py        the projects kept and their folders, the controller's address
    bbcompanion/pc.py              this PC lent to a project: the verbs its person set up, run on a session's ask, the folder written as the project's path
    bbcompanion/update.py          kept current by its controller: what it holds asked at start and daily, a newer copy checked and swapped in at the next start
    bbcompanion/app.py             the window: sign in, the projects and each one's state, Add, Remove, Open folder, Conflicts
    companion/Core/Core.csproj     the companion in .NET, its own work apart from any window, built for any system so its command line and tests run on Linux
    companion/Core/Door.cs         the device door with this machine's token: a call, a download into a file, an upload, TLS held to the pin met at sign-in
    companion/Core/DeviceDoor.cs   the spaces this machine holds (the picked ones it may read) and what comes down cut to the names Windows holds
    companion/Core/Sync.cs         the node agent's sync spoken on the device door: the record each space keeps, the first copy, what comes down and what goes up, a conflict taken in
    companion/Core/Companion.cs    one machine kept in step: the sync's loop, a long poll per space, what the PC lends, the bell's asks that wait on its person, a look for a newer app; and the sign-in
    companion/Core/Update.cs       kept current by its controller: the newer .exe fetched, held to its sha256, the release's signed list and a signature, swapped in at the next start
    companion/Core/Lender.cs       this PC lent to a space: the verbs its person set up, run on a session's ask, the folder written as the space's path
    companion/Core/Creds.cs        the device token in Windows' credential store under the entry the Python app used, or a file only its owner reads elsewhere
    companion/Core/Settings.cs     the spaces kept and their folders, the controller's address and pin, what is lent and the tool each space opens in, in the file the Python app kept
    companion/Core/Names.cs        Windows' rules for a file's name, as names.py has them
    companion/Core/Json.cs         a flag read as python writes one: a boolean or a database's 0 and 1
    companion/Cli/Cli.csproj       the companion from a command line, the Python app's commands, which test/devices.mjs drives on Linux
    companion/Cli/Program.cs       sign in, add, remove, run, update, lend, sign out
    companion/App/App.csproj       the window and the tray on Windows, one self-contained .exe (WPF on .NET 10)
    companion/App/app.manifest     run as the person, never elevated, sharp on every display
    companion/App/Program.cs       its start: an update swapped in, one copy a person, the tray and the window
    companion/App/Tray.cs          the notification area: the state in its tooltip, Windows' notifications, Open and Quit
    companion/App/Toasts.cs        Windows' own notifications, with Allow and Deny where a bell ask is answered from one
    companion/App/MainWindow.cs    the window: sign in, every space with its state, lock and archive, keep in a folder, stop, open folder, open in a tool, conflicts, a session's ask to use the PC
nodes/bb-session                    the root helper that runs a session in a view of its own project; the agent installs it
nodes/bb-netcut                     the root helper that runs a pack's install step as the job account in a view of its own (its folder alone writable, the home and the workspace out of sight), and with no network for a declared pack where that account cannot make the namespace itself; the agent installs it
nodes/provision-macos.sh            a provisioner for macOS, not offered by default takes it away
nodes/provision-linux.sh                  turns a Linux machine into a node (the Docker sandbox, the stores, the session half) and enrolls it; Debian, RHEL, Arch and SUSE families, Alpine, Void, Gentoo
nodes/families/                           the provisioner's family files, one per package family (deb, rhel, arch, suse, alpine, void, gentoo): package names and verbs, where docker comes from; the enroll script carries the picked system's beside the core
nodes/install-controller.sh               installs the controller bare metal on the provisioner's core, lays the release out by the Dockerfile's COPY lines, and makes the machine a node of itself; --check, --update, --remove
nodes/unraid-vm.xml             the node as an Unraid VM: one file for every distribution; only the installer ISO line changes
nodes/vm/                        the same machine for the other six hypervisors: Proxmox, libvirt, QEMU, VMware, Hyper-V, VirtualBox
config/skel/                     home directory skeleton
config/icon.png                  the icon the Unraid template shows
config/toolchains.json           the toolchains the Library offers, and how to install each
config/pack-icons/README.md      the makers' own icons the tree carries, one entry an icon: where its file came from, the terms it is used under, the passage that decided it and what was changed; an icon is carried only where its maker's brand terms allow it on a card
config/pack-icons/*.svg          a shipped toolchain's icon, named by its row in config/toolchains.json (one file for the seven Android rows), copied beside its pack's manifest by tools/packs-export.py and served on its Library card by the controller, which has config/ in its image
config/release-revoked           the keys that once signed releases and are trusted no longer, with how a signer is taken away; aerie lint refuses a signers file that names one
config/release-signers           who may sign a release's SHA256SUMS, as ssh-keygen's allowed signers, the namespace naming the channel: aerieos-dev for the release build's key and its spare (written from config/aerieos-release.pub), aerieos-release for the stable key's holder; in the image, and what AerieOS's updater, the installer, the stick maker and the Library's downloads check a release by
config/apk-signers               the certificates a release's Android app may be signed by, one SHA-256 fingerprint a line: the app is the one file no build attests, so the release's list of files is signed only over an APK apksigner verifies against one of these; read by tools/release-sign.py alone
config/catalog.pub               the catalog maintainers' Ed25519 public key: what every install checks the catalog's index.sig against, with its spare on a second line
config/github-known-hosts        GitHub's SSH host keys as GitHub publishes them: in the image, and what a start writes into the account's known_hosts in place of a scan of whatever answered
config/catalog-floor             the oldest catalog index this release takes, one moment as an index says its own: an install that holds none yet refuses an index made before it; moved forward at a release, never back
config/proofs/carried.json       the folders the carried coding agents and services are in, which of those are walked again for each release (the agents), the folder of the shipped toolchains' recipes, and the ones nobody has proven, each with its reason: an install offers those only with its dev features on; a walk's result for each proven agent or service is kept beside it as NAME.json (tools/proof/carried.py stamp)
config/proofs/recipes.json       the catalog pin each shipped toolchain's recipe was taken from, the recipe's digest and that pin's proof, written by tools/packs-export.py --catalog DIR --take: a recipe edited since, or one from a pin nobody walked, is unproven
config/proofs/uses.json          one real use of each toolchain and tool pack whose manifest carries no `use` of its own, and of each service (a hello world compiled and run, a file converted), which the pack walk runs in a session on the node after the install: what proves an entry beyond its own verify
config/proofs/nginx.json         nginx's proof as this tree carries it, a service's: the walk, the build, the pack's digest and each step's verdict
config/proofs/scanners.json      the scanners' proof, the same
config/proofs/k3s.json           k3s's proof, the same
config/proofs/model-router.json  the model router's proof, the same
config/proofs/claude.json        Claude's proof as this tree carries it: the walk, the build it ran on, the pack's digest and each step's verdict, written by tools/proof/carried.py stamp
config/proofs/codex.json         Codex's proof, the same
config/proofs/copilot.json       Copilot's proof, the same
config/proofs/grok.json            Grok's proof, the same
config/aerieos-release.pub       AerieOS's release key, public half: what the Enroll script hands a node to pin, and what tools/sign-agent.py holds a build's key to; a second line names its spare; read by scripts/lib/releasepub.py alone, and aerie lint fails when it does not parse to one key or two
config/skills/README.md          the agent skills AerieOS ships: what they are, how a session finds them, and that they are procedures, never rules
config/skills/aerie-ask/SKILL.md       asking the person a decision that is theirs, so that one answer settles it
config/skills/aerie-diagnose/SKILL.md  finding a bug's cause before changing code, and leaving it on the tracker
config/skills/aerie-handoff/SKILL.md   leaving work so the next session picks it up without the conversation
config/skills/aerie-plan/SKILL.md      turning a request into a roadmap item with every step to reach it
config/skills/aerie-prove/SKILL.md     showing a change works where a person meets it, after its tests pass
config/release-keys/README.md    where each publisher release key came from, and how one is refreshed
config/release-keys/node.asc     the Node.js release team keys that sign each release SHASUMS256.txt
config/release-keys/swift.asc    the Swift signing keys that sign each download
config/controller.env            a bare-metal install's env file as the installer first writes it: the paths compose mounts, the settings compose passes
config/controller-packages.tsv   what the controller needs installed, per provisioner family: the image and a bare-metal install read this one list
config/vm-images.json            the operating systems a VM is made from: each publisher's cloud image and its checksum file
config/apt-keys/                the public keys of the three package sources the image adds (NodeSource, GitHub CLI, Docker), carried so none is fetched as the image is built; docker.asc is the key the provisioner carries for a node
config/image-tools.json         the programs the controller's image takes from their vendors' releases as it is built (cloudflared, hadolint, yq, actionlint, ruff, uv, mise), noVNC's source at its release's tag, and mkosi's, which the OS image's build runs, each pinned to a version and the sha256 of the file for each architecture: the Dockerfile and the bare-metal installer read it (scripts/lib/pin-fetch), tools/pins.py moves it
config/image-npm/               what the controller's image takes from npm, a folder a program (playwright, web-ext): package.json names the one version asked for and package-lock.json every package under it with its tarball's address and integrity; the Dockerfile and the bare-metal installer install each with npm ci --ignore-scripts, tools/pins.py moves it (check, move --file config/image-npm)
config/templates/                briefing.md, assembled per session by preamble.py; nothing is copied into a project
tools/kept-bundles.py           a backup, a move bundle and a sealed value written by a release's own code, kept under scripts/dashboard/unit/keptbundles/VERSION/ for every later build to open
tools/readme-shots.mjs           the README's pictures (dashboard, notebook, nodes, toolchains, the phone's dashboard and terminal) from a running dashboard, normally the dev instance: default scheme, addresses scrubbed, nothing saved
tools/proof/agent-walk.sh        walks one coding agent on a running install and says whether it is proven there: `URL AGENT SPACE`, the account by WALK_USER and WALK_PASS; prints each step, keeps the result file a proof records, and exits with the verdict
tools/proof/agent-walk.mjs       the walk itself, a drive for `aerie capture shot`: a session starts, a hook of it is heard during a turn, its conversation resumed beside a running session lands in slot 2, the agent says it is in that slot's tree, each session ends; every step the outcome read back
tools/proof/carried.py           the carried coding agents' proofs: lists each as proven, dev-only or unproven and why (exit 1 while one is unproven), and `stamp NAME RESULT.json` keeps a walk's result as config/proofs/NAME.json once it passed and was of this tree's own copy of the pack
tools/proof/pack-walk.sh         walks one toolchain or tool pack on a running install: `[--fresh] URL NAME SPACE`; the Library lists it for the space's node, its own job installs it (after a removal with --fresh), the row says how its download was checked, and the uses its manifest carries (`use`, on the Library's row), or for an entry with none its use from config/proofs/uses.json, run in a shell there; prints each step and exits with the verdict
tools/proof/pack-walk.mjs        that walk itself, a drive for `aerie capture shot`, writing the result file a proof keeps
tools/proof/app-walk.sh          walks one Docker app of the catalog on a running install: `URL NAME SPACE`; the Library lists it and keeps it at its pin, New container makes a container from its panel, its Build brings it up, it is working as its manifest's `check` says to tell (asked for / on its ports where it carries none), and Remove takes it off again; prints each step and exits with the verdict
tools/proof/app-walk.mjs         that walk itself, a drive for `aerie capture shot`, writing the result file a proof keeps
tools/proof/service-walk.sh      walks one service a release carries on a running install: `[--fresh] URL NAME SPACE`; the Library lists it, its own Install deploys it where it is not there, its container runs and its use from config/proofs/uses.json passes (the scanners' is a run asked for now); prints each step and exits with the verdict
tools/proof/service-walk.mjs     that walk itself, a drive for `aerie capture shot`, writing the result file a proof keeps
tools/proof/catalog-point.mjs    points a dev instance at a test catalog (its address and the test key's public half) or back at the vetted one, and says what the index then is: a drive for `aerie capture shot`, for proving a catalog branch before it merges
tools/proof/catalog-take.mjs     keeps each named pack at the pin the catalog in use serves and installs it on a space's node, as the Library's Update does: what a walk of a catalog pin needs first
tools/sign-agent.py              the release's signatures over what a build sends its nodes: --keygen makes the key pair once, a release build signs the agent's digest and the list of the bundle's files (root's tools among them) into scripts/agent/agent.sig with the key from its secret, --check holds both to the committed public key, --digests prints what a tree would be signed as
tools/cites-baseline.json       what aerie lint's cites check allows: each source file's count of tracker numbers and dated citations, which only falls (a file not named has none)
tools/oldname-baseline.json     what aerie lint's names check allows: each file's count of the name the product had before, which only falls (a file not named has none)
tools/names-carry.py            the product's words written from scripts/lib/names into the files that cannot read it (the node agent's names.py, the two provisioners): --write, and --check for aerie lint
tools/entrynames-baseline.json  what aerie lint's entrynames check allows: each code file's count of a shipped entry's own name (an agent's, a toolchain's) as a quoted word, which only ever falls: what one entry needs is a field of its manifest
tools/treegit-baseline.json     what aerie lint's treegit check allows: each dashboard module's count of git run in a tree with git -C, which only falls (a file not named has none; git.py's guarded runs are what to call)
tools/bb-ref.sh                  writes the aerie block of docs/reference.md from aerie help; aerie lint holds the two equal
tools/aerieos-stick.py        the USB stick maker: a release's stick image onto a removable disk on Windows, a Mac or Linux, checked and read back, Python's own library alone
tools/stick-cases.json        the cases both USB stick makers pass, as data: what is refused before a fetch, a release's signed list, the disk, the stick's size; unit/test_stick_cases.py runs them against the Python maker
tools/release-notes.py           a dev build's release notes: what the changelog's Unreleased gained since the last published release
tools/release-sign.py            makes a release's SHA256SUMS from its files' own bytes and signs it: sign on the stable key holder's own machine (aerieos-release), seal in CI for a dev build with the release build's key (aerieos-dev, a stable tag refused), each file held to the build attestation of the workflow named for it and the Android app to config/apk-signers; seal --from seals a folder dry for the rehearsal; key makes the stable key
tools/release-requirements.txt   the cryptography library a release's build uses its key with, and the two it needs, each pinned and held to its files' sha256
tools/release-lib.sh             installs that list into a folder of its own with --require-hashes, in a step that holds no secret; the step that holds the key reads it by PYTHONPATH
tools/release-signers.py         writes config/release-signers' dev lines from config/aerieos-release.pub and the stick maker's copy from config/release-signers; --check is aerie lint's, so neither is typed and neither drifts
tools/release-rehearsed.sh       whether a release rehearsal's browser suites passed on the very commit a dev build's tag names, so the tag does not run them a second time; nothing for any other tag or where it cannot be read, and they run
tools/release-place.sh           where a release may be cut from: a dev build on a commit that is on a branch tools/release-branches lists, a stable release or a candidate only on main (the tag's first check, and asked again by the default branch's copy in each job that holds the release key)
tools/release-branches           the branches a release may be cut from, a name or a pattern a line: main, and a release's working branch
tools/companion-requirements.txt PyInstaller and what it needs for the companion's Windows build, each pinned and every file held to its sha256
tools/iso-screen-walk.py         the ISO installed from the machine's own screen in a VM, as a person does it: the screen photographed, the page pressed through with the keyboard, the machine restarted (the image workflow's check)
tools/root-tier.sh               the root tier as root in a throwaway container of the controller's image: the image's own copy, or a checkout's with --tree (the lint workflow's root job, the image workflow's upgrade job)
tools/release-attach.sh          one release per tag, found among the drafts and made once, each file uploaded to it by id: what a tag's last job makes the release with, what the seal attaches the signed list with and publishes a dev build by once it is whole, and what a job run again by hand attaches with
tools/release-missing.sh         the files .release-files names that a set of names lacks: one reading of the list for the seal's publication and the rehearsal
tools/release-pack.sh            a release's controller bundle: the tree at a commit with its hash and the agent's signature this run made, packed the one way a tag and the rehearsal both pack it
tools/release-notes.sh           a release's notes, written the one way a tag and the rehearsal both write them: which download is for what, then the tree's own notes for the version or the changelog's
tools/aerieos-usb-maker.py    the stick maker in a window: which release, which stick, the first boot's settings and a last page naming the stick, each step aerieos-stick.py's own; built into a Windows .exe that asks for Administrator, attached to every release
tools/api-doc.py                 writes docs/api.md from server.py's route tables; aerie lint holds the two equal
tools/git-hosts-doc.py           writes docs/git-hosts.md from forgeaccess.ABILITIES; aerie lint holds the two equal
tools/packs-export.py            writes the official packs of the shipped toolchains and services under packs/ from their tables, a toolchain's icon beside its manifest from config/pack-icons, and holds the coding agents' packs (packs/agents, the source) to the one reading of a pack; aerie lint's --check holds all of them; with --catalog DIR, the same folders in the catalog's checkout and its index entries, each written from the folder it pins, an older pin kept where a pack moved to a newer format
tools/pins.py                    moves the pins of the shipped toolchains and of the coding agents' packs (packs/agents): check says what each pinned row is pinned to and what its own resolver finds now, move writes the new version and digests for every platform and raises the row's rev, pin turns an origin-checked row into a pinned one and fills in what it declares, verify holds each pinned file to its pin; with --file, the same over the CI runners' table (scripts/dashboard/runner-pins.json) and over the images AerieOS's own services run (scripts/dashboard/service-images.json), each image asked of the registry it names; with --compose, over the images a compose file names; with --catalog, over a checkout of the catalog, every folder under its packs/ a row read from and written to the file that holds its pins; with --file naming config/image-npm or the Dockerfile, over what the controller's image takes from npm (a folder a program, its package.json and its lock) and over the image it is built FROM; check with nothing named asks every table this tree ships and those two; what a row asks pip or npm for is resolved to exact files, each a declared download; a row's own data says how, and no vendor is named in it
tools/product-rename.py          renames the product across a copy of the tree from the names table: the new names on its lines and the ones they replace first on its earlier lists, today's spelled names, file names included, rewritten, and the carried blocks and the old-name baseline written again; dry by default, --apply on a copy; the addresses, the app's id, ORIGIN, what a laid disk is read by and history are left as they are
tools/check-sysdeps.py           checks every recipe's system packages, and with --controller the controller's own list, against each distribution's package index
tools/agent-version.sh           the lint check that the agent's version moved with its file
tools/no-em-dash.sh              the house rule voice's check: no em dash on a line this branch adds
test/nettest/compose.yml         the network probe: a container shipped to a node that tries what a project's container may and may not reach
test/nettest/Dockerfile          its image: alpine with curl, dig and nc, running probe.sh
test/nettest/probe.sh            the probe itself: DNS, the internet, the controller, the node's 80 and 443, and not its 22, the private ranges or IPv6; PASS/FAIL per line in the log
test/nettest/.env.example        the two addresses it needs: the controller's and the node's
tools/american-spelling.sh       the house rule spelling's check: no British spelling on a line this branch adds
tools/upgrade-snapshot.py        a lived-in /config made by this tree's controller through its API, written to scripts/dashboard/test/upgrade/VERSION/ for the upgrade suite, one taken at an older state kept beside it as VERSION-stateN; a release runs it
tools/upgrade-image.sh           the built image started on each release snapshot of /config through its own entrypoint: it answers, the stamp is the image's state, a copy was taken, the owner signs in (the image workflow's upgrade job)
tools/vscode-vsix.py             packages apps/vscode/ as a .vsix with python's zipfile, AerieOS's version inside
tools/companion-build.py         builds the Windows companion as one .pyz with the four agent modules its sync is
tools/app-schemes.py             writes the Android app's twelve color schemes, both halves, from the design record (aerie design json | tools/app-schemes.py)
pyrightconfig.json               how pyright (the pyright-lsp plugin, or the CLI) reads this repo: each directory's imports and Python
                                 version, with the None checks off, since a module's configure() fills what it declares as None
tools/version-stamp              this repo's own stamp hook: a bump moves the compatibility
                                 window in the agent and the template with it, or refuses
docs/README.md                   the index of these docs, linked from the README
docs/release-notes/downloads.md  which download is for what, put at the top of every release's notes by the image workflow
docs/reference.md                the configuration reference, every aerie command (its aerie block written by tools/bb-ref.sh) and signing Android releases
docs/unraid.md                   step-by-step Unraid walkthrough
docs/image.md                    AerieOS, the appliance image: what it is, the disk and its slots, what persists, how it boots, how it is built
docs/install.md                  setup, start to finish: the checklist with the decisions each step needs
docs/architecture.md             the map: the seven parts, how they reach each other, where each is explained
docs/api.md                      every /api/ route with its method, handler, first sentence and what it refuses on, written by tools/api-doc.py
docs/compatibility.md            what stays the same from release to release: each surface, who depends on it, how it is versioned and the test that holds it; aerie lint holds every test it names to the tree
docs/git-hosts.md                what an agent can do on a git host and the token permission each needs, written by tools/git-hosts-doc.py
docs/how-it-works.md             the overview: what the image carries, its security model and hooks, and which doc explains each part
docs/dashboard.md                the dashboard: signing in, the rail, Home, the bell, color schemes, the dock and its terminals
docs/projects.md                 the Projects page: making, linking, archiving and deleting a project, and its repository's access
docs/notebook.md                 a project's page: its header and its views, from the roadmap and bugs to the wiki and design
docs/sessions.md                 each agent's sessions: starting one, the Sessions page, a session's view and network, its briefing and rules
docs/building.md                 builds, tests, CI runners and logs, the scanner's findings, dist/, signing and releases
docs/toolchains.md               the toolchain store, the Library, the Installed page's toolchains, the Emulator page, the NVIDIA card, Android, the Phone page
docs/agents.md                   the coding agents: the agent table, the Library and the Installed page, installing and signing in to each on a node
docs/tool-packs.md               tool packs: adding one, a project's Toolchains setting, and writing a bbtool.json
docs/submitting.md               submitting to the vetted catalog: a tool pack, a coding agent or a Docker app from writing it to a merged entry
docs/containers.md               the Containers page and nginx: dev instances, how one is reached, networks, image updates
docs/scanners.md                 the Scanners page: AerieOS's own scanners on each node, their schedule, and the reports
docs/versions.md                 versions and release lines: aerie version line, forward, backport, a patch line's rules
docs/vms.md                      the VMs page and aerie vm: VM host, the OS catalog, the dial, the limits, the network, snapshots, a VM made a node
docs/discord.md                  a space's Discord server: connecting its bot, .aerie/discord.yml, Pull, Plan and Apply, aerie discord and Manage Discord
docs/kubernetes.md               a space's Kubernetes environments: k3s and a cluster to start with, what a deploy is, Draft from the compose, the Kubernetes view, aerie k8s and its dial, when it deploys by itself
docs/nas.md                      the installed edition's storage design: Python the management plane and never the data path, the two storage profiles, what is not built
docs/machines.md                 Controller settings, Nodes, Storage, the logs, the Jobs page, a Mac as a node
docs/people.md                   the first account, Users and Roles, owners and invitations, the chat, your Profile
docs/aerie-command.md               the aerie verbs with more behind them: the test harness, the code map, capture, sound and documents
docs/privacy.md                  data and privacy: what an install keeps, what it contacts, how to remove it
docs/security.md                 the threat model: who is trusted for what, what each store protects and does not, and the line each hardening step closes
docs/features.md                 everything AerieOS does, by area, linked from each release's notes
docs/companion-app.md            the companion app for an Android phone: pairing, its lock, notifications, how it is built
docs/decisions.md                the design decisions, with their dates and reasons
docs/layout.md                   this list, held to the tree by aerie lint
docs/screenshots/                the README's pictures, regenerated by tools/readme-shots.mjs, and the mark at 512px (mark-512.png) a release's page shows
docs/start-here.md               the one page for somebody given an account on somebody else's AerieOS
docs/journeys.md                 what a person does with AerieOS, walked for real, dated
docs/sandbox-vm.md               the sandbox VM a node usually is: why, making it, enrolling it, what is on it
docs/nodes.md                    design: controller + nodes, homelab-default and enterprise-scalable
docs/users.md                    design: accounts, roles, and what each one may reach
docs/design-language.md          what the dashboard's surfaces owe each other: held by the
                                 house rule `design` and measured by test/uniform.mjs
.aerie/after-release            what an AerieOS release owes this repository once it is out (aerie version follow): the catalog floor moved to the catalog's newest signed index once it lists the release
.aerie/no-changelog              the commits since the last release that need no changelog line, each with why (aerie changelog skip); a release waits for every other one to have a line or a closed bug
.aerie/release.json              the release rules this repository asks to be held to, each with the path it reads: a /config snapshot per release, the catalog's floor, the rehearsal workflow, the file the reasons for commits with no changelog line are kept in
.hadolint.yaml                   Dockerfile lint config, shared by CI and aerie lint
.release-files                   the files every release carries, which the controller checks each release against
.github/actionlint.yaml          this runner's labels, for workflow linting
.github/workflows/
  build-image.yml                GHCR publish: hosted, cached from :main, on a push to main that touches the image's inputs, the pushed image then started on each release's /config (tools/upgrade-image.sh); on a tag, the one run that builds everything the release carries (the image, the bundle, the apps, the OS image) behind the tag's checks, the agent signed once by the one job that reads the release key, every file attested, its last job making the release once with every file and the image's digest, a draft
  seal-release.yml               a release's signed list of its files, started for a tag by the controller once the signed Android app is attached, or by hand: tools/release-sign.py seal, the two files attached, and a dev build published once it is whole
  publish-release.yml            a release published: its image named by its version, and :dev, and for a stable one :latest and :MAJOR.MINOR, moved onto it, each by the digest the release's signed list names
  os-image.yml                   AerieOS built and booted under QEMU: called by build-image.yml to publish, and on its own for a branch push touching the image
  lint.yml                       aerie lint itself with nothing skipped, and the unit tier, on a pull request and before a release's tag publishes, on this runner; the root tier beside them, in a container on a hosted one
  dashboard.yml                  the dashboard's browser suites, on a pull request that changes what they test and before a release's tag publishes, on this runner
  android-app.yml                the companion app's build: on a push to main that touches it, as a job of a tag's run (the unsigned APK handed to the controller to sign), or by hand
  companion-app.yml              the Windows companion's .exe, the .pyz and the VS Code extension: as a job of a tag's run, its files attested and handed to that run's last job, or by hand for a release that exists, attached to it
  release-rehearsal.yml          every step a release's tag runs and every check it is held to, on a branch by hand or aerie version rehearse, publishing nothing, with the tag's own tools: the agent signed with a key made in the job, the container image built with it, pushed nowhere, started on each release's /config and its root tier run, the bundle packed and the notes written; and the seal's steps dry, with a key made in the job, the Android app among the files, signed with a key of the job's and held to it by the runner's apksigner
  runner-smoke-test.yml          proves this runner picks up jobs, carries its toolchain and cannot see the shielded PAT (manual)
```
