"""The catalog's format number.

Everything a catalog entry can be (a tool pack's bbtool.json, a Docker
app's bbapp.json, a coding agent's adapter) is written in one format, and
the format has a number. The promise the number keeps:

  - The format only grows. A manifest that is valid at one number is valid
    at every later one, and means what it meant: nothing already in the
    catalog is ever rewritten for something added beside it.
  - A manifest says the number it needs (`format`, 1 when it says none) and
    its entry in the signed index repeats it, so an install knows before it
    fetches anything whether an entry is one it reads.
  - An install too old for an entry says so on the card and adds nothing;
    it never guesses at a format it has not met.
  - An entry whose pack moved to a newer format keeps the pin of the
    manifest written in each earlier one a listed release still reads
    (`older`), and an install is offered the newest pin it reads (pin_for,
    below), with nothing said of the ones past it.
  - What a manifest can name but not describe (a source kind, a version
    resolver, a named hook shape, an app's blanks, a service's kind) is a
    primitive, written down in docs/tool-packs.md. A new primitive is a new
    number, never a change to an old one.

The framework's version is two numbers (a version of
the catalog's own, moved whenever the framework changes), written X.Y:

  - X is the format above: it moves when an install that does not read it
    could not run the entry at all, and such an install hides the entry
    with what it needs.
  - Y moves when something is added that an install from before it simply
    leaves out, the rest meaning what it meant (a sign-in's flow, without
    which the agent signs in in its terminal; who a tool is by). An entry
    that uses it is still taken by every install that took it before. Y
    never goes back: 2.1 is followed by 2.2, or by 3.2 when X moves.

A manifest says both: `format`, the least X an install must read to run it
(a whole number, which is all a release from before the second number
takes there), and `framework`, the version it is written for ("2.1"), in
a key of its own beside it. What a manifest uses must be in the version it
says (needs, below), so the number an author reads off a manifest is what
an install has to know to do all of it.

What an entry's downloads are held to is the format's too, one mechanism
for a row AerieOS ships and for anybody's pack (pin_refused to held,
below): the shapes of a pin, a declared download, the keys an entry
carries and the sentence of an installer that keeps the network, and the
one word a card says of the whole, worked out from the entry alone.

unit/test_packformat.py holds the kept manifests of every number
(unit/packformat/N/) to this build, and `aerie lint` holds the ones a
release shipped unchanged, as it holds a shipped migration.

No imports from the rest of the dashboard: the catalog's own check loads
this beside toolpacks.py from a checkout of any release.
"""
import os
import re

# The number this build reads, and every one before it.
FORMAT = 8
# ...and the framework's second number, which this build reads up to: what
# was added since that an earlier build leaves out. It never resets.
MINOR = 13
VERSION = f"{FORMAT}.{MINOR}"
# What each second number added, by the version that brought it.
ADDED = {
    (2, 1): "a coding agent's sign-in described as data (signin.flow), so the page runs it; who a tool is by (maker), "
            "and each maker's tool where a pack carries several (credits)",
    (2, 2): "a sign-in whose program ends by itself once signed in (signin.flow.ends exit), whose link may start in "
            "more than one way (signin.flow.url as a list), that says where who is signed in is read (signin.flow.who), "
            "and whose sign-out takes keys out of a settings file (signin.flow.forget)",
    (5, 3): "a tool that cannot run from a network share saying so in a sentence (install.local_disk, a shipped row's "
            "source.local_disk), which a node whose toolchain store is a share keeps on its own disk",
    (5, 4): "a coding agent that cannot be told which aerie verbs need no asking saying why in a sentence "
            "(agent.allow.says beside how none), which its page on Installed shows",
    (5, 5): "what an entry is said in one word (kind: agent, toolchain, pack, service or app), which every surface reads "
            "in place of working it out from how the entry was delivered; and what each version it has served changed, "
            "kept beside its manifest (history.json) and shown when a person updates, with where its maker's notes for a "
            "version are (notes)",
    (7, 6): "a coding agent that says how its shell tool runs a command in the background (agent.hooks.background), so the "
            "rule that keeps a long run out of the foreground is held for it, where an agent that does not say is only told; "
            "and its own tools that keep its list of what it is doing (agent.hooks.plan), which a session held while AerieOS "
            "is away may still use; and what its pane's title and its input box show (agent.title: the marks of working and "
            "waiting and the words of a title with no task; agent.pasted: the placeholder for a long line typed in)",
    (7, 7): "a coding agent whose conversation log is written one row a step (agent.log steps: a person's input, the "
            "model's reply with its tool calls, and each call's result after it, as Gemini's Antigravity writes them), "
            "so its conversations are listed and resumed",
    (7, 8): "a coding agent whose resume words name the session's tree ({tree} in agent.launch.resume.args), for a "
            "program that otherwise asks at the keyboard which directory a conversation recorded in another goes on "
            "in, as Codex CLI does when a conversation moves between a person's sessions",
    (7, 9): "a coding agent whose program goes on with a conversation only in the tree it was recorded in "
            "(agent.launch.resume.same_tree), which Resume then opens in that tree's session and in no other; and an "
            "index whose pins carry their proofs (proofs, a pin's proof, an entry's proven pin), read so that a pin "
            "nobody has proven is not listed",
    (7, 10): "a toolchain or a tool pack that shows itself working (use: up to four real uses of it, each the files it "
             "starts from, the words it runs and what it prints, run in an empty folder of a session after the install), "
             "where its verify says only that it is there; and a Docker app that says how to tell it is working (check: "
             "the port, the path and the statuses that mean it answers, a port that takes a connection, or a sentence "
             "for one that answers nothing)",
    (7, 11): "agent skills (skills: the folders a pack carries that each hold a SKILL.md, by name, which a session of any "
             "coding agent finds among its own skills on a space with the pack switched on, kept out of the space's "
             "tree); and where a coding agent reads skills from (agent.skills.dir, a folder under the account's home)",
    (8, 12): "a coding agent whose program is given its own tree alone and has a setting that lets it work past it "
             "(agent.elsewhere: the option its settings go after and the settings), which a session of a space of "
             "several repositories starts with; and one that keeps the same sign-in in a second file as well "
             "(agent.signin.also), removed once the first is sealed and on a sign-out",
    (8, 13): "a coding agent whose hooks have no word for its own question and whose pane's title does (agent.asking: the "
             "marks its title starts with while it waits for an answer), so the session reads as asking and the bell says so",
    (8, 14): "a coding agent whose program reads its kept sign-in only where a file of its own stands beside it "
             "(agent.signin.present: the files it wants there, each made empty before it is asked or run)",
}
# What each number added, for the docs and for a person reading a refusal.
FORMATS = {
    1: "tool packs (install steps, layout, verbs, config), Docker apps, and a coding agent whose hooks are one of the named shapes "
       "(grouped or flat, snake or camel): what 0.9.0's first releases read",
    2: "a coding agent that describes its own hook protocol (hooks.document, hooks.payload as paths, hooks.answers), "
       "prompt_fires, the start event, and the briefing and the allow list handed over by hook",
    3: "declared downloads (install.fetch): every file an install takes from somewhere else, each with its address and "
       "its sha256, fetched and checked by AerieOS before the install steps run, which then run with no network",
    4: "a Docker app that declares its own fields (fields: each the variable it fills, its label, its kind, a default, a line "
       "of help and whether it is required) in place of the six blanks every app shared, one that runs on the machine's own "
       "network (network: host), and one marked as going (going: what to install in its place)",
    5: "every download held to something its entry carries: a shipped toolchain's download pinned (checksum pin: the version "
       "and the sha256 of the exact file), declared downloads for every kind of source, one named for a platform (platform) "
       "or held by its publisher's signature (signed) under a key the entry carries (keyring), an installer that keeps "
       "the network, with the sentence that says what it downloads by itself (online), and a pack's word that it "
       "downloads nothing (an empty install.fetch), which cuts its steps from the network; and how a newer pin is found, "
       "read by the tool that proposes one and by no install: a pin's found, a declared download's version, track and found, "
       "a repository's track and the tag its commit is fetched under, and the resolvers match, git-tag and git-branch; "
       "and what a package manager installs held the same way: what the entry asks pip or npm for (lock), resolved by that "
       "tool to exact files that are each a declared download, with the small files an install of them reads carried by a "
       "shipped row itself (files); and a coding agent's install held the same way (agent.install's fetch, keyring, online and "
       "steps in the place of script): its downloads declared, and its steps run from them, never a line a shell reads; "
       "and a container image held the same way: every image a Docker app's compose names carrying the digest of what is "
       "pulled (name:tag@sha256:...), and the images one of AerieOS's own services runs named so in its entry (images)",
    6: "a coding agent that says how it is launched in the words AerieOS's own agents are said in (agent.launch: the words after "
       "its program, how a model and an effort are picked, what its environment carries, how it takes the briefing, how a "
       "conversation goes on or is resumed by its id, how it is known an account is signed in, how its trust-this-folder "
       "question is answered), with what stands beside that (efforts, model_from, state_from, log, page, mcp, plugins) and "
       "where its hooks file lives (hooks.home_env, home, keep, log), its name carrying the product's word as {slug}; and a toolchain somebody packs (kind toolchain) that "
       "names no verb, its programs on a session's PATH being all it adds",
    7: "one of AerieOS's own coding agents written as anybody's is: a whole pack, installed by its own declared downloads and "
       "steps into a node's toolchain store (install and layout at its top, where an earlier one carried a recipe of its own "
       "under agent.install and named the jobs that installed and signed it in), its agent said in the words every pack's is, "
       "with the folder its conversations are kept in (transcripts.dir) standing alone where its log is found another way; and, "
       "for any coding agent, what a session's view keeps for it (agent.launch.view: a folder of its own under /tmp that a session "
       "started again finds where it was, and a folder under its own that each view has for itself)",
    8: "a pack that is its agent skills alone (kind skills): it names no verb and installs nothing but its own files, where "
       "an AerieOS from before it knows no such kind and would refuse the manifest, so the manifest says this number and "
       "that AerieOS says it needs a later one; a toolchain or a tool pack that carries skills beside its tools stays "
       "in the format it was written in",
}
# The format a pack of kind skills says: the first that knows the kind.
SKILLS_FORMAT = 8
# The format the pack builder writes on a blank form of any other kind: the
# newest that kind can need, so an AerieOS that reads it is not turned away
# by a number the pack has no use for.
WRITTEN_FORMAT = 7


# The keys a manifest carries that this build reads are KEYS (below), at
# every level. A key at the top or in an object that takes keys freely that
# is not one of them is passed over, never refused: that is how the
# framework's second number adds one that an earlier AerieOS leaves out.
# So that a misspelled key is not passed over in silence, a manifest's check
# names each one it did not read by its dotted path (unread); and so that a
# maker can keep notes of their own in a manifest for good, a key that
# starts with `x-` is theirs, at any level: never read, never named, and
# never a key a later format takes.
OWN_PREFIX = "x-"


def unread(doc):
    """The keys of a manifest this build does not read, at every level, in
    the order they are written, each by its dotted path (agent.hooks.
    prompt_fires; a list's item by its place from 1, install.fetch[2].url):
    a key of a later version of the framework, or a slip of the hand. A key
    at the top is its bare name, as a build that read the top alone said
    it. Not a maker's own (x-...), which are nobody's to read, and nothing
    inside an object the tool itself writes (a template, a variable's
    name), which KEYS marks as the manifest's own."""
    out: list = []
    if isinstance(doc, dict):
        _unread_in(doc, KEYS, "", out)
    return out


def _unread_in(v, part, path, out):
    """unread's walk: `v` held to `part` of KEYS, at `path`."""
    if isinstance(v, list) and isinstance(part, list):
        for i, item in enumerate(v):
            _unread_in(item, part[0], f"{path}[{i + 1}]", out)
    elif isinstance(v, dict) and isinstance(part, dict):
        for k, x in v.items():
            if not isinstance(k, str) or k.startswith(OWN_PREFIX):
                continue
            at = f"{path}.{k}" if path else k
            if ANY in part:
                _unread_in(x, part[ANY], at, out)
            elif k in part:
                _unread_in(x, part[k], at, out)
            else:
                out.append(at)


def keys_of(path):
    """The keys KEYS knows of the object at a dotted path (agent.launch),
    in the order they are written there: what a validator holds that object
    to. () for a path KEYS does not lay out as an object."""
    part = KEYS
    for step in path.split(".") if path else []:
        part = part[0] if isinstance(part, list) and part else part
        part = part.get(step) if isinstance(part, dict) else None
    part = part[0] if isinstance(part, list) and part else part
    return tuple(part) if isinstance(part, dict) and ANY not in part else ()


# The keys that are going: {key: what to write in its place, a sentence
# with no full stop}, a key at the top of a manifest or one inside it as a
# dotted path (agent.model_flag).
# One is marked here, in docs/tool-packs.md (Retiring a key) and so by the
# catalog's check, for at least one minor release before the major release
# that stops reading it, and a manifest that says one is taken whole
# meanwhile. None is going today.
DEPRECATED: dict = {}


def deprecated(doc):
    """[(key, what to write in its place)] for each key a manifest says
    that is marked as going (DEPRECATED), in the order they are marked."""
    out = []
    for key, instead in DEPRECATED.items():
        at, there = doc, True
        for part in key.split("."):
            there = isinstance(at, dict) and part in at
            if not there:
                break
            at = at[part]
        if there:
            out.append((key, instead))
    return out


# Who stands behind a catalog entry, as the signed index says it (`tier`)
# and as a person reads it (Packaged by Aerie,
# Verified and Vetted, in place of official and vetted, which did not say
# who made what; Packaged, not Built, since the tool itself is somebody
# else's and the card names them: maker_of below):
#   official  one of AerieOS's own shipped rows, as a pack   Packaged by Aerie
#   aerie     a pack AerieOS's maintainers wrote             Packaged by Aerie
#   verified  a verified vendor's own pack, a shorter list   Verified
#   vetted    anybody's pack the maintainers reviewed        Vetted
# The words in a manifest and an index are stored ones and stay; a word this
# build has not met is read as vetted, the least any signed entry is, which
# is how a release from before `aerie` and `verified` reads them too.
TIERS = ("official", "aerie", "verified", "vetted")
TIER_WORDS = {"official": "Packaged by Aerie", "aerie": "Packaged by Aerie", "verified": "Verified", "vetted": "Vetted"}


