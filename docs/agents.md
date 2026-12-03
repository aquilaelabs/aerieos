# Coding agents

A session on a space runs a coding agent in a terminal on a node: Claude
(Anthropic's Claude Code), ChatGPT (OpenAI's Codex CLI), Copilot (GitHub's
Copilot CLI), Grok (xAI's Grok Build) or Any model (OpenCode, through a
node's model router), each used the same way and held to the same briefing
and guards. A pack from the vetted catalog can bring another: Gemini
(Google's Antigravity CLI) is the first, [below](#an-agent-a-pack-brings-gemini).
This page says what each agent is to AerieOS, where it is installed and
signed in to, and how each is wired.

## One table of agents

Every place that names an agent asks one table which agent it is
looking at: `scripts/dashboard/agents.py`, whose rows are data
(`agent-table.json` beside it, in the words a pack's manifest says its own
agent), so the module names no agent. The page keeps no copy: the server
sends it the table inside the page and again with each status read
(`page-agents.js` reads it). A row is an
adapter: the agent's name as a person reads it, its program and command,
whose account signs it in, the node jobs that install, sign in and sign out,
how it takes the briefing, what holds its guards, where its state and its
transcripts are read from.

| Agent | Program | Signs in with | Install job | Sign-in jobs | Sessions |
|---|---|---|---|---|---|
| Claude | Claude Code | an Anthropic account | `claude-update` | `claude-login`, `claude-logout` | yes |
| ChatGPT | Codex CLI | an OpenAI account (ChatGPT) | `codex-update` | `codex-login`, `codex-logout` | yes |
| Copilot | Copilot CLI | a GitHub account with a Copilot plan | `copilot-update` | `copilot-login`, `copilot-logout` | yes |
| Grok | Grok Build | a SuperGrok or X Premium+ account | `grok-update` | `grok-login`, `grok-logout` | yes |
| Any model | OpenCode | none: a node's model router holds the keys | `opencode-update` | | yes |

A session's name carries its agent (`claude-alpha`,
`codex-alpha`), so one person may run a Claude session and a Codex session
on one space at once, and two people may run different agents on it.

### What a row says

A row of `agent-table.json` is an agent's adapter, in the words a pack's
manifest says its own agent where the pack format has the word. Beside the
names and the jobs in the table above:

| Key | What it says |
|---|---|
| `models`, `efforts` | what Start offers for it |
| `model_from` | where those are read: its own `list`, the space's model `router`, or the `space`'s own dialog (the pick is each account's kept one for the space, read by the launcher) |
| `state_from` | where working and waiting are read: what its `hooks` last said, or the `title` its program sets on its pane |
| `log` | the shape of the conversation log its program writes, which is how its conversations are read back: `messages`, `rollout`, `events`, `acp`, `export` |
| `signin` | how it signs in: the command, and the flow as a pack's agent says its own |
| `allow` | how it is told a command needs no asking |
| `hooks` | how the guards reach it: its `events` by its own names for them, its `payload`'s shape (a name, or the paths written out), its hooks file (`shape`, `file`, under its own home: `home_env`, `home`), and where its conversation's `log` is |
| `launch` | its launcher's lines: `base` (the words after its program), `model_args` and `effort_args`, `env`, `briefing` (how it is handed the briefing), `respawn` and `resume` (how a conversation goes on), `first_prompt`, `signed_in` (how it is known an account is signed in), `trust` (how its trust-this-folder question is answered), `more_dirs` |
| `page` | what the page says of it in its own words: which `guards` hold for it and through what |

The page is sent these rows and draws from them; `bb-agent-hook` answers the
launcher from them (`--agent-facts`, `--launch-lines`, `--signed-in`,
`--resume-args`, `--first-run`) for a shipped agent and a pack's alike. A key
that starts with `//` is a note for the file's reader.

### Where an agent's adapter comes from

A release carries every row, so an install with no network starts every
agent as its release knew it. But most of a row is another program's facts
(the option its model is picked with, the name of its hook before a tool,
the models it offers, how its sign-in goes), and those move without asking
AerieOS. So a row has a `rev`, each agent's official pack in the vetted
catalog carries the same adapter in the same words, and the catalog's
signed index says its rev beside the pack's pin (`adapter_rev`). Where
that is higher than the release's row, the controller fetches the pack at
the pinned commit under its sha256, holds its adapter to the one reading
every adapter is held to (the same one a pack's own agent passes), and uses
it in the row's place: Start offers its models, and every node's sessions
are launched and guarded by it, since the nodes are handed it with the
catalog's other newer rows. A changed flag or a new model is then a catalog
commit and a maintainer's signature, and no install waits for a release.

What the catalog may correct is the adapter: its hooks, its launch, its
models and efforts, how it signs in and how it is told a command needs no
asking. Who the agent is (its id, its program, its jobs) is the release's
alone. A newer adapter that would hold the agent to less than the release's
row is refused and the row stays: one whose hooks ride another way or
another file, that names no hook for an event the row holds, whose sign-in
would be kept in another file than the one nodes seal and watch, or that
reads its models from somewhere else. So is one that says a word this
AerieOS does not know, which is an adapter written in a later pack format:
its entry keeps an older pin for this release, and that is the one read. A
taken adapter is a line in the audit, by `catalog`, with the revs it moved
between, and a refused one a line too. How an agent is installed travels
the same way under a rev of its own, below.

## Starting a session

A space's **Start agent** opens the chooser, in three bands under the
node it shows (a picker where the space works on several):

- **Yours here.** Every session of yours on the space, each agent's and
  each slot's on whichever node, with its state (working, waiting for you,
  asking you) and its **Open**, **Restart** and **End**.
- **Start.** A line for each agent installed on that node, the space's own
  first: **New** starts a conversation, or **Sign in** where you have no
  sign-in to it there, which opens that agent's own page on the node, at its sign-in.
- **Resume.** Your conversations on the space in one pulldown, newest
  first, each named by the label you gave it, or by its first words, with
  its agent and when it was; **Resume** beside it goes on with the one
  picked, and its note shows under it. One running in a session of yours
  says so and is not offered, since two sessions would write over it. A
  link under them opens all of them in the space's Sessions view.

While one of yours runs, the button reads **Manage agent**.

- **Several sessions of one agent.** New while a session of that agent is
  yours already starts a second one beside it, a **slot** of its own: its
  own session (`claude-alpha~2`), its own worktree on `<agent>/<name>-2`
  (the owner's too) and its own conversation, read as *Claude 2* in the
  dock, the card and Sessions. A Send with several of yours running asks
  which one. Each person may run three of one agent on a space at once
  unless its settings say otherwise (Agents may, *Sessions of one agent*,
  1 to 9); a slot past it is refused at the terminal.

- **A tree of its own.** Each agent's session works in a tree of its own: an
  agent other than Claude in a worktree on a branch `<agent>/<name>`
  (`codex/pat`), the owner's included; Claude keeps `claude/<name>` and the
  owner's space directory, so nothing that existed moves. Two agents of
  one person meet through git, as two people do.
- **The briefing, the agent's own way.** The same briefing a Claude session
  is handed, never written into the space's tree: Codex CLI is given it as
  developer instructions (`-c developer_instructions=...`, read from the
  file at exec), which add to its own rather than replace them; Copilot CLI
  reads it as an `AGENTS.md` in a folder named by
  `COPILOT_CUSTOM_INSTRUCTIONS_DIRS`; Grok Build has it appended to its own
  prompt (`--rules`, read from the file at exec).
- **Its first-run questions answered.** The session's tree is marked trusted
  in the agent's own config (Codex's `[projects."DIR"]`, Copilot's
  `trustedFolders`), so a read-only console never meets a question it cannot
  answer.
- **Its model and effort.** New conversation for Codex or Copilot turns to
  that agent's own models and reasoning efforts, its default first (Codex
  CLI's from `codex debug models`, Copilot CLI's from `copilot help config`,
  read on 22 Oct); the pick rides the terminal's argument and bb-tty passes
  only a word on that agent's list. Nothing is saved for the next start.
  Grok runs its own default model: no list of its is kept yet.
- **Which agents a space allows.** Its settings' Agents may section has
  Coding agents, a tick for each agent; one left unticked is not offered
  there and its terminal refuses. One always stays on: the last one ticked
  is held, and Start opens the first left on when the one it named is off.
- **Who may.** A role's Terminal area covers every agent alike: an account
  that may start a Claude session on a space may start any agent the
  space allows, and one that may not is offered none, the server refusing
  the same whoever asks.
- **The one Start opens.** Under the same ticks, *Start opens* names the
  agent listed first in Start agent's menu, and the one a space offers to
  install where its node lacks it; Claude unless it names another. The
  menu still offers every allowed agent installed on each node.
- **Signed in or refused.** A terminal that would start a Codex, Copilot or
  Grok session with no sign-in there says so and where to sign in, as
  Claude's does.

## The Library and the Installed page

**Build, then Library** has a card per coding agent under Coding agents,
for the node picked in the Build group's header
([toolchains.md](toolchains.md#the-library)): what it is, its version
against the latest, and Install or Software update. **Machines, then Installed**
holds what that node has: a row per agent installed there, which opens on
your sign-in, what you added to the agent and Remove.

- **The version.** Each card and row says what the node's session account runs
  against the newest release: Claude Code's from Anthropic's download
  service, Codex CLI's and Copilot CLI's from the npm registry, Grok Build's
  from its stable channel (`x.ai/cli/stable`), asked once
  after the controller starts, weekly, when a node starts, and on Check for
  updates in the Library. A node behind is a row in the bell, which
  opens the Library on that node.
- **Install, Software update, Remove.** Install and Software update on the Library's card,
  Remove on the Installed page's row; an administrator's, or whoever may install
  toolchains on that node. Each ends that agent's sessions on the node
  first, then runs the agent's install recipe as the session account
  ([below](#where-an-agent-s-install-recipe-comes-from)): what the recipe
  downloads is fetched and held to a sha256 the recipe carries before
  anything of it runs. Where the node's agent is root it then copies the
  binary somewhere the account cannot write, so an update typed in a
  session changes nothing that runs. Nothing installs or updates by itself:
  Copilot's and Grok's own updaters are switched off in a session.
- **Your sign-in on that node.** A sign-in is one account's on one node and
  never travels to another. Claude's flow prints a link and waits for the
  code the page gives back. Codex's, Copilot's and Grok's are device flows: the
  row shows the link and a one-time code, which you enter on OpenAI's,
  GitHub's or xAI's page; nothing is pasted back. Codex's device login has to be
  switched on in the ChatGPT account's security settings first. Each
  agent's sign-in is described as data, the same way a pack's agent
  describes its own ([A sign-in from the page](tool-packs.md#a-sign-in-from-the-page)):
  how its link starts, where its code is, how it ends, the file the
  sign-in is kept in and where who is signed in is read. One driver on the
  node runs every agent's from that, so what goes up the job's log is the
  link and the code, never the program's screen.

- **Your plugins and MCP servers.** Each agent's own page on a node (Open on
  its Installed row) lists what you added to that agent on the node, as the node last said: Claude Code's plugins, and
  every agent's MCP servers by name (never their settings). They are changed
  in a session, for you alone; Profile no longer lists them.

The Nodes page keeps one line per node saying which agents are installed
there and which you are signed in to. A space's Start sends a person to
that agent's own page on its node, at its sign-in, when they have no
sign-in there.

### Where an agent's install recipe comes from

How each of the five is installed is a recipe in its pack's manifest
(`packs/agents/NAME/bbtool.json`, the `agent.install` block), which the
controller hands to the node with every install, update and removal. A
recipe is held like any entry's install
([Declared downloads](tool-packs.md#declared-downloads)): whatever it
fetches is held to something the recipe itself carries, and nothing reaches
a shell from the network as it arrives.

```json
"install": {
  "rev": 2,
  "fetch": [
    {"url": "https://raw.githubusercontent.com/anomalyco/opencode/v{version}/install",
     "version": "1.19.6",
     "sha256": "a2dd59522b9a091b6cdb2e4870c0f2135f7da09807cd5a7e04222d4316925b72",
     "to": "dl/install",
     "track": {"resolver": "github-release", "repo": "anomalyco/opencode", "trim_prefix": "v"}}
  ],
  "online": "Its installer downloads the OpenCode build for this machine from github.com/anomalyco/opencode's releases, and checks it against nothing.",
  "steps": [["bash", "{dir}/dl/install", "--no-modify-path"]],
  "pin": ["VERSION", "{v}"],
  "env": {},
  "bin": ".opencode/bin/opencode",
  "also": [".local/bin/opencode"],
  "fresh": ""
}
```

| Key | What it says |
|---|---|
| `rev` | A whole number, one more with each change to the recipe. |
| `fetch` | What it downloads, each a declared download as every entry writes one: its `https` address, the file it is kept as, its `sha256` (or `signed`, its publisher's signature under a key in `keyring`), the `platform` it is for, the `version` it is, and for the tool that moves pins how a newer one is found (`track`, `found`). |
| `keyring` | The publisher's armored public keys a `signed` download is checked with, by name. |
| `online` | One sentence, where its pinned installer downloads the rest by itself: what, from where, and what it checks. With it the steps keep the network; without it they run with none. |
| `steps` | What runs once the downloads are held, each a list of plain words and never a line a shell reads: a file the recipe fetched (`{dir}/...`), `sh` or `bash` on one, or one of `mkdir`, `tar`, `unzip`, `install`, `ln` and `chmod`. `{dir}` is where the downloads landed, `{home}` the account's home, `{version}` the version the downloads say. |
| `pin` | The variable a version is handed to an installer through and how it is written (`["VERSION", "v{v}"]`), or `null` for a recipe that takes none. |
| `env` | Up to eight of the installer's own variables, with `{home}` for the account's home. Each name is held to [the one rule for a variable an entry sets](tool-packs.md#a-variable-an-entry-sets): never `PATH`, `HOME`, the account's name, a loader's, a shell's or an interpreter's start-up names, or one of AerieOS's own. |
| `bin` | Where the program is left, under the account's home. |
| `also` | Other places a removal clears, under the account's home. |
| `fresh` | The folder a named version is read from, with `{v}` (Claude Code's `versions` folder), or empty. |

**What a node does with one.** It fetches each download over `https`,
holds it to its sha256 or its signature, and only then runs the steps, as
the session account. The fetching, the holding and the cut are the ones a
toolchain's install goes through (`scripts/lib/held-run.sh` in the node's
bundle runs them), so there is one mechanism and one place to read it. A
file that is not the pinned bytes runs nothing and leaves nothing behind:
the job names both digests and says the vendor changed the file since
AerieOS pinned it, and an install is refused until the pin moves. With
`online`, the job says the recipe's sentence and the steps keep the
network.

Without `online` the steps run with no network, and the job says so
(`its steps run with no network`). Who makes the cut depends on the node,
since the steps run as the session account and that account has one way to
root, its session's view, and is given no second:

- **A managed node, whose agent is root** (agent 0.9.481 or newer): the
  agent makes the cut. The install is two runs as the session account: the
  first, with the network, fetches and holds the downloads; the second is
  started by the agent through its root helper, `bb-netcut`, which makes a
  network namespace holding nothing, covers `/run` with an empty folder so
  no daemon's socket there is reached, becomes the session account for good
  with no group but its own, and only then starts the steps. No sudo rule is involved. The account is
  the one the node's own enrollment names for sessions, never a word of the
  job's, and the second run checks for itself that it has no network before
  it runs anything.
- **A node whose agent is not root** (a guest node, a container): the
  account makes the namespace itself where the machine lets an account do
  that. Where it does not, the agent installed all the same, its steps with
  the network, and the job says that it could not cut.

**What each of the five is held to.** The Library's card says it in one
word, from the recipe alone (`held` on the agent's row, with its
`downloads`):

| Agent | Word | What is pinned | What a person notices |
|---|---|---|---|
| Copilot CLI | pinned | The program: its release's tarball for each platform, at the sha256 GitHub states for it, unpacked into `~/.local/bin` with no network. | It installs the pinned version, which may be one behind its vendor's until the pin moves. |
| Grok Build | pinned | The program: its vendor's binary for each platform, at the sha256 of the file as it was when the pin was made (its vendor states none, and its installer checks none), put in `~/.grok/downloads` with the command a link to it. | The same. Its vendor's installer is not run, so its shell completions and its `agent` command are not there. |
| Codex CLI | installer | Its vendor's installer as each release carries it, at the sha256 GitHub states. It downloads the package itself and checks it against GitHub's digest. | Software update brings the newest version; the installer is the one of the pinned release. |
| Any model (OpenCode) | installer | Its vendor's installer as its repository has it at the release's tag. It downloads the build for the machine and checks it against nothing. | The same. |
| Claude Code | installer | The program itself: its vendor's build for each platform at one version, at the sha256 its release's manifest states, fetched by AerieOS. It then installs itself and sets up its launcher, and where it fetches anything more it is from its vendor, held to that release's manifest. | It installs the pinned version, which may be behind its vendor's until the pin moves. |

A pinned row's `latest` is the version its recipe pins (`pinned`), since
that is what an install brings; `vendor_latest` is the newest its vendor
names. A node is behind, and Software update is offered, against the
first.

**How a pin moves.** `tools/pins.py` reads the five recipes as it reads
the toolchains' rows ([Moving a pin](toolchains.md#moving-a-pin)), each
under its Library name: `check` says what would move, `move` writes the
new version and digest into `scripts/dashboard/agent-recipes.json`, the
one file that holds the recipes, raises the recipe's `rev` and rewrites
the packs. The agent table reads that file, so nothing is copied.

A vendor's installer over https handed to `sh` or `bash` as it arrives
(`script`, in the place of `fetch` and `steps`, as a recipe before pack
format 5 was written) is no recipe: nothing in it holds what arrives, so a
manifest that says one is refused and the controller hands no node one.

A release carries each recipe, so an install with no network works as
before. The catalog's signed index says each agent's recipe `rev` beside
its pin (`install_rev`). Where that is higher than the release's, the
controller fetches the pack at the pinned commit, checks its archive's
sha256 and the recipe's shape, and hands the node the catalog's recipe
instead: the job's first line then says `by the catalog's recipe (rev N)`.
It is read once per commit, behind the Library as the page opens, so a
press on Software update does not wait for it; where nothing is newer, which is
nearly always, nothing is fetched at all. So when a vendor changes its
installer, or a pin should move, the answer is a catalog commit and a
maintainer's signature, and no install waits for a release. A catalog that
does not answer, a pack that is refused, or one no newer than the release
leaves the release's recipe in place. So does a newer one held to less
than the release's: a recipe that reads `pinned` is replaced only by one
that reads `pinned`, one that reads `installer` by either, and one that
reads `open` replaces nothing. A recipe taken is a line in the audit, by
`catalog`, with the revs it moved between. The node holds what it is handed to
the same shape and refuses anything else without running it. Its agent
keeps no installer of its own: every controller that ships agent 0.9.479
or newer hands the recipe over, and an install asked for with none is
refused.

## The guards

Every guard a Claude session is held by holds for Codex, Copilot and Grok too,
through their own hooks rather than Claude Code's: AerieOS writes them
into the account's hooks file for each (Codex's `hooks.json`, Copilot's
`hooks/builderbot.json`, Grok's `~/.grok/hooks/builderbot.json`), each calling `bb-agent-hook` with the agent and
the event, which says the agent's payload again in Claude's shape and runs
the same hooks in the same order: before a tool the hold while AerieOS
updates, the house rules' command guard and the work note; on a prompt the
relay, the rules and the node's turn limit; at the stop the house rules'
checks and the turn handed back; on the agent's own permission prompt the
asking mark. A refusal reaches Codex and Grok as Claude's does (exit 2) and Copilot
as its own `deny`. Grok also reads Claude's hooks from `~/.claude/settings.json`
on its own; a session turns that off, so each guard runs once. The hooks act only in a session AerieOS started; the
same agent run by hand is untouched. Codex's own hook trust is passed over
for AerieOS's where its version has the flag for it.

Not every guard has a place on every agent, and the space's settings
(Agents may, under How each agent is guarded) say which hold for which: Copilot has no hook
after a summary, so the house rules are not said again then, and Codex's and
Copilot's searches are in the shell, out of the code map's hint's reach.
Grok has no hook for its permission prompt alone, so its dot is never
asking, and it does not pass a prompt hook's words on to the model, so a
house rule named in a prompt is not said to it then.

## What an agent need not ask about

Every coding agent has a permission check of its own, and none of them knows
a space's Agents may: Claude Code's rules and, in its auto mode, a
classifier; Codex CLI's execpolicy; Copilot CLI's and Grok Build's allow
lists. Left to itself each judges an `aerie` command by its own lights, so a
release a space lets its sessions cut could run one day and be refused the
next. AerieOS is what decides those commands: each is checked on the
controller against the space's Agents may, its pushing rules and its git
host's permit, or waits on the bell for a person's answer. So each session
starts with its agent told, in the agent's own words, that these need no
asking, and the answer is the controller's alone.

Which commands, in two kinds. The ones the controller decides: `aerie`
followed by `version`, `changelog`, `roadmap`, `bug`, `rules`, `design`,
`wiki`, `memory`, `report`, `git`, `forge`, `devapp`, `container`, `vm`,
`k8s`, `discord`, `tool`, `sign`, `pc`, `root`, `phone`, `settings` or
`tidy`. And the ones that only read, or run a program AerieOS or the space
names rather than one the session does: `status`, `help`, `catchup`,
`preamble`, `brief`, `history`, `projects`, `work`, `map`, `drift`, `jobs`,
`logs`, `ci-log`, `ci-labels`, `diag`, `doctor`, `node`, `nodes`,
`toolchains`, `transcripts`, `findings`, `router-key`, `proc`, `lint`,
`build`, `test`, `emu`, `capture shot` (with `browsers`, `devices`, `ls` and
`prune`), `dashboard test` (with `status` and `trace`) and every `tests`
verb but `probe`. An agent that asked at each of these the first time it
met it asked a person dozens of times for what nobody would refuse.

Codex CLI reads every rules file under the account's `.codex/rules`, and
judges a line with a redirect, a substitution or a variable in it whole
rather than by its commands, so `aerie status 2>&1` is asked about where
`aerie status` and `aerie status | head` are not; the briefing tells every
session to pipe a reading verb and never redirect it.

Never the whole command. What runs a command or a script of the session's
own choosing is left to the agent's check, as it would be typed bare:
`aerie run`, `gpu run`, `shell`, `tests probe`, `capture reel` (which can
carry a script that drives the page) and `browser`; so are an account's own
doors (`login`, `token`, `users`), and `-p`, which can stand in front of any
of them.

How each is told is its manifest's `allow` (the table in `agents.py` for the
agents AerieOS ships, a pack's `agent.allow` for one a pack brings,
[tool-packs.md](tool-packs.md)): Claude Code by rules in the settings file
its session starts with, where a rule is decided before its classifier is
asked; Grok Build by an option on its command line; Codex
CLI by a rules file under the account's home, written at each start;
Copilot CLI is told nothing, since its rules name a command by its first
word and match a subcommand only for git, gh, npm and their like: a rule
for one `aerie` verb matched nothing, and one for all of `aerie` would let
`aerie run` through, so it asks, its Installed page says why, and its own
prompt's "don't ask again for aerie in this repo" is the person's to press;
OpenCode is started with every command allowed already; a pack's agent
whose rules live in the person's own settings file by its hook's answer
before a tool, which approves one of these verbs typed alone and nothing
joined to it. A session picks
this up when it starts: one already running keeps the rules it began with
until it is restarted. Claude Code's rule form is its documentation's and
Codex CLI's was checked with its own `execpolicy check`; Grok Build's and
Copilot CLI's are as their own help gives them and not yet walked in a
session.

## In the dock, the bell and the turn limit

A Codex, Copilot or Grok session's dot in the dock reads from its own hooks, since
its pane title is not Claude Code's: working from the prompt its turn began
on, waiting once the turn ended, asking while its own permission prompt is
up, which the bell shows as it does a Claude session's. Its turn on a node
with a limit on sessions working at once is its own beside a Claude session
of the same person, and every agent's working session counts toward the
limit and Home's sessions tile alike.

## Your conversations, every agent's

`aerie transcripts` in a session lists the asking account's own conversations
on the space, from every coding agent that account uses, each marked with
its agent, and never another account's (unless its person made one visible
on the Sessions view): the controller looks under that account's transcripts
and nowhere else. Codex's and Copilot's are kept by their Stop hook at the
end of every turn (Grok's too), copied from the agent's own log into an `<agent>/` folder
of the tree's folder in the account's transcripts, which the spaces share
or claudesync carries to the controller as it carries Claude Code's. The
Sessions view shows each row's agent, reads and downloads it, shares and
deletes it, and Resume opens that agent and no other: the log is put back
where the agent looks for it on a node that never ran it (Codex's
`sessions/`, Copilot's `session-state/`) and the agent is told to resume it.
Grok keeps a session under a folder of its own encoding, so a Grok
conversation resumes on the node that ran it, and elsewhere says so.

## What the node reports

The node's agent probes each agent's `--version` as the session account on
its heartbeat, under the census key the table names (`claude`, `codex`,
`copilot`, `grok`). Every few minutes it reads, for each account, who it is signed
in as: Claude Code's account from `.claude.json`, Codex CLI's from the id
token in `~/.codex/auth.json` (the account it names and its plan, never a
token), Copilot CLI's from the GitHub login its config remembers, Grok
Build's from `~/.grok/auth.json` (the email its token names, never the
token), each read from where the agent's sign-in data says it is. The
controller keeps that per account, per node, per agent, and holds no
credential of any of them.

## An agent a pack brings: Gemini

A coding agent need not ship with AerieOS. A pack in the vetted catalog
can bring one, its adapter written in the pack's manifest
([tool-packs.md](tool-packs.md)): its command, how its hooks file is laid
out, where its payload keeps each thing and how each answer is written. So
a new agent is a signed entry in the catalog, with no release of AerieOS.

Gemini is Google's Antigravity CLI (`agy`): by Google, Packaged by Aerie. Its card is
under Coding agents on the Library; **Install** shows what it fetches (the
program from Google's storage, held to its sha512) and its terms, and
keeps it; then install it on a node from the same card and tick it under
a space's **Settings, Toolchains**. Start agent then offers Gemini there.
It needs AerieOS 0.9.0-dev.5284 or later to be held as the others are.

- **Signing in.** With a Google account, from its page: open Gemini's row
  on the Installed page with the node picked, and under **Your sign-in**
  press **Sign in**. The page shows Google's link and a field; sign in to
  Google there and paste the code it gives back. This works on a phone.
  The other way is its own session's terminal, which a session that is
  not signed in opens on: the link there runs over many rows, so use it at
  a desk, where it can be copied whole. Either way the sign-in is kept in
  your home on that node
  (`~/.gemini/antigravity-cli/antigravity-oauth-token`), sealed there where
  the node seals sign-ins, and a later session starts signed in. **Sign
  out** on the same page removes it. Signing in from the page needs an
  AerieOS release after 0.9.0-dev.5284; on that one the terminal is the
  way.
- **Its first run.** Once, it asks for a color scheme and shows Google's
  terms with its data-use choice, and once a space it asks whether you trust
  the folder. Each is yours to answer: AerieOS answers none of them.
- **What holds it.** The briefing is handed over before its first call to
  the model, and again when a restart changed it. Its hooks call the same
  guards as every agent's: a command a house rule refuses is refused in the
  rule's words, an edit outside the session's tree is walled, and an
  `aerie` verb the controller decides is approved without its own prompt.
- **In the dock.** Working and waiting, as the others. It has no event for
  its own permission prompt, so the dock says working while it asks.
- **Not yet.** Its conversations are not listed under Your conversations,
  and Start offers no choice of model for it: it runs its own default. The
  page names a signed-in Gemini as a Google account, not by its address.

## Any model, through a router

The fifth agent signs in to nobody. The **Model router** is a card of the
Library's under Services, and it is set up on the node's Installed page:
with a node picked, its page there (Configure on its row) takes the
provider keys you give it, other OpenAI-compatible endpoints, Ollama
beside it where you turn it on, and the spaces allowed to use it;
Install deploys LiteLLM there as a written container once something is
behind it, Save on a deployed one rebuilds it with the change, and Remove
takes it off. On the Containers page it is a row of the System section. Each allowed space is handed the router's
address and a key of its own at a session's start, so its spend is its
own. Start's **Any model** offers the router's models with their context
and price where the router knows them (`Read the models` on its page reads
them), and OpenCode's own card says whether the router on that node is
there for it, and bb-tty
starts OpenCode with a config written for the session: the router as its
one provider, the briefing as an instructions file, and its permissions.
Each model is marked: one walked with OpenCode and AerieOS's tools
(`router.WALKED_MODELS`) plain, the rest **untested** and offered all the
same, and one whose context cannot hold the briefing and the house rules
(the block a session is handed, counted by the server) says **too small
for the briefing**, with Start's line under the picker saying by how much.
While an Any model session runs, its tab on the dock says what its space
has spent through the router so far (the key is the space's, so the
spend is) and, for a model Ollama runs on the node, its tokens per second
as the router's log last measured it (**Read the spend** on its page
reads both). Its guards are a plugin of AerieOS's that bb-tty writes into the
account's OpenCode plugins folder, calling `bb-agent-hook open` before a
tool (a refusal throws, so the tool does not run), on a prompt, at a
permission ask, at the turn's end and after a summary, and exporting the
conversation into the tree's transcript folder at each turn's end, where
aerie transcripts and the Sessions view read it. A space no router allows
is told so at Start.
