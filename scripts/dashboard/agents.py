"""The coding agents a session may run, as one table.

A session used to be Claude's by construction: bb-tty's `claude:` argument,
the `claude-` session name, the `claude` census key, the claude-login job,
the ~/.claude/projects transcripts. Each of those is a fact about one agent,
and this table is where each agent's facts are written, so a place that
used to say claude asks here which agent a name or an argument is, and
what that agent's command, job, sign-in or transcript folder is called.

Each row is an adapter: how the agent installs and reports its version
(`command`, `reported`, `version`, `update_job`, and where its newest is
asked, `latest_url` or `latest_file`), signs in and out
(`provider`, `login_job`, `logout_job`), is launched (`arg`, `session`),
takes the briefing (`briefing`), is guarded (`guards`), reports its state
(`state`) and keeps its transcripts (`transcripts`). A row with `live`
False is planned and not wired: nothing parses a session name or an
argument as one of its, and no Start offers it, so the table can carry
the agents a later step wires without anything behaving differently now.

The rows themselves are data, agent-table.json beside this file, so this
module names no agent. No imports from the rest of the dashboard, like
names.py, so bb-tty, the node's bundle and the doctor can read it
standalone. The page holds no copy: it is sent page_rows() with the page
and with each status read (page-agents.js); the node agent's prefixes
(aerieos_agent/sessions.py AGENT_PREFIXES) are held to this table by
unit/test_agents.py.
"""
import json
import os
import re
import sys
from dataclasses import dataclass, field, fields

# lib/agentids.py, which a bundle carries beside this folder: the one rule
# for the catalog's newer adapter taking a row's place.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
import agentids  # noqa: E402


@dataclass(frozen=True)
class Agent:
    id: str                 # the table's key, and the stem of its names
    name: str               # what a person reads: on Start, the dock, a section
    product: str            # the program, as its makers call it
    command: str            # the binary a session runs, on the session account's PATH
    provider: str           # whose account signs it in, "" when it has none of its own
    reported: str           # the census key a node reports its version under
    update_job: str         # the node job that installs, updates or removes it
    login_job: str          # the node job that signs an account in, "" for none
    logout_job: str         # ...and out
    briefing: str           # how it is handed the briefing (BRIEFING below)
    guards: str             # what holds its guards (GUARDS below)
    state: str              # where working, waiting and asking are read from
    transcripts: str        # its conversations, under the account's home
    live: bool = False      # wired end to end: parsed, offered, started
    tool: str = ""          # its row's name in the Library and on the Installed page, "" when it has none yet
    latest_url: str = ""    # where the newest release is asked (an npm registry `latest`, or a plain version)
    latest_file: str = ""   # ...or, for a row with no registry, the installer's own `latest` file on its maker's download service; no pack's field
    census_suffix: str = ""  # what its --version prints after the number, kept on the census value a finished job writes
    says: dict = field(default=None, compare=False, hash=False)  # its own wording of a sentence agentcode.py says of every agent (agentcode.SAYS, by key), None for none
    pack: dict = field(default=None, compare=False, hash=False)  # a pack agent's adapter, None for the shipped
    allow: dict = field(default=None, compare=False, hash=False)  # how it is told a command needs no asking (ALLOW_HOW), None for no way
    install: dict = field(default=None, compare=False, hash=False)  # its install recipe (install_checked), None for one a pack installs
    signin: dict = field(default=None, compare=False, hash=False)  # how it signs in, as a pack's manifest says its own (agent.signin), None for none
    notes: dict = field(default=None, compare=False, hash=False)  # where its maker's notes for a version are (packformat.notes_refused), None for none
    hooks: dict = field(default=None, compare=False, hash=False)  # how AerieOS's guards reach it, in the words a pack's agent says its own (bb-agent-hook reads them from the table's file): its events' names, its payload's shape, its hooks file's shape, and where its conversation's log is
    launch: dict = field(default=None, compare=False, hash=False)  # how its launcher's lines are written (bb-agent-hook --launch-lines): model_args and effort_args, env, pass_env, steps, briefing, respawn, first_prompt
    models: tuple = ()      # the models Start offers for it, () where they are read elsewhere (the space's router, the space's own dialog)
    efforts: tuple = ()     # ...and the reasoning efforts
    model_from: str = "list"  # where Start's models are read (MODEL_FROM below)
    log: str = "events"     # the shape of the conversation log its program writes (transcripts.py reads by it): messages, rollout, events, acp, export
    state_from: str = "hooks"  # where working and waiting are read: what its hooks last said (hooks), or the title its program sets on its pane (title)
    page: dict = field(default=None, compare=False, hash=False)  # what the page says of it in its own words: `guards`, which of AerieOS's guards hold for it and through what; `plugins`, that it has plugins of its own an account adds, listed with its MCP servers; `extras`, how those are changed
    adapter_from: str = ""  # "catalog" where its adapter is the vetted catalog's newer copy and not this release's row
    rev: int = 1            # its adapter's revision: the catalog's copy of a shipped agent's adapter takes this row's place when its own is higher (catalogagents.py)
    mcp: dict = field(default=None, compare=False, hash=False)  # where it keeps the MCP servers an account set it up with (scripts/lib/login-list.py reads their names): a JSON file and key, or a TOML file and table
    plugins: dict = field(default=None, compare=False, hash=False)  # where it keeps the plugins an account installed, and the setting that says which are on (login-list.py)

    @property
    def arg(self):
        """bb-tty's argument prefix: `claude:PROJECT`."""
        return self.id + ":"

    @property
    def session(self):
        """The tmux session prefix, before the account's: `claude-PROJECT`."""
        return self.id + "-"


