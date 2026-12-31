#!/usr/bin/env python3
"""One version identity per project, rendered for whatever is asking.

**Why this is not one string.** The obvious design (pick a version, write it
everywhere) cannot be built. An Android `versionCode` must be a monotonically
increasing integer; a Firefox `manifest.json` version must be dot-separated
digits; npm wants semver; Python wants PEP 440. Those formats genuinely
disagree, so a scheme insisting on one literal string breaks on the first real
artifact.

So there is **one input and several renderings**. The input is three parts:

  target   the VERSION file at the project root: MAJOR.MINOR.PATCH, one line,
           hand-edited. The only part a person ever decides, and a statement
           about where the project is going rather than where it has been.
  ordinal  `git rev-list --count HEAD`, the ordering a sha cannot give. Two
           bugs stamped abc1234 and def5678 do not say which came first, which
           is exactly what "first spotted in" has to answer.
  sha      the short commit: exact identity, no order.

**Why rev-list --count and not `git describe`'s count.** They look
interchangeable and are not. `git describe` counts commits *since the last
tag*, so that number RESETS to zero every time a tag is cut. Feed it to
Android's versionCode and the first build after a release is rejected: Play
requires the code to be strictly greater than the last one uploaded, forever.
rev-list counts every commit reachable from HEAD, never resets, and works
before the first tag exists, which matters here, where there are none yet.
Not a CI run number either: rev-list is reproducible from any checkout, works
offline, and survives a workflow being renamed.

Two honest limits on the ordinal, written here so nobody later mistakes it for
a globally unique id. It counts commits reachable from HEAD, so a branch and
main can produce the same number. That is fine, because only main builds
publish a code. And it only rises while history does: a squash or a force-push
that drops commits from main lowers it, which for an app already on Play is
unrecoverable. Do not rewrite the trunk of a project that ships an APK.
And adopting this scheme in a CLONED repo that already published elsewhere
needs one check first: Play requires the next versionCode to exceed the last
one ever uploaded, and this repo's commit count bears no relation to codes a
previous maintainer picked by hand. Compare `aerie version --code` against the
app's last published code before shipping: if it is not higher, the store
will refuse the build, and nothing here can know that.

**A tag on HEAD drops the -dev suffix.** `0.4.0-dev.390` sorts before `0.4.0`
under semver, which is the correct relationship between heading for something
and arriving, and it comes free rather than needing a rule.

**A project with no VERSION file still answers**, falling back to
`git describe --tags --always --dirty` and saying so. Every project can be
asked; one that has not opted in should degrade, not fail.

**A repo can ship two products, and then one number is a lie.** An APK and a
browser extension in one tree do not share a maturity: the extension can be at
2.1 while the app is new at 0.3, and bumping minor for an app feature would
silently move the extension's user-visible version for whoever installed it.

So a *component* is any directory holding its own VERSION file: discovered,
not configured, the same deal `dist/` is. The root VERSION is the project's
and is what an unqualified `aerie version` answers, unchanged. A component
answers for itself.

Only the target splits. The sha is the repo's either way, and the ordinal
becomes the count of commits that touched THAT directory: still strictly
increasing, so versionCode and AMO stay satisfied, but an untouched product's
version stops moving every time its neighbor is edited. That churn is the
whole reason to split them: a shipped extension should not appear to change
because somebody edited the app.

**Who may move it.** A per-project policy, because most of the coding here
happens through prompts and by bump time nobody remembers what three weeks
contained. `locked` (the default) keeps it entirely with the operator; `patch`,
`minor` and `open` delegate progressively more. Enforced here rather than
requested in a prompt, because the point of the setting is not relying on the
model's judgment. It stops `aerie version bump` and the file tools; it does not
stop Bash, the same honest limit the sibling-project deny list has. What
actually makes a bad bump recoverable is that VERSION is committed: every move
is in `git log` with a date and a message saying who made it.
"""
import os as _os
import sys as _sys
# Beside this file, whichever way it was loaded: bb's own Python loads the
# modules by path, where a plain sibling import finds nothing.
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from names import running_session   # noqa: E402
from fields import field   # noqa: E402
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading

# `aerie` execs this module by path, so its directory is not on sys.path the way
# it is when the dashboard imports it. One module object per process either
# way: the in-process half of the lock is a dict in there.
_here = os.path.dirname(os.path.abspath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)
import agents  # noqa: E402
import proofs  # noqa: E402
import statefile  # noqa: E402
# What a repository carries for AerieOS, the one list (lib/repofiles.py):
# after this folder, never before it, since the two share a module's name.
_lib = os.path.join(os.path.dirname(_here), "lib")
if _lib not in sys.path:
    sys.path.append(_lib)
import repofiles  # noqa: E402
import time
from vers import vkey  # noqa: E402
from pathlib import Path

WORKSPACE = None
STATE = None
FILE = None
write_json = None
# Injected rather than imported, the way notebook.py takes them: the CLI loads
# these modules by path, and importing them again here would make a second
# copy with its own configuration and its own idea of where the state lives.
roadmap = None
bugs = None
changelog = None
tell = None
tmux_name = None

# The file a project declares its target in. One line, at the repo root.
VERSION_FILE = "VERSION"

# MAJOR.MINOR.PATCH and nothing else. Deliberately strict: the value of the
# file is that everything downstream can assume the shape, so "0.4" or
# "v0.4.0" should fail once here where it can be reported, rather than push
# the guessing into five renderers.
TARGET_RE = re.compile(r"^(\d{1,6})\.(\d{1,6})\.(\d{1,6})$")

# What a session may move, weakest to strongest. The default is the strongest
# because a version is a claim about the project: the operator should opt into
# delegating it rather than out.
# `start` is the one that delegates nothing and still unblocks something:
# a project with NO version can be given its first one by a session, and
# every move after that stays the operator's. Creating a version and moving
# one are different decisions (the first has no claim to overwrite), and
# without this the only way to let a session write the first VERSION was to
# hand it the bumping as well.
POLICIES = ("locked", "start", "patch", "minor", "open")
_ALLOWS = {"locked": (), "start": (), "patch": ("patch",),
           "minor": ("patch", "minor"), "open": ("patch", "minor", "major")}
# Which policies let a session create the FIRST version. Not derived from
# _ALLOWS: `start` delegates no part and is exactly this permission.
_MAY_INIT = ("start", "patch", "minor", "open")

PARTS = ("major", "minor", "patch")

# The same lock the roadmap and the tracker take, and for the same reason: the
# dashboard is one process and a `aerie` invocation is another, and a threading
# lock guards the threads of one. Both would load, both mutate their own copy,
# both write, and os.replace makes each write atomic while doing nothing about
# the second landing on top of the first. See statefile.py.
_lock = statefile.on(lambda: FILE)


def configure(*, workspace, state, write_json, roadmap_mod=None, bugs_mod=None,
              changelog_mod=None, tell_fn=None, tmux_name_fn=None):
    globals().update(WORKSPACE=Path(workspace), STATE=Path(state),
                     write_json=write_json, roadmap=roadmap_mod, bugs=bugs_mod,
                     changelog=changelog_mod, tell=tell_fn,
                     tmux_name=tmux_name_fn)
    globals()["FILE"] = Path(state) / "versions.json"


# The tree a release is judged by, while one is: (project,
# a tree of the commit, the branch it was pushed on). This thread's alone:
# every other question asked meanwhile is about the space's own directory.
_judging = threading.local()


def root(project):
    """The tree a question is asked of: the project directory, or the
    worktree the caller stands in (AERIE_VERSION_TREE, which bb sets from its
    cwd) when that is one of this project's. A session working in a
    worktree asked `aerie version --file` for a package name and was answered
    for the main checkout's HEAD, and shipped nothing rather than a file
    named after a commit that did not hold its code: the branch's
    own commits, VERSION file and ordinal are what a build there is about.
    Checked to lie under the project's worktrees, or to be a worktree of
    the project's own repository wherever it is (a Claude Code worktree
    under the project's .claude/worktrees), so the variable cannot
    point this at another project's tree."""
    at = getattr(_judging, "tree", None)
    if at and at[0] == project:
        return at[1]
    want = os.environ.get("AERIE_VERSION_TREE") or ""
    if want:
        try:
            p = Path(want).resolve()
            if p.is_dir() and ((WORKSPACE / ".worktrees" / project).resolve() in p.parents
                               or (WORKSPACE / project / ".claude" / "worktrees").resolve() in p.parents
                               or _same_repo(p, WORKSPACE / project)):
                return p
        except OSError:
            pass
    return WORKSPACE / project


def _same_repo(tree, main):
    """Whether `tree` is a worktree whose .git file points into `main`'s
    repository: its gitdir under main/.git/worktrees."""
    try:
        line = (tree / ".git").read_text().strip()
    except OSError:
        return False
    if not line.startswith("gitdir:"):
        return False
    gitdir = Path(line.split(":", 1)[1].strip())
    gitdir = (tree / gitdir).resolve() if not gitdir.is_absolute() else gitdir.resolve()
    return (Path(main) / ".git" / "worktrees").resolve() in gitdir.parents


# Never treat these as a component. dist/ holds outputs, not sources, and
# the rest are other people's trees.
_SKIP = {"node_modules", "vendor", "dist", "build", "target", ".git",
         "__pycache__", "venv", ".venv", "gradle", "test", "tests", "docs"}


def components(project):
    """Directories one level under the project that carry their own VERSION.

    Exactly one level, and the same one candidates() offers and init()
    accepts: three functions with three different ideas of where a component
    may live is how a VERSION file ends up created somewhere the tab never
    finds. One level also keeps a vendored tree's own VERSION two levels down
    from showing up as a product this project ships.

    Empty for the overwhelming majority of projects, which ship one thing and
    want one number. A component exists because somebody put a file there.
    """
    base = root(project)
    try:
        entries = sorted(base.iterdir())
    except OSError:
        return []
    return sorted(p.name for p in entries
                  if p.is_dir() and not p.name.startswith(".")
                  and p.name not in _SKIP
                  and (p / VERSION_FILE).is_file())


# What a git read about history answered, kept per tree against a stamp of
# the repository's own files (the Artifacts view took
# nine seconds on the controller, sixteen git commands on a network share at
# half a second each, five of them repeats). Counts, a file's last commit, a
# tag, an old VERSION: none of them moves until a commit, a tag or a fetch
# does, and each of those rewrites a file the stamp reads. Status and
# describe read the working tree, which no file under .git follows, and are
# asked every time; so is anything carrying an env (a commit's identity).
_HISTORY = frozenset(("rev-parse", "rev-list", "log", "show", "tag", "symbolic-ref", "merge-base"))
_git_kept = {}
GIT_KEPT_S = 300.0


def _git_stamp(tree):
    """The repository's state as its own files say it, without running git:
    HEAD and the ref it names by content, and the index, packed refs, tags,
    remote refs, HEAD's reflog and FETCH_HEAD by time and size. None for a .git that is not
    a directory (a worktree's), which is then asked every time."""
    g = Path(tree) / ".git"
    try:
        if not g.is_dir():
            return None
        head = (g / "HEAD").read_bytes()[:512]
        ref = head.decode(errors="replace").partition("ref:")[2].strip()
        out: list = [head, (g / ref).read_bytes()[:128] if ref and (g / ref).is_file() else b""]
        # A push moves origin's refs without FETCH_HEAD; HEAD's reflog
        # follows every move of HEAD itself.
        for p in ("index", "packed-refs", "FETCH_HEAD", "logs/HEAD", "refs/tags", "refs/heads",
                  "refs/remotes", "refs/remotes/origin"):
            try:
                s = (g / p).stat()
                out.append((s.st_mtime_ns, s.st_size))
            except FileNotFoundError:
                out.append(None)
        return tuple(out)
    except OSError:
        return None


# The controller's guarded git (git.py), given by the server alone. With it,
# nothing here runs git in a tree: a read goes through the controller's own
# git dir and a write through its write dir, so the tree's hooks, programs
# and rewrites, which a session of the space writes, are not the dashboard's
# to obey. Without it this is a session's own process (aerie version asked
# from its tree, as its own account), and git runs in the tree as it always
# has: the tree's config is the asker's own.
GUARD = None

# What changes the repository or reaches a remote to change one, by git's
# own word for it; everything else is a read.
_WRITES = frozenset(("add", "commit", "merge", "checkout", "cherry-pick", "fetch", "reset", "rm", "mv", "init",
                     "branch", "push"))
# ...and of those, the ones with no business in the tree's index.
_NO_INDEX = frozenset(("fetch", "push", "tag", "branch"))


def _verb(args):
    """git's own word in `args`, past any leading -c KEY=VALUE."""
    a = list(args)
    while len(a) >= 2 and a[0] == "-c":
        a = a[2:]
    return a[0] if a else ""


def _writes(args):
    v = _verb(args)
    if v == "tag":
        return not ({"-l", "--list", "--points-at"} & set(args))
    return v in _WRITES


def _ran(tree, args, timeout=10, env=None):
    """One git about `tree` as subprocess leaves it (returncode, stdout,
    stderr), or None where none was run: through the guard where the server
    gave one, in the tree itself in a session's own process."""
    if GUARD is None:
        try:
            return subprocess.run(["git", "-C", str(tree), *args], capture_output=True, text=True, timeout=timeout,
                                  check=False, env={**os.environ, "GIT_OPTIONAL_LOCKS": "0", **(env or {})})
        except (OSError, subprocess.SubprocessError):
            return None
    if _verb(args) == "worktree":
        return None                       # the guard's own to make (worktree_make): never a checkout by the tree's rules
    if _writes(args):
        r = GUARD.run(tree, *args, env=env, timeout=timeout, index=_verb(args) not in _NO_INDEX)
        return subprocess.CompletedProcess(list(args), r["code"], r["out"], r["out"] if r["code"] else "")
    return GUARD.read_run(tree, *args, timeout=timeout, env=env)


def yes(project, *args, timeout=30):
    """Whether a git question answers yes (exit 0), asked once: a no is an
    answer, not a failure to try again."""
    r = _ran(root(project), args, timeout=timeout)
    return r is not None and r.returncode == 0


def _cfg(project, key, value=None, unset=False):
    """A key of the repository's own config read (its value or ""), set, or
    taken out: a file's words, where the server gave the guard."""
    tree = root(project)
    if GUARD is None:
        if unset:
            return _git(project, "config", "--unset", key) is not None
        if value is None:
            return (_git(project, "config", key) or "").strip()
        return _git(project, "config", key, value) is not None
    if unset:
        return GUARD.config_unset(tree, key)["code"] == 0
    if value is None:
        return (GUARD.config_get(tree, key) or "").strip()
    return GUARD.config_set(tree, key, value)["code"] == 0


# What git says when the answer is no whatever else is happening in the
# tree: there is no repository here, or the commit holds no such path. Taken
# for a failure and tried again, every version read of a space that keeps no
# VERSION file (most keep none) waited half a second, and one of a folder
# with no repository a second and a half, each time it was asked: a bug
# filed, a container's build stamped, the version shown.
# ...and a question asked quietly (-q, --quiet: is there such a ref, where
# does origin's HEAD point) that git answers with exit 1 and not a word: a
# space made here and never cloned has no origin/HEAD, and every plan of a
# release asked that again after the wait.
_GIT_NO = ("not a git repository", "does not exist in '", "exists on disk, but not in '")


def _git_said_no(r, args=()):
    if r is None:
        return False
    err = getattr(r, "stderr", "") or ""
    if not isinstance(err, str):
        return False
    if r.returncode == 1 and not err.strip() and ({"-q", "--quiet"} & set(args)):
        return True
    return any(w in err for w in _GIT_NO)


