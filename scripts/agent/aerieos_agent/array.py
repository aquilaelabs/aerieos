"""An Unraid-style array on the controller's own machine:
disks of mixed sizes, each its own XFS or btrfs filesystem, pooled into one
tree by mergerfs with parity on one or two disks kept by SnapRAID, which
is periodic rather than real time: a file written since the last sync is
unprotected until the next, and the page says so. AerieOS's own record
(/etc/aerieos/array.json, written whole by the storage-array job) is
what snapraid.conf and the array's fstab lines are rendered from; the
census reads the record, each disk's room and the state file the last
sync, scrub or check left. Disks are named to the record by their
/dev/disk/by-id links and mounted by filesystem UUID, so the array follows
its disks across ports and reboots. A disk that holds anything is refused
unless the job says to wipe it, and nothing is ever made on the system
disk; destroying the array unmounts it and forgets it, every data disk's
files left as they are, readable on any Linux.
"""
import contextlib
import os
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import time

from . import names
from .base import env_or, log, read_json, run_out, write_atomic, write_json
from .disks import disks_now, moved
from .pools import by_id
from .names import ETC, VAR

RECORD = ETC + "/array.json"
STATE = VAR + "/array-state.json"
SNAPRAID_CONF = "/etc/snapraid.conf"
FSTAB = "/etc/fstab"
MARKS = names.marks("array")
MARK = MARKS[0]
MOUNT = "/mnt/array"
ADOPTED_MOUNT = "/mnt/user"
# A share as the mover takes it (the share rule of shares.py), and a place
# its files are: a pool by its name, or the array (the data disks merged,
# /mnt/user0).
MOVE_SHARE = re.compile(r"(?=.{1,63}$)[A-Za-z0-9][A-Za-z0-9_.-]*(?: [A-Za-z0-9_.-]+)*")
MOVE_PLACE = re.compile(r"array|[a-z][a-z0-9_-]{0,31}")
MAX_MOVES = 128
DISKS = "/mnt/disks"
PARITY = "/mnt/parity"
CONTENT = VAR + "/snapraid.content"
# Where SnapRAID keeps its content file on each data disk: a folder root's
# alone. A disk's own top is often everybody's to write (one taken over
# from another system is 0777), and SnapRAID writes its content beside it
# as .snapraid.content.tmp first, as root, following a link planted at that
# name to /etc/passwd or anywhere.
CONTENT_DIR = ".aerie-snapraid"
FS = ("xfs", "btrfs")
# mergerfs's create policies as the page offers them.
POLICIES = {"mfs": "most free space", "lfs": "fill up (least free space)", "epmfs": "existing path, then most free space", "ff": "first disk with room"}
ACTIONS = ("create", "add", "replace", "sync", "scrub", "check", "verify", "takeover", "mover", "moves", "destroy")
MAX_DATA, MAX_PARITY = 24, 2
NAME_RE = re.compile(r"[a-z][a-z0-9]{0,31}")
SLOT_RE = re.compile(r"(d|p)([1-9][0-9]?)")


# Under this name the unit tests stand in for it.
_out = run_out


def read_record():
    r = read_json(env_or("AERIE_ARRAY_RECORD", RECORD), {})
    return r if isinstance(r.get("data"), list) else {}


def write_record(rec):
    write_json(env_or("AERIE_ARRAY_RECORD", RECORD), rec, indent=1, sort_keys=True, mode=0o644, makedirs=True)


def _state():
    return read_json(env_or("AERIE_ARRAY_STATE", STATE), {})


def _started(pid):
    """When the process `pid` started, as the kernel counts it: "" where
    that cannot be read of one that is there, None where there is none."""
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as f:
            return f.read().rsplit(")", 1)[-1].split()[19]
    except (OSError, IndexError):
        pass
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return None
    except OSError:
        pass
    return ""


# This process from its start to its end (its number, when it started, and
# a word of its own that a restart in place changes): what a run is stamped
# with, so one whose runner is gone (the agent killed or restarted, the
# power cut) is told from one going now, by this process or by another.
_OWNER = f"{os.getpid()}.{_started(os.getpid()) or ''}.{time.time_ns()}"


def _runner_gone(st):
    """Whether the run the state names has nothing behind it."""
    own = str(st.get("owner") or "")
    if own == _OWNER:
        return bool(st.get("bg")) and not bg_alive()
    pid, _, rest = own.partition(".")
    if not pid.isdigit() or int(pid) == os.getpid():
        return True
    return _started(int(pid)) != rest.partition(".")[0]


def _state_set(**kw):
    s = _state()
    s.update(kw)
    if "running" in kw:
        s["owner"] = _OWNER if kw["running"] else ""
    write_json(env_or("AERIE_ARRAY_STATE", STATE), s, makedirs=True)


def _live():
    """The array's state, a run that ended with its runner taken out of it
    first: one in the background with no thread behind it, or one whose
    process is gone. Said once in the status, and nothing after it is
    refused as one at a time for a run that is not going. A run another
    process has going (the agent's, read by a command beside it) stays."""
    st = _state()
    run = st.get("running")
    if not run or not _runner_gone(st):
        return st
    more = "; Sync now resumes it" if run in ("sync", "scrub") else ""
    _state_set(running="", progress="", bg=False, status=f"the {run} stopped with the agent{more}")
    return _state()


def mount_of(kind, slot):
    return f"{DISKS}/d{slot}" if kind == "d" else f"{PARITY}/p{slot}"


def slot_mount(kind, x):
    """Where a slot's disk is: its own path for a disk another system's
    array had (/mnt/diskN, kept), the array's otherwise."""
    return str(x.get("where") or "") or mount_of(kind, int(x["slot"]))


def merged_of(rec):
    """The merged tree over the data disks: the old system's /mnt/user for
    an array taken over (its pools before its disks), /mnt/array otherwise."""
    return ADOPTED_MOUNT if rec.get("adopted") else MOUNT


def moves_of(raw, pools=None):
    """Each share's places as the record keeps them, from what was asked:
    [{share, land, from, to}]. land is where its new files go (a pool, or
    the array); the mover takes its files from one place to another, from
    and to both set and different, or both empty when it leaves the share
    be. A pool not in `pools`, where that is given, or an entry in another
    shape is left out; one entry per share, the last said winning."""
    def ok(p):
        return bool(MOVE_PLACE.fullmatch(p)) and (pools is None or p == "array" or p in pools)
    out = {}
    for x in raw or []:
        if not isinstance(x, dict):
            continue
        s = str(x.get("share") or "")
        land, frm, to = (str(x.get(k) or "") for k in ("land", "from", "to"))
        if not MOVE_SHARE.fullmatch(s) or not ok(land) or bool(frm) != bool(to) or (frm and (not ok(frm) or not ok(to) or frm == to)):
            continue
        out[s] = {"share": s, "land": land, "from": frm, "to": to}
    return list(out.values())[:MAX_MOVES]


def moves_said(moves):
    """Each share's places in a line a person reads."""
    word = {"array": "the array"}
    return [f"{m['share']}: new files land on {word.get(m['land'], m['land'])}"
            + (f"; the mover takes them from {word.get(m['from'], m['from'])} to {word.get(m['to'], m['to'])}" if m["from"] else "; the mover leaves it")
            for m in moves]


def place_of(root, place, share):
    """A share's folder in a place: on a pool, or across the data disks."""
    return os.path.join(root, "user0" if place == "array" else place, share)


def _make_as(here, st):
    """The folder `here` made, with the mode and the owner `st` says where
    there is one. Its parent may be anybody's to write, so the folder is
    made closed, opened by its name under a descriptor on the parent with
    no link followed, and changed through that opening alone, and only
    when it is the one made here: a name swapped for a link or for
    somebody else's folder is an OSError, and nothing of its is changed."""
    name = os.path.basename(here)
    pfd = os.open(os.path.dirname(here), os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.mkdir(name, 0o700 if st else 0o777, dir_fd=pfd)
        if not st:
            return
        fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=pfd)
        try:
            if os.fstat(fd).st_uid != os.geteuid():
                raise PermissionError(1, "it was replaced as it was made")
            os.fchown(fd, st.st_uid, st.st_gid)
            os.fchmod(fd, st.st_mode & 0o7777)
        finally:
            os.close(fd)
    finally:
        os.close(pfd)


