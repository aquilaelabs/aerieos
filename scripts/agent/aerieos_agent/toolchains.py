"""The toolchain store, scoped by platform: what is installed, who uses it, and what a session's environment gets from it."""
import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
from . import names
from .base import (
    APK_BIN,
    APT_CACHE_BIN,
    DNF_BIN,
    NETCUT_BIN,
    NETCUT_SUDOERS,
    NODE_JSON,
    PACMAN_BIN,
    ROOT_BUNDLE_DIR,
    XBPS_QUERY_BIN,
    ZYPPER_BIN,
    _probe,
    _probe_died,
    log,
    write_atomic,
)
from .stores import STORE_TOOLS, _lay_path, store_layout, tc_root, tc_scope
from .backends import _have, pkg_backend


def tc_dir(store, name, entry, action):
    """The directory a toolchain job would replace or remove, or "" when it
    replaces nothing in place: a toolchain not installed yet, or a versioned
    Android package, whose new version installs beside the old."""
    src = (entry or {}).get("source") or {}
    if name.startswith("android:"):
        if src.get("versioned") and action == "install":
            return ""
        pkg = str(src.get("package") or name.split(":", 1)[1])
        d = os.path.join(store, "android", *pkg.split(";"))
    else:
        d = os.path.join(store, name)
    return d if os.path.isdir(d) else ""


# ---- a toolchain kept on the node's own disk ------------------------------
# A tool that cannot run from a network share says so in its entry
# (source.local_disk, a pack's install.local_disk: one sentence, why).
# Flutter's does: its tools take an exclusive lock on a file they only
# read, which an NFS share refuses, so its first run there retried for good
# and its install ran out its limit. Where this node's toolchain store is a
# share and the agent is root, such a toolchain's folder is made on the
# node's own disk and mounted at its place in the store, so the installer,
# a job and a session's view (whose bind of the store carries what is
# mounted in it) all find it where they look. The mount is put back at
# every start of the agent and goes with the toolchain. An entry that does
# not say it stays in the store, so the node's disk holds only what needs
# it. Where the agent is not root nothing is placed, and the installer
# refuses the install at once with the entry's sentence (sdk.sh).
OWN_ROOT = "/var/lib/aerieos/toolchains-own"
OWN_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
# What a network share is mounted as, by the start of its filesystem's
# name: the installer's own list (sdkmeta.py SHARE_FS), which
# unit/test_toolchain_own_disk.py holds this one to.
SHARE_FS = ("nfs", "cifs", "smb", "9p", "virtiofs", "ceph", "afs", "lustre", "beegfs",
            "fuse.sshfs", "fuse.rclone", "fuse.glusterfs", "fuse.s3fs", "fuse.davfs")
_own_said = set()


def fs_type(path):
    """What the filesystem holding `path` is mounted as, from this
    process's mount table, or "" when it cannot be read."""
    real, best, kind = os.path.realpath(path), "", ""
    try:
        with open("/proc/self/mountinfo", encoding="utf-8", errors="replace") as f:
            for line in f:
                left, _, right = line.partition(" - ")
                at = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), (left.split() + [""] * 5)[4])
                if at and (real == at or real.startswith(at.rstrip("/") + "/")) and len(at) >= len(best):
                    best, kind = at, (right.split() + [""])[0]
    except OSError:
        return ""
    return kind


def on_share(path):
    """Whether `path` is on a network share, by what it is mounted as."""
    return fs_type(path).startswith(SHARE_FS)


def tc_own(name):
    """Where a toolchain kept on this node's own disk is."""
    return os.path.join(OWN_ROOT, name)


def tc_wants_own(store, name, entry):
    """Whether this toolchain is to be kept on the node's own disk: its entry
    says it cannot run from a share (source.local_disk), this node's store
    is one, and this agent is root on a system that can mount a folder at
    another's place."""
    src = (entry or {}).get("source") or {}
    return bool(src.get("local_disk")) and bool(OWN_NAME.fullmatch(name or "")) and os.geteuid() == 0 \
        and os.uname().sysname == "Linux" and bool(store) and os.path.isdir(store) and on_share(store)


def _as(who, argv, timeout=120):
    """One small command as the job account (`who`, drop_privileges' words),
    which is whose the store's folders are: (ok, what it said)."""
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, **(who or {}))
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)
    return r.returncode == 0, (r.stderr or r.stdout or "").strip()[:300]


def tc_place(store, name, entry, who, say):
    """The toolchain's folder made on this node's own disk, the job
    account's, and mounted at its place in the store. True when it is
    there (already or now). What an install that did not finish left in the
    store is cleared first; a whole install found there is left as it is."""
    own, at = tc_own(name), os.path.join(store, name)
    if os.path.ismount(at):
        return True
    tool = str(((entry or {}).get("layout") or {}).get("tool") or "")
    try:
        held = os.path.isdir(at) and bool(os.listdir(at))
    except OSError:
        held = True
    if os.path.islink(at) or (os.path.lexists(at) and not os.path.isdir(at)):
        say(f"{at} is not a folder, so {name} is not put on this node's own disk\n")
        return False
    if held:
        if tool and not tool.startswith("root:") and os.path.exists(os.path.join(at, tool)):
            return False
        say(f"clearing what an install that did not finish left in {at}\n")
        ok, why = _as(who, ["rm", "-rf", "--", at], timeout=900)
        if not ok:
            say(f"could not clear {at}: {why}\n")
            return False
    try:
        os.makedirs(OWN_ROOT, mode=0o755, exist_ok=True)
        if os.path.isdir(own):
            shutil.rmtree(own)
        os.mkdir(own, 0o755)
        if who:
            os.chown(own, who["user"], who["group"])
    except OSError as e:
        say(f"could not make {own}: {e}\n")
        return False
    ok, why = _as(who, ["mkdir", "-p", "--", at])
    if ok:
        ok, why = _as({}, ["mount", "--bind", own, at])
    if not ok:
        say(f"could not put {name} on this node's own disk: {why}\n")
        with contextlib.suppress(OSError):
            os.rmdir(own)
        return False
    say(f"{name} is kept on this node's own disk ({own}), mounted at {at}: the store is a share, which its entry says it cannot run from\n")
    return True


