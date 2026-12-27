"""A node session's git push, fetch, pull and ls-remote, done on the controller
without trusting the session's repository.

The project tree is the controller's, kept in step with a node's synced copy,
and a session on a node can write every file in it, .git/config and .git/hooks included. git runs what those
name: a hook, an ssh command, a credential helper, an fsmonitor, a pack
program. So this never runs git in that tree. Each project has a bare
repository of the controller's own under STATE/gitrelay, whose config only
this file writes. It borrows the tree's objects through alternates, takes the
tree's refs in by reading them as files, and does the network step there,
with the project's own credential helper and nothing the tree says about
programs.

What the tree needs afterwards (its remote-tracking refs, the objects a fetch
brought, the merge for a pull, the upstream a -u sets) comes back as `apply`,
and bb on the node does that as the session, in the session's own tree,
which is nothing the session could not do to it anyway.

The remote's address is still the tree's, read out of .git/config as data.
Two rules keep the controller's credentials where they belong: a project with
push rights reaches only the repository they were granted on, and a local
remote must be a repository on the projects share, which takes no
credentials at all.
"""
import contextlib
import errno
import fcntl
import os
import stat
import sys
import re
import secrets
import shutil
import subprocess
import time
from pathlib import Path

# Its own directory on the path, so a test can load this file alone (git.mjs
# does) and still find statefile beside it.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pushscan  # noqa: E402
import statefile  # noqa: E402

# Injected by configure().
STATE = None
paths = None              # set by server.py: paths.py, where what grows is kept
WORKSPACE = None
push_record = None      # project -> {"repo", "host", "how"} or None
token_helper = None     # (project, uid) -> the credential helpers, the acting account's first
parse_url = None        # forges.parse
host_of = None          # forges.host_of: the real host behind an ssh alias
git_env = None          # projects._git_env: the environment every git job gets
# (project, {branch: commit}, uid) after a push that landed: what a space's
# environments deploy on a push. None in a module test.
after_push = None

VERBS = ("push", "fetch", "pull", "ls-remote")
FLAGS = frozenset({"-u", "--set-upstream", "--tags", "--follow-tags", "--delete", "-d",
                   "--dry-run", "-n", "--prune", "-p", "--all", "--force-with-lease",
                   "--ff-only", "--rebase", "--no-rebase", "--heads", "--porcelain",
                   "-v", "--verbose", "-q", "--quiet"})
# How a pull joins what it fetched to the branch: the node's half, so these
# never reach the controller's git.
PULL_ONLY = frozenset({"--ff-only", "--rebase", "--no-rebase"})
ARG = re.compile(r"[A-Za-z0-9._/:+~^@-]+")
OID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
REMOTE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
MAX_REFS = 50000
TIMEOUT = 170
# The programs a local remote runs on its side, with that repository's hooks
# and command-running config off: it is on the share, so it may be a
# repository a session made for the purpose.
PACK = ("git -c core.hooksPath=/dev/null -c core.fsmonitor=false -c core.alternateRefsCommand="
        " -c receive.denyCurrentBranch=refuse -c receive.autogc=false -c gc.auto=0 {}")


class Refused(Exception):
    """A sentence for the person who asked: why it did not run."""


def configure(*, state, workspace, push_record, token_helper, parse_url, host_of, git_env):
    globals().update(STATE=Path(state), WORKSPACE=Path(workspace), push_record=push_record,
                     token_helper=token_helper, parse_url=parse_url, host_of=host_of,
                     git_env=git_env)


# ---- reading the tree, as files --------------------------------------------

def ref_ok(name):
    """git check-ref-format's rules, for a name read out of somebody's tree,
    held to ASCII and without a double quote, so it can be written into a
    config file and sorted into packed-refs as bytes."""
    if (not isinstance(name, str) or not name.startswith("refs/") or len(name) > 255
            or not name.isascii() or name.endswith(("/", ".", ".lock"))):
        return False
    if ".." in name or "@{" in name or "//" in name or '"' in name:
        return False
    if any(c in name for c in " ~^:?*[\\\x7f") or any(ord(c) < 32 for c in name):
        return False
    return all(part and not part.startswith(".") and not part.endswith(".lock")
               for part in name.split("/")[1:])


def _wanted(name):
    return name.startswith(("refs/heads/", "refs/tags/", "refs/remotes/")) and ref_ok(name)


def _tree(project, cwd):
    """(common, gitdir) for the working tree `cwd` is in: the project's .git,
    and for a worktree its own directory under .git/worktrees."""
    root = (WORKSPACE / project).resolve()
    common = WORKSPACE / project / ".git"
    if common.is_symlink() or not common.is_dir():
        raise Refused(f"{project} is not a git repository")
    common = common.resolve()
    top = Path(cwd).resolve()
    stop = WORKSPACE.resolve()
    while not (top / ".git").exists() and not (top / ".git").is_symlink():
        if top in (stop, top.parent):
            raise Refused("this directory is not inside a git working tree")
        top = top.parent
    objects = (common / "objects").resolve()
    if objects.parent != common:
        raise Refused(f"{project}'s .git/objects is not a directory of its own")
    if top == root:
        return common, common
    dotgit = top / ".git"
    try:
        line = "" if dotgit.is_symlink() or not dotgit.is_file() else dotgit.read_text(errors="replace").strip()
    except OSError:
        line = ""
    if not line.startswith("gitdir: "):
        raise Refused("this worktree's .git does not name its repository")
    gd = Path(line[len("gitdir: "):].strip())
    gd = (gd if gd.is_absolute() else top / gd).resolve()
    if gd.parent != common / "worktrees" or not gd.is_dir():
        raise Refused(f"this worktree does not belong to {project}'s repository")
    return common, gd


