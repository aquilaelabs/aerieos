#!/usr/bin/env python3
"""A lived-in /config as this tree's controller writes it, kept as the
upgrade suite's fixture for this release: every later build is started
on it by scripts/dashboard/test/upgrade.mjs, which checks the build migrates
it and keeps everything in it. A release runs this once, commits what it
writes, and `aerie version release` refuses a version that has none.

    tools/upgrade-snapshot.py [--version V] [--force]

Nothing in it is anybody's: the controller of this tree is started on a
scratch /config and workspace, with stubs for every outside thing it would
reach (bb, docker, adb, the release and registry checks), and filled through
its own API, as a person at the dashboard fills it: the owner made on the
first-run form, accounts with roles everywhere and on projects, three
projects with a roadmap, bugs, house rules and a wiki each, settings, a
project's settings, a tool pack made here and a device signed in; and, under
an install key of its own as every real install has one, what is sealed at
rest and what only a lived-in install holds: a notification's address, a
git host's token in its person's key store, an account with two-factor
sign-in, a signing key and its backup password, a design, a change a
session asked for that waits, and a schedule. The passwords and the key are
this file's and the addresses example.com. Then it is
stopped, and its /config and workspace are packed as config.tar.gz beside
manifest.json, which lists what a later build must still hold and the
owner's password to sign in with.

Writes scripts/dashboard/test/upgrade/<V>/ (V from VERSION). A shipped
release's snapshot is never regenerated: --force is for one not yet
released. One already there for a version not yet released, taken at an
older state than this tree's, is kept beside the new one as <V>-stateN: the
builds that ran at that state are installs too, and the suite starts this
build on both.
"""
import argparse
import base64
import hashlib
import hmac
import json
import os
import shutil
import signal
import socket
import sqlite3
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DASH = ROOT / "scripts" / "dashboard"
sys.path.append(str(ROOT / "scripts" / "lib"))
import product  # noqa: E402  (the product's names: the database's file)
OUT = DASH / "test" / "upgrade"

OWNER = ("owner", "owner-pass-0.5")
PEOPLE = {
    "ada": {"password": "ada-pass-0.5", "role": "admin", "full_name": "Ada Example"},
    "bea": {"password": "bea-pass-0.5", "role": "user", "full_name": "Bea Example"},
    "cy": {"password": "cy-pass-0.5", "role": "user", "full_name": "Cy Example"},
}
PROJECTS = ("alpha", "beta", "gamma")
PACK = {"name": "wordy", "label": "Wordy", "about": "Counts words.",
        "platforms": ["linux/amd64", "linux/arm64"],
        "install": {"steps": [["sh", "-c", 'mkdir -p "$1/bin"', "x", "{dir}"]]},
        "verbs": {"count": {"about": "Words in a file.", "usage": "FILE",
                            "run": ["{dir}/bin/wordy", "{args}"]}}}


