"""An array and pools another NAS made, taken as they are: a
disk-per-filesystem array's data disks each mounted with the filesystem it
already holds, its parity disk left alone, its pools mounted writable, and
its paths kept (/mnt/diskN, /mnt/POOL, the merged /mnt/user and /mnt/user0)
so the containers and VMs that point at them find their files where they
were.

Nothing here makes, wipes, partitions or upgrades anything: there is no
mkfs, wipefs, partition tool or zpool upgrade in this module, and a unit test
holds that (the way back to the old system). The data disks are
read-only unless the person picked writable, since a write the old system's
parity did not see leaves that parity stale until a parity sync on the way
back; the pools carry no such parity, so they are writable either way. A ZFS
pool is imported without -f and never upgraded; one the old system did not export
is refused with the reason, not forced.

What the person picked is a record (/etc/aerieos/adopted.json); the
fstab lines are rendered from it under their own mark, the merged trees by
mergerfs with the read-only disks marked so in the branch list, so a new
file lands on a pool. Release unmounts all of it and forgets it, every disk
as it was.
"""
import contextlib
import errno
import glob
import hashlib
import ipaddress
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from typing import Callable
from . import names
from .base import env_or, log, read_json, write_atomic, write_json
from .names import ETC, VAR

RECORD = ETC + "/adopted.json"
FSTAB = "/etc/fstab"
MARKS = names.marks("adopted")
MARK = MARKS[0]
FS = ("xfs", "btrfs", "zfs")
ACTIONS = ("dry", "adopt", "release", "read-apps", "define-vms", "docker-network", "vm")
# What may be done to an adopted VM: the VMs page acts only on its own.
VM_OPS = {"start": ["start"], "shutdown": ["shutdown"], "off": ["destroy"],
          "autostart-on": ["autostart"], "autostart-off": ["autostart", "--disable"]}
DATA_RE = re.compile(r"disk([1-9][0-9]?)")
POOL_RE = re.compile(r"[a-z][a-z0-9_-]{0,31}")
# A ZFS pool's own name as a disk carries it (blkid's LABEL): a letter, then
# what ZFS allows, and never a word zpool would read as an option.
ZPOOL_RE = re.compile(r"[A-Za-z][A-Za-z0-9_.:-]{0,63}")
# Names a pool may not take: the merged trees under /mnt, and AerieOS's.
NOT_POOLS = {"user", "user0", "disks", "remotes", "addons", "rootshare", "array", "parity", "other", "cache-mover"}
# What a read-only mount adds so the filesystem writes nothing at all.
NO_REPLAY = {"xfs": "norecovery", "btrfs": "rescue=nologreplay"}
# What blkid calls each filesystem.
BLK = {"xfs": "xfs", "btrfs": "btrfs", "zfs": "zfs_member"}