# What each was first checked against: Codex CLI 0.163.0,
# Copilot CLI 1.0.102 and OpenCode 1.19.4, their help and docs read. Codex
# and Copilot both carry hooks now (Codex's SessionStart, PreToolUse,
# PermissionRequest, UserPromptSubmit and Stop; Copilot's sessionStart,
# preToolUse, permissionRequest, userPromptSubmitted and agentStop), so
# their guards and their state are hooks as Claude's are; OpenCode's are a
# plugin's.
#
# How each takes the briefing: a system prompt file on its command line
# (Claude's --append-system-prompt-file), or an instructions file in the
# session's view that the agent reads the way it reads a project's own.
BRIEFING = {"system-prompt-file", "instructions-file"}


def _recipes():
    """Each shipped agent's install recipe (install_checked, below), by its
    id: kept as data beside this file (agent-recipes.json), since a recipe
    carries pins that move. The tool that proposes a newer pin
    (tools/pins.py) writes it there, the packs are written from it
    (tools/packs-export.py), and nothing holds a second copy. A reader
    with no such file beside it (the node's bundle carries this table
    alone, and is handed each recipe with its job) has none."""
    return _recipes_file("recipes")


def _recipes_file(key):
    """One of the maps agent-recipes.json holds by an agent's id: its
    `recipes`, and beside them `notes`, where each one's maker says what a
    version changed (packformat.notes_refused), which the pin tool reads
    when it moves a recipe's pin."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-recipes.json"), encoding="utf-8") as f:
            got = json.load(f).get(key)
    except (OSError, ValueError, AttributeError):
        return {}
    return got if isinstance(got, dict) else {}


RECIPES = _recipes()
NOTES = _recipes_file("notes")
# What holds the guards: the agent's own hooks (Claude's seven), or its
# approval policy and sandbox with the bb-session view and the bb wrapper
# holding what it has no hook for.
GUARDS = {"hooks", "plugin", "approval"}
STATES = {"hooks", "plugin", "session-log"}

def _table_file():
    """agent-table.json beside this file as it reads, {} where it does not."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-table.json"), encoding="utf-8") as f:
            got = json.load(f)
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


# The catalog's newer adapters as the controller keeps them, {id: adapter
# with its rev} (catalogagents.py hands them over through retable).
_newer: dict = {}


def _table():
    """The shipped agents' rows, read from agent-table.json beside this
    file: each in the words a pack's manifest says its own agent, so the
    table names nobody and a shipped agent is added, or one of its flags
    corrected, in data. A row's install recipe and its maker's notes are
    agent-recipes.json's, by its id. A key that starts with // is a note
    for the file's reader; one the adapter has no field for is passed
    over, so a file a later build wrote still reads. A reader with no such
    file beside it has no shipped agent, and says nothing: bb-tty and the
    hook then know the packs' alone."""
    rows = _table_file().get("agents")
    if isinstance(rows, list):
        # The catalog's newer adapter in a row's place: the ones this
        # bundle carries (a node), then the ones the controller keeps and
        # hands this module (retable).
        rows = agentids.merged(agentids.merged(rows, agentids._newer(os.path.dirname(os.path.realpath(agentids.__file__)))), _newer)
    known, out = {f.name for f in fields(Agent)} - {"install", "notes", "pack"}, []
    for r in rows if isinstance(rows, list) else ():
        if not (isinstance(r, dict) and isinstance(r.get("id"), str) and r["id"]):
            continue
        row = {k: (tuple(v) if k in ("models", "efforts") else v) for k, v in r.items() if k in known}
        try:
            out.append(Agent(**row, install=RECIPES.get(r["id"]), notes=NOTES.get(r["id"])))
        except TypeError:
            continue
    return tuple(out)


TABLE = _table()
# What a record stores for a change a session made, whichever agent ran it:
# the word is on disk in every notebook, so it is the file's to say and
# never a module's to spell, and the agent is named beside it (asker).
SESSION_WORD = str(_table_file().get("session_word") or "")
_BY_ID = {a.id: a for a in TABLE}
# The shipped agents' ids in the table's order, for a module that must name
# them. A program that cannot import this one reads lib/agentids.py or
# carries its own copy, each held to this by unit/test_agentids.py.
IDS = tuple(_BY_ID)

