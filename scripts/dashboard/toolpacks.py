"""Tool packs: toolchains a person adds from a git repository of their
own choosing, which AerieOS neither ships nor lists anywhere.

A pack is a repository with a bbtool.json at its root. The manifest says how
the toolchain installs (the catalog's own recipe machinery, its source being
the pack's repository at the commit that was approved), the verbs a session
calls through `aerie tool PACK VERB`, and a guidance file a session reads before it
uses them. An administrator adds a pack by its URL: the controller fetches the
repository at its current commit, shows the manifest, and keeps it pinned to
that commit until somebody approves another. The record lives here, in
/config/toolpacks.json, and never in AerieOS's repository.

What a pack becomes is one catalog row (recipe), shipped to the nodes in the
bundle beside config/toolchains.json, so it installs, checks and removes the
way every toolchain does, into the store, read-only to sessions.

A pack may also be made here, with no repository of its own: a pasted
bbtool.json, or an uploaded zip or tarball of the pack's files. The
controller keeps it as a repository of its own (/config/toolpacks/NAME.git),
each approved version a commit there, so it is pinned, compared and approved
the same way; the nodes take it as a git bundle that travels in the bundle
beside config/toolpacks.json, and install it with the same pinned fetch.

    configure(state=, write_json=, unpack=)
    validate(manifest)          (clean, [errors]); official= is the caller's word that AerieOS ships it
    fetch(url, commit="")       the repository at a commit: {commit, manifest, guidance} or {error}
    stage(text=, archive=)      a pack made here, checked and held for Add: {staged, manifest, ...}
    add(url, commit, by) / add_staged(staged, by) / remove(name) / source(name)
    packs / recipes / hosted_files
"""
import sys
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import agents
import agentwords
import packformat
import seams
import services
import statefile
sys.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))  # the product's names
import addresses  # noqa: E402
import product  # noqa: E402

FILE = None
write_json = None
_lock = threading.RLock()

MANIFEST = "bbtool.json"
NAME = re.compile(r"^[a-z][a-z0-9-]{1,39}$")
# aerie tool's own words (scripts/aerie cmd_tool): a pack of somebody's named one
# would never be reached, so none may be (search and
# install among them); the official packs behind graphics, diagrams and office are the
# toolchains those words run.
AERIE_TOOL_WORDS = frozenset({"graphics", "diagrams", "docs", "office", "sound", "search", "install"})
NAME_OFFICIAL = re.compile(r"^[a-z][a-z0-9:-]{1,39}$")
# A shipped layout may name the pack's own root ("") or a place under the
# store's root (root:android/...), which a person's pack may not.
REL_OFFICIAL = re.compile(r"^(|root:[A-Za-z0-9._/-]{1,200}|(?!/)(?!.*(?:^|/)\.\.?(?:/|$))[A-Za-z0-9._/-]{1,200})$")
VERB = re.compile(r"^[a-z][a-z0-9-]{0,39}$")
# A path inside the pack: no way out of its directory, nothing hidden.
REL = re.compile(r"^(?!/)(?!.*(?:^|/)\.\.?(?:/|$))[A-Za-z0-9._/-]{1,200}$")
PLATFORM = re.compile(r"^(linux|darwin)/(amd64|arm64|\*)$")
# What a verb's words may name besides plain text: the pack's directory, the
# project's dist/, the project's name, and the words the caller gave.
PLACEHOLDERS = ("{dir}", "{dist}", "{project}", "{args}")
GUIDANCE_MAX = 16 * 1024
MANIFEST_MAX = 64 * 1024
# A pack's own icon on its Library card: a file in the pack, PNG, WebP
# or SVG, kept under the state and served as an image alone (server.py's
# /api/pack-icon), never drawn into the page as markup.
ICON_MAX = 64 * 1024
# A term's label is one line: a license's name, or a sentence its maker
# asks to be shown as written (an attribution a logo is used under). Cut
# here, never refused, so a release that reads fewer shows a longer one
# cut short.
TERM_MAX = 240
ICON_TYPES = {"png": "image/png", "webp": "image/webp", "svg": "image/svg+xml"}
# http too, for a git host on the LAN: what is installed is the commit an
# administrator approved, and git checks every object against its hash, so a
# fetch altered on the way is refused rather than installed.
URL = re.compile(r"^(https://|http://|git@|ssh://)[A-Za-z0-9._~:/@+-]{3,300}$")
ADDRESS_SAID = "a pack is a git repository's address: https://host/owner/repo"
# A repository anybody can read: https, and no account or token in the address.
PUBLIC = re.compile(r"^https://[A-Za-z0-9.-]{1,253}(:\d{1,5})?/[A-Za-z0-9._~/+-]{1,280}$")
FETCH_TIMEOUT = 120
# A pack made here: its address in the record, and where it is kept. It
# travels to every node in the bundle, so it is held small: a pack made
# here carries scripts and a manifest, and fetches anything big as it
# installs.
HERE = "here:"
HOSTED = None
unpack = None                 # projects.unpack_archive, handed over by configure()
HOSTED_MAX = 8 << 20
HOSTED_FILES = 2000
STAGE_TTL = 30 * 60
STAGE_ID = re.compile(r"^[0-9a-f]{16}$")
AUTHOR = ("-c", f"user.name={product.NAME}", "-c", f"user.email={product.SLUG}@localhost")


def configure(*, state, write_json, unpack=None):
    globals().update(FILE=Path(state) / "toolpacks.json", write_json=write_json,
                     HOSTED=Path(state) / "toolpacks", unpack=unpack)


def _packs_only(d):
    packs = d.get("packs") if isinstance(d.get("packs"), dict) else {}
    return {"packs": {k: v for k, v in packs.items() if isinstance(v, dict)}}


_store = statefile.Store(lambda: FILE, validate=_packs_only)


def _load():
    # No pack is installed before the module is told where its file is.
    return _store.load() if FILE is not None else _packs_only({})


def _words(v, what, errors, placeholders=PLACEHOLDERS):
    """A command as a list of words, never a string a shell would read."""
    if not isinstance(v, list) or not v or not all(isinstance(w, str) and w for w in v):
        errors.append(f"{what} is a list of words, e.g. [\"{{dir}}/bin/tool\", \"{{args}}\"]")
        return None
    for w in v:
        for m in re.findall(r"\{[a-z]+\}", w):
            if m not in placeholders:
                errors.append(f"{what} names {m}, which is not one of {', '.join(placeholders)}")
    if v.count("{args}") > 1:
        errors.append(f"{what} names {{args}} more than once")
    if any("{args}" in w and w != "{args}" for w in v):
        errors.append(f"{what}: {{args}} is a word of its own, the caller's words in its place")
    return [str(w) for w in v]


# One manifest for everything: a pack's tier, and the two
# blocks the official packs carry beyond a person's pack. `shipped` is a
# toolchain's recipe as config/toolchains.json has it (its source, probe,
# system packages and the rest), which the installer runs; `agent` is a
# coding agent's adapter as agents.py's table has it. Either stands in for
# install steps and verbs, since what they install is the tool itself.
TIERS = ("official", "vetted", "url")
# What a pack asks for per node: each field's kind, drawn by the
# Library as Configure on the card, the answers kept sealed on the
# controller and handed to the node. A `list` field is rows of `fields`.
CONFIG_KINDS = ("secret", "text", "choice", "list", "switch", "projects")
# Declared downloads (install.fetch): how many a pack may name, and the
# pack format that brought them.
FETCH_MAX, FETCH_FORMAT = packformat.FETCH_MAX, 3
CONFIG_NAME = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")
ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{0,40}$")
# A deployed thing an official pack stands for: the model router,
# nginx and the Scanners, the kinds services.py's table holds.
SERVICES = services.KINDS


def _agent_allow(a, out, errors):
    """An agent's `allow`: how it is told the aerie verbs the
    controller decides need no asking, checked by agents.allow_checked and
    kept only where it says a way."""
    spec, why = agents.allow_checked(a.get("allow"))
    if why:
        errors.append(why)
    elif spec:
        out["allow"] = spec


# A coding agent from a vetted pack: an adapter of data, never
# code. Its hooks file is one of the two shapes bb-tty writes for the shipped
# agents (grouped: {hooks: {EVENT: [{hooks: [{type, command, timeout}]}]}} as
# Claude's, Codex's and Grok's; flat: {version: 1, hooks: {EVENT: [{type,
# bash, timeoutSec}]}} as Copilot's), and its payload one of the two field
# shapes they send (Claude's snake_case, or the camelCase of Grok and
# Copilot), so bb-agent-hook holds it to the same guards with no code of its
# own. Before a tool, a prompt and the stop are required: an agent that
# cannot take the guards is not listed.
#
# An agent whose hooks are none of those says its own as data,
# so a protocol nobody has met is a manifest and no release of AerieOS:
# hooks.document lays its hooks file out, hooks.payload is the paths its
# payload keeps each thing at, hooks.answers the JSON it reads back for a
# refusal, a pass, words for the model and an approval. The named shapes are
# those descriptions under a name (bb-agent-hook DOCUMENTS, PAYLOADS) and
# stay what they are: a manifest written with them is valid for good.
#
# An agent's name is its manifest's `name`, and everything kept for it is
# named from that alone: its sessions (NAME-SPACE, NAME-SPACE~2), its
# launcher, its branches and worktrees, its conversations' folder and what a
# session has been told. Letters and digits only, so the first dash always
# ends it and no two agents' names can run together with a space's; one
# install holds one agent of a name; and the words AerieOS begins its own
# sessions with are no agent's.
PACK_AGENT = re.compile(r"^[a-z][a-z0-9]{1,15}$")
AGENT_RESERVED = ("shell", "ctr", "node", "owner", "aerie")
PACK_AGENT_SHAPES = ("grouped", "flat")
PACK_AGENT_PAYLOADS = ("snake", "camel")
# `start` is a conversation's start, for an agent handed the briefing by its
# hooks (briefing.how hook); the rest are AerieOS's guards.
PACK_AGENT_EVENTS = packformat.AGENT_EVENTS
PACK_AGENT_NEEDS = ("pre", "prompt", "stop")
PACK_AGENT_BRIEFING = ("flag-text", "flag-file", "env-file", "hook", "none")
# When its prompt event is raised: once for each thing a person sends, or
# before every call to its model, where the hooks of a prompt run on the
# first of a turn alone.
PACK_AGENT_PROMPT_FIRES = ("once", "each-call")
# What a payload's paths may name, and a tool's arguments under `args`.
# Each is the format's own (packformat.KEYS).
PACK_AGENT_PATHS = tuple(k for k in packformat.keys_of("agent.hooks.payload") if k != "args")
PACK_AGENT_ARGS = packformat.keys_of("agent.hooks.payload.args")
PACK_AGENT_ANSWERS = packformat.AGENT_ANSWERS
DOTTED = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,40}(\.[A-Za-z_][A-Za-z0-9_]{0,40}){0,5}$")
# A template is JSON an agent reads, so what it may hold is narrow: keys
# that are names, numbers, true and false, and strings that are either one
# placeholder, whole, or a single plain word (command, allow, deny, *). No
# string in one can carry a command line, a path or an address: the one
# command a hooks file runs is AerieOS's own, in {command}'s place.
TEMPLATE_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,40}$")
TEMPLATE_WORD = re.compile(r"^[A-Za-z0-9_.*-]{0,40}$")


def _template(v, holes, what, errors, depth=0, count=None):
    """A template held to its shape, or an error said once: `holes` are the
    placeholders it may carry."""
    count = count if count is not None else [0]
    count[0] += 1
    bad = None
    if depth > 6 or count[0] > 60:
        bad = "is deeper or larger than a hook's answer is"
    elif isinstance(v, bool) or v is None:
        bad = None if isinstance(v, bool) else "holds a null"
    elif isinstance(v, int):
        bad = None if -1 <= v <= 86400 else "holds a number no hook is given"
    elif isinstance(v, str):
        bad = None if v in holes or TEMPLATE_WORD.fullmatch(v) else \
            f"holds {v[:30]!r}: a string is one of {', '.join(holes)}, whole, or one plain word"
    elif isinstance(v, list):
        if len(v) > 8:
            bad = "holds a list of more than 8"
        else:
            return all([_template(x, holes, what, errors, depth + 1, count) for x in v])
    elif isinstance(v, dict):
        if not all(isinstance(k, str) and TEMPLATE_KEY.fullmatch(k) for k in v):
            bad = "has a key that is not a name"
        else:
            return all([_template(x, holes, what, errors, depth + 1, count) for x in v.values()])
    else:
        bad = "holds something that is not JSON's"
    if bad:
        errors.append(f"{what} {bad}")
    return not bad


def _paths(v):
    """One path or a short list of them, or None."""
    if isinstance(v, str):
        v = [v]
    return list(v) if isinstance(v, list) and 1 <= len(v) <= 4 and all(isinstance(x, str) and DOTTED.fullmatch(x) for x in v) else None


def _hooks_data(h, errors):
    """What an adapter says of its own protocol, checked: (document,
    payload, answers), each None where it names a shape or gives none."""
    doc = h.get("document")
    if doc is not None:
        ok = isinstance(doc, dict) and set(doc) <= set(packformat.keys_of("agent.hooks.document"))
        under = doc.get("under") if ok else None
        if not (ok and isinstance(under, list) and 1 <= len(under) <= 4 and all(isinstance(k, str) and TEMPLATE_KEY.fullmatch(k) for k in under)):
            errors.append("agent.hooks.document is an object: under (the keys down to its events), handler, entry, and optionally with, keep and entries")
            doc = None
        else:
            ok = _template(doc.get("handler"), ("{command}", "{seconds}"), "agent.hooks.document.handler", errors) and isinstance(doc.get("handler"), dict)
            if ok and "{command}" not in json.dumps(doc["handler"]):
                errors.append("agent.hooks.document.handler names no {command}: a hook that does not call AerieOS holds nothing")
                ok = False
            ok = _template(doc.get("entry", ["{handler}"]), ("{handler}",), "agent.hooks.document.entry", errors) and ok
            entries = doc.get("entries") if doc.get("entries") is not None else {}
            if not (isinstance(entries, dict) and all(k in PACK_AGENT_EVENTS for k in entries)):
                errors.append(f"agent.hooks.document.entries gives one of AerieOS's events its own entry: {', '.join(PACK_AGENT_EVENTS)}")
                ok = False
            else:
                ok = all([_template(v, ("{handler}",), f"agent.hooks.document.entries.{k}", errors) for k, v in entries.items()]) and ok
            for k, v in [("entry", doc.get("entry", ["{handler}"])), *entries.items()] if ok else []:
                if "{handler}" not in json.dumps(v):
                    errors.append(f"agent.hooks.document.{k} names no {{handler}}: an event with no hook holds nothing")
                    ok = False
            ok = _template(doc.get("with", {}), (), "agent.hooks.document.with", errors) and isinstance(doc.get("with", {}), dict) and ok
            doc = {"under": list(under), "with": dict(doc.get("with") or {}), "keep": doc.get("keep") is True,
                   "handler": doc["handler"], "entry": doc.get("entry", ["{handler}"]), "entries": dict(entries)} if ok else None
    pay = h.get("payload")
    if isinstance(pay, dict):
        args = pay.get("args") if pay.get("args") is not None else {}
        ok = set(pay) <= {*PACK_AGENT_PATHS, "args"} and all(_paths(pay[k]) for k in pay if k != "args") \
            and isinstance(args, dict) and set(args) <= set(PACK_AGENT_ARGS) and all(_paths(v) for v in args.values())
        if not ok or not all(k in pay for k in ("session", "tool", "input")):
            errors.append("agent.hooks.payload as paths names where the session, the tool and its input are (session, tool, input), and optionally "
                          "cwd, prompt, stop_active, transcript, call and args (command, file, pattern): each a dotted path or up to 4 of them")
            pay = None
        else:
            pay = {**{k: _paths(pay[k]) for k in pay if k != "args"}, "args": {k: _paths(v) for k, v in args.items()}}
    else:
        pay = None
    ans = h.get("answers")
    if ans is not None:
        ok = isinstance(ans, dict) and all(k in PACK_AGENT_EVENTS and isinstance(v, dict) and set(v) <= set(PACK_AGENT_ANSWERS) for k, v in ans.items())
        if not ok:
            errors.append(f"agent.hooks.answers gives an event ({', '.join(PACK_AGENT_EVENTS)}) what it is answered: {', '.join(PACK_AGENT_ANSWERS)}")
            ans = None
        else:
            holes = {"refuse": ("{reason}",), "pass": (), "say": ("{text}",), "approve": ()}
            ok = all([_template(t, holes[kind], f"agent.hooks.answers.{ev}.{kind}", errors) and isinstance(t, dict)
                      for ev, kinds in ans.items() for kind, t in kinds.items()])
            if ok and not all((ans.get(ev) or {}).get("refuse") for ev in PACK_AGENT_NEEDS):
                errors.append("agent.hooks.answers says how a refusal is written before a tool, on a prompt and at the stop (pre, prompt and stop each a refuse): "
                              "an agent that cannot be refused cannot take AerieOS's guards")
                ok = False
            ans = {ev: dict(kinds) for ev, kinds in ans.items()} if ok else None
    return doc, pay, ans