def tc_unplace(store, name, who, say):
    """A toolchain kept on this node's own disk taken away: its mount, its
    folder on the disk and its place in the store. Nothing to do for one
    that was never placed."""
    own, at = tc_own(name), os.path.join(store, name)
    if not OWN_NAME.fullmatch(name or "") or not (os.path.ismount(at) or os.path.isdir(own)):
        return
    if os.path.ismount(at):
        ok, why = _as({}, ["umount", at])
        if not ok:
            say(f"could not take {name}'s mount off {at}: {why}\n")
            return
    shutil.rmtree(own, ignore_errors=True)
    _as(who, ["rmdir", "--", at])


def tc_replace(store, who, say=log):
    """Every toolchain kept on this node's own disk mounted at its place
    again: a restart of the machine drops the mounts and keeps the folders.
    One whose place holds something else is left alone, and each failure is
    said once."""
    if os.geteuid() != 0 or not store or not os.path.isdir(store) or not os.path.isdir(OWN_ROOT):
        return
    for name in sorted(os.listdir(OWN_ROOT)):
        own, at = tc_own(name), os.path.join(store, name)
        if not OWN_NAME.fullmatch(name) or not os.path.isdir(own) or os.path.ismount(at):
            continue
        try:
            if not os.listdir(own):
                os.rmdir(own)
                continue
            if os.path.islink(at) or (os.path.isdir(at) and os.listdir(at)):
                raise OSError(f"{at} holds something else")
        except OSError as e:
            if name not in _own_said:
                _own_said.add(name)
                say(f"toolchains: {name} is on this node's own disk and not at its place in the store ({e})")
            continue
        ok, why = _as(who, ["mkdir", "-p", "--", at])
        if ok:
            ok, why = _as({}, ["mount", "--bind", own, at])
        if ok:
            _own_said.discard(name)
            say(f"toolchains: {name}, kept on this node's own disk, is mounted at {at} again")
        elif name not in _own_said:
            _own_said.add(name)
            say(f"toolchains: could not mount {name} at {at}: {why}")


# The recipes `aerie toolchains update` knows (sdk.sh sdk_update); an android:*
# package is updated by sdkmanager. Any other is updated by a remove and an
# install, whatever its catalog says.
UPDATE_VERBS = ("flutter", "dotnet", "swift", "playwright")


def tc_verbs(store, name, entry, action):
    """The aerie toolchains verbs a job runs for one name, in order. An install
    of a toolchain that is there already is an update: `update` for a recipe
    that verb knows, and for the rest a remove and then the install
    ("have it uninstall and reinstall automatically"),
    where aerie toolchains install alone dies with "already installed" on a
    fresh_only recipe. Swift is updatable and fresh_only both, and this
    sent it to `install` on a node, which refused it every time.
    Not installed, or any other action: the one verb."""
    src = (entry or {}).get("source") or {}
    if action != "install" or src.get("versioned") or not tc_dir(store, name, entry, action):
        return [action]
    if name in UPDATE_VERBS or name.startswith("android:"):
        return ["update"]
    if src.get("fresh_only") or not (entry or {}).get("updatable"):
        return ["remove", "install"]
    return ["install"]


def tc_users(path, limit=8):
    """The processes using anything under `path`: as their program, a
    library or a jar they have open, or the directory they run in. Each as
    {pid, what, project}, the project from the AERIE_PROJECT a session's
    processes carry. Read from /proc, which an agent that is root sees
    whole; one that is not sees its own account's, and says no more than it
    can (an update under a running build is refused,
    naming whose it is)."""
    root = os.path.realpath(path).rstrip("/") + "/"
    inside = lambda p: (p or "").startswith(root) or (p or "") + "/" == root  # noqa: E731
    out = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit() or int(pid) == os.getpid():
            continue
        base = f"/proc/{pid}"
        try:
            hit = inside(os.readlink(f"{base}/exe")) or inside(os.readlink(f"{base}/cwd"))
            if not hit:
                with open(f"{base}/maps", encoding="utf-8", errors="replace") as f:
                    hit = any(inside(ln.split(None, 5)[-1].strip()) for ln in f if "/" in ln)
            if not hit:
                for fd in os.listdir(f"{base}/fd"):
                    with contextlib.suppress(OSError):
                        if inside(os.readlink(f"{base}/fd/{fd}")):
                            hit = True
                            break
            if not hit:
                continue
            with open(f"{base}/comm", encoding="utf-8", errors="replace") as f:
                what = f.read().strip()
            # ...and the program it runs, where it is an interpreter's (the
            # first argument that is a path): a language server and a test
            # run are both "node" by that name.
            with contextlib.suppress(OSError), open(f"{base}/cmdline", "rb") as f:
                ran = next((a.decode("utf-8", "replace") for a in f.read().split(b"\0")[1:4]
                            if b"/" in a and not a.startswith(b"-")), "")
                ran = re.sub(r"[^A-Za-z0-9._+-]", "", os.path.basename(ran))[:40]
                if ran and ran != what:
                    what = f"{what} ({ran})"
            project = ""
            with contextlib.suppress(OSError), open(f"{base}/environ", "rb") as f:
                # Under today's name or one a session started before still has.
                said = dict(kv.split(b"=", 1) for kv in f.read().split(b"\0") if b"=" in kv)
                for key in names.keys("PROJECT"):
                    if key.encode() in said:
                        project = said[key.encode()].decode("utf-8", "replace")[:80]
                        break
        except (OSError, ValueError):
            continue
        out.append({"pid": int(pid), "what": what, "project": project})
        if len(out) >= limit:
            break
    return out