# ---- what an agent need not ask about ----------------------------------
# Every coding agent has a permission check of its own (Claude Code's rules
# and its classifier, Codex's execpolicy, Copilot's and Grok's allow lists),
# and none of them knows the space's Agents may. Left alone, each judges an
# `aerie` command by itself: the same release that ran one day was refused
# the next, with the space's dial on auto both times.
# AerieOS is what decides these verbs: each is checked on the controller
# against the space's dials, its pushing rules and its git host's permit, or
# waits for a person's answer on the bell. So an agent is told, in its own
# words, that these need no asking, and the answer is the controller's alone.
#
# The verbs the controller decides by a dial, a rule or a person's answer.
OWN_VERBS = ("version", "changelog", "roadmap", "bug", "rules", "design", "wiki", "memory", "report",
             "git", "forge", "devapp", "container", "vm", "k8s", "discord", "schedule", "tool", "sign", "pc", "root", "phone",
             "settings", "tidy")
# Beside them, what only reads, and what runs a program AerieOS or the space
# names rather than one the session does (the space's build and test
# commands, the linters, the emulator, a picture of a page): an agent that
# asked at each of these the first time it met it asked a person thirty
# times for what nobody would refuse. A verb, or a verb with its sub-verb
# where one of its sub-verbs is left out.
READ_VERBS = (("status",), ("help",), ("catchup",), ("preamble",), ("brief",), ("history",), ("projects",), ("work",),
              ("map",), ("drift",), ("jobs",), ("logs",), ("ci-log",), ("ci-labels",), ("diag",), ("doctor",),
              ("node",), ("nodes",), ("toolchains",), ("transcripts",), ("findings",), ("router-key",), ("proc",),
              ("lint",), ("build",), ("test",), ("emu",),
              ("capture", "shot"), ("capture", "browsers"), ("capture", "devices"), ("capture", "list"), ("capture", "ls"), ("capture", "prune"),
              ("dashboard", "test"), ("dashboard", "status"), ("dashboard", "trace"),
              *(("tests", sub) for sub in ("run", "unit", "preflight", "keep", "coverage", "last", "log", "bisect", "flakes",
                                           "root", "lab", "projection", "accept", "show", "note", "describe", "ingest",
                                           "drift", "flagged")))
# Left to the agent's own check, as the command would be if it were typed
# bare: what runs a command or a script of the session's own choosing
# (`aerie run`, `gpu run`, `shell`, `tests probe`, `capture reel` with its
# drive script, `browser`), an account's own doors (`login`, `token`,
# `users`), and `-p`, which can stand in front of any of them.
OWN_NAMES = ("aerie",)


def allow_says(agent_id):
    """Why this agent is told nothing about the aerie verbs, in its
    manifest's own sentence, or "": a shipped agent's from its row, a pack
    agent's from its adapter."""
    a = get(agent_id)
    spec, _why = allow_checked((a.allow if a else None) or ((a.pack or {}).get("allow") if a else None))
    return (spec or {}).get("says", "") if (spec or {}).get("how") == "none" else ""


def own_patterns():
    """Every command an agent need not ask about, as its first words: a
    pattern each, ("aerie", "roadmap") or ("aerie", "tests", "run")."""
    return [(name, *words) for name in OWN_NAMES
            for words in (*((v,) for v in OWN_VERBS), *READ_VERBS)]


def own_command(words):
    """Whether a command's words begin with one of those patterns."""
    words = tuple(words)
    return any(words[:len(p)] == p for p in own_patterns())
# How an agent takes the list, which its row here or its pack's manifest
# says (agent.allow): a rule in the settings file its session starts with
# (Claude Code), an option repeated on its command line (Grok), a
# rules file under its home (Codex), its own hook's answer before a tool
# (Antigravity CLI, whose rules are in the person's own settings file),
# or no way at all, with a sentence where there is a reason a person should
# read (`says`, shown on the agent's Installed page: an agent left asking
# with no word reads as broken). Nothing here or on the page names an
# agent: what one agent cannot do is its manifest's to say.
ALLOW_HOW = ("none", "settings", "flag", "rules-file", "hook")
_ALLOW_SAYS = re.compile(r"[A-Za-z0-9 ,.:;'()/-]{10,400}")
_ALLOW_FLAG = re.compile(r"--[a-z][a-z0-9-]{1,30}")
_ALLOW_RULE = re.compile(r"[A-Za-z0-9_ ()\[\]{}=,:.*\"'-]{3,120}")
_ALLOW_FILE = re.compile(r"\.?[A-Za-z0-9_-]{1,40}(/[A-Za-z0-9._-]{1,60}){0,5}")


