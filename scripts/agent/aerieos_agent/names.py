"""Where a node keeps what is AerieOS's, under its own name, and the
variables it reads and hands on.

A node set up while the product had another name kept its record and its
state in folders of that name and ran its agent as a service of that name.
A machine set up now gets today's names, and one set up before comes to
them in two steps, neither of which moves anything under a running agent
(an agent that cannot find its node.json crash-loops with no way to reach
it remotely):

  * every agent, as it starts as root, makes the new names answer where
    they do not yet (`ensure`): the two folders as links to the folders
    that are there, and the agent's command as one that runs the one
    installed. Nothing is moved; both names name the same thing.
  * the Enroll script, run on the machine by a person, makes the new names
    the real ones (the folders moved, the old names left as links to them,
    the service installed under the new name, the old one a command that
    runs it), so a path a record still holds under the old name goes on
    resolving.

So this file answers with whichever is really there: the new name where it
exists, the old where only that does, the new on a machine with neither.

The words themselves are the table's (scripts/lib/names), which this
package cannot read where it is installed: it carries them in the block
below, which tools/names-carry.py writes from the table and aerie lint
holds to it. No import but the standard library: the provisioner's tools
read this file too.
"""
import os

# Today's word in a path, a unit or a package, and the ones before it, the
# newest first. The prefix of every variable the agent reads or hands on,
# and the ones before it: a unit file, a profile or a build script written
# then still says an earlier one, so it is taken over at start (takeover)
# and handed on beside today's (hand). Each variable whose name changed
# with its prefix, because another of today's already had the plain one:
# {its whole earlier name: today's without the prefix}. And the whole
# earlier names what the agent starts is handed beside today's, because a
# script or a manifest written then reads that one.
# >>> the product's words, written from scripts/lib/names by tools/names-carry.py: edit the table, never this block
SLUG = "aerieos"
ORIGIN = "builderbot"
EARLIER_SLUGS = ("builderbot",)
PREFIX = "AERIE"
EARLIER_PREFIXES = ("BUILDERBOT", "BB", "AERIEOS")
RENAMED = {"AERIEOS_SLOT": "OS_SLOT", "AERIEOS_TAG": "RELEASE_TAG", "AERIEOS_TREE": "RELEASE_TREE", "BB_AERIEOS_SLOT": "OS_SLOT_TOOL", "BUILDERBOT_NODE": "NODE_ID", "BUILDERBOT_OS_RELEASE": "ETC_OS_RELEASE", "BUILDERBOT_PROJECT": "JOB_PROJECT", "BUILDERBOT_RUN_DIR": "SDK_RUN_DIR", "BUILDERBOT_WORKSPACE": "JOB_WORKSPACE"}
HANDED = ("BUILDERBOT_ROLE", "BUILDERBOT_NODE", "BUILDERBOT_JOB", "BUILDERBOT_WORKSPACE", "BUILDERBOT_PROJECT", "BUILDERBOT_CACHE", "BB_TOKEN", "BB_PROJECT", "BB_CONTROLLER", "BB_CONTROLLER_PIN", "BB_NODE", "BB_ACCOUNT_UID", "BB_ACCOUNT_NAME", "BB_TREE", "BB_AGENT", "BB_SLOT", "BB_LIB", "BB_BUILD_REV", "BB_BUILD_AT", "BB_BUILD_VERSION", "BB_BUILD_TAG", "BB_DOCKER_GID", "BB_DEV_DATA", "BB_DEV_DATA_DIR")
# <<< the end of the product's words

# The name a machine set up before has for each thing, and today's.
OLD_ETC, NEW_ETC = f"/etc/{EARLIER_SLUGS[0]}", f"/etc/{SLUG}"
OLD_VAR, NEW_VAR = f"/var/lib/{EARLIER_SLUGS[0]}", f"/var/lib/{SLUG}"
OLD_UNIT, NEW_UNIT = f"{EARLIER_SLUGS[0]}-agent", f"{SLUG}-agent"
OLD_CMD, NEW_CMD = f"/usr/local/sbin/{OLD_UNIT}", f"/usr/local/sbin/{NEW_UNIT}"
OLD_SANDBOX, NEW_SANDBOX = "/usr/local/sbin/bb-sandbox", "/usr/local/sbin/aerie-sandbox"