def tc_unfinished(store, name, entry):
    """Whether what the store holds of this toolchain is an install that did
    not finish: the installer's marker beside its folder (sdk.sh
    sdk_mark_partial), or a folder with something in it and no tool its
    layout runs. Nothing in such a folder was ever offered to a session."""
    if not OWN_NAME.fullmatch(name or ""):
        return False
    d = os.path.join(store, name)
    if os.path.exists(os.path.join(store, f".bb-installing.{name}")):
        return True
    tool = str(((entry or {}).get("layout") or {}).get("tool") or "")
    try:
        held = os.path.isdir(d) and bool(os.listdir(d))
    except OSError:
        return False
    return held and bool(tool) and not tool.startswith("root:") and not os.path.exists(os.path.join(d, tool))


def tc_end_leftovers(d, users, say, tries=5):
    """What still runs from an install that did not finish, ended: its own
    first run or a version probe of it that never came back (Flutter's
    start retried a lock for days on a share that refuses it, and held the
    folder so the next install was refused as in use, until somebody ended
    it by hand as root). Only as root, and never a session's process: one
    of those is somebody's work and the refusal stands. Returns what is
    still using the folder afterwards."""
    if os.geteuid() != 0 or any(u.get("project") for u in users):
        return users
    left = ", ".join("{} (pid {})".format(u["what"], u["pid"]) for u in users)
    say(f"ending what an install that did not finish left running: {left}\n")
    for _ in range(tries):
        for u in users:
            with contextlib.suppress(OSError):
                os.kill(u["pid"], signal.SIGKILL)
        time.sleep(0.4)
        users = tc_users(d)
        if not users or any(u.get("project") for u in users):
            break
    return users


def tc_end_named(d, users, pids, say, tries=8):
    """The processes a person chose to end so an install can go on: those
    of `users` whose pid is among `pids`, as the refusal before it named
    them and the person read them. Asked to stop, then ended; only as
    root, and only what is using the folder now, so a pid that has since
    become some other program is never touched. Whatever else uses the
    folder stands, and the refusal names it. Returns what is still using
    the folder afterwards."""
    named = [u for u in users if u["pid"] in set(pids)]
    if not named:
        return users
    if os.geteuid() != 0:
        say("nothing was ended: this node's agent does not run as root, so what holds it is ended on the node itself\n")
        return users
    say("ending what a person chose to end: " + ", ".join("{} (pid {})".format(u["what"], u["pid"]) for u in named) + "\n")
    for i in range(tries):
        for u in named:
            with contextlib.suppress(OSError):
                os.kill(u["pid"], signal.SIGTERM if i < 4 else signal.SIGKILL)
        time.sleep(0.5)
        users = tc_users(d)
        named = [u for u in users if u["pid"] in set(pids)]
        if not named:
            break
    return users


def tc_users_said(name, users):
    """Who is using a toolchain, for the job's log: each on a line of its
    own with its pid and its space's session, then the refusal in one
    sentence with neither, the line a page shows."""
    who = "".join(f"  in use by {u['what']} (pid {u['pid']}{', ' + u['project'] + chr(39) + 's session' if u['project'] else ''})\n"
                  for u in users)
    return who + f"refused: {name} is in use, so it was left as it is: try again once that has finished\n"


def share_images(store, say=None):
    """The standing rule of the layout, kept each hello: the Android system
    images live once under <store>/shared/android/system-images, and this
    scope's android/system-images is a symlink to them. A scope whose
    android tree grew a real directory there (a first install on a fresh
    store) has it moved under shared and linked; a scope with an android
    tree and no images gets the link so an install lands in the shared
    copy from the start."""
    say = say or (lambda t: log(t))
    if not store or not os.path.isdir(store):
        return
    scoped = os.path.join(store, tc_scope())
    mine = os.path.join(scoped, "android", "system-images")
    shared = os.path.join(store, "shared", "android", "system-images")
    if os.path.islink(mine):
        return
    if os.path.isdir(mine):
        try:
            if not os.path.isdir(shared):
                os.makedirs(os.path.dirname(shared), exist_ok=True)
                os.rename(mine, shared)
            else:
                # Both exist: fold what is only here into the shared copy.
                for e in os.listdir(mine):
                    if not os.path.exists(os.path.join(shared, e)):
                        os.rename(os.path.join(mine, e), os.path.join(shared, e))
                if os.listdir(mine):
                    say(f"toolchain store: {mine} still holds images the shared copy also has: "
                        "remove it by hand and the link is made on the next start")
                    return
                os.rmdir(mine)
            say("toolchain store: the android system images are shared across platforms")
        except OSError as ex:
            say(f"toolchain store: could not share the system images: {ex}")
            return
    if os.path.isdir(shared) and os.path.isdir(os.path.join(scoped, "android")) and not os.path.lexists(mine):
        with contextlib.suppress(OSError):
            os.symlink(os.path.relpath(shared, os.path.dirname(mine)), mine)


# The census's two readings of the store run programs out of it (java
# -version, the store's own listing), and a toolchain job replaces and
# removes those folders: a program started from a folder being removed
# holds its files open, which on a store that is a share leaves them there
# with nothing behind them and fails the remove. So the two never overlap:
# a job that changes the store waits for a reading under way, and a reading
# asked for while one runs answers what the last one found.
_CHANGING = [0]
_COUNT_LOCK = threading.Lock()
_READING = threading.Lock()
_READ = {}


@contextlib.contextmanager
def store_changing():
    """Around a job that changes the toolchain store."""
    with _COUNT_LOCK:
        _CHANGING[0] += 1
    with _READING:
        pass                               # a reading under way ends first
    try:
        yield
    finally:
        with _COUNT_LOCK:
            _CHANGING[0] -= 1


