#!/usr/bin/env python3
"""The notebook's Git view: what a project's repository holds, read out for
the page, and the handful of things the page may do to it.

Every answer is git plumbing run on the CONTROLLER against
the project's tree on the share (the one place with the credentials, the
worktrees and every account's author) and shaped for the page: the
uncommitted changes, the recent history with parents (the page draws the
lanes), one commit with its files and diff, a file's uncommitted diff, and
the branches with how far each stands from main and its upstream, marked
with whose worktree sits on it.

Deliberately narrow at the boundary. A sha is forty hex characters or
fewer, a path is one `git ls-files` or `git status` reported, a ref is one
`git for-each-ref` handed out. Nothing typed into a URL reaches a command
line as anything but a checked value. Output is capped: a diff past
DIFF_MAX bytes is cut with a line saying so, because a page is not the
place to read a vendored library's arrival.

Path-pure like changelog.py: functions take the project's directory,
configure only knows where the workspace and the worktrees are.
"""
import contextlib
import contextvars
import os
import signal
import stat
import sys
import re
import shutil
import hashlib
import subprocess
import threading
from pathlib import Path

# Its own directory on the path, so a test can load this file alone (git.mjs
# does) and still find statefile beside it.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import statefile  # noqa: E402

# The names an agent's id is taken back out of (scripts/lib/agentids.py).
_lib = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib")
if _lib not in sys.path:
    sys.path.append(_lib)
import agentids  # noqa: E402
from fields import field  # noqa: E402
import agents  # noqa: E402
from names import running_session  # noqa: E402

WORKSPACE = None
WORKTREES = None
STATE = None
paths = None              # set by server.py: paths.py, where what grows is kept
TELL = None               # notify.tell: type a line into a session, injected
TMUX_NAME = None
ACCOUNTS = None           # () -> {uid: account name}, injected: whose a branch is
OWNER_UID = None          # () -> the owner's uid: the project directory is their tree
WORKING = None            # (project, uid) -> whether that account's Claude session there is mid-prompt
# ...and what in_use() and verb() need from the server:
OWNER_NAME = None         # () -> the owner's account name, for "your" or theirs
SESSION_OPEN = None       # project -> whether the owner's Claude session is open in its directory
SESSIONS = None           # () -> every session running, for the ask
GIT_ENV = None            # (account, project) -> what git runs under: the author, the credentials
MAY_PUSH = None           # project -> whether it was cloned with push rights
EXCLUDE = None            # tree -> the code map kept out of a new repository
AUDIT = None              # (principal, action, project, detail) -> the audit row
HOST_OF = None            # a remote's URL -> {name, kind} of the git host it is on
CI_OF = None              # project -> what the last look at its CI found (ciwatch.read)
CI_FIX = None             # (project, where) -> that finding's line written (ciwatch.fix)

LOG_MAX = 100             # commits the history shows first, a page
LOG_MOST = 2000           # ...and the most one read brings, paged a hundred at a time
COUNT_MAX = 1 << 20       # an untracked file's lines are counted up to this size
DIFF_MAX = 200_000        # bytes of diff the page is handed
DIFF_FILE_MAX = 20_000_000  # bytes of a changed file git is asked to compare
SHA_RE = re.compile(r"^[0-9a-f]{4,40}$")
US = "\x1f"
# git's id for a tree with nothing in it: the base of a branch with no shared history.
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


def configure(*, workspace, worktrees=None, tell=None, tmux_name=None, state=None,
              accounts=None, owner_uid=None, working=None, owner_name=None, session_open=None,
              sessions=None, git_env=None, may_push=None, exclude=None, audit=None,
              host_of=None, ci_of=None, ci_fix=None):
    globals().update(WORKSPACE=Path(workspace),
                     WORKTREES=Path(worktrees) if worktrees else Path(workspace) / ".worktrees",
                     TELL=tell, TMUX_NAME=tmux_name, ACCOUNTS=accounts, OWNER_UID=owner_uid,
                     WORKING=working, OWNER_NAME=owner_name, SESSION_OPEN=session_open,
                     SESSIONS=sessions, GIT_ENV=git_env, MAY_PUSH=may_push, EXCLUDE=exclude,
                     AUDIT=audit, HOST_OF=host_of, CI_OF=ci_of, CI_FIX=ci_fix,
                     STATE=Path(state) if state else None)


# ---- reading a tree without running what it carries -----------------
#
# A session can write .git/config, .git/hooks and .gitattributes in its own
# project, and git EXECUTES what those name: core.fsmonitor on status, a
# textconv driver on diff, a hook on checkout. The controller ran
# `git -C <tree>` as the dashboard's account whenever somebody opened the Git
# view, so a session on a node could have code run here by waiting for that.
# Measured, not supposed: all three fire.
#
# What stops it is that each of those is NAMED by the tree but DEFINED in
# config. With a git dir of the controller's own the definitions are ours: an
# attribute naming a driver we do not define is ignored, the hooks are ours,
# fsmonitor is ours. The worktree is still attached, so status and diff read
# the real tree and answer honestly. Measured too: none of the three runs, and
# status still reports the dirty file.
#
# Objects are borrowed through alternates rather than copied, and refs are
# mirrored by READING them off the filesystem rather than by asking git in the
# tree, which would be the same exposure one step smaller. gitrelay owns that
# reading already, for git's network half.
#
# WRITES go the same way, with the parts of the tree that are DATA rather than
# instructions kept: its objects, so a commit's objects land where the session
# will look for them, and its index, so what somebody staged is what gets
# committed. What the command moved in our refs is written back into the tree
# afterwards, under compare-and-swap, and a merge left in conflict has its
# state files carried across so the session can still finish it.
#
# One thing writes have that reads do not: a filter the tree names decides what
# CONTENT git stores, so skipping it is not free the way skipping a textconv
# driver is. The distinction that makes this safe is where the filter is
# DEFINED. git-lfs is installed into the system config by the image, outside
# any tree, so it still applies here and an LFS repository still commits
# pointers. A filter in the tree's OWN config is the attacker-controlled one,
# it does not apply, and rather than quietly commit raw bytes the controller
# refuses the write and says a terminal has to do it.
#
# The write dir is a second directory, not the read one: reads run constantly
# off the poll and rebuild the mirror as they go, and a mirror being rebuilt
# under a commit is how the two would corrupt each other.

# Keys copied out of the tree's config into ours: the ones the view reports
# and the ones a fetch or a push needs. An allowlist rather than a prefix,
# because `remote.<name>.uploadpack` and `receivepack` name a PROGRAM git runs
# for a local-path remote and they sit under the same prefix as the address.
# Not `push` and not `mirror`: those decide what a bare `git push` SENDS, and
# the tree is a session's to write, so a person's Push would force over the
# default branch or prune the remote on a session's say. Push names its
# refspec itself (act's push).
CONFIG_KEEP = {"remote": ("url", "pushurl", "fetch", "prune", "tagopt"),
               "branch": ("remote", "pushremote", "merge", "rebase")}
# ext:: and fd:: are not addresses: they are commands git runs to reach one.
RUNS_A_COMMAND = re.compile(r"^\s*(ext|fd)::", re.I)
# What the tree's config may name that decides the CONTENT git writes, as
# against the much longer list of what it may name that git merely runs. A
# textconv is not here: it decides how a diff is shown and never what is
# stored, so skipping it costs a prettier diff and nothing else.
FILTERS = re.compile(r"^filter\.")
MERGERS = re.compile(r"^merge\.[^.]+\.driver$")
# A merge or a revert in progress is these files beside the refs. They are
# per-operation state, mirrored in with the refs and back out with them, so a
# conflict the dashboard started is one the session can finish.
STATE_FILES = ("MERGE_HEAD", "MERGE_MSG", "MERGE_MODE", "ORIG_HEAD",
               "CHERRY_PICK_HEAD", "REVERT_HEAD", "AUTO_MERGE")
ZERO = "0" * 40
# AerieOS's code map under a tree (codemap.py's INDEX_DIR), never the
# project's to commit.
MAP_DIR = ".bb-map/"


class Unsafe(Exception):
    """A repository is there and the controller's own git dir could not be
    made for it, so no git is run on it: the tree's own config, hooks and
    drivers are a session's to write, and git run in the tree obeys them."""


UNSAFE = ("this repository cannot be read safely from the dashboard (its .git is not a plain folder, "
          "or its HEAD and refs could not be read), so no git is run in it here: use a terminal there")


def _mirrors():
    """Where the controller's own git dirs are kept: the state's gitview
    store; for a process that was handed no state (a relayed verb, a test), a
    folder of this account's alone under the system's temporary folder."""
    if paths and STATE is not None:
        return paths.of("gitview")
    state = STATE or os.environ.get("DASHBOARD_STATE") or ""
    if state and Path(state).is_dir():
        return Path(state) / "gitview"
    import tempfile                                        # noqa: PLC0415
    d = Path(tempfile.gettempdir()) / f"aerieos-gitview-{os.getuid()}"
    d.mkdir(mode=0o700, exist_ok=True)
    st = os.lstat(d)
    import stat as _stat                                   # noqa: PLC0415
    if not _stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise Unsafe(f"{d} is not this account's own private folder")
    return d


def _layout(repo):
    """(common, gitdir) of the repository at `repo`: its .git folder twice
    over, or for a worktree (a .git file naming GITDIR/worktrees/NAME) the
    repository's folder and the worktree's own, where its HEAD and index are.
    Both are only ever read as data, so whose they are does not matter; what
    is refused is a shape that is neither (Unsafe)."""
    dot = Path(repo) / ".git"
    if dot.is_symlink():
        raise Unsafe(f"{dot} is a link")
    if dot.is_dir():
        both = dot.resolve()
        return both, both
    if not dot.is_file():
        raise Unsafe(f"{dot} is neither a folder nor a worktree's file")
    try:
        first = dot.read_text(encoding="utf-8", errors="replace").splitlines()[:1]
    except OSError as e:
        raise Unsafe(f"{dot} could not be read") from e
    named = re.fullmatch(r"gitdir: (.+)", first[0].strip()) if first else None
    if not named:
        raise Unsafe(f"{dot} names no git folder")
    gitdir = Path(named[1])
    gitdir = gitdir if gitdir.is_absolute() else Path(repo) / gitdir
    if gitdir.is_symlink() or not gitdir.is_dir() or gitdir.parent.name != "worktrees":
        raise Unsafe(f"{dot} does not name a worktree's folder")
    gitdir = gitdir.resolve()
    common = gitdir.parent.parent
    if common.is_symlink() or not common.is_dir():
        raise Unsafe(f"{common} is not a plain folder")
    return common, gitdir


def _index_of(repo):
    """The index of the tree at `repo`, which is data git reads: the
    worktree's own for a worktree."""
    return str(_layout(repo)[1] / "index")


