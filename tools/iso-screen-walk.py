#!/usr/bin/env python3
"""The ISO installed from the machine's own screen, in a VM, as a person does
it: the medium's Install entry booted with a screen, a keyboard and a blank
disk, the page that asks for the disk photographed, the loss ticked and
Install pressed with the keyboard, the installed page photographed, Restart
pressed, and the VM gone. What it proves is the whole path a monitor shows:
the screen came up by itself, the page on it was the installer's, and the
keys reached it. The image workflow runs it and then boots the disk it made.

    tools/iso-screen-walk.py ISO DISK.raw OUTDIR [--port N] [--kvm]

Leaves in OUTDIR: screen-1-asks-N.png before each press, screen-2-installed.png
(the VM's screen, as QEMU's own monitor dumps it) and serial.log, and prints
the pictures that matter small, as base64 between marker lines, so a run's
log carries what the screen showed where its artifacts cannot be fetched.
"""
import base64
import json
import os
import socket
import struct
import subprocess
import sys
import time
import urllib.request
import zlib

# The page's ground is the Default scheme's dark half (the sign-in card's
# own --bg, #0f192e, under a grid and two glows): a dark blue over most of
# the screen once the page is on it, which nothing a text console draws is.
def ground(r, g, b):
    return r < 80 and g < 100 and 30 <= b < 130 and b > r + 8


class Qmp:
    """QEMU's monitor, as far as the walk speaks to it."""

    def __init__(self, path):
        for _ in range(100):
            try:
                self.s = socket.socket(socket.AF_UNIX)
                self.s.connect(path)
                break
            except OSError:
                time.sleep(0.2)
        else:
            raise SystemExit(f"QEMU's monitor did not open at {path}")
        self.f = self.s.makefile("rw")
        self.f.readline()
        self.ask("qmp_capabilities")

    def ask(self, cmd, **args):
        self.f.write(json.dumps({"execute": cmd, **({"arguments": args} if args else {})}) + "\n")
        self.f.flush()
        while True:
            line = self.f.readline()
            if not line:
                raise OSError("QEMU's monitor closed")
            got = json.loads(line)
            if "return" in got or "error" in got:
                return got

    def key(self, name):
        self.ask("send-key", keys=[{"type": "qcode", "data": name}])
        time.sleep(0.6)

    def shot(self, path):
        self.ask("screendump", filename=path)
        for _ in range(50):
            if os.path.exists(path) and os.path.getsize(path) > 16:
                return True
            time.sleep(0.1)
        return False


def ppm(path):
    """A P6 picture as (width, height, rows of RGB bytes)."""
    with open(path, "rb") as f:
        data = f.read()
    parts, at = [], 0
    while len(parts) < 4:
        while data[at:at + 1].isspace():
            at += 1
        if data[at:at + 1] == b"#":
            at = data.index(b"\n", at) + 1
            continue
        end = at
        while not data[end:end + 1].isspace():
            end += 1
        parts.append(data[at:end])
        at = end
    w, h = int(parts[1]), int(parts[2])
    body = data[at + 1:]
    return w, h, [body[y * w * 3:(y + 1) * w * 3] for y in range(h)]


def png(path, w, h, rows, every=1):
    """The picture as a PNG, each `every`th pixel of each `every`th row."""
    rows = [bytes(b for x in range(0, w, every) for b in r[x * 3:x * 3 + 3]) for r in rows[::every]]
    w2, h2 = (w + every - 1) // every, len(rows)
    raw = b"".join(b"\0" + r for r in rows)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w2, h2, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def ground_share(w, h, rows):
    """How much of the picture is the page's ground, sampled."""
    hit = n = 0
    for y in range(0, h, 8):
        r = rows[y]
        for x in range(0, w, 8):
            n += 1
            hit += ground(r[x * 3], r[x * 3 + 1], r[x * 3 + 2])
    return hit / max(n, 1)


