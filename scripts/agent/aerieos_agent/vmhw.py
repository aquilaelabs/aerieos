"""A VM's hardware beyond its size: CPU pinning, a memory ceiling it
may balloon to, its network, a project folder shared in by virtiofs, and
devices passed through from the host (USB, PCI, a GPU with its vBIOS).

A VM's hardware is one record, `hw`, applied to its libvirt XML at New VM and
on a stopped VM alike, so the two can never disagree. Everything in it is
checked against its shape here before it reaches the XML; who may ask for
what (a passthrough is an administrator's) is the controller's to decide.
"""
import base64
import contextlib
import glob
import os
import re
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET  # nosemgrep: python.lang.security.use-defused-xml.use-defused-xml (libvirt's own XML from virsh on this node; and ElementTree resolves no external entity)
from . import names
from .base import write_atomic

PCI_RE = re.compile(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]")
USB_ID_RE = re.compile(r"0x[0-9a-f]{4}")
TAG_RE = re.compile(r"[a-z][a-z0-9_-]{0,30}")
VBIOS_DIR = "vbios"
MAX_CPUS = 512


def _read(path, default=""):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


def _cpulist(text):
    """'0-3,8' as [0, 1, 2, 3, 8]."""
    out = []
    for part in str(text or "").split(","):
        a, _, b = part.strip().partition("-")
        if a.isdigit():
            out += list(range(int(a), int(b) + 1)) if b.isdigit() else [int(a)]
    return out[:MAX_CPUS]


def host_hw(sys_root="/sys"):
    """What a VM here could be given, for the census: the CPU threads in
    their core pairs (as a hypervisor's form draws them), the USB devices, the PCI devices
    with their IOMMU group and the driver that has them, and whether the
    IOMMU is on (without it no PCI device is passed through)."""
    pairs, seen = [], set()
    for d in sorted(glob.glob(f"{sys_root}/devices/system/cpu/cpu[0-9]*"), key=lambda p: int(re.sub(r"\D", "", os.path.basename(p)))):
        sib = tuple(_cpulist(_read(f"{d}/topology/thread_siblings_list")))
        if sib and sib not in seen:
            seen.add(sib)
            pairs.append(list(sib))
    usb = []
    mounts = _mounts()
    for d in sorted(glob.glob(f"{sys_root}/bus/usb/devices/*")):
        v, p = _read(f"{d}/idVendor"), _read(f"{d}/idProduct")
        if not (v and p) or _read(f"{d}/bDeviceClass") == "09":     # hubs are the host's own
            continue
        name = " ".join(x for x in (_read(f"{d}/manufacturer"), _read(f"{d}/product")) if x)[:80]
        # What names it again after a replug or a reboot: its serial,
        # and its port (bus-port.port, the physical socket) when two are
        # alike; and what the host does with it, which a Give refuses on.
        port = os.path.basename(d)
        ifaces = glob.glob(f"{d}/{port}:*")
        drivers = sorted({os.path.basename(os.readlink(f"{i}/driver")) for i in ifaces if os.path.islink(f"{i}/driver")})
        disks = sorted(os.path.basename(b) for i in ifaces for b in glob.glob(f"{i}/host*/target*/*/block/*"))
        real = os.path.realpath(d)
        ctl = next((part for part in real.split("/") if PCI_RE.fullmatch(part)), "")
        usb.append({"vendor": "0x" + v.lower(), "product": "0x" + p.lower(), "name": name or f"{v}:{p}",
                    "serial": _read(f"{d}/serial")[:64], "port": port,
                    "bus": int(_read(f"{d}/busnum") or 0), "dev": int(_read(f"{d}/devnum") or 0),
                    "speed": _read(f"{d}/speed"), "driver": ",".join(drivers)[:60], "ctl": ctl,
                    "use": _usb_use(disks, mounts, sys_root)})
    pci = []
    groups = glob.glob(f"{sys_root}/kernel/iommu_groups/*")
    lan = _lan_pci(sys_root)
    for d in sorted(glob.glob(f"{sys_root}/bus/pci/devices/*")):
        addr = os.path.basename(d)
        cls = _read(f"{d}/class")
        # Displays, sound, USB and network controllers, storage: what a person
        # passes through; bridges and the host's own plumbing are left out.
        if not cls.startswith(("0x03", "0x04", "0x0c03", "0x02", "0x01")):
            continue
        link = f"{d}/iommu_group"
        drv = f"{d}/driver"
        # What the host itself needs of it: the interface its
        # default route leaves by, a storage controller with a mounted disk
        # behind it, the USB controller a device the host uses hangs off.
        host = ""
        if addr == lan:
            host = "the host's LAN interface"
        elif cls.startswith("0x01"):
            held = [u for u in _pci_disks(d, mounts) if u]
            host = held[0] if held else ""
        elif cls.startswith("0x0c03"):
            held = [u["use"][0] for u in usb if u["ctl"] == addr and u["use"]]
            host = held[0] if held else ""
        pci.append({"addr": addr, "class": cls[:8], "vendor": _read(f"{d}/vendor"), "device": _read(f"{d}/device"),
                    "group": os.path.basename(os.readlink(link)) if os.path.islink(link) else "",
                    "driver": os.path.basename(os.readlink(drv)) if os.path.islink(drv) else "", "host": host})
    return {"cpus": pairs[:256], "usb": usb[:64], "pci": pci[:64], "iommu": bool(groups),
            "bridges": bridges(sys_root), "vnets": vnets(), "tpm": tpm_here()}