def blkid(name):
    """{TYPE, UUID, LABEL, ...} of /dev/NAME as blkid reads it; {} for none."""
    try:
        out = subprocess.run(["blkid", "-o", "export", f"/dev/{name}"], capture_output=True, text=True, timeout=30, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    return dict(ln.split("=", 1) for ln in out.splitlines() if "=" in ln)


def blkid_file(path):
    """blkid's word on an image file (its TYPE); {} for none."""
    try:
        out = subprocess.run(["blkid", "-o", "export", path], capture_output=True, text=True, timeout=30, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    return dict(ln.split("=", 1) for ln in out.splitlines() if "=" in ln)


def find_disk(disks, disk_id):
    """The disk the old system named `disk_id` (its MODEL_SERIAL), by the
    /dev/disk/by-id link it ends or the serial it ends with; None."""
    uid = str(disk_id or "").strip()
    if not uid:
        return None
    for d in disks:
        link = os.path.basename(str(d.get("by_id") or ""))
        if link and (link == uid or link.endswith("-" + uid) or link.endswith("_" + uid)):
            return d
    for d in disks:
        serial = str(d.get("serial") or "").strip()
        if serial and len(serial) >= 4 and (uid == serial or uid.endswith("_" + serial)):
            return d
    return None


def holding(d, fs, blk):
    """(device name, blkid row) of the part of disk `d` that holds `fs`:
    the data is on the first partition, a whole-disk filesystem is
    taken as well; (None, {}) when nothing on it does."""
    for name in [p.get("name") for p in d.get("parts") or []] + [d.get("name")]:
        if not name:
            continue
        row = blk(name)
        if row.get("TYPE") == BLK.get(fs):
            return name, row
    return None, {}


def mnt():
    """Where the old paths go: /mnt, or under AERIE_ADOPT_ROOT for a proof
    that must not touch the machine's own."""
    return env_or("AERIE_ADOPT_ROOT", "") + "/mnt"


def plan(want, disks, blk=blkid):
    """What adopting `want` would do on this machine, and what stands in its
    way: {"mounts": [...], "zfs": [...], "merged": {...}, "parity": [...],
    "said": [lines], "refused": [lines]}. Nothing is changed by it.

    `want` is the stick's plan as the Storage page hands it on: {"data":
    [{"slot": "disk1", "id", "fs"}], "parity": [{"slot", "id"}], "pools":
    [{"name", "fs", "uuid", "disk_id"}], "writable": bool}."""
    out = {"mounts": [], "zfs": [], "merged": {}, "parity": [], "said": [], "refused": []}
    # Each device read once, however many questions are asked of it.
    memo, read = {}, blk
    blk = lambda n: memo[n] if n in memo else memo.setdefault(n, read(n))    # noqa: E731
    writable = want.get("writable") is True
    no = out["refused"].append
    say = out["said"].append
    seen = set()

    def free(where, what):
        # Something of this machine's at the old path already (a pool of its
        # own by the same name): the old system's is not laid over it.
        if os.path.ismount(where):
            no(f"{what}: {where} has something mounted on it already on this machine")
            return False
        return True

    def usable(d, what):
        if d is None:
            no(f"{what} is not on this machine (no disk with that serial)")
            return False
        if d["name"] in seen:
            no(f"{what} is {d['name']}, named twice")
            return False
        seen.add(d["name"])
        if d.get("system"):
            no(f"{what} is {d['name']}, this machine's system disk")
            return False
        if d.get("mounted"):
            no(f"{what} is {d['name']}, which has something mounted on it already")
            return False
        return True

    def twin(uuid, part):
        # Another device here with the same filesystem UUID: one data disk
        # under single parity has a parity partition that is its copy byte
        # for byte, and a mount by UUID may take either.
        for d in disks:
            for n in [p.get("name") for p in d.get("parts") or []] + [d.get("name")]:
                if n and n != part and blk(n).get("UUID") == uuid:
                    return n
        return ""

    data = []
    for x in want.get("data") or []:
        slot = str(x.get("slot") or "")
        m = DATA_RE.fullmatch(slot)
        fs = str(x.get("fs") or "")
        what = f"{slot or 'a data disk'} ({x.get('id') or 'no id'})"
        if not m:
            no(f"{what}: a data disk's slot is disk1 to disk99")
            continue
        if fs not in FS:
            no(f"{what}: its filesystem is {fs or 'not said'}; XFS, btrfs and ZFS are taken"
               + (" (an encrypted disk needs its key, which is not asked for yet)" if "luks" in fs else ""))
            continue
        d = find_disk(disks, x.get("id"))
        if not usable(d, what):
            continue
        part, row = holding(d, fs, blk)
        if not part:
            no(f"{what} is {d['name']}, and nothing on it is the {fs} the old system named: it is left alone")
            continue
        where = f"{mnt()}/{slot}"
        if not free(where, what):
            continue
        data.append(slot)
        if fs == "zfs":
            pool = row.get("LABEL") or slot
            if not ZPOOL_RE.fullmatch(pool):
                no(f"{what}: the ZFS pool on {d['name']} is named {pool[:40]!r}, which is not a pool's name: it is left alone")
                continue
            out["zfs"].append({"pool": pool, "where": where, "readonly": not writable, "slot": slot})
            say(f"{slot}: {d['name']} ({d.get('model') or 'disk'}), the ZFS pool {pool} imported{' read-only' if not writable else ''} at {where}")
        else:
            uuid = row.get("UUID", "")
            if not uuid:
                no(f"{what}: {part} gives no filesystem UUID to mount it by: its filesystem is not one blkid reads (unformatted, encrypted and locked, or damaged); "
                   "unlock or repair it on the old system, or leave it out of the plan")
                continue
            what_ = f"UUID={uuid}"
            other = twin(uuid, part)
            if other:
                # By the partition's own id then, which no copy of what is
                # in it carries.
                if not row.get("PARTUUID"):
                    no(f"{what}: {other} carries the same filesystem as {part} (a parity disk that is its copy), and {part} has no "
                       "partition id to tell them apart by: it is left alone")
                    continue
                what_ = f"PARTUUID={row['PARTUUID']}"
                say(f"{slot}: {other} carries the same filesystem as {part} (a parity disk that is its copy), so {part} is mounted by its partition's id")
            out["mounts"].append({"what": what_, "where": where, "fs": fs, "ro": not writable, "dev": part})
            say(f"{slot}: {d['name']} ({d.get('model') or 'disk'}), its {fs} on {part} at {where}, {'read-only' if not writable else 'writable'}")

    for x in want.get("parity") or []:
        d = find_disk(disks, x.get("id"))
        what = f"{x.get('slot') or 'parity'} ({x.get('id') or 'no id'})"
        if d is None:
            say(f"{what}: not on this machine; nothing is done with parity in any case")
            continue
        seen.add(d["name"])
        # Its id kept with it: a takeover finds the disk again by it, never
        # by the kernel name, which a reboot may give another disk.
        out["parity"].append({"slot": str(x.get("slot") or "parity"), "dev": d["name"], "id": str(x.get("id") or "")})
        say(f"{what}: {d['name']}, left alone: never mounted or written")

    pools = []
    for x in want.get("pools") or []:
        name, fs, uuid = str(x.get("name") or ""), str(x.get("fs") or ""), str(x.get("uuid") or "")
        what = f"the pool {name or '(no name)'}"
        if not POOL_RE.fullmatch(name) or name in NOT_POOLS or DATA_RE.fullmatch(name):
            no(f"{what}: not a name a pool can be mounted under here (letters, digits, - and _, not one of /mnt's own like user, disks or parity): "
               "rename the pool on the old system, or leave it out of the plan")
            continue
        if fs not in FS:
            no(f"{what}: its filesystem is {fs or 'not said'}; XFS, btrfs and ZFS are taken")
            continue
        where = f"{mnt()}/{name}"
        if not free(where, what):
            continue
        if fs == "zfs":
            pools.append(name)
            out["zfs"].append({"pool": name, "where": where, "readonly": False, "slot": name})
            say(f"{name}: the ZFS pool imported as it is at {where}, writable")
            continue
        # A pool the old system kept in its cache slot, with no pool record
        # to name its UUID: the disk by its id, the UUID off it.
        if not uuid and x.get("disk_id"):
            d0 = find_disk(disks, x.get("disk_id"))
            for n in ([p.get("name") for p in d0.get("parts") or []] + [d0.get("name")]) if d0 else []:
                if n and blk(n).get("TYPE") == BLK[fs] and blk(n).get("UUID"):
                    uuid = blk(n).get("UUID")
                    break
            if not uuid:
                no(f"{what}: {x.get('disk_id')} is not on this machine or holds no {fs}")
                continue
        # A pool may span disks (btrfs), so it is found by its filesystem's
        # UUID on any of them; the plan's disk id names one of them.
        hit = None
        for d in disks:
            for n in [p.get("name") for p in d.get("parts") or []] + [d.get("name")]:
                if n and blk(n).get("UUID") == uuid and blk(n).get("TYPE") == BLK[fs]:
                    hit = (d, n)
                    break
            if hit:
                break
        if not uuid or not hit:
            no(f"{what}: no disk here holds its {fs} (UUID {uuid or 'not said'})")
            continue
        d, part = hit
        if d.get("system") or d.get("mounted"):
            no(f"{what} is on {d['name']}, which is {'the system disk' if d.get('system') else 'mounted already'}")
            continue
        pools.append(name)
        out["mounts"].append({"what": f"UUID={uuid}", "where": where, "fs": fs, "ro": False, "dev": part})
        say(f"{name}: {fs} on {part} at {where}, writable")

    disks_ = [f"{mnt()}/{s}" for s in sorted(data, key=lambda s: int(s[4:]))]
    tag = "RO" if not writable else "RW"
    if disks_ or pools:
        out["merged"][f"{mnt()}/user"] = [f"{mnt()}/{p}=RW" for p in pools] + [f"{p}={tag}" for p in disks_]
        parts = ([f"the pools ({', '.join(pools)})"] if pools else []) \
            + ([f"the data disks{' (read-only: new files land on a pool)' if not writable else ''}"] if disks_ else [])
        say(f"{mnt()}/user: " + " and ".join(parts) + " merged, as the old system's was")
    if disks_:
        out["merged"][f"{mnt()}/user0"] = [f"{p}={tag}" for p in disks_]
        say(f"{mnt()}/user0: the data disks alone, as the old system's was")
    if not writable and disks_:
        say("The old system's parity stays good: nothing on a data disk is written while they are read-only")
    elif disks_:
        say("Writable: a file written to a data disk here is one the old system's parity did not see; going back to it then "
            "takes a parity sync, which leaves the array unprotected until it ends")
    return out


def render_fstab(p):
    """The fstab lines of plan `p` under this module's mark: each disk or
    pool by UUID (nofail, so a missing one never holds the boot), then the
    merged trees, which wait for their branches."""
    lines = []
    for m in p.get("mounts") or []:
        # Read-only is not enough on its own: XFS replays its log and btrfs
        # its log tree even on a read-only mount, which writes the disk
        # behind the old parity's back (the proof of 1 Nov caught an XFS
        # image changed by a plain ro mount). These write nothing; a disk
        # whose journal needs replaying then refuses to mount and says so.
        opts = (f"ro,{NO_REPLAY.get(m['fs'], '')}," if m.get("ro") else "") + "defaults,nofail,noatime,nosuid,nodev"
        opts = opts.replace(",,", ",")
        lines.append(f"{m['what']} {m['where']} {m['fs']} {opts} 0 0 {MARK}\n")
    for where, branches in (p.get("merged") or {}).items():
        # /mnt/user: new files on the first pool, until the array is taken
        # over and each share lands where its folder is (array.py _landing).
        create = (p.get("user_create") if p.get("user_create") in ("ff", "epff") else "ff") if where.endswith("/user") else "mfs"
        req = ",".join(f"x-systemd.requires-mounts-for={b.split('=')[0]}" for b in branches)
        lines.append(f"{':'.join(branches)} {where} fuse.mergerfs defaults,nofail,nosuid,nodev,allow_other,use_ino,cache.files=off,"
                     f"dropcacheonclose=true,category.create={create},moveonenospc=true,minfreespace=10G,fsname=adopted-{os.path.basename(where)},{req} 0 0 {MARK}\n")
    return "".join(lines)


def write_fstab(p):
    path = env_or("AERIE_ADOPT_FSTAB", FSTAB)
    try:
        with open(path, encoding="utf-8") as f:
            kept = [ln for ln in f.read().splitlines(True) if not ln.rstrip().endswith(MARKS)]
    except OSError:
        kept = []
    text = "".join(kept)
    if text and not text.endswith("\n"):
        text += "\n"
    write_atomic(path, text + (render_fstab(p) if p else ""), mode=0o644)


def read_record():
    return read_json(env_or("AERIE_ADOPT_RECORD", RECORD), {})


def write_record(rec):
    path = env_or("AERIE_ADOPT_RECORD", RECORD)
    if not rec:
        try:
            os.unlink(path)
        except OSError:
            pass
        return
    write_json(path, rec, indent=1, makedirs=True)


def adopted_now():
    """For the census: what was adopted and whether each piece is mounted
    now; {} where nothing was."""
    rec = read_record()
    p = rec.get("plan") or {}
    if not p:
        return {}
    rows = [{"where": m["where"], "fs": m["fs"], "ro": bool(m.get("ro")), "mounted": os.path.ismount(m["where"])}
            for m in p.get("mounts") or []]
    rows += [{"where": z["where"], "fs": "zfs", "ro": bool(z.get("readonly")), "mounted": os.path.ismount(z["where"])}
             for z in p.get("zfs") or []]
    merged = {w: os.path.ismount(w) for w in (p.get("merged") or {})}
    return {"from": str(rec.get("from") or "adopted")[:16], "writable": rec.get("writable") is True, "taken": rec.get("taken") is True, "at": int(rec.get("at") or 0),
            "mounts": rows[:64], "merged": merged,
            "parity": [str(x.get("dev") or "") for x in p.get("parity") or []][:2],
            "folders": top_folders(next((w for w, up in merged.items() if up and w.rstrip("/").endswith("/user")), ""))}


def top_folders(root):
    """The folders at the top of the merged tree: each one
    the old system shared or a folder made on a disk directly, which the
    page offers as a share where the plan has no settings for it."""
    try:
        names = sorted(e.name for e in os.scandir(root) if e.is_dir(follow_symlinks=False) and not e.name.startswith("."))
    except OSError:
        return []
    return [n for n in names if re.fullmatch(r"(?=.{1,63}$)[A-Za-z0-9][A-Za-z0-9_.-]*(?: [A-Za-z0-9_.-]+)*", n)][:128]


# ---- the containers and VMs another system ran ----
# Its Docker and libvirt keep their state in image files on the disks just
# adopted; each is opened read-only (loop, no journal replayed) to read what
# ran: the containers set to start with the machine and the exact image each
# ran by digest, and each VM's definition, whether it starts with the
# machine and its UEFI variables. Nothing in either file is changed, and
# neither is ever run.
APPS = VAR + "/adopted-apps.json"
NVRAM_KEPT = VAR + "/adopted-nvram"
TPM_KEPT = VAR + "/adopted-tpm"
SWTPM_DIR = "/var/lib/libvirt/swtpm"
NVRAM_DIR = "/var/lib/libvirt/qemu/nvram"
VM_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}")
NET_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}")
CIDR_RE = re.compile(r"\d{1,3}(\.\d{1,3}){3}/\d{1,2}")
IP_RE = re.compile(r"\d{1,3}(\.\d{1,3}){3}")