PACK_AGENT_FIRST = ("after-dashdash", "flag", "none")
# The pack format that lets an adapter say its launch, and the rest a
# shipped agent's row says (agentwords.py).
LAUNCH_FORMAT = 6
# The name a space's settings switch the skills AerieOS ships by
# (scripts/lib/skillsshipped.py SWITCH), which no pack may take.
SKILLS_SWITCH = "aerie-skills"
# The pack format from which one of AerieOS's own coding agents is a whole
# pack, installed and said as anybody's is.
AGENT_PACK_FORMAT = packformat.AGENT_PACK_FORMAT
FLAG = re.compile(r"^-{1,2}[A-Za-z0-9][A-Za-z0-9-]{0,40}$")
ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{0,40}$")
ARG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._=:,/-]{0,80}$|^-{1,2}[A-Za-z0-9][A-Za-z0-9._=:,/-]{0,80}$")
EVENT_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9._]{0,40}$")
TOOL_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,60}$")


def hooks_checked(h, errors, official=False):
    """An adapter's `hooks` held to its shape: (what bb-agent-hook reads of
    it, its answers or None). One reading for a pack's agent and for one of
    AerieOS's own, whose hooks may also ride its settings or a plugin of
    AerieOS's (`official`: the caller's word, never the manifest's). Where
    its file lives is agentwords.hooks_place_checked's, added by the
    caller."""
    if not isinstance(h, dict):
        errors.append("agent.hooks is an object: file, shape, payload and events (pre, prompt and stop at least): an agent that cannot take AerieOS's guards is not listed")
        h = {}
    shapes = PACK_AGENT_SHAPES + (("settings", "plugin") if official else ())
    # Hooks carried in its settings have no file of their own.
    # {slug} in its name is the product's, found under the name a home has it by.
    if not (official and h.get("shape") == "settings") and not (isinstance(h.get("file"), str) and REL.fullmatch(h["file"].replace("{slug}", "x"))):
        errors.append("agent.hooks.file is its hooks file's path under the account's home, e.g. .foo/hooks/aerie.json")
    document, paths, answers = _hooks_data(h, errors)
    if h.get("document") is None and h.get("shape") not in shapes:
        errors.append(f"agent.hooks.shape is one of {', '.join(PACK_AGENT_SHAPES)}, or agent.hooks.document lays the file out")
    elif h.get("document") is not None and h.get("shape") not in (None, ""):
        errors.append("agent.hooks names a shape or lays its file out as document, not both")
    if not isinstance(h.get("payload"), dict) and h.get("payload") not in PACK_AGENT_PAYLOADS:
        errors.append(f"agent.hooks.payload is one of {', '.join(PACK_AGENT_PAYLOADS)}, or the paths its payload keeps each thing at")
    evs = h.get("events") if isinstance(h.get("events"), dict) else {}
    for k in evs:
        if k not in PACK_AGENT_EVENTS:
            errors.append(f"agent.hooks.events.{k} is not one of AerieOS's: {', '.join(PACK_AGENT_EVENTS)}")
        elif not (isinstance(evs[k], str) and EVENT_NAME.fullmatch(evs[k])):
            errors.append(f"agent.hooks.events.{k} is the agent's own name for that event")
    missing = [k for k in PACK_AGENT_NEEDS if k not in evs]
    if missing:
        errors.append(f"agent.hooks.events names no {', '.join(missing)}: an agent that cannot take AerieOS's guards is not listed")
    tools = h.get("tools") if isinstance(h.get("tools"), dict) else {}
    for k, v in tools.items():
        if k not in packformat.keys_of("agent.hooks.tools") or not (isinstance(v, list) and len(v) <= 8 and all(isinstance(t, str) and TOOL_NAME.fullmatch(t) for t in v)):
            errors.append("agent.hooks.tools maps shell, edit and grep to the agent's own tool names")
    # Its own tools that keep its list of what it is doing (7.6), which a
    # session held while AerieOS is away may still use.
    plan = h.get("plan")
    if plan is not None and not (isinstance(plan, list) and len(plan) <= 8 and all(isinstance(t, str) and TOOL_NAME.fullmatch(t) for t in plan)):
        errors.append("agent.hooks.plan lists up to 8 of the agent's own tool names that keep its list of what it is doing")
        plan = None
    fires = h.get("prompt_fires", "once")
    if fires not in PACK_AGENT_PROMPT_FIRES:
        errors.append(f"agent.hooks.prompt_fires is one of {', '.join(PACK_AGENT_PROMPT_FIRES)}")
    elif fires == "each-call" and not answers:
        errors.append("agent.hooks.prompt_fires each-call is for an agent answered from hooks.answers")
    out = {"file": str(h.get("file") or ""), "shape": h.get("shape") or "", "payload": paths or h.get("payload"),
           "events": {k: v for k, v in evs.items() if k in PACK_AGENT_EVENTS},
           "tools": {k: list(v) for k, v in tools.items() if k in packformat.keys_of("agent.hooks.tools") and isinstance(v, list)}}
    if document:
        out["document"] = document
    if answers:
        out["answers"] = answers
    if fires == "each-call":
        out["prompt_fires"] = fires
    if plan:
        out["plan"] = list(plan)
    away = h.get("background")
    if away is not None:
        ok = away == "always" or (isinstance(away, dict) and set(away) in ({"arg"}, {"arg", "is"}, {"arg", "most"})
                                  and isinstance(away.get("arg"), str) and bool(TEMPLATE_KEY.fullmatch(away["arg"]))
                                  and ("is" not in away or (isinstance(away["is"], str) and bool(TEMPLATE_WORD.fullmatch(away["is"])) and away["is"] != ""))
                                  and ("most" not in away or (isinstance(away["most"], int) and not isinstance(away["most"], bool) and 0 <= away["most"] <= 600000)))
        if ok:
            out["background"] = away if away == "always" else dict(away)
        else:
            errors.append("agent.hooks.background says how its shell tool runs a command in the background: always, or the argument that does "
                          '({"arg": NAME} for one set to true, with is for a word or most for a number at or under it)')
    return out, answers


# Folders of the account's home many programs share: an agent's own folder is
# the first one under these, never one of them.
_SHARED_DIRS = (".config", ".local", ".cache", "share", "state")
# ...and ones that are another program's whatever a pack says: a person's
# keys, their sign-ins elsewhere, AerieOS's own.
_NEVER_OWN = (".ssh", ".gnupg", ".aws", ".kube", ".docker", ".git", ".pki", ".mozilla", ".password-store", ".aerie", ".bb")


def _own_folder(path):
    """The agent's own folder a path under the account's home is in: up to
    the first part that is not a folder programs share (.codex of
    .codex/sessions, .config/opencode of .config/opencode/x), or "" for a
    path that names no such folder or one that is never an agent's."""
    parts = [x for x in str(path or "").split("/") if x]
    for i, part in enumerate(parts):
        if part in _SHARED_DIRS:
            continue
        if part in _NEVER_OWN or (i == 0 and not part.startswith(".")):
            return ""
        return "/".join(parts[:i + 1])
    return ""


def _own_folder_errors(out):
    """What a checked agent names outside its own folders, a sentence each."""
    hooks, launch, signin = out.get("hooks") or {}, out.get("launch") or {}, out.get("signin") or {}
    flow, plugins = signin.get("flow") or {}, out.get("plugins") or {}
    folders = [("agent.hooks.home", hooks.get("home")), ("agent.transcripts.dir", (out.get("transcripts") or {}).get("dir"))]
    own, errors = set(), []
    for name, v in folders:
        if v:
            if _own_folder(v):
                own.add(_own_folder(v))
            else:
                errors.append(f"{name} ({v}) is the agent's own folder under the account's home, e.g. .foo or .config/foo: "
                              "not a folder programs share, and never a person's keys or another program's")
    # An agent with no home of its own says its folder by where its hooks
    # file is: the folder that file is inside.
    hf = hooks.get("file") if not hooks.get("home") else ""
    if isinstance(hf, str) and _own_folder(hf) and hf.startswith(_own_folder(hf) + "/"):
        own.add(_own_folder(hf))
    files = [("agent.allow.file", (out.get("allow") or {}).get("file")), ("agent.signin.file", signin.get("file")),
             ("agent.signin.flow.kept", flow.get("kept")), *(("agent.signin.also", p) for p in signin.get("also") or []),
             *(("agent.signin.present", p) for p in signin.get("present") or []), ("agent.mcp.file", (out.get("mcp") or {}).get("file")),
             ("agent.plugins.installed", plugins.get("installed")), ("agent.plugins.enabled.file", (plugins.get("enabled") or {}).get("file")),
             ("agent.launch.view.own", (launch.get("view") or {}).get("own")), ("agent.launch.hook_trust.home", (launch.get("hook_trust") or {}).get("home"))]
    if not hooks.get("home"):
        files.append(("agent.hooks.file", hooks.get("file")))
    # Where it reads agent skills: inside its own folder, or the one folder
    # agents share for them.
    sk = (out.get("skills") or {}).get("dir")
    if sk and sk != agentwords.SKILLS_SHARED:
        files.append(("agent.skills.dir", sk))
    for name, v in files:
        if not v or not isinstance(v, str):
            continue
        inside = any(v.startswith(o + "/") or (name.endswith((".own", ".home")) and v == o) for o in own)
        # ...or the one file a program keeps beside its folder, named for it
        # (.foo.json beside .foo).
        beside = any("/" not in o and v in (o + ".json", o + ".toml") for o in own)
        if not (inside or beside):
            errors.append(f"{name} ({v}) is outside the agent's own folder under the account's home"
                          + (f" ({', '.join(sorted(own))})" if own else ": its hooks.home or its transcripts.dir says which that is")
                          + ": an agent names files of its own and nobody else's")
    return errors


