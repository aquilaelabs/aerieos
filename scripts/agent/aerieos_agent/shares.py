"""SMB and NFS shares on the controller's own machine: each
share as AerieOS's own two files say it (/etc/samba/smb.conf.d/
SLUG.conf, included by smb.conf; /etc/exports.d/SLUG.exports, under the slug the machine has them by),
read whole for the census and written whole by the storage-share job, which
checks the name, the path (a folder under /mnt or /srv that is there) and
the users and clients named before Samba and NFS are told to read again.
Who may reach a share is a Unix user the machine has (an account's own,
or one named) or everybody as a guest. The SMB passwords the accounts
set on Profile come with the hello as Samba keeps them (the
NT hash per Unix user) and are imported into Samba's own database here,
the users made where they are missing and the ones gone removed; a share
may be a Mac's Time Machine target.
"""
import contextlib
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import time

from . import names
from .base import env_or, log, run_out, write_atomic, write_json
from .accounts import accounts_moved
from .stores import save_state
from .names import ETC

SMB_FILE = names.found("/etc/samba/smb.conf.d", "{slug}.conf")
# The shares nothing serves: a folder that is a share, kept here since neither
# Samba's file nor NFS's says it.
INTERNAL_FILE = ETC + "/shares-internal.json"
SMB_MAIN = "/etc/samba/smb.conf"
SMB_MAP = "/etc/samba/aerieos-users.map"
NFS_FILE = names.found("/etc/exports.d", "{slug}.exports")
# The accounts' SMB passwords as handed over, written for pdbedit to import
# (smbpasswd's line format) and removed once read.
SMB_USERS_FILE = os.path.join(names.found("/run", "{slug}"), "smbusers")
# A share's name and its folder's path may hold single spaces between words
# (TV Shows, as another NAS names one), never a leading, trailing or doubled
# one, nor a character Samba's or NFS's file would read as its own.
NAME_RE = re.compile(r"(?=.{1,63}$)[A-Za-z0-9][A-Za-z0-9_.-]*(?: [A-Za-z0-9_.-]+)*")
# Samba's own sections, which a share of that name would reopen: [global]'s
# path, guest ok and force user would be every share's after it.
SAMBA_OWN = {"global", "homes", "printers"}


def name_ok(name):
    return bool(NAME_RE.fullmatch(name)) and name.lower() not in SAMBA_OWN