def allow_checked(spec):
    """(spec, why): an agent's `allow` as it is kept, or why it is refused.
    A manifest's words reach a command line and a file under the account's
    home, so each is held to a shape: the option's name, a rule that carries
    {cmd} or {argv}, a file by its path under the home."""
    if spec in (None, "", {}):
        return None, ""
    if not isinstance(spec, dict) or spec.get("how") not in ALLOW_HOW:
        return None, f"agent.allow.how is one of {', '.join(ALLOW_HOW)}"
    how = spec["how"]
    if how == "none":
        says = spec.get("says")
        if says is None:
            return None, ""
        if not (isinstance(says, str) and _ALLOW_SAYS.fullmatch(says)):
            return None, "agent.allow.says is one plain sentence a person reads on the agent's page: why it is told nothing"
        return {"how": "none", "says": says}, ""
    if how == "hook":
        # No rule of its own: bb-agent-hook answers for each verb (own_verb).
        return {"how": "hook"}, ""
    rule = spec.get("rule")
    if not (isinstance(rule, str) and _ALLOW_RULE.fullmatch(rule) and ("{cmd}" in rule or "{argv}" in rule)):
        return None, "agent.allow.rule is the agent's own rule for one command, with {cmd} (aerie version) or {argv} ([\"aerie\", \"version\"]) where the command goes"
    out = {"how": how, "rule": rule}
    if how == "flag":
        if not (isinstance(spec.get("flag"), str) and _ALLOW_FLAG.fullmatch(spec["flag"])):
            return None, "agent.allow.flag is the option that takes one rule, e.g. --allow"
        out["flag"] = spec["flag"]
    if how == "rules-file":
        f = spec.get("file")
        if not (isinstance(f, str) and _ALLOW_FILE.fullmatch(f) and ".." not in f):
            return None, "agent.allow.file is the rules file's path under the account's home, e.g. .codex/rules/aerieos.rules"
        out["file"] = f
    return out, ""


def allow_plan(agent_id, spec=None):
    """What starting this agent's session does so it need not ask about the
    verbs AerieOS decides: {"settings": [rule...], "args": [option, rule,
    ...], "file": {"path", "text"} or None}. Empty for an agent with no way
    of being told, and for one its hook answers for, which a start does
    nothing toward. `spec` is a pack agent's own, where the caller holds its
    adapter (a node's bb-tty, which has no table of packs)."""
    a = get(agent_id)
    spec, _why = allow_checked(spec or (a.allow if a else None) or ((a.pack or {}).get("allow") if a else None))
    plan = {"settings": [], "args": [], "file": None}
    if not spec or spec["how"] in ("hook", "none"):
        return plan
    rules = [spec["rule"].replace("{cmd}", " ".join(p)).replace("{argv}", json.dumps(list(p))) for p in own_patterns()]
    if spec["how"] == "settings":
        plan["settings"] = rules
    elif spec["how"] == "flag":
        plan["args"] = [x for r in rules for x in (spec["flag"], r)]
    elif spec["how"] == "rules-file":
        head = "# Written by AerieOS at each session's start: the aerie verbs that need no asking here.\n"
        plan["file"] = {"path": spec["file"], "text": head + "\n".join(rules) + "\n"}
    return plan

# ---- how an agent is installed ---------------------------------
# A shipped agent's install recipe is its row's `install`, which its pack's
# manifest in the catalog carries as agent.install. The controller hands the
# recipe to the node with each install, update and removal, the catalog's
# where the signed index pins a pack whose `rev` is higher than this table's
# (agentcode.recipe), so a pin that moves is answered by a catalog commit and
# a maintainer's signature, with no release of AerieOS. `rev` moves by one
# with any change to a recipe here, or a catalog still holding the old one
# wins.
#
# A recipe is held like any entry's install (pack format 5): what it fetches
# is declared (`fetch`, each download with its sha256 or its publisher's
# signature under a key in `keyring`), the node fetches and holds each before
# anything runs, and `steps` then run from what was fetched, each a list of
# words and never a line a shell reads. Without `online` the steps run with
# no network; with it the recipe says in one sentence what its pinned
# installer downloads by itself. Beside them, what is the agent's own: the
# variable a version is handed to an installer through (`pin`), the
# installer's environment (`env`), where the program lands under the
# account's home (`bin`), older places a removal clears (`also`), and the
# folder a named version is read from (`fresh`).
#
# A vendor's installer fetched over https and handed to a shell as it
# arrives (`script`, in the place of fetch and steps) is no recipe: nothing
# in it holds what arrives, so it is refused as a shape, whoever signed the
# index that names it.
_INSTALL_NAME = re.compile(r"[A-Z][A-Z0-9_]{1,40}")
_INSTALL_VALUE = re.compile(r"[A-Za-z0-9._/{}:=-]{0,200}")
_INSTALL_PATH = re.compile(r"\.?[A-Za-z0-9_-]{1,40}(/[A-Za-z0-9._{}-]{1,60}){1,5}")
# What an installer's environment never sets is the format's one rule for
# a variable an entry may set (packformat.env_name_ok).
# A step of a held recipe: a few plain words. What it runs is a file the
# recipe fetched ({dir}/...), sh or bash on one, or one of the tools that
# only put files in place; so a step is never a line of shell, and nothing
# reaches a shell from the network but a file held to its entry.
INSTALL_STEPS_MOST, INSTALL_WORDS_MOST = 8, 16
INSTALL_HOLES = ("{dir}", "{home}", "{version}")
INSTALL_TOOLS = ("mkdir", "tar", "unzip", "install", "ln", "chmod")
INSTALL_SHELLS = ("sh", "bash")
_INSTALL_WORD = re.compile(r"[A-Za-z0-9_@%+=:,./{}-]{1,200}")
INSTALL_KEYS = frozenset(("rev", "fetch", "keyring", "online", "steps", "pin", "env", "bin", "also", "fresh"))