# Devices held for VMs from boot: each PCI address given to
# vfio-pci before any driver of the host's can take it, as the machine a VM
# came from held them, so a card the host would have taken is free when
# the VM starts. A udev rule by address (driver_override), which a device
# bound early (in the initramfs) is unbound from at the root's coldplug;
# kept in /etc, which an AerieOS machine keeps across boots.
VFIO_RULES = "/etc/udev/rules.d/70-aerieos-vfio.rules"


def vfio_rules(addrs):
    """The rules file's text for these addresses ("" for none)."""
    if not addrs:
        return ""
    lines = ["# Written by AerieOS: these PCI devices are vfio-pci's from boot, for VMs (R163 step 16)."]
    for a in addrs:
        lines.append(f'ACTION=="add", SUBSYSTEM=="pci", KERNEL=="{a}", ATTR{{driver_override}}="vfio-pci", '
                     'RUN+="/bin/sh -c \'/usr/sbin/modprobe -b vfio-pci; [ -e /sys$devpath/driver ] && echo $kernel > /sys$devpath/driver/unbind; '
                     'echo $kernel > /sys/bus/pci/drivers_probe\'"')
    return "\n".join(lines) + "\n"


def hold_for_vms(addrs, sys_root="/sys", path=None):
    """Hold these PCI addresses for VMs from the next boot: (held, [why each
    left out]). One the host needs (its LAN card, a disk it has mounted) or
    that is not on this machine is left out and said."""
    path = path or os.environ.get("AERIE_VFIO_RULES", VFIO_RULES)
    have = {d["addr"]: d for d in host_hw(sys_root)["pci"]}
    held, said = [], []
    for a in sorted({str(x).lower() for x in addrs or []}):
        if not PCI_RE.fullmatch(a):
            said.append(f"{a[:20]}: not a PCI address")
        elif not os.path.isdir(f"{sys_root}/bus/pci/devices/{a}"):
            said.append(f"{a}: not on this machine")
        elif (have.get(a) or {}).get("host"):
            said.append(f"{a}: left to this machine, which needs it ({have[a]['host']})")
        else:
            held.append(a)
    text = vfio_rules(held)
    if text:
        write_atomic(path, text, makedirs=True)
    return held, said


# What a VM's interface can be (as the old system's form
# offers): the space's own network, the host's LAN, any bridge on the host
# by name, or a libvirt network by name; and its model, from QEMU's list.
NET_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,31}")
MODELS = ("virtio", "e1000e", "e1000", "rtl8139", "vmxnet3")
MAC_RE = re.compile(r"([0-9a-f]{2}:){5}[0-9a-f]{2}")
DOCKER_BR = re.compile(r"docker\d+|br-[0-9a-f]{12}")


def bridges(sys_root="/sys"):
    """The host's bridges by name, its VMs' own networks' (bbvm-, virbr's
    libvirt makes for a network) left out: those are offered as networks."""
    out = []
    for d in sorted(glob.glob(f"{sys_root}/class/net/*/bridge")):
        n = os.path.basename(os.path.dirname(d))
        # Docker's own (docker0, br-<id>) are its containers' networks, not a
        # place for a VM: left out as the spaces' own are.
        if NET_NAME.fullmatch(n) and not n.startswith("bbvm-") and not DOCKER_BR.fullmatch(n):
            out.append(n)
    return out[:32]


def vnets():
    """libvirt's networks by name, the spaces' own (bbvm-) left out."""
    if not shutil.which("virsh"):
        return []
    try:
        r = subprocess.run(["virsh", "-c", "qemu:///system", "net-list", "--all", "--name"], capture_output=True,
                           text=True, timeout=10, check=False, start_new_session=True)
    except (OSError, subprocess.SubprocessError):
        return []
    return [n for n in r.stdout.split() if NET_NAME.fullmatch(n) and not n.startswith("bbvm-")][:32]


def net_ok(net):
    """Whether `net` names a network a VM can be given."""
    if net in ("project", "lan"):
        return True
    kind, _, name = str(net or "").partition(":")
    # Never a container network's bridge (docker0, br-<id>), which the
    # listing leaves out: picked by name, it put a VM on another space's
    # containers' network.
    return kind in ("br", "net") and bool(NET_NAME.fullmatch(name)) and not name.startswith("bbvm-") \
        and not (kind == "br" and DOCKER_BR.fullmatch(name))