def _walk_in(root, rel):
    """(a descriptor on the folder holding `rel`'s last part, that part),
    each folder from `root` down opened through no link: the old
    system's image or folder is its, and an absolute link in it names this
    machine's own files (an autostart file leading to /etc/shadow)."""
    parts = [x for x in rel.split("/") if x]
    if not parts or any(x in (".", "..") for x in parts):
        raise OSError(errno.EINVAL, f"{rel} is not a path inside")
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        for part in parts[:-1]:
            nfd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
            os.close(fd)
            fd = nfd
    except OSError:
        os.close(fd)
        raise
    return fd, parts[-1]


def read_in(root, rel, limit=8 << 20):
    """The text of the plain file `rel` under `root`, read through no link
    and only so far; OSError otherwise."""
    d, last = _walk_in(root, rel)
    try:
        fd = os.open(last, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=d)
    finally:
        os.close(d)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(errno.EINVAL, f"{rel} is not a plain file")
        return os.read(fd, limit).decode("utf-8", errors="replace")
    finally:
        os.close(fd)


def kind_in(root, rel):
    """What `rel` under `root` is, its last part not followed: "file", "dir",
    "link" or "" for nothing there or a link along the way."""
    try:
        d, last = _walk_in(root, rel)
    except OSError:
        return ""
    try:
        st = os.stat(last, dir_fd=d, follow_symlinks=False)
    except OSError:
        return ""
    finally:
        os.close(d)
    return "file" if stat.S_ISREG(st.st_mode) else "dir" if stat.S_ISDIR(st.st_mode) else "link" if stat.S_ISLNK(st.st_mode) else ""


def read_docker_root(root, autostart_name=""):
    """What a Docker data directory says ran: {"autostart": [names],
    "containers": {name: {"image", "digest"}}}. The digest is the image's
    repo@sha256 the daemon pulled, so the same image runs again."""
    out = {"autostart": [], "containers": {}}
    if autostart_name and "/" not in autostart_name:
        with contextlib.suppress(OSError):
            out["autostart"] = [ln.split()[0] for ln in read_in(root, autostart_name).splitlines() if ln.strip()][:256]
    digests = {}
    for drv in sorted(os.listdir(os.path.join(root, "image"))) if os.path.isdir(os.path.join(root, "image")) else []:
        try:
            repos = json.loads(read_in(root, f"image/{drv}/repositories.json")).get("Repositories") or {}
        except (OSError, ValueError, AttributeError):
            continue
        for refs in repos.values():
            for ref, iid in (refs or {}).items():
                if "@sha256:" in ref:
                    digests.setdefault(iid, ref)
    cdir = os.path.join(root, "containers")
    found = []
    for cid in sorted(os.listdir(cdir)) if os.path.isdir(cdir) else []:
        try:
            c = json.loads(read_in(root, f"containers/{cid}/config.v2.json"))
        except (OSError, ValueError):
            continue
        name = str(c.get("Name") or "").lstrip("/")
        if not name:
            continue
        found.append((cid, name, c))
        out["containers"][name] = {"image": str((c.get("Config") or {}).get("Image") or ""),
                                   "digest": digests.get(str(c.get("Image") or ""), "")}
    # Each one's settings, for a compose file of it
    # (a zip of compose files to import rather than containers made here).
    names = {cid: name for cid, name, _ in found}
    out["specs"] = {}
    for cid, name, c in found[:256]:
        try:
            h = json.loads(read_in(root, f"containers/{cid}/hostconfig.json"))
        except (OSError, ValueError):
            h = {}
        out["specs"][name] = container_spec(cid, c, h if isinstance(h, dict) else {},
                                            image_config(root, str(c.get("Image") or "")), names)
        out["specs"][name]["digest"] = out["containers"][name]["digest"]
    return out


def on_lan(subnet, lan, run=subprocess.run):
    """Whether a network's subnet is the LAN's: it holds an address of the
    interface the machine reaches the LAN by. A LAN of no address read is
    taken as the LAN's, as every such network was before."""
    if not lan:
        return True
    try:
        out = run(["ip", "-j", "-4", "addr", "show", "dev", lan], capture_output=True, text=True, timeout=10, check=False).stdout
        addrs = [a.get("local") for x in json.loads(out or "[]") for a in x.get("addr_info") or [] if a.get("local")]
        net = ipaddress.ip_network(subnet, strict=False)
    except (OSError, ValueError, subprocess.SubprocessError, AttributeError, TypeError):
        return True
    if not addrs:
        return True
    return any(ipaddress.ip_address(a) in net for a in addrs)


def image_config(root, image_id):
    """The image's own settings (its env, command, labels, user), which a
    container repeats without anyone having set them: {} when not found."""
    hexid = image_id.partition(":")[2] if ":" in image_id else image_id
    if not re.fullmatch(r"[0-9a-f]{64}", hexid):
        return {}
    for f in glob.glob(os.path.join(root, "image", "*", "imagedb", "content", "sha256", hexid)):
        try:
            got = json.loads(read_in(root, os.path.relpath(f, root))).get("config") or {}
            return got if isinstance(got, dict) else {}
        except (OSError, ValueError, AttributeError):
            continue
    return {}


def _strs(v, n=256, size=4096):
    return [str(x)[:size] for x in v[:n]] if isinstance(v, list) else []