# The install key of the snapshot's world: a fixture's, like its passwords.
INSTALL_KEY = hashlib.sha256(b"the upgrade snapshot's own install key").hexdigest()
# The account with two-factor sign-in. Its password alone opens nothing, so
# it is not among PEOPLE, whose passwords a later build is signed in with.
TWO_FACTOR = ("dee", "dee-pass-0.9")
# What only a lived-in install holds, as lived_in() makes it and a later
# build must still hold (the upgrade suite's lived()).
LIVED = {
    "webhook": {"name": "hook", "fields": {"url": "https://hooks.example.com/aerie", "header": "X-Token: fixture-0123"}},
    "forge": {"project": "alpha", "remote": "https://git.example.test/o/alpha.git", "host": "git.example.test",
              "token": "tok_fixture0123456789"},
    "design": {"project": "alpha", "theme": "Night", "page": "the settings page"},
    "held": {"project": "beta", "text": "beta: a plan a session asked for"},
    "schedule": {"name": "weekly tidy", "cron": "0 4 * * 0"},
    "signing": {"project": "alpha", "key": "default", "route": "sideload", "backup_password": "a-backup-password",
                "package": "com.example.app"},
}
# The stores a controller keeps under /config that this snapshot does not
# hold, each with why: what it would take that a scratch controller has not
# got. A store a module names is in the snapshot, among the kept answers
# (statefile.CACHES), or here (unit/test_snapshot_stores.py): one added to
# the code and to none of the three fails, so a new store is either proven
# to survive an update or said not to be.
NOT_IN_SNAPSHOT = {
    **dict.fromkeys(("vms.json",), "a node that hosts VMs"),
    **dict.fromkeys(("clusters.json", "environments.json", "k3s.json"), "a Kubernetes cluster"),
    **dict.fromkeys(("discord.json",), "a Discord server"),
    **dict.fromkeys(("poolkeys.json", "extmounts.json"), "the machine's own disks, on an installed system"),
    **dict.fromkeys(("firstboot.json", "firstboot-people.json"), "a stick's first boot"),
    **dict.fromkeys(("move.json", "backup.json", "held.json"), "a move or a backup under way, which no bundle carries"),
    **dict.fromkeys(("reshare.json",), "a restore onto its own machine, until that machine's first hello serves its shares again"),
    **dict.fromkeys(("devapps.json", "docker-lan.json", "docker-owners.json", "app.json", "sideapps.json", "old-apps.json",
                     "nginx.json", "nginx-hostnames.json", "scanners.json"), "Docker, and containers made on it"),
    **dict.fromkeys(("forge-releases.json", "release-files.json", "release-signing.json"), "a git host's releases"),
    **dict.fromkeys(("design-log.json",), "the design's saves, logged from this build on; read forgivingly, a missing or unreadable one is an empty log"),
    # Owed: each could be made through the API on a scratch controller and
    # is not yet. The list only shrinks.
    **dict.fromkeys(("archived-projects.json", "pinned-projects.json", "project-groups.json", "locked-projects.json",
                     "custom-commands.json", "pinned-commands.json", "chat.json", "briefs.json", "invites.json", "ftp.json",
                     "log-prefs.json", "memory-log.json", "reports.json", "findings-log.json", "versions.json",
                     "forge-hosts.json", "connections.json", "push-rights.json", "pushok.json", "gitcreds-gone.json",
                     "artifact-pins.json", "tests.json", "transcripts-shared.json", "conversations.json",
                     "sessions-asked.json", "phone.json", "idle.json", "count.json", "router.json", "packconfig.json",
                     "packconfig-people.json", "storebackups.json", "paths.json"), "not yet made by the snapshot"),
    "agent-conv.json": "written when an agent session starts on a conversation or reports a turn, and the "
                       "snapshot's install runs no session; a missing file reads as no session in any",
}
# Names the dashboard's code spells that are no store of /config: the
# tree's own tables, a pack's or an app's manifest, a document it writes
# for a person, another program's file.
NOT_STATE = ("agent-words.json", "bbapp.json", "bbtool.json", "bundle.json", "diagnostics.json",
             "fresh.json", "history.json", "index.json", "manifest.json", "package-lock.json", "seed.json",
             "toolchains.json", "vm-images.json", "service-images.json", "lab-record.json", "runner-pins.json",
             "unfound.json", "carried.json", "recipes.json")


