"""Other disks and shares on the controller's own machine:
the hello hands the record (a USB or eSATA disk by its by-id link, an SMB
share, an NFS export, each with a name and whether it is on), and this
mounts each at /mnt/other/NAME when it is on and its source is here, and
unmounts what is off or gone from the record, every hello; a disk turned
off is unmounted so it is safe to pull. An SMB share's password goes in a
root-only credentials file and nowhere else. The census says what is
mounted, present and how full.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time

from .base import env_or, log, log_once, statvfs_within
from .stores import save_state
from .names import ETC

ROOT = "/mnt/other"
CREDS = ETC + "/creds"
NAME_RE = re.compile(r"[a-z][a-z0-9-]{0,30}")


def _mounted(path):
    return os.path.ismount(path)


def _df(path):
    try:
        st = statvfs_within(path)     # a share gone away does not hold the census
        return st.f_frsize * st.f_blocks // 1048576, st.f_frsize * (st.f_blocks - st.f_bavail) // 1048576
    except OSError:
        return 0, 0


def _cifs_helper():
    """The program mount hands an SMB share to, or "" where the machine
    has none (AERIE_MOUNT_CIFS names one for a test)."""
    return env_or("AERIE_MOUNT_CIFS", "") or shutil.which("mount.cifs") \
        or next((p for p in ("/sbin/mount.cifs", "/usr/sbin/mount.cifs") if os.path.exists(p)), "")


def disk_dev(source):
    """The device for a disk's by-id link: its first partition's link
    where one exists (a disk with a table), else the disk's own."""
    root = env_or("AERIE_BY_ID", "/dev/disk/by-id")
    # One link's name in that folder, never a path out of it: ../../sda1
    # mounted any device.
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:+@-]{0,200}", source or ""):
        return ""
    for cand in (f"{root}/{source}-part1", f"{root}/{source}"):
        if os.path.exists(cand):
            return cand
    return ""


def extmounts_now(state):
    """[{id, name, kind, mounted, present, size_mb, used_mb, error}] for the
    census, from the record the hello left in node.json."""
    out = []
    for m in state.get("ext_mounts") or []:
        if not isinstance(m, dict) or not NAME_RE.fullmatch(str(m.get("name") or "")):
            continue
        path = f"{env_or('AERIE_OTHER_ROOT', ROOT)}/{m['name']}"
        mounted = _mounted(path)
        present = bool(disk_dev(str(m.get("source") or ""))) if m.get("kind") == "disk" else True
        size, used = _df(path) if mounted else (0, 0)
        out.append({"id": str(m.get("id") or "")[:16], "name": m["name"], "kind": str(m.get("kind") or "")[:4], "mounted": mounted, "present": present,
                    "size_mb": size, "used_mb": used, "error": str((state.get("ext_errors") or {}).get(m.get("id"), ""))[:200]})
    return out


# How often the pass looks, on its own thread: once a minute, as it
# always said, rather than at every turn of the agent's loop.
EVERY_S = 60
# One pass at a time: the thread's and a change of the record's (forced).
_PASS = threading.Lock()


