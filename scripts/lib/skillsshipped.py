"""The agent skills AerieOS ships (config/skills, a folder each with its
SKILL.md): which there are, read from the tree this file is in, the same on
the controller and in the bundle a node runs sessions from.

Every space's sessions are given them unless the space switched them off:
SWITCH is the name its settings keep among the toolchains left off (tc_off),
one switch for all of them, since they are AerieOS's own and come as one.

One skill left off, AerieOS's own or a pack's, is kept in the same list as
PACK;NAME (off_key: SWITCH for AerieOS's own): no toolchain's name holds a
semicolon, so nothing else reads it as one. A skill a later version of a
pack adds is given, as the rest of its pack is."""
import os
import re

SWITCH = "aerie-skills"
NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
FILE = "SKILL.md"
# The most of one skill a page is handed: a SKILL.md is a page or two.
TEXT_MAX = 65536
_HERE = os.path.dirname(os.path.realpath(__file__))


def folder(root=None):
    """Where they are: config/skills of the tree `root` names, or of this
    file's own (two folders above scripts/lib)."""
    return os.path.join(root or os.path.join(_HERE, "..", ".."), "config", "skills")


def names(root=None):
    """The skills shipped, by name, in order: each folder there whose name
    is a skill's and that holds a SKILL.md."""
    d = folder(root)
    try:
        found = sorted(os.listdir(d))
    except OSError:
        return []
    return [n for n in found if len(n) <= 64 and NAME.fullmatch(n) and os.path.isfile(os.path.join(d, n, FILE))]


def said(root=None):
    """Each shipped skill as a page reads it: {name, about}, the about its
    own description's first sentence, "" where its SKILL.md says none."""
    out = []
    for n in names(root):
        about = ""
        try:
            with open(os.path.join(folder(root), n, FILE), encoding="utf-8") as f:
                head = f.read(4096)
        except OSError:
            head = ""
        m = re.search(r"^description:[ \t]*(.+)$", head.split("\n---", 1)[0], re.M)
        if m:
            about = re.split(r"(?<=\.)\s", m.group(1).strip(), maxsplit=1)[0][:200]
        out.append({"name": n, "about": about})
    return out


def text(name, root=None):
    """One shipped skill's SKILL.md whole, as a session's agent reads it, or
    None where no skill of that name ships."""
    if name not in names(root):
        return None
    try:
        with open(os.path.join(folder(root), name, FILE), encoding="utf-8") as f:
            return f.read(TEXT_MAX)
    except OSError:
        return None


def off_key(pack, name):
    """How a space's settings keep one skill of `pack` left off."""
    return f"{pack};{name}"


def left_off(tc_off):
    """The single skills a space left off, as off_key writes them."""
    return {n for n in (tc_off or []) if isinstance(n, str) and ";" in n}


def on(tc_off, root=None):
    """The shipped skills a space's sessions are given: all of them less
    the ones it left off, or none where its settings left SWITCH off."""
    if SWITCH in (tc_off or []):
        return []
    off = left_off(tc_off)
    return [n for n in names(root) if off_key(SWITCH, n) not in off]