def _unborn(stamp):
    """Whether a repository's own files say its branch has no commit yet (a
    space just made): HEAD names a branch, that branch has no file, and no
    refs are packed. A branch that has a commit never reads so, whatever
    lands in the tree that moment, so a history read that fails there is
    the answer and not the kind to wait on and ask again: each one cost a
    new space half a second, eight of them a version read."""
    return bool(stamp) and stamp[0].lstrip().startswith(b"ref:") and stamp[1] == b"" and stamp[3] is None


def _git(project, *args, timeout=10, env=None):
    """One git command in the project, or None if it failed.

    None rather than an exception on purpose: every caller here is asking a
    question that has a reasonable "cannot tell" answer (no repo, no commits,
    no tags), and none of them should turn that into a stack trace.

    `env` is what a commit carries over the process's own: the account's
    git identity (users.git_env), so an operator's bump is theirs and not
    whatever the repository or the box happens to have configured.
    """
    tree = str(root(project))
    # A read about history, answered from what it said last while the
    # repository's own files say nothing moved (_git_kept).
    keep = env is None and args and args[0] in _HISTORY and not (args[0] == "tag" and not ({"-l", "--list", "--points-at"} & set(args)))
    stamp = _git_stamp(tree) if keep else None
    if stamp is not None:
        kept = _git_kept.get(tree)
        if kept and kept[0] == stamp and time.time() - kept[1] < GIT_KEPT_S and args in kept[2]:
            return kept[2][args]
    # GIT_OPTIONAL_LOCKS=0: a status here is a read, and the index lock it
    # would otherwise take can make a session's git in the same tree fail
    # with index.lock: File exists. A commit still takes the locks it
    # needs; only the optional one is skipped.
    out = None
    # A read about history that fails is tried once more: a push landing in
    # the tree that moment fails it, and once was said as no history at all.
    # Not where git's own words are a plain no (_GIT_NO), nor in a repository
    # with no commit yet (_unborn): that is the answer.
    for attempt in range(2 if keep else 1):
        r = _ran(tree, args, timeout=timeout, env=env)
        if r is not None and r.returncode == 0:
            out = r.stdout.strip()
            break
        if _git_said_no(r, args) or _unborn(stamp):
            break
        if attempt == 0 and keep:
            time.sleep(0.5)
    # ...and a failure is never kept as the answer, so the next ask asks again:
    # but for a repository with no commit yet, where it is the answer until
    # its files move (the first commit moves them); one git itself gave, not
    # a git that never ran or ran out of time.
    if stamp is not None and (out is not None or (_unborn(stamp) and r is not None and r.returncode)):
        kept = _git_kept.get(tree)
        if not kept or kept[0] != stamp or time.time() - kept[1] >= GIT_KEPT_S:
            kept = _git_kept[tree] = (stamp, time.time(), {})
        kept[2][args] = out
    return out


def _sub(project, comp):
    """The directory a version question is about: the root, or a component.

    Resolved and prefix-checked rather than joined: `comp` can arrive from a
    browser, and `../..` must not turn this into a reader of arbitrary VERSION
    files on the box.
    """
    base = root(project).resolve()
    if not comp:
        return base
    try:
        d = (root(project) / comp).resolve(strict=True)
    except OSError:
        return None
    if not str(d).startswith(str(base) + "/") or not d.is_dir():
        return None
    return d


def target(project, comp=""):
    """(MAJOR.MINOR.PATCH, error). Both None-able; error explains a refusal."""
    d = _sub(project, comp)
    if d is None:
        return None, f"no such component here: {comp}"
    p = d / VERSION_FILE
    try:
        raw = p.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        # Every failed read was "not adopted here yet", and the answer then
        # fell back to git describe: a space whose VERSION says
        # 0.5.5, got v0.5.4-13-g7766f70 from aerie version --file for a minute
        # and filed builds under it, and the next call was right again
        # (the share answered this read with an error the controller's git
        # did not meet). The committed VERSION is asked for next; only a
        # file that is in neither place is a project that has not opted in.
        raw = _committed(project, p)
        if raw is None:
            if isinstance(e, FileNotFoundError):
                return None, None              # simply not adopted here yet
            return None, f"{VERSION_FILE} could not be read: {e.strerror or e}"
    line = raw.strip().splitlines()[0].strip() if raw.strip() else ""
    if not TARGET_RE.match(line):
        return None, (f"{VERSION_FILE} should hold one line of "
                      f"MAJOR.MINOR.PATCH; it holds {line[:40]!r}")
    return line, None


def _committed(project, path):
    """The VERSION file as HEAD has it, or None: what target reads when the
    file on disk cannot be."""
    try:
        rel = path.resolve().relative_to(root(project).resolve())
    except (OSError, ValueError):
        return None
    return _git(project, "show", f"HEAD:{rel.as_posix()}")


def _relspec(project, where):
    """The pathspec git is asked about, from the RESOLVED directory.

    Never the caller's raw spelling: `--for ./extension`, a trailing slash, or
    a symlinked alias all resolve to the same directory but name different
    pathspecs, and rev-list against the raw string counts the wrong commits
    or none. The file being read and the history being counted have to be the
    same place.
    """
    try:
        return str(where.relative_to(root(project).resolve()))
    except (AttributeError, ValueError):
        return None


def no_history(project):
    """Why HEAD has no commit, in the one sentence that is true: the
    Artifacts view said "not a git repository, or no commits yet" beside a
    Git view showing the repository."""
    if _git(project, "rev-parse", "--git-dir") is not None:
        return "no commits yet: the version is counted from the first commit"
    return "not a git repository: Init on the Git view makes one"


# How many of the files that make a tree dirty are named.
DIRTY_NAMED = 6


def _held_word(line):
    """One line of git status --porcelain as words: what the file is, then
    its path."""
    code, _, path = line.strip().partition(" ")
    what = "not in git" if code == "??" else "deleted" if "D" in code else "added" if "A" in code else "changed"
    return f"{path.strip()} ({what})"


def _repo(project):
    """The repo-wide facts, gathered once. None where there is no repo.

    Everything here is identical for the project and every component (only the
    target and the ordinal are per-directory), so callers rendering several
    blocks pass this in rather than paying four subprocesses per block for the
    same four answers.
    """
    sha = _git(project, "rev-parse", "--short=7", "HEAD")
    if sha is None:
        return None
    held = [ln for ln in (_git(project, "status", "--porcelain") or "").splitlines() if ln.strip()]
    return {"sha": sha,
            "dirty": bool(held),
            # What makes it so, a few by name: a file nobody added counts as
            # much as an edit, and a tree called dirty with nothing to show
            # for it had to be searched.
            "dirty_files": [_held_word(ln) for ln in held[:DIRTY_NAMED]],
            "dirty_count": len(held),
            "describe": _git(project, "describe", "--tags", "--always", "--dirty"),
            # Every tag on HEAD, not describe --exact-match's single pick:
            # release detection has to ask "is THIS thing's tag here", and a
            # component's answer is a differently named tag than the root's.
            "tags": (_git(project, "tag", "--points-at", "HEAD") or "").splitlines()}


# A branch's line: the release it is working toward, said with
# `aerie version line X.Y.Z` (the branch's own git config) or read off a branch
# named for it, claude/0.7.0 or release/v0.6.2.
LINE_RE = re.compile(r"(?:^|/)v?(\d{1,4}\.\d{1,5}\.\d{1,6})$")
_VER = re.compile(r"\d{1,4}\.\d{1,5}\.\d{1,6}")


