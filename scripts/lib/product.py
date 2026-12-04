"""The product's names, read from the one table (lib/names).

    import product
    product.NAME, product.COMMAND, product.SAY, product.PREFIX, product.SLUG
    product.DOMAIN, product.MAKER, product.REPOSITORY, product.IMAGE
    product.EARLIER_COMMANDS, product.EARLIER_PREFIXES, product.EARLIER_SLUGS
    product.said, product.unsaid(line), product.env(NAME)

A name is never spelled where it is used: it is read here, so a rename is
an edit to the table. `said` is the bracketed word the command's own lines
start with, unsaid() takes it off a line whichever word the line was
written under (a log is kept longer than a name), and env() reads a
variable under today's prefix and then each earlier one. Standard library only, and no import of its own: the command's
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
EARLIER_COMMANDS = tuple(_T.get("EARLIER_COMMANDS", "").split())
EARLIER_PREFIXES = tuple(_T.get("EARLIER_PREFIXES", "").split())
EARLIER_SLUGS = tuple(_T.get("EARLIER_SLUGS", "").split())
EARLIER_SAYS = tuple(_T.get("EARLIER_SAYS", "").split())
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


def env(name, default="", environ=None):
    """The variable `name` (without its prefix: TAG for AERIE_TAG) as it is
    set under today's prefix, or under an earlier one, the newest first;
    `default` where none is set."""
    e = os.environ if environ is None else environ
    for prefix in (PREFIX, *EARLIER_PREFIXES):
        v = e.get(f"{prefix}_{name}")
        if v not in (None, ""):
            return v
    return default