def _mounts():
    """What is mounted where, by device, with the swap devices."""
    out = {}
    for path, col in (("/proc/mounts", 1), ("/proc/swaps", -1)):
        try:
            with open(path) as f:
                for line in f.read().splitlines()[1 if col < 0 else 0:]:
                    p = line.split()
                    if len(p) > 1 and p[0].startswith("/dev/"):
                        out.setdefault(os.path.realpath(p[0]), p[col] if col > 0 else "swap")
        except OSError:
            pass
    return out


def _disk_use(dk, mounts, sys_root="/sys"):
    """How the host uses block device `dk` and its partitions: a mount (the
    root or /boot said as booting from it), swap, or a pool (md, LVM, a
    mapper) holding it."""
    for dev, mnt in mounts.items():
        base = os.path.basename(dev)
        if base == dk or re.fullmatch(rf"{re.escape(dk)}p?\d+", base):
            if mnt in ("/", "/boot", "/boot/efi"):
                return f"the host boots from it ({base} is {mnt})"
            return f"{base} is {'swap' if mnt == 'swap' else 'mounted at ' + mnt}"
    held = glob.glob(f"{sys_root}/block/{dk}/holders/*") + glob.glob(f"{sys_root}/block/{dk}/{dk}*/holders/*")
    if held:
        return f"{dk} is in {os.path.basename(held[0])} (a pool or a mapper)"
    return ""


def _usb_use(disks, mounts, sys_root="/sys"):
    return [u for u in (_disk_use(dk, mounts, sys_root) for dk in disks) if u][:8]


def _pci_disks(d, mounts):
    """The use of each disk behind a storage controller's sysfs directory."""
    return [_disk_use(os.path.basename(b), mounts) for b in glob.glob(f"{d}/*/host*/target*/*/block/*")
            + glob.glob(f"{d}/host*/target*/*/block/*") + glob.glob(f"{d}/nvme/nvme*/nvme*n*")]


def _lan_pci(sys_root="/sys"):
    """The PCI address of the interface the default route leaves by."""
    try:
        with open("/proc/net/route") as f:
            for line in f.read().splitlines()[1:]:
                p = line.split()
                if len(p) > 3 and p[1] == "00000000" and int(p[3], 16) & 2:
                    # A bridge (br0) has no device: its port is the card.
                    ports = sorted(glob.glob(f"{sys_root}/class/net/{p[0]}/brif/*"))
                    names = [os.path.basename(x) for x in ports] or [p[0]]
                    for n in names:
                        dev = f"{sys_root}/class/net/{n}/device"
                        if os.path.islink(dev):
                            return os.path.basename(os.path.realpath(dev))
                    return ""
    except (OSError, ValueError):
        pass
    return ""


USB_SERIAL_RE = re.compile(r"[\w.:+/-]{0,64}")
USB_PORT_RE = re.compile(r"\d{1,3}-[\d.]{1,20}")


def usb_want(d):
    """A device as the controller names one: its vendor and product,
    its serial and its port; None when it is not that shape."""
    if not isinstance(d, dict) or not (USB_ID_RE.fullmatch(str(d.get("vendor"))) and USB_ID_RE.fullmatch(str(d.get("product")))):
        return None
    serial, port = str(d.get("serial") or ""), str(d.get("port") or "")
    if not USB_SERIAL_RE.fullmatch(serial) or (port and not USB_PORT_RE.fullmatch(port)):
        return None
    return {"vendor": d["vendor"], "product": d["product"], "serial": serial, "port": port}


def usb_find(usb, want):
    """The host's device `want` names, or None: the ones of its vendor and
    product, the one with its serial among them, and when two are alike with
    no serial to tell them apart, the one in its port."""
    same = [u for u in usb if u.get("vendor") == want["vendor"] and u.get("product") == want["product"]]
    if want.get("serial"):
        # A serial named is the device: one alike with another serial is
        # another device, never a match.
        same = [u for u in same if u.get("serial") == want["serial"]]
    if len(same) > 1 and want.get("port"):
        same = [u for u in same if u.get("port") == want["port"]]
    return same[0] if same else None


def usb_same(a, b):
    """Whether two device names are of one device: vendor and product, and
    the serial where both have one, else the port where both have one."""
    if (a.get("vendor"), a.get("product")) != (b.get("vendor"), b.get("product")):
        return False
    if a.get("serial") and b.get("serial"):
        return a["serial"] == b["serial"]
    if a.get("port") and b.get("port"):
        return a["port"] == b["port"]
    return True