def _read_kept(key, read):
    """`read()`'s answer, or the last one while a job is changing the
    store. A first reading has none to answer with and is taken."""
    if _CHANGING[0] and key in _READ:
        return dict(_READ[key])
    with _READING:
        if _CHANGING[0] and key in _READ:
            return dict(_READ[key])
        got = read()
    _READ[key] = dict(got)
    return got


def _toolchains(state):
    """What this node can build with: on PATH, or in its toolchain store.
    The census's `toolchains` is what package-build placement selects on."""
    return _read_kept("toolchains", lambda: _toolchains_now(state))


def _toolchains_now(state):
    tc = {}
    store = tc_root(state)
    by_report = {}
    for entry in store_layout(state):
        if entry.get("reports") and entry.get("tool"):
            by_report[entry["reports"]] = entry

    def find(name):
        entry = by_report.get(name)
        if store and entry:
            p = _lay_path(store, entry, entry["tool"])
            if os.path.exists(p):
                return p
        for rel in STORE_TOOLS.get(name, ()):
            p = os.path.join(store, rel)
            if store and os.path.exists(p):
                return p
        return shutil.which(name)
    j = find("java")
    if j:
        out, dead = _probe([j, "-version"])
        if dead:
            _probe_died("java", j, out, dead)
        else:
            m = re.search(r'version "([^"]+)"', out)
            tc["java"] = m.group(1) if m else "present"
    for name in ("flutter", "dotnet", "node", "go", "swift", "cargo"):
        p = find(name)
        if p and os.path.isfile(p):
            arg = "version" if name == "go" else "--version"
            key = "rust" if name == "cargo" else name
            out, dead = _probe([p, arg], timeout=20)
            if dead:
                _probe_died(key, p, out, dead)
            else:
                tc[key] = _clean_version((out.splitlines() or [""])[0])
    p = find("android-sdk")
    if p and os.path.isfile(p):
        tc["android-sdk"] = "present"
    p = find("emulator")
    if p and os.path.isfile(p):
        tc["emulator"] = "present"
    p = find("adb")
    if p and os.path.isfile(p):
        tc["adb"] = "present"
    p = find("web-ext")
    if p and os.path.isfile(p):
        tc["web-ext"] = "present"
    return tc


def _clean_version(text):
    """A version line, or "present" when the tool answered with something
    else. `flutter --version` as root leads with "Woah! You appear to be
    trying to run flu…" and rustup with "error: rustup could not choose a
    version". Both mean the thing is there, and neither is a version, so
    putting them on a row as one is worse than saying nothing."""
    line = (text or "").strip()
    if not line or not re.search(r"\d+\.\d+", line[:80]) or re.match(
            r"(?i)\s*(error|warning|woah|note)\b", line):
        return "present"
    return line[:40]


def extract_sandbox_tool(text):
    """The bb-sandbox script embedded in provision-linux.sh: the body of its
    BBSANDBOX heredoc, or "" when the marker pair is not there."""
    m = re.search(r"<<'BBSANDBOX'\n(.*?)\nBBSANDBOX\n", text, re.S)
    return (m.group(1) + "\n") if m else ""


def root_catalog(into):
    """read_catalog() for what root does on a recipe's word (its system
    packages): from root's own copy of the bundle where this agent is root,
    since the copy in the store at `into` is the jobs account's to write."""
    return read_catalog(os.path.join(ROOT_BUNDLE_DIR, "current") if os.geteuid() == 0 else into)


def read_catalog(into):
    """The catalog the bundle carries, or {} when it cannot be read, with the
    tool packs a person added (config/toolpacks.json beside it) among
    its toolchains. Where the bundle carries the vetted catalog's newer
    rows (config/toolchains.catalog.json, the shipped rows with those in
    their places), that file is the one read: the shipped one goes as its
    release signed it."""
    cat = None
    for name in ("toolchains.catalog.json", "toolchains.json"):
        try:
            with open(os.path.join(into, "config", name)) as f:
                cat = json.load(f)
            break
        except (OSError, ValueError):
            continue
    if cat is None:
        return {}
    try:
        with open(os.path.join(into, "config", "toolpacks.json")) as f:
            packs = json.load(f).get("toolchains") or []
    except (OSError, ValueError, AttributeError):
        packs = []
    if isinstance(cat, dict) and isinstance(cat.get("toolchains"), list) and packs:
        names = {p.get("name") for p in cat["toolchains"] if isinstance(p, dict)}
        cat["toolchains"] = cat["toolchains"] + [p for p in packs if isinstance(p, dict)
                                                 and p.get("name") and p["name"] not in names]
    return cat


# A system package's name, the one shape a recipe's is held to before a
# package manager is handed it: a letter or digit, then letters, digits and
# . + : _ -, eighty at most, not ending in - (apt reads a trailing one as
# "remove"; a trailing + is its "install", and real names end in it: g++,
# and gcc-c++ for dnf and zypper). Nothing that begins with a dash, no path, no
# address. Portage alone names a package category/name, each half of that
# shape, and never a file of its own kinds. The controller holds a
# recipe's names to the same (packformat.system_name_ok).
PKG_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+:_-]{0,79}")
EMERGE_FILES = (".ebuild", ".tbz2", ".gpkg.tar", ".xpak")


def pkg_name_ok(fam, name):
    """Whether `name` is a package's name for the family `fam` (PKG_NAME)."""
    name = str(name)
    parts = name.split("/") if fam == "emerge" else [name]
    if len(parts) > 2 or (fam == "emerge" and name.endswith(EMERGE_FILES)):
        return False
    return all(PKG_NAME.fullmatch(x) and x[-1] != "-" for x in parts)