def container_spec(cid, c, h, img, names):
    """One container's settings as its compose file says them: what it was
    given beyond its image's own, its ports, paths, networks and the rest of
    how it was run. `names` maps a container's id to its name, for one that
    shared another's network."""
    cfg = c.get("Config") if isinstance(c.get("Config"), dict) else {}
    s: dict = {"image": str(cfg.get("Image") or "")[:300]}
    img_env = set(_strs(img.get("Env")))
    env = [e for e in _strs(cfg.get("Env"), 400) if e not in img_env and "=" in e]
    if env:
        s["environment"] = env
    for key, mine in (("command", "Cmd"), ("entrypoint", "Entrypoint")):
        v = cfg.get(mine)
        if isinstance(v, list) and v and v != img.get(mine):
            s[key] = _strs(v, 64)
    for key, mine in (("user", "User"), ("working_dir", "WorkingDir")):
        if cfg.get(mine) and cfg.get(mine) != img.get(mine):
            s[key] = str(cfg[mine])[:200]
    # A hostname Docker made up is the container's id, cut short.
    if cfg.get("Hostname") and not cid.startswith(str(cfg["Hostname"])):
        s["hostname"] = str(cfg["Hostname"])[:200]
    img_labels = img.get("Labels") if isinstance(img.get("Labels"), dict) else {}
    labels = {str(k)[:200]: str(v)[:2000] for k, v in (cfg.get("Labels") or {}).items()
              if isinstance(cfg.get("Labels"), dict) and img_labels.get(k) != v}
    if labels:
        s["labels"] = dict(list(labels.items())[:100])
    for key, mine in (("tty", "Tty"), ("stdin_open", "OpenStdin")):
        if cfg.get(mine) is True:
            s[key] = True
    vols = _strs(h.get("Binds"), 128, 1024)
    for m in h.get("Mounts") or [] if isinstance(h.get("Mounts"), list) else []:
        if isinstance(m, dict) and m.get("Type") in ("bind", "volume") and m.get("Source") and m.get("Target"):
            vols.append(f"{m['Source']}:{m['Target']}{':ro' if m.get('ReadOnly') else ''}"[:1024])
    if vols:
        s["volumes"] = vols
    if isinstance(h.get("Tmpfs"), dict) and h["Tmpfs"]:
        s["tmpfs"] = [f"{k}:{v}" if v else str(k) for k, v in list(h["Tmpfs"].items())[:16]]
    ports = []
    for cport, binds in (h.get("PortBindings") or {}).items() if isinstance(h.get("PortBindings"), dict) else []:
        num, _, proto = str(cport).partition("/")
        for b in binds or [] if isinstance(binds, list) else []:
            if not isinstance(b, dict):
                continue
            ip = str(b.get("HostIp") or "")
            ports.append(f"{ip + ':' if ip and ip not in ('0.0.0.0', '::') else ''}{b.get('HostPort') or ''}{':' if b.get('HostPort') else ''}{num}"
                         + (f"/{proto}" if proto and proto != "tcp" else ""))
    if ports:
        s["ports"] = sorted(set(ports))[:128]
    mode = str(h.get("NetworkMode") or "bridge")
    if mode.startswith("container:"):
        other = mode.partition(":")[2]
        mode = "container:" + names.get(other, next((n for i, n in names.items() if i.startswith(other)), other))
    s["network_mode"] = "bridge" if mode == "default" else mode[:200]
    nets = (c.get("NetworkSettings") or {}).get("Networks") if isinstance(c.get("NetworkSettings"), dict) else {}
    for net, x in (nets or {}).items() if isinstance(nets, dict) else []:
        if net in ("bridge", "host", "none") or not isinstance(x, dict):
            continue
        ipam = x.get("IPAMConfig") if isinstance(x.get("IPAMConfig"), dict) else {}
        one = {}
        if ipam.get("IPv4Address"):
            one["ipv4_address"] = str(ipam["IPv4Address"])
        if x.get("IPAddress") and x.get("IPPrefixLen"):
            try:
                one["subnet"] = str(ipaddress.ip_network(f"{x['IPAddress']}/{int(x['IPPrefixLen'])}", strict=False))
            except ValueError:
                pass
        if x.get("Gateway"):
            one["gateway"] = str(x["Gateway"])
        s.setdefault("networks", {})[str(net)[:64]] = one
    for key, mine in (("privileged", "Privileged"), ("init", "Init")):
        if h.get(mine) is True:
            s[key] = True
    for key, mine in (("cap_add", "CapAdd"), ("cap_drop", "CapDrop"), ("extra_hosts", "ExtraHosts"), ("dns", "Dns"),
                      ("security_opt", "SecurityOpt"), ("group_add", "GroupAdd")):
        if _strs(h.get(mine), 64, 300):
            s[key] = _strs(h.get(mine), 64, 300)
    devs = [f"{d.get('PathOnHost')}:{d.get('PathInContainer') or d.get('PathOnHost')}"
            + (f":{d['CgroupPermissions']}" if d.get("CgroupPermissions") and d["CgroupPermissions"] != "rwm" else "")
            for d in (h.get("Devices") or [])[:64] if isinstance(d, dict) and d.get("PathOnHost")] if isinstance(h.get("Devices"), list) else []
    if devs:
        s["devices"] = devs
    for r in h.get("DeviceRequests") or [] if isinstance(h.get("DeviceRequests"), list) else []:
        if isinstance(r, dict) and any("gpu" in (cap or []) for cap in r.get("Capabilities") or []):
            ids, count = r.get("DeviceIDs"), r.get("Count")
            s["gpus"] = _strs(ids, 16, 64) if ids else count if isinstance(count, int) and count > 0 else "all"
    if h.get("Runtime") and h["Runtime"] != "runc":
        s["runtime"] = str(h["Runtime"])[:64]
    rp = h.get("RestartPolicy") if isinstance(h.get("RestartPolicy"), dict) else {}
    if rp.get("Name") and rp["Name"] != "no":
        s["restart"] = str(rp["Name"]) + (f":{rp['MaximumRetryCount']}" if rp["Name"] == "on-failure" and rp.get("MaximumRetryCount") else "")
    if isinstance(h.get("ShmSize"), int) and h["ShmSize"] and h["ShmSize"] != 64 * 1024 * 1024:
        s["shm_size"] = h["ShmSize"]
    if isinstance(h.get("Sysctls"), dict) and h["Sysctls"]:
        s["sysctls"] = {str(k): str(v) for k, v in list(h["Sysctls"].items())[:32]}
    lc = h.get("LogConfig") if isinstance(h.get("LogConfig"), dict) else {}
    if lc.get("Config") or lc.get("Type") not in (None, "", "json-file"):
        s["logging"] = {"driver": str(lc.get("Type") or "json-file"),
                        **({"options": {str(k): str(v) for k, v in lc["Config"].items()}} if isinstance(lc.get("Config"), dict) and lc["Config"] else {})}
    if isinstance(h.get("Memory"), int) and h["Memory"] > 0:
        s["mem_limit"] = h["Memory"]
    if isinstance(h.get("NanoCpus"), int) and h["NanoCpus"] > 0:
        s["cpus"] = round(h["NanoCpus"] / 1e9, 3)
    if h.get("CpusetCpus"):
        s["cpuset"] = str(h["CpusetCpus"])[:64]
    for key, mine in (("pid", "PidMode"), ("ipc", "IpcMode")):
        if h.get(mine) and h[mine] not in ("private", "shareable", ""):
            s[key] = str(h[mine])[:64]
    if cfg.get("MacAddress"):
        s["mac_address"] = str(cfg["MacAddress"])[:32]
    return s


def read_libvirt_root(root):
    """What a libvirt configuration directory defines: [{"name", "xml",
    "autostart", "nvram": the variables file here or ""}]."""
    out = []
    q = os.path.join(root, "qemu")
    for fn in sorted(os.listdir(q)) if os.path.isdir(q) else []:
        if not fn.endswith(".xml"):
            continue
        try:
            xml = read_in(root, f"qemu/{fn}")
            dom = ET.fromstring(xml)
        except (OSError, ET.ParseError):
            continue
        name = (dom.findtext("name") or "").strip()
        if not VM_NAME_RE.fullmatch(name):
            continue
        nv = os.path.basename((dom.findtext("os/nvram") or "").strip())
        kept = os.path.join(q, "nvram", nv) if nv and kind_in(root, f"qemu/nvram/{nv}") == "file" else ""
        uuid = (dom.findtext("uuid") or "").strip().lower()
        out.append({"name": name, "xml": xml, "autostart": kind_in(root, f"qemu/autostart/{fn}") != "",
                    "nvram": kept,
                    "tpm": tpm_state(root, uuid) if dom.find("devices/tpm") is not None else ""})
    return out[:64]


def file_stem(name):
    """A domain's name as the start of a file's name here: itself where it
    is letters, digits, dots, dashes and underscores, and otherwise with
    each other character an underscore and a few digits of the name's own
    hash after it, so "Windows 10" and "Windows_10" never share a file."""
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    return safe if safe == name else f"{safe}-{hashlib.sha256(name.encode()).hexdigest()[:8]}"


UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def tpm_state(root, uuid, depth=4):
    """The folder of a domain's TPM state inside a libvirt configuration
    directory, wherever the old system kept it: a folder named by the
    domain's UUID with swtpm's tpm2 state in it (libvirt's own layout is
    swtpm/UUID/tpm2). "" when there is none."""
    if not UUID_RE.fullmatch(uuid or ""):
        return ""
    base = root.rstrip("/").count("/")
    for here, dirs, _ in os.walk(root):
        if here.count("/") - base >= depth:
            dirs[:] = []
            continue
        if os.path.basename(here).lower() == uuid and kind_in(here, "tpm2") == "dir":
            return here
    return ""


