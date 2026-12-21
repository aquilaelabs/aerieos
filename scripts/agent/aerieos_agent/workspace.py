"""The workspace (docs/nodes.md section 6): a job's source on disk, its artifacts, and the bundle of bb."""
import contextlib
import glob
import hashlib
import inspect
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import threading
import time
from . import release
from .base import (BUNDLE_LIST, BUNDLE_SIG, LIST_MOST, REFUSED, REFUSED_MOST, ROOT_BUNDLE_DIR, ROOT_TOOLS, TOOLS_DIR,
                   dir_at, fs_holds, give_fd, hello_again, log, open_dir, rm_at, safe_extract, write_at)
from .stores import dir_bytes, load_state, tc_root


# How many of root's bundles are kept at most, whatever still runs from
# them: each is about 4 MB, and a session that outlives this many updates of
# its controller is one in a month of them.
BUNDLES_MOST = 40
# A terminal's hooks are written a moment before its session is entered.
BUNDLE_SLACK_S = 300
# One bundle is put in place at a time. A job's thread and the loop may each
# fetch one, and each download lands in a file of its own, is checked there,
# and only then takes the tar's one name under this lock, which is held until
# it is unpacked: the tar that was checked is the tar unpacked, whatever
# another thread was sent meanwhile.
_UNPACK = threading.Lock()

# The store's copy of the bundle, unpacked by a process of the account the
# store is: the tar on its standard input, the store's .bb and the folder's
# name its arguments. Beside itself first and renamed, so a folder of that
# name is a whole bundle; `.bb/current` pointed at it either way. It prints
# "unpacked" when it unpacked one.
_STORE_UNPACK = "import os, shutil, sys, tarfile\n\n\n" + inspect.getsource(safe_extract) + r"""
bbdir, name = sys.argv[1], sys.argv[2]
os.umask(0o022)
into = os.path.join(bbdir, name)
if not os.path.isdir(into):
    new = into + ".new"
    shutil.rmtree(new, ignore_errors=True)
    with tarfile.open(fileobj=sys.stdin.buffer, mode="r|*") as tar:
        safe_extract(tar, new)
    os.chmod(os.path.join(new, "scripts", "aerie"), 0o755)
    for x in ("bb-tty", "bb-work-note", "bb-prompt-relay"):
        try:
            os.chmod(os.path.join(new, "scripts", "dashboard", x), 0o755)
        except OSError:
            pass
    os.rename(new, into)
    print("unpacked")
try:
    tmp = os.path.join(bbdir, ".current.new")
    if os.path.lexists(tmp):
        os.unlink(tmp)
    os.symlink(name, tmp)
    os.replace(tmp, os.path.join(bbdir, "current"))
except OSError:
    pass
"""


def sessions_from(proc="/proc", root=None):
    """What still runs from root's bundles: (when the oldest running session
    was entered, in epoch seconds, or None with none running; the bundle
    folders some process names on its command line). A session's coding
    agent runs its hooks from the bundle that was current when the session
    was entered, by its path, for as long as the session lives; a session
    is the bb-session enter at the head of its view. Read from /proc,
    which an agent that is root sees whole."""
    root = (root or ROOT_BUNDLE_DIR).rstrip("/") + "/"
    try:
        with open(os.path.join(proc, "stat")) as f:
            btime = next(int(line.split()[1]) for line in f if line.startswith("btime "))
        hz = os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, StopIteration):
        return None, set()
    oldest, named = None, set()
    for pid in os.listdir(proc):
        if not pid.isdigit():
            continue
        try:
            with open(os.path.join(proc, pid, "cmdline"), "rb") as f:
                argv = f.read().decode("utf-8", "replace").split("\0")
        except OSError:
            continue
        for a in argv:
            if a.startswith(root):
                named.add(a[len(root):].split("/", 1)[0])
        if not (any(a.rsplit("/", 1)[-1] == "bb-session" for a in argv[:4]) and "enter" in argv[:6]):
            continue
        try:
            with open(os.path.join(proc, pid, "stat")) as f:
                began = btime + int(f.read().rsplit(")", 1)[1].split()[19]) / hz
        except (OSError, ValueError, IndexError):
            continue
        oldest = began if oldest is None else min(oldest, began)
    return oldest, named