def sysdeps_refused(cat, name, fam):
    """The entries of a recipe's system packages for `fam` that are not
    package names (pkg_name_ok), an alternative of one among them: what a
    job refuses the recipe's packages for."""
    recipe = next((p for p in cat.get("toolchains") or [] if p.get("name") == name), {})
    want = [str(x) for x in ((recipe.get("system") or {}).get(fam) or []) if x][:SYSDEPS_MAX] if fam else []
    return [e for e in want if not all(pkg_name_ok(fam, a) for a in e.split("|") if a)]


def pkg_available(fam, name):
    """Whether this machine's repositories carry `name`: how a recipe entry
    naming alternatives picks the one this release has. A library renamed
    between releases (libasound2 became libasound2t64 in Ubuntu 24.04 and
    Debian 13) is one entry, "libasound2t64|libasound2", rather than a list
    that fails the whole install on every release but one: apt refuses the
    lot when one name is unknown. True when it cannot tell, so the first
    alternative is tried and its failure is the package manager's to say."""
    argv = {"apt": [APT_CACHE_BIN, "show", "-q", "--", name],
            "dnf": [DNF_BIN, "-q", "info", "--", name],
            "zypper": [ZYPPER_BIN, "-q", "-n", "search", "-x", "--", name],
            "pacman": [PACMAN_BIN, "-Si", "--", name],
            "apk": [APK_BIN, "search", "-x", "--", name],
            "xbps": [XBPS_QUERY_BIN, "-R", "--", name]}.get(fam)
    if not pkg_name_ok(fam, name):
        return False
    if not argv or not _have(argv[0]):
        return True
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=120, check=False)
    except (OSError, subprocess.SubprocessError):
        return True
    if fam == "apk":                    # exits 0 either way; found is output
        return p.returncode == 0 and bool(p.stdout.strip())
    return p.returncode == 0


# The most system packages one recipe may name: a bound on what a catalog
# can make a machine install, not a guess at what any needs. It was 64, and
# Playwright with WebKit's libraries is 76 on apt; what was past it was
# dropped without a word, and WebKit installed and could not launch.
SYSDEPS_MAX = 160


def sysdeps_missing(cat, name, fam, query):
    """(the recipe's system packages missing on this machine, and (family,
    names) when its recipe lists them for another family only). Asked by
    exit code, never by output: dpkg -s and pacman -Q both print a sentence
    on stderr for a missing package, which read as "installed" when the
    text was the test, and rpm -q prints "not installed" on stdout. An
    entry that is not a package's name (sysdeps_refused) is asked of nothing
    and is in no answer."""
    recipe = next((p for p in cat.get("toolchains") or [] if p.get("name") == name), {})
    system = recipe.get("system") or {}
    want = [str(x) for x in (system.get(fam) or []) if x][:SYSDEPS_MAX] if fam else []
    want = [e for e in want if all(pkg_name_ok(fam, a) for a in e.split("|") if a)]
    if not want:
        other = next((k for k in ("apt", "dnf", "pacman", "zypper", "apk", "xbps", "emerge")
                      if k != fam and system.get(k)), "")
        return [], ((other, [str(x) for x in system[other][:SYSDEPS_MAX]]) if other else None)
    def installed(x):
        try:
            return subprocess.run(query + ["--", x], capture_output=True, timeout=30,
                                  check=False).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False
    missing = []
    for entry in want:
        # "a|b": met by whichever is installed, and when neither is, the
        # first this machine's repositories carry is the one to install.
        alts = [a for a in entry.split("|") if a] or [entry]
        if not query:
            missing.append(alts[0])    # emerge: no query, --noreplace skips the installed
            continue
        if any(installed(a) for a in alts):
            continue
        missing.append(next((a for a in alts if pkg_available(fam, a)), alts[0])
                       if len(alts) > 1 else alts[0])
    return missing, None


def held_recipes(state, cat):
    """The catalog recipes with system packages whose directory the store
    holds, complete or not: browsers from before the module still need the
    libraries."""
    store = tc_root(state)
    if not store:
        return []
    lay = {e["name"]: e for e in store_layout(state) if e.get("name")}
    out = []
    for p in cat.get("toolchains") or []:
        name = p.get("name")
        if not name or not p.get("system"):
            continue
        e = lay.get(name) or {}
        # By the recipe's own tool where the layout names one: every
        # android:* recipe shares the directory `android`, so the directory
        # existing said the emulator was held on a node that had installed
        # only the command-line tools, and the page asked for the
        # emulator's libraries on every such node.
        tool = e.get("tool")
        if tool:
            held = os.path.exists(_lay_path(store, e, tool))
        else:
            held = os.path.isdir(os.path.join(store, e.get("dir") or name))
        if held:
            out.append(name)
    return out


def sysdeps_now(state):
    """The census's answer: {family, unmet: {recipe: [pkg]}},
    from the bundle the store already holds; nothing until one is there."""
    store = tc_root(state)
    into = os.path.join(store, ".bb", "current") if store else ""
    if not into or not os.path.isdir(into):
        return {}
    cat = root_catalog(into)
    fam, query, _ = pkg_backend()
    if not fam or not cat:
        return {}
    unmet = {}
    for name in held_recipes(state, cat):
        missing, _ = sysdeps_missing(cat, name, fam, query)
        if missing:
            unmet[name] = missing
    return {"family": fam, "unmet": unmet}