def _own(repo, write=False):
    """A git dir of the controller's for reading `repo`; None where `repo`
    holds no repository at all.

    Raises Unsafe where there is a repository and its mirror could not be
    made (a .git that is a file or a link, a HEAD or a ref list that cannot
    be read): the caller then runs nothing there. It used to fall back to
    git in the tree, which a session could bring about by writing a HEAD the
    reader refuses, and git in the tree runs what the tree's config names.
    """
    if not os.path.lexists(Path(repo) / ".git"):
        return None
    try:
        import gitrelay                                    # noqa: PLC0415
        common, gitdir = _layout(repo)
        d = _mirrors() / (hashlib.sha256(str(gitdir).encode()).hexdigest()[:16] + (".w" if write else ""))
        for sub in ("refs/heads", "refs/tags", "objects/info", "hooks"):
            (d / sub).mkdir(parents=True, exist_ok=True)
        _atomic(d / "objects" / "info" / "alternates", f"{gitrelay._own_objects(common)}\n")
        if write:
            # A loose ref left by the last write would shadow the mirror below
            # and the next one would read a branch the tree no longer has
            # there. The mirror is the only truth in this directory.
            for sub in ("heads", "tags", "remotes"):
                shutil.rmtree(d / "refs" / sub, ignore_errors=True)
            (d / "refs" / "heads").mkdir(parents=True, exist_ok=True)
            # A merge in progress is the tree's own: a worktree's is in its
            # own folder of the repository, not in the repository's.
            _carry(gitdir, d)
        # The tree's remotes and upstreams, which the view reports and which sit
        # in config beside the dangerous keys. `git config --file` is a plain
        # file read that runs nothing. Only these two prefixes: every other key
        # in that file is one the tree wanted us to obey.
        #
        # Composed and written ONCE. Writing a base and then appending keys left
        # a window in which a concurrent read saw a config with no remotes, and
        # this runs on the poll path where there is always another read about
        # to happen: the Git view lost its upstream at random.
        got = subprocess.run(["git", "config", "--file", str(common / "config"),
                              "--get-regexp", r"^(remote|branch)\."],
                             capture_output=True, text=True, timeout=10, check=False)
        sections = {}
        for line in (got.stdout or "").splitlines():
            key, _, val = line.partition(" ")
            bits = key.split(".")
            if len(bits) < 3 or bits[-1].lower() not in CONFIG_KEEP.get(bits[0], ()):
                continue
            if bits[-1].lower() in ("url", "pushurl") and RUNS_A_COMMAND.match(val):
                continue
            sections.setdefault((bits[0], ".".join(bits[1:-1])), []).append((bits[-1], val))
        text = ["[core]", "\trepositoryformatversion = 0", "\tbare = false",
                # Housekeeping in somebody else's repository is not ours to
                # start: writes here land in the tree's object store, and an
                # auto gc would repack and prune it on our schedule.
                "[gc]", "\tauto = 0",
                # A submodule is a repository with a config of its own under
                # the tree's .git/modules, and a status or a diff that looks
                # inside one runs git there, under that config. The view
                # reports the commit a submodule is recorded at and never
                # whether its own tree is dirty.
                "[diff]", "\tignoreSubmodules = all",
                "[status]", "\tsubmoduleSummary = false",
                "[submodule]", "\trecurse = false",
                "[fetch]", "\trecurseSubmodules = false",
                '[protocol "ext"]', "\tallow = never",
                '[protocol "fd"]', "\tallow = never"]
        for (kind, name), pairs in sorted(sections.items()):
            text.append(f'[{kind} "{gitrelay._q(name)[1:-1]}"]')
            text += [f"\t{k} = {gitrelay._q(v)}" for k, v in pairs]
        _atomic(d / "config", "\n".join(text) + "\n")
        # The tree's own exclude file, where AerieOS keeps its paths (the
        # code map's .bb-map/, a new project's brief) out of the project's
        # git: git reads it from the git dir, so a status through this one
        # listed them as untracked and Commit all would take them. Patterns
        # only, nothing git runs. The code map's line is here whatever the
        # tree's file says: a tree whose own exclude never got it (a clone
        # whose .git the map's build could not write) had Commit all take
        # .bb-map/ and Push send it to the project's remote.
        try:
            ex = (common / "info" / "exclude").read_text(encoding="utf-8", errors="replace")
        except OSError:
            ex = ""
        if MAP_DIR not in ex.split("\n"):
            ex += ("" if ex.endswith("\n") or not ex else "\n") + MAP_DIR + "\n"
        (d / "info").mkdir(exist_ok=True)
        _atomic(d / "info" / "exclude", ex)
        tree_refs = gitrelay.refs(common)
        _atomic(d / "packed-refs", "# pack-refs with: sorted \n"
                + "".join(f"{tree_refs[n]} {n}\n" for n in sorted(tree_refs)))
        # gitrelay's shape: a symbolic ref needs the `ref: ` prefix, and git
        # rejects the whole directory without it.
        h = gitrelay.head(gitdir) or "refs/heads/main"
        _atomic(d / "HEAD", f"ref: {h}\n" if h.startswith("refs/") else f"{h}\n")
        return d
    except Unsafe as e:
        _say_unsafe(repo, e)
        raise
    except Exception as e:                                  # noqa: BLE001
        _say_unsafe(repo, e)
        raise Unsafe(str(e)) from e


_unsafe_said = set()


def _say_unsafe(repo, why):
    """One log line per tree and reason: the reads that meet it are polls."""
    key = (str(repo), str(why))
    if key in _unsafe_said:
        return
    if len(_unsafe_said) > 512:
        _unsafe_said.clear()
    _unsafe_said.add(key)
    print(f"dashboard: the controller's own git dir for {repo} could not be made ({why}): "
          f"no git is run in that tree", flush=True)


def _atomic(path, text):
    """Write `text` at `path`, all of it or none of it: statefile.write_text,
    whose temporary name is unique per call. A fixed `.new` raced with itself
    here: the Git view polls, two reads built the mirror at once, and the
    second rename found the file already moved, which _own answered by
    falling back to the tree (git.mjs asserts the log carries no
    fallback)."""
    statefile.write_text(path, text)


def _carry(src, dst):
    """The merge-in-progress files from one git dir to another, both ways round.

    Absent in the source means absent in the destination: a merge finished in
    the tree has to stop being a merge in our copy, and one we abandoned has to
    stop being one in the tree.
    """
    for name in STATE_FILES:
        a, b = Path(src) / name, Path(dst) / name
        try:
            if a.is_file() and not a.is_symlink():
                shutil.copyfile(a, b)
            elif b.exists():
                b.unlink()
        except OSError:
            pass


def _refs_of(d):
    """{refname: object id} in a git dir of ours, by asking git in it.

    Symbolic refs are left out, which is the mirror's rule too, so the before
    and the after are the same shape. It matters: a fetch writes
    refs/remotes/origin/HEAD pointing at origin/main, and carrying both across
    is two updates for one ref, which git refuses as the contradiction it is.
    """
    out = {}
    try:
        got = subprocess.run(["git", f"--git-dir={d}", "for-each-ref",
                              f"--format=%(refname){US}%(objectname){US}%(symref)"],
                             capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.SubprocessError):
        return out
    for line in (got.stdout or "").splitlines():
        name, oid, symref = (line.split(US) + ["", ""])[:3]
        if name and oid and not symref:
            out[name] = oid
    return out


