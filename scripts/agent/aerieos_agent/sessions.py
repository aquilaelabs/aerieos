"""The session half (roadmap #24): Claude's sessions on this node, their terminals, tokens, firewall and upkeep."""
import contextlib
import glob
import hashlib
import json
import os
import pwd
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import time
from . import legacy, names
from .base import (
    agent_prefixes,
    agent_rows,
    DOCKER_BIN,
    FIREWALL_CMD,
    FIREWALL_EVERY_S,
    IDLE_UNIT,
    NFT_BIN,
    respawnable,
    SESSION,
    ROOT_BUNDLE_DIR,
    SESSION_BIN,
    SESSION_BIND,
    SESSION_NFT,
    SCREEN_PORT,
    SHARE,
    _AGENT_ID,
    _run,
    log,
    log_once,
)
from .stores import noexec, tc_root
from .statewatch import containers_mark
from .backends import _have
from .toolchains import sdk_env
from .census import controller_ip, network_now
from .accounts import kept_lookup



# What reads an installed agent out of an account's home for root to pin: a
# process of that account, so a name there that was pointed at a file only
# root reads between the look and the read is refused to it as to the
# account. A release folder goes out as a tar on its standard output.
_TREE_OUT = r"""
import sys, tarfile
with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as tar:
    tar.add(sys.argv[1], arcname=".")
"""


def _file_as(who, src, dest):
    """`src` as root's file `dest`, 0755: its bytes read by a process of
    the account `who` and written by this one, which alone holds `dest`
    open. Raises OSError when they could not be read."""
    with contextlib.suppress(FileNotFoundError):
        os.unlink(dest)
    p = subprocess.Popen(["cat", "--", src], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd="/", **(who or {}))
    try:
        fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o755)
        with os.fdopen(fd, "wb") as f:
            shutil.copyfileobj(p.stdout, f, 1 << 20)
            os.fchmod(f.fileno(), 0o755)
    finally:
        p.stdout.close()
        code = p.wait()
    if code != 0:
        with contextlib.suppress(OSError):
            os.unlink(dest)
        raise OSError(f"{src} could not be read as the account it was installed for")


def _tree_as(who, root, new):
    """The folder `root` as root's folder `new`: read by a process of the
    account `who` (_TREE_OUT) and written here from what it sent, which is
    the account's word: plain files, folders and links that stay inside,
    each made only where its real folder is under `new`, executable where
    it was, and nothing else. Raises OSError when it could not be read."""
    os.makedirs(new, mode=0o755)
    top = os.path.realpath(new)
    p = subprocess.Popen([sys.executable, "-I", "-c", _TREE_OUT, root], stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, cwd="/", **(who or {}))
    try:
        with tarfile.open(fileobj=p.stdout, mode="r|") as tar:
            for m in tar:
                name = os.path.normpath(m.name)
                if name == ".":
                    continue
                if name.startswith(("/", "..")):
                    raise OSError(f"{m.name} is outside the folder")
                dest = os.path.join(top, name)
                parent = os.path.realpath(os.path.dirname(dest))
                if parent != top and not parent.startswith(top + os.sep):
                    raise OSError(f"{m.name} is outside the folder")
                if m.isdir():
                    os.makedirs(dest, mode=0o755, exist_ok=True)
                elif m.isreg():
                    mode = 0o755 if m.mode & 0o111 else 0o644
                    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
                    with os.fdopen(fd, "wb") as f:
                        shutil.copyfileobj(tar.extractfile(m), f, 1 << 20)
                        os.fchmod(f.fileno(), mode)
                elif m.issym():
                    inside = os.path.normpath(os.path.join(os.path.dirname(name), m.linkname))
                    if not os.path.isabs(m.linkname) and not inside.startswith(".."):
                        os.symlink(m.linkname, dest)
    except (tarfile.TarError, EOFError) as e:
        raise OSError(f"{root} could not be read as the account it was installed for ({e})") from e
    finally:
        p.stdout.close()
        code = p.wait()
    if code != 0:
        raise OSError(f"{root} could not be read as the account it was installed for")
    # A link's words are checked as it is made, and a chain of links that
    # each read as inside can still lead out once one is followed: each is
    # held to where it really leads, now that all of them are there.
    for folder, dirs, files in os.walk(top):
        for name in dirs + files:
            at = os.path.join(folder, name)
            if os.path.islink(at):
                real = os.path.realpath(at)
                if real != top and not real.startswith(top + os.sep):
                    shutil.rmtree(new, ignore_errors=True)
                    raise OSError(f"{os.path.relpath(at, top)} leads outside the folder")


def _pin_release(pin_dir, cmd, root, who=None):
    """Pin an agent the vendor installs as a release folder (Codex CLI's:
    bin/codex, bin/codex-code-mode-host and codex-resources beside them): the
    whole folder copied root-owned to <pin_dir>/release, swapped in whole,
    and the command and each helper beside it a link into it, so the agent
    finds its helpers where it looks, beside its own executable. Copying the
    one binary left Codex 0.163 without codex-code-mode-host, and every
    command a session ran failed. The folder is read as the account
    `who` it was installed for (_tree_as)."""
    new, rel, old = (os.path.join(pin_dir, n) for n in (".release.new", "release", ".release.old"))
    shutil.rmtree(new, ignore_errors=True)
    _tree_as(who, root, new)
    shutil.rmtree(old, ignore_errors=True)
    if os.path.isdir(rel) and not os.path.islink(rel):
        os.replace(rel, old)
    os.replace(new, rel)
    shutil.rmtree(old, ignore_errors=True)
    for exe in sorted(os.listdir(os.path.join(rel, "bin"))):
        if not (exe == cmd or exe.startswith(cmd + "-")):
            continue
        link, tmp = os.path.join(pin_dir, exe), os.path.join(pin_dir, exe + ".new")
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        os.symlink(os.path.join("release", "bin", exe), tmp)
        os.replace(tmp, link)

def _release_root(exe, src, home):
    """The vendor's release folder to pin whole, or "" for one binary: only
    where the command is a link into a folder of the vendor's own (Codex's
    ~/.local/bin/codex into ~/.codex/packages/.../bin). A binary that IS the
    file in ~/.local/bin is one binary, and its "release folder" was the
    account's whole ~/.local: Copilot's pin copied a gigabyte of it, its
    share/ and state/ among it, root-owned and readable by every account.
    """
    if os.path.basename(os.path.dirname(src)) != "bin" or os.path.realpath(exe) != src \
            or os.path.abspath(exe) == src:
        return ""
    root = os.path.dirname(os.path.dirname(src))
    homes = {os.path.realpath(home), os.path.realpath(os.path.join(home, ".local"))}
    return "" if os.path.realpath(root) in homes or root in ("/", "/usr", "/usr/local") else root