def _install_path(v, braces=""):
    """Whether `v` is a path of two or more parts under the account's home,
    with no braces but `braces` ({v} for the versions folder)."""
    if not (isinstance(v, str) and _INSTALL_PATH.fullmatch(v)) or ".." in v.split("/"):
        return False
    rest = v.replace(braces, "") if braces else v
    return "{" not in rest and "}" not in rest


def install_version(spec):
    """The version a held recipe's downloads say they are, or "": the one
    version every download that says one says. It fills {version} in the
    recipe's steps, and is what an install brings where the program itself
    is among the downloads and the steps run with no network."""
    fetch = spec.get("fetch") if isinstance(spec, dict) else None
    said = {f.get("version") for f in fetch if isinstance(f, dict) and f.get("version")} if isinstance(fetch, list) else set()
    return said.pop() if len(said) == 1 else ""


def install_pins(spec):
    """The version an install of this recipe brings whatever its vendor's
    newest is, or "": the one its downloads declare (install_version), where
    the steps run with no network, and where an installer that keeps the
    network is handed that version by the recipe's own steps ({version}
    among their words) with no variable through which another could be
    asked for. An installer asked through its variable brings whichever
    version it is asked for. The node's agent reads it the same way
    (base.recipe_pins)."""
    if not isinstance(spec, dict) or not spec.get("steps"):
        return ""
    if spec.get("online") and (spec.get("pin") or not any(
            "{version}" in str(w) for step in spec["steps"] if isinstance(step, (list, tuple)) for w in step)):
        return ""
    return install_version(spec)


def _install_steps(steps, fetch):
    """Why a held recipe's steps are not ones, or ""."""
    said = (f"agent.install.steps lists up to {INSTALL_STEPS_MOST} commands, each a list of plain words: a file the recipe fetched "
            f"({{dir}}/...), sh or bash on one, or one of {', '.join(INSTALL_TOOLS)}, with {', '.join(INSTALL_HOLES)} where a path goes")
    if not (isinstance(steps, list) and 1 <= len(steps) <= INSTALL_STEPS_MOST):
        return said
    kept = {"{dir}/" + f["to"] for f in fetch}
    for step in steps:
        if not (isinstance(step, list) and 1 <= len(step) <= INSTALL_WORDS_MOST
                and all(isinstance(w, str) and _INSTALL_WORD.fullmatch(w) and ".." not in w.split("/") for w in step)):
            return said
        for w in step:
            rest = w
            for hole in INSTALL_HOLES:
                rest = rest.replace(hole, "")
            if "{" in rest or "}" in rest:
                return said
            # A fetched file is named as its download is kept.
            if w.startswith("{dir}/") and w not in kept:
                return (f"agent.install.steps names {w}, which is no download agent.install.fetch keeps: "
                        "a step runs and reads what the recipe declares")
        run = step[1] if step[0] in INSTALL_SHELLS and len(step) > 1 else step[0]
        if step[0] in INSTALL_SHELLS and not run.startswith("{dir}/"):
            return said
        if not (run.startswith("{dir}/") or step[0] in INSTALL_TOOLS):
            return said
    if any("{version}" in w for step in steps for w in step) and not install_version({"fetch": fetch}):
        return "agent.install.steps names {version}, and its downloads do not say one version to fill it with"
    return ""