def _pack_agent(name, a, errors, newer=False, official=False):
    """The adapter of a coding agent a pack brings, checked and cut down to
    what bb-tty and bb-agent-hook read, or None: one reading for every
    agent. `official` is the caller's word for an entry of AerieOS's own
    tier, which may say the few words that reach AerieOS's own scripts."""
    if not isinstance(a, dict):
        errors.append("agent is an object: name, product, command, briefing, hooks, signin, transcripts")
        return None
    bad = len(errors)
    if not PACK_AGENT.fullmatch(name):
        errors.append("a pack that brings a coding agent is named 2 to 16 of a-z and 0-9, starting with a letter: its sessions are named after it")
    elif name in AGENT_RESERVED:
        errors.append(f"{name} is AerieOS's own word in a session's name; a coding agent takes another")
    elif not official and name == agents.UNNAMED:
        # The agent a record that names none is read as (agent-words.json):
        # a pack of anybody's under that name would be handed those records.
        errors.append(f"{name} is the coding agent a record that names none is read as, an entry of the catalog's own; a pack's agent takes a name of its own")
    out = {}
    for k, cap in (("name", 30), ("product", 60), ("provider", 60)):
        v = a.get(k, "")
        if not isinstance(v, str) or len(v) > cap or (k != "provider" and not v.strip()):
            errors.append(f"agent.{k} is a short string" + ("" if k == "provider" else ", required"))
        out[k] = str(v or "").strip()[:cap]
    cmd = a.get("command")
    if not (isinstance(cmd, str) and re.fullmatch(r"[a-z][a-z0-9._-]{0,39}", cmd)):
        errors.append("agent.command is the program's name, which the pack's layout.bin puts on PATH")
    out["command"] = str(cmd or "")
    # How it is launched, in the words a shipped agent's row says its own
    # (agent.launch, pack format 6: agentwords.py): a manifest says that,
    # or the older words beside it (env, briefing, model_flag, respawn,
    # first_prompt), which are read as the launch words they are.
    launch = a.get("launch")
    if launch is not None:
        older = [k for k in ("env", "briefing", "respawn", "first_prompt", "model_flag") if a.get(k) is not None]
        if older:
            errors.append(f"agent.launch says how it is launched, and {', '.join(older)} beside it {'is' if len(older) == 1 else 'are'} "
                          "the older way of saying the same: a manifest says one")
        lb = launch.get("briefing") if isinstance(launch, dict) and isinstance(launch.get("briefing"), dict) else {}
        b = {"how": lb.get("how") if lb.get("how") in agentwords.BRIEFING else "none"}
    else:
        b = a.get("briefing") if isinstance(a.get("briefing"), dict) else {"how": a.get("briefing") or "none"}
    how = b.get("how")
    if launch is None and how not in PACK_AGENT_BRIEFING:
        errors.append(f"agent.briefing.how is one of {', '.join(PACK_AGENT_BRIEFING)}")
    out["briefing"] = {"how": how}
    if launch is not None:
        pass
    elif how in ("flag-text", "flag-file"):
        if not (isinstance(b.get("flag"), str) and FLAG.fullmatch(b["flag"])):
            errors.append(f"agent.briefing.flag is the option {how} hands the briefing with, e.g. --rules")
        out["briefing"]["flag"] = str(b.get("flag") or "")
    elif how == "env-file":
        if not (isinstance(b.get("env"), str) and packformat.env_name_ok(b["env"])):
            errors.append("agent.briefing.env is the variable that names the briefing's file")
        out["briefing"]["env"] = str(b.get("env") or "")
    h = a.get("hooks") if isinstance(a.get("hooks"), dict) else {}
    out["hooks"], answers = hooks_checked(a.get("hooks"), errors, official=official)
    # What only an answer can do is asked of an adapter that says the answer.
    if how == "hook" and not any((answers or {}).get(ev, {}).get("say") for ev in ("start", "prompt")):
        errors.append("agent.briefing.how hook needs hooks.answers to say how words reach the model at a start or on a prompt (a say)")
    env = a.get("env") if a.get("env") is not None else {}
    if not (isinstance(env, dict) and len(env) <= 8 and all(isinstance(k, str) and ENV_NAME.fullmatch(k) and isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9._:,-]{0,80}", v)
                                                          for k, v in env.items())):
        errors.append("agent.env maps up to 8 NAME to plain words (an updater off, a telemetry switch), never a path or a secret")
        env = {}
    if not all(packformat.env_name_ok(k) for k in env):
        errors.append(f"agent.env sets variables of the agent's own, each {packformat.ENV_SAID}")
    out["env"] = dict(env)
    si = a.get("signin") if isinstance(a.get("signin"), dict) else {}
    for k, v in (("respawn", a.get("respawn")), ("signin.login", si.get("login"))):
        v = v if v is not None else []
        if not (isinstance(v, list) and len(v) <= 6 and all(isinstance(x, str) and ARG.fullmatch(x) for x in v)):
            errors.append(f"agent.{k} lists up to 6 plain words")
            v = []
        out[k.split(".")[-1]] = list(v)
    if out["login"] and out["login"][0] != out["command"]:
        errors.append("agent.signin.login runs the agent's own command, e.g. [\"foo\", \"login\"]")
    fp = a.get("first_prompt") if isinstance(a.get("first_prompt"), dict) else {"how": a.get("first_prompt") or "none"}
    if fp.get("how") not in PACK_AGENT_FIRST:
        errors.append(f"agent.first_prompt.how is one of {', '.join(PACK_AGENT_FIRST)}")
    out["first_prompt"] = {"how": fp.get("how")}
    if fp.get("how") == "flag":
        if not (isinstance(fp.get("flag"), str) and FLAG.fullmatch(fp["flag"])):
            errors.append("agent.first_prompt.flag is the option a first prompt goes after, e.g. -i")
        out["first_prompt"]["flag"] = str(fp.get("flag") or "")
    sf, se = si.get("file", ""), si.get("env", "")
    if sf and not (isinstance(sf, str) and REL.fullmatch(sf)):
        errors.append("agent.signin.file is where its sign-in is kept, under the account's home")
    if se and not (isinstance(se, str) and packformat.env_name_ok(se)):
        errors.append("agent.signin.env is a variable whose presence signs it in (an API key)")
    out["signin"] = {"file": str(sf or ""), "env": str(se or "")}
    if si.get("flow") is not None:
        before = len(errors)
        flow = _signin_flow(si["flow"], out, errors)
        # ...and one that carries a key this build does not know is left
        # out whole too: half a flow read (a sign-out that forgets keys
        # read as one that removes the file) is worse than none.
        if flow and newer and isinstance(si["flow"], dict) and set(si["flow"]) - FLOW_KEYS:
            flow = None
        if flow:
            out["signin"]["flow"] = flow
            # ...and any other file the program keeps the same sign-in in:
            # beside the flow and not in it, since a release from before
            # the word leaves out a flow it cannot read whole.
            also = si.get("also") if si.get("also") is not None else []
            if not (isinstance(also, list) and len(also) <= 4 and all(isinstance(p, str) and REL.fullmatch(p) and p != flow["kept"] for p in also)):
                errors.append("agent.signin.also lists up to 4 other files its program keeps the same sign-in in, under the account's home, beside its flow's kept")
            elif also:
                out["signin"]["also"] = list(also)
            # ...and the files its program wants standing before it reads
            # that sign-in at all (8.14): beside the flow for the same
            # reason, each made empty, the account's own, before the program
            # is asked whether it is signed in, signed in or run.
            present = si.get("present") if si.get("present") is not None else []
            if not (isinstance(present, list) and len(present) <= 4
                    and all(isinstance(p, str) and REL.fullmatch(p) and p != flow["kept"] and p not in (also if isinstance(also, list) else []) for p in present)):
                errors.append("agent.signin.present lists up to 4 files its program wants standing before it reads its sign-in, under the account's home, "
                              "none of them its flow's kept or one of signin.also")
            elif present:
                out["signin"]["present"] = list(present)
        elif newer:
            # Written for a later second number of the framework than this
            # build reads: a flow said in a way it does not
            # know is left out, and the agent signs in in its terminal;
            # the manifest is not refused for it.
            del errors[before:]
    _agent_allow(a, out, errors)
    # Its hook answers for the lines that need no asking: in its own word
    # (an approve), or as a flat-shaped agent's hook answers before a tool,
    # with a decision, which says yes as it says no.
    if (out.get("allow") or {}).get("how") == "hook" and not ((answers or {}).get("pre") or {}).get("approve") \
            and not (out["hooks"].get("shape") == "flat" and not answers):
        errors.append("agent.allow.how hook needs hooks.answers.pre to say how a tool is approved (an approve), or the flat shape, whose decision says it")
    tr = a.get("transcripts") if isinstance(a.get("transcripts"), dict) else {}
    td, tf = tr.get("dir", ""), tr.get("file", "")
    if td and not (isinstance(td, str) and REL.fullmatch(td)):
        errors.append("agent.transcripts.dir is the folder its conversations are kept in, under the account's home")
    if tf and not (isinstance(tf, str) and re.fullmatch(r"[A-Za-z0-9._/{}-]{1,120}", tf) and "{session}" in tf and ".." not in tf):
        errors.append("agent.transcripts.file is a conversation's file under that folder, with {session} for its id")
    sk = tr.get("session_key", "") or ""
    if sk and not (isinstance(sk, str) and re.fullmatch(r"[a-z_A-Z]{1,40}", sk)):
        errors.append("agent.transcripts.session_key is the payload's field the session's id is in")
    out["transcripts"] = {"dir": str(td or ""), "file": str(tf or ""), "session_key": str(sk)}
    models = a.get("models") if a.get("models") is not None else []
    if not (isinstance(models, list) and len(models) <= 24 and all(isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9._:/-]{1,60}", x) for x in models)):
        errors.append("agent.models lists up to 24 model names Start offers")
        models = []
    out["models"] = list(models)
    if models and launch is None and not (isinstance(a.get("model_flag"), str) and FLAG.fullmatch(a["model_flag"])):
        errors.append("agent.model_flag is the option a model is picked with, e.g. --model")
    out["model_flag"] = str(a.get("model_flag") or "") if models and launch is None else ""
    # What pack format 6 lets an adapter say, each held by agentwords.py:
    # its launch, what stands beside it, and where its hooks file lives.
    more = agentwords.beside_checked(a, errors, official=official)
    if more:
        out.update(more)
    place = agentwords.hooks_place_checked(h, errors, official=official)
    if place:
        out["hooks"].update(place)
    if launch is not None:
        got = agentwords.launch_checked(launch, out["command"], errors, official=official, model_from=out.get("model_from") or "list")
        if got is not None:
            out["launch"] = got
            if models and out.get("model_from", "list") == "list" and not got.get("model_args"):
                errors.append('agent.launch.model_args is the words a model is picked with, {model} where it goes: ["--model", "{model}"]')
            # A folder a view keeps for the agent is one of the agent's
            # own: under the folder its hooks or its conversations are in,
            # never another program's.
            own = (got.get("view") or {}).get("own")
            mine = {str(x).split("/")[0] for x in (out["transcripts"]["dir"], out["hooks"].get("home")) if x}
            if own and own.split("/")[0] not in mine:
                errors.append("agent.launch.view.own is inside the agent's own folder under the account's home: the one its hooks.home or its transcripts.dir is in")
    # A path read under the agent's own home (hooks.home) is written from
    # that folder, not from the account's home: one that names the folder
    # again would be looked for at ~/.foo/.foo/..., where nothing is, and
    # every start would be refused as not signed in with no word of why.
    own_home = str(out["hooks"].get("home") or "").strip("/")
    if own_home:
        la, lg = out.get("launch") or {}, out["hooks"].get("log") or {}
        st = ((la.get("resume") or {}).get("store") or {}) if isinstance(la.get("resume"), dict) else {}
        under = [("agent.hooks.file", out["hooks"].get("file")), ("agent.hooks.log.else", lg.get("else")), ("agent.hooks.log.under", lg.get("under")),
                 ("agent.launch.signed_in.file", (la.get("signed_in") or {}).get("file")), ("agent.launch.trust.file", (la.get("trust") or {}).get("file"))]
        under += [(f"agent.launch.resume.store.{k}", st.get(k)) for k in ("at", "find", "put")]
        for name, v in under:
            if isinstance(v, str) and (v == own_home or v.startswith(own_home + "/")):
                errors.append(f"{name} is read under the agent's own home ({own_home}) already: write it from that folder, without {own_home}/ in front")
    # Every path a manifest names under the account's home is inside the
    # agent's own folder there: the one its hooks or its conversations are
    # in. A pack that named .ssh/config as its rules file, .bashrc as its
    # hooks, or a key as the file its sign-out removes passed every check,
    # and the file was written whole at each start.
    errors.extend(_own_folder_errors(out))
    return out if len(errors) == bad else None


# A sign-in's flow as its pack describes it, so the page signs
# an account in to a pack's agent as it does to a shipped one: the words a
# screen shows are plain ones, the link is named by how it starts, and what
# is typed back is a key or a short word. No pattern comes from a manifest.
FLOW_WORDS = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .,:;'()/&-]{1,79}$")
FLOW_URL = re.compile(r"^https://[a-z0-9][a-z0-9-]{0,62}(?:\.[a-z0-9][a-z0-9-]{0,62}){1,6}(?:/[A-Za-z0-9._~/-]{0,120})?$")
FLOW_SEND = re.compile(r"^[A-Za-z0-9]{0,8}$")
# Every key of a flow this build reads: the format's (packformat.KEYS).
FLOW_KEYS = frozenset(packformat.keys_of("agent.signin.flow"))


def _signin_flow(f, out, errors):
    """A pack agent's sign-in flow checked and cut down to what the node's
    driver reads (scripts/lib/login-flow.py), or None: `url` is how the link
    it prints starts; `prompt` the words it waits at for the code the
    provider's page hands back, or `code_after` the words a one-time code
    follows, for one typed on the provider's page; `refused` the words it
    shows when it does not take a code; `answers` what it asks
    before the link, each the words it shows and what is typed (Enter
    follows); `kept` the file under the account's home whose arrival says
    it is signed in, which is sealed where a node seals sign-ins and removed
    on a sign-out unless `logout` names its own command."""
    if not isinstance(f, dict):
        errors.append("agent.signin.flow is an object: url, prompt or code_after, answers, kept")
        return None
    bad = len(errors)
    if not out.get("login"):
        errors.append("agent.signin.flow is run by agent.signin.login, the command that starts its sign-in")
    # How its link starts, or the few ways it may (a program that signs in
    # at one of several hosts): each https and its host.
    url = f.get("url")
    urls = url if isinstance(url, list) else [url]
    if not (1 <= len(urls) <= 4 and all(isinstance(u, str) and FLOW_URL.fullmatch(u) for u in urls)):
        errors.append("agent.signin.flow.url is how the link it prints starts: https and its host, e.g. https://auth.example.com/, or up to 4 of them")
    # How the flow ends: by the kept file's arrival, for a program that stays
    # up once signed in (its first-run screens are the person's own), or by
    # the program ending itself, signed in when it says so by its exit.
    ends = f.get("ends", "kept")
    if ends not in ("kept", "exit"):
        errors.append("agent.signin.flow.ends is kept (the kept file's arrival ends it) or exit (the program ends itself once signed in)")
    words = {}
    for k in ("prompt", "code_after", "refused"):
        v = f.get(k, "")
        if v and not (isinstance(v, str) and FLOW_WORDS.fullmatch(v)):
            errors.append(f"agent.signin.flow.{k} is the plain words its screen shows there, 2 to 80 of them")
            v = ""
        words[k] = str(v or "")
    if bool(words["prompt"]) == bool(words["code_after"]):
        errors.append("agent.signin.flow names prompt (where a code is pasted back) or code_after (a code typed on the provider's page), one of them")
    answers = f.get("answers") if f.get("answers") is not None else []
    if not (isinstance(answers, list) and len(answers) <= 4 and all(
            isinstance(a, dict) and isinstance(a.get("when"), str) and FLOW_WORDS.fullmatch(a["when"])
            and isinstance(a.get("send", ""), str) and FLOW_SEND.fullmatch(a.get("send", "")) for a in answers)):
        errors.append("agent.signin.flow.answers lists up to 4 of {when, send}: the words a screen shows and the key or short word typed there, Enter after it")
        answers = []
    kept = f.get("kept")
    if not (isinstance(kept, str) and REL.fullmatch(kept)):
        errors.append("agent.signin.flow.kept is the file its sign-in is kept in, under the account's home")
        kept = ""
    logout = f.get("logout") if f.get("logout") is not None else []
    if not (isinstance(logout, list) and len(logout) <= 6 and all(isinstance(x, str) and ARG.fullmatch(x) for x in logout)) \
            or (logout and logout[0] != out.get("command")):
        errors.append("agent.signin.flow.logout runs the agent's own command, e.g. [\"foo\", \"logout\"]; left out, a sign-out removes the kept file")
        logout = []
    who, forget = _flow_who(f.get("who"), errors), _flow_forget(f.get("forget"), errors)
    if forget and logout:
        errors.append("agent.signin.flow names logout (its own sign-out command) or forget (the keys a sign-out takes out of a file), not both")
    if len(errors) != bad:
        return None
    return {"url": url, "prompt": words["prompt"], "code_after": words["code_after"], "refused": words["refused"],
            "answers": [{"when": a["when"], "send": a.get("send", "")} for a in answers], "kept": kept, "logout": list(logout),
            **({"ends": "exit"} if ends == "exit" else {}), **({"who": who} if who else {}), **({"forget": forget} if forget else {})}


# One step on the way to a value in a JSON file: a key's name, as written.
FLOW_KEY = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.:/@-]{0,79}$")


def _flow_path(v):
    return isinstance(v, list) and 1 <= len(v) <= 6 and all(isinstance(x, str) and FLOW_KEY.fullmatch(x) for x in v)


def _flow_who(w, errors):
    """Who is signed in, read from a file the agent keeps (framework 2.2):
    `file` under the account's home (the kept file when left out), `email`
    and `plan` each the keys to follow to the value, a token on the way
    opened to what it says of its holder; `key` the keys to an API key, and
    `key_named` what the account is called then; `named`, what it is called
    when the file names nobody. Left out, the address a token in the kept
    file names, else its provider's account."""
    if w is None:
        return None
    if not isinstance(w, dict):
        errors.append("agent.signin.flow.who is an object: file, email, plan, key, key_named, named")
        return None
    out = {}
    if w.get("file"):
        if not (isinstance(w["file"], str) and REL.fullmatch(w["file"])):
            errors.append("agent.signin.flow.who.file is the file that says who is signed in, under the account's home")
        else:
            out["file"] = w["file"]
    for k in ("email", "plan", "key"):
        if w.get(k) is not None:
            if not _flow_path(w[k]):
                errors.append(f"agent.signin.flow.who.{k} lists the keys to follow to it in that file, up to 6, e.g. [\"account\", \"email\"]")
            else:
                out[k] = list(w[k])
    for k in ("named", "key_named"):
        if w.get(k):
            if not (isinstance(w[k], str) and FLOW_WORDS.fullmatch(w[k])):
                errors.append(f"agent.signin.flow.who.{k} is plain words for the account, e.g. an Example account")
            else:
                out[k] = w[k]
    if out.get("key_named") and not out.get("key"):
        errors.append("agent.signin.flow.who.key_named says what an API key's account is called, so who.key says where the key is")
    return out or None


def _flow_forget(g, errors):
    """A sign-out that takes keys out of a JSON file and leaves the rest
    (framework 2.2), for a program with no sign-out command whose sign-in
    is kept in a file of its settings: `file` under the home (the kept file
    when left out), `keys` the top-level keys forgotten, `like` a word, any
    key that carries it forgotten too."""
    if g is None:
        return None
    keys = g.get("keys") if isinstance(g, dict) and g.get("keys") is not None else []
    like = g.get("like", "") if isinstance(g, dict) else ""
    if not (isinstance(g, dict) and isinstance(keys, list) and len(keys) <= 8 and all(isinstance(k, str) and FLOW_KEY.fullmatch(k) for k in keys)
            and isinstance(like, str) and re.fullmatch(r"[a-z]{3,20}|", like) and (keys or like)
            and (not g.get("file") or (isinstance(g["file"], str) and REL.fullmatch(g["file"])))):
        errors.append("agent.signin.flow.forget is {keys, like, file}: up to 8 top-level keys a sign-out takes out of the kept file (or the file named), and a word any forgotten key carries")
        return None
    return {"keys": list(keys), **({"like": like} if like else {}), **({"file": g["file"]} if g.get("file") else {})}