def usb_hostdev(dev, by_address=False):
    """libvirt's hostdev for one USB device: by vendor and
    product, optional at the VM's start so a stick pulled out does not keep
    it from starting, and by its bus and device number too when the host
    has two alike, so the right one goes."""
    h = ET.Element("hostdev", mode="subsystem", type="usb", managed="yes")
    src = ET.SubElement(h, "source", startupPolicy="optional")
    ET.SubElement(src, "vendor", id=dev["vendor"])
    ET.SubElement(src, "product", id=dev["product"])
    if by_address:
        ET.SubElement(src, "address", bus=str(int(dev.get("bus") or 0)), device=str(int(dev.get("dev") or 0)))
    return ET.tostring(h, encoding="unicode")


def usb_refresh(xml, kept, usb):
    """The domain's USB hostdevs that name a bus and device number, pointed
    at where each device is now (its numbers move with every replug and
    reboot): the new XML, or None when nothing moved. Never at a device the
    host uses (the stick it boots from, alike and with no serial to tell
    it from the one given), and never two at one device: each kept device
    is looked for among the ones the host leaves alone, and found once. A
    device not here now keeps its old numbers while no device alike has
    them; where one has (numbers are handed out again at a boot), it is
    pointed at device 0 of its bus, which no device is. Its source is
    optional, so the VM starts without it."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None
    at = lambda u: (str(u.get("bus")), str(u.get("dev")))  # noqa: E731
    # Where each kept device is now, by its vendor and product.
    free, found = [u for u in usb if not u.get("use")], {}
    for k in kept:
        dev = usb_find(free, k)
        if dev:
            free = [u for u in free if u is not dev]
            found.setdefault((k.get("vendor"), k.get("product")), []).append(at(dev))
    addrs = []
    for h in root.findall("devices/hostdev"):
        addr, v, p = h.find("source/address"), h.find("source/vendor"), h.find("source/product")
        if h.get("type") == "usb" and addr is not None and v is not None and p is not None:
            addrs.append((addr, (v.get("id"), p.get("id"))))
    # One that points at its device already keeps it; the others take what
    # is left of theirs, in order.
    rest = []
    for addr, vp in addrs:
        here = (addr.get("bus"), addr.get("device"))
        if here in found.get(vp, []):
            found[vp].remove(here)
        else:
            rest.append((addr, vp, here))
    moved = False
    for addr, vp, here in rest:
        new = found[vp].pop(0) if found.get(vp) else None
        if new is None and any(at(u) == here and (u.get("vendor"), u.get("product")) == vp for u in usb):
            new = (here[0], "0")
        if new and new != here:
            addr.set("bus", new[0])
            addr.set("device", new[1])
            moved = True
    return ET.tostring(root, encoding="unicode") if moved else None


# What a VNC server on this machine alone listens on: any account here can
# dial it, which is what the socket form below is for.
_LOOPBACK = ("127.0.0.1", "localhost", "::1")


def screen_at(xml):
    """Where a running VM's screen answers, from its live XML: ("unix",
    path) for the socket libvirt made for it, ("tcp", port) for one still
    on the loopback port it was started with before this agent, or None
    for no screen, or one listening anywhere else, which is not AerieOS's
    to relay."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None
    for g in root.findall("devices/graphics"):
        if g.get("type") != "vnc":
            continue
        listens = g.findall("listen")
        sock = g.get("socket") or next((x.get("socket") for x in listens if x.get("type") == "socket" and x.get("socket")), "")
        if sock.startswith("/"):
            return "unix", sock
        addr = g.get("listen") or next((x.get("address") for x in listens if x.get("type") == "address"), "")
        port = g.get("port") or ""
        if addr in _LOOPBACK and port.isdigit() and int(port) > 0:
            return "tcp", int(port)
    return None