def sdk_images(state):
    """The android system images in this node's toolchain store, and which of
    its AVDs are built on each.

    A directory walk, deliberately, and not `aerie emu images`, which is the same
    listing plus a `du -sk` per image. The controller's own copy can afford
    that; a node cannot. The toolchain store is commonly an NFS export here
    and the tree runs to tens of gigabytes, so a size measured every census
    would be minutes of stat traffic every ten minutes for a number the
    catalog already knows: an image is a guest artifact, identical on every
    host, and its download size comes from Google's index on the controller.

    The AVD half is not derivable anywhere else, which is why it is here. An
    AVD names one image exactly (`image.sysdir.1=system-images/android-36/
    google_apis/x86_64/`) and will not boot without it, so it is the whole
    of the answer to "can this one go?".
    """
    stores = state.get("stores") or {}
    store = tc_root(state)
    if not store:
        return []
    base = os.path.join(store, "android", "system-images")
    rows = []
    for api in sorted(_listdir(base))[:64]:
        for kind in sorted(_listdir(os.path.join(base, api)))[:16]:
            for abi in sorted(_listdir(os.path.join(base, api, kind)))[:8]:
                d = os.path.join(base, api, kind, abi)
                if not os.path.isdir(d) or not _listdir(d):
                    continue          # an empty directory is not an image
                rows.append({"id": f"system-images;{api};{kind};{abi}",
                             "api": api, "kind": kind, "abi": abi, "avds": []})
    if not rows:
        return rows
    by_id = {r["id"]: r for r in rows}
    home = os.path.join(stores.get("data") or "/tmp", "avd")   # as sdk_env sets it
    for name in sorted(_listdir(home))[:64]:
        if not name.endswith(".avd"):
            continue
        try:
            with open(os.path.join(home, name, "config.ini"), encoding="utf-8",
                      errors="replace") as f:
                text = f.read(65536)
        except OSError:
            continue
        # Spaces around the = are allowed: avdmanager writes them, the
        # emulator's own rewrites do not, and both turn up in one directory.
        m = re.search(r"(?m)^\s*image\.sysdir\.1\s*=\s*(\S+)", text)
        if not m:
            continue
        want = m.group(1).rstrip("/").replace("/", ";")
        if want in by_id:
            by_id[want]["avds"].append(name[:-4])
    return rows


def _listdir(path):
    if not path:
        return []
    try:
        return [x for x in os.listdir(path) if not x.startswith(".")]
    except OSError:
        return []


def sdk_env(state, who=None, layout_env=True):
    """The environment a job runs with on this node: the toolchain store as
    the toolchain store root, its android/ directory as ANDROID_HOME, its jdk as
    JAVA_HOME, every toolchain it holds on PATH, and AVDs under the data
    store. What the image gets from its Dockerfile, a node gets from here.
    Without `layout_env`, none of the variables the toolchains' layouts set
    (JAVA_HOME and its like): an installer's environment, where one a pack
    set would steer what it downloads.

    EVERY job, not only a bb verb. It used to be applied in the bb branch of
    Job.exec alone, so `aerie build` and `aerie test` (a plain exec) ran with a
    bare PATH: measured on a real node, java and go were both NOT-ON-PATH
    and JAVA_HOME unset, on a node whose census reported java 21.0.12.1 and
    go present. The placement gate said yes and then ./gradlew could not
    find a compiler (bug #45).
    """
    stores = state.get("stores") or {}
    store = tc_root(state)
    env = {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), "LANG": "C.UTF-8"}
    if store:
        android = os.path.join(store, "android")
        env.update({"SDK_ROOT": store, "BUILDER_HOME": store, "AERIE_NODE_TOOLCHAINS": "1",
                    # The scope bb scopes by (common.sh sdk_scope), so a aerie run
                    # here installs into and reads this node's own directory
                    # rather than the platform's shared one.
                    "AERIE_SDK_SCOPE": tc_scope(),
                    "ANDROID_HOME": android, "ANDROID_SDK_ROOT": android})
        front = []
        for entry in store_layout(state):
            for rel in entry.get("bin") or []:
                d = _lay_path(store, entry, rel)
                if os.path.isdir(d) and d not in front:
                    front.append(d)
            for k, v in (entry.get("env") or {}).items() if layout_env else ():
                # `=VALUE` is the value itself, not a path: what a toolchain
                # needs set beside where it is (Playwright told not to
                # sweep browsers another install of it did not ask for).
                # Where that toolchain is installed here and nowhere else: a
                # pack's reaches no job on a node that does not hold it.
                if v.startswith("="):
                    if os.path.isdir(_lay_path(store, entry, "")):
                        env.setdefault(k, v[1:])
                    continue
                d = _lay_path(store, entry, v)
                if os.path.exists(d):
                    env.setdefault(k, d)
        # The store ahead of the system PATH: a node that carries its own JDK
        # is meant to build with that one, not with whatever the distribution
        # happens to have.
        env["PATH"] = ":".join(front + [env["PATH"]])
    env["ANDROID_AVD_HOME"] = os.path.join(stores.get("data") or "/tmp", "avd")
    # Where CI logs are archived on this node (roadmap #24, step 4). The
    # workflows honor AERIE_CI_LOG_DIR and so does `aerie ci-log`; without it the
    # runner kept them under its own home, 0700, where a session on the node
    # (a different account) could not read them. The data store is the
    # one directory both accounts see, and the runner's .env (written by
    # _apply_runner) names the same path, so the archive and the reader
    # agree without either being configured by hand.
    env["AERIE_CI_LOG_DIR"] = ci_log_dir(state)
    # How many workers a test run here may use: the node's setting,
    # else its cores. A project's test command reads it as it likes;
    # AerieOS's own harness shards its suites across it.
    env["AERIE_TEST_WORKERS"] = str(state.get("test_workers") or os.cpu_count() or 1)
    return env


def ci_log_dir(state):
    return os.path.join((state.get("stores") or {}).get("data") or "/tmp", "ci-logs")


