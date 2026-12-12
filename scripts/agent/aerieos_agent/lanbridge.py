"""The host's wired LAN interface in a bridge on AerieOS.

A VM on macvtap cannot talk to its own host, so a VM made a node on the
controller's own machine never reached its controller, and one a move
brought back could not knock. AerieOS puts the interface its default route
leaves by in a Linux bridge, br0, as the system it replaces did: the bridge
is given the interface's own MAC, written into its .netdev (left to itself,
udev gives a new bridge a MAC of its own, and the router a new lease: walked
on the 4951 stick, 10.0.2.16 where the card had .15), so the router's
reservation for that card still answers, and the host's address moves to br0. A VM's port on br0 reaches the LAN and the
host alike.

Applied once, at a boot, by the own node's root agent: an update reboots
into the new image, so an existing machine takes it at the boot after its
update and a new install at its first. Committed and confirmed as the
Network page's change is: the files written, networkd reloaded, and br0 must
hold an address and the default route within CONFIRM_S, or the files go
back and the machine is as it was, said in the log and the census. What the
files were is written down before any of them changes (pending_path), so an
agent that stops inside that time leaves the next one what to put back.

The Network page keeps working: its own file for br0 (00-SLUG-br0)
sorts ahead of this module's (10-aerieos-br0), and a static setting it had
written for the card itself moves to br0 here, since an address on a bridge
port is not an address the machine answers on.

Docker's forwarding drops what it does not know, and frames bridged
between a VM and the LAN pass through it once br_netfilter is loaded (Docker
loads it), so keep_forward holds one rule in DOCKER-USER for br0.
"""
import contextlib
import os
import re
import subprocess
import time
import xml.etree.ElementTree as ET  # nosemgrep: python.lang.security.use-defused-xml.use-defused-xml (libvirt's own XML for this host's domains)

from . import names
from .backends import _have
from .base import IPTABLES_BIN, NETWORKCTL_BIN, NETWORKD_DIR, _run, log, read_json, write_atomic, write_json

BRIDGE = "br0"
CONFIRM_S = 60
SYS_NET = os.environ.get("AERIE_SYS_NET", "/sys/class/net")


# This module's own, not base.env_or: a variable set to nothing counts as
# set here.
def _env(k, d):
    return os.environ.get(k, d)


def netdev_path():
    return os.path.join(NETWORKD_DIR, "00-aerieos-br0.netdev")


def port_path(iface):
    # Ahead of the image's 80-dhcp and of the 00-SLUG- file the Network page
    # writes for the card, under any slug (a digit sorts before a letter):
    # the first match is the one networkd reads.
    return os.path.join(NETWORKD_DIR, f"00-0-port-{iface}.network")


def earlier_port_paths(iface):
    """The port's file as builds before named it, after the product's slug,
    which sorted behind the page's own file under some slugs."""
    return [os.path.join(NETWORKD_DIR, f"00-{s}-port-{iface}.network") for s in (names.SLUG, *names.EARLIER_SLUGS)]


def bridge_path():
    # Behind the Network page's 00-SLUG-br0, which is the person's say.
    return os.path.join(NETWORKD_DIR, "10-aerieos-br0.network")


def page_path(iface):
    return names.found(NETWORKD_DIR, f"00-{{slug}}-{iface}.network")


def is_bridge(iface, sys_net=None):
    return bool(iface) and os.path.isdir(os.path.join(sys_net or SYS_NET, iface, "bridge"))


def wired(iface, sys_net=None):
    """A physical wired interface: a device behind it, no wireless, not a bridge."""
    base = os.path.join(sys_net or SYS_NET, iface)
    return (bool(re.fullmatch(r"(en|eth)[A-Za-z0-9_.-]{0,13}", iface or "")) and os.path.exists(os.path.join(base, "device"))
            and not os.path.isdir(os.path.join(base, "wireless")) and not os.path.isdir(os.path.join(base, "bridge")))


def mac_of(iface, sys_net=None):
    try:
        with open(os.path.join(sys_net or SYS_NET, iface, "address"), encoding="utf-8") as f:
            mac = f.read().strip().lower()
    except OSError:
        return ""
    return mac if re.fullmatch(r"([0-9a-f]{2}:){5}[0-9a-f]{2}", mac) and mac != "00:00:00:00:00:00" else ""


def stick_path():
    """The stick's own static settings (usr/lib/aerieos-os/net, from
    AERIE_NET_ADDRESS in its env file), for every wired card."""
    return os.path.join(_env("AERIE_NETWORK_RUN_DIR", "/run/systemd/network"), "10-aerieos-stick.network")


def static_of(text):
    """The [Network] section's Address, Gateway and DNS lines of a networkd
    file, or "" when it sets no address."""
    lines, inside = [], False
    for ln in (text or "").splitlines():
        s = ln.strip()
        if s.startswith("["):
            inside = s == "[Network]"
        elif inside and re.match(r"(Address|Gateway|DNS)=\S", s):
            lines.append(s)
    return "\n".join(lines) + "\n" if any(x.startswith("Address=") for x in lines) else ""


