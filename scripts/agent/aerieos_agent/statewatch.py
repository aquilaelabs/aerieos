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
keeps. A new kind of state that changes by itself is a row in PARTS, never
a hello of its own at the place it changes.

A controller from before the verb answers that there is none: the change
is then said the way it always was, by a hello asked for again."""
import shutil
import threading
import time

from . import vms
from .base import _run, log, log_once

# How often the fingerprints are asked, and how long a part that has not
# settled (a VM up with no address yet) is read again without a change.
EVERY_S = 2
UNSETTLED_EVERY_S = 6
UNSETTLED_FOR_S = 180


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


# name: (fingerprint, reader). A fingerprint of None is a part this machine
# does not have (no libvirt), and nothing is read or sent for it.
PARTS = {
    "vms": (_vms_mark, _vms_read),
}


class StateWatch:
    """The parts of the census that move by themselves, sent as they move."""

    def __init__(self, agent, parts=None):
        self.agent = agent
        self.parts = PARTS if parts is None else parts
        self.marks = {}                  # part: its fingerprint when last sent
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
        while True:
            try:
                self.step()
            except Exception as e:                                # noqa: BLE001 (the loop must outlive one bad step; the journal has it)
                log_once("statewatch-step", f"state watch: {type(e).__name__}: {e}")
            self.wake.wait(EVERY_S)
            self.wake.clear()

    def step(self, now=None):
        now = time.monotonic() if now is None else now
        for name, (mark_of, read) in self.parts.items():
            mark = mark_of()
            if mark is None:
                continue
            again = self.unsettled.get(name)
            if name not in self.marks:
                # The first look is what the first hello's census said.
                self.marks[name] = mark
                continue
            moved = mark != self.marks[name]
            if not moved and not (again and now >= again[0]):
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
        if moved:
            log(f"state watch: {name} changed, said")
        return True
