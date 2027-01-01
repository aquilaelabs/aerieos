# Coding agents

A session on a space runs a coding agent in a terminal on a node: Claude
(Anthropic's Claude Code), ChatGPT (OpenAI's Codex CLI), Copilot (GitHub's
Copilot CLI), Grok (xAI's Grok Build) or Any model (OpenCode, through a
node's model router), each used the same way and held to the same briefing
and guards. Each is a pack, and a pack from the vetted
catalog can bring another: Gemini (Google's Antigravity CLI) is the first,
[below](#an-agent-from-the-catalog-gemini).
This page says what each agent is to AerieOS, where it is installed and
signed in to, and how each is wired.

## One list of agents, each a pack

A coding agent is a pack: a folder whose manifest says how its program is
installed into a node's toolchain store and, under `agent`, how it is
launched, signed in, handed the briefing, held by the guards and read back
([tool-packs.md](tool-packs.md#a-coding-agent-of-your-own)). No coding
agent comes with AerieOS: each is an entry of the vetted catalog (Claude
Code, Codex, Copilot, Grok, Any model and Gemini, folders of the catalog's
`packs/agents/` and `packs/aerie/`), installed from the Library by a
person's choice, and an agent somebody else packs is a manifest of the
same shape. One reading checks
every one (`toolpacks.validate`), and one function turns each into a row
(`agents.row_of` in `scripts/dashboard/agents.py`), so the code names no
agent and asks the rows which agent it is looking at. The page keeps no
copy: the server sends it the rows inside the page and again with each
status read (`page-agents.js` reads them).

| Agent | Pack | Program | Signs in with |
|---|---|---|---|
| Claude | `claude` | Claude Code | an Anthropic account |
| ChatGPT | `codex` | Codex CLI | an OpenAI account (ChatGPT) |
| Copilot | `copilot` | Copilot CLI | a GitHub account with a Copilot plan |
| Grok | `grok` | Grok Build | a SuperGrok or X Premium+ account |
| Any model | `open` | OpenCode | none: a node's model router holds the keys |

Every agent is installed, updated and removed by the same job (the
toolchain job that installs any pack) and signed in and out by the same
pair of jobs (`agent-login`, `agent-logout`, each told which agent). A
session's name carries its agent (`claude-alpha`, `codex-alpha`), so one
person may run a Claude session and a Codex session on one space at once,
and two people may run different agents on it.

### What a row says

A row is its manifest's `agent` as the controller read it, with the pack's
name as its `id`:

| Key | What it says |
|---|---|
| `name`, `product`, `command`, `provider` | what a person reads it as, its program, the command a session runs and whose account signs it in |
| `models`, `efforts` | what Start offers for it |
| `model_from` | where those are read: its own `list`, the space's model `router`, or the `space`'s own dialog (the pick is each account's kept one for the space, read by the launcher) |
| `state_from` | where working and waiting are read: what its `hooks` last said, or the `title` its program sets on its pane |
| `title`, `pasted` | the marks its program sets at the head of its pane's title (working, waiting, and the words of a title with no task), and how its input box starts the placeholder for a long line typed in |
| `log` | the shape of the conversation log its program writes, which is how its conversations are read back: `messages`, `rollout`, `events`, `acp`, `export` |
| `signin` | how it signs in: the words that start it (`login`) and how it goes (`flow`) |
| `allow` | how it is told a command needs no asking |
| `hooks` | how the guards reach it: its `events` by its own names for them, its `payload`'s shape (a name, or the paths written out), its hooks file (`shape`, `file`, under its own home: `home_env`, `home`), and where its conversation's `log` is |
| `launch` | its launcher's lines: `base` (the words after its program), `model_args` and `effort_args` (or `model_env`, the variable a model is handed over in), `env`, `own_server`, `briefing` (how it is handed the briefing), `respawn` and `resume` (how a conversation goes on), `first_prompt`, `signed_in` (how it is known an account is signed in), `trust` (how its trust-this-folder question is answered), `more_dirs`, `view` (the folders a session's view keeps for it) |
| `transcripts` | the folder its conversations are kept in, under the account's home |
| `page` | what the page says of it in its own words: which `guards` hold for it and through what |
| `mcp`, `plugins` | where it keeps the MCP servers and the plugins an account added |

A manifest written before a pack could say `launch` says less, in older
words beside it; `row_of` writes those as the launch words they are, once,
so nothing that reads a row knows which way its manifest said it.

The controller writes every row into the bundle each node takes
(`config/agents.json`), and that one file is where a node's programs read
an agent from (`scripts/lib/agentids.py`): `bb-agent-hook` answers the
launcher from it (`--agent-facts`, `--launch-lines`, `--signed-in`,
`--resume-args`, `--first-run`), the sign-in's driver and its readers take
each agent's flow from it, and `bb-session` knows an agent's branch by it.
Two words a released install's records hold are no agent's own facts and
sit beside the rows (`scripts/dashboard/agent-words.json`): what a record
stores for a change a session made, and the agent a record that names none
is read as.

### Where an agent comes from

An install has no coding agent until a person installs one from the
Library, and nothing on the page asks for one before that: AerieOS is a
whole NAS without any. The Library's coding agents are the vetted
catalog's entries, each kept from the catalog's repository at the pin its
signed index names, as any pack of the catalog is. Where the index pins a
later one, the agent's Library card offers Software update, which keeps
the catalog's newer pin and then updates the node's copy, as for any pack.
So a changed flag, a new model or a newer version of the program is a
catalog commit and a maintainer's signature, and no install waits for a
release.

Most of a manifest's words are open to anybody's pack. A few name a part
of AerieOS itself and are held to an entry of AerieOS's own tier, which
the signed index says and a manifest never says of itself
([What only AerieOS's own may say](tool-packs.md#what-only-aerieoss-own-may-say)).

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
  1 to 9); a slot past it is refused at the terminal. Which slot a New or
  a Resume takes is the controller's answer, the lowest one free for you
  (`POST /api/agent/slot`), so a New pressed in two browsers at the same
  moment starts two sessions, and a slot whose session has just ended is
  taken again at once.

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
([toolchains.md](toolchains.md#the-library)): what it is, the version the
node's store holds, and Install or Software update. **Machines, then Installed**
holds what that node has: a row per agent installed there, which opens on
your sign-in, what you added to the agent and Remove.

- **The version.** Each card and row says the version of the agent in the
  node's toolchain store, which the node reports with every toolchain it
  holds. The version an install brings is the one its pack pins. A node
  whose copy is behind the pack as kept, or a pack the catalog pins a
  later one of, is offered Software update, and is a row in the bell,
  which opens the Library on that node.
- **Install, Software update, Remove.** Install and Software update on the Library's card,
  Remove on the Installed page's row; an administrator's, or whoever may install
  toolchains on that node. Each ends that agent's sessions on the node
  first, then queues the toolchain job that installs any pack
  ([below](#how-an-agent-is-installed)): what the pack
  downloads is fetched and held to a sha256 the manifest carries before
  anything of it runs. The store is the job account's and read-only in a
  session's view, so an update typed in a session changes nothing that
  runs. Nothing installs or updates by itself, and each agent's own updater
  is switched off in a session where its manifest names the switch.
- **Your sign-in on that node.** A sign-in is one account's on one node and
  never travels to another. Each person signs in to a coding agent with
  their own account, since a vendor's subscription terms usually cover one
  person. Claude's flow prints a link and waits for the
  code the page gives back. Codex's, Copilot's and Grok's are device flows: the
  row shows the link and a one-time code, which you enter on OpenAI's,
  GitHub's or xAI's page; nothing is pasted back. Codex's device login has to be
  switched on in the ChatGPT account's security settings first. Each
  agent's sign-in is described as data in its manifest
  ([A sign-in from the page](tool-packs.md#a-sign-in-from-the-page)):
  how its link starts, where its code is, how it ends, the file the
  sign-in is kept in and where who is signed in is read. One driver on the
  node runs every agent's from that, so what goes up the job's log is the
  link and the code, never the program's screen. An agent whose manifest
  describes no flow signs in in its own session's terminal, and its page
  says so.

- **Your plugins and MCP servers.** Each agent's own page on a node (Open on
  its Installed row) lists what you added to that agent on the node, as the node last said:
  its plugins, where its manifest says where it keeps them, and
  its MCP servers by name (never their settings). They are changed
  in a session, for you alone.

The Nodes page keeps one line per node saying which agents are installed
there and which you are signed in to. A space's Start sends a person to
that agent's own page on its node, at its sign-in, when they have no
sign-in there.

### How an agent is installed

An agent's pack says its install at its manifest's top, as every pack does
([Declared downloads](tool-packs.md#declared-downloads)): what it fetches,
the steps that lay it out, and how the result is checked. Grok's:

```json
"install": {
  "fetch": [
    {"url": "https://x.ai/cli/grok-{version}-linux-x86_64",
     "version": "1.0.100",
     "sha256": "0d124621fd4e6fa9267fb9983779c037d9df0a4b47b0acc23724c9cae5924cba",
     "to": "dl/grok", "platform": "linux/amd64",
     "track": {"resolver": "text", "url": "https://x.ai/cli/stable"}}
  ],
  "steps": [["sh", "{dir}/install.sh"]],
  "verify": ["sh", "{dir}/verify.sh"]
},
"layout": {"bin": ["bin"], "tool": "bin/grok"}
```

The node fetches each download over `https`, holds it to its sha256, and
only then runs the steps, with no network: `install.sh` in the pack's
folder puts the program under `bin` in the pack's own folder of the
toolchain store, and `verify.sh` runs it once. A file that is not the
pinned bytes runs nothing and leaves nothing behind: the job names both
digests, and an install is refused until the pin moves. `layout.bin` puts
the program on the PATH of every session on the node, and `layout.tool` is
the file whose presence says the pack is installed.

Each of the five declares its vendor's own release file for each platform
(Claude Code's and Grok Build's program, Copilot CLI's and OpenCode's
archive, Codex CLI's package), so the Library's card reads **pinned** for
every one: an install brings the pinned version, which may be one behind
its vendor's until the pin moves. No vendor's installer script is run.

**How a pin moves.** The catalog's own run of `tools/pins.py` reads each
agent's pack as it reads the toolchains' rows ([Moving a pin](toolchains.md#moving-a-pin)),
each under its pack's name, and proposes a moved pin in the catalog: the
new version and digest written into its `packs/agents/NAME/bbtool.json`,
walked on a node before an install takes it.

**A node set up by an earlier release.** Such a release installed an agent
into the session account's home with a copy the node's root kept. A node
that still holds those moves by itself: its copies stay on a session's
PATH, so its sessions go on starting, and its census names them
(`agents_legacy`); the controller installs each one's pack on the node;
and once the store holds an agent's pack the node takes the older copies
away.

## The guards

Every guard a Claude session is held by holds for Codex, Copilot and Grok too,
through their own hooks rather than Claude Code's: AerieOS writes them
into the account's hooks file for each (Codex's `hooks.json`, Copilot's
`hooks/aerieos.json`, Grok's `~/.grok/hooks/aerieos.json`), each calling `bb-agent-hook` with the agent and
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

Hooks say nothing of a turn stopped with Escape, and nothing of themselves
once they are not run. So for an agent whose dot is its hooks' word the node
also looks at its screen, every two seconds, and tells the controller one
thing: whether it goes on showing something new with nobody at the keys. The
screen itself stays on the node. A session its hooks left at working whose
screen has been still since reads as waiting, and one that works two turns
running with nothing heard from its hooks is on the bell as working without
its guards. An agent whose pane's title says when it works (Claude Code) is
read by that, and is on the bell after one.

## What an agent need not ask about

Two things, the same for every agent: the `aerie` commands AerieOS itself
decides, and a command that only reads (searching, listing and reading
files, and git's `status`, `log`, `diff` and the like), alone or joined by a
pipe. The second list is `scripts/lib/cmdreads.py`; a line that writes a
file, runs another program, or holds anything the shell would fill in is not
on it and is asked about as ever. An agent whose own check already lets
plain reads through is left to it; one whose manifest says its hook answers
for these (`allow.how` `hook`) is answered yes there, and one told nothing
asks for both, as its Installed page says.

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
`k8s`, `tool`, `sign`, `pc`, `root`, `phone`, `settings` or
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

How each is told is its manifest's `agent.allow`
([tool-packs.md](tool-packs.md)): Claude Code by rules in the settings file
its session starts with, where a rule is decided before its classifier is
asked; Grok Build by an option on its command line; Codex
CLI by a rules file under the account's home, written at each start;
Copilot CLI is told nothing, since its rules name a command by its first
word and match a subcommand only for git, gh, npm and their like: a rule
for one `aerie` verb matched nothing, and one for all of `aerie` would let
`aerie run` through, so it asks, its Installed page says why, and its own
prompt's "don't ask again for aerie in this repo" is the person's to press;
OpenCode is started with every command allowed already; and an agent
whose rules live in the person's own settings file says `hook`, and is
answered by its hook before a tool, which approves one of these verbs typed
alone and nothing joined to it: in its own word where its manifest writes
its answers (`hooks.answers.pre.approve`), or as a decision where its hooks
file is the flat shape. Only a manifest that says `hook` is answered so;
the shape of an agent's hooks never says it alone. A session picks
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

A node says which agents it holds with every toolchain in its store
(`toolchain_versions` in its census, by the pack's name). Every few minutes
it reads, for each account, who it is signed in as, from where each
agent's manifest says its sign-in is kept and who is signed in is read
(`signin.flow`'s `kept` and `who`): the account a file names and its plan,
never a token. The controller keeps that per account, per node, per agent,
and holds no credential of any of them.

## An agent from the catalog: Gemini

A coding agent need not come with a release. A pack in the vetted catalog
brings one the same way the five are brought
([tool-packs.md](tool-packs.md)): its command, how its hooks file is laid
out, where its payload keeps each thing and how each answer is written. So
a new agent is a signed entry in the catalog, with no release of AerieOS.

Gemini is Google's Antigravity CLI (`agy`): by Google, Packaged by Aerie. Its card is
under Coding agents on the Library; **Install** shows what it fetches (the
program from Google's storage, held to its sha256) and its terms, and
keeps it; then install it on a node from the same card. Start agent then
offers Gemini on every space that has not switched it off under its
Coding agents.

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
one provider, the briefing as an instructions file, and its permissions,
the space's other repositories among the folders it may work in. The pack
pins OpenCode 2, which takes no model or folder on its command line: the
model picked at Start rides `OPENCODE_CONFIG_CONTENT` (its `model_env`),
a new space's brief goes after `--prompt`, and each session runs its own
server (`--standalone`), since the background one OpenCode shares between
sessions by default would not carry the session's own environment, which
the plugin below reads.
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
account's OpenCode plugins folder (`bb-agent-hook --plugin open`, from the
pack's row: OpenCode 2's shape, a default export with an `id` and a
`setup` that registers each event by the name its manifest gives it), calling
`bb-agent-hook open` before a tool (a refusal throws, so the tool does not
run, and what the hook says reaches the model beside the tool's result),
on a prompt (a refusal throws, so the model is never asked; what the hook
says is added to the prompt), at a permission ask, at the turn's end (a
check that sends it back hands the model its reason as a message that
starts its next turn) and after a summary (what the hook says is handed to
the model), and exporting the conversation (`opencode session export`)
into the tree's transcript folder at each turn's end, where aerie
transcripts and the Sessions view read it. A hook that cannot be run
refuses every tool and prompt rather than letting them through. Its
conversation ids are `ses_` and letters, which every reader of an id takes
(`lib/agentids.py` `CONV`). A refused prompt reads in OpenCode as a session
that failed to set up, not by its reason. A space no router allows is told
so at Start.