def install_checked(spec):
    """(spec, why): an agent's install recipe as it is kept, or why it is
    refused. The node's agent holds the same shape to what it is handed
    (aerieos_agent/base.py recipe_checked; unit/test_agentcode.py holds the two
    to each other). A held recipe's downloads, keys and sentence are the
    format's own shapes (packformat), read here only where a recipe says
    them: a standalone reader of this table checks no recipe."""
    if spec in (None, "", {}):
        return None, ""
    if not isinstance(spec, dict):
        return None, "agent.install is an object: rev, fetch and steps, pin, env, bin, also, fresh"
    rev = spec.get("rev")
    if not (isinstance(rev, int) and not isinstance(rev, bool) and 1 <= rev <= 9999):
        return None, "agent.install.rev is a whole number from 1, one more with each change to the recipe"
    import packformat  # noqa: PLC0415 (the format's shapes, where a recipe is checked)
    if "script" in spec:
        return None, "agent.install.script is no recipe: an installer is a download the recipe declares and holds, run from the file (fetch and steps)"
    # A key the form does not have is said, not dropped: a recipe that
    # says `run` for steps would otherwise install nothing in silence.
    if set(spec) - INSTALL_KEYS:
        return None, (f"agent.install names {', '.join(sorted(str(k) for k in set(spec) - INSTALL_KEYS))}: "
                      "it is rev, fetch, keyring, online, steps, pin, env, bin, also and fresh")
    fetch, errors, _new = packformat.fetch_checked(spec.get("fetch"), "agent.install.fetch")
    if not errors and not fetch:
        errors = ["agent.install.fetch lists what its steps install from: a recipe declares at least one download"]
    keyring, online = {}, ""
    if not errors and spec.get("keyring") is not None:
        keyring, errors = packformat.keyring_checked(spec["keyring"], "agent.install.keyring")
    if not errors and spec.get("online") is not None:
        online, errors = packformat.online_checked(spec["online"], "agent.install.online")
    if not errors:
        errors = [f"agent.install.fetch's {f['to']} is signed under {f['signed']['keys']}, which agent.install.keyring does not carry"
                  for f in fetch if f.get("signed") and f["signed"]["keys"] not in keyring][:1]
    if errors:
        return None, errors[0]
    why = _install_steps(spec.get("steps"), fetch)
    if why:
        return None, why
    how = {"fetch": fetch, **({"keyring": keyring} if keyring else {}), **({"online": online} if online else {}),
           "steps": [list(s) for s in spec["steps"]]}
    pin = spec.get("pin")
    if pin is not None:
        if not (isinstance(pin, (list, tuple)) and len(pin) == 2 and all(isinstance(x, str) for x in pin)
                and _INSTALL_NAME.fullmatch(pin[0]) and packformat.env_name_ok(pin[0])
                and re.fullmatch(r"[A-Za-z0-9._-]{0,12}\{v\}[A-Za-z0-9._-]{0,12}", pin[1])):
            return None, "agent.install.pin is the variable a version is handed through and how it is written, e.g. [\"VERSION\", \"v{v}\"], or null"
        pin = [pin[0], pin[1]]
    env = spec.get("env") or {}
    if not (isinstance(env, dict) and len(env) <= 8 and all(
            isinstance(k, str) and _INSTALL_NAME.fullmatch(k) and packformat.env_name_ok(k)
            and isinstance(v, str) and _INSTALL_VALUE.fullmatch(v) and ".." not in v
            and "{" not in v.replace("{home}", "") and "}" not in v.replace("{home}", "") for k, v in env.items())):
        return None, "agent.install.env is the installer's own variables, each a plain value with {home} for the account's home"
    if not _install_path(spec.get("bin")):
        return None, "agent.install.bin is where the installer leaves the program, under the account's home, e.g. .local/bin/codex"
    also = spec.get("also") or []
    if not (isinstance(also, (list, tuple)) and len(also) <= 6 and all(_install_path(x) for x in also)):
        return None, "agent.install.also is the older places a removal clears, each under the account's home"
    fresh = spec.get("fresh") or ""
    if fresh and not (_install_path(fresh, "{v}") and "{v}" in fresh):
        return None, "agent.install.fresh is the folder a named version is read from, with {v} for the version"
    return {"rev": rev, **how, "pin": pin, "env": dict(sorted(env.items())), "bin": spec["bin"],
            "also": list(also), "fresh": fresh}, ""


# The coding agents installed packs bring: the server sets this
# to toolpacks.offered_agents, [(name, label, adapter)]; a standalone reader
# (bb-tty, the doctor) has none. Each is an ordinary row, live, installed and
# updated as its pack is, so it has no update or sign-in job of its own.
pack_source = lambda: ()    # noqa: E731
# The node jobs that sign an account in to a pack's agent and out of it: one
# pair for all of them, the job's spec naming which (the agent's jobs.py).
PACK_LOGIN, PACK_LOGOUT = "agent-login", "agent-logout"
_packs = {"key": None, "rows": ()}



def installed_on(reported):
    """The ids of the coding agents a node has, from what it reported: a
    shipped one by the version its session facts carry, a pack's by its
    pack among what the node's toolchain store holds, which is where a node
    says a pack is there."""
    se, held = (reported or {}).get("session") or {}, (reported or {}).get("toolchain_versions")
    held = held if isinstance(held, dict) else {}
    return [a.id for a in live() if (held.get(a.id) if a.pack else se.get(a.reported))]


def _pack_rows():
    got = tuple(pack_source() or ())
    if got != _packs["key"]:
        rows = []
        for name, _label, a in got:
            if name in _BY_ID:
                continue
            signs_in = bool((a.get("signin") or {}).get("flow"))
            rows.append(Agent(id=name, name=a.get("name") or name, product=a.get("product") or name, command=a.get("command") or name,
                              provider=a.get("provider") or "", reported=name, update_job="",
                              # One that describes its sign-in's flow is signed in
                              # from the page as a shipped one is,
                              # by one job for every pack's agent, told which.
                              login_job=PACK_LOGIN if signs_in else "", logout_job=PACK_LOGOUT if signs_in else "",
                              briefing="instructions-file" if (a.get("briefing") or {}).get("how") == "env-file" else "system-prompt-file",
                              guards="hooks", state="hooks", transcripts=(a.get("transcripts") or {}).get("dir") or "",
                              live=True, tool=name, pack=a, allow=allow_checked(a.get("allow"))[0],
                              # What a pack's manifest may say as a shipped
                              # row does (pack format 6, agentwords.py).
                              models=tuple(a.get("models") or ()), efforts=tuple(a.get("efforts") or ()),
                              model_from=a.get("model_from") or "list", state_from=a.get("state_from") or "hooks",
                              log=a.get("log") or "events", hooks=a.get("hooks"), launch=a.get("launch"),
                              page=a.get("page"), mcp=a.get("mcp"), plugins=a.get("plugins")))
        _packs.update(key=got, rows=tuple(rows))
    return _packs["rows"]