def stale_bundles(root, current, oldest=None, named=()):
    """The bundle folders under `root` that nothing can still be running
    from, oldest first. A bundle was current from its folder's time until
    the next one's, so it goes only when the next one arrived before the
    oldest running session was entered and no process names it. The current
    one and the two before it stay whatever runs, as before, and no more
    than BUNDLES_MOST are kept. Kept by count alone (the newest three), a
    session open across three updates of its controller lost the folder its
    hooks run from: each then failed as a program that could not be run,
    which a coding agent passes over, so the session went on with no gate,
    no refused commands and no notices, saying only 'Stop hook failed'."""
    def at(d):
        try:
            return os.path.getmtime(os.path.join(root, d))
        except OSError:
            return 0.0
    try:
        dirs = [d for d in os.listdir(root) if d not in (current, "current") and not d.startswith(".")
                and os.path.isdir(os.path.join(root, d)) and not os.path.islink(os.path.join(root, d))]
    except OSError:
        return []
    dirs.sort(key=at)                                  # oldest first; the current one follows them all
    drop = []
    for i, d in enumerate(dirs):
        if i >= len(dirs) - 2 or d in named:
            continue
        nxt = at(dirs[i + 1])
        if oldest is None or nxt <= oldest - BUNDLE_SLACK_S:
            drop.append(d)
    kept = [d for d in dirs if d not in drop]
    over = len(kept) + 1 - BUNDLES_MOST
    if over > 0:
        drop += kept[:over]
    return sorted(drop, key=at)


# The snapshots this node has fetched, in the cache store: a folder of
# root's own, under a name no space's cache can have (a space's is its name
# with everything but letters, digits, dot, dash and underscore replaced). It
# was `snapshots`, which a space of that name was handed as its cache.
SNAPSHOTS = "@snapshots"
# How many snapshots are kept whatever their age, and how long one is kept
# since a job last used it: a tree's snapshot is asked for again only by a
# job queued twice on the same commit.
SNAPSHOTS_KEEP = 6
SNAPSHOTS_DAYS = 14
# In a job's folder while its workspace is being built in.
BUILDING = ".building"
_SNAPSHOT_RE = re.compile(r"[0-9a-f]{64}\.tar")
_MOVED = set()


def _lexists_at(folder, rel):
    """Whether something is at `rel` under the folder `folder` is a
    descriptor on, a link there counted as itself."""
    try:
        os.stat(rel, dir_fd=folder, follow_symlinks=False)
        return True
    except OSError:
        return False


def _plain_file(folder, name):
    """The file `name` in the folder `folder` is a descriptor on, open for
    reading; None when nothing is there, and when what is there is not a
    plain file (a link, a folder), which is taken away."""
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
    except FileNotFoundError:
        return None
    except OSError:
        rm_at(folder, name)
        return None
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        rm_at(folder, name)
        return None
    return os.fdopen(fd, "rb")


def _digest_of(f):
    """The sha256 of the open file `f`, read from its start."""
    f.seek(0)
    h = hashlib.sha256()
    for chunk in iter(lambda: f.read(1 << 20), b""):
        h.update(chunk)
    return h.hexdigest()


def _snapshots_prune(snaps, keep):
    """The snapshot cache kept small: the newest SNAPSHOTS_KEEP by last use
    and none unused for SNAPSHOTS_DAYS, `keep` aside; a fetch an hour old
    that never finished; and anything that is not a file of the cache's."""
    now, rows = time.time(), []
    for n in os.listdir(snaps):
        try:
            st = os.stat(n, dir_fd=snaps, follow_symlinks=False)
        except OSError:
            continue
        if not stat.S_ISREG(st.st_mode) or not (n.endswith(".part") or _SNAPSHOT_RE.fullmatch(n)):
            rm_at(snaps, n)
        elif n.endswith(".part"):
            if now - st.st_mtime > 3600:
                rm_at(snaps, n)
        elif n != keep:
            rows.append((st.st_mtime, n))
    rows.sort(reverse=True)
    for i, (at, n) in enumerate(rows):
        if i >= SNAPSHOTS_KEEP - 1 or now - at > SNAPSHOTS_DAYS * 86400:
            rm_at(snaps, n)