def screen_private(xml):
    """The domain's VNC screen moved off the loopback, where every account
    of the machine could dial it and a password was optional, onto a unix
    socket libvirt makes in the domain's own folder, which root and the
    emulator's account alone reach: the new XML, or None when nothing
    moved. Its password and the rest of the element are kept. A screen
    somebody set to listen on another address is theirs, and stays."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None
    moved = False
    for g in root.findall("devices/graphics"):
        if g.get("type") != "vnc":
            continue
        listens = g.findall("listen")
        if any(x.get("type") == "socket" for x in listens) or g.get("socket"):
            continue
        addr = g.get("listen") or next((x.get("address") for x in listens if x.get("type") == "address"), "")
        if addr not in _LOOPBACK:
            continue
        for k in ("listen", "port", "autoport", "websocket"):
            g.attrib.pop(k, None)
        for x in listens:
            g.remove(x)
        ET.SubElement(g, "listen", type="socket")
        moved = True
    return ET.tostring(root, encoding="unicode") if moved else None


def tpm_here():
    """Whether libvirt can give a VM a TPM here: swtpm and its setup tool."""
    return bool(shutil.which("swtpm") and shutil.which("swtpm_setup"))


def tpm_xml(machine=""):
    """The TPM a VM is given: CRB on a q35 machine, TIS on an older one."""
    el = ET.Element("tpm", model="tpm-crb" if "q35" in (machine or "q35") else "tpm-tis")
    ET.SubElement(el, "backend", type="emulator", version="2.0")
    return el


def clean(hw, vcpus, mem_mb, project=""):
    """The record as it may be applied, or (None, why). `project`, where the
    job names it, is the one whose folder a shared folder must be in."""
    hw = hw if isinstance(hw, dict) else {}
    out = {}
    if hw.get("cpuset") is not None:
        # An empty set is unpinned: the host schedules it as it likes.
        out["cpuset"] = sorted({int(c) for c in hw["cpuset"] if str(c).isdigit()})[:MAX_CPUS]
    if hw.get("mem_max_mb") not in (None, ""):
        try:
            mx = int(hw["mem_max_mb"])
        except (TypeError, ValueError):
            return None, "the memory ceiling is a whole number of MB"
        if mx < mem_mb:
            return None, f"the memory ceiling ({mx} MB) is under what it starts with ({mem_mb} MB)"
        out["mem_max_mb"] = mx
    if hw.get("net") is not None:
        if not net_ok(hw["net"]):
            return None, "a VM's network is its space's, the LAN, a bridge on the host or a libvirt network, by name"
        out["net"] = hw["net"]
    if hw.get("model") not in (None, ""):
        if hw["model"] not in MODELS:
            return None, f"a network model is one of {', '.join(MODELS)}"
        out["model"] = hw["model"]
    if hw.get("mac") not in (None, ""):
        mac = str(hw["mac"]).strip().lower()
        if not MAC_RE.fullmatch(mac) or int(mac[:2], 16) & 1:
            return None, "a MAC is six pairs of hex digits, and not a multicast one"
        out["mac"] = mac
    if hw.get("tpm") is not None:
        # A TPM 2.0 emulated by swtpm, its state kept by libvirt with the
        # domain: Windows 11 will not install without one.
        if hw["tpm"] is True and not tpm_here():
            return None, "this machine has no software TPM (swtpm); VM host, turned on again under its Features, installs it"
        out["tpm"] = hw["tpm"] is True
    if hw.get("share") is not None:
        sh = hw["share"] if isinstance(hw["share"], dict) else {}
        if sh:
            path = os.path.normpath(str(sh.get("path") or ""))
            parts = path.split("/")
            if not path.startswith("/workspace/") or ".." in parts or len(parts) < 3 or (project and parts[2] != project):
                return None, "a shared folder is one of the space's own, under /workspace"
            # Where it really is: virtiofsd serves a link's target as root,
            # so a link to / or to another project's folder in the project's
            # tree gave the VM that. Resolved, inside the project's own
            # folder, and the resolved path is what the domain is given.
            root, real = os.path.realpath("/workspace/" + parts[2]), os.path.realpath(path)
            if real != root and not real.startswith(root + "/"):
                return None, f"{path} leads out of the space's folder, to {real}"
            path = real
            tag = str(sh.get("tag") or "project")
            if not TAG_RE.fullmatch(tag):
                return None, "a shared folder's tag is a short lowercase name"
            out["share"] = {"path": path, "tag": tag, "ro": sh.get("ro") is True}
        else:
            out["share"] = {}
    if hw.get("devices") is not None:
        devs = []
        for d in hw["devices"][:8] if isinstance(hw["devices"], list) else []:
            if not isinstance(d, dict):
                continue
            if d.get("type") == "usb" and USB_ID_RE.fullmatch(str(d.get("vendor"))) and USB_ID_RE.fullmatch(str(d.get("product"))):
                devs.append({"type": "usb", "vendor": d["vendor"], "product": d["product"]})
            elif d.get("type") == "pci" and PCI_RE.fullmatch(str(d.get("addr"))):
                rom = str(d.get("rom") or "")
                devs.append({"type": "pci", "addr": d["addr"], **({"rom": rom} if re.fullmatch(r"[0-9a-f.-]+\.rom", rom) else {})})
            else:
                return None, f"not a device this takes: {str(d)[:80]}"
        out["devices"] = devs
    return out, ""


def _pci_parts(addr):
    dom, bus, rest = addr.split(":")
    slot, fn = rest.split(".")
    return {"domain": "0x" + dom, "bus": "0x" + bus, "slot": "0x" + slot, "function": "0x" + fn}


def _need(parent, tag):
    """A child the domain's XML must have; a domain without it is not one
    this made, and is refused by name rather than half edited."""
    el = parent.find(tag)
    if el is None:
        raise ValueError(f"the domain's XML has no <{tag}>")
    return el


VIRTIOFSD_WRAP = names.found("/usr/local/libexec", "{slug}-virtiofsd")
GUEST_UID = 2000   # the VM's account, whose the shared folder's files are inside (the wrapper's squash-host)


def virtiofsd():
    """What libvirt runs for a shared folder, or "" when this machine lacks
    a part: VM host's wrapper (provision-linux.sh, vmhost_virtiofsd), which
    maps every uid in the VM to the folder's owner here, and virtiofsd
    itself, on the PATH on some systems, in libexec or qemu's folder on
    others."""
    real = shutil.which("virtiofsd") or next((p for p in ("/usr/libexec/virtiofsd", "/usr/lib/qemu/virtiofsd")
                                              if os.path.exists(p)), "")
    return VIRTIOFSD_WRAP if real and os.access(VIRTIOFSD_WRAP, os.X_OK) else ""


def rom_name(addr):
    """The file a PCI card's dumped vBIOS is kept in, under VBIOS_DIR."""
    return addr.replace(":", "-") + ".rom"


