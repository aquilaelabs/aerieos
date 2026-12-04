"""The product's names, read from the one table (lib/names).

    import product
    product.NAME, product.COMMAND, product.SAY, product.PREFIX, product.SLUG
    product.DOMAIN, product.MAKER, product.REPOSITORY, product.IMAGE
    product.EARLIER_COMMANDS, product.EARLIER_PREFIXES, product.EARLIER_SLUGS

A name is never spelled where it is used: it is read here, so a rename is
an edit to the table. `said` is the bracketed word the command's own lines
start with, and env() reads a variable under today's prefix and then each
earlier one. Standard library only, and no import of its own: the command's
helpers, the dashboard and a node's bundle all carry it beside the table.
"""
import os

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
# The head of every line the command says of its own.
said = f"[{SAY}]"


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
