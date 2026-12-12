"""The installer on the machine's own screen: AerieOS's medium started with
its menu's Install entry (aerie_install=1 on the kernel's command line) runs
the whole system from the medium, and this is the one page it serves until
the machine restarts from its disk: the disk AerieOS goes on, what is on it
now, and the job that lays it out. The image shows the page on the machine's
own screen (usr/lib/aerieos-os/kiosk), and it is served to that screen
alone: a browser elsewhere on the network is told where the install is
happening and can change nothing. No account is made here; the first page of
the installed machine makes its owner.

The work is the own machine's node's: a system job (os-install) its root
agent answers with the image's own lay-disk, onto a disk the image's own list
offers at that moment, so this page, the console installer and the build's
check lay a disk out one way.
"""
import os
import re
from html import escape

import seams

WORD = "aerie_install=1"
FEATURES = (("vmhost", "VM host: KVM through libvirt, for the VMs page"),
            ("iommu", "IOMMU on the kernel's command line, for PCI and USB passthrough"))
DISK = re.compile(r"/dev/[A-Za-z0-9/_-]{1,60}")
LOOPBACK = ("127.0.0.1", "::1", "::ffff:127.0.0.1")

_deps = {}
_asked = None


def configure(*, nodes, cmdline=None):
    global _asked
    _deps.update(nodes=nodes, cmdline=cmdline or seams.get("AERIE_CMDLINE") or "/proc/cmdline")
    _asked = None


def asked():
    """Whether this start is the medium's Install entry. Read once: the
    kernel's command line does not change under a running system."""
    global _asked
    if _asked is None:
        try:
            with open(_deps.get("cmdline") or "/proc/cmdline", encoding="utf-8", errors="replace") as f:
                _asked = WORD in f.read().split()
        except OSError:
            _asked = False
    return _asked


def at_screen(peer, headers):
    """Whether a request is the machine's own screen's: from this machine,
    and not handed on by anything in front of the dashboard."""
    if str(peer or "") not in LOOPBACK:
        return False
    return not any(headers.get(h) for h in ("X-Forwarded-For", "Forwarded", "X-Real-IP"))


def _own():
    nodes = _deps["nodes"]
    return next((n for n in nodes.node_list() if nodes.own_machine(n) and n.get("state") not in ("retired", "pending")), None)


def _job(n):
    """The newest install job on the machine, or the restart after it."""
    nodes = _deps["nodes"]
    for j in nodes.jobs_for(node_id=n["id"], type="system", n=20):
        if (j.get("spec") or {}).get("apply") in ("os-install", "reboot"):
            return j
    return None


def view():
    """What the page shows now: {ready, version, vmhost, disks, job, state,
    disk, tail}. `state` is "" (nothing asked yet), "running", "failed",
    "done" or "restarting"."""
    n = _own()
    rep = ((n or {}).get("reported") or {}).get("os_install") or {}
    out = {"ready": bool(n and rep.get("asked")), "version": str(rep.get("version") or ""), "vmhost": rep.get("vmhost") is True,
           "disks": list(rep.get("disks") or []), "state": "", "disk": "", "tail": []}
    j = _job(n) if n else None
    if not j:
        return out
    spec = j.get("spec") or {}
    if spec.get("apply") == "reboot":
        out["state"] = "restarting" if j.get("state") not in ("failed", "canceled") else "done"
        return out
    out["disk"] = str((spec.get("config") or {}).get("disk") or "")
    st = j.get("state")
    out["state"] = "done" if st == "succeeded" else "failed" if st in ("failed", "canceled") else "running"
    full = _deps["nodes"].job(j["id"]) or {}
    out["tail"] = [ln[:200] for ln in str(full.get("log") or "").splitlines() if ln.strip()][-8:]
    return out


def start(disk, sure, features):
    """Queue the install onto `disk`: "" or why not."""
    v = view()
    if not v["ready"]:
        return "This machine is still starting from the medium. The page goes on by itself."
    if v["state"] in ("running", "restarting"):
        return "An install is already running on this machine."
    if not sure:
        return "Tick the box that says everything on the disk is lost, or nothing is installed."
    if not DISK.fullmatch(str(disk or "")) or not any(d.get("name") == disk for d in v["disks"]):
        return "Pick the disk AerieOS goes on."
    feats = [f for f, _ in FEATURES if f in (features or [])]
    r = _deps["nodes"].os_install(_own(), disk, feats)
    return "" if r.get("ok") else str(r.get("error") or "The install could not be started.")


def restart():
    """The machine restarted, once AerieOS is on its disk: "" or why not."""
    v = view()
    if v["state"] != "done":
        return "AerieOS is not on a disk of this machine yet."
    r = _deps["nodes"].os_install_restart(_own())
    return "" if r.get("ok") else str(r.get("error") or "The restart could not be asked for.")


def _size(b):
    b = int(b or 0)
    return f"{b / 1e12:.1f} TB" if b >= 1e12 else f"{b / 1e9:.0f} GB" if b >= 1e9 else f"{b / 1e6:.0f} MB"


def _holds(d):
    rows = d.get("holds") or []
    if not rows:
        return "nothing on it that this machine can read"
    said = [" ".join(x for x in (escape(os.path.basename(str(h.get("name") or ""))), _size(h.get("size")),
                                escape(str(h.get("fstype") or "no filesystem")), escape(str(h.get("label") or ""))) if x)
            for h in rows[:6]]
    more = len(rows) - len(said)
    return "; ".join(said) + (f"; and {more} more" if more > 0 else "")