def _agent_uses(a):
    """What a cleaned adapter uses that a second number of the framework
    brought, each (version, what it is)."""
    # How its shell tool runs a command in the background (7.6).
    h = (a or {}).get("hooks") or {}
    out = [((7, 6), f"agent.hooks.{k}") for k in ("background", "plan") if h.get(k) is not None] \
        + [((7, 6), f"agent.{k}") for k in ("title", "pasted") if (a or {}).get(k) is not None]
    # A log written one row a step (7.7), and resume words that name the
    # session's tree (7.8).
    if (a or {}).get("log") == "steps":
        out.append(((7, 7), "agent.log steps"))
    if any("{tree}" in str(w) for w in (((a or {}).get("launch") or {}).get("resume") or {}).get("args") or []):
        out.append(((7, 8), "{tree} in agent.launch.resume.args"))
    # ...and a conversation that goes on only in the tree it was recorded in (7.9).
    if (((a or {}).get("launch") or {}).get("resume") or {}).get("same_tree"):
        out.append(((7, 9), "agent.launch.resume.same_tree"))
    if (a or {}).get("skills") is not None:
        out.append(((7, 11), "agent.skills"))
    # A setting that lets it past its own tree, and the other files its
    # sign-in is kept in (8.12).
    if (a or {}).get("elsewhere"):
        out.append(((8, 12), "agent.elsewhere"))
    # The marks its title starts with while it waits for an answer (8.13).
    if (a or {}).get("asking"):
        out.append(((8, 13), "agent.asking"))
    if ((a or {}).get("signin") or {}).get("also"):
        out.append(((8, 12), "agent.signin.also"))
    # The files its program wants standing before it reads its sign-in (8.14).
    if ((a or {}).get("signin") or {}).get("present"):
        out.append(((8, 14), "agent.signin.present"))
    flow = ((a or {}).get("signin") or {}).get("flow")
    if not flow:
        return out
    out.append(((2, 1), "its agent's signin.flow"))
    if flow.get("ends") == "exit":
        out.append(((2, 2), "signin.flow.ends"))
    if isinstance(flow.get("url"), list):
        out.append(((2, 2), "signin.flow.url as a list"))
    if flow.get("who"):
        out.append(((2, 2), "signin.flow.who"))
    if flow.get("forget"):
        out.append(((2, 2), "signin.flow.forget"))
    return out


def _agent_format(a):
    """The pack format a cleaned adapter needs: 6 when it says its launch
    in the words a shipped agent's row does, 2 when it describes its own
    protocol or uses what came with that, else 1."""
    h = a.get("hooks") or {}
    two = h.get("document") or isinstance(h.get("payload"), dict) or h.get("answers") or h.get("prompt_fires") \
        or "start" in (h.get("events") or {}) or (a.get("briefing") or {}).get("how") == "hook" or (a.get("allow") or {}).get("how") == "hook"
    # ...and 6 when it says how it is launched, or anything else that
    # number brought (agentwords.says_more).
    # ...and 7 when it says what a session's view keeps for it.
    if (a.get("launch") or {}).get("view"):
        return AGENT_PACK_FORMAT
    return LAUNCH_FORMAT if agentwords.says_more(a) else 2 if two else 1


def _config(c, errors, depth=0):
    """The config block checked: a list of fields, each {name, label, kind,
    help, required, env, choices (choice), fields (list)}; [] with the
    errors said."""
    if not isinstance(c, list) or len(c) > 24:
        errors.append("config is a list of up to 24 fields, each {name, label, kind, help, required}")
        return []
    out, seen = [], set()
    for f in c:
        if not isinstance(f, dict):
            errors.append("a config field is an object")
            continue
        name, kind = str(f.get("name") or ""), str(f.get("kind") or "text")
        if not CONFIG_NAME.fullmatch(name) or name in seen:
            errors.append(f"config field {name or '(unnamed)'}: name is 1 to 40 of a-z, 0-9, - and _, starting with a letter, and once")
            continue
        seen.add(name)
        if kind not in CONFIG_KINDS or (kind in ("list", "projects") and depth):
            errors.append(f"config field {name}: kind is one of {', '.join(CONFIG_KINDS)}" + (" (not inside a list)" if depth else ""))
            continue
        field = {"name": name, "kind": kind, "label": str(f.get("label") or name)[:60], "help": str(f.get("help") or "")[:200],
                 "required": f.get("required") is True}
        # Whose the value is: the node's (one for everybody
        # there), or each person's own on that node, kept under their key.
        scope = str(f.get("scope") or "node")
        if scope not in ("node", "person") or (depth and scope != "node"):
            errors.append(f"config field {name}: scope is node or person" + (" (a list's rows are the list's)" if depth else ""))
            continue
        if scope == "person":
            field["scope"] = "person"
        env = str(f.get("env") or "")
        if env and not packformat.env_name_ok(env):
            errors.append(f"config field {name}: env is a NAME a verb reads it as")
        elif env:
            field["env"] = env
        if kind == "choice":
            ch = f.get("choices")
            if not isinstance(ch, list) or not ch or not all(isinstance(x, dict) and str(x.get("value") or "") for x in ch):
                errors.append(f"config field {name}: choices lists {{value, label}}")
                continue
            field["choices"] = [{"value": str(x["value"])[:60], "label": str(x.get("label") or x["value"])[:60]} for x in ch[:24]]
        if kind == "list":
            sub_errors = []
            field["fields"] = _config(f.get("fields"), sub_errors, depth + 1)
            if sub_errors or not field["fields"]:
                errors.append(f"config field {name}: a list names the fields of each row: " + "; ".join(sub_errors or ["none"]))
                continue
        out.append(field)
    return out


def validate(m, shipped=(), official=False):
    """A manifest checked and cut down to what AerieOS reads: (clean,
    errors). Nothing in it is run here; the errors say what to fix. An
    official pack (tier official) may carry a shipped
    toolchain's recipe or an agent's adapter in place of install steps and
    verbs, and may take a shipped name, being the shipped thing itself.

    Whether a manifest is one AerieOS ships is the caller's to say
    (`official`), never the manifest's: what official unlocks (a shipped
    name, shipped, service, an agent's table row, a layout under root:) is
    the shipped packs' alone, and a manifest that could award itself the
    tier would take all of it. The callers that say it are the ones that hold a
    shipped table's own manifest (services.rows, tools/packs-export.py) or
    a pin the signed index names official (fetch's `official`, for a
    shipped agent's newer recipe; catalogrows.refresh). A pack a person
    adds, by address, pasted, uploaded or from the catalog's Install, is
    never one, and tier official on it is refused."""
    errors = []
    if not isinstance(m, dict):
        return None, [f"{MANIFEST} is a JSON object"]
    # The format it needs, said before anything else is read: a
    # manifest of a format this build has not met is not judged by rules
    # written before it, so it is refused in one sentence, never a list.
    fmt = packformat.of(m)
    if fmt is None:
        return None, ["format is the pack format the manifest needs, a whole number from 1 (left out, it is 1)"]
    if fmt > packformat.FORMAT:
        return None, [f"{str(m.get('name') or 'this pack')} {packformat.too_new(fmt)}"]
    tier = str(m.get("tier") or "url")
    if tier not in TIERS:
        errors.append(f"tier is one of {', '.join(TIERS)}")
    elif tier == "official" and not official:
        errors.append("tier official is said by AerieOS of the packs it ships, never by a manifest of itself: a pack leaves tier out")
    # Official is both: the caller's word, and the manifest written as one.
    official = bool(official) and tier == "official"
    name = str(m.get("name") or "")
    # A shipped toolchain's name may carry a colon (android:emulator), the
    # store's own family form; a person's pack never does.
    if not (NAME_OFFICIAL if official else NAME).fullmatch(name):
        errors.append("name is 2 to 40 of a-z, 0-9 and -, starting with a letter")
    elif name in shipped and not official:
        errors.append(f"{name} is a toolchain AerieOS ships; a pack takes a name of its own")
    elif name in AERIE_TOOL_WORDS and not official:
        errors.append(f"{name} is one of aerie tool's own words; a pack takes a name of its own")
    elif name == SKILLS_SWITCH:
        errors.append(f"{name} is the name a space switches AerieOS's own skills by; a pack takes a name of its own")
    out: dict = {"name": name, "tier": tier, "format": fmt,
           "label": str(m.get("label") or name)[:80],
           "about": str(m.get("about") or "")[:400]}
    # What it says at its top that this build does not read, for whoever is
    # looking at it before adding it: passed over, and said.
    if packformat.unread(m):
        out["unread"] = packformat.unread(m)[:12]
    # ...and what it says that is marked as going, with what replaces each:
    # read as ever, and said.
    if packformat.deprecated(m):
        out["going"] = [{"key": k, "instead": said} for k, said in packformat.deprecated(m)[:12]]
    if official and isinstance(m.get("shipped"), dict):
        out["shipped"] = m["shipped"]
        # What its recipe says of its downloads (a pin, declared downloads,
        # the keys it carries, steps that keep the network) is the format's
        # as a pack's is: held to its shape, and to the number it says.
        src = m["shipped"].get("source")
        if isinstance(src, dict) and packformat.source_refused(src):
            errors.append(f"shipped.source: {packformat.source_refused(src)}")
        if packformat.source_format(src) > fmt:
            errors.append(f'what shipped.source says of its downloads is pack format {packformat.source_format(src)}\'s: '
                          f'the manifest says "format": {packformat.source_format(src)}')
    elif m.get("shipped") is not None:
        errors.append("shipped (a toolchain's recipe) is an official pack's alone")
    if m.get("agent") is not None:
        raw = m["agent"] if isinstance(m["agent"], dict) else {}
        if official and (fmt < AGENT_PACK_FORMAT or any(raw.get(k) is not None for k in ("install", "update_job"))):
            # One of AerieOS's own agents as an earlier release was handed
            # it, with a recipe and jobs of its own: no pack, so it is not
            # judged by a pack's rules, and is refused in the one sentence.
            return None, [f"{name or 'this entry'} is one of AerieOS's own coding agents as an earlier release read it, with install jobs of its own: "
                          f"this AerieOS installs every coding agent as a pack, from pack format {AGENT_PACK_FORMAT}"]
        else:
            a = _pack_agent(name, m["agent"], errors, newer=(packformat.framework_of(m) or (0, 0))[1] > packformat.MINOR, official=official)
            if a:
                out["pack_agent"] = a
                # What it uses says the format it needs, and the manifest
                # says that number: an install that reads only an earlier
                # one then knows the entry is past it without fetching it.
                needs = _agent_format(a)
                if needs > fmt:
                    errors.append(f"what its agent says of {'what a view keeps for it' if needs == AGENT_PACK_FORMAT else 'how it is launched' if needs == LAUNCH_FORMAT else 'its own hooks'} is pack format {needs}'s: "
                                  f"the manifest says \"format\": {needs}")
    # A deployed thing: the model router, deployed and configured
    # from its card; an official pack's alone, like an agent's adapter.
    if m.get("service") is not None:
        sv = m["service"] if isinstance(m["service"], dict) else {}
        if not official:
            errors.append("service (a deployed thing of AerieOS's) is an official pack's alone")
        elif str(sv.get("kind") or "") not in SERVICES:
            errors.append(f"service.kind is one of {', '.join(SERVICES)}")
        else:
            out["service"] = {"kind": str(sv["kind"])}
    # The images a deployed thing runs, each by its tag and its digest
    # (pack format 5): its entry's own, as a pack's downloads are.
    if m.get("images") is not None:
        refs, bad = packformat.images_checked(m["images"])
        if "service" not in out:
            errors.append("images (what a deployed thing of AerieOS's runs) is an official service pack's alone")
        elif bad:
            errors += bad
        elif fmt < packformat.HELD_FORMAT:
            errors.append(f'images is pack format {packformat.HELD_FORMAT}\'s: the manifest says "format": {packformat.HELD_FORMAT}')
        else:
            out["images"] = refs
    if m.get("config") is not None:
        out["config"] = _config(m["config"], errors)
    # Where its maker's notes for a version are, for the tool that moves
    # its pin and for the link a page gives (packformat.notes_refused).
    if packformat.notes_of(m) is not None:
        if packformat.notes_refused(packformat.notes_of(m)):
            errors.append(packformat.notes_refused(packformat.notes_of(m)))
        else:
            n = packformat.notes_of(m)
            out["notes"] = {k: n[k] for k in ("url", "from", "file") if isinstance(n.get(k), str)}
    # What it is, in the one word every surface reads: its own where it
    # says one that is what it carries, and what it carries otherwise.
    if packformat.kind_refused(m):
        errors.append(packformat.kind_refused(m))
    out["kind"] = packformat.kind_of({**out, **({"kind": m["kind"]} if m.get("kind") in packformat.KINDS else {})})
    stands_in = "shipped" in out or "service" in out or "pack_agent" in out
    plats = m.get("platforms") or []
    if not isinstance(plats, list) or not plats or not all(isinstance(p, str) and PLATFORM.fullmatch(p) for p in plats):
        # The wildcard named too, in the form the rule takes: a bare
        # "*" is refused, since a platform is matched as os/arch on a node.
        errors.append("platforms lists where it works as os/arch, e.g. [\"linux/amd64\", \"linux/arm64\"], "
                      "or linux/* or darwin/* for any architecture of that system")
    out["platforms"] = [p for p in plats if isinstance(p, str)] if isinstance(plats, list) else []
    terms = m.get("terms") or []
    if not isinstance(terms, list) or not all(isinstance(t, dict) and t.get("label") for t in terms):
        errors.append("terms lists what it is under, each {label, url}")
        terms = []
    # Drawn as a link on the pack's card, so an address of any other kind is none.
    web = lambda u: u if re.match(r"https?://", u, re.I) else ""  # noqa: E731
    out["terms"] = [{"label": str(t["label"])[:TERM_MAX], "url": web(str(t.get("url") or "")[:300])} for t in terms]
    # Who the tool is by, and each of them where it carries several makers'
    # (packformat.maker_of): said wrong is said, not dropped in silence.
    if m.get("maker") is not None and not packformat.maker_of(m):
        errors.append(f"maker is who the tool is by, an organization or a person: one line of up to {packformat.MAKER_MAX} plain characters")
    if m.get("credits") is not None and (not isinstance(m["credits"], list) or len(packformat.credits_of(m)) != len(m["credits"])):
        errors.append(f"credits lists up to {packformat.CREDITS_MAX} of {{name, maker}}: each tool the pack carries and who it is by")
    out["maker"], out["credits"] = packformat.maker_of(m), packformat.credits_of(m)
    # The framework's version it is written for (packformat): what it uses
    # must be in the version it says. A coding agent's part is added to this
    # once its adapter is read, below.
    out["framework"] = packformat.said(packformat.framework_of(m) or (fmt, 0))
    # What it touches: the hosts its install fetches from and
    # whether it needs root on the node, said on Look before it is added; a
    # pack that needs root is an administrator's to add, and so is one that
    # names system packages, whatever it says here (needs_root).
    tch = m.get("touches") if m.get("touches") is not None else {}
    if not isinstance(tch, dict):
        errors.append("touches is an object: hosts (the names its install fetches from) and root (true or false)")
        tch = {}
    hosts = tch.get("hosts") or []
    if not isinstance(hosts, list) or len(hosts) > 16 or not all(isinstance(h, str) and re.fullmatch(r"[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?", h) for h in hosts):
        errors.append("touches.hosts lists up to 16 host names an install fetches from, e.g. [\"github.com\"]")
        hosts = []
    if tch.get("root") not in (None, True, False):
        errors.append("touches.root is true or false")
    out["touches"] = {"hosts": hosts, "root": tch.get("root") is True}
    # The AerieOS versions it works with, by release line
    # ("0.9", "0.10"); none named, every one. Checked before it is added and
    # said on the bell when this install moves to a line it does not name.
    ww = m.get("works_with") if m.get("works_with") is not None else []
    if not isinstance(ww, list) or len(ww) > 16 or not all(isinstance(x, str) and re.fullmatch(r"\d{1,3}\.\d{1,3}", x) for x in ww):
        errors.append("works_with lists the AerieOS release lines it works with, e.g. [\"0.9\", \"0.10\"]")
        ww = []
    out["works_with"] = ww
    inst = m.get("install") or {}
    if not isinstance(inst, dict):
        errors.append("install is an object: steps (each a list of words) and verify")
        inst = {}
    steps = []
    for i, s in enumerate(inst.get("steps") or []):
        w = _words(s, f"install step {i + 1}", errors, ("{dir}",))
        if w:
            steps.append(w)
    out["steps"] = steps
    out["verify"] = _words(inst["verify"], "install verify", errors, ("{dir}",)) if inst.get("verify") else None
    # What shows it working (framework 7.10, packformat.use_checked): real
    # uses of the tool, which the walk that proves an entry runs in a
    # session on the node after the install. A toolchain's and a tool
    # pack's: a coding agent and a service are walked their own way. Kept
    # only where the manifest says it, and read by no install.
    if m.get("use") is not None:
        if "pack_agent" in out or "service" in out or isinstance(m.get("agent"), dict):
            errors.append("use (real uses of the tool, run after its install) is a toolchain's or a tool pack's: "
                          "a coding agent and a service are proven by walks of their own")
        else:
            out["use"], said = packformat.use_checked(m["use"], inst.get("verify"))
            errors.extend(said)
    # The agent skills it carries (framework 7.11, packformat.skills_checked):
    # each a folder inside the pack as installed, which a session on a
    # space with the pack switched on finds among its agent's own skills.
    # Any pack's but a coding agent's or a service's, which a space does not
    # switch on.
    if m.get("skills") is not None:
        if "pack_agent" in out or "service" in out or isinstance(m.get("agent"), dict):
            errors.append("skills are a toolchain's, a tool pack's or a skills pack's: a coding agent and a service "
                          "are not switched on for a space, which is what hands a session its skills")
        else:
            out["skills"], said = packformat.skills_checked(m["skills"])
            errors.extend(said)
    # Declared downloads (pack format 3: what an
    # install takes from somewhere else had no paper trail): each file with
    # the address it comes from, the sha256 of what that address answers,
    # and where inside the pack it is kept. AerieOS fetches and checks each
    # before the steps run, and the steps then run with no network, so what
    # is not declared cannot arrive.
    #
    # From pack format 5 (everything an install takes
    # from somewhere else is held to something its entry carries, by one
    # mechanism): a download may name the platform it is for, and may be
    # held by its publisher's signature in the sha256's place (signed),
    # under a key the pack carries (install.keyring); and a pack whose
    # installer downloads the rest by itself says so in a sentence
    # (install.online), which keeps the network for its steps. The shapes
    # are the format's (packformat), the same a shipped row's source takes.
    fetch, raw, new = [], inst.get("fetch"), []
    if raw is not None:
        fetch, said, parts = packformat.fetch_checked(raw, "install.fetch", reserved=(MANIFEST,))
        errors.extend(said)
        new += [f"install.fetch's {p}" for p in sorted(parts)]
        if fmt < FETCH_FORMAT:
            errors.append(f'install.fetch (declared downloads) is pack format {FETCH_FORMAT}\'s: the manifest says "format": {FETCH_FORMAT}')
        # The hosts it fetches from are its touches too, said or not.
        hosts = out["touches"]["hosts"]
        mine = {u.split("/")[2].split(":")[0].lower() for f in fetch for u in (f["url"], (f.get("signed") or {}).get("sig")) if u}
        out["touches"]["hosts"] = hosts + sorted(mine - set(hosts))
    out["fetch"] = fetch
    # An empty list is a declaration from format 5 on: this pack downloads
    # nothing, so its steps run with no network (packformat.declares_none).
    # Before it an empty list declared nothing, and is kept as it was.
    if packformat.declares_none(m):
        out["offline"] = True
    # Kept only where the manifest says them, so a pack from before them is
    # kept as it was.
    if inst.get("keyring") is not None:
        out["keyring"], said = packformat.keyring_checked(inst["keyring"], "install.keyring")
        errors.extend(said)
        new.append("install.keyring")
    if inst.get("online") is not None:
        out["online"], said = packformat.online_checked(inst["online"], "install.online")
        errors.extend(said)
        new.append("install.online")
    # What it asks a package manager for (packformat.lock_checked): how the
    # set of files its steps install from is found again. The files are
    # declared downloads like any other, kept under the lock's directory;
    # the requirements or the lock its steps install by are in its
    # repository, as all its files are.
    if inst.get("lock") is not None:
        out["lock"], said = packformat.lock_checked(inst["lock"], "install.lock")
        errors.extend(said)
        new.append("install.lock")
    # A tool that cannot run from a network share says so, in a sentence
    # (packformat.local_disk_checked): a node whose store is one keeps it
    # on its own disk. The framework's second number, so no format's.
    if inst.get("local_disk") is not None:
        out["local_disk"], said = packformat.local_disk_checked(inst["local_disk"], "install.local_disk")
        errors.extend(said)
    if new and fmt < packformat.HELD_FORMAT:
        errors.append(f'{", ".join(new)} {"is" if len(new) == 1 else "are"} pack format {packformat.HELD_FORMAT}\'s: '
                      f'the manifest says "format": {packformat.HELD_FORMAT}')
    # A pack carries the key its downloads are checked with: the release's
    # own publishers' keys (config/release-keys) are a shipped row's to name.
    for f in fetch:
        keys = (f.get("signed") or {}).get("keys")
        if keys and not official and keys not in (out.get("keyring") or {}):
            errors.append(f"install.fetch's {f['to']} is signed under {keys}, which install.keyring does not carry: "
                          "a pack carries the public key its download is checked with")
    lay = m.get("layout") or {}
    if not isinstance(lay, dict):
        errors.append("layout is an object: bin, env and tool")
        lay = {}
    rel = REL_OFFICIAL if official else REL
    bins = lay.get("bin") or []
    if not isinstance(bins, list) or not all(isinstance(b, str) and rel.fullmatch(b) for b in bins):
        errors.append("layout.bin lists directories inside the pack to put on PATH")
        bins = []
    tool = lay.get("tool") or ""
    if tool and not (isinstance(tool, str) and rel.fullmatch(tool)):
        errors.append("layout.tool is a file inside the pack whose presence says it is installed")
        tool = ""
    env = lay.get("env") or {}
    if not isinstance(env, dict) or not all(isinstance(k, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,40}", k) and isinstance(v, str)
                                            for k, v in env.items()):
        errors.append("layout.env maps NAME to a path inside the pack (\"\" for the pack itself) or =VALUE")
        env = {}
    # What it sets reaches every job on the node, so the names are held to
    # the one rule (packformat.env_name_ok).
    if not all(packformat.env_name_ok(k) for k in env):
        errors.append(f"layout.env sets variables of the tool's own, each {packformat.ENV_SAID}")
        env = {}
    out["layout"] = {"bin": bins, "env": env, "tool": tool or MANIFEST}
    # System packages per package manager, as the shipped recipes
    # carry them: the node's family script installs its own manager's list,
    # and a node whose manager the pack names none for is not offered it.
    sysd = m.get("system") if isinstance(m.get("system"), dict) else {}
    keep = {}
    for mgr in SYSTEM_NAMES:
        names = sysd.get(mgr)
        if names is None:
            continue
        if not (isinstance(names, list) and len(names) <= 60 and all(packformat.system_name_ok(a, mgr) for a in names)):
            errors.append(f"system.{mgr} lists {SYSTEM_WORDS[mgr]} package names, each starting with a letter or a digit and ending in neither - nor +")
            continue
        if names:
            keep[mgr] = names
    for mgr in sysd:
        if mgr not in SYSTEM_NAMES:
            errors.append(f"system.{mgr} is not a package manager a node runs: {', '.join(SYSTEM_NAMES)}")
    if keep:
        out["system"] = keep
    verbs = m.get("verbs") or {}
    # A toolchain somebody packs (a compiler, an SDK) is its programs on a
    # session's PATH and need add no command to aerie tool: one that says
    # kind toolchain may name no verb, from pack format 6 (an earlier
    # AerieOS refuses a pack with none, so the manifest says that number).
    # ...and a pack that is its skills alone (kind skills) names none either.
    bare = out["kind"] in ("toolchain", "skills") and not stands_in and isinstance(verbs, dict) and not verbs
    if out["kind"] == "skills" and fmt < packformat.SKILLS_FORMAT:
        errors.append(f'a pack that is its skills alone (kind skills) is pack format {packformat.SKILLS_FORMAT}\'s: the manifest says '
                      f'"format": {packformat.SKILLS_FORMAT}, so an AerieOS from before it says it needs a later one')
    elif bare and fmt < LAUNCH_FORMAT:
        errors.append(f'a toolchain that names no verb is pack format {LAUNCH_FORMAT}\'s: the manifest says "format": {LAUNCH_FORMAT}, or names a command a session calls')
    elif not isinstance(verbs, dict) or (not verbs and not stands_in and not bare):
        errors.append("verbs names at least one command a session calls, each {about, usage, run}")
        verbs = {}
    out["verbs"] = {}
    for v, spec in verbs.items():
        if not VERB.fullmatch(str(v)):
            errors.append(f"verb {v!r}: a-z, 0-9 and -, starting with a letter")
            continue
        if not isinstance(spec, dict):
            errors.append(f"verb {v} is an object: about, usage and run")
            continue
        w = _words(spec.get("run"), f"verb {v}'s run", errors)
        if not w:
            continue
        first = w[0]
        # The program a verb runs is the pack's own: a file inside its
        # directory, or a script the pack carries run by sh or python3.
        inside = first.startswith("{dir}/") and REL.fullmatch(first[6:])
        script = first in ("sh", "bash", "python3") and len(w) > 1 and w[1].startswith("{dir}/") \
            and REL.fullmatch(w[1][6:])
        if not (inside or script):
            errors.append(f"verb {v} runs {first}: a verb runs a file inside the pack ({{dir}}/...), "
                          "or sh, bash or python3 on a script inside it")
            continue
        out["verbs"][v] = {"about": str(spec.get("about") or "")[:300],
                           "usage": str(spec.get("usage") or "")[:200], "run": w}
    g = m.get("guidance") or ""
    if g and not (isinstance(g, str) and REL.fullmatch(g)):
        errors.append("guidance names a Markdown file inside the pack")
        g = ""
    out["guidance_file"] = g
    ic = m.get("icon") or ""
    if ic and not (isinstance(ic, str) and REL.fullmatch(ic) and ic.rsplit(".", 1)[-1].lower() in ICON_TYPES):
        errors.append("icon names a PNG, WebP or SVG file inside the pack")
        ic = ""
    out["icon"] = ic
    # What it uses is in the framework version it says: the
    # number on a manifest is what an install has to know to do all of it.
    errors.extend(packformat.needs(m, [*packformat.uses_of(m), *_agent_uses(out.get("pack_agent"))]))
    return (out if not errors else None), errors