def read_libvirt_networks(root):
    """The libvirt networks a configuration directory defines: [{"name",
    "bridge", "xml", "autostart"}]. A VM on the old system's NAT network
    (libvirt's default, on virbr0) names it by its bridge or by its name."""
    out = []
    q = os.path.join(root, "qemu", "networks")
    for fn in sorted(os.listdir(q)) if os.path.isdir(q) else []:
        if not fn.endswith(".xml"):
            continue
        try:
            xml = read_in(root, f"qemu/networks/{fn}")
            net = ET.fromstring(xml)
        except (OSError, ET.ParseError):
            continue
        name = (net.findtext("name") or "").strip()
        br = net.find("bridge")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,31}", name):
            continue
        out.append({"name": name, "bridge": br.get("name", "") if br is not None else "", "xml": xml,
                    "autostart": kind_in(root, f"qemu/networks/autostart/{fn}") != ""})
    return out[:16]


def rewrite_domain(xml, emulator, ovmf_pair, nvram_path, lan, nets=None):
    """A domain another system defined, as this machine runs it: its own
    QEMU, its own UEFI firmware and a variables file of its own, and an
    interface on a bridge put on the LAN through `lan` (macvtap, as this
    machine's own VMs are). An interface on one of the old system's libvirt
    networks (`nets`, its bridge name to the network's name: a NAT network
    such as virbr0) stays on that network, which is defined here too. Its
    disks, passthrough and the rest kept as they were. (xml, [what changed])."""
    dom = ET.fromstring(xml)
    said = []
    dev = dom.find("devices")
    for iface in (dev.findall("interface") if dev is not None else []):
        src = iface.find("source")
        br = src.get("bridge", "") if src is not None and iface.get("type") == "bridge" else ""
        if br and br in (nets or {}):
            iface.set("type", "network")
            src.attrib.clear()
            src.set("network", nets[br])
    em = dev.find("emulator") if dev is not None else None
    if em is not None and emulator and (em.text or "").strip() != emulator:
        said.append(f"QEMU is {emulator} here")
        em.text = emulator
    loader = dom.find("os/loader")
    if loader is not None and ovmf_pair:
        loader.text = ovmf_pair[0]
        loader.set("readonly", "yes")
        loader.set("type", "pflash")
        loader.attrib.pop("secure", None)
        said.append(f"UEFI from {ovmf_pair[0]}")
        nv = dom.find("os/nvram")
        if nv is None:
            nv = ET.SubElement(dom.find("os"), "nvram")
        nv.text = nvram_path
        nv.set("template", ovmf_pair[1])
    on_br = bool(lan) and os.path.isdir(f"/sys/class/net/{lan}/bridge")
    for iface in (dev.findall("interface") if dev is not None else []):
        # A host with its card in a bridge (AerieOS): the VM's port is
        # on it, so it reaches this machine as well as the LAN.
        if on_br and iface.get("type") in ("bridge", "direct"):
            src = iface.find("source")
            was = (src.get("bridge") or src.get("dev") or "") if src is not None else ""
            iface.set("type", "bridge")
            if src is None:
                src = ET.SubElement(iface, "source")
            src.attrib.clear()
            src.set("bridge", lan)
            if was != lan:
                said.append(f"its network {was or 'bridge'} is {lan} here, the LAN and this machine alike")
            continue
        if iface.get("type") == "bridge" and lan:
            src = iface.find("source")
            br = src.get("bridge", "") if src is not None else ""
            iface.set("type", "direct")
            if src is None:
                src = ET.SubElement(iface, "source")
            src.attrib.clear()
            src.set("dev", lan)
            src.set("mode", "bridge")
            said.append(f"its network {br or 'bridge'} is the LAN through {lan} (this machine cannot reach it, other machines can)")
    return ET.tostring(dom, encoding="unicode"), said


# What an adopted domain or network may carry: its XML
# is a backup's, which anybody could have written, and libvirt runs what it
# says as root. What is optional (the old system's extra QEMU settings, a
# shared folder, an ISO, a console to a file, dnsmasq's options) is left out
# and said; what the VM cannot run without, when it is not on the adopted
# disks or this machine's own firmware, keeps that VM from being defined.
ADOPTED = "/mnt/"
FIRMWARE = ("/usr/share/", "/usr/lib/")
KEPT_PATHS = ("/var/lib/libvirt/", "/run/libvirt/")


def _under(path, roots):
    real = os.path.realpath(path)
    return any(real.startswith(r) for r in roots) and ".." not in path.split("/")


def _mounted_from():
    """The devices this machine has mounted, by their real paths."""
    out = set()
    with contextlib.suppress(OSError):
        with open("/proc/self/mounts") as f:
            for line in f:
                dev = line.split(" ", 1)[0]
                if dev.startswith("/dev/"):
                    out.add(os.path.realpath(dev))
    return out


def _drop_foreign(root, said, what):
    """Elements and attributes in a namespace of their own taken out of the
    tree, but for a <metadata>'s, which libvirt keeps and never acts on."""
    skip = {id(e) for m in root.iter("metadata") for e in m.iter()}
    for parent in list(root.iter()):
        if id(parent) in skip:
            continue
        for child in list(parent):
            if isinstance(child.tag, str) and child.tag.startswith("{"):
                parent.remove(child)
                skip.update(id(e) for e in child.iter())
                said.append(f"left out: {child.tag.split('}', 1)[1]} ({what})")
        for k in [k for k in parent.attrib if k.startswith("{")]:
            del parent.attrib[k]
    return root


def vet_domain(xml):
    """An adopted domain, rewritten, as it may be defined here: (xml, [what
    was left out], "" or why it is not defined at all)."""
    dom = ET.fromstring(xml)
    said = []
    _drop_foreign(dom, said, "a setting the old system's QEMU was given")
    dev = dom.find("devices")
    taken = None
    for disk in dev.findall("disk") if dev is not None else []:
        src = disk.find("source")
        if src is None:
            continue
        if disk.get("type") == "network":
            return xml, said, "a disk on the network, which is not adopted"
        if src.get("file"):
            if _under(src.get("file"), (ADOPTED,)):
                continue
            if disk.get("device") in ("cdrom", "floppy"):
                disk.remove(src)
                said.append(f"its {disk.get('device')} {src.get('file')} is ejected: it is not on the adopted disks")
                continue
            return xml, said, f"its disk {src.get('file')} is not on the adopted disks"
        if src.get("dev"):
            path = src.get("dev")
            taken = _mounted_from() if taken is None else taken
            real = os.path.realpath(path)
            if not path.startswith("/dev/disk/by-id/") or any(m == real or m.startswith(real) for m in taken):
                return xml, said, f"its disk {path} is not a whole disk named by its id that this machine leaves alone"
            continue
        if src.get("dir") and not _under(src.get("dir"), (ADOPTED,)):
            return xml, said, f"its disk {src.get('dir')} is not on the adopted disks"
    for fs in dev.findall("filesystem") if dev is not None else []:
        src = fs.find("source")
        where = (src.get("dir") or src.get("file") or src.get("name") or "") if src is not None else ""
        real = os.path.realpath(where) if where else ""
        if not where or not _under(where, (ADOPTED,)) or real.rstrip("/") == ADOPTED.rstrip("/"):
            dev.remove(fs)
            said.append(f"its shared folder {where or '(none named)'} is left out: only a folder on the adopted disks is shared")
    for kind in ("serial", "console", "channel", "parallel"):
        for el in dev.findall(kind) if dev is not None else []:
            src = el.find("source")
            path = src.get("path", "") if src is not None else ""
            if path and not _under(path, KEPT_PATHS):
                dev.remove(el)
                said.append(f"its {kind} to {path} is left out")
    for tag in ("loader", "nvram", "kernel", "initrd", "dtb"):
        el = dom.find(f"os/{tag}")
        path = (el.text or "").strip() if el is not None else ""
        if not path:
            continue
        ok = _under(path, FIRMWARE) if tag in ("loader", "dtb") else \
            _under(path, KEPT_PATHS) if tag == "nvram" else _under(path, (ADOPTED,))
        if not ok:
            return xml, said, f"its {tag} {path} is not this machine's own" + ("" if tag in ("kernel", "initrd") else " (no UEFI firmware here to boot it with)")
    return ET.tostring(dom, encoding="unicode"), said, ""


def vet_network(xml):
    """An adopted network as it may be defined here: dnsmasq's options (a
    dhcp-script runs as root) and a TFTP root (a folder served to the LAN)
    left out. (xml, [what was left out])."""
    net = ET.fromstring(xml)
    said = []
    _drop_foreign(net, said, "an option the old system gave dnsmasq")
    for ip in net.findall("ip"):
        for t in ip.findall("tftp"):
            ip.remove(t)
            said.append(f"left out: its TFTP root {t.get('root', '')}")
    return ET.tostring(net, encoding="unicode"), said