def fields(v, error=""):
    """The card's body for the machine's own screen, as the sign-in card's
    fields are: (title, said, html, refresh seconds or 0)."""
    err = f'<p class="err">{escape(error)}</p>' if error else ""
    ver = f" {escape(v['version'])}" if v["version"] else ""
    if v["state"] == "restarting":
        return ("install", "Restarting",
                '<p class="note">This machine is restarting from its disk. If it starts from the medium again, take the medium out and restart it.</p>', 0)
    if v["state"] == "done":
        return ("install", f"AerieOS{ver} is installed",
                f'{err}<p class="note">AerieOS{ver} is on <b>{escape(v["disk"])}</b>. Take the medium out, then press Restart.</p>'
                '<p class="note">The machine comes up as its own controller. Its screen says the address its first page answers at, '
                'from a browser on this network; that page makes the owner.</p>'
                '<button type="submit" formaction="/install/restart" autofocus>Restart</button>', 0)
    if v["state"] == "running":
        tail = "".join(f"<li>{escape(ln)}</li>" for ln in v["tail"])
        return ("install", f"Installing AerieOS{ver}",
                f'<p class="note">Laying out <b>{escape(v["disk"])}</b>. This takes a few minutes; the page goes on by itself. '
                'Leave the medium in until it says to take it out.</p>'
                + (f'<ul class="tail">{tail}</ul>' if tail else ""), 3)
    if not v["ready"]:
        return ("install", f"Install AerieOS{ver}",
                '<p class="note">AerieOS is starting from the medium. The disks of this machine are listed here in a moment; '
                'the page goes on by itself.</p>', 3)
    if v["state"] == "failed" and not error:
        tail = "".join(f"<li>{escape(ln)}</li>" for ln in v["tail"][-4:])
        err = (f'<p class="err">Nothing was installed on {escape(v["disk"])}, which may be partly written.</p>'
               + (f'<ul class="tail">{tail}</ul>' if tail else ""))
    if not v["disks"]:
        return ("install", f"Install AerieOS{ver}",
                f'{err}<p class="note">No disk to install onto: this machine shows none beside the medium it started from, '
                'and none with nothing mounted. Connect a disk; the page looks again by itself.</p>', 5)
    # The keys start where the next answer is: on the disks while there is
    # one to pick, on the box that says what is lost where there is one disk
    # and it is picked already.
    one = len(v["disks"]) == 1
    rows = "".join(
        f'<label><input type="radio" name="disk" value="{escape(d["name"], quote=True)}" required'
        f'{" checked" if one else " autofocus" if i == 0 else ""}> <span><b>{escape(d["name"])}</b> {_size(d.get("size"))}'
        f'{" " + escape(d["model"]) if d.get("model") else ""}{" · " + escape(d["tran"]) if d.get("tran") else ""}'
        f'<span class="note">Holds now: {_holds(d)}</span></span></label>'
        for i, d in enumerate(v["disks"]))
    feats = "".join(
        f'<label><input type="checkbox" name="feature" value="{f}"{" checked" if f == "vmhost" and v["vmhost"] else ""}'
        f'{" disabled" if f == "vmhost" and not v["vmhost"] else ""}> '
        f'{escape(said if f != "vmhost" or v["vmhost"] else "VM host: this CPU shows no virtualization, so VMs cannot run here")}</label>'
        for f, said in FEATURES)
    return ("install", f"Install AerieOS{ver}",
            f'{err}<fieldset class="moveask"><legend>The disk AerieOS goes on</legend>{rows}</fieldset>'
            '<p class="note">The whole disk is laid out again: two root slots for updates and a data partition grown to the disk. '
            'The medium this machine started from is never offered, nor a disk in use.</p>'
            f'<fieldset class="moveask"><legend>Turned on at the first start</legend>{feats}'
            '<p class="note">Each can change later on This machine.</p></fieldset>'
            f'<label class="tick"><input type="checkbox" name="sure" value="1" required{" autofocus" if one else ""}> '
            'Everything on the disk picked is lost. There is no undo.</label>'
            '<button type="submit">Install AerieOS</button>', 0)


def away_fields(v):
    """The card for a browser that is not the machine's own screen: where
    the install is happening and how far it is, and nothing to press."""
    ver = f" {escape(v['version'])}" if v["version"] else ""
    if v["state"] in ("done", "restarting"):
        return ("install", f"AerieOS{ver} is installed",
                '<p class="note">AerieOS is on a disk of this machine, which restarts from it at its own screen once the medium is out. '
                'Its first page is at this address then.</p>', 15)
    if v["state"] == "failed":
        return ("install", f"AerieOS{ver} is being installed",
                '<p class="note">The install on this machine did not finish. Its own screen says why, and is where it is tried again.</p>', 15)
    if v["state"] == "running":
        return ("install", f"AerieOS{ver} is being installed",
                '<p class="note">A disk of this machine is being laid out now, asked for at its own screen. '
                'Once it has restarted from its disk, its first page is at this address.</p>', 15)
    return ("install", f"AerieOS{ver} is being installed",
            '<p class="note">This machine was started from AerieOS\'s medium to be installed, and that is done at its own screen. '
            'Once it has restarted from its disk, its first page is at this address.</p>', 15)