PATH_RE = re.compile(r"(?:/[A-Za-z0-9._+@-]+(?: [A-Za-z0-9._+@-]+)*)+/?")
USER_RE = re.compile(r"[a-z_][a-z0-9_-]{0,31}")
CLIENT_RE = re.compile(r"[A-Za-z0-9*][A-Za-z0-9*./:_-]{0,80}")
ROOTS = ("/mnt/", "/srv/")


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def shares_now():
    """[{name, path, smb: {on, guest, ro, users}, nfs: {on, ro, clients}}]
    from AerieOS's own two files; [] where neither is here."""
    smb, nfs = {}, {}
    cur = None
    for line in _read(env_or("AERIE_SMB_FILE", SMB_FILE)).splitlines():
        line = line.strip()
        m = re.fullmatch(r"\[([^\]]+)\]", line)
        if m:
            cur = m.group(1).strip()
            smb[cur] = {"path": "", "guest": False, "ro": False, "tm": False, "users": [], "readers": [], "writers": []}
            continue
        if cur and "=" in line and not line.startswith((";", "#")):
            k, _, v = line.partition("=")
            k, v = k.strip().lower(), v.strip()
            if k == "path":
                smb[cur]["path"] = v[:200]
            elif k == "guest ok":
                smb[cur]["guest"] = v.lower() == "yes"
            elif k == "read only":
                smb[cur]["ro"] = v.lower() == "yes"
            elif k == "valid users":
                smb[cur]["users"] = [u for u in v.split() if USER_RE.fullmatch(u)][:64]
            elif k == "read list":
                smb[cur]["readers"] = [u for u in v.split() if USER_RE.fullmatch(u)][:64]
            elif k == "write list":
                smb[cur]["writers"] = [u for u in v.split() if USER_RE.fullmatch(u)][:64]
            elif k == "fruit:time machine":
                smb[cur]["tm"] = v.lower() == "yes"
    for line in _read(env_or("AERIE_NFS_FILE", NFS_FILE)).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith('"'):
            path, _, rest = line[1:].partition('"')
            parts = [path, *rest.split()]
        else:
            parts = line.split()
            path = parts[0]
        clients = []
        ro = False
        for c in parts[1:]:
            host, _, opts = c.partition("(")
            if CLIENT_RE.fullmatch(host):
                clients.append(host)
                ro = ro or "ro" in opts.rstrip(")").split(",")
        nfs[path] = {"ro": ro, "clients": clients[:64]}
    names = list(smb)
    out = []
    for name in names:
        s = smb[name]
        n = nfs.get(s["path"]) or {}
        # Private: valid users are everybody named, the read list those who only
        # read. Secure: a guest may read, and the write list names who writes.
        users = s["writers"] if s["guest"] else [u for u in s["users"] if u not in s["readers"]]
        out.append({"name": name, "path": s["path"], "smb": {"on": True, "guest": s["guest"], "ro": s["ro"] and not (s["guest"] and users), "tm": s["tm"], "users": users,
                                                             "readers": [] if s["guest"] else s["readers"]},
                    "nfs": {"on": bool(n), "ro": bool(n.get("ro")), "clients": n.get("clients") or []}})
    for path, n in nfs.items():
        if not any(o["path"] == path for o in out):
            out.append({"name": os.path.basename(path.rstrip("/")) or path, "path": path, "smb": {"on": False, "guest": False, "ro": False, "tm": False, "users": []},
                        "nfs": {"on": True, "ro": n["ro"], "clients": n["clients"]}})
    # The shares that are folders and nothing more.
    try:
        kept = json.loads(_read(env_or("AERIE_SHARES_INTERNAL", INTERNAL_FILE)) or "[]")
    except ValueError:
        kept = []
    for k in kept if isinstance(kept, list) else []:
        if isinstance(k, dict) and k.get("name") and k.get("path") and not any(o["name"] == k["name"] or o["path"] == k["path"] for o in out):
            out.append({"name": str(k["name"])[:63], "path": str(k["path"])[:200],
                        "smb": {"on": False, "guest": False, "ro": False, "tm": False, "users": [], "readers": []},
                        "nfs": {"on": False, "ro": False, "clients": []}})
    return out[:64]


# Where Samba's VFS modules are on the systems a node runs: Debian's and
# Ubuntu's by architecture, the RPM families' lib64, and a plain build's.
VFS_DIRS = ("/usr/lib/*/samba/vfs", "/usr/lib64/samba/vfs", "/usr/lib/samba/vfs")


def _vfs_have(want):
    """The modules of `want` this machine's Samba can load, in that order:
    Debian and Ubuntu ship them apart from samba (samba-vfs-modules)."""
    pats = [env_or("AERIE_SAMBA_VFS", "")] if env_or("AERIE_SAMBA_VFS", "") else VFS_DIRS
    dirs = [d for p in pats for d in glob.glob(p)]
    return [m for m in want if any(os.path.exists(os.path.join(d, m + ".so")) for d in dirs)]


def _nobodys(path):
    """Whether a share's folder belongs to the nobody account."""
    try:
        import pwd
        return os.stat(path).st_uid == pwd.getpwnam("nobody").pw_uid
    except (OSError, KeyError):
        return False


def _nobody_ids():
    """The nobody account's user and group ids, which an NFS client is mapped to."""
    try:
        import pwd
        n = pwd.getpwnam("nobody")
        return n.pw_uid, n.pw_gid
    except KeyError:
        return 65534, 65534