def page(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as r:
            return r.read().decode("utf-8", "replace")
    except OSError:
        return ""


def keep(q, out, name, say=True):
    """The screen now, kept as a PNG and, unless `say` is off, said small
    in the log."""
    raw = os.path.join(out, name + ".ppm")
    if os.path.exists(raw):
        os.remove(raw)
    if not q.shot(raw):
        print(f"no picture of the screen for {name}")
        return 0.0
    w, h, rows = ppm(raw)
    png(os.path.join(out, name + ".png"), w, h, rows)
    share = ground_share(w, h, rows)
    os.remove(raw)
    if say:
        # Small enough that a few of them fit a log's last lines: every
        # other pixel, each color to sixteen steps, which the page's flat
        # ground and its words survive.
        small = os.path.join(out, name + ".small.png")
        png(small, w, h, [bytes(b & 0xF0 for b in r) for r in rows], every=2)
        with open(small, "rb") as f:
            b = base64.b64encode(f.read()).decode()
        print(f"-----BEGIN SCREEN {name}-----")
        for i in range(0, len(b), 76):
            print(b[i:i + 76])
        print(f"-----END SCREEN {name}-----")
        os.remove(small)
    print(f"{name}: {w}x{h}, {share:.0%} of it the page's ground")
    return share


def main(argv):
    port, kvm = 7681, "--kvm" in argv
    argv = [a for a in argv if a != "--kvm"]
    if "--port" in argv:
        i = argv.index("--port")
        port = int(argv[i + 1])
        del argv[i:i + 2]
    if len(argv) != 3:
        print(__doc__)
        return 64
    iso, disk, out = argv
    os.makedirs(out, exist_ok=True)
    serial, mon = os.path.join(out, "serial.log"), os.path.join(out, "qmp.sock")
    # The medium's own kernel and initrd with its Install entry's line, and
    # the console on the serial line as well, so what the boot says is kept.
    mnt = os.path.join(out, "isomnt")
    os.makedirs(mnt, exist_ok=True)
    subprocess.run(["sudo", "mount", "-o", "loop,ro", iso, mnt], check=True)
    try:
        for f in ("vmlinuz", "initrd"):
            subprocess.run(["cp", os.path.join(mnt, "live", f), os.path.join(out, "walk-" + f)], check=True)
    finally:
        subprocess.run(["sudo", "umount", mnt], check=False)
    vm = subprocess.Popen(
        ["qemu-system-x86_64", *(["-enable-kvm", "-cpu", "host"] if kvm else []), "-m", "6144", "-smp", "2", "-machine", "q35",
         "-drive", f"file={disk},format=raw,if=virtio", "-drive", f"file={iso},format=raw,media=cdrom,readonly=on",
         "-kernel", os.path.join(out, "walk-vmlinuz"), "-initrd", os.path.join(out, "walk-initrd"),
         "-append", "boot=live components aerie_install=1 console=tty0 console=ttyS0,115200",
         "-netdev", f"user,id=n0,hostfwd=tcp:127.0.0.1:{port}-:7680", "-device", "virtio-net-pci,netdev=n0",
         "-device", "virtio-vga", "-display", "none", "-serial", f"file:{serial}", "-qmp", f"unix:{mon},server=on,wait=off", "-no-reboot"])

    def fail(why):
        print(f"FAILED: {why}")
        try:
            with open(serial, "rb") as f:
                said = [ln for ln in f.read().decode("utf-8", "replace").replace("\r", "").splitlines() if ln.strip()]
            # What the screen's own unit said, wherever in the boot it said
            # it, then the console's last lines.
            print("\n".join([ln[:300] for ln in said if any(w in ln for w in ("kiosk", "cage", "cog", "wlr", "libseat", "EGL", "WebKit"))][-120:]))
            print("----- the console's last lines -----")
            print("\n".join(ln[:300] for ln in said[-60:]))
        except OSError:
            pass
        vm.kill()
        return 1

    q = Qmp(mon)
    # The page first: from here it is the card a browser elsewhere gets,
    # which says the install is at the machine's own screen.
    t0 = time.time()
    while "at its own screen" not in page(port):
        if vm.poll() is not None or time.time() - t0 > 1500:
            return fail("the installer's page did not answer from the medium")
        time.sleep(5)
    print(f"the installer's page answered after {time.time() - t0:.0f} s, and gave a browser elsewhere nothing to press")
    if "<button" in page(port) or "<input" in page(port):
        return fail("the page offered the install to a browser that is not the machine's own screen")
    # ...then the screen: the page's ground over most of it, the disk asked for.
    t1 = time.time()
    while keep(q, out, "screen-0-boot", say=False) < 0.4:
        if vm.poll() is not None or time.time() - t1 > 600:
            keep(q, out, "screen-0-dark")
            return fail("the machine's own screen did not show the page")
        time.sleep(15)
    # The node's disks reach the page a little after the page itself, and
    # the box that says what is lost has the keys once they are listed (one
    # disk, picked already): Space ticks it, Tab goes to Install, Enter
    # presses it. Pressed again every while until the page says a disk is
    # being laid out, since keys sent before the disks were listed went to
    # a page with nothing to press.
    t2, pressed = time.time(), 0
    while "is installed" not in (now := page(port)):
        if "did not finish" in now:
            keep(q, out, "screen-2-failed")
            return fail("the install the screen asked for did not finish")
        if vm.poll() is not None or time.time() - t2 > 2400:
            keep(q, out, "screen-2-stuck")
            return fail("the keys did not start an install, or it did not end")
        if "being laid out now" not in now and time.time() - t2 > 40 + pressed * 45 and pressed < 12:
            keep(q, out, f"screen-1-asks-{pressed + 1}", say=pressed in (0, 3))
            q.key("spc")
            q.key("tab")
            q.key("ret")
            pressed += 1
        time.sleep(10)
    time.sleep(6)
    keep(q, out, "screen-2-installed")
    print(f"AerieOS was installed from the screen in {time.time() - t2:.0f} s")
    # Restart has the keys on that page: Enter presses it, and the VM, told
    # not to restart, ends.
    q.key("ret")
    try:
        vm.wait(timeout=240)
    except subprocess.TimeoutExpired:
        keep(q, out, "screen-3-no-restart")
        return fail("Restart was pressed and the machine did not restart")
    print("the machine restarted when Restart was pressed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