def domain_networks(xml, bybridge, names):
    """The old system's libvirt networks a domain's interfaces are on."""
    out = set()
    for iface in ET.fromstring(xml).findall("devices/interface"):
        src = iface.find("source")
        if src is None:
            continue
        if iface.get("type") == "bridge" and src.get("bridge") in bybridge:
            out.add(bybridge[src.get("bridge")])
        elif iface.get("type") == "network" and src.get("network") in names:
            out.add(src.get("network"))
    return out


def ensure_network(runner, job, virsh, net):
    """One of the old system's libvirt networks, here: defined from its XML
    where this machine has none of that name, started, and started with the
    machine where it was. What happened, in words."""
    name = net["name"]
    if subprocess.run(virsh + ["net-info", name], capture_output=True, timeout=30, check=False).returncode != 0:
        try:
            xml, left = vet_network(net["xml"])
        except ET.ParseError as e:
            return f"the network {name} is not one this machine can read ({e}): not defined"
        for x in left:
            job.say(f"the network {name}: {x}\n")
        with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False) as f:
            f.write(xml)
        try:
            rc = runner._sh(job, virsh + ["net-define", f.name], timeout=60)
        finally:
            os.unlink(f.name)
        if rc != 0:
            return f"the network {name} could not be defined here (above): VMs on it will not start until it is"
        made = f"the network {name} defined as the old system had it"
    else:
        made = f"the network {name} is here already, used as it is"
    if net.get("autostart"):
        runner._sh(job, virsh + ["net-autostart", name], timeout=30)
    active = "yes" in (subprocess.run(virsh + ["net-info", name], capture_output=True, text=True, timeout=30,
                                       check=False).stdout.split("Active:")[-1].split("\n")[0])
    if not active and runner._sh(job, virsh + ["net-start", name], timeout=60) != 0:
        return made + ", and it did not start (above)"
    return made + ", running"


def drop_tpm(xml):
    """The domain without its TPM device."""
    dom = ET.fromstring(xml)
    dev = dom.find("devices")
    for t in dev.findall("tpm") if dev is not None else []:
        dev.remove(t)
    return ET.tostring(dom, encoding="unicode")


def carry_vars(old, template, out, run=subprocess.run):
    """A domain's UEFI variables, for this machine's firmware: the old file
    where it is this firmware's size, else its variables (boot entries, the
    Secure Boot keys) written into a fresh copy of this firmware's store by
    virt-fw-vars, else that fresh copy alone. What happened, in words."""
    if old and os.path.isfile(old) and os.path.getsize(old) == os.path.getsize(template):
        shutil.copyfile(old, out)
        return ""
    shutil.copyfile(template, out)
    if not old or not os.path.isfile(old):
        return "its UEFI variables start fresh (the old system kept none)"
    tool = shutil.which("virt-fw-vars")
    if tool:
        with tempfile.TemporaryDirectory() as d:
            js = os.path.join(d, "vars.json")
            r = run([tool, "-i", old, "--output-json", js], capture_output=True, text=True, timeout=60, check=False)
            if r.returncode == 0:
                r = run([tool, "-i", template, "--set-json", js, "-o", out + ".new"], capture_output=True, text=True,
                        timeout=60, check=False)
            if r.returncode == 0 and os.path.isfile(out + ".new"):
                os.replace(out + ".new", out)
                return "its UEFI variables (its boot entries) carried into this machine's firmware"
            with contextlib.suppress(OSError):
                os.remove(out + ".new")
    return ("its UEFI variables start fresh (the old ones are another firmware's and could not be carried): "
            "a guest with no fallback loader stops at the UEFI shell until its boot entry is picked once")


def carry_tpm(x, here, swtpm_dir=None):
    """A domain's TPM, as this machine keeps it: the old state where it was
    copied out, under libvirt's own path for its UUID. [what was said]."""
    if "<tpm" not in x["xml"]:
        return []
    if not here:
        return ["defined without its TPM, since this machine has no swtpm: VM host, turned on again under Features, installs it, and the "
                "VM's Hardware dialog then gives it one (a fresh one: BitLocker asks for its recovery key once)"]
    uuid = (ET.fromstring(x["xml"]).findtext("uuid") or "").strip().lower()
    state = x.get("tpm") or ""
    if state and os.path.isdir(state) and UUID_RE.fullmatch(uuid):
        dest = os.path.join(swtpm_dir or env_or("AERIE_SWTPM_DIR", SWTPM_DIR), uuid)
        if not os.path.exists(dest):
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            # Its folders and plain files, and never a link: one kept as a
            # link led swtpm, which writes its state as root, wherever it
            # pointed.
            shutil.copytree(state, dest, symlinks=True,
                            ignore=lambda d, names: [n for n in names if not os.path.isdir(os.path.join(d, n)) and not os.path.isfile(os.path.join(d, n))
                                                     or os.path.islink(os.path.join(d, n))])
        return ["its TPM's state kept (a Windows guest may still ask for its BitLocker recovery key once, since the firmware is this machine's)"]
    return ["its TPM starts empty (the old system's state was not found): BitLocker asks for its recovery key once"]


def read_apps():
    return read_json(env_or("AERIE_ADOPT_APPS", APPS), {})


def apps_now():
    """For the census: what the image files said, without the definitions."""
    d = read_apps()
    if not d:
        return {}
    dk = d.get("docker") or {}
    return {"docker": {"autostart": list(dk.get("autostart") or [])[:256],
                       "digests": {k: str(v.get("digest") or "")[:200] for k, v in list((dk.get("containers") or {}).items())[:256]}},
            "vms": [{"name": v["name"], "autostart": bool(v.get("autostart")), "nvram": bool(v.get("nvram"))} for v in d.get("vms") or []][:64],
            "said": [str(x)[:300] for x in d.get("said") or []][:16],
            # ...and when, so the page fetches the containers' rows again.
            "at": int(d.get("at") or 0)}


def branches_mounted(branches):
    """Whether each branch of a merged tree (PATH=RW, PATH=RO) is mounted."""
    return all(os.path.ismount(str(b).split("=", 1)[0]) for b in branches or [])