def _git(args, cwd=None, timeout=FETCH_TIMEOUT):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                          timeout=timeout, env=env, check=False)


def _shallow_or_whole(args):
    """git with `args`; a shallow fetch a host cannot serve (git's dumb
    HTTP, a plain file server) is made again whole, which is all such a
    host can give, rather than refused with git's own words."""
    r = _git(args)
    if r.returncode != 0 and "--depth" in args and "shallow" in (r.stderr or ""):
        i = args.index("--depth")
        r = _git(args[:i] + args[i + 2:])
    return r


PATH_IN = re.compile(r"[a-z0-9][\w./-]{0,120}")


mirror_bundle = None    # catalogmirror.bundle(url, commit): the imported mirror's bundle holding it, or None


def _source(url, commit):
    """Where a fetch reads `url` at `commit` (its head when none): the
    imported catalog mirror's bundle when it holds that commit,
    nothing going to the network, else the repository itself, shallow."""
    b = mirror_bundle(url, commit) if mirror_bundle and commit else None
    if b:
        return [b, f"refs/pins/{commit}"]
    return ["--depth", "1", url, commit or "HEAD"]


def _unvetted(tmp, url, commit, sha256, path=""):
    """Why what was fetched into `tmp` is not what the catalog vetted, or
    "": the sha256 of the archive of FETCH_HEAD (of `path` alone, for a
    pack in a folder) against the index's. Git's own hashes pin the commit;
    this pins the bytes the maintainers saw, and every fetch of a pin is
    held to it by this one function: the look (fetch), a folder's files
    (fetch_folder) and the second fetch that keeps a pack here
    (_add_folder), so what is kept is what was checked and not only what
    answers to the same commit id."""
    if _archive_sha256(tmp, path) != sha256:
        return f"{url} at {commit[:12]} is not what the catalog vetted: its archive's sha256 differs, so it is refused"
    return ""


def _archive_sha256(tmp, path=""):
    """The sha256 of the archive of FETCH_HEAD in `tmp` (of `path` alone,
    for a folder), or "" where git makes none: the one way an archive is
    hashed, for a pin the catalog vetted and for one a look reads."""
    r = subprocess.run(["git", "-C", tmp, "archive", "--format=tar", "FETCH_HEAD", *([path] if path else [])], capture_output=True, timeout=120, check=False)
    return hashlib.sha256(r.stdout).hexdigest() if r.returncode == 0 else ""


def address_ok(url):
    """Whether `url` is an address a pack is fetched from: the one rule a
    typed address, a pointer file's and a kept pack's are held to. A suite's
    pack is a repository on disk (the seam AERIE_TOOLPACKS_FILE_URLS, read
    in the source tree alone: seams.py); a controller only ever fetches one
    over the network."""
    url = str(url or "")
    return bool(URL.fullmatch(url)) or (seams.get("AERIE_TOOLPACKS_FILE_URLS") == "1" and url.startswith("file:///"))


def fetch(url, commit="", shipped=(), sha256="", path="", official=False, against=None):
    """The repository at `commit` (its default branch's head when none):
    {commit, manifest, guidance} with the manifest validated, or {error}.
    `against` is a pointer file's copy of the manifest (pointer_read): the
    answer then carries `differs`, the top-level keys where the copy is not
    the repository's manifest at that commit.
    Fetched into a scratch directory that is gone when this returns. With
    `sha256` (the catalog's, of the archive at that commit)
    the archive is made and compared, and a difference refuses the pack:
    git's own hashes pin the commit, this pins what the maintainers saw.
    `official` is said by a caller that read this pin from the signed
    index as one of AerieOS's own packs (server._pack_from_catalog), and
    counts only beside that pin's sha256; a request never says it."""
    url = str(url or "").strip()
    if not address_ok(url):
        return {"error": ADDRESS_SAID}
    if commit and not re.fullmatch(r"[0-9a-f]{40}", commit):
        return {"error": "a commit is its full 40-character hash"}
    # A pack in a folder of the repository: the archive and
    # the manifest are that folder's.
    path = str(path or "").strip("/")
    if path and (not PATH_IN.fullmatch(path) or ".." in path.split("/")):
        return {"error": "a pack's folder is a plain relative path inside the repository"}
    at = f"{path}/" if path else ""
    tmp = tempfile.mkdtemp(prefix="toolpack-")
    try:
        for args in (["init", "-q", tmp], ["-C", tmp, "fetch", "-q", *_source(url, commit)]):
            try:
                r = _shallow_or_whole(args)
            except subprocess.TimeoutExpired:
                return {"error": f"{url} did not answer within {FETCH_TIMEOUT}s"}
            if r.returncode != 0:
                said = (r.stderr or r.stdout).strip().splitlines()
                return {"error": f"could not fetch {url}: {said[-1] if said else 'git failed'}"}
        got = _git(["-C", tmp, "rev-parse", "FETCH_HEAD"]).stdout.strip()
        if commit and got != commit:
            return {"error": f"{url} answered {got[:12]} where {commit[:12]} was asked"}
        if sha256:
            if not re.fullmatch(r"[0-9a-f]{64}", sha256):
                return {"error": "the catalog's sha256 is 64 hex digits"}
            why = _unvetted(tmp, url, got, sha256, path)
            if why:
                return {"error": why}

        def read(rel, cap):
            r = subprocess.run(["git", "-C", tmp, "show", f"FETCH_HEAD:{at}{rel}"], capture_output=True,
                               timeout=30, check=False)
            if r.returncode != 0:
                return None
            return r.stdout[:cap + 1]
        missing = f"{url} has no {MANIFEST} at {('its ' + path) if path else 'its root'}"
        # A Docker app's folder is no pack: said after the same words, where
        # the look found one, and marked, so a look by address reads it as
        # the app it is (nasapps.look).
        if read(MANIFEST, 1) is None and read("bbapp.json", 1) is not None:
            return {"error": missing + ": what is there is a Docker app's bbapp.json, which is looked at and kept as an app", "app": True}
        got_m = _examine(read, shipped, missing, official=bool(official and sha256), against=against)
        if got_m.get("error"):
            return {**got_m, "commit": got} if got_m.get("errors") else got_m
        return {"commit": got, **got_m, "plain": url.startswith("http://"), "path": path}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def fetch_folder(url, commit, sha256, path, files, cap=256 << 10, maybe=(), top=False, unpinned=False):
    """A catalog entry's folder at the commit it pins (an app's
    bbapp.json and compose.yml), its archive's sha256 checked as a pack's
    is: {files: {name: bytes}} or {error}. Only the files named are read;
    one named in `maybe` is left out where the folder has none. `top` lets
    the folder be the repository's own top, where a pack with no path is.
    `unpinned` is a look at an address nobody vetted (a sideloaded app's,
    nasapps.look): the commit may be left out for the default branch's
    head, the folder may be the top, and there is no sha256 to hold the
    archive to, so the answer says both, {files, commit, sha256}, and what
    is kept after it is held to them."""
    url = str(url or "").strip()
    commit, sha256 = str(commit or ""), str(sha256 or "")
    if unpinned:
        if not address_ok(url):
            return {"error": ADDRESS_SAID}
        if commit and not re.fullmatch(r"[0-9a-f]{40}", commit):
            return {"error": "a commit is its full 40-character hash"}
        top = True
    else:
        local = seams.get("AERIE_TOOLPACKS_FILE_URLS") == "1" and url.startswith("file:///")
        if not (URL.fullmatch(url) or local):
            return {"error": "a catalog entry is a git repository's address: https://host/owner/repo"}
        if not re.fullmatch(r"[0-9a-f]{40}", commit) or not re.fullmatch(r"[0-9a-f]{64}", sha256):
            return {"error": "a catalog entry pins a full commit and its archive's sha256"}
    path = str(path or "").strip("/")
    if (not path and not top) or (path and (not PATH_IN.fullmatch(path) or ".." in path.split("/"))):
        return {"error": "an app's folder is a plain relative path inside the repository" if unpinned
                else "a catalog entry's folder is a plain relative path inside the repository"}
    tmp = tempfile.mkdtemp(prefix="catalog-")
    try:
        for args in (["init", "-q", tmp], ["-C", tmp, "fetch", "-q", *_source(url, commit)]):
            try:
                r = _shallow_or_whole(args)
            except subprocess.TimeoutExpired:
                return {"error": f"{url} did not answer within {FETCH_TIMEOUT}s"}
            if r.returncode != 0:
                said = (r.stderr or r.stdout).strip().splitlines()
                return {"error": f"could not fetch {url}: {said[-1] if said else 'git failed'}"}
        got = _git(["-C", tmp, "rev-parse", "FETCH_HEAD"]).stdout.strip()
        if got != commit and (commit or not unpinned):
            return {"error": f"{url} did not answer with {commit[:12]}"}
        why = "" if unpinned else _unvetted(tmp, url, commit, sha256, path)
        if why:
            return {"error": why}
        if unpinned:
            commit, sha256 = got, _archive_sha256(tmp, path)
            if not re.fullmatch(r"[0-9a-f]{40}", commit) or not sha256:
                return {"error": f"{url} has no folder {path}" if path else f"could not read {url}"}
        out = {}
        for name in (*files, *maybe):
            g = subprocess.run(["git", "-C", tmp, "show", f"FETCH_HEAD:{f'{path}/' if path else ''}{name}"], capture_output=True, timeout=30, check=False)
            if g.returncode != 0:
                if name in maybe:
                    continue
                return {"error": f"{url} has no {name} in {path or 'its root'}"}
            if len(g.stdout) > cap:
                return {"error": f"{path}/{name} is over {cap // 1024} KB"}
            out[name] = g.stdout
        return {"files": out, **({"commit": commit, "sha256": sha256} if unpinned else {})}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# An entry's history at a pin, kept by the commit it was read at: a pin's
