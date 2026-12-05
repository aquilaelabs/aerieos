"""The product's names, read from the one table (lib/names).

    import product
    product.NAME, product.COMMAND, product.SAY, product.PREFIX, product.SLUG, product.ORIGIN
    product.DOMAIN, product.MAKER, product.REPOSITORY, product.IMAGE
    product.EARLIER_COMMANDS, product.EARLIER_PREFIXES, product.EARLIER_SLUGS
    product.said, product.unsaid(line)
    product.takeover(), product.env(NAME), product.unset(env, NAME)
    product.hand(env, NAME, value), product.mirror(env)
    product.found(folder, "{slug}.db"), product.every("{slug}.db")

A name is never spelled where it is used: it is read here, so a rename is
an edit to the table. `said` is the bracketed word the command's own lines
start with, unsaid() takes it off a line whichever word the line was
written under (a log is kept longer than a name). Variables: takeover()
sets, under today's prefix, each one that is set only under an earlier
prefix (it runs as this module is first imported, so everything after
reads today's name alone), env() reads one without a takeover, and unset() takes one out
under every name it has had, so that a takeover further down does not
bring it back. hand() sets one for something this starts under today's
name and under the earlier name a script written then reads (the table's
handed list, nothing else), and mirror() does that for everything already
set in an environment. Standard library only, and no import of its own: the command's
helpers, the dashboard and a node's bundle all carry it beside the table.
"""
import os
import re

_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "names")


def read(path=_FILE):
    """{KEY: value} of the table's KEY="value" lines, the PRODUCT_ off each key."""
    out = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip()
                if key.startswith("PRODUCT_"):
                    out[key[len("PRODUCT_"):]] = value.strip().strip('"')
    except OSError:
        pass
    return out


_T = read()
NAME = _T.get("NAME", "")
COMMAND = _T.get("COMMAND", "")
SAY = _T.get("SAY", "") or COMMAND
PREFIX = _T.get("PREFIX", "")
SLUG = _T.get("SLUG", "")
DOMAIN = _T.get("DOMAIN", "")
MAKER = _T.get("MAKER", "")
REPOSITORY = _T.get("REPOSITORY", "")
IMAGE = _T.get("IMAGE", "")
SHORT = _T.get("SHORT", "") or NAME
EDITION = _T.get("EDITION", "") or NAME
# The container edition's name as a container and a folder are named, and as
# a host is.
EDITION_FOLDER = EDITION.replace(" ", "-")
EDITION_HOST = EDITION_FOLDER.lower()
EARLIER_COMMANDS = tuple(_T.get("EARLIER_COMMANDS", "").split())
EARLIER_PREFIXES = tuple(_T.get("EARLIER_PREFIXES", "").split())
EARLIER_SLUGS = tuple(_T.get("EARLIER_SLUGS", "").split())
EARLIER_NAMES = tuple(_T.get("EARLIER_NAMES", "").split())
EARLIER_SAYS = tuple(_T.get("EARLIER_SAYS", "").split())
# The word what freezes was labeled with under the first name: never renamed.
ORIGIN = _T.get("ORIGIN", "")
# {a variable's whole earlier name: today's without the prefix}, where the
# name changed with the prefix.
RENAMED = dict(pair.split("=", 1) for pair in _T.get("RENAMED_VARIABLES", "").split() if "=" in pair)
# The whole earlier names something this starts is handed beside today's.
HANDED = tuple(_T.get("HANDED_VARIABLES", "").split())
# The head of every line the command says of its own.
said = f"[{SAY}]"
# ...and every head such a line has had, today's first.
saids = (said, *(f"[{w}]" for w in EARLIER_SAYS))
# The same as a pattern's piece, for a parser of a log that names other
# heads beside it: r"\[(?:today|earlier)\]".
SAID_RE = r"\[(?:" + "|".join(re.escape(w) for w in (SAY, *EARLIER_SAYS)) + r")\]"


def unsaid(line):
    """(whether `line` is one of the command's own, the line without its
    bracketed word and the space after it): a line written under an earlier
    word reads as one written today."""
    for head in saids:
        if line.startswith(head):
            return True, line[len(head):].lstrip(" ")
    return False, line


def today(old):
    """Today's whole name of the variable that was `old`, or "" where `old`
    is not under an earlier prefix."""
    for p in EARLIER_PREFIXES:
        if old.startswith(p + "_"):
            return f"{PREFIX}_{RENAMED.get(old, old[len(p) + 1:])}"
    return ""


def every(pattern):
    """`pattern` ("{slug}.db", ".{slug}") under today's slug and each earlier
    one, today's first: every name a file of that kind has on some machine."""
    return tuple(pattern.format(slug=s) for s in (SLUG, *EARLIER_SLUGS))


def found(folder, pattern):
    """The path of a file or folder of that kind in `folder`: under today's
    name where it is there or where none is, under an earlier one where only
    that is. A machine set up before keeps the names it has; a new one gets
    today's."""
    names = every(pattern)
    for n in names:
        p = os.path.join(str(folder), n)
        if os.path.lexists(p):
            return type(folder)(p) if not isinstance(folder, str) else p
    p = os.path.join(str(folder), names[0])
    return type(folder)(p) if not isinstance(folder, str) else p


def _earlier(name):
    """Every earlier whole name the variable that is `name` today may be
    set under."""
    return [old for old, new in RENAMED.items() if new == name] + \
        [f"{p}_{name}" for p in EARLIER_PREFIXES if f"{p}_{name}" not in RENAMED]


def _handed(name):
    """The earlier whole names `name` is handed on under."""
    return [old for old in HANDED if today(old) == f"{PREFIX}_{name}"]


def env(name, default="", environ=None):
    """The variable `name` (without its prefix: TAG for AERIE_TAG) as it is
    set under today's prefix, or under an earlier name, the newest first;
    `default` where none is set. Set and empty is set, as takeover() has
    it: today's name emptied on purpose is not answered by an earlier one."""
    e = os.environ if environ is None else environ
    for k in (f"{PREFIX}_{name}", *_earlier(name)):
        if k in e:
            return e[k]
    return default


def takeover(environ=None):
    """Every variable set under an earlier prefix is set under today's as
    well, where today's is not: an .env, a unit file or a script written
    before still names the earlier one, and the code reads today's."""
    e = os.environ if environ is None else environ
    for k in list(e):
        new = today(k)
        if new:
            e.setdefault(new, e[k])


def unset(environ, *names):
    """Each of `names` (without its prefix) out of `environ` under every
    name it has had: taken out under today's alone, a takeover in what this
    starts would bring it back from an earlier one."""
    for name in names:
        for k in (f"{PREFIX}_{name}", *_earlier(name)):
            environ.pop(k, None)
    return environ


def hand(environ, name, value, unless_set=False):
    """`name` (without its prefix) set in `environ` for something this
    starts whose scripts may be older than the name: under today's prefix
    and under the earlier name it is handed on by (the table's list).
    `unless_set` leaves a value that is there already."""
    for k in (f"{PREFIX}_{name}", *_handed(name)):
        if not (unless_set and k in environ):
            environ[k] = value
    return environ


def mirror(environ):
    """Every variable `environ` holds under today's name that is handed on
    under an earlier one, set under that as well, where it is not: the last
    thing done to what a session, a job or a build is started with."""
    for old in HANDED:
        new = today(old)
        if new in environ:
            environ.setdefault(old, environ[new])
    return environ


# Whatever imports this reads today's names from here on: a hook, a helper
# or the dashboard started by something that still sets an earlier one.
takeover()