def tier_of(word):
    """A signed entry's tier as this build keeps it."""
    return word if word in TIERS else "vetted"


# What an entry is, said once and read by every surface (the Library's
# shelf and card, the Update press, the bell's updates, Installed, the
# briefing): one of five words, and never worked out from how the entry was
# delivered, so a coding agent that comes as a pack is a coding agent
# everywhere a shipped one is.
#   agent      a coding agent a session runs
#   toolchain  a compiler, an SDK or a runtime that sessions build with
#   pack       a tool pack: tools and verbs for sessions
#   service    something AerieOS runs for the spaces
#   app        a Docker app
# A manifest says it in `kind` (an extra, framework 5.5). What it carries
# decides three of them, and a word that disagrees is refused: an agent
# block is an agent, a service block a service, a bbapp.json an app. Between
# toolchain and pack the author chooses. A manifest that says none reads as
# it did: a shipped row's pack is a toolchain, any other a tool pack. The
# index entry repeats the word in its own `kind`, where a build from before
# reads any word but app and service as a pack.
KINDS = ("agent", "toolchain", "pack", "skills", "service", "app")
KIND_WORDS = {"agent": "coding agent", "toolchain": "toolchain", "pack": "tool pack", "skills": "skills pack",
              "service": "service", "app": "Docker app"}
# The kinds that come as a pack's manifest an install keeps and installs on
# a node: how one is fetched, kept and updated, which is not what it is.
PACKED = ("agent", "toolchain", "pack", "skills")


def kind_carried(doc, app=False):
    """The kind a manifest's own blocks make it, or "": `app` is the
    caller's word that the document is a Docker app's bbapp.json. A manifest
    as toolpacks.validate keeps it carries a pack's agent as pack_agent."""
    if app:
        return "app"
    if not isinstance(doc, dict):
        return ""
    if isinstance(doc.get("service"), dict):
        return "service"
    if isinstance(doc.get("agent"), dict) or doc.get("pack_agent"):
        return "agent"
    return ""


def kind_of(doc, app=False):
    """What an entry is, one of KINDS: read from a manifest (as written or
    as kept), or from an index entry, which says the word itself (`agent`
    true and an agent's install_rev being how an entry from before 5.5 says
    a coding agent)."""
    carried = kind_carried(doc, app)
    if carried or not isinstance(doc, dict):
        return carried or "pack"
    if doc.get("kind") in KINDS:
        return doc["kind"]
    if doc.get("agent") is True or doc.get("install_rev"):
        return "agent"
    return "toolchain" if isinstance(doc.get("shipped"), dict) or doc.get("shipped_rev") else "pack"


def packed(doc):
    """Whether an entry comes as a pack's manifest (PACKED)."""
    return kind_of(doc) in PACKED


def kind_refused(doc, app=False):
    """Why a manifest's `kind` is not one it can say, or "": a word outside
    the five, or one that is not what the manifest carries."""
    said = doc.get("kind") if isinstance(doc, dict) else None
    if said is None:
        return ""
    if said not in KINDS:
        return f"kind is one of {', '.join(KINDS)}"
    carried = kind_carried(doc, app)
    if carried and said != carried:
        return f"kind {said} on a manifest that carries a {KIND_WORDS[carried]}: it says kind {carried}, or leaves kind out"
    if not carried and said in ("agent", "service", "app"):
        return (f"kind {said} is said by what a manifest carries (an agent block, a service block, a Docker app's bbapp.json), "
                "and this one carries none: it says toolchain or pack, or leaves kind out")
    if said == "skills" and not isinstance(doc.get("skills"), list):
        return "kind skills is a pack that carries skills, and this one lists none under skills"
    return ""


# Agent skills: folders a pack carries that each
# hold a SKILL.md, the written procedure a coding agent loads when a task
# calls for it. A manifest lists them by name under `skills`,
# [{name, path, about}]: the name a session invokes it by (and its folder's
# name where the agent reads skills), the folder inside the pack as it is
# installed, and one line a person reads on its card. Listed, never
# discovered: what a maintainer vetted is what a session is given. Any pack
# may carry them beside its tool; one that carries nothing else says kind
# skills and needs no verbs.
SKILL_NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
SKILL_NAME_MAX = 64
SKILLS_MOST = 64
SKILL_ABOUT_MAX = 200
# The names of the skills AerieOS ships all start so, and no pack's does:
# a session finds one skill under a name, and which is never in question.
SKILL_OWN_PREFIX = "aerie-"
# What whoever packaged a skill tells a session about using it here: a
# paragraph, put at the head of the copy a session reads and marked as theirs.
SKILL_NOTE_MAX = 600
SKILL_PATH = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,63}(/[A-Za-z0-9_][A-Za-z0-9._-]{0,63}){0,5}")
SKILL_FILE = "SKILL.md"


def skills_checked(raw, what="skills"):
    """A manifest's `skills` held to its shape: (clean, errors)."""
    if not isinstance(raw, list) or not 1 <= len(raw) <= SKILLS_MOST or not all(isinstance(k, dict) for k in raw):
        return [], [f"{what} lists 1 to {SKILLS_MOST} skills, each {{name, path, about, note}}: name and path in every one"]
    out, errors, seen = [], [], set()
    for i, k in enumerate(raw, 1):
        at = f"{what} {i}"
        name, path = k.get("name"), k.get("path")
        if not isinstance(name, str) or len(name) > SKILL_NAME_MAX or not SKILL_NAME.fullmatch(name):
            errors.append(f"{at}: name is the skill's own name, lowercase letters, digits and single hyphens, up to {SKILL_NAME_MAX} characters")
            name = ""
        elif name in seen:
            errors.append(f"{at}: {name} is listed twice")
        elif name.startswith(SKILL_OWN_PREFIX):
            errors.append(f"{at}: a name that starts {SKILL_OWN_PREFIX} is one of AerieOS's own skills; a pack's skill takes another")
        seen.add(name)
        if not isinstance(path, str) or not SKILL_PATH.fullmatch(path) or ".." in path.split("/"):
            errors.append(f"{at}: path is the skill's folder inside the pack as it is installed, plain names under it, "
                          f"the folder that holds its {SKILL_FILE}")
            path = ""
        elif name and path.rsplit("/", 1)[-1] != name:
            errors.append(f"{at}: path ends in the skill's own name ({name}), which is what its folder is called where an agent reads it")
            path = ""
        about = " ".join(k["about"].split()) if isinstance(k.get("about"), str) else ""
        if k.get("about") is not None and (not 1 <= len(about) <= SKILL_ABOUT_MAX or not about.isprintable()):
            errors.append(f"{at}: about says what the skill is for, one line of up to {SKILL_ABOUT_MAX} characters")
            about = ""
        note = " ".join(k["note"].split()) if isinstance(k.get("note"), str) else ""
        if k.get("note") is not None and (not 1 <= len(note) <= SKILL_NOTE_MAX or not note.isprintable()):
            errors.append(f"{at}: note says how the skill is used on AerieOS, one paragraph of up to {SKILL_NOTE_MAX} characters")
            note = ""
        odd = sorted(set(k) - {"name", "path", "about", "note"})
        if odd:
            errors.append(f"{at}: {odd[0]} is no key of a skill: name, path, about and note are")
        if name and path:
            out.append({"name": name, "path": path, **({"about": about} if about else {}), **({"note": note} if note else {})})
    return (out if not errors else []), errors


# Who a tool is by: the organization or the person
# that makes it, as its manifest, its index entry or its shipped row says in
# `maker`, a short line of plain words drawn on its card beside the tier. A
# pack of several makers' tools is by AerieOS and names each under
# `credits`, [{name, maker}], which its Details page lists. An extra: a
# build from before it leaves both out.
MAKER_MAX, CREDITS_MAX = 60, 24


def _line(v):
    """A name as a card draws it: one line of printable words, or ""."""
    s = " ".join(str(v).split()) if isinstance(v, str) else ""
    return s if s and len(s) <= MAKER_MAX and s.isprintable() and not any(c in s for c in "<>{}\\") else ""


def maker_of(doc):
    """Who the tool is by, as `doc` says it, or "" where it says nobody or
    says it in a way a card would not draw."""
    return _line(doc.get("maker")) if isinstance(doc, dict) else ""


def credits_of(doc):
    """[{name, maker}] for the tools a pack of several makers' carries, each
    a line; a row that names no tool is left out."""
    rows = doc.get("credits") if isinstance(doc, dict) else None
    out = []
    for c in rows if isinstance(rows, list) else []:
        name = _line(c.get("name")) if isinstance(c, dict) else ""
        if name:
            out.append({"name": name, "maker": _line(c.get("maker"))})
    return out[:CREDITS_MAX]


# What a catalog entry is about, beyond its kind
# (a fixed list the catalog keeps, not tags anybody writes): each index entry
# names one to three of these keys in `topics`, the catalog's check refuses
# any other word, and the Library's Topic pulldown offers them in this order.
# A key is never renamed or taken back, only added to: an install reads the
# ones it knows and leaves out the rest, as a build from before topics does.
TOPICS = {
    "languages": "Languages and SDKs", "mobile": "Mobile", "web": "Web", "databases": "Databases",
    "ai": "AI and models", "media": "Media", "home": "Home and IoT", "files": "Files and backup",
    "network": "Networking", "security": "Security", "devtools": "Dev tools", "monitoring": "Monitoring",
    "productivity": "Productivity", "documents": "Documents",
}
TOPICS_MOST = 3


def topics_of(doc):
    """The topics an index entry names that this build knows, in its own
    order, three at most; [] where it names none."""
    got = doc.get("topics") if isinstance(doc, dict) else None
    out = []
    for t in got if isinstance(got, list) else []:
        if isinstance(t, str) and t in TOPICS and t not in out:
            out.append(t)
    return out[:TOPICS_MOST]


def topics_refused(doc):
    """Why an index entry's topics are not the catalog's, or "": a list of
    one to three keys of TOPICS, none twice. An entry with none is let
    through, so the catalog's older entries pass until they are tagged."""
    got = doc.get("topics") if isinstance(doc, dict) else None
    if got is None:
        return ""
    if not isinstance(got, list) or not 1 <= len(got) <= TOPICS_MOST:
        return f"topics names one to {TOPICS_MOST} of: {', '.join(TOPICS)}"
    bad = [str(t) for t in got if t not in TOPICS]
    if bad:
        return f"topics has {', '.join(bad[:3])}, not one of the catalog's: {', '.join(TOPICS)}"
    if len(set(got)) != len(got):
        return "topics names one twice"
    return ""


