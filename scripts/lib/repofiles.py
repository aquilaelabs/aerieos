"""What AerieOS reads from a space's repository, in one place.

A repository says a few things to AerieOS by carrying a file: a hook run
when its version moves, the files a release must carry, what its other
repositories owe after a release, the layout of its Discord server, and
which of the release rules it asks to be held to. Each lives under .aerie/
at the repository's top. The place a file was read from before there was
one folder is still read, after the new one, so a repository moves its
files when it likes and never has to.

This is the one list of those names. Standard library only: the dashboard
reads it, and so does the command on a node, where no dashboard module is.
"""
import json
from pathlib import Path

HOME = ".aerie"
# name -> the places it is read from, the first that is there: under HOME
# first, then where it was read before.
FILES = {
    # Run with the new version and the part that moved when the version is
    # bumped; what it changes is committed with VERSION.
    "version-stamp": (f"{HOME}/version-stamp", "tools/version-stamp"),
    # The files a release must carry, one a line (@VER@ the version, * a pattern).
    "release-files": (f"{HOME}/release-files", ".release-files"),
    # Run in each repository of a space after one of them releases.
    "after-release": (f"{HOME}/after-release",),
    # The layout of the space's Discord server.
    "discord": (f"{HOME}/discord.yml", "deploy/discord.yml"),
    # What the repository asks of its own releases (RULES).
    "release": (f"{HOME}/release.json",),
}
# The release rules a repository may ask to be held to, each by naming in
# .aerie/release.json the path the rule reads. A rule fires only where the
# repository says so: a folder that happens to share a name with one of
# AerieOS's own no longer holds another repository's releases to it.
RULES = (
    # A /config snapshot per release, under this folder: a version with none is not released.
    "upgrade_snapshots",
    # A floor for the signed catalog index, in this file: a release carries the newest.
    "catalog_floor",
    # A workflow that rehearses a release: a pre-release is cut only from a commit it passed on.
    "rehearsal",
    # Every commit since the last release that changes what ships has a changelog line, a closed bug or a
    # reason for neither; this file keeps the reasons, a commit a line (aerie changelog skip).
    "accounted",
    # A walk's result for each pack the release carries, under this folder (carried.json names the packs'
    # folder and the ones nobody has proven): a release is cut only when each is proven as it stands, or named.
    "proofs",
)


def places(name):
    """The places `name` is read from, in order."""
    return FILES[name]


def find(root, name):
    """The file `name` of the repository at `root`, the first place that
    holds one, or None."""
    for rel in FILES[name]:
        p = Path(root) / rel
        if p.is_file():
            return p
    return None


def rel(root, name):
    """Where `name` is in the repository at `root`, as a path from its top:
    the place that holds it, or the one under .aerie/ where none does (the
    place a new one is written)."""
    p = find(root, name)
    return str(p.relative_to(Path(root))) if p else FILES[name][0]


def release_rules(root):
    """{rule: path from the repository's top} for the release rules the
    repository at `root` asks for in .aerie/release.json; {} where it has
    none or the file is not a record of them."""
    p = find(root, "release")
    if not p:
        return {}
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(doc, dict):
        return {}
    out = {}
    for rule in RULES:
        v = doc.get(rule)
        if isinstance(v, str) and v.strip() and not v.startswith(("/", "..")) and "/../" not in v:
            out[rule] = v.strip().strip("/")
    return out