def waiting_marks():
    """Every agent's waiting mark and asking mark, as its row says them
    (agent.title.waiting, agent.asking.title): what a program sets at the
    head of its title while it waits, or while it waits for an answer, which
    is no frame of a working mark."""
    return {m for r in agent_rows() for m in (*((r.get("title") or {}).get("waiting") or ()), *((r.get("asking") or {}).get("title") or ()))
            if isinstance(m, str) and len(m) == 1}


def steady(title, keep=None):
    """A session's title with the frame of its working mark taken out: an
    agent at work turns a mark at the head of its title several times a
    second, and which frame a look caught is not a change to send. A mark
    an agent's row says is its waiting one (`keep`, waiting_marks) is left,
    so working and waiting still differ."""
    title = str(title or "")
    keep = waiting_marks() if keep is None else keep
    if len(title) > 1 and title[1] == " " and title[0] not in keep and ord(title[0]) > 127 and not title[0].isalnum():
        return "~" + title[1:]
    return title


# A coding agent's screen that has shown nothing new for this long is at
# rest, and one that has gone on showing something new this long, with no such
# rest between, is at work. A program at work counts its seconds or writes;
# one at rest may draw all the same: Gemini the same words every two seconds,
# Copilot a face that blinks. So what counts is a screen that was not shown
# before, among the last so many.
SCREEN_REST = 20
SCREEN_WORK = 10
SCREEN_SEEN = 64
# A look this soon after a person's key says nothing: what changed is what
# they typed, or the screen drawn again for the browser they opened it in.
SCREEN_KEY = 3


class Screens:
    """Whether each coding agent's program is at work, by its screen and by
    nothing the program says: whether it goes on showing something new with
    nobody at the keys. An agent's hooks say when a turn begins and ends,
    and nothing of a turn stopped with Escape, of a question no hook is for,
    or of themselves once they are not run. This is the witness beside them,
    the same for every agent whose state is its hooks' (one whose pane's
    title says it is read by that). A screen is kept as a digest, here, and
    what the controller is told is one word a session."""

    def __init__(self, text):
        self.text = text                    # a session's screen by its name, None where it could not be read
        self.kept = {}

    def look(self, rows, now=None):
        """Each session's screen read where its program has drawn since the
        last look, and its row told `works`, True or False, once that is
        known: a session just met is neither until it has worked or rested
        for as long as each takes."""
        now = time.time() if now is None else now
        ids = tuple(str(r.get("id")) + "-" for r in agent_rows() if r.get("state_from") != "title")
        here = set()
        for r in rows:
            name = str(r.get("name") or "")
            if r.get("dead") or not ids or not re.sub(r"^u_[0-9a-f]{8}~", "", name).startswith(ids):
                continue
            here.add(name)
            s = self.kept.get(name)
            if not s or s["made"] != r.get("created"):
                s = self.kept[name] = {"made": r.get("created"), "was": "", "seen": [], "at": now, "began": now, "moved": now, "works": None}
            before, s["at"] = s["at"], now
            if now - (r.get("typed") or 0) < SCREEN_KEY:
                s["was"] = ""
            elif not s["was"] or (r.get("drew") or 0) >= int(before):
                text = self.text(name)
                if text is None:
                    continue
                was, s["was"] = s["was"], hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()
                new = s["was"] not in s["seen"]
                s["seen"] = [*(d for d in s["seen"] if d != s["was"]), s["was"]][-SCREEN_SEEN:]
                if not was:
                    s["began"], s["moved"] = s["began"] + now - before, s["moved"] + now - before
                elif new:
                    if now - s["moved"] >= SCREEN_REST:
                        s["began"] = now
                    s["moved"] = now
            if not s["was"]:
                # The time a person types is counted neither way: typing
                # while it works does not make it rest.
                s["began"], s["moved"] = s["began"] + now - before, s["moved"] + now - before
            if now - s["moved"] >= SCREEN_REST:
                s["works"] = False
            elif s["moved"] - s["began"] >= SCREEN_WORK:
                s["works"] = True
        self.kept = {n: s for n, s in self.kept.items() if n in here}
        self.say(rows)

    def say(self, rows):
        """What the last look found, on these rows."""
        for r in rows:
            s = self.kept.get(str(r.get("name") or ""))
            if s and s["works"] is not None and s["made"] == r.get("created"):
                r["works"] = s["works"]


class SessionWatch:
    """The node's sessions reported the moment one changes (a session
    starting, ending, a Claude pane turning from waiting to working), so
    the dot beside a name on a project's row follows within seconds.
    The heartbeat carries the same rows on its own turn,
    every poll; this is the edge in between."""

    def __init__(self, agent):
        self.agent = agent
        self.last = None

    def start(self):
        threading.Thread(target=self.run, name="sessions", daemon=True).start()

    def run(self):
        while True:
            try:
                self.step()
            except Exception as e:                                # noqa: BLE001 (the loop must outlive one bad step; the journal has it)
                log_once("sessions-step", f"sessions: {type(e).__name__}: {e}")
            time.sleep(2)

    def step(self):
        if not self.agent.session_up:
            return
        rows = self.agent.sessions_now() or []
        self.agent.screens.look(rows)
        keep = waiting_marks()
        # ...and whether its program has ended, and when it was made: a pane
        # kept with its agent's last words has the name and the title it had,
        # and so has a session started again under its name, and either went
        # unsaid until the heartbeat's turn, a slot read as running (or as
        # free) for that long.
        # ...and whether its screen says it is at work, turned over.
        key = sorted((r.get("name", ""), steady(r.get("title", ""), keep), bool(r.get("dead")), r.get("created") or 0,
                      str(r.get("works"))) for r in rows)
        if key == self.last:
            return
        if self.last is not None:
            st, r = self.agent.ctl.call("sessions", {"sessions": rows}, timeout=15)
            if st != 200:
                return                      # said again on the next change
        self.last = key


