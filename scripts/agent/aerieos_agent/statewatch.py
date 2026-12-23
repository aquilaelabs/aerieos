"""What changes on a machine with no job to say so, told as it changes.

The census rides hello: every ten minutes, or when a job that changed the
machine asks for one. That is right for what a job does while it runs and
wrong for the rest: a VM asked to shut down is still running when its job
ends, one shut down from inside it had no job at all, and either way the
page said running until the next ten-minute hello. So the state that moves
by itself is watched here. Each watched part of the census has a cheap
question whose answer moves when the part would (its fingerprint) and the
census's own reader for it; every couple of seconds the fingerprints are
asked, and a part whose fingerprint moved is read and sent alone (the
controller's `part` verb), which the controller lays over the census it
keeps. A part whose reading is the census's slow kind (the disks, the
pools) has no reader of its own here: its fingerprint moving asks for a
hello, at most one in HELLO_FLOOR_S. A new kind of state that changes by
itself is a row in PARTS, never a hello of its own at the place it
changes.

A controller from before the verb answers that there is none: the change
is then said the way it always was, by a hello asked for again."""
import hashlib
import os
import re
import shutil
import threading
import time

from . import array, runners, vms
from .base import DOCKER_BIN, _run, log, log_once

# How often the loop looks, and how long a part that has not settled (a VM
# up with no address yet) is read again without a change.
EVERY_S = 2
UNSETTLED_EVERY_S = 6
UNSETTLED_FOR_S = 180
# The least time between two hellos one part asks for: a part that keeps
# moving (mounts while a pool imports its datasets) is one census, then
# one more when it has stopped.
HELLO_FLOOR_S = 20


def _vms_mark():
    """Every libvirt domain with its state, in one call: moves when a VM
    starts, stops, pauses, crashes, is made or is gone."""
    if not shutil.which("virsh"):
        return None
    return _run(vms.VIRSH + ["list", "--all"], timeout=10)


def _vms_read():
    """The census's VM keys, and whether they have settled: a running VM
    with no address yet will have one soon, with no change of state to say
    so."""
    mine = vms.vms_now()
    settled = all(v.get("ip") or v.get("state") != "running" for v in mine)
    return {"vms": mine, "vms_other": vms.vms_other()}, settled


def containers_mark():
    """A fingerprint of every container here, running or not: its name, its
    state and its health, hashed; None where there is no docker. The
    health, not the uptime: "Up 5 minutes (healthy)" moves every minute,
    and only its parenthesis is news."""
    docker = shutil.which(DOCKER_BIN)
    if not docker:
        return None
    out = _run([docker, "ps", "-a", "--format", "{{.Names}}\t{{.State}}\t{{.Status}}"], timeout=15)
    rows = []
    for line in out.splitlines():
        bits = line.split("\t")
        if len(bits) >= 3:
            health = re.search(r"\((\w+)\)", bits[2])
            rows.append("\t".join([bits[0], bits[1], health.group(1) if health else ""]))
    rows.sort()
    return hashlib.blake2b("\n".join(rows).encode(), digest_size=8).hexdigest()


# The filesystems a person's data is on. The kernel's own (proc, tmpfs,
# cgroup), a container's layers (overlay) and a namespace's handle (nsfs)
# come and go with every container and session, and are nobody's news.
DATA_FS = frozenset(("ext2", "ext3", "ext4", "xfs", "btrfs", "zfs", "nfs", "nfs4", "cifs", "smb3", "vfat", "exfat",
                     "ntfs", "ntfs3", "fuseblk", "fuse.mergerfs", "virtiofs", "9p", "iso9660", "udf"))


def _mounts_mark(path="/proc/self/mounts"):
    """What is mounted where, of the filesystems data lives on: moves when a
    disk or a share is mounted or let go, a pool is imported, or a mount
    drops. A snapshot ZFS mounts when its folder is looked into is not one."""
    try:
        with open(path) as f:
            rows = [ln.split()[:3] for ln in f]
    except OSError:
        return None
    return "\n".join(sorted(" ".join(r) for r in rows if len(r) == 3 and r[2] in DATA_FS and "/.zfs/" not in r[1]))


def _disks_mark(sys_block="/sys/block"):
    """The disks this machine has: moves when one is plugged in or pulled."""
    try:
        return " ".join(sorted(d for d in os.listdir(sys_block) if not d.startswith(("loop", "ram", "zram", "zd", "nbd", "dm-"))))
    except OSError:
        return None


def _pools_mark():
    """Each ZFS pool and its health: moves when one is imported, exported,
    degraded or whole again. None without zpool."""
    zpool = shutil.which("zpool")
    if not zpool:
        return None
    return _run([zpool, "list", "-H", "-o", "name,health"], timeout=15)