def plan(iface, page_text=None, mac="", stick_text=None):
    """{path: text or None} that puts `iface` in br0: the bridge, the card as
    its port, br0 on DHCP, and a Network page file for the card moved to br0
    (None removes a path). An address the stick sets for its wired cards
    (`stick_text`) is br0's instead of DHCP: the card, a port now,
    answers on no address, and a server set to one was lost to the network.
    Pure, for the tests."""
    fixed = static_of(stick_text)
    out: dict = {
        netdev_path(): "[NetDev]\nName=br0\nKind=bridge\n# The card's own MAC, so its DHCP reservation answers.\n"
                       f"MACAddress={mac or 'none'}\n\n[Bridge]\nSTP=no\n",
        port_path(iface): f"[Match]\nName={iface}\n\n[Network]\nBridge={BRIDGE}\n",
        bridge_path(): ("[Match]\nName=br0\n\n[Network]\n# The address the stick sets, which the card had.\n" + fixed) if fixed else
                       "[Match]\nName=br0\n\n[Network]\nDHCP=yes\n\n[DHCPv4]\n# By the MAC, as a router's reservation is.\nClientIdentifier=mac\n",
    }
    for p in earlier_port_paths(iface):
        out[p] = None
    if page_text:
        out[page_path(BRIDGE)] = re.sub(r"(?m)^Name=.*$", f"Name={BRIDGE}", page_text)
        out[page_path(iface)] = None
    return out


def _snapshot(paths):
    got = {}
    for p in paths:
        try:
            with open(p, encoding="utf-8") as f:
                got[p] = f.read()
        except OSError:
            got[p] = None
    return got


def _write(files):
    for p, text in files.items():
        if text is None:
            with contextlib.suppress(OSError):
                os.remove(p)
            continue
        write_atomic(p, text, mode=0o644, makedirs=True)


def _reload(iface):
    _run([NETWORKCTL_BIN, "reload"], timeout=30)
    _run([NETWORKCTL_BIN, "reconfigure", iface], timeout=30)
    _run([NETWORKCTL_BIN, "reconfigure", BRIDGE], timeout=30)


def _route_iface():
    for line in (_run(["ip", "route", "show", "default"]) or "").splitlines():
        m = re.search(r"\bdev (\S+)", line)
        if m:
            return m.group(1)
    return ""


def _has_v4(iface):
    return "inet " in (_run(["ip", "-4", "addr", "show", "dev", iface]) or "")


def pending_path():
    """Where a change that waits on its confirmation is written down: the
    card, and each file as it was before."""
    return _env("AERIE_LAN_BRIDGE_PENDING", os.path.join(names.VAR, "lan-bridge.pending"))


def _up(confirm_s):
    """Whether br0 holds an address and the default route within `confirm_s`."""
    deadline = time.time() + confirm_s
    while True:
        if _route_iface() == BRIDGE and _has_v4(BRIDGE):
            return True
        if time.time() >= deadline:
            return False
        time.sleep(2)


def _forget():
    with contextlib.suppress(OSError):
        os.remove(pending_path())


def settle(confirm_s=CONFIRM_S):
    """A change an agent wrote and did not live to confirm or put back,
    settled by this one: kept where br0 holds an address and the default
    route within `confirm_s`, put back where it does not. "" for nothing
    left or a change that held, else why it was put back. Only networkd's
    own files in this module's folder are ever written from the record."""
    if not os.path.lexists(pending_path()):
        return ""
    rec = read_json(pending_path(), {})
    iface = str(rec.get("iface") or "")
    before = rec.get("before") if isinstance(rec.get("before"), dict) else {}
    whole = bool(before) and bool(re.fullmatch(r"[A-Za-z0-9_.-]{1,15}", iface)) and all(
        os.path.dirname(p) == NETWORKD_DIR and p.endswith((".network", ".netdev")) and (t is None or isinstance(t, str))
        for p, t in before.items())
    why = ""
    if whole and _up(confirm_s):
        log(f"LAN bridge: {BRIDGE} is up on {iface}; the change an agent that stopped midway left is kept")
        move_domains(iface)
    elif whole:
        _write(before)
        _reload(iface)
        log(f"LAN bridge: an agent stopped before {BRIDGE} was seen to hold an address, and it holds none; put back as it was, {iface} on its own")
        why = f"{BRIDGE} had no address after an agent stopped midway, so the change was put back"
    _forget()
    return why


def _booted_recently(limit=900):
    try:
        with open("/proc/uptime", encoding="utf-8") as f:
            return float(f.read().split()[0]) < limit
    except (OSError, ValueError, IndexError):
        return False


def wanted(iface, os_image, booted, sys_net=None):
    """Why not to bridge now, or "" to go ahead."""
    if _env("AERIE_NO_LAN_BRIDGE", ""):
        return "switched off for this agent"
    if not os_image:
        return "not an AerieOS machine"
    if is_bridge(iface, sys_net):
        return "already bridged"
    if not booted:
        return "applied at the next boot, not under a running machine"
    if not wired(iface, sys_net):
        return f"{iface or 'no interface'} is not a wired card a bridge can take"
    return ""