def signs_in():
    """{id: adapter} for the shipped agents that say how they sign in, each
    in the shape a pack agent's cleaned adapter has (name, product, command,
    provider, env, login, signin.flow), so one driver on the node runs
    every agent's sign-in and one reader says who is signed in
    (scripts/lib/login-flow.py, login-list.py)."""
    out = {}
    for a in TABLE:
        if a.signin and a.signin.get("flow"):
            out[a.id] = {"name": a.name, "product": a.product, "command": a.command, "provider": a.provider,
                         "env": dict(a.signin.get("env") or {}), "login": list(a.signin.get("login") or []),
                         "signin": {"flow": dict(a.signin["flow"])}}
    return out


def flow_of(agent_id):
    """How this agent's sign-in goes, as its row or its pack's manifest
    says (signin.flow), or None for one that describes none."""
    a = get(agent_id)
    if a is None:
        return None
    return ((a.signin or {}).get("flow") if not a.pack else ((a.pack.get("signin") or {}).get("flow"))) or None


def rows():
    """Every agent: the table's, then the ones installed packs bring."""
    return TABLE + _pack_rows()


def page_rows():
    """Every agent a session may run, as the page's table holds one
    (page-agents.js AGENTS): the shipped in the table's order, then the
    ones installed packs bring, each with the models and efforts Start
    offers and what holds its guards. The page keeps no row of its own: it
    is sent these with the page and again with each status read."""
    out = []
    for a in live():
        row = {"id": a.id, "name": a.name, "product": a.product, "command": a.command, "provider": a.provider, "live": True, "pack": bool(a.pack),
               # Signed in from the page where its row or its pack says how; else in its session's terminal.
               "signin": bool(a.login_job),
               # The census key a node reports its version under.
               "reported": a.reported,
               # Where Start's models are read, and the keys this account's kept pick is under.
               "model_from": a.model_from if a.model_from in MODEL_FROM else "list", "kept": list(kept_keys(a)),
               # Whose its adapter is where it is not this release's own row's, and its revision.
               "adapter": a.adapter_from, "rev": a.rev}
        says = a.page or {}
        guards = str(says.get("guards") or "")
        if a.pack and not guards:
            # A pack that does not say it in its own words: what its hooks' events hold.
            evs = (a.pack.get("hooks") or {}).get("events") or {}
            lacks = [w for k, w in (("recall", "the house rules' recall after a summary"), ("asking", "the asking mark")) if k not in evs]
            guards = "the same guards through its own hooks, from its pack's adapter" + (f", but for {' and '.join(lacks)}, which it names no hook for" if lacks else "")
        row.update(models=list(a.models), efforts=list(a.efforts), guards=guards,
                   plugins=bool(says.get("plugins")), extras=str(says.get("extras") or ""))
        out.append(row)
    return out


# Each agent's own models and reasoning efforts, what Start's model and
# effort step offers for it and the only words bb-tty passes on (a table
# lookup, never a word from the URL): its row's `models` and `efforts`, by
# its id, for the rows that list any of their own. bb-tty is handed them
# with the agent's other facts (bb-agent-hook --agent-facts).
# Where the models Start offers for an agent are read: its own `models`
# (list); the space's model router (router); or the space's own dialog
# (space), whose pick is each account's kept one for the space under the
# bare keys and is read by the launcher, so it never rides an argument.
MODEL_FROM = {"list", "router", "space"}


def kept_keys(agent):
    """The two keys an account's kept model and effort for a space are
    stored under for this agent: the bare ones for the one whose pick is the
    space's own dialog's, its id before them for every other. Stored names."""
    return ("model", "effort") if agent.model_from == "space" else (f"{agent.id}_model", f"{agent.id}_effort")


MODELS = {a.id: a.models for a in TABLE if a.models and a.model_from == "list"}
EFFORTS = {a.id: a.efforts for a in TABLE if a.efforts and a.model_from == "list"}
# ...and the ones the space's own dialog offers: the agent's whose pick is
# the space's (model_from space), kept under the bare keys.
SPACE_MODELS = next((a.models for a in TABLE if a.model_from == "space"), ())
SPACE_EFFORTS = next((a.efforts for a in TABLE if a.model_from == "space"), ())


def retable(newer=None):
    """The table read again with the catalog's newer adapters in their
    rows' places (`newer`: {id: adapter with its rev}, as catalogagents
    keeps them; nothing puts the release's own rows back). Everything this
    module derives from the table follows: a module that reads agents.TABLE
    or asks get() sees the new rows at its next read."""
    global _newer, TABLE, IDS, SPACE_MODELS, SPACE_EFFORTS
    _newer = dict(newer or {})
    TABLE = _table()
    _BY_ID.clear()
    _BY_ID.update({a.id: a for a in TABLE})
    IDS = tuple(_BY_ID)
    for kept, key in ((MODELS, "models"), (EFFORTS, "efforts")):
        kept.clear()
        kept.update({a.id: getattr(a, key) for a in TABLE if getattr(a, key) and a.model_from == "list"})
    SPACE_MODELS = next((a.models for a in TABLE if a.model_from == "space"), ())
    SPACE_EFFORTS = next((a.efforts for a in TABLE if a.model_from == "space"), ())
    # The packs' rows are made beside the table's: made again.
    _packs.update(key=None, rows=())