def today(old):
    """Today's whole name of the variable that was `old`, or "" where `old`
    is not under an earlier prefix."""
    for p in EARLIER_PREFIXES:
        if old.startswith(p + "_"):
            return f"{PREFIX}_{RENAMED.get(old, old[len(p) + 1:])}"
    return ""


def found(folder, pattern):
    """The path of a file or folder of that kind in `folder` ("{slug}.db"):
    under today's name where it is there or where none is, under an earlier
    one where only that is, as lib/product.py's found()."""
    names = [pattern.format(slug=s) for s in (SLUG, *EARLIER_SLUGS)]
    for n in names:
        if os.path.lexists(os.path.join(folder, n)):
            return os.path.join(folder, n)
    return os.path.join(folder, names[0])


def marks(word):
    """A marker written at the end of a line AerieOS keeps in a file of the
    machine's (fstab): today's first, then each a line written before ends
    with. The lines are written whole each time under today's, and any of
    these is ours."""
    return tuple(f"# {s}-{word}" for s in (SLUG, *EARLIER_SLUGS))


def slugs():
    """Today's slug and each earlier one, newest first."""
    return (SLUG, *EARLIER_SLUGS)


def table(word):
    """An nftables table of AerieOS's own: `word` under today's slug."""
    return f"{SLUG}_{word}"


def gone_before(word):
    """The lines of an nft batch that take the table `word` out under each
    name it had before, as the batch puts it in under today's: a table is
    made again whole at every apply, and one left under an earlier name would
    go on holding rules nothing keeps any more."""
    return "".join(f"table inet {s}_{word}\ndelete table inet {s}_{word}\n" for s in EARLIER_SLUGS)


def _earlier(name):
    """Every earlier whole name the variable that is `name` today may be set under."""
    return [old for old, new in RENAMED.items() if new == name] + \
        [f"{p}_{name}" for p in EARLIER_PREFIXES if f"{p}_{name}" not in RENAMED]


def _handed(name):
    """The earlier whole names `name` is handed on under."""
    return [old for old in HANDED if today(old) == f"{PREFIX}_{name}"]


def takeover(environ=None):
    """Every variable set under an earlier prefix is set under today's as
    well, where today's is not: a unit file or a profile written before
    still names the earlier one, and everything here reads today's."""
    e = os.environ if environ is None else environ
    for k in list(e):
        new = today(k)
        if new:
            e.setdefault(new, e[k])


def unset(environ, *names):
    """Each of `names` (without its prefix) out of `environ` under every
    name it has had: taken out under today's alone, a takeover in what the
    agent starts would bring it back from an earlier one."""
    for name in names:
        for k in (f"{PREFIX}_{name}", *_earlier(name)):
            environ.pop(k, None)
    return environ


def mirror(environ):
    """Every variable `environ` holds under today's name that is handed on
    under an earlier one, set under that as well, where it is not: the last
    thing done to what a session or a job is started with."""
    for old in HANDED:
        new = today(old)
        if new in environ:
            environ.setdefault(old, environ[new])
    return environ


def hand(env, name, value, unless_set=False):
    """`name` (without its prefix) set in `env` for what the agent starts: a
    session, a job, a build script. Under today's prefix and under the
    earlier name it is handed on by (the table's list), which a script
    written before still reads. `unless_set` leaves a value that is there
    already."""
    for k in (f"{PREFIX}_{name}", *_handed(name)):
        if not (unless_set and k in env):
            env[k] = value
    return env