# ---- what a download is held to ---------------------------------------------
# Whatever an entry fetches from somewhere else is held to something the
# entry itself carries, the entry being held by the signed catalog or the
# signed release: the sha256 of the exact file (a pin), its publisher's
# signature under a key the entry carries, or a git commit. The shapes
# below are the format's, the same for a row AerieOS ships and for anybody's
# pack, and nothing here knows a vendor: a pin that moves is moved in the
# entry.
#
# A platform as an entry keys what differs by machine: the keys source.url
# takes, "<os>/<arch>" with "<os>/*" for any architecture of a system, and
# linux-musl for a build that is not glibc's.
PLATFORM_KEY = re.compile(r"^(linux|linux-musl|darwin)/(amd64|arm64|\*)$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
PIN_VERSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")
PIN_KEYS = frozenset(("from", "version", "sha256", "found"))
PIN_PLATFORMS = 8

# How a newer pin is found is the entry's own too, written for the tool
# that proposes one (tools/pins.py) and read by nothing at install time: an
# install takes the pin and asks nobody. Two parts, each a primitive by its
# name:
#   how the newest version is found (a row's source.version, a declared
#   download's track, a repository's source.track), by one of these
#   resolvers;
TRACK_RESOLVERS = ("text", "github-release", "node-index", "zig-index", "match", "git-tag", "git-branch")
#   and how the new file's digest is learned from its publisher's own
#   statement without downloading it (`found`), written as a checksum that
#   asks the origin is. Where the publisher states no sha256, the tool
#   downloads the file and hashes it itself.
FOUND_FROM = ("json", "android-repo", "go-json", "none", "file", "github-asset", "zsync", "signature", "zig-index")
# A repository's commit, the tag it may be fetched under, and the
# resolvers that find a commit to pin.
COMMIT = re.compile(r"^[0-9a-f]{40}$|^[0-9a-f]{64}$")
GIT_REF = re.compile(r"^(?!.*\.\.)[A-Za-z0-9][A-Za-z0-9._+/-]{0,99}$")
GIT_RESOLVERS = ("git-tag", "git-branch")


def found_refused(spec, what="its pin's found"):
    """Why `spec` is not how a digest is learned from a publisher's own
    statement, or "": an object written as a checksum that asks the origin
    is, its `from` one of FOUND_FROM."""
    if not isinstance(spec, dict) or spec.get("from") not in FOUND_FROM:
        return f"{what} is how a newer file's digest is learned from its publisher, from one of: {', '.join(FOUND_FROM)}"
    return ""


def track_refused(spec, what="track", among=TRACK_RESOLVERS):
    """Why `spec` is not how a newer version is found, or "": an object
    naming one of the resolvers, written as a row's source.version is."""
    if not isinstance(spec, dict) or spec.get("resolver") not in among:
        return f"{what} is how a newer version is found, by one of: {', '.join(among)}"
    return ""


def pin_refused(ck):
    """Why a row's source.checksum is not a pin as the format writes one,
    or "": {"from": "pin", "version": the version the file is (left out for
    a download with none in its address), "sha256": the digest of the exact
    file, 64 hex digits, or one per platform}. It may say how a newer
    file's digest is learned (`found`), which no install reads."""
    if not isinstance(ck, dict) or ck.get("from") != "pin":
        return "its checksum is no pin"
    if set(ck) - PIN_KEYS:
        return f"its pin names {', '.join(sorted(set(ck) - PIN_KEYS))}: a pin is from, version and sha256, and may say found"
    v = ck.get("version")
    if v is not None and not (isinstance(v, str) and PIN_VERSION.fullmatch(v)):
        return "its pin's version is not a version: up to 64 of letters, digits, dot, dash, plus and underscore"
    if ck.get("found") is not None and found_refused(ck["found"]):
        return found_refused(ck["found"])
    sha = ck.get("sha256")
    if isinstance(sha, str):
        return "" if SHA256.fullmatch(sha) else "its pin's sha256 is not 64 hex digits, in lower case"
    if not isinstance(sha, dict) or not 1 <= len(sha) <= PIN_PLATFORMS:
        return "its pin's sha256 is the digest of the file, or one per platform"
    for plat, digest in sha.items():
        if not (isinstance(plat, str) and PLATFORM_KEY.fullmatch(plat)):
            return f"its pin names a digest for {str(plat)[:40]}, which is no platform AerieOS names"
        if not (isinstance(digest, str) and SHA256.fullmatch(digest)):
            return f"its pin's sha256 for {plat} is not 64 hex digits, in lower case"
    return ""


# The pack format that brought the parts below (and the pin above): an
# install that does not read it could not run an entry that uses them.
HELD_FORMAT = 5
# A declared download: how many an entry may name, the address it is fetched
# from (https and nothing else) and the file inside the entry's directory
# it is kept as. The number is what a package manager's set asks for (lock,
# below): a tool with a few hundred packages under it declares each one.
FETCH_MAX = 256
HTTPS = re.compile(r"^https://[A-Za-z0-9.-]{1,253}(:\d{1,5})?/[\x21-\x7e]{0,1900}$")
REL = re.compile(r"^(?!/)(?!.*(?:^|/)\.\.?(?:/|$))[A-Za-z0-9._/-]{1,200}$")
# The keys a declared download carries are KEYS' (FETCH_KEYS, below).
# A publisher's keys an entry carries: a few, each an armored public key
# under a plain file name, which a signature's `keys` names.
KEY_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
KEYRING_MOST, KEY_MAX = 4, 32 * 1024
ARMOR = ("-----BEGIN PGP PUBLIC KEY BLOCK-----", "-----END PGP PUBLIC KEY BLOCK-----")
# The sentence an installer that keeps the network says of itself.
ONLINE_MAX = 300


def platforms_meet(a, b):
    """Whether two downloads, each for the platform it names (none: every
    one), can both be for one machine."""
    if not a or not b:
        return True
    (ao, _, aa), (bo, _, ba) = a.partition("/"), b.partition("/")
    return ao == bo and (aa == ba or "*" in (aa, ba))


def fetch_checked(raw, what="install.fetch", reserved=()):
    """An entry's declared downloads held to their shape: (clean, errors,
    new). Each is {url, to} with exactly one of sha256 (the digest of what
    the address answers) and signed ({sig, keys}: its publisher's detached
    signature and the name of the keys it is checked with), and may name
    the platform it is for. A file is kept once for a machine: two for
    platforms that cannot meet may share a name. `clean` keeps sha256 as ""
    on a signed one, so every row has the three keys format 3 gave it;
    `new` names what of format 5 they use, for the manifest's number.
    `reserved` are file names an entry may not write over.

    From format 5 a download may say the version it is (`version`), which
    fills {version} in its address and its signature's, never in the name
    it is kept as: the steps read one path whatever the version, so a pin
    that moves changes the version and the digest and nothing else. Beside
    it, for the tool that proposes a newer pin and for no install, how a
    newer version is found (`track`) and how its digest is learned
    (`found`)."""
    if not isinstance(raw, list) or len(raw) > FETCH_MAX:
        return [], [f"{what} lists up to {FETCH_MAX} downloads, each {{url, sha256, to}}"], set()
    clean, errors, new = [], [], set()
    for i, f in enumerate(raw):
        # One sentence: what each key is, and what format 5 adds, is the
        # doc's to say (docs/tool-packs.md, Declared downloads).
        said = f"{what} {i + 1} is {{url, sha256, to}}, each named once, as Declared downloads in docs/tool-packs.md writes one"
        if not isinstance(f, dict) or set(f) - FETCH_KEYS:
            errors.append(said)
            continue
        url, to, plat = f.get("url"), f.get("to"), f.get("platform")
        sha, signed = f.get("sha256") or None, f.get("signed")
        version, track, found = f.get("version"), f.get("track"), f.get("found")
        ok = isinstance(url, str) and HTTPS.fullmatch(url) and isinstance(to, str) and REL.fullmatch(to) and to not in reserved
        ok = ok and (sha is None) != (signed is None)
        ok = ok and (sha is None or (isinstance(sha, str) and SHA256.fullmatch(sha)))
        ok = ok and (signed is None or (isinstance(signed, dict) and set(signed) == {"sig", "keys"}
                                        and isinstance(signed["sig"], str) and HTTPS.fullmatch(signed["sig"])
                                        and isinstance(signed["keys"], str) and KEY_NAME.fullmatch(signed["keys"])))
        ok = ok and (plat is None or (isinstance(plat, str) and PLATFORM_KEY.fullmatch(plat)))
        ok = ok and not any(c["to"] == to and platforms_meet(c.get("platform"), plat) for c in clean)
        if not ok:
            errors.append(said)
            continue
        # The version it is, and how a newer one is found.
        named = "{version}" in url or (isinstance(signed, dict) and "{version}" in signed["sig"])
        if version is not None and not (isinstance(version, str) and PIN_VERSION.fullmatch(version)):
            errors.append(f"{what} {i + 1}'s version is not a version: up to 64 of letters, digits, dot, dash, plus and underscore")
            continue
        if named and version is None:
            errors.append(f"{what} {i + 1} has {{version}} in its address and says no version to fill it with")
            continue
        if track is not None and (track_refused(track, f"{what} {i + 1}'s track") or version is None):
            errors.append(track_refused(track, f"{what} {i + 1}'s track")
                          or f"{what} {i + 1} says track and no version: a download with no version has nothing to track")
            continue
        if found is not None and (found_refused(found, f"{what} {i + 1}'s found") or signed is not None):
            errors.append(found_refused(found, f"{what} {i + 1}'s found")
                          or f"{what} {i + 1} says found and is held by a signature: there is no digest to learn")
            continue
        row = {"url": url, "sha256": sha or "", "to": to}
        if plat:
            row["platform"] = plat
            new.add("platform")
        if signed:
            row["signed"] = {"sig": signed["sig"], "keys": signed["keys"]}
            new.add("signed")
        for key, v in (("version", version), ("track", track), ("found", found)):
            if v is not None:
                row[key] = v
                new.add(key)
        clean.append(row)
    return clean, errors, new


def download_address(f, key="url"):
    """A declared download's address as it is fetched: {version} filled
    with the version the entry says it is. `key` "sig" answers its
    signature's the same way."""
    signed = f.get("signed") if isinstance(f.get("signed"), dict) else {}
    text = str((signed.get("sig") if key == "sig" else f.get("url")) or "")
    return text.replace("{version}", f["version"]) if isinstance(f.get("version"), str) else text


def fits_machine(plat, machine):
    """Whether a download named for `plat` is one a machine that is
    `machine` ("<os>/<arch>") fetches: one that names none is everybody's,
    and a machine that has not said what it is is not judged."""
    return not plat or not machine or plat == machine or plat == machine.partition("/")[0] + "/*"


def downloads_said(fetch, machine=""):
    """An entry's declared downloads as a page reads them, each the same
    seven keys, all strings: `to` (the file it is kept as), `url`, `held`
    (how it is held: "sha256" or "signed"), `sha256` (the digest, "" on a
    signed one), `keys` and `sig` (the name of the keys a signed one is
    checked with and its signature's address, "" otherwise) and `platform`
    (the one it is for, "" for every one). `fetch` is the list as a
    manifest, the validator or a row's source has it; with `machine`, the
    downloads that machine fetches alone. An address is the one fetched,
    its {version} filled with the version the entry says (download_address)."""
    out = []
    for f in fetch if isinstance(fetch, list) else []:
        if not isinstance(f, dict) or not f.get("url"):
            continue
        signed = f.get("signed") if isinstance(f.get("signed"), dict) else {}
        sha = f["sha256"] if isinstance(f.get("sha256"), str) and SHA256.fullmatch(f["sha256"]) else ""
        plat = f["platform"] if isinstance(f.get("platform"), str) else ""
        if not fits_machine(plat, machine):
            continue
        how = "sha256" if sha else "signed" if signed.get("keys") else ""
        out.append({"to": str(f.get("to") or "")[:200], "url": download_address(f)[:2000], "held": how, "sha256": sha,
                    "keys": str(signed.get("keys") or "")[:64] if how == "signed" else "",
                    "sig": download_address(f, "sig")[:2000] if how == "signed" else "", "platform": plat[:40]})
    return out[:FETCH_MAX]


def keyring_checked(raw, what="install.keyring"):
    """The publisher's keys an entry carries, held to their shape: (clean,
    errors). {name: an armored public key}: a few, each under a plain file
    name and no larger than a key is."""
    said = (f"{what} maps up to {KEYRING_MOST} plain file names to a publisher's armored public key "
            f"({ARMOR[0]} ...), each at most {KEY_MAX // 1024} KB")
    if not isinstance(raw, dict) or not 1 <= len(raw) <= KEYRING_MOST:
        return {}, [said]
    for name, key in raw.items():
        text = key.strip() if isinstance(key, str) else ""
        if not (isinstance(name, str) and KEY_NAME.fullmatch(name) and len(text) <= KEY_MAX and text.startswith(ARMOR[0])
                and text.endswith(ARMOR[1]) and all(c.isprintable() or c in "\r\n" for c in text) and text.isascii()):
            return {}, [said]
    return {name: key.strip() + "\n" for name, key in raw.items()}, []


def online_checked(raw, what="install.online"):
    """The sentence an installer that keeps the network says, held to its
    shape: (sentence, errors). One line of plain words: what it downloads
    by itself, and from where."""
    text = " ".join(raw.split()) if isinstance(raw, str) else ""
    if not (8 <= len(text) <= ONLINE_MAX and text.isprintable() and not any(c in text for c in "<>{}\\")):
        return "", [f"{what} is one sentence of up to {ONLINE_MAX} plain characters: what its installer downloads by itself, and from where"]
    return text, []


def local_disk_checked(raw, what="install.local_disk"):
    """The sentence of a tool that cannot run from a network share, held to
    its shape: (sentence, errors). One line of plain words, why: a lock a
    share refuses, a database it keeps in its own folder. Where a node's
    toolchain store is a share, the node keeps a tool that says this on its
    own disk, mounted at its place in the store (the agent's
    toolchains.tc_place); one that does not say it stays in the store. An
    install from before it leaves the sentence out."""
    text = " ".join(raw.split()) if isinstance(raw, str) else ""
    if not (8 <= len(text) <= ONLINE_MAX and text.isprintable() and not any(c in text for c in "<>{}\\")):
        return "", [f"{what} is one sentence of up to {ONLINE_MAX} plain characters: why the tool cannot run from a network share"]
    return text, []


# ---- an image a container runs ------------------------------------------------
# A container image is held as a download is, by the digest of what is
# pulled: `name[:tag][@sha256:<64 hex>]`. With a digest, that manifest is
# what a node pulls and runs (a list's digest covers every platform the
# list names), and the tag beside it is what a person reads and what the
# tool that proposes a newer pin asks the registry about. With none, the
# tag is all there is, and the registry may serve another image under it
# tomorrow. From format 5 a Docker app names every image by digest
# (nasapps.check_app), and each of AerieOS's own services does in its
# entry's `images` (images_checked).
IMAGE_REF = re.compile(r"(?P<name>[\w./-]+)(?::(?P<tag>[\w.-]+))?(?:@(?P<digest>sha256:[0-9a-f]{64}))?")
IMAGE_KEY = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
IMAGES_MOST = 12


def image_parts(ref):
    """{name, tag, digest} of an image reference, "" for the part it does
    not say, or None for what is no reference."""
    m = IMAGE_REF.fullmatch(ref) if isinstance(ref, str) else None
    return {k: m.group(k) or "" for k in ("name", "tag", "digest")} if m else None


def image_digest(ref):
    """The digest an image reference carries, or ""."""
    return (image_parts(ref) or {}).get("digest", "")


def image_refused(ref):
    """Why an image reference is held to nothing, or "": it carries the
    digest of what is pulled, or names a tag that is not latest, which is
    what an app from before format 5 and a person's own compose file are
    held to."""
    parts = image_parts(ref)
    if not parts:
        return "is no image reference: name:tag, with @sha256: and the 64 hex digits of its digest where it is held by one"
    if not parts["digest"] and parts["tag"] in ("", "latest"):
        return "is not pinned to a tag (never latest), so an update could change it under you"
    return ""


def image_said(ref):
    """An image reference as a person reads it: its name and tag, never the
    digest it is held by."""
    parts = image_parts(ref)
    if not parts:
        return str(ref or "")[:200]
    return parts["name"] + (f":{parts['tag']}" if parts["tag"] else "")


def images_checked(raw, what="images"):
    """The images an entry of AerieOS's own runs, held to their shape:
    (clean, errors). {key: reference}: each under the name its entry's
    module reads it by, and each with its tag and its digest."""
    said_ = (f"{what} maps up to {IMAGES_MOST} names to the image each is, as name:tag@sha256: and the 64 hex digits "
             "of its digest: the tag is what a person reads, the digest what is pulled")
    if not isinstance(raw, dict) or not 1 <= len(raw) <= IMAGES_MOST:
        return {}, [said_]
    for key, ref in raw.items():
        parts = image_parts(ref)
        if not (isinstance(key, str) and IMAGE_KEY.fullmatch(key) and parts and parts["tag"] and parts["digest"]):
            return {}, [said_]
    return dict(raw), []


IMAGES_SAID = "every image it runs is named by the digest its entry carries"


def images_held(refs):
    """(word, why) for the images an entry runs, as held() answers: pinned
    only when every one carries its digest, open with the first that does
    not."""
    refs = list(refs) if isinstance(refs, (list, tuple)) else []
    if not refs:
        return "open", "its entry names no image"
    for ref in refs:
        if not image_digest(ref):
            return "open", f"{str(ref)[:120]} is named by its tag alone: the registry may serve another image under it"
    return "pinned", IMAGES_SAID


# A compose file's image lines, read and written as text so the file keeps
# its layout and its comments: each `image:` line's value, bare or quoted.
COMPOSE_IMAGE = re.compile(r"^(?P<head>[ \t]+image:[ \t]*)(?P<q>[\"']?)(?P<ref>[^\s\"'#]+)(?P=q)(?P<tail>[ \t]*(?:#.*)?)$", re.M)


def compose_images(text):
    """The image references a compose file's `image:` lines name, in the
    file's order, each once."""
    out = []
    for m in COMPOSE_IMAGE.finditer(str(text or "")):
        if m.group("ref") not in out:
            out.append(m.group("ref"))
    return out


def compose_repinned(text, moved):
    """A compose file with each image reference in `moved` ({old: new})
    written as its new one, on its own line and nowhere else."""
    return COMPOSE_IMAGE.sub(lambda m: m.group("head") + m.group("q") + moved.get(m.group("ref"), m.group("ref")) + m.group("q") + m.group("tail"),
                             str(text or ""))


def service_reach(name, sv):
    """What one compose service asks of the host beyond a container, past
    its binds: [(key, phrase)], each phrase said of the service by name.
    The one reader of it: an app's check (nasapps) refuses what it finds,
    a dev instance's (devapp.risks) puts it before the operator. Read
    from the keys themselves, so `cap_add: [ALL]` is caught beside
    `privileged: true` and a profile loosened under any of its names."""
    sv = sv if isinstance(sv, dict) else {}
    out = []

    def said(key, phrase):
        out.append((key, f"{name} {phrase}"))
    if sv.get("privileged"):
        said("privileged", "runs privileged: root on the host, in effect")
    caps = sorted(c for c in (sv.get("cap_add") or []) if isinstance(c, str))
    if caps:
        said("cap_add", f"takes kernel capabilities: {', '.join(caps)}")
    devs = [d for d in (sv.get("devices") or []) if d]
    if devs:
        shown = ", ".join(str(d.get("source") if isinstance(d, dict) else d) for d in devs[:3])
        said("devices", f"is handed host devices: {shown}" + (" …" if len(devs) > 3 else ""))
    if str(sv.get("pid") or "") == "host":
        said("pid", "shares the host's process namespace")
    if str(sv.get("network_mode") or "") == "host":
        said("network_mode", "is on the host's own network")
    if str(sv.get("userns_mode") or "") == "host":
        said("userns_mode", "shares the host's user namespace")
    # The other namespaces a service can ask for the host's own, and
    # another container's, which is that container's reach under this
    # one's name (the gate read pid, network and userns alone).
    for key, what in (("ipc", "inter-process memory"), ("uts", "hostname"), ("cgroup", "control groups")):
        if str(sv.get(key) or "") == "host":
            said(key, f"shares the host's {what} namespace")
    for key, what in (("network_mode", "network"), ("pid", "processes"), ("ipc", "inter-process memory")):
        val = str(sv.get(key) or "")
        if val.startswith(("container:", "service:")):
            said(key, f"joins the {what} of {val}: that container's reach, under this one's name")
    if sv.get("volumes_from"):
        said("volumes_from", f"takes every volume of {', '.join(str(v) for v in sv['volumes_from'][:3])}: "
                             "whatever that container mounts of the host, this one does")
    if sv.get("device_cgroup_rules"):
        said("device_cgroup_rules", f"is allowed host devices by rule: {', '.join(str(r) for r in sv['device_cgroup_rules'][:3])}")
    if sv.get("sysctls"):
        keys = sv["sysctls"] if isinstance(sv["sysctls"], list) else list(sv["sysctls"])
        said("sysctls", f"sets kernel parameters: {', '.join(str(k) for k in keys[:3])}")
    # Every way of loosening a profile, not the word unconfined alone:
    # labels switched off, a seccomp or AppArmor profile of the file's own.
    loose = [o for o in (sv.get("security_opt") or []) if isinstance(o, str)
             and ("unconfined" in o or o.replace("=", ":").startswith(("label:disable", "seccomp:", "apparmor:", "systempaths")))
             and o.replace("=", ":") != "no-new-privileges:true"]
    if loose:
        said("security_opt", f"drops a security profile: {', '.join(loose)}")
    # A build reaches the host too, before anything runs: the host's
    # network, its ssh agent, a privileged build.
    b = sv.get("build") if isinstance(sv.get("build"), dict) else {}
    if str(b.get("network") or "") == "host":
        said("build", "builds on the host's own network")
    if b.get("ssh"):
        out.append(("build", f"{name}'s build is handed the node's ssh agent or keys"))
    if b.get("privileged") or b.get("entitlements"):
        out.append(("build", f"{name}'s build runs privileged"))
    return out


# ---- what a package manager installs ----------------------------------------
# An install step that runs `pip install` or `npm install` downloads what
# the manager resolves that day, which is held to nothing. So an entry says
# what it asks its manager for as data (`lock`), the tool that proposes a
# pin resolves that to exact files (tools/pins.py, by the manager's own
# resolver), and each file is a declared download of the entry like any
# other: fetched and held to its sha256 by AerieOS before a step runs. The
# step then installs from the directory they landed in, with no index and
# no network. Nothing here is read by an install: a lock is how the set is
# found again, as a download's track is.
#
# A lock owns a directory inside the entry (`to`): every declared download
# kept under it is the lock's, written by the tool and replaced whole when
# the lock moves, and the entry's other downloads are left alone. Beside
# them go the small files the manager installs by (pip's requirements with
# their hashes, npm's package.json and its lock), which a pack keeps in its
# repository and a shipped row carries itself (`files`, below).
#
#   pip   requirements (what pip is asked for, as a requirements file
#         writes each), python (the version it installs for) and `for`: the
#         platforms it is resolved for, each with the resolver's own name
#         for it. Wheels only: a source distribution runs its own code at
#         install, so a package with no wheel for a platform is refused.
#   npm   requirements (what npm is asked for: a name, or name@range).
#         Every package's tarball is a download, one named for a system or
#         a processor for that platform alone.
LOCK_KINDS = ("pip", "npm")
LOCK_KEYS = {"pip": frozenset(("kind", "to", "requirements", "python", "for")), "npm": frozenset(("kind", "to", "requirements"))}
LOCK_MOST, LOCK_REQS = 4, 64
# What a manager is asked for: one line that starts with a name, so it can
# never be read as an option of the resolver's.
REQUIREMENT = re.compile(r"^[A-Za-z0-9@][\x20-\x7e]{0,199}$")
PYTHON = re.compile(r"^3\.\d{1,2}$")
LOCK_TARGET = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
# The small files a shipped row carries into its directory: a few, text,
# and small together. A pack's files are its repository.
FILES_MOST, FILES_MAX = 8, 96 * 1024


def lock_checked(raw, what="install.lock"):
    """What an entry asks a package manager for, held to its shape:
    (clean, errors). A list of up to LOCK_MOST locks, each {kind, to,
    requirements} with what its kind adds, no two of them owning one
    directory or one inside the other."""
    said = (f"{what} lists up to {LOCK_MOST} of {{kind, to, requirements}}: the package manager ({', '.join(LOCK_KINDS)}), the directory inside "
            f"the entry its downloads are kept in, and up to {LOCK_REQS} things it is asked for, each one line that starts with a name; "
            'pip adds python ("3.12") and for ({platform: the resolver\'s name for it})')
    if not isinstance(raw, list) or not 1 <= len(raw) <= LOCK_MOST:
        return [], [said]
    clean = []
    for lk in raw:
        kind = lk.get("kind") if isinstance(lk, dict) else None
        if kind not in LOCK_KINDS or set(lk) - LOCK_KEYS[kind]:
            return [], [said]
        to, reqs = lk.get("to"), lk.get("requirements")
        ok = isinstance(to, str) and REL.fullmatch(to) and isinstance(reqs, list) and 1 <= len(reqs) <= LOCK_REQS
        ok = ok and all(isinstance(r, str) and REQUIREMENT.fullmatch(r) and r == r.strip() for r in reqs)
        ok = ok and not any(to == c["to"] or to.startswith(c["to"] + "/") or c["to"].startswith(to + "/") for c in clean)
        if kind == "pip":
            plats = lk.get("for")
            ok = ok and isinstance(lk.get("python"), str) and PYTHON.fullmatch(lk["python"])
            ok = ok and isinstance(plats, dict) and 1 <= len(plats) <= PIN_PLATFORMS
            ok = ok and all(isinstance(p, str) and PLATFORM_KEY.fullmatch(p) and isinstance(t, str) and LOCK_TARGET.fullmatch(t) for p, t in plats.items())
        if not ok:
            return [], [said]
        clean.append({k: lk[k] for k in ("kind", "to", "requirements", "python", "for") if k in lk})
    return clean, []


def lock_of(locks, to):
    """The lock that owns the file an entry keeps as `to`, or None: the
    one whose directory it is under."""
    for lk in locks if isinstance(locks, list) else []:
        if isinstance(lk, dict) and isinstance(lk.get("to"), str) and str(to).startswith(lk["to"] + "/"):
            return lk
    return None


# ---- the keys the format knows ----------------------------------------------
# Every key a pack's manifest can carry, at every level, said once. Each
# validator holds an object to the keys its part of this tree names
# (keys_of: toolpacks.py, agentwords.py and the checks above), and unread
# names whatever a manifest carries outside it, so nothing a person writes
# is passed over in silence and no second list is kept by hand. A part is
#   None         a value read as it stands: a word, a list of words, or
#                something that is not walked (a shipped row's recipe,
#                toolchains.py's and AerieOS's own; how a newer pin is
#                found, `track` and `found`, whose words are each
#                resolver's and read by the tool that proposes a pin, never
#                by an install; a hook's answer or file, which is the
#                agent's own JSON);
#   {key: part}  an object with these keys, in this order;
#   [part]       a list, each of its items that part;
#   {ANY: part}  an object whose keys are the manifest's own (a verb's
#                name, a variable, a package manager, an image's name),
#                each value that part.
# What a key means, and what it may hold, is its validator's; this is only
# which keys there are. A key is added here in the change that teaches a
# validator to read it, and never taken out while a listed release's
# manifests carry it.
ANY = "*"
OWN = {ANY: None}
# AerieOS's events an agent's own are named for: the guards, and `start`
# (a conversation's start) for one handed the briefing by its hooks.
AGENT_EVENTS = ("pre", "prompt", "stop", "recall", "asking", "start")
# What a hook's answer to one of them is written for.
AGENT_ANSWERS = ("refuse", "pass", "say", "approve")
_CONFIG_FIELD: dict = {"name": None, "label": None, "kind": None, "help": None, "required": None, "scope": None, "env": None,
                       "choices": [{"value": None, "label": None}]}
_CONFIG_FIELD["fields"] = [_CONFIG_FIELD]
KEYS = {
    "name": None, "label": None, "about": None, "format": None, "framework": None, "tier": None, "kind": None,
    "platforms": None, "terms": [{"label": None, "url": None, "accept": None}], "maker": None,
    "credits": [{"name": None, "maker": None}], "touches": {"hosts": None, "root": None}, "works_with": None,
    "install": {
        "steps": None, "verify": None,
        "fetch": [{"url": None, "sha256": None, "to": None, "platform": None, "signed": {"sig": None, "keys": None},
                   "version": None, "track": None, "found": None}],
        "keyring": OWN, "online": None,
        # A lock's keys by its kind are LOCK_KEYS', which lock_checked holds it to.
        "lock": [{k: (OWN if k == "for" else None) for k in ("kind", "to", "requirements", *sorted(set().union(*LOCK_KEYS.values()) - {"kind", "to", "requirements"}))}],
        "local_disk": None,
    },
    "layout": {"bin": None, "env": OWN, "tool": None},
    "system": OWN,
    "verbs": {ANY: {"about": None, "usage": None, "run": None}},
    "guidance": None, "icon": None,
    "config": [_CONFIG_FIELD],
    "notes": {"url": None, "from": None, "file": None},
    "use": [{"about": None, "files": OWN, "run": None, "expect": {"stdout": None}}],
    "skills": [{"name": None, "path": None, "about": None, "note": None}],
    "agent": {
        "name": None, "product": None, "provider": None, "command": None,
        # How it is launched (pack format 6, agentwords.launch_checked)...
        "launch": {
            "base": None, "model_args": None, "model_env": OWN, "effort_args": None, "env": OWN, "env_from": OWN,
            "own_server": None, "hook_trust": {"script": None, "home_env": None, "home": None, "arg": None, "bypass": None},
            "briefing": {"how": None, "flag": None, "args": None, "env": None, "file": None},
            "respawn": {"newest": None, "flag": None, "else": None},
            "first_prompt": {"how": None, "flag": None},
            "signed_in": {"status": None, "out_squeezed": None, "out_starts": None, "here": None, "plan": None, "env": None,
                          "file": None, "field": None, "comments": None},
            "resume": {"args": None, "same_tree": None, "store": {"own": None, "at": None, "find": None, "name": None, "path": None, "put": None,
                                               "only_here": None, "has": None, "bring": None}},
            "trust": {"how": None, "file": None, "table": None, "line": None, "key": None, "comments": None},
            "more_dirs": None,
            "view": {"tmp": None, "own": None},
        },
        # ...or the older words for the same, read as the launch words they are.
        "env": OWN, "briefing": {"how": None, "flag": None, "env": None}, "respawn": None,
        "first_prompt": {"how": None, "flag": None}, "model_flag": None,
        "hooks": {
            "file": None, "shape": None,
            "document": {"under": None, "with": None, "keep": None, "handler": None, "entry": None,
                         "entries": {ev: None for ev in AGENT_EVENTS}},
            "payload": {"session": None, "cwd": None, "tool": None, "input": None, "prompt": None, "stop_active": None,
                        "transcript": None, "call": None, "args": {"command": None, "file": None, "pattern": None}},
            "answers": {ev: dict.fromkeys(AGENT_ANSWERS) for ev in AGENT_EVENTS},
            "events": {ev: None for ev in AGENT_EVENTS},
            "tools": {"shell": None, "edit": None, "grep": None},
            "plan": None, "prompt_fires": None, "background": {"arg": None, "is": None, "most": None},
            "home_env": None, "home": None, "keep": None, "log": {"from": None, "else": None, "under": None, "file": None},
            "matchers": OWN,
        },
        "signin": {
            "login": None, "file": None, "env": None, "also": None, "present": None,
            "flow": {"answers": [{"when": None, "send": None}], "url": None, "prompt": None, "code_after": None, "refused": None,
                     "kept": None, "logout": None, "ends": None,
                     "who": {"file": None, "email": None, "plan": None, "key": None, "key_named": None, "named": None},
                     "forget": {"keys": None, "like": None, "file": None}},
        },
        "allow": {"how": None, "says": None, "rule": None, "flag": None, "file": None},
        "transcripts": {"dir": None, "file": None, "session_key": None},
        "models": None,
        # What stands beside its launch (agentwords.beside_checked).
        "efforts": None, "model_from": None, "state_from": None,
        "title": {"working": None, "waiting": None, "fresh": None}, "asking": {"title": None}, "pasted": None, "log": None,
        "page": {"guards": None, "plugins": None, "extras": None},
        "mcp": {"file": None, "key": None, "table": None},
        "plugins": {"installed": None, "enabled": {"file": None, "key": None}},
        "skills": {"dir": None}, "elsewhere": {"flag": None, "json": OWN},
        # What one of AerieOS's own agents said before pack format 7, with
        # a recipe and jobs of its own: known, so not named, and refused
        # whole by toolpacks.validate in the one sentence it has for that.
        "install": None, "update_job": None, "login_job": None, "logout_job": None, "latest_url": None, "reported": None,
        "state": None, "tool": None, "rev": None, "guards": None,
    },
    "shipped": None,
    "service": {"kind": None},
    "images": OWN,
}
TOP_KEYS = frozenset(KEYS)
FETCH_KEYS = frozenset(keys_of("install.fetch"))


def files_checked(raw, what="source.files"):
    """The small files a shipped row carries, held to their shape: (clean,
    errors). {path: text}: each a file inside the row's directory that
    AerieOS writes before anything of the row runs, never one of its own
    marks or of git's."""
    said = (f"{what} maps up to {FILES_MOST} files inside the row's directory to their text, {FILES_MAX // 1024} KB together: "
            "what a package manager installs by (its requirements, its lock), written before the steps run")
    if not isinstance(raw, dict) or not 1 <= len(raw) <= FILES_MOST:
        return {}, [said]
    for path, text in raw.items():
        ok = isinstance(path, str) and REL.fullmatch(path) and isinstance(text, str)
        ok = ok and not any(part == ".git" or part.startswith(".bb-") for part in path.split("/"))
        ok = ok and all(c.isprintable() or c in "\n\t" for c in text)
        if not ok:
            return {}, [said]
    if sum(len(t.encode()) for t in raw.values()) > FILES_MAX:
        return {}, [said]
    return dict(raw), []


# ---- an entry shown working -----------------------------------------------------
# An install's verify says the tool is there (rustc --version), which is not
# that it can be used (a linker missing, and nothing builds). So a toolchain
# or a tool pack carries its own proof of use, and a Docker app says how to
# tell it is working: both read by the walk that proves an entry on a real
# node, the maintainers' own, and by no install.
#
# `use`, at the top of a bbtool.json (framework 7.10): up to USE_MOST uses,
# each
#
#   {"about": "Compiles and runs a program.",
#    "files": {"main.go": "package main\n..."},
#    "run": ["go", "run", "main.go"],
#    "expect": {"stdout": "42"}}
#
# `about` is one sentence saying what the use shows. `files` (optional) are
# the files it starts from, each a name inside the folder and its text.
# `run` is the words of one command, never a line a shell reads, {dir} the
# pack's own directory as install.verify takes it. `expect` (optional)
# holds what it prints: `stdout`, which the command's standard output must
# equal once the blank space around both is taken off. Each use is run in
# an empty folder of its own, in a session on the node, with that session's
# PATH and the pack's layout.env, and must exit 0.
USE_MOST = 4
USE_ABOUT_MAX = 200
USE_WORDS, USE_WORD_MAX = 32, 400
USE_FILES_MOST, USE_FILES_MAX = 8, 16 * 1024
USE_STDOUT_MAX = 2000
USE_KEYS = ("about", "files", "run", "expect")
USE_PLACEHOLDERS = ("{dir}",)


def _text_ok(v, most):
    """Text a use carries: printable, with its newlines and tabs."""
    return isinstance(v, str) and len(v) <= most and all(c.isprintable() or c in "\n\t" for c in v)


def use_checked(raw, verify=None, what="use"):
    """A manifest's `use` held to its shape: (clean, errors). `verify` is
    the manifest's install.verify as written, which no use may repeat: a
    use shows the tool working, which its verify does not."""
    if not isinstance(raw, list) or not 1 <= len(raw) <= USE_MOST or not all(isinstance(u, dict) for u in raw):
        return [], [f"{what} lists 1 to {USE_MOST} uses of the tool, each {{about, files, run, expect}}: about and run in every one"]
    out, errors, size = [], [], 0
    for i, u in enumerate(raw, 1):
        at = f"{what} {i}"
        about = " ".join(u["about"].split()) if isinstance(u.get("about"), str) else ""
        if not 1 <= len(about) <= USE_ABOUT_MAX or not about.isprintable():
            errors.append(f"{at}: about says what the use shows, one sentence of up to {USE_ABOUT_MAX} characters")
        run = u.get("run")
        if not isinstance(run, list) or not 1 <= len(run) <= USE_WORDS \
                or not all(isinstance(w, str) and w and _text_ok(w, USE_WORD_MAX) for w in run):
            errors.append(f'{at}: run is the words of one command, never a line a shell reads, as ["go", "run", "main.go"]: '
                          f"up to {USE_WORDS} words of up to {USE_WORD_MAX} characters each")
            run = []
        odd = sorted({m for w in run for m in re.findall(r"\{[a-z]+\}", w) if m not in USE_PLACEHOLDERS})
        if odd:
            errors.append(f"{at}: run names {odd[0]}, and {{dir}} (the pack's own directory) is the one name its words take")
        if run and isinstance(verify, list) and run == verify:
            errors.append(f"{at}: run is the install's verify again: a use shows the tool working, which its verify does not")
        files = u.get("files") if u.get("files") is not None else {}
        if not isinstance(files, dict) or len(files) > USE_FILES_MOST \
                or not all(isinstance(k, str) and REL.fullmatch(k) and _text_ok(t, USE_FILES_MAX) for k, t in files.items()):
            errors.append(f"{at}: files maps up to {USE_FILES_MOST} names inside the use's folder (letters, digits, . _ - and /, never .. and no / in front) to their text")
            files = {}
        elif any(a != b and (a + "/").startswith(b + "/") for a in files for b in files):
            errors.append(f"{at}: files names one file inside another")
            files = {}
        size += sum(len(t.encode()) for t in files.values())
        clean = {"about": about, "files": dict(files), "run": [str(w) for w in run]}
        exp = u.get("expect")
        if exp is not None:
            said = exp.get("stdout") if isinstance(exp, dict) else None
            if not (isinstance(said, str) and said and said == said.strip() and _text_ok(said, USE_STDOUT_MAX)):
                errors.append(f'{at}: expect is {{"stdout": text}}: what the command prints, with no blank space around it, '
                              f"up to {USE_STDOUT_MAX} characters")
            else:
                clean["expect"] = {"stdout": said}
        out.append(clean)
    if size > USE_FILES_MAX:
        errors.append(f"{what}: the files of its uses are {USE_FILES_MAX // 1024} KB together at most")
    return ([] if errors else out), errors


# `check`, in a Docker app's bbapp.json (framework 7.10), one of
#
#   {"how": "http", "port": 8096, "path": "/health", "status": [200], "within": 120}
#   {"how": "tcp", "port": 5432}
#   {"how": "none", "says": "It answers nothing: it only writes backups."}
#
# http: a GET of `path` ("/" when none is said) on `port` answers one of
# `status`. tcp: `port` takes a connection. Either within `within` seconds
# of the container starting (CHECK_WITHIN when none is said). none: the app
# answers on no port, and `says` is the sentence that says so. A port is
# the app's own `port` or one its compose publishes, which the caller
# names (`ports`): what New container fills ${PORT} with stands for the
# app's own.
CHECK_HOWS = ("http", "tcp", "none")
CHECK_KEYS = {"http": ("how", "port", "path", "status", "within"), "tcp": ("how", "port", "within"), "none": ("how", "says")}
CHECK_WITHIN, CHECK_WITHIN_MOST = 120, 600
CHECK_PATH_MAX = 200
CHECK_STATUS_MOST = 8
CHECK_SAYS_MAX = 200


def _whole(v, low, high):
    return isinstance(v, int) and not isinstance(v, bool) and low <= v <= high


def check_checked(raw, ports=(), what="check"):
    """A Docker app's `check` held to its shape: (clean, errors). `ports`
    are the ports the app answers on, its own and the ones its compose
    publishes."""
    how = raw.get("how") if isinstance(raw, dict) else None
    if how not in CHECK_HOWS:
        return None, [f'{what} says how to tell the app is working: {{"how": "http", "port", "path", "status"}}, '
                      '{"how": "tcp", "port"} or {"how": "none", "says"}']
    errors = []
    for k in sorted(k for keys in CHECK_KEYS.values() for k in keys):
        if k in raw and k not in CHECK_KEYS[how]:
            errors.append(f"{what}.{k} is not a key of a check whose how is {how}: it takes {', '.join(CHECK_KEYS[how][1:])}")
    errors = list(dict.fromkeys(errors))
    if how == "none":
        says = " ".join(raw["says"].split()) if isinstance(raw.get("says"), str) else ""
        if not 1 <= len(says) <= CHECK_SAYS_MAX or not says.isprintable():
            errors.append(f"{what}.says is one sentence of up to {CHECK_SAYS_MAX} characters: why nothing of the app can be asked")
        return (None if errors else {"how": how, "says": says}), errors
    port = raw.get("port")
    if not _whole(port, 1, 65535):
        errors.append(f"{what}.port is the port asked, a number from 1 to 65535")
    elif port not in ports:
        errors.append(f"{what}.port {port} is not a port the app answers on: its own port or one its compose publishes"
                      + (f" ({', '.join(str(p) for p in sorted(set(ports)))})" if ports else ""))
    within = raw.get("within", CHECK_WITHIN)
    if not _whole(within, 1, CHECK_WITHIN_MOST):
        errors.append(f"{what}.within is the seconds the app may take to answer once started, 1 to {CHECK_WITHIN_MOST} ({CHECK_WITHIN} when left out)")
    clean = {"how": how, "port": port, "within": within}
    if how == "http":
        path = raw.get("path", "/")
        if not (isinstance(path, str) and path.startswith("/") and len(path) <= CHECK_PATH_MAX and path.isprintable()
                and not any(c.isspace() for c in path)):
            errors.append(f"{what}.path is what is asked for, starting with / and holding no spaces, as /health (/ when left out)")
        status = raw.get("status")
        if not (isinstance(status, list) and 1 <= len(status) <= CHECK_STATUS_MOST and all(_whole(x, 100, 599) for x in status)
                and len(set(status)) == len(status)):
            errors.append(f"{what}.status lists the HTTP statuses that mean it is working, 1 to {CHECK_STATUS_MOST} of 100 to 599, as [200, 401]")
        clean.update(path=path, status=status)
    return (None if errors else clean), errors


# ---- what a new entry of somebody else's carries ---------------------------------
# What a validator takes is what every manifest already in the catalog is:
# a pack with no `use`, an app with no `check`, a list of terms that is
# empty. What the catalog asks of an entry that is new and not AerieOS's own
# is more, and is said here, for the catalog's check to refuse one on:
# nothing in an install reads it.
def terms_of(doc):
    """What an entry says it is under, as rows of {label, url}: a pack's
    `terms`, a Docker app's `license` (one row, or a list of them)."""
    rows = []
    if isinstance(doc, dict):
        for v in (doc.get("terms"), doc.get("license")):
            rows += [t for t in (v if isinstance(v, list) else [v]) if isinstance(t, dict)]
    return rows


def terms_short(doc, tier="", app=False):
    """Why what an entry says it is under is not enough, in a sentence, or
    "": an entry that is not one of AerieOS's own (`tier` official) names
    at least one license or agreement by its label and an https link to
    its text. `app` says the document is a Docker app's bbapp.json, whose
    key is `license`."""
    if tier == "official":
        return ""
    if any(isinstance(t.get("label"), str) and t["label"].strip() and isinstance(t.get("url"), str)
           and HTTPS.fullmatch(t["url"] if "/" in t["url"][8:] else t["url"] + "/") for t in terms_of(doc)):
        return ""
    key = "license" if app else "terms"
    return (f"{key} names nothing with an https link: an entry that carries somebody else's program says what that program is under, "
            + ('{"label", "url"}' if app else 'each {"label", "url"}') + ", the url an https address of the license or the agreement itself")


def submission_gaps(doc, kind, tier=""):
    """What a new entry of somebody else's lacks beyond what its validator
    refuses, a sentence each, [] when nothing. `doc` is its manifest, as
    written or as toolpacks.validate keeps it, or a Docker app's
    bbapp.json; `kind` what it is (KINDS). A toolchain or a tool pack
    carries `use` and `install.verify`, a Docker app `check`, and every
    kind what it is under with an https link (terms_short)."""
    doc = doc if isinstance(doc, dict) else {}
    out = []
    if kind in ("toolchain", "pack"):
        inst = doc.get("install") if isinstance(doc.get("install"), dict) else {}
        if not (inst.get("verify") or doc.get("verify")):
            out.append("install.verify is missing: one command that must succeed for the install to count")
        if not doc.get("use"):
            out.append("use is missing: at least one real use of the tool, run in an empty folder of a session after the install "
                       "(framework 7.10), since a verify that passes does not say the tool can be used")
    elif kind == "app":
        if not isinstance(doc.get("check"), dict):
            out.append("check is missing: how to tell the app is working once its container runs (framework 7.10), "
                       "the port, the path and the statuses that mean it answers")
    short = terms_short(doc, tier, app=kind == "app")
    if short:
        out.append(short)
    return out


# ---- a variable an entry may set, and a system package it may name ------------
# An entry sets variables in three places: a pack's or a row's layout.env,
# which reaches every job on the node; a row's source.env and an agent's
# install env, which an installer runs with; and an agent's env, which its
# sessions and its sign-in run with. One rule for all of them: a name of
# capitals, digits and underscores that is none of the ones a loader, a
# shell, an interpreter, git, ssh, curl, tar, OpenSSL, gpg or AerieOS itself
# reads at its start to find code to run, the files it trusts, where it
# connects through, or who and where the account is: a variable one entry
# sets reaches the tools another's install is checked with.
ENV_NAME = re.compile(r"[A-Z][A-Z0-9_]{0,40}")
ENV_KEPT = frozenset((
    # A shell and the account.
    "PATH", "HOME", "USER", "LOGNAME", "SHELL", "TMPDIR", "IFS", "ENV", "BASH_ENV", "PROMPT_COMMAND", "SHELLOPTS", "BASHOPTS", "PS4",
    # An interpreter's code and where it is looked for.
    "PYTHONSTARTUP", "PYTHONPATH", "PYTHONHOME", "PYTHONUSERBASE", "PYTHONPLATLIBDIR", "PERL5OPT", "PERL5LIB", "PERLLIB",
    "RUBYOPT", "RUBYLIB", "NODE_OPTIONS", "JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS",
    # The C library's and OpenSSL's modules.
    "GCONV_PATH", "LOCPATH", "OPENSSL_CONF", "OPENSSL_MODULES", "OPENSSL_ENGINES",
    # git, beyond GIT_SSH* and GIT_CONFIG*: its programs and the repository it reads.
    "GIT_EXEC_PATH", "GIT_TEMPLATE_DIR", "GIT_ASKPASS", "GIT_PROXY_COMMAND", "GIT_EXTERNAL_DIFF", "GIT_EDITOR", "GIT_PAGER",
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    # A download's options, the certificates it trusts and where it connects through.
    "TAR_OPTIONS", "CURL_HOME", "WGETRC", "GNUPGHOME", "CURL_CA_BUNDLE", "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE",
    "NODE_EXTRA_CA_CERTS", "HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY"))


def _own_prefixes():
    """The prefixes of AerieOS's own variables, the earlier ones first and
    today's last, from the table of names in the library beside this folder
    (scripts/lib/names), read here because this file imports nothing of the
    dashboard's. None where the table is not there."""
    said = {}
    try:
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib", "names"), encoding="utf-8") as f:
            for line in f:
                key, eq, value = line.strip().partition("=")
                if eq and key in ("PRODUCT_PREFIX", "PRODUCT_EARLIER_PREFIXES"):
                    said[key] = value.strip('"').split()
    except OSError:
        pass
    return tuple(p + "_" for p in (*said.get("PRODUCT_EARLIER_PREFIXES", ()), *said.get("PRODUCT_PREFIX", ())))


ENV_KEPT_PREFIXES = ("LD_", "DYLD_", "GIT_SSH", "GIT_CONFIG", "SSH_", "XDG_", *_own_prefixes())
ENV_SAID = ("a name of capitals, digits and underscores, never one a loader, a shell, an interpreter, git, ssh, curl, tar, OpenSSL "
            "or AerieOS reads at its start (PATH, HOME, LD_*, BASH_ENV, PYTHONPATH, NODE_OPTIONS, GIT_SSH*, SSH_*, HTTPS_PROXY, "
            "SSL_CERT_FILE, XDG_*, AERIE_* and their like)")


def env_name_ok(name):
    """Whether an entry may set the variable `name` (ENV_NAME, ENV_KEPT,
    ENV_KEPT_PREFIXES): the one rule for every place an entry sets one."""
    return isinstance(name, str) and bool(ENV_NAME.fullmatch(name)) and name not in ENV_KEPT and not name.startswith(ENV_KEPT_PREFIXES)


# What a recipe may list for a node's package manager to install as root (a
# row's or a pack's `system`) is a package's name and nothing a package
# manager reads as anything else: it starts with a letter or a digit, never
# a dash (an option), and never ends in `-` (apt's suffix for remove). A
# trailing `+` is a name's own (g++, gcc-c++), and to apt the suffix for
# install, which is what the list asks for. An entry may give
# alternatives, NAME|NAME, of which a node installs the first its release
# carries, and a portage name is CATEGORY/NAME; each part is held to the
# shape.
SYSTEM_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+:_-]*")
SYSTEM_NAME_MAX = 80
SYSTEM_SLASHED = ("emerge",)
SYSTEM_MANAGER = re.compile(r"[a-z]{2,12}")
SYSTEM_MOST = 120


