"""The coding agents a session may run, each a row made from its pack.

A coding agent is a pack: a manifest that says how its program is installed
into a node's toolchain store and, under `agent`, how it is launched, signed
in, handed the briefing, held by the guards and read back (docs/tool-packs.md).
None comes with AerieOS: each is installed from the catalog, or is a pack
somebody adds, by a person's choice. Either way its
manifest is checked by one reading (toolpacks.validate) and turned into a row
by one function (row_of), and every place that used to say an agent's name
asks here what that agent's command, sign-in or transcript folder is. This
module names no agent.

No row is kept here: rows() reads the manifests this place has, and the page
is sent page_rows() with the page and with each status read (page-agents.js).
A node is handed the rows in its bundle (config/agents.json), which
lib/agentids.py reads for the programs there.
"""
import json
import os
import re
import sys
from dataclasses import dataclass, field

# lib/agentids.py, which a bundle carries beside this folder. The library
# goes after what is on the path already, never before it: the two folders
# share a module's name (diag.py), and the library's put first gave a
# process that imported this module the command where it asked for the
# dashboard's own.
_lib = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib")
if _lib not in sys.path:
    sys.path.append(_lib)


def _own_agentids():
    """lib/agentids.py of this tree, whatever else of that name the path
    reaches first: a copy elsewhere (an installed bundle's, when a tool of
    its library started this process) says where ITS rows are, and a
    controller reading those would take a node's handed rows for its own."""
    import importlib.util  # noqa: PLC0415
    path = os.path.realpath(os.path.join(_lib, "agentids.py"))
    got = sys.modules.get("agentids")
    if got is not None and os.path.realpath(getattr(got, "__file__", "") or "") == path:
        return got
    spec = importlib.util.spec_from_file_location("agentids", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["agentids"] = mod
    spec.loader.exec_module(mod)
    return mod


agentids = _own_agentids()

HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST = "bbtool.json"
# No coding agent comes with AerieOS: each is a pack of the catalog's that a
# person installs from the Library, and nothing assumes one is wanted. The
# agent packs a test works with (the tree's test/agent-packs, never in an
# image) are named to it by the harness, a pack's folder each.
FIXTURES_ENV = "AERIE_TEST_AGENT_PACKS"


def fixture_dir():
    """The folder of agent packs a test is handed, "" for none: named by
    the test harness, or, under the unit test runner, the checkout's own
    (an image holds no test/ folder, so an install never has one)."""
    named = os.environ.get(FIXTURES_ENV, "")
    if named or "unittest" not in sys.modules:
        return named
    tree = os.path.normpath(os.path.join(HERE, "..", "..", "test", "agent-packs"))
    return tree if os.path.isdir(tree) else ""


@dataclass(frozen=True)
class Agent:
    id: str                 # its pack's name, and the stem of its sessions' names
    name: str               # what a person reads: on Start, the dock, a section
    product: str            # the program, as its makers call it
    command: str            # the binary a session runs, which its pack's layout puts on PATH
    provider: str           # whose account signs it in, "" when it has none of its own
    transcripts: str        # the folder its conversations are kept in, under the account's home
    row: dict = field(default=None, compare=False, hash=False)  # its row whole (row_of), as a node is handed it
    allow: dict = field(default=None, compare=False, hash=False)  # how it is told a command needs no asking (ALLOW_HOW), None for no way
    signin: dict = field(default=None, compare=False, hash=False)  # how it signs in: the words that start it (login) and how it goes (flow)
    hooks: dict = field(default=None, compare=False, hash=False)  # how AerieOS's guards reach it: its events' names, its payload's shape, its hooks file's shape, and where its conversation's log is
    launch: dict = field(default=None, compare=False, hash=False)  # how its launcher's lines are written (bb-agent-hook --launch-lines): model_args and effort_args, env, pass_env, steps, briefing, respawn, first_prompt
    models: tuple = ()      # the models Start offers for it, () where they are read elsewhere (the space's router, the space's own dialog)
    efforts: tuple = ()     # ...and the reasoning efforts
    model_from: str = "list"  # where Start's models are read (MODEL_FROM below)
    log: str = "events"     # the shape of the conversation log its program writes (transcripts.py reads by it): messages, rollout, events, acp, export
    state_from: str = "hooks"  # where working and waiting are read: what its hooks last said (hooks), or the title its program sets on its pane (title)
    page: dict = field(default=None, compare=False, hash=False)  # what the page says of it in its own words: `guards`, which of AerieOS's guards hold for it and through what; `plugins`, that it has plugins of its own an account adds, listed with its MCP servers; `extras`, how those are changed
    mcp: dict = field(default=None, compare=False, hash=False)  # where it keeps the MCP servers an account set it up with (scripts/lib/login-list.py reads their names): a JSON file and key, or a TOML file and table
    plugins: dict = field(default=None, compare=False, hash=False)  # where it keeps the plugins an account installed, and the setting that says which are on (login-list.py)
    title: dict = field(default=None, compare=False, hash=False)  # the marks its program sets at the head of its pane's title (state_from title): working, waiting, and fresh, the words of a title with no task
    asking: dict = field(default=None, compare=False, hash=False)  # how it is known that it waits on its person's answer where no hook of its says so: `title`, the marks at the head of its pane's title
    pasted: str = ""        # how its input box starts the placeholder for a long line typed in, which counts as that line's echo (notify.tell)

    @property
    def signs_in(self):
        """Whether the page signs an account in to it: its manifest says how
        its sign-in goes (signin.flow). One that says none signs in in its
        own session's terminal."""
        return bool(self.signin.get("flow"))

    @property
    def arg(self):
        """bb-tty's argument prefix: `claude:PROJECT`."""
        return self.id + ":"

    @property
    def session(self):
        """The tmux session prefix, before the account's: `claude-PROJECT`."""
        return self.id + "-"


def _json(path):
    """A JSON object a file holds, {} where it does not read as one."""
    try:
        with open(path, encoding="utf-8") as f:
            got = json.load(f)
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


# Two words a released install's records hold, which are no agent's own
# facts (agent-words.json beside this file): what a record stores for a
# change a session made, whichever agent ran it, which is on disk in every
# notebook and so is the file's to say and never a module's to spell; and
# the agent a record, an argument or a job that names none is read as.
_WORDS = _json(os.path.join(HERE, "agent-words.json"))
SESSION_WORD = str(_WORDS.get("session_word") or "")
UNNAMED = str(_WORDS.get("unnamed") or "")


def row_of(name, adapter):
    """A coding agent's row from its pack's name and its manifest's `agent`
    as toolpacks.validate keeps it: the one shape every reader takes, here
    and on a node. A manifest from before one could say `launch` says less,
    in words beside it (env, briefing, model_flag, respawn, first_prompt,
    and a variable or a file beside its sign-in): those are the launch words
    they always were, and are written as them here, once, so nothing that
    reads a row knows which way its manifest said it."""
    a = adapter if isinstance(adapter, dict) else {}
    si = a.get("signin") if isinstance(a.get("signin"), dict) else {}
    if isinstance(a.get("launch"), dict):
        launch = dict(a["launch"])
    else:
        launch = {"env": dict(a.get("env") or {}), "briefing": dict(a.get("briefing") or {"how": "none"}),
                  "respawn": list(a.get("respawn") or []), "first_prompt": dict(a.get("first_prompt") or {"how": "none"})}
        if a.get("models") and a.get("model_flag"):
            launch["model_args"] = [a["model_flag"], "{model}"]
    if "signed_in" not in launch and (si.get("env") or si.get("file")):
        launch["signed_in"] = {**({"env": [si["env"]]} if si.get("env") else {}), **({"file": si["file"]} if si.get("file") else {})}
    tr = a.get("transcripts") if isinstance(a.get("transcripts"), dict) else {}
    row = {"id": str(name), "name": str(a.get("name") or name), "product": str(a.get("product") or name),
           "command": str(a.get("command") or name), "provider": str(a.get("provider") or ""),
           "hooks": a.get("hooks") if isinstance(a.get("hooks"), dict) else {}, "launch": launch,
           "signin": {"login": list(a.get("login") or []), **({"flow": si["flow"]} if isinstance(si.get("flow"), dict) and si["flow"] else {}),
                      **({"also": list(si["also"])} if si.get("also") else {}),
                      **({"present": list(si["present"])} if si.get("present") else {})},
           "transcripts": {k: str(tr.get(k) or "") for k in ("dir", "file", "session_key")},
           "models": list(a.get("models") or [])}
    for k in ("allow", "efforts", "model_from", "state_from", "title", "asking", "pasted", "log", "page", "mcp", "plugins", "skills", "elsewhere"):
        if a.get(k) not in (None, "", [], {}):
            row[k] = a[k]
    return row


def agent_of(row, **more):
    """The row as this module's readers hold it."""
    return Agent(id=row["id"], name=row["name"], product=row["product"], command=row["command"], provider=row["provider"],
                 transcripts=row["transcripts"]["dir"], row=row, allow=allow_checked(row.get("allow"))[0], signin=row["signin"],
                 hooks=row["hooks"], launch=row["launch"], models=tuple(row["models"]), efforts=tuple(row.get("efforts") or ()),
                 model_from=row.get("model_from") or "list", log=row.get("log") or "events", state_from=row.get("state_from") or "hooks",
                 page=row.get("page"), mcp=row.get("mcp"), plugins=row.get("plugins"),
                 title=row.get("title") or {}, asking=row.get("asking") or {}, pasted=str(row.get("pasted") or ""), **more)


def ordered(agents):
    """Agents in the order every list of them is in: the one an unnamed
    record is read as first, then by id."""
    return tuple(sorted(agents, key=lambda a: (a.id != UNNAMED, a.id)))


def fixture_ids():
    """The ids of the agent packs a test is handed (fixture_dir): the
    folders there that hold a manifest, () where none is named."""
    d = fixture_dir()
    try:
        return tuple(sorted(x for x in os.listdir(d) if os.path.isfile(os.path.join(d, x, MANIFEST)))) if d else ()
    except OSError:
        return ()


def fixture_manifest(agent_id):
    """One of those manifests as its file has it, {} for none."""
    return _json(os.path.join(fixture_dir(), str(agent_id), MANIFEST)) if agent_id in fixture_ids() else {}


def __getattr__(name):
    """The lists other modules read as this module's own, each worked out
    from the rows when it is asked for: the ids, the models and efforts
    Start offers by an agent's id (the rows that list any of their own),
    and the ones the space's own dialog offers (the agent's whose pick is
    the space's, kept under the bare keys)."""
    if name == "IDS":
        return tuple(a.id for a in rows())
    if name in ("MODELS", "EFFORTS"):
        return {a.id: getattr(a, name.lower()) for a in rows() if getattr(a, name.lower()) and a.model_from == "list"}
    if name in ("SPACE_MODELS", "SPACE_EFFORTS"):
        return next((getattr(a, name[6:].lower()) for a in rows() if a.model_from == "space"), ())
    raise AttributeError(name)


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
             "git", "forge", "devapp", "container", "vm", "k8s", "schedule", "tool", "sign", "root", "phone",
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
    manifest's own sentence, or ""."""
    a = get(agent_id)
    spec = a.allow if a else None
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
    spec, _why = allow_checked(spec or (a.allow if a else None))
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

# The coding agents this install's kept packs offer: the server sets this
# to toolpacks.offered_agents, [(name, label, adapter)], which on a
# controller is every agent installed there; a standalone reader (a tool,
# the doctor) has none kept.
pack_source = lambda: ()    # noqa: E731
# The node jobs that sign an account in to a coding agent and out of it:
# one pair for every agent, the job's spec naming which (the node agent's
# jobs.py).
LOGIN_JOB, LOGOUT_JOB = "agent-login", "agent-logout"
_packs = {"key": None, "rows": ()}


def on_node(reported, agent):
    """Whether a node has this agent to run, from what it reported: its pack
    among what the node's toolchain store holds, which is where a node says
    a pack is there. Until a node set up by an earlier release has moved,
    also the copy that release installed there its own way: said by its id
    (agents_legacy) once the node's agent is this release's, and before
    that, while the node's agent is still the earlier one and takes its
    sessions on, by its program's name among the session facts it reports."""
    rep = reported or {}
    held = rep.get("toolchain_versions") if isinstance(rep.get("toolchain_versions"), dict) else {}
    if held.get(agent.id) or agent.id in (rep.get("agents_legacy") or ()):
        return True
    se = rep.get("session") if isinstance(rep.get("session"), dict) else {}
    return bool(se.get(agent.command)) and isinstance(se.get(agent.command), str)


def installed_on(reported):
    """The ids of the coding agents a node has (on_node), in the one order."""
    return [a.id for a in rows() if on_node(reported, a)]


def _pack_rows():
    got = tuple(pack_source() or ())
    if got != _packs["key"]:
        _packs.update(key=got, rows=tuple(agent_of(row_of(name, a)) for name, _label, a in got))
    return _packs["rows"]


def flow_of(agent_id):
    """How this agent's sign-in goes, as its manifest says (signin.flow),
    or None for one that describes none."""
    a = get(agent_id)
    return (a.signin.get("flow") or None) if a else None


def computed():
    """Every agent, made here from the packs this place keeps: none until a
    person installs one. A test is handed agent packs of its own as well
    (fixture_dir), each where no kept pack has its name."""
    kept = _pack_rows()
    handed = _fixtures()
    # Asked a thousand times a status read: the order is worked out again
    # only when the kept packs' rows are other ones.
    if _computed["of"] is not kept or _computed["with"] is not handed:
        mine = {a.id for a in kept}
        _computed.update({"of": kept, "with": handed, "rows": ordered(kept + tuple(a for a in handed if a.id not in mine))})
    return _computed["rows"]


_computed = {"of": None, "with": None, "rows": ()}
_handed_fixtures = {}


def _fixtures():
    """The agents of the packs a test is handed (fixture_dir), each by the
    one reading of a pack's (toolpacks.validate, asked for here and not at
    the top since that module reads this one); () on any install."""
    d = fixture_dir()
    if not d:
        return ()
    if d not in _handed_fixtures:
        import toolpacks  # noqa: PLC0415
        out = []
        for i in fixture_ids():
            clean, _errors = toolpacks.validate(fixture_manifest(i), official=True)
            if clean and clean.get("pack_agent"):
                out.append(agent_of(row_of(i, clean["pack_agent"])))
        _handed_fixtures[d] = tuple(out)
    return _handed_fixtures[d]
_handed = {}


def _is_handed():
    """Whether this place is handed its rows as a file. A file a test or a
    node names (AERIE_AGENTS_JSON) is looked for at each use; the bundle's
    own place is looked at once, since a controller is never handed one
    while it runs."""
    path = agentids.rows_file()
    if os.environ.get("AERIE_AGENTS_JSON"):
        return os.path.isfile(path)
    if path not in _handed:
        _handed[path] = os.path.isfile(path)
    return _handed[path]


def rows():
    """Every agent, in the one order (ordered). A place that is handed its
    rows (a node, in its bundle: agentids.rows_file) reads those; the
    controller makes them from the manifests it holds."""
    filed = agentids.file_rows() if _is_handed() else None
    return ordered(agent_of(r) for r in filed) if filed is not None else computed()


def rows_json():
    """What the bundle carries as config/agents.json, for the nodes: every
    agent's row as this controller made it."""
    return json.dumps({"agents": [a.row for a in computed()]}, indent=1, sort_keys=True)


def page_rows():
    """Every agent a session may run, as the page's table holds one
    (page-agents.js AGENTS), in the one order (ordered), each with the models and efforts Start
    offers and what holds its guards. The page keeps no row of its own: it
    is sent these with the page and again with each status read."""
    out = []
    for a in live():
        row = {"id": a.id, "name": a.name, "product": a.product, "command": a.command, "provider": a.provider, "live": True,
               # Signed in from the page where its manifest says how; else in its session's terminal.
               "signin": a.signs_in,
               # Whether a session of it is refused while its account is signed out: its
               # manifest says how that is known (launch.signed_in). One that
               # does not say starts and asks in its own terminal.
               "held_signed_out": bool((a.launch or {}).get("signed_in")),
               # Whether a conversation of it goes on only in the session whose tree
               # it was recorded in (launch.resume.same_tree): Resume picks that slot.
               "resume_same_tree": bool(((a.launch or {}).get("resume") or {}).get("same_tree")),
               # Whether it is given the agent skills a space switched on: its
               # manifest names the folder it reads them from (skills.dir).
               "skills": bool(((a.row or {}).get("skills") or {}).get("dir")),
               # Where Start's models are read, and the keys this account's kept pick is under.
               "model_from": a.model_from if a.model_from in MODEL_FROM else "list", "kept": list(kept_keys(a))}
        says = a.page or {}
        guards = str(says.get("guards") or "")
        if not guards:
            # One that does not say it in its own words: what its hooks' events hold.
            evs = a.hooks.get("events") or {}
            lacks = [w for k, w in (("recall", "the house rules' recall after a summary"), ("asking", "the asking mark")) if k not in evs and not (k == "asking" and a.asking)]
            guards = "the same guards through its own hooks" + (f", but for {' and '.join(lacks)}, which it names no hook for" if lacks else "")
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
    return next((a for a in rows() if a.id == k), None)


def live():
    """The agents a session may run, in the one order."""
    return rows()


def default():
    """The agent a press that names none opens (a space whose Start names
    none, a sign-in asked for with no agent said): the one the stored word
    names where it is installed, the first of the others where it is not,
    and None where no agent is installed: nothing assumes one is wanted.
    A pick, for a person. What a record is filed under is default_id()."""
    got = rows()
    return next((a for a in got if a.id == UNNAMED), got[0] if got else None)


def default_id():
    """The id a record, a file or an argument that names no agent is filed
    under and read as: the stored word (agent-words.json), whichever agents
    are installed. It was once "the first agent here" where that one was
    not, and so another agent's id on an install without it: that agent's
    sign-in was kept in the unnamed one's file, its briefing was written as
    the unnamed one's, and all of it changed owner the day the unnamed one
    was installed. An identity does not move with what is installed."""
    return UNNAMED or (default().id if default() else "")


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
    a = get(agent_id) if agent_id else default()
    # One named and not here (its pack taken off while its session ran on)
    # keeps its own name: read as the first agent's, its hooks' words were
    # written over that agent's session.
    front = a.session if a else f"{agent_id}-"
    n = int(slot or 1) if str(slot or 1).isdigit() else 1
    return re.sub(r"[.:]", "_", front + str(project)) + (f"{SLOT_SEP}{n}" if 1 < n <= MAX_SLOTS else "")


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


def prefixes():
    """The live agents' session prefixes, for a reader that only needs to
    say whether a name is an agent's (the node agent, idle.py)."""
    return tuple(a.session for a in live())
