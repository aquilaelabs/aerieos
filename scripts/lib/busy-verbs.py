"""Behind `aerie node busy` and `aerie node wait-quiet` (cmd_node in bb):
whether the node this session is on is quiet enough to time anything on.

The controller's answer (busy.report) is the node's last heartbeat joined
with the jobs and the working Claude sessions there; the load right now is
read here as well, from /proc/loadavg, which a session's view shares with
the whole machine, because a heartbeat is up to 25 s old. So is what the machine's host is
withholding from it, where it is a VM: steal is in no load average, and a
machine whose host is busy reads as idle while everything timed on it is slow.

Arguments: the verb (busy or wait-quiet), then its options. AERIE_PROJECT and
AERIE_BUSY_NODE come from bb. The auth header is bbapi's own (AERIE_AUTH_HEADER,
from aerie)."""
import json
import os
import sys
import time
import urllib.parse

import bbapi
from say import SAY, need

project = os.environ.get("AERIE_PROJECT", "")
node = os.environ.get("AERIE_BUSY_NODE", "")
RANK = {"quiet": 0, "busy": 1, "saturated": 2, "unknown": 3}


def now_load():
    try:
        with open("/proc/loadavg") as f:
            return float(f.read().split()[0])
    except (OSError, ValueError, IndexError):
        return None


def cpu_times():
    """The machine's CPU counters since it started, in ticks: user, nice,
    system, idle, iowait, irq, softirq, steal. None where they cannot be read."""
    try:
        with open("/proc/stat") as f:
            t = [int(x) for x in f.readline().split()[1:9]]
    except (OSError, ValueError):
        return None
    return t if len(t) == 8 else None


def steal_share(a, b):
    """Of the CPU time the machine asked for between two readings, the share
    its host withheld, 0 to 1; None where it asked for too little to say."""
    d = [b[i] - a[i] for i in range(8)]
    wanted = sum(d) - d[3] - d[4]
    return d[7] / wanted if wanted >= 20 and d[7] >= 0 else None


def now_steal(wait=1.0):
    """steal_share over the next second. None at once on a machine that
    has never had any withheld (one that is no VM), so it waits for nothing."""
    a = cpu_times()
    if not a or not a[7]:
        return None
    time.sleep(wait)
    b = cpu_times()
    return steal_share(a, b) if b else None


def now_mem():
    """The machine's memory now, (total MB, used MB), as the heartbeat counts
    it (what MemAvailable does not leave free), or None."""
    m = {}
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                k, _, v = line.partition(":")
                if k in ("MemTotal", "MemAvailable"):
                    m[k] = int(v.split()[0]) // 1024
    except (OSError, ValueError, IndexError):
        return None
    return (m["MemTotal"], m["MemTotal"] - m["MemAvailable"]) if len(m) == 2 and m["MemTotal"] else None


def ask():
    q = urllib.parse.urlencode({"project": project, "node": node})
    d = bbapi.call(f"/api/node-busy?{q}")
    need(d)
    # The load now, from here, where it is fresher than the heartbeat:
    # a machine that filled up since says so at once.
    load = now_load()
    cores = int(d.get("cores") or 0) or os.cpu_count() or 1
    if load is not None:
        d["load_now"] = load
        if load / cores >= 1.0 and d["verdict"] in ("quiet", "busy"):
            d["verdict"] = "saturated"
            d["why"] = [f"load {load:g} on {cores} cores right now"] + d["why"]
        elif load / cores >= 0.5 and d["verdict"] == "quiet":
            d["verdict"] = "busy"
            d["why"] = [f"load {load:g} on {cores} cores right now"]
    # ...and its memory now: a build or an emulator that filled it
    # since the heartbeat says so at once, as the controller's verdict
    # would on the next one (busy.py: 92% used is saturated).
    mem = now_mem()
    if mem:
        d["mem_mb"], d["mem_used_mb"] = mem
        if mem[1] * 100 >= 92 * mem[0] and d["verdict"] in ("quiet", "busy"):
            d["verdict"] = "saturated"
            d["why"] = [f"memory {mem[1] * 100 // mem[0]}% used right now"] + d["why"]
    # ...and what its host withholds from it right now: a quarter of what it
    # asks for is not a machine to time anything on, however idle it reads.
    steal = now_steal()
    if steal is not None:
        d["steal_pct"] = round(steal * 100)
        if steal >= 0.25:
            said = f"its host is withholding {d['steal_pct']}% of the CPU time it asks for right now"
            if d["verdict"] == "quiet":
                d["verdict"], d["why"] = "busy", [said]
            elif d["verdict"] in RANK:
                d["why"] = d["why"] + [said]
    return d