def branch_of(project):
    # A release's own tree of its commit is on no branch: the one the commit
    # was pushed on is what its line and its channel are read from.
    at = getattr(_judging, "tree", None)
    if at and at[0] == project:
        return at[2]
    b = (_git(project, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
    return "" if b in ("", "HEAD") else b


def line(project):
    """The release this branch is working toward, or "": its own setting,
    else its name's version (some work toward
    0.7.0, some toward 0.6.2, at once)."""
    b = branch_of(project)
    if not b:
        return ""
    said = _cfg(project, f"branch.{b}.bbline")
    if _VER.fullmatch(said):
        return said
    m = LINE_RE.search(b)
    return m[1] if m else ""


def line_of(project, branch):
    """The line another branch works toward, as line() reads this one's."""
    said = _cfg(project, f"branch.{branch}.bbline")
    if _VER.fullmatch(said):
        return said
    m = LINE_RE.search(branch)
    return m[1] if m else ""


def forward(project, source, env=None):
    """Merge a released patch line into this branch's later line:
    `source` is the patch line's branch (or its release tag). The merge
    keeps this line's VERSION, stitches the changelog (changelog.stitch:
    the patch's dated sections placed by version, its released entries not
    repeated in this line's Unreleased), and commits naming what it carried.
    A conflict anywhere else is left in the tree for a person, named."""
    here = line(project)
    if not here:
        return {"error": "this branch has no line: aerie version line X.Y.Z first"}
    src = (source or "").strip()
    if not src or src.startswith("-"):
        return {"error": "forward which branch? aerie version forward BRANCH"}
    if _git(project, "rev-parse", "--verify", "--quiet", src + "^{commit}") is None:
        return {"error": f"{src} is not a branch or tag here"}
    there = line_of(project, src) or (src.lstrip("vV") if _VER.fullmatch(src.lstrip("vV")) else "")
    if not there:
        return {"error": f"{src} has no line: say which with aerie version line on it, or forward its tag (v0.6.2)"}
    if vkey(there) >= vkey(here):
        return {"error": f"{src} works toward {there}, not before this branch's {here}: forward goes from an older line to a newer one"}
    if _git(project, "status", "--porcelain", "--untracked-files=no"):
        return {"error": "the tree has changes not committed: commit or stash them first"}
    carried = [x for x in (_git(project, "log", "--format=%h %s", f"HEAD..{src}", timeout=30) or "").splitlines() if x.strip()]
    if not carried:
        return {"ok": True, "carried": [], "said": f"nothing on {src} that this branch does not have"}
    cl = changelog.FILE if changelog is not None else "CHANGELOG.md"
    theirs = _git(project, "show", f"{src}:{cl}") or ""
    if changelog is not None and changelog.unreleased_text(theirs):
        return {"error": f"{src} has changelog entries not released yet: release {there} first, "
                         "so what it carries is dated under its own number"}
    ours = _git(project, "show", f"HEAD:{cl}")
    _git(project, "merge", "--no-ff", "--no-commit", src, timeout=120, env=env)
    if _git(project, "rev-parse", "--verify", "--quiet", "MERGE_HEAD") is None:
        return {"error": f"git would not start the merge of {src}"}
    tree = root(project)
    # This line's number, whatever the patch line's says.
    if _git(project, "cat-file", "-e", f"HEAD:{VERSION_FILE}") is not None:
        _git(project, "checkout", "HEAD", "--", VERSION_FILE)
    carried_titles, dropped = [], []
    if ours is not None and changelog is not None:
        text, carried_titles, dropped = changelog.stitch(ours, theirs)
        (tree / cl).write_text(text, encoding="utf-8")
        _git(project, "add", "--", cl)
    left = [f for f in (_git(project, "diff", "--name-only", "--diff-filter=U") or "").splitlines() if f.strip()]
    said = (f"carried {len(carried)} commit{'s' if len(carried) != 1 else ''} from {src} ({there}) into {here}"
            + (f"; the changelog gains {', '.join(carried_titles)}" if carried_titles else "")
            + (f"; {len(dropped)} Unreleased entr{'y' if len(dropped) == 1 else 'ies'} {there} already released taken out" if dropped else ""))
    if left:
        return {"ok": False, "carried": carried, "conflicts": left,
                "error": said + f". The merge is open with conflicts in {', '.join(left)}: resolve them, git add, then git commit"}
    msg = (f"The {there} line merged forward into {here} (aerie version forward)\n\n"
           + "\n".join(f"- {c}" for c in carried[:60]) + ("\n- ..." if len(carried) > 60 else ""))
    if _git(project, "commit", "-m", msg, timeout=60, env=env) is None:
        return {"error": said + ", but the commit failed: the merge is open, commit it by hand"}
    return {"ok": True, "carried": carried, "sections": carried_titles, "dropped": dropped, "said": said,
            "commit": _git(project, "rev-parse", "--short=7", "HEAD") or ""}


def backport(project, commit, env=None):
    """A commit from a later line carried back onto this patch line:
    cherry-picked, this line's VERSION kept, and the changelog
    entries the commit added put under this line's Unreleased in their own
    categories rather than merged as text (the two files differ by every
    release between them). A conflict anywhere else is left for a person."""
    here = line(project)
    if not here:
        return {"error": "this branch has no line: aerie version line X.Y.Z on the patch line first"}
    sha = _git(project, "rev-parse", "--verify", "--quiet", (commit or "").strip() + "^{commit}")
    if not commit or not sha:
        return {"error": f"{commit or 'which commit'}? aerie version backport COMMIT"}
    if _git(project, "merge-base", "--is-ancestor", sha, "HEAD") is not None:
        return {"error": f"{commit} is already on this branch"}
    if _git(project, "status", "--porcelain", "--untracked-files=no"):
        return {"error": "the tree has changes not committed: commit or stash them first"}
    cl = changelog.FILE if changelog is not None else "CHANGELOG.md"
    added = []
    if changelog is not None:
        def unrel(rev):
            secs = changelog.sections(_git(project, "show", f"{rev}:{cl}") or "")
            return [(e["text"], e["cat"]) for s in secs if s["title"] == "Unreleased" for e in s["entries"]]
        before = set(unrel(f"{sha}^"))
        added = [e for e in unrel(sha) if e not in before]
    _git(project, "cherry-pick", "--no-commit", sha, timeout=120, env=env)
    tree = root(project)
    for f in (VERSION_FILE, cl):
        if _git(project, "cat-file", "-e", f"HEAD:{f}") is not None:
            _git(project, "checkout", "HEAD", "--", f)
    short = _git(project, "rev-parse", "--short=7", sha) or sha[:7]
    for text, cat in added:
        changelog.add(tree, text, sha="", cat=cat)
    if added:
        _git(project, "add", "--", cl)
    left = [f for f in (_git(project, "diff", "--name-only", "--diff-filter=U") or "").splitlines() if f.strip()]
    said = (f"{short} carried back onto {here}"
            + (f", its {len(added)} changelog entr{'y' if len(added) == 1 else 'ies'} under Unreleased" if added else ""))
    if left:
        return {"ok": False, "conflicts": left,
                "error": said + f". Conflicts in {', '.join(left)}: resolve them, git add, then git commit"}
    if not _git(project, "diff", "--cached", "--name-only"):
        _git(project, "cherry-pick", "--abort")
        return {"error": f"{short} changes nothing on {here}: it is here already in another form"}
    msg = (_git(project, "log", "-1", "--format=%B", sha) or f"Backport {short}").rstrip()
    msg += f"\n\n(cherry picked from commit {sha}, aerie version backport)"
    if _git(project, "commit", "-m", msg, timeout=60, env=env) is None:
        return {"error": said + ", but the commit failed: commit it by hand"}
    return {"ok": True, "said": said, "entries": [t for t, _ in added],
            "commit": _git(project, "rev-parse", "--short=7", "HEAD") or ""}


def set_line(project, version):
    """Say which release this branch works toward; "" goes back to its name's."""
    b = branch_of(project)
    if not b:
        return {"error": "HEAD is not on a branch, so there is no line to set"}
    v = (version or "").strip().lstrip("vV")
    if v and not _VER.fullmatch(v):
        return {"error": f"{version!r} is not a version: a line is X.Y.Z, as 0.7.0"}
    if v:
        ok = _cfg(project, f"branch.{b}.bbline", v)
    else:
        _cfg(project, f"branch.{b}.bbline", unset=True)
        ok = True
    return {"ok": ok, "branch": b, "line": line(project)} if ok else {"error": "git would not keep it"}


def parts(project, comp="", repo=None):
    """Everything the renderings are built from, plus why any of it is missing."""
    tgt, err = target(project, comp)
    # A line newer than VERSION is what a dev build here heads for: after
    # 0.6.1 shipped, a 0.7.0 branch built as 0.6.1-dev.N, sorting before
    # the release it came after.
    if not comp and tgt and _VER.fullmatch(tgt):
        ln = line(project)
        if ln and vkey(ln) > vkey(tgt):
            tgt = ln
    repo = _repo(project) if repo is None else repo
    if repo is None:
        return {"target": tgt, "error": err or no_history(project),
                "ordinal": None, "sha": None, "tag": "", "dirty": False,
                "describe": None, "released": False, "pre": ""}
    where = _sub(project, comp)
    rel = _relspec(project, where) if comp else None
    # A component counts only the commits that touched it. Still monotonic,
    # because commits accumulate and do not un-happen, so versionCode and AMO
    # are as satisfied as before; but the extension stops appearing to change
    # every time the app beside it is edited.
    ordinal = None
    if not comp or rel:
        ordinal = _git(project, "rev-list", "--count", "HEAD",
                       *(["--", rel] if rel else []))
    # Released means a tag for THIS thing is on HEAD. The root's is vX.Y.Z;
    # a component's is <dir>-vX.Y.Z, because the repo-wide tag says nothing
    # about the component: a project release that happens to share the
    # extension's number must not stamp a mid-cycle extension build as its
    # release.
    if tgt is None:
        tag = ""
    elif comp:
        want = f"{comp}-v{tgt}"
        tag = want if want in repo["tags"] else ""
    else:
        tag = next((t for t in repo["tags"]
                    if t.removeprefix("v") == tgt), "")
    return {"target": tgt, "error": err,
            "ordinal": int(ordinal) if (ordinal or "").isdigit() else None,
            "sha": repo["sha"], "tag": tag, "dirty": repo["dirty"],
            "dirty_files": repo.get("dirty_files") or [], "dirty_count": repo.get("dirty_count") or 0,
            "describe": repo["describe"], "released": bool(tag),
            "pre": "" if tag else pre_on_head(repo["tags"], tgt, comp)}


# A pre-release's tag as HEAD carries it: vX.Y.Z-LABEL.N, a component's with
# its directory in front.
_PRE_TAG = re.compile(r"v(\d{1,4}\.\d{1,5}\.\d{1,6})-([a-z][a-z0-9]{0,15})\.(\d{1,9})")


def pre_on_head(tags, tgt, comp=""):
    """The pre-release HEAD is tagged as, X.Y.Z-LABEL.N, or "".

    A build of the tag reports the number the tag says: the image's
    workflow stamped the tag's own words while this said X.Y.Z-dev.N+sha of
    the same commit, and a release candidate's tag read here as a dev build.
    Where HEAD carries several, the one this build was
    started for (AERIE_VERSION_TAG, which a tag's workflow sets) is taken, then
    one of this tree's own version, the newest, a named one before a dev
    build's.
    """
    front = f"{comp}-" if comp else ""
    found = []
    for t in tags or []:
        m = _PRE_TAG.fullmatch(t[len(front):]) if t.startswith(front) else None
        if m:
            ver, label, n = m.group(1), m.group(2), int(m.group(3))
            found.append((t == os.environ.get("AERIE_VERSION_TAG", ""), ver == tgt, vkey(ver), label != "dev", n,
                          f"{ver}-{label}.{n}"))
    return max(found)[-1] if found else ""


def _pre_pep440(pre, dirty):
    """A pre-release's tag in Python's form: rc is its own word there, and
    every other name is a development release, the name kept as the local
    part where it is not dev."""
    ver, rest = pre.split("-", 1)
    label, n = rest.rsplit(".", 1)
    local = [x for x in ("" if label in ("dev", "rc") else label, "dirty" if dirty else "") if x]
    return ver + (f"rc{n}" if label == "rc" else f".dev{n}") + ("+" + ".".join(local) if local else "")


def render(project, comp="", repo=None):
    """Every form of this project's version, and the parts they came from.

    A form that cannot honestly be produced is None rather than a guess. The
    caller says so; inventing a manifest version for a project with no VERSION
    file would put a wrong number in a shipped artifact, which is the one
    outcome worth more than a missing field.
    """
    p = dict(parts(project, comp, repo=repo))
    p["component"] = comp
    tgt, ordinal, sha = p["target"], p["ordinal"], p["sha"]
    forms = {"semver": None, "code": None, "quad": None, "msi": None,
             "pep440": None, "file": None}
    # The ordinal is the one form that needs no VERSION file: it is pure git,
    # and it is the one Android cannot ship without.
    if ordinal is not None:
        forms["code"] = str(ordinal)
    if tgt and ordinal is not None and sha:
        if p["released"]:
            # On the tag itself: the target IS the version, in every form.
            # On a release the ordinal drops out of every form. MSI's
            # three fields are exactly major.minor.patch, so the target is
            # already the right string; the quad pads the unused fourth.
            # A dirty tree on the tag is NOT the release, and the two forms
            # that can say so do. The digit-only forms cannot carry a mark;
            # anything built from them here is mislabeled, which the summary's
            # dirty flag is the only warning for.
            mark = "dirty" if p["dirty"] else ""
            # The ordinal stays in the two forms Windows compares, as it does
            # for a dev build: 1.2.3 read as MSI 1.2.3 ranked BELOW the
            # 1.2.390 of the dev build before it, and the upgrade did not
            # fire.
            a3, b3, _c3 = tgt.split(".")
            forms.update(semver=tgt + (f"+{mark}" if mark else ""),
                         pep440=tgt + (f"+{mark}" if mark else ""),
                         file=tgt + (f"-{mark}" if mark else ""),
                         msi=f"{a3}.{b3}.{ordinal}", quad=f"{tgt}.{ordinal}")
        elif p.get("pre"):
            # On a pre-release's tag: what the tag says, in the forms that
            # can say it; the forms Windows compares are a dev build's, by
            # the ordinal. A dirty tree on the tag is not that build, and
            # says so as a release's does.
            pre = p["pre"]
            a3, b3, _c3 = pre.split("-", 1)[0].split(".")
            forms.update(semver=pre + ("+dirty" if p["dirty"] else ""),
                         pep440=_pre_pep440(pre, p["dirty"]),
                         file=pre + ("-dirty" if p["dirty"] else ""),
                         msi=f"{a3}.{b3}.{ordinal}", quad=f"{pre.split('-', 1)[0]}.{ordinal}")
        else:
            mark = ".dirty" if p["dirty"] else ""
            a3, b3, _c3 = tgt.split(".")
            forms["semver"] = f"{tgt}-dev.{ordinal}+{sha}{mark}"
            # Four dot-separated numbers, and one string that happens to be
            # correct in two unrelated ecosystems. Firefox: safely inside both
            # the toolkit version format and AMO's stricter one, which rejects
            # the semver form outright. If this is ever submitted to AMO
            # rather than self-distributed, run it past their validator first.
            # Windows: exactly the shape a VERSIONINFO resource wants, four
            # integers for FileVersion/ProductVersion, and the same four a
            # .NET assembly version takes.
            forms["quad"] = f"{tgt}.{ordinal}"
            # MSI is the exception that earns its own form. Windows Installer
            # IGNORES the fourth field when deciding whether a package is an
            # upgrade, so two builds differing only in the ordinal are the
            # same version to it and the upgrade silently does not fire. Three
            # fields, with the ordinal promoted into the one that is read.
            forms["msi"] = f"{a3}.{b3}.{ordinal}"
            forms["pep440"] = f"{tgt}.dev{ordinal}+{sha}{mark}"
            # No '+' and no build metadata: this ends up in filenames and in
            # URLs, where '+' is a space to something eventually. The dirty
            # mark stays, because an artifact built from uncommitted work must
            # not wear the name of a build the sha can reproduce.
            forms["file"] = f"{tgt}-dev.{ordinal}-{sha}" + ("-dirty" if p["dirty"] else "")
    elif p["describe"]:
        # No VERSION file. Say what git says, in the one field that can hold
        # an arbitrary string, and leave the format-constrained ones empty.
        forms["semver"] = forms["file"] = p["describe"]
    # Every field of the Windows forms is a 16-bit integer, and MSI's first
    # two are 8-bit. The target is hand-written and small; the ordinal is the
    # one that grows on its own, so it is the one worth watching. Reported
    # rather than clamped: a silently truncated version number is how two
    # different builds end up claiming to be the same one.
    if ordinal is not None and ordinal > 65535:
        p["warn"] = (f"the ordinal is {ordinal}, past the 65535 a Windows "
                     "version field holds, so --quad and --msi are unsafe here")
    p["forms"] = forms
    return p


# --------------------------------------------------------------------------
# Who may move it

def load():
    d = statefile.read_json(FILE)            # read once while the same file
    if isinstance(d, dict) and isinstance(d.get("projects"), dict):
        return d
    return {"projects": {}}


def policy(project):
    p = load()["projects"].get(project) or {}
    v = p.get("policy")
    return v if v in POLICIES else "locked"


def set_policy(project, value):
    """The operator's call only: there is no CLI verb that reaches this."""
    if value not in POLICIES:
        return {"error": f"policy must be one of {', '.join(POLICIES)}"}
    with _lock:
        d = load()
        d["projects"].setdefault(project, {})["policy"] = value
        write_json(FILE, d)
    return {"ok": True, "policy": value}


def allows(pol):
    """Which parts a policy delegates, for display; may() is the gate."""
    return _ALLOWS.get(pol, ())


def may(project, part, by=agents.SESSION_WORD):
    """Whether `by` may move `part` here: the reason, or None if allowed."""
    if part not in PARTS:
        return f"part must be one of {', '.join(PARTS)}"
    if by == "operator":
        return None
    pol = policy(project)
    if part in _ALLOWS[pol]:
        return None
    if pol == "locked":
        return (f"{project}'s version is locked to the operator. They can "
                f"change that on the space's Artifacts view.")
    if pol == "start":
        return (f"{project}'s policy is 'start': a session may give it its first "
                f"version and no more. Moving it is the operator's, on the "
                f"space's Artifacts view.")
    return (f"{project}'s policy is '{pol}', so a session may move "
            f"{' or '.join(_ALLOWS[pol]) or 'nothing'} but not {part}.")


def _ships_from(project):
    """The remote branch a build of this project actually comes from, or "".

    `origin/HEAD` when the remote published one, else origin/main, else
    origin/master. REMOTE rather than local, and that is the whole point: the
    question is which commit an image is built from, and the answer is
    whatever the remote's default branch points at, not whatever this
    checkout happens to be standing on.
    """
    ref = _git(project, "symbolic-ref", "--short", "-q",
               "refs/remotes/origin/HEAD")
    if ref:
        return ref
    for cand in ("origin/main", "origin/master"):
        if _git(project, "rev-parse", "--verify", "--quiet",
                f"refs/remotes/{cand}") is not None:
            return cand
    return ""


def _branch_facts(project):
    """Where this checkout stands against the branch builds come from, or
    None when the remote names none: that branch (`_ships_from`, as this
    checkout last fetched it), the branch HEAD is on ("" when detached), and
    whether HEAD is already in the one builds come from."""
    ships = _ships_from(project)
    if not ships:
        return None
    return {"ships": ships, "base": ships.split("/", 1)[-1],
            "branch": branch_of(project),
            "in_base": _git(project, "merge-base", "--is-ancestor",
                            "HEAD", ships) is not None}


def lands(project, comp="", facts=None):
    """Where this block's number lives against the branch builds come from,
    in the words the version row and `aerie version` both print.

    A bump commits on whatever branch the checkout is on and never pushes,
    and that stays: a bump can belong in a release branch's pull request.
    What was missing is saying so. A project released from main was bumped
    to 0.8.0 on a branch already merged into main, unpushed, while the tab
    showed 0.8.0 and main still read 0.7.0, so its release found nothing
    new to tag. Release refuses the same situation; the bump only
    has to say it.

    `now` is said whenever the number here and the one builds come from
    differ, `staged` beside a staged bump when Save would commit off that
    branch, and each `bad` when it is the reported case in the making: a
    number on no remote, or a bump headed for a branch already merged or
    for no branch at all. The remote is as last fetched: the tab reads it
    on every open, and a fetch there would make every open wait on it.
    """
    f = _branch_facts(project) if facts is None else facts
    where = _sub(project, comp)
    if not f or where is None:
        return {}
    tgt, _ = target(project, comp)
    rel = str((where / VERSION_FILE).relative_to(root(project).resolve()))
    base, ships, branch = f["base"], f["ships"], f["branch"]
    on_base = branch == base
    out = {"now": "", "bad": False, "staged": "", "staged_bad": False}
    if not on_base:
        if not branch:
            out.update(staged="Save commits it on no branch: this checkout is detached.",
                       staged_bad=True)
        elif f["in_base"]:
            out.update(staged=(f"Save commits it on {branch}, which is already in "
                               f"{base}, where builds come from, so it reaches "
                               f"them only through another merge. To bump {base} "
                               f"itself, switch to {base} on the Git view and "
                               f"pull first."),
                       staged_bad=True)
        else:
            out["staged"] = (f"Save commits it on {branch}. Builds come from "
                             f"{base}, which gets it when {branch} is merged.")
    theirs = _git(project, "show", f"{ships}:{rel}")
    theirs = theirs.strip() if theirs is not None else None
    if not tgt or theirs == tgt:
        return out
    # The commit that set the number here: whether it is in the branch
    # builds come from, and whether any remote has it at all.
    vsha = _git(project, "log", "-1", "--format=%H", "--", rel) or ""
    first, stranded = "", False
    if vsha and _git(project, "merge-base", "--is-ancestor", vsha, ships) is None:
        pushed = bool(_git(project, "for-each-ref", "--count=1",
                           "--contains", vsha, "refs/remotes"))
        spot = "here" if on_base else (f"on {branch}" if branch else "on a detached checkout")
        # The reported case once saved: the commit that set the number sits
        # on work the branch builds come from already has, so nothing that
        # merges this branch is still to come.
        stranded = not on_base and _git(project, "merge-base", "--is-ancestor",
                                        f"{vsha}^", ships) is not None
        first = (f"{tgt} is committed {spot}"
                 + (f", on top of work {base} already has" if stranded else "")
                 + ("." if pushed else (", and not pushed." if stranded else " and not pushed.")))
        # Red only for that case unpushed: a number nobody else has, on a
        # branch nothing will merge again. A bump not pushed yet on main, or
        # on a branch with its own work to merge, is a warning.
        out["bad"] = stranded and not pushed
    elif not on_base:
        first = f"This checkout is on {branch}." if branch else "This checkout is on no branch."
    second = ((f"Builds come from {base}, which reads {theirs} as last fetched" if theirs
               else f"Builds come from {base}, which has no {VERSION_FILE} as last fetched")
              + (", so it reaches them only through another merge." if stranded else "."))
    out["now"] = f"{first} {second}".strip()
    return out


def current_tag(project, comp=""):
    """The tag of the version this tree is on, once it is released: (tag,
    "") or ("", why). What aerie version release --edit edits unless it names
    another."""
    tgt, err = target(project, comp)
    if err:
        return "", err
    if tgt is None:
        return "", "there is no version here yet"
    name = f"{comp}-v{tgt}" if comp else f"v{tgt}"
    if _git(project, "rev-parse", "--verify", "--quiet", f"refs/tags/{name}") is None:
        return "", f"{name} is not released yet: aerie version release makes it, or --tag names an older one"
    return name, ""


def channel_of(project, dev=False, stable=False):
    """(dev, words): whether a session's release is the dev build's, and
    the channel it lands on said for the person. Asked for
    neither, a release from a branch other than the one builds ship from
    is a dev pre-release: a stable one from claude/0.9.0 had to be pulled.
    --stable asks for a stable one, which is cut only
    from a commit on the branch builds ship from (_not_from_here)."""
    f = _branch_facts(project) if not (dev or stable) else None
    if f and f["branch"] and f["branch"] != f["base"]:
        dev = True
    return dev, ("a dev pre-release: its build makes its release once everything it carries is built and has passed, and publishes it once every file is on it; the dev channel takes it and Latest stays where it is" if dev
                 else "a stable release: it becomes Latest, and every install on the stable channel is offered it")


# A pre-release's name: dev, rc, beta, nightly, anything a tag can
# carry after the version. Every name is numbered by the commit's ordinal, as
# every dev build is stamped: one clock for every name, so an install
# on the dev channel tells which pre-release is newer whatever each is called,
# and a build of the tag reports the number the tag says.
_LABEL = re.compile(r"^[a-z][a-z0-9]{0,15}$")


def pre_label(dev=False, pre=""):
    """(label, error): the pre-release's name, "" for a stable release."""
    pre = (pre or "").strip().lower()
    if pre and not _LABEL.match(pre):
        return "", f"a pre-release's name is a word of letters and digits starting with a letter, not {pre!r}"
    return (pre or ("dev" if dev else "")), ""


def _owes_section(project, comp=""):
    """Whether a release now writes the changelog's section first: there is
    a CHANGELOG.md with lines under Unreleased."""
    where = _sub(project, comp)
    return bool(changelog is not None and where is not None and changelog.unreleased(where))


def _untagged_pre(project, comp=""):
    """The version the changelog's newest section is closed under, where it
    is a pre-release's and no tag here carries it, or "": a release that was
    withdrawn (its tag is taken back with it), or a section a rehearsal
    wrote under a number the work after it moved. Its lines are nobody's
    release yet."""
    where = _sub(project, comp)
    if changelog is None or where is None:
        return ""
    secs = [x for x in changelog.sections(changelog.read(where) or "") if x["title"] != "Unreleased"]
    m = re.match(r"([0-9][^\s:]*)", secs[0]["title"]) if secs else None
    newest = m.group(1) if m else ""
    if not newest or not changelog.is_pre(newest):
        return ""
    prefix = f"{comp}-v" if comp else "v"
    if _git(project, "rev-parse", "--verify", "--quiet", f"refs/tags/{prefix}{newest}") is not None:
        return ""
    return newest


def _stale_section(project, comp, tgt, label):
    """The pre-release section a pre-release cut from this commit folds back
    into Unreleased first, or "": the newest section where no tag carries
    it (_untagged_pre) and it is not this very commit's own, which a
    rehearsal wrote for the tag about to be made. Left closed, the next
    release, cut under another number, published notes that left out
    everything the withdrawn one held."""
    stale = _untagged_pre(project, comp)
    if not stale:
        return ""
    here, _ = _pre_tgt(project, comp, tgt, label)
    return "" if stale == here else stale


def _pre_tgt(project, comp, tgt, label, ahead=0):
    """`tgt` with its pre-release part: X.Y.Z-LABEL.N, N the ordinal of the
    commit the tag will be on (`ahead` commits from HEAD). (tgt, error)."""
    pp = parts(project, comp) or {}
    if not pp.get("ordinal"):
        return None, "a pre-release needs the commit's ordinal, which this tree has no history for"
    return f"{pp.get('target') or tgt}-{label}.{pp['ordinal'] + ahead}", ""


def _owes_stable_section(project, comp, tgt):
    """Whether a stable release of `tgt` writes its changelog section first:
    there is none for it yet, and Unreleased or a pre-release section since
    the last stable one has lines (a version moved by hand, or by set_line,
    and never bumped)."""
    where = _sub(project, comp)
    if changelog is None or where is None:
        return False
    text = changelog.read(where)
    if not text or any(changelog.is_stable(sec["title"]) and sec["title"].split(":")[0].split()[0] == tgt
                       for sec in changelog.sections(text)):
        return False
    return bool(changelog.unreleased(where) or changelog.since_stable(text))


def _stable_keep(project, comp=""):
    """keep(entry) for a stable release's gathering: a Fixed line stays unless
    the bug it is about was not in the last stable release (releasegaps)."""
    if bugs is None:
        return None
    try:
        import releasegaps  # noqa: PLC0415
        releasegaps.configure(version_mod=sys.modules[__name__], bugs_mod=bugs, changelog_mod=changelog)
        return releasegaps.stable_keep(project, comp)
    except Exception as e:  # noqa: BLE001
        print(f"dashboard: version: no stable keep for {project}: {type(e).__name__}: {e}", file=sys.stderr)
        return None


def _section_commit(project, comp, title, env=None, keep=None):
    """The changelog's section for the release `title`, written and committed
    on its own before the tag: a pre-release's from Unreleased, a
    stable one's gathering every pre-release since the last stable. Returns
    an error sentence, or ""."""
    where = _sub(project, comp)
    rel = str((where / changelog.FILE).relative_to(root(project).resolve()))
    staged = (_git(project, "diff", "--cached", "--name-only") or "").splitlines()
    if staged:
        return (f"{', '.join(staged[:4])} {'is' if len(staged) == 1 else 'are'} staged for another commit, and the "
                f"changelog's commit for {title} would carry {'it' if len(staged) == 1 else 'them'}: commit or unstage first")
    hist = []

    def cite(text, have=()):
        # The history read once for every entry the section dates.
        if not hist:
            hist.append(_changelog_added(project, rel) or [])
        return _cite(project, rel, text, have, hist[0])

    if not changelog.roll(where, title, time.strftime("%Y-%m-%d"), resolve=cite, keep=keep):
        return ""
    if _git(project, "add", "--", rel) is None:
        return f"{rel} has its section for {title} but could not be staged; commit it by hand"
    msg = f"The changelog's section for {title}: what it carries"
    if _git(project, "commit", "-m", msg, "--", rel, timeout=30, env=env) is None:
        return f"{rel} has its section for {title} but committing failed; commit it by hand"
    return ""


# Whether what the changelog owes stops a release or goes out with it said:
# the repository's Releases setting, "refuse" or "warn", handed over
# by whoever configures this module (the server, the verbs); refuse unless.
release_gate = None


def _gaps_check(project, comp=""):
    """(why the release is refused, what it owes and goes out with anyway):
    at most one of them is said."""
    why = _gaps_refusal(project, comp)
    if not why:
        return "", ""
    try:
        mode = release_gate(project) if release_gate else "refuse"
    except Exception:  # noqa: BLE001  (a setting that cannot be read refuses, as the default does)
        mode = "refuse"
    if mode == "warn":
        return "", f"Released with lines still owed (this repository's Releases setting warns): {why}"
    return why, ""


def _gaps_refusal(project, comp=""):
    """Why a release is refused while the changelog owes a Fixed line, or ""."""
    if bugs is None or changelog is None:
        return ""
    try:
        import releasegaps  # noqa: PLC0415  (beside this file)
        releasegaps.configure(version_mod=sys.modules[__name__], bugs_mod=bugs, changelog_mod=changelog)
        return (releasegaps.refusal(releasegaps.gaps(project, comp))
                or ("" if comp else releasegaps.unaccounted_refusal(releasegaps.unaccounted(project))))
    except Exception as e:  # noqa: BLE001  (the check must not stop a release by crashing)
        print(f"dashboard: version: the changelog check failed for {project}: {type(e).__name__}: {e}", file=sys.stderr)
        return ""


# A release is of a commit, and of the one that is pushed.
#
# The tag was judged by the controller's copy of the tree: its VERSION and
# changelog as files, its `git status`. That copy is where a node's sync
# lands, so it carried files a session keeps out of git, and once a mode bit
# the share had changed, and every tag was refused for 'uncommitted changes'
# the session's own status never showed; a real change there, in a
# file nobody had committed, would as easily have been read into a release
# it was not part of. So nothing of that directory's files is read: the
# commit is the branch's head as origin has it, which must be the commit
# this tree is on, and what a release reads (the version, the changelog,
# the snapshot) it reads from a tree of that commit made for the purpose
# and thrown away.

def _short(sha):
    return (sha or "")[:7]


def _judged(project, env=None, remote=True):
    """(commit, branch, error): the commit a release tags. Where the space
    pushes to an origin, the head of this branch there, which must be the
    commit this tree is on: commits not pushed, or a remote that has moved
    on, are said with what puts it right. A tree on no branch, or on one
    origin does not have, releases the branch on origin whose head its
    commit is. With no origin (or `remote` false: nothing will be pushed),
    this tree's own commit."""
    sha = _git(project, "rev-parse", "HEAD")
    if not sha:
        return "", "", no_history(project)
    branch = branch_of(project)
    if not remote or _git(project, "remote", "get-url", "origin") is None:
        return sha, branch, ""
    r = _ran(root(project), [*_creds_c(project), "ls-remote", "--heads", "origin"], timeout=60, env=env)
    if r is None:
        said, failed = "git could not be run here", True
    else:
        said = "" if r.returncode == 0 else (r.stderr or r.stdout or "").strip()
        failed = r.returncode != 0
    if failed:
        # Never a credential: a URL with one in it is cut to its host.
        said = re.sub(r"(https?://)[^@/\s]*@", r"\1", said)[-300:]
        return "", "", ("origin did not say where its branches are" + (f" ({said})" if said else "")
                        + ": a release tags the commit that is pushed, so nothing is tagged")
    heads = {}
    for ln in r.stdout.splitlines():
        got = ln.split()
        if len(got) == 2 and got[1].startswith("refs/heads/"):
            heads[got[1][len("refs/heads/"):]] = got[0]
    there = heads.get(branch) if branch else None
    if there == sha:
        return sha, branch, ""
    if there is None:
        # Not this branch's, then: the default branch's head, or any other's.
        base = (_ships_from(project) or "").split("/", 1)[-1]
        same = sorted((n for n, h in heads.items() if h == sha), key=lambda n: (n != base, n))
        if same:
            return sha, same[0], ""
        if not branch:
            return "", "", ("this tree is on no branch, and its commit heads no branch on origin: a release tags "
                            "the head of a pushed branch, so check one out and push it, then release")
        return "", "", f"{branch} is not on origin: push it, then release, so the tag marks a commit the remote has"
    # Which is ahead of which: origin's commit is fetched first where this
    # tree has never heard of it, so "moved past" is not said as "apart".
    if _git(project, "cat-file", "-e", f"{there}^{{commit}}") is None:
        _ran(root(project), [*_creds_c(project), "fetch", "--quiet", "origin", branch], timeout=120, env=env)
    if _git(project, "merge-base", "--is-ancestor", there, sha) is not None:
        n = int(_git(project, "rev-list", "--count", f"{there}..{sha}") or 0)
        return "", "", (f"{n} commit{'s' if n != 1 else ''} here {'are' if n != 1 else 'is'} not pushed to origin's {branch}: "
                        "push, then release, since the tag marks what is pushed")
    if _git(project, "merge-base", "--is-ancestor", sha, there) is not None:
        return "", "", f"origin's {branch} has moved past this tree: pull, then release"
    return "", "", (f"origin's {branch} and this tree have each moved, and neither holds the other: pull or push "
                    "until they are one commit, then release")


class _NoTree(Exception):
    """A tree of the release's commit could not be made."""


@contextlib.contextmanager
def _commit_tree(project, sha, branch):
    """A tree of the commit `sha`, in a folder of its own, which every
    question this thread asks about `project` is answered from until it
    ends: a worktree of the space's repository, detached at the commit,
    removed afterwards. Its files are the commit's and nothing else's."""
    main = WORKSPACE / project
    d = Path(tempfile.mkdtemp(prefix="aerie-release-"))
    tree = d / "tree"
    try:
        if GUARD is not None:
            # The guard's own way: the repository is told of the worktree
            # with nothing checked out, and its files are written through
            # the controller's git dir, so no filter or hook the space's
            # repository names is run to make it.
            made = GUARD.worktree_make(main, tree, sha)
            if made["code"] != 0:
                raise _NoTree((made["out"] or "git made no worktree").strip()[-300:])
        else:
            r = _ran(main, ["-c", "core.hooksPath=/dev/null", "worktree", "add", "--detach", "--force", str(tree), sha], timeout=600)
            if r is None:
                raise _NoTree("git could not be run in this space's repository")
            if r.returncode != 0:
                raise _NoTree((r.stderr or r.stdout or "git made no worktree").strip()[-300:])
        _judging.tree = (project, tree, branch)
        yield tree
    finally:
        _judging.tree = None
        if GUARD is not None:
            shutil.rmtree(d, ignore_errors=True)
            GUARD.worktree_prune(main)
        else:
            _ran(main, ["worktree", "remove", "--force", str(tree)], timeout=120)
            shutil.rmtree(d, ignore_errors=True)
            _ran(main, ["worktree", "prune"], timeout=60)


def _of_the_commit(fn, project, env, remote, *a, **k):
    """`fn` run in a tree of the commit a release tags, or the refusal."""
    sha, branch, why = _judged(project, env, remote)
    if why:
        return {"error": why}
    try:
        with _commit_tree(project, sha, branch):
            return fn(project, *a, **k)
    except _NoTree as e:
        print(f"[dashboard] release: a tree of {_short(sha)} could not be made: {e}", flush=True)
        return {"error": "a tree of the pushed commit could not be made to read the release from, so nothing is tagged"}


def _not_from_here(project, name, label):
    """Why a release that is not a dev build may not be cut from this
    commit, or "": a stable release or a named
    pre-release is cut from a commit that is on the branch builds come from;
    a dev build is tagged where it was built. A space whose remote names no
    such branch is not held to it."""
    if label == "dev":
        return ""
    ships = _ships_from(project)
    if not ships or _git(project, "merge-base", "--is-ancestor", "HEAD", ships) is not None:
        return ""
    base = ships.split("/", 1)[-1]
    kind = f"a {label} pre-release" if label else "a stable release"
    return (f"{name} is {kind}, which is cut from {base}, and this commit is not on {base}: merge the branch into "
            f"{base} and release there, or cut a dev build from here")


def release_plan(project, comp="", dev=False, stable=False, pre="", env=None, may_push=True):
    """What a release here would tag, without doing it: {tag, sha, target}
    or {error}, from the same refusals release makes first. A session's
    ask is made from this (aerie version release), so the person asked
    reads which tag on which commit, and a release that could not happen is
    refused before anybody is asked. With `dev` the tag is the dev build's,
    as release names it; planned as the plain one, a dev release
    was refused because the last release's tag already existed. Judged by
    the pushed commit, as the release is (_judged)."""
    if (dev or pre) and stable:
        return {"error": "a release is a pre-release or --stable, not both"}
    label, err = pre_label(dev, pre)
    if err:
        return {"error": err}
    return _of_the_commit(_plan_in_tree, project, env, may_push, comp, dev, stable, label)


def _plan_in_tree(project, comp, dev, stable, label):
    dev, channel = channel_of(project, bool(label), stable)
    label = label or ("dev" if dev else "")
    tgt, err = target(project, comp)
    if err:
        return {"error": err}
    if tgt is None:
        thing = f"{project}/{comp}" if comp else project
        return {"error": f"{thing} has no version to release yet; give it one first"}
    if _sub(project, comp) is None:
        return {"error": f"no such component here: {comp}"}
    sha = _git(project, "rev-parse", "--short=7", "HEAD")
    if sha is None:
        return {"error": no_history(project)}
    # A pre-release writes its changelog section in a commit of its own
    # first, so its tag is on the commit after this one: for what is under
    # Unreleased, or for a withdrawn release's section folded back into it.
    ahead = 1 if dev and (_owes_section(project, comp) or _stale_section(project, comp, tgt, label)) else 0
    base = tgt
    if dev:
        # The dev build's own number, as its stamp reads it: the branch's
        # line where that is newer than VERSION, so a 0.9.0 branch
        # after 0.8.2 shipped tags v0.9.0-dev.N, never v0.8.2-dev.N.
        tgt, err = _pre_tgt(project, comp, tgt, label, ahead)
        if err:
            return {"error": err}
    name = f"{comp}-v{tgt}" if comp else f"v{tgt}"
    if _git(project, "rev-parse", "--verify", "--quiet", f"refs/tags/{name}") is not None:
        # Tagged here and pushed by hand after the release's push failed:
        # what is left is its page on the forge.
        on = _git(project, "rev-list", "-n", "1", "--abbrev-commit", name) or ""
        if on and (sha.startswith(on) or on.startswith(sha)):
            return {"tag": name, "sha": sha, "target": tgt, "finish": True, "dev": dev, "pre": label, "channel": channel}
        return {"error": f"{name} already exists: bump to the next number first"}
    if why := _not_from_here(project, name, label):
        return {"error": why}
    if why := _gaps_check(project, comp)[0]:
        return {"error": why}
    # Every kind ships an install, and a fresh install's floor is the one it carries.
    if why := floor_behind(project, comp):
        return {"error": why}
    # A dev build is a release an install upgrades from as much as any
    # (6054 and 6094 shipped at state 29 while the newest snapshot the
    # upgrade suite started from was 27), so it needs its snapshot at this
    # tree's state too, as release has it: its version's, the one its
    # stable release keeps.
    if why := no_upgrade_snapshot(project, comp, base):
        return {"error": why}
    # ...and every pack it carries proven as it stands, or named as not.
    if why := unproven_carried(project, comp):
        return {"error": why}
    # ...and what the git host owes the tag's workflows, which release
    # meets last: asked here, a rehearsal and a person's Allow are never
    # spent on a release the host would refuse.
    if why := host_owed(project, comp):
        return {"error": why}
    return {"tag": name, "sha": sha, "target": tgt, "dev": dev, "pre": label, "channel": channel,
            **({"section": True} if ahead or (not dev and _owes_stable_section(project, comp, tgt)) else {})}


def release_rule(project, rule):
    """The path this repository names for the release rule `rule` in its
    .aerie/release.json, or "": a rule is held only where the repository
    asks for it (repofiles.RULES), never for a folder's name alone."""
    return repofiles.release_rules(root(project)).get(rule, "")


# A tree that keeps a /config snapshot per release (the rule
# upgrade_snapshots, naming the folder they are under) releases only a
# version it has one for: the upgrade suite starts every later build on
# each release's snapshot, and a release without one is an install nothing
# proves the next build can read.
def no_upgrade_snapshot(project, comp, tgt):
    """Why `tgt` may not be released for want of its snapshot, or ""."""
    if comp:
        return ""
    UPGRADE_SNAPSHOTS = release_rule(project, "upgrade_snapshots")
    d = root(project) / UPGRADE_SNAPSHOTS
    if not UPGRADE_SNAPSHOTS or not d.is_dir():
        return ""
    mf = d / str(tgt) / "manifest.json"
    if not mf.is_file():
        return (f"{tgt} has no /config snapshot in {UPGRADE_SNAPSHOTS}/{tgt}/: run tools/upgrade-snapshot.py, "
                f"commit what it writes, then release")
    # ...and one taken at this release's own state: a snapshot from weeks
    # before the release, at an older state, satisfied this while the
    # release shipped migrations it had never been taken with (the audit of
    # 13 Nov: 0.9.0's was at state 19 with the tree at 21).
    try:
        had = json.loads(mf.read_text()).get("state")
    except (OSError, ValueError):
        had = None
    now = max((int(p.name[:4]) for p in (root(project) / "scripts" / "dashboard" / "statemigrations").glob("[0-9][0-9][0-9][0-9]_*.py")),
              default=None)
    if isinstance(had, int) and now is not None and had < now:
        return (f"{tgt}'s /config snapshot in {UPGRADE_SNAPSHOTS}/{tgt}/ was taken at state {had} and this tree is at "
                f"{now}: run tools/upgrade-snapshot.py again (it keeps the older one beside the new), commit, then release")
    return ""


# A tree that carries packs with their proofs (the rule proofs, naming the
# folder a walk's results are kept in) releases only when each carried pack
# is proven as its folder stands, or is named there as one nobody has
# proven, which an install then does not offer: a
# manifest edited after its walk went out unwalked otherwise.
def unproven_carried(project, comp):
    """Why this tree may not be released for a carried pack nobody has
    proven, or ""."""
    if comp:
        return ""
    PROOFS = release_rule(project, "proofs")
    d = root(project) / PROOFS
    if not PROOFS or not d.is_dir():
        return ""
    if not proofs.said(d).get("folders"):
        return f"{PROOFS}/{proofs.SAID} does not name the folders the carried packs are in"
    # The last release of this tree, by its tag: the coding agents are
    # walked again after it, for the release being cut.
    last = (_git(project, "describe", "--tags", "--abbrev=0", "--match", f"{comp}-v*" if comp else "v*") or "").strip()
    since = (_git(project, "log", "-1", "--format=%cI", last) or "").strip() if last else ""
    owed = [(name, words) for name, state, words in proofs.carried_all(root(project), d, since, last) if state == "unproven"]
    if not owed:
        return ""
    return ("a carried pack is not proven as it stands: " + "; ".join(f"{name} ({words})" for name, words in owed)
            + f". Walk each on a test install and keep its result (tools/proof/carried.py stamp NAME RESULT.json), or name it "
              f"under unproven in {PROOFS}/{proofs.SAID} with the reason, which keeps it from being offered")


# A tree that ships a catalog floor (the rule catalog_floor, naming the
# file: the oldest signed catalog index an install that holds none takes)
# releases only with the floor at the newest index the catalog has signed:
# the floor is moved by hand, and a release that carried an old one let a
# fresh install take any index signed since. `catalog_made` is the server's
# (catalogindex): () -> the `generated` of the signed index this controller
# holds, read fresh where it can be, or "" where none is known.
catalog_made = None

# A tree that rehearses its releases (the rule rehearsal, naming the
# workflow) cuts a pre-release only from a commit a rehearsal passed on:
# the tag runs what the rehearsal proves first, and a commit nobody
# rehearsed sent its paths to the tag untried. `rehearsed` is the server's
# (forgeaccess): (project, sha, the workflow's file name) -> True, False,
# or why it cannot be told.
rehearsed = None


# What the person owes on the git host for this tree's workflows:
# the server's (forgeaccess.owed), (project, wants) -> rows.
owes = None
WORKFLOWS = ".github/workflows"


def host_wants(project):
    """What this tree's own workflows ask of its git host's settings:
    {"environments": {name: [the secrets a job gated by it reads]}, "tags":
    a workflow runs on a pushed tag, "pull_requests": one runs on a pull
    request}. Read from the files as text, a job at a time."""
    out = {"environments": {}, "tags": False, "pull_requests": False}
    d = root(project) / WORKFLOWS
    for f in sorted(d.glob("*.y*ml")) if d.is_dir() else []:
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        head, _sep, jobs = text.partition("\njobs:")
        if re.search(r"^\s+tags\s*:", head, re.M):
            out["tags"] = True
        if re.search(r"^\s+pull_request(_target)?\s*:|^on:.*\bpull_request\b", head, re.M):
            out["pull_requests"] = True
        for job in re.split(r"\n(?=  [A-Za-z0-9_-]+:\s*(?:#.*)?\n)", jobs):
            m = re.search(r"^    environment:[ \t]*(?:\n\s+name:[ \t]*)?(.+)$", job, re.M)
            if not m:
                continue
            said = m.group(1).strip()
            # A name, or an expression choosing one (a tag's run alone):
            # each name it may choose.
            names = re.findall(r"'([A-Za-z0-9_.-]+)'", said) if said.startswith("${{") else \
                re.findall(r"^['\"]?([A-Za-z0-9_.-]+)", said)
            for name in names:
                out["environments"].setdefault(name, set()).update(
                    re.findall(r"secrets\.([A-Za-z_][A-Za-z0-9_]*)", job))
    out["environments"] = {k: sorted(v - {"GITHUB_TOKEN"}) for k, v in out["environments"].items()}
    return out


def host_owed(project, comp):
    """Why a release may not be cut for what the git host owes this tree's
    workflows, or "": the rows owed, each its own sentence. What cannot be
    read is not held against it; aerie forge owed says it."""
    if comp or owes is None or not (root(project) / WORKFLOWS).is_dir():
        return ""
    wants = host_wants(project)
    if not (wants["environments"] or wants["tags"] or wants["pull_requests"]):
        return ""
    rows = [r for r in owes(project, wants) if r.get("state") == "owed"]
    if not rows:
        return ""
    return ("the git host owes what this repository's releases rest on: "
            + "; ".join(f"{r['what']}: {r['why']}" for r in rows)
            + " (aerie forge owed lists each, and what could not be read)")


def unrehearsed(project, comp, sha, section):
    """Why a pre-release may not be tagged on `sha` for want of a passed
    rehearsal of it, or "": nothing is said of a tree with no rehearsal."""
    if comp or rehearsed is None:
        return ""
    wf = release_rule(project, "rehearsal")
    if not wf or not (root(project) / wf).is_file():
        return ""
    if section:
        return ("the changelog has lines no section holds yet, so the release would tag a commit no rehearsal "
                "ran on: aerie version rehearse writes the section, pushes it and rehearses that commit; "
                "release once it is green")
    full = _git(project, "rev-parse", "HEAD") or ""
    got = rehearsed(project, full, os.path.basename(wf))
    if got is True:
        return ""
    if got is False:
        return (f"no release rehearsal has passed on {sha}, and a tag runs only what one has proven: "
                "aerie version rehearse, then release once its run is green (aerie forge run list shows it)")
    return f"whether {sha} was rehearsed could not be read ({got}): release again once that is answered"


def floor_behind(project, comp=""):
    """Why this tree's catalog floor is older than the catalog's signed
    index, or cannot be held to it, or "": nothing is said where the tree
    ships no floor. A tree that ships one is not released while the
    catalog's newest signed index cannot be read: an old floor would go
    out unseen."""
    if comp or catalog_made is None:
        return ""
    CATALOG_FLOOR = release_rule(project, "catalog_floor")
    if not CATALOG_FLOOR:
        return ""
    f = root(project) / CATALOG_FLOOR
    if not f.is_file():
        return ""
    unread = f"the catalog's newest signed index could not be read, so whether {CATALOG_FLOOR} is behind it cannot be told: release once it answers"
    try:
        lines = [ln.strip() for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
        newest = str(catalog_made() or "")
    except Exception:  # noqa: BLE001 (any failure to read is the refusal's one reason)
        return unread
    stamp = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ"
    if not re.fullmatch(stamp, newest):
        return unread
    floor = lines[0] if len(lines) == 1 and re.fullmatch(stamp, lines[0]) else ""
    # The stamps are one fixed-width UTC form, so they order as text.
    if floor and floor >= newest:
        return ""
    return f"{CATALOG_FLOOR} says {floor or 'no moment'} and the catalog's newest signed index was made at {newest}: move the floor to it, commit, then release"


def _creds_c(project):
    """AerieOS's credential for this project as git's -c arguments
    (gitcreds.git_c), never the tree's own config's."""
    try:
        import gitcreds                                     # noqa: PLC0415
    except ImportError:
        return []
    return gitcreds.git_c(project) if gitcreds.STATE is not None else []


def _remote_has_tag(project, name, env=None):
    """Whether origin carries the tag `name`."""
    r = _ran(root(project), [*_creds_c(project), "ls-remote", "--tags", "origin", f"refs/tags/{name}"], timeout=60, env=env)
    return r is not None and r.returncode == 0 and f"refs/tags/{name}" in r.stdout


def release(project, comp="", env=None, may_push=True, push=True, dev=False, pre=""):
    """Cut the release: an annotated tag on this commit, pushed. With `dev`
    the tag is the dev build's, vX.Y.Z-dev.N, a pre-release on the
    dev channel: no bump, no changelog section, no snapshot gate, and the
    forge's release page is CI's to make (marked a pre-release there).

    THE TWO GESTURES, and why there are two. A bump moves the number and
    closes the changelog under it, in one commit: that is deciding what this
    release IS. Tagging says it HAPPENED, and until the tag exists every
    build reads `X.Y.Z-dev.<ordinal>+<sha>`, which sorts before X.Y.Z,
    because heading for something is not arriving. From the tag on, a build
    of that commit renders as the bare number.

    So this does not move VERSION and does not write the changelog: both
    were settled by the bump. It marks the commit and publishes the mark.

    The tag's name is the same one `parts` looks for, `vX.Y.Z`, and
    `<dir>-vX.Y.Z` for a component; otherwise `released` would stay false on
    a tag this very function made.

    Never `--force`, and no way to move or delete a tag from here: a
    published tag is somebody else's checkout, and taking one back is a
    thing to do deliberately in a terminal, having thought about it.
    """
    label, err = pre_label(dev, pre)
    if err:
        return {"error": err}
    was = _git(project, "rev-parse", "HEAD") or ""
    out = _of_the_commit(_release_in_tree, project, env, push and may_push, comp, env, may_push, push, label)
    # The changelog's commit was made in the release's own tree and pushed:
    # the space's directory is brought up to it, as a pull would, and where
    # it cannot be (a file there in the way) the release says so.
    if out.get("section") and was:
        if (_git(project, "rev-parse", "HEAD") or "") == was \
                and _git(project, "-c", "core.hooksPath=/dev/null", "merge", "--ff-only", "--quiet", out["section"], timeout=60) is None:
            out["note"] = " ".join(x for x in (out.get("note", ""), f"The changelog's commit {out['section']} is on the "
                                                "branch and this tree is one commit behind it: pull.") if x)
    return out


def rehearsal_section(project, comp="", env=None):
    """The changelog's section for the dev build a rehearsal is run for,
    written and committed before the rehearsal, so the
    release later tags the very commit that was rehearsed rather than a
    changelog commit made after it: {"rolled": VERSION, "commit": SHA};
    {} where there is nothing to roll (Unreleased empty, and the newest
    section is either released or this commit's own); {"error"} where the
    changelog still owes a Fixed line, which would be a commit after the
    rehearsal. A section an earlier rehearsal wrote whose tag was never made
    is dissolved back into Unreleased first, so the release says
    everything since the last tag once, under the commit it is cut from."""
    where = _sub(project, comp)
    if changelog is None or where is None:
        return {}
    tgt, err = target(project, comp)
    if err or tgt is None:
        return {"error": err or "there is no version to rehearse a release of yet"}
    here, err = _pre_tgt(project, comp, tgt, "dev")
    if err:
        return {"error": err}
    newest = _untagged_pre(project, comp)
    untagged = bool(newest)
    owed = _owes_section(project, comp)
    if not owed and (not untagged or newest == here):
        return {}
    why, _ = _gaps_check(project, comp)
    if why:
        return {"error": why}
    if untagged and not changelog.unroll(where, newest):
        return {"error": f"the changelog's section for {newest}, which no tag carries, could not be folded back into Unreleased"}
    title, err = _pre_tgt(project, comp, tgt, "dev", 1)
    if err:
        return {"error": err}
    if why := _section_commit(project, comp, title, env=env):
        return {"error": why}
    return {"rolled": title, "commit": _git(project, "rev-parse", "--short=7", "HEAD") or "",
            **({"folded": newest} if untagged else {})}


def _release_in_tree(project, comp, env, may_push, push, label):
    """release()'s own work, in a tree of the commit it tags."""
    dev = bool(label)
    tgt, err = target(project, comp)
    if err:
        return {"error": err}
    if tgt is None:
        thing = f"{project}/{comp}" if comp else project
        return {"error": f"{thing} has no version to release yet; give it one first"}
    where = _sub(project, comp)
    if where is None:
        return {"error": f"no such component here: {comp}"}
    sha = _git(project, "rev-parse", "--short=7", "HEAD")
    if sha is None:
        return {"error": no_history(project)}
    base = tgt
    # A pre-release writes its changelog section first, in a commit of its
    # own, and is tagged on that commit; a stable one does when no
    # bump wrote its section, gathering the pre-releases since the last.
    # ...and a pre-release takes with it the section of one before it that
    # no tag carries: a release withdrawn, whose lines were never anybody's.
    stale = _stale_section(project, comp, tgt, label) if dev else ""
    section = (_owes_section(project, comp) or bool(stale)) if dev else _owes_stable_section(project, comp, tgt)
    if dev:
        # The dev build's own number, as its stamp reads it: the branch's
        # line where that is newer than VERSION, so a 0.9.0 branch
        # after 0.8.2 shipped tags v0.9.0-dev.N, never v0.8.2-dev.N.
        tgt, err = _pre_tgt(project, comp, tgt, label, 1 if section else 0)
        if err:
            return {"error": err}
    name = f"{comp}-v{tgt}" if comp else f"v{tgt}"
    if _git(project, "rev-parse", "--verify", "--quiet", f"refs/tags/{name}") is not None:
        # Which commit it is on, because "it already exists" and "it is on
        # the commit you are looking at" are different situations and only
        # one of them is a problem.
        on = _git(project, "rev-list", "-n", "1", "--abbrev-commit", name) or "?"
        here = "this commit" if on and sha.startswith(on) or on.startswith(sha) else on
        # ...on this commit and on the remote too, pushed by hand after the
        # release's own push failed: the release is finished, its page on
        # the forge made by the caller, and nothing is tagged again.
        if here == "this commit" and push and _remote_has_tag(project, name, env):
            return {"ok": True, "tag": name, "sha": sha, "target": tgt, "pushed": True, "finished": True}
        # ...or made here and never pushed: its push is what is left.
        if here == "this commit" and push and may_push:
            return _push_tag(project, name, {"ok": True, "tag": name, "sha": sha, "target": tgt,
                                             "pushed": False, "finished": True}, env)
        return {"error": f"{name} already exists on {'this' if here == 'this commit' else 'another'} commit, and a "
                         "published tag is not moved from here: bump to the next number"}
    if why := floor_behind(project, comp):
        return {"error": why}
    # A dev build's too: every install is a released one. Its
    # snapshot is its version's, the one its stable release keeps.
    if why := no_upgrade_snapshot(project, comp, base):
        return {"error": why}
    if why := unproven_carried(project, comp):
        return {"error": why}
    # The commit that SHIPS is not always the commit you are standing on.
    #
    # Work lands through a pull request, so what CI builds and the box runs is
    # the merge commit on the default branch, while this checkout stays on the
    # branch that was merged. Tagging here names a commit no image was ever
    # built from, and leaves the build that did ship reading `-dev` forever.
    # Measured on 0.5.0: HEAD was the branch tip, origin/main was the
    # merge of it, and the running image was built from the merge.
    #
    # Refused only when HEAD is strictly BEHIND that branch, which is exactly
    # that case. Ahead of it, or off it entirely, is a deliberate situation
    # and not this function's to second-guess. A project with no remote, or no
    # default branch on it, is not checked at all.
    ships = _ships_from(project)
    if ships:
        # Fetched first, or the tracking ref is whatever this checkout last
        # heard and the guard quietly fails to fire, which is the bug again.
        # A release is the moment to be current about it; a fetch that cannot
        # run leaves the old answer rather than stopping the release. Short,
        # because a remote that is slow or gone must cost a moment and not a
        # hang: this is a guard, and the release is still the point.
        _git(project, "fetch", "--quiet", "origin", timeout=20, env=env)
        tip = _git(project, "rev-parse", "--short=7", ships)
        if (tip and tip != sha
                and _git(project, "merge-base", "--is-ancestor",
                         "HEAD", ships) is not None):
            branch = ships.split("/", 1)[-1]
            return {"error": f"{ships} has moved past this tree, so a tag here would name a commit "
                             f"nothing was built from: check out {branch} and pull, then release"}
    if why := _not_from_here(project, name, label):
        return {"error": why}
    why, owed = _gaps_check(project, comp)
    if why:
        return {"error": why}
    if label and (why := unrehearsed(project, comp, sha, section)):
        return {"error": why}
    if why := host_owed(project, comp):
        return {"error": why}
    wrote = ""
    if section:
        before = None
        if stale:
            # A tag elsewhere that this tree never fetched is a release all
            # the same: its section stays as it is.
            prefix = f"{comp}-v" if comp else "v"
            if push and _remote_has_tag(project, f"{prefix}{stale}", env):
                return {"error": f"the changelog's newest section is {stale}'s, whose tag is on the remote and not here: "
                                 "fetch the tags, then release again"}
            before = changelog.read(where)
            if not changelog.unroll(where, stale):
                return {"error": f"the changelog's section for {stale}, which no tag carries, could not be folded back "
                                 "into Unreleased"}
        if why := _section_commit(project, comp, tgt, env=env, keep=None if dev else _stable_keep(project, comp)):
            if before is not None:
                # Nothing was committed: the file as it was.
                (where / changelog.FILE).write_text(before, encoding="utf-8")
            return {"error": why}
        sha = _git(project, "rev-parse", "--short=7", "HEAD") or sha
        wrote = sha
        # The branch carries the section's commit before the tag names it, so
        # the tag is never on a commit only the tag reaches; a branch that
        # will not take it (somebody pushed meanwhile) undoes the commit here
        # and tags nothing.
        if push and may_push and (why := _push_branch(project, env)):
            return {"error": f"the changelog's section for {tgt} could not be pushed ({why}); nothing is tagged "
                             "and its commit is left nowhere: pull, then release again"}
        if dev:
            now, _ = _pre_tgt(project, comp, base, label)
            if now != tgt:
                return {"error": f"the changelog's commit for {tgt} landed, but the commit after it reads {now}: "
                                 "release again to tag that"}
    msg = f"{comp} {tgt}" if comp else f"{project} {tgt}"
    if _git(project, "tag", "-a", name, "-m", msg, env=env) is None:
        return {"error": f"could not create the tag {name}"}
    out = {"ok": True, "tag": name, "sha": sha, "target": tgt, "pushed": False,
           **({"section": wrote} if wrote else {}), **({"folded": stale} if stale and wrote else {}),
           **({"note": owed} if owed else {})}
    if not push:
        return out
    if not may_push:
        # The tag is made either way: a project with no push rights still
        # gets its marker, and the sentence says what is missing rather than
        # undoing the half that worked.
        out["note"] = " ".join(x for x in (owed, f"{name} is on this commit here. This space has no push "
                                                 f"rights, so nothing was pushed.") if x)
        return out
    return _push_tag(project, name, out, env)


def _push_branch(project, env=None):
    """HEAD pushed to its branch on origin, never forced: the error said, or ""."""
    branch = branch_of(project)
    if not branch:
        return "this tree is on no branch"
    r = _ran(root(project), [*_creds_c(project), "push", "origin", f"HEAD:refs/heads/{branch}"], timeout=120, env=env)
    if r is None:
        return "git could not be run here"
    if r.returncode == 0:
        return ""
    return re.sub(r"(https?://)[^@/\s]*@", r"\1", (r.stderr or r.stdout or "the push failed").strip())[-300:]


def _push_tag(project, name, out, env=None):
    """The tag pushed to origin with AerieOS's own credential helpers, as
    aerie git push hands them, never the tree's own config, whose helper may
    name a store git cannot read (a sealed token, one in a person's key
    store). `out` gains pushed, or a note saying why not."""
    cfg = _creds_c(project)
    # git's own words when it fails: "the push failed" alone left the
    # person guessing between the network, the credential and the remote.
    r = _ran(root(project), [*cfg, "push", "origin", f"refs/tags/{name}"], timeout=120, env=env)
    if r is None:
        said, failed = "git could not be run here", True
    else:
        said = "" if r.returncode == 0 else (r.stderr or r.stdout or "").strip()
        failed = r.returncode != 0
    if failed:
        # Never a credential: a URL with one in it is cut to its host.
        said = re.sub(r"(https?://)[^@/\s]*@", r"\1", said)[-400:]
        out["note"] = " ".join(x for x in (out.get("note", ""), f"{name} is on this commit here, but the push failed"
                                           + (f": {said}" if said else "")
                                           + f"; push it with `git push origin {name}` once that is put right.") if x)
        return out
    out["pushed"] = True
    return out


def next_version(tgt, part):
    a, b, c = (int(x) for x in tgt.split("."))
    if part == "major":
        return f"{a + 1}.0.0"
    if part == "minor":
        return f"{a}.{b + 1}.0"
    return f"{a}.{b}.{c + 1}"


def _cl_guard(project, where):
    """Refuse, before anything is mutated, a roll that would sweep a staged
    changelog edit.

    The bump commit takes the changelog's worktree state along with VERSION,
    which is right for unreleased entry lines (dating them is what a bump
    means for them), but an edit the operator staged for a commit of their
    own (a typo fix in a dated section, say) would be silently absorbed into
    "Set version to X" and vanish from their pending commit. Same sweep, same
    refusal, as the VERSION guards beside it. Checked only when a roll would
    actually happen: with nothing unreleased the commit never touches the
    file, and a staged edit is none of this function's business.
    """
    if changelog is None or where is None or not (changelog.unreleased(where)
                                                  or changelog.since_stable(changelog.read(where) or "")):
        return None
    rel = str((where / changelog.FILE).relative_to(root(project).resolve()))
    staged = (_git(project, "diff", "--cached", "--name-only") or "").splitlines()
    if rel in staged:
        return (f"{rel} is staged for another commit, and this would sweep "
                "that edit into the version commit: commit or unstage it first")
    return None


# The one hook a repository gets on its own version, and the reason it
# exists: a project may carry the same number somewhere else, and a bump that
# moves one and not the other commits a lie.
#
# AerieOS is the case. Its minor IS the compatibility window, stamped again
# in the agent's AGENT_VERSION and in the CLAUDE.md template's WINDOW line, and
# 0.5.0 only came out consistent because a person moved both by hand before
# pressing Bump. A test holds the three equal, but only after the
# commit, and only if somebody runs it.
#
# Generic on purpose: this module serves every project and must not know what
# an agent is. A repo declares its own stamps by carrying an executable
# version-stamp (repofiles: .aerie/version-stamp, or tools/version-stamp
# where it was before), run from the repo root with the new version and the
# part that moved. Whatever it changes is committed with VERSION, so the bump
# stays one commit. A repo without one is unaffected.


def _stamp(project, value, part, env=None):
    """Run the repo's own stamp hook. ([paths it changed], "") or ([], why)."""
    r = root(project)
    hook = repofiles.find(r, "version-stamp")
    if not (hook and os.access(hook, os.X_OK)):
        return [], ""
    STAMP_HOOK = repofiles.rel(r, "version-stamp")
    # status, not diff: a stamp may CREATE a file, and an untracked one is
    # invisible to `git diff`. That is how the first version of this committed
    # VERSION alone while the hook's own output sat in the worktree.
    def touched():
        out = _git(project, "status", "--porcelain", "--untracked-files=all") or ""
        got = set()
        for line in out.splitlines():
            if len(line) > 3:
                got.add(line[3:].split(" -> ")[-1].strip().strip('"'))
        return got

    before = touched()
    try:
        p = subprocess.run([str(hook), value, part], cwd=str(r),
                           capture_output=True, text=True, timeout=60,
                           check=False,
                           env={**os.environ, **env} if env else None)
    except (OSError, subprocess.SubprocessError) as e:
        return [], f"{STAMP_HOOK} could not be run, so nothing was moved: {e}"
    if p.returncode != 0:
        return [], (f"{STAMP_HOOK} failed, so nothing was moved: "
                    + ((p.stdout or "") + (p.stderr or "")).strip()[-300:])
    return sorted(touched() - before), ""


def _changelog_added(project, rel):
    """Each commit that changed the changelog, oldest first, with the lines
    it added: one walk of its history for every entry a cut dates,
    where each entry was a `git log -S` of its own, 0.65 s apiece, and
    one that ran past its 30 s kept its old stamp without a word. None when
    git cannot say."""
    out = _git(project, "log", "--reverse", "-p", "-U0", "--format=%x00%h", "--", rel, timeout=120)
    if out is None:
        return None
    hist = []
    for chunk in out.split("\0")[1:]:
        sha, _, diff = chunk.partition("\n")
        hist.append((sha.strip(), [ln[1:] for ln in diff.split("\n")
                                   if ln.startswith("+") and not ln.startswith("+++")]))
    return hist


def _cite(project, rel, text, have=(), hist=None):
    """The commits an entry names once it is dated: the commits its
    line was stamped with, and the commit that introduced its line where it
    has none or where its stamp is a commit that changed nothing but the
    changelog, which is never the change (a line logged while its change was
    still uncommitted, HEAD then being the last line's commit). A stamp
    naming a change is kept as written: aerie changelog add stamps the
    commit the line is about (HEAD after the change was committed, or a tied
    bug's fix commits), and the line then rides in whatever commit comes
    next. Taking that next commit for the change whenever the stamp was the
    one before it renamed the right commit to the wrong one
    when the next commit was another change. `hist` is the
    changelog's history as _changelog_added reads it, read here when not
    given."""
    have = [h for h in have if h]

    def changelog_only(c):
        # A commit this repository holds that touched the changelog alone;
        # one it does not hold is a stamp given by hand, and kept.
        out = _git(project, "show", "--format=", "--name-only", c, timeout=30)
        return out is not None and out.split() == [rel]
    if have and not all(changelog_only(h) for h in have):
        return have
    hist = _changelog_added(project, rel) if hist is None else hist
    needle = f"- {text}"
    intro = next((sha for sha, added in hist or () if any(needle in ln for ln in added)), "")
    return [intro] if intro else have


def _seal(project, where, ver_rel, value, msg, env=None, extra=(), comp=""):
    """Roll the changelog, stage, and commit: the tail init and bump share.

    Every failure names what actually happened to BOTH files, because by this
    point the worktree is already mutated: an error that mentions only
    VERSION leaves a silently dated changelog for somebody to find later. A
    changelog that cannot be staged (gitignored, most likely) does not take
    the whole commit down with it: VERSION still commits, and the note says
    what was left behind.
    """
    cl_rel = None
    note = ""

    hist = []

    def cite(text, have=()):
        rel = str((where / changelog.FILE).relative_to(root(project).resolve()))
        if not hist:
            hist.append(_changelog_added(project, rel) or [])
        return _cite(project, rel, text, have, hist[0])

    # A stable version gathers the pre-releases since the last stable one,
    # leaving out the fixes to what only they had.
    keep = None if changelog is None or changelog.is_pre(value) else _stable_keep(project, comp)
    if changelog is not None and changelog.roll(
            where, value, time.strftime("%Y-%m-%d"), resolve=cite, keep=keep):
        cl_rel = str((where / changelog.FILE)
                     .relative_to(root(project).resolve()))
    if _git(project, "add", "--", ver_rel) is None:
        return {"error": f"could not stage {ver_rel}. Is it gitignored? It "
                         f"now reads {value}"
                         + (f", and {cl_rel} is dated for it" if cl_rel else ""),
                "target": value}
    paths = [ver_rel]
    # Whatever the repo's own stamp hook moved, in the same commit: the point
    # of the hook is that these numbers travel together.
    for x in extra:
        if _git(project, "add", "--", x) is None:
            note = (note + "; " if note else "") + f"{x} was changed by {repofiles.rel(root(project), 'version-stamp')} but could not be staged"
        else:
            paths.append(x)
    if cl_rel is not None:
        if _git(project, "add", "--", cl_rel) is None:
            note = (f"{cl_rel} was dated for {value} but could not be staged "
                    "(gitignored?), so it is not in the commit")
        else:
            paths.append(cl_rel)
    if _git(project, "commit", "-m", msg, "--", *paths, timeout=30, env=env) is None:
        return {"error": f"{ver_rel} now reads {value}"
                         + (f" and {cl_rel} is dated for it" if cl_rel else "")
                         + ", but committing failed; commit by hand",
                "target": value}
    return {"ok": True, "target": value,
            "commit": _git(project, "rev-parse", "--short=7", "HEAD") or "",
            **({"note": note} if note else {})}


def init(project, value, by=agents.SESSION_WORD, comp="", env=None):
    """Give a project, or a component, its first VERSION, and commit it.

    This exists because the guardrail would otherwise be a dead end: the file
    tools are denied on VERSION, so nothing a session or the panel can do
    would create the first one, and the tab was left telling the operator to
    make a file by hand in a terminal. A rule with no sanctioned path is a
    rule people route around.

    `locked` refuses this the way it refuses a bump. `start` allows it and
    nothing else, which is the whole reason that policy exists; the
    delegating policies allow it too, because handing over the moving and
    withholding the starting point would be a strange place to draw a line.
    """
    if by != "operator" and policy(project) not in _MAY_INIT:
        return {"error": f"{project}'s version is locked to the operator. They can "
                         f"give it one on the space's Artifacts view, or set an agent's "
                         f"access there to 'may start one'."}
    value = str(value or "").strip()
    if not TARGET_RE.match(value):
        return {"error": f"a version is MAJOR.MINOR.PATCH, like 0.1.0, "
                         f"not {value[:40]!r}"}
    where = _sub(project, comp)
    if where is None:
        return {"error": f"no such directory here: {comp}"}
    rel_dir = _relspec(project, where) if comp else ""
    if comp and (("/" in (rel_dir or "")) or where.name in _SKIP):
        # One level, matching where components() looks and candidates()
        # offers: a VERSION created deeper would sit orphaned: real on disk,
        # invisible on the tab, unrollable from anywhere.
        return {"error": "a component lives one level under the space, and "
                         f"{rel_dir or comp} is somewhere the tab would never "
                         "show"}
    p = where / VERSION_FILE
    if p.exists():
        # Not an error worth dressing up: the thing being asked for is already
        # true, and changing it is what bump is.
        return {"error": f"{comp + '/' if comp else ''}{VERSION_FILE} already "
                         f"exists; use a bump to change it"}
    if _git(project, "rev-parse", "--short=7", "HEAD") is None:
        return {"error": no_history(project)}
    why = _cl_guard(project, where)
    if why:
        return {"error": why}
    try:
        p.write_text(value + "\n", encoding="utf-8")
    except OSError as e:
        return {"error": f"could not write {VERSION_FILE}: {e}"}
    rel = str(p.relative_to(root(project).resolve()))
    msg = (f"Add {comp} VERSION at {value}" if comp
           else f"Add VERSION at {value}") + ("" if by == "operator" else " (session)")
    # Entries logged before the project had a version describe the work that
    # BECAME this first version, so _seal dates them as its section. Left
    # unreleased they would ride into the NEXT bump and be labeled as changes
    # since a release they are actually part of.
    r = _seal(project, where, rel, value, msg, env=env, comp=comp)
    if r.get("ok"):
        r["component"] = comp
    return r


def candidates(project):
    """Directories that could become a component: one level down, no VERSION.

    Offered so that creating the second product's version is a choice from
    what is actually there rather than a path typed from memory.
    """
    base = root(project)
    out = []
    try:
        entries = sorted(base.iterdir())
    except OSError:
        return out
    for p in entries:
        if not p.is_dir() or p.name.startswith(".") or p.name in _SKIP:
            continue
        if not (p / VERSION_FILE).is_file():
            out.append(p.name)
    return out


def jump(project, value, by=agents.SESSION_WORD, comp="", env=None):
    """Move the target straight to `value`, forward only, and commit it the
    way a bump is. The part it moves is the largest that changes (0.1.0 to
    0.5.0 is a minor), and the policy is asked about that part, so a session
    allowed minors may go to 0.5.0 in one step rather than four (report
    #48)."""
    value = str(value or "").strip()
    if not TARGET_RE.match(value):
        return {"error": f"a version is MAJOR.MINOR.PATCH, like 0.5.0, not {value[:40]!r}"}
    tgt, err = target(project, comp)
    if err:
        return {"error": err}
    if tgt is None:
        return bump(project, "patch", by=by, comp=comp, env=env)     # its own sentence
    a = [int(x) for x in tgt.split("-")[0].split("+")[0].split(".")[:3]]
    b = [int(x) for x in value.split("-")[0].split("+")[0].split(".")[:3]]
    if b <= a:
        return {"error": f"{value} is not after {tgt}: a version only moves forward "
                         "(aerie version unbump takes the last bump back)"}
    part = PARTS[next(i for i in range(3) if a[i] != b[i])]
    return bump(project, part, by=by, comp=comp, env=env, to=value, fold=True)


def bump(project, part, by=agents.SESSION_WORD, comp="", env=None, to=None, fold=False):
    """Move the target and commit that one file.

    Committing rather than leaving the tree dirty is the whole reason this is
    a function and not a text field. An uncommitted VERSION rides along in
    whatever a session commits next, which is how a version bump ends up
    inside a commit about something else and stops being findable. One path,
    one generated message, never pushed.
    """
    why = may(project, part, by)
    if why:
        return {"error": why}
    tgt, err = target(project, comp)
    if err:
        return {"error": err}
    if tgt is None:
        # Naming the component when there is one: telling somebody the
        # PROJECT has no VERSION while bumping the extension blames a file
        # that exists, and "create one" points at the exact hand-written
        # path the file-tool deny list closes. init is the sanctioned door.
        thing = f"{project}/{comp}" if comp else project
        forflag = f" --for {comp}" if comp else ""
        return {"error": f"{thing} has no {VERSION_FILE} yet; give it one "
                         f"with `aerie version init 0.1.0{forflag}`, or from "
                         "the Artifacts view"}
    where = _sub(project, comp)
    if where is None:
        return {"error": f"no such component here: {comp}"}
    # Every git path below is relative to the repo root, not the component.
    rel = str((where / VERSION_FILE).relative_to(root(project).resolve()))
    if _git(project, "rev-parse", "--short=7", "HEAD") is None:
        return {"error": "not a git repository, or no commits yet"}
    # A partial commit takes the worktree copy, so a VERSION already staged as
    # part of something else would be quietly swept into this commit under a
    # message about a version bump. Refuse and say so.
    staged = _git(project, "diff", "--cached", "--name-only") or ""
    if rel in staged.splitlines():
        return {"error": f"{VERSION_FILE} is already staged for another "
                         "commit; commit or unstage that first"}
    # And the unstaged twin, which is worse: a hand edit sitting in the
    # worktree would be absorbed into this commit, so the log would say
    # "(session)" over a change the operator made. The log being trustworthy
    # about who moved the version is the design's whole safety story.
    unstaged = _git(project, "diff", "--name-only", "--", rel) or ""
    if unstaged.strip():
        return {"error": f"{VERSION_FILE} has uncommitted changes: commit "
                         "or discard those first, so this bump's commit "
                         "records only its own move"}
    why = _cl_guard(project, where)
    if why:
        return {"error": why}
    new = to or next_version(tgt, part)
    # A branch working toward a release moves only to it: a patch
    # bump on the 0.7.0 line, or a minor on the 0.6.2 line, is the other
    # line's number.
    ln = line(project) if not comp else ""
    if ln and new != ln:
        return {"error": f"this branch works toward {ln} (aerie version line), so its version moves to {ln}, "
                         f"not {new}: the other line's work goes on its own branch"}
    # A set (jump) renumbers: "it is 0.5.0, not 0.2.0". When the number being
    # left was never released (no tag, unbump's own test), its dated section
    # is notes for a release that will not happen under that number, so they
    # go back into Unreleased and are dated with this one. Otherwise 0.1.0 to
    # 0.2.0 to 0.5.0 left every entry under a 0.2.0 nobody shipped, and
    # 0.5.0's notes held only what came after (report #49, 3 Oct). A bump is
    # a step and keeps the section it leaves: a project that never tags still
    # shipped what each bump dated (version.mjs holds that).
    folded, cl_was = False, None
    if fold and changelog is not None and not _release_tag_exists(project, tgt, comp):
        try:
            cl_was = (where / changelog.FILE).read_text(encoding="utf-8")
        except OSError:
            cl_was = None
        folded = changelog.unroll(where, tgt)
    p = where / VERSION_FILE
    try:
        p.write_text(new + "\n", encoding="utf-8")
    except OSError as e:
        return {"error": f"could not write {VERSION_FILE}: {e}"}
    # Who moved it, in the message, because that is the only place the
    # distinction survives: the commit identity is the container's either way.
    msg = (f"Set {comp} version to {new}" if comp
           else f"Set version to {new}") + ("" if by == "operator" else " (session)")
    # _seal dates the changelog's Unreleased section as this version and
    # commits it with VERSION: the bump is the date break, and splitting the
    # two across commits would let one land without the other. Uncommitted
    # ENTRY lines are swept in deliberately (dating them is what a bump means
    # for them); a STAGED edit was refused above, before anything moved.
    # The repo's own stamps, before the commit is made: a hook that fails
    # stops the bump rather than leaving a number moved and its twin behind.
    # Only for the project itself: a component's version is its own and does
    # not carry the repository's promises.
    extra = []
    if not comp:
        extra, why = _stamp(project, new, part, env=env)
        if why:
            try:
                p.write_text(tgt + "\n", encoding="utf-8")
                # ...and the section the fold dissolved, put back as it was.
                if folded and cl_was is not None:
                    (where / changelog.FILE).write_text(cl_was, encoding="utf-8")
            except OSError:
                pass
            return {"error": why}
    if folded:
        msg += f"\n\n{tgt} was never released: its changelog section is dated {new} with the rest."
    r = _seal(project, where, rel, new, msg, env=env, extra=extra, comp=comp)
    if r.get("ok"):
        r.update(was=tgt, part=part, component=comp, stamped=extra)
        if folded:
            r["note"] = ((r.get("note") or "") + "; " if r.get("note") else "") + \
                f"{tgt} was never released, so its changelog notes moved to {new}"
    return r


def evidence(project, comp=""):
    """What has happened since the target last moved: the case for a bump.

    This is the reason the controls are worth building rather than just a
    number being displayed. Most of the coding here happens through prompts,
    so by bump time nobody remembers what the last three weeks contained; the
    notebook's own dated logs do, and they are the only place that knows. Two
    roadmap items finished reads as a minor, four bug fixes and nothing else
    reads as a patch, and that is a two-second judgment instead of scrolling
    git log trying to reconstruct it.

    Counts only, and deliberately no suggested verdict, on the same principle
    the emulator benchmarking item settled on. Evidence the operator reads
    beats a recommendation this side cannot justify.
    """
    e = dict(since_bump(project, comp))
    at = e.get("at")
    e["done"] = e["fixed"] = None
    if comp:
        # The notebook's logs are per project, with no way to say which
        # product a done item or a fixed bug belonged to, so for a component
        # they would present the sibling's work as this one's case for a
        # bump, the exact mislabeling the split exists to prevent. The commit
        # count above is honestly narrowed; these two are omitted rather than
        # wrong.
        return e
    if at is None:
        # No commit has ever touched VERSION, so there is no window to count
        # over. None rather than 0: "nothing happened" and "there is nothing
        # to measure from" are different answers.
        return e
    if roadmap is not None:
        e["done"] = sum(1 for x in roadmap.history(project, since=at)
                        if x.get("act") == "done")
    if bugs is not None:
        e["fixed"] = sum(1 for x in bugs.history(project, since=at)
                         if x.get("act") == "fixed")
    return e


def payload(project):
    """Everything the Artifacts view head needs, in one read.

    The project's own block is the top level; `versions` holds ONLY the
    components' blocks, almost always none, because a component exists only if
    somebody put a VERSION file in a directory. The repo-wide git facts are
    gathered once and shared: they are identical for every block, and a tab
    fetch should not pay four subprocesses per component for the same four
    answers.
    """
    repo = _repo(project)
    facts = _branch_facts(project) if repo is not None else None
    out = one(project, repo=repo, facts=facts)
    out["versions"] = [one(project, c, repo=repo, facts=facts)
                       for c in components(project)]
    return out


def one(project, comp="", repo=None, facts=None):
    """One version block: the project's, or a component's. `facts` is the
    checkout against the branch builds come from, gathered once for every
    block (payload), and None where there is nothing to compare with."""
    v = render(project, comp, repo=repo)
    pol = policy(project)
    d = _sub(project, comp)
    # One read serves both changelog fields. `has_changelog` is False both
    # when there is no file and when the directory itself failed to resolve.
    # The tab treats the two the same, and a component that vanished mid-read
    # already surfaces through its render error.
    text = changelog.read(d) if (changelog is not None and d) else None
    return {
        "component": comp,
        "project": project, "target": v["target"], "forms": v["forms"],
        "ordinal": v["ordinal"], "sha": v["sha"], "dirty": v["dirty"],
        "released": v["released"], "tag": v["tag"],
        "error": v.get("error"), "warn": v.get("warn"),
        "policy": pol, "policies": list(POLICIES), "allows": list(allows(pol)),
        # What the container is running, which is only a comparison for the
        # project the image is built from. Any other project's tab would be
        # showing it an unrelated number.
        # Only the project's own line compares against the image: AERIE_VERSION
        # is built from the repo, not from one directory inside it.
        "running": None if comp else _running_here(project),
        "next": {part: (next_version(v["target"], part) if v["target"] else None)
                 for part in PARTS},
        "since": evidence(project, comp),
        # Only on the project's own block: a component is added from the one
        # place that lists what could become one.
        "candidates": [] if comp else candidates(project),
        # The changelog beside this VERSION: how many entries wait for a
        # bump to date them, and whether the file exists at all.
        "unreleased": len(changelog.unreleased_text(text)) if text is not None else 0,
        "has_changelog": text is not None,
        # For the undo control: where an unbump would land, and whether the
        # current number is already a release somewhere in history. HEAD's
        # tags say "is this build the release", this says "was this NUMBER
        # ever released", and only the second makes it immutable.
        "prev": prev_target(project, comp) if v["target"] else None,
        "sealed": (_release_tag_exists(project, v["target"], comp)
                   if v["target"] else False),
        # Where the number here lives against the branch builds come from,
        # and where a staged bump would land: {} with no remote.
        "lands": lands(project, comp, facts=facts) if facts else {},
    }


def _running_here(project):
    if not (root(project) / "config/templates/briefing.md").is_file():
        return None
    return os.environ.get("AERIE_VERSION", "").strip() or None


def prev_target(project, comp=""):
    """What VERSION held before its last change: the value an unbump returns
    to. None where there is nothing earlier: the file's first commit."""
    where = _sub(project, comp)
    if where is None:
        return None
    rel = str((where / VERSION_FILE).relative_to(root(project).resolve()))
    last = _git(project, "log", "-1", "--format=%H", "--", rel)
    if not last:
        return None
    old = (_git(project, "show", f"{last}~1:{rel}") or "").strip()
    return old if TARGET_RE.match(old) else None


def _release_tag_exists(project, tgt, comp=""):
    """Whether this version was ever tagged as a release, anywhere in
    history, not just on HEAD. Released numbers are immutable."""
    want = f"{comp}-v{tgt}" if comp else f"v{tgt}"
    tags = (_git(project, "tag", "-l", want) or "").strip()
    if tags:
        return True
    # The root convention tolerates an unprefixed tag too.
    return bool(not comp and (_git(project, "tag", "-l", tgt) or "").strip())


def unbump(project, by=agents.SESSION_WORD, comp="", env=None):
    """Take the target back to its previous value; the code stays.

    For a bump somebody thought better of: nothing about the tree reverts,
    the number returns to what it was, and the changelog section the bump
    dated dissolves back into Unreleased alongside anything logged since, so
    the next bump dates the whole group together as one release.

    Only while unreleased. A version that has a release tag is a number
    somebody may have installed, and installed numbers are immutable. The
    answer there is to bump forward, not to reuse.
    """
    tgt, err = target(project, comp)
    if err:
        return {"error": err}
    if tgt is None:
        return {"error": "no VERSION here to take back"}
    prev = prev_target(project, comp)
    if prev is None:
        return {"error": f"{tgt} is this {'component' if comp else 'project'}'s "
                         "first version, and there is nothing earlier to return to"}
    if tuple(map(int, prev.split("."))) >= tuple(map(int, tgt.split("."))):
        # The last change was itself a return (or a hand edit downward), and
        # "undoing" it would move the target UP while claiming to take it
        # back. An unbump only ever goes down; forward is what bump is for.
        return {"error": f"the last change here already returned the version "
                         f"(from {prev}); bump forward when it is ready again"}
    # The policy question is the same one the bump asked: undoing a minor
    # moves the minor, and a session allowed to move it forward is allowed to
    # move it back.
    part = next((n for n, a, b in zip(PARTS, tgt.split("."), prev.split("."), strict=False)
                 if a != b), "patch")
    why = may(project, part, by)
    if why:
        return {"error": why}
    if _release_tag_exists(project, tgt, comp):
        return {"error": f"{tgt} is released: a tagged number may be on "
                         "somebody's device, so it cannot be reused. Bump "
                         "forward instead."}
    where = _sub(project, comp)
    rel = str((where / VERSION_FILE).relative_to(root(project).resolve()))
    staged = (_git(project, "diff", "--cached", "--name-only") or "").splitlines()
    if rel in staged:
        return {"error": f"{VERSION_FILE} is already staged for another "
                         "commit; commit or unstage that first"}
    if (_git(project, "diff", "--name-only", "--", rel) or "").strip():
        return {"error": f"{VERSION_FILE} has uncommitted changes: commit "
                         "or discard those first"}
    cl_rel = None
    if changelog is not None:
        cl_rel = str((where / changelog.FILE)
                     .relative_to(root(project).resolve()))
        if cl_rel in staged:
            return {"error": f"{cl_rel} is staged for another commit, and "
                             "dissolving the section would sweep that edit; "
                             "commit or unstage it first"}
    try:
        (where / VERSION_FILE).write_text(prev + "\n", encoding="utf-8")
    except OSError as e:
        return {"error": f"could not write {VERSION_FILE}: {e}"}
    paths = [rel]
    if changelog is not None and changelog.unroll(where, tgt):
        _git(project, "add", "--", cl_rel)
        paths.append(cl_rel)
    # The repo's own stamps come BACK with the number, or taking a bump back
    # leaves the compatibility window where the bump put it: a controller
    # returned to 0.5.0 still promising 0.6 to every node and every briefing.
    # The hook is given the version being returned TO, and its own rules
    # apply: AerieOS's moves the window down and the agent's build up,
    # since a build that went backwards could not say which agent is newer.
    if not comp:
        extra, why = _stamp(project, prev, part, env=env)
        if why:
            try:
                (where / VERSION_FILE).write_text(tgt + "\n", encoding="utf-8")
            except OSError:
                pass
            return {"error": why}
        for x in extra:
            if _git(project, "add", "--", x) is not None:
                paths.append(x)
    _git(project, "add", "--", rel)
    msg = (f"Return the {comp + ' ' if comp else ''}version to {prev}"
           + ("" if by == "operator" else " (session)"))
    if _git(project, "commit", "-m", msg, "--", *paths, timeout=30, env=env) is None:
        return {"error": f"{rel} now reads {prev}, but committing failed; "
                         "commit by hand", "target": prev}
    return {"ok": True, "was": tgt, "target": prev, "component": comp,
            "commit": _git(project, "rev-parse", "--short=7", "HEAD") or ""}


def ask(project, sessions=(), comp=""):
    """Put the version question to the project's own Claude session.

    There used to be a `aerie version suggest` beside this: commit count, does
    dist/ hold anything, how the roadmap's done-to-open ratio reads. It was
    removed rather than kept as an input, and the reason is worth recording:
    a mechanical number does not merely fail to help, it ANCHORS. Handing a
    session "0.2.0, from 21 commits" invites it to justify that number
    instead of reading the code and forming a view. The judgment is the whole
    product here, and half a judgment arriving first is worse than none.

    So the prompt asks the question and points at the protocol, and the
    session does the reading.

    Deliberately proposes rather than acts. The prompt says what the policy
    here allows, and tells the session to wait for a clear yes either way.
    Negotiating the number is the point of asking a session instead of a
    function, and a session that set it on arrival would have skipped the
    conversation the operator came for.
    """
    if tell is None or tmux_name is None:
        return {"error": "no way to reach a session from here"}
    where = _sub(project, comp)
    if where is None:
        return {"error": f"no such component here: {comp}"}
    tgt, _err = target(project, comp)
    what = f"the `{comp}` component of {project}" if comp else project
    # Short on purpose. This is TYPED into a terminal a character at a time,
    # and the echo has to be seen before Enter can follow: the first cut ran
    # to 704 characters, which a TUI does not finish rendering inside the
    # window notify.tell waits, so it was left sitting in the input box
    # unsent. It used to point at the version section of the project's
    # CLAUDE.md; that block went, so it points at the verb
    # that answers the same question wherever it is run.
    line = (f"From the operator, on the Artifacts view: what version should "
            f"{what} start at? Read the code and `aerie version policy`, then "
            f"propose a number you derived here and ask; do not apply one.")
    if tgt:
        # A different question once a version exists: not "what should this
        # start at" but "is {tgt} still where this is", the judgment the
        # operator says is hard precisely because most of the work here
        # happened through prompts. The session can read what actually landed.
        line = (f"From the operator, on the Artifacts view: {what} is at "
                f"{tgt}: is that still right? Read what has landed since, "
                f"then propose and ask; do not apply.")
    # No switch ahead of it: a project's model and effort are launch flags now,
    # so the session this reaches is already running on them.
    session = running_session("", project, set(sessions))
    r = tell(session, line, sessions)
    if r.get("error"):
        return r
    return {"ok": True, "sent": bool(r.get("sent")), "session": session,
            "text": line}


def since_bump(project, comp=""):
    """What has happened since the target last moved: the case for a bump.

    The git half only. The counts that make the decision easy, roadmap items
    done and bugs fixed, come from the notebook's own dated logs and are added
    by the caller that has them.
    """
    where = _sub(project, comp)
    if where is None:
        return {"at": None, "commits": None}
    rel = str((where / VERSION_FILE).relative_to(root(project).resolve()))
    at = _git(project, "log", "-1", "--format=%ct", "--", rel)
    if not (at or "").isdigit():
        return {"at": None, "commits": None}
    last = _git(project, "log", "-1", "--format=%H", "--", rel)
    # Narrowed to the component too: "what has happened here since" should not
    # count the app's commits when the question is about the extension. The
    # RESOLVED spec, for the same reason parts() uses it: the raw spelling
    # can name a different pathspec than the file just read.
    spec = _relspec(project, where) if comp else None
    n = _git(project, "rev-list", "--count", f"{last}..HEAD",
             *(["--", spec] if spec else [])) if last else None
    return {"at": int(at), "commits": int(n) if (n or "").isdigit() else None}


# ---- the Artifacts tab's version controls, one call from the dashboard ------

# What verb() needs from the server, set by configure_verbs: the tab's
# version block as the server draws it (payload() plus what a window move
# would cost the nodes), the environment git runs under for an account (its
# author) and for the project (its credentials), whether it was cloned with
# push rights, every session running, and the audit row.
PANEL = None
GIT_ENV = None
CREDS_ENV = None
MAY_PUSH = None
SESSIONS = None
AUDIT = None
FORGE = None        # (project, tag, version, sha, comp) -> the forge's release (forgerelease.publish)
# (project, tag, commit) once a release's tag is pushed: what a space's
# environments deploy on a release. Set by server.py.
RELEASED = None
MADE = None         # (project, tag): a release's tag pushed, dev or not (what follows it is looked for)
UNSEALED = None     # (project) -> why the host would not start what finishes a release, or "" (releasesign.unstartable)
_VERB_PARTS = ("PANEL", "GIT_ENV", "CREDS_ENV", "MAY_PUSH", "SESSIONS", "AUDIT", "FORGE", "MADE", "UNSEALED")


def configure_verbs(**parts):
    """Join what verb() needs. Only those names: a misspelt one would
    otherwise overwrite something of this module's own."""
    unknown = set(parts) - set(_VERB_PARTS)
    if unknown:
        raise TypeError(f"configure_verbs: nothing called {', '.join(sorted(unknown))}")
    globals().update(parts)


# What a release asked for through the API reads besides the plan: whether
# its Android APK could be signed and whether its draft could start
# (releasesign.readiness, unstartable), the release made as the Artifacts
# view makes it and the ask queued for the owner (the server's releaser,
# phone.ask_release), whose space it is (membership.owner_of, owner_name),
# and the environment and the right to push a plan is made with
# (projects._git_env, may_push).
readiness = None
unstartable = None
releaser = None
ask_release = None
owner_of = None
owner_name = None
git_env = None
may_push = None


def asked_release(name, req, mode, asker, principal):
    """A release asked for by a session (aerie version release, under the
    space's Release dial: `mode` is auto or ask), or looked at without
    being made (mode "dry", aerie version rehearse, which is under no dial
    since it does nothing): every refusal the release would meet is said
    before a rehearsal is spent on it or anybody is asked to allow it. Then
    it is made here with the space's own credentials, which the session
    never holds, or queued for the owner. `asker` is the asking account's
    name. (payload, status)."""
    dry = mode == "dry"
    comp = field(req, "component") or ""
    plan = release_plan(name, comp, dev=req.get("dev") is True, stable=req.get("stable") is True,
                        pre=field(req, "pre") or "", env=git_env(), may_push=may_push(name))
    if plan.get("error"):
        return plan, 400
    dev = plan["dev"]
    # Said before the tag, not after it: 0.7.0 was tagged with no sideload
    # key and its APK never attached.
    rs = readiness(name, fresh=True)
    if rs["wanted"] and rs["why"] and not req.get("unsigned") and not dry:
        return {"error": f"{plan['tag']}'s Android APK could not be signed: {rs['why']}. "
                         "Put that right first (aerie sign status says when it is), or release "
                         "with --without-apk and have it signed after with aerie sign release "
                         "within three days, while CI keeps the unsigned APK",
                "unsigned": rs["why"]}, 409
    # What the release itself refuses before the tag, said before a person
    # is asked to allow one (auto meets it there).
    if mode != "auto" and (why := unstartable(name)):
        return {"error": f"{plan['tag']} would stay a draft: {why}, so put it there first"}, 409
    if dry:
        # The APK's signing is said, not refused: a release may go without
        # it (--without-apk) and be signed after.
        return {"ok": True, **plan, **({"unsigned": rs["why"]} if rs["wanted"] and rs["why"] else {})}, 200
    if mode == "auto":
        got, code = releaser(name, comp, asker, principal, dev=dev, pre=plan.get("pre") or "")
        return ({**got, "channel": plan["channel"]} if isinstance(got, dict) else got), code
    r = ask_release(field(req, "why"), name, comp, plan, owner_of(name), owner_name(name) or "the space's owner",
                    asker_name=asker, principal=principal, dev=dev, pre=plan.get("pre") or "")
    return {**r, "channel": plan["channel"]}, 400 if r.get("error") else 200


def verb(name, act, req, who, principal):
    """Move a project's version, or change who is allowed to, from the
    panel, once server.py has let this person at it: bump, release, init,
    unbump, policy, and ask, which puts the question to the project's own
    session. `by` is a ROLE here, "operator": may() compares it against
    "operator" to tell a person at the panel from a session, and passing the
    account's name turned the operator into a session and a locked project
    refused its own bump (version.mjs). Which PERSON it was belongs in the
    audit row. (payload, status)."""
    comp = field(req, "component") or ""
    if act == "bump":
        r = bump(name, field(req, "part"), by="operator", env=GIT_ENV(who, name), comp=comp)
        if r.get("error"):
            return r, 400
        return PANEL(name) | {"bumped": r}, 200
    if act == "release":
        # The other half of a release, and the outward-facing one: the
        # bump decided the number, this says it happened and pushes the
        # tag. A person's from here; a session asks through its own
        # dial (Agents may: Tag and publish a release), whose Allow
        # comes back through this same branch.
        pre = field(req, "pre") or ""
        dev = req.get("dev") is True or bool(pre)
        # Before the tag: a release whose list of files the host will not
        # start the workflow to sign stays a draft for good (v0.9.0-dev.6049).
        if UNSEALED and (why := UNSEALED(name)):
            return {"error": f"The release would stay a draft: {why}, so put it there first"}, 409
        r = release(name, comp=comp, env={**CREDS_ENV(), **GIT_ENV(who, name)},
                    may_push=MAY_PUSH(name), dev=dev, pre=pre)
        if r.get("error"):
            return r, 400
        # A tag on GitHub gets GitHub's release beside it: titled with
        # the version, the changelog's section as its notes, the builds of
        # that commit attached. Only once the tag is there, and a forge that
        # says no leaves the tag as the release, with its reason. A
        # pre-release's page is made too, marked one; where the
        # space's CI makes its releases (.release-files) the page is CI's,
        # as publish says.
        if r.get("pushed") and FORGE:
            r["forge"] = FORGE(name, r["tag"], r["target"], r["sha"], comp, **({"pre": True} if dev else {}))
        # What CI builds for it is looked for whichever channel it is on: a
        # dev release's APK was left to the hourly look.
        if r.get("pushed") and MADE:
            MADE(name, r["tag"])
        # ...and what its environments deploy on a release.
        if r.get("pushed") and RELEASED:
            RELEASED(name, r["tag"], r.get("sha") or "")
        if dev:
            r["dev"] = True
            r["pre"] = pre or "dev"
        AUDIT(principal, "version-release", name,
              {"tag": r.get("tag"), "pushed": bool(r.get("pushed")),
               "forge": (r.get("forge") or {}).get("url") or ""})
        return PANEL(name) | {"released": r}, 200
    if act == "init":
        r = init(name, field(req, "value"), by="operator", env=GIT_ENV(who, name), comp=comp)
        if r.get("error"):
            return r, 400
        return PANEL(name) | {"created": r}, 200
    if act == "unbump":
        r = unbump(name, by="operator", env=GIT_ENV(who, name), comp=comp)
        if r.get("error"):
            return r, 400
        return PANEL(name) | {"unbumped": r}, 200
    if act == "ask":
        # Put to the project's own session rather than answered here: it
        # can read the code and be argued with, and neither is true of a
        # function counting commits.
        r = ask(name, SESSIONS(), comp=comp)
        return r, (400 if r.get("error") else 200)
    if act == "policy":
        r = set_policy(name, field(req, "policy"))
        if r.get("error"):
            return r, 400
        return PANEL(name), 200
    return {"error": f"unknown action: {act}"}, 400