def _make_folder(path):
    """A share's missing folder made where it is on a disk the machine has: one
    level under a mounted pool or array or deeper, never on the root's tmpfs.
    "" when it is there now, or why not. Closed to everybody but Samba's
    account, which everyone named on the share writes as.

    Where the part of the path that is there really is, is under /mnt or
    /srv before anything is made, and each folder still missing is made
    under a descriptor on the one before it with no link followed: a link a
    share's user left on the way takes nothing made, and no change of
    owner, out of there."""
    if os.path.isdir(path):
        return ""
    probe = os.path.dirname(path.rstrip("/"))
    while probe not in ("", "/") and not os.path.exists(probe):
        probe = os.path.dirname(probe)
    real = os.path.realpath(probe)
    if not (real + "/").startswith(ROOTS):
        return f"{path} is a link out of /mnt or /srv"
    at = real
    while at not in ("", "/", "/mnt", "/srv") and not os.path.ismount(at):
        at = os.path.dirname(at)
    if at in ("", "/", "/mnt", "/srv"):
        return f"{path} is not on a disk this machine has mounted"
    fd = -1
    try:
        import pwd
        import grp
        uid, gid = pwd.getpwnam("nobody").pw_uid, grp.getgrnam("nogroup").gr_gid
        fd = os.open(real, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        if os.readlink(f"/proc/self/fd/{fd}") != real:
            raise OSError(f"{real} is not where it was")
        parts = os.path.relpath(path, probe).split("/")
        for n, part in enumerate(parts):
            last = n == len(parts) - 1
            with contextlib.suppress(FileExistsError):
                os.mkdir(part, 0o700 if last else 0o755, dir_fd=fd)
            nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
            os.close(fd)
            fd = nxt
        os.fchown(fd, uid, gid)
        os.fchmod(fd, 0o770)
    except (OSError, KeyError) as e:
        return f"{path} could not be made: {e}"
    finally:
        if fd >= 0:
            os.close(fd)
    return ""


def _samba_hooks(main=None):
    """smb.conf told about the shares file and the names' map, once, in its
    [global] section, where the image's own says nothing of them. The
    file's kept in /etc, so a boot keeps it; False when it could not be written."""
    main = main or env_or("AERIE_SMB_MAIN", SMB_MAIN)
    want = [f"   username map = {env_or('AERIE_SMB_MAP', SMB_MAP)}", f"   include = {env_or('AERIE_SMB_FILE', SMB_FILE)}"]
    try:
        with open(main, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return False
    # Matched by what the line says, however it is indented: the shares
    # feature's install writes the include flush left, and a second one
    # written beside it had Samba read every share twice.
    have = {" ".join(x.split()) for x in text.split("\n")}
    missing = [w for w in want if " ".join(w.split()) not in have]
    # A machine that took the second include before keeps one of them.
    inc = " ".join(want[1].split())
    lines = text.rstrip("\n").split("\n")
    seen = [i for i, x in enumerate(lines) if " ".join(x.split()) == inc]
    if not missing and len(seen) < 2:
        return True
    if len(seen) > 1:
        lines = [x for i, x in enumerate(lines) if i not in seen[1:]]
    # The map is [global]'s, right under its head; the include goes last, since
    # what it brings starts sections of its own.
    if want[0] in missing:
        at = next((i for i, x in enumerate(lines) if x.strip().lower() == "[global]"), None)
        if at is None:
            lines[:0] = ["[global]", want[0]]
        else:
            lines.insert(at + 1, want[0])
    if want[1] in missing:
        lines.append(want[1])
    try:
        write_atomic(main, "\n".join(lines) + "\n", mode=0o644)
    except OSError:
        return False
    return True


def shares_again():
    """The share files written again from the shares they serve, where what
    this agent writes for them differs from what is there (an older agent
    named a VFS module this machine has not got, and Samba refused the share
    to every client): served as they were, by today's agent, with nothing
    for a person to do. True when it wrote."""
    smb_file, nfs_file = env_or("AERIE_SMB_FILE", SMB_FILE), env_or("AERIE_NFS_FILE", NFS_FILE)
    smb_was, nfs_was = _read(smb_file), _read(nfs_file)
    if not smb_was.strip() and not nfs_was.strip():
        return False
    smb_text, nfs_text = render(shares_now())
    if smb_text == smb_was and nfs_text == nfs_was:
        return False
    for f, text in ((smb_file, smb_text), (nfs_file, nfs_text)):
        write_atomic(f, text, mode=0o644)
    return True


def render(shares):
    """The two files from the record: Samba's sections and NFS's lines."""
    smb = ["# Written by AerieOS (the Storage page): every share here is one it makes. Do not edit; the page writes it whole.\n"]
    nfs = ["# Written by AerieOS (the Storage page): do not edit; the page writes it whole.\n"]
    for s in shares:
        if s["smb"]["on"] and name_ok(s["name"]):
            smb.append(f"[{s['name']}]\n    path = {s['path']}\n    browseable = yes\n    read only = {'yes' if s['smb']['ro'] or (s['smb']['guest'] and s['smb']['users']) else 'no'}\n")
            readers = list(s["smb"].get("readers") or [])
            if s["smb"]["guest"]:
                smb.append("    guest ok = yes\n    force user = nobody\n")
                # Secure: everybody reads as a guest, the people named write.
                if s["smb"]["users"]:
                    smb.append(f"    write list = {' '.join(s['smb']['users'])}\n")
            else:
                smb.append(f"    guest ok = no\n    valid users = {' '.join(s['smb']['users'] + readers)}\n")
                if readers:
                    smb.append(f"    read list = {' '.join(readers)}\n")
                # A folder made for the share is nobody's and each person named
                # on it writes as that, so two people see each other's files,
                # as a NAS's share is. A folder that was somebody's
                # before keeps its owners.
                if _nobodys(s["path"]):
                    # Group-write too: without it a file written over the
                    # network cannot be saved over again (found by a real
                    # client: new files worked, overwriting them was denied).
                    smb.append("    force user = nobody\n    force group = nogroup\n    create mask = 0664\n    directory mask = 0775\n")
            # A Mac's Time Machine target: fruit says so to the
            # Finder, catia keeps the names it writes; the Mac finds it by
            # mDNS, which Samba registers itself. Only the modules this
            # machine has are named: Samba refuses to open a share that
            # names one it cannot load, so every share stood unopenable on
            # a machine without them (found from a real client).
            vfs = _vfs_have(("catia", "fruit", "streams_xattr"))
            mac = "fruit" in vfs and "streams_xattr" in vfs
            smb.append((f"    vfs objects = {' '.join(vfs)}\n" if vfs else "")
                       + ("    fruit:metadata = stream\n" if mac else "")
                       + ("    fruit:time machine = yes\n" if mac and s["smb"].get("tm") else "") + "\n")
        if s["nfs"]["on"]:
            opts = "ro" if s["nfs"]["ro"] else "rw"
            # A folder made for the share is nobody's, and every client user
            # works in it as nobody, as each person over SMB does: with root
            # squashed alone, only a client's root could open it (found from
            # a real client: mounted, and Permission denied to its user).
            squash = "root_squash"
            if _nobodys(s["path"]):
                squash = f"all_squash,anonuid={_nobody_ids()[0]},anongid={_nobody_ids()[1]}"
            # A path with a space is quoted, as exportfs reads one.
            nfs.append((f'"{s["path"]}" ' if " " in s["path"] else f"{s['path']} ") + " ".join(f"{c}({opts},sync,no_subtree_check,{squash})" for c in s["nfs"]["clients"]) + "\n")
    return "".join(smb), "".join(nfs)


class SharesMixin:
    """Agent's share jobs: one of the parts class Agent (agent.py) is made of."""

    def shares_again_once(self):
        """shares_again once per start of this agent, Samba and NFS told
        when it wrote; on the machine that serves shares, as its hello says."""
        if getattr(self, "_shares_again_done", False):
            return
        self._shares_again_done = True
        try:
            _samba_hooks()
            if not shares_again():
                return
        except OSError as e:
            log(f"the share files could not be written again: {e}")
            return
        for argv in (["smbcontrol", "all", "reload-config"], ["exportfs", "-ra"]):
            if shutil.which(argv[0]):
                subprocess.run([shutil.which(argv[0]), *argv[1:]], capture_output=True, check=False, timeout=30)
        log("the share files are written again as this agent writes them, and served")

    def smb_users_want(self, rows):
        """The accounts' SMB passwords as the hello hands them:
        [{user, nt}], applied once per change (its digest kept in node.json):
        each user made where it is missing (a system user, no login shell,
        the bbu group), the set imported into Samba's database whole, and
        every bbu- user Samba knows that is not in the set removed. Root,
        with Samba installed; nothing otherwise."""
        want = sorted(({"user": str(r.get("user") or ""), "nt": str(r.get("nt") or "").upper(), "name": str(r.get("name") or "")} for r in rows if isinstance(r, dict)),
                      key=lambda r: r["user"])
        want = [r for r in want if re.fullmatch(r"bbu-[0-9a-f]{8}", r["user"]) and re.fullmatch(r"[0-9A-F]{32}", r["nt"])]
        # The record's shape in the digest, so a machine that took a set in an
        # older shape takes it again.
        sig = hashlib.sha256(json.dumps(["2", want]).encode()).hexdigest()
        pdbedit = shutil.which("pdbedit")
        if sig == self.state.get("smb_users_sig") or not pdbedit or os.geteuid() != 0:
            return
        group = getattr(self, "_account_group", None)
        if group:
            group()
        import pwd
        for r in want:
            try:
                pwd.getpwnam(r["user"])
            except KeyError:
                p = subprocess.run(["useradd", "-r", "-M", "-U", "-d", "/nonexistent", "-s", "/usr/sbin/nologin", "-G", "bbu", r["user"]],
                                   capture_output=True, text=True, timeout=30, check=False)
                accounts_moved()
                if p.returncode != 0:
                    log(f"shares: could not make {r['user']}: {(p.stderr or '').strip()[:160]}")
        have = set()
        for line in (self._out([pdbedit, "-L"]) or "").splitlines():
            u = line.split(":", 1)[0]
            if re.fullmatch(r"bbu-[0-9a-f]{8}", u):
                have.add(u)
        for u in sorted(have - {r["user"] for r in want}):
            subprocess.run([pdbedit, "-x", "-u", u], capture_output=True, timeout=30, check=False)
        lines = []
        for r in want:
            try:
                uid = pwd.getpwnam(r["user"]).pw_uid
            except KeyError:
                continue
            # X: the password does not expire, and a real time it last changed;
            # LCT-00000000 tells Samba it must change first, which no share
            # client can do.
            lines.append(f"{r['user']}:{uid}:{'X' * 32}:{r['nt']}:[UX         ]:LCT-{int(time.time()):08X}:\n")
        path = env_or("AERIE_SMB_USERS_FILE", SMB_USERS_FILE)
        try:
            os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write("".join(lines))
            if lines:
                p = subprocess.run([pdbedit, "-i", f"smbpasswd:{path}", "-e", "tdbsam"], capture_output=True, text=True, timeout=60, check=False)
                if p.returncode != 0:
                    log(f"shares: pdbedit did not take the passwords: {(p.stderr or p.stdout or '').strip()[:200]}")
                    return
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        # The name a person signs in with, onto the Unix user Samba knows them
        # as.
        try:
            write_atomic(env_or("AERIE_SMB_MAP", SMB_MAP),
                         "".join(f'{r["user"]} = "{r["name"]}"\n' for r in want if re.fullmatch(r"[A-Za-z0-9._@+-]{1,64}", r["name"])),
                         mode=0o644)
        except OSError as e:
            log(f"shares: the names' map did not write: {e}")
        _samba_hooks()
        self.state["smb_users_sig"] = sig
        save_state(self.state)
        log(f"shares: {len(lines)} SMB password(s) in Samba, {len(have - {r['user'] for r in want})} removed")

    def _out(self, argv, timeout=30):
        # A method under this name because the unit tests stand in for it.
        return run_out(argv, timeout=timeout)

    def _make_account_user(self, name):
        """An account's user made as smb_users_want makes one (a system
        user, no home, no login shell, the bbu group); "" or why not."""
        group = getattr(self, "_account_group", None)
        if group:
            group()
        p = subprocess.run(["useradd", "-r", "-M", "-U", "-d", "/nonexistent", "-s", "/usr/sbin/nologin", "-G", "bbu", name],
                           capture_output=True, text=True, timeout=30, check=False)
        accounts_moved()
        if p.returncode != 0:
            why = (p.stderr or "").strip()[:160] or f"useradd exit {p.returncode}"
            log(f"shares: could not make {name}: {why}")
            return why
        return ""

    def _apply_storage_share(self, job, cfg):
        say = job.say
        if os.geteuid() != 0:
            say("refused: shares are written as root, and this agent is not root\n")
            return "failed", 77
        # Many at once (an adopted system's shares): each the
        # same set as one alone, in turn, each said; one refused leaves the
        # others served.
        if cfg.get("share") == "set-many":
            rows = [x for x in (cfg.get("shares") or []) if isinstance(x, dict)][:64]
            bad = []
            for x in rows:
                st, _rc = self._apply_storage_share(job, {**x, "share": "set"})
                if st != "succeeded":
                    bad.append(str(x.get("name") or "?"))
            say(f"{len(rows) - len(bad)} of {len(rows)} shares served" + (f"; not {', '.join(bad)} (above)" if bad else "") + "\n")
            return ("succeeded", 0) if not bad else ("failed", 1)
        action = str(cfg.get("share") or "")
        name = str(cfg.get("name") or "").strip()
        if action not in ("set", "remove"):
            say(f"refused: {action or 'no action'} is not a share action (set, remove)\n")
            return "failed", 64
        if not name_ok(name):
            say(f"refused: {name or 'no name'} is not a share name (letters, digits, dots, hyphens and underscores, 63 at most, "
                "and not global, homes or printers, which are Samba's own)\n")
            return "failed", 64
        have = shares_now()
        rest = [s for s in have if s["name"] != name]
        if action == "set":
            path = str(cfg.get("path") or "").strip()
            smb = cfg.get("smb") if isinstance(cfg.get("smb"), dict) else {}
            nfs = cfg.get("nfs") if isinstance(cfg.get("nfs"), dict) else {}
            if not (path.startswith(ROOTS) and os.path.isabs(path) and ".." not in path.split("/")):
                say(f"refused: {path or 'no path'} is not a folder under /mnt or /srv\n")
                return "failed", 65
            if not os.path.isdir(path):
                if not PATH_RE.fullmatch(path):
                    say(f"refused: {path} has characters a share's path may not have (quotes, a doubled space and the like): name its folder plainly\n")
                    return "failed", 65
                why = _make_folder(path)
                if why:
                    say(f"refused: {why}\n")
                    return "failed", 65
                say(f"{path}: made for the share\n")
            # The folder as it really is, and a plain path: it is written into
            # /etc/exports.d and smb.conf, where a space or a newline in a name
            # a share's user made wrote options of its own (a world export
            # keeping root), and a link exported wherever it pointed.
            real = os.path.realpath(path)
            if not (real.startswith(ROOTS) and PATH_RE.fullmatch(real)):
                say(f"refused: {path} is a link out of /mnt or /srv, or has characters a share's path may not have "
                    "(quotes, a doubled space and the like): name its folder plainly\n")
                return "failed", 65
            path = real
            users = [str(u) for u in (smb.get("users") or []) if isinstance(u, str)]
            readers = [str(u) for u in (smb.get("readers") or []) if isinstance(u, str) and str(u) not in users]
            if smb.get("on") and (users or readers or not smb.get("guest")):
                if not smb.get("guest") and not users and not readers:
                    say("refused: an SMB share takes the users who may reach it, or everybody as a guest\n")
                    return "failed", 64
                for u in users + readers:
                    if not USER_RE.fullmatch(u):
                        say(f"refused: {u!r} is not a user name\n")
                        return "failed", 64
                    try:
                        import pwd
                        pwd.getpwnam(u)
                    except KeyError:
                        # An account's own user (bbu-ID, named by the
                        # controller for an account it has) is made here
                        # when the share names it, as it would be at the
                        # account's first sign-in: a share adopted from
                        # another system names people who have never signed
                        # in (the VM walk of 2 Nov: 'backups' for two
                        # people refused). A name that is not an account's
                        # is still refused.
                        if not re.fullmatch(r"bbu-[0-9a-f]{8}", u):
                            say(f"refused: {u} is not a user this machine has (an account's own user is made when it first signs in here)\n")
                            return "failed", 66
                        why = self._make_account_user(u)
                        if why:
                            say(f"refused: {u} is not a user this machine has and could not be made: {why}\n")
                            return "failed", 66
                        say(f"{u} made here for the share: they reach it over SMB once their password is set on Profile\n")
            clients = [str(c) for c in (nfs.get("clients") or []) if isinstance(c, str)]
            if nfs.get("on"):
                if not clients:
                    say("refused: an NFS share takes the clients it is exported to (an address, a network, a name, or * for any)\n")
                    return "failed", 64
                for c in clients:
                    if not CLIENT_RE.fullmatch(c):
                        say(f"refused: {c!r} is not a client (an address, a network like 192.168.1.0/24, a name, or *)\n")
                        return "failed", 64
            if any(s["path"] == path and s["name"] != name for s in rest):
                say(f"refused: {path} is shared already under another name\n")
                return "failed", 66
            rest.append({"name": name, "path": path,
                         "smb": {"on": bool(smb.get("on")), "guest": bool(smb.get("guest")), "ro": bool(smb.get("ro")), "tm": smb.get("tm") is True, "users": users[:64], "readers": readers[:64]},
                         "nfs": {"on": bool(nfs.get("on")), "ro": bool(nfs.get("ro")), "clients": clients[:64]}})
            say(f"share {name}: {path}, {'SMB' if smb.get('on') else ''}{' and ' if smb.get('on') and nfs.get('on') else ''}{'NFS' if nfs.get('on') else ''}{'internal, not exported' if not smb.get('on') and not nfs.get('on') else ''}\n")
        else:
            if len(rest) == len(have):
                say(f"refused: no share called {name}\n")
                return "failed", 66
            say(f"share {name}: removed\n")
        if not _samba_hooks():
            say("smb.conf could not be told about the shares file: Samba will not serve them until it can\n")
        # What nothing serves is kept apart, and is still a share.
        try:
            write_json(env_or("AERIE_SHARES_INTERNAL", INTERNAL_FILE),
                       [{"name": x["name"], "path": x["path"]} for x in rest if not x["smb"]["on"] and not x["nfs"]["on"]],
                       makedirs=True)
        except OSError as e:
            say(f"the list of internal shares did not write: {e}\n")
            return "failed", 67
        smb_text, nfs_text = render(rest)
        smb_file, nfs_file = env_or("AERIE_SMB_FILE", SMB_FILE), env_or("AERIE_NFS_FILE", NFS_FILE)
        try:
            for f, text in ((smb_file, smb_text), (nfs_file, nfs_text)):
                os.makedirs(os.path.dirname(f), exist_ok=True)
                with open(f + ".new", "w", encoding="utf-8") as fh:
                    fh.write(text)
                os.chmod(f + ".new", 0o644)
        except OSError as e:
            say(f"the share files did not write: {e}\n")
            return "failed", 67
        testparm = shutil.which("testparm")
        if testparm and subprocess.run([testparm, "-s", "--suppress-prompt", smb_file + ".new"], capture_output=True, text=True, check=False).returncode != 0:
            say("refused: Samba does not accept the share file as written (testparm); nothing changed\n")
            os.unlink(smb_file + ".new")
            os.unlink(nfs_file + ".new")
            return "failed", 68
        os.replace(smb_file + ".new", smb_file)
        os.replace(nfs_file + ".new", nfs_file)
        bad = 0
        if shutil.which("smbcontrol"):
            bad += self._sh(job, [shutil.which("smbcontrol"), "all", "reload-config"], timeout=30) != 0
        if shutil.which("exportfs"):
            bad += self._sh(job, [shutil.which("exportfs"), "-ra"], timeout=30) != 0
        self.hello_again(f"the share {name}: {action}")
        return ("succeeded", 0) if not bad else ("failed", 1)