def _upstreams_of(d):
    """{key: value} for the branch.* config in a git dir: what `push -u` sets.

    The one thing a write puts in CONFIG rather than in a ref. Our config is a
    mirror rebuilt from the tree every time, so an upstream set here would be
    thrown away on the next write and the branch would ask to be pushed with
    -u forever.
    """
    out = {}
    try:
        got = subprocess.run(["git", f"--git-dir={d}", "config", "--get-regexp", r"^branch\."],
                             capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return out
    for line in (got.stdout or "").splitlines():
        key, _, val = line.partition(" ")
        bits = key.split(".")
        if len(bits) >= 3 and bits[-1].lower() in CONFIG_KEEP["branch"]:
            out[key] = val
    return out


def _head_of(d):
    """What HEAD names in a git dir of ours: a ref, or a commit when detached."""
    for args in (["symbolic-ref", "-q", "HEAD"], ["rev-parse", "-q", "--verify", "HEAD"]):
        try:
            got = subprocess.run(["git", f"--git-dir={d}", *args], capture_output=True,
                                 text=True, timeout=20, check=False)
        except (OSError, subprocess.SubprocessError):
            return ""
        if got.returncode == 0 and got.stdout.strip():
            return got.stdout.strip()
    return ""


def _in_tree(repo, hooks, *args, stdin=None):
    """One ref command in the TREE's git dir; "" or what went wrong.

    The only thing that runs there, and the narrowest command git has for it.
    Hooks are pointed at an empty directory of ours because git runs a
    `reference-transaction` hook on an update, and that hook is the tree's.
    """
    try:
        r = subprocess.run(["git", f"--git-dir={_layout(repo)[1]}",
                            "-c", f"core.hooksPath={hooks}", *args],
                           input=stdin, capture_output=True, text=True,
                           timeout=30, check=False)
    except (OSError, subprocess.SubprocessError, Unsafe) as e:
        return str(e)
    return "" if r.returncode == 0 else ((r.stderr or r.stdout or "").strip() or "git failed")


def _apply(repo, d, before, head_before, ups_before=None):
    """Move into the tree whatever the command moved in our git dir.

    Compare-and-swap on every ref: the old value is what the tree held when
    the mirror was taken, so a transaction that would land on top of something
    changed in the tree meanwhile fails rather than overwriting it.
    """
    said = []
    for key, val in sorted(_upstreams_of(d).items()):
        if (ups_before or {}).get(key) != val:
            # `git config --file` edits a file and runs nothing, which is why
            # the tree's config is safe to write even though it is not safe to
            # obey.
            subprocess.run(["git", "config", "--file", str(_layout(repo)[0] / "config"),
                            key, val], capture_output=True, timeout=10, check=False)
    after = _refs_of(d)
    lines = [f"update {n} {oid} {before.get(n, ZERO)}"
             for n, oid in sorted(after.items()) if before.get(n) != oid]
    lines += [f"delete {n} {before[n]}" for n in sorted(before) if n not in after]
    if lines:
        said.append(_in_tree(repo, d / "hooks", "update-ref", "--stdin",
                             stdin="".join(f"{ln}\n" for ln in lines)))
    head_after = _head_of(d)
    if head_after and head_after != head_before:
        said.append(_in_tree(repo, d / "hooks",
                             *(["symbolic-ref", "HEAD", head_after] if head_after.startswith("refs/")
                               else ["update-ref", "--no-deref", "HEAD", head_after])))
    _carry(d, _layout(repo)[1])
    return "; ".join(s for s in said if s)


def _tree_drivers(repo, merging=False):
    """The keys in the TREE's own config that decide what content git writes.

    Empty for almost every repository. A filter counts for anything that puts
    bytes in or takes them out of the working tree; a merge driver counts only
    for a merge. What the OPERATOR installed is not here and still applies:
    git-lfs lives in the system config, which is not a tree's to write.
    """
    try:
        got = subprocess.run(["git", "config", "--file", str(_layout(repo)[0] / "config"),
                              "--name-only", "--get-regexp", r"^(filter|merge)\."],
                             capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError, Unsafe):
        return []
    return sorted({k for k in (got.stdout or "").split()
                   if FILTERS.match(k) or (merging and MERGERS.match(k))})


def _no_drivers(repo, merging=False):
    """Why this repository's files are not the controller's to write, or None."""
    keys = _tree_drivers(repo, merging)
    try:
        if not keys or _own(repo) is None:
            return None
    except Unsafe:
        return {"error": UNSAFE}
    named = ", ".join(keys[:3]) + (f" and {len(keys) - 3} more" if len(keys) > 3 else "")
    return {"error": f"this repository defines {named} in its own .git/config. Git runs the "
                     f"programs those name, the dashboard does not run a tree's own programs, "
                     f"and what it stored would be the unfiltered bytes. Do this one from a "
                     f"terminal, or ask a coding agent"}


def _git(repo, *args, timeout=20):
    """stdout of one git READ in `repo`, or None when it failed.

    Through the controller's own git dir where one can be built, so the tree's
    hooks, fsmonitor and diff drivers are not this process's to run.
    """
    r = _read(repo, *args, timeout=timeout)
    return r.stdout if r is not None and r.returncode == 0 else None


def _read(repo, *args, timeout=20, text=True, env=None):
    """One git READ of `repo` as subprocess leaves it, or None where nothing
    was run: no repository there, one that cannot be read safely (Unsafe),
    or git itself not starting. Never git in the tree. `env` is added to
    the environment, for a read that reaches a remote under a credential."""
    try:
        own = _own(repo)
    except Unsafe:
        return None
    if own is None:
        return None
    argv = ["git", f"--git-dir={own}", f"--work-tree={repo}", *args]
    # The tree's index, so what somebody staged in their own checkout is
    # what status reports. An index is data git reads, not a place it is
    # told to run anything.
    try:
        env = {**os.environ, **(env or {}), "GIT_OPTIONAL_LOCKS": "0", "GIT_INDEX_FILE": _index_of(repo)}
        return subprocess.run(argv, capture_output=True, text=text, timeout=timeout, check=False, env=env)
    except (OSError, subprocess.SubprocessError, Unsafe):
        return None


def read(repo, *args, timeout=20):
    """stdout of one git read of a space's tree, for the modules beside this
    one, or None where it failed or was not run: every git the controller
    runs on a tree a session can write goes through here or through `run`,
    so the tree's own config, hooks and drivers are never this process's to
    obey."""
    return _git(repo, *args, timeout=timeout)


def read_run(repo, *args, timeout=20, text=True, env=None):
    """The same read as subprocess leaves it (returncode, stdout, stderr),
    for a caller that tells a refusal from an empty answer or wants bytes;
    None where nothing was run."""
    return _read(repo, *args, timeout=timeout, text=text, env=env)


def own_dir(repo):
    """The controller's own git dir for `repo`, for a caller that runs its
    own plumbing against it and refuses on None: no repository there, or one
    that cannot be read safely."""
    try:
        return _own(repo)
    except Unsafe:
        return None


def unsafe(repo):
    """Why no git is run in `repo`, or "": a repository is there and its
    mirror cannot be made."""
    try:
        _own(repo)
    except Unsafe:
        return UNSAFE
    return ""


def _config_path(repo):
    """The repository's config as a plain file to read, or None: a tree's
    own .git/config, and for a worktree its repository's."""
    try:
        f = _layout(repo)[0] / "config"
    except Unsafe:
        return None
    return None if f.is_symlink() or not f.is_file() else f


def config_get(repo, key, every=False):
    """A key of the tree's own .git/config, read as a file: nothing of the
    repository is evaluated and nothing it names is run. "" (or []) where
    it is not set or there is no such file."""
    f = _config_path(repo)
    if f is None:
        return [] if every else ""
    try:
        r = subprocess.run(["git", "config", "--file", str(f), "--no-includes", "--get-all" if every else "--get", key],
                           capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return [] if every else ""
    out = (r.stdout or "").splitlines() if r.returncode == 0 else []
    return out if every else (out[-1] if out else "")


def _config_file(repo):
    """The tree's own .git/config where it is a plain file in a plain .git,
    for an edit of it as a file; None where there is no repository, and
    Unsafe where there is one this process does not write into."""
    if _own(repo) is None:
        return None
    f = _layout(repo)[0] / "config"
    if f.is_symlink() or (f.exists() and not f.is_file()):
        raise Unsafe("its config is not a plain file")
    return f


def _config_edit(repo, *args):
    """One edit of the tree's config as a file: {code, out}. `git config
    --file` reads and writes a file and runs nothing it names, which is why
    the tree's config is safe to write though it is not safe to obey."""
    try:
        f = _config_file(repo)
    except Unsafe:
        return {"code": 1, "out": UNSAFE}
    if f is None:
        return {"code": 128, "out": "not a git repository"}
    try:
        r = subprocess.run(["git", "config", "--file", str(f), *args], capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError) as e:
        return {"code": 1, "out": str(e)}
    return {"code": r.returncode, "out": ((r.stdout or "") + (r.stderr or "")).strip()[-2000:]}


def config_set(repo, key, *values):
    """A key of the tree's own config set to `values`, in their order,
    whatever it held: one value is the common case, several a multi-valued
    key (credential.helper's reset and then its helper)."""
    if not values:
        return {"code": 64, "out": "no value"}
    r = _config_edit(repo, "--replace-all", key, values[0])
    for v in values[1:]:
        if r["code"] != 0:
            break
        r = _config_edit(repo, "--add", key, v)
    return r


def config_unset(repo, key):
    """A key of the tree's own config taken out, every value of it; a key
    that was not there is no failure. {code, out}."""
    r = _config_edit(repo, "--unset-all", key)
    return {"code": 0, "out": ""} if r["code"] == 5 else r


def remotes(repo):
    """The names of the remotes the tree's config holds, read as a file."""
    f = _config_path(repo)
    if f is None:
        return []
    try:
        r = subprocess.run(["git", "config", "--file", str(f), "--no-includes", "--name-only", "--get-regexp", r"^remote\..+\.url$"],
                           capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return []
    return sorted({ln[len("remote."):-len(".url")] for ln in (r.stdout or "").splitlines() if ln.startswith("remote.") and ln.endswith(".url")})


def remote_add(repo, name, url):
    """A remote added to the tree as `git remote add` writes one: its
    address and the refspec its branches are fetched by. {code, out}."""
    if not REMOTE_RE.match(str(name or "")):
        return {"code": 64, "out": "not a remote's name"}
    if name in remotes(repo):
        return {"code": 3, "out": f"error: remote {name} already exists."}
    r = config_set(repo, f"remote.{name}.url", url)
    return r if r["code"] != 0 else config_set(repo, f"remote.{name}.fetch", f"+refs/heads/*:refs/remotes/{name}/*")


def remote_remove(repo, name):
    """A remote taken off the tree as `git remote remove` takes one: the
    branches it tracked (through the controller's own git dir, written back
    ref by ref), its section of the config, and each local branch's word
    that it follows it. {code, out}."""
    if not REMOTE_RE.match(str(name or "")) or name not in remotes(repo):
        return {"code": 2, "out": f"error: No such remote: '{name}'"}
    r = _run(repo, "remote", "remove", name, timeout=60, index=False)
    if r["code"] != 0:
        return r
    r = _config_edit(repo, "--remove-section", f"remote.{name}")
    if r["code"] != 0:
        return r
    listed = _config_edit(repo, "--no-includes", "--get-regexp", r"^branch\..+\.remote$")
    for ln in (listed["out"].splitlines() if listed["code"] == 0 else []):
        key, _, val = ln.partition(" ")
        if val.strip() == name and key.endswith(".remote"):
            _config_edit(repo, "--unset-all", key)
            _config_edit(repo, "--unset-all", key[:-len("remote")] + "merge")
    return {"code": 0, "out": ""}


def _tree_git(repo, *args, timeout=120):
    """One of the few commands run in the TREE's own git dir, each of which
    only keeps the repository's books (a worktree's entry made or pruned)
    and checks nothing out: {code, out}. No hook of the tree's and no
    program its config names for watching files."""
    try:
        if _own(repo) is None:
            return {"code": 128, "out": "not a git repository"}
        common = _layout(repo)[0]
        hooks = _mirrors() / "no-hooks"
        hooks.mkdir(parents=True, exist_ok=True)
    except Unsafe:
        return {"code": 1, "out": UNSAFE}
    try:
        r = subprocess.run(["git", f"--git-dir={common}", "-c", f"core.hooksPath={hooks}", "-c", "core.fsmonitor=false", *args],
                           capture_output=True, text=True, timeout=timeout, check=False,
                           env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"})
    except (OSError, subprocess.SubprocessError) as e:
        return {"code": 1, "out": str(e)}
    return {"code": r.returncode, "out": ((r.stdout or "") + (r.stderr or "")).strip()[-2000:]}


def worktree_make(repo, path, ref, timeout=600):
    """A worktree of `repo` at `path`, detached at `ref`, its files the
    commit's: {code, out}. In two halves, since a checkout is where a tree's
    own config gets programs run (a filter, a hook). The repository is told
    of the worktree with nothing checked out, which is bookkeeping; then
    the files are written through the controller's own git dir, as any
    write here is. So the worktree is the repository's own (a tag made in
    it is the repository's tag) and nothing the tree names was run to fill
    it."""
    ref = str(ref or "")
    if not ref or ref.startswith("-"):
        return {"code": 64, "out": "not a commit to stand a tree on"}
    r = _tree_git(repo, "worktree", "add", "--no-checkout", "--detach", "--force", str(path), ref, timeout=120)
    if r["code"] != 0:
        return r
    return _run(path, "reset", "--hard", "--quiet", timeout=timeout)


def worktree_put(path, ref, timeout=600):
    """A worktree already made, put on `ref` with its files the commit's and
    its branch given back (detached): {code, out}, through the controller's
    own git dir."""
    ref = str(ref or "")
    if not ref or ref.startswith("-"):
        return {"code": 64, "out": "not a commit to stand a tree on"}
    return _run(path, "checkout", "--force", "--detach", ref, timeout=timeout)


def worktree_prune(repo):
    """The repository's entries for worktrees whose folders are gone, taken
    off its books: {code, out}."""
    return _tree_git(repo, "worktree", "prune", timeout=60)


def is_repo(repo):
    return _git(repo, "rev-parse", "--is-inside-work-tree") is not None


def has_remote(repo):
    return bool((_git(repo, "remote") or "").strip())


def status(repo):
    """The branch the tree is on and its uncommitted changes.

        {"branch", "upstream", "ahead", "behind", "files": [{"path", "state"}]}

    `state` is one word the page can show: modified, added, deleted,
    renamed, untracked, conflict.
    """
    out = _git(repo, "status", "--porcelain=v2", "--branch", "--untracked-files=normal")
    if out is None:
        return {"error": "not a git repository"}
    st = {"branch": "", "upstream": "", "ahead": 0, "behind": 0, "files": []}
    for line in out.splitlines():
        if line.startswith("# branch.head "):
            st["branch"] = line[len("# branch.head "):]
        elif line.startswith("# branch.upstream "):
            st["upstream"] = line[len("# branch.upstream "):]
        elif line.startswith("# branch.ab "):
            m = re.match(r"# branch\.ab \+(\d+) -(\d+)", line)
            if m:
                st["ahead"], st["behind"] = int(m.group(1)), int(m.group(2))
        elif line.startswith("1 ") or line.startswith("2 "):
            parts = line.split(" ", 8 if line.startswith("1 ") else 9)
            xy = parts[1]
            path = parts[-1]
            if line.startswith("2 "):
                # "2 XY sub mH mI mW hH hI Xscore path\torig"
                path = path.split("\t")[0]
            code = (xy[0] if xy[0] != "." else xy[1])
            state = {"M": "modified", "A": "added", "D": "deleted", "R": "renamed",
                     "C": "copied", "T": "typechange", "U": "conflict"}.get(code, "modified")
            st["files"].append({"path": path, "state": state,
                                "staged": xy[0] != "."})
        elif line.startswith("u "):
            st["files"].append({"path": line.split(" ", 10)[-1], "state": "conflict", "staged": False})
        elif line.startswith("? "):
            st["files"].append({"path": line[2:], "state": "untracked", "staged": False})
    # Each file's lines added and removed against the last commit, staged
    # and not together, as Commit all would take them; an untracked text
    # file is all added; a binary one, or one too big to count, has none.
    counts = {}
    head = _git(repo, "rev-parse", "--verify", "-q", "HEAD")
    numstat = (_git(repo, "diff", "--numstat", "--no-renames", "HEAD") if head
               else _git(repo, "diff", "--numstat", "--no-renames", "--cached"))
    for line in (numstat or "").splitlines():
        parts = line.split("\t", 2)
        if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
            counts[parts[2]] = (int(parts[0]), int(parts[1]))
    for f in st["files"]:
        if f["state"] == "untracked":
            p = os.path.join(repo, f["path"])
            try:
                if os.path.isfile(p) and os.path.getsize(p) <= COUNT_MAX:
                    with open(p, "rb") as fh:
                        body = fh.read()
                    if b"\0" not in body:
                        counts[f["path"]] = (body.count(b"\n") + (0 if not body or body.endswith(b"\n") else 1), 0)
            except OSError:
                pass
        if f["path"] in counts:
            f["added"], f["removed"] = counts[f["path"]]
    # Each file's time and size, so the page can tell a diff it already has
    # from one that moved and read only those again.
    for f in st["files"]:
        try:
            s = os.lstat(os.path.join(repo, f["path"]))
            f["at"] = f"{s.st_mtime_ns}:{s.st_size}"
        except OSError:
            f["at"] = ""
    return st


def log(repo, n=LOG_MAX):
    """The recent history across every branch, newest first, each commit
    with its parents so the page can lay the lanes out:

        [{"sha", "short", "parents": [...], "author", "when", "refs": [...],
          "subject"}]
    """
    n = max(1, min(int(n or LOG_MAX), LOG_MOST))
    fmt = US.join(["%H", "%h", "%P", "%an", "%at", "%D", "%s"])
    out = _git(repo, "log", "--all", "--date-order", f"--max-count={n}",
               f"--format={fmt}")
    if out is None:
        return []
    rows = []
    for line in out.splitlines():
        f = line.split(US)
        if len(f) < 7:
            continue
        refs = [r.strip() for r in f[5].split(",") if r.strip()]
        rows.append({"sha": f[0], "short": f[1], "parents": f[2].split(),
                     "author": f[3], "when": int(f[4] or 0), "refs": refs,
                     "subject": f[6]})
    return rows


def log_total(repo):
    """How many commits the history holds across every branch, so the page
    can say how much of it is on screen of the whole."""
    out = _git(repo, "rev-list", "--all", "--count")
    try:
        return int((out or "0").strip() or 0)
    except ValueError:
        return 0


def show(repo, sha):
    """One commit: its message, author, files with counts, and its diff."""
    if not SHA_RE.match(str(sha or "")):
        return {"error": "not a commit"}
    fmt = US.join(["%H", "%h", "%an", "%ae", "%at", "%P", "%D", "%B"])
    head = _git(repo, "show", "--no-patch", f"--format={fmt}", sha)
    if head is None:
        return {"error": "no such commit"}
    f = head.rstrip("\n").split(US)
    if len(f) < 8:
        return {"error": "no such commit"}
    stat = _git(repo, "show", "--format=", "--numstat", "-m", "--first-parent", sha) or ""
    files = []
    for line in stat.splitlines():
        parts = line.split("\t", 2)
        if len(parts) == 3:
            files.append({"path": parts[2],
                          "added": int(parts[0]) if parts[0].isdigit() else None,
                          "removed": int(parts[1]) if parts[1].isdigit() else None})
    # A merge shows no patch on its own; against its first parent it shows
    # what the merge brought in, which is what the reader asked.
    diff = _git(repo, "show", "--format=", "--no-color", "-m", "--first-parent", "-p",
                sha, timeout=30) or ""
    return {"sha": f[0], "short": f[1], "author": f[2], "email": f[3], "when": int(f[4] or 0),
            "parents": f[5].split(), "refs": [r.strip() for r in f[6].split(",") if r.strip()],
            "message": f[7].strip(), "files": files, "diff": _cap(diff)}


def diff(repo, path):
    """A file's uncommitted change against the last commit: staged and
    unstaged together, or the whole file as added when it is untracked."""
    known = set((_git(repo, "ls-files", "--", ".") or "").splitlines())
    st = status(repo)
    listed = {f["path"] for f in st.get("files", [])}
    if path not in known and path not in listed:
        return {"error": "not a file this repository reports"}
    if path in listed and path not in known:
        # Untracked: everything is new. Shown the way git would after `add -N`.
        return {"path": path, "diff": _cap(_new_file(repo, path))}
    # Git compares the two whole in its memory and this process holds the
    # answer whole, so a file past what a page would ever show is not asked for.
    try:
        size = os.lstat(Path(repo) / path).st_size
    except OSError:
        size = 0
    was = (_git(repo, "cat-file", "-s", f"HEAD:{path}") or "").strip()
    if max(size, int(was) if was.isdigit() else 0) > DIFF_FILE_MAX:
        return {"error": "that file is too large to show its change here"}
    out = _git(repo, "diff", "--no-color", "HEAD", "--", path)
    if out is None:
        out = _git(repo, "diff", "--no-color", "--", path) or ""
    return {"path": path, "diff": _cap(out)}


def _new_file(repo, path):
    """An untracked file as a diff that adds every line of it, from at most
    DIFF_MAX bytes of it and a byte more (so _cap says it was cut), the way
    `git diff --no-index /dev/null FILE` words it. Only a regular file is
    opened, and never through a link: a link is named by where it points,
    and a file with a zero byte in what was read is said to be binary."""
    full = Path(repo) / path
    head = f"diff --git a/{path} b/{path}\nnew file mode 100644\n"
    try:
        st = os.lstat(full)
        if stat.S_ISLNK(st.st_mode):
            return head + f"--- /dev/null\n+++ b/{path}\n@@ -0,0 +1 @@\n+{os.readlink(full)}\n"
        if not stat.S_ISREG(st.st_mode):
            return ""
        fd = os.open(full, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            body = f.read(DIFF_MAX + 1)
    except OSError:
        return ""
    if b"\0" in body:
        return head + f"Binary files /dev/null and b/{path} differ\n"
    lines = body.decode("utf-8", "replace").splitlines()
    if not lines:
        return head
    return head + f"--- /dev/null\n+++ b/{path}\n@@ -0,0 +1,{len(lines)} @@\n" + "".join(f"+{ln}\n" for ln in lines)


def branches(repo):
    """Every local branch (and the remote-tracking ones), newest commit
    first, with how far each stands from main and from its upstream, which
    one the tree is on, and whose worktree sits on it:

        [{"name", "remote": bool, "head": bool, "short", "when", "author",
          "upstream", "ahead", "behind", "main_ahead", "main_behind",
          "worktree", "who"}]

    `who` is the account the branch belongs to (branch_owner), by name.
    """
    fmt = US.join(["%(refname:short)", "%(refname)", "%(objectname:short)",
                   "%(committerdate:unix)", "%(upstream:short)", "%(upstream:track)",
                   "%(HEAD)", "%(authorname)"])
    out = _git(repo, "for-each-ref", "--sort=-committerdate", f"--format={fmt}",
               "refs/heads", "refs/remotes")
    if out is None:
        return {"error": "not a git repository"}
    main = _main_branch(repo)
    trees = _worktrees(repo)
    names = ACCOUNTS() if ACCOUNTS else {}
    # Which refs main already contains, in one call rather than one per row,
    # and for the REMOTE refs too. Until this the
    # "only on <host>" fold knew nothing about its own rows, so the one safe
    # delete, a branch whose every commit is already on main, was the one
    # thing the view could not offer.
    merged_refs = set((_git(repo, "for-each-ref", "--merged", main, "--format=%(refname)",
                            "refs/heads", "refs/remotes") or "").split()) if main else set()
    rows = []
    for line in out.splitlines():
        f = line.split(US)
        if len(f) < 7:
            continue
        name, ref, short, when, up, track, head = f[:7]
        author = f[7] if len(f) > 7 else ""
        remote = ref.startswith("refs/remotes/")
        # The full ref: origin/HEAD's SHORT name is "origin", so the check on
        # the short name let it through as a branch called origin.
        if remote and ref.endswith("/HEAD"):
            continue
        ahead = behind = 0
        m = re.search(r"ahead (\d+)", track or "")
        if m:
            ahead = int(m.group(1))
        m = re.search(r"behind (\d+)", track or "")
        if m:
            behind = int(m.group(1))
        ma = mb = 0
        same = False
        if main and not remote and name != main:
            lr = _git(repo, "rev-list", "--left-right", "--count", f"{main}...{name}")
            if lr:
                parts = lr.split()
                if len(parts) == 2 and all(p.isdigit() for p in parts):
                    mb, ma = int(parts[0]), int(parts[1])
            # Commits main lacks, but nothing in them main does not already
            # have: work that shipped another way, a revert, a rebuild
            # elsewhere. Ancestry alone calls that "N commits
            # waiting", which is what sent somebody merge-tree archaeology to
            # find out that merging it would move no file. Three dots, so the
            # question is what the branch ADDS since they parted, which does
            # not stop being true the next time main moves.
            #
            # A READ, through _git. It went through _run once, and _run
            # rebuilds the write directory before it starts: this is on the
            # Git view's poll path, so every poll tore the refs and the merge
            # state out from under whatever write was in flight.
            # --quiet answers 0 for no difference, and _git answers None for
            # anything else, a failure included, which reads as "not the
            # same" and is the safe way to be wrong.
            if ma:
                same = _git(repo, "diff", "--quiet", f"{main}...{name}") is not None
        wt = trees.get(ref, "")
        rows.append({"name": name, "remote": remote, "head": head.strip() == "*",
                     "short": short, "when": int(when or 0), "author": author, "upstream": up,
                     "ahead": ahead, "behind": behind,
                     "main_ahead": ma, "main_behind": mb,
                     # Nothing on it that main lacks: the row's one question
                     # is "is this work waiting, or done", and this is done.
                     # True of a remote row as readily as a local one, which
                     # is what lets the fold offer Delete on the safe ones.
                     "merged": bool(main) and name != main and ref in merged_refs,
                     # Commits main lacks that change nothing main lacks.
                     "same": same,
                     "worktree": wt,
                     "who": "" if remote else names.get(
                         branch_owner(repo, name, trees, main, names), "")})
    return {"main": main, "branches": rows}


def remote_url(repo):
    """origin's address, or "" when there is none."""
    return (_git(repo, "remote", "get-url", "origin") or "").strip()


def compare(repo, name):
    """A branch against main: the commits main lacks and the diff main would
    take, which is what a pull request page shows before its button. Read
    here so that page is not needed to look before Merge into main."""
    name = _ok_branch(name)
    main = _main_branch(repo)
    if not name or not _has_branch(repo, name):
        return {"error": "no such branch"}
    if not main:
        return {"error": "no main branch to compare against"}
    if name == main:
        return {"error": f"{main} is the branch the others are compared against"}
    fmt = US.join(["%H", "%h", "%an", "%at", "%s"])
    commits = []
    for line in (_git(repo, "log", f"--format={fmt}", f"{main}..{name}") or "").splitlines():
        f = line.split(US)
        if len(f) == 5:
            commits.append({"sha": f[0], "short": f[1], "author": f[2],
                            "when": int(f[3] or 0), "subject": f[4]})
    # From where the two part: git's three-dot form, except for a branch
    # that shares no history with main at all, which three dots answer
    # with nothing. Against the empty tree, everything on it is the diff.
    base = (_git(repo, "merge-base", main, name) or "").strip() or EMPTY_TREE
    files = []
    for line in (_git(repo, "diff", "--numstat", base, name) or "").splitlines():
        parts = line.split("\t", 2)
        if len(parts) == 3:
            files.append({"path": parts[2],
                          "added": int(parts[0]) if parts[0].isdigit() else None,
                          "removed": int(parts[1]) if parts[1].isdigit() else None})
    diff = _git(repo, "diff", "--no-color", base, name, timeout=30) or ""
    return {"name": name, "main": main, "commits": commits, "files": files, "diff": _cap(diff)}


def _main_branch(repo):
    for cand in ("main", "master"):
        if _git(repo, "show-ref", "--verify", "--quiet", f"refs/heads/{cand}") is not None:
            return cand
    return ""


def _worktrees(repo):
    """{ref: path} for every worktree of the repository, the main one
    included; `git worktree list --porcelain` names both."""
    out = _git(repo, "worktree", "list", "--porcelain") or ""
    trees, path = {}, ""
    for line in out.splitlines():
        if line.startswith("worktree "):
            path = line[len("worktree "):]
        elif line.startswith("branch ") and path:
            trees[line[len("branch "):]] = path
    return trees


def branch_owner(repo, branch, trees=None, main=None, names=None):
    """The uid of the account whose session a branch is, or "" for nobody's.

    Checked out in one of an account's worktrees, whichever agent and slot it
    is for, it is that account's; the branch the project directory itself is
    on is the owner's, whose session works there; AGENT/<name>, and its
    AGENT/<name>-2, for an account that exists is that account's, so a branch
    outlives its worktree as its author's. main is everybody's.
    The names were read off the branch alone once, so the owner's session's
    claude/<topic> branches were labeled as sessions of accounts called
    <topic>.
    """
    main = _main_branch(repo) if main is None else main
    if not branch or branch == main:
        return ""
    trees = _worktrees(repo) if trees is None else trees
    at = trees.get(f"refs/heads/{branch}")
    if at:
        p = Path(at).resolve()
        if p == Path(repo).resolve():
            return (OWNER_UID() if OWNER_UID else "") or ""
        tree = agentids.tree_of(p.name) if WORKTREES else None
        if tree and p.parent == (WORKTREES / Path(repo).name).resolve():
            return tree[0]
    read = agentids.branch_names(branch)
    if read:
        names = (ACCOUNTS() if ACCOUNTS else {}) if names is None else names
        for _agent, want, _slot in read:
            if uid := next((u for u, n in names.items() if n == want), ""):
                return uid
    return ""


# What changes the project directory's working tree, the owner's:
# action -> (what, for "only X can ..."; the question an administrator is put).
TREE_WRITES = {
    "commit": ("commit in it", "Commit in {who}'s working tree?"),
    "discard": ("discard a change in it", "Discard this change in {who}'s working tree?"),
    "revert": ("revert a commit in it", "Revert this commit in {who}'s working tree?"),
    "pull": ("pull into it", "Pull into {who}'s working tree?"),
    "switch": ("switch its branch", "Switch {who}'s working tree to another branch?"),
    "ci-fix": ("change a workflow in it", "Change a workflow in {who}'s working tree?"),
}


def not_yours(repo, action, args, uid, kind="", admin=False):
    """What stands between this account and doing this to a branch that is
    another account's session's (branch_owner): {} for nothing, {"error"} for
    a refusal, {"confirm"} for the question to put before sending it again
    with `confirmed`.

    The rule: a branch's own account does as it likes with
    it, and main is everybody's. Anybody else who is not an administrator may
    not merge it, merge into it, have a session merge or rebase it, switch to
    it or delete it. An administrator may, since an administrator controls
    everything, with two guards on a merge: never while that account's Claude
    session on the project is working, because a branch mid-prompt holds
    whatever half of the change has landed; and only when asked, each time,
    naming whose it is.
    """
    args = args if isinstance(args, dict) else {}
    names = ACCOUNTS() if ACCOUNTS else {}
    # The project directory is the owner's session's tree: what writes
    # its working files or moves its branch is the owner's, or an
    # administrator's who is asked and waits for that session to finish.
    tree = TREE_WRITES.get(action) or (TREE_WRITES["switch"] if action == "branch" and args.get("switch") else None)
    owner = (OWNER_UID() if OWNER_UID else "") or ""
    if tree and owner and owner != uid:
        who = names.get(owner) or "the owner"
        what, ask = tree
        if not admin:
            return {"error": f"the space directory is {who}'s working tree: only {who} can {what}"}
        if WORKING and WORKING(Path(repo).name, owner):
            return {"error": f"{who}'s coding agent session is working in the space directory: "
                             f"{what} when it is waiting"}
        if not args.get("confirmed"):
            return {"confirm": f"{ask.format(who=who)}\n\nThe space directory is {who}'s working tree."}
    if action == "merge":
        name = str(args.get("name") or "")
        into = str(args.get("into") or "") or (status(repo).get("branch") or "")
        ask = f"Merge {name} into {into}?"
        pairs = [(name, "merges it"), (into, "merges into it")]
    elif action == "ask" and kind in ("merge", "rebase"):
        name = str(args.get("branch") or "")
        ask = f"Ask the session to {kind} {name} {'into' if kind == 'merge' else 'onto'} {_main_branch(repo)}?"
        pairs = [(name, f"has the session {kind} it")]
    elif action in ("switch", "delete"):
        ask = ""
        pairs = [(str(args.get("name") or ""), "switches to it" if action == "switch" else "deletes it")]
    else:
        return {}
    main, trees = _main_branch(repo), _worktrees(repo)
    for b, what in pairs:
        o = branch_owner(repo, b, trees, main, names)
        if not o or o == uid:
            continue
        who = names.get(o) or "another account"
        if not admin:
            return {"error": f"{b} is {who}'s session's branch: only {who} {what}"}
        if not ask:
            continue                 # an administrator switches and deletes as git allows
        # The agent whose branch it is, by the name it starts with: each
        # works on its own branch in its own tree.
        ag = agents.get(b.split("/", 1)[0])
        if ag and WORKING and WORKING(Path(repo).name, o, ag.id):
            return {"error": f"{who}'s {ag.name} session is working right now: "
                             f"{ask[0].lower()}{ask[1:-1]} when it is waiting"}
        if not args.get("confirmed"):
            return {"confirm": f"{ask}\n\n{b} is {who}'s session's branch."}
    return {}


def _cap(text):
    b = text.encode("utf-8", "replace")
    if len(b) <= DIFF_MAX:
        return text
    cut = b[:DIFF_MAX].decode("utf-8", "ignore")
    return cut + f"\n… cut at {DIFF_MAX // 1000}kB; the rest is in the repository\n"


def payload(project, what, sha="", path="", n=None, branch=""):
    """One question about one project, for the route."""
    repo = WORKSPACE / project
    if not is_repo(repo):
        return {"error": "not a git repository"}
    if what == "status":
        return status(repo)
    if what == "log":
        return {"commits": log(repo, n or LOG_MAX), "total": log_total(repo)}
    if what == "show":
        return show(repo, sha)
    if what == "diff":
        return diff(repo, path)
    if what == "branches":
        return branches(repo)
    if what == "compare":
        return compare(repo, branch)
    if what in ("", "all"):
        return {"status": status(repo), "commits": log(repo, n or LOG_MAX),
                "total": log_total(repo), **branches(repo)}
    return {"error": "unknown question"}


# ---- the actions ----------------------------------------------
# Each one is a FIXED git command with checked arguments, the way every
# executing endpoint on this dashboard is a table lookup and never a string:
# a ref through check-ref-format, a sha through SHA_RE against the log, a
# path against what status reports, a message as an argument and never in a
# shell. Run under the acting account's author (GIT_AUTHOR_*, given as
# `env`) and the project's own credentials (the repository's helper and
# ssh alias, in its config already), which is why they run here and not on
# a node. Refusals are sentences; nothing here guesses.

# Whose press this git work is: the server sets it for a person's
# request, so their own token is asked before the project's.
ACTING = contextvars.ContextVar("git_acting", default="")

BRANCH_RE = re.compile(r"^(?!-)[A-Za-z0-9._/-]{1,120}$")
# A remote's name: the first segment of a row like origin/claude/x, and
# never a path of its own.
REMOTE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
NET_TIMEOUT = 120


def _creds(repo):
    """The credential helper for this project, out of the CONTROLLER's own
    record rather than out of the tree's config.

    Why this is needed at all: the mirror copies `remote.*` and
    `branch.*` from the tree and nothing else, because a credential helper is
    a command the tree names and this process is not going to run what a
    checkout asks it to. The consequence was a Git view that could read
    everything and reach nothing: Fetch and Pull on an https remote died on
    "could not read Username for https://...: terminal prompts disabled",
    which is git saying it had no credential and no terminal to ask at.

    There is one, and it is ours: linking the project wrote it to
    /config/gitcreds/<project> (projects.write_token), so naming it here
    trusts the tree with nothing. Added rather than substituted, so a
    controller that authenticates through gh for everything keeps doing so.
    """
    try:
        import projects                                     # noqa: PLC0415
        return projects.token_helpers(Path(repo).name, ACTING.get())
    except (ImportError, TypeError, OSError):
        return []                       # no projects module, its STATE unset (TypeError), or the file unreadable


def _run(repo, *args, env=None, timeout=30, index=True, register=None):
    """{code, out} of one git command, stderr folded into out.

    Through the controller's own git dir where one can be built, so what the
    tree's config names is not this process's to run. `index=False` for
    a command that has no business with the working tree: plumbing that reads
    objects and writes objects, where handing it the tree's index would let it
    stage things under somebody who is working in that checkout.
    """
    with _writing(repo):
        return _run_locked(repo, *args, env=env, timeout=timeout, index=index, register=register)


def run(repo, *args, env=None, timeout=30, index=True, register=None):
    """{code, out} of one git WRITE on a space's tree, for the modules beside
    this one: `_run`, by the name they call it. `register` is handed the
    process while it runs and None when it has ended, for a long one (a
    push) a person may stop; it runs in a session of its own then, so
    stopping it ends what it started as well."""
    return _run(repo, *args, env=env, timeout=timeout, index=index, register=register)


# One write at a time per repository. The write directory is ONE directory per
# tree, emptied and mirrored afresh at the start of every write and carried
# back at the end, so two writes overlapping is the second deleting the refs
# the first is standing on. The server answers each request on its own
# thread, so that takes two people, or one person and a session, and nothing
# rarer than that.
_write_locks = {}
_write_locks_guard = threading.Lock()


def _writing(repo):
    key = str(Path(repo).resolve())
    with _write_locks_guard:
        return _write_locks.setdefault(key, threading.RLock())


def _run_locked(repo, *args, env=None, timeout=30, index=True, register=None):
    try:
        own = _own(repo, write=True)
    except Unsafe:
        return {"code": 1, "out": UNSAFE}
    before, head_before, ups_before = {}, "", {}
    if own:
        before, head_before = _refs_of(own), _head_of(own)
        ups_before = _upstreams_of(own)
        argv = ["git", f"--git-dir={own}", f"--work-tree={repo}", *args]
    elif args[:1] == ("init",):
        # No repository here yet, so nothing of a tree's own to obey: the
        # one command that is run in the folder itself.
        argv = ["git", "-C", str(repo), *args]
    else:
        return {"code": 128, "out": "not a git repository"}
    # ...and the credential, which the mirror deliberately does not carry.
    cred = _creds(repo)
    if cred:
        # The empty helper first resets git's list, so the shared gh helper
        # the image installs globally is not asked ahead of the project's
        # own token and does not receive it back (the review of 26 Sep).
        argv[1:1] = ["-c", "credential.helper=", *[x for c in cred for x in ("-c", f"credential.helper={c}")]]
    e = {**os.environ, **(env or {}), "GIT_TERMINAL_PROMPT": "0"}
    if own:
        # The tree's object store, so a commit's objects land where the
        # session looks for them rather than in a directory of ours.
        common, gitdir = _layout(repo)
        e["GIT_OBJECT_DIRECTORY"] = str(common / "objects")
        if index:
            e["GIT_INDEX_FILE"] = str(gitdir / "index")
    try:
        if register is None:
            r = subprocess.run(argv, capture_output=True,
                               text=True, timeout=timeout, check=False, env=e)
        else:
            with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=e,
                                  start_new_session=True) as p:
                register(p)
                try:
                    so, se = p.communicate(timeout=timeout)
                except subprocess.TimeoutExpired:
                    with contextlib.suppress(OSError):
                        os.killpg(p.pid, signal.SIGKILL)
                    p.communicate()
                    raise
                finally:
                    register(None)
            r = subprocess.CompletedProcess(argv, p.returncode, so, se)
    except subprocess.TimeoutExpired:
        return {"code": 124, "out": f"git {args[0]} took longer than {timeout}s"}
    except OSError as ex:
        return {"code": 1, "out": str(ex)}
    out = ((r.stdout or "") + (r.stderr or "")).strip()[-4000:]
    if own:
        said = _apply(repo, own, before, head_before, ups_before)
        if said and not r.returncode:
            return {"code": 1, "out": f"{args[0]} ran, but the tree still stands where it "
                                      f"did: {said}"}
    return {"code": r.returncode, "out": out}


def _ok_branch(name):
    name = str(name or "").strip()
    if not BRANCH_RE.match(name) or name.endswith("/") or ".." in name or name.endswith(".lock"):
        return ""
    return name


def _has_branch(repo, name):
    return _git(repo, "show-ref", "--verify", "--quiet", f"refs/heads/{name}") is not None


def _dirty(repo):
    st = status(repo)
    return [f["path"] for f in st.get("files", []) if f["state"] != "untracked"]


def act(repo, action, args, env=None, may_push=True):
    """Do one thing to the repository; {ok, out, ...} or {error}."""
    args = args if isinstance(args, dict) else {}
    # The one action for a tree that has no repository: a project adopted
    # from a directory, or unpacked from an archive that carried none, can
    # otherwise never be versioned, built into dist/ or pushed, and the Git
    # view showed "nothing to show" with no way on. On main, nothing
    # committed: the first commit is the person's or a session's.
    if action == "init":
        if is_repo(repo):
            return {"error": "already a git repository"}
        r = _run(repo, "init", "-b", "main", timeout=30)
        return _done(r, "a repository, on main, with nothing committed yet", repo)
    if not is_repo(repo):
        return {"error": "not a git repository"}
    if action in ("pull", "switch", "revert", "commit", "discard"):
        # Every one of these writes the working tree through git's filters.
        # `merge` asks lower down, where it is known whether this one checks
        # anything out; fetch, push and the branch verbs never touch a file.
        no = _no_drivers(repo)
        if no:
            return no
    if action == "fetch":
        r = _run(repo, "fetch", "--prune", env=env, timeout=NET_TIMEOUT)
        return _done(r, "fetched", repo)
    if action == "pull":
        if _dirty(repo):
            return {"error": "there are uncommitted changes: commit or discard them first, so a pull cannot land on top of them"}
        r = _run(repo, "pull", "--ff-only", env=env, timeout=NET_TIMEOUT)
        if r["code"] and "diverged" in r["out"] or r["code"] and "Not possible to fast-forward" in r["out"]:
            return {"error": "the branch and its upstream have both moved: this only fast-forwards; merge or rebase from a shell, or ask a coding agent"}
        return _done(r, "pulled", repo)
    if action == "push":
        if not may_push:
            return {"error": "this space has no push rights: they are granted in the clone dialog, once"}
        st = status(repo)
        branch = st.get("branch") or ""
        if not branch or branch == "(detached)":
            return {"error": "not on a branch"}
        # Named in full, both ends: this branch to the branch it follows, or
        # to its own name on origin. A bare push sends what the config says
        # to send, and never more than this one branch is meant here.
        here = f"refs/heads/{branch}"
        remote = (_git(repo, "config", "--get", f"branch.{branch}.remote") or "").strip()
        there = (_git(repo, "config", "--get", f"branch.{branch}.merge") or "").strip()
        if st.get("upstream") and remote and remote != "." and there.startswith("refs/heads/"):
            r = _run(repo, "push", remote, f"{here}:{there}", env=env, timeout=NET_TIMEOUT)
        else:
            r = _run(repo, "push", "-u", "origin", f"{here}:{here}", env=env, timeout=NET_TIMEOUT)
        return _done(r, "pushed", repo)
    if action == "branch":
        name = _ok_branch(args.get("name"))
        if not name:
            return {"error": "a branch name is letters, digits and . _ / -"}
        if _has_branch(repo, name):
            return {"error": f"{name} already exists"}
        at = str(args.get("at") or "HEAD")
        if at != "HEAD" and not SHA_RE.match(at):
            return {"error": "not a commit"}
        # A new branch where the tree is, switched to, takes the uncommitted
        # changes along as git does: it starts at the commit they were made
        # on, so nothing is carried onto a wrong branch. Through switch's own
        # dirty check it was made and then refused, a branch left behind and
        # the tree where it was.
        if args.get("switch") and at == "HEAD":
            return _done(_run(repo, "switch", "-c", name, env=env), f"on {name}, new")
        r = _run(repo, "branch", "--", name, at, env=env)
        if r["code"]:
            return {"error": r["out"] or "could not create the branch"}
        if args.get("switch"):
            return act(repo, "switch", {"name": name}, env=env)
        return {"ok": True, "out": f"{name} created at {at[:7] if at != 'HEAD' else 'HEAD'}"}
    if action == "switch":
        name = _ok_branch(args.get("name"))
        if not name or not _has_branch(repo, name):
            return {"error": "no such branch"}
        if _dirty(repo):
            return {"error": "there are uncommitted changes: commit or discard them before switching, so they cannot be carried onto the wrong branch"}
        r = _run(repo, "switch", "--", name, env=env)
        return _done(r, f"on {name}")
    if action == "merge":
        # Into the branch the tree is ON, which is what git does and the only
        # thing a person can reason about from a row: to put a feature into
        # main you Switch to main and press Merge on the feature. Nothing
        # here switches for you: a button that moved the tree under you on
        # the way to doing something else is how you lose track of where you
        # are.
        name = _ok_branch(args.get("name"))
        if not name or not _has_branch(repo, name):
            return {"error": "no such branch"}
        here = (status(repo).get("branch") or "")
        into = _ok_branch(args.get("into")) if args.get("into") else here
        if not into or into == "(detached)":
            return {"error": "not on a branch"}
        if name == into:
            return {"error": f"{name} is the branch the tree is on" if into == here
                             else f"{name} cannot be merged into itself"}
        # Two branches with no commit in common. git refuses them by
        # default, because it is usually the wrong branch; here it is how a
        # project that began without a repository comes together, so the
        # page asks and sends `unrelated` with the answer. Asked last on each
        # path below, after every refusal that stands whatever the answer.
        unrelated = _git(repo, "merge-base", f"refs/heads/{into}", f"refs/heads/{name}") is None \
            and _has_branch(repo, into)
        ask_first = {"error": f"{name} and {into} share no history", "unrelated": True} \
            if unrelated and not args.get("unrelated") else None
        if into != here:
            # Into a branch the tree is NOT on: main, from wherever the tree
            # stands. The pull request button does exactly this on a server,
            # and nobody's checkout moves; here it is a temporary worktree on
            # `into`, merged in and removed, so the session working in the
            # project directory sees nothing change under it. Only main: the
            # other direction, main into the branch you are on, is the
            # in-place merge below, and anything else is a shell's.
            main = _main_branch(repo)
            if into != main:
                # No main at all: a repository whose only branches
                # are neither main nor master. The name was interpolated
                # empty and the refusal read "or on :".
                if not main:
                    return {"error": f"this space has no main or master branch, so there is "
                                     f"nothing to merge into: a merge from here lands on {here}"}
                return {"error": f"a merge from here lands on {here}, or on {main}: "
                                 f"Switch to {into} to merge into it"}
            if not _has_branch(repo, into):
                return {"error": "no such branch"}
            behind = _behind_upstream(repo, into)
            if behind:
                return {"error": behind}
            return ask_first or _merge_off_tree(repo, name, into, env, unrelated=unrelated)
        no = _no_drivers(repo, merging=True)
        if no:
            return no
        if _dirty(repo):
            return {"error": "there are uncommitted changes: commit or discard them first, "
                             "so the merge is its own commit"}
        if into == _main_branch(repo):
            behind = _behind_upstream(repo, into)
            if behind:
                return {"error": behind}
        if ask_first:
            return ask_first
        r = _run(repo, "merge", "--no-edit", *(["--allow-unrelated-histories"] if unrelated else []),
                 name, env=env)
        if r["code"]:
            # LEFT IN CONFLICT on purpose, where revert aborts. A conflicted
            # merge is a state this view already knows: the Changes section
            # lists the files and offers the merge in progress to the
            # session, which is the one thing that can finish it. Aborting
            # would throw that away to say the same sentence.
            if any(f["state"] == "conflict" for f in status(repo).get("files", [])):
                return {"error": f"{name} does not merge into {into} cleanly: the files are "
                                 "under Changes, with the button that hands the merge to a session"}
            _run(repo, "merge", "--abort", env=env)
            return {"error": r["out"] or "could not merge"}
        return _done(r, f"merged {name} into {into}")
    if action == "revert":
        sha = str(args.get("sha") or "")
        if not SHA_RE.match(sha):
            return {"error": "not a commit"}
        parents = (_git(repo, "show", "--no-patch", "--format=%P", sha) or "").split()
        if not parents:
            return {"error": "no such commit"}
        if _dirty(repo):
            return {"error": "there are uncommitted changes: commit or discard them first, so the revert is its own commit"}
        extra = ["-m", "1"] if len(parents) > 1 else []
        r = _run(repo, "revert", "--no-edit", *extra, sha, env=env)
        if r["code"]:
            _run(repo, "revert", "--abort", env=env)
            return {"error": "the revert does not apply cleanly, so it was abandoned; ask a coding agent to do it by hand"}
        return _done(r, "reverted")
    if action == "commit":
        msg = " ".join(str(args.get("message") or "").split())
        if not msg:
            return {"error": "a commit needs a message"}
        st = status(repo)
        listed = [f["path"] for f in st.get("files", [])]
        if not listed:
            return {"error": "nothing to commit"}
        want = args.get("paths")
        paths = [p for p in (want if isinstance(want, list) else listed) if p in listed]
        if not paths:
            return {"error": "none of those is a changed file"}
        r = _run(repo, "add", "-A", "--", *paths, env=env)
        if r["code"]:
            return {"error": r["out"] or "could not stage"}
        r = _run(repo, "commit", "-m", msg, "--", *paths, env=env)
        if r["code"]:
            return {"error": r["out"] or "could not commit"}
        return {"ok": True, "out": r["out"], "commit": (_git(repo, "rev-parse", "--short=7", "HEAD") or "").strip()}
    if action == "discard":
        path = str(args.get("path") or "")
        st = status(repo)
        f = next((x for x in st.get("files", []) if x["path"] == path), None)
        if not f:
            return {"error": "not a changed file"}
        if f["state"] == "untracked":
            r = _run(repo, "clean", "-f", "--", path, env=env)
        else:
            r = _run(repo, "restore", "--staged", "--worktree", "--", path, env=env)
        return _done(r, f"{path} discarded")
    if action == "delete":
        name = _ok_branch(args.get("name"))
        if not name or not _has_branch(repo, name):
            return {"error": "no such branch"}
        st = status(repo)
        if name == st.get("branch"):
            return {"error": "that is the branch the tree is on; switch first"}
        if name == _main_branch(repo):
            return {"error": f"{name} is the main branch; it stays"}
        r = _run(repo, "branch", "-D" if args.get("force") else "-d", "--", name, env=env)
        if r["code"] and "not fully merged" in r["out"] and not args.get("force"):
            # git's own answer is about COMMITS, and it is right about those.
            # Whether anything would be LOST is a different question, and for
            # work that shipped another way the answer is no: say which of
            # the two this is, so the second press is a decision rather than
            # a shrug.
            main = _main_branch(repo)
            same = bool(main) and _run(repo, "diff", "--quiet", f"{main}...{name}",
                                       index=False)["code"] == 0
            return {"error": (f"{name} has commits that are on no other branch, but nothing in "
                              f"them that {main} does not already have: deleting it loses the "
                              "history and no work") if same else
                             f"{name} has commits that are on no other branch: deleting it loses them",
                    "unmerged": True, "same": same}
        return _done(r, f"{name} deleted")
    if action == "delete-remote":
        # The branch on the git host, which is a push that removes a ref
        # rather than anything local. Offered only where it
        # cannot lose work: every commit on it is already on main, checked
        # HERE and not only in the view, because what the row says and what
        # the button does have to be the same fact.
        if not may_push:
            return {"error": "this space has no push rights: they are granted in the clone dialog, once"}
        full = str(args.get("name") or "")
        remote, _, branch = full.partition("/")
        if not REMOTE_RE.fullmatch(remote) or not _ok_branch(branch):
            return {"error": "not a remote branch"}
        ref = f"refs/remotes/{remote}/{branch}"
        if _git(repo, "show-ref", "--verify", "--quiet", ref) is None:
            return {"error": f"there is no {full} here; Fetch first"}
        main = _main_branch(repo)
        if not main:
            return {"error": "this space has no main or master branch to judge a delete against"}
        if branch in ("main", "master", "HEAD"):
            return {"error": f"{full} is the main branch on the host; it stays"}
        if _run(repo, "merge-base", "--is-ancestor", ref, main, index=False)["code"]:
            return {"error": f"{full} has commits {main} does not: merge it first, or remove it "
                             "on the host, where the warning is the host's to give"}
        r = _run(repo, "push", remote, "--delete", branch, env=env, timeout=NET_TIMEOUT)
        if r["code"]:
            return _done(r, "", repo)
        # The remote-tracking ref goes with it, by the ordinary path rather
        # than by hand, so the view redraws from what the remote now says.
        _run(repo, "fetch", "--prune", env=env, timeout=NET_TIMEOUT)
        return {"ok": True, "out": f"{full} deleted on {remote}"}
    return {"error": "unknown action"}


def _behind_upstream(repo, branch):
    """Why a merge into `branch` should wait, or "" when it should not.

    A merge into a branch whose upstream has moved is how a copy of main on
    the share ends up 294 commits behind the git host and one commit ahead of
    it at the same time: the merge is fine, and then it cannot go anywhere
    without a reconcile nobody asked for. The network bar
    already says pull first when both have moved; this is the same sentence
    said before the thing that causes it, rather than after.
    """
    up = (_git(repo, "rev-parse", "--abbrev-ref", "--symbolic-full-name",
               f"{branch}@{{upstream}}") or "").strip()
    if not up:
        return ""
    n = (_git(repo, "rev-list", "--count", f"{branch}..{up}") or "").strip()
    if not n.isdigit() or not int(n):
        return ""
    return (f"{branch} here is {n} commit{'' if n == '1' else 's'} behind {up}: Pull first, so "
            f"the merge lands on what the host already has rather than leaving {branch} "
            "both ahead and behind")


def _merge_off_tree(repo, name, into, env, unrelated=False):
    """Merge `name` into `into` with nothing checked out; {ok, out} or {error}.

    The pull request button's job, and nobody's checkout moves. This used to
    stand on `into` in a temporary worktree; it is plumbing now, which is
    better on every count that matters here. No files are written, so the tree
    a session is working in is untouched and no content filter is involved,
    which is what lets it run on a repository the controller will not commit
    in. It is also the merge git itself does: the same three-way, the same
    message, the same two parents in the same order.
    """
    a = (_git(repo, "rev-parse", "--verify", f"refs/heads/{into}") or "").strip()
    b = (_git(repo, "rev-parse", "--verify", f"refs/heads/{name}") or "").strip()
    if not a or not b:
        return {"error": "no such branch"}
    if _git(repo, "merge-base", "--is-ancestor", b, a) is not None:
        return {"ok": True, "out": f"{name} is already in {into}"}
    msg = f"Merge branch '{name}' into {into}"
    if _git(repo, "merge-base", "--is-ancestor", a, b) is not None:
        new, msg = b, f"{into}: fast-forward to {name}"
    else:
        # git 2.38 (Oct 2022) and the oldest thing this module requires of
        # git; `aerie doctor` checks for it by name, because the controller and
        # a node are built from different Ubuntus and have differed by a
        # release without anything saying so.
        r = _run(repo, "merge-tree", "--write-tree",
                 *(["--allow-unrelated-histories"] if unrelated else []), a, b, env=env, index=False)
        first = ((r["out"] or "").splitlines() or [""])[0].strip()
        if r["code"] or not SHA_RE.match(first):
            return {"error": f"{name} does not merge into {into} cleanly: send it to the session "
                             f"with merge into {into} picked, and it resolves the clash "
                             f"on its branch"}
        r = _run(repo, "commit-tree", first, "-p", a, "-p", b, "-m", msg, env=env, index=False)
        new = ((r["out"] or "").splitlines() or [""])[0].strip()
        if r["code"] or not SHA_RE.match(new):
            return {"error": r["out"] or "could not make the merge commit"}
    r = _run(repo, "update-ref", "-m", msg, f"refs/heads/{into}", new, a, env=env, index=False)
    if r["code"]:
        return {"error": r["out"] or f"could not move {into}"}
    return {"ok": True, "out": f"merged {name} into {into}"}


# What git says when it wanted a credential and had neither one nor a
# terminal to ask at. It is the truth and it names nothing a person can do,
# which is the half this replaces.
NO_CRED = re.compile(r"could not read Username|could not read Password|Authentication failed", re.I)


def _done(r, said, repo=None):
    if r["code"]:
        out = r["out"] or f"git failed ({r['code']})"
        if repo is not None and NO_CRED.search(out):
            return {"error": _no_cred_why(repo, out)}
        return {"error": out}
    return {"ok": True, "out": r["out"] or said}


def _no_cred_why(repo, out):
    """The refusal for a network action the host would not let through.

    Two different situations wear one message from git, so they are told
    apart here: a project with no stored token has nothing to authenticate
    with, and one with a token that the host rejected has the wrong token.
    Both name what to do; git's own line names only what happened.
    """
    host = ""
    m = re.search(r"https?://([^/'\"\s]+)", out)
    if m:
        host = m.group(1)
    where = f"{host} " if host else ""
    # Each person's own token: the one asking
    # is told about theirs.
    if _creds(repo):
        return (f"{where}rejected your token for this space: it is expired, revoked "
                "or made for another scope. Give a new one under Your access token, in "
                "Repository in its notebook's Settings.")
    return (f"you have not given this space a token, and {where}asks for one: give yours "
            "under Your access token, in Repository in its notebook's Settings. "
            "Git said it had no credential and no terminal to ask at.")


# ---- Send to Claude --------------------------------------------
# A commit, a diff, a branch or a conflict, handed to the project's session
# as a line the operator could have typed, the way a roadmap step and the
# version question arrive. The line names what was picked precisely enough
# for the session to go and read it itself (a sha, a path, a branch), and
# says what is being asked; it never carries the diff, which the session
# can read from the tree, and which would be a page of text in a prompt.

ASKS = {
    "review":  "review it: what it changes, and anything worth fixing",
    "explain": "explain what it changes and why, in plain words",
    "revert":  "revert it (a new commit undoing it) and say what that undoes",
    "rebase":  "rebase it onto {main}, resolving anything that conflicts, and say what moved",
    "merge":   "merge it into {main} (fast-forward if you can, a merge commit if not) and say what it brought in",
    "conflicts": "the tree is mid-merge with conflicts: resolve them, finish the merge, and say what you decided in each file",
    "diff":    "look at the uncommitted change and say whether it is right, before it is committed",
}


def ask(repo, project, kind, args, sessions=(), session=""):
    """Compose the ask and type it into `session`: the presser's own Claude
    session on the project. The bare name alone was the owner's, so a
    second account's press typed into the owner's conversation."""
    if TELL is None or TMUX_NAME is None:
        return {"error": "no way to reach a session from here"}
    args = args if isinstance(args, dict) else {}
    main = _main_branch(repo) or "main"
    what = ASKS.get(kind)
    if not what:
        return {"error": "not a thing to ask"}
    what = what.format(main=main)
    sha, path, branch = str(args.get("sha") or ""), str(args.get("path") or ""), str(args.get("branch") or "")
    if sha:
        if not SHA_RE.match(sha) or _git(repo, "cat-file", "-e", f"{sha}^{{commit}}") is None:
            return {"error": "not a commit"}
        subject = (_git(repo, "show", "--no-patch", "--format=%s", sha) or "").strip()
        about = f"commit {sha[:7]} ({subject})"
    elif path:
        listed = {f["path"] for f in status(repo).get("files", [])}
        if path not in listed:
            return {"error": "not a changed file"}
        about = f"the uncommitted change to {path}"
    elif branch:
        if not _ok_branch(branch) or not _has_branch(repo, branch):
            return {"error": "no such branch"}
        about = f"the branch {branch}"
    elif kind == "conflicts":
        about = "the merge in progress"
    else:
        return {"error": "nothing picked"}
    line = f"From the operator, on the Git view of {project}: {about}; {what}."
    session = session or running_session("", project, set(sessions))
    r = TELL(session, line, sessions)
    if r.get("error"):
        return r
    return {"ok": True, "sent": bool(r.get("sent")), "session": session, "text": line}


# ---- the Git view's actions, one call from the dashboard's /api/git ----------

def in_use(project, action, args, uid):
    """Why the project directory's own Claude session keeps this action off
    it right now, or "". Both a switch and a merge rewrite the working tree.
    A merge is not a switch, but it lands other people's files in a
    directory a session is reading and editing right now, which is the same
    surprise for the same reason, so it waits for the same moment.

    A merge INTO ANOTHER branch (into: main, from wherever the tree stands)
    is done with plumbing and checks nothing out, so it moves nothing here
    and the session is no reason to refuse it: that is the merge the
    operator makes to accept a session's work while it keeps working."""
    # A new branch switched to moves the branch the session is on as a
    # switch does (it went round this, the tree moved under an open
    # session).
    switching = action == "switch" or (action == "branch" and bool(args.get("switch")))
    lands_here = switching or (
        action == "merge" and str(args.get("into") or "")
        in ("", status(WORKSPACE / project).get("branch") or ""))
    if not lands_here:
        return ""
    # The project directory is the owner's session's tree. A switch waits
    # while that session is open at all, since it changes the branch the
    # session is on; a merge only while it is WORKING, since a session at
    # its prompt sees the changed files when it next reads them, and it
    # was one merely open that refused the operator's own merge.
    # "your" to the owner: "the owner's" read as somebody else's.
    owner_uid = OWNER_UID()
    whose = "your" if uid == owner_uid else f"{OWNER_NAME()}'s"
    if switching:
        if SESSION_OPEN(project):
            return (f"{whose} coding agent session is running in this directory; end it "
                    "before switching the branch under it")
    elif WORKING(project, owner_uid):
        return f"{whose} coding agent session is working in this directory; merge when it is waiting"
    return ""


# A push read for secrets first (pushscan through gitrelay): SCAN
# answers {held: [findings]} for the project's tree and OKAY records what a
# person approved. Set by server.py; None in a test that has neither.
SCAN = None
OKAY = None
# The findings a confirm listed, by (project, account), until its answer
# comes: the answer okays those and nothing found since.
_asked = {}
_asked_lock = threading.Lock()


def _push_hold(project, who, found, confirmed):
    """The Git view's Push with findings: the question to put, or None
    once every finding is one this account was shown and said yes to
    (those are okayed). A question lists at most pushscan.SHOWN lines, and
    a line found after it was put is asked about in the next."""
    import pushscan                                       # noqa: PLC0415
    with _asked_lock:
        seen = _asked.pop((project, who), set()) if confirmed else set()
    yes = [f for f in found if f["key"] in seen]
    if yes and OKAY is not None:
        OKAY(project, yes, who)
    rest = [f for f in found if f["key"] not in seen]
    if not rest:
        return None
    shown = rest[:pushscan.SHOWN]
    with _asked_lock:
        _asked[(project, who)] = {f["key"] for f in shown}
    more = "\n...and more, asked about after these" if len(rest) > len(shown) else ""
    return {"error": pushscan.summary(rest),
            "confirm": f"{pushscan.summary(rest)}:\n\n{pushscan.block(shown)}{more}\n\n"
                       "Push anyway? These exact lines will not be asked about again."}


def verb(project, action, req, me, *, prefix, principal):
    """One of the Git view's actions, once server.py
    has let this account act on the project and in_use has said the tree
    is free: `ask` puts a question to the presser's own session, and
    anything else is act under the account's author and the project's
    own credentials, audited. {ok} or {error}."""
    if action == "ask":
        # The presser's own session, by the name the roadmap's send uses:
        # the bare name alone was the owner's.
        return ask(WORKSPACE / project, project, field(req, "kind"), req.get("args") or {},
                   SESSIONS(), session=running_session(prefix, project, set(SESSIONS()), field(req, "session")))
    if action == "ci-fix":
        # The CI watch's fix for one line: written into the
        # working tree, uncommitted, never pushed; Changes shows it.
        args = req.get("args") if isinstance(req.get("args"), dict) else {}
        r = CI_FIX(project, str(args.get("where") or "")) if CI_FIX else {"error": "the CI watch is off"}
        if r.get("ok"):
            AUDIT(principal, "git-ci-fix", project, {"path": r["file"], "at": r["line"]})
        return r
    if action == "push" and SCAN is not None:
        # Lines that look like a secret or something private hold the
        # push until the presser has read them (the confirm carries them
        # whole); Push again with `confirmed` okays the lines that confirm
        # listed and pushes when those were all there is.
        args = req.get("args") if isinstance(req.get("args"), dict) else {}
        got = SCAN(project)
        found = got.get("held") or [] if isinstance(got, dict) else []
        held = _push_hold(project, (me or {}).get("name") or "", found, bool(args.get("confirmed"))) if found else None
        if held:
            return held
    r = act(WORKSPACE / project, action, req.get("args") or {}, env=GIT_ENV(me, project),
            may_push=MAY_PUSH(project))
    if action == "init" and r.get("ok"):
        EXCLUDE(WORKSPACE / project)      # the code map is never the project's
    if r.get("ok"):
        AUDIT(principal, "git-" + action, project,
              {k: v for k, v in (req.get("args") or {}).items()
               if k in ("name", "sha", "path", "at")})
    return r


def view(name, what, sha="", path="", n=0, branch=""):
    """The notebook's Git view: plumbing reads on the
    project's tree, for a project the server has let this account see. A
    sha and a path are checked here against what the repository itself
    reports; nothing from the query reaches a command line as anything
    else. The whole view (`what` "" or "all") carries what the network bar
    may offer too. {..} or {error}."""
    r = payload(name, what, sha=sha, path=path, n=n, branch=branch)
    if what in ("", "all") and not r.get("error"):
        # What the network bar may offer: a remote to talk to, and
        # the project's push rights, granted once in the clone dialog.
        r["remote"] = has_remote(WORKSPACE / name)
        r["push"] = MAY_PUSH(name)
        # Whose working tree this is: the page says so to anybody
        # else, and offers them nothing that changes it.
        r["owner"] = OWNER_NAME() or ""
        # The host by its name (GitHub, Gitea, or the machine's own),
        # so the view can say "in step with GitHub" and not "origin".
        r["host"] = HOST_OF(remote_url(WORKSPACE / name))
        # What the CI watch last found, for the CI section.
        r["ci"] = CI_OF(name) if CI_OF else {}
    return r