def apply(xml, hw, vcpus, mem_mb, lan="", network="", vbios_dir="", fsd=""):
    """The domain's XML with `hw` in it: each key given replaces what the XML
    had of it, each left out keeps it."""
    ET.register_namespace("bb", f"https://{names.ORIGIN}.dev/vm/1")       # vms.META_NS, frozen
    root = ET.fromstring(xml)
    dev, vcpu_el, mem_el = _need(root, "devices"), _need(root, "vcpu"), _need(root, "memory")
    if "cpuset" in hw:
        for old in root.findall("cputune"):
            root.remove(old)
        if hw["cpuset"]:
            tune = ET.Element("cputune")
            for i in range(vcpus):
                ET.SubElement(tune, "vcpupin", vcpu=str(i), cpuset=str(hw["cpuset"][i % len(hw["cpuset"])]))
            root.insert(list(root).index(vcpu_el) + 1, tune)
    if "mem_max_mb" in hw:
        mem_el.set("unit", "MiB")
        mem_el.text = str(hw["mem_max_mb"])
        cur = root.find("currentMemory")
        if cur is None:
            cur = ET.Element("currentMemory", unit="MiB")
            root.insert(list(root).index(mem_el) + 1, cur)
        cur.set("unit", "MiB")
        cur.text = str(mem_mb)
        for old in dev.findall("memballoon"):
            dev.remove(old)
        ET.SubElement(dev, "memballoon", model="virtio")
    if "net" in hw:
        nic = dev.find("interface")
        mac = nic.find("mac") if nic is not None else None
        # On the LAN, a port on the host's bridge where it has one;
        # a bridge or a libvirt network by name, as picked (step 4).
        net = hw["net"]
        kind, _, name = net.partition(":")
        if net == "lan" and not lan:
            # Never an interface on a card with no name, which libvirt
            # defines and then cannot start.
            raise ValueError("this machine has no interface to put a VM on the LAN by")
        on_br = net == "lan" and os.path.isdir(f"/sys/class/net/{lan}/bridge")
        if kind == "br":
            new = ET.Element("interface", type="bridge")
        elif kind == "net":
            new = ET.Element("interface", type="network")
        else:
            new = ET.Element("interface", type=("bridge" if on_br else "direct") if net == "lan" else "network")
        if hw.get("mac"):
            ET.SubElement(new, "mac", address=hw["mac"])
        elif mac is not None:
            new.append(mac)
        if kind == "br":
            ET.SubElement(new, "source", bridge=name)
        elif kind == "net":
            ET.SubElement(new, "source", network=name)
        elif on_br:
            ET.SubElement(new, "source", bridge=lan)
        elif net == "lan":
            ET.SubElement(new, "source", dev=lan, mode="bridge")
        else:
            ET.SubElement(new, "source", network=network)
        was = nic.find("model") if nic is not None else None
        ET.SubElement(new, "model", type=hw.get("model") or (was.get("type") if was is not None else "") or "virtio")
        if nic is not None:
            dev.insert(list(dev).index(nic), new)
            dev.remove(nic)
        else:
            dev.append(new)
    if "tpm" in hw:
        for old in dev.findall("tpm"):
            dev.remove(old)
        if hw["tpm"]:
            t = root.find("os/type")
            dev.append(tpm_xml(t.get("machine", "") if t is not None else ""))
    if "share" in hw:
        for old in dev.findall("filesystem"):
            dev.remove(old)
        for old in root.findall("memoryBacking"):
            root.remove(old)
        if hw["share"]:
            # virtiofs wants the guest's memory shared with virtiofsd.
            mb = ET.Element("memoryBacking")
            ET.SubElement(mb, "source", type="memfd")
            ET.SubElement(mb, "access", mode="shared")
            root.insert(list(root).index(vcpu_el), mb)
            fs = ET.SubElement(dev, "filesystem", type="mount", accessmode="passthrough")
            ET.SubElement(fs, "driver", type="virtiofs")
            if fsd:
                ET.SubElement(fs, "binary", path=fsd)
            ET.SubElement(fs, "source", dir=hw["share"]["path"])
            ET.SubElement(fs, "target", dir=hw["share"]["tag"])
            if hw["share"]["ro"]:
                ET.SubElement(fs, "readonly")
    if "devices" in hw:
        for old in dev.findall("hostdev"):
            dev.remove(old)
        for d in hw["devices"]:
            if d["type"] == "usb":
                h = ET.SubElement(dev, "hostdev", mode="subsystem", type="usb", managed="yes")
                src = ET.SubElement(h, "source", startupPolicy="optional")
                ET.SubElement(src, "vendor", id=d["vendor"])
                ET.SubElement(src, "product", id=d["product"])
            else:
                h = ET.SubElement(dev, "hostdev", mode="subsystem", type="pci", managed="yes")
                src = ET.SubElement(h, "source")
                ET.SubElement(src, "address", **_pci_parts(d["addr"]))
                # The card's dumped vBIOS when it has one, as a passthrough
                # setup wants: named for it or as dumped here.
                rom = d.get("rom") or rom_name(d["addr"])
                if vbios_dir and (d.get("rom") or os.path.isfile(os.path.join(vbios_dir, rom))):
                    ET.SubElement(h, "rom", file=os.path.join(vbios_dir, rom))
    return ET.tostring(root, encoding="unicode")