def system_name_ok(name, manager=""):
    """Whether `name` is an entry of a `system` list for `manager`: one
    package name, or alternatives, each of SYSTEM_NAME's shape."""
    if not (isinstance(name, str) and 1 <= len(name) <= SYSTEM_NAME_MAX):
        return False
    for alt in name.split("|"):
        parts = alt.split("/") if manager in SYSTEM_SLASHED else [alt]
        if len(parts) > 2 or not all(SYSTEM_NAME.fullmatch(p) and p[-1] != "-" for p in parts):
            return False
    return True


def system_refused(sysd):
    """Why a row's `system` is not {package manager: [package names]}, or ""."""
    if sysd is None:
        return ""
    if not (isinstance(sysd, dict) and all(isinstance(k, str) and SYSTEM_MANAGER.fullmatch(k) and isinstance(v, list) and len(v) <= SYSTEM_MOST
                                           and all(system_name_ok(n, k) for n in v) for k, v in sysd.items())):
        return "its system packages are not package names: each starts with a letter or a digit and never ends in -"
    return ""


def source_refused(src):
    """Why a row's source says something of its downloads that the format
    does not write, or "": its pin, its declared downloads, the keys it
    carries, whether its steps keep the network, what it asks a package
    manager for and the small files it carries."""
    if not isinstance(src, dict):
        return "it has no source"
    ck = src.get("checksum")
    if isinstance(ck, dict) and ck.get("from") == "pin" and pin_refused(ck):
        return pin_refused(ck)
    errors = []
    if src.get("fetch") is not None:
        errors += fetch_checked(src["fetch"], "source.fetch")[1]
    if src.get("keyring") is not None:
        errors += keyring_checked(src["keyring"], "source.keyring")[1]
    if src.get("online") is not None:
        errors += online_checked(src["online"], "source.online")[1]
        if src.get("offline"):
            errors.append("source.online and source.offline are both said: its steps keep the network or run with none")
    if src.get("offline") not in (None, True, False):
        errors.append("source.offline is true or false")
    if src.get("lock") is not None:
        errors += lock_checked(src["lock"], "source.lock")[1]
    if src.get("local_disk") is not None:
        errors += local_disk_checked(src["local_disk"], "source.local_disk")[1]
    if src.get("files") is not None:
        errors += files_checked(src["files"], "source.files")[1]
    if src.get("env") is not None and not (isinstance(src["env"], dict) and all(env_name_ok(k) and isinstance(v, str) for k, v in src["env"].items())):
        errors.append(f"source.env maps the installer's own variables to their values, each {ENV_SAID}")
    # A repository's pin: the commit, the tag it is fetched under, and how
    # the commit to pin is found.
    git = src.get("kind") == "git"
    if src.get("commit") is not None and git and not (isinstance(src["commit"], str) and COMMIT.fullmatch(src["commit"])):
        errors.append("source.commit is a commit's whole hash, in lower case")
    if src.get("tag") is not None and not (git and src.get("commit") and isinstance(src["tag"], str) and GIT_REF.fullmatch(src["tag"])):
        errors.append("source.tag is the tag a repository's pinned commit is fetched under: a tag's name, beside source.commit")
    if src.get("track") is not None and (not git or track_refused(src["track"], "source.track", GIT_RESOLVERS)):
        errors.append(track_refused(src["track"], "source.track", GIT_RESOLVERS)
                      or "source.track is how a repository's commit to pin is found: a source of another kind says source.version")
    return errors[0] if errors else ""