def _said(path, most=64 << 10):
    """A small file of a tree's, as text: a plain file read to `most` bytes,
    and OSError for anything else. The tree is its sessions' to write, on a
    machine that is the controller too as it stands: a link there led this
    account's read elsewhere, and a pipe held it for good."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise OSError(errno.EINVAL, "not a plain file")
        return f.read(most).decode(errors="replace")


def _own_objects(common):
    """The repository's objects folder, refused where it borrows another's:
    git follows a list of folders kept in it (objects/info/alternates), and a
    session that wrote one there had this account read, and push, commits
    of a space it cannot open."""
    common = Path(common)
    for name in ("alternates", "http-alternates"):
        f = common / "objects" / "info" / name
        if not os.path.lexists(f):
            continue
        try:
            there = [ln.strip() for ln in _said(f).splitlines() if ln.strip() and not ln.startswith("#")]
        except OSError:
            there = [str(f)]
        if there:
            raise Refused("this repository borrows its objects from another folder (.git/objects/info/alternates), which is not read "
                          "from here: git repack -a -d in it, then remove that file, makes it whole")
    return common / "objects"


def head(gitdir):
    """The branch HEAD names, as refs/heads/<name>, or the commit it holds."""
    try:
        v = _said(Path(gitdir) / "HEAD").strip()
    except OSError:
        raise Refused("the repository has no HEAD") from None
    if v.startswith("ref: ") and v[5:].strip().startswith("refs/heads/") and ref_ok(v[5:].strip()):
        return v[5:].strip()
    if OID.fullmatch(v):
        return v
    raise Refused("the repository's HEAD is neither a branch nor a commit")


def refs(common):
    """{refname: object id} for the branches, tags and remote-tracking refs,
    loose over packed, the way git reads them. Symbolic refs are left out."""
    common = Path(common)
    out = {}
    packed = common / "packed-refs"
    try:
        if packed.is_file() and not packed.is_symlink():
            if packed.stat().st_size > 64 << 20:
                raise Refused("this repository's packed-refs is too large for the relay to read")
            for line in packed.read_text(errors="replace").splitlines():
                if not line or line[0] in "#^":
                    continue
                oid, _, name = line.partition(" ")
                if OID.fullmatch(oid) and _wanted(name):
                    out[name] = oid
    except OSError:
        pass
    for sub in ("heads", "tags", "remotes"):
        for dirpath, _dirs, files in os.walk(common / "refs" / sub):
            for fn in files:
                p = Path(dirpath) / fn
                name = p.relative_to(common).as_posix()
                if p.is_symlink() or not _wanted(name):
                    continue
                try:
                    v = _said(p, 256).strip()
                except OSError:
                    continue
                if OID.fullmatch(v):
                    out[name] = v
                if len(out) > MAX_REFS:
                    raise Refused("this repository has more refs than the relay reads")
    return out


def _env():
    base = git_env() if git_env else dict(os.environ)
    env = {k: v for k, v in base.items()
           if not k.startswith(("GIT_CONFIG", "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX",
                                "GIT_OBJECT", "GIT_ALTERNATE", "GIT_NAMESPACE",
                                "GIT_COMMON_DIR", "GIT_CEILING", "GIT_PROTOCOL"))
           and k not in ("DASHBOARD_AUTH", "GIT_ASKPASS", "SSH_ASKPASS")}
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def config(common):
    """The tree's .git/config as data, {key: [values]}, read by git's own
    parser in --file mode with includes off: nothing in it is followed or
    run, and only a handful of keys are ever looked at."""
    f = Path(common) / "config"
    if f.is_symlink() or not f.is_file():
        return {}
    try:
        r = subprocess.run(["git", "config", "--file", str(f), "--no-includes", "--null", "--list"],
                           capture_output=True, timeout=20, check=False, cwd=str(STATE), env=_env())
    except (OSError, subprocess.SubprocessError):
        raise Refused("the repository's config cannot be read") from None
    out = {}
    for entry in r.stdout.decode(errors="replace").split("\0"):
        key, _, value = entry.partition("\n")
        if key:
            out.setdefault(key, []).append(value)
    return out


def _last(cfg, key):
    vals = cfg.get(key) or []
    return vals[-1] if vals else ""


# ---- where a remote may point --------------------------------------------

def address(project, name, url):
    """("net", url) for an address that takes credentials, ("local", path)
    for a repository on the projects share; Refused for anything else."""
    url = (url or "").strip()
    if not url or url.startswith("-") or any(c.isspace() or ord(c) < 32 for c in url):
        raise Refused(f"remote {name} has an address the relay will not use")
    got = parse_url(url)
    if got:
        rec = push_record(project)
        if isinstance(rec, dict) and rec.get("repo"):
            host = (host_of(url) or got["host"] or "").lower()
            want = (rec.get("host") or "").lower()
            if not want:
                # Fail CLOSED on a credential boundary. The address in the
                # tree is a session's to rewrite, so the host is half of what
                # says this remote is the one the rights were granted on:
                # without it, a matching path at any host in the world would
                # be handed the project's token. Both places that grant rights
                # record a host, so this is an old record rather than a
                # reachable state, and re-granting is one press.
                raise Refused(
                    f"{project}'s push rights name a repository but not a host, so the relay "
                    "cannot tell this remote from one with the same path somewhere else. "
                    "Re-grant them in the space's remote dialog, which records both")
            if got["path"].lower() != str(rec["repo"]).lower() or host != want:
                raise Refused(
                    f"remote {name} points at {got['host']}/{got['path']}, but {project}'s push rights "
                    f"were granted on {rec.get('host') or 'its host'}/{rec['repo']}, and the controller's "
                    "credentials reach only that repository. A public remote needs none: fetch it with "
                    "plain git on the node; a private one that is another space here is read by "
                    f"adding that space to {project}'s Reads, then from /workspace/NAME in a new session")
        return "net", url
    path = url[len("file://"):] if url.startswith("file://") else url
    if path.startswith("/"):
        p = Path(path).resolve()
        # The caller's own project or a worktree of it, and no other: a
        # local remote naming another project fetched its history into this
        # one and pushed refs into it, as the controller, around the rule
        # that a session sees its own project only (the audit of 26 Sep).
        own = [(WORKSPACE / project).resolve(), (WORKSPACE / ".worktrees" / project).resolve()]
        mine = any(p == o or o in p.parents for o in own)
        root = WORKSPACE.resolve()
        on_share = root in p.parents
        bare = (p / "HEAD").is_file() and not (p / ".git").exists()
        # A bare repository the share hosts (a project's origin with no
        # forge) is anybody's to push to; a working tree is a project's,
        # and so is anything inside one.
        inside_tree = any((a / ".git").exists() for a in [p, *p.parents] if root in a.parents)
        if on_share and (mine or (bare and not inside_tree)):
            return "local", str(p)
        if on_share and inside_tree:
            raise Refused(f"remote {name} is another space's repository on the share: a session reaches "
                          f"its own space and its worktrees only")
        raise Refused(f"remote {name} is a local path that is not a repository on the spaces share")
    raise Refused(f"remote {name}'s address is not https, ssh or a repository on the spaces share")


# ---- the controller's own repository ---------------------------------------

def _q(value):
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _atomic(path, text):
    """All of `text` or none of it, through statefile.write_text."""
    statefile.write_text(path, text)


def _base():
    base = paths.of("gitrelay") if paths else STATE / "gitrelay"
    base.mkdir(parents=True, exist_ok=True)
    os.chmod(base, 0o700)
    (base / "no-hooks").mkdir(exist_ok=True)
    return base


def _shadow(project, sha256):
    base = _base()
    d = base / (f"{project}.sha256.git" if sha256 else f"{project}.git")
    if not (d / "HEAD").is_file() or not (d / "objects").is_dir():
        shutil.rmtree(d, ignore_errors=True)
        r = subprocess.run(["git", "init", "--bare", "--quiet",
                            *(["--object-format=sha256"] if sha256 else []), str(d)],
                           capture_output=True, text=True, timeout=30, check=False,
                           cwd=str(base), env=_env())
        if r.returncode:
            raise Refused(f"the controller could not make its copy of {project}'s repository: "
                          f"{(r.stderr or '').strip()[:200]}")
    return d


def _write_config(d, project, sha256, name, kind, url, upstreams, uid=""):
    lines = ["[core]", f"\trepositoryformatversion = {1 if sha256 else 0}", "\tbare = true",
             f"\thooksPath = {_q(STATE / 'gitrelay' / 'no-hooks')}", "\tfsmonitor = false"]
    if sha256:
        lines += ["[extensions]", "\tobjectformat = sha256"]
    lines += ["[gc]", "\tauto = 0", "[maintenance]", "\tauto = false",
              "[fetch]", "\trecurseSubmodules = false",
              '[protocol "ext"]', "\tallow = never",
              "[credential]", '\thelper = ""']
    for helper in (token_helper(project, uid) if kind == "net" else []):
        lines.append(f"\thelper = {_q(helper)}")
    lines += [f'[remote "{name}"]', f"\turl = {_q(url)}",
              f"\tfetch = {_q(f'+refs/heads/*:refs/remotes/{name}/*')}",
              "\tfollowRemoteHEAD = never"]
    if kind == "local":
        lines += [f"\tuploadpack = {_q(PACK.format('upload-pack'))}",
                  f"\treceivepack = {_q(PACK.format('receive-pack'))}"]
    for branch, merge in sorted(upstreams.items()):
        lines += [f'[branch "{branch}"]', f"\tremote = {_q(name)}", f"\tmerge = {_q(merge)}"]
    _atomic(d / "config", "\n".join(lines) + "\n")


def _mirror(d, common, tree_refs, head_ref):
    """The tree's refs and HEAD, as the controller's copy's own, and its
    objects borrowed through alternates rather than copied."""
    shutil.rmtree(d / "refs", ignore_errors=True)
    for sub in ("heads", "tags"):
        (d / "refs" / sub).mkdir(parents=True, exist_ok=True)
    # Byte order, which the sorted trait promises: every name is ASCII.
    _atomic(d / "packed-refs", "# pack-refs with: sorted \n"
            + "".join(f"{tree_refs[n]} {n}\n" for n in sorted(tree_refs)))
    _atomic(d / "HEAD", f"ref: {head_ref}\n" if head_ref.startswith("refs/") else f"{head_ref}\n")
    info = d / "objects" / "info"
    info.mkdir(parents=True, exist_ok=True)
    _atomic(info / "alternates", f"{_own_objects(common)}\n")


def _git(d, *args, stdin=None, timeout=TIMEOUT):
    try:
        r = subprocess.run(["git", f"--git-dir={d}", *args], cwd=str(d), input=stdin,
                           capture_output=True, timeout=timeout, check=False, env=_env())
    except subprocess.TimeoutExpired:
        return {"code": 124, "out": "", "err": f"git {args[0]} took longer than {timeout} seconds\n"}
    except OSError as e:
        return {"code": 1, "out": "", "err": f"{e}\n"}
    return {"code": r.returncode, "out": r.stdout.decode(errors="replace"),
            "err": r.stderr.decode(errors="replace")}


def _landed(d, name, flags, pos, head_ref):
    """{remote ref: commit} when the remote holds everything a push named,
    read from the remote itself, else None. A push cut at its time limit may
    have been taken already: the remote answers before git's own last words
    arrive. Only a push of named branches or the one HEAD is on is judged;
    one that deletes, or takes every branch or tag, is not."""
    if {"--all", "--tags", "--follow-tags", "--delete", "-d"} & set(flags):
        return None
    want = {}
    for s in pos[1:] or ["HEAD"]:
        src, sep, dst = s.removeprefix("+").partition(":")
        if sep and not src:
            return None
        src = src or "HEAD"
        dst = dst if sep and dst not in ("", "HEAD") else src
        if dst == "HEAD":
            dst = head_ref
        if not dst.startswith("refs/"):
            dst = f"refs/heads/{dst}"
        got = _git(d, "rev-parse", "--verify", "--quiet", f"{src}^{{commit}}", timeout=30)
        oid = got["out"].strip()
        if got["code"] != 0 or not OID.fullmatch(oid) or not ref_ok(dst):
            return None
        want[dst] = oid
    there = _git(d, "ls-remote", name, *sorted(want), timeout=60)
    if there["code"] != 0:
        return None
    have = dict(reversed(line.split("\t", 1)) for line in there["out"].splitlines() if "\t" in line)
    if any(have.get(ref) != oid for ref, oid in want.items()):
        return None
    for ref, oid in want.items():
        if ref.startswith("refs/heads/"):
            _git(d, "update-ref", f"refs/remotes/{name}/{ref[len('refs/heads/'):]}", oid, timeout=30)
    return want


def _shadow_refs(d):
    """The copy's refs after git ran, symbolic ones left out as they are in
    refs(): a fetch may point <remote>/HEAD at a branch, and moving that
    through the tree's own symbolic ref would move the branch twice."""
    r = _git(d, "for-each-ref", "--format=%(objectname) %(refname) %(symref)", timeout=60)
    out = {}
    for line in r["out"].splitlines():
        oid, _, rest = line.partition(" ")
        name, _, symref = rest.partition(" ")
        if OID.fullmatch(oid) and _wanted(name) and not symref.strip():
            out[name] = oid
    return out