def _snapshots_moved(cache):
    """The snapshots an older agent kept in the cache store's `snapshots`
    are dropped from it, once a run: that folder is a space's cache where a
    space has the name, so only the files named as snapshots go, and the
    folder with them when nothing else is in it."""
    if cache in _MOVED:
        return
    _MOVED.add(cache)
    with contextlib.suppress(OSError):
        fd = open_dir(cache)
        try:
            old = os.open("snapshots", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            try:
                for n in os.listdir(old):
                    if re.fullmatch(r"[0-9a-f]{64}\.tar(\.part)?", n):
                        with contextlib.suppress(OSError):
                            os.unlink(n, dir_fd=old)
            finally:
                os.close(old)
            os.rmdir("snapshots", dir_fd=fd)
        finally:
            os.close(fd)


class WorkspaceMixin:
    """Agent's workspace methods: one of the parts class Agent (agent.py) is made of."""

    # -- the workspace (docs/nodes.md §6, phase 6) ------------------------------
    def own_dir(self, path, who):
        """Make a directory the enrolled account can use: a job runs as it,
        and this process is root."""
        os.makedirs(path, exist_ok=True)
        if who:
            # By the folder itself, never through a link left at its name.
            with contextlib.suppress(OSError):
                fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                try:
                    os.fchown(fd, who["user"], who["group"])
                finally:
                    os.close(fd)

    def materialize(self, job, src, who):
        """The job's source, on disk: the snapshot by digest, from the
        cache store when this node has fetched it before and from the
        controller otherwise, checked against its digest either way, then
        unpacked into a directory of the job's own under the data store.

        Root trusts no name on the way. The cache and the job's folder are
        reached by descriptor with no link followed, the snapshot is checked
        and unpacked through the one open file, and it is unpacked as the
        job's account, so what that account left at a name in a folder of
        its own leads nowhere it could not already write."""
        stores = self.state.get("stores") or {}
        digest = str(src.get("digest") or "")
        hexd = digest.split(":", 1)[-1]
        if not re.fullmatch(r"[0-9a-f]{64}", hexd):
            job.say(f"refused: not a snapshot digest: {digest!r}\n")
            return None
        jid = str(job.job.get("id") or "")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", jid):
            job.say(f"refused: not a job's id: {jid!r}\n")
            return None
        try:
            tar_file = self._snapshot(job, os.path.realpath(stores.get("cache") or "/tmp"), hexd)
        except OSError as e:
            job.say(f"the snapshot cache could not be used: {e.strerror or e}\n")
            return None
        if tar_file is None:
            return None
        data = os.path.realpath(stores.get("data") or "/tmp")
        ws = os.path.join(data, "jobs", jid, "workspace")
        project = str(src.get("project") or "")
        try:
            with tar_file:
                self._job_folder(data, jid, project, who)
                with fs_holds(who), tarfile.open(fileobj=tar_file) as tar:
                    safe_extract(tar, ws)
        except (OSError, tarfile.TarError) as e:
            # A disk that filled, or a machine that cannot do an account's
            # file work: said as what it was, and the half of a workspace it
            # left is taken away rather than kept with nothing to name it.
            job.say(f"the snapshot could not be unpacked into {ws}: {getattr(e, 'strerror', None) or e}\n")
            with contextlib.suppress(OSError):
                jobs = open_dir(os.path.join(data, "jobs"))
                try:
                    rm_at(jobs, jid)
                finally:
                    os.close(jobs)
            return None
        return ws

    def _snapshot(self, job, cache, hexd):
        """The snapshot `hexd` as an open file at its start, its digest
        checked through that same descriptor; None, said to the job, when
        the controller does not have it or what arrived was not it. Kept in
        the cache store's SNAPSHOTS folder, fetched there beside itself
        under a name of this fetch's own and renamed once it is whole."""
        # The store's own folder is where this node was told to keep it,
        # made as it always was; what is under it is reached by descriptor.
        os.makedirs(cache, exist_ok=True)
        fd = open_dir(cache)
        try:
            snaps = dir_at(fd, SNAPSHOTS, 0o700)
        finally:
            os.close(fd)
        try:
            with contextlib.suppress(OSError):
                os.fchmod(snaps, 0o700)
            _snapshots_moved(cache)
            name = hexd + ".tar"
            f = _plain_file(snaps, name)
            if f is not None and _digest_of(f) != hexd:
                f.close()
                f = None
                with contextlib.suppress(OSError):
                    os.unlink(name, dir_fd=snaps)
                job.say("the cached snapshot did not match its digest; dropped it, and fetching it again\n")
            if f is None:
                job.say(f"fetching snapshot {hexd[:12]}…\n")
                part = f"{hexd}.{os.getpid()}.{threading.get_ident()}.part"
                with contextlib.suppress(OSError):
                    os.unlink(part, dir_fd=snaps)
                f = os.fdopen(os.open(part, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=snaps), "w+b")
                st, why = self.ctl.fetch_into(f"source?digest={hexd}", f)
                said = ""
                if st in (404, 410):
                    said = f"the controller has no snapshot {hexd[:12]} ({st}): the tree has moved on; queue the job again"
                elif st != 200:
                    said = f"could not fetch snapshot {hexd[:12]} from the controller ({why or st}); queue the job again"
                elif _digest_of(f) != hexd:
                    said = f"what the controller sent as snapshot {hexd[:12]} did not match its digest; queue the job again"
                if not said:
                    try:
                        os.rename(part, name, src_dir_fd=snaps, dst_dir_fd=snaps)
                    except OSError as e:
                        said = f"snapshot {hexd[:12]} could not be kept in the cache: {e.strerror or e}"
                if said:
                    f.close()
                    with contextlib.suppress(OSError):
                        os.unlink(part, dir_fd=snaps)
                    job.say(said + "\n")
                    return None
            # Its last use, which the prune below reads.
            with contextlib.suppress(OSError):
                os.utime(f.fileno())
            _snapshots_prune(snaps, name)
            f.seek(0)
            return f
        finally:
            os.close(snaps)

    def _job_folder(self, data, jid, project, who):
        """data/jobs/<job>/workspace, made new and given to the job's
        account, with whatever was at the job's name taken away first: each
        folder by its descriptor, never through a link at its name. A job's
        folder says whose it is and that it is being built in from the
        start, so one a full disk or an agent's restart leaves half made is
        told from a failure kept for a look, and goes."""
        ids = (who["user"], who["group"]) if who else None
        os.makedirs(data, exist_ok=True)
        fd = open_dir(data)
        try:
            jobs = dir_at(fd, "jobs")
        finally:
            os.close(fd)
        try:
            self._jobs_sweep(jobs, jid)
            rm_at(jobs, jid)
            jobdir = dir_at(jobs, jid)
            try:
                write_at(jobdir, "project", project, 0o644)
                write_at(jobdir, BUILDING, "", 0o644)
                wsfd = dir_at(jobdir, "workspace")
                try:
                    if ids:
                        give_fd(wsfd, *ids)
                finally:
                    os.close(wsfd)
                if ids:
                    give_fd(jobdir, *ids)
            finally:
                os.close(jobdir)
        finally:
            os.close(jobs)

    def _jobs_sweep(self, jobs, mine):
        """Job folders nothing will come back for: one still marked as being
        built in whose job is not running here (the disk filled under it, or
        the agent was restarted), and one with no marker at all that is a day
        old, which an older agent left the same way."""
        for other in os.listdir(jobs):
            if other == mine or other in self.jobs:
                continue
            try:
                st = os.stat(other, dir_fd=jobs, follow_symlinks=False)
            except OSError:
                continue
            if not stat.S_ISDIR(st.st_mode):
                continue
            has = lambda n, o=other: _lexists_at(jobs, os.path.join(o, n))  # noqa: E731
            if has(BUILDING) or (not has("project") and time.time() - st.st_mtime > 86400):
                rm_at(jobs, other)

    def finish_workspace(self, job, ws, spec, state):
        """After the command: on success upload what the outputs globs
        match and delete the job's directory; on failure keep it for
        inspection and drop the older kept one for the same project, so
        a run of failures does not fill the store."""
        jobdir = os.path.dirname(ws)
        project = str((job.job.get("source") or {}).get("project") or "")
        # What the build took on this node, its workspace and the project's
        # cache as it left them, measured before the workspace goes: the
        # Artifacts view shows it and the next build's room check wants at
        # least that much free.
        cache = os.path.join(((self.state.get("stores") or {}).get("cache") or "/tmp"),
                             re.sub(r"[^A-Za-z0-9._-]", "_", project or "project"))
        took = {"kind": "room", "workspace": dir_bytes(jobdir), "cache": dir_bytes(cache)}
        if took["workspace"] is not None:
            job.outputs.append(took)
        if state == "succeeded":
            self.deliver(job, ws, spec.get("outputs") or [])
            shutil.rmtree(jobdir, ignore_errors=True)
            return
        # Kept: this one, no longer being built in. Dropped: any earlier kept
        # failure of the same project. The folder is the job account's, so
        # its marker is written and read by descriptor: written by name, a
        # link the job left at `project` had root write over what it named.
        jobs_root = os.path.dirname(jobdir)
        with contextlib.suppress(OSError):
            jobs = open_dir(jobs_root)
            try:
                mine = os.path.basename(jobdir)
                with contextlib.suppress(OSError):
                    fd = os.open(mine, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=jobs)
                    try:
                        write_at(fd, "project", project, 0o644)
                        with contextlib.suppress(OSError):
                            os.unlink(BUILDING, dir_fd=fd)
                    finally:
                        os.close(fd)
                for other in os.listdir(jobs):
                    if other == mine or other in self.jobs:
                        continue
                    try:
                        fd = os.open(other, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=jobs)
                    except OSError:
                        continue
                    try:
                        f = _plain_file(fd, "project") if _lexists_at(fd, "project") else None
                    finally:
                        os.close(fd)
                    if f is None:
                        continue
                    with f:
                        same = f.read(4096).decode("utf-8", "replace") == project
                    if same:
                        rm_at(jobs, other)
            finally:
                os.close(jobs)
        job.say(f"the workspace is kept at {ws} for a look; the next failure of "
                f"{project or 'this space'} replaces it\n")
        job.outputs.append({"kind": "workspace", "path": ws})

    def deliver(self, job, base, outputs):
        """Upload what the outputs globs match under `base` as artifacts.
        dist/<basename>, which is what a person looks for; two matches
        sharing a name are told apart by the directory the second came
        from, so a debug and a release APK of the same name both arrive."""
        seen = set()
        # Found and read as the job's account (base.acting_as): root opened
        # whatever a glob in the job's workspace named, so a link there to a
        # file only root reads went up as the space's artifact.
        who = self.drop_privileges({})
        for pat in list(outputs)[:16]:
            with fs_holds(who):
                hits = [h for h in sorted(glob.glob(os.path.join(base, str(pat)), recursive=True)) if os.path.isfile(h)]
            for hit in hits:
                rel = os.path.relpath(hit, base)
                name = os.path.basename(rel)
                if name in seen:
                    parent = os.path.basename(os.path.dirname(rel)) or "2"
                    name = f"{parent}-{name}"
                seen.add(name)
                with fs_holds(who):
                    st, r = self.ctl.upload(f"artifact?job={job.job['id']}&name={name}", hit)
                if st == 200 and not r.get("error"):
                    job.say(f"artifact {r['path']} ({os.path.getsize(hit)} bytes)\n")
                    job.outputs.append({"kind": "artifact", "path": r["path"],
                                        "size": r.get("size"), "sha256": r.get("sha256")})
                else:
                    job.say(f"could not deliver {rel}: {r.get('error') or st}\n")

    def bundle(self, job, who):
        """bb, its library and the catalog, from the controller by digest
        into the toolchain store; the directory it runs from, or '' when it
        could not be fetched. Shared by toolchain jobs, bb verbs, and (with
        no job, so `job` may be None and the log is this process's) the
        sessions this node runs (roadmap #24). `.bb/current` points at the
        newest unpacked copy, which is what a shell on this node puts on its
        PATH.

        On a node that trusts a release key the bundle is held to the list
        of files its release signed before any of it is unpacked
        (release.may_keep_bundle). One that fails is unpacked
        nowhere, and the answer is the bundle this node had before, the
        directory `.bb/current` points at, or '' with none. The refusal is
        remembered with the digest and with what this node trusted, so the
        same bundle under the same trust is not fetched again: a job's log
        is told why each time, this process's log once. The controller is
        told too, in the census (REFUSED), for as long as the refusal
        stands, so the node's row and the bell say it."""
        say = job.say if job else (lambda t: log(t.rstrip("\n")))
        store = tc_root(self.state)
        if not store:
            say("refused: this node has no toolchain store\n")
            return ""
        # The store is the job account's whoever fetches: its toolchains
        # are installed and listed as that account, and a store that went
        # to each fetcher in turn (the session account at a start, a
        # person's own user at a sign-in) was one the job account could not
        # write, which its listing reads as no store, so the node reported
        # no toolchain and no coding agent until a job took it back. Only
        # .bb, where the bundle is unpacked, is the fetcher's.
        self.own_dir(store, self.drop_privileges({}) or who)
        bbdir = os.path.join(store, ".bb")
        try:
            self._take_bb(store, who)
        except OSError as e:
            say(f"refused: the toolchain store's .bb folder could not be made ({e})\n")
            return ""
        # What this node trusts, read from the file its console writes (as
        # an update's check does), not this process's copy.
        try:
            trust = load_state()
        except SystemExit:
            trust = self.state
        trusts = (tuple(release.trusted(trust)), release.unsigned_ok(trust))
        # Refused already, and nothing moved since: the controller's last
        # hello names the same bundle and the console trusts what it did.
        # A press at the console, or another bundle named, fetches again.
        was, named = getattr(self, "bundle_refused", None), getattr(self, "bundle_named", "")
        if was and named and was["digest"] == named and was["trust"] == trusts:
            # Still said to the controller, which may have named another
            # bundle in between and come back to this one.
            if job:
                job.say(was["why"] + "\n")
            before = self._bundle_before(bbdir, job.say if job else None)
            self._refusal_reported(was["digest"], was.get("cause") or was["why"], bare=not before)
            return before
        # The tar lands where only root writes when this agent is root: a
        # path in the job's store is the job's to replace with a symlink.
        root = os.geteuid() == 0
        if root:
            os.makedirs(TOOLS_DIR, mode=0o700, exist_ok=True)
            os.chmod(TOOLS_DIR, 0o700)
        tar_path = os.path.join(TOOLS_DIR if root else bbdir, "bundle.tar")
        # This call's own download, beside it: checked under this name, and
        # given the tar's name only once it is to be unpacked (_UNPACK).
        part = f"{tar_path}.{threading.get_ident()}"
        st, digest = self.ctl.fetch("download?what=bundle", part)
        if st != 200:
            # With no answer at all the fetch says why (a full disk, a
            # connection dropped), which a bare 0 kept to itself.
            say(f"could not fetch aerie from the controller ({st or digest or 'no answer'})\n")
            return ""
        hexd = digest.split(":", 1)[-1]
        # The bytes are what the header says they are, or nothing here runs
        # them: the digest names the bundle everywhere else.
        h = hashlib.sha256()
        with open(part, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        if not hexd or h.hexdigest() != hexd:
            say(f"refused: the bundle's bytes do not match the digest the controller named ({hexd[:12]})\n")
            with contextlib.suppress(OSError):
                os.unlink(part)
            return ""
        into = os.path.join(bbdir, hexd[:16] or "bundle")
        # Every file in it is the one its release signed, or none of it is
        # unpacked: not here, not as root's tools, not as root's bundle.
        ok, said = self._bundle_checked(part, trust)
        if not ok:
            with contextlib.suppress(OSError):
                os.unlink(part)
            say(said + "\n")
            # The census carries the cause alone: the whole of it is in
            # this job's log and this node's own.
            cause = getattr(said, "cause", "") or said
            self.bundle_refused = {"digest": digest, "trust": trusts, "why": str(said), "cause": cause}
            before = self._bundle_before(bbdir, say)
            self._refusal_reported(digest, cause, bare=not before)
            if before and not self.session_digest:
                # What the terminals run is said to the controller by its
                # digest. The one before is known here by its folder, the
                # first 16 of it, unless it is this very bundle, unpacked
                # while this node still took it.
                self.session_digest = digest if before == into else "sha256:" + os.path.basename(before)
            return before
        self.bundle_refused = None
        self._refusal_reported("", "")
        with _UNPACK:
            os.replace(part, tar_path)
            # A download a stopped agent left half done, an hour on.
            with contextlib.suppress(OSError):
                for left in os.listdir(os.path.dirname(tar_path)):
                    at = os.path.join(os.path.dirname(tar_path), left)
                    if left.startswith("bundle.tar.") and time.time() - os.path.getmtime(at) > 3600:
                        os.unlink(at)
            if said and not os.path.isdir(into):
                # Said as the bundle arrives, not by every job that fetches it.
                say(said + "\n")
            if root:
                self._keep_root_tools(tar_path, hexd[:16] or "bundle", say)
                self._keep_root_bundle(tar_path, hexd[:16] or "bundle", say)
            # In the store by a process of the account it belongs to, never
            # by root: the store is that account's to write, and a link left
            # at the folder's name would be root's to follow.
            made, why = self._unpack_in_store(tar_path, bbdir, hexd[:16] or "bundle", who)
            if made is None:
                say(f"could not unpack aerie into {into}: {why}\n")
                return ""
            if made:
                say(f"aerie {hexd[:12]} unpacked into {into}\n")
        # Fetched by a job while the terminals open an older copy: leave the
        # change to the loop's session_check, which owns the session half;
        # this may be a job's thread. Without this the terminals opened
        # whatever bundle they were set up on until the next hello, up to ten
        # minutes, and a bb-tty that old looked for a transcript where the
        # bundle before it kept them.
        self.prune_bundles(bbdir, into)
        if self.session_up and self.session_bundle and digest != self.session_bundle:
            self.session_stale = into
        self.session_digest = digest
        return into

    def _refusal_reported(self, digest, said, bare=False):
        """What the census says of a refused bundle (REFUSED), kept in step:
        the digest and what was wrong with it as one phrase (a Refusal's
        cause; any other words without their leading "refused: "), bounded,
        with nothing of which keys this node takes; nothing once a bundle
        is taken. `bare` where this node has no bundle from before to go
        on with: no toolchain or coding agent installs here then and no session starts, and the controller
        says so before a person presses. A change is told with a hello now and not at the next
        one, up to ten minutes on: the controller says it to a person from
        the census."""
        why = said[len("refused: "):] if said.startswith("refused: ") else said
        if len(why) > REFUSED_MOST:
            why = why[:REFUSED_MOST - 1].rstrip() + "…"
        now = {"digest": digest, "why": why, **({"bare": True} if bare else {})} if digest else {}
        if now == REFUSED:
            return
        REFUSED.clear()
        REFUSED.update(now)
        hello_again(self, "the controller's bundle was refused here" if now else "the controller's bundle is taken now")

    @staticmethod
    def _bundle_before(bbdir, say=None):
        """The bundle this node goes on with when the controller's is
        refused: the directory `.bb/current` points at, or '' when there is
        none that holds aerie. Said where there is somebody to say it to."""
        cur = os.path.join(bbdir, "current")
        try:
            name = os.readlink(cur)
        except OSError:
            name = ""
        into = os.path.join(bbdir, name) if name and "/" not in name else os.path.realpath(cur) if name else ""
        if not (into and os.path.isfile(os.path.join(into, "scripts", "aerie"))):
            into = ""
        if say:
            say(f"this node goes on with the bundle it had before ({os.path.basename(into)[:12]})\n" if into
                else "this node has no bundle from before to go on with\n")
        return into

    @staticmethod
    def _bundle_checked(tar_path, trust):
        """(ok, words) for the tar just fetched, before any of it is
        unpacked: release.may_keep_bundle's answer over the list the tar
        carries, the signature beside it and the sha256 of every member.
        A node that trusts no key reads nothing here and keeps it, as
        before; one that does and cannot read the tar refuses it."""
        if not release.trusted(trust or {}):
            return True, ""
        text, sig, members, build = b"", "", {}, None
        try:
            with tarfile.open(tar_path) as tar:
                for m in tar:
                    if m.isdir():
                        # A folder carries no bytes. One that names a way
                        # out of where the bundle is unpacked is no folder
                        # of a bundle.
                        if m.name.startswith("/") or ".." in m.name.split("/"):
                            members[m.name] = "a folder outside the bundle"
                        continue
                    if m.name in members:
                        # Unpacked, the later one would be the file kept.
                        members[m.name] = "there twice"
                        continue
                    src = tar.extractfile(m) if m.isfile() else None
                    if src is None:
                        members[m.name] = "a link" if m.issym() or m.islnk() else "not a plain file"
                        continue
                    h, keep = hashlib.sha256(), []
                    wanted = (m.name == BUNDLE_LIST and m.size <= LIST_MOST) or (m.name == BUNDLE_SIG and m.size <= 4096) \
                        or (m.name == release.BUNDLE_BUILD and m.size <= 1 << 16)
                    while True:
                        chunk = src.read(1 << 20)
                        if not chunk:
                            break
                        h.update(chunk)
                        if wanted:
                            keep.append(chunk)
                    members[m.name] = h.hexdigest()
                    if wanted and m.name == BUNDLE_LIST:
                        text = b"".join(keep)
                    elif wanted and m.name == release.BUNDLE_BUILD:
                        # Which build its files are: the bytes just hashed,
                        # which the list then holds to the ones signed.
                        build = b"".join(keep)
                    elif wanted:
                        with contextlib.suppress(ValueError, AttributeError):
                            sig = str(json.loads(b"".join(keep).decode("utf-8", "replace")).get("sig") or "")
        except (OSError, tarfile.TarError, EOFError) as e:
            return False, f"refused: the bundle cannot be read as a tar ({e}), so this node keeps the bundle it has"
        return release.may_keep_bundle(trust, text, sig, members, build)

    @staticmethod
    def _keep_root_tools(tar_path, name, say):
        """Root's own copy of the tools it installs, lifted straight out of
        the checked tar into TOOLS_DIR/<name>/, and TOOLS_DIR/current pointed
        at it; the copies of other bundles go. Only ever from a tar the
        bundle's signed list passed (_bundle_checked, release.may_keep_bundle):
        that list names these files with the rest a release ships, so on a
        node that pinned AerieOS's release key they are the release's
        (a second signature over them alone said nothing more).
        Whether it was kept."""
        into = os.path.join(TOOLS_DIR, name)
        # This bundle's already, checked when it was kept: nothing to do,
        # and nothing said again on every job that fetches the bundle.
        if os.path.isdir(into) and os.path.realpath(os.path.join(TOOLS_DIR, "current")) == os.path.realpath(into):
            return True
        try:
            with tarfile.open(tar_path) as tar:
                files = {}
                for m in tar.getmembers():
                    rel = m.name.lstrip("./")
                    # ...and the provisioner's family files, which it
                    # sources from beside itself.
                    if (rel not in ROOT_TOOLS and not rel.startswith("nodes/families/")) or not m.isfile():
                        continue
                    src = tar.extractfile(m)
                    if src is not None:
                        files[rel] = src.read()
                for rel, data in files.items():
                    dest = os.path.join(into, rel)
                    os.makedirs(os.path.dirname(dest), mode=0o700, exist_ok=True)
                    fd = os.open(dest + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
                    with os.fdopen(fd, "wb") as out:
                        out.write(data)
                    os.replace(dest + ".new", dest)
            tmp = os.path.join(TOOLS_DIR, ".current.new")
            if os.path.lexists(tmp):
                os.unlink(tmp)
            os.symlink(name, tmp)
            os.replace(tmp, os.path.join(TOOLS_DIR, "current"))
            for other in os.listdir(TOOLS_DIR):
                if other not in (name, "current", "bundle.tar") and os.path.isdir(os.path.join(TOOLS_DIR, other)):
                    shutil.rmtree(os.path.join(TOOLS_DIR, other), ignore_errors=True)
        except (OSError, tarfile.TarError) as e:
            say(f"could not keep root's copy of the bundle's tools: {e}\n")
            return False
        return True

    @staticmethod
    def _keep_root_bundle(tar_path, name, say):
        """The whole bundle, root-owned and nobody else's to write, unpacked
        from the checked tar into ROOT_BUNDLE_DIR/<name>/ and current pointed
        at it: what bb-session tty starts a terminal from. The ones
        before it are kept while a session entered under them still runs
        (stale_bundles)."""
        into = os.path.join(ROOT_BUNDLE_DIR, name)
        try:
            os.makedirs(ROOT_BUNDLE_DIR, mode=0o755, exist_ok=True)
            os.chmod(ROOT_BUNDLE_DIR, 0o755)
            if not os.path.isdir(into):
                tmp = into + ".new"
                shutil.rmtree(tmp, ignore_errors=True)
                with tarfile.open(tar_path) as tar:
                    safe_extract(tar, tmp)
                for d, dirs, files in os.walk(tmp):
                    for x in [d] + [os.path.join(d, f) for f in dirs + files]:
                        if os.path.islink(x):
                            continue
                        os.chown(x, 0, 0)
                        st = os.stat(x)
                        os.chmod(x, (st.st_mode & 0o755) | (0o755 if os.path.isdir(x) else 0o644))
                for x in ("scripts/aerie", "scripts/dashboard/bb-tty", "scripts/dashboard/bb-work-note",
                          "scripts/dashboard/bb-prompt-relay"):
                    with contextlib.suppress(OSError):
                        os.chmod(os.path.join(tmp, x), 0o755)
                os.replace(tmp, into)
            cur = os.path.join(ROOT_BUNDLE_DIR, "current")
            try:
                was = os.readlink(cur)
            except OSError:
                was = ""
            link = os.path.join(ROOT_BUNDLE_DIR, ".current.new")
            if os.path.lexists(link):
                os.unlink(link)
            os.symlink(name, link)
            os.replace(link, cur)
            if was != name:
                # Its time is when it became current, which is what the
                # one before it is kept by: a folder already here (a
                # controller gone back a build) is current from now.
                os.utime(into)
            oldest, named = sessions_from()
            for old in stale_bundles(ROOT_BUNDLE_DIR, name, oldest, named):
                shutil.rmtree(os.path.join(ROOT_BUNDLE_DIR, old), ignore_errors=True)
        except (OSError, tarfile.TarError) as e:
            say(f"could not keep root's copy of the bundle: {e}\n")

    @staticmethod
    def _take_bb(store, who):
        """The store's .bb as a real folder of the account's: made when it
        is not there, whatever else is at its name taken away, and given to
        `who` by the folder itself. Root never follows the name: the store
        is the account's to write."""
        if os.geteuid() != 0 or not who:
            os.makedirs(os.path.join(store, ".bb"), exist_ok=True)
            return
        sfd = open_dir(store)
        try:
            fd = dir_at(sfd, ".bb")
            try:
                give_fd(fd, who["user"], who["group"])
            finally:
                os.close(fd)
        finally:
            os.close(sfd)

    @staticmethod
    def _unpack_in_store(tar_path, bbdir, name, who):
        """The checked tar unpacked as `bbdir`/`name` and `current` pointed
        at it, by a process of the account `who` (_STORE_UNPACK): (True,
        "") when it unpacked one, (False, "") when the folder was there,
        (None, why) when it could not."""
        try:
            with open(tar_path, "rb") as tar:
                p = subprocess.run([sys.executable, "-I", "-c", _STORE_UNPACK, bbdir, name], stdin=tar,
                                   capture_output=True, text=True, timeout=600, check=False, cwd="/", **(who or {}))
        except (OSError, subprocess.SubprocessError) as e:
            return None, str(e)
        if p.returncode != 0:
            return None, " ".join((p.stderr or "").split())[-300:] or f"exit {p.returncode}"
        return "unpacked" in (p.stdout or ""), ""

    @staticmethod
    def prune_bundles(bbdir, keep):
        """Drop the bundles nothing is going to run again.

        Every delivery unpacks into a directory named for its digest, and
        nothing removed them: 33 of them in four days on the first node to be
        looked at, one per commit that touches bb. Small each, unbounded
        together.

        What has to survive: the newest, which the terminals run and `current`
        names, and the five newest. A shell holds `current` on its PATH,
        never a digest, so nothing older is run again.

        By the folders themselves, from a descriptor on the store's .bb
        (rm_at): the store is an account's to write, and this is root.
        """
        keep_n = 5
        try:
            sfd = open_dir(os.path.dirname(bbdir))
        except OSError:
            return
        try:
            fd = os.open(os.path.basename(bbdir), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=sfd)
        except OSError:
            return
        finally:
            os.close(sfd)
        try:
            at = {}
            for d in os.listdir(fd):
                if len(d) == 16 and all(c in "0123456789abcdef" for c in d):
                    st = os.stat(d, dir_fd=fd, follow_symlinks=False)
                    if stat.S_ISDIR(st.st_mode):
                        at[d] = st.st_mtime
            for d in sorted(at, key=at.get, reverse=True)[keep_n:]:
                if d != os.path.basename(keep):
                    rm_at(fd, d)
        except OSError:
            return
        finally:
            os.close(fd)

    def artifact_dir(self, project, who=None, make=True):
        """This node's copy of one project's artifacts. Per project, because
        a node may be several projects' node and two of them may both ship
        an app-release.apk."""
        root = (self.state.get("stores") or {}).get("artifacts") or ""
        if not root:
            return ""
        name = re.sub(r"[^A-Za-z0-9._-]", "_", str(project or "")) or "_"
        d = os.path.join(root, name)
        if make:
            self.own_dir(d, who)
        return d