def _array_mark():
    """The array's own state file, as written: it moves every ten seconds of
    a sync, a scrub or a check, with how far it has come. None with no array."""
    try:
        st = os.stat(array.STATE)
    except OSError:
        return None
    return f"{st.st_mtime_ns} {st.st_size}"


def _array_read():
    return {"array": array.array_now()}, True


def _runners_mark():
    """Each CI runner here, whether it listens and whether it runs a job.
    None where there is none."""
    rows = [(d, bool(runners.runner_listening(d)), bool(runners.runner_busy(d))) for d, _ in runners.runner_dirs()]
    return repr(rows) if rows else None


# name: (fingerprint, reader, every). A fingerprint of None is a part this
# machine does not have (no libvirt, no docker), and nothing is read or sent
# for it. A reader of None is a part the whole census reads: its change asks
# for a hello. `every` is how many seconds apart its fingerprint is asked:
# a file read is asked every look, a command less often.
PARTS = {
    "vms": (_vms_mark, _vms_read, 2),
    "containers": (containers_mark, lambda: ({"ctr_digest": containers_mark() or ""}, True), 4),
    "mounts": (_mounts_mark, None, 2),
    "disks": (_disks_mark, None, 2),
    "pools": (_pools_mark, None, 10),
    "array": (_array_mark, _array_read, 4),
    "runners": (_runners_mark, None, 10),
}


class StateWatch:
    """The parts of the census that move by themselves, sent as they move."""

    def __init__(self, agent, parts=None):
        self.agent = agent
        self.parts = PARTS if parts is None else parts
        self.marks = {}                  # part: its fingerprint when last sent
        self.looked = {}                 # part: when its fingerprint was last asked
        self.helloed = {}                # part: when it last asked for a hello
        self.sent = 0                    # how many parts the controller has taken
        self.unsettled = {}              # part: (read again at, give up at)
        self.plain = False               # the controller has no `part` verb: hellos instead
        self.wake = threading.Event()

    def start(self):
        threading.Thread(target=self.run, name="statewatch", daemon=True).start()

    def look(self):
        """Asked by a job that just changed something watched: the next
        look is now, not at the tick."""
        self.wake.set()

    def run(self):
        woken = False
        while True:
            try:
                self.step(force=woken)
            except Exception as e:                                # noqa: BLE001 (the loop must outlive one bad step; the journal has it)
                log_once("statewatch-step", f"state watch: {type(e).__name__}: {e}")
            woken = self.wake.wait(EVERY_S)
            self.wake.clear()

    def again(self):
        """Every part read and sent again at the next look: a census taken
        while one was sent may have been read before the change, and the
        hello that carried it put the old state back."""
        for name, (_, read, _) in self.parts.items():
            if read is not None and name in self.marks:
                self.marks[name] = object()
        self.wake.set()

    def step(self, now=None, force=False):
        now = time.monotonic() if now is None else now
        for name, (mark_of, read, every) in self.parts.items():
            again = self.unsettled.get(name)
            due = again and now >= again[0]
            if name in self.looked and now - self.looked[name] < every and not due and not force:
                continue
            self.looked[name] = now
            mark = mark_of()
            if mark is None:
                continue
            if name not in self.marks:
                # The first look is what the first hello's census said.
                self.marks[name] = mark
                continue
            moved = mark != self.marks[name]
            if not moved and not due:
                continue
            if read is None:
                # The census's own to read: a hello, and no more than one in
                # HELLO_FLOOR_S (the mark is left, so the last move of a
                # burst is still said once the floor has passed).
                if now - self.helloed.get(name, -HELLO_FLOOR_S) < HELLO_FLOOR_S:
                    continue
                self.helloed[name] = now
                self.marks[name] = mark
                self.agent.hello_again(f"{name} changed")
                continue
            part, settled = read()
            if not self.send(name, part, moved):
                continue                      # said again at the next look
            self.marks[name] = mark
            if settled or (again and now >= again[1]):
                self.unsettled.pop(name, None)
            else:
                self.unsettled[name] = (now + UNSETTLED_EVERY_S, again[1] if again else now + UNSETTLED_FOR_S)

    def send(self, name, part, moved):
        """One part to the controller; True when it has it (or was asked
        for a hello that will carry it)."""
        if self.plain:
            if moved:
                self.agent.hello_again(f"{name} changed")
            return True
        st, _ = self.agent.ctl.call("part", {"part": part}, timeout=15)
        if st == 404:
            log("the controller takes no part of a census alone: a change is said with a hello")
            self.plain = True
            return self.send(name, part, True)
        if st != 200:
            return False
        # A census on its way was read before this change: let go as it
        # lands and taken again, or it would put the old state back.
        taking = getattr(self.agent, "census_thread", None)
        if taking is not None and taking.is_alive():
            self.agent.census_stale = True
        self.sent += 1
        if moved:
            log(f"state watch: {name} changed, said")
        return True
