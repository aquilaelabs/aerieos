#!/usr/bin/env python3
"""aerie tests root: the root tier.

What the root agent and the root helpers do in a folder an account controls
is only seen for real by root: a suite's node is an ordinary account, where
acting as another changes nothing, and the browser harness refuses to run
as root at all. The modules of scripts/dashboard/roottier plant a link
where root works and see that root's own file is as it was.

    roottier.py [--here] [--whole] [MODULE...]

As root, in a container: tools/root-tier.sh runs it in a throwaway one of
the controller's image, CI on every release, and `aerie devapp test
root-tier` in a space's dev instance. It makes folders, files and links
under a temporary folder and nowhere else, and still refuses a machine
that is not a container unless --here says this one is meant. A test that
skips here proved nothing, so a skip fails the tier.

A module that says NEEDS = "namespaces" is one whose subject is made of
mount and process namespaces (a pack's step in a view of its own), which
root in an ordinary container may not make. Where it may not, the module
is left out and named, with where it does run: the throwaway container is
started with that right and with --whole, under which a module left out
fails the tier, so the tier CI runs is never short of one.
"""
import ctypes
import importlib
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TIER = os.path.normpath(os.path.join(HERE, "..", "dashboard", "roottier"))


def in_container():
    return os.path.exists("/.dockerenv") or os.path.exists("/run/.containerenv") or bool(os.environ.get("container"))


def refusal(uid, contained, here):
    """Why the tier does not run as it was started, or ""."""
    if uid != 0:
        return ("the root tier runs as root, which this is not: tools/root-tier.sh IMAGE runs it in a throwaway "
                "container where docker answers, and `aerie devapp test root-tier` in a space's dev instance")
    if not contained and not here:
        return ("this is root on a machine, not in a container: the root tier works under a temporary folder alone, "
                "and --here says this machine is meant")
    return ""


CLONE_NEWNS, CLONE_NEWPID = 0x00020000, 0x20000000


def may_namespace():
    """Whether root here may make a mount and a process namespace: asked of
    the kernel in a child, which is the only thing that ends up in one."""
    pid = os.fork()
    if pid == 0:
        try:
            libc = ctypes.CDLL(None, use_errno=True)
            os._exit(0 if libc.unshare(CLONE_NEWNS | CLONE_NEWPID) == 0 else 1)
        except BaseException:                                   # noqa: BLE001 (a child that must never return)
            os._exit(1)
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) == 0


HAS = {"namespaces": (may_namespace, "root to make mount and process namespaces, which this container may not: "
                                     "tools/root-tier.sh runs it in one that may")}


def modules(names):
    """The tier's modules by name, every one or the ones asked for (a
    name may go on to a class or a test, which is how it is loaded)."""
    if names:
        return sorted({n.split(".")[0] for n in names})
    return sorted(f[:-3] for f in os.listdir(TIER) if f.startswith("test_") and f.endswith(".py"))


def lacking(mod, has=None):
    """What a module needs that this machine does not give, in words, or ""."""
    need = getattr(mod, "NEEDS", "")
    if not need:
        return ""
    can, words = (has or HAS).get(need, (lambda: False, f"{need}, which this runner does not know"))
    return "" if can() else words


def main(argv):
    here, whole_asked = "--here" in argv, "--whole" in argv
    names = [a for a in argv if not a.startswith("-")]
    no = refusal(os.geteuid(), in_container(), here)
    if no:
        print(f"[root-tier] {no}", file=sys.stderr)
        return 2
    sys.path.insert(0, TIER)
    # The coding agents' packs the tests work with (scripts/aerie's unit
    # tier names the same): no agent comes with AerieOS.
    os.environ.setdefault("AERIE_TEST_AGENT_PACKS", os.path.join(os.path.dirname(TIER), "..", "..", "test", "agent-packs"))
    load = unittest.defaultTestLoader
    suite, left = unittest.TestSuite(), []
    for name in modules(names):
        mod = importlib.import_module(name)
        why = lacking(mod)
        if why:
            left.append(name)
            print(f"[root-tier] not run here: {name} needs {why}", file=sys.stderr)
            continue
        mine = [n for n in names if n.split(".")[0] == name and "." in n]
        suite.addTests(load.loadTestsFromNames(mine) if mine else load.loadTestsFromModule(mod))
    r = unittest.TextTestRunner(verbosity=2).run(suite)
    for test, why in r.skipped:
        print(f"[root-tier] skipped, which proves nothing here: {test.id()} ({why})", file=sys.stderr)
    whole = r.wasSuccessful() and not r.skipped and r.testsRun > 0 and not (left and whole_asked)
    if r.testsRun == 0:
        print("[root-tier] no test ran", file=sys.stderr)
    short = f"; {len(left)} left out, which {'fails the whole tier' if whole_asked else 'the throwaway container runs'}: {', '.join(left)}" if left else ""
    print(f"[root-tier] {r.testsRun} ran as root: {'every one holds' if whole else 'NOT every one holds'}{short}")
    return 0 if whole else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