class SessionsMixin:
    """Agent's session methods: one of the parts class Agent (agent.py) is made of."""

    def keep_session_tokens(self, rows):
        """Store each live session's fresh token where that session reads it.

        Handed to the BUNDLE's own `aerie token keep` rather than written here,
        and as the session account rather than the job one. Both halves of
        "where does this token go" already live in bb: which home this
        AerieOS account has on this machine (user_home) and what the cache
        file is called (bbapi.keep_token). A copy of either here would be a
        second thing to keep in step with the controller, which is the fault
        claudegrant.py was written to stop repeating.

        Best effort and quiet: a token that could not be kept is a token that
        expires on schedule, which is what happened before this existed.
        """
        if not isinstance(rows, list) or not rows:
            return
        who_name = self.session_account()
        if not who_name:
            return
        # The copy already unpacked for this node's sessions, never a fetch:
        # this runs on the heartbeat, and `bundle` pulls from the controller
        # every time it is called. `.bb/current/scripts` is what a shell here
        # puts on its PATH, so it is the same bb the session itself runs. It
        # looked for `.bb/current/bb`, which no bundle has, found nothing and
        # returned, so no idle session's token was ever refreshed and each
        # ran out twelve hours after its last call.
        store = tc_root(self.state)
        bb = os.path.join(store, ".bb", "current", "scripts", "aerie") if store else ""
        if not bb or not os.access(bb, os.X_OK):
            self.keep_said("bundle", f"no bundle aerie at {bb or '(no toolchain store)'}, so no idle "
                                     "session's token is refreshed")
            return
        env0 = dict(os.environ)
        try:
            who = self.as_user(env0, who_name)
        except RuntimeError as e:
            self.keep_said("account", str(e))
            return
        for row in rows[:64]:
            project = str((row or {}).get("project") or "")
            uid = str((row or {}).get("uid") or "")
            token = str((row or {}).get("token") or "")
            if not project or not token or "/" in project:
                continue
            env = dict(env0)
            env.update({"BUILDER_HOME": env.get("HOME", ""), "AERIE_ACCOUNT_UID": uid,
                        "AERIE_PROJECT": project, "AERIE_TOKEN": token})
            names.hand(env, "ROLE", "node")
            # Kept by the account's own user where its home is that user's:
            # the session account cannot write there any more.
            run_bb, run_who = bb, who
            dropper = getattr(self, "drop_for", None)
            if dropper:
                with contextlib.suppress(RuntimeError):
                    w, base, root_bb = dropper(env, uid)
                    if root_bb:
                        run_bb, run_who = os.path.join(root_bb, "scripts", "aerie"), w
                        env["BUILDER_HOME"] = base
            try:
                p = subprocess.run([run_bb, "token", "keep"],
                                   env=names.mirror(env), capture_output=True, text=True, timeout=20, check=False,
                                   **({"user": run_who["user"], "group": run_who["group"],
                                       "extra_groups": run_who["extra_groups"]} if run_who else {}))
            except (OSError, subprocess.SubprocessError) as e:
                self.keep_said(f"{uid}/{project}", f"aerie token keep did not run: {e}")
                return
            if p.returncode:
                said = ((p.stderr or "") + (p.stdout or "")).strip().splitlines()
                self.keep_said(f"{uid}/{project}", f"aerie token keep failed (exit {p.returncode}): "
                                                    + (said[-1][-300:] if said else "it said nothing"))
            else:
                self.__dict__["_keep_ok"] = int(time.time())

    def keep_said(self, key, msg):
        """Log why an idle session's token was not refreshed, once an hour per
        session: this was silent, and a session's token then ran out twelve
        hours after its last call with nothing on the node saying why."""
        now = time.monotonic()
        seen = self.__dict__.setdefault("_keep_said", {})
        if now - seen.get(key, -1e9) < 3600:
            return
        seen[key] = now
        log(f"session tokens: {msg}")
        # ...and kept for the controller, which the hello carries: the log
        # above is the node's own journal, which nothing on the dashboard or
        # in a session reads, so in practice it was still silent.
        recent = self.__dict__.setdefault("_keep_recent", [])
        recent.append({"at": int(time.time()), "key": str(key)[:80], "msg": str(msg)[:300]})
        del recent[:-8]

    def keep_report(self):
        """What the hello tells the controller about the session tokens kept
        here: the last few complaints of two days, and when one was last kept."""
        now = int(time.time())
        said = [x for x in self.__dict__.get("_keep_recent", []) if now - x["at"] < 48 * 3600]
        tw = self.__dict__.get("_tokenwatch")
        return {"said": said, "ok": int(self.__dict__.get("_keep_ok") or 0),
                # Who opened an account's token here that was neither it nor
                # the agent, for the controller's audit.
                "reads": tw.report() if tw else []}

    # -- the session half (roadmap #24) ---------------------------------------
    def session_account(self):
        """The account sessions run as, or "" when this node runs none: the
        one the provisioner made when this process is root, and this
        process's own when it is not (a container node runs the agent as
        the image's builder and sessions as the same)."""
        if os.geteuid() == 0:
            return self.state.get("session_user") or ""
        import pwd
        # A uid with no passwd entry (a container started as a bare number,
        # OpenShift's random uids) has no name to look up: the agent died on
        # the KeyError after its first hello and never dialed in again (diag
        # report #119). Its own name from the environment, then the number.
        try:
            return pwd.getpwuid(os.geteuid()).pw_name
        except KeyError:
            return os.environ.get("USER") or str(os.geteuid())

    def session_env(self, into):
        """What every terminal on this node inherits: this
        node's toolchains (sdk_env), the bundle's scripts and the account's
        own bin directories on PATH, the role, and how to reach the
        controller: the URL and the certificate pin the agent enrolled
        with, never its token. bb's relayed verbs carry the session's own
        token, which rides in on the terminal's URL."""
        env = dict(sdk_env(self.state))
        who = self.as_user(env, self.session_account())
        if not who:
            env.update({"HOME": os.path.expanduser("~"), "USER": self.session_account(),
                        "LOGNAME": self.session_account()})
        home = env["HOME"]
        # The SYMLINK on PATH, not the digest it points at (bug #66). A new
        # bundle only reaches terminals opened after it: a tmux
        # session's shell was started whenever it was started and keeps the
        # PATH it was given, so a session that has been open since before an
        # update went on running the bundle it began with. What that looks
        # like is a typo (`aerie tests` printing bb's usage on a node whose
        # controller has the verb) rather than a machine that is behind.
        #
        # Through `current`, every bb invocation in every shell, however old,
        # runs whatever was delivered last. The name is resolved at exec, so
        # there is nothing to restart and nothing to keep in step; `into` is
        # still the resolved path everywhere else, because the census has to
        # report the digest actually running rather than a symlink.
        store = tc_root(self.state)
        link = os.path.join(store, ".bb", "current") if store else ""
        bbdir = link if link and os.path.isdir(link) else into
        # A coding agent is its pack's program, on this PATH with every
        # toolchain the store holds (sdk_env): the store is the job
        # account's and read-only in a session's view, so nothing typed in
        # a session changes what runs here. Ahead of it, only what a
        # release from before agents were packs left pinned on this node,
        # until the store holds that agent's pack (legacy.py). The
        # account's own bin folders come after the store and before the
        # system's: ahead of the store, a copy of an agent a session
        # installed by hand (npm i -g, the agent's own installer) ran in
        # every session on the node in its pack's place, while the Library
        # described the pack's.
        pinned = legacy.path_dirs()
        had = [d for d in env["PATH"].split(":") if d]
        held = [d for d in had if store and (d == store or d.startswith(store + os.sep))]
        rest = [d for d in had if d not in held]
        env["PATH"] = ":".join([os.path.join(bbdir, "scripts")] + pinned + held
                               + [os.path.join(home, ".local", "bin"),
                                  os.path.join(home, ".npm-global", "bin")] + rest)
        # AVDs under the account's own ~/.android rather than the data store,
        # which the job account owns: a session's `aerie emu create` has to be
        # able to write where its emulator keeps state.
        env.pop("ANDROID_AVD_HOME", None)
        env.update({"BUILDER_HOME": home,
                    "AERIE_CONTROLLER": self.ctl.url, "AERIE_CONTROLLER_PIN": self.state.get("pin", ""),
                    "AERIE_NODE": self.state.get("name") or "",
                    "WORKSPACE": SHARE, "LANG": "C.UTF-8"})
        names.hand(env, "ROLE", "node")
        names.hand(env, "NODE_ID", self.state.get("node_id", ""))
        return env, who

    def session_bind(self):
        if SESSION_BIND:
            return SESSION_BIND
        # A node behind a tunnel is reached at its address there,
        # and only there: the session ports listen on nothing else.
        t = self.state.get("tunnel") if isinstance(self.state.get("tunnel"), dict) else {}
        if t.get("addr"):
            return str(t["addr"])
        for a in (network_now().get("addresses") or []):
            if ":" not in a:
                return a.split("/")[0]
        return "0.0.0.0"

    def session_start(self, into):
        """The session half (roadmap #24): what a terminal here runs, bb-tty
        from the bundle as the session account (or through bb-session tty as
        the account's own user), recorded for the screen relay's
        terminal server (term.py), which opens one for each signed /term the
        controller sends. Nothing is started: there is no process to keep up
        and no port of its own, only the relay's."""
        self.session_stop()
        bbtty = os.path.join(into, "scripts", "dashboard", "bb-tty")
        user = self.session_account()
        if not user or not os.path.isfile(bbtty):
            SESSION.update(up=False, user=user, bundle=self.session_bundle,
                           why="no session account" if not user else "the bundle carries no bb-tty")
            return
        env, who = self.session_env(into)
        bind = self.session_bind()
        self.session_bound = bind
        self.session_stale = ""
        # Where accounts are their own users a terminal starts
        # through bb-session tty, which asks the controller whose it is and
        # runs as that account from the root-owned bundle.
        mine = getattr(self, "account_users_ready", None)
        if mine and mine():
            self.tty_env_write()
            rw, ro = ["sudo", "-n", SESSION_BIN, "tty"], ["sudo", "-n", SESSION_BIN, "tty-ro"]
        else:
            rw, ro = [bbtty], [bbtty]
        cwd = env["HOME"] if os.path.isdir(env["HOME"]) else "/"
        # The read-only kind is told so: bb-tty then says where the sign-in
        # happens instead of prompting for a code nobody can type into it.
        self.term_kinds = {"rw": {"argv": rw, "env": dict(env), "who": who, "cwd": cwd},
                           "ro": {"argv": ro, "env": dict(env, AERIE_TTY_RO="1"), "who": who, "cwd": cwd}}
        self.session_up = True
        SESSION.update(up=True, user=user, home=env["HOME"], bind=bind, bundle=self.session_bundle, why="",
                       term=True, screen=SCREEN_PORT)
        log(f"sessions: terminals open as {user}, aerie {self.session_bundle[7:19]}")
        self.ctr_start(bbtty)

    def ctr_start(self, bbtty):
        """The container terminal: a shell inside a container
        and nothing else, as the docker account, which jobs already run as
        and the session account is kept apart from (that one is in no docker
        group: docker is root on the machine). bb-tty under AERIE_TTY_CTR opens
        only a ctr: terminal the controller's grant names, and only docker
        exec into that one running container. One that cannot be set up
        leaves ctr false with why, and the sessions as they are."""
        user = self.state.get("user") or ""
        env = dict(sdk_env(self.state))
        try:
            who = self.as_user(env, user)
        except RuntimeError as e:
            SESSION.update(ctr=False, ctr_why=str(e)[:120])
            return
        if not who:
            env["HOME"] = os.path.expanduser("~")
        store = tc_root(self.state)
        link = os.path.join(store, ".bb", "current") if store else ""
        bbdir = link if link and os.path.isdir(link) else os.path.dirname(os.path.dirname(os.path.dirname(bbtty)))
        env["PATH"] = os.path.join(bbdir, "scripts") + ":" + env["PATH"]
        env.update({"AERIE_CONTROLLER": self.ctl.url,
                    "AERIE_CONTROLLER_PIN": self.state.get("pin", ""), "AERIE_NODE": self.state.get("name") or "",
                    "LANG": "C.UTF-8", "AERIE_TTY_CTR": "1"})
        names.hand(env, "ROLE", "node")
        names.hand(env, "NODE_ID", self.state.get("node_id", ""))
        self.term_kinds = dict(getattr(self, "term_kinds", None) or {},
                               ctr={"argv": [bbtty], "env": dict(env), "who": who,
                                    "cwd": env["HOME"] if os.path.isdir(env["HOME"]) else "/"})
        SESSION.update(ctr=True, ctr_why="")

    def session_stop(self):
        self.session_up = False
        self.term_kinds = {}

    def session_try(self, digest=None):
        """session_refresh, never fatal: the session half must not take the
        job half down with it: a toolchain store this process cannot write
        is a node with no sessions, not a node with no agent."""
        # A hosting-only node runs no sessions and keeps no bb (the
        # controller's flag, said in every hello).
        if self.state.get("host_only"):
            SESSION.update(up=False, bundle="",
                           why="this node hosts containers only, so it runs no sessions")
            return
        try:
            self.session_refresh(digest)
        except (OSError, RuntimeError, subprocess.SubprocessError) as e:
            SESSION.update(up=False, user=self.session_account(),
                           bundle="", why=f"{e}"[:120])
            log(f"sessions: not started: {e}")

    def session_refresh(self, digest=None):
        """The bundle the controller ships against the one the terminals run
        from: fetched and swapped in when they differ, and at the start of
        this process (no digest to compare, since the fetch answers with one),
        which is when sessions start."""
        if self.session_up and (digest is None or digest == self.session_bundle):
            self.bundle_back()
            return
        if not self.session_account():
            SESSION.update(up=False, user="", bundle="",
                           why="no session account; provision with --session-user")
            return
        env = {}
        who = self.as_user(env, self.session_account())
        into = self.bundle(None, who)
        if not into:
            # Refused, with no bundle from before to run: said where the
            # node's row reads why it has no terminals.
            if getattr(self, "bundle_refused", None) and not self.session_up:
                SESSION.update(up=False, user=self.session_account(), bundle="",
                               why="this node refused the controller's bundle: its files are not ones a key "
                                   "this node trusts signed (the node's log says which)")
            return
        now = self.session_digest or digest
        # The controller's bundle was refused (release.may_keep_bundle) and
        # the terminals already run the one this node keeps: nothing moved,
        # so nothing starts again at every hello that names the refused one.
        if self.session_up and now == self.session_bundle:
            return
        self.session_bundle = now
        self.session_tried = time.time()
        self.session_start(into)

    BUNDLE_BACK_EVERY = 60

    def bundle_back(self):
        """Fetch the bundle again when `.bb/current` is gone from the store
        while sessions run: the same digest, so nothing restarts, but every
        heartbeat task that runs bb (an idle session's token, the logins
        list, the census's versions) and every shell's PATH need it there.
        A store emptied by hand took it ("no bundle bb
        at .../.bb/current/scripts/aerie, so no idle session's token is
        refreshed"), and only the next job or session start fetched it.
        Once a minute at most while it is missing."""
        store = tc_root(self.state)
        bb = os.path.join(store, ".bb", "current", "scripts", "aerie") if store else ""
        if not store or os.access(bb, os.X_OK):
            return
        # There and unable to run: a store mounted noexec. Fetching again
        # changes nothing, and saying it was gone was wrong (every terminal
        # closed at once, with the log blaming a missing bundle). Said once;
        # the census carries it to the node's page.
        if os.path.exists(bb) and noexec(store):
            if not getattr(self, "_noexec_said", False):
                log(f"sessions: the toolchain store {store} is mounted noexec, so aerie and every terminal "
                    "cannot run from it; remount it with exec")
                self._noexec_said = True
            return
        now = time.time()
        if now - getattr(self, "_bundle_back_at", 0) < self.BUNDLE_BACK_EVERY:
            return
        self._bundle_back_at = now
        who = self.as_user({}, self.session_account()) if self.session_account() else None
        if self.bundle(None, who):
            log("sessions: the bundle was gone from the toolchain store; fetched it again")

    def _tmux(self, argv, timeout=10):
        """tmux on the server a session is on. Where accounts are their own
        users each runs its own: a command aimed at an account's
        session (its u_X~ name) goes to that account's server, and to the
        session account's for one started before the switch; a listing is
        every server's, joined. Otherwise the session account's alone."""
        users = self._tmux_users()
        if len(users) > 1:
            t = argv[argv.index("-t") + 1] if "-t" in argv and argv.index("-t") + 1 < len(argv) else ""
            m = re.match(r"=?(u_[0-9a-f]{8})~", t)
            if m:
                own = "bbu-" + m.group(1)[2:]
                if own in users:
                    got = self._tmux_as(own, argv, timeout, quiet=True)
                    if got is not None:
                        return got
                return self._tmux_as(users[0], argv, timeout)
            if not t:
                outs = [self._tmux_as(u, argv, timeout, quiet=i > 0) for i, u in enumerate(users)]
                got = [o for o in outs if o is not None]
                return "".join(got) if got else None
        return self._tmux_as(users[0], argv, timeout)

    def _tmux_users(self):
        """Whose tmux servers there are: the session account's, and each
        account's own user where accounts are."""
        users = [self.session_account()]
        # Every account user there is, the setting on or not: one turned off
        # still has its sessions running until they end.
        if os.geteuid() == 0:
            # ...read once a minute, not every turn (accounts.kept_lookup).
            users += kept_lookup("bbu-users", lambda: sorted(p.pw_name for p in pwd.getpwall()
                                                              if p.pw_name.startswith("bbu-")))
        return users

    def _tmux_as(self, user, argv, timeout=10, quiet=False):
        """tmux as one account: its server, its sessions. The environment
        is that account's own (HOME and the default socket path follow the
        uid), not this process's: the agent under systemd has no TMUX_TMPDIR
        and must not inherit one from a test."""
        env = {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
               "LANG": "C.UTF-8"}
        for k in ("TMUX_TMPDIR",):
            if k in os.environ:
                env[k] = os.environ[k]
        who = self.as_user(env, user)
        if not who:
            env["HOME"] = os.path.expanduser("~")
        try:
            p = subprocess.run(["tmux", *argv], env=names.mirror(env), capture_output=True, text=True,
                               timeout=timeout, check=False, **who)
        except (OSError, subprocess.SubprocessError, RuntimeError) as e:
            log(f"sessions: tmux {argv[0]}: {e}")
            return None
        if p.returncode != 0 and not quiet and argv[0] != "list-panes" and "no server running" not in (p.stderr or ""):
            # No server up is the normal state of a node nobody has opened a
            # terminal on, whichever verb met it: list-sessions from the idle
            # reaper said so once a minute, all day. Anything else failing is
            # worth a line, once an hour while it keeps failing the same way.
            log_once(f"tmux {argv[0]}", f"sessions: tmux {' '.join(argv)}: {(p.stderr or '').strip()[:120]}")
        return p.stdout if p.returncode == 0 else None

    def sessions_now(self):
        """The session account's tmux sessions, for the heartbeat: name,
        attached, the active pane's directory and title. Empty when the
        server is not up, which is the normal state of a node nobody has
        opened a terminal on yet."""
        # When each session started, too: a toolchain installed after that
        # is not on its PATH until it is reopened, and the Installed page says
        # so on the row. Before the title, which is free text and goes last.
        # ...and whether its program has ended: a pane whose agent fails stays
        # with its last words (remain-on-exit), so its session lived on and
        # read as running until somebody pressed Restart. Said with
        # the exit status, before the title.
        # ...and when it last drew, and a person last pressed a key in it,
        # which is what its screen is read by (Screens).
        out = self._tmux(["list-panes", "-a", "-F",
                          "#{session_name}\t#{pane_active}\t#{session_attached}\t"
                          "#{pane_current_path}\t#{session_created}\t#{pane_dead}\t#{pane_dead_status}\t"
                          "#{window_activity}\t#{session_activity}\t#{pane_title}"])
        rows = []
        for line in (out or "").splitlines():
            parts = line.split("\t", 9)
            if len(parts) == 10 and parts[1] == "1":
                row = {"name": parts[0], "attached": parts[2].strip() not in ("", "0"),
                       "cwd": parts[3], "created": int(parts[4]) if parts[4].isdigit() else 0,
                       "drew": int(parts[7]) if parts[7].isdigit() else 0,
                       "typed": int(parts[8]) if parts[8].isdigit() else 0,
                       "title": parts[9]}
                if parts[5] == "1":
                    row["dead"] = True
                    if parts[6].lstrip("-").isdigit():
                        row["exit"] = int(parts[6])
                rows.append(row)
        rows = rows[:64]
        if self.screens:
            self.screens.say(rows)
        return rows

    # Whether each agent's screen says it is at work (Screens): the agent's
    # own, made as it starts.
    screens = None

    def screen_text(self, name):
        """The words on a session's screen as they stand, None where tmux
        could not say."""
        return self._tmux(["capture-pane", "-p", "-t", "=" + name + ":"])

    # What each account on this machine is signed in to Claude as, refreshed
    # at most this often. It is two file reads per account and no subprocess
    # per account, but it is also news that changes about once a week, and
    # the heartbeat runs every poll.
    LOGINS_EVERY = 300

    def logins_now(self):
        """Which Anthropic account each AerieOS account here is signed in
        as, or None when there is nothing new to say.

        The controller holds no credential and learns of a login only when
        something on the machine tells it. That used to be a session's hook
        and nothing else, so a node signed in with no session running stayed
        "not signed in" on the card until somebody opened one, and after a
        sign-out the way back needed the very thing the card was refusing.
        The agent is already here and already tends these homes, so it says
        so on the heartbeat.

        Asked of the BUNDLE rather than read here: where an account lives on
        this machine is bb's answer, and a second copy of that rule in this
        file is how the two would drift. `.bb/current` is the copy a shell on
        this node already runs, so this costs no fetch.
        """
        now = time.time()
        if now - getattr(self, "_logins_at", 0) < self.LOGINS_EVERY:
            return None
        self._logins_at = now
        store = tc_root(self.state)
        bb = os.path.join(store, ".bb", "current", "scripts", "aerie") if store else ""
        if not (bb and os.path.isfile(bb)):
            return None
        env = {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
               "LANG": "C.UTF-8"}
        try:
            who = self.as_user(env, self.session_account())
        except RuntimeError:
            return None
        if not who:
            return None
        # Where accounts own their homes the session account can read
        # none of them: read as root, and only from the root-owned bundle,
        # which nothing outside a view can change. On a node that pinned a
        # release key that copy is unpacked only from a bundle whose every
        # shipped file its release signed, this lister among them
        # (release.may_keep_bundle), so what root runs here is
        # the release's and not the controller's word; a node with no key
        # takes its controller's, as it takes its agent.
        lister = os.path.join(ROOT_BUNDLE_DIR, "current", "scripts", "lib", "login-list.py")
        if any(u.startswith("bbu-") for u in self._tmux_users()) and os.path.isfile(lister):
            try:
                p = subprocess.run([sys.executable, "-I", lister], env={
                    "PATH": env["PATH"], "LANG": "C.UTF-8",
                    "AERIE_USERS_DIR": os.path.join(env.get("HOME", ""), "users")},
                    capture_output=True, text=True, timeout=20, check=False)
                rows = json.loads(p.stdout) if p.returncode == 0 else None
            except (OSError, subprocess.SubprocessError, ValueError):
                return None
            return rows[:64] if isinstance(rows, list) else None
        try:
            p = subprocess.run(["bash", bb, "login", "--list"], env=env,
                               capture_output=True, text=True, timeout=20,
                               check=False, **who)
            rows = json.loads(p.stdout) if p.returncode == 0 else None
        except (OSError, subprocess.SubprocessError, ValueError):
            return None
        return rows[:64] if isinstance(rows, list) else None

    def kill_sessions(self, names, why="asked from the dashboard", ages=None):
        """End each named session. With `ages` (seconds since each was asked,
        from the controller), a session made after the ask is left alone: an
        end heard late, after the held poll was down, landed on the session
        Restart had started under the same name since, and the new terminal
        ended as it opened."""
        ages = ages or {}
        for name in names:
            age = ages.get(name)
            if isinstance(age, (int, float)) and age >= 0:
                made = (self._tmux(["display-message", "-p", "-t", "=" + name, "#{session_created}"]) or "").strip()
                if made.isdigit() and int(made) > time.time() - age + 1:
                    log(f"sessions: not ending {name}: it started after the end was asked, {age:.0f}s ago")
                    continue
            log(f"sessions: ending {name} ({why})")
            self._tmux(["kill-session", "-t", "=" + name])

    def tell(self, job, spec):
        """One line into an agent's session here, and Enter only if it
        visibly arrived: the notebook's Send to a session, run where the pane
        is. The controller's notify.tell does exactly this in its own tmux
        and cannot in this one, so the rule is repeated rather than
        approximated: a session waiting at its prompt echoes what is typed
        and a permission dialog swallows it, and pressing Enter into a
        dialog blind is the one thing this must never do. Exit 0 sent, 3
        typed but left unsent for a person to look at, 2 no such session."""
        sess = str(spec.get("session") or "")
        text = " ".join(str(spec.get("text") or "").split())
        if not sess or not text:
            job.say("nothing to say, or nobody to say it to\n")
            return "failed", 2
        names = {str((r or {}).get("name") or "") for r in (self.sessions_now() or [])}
        if sess not in names:
            job.say(f"no session called {sess} is running here\n")
            return "failed", 2
        # A long line can land in an agent's box folded into a placeholder
        # (the TUI reads a burst of typed characters as a paste), so the
        # placeholder counts as the echo, as the job says its agent starts
        # it (its manifest's agent.pasted, Claude Code's "[Pasted text");
        # whitespace is collapsed because the box wraps a long line at word
        # boundaries with an indent.
        mark = " ".join(text[:40].split())
        fold = str(spec.get("folded") or "")
        fold = fold if 0 < len(fold) <= 40 and fold.isprintable() else ""
        def screen():
            return " ".join((self._tmux(["capture-pane", "-p", "-J", "-t", sess]) or "").split())

        def seen(flat=None):
            flat = screen() if flat is None else flat
            return flat.count(mark) + (flat.count(fold) if fold else 0)
        # Counted once the pane is still, as notify.tell does: a pane still
        # drawing the last send's output (a shell's "command not found"
        # repeats the line) put a copy on screen after the count, which read
        # as this line's echo, and Enter went to a box that never took it.
        # At most a second.
        flat = screen()
        for _ in range(4):
            time.sleep(0.25)
            again = screen()
            if again == flat:
                break
            flat = again
        was = seen(flat)
        if self._tmux(["send-keys", "-t", sess, "-l", "--", text]) is None:
            job.say("tmux would not take the line\n")
            return "failed", 1
        # The same look-window as the controller's (notify.LOOKS): eight
        # quarter-second looks, one more per 120 characters, since a TUI
        # re-renders as it takes input and a long line is not on screen
        # inside a short one. Two looks left the bell's Resume unsent in an
        # idle session that took a second to draw it; the first look
        # that sees it sends, so a quick one waits no longer.
        for _ in range(8 + len(text) // 120):
            time.sleep(0.25)
            if seen() > was:
                if self._tmux(["send-keys", "-t", sess, "Enter"]) is None:
                    job.say("the line is in the box but Enter did not go\n")
                    return "failed", 1
                job.say(f"sent to {sess}\n")
                return "succeeded", 0
        job.say(f"typed into {sess} but not sent: the pane did not echo it, so something "
                "other than the prompt has the keyboard\n")
        return "failed", 3

    def tmux_ops(self, ops):
        """Keys into a session here, as the dashboard sends them into its
        own tmux (server._say, _send). Only send-keys and copy-mode, only at
        a session by exact name: the controller composed the argv, and this
        node still decides what it will run. `respawn` is the one decision
        made here, because only this side can find the launcher."""
        for op in ops[:16]:
            if not isinstance(op, dict):
                continue
            sess = str(op.get("session") or "")
            if not sess:
                continue
            # A bare name, not `=name`: these take a target-PANE, and the
            # exact-match prefix is target-session syntax, measured as
            # "can't find pane: =…". tmux tries the exact name first anyway.
            # Restart this session's own process onto its launcher, which is
            # what the dashboard asks for when a project's model, effort or
            # permission rung changes. `-k` replaces the pane's process and
            # keeps the tmux session, so every browser attached to it stays
            # where it is; `--respawn` tells the launcher to resume the newest
            # transcript, so the conversation continues rather than restarting.
            #
            # The launcher's PATH is read off the pane rather than composed
            # here. On a node the session belongs to one of several accounts
            # and the file is in that account's home, which this side would
            # have to reconstruct, while tmux already knows, because bb-tty
            # starts the pane on that script and nothing else. Hence the
            # claude-run- name, and hence checking it before running it: the
            # controller asked for a respawn, it did not say what to execute.
            if op.get("respawn"):
                cmd = (self._tmux(["display-message", "-p", "-t", sess,
                                   "#{pane_start_command}"]) or "").strip()
                if respawnable(cmd):
                    # Word by word. tmux runs more than one argument as the
                    # program and its arguments, so the view's launcher line
                    # handed over whole names a program nobody has, and the
                    # pane dies with its session. The pattern admits no
                    # quoting, so a space is exactly a word boundary.
                    self._tmux(["respawn-pane", "-k", "-t", sess, *cmd.split(" "), "--respawn"])
                continue
            argv = [str(a) for a in (op.get("argv") or [])][:12]
            if argv[:1] not in (["send-keys"], ["copy-mode"]) or "-t" not in argv:
                continue
            # The target is this op's session, whatever the argv says. An
            # argv that ends at its `-t` names no target and is passed over,
            # so the ops after it in this poll are still typed.
            at = argv.index("-t") + 1
            if at >= len(argv):
                continue
            argv[at] = sess
            # A key for the program leaves copy mode first, as the
            # dashboard's own tmux does (macros.py): scrolled back, an arrow
            # moved tmux's cursor and the program heard nothing.
            if argv[0] == "send-keys" and "-X" not in argv \
                    and (self._tmux(["display-message", "-p", "-t", sess, "#{pane_in_mode}"]) or "").strip() == "1":
                self._tmux(["send-keys", "-t", sess, "-X", "cancel"])
            self._tmux(argv)

    def published_now(self):
        """The published host ports of every container here, by compose
        project, for the controller to hand other nodes' sessions of the
        same project. One docker ps a minute, cached between; None
        where there is no docker, so the heartbeat says nothing about it."""
        now = time.time()
        if now - getattr(self, "published_at", 0) < 60:
            return getattr(self, "published", None)
        self.published_at = now
        # On the PATH, as sessnet looks: DOCKER_BIN is the bare name unless
        # the environment names a path, and os.access on a bare name looks
        # in the working directory, so this said None on every node.
        docker = shutil.which(DOCKER_BIN)
        if not docker:
            self.published = None
            return None
        out = _run([docker, "ps", "--format", '{{.Label "com.docker.compose.project"}}\t{{.Names}}\t{{.Ports}}'],
                   timeout=15)
        pub = {}
        for line in out.splitlines():
            bits = line.split("\t")
            if len(bits) < 3:
                continue
            key = (bits[0] or bits[1]).strip()[:100]
            ports = {int(p) for p in re.findall(r"(?:\d+\.){3}\d+:(\d+)->", bits[2])}
            if key and ports:
                pub.setdefault(key, set()).update(ports)
        self.published = {k: sorted(v) for k, v in pub.items()}
        return self.published

    def containers_now(self):
        """A fingerprint of every container here, running or not: its name,
        its state and its health, hashed. The controller moves the Containers
        page's token when it changes, so a container that crashed, or that a
        shell or a session started or removed, is on the page within a
        heartbeat, with no Refresh to press. Read at
        most every ten seconds; None where there is no docker."""
        now = time.time()
        if now - getattr(self, "ctr_digest_at", 0) < 10:
            return getattr(self, "ctr_digest", None)
        self.ctr_digest_at = now
        self.ctr_digest = containers_mark()
        return self.ctr_digest

    def held_now(self):
        """The sessions here a controller outage held: each session's
        gate (bb-gate) leaves a mark beside its stamp while it refuses for an
        outage and takes it off with the first call it lets through, one
        for each agent and slot (held, held-codex, held-codex-2). Read
        from the session account's home, where every account's cache lives on
        a node: [{project, uid, session, since, agent, slot}], the agent ""
        where a gate from before named none."""
        home = SESSION.get("home") or ""
        if not home:
            return []
        out = []
        for pat in [p for slug in (names.SLUG, *names.EARLIER_SLUGS) for at in (
                    os.path.join(home, ".cache", slug, "u", "*", "project", "*"),
                    os.path.join(home, "users", "*", ".cache", slug, "u", "*", "project", "*"))
                    for p in (os.path.join(at, "held"), os.path.join(at, "held-*"))]:
            for f in sorted(glob.glob(pat))[:32]:
                parts = f.split(os.sep)
                try:
                    with open(f) as fh:
                        mark = json.load(fh)
                    agent = str(mark.get("agent") or "")
                    slot = mark.get("slot") if isinstance(mark.get("slot"), int) and not isinstance(mark.get("slot"), bool) else 1
                    out.append({"project": parts[-2], "uid": parts[-4],
                                "session": str(mark.get("session") or "")[:120],
                                "since": int(mark.get("since") or 0),
                                "agent": agent if _AGENT_ID.fullmatch(agent) else "",
                                "slot": slot if 1 <= slot <= 9 else 1})
                except (OSError, ValueError, TypeError, AttributeError):
                    continue
        return out[:32]

    def stats_now(self):
        """What each running container here uses, by name: [cpu %, memory %],
        for the hour's ring the controller keeps. One docker
        stats a minute, read on a thread of its own: it takes
        two seconds, and on the loop's own turn a job, a cancel or a sync
        hint waited them out. Its answer rides the first heartbeat after it
        lands; None meanwhile, where there is no docker or it did not
        answer, and in the heartbeats between, which the controller reads as
        no news."""
        lock = self.__dict__.setdefault("stats_lock", threading.Lock())
        with lock:
            got, self.stats_got = getattr(self, "stats_got", None), None
            if got is not None:
                return got or None
            now = time.time()
            if now - getattr(self, "stats_at", 0) < 60 or getattr(self, "stats_reading", False):
                return None
            self.stats_at = now
            if not shutil.which(DOCKER_BIN):        # on the PATH
                return None
            self.stats_reading = True

        def read():
            got = None
            try:
                got = SessionsMixin.stats_read(self)
            finally:
                with lock:
                    # {} for no answer: handed over as None, and the read done.
                    self.stats_got = got if got is not None else {}
                    self.stats_reading = False
        threading.Thread(target=read, name="docker-stats", daemon=True).start()
        return None

    def stats_read(self):
        """One docker stats, read into {name: [cpu %, memory %]}, or None."""
        docker = shutil.which(DOCKER_BIN)       # on the PATH
        if not docker:
            return None
        out = _run([docker, "stats", "--no-stream", "--format", "{{.Name}}\t{{.CPUPerc}}\t{{.MemPerc}}"],
                   timeout=20)
        got = {}
        for line in out.splitlines():
            bits = line.split("\t")
            if len(bits) < 3:
                continue
            try:
                got[bits[0].strip()[:120]] = [float(bits[1].strip().rstrip("%") or 0),
                                              float(bits[2].strip().rstrip("%") or 0)]
            except ValueError:
                continue
        return got or None

    def session_renew(self):
        """Ask the loop to make the terminals' environment again from the
        current bundle. From a job's thread, so only the flag
        is set here."""
        store = tc_root(self.state)
        into = os.path.realpath(os.path.join(store, ".bb", "current")) if store else ""
        if into and os.path.isdir(into) and self.session_up:
            self.session_stale = into

    def session_firewall_check(self):
        """Once a minute: the session ports' rule names the controller's
        address as it resolved when the node was provisioned, and a
        controller that moved (a new lease, a new host behind the same
        name) would find the ports dropped for it from then on. So the name
        is resolved again here and the rule rewritten when the answer
        changed: the nftables file the Debian path wrote and re-applied, or
        firewalld's rich rules replaced. The same rewrite keeps the rule to
        the screen relay's port alone, the one port a terminal or a VM's
        screen comes in on, on a node provisioned while ttyd's three were
        open too. Root only, which is a managed node; a guest has no such
        rule and skips."""
        if time.time() - self.fw_checked < FIREWALL_EVERY_S or os.geteuid() != 0:
            return
        self.fw_checked = time.time()
        ip = controller_ip(self.state.get("controller") or "")
        if not ip:
            return
        want = [SCREEN_PORT]
        ports = ", ".join(str(p) for p in want)
        fam = "ip6" if ":" in ip else "ip"
        if os.path.isfile(SESSION_NFT):
            try:
                with open(SESSION_NFT) as f:
                    text = f.read()
            except OSError:
                return
            m = re.search(r"tcp dport \{ ([0-9, ]+) \} (ip6?) saddr (\S+) accept", text)
            if not m:
                return
            if m.group(3) == ip and m.group(1) == ports:
                return
            new = re.sub(r"tcp dport \{ [0-9, ]+ \}", f"tcp dport {{ {ports} }}", text)
            new = new.replace(f"{m.group(2)} saddr {m.group(3)} accept", f"{fam} saddr {ip} accept")
            try:
                with open(SESSION_NFT, "w") as f:
                    f.write(new)
            except OSError as e:
                log(f"session ports: could not rewrite {SESSION_NFT}: {e}")
                return
            rc = subprocess.run([NFT_BIN, "-f", SESSION_NFT], capture_output=True, check=False).returncode
            log(f"session ports: {ports} from {ip} (was {m.group(1)} from {m.group(3)}); "
                f"rule rewritten{'' if rc == 0 else ' but nft refused it (' + str(rc) + ')'}")
            return
        if _have(FIREWALL_CMD) and _run([FIREWALL_CMD, "--state"]) == "running":
            rules = _run([FIREWALL_CMD, "--permanent", "--list-rich-rules"], timeout=20).splitlines()
            ours = [r for r in rules if any(f'port="{p}"' in r for p in (7681, 7682, 7683, *want))]
            have = {re.search(r'source address="([^"]+)"', r).group(1)
                    for r in ours if re.search(r'source address="([^"]+)"', r)}
            found = [re.search(r'port port="(\d+)"', r) for r in ours]
            have_ports = {int(m.group(1)) for m in found if m}
            if not ours or (have == {ip} and have_ports == set(want)):
                return
            for r in ours:
                subprocess.run([FIREWALL_CMD, "--permanent", f"--remove-rich-rule={r}"], capture_output=True, check=False)
            ffam = "ipv6" if ":" in ip else "ipv4"
            for port in want:
                subprocess.run([FIREWALL_CMD, "--permanent", f'--add-rich-rule=rule family="{ffam}" source '
                                f'address="{ip}" port port="{port}" protocol="tcp" accept'],
                               capture_output=True, check=False)
            subprocess.run([FIREWALL_CMD, "--reload"], capture_output=True, check=False)
            log(f"session ports: {ports} from {ip} (was {', '.join(str(p) for p in sorted(have_ports))} from "
                f"{', '.join(sorted(have)) or '?'}); firewalld rules replaced")

    def session_idle_reap(self):
        """End this node's agent sessions past the idle rule: the
        controller's idle.py, enforced here from node.json. An agent's
        sessions by name (claude-<project>, u_xxxx~claude-<project>, the
        prefixes in AGENT_PREFIXES), by tmux's own session_activity, once
        per minute."""
        limit = self.state.get("session_idle_minutes") or 0
        if limit <= 0 or time.time() - getattr(self, "_idle_at", 0) < IDLE_UNIT:
            return
        self._idle_at = time.time()
        out = self._tmux(["list-sessions", "-F", "#{session_name}\t#{session_activity}"])
        for line in (out or "").splitlines():
            if "\t" not in line:
                continue
            name, act = line.split("\t", 1)
            try:
                last = float(act.strip())
            except ValueError:
                continue
            # The account's prefix alone off: a second slot ends in ~2.
            base = re.sub(r"^u_[0-9a-f]{8}~", "", name)
            if base.startswith(agent_prefixes()) and time.time() - last > limit * IDLE_UNIT:
                log(f"sessions: ending {name} (idle {limit} minute(s), the controller's rule)")
                self._tmux(["kill-session", "-t", "=" + name])

    def session_check(self):
        """Once a loop: the terminals' environment made again onto a newer
        bundle a job just fetched, or onto the node's own address where it
        moved (DHCP handed it another, the interface came back on a new
        one), which the screen relay listens on. Sessions are tmux's and
        are untouched; only the next terminal opened sees the change."""
        if self.session_up and self.session_bound and not SESSION_BIND and not self.session_stale:
            now = self.session_bind()
            if now != self.session_bound:
                store = tc_root(self.state)
                into = os.path.realpath(os.path.join(store, ".bb", "current")) if store else ""
                if into and os.path.isdir(into):
                    log(f"sessions: this node's address moved ({self.session_bound} -> {now})")
                    self.session_stale = into
                    self.screen.rebind()
        if self.session_stale and self.session_up and os.path.isdir(self.session_stale):
            log("sessions: the bundle or the store changed; new terminals see it")
            self.session_bundle = self.session_digest
            self.session_tried = time.time()
            self.session_start(self.session_stale)
