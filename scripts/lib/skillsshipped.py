"""The agent skills AerieOS ships (config/skills, a folder each with its
SKILL.md): which there are, read from the tree this file is in, the same on
the controller and in the bundle a node runs sessions from.

Every space's sessions are given them unless the space switched them off:
SWITCH is the name its settings keep among the toolchains left off (tc_off),
one row for all of them, since they are AerieOS's own and come as one."""
import os
import re

SWITCH = "aerie-skills"
NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
FILE = "SKILL.md"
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


def on(tc_off, root=None):
    """The shipped skills a space's sessions are given: all of them, or
    none where its settings left SWITCH off."""
    return [] if SWITCH in (tc_off or []) else names(root)