# folder never changes, so one read serves every look at that update.
_histories = {}
HISTORIES_KEPT = 64


def history_at(url, commit, sha256, path=""):
    """What each version an entry has served changed (packformat.HISTORY),
    read from its folder at the pin the signed index names and held to that
    pin's sha256 as everything fetched from it is: the entries as this
    build reads them, newest first, or [] for an entry that keeps none, one
    that reads wrong, or a pin that cannot be fetched. Never an error: an
    update is said without its notes sooner than not at all."""
    key = (str(url), str(commit), str(sha256), str(path or ""))
    if key not in _histories:
        got = fetch_folder(url, commit, sha256, path, (), cap=packformat.HISTORY_BYTES, maybe=(packformat.HISTORY,), top=True)
        if got.get("error"):
            return []
        rows = []
        if packformat.HISTORY in got["files"]:
            try:
                rows, errors = packformat.history_checked(json.loads(got["files"][packformat.HISTORY].decode("utf-8")))
            except (ValueError, UnicodeDecodeError):
                rows, errors = [], ["not JSON"]
            rows = [] if errors else rows
        while len(_histories) >= HISTORIES_KEPT:
            _histories.pop(next(iter(_histories)))
        _histories[key] = rows
    return _histories[key]


def _examine(read, shipped, missing, official=False, against=None):
    """The manifest and guidance a pack's files hold, read through `read(rel,
    cap)`: {manifest, held, downloads, guidance} validated, or {error}. One reading for a
    repository and a pack made here. `official` is validate's: fetch alone
    passes it on, so nothing pasted, uploaded or kept as a pack is official.
    `against` is fetch's: a copy of the manifest to say the differences from."""
    raw = read(MANIFEST, MANIFEST_MAX)
    if raw is None:
        return {"error": missing}
    if len(raw) > MANIFEST_MAX:
        return {"error": f"{MANIFEST} is over {MANIFEST_MAX // 1024} KB"}
    try:
        m = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        return {"error": f"{MANIFEST} is not JSON: {e}"}
    clean, errors = validate(m, shipped, official)
    if errors:
        return {"error": f"{MANIFEST} needs fixing: " + "; ".join(errors), "errors": errors}
    guidance = ""
    if clean["guidance_file"]:
        g = read(clean["guidance_file"], GUIDANCE_MAX)
        if g is None:
            return {"error": f"{MANIFEST} names {clean['guidance_file']} as its guidance, and it is not there"}
        guidance = g[:GUIDANCE_MAX].decode("utf-8", "replace")
    icon = None
    if clean.get("icon"):
        raw = read(clean["icon"], ICON_MAX)
        if raw is None:
            return {"error": f"{MANIFEST} names {clean['icon']} as its icon, and it is not there"}
        ext = clean["icon"].rsplit(".", 1)[-1].lower()
        why = icon_refused(raw, ext)
        if why:
            return {"error": f"{clean['icon']}: {why}"}
        icon = (raw, ext)
    # ...and what its downloads are held to, in a word and why, for Look to
    # say before the pack is added (packformat.held), with each download it
    # declares as a page reads one: how it is held (its sha256, or its
    # publisher's signature and the keys' name) and the platform it is for.
    return {"manifest": clean, "held": packformat.held_of(clean), "downloads": packformat.downloads_said(clean["fetch"]),
            "guidance": guidance, **({"icon_bytes": icon} if icon else {}),
            **({"differs": differs(against, m)} if isinstance(against, dict) else {})}


def icon_refused(raw, ext):
    """Why an icon's bytes are not the image its name says, or "": a PNG's
    and a WebP's signature, an SVG that is a document with an svg element,
    and the size cap."""
    if len(raw) > ICON_MAX:
        return f"an icon is {ICON_MAX // 1024} KB at most"
    if ext == "png" and not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "not a PNG image"
    if ext == "webp" and not (raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"):
        return "not a WebP image"
    if ext == "svg":
        head = raw[:4096].decode("utf-8", "replace").lower()
        if "<svg" not in head:
            return "not an SVG image"
    return ""


def icon_dir():
    return Path(FILE).parent / "pack-icons" if FILE else None


def _keep_icon(name, got):
    """The icon a pack's files carry, kept under the state by the pack's name
    (one file, any older one of another type gone); its type, or "" for
    none."""
    d = icon_dir()
    if not d or not NAME.fullmatch(name):
        return ""
    for e in ICON_TYPES:
        (d / f"{name}.{e}").unlink(missing_ok=True)
    ic = got.get("icon_bytes")
    if not ic:
        return ""
    raw, ext = ic
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / f".{name}.{ext}.new"
    tmp.write_bytes(raw)
    tmp.replace(d / f"{name}.{ext}")
    return ext


def icon_of(name):
    """(bytes, content type) of a kept pack's icon, or None."""
    d = icon_dir()
    if not d or not NAME.fullmatch(str(name or "")):
        return None
    for e, ct in ICON_TYPES.items():
        f = d / f"{name}.{e}"
        if f.is_file():
            try:
                return f.read_bytes(), ct
            except OSError:
                return None
    return None


# ---- a pack made here ------------------------------------------------------

def _staging():
    return HOSTED / "staging"


def _sweep_staging():
    now = time.time()
    for d in _staging().iterdir() if _staging().is_dir() else []:
        try:
            if now - d.stat().st_mtime > STAGE_TTL:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


def _files_in(d):
    """Every file under `d` as a relative path, .git left out."""
    return sorted(str(f.relative_to(d)) for f in d.rglob("*")
                  if f.is_file() and ".git" not in f.relative_to(d).parts)


def _read_in(d):
    def read(rel, cap):
        if not REL.fullmatch(rel):
            return None
        f = d / rel
        try:
            with open(f, "rb") as fh:
                return fh.read(cap + 1)
        except OSError:
            return None
    return read


def stage(text=None, archive="", shipped=()):
    """A pack made here, from a pasted manifest or an uploaded archive (the
    New project dialog's upload, spooled by projects.spool_archive): its
    files checked and held for Add, as {staged, manifest, guidance, files},
    or {error}. Nothing is kept as a pack until somebody presses Add."""
    # A pack is added from a repository: one with no repository behind it
    # (pasted or uploaded) is not kept.
    if not made_here():
        return {"error": "a pack is added from a repository here: put its files in one and give its address"}
    _staging().mkdir(parents=True, exist_ok=True)
    _sweep_staging()
    tok = secrets.token_hex(8)
    d = _staging() / tok
    d.mkdir()
    out = _stage_into(d, text, archive, shipped)
    if out.get("error"):
        shutil.rmtree(d, ignore_errors=True)
        return out
    return {**out, "staged": tok}


def _stage_into(d, text, archive, shipped):
    """The files of a pack made here, put in `d` and checked."""
    if archive:
        if not unpack:
            return {"error": "uploads are not open here"}
        got = unpack(archive, d)
        if got.get("error"):
            return {"error": got["error"]}
        # A repository's own history is not the pack's: what is kept is
        # this version's files, as a commit made here.
        shutil.rmtree(d / ".git", ignore_errors=True)
        where = "the upload"
    else:
        raw = str(text or "")
        if not raw.strip():
            return {"error": f"paste a {MANIFEST}, or upload the pack's files"}
        if len(raw.encode("utf-8")) > MANIFEST_MAX:
            return {"error": f"{MANIFEST} is over {MANIFEST_MAX // 1024} KB"}
        (d / MANIFEST).write_text(raw, encoding="utf-8")
        where = "what was pasted"
    files = _files_in(d)
    size = sum((d / f).stat().st_size for f in files)
    if len(files) > HOSTED_FILES or size > HOSTED_MAX:
        return {"error": f"a pack made here is at most {HOSTED_MAX >> 20} MB in {HOSTED_FILES} files, "
                         "since every node carries it; fetch what is bigger in its install steps"}
    got = _examine(_read_in(d), shipped, f"{where} has no {MANIFEST} at its top")
    if got.get("error"):
        return got
    return {**got, "files": files[:200], "nfiles": len(files), "here": True}


def _git_here(name, *args, work=None):
    repo = HOSTED / f"{name}.git"
    pre = ["--git-dir", str(repo)] + (["--work-tree", str(work)] if work else [])
    return _git([*AUTHOR, *pre, *args])


# The parts of a manifest as written that decide what an install puts on a
# node: `install` (its steps, verify, fetch, keyring, online, lock and
# local_disk, which recipe turns into the row's source and the node's
# sdk.sh and sdkmeta.py run), `layout` (the tool, bin and env the node
# marks executable and writes its env from), `verbs` (whose programs the
# install marks executable), `system` (the packages the node's family
# script installs), `platforms` and `kind` (where and as what it installs),
# `format` (which says how the rest is read, an empty fetch among them),
# `name`, and `shipped` (an official pack's own recipe). Everything else
# (agent, page words, terms, maker, credits, notes, icon, guidance, config,
# images, service) is the controller's, or reaches the node in its bundle
# rather than by an install.
INSTALL_KEYS = ("name", "format", "kind", "platforms", "install", "layout", "verbs", "system", "shipped")
_same_install = {}


def same_install(name, was, now):
    """Whether pack `name` at commit `was` of its repository here installs
    exactly what it does at `now`: no file but its manifest differs, and
    the manifest's INSTALL_KEYS are the same. False wherever that cannot
    be read (no repository, a commit gone, git failing), so a copy from
    an earlier manifest is never hidden. Kept per (name, was, now), since
    every read of the installed rows asks it."""
    key = (str(name), str(was), str(now))
    if key in _same_install:
        return _same_install[key]
    got = False
    commits = all(re.fullmatch(r"[0-9a-f]{40,64}", c) for c in key[1:])
    if HOSTED is not None and NAME_OFFICIAL.fullmatch(key[0]) and commits:
        try:
            diff = _git_here(key[0], "diff", "--name-only", "--no-renames", key[1], key[2])
            if diff.returncode == 0 and all(f == MANIFEST for f in diff.stdout.splitlines() if f):
                both = [_git_here(key[0], "show", f"{c}:{MANIFEST}") for c in key[1:]]
                if all(r.returncode == 0 for r in both):
                    a, b = (json.loads(r.stdout) for r in both)
                    got = isinstance(a, dict) and isinstance(b, dict) \
                        and all(a.get(k) == b.get(k) for k in INSTALL_KEYS)
        except (OSError, subprocess.SubprocessError, ValueError):
            got = False
    if len(_same_install) > 512:
        _same_install.clear()
    _same_install[key] = got
    return got


def add_staged(staged, by, shipped=(), may_root=False, official=False, source=""):
    """Keep a pack made here, as the version that was looked at: committed
    to its repository on this controller, its bundle written for the nodes.
    A pack of the same name from the same place is updated (`source`, the
    address its record will name: none for one pasted or uploaded here);
    one from anywhere else is not replaced by it. `official` is
    validate's, the caller's word that what is staged is one of AerieOS's
    own: the signed index's for a folder of the catalog, a test's for an
    agent pack it is handed (keep_fixture)."""
    if not STAGE_ID.fullmatch(str(staged or "")) or not (_staging() / staged).is_dir():
        return {"error": "that upload has gone (they are kept for thirty minutes); paste or upload it again"}
    d = _staging() / staged
    try:
        got = _examine(_read_in(d), shipped, f"no {MANIFEST} at the top", official)
        if got.get("error"):
            return got
        m = got["manifest"]
        name = m["name"]
        if needs_root(m) and not may_root:
            return {"error": f"{name}: {root_refused(m)}"}
        if not fits(m):
            return {"error": _unfit_why(m)}
        with _lock:
            data = _load()
            was = data["packs"].get(name)
            if was and (not was.get("hosted") or was.get("url") != (source or HERE + name)):
                return {"error": f"a pack called {name} is already here from {_from_said(was)}; remove it first"}
            if why := agent_overlap(m, [p.get("manifest") or {} for p in data["packs"].values()]):
                return {"error": why}
            repo = HOSTED / f"{name}.git"
            if not repo.is_dir():
                r = _git(["init", "-q", "--bare", "-b", "main", str(repo)])
                if r.returncode != 0:
                    return {"error": f"could not make {name}'s repository: {(r.stderr or '').strip()}"}
            had = _git_here(name, "rev-parse", "-q", "--verify", "refs/heads/main").stdout.strip()
            for args in (["read-tree", "--empty"], ["add", "-A", "."]):
                r = _git_here(name, *args, work=d)
                if r.returncode != 0:
                    return {"error": f"could not keep {name}: {(r.stderr or '').strip()}"}
            same = had and _git_here(name, "diff", "--cached", "--quiet", had, work=d).returncode == 0
            if not same:
                r = _git_here(name, "commit", "-q", "-m", f"{name}, as {by or 'an administrator'} approved it",
                              work=d)
                if r.returncode != 0:
                    return {"error": f"could not keep {name}: {(r.stderr or r.stdout or '').strip()}"}
            commit = _git_here(name, "rev-parse", "refs/heads/main").stdout.strip()
            r = _git_here(name, "bundle", "create", "-q", str(HOSTED / f"{name}.bundle"), "main")
            if r.returncode != 0:
                return {"error": f"could not write {name}'s bundle: {(r.stderr or '').strip()}"}
            rec = {"name": name, "url": HERE + name, "hosted": True, "commit": commit, "manifest": m,
                   "guidance": got["guidance"], "by": str(by or ""), "at": int(time.time()), "icon": _keep_icon(name, got)}
            data["packs"][name] = rec
            write_json(FILE, data)
        return {"ok": True, "pack": rec, "replaced": bool(was), "unchanged": bool(same)}
    finally:
        shutil.rmtree(d, ignore_errors=True)


def source(name):
    """A pack made here, as its bbtool.json reads at the kept version: what
    Edit puts in the paste field. {text} or {error}."""
    rec = packs().get(str(name or ""))
    if not rec or not rec.get("hosted"):
        return {"error": f"{name} is not a pack made here"}
    r = _git_here(rec["name"], "show", f"{rec['commit']}:{MANIFEST}")
    if r.returncode != 0:
        return {"error": f"{name}'s {MANIFEST} could not be read"}
    return {"text": r.stdout}


def hosted_files():
    """The packs made here as the bundle carries them, (path in the bundle,
    file here), beside config/toolpacks.json."""
    return [(f"config/toolpacks/{n}.bundle", HOSTED / f"{n}.bundle")
            for n, r in sorted(packs().items())
            if r.get("hosted") and (HOSTED / f"{n}.bundle").is_file()]


def packs():
    with _lock:
        return _load()["packs"]


def use_of(name):
    """The uses a kept pack's manifest shows itself working by (its `use`,
    as validate kept it), [] for a pack that says none or a name no pack
    here has: what the Library's row carries for the walk that proves it."""
    m = (packs().get(str(name)) or {}).get("manifest") or {}
    return list(m.get("use") or [])


# ---- the builder's pointer file, and its check ---------------------------------
# The pack builder hands a developer two things: the pack's own files, for
# their repository, and one small JSON file that points at that repository
# (the catalog's docs/submitting.md, The builder's file):
#
#   {"aeriepack": 1, "repository": URL, "path": FOLDER, "commit": SHA,
#    "manifest": {...the builder's copy of the manifest...}}
#
# Add your own takes the file in place of a typed address. It is read as
# data and nothing else: its three words fill the address, the look fetches
# the repository at that commit as for a typed one, and the copy of the
# manifest is compared with the repository's and then dropped. Nothing in
# the file is kept, installed or run.
POINTER_FORMAT = 1
POINTER_MAX = 256 * 1024
DIFFERS_MOST = 12


def _strict_json(text):
    """`text` as JSON and nothing looser: no key written twice in one
    object, no NaN or Infinity. Raises ValueError."""
    def pairs(items):
        out = {}
        for k, v in items:
            if k in out:
                raise ValueError(f"the key {k[:40]} is written twice")
            out[k] = v
        return out

    def constant(word):
        raise ValueError(f"{word} is not a JSON value")
    try:
        return json.loads(text, object_pairs_hook=pairs, parse_constant=constant)
    except RecursionError:
        raise ValueError("it is nested too deep") from None


def pointer_read(text):
    """A pointer file's text held to its shape: {repository, path, commit,
    manifest} (manifest None where the file carries no copy), or {error}.
    The repository passes the rule a typed address does (address_ok), the
    folder the rule a typed folder does, and the commit is the full 40
    characters. Any other key is passed over."""
    if not isinstance(text, str) or len(text.encode("utf-8", "replace")) > POINTER_MAX:
        return {"error": f"a pointer file is text of up to {POINTER_MAX // 1024} KB"}
    try:
        doc = _strict_json(text)
    except ValueError as e:
        return {"error": f"the pointer file is not JSON: {e}"}
    if not isinstance(doc, dict) or type(doc.get("aeriepack")) is not int or doc["aeriepack"] != POINTER_FORMAT:
        return {"error": f'that is not a pointer file this {product.NAME} reads: the pack builder\'s says "aeriepack": {POINTER_FORMAT}'}
    repo = doc.get("repository")
    if not isinstance(repo, str) or not address_ok(repo):
        return {"error": f"the pointer file's repository is not an address a pack is fetched from: {ADDRESS_SAID}"}
    path = doc.get("path", "")
    if not isinstance(path, str):
        return {"error": "the pointer file's path is the folder the manifest is in, as text"}
    path = path.strip("/")
    if path and (not PATH_IN.fullmatch(path) or ".." in path.split("/")):
        return {"error": "the pointer file's path is not a plain relative path inside the repository"}
    commit = doc.get("commit")
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        return {"error": "the pointer file's commit is the full 40-character hash the builder wrote it at"}
    copy = doc.get("manifest")
    if copy is not None and not isinstance(copy, dict):
        return {"error": "the pointer file's manifest is the builder's copy of the manifest, an object, or left out"}
    return {"repository": repo, "path": path, "commit": commit, "manifest": copy}


def pointer_said(text):
    """What a pointer file fills the dialog with: {repository, path,
    commit, copy} (copy: whether it carries a copy of the manifest to
    compare), or {error}. The copy itself is not answered."""
    got = pointer_read(text)
    if got.get("error"):
        return got
    return {"repository": got["repository"], "path": got["path"], "commit": got["commit"], "copy": got["manifest"] is not None}


def pointer_against(text, url, commit, path):
    """The copy of the manifest a pointer file carries, for a look at the
    address it names: None for a file that is not one, that carries no
    copy, or that names another repository, folder or commit than the look
    asks (the fields were typed over since)."""
    got = pointer_read(text) if isinstance(text, str) and text else {"error": "none"}
    if got.get("error") or got["manifest"] is None:
        return None
    if (got["repository"], got["commit"], got["path"]) != (str(url or "").strip(), str(commit or ""), str(path or "").strip("/")):
        return None
    return got["manifest"]


def differs(copy, theirs):
    """The top-level keys where a pointer file's copy of a manifest is not
    the manifest read: there in one and not the other, or holding another
    value. Up to DIFFERS_MOST, each cut to a word a page can show, since
    the copy's keys are whatever its file said."""
    copy, theirs = (copy if isinstance(copy, dict) else {}), (theirs if isinstance(theirs, dict) else {})
    same = lambda a, b: json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)  # noqa: E731
    keys = sorted(k for k in set(copy) | set(theirs) if k not in copy or k not in theirs or not same(copy[k], theirs[k]))
    return ["".join(c if c.isprintable() else "?" for c in str(k))[:40] for k in keys[:DIFFERS_MOST]]