def _upstreams(cfg, name):
    """{branch: merge ref} for the tree's branches whose upstream is `name`."""
    out = {}
    for key, vals in cfg.items():
        if key.startswith("branch.") and key.endswith(".remote") and vals and vals[-1] == name:
            branch = key[len("branch."):-len(".remote")]
            merge = _last(cfg, f"branch.{branch}.merge")
            if ref_ok(f"refs/heads/{branch}") and ref_ok(merge):
                out[branch] = merge
    return out


@contextlib.contextmanager
def _lock(project):
    f = open(_base() / f"{project}.lock", "w")
    try:
        deadline = time.monotonic() + 30
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise Refused("another git operation on this space is still running") from None
                time.sleep(0.2)
        yield
    finally:
        f.close()


@contextlib.contextmanager
def _handover(common, make=False):
    """A descriptor on the folder of the tree's .git that fetched objects are
    handed over in, itself and never where a link at its name leads."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    top = os.open(common, flags)
    try:
        if make:
            with contextlib.suppress(FileExistsError):
                os.mkdir("bb-relay", dir_fd=top)
        fd = os.open("bb-relay", flags, dir_fd=top)
    finally:
        os.close(top)
    try:
        yield fd
    finally:
        os.close(fd)


def _old_bundles(common):
    with contextlib.suppress(OSError), _handover(common) as fd:
        for name in os.listdir(fd):
            if name.endswith(".bundle") and time.time() - os.stat(name, dir_fd=fd, follow_symlinks=False).st_mtime > 3600:
                os.unlink(name, dir_fd=fd)


def _lfs(root):
    with contextlib.suppress(OSError):
        return "filter=lfs" in _said(root / ".gitattributes", 1 << 20)
    return False


# ---- the verbs --------------------------------------------------------------

def run(project, cwd, verb, args, scan=True, uid="", token_why="", workflows=True, only=None):
    """{code, out, err, apply?} for one relayed verb, or {error} when it
    was refused before any git ran. A push is read for secrets first
    (pushscan): `scan` True holds one with findings ({held: [...]},
    no push), "only" answers {held: [...]} and pushes nothing, and False
    pushes what a person has read and approved. `uid`: whose work it is,
    whose own token is asked first. `token_why`: what keeps the
    person's token from being used now (gitcreds.usable), refused after the
    address's own refusals where the remote would need one (https).
    `workflows` False refuses a push that changes a CI workflow file.
    A held answer says what was read as `read` ({ref: commit}); `only`
    given back with the approved push refuses it where any of those has
    moved since, so what goes is what a person was shown."""
    try:
        return _run(project, cwd, verb, [str(a) for a in args], scan=scan, uid=uid, token_why=token_why,
                    workflows=workflows, only=only)
    except Refused as e:
        return {"error": str(e)}


def tree_refs(project, cwd):
    """(head, main, branches) for the working tree a relayed verb would run
    in: the branch it is on, which of main or master this repository has, and
    the branches it holds.

    The tree matters, not the project: a session works in a worktree as
    readily as in the project directory, and its HEAD lives in that
    worktree's own directory. Reading the project's HEAD instead would judge
    a push against a branch nobody was standing on.
    """
    common, gitdir = _tree(project, cwd)
    have = refs(common)
    local = {r[len("refs/heads/"):] for r in have if r.startswith("refs/heads/")}
    here = head(gitdir).removeprefix("refs/heads/")
    return here, next((b for b in ("main", "master") if b in local), "main"), local


def protected(project, cwd):
    """The branch names a session's push is held back from unless the space's
    policy allows the default branch: main and master always, and what the
    remote's own HEAD names where the tree records it.

    Both names, whichever the tree holds: the tree is the session's to write,
    and "the first of main and master among its local branches" let a session
    on a repository whose default is master make a branch called main and
    push master. What the tree records of the remote's HEAD only ever adds a
    name here, so rewriting it lifts nothing.
    """
    names = {"main", "master"}
    try:
        common, _ = _tree(project, cwd)
        for remote in sorted((common / "refs" / "remotes").iterdir())[:16]:
            f = remote / "HEAD"
            if f.is_file() and not f.is_symlink():
                v = f.read_text(errors="replace").strip()
                pre = f"ref: refs/remotes/{remote.name}/"
                if v.startswith(pre) and len(v) < 300:
                    names.add(v[len(pre):])
    except (OSError, Refused):
        pass
    return names


def odd_dest(dest):
    """Whether a push's destination names a ref by a path the policy does not
    read: `heads/main` and `refs/remotes/x` resolve on the remote to refs a
    plain branch name never spells, so they are refused rather than judged."""
    return dest.startswith(("heads/", "remotes/", "tags/")) or (
        dest.startswith("refs/") and not dest.startswith(("refs/heads/", "refs/tags/")))


def tree_tags(project, cwd):
    """The tags the tree a relayed verb would run in holds: a push naming one
    is a tag's, and is refused as one rather than as a branch the tree lacks.
    """
    common, _ = _tree(project, cwd)
    return {r[len("refs/tags/"):] for r in refs(common) if r.startswith("refs/tags/")}


def push_plan(args, head):
    """What a push would WRITE on the remote, read off its arguments.

        {"dests": [branch, ...], "deletes": [branch, ...],
         "every": bool, "tags": bool}

    The policy is about refs, not about verbs: "a session may push its
    branch" has to be judged against the ref the push would land on, and until
    this existed the only thing looked at was whether the word `main` appeared
    anywhere in the arguments. Everything else went through, so a session could
    write another branch or delete one while the setting said its own branch.

    git's own reading, kept deliberately narrow: the first positional is the
    remote and the rest are refspecs, a refspec's destination is the half after
    the colon, ":name" and --delete both remove, and no refspec at all means
    the branch HEAD is on, which is what push.default gives for `simple` and
    `current` alike. A leading + forces and is stripped for the comparison,
    since forcing your own branch is a push and forcing somebody else's is the
    thing being refused either way.
    """
    flags = [a for a in args if a in FLAGS]
    pos = [a for a in args if a not in FLAGS]
    specs = pos[1:]                      # pos[0] is the remote
    plan = {"dests": [], "deletes": [], "every": "--all" in flags,
            "tags": bool({"--tags", "--follow-tags"} & set(flags))}
    dashd = bool({"--delete", "-d"} & set(flags))

    def short(r):
        return r.removeprefix("refs/heads/")

    for s in specs:
        s = s[1:] if s.startswith("+") else s
        src, sep, dst = s.partition(":")
        if dashd:
            # `--delete X` takes the ref plainly, and `--delete a:b` is not a
            # thing git accepts, so the source half is the name either way.
            plan["deletes"].append(short(src or dst))
        elif sep and not src:
            plan["deletes"].append(short(dst))               # ":name" removes it
        else:
            d = short(dst if sep else src)
            plan["dests"].append(head if d in ("", "HEAD") else d)
    if not specs and not plan["every"] and not plan["tags"]:
        plan["dests"].append(head)
    return plan


def bad_args(args):
    """Why these arguments are refused, or "" when they are not: remote names
    and refspecs by shape, and a short list of plain flags by name. git takes
    options that run a program, so everything else stops here."""
    for a in args:
        a = str(a)
        if a in FLAGS:
            continue
        if a.startswith("-"):
            return (f"aerie git: '{a}' is not accepted: only remote names, refspecs and a few "
                    "plain flags reach the controller's git")
        if not ARG.fullmatch(a):
            return f"aerie git: '{a}' is not a remote name or refspec"
    return ""


# Where the remote's own tips are fetched for a push's guards: outside what
# the tree and the copy carry between them (_wanted), so never written back.
BASE_NS = "refs/aerie-base"
# The most refs one push's guards read; a push of more is named in parts.
MAX_PUSHED = 200
# The most commits of a push whose own added lines are read, the newest.
HISTORY_READ = 500


def _commit(d, rev):
    """The commit `rev` names in the controller's copy, or "": a branch, a
    tag, an id or any expression git takes."""
    got = _git(d, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}", timeout=30)
    oid = got["out"].strip()
    return oid if got["code"] == 0 and OID.fullmatch(oid) else ""


def _pushed(d, flags, pos, head_ref, branch):
    """[(source commit, destination ref)] for what a push writes, each
    source resolved in the controller's copy. A source is whatever git
    takes there (a branch, a tag, an id, work~0): one this could not turn
    into a commit used to be passed over, and a push so written went out
    with nothing of it read. It is refused now."""
    out = []
    if {"--delete", "-d"} & set(flags):
        return out                                           # takes branches away and sends nothing
    specs = [a for a in pos[1:]]
    for s in specs:
        src, sep, dst = s.removeprefix("+").partition(":")
        if sep and not src:
            continue                                         # ":name" takes a branch away and sends nothing
        src = src or "HEAD"
        dst = dst if sep and dst not in ("", "HEAD") else src
        if dst == "HEAD":
            dst = head_ref
        if not dst.startswith("refs/"):
            dst = f"refs/heads/{dst}"
        oid = _commit(d, src)
        if not oid:
            raise Refused(f"aerie git push: '{src}' names no commit in this repository, so what it would send cannot be read")
        if not ref_ok(dst):
            raise Refused(f"aerie git push: '{dst.removeprefix('refs/heads/')}' is not a branch to push to: say it by name, "
                          "as in SOURCE:BRANCH")
        out.append((oid, dst))
    if not specs and "--all" in flags:
        heads = _git(d, "for-each-ref", "--format=%(objectname) %(refname)", "refs/heads", timeout=60)
        for line in heads["out"].splitlines():
            oid, _, ref = line.partition(" ")
            if OID.fullmatch(oid) and ref_ok(ref):
                out.append((oid, ref))
    elif not specs:
        oid = _commit(d, "HEAD")
        if oid and branch:
            out.append((oid, f"refs/heads/{branch}"))
    if {"--tags", "--follow-tags"} & set(flags):
        tags = _git(d, "for-each-ref", "--format=%(refname)", "refs/tags", timeout=60)
        for ref in tags["out"].splitlines():
            oid = _commit(d, ref) if ref_ok(ref) else ""
            if oid:
                out.append((oid, ref))
    if len(out) > MAX_PUSHED:
        raise Refused(f"aerie git push: this would write {len(out)} branches and tags, more than is read before one "
                      f"push ({MAX_PUSHED}): push them by name, some at a time")
    return out


def _push_ranges(d, name, pushed):
    """(base, src) for each ref a push writes (`pushed`, from _pushed): what it sends, against what
    the remote holds there now, as the remote itself says (ls-remote), else
    the remote's main, else nothing (git's empty tree).

    Nothing of it is read from the tree. The base was the tree's own
    remote-tracking ref, a plain file a session writes: set to the commit
    being pushed, it made the range empty, and with no range nothing was
    read, so a push went out past the hold for what looks like a secret and
    past a space that keeps sessions from changing its CI workflows. A base
    the remote names that this copy does not have yet is fetched into a
    place of the guards' own; one that cannot be had refuses the push, and
    so does a remote that will not say what it holds: a push whose range
    cannot be made is not passed unread."""
    if not pushed:
        return []
    # ...its default branch, as it names it itself, then the two usual names.
    mains = ("HEAD", "refs/heads/main", "refs/heads/master")
    there = _git(d, "ls-remote", name, *sorted({ref for _, ref in pushed} | set(mains)), timeout=60)
    if there["code"] != 0:
        raise Refused(f"aerie git push: {name} did not say what it holds, so what this push would add to it cannot be read: "
                      + (there["err"].strip().splitlines() or ["git ls-remote failed"])[-1][:200])
    have = dict(reversed(line.split("\t", 1)) for line in there["out"].splitlines() if "\t" in line)
    empty, out = "", []
    for n, (src, ref) in enumerate(pushed):
        at = next((r for r in (ref, *mains) if OID.fullmatch(have.get(r, ""))), "")
        base = have.get(at, "")
        if base and not _commit(d, base):
            # The remote's, and not here yet (somebody else's push): fetched
            # by its name into the guards' own place, never the tree's.
            _git(d, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", name, f"+{at}:{BASE_NS}/{n}", timeout=TIMEOUT)
            if not _commit(d, base):
                raise Refused(f"aerie git push: what {name} holds at {'its default branch' if at == 'HEAD' else at.removeprefix('refs/heads/')} could not be read "
                              "here, so what this push would add to it cannot be told: aerie git fetch, then push again")
        if not base:
            if not empty:
                e = _git(d, "hash-object", "-t", "tree", "/dev/null", timeout=30)
                empty = e["out"].strip() if e["code"] == 0 else ""
            if not empty:
                raise Refused("aerie git push: git could not name its empty tree, so a first push cannot be read")
            base = empty
        if base != src:
            out.append((base, src))
    return out


# What a git host runs as CI: a push that changes one runs whatever it says
# with the repository's secrets, so it is the project's to allow.
WORKFLOW_PATHS = (".github/workflows/", ".gitea/workflows/", ".forgejo/workflows/", ".gitlab-ci.yml")


def _workflow_files(d, ranges):
    """The CI workflow files a push would change, read in the shadow
    repository over the ranges _push_ranges made. A diff git cannot make
    refuses the push: counted as none, it let the push through unread."""
    hit = []
    for base, src in ranges:
        r = _git(d, "diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--name-only", base, src, timeout=120)
        if r["code"] != 0:
            raise Refused("aerie git push: what this push changes could not be listed, so whether it changes CI workflow "
                          "files cannot be told: " + (r["err"].strip().splitlines() or ["git diff failed"])[-1][:200])
        hit += [f for f in r["out"].splitlines() if f.startswith(WORKFLOW_PATHS[:3]) or f == WORKFLOW_PATHS[3]]
    return sorted(set(hit))


def _scan(d, project, ranges):
    """The findings a push would send that nobody has okayed (pushscan): the
    added lines of each ref it writes, over the ranges _push_ranges made
    (against what the remote holds there now, else its main, else nothing).
    Read in the shadow repository, so nothing the tree's config names runs.
    A diff git cannot make refuses the push: counted as nothing to flag, it
    let the push through unread. A line okayed before is not counted toward
    the most that is read, so a list that stops there (pushscan.capped) is
    all lines nobody has read."""
    found, known = [], pushscan.okayed(project)
    for base, src in ranges:
        r = _git(d, "diff", "--no-ext-diff", "--no-textconv", "--no-color", "--no-renames", "-U0",
                 "--diff-filter=AM", base, src, timeout=120)
        if r["code"] != 0:
            raise Refused("aerie git push: what this push adds could not be read before it goes: "
                          + (r["err"].strip().splitlines() or ["git diff failed"])[-1][:200])
        found += pushscan.scan(r["out"][:20_000_000], known)
        # ...and each commit's own added lines: the two ends alone do not
        # show a line one commit of the push added and a later one took out,
        # which goes to the remote in its history all the same. The newest
        # of them, to a count; where git cannot say in time the ends stand.
        each = _git(d, "log", "--no-ext-diff", "--no-textconv", "--no-color", "--no-renames", "-U0", "--diff-filter=AM",
                    "--format=", "-p", f"--max-count={HISTORY_READ}", src, *(["--not", base] if _commit(d, base) else []),
                    timeout=120)
        if each["code"] == 0:
            found += pushscan.scan(each["out"][:20_000_000], known)
    seen, uniq = set(), []
    for f in found:
        if f["key"] not in seen:
            seen.add(f["key"])
            uniq.append(f)
    return pushscan.fresh(project, uniq)[:pushscan.MAX_FINDINGS]


def _run(project, cwd, verb, args, scan=True, uid="", token_why="", workflows=True, only=None):
    if verb not in VERBS:
        raise Refused(f"aerie git takes {', '.join(VERBS)} or policy; plain git does everything else")
    why = bad_args(args)
    if why:
        raise Refused(why)
    flags = [a for a in args if a in FLAGS]
    pos = [a for a in args if a not in FLAGS]
    common, gitdir = _tree(project, cwd)
    if (common / "reftable").exists():
        raise Refused("this repository keeps its refs in reftable, which the relay does not read")
    cfg = config(common)
    head_ref = head(gitdir)
    tree_refs = refs(common)
    sha256 = (_last(cfg, "extensions.objectformat").lower() == "sha256"
              or any(len(v) == 64 for v in tree_refs.values()))
    branch = head_ref[len("refs/heads/"):] if head_ref.startswith("refs/heads/") else ""
    name = pos[0] if pos else (_last(cfg, f"branch.{branch}.remote") if branch else "") or "origin"
    if not REMOTE.fullmatch(name):
        raise Refused(f"'{name}' is not the name of a remote: name one the repository has, such as origin")
    url = _last(cfg, f"remote.{name}.url")
    if not url:
        raise Refused(f"this repository has no remote named {name}")
    kind, where = address(project, name, url)
    if verb == "push" and _lfs(WORKSPACE / project):
        raise Refused("this repository stores files with Git LFS, whose uploads run as a hook the "
                      "relay does not run: push it from the Git view")
    # A remote that takes a token, and none usable now (the person
    # signed out everywhere, their store locked, nobody's token given): said
    # here, after the address's own refusals, before git asks and fails worse.
    if token_why and kind == "net" and str(where).lower().startswith(("http://", "https://")):
        raise Refused(token_why)
    merge_ref = ""
    if verb == "pull":
        if len(pos) > 2:
            raise Refused("aerie git pull takes a remote and at most one branch")
        if len(pos) == 2:
            merge_ref = f"refs/remotes/{name}/{pos[1]}"
        elif not branch:
            raise Refused("HEAD is not on a branch: name the one to pull, as in aerie git pull origin main")
        else:
            up = _last(cfg, f"branch.{branch}.merge")
            if not up.startswith("refs/heads/"):
                raise Refused(f"{branch} has no upstream to pull: name it, as in aerie git pull {name} {branch}")
            merge_ref = f"refs/remotes/{name}/{up[len('refs/heads/'):]}"
        if not ref_ok(merge_ref):
            raise Refused(f"'{merge_ref}' is not a branch name git accepts")
    with _lock(project):
        d = _shadow(project, sha256)
        _write_config(d, project, sha256, name, kind, where, _upstreams(cfg, name), uid)
        _mirror(d, common, tree_refs, head_ref)
        _old_bundles(common)
        net = [f for f in flags if f not in PULL_ONLY]
        if verb == "ls-remote":
            return _git(d, "ls-remote", *net, name, *pos[1:])
        # What the push would add to the remote, worked out once for both
        # guards from the remote's own word and the controller's copy.
        pushed = _pushed(d, flags, pos, head_ref, branch) if verb == "push" and (scan or not workflows or only is not None) else []
        read = {ref: oid for oid, ref in pushed}
        if only is not None and read != {str(k): str(v) for k, v in only.items()}:
            # Approved for the commits a person was shown, and the branch
            # has moved since: what would go now is something nobody read.
            raise Refused("aerie git push: what this push would send has changed since it was read and approved; "
                          "push again and it is read again")
        ranges = _push_ranges(d, name, pushed) if scan or not workflows else []
        if verb == "push" and not workflows:
            changed = _workflow_files(d, ranges)
            if changed:
                raise Refused(f"this push changes CI workflow files ({', '.join(changed[:4])}), and this space "
                              "does not let a session change them (Permissions, On the git host: Change CI "
                              "workflow files); push without them, or ask its owner to turn it on")
        if verb == "push" and scan:
            # Read before it goes: what nobody has okayed holds it.
            found = _scan(d, project, ranges)
            if scan == "only":
                return {"held": found, "read": read}
            if found:
                return {"code": 1, "out": "", "err": "", "held": found, "read": read}
        if verb == "push" and len(pos) <= 1 and branch and not _last(cfg, f"branch.{branch}.merge") \
                and not any(f in net for f in ("--all", "--tags", "--delete", "-d")):
            # A branch never pushed: its first push names it and sets its
            # upstream, as push.autoSetupRemote would, rather than
            # git's refusal with a hint about a setting.
            pos = [(pos[:1] or [name])[0], branch]
            net = [*net, "-u"]
            flags = [*flags, "-u"]
        if verb == "push":
            r = _git(d, "push", *net, name, *pos[1:])
        elif verb == "fetch":
            r = _git(d, "fetch", *net, name, *pos[1:])
        else:
            r = _git(d, "fetch", *net, name)
        dry = verb == "push" and ("--dry-run" in flags or "-n" in flags)
        if verb == "push" and r["code"] == 124 and not dry:
            # Cut at the time limit: the remote says whether it took it.
            if _landed(d, name, flags, pos, head_ref):
                r = {"code": 0, "out": "", "err": f"git push gave no answer in {TIMEOUT} seconds, and "
                     f"{name} holds what it sent: the push landed\n"}
            else:
                r["err"] += (f"{name} does not hold all of what it sent: aerie git ls-remote {name} says "
                             "what is there, and the push can be given again\n")
        if r["code"] != 0 or dry:
            return r
        after = _shadow_refs(d)
        if verb == "push" and after_push:
            # The branches the push wrote, at the commit each now has there.
            landed = {b: after[f"refs/remotes/{name}/{b}"] for b in push_plan([*flags, *pos], branch)["dests"]
                      if f"refs/remotes/{name}/{b}" in after}
            if landed:
                try:
                    after_push(project, landed, uid)
                except Exception as e:                                       # noqa: BLE001
                    print(f"[gitrelay] after the push of {project}: {type(e).__name__}: {e}", flush=True)
        apply = {}
        changes = [[n, after.get(n, "")] for n in sorted(set(tree_refs) | set(after))
                   if tree_refs.get(n) != after.get(n)]
        # A branch checked out here is the node's to move, with its files:
        # a fetch into it is not carried back.
        kept = [c for c in changes if c[0] != head_ref]
        if len(kept) != len(changes):
            r["err"] += f"not moving {branch}, which is checked out in this tree\n"
        if kept:
            apply["refs"] = kept
        if verb in ("fetch", "pull") and any(v for _, v in kept):
            wanted = [n for n, v in kept if v]
            haves = sorted(set(tree_refs.values()))
            # Written beside the controller's copy, which no session writes
            # in, then put into the tree's .git by the folder itself.
            made = Path(d) / f"{secrets.token_hex(8)}.bundle"
            try:
                b = _git(d, "bundle", "create", "--quiet", str(made), "--stdin",
                         stdin=("\n".join(wanted + [f"^{h}" for h in haves]) + "\n").encode())
                if b["code"] == 0 and made.is_file():
                    with _handover(common, make=True) as fd, open(made, "rb") as src, \
                            os.fdopen(os.open(made.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=fd), "wb") as to:
                        shutil.copyfileobj(src, to, 1 << 20)
                    apply["bundle"] = str(common / "bb-relay" / made.name)
                elif "empty bundle" not in b["err"]:
                    return {"code": 1, "out": r["out"], "err": r["err"] + b["err"]
                            + "the fetched objects could not be handed to this tree\n"}
            except OSError as e:
                return {"code": 1, "out": r["out"], "err": r["err"] + "the fetched objects could not be handed to this tree: "
                        f"{e.strerror or e}\n"}
            finally:
                with contextlib.suppress(OSError):
                    made.unlink()
        if verb == "push" and ("-u" in flags or "--set-upstream" in flags):
            now = _upstreams(config(d), name)
            before = _upstreams(cfg, name)
            ups = [[b, name, m] for b, m in sorted(now.items()) if before.get(b) != m]
            if ups:
                apply["upstream"] = ups
        if verb == "pull":
            if merge_ref not in after:
                return {"code": 1, "out": r["out"],
                        "err": r["err"] + f"{name} has no branch {merge_ref.split('/', 3)[3]}\n"}
            mode = ("ff-only" if "--ff-only" in flags else "rebase" if "--rebase" in flags
                    else "merge" if "--no-rebase" in flags else "")
            apply["merge"] = {"ref": merge_ref, "mode": mode, "branch": branch}
        if apply:
            r["apply"] = apply
        return r