def runner_env_text(state):
    """The runner's .env: the SAME environment sdk_env hands every other job
    on this node, one KEY=VALUE per line, which the runner reads into every
    job it runs. It carried only AERIE_CI_LOG_DIR until 8 Sep, so a CI job's
    PATH was the bare system's, with no node, no Playwright and no store, while a
    session or a bb job on the same machine had the toolchain. The browser
    suite then skipped with exit 0 and every 'dashboard tests' run on
    that machine was green without running a test. Sorted, so the
    text is stable and runner_sync can compare it byte for byte.
    """
    return "".join(f"{k}={v}\n" for k, v in sorted(sdk_env(state).items()))


def sdk_verified(state):
    """How each toolchain in the store was checked when it was installed:
    {name: {algo, where}}, algo "none" with why where its publisher
    states nothing; a toolchain installed before this has no record and is
    left out."""
    store = tc_root(state)
    out = {}
    if not store:
        return out
    try:
        names = sorted(os.listdir(store))[:80]
    except OSError:
        return out
    for name in names:
        if name.startswith("."):
            continue
        with contextlib.suppress(OSError, ValueError):
            with open(os.path.join(store, name, ".bb-verified"), encoding="utf-8") as f:
                parts = f.readline().rstrip("\n").split("\t")
            algo = parts[0]
            if algo in ("sha1", "sha256", "sha512", "gpg"):
                out[name] = {"algo": algo, "where": (parts[2] if len(parts) > 2 else "")[:200]}
            elif algo == "none":
                out[name] = {"algo": "none", "where": (parts[1] if len(parts) > 1 else "")[:200]}
    return out


def netcut_sudoers(user, tool):
    """The sudo rule that lets the account a node's jobs run as cut the
    network for a declared pack's install steps: the one command, which
    runs what it is handed as that account again and never as root."""
    return (f"# Written by the AerieOS agent (R234): the one command {user}, the account this\n"
            f"# node's jobs run as, may run as root for a tool pack's install. It runs what it\n"
            f"# is handed as {user} again, in a network namespace that holds no network.\n"
            f"Defaults!{tool} !use_pty, !lecture\n"
            f"{user} ALL=(root) NOPASSWD: {tool}\n")


_PACK_STEPS = {}        # {(the helper as it stands, the account): whether it walls a step}: asked once for each