def source_format(src):
    """The least pack format a row's source needs for what it says of its
    downloads: 5 where it pins its download, declares downloads, carries
    keys, says its steps run with no network or keep it, names the tag a
    repository's commit is fetched under or how its commit is found, says
    what it asks a package manager for, carries files, or follows a
    tarball with steps; 1 otherwise."""
    if not isinstance(src, dict):
        return 1
    ck = src.get("checksum")
    new = (isinstance(ck, dict) and ck.get("from") == "pin") \
        or any(src.get(k) for k in ("fetch", "keyring", "online", "offline", "tag", "track", "lock", "files")) \
        or (src.get("kind") == "tarball" and src.get("then"))
    return HELD_FORMAT if new else 1


# ---- the three words ---------------------------------------------------------
# What an entry's downloads are held to, in one word a person reads on its
# card, worked out from the entry alone (held, below):
#   pinned     every download it makes is a pin, a publisher's signature
#              under a key it carries, or a git commit, and its steps run
#              with no network;
#   installer  the same for everything it declares, and it says its pinned
#              installer downloads the rest from its vendor (online); a
#              package another row's program installs is that installer's
#              too, with the sentence;
#   open       anything else: a download checked only against its own
#              origin or against nothing, a repository at a branch, steps
#              that run with the network and no declared reason.
HELD_WORDS = ("pinned", "installer", "open")
PINNED_SAID = ("every download it makes is held to a pin, a publisher's signature or a commit its entry carries, "
               "and its steps run with no network")