def show(d):
    print(f"{d['node']}: {d['verdict']}" + (f" ({'; '.join(d['why'])})" if d["why"] else ""))
    gb = lambda mb: f"{(mb or 0) / 1024:.1f} GB"  # noqa: E731
    print(f"  cpu      {d.get('cpu_pct')}% over the last heartbeat, load {d.get('load1')}"
          + (f" then and {d['load_now']:g} now" if d.get("load_now") is not None else "")
          + f", {d.get('cores')} cores")
    if d.get("steal_pct"):
        print(f"  host     withholding {d['steal_pct']}% of the CPU time this machine asks for right now "
              "(it is a VM, and its host is busy)")
    if d.get("mem_mb"):
        print(f"  memory   {gb(d.get('mem_used_mb'))} of {gb(d.get('mem_mb'))} in use now")
    if d.get("gpu_mem_mb"):
        print(f"  gpu      {d.get('gpu_pct')}%, {gb(d.get('gpu_mem_used_mb'))} of {gb(d.get('gpu_mem_mb'))}"
              + (f", {d['gpu_procs']} computing" if d.get("gpu_procs") else ""))
        # ...and what holds it, by kind: an emulator that filled the
        # card while it booted read as a mystery.
        held = {k: v for k, v in (d.get("gpu_mem_kinds") or {}).items() if v}
        if held:
            print("  gpu mem  " + ", ".join(f"{k} {gb(v)}" for k, v in sorted(held.items(), key=lambda kv: -kv[1])))
    kinds = {k: v for k, v in (d.get("kinds") or {}).items() if v}
    if kinds:
        print("  running  " + ", ".join(f"{v} {k}" for k, v in sorted(kinds.items())))
    if d.get("jobs"):
        print("  jobs     " + ", ".join(f"{v} {k}" for k, v in sorted(d["jobs"].items())))
    print(f"  claude   {d.get('sessions_working', 0)} session(s) working, this one included")
    if d["verdict"] != "quiet":
        print("  a timing taken now is the machine's as much as the code's: say the load with it, "
              "or aerie node wait-quiet first")


def main(argv):
    verb, rest = (argv[0] if argv else "busy"), argv[1:]
    if verb == "busy":
        d = ask()
        if "--json" in rest:
            # A document with its format number, as --json is on every verb.
            print(json.dumps({"format": 1, "kind": "node-busy", **d}, indent=1))
        else:
            show(d)
        return 0
    if verb == "wait-quiet":
        level, timeout = "quiet", 600
        it = iter(rest)
        for a in it:
            if a == "--level":
                level = next(it, "quiet")
            elif a == "--timeout":
                timeout = int(next(it, "600"))
            else:
                sys.exit(f"{SAY} ERROR: aerie node wait-quiet [--level quiet|busy] [--timeout SECONDS]")
        if level not in ("quiet", "busy"):
            sys.exit(f"{SAY} ERROR: --level is quiet or busy")
        start, calm = time.time(), 0
        while True:
            d = ask()
            # Twice in a row, ten seconds apart: one quiet reading between
            # two builds is a gap, not a quiet machine.
            calm = calm + 1 if RANK[d["verdict"]] <= RANK[level] else 0
            if calm >= 2:
                print(f"{SAY} {d['node']} is {d['verdict']}: measure now", file=sys.stderr)
                return 0
            if time.time() - start > timeout:
                print(f"{SAY} {d['node']} was not {level} in {timeout} s: it is {d['verdict']} "
                      f"({'; '.join(d['why'])}); a timing taken now says so with it", file=sys.stderr)
                return 1
            time.sleep(10)
    sys.exit(f"{SAY} ERROR: aerie node busy [--json] | wait-quiet [--level quiet|busy] [--timeout SECONDS]")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