def page_table():
    """What the page is sent of the agents, with the page and with each
    status read: the rows (page_rows) and the word a record stores for a
    session's change, which the page reads a record's `by` against."""
    return {"agents": page_rows(), "session_word": SESSION_WORD}


# Any model's models are the router's (router.models_for), read per project
# rather than kept here; a pick is held to that list by prefs and bb-tty.
OPEN_MODEL = re.compile(r"^[A-Za-z0-9._:/-]{1,120}$")


def get(agent_id):
    """The adapter called this, or None."""
    k = str(agent_id or "")
    return _BY_ID.get(k) or next((a for a in _pack_rows() if a.id == k), None)


def live():
    """The agents a session may run today, Claude first."""
    return tuple(a for a in rows() if a.live)


def default():
    """The agent a record or an argument that names none is read as: the
    table's first."""
    return TABLE[0]


# A second session of one agent on one project is a slot of its own:
# `claude-alpha` is the first, as every session was named before, and
# `claude-alpha~2` the second. tmux keeps `~` as it is (names.tmux_name
# rewrites `.` and `:` alone), and no project's name carries one.
SLOT_SEP = "~"
_SLOT = re.compile(r"~([2-9])$")


def _split_slot(stem):
    m = _SLOT.search(stem)
    return (stem[:m.start()], int(m.group(1))) if m else (stem, 1)


def of_session(base):
    """(agent, stem) for a session name with its account prefix already off
    (`claude-alpha` -> (Claude, "alpha")), or (None, "") for a shell or
    anything else. Only a live agent's names are read as an agent's. The
    stem is the project's as tmux writes it, whichever slot the session is
    (`claude-alpha~2` -> (Claude, "alpha")): slot_of says which."""
    base = str(base or "")
    for a in live():
        if base.startswith(a.session) and len(base) > len(a.session):
            stem = _split_slot(base[len(a.session):])[0]
            return (a, stem) if stem else (None, "")
    return None, ""


def slot_of(base):
    """Which slot an agent's session name is: 1 for `claude-alpha`,
    2 for `claude-alpha~2`; 0 for a name that is no agent's."""
    a, _stem = of_session(base)
    return _split_slot(str(base)[len(a.session):])[1] if a else 0


def is_session(base):
    """True when a session name (account prefix off) is an agent's."""
    return of_session(base)[0] is not None


def of_arg(arg):
    """(agent, rest) for a terminal argument (`claude:alpha:r:UUID` ->
    (Claude, "alpha:r:UUID")), or (None, "") for any other."""
    arg = str(arg or "")
    for a in live():
        if arg.startswith(a.arg):
            return a, arg[len(a.arg):]
    return None, ""


def slot_of_arg(arg):
    """The slot a terminal argument opens: its `:s:N`, 1 when it
    names none, as every argument from before slots does."""
    a, rest = of_arg(arg)
    m = re.search(r":s:([0-9]{1,2})(?::|$)", rest) if a else None
    n = int(m.group(1)) if m else 1
    return n if 1 <= n <= MAX_SLOTS else 1


def project_of_arg(arg):
    """The project an agent's argument names, or ""."""
    a, rest = of_arg(arg)
    return rest.split(":")[0] if a else ""


# The most slots of one agent a person may have on one project, whatever a
# project's own cap says: what the names can carry.
MAX_SLOTS = 9


def session_name(agent_id, project, slot=1):
    """The tmux session an agent's conversation on a project runs in,
    before the account prefix a node puts in front of it. tmux rewrites
    `.` and `:` to `_` (names.tmux_name). A slot past the first carries its
    number."""
    a = get(agent_id) or default()
    n = int(slot or 1) if str(slot or 1).isdigit() else 1
    return re.sub(r"[.:]", "_", a.session + str(project)) + (f"{SLOT_SEP}{n}" if 1 < n <= MAX_SLOTS else "")


def installable():
    """The agents the Library installs on a node, Claude first: every
    row with a toolchain row of its own, live or not yet, since an agent
    is installed before a session can start it. A pack's agent is not
    among them: it is installed and updated as its pack is."""
    return tuple(a for a in TABLE if a.tool)


def asked_by():
    """The agent whose session is asking, from AERIE_AGENT, which bb-tty's
    launcher sets for every agent and the relay carries from a node: its
    id, or "" when it is none of the table's. For what a record names as
    its asker, never for whether it may: every gate holds for every agent's
    session alike."""
    a = get(os.environ.get("AERIE_AGENT", ""))
    return a.id if a else ""


def asker(by):
    """{"agent": id} for a record made by a session (SESSION_WORD, the
    stored word for any session's), {} otherwise: added beside `by`, which
    keeps its stored values."""
    a = asked_by() if SESSION_WORD and by == SESSION_WORD else ""
    return {"agent": a} if a else {}


def by_tool(name):
    """The agent whose row in the Library is called this, or None."""
    return next((a for a in TABLE if a.tool and a.tool == str(name)), None)


def prefixes():
    """The live agents' session prefixes, for a reader that only needs to
    say whether a name is an agent's (the node agent, idle.py)."""
    return tuple(a.session for a in live())