def _mounted(path):
    """Whether something is mounted at `path`: what the mover and SnapRAID
    ask before they write under it."""
    return os.path.ismount(path)


def _open_paths():
    """Every file a process here holds open, by the path /proc names it:
    what the mover leaves in place. A FUSE tree's own process (mergerfs)
    holds the file underneath, so a file open through /mnt/user is seen
    on its disk or pool as well."""
    out = set()
    try:
        pids = [p for p in os.listdir("/proc") if p.isdigit()]
    except OSError:
        return out
    for pid in pids:
        fd = f"/proc/{pid}/fd"
        try:
            names = os.listdir(fd)
        except OSError:
            continue
        for n in names:
            with contextlib.suppress(OSError):
                out.add(os.readlink(os.path.join(fd, n)))
    return out


def unmounted_slots(rec):
    """The slots of the record whose disk is not mounted where SnapRAID
    reads it: any one stops a sync, scrub, check or fix, which would
    otherwise write the parity into memory or read a missing disk as
    emptied."""
    return [slot_mount(kind, x) for kind, key in (("d", "data"), ("p", "parity"))
            for x in rec.get(key) or [] if not _mounted(slot_mount(kind, x))]


def _lstat_at(fd, name):
    try:
        return os.stat(name, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return None


def content_dirs(rec):
    """Each mounted data disk's content folder made root's alone before
    SnapRAID runs: one somebody else made, or opened to others, is moved
    aside whole (nothing in it followed or read) and a new one made; and a
    content file at the disk's top from before this folder, root's own and
    a plain file, moved into it, so the array's catalog is kept."""
    for d in rec.get("data") or []:
        top = slot_mount("d", d)
        if not _mounted(top):
            continue
        tfd = cfd = -1
        try:
            try:
                tfd = os.open(top, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            except FileNotFoundError:
                continue                            # nothing there to keep a catalog in
            st = _lstat_at(tfd, CONTENT_DIR)
            if st and not (stat.S_ISDIR(st.st_mode) and st.st_uid == 0 and stat.S_IMODE(st.st_mode) == 0o700):
                aside = f"{CONTENT_DIR}.not-roots-{int(time.time())}"
                os.rename(CONTENT_DIR, aside, src_dir_fd=tfd, dst_dir_fd=tfd)
                log(f"array: {top}/{CONTENT_DIR} was not root's alone; moved aside to {aside}")
                st = None
            if not st:
                os.mkdir(CONTENT_DIR, 0o700, dir_fd=tfd)
            cfd = os.open(CONTENT_DIR, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=tfd)
            os.fchown(cfd, 0, 0)
            os.fchmod(cfd, 0o700)
            old = _lstat_at(tfd, ".snapraid.content")
            if old and stat.S_ISREG(old.st_mode) and old.st_uid == 0 and not _lstat_at(cfd, ".snapraid.content"):
                os.rename(".snapraid.content", ".snapraid.content", src_dir_fd=tfd, dst_dir_fd=cfd)
        except OSError as e:
            log(f"array: {top}/{CONTENT_DIR} could not be made root's alone: {e}")
        finally:
            for fd in (cfd, tfd):
                if fd >= 0:
                    os.close(fd)


def adopted_pools():
    """The pools in front of the data disks in the old system's merged
    tree, by name, in its order."""
    from . import adopt
    br = ((adopt.read_record().get("plan") or {}).get("merged") or {}).get(adopt.mnt() + "/user") or []
    names = [os.path.basename(str(b).split("=", 1)[0]) for b in br]
    return [n for n in names if not adopt.DATA_RE.fullmatch(n)]


def stale_content():
    """With no array recorded, any content file on the system is an earlier
    one's: taken away before a new array's first sync, which would
    otherwise read it and refuse its disks as changed."""
    p = env_or("AERIE_SNAPRAID_CONTENT", CONTENT)
    for x in (p, p + ".tmp", p + ".lock"):
        with contextlib.suppress(OSError):
            os.unlink(x)


def on_stick():
    """Whether this machine runs AerieOS from a stick (its root in memory,
    its /var the stick's own small partition): the kernel's command line
    says so (aerietoram=1)."""
    try:
        with open(env_or("AERIE_CMDLINE", "/proc/cmdline"), encoding="utf-8") as f:
            return "aerietoram=1" in f.read().split()
    except OSError:
        return False


def render_snapraid(rec):
    """snapraid.conf from the record: the parity files on the parity disks,
    a content file on every data disk and, on a machine installed to a disk,
    one on the system too; never on a stick: the
    content file is a catalog of every block of the array, gigabytes for
    a large one and rewritten whole at every autosave, which filled the
    stick's own partition and took the controller down with it."""
    out = ["# Written by AerieOS (the Storage page): the array's SnapRAID layout. Do not edit; the page writes it whole.\n"]
    for p in rec.get("parity") or []:
        n = int(p["slot"])
        out.append(f"{'' if n == 1 else f'{n}-'}parity {slot_mount('p', p)}/snapraid.{'' if n == 1 else f'{n}-'}parity\n")
    if not on_stick():
        out.append(f"content {CONTENT}\n")
    for d in rec.get("data") or []:
        out.append(f"content {slot_mount('d', d)}/{CONTENT_DIR}/.snapraid.content\n")
    for d in rec.get("data") or []:
        out.append(f"data d{int(d['slot'])} {slot_mount('d', d)}/\n")
    out.append(f"exclude *.unrecoverable\nexclude /lost+found/\nexclude .snapraid.content\nexclude /{CONTENT_DIR}/\nexclude /.Trash*/\nexclude .DS_Store\n"
               f"blocksize {BLOCK_KIB}\nhashsize 16\nautosave 500\n")
    return "".join(out)


def render_fstab(rec):
    """The array's fstab lines: each disk by UUID at its slot's mount
    (nofail, so a missing disk never holds the boot), and the merged tree
    over the data disks, with the record's create policy and 20 GB kept
    free on each before the next is picked."""
    lines = []
    # An array taken over keeps its data disks and its merged tree on the
    # adoption's own lines (adopt.render_fstab): only its parity is ours.
    for d in [] if rec.get("adopted") else rec.get("data") or []:
        lines.append(f"UUID={d['uuid']} {mount_of('d', int(d['slot']))} {d.get('fs', 'xfs')} defaults,nofail,noatime,nosuid,nodev 0 0 {MARK}\n")
    for p in rec.get("parity") or []:
        lines.append(f"UUID={p['uuid']} {slot_mount('p', p)} {p.get('fs', 'xfs')} defaults,nofail,noatime,nosuid,nodev 0 0 {MARK}\n")
    if rec.get("data") and not rec.get("adopted"):
        policy = rec.get("policy") if rec.get("policy") in POLICIES else "mfs"
        req = ",".join(f"x-systemd.requires-mounts-for={mount_of('d', int(d['slot']))}" for d in rec["data"])
        lines.append(f"{DISKS}/d* {MOUNT} fuse.mergerfs defaults,nofail,nosuid,nodev,allow_other,use_ino,cache.files=off,dropcacheonclose=true,"
                     f"category.create={policy},moveonenospc=true,minfreespace=20G,fsname=bbarray,{req} 0 0 {MARK}\n")
    return "".join(lines)


def write_fstab(rec):
    path = env_or("AERIE_ARRAY_FSTAB", FSTAB)
    try:
        with open(path, encoding="utf-8") as f:
            kept = [ln for ln in f.read().splitlines(True) if not ln.rstrip().endswith(MARKS)]
    except OSError:
        kept = []
    text = "".join(kept)
    if text and not text.endswith("\n"):
        text += "\n"
    write_atomic(path, text + render_fstab(rec), mode=0o644)


def _df(path):
    try:
        st = os.statvfs(path)
        return st.f_frsize * st.f_blocks // 1048576, st.f_frsize * (st.f_blocks - st.f_bavail) // 1048576
    except OSError:
        return 0, 0


# SnapRAID's block, in KiB: a file's last block is whole in the parity.
BLOCK_KIB = 256


def parity_need_mb(where):
    """About what SnapRAID's parity file takes for the data disk mounted at
    `where`: what its files hold, and half a block more for each, the
    average its last block rounds up by; 0 where the disk does not answer."""
    used = _df(where)[1]
    try:
        st = os.statvfs(where)
        files = max(0, st.f_files - st.f_ffree)
    except OSError:
        files = 0
    return used + files * BLOCK_KIB // 2048


def parity_room_mb(size_mb):
    """About what a partition of `size_mb` holds once it is XFS: a hundredth
    goes to the filesystem's own log and tables."""
    return size_mb - size_mb // 100


# The SnapRAID run going in the background (background_run): one at a time,
# its progress in the state for the census, and the thread itself so a
# state left by an agent that restarted mid-run is told from a live one.
_BG = {"thread": None, "what": ""}


def bg_alive():
    t = _BG.get("thread")
    return bool(t and t.is_alive())


def array_now():
    """{policy, mount, data: [{slot, id, fs, size_mb, used_mb, mounted}],
    parity: [...], last_sync, last_scrub, last_check, status, running} for
    the census; {} where no array is recorded."""
    rec = read_record()
    if not rec:
        return {}
    # A run the state says is going with nothing behind it stopped with
    # the agent (a restart, an update, a power cut): said once, and Sync
    # now resumes a sync from the content files SnapRAID saved as it went.
    st = _live()

    def row(kind, x):
        m = slot_mount(kind, x)
        mounted = os.path.ismount(m)
        size, used = _df(m) if mounted else (0, 0)
        return {"slot": int(x["slot"]), "id": str(x.get("id") or "")[:120], "fs": str(x.get("fs") or "")[:8],
                "size_mb": size, "used_mb": used, "mounted": mounted}
    return {"policy": str(rec.get("policy") or "mfs"), "mount": merged_of(rec), "mounted": os.path.ismount(merged_of(rec)),
            "adopted": rec.get("adopted") is True, "moves": moves_of(rec.get("moves")), "last_move": int(st.get("last_move") or 0),
            "data": [row("d", d) for d in rec.get("data") or []][:MAX_DATA],
            "parity": [row("p", p) for p in rec.get("parity") or []][:MAX_PARITY],
            "last_sync": int(st.get("last_sync") or 0), "last_scrub": int(st.get("last_scrub") or 0),
            "last_check": int(st.get("last_check") or 0), "status": str(st.get("status") or "")[:400],
            "running": str(st.get("running") or "")[:16], "progress": str(st.get("progress") or "")[:40],
            # The last full parity check; its key's presence
            # says this agent has the verb.
            "verify": st.get("verify") if isinstance(st.get("verify"), dict) else {}}


PROGRESS_RE = re.compile(r"(\d{1,3})%,\s*(\d+) MB(?:,\s*(\d+) MB/s)?")
COUNT_RE = re.compile(r"(\d+) (file|io|data|recovered|unrecoverable) errors?")


def counts(text):
    """SnapRAID's closing counts: {"file", "io", "data", "recovered",
    "unrecoverable"} errors, the last of each it said."""
    out = {}
    for n, kind in COUNT_RE.findall(text or ""):
        out[kind] = int(n)
    return out


def scrub_log(path):
    """SnapRAID's log of a run (-l): ({"file", "io", "data", "recovered",
    "unrecoverable"} from its summary, [each file it named with an error,
    relative to its disk])."""
    counts_, files = {}, []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                m = re.match(r"summary:error_(file|io|data|recovered|unrecoverable):(\d+)", line)
                if m:
                    counts_[m.group(1)] = int(m.group(2))
                m = re.match(r"error:\d+:[^:]+:(.+?): \w+ error", line)
                if m and m.group(1) not in files:
                    files.append(m.group(1))
    except OSError:
        pass
    return counts_, files[:1000]


def run_watched(argv, say, progress, timeout=172800, job=None):
    """A SnapRAID run whose lines go to the job and whose progress line
    ("45%, 1234 MB, 120 MB/s ...", redrawn with a carriage return) is handed
    to `progress` as it moves: (exit code, all it said). It runs in a group
    of its own, and `job` holds it as its process while it runs, so a job
    canceled ends the run with it."""
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    if job is not None:
        with contextlib.suppress(AttributeError):
            job.proc = proc
        if getattr(job, "canceled", False):      # asked to stop while it was starting
            with contextlib.suppress(OSError):
                os.killpg(proc.pid, 15)
    said, buf, end = [], b"", time.time() + timeout
    while True:
        chunk = proc.stdout.read1(4096) if hasattr(proc.stdout, "read1") else proc.stdout.read(4096)
        if not chunk:
            break
        buf += chunk
        while True:
            cut = min([i for i in (buf.find(b"\n"), buf.find(b"\r")) if i >= 0], default=-1)
            if cut < 0:
                break
            line, buf = buf[:cut].decode("utf-8", "replace"), buf[cut + 1:]
            m = PROGRESS_RE.search(line)
            if m:
                progress(int(m.group(1)), int(m.group(3) or 0))
            elif line.strip():
                said.append(line)
                say(line + "\n")
        if time.time() > end:
            with contextlib.suppress(OSError):
                os.killpg(proc.pid, 9)
            say("stopped: it ran past its time\n")
            break
    if buf.strip():
        said.append(buf.decode("utf-8", "replace"))
        say(said[-1] + "\n")
    rc = proc.wait()
    if job is not None:
        with contextlib.suppress(AttributeError):
            job.proc = None
    return rc, "\n".join(said)


def _close(fds):
    for fd in fds:
        with contextlib.suppress(OSError):
            os.close(fd)


def _held_dir(path, fds, like=None):
    """A descriptor on the folder at `path` (added to `fds`), its last part
    opened through no link; made where it is not, with the mode and owner of
    the folder `like` is a descriptor on."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        if like is None:
            raise
        st = os.fstat(like)
        os.mkdir(path, 0o700)
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        os.fchown(fd, st.st_uid, st.st_gid)
        os.fchmod(fd, st.st_mode & 0o7777)
    fds.append(fd)
    return fd


def _walk_held(top, rel, fds, like_top=None):
    """A descriptor on the folder `rel` under the folder `top` is a
    descriptor on (added to `fds`), each part opened through no link: OSError
    at a link, at anything not a folder, at a part that is not there. With
    `like_top`, a part not there is made with the mode and owner of the same
    part under it."""
    fd, like_fd = top, like_top
    for part in [x for x in rel.split("/") if x]:
        if part in (".", ".."):
            raise OSError(f"{rel} climbs with {part}")
        if like_top is not None:
            like_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=like_fd)
            fds.append(like_fd)
        try:
            nfd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
        except FileNotFoundError:
            if like_top is None:
                raise
            st = os.fstat(like_fd)
            os.mkdir(part, 0o700, dir_fd=fd)
            nfd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            fds.append(nfd)
            os.fchown(nfd, st.st_uid, st.st_gid)
            os.fchmod(nfd, st.st_mode & 0o7777)
            fd = nfd
            continue
        fds.append(nfd)
        fd = nfd
    return fd


class ArrayMixin:
    """Agent's array jobs: one of the parts class Agent (agent.py) is made of."""

    def array_pass(self):
        """Once a minute: a recorded array whose mounts are missing (a disk
        back after a reboot without it) mounted again from fstab."""
        rec = read_record()
        if not rec or os.geteuid() != 0:
            return
        # An array taken over: the adoption's pass mounts its data disks
        # and its merged tree; only the parity is this one's.
        for kind, key in (("p", "parity"),) if rec.get("adopted") else (("d", "data"), ("p", "parity")):
            for x in rec.get(key) or []:
                m = slot_mount(kind, x)
                if not os.path.ismount(m) and os.path.isdir(m):
                    subprocess.run(["mount", m], capture_output=True, timeout=60, check=False)
        # The merged tree only over every data disk mounted: mergerfs reads
        # its glob at mount, and a disk missing then is left out of it.
        if rec.get("data") and not rec.get("adopted") and not os.path.ismount(MOUNT) and os.path.isdir(MOUNT) \
                and all(os.path.ismount(slot_mount("d", x)) for x in rec["data"]):
            subprocess.run(["mount", MOUNT], capture_output=True, timeout=60, check=False)

    def _mover(self, job, moves, root=None, age_s=600):
        """The mover, for an array taken over: each share's files from the
        place its entry names to the other (a pool, or the data disks by
        /mnt/user0). Left for next time, said: a file written in the last ten
        minutes, one a process holds open, and one whose path is on the other
        side already (the copy there is the one the merged tree shows, and it
        is never overwritten). Nothing moves unless both places are mounted
        (an empty mount point is the stick's memory) and neither share folder
        is a link. The folders it empties are removed, the share's own and
        any it did not empty kept. 0, or rsync's exit."""
        from . import adopt
        root = root or adopt.mnt()
        say, worst = job.say, 0
        now = time.time()
        held = None
        for mv in moves:
            if not mv.get("from") or not mv.get("to"):
                continue
            said = {"array": "the data disks"}
            src, dst = place_of(root, mv["from"], mv["share"]), place_of(root, mv["to"], mv["share"])
            if not os.path.isdir(src) or os.path.islink(src):
                if os.path.islink(src):
                    say(f"{mv['share']}: its folder on {said.get(mv['from'], mv['from'])} is a link, and the mover never follows one: left\n")
                continue
            down = [said.get(k, k) for k, d in ((mv["from"], src), (mv["to"], dst)) if not _mounted(os.path.dirname(d))]
            if down:
                say(f"{mv['share']}: {' and '.join(down)} {'is' if len(down) == 1 else 'are'} not mounted, so nothing moves "
                    "(a file put in an empty mount point would be in memory)\n")
                worst = worst or 1
                continue
            if os.path.islink(dst) or (os.path.exists(dst) and not os.path.isdir(dst)):
                say(f"{mv['share']}: its folder on {said.get(mv['to'], mv['to'])} is a link or not a folder, and the mover never writes through one: left\n")
                continue
            if held is None:
                held = _open_paths()
            files, kept, busy = [], 0, 0
            for here, _dirs, files_here in os.walk(src):
                for nm in files_here:
                    f = os.path.join(here, nm)
                    rel = os.path.relpath(f, src)
                    try:
                        st = os.lstat(f)
                    except OSError:
                        continue
                    if now - st.st_mtime < age_s:
                        continue
                    if f in held or os.path.join(root, "user", mv["share"], rel) in held:
                        busy += 1
                        continue
                    if os.path.lexists(os.path.join(dst, rel)):
                        kept += 1
                        continue
                    files.append(rel)
            if kept:
                say(f"{mv['share']}: {kept} file{'' if kept == 1 else 's'} left on {said.get(mv['from'], mv['from'])}: "
                    f"the same path is on {said.get(mv['to'], mv['to'])} already, and that copy is never overwritten\n")
            if busy:
                say(f"{mv['share']}: {busy} file{'' if busy == 1 else 's'} held open by a program, left for next time\n")
            if not files:
                continue
            say(f"{mv['share']}: {len(files)} file{'' if len(files) == 1 else 's'} from {said.get(mv['from'], mv['from'])} to {said.get(mv['to'], mv['to'])}\n")
            worst = worst or self._move_held(job, mv["share"], said.get(mv["from"], mv["from"]), src, dst, files)
        return worst

    def _move_held(self, job, share, where, src, dst, files):
        """The listed files moved a folder at a time, rsync handed each
        folder by a descriptor opened a part at a time through no link: a
        share's users write its tree, and a folder swapped for a link
        between the list and the copy took root's copy, and its removal of
        the source, wherever the link pointed. A folder made on the
        other side takes its source's mode and owner, as rsync's own did.
        The folders it empties are removed through descriptors as well."""
        say, worst = job.say, 0
        by_dir = {}
        for rel in files:
            by_dir.setdefault(os.path.dirname(rel), []).append(os.path.basename(rel))
        held = []
        try:
            s_top = _held_dir(src, held)
            d_top = _held_dir(dst, held, like=s_top)
        except OSError:
            say(f"{share}: its folder moved while the mover began, and it never follows a link: left\n")
            _close(held)
            return 1
        try:
            for d, names in sorted(by_dir.items()):
                fds = []
                try:
                    s_fd = _walk_held(s_top, d, fds)
                    d_fd = _walk_held(d_top, d, fds, like_top=s_top)
                except OSError:
                    say(f"{share}: {d} on {where} has a link along it or moved, and the mover never follows one: left\n")
                    worst = worst or 1
                    _close(fds)
                    continue
                with tempfile.NamedTemporaryFile("w", delete=False, suffix=".list") as fl:
                    fl.write("".join(x + "\0" for x in names))
                try:
                    # rsync itself leaves a source in place whose size or time
                    # changed while it was copied; --ignore-existing keeps a
                    # file that appeared on the other side since the list was
                    # made.
                    rc = self._sh(job, ["rsync", "-aHAXS", "--ignore-existing", "--remove-source-files", "--from0",
                                        f"--files-from={fl.name}", f"/proc/self/fd/{s_fd}/", f"/proc/self/fd/{d_fd}/"],
                                  timeout=86400, pass_fds=(s_fd, d_fd))
                finally:
                    os.unlink(fl.name)
                    _close(fds)
                worst = worst or rc
            emptied = set()
            for d in by_dir:
                while d:
                    emptied.add(d)
                    d = os.path.dirname(d)
            for d in sorted(emptied, key=lambda x: -x.count("/")):
                fds = []
                with contextlib.suppress(OSError):
                    os.rmdir(os.path.basename(d), dir_fd=_walk_held(s_top, os.path.dirname(d), fds))
                _close(fds)
        finally:
            _close(held)
        return worst

    def _landing(self, say, moves, pools, root=None):
        """Where each share's new files land: the merged tree of an array
        taken over puts a new file on the first pool that holds its folder,
        and on the data disks where none does (mergerfs's epff). So a share
        landing on a pool has its folder made there, and one landing on the
        array has its folder on the data disks; every other pool's folder of
        it is removed when empty. A folder with anything in it is never
        touched: new files may land there until the mover empties it, said."""
        from . import adopt
        root = root or adopt.mnt()
        for mv in moves:
            s, land = mv["share"], mv["land"]
            here = place_of(root, land, s)
            if not os.path.isdir(here) and os.path.ismount(os.path.dirname(here)):
                try:
                    st = os.stat(os.path.join(root, "user", s))
                except OSError:
                    st = None
                try:
                    _make_as(here, st)
                except OSError as e:
                    say(f"{s}: its folder could not be made on {land} ({e.strerror}), so its new files land where its folder already is\n")
                    continue
            for p in pools:
                d = os.path.join(root, p, s)
                if p == land or not os.path.isdir(d):
                    continue
                # A mount or a btrfs subvolume (a device of its own) is left
                # as it is, even empty.
                if os.path.ismount(d) or os.stat(d).st_dev != os.stat(os.path.dirname(d)).st_dev:
                    continue
                try:
                    os.rmdir(d)
                except OSError:
                    say(f"{s}: files are still on {p}, so its new files may land there until the mover takes them\n")

    def _array_takeover(self, job, cfg, rec, disks, snapraid, settle, run_snapraid):
        """Take an adopted array over: its data disks made
        writable where they are (/mnt/diskN, never formatted or
        repartitioned), SnapRAID's parity on its old parity disk's first
        partition, given a filesystem (its partition table never rewritten),
        and the first sync, which builds the parity from nothing. SnapRAID's
        content files are the only new thing on a data disk. `dry` says it
        all and changes nothing. (state, code)."""
        from . import adopt
        from .pools import by_id
        say, dry = job.say, cfg.get("dry") is True
        arec = adopt.read_record()
        plan_ = arec.get("plan") or {}
        if rec:
            say("refused: an array is here already\n")
            return "failed", 66
        if not plan_.get("mounts"):
            say("refused: nothing is adopted here: the old system's disks are adopted first\n")
            return "failed", 66
        datas = [m for m in plan_["mounts"] if adopt.DATA_RE.fullmatch(os.path.basename(m["where"]))]
        if plan_.get("zfs") and any(adopt.DATA_RE.fullmatch(str(z.get("slot") or "")) for z in plan_["zfs"]):
            say("refused: a ZFS data disk is not taken into SnapRAID here yet\n")
            return "failed", 64
        if not datas:
            say("refused: no adopted data disk to take over\n")
            return "failed", 66
        if not dry and str(cfg.get("confirm") or "") != "parity":
            say("refused: taking the array over overwrites the old parity, and takes the word parity as the confirmation\n")
            return "failed", 64
        if not dry and not shutil.which("mkfs.xfs"):
            say("refused: no mkfs.xfs on this machine to give the parity partition its filesystem; install Storage on its Features section first\n")
            return "failed", 65
        # The parity disk found again by what the adoption read of it (its
        # by-id link or serial), never by the kernel name it had then: a
        # stick plugged in or a reboot moves sdX to another disk, which this
        # would format.
        pars = []
        for x in (plan_.get("parity") or [])[:MAX_PARITY]:
            if not x.get("id"):
                say(f"refused: the parity disk was adopted as {x.get('dev') or 'a disk'} by its name alone, which may be another disk now: "
                    "release the adoption and adopt the old system again (Read only) so its parity disk is known by its serial, then take it over\n")
                return "failed", 66
            d = adopt.find_disk(list(disks.values()), x["id"])
            if d is not None:
                pars.append(d)
        if not pars:
            say("refused: the old system's parity disk is not on this machine: SnapRAID's parity needs a disk of its own\n")
            return "failed", 66
        unmounted = [m["where"] for m in datas if not _mounted(m["where"])]
        if unmounted:
            say(f"refused: {', '.join(unmounted)} {'is' if len(unmounted) == 1 else 'are'} not mounted: every data disk is mounted read-only "
                "before the array is taken over\n")
            return "failed", 66
        biggest = max(_df(m["where"])[0] for m in datas)
        need = max(parity_need_mb(m["where"]) for m in datas)
        parity, slot = [], 0
        for d in pars:
            slot += 1
            parts = d.get("parts") or []
            if d.get("system") or d.get("mounted"):
                say(f"refused: {d['name']}, the old parity disk, is {'the system disk' if d.get('system') else 'mounted'}\n")
                return "failed", 65
            if not parts:
                say(f"refused: {d['name']}, the old parity disk, has no partition, and its partition table is never rewritten here\n")
                return "failed", 65
            part = parts[0]["name"]
            held = parts[0].get("holds") or ""
            # A takeover that stopped after the parity took its filesystem
            # is taken up again: the partition this gave it, by its label.
            again = held == "xfs" and _out(["blkid", "-s", "LABEL", "-o", "value", f"/dev/{part}"]).strip() == f"aerie-p{slot}"
            if held not in ("nothing", "") and not again:
                say(f"refused: {part}, the old parity disk's partition, holds {held}: only a partition holding no filesystem is given one\n")
                return "failed", 65
            if d.get("size_mb", 0) < biggest:
                say(f"refused: {d['name']} is smaller than the largest data disk, so it cannot hold SnapRAID's parity\n")
                return "failed", 64
            # ...and what the fullest data disk holds has to fit in the
            # parity partition as a file on a filesystem of its own: a
            # disk of the same size as a full data disk is short by the
            # filesystem's overhead and by each file's last block, and the
            # first sync would end out of parity with the old one gone.
            room = parity_room_mb(parts[0].get("size_mb") or d.get("size_mb", 0))
            if need > room:
                say(f"refused: {part} holds about {room // 1024} GB as a parity disk and the fullest data disk needs about "
                    f"{need // 1024} GB of parity: free about {(need - room) // 1024 + 1} GB on it, or use a larger parity disk\n")
                return "failed", 64
            parity.append({"slot": slot, "dev": d["name"], "part": part, "again": again})
        say("Taking the array over, as SnapRAID's: " + "; ".join(f"{os.path.basename(m['where'])} at {m['where']}, made writable where it is" for m in datas) + "\n")
        for p in parity:
            say(f"p{p['slot']}: {p['part']} on {p['dev']} given an xfs filesystem for SnapRAID's parity file; the old system's parity on it is gone, "
                "so going back to it takes its own parity sync\n")
        say("The first sync builds the parity from nothing: the array is unprotected until it ends, hours for a large one\n")
        # Each share's places (where its new files land, and the mover's
        # from and to), held to the pools in front of the data disks.
        pools = adopted_pools()
        moves = moves_of(cfg.get("moves"), pools)
        for line in moves_said(moves):
            say(line + "\n")
        if dry:
            say("dry run: nothing changed\n")
            return "succeeded", 0
        # The data disks writable, where they are.
        plan_["mounts"] = [{**m, "ro": False} if m in datas else m for m in plan_["mounts"]]
        plan_["merged"] = {w: [b[:-3] + "=RW" if b.endswith("=RO") else b for b in br] for w, br in (plan_.get("merged") or {}).items()}
        # A new file lands on the first pool holding its share's folder, and
        # on the data disks where none does: each share's landing is then
        # where its folder is (_landing), as the old system's was per share.
        plan_["user_create"] = "epff"
        arec.update(plan=plan_, writable=True)
        adopt.write_record(arec)
        adopt.write_fstab(plan_)
        for w in sorted(plan_.get("merged") or {}, reverse=True):
            if os.path.ismount(w):
                self._sh(job, ["umount", "-l", w], timeout=60)
        for m in datas:
            if os.path.ismount(m["where"]):
                self._sh(job, ["umount", m["where"]], timeout=120)
            if self._sh(job, ["mount", "-T", env_or("AERIE_ADOPT_FSTAB", adopt.FSTAB), m["where"]], timeout=120) != 0:
                for w in sorted(plan_.get("merged") or {}):
                    self._sh(job, ["mount", "-T", env_or("AERIE_ADOPT_FSTAB", adopt.FSTAB), w], timeout=60)
                say(f"{m['where']} did not mount writable (above): stopped before the parity disk was touched. The disks before it are "
                    "writable now, so the old system's parity no longer matches them; run the takeover again once it mounts\n")
                return "failed", 1
        for w in sorted(plan_.get("merged") or {}):
            self._sh(job, ["mount", "-T", env_or("AERIE_ADOPT_FSTAB", adopt.FSTAB), w], timeout=60)
        self._landing(say, moves, pools)
        new = {"policy": "adopted", "adopted": True, "data": [], "parity": [], "moves": moves}
        for m in datas:
            new["data"].append({"slot": int(os.path.basename(m["where"])[4:]), "id": m.get("what", ""), "uuid": m["what"].split("=", 1)[-1],
                                "fs": m["fs"], "where": m["where"]})
        for p in parity:
            if p["again"]:
                say(f"{p['part']} has the xfs an earlier takeover gave it: kept\n")
            elif self._sh(job, ["mkfs.xfs", "-L", f"aerie-p{p['slot']}", f"/dev/{p['part']}"], timeout=600) != 0:
                say(f"{p['part']} did not take xfs (above): the data disks are writable, and no parity is kept yet\n")
                return "failed", 1
            uuid = _out(["blkid", "-s", "UUID", "-o", "value", f"/dev/{p['part']}"]).strip()
            if not uuid:
                say(f"{p['part']} was given xfs but blkid gives it no UUID to mount it by: the data disks are writable, and no parity is kept yet; "
                    "run the takeover again\n")
                return "failed", 1
            new["parity"].append({"slot": p["slot"], "id": by_id(p["dev"]), "uuid": uuid, "fs": "xfs"})
        rec.clear()
        rec.update(new)
        stale_content()
        settle()
        for p in new["parity"]:
            m = slot_mount("p", p)
            os.makedirs(m, exist_ok=True)
            if not os.path.ismount(m) and self._sh(job, ["mount", m], timeout=60) != 0:
                say(f"{m} did not mount (above): run Sync now once it does\n")
                return "failed", 1
        arec["taken"] = True
        adopt.write_record(arec)
        # The first sync builds the parity from nothing, hours for a large
        # array: run in the background, so this job ends and the machine's
        # other jobs (a system pool, a spaces folder) are not held behind
        # it; its progress is the array's, on This
        # machine and the Storage page.
        why = self.background_run("sync", [snapraid, "sync"], key="last_sync", rec=rec)
        if why:
            say(f"taken over, but the first sync did not start: {why}\n")
            self.hello_again("the array was taken over")
            return "failed", 1
        say("taken over: the parity is being built in the background, hours for a large array; the array is unprotected until it ends, "
            "and its progress is on the Nodes page and the Storage page\n")
        self.hello_again("the array was taken over")
        return "succeeded", 0

    def background_run(self, what, argv, key=None, rec=None, timeout=172800, then=None):
        """A long SnapRAID run (a sync, a scrub) on a thread of its own, the
        job that asked for it ending at once: its progress in the array's
        state every ten seconds for the census, the lines it says in the
        agent's journal, and last_* and status set when it ends, `then`
        called when it ended well. "" when it started, else why not (one at
        a time; a disk not mounted; a disk not rebuilt yet)."""
        rec = rec if rec is not None else read_record()
        st = _live()
        if st.get("running"):
            return f"a {st['running']} is running on the array already; one at a time"
        if what == "sync" and rec.get("rebuilding"):
            return f"{rec['rebuilding']} is not rebuilt from parity yet, and a sync would drop from the parity every file not back on it"
        missing = unmounted_slots(rec)
        if missing:
            return (f"{', '.join(missing)} {'is' if len(missing) == 1 else 'are'} not mounted, and SnapRAID run without "
                    f"{'it' if len(missing) == 1 else 'them'} would write its parity into memory or read a missing disk as emptied")
        content_dirs(rec)
        _state_set(running=what, progress="", bg=True, status="")
        last = [0.0]

        def progressed(pct, rate):
            if time.time() - last[0] >= 10 or pct >= 100:
                last[0] = time.time()
                _state_set(progress=f"{pct}%" + (f", {rate} MB/s" if rate else ""))

        def run():
            began = time.time()
            log(f"array: {what} started in the background")
            try:
                rc, text = run_watched(argv, lambda line: None, progressed, timeout=timeout)
            except OSError as e:
                rc, text = 1, f"{argv[0]}: {e}"
            took = int(time.time() - began)
            tail = " ".join(text.splitlines()[-3:])[:400]
            if rc == 0:
                if then:
                    then()
                _state_set(running="", progress="", bg=False, status="", **({key: int(time.time())} if key else {}))
                log(f"array: {what} finished in {took} s")
            else:
                _state_set(running="", progress="", bg=False, status=f"the {what} failed ({rc}): {tail}"[:400])
                log(f"array: {what} failed ({rc}) after {took} s: {tail}")
            with contextlib.suppress(Exception):
                self.hello_again(f"the array's {what} ended")
        t = threading.Thread(target=run, name=f"array-{what}", daemon=True)
        _BG.update(thread=t, what=what)
        t.start()
        return ""

    def _apply_storage_array(self, job, cfg):
        say = job.say
        mergerfs, snapraid = shutil.which("mergerfs"), shutil.which("snapraid")
        if not mergerfs or not snapraid or os.geteuid() != 0:
            say("refused: an array is made by mergerfs and SnapRAID as root, and this agent lacks one of them or is not root (the storage feature installs them)\n")
            return "failed", 77
        action = str(cfg.get("array") or "")
        if action not in ACTIONS:
            say(f"refused: {action or 'no action'} is not an array action (one of {', '.join(ACTIONS)})\n")
            return "failed", 64
        rec = read_record()
        disks = {d["name"]: d for d in disks_now(smart=False)}
        wipe = cfg.get("wipe") is True

        def disk_ok(n):
            d = disks.get(n)
            if not d:
                say(f"refused: {n} is not a disk this machine lists\n")
                return False
            if d.get("system"):
                say(f"refused: {n} is the system disk, which never goes into the array\n")
                return False
            if (why := moved(n, d, cfg.get("ids"))):
                say(f"refused: {why}\n")
                return False
            # Anything mounted on it is in use, wipe or not.
            if d.get("mounted"):
                say(f"refused: {n} has something mounted on it\n")
                return False
            held = [p for p in d.get("parts") or [] if p.get("holds") not in ("nothing", "")] or ([d] if d.get("holds") not in ("nothing", "") else [])
            # ...and a partition table at all is something, though blkid may
            # not know what its partitions hold (an encrypted volume, a raw
            # image): only a wipe the job asked for overwrites it.
            if (held or d.get("parts")) and not wipe:
                said = held[0].get("holds") if held else "partitions"
                say(f"refused: {n} holds {said}; the job must say to wipe it\n")
                return False
            return True

        def make_fs(n, fs, label):
            """The whole disk one filesystem, labeled; its UUID back, or ""
            with why said."""
            if wipe and self._sh(job, ["wipefs", "-a", f"/dev/{n}"], timeout=120) != 0:
                say(f"{n}'s old signatures did not come off (wipefs above): it is not formatted\n")
                return ""
            # -f only where the job said to wipe: without it mkfs keeps its own
            # refusal of a disk that holds something it can see.
            force = ["-f"] if wipe else []
            argv = ["mkfs.xfs", *force, "-L", label, f"/dev/{n}"] if fs == "xfs" else ["mkfs.btrfs", *force, "-L", label, f"/dev/{n}"]
            if self._sh(job, argv, timeout=600) != 0:
                say(f"{n} did not take {fs} (above)\n")
                return ""
            uuid = _out(["blkid", "-s", "UUID", "-o", "value", f"/dev/{n}"]).strip()
            if not uuid:
                say(f"{n} was formatted but blkid gives it no UUID\n")
            return uuid

        def mount_all():
            for kind, key in (("d", "data"), ("p", "parity")):
                for x in rec.get(key) or []:
                    m = mount_of(kind, int(x["slot"]))
                    os.makedirs(m, exist_ok=True)
                    if not os.path.ismount(m) and self._sh(job, ["mount", m], timeout=60) != 0:
                        return False
            os.makedirs(MOUNT, exist_ok=True)
            if os.path.ismount(MOUNT):
                # mergerfs reads its branches' glob at mount: the tree is
                # remounted so a disk added or replaced is in it (a file
                # open through it at that moment sees an error once).
                self._sh(job, ["umount", "-l", MOUNT], timeout=60)
            return self._sh(job, ["mount", MOUNT], timeout=60) == 0

        def settle():
            write_fstab(rec)
            write_atomic(env_or("AERIE_SNAPRAID_CONF", SNAPRAID_CONF), render_snapraid(rec))
            os.makedirs(os.path.dirname(CONTENT), exist_ok=True)
            content_dirs(rec)
            write_record(rec)

        def run_snapraid(what, *extra, key=None, timeout=86400):
            if what == "sync" and rec.get("rebuilding"):
                say(f"refused: {rec['rebuilding']} is not rebuilt from parity yet, and a sync would drop from the parity every file not back on it\n")
                return 65
            missing = unmounted_slots(rec)
            if missing:
                say(f"refused: {', '.join(missing)} {'is' if len(missing) == 1 else 'are'} not mounted, and SnapRAID run without "
                    f"{'it' if len(missing) == 1 else 'them'} would write its parity into memory or read a missing disk as emptied: "
                    "nothing run\n")
                return 65
            content_dirs(rec)
            _state_set(running=what)
            try:
                rc = self._sh(job, [snapraid, what, *extra], timeout=timeout)
            finally:
                _state_set(running="")
            if rc == 0 and key:
                _state_set(**{key: int(time.time())})
            return rc

        # Nothing is formatted, added or swapped under a run, and no disk
        # joins or leaves while another's rebuild is unfinished: only that
        # disk's own slot may be replaced again.
        if action in ("create", "add", "replace"):
            if _live().get("running"):
                say(f"refused: a {_state()['running']} is running on the array already; one at a time\n")
                return "failed", 75
            if rec.get("rebuilding") and not (action == "replace" and str(cfg.get("which") or "") == rec["rebuilding"]):
                say(f"refused: {rec['rebuilding']} is not rebuilt from parity yet; Sync now goes on with it, and the array changes after it ends\n")
                return "failed", 75
        fs = str(cfg.get("fs") or "xfs")
        if action == "create":
            data = [str(x) for x in (cfg.get("data") or []) if isinstance(x, str)]
            parity = [str(x) for x in (cfg.get("parity") or []) if isinstance(x, str)]
            policy = str(cfg.get("policy") or "mfs")
            if rec:
                say("refused: an array is here already; add to it, or destroy it first\n")
                return "failed", 66
            if fs not in FS or policy not in POLICIES:
                say(f"refused: a filesystem is one of {', '.join(FS)} and a policy one of {', '.join(POLICIES)}\n")
                return "failed", 64
            if not 1 <= len(data) <= MAX_DATA or not 1 <= len(parity) <= MAX_PARITY or len(set(data + parity)) != len(data) + len(parity):
                say(f"refused: an array takes 1 to {MAX_DATA} data disks and 1 or {MAX_PARITY} parity disks, each once; {len(data)} and {len(parity)} named\n")
                return "failed", 64
            if not all(disk_ok(n) for n in data + parity):
                return "failed", 65
            biggest = max(disks[n]["size_mb"] for n in data)
            small = [n for n in parity if disks[n]["size_mb"] < biggest]
            if small:
                say(f"refused: a parity disk is at least as large as the largest data disk; {', '.join(small)} is smaller\n")
                return "failed", 64
            # The tool first, before any disk is written: a missing one was
            # found after the first disk's table was already wiped.
            if not shutil.which("mkfs.xfs" if fs == "xfs" else "mkfs.btrfs"):
                say(f"refused: no mkfs for {fs} on this machine; install Storage on its Features section first\n")
                return "failed", 65
            stale_content()
            rec = {"policy": policy, "data": [], "parity": [], "made": int(time.time())}
            say(f"array create: {len(data)} data disk(s) as {fs}, {len(parity)} parity, {POLICIES[policy]}\n")
            done = []

            def stopped(n):
                # What was written before the stop, said, since no record of
                # an array holds it: those disks are formatted and in none.
                left = [x for x in done if x != n]
                if not left:
                    say("the array was not made; no disk was written before the stop\n")
                else:
                    one = len(left) == 1
                    say(f"the array was not made; {', '.join(left)} {'was' if one else 'were'} formatted already and "
                        f"{'is' if one else 'are'} in no array: create again with wipe to use {'it' if one else 'them'}\n")
                return "failed", 1
            for i, n in enumerate(data, 1):
                uuid = make_fs(n, fs, f"bb-d{i}")
                if not uuid:
                    return stopped(n)
                done.append(n)
                rec["data"].append({"slot": i, "id": by_id(n), "uuid": uuid, "fs": fs})
            for i, n in enumerate(parity, 1):
                uuid = make_fs(n, fs, f"bb-p{i}")
                if not uuid:
                    return stopped(n)
                done.append(n)
                rec["parity"].append({"slot": i, "id": by_id(n), "uuid": uuid, "fs": fs})
            settle()
            if not mount_all():
                return "failed", 1
            rc = run_snapraid("sync", key="last_sync", timeout=3600)
        elif action in ("add", "replace") and rec.get("adopted"):
            say("refused: an array taken over keeps its disks as the old system laid them out; adding or replacing a disk is not done on it yet\n")
            return "failed", 64
        elif action == "takeover":
            return self._array_takeover(job, cfg, rec, disks, snapraid, settle, run_snapraid)
        elif action == "moves":
            # A share's places changed (where its new files land, the
            # mover's from and to), the rest kept.
            if not rec.get("adopted"):
                say("refused: a share's places are for an array taken over, whose pools are in front of its data disks\n")
                return "failed", 66
            pools = adopted_pools()
            asked = moves_of(cfg.get("moves"), pools)
            if not asked or len(asked) != len(cfg.get("moves") or []):
                say(f"refused: each share's places are a pool in front of the data disks ({', '.join(pools) or 'none'}) or the array, the mover's two different\n")
                return "failed", 64
            kept = {m["share"]: m for m in moves_of(rec.get("moves"))}
            kept.update({m["share"]: m for m in asked})
            rec["moves"] = list(kept.values())[:MAX_MOVES]
            write_record(rec)
            for line in moves_said(asked):
                say(line + "\n")
            self._landing(say, asked, pools)
            rc = 0
        elif action == "mover":
            if not rec.get("adopted"):
                say("refused: the mover is for an array taken over, whose pools take new files first\n")
                return "failed", 66
            if _live().get("running"):
                say(f"refused: a {_state()['running']} is running on the array already; one at a time\n")
                return "failed", 75
            _state_set(running="mover")
            try:
                moves = moves_of(rec.get("moves"))
                rc = self._mover(job, moves)
                self._landing(say, moves, adopted_pools())
            finally:
                _state_set(running="")
            if rc == 0:
                _state_set(last_move=int(time.time()))
            self.hello_again("the mover ran")
            return ("succeeded", 0) if rc == 0 else ("failed", rc)
        elif action == "add":
            n = str(cfg.get("disk") or "")
            if not rec:
                say("refused: no array here yet\n")
                return "failed", 66
            if len(rec["data"]) >= MAX_DATA or not disk_ok(n):
                return "failed", 65
            fs = rec["data"][0].get("fs", "xfs") if rec["data"] else fs
            biggest = max(disks[n]["size_mb"], *(_df(mount_of("d", int(d["slot"])))[0] for d in rec["data"]))
            small = [p for p in rec["parity"] if _df(mount_of("p", int(p["slot"])))[0] < biggest]
            if small:
                say(f"refused: {n} is larger than the parity disk p{small[0]['slot']}; parity is at least as large as every data disk\n")
                return "failed", 64
            slot = max((int(d["slot"]) for d in rec["data"]), default=0) + 1
            say(f"array add: {n} as d{slot}, {fs}\n")
            uuid = make_fs(n, fs, f"bb-d{slot}")
            if not uuid:
                return "failed", 1
            rec["data"].append({"slot": slot, "id": by_id(n), "uuid": uuid, "fs": fs})
            settle()
            if not mount_all():
                return "failed", 1
            rc = run_snapraid("sync", key="last_sync")
        elif action == "replace":
            which, n = str(cfg.get("which") or ""), str(cfg.get("new") or "")
            m = SLOT_RE.fullmatch(which)
            if not rec or not m:
                say(f"refused: replace takes the slot to replace (d2, p1) and the new disk; {which or 'nothing'} named\n")
                return "failed", 64
            kind, slot = m.group(1), int(m.group(2))
            rows = rec["data"] if kind == "d" else rec["parity"]
            old = next((x for x in rows if int(x["slot"]) == slot), None)
            if not old:
                say(f"refused: the array has no {which}\n")
                return "failed", 66
            if not disk_ok(n):
                return "failed", 65
            if kind == "d":
                biggest = max(disks[n]["size_mb"], *(_df(mount_of("d", int(d["slot"])))[0] for d in rec["data"] if int(d["slot"]) != slot))
                if any(_df(mount_of("p", int(p["slot"])))[0] < biggest for p in rec["parity"]):
                    say(f"refused: {n} is larger than a parity disk; parity is at least as large as every data disk\n")
                    return "failed", 64
            else:
                biggest = max((_df(mount_of("d", int(d["slot"])))[0] for d in rec["data"]), default=0)
                if disks[n]["size_mb"] < biggest:
                    say(f"refused: {n} is smaller than the largest data disk, which a parity disk may not be\n")
                    return "failed", 64
            mnt = mount_of(kind, slot)
            if os.path.ismount(mnt):
                self._sh(job, ["umount", "-l", mnt], timeout=60)
            say(f"array replace {which}: {old.get('id')} with {n} ({by_id(n)})\n")
            uuid = make_fs(n, old.get("fs", fs), f"bb-{which}")
            if not uuid:
                return "failed", 1
            old.update(id=by_id(n), uuid=uuid)
            # The record names the new disk from here on, and says its
            # files are not back yet until the rebuild ends well: a sync
            # before then would take every file not yet rebuilt out of the
            # parity, so none is run while it is said.
            if kind == "d":
                rec["rebuilding"] = f"d{slot}"
            settle()
            if not mount_all():
                return "failed", 1
            if kind == "d":
                say(f"rebuilding d{slot} from parity: the array is readable meanwhile, slower\n")
                rc = run_snapraid("fix", "-d", f"d{slot}")
                if rc == 0:
                    rec.pop("rebuilding", None)
                    write_record(rec)
                    rc = run_snapraid("sync", key="last_sync")
                else:
                    _state_set(status=f"d{slot} is not rebuilt from parity yet; Sync now goes on with it")
            else:
                say(f"rebuilding parity on p{slot}: the array is unprotected until this ends\n")
                rc = run_snapraid("sync", "-F", key="last_sync")
        elif action == "verify":
            # Check parity: every block of every data disk
            # read back against the parity, not the scrub's sampled part;
            # what differs is corrected only when asked, its count said first.
            if not rec:
                say("refused: no array here yet\n")
                return "failed", 66
            if _live().get("running"):
                say(f"refused: a {_state()['running']} is running on the array already; one at a time\n")
                return "failed", 75
            missing = unmounted_slots(rec)
            if missing:
                say(f"refused: {', '.join(missing)} {'is' if len(missing) == 1 else 'are'} not mounted: nothing is read or corrected "
                    "until every disk of the array is\n")
                return "failed", 65
            content_dirs(rec)
            _state_set(running="verify", progress="")
            last = [0.0]

            def progressed(pct, rate):
                if time.time() - last[0] >= 10 or pct >= 100:
                    last[0] = time.time()
                    _state_set(progress=f"{pct}%" + (f", {rate} MB/s" if rate else ""))
            try:
                say("reading every block of every data disk back against the parity: hours for a large array\n")
                with tempfile.TemporaryDirectory() as td:
                    log1 = os.path.join(td, "scrub.log")
                    rc, _text = run_watched([snapraid, "scrub", "-p", "full", "-l", log1], say, progressed, job=job)
                    if getattr(job, "canceled", False):
                        say("stopped\n")
                        return "failed", 130
                    c, files = scrub_log(log1)
                    found = c.get("data", 0) + c.get("io", 0) + c.get("file", 0)
                    fixed = unfixed = 0
                    if found and cfg.get("correct") is True:
                        say(f"{found} block{'' if found == 1 else 's'} differ from the parity: correcting them\n")
                        _state_set(running="fix", progress="")
                        # SnapRAID marks a block whose parity was wrong for
                        # -e; a file whose own hash failed it names in its
                        # log, and is fixed by name.
                        runs = [[snapraid, "-e", "fix"]]
                        plain = [f for f in files if not re.search(r"[*?\[\]\\]", f)]
                        if files and len(plain) == len(files) and len(files) <= 200:
                            runs.append([snapraid, "fix", *[x for f in files for x in ("-f", "/" + f)]])
                        elif files:
                            runs.append([snapraid, "fix"])
                        for k, argv in enumerate(runs):
                            logk = os.path.join(td, f"fix{k}.log")
                            run_watched([*argv[:1], "-l", logk, *argv[1:]], say, progressed, job=job)
                            if getattr(job, "canceled", False):
                                say("stopped\n")
                                return "failed", 130
                            ck, _f = scrub_log(logk)
                            fixed += ck.get("recovered", 0)
                            unfixed += ck.get("unrecoverable", 0)
                        unfixed = max(unfixed, found - fixed) if not fixed and not unfixed else unfixed
                    elif found:
                        say(f"{found} block{'' if found == 1 else 's'} differ from the parity; Correct what differs was not ticked, so nothing was written\n")
                    if found:
                        rc = 0
                _state_set(last_verify=int(time.time()), verify={"at": int(time.time()), "ok": rc == 0, "found": found,
                                                                  "fixed": fixed, "unfixed": unfixed,
                                                                  "corrected": cfg.get("correct") is True})
            finally:
                _state_set(running="", progress="")
        elif action in ("sync", "scrub", "check"):
            if not rec:
                say("refused: no array here yet\n")
                return "failed", 66
            if _live().get("running"):
                say(f"refused: a {_state()['running']} is running on the array already; one at a time\n")
                return "failed", 75
            if action == "sync" and SLOT_RE.fullmatch(str(rec.get("rebuilding") or "")):
                # A rebuild that stopped half-way goes on before any sync.
                which = rec["rebuilding"]

                def rebuilt():
                    now = read_record()
                    if now.pop("rebuilding", None):
                        write_record(now)
                why = self.background_run("fix", [snapraid, "fix", "-d", which], rec=rec, then=rebuilt)
                if why:
                    say(f"refused: {why}\n")
                    return "failed", 75
                say(f"{which} was not rebuilt from parity to its end, so its rebuild goes on in the background before anything is synced: "
                    "its progress is on the Storage page; sync once it ends\n")
                self.hello_again("the array's rebuild went on")
                return "succeeded", 0
            if action == "check":
                rc = run_snapraid("status", key="last_check", timeout=3600)
                _state_set(status=" ".join(job.text().splitlines()[-3:])[:400] if hasattr(job, "text") else "")
            else:
                # Hours for a large array: in the background, the job ending
                # now, so nothing else on the machine waits behind it.
                why = self.background_run(action, [snapraid, action], key=f"last_{action}", rec=rec)
                if why:
                    say(f"refused: {why}\n")
                    return "failed", 75
                say(f"{action} started in the background: its progress is on the Storage page, and the array's row says when it ends\n")
                self.hello_again(f"the array's {action} started")
                return "succeeded", 0
        else:
            if not rec:
                say("refused: no array here yet\n")
                return "failed", 66
            if str(cfg.get("confirm") or "") != "array":
                say("refused: destroying the array takes the word array again as the confirmation\n")
                return "failed", 64
            # SnapRAID's content files go with it, on the system and on each
            # data disk, or the next array's first sync reads them as this
            # one's and refuses its disks as changed; on a disk taken
            # over from another system they are what this machine added.
            for path in [env_or("AERIE_SNAPRAID_CONTENT", CONTENT)] + [os.path.join(slot_mount("d", d), sub, ".snapraid.content")
                                                                     for d in rec.get("data") or [] for sub in (CONTENT_DIR, "")]:
                for p_ in (path, path + ".tmp", path + ".lock"):
                    with contextlib.suppress(OSError):
                        os.unlink(p_)
            if rec.get("adopted"):
                # Its data disks and /mnt/user stay the adoption's, writable;
                # the parity disk is unmounted and its SnapRAID parity forgotten.
                say("array destroy: SnapRAID's parity forgotten and its disk unmounted; the data disks stay where they are, as adopted\n")
            else:
                say("array destroy: unmounted and forgotten; every data disk keeps its files, readable on any Linux\n")
                if os.path.ismount(MOUNT):
                    self._sh(job, ["umount", "-l", MOUNT], timeout=60)
            for kind, key in (("p", "parity"),) if rec.get("adopted") else (("d", "data"), ("p", "parity")):
                for x in rec.get(key) or []:
                    m = slot_mount(kind, x)
                    if os.path.ismount(m):
                        self._sh(job, ["umount", "-l", m], timeout=60)
            if rec.get("adopted"):
                from . import adopt
                arec = adopt.read_record()
                if arec:
                    arec.pop("taken", None)
                    adopt.write_record(arec)
            rec = {}
            write_fstab(rec)
            for path in (env_or("AERIE_ARRAY_RECORD", RECORD), env_or("AERIE_SNAPRAID_CONF", SNAPRAID_CONF), env_or("AERIE_ARRAY_STATE", STATE)):
                try:
                    os.unlink(path)
                except OSError:
                    pass
            rc = 0
        self.hello_again(f"the array: {action}")
        return ("succeeded", 0) if rc == 0 else ("failed", rc)