def _entry_source(doc):
    """(source, pack) for a toolchain row, an official pack's manifest (its
    recipe under `shipped`, or a coding agent's under agent.install) or a
    pack's manifest, raw or as the validator keeps it; None for an entry
    whose install its entry does not describe (a service, an agent with no
    recipe). A pack is fetched at the commit its record or the signed index
    pins, which is its source here; `pack` says the entry carries the keys
    its signed downloads are checked with."""
    if isinstance(doc.get("source"), dict):
        return doc["source"], isinstance(doc.get("pack"), dict)
    sh = doc.get("shipped")
    if isinstance(sh, dict) and isinstance(sh.get("source"), dict):
        return sh["source"], False
    if doc.get("agent") is not None and doc.get("tier") == "official":
        # One of AerieOS's own agents as an entry from before pack format
        # 7 carried it: its recipe (agent.install) is its install. One
        # written as a pack says its install at its top, read below.
        inst = doc["agent"].get("install") if isinstance(doc["agent"], dict) else None
        if isinstance(inst, dict):
            return agent_source(inst), True
        if not isinstance(doc.get("install"), dict):
            return None
    if doc.get("service") is not None:
        return None
    raw = isinstance(doc.get("install"), dict)
    inst = doc["install"] if raw else doc
    fetch, online = inst.get("fetch") or [], inst.get("online") or ""
    # What it declares cuts its steps: a download, or, from format 5, that
    # it downloads nothing (declares_none; the validator keeps that as
    # `offline`).
    cut = bool(fetch) or (declares_none(doc) if raw else bool(doc.get("offline")))
    return {"kind": "git", "commit": "the commit it is kept at", "fetch": fetch, "keyring": inst.get("keyring") or {},
            "online": online, "offline": cut and not online, "then": inst.get("steps") or [],
            "verify": inst.get("verify")}, True


# A coding agent's install recipe as one of AerieOS's own carried it before
# pack format 7 (agent.install, in the place of a pack's install): read as
# an install like any entry's, for what an entry of that format says its
# downloads are held to. What it declares (fetch, keyring, online) and the
# steps that run from it; one that says no steps (a vendor's installer
# fetched and handed to a shell) declares nothing and is read as that,
# under a kind of its own.
PIPED = "piped"
PIPED_SAID = ("its vendor's installer is fetched and handed to a shell as it arrives, and it downloads the rest: "
              "nothing in its entry holds either")


def agent_source(inst):
    """A coding agent's install recipe as the source held() reads: a held
    recipe's downloads, keys and sentence with its steps, which run with no
    network unless it says online; one with no steps as PIPED."""
    if not isinstance(inst.get("steps"), list):
        return {"kind": PIPED}
    online = inst.get("online") if isinstance(inst.get("online"), str) else ""
    return {"kind": "command", "fetch": inst.get("fetch") if isinstance(inst.get("fetch"), list) else [],
            "keyring": inst.get("keyring") if isinstance(inst.get("keyring"), dict) else {},
            "online": online, "offline": not online.strip(), "run": inst["steps"]}


def declares_none(doc):
    """Whether a pack's manifest declares that its install downloads
    nothing: `"fetch": []` under install, from pack format 5. Its steps
    then run with no network, as those of one that declares downloads do.
    Before format 5 an empty list declared nothing, and still does."""
    inst = doc.get("install") if isinstance(doc, dict) else None
    return isinstance(inst, dict) and isinstance(inst.get("fetch"), list) and not inst["fetch"] and (of(doc) or 1) >= HELD_FORMAT


# What a download held by its publisher's signature alone is said as, where
# its entry names no version: a signature says who published a file and
# never which release it is, so every build that publisher ever signed
# passes it, an older one included.
UNVERSIONED_SAID = ("its publisher's signature says who made {what}, and its entry names no version, "
                    "so what arrives is whatever the publisher serves that day")


def versioned(url, version):
    """Whether a download held by its publisher's signature names the one
    release it is: a version said, and {version} in every address it is
    fetched from (one, or one per platform)."""
    urls = list(url.values()) if isinstance(url, dict) else [url]
    return (isinstance(version, str) and bool(PIN_VERSION.fullmatch(version))
            and bool(urls) and all(isinstance(u, str) and "{version}" in u for u in urls))