class ExtMountsMixin:
    """Agent's other mounts: one of the parts class Agent (agent.py) is made of."""

    def ext_mounts_want(self, rows):
        """The record as the hello hands it, reconciled: each on and here
        mounted, each off or gone unmounted; once per change of the record
        and once a minute for a disk that arrives or leaves (ext_mounts_pass)."""
        want = [r for r in rows if isinstance(r, dict) and NAME_RE.fullmatch(str(r.get("name") or "")) and r.get("kind") in ("disk", "smb", "nfs")]
        sig = hashlib.sha256(json.dumps(want, sort_keys=True).encode()).hexdigest()
        changed = sig != self.state.get("ext_mounts_sig")
        if changed:
            self.state["ext_mounts"] = [{k: r.get(k) for k in ("id", "kind", "name", "source", "host", "path", "user", "ro", "on")} for r in want]
            self.state["ext_mounts_sig"] = sig
            save_state(self.state)
        # Root's alone from here: an agent that is not root (a node whose
        # agent is the jobs account) keeps the record and mounts nothing,
        # and never raises inside the hello.
        if os.geteuid() != 0:
            return
        if changed:
            try:
                self._ext_creds(want)
            except OSError as e:
                log(f"other mounts: could not write the credentials: {e}")
        self.ext_mounts_pass(force=changed)

    def _ext_creds(self, want):
        """An SMB share's credentials file, root's alone; the files of shares
        gone removed."""
        root = env_or("AERIE_CREDS", CREDS)
        os.makedirs(root, mode=0o700, exist_ok=True)
        keep = set()
        for r in want:
            if r.get("kind") != "smb":
                continue
            path = os.path.join(root, r["name"])
            keep.add(r["name"])
            # One line each: a newline in either added keys of its own.
            user, pw = str(r.get("user") or "guest"), str(r.get("password") or "")
            if any(c in user + pw for c in "\r\n"):
                continue
            text = f"username={user}\npassword={pw}\n"
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
        for f in os.listdir(root):
            if f not in keep:
                try:
                    os.unlink(os.path.join(root, f))
                except OSError:
                    pass

    def ext_mounts_start(self):
        """The pass once a minute on a thread of its own. On the
        agent's loop, a share that stopped answering held every turn for
        minutes (mount.nfs retrying, a stat of the dead mount), and the work
        poll, the jobs, the cancels and the keys waited behind it."""
        if getattr(self, "_ext_thread", None) is not None:
            return

        def run():
            while True:
                try:
                    self.ext_mounts_pass()
                except Exception as e:                       # noqa: BLE001 (logged, tried again in a minute)
                    log_once("ext-mounts", f"other mounts: {type(e).__name__}: {e}")
                time.sleep(EVERY_S)
        self._ext_thread = threading.Thread(target=run, name="extmounts", daemon=True)
        self._ext_thread.start()

    def ext_mounts_pass(self, force=False):
        """Once a minute: a disk that arrived mounted, one that left said
        gone; with `force`, every mount brought to the record."""
        with _PASS:
            return self._ext_mounts_pass(force)

    def _ext_mounts_pass(self, force=False):
        if os.geteuid() != 0:
            return
        rows = self.state.get("ext_mounts") or []
        root = env_or("AERIE_OTHER_ROOT", ROOT)
        errors = dict(self.state.get("ext_errors") or {})
        wanted_names = set()
        for m in rows:
            name, path = m.get("name"), f"{root}/{m.get('name')}"
            wanted_names.add(name)
            if not m.get("on"):
                if _mounted(path):
                    self._ext_umount(path, m, errors)
                continue
            if _mounted(path):
                continue
            argv = self._ext_argv(m, path)
            if not argv:
                continue
            # An SMB share is mounted by a helper the machine may lack, and
            # mount's own words for that name neither the share nor the cure.
            if m.get("kind") == "smb" and not _cifs_helper():
                why = "this machine cannot mount an SMB share yet: Shares, on its Features section, brings what mounts one"
                if errors.get(m.get("id")) != why:
                    log(f"other mounts: {name} did not mount: {why}")
                errors[m.get("id")] = why
                continue
            os.makedirs(path, exist_ok=True)
            try:
                p = subprocess.run(argv, capture_output=True, text=True, timeout=120, check=False)
            except subprocess.TimeoutExpired:
                p = None
            if p is not None and p.returncode == 0:
                errors.pop(m.get("id"), None)
                log(f"other mounts: {name} mounted ({m.get('kind')})")
            else:
                why = ("did not answer in two minutes" if p is None
                       else (p.stderr or p.stdout or f"exit {p.returncode}").strip()[:200])
                if errors.get(m.get("id")) != why:
                    log(f"other mounts: {name} did not mount: {why}")
                errors[m.get("id")] = why
        # What the record no longer names, unmounted and its folder gone.
        try:
            for name in os.listdir(root):
                if name not in wanted_names and NAME_RE.fullmatch(name):
                    path = f"{root}/{name}"
                    if _mounted(path):
                        self._ext_umount(path, {"name": name, "id": ""}, errors)
                    if not _mounted(path):
                        with __import__("contextlib").suppress(OSError):
                            os.rmdir(path)
        except OSError:
            pass
        if errors != (self.state.get("ext_errors") or {}):
            self.state["ext_errors"] = errors
            save_state(self.state)

    def _ext_argv(self, m, path):
        kind = m.get("kind")
        if kind == "disk":
            dev = disk_dev(str(m.get("source") or ""))
            # A disk somebody brings is mounted without its own set-uid
            # programs or device files counting for anything here.
            return [shutil.which("mount") or "mount", "-o", "nosuid,nodev" + (",ro" if m.get("ro") else ""), dev, path] if dev else None
        if kind == "smb":
            creds = os.path.join(env_or("AERIE_CREDS", CREDS), m["name"])
            # Its group is the controller's account where the machine has
            # one: a share shows every file as the mount's owner, and root's
            # alone left the controller, which writes its backup copies as
            # its own account, refused on the one place that is off this
            # machine.
            from .pools import controller_account
            gid = (controller_account() or (0, 0))[1]
            opts = f"credentials={creds},uid=0,gid={gid},file_mode=0664,dir_mode=0775,vers=3.0,soft,nosuid,nodev" + (",ro" if m.get("ro") else "")
            return [shutil.which("mount") or "mount", "-t", "cifs", f"//{m.get('host')}/{m.get('path')}", path, "-o", opts]
        if kind == "nfs":
            # retry=0: one try a pass, not mount.nfs's two minutes of its own
            # in the foreground; the pass is the retry.
            opts = "nfsvers=4,soft,timeo=100,retry=0,nosuid,nodev" + (",ro" if m.get("ro") else "")
            return [shutil.which("mount") or "mount", "-t", "nfs", f"{m.get('host')}:{m.get('path')}", path, "-o", opts]
        return None

    def _ext_umount(self, path, m, errors):
        try:
            p = subprocess.run([shutil.which("umount") or "umount", path], capture_output=True, text=True, timeout=120, check=False)
        except subprocess.TimeoutExpired:
            p = None
        if p is None or p.returncode != 0:
            # Busy, or a share that stopped answering: lazily, so the
            # record's word holds and the files close by themselves.
            try:
                subprocess.run([shutil.which("umount") or "umount", "-l", path], capture_output=True, timeout=60, check=False)
            except subprocess.TimeoutExpired:
                log_once(f"ext-umount-{m.get('name')}", f"other mounts: {m.get('name')} would not let go in a minute")
        errors.pop(m.get("id"), None)
        log(f"other mounts: {m.get('name')} unmounted")