def lanbridge_name():
    from .lanbridge import BRIDGE
    return BRIDGE


def read(xml):
    """What a domain's XML says of its hardware, for the census and the
    Hardware dialog's starting values."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return {}
    out = {}
    pins = sorted({int(str(p.get("cpuset"))) for p in root.findall("cputune/vcpupin") if str(p.get("cpuset") or "").isdigit()})
    out["cpuset"] = pins
    mem, cur = root.find("memory"), root.find("currentMemory")
    if mem is not None and cur is not None and mem.text and cur.text and mem.text != cur.text:
        unit = 1024 if (mem.get("unit") or "KiB") in ("KiB", "k") else 1
        out["mem_max_mb"] = int(mem.text) // unit
    nic = root.find("devices/interface")
    src = nic.find("source") if nic is not None else None
    kind = nic.get("type") if nic is not None else ""
    br = src.get("bridge", "") if src is not None else ""
    vn = src.get("network", "") if src is not None else ""
    # The LAN is the card's macvtap or the host's own bridge (br0);
    # another bridge or a libvirt network is named, a space's is "project".
    out["net"] = ("lan" if kind == "direct" or (kind == "bridge" and br == lanbridge_name())
                  else f"br:{br}" if kind == "bridge" and br
                  else f"net:{vn}" if kind == "network" and vn and not vn.startswith("bbvm-")
                  else "project")
    m = nic.find("model") if nic is not None else None
    out["model"] = (m.get("type") if m is not None else "") or "virtio"
    mc = nic.find("mac") if nic is not None else None
    out["mac"] = (mc.get("address") if mc is not None else "") or ""
    fs = root.find("devices/filesystem")
    if fs is not None and fs.find("source") is not None:
        out["share"] = {"path": fs.find("source").get("dir") or "", "tag": (fs.find("target").get("dir") if fs.find("target") is not None else ""),
                        "ro": fs.find("readonly") is not None}
    devs = []
    for h in root.findall("devices/hostdev"):
        if h.get("type") == "usb":
            v, p = h.find("source/vendor"), h.find("source/product")
            if v is not None and p is not None:
                devs.append({"type": "usb", "vendor": v.get("id"), "product": p.get("id")})
        elif h.get("type") == "pci":
            a = h.find("source/address")
            if a is not None:
                devs.append({"type": "pci", "addr": "%s:%s:%s.%s" % tuple(str(a.get(k) or "0x0")[2:].zfill(w) for k, w in
                                                                         (("domain", 4), ("bus", 2), ("slot", 2), ("function", 1)))})
    out["devices"] = devs
    out["tpm"] = root.find("devices/tpm") is not None
    return out


def vbios_keep(addr, b64, out_dir, say):
    """A .rom given for the card at `addr` instead of dumped, kept where a
    dump would be, so its VM's hostdev carries it. Returns its name or "".
    """
    try:
        data = base64.b64decode(b64, validate=True)
    except ValueError:
        data = b""
    if not PCI_RE.fullmatch(addr) or not 2_000 <= len(data) <= 2 * 1024 * 1024 or data[:2] != b"\x55\xaa":
        say("refused: not a vBIOS for a PCI address (an option ROM starts 55 AA and is 2 KB to 2 MB)\n")
        return ""
    os.makedirs(out_dir, exist_ok=True)
    name = rom_name(addr)
    write_atomic(os.path.join(out_dir, name), data)
    say(f"{name}: {len(data) // 1024} KB, given on the VMs page\n")
    return name


def _virsh(args, timeout=30):
    """One virsh command with a time limit: what ran, or None where it did
    not run or did not end in time."""
    try:
        return subprocess.run(["virsh", "-c", "qemu:///system", *args], capture_output=True, text=True,
                              timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return None


def card_busy(addr, sys_root="/sys"):
    """Why the PCI card at `addr` is not one to take for a moment, or "":
    a driver of this machine's own has it (its screen, its containers'
    work), or a VM is running with it."""
    drv = f"{sys_root}/bus/pci/devices/{addr}/driver"
    name = os.path.basename(os.readlink(drv)) if os.path.islink(drv) else ""
    if name and name != "vfio-pci":
        return f"this machine's own driver ({name}) has the card"
    r = _virsh(["list", "--name"], 15)
    if r is None or r.returncode != 0:
        return "libvirt did not say which VMs are running"
    for vm in [n.strip() for n in r.stdout.splitlines() if n.strip()][:128]:
        x = _virsh(["dumpxml", vm], 15)
        if x is None or x.returncode != 0:
            return f"libvirt did not say what {vm} holds"
        if any(d.get("type") == "pci" and d.get("addr") == addr for d in read(x.stdout).get("devices") or []):
            return f"{vm} is running with the card"
    return ""


def vbios_dump(addr, out_dir, say, sys_root="/sys", held=None):
    """A GPU's vBIOS read through sysfs, the way the usual dump script
    does it: the VGA function only; a throwaway domain started and
    destroyed with the card in it to wake its ROM when the first read comes
    back short, only for a card nothing else has (card_busy), each step of
    it within its time and the domain taken away again however the steps
    went; kept under the VM host's own folder by its PCI address.
    Root's, but for what it writes in that folder, which is done inside
    `held()` where one is given: the caller's way of writing there as the
    account whose folder it is. Returns the file's name, or "" with why
    said."""
    held = held or contextlib.nullcontext
    if not PCI_RE.fullmatch(addr):
        say(f"refused: {addr} is not a PCI address\n")
        return ""
    d = f"{sys_root}/bus/pci/devices/{addr}"
    if not _read(f"{d}/class").startswith("0x0300"):
        say(f"refused: {addr} is not a GPU's display function (VGA); a card's audio or USB part has no vBIOS\n")
        return ""
    with held():
        os.makedirs(out_dir, exist_ok=True)
    name = rom_name(addr)
    dest = os.path.join(out_dir, name)

    def read_rom():
        try:
            with open(f"{d}/rom", "w") as f:
                f.write("1")
            with open(f"{d}/rom", "rb") as f:
                data = f.read()
        except OSError as e:
            say(f"the ROM did not read: {e}\n")
            data = b""
        finally:
            try:
                with open(f"{d}/rom", "w") as f:
                    f.write("0")
            except OSError:
                pass
        return data

    data = read_rom()
    busy = card_busy(addr, sys_root) if len(data) < 70_000 else ""
    if busy:
        # Waking it takes the card from whatever has it: never from this
        # machine's own driver or from a VM that is running with it.
        say(f"the first read was short, and the card is not woken with a throwaway VM: {busy}\n")
    elif len(data) < 70_000:
        # A card the host booted on keeps its ROM shadowed until a guest has
        # had it once: a domain with the card in it, started and destroyed.
        say("the first read was short: waking the card with a throwaway VM, then reading again\n")
        tmp = "bbvm-vbios-wake"
        arch = os.uname().machine
        machine = "q35" if arch == "x86_64" else "virt"
        xml = (f"<domain type='kvm'><name>{tmp}</name><memory unit='MiB'>256</memory><vcpu>1</vcpu>"
               f"<os><type arch='{arch}' machine='{machine}'>hvm</type></os><devices>"
               f"<hostdev mode='subsystem' type='pci' managed='yes'><source><address "
               + " ".join(f"{k}='{v}'" for k, v in _pci_parts(addr).items()) + "/></source></hostdev></devices></domain>")
        path = os.path.join(out_dir, tmp + ".xml")
        try:
            with held():
                write_atomic(path, xml)
            _virsh(["define", path], 30)
            if _virsh(["start", tmp], 60) is not None:
                time.sleep(9)
        finally:
            _virsh(["destroy", tmp], 30)
            _virsh(["undefine", tmp], 30)
            try:
                os.unlink(path)
            except OSError:
                pass
        data = read_rom()
    if len(data) < 2_000:
        say("no vBIOS came back: the card may need binding to vfio-pci at boot first, or it is the one the "
            "host's own screen uses; a .rom from the card's maker (or TechPowerUp's collection) can be given instead\n")
        return ""
    with held():
        write_atomic(dest, data)
    say(f"{name}: {len(data) // 1024} KB{', which is small for a vBIOS: try it, and give a .rom instead if the VM shows nothing' if len(data) < 70_000 else ''}\n")
    return name