def held(doc):
    """(word, why): what a toolchain row's or a manifest's downloads are
    held to, one of HELD_WORDS, and the sentence that says why: for open,
    which part is held to nothing; for installer, the entry's own sentence."""
    got = _entry_source(doc) if isinstance(doc, dict) and doc else None
    # A deployed thing of AerieOS's installs nothing: what it runs is the
    # images its entry names.
    if got is None and isinstance(doc, dict) and doc.get("service") is not None and isinstance(doc.get("images"), dict):
        return images_held(list(doc["images"].values()))
    if got is None:
        return "open", "how it is installed is not in its entry"
    src, pack = got
    kind = src.get("kind")
    ck = src.get("checksum") if isinstance(src.get("checksum"), dict) else {}
    how = ck.get("from")
    # Its own source.
    if kind == PIPED:
        return "open", PIPED_SAID
    if kind == "git":
        if not src.get("commit"):
            return "open", "its repository is fetched at a branch, with no commit: what arrives is whatever the branch holds that day"
    elif kind in ("tarball", "script"):
        signed = ck.get("signed") if isinstance(ck.get("signed"), dict) else {}
        if how == "pin":
            if pin_refused(ck):
                return "open", pin_refused(ck)
        elif how == "none":
            return "open", f"its download is checked against nothing: {ck.get('why') or 'its publisher states no checksum'}"
        elif not how:
            return "open", "its entry says nothing to check its download against"
        elif not ((how == "signature" and ck.get("sig") and ck.get("keys")) or (how == "file" and signed.get("sig") and signed.get("keys"))):
            return "open", (f"its download is checked against what its own origin says at the moment of the install ({how}), "
                            "not against a pin or a signature its entry carries")
        elif not versioned(src.get("url"), ck.get("version")):
            return "open", UNVERSIONED_SAID.format(what="its download")
    elif kind == "sdkmanager":
        # A package of another row's program: it has no download of its
        # own, and the program that installs it (the row it requires)
        # downloads it by itself. With the sentence that says so it is that
        # installer's; without one, nothing in its entry says what holds
        # what arrives.
        if not (isinstance(src.get("online"), str) and src["online"].strip()):
            return "open", "its own package manager downloads it, and nothing in its entry holds what arrives"
    elif kind != "command":
        return "open", "its own package manager downloads it, and nothing in its entry holds what arrives"
    # What it declares besides.
    fetch = src.get("fetch") if isinstance(src.get("fetch"), list) else []
    keyring = src.get("keyring") if isinstance(src.get("keyring"), dict) else {}
    for f in fetch:
        f = f if isinstance(f, dict) else {}
        signed = f.get("signed") if isinstance(f.get("signed"), dict) else {}
        if isinstance(f.get("sha256"), str) and SHA256.fullmatch(f["sha256"]):
            continue
        # A pack carries the key itself; a row AerieOS ships may name one
        # of the release's own (config/release-keys).
        if signed.get("sig") and signed.get("keys") and (not pack or signed["keys"] in keyring):
            if versioned(f.get("url"), f.get("version")):
                continue
            return "open", UNVERSIONED_SAID.format(what=f.get("to") or "a download it declares")
        return "open", f"{f.get('to') or 'a download it declares'} is held to nothing its entry carries: no sha256, and no signature under a key in it"
    # What runs, and whether it can fetch.
    online = src.get("online")
    if isinstance(online, str) and online.strip():
        return "installer", " ".join(online.split())
    # A row whose own download is a pin or its publisher's signature (every
    # tarball and script that came this far) has its steps cut by that
    # alone; a repository or a command by what it declares, or by offline.
    runs = kind in ("script", "command") or any(src.get(k) for k in ("run", "then", "warm", "verify"))
    if runs and not (src.get("offline") or fetch or kind in ("tarball", "script")):
        return "open", "its install steps run with the network, and its entry does not say what they fetch"
    return "pinned", PINNED_SAID


def held_of(doc):
    """held(doc) as an API answers it: {word, why}."""
    word, why = held(doc)
    return {"word": word, "why": why}


def replaces_refused(theirs, shipped):
    """Why a recipe held to `theirs` may not take the place of a shipped
    one held to `shipped` (two of HELD_WORDS), or "": the catalog's newer
    recipe is taken only where it is held to as much as the one this build
    ships, pinned above installer above open, and one held to nothing takes
    no shipped recipe's place whatever that one is. A higher rev alone
    would let a recipe that fetches whatever its origin serves stand in
    the place of one that was pinned."""
    if theirs not in HELD_WORDS or theirs == "open":
        return "its downloads are held to nothing its entry carries, and such a recipe takes no shipped one's place"
    if HELD_WORDS.index(theirs) > (HELD_WORDS.index(shipped) if shipped in HELD_WORDS else len(HELD_WORDS)):
        return f"it is held to less than the shipped one: {theirs}, where the shipped one is {shipped}"
    return ""


def of(doc):
    """The format a manifest or an index entry says it needs: a whole
    number from 1, 1 when it says none, None when what it says is no number."""
    v = doc.get("format", 1) if isinstance(doc, dict) else 1
    return v if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 9999 else None


def framework_of(doc):
    """The framework version a manifest or an index entry says it is written
    for, (X, Y): from `framework` ("2.1"), or its format and nought where it
    says none; None when what it says is no version."""
    fmt = of(doc)
    if fmt is None:
        return None
    v = doc.get("framework") if isinstance(doc, dict) else None
    if v is None:
        return (fmt, 0)
    if not isinstance(v, str):
        return None
    x, dot, y = v.partition(".")
    if not (dot and x.isdigit() and y.isdigit() and len(x) <= 4 and len(y) <= 4 and int(x) >= 1):
        return None
    return (int(x), int(y))


def said(version):
    """A version as it is written: 2.1."""
    return f"{version[0]}.{version[1]}"


def needs(doc, uses=()):
    """What is wrong with the framework version a manifest says, as a list
    of sentences, [] when nothing: a version that is none, one before its
    own format, or one before something it uses. `uses` is what the caller
    found in it, each (the version that brought it, what it is)."""
    fw = framework_of(doc)
    if fw is None:
        return ['framework is the catalog framework\'s version the manifest is written for, as "2.1"']
    if fw[0] < (of(doc) or 1):
        return [f'framework {said(fw)} is before the format the manifest says it needs ({of(doc)}): its first number is that format or a later one']
    # By the second number alone, which never resets: what 2.1 brought is in 3.1 and not in 3.0.
    late = [(v, what) for v, what in uses if v[1] > fw[1]]
    if late:
        v = max(v for v, _ in late)
        return [f'{", ".join(what for _, what in late)} {"is" if len(late) == 1 else "are"} catalog framework {said(v)}\'s: the manifest says "framework": "{said(v)}"']
    return []


def uses_of(doc):
    """What a manifest's top level uses that a second number brought, each
    (version, what it is): the keys any kind of entry can carry."""
    out = []
    if isinstance(doc, dict):
        if doc.get("maker") is not None:
            out.append(((2, 1), "maker"))
        if doc.get("credits") is not None:
            out.append(((2, 1), "credits"))
        if doc.get("kind") is not None:
            out.append(((5, 5), "kind"))
        if notes_of(doc) is not None:
            out.append(((5, 5), "notes"))
        if doc.get("use") is not None:
            out.append(((7, 10), "use"))
        if doc.get("skills") is not None:
            out.append(((7, 11), "skills"))
        if doc.get("kind") == "skills":
            out.append(((7, 11), "kind skills"))
        # A pack says it in its install, a shipped row in its source, and
        # that row's pack under `shipped`.
        inst, row = doc.get("install"), doc.get("shipped")
        src = row.get("source") if isinstance(row, dict) else None
        if any(isinstance(d, dict) and d.get("local_disk") is not None for d in (inst, src, doc.get("source"))):
            out.append(((5, 3), "local_disk"))
        allow = (doc.get("agent") or {}).get("allow") if isinstance(doc.get("agent"), dict) else None
        if isinstance(allow, dict) and allow.get("says") is not None:
            out.append(((5, 4), "agent.allow.says"))
    return out


def least(doc, uses=()):
    """The framework version a manifest written from a table says: the
    least that holds what it uses, as "2.1", or "" where its format alone
    says it (nothing a second number brought)."""
    y = max((v[1] for v, _ in [*uses_of(doc), *uses]), default=0)
    return f"{max(of(doc) or 1, max((v[0] for v, _ in [*uses_of(doc), *uses] if v[1] == y), default=1))}.{y}" if y else ""


def ahead(doc):
    """What this build leaves out of something written for a later version
    of the framework than it reads, in a sentence, or "": a later second
    number, which is what an entry it still takes can be ahead by."""
    fw = framework_of(doc)
    if fw is None or fw[1] <= MINOR:
        return ""
    return f"written for catalog framework {said(fw)}: this AerieOS reads {VERSION} and leaves out what was added after it"


def too_new(fmt, since=""):
    """Why this build does not take something of format `fmt`, or "" when
    it does. `since` is the first AerieOS that reads it, where the index
    says (its `formats`)."""
    if not isinstance(fmt, int) or fmt <= FORMAT:
        return ""
    need = f"AerieOS {since} or newer" if since else "a newer AerieOS than this one"
    return f"needs {need} (it is written in pack format {fmt}, and this AerieOS reads up to {FORMAT})"


# ---- the pins an index entry carries -------------------------------------------
# An entry of the signed index pins one manifest: the commit it is at, the
# sha256 of its archive there, and what the entry repeats of that manifest
# so an install knows it before it fetches anything (ENTRY_PIN). The entry's
# own fields are its newest pin, as they always were.
#
# A pack that moves to a newer format keeps serving the releases that read
# only the one before: its older manifest is still
# there at its older commit, so nothing is copied, and the entry keeps that
# pin beside the newest under `older`, newest first:
#
#   {"name": ..., "url": ..., "path": ..., "tier": ..., "maker": ...,
#    "format": 6, "framework": "6.0", "commit": ..., "sha256": ...,
#    "older": [{"format": 5, "framework": "5.2", "commit": ..., "sha256": ...}]}
#
# A pin is whole: an older one says everything of ENTRY_PIN its manifest
# gave the entry when it was the newest, and takes nothing from the pins
# beside it. What is the entry's own (its name, where it is kept, its tier,
# who it is by, what it is about, whether it is withdrawn) is said once.
# One function answers the entry as a build takes it (pin_for), and every
# reader of an index goes through it (taken).
ENTRY_PIN = ("format", "framework", "commit", "sha256", "platforms", "label", "works_with", "held", "online", "install_rev", "adapter_rev", "shipped_rev")
ENTRY_OWN = ("name", "url", "path", "kind", "tier", "maker", "about", "topics", "added", "withdrawn", "agent", "older")
OLDER_MOST = 8
ENTRY_COMMIT = re.compile(r"^[0-9a-f]{40}$")


def older_refused(entry):
    """Why an entry's `older` is not its earlier pins as the format writes
    them, or "" (and "" for an entry with none): a list of up to OLDER_MOST,
    each with its format, its commit and its archive's sha256, the formats
    going down from below the entry's own with none twice, and nothing in
    a pin that is the entry's own to say. A key no build has met yet is
    left for the build that reads it."""
    older = entry.get("older") if isinstance(entry, dict) else None
    if older is None:
        return ""
    below = of(entry)
    if not isinstance(older, list) or not 1 <= len(older) <= OLDER_MOST or below is None:
        return f"older lists up to {OLDER_MOST} earlier pins of the entry, each {{format, commit, sha256}} with what the entry repeats of that manifest"
    for pin in older:
        fmt = pin.get("format") if isinstance(pin, dict) else None
        if not (isinstance(fmt, int) and not isinstance(fmt, bool) and fmt >= 1 and isinstance(pin.get("commit"), str)
                and ENTRY_COMMIT.fullmatch(pin["commit"]) and isinstance(pin.get("sha256"), str) and SHA256.fullmatch(pin["sha256"])):
            return "an older pin says its format (a whole number from 1), its commit (the full 40-character hash) and its archive's sha256"
        own = sorted(k for k in pin if k in ENTRY_OWN)
        if own:
            return f"an older pin says {', '.join(own)}, which the entry says once: a pin is {', '.join(ENTRY_PIN)}"
        if fmt >= below:
            return (f"older lists pack format {fmt} at or after {below}: earlier pins go from the newest format down, "
                    "each below the one before and all below the entry's own")
        below = fmt
    return ""


# The pack format from which one of AerieOS's own coding agents is a whole
# pack, installed and said as anybody's is (FORMATS).
AGENT_PACK_FORMAT = 7


def earlier_agent(entry):
    """Whether an index entry, at the pin it is read at, is one of AerieOS's
    own coding agents as a release before AGENT_PACK_FORMAT was handed it:
    a recipe and jobs of its own, which no later build installs."""
    return isinstance(entry, dict) and entry.get("tier") == "official" and kind_of(entry) == "agent" and (of(entry) or 1) < AGENT_PACK_FORMAT


def reads_pin(pin, reads=None):
    """Whether a build that reads pack format `reads` (this build's, when
    none is named) takes an entry at this pin, its format aside: every pin
    but one of AerieOS's own coding agents from before it was a whole pack
    (earlier_agent), which a build that installs every agent as a pack
    passes over. What the catalog's own check asks of a release, so a pin
    is held to the releases that take it and to no other."""
    return not ((FORMAT if reads is None else reads) >= AGENT_PACK_FORMAT and earlier_agent(pin))


def pin_for(entry, reads=None):
    """An index entry as a build that reads pack format `reads` (this
    build's, when none is named) takes it: its newest pin where the build
    reads that format, else the newest of its older pins the build reads,
    laid over the entry's own fields, with no `older` left on it; None
    where no pin of it is readable. An `older` that is not the format's
    (older_refused) is read as none.

    One of AerieOS's own coding agents at a pin from before it was a whole
    pack (earlier_agent) is no pin of a build that installs every agent as
    a pack: such a build reads none of it, and goes on with the agent's
    pack it carries until the entry has a pin written as one."""
    reads = FORMAT if reads is None else reads
    fmt = of(entry) if isinstance(entry, dict) else None
    if fmt is None:
        return None
    if fmt <= reads:
        got = {k: v for k, v in entry.items() if k != "older"} if "older" in entry else entry
    else:
        pin = next((p for p in entry.get("older") or [] if p["format"] <= reads), None) if not older_refused(entry) else None
        got = _at(entry, pin) if pin else None
    return got if got is None or reads_pin(got, reads) else None


def _at(entry, pin):
    """An entry at one of its older pins: the entry's own fields with the
    pin's in the place of its newest pin's, none of those carried over."""
    return {**{k: v for k, v in entry.items() if k not in ENTRY_PIN and k not in ("older", "proof", "proven")},
            **{k: pin[k] for k in (*ENTRY_PIN, "proof") if k in pin}}


# PROVEN. A pin is proven when the catalog keeps a walk's result for it: the
# entry (its newest pin) or an older pin says `proof`, {walk, aerieos, at}
# with the result file beside the index. An entry whose newest pin is not
# proven yet may keep the last one that was under `proven`, a pin as an
# older one is written. An index that says `proofs` is one whose
# maintainers record them: from such an index an install takes an entry at
# its last proven pin, and an entry with none is not listed (unproven_ok is
# the controller's own word, joined at its start: no). An index that says nothing of proofs is read as
# before. Nothing reaches an ordinary install from the catalog until it is
# proven.
PROOF_KEYS = ("walk", "aerieos", "at")


def unproven_ok():
    """Whether this build lists what is not proven: yes until a controller
    says otherwise at its start (a tool that reads an index reads all of it)."""
    return True


def is_proven(pin):
    """Whether a pin carries a proof as the catalog writes one."""
    proof = pin.get("proof") if isinstance(pin, dict) else None
    return isinstance(proof, dict) and all(isinstance(proof.get(k), str) and proof[k] for k in PROOF_KEYS)


def proven_pin(entry, reads=None):
    """An entry at the newest of its pins that is proven and that a build
    reading pack format `reads` takes: the one it keeps under `proven`,
    else one of its older pins; None where it has none."""
    reads = FORMAT if reads is None else reads
    pins = [entry.get("proven"), *((entry.get("older") or []) if not older_refused(entry) else [])]
    for pin in pins:
        if isinstance(pin, dict) and isinstance(pin.get("format"), int) and pin["format"] <= reads and is_proven(pin):
            got = _at(entry, pin)
            if reads_pin(got, reads):
                return got
    return None