def checked(text, shipped=()):
    """The builder's check of a bbtool.json as it is typed: what validate
    refuses it for, and what a new entry of the catalog would still lack
    (packformat.submission_gaps), each a sentence. {ok, errors, gaps,
    unread, held}, or {error} for text that is no manifest's to read.
    Nothing is fetched, kept or run."""
    if not isinstance(text, str) or len(text.encode("utf-8", "replace")) > MANIFEST_MAX:
        return {"error": f"{MANIFEST} is text of up to {MANIFEST_MAX // 1024} KB"}
    try:
        m = json.loads(text)
    except (ValueError, RecursionError) as e:
        return {"ok": False, "errors": [f"{MANIFEST} is not JSON: {e}"], "gaps": [], "unread": [], "held": None}
    clean, errors = validate(m, shipped)
    errors = list(errors)
    # What Add would refuse it for beyond its shape.
    if clean and not errors and not fits(clean):
        errors.append(_unfit_why(clean))
    gaps = packformat.submission_gaps(m, packformat.kind_of(m)) if isinstance(m, dict) else []
    held = packformat.held_of(clean) if clean and not errors else None
    return {"ok": not errors, "errors": errors, "gaps": gaps, "unread": list((clean or {}).get("unread") or []), "held": held}


# ---- a kept pack's repository, asked now ---------------------------------------
# A pack kept by its address is pinned to the commit a person approved. The
# Library's Check for updates asks each such repository for its default
# branch's newest commit, at once and with no waiting period: nobody vetted
# a sideloaded pack, so there is nothing to wait for. What it finds is
# offered on the card and never taken: Edit shows what the newer commit
# fetches and runs, and its press is the approval. The answers are kept for
# this run alone, beside the commit each was read against.
HEAD_TIMEOUT = 20
HEADS_AT_ONCE = 4
_heads = {}


def by_address(rec):
    """Whether a kept pack is a sideloaded one kept from a repository's
    address: not the catalog's, not made here, and not one whose recipe
    was removed."""
    rec = rec or {}
    url = str(rec.get("url") or "")
    return ((rec.get("tier") or "url") == "url" and not rec.get("removed")
            and not url.startswith(HERE) and address_ok(url))


def head_of(url):
    """The newest commit on a repository's default branch, or "" where it
    did not say: one question to the repository, nothing fetched."""
    try:
        r = _git(["ls-remote", "--", url, "HEAD"], timeout=HEAD_TIMEOUT)
    except (subprocess.TimeoutExpired, OSError):
        return ""
    word = (r.stdout.split() or [""])[0] if r.returncode == 0 else ""
    return word if re.fullmatch(r"[0-9a-f]{40}", word) else ""


def heads_of(urls):
    """{name: its repository's newest commit, or ""} for {name: url}, a few
    asked at once: the one asking a sideloaded pack's check and a
    sideloaded app's (nasapps.heads) share."""
    from concurrent.futures import ThreadPoolExecutor  # noqa: PLC0415
    with ThreadPoolExecutor(max_workers=HEADS_AT_ONCE) as pool:
        return dict(zip(urls, pool.map(head_of, urls.values()), strict=True))


def heads():
    """Ask every sideloaded pack kept by address for its repository's
    newest commit: {checked, newer: {name: commit}, silent: [names whose
    repository did not answer]}."""
    recs = {n: r for n, r in packs().items() if by_address(r)}
    got = heads_of({n: r["url"] for n, r in recs.items()})
    with _lock:
        for n, head in got.items():
            if head:
                _heads[n] = (recs[n].get("commit") or "", head)
    return {"checked": len(recs), "newer": {n: newer_of(n) for n in recs if newer_of(n)}, "silent": sorted(n for n in recs if not got[n])}


def newer_of(name):
    """The newer commit the last check found on a kept pack's repository,
    or "": nothing once the pack is kept at another commit than the one
    the check read against."""
    rec, seen = packs().get(str(name)), _heads.get(str(name))
    if not rec or not seen or not by_address(rec) or seen[0] != rec.get("commit") or seen[1] == seen[0]:
        return ""
    return seen[1]


def pointer_of(name):
    """The pointer file of a sideloaded pack kept from a public https
    repository, for its catalog submission: {pointer: {...}} or {error}.
    It names where the pack is and the commit kept; a pack kept as a folder
    carries its manifest as kept here, which is the repository's at that
    commit."""
    rec = packs().get(str(name or ""))
    if not rec or not by_address(rec) or not PUBLIC.fullmatch(str(rec.get("url") or "")):
        return {"error": f"{name} is not a pack kept from a public https repository"}
    out = {"aeriepack": POINTER_FORMAT, "repository": rec["url"], "path": rec.get("path") or "", "commit": rec["commit"]}
    if rec.get("hosted") and rec.get("kept_at"):
        r = _git_here(rec["name"], "show", f"{rec['kept_at']}:{MANIFEST}")
        try:
            m = json.loads(r.stdout) if r.returncode == 0 else None
        except ValueError:
            m = None
        if isinstance(m, dict):
            out["manifest"] = m
    return {"pointer": out}


# The package managers a pack may name packages for (provision-linux.sh's
# families); the shape of a name is the format's (packformat.system_name_ok).
SYSTEM_NAMES = ("apt", "dnf", "pacman", "zypper", "apk")
SYSTEM_WORDS = {"apt": "Debian and Ubuntu", "dnf": "Fedora and Red Hat", "pacman": "Arch", "zypper": "openSUSE", "apk": "Alpine"}


def _from_said(rec):
    """Where a kept pack came from, as a refusal names it."""
    url = str(rec.get("url") or "")
    return "a paste or an upload" if url.startswith(HERE) else url


ROOT_REFUSED = "it needs root on the node (its touches say so): an administrator adds it"
SYSTEM_REFUSED = "it installs system packages on the node, which is root's work: an administrator adds it"


def needs_root(m):
    """Whether a pack is an administrator's to add and to put on a node: it
    says root of itself (touches.root), or it names system packages, which
    a node installs as root whatever the manifest says of itself."""
    m = m if isinstance(m, dict) else {}
    system = m.get("system") if isinstance(m.get("system"), dict) else {}
    return bool((m.get("touches") or {}).get("root")) or any(system.values())


def root_refused(m):
    """The refusal's words for a pack needs_root names."""
    return ROOT_REFUSED if ((m or {}).get("touches") or {}).get("root") else SYSTEM_REFUSED
running_version = lambda: ""    # noqa: E731 (this build's version, set by the server)


def line_of(version):
    """A version's release line, "0.9" of "0.9.0-dev.4342+48b768b"; "" when it has none."""
    m = re.match(r"^v?(\d+)\.(\d+)", str(version or ""))
    return f"{m.group(1)}.{m.group(2)}" if m else ""


def fits(manifest, version=None):
    """Whether a pack's manifest names this build's release line:
    True for one that names none, or a build with no version."""
    ww = (manifest or {}).get("works_with") or []
    line = line_of(running_version() if version is None else version)
    return not ww or not line or line in ww


def unfit():
    """The bell's rows (kind pack, `unfit` set) for each pack this install
    holds whose works_with does not name the running release line. It comes
    back by itself once a version that names this line is kept, which its
    Library card offers when there is one."""
    line = line_of(running_version())
    out = []
    for n, r in packs().items():
        m = (r or {}).get("manifest") or {}
        if line and not fits(m):
            out.append({"kind": "pack", "unfit": True, "name": n, "key": f"pack:unfit:{n}:{line}",
                        "said": f"the pack {n} works with AerieOS {', '.join(m.get('works_with') or [])}, not {line}, so it is "
                                "switched off until a version of it that names this one is kept"})
    return out


def disabled(rec):
    """Why a pack this install holds is switched off, or "": its manifest
    does not name the running release line (a pack
    that does not fit this AerieOS is disabled until one that does is
    kept, as it would not have been offered at all). Switched off is not
    removed: it stays where it is installed, and is in no session's PATH,
    view or verbs, and offers no agent, until an update that fits."""
    m = (rec or {}).get("manifest") or {}
    return "" if fits(m) else _unfit_said(m)


def _unfit_said(m):
    line = line_of(running_version())
    return f"switched off: it works with AerieOS {', '.join(m.get('works_with') or [])}, and this is {line}"


def _unfit_why(m):
    line = line_of(running_version())
    return f"{m['name']} works with AerieOS {', '.join(m.get('works_with') or [])}, and this is {line}: a newer commit of it may name {line}"


def agent_files(m):
    """{path under the account's home: what AerieOS writes there} for a pack
    that brings a coding agent: the file its hooks are in and the one its
    rules are."""
    m = m if isinstance(m, dict) else {}
    # A pack as it is kept has its adapter under pack_agent (validate).
    a = next((m[k] for k in ("pack_agent", "agent") if isinstance(m.get(k), dict)), {})
    h, allow, out = a.get("hooks") or {}, a.get("allow") or {}, {}
    slug = product.SLUG      # what {slug} stands for in a home
    if h.get("file"):
        out[os.path.normpath(os.path.join(str(h.get("home") or ""), h["file"].replace("{slug}", slug)))] = "hooks"
    if allow.get("file"):
        out[os.path.normpath(allow["file"].replace("{slug}", slug))] = "rules"
    return out


def agent_overlap(m, others):
    """Why this pack's agent may not stand beside `others` (manifests), or
    "": two agents that name one file in a person's home would each write it
    over the other's at every start, and the one written first would run
    with no guard of AerieOS's."""
    mine = agent_files(m)
    for o in others if mine else ():
        if o.get("name") == m.get("name"):
            continue
        for path, what in agent_files(o).items():
            if path in mine:
                return (f"{m['name']} keeps its {mine[path]} in ~/{path}, where {o['name']} keeps its {what}: "
                        "each would write over the other's, so an agent names a file of its own")
    return ""