def keys(name):
    """The names a key of a kept file has had, today's first: an image's
    release file written before says an earlier one."""
    return (f"{PREFIX}_{name}", *(f"{p}_{name}" for p in EARLIER_PREFIXES))


def kept(record, name, default=""):
    """`name` out of a {key: value} read from such a file, under today's
    prefix or the earlier one."""
    for k in keys(name):
        if record.get(k) not in (None, ""):
            return record[k]
    return default


def handed(name, value):
    """The same as a shell's words: `A=v B=v`, for an export line."""
    return " ".join(f"{k}={v}" for k, v in hand({}, name, value).items())


takeover()


def _home(new, old):
    return new if (os.path.isdir(new) or not os.path.isdir(old)) else old


ETC = _home(NEW_ETC, OLD_ETC)
VAR = _home(NEW_VAR, OLD_VAR)


def unit():
    """The agent's service as this machine has it."""
    have = lambda u: any(os.path.exists(p) for p in (  # noqa: E731
        f"/etc/systemd/system/{u}.service", f"/etc/init.d/{u}", f"/etc/conf.d/{u}"))
    return NEW_UNIT if have(NEW_UNIT) or not have(OLD_UNIT) else OLD_UNIT


def command():
    """What a person types for the agent here: the new name where it answers."""
    return os.path.basename(NEW_CMD if os.path.exists(NEW_CMD) or not os.path.exists(OLD_CMD) else OLD_CMD)


def sandbox_bin():
    """The machine's tool as a file: bb-sandbox, which its units, the sudo
    rule and the provisioner all name. aerie-sandbox is a command that runs
    it, never a second copy: the agent refreshed whichever this answered,
    and answering the new name left the file everything runs to go stale
    (met on the dev node, 10 Nov)."""
    return OLD_SANDBOX


def _head(path, n=400):
    try:
        with open(path, errors="replace") as f:
            return f.read(n)
    except OSError:
        return ""


def ensure(own_path="", say=lambda msg: None):
    """The new names made to answer on a machine that has only the old ones,
    by root, adding and never moving: a link for each folder, a command for
    the agent. What could not be made is said and left; the old names work."""
    if os.geteuid() != 0:
        return
    for new, old in ((NEW_ETC, OLD_ETC), (NEW_VAR, OLD_VAR)):
        try:
            if os.path.isdir(old) and not os.path.islink(old) and not os.path.lexists(new):
                os.symlink(old, new)
                say(f"{new} now answers as {old} does (a link; the Enroll script makes it the folder itself)")
        except OSError as e:
            say(f"{new} could not be made to answer ({e}); {old} is used as before")
    try:
        if own_path == OLD_CMD and not os.path.lexists(NEW_CMD):
            with open(NEW_CMD, "w") as f:
                f.write(f"#!/bin/sh\n# AerieOS's agent under its own name (names.py): the one installed here.\nexec {OLD_CMD} \"$@\"\n")
            os.chmod(NEW_CMD, 0o755)
            say(f"{os.path.basename(NEW_CMD)} now runs the agent here, as {os.path.basename(OLD_CMD)} does")
    except OSError as e:
        say(f"{NEW_CMD} could not be written ({e}); {os.path.basename(OLD_CMD)} is the command as before")
    try:
        # ...and put right where an agent of a day wrote the tool itself there.
        forward = f"exec {OLD_SANDBOX} "
        stale = os.path.isfile(NEW_SANDBOX) and not os.path.islink(NEW_SANDBOX) and forward not in _head(NEW_SANDBOX)
        if os.path.exists(OLD_SANDBOX) and (stale or not os.path.lexists(NEW_SANDBOX)):
            with open(NEW_SANDBOX, "w") as f:
                f.write(f"#!/bin/sh\n# AerieOS's tool for this machine, under its own name: bb-sandbox, as installed.\nexec {OLD_SANDBOX} \"$@\"\n")
            os.chmod(NEW_SANDBOX, 0o750)
    except OSError:
        pass