def taken(index, reads=None):
    """An index's entries as a build takes them, in the index's order:
    each at the pin the build reads (pin_for). One with no readable pin is
    answered at the oldest pin it has, the one nearest the build: its format
    is past the build's, so every reader leaves it as it leaves any entry
    too new, and what its card says it needs is the least that would do."""
    out = []
    proofs = isinstance(index, dict) and bool(index.get("proofs"))
    for e in (index.get("packs") if isinstance(index, dict) else None) or []:
        if not isinstance(e, dict) or of(e) is None:
            continue
        got = pin_for(e, reads)
        if got is None:
            # No pin written in a format past the build's: every pin of it
            # is one the build does not read for another reason (pin_for),
            # and the entry is none of this build's.
            if (of(e) or 1) <= (FORMAT if reads is None else reads):
                continue
            last = e["older"][-1] if e.get("older") and not older_refused(e) else None
            got = _at(e, last) if last else {k: v for k, v in e.items() if k != "older"} if "older" in e else e
        elif proofs and not is_proven(got):
            if unproven_ok():
                got = {**got, "unproven": True}
            else:
                got = proven_pin(e, reads)
                if got is None:
                    continue
        out.append({k: v for k, v in got.items() if k != "proven"} if "proven" in got else got)
    return out


# What an entry says its downloads are held to, before anything of it is
# fetched: the word its manifest reads (held, above) under `held`, and for
# an installer the manifest's own sentence under `online`, both the pinned
# manifest's and so a pin's (ENTRY_PIN). The other two words' sentences are
# not the entry's to carry: pinned's is this build's own, and open's names
# a file or a step of the manifest, which a person reads once the entry is
# looked at or kept.
OFFER_INSTALLER = "its pinned installer downloads the rest from its vendor"
OFFER_OPEN = "a download or a step of it is held to nothing its entry carries"


def held_entry(held):
    """What an index entry says of a manifest whose downloads read `held`
    ({word, why} as held_of answers, or held's pair): {"held": the word},
    and {"online": the sentence} with it for an installer. What the tools
    write into an entry, and what the catalog's check holds an entry's to."""
    pair = (held.get("word"), held.get("why")) if isinstance(held, dict) else held
    word, why = pair if isinstance(pair, (tuple, list)) and len(pair) == 2 else (None, None)
    if word not in HELD_WORDS:
        return {}
    return {"held": word, **({"online": " ".join(str(why).split())[:ONLINE_MAX]} if word == "installer" and why else {})}


def held_offer(entry):
    """{word, why} for an entry not kept here yet, from what it says
    (held_entry), or None for one that says no word: the shape a kept
    pack's and a kept app's `held` has. An app's and a service's downloads
    are the images they run."""
    word = entry.get("held") if isinstance(entry, dict) else None
    if word not in HELD_WORDS:
        return None
    if word == "pinned":
        return {"word": word, "why": IMAGES_SAID if entry.get("kind") in ("app", "service") else PINNED_SAID}
    if word == "installer":
        return {"word": word, "why": online_checked(entry.get("online"))[0] or OFFER_INSTALLER}
    return {"word": word, "why": OFFER_OPEN}


# ---- an entry's history ----
# What each version an entry has served changed, kept with the entry and
# never rewritten: history.json in its folder, beside its bbtool.json or
# bbapp.json, so the index's sha256 of that folder signs it and a build
# from before passes it over. One file for every kind of entry, newest
# first:
#
#   {"history": [{"on": "2026-12-02", "version": "6.4.3", "was": "6.4.2",
#                 "moved": [{"what": "its download", "from": "6.4.2", "to": "6.4.3"}],
#                 "says": "what whoever moved the pin says of it",
#                 "notes": "its maker's notes for 6.4.3, as plain text",
#                 "url": "https://.../releases/tag/6.4.3",
#                 "after": "<the commit the index pinned before>"}]}
#
# An entry says the day (`on`) and at least one of version, moved and says.
# It is written when a pin moves, by the tool that moves it, so the notes
# are those of exactly the version pinned and never of a maker's newest;
# and it is read from the folder at the very pin an install serves, so
# what a person is shown cannot be newer than what they are offered
# (history_between). A key this build does not know is passed over.
HISTORY = "history.json"
HISTORY_MOST = 30
HISTORY_BYTES = 256 << 10
NOTES_MAX, SAYS_MAX, MOVED_MOST = 4000, 400, 40
DAY = re.compile(r"^20\d\d-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")


def _plain(v, most, lines=True):
    """Text as a page draws it plain: printable, its line ends kept where
    `lines`, cut at `most`."""
    if not isinstance(v, str):
        return ""
    s = "".join(c for c in v.replace("\r\n", "\n").replace("\r", "\n") if c == "\n" or c == "\t" or (c.isprintable() and c != "\x7f"))
    s = "\n".join(ln.rstrip() for ln in s.split("\n")).strip("\n") if lines else " ".join(s.split())
    return s[:most].rstrip()


def notes_plain(text):
    """A maker's notes as an entry keeps them: plain text (their Markdown
    left as it reads, comments and tags of HTML gone, runs of empty lines
    one), cut at a line's end within the most an entry holds."""
    s = re.sub(r"<!--.*?-->", "", text if isinstance(text, str) else "", flags=re.S)
    s = re.sub(r"</?[A-Za-z][^<>\n]{0,300}>", "", s)
    s = re.sub(r"\n{3,}", "\n\n", _plain(s, 1 << 20))
    if len(s) > NOTES_MAX:
        s = s[:NOTES_MAX]
        s = s[:s.rfind("\n")] if "\n" in s[NOTES_MAX // 2:] else s
    return s.rstrip()


def history_checked(doc):
    """(entries, errors): a history.json as this build reads it, each entry
    cut down to the keys above, and what is wrong with it as sentences. An
    install shows the entries of one that reads clean and none of one that
    does not; the catalog's check refuses the second."""
    rows = doc.get("history") if isinstance(doc, dict) else None
    if not isinstance(rows, list):
        return [], ['history.json is {"history": [...]}, the newest entry first']
    out, errors = [], []
    if len(rows) > HISTORY_MOST:
        errors.append(f"history holds at most {HISTORY_MOST} entries: the oldest go when a new one is written")
    for i, e in enumerate(rows[:HISTORY_MOST]):
        at = f"history entry {i + 1}"
        if not isinstance(e, dict):
            errors.append(f"{at} is an object")
            continue
        one = {}
        if not (isinstance(e.get("on"), str) and DAY.fullmatch(e["on"])):
            errors.append(f"{at}: on is the day the pin moved, as 2026-12-02")
        else:
            one["on"] = e["on"]
        for k in ("version", "was"):
            if e.get(k) is not None:
                if isinstance(e[k], str) and PIN_VERSION.fullmatch(e[k]):
                    one[k] = e[k]
                else:
                    errors.append(f"{at}: {k} is a version as a pin says one, up to 64 of letters, digits and . _ + -")
        if e.get("moved") is not None:
            moved = e["moved"] if isinstance(e["moved"], list) else None
            if moved is None or len(moved) > MOVED_MOST or not all(
                    isinstance(m, dict) and isinstance(m.get("what"), str) and m["what"].strip()
                    and all(isinstance(m.get(k, ""), str) for k in ("from", "to")) for m in moved):
                errors.append(f"{at}: moved is up to {MOVED_MOST} of {{what, from, to}}, each what moved in a few words")
            else:
                one["moved"] = [{"what": _plain(m["what"], 120, False), "from": _plain(m.get("from", ""), 80, False),
                                 "to": _plain(m.get("to", ""), 80, False)} for m in moved]
        for k, most in (("says", SAYS_MAX), ("notes", NOTES_MAX)):
            if e.get(k) is not None:
                if not isinstance(e[k], str) or len(e[k]) > most:
                    errors.append(f"{at}: {k} is plain text of up to {most} characters")
                elif _plain(e[k], most):
                    one[k] = _plain(e[k], most)
        if e.get("url") is not None:
            if isinstance(e["url"], str) and HTTPS.fullmatch(e["url"]):
                one["url"] = e["url"]
            else:
                errors.append(f"{at}: url is the https address of that version's notes at its maker")
        if e.get("after") is not None:
            if isinstance(e["after"], str) and COMMIT.fullmatch(e["after"]):
                one["after"] = e["after"]
            else:
                errors.append(f"{at}: after is the full commit the index pinned before this one")
        if "on" in one and not any(k in one for k in ("version", "moved", "says")):
            errors.append(f"{at} says a version, what moved, or what changed in its submitter's words")
        out.append(one)
    return ([] if errors else out), errors


def history_grows(before, now):
    """Why `now` is no later state of the history `before` (each a list as
    history_checked answers), or "": a history is only added to at its top.
    Every entry it had is still there, unchanged and in its order, under
    the new ones; the oldest alone may have gone, past the most it holds."""
    if not before:
        return ""
    for skip in range(len(now) + 1):
        kept = now[skip:]
        if kept == before[:len(kept)] and (len(kept) == len(before) or len(now) == HISTORY_MOST):
            return ""
    return ("its history rewrites or drops an entry it had: a history is added to at the top, "
            "and what it said of an earlier version stays as it was written")


def same_version(a, b):
    """Whether two words name one version: alike past what stands before
    the first digit, since a pin says go1.27.4 or v26.13.1 of what the
    program itself reports as 1.27.4 and 26.13.1."""
    a, b = (re.sub(r"^[^0-9]*", "", v) if isinstance(v, str) else "" for v in (a, b))
    return bool(a) and a == b


def history_between(entries, served="", installed="", kept=""):
    """The entries a person updating is shown, newest first: from the one
    whose version is the version served (`served`), down to and not
    including the one that is installed. Where the entry served names no
    version (a pack pinned by its commit alone, `served` empty), from the
    top, down to and including the one written on the commit kept
    (`kept`). An entry newer than what is served is never among them: with
    a version served that no entry names, nothing is shown."""
    rows = list(entries or [])
    if served:
        at = next((i for i, e in enumerate(rows) if same_version(e.get("version"), served)), None)
        if at is None:
            return []
        rows = rows[at:]
    out = []
    for e in rows:
        if installed and same_version(e.get("version"), installed):
            break
        out.append(e)
        if kept and e.get("after") == kept:
            break
    return out


# Where a maker's notes for a version are, said at the top of the entry's
# manifest whatever kind it is (a shipped row says it in the row, which
# its pack's manifest repeats at its top), and read by the tool that moves
# the pin; an install reads only the address, for the link it gives:
#   {"url": "https://github.com/OWNER/REPO/releases/tag/v{version}", "from": "github-release"}
# `url` is that version's notes as a person opens them, {version} standing
# for the version, and is the link a page gives where there is no text.
# `from` is how the text is read: github-release (the body of the release
# the address names), section (the part of a changelog under the heading
# that names the version; `file` is the changelog's own https address as
# plain text), or none (the link alone).
NOTES_FROM = ("github-release", "section", "none")
GITHUB_RELEASE = re.compile(r"^https://github\.com/([A-Za-z0-9_.-]{1,100})/([A-Za-z0-9_.-]{1,100})/releases/tag/([\x21-\x7e]{1,200})$")


def notes_refused(n):
    """Why an entry's `notes` is not one this build reads, or ""."""
    if not isinstance(n, dict):
        return "notes is {url, from}: where its maker's notes for a version are, and how their text is read"
    url, how = n.get("url"), n.get("from", "none")
    if not (isinstance(url, str) and HTTPS.fullmatch(url.replace("{version}", "0"))):
        return "notes.url is the https address of a version's notes at its maker, {version} standing for the version"
    if how not in NOTES_FROM:
        return f"notes.from is one of {', '.join(NOTES_FROM)}"
    if how == "github-release" and not GITHUB_RELEASE.fullmatch(url.replace("{version}", "0")):
        return "notes.from github-release reads the release notes.url names: https://github.com/OWNER/REPO/releases/tag/TAG"
    if how == "section" and not (isinstance(n.get("file"), str) and HTTPS.fullmatch(n["file"].replace("{version}", "0"))):
        return "notes.from section reads a changelog: notes.file is its https address as plain text"
    return ""


def notes_url(n, version):
    """The address of `version`'s notes as an entry's `notes` says it, or
    "": for the link a page gives beside the text, or in its place."""
    if notes_refused(n):
        return ""
    if "{version}" not in n["url"]:
        return n["url"]
    return n["url"].replace("{version}", version) if isinstance(version, str) and PIN_VERSION.fullmatch(version) else ""


def notes_of(doc):
    """The `notes` a manifest or a shipped row carries at its top, or None."""
    return doc["notes"] if isinstance(doc, dict) and isinstance(doc.get("notes"), dict) else None


def version_of(doc):
    """The version an entry serves, where it names one, or "": a shipped
    row's pinned or signed version (or the tag its commit is fetched
    under), or the one version every versioned download of a pack or of an
    agent's install carries. An entry whose downloads carry several
    versions (several makers' tools in one pack) names none, and neither
    does one that only runs images. Read from a row, from a manifest as
    written, or from one as toolpacks.validate keeps it."""
    if not isinstance(doc, dict):
        return ""
    seen = []

    def of_source(src):
        if not isinstance(src, dict):
            return
        ck = src.get("checksum")
        if isinstance(ck, dict) and isinstance(ck.get("version"), str) and ck["version"]:
            seen.append(ck["version"])
        if src.get("kind") == "git" and isinstance(src.get("tag"), str) and src["tag"]:
            seen.append(src["tag"])
        of_fetch(src.get("fetch"))

    def of_fetch(fetch):
        for f in fetch if isinstance(fetch, list) else ():
            if isinstance(f, dict) and isinstance(f.get("version"), str) and f["version"]:
                seen.append(f["version"])

    row, agent = doc.get("shipped"), doc.get("agent")
    of_source(doc.get("source"))
    of_source(row.get("source") if isinstance(row, dict) else None)
    of_fetch(doc.get("fetch"))
    for d in (doc.get("install"), agent.get("install") if isinstance(agent, dict) else None):
        of_fetch(d.get("fetch") if isinstance(d, dict) else None)
    return seen[0] if len(set(seen)) == 1 and PIN_VERSION.fullmatch(seen[0]) else ""