def totp(secret, at=None):
    """The six digits an authenticator shows for `secret` (base32) now."""
    key = base64.b32decode(secret.replace(" ", "") + "=" * (-len(secret.replace(" ", "")) % 8))
    h = hmac.new(key, struct.pack(">Q", int((at or time.time()) // 30)), hashlib.sha1).digest()
    o = h[-1] & 15
    return str((struct.unpack(">I", h[o:o + 4])[0] & 0x7fffffff) % 10**6).zfill(6)


# What fill() sets and a later build must read back unchanged (the upgrade
# suite's values()): settings, each space's settings off their defaults, and
# the node as it enrolled.
VALUES = {
    "settings": {"apps_vscode": False, "apps_companion": False},
    "prefs": {"alpha": {"color": "teal", "build": "make"},
              "beta": {"gate": {"roadmap": "ask"}},
              "gamma": {"snapshot_days": 30, "capture_days": 3}},
    "nodes": [{"name": "box", "kind": "agent", "user": "bb", "cpu": 4, "mem_mb": 8192, "arch": "x86_64"}],
}


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Controller:
    """This tree's server.py on a scratch world, and its API."""

    def __init__(self, world, version):
        self.world, self.port = world, free_port()
        # The install's own key, kept beside the state as an install with no
        # secrets folder keeps it (lib/boot.sh): what seals every value at
        # rest. It travels in the snapshot, so a later build is started on
        # the same one (test/upgrade.mjs).
        keys = world / "config" / ".install-key"
        keys.mkdir(parents=True)
        (keys / "key").write_text(INSTALL_KEY + "\n")
        (keys / "key").chmod(0o600)
        stub = world / "stub"
        stub.mkdir()
        for name in ("aerie", "docker", "adb", "web-ext"):
            (stub / name).write_text("#!/bin/sh\nexit 0\n")
            (stub / name).chmod(0o755)
        (world / "doctor.txt").write_text("")
        (world / "home").mkdir()
        # Nothing of whoever runs this: no git identity, token or session
        # variable reaches what is committed to a public repository.
        env = {k: v for k, v in os.environ.items() if k in ("LANG", "LC_ALL", "TZ", "TMPDIR")}
        env.update(
            WORKSPACE=str(world / "workspace"), DASHBOARD_STATE=str(world / "config"),
            DASHBOARD_PORT=str(self.port), DASHBOARD_TTYD_PORT=str(free_port()),
            BUILDER_HOME=str(world / "home"), HOME=str(world / "home"),
            TMUX_TMPDIR=str(world / "tmux"), GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=str(world / "gitconfig"), PATH=f"{stub}:{os.environ.get('PATH', '')}",
            AERIE_BIN=str(stub / "bb"), AERIE_DOCKER_BIN=str(stub / "docker"), AERIE_ADB_BIN=str(stub / "adb"),
            AERIE_WEBEXT_BIN=str(stub / "web-ext"), AERIE_DOCTOR_FIXTURE=str(world / "doctor.txt"),
            AERIE_DEV_DATA_DIR=str(world / "devdata"), AERIE_ARCHIVE_SPOOL=str(world / "spool"),
            AERIE_AGENT_DIR=str(DASH.parent / "agent"), AERIE_VERSION=version,
            TC_AUTOCHECK="0", AERIE_NODE_POLL="3",
            AERIE_NGINX_CHECK_DELAY="3600",
            AERIE_APPS_RELEASES_URL="file:///nonexistent", AERIE_APPS_BOOT_DELAY="3600",
            AERIE_IMAGE_DIGESTS_FILE=str(world / "image-digests.json"), AERIE_IMAGE_CHECK_DELAY="3600",
            AERIE_SIGNING_SECRET_FILE=str(keys / "key"), AERIE_INSTALL_KEY_DIR=str(keys), AERIE_INSTALL_KEY_IN="state",
            AERIE_INSTALL_KEY_PREVIOUS_FILE=str(keys / "key-previous"),
            AERIE_ROLE="controller", AERIE_TOKEN="")
        (world / "workspace").mkdir()
        self.env = env
        self.auth = None
        self.start()

    def start(self):
        """The controller started on the world, and answering."""
        world = self.world
        self.log = open(world / "server.log", "a")
        self.proc = subprocess.Popen([sys.executable, "-u", str(DASH / "server.py")], env=self.env,
                                     stdout=self.log, stderr=subprocess.STDOUT, start_new_session=True)
        for _ in range(120):
            if self.proc.poll() is not None:
                raise SystemExit(f"the controller exited:\n{(world / 'server.log').read_text()}")
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{self.port}/login", timeout=2)  # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected (its own controller on loopback)
                return
            except urllib.error.HTTPError:
                return
            except OSError:
                time.sleep(0.25)
        raise SystemExit("the controller did not answer")

    def stop(self):
        with_pg = os.getpgid(self.proc.pid)
        os.killpg(with_pg, signal.SIGTERM)
        try:
            self.proc.wait(20)
        except subprocess.TimeoutExpired:
            os.killpg(with_pg, signal.SIGKILL)
            self.proc.wait()
        self.log.close()

    def form(self, path, fields):
        body = urllib.parse.urlencode(fields).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=body, method="POST",
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
        opener = urllib.request.build_opener(NoRedirect)
        try:
            return opener.open(req, timeout=30).status
        except urllib.error.HTTPError as e:
            return e.code

    def call(self, path, body=None, auth=None, ok=True, bearer=""):
        auth = auth or self.auth
        headers = {"Authorization": f"Bearer {bearer}" if bearer else
                   "Basic " + base64.b64encode(f"{auth[0]}:{auth[1]}".encode()).decode()}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, headers=headers,
                                     method="POST" if body is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:  # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected (its own controller on loopback)
                out = json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            out = {"error": f"{e.code}: {e.read()[:300].decode(errors='replace')}"}
        if ok and isinstance(out, dict) and out.get("error"):
            raise SystemExit(f"{path} {json.dumps(body)[:200] if body else ''}: {out['error']}")
        return out


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def wait_for(what, check, seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return
        time.sleep(0.5)
    raise SystemExit(f"timed out waiting for {what}")


def fill(c):
    """Everything a lived-in /config holds, made through the API."""
    st = c.form("/setup", {"username": OWNER[0], "password": OWNER[1], "password2": OWNER[1]})
    if st not in (200, 303):
        raise SystemExit(f"the first-run form answered {st}")
    c.auth = OWNER
    c.call("/api/users", {"action": "edit", "name": OWNER[0],
                          "profile": {"full_name": "Owner Example", "email": "owner@example.com"}})
    c.call("/api/settings", {"set": VALUES["settings"]})
    # A node, enrolled as an operator does: a token minted, then presented
    # on the agent's door with what the machine is.
    box = VALUES["nodes"][0]
    tok = c.call("/api/v1/nodes", {"action": "enroll", "name": box["name"], "user": box["user"]})["token"]
    req = urllib.request.Request(f"http://127.0.0.1:{c.port}/api/v1/agent/enroll", method="POST",
                                 headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
                                 data=json.dumps({"user": box["user"], "version": "snapshot", "census": {
                                     "cpu": box["cpu"], "mem_mb": box["mem_mb"], "arch": box["arch"],
                                     "system": "linux"}}).encode())
    urllib.request.urlopen(req, timeout=30).read()  # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected (its own controller on loopback)
    for name, p in PEOPLE.items():
        c.call("/api/users", {"action": "add", "name": name, "password": p["password"], "role": p["role"],
                              "profile": {"full_name": p["full_name"], "email": f"{name}@example.com"}})
    for name in PROJECTS:
        c.call("/api/create", {"name": name, "mode": "init", "about": "", "version": "0.1.0"})
        wait_for(f"{name} to be made", lambda n=name: (Path(c.world) / "workspace" / n / ".git").is_dir()
                 and not c.call("/api/project-job", ok=False).get("running"))
    # Roles: one of this install's own on projects, and the people on them.
    c.call("/api/roles", {"action": "set", "name": "reviewer", "scope": "projects",
                          "perms": {"projects": "read", "files": "read"}, "note": "reads, never writes"})
    c.call("/api/roles", {"action": "set", "name": "builder", "scope": "projects",
                          "perms": {"projects": "write", "files": "write"}})
    c.call("/api/users", {"action": "edit", "name": "ada", "projects": ["gamma"]})
    c.call("/api/roles", {"action": "assign", "name": "bea", "project_roles": {"alpha": ["reviewer"],
                                                                              "beta": ["builder"]}})
    c.call("/api/roles", {"action": "assign", "name": "cy", "project_roles": {"beta": ["reviewer"]}})
    c.call("/api/members", {"action": "set", "project": "gamma", "owner": "ada"})
    # The notebook.
    for p in PROJECTS:
        c.call("/api/roadmap", {"project": p, "action": "add", "text": f"{p}: the first plan"})
        c.call("/api/roadmap", {"project": p, "action": "add", "text": f"{p}: a second plan, with steps"})
        c.call("/api/bugs", {"project": p, "action": "add", "title": f"{p}: the button does nothing",
                             "severity": "high"})
        c.call("/api/bugs", {"project": p, "action": "add", "title": f"{p}: a typo on the page"})
        got = c.call(f"/api/rules?project={p}")
        c.call("/api/rules", {"project": p, "action": "save", "force": True,
                              "rules": (got.get("rules") or []) + [
                                  {"name": "tests-first", "text": f"Every change to {p} comes with its test."},
                                  {"name": "plain-words", "text": "Say it plainly."}]})
        c.call("/api/wiki", {"project": p, "action": "save", "name": "Home", "text": f"# {p}\n\nSee [[Build]].\n"})
        c.call("/api/wiki", {"project": p, "action": "save", "name": "Build", "text": "Run make.\n"})
    # A project's settings, each one off its default so it is stored.
    # Its color is the person's own, given on the space's card, not a setting.
    for p, want in VALUES["prefs"].items():
        c.call("/api/prefs", {"project": p, **{k: v for k, v in want.items() if k != "color"}})
        if want.get("color"):
            c.call("/api/project-color", {"name": p, "color": want["color"]})
    # A tool pack made here, from a pasted bbtool.json.
    staged = c.call("/api/toolpacks", {"action": "preview", "text": json.dumps(PACK)})
    c.call("/api/toolpacks", {"action": "add", "staged": staged.get("staged") or staged.get("id")})
    # A device signed in on the device door.
    dev = c.call("/api/v1/device/signin", {"username": "bea", "password": PEOPLE["bea"]["password"],
                                           "name": "BEA-LAPTOP", "kind": "pc"})
    if not dev.get("token"):
        raise SystemExit(f"the device did not sign in: {dev}")


def lived_in(c):
    """What only a lived-in install holds, made as a person or a session
    makes it: {what a later build is asked for it by}."""
    out = {}
    world = Path(c.world)
    # A notification's address, the owner's: both fields are sealed at rest.
    hook = LIVED["webhook"]
    c.call("/api/profile", {"action": "reach-set", "kind": "webhook", "name": hook["name"], "fields": hook["fields"],
                            "kinds": [], "on": False})
    # The owner's own key, and in its store the token of a git host given to
    # a space (a host of no known kind, so nothing is asked of it).
    c.call("/api/keys", {"action": "change-mine"})
    forge = LIVED["forge"]
    subprocess.run(["git", "-C", str(world / "workspace" / forge["project"]), "remote", "add", "origin", forge["remote"]], check=True)
    c.call("/api/rename", {"name": forge["project"], "token": forge["token"]})
    # A design.
    d = LIVED["design"]
    c.call("/api/design", {"project": d["project"], "action": "save",
                           "language": {"themes": [{"name": d["theme"], "mode": "dark", "colors": [
                               {"name": "bg", "hex": "#101418", "means": "background"},
                               {"name": "accent", "hex": "#3aa0ff", "means": "links"}]}], "scope": "the app"},
                           "pages": [{"name": d["page"], "platform": "web", "key": "settings", "blocks": []}]})
    # A change a session asked for, on a space whose roadmap asks first: it waits.
    h = LIVED["held"]
    r = c.call("/api/v1/bb", {"argv": ["roadmap", "add", h["text"]], "project": h["project"]}, ok=False)
    if r.get("code") != 10:
        raise SystemExit(f"the session's add was not held: {r}")
    # A schedule of the administrator's, off, so nothing is queued.
    sc = LIVED["schedule"]
    c.call("/api/schedules", {"action": "save", "name": sc["name"], "cron": sc["cron"], "script": "#!/bin/sh\necho tidy\n",
                              "as": "job", "on": False})
    # A signing key: its backup password through the API, and the key's
    # files as the node's keytool leaves them (no node here to make one),
    # which the next start seals with everything else kept open.
    sg = LIVED["signing"]
    c.call("/api/signing", {"action": "backup-password", "project": sg["project"], "new": sg["backup_password"]})
    kd = world / "config" / "signing" / sg["project"] / sg["key"]
    kd.mkdir(parents=True, exist_ok=True)
    (kd / f"{sg['route']}.ks").write_bytes(b"a keystore's bytes, as the fixture has them\n")
    (kd / f"{sg['route']}.json").write_text(json.dumps({"route": sg["route"], "key": sg["key"], "alias": sg["key"], "backed_up": 1,
                                                        "sha256": "AB:" * 31 + "AB", "store_pass": "store-pass-fixture"}))
    # ...and an app's package signed with it.
    c.call("/api/signing", {"action": "map", "project": sg["project"], "package": sg["package"], "key": sg["key"]})
    # An account with two-factor sign-in. Its phone is signed in first, since
    # its password alone opens nothing once the factor is on; a recovery
    # code is what a later build signs a device in with. No token of the
    # phone's is written down: the snapshot is in a public repository.
    name, pw = TWO_FACTOR
    c.call("/api/users", {"action": "add", "name": name, "password": pw, "role": "user",
                          "profile": {"full_name": "Dee Example", "email": f"{name}@example.com"}})
    c.call("/api/v1/device/signin", {"username": name, "password": pw, "name": "DEE-PHONE", "kind": "phone"})
    begun = c.call("/api/profile", {"action": "2fa-totp-begin"}, auth=TWO_FACTOR)
    on = c.call("/api/profile", {"action": "2fa-totp-confirm", "code": totp(begun["secret"])}, auth=TWO_FACTOR)
    if not (on.get("ok") and on.get("recovery")):
        raise SystemExit(f"two-factor was not turned on: {on}")
    out["two_factor"] = {"name": name, "password": pw, "recovery": on["recovery"][:2]}
    return out


def manifest(c, version):
    """What a later build must still hold, read back through the API."""
    import stateversion
    users = c.call("/api/users")["users"]
    roles = c.call("/api/roles")
    m = {"version": version, "state": stateversion.current(),
         "owner": {"name": OWNER[0], "password": OWNER[1]},
         "passwords": {n: p["password"] for n, p in PEOPLE.items()},
         "accounts": sorted(u["name"] for u in users),
         "roles": sorted(n for n in roles.get("roles") or {} if n in ("builder", "reviewer")),
         "project_roles": {p["name"]: p.get("project_roles") or {} for p in roles.get("people") or []
                           if p.get("project_roles")},
         "projects": list(PROJECTS), "roadmap": {}, "bugs": {}, "rules": {}, "wiki": {},
         "toolpacks": [], "devices": {},
         # ...and what it was given, as it was given: the values a later
         # build must still read, where the lists above are only names.
         "values": VALUES}
    for p in PROJECTS:
        m["roadmap"][p] = sorted(i["id"] for i in c.call(f"/api/roadmap?project={p}").get("items") or [])
        m["bugs"][p] = sorted(b["id"] for b in c.call(f"/api/bugs?project={p}").get("bugs") or [])
        m["rules"][p] = sorted(r["name"] for r in c.call(f"/api/rules?project={p}").get("rules") or [])
        m["wiki"][p] = sorted(pg["name"] for pg in c.call(f"/api/wiki?project={p}").get("pages") or [])
    m["toolpacks"] = sorted(i["name"] for i in c.call("/api/toolchains").get("items") or [] if i.get("pack"))
    for u in users:
        if u.get("devices"):
            m["devices"][u["name"]] = sorted(d["name"] for d in u["devices"])
    # What is kept sealed, by kind and name and never by value: the list the
    # Keys page draws. Every row is sealed under the install key.
    kept = c.call("/api/keys", {"action": "status"})
    m["install_key"] = {"where": (kept.get("install") or {}).get("where"), "fingerprint": (kept.get("install") or {}).get("fingerprint")}
    m["kept"] = sorted([r.get("kind"), r.get("name"), bool(r.get("sealed"))] for r in kept.get("kept") or [])
    m["lived"] = dict(LIVED)
    return m


def pack(world, dest):
    """config/ and workspace/ as one tarball, owned by nobody in particular,
    with what a running controller leaves that is not state left out."""
    db = product.found(world / "config", "{slug}.db")
    if db.exists():
        con = sqlite3.connect(db)
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        con.close()
    drop = {"logs", "apps", "ci-logs", "spool"}

    def keep(ti):
        name = Path(ti.name).name
        parts = Path(ti.name).parts
        if len(parts) > 1 and parts[0] == "config" and parts[1] in drop:
            return None
        if name == ".bb-map":
            return None           # the code map's index, rebuilt, and full of this run's paths
        if name.endswith((".lock", ".tmp", ".db-wal", ".db-shm")):
            return None
        ti.uid = ti.gid = 0
        ti.uname = ti.gname = ""
        return ti
    with tarfile.open(dest, "w:gz") as t:
        for top in ("config", "workspace"):
            t.add(world / top, arcname=top, filter=keep)


def released(version):
    """Whether the tag of this version exists: its snapshot is then a
    shipped release's, never taken again."""
    r = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "-q", "--verify", f"refs/tags/v{version}"],
                       capture_output=True, check=False)
    return r.returncode == 0


def older_state(out, version, is_released=released):
    """The state of a snapshot already there for a version not yet released,
    when it is older than this tree's; else None (none there, the same
    state, or a release that shipped). It was taken before the release's
    later migrations existed, and the builds that ran at that state are
    installs too: it is kept, beside the one taken now."""
    import stateversion
    try:
        had = json.loads((out / "manifest.json").read_text()).get("state")
    except (OSError, ValueError):
        return None
    if not isinstance(had, int) or had >= stateversion.current() or is_released(version):
        return None
    return had


def keep_older(out, version, had):
    """The snapshot at `out` moved beside it as VERSION-stateN, so the new
    one can be written where it was. The folder it went to."""
    dest = out.with_name(f"{version}-state{had}")
    if dest.exists():
        raise SystemExit(f"{dest} exists already: a snapshot of {version} at state {had} was kept before")
    out.rename(dest)
    return dest


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", default=(ROOT / "VERSION").read_text().strip())
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--out", help="write the snapshot's folder under this one, not under the tree's (a trial)")
    a = ap.parse_args()
    out = (Path(a.out) if a.out else OUT) / a.version
    sys.path.insert(0, str(DASH))
    had = older_state(out, a.version)
    if had is None and (out / "manifest.json").exists() and not a.force:
        raise SystemExit(f"{out} exists: a shipped release's snapshot is never regenerated "
                         "(--force for one not yet released)")
    world = Path(tempfile.mkdtemp(prefix="bb-upgrade-snapshot."))
    c = None
    try:
        c = Controller(world, a.version)
        fill(c)
        lived = lived_in(c)
        # Started once more, as an install is between any two days: what a
        # start does to what it finds (a key laid open is sealed, every
        # account has its own key) is done before the snapshot is taken.
        c.stop()
        c.start()
        m = manifest(c, a.version)
        m["lived"].update(lived)
        c.stop()
        c = None
        # Only now, with the new one in hand: a run that failed moved nothing.
        if had is not None:
            kept = keep_older(out, a.version, had)
            print(f"kept the snapshot that was there as {kept.relative_to(ROOT)}: installs at state {had} still upgrade")
        out.mkdir(parents=True, exist_ok=True)
        pack(world, out / "config.tar.gz")
        (out / "manifest.json").write_text(json.dumps(m, indent=1, sort_keys=True) + "\n")
        print(f"wrote {out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}: {len(m['accounts'])} accounts, {len(m['projects'])} projects, "
              f"{sum(map(len, m['roadmap'].values()))} roadmap items, {sum(map(len, m['bugs'].values()))} bugs, "
              f"{len(m['toolpacks'])} tool pack(s), {sum(map(len, m['devices'].values()))} device(s), "
              f"{len(m['kept'])} sealed value(s) under its install key")
    finally:
        if c:
            c.stop()
            print((world / "server.log").read_text()[-4000:], file=sys.stderr)
        shutil.rmtree(world, ignore_errors=True)


if __name__ == "__main__":
    main()