class AdoptMixin:
    """The agent's storage-adopt job: one of the parts class Agent is made of."""
    _sh: "Callable[..., int]"
    hello_again: "Callable[..., None]"

    def adopt_pass(self):
        """Once a minute: an adopted disk or pool whose mount is missing (it
        was slow to appear at boot) mounted again, then the merged trees."""
        rec = read_record()
        p = rec.get("plan") or {}
        if not p or os.geteuid() != 0:
            return
        for z in p.get("zfs") or []:
            if not os.path.ismount(z["where"]):
                self._zfs_import(None, z)
        for m in p.get("mounts") or []:
            if not os.path.ismount(m["where"]) and os.path.isdir(m["where"]):
                subprocess.run(["mount", "-T", env_or("AERIE_ADOPT_FSTAB", FSTAB), m["where"]], capture_output=True, timeout=60, check=False)
        for where, branches in (p.get("merged") or {}).items():
            # Only over every branch mounted: a disk missing at boot leaves
            # its empty folder, which mergerfs would take as the disk, its
            # files gone from the tree and new ones written to memory.
            if not os.path.ismount(where) and os.path.isdir(where) and branches_mounted(branches):
                subprocess.run(["mount", "-T", env_or("AERIE_ADOPT_FSTAB", FSTAB), where], capture_output=True, timeout=60, check=False)

    def _zfs_import(self, job, z):
        """Import one pool as it is: no -f, never upgraded; read-only where
        asked. Imported with nothing mounted, then each of its datasets
        mounted only where its mountpoint is the plan's place for it or under
        it: the mountpoints are the disk's to say, and one saying /etc or
        /usr/local/sbin had root mount the disk's files there. The rc."""
        pool, where = str(z.get("pool") or ""), str(z.get("where") or "").rstrip("/")
        say = job.say if job is not None else (lambda t: log("adopt: " + t.rstrip("\n")))

        def run(argv):
            if job is None:
                return subprocess.run(argv, capture_output=True, timeout=120, check=False).returncode
            return self._sh(job, argv, timeout=120)
        if not ZPOOL_RE.fullmatch(pool) or not where.startswith("/mnt/"):
            say(f"refused: {pool[:40] or 'no pool'} at {where or 'nowhere'} is not a pool's name and a place under /mnt\n")
            return 64
        rc = run(["zpool", "import", "-N", "-o", "cachefile=none"] + (["-o", "readonly=on"] if z.get("readonly") else []) + [pool])
        if rc != 0 and pool not in subprocess.run(["zpool", "list", "-H", "-o", "name"], capture_output=True, text=True,
                                                  timeout=60, check=False).stdout.split():
            return rc
        listed = subprocess.run(["zfs", "list", "-H", "-r", "-t", "filesystem", "-o", "name,mountpoint,canmount,mounted", pool],
                                capture_output=True, text=True, timeout=60, check=False).stdout
        worst = 0
        for line in listed.splitlines():
            parts = line.split("\t")
            if len(parts) != 4:
                continue
            name, mp, canmount, mounted = parts
            if canmount == "off" or mp in ("none", "legacy", "-") or mounted == "yes":
                continue
            if mp == where or mp.startswith(where + "/"):
                worst = worst or run(["zfs", "mount", name])
            else:
                say(f"{name} is not mounted: its mountpoint {mp[:80]} is outside {where}, where this machine puts the pool\n")
        return worst

    def _mount_image(self, job, img):
        """An image file opened read-only at a folder of its own, its journal
        not replayed: the folder, or "" with why said."""
        if not (img.startswith("/mnt/") and ".." not in img.split("/") and os.path.isfile(img)):
            job.say(f"{img or 'no image'} is not a file under /mnt here\n")
            return ""
        fs = blkid_file(img).get("TYPE", "")
        if fs not in ("btrfs", "xfs", "ext4"):
            job.say(f"{img} holds {fs or 'nothing blkid knows'}, not the btrfs, XFS or ext4 an image file is\n")
            return ""
        d = tempfile.mkdtemp(prefix="bb-adopt-")
        opts = "loop,ro,nosuid,nodev,noexec," + {"xfs": "norecovery", "btrfs": "rescue=nologreplay", "ext4": "noload"}[fs]
        if self._sh(job, ["mount", "-o", opts, img, d], timeout=60) != 0:
            os.rmdir(d)
            return ""
        return d

    def _unmount_image(self, job, d):
        if d and os.path.ismount(d):
            self._sh(job, ["umount", d], timeout=60)
        if d:
            try:
                os.rmdir(d)
            except OSError:
                pass

    def _hand_specs(self, job, specs, autostart):
        """The containers' settings, to the controller for their compose
        files: one upload while the read runs. Said in the job's log when
        taken; what the page says when not, else ""."""
        if not specs:
            return "Docker: no container's settings to hand over"
        fd, path = tempfile.mkstemp(prefix="bb-oldapps-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"specs": specs, "autostart": list(autostart)}, f)
            st, r = self.ctl.upload(f"oldapps-put?job={job.job['id']}", path, timeout=120)
        finally:
            with contextlib.suppress(OSError):
                os.unlink(path)
        if st == 200 and not (r or {}).get("error"):
            job.say(f"Docker: each container's settings handed to the controller for its compose file ({len(specs)})\n")
            return ""
        return f"Docker: the controller did not take the containers' settings ({(r or {}).get('error') or st}), so it has no compose files of them"

    def _apply_apps(self, job, action, cfg):
        """read-apps, define-vms and docker-network."""
        say = job.say
        if action == "read-apps":
            got, said = {}, []
            dk = cfg.get("docker") if isinstance(cfg.get("docker"), dict) else {}
            vm = cfg.get("vms") if isinstance(cfg.get("vms"), dict) else {}
            for what, spec in (("docker", dk), ("vms", vm)):
                img = str(spec.get("image") or "")
                if not img:
                    continue
                d = self._mount_image(job, img)
                if not d:
                    said.append(f"{what}: {img} was not read (above)")
                    continue
                try:
                    if what == "docker":
                        got["docker"] = read_docker_root(d, str(spec.get("autostart_file") or ""))
                        n = len(got["docker"]["containers"])
                        said.append(f"Docker: {n} container{'' if n == 1 else 's'} ran, {len(got['docker']['autostart'])} started with the machine")
                        # Their settings go to the controller, which writes
                        # their compose files; kept nowhere here, since an
                        # env holds passwords.
                        handed = self._hand_specs(job, got["docker"].pop("specs", {}), got["docker"]["autostart"])
                        if handed:
                            said.append(handed)
                    else:
                        doms = read_libvirt_root(d)
                        os.makedirs(NVRAM_KEPT, exist_ok=True)
                        for x in doms:
                            safe = file_stem(x["name"])
                            if x["nvram"]:
                                keep = os.path.join(NVRAM_KEPT, safe + ".fd")
                                shutil.copyfile(x["nvram"], keep)
                                x["nvram"] = keep
                            # Its TPM's state, copied out before the image
                            # is closed: a Windows guest's BitLocker is
                            # sealed to it.
                            if x.get("tpm"):
                                keep = os.path.join(TPM_KEPT, safe)
                                shutil.rmtree(keep, ignore_errors=True)
                                shutil.copytree(x["tpm"], keep, symlinks=True)
                                x["tpm"] = keep
                        got["vms"] = doms
                        got["vm_networks"] = read_libvirt_networks(d)
                        got["vfio"] = sorted({str(a).lower() for a in (spec.get("vfio") or []) if isinstance(a, str)
                                              and re.fullmatch(r"[0-9a-fA-F]{4}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-7]", a)})[:32]
                        said.append(f"VMs: {len(doms)} defined, {sum(1 for x in doms if x['autostart'])} started with the machine"
                                    + (f", {sum(1 for x in doms if x.get('tpm'))} with a TPM's state" if any(x.get("tpm") for x in doms) else ""))
                finally:
                    self._unmount_image(job, d)
            got["said"] = said
            got["at"] = int(time.time())
            write_json(env_or("AERIE_ADOPT_APPS", APPS), got, makedirs=True)
            for line in said:
                say(line + "\n")
            self.hello_again("the old system's containers and VMs were read")
            return ("succeeded", 0) if ("docker" in got or "vms" in got) else ("failed", 1)
        if action == "vm":
            name, op = str(cfg.get("name") or ""), str(cfg.get("op") or "")
            if op not in VM_OPS or name not in {x["name"] for x in read_apps().get("vms") or []}:
                say("refused: an adopted VM by its name, and start, shutdown, off, autostart-on or autostart-off\n")
                return "failed", 64
            argv = ["virsh", "-c", "qemu:///system", VM_OPS[op][0], name, *VM_OPS[op][1:]]
            rc = self._sh(job, argv, timeout=120)
            self.hello_again(f"the VM {name}: {op}")
            return ("succeeded", 0) if rc == 0 else ("failed", rc)
        if action == "docker-network":
            name, subnet, gw = str(cfg.get("name") or ""), str(cfg.get("subnet") or ""), str(cfg.get("gateway") or "")
            if not NET_RE.fullmatch(name) or not CIDR_RE.fullmatch(subnet) or (gw and not IP_RE.fullmatch(gw)):
                say("refused: a network is a name, a subnet like 192.168.1.0/24 and a gateway address\n")
                return "failed", 64
            if subprocess.run(["docker", "network", "inspect", name], capture_output=True, timeout=30, check=False).returncode == 0:
                say(f"the network {name} is here already\n")
                return "succeeded", 0
            from .vms import lan_iface
            lan = lan_iface()
            # A network that is not the LAN's (one the old system's Docker
            # made of its own, for its containers to find each other) is
            # made the same way here: a bridge of its own.
            if not on_lan(subnet, lan):
                rc = self._sh(job, ["docker", "network", "create", "--subnet", subnet, *(["--gateway", gw] if gw else []), name], timeout=60)
                if rc == 0:
                    say(f"the network {name}: {subnet}, a bridge of this machine's Docker as it was on the old system's\n")
                return ("succeeded", 0) if rc == 0 else ("failed", rc)
            if not lan:
                say("refused: this machine has no wired interface for a network of fixed addresses on the LAN\n")
                return "failed", 65
            rc = self._sh(job, ["docker", "network", "create", "-d", "macvlan", "--subnet", subnet, *(["--gateway", gw] if gw else []),
                                "-o", f"parent={lan}", name], timeout=60)
            if rc == 0:
                say(f"the network {name}: {subnet} on {lan}, each container at its own address (this machine cannot reach them there, other machines can)\n")
            return ("succeeded", 0) if rc == 0 else ("failed", rc)
        # define-vms: each named domain of what read-apps kept, as this machine runs it.
        from . import vmhw
        from .vms import lan_iface, ovmf
        apps = read_apps()
        doms = {x["name"]: x for x in apps.get("vms") or []}
        names = [str(n) for n in (cfg.get("names") or []) if isinstance(n, str)][:64]
        if not names or not shutil.which("virsh"):
            say("refused: name the VMs to define, on a machine with libvirt (the VM host feature)\n")
            return "failed", 64
        virsh = ["virsh", "-c", "qemu:///system"]
        have = {n.strip() for n in subprocess.run(virsh + ["list", "--all", "--name"], capture_output=True, text=True,
                                                  timeout=30, check=False).stdout.splitlines() if n.strip()}
        emulator = shutil.which("qemu-system-x86_64") or ""
        pair, lan, bad = ovmf(), lan_iface(), []
        oldnets = {x["name"]: x for x in apps.get("vm_networks") or []}
        bybridge = {x["bridge"]: x["name"] for x in oldnets.values() if x.get("bridge")}
        want_nets, pci_wanted = set(), False
        for n in names:
            if n in doms and n not in have:
                want_nets |= domain_networks(doms[n]["xml"], bybridge, set(oldnets))
                pci_wanted = pci_wanted or "type='pci'" in doms[n]["xml"].replace('"', "'")
        for net in sorted(want_nets):
            say(ensure_network(self, job, virsh, oldnets[net]) + "\n")
        for n in names:
            x = doms.get(n)
            if not x:
                say(f"{n}: not one the old system defined\n")
                bad.append(n)
                continue
            if n in have:
                say(f"{n}: defined here already, left as it is\n")
                continue
            nv = os.path.join(NVRAM_DIR, file_stem(n) + "_VARS.fd")
            xml, said = rewrite_domain(x["xml"], emulator, pair, nv, lan, bybridge)
            try:
                xml, left, why = vet_domain(xml)
            except ET.ParseError as e:
                left, why = [], f"its definition does not read ({e})"
            if why:
                say(f"{n}: not defined here: {why}\n")
                bad.append(n)
                continue
            said += left
            if "<tpm" in xml and not vmhw.tpm_here():
                # libvirt refuses a TPM it cannot emulate at define: the VM
                # is defined without it rather than not at all.
                xml = drop_tpm(xml)
            if pair and "<loader" in x["xml"]:
                os.makedirs(NVRAM_DIR, exist_ok=True)
                said.append(carry_vars(x.get("nvram") or "", pair[1], nv))
            said += carry_tpm(x, vmhw.tpm_here())
            with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False) as f:
                f.write(xml)
            try:
                rc = self._sh(job, virsh + ["define", f.name], timeout=60)
            finally:
                os.unlink(f.name)
            if rc != 0:
                bad.append(n)
                continue
            if x.get("autostart"):
                self._sh(job, virsh + ["autostart", n], timeout=30)
                said.append("starts with the machine, as it did")
            say(f"{n}: defined; " + "; ".join(w for w in said if w) + "\n")
        # The devices the old system held for its VMs from boot, held here
        # the same way: from the next restart.
        if apps.get("vfio"):
            held, why = vmhw.hold_for_vms(apps["vfio"])
            if held:
                say(f"held for VMs from the next restart, as the old system held them: {', '.join(held)}\n")
            for w in why:
                say(w + "\n")
        if pci_wanted and not glob.glob("/sys/kernel/iommu_groups/*"):
            say("the IOMMU is off on this machine, so a VM given a PCI device will not start: the Nodes page, Features, IOMMU, then restart\n")
        self.hello_again("VMs were defined")
        return ("succeeded", 0) if not bad else ("failed", 1)

    def _apply_storage_adopt(self, job, cfg):
        say = job.say
        action = str(cfg.get("adopt") or "")
        if action not in ACTIONS:
            say(f"refused: {action or 'no action'} is not one of {', '.join(ACTIONS)}\n")
            return "failed", 64
        if action != "dry" and os.geteuid() != 0:
            say("refused: adopting disks mounts them, which this agent cannot as it is not root\n")
            return "failed", 77
        if action in ("read-apps", "define-vms", "docker-network", "vm"):
            return self._apply_apps(job, action, cfg)
        rec = read_record()
        if action == "release":
            p = rec.get("plan") or {}
            if not p:
                say("nothing is adopted here\n")
                return "succeeded", 0
            if rec.get("taken"):
                say("refused: the array is taken over, its parity SnapRAID's over these disks: destroy the array on the Storage page first\n")
                return "failed", 64
            for where in p.get("merged") or {}:
                if os.path.ismount(where):
                    self._sh(job, ["umount", where], timeout=60)
            for m in p.get("mounts") or []:
                if os.path.ismount(m["where"]):
                    self._sh(job, ["umount", m["where"]], timeout=60)
            # A pool whose export failed and that is still imported is still
            # in use: forgetting it would leave it here with no record of it.
            held = [z["pool"] for z in p.get("zfs") or []
                    if self._sh(job, ["zpool", "export", z["pool"]], timeout=120) != 0
                    and self._sh(job, ["zpool", "list", "-H", "-o", "name", z["pool"]], timeout=60) == 0]
            busy = [w for w in [*(p.get("merged") or {}), *(m["where"] for m in p.get("mounts") or [])] if os.path.ismount(w)]
            if busy or held:
                still = [*busy, *(f"the pool {n}" for n in held)]
                say(f"still in use, so nothing was forgotten: {', '.join(still)} (something has a file open there)\n")
                return "failed", 1
            write_fstab({})
            write_record({})
            say("released: every adopted disk and pool unmounted and forgotten, each as it was\n")
            return "succeeded", 0
        if rec.get("plan") and action == "adopt":
            say("refused: disks are adopted here already; release them first\n")
            return "failed", 66
        from .disks import disks_now
        want = cfg.get("want") if isinstance(cfg.get("want"), dict) else {}
        p = plan(want, disks_now(smart=False))
        for line in p["said"]:
            say(line + "\n")
        for line in p["refused"]:
            say("refused: " + line + "\n")
        if action == "dry":
            say("a dry run: nothing was mounted\n" if not p["refused"] else "a dry run: what is refused above stops the adoption\n")
            return ("succeeded", 0) if not p["refused"] else ("failed", 65)
        if p["refused"]:
            say("nothing was mounted\n")
            return "failed", 65
        if p.get("merged") and not shutil.which("mergerfs"):
            say("refused: no mergerfs on this machine for /mnt/user; install Storage on its Features section first\n")
            return "failed", 65
        if p.get("zfs") and not shutil.which("zpool"):
            say("refused: a ZFS pool or disk is named and this machine has no zpool; install Storage on its Features section first\n")
            return "failed", 65
        for m in [*p["mounts"], *({"where": w} for w in p["merged"])]:
            os.makedirs(m["where"], exist_ok=True)
        write_fstab(p)
        write_record({"plan": p, "writable": want.get("writable") is True, "from": str(want.get("from") or "adopted")[:16],
                      "at": int(time.time())})
        failed = []
        for z in p["zfs"]:
            if self._zfs_import(job, z) != 0:
                failed.append(z["where"])
                say(f"{z['pool']} was not imported (above): a pool the old system did not export says it was in use on another system, "
                    "and it is not forced\n")
        for m in p["mounts"]:
            if self._sh(job, ["mount", "-T", env_or("AERIE_ADOPT_FSTAB", FSTAB), m["where"]], timeout=60) != 0:
                failed.append(m["where"])
                if m.get("ro"):
                    say(f"{m['where']} did not mount read-only (above). A disk the old system did not shut down cleanly may need its "
                        "journal replayed, which writes it: mount it once on the old system and shut that down cleanly, or adopt writable\n")
        for where, branches in p["merged"].items():
            # Never over a branch that did not mount: its empty folder would
            # stand in for the disk.
            if not branches_mounted(branches) or self._sh(job, ["mount", "-T", env_or("AERIE_ADOPT_FSTAB", FSTAB), where], timeout=60) != 0:
                failed.append(where)
        if failed:
            say(f"adopted, but not mounted yet: {', '.join(failed)}; tried again every minute, and Release undoes all of it\n")
            return "failed", 1
        say("adopted: every disk and pool mounted as it was, its paths kept\n")
        return "succeeded", 0