def ensure(os_image, confirm_s=CONFIRM_S):
    """Bridge the LAN card, once, at a boot: (done, why). Reverted when br0 has
    no address and route within `confirm_s`, by this agent or, where it
    stops inside that time, by the next one."""
    left = settle(confirm_s)
    if left:
        return False, left
    iface = _route_iface()
    why = wanted(iface, os_image, _booted_recently())
    if why:
        return False, why
    pg = _snapshot([page_path(iface)])[page_path(iface)]
    files = plan(iface, pg, mac_of(iface), _snapshot([stick_path()])[stick_path()])
    before = _snapshot(list(files))
    write_json(pending_path(), {"iface": iface, "before": before}, mode=0o600, makedirs=True)
    _write(files)
    log(f"LAN bridge: {iface} goes into {BRIDGE}, which takes its MAC and its address")
    _reload(iface)
    if _up(confirm_s):
        _forget()
        log(f"LAN bridge: {BRIDGE} is up on {iface} with the host's address; VMs on it reach the host and the LAN")
        moved = move_domains(iface)
        if moved:
            log(f"LAN bridge: {', '.join(moved)} moved from macvtap on {iface} to {BRIDGE}, from their next start")
        return True, ""
    _write(before)
    _reload(iface)
    _forget()
    log(f"LAN bridge: {BRIDGE} had no address within {confirm_s}s; put back as it was, {iface} on its own")
    return False, f"{BRIDGE} had no address within {confirm_s}s, so the change was put back"


def nic_xml(lan, mac_el="", model="virtio"):
    """A VM's interface on the LAN: a port on the bridge where `lan` is one,
    macvtap on the card otherwise (a host with no bridge)."""
    from xml.sax.saxutils import quoteattr  # nosemgrep: python.lang.security.use-defused-xml.use-defused-xml (escaping only)
    if is_bridge(lan):
        return f"<interface type='bridge'>{mac_el}<source bridge={quoteattr(lan)}/><model type={quoteattr(model)}/></interface>"
    return f"<interface type='direct'>{mac_el}<source dev={quoteattr(lan)} mode='bridge'/><model type={quoteattr(model)}/></interface>"


def to_bridge(xml, iface, bridge=BRIDGE):
    """A domain's XML with each macvtap interface on `iface` made a port on
    `bridge`: (xml, changed)."""
    dom = ET.fromstring(xml)
    changed = False
    for nic in dom.findall("devices/interface"):
        src = nic.find("source")
        if nic.get("type") == "direct" and src is not None and src.get("dev") == iface:
            nic.set("type", "bridge")
            src.attrib.clear()
            src.set("bridge", bridge)
            changed = True
    return (ET.tostring(dom, encoding="unicode") if changed else xml), changed


def move_domains(iface):
    """Every domain here on macvtap over `iface` defined again on br0; the
    names moved. A running one takes it at its next start."""
    if not _have("virsh"):
        return []
    moved = []
    for name in (_run(["virsh", "-c", "qemu:///system", "list", "--all", "--name"], timeout=20) or "").split():
        xml = _run(["virsh", "-c", "qemu:///system", "dumpxml", "--inactive", "--security-info", name], timeout=20) or ""
        if not xml:
            continue
        try:
            new, changed = to_bridge(xml, iface)
        except ET.ParseError:
            continue
        if not changed:
            continue
        r = subprocess.run(["virsh", "-c", "qemu:///system", "define", "/dev/stdin"], input=new, text=True,
                           capture_output=True, timeout=30, check=False)
        if r.returncode == 0:
            moved.append(name)
        else:
            log(f"LAN bridge: {name} could not be defined on {BRIDGE}: {(r.stderr or r.stdout).strip()[:200]}")
    return moved


FORWARD_RULE = ["-i", BRIDGE, "-o", BRIDGE, "-j", "ACCEPT"]


def keep_forward():
    """The one DOCKER-USER rule that lets frames bridged on br0 past Docker's
    forwarding: "" kept or nothing to do, else what iptables said."""
    if not is_bridge(BRIDGE) or not _have(IPTABLES_BIN):
        return ""
    ipt = [IPTABLES_BIN, "-w", "5"]
    if subprocess.run(ipt + ["-S", "DOCKER-USER"], capture_output=True, timeout=15, check=False).returncode:
        return ""
    if subprocess.run(ipt + ["-C", "DOCKER-USER", *FORWARD_RULE], capture_output=True, timeout=15, check=False).returncode == 0:
        return ""
    r = subprocess.run(ipt + ["-I", "DOCKER-USER", "1", *FORWARD_RULE], capture_output=True, text=True, timeout=15, check=False)
    return "" if r.returncode == 0 else ((r.stderr or r.stdout).strip()[:200] or "iptables refused the rule")