def pack_steps(state):
    """Where a pack's install steps run on this node, said before any is
    installed: {wall, docker}. `wall` is whether they get a view of their
    own, which is the helper root's agent keeps (bb-netcut), the job
    account's rule for it, and a machine that lets the helper make one:
    asked of the helper itself for an empty folder of that account's, as
    an install asks before it relies on it (sdk.sh sdk_wall), once for the
    helper as it stands. `docker` is whether the account they run as
    reaches a Docker daemon by its groups, which is what a step with no
    view of its own has in reach."""
    import grp
    import pwd
    import stat
    import tempfile
    user = str(state.get("user") or "")
    try:
        who = pwd.getpwnam(user) if user else pwd.getpwuid(os.geteuid())
    except KeyError:
        return {"wall": False, "docker": False}
    docker = False
    with contextlib.suppress(OSError, KeyError):
        gid = os.stat("/run/docker.sock").st_gid
        docker = gid == who.pw_gid or who.pw_name in grp.getgrgid(gid).gr_mem
    out = {"wall": False, "docker": bool(docker)}
    if os.geteuid() != 0 or not user or user == "root" or not os.path.isfile(NETCUT_SUDOERS):
        return out
    try:
        st = os.lstat(NETCUT_BIN)
    except OSError:
        return out
    if not (stat.S_ISREG(st.st_mode) and st.st_uid == 0 and not st.st_mode & 0o022 and st.st_mode & 0o100):
        return out
    key = (st.st_size, st.st_mtime_ns, who.pw_uid)
    if key not in _PACK_STEPS:
        made, d = False, ""
        try:
            d = tempfile.mkdtemp(prefix="aerie-wall.")
            os.chown(d, who.pw_uid, who.pw_gid)
            made = subprocess.run([NETCUT_BIN, "--own", os.path.realpath(d), "--keep-net", "--", "true"], cwd="/", timeout=30, check=False,
                                  env={"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8", "SUDO_UID": str(who.pw_uid)},
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
        except (OSError, subprocess.SubprocessError):
            made = False
        finally:
            if d:
                shutil.rmtree(d, ignore_errors=True)
        _PACK_STEPS.clear()
        _PACK_STEPS[key] = made
    out["wall"] = _PACK_STEPS[key]
    return out


def sdk_receipts(state):
    """What each pinned install left behind: {name: {commit, tree,
    files, bytes, at, before, net, and why where net is online}} from the
    first line of its .bb-receipt, which the installer writes (sdkmeta.py
    receipt). `tree` is one sha256 over every file's, `before` the tree the
    same commit made here the last time where that was another, `net` what
    its steps ran with (cut, open, or online with the entry's sentence as
    `why`). One installed before receipts has none and is left out."""
    store = tc_root(state)
    out = {}
    if not store:
        return out
    try:
        names = sorted(os.listdir(store))[:80]
    except OSError:
        return out
    hexd = set("0123456789abcdef")
    for name in names:
        if name.startswith("."):
            continue
        with contextlib.suppress(OSError, ValueError):
            with open(os.path.join(store, name, ".bb-receipt"), encoding="utf-8", errors="replace") as f:
                r = f.readline().rstrip("\n").split("\t")
            if len(r) < 6 or r[0] != "1" or len(r[2]) != 64 or not set(r[2]) <= hexd:
                continue
            before = r[6] if len(r) > 6 and len(r[6]) == 64 and set(r[6]) <= hexd else ""
            out[name] = {"commit": r[1][:64], "tree": r[2], "files": int(r[3]), "bytes": int(r[4]), "at": int(r[5]), "before": before,
                         # An entry that declares its downloads: whether its
                         # steps ran with the network cut, this node could
                         # not cut it, or the entry kept it (online).
                         "net": r[7] if len(r) > 7 and r[7] in ("cut", "open", "online") else ""}
            # ...and for one that kept it, the entry's own sentence: what
            # its installer downloads by itself, and from where.
            if out[name]["net"] == "online":
                out[name]["why"] = " ".join(r[8].split())[:300] if len(r) > 8 else ""
            # A pack's steps in a view of their own, or as this account
            # where this node walls none: the field after the sentence.
            if len(r) > 9 and r[9] in ("walled", "open"):
                out[name]["wall"] = r[9]
    return out


def jobs_who(state, env):
    """Popen's keywords for the account this node's jobs run as, its home
    put into `env`: who a root agent is when it asks anything of the
    toolchain store, which is that account's to write. {} where there is
    nobody to become (not root, or enrolled as root on purpose); KeyError
    when the account is not on this machine."""
    user = str(state.get("user") or "")
    if os.geteuid() != 0 or not user or user == "root":
        return {}
    import pwd
    pw = pwd.getpwnam(user)
    env.update({"HOME": pw.pw_dir, "USER": user, "LOGNAME": user})
    return {"user": pw.pw_uid, "group": pw.pw_gid, "extra_groups": []}


def sdk_versions(state):
    """What `aerie toolchains versions` reports on this node: {name: version}.

    It starts every tool once to ask its version, 4 s on a quiet node and 16 s
    on one with VMs at work, and the first hello of a process waited for it
    with the node away meanwhile, at every start and every update. So the
    first answer of a process is the last one's, kept beside node.json for
    the same store, and the store is read right after that hello
    (listing_owed)."""
    if "versions" not in _READ and not _OWED[0]:
        kept = _listing_kept(state)
        if kept:
            _OWED[0] = True
            return kept
    got = _read_kept("versions", lambda: _sdk_versions_now(state))
    _OWED[0] = False
    _listing_keep(state, got)
    return got


def sdk_versions_moved(state, names):
    """The listing with `names` alone asked again: what a job that installed
    or removed them says before its end, a third of a second a name where
    the whole listing starts every tool there is (eight seconds on a quiet
    node, far longer on one that has just booted). The rest is the last
    listing's, and the census that follows the job reads it all. With no
    listing to lay them over, or no names, the whole one is read."""
    names = [n for n in (re.sub(r"[^A-Za-z0-9:._-]", "", n) for n in names or [] if isinstance(n, str))
             if n and not n.startswith("-")][:40]
    last = _READ.get("versions") or _listing_kept(state)
    if not names or not last:
        return sdk_versions(state)
    with _READING:
        got = _sdk_versions_now(state, names)
    new = {k: v for k, v in last.items() if k not in names}
    new.update(got)
    _READ["versions"] = dict(new)
    _listing_keep(state, new)
    return new


LISTING_KEPT = os.path.join(os.path.dirname(NODE_JSON), "toolchains-listed.json")
_OWED = [False]
_LISTED = [None]


def listing_owed():
    """Whether what was last answered is a listing from before this process."""
    return _OWED[0]


def _listing_kept(state):
    """The last process's listing, or {} where there is none for this store."""
    try:
        with open(LISTING_KEPT, encoding="utf-8") as f:
            d = json.load(f)
        got = d["versions"] if d["store"] == tc_root(state) else {}
        return {str(k): str(v) for k, v in got.items()}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {}


def _listing_keep(state, got):
    """Written when it moved, never on every census."""
    d = {"store": tc_root(state), "versions": dict(got)}
    if not d["store"] or d == _LISTED[0]:
        return
    try:
        write_atomic(LISTING_KEPT, json.dumps(d), mode=0o644)
        _LISTED[0] = d
    except OSError as e:
        log(f"toolchains: the listing could not be kept ({e}); the next start reads the store before it says hello")


def _sdk_versions_now(state, names=()):
    """The store's own listing, run: all of it, or the rows of `names` alone.

    The SAME generator the controller runs for its own list, so the two
    describe one store the same way. Before this, a node's versions came
    from _toolchains() (a six-name placement summary with crude parsing),
    and the Tools tab showed "present" beside a toolchain the controller could
    name a version for, an unstripped "go version go1.27.0 linux/amd64", and
    nothing at all for the NDK. One store, two descriptions of it.

    A root agent runs root's own copy of aerie (ROOT_BUNDLE_DIR), as the
    account its jobs run as: the store, its copy of the bundle and every
    binary the probe starts are that account's to replace, so none of them
    is run by root. An agent that is not root runs the copy a toolchain job
    cached in the store, as itself. Nothing is reported until a bundle has
    been fetched, which is the honest answer rather than a summary standing
    in for an inventory.
    """
    store = tc_root(state)
    if not store:
        return {}
    env = dict(os.environ)
    env.update(sdk_env(state))
    try:
        who = jobs_who(state, env)
    except KeyError:
        return {}
    if os.geteuid() == 0:
        cands = [os.path.join(ROOT_BUNDLE_DIR, "current")]
    else:
        bbdir = os.path.join(store, ".bb")
        try:
            cands = [os.path.join(bbdir, d) for d in os.listdir(bbdir)]
            cands.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        except OSError:
            return {}
    for c in cands[:3]:
        bb = os.path.join(c, "scripts", "aerie")
        if not os.path.isfile(bb):
            continue
        try:
            p = subprocess.run(["bash", bb, "toolchains", "versions", *names], capture_output=True,
                               text=True, timeout=120, check=False, env=env, cwd="/", **who)
        except (OSError, subprocess.SubprocessError):
            return {}
        out = {}
        for line in (p.stdout or "").splitlines():
            f = line.rstrip().split("\t")
            if len(f) == 4 and f[1] not in ("", "-"):
                out[f[0][:40]] = f[1][:40]
        return out
    return {}