def add(url, commit, by, shipped=(), sha256="", tier="url", path="", may_root=False, official=False):
    """Keep a pack pinned to `commit`, which the person approving it saw:
    the repository is fetched again at exactly that commit, so what is kept
    is what was shown. A pack of the same name is replaced (an update).
    From the vetted catalog it carries the index's sha256,
    checked on the way in, and its tier. A pack in a folder of the
    repository (`path`) is kept as a pack made here: that
    folder's files at that commit, committed to its repository on this
    controller, so a node fetches the folder and nothing else. `official`
    is the caller's word that the signed index names this pin one of
    AerieOS's own (validate)."""
    official = bool(official) and tier == "official" and bool(sha256)
    got = fetch(url, commit, shipped, sha256, path, official=official)
    if got.get("error"):
        return got
    # One that needs root is an administrator's to add.
    if needs_root(got.get("manifest")) and not may_root:
        return {"error": f"{got['manifest']['name']}: {root_refused(got['manifest'])}"}
    # ...and one that does not name this release line is not added (step 6).
    if got.get("manifest") and not fits(got["manifest"]):
        return {"error": _unfit_why(got["manifest"])}
    # One from the mirror is kept hosted, its folder or its whole tree, so
    # the nodes take it from the controller and need no network either.
    if path or (mirror_bundle and mirror_bundle(url, got["commit"])):
        return _add_folder(url, got["commit"], path, by, shipped, sha256, tier, official, may_root)
    m = got["manifest"]
    with _lock:
        d = _load()
        rec = {"name": m["name"], "url": url, "commit": got["commit"], "manifest": m,
               "guidance": got["guidance"], "by": str(by or ""), "at": int(time.time()),
               "tier": tier if tier in packformat.TIERS and sha256 else "url", "sha256": sha256 or ""}
        was = d["packs"].get(m["name"])
        if was and was.get("url") != url:
            return {"error": f"a pack called {m['name']} is already here from {was.get('url')}; remove it first"}
        if why := agent_overlap(m, [p.get("manifest") or {} for p in d["packs"].values()]):
            return {"error": why}
        rec["icon"] = _keep_icon(m["name"], got)
        d["packs"][m["name"]] = rec
        write_json(FILE, d)
    return {"ok": True, "pack": rec, "replaced": bool(was)}


def _folder_into(d, url, commit, path, sha256):
    """The files of a repository's folder at a commit, fetched and put in
    `d`: "" or why not. This is a second fetch of what add's look already
    checked, and what it brings is what is kept, so it is held to the pin
    again: the commit that answered is the one asked for, and under the
    catalog's sha256 the archive is the one the index vetted (_unvetted,
    as the look's)."""
    import io  # noqa: PLC0415
    import tarfile  # noqa: PLC0415
    tmp = tempfile.mkdtemp(prefix="toolpack-")
    try:
        for args in (["init", "-q", tmp], ["-C", tmp, "fetch", "-q", *_source(url, commit)]):
            r = _git(args)
            if r.returncode != 0:
                return f"could not fetch {url}: {(r.stderr or r.stdout).strip().splitlines()[-1:] or 'git failed'}"
        got = _git(["-C", tmp, "rev-parse", "FETCH_HEAD"]).stdout.strip()
        if got != commit:
            return f"{url} answered {got[:12]} where {commit[:12]} was asked"
        why = _unvetted(tmp, url, commit, sha256, path) if sha256 else ""
        if why:
            return why
        arc = subprocess.run(["git", "-C", tmp, "archive", "--format=tar", f"FETCH_HEAD:{path}"], capture_output=True, timeout=120, check=False)
        if arc.returncode != 0:
            return f"{url} at {commit[:12]} has no folder {path}"
        with tarfile.open(fileobj=io.BytesIO(arc.stdout), mode="r:") as tar:
            for ti in tar.getmembers():
                if not (ti.isfile() or ti.isdir()) or ti.name.startswith(("/", "..")) or ".." in ti.name.split("/"):
                    return f"{path} holds something a pack cannot: {ti.name}"
            tar.extractall(d, filter="data")
    except (subprocess.TimeoutExpired, OSError, tarfile.TarError) as e:
        return f"could not take {path} from {url}: {e}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return ""


def _add_folder(url, commit, path, by, shipped, sha256, tier, official=False, may_root=False):
    """A folder of a repository at a commit, staged as a pack made here and
    kept, its record naming where it came from. Nothing
    refused is left staged."""
    _staging().mkdir(parents=True, exist_ok=True)
    tok = secrets.token_hex(8)
    d = _staging() / tok
    d.mkdir()
    why = _folder_into(d, url, commit, path, sha256)
    if why:
        shutil.rmtree(d, ignore_errors=True)
        return {"error": why}
    out = add_staged(tok, by, shipped, may_root=may_root, official=official, source=url)
    shutil.rmtree(d, ignore_errors=True)
    if out.get("error"):
        return out
    with _lock:
        data = _load()
        rec = data["packs"].get(out["pack"]["name"])
        if rec:
            # The record names where the folder came from and the commit the
            # catalog pins; the commit it is kept under in its repository
            # here is its own, and is what a node fetches from the bundle.
            rec.update({"url": url, "commit": commit, "path": path, "sha256": sha256 or "", "kept_at": rec.get("commit") or "",
                        "tier": tier if tier in packformat.TIERS and sha256 else "url"})
            write_json(FILE, data)
            out["pack"] = rec
    return out


def keep_fixture(folder, by=""):
    """Keep an agent pack a test is handed (agents.fixture_dir) as a pack
    made here is kept, its folder committed to its repository on this
    controller and its bundle written for the nodes, and recorded as an
    install of the catalog's own entry is (its repository's address, the
    agent's folder of it, the catalog's tier). {ok, kept} or {error}.
    Kept where this place holds no pack of that name; one kept from
    anywhere else stands. Nothing but a test is handed one: no coding agent
    comes with AerieOS."""
    folder = Path(folder)
    name = folder.name
    if not (FILE and HOSTED and NAME.fullmatch(name)):
        return {"error": f"{name}: no place to keep a pack here"}
    if not (folder / MANIFEST).is_file():
        return {"error": f"{folder} holds no {MANIFEST}"}
    with _lock:
        was = _load()["packs"].get(name)
    if was and (HOSTED / f"{name}.bundle").is_file():
        return {"ok": True, "kept": False}
    _staging().mkdir(parents=True, exist_ok=True)
    tok = secrets.token_hex(8)
    shutil.copytree(folder, _staging() / tok)
    out = add_staged(tok, by or product.NAME, may_root=True, official=True)
    shutil.rmtree(_staging() / tok, ignore_errors=True)
    if out.get("error"):
        return out
    with _lock:
        data = _load()
        rec = data["packs"].get(name)
        if rec:
            rec.update({"url": addresses.CATALOG_REPO, "path": addresses.CATALOG_AGENTS + name, "tier": "official"})
            write_json(FILE, data)
    return {"ok": True, "kept": True}


def configs():
    """{pack name: its config fields} for every added pack that asks for
    any, what packconfig.for_node reads the node's answers by."""
    with _lock:
        d = _load()
    return {n: r["manifest"]["config"] for n, r in d["packs"].items() if isinstance(r, dict) and (r.get("manifest") or {}).get("config")}


def where_said(name, where):
    """What removing a pack still installed does, said before the press:
    {installed: the nodes that hold it}. Its recipe goes and its copies
    stay (remove)."""
    return {"installed": list(where)}


def remove(name, where=()):
    """Take a pack out of the catalog. While `where` (the nodes that hold
    it) names any, its recipe is taken off and its record stays, marked
    removed: nothing offers it and nothing installs it, and the copies
    already on those nodes go on working and can be uninstalled there
    (its row on a node that holds it has what Uninstall needs). The record
    goes for good once no node holds it (purge), and adding the pack
    again takes the mark off."""
    if where:
        with _lock:
            d = _load()
            rec = d["packs"].get(name)
            if rec is None:
                return {"error": f"no tool pack called {name}"}
            rec["removed"] = int(time.time())
            write_json(FILE, d)
        return {"ok": True, "kept_on": list(where)}
    with _lock:
        d = _load()
        if name not in d["packs"]:
            return {"error": f"no tool pack called {name}"}
        rec = d["packs"].pop(name)
        write_json(FILE, d)
        _keep_icon(name, {})
        if rec.get("hosted") and HOSTED and NAME.fullmatch(name):
            shutil.rmtree(HOSTED / f"{name}.git", ignore_errors=True)
            (HOSTED / f"{name}.bundle").unlink(missing_ok=True)
    return {"ok": True}


def purge(held):
    """Drop for good each pack whose recipe was removed and that no node
    holds any more; `held` is (name) -> the nodes that hold it. The names
    that went."""
    with _lock:
        marked = [n for n, rec in _load()["packs"].items() if rec.get("removed")]
    return [n for n in marked if not held(n) and remove(n).get("ok")]


def removed(name):
    """Whether a kept pack's recipe was removed (its copies stay where they are)."""
    return bool((_load()["packs"].get(name) or {}).get("removed"))


def _bundle_commit(rec):
    """The commit a node fetches a pack at. One kept from a folder of a
    repository is in its repository here under a commit of
    its own, which is the one its bundle holds: the record's `kept_at`
    (migration 0041 wrote it into older records). Any other pack's is the
    commit it is pinned to."""
    if rec.get("hosted") and rec.get("path") and rec.get("kept_at"):
        return rec["kept_at"]
    return rec["commit"]


def recipe(rec):
    """A pack as one catalog row: the recipe machinery's own shape, its
    source the pack's repository cloned at the approved commit, then its
    install steps, then its verify. `pack` marks it as added, not shipped."""
    m = rec["manifest"]
    # A pack made here is fetched from the bundle beside the catalog on the
    # node (sdkmeta.packs_at makes the path whole there).
    url = f"bundle:toolpacks/{m['name']}.bundle" if rec.get("hosted") else rec["url"]
    src = {"kind": "git", "url": url, "commit": _bundle_commit(rec), "fresh_only": True}
    # Its declared downloads (pack format 3), fetched and checked on the
    # node before its steps, which then run with no network where the node
    # can cut it (sdk.sh sdk_declared, sdk_net_cut); the keys it carries
    # for the ones its publisher signs; and, for one whose installer
    # downloads the rest by itself, the sentence that keeps the network for
    # its steps in the cut's place (pack format 5).
    if m.get("fetch"):
        src["fetch"] = m["fetch"]
    if m.get("keyring"):
        src["keyring"] = m["keyring"]
    # One that declares it downloads nothing (an empty list, format 5) is
    # cut as one that declares downloads is.
    if m.get("online"):
        src["online"] = m["online"]
    elif m.get("fetch") or m.get("offline"):
        src["offline"] = True
    # A tool that cannot run from a share, as its manifest says: where a
    # node's store is one, the node keeps it on its own disk.
    if m.get("local_disk"):
        src["local_disk"] = m["local_disk"]
    if m["steps"]:
        src["then"] = [{"run": s} for s in m["steps"]]
    if m.get("verify"):
        src["verify"] = m["verify"]
    # What the install marks executable: a file committed through a
    # forge's web editor has no executable bit, and every run of it was
    # 'Permission denied'. The programs the verbs, the steps and verify run
    # by path, the layout's tool, and whatever is in its bin directories.
    progs = [w[0] for w in [*(v["run"] for v in m["verbs"].values()), *m["steps"], m.get("verify") or [""]]
             if w and w[0].startswith("{dir}/")]
    tool = m["layout"].get("tool")
    if tool and tool != MANIFEST:
        progs.append("{dir}/" + tool)
    src["exec"] = sorted(set(progs))
    src["exec_dirs"] = ["{dir}/" + b for b in m["layout"].get("bin") or []]
    # about is optional in a manifest, and a catalog row without one is not
    # drawn: the label stands in for it.
    row = {"name": m["name"], "label": m["label"], "probe": m["name"], "about": m["about"] or m["label"],
           "platforms": m["platforms"], "layout": m["layout"], "source": src, "terms": m["terms"],
           "maker": m.get("maker") or "", "credits": m.get("credits") or [],
           # Where its maker says what a version changed (the link an update gives).
           **({"notes": m["notes"]} if m.get("notes") else {}),
           "verbs": m["verbs"],
           "pack": {"url": rec["url"], "commit": rec["commit"], "path": rec.get("path", ""), "by": rec.get("by", ""), "at": rec.get("at", 0),
                    "tier": rec.get("tier") or ("here" if rec.get("hosted") else "url"),
                    "guidance": rec.get("guidance", ""),
                    # The agent skills it carries, by name, for its card.
                    **({"skills": m["skills"]} if m.get("skills") else {}),
                    # Made here: a person's own text or archive. A folder of
                    # a repository is kept hosted too, so the nodes take it
                    # from the controller, but it came from where its url
                    # says, and a page that called it made here (every pack
                    # of the catalog, each a folder of it) was wrong.
                    "here": bool(rec.get("hosted")) and str(rec.get("url") or "").startswith(HERE),
                    # What it is (packformat.kind_of), as its manifest says or carries,
                    # and the version of its tool it serves, where it names one.
                    "kind": packformat.kind_of(m), "version": packformat.version_of(m),
                    # It brings a coding agent this install lists with its
                    # agents, switched off or not.
                    "agent": brings_agent(rec),
                    # Switched off for not fitting this AerieOS, and why.
                    "disabled": disabled(rec),
                    # Its recipe was removed: the copies on nodes stay, nothing installs it.
                    "removed": bool(rec.get("removed")),
                    # Whether it carries an icon of its own.
                    "icon": bool(rec.get("icon"))}}
    # A coding agent it offers, for bb-tty and bb-agent-hook on the node,
    # which read it from the bundle's config/toolpacks.json.
    if offers_agent(rec):
        row["agent"] = offers_agent(rec)
    if m.get("system"):
        row["system"] = m["system"]
    if m.get("config"):
        row["config"] = m["config"]
    return row


# Whether a sideloaded pack may offer its agent here: the install's own
# setting (Controller settings, Vetted catalog), which the server sets this
# to; never, for a reader with no settings.
sideload_agents = lambda: False    # noqa: E731
# Whether a pack may be made here from a paste or an upload, with no
# repository behind it: no.
made_here = lambda: False    # noqa: E731


def brings_agent(rec):
    """Whether a pack's coding agent is one this install lists with its
    agents: one the vetted catalog pinned or an official one, since the
    adapter decides what runs in every session of it; or a sideloaded one
    where the install's own setting offers those (somebody trying an agent
    of theirs before submitting it)."""
    m = (rec or {}).get("manifest") or {}
    return bool(m.get("pack_agent")) and (rec.get("tier") in packformat.TIERS or bool(sideload_agents()))


def offers_agent(rec):
    """The coding agent an installed pack offers, its adapter,
    or None: one this install lists (brings_agent), and never one switched
    off for not fitting this AerieOS (disabled)."""
    m = (rec or {}).get("manifest") or {}
    return m.get("pack_agent") if brings_agent(rec) and fits(m) else None


_offered = {"stamp": None, "rows": ()}


def offered_agents():
    """[(name, label, adapter)] for every installed pack that offers a coding
    agent, in name order; read again only when the packs' file changes, since
    every session name is asked of it."""
    # What the file is, looked at once a request (statefile.sig):
    # every session name asks, some two hundred times a status read.
    st = statefile.sig(FILE) if FILE else None
    # ...and again when the install's setting for sideloaded agents turns.
    stamp = (str(FILE), st, bool(sideload_agents())) if st else None
    if stamp is None or stamp != _offered["stamp"]:
        rows = []
        for name, rec in sorted(packs().items()) if stamp is not None else ():
            a = offers_agent(rec)
            if a:
                rows.append((name, rec["manifest"].get("label") or name, a))
        _offered.update(stamp=stamp, rows=tuple(rows))
    return _offered["rows"]


def recipes():
    """Every pack as a catalog row, in name order."""
    return [recipe(r) for _, r in sorted(packs().items())]


def catalog_json():
    """What the bundle carries beside config/toolchains.json, for the nodes:
    "" when no pack was added, so the bundle carries no file for none."""
    rows = recipes()
    return json.dumps({"toolchains": rows}, indent=1, sort_keys=True) if rows else ""
